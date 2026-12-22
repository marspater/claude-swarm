#!/usr/bin/env python3
"""Replay one fixed task across swarm arms and prove the arms were comparable.

    replay.py run --arm NAME --ref REF [--dry-run] [--force] [--home DIR] [--task DIR] [--claude PATH] [--model ID]
                  [--timeout S]
    replay.py report [--home DIR] [--baseline NAME] [--json]

Phase 4 measures the 0.8.0 arms against 0.7.0 on the same work: output the pinned suite passes, no more tokens per
accepted milestone, no higher rework rate, and a positive reconstruction saving. A hand-run comparison cannot
survive review, so this rig owns it:

* The task is fixed. `task/` holds the brief (`TASK.md`), its acceptance suite (`task.json`) and the project it
  starts from; the rig copies that project into a scratch checkout under `<home>/<arm>/checkout`, commits it there,
  and never touches the plugin's own checkout (a live `accept` commits whatever is uncommitted, so a run in this
  repository would eat the developer's work).
* The rig judges the output itself. After the run it copies the output aside, puts the pinned test files back over
  it and runs the pinned command there, so an arm that edited or deleted the tests does not pass. Two arms never
  write the same bytes: the output's hash is recorded as information, never as a criterion.
* The arm is a commit. The plugin is materialized from `<repo>:<ref>/plugins/swarm` into
  `<home>/<arm>/plugin` and loaded with `--plugin-dir`, so each arm runs its own board and hooks over the same
  task.
* The identity is pinned. `digest` covers the brief, `task.json` and every file of the starting project, byte for byte.
  It is written into `<home>/<arm>/pin.json` on the first run and into every `stats.json`; a later run whose
  digest differs from the pin refuses to start, because two arms with different digests were never the same
  experiment. The materialized plugin is stamped with the commit it came from, so a cached plugin can never
  answer for another commit, and an attempt writes `attempt.json` until its own figures land: a replacement run
  that dies is unfinished, never the pass it replaced. `--force` freezes the whole previous attempt under
  `frozen-<epoch>-<random>/` rather than deleting it.
* The figures are the engine's own. `board.py <checkout>/.swarm stats --runs=1 --json` runs the arm's own
  board, and the four acceptance numbers come out of that row, not out of this script's arithmetic.
* A verdict is PASS, FAIL or INCONCLUSIVE. What was not measured (no replacement to price, an unusable baseline, arms
  run on different models or hosts) is INCONCLUSIVE, never a pass and never a failure. `report` exits 0 when every arm
  passes, 1 when any fails, 3 when none fails and any is inconclusive, and 2 when it refuses.

The default task is one 28-line file. It proves the rig and compares what a small task costs, and it can never fill a
member to a 125,000-token handover: measuring handover needs `--task` with a project large enough to get there.

A live session is `claude -p` only: interactive pty sessions fail on this Mac with a credit error. Nothing here
runs a swarm by itself; `run` without `--dry-run` starts one and takes as long as the task takes.

`--dry-run` exercises the whole rig — checkout, seed, digest, stats collection, report — against a scripted
stub session that drives the real board CLI through a closed run with a replacement to price. It proves the rig,
not the swarm, and it finishes in seconds. The stub makes the default task's real fix, so it runs that task only.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
# This rig's whole job is running git, tar, board.py and claude as processes: argv only, never a shell.
import subprocess  # nosec B404
import sys
import tempfile
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Set, Tuple

if TYPE_CHECKING:
    from types import CompletedProcess

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
TASK = os.path.join(HERE, "task")
# plugins/swarm/tests/replay -> the repository root that holds plugins/swarm
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
DEFAULT_HOME = os.path.join(os.path.expanduser("~"), ".capy", "work", "replay")
DEFAULT_BASELINE = "0.7.0"
BRIEF = "TASK.md"
SUITE = "task.json"
TITLE = "Replay: fix stats.py"
# A snapshot identity is content, not a commit: the same files on any machine in any order hash the same.
SNAPSHOT_DOMAIN = b"swarm-replay-snapshot-v1\n"
BAR = ("a closed run whose output the pinned suite passes, tokens per accepted milestone no higher than the baseline, "
       "rework rate no higher than the baseline, and a positive reconstruction saving")
PASS, FAIL, INCONCLUSIVE = "PASS", "FAIL", "INCONCLUSIVE"
EXITS = {PASS: 0, FAIL: 1, INCONCLUSIVE: 3}
ARM_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
# A throwaway replay repo is the one place a pinned identity belongs: the arms are compared by content, and a commit
# made with this Mac's own identity would put a real person's name on a synthetic snapshot.
REPLAY_IDENTITY = ("-c", "user.name=swarm replay", "-c", "user.email=replay@swarm.invalid",
                   "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "init.defaultBranch=main")
CLAUDE = "claude"
# The two figures the bar reads off a run row, by the names the board gives them.
FIGURES = ("tokens_per_accepted_milestone", "rework_rate")
WORDS = {"tokens_per_accepted_milestone": "tokens per accepted milestone", "rework_rate": "rework rate"}
# What two arms must share, besides the snapshot, before their figures say anything about the plugin.
HOST = {"model": "model", "claude_args": "set of claude arguments", "claude_version": "host version"}
# The fields the report reads off a record, by the type the rig writes them in.
RECORD = {"commit": str, "digest": str, "dry_run": bool, "acceptance": dict, "stats": dict}
ACCEPTANCE = {"verified": bool, "accepted_units": int, "output_sha256": str, "suite": dict}
# What an arm's folder records about itself: the pin guards the snapshot, the plugin stamp the commit, and the attempt
# marker the run in flight.
PIN = "pin.json"
PLUGIN_STAMP = "plugin.json"
ATTEMPT = "attempt.json"
SNAPSHOT = "snapshot.json"
# A run generates caches that are not its output. Bytecode carries the absolute source path, so the same fix hashed
# from two arm folders would hash differently.
CACHES = frozenset(("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"))
# Nobody can type /swarm-approve in a headless session, and only `init` sets these: the run accepts, commits and closes
# alone. Every board since 0.7.0 takes both spellings.
POLICY = ("accept=preapproved", "close=preapproved")
PROMPT = ("/swarm:swarm Read TASK.md and do exactly what it says. The test suite named there is the acceptance "
          "check. I have already decided to run this as a swarm, however small it is: do not ask whether to, and ask me "
          "nothing else, because nobody is here to answer. I approve the acceptance, the commit and the close in "
          "advance: end the title you give init with `%s`, and go on without me until the run is closed. Leave the fix "
          "applied in the working tree." % " ".join(POLICY))
# verify.py ends its own check on SIGTERM, which takes a few seconds: killed sooner, the check would outlive it.
STOP_GRACE_S = 8
OUTPUT_TAIL = 4000


class ReplayError(Exception):
    """A refusal: the rig will not run, because the state it found is not the state it pinned."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(cmd: Sequence[str], cwd: Optional[str] = None, stdin: Optional[bytes] = None) -> "CompletedProcess":
    """CMD as a finished process. Never raises on a non-zero exit: the caller names what a failure means."""
    return subprocess.run(list(cmd), cwd=cwd, input=stdin,  # nosec B603
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def text(done: "CompletedProcess") -> str:
    # surrogateescape: a file name git lists has to open again, whatever bytes it holds.
    return done.stdout.decode("utf-8", "surrogateescape")


def living(proc: "subprocess.Popen", groups: Set[int], scripts: Sequence[str]) -> Set[int]:
    """The process groups of PROC's session that still run, added to GROUPS: its own, its descendants', and those of the
    detached waiters its board started, which only the arm's own SCRIPTS path in their command line still ties to it."""
    # One process each: pid, parent, group, state, command line.
    rows = [line.split(None, 4) for line in text(run(["ps", "-A", "-ww", "-o", "pid=,ppid=,pgid=,stat=,command="])).splitlines()]
    rows = [row for row in rows if len(row) == 5 and not row[3].startswith("Z")]
    family, grew = {proc.pid} if proc.poll() is None else set(), True
    while grew:
        more = {int(row[0]) for row in rows if int(row[1]) in family} - family
        family |= more
        grew = bool(more)
    groups |= {int(row[2]) for row in rows if int(row[0]) in family or any(path in row[4] for path in scripts)}
    groups -= {os.getpgrp()}
    return groups & {int(row[2]) for row in rows}


def stop(proc: "subprocess.Popen", scripts: Sequence[str]) -> None:
    """End everything PROC started: SIGTERM, a grace, SIGKILL."""
    groups = {proc.pid}
    for signum, grace in ((signal.SIGTERM, STOP_GRACE_S), (signal.SIGKILL, 2)):
        deadline = time.monotonic() + grace
        live = living(proc, groups, scripts)
        for group in live:
            with contextlib.suppress(OSError):
                os.killpg(group, signum)
        while live and time.monotonic() < deadline:
            time.sleep(0.1)
            live = living(proc, groups, scripts)
        if not live:
            return
    sys.stderr.write("replay.py: process group(s) %s outlived SIGKILL\n" % sorted(live))


def bounded(cmd: Sequence[str], cwd: str, log: str, timeout: float, scripts: Sequence[str] = ()) -> Optional[int]:
    """CMD's exit code, its output in LOG; None when it ran past TIMEOUT. Nothing it started outlives this call."""
    with open(log, "wb") as handle:
        proc = subprocess.Popen(list(cmd), cwd=cwd, stdin=subprocess.DEVNULL, stdout=handle,  # nosec B603
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        finally:
            stop(proc, scripts)


def git(repo: str, *args: str, check: bool = True) -> str:
    """`git ARGS` in REPO, its stdout; a failure is a refusal when CHECK."""
    done = run(["git", *args], cwd=repo)
    if check and done.returncode != 0:
        raise ReplayError("git %s failed in %s: %s" % (" ".join(args), repo, done.stderr.decode("utf-8", "replace").strip()))
    return text(done)


def snapshot(task: str = TASK) -> List[Dict[str, str]]:
    """Every file the task starts from, relative path and sha256, in one stable order."""
    files = []
    for folder, folders, names in os.walk(task):
        folders[:] = [name for name in folders if name != "__pycache__"]
        for name in names:
            if name == ".DS_Store":
                continue
            path = os.path.join(folder, name)
            with open(path, "rb") as handle:
                files.append({"path": os.path.relpath(path, task).replace(os.sep, "/"),
                              "sha256": sha256_bytes(handle.read())})
    return sorted(files, key=lambda entry: entry["path"])


def digest(files: Sequence[Dict[str, str]]) -> str:
    """The snapshot's identity: its files and hashes, never its timestamps, order or machine."""
    body = json.dumps([{"path": entry["path"], "sha256": entry["sha256"]} for entry in files],
                      sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + sha256_bytes(SNAPSHOT_DOMAIN + body)


def brief_of(files: Sequence[Dict[str, str]]) -> Dict[str, str]:
    for entry in files:
        if entry["path"] == BRIEF:
            return dict(entry)
    raise ReplayError("the task has no %s: the brief is part of the snapshot identity" % BRIEF)


def suite_of(task: str, files: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    """The task's acceptance suite: its `command`, the pinned `files` it reads and its `timeout` in seconds."""
    path = os.path.join(task, SUITE)
    try:
        with open(path, encoding="utf-8") as handle:
            suite = json.load(handle)["acceptance"]
        command, names, timeout = suite["command"], suite["files"], suite["timeout"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ReplayError('%s names no acceptance suite: it takes {"acceptance": {"command": [...], "files": [...], '
                          '"timeout": seconds}}' % path) from error
    for words in (command, names):
        if type(words) is not list or not words or not all(type(word) is str and word for word in words):
            raise ReplayError("%s: `command` and `files` are lists of words, neither of them empty" % path)
    if type(timeout) not in (int, float) or timeout <= 0:
        raise ReplayError("%s: `timeout` is a number of seconds above 0" % path)
    absent = sorted(set("project/" + name for name in names) - {entry["path"] for entry in files})
    if absent:
        raise ReplayError("%s pins %s, which the task does not hold" % (path, ", ".join(absent)))
    return {"command": command, "files": names, "timeout": timeout}


def inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(folder)]) == os.path.realpath(folder)
    except ValueError:
        return False


def resolve(repo: str, ref: str) -> Dict[str, str]:
    """REF as a commit and the plugin tree it carries, both read from that one commit.

    A branch name can move between two git calls: once it is resolved, everything later — the archive and the tree
    recorded beside the commit — comes from the resolved sha, never from the ref again.
    """
    commit = git(repo, "rev-parse", "--verify", ref + "^{commit}").strip()
    return {"ref": ref, "commit": commit, "plugin_tree": git(repo, "rev-parse", commit + ":plugins/swarm").strip()}


def unpack(repo: str, ref: str, paths: Sequence[str], dest: str) -> None:
    """PATHS as they are at REF, written under DEST."""
    archive = run(["git", "archive", "--format=tar", ref, "--", *paths], cwd=repo)
    if archive.returncode != 0:
        raise ReplayError("git archive %s failed: %s" % (ref, archive.stderr.decode("utf-8", "replace").strip()))
    untar = run(["tar", "-x", "-C", dest], stdin=archive.stdout)
    if untar.returncode != 0:
        raise ReplayError("unpacking %s at %s failed: %s" % (", ".join(paths), ref,
                                                             untar.stderr.decode("utf-8", "replace").strip()))


def materialize(repo: str, ref: str, dest: str) -> str:
    """The plugin at REF, unpacked under DEST/plugins/swarm, so a session can be pointed at exactly that arm."""
    if os.path.exists(dest):
        raise ReplayError("%s already exists: one plugin per arm, move the old one aside" % dest)
    os.makedirs(dest)
    unpack(repo, ref, ["plugins/swarm"], dest)
    return os.path.join(dest, "plugins", "swarm")


def make_checkout(task: str, dest: str) -> str:
    """The task's starting project as a fresh git repository under DEST; its first commit's sha.

    The brief is copied in beside the project, byte for byte as the snapshot hashed it: the session is told to read
    TASK.md, and a brief that only exists in the rig's own folder is a brief the arm cannot open.
    """
    os.makedirs(dest)
    # The same exclusions the snapshot hashes with: a stale __pycache__ copied in would be committed and then hashed
    # into the output identity of every arm that fixed the same thing.
    shutil.copytree(os.path.join(task, "project"), dest, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(*sorted(CACHES), "*.pyc", "*.pyo", ".DS_Store"))
    shutil.copyfile(os.path.join(task, BRIEF), os.path.join(dest, BRIEF))
    git(dest, *REPLAY_IDENTITY, "init", "-q")
    # -f: the digest hashes a file this Mac's ignore rules would leave out, so the commit has to hold it too.
    git(dest, *REPLAY_IDENTITY, "add", "-A", "-f")
    git(dest, *REPLAY_IDENTITY, "commit", "-qm", "replay snapshot")
    return git(dest, "rev-parse", "HEAD").strip()


def generated(name: str) -> bool:
    """Whether NAME is a cache a run produced rather than a file it wrote."""
    return name.endswith((".pyc", ".pyo")) or any(part in CACHES for part in name.split("/"))


def cache_excludes() -> List[str]:
    """Pathspecs that drop generated caches from a diff, for the tracked ones git would otherwise hash."""
    return [":(exclude,glob)**/%s/**" % name for name in sorted(CACHES)] + [":(exclude,glob)**/*.pyc",
                                                                          ":(exclude,glob)**/*.pyo"]


def dirty(checkout: str) -> List[str]:
    """What the checkout holds beyond its snapshot commit: a rig never re-uses a tree someone else's run touched."""
    return [line for line in git(checkout, "status", "--porcelain").splitlines() if line.strip()]


def board_py(plugin: str) -> str:
    return os.path.join(plugin, "skills", "swarm", "scripts", "board.py")


def board(checkout: str, plugin: str, *args: str, stdin: str = "") -> str:
    """`board.py ARGS` against CHECKOUT's board, as a member runs it: a real process, its stdout."""
    done = run([sys.executable, "-B", board_py(plugin), *args], cwd=checkout, stdin=stdin.encode())
    if done.returncode != 0:
        raise ReplayError("board.py %s failed: %s" % (" ".join(args), done.stderr.decode("utf-8", "replace").strip()
                                                      or done.stdout.decode("utf-8", "replace").strip()))
    return text(done)


def seed(checkout: str, plugin: str) -> str:
    """A fresh run of the pinned task, seeded through the arm's own board: its folder."""
    printed = board(checkout, plugin, ".swarm/replay", "init", TITLE, *POLICY)
    # Init prints the run folder as an absolute path; the folder is found by what it is rather than by its position, so
    # anything else the board prints on the same stream cannot be mistaken for it.
    for line in reversed(printed.strip().splitlines()):
        if os.path.isdir(line.strip()):
            return line.strip()
    raise ReplayError("board.py init printed no run folder: %r" % printed.strip())


def fix_stats(path: str) -> None:
    """The default task's fix, as the stub session makes it."""
    try:
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
    except OSError as error:
        raise ReplayError("--dry-run runs the default task only: the stub fixes its stats.py") from error
    for bug, fix in ((" / (len(values) + (1 if any(v < 0 for v in values) else 0))", " / len(values)"),
                     ("averaging the two middles.\n    return ordered[middle]",
                      "averaging the two middles.\n    return (ordered[middle - 1] + ordered[middle]) / 2")):
        if bug not in source:
            raise ReplayError("--dry-run runs the default task only: the stub fixes its stats.py")
        source = source.replace(bug, fix)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)


def stub_session(checkout: str, plugin: str, run: str) -> None:
    """The scripted arm: a real board run, worked by hand, so the rig can be proven without a swarm on the clock.

    It is a closed run with a worker, a verifier, a failed verdict, one replacement that sheds context and a
    successor that ramps back up, which is every figure the report reads. The fix it makes is the default task's real
    one, so a dry run that is verified is one whose output the pinned suite passed.
    """
    candidate = os.path.join(run, "verification.json")
    board(checkout, plugin, run, "member", "w", "role=worker", "profile=worker", "paths=stats.py", "model=sonnet")
    board(checkout, plugin, run, "member", "v", "role=verifier", "profile=verifier")
    board(checkout, plugin, run, "post", "coordinator", "--ask", "--brief=w", stdin="Fix stats.py; the suite decides.")
    board(checkout, plugin, run, "account", "%064x" % 1, "coordinator", "120000")
    board(checkout, plugin, run, "event", "step", json.dumps({"actor": "w", "charged": 90000, "held": 41000}))
    with open(candidate, "w", encoding="utf-8") as handle:
        json.dump({"candidate": "c1"}, handle)
    board(checkout, plugin, run, "ready", "w", "--no-ask", stdin="fixed the mean, the median still smells")
    board(checkout, plugin, run, "verdict", "v", "--re=2", stdin=json.dumps(
        {"outcome": "fail", "candidate": "c1", "rejects": ["w"],
         "findings": [{"evidence": "median still returns one middle", "cause": "unit"}]}))
    fix_stats(os.path.join(checkout, "stats.py"))
    board(checkout, plugin, run, "replace", "w", "w2", "role=worker", "paths=stats.py", "model=sonnet")
    board(checkout, plugin, run, "event", "step", json.dumps({"actor": "w2", "charged": 24000, "held": 62000}))
    board(checkout, plugin, run, "post", "w2", "--no-ask", "stats.py fixed, suite green.")
    with open(candidate, "w", encoding="utf-8") as handle:
        json.dump({"candidate": "c1", "accepted": True}, handle)
    board(checkout, plugin, run, "read", "coordinator")
    board(checkout, plugin, run, "close")


def live_session(checkout: str, plugin: str, args: argparse.Namespace, host: Dict[str, Any], log: str) -> List[str]:
    """Run the arm's swarm headlessly on the pinned task; the command it ran, for the record."""
    cmd = [host["claude"], "-p", "--plugin-dir", plugin, "--dangerously-skip-permissions", *host["claude_args"]]
    if args.model:
        cmd += ["--model", args.model]
    cmd.append(PROMPT)
    began = time.time()
    scripts = sorted({os.path.dirname(board_py(path)) for path in (plugin, os.path.realpath(plugin))})
    code = bounded(cmd, checkout, log, args.timeout, scripts)
    if code is None:
        raise ReplayError("the session ran past %d s; its output is in %s" % (args.timeout, log))
    if code != 0:
        raise ReplayError("the session exited %d; its output is in %s" % (code, log))
    print("session finished in %ds" % (time.time() - began))
    return cmd


def runs(checkout: str) -> Set[str]:
    """The names of the run folders under CHECKOUT's `.swarm`."""
    root = os.path.join(checkout, ".swarm")
    if not os.path.isdir(root):
        return set()
    return {name for name in os.listdir(root)
            if not name.startswith(".") and name != "archive" and os.path.isdir(os.path.join(root, name))}


def created(checkout: str, before: Set[str]) -> str:
    """The one run this attempt made: the folder that was not there BEFORE it."""
    made = sorted(runs(checkout) - before)
    if len(made) != 1:
        raise ReplayError("the session created no run under %s/.swarm: there is nothing to price" % checkout if not made
                          else "the session created %d runs (%s): nothing says which one is the arm's"
                          % (len(made), ", ".join(made)))
    return made[0]


def collect(checkout: str, plugin: str, name: str) -> Dict[str, Any]:
    """The figures of run NAME, from the arm's own board: its row of `stats --json`."""
    printed = board(checkout, plugin, ".swarm", "stats", "--json")
    try:
        rows = [row for row in json.loads(printed)["runs"] if row["name"] == name]
    except (ValueError, KeyError, TypeError) as error:
        raise ReplayError("board.py stats printed no JSON record") from error
    if not rows:
        raise ReplayError("board.py stats has no row for run %s under %s/.swarm" % (name, checkout))
    return rows[0]


def accepted_units(stats: Dict[str, Any], folder: str) -> int:
    """What the run produced, priced: the board's own count, or on a board before 0.8.0 the same count made here.

    0.7.0 emits no `accepted_units`, but its row lists the run's milestones by stage. A run that planned none landed at
    most one candidate, and its own `verification.json` says whether it did.
    """
    units = stats.get("accepted_units")
    if type(units) is int:
        return units
    milestones = stats.get("milestones")
    if isinstance(milestones, list) and milestones:
        return sum(1 for one in milestones if isinstance(one, dict) and one.get("stage") == "accepted")
    try:
        with open(os.path.join(folder, "verification.json"), encoding="utf-8") as handle:
            table = json.load(handle)
    except (OSError, ValueError):
        return 0
    return 1 if isinstance(table, dict) and table.get("accepted") is True else 0


def figures(stats: Dict[str, Any], units: int) -> Dict[str, Dict[str, Any]]:
    """The two priced figures, each with where it came from: the arm's own board, or this rig on an older one.

    `stats` from a board before 0.8.0 carries no `tokens_per_accepted_milestone` and no `rework_rate` (0.7.0 emits
    neither), and the arm that most needs measuring is exactly that baseline. Its own `tokens`, `candidates` and
    `failed_verdicts` are there, so the same two ratios the engine computes are computed here when it cannot, and the
    report marks them as the rig's arithmetic rather than the engine's.
    """
    found = {}
    for key in FIGURES:
        if type(stats.get(key)) in (int, float):
            found[key] = {"value": stats[key], "source": "board"}
    if "tokens_per_accepted_milestone" not in found:
        total = stats.get("tokens")
        found["tokens_per_accepted_milestone"] = {
            "value": round(total / units) if type(total) is int and units else None, "source": "rig"}
    if "rework_rate" not in found:
        candidates, failed = stats.get("candidates"), stats.get("failed_verdicts")
        priced = type(candidates) is int and candidates and type(failed) is int
        found["rework_rate"] = {"value": round(failed / candidates, 3) if priced else None, "source": "rig"}
    return found


def unfit(folder: str, names: Sequence[str]) -> List[str]:
    """What the suite's copy of an output leaves out: git's and Swarm's own folders, caches, and what is no file."""
    paths = [(name, os.path.join(folder, name)) for name in names]
    return [name for name, path in paths if name in (".git", ".swarm") or generated(name)
            or not (os.path.islink(path) or os.path.isfile(path) or os.path.isdir(path))]


def judged(checkout: str, base: str, suite: Dict[str, Any]) -> Dict[str, Any]:
    """The pinned suite run on a copy of the output, with its files as BASE holds them, whatever the arm did to them.

    `exit_code` is None when the suite did not finish or could not start: the record says why and is never lost.
    """
    code, tail = None, ""
    try:
        with tempfile.TemporaryDirectory(prefix="replay-suite-") as held:
            copy, log = os.path.join(held, "output"), os.path.join(held, "suite.log")
            shutil.copytree(checkout, copy, symlinks=True, ignore=unfit)
            for name in suite["files"]:
                path = copy
                for part in name.split("/"):
                    path = os.path.join(path, part)
                    if os.path.islink(path) or os.path.isfile(path):  # a linked folder would lead the restore outside
                        os.remove(path)
                if os.path.isdir(path):
                    shutil.rmtree(path)
            unpack(checkout, base, suite["files"], copy)
            code = bounded(suite["command"], copy, log, suite["timeout"])
            with open(log, "rb") as handle:
                tail = handle.read()[-OUTPUT_TAIL:].decode("utf-8", "replace")
            if code is None:
                tail += "\nthe suite ran past %s s" % suite["timeout"]
    except (OSError, ReplayError) as error:
        tail = "the suite could not run: %s" % error
    return {"command": suite["command"], "exit_code": code, "output": tail}


def loose_bytes(path: str) -> bytes:
    """What an untracked entry holds: a file's bytes, a link's target, nothing for a folder or a device."""
    if os.path.islink(path):
        return b"-> " + os.fsencode(os.readlink(path))
    if not os.path.isfile(path):
        return b""
    with open(path, "rb") as handle:
        return handle.read()


def acceptance(checkout: str, base: str, stats: Dict[str, Any], units: int, suite: Dict[str, Any]) -> Dict[str, Any]:
    """What the arm produced and whether it was accepted: a closed run, its landed unit, and SUITE passed on the output
    as `judged` recorded it. The patch's own hash is information: no two sessions write the same bytes."""
    diff = run(["git", "diff", "--no-color", "--no-ext-diff", base, "--", ".", ":(exclude).swarm",
                *cache_excludes()], cwd=checkout)
    if diff.returncode != 0:
        raise ReplayError("git diff against the snapshot failed: %s" % diff.stderr.decode("utf-8", "replace").strip())
    # -z: a name git would quote arrives as it is.
    changed = [name for name in git(checkout, "diff", "--name-only", "-z", base, "--", ".", ":(exclude).swarm",
                                    *cache_excludes()).split("\0")
               if name and not generated(name)]
    # Untracked files are part of the work too, except the caches a run leaves behind: their contents join the
    # patch's hash, in one stable order.
    loose = [name for name in git(checkout, "ls-files", "--others", "--exclude-standard", "-z", "--", ".",
                                  ":(exclude).swarm").split("\0") if name and not generated(name)]
    for name in loose:
        changed.append(name)
        diff.stdout += b"\n+++ untracked " + os.fsencode(name) + b"\n" + loose_bytes(os.path.join(checkout, name))
    return {"verified": stats.get("status") == "closed" and units >= 1 and suite["exit_code"] == 0,
            "status": stats.get("status"), "accepted_units": units, "suite": suite,
            "output_sha256": sha256_bytes(diff.stdout), "files_changed": sorted(changed)}


def pinned(arm_dir: str, identity: str, force: bool) -> bool:
    """Bind this arm to IDENTITY once, and say whether this call moved the pin. A different snapshot, brief or
    starting project on a later run is a refusal unless FORCE, which re-pins."""
    path = os.path.join(arm_dir, PIN)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as handle:
                before = json.load(handle)
            if not isinstance(before, dict):
                raise ValueError("no record")
        except (OSError, ValueError) as error:
            raise ReplayError("%s is unreadable: delete it to re-pin this arm" % path) from error
        if before.get("digest") == identity:
            return False
        if not force:
            raise ReplayError("digest mismatch for this arm: pinned %s, this run is %s. The task, the brief or the "
                              "starting project changed since the pin; re-pin with --force if that was the point"
                              % (before.get("digest"), identity))
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"digest": identity, "pinned_at": int(time.time())}, handle, indent=1)
        handle.write("\n")
    return True


def cached_plugin(arm_dir: str) -> Optional[Dict[str, Any]]:
    """What the arm's materialized plugin was built from.

    None when the arm holds no plugin, {} when it holds one without a stamp that names a commit: the caller decides
    whether that is a refusal or something --force may replace.
    """
    if not os.path.isdir(os.path.join(arm_dir, "plugin")):
        return None
    try:
        with open(os.path.join(arm_dir, PLUGIN_STAMP), encoding="utf-8") as handle:
            stamp = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(stamp, dict) or not isinstance(stamp.get("commit"), str):
        return {}
    return stamp


def holds_attempt(arm_dir: str) -> bool:
    """Whether the arm holds anything besides its pin: something worth freezing before this attempt."""
    return any(name != PIN for name in os.listdir(arm_dir))


def freeze(arm_dir: str) -> str:
    """Move everything an earlier attempt left, its checkout and its figures included, into its own frozen-<epoch>-<random>/.

    The arm then holds nothing but a pin, so a replacement attempt that dies before writing its own figures cannot
    be read as the pass it replaced.
    """
    frozen = tempfile.mkdtemp(prefix="frozen-%d-" % int(time.time()), dir=arm_dir)
    for name in sorted(os.listdir(arm_dir)):
        if name == PIN or name.startswith("frozen-"):
            continue
        os.rename(os.path.join(arm_dir, name), os.path.join(frozen, name))
    return frozen


def write_record(arm_dir: str, commit: str, identity: str, files: Sequence[Dict[str, str]]) -> None:
    """The arm's own account of the tree it started from: the commit its work is diffed against, and the manifest."""
    with open(os.path.join(arm_dir, SNAPSHOT), "w", encoding="utf-8") as handle:
        json.dump({"commit": commit, "digest": identity, "files": files}, handle, indent=1)
        handle.write("\n")


def pinned_arm(arm_dir: str, identity: str, came: Dict[str, str], args: argparse.Namespace) -> None:
    """The pin, and the freeze: refuse a plugin from another commit or a stamp that names none, unless --force is
    asked for, which freezes what the arm did before so nothing it left can answer for this attempt."""
    if not args.force and os.path.exists(os.path.join(arm_dir, ATTEMPT)):
        raise ReplayError("%s holds an attempt that never wrote its figures: --force freezes it and starts again" % arm_dir)
    repinned = pinned(arm_dir, identity, args.force)
    cached = cached_plugin(arm_dir)
    stale = cached is not None and (cached == {} or cached.get("commit") != came["commit"])
    if not args.force and cached == {}:
        raise ReplayError("the plugin in %s has no %s naming its commit: nothing says what it is, so pass --force to "
                          "freeze this attempt and materialize the commit again" % (arm_dir, PLUGIN_STAMP))
    if not args.force and stale:
        raise ReplayError("the plugin this arm holds was built from %s, and this run asks for %s: --force freezes the "
                          "old arm and materializes the new commit" % (cached.get("commit"), came["commit"]))
    if (args.force or repinned or stale) and holds_attempt(arm_dir):
        # --force is the operator asking for the arm to be run again, whatever moved: an unchanged digest still has a
        # finished checkout behind it, and reusing it would refill the old figures.
        freeze(arm_dir)


def prepared_checkout(arm_dir: str, task: str, identity: str, files: Sequence[Dict[str, str]]) -> str:
    """The arm's checkout: the one it holds when that one still starts from the recorded snapshot, else a fresh one."""
    checkout = os.path.join(arm_dir, "checkout")
    if not os.path.isdir(checkout):
        # A rebuilt repository is a fresh SHA, so the record takes the commit this build returned: the one it held
        # names an object the new repository does not have, and every figure is diffed against the record.
        write_record(arm_dir, make_checkout(task, checkout), identity, files)
        return checkout
    if os.path.lexists(os.path.join(checkout, ".swarm")):
        # .swarm ignores itself, so the status below cannot see it.
        raise ReplayError("%s already holds a .swarm: a run that already happened there would be priced as this one, so "
                          "pass --force to freeze it" % checkout)
    changes = dirty(checkout)
    if changes:
        raise ReplayError("%s has %d uncommitted change(s), first %r: a run that already happened is not a "
                          "snapshot to replay over" % (checkout, len(changes), changes[0].split()[-1]))
    if not os.path.exists(os.path.join(arm_dir, SNAPSHOT)):
        raise ReplayError("%s holds a checkout with no %s: the commit its work is measured against is gone, so move "
                          "the arm aside and run it again" % (arm_dir, SNAPSHOT))
    head = git(checkout, "rev-parse", "HEAD").strip()
    if head != base_of(arm_dir):
        # A clean status says nothing about commits: the starting project can be changed by one and still look
        # untouched, and reusing that tree under the recorded digest would compare two different inputs.
        raise ReplayError("%s is at %s and its %s records %s: this checkout no longer starts from the pinned snapshot, "
                          "so pass --force to freeze it or move the arm aside" % (checkout, head, SNAPSHOT, base_of(arm_dir)))
    return checkout


def prepared_plugin(arm_dir: str, repo: str, came: Dict[str, str], ref: str) -> str:
    """The arm's plugin, materialized from the commit this run resolved and stamped with that same commit."""
    plugin = os.path.join(arm_dir, "plugin", "plugins", "swarm")
    if os.path.isdir(plugin):
        return plugin
    plugin = materialize(repo, came["commit"], os.path.join(arm_dir, "plugin"))
    with open(os.path.join(arm_dir, PLUGIN_STAMP), "w", encoding="utf-8") as handle:
        json.dump({"ref": ref, "commit": came["commit"], "tree": came["plugin_tree"]}, handle, indent=1)
        handle.write("\n")
    return plugin


def prepare(arm: str, args: argparse.Namespace) -> Dict[str, Any]:
    """Every refusal first, then the arm's folder: its pin, its checkout and its plugin."""
    if not ARM_NAME.fullmatch(arm):
        raise ReplayError("%r is no arm name: lowercase letters, digits, dot, dash and underscore" % arm)
    home = os.path.abspath(args.home)
    if inside(home, REPO):
        raise ReplayError("%s sits inside the plugin checkout: a live run's `accept` would commit this repo's "
                          "uncommitted work, so the rig keeps its arms under %s" % (home, DEFAULT_HOME))
    files = snapshot(args.task)
    suite = suite_of(args.task, files)
    came = resolve(args.repo, args.ref)
    identity = digest(files)
    arm_dir = os.path.join(home, arm)
    os.makedirs(arm_dir, exist_ok=True)
    pinned_arm(arm_dir, identity, came, args)
    checkout = prepared_checkout(arm_dir, args.task, identity, files)
    plugin = prepared_plugin(arm_dir, args.repo, came, args.ref)
    return {"home": home, "arm_dir": arm_dir, "checkout": checkout, "plugin": plugin, "files": files,
            "digest": identity, "came": came, "base": base_of(arm_dir), "suite": suite}


def attempt(arm_dir: str, args: argparse.Namespace, came: Dict[str, str]) -> None:
    """Mark the attempt in flight: an arm that never wrote figures must not be read as its last pass."""
    with open(os.path.join(arm_dir, ATTEMPT), "w", encoding="utf-8") as handle:
        json.dump({"ref": args.ref, "commit": came["commit"], "started_at": int(time.time())}, handle, indent=1)
        handle.write("\n")


def settled(arm_dir: str) -> None:
    """The attempt's figures are written: the arm is finished, not in flight."""
    path = os.path.join(arm_dir, ATTEMPT)
    if os.path.exists(path):
        os.remove(path)


def base_of(arm_dir: str) -> str:
    """The commit this arm's work is measured against, as `prepare` recorded it."""
    try:
        with open(os.path.join(arm_dir, SNAPSHOT), encoding="utf-8") as handle:
            return json.load(handle)["commit"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ReplayError("%s holds no readable %s: move the arm aside and run it again"
                          % (arm_dir, SNAPSHOT)) from error


def host_of(args: argparse.Namespace) -> Dict[str, Any]:
    """The host binary a live arm runs, the version it names and the arguments it gets. A dry run starts none."""
    try:
        words = shlex.split(args.claude_args)
    except ValueError as error:
        raise ReplayError("--claude-args does not split into words: %s" % error) from error
    if args.dry_run:
        return {"claude": "", "claude_args": words, "claude_version": ""}
    found = shutil.which(os.path.expanduser(args.claude))
    if not found:
        raise ReplayError("%s is not on PATH and is no executable file: a live arm needs the host binary (--claude PATH), "
                          "a --dry-run one does not" % args.claude)
    if not args.model:  # the machine's default can move between two arms, and nothing would record that it did
        raise ReplayError("a live arm needs --model: two arms on an unnamed default cannot be shown to match")
    found = os.path.abspath(found)  # the session starts in the arm's checkout
    try:
        version = run([found, "--version"])
    except OSError as error:
        raise ReplayError("%s could not be started: %s" % (found, error)) from error
    if version.returncode != 0 or not text(version).strip():
        raise ReplayError("%s --version named no version (exit %d)" % (found, version.returncode))
    return {"claude": found, "claude_args": words, "claude_version": text(version).strip()}


def run_arm(args: argparse.Namespace) -> Dict[str, Any]:
    """One arm, end to end: refused or run, its figures written beside it."""
    began = time.time()
    # Before any folder is made: a live arm with no host binary would otherwise leave half an arm behind.
    host = host_of(args)
    held = prepare(args.arm, args)
    attempt(held["arm_dir"], args, held["came"])
    checkout, plugin = held["checkout"], held["plugin"]
    log = os.path.join(held["arm_dir"], "run.log")
    command, before = [], runs(checkout)
    if args.dry_run:
        stub_session(checkout, plugin, seed(checkout, plugin))
    else:
        command = live_session(checkout, plugin, args, host, log)
    name = created(checkout, before)
    stats = collect(checkout, plugin, name)
    units = accepted_units(stats, os.path.join(checkout, ".swarm", name))
    suite = judged(checkout, held["base"], held["suite"])
    record = {"arm": args.arm, "ref": args.ref, "commit": held["came"]["commit"],
              "plugin_tree": held["came"]["plugin_tree"], "dry_run": bool(args.dry_run), "model": args.model,
              "claude_args": host["claude_args"], "claude_version": host["claude_version"], "timeout": args.timeout,
              "title": TITLE, "digest": held["digest"], "brief": brief_of(held["files"]),
              "snapshot": {"digest": held["digest"], "commit": held["base"], "files": held["files"]},
              "claude": command, "started_at": int(began), "elapsed_seconds": round(time.time() - began, 1),
              "figures": figures(stats, units),
              "acceptance": acceptance(checkout, held["base"], stats, units, suite), "stats": stats}
    path = os.path.join(held["arm_dir"], "stats.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1)
        handle.write("\n")
    settled(held["arm_dir"])
    return record


def reconstruction_saving(rows: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    """What the replacements cost against what they shed, over the rows that can pay for both.

    A successor that never made a substantive command has no ramp-up to price (the board leaves its `tokens`
    empty), so counting its predecessor's shed would invent a saving: it is counted as unpriced instead.
    """
    priced = [row for row in rows
              if type(row.get("shed")) is int and type(row.get("tokens")) is int]
    shed = sum(row["shed"] for row in priced)
    successor = sum(row["tokens"] for row in priced)
    return {"replacement_count": len(rows), "priced": len(priced), "unpriced": len(rows) - len(priced),
            "shed": shed, "successor": successor, "saving": shed - successor}


def misread(record: Any) -> str:
    """The first field of RECORD the report cannot read, or "" when it can read them all."""
    if not isinstance(record, dict):
        return "the record"
    for name, kind in RECORD.items():
        if type(record.get(name)) is not kind:
            return name
    for name, kind in ACCEPTANCE.items():
        if type(record["acceptance"].get(name)) is not kind:
            return "acceptance." + name
    rows = record["stats"].get("reconstruction") or []
    if type(rows) is not list or not all(isinstance(row, dict) for row in rows):
        return "stats.reconstruction"
    kept = record.get("figures") or {}
    if type(kept) is not dict:
        return "figures"
    for name in FIGURES if kept else ():
        entry = kept.get(name)
        if not isinstance(entry, dict) or type(entry.get("value")) not in (int, float, type(None)):
            return "figures." + name
    return ""


def arms(home: str) -> List[Dict[str, Any]]:
    """Every arm folder under HOME, with its record or the reason it has none."""
    found = []
    if not os.path.isdir(home):
        raise ReplayError("%s is no replay home: run an arm first" % home)
    for name in sorted(os.listdir(home)):
        if not ARM_NAME.fullmatch(name) or not os.path.isdir(os.path.join(home, name)):
            continue
        folder = os.path.join(home, name)
        path = os.path.join(folder, "stats.json")
        mark = os.path.join(folder, ATTEMPT)
        if os.path.exists(mark):
            # Whatever is on disk belongs to an earlier attempt; this one never landed its own figures.
            kept = ", and the stats.json beside it is an earlier run's" if os.path.exists(path) else ""
            found.append({"arm": name, "missing": path,
                          "why": "the attempt in %s never wrote its figures%s" % (mark, kept)})
            continue
        if not os.path.exists(path):
            found.append({"arm": name, "missing": path})
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, ValueError):
            found.append({"arm": name, "missing": path, "why": "%s is unreadable" % path})
            continue
        wrong = misread(record)
        if wrong:
            found.append({"arm": name, "missing": path,
                          "why": "%s is unreadable: %s is missing or of the wrong type" % (path, wrong)})
            continue
        record["arm"] = name  # the folder's name is the one that is unique
        found.append(record)
    if not found:
        raise ReplayError("%s holds no arm: `run` one first" % home)
    return found


def priced(record: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """A record's two priced figures, recomputing them for a record written before they were kept."""
    if record.get("figures"):
        return record["figures"]
    return figures(record["stats"], record["acceptance"]["accepted_units"])


def shortfalls(record: Dict[str, Any]) -> List[Tuple[str, str]]:
    """What RECORD misses measured against nobody, each as a verdict and its reason: [] is an arm fit to be compared."""
    if "missing" in record:
        return [(FAIL, record.get("why") or "no %s" % record["missing"])]
    mine, found = record["acceptance"], []
    if not mine["verified"]:
        found.append((FAIL, "the run did not land a verified unit (status %s, %d accepted, suite exit %s)"
                      % (mine.get("status"), mine["accepted_units"], mine["suite"].get("exit_code"))))
    return found + [(INCONCLUSIVE, "%s has no figure" % WORDS[key]) for key in FIGURES
                    if priced(record)[key]["value"] is None]


def compare(arm: Dict[str, Any], baseline: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Every way ARM misses the bar BASELINE sets, each as a verdict and its reason: [] is a pass. The baseline itself is
    only checked for being usable."""
    found, unusable = shortfalls(arm), shortfalls(baseline)
    if arm is baseline or "missing" in arm:
        return found
    saving = reconstruction_saving(arm["stats"].get("reconstruction") or [])
    if not saving["priced"]:
        found.append((INCONCLUSIVE, "no replacement could be priced: %s row(s), %s with no ramp-up to measure"
                      % (saving["replacement_count"], saving["unpriced"])))
    elif saving["saving"] <= 0:
        found.append((FAIL, "reconstruction saving is %s over %s priced replacement(s)"
                      % (saving["saving"], saving["priced"])))
    if unusable:
        return [*found, (INCONCLUSIVE, "the baseline is not usable: " + "; ".join(why for _, why in unusable))]
    differs = [(INCONCLUSIVE, "a different %s (%s, baseline %s)" % (word, arm.get(key), baseline.get(key)))
               for key, word in {"digest": "snapshot", **HOST}.items() if arm.get(key) != baseline.get(key)]
    if differs:
        return found + differs
    mine_priced, their_priced = priced(arm), priced(baseline)
    for key, word in WORDS.items():
        mine_value, their_value = mine_priced[key]["value"], their_priced[key]["value"]
        if mine_value is not None and mine_value > their_value:
            derived = " (computed by the rig)" if "rig" in (mine_priced[key].get("source"), their_priced[key].get("source")) else ""
            found.append((FAIL, "%s %s is above the baseline's %s%s" % (word, mine_value, their_value, derived)))
    return found


def verdict_of(verdicts: Sequence[str]) -> str:
    """The one word for VERDICTS: a failure outranks what nobody could measure."""
    return next((word for word in (FAIL, INCONCLUSIVE) if word in verdicts), PASS)


def cell(value: Optional[int]) -> str:
    return "-" if value is None else "{:,}".format(value)


def priced_cell(entry: Dict[str, Any], percent: bool = False) -> str:
    """One priced figure as the table shows it, starred when the rig computed it instead of the arm's board."""
    value = entry.get("value")
    if value is None:
        return "-"
    shown = "%d%%" % round(100 * value) if percent else cell(value)
    return shown + ("*" if entry.get("source") == "rig" else "")


def printed(heads: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """HEADS over ROWS, each column as wide as its widest cell."""
    table = [list(heads), *[list(row) for row in rows]]
    widths = [max(len(line[index]) for line in table) for index in range(len(heads))]
    return "\n".join("  ".join(value.ljust(widths[index]) for index, value in enumerate(line)).rstrip()
                     for line in table)


def report(home: str, baseline: str = DEFAULT_BASELINE) -> Dict[str, Any]:
    """The four acceptance numbers per arm, side by side, and the bar they are checked against."""
    found = arms(home)
    by_name = {record["arm"]: record for record in found}
    if baseline not in by_name:
        raise ReplayError("no arm named %r under %s: the report needs the arm the others are measured against (%s)"
                          % (baseline, home, ", ".join(sorted(by_name))))
    # A baseline that holds no figures is a verdict, not a crash: nothing can be measured against it, so every other arm
    # is inconclusive and the table says why.
    reference = by_name[baseline]
    # A scripted arm is a stub session, not a swarm: its figures prove the rig, and mixing the two kinds in one table
    # would dress a stub's numbers up as evidence about a plugin.
    staged = {bool(record.get("dry_run")) for record in found if "missing" not in record}
    mixed = len(staged) > 1
    rows, verdicts = [], []
    for record in found:
        scripted = bool(record.get("dry_run"))
        found_short = compare(record, reference)
        if mixed and "missing" not in record:
            found_short.append((INCONCLUSIVE, "the arms mix scripted and live runs, which is no comparison"))
        verdict = verdict_of([word for word, _ in found_short])
        verdicts.append({"arm": record["arm"], "ok": verdict == PASS, "verdict": verdict, "dry_run": scripted,
                         "why": [why for _, why in found_short]})
        if "missing" in record:
            rows.append([record["arm"], "-", "-", "-", "-", "-", "-", "NO STATS"])
            continue
        saving = reconstruction_saving(record["stats"].get("reconstruction") or [])
        rows.append([record["arm"], "scripted" if scripted else "live", record["commit"][:8],
                     record["acceptance"]["output_sha256"][:8],
                     priced_cell(priced(record)["tokens_per_accepted_milestone"]),
                     priced_cell(priced(record)["rework_rate"], percent=True),
                     "-" if not saving["priced"] else "%s -> %s = %s%s"
                     % (cell(saving["shed"]), cell(saving["successor"]), "{:+,}".format(saving["saving"]),
                        " (%d unpriced)" % saving["unpriced"] if saving["unpriced"] else ""), verdict])
    heads = ("arm", "mode", "commit", "output", "tokens per accepted milestone", "rework rate",
             "reconstruction (shed -> successor)", "verdict")
    digests = {record.get("digest") for record in found if "missing" not in record}
    lines = ["four-arm replay against %s" % baseline,
             "snapshot %s%s" % (", ".join(sorted(digests)) if digests else "none",
                                " (identical in every arm)" if len(digests) == 1 else " (THE ARMS ARE NOT COMPARABLE)"),
             "mode: " + ("scripted stub sessions: every figure below is the rig's, not a swarm's" if staged == {True}
                         else "MIXED scripted and live arms: no experiment, the table is void" if mixed
                         else "live sessions"),
             "bar: " + BAR,
             "n=1: each arm is one run, so every figure is one sample; the output hash is information, not a criterion",
             "", printed(heads, rows), ""]
    derived = [(record["arm"], WORDS[key]) for record in found if "missing" not in record
               for key in FIGURES if (priced(record).get(key) or {}).get("source") == "rig"]
    if derived:
        lines.append("* the rig's arithmetic, not that arm's board: " + "; ".join(
            "%s on %s" % (word, arm) for arm, word in derived))
    lines += ["%s %s: %s" % (one["verdict"], one["arm"], "; ".join(one["why"])) for one in verdicts if not one["ok"]]
    overall = verdict_of([one["verdict"] for one in verdicts])
    if overall == PASS and len(found) == 1:
        overall = INCONCLUSIVE
        lines.append("INCONCLUSIVE: the baseline is the only arm, so nothing was compared")
    elif overall == PASS:
        lines.append("PASS: every arm met the bar")
    return {"ok": overall == PASS, "verdict": overall, "baseline": baseline, "arms": found, "scripted": staged == {True},
            "mixed": mixed, "verdicts": verdicts, "text": "\n".join(lines)}


def parser() -> argparse.ArgumentParser:
    found = argparse.ArgumentParser(prog="replay.py", description=__doc__.split("\n\n")[0])
    subs = found.add_subparsers(dest="what", required=True)
    one = subs.add_parser("run", help="replay one arm of the task")
    one.add_argument("--arm", required=True, help="the arm's name, and its folder under the home")
    one.add_argument("--ref", default="HEAD", help="the commit that supplies the plugin (default HEAD)")
    one.add_argument("--dry-run", action="store_true", help="scripted stub session: proves the rig, not the swarm")
    one.add_argument("--force", action="store_true",
                     help="re-pin a changed digest or materialize a new commit, freezing the arm's old attempt "
                          "whole under frozen-<epoch>-<random>/")
    one.add_argument("--home", default=DEFAULT_HOME, help="where arms live (default %s)" % DEFAULT_HOME)
    one.add_argument("--task", default=TASK, help="the pinned task folder (default this folder's task/)")
    one.add_argument("--repo", default=REPO, help="the checkout that holds the arms' plugin")
    one.add_argument("--claude", default=CLAUDE, metavar="PATH",
                     help="the host binary a live arm runs (default %s on PATH)" % CLAUDE)
    one.add_argument("--model", default="", help="the session's model, recorded (a live arm needs it)")
    one.add_argument("--timeout", type=int, default=3600, help="seconds before the session is killed")
    one.add_argument("--claude-args", default="", help="extra arguments for claude, shlex-split")
    both = subs.add_parser("report", help="compare every arm's figures against the baseline")
    both.add_argument("--home", default=DEFAULT_HOME, help="where arms live (default %s)" % DEFAULT_HOME)
    both.add_argument("--baseline", default=DEFAULT_BASELINE, help="the arm the others are measured against")
    both.add_argument("--json", action="store_true", help="the verdicts as JSON, for a later reader")
    return found


def main(argv: Sequence[str]) -> int:
    args = parser().parse_args(list(argv))
    try:
        if args.what == "run":
            record = run_arm(args)
            print("wrote %s for arm %s (digest %s)" % (os.path.join(args.home, args.arm, "stats.json"),
                                                       record["arm"], record["digest"]))
            landed = record["acceptance"]
            print("%s: status %s, %d accepted, suite exit %s" % (
                "verified" if landed["verified"] else "NOT VERIFIED", landed["status"], landed["accepted_units"],
                landed["suite"]["exit_code"]))
            if os.path.isdir(os.path.join(args.home, DEFAULT_BASELINE)):
                print(report(args.home, DEFAULT_BASELINE)["text"])
            return 0
        done = report(args.home, args.baseline)
        print(json.dumps(done["verdicts"], indent=1) if args.json else done["text"])
        return EXITS[done["verdict"]]
    except ReplayError as refusal:
        sys.stderr.write("replay.py: %s\n" % refusal)
        return 2


if __name__ == "__main__":
    # The live session has its own process group, so a signal that ends this process has to pass through the cleanup.
    for number in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) != signal.SIG_IGN:  # nohup
            signal.signal(number, lambda got, _frame: sys.exit(128 + got))
    sys.exit(main(sys.argv[1:]))
