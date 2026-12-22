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
import time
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


def arm_folder(home, task=None, plugin=False, commit=None):
    """An arm folder as a previous run left it: the snapshot checkout, its pin, and optionally a stamped plugin."""
    task = task or replay.TASK
    folder = os.path.join(home, "0.7.0")
    os.makedirs(folder)
    identity = replay.digest(replay.snapshot(task))
    base = replay.make_checkout(task, os.path.join(folder, "checkout"))
    with open(os.path.join(folder, "snapshot.json"), "w", encoding="utf-8") as handle:
        json.dump({"commit": base, "digest": identity, "files": replay.snapshot(task)}, handle)
    with open(os.path.join(folder, "pin.json"), "w", encoding="utf-8") as handle:
        json.dump({"digest": identity}, handle)
    if plugin:
        replay.materialize(replay.REPO, "HEAD", os.path.join(folder, "plugin"))
        came = replay.resolve(replay.REPO, "HEAD")
        with open(os.path.join(folder, "plugin.json"), "w", encoding="utf-8") as handle:
            json.dump({"ref": "HEAD", "commit": commit or came["commit"], "tree": came["plugin_tree"]}, handle)
    return folder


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

    def pinned_arm(self):
        """An arm folder as a previous run left it: a clean snapshot checkout and the pin that run wrote."""
        return arm_folder(self.home)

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


class Frozen(unittest.TestCase):
    """A replacement attempt that dies must leave the arm unfinished, never passing on the figures it replaced."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="replay-home-")
        self.home = os.path.join(self.root, "replay")
        self.task = os.path.join(self.root, "task")
        shutil.copytree(replay.TASK, self.task)
        self.arm = ("run", "--arm", "0.7.0", "--ref", "HEAD", "--dry-run", "--home", self.home)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_a_first_run_freezes_nothing(self):
        self.assertEqual(called(*self.arm)[0], 0)
        frozen = [name for name in os.listdir(os.path.join(self.home, "0.7.0")) if name.startswith("frozen-")]
        self.assertEqual(frozen, [], "a first run froze something it should have kept")

    def test_an_attempt_that_dies_leaves_the_arm_unfinished(self):
        """--force replaces the whole attempt: the old figures go with the old checkout and the arm reads unfinished."""
        folder = arm_folder(self.home, plugin=True)
        with open(os.path.join(folder, "stats.json"), "w", encoding="utf-8") as handle:
            json.dump(fixture("0.7.0"), handle)
        with open(os.path.join(self.task, replay.BRIEF), "a", encoding="utf-8") as handle:
            handle.write("\nOne more thing, because the brief changed.\n")
        held = replay.stub_session

        def dies(checkout, plugin, run):
            raise replay.ReplayError("the session died before its figures landed")

        replay.stub_session = dies
        try:
            code, said, _ = called(*self.arm, "--force", "--task", self.task)
        finally:
            replay.stub_session = held
        self.assertEqual(code, 2, said)
        self.assertIn("died before", said)
        self.assertFalse(os.path.exists(os.path.join(folder, "stats.json")), "the replaced pass is still live")
        frozen = [name for name in os.listdir(folder) if name.startswith("frozen-")]
        self.assertEqual(len(frozen), 1, frozen)
        self.assertTrue(os.path.exists(os.path.join(folder, frozen[0], "stats.json")), "the earlier figures were lost")
        done = replay.report(self.home)
        self.assertFalse(done["ok"], done["text"])
        self.assertIn("never wrote its figures", done["text"])
        self.assertIn("NO STATS", done["text"])

    def test_a_cached_plugin_answers_only_for_its_own_commit(self):
        """After an arm at one commit, a run that asks for another must not keep the plugin it cached."""
        folder = arm_folder(self.home, plugin=True)
        stamp = os.path.join(folder, "plugin.json")
        with open(stamp, encoding="utf-8") as handle:
            was = json.load(handle)
        with open(stamp, "w", encoding="utf-8") as handle:
            json.dump(dict(was, commit="0" * 40), handle)
        code, said, _ = called(*self.arm)
        self.assertEqual(code, 2, said)
        self.assertIn("was built from " + "0" * 40, said)
        self.assertIn("--force freezes the old arm", said)
        self.assertEqual(called(*self.arm, "--force")[0], 0)
        with open(stamp, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["commit"], was["commit"])

    def test_a_rebuilt_checkout_records_the_commit_it_rebuilt(self):
        """A fresh repository is a fresh SHA: the record must adopt it, or every diff is against a missing object."""
        folder = arm_folder(self.home)
        with open(os.path.join(folder, "snapshot.json"), encoding="utf-8") as handle:
            before = json.load(handle)
        shutil.rmtree(os.path.join(folder, "checkout"))
        # A rebuild in the same second is byte-identical and hashes the same: the premise of this test is a fresh SHA.
        time.sleep(1.1)
        code, said, _ = called(*self.arm)
        self.assertEqual(code, 0, said)
        with open(os.path.join(folder, "snapshot.json"), encoding="utf-8") as handle:
            kept = json.load(handle)
        rebuilt = replay.git(os.path.join(folder, "checkout"), "rev-parse", "HEAD").strip()
        self.assertNotEqual(rebuilt, before["commit"], "the rebuild was asked to make a different commit")
        self.assertEqual(kept["commit"], rebuilt)
        self.assertEqual(kept["digest"], before["digest"])
        self.assertTrue(os.path.exists(os.path.join(folder, "stats.json")))

    def test_the_brief_lands_in_the_checkout_byte_for_byte(self):
        """The session is told to read TASK.md: it has to be there, and it has to be the brief the digest hashed."""
        folder = arm_folder(self.home)
        brief = os.path.join(folder, "checkout", replay.BRIEF)
        self.assertTrue(os.path.exists(brief), "the arm was told to read a brief it never had")
        with open(brief, "rb") as handle:
            self.assertEqual(replay.sha256_bytes(handle.read()), replay.brief_of(replay.snapshot())["sha256"])
        self.assertEqual(replay.git(os.path.dirname(brief), "ls-files", replay.BRIEF).strip(), replay.BRIEF)

    def test_generated_bytecode_is_no_part_of_the_output(self):
        """Bytecode carries the absolute source path, so two arms making the same fix would hash differently."""
        folder = arm_folder(self.home)
        checkout = os.path.join(folder, "checkout")
        base = replay.base_of(folder)
        first = replay.acceptance(checkout, base, {"status": "closed", "accepted_units": 1}, 1)
        cache = os.path.join(checkout, "__pycache__")
        os.makedirs(cache)
        with open(os.path.join(cache, "stats.cpython-38.pyc"), "wb") as handle:
            handle.write(b"\x00arm one lives in /some/other/folder\n")
        again = replay.acceptance(checkout, base, {"status": "closed", "accepted_units": 1}, 1)
        self.assertEqual(again["output_sha256"], first["output_sha256"])
        self.assertEqual(again["files_changed"], [])


class Identity(unittest.TestCase):
    """What an arm is allowed to reuse, and what has to come from the commit it says it ran."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="replay-home-")
        self.home = os.path.join(self.root, "replay")
        self.task = os.path.join(self.root, "task")
        shutil.copytree(replay.TASK, self.task)
        self.arm = ("run", "--arm", "0.7.0", "--ref", "HEAD", "--dry-run", "--home", self.home)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_the_seeded_run_folder_is_found_by_what_it_is(self):
        """Init prints an absolute run folder; anything else the board prints on stdout must not be read as it."""
        folder = os.path.join(self.root, "run-folder")
        os.makedirs(folder)
        held = replay.board
        replay.board = lambda *a, **k: "%s\nnote: something the board decided to say\n" % folder
        try:
            self.assertEqual(replay.seed(self.home, self.home), folder)
        finally:
            replay.board = held
        replay.board = lambda *a, **k: "no folder here\n"
        try:
            with self.assertRaises(replay.ReplayError):
                replay.seed(self.home, self.home)
        finally:
            replay.board = held

    def test_materialize_is_given_the_resolved_commit(self):
        """A ref can move between resolving it and archiving it: the archive must carry the commit that was named."""
        seen = []
        held = replay.materialize

        def spy(repo, ref, dest):
            seen.append(ref)
            return held(repo, ref, dest)

        replay.materialize = spy
        try:
            code, said, _ = called(*self.arm)
        finally:
            replay.materialize = held
        self.assertEqual(code, 0, said)
        wanted = replay.resolve(replay.REPO, "HEAD")
        self.assertEqual(seen, [wanted["commit"]])
        with open(os.path.join(self.home, "0.7.0", "plugin.json"), encoding="utf-8") as handle:
            stamp = json.load(handle)
        self.assertEqual(stamp["commit"], wanted["commit"])
        self.assertEqual(stamp["tree"], wanted["plugin_tree"])

    def test_force_recovers_an_unstamped_plugin(self):
        """--force has to be a way out of a plugin nothing can identify, not another refusal."""
        folder = arm_folder(self.home, plugin=True)
        stamp = os.path.join(folder, "plugin.json")
        os.remove(stamp)
        code, said, _ = called(*self.arm)
        self.assertEqual(code, 2, said)
        self.assertIn("pass --force", said)
        self.assertEqual(called(*self.arm, "--force")[0], 0)
        self.assertTrue(os.path.exists(stamp), "the frozen attempt was not replaced by a stamped one")
        frozen = [name for name in os.listdir(folder) if name.startswith("frozen-")]
        self.assertEqual(len(frozen), 1, frozen)
        self.assertTrue(os.path.isdir(os.path.join(folder, frozen[0], "plugin")), "the unstamped plugin was dropped")

    def test_a_committed_change_to_the_starting_project_is_not_reused(self):
        """A clean `git status` says nothing about commits: a committed edit is still a different starting project."""
        folder = arm_folder(self.home)
        checkout = os.path.join(folder, "checkout")
        with open(os.path.join(checkout, "stats.py"), "a", encoding="utf-8") as handle:
            handle.write("\n# committed by somebody who did not tell the rig\n")
        replay.git(checkout, *replay.REPLAY_IDENTITY, "commit", "-qam", "an edit nobody recorded")
        self.assertEqual(replay.dirty(checkout), [])
        code, said, _ = called(*self.arm)
        self.assertEqual(code, 2, said)
        self.assertIn("no longer starts from the pinned snapshot", said)
        self.assertFalse(os.path.exists(os.path.join(folder, "stats.json")))

    def test_a_committed_cache_is_no_part_of_the_output(self):
        """A session can commit the bytecode its own suite made: tracked caches must stay out of the hashed diff too."""
        folder = arm_folder(self.home)
        checkout = os.path.join(folder, "checkout")
        cache = os.path.join(checkout, "__pycache__")
        os.makedirs(cache)
        stamp = {"status": "closed", "accepted_units": 1}
        hashes = []
        for junk in (b"\x00one\n", b"\x00two, from another arm folder\n"):
            with open(os.path.join(cache, "stats.cpython-38.pyc"), "wb") as handle:
                handle.write(junk)
            replay.git(checkout, *replay.REPLAY_IDENTITY, "add", "-f", "__pycache__")
            replay.git(checkout, *replay.REPLAY_IDENTITY, "commit", "-qm", "a session committed its bytecode")
            hashes.append(replay.acceptance(checkout, replay.base_of(folder), stamp, 1)["output_sha256"])
        self.assertEqual(hashes[0], hashes[1], "a committed cache changed the output identity")
        self.assertEqual(replay.acceptance(checkout, replay.base_of(folder), stamp, 1)["files_changed"], [])

    def test_force_reruns_an_unchanged_arm(self):
        """--force is the operator asking for the arm again: an unchanged digest must still replace the finished run."""
        self.assertEqual(called(*self.arm)[0], 0)
        folder = os.path.join(self.home, "0.7.0")
        self.assertEqual(called(*self.arm, "--force")[0], 0)
        frozen = [name for name in os.listdir(folder) if name.startswith("frozen-")]
        self.assertEqual(len(frozen), 1, frozen)
        self.assertTrue(os.path.exists(os.path.join(folder, frozen[0], "stats.json")), "the previous figures were lost")
        self.assertTrue(os.path.exists(os.path.join(folder, "stats.json")))

    def test_an_arm_whose_board_prices_nothing_is_still_measured(self):
        """0.7.0 emits neither priced figure: the rig computes them from its own row and says it did."""
        old = {"status": "closed", "tokens": 1000, "candidates": 4, "failed_verdicts": 1}
        self.assertEqual(replay.figures(old, 1), {
            "tokens_per_accepted_milestone": {"value": 1000, "source": "rig"},
            "rework_rate": {"value": 0.25, "source": "rig"}})
        # A board that does emit them is believed over the rig.
        priced = dict(old, tokens_per_accepted_milestone=777, rework_rate=0.5)
        self.assertEqual(replay.figures(priced, 1)["rework_rate"], {"value": 0.5, "source": "board"})
        # With no accepted unit there is no ratio to quote, and that is a figure of None rather than a crash.
        self.assertIsNone(replay.figures(old, 0)["tokens_per_accepted_milestone"]["value"])

    def test_a_landed_candidate_is_read_from_a_run_that_counts_no_units(self):
        """A pre-milestone board leaves `accepted_units` out; the run's own record says whether it landed one."""
        folder = os.path.join(self.root, "run")
        os.makedirs(folder)
        with open(os.path.join(folder, "verification.json"), "w", encoding="utf-8") as handle:
            json.dump({"candidate": "c1", "accepted": True}, handle)
        self.assertEqual(replay.accepted_units({}, folder), 1)
        self.assertEqual(replay.accepted_units({"accepted_units": 3}, folder), 3)
        os.remove(os.path.join(folder, "verification.json"))
        self.assertEqual(replay.accepted_units({}, folder), 0)

    def test_a_stale_cache_in_the_task_is_not_copied(self):
        """The copy skips what the snapshot skips: a stale __pycache__ would be committed and hashed as an arm's work."""
        cache = os.path.join(self.task, "project", "__pycache__")
        os.makedirs(cache)
        with open(os.path.join(cache, "stats.cpython-38.pyc"), "wb") as handle:
            handle.write(b"\x00stale\n")
        folder = arm_folder(self.home, task=self.task)
        self.assertFalse(os.path.exists(os.path.join(folder, "checkout", "__pycache__")))
        self.assertEqual(replay.git(os.path.join(folder, "checkout"), "ls-files", "*__pycache__*").strip(), "")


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

    def test_a_priced_figure_the_rig_computed_is_marked_as_such(self):
        """When the arm's board prices nothing, the table still shows the number and says who did the arithmetic."""
        record = fixture("0.7.0")
        del record["stats"]["tokens_per_accepted_milestone"]
        del record["stats"]["rework_rate"]
        # A row as 0.7.0 really emits one: its tokens, its candidates and its failed verdicts, no ratios.
        record["stats"].update(tokens=1000, candidates=5, failed_verdicts=1)
        home = home_with([record, fixture("full", tokens=900, rework=0.1)])
        done = replay.report(home)
        self.assertIn("1,000*", done["text"])
        self.assertIn("20%*", done["text"])
        self.assertIn("the rig's arithmetic, not that arm's board", done["text"])
        self.assertIn("tokens per accepted milestone on 0.7.0", done["text"])
        self.assertTrue(done["ok"], done["text"])
        shutil.rmtree(home)

    def test_a_scripted_report_says_it_is_scripted(self):
        """A home of stub sessions must not print four PASS rows with nothing saying no swarm ran."""
        home = home_with([fixture("0.7.0"), fixture("full")])
        done = replay.report(home)
        self.assertTrue(done["scripted"], done["text"])
        self.assertIn("scripted stub sessions", done["text"])
        self.assertEqual([verdict["dry_run"] for verdict in done["verdicts"]], [True, True])
        shutil.rmtree(home)

    def test_a_mixed_report_is_no_experiment(self):
        """A live arm beside a scripted one measures nothing: the table has to say so and fail."""
        home = home_with([fixture("0.7.0"), dict(fixture("full"), dry_run=False)])
        done = replay.report(home)
        self.assertFalse(done["ok"], done["text"])
        self.assertTrue(done["mixed"], done["text"])
        self.assertIn("MIXED scripted and live arms", done["text"])
        self.assertIn("no comparison", done["text"])
        self.assertEqual([verdict["dry_run"] for verdict in done["verdicts"]], [True, False])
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
