#!/usr/bin/env python3
"""The canary's judges, on a run kept from real sessions and on made-up logs. No session, no tokens.

`fixtures/canary/` holds what the judges read of the run of 27 December 2026 in which every claim was proven: the paths in
it are shortened, nothing else is changed. A judge corrected later is tried on it here, not by paying for another run."""
from __future__ import annotations  # CI runs Python 3.8

import sys

sys.dont_write_bytecode = True  # a test run leaves no __pycache__ in the plugin folder
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import live_canary  # noqa: E402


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


class MadeUpLogs(unittest.TestCase):
    def test_every_judge_owes_each_of_its_words(self) -> None:
        live_canary.self_check()
        live_canary.file_check()


if __name__ == "__main__":
    unittest.main()
