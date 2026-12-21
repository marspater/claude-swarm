#!/usr/bin/env python3
"""Replay one fixed task across swarm arms and prove the arms were comparable.

    replay.py run --arm NAME --ref REF [--dry-run] [--force] [--home DIR] [--model ID] [--timeout S]
    replay.py report [--home DIR] [--baseline NAME] [--json]

Phase 4 measures the 0.8.0 arms against 0.7.0 on the same work: identical verified output, no more tokens per
accepted milestone, no higher rework rate, and a positive reconstruction saving. A hand-run comparison cannot
survive review, so this rig owns it:

* The task is fixed. `task/` holds the brief (`TASK.md`) and the project it starts from; the rig copies that
  project into a scratch checkout under `<home>/<arm>/checkout`, commits it there, and never touches the
  plugin's own checkout (a live `accept` commits whatever is uncommitted, so a run in this repository would
  eat the developer's work).
* The arm is a commit. The plugin is materialized from `<repo>:<ref>/plugins/swarm` into
  `<home>/<arm>/plugin` and loaded with `--plugin-dir`, so each arm runs its own board and hooks over the same
  task.
* The identity is pinned. `digest` covers the brief and every file of the starting project, byte for byte.
  It is written into `<home>/<arm>/pin.json` on the first run and into every `stats.json`; a later run whose
  digest differs from the pin refuses to start, because two arms with different digests were never the same
  experiment. The materialized plugin is stamped with the commit it came from, so a cached plugin can never
  answer for another commit, and an attempt writes `attempt.json` until its own figures land: a replacement run
  that dies is unfinished, never the pass it replaced. `--force` freezes the whole previous attempt under
  `frozen-<epoch>/` rather than deleting it.
* The figures are the engine's own. `board.py <checkout>/.swarm stats --runs=1 --json` runs the arm's own
  board, and the four acceptance numbers come out of that row, not out of this script's arithmetic.

A live session is `claude -p` only: interactive pty sessions fail on this Mac with a credit error. Nothing here
runs a swarm by itself; `run` without `--dry-run` starts one and takes as long as the task takes.

`--dry-run` exercises the whole rig — checkout, seed, digest, stats collection, report — against a scripted
stub session that drives the real board CLI through a closed run with a replacement to price. It proves the rig,
not the swarm, and it finishes in seconds.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
# This rig's whole job is running git, tar, board.py and claude as processes: argv only, never a shell.
import subprocess  # nosec B404
import sys
import time
from typing import TYPE_CHECKING, Dict, List, Optional, Sequence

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
TITLE = "Replay: fix stats.py"
# A snapshot identity is content, not a commit: the same files on any machine in any order hash the same.
SNAPSHOT_DOMAIN = b"swarm-replay-snapshot-v1\n"
BAR = ("identical verified output, tokens per accepted milestone no higher than the baseline, rework rate no "
       "higher than the baseline, and a positive reconstruction saving")
ARM_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
# A throwaway replay repo is the one place a pinned identity belongs: the arms are compared by content, and a commit
# made with this Mac's own identity would put a real person's name on a synthetic snapshot.
REPLAY_IDENTITY = ("-c", "user.name=swarm replay", "-c", "user.email=replay@swarm.invalid",
                   "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "init.defaultBranch=main")
CLAUDE = "claude"
# The two figures the bar reads off a run row, by the names the board gives them.
FIGURES = ("tokens_per_accepted_milestone", "rework_rate")
WORDS = {"tokens_per_accepted_milestone": "tokens per accepted milestone", "rework_rate": "rework rate"}
# What an arm's folder records about itself: the pin guards the snapshot, the plugin stamp the commit, and the attempt
# marker the run in flight.
PIN = "pin.json"
PLUGIN_STAMP = "plugin.json"
ATTEMPT = "attempt.json"
SNAPSHOT = "snapshot.json"
# A run generates caches that are not its output. Bytecode carries the absolute source path, so the same fix hashed
# from two arm folders would hash differently.
CACHES = frozenset(("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"))
PROMPT = ("/swarm:swarm Read TASK.md and do exactly what it says. The test suite named there is the acceptance "
          "check. Leave the fix applied in the working tree when you close the run.")


class ReplayError(Exception):
    """A refusal: the rig will not run, because the state it found is not the state it pinned."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(cmd: Sequence[str], cwd: Optional[str] = None, stdin: Optional[bytes] = None,
        timeout: Optional[float] = None, env: Optional[Dict[str, str]] = None) -> "CompletedProcess":
    """CMD as a finished process. Never raises on a non-zero exit: the caller names what a failure means."""
    return subprocess.run(list(cmd), cwd=cwd, input=stdin,  # nosec B603
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=env)


def text(done: "CompletedProcess") -> str:
    return done.stdout.decode("utf-8", "replace")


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


def materialize(repo: str, ref: str, dest: str) -> str:
    """The plugin at REF, unpacked under DEST/plugins/swarm, so a session can be pointed at exactly that arm."""
    if os.path.exists(dest):
        raise ReplayError("%s already exists: one plugin per arm, move the old one aside" % dest)
    os.makedirs(dest)
    archive = run(["git", "archive", "--format=tar", ref, "plugins/swarm"], cwd=repo)
    if archive.returncode != 0:
        raise ReplayError("git archive %s failed: %s" % (ref, archive.stderr.decode("utf-8", "replace").strip()))
    untar = run(["tar", "-x", "-C", dest], stdin=archive.stdout)
    if untar.returncode != 0:
        raise ReplayError("unpacking the plugin at %s failed: %s" % (ref, untar.stderr.decode("utf-8", "replace").strip()))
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
    git(dest, *REPLAY_IDENTITY, "add", "-A")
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
    printed = board(checkout, plugin, ".swarm/replay", "init", TITLE, "close=coordinator")
    # Init prints the run folder as an absolute path; the folder is found by what it is rather than by its position, so
    # anything else the board prints on the same stream cannot be mistaken for it.
    for line in reversed(printed.strip().splitlines()):
        if os.path.isdir(line.strip()):
            return line.strip()
    raise ReplayError("board.py init printed no run folder: %r" % printed.strip())


def stub_session(checkout: str, plugin: str, run: str) -> None:
    """The scripted arm: a real board run, worked by hand, so the rig can be proven without a swarm on the clock.

    It is a closed run with a worker, a verifier, a failed verdict, one replacement that sheds context and a
    successor that ramps back up, which is every figure the report reads. The fix it "makes" is a real edit, so
    the output digest is a real diff.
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
    with open(os.path.join(checkout, "stats.py"), "a", encoding="utf-8") as handle:
        handle.write("\n\ndef _replay_stub():\n    return 'the stub session was here'\n")
    board(checkout, plugin, run, "replace", "w", "w2", "role=worker", "paths=stats.py", "model=sonnet")
    board(checkout, plugin, run, "event", "step", json.dumps({"actor": "w2", "charged": 24000, "held": 62000}))
    board(checkout, plugin, run, "post", "w2", "--no-ask", "stats.py fixed, suite green.")
    with open(candidate, "w", encoding="utf-8") as handle:
        json.dump({"candidate": "c1", "accepted": True}, handle)
    board(checkout, plugin, run, "read", "coordinator")
    board(checkout, plugin, run, "close")


def live_session(checkout: str, plugin: str, args: argparse.Namespace, log: str) -> List[str]:
    """Run the arm's swarm headlessly on the pinned task; the command it ran, for the record."""
    cmd = [shutil.which(CLAUDE) or CLAUDE, "-p", "--plugin-dir", plugin, "--dangerously-skip-permissions",
           *shlex.split(args.claude_args)]
    if args.model:
        cmd += ["--model", args.model]
    cmd.append(PROMPT)
    began = time.time()
    with open(log, "wb") as handle:
        try:
            # The argv is built here; --claude-args adds only what the operator typed on the command line.
            done = subprocess.run(cmd, cwd=checkout, stdout=handle,  # nosec B603
                                  stderr=subprocess.STDOUT, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            raise ReplayError("the session ran past %d s; its output is in %s" % (args.timeout, log)) from None
    if done.returncode != 0:
        raise ReplayError("the session exited %d; its output is in %s" % (done.returncode, log))
    print("session finished in %ds" % (time.time() - began))
    return cmd


def collect(checkout: str, plugin: str) -> Dict:
    """The run's figures, from the arm's own board: `stats --runs=1 --json`, its one run row."""
    printed = board(checkout, plugin, ".swarm", "stats", "--runs=1", "--json")
    try:
        rows = json.loads(printed).get("runs") or []
    except (ValueError, AttributeError):
        raise ReplayError("board.py stats printed no JSON record") from None
    if not rows:
        raise ReplayError("board.py stats found no run under %s/.swarm" % checkout)
    return rows[0]


def run_folder(checkout: str) -> str:
    """The run this arm made: the newest folder under its `.swarm`, or "" when it left none."""
    root = os.path.join(checkout, ".swarm")
    if not os.path.isdir(root):
        return ""
    made = sorted(name for name in os.listdir(root)
                  if not name.startswith(".") and name != "archive" and os.path.isdir(os.path.join(root, name)))
    return os.path.join(root, made[-1]) if made else ""


def accepted_units(stats: Dict, folder: str) -> int:
    """What the run produced, priced: the board's own count, or the landed candidate a board before 0.8.0 recorded.

    0.7.0 emits no `accepted_units` at all, and its runs predate milestones: what it did land is in the run's own
    `verification.json`, which is a record rather than prose, so it is read there instead of guessed.
    """
    units = stats.get("accepted_units")
    if type(units) is int:
        return units
    try:
        with open(os.path.join(folder, "verification.json"), encoding="utf-8") as handle:
            table = json.load(handle)
    except (OSError, ValueError):
        return 0
    return 1 if isinstance(table, dict) and table.get("accepted") is True else 0


def figures(stats: Dict, units: int) -> Dict[str, Dict]:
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


def acceptance(checkout: str, base: str, stats: Dict, units: int) -> Dict:
    """What the arm produced and whether it was accepted: the patch's own hash, and the run's landed unit."""
    diff = run(["git", "diff", "--no-color", "--no-ext-diff", base, "--", ".", ":(exclude).swarm",
                *cache_excludes()], cwd=checkout)
    if diff.returncode != 0:
        raise ReplayError("git diff against the snapshot failed: %s" % diff.stderr.decode("utf-8", "replace").strip())
    changed = [name for name in git(checkout, "diff", "--name-only", base, "--", ".", ":(exclude).swarm",
                                    *cache_excludes()).splitlines()
               if name and not generated(name)]
    # Untracked files are part of the work too, except the caches a run leaves behind: their contents join the
    # patch's hash, in one stable order.
    loose = [name for name in git(checkout, "ls-files", "--others", "--exclude-standard", "--", ".",
                                  ":(exclude).swarm").splitlines() if name and not generated(name)]
    for name in loose:
        changed.append(name)
        with open(os.path.join(checkout, name), "rb") as handle:
            diff.stdout += b"\n+++ untracked " + name.encode() + b"\n" + handle.read()
    return {"verified": stats.get("status") == "closed" and units >= 1,
            "status": stats.get("status"), "accepted_units": units,
            "output_sha256": sha256_bytes(diff.stdout), "files_changed": sorted(changed)}


def pinned(arm_dir: str, identity: str, force: bool) -> bool:
    """Bind this arm to IDENTITY once, and say whether this call moved the pin. A different snapshot, brief or
    starting project on a later run is a refusal unless FORCE, which re-pins."""
    path = os.path.join(arm_dir, PIN)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as handle:
                before = json.load(handle)
        except (OSError, ValueError):
            raise ReplayError("%s is unreadable: delete it to re-pin this arm" % path) from None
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


def cached_plugin(arm_dir: str) -> Optional[Dict]:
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
    """Move everything an earlier attempt left, its checkout and its figures included, into frozen-<epoch>/.

    The arm then holds nothing but a pin, so a replacement attempt that dies before writing its own figures cannot
    be read as the pass it replaced.
    """
    frozen = os.path.join(arm_dir, "frozen-%d" % int(time.time()))
    os.makedirs(frozen)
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


def prepare(arm: str, args: argparse.Namespace) -> Dict:
    """Every refusal first, then the arm's folder: its pin, its checkout and its plugin."""
    if not ARM_NAME.fullmatch(arm):
        raise ReplayError("%r is no arm name: lowercase letters, digits, dot, dash and underscore" % arm)
    home = os.path.abspath(args.home)
    if inside(home, REPO):
        raise ReplayError("%s sits inside the plugin checkout: a live run's `accept` would commit this repo's "
                          "uncommitted work, so the rig keeps its arms under %s" % (home, DEFAULT_HOME))
    files = snapshot(args.task)
    came = resolve(args.repo, args.ref)
    identity = digest(files)
    arm_dir = os.path.join(home, arm)
    os.makedirs(arm_dir, exist_ok=True)
    pinned_arm(arm_dir, identity, came, args)
    checkout = prepared_checkout(arm_dir, args.task, identity, files)
    plugin = prepared_plugin(arm_dir, args.repo, came, args.ref)
    return {"home": home, "arm_dir": arm_dir, "checkout": checkout, "plugin": plugin, "files": files,
            "digest": identity, "came": came, "base": base_of(arm_dir)}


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
    except (OSError, ValueError, KeyError):
        raise ReplayError("%s holds no readable %s: move the arm aside and run it again"
                          % (arm_dir, SNAPSHOT)) from None


def run_arm(args: argparse.Namespace) -> Dict:
    """One arm, end to end: refused or run, its figures written beside it."""
    began = time.time()
    # Before any folder is made: a live arm with no host binary would otherwise leave half an arm behind.
    if not args.dry_run and not shutil.which(CLAUDE):
        raise ReplayError("%s is not on PATH: a live arm needs the host binary, a --dry-run one does not" % CLAUDE)
    held = prepare(args.arm, args)
    attempt(held["arm_dir"], args, held["came"])
    checkout, plugin = held["checkout"], held["plugin"]
    log = os.path.join(held["arm_dir"], "run.log")
    command = []
    if args.dry_run:
        stub_session(checkout, plugin, seed(checkout, plugin))
    else:
        command = live_session(checkout, plugin, args, log)
    stats = collect(checkout, plugin)
    units = accepted_units(stats, run_folder(checkout))
    record = {"arm": args.arm, "ref": args.ref, "commit": held["came"]["commit"],
              "plugin_tree": held["came"]["plugin_tree"], "dry_run": bool(args.dry_run), "model": args.model,
              "title": TITLE, "digest": held["digest"], "brief": brief_of(held["files"]),
              "snapshot": {"digest": held["digest"], "commit": held["base"], "files": held["files"]},
              "claude": command, "started_at": int(began), "elapsed_seconds": round(time.time() - began, 1),
              "figures": figures(stats, units),
              "acceptance": acceptance(checkout, held["base"], stats, units), "stats": stats}
    path = os.path.join(held["arm_dir"], "stats.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1)
        handle.write("\n")
    settled(held["arm_dir"])
    return record


def reconstruction_saving(rows: Sequence[Dict]) -> Dict[str, Optional[int]]:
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


def arms(home: str) -> List[Dict]:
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
            found.append({"arm": name, "missing": path, "why": "unreadable"})
            continue
        record["arm"] = record.get("arm") or name
        found.append(record)
    if not found:
        raise ReplayError("%s holds no arm: `run` one first" % home)
    return found


def priced(record: Dict) -> Dict[str, Dict]:
    """A record's two priced figures, recomputing them for a record written before they were kept."""
    if record.get("figures"):
        return record["figures"]
    stats = record.get("stats") or {}
    units = (record.get("acceptance") or {}).get("accepted_units") or 0
    return figures(stats, units)


def compare(arm: Dict, baseline: Dict) -> List[str]:
    """Every way ARM misses the bar BASELINE sets, in the bar's own words: [] is a pass."""
    mine, theirs = arm.get("acceptance") or {}, baseline.get("acceptance") or {}
    mine_stats = arm.get("stats") or {}
    why = []
    if arm.get("digest") != baseline.get("digest"):
        why.append("a different snapshot (%s, baseline %s)" % (arm.get("digest"), baseline.get("digest")))
    if mine.get("output_sha256") != theirs.get("output_sha256"):
        why.append("output differs from the baseline (%s, baseline %s)"
                   % (str(mine.get("output_sha256"))[:12], str(theirs.get("output_sha256"))[:12]))
    if not mine.get("verified"):
        why.append("the run did not land a verified unit (status %s)" % (mine.get("status"),))
    mine_priced, their_priced = priced(arm), priced(baseline)
    for key, word in WORDS.items():
        mine_value, their_value = mine_priced[key]["value"], their_priced[key]["value"]
        if type(mine_value) not in (int, float) or type(their_value) not in (int, float):
            why.append("%s has no figure to compare (this arm %s, baseline %s)" % (word, mine_value, their_value))
        elif mine_value > their_value:
            derived = " (computed by the rig)" if "rig" in (mine_priced[key]["source"], their_priced[key]["source"]) else ""
            why.append("%s %s is above the baseline's %s%s" % (word, mine_value, their_value, derived))
    saving = reconstruction_saving(mine_stats.get("reconstruction") or [])
    if not saving["priced"]:
        why.append("no replacement could be priced: %s row(s), %s with no ramp-up to measure"
                   % (saving["replacement_count"], saving["unpriced"]))
    elif saving["saving"] <= 0:
        why.append("reconstruction saving is %s over %s priced replacement(s)"
                   % (saving["saving"], saving["priced"]))
    return why


def cell(value: Optional[int]) -> str:
    return "-" if value is None else "{:,}".format(value)


def priced_cell(entry: Dict, percent: bool = False) -> str:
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


def report(home: str, baseline: str = DEFAULT_BASELINE) -> Dict:
    """The four acceptance numbers per arm, side by side, and the bar they are checked against."""
    found = arms(home)
    by_name = {record["arm"]: record for record in found}
    if baseline not in by_name:
        raise ReplayError("no arm named %r under %s: the report needs the arm the others are measured against (%s)"
                          % (baseline, home, ", ".join(sorted(by_name))))
    # A baseline that holds no figures is a verdict, not a crash: nothing can be measured against it, so every arm
    # fails and the table says why.
    reference = by_name[baseline]
    # A scripted arm is a stub session, not a swarm: its figures prove the rig, and mixing the two kinds in one table
    # would dress a stub's numbers up as evidence about a plugin.
    staged = {bool(record.get("dry_run")) for record in found if "missing" not in record}
    mixed = len(staged) > 1
    rows, verdicts = [], []
    for record in found:
        scripted = bool(record.get("dry_run"))
        if "missing" in record:
            rows.append([record["arm"], "-", "-", "-", "-", "-", "-", "NO STATS"])
            verdicts.append({"arm": record["arm"], "ok": False, "dry_run": scripted,
                             "why": [record.get("why") or "no %s" % record["missing"]]})
            continue
        stats = record.get("stats") or {}
        saving = reconstruction_saving(stats.get("reconstruction") or [])
        why = compare(record, reference)
        if mixed:
            why = why + ["the arms mix scripted and live runs, which is no comparison"]
        rows.append([record["arm"], "scripted" if scripted else "live", str(record.get("commit"))[:8],
                     str((record.get("acceptance") or {}).get("output_sha256"))[:8],
                     priced_cell(priced(record)["tokens_per_accepted_milestone"]),
                     priced_cell(priced(record)["rework_rate"], percent=True),
                     "-" if not saving["priced"] else "%s -> %s = +%s%s"
                     % (cell(saving["shed"]), cell(saving["successor"]), cell(saving["saving"]),
                        " (%d unpriced)" % saving["unpriced"] if saving["unpriced"] else ""),
                     "PASS" if not why else "FAIL"])
        verdicts.append({"arm": record["arm"], "ok": not why, "dry_run": scripted, "why": why})
    heads = ("arm", "mode", "commit", "output", "tokens per accepted milestone", "rework rate",
             "reconstruction (shed -> successor)", "verdict")
    digests = {record.get("digest") for record in found if "missing" not in record}
    lines = ["four-arm replay against %s" % baseline,
             "snapshot %s%s" % (", ".join(sorted(digests)) if digests else "none",
                                " (identical in every arm)" if len(digests) == 1 else " (THE ARMS ARE NOT COMPARABLE)"),
             "mode: " + ("scripted stub sessions: every figure below is the rig's, not a swarm's" if staged == {True}
                         else "MIXED scripted and live arms: no experiment, the table is void" if mixed
                         else "live sessions"),
             "bar: " + BAR, "", printed(heads, rows), ""]
    derived = [(record["arm"], WORDS[key]) for record in found if "missing" not in record
               for key in FIGURES if (priced(record).get(key) or {}).get("source") == "rig"]
    if derived:
        lines.append("* the rig's arithmetic, not that arm's board: " + "; ".join(
            "%s on %s" % (word, arm) for arm, word in derived))
    failed = [(record["arm"], record["why"]) for record in verdicts if not record["ok"]]
    for name, why in failed:
        lines.append("FAIL %s: %s" % (name, "; ".join(why)))
    if not failed:
        lines.append("PASS: every arm met the bar")
    return {"ok": not failed, "baseline": baseline, "arms": found, "scripted": staged == {True}, "mixed": mixed,
            "verdicts": verdicts, "text": "\n".join(lines)}


def parser() -> argparse.ArgumentParser:
    found = argparse.ArgumentParser(prog="replay.py", description=__doc__.split("\n\n")[0])
    subs = found.add_subparsers(dest="what", required=True)
    one = subs.add_parser("run", help="replay one arm of the task")
    one.add_argument("--arm", required=True, help="the arm's name, and its folder under the home")
    one.add_argument("--ref", default="HEAD", help="the commit that supplies the plugin (default HEAD)")
    one.add_argument("--dry-run", action="store_true", help="scripted stub session: proves the rig, not the swarm")
    one.add_argument("--force", action="store_true",
                     help="re-pin a changed digest or materialize a new commit, freezing the arm's old attempt "
                          "whole under frozen-<epoch>/")
    one.add_argument("--home", default=DEFAULT_HOME, help="where arms live (default %s)" % DEFAULT_HOME)
    one.add_argument("--task", default=TASK, help="the pinned task folder (default this folder's task/)")
    one.add_argument("--repo", default=REPO, help="the checkout that holds the arms' plugin")
    one.add_argument("--model", default="", help="the session's model, recorded")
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
            if os.path.isdir(os.path.join(args.home, DEFAULT_BASELINE)):
                print(report(args.home, DEFAULT_BASELINE)["text"])
            return 0
        done = report(args.home, args.baseline)
        print(json.dumps(done["verdicts"], indent=1) if args.json else done["text"])
        return 0 if done["ok"] else 1
    except ReplayError as refusal:
        sys.stderr.write("replay.py: %s\n" % refusal)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
