"""Runs board.py for the tests: inside this process when it is safe, as a process of its own otherwise.

A test calls the board hundreds of times, and a fresh interpreter for each call was most of the suite's time. The
command's `main(argv)` keeps no state between calls, so one imported copy answers them all. A call from any thread
but the main one stays a real process: those tests are about two commands at once, and output is captured per
process, not per thread. `SWARM_TEST_PROCESSES=1` makes every call a real process, as CI does. verify.py always is
one: measured, its time is git's, and running it here saved nothing.
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import threading
import traceback
from typing import TYPE_CHECKING, Any, Iterator, List, Sequence
from unittest import mock

if TYPE_CHECKING:
    import types

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "swarm", "scripts")
BOARD = os.path.join(SCRIPTS, "board.py")


def board_module() -> types.ModuleType:
    """The board package imported into this process; the first call pays for it, a test that never calls the board does not."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import board as module  # late
    return module


@contextlib.contextmanager
def patched(name: str, new: object = mock.DEFAULT, **options: Any) -> Iterator[Any]:
    """NAME patched as `mock.patch.object` would, in every module of the board package that holds it: each binds what it
    imports in its own globals, so a patch of one alone misses the callers in the others. verify.py's own are not touched."""
    board_module()
    homes = [module for key, module in sorted(sys.modules.items()) if key.split(".")[0] == "board" and name in vars(module)]
    assert homes, "no module of the board package holds %s" % name
    with contextlib.ExitStack() as patches:
        value = patches.enter_context(mock.patch.object(homes[0], name, new, **options))
        for module in homes[1:]:
            patches.enter_context(mock.patch.object(module, name, value if new is mock.DEFAULT else new))
        yield value


def names_close(init_args: "Sequence[str]") -> bool:
    """Whether INIT_ARGS end in a `close=` policy token, read as `init_args` in board.py reads them: only trailing
    tokens are policy, so `close=` inside the title is the title's."""
    tail, title = board_module().POLICY_TAIL, " ".join(init_args).rstrip()
    while (match := tail.search(title)):
        if match[1] == "close":
            return True
        title = title[:match.start()].rstrip()
    return False


def asking(args: "Sequence[object]") -> "List[str]":
    """ARGS (DIR COMMAND ...) with --no-ask added to a post, ready or revise that gives neither --ask nor --no-ask: the
    board refuses a post or a revise that does not say whether it asks, and a test that is not about questions says it
    does not. A test of a ready with neither runs board.py as a process."""
    args = [str(arg) for arg in args]
    if args[1:2] in (["post"], ["ready"], ["revise"]) and not {"--ask", "--no-ask"} & set(args):
        args.append("--no-ask")
    # A new run is the user's to close (`close=user`): a test that is not about who closes lets the coordinator.
    if args[1:2] == ["init"] and not names_close(args[2:]):
        args.append("close=coordinator")
    return args


def board(*args, stdin=None):
    """`board.py ARGS` with STDIN as its input: (exit code, stdout, stderr)."""
    args = asking(args)
    if os.environ.get("SWARM_TEST_PROCESSES") or threading.current_thread() is not threading.main_thread():
        done = subprocess.run([sys.executable, BOARD, *args], input=stdin, capture_output=True, text=True)
        return done.returncode, done.stdout, done.stderr
    module = board_module()
    # Streams with a byte buffer under them, as a process has: `tail` writes its bytes to sys.stdout.buffer.
    out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="", write_through=True) for _ in range(2))
    code, before = 0, sys.stdin
    sys.stdin = io.TextIOWrapper(io.BytesIO((stdin or "").encode()), encoding="utf-8")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                module.main([BOARD, *args])
            except SystemExit as stop:  # as the interpreter ends on it: a message goes to stderr and exits 1
                code = stop.code if isinstance(stop.code, int) else 0 if stop.code is None else 1
                if isinstance(stop.code, str):
                    print(stop.code, file=sys.stderr)
            except (OSError, ValueError, KeyError, TypeError) as error:  # board.py's own last line
                print(f"board: {error}", file=sys.stderr)
                code = 1
            except BaseException:  # a crash is a traceback and exit 1 there too
                traceback.print_exc()
                code = 1
    finally:
        sys.stdin = before
    # Read as subprocess reads text: any line ending comes back as a newline.
    return (code, *(stream.buffer.getvalue().decode().replace("\r\n", "\n").replace("\r", "\n") for stream in (out, err)))
