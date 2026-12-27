"""Runs board.py and verify.py for the tests: inside this process when it is safe, as a process of its own otherwise.

A test calls the board hundreds of times, and a fresh interpreter for each call was most of the suite's time. The
command's `main(argv)` keeps no state between calls, so one imported copy answers them all. A call from any thread
but the main one stays a real process: those tests are about two commands at once, and output is captured per
process, not per thread. `SWARM_TEST_PROCESSES=1` makes every call a real process, as CI does, save those inside `patched`. verify.py runs here the
same way: its imports cost more than half of a short command.
"""
from __future__ import annotations

import atexit
import contextlib
import functools
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence
from unittest import mock

if TYPE_CHECKING:
    import unittest
    import types

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "swarm", "scripts")
BOARD = os.path.join(SCRIPTS, "board.py")
VERIFY = os.path.join(SCRIPTS, "verify.py")


def board_module() -> types.ModuleType:
    """The board package imported into this process; the first call pays for it, a test that never calls the board does not."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import board as module  # late
    return module


_patches: "List[str]" = []  # the names `patched` holds now


@contextlib.contextmanager
def patched(name: str, new: object = mock.DEFAULT, **options: Any) -> Iterator[Any]:
    """NAME patched as `mock.patch.object` would, in every module of the board package that holds it: each binds what it
    imports in its own globals, so a patch of one alone misses the callers in the others. verify.py's own are not touched.
    A command called meanwhile runs in this process, whatever SWARM_TEST_PROCESSES says: no patch reaches another."""
    board_module()
    homes = [module for key, module in sorted(sys.modules.items()) if key.split(".")[0] == "board" and name in vars(module)]
    assert homes, "no module of the board package holds %s" % name
    with contextlib.ExitStack() as patches:
        value = patches.enter_context(mock.patch.object(homes[0], name, new, **options))
        for module in homes[1:]:
            patches.enter_context(mock.patch.object(module, name, value if new is mock.DEFAULT else new))
        _patches.append(name)
        try:
            yield value
        finally:
            _patches.pop()


def git_env() -> "Dict[str, str]":
    """The environment without GIT_*, so a fixture's Git reaches its own repository whatever hook runs the tests, save
    the hermetic global config a runner sets, which keeps the user's hooks and signing out of the fixtures."""
    return {key: value for key, value in os.environ.items()
            if not key.startswith("GIT_") or key in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}


# Both test modules import this one, so no Git call of theirs, one that passes no env= included, reaches the repository a
# hook, an alias or `rebase --exec` runs them from. `check.py` does the same for the runs it starts.
for _inherited in set(os.environ) - set(git_env()):
    del os.environ[_inherited]


@functools.lru_cache(maxsize=None)
def _empty_repository() -> str:
    """The `.git` of a repository on main with the tests' author and no commit, made once in a process: a copy
    saves each fixture five Git processes."""
    folder = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    for args in (("init", "-q", "-b", "main"), ("config", "user.name", "Test"), ("config", "user.email", "test@example.com"),
                 ("config", "commit.gpgsign", "false")):
        # The harness runs its own fixed git arguments, with no shell, on the git the suite itself runs under.
        subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True, env=git_env())  # nosec B603 B607
    for sample in os.scandir(os.path.join(folder, ".git", "hooks")):
        os.unlink(sample.path)
    return os.path.join(folder, ".git")


def folder(test: "unittest.TestCase") -> str:
    """A temporary folder, removed after the cleanups TEST adds later: those run first, while what they stop still has it."""
    made = tempfile.TemporaryDirectory()
    test.addCleanup(made.cleanup)
    return made.name


def outlives(pid_file: "str | os.PathLike[str]", seconds: float = 20) -> bool:
    """Whether the process whose id PID_FILE holds still runs SECONDS on: one that was ended is gone well before, and one
    that was not sleeps for longer than that. No file: it was ended before it wrote its id."""
    try:
        with open(pid_file, encoding="utf-8") as f:
            pid = int(f.read())
    except (OSError, ValueError):
        return False
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        time.sleep(0.05)
    return True


def git_in(path: "str | os.PathLike[str]") -> "Callable[..., str]":
    """`git` in the folder PATH, or the one its `cwd` names: it returns what the command printed."""
    def git(*args: str, cwd: "str | os.PathLike[str]" = path) -> str:
        # A test passes its own git arguments for its own temporary repository, with no shell.
        return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=git_env()).stdout.strip()  # nosec B603 B607
    return git


def repository(path: "str | os.PathLike[str]", files: "Optional[Mapping[str, str]]" = None) -> "Callable[..., str]":
    """A new repository in the folder PATH, made when missing, with one commit that holds FILES ({name: text}; an empty
    commit when {}): `git` in it."""
    shutil.copytree(_empty_repository(), os.path.join(path, ".git"))
    for name, text in ({"file.txt": "v1"} if files is None else files).items():
        os.makedirs(os.path.dirname(os.path.join(path, name)), exist_ok=True)
        with open(os.path.join(path, name), "w", encoding="utf-8") as f:
            f.write(text)
    git = git_in(path)
    git("add", ".")
    git("commit", "-q", "--allow-empty", "-m", "init")
    return git


def names_policy(init_args: "Sequence[str]", key: str) -> bool:
    """Whether INIT_ARGS end in a `KEY=` policy token, read as `init_args` in board.py reads them: only trailing
    tokens are policy, so `close=` inside the title is the title's."""
    tail, title = board_module().POLICY_TAIL, " ".join(init_args).rstrip()
    while (match := tail.search(title)):
        if match[1] == key:
            return True
        title = title[:match.start()].rstrip()
    return False


def covering(run: str, args: "Sequence[str]") -> "List[str]":
    """The --uncovered=[] that `ready` ARGS in RUN need: a writer's report must say what it left undone, and a test that is
    not about that says it left nothing. One that owes the field for another reason (the context ceiling) is left alone."""
    from board import roster  # late, as `board_module` is
    name = next((arg.lstrip("@").lower() for arg in args if not arg.startswith("--")), "")
    try:
        with open(os.path.join(run, "members.json"), encoding="utf-8") as f:
            members = json.load(f)["members"]
    except (OSError, ValueError, KeyError):
        return []
    if any(arg.startswith("--uncovered") for arg in args) or not isinstance(members.get(name), dict):
        return []
    return ["--uncovered=[]"] if roster.owes_uncovered(name, members) == roster.IS_A_WRITER else []


def asking(args: "Sequence[object]") -> "List[str]":
    """ARGS (DIR COMMAND ...) with --no-ask added to a post, ready or revise that gives neither --ask nor --no-ask: the
    board refuses a post or a revise that does not say whether it asks, and a test that is not about questions says it
    does not. A test of a ready with neither runs board.py as a process, as does one of a writer's with no --uncovered (`covering`)."""
    args = [str(arg) for arg in args]
    if args[1:2] in (["post"], ["ready"], ["revise"]) and not {"--ask", "--no-ask"} & set(args):
        args.append("--no-ask")
    if args[1:2] == ["ready"]:
        args.extend(covering(args[0], args[2:]))
    # A new run is the user's to close (`close=user`): a test that is not about who closes lets the coordinator.
    # It also gets a coordinator agent (`coordinator=agent`): a test that is not about leading a run coordinates it itself.
    if args[1:2] == ["init"]:
        args.extend(token for key, token in (("close", "close=coordinator"), ("coordinator", "coordinator=session"))
                    if not names_policy(args[2:], key))
    return args


def board(*args, stdin=None):
    """`board.py ARGS` with STDIN as its input: (exit code, stdout, stderr)."""
    args = asking(args)
    return _command(BOARD, args, stdin, lambda: board_module().main([BOARD, *args]), "board")


def verify(*args: str) -> "tuple[int, str, str]":
    """`verify.py ARGS`: (exit code, stdout, stderr)."""
    def main() -> None:
        board_module()
        import verify as module  # late, as the board package is
        with mock.patch.object(sys, "argv", [VERIFY, *args]):
            module.main()
    # A plan ends in a `board.py dispatch` of its own that writes on this process's stdout, which no redirect here catches.
    return _command(VERIFY, args, None, main, "verification", own="--when-ready" in args)


def _command(script: str, args: "Sequence[str]", stdin: "Optional[str]", main: "Callable[[], None]", name: str,
             own: bool = False) -> "tuple[int, str, str]":
    """SCRIPT with ARGS and STDIN: in this process by MAIN, its errors under NAME, or as a process of its OWN."""
    asked = os.environ.get("SWARM_TEST_PROCESSES") and not _patches
    if own or asked or threading.current_thread() is not threading.main_thread():
        # This interpreter on one of the repository's scripts, with a test's arguments and no shell.
        done = subprocess.run([sys.executable, script, *args], input=stdin, capture_output=True, text=True)  # nosec B603
        return done.returncode, done.stdout, done.stderr
    # Streams with a byte buffer under them, as a process has: `tail` writes its bytes to sys.stdout.buffer.
    out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="", write_through=True) for _ in range(2))
    code, before = 0, sys.stdin
    sys.stdin = io.TextIOWrapper(io.BytesIO((stdin or "").encode()), encoding="utf-8")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                main()
            except SystemExit as stop:  # as the interpreter ends on it: a message goes to stderr and exits 1
                code = stop.code if isinstance(stop.code, int) else 0 if stop.code is None else 1
                if isinstance(stop.code, str):
                    print(stop.code, file=sys.stderr)
            except (OSError, ValueError, KeyError, TypeError) as error:  # each script's own last line
                print(f"{name}: {error}", file=sys.stderr)
                code = 1
            except BaseException:  # a crash is a traceback and exit 1 there too
                traceback.print_exc()
                code = 1
    finally:
        sys.stdin = before
    # Read as subprocess reads text: any line ending comes back as a newline.
    said, wrong = (stream.buffer.getvalue().decode().replace("\r\n", "\n").replace("\r", "\n") for stream in (out, err))
    return code, said, wrong
