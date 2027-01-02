"""A run folder's files and locks: the journal of posts, the debug log, the raw roster and the saved runs."""
import contextlib
import datetime
import errno
import fcntl  # ponytail: POSIX only; swap in msvcrt.locking if Windows support is needed
import json
import os
import re
import stat
import sys
import time
from typing import IO

from .text import shown

ROSTER_FILE = "members.json"
STAMP = "%Y-%m-%dT%H:%M:%S%z"  # how the board writes a time

COORDINATOR = "coordinator"
LATE_NOTICE = "checks-late"  # the `notice` of the post that tells the leader an attempt's checks run long. Mirrors hooks/lease.ts.
LEAD = "lead"  # the user's conversation in a run whose coordinator is an agent: no member, it posts, is asked and spends
VERIFICATION_FILE = "verification.json"  # the candidate on the table, in a run folder
SWARM_DIR = ".swarm"  # the project folder that holds every run
LOCK_FILE = ".lock"
COMMIT = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
RUN_NAME = re.compile(r"[a-zA-Z0-9_.-]+-\d{8}-\d{6}x*")
BIND_KEY = re.compile(r"[a-f0-9]{64}")
EVENTS_FILE = "events.jsonl"
# Commands polled or run many times a second by the pane, and the ones that record their own, richer event.
UNLOGGED = {"tail", "wake", "who", "show", "status", "plan", "attention", "account", "event", "locate", "agent-run", "restore"}
# Their arguments are binding keys, claim tokens and agent addresses: the command is logged, its arguments are not.
UNLOGGED_ARGS = {"bind", "adopt", "claim", "unclaim", "woke", "rearm", "started", "start-failed", "revoke", "handing"}


def stamp_of(text):
    """A post's or event's time as seconds, or None when it is no such time."""
    with contextlib.suppress(ValueError, TypeError):
        return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%S%z").timestamp()
    return None


def appending(path):
    """The file PATH, made when there is none, open for text added at its end. Members can write in the run folder, so
    what stands there is not trusted: a link is refused, since it would send the lines to any file, and so is anything
    but a plain file, since a pipe nobody reads would hold the open, and the engine with it, for good."""
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a plain file", path)
        return os.fdopen(fd, "a", encoding="utf-8")
    except BaseException:
        os.close(fd)
        raise


def event(d, kind, /, **fields):
    """One line of the run's debug log: what happened and when, for whoever reads a run afterwards (`export` prints
    it as the summary's timeline). Appended whole, under no lock, and never the reason a command fails."""
    try:
        if os.path.isfile(os.path.join(d, ROSTER_FILE)):
            line = json.dumps({"time": time.strftime(STAMP), "kind": kind, **fields})
            with appending(os.path.join(d, EVENTS_FILE)) as f:
                # On a line of its own even after a write a crash cut short: a blank line is skipped by the reader.
                f.write("\n" + line + "\n")
    except (OSError, TypeError, ValueError):
        pass


def logged_args(cmd, args):
    """ARGS as the log keeps them: every one, each cut short. A count cut hid a run's fourth check from its reader."""
    return [] if cmd in UNLOGGED_ARGS else [arg if len(arg) <= 160 else arg[:160] + "…" for arg in args
                                            if not arg.startswith("--binding=")]  # a conversation's key, as bind's


REFUSAL_CHARS = 400


def refusal_fields(cmd, code):
    """The `exit` and the `why` that the log keeps of CMD, ended on CODE: an exit code, or the text of a refusal."""
    if isinstance(code, int):
        return {"exit": code}
    why = "" if cmd in UNLOGGED_ARGS else " ".join(code.split())
    if len(why) > REFUSAL_CHARS:
        why = why[:REFUSAL_CHARS] + "…"
    return {"exit": 1, **({"why": why} if why else {})}


@contextlib.contextmanager
def refusal_logged(d, cmd):
    """The `command-refused` line of a logged command that fails: its exit code, and the refusal on one line, cut at
    REFUSAL_CHARS and left out where the arguments are (UNLOGGED_ARGS), since a refusal may quote them. Not its first
    line alone: seen 2026-12-30, "Send them all again with this put right:" was all the log had of one."""
    try:
        yield
    except (SystemExit, OSError, ValueError, KeyError, TypeError) as error:  # what board.py ends a command on
        code = error.code if isinstance(error, SystemExit) else str(error)
        if code:
            event(d, "command-refused", command=cmd, **refusal_fields(cmd, code))
        raise


def events_of(d):
    try:
        with open(os.path.join(d, EVENTS_FILE), "rb") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    found = []
    for raw in lines:
        try:
            line = raw.decode("utf-8")
            entry = json.loads(line)
        except ValueError:  # a line cut by a crash, or one that is not UTF-8
            continue
        if isinstance(entry, dict) and isinstance(entry.get("kind"), str) and isinstance(entry.get("time"), str):
            found.append(entry)
    return found


# The posts this process loaded, by run: `save` derives `checks_held` from them without reading board.jsonl again.
LOADED_POSTS = {}


def loaded_posts(d):
    """The posts of run D as this process loaded them, with every one it appended since; [] for a run it never read."""
    return LOADED_POSTS.get(os.path.abspath(str(d)), [])


OWED_WAIT_S, OWED_POLL_S = 2 * 60 * 60, 0.2


def lock_held(path):
    """Whether another process holds the lock file PATH: told by the lock, never by a process id."""
    try:
        with open(path, "a") as probe:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def run_closed(d):
    """Whether run D's roster says it is closed, read with no lock: for a waiter polling while it holds none."""
    try:
        return bool(load_state(d).get("closed"))
    except (OSError, ValueError):
        return False


def wait_for_gate(d, gate, deadline):
    """Wait until no verification action holds the lock file GATE: True once it is free, False past DEADLINE or once
    run D is closed (looked at about once a second), so a killed run's waiter does not wait out the deadline."""
    look = time.monotonic() + 1
    with open(gate, "a") as held:  # polled, so the deadline holds however long the action runs
        while True:
            try:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                if time.monotonic() > deadline:
                    return False
            if time.monotonic() >= look:
                if run_closed(d):
                    return False
                look = time.monotonic() + 1
            time.sleep(OWED_POLL_S)


# Attention items that tell of a state and ask nothing of anyone: a landed run that shows only these is at rest.
INFORMATIONAL = ("spend", "heavy", "tier")
# Attention items idle_complete may see and still call a run done: those two, and the coordinator's own review of a
# report already on the board. The name says what the set is for: these are the items that ask nothing of anyone, and a
# review item is advisory. `attention()` appends one for every member whose latest post is a FINDING with no later post
# ever clearing it, so reading the plan's "no non-INFORMATIONAL item" literally would leave the predicate false on the
# very run it was written from (2026-12-19: three investigators' findings, every one reported, nothing owed, and the
# idle wake beside them ran `board pause`). Nothing blocks on a review, and an unread report still wakes the coordinator
# through the `unread` item, which this does not tolerate. Mirrors hooks/roster.ts ASKS_NOTHING.
ASKS_NOTHING = INFORMATIONAL + ("review",)
# The post kinds that hold a member's report in its own words: own_report, open_gaps and idle_complete each read a
# member's newest statement through them. Mirrors hooks/roster.ts REPORT_KINDS.
REPORT_KINDS = frozenset(("finding", "ready", "revise"))


def load_state(d):
    with open(os.path.join(d, ROSTER_FILE), encoding="utf-8") as f:
        state = json.load(f)
    members = state.get("members") if isinstance(state, dict) else None
    if not isinstance(members, dict) or COORDINATOR not in members or not isinstance(state.get("title"), str):
        raise ValueError("invalid swarm roster")
    # Every reader goes by these being objects, so a hand edit that is none is refused here by its name.
    for what, held in (*members.items(), *((key, state.get(key, {})) for key in ("limits", "usage"))):
        if not isinstance(held, dict):
            raise ValueError("invalid swarm roster: %s in %s is no object" % (shown(what), ROSTER_FILE))
    return state


def is_post(post):
    if not (isinstance(post, dict) and type(post.get("seq")) is int
            and all(isinstance(post.get(key), str) for key in ("agent", "text", "time"))
            and ("to" not in post or (isinstance(post["to"], list) and all(isinstance(name, str) for name in post["to"])))):
        return False
    if (any(key in post and not (isinstance(post[key], list) and all(type(one) is kind for one in post[key]))
            for key, kind in (("re", int), ("raised", dict)))
            or not isinstance(post.get("answers", {}), dict) or not isinstance(post.get("brief", ""), str)):
        return False
    # Commits go on git's command line (`sync` merges them, the pane logs them): only full IDs. A post is kept without
    # the ones that are not, since they only say more about a report that stands without them.
    full = lambda commit: isinstance(commit, str) and COMMIT.fullmatch(commit) is not None
    for key in ("revision", "base"):
        if post.get(key) is not None and not full(post[key]):
            del post[key]
    if "except" in post and not ("base" in post and isinstance(post["except"], list) and post["except"]
                                 and all(full(commit) for commit in post["except"])):
        del post["except"]
    return True


BOARD_WAIT, BOARD_POLL = 30, 0.05  # seconds a command asks for the board's lock before it gives up, and between two tries


class BoardBusy(ValueError):
    """The board's lock was not free in time. The words name who holds it."""


def ask_lock(file: IO, shared: bool = False, patient: bool = False) -> None:
    """Lock FILE, a run's open lock file. Another process is waited for BOARD_WAIT seconds, or for good when PATIENT."""
    deadline = time.monotonic() + BOARD_WAIT
    while True:
        try:
            return fcntl.flock(file, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError:
            if not patient and time.monotonic() >= deadline:
                break
        time.sleep(BOARD_POLL)
    try:
        with open(file.name + ".holder", encoding="utf-8") as f:
            holder = json.load(f)
        who = "process %d (%s)" % (holder["pid"], shown(holder["command"]))
    except (OSError, ValueError, KeyError, TypeError):  # none yet, cut short, or of a holder that writes none
        who = "a process that left no record of itself"
    raise BoardBusy("The board is busy: %s has held its lock %s for over %d seconds. Try again; if that process hangs, it has to be ended first"
                    % (who, file.name, BOARD_WAIT))


class BoardLock:
    """A run's lock on its open lock FILE, let go when the block ends. Who holds it is in `<the lock file>.holder`
    meanwhile, for the refusal alone: the lock itself says whether it is held. verify.py's `board_lock` writes and reads
    the same record. A SHARED one, a reader's that can write nothing here, leaves none."""

    def __init__(self, file: IO, shared: bool = False) -> None:
        self._file, self._shared, self._recorded = file, shared, False

    def __enter__(self):
        return self

    def __exit__(self, *_: object) -> None:
        self.release()
        self._file.close()

    def take(self, patient: bool = False) -> None:
        ask_lock(self._file, self._shared, patient)
        if self._shared:
            return
        # Folders by their name alone, so the action is still in the part that is kept.
        command = " ".join(os.path.basename(word) if word.startswith("/") else word for word in sys.argv)[:200]
        with contextlib.suppress(OSError):  # a folder it cannot write in costs the name, never the command
            with open(self._file.name + ".holder", "w", encoding="utf-8") as f:
                f.write(json.dumps({"pid": os.getpid(), "command": command, "started": time.time()}) + "\n")
        self._recorded = True

    def release(self) -> None:
        if self._recorded:  # while the lock is still held: past it, the record is the next holder's
            self._recorded = False
            with contextlib.suppress(OSError):
                os.unlink(self._file.name + ".holder")
        fcntl.flock(self._file, fcntl.LOCK_UN)


SHARED_LOCK = "SWARM_BOARD_SHARED_LOCK"  # set while this process holds the board's lock shared, with other readers


@contextlib.contextmanager
def lock_flag(shared):
    """SHARED_LOCK for as long as the lock is held, and what it was before once it is not: a caller in this process
    (a test, verify.py) that loads a run afterwards holds no shared lock and repairs as usual."""
    before = os.environ.get(SHARED_LOCK)
    # In the environment, not a global: verify.py imports this file as another module than the one that runs.
    os.environ[SHARED_LOCK] = "1" if shared else "0"
    try:
        yield
    finally:
        if before is None:
            os.environ.pop(SHARED_LOCK, None)
        else:
            os.environ[SHARED_LOCK] = before


def append_post(d, post):
    with appending(os.path.join(d, "board.jsonl")) as f:
        f.write(json.dumps(post) + "\n")
        f.flush()
        os.fsync(f.fileno())
    mine = LOADED_POSTS.get(os.path.abspath(str(d)))
    if mine is not None:
        mine.append(post)


def run_file(d, name):
    """NAME inside run folder D, which must be a folder holding a run: refuse anything that would walk out of it."""
    folder = os.path.realpath(d)
    if not os.path.isfile(os.path.join(folder, ROSTER_FILE)):
        raise OSError("not a run folder")
    path = os.path.join(folder, name)
    if not path.startswith(folder + os.sep) or os.path.dirname(path) != folder:
        raise OSError("not a run file")
    return path


def saved_keys(stored):
    """The decision keys a stored ledger (SUPPRESSED_FILE's contents, {"keys": [...]}) holds."""
    keys = stored.get("keys") if isinstance(stored, dict) else None
    return {key for key in keys if isinstance(key, str)} if isinstance(keys, list) else set()


def is_handback(post):
    """Whether POST is a member's closing report, its own or the hooks' for it: its `handback` field (post --handback)."""
    return post.get("handback") is True


def binding_file(root, key):
    if os.path.basename(os.path.abspath(root)) != SWARM_DIR or not BIND_KEY.fullmatch(key):
        sys.exit("invalid run binding")
    return os.path.join(root, ".bindings", key)


def saved_runs(root):
    if not os.path.isdir(root):
        return
    names = (name for name in os.listdir(root) if RUN_NAME.fullmatch(name))
    for name in sorted(names, key=lambda name: (name.rstrip("x")[-15:], name), reverse=True):
        try:
            yield name, load_state(os.path.join(root, name))
        except (OSError, ValueError):
            continue


def private(d):
    """Run data holds code, check output and whatever a member printed: only its owner may open the run folder.
    Everything inside it, the journal and the verification logs among them, is then out of other accounts' reach."""
    if os.path.basename(os.path.dirname(os.path.abspath(d))) != SWARM_DIR:  # only a run folder, as `init` makes them
        return
    try:
        status = os.stat(d)
        if status.st_uid == os.getuid() and status.st_mode & 0o077:
            os.chmod(d, 0o700)
    except OSError:  # a read-only copy, or a folder another account owns: left as it is
        pass
