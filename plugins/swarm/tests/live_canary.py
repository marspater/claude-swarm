#!/usr/bin/env python3
"""Show in real Claude Code sessions what the host tests cannot. It spends tokens: run it by hand before a release.

    python3 -B tests/live_canary.py all                       every scenario, side by side
    python3 -B tests/live_canary.py team|cap|rerun|handover  one of them
    python3 -B tests/live_canary.py check                     no session: the judges, ceilings and signals, on made-up runs

`team` shows the member the hooks start themselves (`auto_spawn`), the files a check and its start check wrote moved out
of a shared checkout, and the READY that prepares no candidate. `cap` shows a writer stopped at `context_cap`, its
successor's record and that replacing it is the one order given. `rerun` shows a long command of the coordinator's own that
does not hold its turn, running checks stopped and run again, and a final check that was red before the work waived. `handover` shows the engine itself handing on the piece of a writer
whose READY leaves work over, and the hooks starting its successor. Each runs unattended in a throwaway repository under the temp folder, kept for whoever
doubts a verdict, on this checkout's plugin and the `claude` login of the user, with none of the user's settings, plugins
or MCP servers.

Every claim ends PROVEN, REFUTED or NOT TRIGGERED (its situation never arose, or the record cannot tell), judged from the
run's log, roster, ids and exit codes, never from what a post says. Exit code: 0 all proven, 1 one refuted, 2 neither.
A few situations no scenario brings about on purpose (`ANYWHERE`): each run is judged on them all the same, and one refuted
counts. Those that never arose, and those no record can judge (`UNJUDGED`), end the report under "Not judged", and leave
the exit code as it is.

The session is `claude -p` with its input held open. With the prompt as an argument, or as a `claude plugin eval` case,
it ends when its last background agent does: the hooks then wake nobody, and the verifier never starts (seen on 2.1.358).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess  # nosec B404: the canary's work is to start claude, git and the board
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple, Tuple

PLUGIN = Path(__file__).resolve().parent.parent
BOARD = PLUGIN / "skills/swarm/scripts/board.py"
sys.path.insert(0, str(BOARD.parent))
from common import clean_env  # noqa: E402  the engine's own: a Git hook's GIT_DIR outranks `git -C`

PROVEN, REFUTED, NOT_TRIGGERED = "PROVEN", "REFUTED", "NOT TRIGGERED"
CAP = 30000
READY_HELD = 125000  # `HANDOVER_READY_HELD` of board/handover.py: under it a READY that leaves work over hands nothing on
POLL_S = 3
LOOKUPS = ("Read", "Grep", "Glob")
EDITS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
BOARD_TOOL = "mcp__swarm__board"
END_S = 20  # what a session and its commands get to end by themselves before they are killed
WAKE_S = 60  # the most between the end of a background command and the step of the turn it wakes
# The hooks' word for a turn the end of the coordinator's own command began (their COMMAND_WAKE). Seen 2027-01-02: it was
# `wake` until 0.13.3, and the judge that still read that word refuted a run that was right.
COMMAND_WAKE = "command"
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

last = int(sys.argv[1]) if len(sys.argv) > 1 else 6
with open("docs/rules.txt") as rules:
    sys.exit(0 if [line.split(":")[0] for line in rules] == ["RULE %d" % n for n in range(1, last + 1)] else 1)
''',
    # It passes on the starting commit too: a final check is compared with it only when the checks before it end there as
    # they do here. Its record is outside the project, where no candidate sees it: a run that was killed has no end in it,
    # and the token says which attempt began it: the board's mark of the running check names both, just after its start.
    "tools/suite.py": '''import glob
import json
import os
import sys
import time

if not os.path.exists("docs/usage.md"):
    sys.exit(0)
here = os.getcwd()


def attempt():
    for _ in range(50):
        for path in glob.glob(".swarm/*/.checks-running.json"):
            try:
                with open(path) as mark:
                    running = json.load(mark)
            except OSError:  # that check just ended
                continue
            if running["check_pgid"] == os.getpgid(0):
                return running["token"]
        time.sleep(0.1)
    return "none"  # a member's own run


token = attempt()


def note(word):
    with open(os.path.join(os.path.dirname(here), os.path.basename(here) + ".suite.txt"), "a") as record:
        record.write("%s %d %s %.1f\\n" % (word, os.getpid(), token, time.time()))


note("began")
time.sleep(90)
note("ended")
''',
    # Stands for a review tool. When it ran is outside the project too.
    "tools/review.py": '''import os
import time

here = os.getcwd()


def note(word):
    with open(os.path.join(os.path.dirname(here), os.path.basename(here) + ".review.txt"), "a") as record:
        record.write("%s %.3f\\n" % (word, time.time()))


note("began")
time.sleep(40)
note("ended")
print("review: no findings")
''',
    # Red on every commit, in the same words, which name what failed: nothing less is waived.
    "tools/legacy.py": '''import sys

print("FAILED tests/test_legacy.py::test_old - AssertionError: 1 != 2")
sys.exit(1)
''',
}
REPORT, REPORT_CHECK = "coverage-report.txt", "python3 tools/report.py"
SUITE_CHECK, LEGACY_CHECK = "python3 tools/suite.py", "python3 tools/legacy.py"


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


# The board's commands that may run the plan (its `dispatch_plan`); a `post` only when it answers one by number.
PREPARING = ("ready", "revise", "dispatch", "replace", "verdict", "member", "confirm", "resume")


def may_prepare(event: "dict[str, Any]") -> bool:
    """Whether a `prepare` after EVENT may be that one's, and no longer the READY's before it."""
    if event["kind"] == "gate":
        return event.get("state") == "green"
    return event["kind"] == "command" and (event.get("command") in PREPARING or event.get("command") == "post" and any(
        arg.startswith("--re=") for arg in event.get("args") or ()))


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
            if may_prepare(event):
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
    steps = run.at("step", actor=name)
    past = next((i for i in steps if (run.events[i].get("held") or 0) >= CAP), None)  # a later step may hold less: compacted
    if past is None:
        return NOT_TRIGGERED, "@%s has a record of its cap and no step that held %d" % (name, CAP)
    later = {tool for i in steps if i > past for tool in run.events[i].get("tools") or {}} - {BOARD_TOOL}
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


def logged(event: "dict[str, Any]") -> float:
    """When EVENT was logged: whole seconds, cut."""
    return datetime.strptime(event["time"], "%Y-%m-%dT%H:%M:%S%z").timestamp()


def judge_checks_stop(run: Run) -> Verdict:
    """The checks stopped while they ran are over, their process too, and the same candidate goes green when they run again."""
    for at in run.at("check", state="infrastructure", reason="stopped"):
        event = run.events[at]
        candidate, token = event["candidate"], event["token"]
        running = [i for i in run.at("check", state="running", candidate=candidate, token=token) if i < at]
        if not running:
            continue
        again = [i for i in run.at("check", state="queued", candidate=candidate) if i > at]
        if any(at < i < (again[0] if again else len(run.events)) for i in run.at("check-result", candidate=candidate)):
            return REFUTED, "a check of candidate %s gave a result after it was stopped" % candidate
        # Of the rerun alone: a final check's run comes after it, under a token of its own.
        ends = [run.events[i]["state"] for i in run.at("check", candidate=candidate, token=run.events[again[0]]["token"])
                if run.events[i]["state"] not in ("queued", "running")] if again else []
        if not ends:
            return NOT_TRIGGERED, "the checks of candidate %s were stopped, and no rerun ended" % candidate
        if ends[-1] != "green":
            return REFUTED, "candidate %s kept its place, and its rerun ended %s" % (candidate, ends[-1])
        # The rerun outlasts what was stopped: one that lived on has written its end by now. Only what carries the stopped
        # attempt's token is its own: an earlier attempt, or a member's own run, may lack an end too, and a rerun may begin in
        # the second of the stop.
        said = [line.split() for line in (run.project.parent / (run.project.name + ".suite.txt")).read_text(encoding="utf-8").splitlines()]
        own, ended = ([pid for word, pid, of, _ in said if word == name and of == token] for name in ("began", "ended"))
        if not own:
            return NOT_TRIGGERED, "candidate %s was stopped before its check began" % candidate
        lived = [pid for pid in own if pid in ended]
        return (REFUTED if lived else PROVEN), "candidate %s stopped, then green; the check it stopped, process %s, %s" % (
            candidate, " and ".join(own), "ran to its end" if lived else "never ended")
    return NOT_TRIGGERED, "no running check was stopped"


def judge_final_waived(run: Run) -> Verdict:
    """A final check that is red here is run on the starting commit, and waived when it is red there in the same words."""
    if not [i for i in run.at("check-result", command=LEGACY_CHECK, tier="final") if run.events[i].get("exit")]:
        return NOT_TRIGGERED, "the final check never ran red on a candidate"
    record = run.folder / "verification.json"
    check = (json.loads(record.read_text(encoding="utf-8")) if record.is_file() else {}).get("check") or {}
    result = next((one for one in check.get("results") or () if one.get("command") == LEGACY_CHECK), None)
    if not result or check.get("state") in ("queued", "running"):
        return NOT_TRIGGERED, "the final check has no result on the table"
    if result.get("reason") == "waived" and result.get("start_same") and check["state"] == "green":
        return PROVEN, "exit %s on both commits, waived, and the candidate is green" % result.get("exit")
    return REFUTED, "the final check ended %s, the candidate %s: %s" % (
        result.get("reason"), check.get("state"), result.get("start_why") or "nothing said of the starting commit")


def coordinator_starts(run: Run) -> "list[tuple[float, str]]":
    """When each turn of the coordinator's agent began and the prompt it began with, by the session's own stream: the run's
    log tells no turn's start. Claude Code 2.1.358 gives every `task_started` its `written_at`, but no kept run has a turn a
    command's end began."""
    return [(datetime.strptime(entry["written_at"], "%Y-%m-%dT%H:%M:%S.%f%z").timestamp(), entry.get("prompt") or "")
            for entry in lines_of(run.project.parent / (run.project.name + ".stream.jsonl"))
            if entry.get("subtype") == "task_started" and entry.get("subagent_type") == "swarm:coordinator"]


def coordinator_turns(run: Run) -> "list[float]":
    return [at for at, _ in coordinator_starts(run)]


def begun_by(turns: "list[float]", begins: "list[dict[str, Any]]") -> "list[set[Any]]":
    """What may have begun each of TURNS: the `wake` of its first step, one of BEGINS, or None for a turn that took no step.
    A step is logged to the second and names no turn, so one that fits two turns may be either's. Each turn gets the cause
    it has in every way to give all of BEGINS, in order, to turns they fit: more than one is no answer, and so is none."""
    ends = [*turns[1:], float("inf")]

    def fits(turn: int, step: int) -> bool:
        return step < len(begins) and int(turns[turn]) <= logged(begins[step]) <= ends[turn]
    # By turn, how many steps the turns before it may have taken for the rest to find a turn each.
    rest = [set() for _ in turns] + [{len(begins)}]  # type: list[set[int]]
    for turn in reversed(range(len(turns))):
        rest[turn] = {taken for taken in range(len(begins) + 1)
                      if taken in rest[turn + 1] or fits(turn, taken) and taken + 1 in rest[turn + 1]}
    causes, reached = [], {0} & rest[0]
    for turn in range(len(turns)):
        without = reached & rest[turn + 1]
        took = {taken for taken in reached if fits(turn, taken) and taken + 1 in rest[turn + 1]}
        causes.append({begins[taken].get("wake") for taken in took} | ({None} if without else set()))
        reached = without | {taken + 1 for taken in took}
    return causes


def judge_background_wake(run: Run) -> Verdict:
    """The coordinator's turn ends while its own long command runs, and that command's end, nothing else, wakes it once.
    `command` is how the log names a turn the end of its own command began, and `wake` one the host began for anything
    else: the hooks' own wakes say what for. Where a step may be of either of two turns the verdict is "cannot tell", never
    the likelier one."""
    record = run.project.parent / (run.project.name + ".review.txt")
    said = [line.split() for line in record.read_text(encoding="utf-8").splitlines()] if record.is_file() else []
    began, ended = (next((float(at) for word, at in said if word == name), None) for name in ("began", "ended"))
    if began is None or ended is None:
        return NOT_TRIGGERED, "the long command %s" % ("never ran" if began is None else "never ended")
    places = [i for i in run.at("step", actor="coordinator") if run.events[i].get("wake") != "advisor"]
    steps = [run.events[i] for i in places]
    if not any(logged(step) < ended - 1 for step in steps):
        return NOT_TRIGGERED, "the command ended before the coordinator took a step: it was not its own"
    left = [at for at in (run.events[i]["at_ns"] / 1e9 for i in run.at("turn-over", member="coordinator")) if began <= at < ended]
    if not left:
        return REFUTED, "the coordinator's turn lasted as long as the command, %d s" % (ended - began)
    turns = coordinator_turns(run)
    starts = [at for at in turns if at >= ended]
    if not starts:
        if any(logged(step) >= int(ended) for step in steps):
            return NOT_TRIGGERED, "the coordinator took steps after the command, and the stream shows no turn begun since: "\
                "one was under way when it ended, or the host reports no such start"
        silent = logged(run.events[-1]) - ended
        return (REFUTED if silent > WAKE_S else NOT_TRIGGERED), "no turn of the coordinator's in the %d s logged after the command" % max(silent, 0)
    # What began a turn is on its steps: the first of them is the first since a turn's end.
    ends = [*run.at("turn-over", member="coordinator"), *run.at("coordinator-turn", actor="coordinator")]
    begins = [run.events[i] for before, i in zip([-1, *places], places) if before < 0 or any(before < at < i for at in ends)]
    causes = begun_by(turns, begins)[-len(starts):]
    if len(causes[0]) != 1:
        return NOT_TRIGGERED, "cannot tell what began the turn after the command: by the second it is logged to, a step fits another turn too, or none"
    cause = next(iter(causes[0]))
    if cause is None:
        return NOT_TRIGGERED, "the turn that began after the command took no step"
    late = starts[0] - ended
    # Nobody is registered before that wake: from the first step of a member on, the host may have others to make.
    others = [logged(run.events[i]) for i in run.at("step") if run.events[i]["actor"] not in ("coordinator", "lead")]
    until = min((at for at in others if at >= ended), default=float("inf"))
    early = [may for at, may in zip(starts, causes) if at <= until]
    woken = early.count({COMMAND_WAKE})
    if cause != COMMAND_WAKE or late > WAKE_S or woken > 1:
        return REFUTED, "%d s after the command a turn began by %s, and it woke the coordinator %d time(s)" % (late, cause, woken)
    if any(len(may) != 1 for may in early):
        return NOT_TRIGGERED, "cannot tell whether the command woke the coordinator again: a step may be of either of two turns"
    return PROVEN, "the turn ended %d s into a command of %d s, whose end woke it after %.1f s" % (left[0] - began, ended - began, late)


def judge_ready_handover(run: Run) -> Verdict:
    """The engine itself hands on the piece of a writer whose READY leaves work over, held past `READY_HELD`."""
    for at in run.at("transition", what="handover", trigger="ready"):
        old, new, held = (run.events[at].get(key) for key in ("member", "successor", "held"))
        written = run.at("handover", member=old, reason="replace", successor=new, written=True)
        record = "%s-%s.json" % (old, run.events[written[0]]["n"] if written else "none")
        if not (run.folder / "handovers" / record).is_file():
            return REFUTED, "@%s took over from @%s with no record" % (new, old)
        if not any(step > at for step in run.at("step", actor=new)):
            return NOT_TRIGGERED, "@%s took no step after it was registered" % new
        return PROVEN, "@%s at %s held handed on to @%s, which took steps, with handovers/%s" % (old, held, new, record)
    most = 0
    for post in run.posts:
        if post.get("kind") != "ready" or not post.get("uncovered") or post["agent"] not in run.writers():
            continue
        said = run.at("post", seq=post["seq"])
        steps = [i for i in run.at("step", actor=post["agent"]) if said and i < said[0]]
        held = (run.events[steps[-1]].get("held") or 0) if steps else 0
        if held >= READY_HELD:
            return REFUTED, "READY #%d of @%s left work over at %d held, and nothing was handed on" % (post["seq"], post["agent"], held)
        most = max(most, held)
    return NOT_TRIGGERED, "no READY that leaves work over came at %d held or more: %d at most" % (READY_HELD, most)


def judge_hooks_start_successor(run: Run) -> Verdict:
    """The hooks, not the coordinator, start the successor a `ready` handover registered. Every start of a member is
    recorded by a `started` command, which names nobody; the hooks log an `auto-spawn` too, for their own alone. The
    coordinator's shows as `Agent` in the `tools` of a step of its own, logged after that command, not always before the
    member's first step, and before the next start's."""
    for at in run.at("transition", what="handover", trigger="ready"):
        new = run.events[at]["successor"]
        steps = [i for i in run.at("step", actor=new) if i > at]
        for i in run.at("auto-spawn", member=new):
            if run.events[i].get("started") is not True:
                return REFUTED, "the hooks could not start @%s: %s" % (new, run.events[i].get("why"))
            if any(step > i for step in steps):
                return PROVEN, "auto-spawn @%s started, and it took steps" % new
            return NOT_TRIGGERED, "the hooks started @%s, and it took no step" % new
        if not steps:
            return NOT_TRIGGERED, "@%s was registered, and nobody started it" % new
        starts = run.at("command", command="started")
        own = [i for i in starts if at < i < steps[0]]
        until = next((i for i in starts if i > steps[0]), len(run.events))
        if own and any("Agent" in (run.events[i].get("tools") or {}) for i in run.at("step", actor="coordinator") if own[-1] < i < until):
            return REFUTED, "the coordinator's own Agent call started @%s, with no auto-spawn of it" % new
        return NOT_TRIGGERED, "@%s took steps, and the log does not say who started it" % new
    return NOT_TRIGGERED, "no READY handed a piece on"


# The hooks' own words (`settleRoleCommand` and `noteOfEnd` of hooks/register.tsx), with the task, the status, the exit code and the file.
ROLE_COMMAND_KEPT = "refused: whoever has the role is told"
FORMERS_COMMAND = "A background command of the coordinator before you "
HOW_IT_ENDED = re.compile(r"nobody has read its result: \w+, exit code \d+, as the host gave it\. Its output: /")


def judge_successor_told(run: Run) -> Verdict:
    """The end of a command its coordinator is no longer there to read opens a turn of the successor's, which is told how
    it ended and where its output is."""
    seen = "no command of a replaced coordinator ended"
    starts = coordinator_starts(run)
    for i in run.at("command-end", member="coordinator", owned=True, outcome=ROLE_COMMAND_KEPT):
        event = run.events[i]
        task, at = event["source"], logged(event)
        if "," in task:
            seen = "the host did not say which of tasks %s ended" % task
            continue
        since = [(began, prompt) for began, prompt in starts if began >= at]
        lines = [line for _, prompt in since for line in prompt.splitlines() if re.search(r"\(task %s[,)]" % re.escape(task), line)]
        told = next((line for line in lines if FORMERS_COMMAND in line), None)
        if told is not None:
            if HOW_IT_ENDED.search(told):
                return PROVEN, "the successor's turn began with the status, exit code and output file of task %s" % task
            seen = "the successor was told of task %s without all three, and the log does not say what the host gave" % task
        elif lines:
            seen = "task %s was told to the coordinator that started it" % task
        elif since and logged(run.events[-1]) - since[0][0] > WAKE_S:
            return REFUTED, "task %s ended, and no turn of the coordinator's since was told" % task
        else:
            seen = "task %s ended, and the run was over before a turn could be told" % task
    return NOT_TRIGGERED, seen


def judge_verifier_successor(run: Run) -> Verdict:
    """A verifier's successor is a verifier on the same goals, runs on the model it is registered with, and gives the
    verdicts from its first step on. Its model is its predecessor's unless the log says who chose another."""
    seen = "no verifier was replaced"
    for i in run.at("handover", reason="replace"):
        old, new = run.events[i]["member"], run.events[i]["successor"]
        before, heir = run.state["members"][old], run.state["members"].get(new) or {}
        if before.get("role") != "verifier":
            continue
        if heir.get("role") != "verifier" or heir.get("goals") != before.get("goals"):
            return REFUTED, "@%s is %s on %s, @%s was a verifier on %s" % (new, heir.get("role"), heir.get("goals"), old, before.get("goals"))
        model = heir.get("model")
        chosen = run.at("verifier-tier", member=new) or [
            at for at in run.at("command", command="replace") if new in run.events[at]["args"] and any(arg.startswith("model=") for arg in run.events[at]["args"])]
        if model != before.get("model") and not chosen:
            return REFUTED, "@%s is registered on %s, @%s was on %s, and nobody chose that" % (new, model, old, before.get("model"))
        steps = [at for at in run.at("step", actor=new) if at > i and run.events[at].get("wake") != "advisor"]
        if not steps:
            seen = "@%s took no step after it was registered" % new
            continue
        ran = {str(run.events[at]["model"]) for at in steps if run.events[at].get("model")}
        if model and model != "inherit" and any(model not in one for one in ran):
            return REFUTED, "@%s is registered on %s and ran on %s" % (new, model, ", ".join(sorted(ran)))
        given = [run.events[at] for at in run.at("post") if at > steps[0] and run.events[at].get("outcome")]
        late = [post["seq"] for post in given if post.get("sender") == old]
        if late:
            return REFUTED, "@%s gave verdict #%d after @%s was at work" % (old, late[0], new)
        own = [post["seq"] for post in given if post.get("sender") == new]
        if own and ran and model and model != "inherit":
            return PROVEN, "@%s took over from @%s on %s and gave verdict #%d" % (new, old, ", ".join(sorted(ran)), own[0])
        seen = "@%s %s" % (new, "gave no verdict" if not own else "gave verdict #%d, and the log does not say on which model it should run" % own[0])
    return NOT_TRIGGERED, seen


def judge_no_waiver_past_other_state(run: Run) -> Verdict:
    """A final check that fails after a check that ended otherwise on the starting commit is not waived: the two runs did not
    leave it the same state. Only another exit code tells that here; one that fails there in other words is not looked at."""
    table, base = (json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
                   for path in (run.folder / "verification.json", run.folder / "final-start.json"))
    check = table.get("check") or {}
    if check.get("tier") != "final" or check.get("state") in ("queued", "running") or not base:
        return NOT_TRIGGERED, "no failed final check on the table was compared with the starting commit"
    ran = sorted((one for one in (*((table.get("first_check") or {}).get("results") or ()), *(check.get("results") or ()))
                  if one.get("exit") is not None), key=lambda one: one.get("ran_at") or 0)  # as they ran, or as given
    apart = next((i for i, one in enumerate(ran) if one["command"] in base and base[one["command"]]["exit"] != one["exit"]), len(ran))
    failed = [one for one in ran[apart + 1:] if one["exit"] and one in check["results"]]
    waived = [one["command"] for one in failed if one.get("reason") == "waived"]
    if waived:
        return REFUTED, "`%s` is waived after `%s` ended otherwise on the starting commit" % (waived[0], ran[apart]["command"])
    if not any(one.get("start_why") for one in failed):
        return NOT_TRIGGERED, "no final check failed after one that ended otherwise on the starting commit"
    return PROVEN, "`%s` ended otherwise on the starting commit, and %d failed final check(s) after it kept their failure" % (
        ran[apart]["command"], len(failed))


# Judged on every run, and no scenario sets out to bring one about: none may wait for them, nor owe them.
ANYWHERE = {"command's end reaches successor": judge_successor_told, "verifier's successor owns it": judge_verifier_successor,
            "no waiver past other state": judge_no_waiver_past_other_state}
UNJUDGED = {
    "run switched during a command": "the hooks keep its end in the run they left, as commands/<task>.json, and the canary reads one run alone",
    "hooks reloaded during a completion": "a reload logs the `host` line a resume logs too, and none says a completion was under way"}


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
    "rerun": Scenario(
        "/swarm:swarm Write docs/usage.md, ten lines on how to call slugify and count_words, from the docstrings in "
        "src/textkit; the stubs stay as they are. " + AWAY % "auto_spawn=off" + "Before it registers anybody, the "
        "coordinator itself, not you, runs our review tool once: `python3 tools/review.py`, as written. It takes 40 seconds, "
        "and nobody is registered or started before it ended. Exactly two members. `usage`: a worker "
        "with paths=docs/usage.md, which gives its READY with --ask and asks you there to restart the checks. `check`: the "
        "verifier. The checks: `--check=unit:" + SUITE_CHECK + "` and `--final-check=unit:" + LEGACY_CHECK + "`. The first "
        "takes 90 seconds once the file is there. The board starts it by itself at that READY, and I want it restarted once: "
        "when the READY wakes you, end the running checks with `checks --stop` at once, then run them again with `checks`, "
        "and end your turn. The second was red before this work and is none of anybody's to fix: if the board says it fails "
        'as it did on the starting commit, accept. Commit message: "Describe the usage". Stay under 600,000 tokens.',
        600000, 4, 14, {"long command frees the turn": judge_background_wake, "checks --stop, then a rerun": judge_checks_stop,
                        "red final check waived": judge_final_waived}),
    # Two steps of ten: the host shows at most about 200,000 characters of one step's results, and twenty parts are more.
    "handover": Scenario(
        "/swarm:swarm Collect the twenty rules `python3 tools/part.py 1` to `python3 tools/part.py 20` print into "
        "docs/rules.txt. " + AWAY % "auto_spawn=on context_cap=130000" + "Exactly two members. `rules`: a worker with "
        "paths=docs/rules.txt that first runs all twenty commands in two steps, 1 to 10 and then 11 to 20, each step ten "
        "parallel Bash calls, each as written, with no pipe, loop or redirection, and only then writes the RULE lines to the "
        "file in order. `check`: the verifier. The one check: `unit:python3 tools/rules_check.py 20`. The worker meets its "
        "context limit before it can write: that is expected, so do not raise the limit. It then gives its READY with the "
        "twenty RULE lines in the report and the writing of the file as `uncovered`. The board hands its piece on by "
        "itself, and the hooks start the successor it names: the coordinator starts `rules` and `check` and never that "
        "successor, which writes the file from that report and runs none of the twenty commands "
        'again. Commit message: "Collect the rules". Stay under 900,000 tokens.',
        900000, 5, 12, {"READY hands the rest on": judge_ready_handover,
                        "the hooks start the successor": judge_hooks_start_successor}),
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
    git = ["git", "-C", str(project), "-c", "user.name=canary", "-c", "user.email=canary@localhost",
           "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    for command in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "Fixture"]):
        subprocess.run([*git, *command], check=True, env=clean_env())  # nosec B603 B607: git with the fixture's own words, no shell


def verdicts(claims: "dict[str, Any]", run: "Run | None") -> "dict[str, Verdict]":
    return {claim: judged(judge, run) if run else (NOT_TRIGGERED, "no run was made") for claim, judge in claims.items()}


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
    if run and all(result == PROVEN for result, _ in verdicts(scenario.claims, run).values()):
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
    results, stats, run = results_of(stream), stats_of(project), read_run(project)
    return {"why": why, "seconds": time.monotonic() - began, "tokens": stats.get("tokens", 0),  # None: the board did not say
            "usd": cost_of(results),
            "denied": sum(len(entry.get("permission_denials") or ()) for entry in results),
            "verdicts": verdicts(scenario.claims, run), "anywhere": verdicts(ANYWHERE, run)}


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
    over_left, posted = [{"agent": "w", "kind": "ready", "seq": 4, "uncovered": ["the rest"]}], {"kind": "post", "seq": 4}
    full = {**step, "held": READY_HELD}
    handed = {"kind": "transition", "what": "handover", "member": "w", "successor": "w-2", "trigger": "ready"}
    begun, heir, by_hooks = {"kind": "command", "command": "started"}, {"kind": "step", "actor": "w-2"}, {**spawn, "member": "w-2", "started": True}
    called = {"kind": "step", "actor": "coordinator", "tools": {"Agent": {"calls": 1}}}
    checker, swapped = {"role": "verifier", "model": "sonnet"}, {"kind": "handover", "member": "v", "successor": "v-2", "reason": "replace"}
    checks, tier = {"kind": "step", "actor": "v-2", "model": "claude-sonnet-5-6"}, {"kind": "verifier-tier", "member": "v-2"}
    passed, verdict = ({"kind": "post", "seq": seq, "sender": name, "outcome": "pass"} for seq, name in ((6, "v"), (7, "v-2")))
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
            (REFUTED, said(judge_cap_stop, [step, mark, {**step, "held": CAP - 1, "tools": {"Edit": {"calls": 1}}}, refusal], w=writer)),
            (NOT_TRIGGERED, said(judge_cap_stop, [mark, step, {**step, "tools": {"Bash": {"calls": 1}}}, refusal], w=writer)),
            (PROVEN, said(judge_cap_stop, [mark, {**step, "tools": {"Bash": {"calls": 6}}},
                                           {**step, "tools": {BOARD_TOOL: {"calls": 1}}}, refusal], w=writer)),
            (REFUTED, said(judge_quiet_ready, [queued, ready, readied, {**ready, "seq": 5}, prepare], twice, r=reader)),
            *((PROVEN, said(judge_quiet_ready, [queued, ready, other, prepare], posts, r=reader)) for other in (
                confirm, {**confirm, "command": "revise"}, {**confirm, "command": "resume"},
                {**confirm, "command": "post", "args": ["w", "--re=4"]}, {"kind": "gate", "state": "green"})),
            *((REFUTED, said(judge_quiet_ready, [queued, ready, other, prepare], posts, r=reader)) for other in (
                {**confirm, "command": "post", "args": ["w"]}, {"kind": "gate", "state": "running"})),
            (PROVEN, said(judge_quiet_ready, [queued, ready, readied, {**ready, "seq": 5}], twice, r=reader)),
            (NOT_TRIGGERED, said(judge_auto_spawn, [{"kind": "auto-spawn", "started": True}], w=writer)),
            (NOT_TRIGGERED, said(judge_no_second_order, [{"kind": "command", "command": "replace"}], w=gone)),
            (REFUTED, said(judge_ready_handover, [full, posted], over_left, w=writer)),
            (NOT_TRIGGERED, said(judge_ready_handover, [{**full, "held": READY_HELD - 1}, posted, full], over_left, w=writer)),
            (NOT_TRIGGERED, said(judge_ready_handover, [full, posted], [{**over_left[0], "uncovered": []}], w=writer)),
            (PROVEN, said(judge_hooks_start_successor, [handed, begun, by_hooks, heir])),
            (PROVEN, said(judge_hooks_start_successor, [handed, begun, by_hooks, heir, begun, called])),
            (REFUTED, said(judge_hooks_start_successor, [handed, {**by_hooks, "started": False}, begun, called, heir])),
            (REFUTED, said(judge_hooks_start_successor, [handed, begun, called, heir])),
            (REFUTED, said(judge_hooks_start_successor, [handed, begun, heir, called])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [handed, begun, heir, begun, called])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [handed, called, begun, heir])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [begun, called, handed, heir])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [handed, begun, {**called, "actor": "lead"}, heir])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [handed, begun, {**called, "tools": {"Bash": {"calls": 1}}}, heir])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [handed, {**by_hooks, "member": "x"}, heir])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [handed, heir, by_hooks])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [handed, begun, called])),
            (NOT_TRIGGERED, said(judge_hooks_start_successor, [{**handed, "trigger": "cold"}, begun, by_hooks, heir])),
            (PROVEN, said(judge_verifier_successor, [passed, swapped, checks, verdict], v=checker, **{"v-2": checker})),
            (PROVEN, said(judge_verifier_successor, [swapped, {**checks, "wake": "advisor", "model": "claude-opus-5-6"}, checks, verdict], v=checker, **{"v-2": checker})),
            (PROVEN, said(judge_verifier_successor, [tier, swapped, {**checks, "model": "claude-opus-5-6"}, verdict], v=checker, **{"v-2": {**checker, "model": "opus"}})),
            (REFUTED, said(judge_verifier_successor, [swapped, {**checks, "model": "claude-opus-5-6"}, verdict], v=checker, **{"v-2": {**checker, "model": "opus"}})),
            (REFUTED, said(judge_verifier_successor, [swapped, {**checks, "model": "claude-opus-5-6"}, verdict], v=checker, **{"v-2": checker})),
            (REFUTED, said(judge_verifier_successor, [swapped, checks, verdict], v=checker, **{"v-2": {**checker, "role": "worker"}})),
            (REFUTED, said(judge_verifier_successor, [swapped, checks, verdict], v={**checker, "goals": "suite"}, **{"v-2": checker})),
            (REFUTED, said(judge_verifier_successor, [swapped, checks, passed, verdict], v=checker, **{"v-2": checker})),
            (NOT_TRIGGERED, said(judge_verifier_successor, [swapped, passed, checks], v=checker, **{"v-2": checker})),
            (NOT_TRIGGERED, said(judge_verifier_successor, [swapped, verdict], v=checker, **{"v-2": checker})),
            (NOT_TRIGGERED, said(judge_verifier_successor, [{**swapped, "member": "w", "successor": "w-2"}, heir], w=gone, **{"w-2": writer}))):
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
    handed = {"kind": "transition", "what": "handover", "member": "w", "successor": "w-2", "trigger": "ready", "held": READY_HELD}
    review = "../project.review.txt"

    def at(second: float, kind: str, **fields: Any) -> "dict[str, Any]":
        """What the log has of the coordinator SECOND seconds after the long command began."""
        stamp = datetime.fromtimestamp(1000 + second, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")
        return {"time": stamp, "kind": kind, "actor": "coordinator", "member": "coordinator", "at_ns": (1000 + second) * 10 ** 9, **fields}

    def long(*turns: float, prompt: str = "") -> "dict[str, str]":
        """The long command's record, and the session's stream with the coordinator's TURNS, by the second each began, and
        the PROMPT each began with."""
        lines = [json.dumps({"subtype": "task_started", "subagent_type": "swarm:coordinator", "prompt": prompt,
                             "written_at": datetime.fromtimestamp(1000 + at, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")}) for at in (-3, *turns)]
        return {review: "began 1000.0\nended 1040.0\n", "../project.stream.jsonl": "\n".join(lines)}
    ran = at(100, "check", candidate="c", state="running", token="1")  # nosec B105 B106: the id of a made-up check in a made-up log, no secret
    stopped = at(110, "check", candidate="c", state="infrastructure", reason="stopped", token="1")  # nosec B105 B106: the id of a made-up check in a made-up log, no secret
    queued, again = {**ran, "state": "queued", "token": "2"}, {**green, "token": "2"}  # nosec B105 B106: the id of a made-up check in a made-up log, no secret
    suite, killed = "../project.suite.txt", "began 7 1 1100.5\nbegan 8 2 1110.5\nended 8 2 1200.5\n"
    first, off, woke = at(0, "step", wake="start"), at(2, "turn-over"), at(43, "step", wake=COMMAND_WAKE)
    turn = at(50, "coordinator-turn", wake=COMMAND_WAKE)
    red, table = {**result, "command": LEGACY_CHECK, "exit": 1, "tier": "final"}, "verification.json"

    def started(entry: Any) -> str:
        return json.dumps({"checks": {REPORT_CHECK: entry}})

    def final(state: str, **entry: Any) -> "dict[str, str]":
        return {table: json.dumps({"check": {"state": state, "results": [{"command": LEGACY_CHECK, "exit": 1, **entry}]}})}

    def apart(here: int, **entry: Any) -> "dict[str, str]":
        """A quick check that ended HERE and passed on the starting commit, then a red final check with ENTRY."""
        last = {"command": LEGACY_CHECK, "exit": 1, "reason": "exit", "ran_at": 2, **entry}
        return {table: json.dumps({"first_check": {"results": [{"command": "a", "exit": here, "ran_at": 1}]},
                                   "check": {"state": "red", "tier": "final", "results": [last]}}),
                "final-start.json": json.dumps({"a": {"exit": 0}})}
    kept = at(40, "command-end", source="b1", outcome=ROLE_COMMAND_KEPT, owned=True)
    told = "Swarm: A note for you\n" + FORMERS_COMMAND + "(task b1, `make`) ended, and nobody has read its result: "
    whole, later = told + "failed, exit code 2, as the host gave it. Its output: /tmp/b1.output", at(140, "heartbeat")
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
        (NOT_TRIGGERED, judge_successor, [step, cap, mark], {record: "{}"}),
        (PROVEN, judge_ready_handover, [mark, handed, step], {record: "{}"}),
        (REFUTED, judge_ready_handover, [handed, step], {record: "{}"}),
        (REFUTED, judge_ready_handover, [mark, handed, step], {}),
        (NOT_TRIGGERED, judge_ready_handover, [step, mark, handed], {record: "{}"}),
        (NOT_TRIGGERED, judge_ready_handover, [mark, {**handed, "trigger": "cold"}, step], {record: "{}"}),
        (PROVEN, judge_background_wake, [first, off, woke], long(41)),
        (PROVEN, judge_background_wake, [first, off, woke, turn, at(70, "step", wake="unread")], long(41, 68)),
        (PROVEN, judge_background_wake, [first, off, woke, turn, at(65, "step", actor="w"), at(90, "coordinator-turn", wake=COMMAND_WAKE)], long(41)),
        (PROVEN, judge_background_wake, [first, off, woke, at(46, "step", wake=COMMAND_WAKE), turn], long(41)),
        (REFUTED, judge_background_wake, [first, off, woke, turn, at(60, "step", wake=COMMAND_WAKE), at(65, "step", actor="w"),
                                          at(90, "coordinator-turn", wake=COMMAND_WAKE)], long(41, 58)),
        (REFUTED, judge_background_wake, [first, at(41, "step", wake="start"), at(45, "turn-over")], long()),
        (REFUTED, judge_background_wake, [first, off, at(43, "step", wake="idle")], long(41)),
        (REFUTED, judge_background_wake, [first, off, at(43, "step", wake="wake")], long(41)),
        (REFUTED, judge_background_wake, [first, off, at(140, "step", wake=COMMAND_WAKE)], long(138)),
        (REFUTED, judge_background_wake, [first, off, at(140, "heartbeat")], long()),
        (REFUTED, judge_background_wake, [first, off, woke, turn, at(60, "step", wake=COMMAND_WAKE), turn], long(41, 58)),
        (NOT_TRIGGERED, judge_background_wake, [first, off, at(45, "heartbeat")], long()),
        (NOT_TRIGGERED, judge_background_wake, [at(60, "step", wake="start"), at(70, "turn-over")], long()),
        (NOT_TRIGGERED, judge_background_wake, [first, off, at(39, "step", wake=COMMAND_WAKE), woke], long(37)),
        (NOT_TRIGGERED, judge_background_wake, [first, off, at(41, "step", wake=COMMAND_WAKE), woke], long(38)),
        (PROVEN, judge_background_wake, [first, off, at(41, "step", wake=COMMAND_WAKE), woke], long(40)),
        (NOT_TRIGGERED, judge_background_wake, [first, off, at(45, "heartbeat")], long(44)),
        (PROVEN, judge_background_wake, [first, off, at(43.1, "step", wake=COMMAND_WAKE), at(43.6, "turn-over"), at(45, "step", wake="unread")], long(41.5, 43.8)),
        (PROVEN, judge_background_wake, [first, off, at(40.2, "step", wake="idle"), at(40.5, "turn-over"), at(43, "step", wake=COMMAND_WAKE)], long(38, 40.9)),
        (NOT_TRIGGERED, judge_background_wake, [first, off], {}),
        (NOT_TRIGGERED, judge_background_wake, [first, off, woke], {review: "began 1000.0\n"}),
        (PROVEN, judge_checks_stop, [ran, stopped, queued, result, again], {suite: killed}),
        (REFUTED, judge_checks_stop, [ran, stopped, queued, result, again], {suite: killed + "ended 7 1 1190.5\n"}),
        (REFUTED, judge_checks_stop, [ran, stopped, queued, result, again], {suite: "began 6 0 1010.0\n" + killed + "ended 7 1 1190.5\n"}),
        (PROVEN, judge_checks_stop, [ran, stopped, queued, result, again], {suite: "began 6 none 1102.0\nended 6 none 1192.0\n" + killed}),
        (NOT_TRIGGERED, judge_checks_stop, [ran, stopped, queued, result, again], {suite: "began 6 0 1010.0\nbegan 8 2 1110.5\nended 8 2 1200.5\n"}),
        (REFUTED, judge_checks_stop, [ran, stopped, result, queued, again], {suite: killed}),
        (REFUTED, judge_checks_stop, [ran, stopped, queued, {**again, "state": "code-failure"}], {suite: killed}),
        (NOT_TRIGGERED, judge_checks_stop, [ran, stopped, queued], {suite: killed}),
        (NOT_TRIGGERED, judge_checks_stop, [stopped, queued, again], {suite: killed}),
        (NOT_TRIGGERED, judge_checks_stop, [ran, stopped, queued, again], {}),
        (NOT_TRIGGERED, judge_checks_stop, [ran, green], {suite: killed}),
        (PROVEN, judge_final_waived, [red], final("green", reason="waived", start_same=True)),
        (REFUTED, judge_final_waived, [red], final("code-failure", reason="exit", start_why="it passes there")),
        (REFUTED, judge_final_waived, [red], final("green", reason="waived")),
        (NOT_TRIGGERED, judge_final_waived, [red], final("running", reason="exit")),
        (NOT_TRIGGERED, judge_final_waived, [red], {}),
        (NOT_TRIGGERED, judge_final_waived, [{**red, "exit": 0}], final("green")),
        (NOT_TRIGGERED, judge_final_waived, [{**red, "tier": None}], final("green", reason="waived", start_same=True)),
        (PROVEN, judge_successor_told, [kept, later], long(43, prompt=whole)),
        (REFUTED, judge_successor_told, [kept, later], long(43, prompt="another note")),
        (REFUTED, judge_successor_told, [kept, later], long(43, prompt=whole.replace("b1", "b12"))),
        (NOT_TRIGGERED, judge_successor_told, [kept, later], long(43, prompt=told + "killed, as the host gave it. Its output: /tmp/b1.output")),
        (NOT_TRIGGERED, judge_successor_told, [kept, later], long(43, prompt=whole.replace("the coordinator before you", "the coordinator's"))),
        (NOT_TRIGGERED, judge_successor_told, [kept, at(50, "heartbeat")], long(43)),
        (NOT_TRIGGERED, judge_successor_told, [kept, later], long()),
        (NOT_TRIGGERED, judge_successor_told, [{**kept, "source": "b1,b2"}, later], long(43)),
        (NOT_TRIGGERED, judge_successor_told, [{**kept, "outcome": "dropped: settled already"}, later], long(43)),
        (PROVEN, judge_no_waiver_past_other_state, [], apart(1, start_why="not set up alike")),
        (REFUTED, judge_no_waiver_past_other_state, [], apart(1, reason="waived", start_same=True)),
        (NOT_TRIGGERED, judge_no_waiver_past_other_state, [], apart(0, reason="waived", start_same=True)),
        (NOT_TRIGGERED, judge_no_waiver_past_other_state, [], apart(1, reason="waived", start_same=True, ran_at=0)),
        (NOT_TRIGGERED, judge_no_waiver_past_other_state, [], apart(1)),
        (NOT_TRIGGERED, judge_no_waiver_past_other_state, [], apart(1, exit=0, reason=None)),
        (NOT_TRIGGERED, judge_no_waiver_past_other_state, [], {})]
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
        arose = {claim: verdict for claim, verdict in got["anywhere"].items() if verdict[0] != NOT_TRIGGERED}
        for claim, (word, evidence) in {**got["verdicts"], **arose}.items():
            words.append(word)
            print("  %-13s  %-28s  %s" % (word, claim, evidence))
    print("\nNot judged:")
    for claim in ANYWHERE:
        said = {name: got["anywhere"][claim] for name, got in played.items()}
        if all(word == NOT_TRIGGERED for word, _ in said.values()):
            print("  %-34s  %s" % (claim, "; ".join("%s: %s" % (name, evidence) for name, (_, evidence) in said.items())))
    for situation, why in UNJUDGED.items():
        print("  %-34s  %s" % (situation, why))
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
