#!/usr/bin/env python3
"""The canary's judges, on a run kept from real sessions and on made-up logs. No session, no tokens.

`fixtures/canary/` holds what the judges read of the run of 27 December 2026 in which every claim was proven: the paths in
it are shortened, nothing else is changed. A judge corrected later is tried on it here, not by paying for another run."""
from __future__ import annotations  # CI runs Python 3.8

import sys

sys.dont_write_bytecode = True  # a test run leaves no __pycache__ in the plugin folder
import shutil
import subprocess  # nosec B404: the test runs the canary's own script and git, with fixed arguments
import tempfile
import time
import unittest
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
