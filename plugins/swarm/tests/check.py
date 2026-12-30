#!/usr/bin/env python3
"""Run the checks a change needs, and only those.

    python3 tests/check.py                 what the uncommitted changes touch
    python3 tests/check.py --base REF      what changed since REF (a branch, a commit), uncommitted work included
    python3 tests/check.py --all           everything: before a version bump
    python3 tests/check.py --only py|ts    one side of the selection
    python3 tests/check.py --strict        do not retry parallel failures sequentially (or CHECK_STRICT=1)
    python3 tests/check.py --list          print what would run, and run nothing
    python3 tests/check.py --authors A B   fail on a commit of A..B under an author the tests write, and run nothing else
    python3 tests/check.py --record-types  write today's Python type errors to tests/pyright-baseline.json, and run nothing

Python tests run in chunks (the tests of one class, about 10 s by the times the last run recorded), several chunks at
once: each test spawns board.py or verify.py many times, so the suite is bound by process starts, not by any one test.
A failed chunk prints its output and its tests are run again, one per process: those runs decide. An edit inside one
test of a test file runs that test alone. CHECK_CHUNKS=0 runs one test per process, as before.

The unit, host and engine tests have time limits and take most cores, so runs of check.py in several worktrees take
turns at them (`machine_turn`): a run that waits says so.

Test processes read and write Python bytecode in <tmp>/swarm-checks-<uid>/pyc (never in the plugin folder), so the
standard library is compiled once, and use <tmp>/swarm-checks-<uid>/gitconfig as their global git config, so the user's
hooks and signing do not slow every commit. Delete the folder to start from nothing.

A run fails when a setting of this repository's own git config changed meanwhile (`config_changed`): a test that writes one
there reaches every worktree.
"""
import ast
import contextlib
import fcntl
import glob
import io
import itertools
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import typing
import unittest
import unittest.mock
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
    (r"tests/(?:test_canary\.py|live_canary\.py|fixtures/canary/)", ("board",)),
    (r"tests/parity\.json$", ("parity", "units")),
    (r"skills/swarm/scripts/board/roster\.py$", ("board", "verify", "units")),  # its POLICY keys are the hooks' too
    (r"skills/swarm/scripts/.*\.py$", ("board", "verify")),
    (r"hooks/(?:units|advisor|phases|handback|helpers)\.test\.ts$|hooks/graph\.test\.tsx$", ("types", "units")),
    (r"hooks/register[\w.-]*\.test\.tsx$", ("types", "host", "validate")),  # validate type-checks test files too
    (r"hooks/register\.fixtures\.tsx$", ("types", "host", "validate")),
    (r"(?:hooks|types)/|tsconfig\.json$|bunfig\.toml$|\.claude-plugin/", ("types", "units", "host", "validate")),
    (r"(?:\.\./)*\.github/workflows/", ("selector",)),
    (r"(?:\.\./)*ARCHITECTURE\.md$", ("rules",)),
    (r"README\.md$|skills/swarm/SKILL\.md$|agents/coordinator\.md$", ("units", "validate")),  # a unit test reads them
    (r"", ("validate",)),  # the other skills and agents: text the plugin loads
)
# The pure TypeScript tests, in one bun run: the host binary is not needed, and the workflow's plugin job runs the same
# list (`selector` fails when the two drift, since a unit test the workflow never names proves nothing in CI).
UNITS = ("hooks/units.test.ts", "hooks/graph.test.tsx", "hooks/advisor.test.ts", "hooks/phases.test.ts",
         "hooks/handback.test.ts", "hooks/helpers.test.ts")
LINT = r"(?:\.py|ruff\.toml|pyrightconfig\.json|pyright-baseline\.json)$"
RUFF = "0.17.8"
# Not mypy: it targets no Python under 3.10. Pyright holds the syntax to 3.8 but not the library: its stubs no longer say
# what came in 3.9 or 3.10, so `str.removeprefix` passes here and in CI, which starts at 3.13.
PYRIGHT = "1.1.414"
BASELINE = os.path.join(ROOT, "tests/pyright-baseline.json")
TIMED = ("units", "host", "engine")  # their tests have time limits, so they take turns with other runs (`machine_turn`)
ORDER = ("selector", "rules", "lint", "pytypes", "types", "units", "validate", "host", "parity", "board", "verify")
SIDE = {"selector": "py", "rules": "py", "lint": "py", "pytypes": "py", "types": "ts", "units": "ts", "validate": "ts", "host": "ts", "parity": "py", "board": "py", "verify": "py"}


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def forget_git() -> None:
    """Drop the GIT_* of a hook, an alias or a rebase this runs under: they would send the Git of the self-test, and of every
    check started here, to that repository from whatever folder it runs in."""
    for key in [key for key in os.environ if key.startswith("GIT_")]:
        del os.environ[key]


def own_config() -> "list[str]":
    """The settings of this repository's own config files ("key\\nvalue"), but for the `branch.` ones, which a push or a new
    worktree of another session writes at any time. [] outside a repository."""
    try:
        fields = git("config", "--list", "--show-scope", "-z").split("\0")
    except subprocess.CalledProcessError:
        return []
    return [setting for scope, setting in zip(fields[::2], fields[1::2])
            if scope in ("local", "worktree") and not setting.startswith("branch.")]


def config_changed(before: "list[str]") -> str:
    """Which settings of the repository's own config are not as in BEFORE, by key alone (a value may be private), or ""."""
    def values(settings: "list[str]") -> "dict[str, list[str]]":
        """Each key's values in order: git uses the last of several."""
        found = {}
        for setting in settings:
            key, _, value = setting.partition("\n")
            found.setdefault(key, []).append(value)
        return found
    was, now = values(before), values(own_config())
    keys = sorted(key for key in {*was, *now} if was.get(key) != now.get(key))
    if not keys:
        return ""
    return ("%s changed in this repository's own git config during this run, by a test or by something else: put it right "
            "before you commit" % ", ".join(keys))


def placeholder_authors(base: str, head: str) -> "list[str]":
    """The commits of BASE..HEAD whose author is one the tests write: a test that set its identity in a shared config gave it
    to every session's commits."""
    found = []
    for line in git("log", "--format=%h%x09%ae%x09%an <%ae>", "%s..%s" % (base, head)).splitlines():
        commit, email, author = line.split("\t", 2)
        domain = email.lower().rpartition("@")[2]
        if email.lower() in ("t@t", "x@x") or domain == "example.com" or domain.endswith((".example.com", ".invalid")):
            found.append("%s is by %s" % (commit, author))
    return found


def changed(base):
    """Paths under the plugin that differ from BASE (HEAD when none), untracked files included."""
    # -z: a name git would quote arrives as it is. --no-renames: a moved file's old path still picks its checks.
    names = git("diff", "--name-only", "--no-renames", "-z", "--relative", base or "HEAD", "--", ".").split("\0")
    names += git("ls-files", "--others", "--exclude-standard", "-z", "--", ".").split("\0")
    up = git("rev-parse", "--show-cdup").strip()
    above = (":(top).github/workflows", ":(top)ARCHITECTURE.md", ":(top).claude-plugin")
    found = git("diff", "--name-only", "--no-renames", "-z", base or "HEAD", "--", *above).split("\0")
    found += git("ls-files", "--others", "--exclude-standard", "-z", "--full-name", "--", *above).split("\0")
    names += [up + name for name in found if name]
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
    """The tests of MODULE; `test_board` brings those of `test_canary`, which read what the board writes."""
    if module == "test_board":
        return module_tests("test_board") + module_tests("test_canary")
    return module_tests(module)


def module_tests(module: str) -> "list[str]":
    ids = []

    def walk(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                walk(item)
            else:
                ids.append(item.id())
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
TSC = ("bunx", "-p", "typescript@7.1.2", "tsc", "--noEmit")


def references_missing():
    """The later-phase references the manual promises that are absent or empty, by the phases `hooks/phases.ts` names.

    A wake that opens a phase carries that phase's reference file instead of the coordinator reading it, and its intro
    says the coordinator needs the file no more. A renamed file, or one emptied, left the wake carrying nothing while
    the intro still told the coordinator not to read it: a silent gap, until this check. The names come from `PHASES`,
    so a phase added here or renamed there is caught on both sides."""
    try:
        with open(os.path.join(ROOT, "hooks/phases.ts"), encoding="utf-8") as file:
            source = file.read()
    except OSError:
        return ["hooks/phases.ts could not be read"]
    block = re.search(r"export const PHASES = \[(.*?)\] as const", source, re.S)
    phases = re.findall(r"'([a-z]+)'", block[1]) if block else []
    if not phases:
        return ["no phases could be read from hooks/phases.ts: PHASES = [...] as const"]
    missing = []
    for phase in phases:
        path = os.path.join(ROOT, "skills/swarm/references/%s.md" % phase)
        try:
            with open(path, encoding="utf-8") as file:
                if not file.read().strip():
                    missing.append("references/%s.md is empty" % phase)
        except OSError:
            missing.append("references/%s.md is missing" % phase)
    return missing


# Bytes each text may hold. A coordinator reads the skill, and a member its agent file, again at every model step, so a
# rule goes to a reference instead. Raise a figure only for a rule that text cannot do without.
BYTE_CEILINGS = {
    "skills/swarm/SKILL.md": 38000,
    "agents/architect.md": 13500,
    "agents/coordinator.md": 16000,
    "agents/designer.md": 24500,
    "agents/explorer.md": 8500,
    "agents/investigator.md": 10000,
    "agents/verifier.md": 22000,
    "agents/worker.md": 17500,
}


def over_ceiling():
    """The texts of `BYTE_CEILINGS` that are too long or missing, and each agent file that has no ceiling."""
    wrong = ["%s has no byte ceiling" % path for path in
             sorted(os.path.relpath(found, ROOT).replace(os.sep, "/") for found in glob.glob(os.path.join(ROOT, "agents/*.md")))
             if path not in BYTE_CEILINGS]
    for path, ceiling in BYTE_CEILINGS.items():
        try:
            size = os.path.getsize(os.path.join(ROOT, path))
        except OSError:
            wrong.append("%s is missing" % path)
            continue
        if size > ceiling:
            wrong.append("%s holds %d bytes, over its ceiling of %d" % (path, size, ceiling))
    return wrong


# The block the skill and the coordinator's agent file both hold, word for word: the app hands the skill back after a
# compaction but no reference, so neither text can point at the other's copy.
SHARED_IN = ("skills/swarm/SKILL.md", "agents/coordinator.md")
SHARED_MARKS = ("<!-- shared:board -->", "<!-- /shared:board -->")


def rules_broken(text: "str | None" = None) -> "tuple[bool, str, float]":
    """Run the shell block under "Rules that must hold" in ARCHITECTURE.md (TEXT when given) as it stands there, from the
    repository root: the document is the only place that says what must hold. It prints a line for each rule that does not."""
    top = os.path.join(ROOT, "../..")
    if text is None:
        try:
            with open(os.path.join(top, "ARCHITECTURE.md"), encoding="utf-8") as file:
                text = file.read()
        except OSError as error:
            return False, "ARCHITECTURE.md could not be read: %s" % error, 0.0
    section = re.search(r"^## Rules that must hold$(.*?)(?=^## |\Z)", text, re.M | re.S)
    blocks = re.findall(r"^```sh\n(.*?)^```$", section[1], re.M | re.S) if section else []
    if len(blocks) != 1 or "$.agent.spawn(" not in blocks[0] or "check.py" in blocks[0]:
        return False, 'ARCHITECTURE.md needs one sh block under "Rules that must hold" that counts the agent starts and does not run check.py', 0.0
    passed, output, took = command(["sh", "-c", 'cd "$1" && eval "$2"', "rules", top, blocks[0]])
    return passed and not output.strip(), output, took


def shared_drift() -> "list[str]":
    """Why the shared block is not the same in both files of `SHARED_IN`, naming the first line that differs."""
    wrong, blocks = [], []
    for path in SHARED_IN:
        try:
            with open(os.path.join(ROOT, path), encoding="utf-8") as file:
                lines = file.read().split("\n")
        except OSError:
            wrong.append("%s is missing" % path)
            continue
        at = [[number for number, line in enumerate(lines) if line == mark] for mark in SHARED_MARKS]
        if [len(found) for found in at] != [1, 1] or at[0][0] > at[1][0]:
            wrong.append("%s does not hold one block between %s and %s" % (path, *SHARED_MARKS))
            continue
        blocks.append((at[0][0] + 1, lines[at[0][0]:at[1][0] + 1]))
    if wrong:
        return wrong
    (first, one), (second, other) = blocks
    # The closing mark ends each block, so a block that is only longer differs at the other's mark.
    for offset, (left, right) in enumerate(zip(one, other)):
        if left != right:
            return ["the shared block differs at %s:%d and %s:%d:\n  %s\n  %s"
                    % (SHARED_IN[0], first + offset, SHARED_IN[1], second + offset, left, right)]
    return []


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


# Seconds a session gets to end after SIGTERM before it is killed.
STOP_WAIT = 5


def reaped(pid, wait):
    """Whether PID ended within WAIT seconds, reaping it: asked again every moment, so a host that ignores SIGTERM is
    killed rather than waited on forever."""
    deadline = time.time() + wait
    while time.time() < deadline:
        done, _ = os.waitpid(pid, os.WNOHANG)
        if done:
            return True
        time.sleep(0.05)
    return False


def write_types(binary, host, wait: float = 30):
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
        # A host that ignores SIGTERM would hang this check with nothing said: the session is killed and reaped instead.
        if not reaped(pid, STOP_WAIT):
            os.kill(pid, signal.SIGKILL)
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
    # Both extensions GitHub runs (`*.yaml` too): a broken one of either merges green otherwise.
    for extension in ("*.yml", "*.yaml"):
        for file in sorted(glob.glob(os.path.join(folder, extension))):
            done = subprocess.run([ruby, "-ryaml", "-e", "YAML.safe_load(File.read(ARGV[0]))", file], capture_output=True, text=True)
            if done.returncode != 0:
                return "%s is not YAML: %s" % (os.path.basename(file), done.stderr.strip().split("\n")[0])
    return ""


def pinned(tool: str, version: str) -> "list[str] | None":
    """TOOL at exactly VERSION: the one on PATH, else uvx's, else None."""
    found = shutil.which(tool)
    # A fixed argument list with no shell: the tool `which` found, asked for its version.
    if found and version in subprocess.run([found, "--version"], capture_output=True, text=True).stdout.split():  # nosec B603
        return [found]
    uvx = shutil.which("uvx")
    return [uvx, "%s@%s" % (tool, version)] if uvx else None


def not_found(tool: str, version: str) -> str:
    return "%s %s was not found: put it on PATH or install uv (uvx). This check did NOT run" % (tool, version)


def type_errors(report: dict) -> dict:
    """Pyright's errors as {top folder: {"rule: message": [file:line]}}. No line and no file is in the key, so code that
    moves, within a file or to another of its folder, brings no new error."""
    found = {}
    for item in report["generalDiagnostics"]:
        if item["severity"] == "error":
            path = os.path.relpath(os.path.realpath(item["file"]), os.path.realpath(ROOT))
            key = "%s: %s" % (item.get("rule", "syntax"), item["message"].split("\n")[0])
            places = found.setdefault(path.split(os.sep)[0], {}).setdefault(key, [])
            places.append("%s:%d" % (path, item["range"]["start"]["line"] + 1))
    return found


def new_type_errors(found: dict, recorded: dict) -> "tuple[list[str], int]":
    """What FOUND holds more often than RECORDED says, with every place it stands (which one is new cannot be told),
    and how many recorded errors are gone."""
    new, gone = [], 0
    for folder in sorted({*found, *recorded}):
        now, before = found.get(folder, {}), recorded.get(folder, {})
        for key in sorted({*now, *before}):
            places, known = now.get(key, []), before.get(key, 0)
            gone += max(0, known - len(places))
            if len(places) > known:
                new.append("%s\n  %d found, %d recorded: %s" % (key, len(places), known, ", ".join(places)))
    return new, gone


def pyright() -> "tuple[dict | None, str]":
    """The type errors of the engine and its tests, or None and why pyright gave none."""
    tool = pinned("pyright", PYRIGHT)
    if tool is None:
        return None, not_found("pyright", PYRIGHT)
    done = subprocess.run([*tool, "--outputjson"], cwd=ROOT, capture_output=True, text=True)  # nosec B603: the pinned tool, no shell
    try:
        report = json.loads(done.stdout)
    except ValueError:
        report = {}
    # 0 and 1 are its answers, clean or not. Any other exit, or no file read, is no answer.
    if done.returncode not in (0, 1) or not report.get("summary", {}).get("filesAnalyzed"):
        return None, "pyright gave no report (exit %d): %s" % (done.returncode, done.stderr.strip())
    return type_errors(report), ""


def pytypes() -> "tuple[bool, str, float, str]":
    """Only an error the baseline does not hold fails: there were 332 when this check came."""
    started = time.time()
    found, why = pyright()
    if found is None:
        return False, why, time.time() - started, ""
    new, gone = new_type_errors(found, read_json(BASELINE))
    note = "%d recorded errors are gone: --record-types drops them from the baseline" % gone if gone else ""
    return not new, "\n".join(new), time.time() - started, note


def record_types() -> int:
    found, why = pyright()
    if found is None:
        sys.exit(why)
    counts = {folder: {key: len(places) for key, places in errors.items()} for folder, errors in found.items()}
    with open(BASELINE, "w", encoding="utf-8") as file:
        json.dump(counts, file, indent=1, sort_keys=True)
        file.write("\n")
    print("recorded %d type errors" % sum(sum(errors.values()) for errors in counts.values()))
    return 0


COMMAND_SECONDS = 1800  # no check takes this long, on a busy machine either: one that does hangs
_running = set()  # what `command` waits for now, in any thread
_stopping = threading.Event()  # set once this run was interrupted: nothing may start any more


def end_group(process: "subprocess.Popen[bytes]") -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):  # macOS answers EPERM for a group that has ended
        os.killpg(process.pid, signal.SIGKILL)


def end_running() -> None:
    """End every process group `command` waits for: each is out of reach of the signal that ends this process."""
    _stopping.set()
    for process in list(_running):
        end_group(process)


def command(args, env=None, limit: float = COMMAND_SECONDS):
    """Whether ARGS ran and exited 0, its output, and its seconds. Its process group ends with it, or past LIMIT seconds. The
    output goes to files: a pipe would stay open for as long as a process of another group holds it."""
    started = time.time()
    try:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            process = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=env, start_new_session=True)  # nosec B603: a check's own argument list, no shell
            _running.add(process)
            late = ""
            try:
                if _stopping.is_set():
                    end_group(process)
                process.wait(limit)
            except subprocess.TimeoutExpired:
                late = "\ntimed out after %d s: its process group was ended\n" % limit
            finally:
                end_group(process)  # also once it has exited: what it left in the background is still in its group
                process.wait()
                _running.discard(process)
            said = ""
            for stream in (out, err):
                stream.seek(0)
                said += stream.read().decode("utf-8", "replace")
    except OSError as error:
        return False, "could not start %s: %s" % (args[0], error), time.time() - started
    return process.returncode == 0 and not late, said + late, time.time() - started


# What a chunk's process runs: unittest's own text runner, plus each test's time in the file CHECK_TIMINGS names.
RUNNER = """
import json, os, sys, time, unittest
class Timed(unittest.TextTestResult):
    times = {}
    def startTest(self, test):
        self.began = time.perf_counter()
        super().startTest(test)
    def stopTest(self, test):
        super().stopTest(test)
        self.times[test.id()] = time.perf_counter() - self.began
result = unittest.TextTestRunner(resultclass=Timed).run(unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:]))
with open(os.environ["CHECK_TIMINGS"], "w") as file:
    json.dump(Timed.times, file)
sys.exit(not result.wasSuccessful())
"""
CHUNK_SECONDS = 10.0  # a chunk's recorded time, about
ALONE_SECONDS = 5.0  # a test over this runs in a process of its own
UNKNOWN_SECONDS = 1.0  # what a test with no recorded time counts for
# A process of tests is ended as hung past this many times its recorded time, and never before HANG_FLOOR seconds: a
# machine at ten times its cores ran some tests fifteen times slower.
HANG_TIMES = 30
HANG_FLOOR = 300
# No background maintenance: its lock files come and go in `.git` while a test copies the repository.
GIT_CONFIG = ("[user]\n\tname = Swarm Test\n\temail = swarm@example.invalid\n[commit]\n\tgpgsign = false\n[init]\n\tdefaultBranch = main\n"
              "[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n")


def private_dir(path: str) -> bool:
    """PATH is a real folder (no link) owned by us that no one else could ever write: its bits as found, since a chmod
    afterwards would not make bytecode or a git config someone else put there trustworthy."""
    try:
        found = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid() and not found.st_mode & 0o077


def cache_dir(base=None) -> str:
    """The folder for bytecode, the test git config and recorded times: <tmp>/swarm-checks-<uid>, mode 0700. A folder
    that is not private_dir is not used: a fresh private one takes its place, said on stderr. BASE replaces <tmp>."""
    base = base or tempfile.gettempdir()
    if hasattr(os, "getuid"):
        path = os.path.join(base, "swarm-checks-%d" % os.getuid())
        try:
            os.mkdir(path, 0o700)  # the umask only takes bits away
        except OSError:
            pass  # there already (made by anyone, a link included), or not makeable: private_dir decides
        if private_dir(path):
            return path
        why = "%s is not a private folder of ours" % path
    else:
        why = "this system has no user ids"
    fresh = tempfile.mkdtemp(prefix="swarm-checks-", dir=base)
    print("check.py: %s; using %s, which starts with no cache" % (why, fresh), file=sys.stderr)
    return fresh


def read_timings(path: str) -> dict:
    """The recorded times, keeping only names with a finite time: a damaged file guides nothing."""
    return {name: seconds for name, seconds in read_json(path).items()
            if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and 0 <= seconds < float("inf")}


def engine_env(cache: str) -> dict:
    """The environment of the engine tests and the commands they start: bytecode goes to the cache, git config is a
    file of ours. The app sets PYTHONDONTWRITEBYTECODE, which would leave the standard library uncompiled."""
    config = os.path.join(cache, "gitconfig")
    try:
        with open(config, encoding="utf-8") as file:
            current = file.read()
    except FileNotFoundError:
        current = None
    if current != GIT_CONFIG:
        with tempfile.NamedTemporaryFile("w", dir=cache, delete=False, encoding="utf-8") as file:
            file.write(GIT_CONFIG)
        os.replace(file.name, config)
    env = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
    env.update(PYTHONPYCACHEPREFIX=os.path.join(cache, "pyc"), GIT_CONFIG_GLOBAL=config, GIT_CONFIG_NOSYSTEM="1")
    return env


def warm(env: dict) -> None:
    """Compile what every test process imports into the cache once, before the pool: the test files set
    sys.dont_write_bytecode, so they never cache unittest.mock themselves."""
    code = ("import sys; sys.path[:0] = ['.', 'skills/swarm/scripts']; "
            "import unittest, unittest.mock, json, fcntl, shlex, signal, tempfile, board, verify, compileall; "
            "compileall.compile_dir('tests', quiet=1)")
    passed, output, _ = command([sys.executable, "-c", code], env)
    if not passed:
        sys.exit("could not warm the bytecode cache:\n" + output)


def read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as file:
            found = json.load(file)
    except (OSError, ValueError):  # not there yet, or cut short by a crash: nothing recorded
        return {}
    return found if isinstance(found, dict) else {}


def chunked(ids, timings: dict, per_chunk: bool = True) -> list:
    """IDS grouped by class into chunks of about CHUNK_SECONDS by their recorded times; a test over ALONE_SECONDS is a
    chunk of its own; the longest chunk first. per_chunk False: one test per chunk."""
    seconds = lambda name: timings.get(name, UNKNOWN_SECONDS)
    if not per_chunk:
        return sorted(([name] for name in ids), key=lambda chunk: -seconds(chunk[0]))
    classes = {}
    for name in ids:
        classes.setdefault(name.rsplit(".", 1)[0], []).append(name)
    chunks = []
    for names in classes.values():
        current, total = [], 0.0
        for name in sorted(names, key=lambda name: -seconds(name)):
            if seconds(name) > ALONE_SECONDS:
                chunks.append([name])
                continue
            if current and total + seconds(name) > CHUNK_SECONDS:
                chunks.append(current)
                current, total = [], 0.0
            current.append(name)
            total += seconds(name)
        if current:
            chunks.append(current)
    return sorted(chunks, key=lambda chunk: -sum(seconds(name) for name in chunk))


@contextlib.contextmanager
def machine_turn(folder: str) -> "typing.Iterator[None]":
    """Held for one check whose tests have time limits (TIMED): each takes most cores, and the check.py of every other
    worktree of this user takes its turn on the same lock in FOLDER, which the system frees when its holder ends."""
    with open(os.path.join(folder, "turn.lock"), "a") as turn:
        try:
            fcntl.flock(turn, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("waiting for the timed checks of another check.py on this machine", flush=True)
            fcntl.flock(turn, fcntl.LOCK_EX)
        yield


def red_in(chunk: "list[str]", output: str) -> "list[str]":
    """The tests of CHUNK that unittest's OUTPUT names as failed: none when the process died or was ended."""
    red = set(re.findall(r"^(?:FAIL|ERROR): (\w+)", output, re.M))
    return [name for name in chunk if name.rsplit(".", 1)[1] in red]


def hang_limit(chunk: "list[str]", timings: "dict[str, float]") -> float:
    return max(HANG_FLOOR, HANG_TIMES * sum(timings.get(name, UNKNOWN_SECONDS) for name in chunk))


def after(name: str, chunk: "list[str]") -> str:
    """NAME, which failed in CHUNK and passed alone, with the tests that ran before it in that process: one of them may have
    left state behind. The first test of a chunk has none, so only the machine can explain it."""
    short = [one.rsplit(".", 1)[1] for one in chunk[:chunk.index(name) + 1]]
    before = short[:-1]
    if not before:
        return short[-1]
    return "%s (perhaps by state left by a test before it: %s%s)" % (
        short[-1], ", ".join(before[-3:]), " and %d more" % (len(before) - 3) if len(before) > 3 else "")


def python_tests(ids, strict=False, env=None, timings=None):
    """The ids in chunks (CHECK_CHUNKS=0: one test per process), on all cores but two (CHECK_JOBS sets another count).
    A failed chunk prints its output and its tests run again one per process, and those runs decide, so a test that
    leaks state into its neighbours is no false red, though the note names it; strict skips the second run and fails with
    the names. A process past its `hang_limit` is ended and counts as failed.
    TIMINGS (name -> seconds) picks the chunks and takes the new times of the tests that passed. Measured on ten
    cores: eight workers finish in the time of the longest chunk."""
    timings = {} if timings is None else timings
    known = dict(timings)
    counter = itertools.count()  # of the processes started
    with tempfile.TemporaryDirectory() as scratch:
        def one(chunk):
            record = os.path.join(scratch, "%d.json" % next(counter))
            passed, output, took = command([sys.executable, "-c", RUNNER, *chunk], dict(env or os.environ, CHECK_TIMINGS=record),
                                           hang_limit(chunk, known))
            return chunk, passed, output, took, read_json(record)
        started = time.time()
        chunks = chunked(ids, timings, os.environ.get("CHECK_CHUNKS") != "0")
        with ThreadPoolExecutor(max_workers=int(os.environ.get("CHECK_JOBS") or max(2, (os.cpu_count() or 4) - 2))) as pool:
            try:
                results = list(pool.map(one, chunks))
            except BaseException:  # an interrupt: the pool would wait for what its threads wait for
                end_running()
                raise
        took = {name: seconds for _, _, _, _, times in results for name, seconds in times.items()}
        failed, retried = [], []
        for chunk, passed, output, _, _ in results:
            if passed:
                continue
            if strict:  # the output of each chunk here: the caller prints the end of what is returned, which holds the names
                print("chunk of %d tests failed:\n%s" % (len(chunk), output.strip()[-6000:]), flush=True)
                failed += red_in(chunk, output) or chunk
                continue
            if len(chunk) > 1:
                print("chunk of %d tests failed, its tests run again one by one:\n%s" % (len(chunk), output.strip()[-3000:]), flush=True)
            alone = [(name, *one([name])[1:3]) for name in chunk]
            failed += ["%s failed alone too:\n%s" % (name, said) for name, passed_alone, said in alone if not passed_alone]
            fine = {name for name, passed_alone, _ in alone if passed_alone}
            # A process that died names no test: any of them, unless the one that fails alone explains it.
            red = red_in(chunk, output) or (chunk if len(fine) == len(chunk) else [])
            retried += [after(name, chunk) for name in red if name in fine]
    bad = {name for chunk, passed, _, _, _ in results if not passed for name in chunk}  # a time from a failing chunk is no guide
    # The least of each: a busy machine's times would cut the next run into more processes, which makes it busier.
    timings.update({name: min(seconds, timings.get(name, seconds)) for name, seconds in took.items() if name not in bad})
    slowest = sorted(took.items(), key=lambda item: -item[1])[:3]
    note = "%d tests in %d processes, slowest %s" % (len(ids), next(counter), ", ".join("%s %.0fs" % (name.rsplit(".", 1)[1], seconds) for name, seconds in slowest))
    if retried:
        note += "; passed only when run alone: " + ", ".join(retried)
    return not failed, "\n".join(failed), time.time() - started, note


def engine_tests(ids, strict=False):
    """python_tests in the cached environment, the warm-up and the recorded times included."""
    started = time.time()
    cache = cache_dir()
    env = engine_env(cache)
    warm(env)
    path = os.path.join(cache, "timings.json")
    timings = read_timings(path)
    passed, output, _, note = python_tests(ids, strict, env, timings)
    with tempfile.NamedTemporaryFile("w", dir=cache, delete=False, encoding="utf-8") as file:
        json.dump(timings, file)
    os.replace(file.name, path)
    return passed, output, time.time() - started, note


def selector():
    """The runner's own check: each kind of path picks the checks it needs, and --all --list names every check."""
    expected = {
        "tests/check.py": ("selector",),
        "tests/engine.py": ("board", "verify"),
        "tests/test_board.py": ("board",),
        "tests/test_canary.py": ("board",),
        "tests/live_canary.py": ("board",),
        "tests/fixtures/canary/team/run/events.jsonl": ("board",),
        "skills/swarm/scripts/verify.py": ("board", "verify"),
        "skills/swarm/scripts/board/roster.py": ("board", "verify", "units"),
        "hooks/graph.test.tsx": ("types", "units"),
        "hooks/advisor.test.ts": ("types", "units"),
        "hooks/phases.test.ts": ("types", "units"),
        "hooks/handback.test.ts": ("types", "units"),
        "hooks/register.pane.test.tsx": ("types", "host", "validate"),
        "hooks/register.milestone.test.tsx": ("types", "host", "validate"),
        "hooks/register.guard.test.tsx": ("types", "host", "validate"),
        "hooks/register.handback.test.tsx": ("types", "host", "validate"),
        "hooks/register.fixtures.tsx": ("types", "host", "validate"),
        "hooks/register.tsx": ("types", "units", "host", "validate"),
        "hooks/guard/shell.ts": ("types", "units", "host", "validate"),
        "skills/swarm/SKILL.md": ("units", "validate"),
        "README.md": ("units", "validate"),
        "skills/swarm/references/rework.md": ("validate",),
        "../../.github/workflows/swarm-checks.yml": ("selector",),
        "../../ARCHITECTURE.md": ("rules",),
        "../../.claude-plugin/marketplace.json": ("validate",),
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
    # A unit test file the workflow's bun run does not name never runs in CI: a revert of what it proves merges green.
    try:
        with open(os.path.join(ROOT, "../../.github/workflows/swarm-checks.yml"), encoding="utf-8") as file:
            bun = next((row for row in file.read().split("\n") if "bun test" in row), "")
    except OSError:
        bun = ""
    unrun = [path for path in UNITS if path not in bun]
    if unrun:
        wrong.append("the workflow's bun test line runs no %s" % ", ".join(unrun))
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
        def flaky_cmd(_args, _env=None, _limit=None):
            calls["n"] += 1
            return (calls["n"] > 1, "FAIL: one (t.C.one)\n", 0.01)
        globals()["command"] = flaky_cmd
        pair, said = ["t.C.one", "t.C.two"], io.StringIO()
        with contextlib.redirect_stdout(said):
            passed, _, _, note = python_tests(pair, strict=False)
            calls["n"] = 0
            strict_passed, strict_output, _, _ = python_tests(pair, strict=True)
        if not passed:
            wrong.append("python_tests(strict=False) did not retry flaky failure")
        if not note.endswith("passed only when run alone: one"):
            wrong.append("python_tests named more than the test that failed in the chunk: " + note)
        if strict_passed:
            wrong.append("python_tests(strict=True) masked first-attempt failure")
        if strict_output != "t.C.one":
            wrong.append("python_tests(strict=True) returned %r, not the failed test's name" % strict_output)
    finally:
        globals()["command"] = orig_cmd
    # --only names a side: alone it is a mistake, not "both".
    if subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "--all", "--list", "--only"], cwd=ROOT, capture_output=True).returncode == 0:
        wrong.append("--only without a value was accepted")
    if not asks_trust(b"\x1b[2GYes,\x1b[6GI\x1b[8Gtrust\x1b[14Gthis\x1b[19Gfolder"):
        wrong.append("asks_trust missed the trust prompt, whose words arrive between cursor moves")
    # A host that ignores SIGTERM is killed rather than waited on: write_types used to wait with no bound at all.
    with tempfile.TemporaryDirectory() as folder:
        stubborn = os.path.join(folder, "host")
        with open(stubborn, "w", encoding="utf-8") as file:
            file.write("#!/bin/sh\ntrap '' TERM HUP\nsleep 30\n")
        os.chmod(stubborn, 0o700)  # the owner runs it: no other permission of this temp folder is needed
        held_types = (globals()["TYPES_STAMP"], globals()["TYPES_TOOLS"])
        globals()["TYPES_STAMP"], globals()["TYPES_TOOLS"] = (os.path.join(folder, name) for name in ("claude-code.d.ts", "tools.d.ts"))
        try:
            began = time.time()
            why_bound = write_types(stubborn, "0.0.0", wait=0.2)
        finally:
            globals()["TYPES_STAMP"], globals()["TYPES_TOOLS"] = held_types
        if time.time() - began > STOP_WAIT + 5:
            wrong.append("write_types waited %ds on a host that ignores SIGTERM, past STOP_WAIT (%ds)"
                         % (time.time() - began, STOP_WAIT))
        if "no declarations" not in why_bound:
            wrong.append("write_types answered %r for a host that never wrote them" % why_bound)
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
        for name, line in (("bad.yml", "- run: python3 -m pip install --only-binary :all: ruff==0.17.8"), ("good.yml", "- run: \"python3 -m pip install --only-binary ':all:' ruff==0.17.8\"")):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as file:
                file.write("steps:\n  %s\n" % line)
        if not unparsed(folder).startswith("bad.yml is not YAML"):
            wrong.append("unparsed let a workflow line with ': ' in an unquoted value through: %r" % unparsed(folder))
        os.remove(os.path.join(folder, "bad.yml"))
        if unparsed(folder):
            wrong.append("unparsed refused a workflow line whose value is quoted: %r" % unparsed(folder))
        # GitHub runs *.yaml as well as *.yml: a broken one of either merges green.
        with open(os.path.join(folder, "bad.yaml"), "w", encoding="utf-8") as file:
            file.write("steps:\n  - run: python3 -m pip install --only-binary :all: ruff==0.17.8\n")
        if not unparsed(folder).startswith("bad.yaml is not YAML"):
            wrong.append("unparsed did not read a .yaml workflow: %r" % unparsed(folder))
        os.remove(os.path.join(folder, "bad.yaml"))
    with open(os.path.join(ROOT, "../../.github/workflows/swarm-checks.yml"), encoding="utf-8") as file:
        workflow = file.read()
    for tool, version in (("ruff", RUFF), ("pyright", PYRIGHT)):
        installed = re.findall(tool + r"==([0-9.]+)", workflow)
        if installed != [version, version]:
            wrong.append("the workflow installs %s %s in its two Python jobs, not %s twice" % (tool, installed, version))
    # As a unit test it never names: a step taken out proves nothing in CI from then on, and no check goes red.
    for step, times in (("claude plugin test .", 1), ("claude plugin validate --strict .", 2), ("tests/check.py --authors", 1),
                        ('actionlint" -color', 1)):
        if len(re.findall(r"^[^#\n]*" + re.escape(step), workflow, re.M)) != times:
            wrong.append("the workflow does not run `%s` in %d step(s)" % (step, times))
    held = {name: globals()[name] for name in ("changed", "touched_tests", "ROOT")}
    try:
        # A board edit narrowed to one test does not hold the parity test: the vectors' own check still runs.
        globals()["changed"] = lambda base: ["tests/parity.json", "tests/test_board.py"]
        globals()["touched_tests"] = lambda path, base: ["tests.test_board.BoardRegressions.test_one"]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            main(["--list", "--only", "py"])
        if out.getvalue().split("\n")[1:6] != ["rules", "lint", "pytypes", "parity", "board: 1 tests"]:
            wrong.append("a narrowed board edit beside parity.json listed %r" % out.getvalue())
        for path in ("ruff.toml", "tests/engine.py", "pyrightconfig.json", "tests/pyright-baseline.json"):
            globals()["changed"] = lambda base, path=path: [path]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                main(["--list", "--only", "py"])
            if not {"lint", "pytypes"} <= set(out.getvalue().split("\n")):
                wrong.append("%s did not pick lint and pytypes: listed %r" % (path, out.getvalue()))
        # A canary edit runs the canary's tests alone, and beside one narrowed board test both. A fixture is not read as Python.
        canary, report = len(module_tests("test_canary")), next(glob.iglob(os.path.join(ROOT, "tests/fixtures/canary/**/coverage-report.txt"), recursive=True))

        def read_as_python(path: str, base: "str | None") -> "list[str]":
            if not path.endswith(".py"):
                wrong.append("%s was read as a Python test file" % path)
            return ["tests.test_board.BoardRegressions.test_one"]
        globals()["touched_tests"] = read_as_python
        for paths, count in ((["tests/live_canary.py"], canary), ([os.path.relpath(report, ROOT), "tests/test_board.py"], canary + 1)):
            globals()["changed"] = lambda base, paths=paths: paths
            with contextlib.redirect_stdout(io.StringIO()) as out:
                main(["--list", "--only", "py"])
            if "board: %d tests" % count not in out.getvalue().split("\n"):
                wrong.append("%s did not pick %d tests: listed %r" % (paths, count, out.getvalue()))
        globals()["changed"] = lambda base: ["skills/swarm/SKILL.md"]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            main(["--list", "--only", "py"])
        if "lint" in out.getvalue().split("\n"):
            wrong.append("a text-only edit picked lint: listed %r" % out.getvalue())
        # A text past its ceiling, an agent file with none, and a missing text are each named.
        with tempfile.TemporaryDirectory() as repo:
            globals()["ROOT"] = repo
            os.makedirs(os.path.join(repo, "agents"))
            for name, size in (("worker", 17500), ("explorer", 8501), ("scout", 1)):
                with open(os.path.join(repo, "agents/%s.md" % name), "w", encoding="utf-8") as file:
                    file.write("x" * size)
            found = over_ceiling()
        globals()["ROOT"] = held["ROOT"]
        named = {"agents/scout.md has no byte ceiling", "agents/explorer.md holds 8501 bytes, over its ceiling of 8500",
                 "skills/swarm/SKILL.md is missing"}
        if not named <= set(found) or any("worker" in line for line in found):
            wrong.append("over_ceiling() found %r" % found)
        # The shared block: the same in both, a line changed, one copy longer, and a file without its closing mark.
        begin, end = SHARED_MARKS
        whole = "%s\none\ntwo\n%s\n" % (begin, end)
        for copy, told in ((whole, ""), (whole.replace("two", "2"), "SKILL.md:3 and agents/coordinator.md:5:\n  two\n  2"),
                           (whole.replace("two", "two\nthree"), "SKILL.md:4 and agents/coordinator.md:6:\n  %s\n  three" % end),
                           (whole.replace(end, ""), "agents/coordinator.md does not hold one block")):
            with tempfile.TemporaryDirectory() as repo:
                globals()["ROOT"] = repo
                for path, text in zip(SHARED_IN, (whole, "its own\nintro\n" + copy)):
                    os.makedirs(os.path.dirname(os.path.join(repo, path)))
                    with open(os.path.join(repo, path), "w", encoding="utf-8") as file:
                        file.write(text)
                drift = "\n".join(shared_drift())
            globals()["ROOT"] = held["ROOT"]
            if (told not in drift) if told else drift:
                wrong.append("shared_drift() said %r, not %r" % (drift, told))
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
            with open(os.path.join(repo, "ARCHITECTURE.md"), "w", encoding="utf-8"):
                pass
            missing = {"skills/swarm/scripts/board.py", 'hooks/a"b.ts', ".github/workflows/w.yml"} - set(changed(None))
            globals()["ROOT"] = os.path.join(repo, "hooks")  # below the top, as the plugin is
            missing |= {"../.github/workflows/w.yml", "../ARCHITECTURE.md"} - set(changed(None))
        if missing:
            wrong.append("changed() left out %s" % sorted(missing))
    finally:
        globals().update(held)
    wrong += config_cases() + author_cases() + cache_cases() + type_cases() + turn_cases() + chunk_cases() + rules_cases()
    return not wrong, "\n".join(wrong), time.time() - started


def config_cases() -> list:
    """A setting written to the repository's own config is named without its value; a branch's own are left out."""
    held, wrong = ROOT, []
    with tempfile.TemporaryDirectory() as repo:
        globals()["ROOT"] = repo
        try:
            git("init", "-q")
            before = own_config()
            git("config", "branch.a.remote", "origin")
            quiet = config_changed(before)
            git("config", "user.name", "Somebody")
            told = config_changed(before)
            # One key twice, then its values the other way round: git now uses the other one.
            git("config", "--add", "user.name", "Another")
            before = own_config()
            for name, option in (("Another", "--replace-all"), ("Somebody", "--add")):
                git("config", option, "user.name", name)
            turned = config_changed(before)
        finally:
            globals()["ROOT"] = held
    if quiet or not told.startswith("user.name changed") or "Somebody" in told:
        wrong.append("config_changed() said %r, then %r" % (quiet, told))
    if not turned.startswith("user.name changed"):
        wrong.append("config_changed() said %r of one key's values in another order" % turned)
    with unittest.mock.patch.dict(os.environ, GIT_DIR="/elsewhere/.git"):
        forget_git()
        if "GIT_DIR" in os.environ:
            wrong.append("forget_git() left GIT_DIR")
    return wrong


def author_cases() -> "list[str]":
    """A commit under a test's author is named, wherever it stands between the two ends; a person's is not, nor one outside."""
    held, wrong = ROOT, []
    with tempfile.TemporaryDirectory() as repo:
        globals()["ROOT"] = repo
        try:
            git("init", "-q")

            def commit(name: str, email: str) -> str:
                git("-c", "user.name=" + name, "-c", "user.email=" + email, "-c", "commit.gpgsign=false",
                    "-c", "core.hooksPath=/dev/null", "commit", "-q", "--allow-empty", "-m", "one")
                return git("rev-parse", "HEAD").strip()
            for name, email, is_named in (("Test", "test@example.com", True), ("t", "t@t", True), ("x", "x@x", True),
                                          ("t", "t@example.invalid", True), ("t", "t@mail.Example.com", True),
                                          ("Ann", "ann@notexample.com", False), ("Ann", "ann@users.noreply.github.com", False)):
                base = commit("Test", "test@example.com")
                commit(name, email)
                head = commit("Ann", "ann@users.noreply.github.com")
                found = placeholder_authors(base, head)
                if len(found) != is_named or (is_named and "%s <%s>" % (name, email) not in found[0]):
                    wrong.append("placeholder_authors() said %r of a commit by %s" % (found, email))
        finally:
            globals()["ROOT"] = held
    return wrong


def type_cases() -> list:
    """A type error fails only past its recorded count, wherever in its folder it stands."""
    def report(*items):
        return type_errors({"generalDiagnostics": [
            {"file": os.path.join(ROOT, path), "severity": severity, "rule": "reportX", "message": message + "\n  detail",
             "range": {"start": {"line": 4}}} for path, message, severity in items]})
    board, moved, test = ("skills/swarm/scripts/board.py", "skills/swarm/scripts/posts.py", "tests/test_board.py")
    recorded = {"skills": {"reportX: old": 1}}
    wrong = []
    for name, found, expected in (
        ("a recorded error", report((board, "old", "error")), (0, 0)),
        ("one moved to another file of its folder", report((moved, "old", "error")), (0, 0)),
        ("a second one like it", report((board, "old", "error"), (moved, "old", "error")), (1, 0)),
        ("the same one in the tests", report((board, "old", "error"), (test, "old", "error")), (1, 0)),
        ("another one", report((board, "old", "error"), (board, "new", "error")), (1, 0)),
        ("a warning", report((board, "old", "error"), (board, "new", "warning")), (0, 0)),
        ("a fixed one", report(), (0, 1)),
    ):
        new, gone = new_type_errors(found, recorded)
        if (len(new), gone) != expected:
            wrong.append("%s: %r new and %d gone, not %r" % (name, new, gone, expected))
    return wrong


# Tests for `chunk_cases`: one that leaves state for the next, one that fails on its own, one that never ends.
SAMPLES = """
import os, subprocess, unittest
left = []
class Leak(unittest.TestCase):
    def test_a_leaks(self): left.append(1)
    def test_b_sees_it(self): self.assertEqual(left, [])
    def test_c_is_broken(self): self.fail("always")
class Hang(unittest.TestCase):
    def test_hangs(self):
        with subprocess.Popen(["sleep", "60"]) as child:
            with open(os.environ["CHECK_CHILD"], "w") as file: file.write(str(child.pid))
"""


def ended_once(run: "subprocess.Popen[bytes]", ready: "typing.Callable[[], bool]") -> bool:
    """Whether RUN ends within 20 seconds of a SIGTERM, sent once READY() or after 30 seconds. It is ended and reaped also
    when this process is interrupted while it waits."""
    until = time.monotonic() + 30
    try:
        while not ready() and time.monotonic() < until:
            time.sleep(0.05)
    finally:
        run.terminate()
        try:
            run.wait(20)
        except subprocess.TimeoutExpired:
            run.kill()
            run.wait()
    return run.returncode != -signal.SIGKILL


def chunk_cases() -> list:
    """What python_tests says of a chunk that leaks state, fails in part, hangs, cannot start or is interrupted."""
    wrong = []
    leak = ["check_samples.Leak.test_" + name for name in ("a_leaks", "b_sees_it", "c_is_broken")]
    hang = ["check_samples.Hang.test_hangs"]
    held = globals()["HANG_FLOOR"], globals()["HANG_TIMES"]

    def gone(path):
        try:
            with open(path, encoding="utf-8") as file:
                pid = int(file.read())
        except (OSError, ValueError):  # a busy machine: ended before it started its child
            return True
        for _ in range(100):  # init reaps it in its own time
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.05)
        return False

    with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
        with open(os.path.join(folder, "check_samples.py"), "w", encoding="utf-8") as file:
            file.write(SAMPLES)
        child = os.path.join(folder, "child")
        env = dict(os.environ, PYTHONPATH=folder, CHECK_CHILD=child)
        cause = "test_b_sees_it (perhaps by state left by a test before it: test_a_leaks)"
        passed, _, _, note = python_tests(leak[:2], env=env)
        if not passed or cause not in note or "2 tests in 3 processes" not in note:
            wrong.append("a leak between two tests: %r, %s" % (passed, note))
        passed, output, _, note = python_tests(leak, env=env)
        if passed or cause not in note or "test_c" in note.split("alone:")[-1] or "test_c_is_broken failed alone" not in output:
            wrong.append("a leak beside a test that fails alone: %r, %s\n%s" % (passed, note, output))
        if python_tests(leak[:2], strict=True, env=env)[:2] != (False, leak[1]):
            wrong.append("strict passed over a leak")
        try:
            globals()["HANG_FLOOR"], globals()["HANG_TIMES"] = 2, 0
            for strict in (True, False):
                passed, output, _, _ = python_tests(hang, strict=strict, env=env)
                if passed or hang[0] not in output or not gone(child):
                    wrong.append("a hung test, strict=%s: %r, %s" % (strict, passed, output))
                with contextlib.suppress(OSError):
                    os.unlink(child)
        finally:
            globals()["HANG_FLOOR"], globals()["HANG_TIMES"] = held
        # A command that exits before the child it left in the background: the child is ended with it.
        with contextlib.suppress(OSError):
            os.unlink(child)
        passed, output, _ = command(["sh", "-c", 'sleep 60 & echo $! > "$0"', child])
        if not passed or not os.path.exists(child) or not gone(child):
            wrong.append("a command's background child: %r, %s" % (passed, output))
        with contextlib.suppress(OSError):
            os.unlink(child)
        # An interrupted run ends its tests: they are in groups of their own, which no signal to it reaches.
        code = "import sys; sys.path.insert(0, 'tests'); import check; check.catch_signals(); check.python_tests(%r)" % hang
        with subprocess.Popen([sys.executable, "-B", "-c", code], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as run:  # nosec B603: this interpreter on code written here, no shell
            if not ended_once(run, lambda: os.path.exists(child) and os.path.getsize(child) > 0):
                wrong.append("an interrupted run waited for its hung test")
        if not gone(child):
            wrong.append("an interrupted run left its test running")
        # This self-test interrupted while it waits: what it started is ended first.
        with subprocess.Popen(["sleep", "60"]) as run:  # nosec B603 B607: a fixed command, no shell
            with contextlib.suppress(SystemExit):
                ended_once(run, sys.exit)
            if run.poll() is None:
                run.kill()
                wrong.append("an interrupted wait left its process running")
    held_popen = subprocess.Popen
    try:
        def refused(*_args, **_options):
            raise BlockingIOError(35, "Resource temporarily unavailable")
        setattr(subprocess, "Popen", refused)
        with contextlib.redirect_stdout(io.StringIO()):
            passed, output, _, _ = python_tests(leak[:1])
        if passed or "could not start" not in output:
            wrong.append("a test process that could not start: %r, %s" % (passed, output))
    finally:
        setattr(subprocess, "Popen", held_popen)
    limits = [hang_limit(["a"], {"a": 1.0}), hang_limit(["a", "b"], {"a": 20.0, "b": 10.0})]
    if limits != [HANG_FLOOR, 30 * HANG_TIMES]:
        wrong.append("hang_limit gave %r" % limits)
    return wrong


def rules_cases() -> list:
    """rules_broken runs the document's own block: it fails on a line said, on a failed command, and on no block at all."""
    page = "## Rules that must hold\n```sh\n: '$.agent.spawn('\n%s\n```\n## Next\n"
    return ["rules_broken said %r of %s" % (not passed, name) for name, text, passed in (
        ("a block that says nothing", page % "test -d plugins/swarm", True),
        ("a rule that does not hold", page % "echo missing: x", False),
        ("a command that fails", page % "false", False),
        ("a block that runs this file", page % "true tests/check.py", False),
        ("a page without the section", "## Next\n", False)) if rules_broken(text)[0] != passed]


def turn_cases() -> list:
    """machine_turn keeps a second run out while it is held, and lets it in afterwards."""
    with tempfile.TemporaryDirectory() as folder, open(os.path.join(folder, "turn.lock"), "a") as other:
        with machine_turn(folder):
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return ["machine_turn let a second run in"]
            except BlockingIOError:
                pass
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return ["machine_turn held the machine past its check"]
    return []


def cache_cases() -> list:
    """cache_dir uses <base>/swarm-checks-<uid> only when it is private_dir as found; read_timings drops bad times."""
    wrong = []
    if not hasattr(os, "getuid"):
        return wrong
    with tempfile.TemporaryDirectory() as base, contextlib.redirect_stderr(io.StringIO()):
        path = os.path.join(base, "swarm-checks-%d" % os.getuid())
        if cache_dir(base) != path or not private_dir(path):
            wrong.append("cache_dir did not make a private folder where none was")
        os.chmod(path, 0o700)
        if cache_dir(base) != path:
            wrong.append("cache_dir passed over its own 0700 folder")
        os.rmdir(path)
        mask = os.umask(0)  # so the folder is found with its group bits, as one another user made would be
        try:
            os.mkdir(path, 0o750)  # any group or other bit disqualifies it
        finally:
            os.umask(mask)
        if cache_dir(base) == path:
            wrong.append("cache_dir used a folder its group can read")
        os.rmdir(path)
        target = os.path.join(base, "elsewhere")
        os.mkdir(target, 0o700)
        os.symlink(target, path)
        if cache_dir(base) == path:
            wrong.append("cache_dir used a link to a folder")
        os.unlink(path)
        open(path, "w").close()
        if cache_dir(base) == path:
            wrong.append("cache_dir used a file in the folder's place")
        timings = os.path.join(base, "timings.json")
        with open(timings, "w", encoding="utf-8") as file:
            json.dump({"a": 1.5, "b": "slow", "c": True, "d": -1, "e": None}, file)
        if read_timings(timings) != {"a": 1.5}:
            wrong.append("read_timings kept %r" % read_timings(timings))
        with open(timings, "w", encoding="utf-8") as file:
            file.write("[1, 2")
        if read_timings(timings) != {}:
            wrong.append("read_timings trusted a damaged file")
    return wrong


def catch_signals() -> None:
    """A signal that ends this run is an exit like any other, so that `command` ends the groups it waits for."""
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda got, _frame: sys.exit(128 + got))


def main(argv):
    catch_signals()
    forget_git()
    if argv == ["--record-types"]:
        return record_types()
    if argv[:1] == ["--authors"] and len(argv) == 3:
        found = placeholder_authors(argv[1], argv[2])
        print("\n".join([*found, "Give these commits their real author before the merge."] if found else ["no commit under a test's author"]))
        return 1 if found else 0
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
                picked.update(("lint", "pytypes"))
            if "canary" in path and checks == ("board",):  # its own tests, whatever changed in it: they take a second
                named = module_tests("test_canary")  # before `touched_tests`, which reads Python: a fixture is none
            else:  # a test file's own edit may name single tests; any other reason to run its module runs all of it
                named = touched_tests(path, base) if checks in (("board",), ("verify",)) and os.path.exists(os.path.join(ROOT, path)) else None
            if named is None:
                whole.update(check for check in checks if check in ("board", "verify"))
            else:
                narrowed[checks[0]] = sorted({*narrowed.get(checks[0], ()), *named})
        picked.add("rules")  # a fifth of a second, and any file of the engine or the hooks can break one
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
    failures, config = 0, own_config()
    if "user.name\nTest" in config:
        print("WARNING: this repository's own git config names the author Test, in every worktree: set user.name and user.email "
              "right before you commit", flush=True)
    # Both engine modules share one pool, so their long tests overlap.
    engine = [check for check in picked if check in ids]
    for check in [check for check in picked if check not in ids] + (["engine"] if engine else []):
        note = ""
        with machine_turn(cache_dir()) if check in TIMED else contextlib.nullcontext():
            if check == "engine":
                passed, output, took, note = engine_tests([name for module in engine for name in ids[module]], strict=strict)
                note = "%s: %s" % (" and ".join(engine), note)
            elif check == "selector":
                passed, output, took = selector()
            elif check == "rules":
                passed, output, took = rules_broken()
            elif check == "lint":
                ruff = pinned("ruff", RUFF)
                if ruff is None:
                    passed, output, took = False, not_found("ruff", RUFF), 0.0
                else:
                    passed, output, took = command([*ruff, "check", "--no-cache", "skills/swarm/scripts", "tests"])
            elif check == "pytypes":
                passed, output, took, note = pytypes()
            elif check == "parity":
                passed, output, took = command([sys.executable, "-B", "-m", "unittest", PARITY])
            elif check == "types":
                passed, output, took = command(list(TSC))
                note = "; ".join(part for part in (drift[1] and "NOT the host's API: %s, so only validate checks the hooks against the host" % drift[1],
                                                   written, drift[2]) if part)
            elif check == "units":
                passed, output, took = command(["bun", "test", *UNITS])
            elif binary is None:
                passed, output, took = False, "claude was not found on PATH or in the desktop app: this check did NOT run", 0.0
            elif check == "host":
                passed, output, took = command([binary, "plugin", "test", "."])
                output = "\n".join(line for line in output.split("\n") if not line.startswith("(pass)"))
            else:
                passed, output, took = command([binary, "plugin", "validate", "."])
                listed, said, more = command([binary, "plugin", "validate", "../.."])  # the marketplace manifest above it
                passed, output, took = passed and listed, output + ("" if listed else "\n" + said), took + more
                # A type error against the host's current API is printed as a warning and still exits 0 (CI runs --strict).
                passed = passed and "not type-checked" not in output.lower() and "error TS" not in output
                # The plugin's own text: a later phase whose reference is not in the plugin opens a wake that carries nothing.
                gaps = references_missing() + over_ceiling() + shared_drift()
                if gaps:
                    passed = False
                    output = (output + "\n" + "\n".join(gaps)).strip()
        failures += not passed
        print("%s %-8s %5.1fs%s" % ("ok  " if passed else "FAIL", check, took, "  " + note if note else ""), flush=True)
        if not passed:
            print(output.strip()[-6000:], flush=True)
    leaked = config_changed(config)
    if leaked:
        print("FAIL config   " + leaked, flush=True)
    return 1 if failures or leaked else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
