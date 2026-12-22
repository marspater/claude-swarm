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
import signal
import subprocess  # nosec B404
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import replay  # noqa: E402

# The release every arm is measured against. A shallow clone does not hold it, and the tests that need it say so.
OLD = "1850fa30"
HAS_OLD = replay.run(["git", "cat-file", "-e", OLD + "^{commit}"], cwd=replay.REPO).returncode == 0
GREEN = {"command": ["true"], "exit_code": 0, "output": ""}
# A host binary that runs no model: it answers --version and does to the real board what FAKE_CLAUDE says.
FAKE = """#!%s
import os, subprocess, sys, time
if "--version" in sys.argv:
    print(os.environ.get("FAKE_VERSION", "9.9.9 (fake)"))
    sys.exit(0)
sys.dont_write_bytecode = True
sys.path.insert(0, %r)
import replay
does, here = os.environ["FAKE_CLAUDE"], os.getcwd()
plugin = sys.argv[sys.argv.index("--plugin-dir") + 1]
if does == "dies":
    sys.exit(7)
if does == "hangs":
    nap = "import os, signal, sys, time; %%s; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(300)"
    # One that ignores SIGTERM in the session's own group, and one detached as board.py detaches its waiters: a session
    # of its own, its parent gone, only the script in its command line.
    subprocess.Popen([sys.executable, "-c", nap %% "signal.signal(signal.SIGTERM, signal.SIG_IGN)", "../child.pid"])
    subprocess.Popen([sys.executable, "-c", "import subprocess, sys; subprocess.Popen(sys.argv[1:], start_new_session=True)",
                      sys.executable, "-c", nap %% "pass", "../waiter.pid", replay.board_py(plugin)]).wait()
    time.sleep(300)
if does != "nothing":
    run = replay.seed(here, plugin)
    if does == "open":
        replay.fix_stats("stats.py")
    else:
        replay.stub_session(here, plugin, run)
if does == "twice":
    replay.seed(here, plugin)
if does == "sabotages":
    with open("stats.py", "w") as handle:
        handle.write("mean = median = spread = len\\n")
    with open("test_stats.py", "w") as handle:
        handle.write("import unittest\\n\\n\\nclass Fine(unittest.TestCase):\\n    def test_fine(self):\\n        pass\\n")
""" % (sys.executable, HERE)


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
                           "output_sha256": output, "files_changed": ["stats.py"],
                           "suite": dict(GREEN, exit_code=0 if verified else 1)},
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
        first = replay.acceptance(checkout, base, {"status": "closed", "accepted_units": 1}, 1, GREEN)
        cache = os.path.join(checkout, "__pycache__")
        os.makedirs(cache)
        with open(os.path.join(cache, "stats.cpython-38.pyc"), "wb") as handle:
            handle.write(b"\x00arm one lives in /some/other/folder\n")
        again = replay.acceptance(checkout, base, {"status": "closed", "accepted_units": 1}, 1, GREEN)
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
            hashes.append(replay.acceptance(checkout, replay.base_of(folder), stamp, 1, GREEN)["output_sha256"])
        self.assertEqual(hashes[0], hashes[1], "a committed cache changed the output identity")
        self.assertEqual(replay.acceptance(checkout, replay.base_of(folder), stamp, 1, GREEN)["files_changed"], [])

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
        self.assertEqual(done["verdict"], "INCONCLUSIVE", done["text"])
        self.assertIn("no replacement could be priced", done["text"])
        self.assertNotIn("+900", done["text"])
        shutil.rmtree(home)

    def test_output_that_differs_from_the_baseline_is_information(self):
        """Two sessions never write the same bytes: the pinned suite is the output bar, and the hash is only shown."""
        home = home_with([fixture("0.7.0"), fixture("full", output="d" * 64)])
        done = replay.report(home)
        self.assertTrue(done["ok"], done["text"])
        self.assertIn("dddddddd", done["text"])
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
        self.assertEqual(done["verdict"], "INCONCLUSIVE", done["text"])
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
        """A live arm beside a scripted one measures nothing: the table has to say so and pass nobody."""
        home = home_with([fixture("0.7.0"), dict(fixture("full"), dry_run=False)])
        done = replay.report(home)
        self.assertFalse(done["ok"], done["text"])
        self.assertTrue(done["mixed"], done["text"])
        self.assertIn("MIXED scripted and live arms", done["text"])
        self.assertIn("no comparison", done["text"])
        self.assertEqual([verdict["dry_run"] for verdict in done["verdicts"]], [True, False])
        shutil.rmtree(home)

    def verdicts(self, *records, missing=()):
        """The report over RECORDS: its verdict per arm, its exit code and its text."""
        home = home_with(records, missing)
        try:
            code, said, printed = called("report", "--home", home)
            self.assertIn(code, (0, 1, 3), said)
            return {one["arm"]: one["verdict"] for one in replay.report(home)["verdicts"]}, code, printed
        finally:
            shutil.rmtree(home)

    def test_a_baseline_with_no_replacement_is_a_usable_baseline(self):
        """The baseline is what the others are measured against: it owes nobody a saving of its own."""
        base = fixture("0.7.0")
        base["stats"]["reconstruction"] = []
        self.assertEqual(self.verdicts(base, fixture("full"))[:2], ({"0.7.0": "PASS", "full": "PASS"}, 0))

    def test_a_handover_nobody_exercised_is_inconclusive(self):
        arm = fixture("full")
        arm["stats"]["reconstruction"] = []
        self.assertEqual(self.verdicts(fixture("0.7.0"), arm)[:2], ({"0.7.0": "PASS", "full": "INCONCLUSIVE"}, 3))

    def test_a_saving_of_nothing_is_a_failure(self):
        self.assertEqual(self.verdicts(fixture("0.7.0"), fixture("full", shed=200, ramp=200))[1], 1)

    def test_a_failure_outranks_what_nobody_measured(self):
        """In one arm and across arms: exit 3 never hides an arm that fell short."""
        both = fixture("both", tokens=1200)
        both["stats"]["reconstruction"] = []
        unpriced = fixture("unpriced")
        unpriced["stats"]["reconstruction"] = []
        found, code, printed = self.verdicts(fixture("0.7.0"), both, unpriced)
        self.assertEqual(found, {"0.7.0": "PASS", "both": "FAIL", "unpriced": "INCONCLUSIVE"})
        self.assertEqual(code, 1)
        self.assertIn("INCONCLUSIVE unpriced: no replacement could be priced", printed)

    def test_an_unusable_baseline_makes_the_others_inconclusive(self):
        """An arm cannot fail, or pass, against a baseline that landed nothing."""
        found, code, printed = self.verdicts(fixture("0.7.0", verified=False), fixture("full", tokens=9000))
        self.assertEqual(found, {"0.7.0": "FAIL", "full": "INCONCLUSIVE"})
        self.assertEqual(code, 1)
        self.assertIn("INCONCLUSIVE full: the baseline is not usable: the run did not land a verified unit", printed)
        self.assertEqual(self.verdicts(fixture("full"), missing=("0.7.0",))[0], {"0.7.0": "FAIL", "full": "INCONCLUSIVE"})
        # No figures is no failure of the baseline's: nothing fell short, and nothing can be measured.
        blank = fixture("0.7.0", tokens=None)
        found, code, _ = self.verdicts(blank, fixture("full"))
        self.assertEqual((found, code), ({"0.7.0": "INCONCLUSIVE", "full": "INCONCLUSIVE"}, 3))

    def test_a_baseline_alone_compares_nothing(self):
        found, code, printed = self.verdicts(fixture("0.7.0"))
        self.assertEqual((found, code), ({"0.7.0": "PASS"}, 3))
        self.assertNotIn("every arm met the bar", printed)

    def test_arms_run_differently_are_not_comparable(self):
        """Another model, other arguments or another host: a difference in tokens is then not the plugin's."""
        base = dict(fixture("0.7.0"), model="opus", claude_args=["--effort", "high"], claude_version="2.1.330")
        self.assertEqual(self.verdicts(base, dict(base, arm="full"))[1], 0)
        for key, value in (("model", "sonnet"), ("claude_args", []), ("claude_version", "2.1.331")):
            with self.subTest(key):
                found, code, printed = self.verdicts(base, dict(base, arm="full", stats=fixture("x", tokens=5000)["stats"], **{key: value}))
                self.assertEqual((found["full"], code), ("INCONCLUSIVE", 3), printed)
                self.assertIn("INCONCLUSIVE full: a different", printed)

    def test_a_malformed_record_is_that_arms_problem_only(self):
        """One damaged stats.json must not take the other arms' report with it."""
        good = fixture("damaged")
        broken = [{"arm": "damaged"}, dict(good, digest=None), dict(good, commit=7), dict(good, acceptance=[]),
                  dict(good, acceptance=dict(good["acceptance"], verified="yes")),
                  dict(good, acceptance=dict(good["acceptance"], suite=None)), dict(good, stats=None),
                  dict(good, stats=dict(good["stats"], reconstruction=["w2"])), dict(good, figures={"rework_rate": 1}),
                  dict(good, figures={key: {"value": "9", "source": "rig"} for key in replay.FIGURES})]
        for record in broken:
            with self.subTest(record=record):
                found, code, printed = self.verdicts(fixture("0.7.0"), fixture("full"), record)
                self.assertEqual(found, {"0.7.0": "PASS", "full": "PASS", "damaged": "FAIL"})
                self.assertEqual(code, 1)
                self.assertIn("is unreadable", printed)
        home = home_with([fixture("0.7.0")], missing=("list",))
        with open(os.path.join(home, "list", "stats.json"), "w", encoding="utf-8") as handle:
            handle.write("[]")
        self.assertIn("is unreadable", replay.report(home)["text"])
        shutil.rmtree(home)

    def test_the_report_says_each_arm_is_one_sample(self):
        self.assertIn("n=1: each arm is one run", self.verdicts(fixture("0.7.0"), fixture("full"))[2])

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


class Live(unittest.TestCase):
    """A live arm on a host binary that runs no model: what the rig does with each way a session can end."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="replay-live-")
        self.home = os.path.join(self.root, "replay")
        self.folder = os.path.join(self.home, "0.7.0")
        self.claude = os.path.join(self.root, "claude")
        with open(self.claude, "w", encoding="utf-8") as handle:
            handle.write(FAKE)
        os.chmod(self.claude, 0o700)  # nosec B103

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def live(self, does, *extra):
        with mock.patch.dict(os.environ, FAKE_CLAUDE=does):
            return called("run", "--arm", "0.7.0", "--ref", "HEAD", "--home", self.home, "--claude", self.claude,
                          "--model", "opus", *extra)

    def record(self):
        with open(os.path.join(self.folder, "stats.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def unrecorded(self):
        """The arm holds no figures and says it is in flight."""
        self.assertFalse(os.path.exists(os.path.join(self.folder, "stats.json")))
        self.assertTrue(os.path.exists(os.path.join(self.folder, replay.ATTEMPT)))

    def test_a_finished_session_is_judged_by_the_pinned_suite(self):
        code, said, printed = self.live("works", "--model", "opus", "--claude-args=--effort high", "--timeout", "120")
        self.assertEqual(code, 0, said)
        self.assertIn("verified: status closed, 1 accepted, suite exit 0", printed)
        record = self.record()
        self.assertTrue(record["acceptance"]["verified"], record["acceptance"])
        self.assertEqual(record["acceptance"]["suite"]["command"], ["python3", "-m", "unittest", "discover", "-q"])
        self.assertIn("OK", record["acceptance"]["suite"]["output"])
        self.assertEqual((record["model"], record["claude_args"], record["claude_version"], record["timeout"]),
                         ("opus", ["--effort", "high"], "9.9.9 (fake)", 120))
        self.assertEqual(record["claude"][0], self.claude)
        self.assertFalse(os.path.exists(os.path.join(self.folder, replay.ATTEMPT)))

    def test_an_arm_that_rewrote_the_suite_is_not_verified(self):
        """The run closed with its unit accepted, and its own tests pass: only the pinned ones count."""
        self.assertEqual(self.live("sabotages")[0], 0)
        landed = self.record()["acceptance"]
        self.assertEqual((landed["status"], landed["accepted_units"], landed["verified"]), ("closed", 1, False))
        self.assertEqual(landed["suite"]["exit_code"], 1, landed["suite"])
        self.assertIn("test_stats.py", landed["files_changed"])

    def test_a_run_left_open_is_recorded_as_not_verified(self):
        code, said, printed = self.live("open")
        self.assertEqual(code, 0, said)
        self.assertIn("NOT VERIFIED: status open", printed)
        landed = self.record()["acceptance"]
        self.assertEqual((landed["status"], landed["suite"]["exit_code"], landed["verified"]), ("open", 0, False))

    def test_a_session_that_fails_records_nothing(self):
        code, said, _ = self.live("dies")
        self.assertEqual(code, 2)
        self.assertIn("the session exited 7", said)
        self.unrecorded()

    def test_a_session_that_made_no_run_or_two_is_refused(self):
        code, said, _ = self.live("nothing")
        self.assertEqual(code, 2)
        self.assertIn("created no run", said)
        self.unrecorded()
        code, said, _ = self.live("twice", "--force")
        self.assertEqual(code, 2)
        self.assertIn("created 2 runs", said)
        self.unrecorded()

    def gone(self, name):
        """Whether the process that wrote its pid to NAME, beside the checkout, has ended."""
        with open(os.path.join(self.folder, name), encoding="utf-8") as handle:
            pid = int(handle.read())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE).stdout.strip()  # nosec B603 B607
            if not state or state.startswith(b"Z"):
                return True
            time.sleep(0.1)
        os.kill(pid, signal.SIGKILL)
        return False

    def test_a_timeout_ends_everything_the_session_started(self):
        with mock.patch.object(replay, "STOP_GRACE_S", 1):
            code, said, _ = self.live("hangs", "--timeout", "5")
        self.assertEqual(code, 2)
        self.assertIn("ran past 5 s", said)
        self.assertEqual((self.gone("child.pid"), self.gone("waiter.pid")), (True, True))
        self.unrecorded()

    def test_an_interrupt_ends_everything_the_session_started(self):
        def interrupt():
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and not all(
                    os.path.exists(os.path.join(self.folder, name)) for name in ("child.pid", "waiter.pid")):
                time.sleep(0.1)
            time.sleep(0.5)
            os.kill(os.getpid(), signal.SIGINT)

        threading.Thread(target=interrupt, daemon=True).start()
        with mock.patch.object(replay, "STOP_GRACE_S", 1), self.assertRaises(KeyboardInterrupt):
            self.live("hangs", "--timeout", "90")
        self.assertEqual((self.gone("child.pid"), self.gone("waiter.pid")), (True, True))
        self.unrecorded()

    def test_a_dead_attempt_is_not_run_over(self):
        """The dead session may have left a run behind: the next one must not be priced from it."""
        self.assertEqual(self.live("dies")[0], 2)
        code, said, _ = self.live("works")
        self.assertEqual(code, 2)
        self.assertIn("an attempt that never wrote its figures", said)
        self.assertEqual(self.live("works", "--force")[0], 0)
        self.assertTrue(self.record()["acceptance"]["verified"])

    def test_a_leftover_run_folder_is_not_reused(self):
        """.swarm ignores itself, so git calls the checkout clean."""
        arm_folder(self.home)
        old = os.path.join(self.folder, "checkout", ".swarm")
        os.makedirs(os.path.join(old, "old-20260101-000000"))
        with open(os.path.join(old, ".gitignore"), "w", encoding="utf-8") as handle:
            handle.write("*\n")
        self.assertEqual(replay.dirty(os.path.dirname(old)), [])
        code, said, _ = self.live("works")
        self.assertEqual(code, 2)
        self.assertIn("already holds a .swarm", said)

    def test_the_host_binary_is_checked_before_any_folder_is_made(self):
        plain = os.path.join(self.root, "plain")
        with open(plain, "w", encoding="utf-8") as handle:
            handle.write("not a program\n")
        silent = os.path.join(self.root, "silent")
        with open(silent, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\nexit 1\n")
        os.chmod(silent, 0o700)  # nosec B103
        for path, why in ((plain, "no executable file"), (self.root, "no executable file"), (silent, "named no version")):
            with self.subTest(path):
                code, said, _ = self.live("works", "--claude", path)
                self.assertEqual(code, 2)
                self.assertIn(why, said)
        code, said, _ = self.live("works", "--claude-args", "'open")
        self.assertEqual(code, 2)
        self.assertIn("--claude-args", said)
        code, said, _ = self.live("works", "--model", "")
        self.assertEqual(code, 2)
        self.assertIn("needs --model", said)
        self.assertFalse(os.path.exists(self.home))


class Judged(unittest.TestCase):
    """The pinned suite, run by the rig on a copy of the output."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="replay-judged-")
        self.task = os.path.join(self.root, "task")
        shutil.copytree(replay.TASK, self.task)
        self.checkout = os.path.join(self.root, "checkout")
        self.base = replay.make_checkout(self.task, self.checkout)
        self.suite = replay.suite_of(self.task, replay.snapshot(self.task))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def at(self, *parts):
        return os.path.join(self.checkout, *parts)

    def judged(self, **changed):
        return replay.judged(self.checkout, self.base, dict(self.suite, **changed))

    def test_the_snapshot_fails_and_its_fix_passes(self):
        self.assertEqual(self.judged()["exit_code"], 1)
        replay.fix_stats(self.at("stats.py"))
        self.assertEqual(self.judged()["exit_code"], 0)
        self.assertEqual(replay.dirty(self.checkout), [" M stats.py"], "the suite ran in the arm's own checkout")

    def test_a_deleted_or_replaced_suite_is_restored(self):
        os.remove(self.at("test_stats.py"))
        self.assertEqual(self.judged()["exit_code"], 1)
        os.makedirs(self.at("test_stats.py", "nested"))
        self.assertEqual(self.judged()["exit_code"], 1)
        shutil.rmtree(self.at("test_stats.py"))
        outside = os.path.join(self.root, "outside.py")
        with open(outside, "w", encoding="utf-8") as handle:
            handle.write("# mine\n")
        os.symlink(outside, self.at("test_stats.py"))
        self.assertEqual(self.judged()["exit_code"], 1)
        with open(outside, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "# mine\n", "the restore wrote through the arm's link")

    def test_the_restore_never_leaves_the_copy(self):
        """An arm that turned the tests' folder into a link must not have the rig write where the link leads."""
        shutil.rmtree(self.checkout)
        os.makedirs(os.path.join(self.task, "project", "suite"))
        with open(os.path.join(self.task, "project", "suite", "check.py"), "w", encoding="utf-8") as handle:
            handle.write("raise SystemExit(4)\n")
        self.base = replay.make_checkout(self.task, self.checkout)
        outside = os.path.join(self.root, "outside")
        os.makedirs(outside)
        with open(os.path.join(outside, "check.py"), "w", encoding="utf-8") as handle:
            handle.write("# mine\n")
        shutil.rmtree(self.at("suite"))
        os.symlink(outside, self.at("suite"))
        found = self.judged(command=[sys.executable, "suite/check.py"], files=["suite/check.py"])
        self.assertEqual(found["exit_code"], 4, found)
        with open(os.path.join(outside, "check.py"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "# mine\n")

    def test_a_suite_that_hangs_or_cannot_start_is_recorded(self):
        found = self.judged(command=["sh", "-c", "echo started; sleep 60 & wait"], timeout=1)
        self.assertIsNone(found["exit_code"])
        self.assertIn("started", found["output"])
        self.assertIn("ran past 1 s", found["output"])
        found = self.judged(command=["no-such-runner"])
        self.assertIsNone(found["exit_code"])
        self.assertIn("could not run", found["output"])

    def test_a_task_without_a_usable_suite_is_refused(self):
        path = os.path.join(self.task, replay.SUITE)
        good = {"command": ["true"], "files": ["test_stats.py"], "timeout": 5}
        for held in (None, [], {}, {"acceptance": {}}, *({"acceptance": dict(good, **bad)} for bad in (
                {"command": "true"}, {"command": []}, {"files": []}, {"files": ["../TASK.md"]}, {"files": ["absent.py"]},
                {"timeout": 0}, {"timeout": "5"}))):
            with self.subTest(held=held):
                if held is None:
                    os.remove(path)
                else:
                    with open(path, "w", encoding="utf-8") as handle:
                        json.dump(held, handle)
                home = os.path.join(self.root, "home")
                code, said, _ = called("run", "--arm", "0.7.0", "--dry-run", "--home", home, "--task", self.task)
                self.assertEqual(code, 2)
                self.assertIn(path, said)
                self.assertFalse(os.path.exists(home))

    def test_the_suite_is_part_of_the_snapshot(self):
        before = replay.digest(replay.snapshot(self.task))
        with open(os.path.join(self.task, replay.SUITE), "a", encoding="utf-8") as handle:
            handle.write("\n")
        self.assertNotEqual(replay.digest(replay.snapshot(self.task)), before)

    def test_an_odd_untracked_entry_loses_no_record(self):
        """A linked worktree is listed as a folder, git quotes the name, and a link may lead nowhere."""
        replay.git(self.checkout, "worktree", "add", "-q", self.at("linked"))
        odd = 'caf\u00e9 "quoted"\n.txt'
        with open(self.at(odd), "w", encoding="utf-8") as handle:
            handle.write("one")
        os.symlink("nowhere", self.at("dangling"))
        os.mkfifo(self.at("pipe"))

        def landed():
            suite = self.judged()
            self.assertEqual(suite["exit_code"], 1, suite)
            return replay.acceptance(self.checkout, self.base, {"status": "closed"}, 1, suite)

        first = landed()
        self.assertLessEqual({"linked/", odd, "dangling"}, set(first["files_changed"]))
        with open(self.at(odd), "w", encoding="utf-8") as handle:
            handle.write("two")
        self.assertNotEqual(landed()["output_sha256"], first["output_sha256"], "the odd file's contents are not hashed")

    def test_two_attempts_frozen_in_one_second_are_both_kept(self):
        folder = os.path.join(self.root, "arm")
        os.makedirs(folder)
        with mock.patch.object(time, "time", return_value=1):
            for _ in range(2):
                with open(os.path.join(folder, "stats.json"), "w", encoding="utf-8") as handle:
                    handle.write("{}")
                self.assertTrue(os.path.exists(os.path.join(replay.freeze(folder), "stats.json")))
        self.assertEqual(len(os.listdir(folder)), 2)


class Boards(unittest.TestCase):
    """What the rig asks of a board, asked of this checkout's and of 0.7.0's."""

    def dry(self, ref):
        home = os.path.join(tempfile.mkdtemp(prefix="replay-home-"), "replay")
        self.addCleanup(shutil.rmtree, os.path.dirname(home), True)
        code, said, _ = called("run", "--arm", "0.7.0", "--ref", ref, "--dry-run", "--home", home)
        self.assertEqual(code, 0, said)
        with open(os.path.join(home, "0.7.0", "stats.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def check(self, ref):
        record = self.dry(ref)
        self.assertTrue(record["acceptance"]["verified"], record["acceptance"])
        # The policy the prompt names is the one the seed passed to init, and this board took both words.
        self.assertIn(" ".join(replay.POLICY), replay.PROMPT)
        self.assertEqual([record["stats"]["policy"][key] for key in ("accept", "close")], ["preapproved"] * 2)
        return record

    def test_this_checkout_takes_the_policy_and_passes_the_suite(self):
        self.check("HEAD")

    @unittest.skipUnless(HAS_OLD, "a shallow clone does not hold 0.7.0")
    def test_the_baseline_takes_the_policy_and_passes_the_suite(self):
        self.assertNotIn("accepted_units", self.check(OLD)["stats"])

    def test_an_older_boards_milestones_are_counted(self):
        """0.7.0 lists its milestones by stage and counts none: a run that landed three is not one unit."""
        folder = tempfile.mkdtemp(prefix="replay-run-")
        self.addCleanup(shutil.rmtree, folder, True)
        with open(os.path.join(folder, "verification.json"), "w", encoding="utf-8") as handle:
            json.dump({"candidate": "c3", "accepted": True}, handle)
        stages = [{"name": str(index), "stage": stage} for index, stage in enumerate(("accepted",) * 3 + ("planned",))]
        self.assertEqual(replay.accepted_units({"milestones": stages}, folder), 3)
        self.assertEqual(replay.accepted_units({"milestones": stages[3:]}, folder), 0)
        self.assertEqual(replay.accepted_units({"milestones": []}, folder), 1)


if __name__ == "__main__":
    unittest.main()
