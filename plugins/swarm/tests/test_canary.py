#!/usr/bin/env python3
"""The canary's judges, on a run kept from real sessions and on made-up logs. No session, no tokens.

`fixtures/canary/` holds what the judges read of the run of 27 December 2026 in which every claim was proven: the paths in
it are shortened, nothing else is changed. A judge corrected later is tried on it here, not by paying for another run."""
from __future__ import annotations  # the engine supports Python 3.8

import sys

sys.dont_write_bytecode = True  # a test run leaves no __pycache__ in the plugin folder
import contextlib
import io
import json
import re
import shutil
import subprocess  # nosec B404: the test runs the canary's own script and git, with fixed arguments
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402 F401  drops the inherited GIT_* that would reach the fixture's Git
import live_canary  # noqa: E402

sys.path.insert(0, str(live_canary.BOARD.parent))
import verify  # noqa: E402


class KeptRuns(unittest.TestCase):
    def owes_proven(self, scenario: str, *judges: "live_canary.Judge") -> None:
        """Each of JUDGES proves its claim on the kept run of SCENARIO, laid out as the canary finds one."""
        with tempfile.TemporaryDirectory() as folder:
            shutil.copytree(HERE / "fixtures/canary" / scenario, Path(folder) / ".swarm")
            run = live_canary.read_run(Path(folder))
            assert run is not None
            for judge in judges:
                with self.subTest(judge=judge.__name__):
                    word, evidence = live_canary.judged(judge, run)
                    self.assertEqual(word, live_canary.PROVEN, evidence)

    def test_the_team_run_proves_its_four_claims(self) -> None:
        self.owes_proven("team", live_canary.judge_auto_spawn, live_canary.judge_moved_output,
                         live_canary.judge_start_output, live_canary.judge_quiet_ready)

    def test_the_cap_run_proves_its_three_claims(self) -> None:
        self.owes_proven("cap", live_canary.judge_cap_stop, live_canary.judge_successor, live_canary.judge_no_second_order)


    def test_a_real_stream_says_when_each_turn_of_the_coordinator_began(self) -> None:
        """The `task_started` lines of the `handover` run of 27 December 2026, as Claude Code 2.1.358 wrote them."""
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(HERE / "fixtures/canary/handover.stream.jsonl", folder)
            turns = live_canary.coordinator_turns(live_canary.Run(Path(folder), Path(folder) / "handover", {}, [], []))
        self.assertEqual([round(at - turns[0], 3) for at in turns], [0, 35.168, 47.526])


class MadeUpLogs(unittest.TestCase):
    def test_every_judge_owes_each_of_its_words(self) -> None:
        live_canary.self_check()
        live_canary.file_check()

    def test_a_session_is_stopped_at_each_ceiling_and_by_a_signal(self) -> None:
        """The rest of what `live_canary.py check` runs: shell scripts stand in for the sessions, and nothing is spent."""
        for check in (live_canary.fixture_check, live_canary.ceiling_check, live_canary.end_check, live_canary.signal_check):
            with self.subTest(check=check.__name__):
                check()

    def wake_verdict(self, turns: "list[float]", steps: "list[tuple[float, str]]") -> "live_canary.Verdict":
        """On a command that ran from second 0 to 40, with the coordinator's TURNS and the first step of each that took one."""
        def stamp(second: float) -> datetime:
            return datetime.fromtimestamp(1000 + second, timezone.utc)

        def event(second: float, kind: str, **fields: str) -> "dict[str, object]":
            return {"time": stamp(second).strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": kind, "actor": "coordinator",
                    "member": "coordinator", "at_ns": (1000 + second) * 10 ** 9, **fields}
        events = [event(0, "step", wake="start"), event(2, "turn-over")]
        for second, wake in steps:
            events += [event(second, "step", wake=wake), event(second + 0.1, "coordinator-turn", wake=wake)]
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "project"
            (project.parent / "project.review.txt").write_text("began 1000.0\nended 1040.0\n", encoding="utf-8")
            (project.parent / "project.stream.jsonl").write_text("\n".join(json.dumps(
                {"subtype": "task_started", "subagent_type": "swarm:coordinator",
                 "written_at": stamp(at).strftime("%Y-%m-%dT%H:%M:%S.%fZ").replace("Z", "+0000")}) for at in (-3, *turns)), encoding="utf-8")
            return live_canary.judge_background_wake(live_canary.Run(project, project, {"members": {}}, [], events))

    def test_a_turn_with_no_step_and_one_with_a_step_in_the_same_second_give_no_verdict(self) -> None:
        for wake in (live_canary.COMMAND_WAKE, "unread"):  # the word an earlier canary gave the first turn: PROVEN, then REFUTED
            with self.subTest(wake=wake):
                word, evidence = self.wake_verdict([41.1, 41.4], [(41.6, wake)])
                self.assertEqual(word, live_canary.NOT_TRIGGERED, evidence)
                self.assertIn("cannot tell", evidence)

    def test_a_later_turn_of_an_ambiguous_second_leaves_the_count_of_wakes_open(self) -> None:
        word, evidence = self.wake_verdict([41.1, 50.1, 50.4], [(42, live_canary.COMMAND_WAKE), (50.6, live_canary.COMMAND_WAKE)])
        self.assertEqual(word, live_canary.NOT_TRIGGERED, evidence)
        self.assertIn("cannot tell", evidence)

    def test_two_turns_of_one_second_that_each_took_a_step_are_told_apart(self) -> None:
        self.assertEqual(self.wake_verdict([41.1, 41.6], [(41.3, live_canary.COMMAND_WAKE), (41.8, "unread")])[0], live_canary.PROVEN)
        self.assertEqual(self.wake_verdict([41.1, 41.6], [(41.3, "unread"), (41.8, live_canary.COMMAND_WAKE)])[0], live_canary.REFUTED)
        self.assertEqual(self.wake_verdict([41.1, 41.6], [(41.3, live_canary.COMMAND_WAKE), (41.8, live_canary.COMMAND_WAKE)])[0], live_canary.REFUTED)

    def test_a_report_lists_what_was_not_judged_and_only_a_refuted_one_of_those_counts(self) -> None:
        def said(**anywhere: "live_canary.Verdict") -> "tuple[int, str, str]":
            quiet = {claim: (live_canary.NOT_TRIGGERED, "it never arose") for claim in live_canary.ANYWHERE}
            played = {name: {"why": "over", "seconds": 1, "tokens": 1, "usd": 0, "denied": 0, "verdicts": {"a claim": (live_canary.PROVEN, "seen")},
                             "anywhere": {**quiet, **(anywhere if name == "team" else {})}} for name in ("team", "cap")}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = live_canary.report(played)
            judged, _, rest = out.getvalue().partition("Not judged:")
            return code, judged, rest
        code, _, rest = said()
        self.assertEqual(code, 0)
        for one in (*live_canary.ANYWHERE, *live_canary.UNJUDGED):
            self.assertIn(one, rest)
        claim = next(iter(live_canary.ANYWHERE))
        for word, owed in ((live_canary.PROVEN, 0), (live_canary.REFUTED, 1)):
            with self.subTest(word=word):
                code, judged, rest = said(**{claim: (word, "it arose")})
                self.assertEqual(code, owed)
                self.assertIn("it arose", judged)
                self.assertNotIn(claim, rest)

    def test_the_hooks_say_what_the_canary_looks_for(self) -> None:
        """`judge_successor_told` reads the hooks' own sentence: reworded there alone, it would refute a run that is right. The
        words around each value are held to the template, not the names of its variables, and the canary to the whole."""
        hooks = (HERE.parent / "hooks/register.tsx").read_text(encoding="utf-8")
        whose = "the coordinator before you"
        # The template between its values, `${` and `}` included, each with the value that follows it in a prompt.
        sentence = (("`A background command of ${", whose), ("} (task ${", "b1"), ("}) ended, and nobody has read its result${", ""),
                    ("`: ${", "failed, exit code 2"), ("}, as the host gave it`}. ${", ""), ("`Its output: ${", "/tmp/b1.output"), ("}`", ""))
        self.assertRegex(hooks, "[^\\n]*?".join(re.escape(words) for words, _ in sentence))
        for words in (live_canary.ROLE_COMMAND_KEPT, "'%s'" % whose, "`, exit code ${", "const COMMAND_WAKE = '%s'" % live_canary.COMMAND_WAKE):
            with self.subTest(words=words):
                self.assertIn(words, hooks)
        said = "".join(re.sub(r"[`{}$]", "", words) + value for words, value in sentence)
        self.assertEqual(said, "A background command of the coordinator before you (task b1) ended, and nobody has read its result: "
                               "failed, exit code 2, as the host gave it. Its output: /tmp/b1.output")
        self.assertIn(live_canary.FORMERS_COMMAND, said)
        self.assertRegex(said, live_canary.HOW_IT_ENDED)


class Fixture(unittest.TestCase):
    def test_the_slow_suite_names_the_attempt_that_runs_it(self) -> None:
        """By the mark the engine writes once the check has started, and not by the one an attempt before it left."""
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "project"
            live_canary.make_fixture(project)
            (project / "docs/usage.md").write_text("Use it.\n", encoding="utf-8")
            run, record = project / ".swarm/run", Path(folder) / "project.suite.txt"
            run.mkdir(parents=True)
            verify.mark_running(run, "c", "first", None)
            child = subprocess.Popen([sys.executable, "tools/suite.py"], cwd=str(project), start_new_session=True)  # nosec B603: this fixture's own script, no shell
            try:
                time.sleep(0.3)
                verify.mark_running(run, "c", "second", child)
                deadline = time.monotonic() + 20
                while not record.exists() and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                time.sleep(0.1)
                self.assertEqual(record.read_text(encoding="utf-8").split()[:3], ["began", str(child.pid), "second"])
            finally:
                child.kill()
                child.wait()


if __name__ == "__main__":
    unittest.main()
