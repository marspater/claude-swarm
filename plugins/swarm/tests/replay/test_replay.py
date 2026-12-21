#!/usr/bin/env python3
"""Checks the replay rig: python3 tests/replay/test_replay.py

The rig's job is to refuse more often than it runs: a dirty checkout, a changed snapshot and a missing arm are all
findings, and a report that marked any of them PASS would bless a comparison nobody made. Every refusal here is a
test, and the dry run proves the whole path — checkout, seed, digest, stats, report — in a few seconds.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import replay  # noqa: E402


def called(*args):
    """`replay.py ARGS` as main returns it, with what it said to stderr."""
    noise = io.StringIO()
    with contextlib.redirect_stderr(noise), contextlib.redirect_stdout(io.StringIO()) as said:
        code = replay.main(list(args))
    return code, noise.getvalue(), said.getvalue()


def fixture(arm, snapshot="sha256:" + "a" * 64, output="b" * 64, tokens=1000, rework=0.2, shed=500, ramp=200,
            verified=True):
    """One arm's stats.json as the rig writes it, with every figure the report reads."""
    return {"arm": arm, "commit": "c" * 40, "digest": snapshot, "dry_run": True,
            "acceptance": {"verified": verified, "status": "closed", "accepted_units": 1 if verified else 0,
                           "output_sha256": output, "files_changed": ["stats.py"]},
            "stats": {"status": "closed", "accepted_units": 1 if verified else 0,
                      "tokens_per_accepted_milestone": tokens, "rework_rate": rework,
                      "reconstruction": [{"member": "w2", "predecessor": "w", "tokens": ramp, "steps": 1,
                                          "shed": shed}]}}


def home_with(records, missing=()):
    """A replay home holding RECORDS by arm name, plus arm folders that hold no stats."""
    home = tempfile.mkdtemp(prefix="replay-report-")
    for record in records:
        os.makedirs(os.path.join(home, record["arm"]))
        with open(os.path.join(home, record["arm"], "stats.json"), "w", encoding="utf-8") as handle:
            json.dump(record, handle)
    for arm in missing:
        os.makedirs(os.path.join(home, arm))
        with open(os.path.join(home, arm, "pin.json"), "w", encoding="utf-8") as handle:
            json.dump({"digest": "sha256:" + "a" * 64}, handle)
    return home


class Snapshot(unittest.TestCase):
    """The identity that makes two arms the same experiment."""

    def test_digest_covers_the_brief_byte_for_byte(self):
        task = tempfile.mkdtemp(prefix="replay-task-")
        try:
            shutil.copytree(replay.TASK, task, dirs_exist_ok=True)
            before = replay.digest(replay.snapshot(task))
            self.assertEqual(before, replay.digest(replay.snapshot(task)))
            with open(os.path.join(task, replay.BRIEF), "a", encoding="utf-8") as handle:
                handle.write("\nOne more word.\n")
            self.assertNotEqual(before, replay.digest(replay.snapshot(task)))
        finally:
            shutil.rmtree(task)

    def test_digest_names_the_brief_it_read(self):
        named = replay.brief_of(replay.snapshot())
        self.assertEqual(named["path"], replay.BRIEF)
        with open(os.path.join(replay.TASK, replay.BRIEF), "rb") as handle:
            self.assertEqual(named["sha256"], replay.sha256_bytes(handle.read()))

    def test_a_task_without_its_brief_is_no_snapshot(self):
        with self.assertRaises(replay.ReplayError):
            replay.brief_of([{"path": "project/stats.py", "sha256": "0" * 64}])


class DryRun(unittest.TestCase):
    """The whole rig on a stub session: no swarm, no clock, every step the live path takes."""

    def setUp(self):
        self.home = os.path.join(tempfile.mkdtemp(prefix="replay-home-"), "replay")

    def tearDown(self):
        shutil.rmtree(os.path.dirname(self.home), ignore_errors=True)

    def arm(self, *extra, arm="0.7.0"):
        return called("run", "--arm", arm, "--ref", "HEAD", "--dry-run", "--home", self.home, *extra)

    def stats(self, arm="0.7.0"):
        with open(os.path.join(self.home, arm, "stats.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def pinned_arm(self, arm="0.7.0"):
        """An arm folder as a previous run left it: a clean snapshot checkout and the pin that run wrote."""
        folder = os.path.join(self.home, arm)
        os.makedirs(folder)
        identity = replay.digest(replay.snapshot())
        commit = replay.make_checkout(replay.TASK, os.path.join(folder, "checkout"))
        with open(os.path.join(folder, "snapshot.json"), "w", encoding="utf-8") as handle:
            json.dump({"commit": commit, "digest": identity, "files": replay.snapshot()}, handle)
        with open(os.path.join(folder, "pin.json"), "w", encoding="utf-8") as handle:
            json.dump({"digest": identity}, handle)
        return folder

    def test_the_dry_run_records_the_four_acceptance_numbers(self):
        code, said, _ = self.arm()
        self.assertEqual(code, 0, said)
        record = self.stats()
        self.assertTrue(record["digest"].startswith("sha256:"), record["digest"])
        self.assertEqual(record["digest"], replay.digest(replay.snapshot()))
        self.assertEqual(record["brief"]["path"], replay.BRIEF)
        self.assertTrue(record["acceptance"]["verified"], record["acceptance"])
        self.assertEqual(record["acceptance"]["files_changed"], ["stats.py"])
        self.assertEqual(len(record["acceptance"]["output_sha256"]), 64)
        self.assertGreater(record["stats"]["tokens_per_accepted_milestone"], 0)
        self.assertIsNotNone(record["stats"]["rework_rate"])
        self.assertEqual(len(record["stats"]["reconstruction"]), 1)
        # Everything the arm did stayed under the replay home, never in the plugin's own checkout.
        self.assertFalse(replay.inside(os.path.join(self.home, "0.7.0"), replay.REPO))

    def test_a_pin_that_does_not_match_refuses_the_run(self):
        folder = self.pinned_arm()
        with open(os.path.join(folder, "pin.json"), "w", encoding="utf-8") as handle:
            json.dump({"digest": "sha256:" + "0" * 64}, handle)
        code, said, _ = self.arm()
        self.assertEqual(code, 2, said)
        self.assertIn("digest mismatch", said)
        self.assertFalse(os.path.exists(os.path.join(folder, "stats.json")))

    def test_a_dirty_checkout_refuses_the_run(self):
        folder = self.pinned_arm()
        with open(os.path.join(folder, "checkout", "stats.py"), "a", encoding="utf-8") as handle:
            handle.write("\n# somebody's unfinished idea\n")
        code, said, _ = self.arm()
        self.assertEqual(code, 2, said)
        self.assertIn("uncommitted", said)
        self.assertFalse(os.path.exists(os.path.join(folder, "stats.json")))

    def test_the_rig_refuses_to_run_inside_the_plugin_checkout(self):
        inside = os.path.join(replay.REPO, ".replay-should-not-exist")
        code, said, _ = called("run", "--arm", "0.7.0", "--ref", "HEAD", "--dry-run", "--home", inside)
        self.assertEqual(code, 2, said)
        self.assertIn("inside the plugin checkout", said)
        self.assertFalse(os.path.exists(inside))

    def test_a_live_arm_names_the_missing_host_binary(self):
        held = replay.CLAUDE
        replay.CLAUDE = "claude-that-is-not-installed"
        try:
            code, said, _ = called("run", "--arm", "0.7.0", "--ref", "HEAD", "--home", self.home)
        finally:
            replay.CLAUDE = held
        self.assertEqual(code, 2, said)
        self.assertIn("is not on PATH", said)
        self.assertFalse(os.path.exists(os.path.join(self.home, "0.7.0")))


class Report(unittest.TestCase):
    """Four figures, one bar, and a verdict a reviewer can check without re-reading anyone's numbers."""

    def test_the_bar_passes_an_arm_that_spends_no_more(self):
        home = home_with([fixture("0.7.0"), fixture("full", tokens=900, rework=0.1, ramp=100)])
        done = replay.report(home)
        self.assertTrue(done["ok"], done["text"])
        self.assertIn("PASS: every arm met the bar", done["text"])
        self.assertIn("1,000", done["text"])
        self.assertIn("900", done["text"])
        shutil.rmtree(home)

    def test_the_report_says_which_number_broke_the_bar(self):
        home = home_with([fixture("0.7.0"), fixture("phase1", tokens=1200), fixture("phase23", rework=0.4)])
        code, said, printed = called("report", "--home", home)
        self.assertEqual(code, 1, said)
        self.assertIn("FAIL phase1: tokens per accepted milestone 1200 is above the baseline's 1000", printed)
        self.assertIn("FAIL phase23: rework rate 0.4 is above the baseline's 0.2", printed)
        # The figures keep their own words and their thousands, to the token.
        self.assertIn("tokens per accepted milestone", printed)
        self.assertIn("reconstruction (shed -> successor)", printed)
        shutil.rmtree(home)

    def test_a_successor_that_sheds_nothing_is_no_saving(self):
        home = home_with([fixture("0.7.0"), fixture("full", shed=100, ramp=400)])
        done = replay.report(home)
        self.assertFalse(done["ok"])
        self.assertIn("reconstruction saving is -300", done["text"])
        shutil.rmtree(home)

    def test_a_successor_with_no_ramp_up_prices_no_saving(self):
        """The board leaves `tokens` empty when a successor never made a substantive command: that row cannot pay."""
        record = fixture("full")
        record["stats"]["reconstruction"] = [{"member": "w2", "predecessor": "w", "tokens": None, "steps": 3,
                                              "shed": 900}]
        home = home_with([fixture("0.7.0"), record])
        done = replay.report(home)
        self.assertFalse(done["ok"])
        self.assertIn("no replacement could be priced", done["text"])
        self.assertNotIn("+900", done["text"])
        shutil.rmtree(home)

    def test_output_that_differs_from_the_baseline_fails(self):
        home = home_with([fixture("0.7.0"), fixture("full", output="d" * 64)])
        done = replay.report(home)
        self.assertFalse(done["ok"])
        self.assertIn("output differs from the baseline", done["text"])
        shutil.rmtree(home)

    def test_an_arm_that_landed_nothing_fails(self):
        home = home_with([fixture("0.7.0"), fixture("full", verified=False)])
        done = replay.report(home)
        self.assertFalse(done["ok"])
        self.assertIn("did not land a verified unit", done["text"])
        shutil.rmtree(home)

    def test_an_arm_with_no_stats_is_named_not_skipped(self):
        home = home_with([fixture("0.7.0")], missing=("phase1",))
        code, said, printed = called("report", "--home", home)
        self.assertEqual(code, 1, said)
        self.assertIn("NO STATS", printed)
        self.assertIn("no %s" % os.path.join(home, "phase1", "stats.json"), printed)
        shutil.rmtree(home)

    def test_arms_from_different_snapshots_are_not_comparable(self):
        home = home_with([fixture("0.7.0"), fixture("full", snapshot="sha256:" + "e" * 64)])
        done = replay.report(home)
        self.assertFalse(done["ok"])
        self.assertIn("THE ARMS ARE NOT COMPARABLE", done["text"])
        self.assertIn("a different snapshot", done["text"])
        shutil.rmtree(home)

    def test_a_report_without_its_baseline_is_a_refusal(self):
        home = home_with([fixture("full")])
        code, said, _ = called("report", "--home", home)
        self.assertEqual(code, 2, said)
        self.assertIn("no arm named '0.7.0'", said)
        shutil.rmtree(home)

    def test_the_report_renders_what_the_dry_run_measured(self):
        """One arm measured by the rig, a second arm recorded from it: the report is the rig's own numbers."""
        home = os.path.join(tempfile.mkdtemp(prefix="replay-home-"), "replay")
        try:
            code, said, _ = called("run", "--arm", "0.7.0", "--ref", "HEAD", "--dry-run", "--home", home)
            self.assertEqual(code, 0, said)
            with open(os.path.join(home, "0.7.0", "stats.json"), encoding="utf-8") as handle:
                record = json.load(handle)
            record["arm"] = "full"
            os.makedirs(os.path.join(home, "full"))
            with open(os.path.join(home, "full", "stats.json"), "w", encoding="utf-8") as handle:
                json.dump(record, handle)
            done = replay.report(home)
            self.assertTrue(done["ok"], done["text"])
            self.assertIn("identical in every arm", done["text"])
            self.assertEqual([verdict["arm"] for verdict in done["verdicts"]], ["0.7.0", "full"])
            self.assertEqual(record["brief"]["path"], replay.BRIEF)
        finally:
            shutil.rmtree(os.path.dirname(home), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
