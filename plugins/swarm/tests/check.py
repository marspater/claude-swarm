#!/usr/bin/env python3
"""Run the checks a change needs, and only those.

    python3 tests/check.py                 what the uncommitted changes touch
    python3 tests/check.py --base REF      what changed since REF (a branch, a commit), uncommitted work included
    python3 tests/check.py --all           everything: before a version bump
    python3 tests/check.py --only py|ts    one side of the selection
    python3 tests/check.py --strict        do not retry parallel failures sequentially (or CHECK_STRICT=1)
    python3 tests/check.py --list          print what would run, and run nothing

Python tests run one test per process, several at once: each spawns board.py or verify.py many times, so the suite
is bound by process starts, not by any one test. A test that fails under that load is run once more on its own
before it counts as failed. An edit inside one test of a test file runs that test alone.
"""
import ast
import contextlib
import glob
import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARITY = "tests.test_board.BoardRegressions.test_parity_vectors_match_the_board"
# The first rule a path matches names its checks. `board` and `verify` are the Python test modules; the rest are
# commands. Both engine scripts run both modules: verify.py imports board.py, and board.py's sync and stale checks
# import verify.py.
RULES = (
    (r"tests/check\.py$", ("selector",)),
    (r"tests/engine\.py$", ("board", "verify")),
    (r"tests/test_board\.py$", ("board",)),
    (r"tests/test_verify\.py$", ("verify",)),
    (r"tests/parity\.json$", ("parity", "units")),
    (r"skills/swarm/scripts/.*\.py$", ("board", "verify")),
    (r"hooks/(?:units\.test\.ts|graph\.test\.tsx)$", ("types", "units")),
    (r"hooks/register\.test\.tsx$", ("types", "host")),
    (r"(?:hooks|types)/|tsconfig\.json$|bunfig\.toml$|\.claude-plugin/", ("types", "units", "host", "validate")),
    (r"(?:\.\./)*\.github/workflows/", ("selector",)),
    (r"", ("validate",)),  # skills, agents, the README: text the plugin loads
)
LINT = r"(?:\.py|ruff\.toml)$"
RUFF = "0.17.7"
ORDER = ("selector", "lint", "types", "units", "validate", "host", "parity", "board", "verify")
SIDE = {"selector": "py", "lint": "py", "types": "ts", "units": "ts", "validate": "ts", "host": "ts", "parity": "py", "board": "py", "verify": "py"}


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def changed(base):
    """Paths under the plugin that differ from BASE (HEAD when none), untracked files included."""
    # -z: a name git would quote arrives as it is. --no-renames: a moved file's old path still picks its checks.
    names = git("diff", "--name-only", "--no-renames", "-z", "--relative", base or "HEAD", "--", ".").split("\0")
    names += git("ls-files", "--others", "--exclude-standard", "-z", "--", ".").split("\0")
    up = git("rev-parse", "--show-cdup").strip()
    flows = git("diff", "--name-only", "--no-renames", "-z", base or "HEAD", "--", ":(top).github/workflows").split("\0")
    flows += git("ls-files", "--others", "--exclude-standard", "-z", "--", ":(top).github/workflows").split("\0")
    names += [up + name for name in flows if name]
    return sorted({name for name in names if name})


def touched_tests(path, base):
    """The tests of a Python test file whose own lines changed, or None when a line outside any test did (a helper,
    an import): then the whole module runs."""
    lines = set()
    for start, count in re.findall(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", git("diff", "-U0", base or "HEAD", "--", path), re.M):
        if count == "0":
            return None  # a pure deletion may have removed a test, helper, or import
        lines.update(range(int(start), int(start) + int(count or 1)))
    if not lines:
        return None  # an untracked file, or deletions only
    module = "tests." + os.path.basename(path)[:-3]
    source = open(os.path.join(ROOT, path), encoding="utf-8").read()
    text = source.split("\n")
    lines = {line for line in lines if line <= len(text) and text[line - 1].strip()}  # the blank line around a new test is nobody's
    spans = [(node.lineno - len(node.decorator_list), node.end_lineno, "%s.%s.%s" % (module, cls.name, node.name))
             for cls in ast.parse(source).body if isinstance(cls, ast.ClassDef)
             for node in cls.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test")]
    found = set()
    if not lines:
        return None
    for line in lines:
        owner = next((name for first, last, name in spans if first <= line <= last), None)
        if owner is None:
            return None
        found.add(owner)
    return sorted(found)


def test_ids(module):
    ids = []

    def walk(suite):
        for item in suite:
            walk(item) if isinstance(item, unittest.TestSuite) else ids.append(item.id())
    sys.path.insert(0, ROOT)
    walk(unittest.defaultTestLoader.loadTestsFromName("tests." + module))
    return ids


def claude():
    """The claude binary: on PATH, or the newest copy the desktop app keeps."""
    found = shutil.which("claude")
    if found:
        return found
    copies = glob.glob(os.path.expanduser("~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude"))
    return max(copies, key=os.path.getmtime) if copies else None


TYPES_STAMP = os.path.join(ROOT, ".claude-plugin/types/claude-code/index.d.ts")
TYPES_TOOLS = os.path.join(ROOT, ".claude-plugin/types/claude-code-tools/index.d.ts")
LOAD_PLUGIN = ("--plugin-dir", ".", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}')
TSC = ("bunx", "-p", "typescript@6.0.3", "tsc", "--noEmit")


def host_version(binary):
    host = re.search(r"\d+\.\d+\.\d+\S*", subprocess.run([binary, "--version"], capture_output=True, text=True).stdout)
    return host[0] if host else "unknown"


def stamped_version():
    """The Claude Code version that wrote .claude-plugin/types, or None when there is none."""
    try:
        with open(TYPES_STAMP, encoding="utf-8") as file:
            stamp = re.match(r"// Written by Claude Code (\S+?)\.?\s*$", file.readline())
    except OSError:
        return None
    return stamp[1] if stamp else None


def types_written(host, since):
    try:
        return stamped_version() == host and os.path.getmtime(TYPES_TOOLS) >= since
    except OSError:
        return False


def asks_trust(screen):
    """Whether the session's screen holds Claude Code's folder trust prompt, whose words arrive between cursor moves."""
    return "trust this folder" in " ".join(re.sub(rb"\x1b\[[0-9;?<>=]*[ -/]*[@-~]", b" ", screen).decode("utf-8", "replace").split())


def write_types(binary, host, wait=30):
    """Load the plugin once in a session of its own: Claude Code writes .claude-plugin/types for its own version when
    a session loads a plugin from a folder, and `-p` sessions do not. The session never takes a turn and never
    accepts the folder's trust prompt for anyone. '' when the declarations are the host's afterwards, else why not."""
    import fcntl
    import pty
    import select
    import signal
    import struct
    import termios
    by_hand = "cd %s && claude %s, then /exit" % (ROOT, " ".join(shlex.quote(arg) for arg in LOAD_PLUGIN))
    started = time.time()
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(ROOT)
        os.execv(binary, [binary, *LOAD_PLUGIN])
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 160, 0, 0))
    shown = b""
    try:
        while time.time() - started < wait and not types_written(host, started):
            if select.select([fd], [], [], 0.2)[0]:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                shown += chunk
                if asks_trust(shown):
                    break
    except OSError:
        pass
    finally:
        os.close(fd)
        os.kill(pid, signal.SIGTERM)
        os.waitpid(pid, 0)
    if types_written(host, started):
        return ""
    why = "the folder is not trusted by Claude Code" if asks_trust(shown) else "no declarations after %ds" % wait
    return "could not write them (%s); run by hand: %s" % (why, by_hand)


def host_drift(binary):
    """What the host's API was checked against that is not the host itself: '' when all of it is this binary's.
    The engine stamps the declarations it writes (`// Written by Claude Code X.`) and CI pins the one it installs;
    `tsc` against another version's declarations passes or fails for that version, not for the one that runs the plugin."""
    host = host_version(binary)
    stamp = stamped_version()
    try:
        with open(os.path.join(ROOT, "../../.github/workflows/swarm-checks.yml"), encoding="utf-8") as file:
            pin = re.search(r"@anthropic-ai/claude-code@(\S+)", file.read())
    except OSError:
        pin = None
    stale = "" if stamp == host else "the declarations in .claude-plugin/types are from Claude Code %s and the host is %s" % (stamp or "no stamped version", host)
    return host, stale, "" if not pin or pin[1] == host else "CI validates against %s" % pin[1]


def unparsed(folder):
    """Why a workflow file in FOLDER is not YAML, '' when every one loads. GitHub starts no job of a file that does not
    parse, so no check of that file reports anything, and a merge looks green."""
    ruby = shutil.which("ruby")
    if ruby is None:
        return "ruby was not found: the workflow files could not be parsed"
    for file in sorted(glob.glob(os.path.join(folder, "*.yml"))):
        done = subprocess.run([ruby, "-ryaml", "-e", "YAML.safe_load(File.read(ARGV[0]))", file], capture_output=True, text=True)
        if done.returncode != 0:
            return "%s is not YAML: %s" % (os.path.basename(file), done.stderr.strip().split("\n")[0])
    return ""


def ruff_command():
    """The pinned ruff: one on PATH of exactly this version, else uvx's, else None."""
    found = shutil.which("ruff")
    if found and RUFF in subprocess.run([found, "--version"], capture_output=True, text=True).stdout.split():
        return [found]
    uvx = shutil.which("uvx")
    return [uvx, "ruff@" + RUFF] if uvx else None


def command(args):
    started = time.time()
    done = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    return done.returncode == 0, done.stdout + done.stderr, time.time() - started


def python_tests(ids, strict=False):
    """Every id in a process of its own, on all cores but two (CHECK_JOBS sets another count); a failure is tried
    once more alone unless strict is set. Measured on ten cores: eight workers finish in the time of the longest single test."""
    def one(name):
        return (name, *command([sys.executable, "-B", "-m", "unittest", name]))
    started = time.time()
    with ThreadPoolExecutor(max_workers=int(os.environ.get("CHECK_JOBS") or max(2, (os.cpu_count() or 4) - 2))) as pool:
        results = list(pool.map(one, ids))
    if strict:
        failed = [(name, output) for name, passed, output, _ in results if not passed]
        retried = []
    else:
        failed = [one(name) for name, passed, _, _ in results if not passed]
        retried = [name for name, passed, _, _ in failed if passed]
        failed = [(name, output) for name, passed, output, _ in failed if not passed]
    slowest = sorted(results, key=lambda result: -result[3])[:3]
    note = "%d tests, slowest %s" % (len(ids), ", ".join("%s %.0fs" % (name.rsplit(".", 1)[1], took) for name, _, _, took in slowest))
    if retried:
        note += "; passed only when run alone: " + ", ".join(name.rsplit(".", 1)[1] for name in retried)
    return not failed, "\n".join(output for _, output in failed), time.time() - started, note


def selector():
    """The runner's own check: each kind of path picks the checks it needs, and --all --list names every check."""
    expected = {
        "tests/check.py": ("selector",),
        "tests/engine.py": ("board", "verify"),
        "tests/test_board.py": ("board",),
        "skills/swarm/scripts/verify.py": ("board", "verify"),
        "hooks/graph.test.tsx": ("types", "units"),
        "hooks/register.test.tsx": ("types", "host"),
        "hooks/register.tsx": ("types", "units", "host", "validate"),
        "skills/swarm/SKILL.md": ("validate",),
        "../../.github/workflows/swarm-checks.yml": ("selector",),
    }
    wrong = ["%s picks %s, not %s" % (path, picked, checks) for path, checks in expected.items()
             if (picked := next(found for pattern, found in RULES if re.match(pattern, path))) != checks]
    started = time.time()
    done = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "--all", "--list"], cwd=ROOT, capture_output=True, text=True)
    listed = [line.split(":")[0] for line in done.stdout.split("\n") if line]
    if done.returncode != 0 or listed != [check for check in ORDER if check != "parity"]:
        wrong.append("--all --list printed %r%s" % (listed, done.stderr))
    strict_done = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "--all", "--strict", "--list"], cwd=ROOT, capture_output=True, text=True)
    if strict_done.returncode != 0 or [line.split(":")[0] for line in strict_done.stdout.split("\n") if line] != listed:
        wrong.append("--all --strict --list failed: %r%s" % (strict_done.stdout, strict_done.stderr))
    # Mixed modification + pure deletion hunk must fall back to running the whole module (None).
    orig_git = globals()["git"]
    try:
        globals()["git"] = lambda *a: "@@ -5,2 +5,2 @@\n@@ -20,3 +20,0 @@\n"
        if touched_tests("tests/test_board.py", None) is not None:
            wrong.append("touched_tests did not return None on mixed deletion hunk")
    finally:
        globals()["git"] = orig_git
    # Strict mode must not mask a first-attempt parallel failure with a sequential retry.
    orig_cmd = globals()["command"]
    calls = {"n": 0}
    try:
        def flaky_cmd(_args):
            calls["n"] += 1
            return (calls["n"] > 1, "flaky", 0.01)
        globals()["command"] = flaky_cmd
        if not python_tests(["t.one"], strict=False)[0]:
            wrong.append("python_tests(strict=False) did not retry flaky failure")
        calls["n"] = 0
        if python_tests(["t.one"], strict=True)[0]:
            wrong.append("python_tests(strict=True) masked first-attempt failure")
    finally:
        globals()["command"] = orig_cmd
    # --only names a side: alone it is a mistake, not "both".
    if subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "--all", "--list", "--only"], cwd=ROOT, capture_output=True).returncode == 0:
        wrong.append("--only without a value was accepted")
    if not asks_trust(b"\x1b[2GYes,\x1b[6GI\x1b[8Gtrust\x1b[14Gthis\x1b[19Gfolder"):
        wrong.append("asks_trust missed the trust prompt, whose words arrive between cursor moves")
    if asks_trust(b"\x1b[2Gloading the plugin"):
        wrong.append("asks_trust took a session that loads the plugin for a trust prompt")
    with tempfile.TemporaryDirectory() as folder:
        held_types = (globals()["TYPES_STAMP"], globals()["TYPES_TOOLS"])
        globals()["TYPES_STAMP"], globals()["TYPES_TOOLS"] = (os.path.join(folder, name) for name in ("claude-code.d.ts", "tools.d.ts"))
        try:
            if stamped_version() is not None:
                wrong.append("stamped_version read a stamp from no file")
            with open(TYPES_STAMP, "w", encoding="utf-8") as file:
                file.write("// Written by Claude Code 2.1.336.\n// Claude Code function hooks\n")
            with open(TYPES_TOOLS, "w", encoding="utf-8"):
                pass
            if stamped_version() != "2.1.336":
                wrong.append("stamped_version read %r from a stamped file" % stamped_version())
            if not types_written("2.1.336", os.path.getmtime(TYPES_TOOLS) - 1):
                wrong.append("types_written refused declarations of the host written after the session began")
            if types_written("2.1.336", os.path.getmtime(TYPES_TOOLS) + 10):
                wrong.append("types_written took declarations older than the session as its own")
            if types_written("2.1.340", 0):
                wrong.append("types_written took another version's declarations for the host's")
        finally:
            globals()["TYPES_STAMP"], globals()["TYPES_TOOLS"] = held_types
    flaw = unparsed(os.path.join(ROOT, "../../.github/workflows"))
    if flaw:
        wrong.append(flaw)
    with tempfile.TemporaryDirectory() as folder:
        for name, line in (("bad.yml", "- run: python3 -m pip install --only-binary :all: ruff==0.17.7"), ("good.yml", "- run: \"python3 -m pip install --only-binary ':all:' ruff==0.17.7\"")):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as file:
                file.write("steps:\n  %s\n" % line)
        if not unparsed(folder).startswith("bad.yml is not YAML"):
            wrong.append("unparsed let a workflow line with ': ' in an unquoted value through: %r" % unparsed(folder))
        os.remove(os.path.join(folder, "bad.yml"))
        if unparsed(folder):
            wrong.append("unparsed refused a workflow line whose value is quoted: %r" % unparsed(folder))
    with open(os.path.join(ROOT, "../../.github/workflows/swarm-checks.yml"), encoding="utf-8") as file:
        installed = re.findall(r"ruff==([0-9.]+)", file.read())
    if installed != [RUFF, RUFF]:
        wrong.append("the workflow installs ruff %s in its two Python jobs, not %s twice" % (installed, RUFF))
    held = {name: globals()[name] for name in ("changed", "touched_tests", "ROOT")}
    try:
        # A board edit narrowed to one test does not hold the parity test: the vectors' own check still runs.
        globals()["changed"] = lambda base: ["tests/parity.json", "tests/test_board.py"]
        globals()["touched_tests"] = lambda path, base: ["tests.test_board.BoardRegressions.test_one"]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            main(["--list", "--only", "py"])
        if out.getvalue().split("\n")[1:4] != ["lint", "parity", "board: 1 tests"]:
            wrong.append("a narrowed board edit beside parity.json listed %r" % out.getvalue())
        for path in ("ruff.toml", "tests/engine.py"):
            globals()["changed"] = lambda base, path=path: [path]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                main(["--list", "--only", "py"])
            if "lint" not in out.getvalue().split("\n"):
                wrong.append("%s did not pick lint: listed %r" % (path, out.getvalue()))
        globals()["changed"] = lambda base: ["skills/swarm/SKILL.md"]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            main(["--list", "--only", "py"])
        if "lint" in out.getvalue().split("\n"):
            wrong.append("a text-only edit picked lint: listed %r" % out.getvalue())
        # A rename keeps its old path, and a name git would quote arrives as it is on disk.
        globals()["changed"] = held["changed"]
        with tempfile.TemporaryDirectory() as repo:
            globals()["ROOT"] = repo
            for name in ("skills/swarm/scripts", "docs", "hooks"):
                os.makedirs(os.path.join(repo, name))
            open(os.path.join(repo, "skills/swarm/scripts/board.py"), "w").write("print('the engine')\n" * 5)
            git("init", "-q")
            git("add", ".")
            git("-c", "user.name=x", "-c", "user.email=x@x", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "one")
            git("mv", "skills/swarm/scripts/board.py", "docs/board.txt")
            open(os.path.join(repo, 'hooks/a"b.ts'), "w").close()
            os.makedirs(os.path.join(repo, ".github/workflows"))
            with open(os.path.join(repo, ".github/workflows/w.yml"), "w", encoding="utf-8"):
                pass
            missing = {"skills/swarm/scripts/board.py", 'hooks/a"b.ts', ".github/workflows/w.yml"} - set(changed(None))
        if missing:
            wrong.append("changed() left out %s" % sorted(missing))
    finally:
        globals().update(held)
    return not wrong, "\n".join(wrong), time.time() - started


def main(argv):
    flags = {"--all", "--list", "--strict"}
    strict = "--strict" in argv or os.environ.get("CHECK_STRICT") == "1"
    base = argv[argv.index("--base") + 1] if "--base" in argv and argv.index("--base") + 1 < len(argv) else None
    only = argv[argv.index("--only") + 1] if "--only" in argv and argv.index("--only") + 1 < len(argv) else None
    rest = [arg for i, arg in enumerate(argv) if arg not in flags and arg not in ("--base", "--only") and (i == 0 or argv[i - 1] not in ("--base", "--only"))]
    if rest or ("--base" in argv and base is None) or ("--only" in argv and only is None) or only not in (None, "py", "ts"):
        sys.exit(__doc__)
    picked, narrowed, whole = set(), {}, set()
    if "--all" in argv:
        picked = set(ORDER) - {"parity"}
    else:
        paths = changed(base)
        if not paths:
            sys.exit("nothing changed since %s. Use --all to run everything" % (base or "HEAD"))
        print("changed: " + ", ".join(paths))
        for path in paths:
            checks = next(checks for pattern, checks in RULES if re.match(pattern, path))
            picked.update(checks)
            if re.search(LINT, path):
                picked.add("lint")
            # A test file's own edit may name single tests; any other reason to run its module runs all of it.
            named = touched_tests(path, base) if checks in (("board",), ("verify",)) and os.path.exists(os.path.join(ROOT, path)) else None
            if named is None:
                whole.update(check for check in checks if check in ("board", "verify"))
            else:
                narrowed[checks[0]] = named
    if "board" in whole:
        picked.discard("parity")  # the whole module holds it; a board edit narrowed to single tests does not
    picked = [check for check in ORDER if check in picked and only in (None, SIDE[check])]
    binary = claude() if {"host", "validate", "types"} & set(picked) else None
    # Declarations of another version are no check of this host: `tsc` still reads the test files against them, under
    # that label, and `validate`, which type-checks the hooks against the declarations the binary itself carries, runs
    # with it whatever was picked.
    drift = host_drift(binary) if binary and "types" in picked else ("", "", "")
    written = ""
    if drift[1] and "--list" not in argv:
        written = write_types(binary, drift[0])
        drift = host_drift(binary)
        written = written or "wrote .claude-plugin/types for Claude Code %s" % drift[0]
    if drift[1]:
        picked = [check for check in ORDER if check in {*picked, "validate"}]
    ids = {check: test_ids("test_" + check) if check in whole or "--all" in argv else narrowed[check] for check in picked if check in ("board", "verify")}
    if "--list" in argv:
        for check in picked:
            print(check + (": %d tests" % len(ids[check]) if check in ids else ""))
        return 0
    failures = 0
    # Both engine modules share one pool, so their long tests overlap.
    engine = [check for check in picked if check in ids]
    for check in [check for check in picked if check not in ids] + (["engine"] if engine else []):
        note = ""
        if check == "engine":
            passed, output, took, note = python_tests([name for module in engine for name in ids[module]], strict=strict)
            note = "%s: %s" % (" and ".join(engine), note)
        elif check == "selector":
            passed, output, took = selector()
        elif check == "lint":
            ruff = ruff_command()
            if ruff is None:
                passed, output, took = False, "ruff %s was not found: put it on PATH or install uv (uvx). This check did NOT run" % RUFF, 0.0
            else:
                passed, output, took = command([*ruff, "check", "--no-cache", "skills/swarm/scripts", "tests"])
        elif check == "parity":
            passed, output, took = command([sys.executable, "-B", "-m", "unittest", PARITY])
        elif check == "types":
            passed, output, took = command(list(TSC))
            note = "; ".join(part for part in (drift[1] and "NOT the host's API: %s, so only validate checks the hooks against the host" % drift[1],
                                               written, drift[2]) if part)
        elif check == "units":
            passed, output, took = command(["bun", "test", "hooks/units.test.ts", "hooks/graph.test.tsx"])
        elif binary is None:
            passed, output, took = False, "claude was not found on PATH or in the desktop app: this check did NOT run", 0.0
        elif check == "host":
            passed, output, took = command([binary, "plugin", "test", "."])
            output = "\n".join(line for line in output.split("\n") if not line.startswith("(pass)"))
        else:
            passed, output, took = command([binary, "plugin", "validate", "."])
            # A type error against the host's current API is printed as a warning and still exits 0 (CI runs --strict).
            passed = passed and "not type-checked" not in output.lower() and "error TS" not in output
        failures += not passed
        print("%s %-8s %5.1fs%s" % ("ok  " if passed else "FAIL", check, took, "  " + note if note else ""), flush=True)
        if not passed:
            print(output.strip()[-6000:], flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
