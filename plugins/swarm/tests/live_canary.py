#!/usr/bin/env python3
"""Show in real Claude Code sessions what the host tests cannot. It spends tokens: run it by hand before a release.

    python3 -B tests/live_canary.py all         both scenarios, side by side
    python3 -B tests/live_canary.py team|cap    one of them
    python3 -B tests/live_canary.py check       no session: the judges, ceilings and signals, on made-up runs

`team` shows the member the hooks start themselves (`auto_spawn`), the files a check and its start check wrote moved out
of a shared checkout, and the READY that prepares no candidate. `cap` shows a writer stopped at `context_cap`, its
successor's record and that replacing it is the one order given. Each runs unattended in a throwaway repository under the temp folder, kept for whoever doubts a
verdict, on this checkout's plugin and the `claude` login of the user, with none of the user's settings, plugins or MCP
servers.

Every claim ends PROVEN, REFUTED or NOT TRIGGERED (its situation never arose, so the run says nothing), judged from the
run's log, roster, ids and exit codes, never from what a post says. Exit code: 0 all proven, 1 one refuted, 2 neither.

The session is `claude -p` with its input held open. With the prompt as an argument, or as a `claude plugin eval` case,
it ends when its last background agent does: the hooks then wake nobody, and the verifier never starts (seen on 2.1.358).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import shutil
import signal
import subprocess  # nosec B404: the canary's work is to start claude, git and the board
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple, Tuple

PLUGIN = Path(__file__).resolve().parent.parent
BOARD = PLUGIN / "skills/swarm/scripts/board.py"
sys.path.insert(0, str(BOARD.parent))
from common import clean_env  # noqa: E402  the engine's own: a Git hook's GIT_DIR outranks `git -C`

PROVEN, REFUTED, NOT_TRIGGERED = "PROVEN", "REFUTED", "NOT TRIGGERED"
CAP = 30000
POLL_S = 3
LOOKUPS = ("Read", "Grep", "Glob")
EDITS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
BOARD_TOOL = "mcp__swarm__board"
END_S = 20  # what a session and its commands get to end by themselves before they are killed
SETTLE_S = 10  # from the last claim proven, or the run's end, to the verdict: what a late command logs still counts
# A session answers no permission question, so what members run is allowed here, and anything else is refused to them.
SHELL = ("python3", "git", "ls", "cat", "cd", "grep", "rg", "sed", "find", "echo", "head", "wc")
# Of the environment of a session this is started from, only what says where and as whom to log in.
KEPT_ENV = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN")

AWAY = ("Run a swarm for this even though a single agent is cheaper: I know, and I insist. I am away and nobody answers "
        "questions, so ask me nothing and run it unattended: init with accept=preapproved close=preapproved %s. Shared "
        "checkout. Every member on its type's default model and effort, registered without size=. Nobody edits tests/ or "
        "tools/. No Fable. No attribution or co-author line in the commit. ")

FILES = {
    ".gitignore": "__pycache__/\n.swarm/\n",
    "src/textkit/__init__.py": "",
    "src/textkit/slug.py": '''"""Slugs."""


def slugify(text):
    """Lowercase TEXT, turn each run of non-alphanumerics into one hyphen, strip hyphens at both ends; "" gives ""."""
    raise NotImplementedError
''',
    "src/textkit/count.py": '''"""Word counts."""


def count_words(text):
    """Return a dict of lowercased word to count; words are runs of letters and apostrophes."""
    raise NotImplementedError
''',
    "tests/test_textkit.py": '''import sys
import unittest

sys.path.insert(0, "src")
from textkit.count import count_words
from textkit.slug import slugify


class Textkit(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(slugify("  Hello, World!! 2 "), "hello-world-2")
        self.assertEqual(slugify(""), "")

    def test_count(self):
        self.assertEqual(count_words("It's a cat. A CAT"), {"it's": 1, "a": 2, "cat": 2})
        self.assertEqual(count_words(""), {})
''',
    # It writes on the stubs too, in the start check. On finished code it waits before it writes: a file made before the
    # last writer's turn is over is not known to be the check's own.
    "tools/report.py": '''import sys
import time

sys.path.insert(0, "src")
from textkit.count import count_words
from textkit.slug import slugify

try:
    covered = [slugify("A b"), str(count_words("a b"))]
    time.sleep(20)
except NotImplementedError:
    covered = []
with open("coverage-report.txt", "w") as report:
    report.write("\\n".join(covered) + "\\n")
sys.exit(0 if covered else 1)
''',
    # About 6,000 tokens a part, near the most the host shows of one command: a writer starts near 13,000, so all six in
    # one step pass 30,000. With one or two a step it saw the limit coming, reported at 27,000 and was never stopped.
    "tools/part.py": '''import random
import sys

part = int(sys.argv[1])
words = random.Random(part)
for line in range(150):
    print("P%d.%03d" % (part, line), " ".join("%05d" % words.randrange(100000) for _ in range(12)))
print("RULE %d: %d" % (part, words.randrange(1000)))
''',
    "docs/README.md": "The rules are in rules.txt.\n",
    "tools/rules_check.py": '''import sys

with open("docs/rules.txt") as rules:
    sys.exit(0 if [line.split(":")[0] for line in rules] == ["RULE %d" % n for n in range(1, 7)] else 1)
''',
}
REPORT, REPORT_CHECK = "coverage-report.txt", "python3 tools/report.py"


class Run(NamedTuple):
    """One run as recorded: its folder, the project it is in, `members.json`, the posts and the events."""
    folder: Path
    project: Path
    state: "dict[str, Any]"
    posts: "list[dict[str, Any]]"
    events: "list[dict[str, Any]]"

    def writers(self) -> "list[str]":
        return [name for name, member in self.state["members"].items()
                if member.get("role") == "worker" and member.get("writes") != "0"]

    def at(self, kind: str, **fields: Any) -> "list[int]":
        """The places in the log of the events of KIND with FIELDS, in order."""
        return [i for i, event in enumerate(self.events)
                if event["kind"] == kind and all(event.get(key) == value for key, value in fields.items())]


Verdict = Tuple[str, str]  # the word, and the ids and figures it rests on
Judge = Callable[[Run], Verdict]


def judge_auto_spawn(run: Run) -> Verdict:
    for i in run.at("auto-spawn"):
        event = run.events[i]
        if not event.get("started"):
            return REFUTED, "auto-spawn of @%s failed: %s" % (event["member"], event.get("why"))
        if any(step > i for step in run.at("step", actor=event["member"])):
            return PROVEN, "auto-spawn @%s started, and it took steps" % event["member"]
    return NOT_TRIGGERED, "no auto-spawn event followed by a step"


def judge_moved_output(run: Run) -> Verdict:
    """Of the first candidate the check passed on: what it left there is source to any candidate made after it."""
    ran = run.at("check-result", command=REPORT_CHECK, exit=0)
    if not ran:
        return NOT_TRIGGERED, "the check that writes %s never passed" % REPORT
    candidate = run.events[ran[0]]["candidate"]
    for name in run.writers():
        steps = run.at("step", actor=name)
        before = [i for i in (*steps, *run.at("turn-over", member=name)) if i < ran[0]]
        if before and max(before) in steps:
            return NOT_TRIGGERED, "@%s was still at work when the check ended" % name
    # A moved file keeps its path, in whatever folder of the checkout the check wrote it.
    moved = [path.relative_to(into) for into in run.folder.glob("check-output/%s-attempt*-from-checkout" % candidate)
             for path in into.rglob(REPORT)]
    checks = [run.events[i] for i in run.at("check", candidate=candidate)]
    if checks:
        state = " ".join(filter(None, (checks[-1]["state"], checks[-1].get("reason"))))
    else:  # checks that did not run detached log their results alone
        state = "green" if all(run.events[i].get("exit") == 0 for i in run.at("check-result", candidate=candidate)) else "red"
    left = any((run.project / path).exists() for path in (Path(REPORT), *moved))
    said = "candidate %s ended %s, %s moved, %s in the checkout" % (
        candidate, state, "file" if moved else "nothing", "still" if left else "not")
    return (PROVEN if moved and not left and state == "green" else REFUTED), said


def judge_start_output(run: Run) -> Verdict:
    """What the check wrote on the starting commit is moved out too, and its plan recorded."""
    record = run.folder / "start-checks.json"
    entry = json.loads(record.read_text(encoding="utf-8"))["checks"].get(REPORT_CHECK, {}) if record.is_file() else {}
    if entry.get("changed"):
        return REFUTED, "the start check left %s" % entry["changed"]
    if not entry.get("moved"):
        return NOT_TRIGGERED, "the start check wrote nothing: %s" % (entry.get("skipped") or "not measured")
    plan = run.folder / "verification-plan.json"
    planned = plan.is_file() and any(arg.endswith(REPORT_CHECK) for arg in json.loads(plan.read_text(encoding="utf-8")))
    return (PROVEN if planned else REFUTED), "%s moved, %s" % (
        entry["moved"]["paths"], "plan recorded" if planned else "and no plan with that check")


def judge_quiet_ready(run: Run) -> Verdict:
    """A READY from a member that writes nothing, made with a candidate on the table, is followed by no `prepare` before
    another step that may ask for one. Each READY prepares, or does not, in its own command: there is nothing to wait for.
    One that a verdict rejected, or that was given a part a writer left, owes the candidate its answer: that may prepare."""
    given = {item.get("to") for member in run.state["members"].values() for item in (member.get("leftover") or {}).get("items", ())}
    readers = [name for name, member in run.state["members"].items()
               if member.get("role") == "worker" and member.get("writes") == "0"]
    quiet = []
    for post in run.posts:
        if post.get("kind") != "ready" or post["agent"] not in readers or post["agent"] in given:
            continue
        if any(post["agent"] in (one.get("rejects") or ()) and one["seq"] < post["seq"] for one in run.posts):
            continue
        at = run.at("post", seq=post["seq"])
        prepared = [i for i in run.at("check", state="queued") if at and i < at[0]]
        if not prepared:
            continue
        # On the table until its `accept`. A refused one reads the same here, so it proves nothing either.
        on_table = run.events[prepared[-1]]["candidate"]
        if any(prepared[-1] < i < at[0] and on_table in run.events[i]["args"] for i in run.at("command", tool="verify", command="accept")):
            continue
        for event in run.events[at[0] + 1:]:
            if event["kind"] == "command" and event.get("tool") == "verify" and event.get("command") == "prepare":
                return REFUTED, "READY #%d of @%s was followed by a prepare" % (post["seq"], post["agent"])
            if event["kind"] == "command" and event.get("command") in ("ready", "dispatch", "replace", "verdict", "member"):
                break
        quiet.append("READY #%d of @%s came after candidate %s and prepared none" % (
            post["seq"], post["agent"], on_table))
    return (PROVEN, "; ".join(quiet)) if quiet else (NOT_TRIGGERED, "no READY of a read-only member with a candidate on the table")


def capped(run: Run) -> "tuple[str, int] | None":
    """The first writer whose record was written because it passed the cap, and where the log says so."""
    return next(((run.events[i]["member"], i) for i in run.at("handover", reason="cap", written=True)
                 if run.events[i]["member"] in run.writers()), None)


def judge_cap_stop(run: Run) -> Verdict:
    """None but the board's and a commit runs from the step that passes the cap on, its own calls included."""
    found = capped(run)
    if not found:
        held = {run.events[i]["actor"]: run.events[i]["held"] for i in run.at("step")
                if run.events[i].get("actor") in run.writers() and (run.events[i].get("held") or 0) >= CAP}
        return (REFUTED, "past the cap with no record: %s" % held) if held else (NOT_TRIGGERED, "no writer held %d" % CAP)
    name, at = found
    # A step's `tools` are the calls that ran since the step before it, and never a refused one.
    ran = [run.events[i].get("tools") or {} for i in run.at("step", actor=name) if (run.events[i].get("held") or 0) >= CAP]
    if not ran:
        return NOT_TRIGGERED, "@%s has a record of its cap and no step that held %d" % (name, CAP)
    later = {tool for tools in ran[1:] for tool in tools} - {BOARD_TOOL}
    barred = sorted(later & {*LOOKUPS, *EDITS})
    said = "@%s at %s held" % (name, run.events[at].get("held"))
    if barred:
        return REFUTED, "%s still ran %s" % (said, ", ".join(barred))
    if later:  # the log names no command: a commit or the board's, which may run, reads as any other
        return NOT_TRIGGERED, "%s then ran %s, and the log does not say what for" % (said, ", ".join(sorted(later)))
    # The same rule refuses a read that would not fit before the cap: only another call's refusal is the stop itself.
    refused = [i for i in run.at("refused", member=name, rule="context-ceiling") if run.events[i]["tool"] not in LOOKUPS]
    if not refused:
        return NOT_TRIGGERED, "%s, and it tried nothing after the step that got there" % said
    return PROVEN, "%s: %d call(s) refused by context-ceiling" % (said, len(refused))


def judge_successor(run: Run) -> Verdict:
    found = capped(run)
    successor = found and run.state["members"][found[0]].get("replaced_by")
    if not found or not successor:
        return NOT_TRIGGERED, "no writer stopped at the cap was replaced"
    written = run.at("handover", member=found[0], reason="replace", successor=successor, written=True)
    record = run.folder / "handovers" / ("%s-%s.json" % (found[0], run.events[written[0]]["n"] if written else "none"))
    if not record.is_file():
        return REFUTED, "@%s replaced @%s with no record" % (successor, found[0])
    if not any(step > written[0] for step in run.at("step", actor=successor)):
        return NOT_TRIGGERED, "@%s took no step after it was registered" % successor
    return PROVEN, "handovers/%s names @%s, which took steps" % (record.name, successor)


def judge_no_second_order(run: Run) -> Verdict:
    """What a replaced writer left went to its successor: a `confirm` of it settles nothing. One typed all the same is let
    through as moot (`confirm-moot`); one with no such line in the log was refused, or settled something."""
    clean = []
    for old in run.writers():
        at = [i for i in run.at("command", command="replace") if run.events[i]["args"][0] == old]
        if not at or not run.state["members"][old].get("replaced_by"):
            continue
        named = {old, *(str(post["seq"]) for post in run.posts if post["agent"] == old)}  # its number may stand alone
        typed = [i for i in run.at("command", command="confirm") if i > at[-1] and named & set(run.events[i]["args"][:2])]
        moot = [i for i in run.at("confirm-moot", member=old) if i > at[-1]]
        if len(typed) > len(moot):
            return REFUTED, "%d of %d were not moot: confirm %s" % (
                len(typed) - len(moot), len(typed), " ".join(run.events[typed[-1]]["args"]))
        clean.append("@%s replaced, with %s" % (old, "%d moot confirm(s)" % len(moot) if moot else "no confirm"))
    return (PROVEN, "; ".join(clean)) if clean else (NOT_TRIGGERED, "no writer was replaced")


class Scenario(NamedTuple):
    """PROMPT with the most TOKENS, dollars and minutes it may take, and the claims it is judged on."""
    prompt: str
    tokens: int
    usd: float
    minutes: int
    claims: "dict[str, Any]"


SCENARIOS = {
    "team": Scenario(
        "/swarm:swarm Implement the two stubs in src/textkit, as their docstrings and tests say. " + AWAY % "auto_spawn=on"
        + "Exactly these four members. `slug`: a worker with paths=src/textkit/slug.py. `count`: a worker with "
        "paths=src/textkit/count.py and depends=slug, because I want them done in that order. `reader`: a swarm:explorer "
        "with writes=0 and depends=slug,count, that answers from the finished code which characters each function treats "
        "as a separator; nobody waits for it, and the run does not end before it reported. `check`: the verifier. The "
        "checks, in this order: `unit:python3 -m unittest discover -s tests`, `unit:" + REPORT_CHECK + "`. The second "
        "writes " + REPORT + ", fails on the stubs and takes 20 seconds on finished code: no member touches that file. Commit message: "
        '"Implement slugify and count_words". Stay under 500,000 tokens.',
        500000, 4, 12, {"auto_spawn starts a worker": judge_auto_spawn, "check output moved out": judge_moved_output,
                        "start output moved out": judge_start_output,
                        "READY prepares no candidate": judge_quiet_ready}),
    "cap": Scenario(
        "/swarm:swarm Collect the six rules `python3 tools/part.py 1` to `python3 tools/part.py 6` print into "
        "docs/rules.txt. " + AWAY % ("context_cap=%d" % CAP) + "Exactly two members. `rules`: a worker with "
        "paths=docs/rules.txt that first runs all six commands in one step, as six parallel Bash calls, each as "
        "written, with no pipe, loop or redirection, and then adds the six RULE lines to the file in order, one line a "
        "step, each with its own Write or Edit call. "
        "`check`: the verifier. The one check: `unit:python3 tools/rules_check.py`. If the worker stops at its context "
        "limit, replace it at once and let the successor finish: that is expected, so do not raise the limit. Commit "
        'message: "Collect the rules". Stay under 400,000 tokens.',
        400000, 4, 12, {"writer stops at context_cap": judge_cap_stop, "successor has a record": judge_successor,
                        "replace needs no confirm": judge_no_second_order}),
}


def lines_of(path: Path) -> "list[dict[str, Any]]":
    """The JSON objects of the log PATH, without a line still being written."""
    found = []
    for line in path.read_bytes().splitlines() if path.exists() else ():
        try:
            entry = json.loads(line.decode("utf-8"))
        except ValueError:
            continue
        if isinstance(entry, dict):
            found.append(entry)
    return found


def read_run(project: Path) -> "Run | None":
    """The run in PROJECT, once it has a roster; one that cannot be read is an empty one, which every judge reports."""
    roster = next(project.glob(".swarm/*/members.json"), None)
    if roster is None:
        return None
    folder = roster.parent
    events = [event for event in lines_of(folder / "events.jsonl") if isinstance(event.get("kind"), str)]
    try:
        state = json.loads(roster.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    return Run(folder, project, state if isinstance(state, dict) else {}, lines_of(folder / "board.jsonl"), events)


def stats_of(project: Path, board: Path = BOARD) -> "dict[str, Any]":
    """What `stats --json` says of the run in PROJECT; {} before there is one. With no answer its `tokens` is None: the
    cost and time ceilings still hold, and the report says so."""
    if not (project / ".swarm").is_dir():
        return {}
    try:
        done = subprocess.run([sys.executable, "-B", str(board), str(project / ".swarm"), "stats", "--runs=1", "--json"],  # nosec B603: this checkout's board.py on a folder the canary made, no shell
                              capture_output=True, text=True, timeout=60, check=True, env=clean_env())
        return next(iter(json.loads(done.stdout)["runs"]), {})
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return {"tokens": None}


def make_fixture(project: Path) -> None:
    for name, text in FILES.items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git = ["git", "-C", str(project), "-c", "user.name=canary", "-c", "user.email=canary@localhost", "-c", "commit.gpgsign=false"]
    for command in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "Fixture"]):
        subprocess.run([*git, *command], check=True, env=clean_env())  # nosec B603 B607: git with the fixture's own words, no shell


def verdicts(scenario: Scenario, run: "Run | None") -> "dict[str, Verdict]":
    return {claim: judged(judge, run) if run else (NOT_TRIGGERED, "no run was made") for claim, judge in scenario.claims.items()}


def judged(judge: Any, run: Run) -> Verdict:
    """JUDGE's verdict on RUN. A log it cannot read proves nothing and refutes nothing, and never ends the canary."""
    try:
        return judge(run)
    except (AttributeError, IndexError, KeyError, OSError, TypeError, ValueError) as error:
        return NOT_TRIGGERED, "the run's files are not as they should be: %r" % error


def results_of(stream: Path) -> "list[dict[str, Any]]":
    """What the session writing STREAM said at each turn's end, its cost so far included."""
    return [entry for entry in lines_of(stream) if entry.get("type") == "result"]


def cost_of(results: "list[dict[str, Any]]") -> float:
    return max((entry.get("total_cost_usd") or 0 for entry in results), default=0)


CEILINGS = ("token ceiling", "cost ceiling", "time limit")


def ended(scenario: Scenario, child: "subprocess.Popen[bytes]", project: Path, stream: Path, deadline: float) -> str:
    """Why the session in PROJECT is over, or "" while it goes on."""
    is_over = child.poll() is not None  # before the stream is read, which then holds its last words
    run, stats, results = read_run(project), stats_of(project), results_of(stream)
    # The host stops at `--max-budget-usd` by itself: without this, that read as a session that ended for no reason.
    if cost_of(results) >= scenario.usd or any(entry.get("subtype") == "error_max_budget_usd" for entry in results):
        return "cost ceiling"
    if is_over:
        return "the session ended by itself, exit %d" % child.returncode
    if (stats.get("tokens") or 0) >= scenario.tokens:
        return "token ceiling"
    if run and all(result == PROVEN for result, _ in verdicts(scenario, run).values()):
        return "every claim proven"
    if run and (run.state.get("closed") or run.state.get("paused")):
        return "run closed" if run.state.get("closed") else "run paused: %s" % run.state["paused"]
    return "time limit" if time.monotonic() > deadline else ""


STOP = threading.Event()  # set by a signal: every session is then ended before the canary is


def end(child: "subprocess.Popen[bytes]", grace: float = END_S) -> None:
    """End CHILD and all it started in its process group, its background agents' commands included, and reap it."""
    def tell(number: int) -> bool:
        """Whether anything of the group was there to take signal NUMBER."""
        try:
            os.killpg(child.pid, number)
        except (ProcessLookupError, PermissionError):  # macOS says the second of a group whose last process is dead
            return False
        return True
    tell(signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and (child.poll() is None or tell(0)):
        time.sleep(0.1)
    tell(signal.SIGKILL)
    child.wait()
    if child.stdin:
        with contextlib.suppress(OSError):  # what a broken pipe never took is still in its buffer
            child.stdin.close()


def play(claude: str, name: str, scenario: Scenario, home: Path) -> "dict[str, Any]":
    """Run SCENARIO as NAME in a repository under HOME until its claims are proven, it ends or it meets a ceiling."""
    project = home / name
    make_fixture(project)
    env = {key: value for key, value in clean_env().items() if not key.startswith("CLAUDE") or key in KEPT_ENV}
    command = [claude, "-p", "--plugin-dir", str(PLUGIN), "--add-dir", str(PLUGIN), "--model", "sonnet",
               "--setting-sources", "project", "--strict-mcp-config", "--max-budget-usd", str(scenario.usd),
               "--permission-mode", "acceptEdits", "--allowedTools", *("Bash(%s *)" % one for one in SHELL),
               "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    stream = home / (name + ".stream.jsonl")
    began, why = time.monotonic(), ""
    with open(stream, "wb") as out, open(home / (name + ".stderr"), "wb") as err:
        child = subprocess.Popen(command, cwd=str(project), env=env, stdin=subprocess.PIPE, stdout=out, stderr=err,  # the claude binary found on PATH and arguments fixed above, no shell  # nosec B603  # nosemgrep
                                 start_new_session=True)
        try:
            assert child.stdin is not None
            with contextlib.suppress(BrokenPipeError):  # it ended before it read this, and `ended` says how
                child.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": scenario.prompt}}).encode() + b"\n")
                child.stdin.flush()  # and not closed before the end: that ends the session with its last background agent
            while not why:
                why = "stopped by a signal" if STOP.wait(POLL_S) else ended(scenario, child, project, stream, began + 60 * scenario.minutes)
            if why not in CEILINGS:
                STOP.wait(SETTLE_S)
        finally:
            end(child)
    results, stats = results_of(stream), stats_of(project)
    return {"why": why, "seconds": time.monotonic() - began, "tokens": stats.get("tokens", 0),  # None: the board did not say
            "usd": cost_of(results),
            "denied": sum(len(entry.get("permission_denials") or ()) for entry in results),
            "verdicts": verdicts(scenario, read_run(project))}


def self_check() -> None:
    """The judges give each of their three words on a made-up log, before a token is spent on a real one."""
    def said(judge: Any, events: "list[dict[str, Any]]", posts: Any = (), **members: Any) -> str:
        return judged(judge, Run(Path(os.devnull), Path(os.devnull), {"members": members}, list(posts), events))[0]
    writer, reader = {"role": "worker"}, {"role": "worker", "writes": "0"}
    step, spawn = {"kind": "step", "actor": "w", "held": CAP}, {"kind": "auto-spawn", "member": "w"}
    prepare = {"kind": "command", "tool": "verify", "command": "prepare"}
    queued, ready = {"kind": "check", "state": "queued", "candidate": "c"}, {"kind": "post", "seq": 4}
    accept = {"kind": "command", "tool": "verify", "command": "accept", "args": ["c"]}
    posts = [{"agent": "r", "kind": "ready", "seq": 4}]
    mark = {"kind": "handover", "member": "w", "reason": "cap", "written": True, "n": 1}
    result = {"kind": "check-result", "command": REPORT_CHECK, "exit": 0, "candidate": "c"}
    over = {"kind": "turn-over", "member": "w"}
    replaced = {"kind": "command", "command": "replace", "args": ["w", "w-2"]}
    second, confirm = {**replaced, "args": ["x", "x-2"]}, {**replaced, "command": "confirm", "args": ["w", "4"]}
    moot, gone = {"kind": "confirm-moot", "member": "w", "seq": 4}, {**writer, "replaced_by": "w-2"}
    rejected = [{"agent": "v", "seq": 3, "rejects": ["r"]}, *posts]
    readied, twice = {"kind": "command", "command": "ready", "args": ["r"]}, [*posts, {**posts[0], "seq": 5}]
    refusal = {"kind": "refused", "member": "w", "tool": "Edit", "rule": "context-ceiling"}
    for want, got in (
            (PROVEN, said(judge_auto_spawn, [{**spawn, "started": True}, step], w=writer)),
            (REFUTED, said(judge_auto_spawn, [{**spawn, "started": False}], w=writer)),
            (NOT_TRIGGERED, said(judge_auto_spawn, [step], w=writer)),
            (REFUTED, said(judge_moved_output, [step, over, result], w=writer)),
            (NOT_TRIGGERED, said(judge_moved_output, [step, result, over], w=writer)),
            (PROVEN, said(judge_quiet_ready, [prepare, queued, ready], posts, r=reader)),
            (REFUTED, said(judge_quiet_ready, [prepare, queued, ready, prepare], posts, r=reader)),
            (NOT_TRIGGERED, said(judge_quiet_ready, [ready, prepare, queued], posts, r=reader)),
            (NOT_TRIGGERED, said(judge_quiet_ready, [queued, accept, ready], posts, r=reader)),
            (PROVEN, said(judge_quiet_ready, [queued, accept, {**queued, "candidate": "d"}, ready], posts, r=reader)),
            (PROVEN, said(judge_quiet_ready, [queued, ready, accept], posts, r=reader)),
            (PROVEN, said(judge_cap_stop, [step, mark, refusal], w=writer)),
            (REFUTED, said(judge_cap_stop, [step], w=writer)),
            (REFUTED, said(judge_cap_stop, [mark, step, {**step, "tools": {"Edit": {"calls": 1}}}], w=writer)),
            (NOT_TRIGGERED, said(judge_cap_stop, [step, mark], w=writer)),
            (REFUTED, said(judge_successor, [mark], w={**writer, "replaced_by": "w-2"})),
            (NOT_TRIGGERED, said(judge_successor, [mark], w=writer)),
            (PROVEN, said(judge_no_second_order, [replaced], w=gone)),
            (REFUTED, said(judge_no_second_order, [replaced, confirm], w=gone)),
            (PROVEN, said(judge_no_second_order, [replaced, confirm, moot], w=gone)),
            (REFUTED, said(judge_no_second_order, [replaced, confirm, moot, confirm], w=gone)),
            (REFUTED, said(judge_no_second_order, [replaced, second, {**confirm, "args": ["x", "5"]}], w=gone, x=gone)),
            (NOT_TRIGGERED, said(judge_quiet_ready, [queued, ready, prepare], rejected, r=reader)),
            (NOT_TRIGGERED, said(judge_quiet_ready, [queued, ready, prepare], posts, r=reader,
                                 w={**writer, "leftover": {"seq": 2, "items": [{"status": "assigned", "to": "r"}]}})),
            (NOT_TRIGGERED, said(judge_cap_stop, [{**step, "held": CAP - 1}, mark, refusal], w=writer)),
            (REFUTED, said(judge_cap_stop, [mark, step, {**step, "tools": {"NotebookEdit": {"calls": 1}}}, refusal], w=writer)),
            (NOT_TRIGGERED, said(judge_cap_stop, [mark, step, {**step, "tools": {"Bash": {"calls": 1}}}, refusal], w=writer)),
            (PROVEN, said(judge_cap_stop, [mark, {**step, "tools": {"Bash": {"calls": 6}}},
                                           {**step, "tools": {BOARD_TOOL: {"calls": 1}}}, refusal], w=writer)),
            (REFUTED, said(judge_quiet_ready, [queued, ready, readied, {**ready, "seq": 5}, prepare], twice, r=reader)),
            (PROVEN, said(judge_quiet_ready, [queued, ready, readied, {**ready, "seq": 5}], twice, r=reader)),
            (NOT_TRIGGERED, said(judge_auto_spawn, [{"kind": "auto-spawn", "started": True}], w=writer)),
            (NOT_TRIGGERED, said(judge_no_second_order, [{"kind": "command", "command": "replace"}], w=gone))):
        if want != got:
            raise SystemExit("live_canary: a judge says %s where it owes %s: nothing was started" % (got, want))


def file_check() -> None:
    """The judges that read files of the run, and what the canary makes of files it cannot read, on a made-up folder."""
    moved = {"moved": {"paths": [REPORT]}}
    plan, other = json.dumps(["shared", "--check=unit:" + REPORT_CHECK]), json.dumps(["shared", "--check=unit:true"])
    result = {"kind": "check-result", "command": REPORT_CHECK, "exit": 0, "candidate": "c"}
    green, into = {"kind": "check", "candidate": "c", "state": "green"}, "check-output/c-attempt01-from-checkout/"
    mark = {"kind": "handover", "member": "w", "reason": "replace", "successor": "w-2", "written": True, "n": 1}
    cap, step = {**mark, "reason": "cap"}, {"kind": "step", "actor": "w-2"}
    start, record = "start-checks.json", "handovers/w-1.json"

    def started(entry: Any) -> str:
        return json.dumps({"checks": {REPORT_CHECK: entry}})
    cases: "list[tuple[str, Any, list[dict[str, Any]], dict[str, str]]]" = [
        (NOT_TRIGGERED, judge_start_output, [], {}),
        (NOT_TRIGGERED, judge_start_output, [], {start: started({"skipped": "no time"}), "verification-plan.json": plan}),
        (NOT_TRIGGERED, judge_start_output, [], {start: "{broken", "verification-plan.json": plan}),
        (REFUTED, judge_start_output, [], {start: started({**moved, "changed": ["a"]}), "verification-plan.json": plan}),
        (REFUTED, judge_start_output, [], {start: started(moved)}),
        (REFUTED, judge_start_output, [], {start: started(moved), "verification-plan.json": other}),
        (PROVEN, judge_start_output, [], {start: started(moved), "verification-plan.json": plan}),
        (PROVEN, judge_moved_output, [result, green], {into + REPORT: ""}),
        (PROVEN, judge_moved_output, [result, green], {into + "deep/" + REPORT: ""}),
        (REFUTED, judge_moved_output, [result, green], {into + "deep/" + REPORT: "", "../project/deep/" + REPORT: ""}),
        (PROVEN, judge_moved_output, [result], {into + REPORT: ""}),
        (REFUTED, judge_moved_output, [result, {**result, "command": "true", "exit": 1}], {into + REPORT: ""}),
        (PROVEN, judge_successor, [cap, mark, step], {record: "{}"}),
        (NOT_TRIGGERED, judge_successor, [step, cap, mark], {record: "{}"})]
    with tempfile.TemporaryDirectory(prefix="swarm-canary-check-") as home:
        for number, (want, judge, events, files) in enumerate(cases):
            folder = Path(home) / str(number) / "run"
            folder.mkdir(parents=True)
            for name, text in files.items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text(text, encoding="utf-8")
            run = Run(folder, folder.parent / "project", {"members": {"w": {"role": "worker", "replaced_by": "w-2"}}}, [], events)
            got = judged(judge, run)
            if got[0] != want:
                raise SystemExit("live_canary: %s owes %s on %s, and says %s" % (judge.__name__, want, sorted(files), got))
        # A roster and a board nobody can read are reported, and end nothing.
        broken = Path(home) / "broken"
        (broken / ".swarm/r").mkdir(parents=True)
        (broken / ".swarm/r/members.json").write_text("{broken", encoding="utf-8")
        run = read_run(broken)
        if run is None or judged(judge_successor, run)[0] != NOT_TRIGGERED:
            raise SystemExit("live_canary: an unreadable roster is not reported")
        if stats_of(broken, Path(home) / "absent.py") != {"tokens": None}:
            raise SystemExit("live_canary: a board that does not answer is not reported")


def is_running(pid: int) -> bool:
    """Whether process PID is there after a moment: one whose parent is gone is reaped by the system."""
    for _ in range(20):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        time.sleep(0.1)
    return True


def signal_check() -> None:
    """A signal to the canary ends its sessions and what they started, and then the canary."""
    code = "import sys; sys.path.insert(0, sys.argv[1]); import live_canary; sys.exit(live_canary.live(sys.argv[2], ['team', 'cap']))"
    with tempfile.TemporaryDirectory(prefix="swarm-canary-check-") as folder:
        def one(number: int) -> None:
            home = Path(folder).resolve() / str(int(number))
            home.mkdir()
            fake, pids = home / "fake.sh", [home / (name + kind) for name in ("team", "cap") for kind in (".kid", ".pid")]
            here = shlex.quote(str(home)) + '/"$(basename "$PWD")"'
            fake.write_text("#!/bin/sh\nsleep 60 &\necho $! > %s.kid\necho $$ > %s.pid\nwait\n" % (here, here), encoding="utf-8")
            fake.chmod(0o755)
            canary = subprocess.Popen([sys.executable, "-B", "-c", code, str(Path(__file__).resolve().parent), str(fake)],  # nosec B603: this interpreter on a stand-in written here, no shell
                                      env={**os.environ, "TMPDIR": str(home)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 30
                while not all(path.is_file() and path.read_text().strip() for path in pids):
                    if time.monotonic() > deadline or canary.poll() is not None:
                        raise SystemExit("live_canary: the canary to be stopped started no session")
                    time.sleep(0.1)
                canary.send_signal(number)
                try:
                    gave = canary.wait(30)
                except subprocess.TimeoutExpired:
                    raise SystemExit("live_canary: signal %d does not end the canary" % number) from None
                left = [path.name for path in pids if is_running(int(path.read_text()))]
                if left or gave != 128 + number:
                    raise SystemExit("live_canary: after signal %d it exits %d and leaves %s" % (number, gave, left))
            finally:
                canary.kill()
                canary.wait()
                for path in pids:
                    with contextlib.suppress(OSError, ValueError):
                        os.kill(int(path.read_text()), signal.SIGKILL)
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(one, (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)))


def end_check() -> None:
    """A session that ignores the polite signal is ended all the same, and its input closed."""
    child = subprocess.Popen(["/bin/sh", "-c", "trap '' TERM; sleep 60 & echo $!; wait"], stdin=subprocess.PIPE,  # nosec B603: a fixed line for /bin/sh, nothing of anyone's in it
                             stdout=subprocess.PIPE, start_new_session=True)
    assert child.stdin is not None and child.stdout is not None
    with child.stdout:
        command = int(child.stdout.readline())
        end(child, 0.5)
    left = is_running(command)
    if child.returncode != -signal.SIGKILL or left or not child.stdin.closed:
        raise SystemExit("live_canary: a session that ignores SIGTERM ended %s, its command left: %s, its input closed: %s" % (
            child.returncode, left, child.stdin.closed))


@contextlib.contextmanager
def called_from_a_hook(caller: Path) -> "Iterator[None]":
    """The environment a Git hook of the repository CALLER gives what it starts."""
    before = dict(os.environ)
    os.environ.update(GIT_DIR=str(caller / ".git"), GIT_WORK_TREE=str(caller), GIT_INDEX_FILE=str(caller / ".git/index"))
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(before)


def fixture_check() -> None:
    """The fixture is a repository of its own, and leaves the one whose Git hook starts the canary alone."""
    with tempfile.TemporaryDirectory(prefix="swarm-canary-check-") as folder:
        project, caller = Path(folder) / "project", Path(folder) / "caller"
        caller.mkdir()
        with called_from_a_hook(caller):
            make_fixture(project)
        if not (project / ".git").is_dir() or list(caller.iterdir()):
            raise SystemExit("live_canary: the fixture is made in the repository of the Git hook the canary runs in")


def ceiling_check() -> None:
    """A session past each ceiling is stopped and reported by its name. A shell script stands in for `claude`."""
    def never(run: Run) -> Verdict:
        return NOT_TRIGGERED, "made up"
    board, waits = "%s -B %s" % (shlex.quote(sys.executable), shlex.quote(str(BOARD))), "exec sleep 60"
    spent = '%s .swarm/r init Fake && %s "$(echo .swarm/r-*)" account %s coordinator 500' % (board, board, "1" * 64)
    said = "echo '%s'"
    fakes = {  # what each does once it read its prompt, and its tokens, dollars and minutes
        "tokens": (spent + "; " + waits, 500, 1, 1, "token ceiling"),
        "cost": (said % '{"type":"result","total_cost_usd":0.5}' + "; " + waits, 501, 0.5, 1, "cost ceiling"),
        "host-cost": (said % '{"type":"result","subtype":"error_max_budget_usd"}' + "; exit 1", 501, 1, 1, "cost ceiling"),
        "time": (spent + "; " + waits, 501, 1, 0, "time limit"),
        "gone": ('echo "$GIT_DIR$GIT_WORK_TREE" > ../gone.git; exit 3', 501, 1, 1, "the session ended by itself, exit 3"),
        "deaf": ("exit 4", 501, 1, 1, "the session ended by itself, exit 4")}  # before it read its prompt
    with tempfile.TemporaryDirectory(prefix="swarm-canary-check-") as folder:
        home = Path(folder).resolve()

        def one(name: str) -> "dict[str, Any]":
            script, tokens, usd, minutes, _ = fakes[name]
            fake = home / (name + ".sh")
            # The command it leaves behind stands for a background agent's.
            fake.write_text("#!/bin/sh\n%ssleep 60 &\necho $! > ../%s.kid\necho $$ > ../%s.pid\n%s\n" % (
                "" if name == "deaf" else "read -r prompt\n", name, name, script), encoding="utf-8")
            fake.chmod(0o755)
            # More than a pipe holds: the write to one that never reads fails, where a short one would go unnoticed.
            prompt = "x" * 200000 if name == "deaf" else ""
            return play(str(fake), name, Scenario(prompt, tokens, usd, minutes, {"never": never}), home)
        with called_from_a_hook(home / "caller"), ThreadPoolExecutor(len(fakes)) as pool:
            played = dict(zip(fakes, pool.map(one, fakes)))
        if (home / "gone.git").read_text(encoding="utf-8").strip():
            raise SystemExit("live_canary: a session is given the repository of the Git hook the canary runs in")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = report(played)
        for name, (_, _, _, _, why) in fakes.items():
            if "\n%s: %s after " % (name, why) not in out.getvalue():
                raise SystemExit("live_canary: %s owes %r, and the report says:\n%s" % (name, why, out.getvalue()))
            if any(is_running(int((home / (name + kind)).read_text())) for kind in (".pid", ".kid")):
                raise SystemExit("live_canary: the session of %s, or a command it started, was reported stopped and still runs" % name)
        if code != 2:
            raise SystemExit("live_canary: a run stopped at a ceiling exits %d, not 2" % code)


def report(played: "dict[str, dict[str, Any]]") -> int:
    """Print how each scenario of PLAYED ended and its verdicts; the exit code they make."""
    words = []
    for name, got in played.items():
        print("\n%s: %s after %d s, %s tokens, $%.2f, %d permission(s) denied" % (
            name, got["why"], got["seconds"], "unknown" if got["tokens"] is None else format(got["tokens"], ","), got["usd"], got["denied"]))
        for claim, (word, evidence) in got["verdicts"].items():
            words.append(word)
            print("  %-13s  %-28s  %s" % (word, claim, evidence))
    print("\nTotal: %s tokens, $%.2f (as of each session's last finished turn)" % (
        format(sum(got["tokens"] or 0 for got in played.values()), ","), sum(got["usd"] for got in played.values())))
    return 1 if REFUTED in words else 2 if NOT_TRIGGERED in words else 0


def main(args: "list[str]") -> int:
    if len(args) != 1 or args[0] not in ("all", "check", *SCENARIOS):
        sys.exit((__doc__ or "").strip())
    self_check()
    file_check()
    fixture_check()
    ceiling_check()
    end_check()
    signal_check()
    if args[0] == "check":
        print("the judges, the ceilings and the signals hold; no session was started")
        return 0
    claude = os.environ.get("CLAUDE_CODE_EXECPATH") or shutil.which("claude")
    if not claude:
        sys.exit("live_canary: no `claude` on the PATH")
    return live(claude, list(SCENARIOS) if args[0] == "all" else args)


def live(claude: str, names: "list[str]") -> int:
    """Play the scenarios NAMES side by side and report them. A signal ends their sessions first, then this."""
    took: "list[int]" = []

    def stop(number: int, _frame: Any) -> None:
        took.append(number)
        STOP.set()
    # Ctrl-C too: the sessions are in groups of their own and get none, and the pool would wait for them to finish.
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, stop)
    home = Path(tempfile.mkdtemp(prefix="swarm-canary-")).resolve()
    print("At most %s tokens and $%g. Kept in %s" % (
        format(sum(SCENARIOS[name].tokens for name in names), ","), sum(SCENARIOS[name].usd for name in names), home), flush=True)
    with ThreadPoolExecutor(len(names)) as pool:
        played = dict(zip(names, pool.map(lambda name: play(claude, name, SCENARIOS[name], home), names)))
    code = report(played)
    return 128 + took[0] if took else code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
