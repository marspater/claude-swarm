#!/usr/bin/env python3
"""Exercise the verification gate against temporary Git repositories."""
import sys

sys.dont_write_bytecode = True  # a test run leaves no __pycache__ in the plugin folder
from pathlib import Path
import contextlib
import errno
import fcntl
import io
import json
import os
import re
import shlex
import signal
import subprocess
import tempfile
import time
import typing
import unittest
from types import SimpleNamespace
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "swarm" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))
import board as board_module  # noqa: E402
import engine  # noqa: E402
import verify  # noqa: E402

if typing.TYPE_CHECKING:
    import types

NO_GIT_ENV = engine.git_env()
# A READY after a fail answers each finding the board numbered: answers to ids it does not owe are not read.
ANSWERS = "--answers=" + json.dumps({"F%d" % n: {"status": "fixed", "evidence": "the change holds it"} for n in range(1, 6)})


def verdict(outcome, candidate=None, rejects=(), *defects, **fields):
    """The verdict action's input: OUTCOME on CANDIDATE, rejecting REJECTS, each defect in DEFECTS a new finding."""
    return json.dumps({"outcome": outcome, **({"candidate": candidate} if candidate else {}),
                       **({"rejects": list(rejects)} if rejects else {}),
                       **({"findings": [{"evidence": one, **({"cause": "review"} if outcome == "fail" else {})} for one in defects]}
                          if defects else {}), **fields})


def passing(line):
    """The verdict that passes the candidate `verify.py test` printed LINE for: VERIFIED <candidate> <commit|digest>."""
    return verdict("pass", line.split()[1])


def run(*args, cwd=None, text=None, ok=True, env=None):
    if cwd is None and env is None and len(args) > 1 and args[0] == sys.executable and str(args[1]) == engine.BOARD:
        code, out, err = engine.board(*args[2:], stdin=text)  # a board command: no process of its own (tests/engine.py)
        assert (code == 0) == ok, (args, out, err)
        return out.strip()
    if cwd is None and env is None and text is None and len(args) > 1 and args[0] == sys.executable and str(args[1]) == engine.VERIFY:
        code, out, err = engine.verify(*map(str, args[2:]))
        assert (code == 0) == ok, (args, out, err)
        return out.strip()
    if len(args) > 1 and args[0] == sys.executable and str(args[1]) == engine.BOARD:
        args = (*args[:2], *engine.asking(args[2:]))  # a post or report says whether it asks, as the runner does
    result = subprocess.run(args, cwd=cwd, input=text, text=True, capture_output=True, env=env)
    assert (result.returncode == 0) == ok, (args, result.stdout, result.stderr)
    return result.stdout.strip()


def attempt(*args):
    """The outcome of the verify command ARGS, whatever its exit code."""
    assert str(args[1]) == engine.VERIFY, args
    code, out, err = engine.verify(*map(str, args[2:]))
    return subprocess.CompletedProcess(args, code, out, err)


def started(proj, title):
    """A new run TITLE in PROJ with its checks in the foreground: its folder, and the words that begin a board and a
    verify command on it."""
    board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", title, "detached_checks=off")).resolve()
    return board, [sys.executable, SCRIPTS / "board.py", board], [sys.executable, SCRIPTS / "verify.py", board, proj]


def team(proj, title):
    """`started`, with a worker @w and a verifier @v on the roster."""
    board, post, gate = started(proj, title)
    run(*post, "member", "w")
    run(*post, "member", "v", "role=verifier")
    return board, post, gate


def passed(post, gate, check, *flags):
    """@w reports ready, and @v passes the shared candidate prepared with CHECK and FLAGS: its id."""
    run(*post, "ready", "w", text="done")
    cand = json.loads(run(*gate, "prepare", "shared", "--check", check, *flags))["candidate"]
    run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
    return cand


def verified(d, proj, mode):
    """The MODE candidate of the run D in PROJ that @v passed."""
    gate = [sys.executable, SCRIPTS / "verify.py", d, proj]
    cand = json.loads(run(*gate, "prepare", mode, "--check", "true"))["candidate"]
    run(sys.executable, SCRIPTS / "board.py", d, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
    return cand


class Folders(unittest.TestCase):
    """The temporary folders and repositories a test works in, removed when it ends."""

    def _hold_board(self, board):
        """Have another process hold the board's lock for 1.5 seconds from now."""
        program = ("import sys, time; sys.path.insert(0, %r); import verify\n"
                   "with verify.board_lock(verify.Path(sys.argv[1])):\n"
                   "    print('held', flush=True); time.sleep(1.5)\n" % str(SCRIPTS))
        holder = subprocess.Popen([sys.executable, "-B", "-c", program, str(board)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.communicate)
        assert holder.stdout
        self.assertEqual(holder.stdout.readline(), "held\n")

    @contextlib.contextmanager
    def _board_held_past_the_limit(self, board, name=None):
        """The board's lock held by another process for longer than a typed command asks for it: from the end of verify's
        NAME on, or from now."""
        with mock.patch.object(verify, "BOARD_WAIT", 0.2), contextlib.redirect_stdout(io.StringIO()):
            if name is None:
                self._hold_board(board)
                yield
                return
            work, held = getattr(verify, name), []

            def then_held(*args, **kwargs):
                done = work(*args, **kwargs)
                held.append(self._hold_board(board))
                return done
            with mock.patch.object(verify, name, then_held):
                yield
        self.assertEqual(len(held), 1, "the board was held once, after the work")

    def _folder(self):
        return Path(engine.folder(self)).resolve()

    def _repo(self):
        """A new repository with one commit, and `git` in it."""
        proj = self._folder()
        return proj, engine.repository(proj)

    def _with_library(self):
        """A repository that is the submodule vendor/lib of another: both, and `git` in the second."""
        library, _ = self._repo()
        proj, g = self._repo()
        g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
        g("commit", "-q", "-m", "add the library")
        return library, proj, g

    def _planned(self):
        """A run whose worker @a is ready and whose plan its READY completes: the project, the run, and the words that
        begin a board and a verify command on it."""
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "member", "v", "role=verifier")
        run(*post, "ready", "a", text="done a")
        (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
        return proj, board, post, gate


class VerifyScenario(Folders):
    """A run from its first candidate to its landing, in each kind of project."""

    CHECK = "test \"$(cat left)$(cat right)\" != 11"

    def _project(self):
        """A project with the files left and right, a run on it with a writer for each and a verifier: the folder, the run,
        `git`, a board and a verify command as functions, and one that commits a file on a branch begun at START."""
        project = self._folder()
        git = engine.repository(project, {"left": "0", "right": "0", "package/flag": "no"})
        board = run(sys.executable, SCRIPTS / "board.py", project / ".swarm" / "demo", "init", "Test", "detached_checks=off")

        def post(*args, text=None, ok=True):
            return run(sys.executable, SCRIPTS / "board.py", board, *args, text=text, ok=ok)

        def gate(*args, ok=True):
            return run(sys.executable, SCRIPTS / "verify.py", board, project, *args, ok=ok)

        def commit_change(branch, filename, content, start):
            git("switch", "-C", branch, start)
            (project / filename).write_text(content)
            git("add", "--", filename)
            git("commit", "-m", f"Change {filename}")
            return git("rev-parse", "HEAD")

        for name in ["left", "right"]:
            post("member", name)
        post("member", "verifier", "role=verifier")
        return project, board, git, post, gate, commit_change

    def test_isolated_candidates_are_merged_tested_and_accepted(self):
        project, board, git, post, gate, commit_change = self._project()
        check, base = self.CHECK, git("rev-parse", "HEAD")
        left = commit_change("left-work", "left", "1", base)
        run("/bin/sh", "-c", check, cwd=project)
        right = commit_change("right-work", "right", "1", base)
        run("/bin/sh", "-c", check, cwd=project)
        git("switch", "main")
        post("ready", "left", left, text="left is ready")
        gate("prepare", "isolated", "--check", check, ok=False)
        post("ready", "right", right, text="right is ready")
        bad = json.loads(gate("prepare", "isolated", "--check", check))
        gate("test", bad["candidate"], "verifier", ok=False)
        gate("accept", bad["candidate"], ok=False)
        assert git("rev-parse", "HEAD") == base

        fixed = commit_change("right-work", "right", "2", right)
        git("switch", "main")
        post("ready", "right", fixed, text="right changed to 2")
        # A candidate can be built on a ref other than the checkout's HEAD. A member that did not branch from the
        # base is named, and such a candidate is not fast-forwarded into a checkout that sits elsewhere.
        gate("prepare", "shared", "--check", check, "--base", "main", ok=False)
        onto = subprocess.run([sys.executable, SCRIPTS / "verify.py", board, project, "prepare", "isolated", "--check", "true",
                               "--base", "left-work"], capture_output=True, text=True)
        assert onto.returncode == 0, onto.stderr
        assert "@right did not branch from the candidate's base" in onto.stderr and "@left" not in onto.stderr
        elsewhere = json.loads(onto.stdout)
        post("verdict", "verifier", text=passing(gate("test", elsewhere["candidate"], "verifier").splitlines()[-1]))
        refused = subprocess.run([sys.executable, SCRIPTS / "verify.py", board, project, "accept", elsewhere["candidate"]],
                                 capture_output=True, text=True)
        assert refused.returncode != 0 and "was built on left-work, not on the checkout" in refused.stderr, refused.stderr
        assert git("rev-parse", "HEAD") == base
        # ... and it is accepted from that base, whatever branch the checkout was on when it was prepared
        git("switch", "-q", "--detach", "left-work")
        gate("accept", elsewhere["candidate"])
        assert git("rev-parse", "HEAD") == elsewhere["commit"]
        git("switch", "-q", "main")
        good = json.loads(gate("prepare", "isolated", "--check", check))
        # The integration merges are the repository's own commits: its identity, never one of Swarm's.
        assert git("log", "-1", "--format=%an <%ae>", good["commit"]) == "Test <test@example.com>"
        # the checks print the line naming the candidate's commit; the pass names the candidate, and the board its commit
        line = gate("test", good["candidate"], "verifier").splitlines()[-1]
        assert line == "VERIFIED %s %s" % (good["candidate"], good["commit"]) and len(good["commit"]) == 40
        post("verdict", "verifier", text=passing(line))
        passed = json.loads(post("show", "--post=%d" % (len(Path(board, "board.jsonl").read_text().splitlines())), "--json"))
        assert (passed["outcome"], passed["candidate"], passed["digest"]) == ("pass", good["candidate"], good["commit"]), passed
        assert passed["text"].startswith("@coordinator VERIFIED %s %s" % (good["candidate"], good["commit"])), passed
        git("switch", "-c", "same-head")
        gate("accept", good["candidate"], ok=False)
        assert git("rev-parse", "HEAD") == base
        git("switch", "main")
        (project / "unrelated").write_text("keep me")
        gate("accept", good["candidate"], ok=False)
        assert (project / "unrelated").read_text() == "keep me"
        assert git("rev-parse", "HEAD") == base
        (project / "unrelated").unlink()
        # a folder whose name merely ends in ".swarm" is the user's own: acceptance refuses before it moves anything
        lookalike = project / "docs" / "archive .swarm"
        lookalike.mkdir(parents=True)
        (lookalike / "note").write_text("mine")
        gate("accept", good["candidate"], ok=False)
        assert git("rev-parse", "HEAD") == base and (lookalike / "note").read_text() == "mine"
        (lookalike / "note").unlink()
        lookalike.rmdir()
        (project / "docs").rmdir()
        # so is a .swarm folder that is not the project's own: an untracked file in it is a pending change
        foreign = project / "docs" / ".swarm" / "note"
        foreign.parent.mkdir(parents=True)
        foreign.write_text("mine")
        gate("accept", good["candidate"], ok=False)
        assert git("rev-parse", "HEAD") == base and foreign.read_text() == "mine"
        foreign.unlink()
        foreign.parent.rmdir()
        (project / "docs").rmdir()
        gate("accept", good["candidate"])
        gate("accept", good["candidate"])
        assert git("rev-parse", "HEAD") == good["commit"]
        # a retest that cannot run (the candidate's checkout is gone) leaves the record of the pass alone
        gate("test", good["candidate"], "verifier", ok=False)
        gate("accept", good["candidate"])
        # an accepted pass is still rechecked when its line is posted
        post("verdict", "verifier", text=passing(line))
        (project / "left").write_text("9")
        assert "void" in subprocess.run([sys.executable, SCRIPTS / "board.py", board, "verdict", "verifier"],
                                        input=passing(line), capture_output=True, text=True).stderr
        git("checkout", "--", "left")
        post("verdict", "verifier", text=passing(line))

        # a .swarm folder that is not the project's own is source: it is fingerprinted and blocks acceptance
        fixture = project / "fixtures" / ".swarm" / "sample"
        fixture.parent.mkdir(parents=True)
        fixture.write_text("fixture")
        gate("accept", good["candidate"], ok=False)
        fixture.unlink()
        fixture.parent.rmdir()
        fixture.parent.parent.rmdir()
        gate("accept", good["candidate"])

    def test_a_project_in_a_folder_of_the_repository(self):
        project, _, git, _, _, commit_change = self._project()
        package = project / "package"
        nested_run = run(sys.executable, SCRIPTS / "board.py", package / ".swarm" / "demo", "init", "Nested project", "detached_checks=off")
        nested_change = commit_change("nested-work", "package/flag", "yes", "main")
        git("switch", "main")
        run(sys.executable, SCRIPTS / "board.py", nested_run, "member", "worker")
        run(sys.executable, SCRIPTS / "board.py", nested_run, "member", "verifier", "role=verifier")
        run(sys.executable, SCRIPTS / "board.py", nested_run, "ready", "worker", nested_change, text="flag changed")
        nested_gate = [sys.executable, SCRIPTS / "verify.py", nested_run, package]
        nested = json.loads(run(*nested_gate, "prepare", "isolated", "--check", 'test "$(cat flag)" = yes'))
        assert Path(nested["path"]).name == "package"
        line = run(*nested_gate, "test", nested["candidate"], "verifier").splitlines()[-1]
        run(sys.executable, SCRIPTS / "board.py", nested_run, "verdict", "verifier", text=passing(line))
        run(*nested_gate, "accept", nested["candidate"])
        assert (package / "flag").read_text() == "yes"

    def test_shared_candidates_are_the_folder_as_it_stands(self):
        project, board, _, post, gate, _ = self._project()
        check = self.CHECK
        post("ready", "left", text="left is ready in shared workspace")
        post("ready", "right", text="right is ready in shared workspace")
        (project / "new-input").write_text("before")
        shared = json.loads(gate("prepare", "shared", "--check", check))
        gate("test", shared["candidate"], "verifier")
        (project / "new-input").write_text("after")
        gate("accept", shared["candidate"], ok=False)
        shared = json.loads(gate("prepare", "shared", "--check", check))
        # a shared candidate has no commit: its line names the source digest
        line = gate("test", shared["candidate"], "verifier").splitlines()[-1]
        (project / "new-input").write_text("changed after the pass")  # the pass no longer describes the sources
        assert "void" in subprocess.run([sys.executable, SCRIPTS / "board.py", board, "verdict", "verifier"],
                                        input=passing(line), capture_output=True, text=True).stderr
        (project / "new-input").write_text("after")
        post("verdict", "verifier", text=passing(line))
        post("revise", "left", "another pass")
        assert "[stale]" in post("attention")  # a change reported after VERIFIED is flagged with the VERIFIED post
        gate("accept", shared["candidate"], ok=False)
        post("ready", "left", text="ready again")
        mutating = json.loads(gate("prepare", "shared", "--check", "echo changed > new-input"))
        gate("test", mutating["candidate"], "verifier", ok=False)
        gate("accept", mutating["candidate"], ok=False)

        post("member", "investigator", "profile=investigator", "writes=0", "paths=any.txt")
        finding = post("ready", "investigator", text="The combined behavior is understood.").split()[1].lstrip("#")
        gate("prepare", "shared", "--check", check, ok=False)
        post("confirm", "investigator", finding)
        reviewed = json.loads(gate("prepare", "shared", "--check", check))
        line = gate("test", reviewed["candidate"], "verifier").splitlines()[-1]
        post("verdict", "verifier", text=passing(line))
        # a consultant asked mid-verification neither blocks nor voids the candidate
        post("member", "advisor", "profile=architect", "writes=0", "consult=1")
        gate("accept", reviewed["candidate"])
        gate("prepare", "shared", "--check", "  ", ok=False)
        # A separate verification process owns the checkout while testing or accepting it.
        with (project / ".git" / ".verification.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            gate("prepare", "shared", "--check", check, ok=False)
            gate("accept", reviewed["candidate"], ok=False)
        # Board commands can run while the checks do. A reviewer retired mid-check cannot supply a pass.
        retire = shlex.join([sys.executable, str(SCRIPTS / "board.py"), board, "member", "verifier", "killed=1"])
        retired = json.loads(gate("prepare", "shared", "--check", retire))
        gate("test", retired["candidate"], "verifier", ok=False)
        gate("accept", retired["candidate"], ok=False)

    def test_a_project_whose_own_ignore_file_keeps_run_data_can_be_verified(self):
        project = self._folder()
        git = engine.repository(project, {"value": "0"})
        (project / ".swarm").mkdir()
        (project / ".swarm" / ".gitignore").write_text("# the project's own notes\n")
        started = subprocess.run([sys.executable, SCRIPTS / "board.py", project / ".swarm" / "demo", "init", "Kept", "detached_checks=off"],
                                 capture_output=True, text=True)
        board = started.stdout.strip()
        assert "does not ignore everything" in started.stderr
        assert (project / ".swarm" / ".gitignore").read_text() == "# the project's own notes\n"
        for args in (("member", "w"), ("member", "verifier", "role=verifier")):
            run(sys.executable, SCRIPTS / "board.py", board, *args)
        gate = [sys.executable, SCRIPTS / "verify.py", board, project]
        for mode in ("shared", "isolated"):
            git("switch", "-C", "work", "main")
            (project / "value").write_text(mode)
            git("commit", "-am", "Change value")
            change = git("rev-parse", "HEAD")
            if mode == "isolated":
                git("switch", "main")
            run(sys.executable, SCRIPTS / "board.py", board, "ready", "w", *([change] if mode == "isolated" else []), text="done")
            candidate = json.loads(run(*gate, "prepare", mode, "--check", "test -s value"))
            line = run(*gate, "test", candidate["candidate"], "verifier").splitlines()[-1]
            run(sys.executable, SCRIPTS / "board.py", board, "verdict", "verifier", text=passing(line))
            run(*gate, "accept", candidate["candidate"])
            git("switch", "main")
            git("merge", "--ff-only", "work")

    def test_a_project_without_git(self):
        project = self._folder()
        (project / "input").write_text("data")
        board = run(sys.executable, SCRIPTS / "board.py", project / ".swarm" / "demo", "init", "No Git", "detached_checks=off")
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, project]
        run(*post, "member", "worker")
        run(*post, "member", "verifier", "role=verifier")
        run(*post, "ready", "worker", text="done")
        env = dict(os.environ, PATH="")
        candidate = json.loads(run(*gate, "prepare", "shared", "--check", "test -s input", env=env))
        line = run(*gate, "test", candidate["candidate"], "verifier", env=env).splitlines()[-1]
        run(*post, "verdict", "verifier", text=passing(line), env=env)
        run(*gate, "accept", candidate["candidate"], env=env)
        # A run with nothing a command could test says so. An empty list it did not ask for is still refused.
        run(*gate, "prepare", "shared", ok=False)
        run(*gate, "prepare", "shared", "--check", "true", "--no-checks", ok=False)
        assert "only writers are designers" in subprocess.run([*gate, "prepare", "shared", "--no-checks"], capture_output=True, text=True, env=env).stderr
        run(*post, "member", "worker", "profile=designer")
        run(*gate, "prepare", "shared", "--no-checks", env=env, ok=False)
        run(*post, "ready", "worker", text="design checked")
        bare = json.loads(run(*gate, "prepare", "shared", "--no-checks", env=env))
        assert run(*gate, "test", bare["candidate"], "verifier", env=env) == "VERIFIED %s %s" % (bare["candidate"], bare["digest"])
        run(*post, "verdict", "verifier", text=passing("VERIFIED %s %s" % (bare["candidate"], bare["digest"])), env=env)
        record = Path(board) / "verification.json"
        passed = record.read_text()
        record.write_text(json.dumps(dict(json.loads(passed), no_checks=False)))
        run(*gate, "accept", bare["candidate"], ok=False, env=env)
        record.write_text(passed)
        run(*gate, "accept", bare["candidate"], env=env)

    def test_a_submodule_that_is_not_checked_out_is_its_recorded_commit(self):
        # As in a fresh worktree. A Git failure other than "not a repository" is an error, never a silent fall back to
        # hashing every file.
        repo = self._folder()
        git = engine.repository(repo, {"file": "1"})
        head = git("rev-parse", "HEAD")
        git("update-index", "--add", "--cacheinfo", "160000,%s,vendor/lib" % head)
        (repo / "vendor" / "lib").mkdir(parents=True)
        first = verify.source_digest(repo)
        git("update-index", "--cacheinfo", "160000,%s,vendor/lib" % ("1" * 40))
        assert verify.source_digest(repo) != first  # the recorded commit is part of the fingerprint

        real = verify.git
        try:
            verify.git = lambda *a, **k: (_ for _ in ()).throw(ValueError("fatal: detected dubious ownership in repository"))
            try:
                verify.source_digest(repo)
                raise AssertionError("a Git failure was treated as no repository")
            except ValueError as error:
                assert "dubious ownership" in str(error)
            verify.git = lambda *a, **k: (_ for _ in ()).throw(ValueError("fatal: not a git repository"))
            assert verify.toplevel(repo) is None
        finally:
            verify.git = real

        # a tracked file replaced by a folder is a folder, not a submodule named by the old blob
        (repo / "file").unlink()
        (repo / "file").mkdir()
        empty = verify.source_digest(repo)
        git("update-index", "--cacheinfo", "100644,%s,file" % run("git", "hash-object", "-w", "--stdin", cwd=repo, text="2"))
        assert verify.source_digest(repo) == empty
        (repo / "file" / "inner").write_text("1")
        assert verify.source_digest(repo) != empty

    def test_a_checked_out_submodule_and_an_absent_one_fingerprint_alike(self):
        # The integration worktree has it absent, the user's checkout has it clean at the recorded commit: unlike, and no
        # isolated candidate could ever be accepted.
        library, project = self._folder(), self._folder()
        engine.repository(library, {"value": "0"})
        git = engine.repository(project, {"value": "0"})
        git("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
        git("commit", "-m", "Add the library")
        board = [sys.executable, SCRIPTS / "board.py", run(sys.executable, SCRIPTS / "board.py", project / ".swarm" / "demo", "init", "Submodule", "detached_checks=off")]
        gate = [sys.executable, SCRIPTS / "verify.py", board[2], project]
        run(*board, "member", "w")
        run(*board, "member", "verifier", "role=verifier")
        git("switch", "-c", "work")
        (project / "value").write_text("1")
        git("commit", "-am", "Change value")
        change = git("rev-parse", "HEAD")
        git("switch", "main")
        run(*board, "ready", "w", change, text="done")
        superseded = json.loads(run(*gate, "prepare", "isolated", "--check", "test -s value"))
        candidate = json.loads(run(*gate, "prepare", "isolated", "--check", "test -s value"))
        # the candidate it replaced leaves no checkout behind, in the run folder or in Git's list
        assert not Path(superseded["path"]).exists() and Path(candidate["path"]).exists()
        assert superseded["candidate"] not in git("worktree", "list")
        line = run(*gate, "test", candidate["candidate"], "verifier").splitlines()[-1]
        run(*board, "verdict", "verifier", text=passing(line))
        (project / "vendor" / "lib" / "stray").write_text("local edit")  # a dirty submodule is still a difference
        dirty = verify.source_digest(project)
        run(*gate, "accept", candidate["candidate"], ok=False)
        (project / "vendor" / "lib" / "stray").unlink()
        assert verify.source_digest(project) != dirty
        run(*gate, "accept", candidate["candidate"])
        assert git("rev-parse", "HEAD") == candidate["commit"]
        assert json.loads((Path(board[2]) / "members.json").read_text())["accepted_seq"] == 2  # failed cycles count from here

        # prune removes an integration checkout no candidate needs, and nothing else in a run folder
        swarm = [sys.executable, SCRIPTS / "board.py", project / ".swarm", "prune"]
        left, own = Path(board[2]) / "integration-left", Path(board[2]) / "worker-tree"
        for tree in (left, own):
            git("worktree", "add", "--detach", str(tree), "HEAD")
        assert "would remove worktree %s" % left in run(*swarm, "--dry-run") and left.exists()
        done = run(*swarm)
        assert "remove worktree %s" % left in done and "remove 1 worktree(s) and archive 0 run(s)" in done
        assert not left.exists() and own.exists() and "integration-left" not in git("worktree", "list")


class VerifyRegressions(Folders):
    """Focused regression tests for verify.py fixes."""

    def test_a_held_board_lock_is_waited_for_a_limited_time_and_its_holder_named(self):
        proj, _ = self._repo()
        board, _, gate = team(proj, "Busy")
        record = Path(board) / ".lock.holder"
        # A second process, which lets go at the end of the block or by itself: without the limit the command waits for it and then goes through.
        program = ("import select, sys; sys.path.insert(0, %r); import verify\n"
                   "with verify.board_lock(verify.Path(sys.argv[1])):\n"
                   "    print('held', flush=True); select.select([sys.stdin], [], [], 20)\n" % str(SCRIPTS))
        with subprocess.Popen([sys.executable, "-B", "-c", program, str(board), "slow"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as holder:
            assert holder.stdout is not None
            assert holder.stdout.readline() == "held\n"
            held = json.loads(record.read_text())
            assert sorted(held) == ["command", "pid", "started"], held
            assert held["pid"] == holder.pid, held
            assert held["command"].endswith(" slow"), held
            assert abs(time.time() - held["started"]) < 60, held
            with mock.patch.object(verify, "BOARD_WAIT", 0.3):
                with self.assertRaises(ValueError) as refused, verify.board_lock(Path(board)):
                    pass
                assert str(refused.exception).startswith("The board is busy: "), refused.exception
                assert "process %d (%s)" % (holder.pid, held["command"]) in str(refused.exception), refused.exception
                assert str(Path(board) / ".lock") in str(refused.exception), refused.exception
                assert record.is_file(), "a refused command leaves the holder's record"
                with mock.patch.object(sys, "argv", [engine.VERIFY, *map(str, gate[2:]), "accept", "none"]):
                    with self.assertRaisesRegex(SystemExit, "^The board is busy: process %d " % holder.pid):
                        verify.main()
                for text in ("", "[]", '{"pid": "x"}'):  # cut short, or no such record: refused all the same
                    record.write_text(text)
                    with self.assertRaisesRegex(ValueError, "^The board is busy: a process that left no record"), verify.board_lock(Path(board)):
                        pass
        assert not record.exists(), "removed as the lock is let go"
        with verify.board_lock(Path(board)):
            assert json.loads(record.read_text())["pid"] == os.getpid()
        assert not record.exists()
        self.assertEqual(verify.BOARD_WAIT, 30)

    def test_no_test_reaches_the_repository_an_inherited_git_dir_names(self):
        outside, outside_git = self._repo()
        before = outside_git("config", "--local", "--list")
        for module in ("test_verify", "test_board"):
            inside = self._folder()
            program = ("import subprocess, sys, %s\n"
                       "for args in (['init', '-q'], ['config', 'user.name', 'leaked']):\n"
                       "    subprocess.run(['git', '-C', sys.argv[1], *args], check=True)\n" % module)
            subprocess.run([sys.executable, "-B", "-c", program, str(inside)], check=True, capture_output=True,
                           cwd=Path(__file__).parent, env={**NO_GIT_ENV, "GIT_DIR": str(outside / ".git")})
            assert outside_git("config", "--local", "--list") == before, module
            assert (inside / ".git").is_dir(), module

    def test_git_strips_inherited_env_vars(self):
        p1, p2 = self._folder(), self._folder()
        g1 = engine.repository(p1)
        engine.repository(p2)
        (p1 / "only1.txt").write_text("1")
        g1("add", "only1.txt")
        g1("commit", "-m", "second")
        old_git_dir = os.environ.get("GIT_DIR")
        old_work_tree = os.environ.get("GIT_WORK_TREE")
        try:
            os.environ["GIT_DIR"] = str(p1 / ".git")
            os.environ["GIT_WORK_TREE"] = str(p1)
            assert verify.source_digest(p2) != verify.source_digest(p1)
        finally:
            if old_git_dir is None:
                os.environ.pop("GIT_DIR", None)
            else:
                os.environ["GIT_DIR"] = old_git_dir
            if old_work_tree is None:
                os.environ.pop("GIT_WORK_TREE", None)
            else:
                os.environ["GIT_WORK_TREE"] = old_work_tree

    def test_source_digest_uninit_submodule_and_fake_git_and_nongit(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t_main, tempfile.TemporaryDirectory() as t_ng:
            sub, proj, ng = Path(t_sub).resolve(), Path(t_main).resolve(), Path(t_ng).resolve()
            engine.repository(sub)
            gp = engine.repository(proj)
            subprocess.run(["git", "-C", str(proj), "-c", "protocol.file.allow=always", "submodule", "add", str(sub), "vendor/lib"],
                           check=True, capture_output=True)
            gp("commit", "-m", "add sub")
            gp("submodule", "deinit", "-f", "vendor/lib")
            before = verify.source_digest(proj)
            (proj / "vendor" / "lib" / "evil.txt").write_text("sneaky")
            assert verify.source_digest(proj) != before
            (proj / "vendor" / "lib" / "evil.txt").unlink()
            assert verify.source_digest(proj) == before
            # Empty/fake .git dir must not cause RecursionError
            fake_dir = proj / "fake"
            (fake_dir / ".git").mkdir(parents=True)
            (fake_dir / "a.txt").write_text("hi")
            assert verify.source_digest(proj)
            # Non-git os.walk prunes .swarm and .git
            (ng / "src.txt").write_text("ok")
            d1 = verify.source_digest(ng)
            (ng / ".swarm" / "run").mkdir(parents=True)
            (ng / ".swarm" / "run" / "noise").write_text("ignored")
            (ng / ".git").mkdir()
            (ng / ".git" / "noise").write_text("ignored")
            assert verify.source_digest(ng) == d1

    def test_accept_requires_verified_board_post_and_normalizes_verifier(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Verify reg")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
        line = run(*gate, "test", cand["candidate"], "@V").splitlines()[-1]
        # Without VERIFIED post on board.jsonl, accept must fail
        run(*gate, "accept", cand["candidate"], ok=False)
        run(*post, "verdict", "v", text=passing(line))
        run(*gate, "accept", cand["candidate"])

    def test_a_prepare_of_many_arguments_is_logged_whole(self):
        """Seen live: the log kept the first eight, and a run's fourth check was not in it."""
        proj, _ = self._repo()
        board, post, gate = team(proj, "Logged")
        run(*post, "ready", "w", text="done")
        typed = ["shared", *(arg for n in range(4) for arg in ("--check", "echo %d" % n)), "--check", "echo " + "x" * 200]
        run(*gate, "prepare", *typed)
        logged = [e["args"] for e in board_module.events_of(str(board)) if e.get("tool") == "verify" and e["command"] == "prepare"]
        assert logged == [[*typed[:-1], typed[-1][:160] + "…"]], logged

    def test_a_folder_named_like_an_action_is_not_logged_as_an_argument(self):
        assert verify.typed_after(["verify.py", "test/.swarm/r", "test", "test", "c1", "v"], "test") == ["c1", "v"]
        assert verify.typed_after(["verify.py", "r", "p", "accept", "c1"], "accept") == ["c1"]

    def test_every_gate_action_leaves_one_command_event_even_when_refused(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Verify events")
        run(*post, "ready", "w", text="done")
        def logged():
            lines = [json.loads(line) for line in Path(board, "events.jsonl").read_text().splitlines() if line.strip()]
            return [(e["command"], e["args"]) for e in lines if e.get("tool") == "verify"]
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        run(*post, "verdict", "v", text=passing(line))
        run(*gate, "accept", cand["candidate"])
        run(*gate, "commit", cand["candidate"], "-m", "m" * 200, ok=False)  # may refuse: still one event
        seen = logged()
        assert [c for c, _ in seen] == ["prepare", "test", "accept", "commit"], seen
        assert seen[0][1][0] == "shared", seen
        assert seen[1][1] == [cand["candidate"], "v"], seen
        assert seen[3][1][2] == "m" * 160 + "\u2026", seen
        with (proj / ".swarm" / ".verification.lock").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)  # busy: the refusal is logged all the same
            run(*gate, "accept", cand["candidate"], ok=False)
        assert [c for c, _ in logged()] == ["prepare", "test", "accept", "commit", "accept"]

    def _replaced_verifier_board(self, posted=True, blocked=False, replace=True):
        """A board whose verifier ran `test` on CANDIDATE and was then replaced by @v2: POSTED, it posted the verdict
        first; else the result is preserved and nobody has filed it. BLOCKED, it also rejected the candidate after
        passing it and retested, so the pass that stands is the retest's while the only pass post is obsolete."""
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Successor")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))["candidate"]
        line = run(*gate, "test", cand, "v").splitlines()[-1]
        if posted:
            run(*post, "verdict", "v", text=passing(line))
        if blocked:
            run(*post, "verdict", "v", text=verdict("blocked", cand, note="the retest is still needed"))
            line = run(*gate, "test", cand, "v").splitlines()[-1]
        if replace:
            run(*post, "replace", "v", "v2")
        return post, gate, cand

    def _verified_line(self, post, cand):
        """The line `verify.py test` prints for CANDIDATE, as the record has it now: a verdict's pass repeats it."""
        record = json.loads((Path(post[2]) / "verification.json").read_text())
        return "VERIFIED %s %s" % (cand, record.get("commit") or record.get("digest"))

    def _orphaned_pass_board(self):
        """A board whose verifier ran `test` on CANDIDATE and was then retired with nobody taking its place, @v2 still
        on the roster: the pass it left is preserved and unposted."""
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Orphan")
        run(*post, "member", "v2", "role=verifier")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))["candidate"]
        run(*gate, "test", cand, "v")  # passed, and the verdict never reached the board
        run(*post, "member", "v", "killed=1")  # retired with no successor
        return post, gate, cand

    def test_a_successor_files_a_pass_preserved_from_the_verifier_it_replaced(self):
        """The checks passed, their verifier was replaced before it posted the verdict, and `accept` wants that post: a
        result nobody may file leaves the candidate unacceptable for good, so the successor carries it to its verdict."""
        post, gate, cand = self._replaced_verifier_board(posted=False)
        tested = run(*gate, "test", cand, "v2")
        assert "already passed" in tested, tested
        assert "nothing was re-run" in tested, tested
        assert "the pass becomes yours" in tested, tested
        run(*post, "verdict", "v2", text=passing(self._verified_line(post, cand)))
        assert json.loads((Path(post[2]) / "verification.json").read_text())["verified_by"] == "v2"
        run(*gate, "accept", cand)

    def test_a_rejection_obsoleted_pass_leaves_its_successor_free_to_file_the_renewed_one(self):
        """A verifier passed, rejected the candidate and passed it again on a retest, then was replaced: the only pass
        post on the board precedes the rejection, so acceptance refuses it and the successor has to file the pass that
        stands — it is not a reason to tell it nothing needs running."""
        post, gate, cand = self._replaced_verifier_board(posted=True, blocked=True)
        tested = run(*gate, "test", cand, "v2")
        assert "already passed" in tested, tested
        assert "the pass becomes yours" in tested, tested
        run(*post, "verdict", "v2", text=passing(self._verified_line(post, cand)))
        assert json.loads((Path(post[2]) / "verification.json").read_text())["verified_by"] == "v2"
        run(*gate, "accept", cand)

    def test_an_orphaned_pass_on_detached_checks_is_carried_by_a_verdict(self):
        """A candidate whose checks ran detached cannot be `test`ed, so the orphan recovery there is a verdict on its
        green checks: the board takes it and acceptance lands, rather than sending the verifier to a command that
        refuses."""
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Detached")
        run(*post, "member", "v2", "role=verifier")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))["candidate"]
        # Its checks ran detached and ended green for it, and the verifier that passed it never got its verdict posted.
        record = json.loads((board / "verification.json").read_text())
        record["check"] = {"state": "green", "token": os.urandom(16).hex(), "digest": record["digest"],
                           "exact": record.get("exact"), "results": [], "reason": None}
        record["verified_by"], record["verifier_active"] = "v", True
        (board / "verification.json").write_text(json.dumps(record))
        run(*post, "member", "v", "killed=1")  # retired with no successor
        run(*post, "verdict", "v2", text=passing("VERIFIED %s %s" % (cand, record["digest"])))
        assert json.loads((board / "verification.json").read_text())["verified_by"] == "v2"
        run(*gate, "accept", cand)

    def test_an_orphaned_pass_is_no_verdict_a_verifier_can_post(self):
        """With nobody left to post the orphaned pass, another verifier files it only by running the checks: a verdict
        alone is refused, so a pass is never taken for a result that verifier did not run."""
        post, gate, cand = self._orphaned_pass_board()
        run(*post, "verdict", "v2", text=passing(self._verified_line(post, cand)), ok=False)
        assert json.loads((Path(post[2]) / "verification.json").read_text())["verified_by"] == "v", "a verdict alone took it"

    def test_only_the_end_of_a_replacement_chain_claims_the_pass(self):
        """A v -> v2 -> v3 chain: the pass belongs to the end of it, so a retirement in the middle does not hand it to
        a verifier that is itself gone."""
        post, gate, cand = self._replaced_verifier_board(posted=False)
        run(*post, "replace", "v2", "v3")
        carried = run(*gate, "test", cand, "v3")
        assert "already passed" in carried, carried
        assert "the pass becomes yours" in carried, carried
        run(*post, "verdict", "v3", text=passing(self._verified_line(post, cand)))
        assert json.loads((Path(post[2]) / "verification.json").read_text())["verified_by"] == "v3"
        run(*gate, "accept", cand)

    def test_a_pass_whose_verifier_left_with_no_successor_is_renewed_by_another(self):
        """A verifier passed without posting its verdict and then left the roster with nobody taking its place: no
        verdict acceptance would take can be posted at all, so another active verifier runs the checks and the pass it
        records is the one acceptance reads."""
        post, gate, cand = self._orphaned_pass_board()
        tested = run(*gate, "test", cand, "v2")
        assert "already passed" not in tested, tested
        assert tested.splitlines()[-1].startswith("VERIFIED %s " % cand), tested
        run(*post, "verdict", "v2", text=passing(tested.splitlines()[-1]))
        run(*gate, "accept", cand)

    def test_an_active_successor_keeps_the_pass_from_an_unrelated_verifier(self):
        """The renewal above is for a pass nobody can file: while a successor the pass names is still on the roster,
        another verifier is told nothing needs running, as it was."""
        post, gate, cand = self._replaced_verifier_board(posted=False)
        run(*post, "member", "v3", "role=verifier")
        tested = run(*gate, "test", cand, "v3")
        assert "already passed" in tested, tested
        assert "Nothing was run" in tested, tested

    def test_an_heir_that_carries_a_pass_is_bound_to_the_candidate_it_carries(self):
        """The candidate comes with the pass: the heir's later verdict that names none answers the candidate it carries,
        not the one on the table by then, so a pass another verifier gave that candidate survives it."""
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Heir")
        run(*post, "member", "v3", "role=verifier")
        run(*post, "ready", "w", text="done")
        a = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))["candidate"]
        run(*gate, "test", a, "v")  # passed, and the verdict never reached the board
        run(*post, "replace", "v", "v2")  # v2 inherits the pass, and is told so
        tested = run(*gate, "test", a, "v2")
        assert "the pass becomes yours" in tested, tested
        run(*post, "ready", "w", text="done again")
        b = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))["candidate"]
        assert b != a, (a, b)
        run(*gate, "test", b, "v3")  # b passed, and its verdict has not been posted either
        run(*post, "verdict", "v2", text=verdict("blocked", note="something I never tested"))
        record = json.loads((board / "verification.json").read_text())
        assert record["candidate"] == b, record
        assert record["verified_by"] == "v3", "another candidate's pass was withdrawn"

    def test_an_heir_whose_verdict_files_a_pass_over_a_changed_checkout_is_refused(self):
        """The verdict route asks what the renewal asks: a pass whose isolated checkout filled its submodule in after it
        was written is void, so the heir's passing verdict cannot claim it and acceptance never takes it."""
        _, proj, g = self._with_library()
        board, post, gate = team(proj, "Moved")
        g("switch", "-c", "work")
        (proj / "value").write_text("1")
        g("add", "value")
        g("commit", "-m", "change")
        rev = g("rev-parse", "HEAD")
        g("switch", "main")
        g("submodule", "deinit", "-f", "vendor/lib")
        run(*post, "ready", "w", rev, text="done")
        prepared = json.loads(run(*gate, "prepare", "isolated", "--check", "test -s value"))
        cand = prepared["candidate"]
        line = run(*gate, "test", cand, "v").splitlines()[-1]  # passed, and the verdict never posted
        subprocess.run(["git", "-C", prepared["path"], "-c", "protocol.file.allow=always", "submodule", "update",
                        "--init", "vendor/lib"], check=True,
                       capture_output=True)  # its exact checkout moves under the record
        run(*post, "replace", "v", "v2")
        failed = subprocess.run([*post, *engine.asking(["verdict", "v2"])], input=passing(line), text=True,
                                capture_output=True)
        assert failed.returncode != 0, failed.stdout
        assert "that pass is void" in failed.stderr, failed.stderr
        assert "checkout changed since it was prepared" in failed.stderr, failed.stderr
        assert json.loads((board / "verification.json").read_text())["verified_by"] == "v", "the heir took the pass"

    def test_an_heir_does_not_carry_a_pass_over_a_checkout_that_changed(self):
        """`accept` re-reads the candidate's files, so a pass carried over a checkout that changed since the record was
        written (an isolated submodule filled in, say) would be refused there: the heir is sent to re-run, not to post."""
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Changed")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))["candidate"]
        run(*gate, "test", cand, "v")  # passed, and the verdict never reached the board
        record = json.loads((board / "verification.json").read_text())
        record["exact"] = "0" * 64  # the checkout no longer holds what the pass was written from
        (board / "verification.json").write_text(json.dumps(record))
        run(*post, "replace", "v", "v2")
        failed = subprocess.run([*gate, "test", cand, "v2"], text=True, capture_output=True)
        assert failed.returncode != 0, failed.stdout
        assert "the candidate's checkout changed since it was prepared" in failed.stderr, failed.stderr
        assert "the pass becomes yours" not in failed.stdout, failed.stdout
        assert json.loads((board / "verification.json").read_text())["verified_by"] == "v"

    def test_a_pass_still_stands_for_the_verifier_that_was_replaced_after_giving_it(self):
        """0.8.0: the pass records that its verifier was active when it gave it, so replacing that verifier afterwards
        voids nothing: the successor's `test` declines, and `accept` takes the retired verifier's pass."""
        post, gate, cand = self._replaced_verifier_board()
        tested = run(*gate, "test", cand, "v2")
        assert "already passed: @v verified it" in tested, tested
        assert "Nothing was run" in tested, tested
        run(*gate, "accept", cand)

    def test_a_worker_registered_after_prepare_holds_up_neither_accept_nor_commit(self):
        proj, g = self._repo()
        board, post, gate = team(proj, "Late")
        run(*post, "ready", "w", text="done")
        (proj / "file.txt").write_text("v2")
        cand = passed(post, gate, "true")
        # Seen live: a worker for follow-up work, registered after the pass, refused both with "waiting for READY".
        run(*post, "member", "late")
        run(*gate, "accept", cand)
        run(*post, "member", "late-2")
        assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
        assert g("show", "HEAD:file.txt") == "v2"
        # A worker the candidate holds still counts: new work from it voids the pass.
        run(*post, "revise", "w", "one more thing")
        refused = attempt(*gate, "accept", cand)
        assert refused.returncode != 0 and "@w" in refused.stderr and "@late" not in refused.stderr, refused.stderr

    def test_a_plan_whose_check_writes_into_the_folder_is_refused_and_a_brief_measurement_is_taken_again(self):
        proj, _ = self._repo()
        board, _, gate = started(proj, "Wrote")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        # Found 2026-12-10: a plan-time check left a build file, the candidate's checks then saw nothing new, and
        # the shared commit landed the file in the user's history.
        # New files alone are moved out, as a candidate's are; one beside a tracked change that stays is refused.
        (proj / "seed.txt").write_text("one\n")
        subprocess.run(["git", "-C", str(proj), "add", "seed.txt"], check=True, env=NO_GIT_ENV)
        subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m", "seed"], check=True, env=NO_GIT_ENV)
        writes = ["prepare", "shared", "--check", "unit:echo built > junk.txt; echo two >> seed.txt", "--when-ready"]
        refused = attempt(*gate, *writes)
        assert refused.returncode != 0, refused.stdout
        assert "the plan is not recorded: `echo built > junk.txt; echo two >> seed.txt` wrote into the project folder" in refused.stderr, refused.stderr
        assert "No plan is recorded" in refused.stderr, refused.stderr
        assert not (board / "verification-plan.json").exists()
        assert (proj / "seed.txt").read_text() == "one\ntwo\n"  # never undone: someone may have edited the folder meanwhile
        # asked again with the file still there it is not measured (the folder differs), and still refused
        again = attempt(*gate, *writes)
        assert again.returncode != 0, again.stdout
        assert not (board / "verification-plan.json").exists()
        subprocess.run(["git", "-C", str(proj), "checkout", "--", "seed.txt"], check=True, env=NO_GIT_ENV)
        # a check skipped because one before it edited the folder is measured again once the folder is clean
        refused = subprocess.run([*gate, "prepare", "shared", "--quick-check", "echo x > junk.txt", "--quick-check",
                                  "true", "--when-ready"], capture_output=True, text=True)
        assert "START CHECK not run: `true`" in refused.stdout, "the folder was edited before it: " + refused.stdout
        assert not (proj / "junk.txt").exists(), refused.stdout
        said = run(*gate, "prepare", "shared", "--quick-check", "true", "--when-ready")
        assert "START CHECK passes: `true`" in said, "a skip for an edited folder was reused: " + said
        run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
        assert (board / "verification-plan.json").exists()
        # one that changes a tracked file is refused the same way, and told that ignoring a path does not help it
        (proj / "lock.txt").write_text("one\n")
        subprocess.run(["git", "-C", str(proj), "add", "lock.txt"], check=True, env=NO_GIT_ENV)
        subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m", "lock"], check=True, env=NO_GIT_ENV)
        locked = attempt(*gate, "prepare", "shared", "--check", "unit:echo two >> lock.txt", "--when-ready")
        assert locked.returncode != 0, locked.stdout
        # Nobody unattended can undo that (the guard refuses `git checkout`): what they can do leads.
        first = locked.stderr.partition("The earlier plan still stands. ")[2]
        assert first.startswith("A check that changes files Git tracks cannot be planned: run this command again without it, "
                                "and tell the user that it was left out and that lock.txt is theirs to put back"), locked.stderr
        assert "list the path in .git/info/exclude" not in locked.stderr, "no path to ignore helps here: " + locked.stderr
        assert "The earlier plan still stands" in locked.stderr, locked.stderr
        assert json.loads((board / "verification-plan.json").read_text()) == ["shared", "--check=unit:true"]
        subprocess.run(["git", "-C", str(proj), "checkout", "--", "lock.txt"], check=True, env=NO_GIT_ENV)
        # a check that failed at one plan and was put right reads as passing at the next: its entry is `brief`,
        # no base for a comparison, so it is measured again (kept, it said START CHECK FAILS for good)
        with (proj / ".git" / "info" / "exclude").open("a") as f:
            f.write("ready.flag\n")
        needs = "test -f ready.flag"
        said = run(*gate, "prepare", "shared", "--check", "unit:" + needs, "--when-ready")
        assert "START CHECK FAILS: `%s`" % needs in said, said
        (proj / "ready.flag").write_text("")
        said = run(*gate, "prepare", "shared", "--check", "unit:" + needs, "--when-ready")
        assert "START CHECK passes: `%s`" % needs in said, said
        # the start record says which commands the starting commit could run (the work's failure, when the
        # candidate took one's file away: DetachedChecks)
        record = json.loads((board / "start-checks.json").read_text())
        assert needs in verify.started_runnable(board, {"base": record["head"], "mode": "shared"}, proj), record
        assert verify.started_runnable(board, {"base": "0" * 40, "mode": "shared"}, proj) == set()
        # an isolated candidate's checkout lacks what the user's folder has installed: nothing is concluded there
        assert verify.started_runnable(board, {"base": record["head"], "mode": "isolated"}, proj) == set()
        # runnable at the start alone is no cause: a command that names no file of the project stays the environment's
        results = [{"command": needs, "reason": "cannot-run"}, {"command": "other", "reason": "cannot-run"}]
        verify.removed_by_change(results, {needs}, {"base": record["head"], "mode": "shared", "path": str(proj)})
        assert results[0]["reason"] == "cannot-run", "%s names no file of the project: %s" % (needs, results[0])
        assert results[1]["reason"] == "cannot-run", "other was not runnable at the start: %s" % results[1]

    def test_a_check_not_measured_in_an_edited_folder_is_tried_for_tracked_changes_in_a_checkout_of_the_start(self):
        """Such a plan was recorded, and each of its candidates ended dirty: an edit of the user's hid what the check does."""
        for name, edit in (("tracked", "seed.txt"), ("untracked", "mine.txt")):
            with self.subTest(name):
                proj = self._folder()
                g = engine.repository(proj, {"seed.txt": "one\n"})
                board, post, gate = started(proj, "Edited")
                run(*post, "member", "w")
                (proj / edit).write_text("the user's\n")
                plan = lambda *checks: attempt(*gate, "prepare", "shared", *checks, "--when-ready")
                for flag in ("--check=unit:echo two >> seed.txt", "--quick-check=echo two >> seed.txt"):
                    refused = plan(flag)
                    assert "START CHECK not run: `echo two >> seed.txt`: the folder already differs from its commit in %s" % edit in refused.stdout, refused
                    assert refused.returncode != 0, refused
                    assert "`echo two >> seed.txt` changes files Git tracks (seed.txt)" in refused.stderr, refused
                    assert "run this command again without it, and tell the user it was left out" in refused.stderr, refused
                    assert not (board / "verification-plan.json").exists(), refused
                    assert (proj / edit).read_text() == "the user's\n"
                assert len(g("worktree", "list").splitlines()) == 1, "the checkout made for it is still there"
                # New files are moved out of a shared candidate's checkout, and one that fails there may miss a tool.
                recorded = plan("--check=unit:echo built > junk.txt", "--check=unit:false", "--quick-check=true")
                assert recorded.returncode == 0, recorded
                assert not (proj / "junk.txt").exists()
                assert not verify.started_failing(board, {"mode": "shared", "base": None}, proj), "no base for a comparison"
                (proj / "seed.txt").write_text("one\n")
                (proj / "mine.txt").unlink(missing_ok=True)
                assert "START CHECK passes: `true`" in plan("--quick-check=true").stdout, "a clean folder is measured itself"

    def test_a_check_that_names_the_project_absolutely_is_not_tried_apart(self):
        """From a checkout of the start its path still leads to the user's own folder, and it wrote there."""
        proj, _ = self._repo()
        _, post, gate = started(proj, "Absolute")
        run(*post, "member", "w")
        (proj / "mine.txt").write_text("the user's\n")
        for form in (proj, proj.resolve()):
            with self.subTest(str(form)):
                planned = attempt(*gate, "prepare", "shared", "--check", "unit:echo over > %s/mine.txt" % form, "--when-ready")
                assert (proj / "mine.txt").read_text() == "the user's\n", planned
                assert "START CHECK not run: `echo over" in planned.stdout, planned

    def test_a_probe_is_skipped_while_a_started_writer_may_be_editing(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Edit")
        run(*post, "member", "w", "paths=src", "id=a1")
        # Seen live in the pr62 bug sweep: a 45 s probe ran while the woken @fix-dart edited its claimed test
        # file, so the probe measured the member's work and every shared prepare was refused for it.
        said = run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
        assert "START CHECK not run: `true`: %s" % verify.START_BUSY in said, said
        # The skip is no base for a comparison: once the member reports, the probe measures the folder again.
        run(*post, "ready", "w", text="done")
        again = run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
        assert "START CHECK passes: `true`" in again, "a skip for a busy folder was kept: " + again

    def test_a_woken_writer_may_be_editing_again_after_its_ready(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Woken")
        run(*post, "member", "w", "paths=src", "id=a1")
        run(*post, "ready", "w", text="done")
        # Seen in review: a note after its READY is the ordinary "fix this now", and the probe then measured the
        # member's own edit as the check's output.
        run(*post, "post", "coordinator", text="@w the parser test still fails; fix it")
        said = run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
        assert "START CHECK not run: `true`: %s" % verify.START_BUSY in said, said
        # Its own REVISE is that word too, with nothing addressed to it since.
        run(*post, "revise", "w", text="redoing the parse")
        again = run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
        assert "START CHECK not run: `true`: %s" % verify.START_BUSY in again, again
        # Its closing words end it: a member that handed back edits nothing more, so the probe measures the folder.
        run(*post, "post", "w", "--handback", text="nothing left in my scope")
        done = run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
        assert "START CHECK passes: `true`" in done, done

    def test_a_claimed_file_a_member_edits_is_never_taken_for_a_probe_output(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Claim")
        run(*post, "member", "w", "paths=src", "id=a1")
        (proj / "src").mkdir()
        (proj / "src" / "dart_test.txt").write_text("the member's own work\n")
        # A probe that never ended is recorded as pending; the folder read after it names what it holds, and the
        # member's own file is not the check's output.
        verify.write_leftovers(proj, board, {"left": {}, "pending": {str(board): ["true"]}})
        store = verify.read_leftovers(proj, board)
        verify.settle_left(store, proj, proj)
        assert "src/dart_test.txt" not in store["left"], store["left"]
        assert store["pending"] == {}, store["pending"]
        # And a shared prepare goes through: nothing a member holds is refused as a check's leftovers.
        said = run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
        assert "START CHECK not run: `true`" in said, said
        assert "src/dart_test.txt" not in said, "the member's own file was named as a check's: " + said

    def test_a_start_measurement_is_reused_only_where_it_was_taken(self):
        proj, _ = self._repo()
        with (proj / ".git" / "info" / "exclude").open("a") as f:
            f.write("local.flag\n")
        (proj / "local.flag").write_text("")  # in the user's folder, in no checkout of the commit
        board, _, gate = started(proj, "Where")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        head = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True,
                              env=NO_GIT_ENV).stdout.strip()
        flag = "test -f local.flag"
        said = run(*gate, "prepare", "isolated", "--check", "unit:true", "--gate", flag, "--when-ready", env=NO_GIT_ENV)
        assert "START CHECK FAILS: `%s`" % flag in said, "measured as a gate apart, where the flag is not: " + said
        # the same command as a shared plan's check, at the same commit: measured again where it will run
        said = run(*gate, "prepare", "shared", "--check", "unit:" + flag, "--when-ready", env=NO_GIT_ENV)
        assert "START CHECK passes: `%s`" % flag in said, "the shared plan reused the checkout's failure: " + said
        record = json.loads((board / "start-checks.json").read_text())
        assert record["checks"][flag]["where"] == "folder", "the folder's entry names its context: %s" % record
        assert record["apart"][flag]["where"] == "apart", "the gate's entry is kept beside it: %s" % record
        failing = verify.started_failing(board, {"base": head, "mode": "isolated"}, proj)
        assert failing == {flag: record["apart"][flag]["log"]}, "an isolated candidate reads the checkout's: %s" % failing
        failing = verify.started_failing(board, {"base": head, "mode": "shared"}, proj)
        assert failing == {}, "a shared candidate never reads a checkout's measurement: %s" % failing
        # a record from before contexts were kept (an old gate's failure under "checks") is trusted nowhere
        old = {"head": head, "checks": {flag: {key: value for key, value in record["apart"][flag].items() if key != "where"}}}
        (board / "start-checks.json").write_text(json.dumps(old))
        failing = verify.started_failing(board, {"base": head, "mode": "isolated"}, proj)
        assert failing == {}, "an entry with no context is no base: %s" % failing
        old["checks"][flag]["exit"] = 0
        (board / "start-checks.json").write_text(json.dumps(old))
        runnable = verify.started_runnable(board, {"base": head, "mode": "shared"}, proj)
        assert runnable == set(), "an entry with no context says nothing of the folder: %s" % runnable
        said = run(*gate, "prepare", "shared", "--quick-check", flag, "--when-ready", env=NO_GIT_ENV)
        assert "START CHECK passes: `%s`" % flag in said, "an entry with no context is measured again: " + said
        # an unchanged quick check is measured once: the next plan reads its entry
        log = Path(json.loads((board / "start-checks.json").read_text())["checks"][flag]["log"])
        log.write_text("kept")
        run(*gate, "prepare", "shared", "--quick-check", flag, "--when-ready", env=NO_GIT_ENV)
        assert log.read_text() == "kept", "the quick check ran again"

    def test_a_refused_replacement_plan_leaves_the_earlier_plan_in_place(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Keep")
        run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready", env=NO_GIT_ENV)
        kept = (board / "verification-plan.json").read_bytes()
        refused = subprocess.run([*gate, "prepare", "shared", "--check", "unit:echo built >> file.txt", "--when-ready"],
                                 capture_output=True, text=True, env=NO_GIT_ENV)
        assert refused.returncode != 0, "the writing plan was recorded: " + refused.stdout
        assert "The earlier plan still stands" in refused.stderr, "the refusal names the plan in force: " + refused.stderr
        assert (board / "verification-plan.json").exists(), "the earlier plan was removed"
        assert (board / "verification-plan.json").read_bytes() == kept, "the earlier plan was changed"
        (proj / "file.txt").write_text("v2")
        run(*post, "ready", "w", text="done")
        candidate = json.loads((board / "verification.json").read_text())
        assert candidate["checks"] == ["true"], "the READY's candidate is not the earlier plan's: %s" % candidate["checks"]

    def test_what_a_refused_plans_check_left_holds_back_every_shared_candidate_until_it_is_gone(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Left")
        run(*post, "member", "w")
        writes = "echo built > junk.txt"
        verify.event(board, "step", actor="w")  # at work: the new file may be its own, so it is not moved out
        refused = subprocess.run([*gate, "prepare", "shared", "--check", "unit:" + writes, "--when-ready"],
                                 capture_output=True, text=True, env=NO_GIT_ENV)
        assert refused.returncode != 0, "the writing plan was recorded: " + refused.stdout
        # Found in review: the next plan measures nothing in the edited folder, and nothing of it wrote.
        run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready", env=NO_GIT_ENV)
        assert (board / "verification-plan.json").exists(), "the plan without the writing check is recorded"
        (proj / "file.txt").write_text("v2")
        run(*post, "ready", "w", text="done")
        assert not (board / "verification.json").exists(), "the READY's planned candidate took the check's output"
        held = subprocess.run([*gate, "prepare", "shared", "--check", "unit:true"], capture_output=True, text=True,
                              env=NO_GIT_ENV)
        assert held.returncode != 0, "a shared candidate took the check's output as the work: " + held.stdout
        assert "junk.txt (by `%s`)" % writes in held.stderr, "the refusal names the file and its check: " + held.stderr
        assert (proj / "junk.txt").exists(), "the file was removed: it is the user's to put right"
        (proj / "junk.txt").unlink()
        made = json.loads(run(*gate, "prepare", "shared", "--check", "unit:true", env=NO_GIT_ENV))
        assert made.get("candidate"), "a clean folder is prepared again: %s" % made

    def test_a_quick_check_made_a_full_one_is_measured_again(self):
        proj, _ = self._repo()
        with (proj / ".git" / "info" / "exclude").open("a") as f:
            f.write("ready.flag\n")
        board, _, gate = started(proj, "Role")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        needs = "test -f ready.flag"
        said = run(*gate, "prepare", "shared", "--quick-check", needs, "--when-ready", env=NO_GIT_ENV)
        assert "START CHECK FAILS: `%s`" % needs in said, said
        (proj / "ready.flag").write_text("")  # the folder put right, at the same commit
        said = run(*gate, "prepare", "shared", "--check", "unit:" + needs, "--when-ready", env=NO_GIT_ENV)
        assert "START CHECK passes: `%s`" % needs in said, "the quick check's entry was read for the full one: " + said
        entry = json.loads((board / "start-checks.json").read_text())["checks"][needs]
        assert entry.get("brief") is True, "a full check's entry is brief, no base for a comparison: %s" % entry

    def test_a_quick_checks_folder_failure_is_no_base_once_it_is_an_isolated_full_check(self):
        proj, _ = self._repo()
        board, _, gate = started(proj, "Roles")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        head = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True,
                              env=NO_GIT_ENV).stdout.strip()
        isolated = {"base": head, "mode": "isolated"}
        broken = "echo old defect; exit 3"
        run(*gate, "prepare", "isolated", "--quick-check", broken, "--check", "unit:true", "--when-ready", env=NO_GIT_ENV)
        quick_log = json.loads((board / "start-checks.json").read_text())["checks"][broken]["log"]
        assert verify.started_failing(board, isolated, proj) == {broken: quick_log}, "a quick check's failure is the start's"
        # Made one of the plan's other checks: measured briefly in a checkout, and its old folder entry is gone, so
        # no reader falls back past the brief entry to evidence a full check never supplies (found in review).
        run(*gate, "prepare", "isolated", "--check", "unit:" + broken, "--when-ready", env=NO_GIT_ENV)
        record = json.loads((board / "start-checks.json").read_text())
        assert broken not in record["checks"], "the quick check's entry outlived its role: %s" % record
        assert verify.started_failing(board, isolated, proj) == {}, "a full check supplied failing-before"
        # And back: a quick check again is measured again in the folder, and its failure is the start's once more.
        run(*gate, "prepare", "isolated", "--quick-check", broken, "--check", "unit:true", "--when-ready", env=NO_GIT_ENV)
        record = json.loads((board / "start-checks.json").read_text())
        assert record["checks"][broken].get("exit") == 3, "measured again as a quick check: %s" % record
        failing = verify.started_failing(board, isolated, proj)
        assert failing == {broken: record["checks"][broken]["log"]}, "the quick check's failure is read: %s" % failing

    def test_a_plan_on_another_base_still_drops_a_folder_entry_now_measured_apart(self):
        proj, _ = self._repo()
        board, _, gate = started(proj, "Based")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        broken = "echo old defect; exit 3"
        run(*gate, "prepare", "isolated", "--quick-check", broken, "--check", "unit:true", "--when-ready", env=NO_GIT_ENV)
        assert broken in json.loads((board / "start-checks.json").read_text())["checks"], "measured in the folder"
        first = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True,
                               env=NO_GIT_ENV).stdout.strip()
        subprocess.run(["git", "-C", str(proj), "commit", "-q", "--allow-empty", "-m", "later"], check=True,
                       capture_output=True, env=NO_GIT_ENV)
        later = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True,
                               env=NO_GIT_ENV).stdout.strip()
        subprocess.run(["git", "-C", str(proj), "checkout", "-q", first], check=True, capture_output=True,
                       env=NO_GIT_ENV)
        # Found in review: a plan whose --base is not the folder's commit measures nothing and returned before
        # the folder entry of a check it now runs apart was dropped, so a gate built later still read it.
        out = run(*gate, "prepare", "isolated", "--base", later, "--check", "unit:" + broken, "--when-ready",
                  env=NO_GIT_ENV)
        assert "is not the commit the folder holds" in out, "the plan measured on another base: " + out
        record = json.loads((board / "start-checks.json").read_text())
        assert broken not in record["checks"], "the folder entry outlived its role: %s" % record

    def test_a_repeated_plan_on_the_same_commit_reports_the_same_start(self):
        proj, _ = self._repo()
        board, _, gate = started(proj, "Again")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        leaves = 'printf ready > "$SWARM_VERIFY_OUTPUT_DIR/token"'
        needs = 'test -f "$SWARM_VERIFY_OUTPUT_DIR/token"'
        plan = ["prepare", "isolated", "--quick-check", leaves, "--check", "unit:" + needs, "--when-ready"]
        first = run(*gate, *plan, env=NO_GIT_ENV)
        assert "START CHECK passes: `%s`" % needs in first, "the full check finds the quick check's output: " + first
        # Found in review: the cached quick check did not run into the new plan's output folder.
        again = run(*gate, *plan, env=NO_GIT_ENV)
        assert "START CHECK passes: `%s`" % needs in again, "a repeated plan reported another start: " + again
        # The folder edited since: the quick check cannot run again, its measurement stands, and the full check,
        # run apart without its output, is not reported as failing on the starting commit.
        (proj / "mine.txt").write_text("the user's\n")
        edited = run(*gate, *plan, env=NO_GIT_ENV)
        entry = json.loads((board / "start-checks.json").read_text())["checks"][leaves]
        assert entry.get("exit") == 0, "a skipped rerun replaced the quick check's measurement: %s" % entry
        assert "START CHECK FAILS" not in edited, "a failure without the quick check's output was reported: " + edited
        assert "START CHECK not judged: `%s`: %s" % (needs, verify.QUICK_ABSENT) in edited, "the reason is said: " + edited

    def test_an_isolated_plans_check_is_measured_apart_and_a_shared_plans_in_the_folder(self):
        proj, _ = self._repo()
        board, _, gate = started(proj, "Apart")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        report = "echo done > report.txt"
        refused = subprocess.run([*gate, "prepare", "isolated", "--check", "unit:" + report, "--when-ready"],
                                 capture_output=True, text=True, env=NO_GIT_ENV)
        assert not (proj / "report.txt").exists(), "the isolated plan's check ran in the user's folder"
        status = subprocess.run(["git", "-C", str(proj), "status", "--porcelain"], capture_output=True, text=True,
                                env=NO_GIT_ENV).stdout
        assert status == "", "the user's folder changed: " + status
        entry = json.loads((board / "start-checks.json").read_text())["apart"][report]
        assert entry["where"] == "apart", "measured apart, not in the folder: %s" % entry
        assert entry["exit"] == 0, "the check passed in the checkout: %s" % entry
        assert entry["brief"] is True, "the plan's other check is measured briefly: %s" % entry
        assert entry.get("changed") == ["report.txt"], "what it wrote there is recorded: %s" % entry
        # every candidate's checkout would end dirty for it: refused, saying the folder is untouched
        assert refused.returncode != 0, "a check every candidate ends dirty for was planned: " + refused.stdout
        assert "the project folder is untouched" in refused.stderr, refused.stderr
        assert not (board / "verification-plan.json").exists(), "a refused plan was recorded"
        assert [p.name for p in board.iterdir() if p.name.startswith("baseline-")] == [], "the checkout was left"
        # a shared plan's candidates run in the folder, and what they write there is moved out: so is the start's
        said = run(*gate, "prepare", "shared", "--check", "unit:" + report, "--when-ready")
        into = next((board / "check-output").glob("start-*-from-checkout"))
        assert "wrote new files in the folder: report.txt" in said, said
        assert str(into) in said, said
        assert (into / "report.txt").read_text() == "done\n", "nothing is lost"
        assert not (proj / "report.txt").exists(), "a commit would take the file"
        assert json.loads((board / "verification-plan.json").read_text()) == ["shared", "--check=unit:" + report]
        assert verify.read_leftovers(proj, board)["left"] == {}, "the record holds a file that is gone"
        # not while a member may have written the file: it stays, and the plan is refused as before
        verify.event(board, "step", actor="w")
        refused = attempt(*gate, "prepare", "shared", "--check", "unit:" + report, "--when-ready")
        assert refused.returncode, refused.stdout + refused.stderr
        assert "wrote into the project folder" in refused.stderr, refused.stdout + refused.stderr
        assert (proj / "report.txt").exists()

    def test_a_full_check_that_fails_at_once_on_the_starting_commit_is_named_before_any_work(self):
        proj, _ = self._repo()
        board, _, gate = started(proj, "Full")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        # Seen 2026-12-07: an integration check that could not run in a fresh checkout (a generated file was
        # missing) failed in 7 s, and was first run after every worker was done.
        broken = "echo 'error: Unable to load contents of file list' >&2; exit 65"
        said = run(*gate, "prepare", "shared", "--quick-check", "true", "--check", "unit:true", "--check", "integration:" + broken, "--when-ready")
        assert "START CHECK FAILS: `%s` exits 65 on the starting commit" % broken in said, said
        assert "put the folder right now" in said, said
        assert said.count("START CHECK passes: `true`") == 1, said  # one command, quick and full: measured once
        record = json.loads((board / "start-checks.json").read_text())
        assert record["checks"][broken]["exit"] == 65, record
        assert record["checks"][broken]["brief"] is True, record
        # a warning for the plan, never the base a candidate is compared with: the folder may be put right since
        assert verify.started_failing(board, {"base": record["head"]}, proj) == {}, record
        # one that is still running has not failed at once: it is not measured, and no candidate's failure is its
        logs = board / "checks"
        slow = verify.start_check(proj, "sleep 5", logs / "slow.log", str(logs), proj, timeout=1)
        assert slow["skipped"] == "it was still running after 1 seconds, so it did not fail at once", slow
        # the full checks share one span of time: one that leaves none is not started
        verify.FULL_START_TIMEOUT, kept = 1, verify.FULL_START_TIMEOUT
        try:
            shared = verify.start_checks(board, proj, ["sleep 3", "exit 9"], full=["sleep 3", "exit 9"])["checks"]
        finally:
            verify.FULL_START_TIMEOUT = kept
        assert "still running" in shared["sleep 3"]["skipped"], shared
        assert shared["exit 9"] == {"skipped": "the checks before it used the time a plan gives them", "brief": True,
                                    "where": "folder"}, shared
        # --no-checks plans none, so none is measured
        run(*gate, "prepare", "shared", "--no-checks", "--when-ready")

    def test_a_quick_check_runs_on_the_starting_commit_and_its_failure_there_is_named_apart(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Start")
        lint = "test ! -e file.txt || { echo 'file.txt:1: error: old defect'; exit 3; }"
        # Seen live: a format check that already failed on main cost a full cycle before anyone knew it was not the run's.
        said = run(*gate, "prepare", "shared", "--check", "true", "--quick-check", lint, "--quick-check", "true", "--when-ready")
        head = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        assert "START CHECK FAILS: `%s` exits 3 on the starting commit %s" % (lint, head[:12]) in said, said
        assert "START CHECK passes: `true`" in said, said
        assert said.count("START CHECK") == 2, said
        record = json.loads((board / "start-checks.json").read_text())
        assert record["head"] == head, record
        assert record["checks"][lint]["exit"] == 3, record
        assert record["checks"]["true"]["exit"] == 0, record
        assert "old defect" in Path(record["checks"][lint]["log"]).read_text()
        # once per commit and command: the plan recorded again reads the record
        Path(record["checks"][lint]["log"]).write_text("kept")
        run(*gate, "prepare", "shared", "--check", "true", "--quick-check", lint, "--quick-check", "true", "--when-ready")
        assert Path(record["checks"][lint]["log"]).read_text() == "kept"
        # the start sequence shares one output folder, as a candidate's checks do
        other_plan = run(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "shared", "--check", "true",
                         "--quick-check", 'printf ready > "$SWARM_VERIFY_OUTPUT_DIR/token"',
                         "--quick-check", 'test -f "$SWARM_VERIFY_OUTPUT_DIR/token"', "--when-ready")
        assert "START CHECK passes: `test -f" in other_plan, other_plan
        run(*gate, "prepare", "shared", "--check", "true", "--quick-check", lint, "--quick-check", "true", "--when-ready")
        # the quick checks run first, and the planned candidate holds them in that order
        (proj / "new.txt").write_text("work\n")
        run(*post, "ready", "w", text="done")
        candidate = json.loads((board / "verification.json").read_text())
        assert candidate["checks"] == [lint, "true"], candidate["checks"]
        tested = subprocess.run([*gate, "test", candidate["candidate"], "v"], capture_output=True, text=True)
        # it still fails the candidate, and is named as the repository's own, with the log of the start
        assert tested.returncode != 0, tested.stderr
        assert "already failing on the starting commit" in tested.stderr, tested.stderr
        assert "Failed before the run began too" in tested.stdout, tested.stdout
        assert record["checks"][lint]["log"] in tested.stdout, tested.stdout
        # a folder already edited is no starting commit: nothing is measured, and the reason is recorded
        other = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "late", "init", "Late", "detached_checks=off").strip())
        run(sys.executable, SCRIPTS / "board.py", other, "member", "w")
        said = run(sys.executable, SCRIPTS / "verify.py", other, proj, "prepare", "shared", "--quick-check", "true", "--when-ready")
        assert "START CHECK not run: `true`: the folder already differs from its commit in new.txt" in said, said
        # a plan on a base the folder does not hold measures nothing, and says why
        base = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        (proj / "new.txt").unlink()
        subprocess.run(["git", "-C", str(proj), "commit", "-q", "--allow-empty", "-m", "moved on"], check=True)
        kept = (other / "start-checks.json").read_text()
        said = run(sys.executable, SCRIPTS / "verify.py", other, proj, "prepare", "isolated", "--base", base, "--quick-check", "true", "--when-ready")
        assert "START CHECK not run: `true`: the plan's --base %s is not the commit the folder holds" % base in said, said
        assert (other / "start-checks.json").read_text() == kept  # nothing is recorded under that base
        # a project with no commit yet has no start: nothing runs, nothing fails
        bare = proj / "bare"
        bare.mkdir()
        subprocess.run(["git", "-C", str(bare), "init", "-q"], check=True)
        fresh = Path(run(sys.executable, SCRIPTS / "board.py", bare / ".swarm" / "fresh", "init", "Fresh", "detached_checks=off").strip())
        run(sys.executable, SCRIPTS / "board.py", fresh, "member", "w")
        said = run(sys.executable, SCRIPTS / "verify.py", fresh, bare, "prepare", "shared", "--quick-check", "true", "--when-ready")
        assert "START CHECK not run: `true`: the project has no starting commit" in said, said
        # a check is named once, and a plan needs a command or --no-checks, never both
        both = attempt(*gate, "prepare", "shared", "--quick-check", "true", "--no-checks")
        assert both.returncode != 0, both.stderr
        assert "not both" in both.stderr, both.stderr

    def test_a_read_only_member_nothing_waits_for_cannot_void_the_candidate(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Observers")
        run(*post, "member", "cause", "profile=investigator", "writes=0", "paths=any.txt")
        run(*post, "member", "sweep", "profile=investigator", "writes=0", "paths=any.txt")
        run(*post, "member", "w", "depends=cause")
        run(*post, "member", "v", "role=verifier")
        for name in ("cause", "sweep"):
            run(*post, "ready", name, text="found it")
            seq = max(post_["seq"] for post_ in map(json.loads, filter(None, (Path(board) / "board.jsonl").read_text().split("\n"))))
            run(*post, "confirm", name, str(seq))
        # a new candidate waits for every worker, the observer too
        waiting = attempt(*gate, "prepare", "shared", "--check", "true")
        assert waiting.returncode != 0, waiting.stderr
        assert "waiting for READY from @w" in waiting.stderr, waiting.stderr
        run(*post, "ready", "w", text="done")
        (proj / "file.txt").write_text("v2")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        saved = Path(board) / "verification.json"
        # it records the writer and the investigator the writer waits for, not the one nothing waits for
        assert sorted(json.loads(saved.read_text())["inputs"]) == ["cause", "w"], saved.read_text()
        # Seen live: the sweep investigator was replaced right after the candidate was prepared, and voided it.
        run(*post, "replace", "sweep", "sweep-2", "profile=investigator", "writes=0")
        run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
        # a candidate prepared before this rule recorded every worker, and still answers for each of them
        new_shape = json.loads(saved.read_text())
        old_shape = json.loads(saved.read_text())
        old_shape["inputs"]["sweep"], old_shape["members"] = [1, None], sorted([*old_shape["members"], "sweep"])
        saved.write_text(json.dumps(old_shape))
        refused = attempt(*gate, "accept", cand)
        assert refused.returncode != 0, refused.stderr
        assert "readiness changed" in refused.stderr, refused.stderr
        saved.write_text(json.dumps(new_shape))
        # the member the writer waits for can still void it: its replacement has reported nothing
        run(*gate, "accept", cand)
        run(*post, "replace", "cause", "cause-2", "profile=investigator", "writes=0")
        voided = attempt(*gate, "commit", cand, "-m", "land")
        assert voided.returncode != 0, (voided.stdout, voided.stderr)
        assert "@w" in voided.stderr, (voided.stdout, voided.stderr)

    def test_a_worker_outside_a_partial_candidate_keeps_no_observer_in_it(self):
        proj, g = self._repo()
        board, post, gate = started(proj, "Partial")
        run(*post, "member", "scout", "profile=investigator", "writes=0", "paths=any.txt")
        run(*post, "member", "b")
        run(*post, "member", "c", "depends=scout")
        run(*post, "ready", "scout", text="found it")
        seq = max(json.loads(line)["seq"] for line in (Path(board) / "board.jsonl").read_text().split("\n") if line)
        run(*post, "confirm", "scout", str(seq))
        for name in ("b", "c"):
            g("checkout", "-q", "-b", name, "main")
            (proj / (name + ".txt")).write_text(name)
            g("add", name + ".txt")
            g("commit", "-q", "-m", name)
            run(*post, "ready", "b" if name == "b" else "c", g("rev-parse", "HEAD"), text="done")
        g("checkout", "-q", "main")
        run(*gate, "prepare", "isolated", "--check", "true", "--members", "scout,b")
        # @c depends on the scout, but the partial candidate holds only @b, which does not
        assert sorted(json.loads((Path(board) / "verification.json").read_text())["inputs"]) == ["b"]

    def test_an_accepted_candidate_that_left_an_observer_out_is_not_prepared_again(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Accepted")
        run(*post, "member", "scout", "profile=investigator", "writes=0", "paths=any.txt")
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        run(*post, "ready", "scout", text="found it")
        seq = max(json.loads(line)["seq"] for line in (board / "board.jsonl").read_text().split("\n") if line)
        run(*post, "confirm", "scout", str(seq))
        (proj / "file.txt").write_text("v2")
        run(*post, "ready", "w", text="done")
        cand = json.loads((board / "verification.json").read_text())["candidate"]
        assert sorted(json.loads((board / "verification.json").read_text())["inputs"]) == ["w"]
        run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
        run(*gate, "accept", cand)
        # the scout it left out is no worker registered since: dispatch prepares nothing new
        said = run(*post, "dispatch")
        assert "already accepted and nothing has changed since" in said, said
        assert json.loads((board / "verification.json").read_text())["candidate"] == cand

    def test_nochecks_revalidation_and_moved_submodule_fail_fast_and_prune_worktree(self):
        sub, proj = self._folder(), self._folder()
        gs = engine.repository(sub)
        gp = engine.repository(proj)
        subprocess.run(["git", "-C", str(proj), "-c", "protocol.file.allow=always", "submodule", "add", str(sub), "vendor/lib"],
                       check=True, capture_output=True)
        gp("commit", "-m", "add sub")
        board, post, gate = started(proj, "Submodule reg")
        run(*post, "member", "d", "profile=designer")
        run(*post, "member", "v", "role=verifier")
        run(*post, "ready", "d", text="spec")
        cand = json.loads(run(*gate, "prepare", "shared", "--no-checks"))
        run(*post, "member", "d", "profile=")  # designer -> plain worker invalidates --no-checks
        run(*gate, "test", cand["candidate"], "v", ok=False)
        # Isolated mode fails fast when worker commit moves a checked-out submodule gitlink
        run(*post, "member", "w")
        gp("switch", "-c", "work")
        (sub / "file.txt").write_text("v2")
        gs("add", "file.txt")
        gs("commit", "-m", "v2")
        subprocess.run(["git", "-C", str(proj / "vendor" / "lib"), "pull"], check=True, capture_output=True)
        gp("add", "vendor/lib")
        gp("commit", "-m", "bump sub")
        rev = gp("rev-parse", "HEAD")
        gp("switch", "main")
        run(*post, "ready", "d", text="spec2")
        run(*post, "ready", "w", rev, text="bumped")
        run(*gate, "prepare", "isolated", "--check", "true", ok=False)
        gp("submodule", "deinit", "-f", "vendor/lib")
        run(*gate, "prepare", "isolated", "--check", "true", ok=False)
        # Prune skips closed run containing active registered git worktree
        wt = Path(board) / "worker-wt"
        gp("worktree", "add", "--detach", str(wt), "HEAD")
        run(*post, "read", "coordinator")
        run(*post, "close")
        b2 = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "cur", "init", "Current", "detached_checks=off")
        assert b2
        out = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm", "prune", "--days=0")
        assert "contains active git worktree" in out and wt.exists()

    def test_source_digest_dir_replaced_by_file_and_unborn_submodule_head(self):
        sub, proj = self._folder(), self._folder()
        engine.repository(sub)
        gp = engine.repository(proj)
        (proj / "dir").mkdir()
        (proj / "dir" / "child.txt").write_text("hello")
        gp("add", "dir/child.txt")
        gp("commit", "-m", "add dir")
        # Replace tracked directory with regular file without staging
        (proj / "dir" / "child.txt").unlink()
        (proj / "dir").rmdir()
        (proj / "dir").write_text("now a file")
        d1 = verify.source_digest(proj)
        assert d1
        (proj / "dir").unlink()
        # Initialized submodule with unborn HEAD
        subprocess.run(["git", "-C", str(proj), "-c", "protocol.file.allow=always", "submodule", "add", str(sub), "vendor/lib"],
                       check=True, capture_output=True)
        gp("commit", "-m", "add sub")
        subprocess.run(["git", "-C", str(proj / "vendor" / "lib"), "checkout", "--orphan", "unborn"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(proj / "vendor" / "lib"), "rm", "-rf", "."],
                       check=True, capture_output=True)
        assert verify.source_digest(proj)

    def test_timeout_validation_and_accept_idempotent_accepted_seq(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Timeout & accept_seq")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
        passed = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        for bad_timeout in ("0", "-5", "nan", "inf", "abc"):
            env = dict(os.environ, SWARM_VERIFY_TIMEOUT=bad_timeout)
            res = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True, env=env)
            assert res.returncode != 0 and "SWARM_VERIFY_TIMEOUT must be a positive number" in res.stderr
        run(*post, "verdict", "v", text=passing(passed))
        run(*post, "member", "late")  # in no candidate, whatever it reports before the acceptance
        run(*post, "ready", "late", text="done")
        run(*gate, "accept", cand["candidate"])
        members_path = Path(board) / "members.json"
        state = json.loads(members_path.read_text())
        with (Path(board) / "board.jsonl").open(encoding="utf-8") as journal:
            ready = {post["agent"]: post["seq"] for post in map(json.loads, journal) if post.get("kind") == "ready"}
        assert "accepted_seq" in state, (state, ready)
        assert state["accepted_seq"] >= ready["late"] > ready["w"], (state, ready)
        assert state["members"]["w"]["last_landed_seq"] == ready["w"], state
        assert "last_landed_seq" not in state["members"]["late"], state
        del state["accepted_seq"], state["members"]["w"]["last_landed_seq"]
        members_path.write_text(json.dumps(state))
        run(*gate, "accept", cand["candidate"])
        again = json.loads(members_path.read_text())
        assert "accepted_seq" in again, again
        assert again["members"]["w"]["last_landed_seq"] == ready["w"], again

    def test_accept_keeps_the_landed_commit_as_the_runs_start_with_no_ready_between(self):
        for mode in ("isolated", "shared"):
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                g = engine.repository(proj, {"app.txt": "ok\n"})
                board, post, gate = team(proj, "Landed start")
                commit = []
                if mode == "isolated":
                    g("switch", "-q", "-c", "work")
                (proj / "app.txt").write_text("changed\n")
                if mode == "isolated":
                    g("commit", "-q", "-am", "work")
                    commit = [g("rev-parse", "HEAD")]
                    g("switch", "-q", "main")
                run(*post, "ready", "w", *commit, text="done")
                cand = json.loads(run(*gate, "prepare", mode, "--check", "true"))
                run(*post, "verdict", "v", text=passing(run(*gate, "test", cand["candidate"], "v").splitlines()[-1]))
                run(*gate, "accept", cand["candidate"])
                landed = g("rev-parse", "HEAD")  # isolated: the candidate's merge commit, fast-forwarded in
                assert json.loads((Path(board) / "members.json").read_text()).get("start") == landed, mode

    def test_a_landing_recorded_again_keeps_its_first_time(self):
        proj = self._folder()
        g = engine.repository(proj, {"app.txt": "ok\n"})
        board, post, gate = team(proj, "Landed once")
        (proj / "app.txt").write_text("changed\n")
        cand = passed(post, gate, "true")
        run(*gate, "accept", cand)
        run(*gate, "commit", cand, "-m", "land")
        path = Path(board) / "verification.json"
        table = json.loads(path.read_text())
        assert table["landed"] == g("rev-parse", "HEAD"), table
        assert table["landed_at"], table
        path.write_text(json.dumps({**table, "landed_at": 1000}))
        assert "Nothing to commit" in run(*gate, "commit", cand, "-m", "again")
        assert json.loads(path.read_text())["landed_at"] == 1000

    def test_a_shared_commit_stays_the_runs_start_when_a_prepare_replaces_its_candidate_before_any_ready(self):
        proj = self._folder()
        g = engine.repository(proj, {"app.txt": "ok\n", "other.txt": "o\n"})
        board, post, gate = team(proj, "Shared landing")
        (proj / "app.txt").write_text("changed\n")
        cand = passed(post, gate, "true")
        run(*gate, "accept", cand)
        run(*gate, "commit", cand, "-m", "land")
        landed = g("rev-parse", "HEAD")
        # The next prepare, with no READY since the landing, replaces verification.json and its `landed`.
        json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        # A commit on the project branch is held to w's claim for what it changes after the landing, not app.txt.
        run(*post, "member", "w", "paths=other.txt")
        g("switch", "-q", "--detach")  # no branch to guess a start from, and HEAD holds the commit
        (proj / "other.txt").write_text("next\n")
        g("commit", "-q", "-am", "next")
        run(*post, "ready", "w", g("rev-parse", "HEAD"), text="next")
        assert json.loads((Path(board) / "members.json").read_text()).get("start") == landed

    def test_every_check_runs_and_two_verdicts_on_one_candidate_are_one_failure(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "All checks")
        run(*post, "ready", "w", ANSWERS, text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "false", "--check", "echo second-ran", "--check", "test -e missing"))
        res = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True)
        # a failing first check does not hide what the others would have said
        assert res.returncode != 0 and "second-ran" in res.stdout, res.stdout
        assert "verification failed: false; test -e missing" in res.stderr, res.stderr
        # a source review and the test results that follow it are one failed cycle for the worker
        members_path = Path(board) / "members.json"
        run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "source review"))
        run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "and the test results (adds to the above)"))
        run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "one more note on the same candidate"))
        assert "paused" not in json.loads(members_path.read_text())
        # new work reviewed before the next candidate exists is a new cycle too, though the old candidate is on the table
        run(*post, "revise", "w", "fixing")
        run(*post, "ready", "w", ANSWERS, text="done again")
        run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "the fix is wrong, seen in review"))
        assert "paused" not in json.loads(members_path.read_text())
        # a new candidate that fails is a new cycle
        run(*post, "revise", "w", "fixing")
        run(*post, "ready", "w", ANSWERS, text="done a third time")
        run(*gate, "prepare", "shared", "--check", "false")
        run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "still failing"))
        assert json.loads(members_path.read_text())["paused"] == "@w failed verification 3 times in a row"

    def test_a_retest_that_fails_leaves_no_verifiers_of_an_earlier_pass(self):
        board, post, gate = team(self._folder(), "Stale verifiers")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "false"))["candidate"]
        path = Path(board) / "verification.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "verifiers": ["v"]}))
        run(*gate, "test", cand, "v", ok=False)
        record = json.loads(path.read_text())
        assert "attempt" in record, record
        assert "verifiers" not in record, record

    def test_negative_verdict_voids_the_pass_until_a_fresh_test(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Revoked pass")
        run(*post, "member", "v2", "role=verifier")
        run(*post, "ready", "w", ANSWERS, text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        # A rejection delivered during the check invalidates that attempt too.
        reject = "printf %%s %s | %s" % (shlex.quote(verdict("fail", None, ["w"], "reviewed during test")),
                                         shlex.join([str(arg) for arg in [*post, "verdict", "v2"]]))
        interrupted = json.loads(run(*gate, "prepare", "shared", "--check", reject))
        run(*gate, "test", interrupted["candidate"], "v", ok=False)
        assert "verified_by" not in json.loads((Path(board) / "verification.json").read_text())
        # The rejection also withdrew the worker's READY: no candidate is built on a report that was refused.
        refused = attempt(*gate, "prepare", "shared", "--check", "test -s app.txt")
        assert refused.returncode != 0 and "waiting for READY from @w: its last one no longer counts" in refused.stderr
        run(*post, "post", "w", "@v fixed it, have a look")  # a plain reply is no report
        run(*gate, "prepare", "shared", "--check", "test -s app.txt", ok=False)
        run(*post, "ready", "w", ANSWERS, text="fixed")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        # A blocked verdict on the candidate is no pass.
        run(*post, "verdict", "v", text=verdict("blocked", cand["candidate"]))
        run(*gate, "accept", cand["candidate"], ok=False)
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        run(*post, "verdict", "v", text=passing(line))
        # Any active verifier's later rejection voids the pass, and posting the old line again does not restore it.
        run(*post, "verdict", "v2", text=verdict("fail", None, ["w"], "regression identified; reject this candidate"))
        run(*gate, "accept", cand["candidate"], ok=False)
        run(*post, "verdict", "v", text=passing(line), ok=False)
        run(*gate, "accept", cand["candidate"], ok=False)
        # The candidate rests on the refused report, so it cannot be tested again either: the worker reports, and a
        # new candidate is prepared.
        run(*gate, "test", cand["candidate"], "v", ok=False)
        run(*post, "ready", "w", ANSWERS, text="regression fixed")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        run(*post, "verdict", "v", text=passing(line))
        run(*gate, "accept", cand["candidate"])

    def test_timed_out_check_leaves_no_descendant_running(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        marker = self._folder() / "marker"
        board, post, gate = team(proj, "Timeout tree")
        run(*post, "ready", "w", text="done")
        # The shell has a command after the child, so it cannot exec the child in its own place. The child
        # ignores a polite termination.
        child = ("import os, signal, time, pathlib; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                 "pathlib.Path(%r).write_text(str(os.getpid())); time.sleep(60)" % str(marker))
        check = "%s -c %s; true" % (shlex.quote(sys.executable), shlex.quote(child))
        cand = json.loads(run(*gate, "prepare", "shared", "--check", check))
        env = dict(os.environ, SWARM_VERIFY_TIMEOUT="0.3")
        res = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True, env=env)
        assert res.returncode != 0 and "timed out" in res.stderr, res.stderr
        assert not engine.outlives(marker), "a descendant of the timed-out check kept running"

    def test_accept_does_not_overwrite_an_ignored_file(self):
        proj, g = self._repo()
        (proj / ".gitignore").write_text("*.cfg\n*.log\n.claude/\n")
        (proj / "pkg").mkdir()
        (proj / "pkg" / "item.txt").write_text("old")
        g("add", ".gitignore", "pkg")
        g("commit", "-m", "ignore")
        g("switch", "-c", "w-work")
        (proj / "local.cfg").write_text("W")
        (proj / "dir.cfg").mkdir()
        (proj / "dir.cfg" / "settings.txt").write_text("S")
        g("rm", "-rq", "pkg")
        (proj / "pkg").write_text("file")  # a tracked folder replaced by a file must not be taken for a local one
        g("add", "-f", "local.cfg", "dir.cfg", "pkg")
        g("commit", "-m", "add cfg")
        commit = g("rev-parse", "HEAD")
        g("switch", "main")
        (proj / "local.cfg").write_text("X")  # the user's own, ignored
        (proj / "dir.cfg").write_text("D")  # ignored, where the candidate puts a folder
        (proj / "junk.log").write_text("noise")  # unrelated ignored output must not block
        board, post, gate = team(proj, "Ignored")
        run(*post, "ready", "w", commit, text="done")
        cand = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        run(*post, "verdict", "v", text=passing(run(*gate, "test", cand["candidate"], "v").splitlines()[-1]))
        res = subprocess.run([*gate, "accept", cand["candidate"]], capture_output=True, text=True)
        assert res.returncode != 0 and "local.cfg" in res.stderr and "dir.cfg" in res.stderr, res.stderr
        assert (proj / "local.cfg").read_text() == "X" and (proj / "dir.cfg").read_text() == "D"
        (proj / "local.cfg").unlink()
        (proj / "dir.cfg").unlink()
        run(*gate, "accept", cand["candidate"])
        assert (proj / "local.cfg").read_text() == "W" and (proj / "junk.log").exists()
        assert (proj / "dir.cfg" / "settings.txt").read_text() == "S" and (proj / "pkg").read_text() == "file"

    def test_linked_worktrees_inside_the_project_are_not_source(self):
        proj, g = self._repo()
        before = verify.source_digest(proj)
        g("worktree", "add", "-q", "-b", "agent-x", str(proj / ".claude" / "worktrees" / "agent-x"))
        (proj / ".claude" / "worktrees" / "agent-x" / "scratch").write_text("work")
        assert g("status", "--porcelain", "--untracked-files=all")  # git itself lists the worktree
        assert verify.pending_changes(proj) == []
        assert verify.source_digest(proj) == before
        # a user's own nested repository still counts
        nested = proj / "vendor"
        nested.mkdir()
        engine.repository(nested)
        assert verify.pending_changes(proj) == [b"vendor/"]
        assert verify.source_digest(proj) != before

    def test_a_linked_worktree_with_a_newline_in_its_path_is_not_source(self):
        proj, g = self._repo()
        before = verify.source_digest(proj)
        nested = proj / "trees" / "agent\nx"
        g("worktree", "add", "-q", "-b", "agent-x", str(nested))
        (nested / "scratch").write_text("work")
        assert verify.pending_changes(proj) == []
        assert verify.source_digest(proj) == before

    def test_check_environment_drops_git_variables(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "out"
            old = os.environ.get("GIT_DIR")
            os.environ["GIT_DIR"] = "/nonexistent"
            try:
                verify.run_check('printf "%s" "${GIT_DIR-unset}" > ' + shlex.quote(str(out)), t, 10)
            finally:
                if old is None:
                    os.environ.pop("GIT_DIR")
                else:
                    os.environ["GIT_DIR"] = old
            assert out.read_text() == "unset"

    def test_timeout_ends_descendants_in_their_own_group(self):
        with tempfile.TemporaryDirectory() as t:
            marker = Path(t) / "marker"
            child = "import os, time; os.setpgid(0, 0); time.sleep(60)"
            # The shell writes the id: a child that got away before it could write its own would pass for an ended one.
            check = "%s -c %s & echo $! > %s; sleep 30" % (shlex.quote(sys.executable), shlex.quote(child), shlex.quote(str(marker)))
            try:
                verify.run_check(check, t, 0.4)
                raise AssertionError("expected a timeout")
            except subprocess.TimeoutExpired:
                pass
            assert not engine.outlives(marker), "a descendant in its own process group kept running"

    def test_a_child_forked_just_after_a_process_scan_is_ended_too(self):
        """The shell forked it once cleanup had looked, and it left the shell's group before the signal: with the shell
        ended it had another parent, so no later scan by parent found it."""
        for scan in (1, 2):
            with self.subTest(scan=scan), tempfile.TemporaryDirectory() as t:
                go, up = Path(t) / "go", Path(t) / "up"
                child = "import os, time; os.setpgid(0, 0); open(%r, 'w').close(); time.sleep(60)" % str(up)
                check = "until [ -e %s ]; do sleep 0.01; done; %s -c %s & echo $! > %s/pid; sleep 60" % (
                    shlex.quote(str(go)), shlex.quote(sys.executable), shlex.quote(child), shlex.quote(t))
                real, scans = verify._descendant_snapshot_with_identities, []

                def then_fork(pid):
                    found = real(pid)
                    scans.append(pid)
                    if len(scans) == scan:
                        go.touch()
                        deadline = time.monotonic() + 30
                        while not up.exists() and time.monotonic() < deadline:
                            time.sleep(0.01)
                    return found
                with mock.patch.object(verify, "_descendant_snapshot_with_identities", then_fork), \
                        self.assertRaises(subprocess.TimeoutExpired):
                    verify.run_check(check, t, 0.4)
                self.assertTrue(up.exists(), "the child never left the shell's group")
                self.assertFalse(engine.outlives(Path(t) / "pid"), "it kept running")

    def test_ready_head_refuses_untracked_source(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve() / "main"
            proj.mkdir()
            g = engine.repository(proj)
            (proj / ".gitignore").write_text("build/\n")
            g("add", ".gitignore")
            g("commit", "-m", "ignore build")
            board, post, _ = started(proj, "Untracked")
            run(*post, "member", "w")
            work = proj.parent / "worker"
            g("worktree", "add", "-b", "worker", str(work))
            (work / "build").mkdir()
            (work / "build" / "out.o").write_text("ignored")
            (work / "pkg").mkdir()
            (work / "pkg" / "new_feature.py").write_text("def feature(): return 42\n")
            res = subprocess.run([*post, "ready", "w", "HEAD", "--no-ask", "--uncovered=[]"], cwd=work / "build", input="added new_feature.py",
                                 capture_output=True, text=True)
            assert res.returncode != 0 and "pkg/new_feature.py" in res.stderr, res.stderr
            g("add", "pkg", cwd=work)
            g("commit", "-m", "feature", cwd=work)
            # Ignored build output does not block the report, wherever in the checkout it is made from.
            run(*post, "ready", "w", "HEAD", cwd=work / "build", text="added new_feature.py")

    def test_accept_requires_verified_after_rejection_and_timeout_flag_and_nongit_pending(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        board, post, gate = team(proj, "Rejection seq")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        run(*post, "verdict", "v", text=passing(line))
        run(*post, "verdict", "v", text=verdict("blocked", note="recheck needed"))
        # Re-running test restores verified_by, but accept must still require a new VERIFIED post after the rejection.
        line2 = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        run(*gate, "accept", cand["candidate"], ok=False)
        run(*post, "verdict", "v", text=passing(line2))
        run(*gate, "accept", cand["candidate"])

        # --timeout overrides SWARM_VERIFY_TIMEOUT and validates finite positive numbers
        cand2 = json.loads(run(*gate, "prepare", "shared", "--check", "sleep 1"))
        env = dict(os.environ, SWARM_VERIFY_TIMEOUT="invalid")
        res = subprocess.run([*gate, "test", cand2["candidate"], "v", "--timeout", "0.2"],
                             capture_output=True, text=True, env=env)
        assert res.returncode != 0 and "timed out" in res.stderr, res.stderr
        for bad in ("", "0", "-1", "nan", "inf", "abc"):
            run(*gate, "test", cand2["candidate"], "v", "--timeout", bad, ok=False)

        # pending_changes outside a git repository raises ValueError, not TypeError
        with self.assertRaises(ValueError):
            verify.pending_changes(proj)


    # The findings of the 2026-11-21 review, each test named after its number there (`low` for the unnumbered ones).

    def test_f09_ready_head_in_a_subfolder_project_leaves_out_its_run_data(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            g = engine.repository(repo)
            proj = repo / "package"
            (proj / ".swarm").mkdir(parents=True)
            (proj / ".swarm" / ".gitignore").write_text("integration-*\n")  # the project's own: run data shows in git status
            board, post, _ = started(proj, "Subfolder")
            run(*post, "member", "w")
            (proj / "feature.py").write_text("x = 1\n")
            refused = subprocess.run([*post, "ready", "w", "HEAD", "--no-ask", "--uncovered=[]"], cwd=proj, input="added", capture_output=True, text=True)
            assert refused.returncode != 0 and "package/feature.py" in refused.stderr and ".swarm" not in refused.stderr, refused.stderr
            g("add", "package/feature.py")
            g("commit", "-m", "feature")
            assert "posted #1" in run(*post, "ready", "w", "HEAD", cwd=repo, text="added feature.py")
            # A checkout Git stops answering for between the two questions is refused in words, not with a traceback.
            here = os.getcwd()
            try:
                os.chdir(repo)
                with mock.patch.object(verify, "toplevel", lambda path: None), self.assertRaises(SystemExit) as stopped:
                    board_module.main(["board.py", board, "ready", "w", "HEAD", "--no-ask", "--uncovered=[]"])
                assert "HEAD cannot be reported" in str(stopped.exception.code), stopped.exception.code
            finally:
                os.chdir(here)

    def test_f15_linked_swarm_folder_empty_base_and_process_table_noise(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as elsewhere:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            (proj / ".swarm").symlink_to(Path(elsewhere).resolve(), target_is_directory=True)
            board, post, gate = team(proj, "Linked")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            assert run(*gate, "test", cand["candidate"], "v").splitlines()[-1].startswith("VERIFIED " + cand["candidate"])
            for mode in ("shared", "isolated"):
                refused = attempt(*gate, "prepare", mode, "--check", "true", "--base", "")
                assert refused.returncode != 0 and "--base" in refused.stderr, (mode, refused.stderr)
        table = "PID PPID PGID\nnot a row here\n 10 1 0\n 11 10 11\n 12 11 1\n 13 12 13\n"
        with mock.patch.object(verify.sys, "platform", "darwin"), \
             mock.patch.object(verify.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=table, returncode=0)):
            assert verify._descendant_snapshot_with_identities(10)[1] == {11, 13}  # never group 0 (the caller's own) or 1 (init's)
        with mock.patch.object(verify.sys, "platform", "darwin"), \
             mock.patch.object(verify.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=table, returncode=1)):
            assert verify._descendant_snapshot_with_identities(10)[1] == set()

    def _isolated_candidate(self, proj, change):
        """A run with one worker whose commit CHANGE made, ready for `prepare isolated`."""
        g = engine.repository(proj)
        base = g("rev-parse", "HEAD")
        board, post, gate = team(proj, "Isolated")
        g("switch", "-q", "-c", "work")
        change(g)
        g("commit", "-q", "-m", "work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", commit, text="done")
        return g, base, board, post, gate

    def test_low_a_commit_that_writes_run_data_is_no_candidate(self):
        proj = self._folder()

        def change(g):
            (proj / ".swarm" / "note.txt").write_text("not source")
            g("add", "-f", ".swarm/note.txt")
        _, _, board, _, gate = self._isolated_candidate(proj, change)
        refused = attempt(*gate, "prepare", "isolated", "--check", "true")
        assert refused.returncode != 0 and ".swarm/note.txt" in refused.stderr and "@w" in refused.stderr, refused.stderr
        assert not list(Path(board).glob("integration-*")) and not (Path(board) / "verification.json").exists()

    def test_low_acceptance_rolls_back_whatever_stops_it(self):
        proj = self._folder()

        def change(g):
            (proj / "file.txt").write_text("v2")
            g("add", "file.txt")
        g, base, board, post, gate = self._isolated_candidate(proj, change)
        cand = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        run(*post, "verdict", "v", text=passing(run(*gate, "test", cand["candidate"], "v").splitlines()[-1]))
        real = verify.source_digest

        def interrupted(path, *args, **kwargs):
            if Path(path) == proj:
                raise KeyboardInterrupt
            return real(path, *args, **kwargs)
        with mock.patch.object(verify, "source_digest", interrupted), self.assertRaises(KeyboardInterrupt):
            verify.accept(Path(board), proj, cand["candidate"])
        assert g("rev-parse", "HEAD") == base and (proj / "file.txt").read_text() == "v1"
        run(*gate, "accept", cand["candidate"])
        assert g("rev-parse", "HEAD") == cand["commit"]

    def test_a_partial_candidate_is_tested_and_never_accepted(self):
        proj = self._folder()

        def change(g):
            (proj / "file.txt").write_text("v2")
            g("add", "file.txt")
        g, base, board, post, gate = self._isolated_candidate(proj, change)
        run(*post, "member", "other")
        run(*gate, "prepare", "isolated", "--check", "true", ok=False)  # @other has not reported
        for bad in ("ghost", "v", " , "):
            run(*gate, "prepare", "isolated", "--check", "true", "--members", bad, ok=False)
        cand = json.loads(run(*gate, "prepare", "isolated", "--check", "true", "--members", "@w"))
        record = json.loads((Path(board) / "verification.json").read_text())
        assert cand["partial"] and record["partial"] and record["members"] == ["w"] and list(record["inputs"]) == ["w"]
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        assert "note: this pass is of a partial candidate holding @w" in run(*post, "verdict", "v", text=passing(line))
        with open(Path(board) / "board.jsonl", encoding="utf-8") as f:
            assert json.loads(f.read().splitlines()[-1])["partial"] is True
        refused = subprocess.run([*gate, "accept", cand["candidate"]], capture_output=True, text=True)
        assert refused.returncode != 0 and "partial candidate" in refused.stderr, refused.stderr
        assert g("rev-parse", "HEAD") == base
        # a worker outside it reporting leaves the partial pass standing, and no stale verification is claimed
        run(*post, "ready", "other", text="done")
        run(*post, "verdict", "v", text=passing(line))
        kinds = [item["kind"] for item in json.loads(run(*post, "attention", "--json"))["items"]]
        assert "stale" not in kinds, kinds
        run(*post, "revise", "w", "one more thing")
        run(*post, "verdict", "v", text=passing(line), ok=False)
        run(*post, "read", "coordinator")
        assert "passed earlier, now stale: waiting for READY from @w" in run(*post, "close")

    def test_trial_merge_names_conflicting_files_per_peer(self):
        proj, g = self._repo()
        base = g("rev-parse", "HEAD")
        commits = {}
        for branch, name in (("mine", "file.txt"), ("theirs", "file.txt"), ("apart", "other.txt")):
            g("switch", "-q", "-c", branch, base)
            (proj / name).write_text(branch)
            g("add", name)
            g("commit", "-q", "-m", branch)
            commits[branch] = g("rev-parse", "HEAD")
        others = {"theirs": commits["theirs"], "apart": commits["apart"], "unknown": "0" * 40}
        assert verify.trial_merge(proj, None, commits["mine"], others) == {"theirs": ["file.txt"]}
        assert verify.trial_merge(proj, base, commits["mine"], others) == {"theirs": ["file.txt"]}

    def test_low_a_check_that_ends_leaves_nothing_running(self):
        with tempfile.TemporaryDirectory() as t:
            marker = Path(t) / "marker"
            check = "sleep 60 & echo $! > %s; exit 3" % shlex.quote(str(marker))
            assert verify.run_check(check, t, None) == 3
            assert not engine.outlives(marker), "what a finished check left in the background kept running"

    # The audit of 0.3.47.

    def test_a_rejection_on_review_wakes_only_the_rejected_worker(self):
        """Seen live (2026-11-25): a NOT PASSED for one worker that also said "@core: both fixes pass" woke @core; the
        rejected worker's REVISE woke the verifier and the coordinator; and its READY printed the coordinator's
        UNREAD notice, so it read the board again. Each was a turn at a member's whole context, for nothing."""
        proj, _ = self._repo()
        board, post, _ = started(proj, "Plan")
        for name in ("a", "b"):
            run(*post, "member", name)
        run(*post, "member", "v", "role=verifier")

        def last_post():
            return json.loads((board / "board.jsonl").read_text().splitlines()[-1])
        assert run(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "shared", "--check", "true", "--when-ready").startswith("planned:")
        run(*post, "ready", "a", text="done a")
        (proj / "b.txt").write_text("b\n")
        said = run(*post, "ready", "b", text="done b")
        first = json.loads((board / "verification.json").read_text())["candidate"]
        # The candidate goes up in the coordinator's name, and its backlog is not the worker's to read.
        assert first in said and "UNREAD" not in said, said
        assert "needs no word to the coordinator" in last_post()["text"]
        run(*post, "read", "v")
        # Rejected on review, before any test: no `attempt` and no `verified_by` is on the candidate yet.
        said = run(*post, "verdict", "v", text=verdict("fail", first, ["b"], "b.txt: wrong", note="@a: reviewed, your fix passes."))
        given = last_post()
        assert given["rejects"] == ["b"], given
        assert given["to"] == ["b"], given
        assert "@a is not woken" in said, said
        # The verdict killed the candidate, and its author knows: the REVISE that answers it wakes nobody.
        assert run(*post, "revise", "b", "fixing F1").startswith("posted #%d -> nobody" % (given["seq"] + 1))
        # A worker the verdict did not reject still withdraws work the candidate holds: the verifier hears.
        assert "@v" in run(*post, "revise", "a", "one more thing")
        # And once the rejected worker has reported again, its next withdrawal is news to the verifier again.
        run(*post, "ready", "b", ANSWERS, text="b.txt, checked by hand")
        assert "@v" in run(*post, "revise", "b", "a second flaw")

    def test_a_planned_candidate_is_prepared_by_the_ready_that_completes_the_team(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        for name in ("a", "b"):
            run(*post, "member", name)
        run(*post, "member", "v", "role=verifier")

        def candidate():
            return json.loads((board / "verification.json").read_text())["candidate"]

        def last_post():
            return json.loads((board / "board.jsonl").read_text().splitlines()[-1])
        # Recorded while nobody is ready: nothing is prepared, and nothing fails.
        assert run(*gate, "prepare", "shared", "--check", "test -d .git", "--when-ready").startswith("planned:")
        assert not (board / "verification.json").exists()
        assert "candidate" not in run(*post, "ready", "a", text="done a")
        # The READY that completes the team prepares it and hands the verifier the exact command.
        said = run(*post, "ready", "b", text="done b")
        first = candidate()
        request = last_post()
        assert first in said and request["agent"] == "coordinator" and request["to"] == ["v"], (said, request)
        command = request["text"].splitlines()[-1]
        assert command.endswith("test %s v" % first), command
        tested = subprocess.run(command, shell=True, capture_output=True, text=True, cwd=proj)
        assert tested.returncode == 0 and "VERIFIED " + first in tested.stdout, tested.stderr
        # A follow-up worker's READY that changes no file leaves the candidate, and its pass, where they are.
        run(*post, "member", "late")
        assert first in run(*post, "ready", "late", text="triage only, no files touched")
        assert candidate() == first and last_post()["agent"] == "late", last_post()
        # Nor does a consultant's report: it contributes nothing to the candidate.
        run(*post, "member", "arch", "profile=architect", "writes=0", "consult=1")
        assert first in run(*post, "ready", "arch", text="advice only")
        assert candidate() == first
        # A NOT PASSED against the follow-up worker holds the candidate up: a pass would close its finding unseen.
        run(*post, "verdict", "v", text=verdict("fail", None, ["late"], "F1 the triage missed a thread"))
        def held():
            done = subprocess.run(command, shell=True, capture_output=True, text=True, cwd=proj)
            return done.returncode and done.stderr
        assert "waiting for READY from @late" in held(), held()
        run(*post, "revise", "late", "looking at the thread")  # withdrawing its report answers nothing
        assert "waiting for READY from @late" in held(), held()
        run(*post, "replace", "late", "late2")  # nor does a successor, whose finding it now is
        assert "waiting for READY from @late2" in held(), held()
        # Retiring the last worker that is not ready completes the team: the plan runs then too.
        assert first in run(*post, "member", "late2", "killed=1")
        # After a rework the next READY prepares the next one, again with no word from the coordinator.
        run(*post, "verdict", "v", text=verdict("fail", None, ["a"], "F2 the file is missing a line"))
        assert candidate() == first
        (proj / "added.txt").write_text("the missing work\n")
        assert "candidate" in run(*post, "ready", "a", ANSWERS, text="added the line, test -d .git passes")
        assert candidate() != first and candidate() in last_post()["text"]
        assert f"Compared with {first}, 1 changed source path: added.txt" in last_post()["text"]
        # The fingerprints the comparison reads are kept apart: each verifier attempt rewrites the record, not them.
        assert "source_entries" not in json.loads((board / "verification.json").read_text())
        # A plan that cannot be prepared is the coordinator's to hear of, from the member whose READY met it.
        (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true", "--base", "main"]))
        run(*post, "verdict", "v", text=verdict("fail", None, ["b"], "F3 one more"))
        run(*post, "ready", "b", ANSWERS, text="done")
        failed = last_post()
        assert failed["agent"] == "b" and failed["to"] == ["coordinator"] and "--base is for an isolated candidate" in failed["text"], failed
        # Planned again with everyone ready: prepared at once, and the request goes to every verifier in one post.
        run(*post, "member", "v2", "role=verifier")
        before = candidate()
        again = run(*gate, "prepare", "shared", "--check", "test -d .git", "--check", "true", "--when-ready")
        request = last_post()
        assert candidate() != before and candidate() in again and request["to"] == ["v", "v2"], (again, request)
        assert request["text"].endswith("test %s <you>" % candidate()), request["text"]
        json.loads(run(*post, "attention", "--json"))  # the journal still reads: one post, one number

    def test_prepare_plan_uses_parsed_arguments(self):
        with tempfile.TemporaryDirectory() as t:
            project = Path(t).resolve() / "prepare"
            project.mkdir()
            script = [sys.executable, SCRIPTS / "board.py"]
            board = Path(run(*script, project / ".swarm" / "plan", "init", "Plan", "detached_checks=off"))
            run(*script, board, "member", "w")
            gate = [sys.executable, SCRIPTS / "verify.py", board, "prepare"]
            assert run(*gate, "prepare", "shared", "--check=--keep-standing", "--when-ready", cwd=t).startswith("planned:")
            plan = json.loads((board / "verification-plan.json").read_text())
            assert plan == ["shared", "--check=--keep-standing"]

    @staticmethod
    def _served(board, timeout=20):
        """The candidate the owed dispatch's waiter prepared, once it has cleared what it owed."""
        stop = time.monotonic() + timeout
        while time.monotonic() < stop:
            state = json.loads((board / "members.json").read_text())
            if "owed_dispatch" not in state and (board / "verification.json").exists():
                return json.loads((board / "verification.json").read_text())["candidate"]
            time.sleep(0.05)
        raise AssertionError("the owed dispatch was not served: %s" % (board / "members.json").read_text())

    def test_a_planned_candidate_the_verification_lock_held_up_is_prepared_when_the_lock_is_let_go(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "member", "v", "role=verifier")
        assert run(*gate, "prepare", "shared", "--check", "true", "--when-ready").startswith("planned:")
        with (proj / ".git" / ".verification.lock").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)  # a verifier's test, say, still running
            said = run(*post, "ready", "a", text="done a")
            assert "waits for the verification action" in said, said
            time.sleep(0.3)
            assert not (board / "verification.json").exists()
            assert "could not be prepared" not in (board / "board.jsonl").read_text()
            # Recorded in the run's state while the waiter waits: nothing the lock's holder must remember.
            assert json.loads((board / "members.json").read_text())["owed_dispatch"]["author"] == "a"
        candidate = self._served(board)
        request = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
        assert request["to"] == ["v"] and request["text"].endswith("test %s v" % candidate), request

    def test_a_planned_candidate_held_up_by_another_project_or_a_prune_is_prepared_when_that_lets_go(self):
        # Two projects in one checkout share its verification lock, and prune takes it naming no project.
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            engine.repository(root)
            proj = root / "b"
            proj.mkdir()
            board, post, gate = started(proj, "Plan")
            run(*post, "member", "a")
            run(*post, "member", "v", "role=verifier")
            assert run(*gate, "prepare", "shared", "--check", "true", "--when-ready").startswith("planned:")
            with verify.verification_lock(root / ".git"):  # as `board.py .swarm prune` holds it, from the top
                assert "waits for the verification action" in run(*post, "ready", "a", text="done a")
                assert not (board / "verification.json").exists()
            candidate = self._served(board)
            request = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
            assert request["to"] == ["v"] and request["text"].endswith("test %s v" % candidate), request

    def test_an_owed_dispatch_whose_waiter_ended_is_the_coordinators_to_hear(self):
        proj, _ = self._repo()
        board, post, _ = started(proj, "Plan")
        run(*post, "member", "a")
        state = json.loads((board / "members.json").read_text())
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        state["owed_dispatch"] = {"token": "t1", "author": "a", "pid": dead.pid}
        (board / "members.json").write_text(json.dumps(state))
        items = json.loads(run(*post, "attention", "--json"))["items"]
        assert [i["kind"] for i in items if i["kind"] == "dispatch"] == ["dispatch"], items

    def test_two_dispatches_that_meet_on_one_candidate_ask_each_verifier_once(self):
        proj, board, post, _ = self._planned()
        real, met = subprocess.run, []

        def overtaken(argv, *args, **kwargs):
            done = real(argv, *args, **kwargs)
            if "prepare" in argv and not met:  # another dispatch posts for the same candidate meanwhile
                met.append(real([*post, "dispatch"], capture_output=True, text=True, check=True).stdout)
            return done
        with mock.patch.object(subprocess, "run", overtaken), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            board_module.main(["board.py", str(board), "dispatch"])
        requests = [p for p in map(json.loads, (board / "board.jsonl").read_text().splitlines()) if "CANDIDATE" in p["text"]]
        assert len(requests) == 1 and requests[0]["to"] == ["v"], (requests, met, said.getvalue())
        # The candidate stands by now (the dispatch that met this one posted it), or is this one's own.
        assert re.search(r"every verifier (?:already )?has its test command", said.getvalue()), said.getvalue()

    def test_a_live_waiter_keeps_serving_an_owed_dispatch_and_one_past_its_deadline_tells_the_coordinator(self):
        proj, _ = self._repo()
        board, post, _ = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "member", "v", "role=verifier")
        (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
        kinds = lambda: [i["kind"] for i in json.loads(run(*post, "attention", "--json"))["items"]]
        # A process that merely has the id a waiter had serves nothing: only the waiter lock tells.
        stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        waiter = None
        try:
            state = json.loads((board / "members.json").read_text())
            state["owed_dispatch"] = {"token": "t1", "author": "a", "pid": stranger.pid}
            (board / "members.json").write_text(json.dumps(state))
            assert "dispatch" in kinds()
            # A waiter that holds the lock keeps serving: a busy READY starts no second one.
            waiter = subprocess.Popen([sys.executable, "-c", (
                "import fcntl, sys, time; f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX); "
                "print('held', flush=True); time.sleep(60)"), str(board / ".dispatch-waiter")],
                stdout=subprocess.PIPE, text=True)
            assert waiter.stdout.readline().strip() == "held"
            assert "dispatch" not in kinds()
            with (proj / ".git" / ".verification.lock").open("a") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                assert "waits for the verification action" in run(*post, "ready", "a", text="done a")
                assert json.loads((board / "members.json").read_text())["owed_dispatch"]["token"] != "t1"
                waiter.kill()
                waiter.wait()
                # A waiter whose lock stays held past its deadline stops waiting, says so, and prepares nothing
                # after it, even when the lock is let go just then; the dispatch stays owed, for attention.
                real = subprocess.run

                def freed(argv, *args, **kwargs):
                    if "prepare" in argv:  # a prepare after the deadline would find the lock free
                        fcntl.flock(held, fcntl.LOCK_UN)
                    return real(argv, *args, **kwargs)
                with engine.patched("OWED_WAIT_S", 0.5), mock.patch.object(subprocess, "run", freed), \
                        contextlib.redirect_stdout(io.StringIO()):
                    board_module.main(["board.py", str(board), "dispatch", "--owed"])
            last = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
            assert last["to"] == ["coordinator"] and "still not prepared" in last["text"], last
            assert not (board / "verification.json").exists()
            assert json.loads((board / "members.json").read_text())["owed_dispatch"]["failed"]
            assert "dispatch" in kinds()
            # Served by hand, as attention asks: the request is posted and the item goes.
            assert "posted to the verifier" in run(*post, "dispatch")
            assert "owed_dispatch" not in json.loads((board / "members.json").read_text())
            assert "dispatch" not in kinds()
        finally:
            for one in (stranger, waiter):
                if one is not None:
                    one.kill()
                    one.wait()

    def test_a_process_that_reused_a_waiters_id_does_not_stand_in_for_it(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "member", "v", "role=verifier")
        assert run(*gate, "prepare", "shared", "--check", "true", "--when-ready").startswith("planned:")
        stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            state = json.loads((board / "members.json").read_text())
            state["owed_dispatch"] = {"token": "t1", "author": "a", "pid": stranger.pid}
            (board / "members.json").write_text(json.dumps(state))
            with (proj / ".git" / ".verification.lock").open("a") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                assert "waits for the verification action" in run(*post, "ready", "a", text="done a")
            self._served(board)  # a real waiter was started, and served it
        finally:
            stranger.kill()
            stranger.wait()

    def test_a_dispatch_clears_only_the_owed_entry_it_served(self):
        proj, board, post, _ = self._planned()
        state = json.loads((board / "members.json").read_text())
        state["owed_dispatch"] = {"n": 1, "token": "first", "author": "a", "failed": "its waiter ended"}
        (board / "members.json").write_text(json.dumps(state))
        real = subprocess.run

        def renewed(argv, *args, **kwargs):
            done = real(argv, *args, **kwargs)
            if "prepare" in argv:  # meanwhile that entry was served, and a newer refusal owes another
                now = json.loads((board / "members.json").read_text())
                now["owed_dispatch"] = {"n": 1, "token": "second", "author": "b"}
                (board / "members.json").write_text(json.dumps(now))
            return done
        with mock.patch.object(subprocess, "run", renewed), contextlib.redirect_stdout(io.StringIO()):
            board_module.main(["board.py", str(board), "dispatch"])
        assert json.loads((board / "members.json").read_text())["owed_dispatch"]["token"] == "second"

    def test_a_dispatch_owed_after_its_candidate_was_prepared_still_posts_the_request_once(self):
        # The waiter prepared the candidate and died before it posted: `dispatch`, as attention asks, posts it.
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "member", "v", "role=verifier")
        run(*post, "ready", "a", text="done a")
        candidate = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
        state = json.loads((board / "members.json").read_text())
        state["owed_dispatch"] = {"token": "t1", "author": "a"}
        (board / "members.json").write_text(json.dumps(state))
        assert "dispatch" in [i["kind"] for i in json.loads(run(*post, "attention", "--json"))["items"]]
        assert "posted to the verifier" in run(*post, "dispatch")
        assert "every verifier has its test command" in run(*post, "dispatch")
        requests = [p for p in map(json.loads, (board / "board.jsonl").read_text().splitlines()) if p.get("requests")]
        assert [(p["requests"], p["to"]) for p in requests] == [(candidate, ["v"])], requests
        assert "owed_dispatch" not in json.loads((board / "members.json").read_text())

    def test_a_verifiers_successor_agent_reads_the_test_request_its_predecessor_read(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "member", "v", "role=verifier", "id=v-1")
        assert run(*gate, "prepare", "shared", "--check", "true", "--when-ready").startswith("planned:")
        run(*post, "ready", "a", text="done a")
        candidate = json.loads((board / "verification.json").read_text())["candidate"]
        assert "test %s v" % candidate in run(*post, "read", "v")
        run(*post, "started", "v", "v-2", "v-1")  # a new agent for v, reading on from v-1's cursor
        assert "test %s v" % candidate in run(*post, "read", "v")
        assert "test %s v" % candidate not in run(*post, "read", "v")  # once

    def test_a_note_that_names_a_candidate_is_no_test_request(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "ready", "a", text="done a")
        candidate = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        run(*post, "member", "v", "role=verifier")
        run(*post, "post", "coordinator", "@v CANDIDATE %s is on the table; wait for instructions." % candidate)
        (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
        assert "posted to the verifier" in run(*post, "dispatch")
        request = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
        assert request["requests"] == candidate and request["to"] == ["v"], request

    def test_a_planned_candidate_prepared_as_the_run_closes_is_not_requested(self):
        proj, board, post, _ = self._planned()
        real = subprocess.run

        def closing(argv, *args, **kwargs):
            done = real(argv, *args, **kwargs)
            if "prepare" in argv:
                real([*post, "kill", "ended"], capture_output=True, text=True, check=True)
            return done
        with mock.patch.object(subprocess, "run", closing), contextlib.redirect_stdout(io.StringIO()) as said:
            board_module.main(["board.py", str(board), "dispatch"])
        assert "no test command is posted" in said.getvalue(), said.getvalue()
        assert '"requests"' not in (board / "board.jsonl").read_text()

    def test_a_candidate_whose_comparison_record_cannot_be_written_still_stands(self):
        proj, _ = self._repo()
        board, post, _ = started(proj, "Plan")
        run(*post, "member", "a")
        run(*post, "ready", "a", text="done a")
        real = verify.atomic_write

        def failing(path, text):
            if Path(path).name == verify.SOURCES_FILE:
                raise OSError("disk full")
            return real(path, text)
        with mock.patch.object(verify, "atomic_write", failing), \
                contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()):
            verify.prepare(board, proj, "shared", ["true"])
        made = json.loads(said.getvalue().strip().splitlines()[-1])
        assert json.loads((board / "verification.json").read_text())["candidate"] == made["candidate"]

    def test_a_candidate_record_that_cannot_be_read_back_is_a_failure_not_a_replacement(self):
        proj, board, post, _ = self._planned()
        real = subprocess.run

        def torn(argv, *args, **kwargs):
            done = real(argv, *args, **kwargs)
            if "prepare" in argv:
                (board / "verification.json").write_text("{not json")
            return done
        with mock.patch.object(subprocess, "run", torn), contextlib.redirect_stdout(io.StringIO()) as said:
            with self.assertRaises(SystemExit) as stop:  # a failed preparation fails the command
                board_module.main(["board.py", str(board), "dispatch"])
        assert stop.exception.code == 1
        assert "could not be read back" in said.getvalue() and "replaced by" not in said.getvalue(), said.getvalue()

    def test_a_planned_candidate_another_prepare_replaced_meanwhile_is_not_handed_out(self):
        proj, board, post, gate = self._planned()
        real, newer = subprocess.run, []

        def overtaken(argv, *args, **kwargs):
            done = real(argv, *args, **kwargs)
            if "prepare" in argv and not newer:  # a second prepare lands while this one's board is unlocked
                (proj / "late.txt").write_text("later work\n")
                newer.append(json.loads(real([*gate, "prepare", "shared", "--check", "true"], capture_output=True,
                                             text=True, check=True).stdout)["candidate"])
            return done
        with mock.patch.object(subprocess, "run", overtaken), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            board_module.main(["board.py", str(board), "dispatch"])
        current = json.loads((board / "verification.json").read_text())["candidate"]
        assert current == newer[0] and "replaced by " + current in said.getvalue(), said.getvalue()
        assert "CANDIDATE" not in (board / "board.jsonl").read_text()

    def test_an_owed_dispatch_overtaken_by_the_planned_dispatch_of_a_newer_ready_leaves_that_one_requested(self):
        # The candidate that replaced this one came from the board's own plan: its dispatch posted its request, so
        # clearing the owed entry loses nothing. (A candidate prepared by hand is the coordinator's to hand out.)
        proj, board, post, _ = self._planned()
        state = json.loads((board / "members.json").read_text())
        state["owed_dispatch"] = {"token": "t1", "author": "a", "failed": "its waiter ended"}
        (board / "members.json").write_text(json.dumps(state))
        real, newer = subprocess.run, []

        def overtaken(argv, *args, **kwargs):
            done = real(argv, *args, **kwargs)
            if "prepare" in argv and not newer:  # a newer READY's planned dispatch lands meanwhile
                (proj / "late.txt").write_text("later work\n")
                newer.append(real([*post, "dispatch"], capture_output=True, text=True, check=True).stdout)
            return done
        with mock.patch.object(subprocess, "run", overtaken), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            board_module.main(["board.py", str(board), "dispatch"])
        current = json.loads((board / "verification.json").read_text())["candidate"]
        assert "replaced by " + current in said.getvalue(), said.getvalue()
        requests = [p for p in map(json.loads, (board / "board.jsonl").read_text().splitlines()) if p.get("requests")]
        assert [(p["requests"], p["to"]) for p in requests] == [(current, ["v"])], requests
        assert "owed_dispatch" not in json.loads((board / "members.json").read_text())

    def test_a_verifier_registered_after_the_planned_candidate_gets_its_test_command(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Plan")
        run(*post, "member", "a")
        assert run(*gate, "prepare", "shared", "--check", "true", "--when-ready").startswith("planned:")
        assert "No verifier is registered" in run(*post, "ready", "a", text="done a")
        candidate = json.loads((board / "verification.json").read_text())["candidate"]
        run(*post, "member", "v", "role=verifier")
        run(*post, "dispatch")
        request = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
        assert request["to"] == ["v"] and request["text"].endswith("test %s v" % candidate), request
        assert json.loads((board / "verification.json").read_text())["candidate"] == candidate
        # Asked once: dispatching again posts nothing more.
        seq = request["seq"]
        assert "already holds" in run(*post, "dispatch")
        assert json.loads((board / "board.jsonl").read_text().splitlines()[-1])["seq"] == seq

    def _landing(self, proj, check):
        """A new run in PROJ whose shared candidate passed CHECK: its verify command, the candidate, and the command its
        acceptance prints, as a function that runs it."""
        gate, cand, _ = self._verified(proj, check)

        def land(ok=True):
            line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
            assert line.endswith(" commit %s -m '<message>'" % cand), line
            done = subprocess.run(line[len("Commit with: "):].replace("<message>", "land"), shell=True, cwd=proj,
                                  capture_output=True, text=True)
            assert (done.returncode == 0) == ok, done
            return done.stdout if ok else done.stderr
        return gate, cand, land

    def test_a_shared_commit_takes_the_bytes_the_check_saw_not_the_staged_ones(self):
        proj, g = self._repo()
        (proj / "file.txt").write_text("staged\n")
        g("add", "file.txt")
        (proj / "file.txt").write_text("checked\n")
        self._landing(proj, "grep -qx checked file.txt")[2]()
        assert g("show", "HEAD:file.txt") == "checked" and g("status", "--porcelain") == ""

    def test_a_shared_commit_keeps_a_file_whose_deletion_is_staged_while_it_is_still_there(self):
        proj, g = self._repo()
        g("rm", "-q", "--cached", "file.txt")
        assert "Nothing to commit" in self._landing(proj, "test -f file.txt")[2]()
        assert g("status", "--porcelain") == "" and g("ls-tree", "--name-only", "HEAD") == "file.txt"

    def test_a_shared_commit_takes_a_staged_file_and_a_deletion_left_unstaged(self):
        proj, g = self._repo()
        (proj / "new.txt").write_text("new\n")
        g("add", "new.txt")
        (proj / "file.txt").unlink()
        self._landing(proj, "test -f new.txt && test ! -e file.txt")[2]()
        assert g("ls-tree", "--name-only", "HEAD") == "new.txt" and g("status", "--porcelain") == ""

    def test_a_shared_commit_refuses_a_file_a_line_ending_rule_converts_one_way_only(self):
        # A fresh checkout would not bring back what the check read.
        proj, g = self._repo()
        g("config", "core.autocrlf", "input")
        (proj / "file.txt").write_bytes(b"dos\r\n")
        turned = self._landing(proj, "test -s file.txt")[2](ok=False)
        assert "a fresh checkout of the commit would not bring back file.txt" in turned, turned
        assert g("diff", "--cached", "--name-only") == "", "a refused commit leaves the index as it was"

    def test_run_data_staged_after_the_acceptance_never_reaches_the_commit(self):
        proj, g = self._repo()
        (proj / "file.txt").write_text("unix\n")
        gate, cand, land = self._landing(proj, "grep -qx unix file.txt")
        run(*gate, "accept", cand)
        (proj / ".swarm" / "notes").write_text("mine")
        g("add", "-f", ".swarm/notes")
        late = subprocess.run([*gate, "commit", cand, "-m", "land"], cwd=proj, capture_output=True, text=True)
        assert late.returncode and ".swarm/notes" in late.stderr, late.stderr
        g("reset", "-q", "--", ".swarm/notes")
        (proj / ".swarm" / "notes").unlink()
        land()
        assert g("show", "--name-only", "--format=", "HEAD") == "file.txt"

    def _commit_hook(self, proj, g, script):
        g("config", "core.hooksPath", ".commit-hooks")
        hook = proj / ".commit-hooks" / "pre-commit"
        hook.parent.mkdir()
        (proj / ".git" / "info").mkdir(exist_ok=True)
        (proj / ".git" / "info" / "exclude").write_text("/.commit-hooks/\n")
        hook.write_text(script)
        hook.chmod(0o755)

    def test_a_commit_hook_cannot_land_a_change_of_its_own(self):
        # It can reject the commit or change its private index.
        proj, g = self._repo()
        self._commit_hook(proj, g, "echo hooked > file.txt\ngit add file.txt\n")
        (proj / "file.txt").write_text("newer\n")
        changed = self._landing(proj, "grep -qx newer file.txt")[2](ok=False)
        assert "changed the verified Git tree" in changed, changed
        assert g("show", "HEAD:file.txt") == "v1"
        assert g("diff", "--cached", "--name-only") == ""

    def test_what_another_process_stages_while_a_commit_hook_blocks_is_preserved(self):
        proj, g = self._repo()
        self._commit_hook(proj, g, "#!/bin/sh\ntouch .swarm/hook-started\nwhile ! test -f .swarm/hook-release; do sleep .05; done\n")
        (proj / "file.txt").write_text("newer\n")
        gate, cand, _ = self._landing(proj, "grep -qx newer file.txt")
        run(*gate, "accept", cand)
        run(sys.executable, SCRIPTS / "board.py", gate[2], "read", "coordinator")
        run(sys.executable, SCRIPTS / "board.py", gate[2], "close")
        before = g("rev-parse", "HEAD")
        with subprocess.Popen([*gate, "commit", cand, "-m", "land"], cwd=proj,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
            deadline = time.monotonic() + 30
            try:
                while not (proj / ".swarm" / "hook-started").exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.025)
                assert (proj / ".swarm" / "hook-started").exists(), "the commit never reached its hook"
                g("add", "file.txt")
                # Force a different staged tree without changing any verified working-tree file.
                g("update-index", "--chmod=+x", "file.txt")
            finally:
                (proj / ".swarm" / "hook-release").touch()
            _, error = process.communicate(timeout=60)
            assert process.returncode and "the Git index or HEAD changed" in error, error
        assert g("rev-parse", "HEAD") == before
        assert g("diff", "--cached", "--summary") == "mode change 100644 => 100755 file.txt"
        g("reset", "-q", "--", "file.txt")
        assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land after close")
        assert g("show", "HEAD:file.txt") == "newer"
        assert g("status", "--porcelain") == ""

    def test_a_retried_accept_and_commit_after_a_shared_landing_still_stand(self):
        """The landing moves HEAD past the commit the candidate was prepared on: a retried accept or commit read that as
        "source files changed after acceptance" and refused, while `stands` already told it apart."""
        proj, _ = self._repo()
        board, post, gate = team(proj, "Again")
        (proj / "file.txt").write_text("work\n")
        cand = passed(post, gate, "true")
        run(*gate, "accept", cand)
        assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
        landed = subprocess.check_output(["git", "-C", str(proj), "rev-parse", "HEAD"], text=True, env=NO_GIT_ENV).strip()
        assert landed
        assert "Already accepted %s" % cand in run(*gate, "accept", cand)
        assert "Nothing to commit: HEAD already holds the verified files" in run(*gate, "commit", cand, "-m", "land again")
        # A change made after the landing is still a change: the reading is of the commit it landed, not of any HEAD.
        (proj / "file.txt").write_text("changed since\n")
        refused = subprocess.run([*gate, "commit", cand, "-m", "land once more"], capture_output=True, text=True, env=NO_GIT_ENV)
        assert refused.returncode != 0, refused.stderr
        assert "source files changed after acceptance" in refused.stderr, refused.stderr

    def test_settle_left_names_every_pending_command_of_one_run(self):
        """minus_pending took each command out of the list being walked: a second marker for one run never settled, and
        its leftovers kept refusing shared candidates."""
        proj, _ = self._repo()
        (proj / "junk.txt").write_text("a probe wrote this\n")
        store = {"left": {}, "pending": {str(proj): ["cmd-a", "cmd-b"]}}
        verify.settle_left(store, proj, proj)
        assert store["pending"] == {}, store["pending"]
        assert {entry.get("command") for entry in store["left"].values()} <= {"cmd-a", "cmd-b"}
        assert any("junk.txt" in path for path in store["left"]), store["left"]

    def test_the_printed_staging_command_stages_exactly_what_was_verified(self):
        self._stages_what_was_verified("")

    def test_the_printed_staging_command_of_a_project_in_a_subfolder_stages_exactly_what_was_verified(self):
        self._stages_what_was_verified("package")

    def _stages_what_was_verified(self, sub):
        repo, g = self._repo()
        proj = repo / sub
        (proj / ".swarm").mkdir(parents=True)
        (proj / ".swarm" / ".gitignore").write_text("integration-*\n")  # the project's own: run data shows in git status
        # a linked worktree inside the repository, under a name the shell must have quoted
        g("worktree", "add", "-q", "-b", "agent-x", str(repo / "agent work"))
        (repo / "agent work" / "scratch").write_text("work")
        check = "grep -qx %s " + shlex.quote(str(repo)) + "/file.txt"

        # the verified change, outside the project's folder when the project is a subfolder
        (repo / "file.txt").write_text("v2")
        _, _, land = self._landing(proj, check % "v2")
        swarm = (sub + "/" if sub else "") + ".swarm"
        assert any(name.startswith(swarm + "/") for name in g("status", "--porcelain", "--untracked-files=all").split())
        # the commit action stages exactly the verified file and commits it, from the project's folder
        land()
        assert g("show", "--name-only", "--format=", "HEAD").splitlines() == ["file.txt"]
        assert g("diff", "--cached", "--name-only") == ""
        (repo / "file.txt").write_text("v3")
        # run data or a linked worktree staged already is refused, naming the paths and how to unstage them
        g("reset", "-q")
        for extra in (swarm, "agent work"):
            g("add", "-f", "--", extra)
            gate, cand, _ = self._landing(proj, check % "v3")
            refused = attempt(*gate, "accept", cand)
            why = refused.stderr
            assert refused.returncode, refused
            assert "Swarm's run data or a linked worktree" in why, refused
            assert extra in why, refused
            remedy = re.search(r"Run `(git reset -q -- [^`]+)`", why)
            subprocess.run(remedy[1], shell=True, cwd=proj, check=True, capture_output=True)
            assert g("diff", "--cached", "--name-only") == ""
            assert "Commit with: " in run(*gate, "accept", cand)

    # The review of the 0.3.47 audit fixes.

    def _verified(self, proj, check):
        """A new run in PROJ whose one worker is ready and whose shared candidate passed CHECK: (gate, candidate, run)."""
        board, post, gate = team(proj, "Review")
        cand = passed(post, gate, check)
        return gate, cand, Path(board)

    def test_shared_commit_round_trips_even_files_that_clean_to_the_parent_blob(self):
        proj, g = self._repo()
        (proj / ".gitattributes").write_text("file.txt filter=swarm-test\n")
        g("add", ".gitattributes")
        g("commit", "-m", "Configure fixture")
        g("config", "filter.swarm-test.clean", "head -c 2")
        (proj / "file.txt").write_text("v1 plus tested bytes")
        gate, cand, _ = self._verified(proj, "grep -qx 'v1 plus tested bytes' file.txt")
        run(*gate, "accept", cand)
        refused = attempt(*gate, "commit", cand, "-m", "land")
        assert refused.returncode and "would not bring back file.txt" in refused.stderr, refused.stderr
        assert g("show", "HEAD:file.txt") == "v1"
        g("config", "filter.swarm-test.smudge", "printf 'v1 plus tested bytes'")
        assert "Nothing to commit" in run(*gate, "commit", cand, "-m", "land")

    def test_publication_reports_landed_commit_and_recovers_only_the_original_index(self):
        proj, g = self._repo()
        g("branch", "other")
        (proj / "file.txt").write_text("verified contents\n")
        gate, cand, board = self._verified(proj, "grep -qx 'verified contents' file.txt")
        run(*gate, "accept", cand)
        original = (proj / ".git/index").read_bytes()
        real_replace, real_git = os.replace, verify.git

        def replace(src, dest):
            if Path(src).name == "index.lock" and Path(dest) == proj / ".git/index":
                raise OSError("injected index publication failure")
            return real_replace(src, dest)

        def git_at_publication(root, *args, **kwargs):
            if args[0] == "update-ref":
                # Both branches start at the same commit. A supported checkout switch needs the index lock.
                switched = subprocess.run(["git", "-C", str(root), "switch", "other"], capture_output=True, text=True)
                assert switched.returncode and "index.lock" in switched.stderr, switched.stderr
            return real_git(root, *args, **kwargs)

        with mock.patch.object(verify.os, "replace", side_effect=replace), \
             mock.patch.object(verify, "git", side_effect=git_at_publication):
            with self.assertRaisesRegex(ValueError, r"commit [a-f0-9]+ landed[\s\S]*recover-index"):
                verify.commit(board, proj, cand, "land")
        revision = g("rev-parse", "HEAD")
        assert g("branch", "--show-current") == "main"
        assert g("show", "HEAD:file.txt") == "verified contents"
        assert (proj / ".git/index").read_bytes() == original
        (proj / "later.txt").write_text("keep my staging")
        g("add", "later.txt")
        result = attempt(*gate, "recover-index", cand)
        assert result.returncode and "index changed since publication" in result.stderr, result.stderr
        assert g("show", ":later.txt") == "keep my staging"
        (proj / ".git/index").write_bytes(original)
        assert f"RECOVERED INDEX {revision}" in run(*gate, "recover-index", cand)
        assert g("diff", "--cached", "--name-only") == ""

    def test_shared_accept_refuses_changes_inside_a_submodule(self):
        _, proj, g = self._with_library()
        lib = proj / "vendor" / "lib"
        for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
            g("config", *setting, cwd=lib)
        # an untracked file, then a tracked edit, inside the submodule: the verified bytes the commit cannot hold
        for inner in ("stray.txt", "file.txt"):
            (lib / inner).write_text("inner")
            gate, cand, _ = self._verified(proj, "test -s vendor/lib/%s" % inner)
            result = attempt(*gate, "accept", cand)
            assert result.returncode and "submodule vendor/lib holds changes of its own" in result.stderr, (inner, result.stderr)
        # committed inside the submodule, its new commit is accepted, and the printed command stages it
        g("add", "-A", cwd=lib)
        g("commit", "-m", "inner", cwd=lib)
        gate, cand, _ = self._verified(proj, "test -s vendor/lib/stray.txt")
        g("add", "vendor/lib")  # its pointer staged before acceptance: no source changed, so the fingerprint holds
        line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
        subprocess.run(line[len("Commit with: "):].replace("<message>", "land"), shell=True, cwd=proj, check=True, capture_output=True)
        assert g("show", "--name-only", "--format=", "HEAD") == "vendor/lib"

    def test_shared_accept_refuses_a_repository_of_its_own_that_is_no_submodule(self):
        proj, g = self._repo()
        inner = proj / "vendor" / "tool"
        inner.mkdir(parents=True)
        engine.repository(inner)  # cloned or started inside the tree, never registered
        (inner / "edit.txt").write_text("uncommitted")
        gate, cand, _ = self._verified(proj, "test -s vendor/tool/edit.txt")
        result = attempt(*gate, "accept", cand)
        assert result.returncode and "vendor/tool/ is a Git repository of its own" in result.stderr, result.stderr
        # staged as a bare pointer, clean inside: still a repository no .gitmodules entry names
        subprocess.run(["git", "-C", str(inner), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(inner), "commit", "-qm", "inner"], check=True)
        subprocess.run(["git", "-C", str(proj), "add", "vendor/tool"], check=True, capture_output=True)
        gate, cand, _ = self._verified(proj, "test -s vendor/tool/edit.txt")
        result = attempt(*gate, "accept", cand)
        assert result.returncode and "vendor/tool is a Git repository of its own that no .gitmodules entry names" in result.stderr, result.stderr
        g("reset", "-q", "--", "vendor/tool")
        # ignored, it is no source and nothing stages it: a new candidate is accepted
        (proj / ".gitignore").write_text("vendor/\n")
        gate, cand, _ = self._verified(proj, "true")
        assert "ACCEPTED" in run(*gate, "accept", cand)

    def test_shared_accept_refuses_what_staging_leaves_out_of_a_submodule(self):
        library, proj = self._folder(), self._folder()
        engine.repository(library)
        g = engine.repository(proj)
        g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
        g("config", "-f", ".gitmodules", "submodule.vendor/lib.ignore", "all")
        g("add", ".gitmodules")
        g("commit", "-m", "add the library, its changes hidden from status")
        lib = proj / "vendor" / "lib"
        for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
            g("config", *setting, cwd=lib)

        def refused(check):
            gate, cand, _ = self._verified(proj, check)
            result = attempt(*gate, "accept", cand)
            assert result.returncode, result.stdout
            return gate, cand, result.stderr

        # ignore = all hides even a dirty submodule from the parent's status: it is still refused
        (lib / "file.txt").write_text("edited")
        assert "holds changes of its own" in refused("grep -qx edited vendor/lib/file.txt")[2]
        # committed inside, its new commit is what the checks read, and `git add -A` would keep the old pointer
        g("commit", "-qam", "inner", cwd=lib)
        gate, cand, why = refused("grep -qx edited vendor/lib/file.txt")
        assert "leaves unstaged" in why and "vendor/lib" in why, why
        subprocess.run(re.search(r"Run `(git add -f -- [^`]+)`", why)[1], shell=True, cwd=proj, check=True, capture_output=True)
        assert "ACCEPTED" in run(*gate, "accept", cand)
        g("commit", "-m", "the new library")
        assert g("ls-tree", "HEAD", "vendor/lib").split()[2] == g("rev-parse", "HEAD", cwd=lib)
        # not checked out, a submodule's folder holds nothing the commit can take: files put there are refused
        g("submodule", "deinit", "-q", "-f", "vendor/lib")
        (lib / "dropped.txt").write_text("dropped")
        _, _, why = refused("test -s vendor/lib/dropped.txt")
        assert "vendor/lib is not checked out, yet files sit in its folder" in why, why
        (lib / "dropped.txt").unlink()
        gate, cand, _ = self._verified(proj, "true")
        assert "ACCEPTED" in run(*gate, "accept", cand)

    def test_shared_accept_refuses_a_committed_loose_pointer_once_it_moves_and_quotes_odd_paths(self):
        proj, g = self._repo()
        inner = proj / "tool"
        inner.mkdir()
        gi = engine.repository(inner)
        g("add", "tool")
        g("commit", "-m", "a pointer no .gitmodules entry backs")
        # committed and left alone, the commit after `accept` changes nothing about it
        gate, cand, _ = self._verified(proj, "true")
        assert "ACCEPTED" in run(*gate, "accept", cand)
        # moved, the commit would record the new pointer, which nobody else can resolve
        (inner / "more.txt").write_text("more")
        gi("add", "more.txt")
        gi("commit", "-m", "more")
        gate, cand, _ = self._verified(proj, "test -s tool/more.txt")
        result = attempt(*gate, "accept", cand)
        assert result.returncode and "tool is a Git repository of its own that no .gitmodules entry names" in result.stderr
        gi("reset", "-q", "--hard", "HEAD~1")
        # a path with a newline in it is quoted in a message, so it cannot break it or forge a line
        odd = proj / "odd\nACCEPTED x"
        odd.mkdir()
        engine.repository(odd)
        gate, cand, _ = self._verified(proj, "true")
        result = attempt(*gate, "accept", cand)
        assert result.returncode and '"odd\\nACCEPTED x/" is a Git repository of its own' in result.stderr, result.stderr
        assert "\nACCEPTED" not in result.stderr

    def test_verify_refuses_malformed_input_naming_what_to_do(self):
        proj, _ = self._repo()
        board, _, _ = started(proj, "Base")
        result = subprocess.run([sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "isolated", "--check", "true",
                                 "--base=--output=x"], capture_output=True, text=True)
        assert result.returncode and "--base takes a ref" in result.stderr, result.stderr
        # a candidate file cut short names what to do, not the field it lacks
        Path(board, "verification.json").write_text("{}")
        result = attempt(sys.executable, SCRIPTS / "verify.py", board, proj, "accept", "c" * 16)
        assert result.returncode and "superseded" in result.stderr, result.stderr

    def test_a_replacement_between_file_and_folder_fingerprints_alike_staged_or_not(self):
        proj, g = self._repo()
        (proj / "config").write_text("c")
        g("add", "config")
        g("commit", "-m", "config")
        # a tracked file replaced by a folder: staging it changes no byte, so no fingerprint either
        (proj / "config").unlink()
        (proj / "config").mkdir()
        (proj / "config" / "app.yml").write_text("a")
        unstaged = verify.source_digest(proj)
        g("add", "-A")
        assert verify.source_digest(proj) == unstaged
        g("commit", "-m", "folder")
        # and the mirror, a tracked folder replaced by a file
        (proj / "config" / "app.yml").unlink()
        (proj / "config").rmdir()
        (proj / "config").write_text("c")
        unstaged = verify.source_digest(proj)
        g("add", "-A")
        assert verify.source_digest(proj) == unstaged

    def test_shared_accept_sees_a_staged_rename_out_of_run_data(self):
        proj, g = self._repo()
        (proj / ".swarm").mkdir()
        (proj / ".swarm" / "note.txt").write_text("note\n")
        g("add", "-f", ".swarm/note.txt")
        g("commit", "-m", "note")
        # a rename wholly within the source passes
        g("mv", "file.txt", "moved.txt")
        gate, cand, _ = self._verified(proj, "test -f moved.txt")
        run(*gate, "accept", cand)
        g("commit", "-m", "move")
        # a rename out of run data stages the deletion of run data, which rename detection would hide
        g("mv", ".swarm/note.txt", "notes.txt")
        gate, cand, _ = self._verified(proj, "test -f notes.txt")
        result = attempt(*gate, "accept", cand)
        assert result.returncode and ".swarm/note.txt" in result.stderr, result.stderr
        remedy = re.search(r"Run `(git reset -q -- [^`]+)`", result.stderr)
        subprocess.run(remedy[1], shell=True, cwd=proj, check=True, capture_output=True)
        assert g("diff", "--cached", "--name-only", "--no-renames") == "notes.txt"
        run(*gate, "accept", cand)

    def test_shared_accept_prints_the_staging_command_without_asking_git_again(self):
        proj, _ = self._repo()
        (proj / "file.txt").write_text("v2")
        gate, cand, board = self._verified(proj, "grep -qx v2 file.txt")
        real_git, real_save = verify.git, verify.save_candidate

        def save(directory, candidate):
            real_save(directory, candidate)
            if candidate.get("accepted"):  # Git fails from here on
                verify.git = lambda *a, **k: (_ for _ in ()).throw(ValueError("git broke"))
        out = io.StringIO()
        try:
            verify.save_candidate = save
            with contextlib.redirect_stdout(out):
                verify.accept(board, proj, cand)
        finally:
            verify.git, verify.save_candidate = real_git, real_save
        assert "Commit with: python3 " in out.getvalue(), out.getvalue()
        # a retry takes the already-accepted path, and names the command again
        assert " commit %s -m " % cand in run(*gate, "accept", cand)

    def test_a_late_verdict_answers_the_candidate_it_was_about(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Late")
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier", "id=agent-v")
        run(*post, "member", "v2", "role=verifier")

        def table():
            return json.loads((board / "verification.json").read_text())

        def last():
            return json.loads(run(*post, "tail").splitlines()[-1])

        run(*post, "ready", "w", text="done")
        a = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        run(*gate, "test", a, "v")  # tested, and no verdict posted on it yet
        run(*post, "ready", "w", text="fixed the tabs")  # the fix B is built on
        b = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        run(*post, "post", "coordinator", "@v please test candidate %s" % b)
        run(*post, "read", "v")  # it has read B's request
        run(*post, "verdict", "v2", text=passing(run(*gate, "test", b, "v2").splitlines()[-1]))
        # v's verdict on A, the candidate it tested, arrives after B replaced it
        out = run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "tabs are dropped"))
        assert "answering candidate %s" % a in out, out
        late = last()
        assert late["candidate"] == a and late["rejects"] == [], late  # w's newer READY, the one B holds, stands
        assert table()["verified_by"] == "v2"  # B's pass is untouched
        # nor is B's review finished: a resumed run wakes v for it
        run(*post, "pause", "decision")
        run(*post, "resume")
        assert "@v " in last()["text"] and "v" in last()["to"], last()
        # a verdict on the candidate on the table still ends its review and withdraws its pass
        run(*post, "read", "v")
        run(*post, "verdict", "v", text=verdict("blocked", note="the check skips the tab case"))
        assert last()["candidate"] == b and "verified_by" not in table()
        run(*gate, "accept", b, ok=False)
        run(*post, "verdict", "v2", text=passing(run(*gate, "test", b, "v2").splitlines()[-1]))
        # one naming a superseded candidate leaves the table alone, and so does acceptance
        run(*post, "verdict", "v", text=verdict("blocked", a, note="never mind"))
        assert last()["candidate"] == a and table()["verified_by"] == "v2"
        assert "ACCEPTED" in run(*gate, "accept", b)

    def test_a_piece_verdict_withdraws_the_report_its_verifier_read(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Piece")

        def last():
            return json.loads(run(*post, "tail").splitlines()[-1])

        run(*post, "ready", "w", ANSWERS, text="done")
        a = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        run(*post, "post", "coordinator", "@v please test candidate %s" % a)
        run(*post, "read", "v")
        run(*post, "verdict", "v", text=verdict("blocked", a, note="the check cannot run"))
        run(*post, "ready", "w", ANSWERS, text="fixed")
        run(*post, "read", "v")  # v has read w's new READY
        json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        run(*post, "post", "coordinator", "@v please test the next candidate")  # not read yet
        # the request v read last names A, yet the NOT PASSED answers the READY it reviewed, which B holds
        run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "still drops tabs"))
        assert last()["candidate"] == a and last()["rejects"] == ["w"], last()
        run(*gate, "prepare", "shared", "--check", "true", ok=False)  # w is no longer ready
        # a READY v has not read is no work its verdict saw
        run(*post, "ready", "w", ANSWERS, text="fixed again")
        json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        run(*post, "verdict", "v", text=verdict("fail", None, ["w"], "the old build also leaked"))
        assert last()["candidate"] == a and last()["rejects"] == [], last()
        json.loads(run(*gate, "prepare", "shared", "--check", "true"))  # w is still ready

    def test_a_verdict_naming_no_candidate_answers_the_one_its_verifier_tested_or_was_asked_to(self):
        proj, _ = self._repo()
        board, post, gate = started(proj, "Bound")
        run(*post, "member", "w")
        for verifier in ("v", "v2"):
            run(*post, "member", verifier, "role=verifier")

        def last():
            return json.loads(run(*post, "tail").splitlines()[-1])

        def tested(name):
            return json.loads((board / "members.json").read_text())["members"][name].get("tested")

        run(*post, "ready", "w", text="done")
        a = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        # a post that only mentions a candidate asks for no test: a later verdict is not bound to it
        run(*post, "post", "coordinator", "@v candidate %s is on the table, more soon" % a)
        run(*post, "read", "v")
        run(*post, "ready", "w", text="again")
        b = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        run(*post, "verdict", "v", text=verdict("blocked", note="the suite cannot start"))
        assert last()["candidate"] == b, last()
        # v tests B; C replaces it; v2 passes C. v's rejection that names C leaves v's own test of B open
        run(*gate, "test", b, "v")
        assert tested("v") == b
        run(*post, "ready", "w", text="third")
        c = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        run(*post, "verdict", "v", text=verdict("blocked", c, note="named on purpose"))
        assert last()["candidate"] == c and tested("v") == b, (last(), tested("v"))
        run(*post, "verdict", "v2", text=passing(run(*gate, "test", c, "v2").splitlines()[-1]))
        # the verdict that names none answers B, the one v tested, and v2's pass of C stands
        run(*post, "verdict", "v", text=verdict("blocked", note="what I tested never built"))
        assert last()["candidate"] == b and tested("v") is None, (last(), tested("v"))
        assert "ACCEPTED" in run(*gate, "accept", c)
        # once C is accepted, a verdict on B still answers B, and withdraws nothing C was made of
        run(*post, "verdict", "v", text=verdict("fail", b, ["w"], "the old build leaked"))
        assert last()["candidate"] == b and last()["rejects"] == [], last()
        assert "Already accepted" in run(*gate, "accept", c)

    def test_shared_accept_counts_only_a_registration_the_commit_will_hold(self):
        library, proj = self._folder(), self._folder()
        engine.repository(library)
        g = engine.repository(proj)
        g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
        # the pointer is staged, its registration is not: .gitmodules is untracked and ignored
        g("rm", "-q", "--cached", ".gitmodules")
        (proj / ".git" / "info" / "exclude").write_text(".gitmodules\n")
        gate, cand, _ = self._verified(proj, "true")
        result = attempt(*gate, "accept", cand)
        assert result.returncode and "vendor/lib is a Git repository of its own that no .gitmodules entry names" in result.stderr, result.stderr

    def test_checks_that_fill_in_a_submodule_of_an_isolated_candidate_do_not_pass(self):
        _, proj, g = self._with_library()
        board, post, gate = team(proj, "Filled")
        g("switch", "-q", "-c", "work")
        (proj / "file.txt").write_text("v2")
        g("commit", "-q", "-am", "work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", commit, text="done")
        # the candidate's checkout has the submodule empty; a check fills it in and reads a file the landed commit will not bring
        check = "git -c protocol.file.allow=always submodule update --init -q vendor/lib && test -s vendor/lib/file.txt"
        cand = json.loads(run(*gate, "prepare", "isolated", "--check", check))["candidate"]
        result = attempt(*gate, "test", cand, "v")
        assert result.returncode and "the checks changed files in the candidate's checkout" in result.stderr, (result.stdout, result.stderr)
        assert "VERIFIED" not in result.stdout
        # filled in by hand between prepare and test, the checkout is no longer the one prepared
        made = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        subprocess.run(["git", "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q", "vendor/lib"],
                       cwd=made["path"], check=True, capture_output=True)
        result = subprocess.run([*gate, "test", made["candidate"], "v"], capture_output=True, text=True)
        assert result.returncode and "changed since it was prepared" in result.stderr, (result.stdout, result.stderr)

    def test_a_deinitialised_submodule_voids_a_shared_pass_that_read_it(self):
        with tempfile.TemporaryDirectory() as t_inner, tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            inner, library, proj = Path(t_inner).resolve(), Path(t_sub).resolve(), Path(t).resolve()
            engine.repository(inner)
            gl = engine.repository(library)
            gl("-c", "protocol.file.allow=always", "submodule", "add", str(inner), "deps/inner")
            gl("commit", "-m", "add inner")
            g = engine.repository(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("commit", "-m", "add the library")
            g("-c", "protocol.file.allow=always", "submodule", "update", "--init", "--recursive")
            checked = verify.source_digest(proj)
            # the inner submodule of a clean checked-out one, deinitialised: its files are gone from the checks too
            g("-C", "vendor/lib", "submodule", "deinit", "-q", "-f", "deps/inner")
            assert verify.source_digest(proj) != checked
            # files dropped into it then are read by the checks, shown by no status, and held by no commit
            (proj / "vendor" / "lib" / "deps" / "inner" / "dropped.txt").write_text("dropped")
            gate, cand, _ = self._verified(proj, "test -s vendor/lib/deps/inner/dropped.txt")
            result = attempt(*gate, "accept", cand)
            assert result.returncode and "vendor/lib/deps/inner is not checked out" in result.stderr, result.stderr
            (proj / "vendor" / "lib" / "deps" / "inner" / "dropped.txt").unlink()
            g("-C", "vendor/lib", "-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init")
            assert verify.source_digest(proj) == checked
            gate, cand, _ = self._verified(proj, "test -s vendor/lib/file.txt")
            g("submodule", "deinit", "-q", "-f", "vendor/lib")  # the file the check read is gone
            result = attempt(*gate, "accept", cand)
            assert result.returncode and "source files changed" in result.stderr, (result.stdout, result.stderr)
            # the isolated view is unchanged: an empty submodule and a clean checked-out one stand for one commit
            empty = verify.source_digest(proj, pointers=True)
            g("-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init")
            assert verify.source_digest(proj, pointers=True) == empty

    def test_an_accept_retry_runs_the_index_guards_again(self):
        proj, g = self._repo()
        (proj / "file.txt").write_text("v2")
        (proj / "new.txt").write_text("new")
        gate, cand, _ = self._verified(proj, "grep -qx v2 file.txt && test -s new.txt")
        assert "ACCEPTED" in run(*gate, "accept", cand)

        def refused():
            result = attempt(*gate, "accept", cand)
            assert result.returncode and "Commit with" not in result.stdout, (result.stdout, result.stderr)
            return result.stderr

        # run data staged after the first acceptance: the fingerprint leaves it out, so only the guard sees it
        (proj / ".swarm" / "notes").write_text("mine")
        g("add", "-f", ".swarm/notes")
        why = refused()
        assert ".swarm/notes" in why, why
        subprocess.run(re.search(r"Run `(git reset -q -- [^`]+)`", why)[1], shell=True, cwd=proj, check=True)
        g("add", "file.txt")  # a staged subset is no matter: the commit action stages the verified files anew
        line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
        landing = line[len("Commit with: "):].replace("<message>", "land")
        # an edit after acceptance is not what passed: the commit action refuses it and commits nothing
        (proj / "file.txt").write_text("unread")
        late = subprocess.run(landing, shell=True, cwd=proj, capture_output=True, text=True)
        assert late.returncode and "source files changed after acceptance" in late.stderr, late.stderr
        assert g("log", "--format=%s", "-1") != "land"
        (proj / "file.txt").write_text("v2")
        # as verified, it commits exactly the verified files, whatever was staged meanwhile
        out = subprocess.run(landing, shell=True, cwd=proj, check=True, capture_output=True, text=True).stdout
        assert "COMMITTED " + cand in out, out
        assert g("show", "--name-only", "--format=", "HEAD").splitlines() == ["file.txt", "new.txt"]
        assert g("status", "--porcelain") == ""
        # A second commit of what landed finds HEAD already holding it: no change to what was accepted, and nothing
        # to commit (the retry used to be refused as "source files changed after acceptance").
        again = subprocess.run(landing, shell=True, cwd=proj, capture_output=True, text=True)
        assert again.returncode == 0, (again.stdout, again.stderr)
        assert "Nothing to commit: HEAD already holds the verified files" in again.stdout, (again.stdout, again.stderr)

    # A check's output goes to a log under the run folder; the verifier sees a summary and a bounded tail.

    def _checked(self, proj, *checks, env=None):
        """A new run in PROJ whose one worker is ready, and a shared candidate of CHECKS tested once:
        (gate, prepared candidate, run, the test's result)."""
        board, post, gate = team(proj, "Logs")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", *[arg for check in checks for arg in ("--check", check)]))
        result = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True, env=env)
        return gate, cand, Path(board), result

    def test_a_passing_check_shows_its_summary_and_tail_and_logs_everything(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        _, cand, board, result = self._checked(proj, 'seq 1 5000; echo "Ran 5000 tests OK"', "seq 1 20")
        assert result.returncode == 0, result.stderr
        log = board / "checks" / f"{cand['candidate']}-attempt01-check01.log"
        assert log.read_text() == "".join(f"{n}\n" for n in range(1, 5001)) + "Ran 5000 tests OK\n"
        lines = result.stdout.splitlines()
        assert lines[1].startswith("Exit 0 in ") and lines[1].endswith(f", 5001 lines (23911 bytes) of output, log: {log}"), lines[1]
        # the summary line and a few before it, and nothing more of the output
        assert lines[2:8] == ["4997", "4998", "4999", "5000", "Ran 5000 tests OK", "$ seq 1 20"], lines
        # a short pass is shown whole
        assert lines[8].startswith("Exit 0 in ") and ", 20 lines (51 bytes) of output, log: " in lines[8], lines[8]
        assert lines[9:-1] == [str(n) for n in range(1, 21)], lines
        assert lines[-1].startswith("VERIFIED "), lines

    def test_a_failing_check_shows_a_bounded_tail_and_the_log_holds_the_error(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        noisy = "printf 'FAIL: %s error\\n' decisive >&2; seq 1 20000; exit 1"
        wide = "for i in $(seq 1 100); do printf '%0200d\\n' $i; done; exit 4"
        _, cand, board, result = self._checked(proj, noisy, wide)
        assert result.returncode and "verification failed: " in result.stderr, result.stderr
        logs = board / "checks"
        first, second = (logs / f"{cand['candidate']}-attempt01-check0{n}.log" for n in (1, 2))
        assert first.read_text().startswith("FAIL: decisive error\n1\n")
        assert "FAIL: decisive error" not in result.stdout, result.stdout[:500]
        out = result.stdout.split("$ ")
        noisy_out, wide_out = out[1], out[2]
        assert f"Exit 1 in " in noisy_out and f", 20001 lines (108915 bytes) of output, log: {first}" in noisy_out
        assert "\n19941\n" in noisy_out and "\n19940\n" not in noisy_out and noisy_out.count("\n") < 70, noisy_out
        assert f"(the last 60 of 20001 lines; Grep the log for the rest, then Read the lines you need: {first})" in noisy_out
        # long lines are held to the byte limit, whole lines only
        assert f"Exit 4 in " in wide_out and str(second) in wide_out
        shown = [line for line in wide_out.splitlines() if len(line) == 200]
        assert 0 < len(shown) < 60 and shown[-1] == "%0200d" % 100 and len(wide_out) < 4000 + 1000, len(wide_out)
        assert f"(the last {len(shown)} of 100 lines; " in wide_out, wide_out[-300:]

    def test_a_checks_stderr_and_stdout_reach_its_log_in_order(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        _, cand, board, result = self._checked(proj, "echo one; echo two >&2; echo three; echo four >&2; exit 1")
        assert result.returncode
        log = board / "checks" / f"{cand['candidate']}-attempt01-check01.log"
        assert log.read_text() == "one\ntwo\nthree\nfour\n"
        assert "one\ntwo\nthree\nfour\n(the last 4 of 4 lines; " in result.stdout, result.stdout

    def test_a_timed_out_check_leaves_what_it_printed_in_its_log(self):
        proj = self._folder()
        (proj / "app.txt").write_text("ok")
        env = dict(os.environ, SWARM_VERIFY_TIMEOUT="0.5")
        _, cand, board, result = self._checked(proj, "echo before; echo also >&2; sleep 30", env=env)
        assert result.returncode and "timed out after 0.5s" in result.stderr, result.stderr
        log = board / "checks" / f"{cand['candidate']}-attempt01-check01.log"
        assert log.read_text() == "before\nalso\n"
        assert "Timed out after 0.5s in " in result.stdout and f"2 lines (12 bytes) of output, log: {log}" in result.stdout
        assert "before\nalso\n(the last 2 of 2 lines; " in result.stdout, result.stdout

    def test_a_timeout_reports_earlier_failures_and_runs_the_next_check(self):
        with tempfile.TemporaryDirectory() as t:
            env = dict(os.environ, SWARM_VERIFY_TIMEOUT="0.2")
            _, _, _, result = self._checked(Path(t).resolve(), "exit 7", "sleep 15", "echo ran-after-timeout", env=env)
            assert result.returncode and "exit 7; sleep 15 (timed out after 0.2s)" in result.stderr, result.stderr
            assert "Exit 0" in result.stdout and result.stdout.count("ran-after-timeout") == 2, result.stdout

    def test_output_is_bounded_and_an_overrun_is_a_failure(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryFile() as output:
            with mock.patch.object(verify, "MAX_CHECK_OUTPUT", 1 << 20):
                with self.assertRaises(verify.CheckOutputLimit):
                    verify.run_check("head -c 2097152 /dev/zero", t, 10, output)
            assert output.tell() == 1 << 20

    def test_background_logging_does_not_extend_a_completed_check(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryFile() as output:
            assert verify.run_check("yes background & printf 'foreground\\n'; exit 0", t, 0.5, output) == 0
            output.seek(0)
            assert b"foreground\n" in output.read()

    def test_a_verifiers_test_moves_out_what_its_checks_left_or_names_it(self):
        proj, _ = self._repo()
        _, cand, board, result = self._checked(proj, "echo 1 > coverage.xml")
        into = board / "check-output" / (cand["candidate"] + "-attempt01-from-checkout")
        assert result.returncode == 0, result.stderr
        assert "new files in the checkout (1): coverage.xml. They are no part of the candidate" in result.stdout, result.stdout
        assert (into / "coverage.xml").read_text() == "1\n" and not (proj / "coverage.xml").exists()
        _, _, _, result = self._checked(proj, "echo 1 > coverage.xml; exit 3")  # a failure leaves none either
        assert result.returncode and "verification failed: echo 1" in result.stderr, result.stderr
        assert not (proj / "coverage.xml").exists()
        _, _, _, result = self._checked(proj, "mkdir out; touch out/coverage.xml; chmod 555 out")  # not to be moved
        assert result.returncode and "new untracked files: out/coverage.xml" in result.stderr, result.stderr
        assert "SWARM_VERIFY_OUTPUT_DIR" in result.stderr and (proj / "out" / "coverage.xml").exists()
        (proj / "out").chmod(0o755)
        (proj / "out" / "coverage.xml").unlink()
        # A writer whose turn has not ended may have made it: nothing is moved.
        board, post, gate = team(proj, "Open")
        run(*post, "ready", "w", text="done")
        verify.event(board, "step", actor="w")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "echo 1 > coverage.xml"))["candidate"]
        result = attempt(*gate, "test", cand, "v")
        assert result.returncode and "new untracked files: coverage.xml" in result.stderr, result.stderr
        assert (proj / "coverage.xml").exists() and not list((board / "check-output").glob("*-from-checkout"))
        (proj / "coverage.xml").unlink()
        _, _, _, result = self._checked(proj, 'touch "$SWARM_VERIFY_OUTPUT_DIR/coverage.xml"')
        assert result.returncode == 0, result.stderr
        assert not (proj / "coverage.xml").exists()

    def test_logs_change_nothing_verification_records_or_accepts(self):
        proj, g = self._repo()
        source = proj / "file.txt"
        mtime = source.stat().st_mtime_ns
        source.write_text("v2")
        g("config", "core.trustctime", "false")
        # A same-size edit at the index timestamp must trigger Git's content check when using a private index.
        os.utime(source, ns=(mtime, mtime))
        os.utime(proj / ".git/index", ns=(mtime, mtime))
        board, post, gate = team(proj, "Logs")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "cat file.txt; echo checked"))
        prepared = json.loads((board / "verification.json").read_text())
        first = run(*gate, "test", cand["candidate"], "v")
        again = run(*gate, "test", cand["candidate"], "v")
        # the line and the record are what they were: the attempt and the pass are all a test adds
        assert first.splitlines()[-1] == again.splitlines()[-1] == f"VERIFIED {cand['candidate']} {cand['digest']}", again
        tested = json.loads((board / "verification.json").read_text())
        # the attempt and the pass are all a test adds, and that the pass's verifier was active when it gave it
        assert {k: v for k, v in tested.items() if k not in ("attempt", "verified_by", "verifier_active", "verifiers")} == prepared
        assert tested["verified_by"] == "v" and len(tested["attempt"]) == 32
        # one log per attempt, the earlier one kept
        assert sorted(log.name for log in (board / "checks").iterdir()) == [
            f"{cand['candidate']}-attempt01-check01.log", f"{cand['candidate']}-attempt02-check01.log"]
        # outside the fingerprint and out of the commit, even with nothing ignoring run data
        (proj / ".swarm" / ".gitignore").unlink()
        run(*post, "verdict", "v", text=passing(again.splitlines()[-1]))
        line = next(line for line in run(*gate, "accept", cand["candidate"]).splitlines() if line.startswith("Commit with: "))
        out = subprocess.run(line[len("Commit with: "):].replace("<message>", "land"), shell=True, cwd=proj,
                             check=True, capture_output=True, text=True).stdout
        assert "COMMITTED " + cand["candidate"] in out, out
        assert g("show", "--name-only", "--format=", "HEAD").splitlines() == ["file.txt"]

    def test_two_attempts_that_count_alike_still_get_a_log_each(self):
        with tempfile.TemporaryDirectory() as t:
            logs = Path(t)
            # both count the logs before either has made its own
            with mock.patch.object(Path, "glob", lambda *a, **k: iter(())):
                first, second = verify.reserve(logs, "cand"), verify.reserve(logs, "cand")
            assert (first, second) == (1, 2), (first, second)
            assert sorted(p.name for p in logs.iterdir()) == ["cand-attempt01-check01.log", "cand-attempt02-check01.log"]
            assert verify.reserve(logs, "cand") == 3

    def test_logs_stay_out_of_an_isolated_candidate(self):
        proj = self._folder()
        _, _, board, post, gate = self._isolated_candidate(proj, lambda g: ((proj / "file.txt").write_text("v2"), g("add", "file.txt")))
        cand = json.loads(run(*gate, "prepare", "isolated", "--check", "cat file.txt"))
        line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
        assert line == f"VERIFIED {cand['candidate']} {cand['commit']}"
        assert (Path(board) / "checks" / f"{cand['candidate']}-attempt01-check01.log").read_text() == "v2"
        run(*post, "verdict", "v", text=passing(line))
        assert "ACCEPTED " in run(*gate, "accept", cand["candidate"])


class DiffHygiene(Folders):
    """`prepare` refuses a candidate whose change has a mechanical defect its worker did not declare."""

    BIG = "".join(f"line {n}\n" for n in range(30))

    def _prepare(self, files, changes, report="done", mode="isolated", flags=(), keep=None, declares=(), in_process=False):
        """The result of `prepare MODE FLAGS` for one worker that turned FILES into CHANGES (None deletes) and reported
        REPORT, declaring DECLARES (`kind:target`). The project is made in KEEP, when given, and left there.
        IN_PROCESS reads the diff guards here instead (`_hygiene`), on the same board and commits."""
        with tempfile.TemporaryDirectory() as t:
            proj = Path(keep or t).resolve()
            g = engine.repository(proj, files)
            board, post, _ = team(proj, "Hygiene")
            if mode == "isolated":
                g("switch", "-q", "-c", "work")
            for name, content in changes.items():
                (proj / name).unlink() if content is None else (proj / name).write_text(content)
            commit = []
            if mode == "isolated":
                g("add", "-A", "--", ":/", ":(exclude).swarm")
                g("commit", "-q", "-m", "work")
                commit = [g("rev-parse", "HEAD")]
                g("switch", "-q", "main")
            run(*post, "ready", "w", *commit, *("--declare=" + one for one in declares), text=report)
            if in_process:
                if commit:  # the caller check reads the work tree, which in `integrate` is the candidate's checkout
                    g("switch", "-q", "--detach", commit[0])
                return self._guards(Path(board), proj, mode, g("rev-parse", "main") if commit else None, commit, flags)
            return attempt(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", mode, "--check", "true", *flags)

    def _hygiene(self, files: "dict[str, str | None]", changes: "dict[str, str | None]", report: str = "done",
                 mode: str = "isolated", flags: "tuple[str, ...]" = (), declares: "list[str] | tuple[str, ...]" = ()
                 ) -> subprocess.CompletedProcess:
        """`_prepare` with the diff guards read in this process: the same fixture, board and READY, no `prepare` child.
        For a row about the READY's words or what `check_hygiene` itself refuses of an `--allow`; `_issues` reads the rest."""
        return self._prepare(files, changes, report, mode, flags, declares=declares, in_process=True)

    @staticmethod
    def _issues(files: "dict[str, str | None]", changes: "dict[str, str | None]", mode: str = "isolated",
                flags: "tuple[str, ...]" = (), declares: "list[str] | tuple[str, ...]" = ()) -> subprocess.CompletedProcess:
        """`hygiene_issues` for one worker that turned FILES into CHANGES (None deletes), on a bare repository: no board,
        no READY post, no `prepare`. Its reports are shaped as `check_hygiene` builds them: the READY's fields, DECLARES
        stored through `allowances` as `ready` stores them, then the coordinator's `--allow` FLAGS through `allowances`.
        What `check_hygiene` adds (an `--allow` naming nothing) is `_hygiene`'s. Isolated: the worker's commit against
        the one before, its tree checked out as `integrate` leaves it; shared: the files left in the checkout against
        HEAD. Issues are exit 1 with the lines on stderr, as `prepare` refuses them."""
        assert set(flags[::2]) <= {"--allow"}, flags
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = engine.repository(proj, {})
            for step in (files, changes):
                for name, content in step.items():
                    (proj / name).parent.mkdir(parents=True, exist_ok=True)
                    (proj / name).unlink() if content is None else (proj / name).write_text(content)
                if step is files or mode == "isolated":
                    g("add", "-A")
                    g("commit", "-q", "-m", "x")
            found = verify.repository(proj)
            ready = {"answers": {}, **({"declares": verify.allowances(list(declares))} if declares else {})}
            reports = [ready, {"answers": {}, "declares": verify.allowances(list(flags[1::2]) or None)}]
            if mode == "isolated":
                issues = verify.hygiene_issues(proj, g("rev-parse", "HEAD~1"), g("rev-parse", "HEAD"), reports, [found[1]])
            else:
                issues = verify.hygiene_issues(proj, "HEAD", None, reports, verify.not_source(found))
        return subprocess.CompletedProcess(flags, 1 if issues else 0, "", "\n".join(issues))

    @staticmethod
    def _guards(board: Path, proj: Path, mode: str, base: "str | None", commit: "list[str]",
                flags: "tuple[str, ...]") -> subprocess.CompletedProcess:
        """What `prepare` says of the candidate's diff, as it reaches it: `--allow` read by `allowances` (main), the
        workers by `inputs`, then `check_hygiene` on the worker's commit against BASE (isolated, where `integrate`
        runs it on the merge of that commit, which holds the same tree) or `shared_hygiene` on the checkout. A refusal
        is exit 1 with the message on stderr, as `prepare` ends on it."""
        assert set(flags[::2]) <= {"--allow"}, flags  # the only flag these fixtures pass
        try:
            allowed = verify.allowances(list(flags[1::2]) or None)
            recorded = verify.inputs(board, mode)
            if mode == "isolated":
                verify.check_hygiene(board, proj, [(proj, base, [verify.repository(proj)[1]], "")], commit[0], recorded, allowed)
            else:
                verify.shared_hygiene(board, proj, recorded, allowed)
        except ValueError as error:
            return subprocess.CompletedProcess(flags, 1, "", str(error))
        return subprocess.CompletedProcess(flags, 0, "", "")

    @staticmethod
    def _refused(result: subprocess.CompletedProcess, label: object, *said: str, unsaid: "tuple[str, ...]" = ()) -> None:
        """RESULT is a refusal that says each of SAID and none of UNSAID; LABEL names the row in any failure."""
        assert result.returncode, (label, "passed", result.stderr)
        for text in said:
            assert text in result.stderr, (label, text, result.stderr)
        for text in unsaid:
            assert text not in result.stderr, (label, text, result.stderr)

    @staticmethod
    def _passes(result: subprocess.CompletedProcess, label: object) -> None:
        assert result.returncode == 0, (label, result.stderr)

    def test_a_whole_file_rewrite_is_refused_unless_declared(self):
        rewritten = "".join(f"other {n}\n" for n in range(15)) + self.BIG[self.BIG.index("line 15"):]
        # End to end: the refusal isolated and shared (`prepare` reaches the guard from both), and an isolated READY's
        # --declare reaching it through the board. Every other row reads the guard in this process.
        for mode, declare in (("isolated", self._prepare), ("shared", self._issues)):
            refused = self._prepare({"big.txt": self.BIG}, {"big.txt": rewritten}, mode=mode)
            self._refused(refused, ("rewritten", mode), "big.txt lost 15 of its 30 lines (50%)", "--declare=rewrite:big.txt",
                          unsaid=("READY report",))
            declared = declare({"big.txt": self.BIG}, {"big.txt": rewritten}, mode=mode, declares=["rewrite:./big.txt"])
            self._passes(declared, ("declared", mode))
        # Another file's declaration is no blanket one, a small edit is no rewrite, and neither is a short file.
        other = self._issues({"big.txt": self.BIG}, {"big.txt": rewritten}, declares=["rewrite:small.txt"])
        self._refused(other, "another file declared", "big.txt")
        self._passes(self._issues({"big.txt": self.BIG}, {"big.txt": self.BIG.replace("line 3\n", "three\n")}), "a small edit")
        self._passes(self._issues({"short.txt": "a\nb\nc\n"}, {"short.txt": "x\ny\nz\n"}), "a short file")
        # A file deleted or moved loses every line and is no rewrite.
        for mode in ("isolated", "shared"):
            self._passes(self._issues({"big.txt": self.BIG, "keep.txt": "k\n"}, {"big.txt": None}, mode=mode), ("deleted", mode))
            moved = self._issues({"big.txt": self.BIG}, {"big.txt": None, "moved.txt": self.BIG}, mode=mode)
            self._passes(moved, ("moved", mode))

    def test_a_lost_trailing_newline_is_refused(self):
        # End to end isolated (`prepare` reaches the guard); shared and every other row read it in this process.
        for prepare, mode in ((self._prepare, "isolated"), (self._issues, "shared")):
            refused = prepare({"a.txt": "one\ntwo\n"}, {"a.txt": "one\ntwo\nthree"}, mode=mode)
            self._refused(refused, ("lost", mode), "a.txt lost the newline at its end")
        for declares, flags in ((["newline:a.txt"], ()), ((), ("--allow", "newline:a.txt"))):  # meant, and said so
            meant = self._issues({"a.txt": "one\ntwo\n"}, {"a.txt": "one\ntwo\nthree"}, flags=flags, declares=declares)
            self._passes(meant, (declares, flags))
        # A path with a space in it is declared and allowed whole; a declaration quoted in a pasted log is none.
        spaced = ({"with space.txt": "one\n"}, {"with space.txt": "one\ntwo"})
        self._passes(self._issues(*spaced, declares=["newline:with space.txt"]), "declared with its space")
        self._passes(self._issues(*spaced, flags=("--allow", "newline:with space.txt")), "allowed with its space")
        self._refused(self._issues(*spaced, declares=["newline:with"]), "declared up to its space")
        # A READY's words declare nothing, in a pasted log or not: only its declares field does.
        for report in ("the log:\n```\nNEWLINE: a.txt\n```", "NEWLINE: a.txt"):
            said = self._hygiene({"a.txt": "one\n"}, {"a.txt": "one\ntwo"}, report)
            self._refused(said, report, "a.txt lost the newline", "--declare=newline:a.txt", unsaid=("in the READY report",))
        self._passes(self._issues({"a.txt": "one\ntwo"}, {"a.txt": "one\ntwo\nthree"}), "it never had one")
        # A new file, a deleted one and a binary one have no newline to lose.
        other = self._issues({"a.txt": "one\n", "b.bin": "x\0y\n", "gone.txt": "g\n"},
                              {"new.txt": "no newline", "b.bin": "x\0z", "gone.txt": None})
        self._passes(other, "a new, a deleted and a binary file")

    def test_a_declaration_means_one_file_and_each_report_is_read_alone(self):
        files = {"cfg": "a\n", "cfg test.txt": "a\n"}
        refused = self._issues(files, {"cfg": "b", "cfg test.txt": "b"}, declares=["newline:cfg test.txt"])
        self._refused(refused, "the other file declared", "cfg lost the newline", unsaid=("cfg test.txt lost",))
        # A code fence the worker left open hides nothing of the coordinator's.
        allowed = self._hygiene(files, {"cfg": "b"}, "done\n```\na log", flags=("--allow", "newline:cfg"))
        self._passes(allowed, "allowed after an open fence")

    def test_a_structured_declaration_waives_no_file_its_target_begins_with(self):
        # Only `cfg` changes: a READY's declares field and the coordinator's --allow name `cfg test.txt` and nothing else.
        files = {"cfg": "a\n", "cfg test.txt": "a\n"}
        refused = self._issues(files, {"cfg": "b"}, declares=["newline:cfg test.txt"])
        self._refused(refused, "declared", "cfg lost the newline")
        # The coordinator's allowance naming no changed path is refused outright (see the allowance test).
        refused = self._hygiene(files, {"cfg": "b"}, flags=("--allow", "newline:cfg test.txt"))
        self._refused(refused, "allowed", "names nothing the candidate changes")

    def test_formatting_mixed_with_real_changes_is_refused_unless_declared(self):
        files = {"a.ts": "if (x) {\n  y()\n}\n", "b.ts": "let n = 1\n", "c.py": "if x:\n    y()\n"}
        spaced = "if (x) {\n    y()\n}\n"
        # End to end isolated (`prepare` reaches the guard); shared and every other row read it in this process.
        for prepare, mode in ((self._prepare, "isolated"), (self._issues, "shared")):
            refused = prepare(files, {"a.ts": spaced, "b.ts": "let n = 2\n"}, mode=mode)
            self._refused(refused, ("mixed", mode), "a.ts changed in whitespace only", "b.ts")
        self._passes(self._issues(files, {"a.ts": spaced, "b.ts": "let n = 2\n"}, declares=["reformat:a.ts"]), "declared")
        self._passes(self._issues(files, {"a.ts": spaced}), "formatting alone")  # one kind of change
        # A new file is a real change; indentation is meaning in Python, so a re-indent there is no formatting.
        new = self._issues(files, {"a.ts": spaced, "new.ts": "let m = 1\n"}, mode="shared")
        self._refused(new, "beside a new file", "new.ts")
        self._passes(self._issues(files, {"c.py": "if x:\n  y()\n", "b.ts": "let n = 2\n"}), "a Python re-indent")

    def test_a_removed_public_symbol_with_a_caller_left_is_refused_unless_declared(self):
        py = {"lib.py": "def helper():\n    return 1\n\n\ndef kept():\n    return 2\n", "app.py": "from lib import helper\nhelper()\n"}
        gone = {"lib.py": "def kept():\n    return 2\n"}
        # End to end isolated (`prepare` reaches the guard), and the allowance below; every other row in this process.
        for prepare, mode in ((self._prepare, "isolated"), (self._issues, "shared")):
            refused = prepare(py, gone, mode=mode)
            self._refused(refused, ("removed", mode), 'app.py:1 still refers to "helper"')
        self._passes(self._issues(py, gone, declares=["removed:helper"]), "declared")
        spaced = self._issues({"mod dir/lib.py": py["lib.py"], "mod dir/app.py": py["app.py"]},
                               {"mod dir/lib.py": gone["lib.py"]}, mode="shared")
        self._refused(spaced, "a folder with a space", 'mod dir/app.py:1 still refers to "helper"')
        # The coordinator's own override wakes no worker, and stays on the record for the verifier and the export.
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        allowed = self._prepare(py, gone, flags=("--allow", "removed:helper"), keep=temp.name)
        assert allowed.returncode == 0, allowed.stderr
        board = next((Path(temp.name) / ".swarm").glob("reg-*"))
        cand = json.loads((board / "verification.json").read_text())
        assert cand["allowed"] == ["REMOVED: helper"], cand
        tested = run(sys.executable, SCRIPTS / "verify.py", board, temp.name, "test", cand["candidate"], "v")
        assert "Allowed by the coordinator at prepare, past the diff guards; name each in your report: REMOVED: helper" in tested
        assert "allowed these past the diff guards: REMOVED: helper." in Path(
            run(sys.executable, SCRIPTS / "board.py", board, "export")).read_text()
        for flags in (("--allow", "removed:other"), ("--allow", "callers:helper"), ("--allow", "removed:")):
            self._refused(self._hygiene(py, gone, flags=flags), flags)
        self._passes(self._issues(py, {**gone, "app.py": "from lib import kept\nkept()\n"}), "the caller follows")
        # Moved to another file, an import that still names the old module is broken, once and not for each line;
        # one that follows the move is fine, and so is a re-export left behind. A mention that imports nothing is no caller.
        there = {"other.py": "def helper():\n    return 1\n"}
        for mode in ("isolated", "shared"):
            moved = self._issues(py, {**gone, **there}, mode=mode)
            self._refused(moved, ("moved", mode))
            assert moved.stderr.count("app.py:") == 1, (("moved", mode), moved.stderr)
        self._passes(self._issues(py, {**gone, **there, "app.py": "from other import helper\nhelper()\n"}), "the import follows")
        self._passes(self._issues(py, {"lib.py": "from other import helper\n" + gone["lib.py"], **there}), "a re-export left")
        # A mention left in the old module is no re-export: only an import or a binding of the name is.
        said = self._issues(py, {"lib.py": "NAME = 'helper'\n" + gone["lib.py"], **there})
        self._refused(said, "a mention left", "app.py:1")
        bound = self._issues(py, {"lib.py": "import other\nhelper = other.helper\n" + gone["lib.py"], **there})
        self._passes(bound, "a binding left")
        # Imported under another name, the old module no longer gives out this one.
        named = self._issues(py, {"lib.py": "from other import helper as other_helper\n" + gone["lib.py"], **there})
        self._refused(named, "imported under another name", "app.py:1")
        # A namesake another file already defines hides no importer of the removed one, and is itself no caller.
        twin = {**py, "twin.py": "def helper():\n    return 3\n", "use_twin.py": "from twin import helper\nhelper()\n"}
        self._refused(self._issues(twin, gone), "a namesake elsewhere", "app.py:1", unsaid=("use_twin.py",))
        self._passes(self._issues({**py, "app.py": "# helper is gone\nhelper = 3\n"}, gone), "a comment and a binding")
        ts = {"lib.ts": "export function helper() {}\nexport const kept = 1\n", "app.ts": "import { helper } from './lib'\nhelper()\n"}
        refused = self._issues(ts, {"lib.ts": "export const kept = 1\n"})
        self._refused(refused, "TypeScript", 'app.ts:1 still refers to "helper"')
        # The old module importing the moved symbol for its own use exports nothing; a re-export does.
        there = {"other.ts": "export function helper() {}\n"}
        inner = self._issues(ts, {"lib.ts": "import { helper } from './other'\nexport const kept = helper\n", **there})
        self._refused(inner, "imported for its own use", "app.ts:1")
        again = self._issues(ts, {"lib.ts": "export { helper } from './other'\nexport const kept = 1\n", **there})
        self._passes(again, "a TypeScript re-export")
        named = self._issues(ts, {"lib.ts": "export { helper as other } from './other'\nexport const kept = 1\n", **there})
        self._refused(named, "re-exported under another name", "app.ts:1")
        # Removed from two modules, a namesake added elsewhere hides no importer of either.
        two = {**ts, "lib2.ts": "export function helper() {}\n", "app2.ts": "import { helper } from './lib2'\nhelper()\n"}
        both = self._issues(two, {"lib.ts": "export const kept = 1\n", "lib2.ts": "export const two = 2\n", **there})
        self._refused(both, "removed from two modules", "app.ts:1", "app2.ts:1")
        # One module changes the symbol's signature and the other drops it: the importer of the other is still broken.
        kept = self._issues(two, {"lib.ts": "export function helper(a: number) {}\nexport const kept = 1\n",
                                   "lib2.ts": "export const two = 2\n"})
        self._refused(kept, "one changed, one dropped", "app2.ts:1", unsaid=("app.ts:1",))

    def _removed_symbol_case(self, files, gone, symbol, caller):
        """A removal of SYMBOL that leaves CALLER behind: refused naming both, passes declared and allowed. Read in this
        process: the public symbol test runs this rule end to end."""
        label = (symbol, caller, files)
        self._refused(self._issues(files, gone), label, 'still refers to "%s"' % symbol, caller)
        self._passes(self._issues(files, gone, declares=["removed:" + symbol]), ("declared", label))
        self._passes(self._issues(files, gone, flags=("--allow", "removed:" + symbol)), ("allowed", label))

    def test_a_removed_swift_symbol_with_a_caller_left_is_refused_unless_declared(self):
        lib = "public func helper() -> Int { 1 }\nfunc kept() {}\n"
        files = {"Lib.swift": lib, "App.swift": "let n = helper()\n"}
        self._removed_symbol_case(files, {"Lib.swift": "func kept() {}\n"}, "helper", "App.swift:1")
        # Every kind of top-level declaration counts; a private or fileprivate one is no public symbol.
        for kind in ("class", "struct", "enum", "protocol", "actor", "typealias", "final class", "@MainActor struct"):
            refused = self._issues({"Lib.swift": "%s Thing {}\n" % kind, "App.swift": "let t = Thing()\n"}, {"Lib.swift": "\n"})
            self._refused(refused, kind, 'still refers to "Thing"')
        for hidden in ("private", "fileprivate"):
            quiet = self._issues({"Lib.swift": "%s func helper() {}\n" % hidden, "App.swift": "helper()\n"}, {"Lib.swift": "\n"})
            self._passes(quiet, hidden)
        # A method indented in a type is no top-level symbol.
        self._passes(self._issues({"Lib.swift": "struct S {\n    func helper() {}\n}\n", "App.swift": "helper()\n"},
                                   {"Lib.swift": "struct S {}\n"}), "a method")
        # A namesake still defined in another file: the language cannot name the module, so the caller is satisfied.
        twin = self._issues({**files, "Twin.swift": "func helper() -> Int { 2 }\n"}, {"Lib.swift": "func kept() {}\n"})
        self._passes(twin, "a namesake")

    def test_a_removed_rust_item_with_a_caller_left_is_refused_unless_declared(self):
        lib = "pub fn helper() -> i32 { 1 }\nfn kept() {}\n"
        gone = {"src/lib.rs": "fn kept() {}\n"}
        files = {"src/lib.rs": lib, "src/app.rs": "use crate::lib::helper;\n"}
        self._removed_symbol_case(files, gone, "helper", "src/app.rs:1")
        qualified = {"src/lib.rs": lib, "src/app.rs": "fn main() { crate::lib::helper(); }\n"}
        self._removed_symbol_case(qualified, gone, "helper", "src/app.rs:1")
        grouped = {"src/lib.rs": lib, "src/app.rs": "use crate::lib::{other, helper as h};\n"}
        self._removed_symbol_case(grouped, gone, "helper", "src/app.rs:1")
        for item in ("pub(crate) fn Thing()", "pub struct Thing", "pub enum Thing", "pub trait Thing", "pub type Thing = u8",
                     "pub const Thing: u8 = 1", "pub static Thing: u8 = 1", "pub mod Thing", "pub async unsafe fn Thing()"):
            refused = self._issues({"src/lib.rs": item + ";\n", "src/app.rs": "use crate::lib::Thing;\n"}, {"src/lib.rs": "\n"})
            self._refused(refused, item, 'still refers to "Thing"')
        # Not pub, an alias of another name, a bare mention and a namesake elsewhere are no references.
        for lib_text, app in (("fn helper() {}\n", "use crate::lib::helper;\n"),
                              ("pub fn helper() {}\n", "use crate::lib::other as helper;\n"),
                              ("pub fn helper() {}\n", "fn helper() {}\n"),
                              ("pub fn helper() {}\n", "let helper = 1;\n")):
            quiet = self._issues({"src/lib.rs": lib_text, "src/app.rs": app}, {"src/lib.rs": "\n"})
            self._passes(quiet, (lib_text, app))
        self._passes(self._issues({**files, "src/twin.rs": "pub fn helper() {}\n"}, gone), "a namesake")

    def test_a_removed_go_symbol_with_a_caller_left_is_refused_unless_declared(self):
        lib = "package pkg\n\nfunc Helper() int { return 1 }\n\nfunc kept() {}\n"
        files = {"pkg/lib.go": lib, "pkg/app.go": "package pkg\n\nvar n = Helper()\n"}
        self._removed_symbol_case(files, {"pkg/lib.go": "package pkg\n\nfunc kept() {}\n"}, "Helper", "pkg/app.go:3")
        for decl in ("type Thing struct{}", "var Thing = 1", "const Thing = 1", "func Thing[T any]() {}"):
            refused = self._issues({"pkg/lib.go": "package pkg\n\n%s\n" % decl, "pkg/app.go": "package pkg\n\nvar t = Thing\n"},
                                    {"pkg/lib.go": "package pkg\n"})
            self._refused(refused, decl, 'still refers to "Thing"')
        # Lower-case is unexported, and a method with a receiver is no top-level function.
        for lib_text in ("package pkg\n\nfunc helper() int { return 1 }\n", "package pkg\n\nfunc (t T) Helper() int { return 1 }\n"):
            quiet = self._issues({"pkg/lib.go": lib_text, "pkg/app.go": "package pkg\n\nvar n = Helper() + helper()\n"},
                                  {"pkg/lib.go": "package pkg\n"})
            self._passes(quiet, lib_text)

    def test_a_go_mention_in_another_folder_counts_only_when_qualified(self):
        gone = {"pkg/lib.go": "package pkg\n"}
        lib = "package pkg\n\nfunc Helper() int { return 1 }\n"
        bare = self._issues({"pkg/lib.go": lib, "cmd/app.go": "package main\n\nvar n = Helper()\n"}, gone)
        self._passes(bare, "bare")
        qualified = self._issues({"pkg/lib.go": lib, "cmd/app.go": "package main\n\nvar n = pkg.Helper()\n"}, gone)
        self._refused(qualified, "qualified", "cmd/app.go:3")

    def test_a_go_export_moved_within_its_package_is_no_removal(self):
        old = "package api\n\nfunc Parse() int { return 1 }\n\nfunc kept() {}\n"
        files = {"api/old.go": old, "cmd/main.go": "package main\n\nvar n = api.Parse()\n"}
        gone = {"api/old.go": "package api\n\nfunc kept() {}\n"}
        # Moved to another file of the same folder: `api.Parse` still resolves.
        moved = self._issues(files, {**gone, "api/new.go": "package api\n\nfunc Parse() int { return 1 }\n"})
        self._passes(moved, "moved within its package")
        # Removed with the external caller left: refused.
        self._removed_symbol_case(files, gone, "Parse", "cmd/main.go:3")
        # Defined only in another package (or a test file of its own) now: `api.Parse` is still broken.
        for there in ("other/new.go", "api/old_test.go"):
            refused = self._issues({**files, "other/doc.go": "package other\n"}, {**gone, there:"package %s\n\nfunc Parse() int { return 1 }\n" % there.split("/")[0]})
            self._refused(refused, there, "cmd/main.go:3")

    def test_a_commented_out_mention_is_no_reference_in_swift_rust_or_go(self):
        for name, lib, gone, comment, live in (
                ("Lib.swift", "func helper() {}\n", "\n", "// helper()\n/* helper() */ let x = 1\nlet y = 2 // helper()\n",
                 "let x = 1 /* c */ ; helper()\n"),
                ("lib.rs", "pub fn helper() {}\n", "\n", "/// crate::helper\n// use crate::lib::helper;\n/* use a::helper; */\n",
                 "use crate::lib::helper;\n"),
                ("lib.go", "package p\n\nfunc Helper() {}\n", "package p\n", "package p\n\n// Helper()\n/* Helper() */\nvar x = 1\n",
                 "package p\n\nvar x = Helper()\n")):
            ext = name.rsplit(".", 1)[1]
            self._passes(self._issues({name: lib, "app." + ext: comment}, {name: gone}), (name, "commented out"))
            # The same mention outside a comment is a reference.
            self._refused(self._issues({name: lib, "app." + ext: live}, {name: gone}), (name, "live"))

    def test_a_removed_go_name_in_a_grouped_declaration_counts_as_a_public_symbol(self):
        lib = ("package pkg\n\nvar (\n\tAlpha = 1\n\tBeta, gamma = 2, 3\n\thidden = 4\n)\n\n"
               "const (\n\tFirst = iota\n\tSecond\n)\n\ntype T struct {\n\tField string\n}\n")
        app = "package pkg\n\nvar _ = %s\n"

        def without(line):
            return {"pkg/lib.go": lib.replace(line, "", 1)}
        self._removed_symbol_case({"pkg/lib.go": lib, "pkg/app.go": app % "Alpha"}, without("\tAlpha = 1\n"), "Alpha", "pkg/app.go:3")
        self._removed_symbol_case({"pkg/lib.go": lib, "pkg/app.go": app % "Beta"},
                                  {"pkg/lib.go": lib.replace("Beta, gamma", "gamma")}, "Beta", "pkg/app.go:3")
        self._removed_symbol_case({"pkg/lib.go": lib, "pkg/app.go": app % "Second"}, without("\tSecond\n"), "Second", "pkg/app.go:3")
        typed = {"pkg/lib.go": "package pkg\n\ntype (\n\tThing struct{}\n\tOther int\n)\n", "pkg/app.go": app % "Thing"}
        self._removed_symbol_case(typed, {"pkg/lib.go": "package pkg\n\ntype (\n\tOther int\n)\n"}, "Thing", "pkg/app.go:3")
        # A lower-case name, a struct field and a line changed in place are no removed public symbols.
        for line, caller in (("\thidden = 4\n", "hidden"), ("\tField string\n", "Field")):
            self._passes(self._issues({"pkg/lib.go": lib, "pkg/app.go": app % caller}, without(line)), line)
        changed = self._issues({"pkg/lib.go": lib, "pkg/app.go": app % "Alpha"}, {"pkg/lib.go": lib.replace("Alpha = 1", "Alpha = 9")})
        self._passes(changed, "changed in place")

    def test_each_modifier_a_swift_file_scope_takes_leaves_the_declaration_public(self):
        for kind in ("package func", "nonisolated func", "nonisolated(unsafe) var", "dynamic func", "weak var", "unowned let",
                     "unowned(unsafe) let", "private(set) var", "public fileprivate(set) var", "internal(set) var", "package(set) var"):
            self.assertEqual(verify.defined_symbols("Lib.swift", kind + " thing"), ["thing"], kind)
        for hidden in ("private var", "fileprivate func", "private nonisolated func", "    package func"):
            self.assertEqual(verify.defined_symbols("Lib.swift", hidden + " thing"), [], hidden)

    def test_a_removed_name_of_an_export_list_or_a_go_list_is_a_removed_symbol(self):
        ts: "dict[str, str | None]" = {"src/lib.ts": "const one = 1, two = 2\nexport { one, two as deux }\n", "src/app.ts": "import { deux } from './lib'\n"}
        self._removed_symbol_case(ts, {"src/lib.ts": "const one = 1\nexport { one }\n"}, "deux", "src/app.ts:1")
        go = {"pkg/lib.go": "package pkg\n\nvar Alpha, Beta = 1, 2\n", "pkg/app.go": "package pkg\n\nvar _ = Beta\n"}
        self._removed_symbol_case(go, {"pkg/lib.go": "package pkg\n\nvar Alpha = 1\n"}, "Beta", "pkg/app.go:3")
        # The list wrapped over several lines still gives its names out.
        self._passes(self._issues(ts, {"src/lib.ts": "const one = 1, two = 2\nexport {\n  one,\n  two as deux,\n}\n"}), "wrapped")
        for name, line, names in (("a.ts", "export { one as default }", []), ("a.ts", "export { one } from './b'", []),
                                  ("a.ts", "export type { One, };", ["One"]), ("a.go", "var x, Y = 1, 2", ["Y"])):
            self.assertEqual(verify.defined_symbols(name, line), names, line)

    def test_a_namesake_module_at_the_root_is_not_the_one_a_symbol_left(self):
        """A relative import and a dotted one name their module by its path, so a file of the same name at the root is no
        other name for it."""
        ts = {"util.ts": "export const helper = 1\n", "src/util.ts": "export const helper = 1\n"}
        py = {"util.py": "def helper(): pass\n", "pkg/util.py": "def helper(): pass\n"}
        for files, gone, caller, line in ((ts, "util.ts", "src/app.ts", "import { helper } from './util'\n"),
                                          (py, "util.py", "app.py", "from pkg.util import *\nhelper()\n")):
            self._passes(self._issues({**files, caller: line}, {gone: "\n"}), caller)
        self._passes(self._issues({**ts, "app.ts": "import { helper } from './util'\n"}, {"src/util.ts": "\n"}), "the root's own")
        self._refused(self._issues({**ts, "src/app.ts": "import { helper } from '../util'\n"}, {"util.ts": "\n"}), "its own", "src/app.ts:1")

    def test_a_symbol_moved_behind_a_star_or_a_pub_use_still_resolves(self):
        for old, new, defined, star, caller in (
                ("pkg/api.py", "pkg/impl.py", "def helper(): pass\n", "from .impl import *\n", ("app.py", "from pkg.api import helper\n")),
                ("src/api.ts", "src/impl.ts", "export const helper = 1\n", "export * from './impl'\n",
                 ("src/app.ts", "import { helper } from './api'\n")),
                ("src/api.rs", "src/imp.rs", "pub fn helper() {}\n", "pub use crate::imp::helper;\n",
                 ("src/app.rs", "use crate::api::helper;\n")),
                ("src/api.rs", "src/imp.rs", "pub fn helper() {}\n", "pub use crate::imp::*;\n",
                 ("src/app.rs", "use crate::api::helper;\n"))):
            files: "dict[str, str | None]" = {old: defined, caller[0]: caller[1]}
            mention = "# helper\n" if old.endswith(".py") else "// helper\n"
            self._passes(self._issues(files, {old: mention + star, new: defined}), (old, star))
            if "*" in star:  # of a module that does not define it, it gives out nothing
                other = self._issues(files, {old: mention + star, new: defined.replace("helper", "another")})
                self._refused(other, ("another", star), 'still refers to "helper"')

    def test_a_caller_in_a_path_with_a_newline_is_named_and_not_a_crash(self):
        refused = self._issues({"lib.py": "def helper(): pass\n", "we\nird.py": "from lib import helper\n"}, {"lib.py": "\n"})
        self._refused(refused, "newline", 'still refers to "helper"')

    def test_a_write_through_a_pointer_is_code_and_the_body_of_a_block_comment_is_not(self):
        for name, lib, gone, live, body in (
                ("lib.go", "package p\n\nfunc Helper() int { return 1 }\n", "package p\n",
                 "package p\n\nfunc f(p *int) {\n\t*p = Helper()\n}\n", "package p\n\n/* Then\nHelper()\n * Helper()\n*/\nvar x = 1\n"),
                ("lib.rs", "pub fn helper() {}\n", "\n", "fn f(p: &mut i32) {\n    *p = crate::lib::helper();\n}\n",
                 "/* Then\nuse crate::lib::helper;\n * use crate::lib::helper;\n*/\n")):
            files, app = {name: lib}, "app." + name.split(".")[1]
            self._refused(self._issues({**files, app: live}, {name: gone}), (name, "live"), "still refers to")
            self._passes(self._issues({**files, app: body}, {name: gone}), (name, "in a comment"))

    def test_a_raw_string_ends_at_its_own_delimiter(self):
        for name, source in (("a.rs", 'let s = r#"a " /* "#; helper();'), ("a.rs", 'let s = r"\\"; helper(); // "'),
                             ("a.swift", 'let s = #"a " /* "#; helper()')):
            self.assertIn("helper()", verify.strip_comments(name, source), source)

    def test_a_deleted_test_is_its_claimers_where_the_run_folder_is_a_link(self):
        repo = self._folder()
        engine.repository(repo, {"package/tests/test_a.py": "a\n"})
        project = repo / "package"
        (project / ".swarm").symlink_to(self._folder(), target_is_directory=True)
        _, post, gate = started(project, "Linked")
        for args in (("a", "paths=tests/test_a.py"), ("b", "paths=src"), ("v", "role=verifier")):
            run(*post, "member", *args)
        (project / "tests" / "test_a.py").unlink()
        run(*post, "ready", "a", text="deleted")
        run(*post, "ready", "b", "--declare=deleted:package/tests/test_a.py", text="done")
        refused = attempt(*gate, "prepare", "shared", "--check=true")
        self._refused(refused, "another's word", "@a package/tests/test_a.py is a test file")

    def test_a_rust_glob_import_of_the_module_a_symbol_left_is_a_reference(self):
        lib = "pub fn helper() {}\nfn kept() {}\n"
        gone = "fn kept() {}\n"
        for path, glob in (("src/foo.rs", "use crate::foo::*;\n"), ("src/foo/mod.rs", "use crate::foo::*;\n"),
                           ("src/foo.rs", "use crate::{bar, foo::*};\n"), ("src/lib.rs", "use crate::*;\n"),
                           ("src/main.rs", "use crate::*;\n")):
            self._removed_symbol_case({path: lib, "src/app.rs": glob[:-1] + " fn f() { helper(); }\n"}, {path: gone}, "helper", "src/app.rs:1")
        # The glob must sit in a file that also mentions the symbol (the search is for the name). Another module's is none.
        quiet = self._issues({"src/foo.rs": lib, "src/app.rs": "use crate::bar::*; fn f() { helper(); }\n"}, {"src/foo.rs": gone})
        self._passes(quiet, "another module's glob")

    @staticmethod
    def _caller_issues(before, after):
        """verify.caller_issues for a repository whose files go from BEFORE to AFTER (None deletes)."""
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            subprocess.run(["git", "-C", str(root), "init", "-q", "-b", "main"], check=True, env=NO_GIT_ENV)
            for files in (before, after):
                for name, content in files.items():
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).unlink() if content is None else (root / name).write_text(content)
                subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, env=NO_GIT_ENV)
                subprocess.run(["git", "-C", str(root), "-c", "user.name=T", "-c", "user.email=t@example.com", "-c",
                                "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=NO_GIT_ENV)
            return verify.caller_issues(root, ["HEAD~1", "HEAD"], [], set())

    def test_a_go_diff_reads_each_file_once_however_many_lines_changed(self):
        body = lambda tag: "package a\n\nfunc F() {\n" + "".join("\tx%d := %s\n" % (i, tag) for i in range(400)) + "}\n"
        reads, real = [], verify.git

        def counting(root, *args, **kwargs):
            reads.append(args) if args[:1] == ("cat-file",) else None
            return real(root, *args, **kwargs)
        verify.git = counting
        try:
            assert self._caller_issues({"a/a.go": body("1")}, {"a/a.go": body("2")}) == []
        finally:
            verify.git = real
        assert len(reads) <= 4, len(reads)

    def test_a_go_symbol_another_package_defines_too_is_still_a_reference_by_its_package_name(self):
        caller = "package c\n\nimport \"m/a\"\n\nfunc X() { a.%s() }\n"
        empty = {"a/a.go": "package a\n"}
        namesake = {"a/a.go": "package a\n\nfunc New() {}\n", "b/b.go": "package b\n\nfunc New() {}\n"}
        found = self._caller_issues({**namesake, "c/c.go": caller % "New"}, empty)
        assert len(found) == 1 and "c/c.go:5" in found[0], found
        # The namesake's own callers are no reference, and neither is a bare mention in the namesake's folder.
        assert self._caller_issues({**namesake, "c/c.go": caller.replace("a.%s", "b.%s") % "New"}, empty) == []
        assert self._caller_issues({**namesake, "b/use.go": "package b\n\nvar v = New()\n"}, empty) == []
        # A bare mention in the folder the symbol left is one, as that folder's package no longer has it.
        found = self._caller_issues({**namesake, "a/use.go": "package a\n\nvar v = New()\n"}, empty)
        assert len(found) == 1 and "a/use.go:3" in found[0], found
        # Moved to another package: the old package's callers are broken, the new one's are not.
        moved = {"a/a.go": "package a\n", "b/b.go": "package b\n\nfunc Foo() {}\n"}
        before = {"a/a.go": "package a\n\nfunc Foo() {}\n"}
        found = self._caller_issues({**before, "c/c.go": caller % "Foo"}, moved)
        assert len(found) == 1 and "c/c.go:5" in found[0], found
        assert self._caller_issues({**before, "c/c.go": caller.replace("a.%s", "b.%s") % "Foo"}, moved) == []
        # The package clause, not the folder, names the qualifier.
        named = {"a/a.go": "package alpha\n\nfunc New() {}\n", "b/b.go": "package b\n\nfunc New() {}\n"}
        found = self._caller_issues({**named, "c/c.go": caller.replace("a.%s", "alpha.%s") % "New"}, {"a/a.go": "package alpha\n"})
        assert len(found) == 1, found

    def test_a_rust_symbol_another_module_defines_too_is_a_reference_by_its_module_path(self):
        gone = {"src/foo.rs": "\n"}
        before = {"src/foo.rs": "pub fn helper() {}\n", "src/bar.rs": "pub fn helper() {}\n"}
        for text in ("use crate::foo::helper;\n", "use crate::foo::{other, helper};\n", "use crate::{x, foo::{helper as h}};\n",
                     "fn f() { foo::helper(); }\n"):
            found = self._caller_issues({**before, "src/app.rs": text}, gone)
            assert len(found) == 1 and "src/app.rs:1" in found[0], (text, found)
        for text in ("use crate::bar::helper;\n", "fn f() { bar::helper(); }\n", "use crate::bar::{foo, helper};\n", "fn f() { helper(); }\n"):
            assert self._caller_issues({**before, "src/app.rs": text}, gone) == [], text

    def test_a_swift_symbol_a_namesake_defines_too_stays_satisfied_and_a_top_level_let_is_a_symbol(self):
        twin = {"S/A.swift": "func load() {}\n", "S/C.swift": "func load() {}\n", "S/B.swift": "func bar() { load() }\n"}
        assert self._caller_issues(twin, {"S/A.swift": "\n"}) == []  # shortcut: a module's files cannot be told apart
        for decl in ("public let limit = 3", "var limit = 3", "internal var limit = 3"):
            found = self._caller_issues({"S/A.swift": decl + "\n", "S/B.swift": "func bar() { print(limit) }\n"}, {"S/A.swift": "\n"})
            assert len(found) == 1 and "S/B.swift:1" in found[0], (decl, found)
        for decl in ("private let limit = 3", "fileprivate var limit = 3", "    let limit = 3"):
            assert self._caller_issues({"S/A.swift": decl + "\n", "S/B.swift": "func bar() { print(limit) }\n"},
                                       {"S/A.swift": "\n"}) == [], decl

    def test_stripping_comments_is_one_pass_and_an_unclosed_block_comment_runs_to_the_end(self):
        lines = 30000
        swift = 'let globs = """\n' + "    src/a/*.go\n" * lines + '"""\nlet n = helper()\n'
        start = time.process_time()  # this process's own time: a busy machine is no part of it
        code = verify.strip_comments("App.swift", swift)
        assert time.process_time() - start < 3, "quadratic: the old pattern takes over ten seconds here"
        assert "helper()" in code and code.count("/*") == lines  # the triple-quoted block is a string, kept whole
        unclosed = verify.strip_comments("a.go", "package a\n/* open\nvar x = Helper()\n")
        assert unclosed == "package a\n" and verify.strip_comments("a.go", "var a = 1 /* c */ + 2 // d\n") == "var a = 1  + 2 \n"
        start = time.process_time()
        assert verify.imports_symbol("app.go", "package a\n" + "x /* y\n" * lines, "Helper", "a/lib.go") is False
        assert time.process_time() - start < 3

    def test_a_deleted_test_file_goes_to_its_owner_unless_its_own_ready_declares_it(self):
        """No check named a test file that was gone: finding it was left to whoever read the diff."""
        proj = self._folder()
        g = engine.repository(proj, {"tests/test_a.py": "a\n", "tests/test_b.py": "b\n", "src/a.py": "x\n"})
        _, post, gate = started(proj, "Deleted tests")
        run(*post, "member", "a", "paths=tests/test_a.py,src")
        run(*post, "member", "b", "paths=tests/test_b.py")
        run(*post, "member", "v", "role=verifier")
        (proj / "tests" / "test_a.py").rename(proj / "tests" / "test_moved.py")
        (proj / "src" / "a.py").unlink()
        prepare = (*gate, "prepare", "shared", "--check=true")
        run(*post, "ready", "a", text="deleted tests/test_a.py")
        run(*post, "ready", "b", "--declare=deleted:tests/test_a.py", text="done")
        refused = attempt(*prepare)
        assert refused.returncode != 0, refused
        assert "- @a tests/test_a.py is a test file the candidate deletes" in refused.stderr, refused
        assert "--declare=deleted:tests/test_a.py" in refused.stderr, refused
        assert "src/a.py" not in refused.stderr, refused
        assert "@b" not in refused.stderr, refused
        allowed = attempt(*prepare, "--allow=deleted:tests/test_a.py")
        assert allowed.returncode == 0, allowed
        wrong = attempt(*prepare, "--allow=deleted:tests/test_b.py")
        assert "--allow deleted:tests/test_b.py names nothing" in wrong.stderr, wrong
        run(*post, "ready", "a", "--declare=deleted:tests/test_a.py", text="moved it")
        declared = attempt(*prepare)
        assert declared.returncode == 0, declared
        assert g("status", "--porcelain")  # nothing here was committed

    def test_work_a_member_committed_in_the_shared_checkout_is_held_to_the_diff_guards(self):
        """They compared the checkout with its HEAD, so a commit hid a deleted test and a whole rewrite from them; what
        landed already, and what another branch holds, is no work of this candidate."""
        files = {**{"tests/test_%s.py" % name: name + "\n" for name in "abc"}, "long.txt": "".join("line %d\n" % at for at in range(25))}
        for held in (False, True):
            with self.subTest(held=held):
                proj = self._folder()
                home, lead = (proj / "app", "app/") if held else (proj, "")
                home.mkdir(exist_ok=True)
                g = engine.repository(home, files)
                _, post, gate = started(proj, "Committed")
                run(*post, "member", "w", "paths=" + (lead.rstrip("/") or "tests,long.txt"))
                run(*post, "member", "v", "role=verifier")
                (home / "tests" / "test_b.py").unlink()
                (home / "long.txt").write_text("rewritten\n")
                g("commit", "-qam", "the work")
                run(*post, "ready", "w", text="done")
                prepare = (*gate, "prepare", "shared", "--check=true")
                refused = attempt(*prepare)
                assert "@w %stests/test_b.py is a test file the candidate deletes" % lead in refused.stderr, refused
                assert "%slong.txt lost 25 of its 25 lines" % lead in refused.stderr, refused
                (home / "tests" / "test_a.py").unlink()  # uncommitted beside it: both are named
                assert "tests/test_a.py is a test file" in attempt(*prepare).stderr
                run(*post, "ready", "w", text="done")
                cand = json.loads(run(*prepare, *("--allow=%s:%s%s" % (kind, lead, name) for kind, name in (
                    ("deleted", "tests/test_a.py"), ("deleted", "tests/test_b.py"), ("rewrite", "long.txt")))))["candidate"]
                line = passing(run(*gate, "test", cand, "v").splitlines()[-1])
                if not held:  # both are named to the verifier too, whose pass says what it read of them
                    _, _, unsaid = engine.board(str(post[2]), "verdict", "v", stdin=line)
                    assert "changes test files (tests/test_a.py, tests/test_b.py)" in unsaid, unsaid
                run(*post, "verdict", "v", text=json.dumps({**json.loads(line), "unread": [], "unguarded": []}))
                run(*gate, "accept", cand)
                run(*gate, "commit", cand, *(["--in=app"] if held else []), "-m", "land")
                (home / "new.py").write_text("x = 2\n")
                run(*post, "ready", "w", text="more")
                again = attempt(*prepare)
                assert again.returncode == 0, again  # what landed is not judged twice
                # A checkout moved to a commit the run's start is no part of is judged by where the two parted.
                g("checkout", "-q", "--orphan", "apart")
                (home / "tests" / "test_c.py").unlink()
                g("commit", "-qam", "apart")
                run(*post, "ready", "w", text="on another branch")
                apart = attempt(*prepare)
                assert apart.returncode == 0, apart

    def test_the_owner_of_a_deleted_test_file_is_found_from_a_project_below_its_repository(self):
        root = self._folder()
        engine.repository(root, {"app/tests/test_a.py": "a\n", "tests/test_a.py": "a\n"})
        members, reports = {"a": {"paths": "tests"}, "b": {}}, {"a": {}, "b": {}}
        said = verify.deletion_issues(["app/tests/test_a.py", "tests/test_a.py"], root / "app", members, reports, [])
        self.assertRegex(said[0], "^@a app/tests/test_a.py is a test file")
        members["a"]["files"] = "tests"  # granted as one file: what lies under the name is anybody's
        said = verify.deletion_issues(["app/tests/test_a.py"], root / "app", members, reports, [])
        self.assertRegex(said[0], "^app/tests/test_a.py is a test file")

    def test_a_test_file_nobody_claims_may_be_declared_deleted_by_any_worker_whose_work_is_in(self):
        files: "dict[str, str | None]" = {"tests/logo.png": "\0a", "a.py": "x\n"}
        changes: "dict[str, str | None]" = {"tests/logo.png": None}
        with mock.patch.object(verify, "own_claim", lambda member, path: None):
            refused = self._hygiene(files, changes)
            assert refused.returncode, refused
            assert "- tests/logo.png is a test file the candidate deletes" in refused.stderr, refused
            self._passes(self._hygiene(files, changes, declares=["deleted:tests/logo.png"]), "declared")
            self._passes(self._hygiene(files, changes, flags=("--allow", "deleted:tests/logo.png")), "allowed")

    def test_an_allow_naming_nothing_the_candidate_changed_is_refused(self):
        files, changes = {"cfg.txt": self.BIG}, {"cfg.txt": "".join(f"other {n}\n" for n in range(15)) + self.BIG[self.BIG.index("line 15"):]}
        # The first end to end (`prepare` reaches the allowance check); every other row in this process.
        flags = ("rewrite:cfg.txt because the tool wrote it", 'rewrite:"cfg.txt"', "rewrite:other.txt", "reformat:cfg.txt, tidied")
        for prepare, flag in zip((self._prepare, self._hygiene, self._hygiene, self._hygiene), flags):
            refused = prepare(files, changes, flags=("--allow", flag))
            self._refused(refused, flag, "names nothing the candidate changes", flag.partition(":")[2], "nothing after it")
        self._passes(self._hygiene(files, changes, flags=("--allow", "rewrite:cfg.txt")), "rewrite:cfg.txt")
        self._passes(self._hygiene(files, changes, flags=("--allow", "rewrite:./cfg.txt")), "rewrite:./cfg.txt")
        gone = {"src/lib.rs": "fn kept() {}\n"}
        files = {"src/lib.rs": "pub fn helper() {}\nfn kept() {}\n", "src/app.rs": "use crate::lib::helper;\n"}
        refused = self._hygiene(files, gone, flags=("--allow", "removed:nothere"))
        self._refused(refused, "removed:nothere", "names nothing the candidate removes")
        self._passes(self._hygiene(files, gone, flags=("--allow", "removed:helper")), "removed:helper")
        # A worker's own declaration may say more than it changed.
        self._passes(self._issues({"cfg.txt": "a\n"}, {"cfg.txt": "b\n"}, declares=["rewrite:never.txt"]), "declared more")

    def test_a_double_slash_inside_a_string_starts_no_comment(self):
        for name, lib, gone, app, comment in (
                ("Lib.swift", "func helper() {}\n", "\n", 'let u = "a//b"; helper()\n', 'let u = "a//b" // helper()\n'),
                ("lib.rs", "pub fn helper() {}\n", "\n", 'fn f() { let u = "a//b"; crate::lib::helper(); }\n',
                 'fn f() { let u = "a//b"; } // crate::lib::helper()\n'),
                ("lib.go", "package p\n\nfunc Helper() {}\n", "package p\n", 'package p\n\nvar u, _ = "a//b", Helper()\n',
                 'package p\n\nvar u = "a//b" // Helper()\n'),
                ("lib.go", "package p\n\nfunc Helper() {}\n", "package p\n", "package p\n\nvar u, _ = `a//b`, Helper()\n",
                 "package p\n\nvar u = `a//b` // Helper()\n")):
            ext = name.rsplit(".", 1)[1]
            self._refused(self._issues({name: lib, "app." + ext: app}, {name: gone}), (name, app), "still refers to")
            # A real comment after the string is still a comment.
            self._passes(self._issues({name: lib, "app." + ext: comment}, {name: gone}), (name, comment))

    def test_an_import_alias_is_no_caller_of_the_name_it_binds(self):
        for exact in (False, True):
            assert not verify.imports_symbol("c.ts", "import { current as old } from './m'\nold()\n", "old", "m.ts", exact)
            assert verify.imports_symbol("c.ts", "import { old as current } from './m'\n", "old", "m.ts", exact)
            assert not verify.imports_symbol("c.py", "from pkg.m import current as old\nold()\n", "old", "pkg/m.py", exact)
            assert verify.imports_symbol("c.py", "from pkg.m import (\n    old as current,\n)\n", "old", "pkg/m.py", exact)
            # A comment between the names hides none of them.
            for source in ("import {\n  current, // note\n  old,\n} from './m'\n", "import { current, /* x */ old } from './m'\n",
                           "const {\n  a, // note\n  old\n} = require('./m')\n"):
                assert verify.imports_symbol("c.ts", source, "old", "m.ts", exact), source
        ts = {"m.ts": "export function old() {}\nexport function current() {}\n", "app.ts": "import { current as old } from './m'\nold()\n"}
        self._passes(self._issues(ts, {"m.ts": "export function current() {}\n"}), "TypeScript")
        py = {"m.py": "def old():\n    return 1\n\n\ndef current():\n    return 2\n", "app.py": "from m import current as old\nold()\n"}
        self._passes(self._issues(py, {"m.py": "def current():\n    return 2\n"}), "Python")

    def test_a_namesake_hides_no_literal_require_or_dynamic_import_of_the_module_a_symbol_left(self):
        for source, expected in (
                ("const { old } = require('./lib')\nold()\n", True), ("require('./lib').old()\n", True),
                ("const lib = require('./lib')\nlib.old()\n", True), ("const m = await import('./lib.js')\nm.old()\n", True),
                ("const { old } = await import('./lib')\n", True), ("const { old } = require('./twin')\n", False),
                ("require('./twin').old()\n", False), ("const t = require('./twin')\nt.old()\n", False),
                ("const { current: old } = require('./lib')\nold()\n", False)):
            assert verify.imports_symbol("app.js", source, "old", "lib.ts", True) is expected, source
        assert not verify.imports_symbol("app.js", "const { current: old } = require('./lib')\nold()\n", "old", "lib.ts")
        files = {"lib.ts": "export function old() {}\nexport const kept = 1\n", "twin.ts": "export function old() {}\n",
                 "app.js": "const { old } = require('./lib')\nold()\n", "use_twin.js": "const { old } = require('./twin')\nold()\n"}
        refused = self._issues(files, {"lib.ts": "export const kept = 1\n"})
        self._refused(refused, "require of the module it left", "app.js:1", unsaid=("use_twin.js",))

    def test_the_import_rules_read_the_shapes_they_were_written_for(self):
        diff = ("diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1,3 +1 @@\n-def gone(a):\n-    def inner(): pass\n-class Moved:\n+def gone(a, b):\n"
                "diff --git a/x.ts b/x.ts\n--- a/x.ts\n+++ /dev/null\n@@ -1,3 +0,0 @@\n-export default async function load() {}\n-  export const enum Kind { A }\n-const local = 1\n"
                "diff --git a/y.py b/y.py\n--- /dev/null\n+++ b/y.py\n@@ -0,0 +1 @@\n+class Moved:\n")
        assert verify.removed_public_symbols(diff) == {"load": ["x.ts"], "Kind": ["x.ts"]}
        for source, expected in (
                ("from pkg.m import (\n    a,\n    sym as s,\n)\n", True), ("from pkg.m import *\n", True),
                ("import pkg.m as mod\nmod.sym()\n", True), ("from pkg import m\nm.sym()\n", True),
                ("import requests\nrequests.sym()\n", False), ("from other import *\nsym()\n", False),
                ("# from m import sym\nsym = 1\n", False)):
            assert verify.imports_symbol("c.py", source, "sym", "pkg/m.py") is expected, source
        for source, expected in (
                ("import { a, sym as b } from './m'\n", True), ("import type { sym } from './m'\n", True),
                ("import sym from './m'\n", True), ("export { sym } from './m'\n", True),
                ("import * as ns from './m'\nns.sym()\n", True), ("const { sym } = require('./m')\n", True),
                ("const m = await import('./m')\nm?.sym()\n", True), ("require('./m').sym()\n", True),
                ("// import { sym } from './m'\nconst sym = 1\n", False), ("import { symbol } from './m'\n", False),
                ("export const other = 1\nconst sym = 2\nconst s = 'x from '\n", False)):
            assert verify.imports_symbol("c.ts", source, "sym", "m.ts") is expected, source
        assert verify.imports_symbol("c.ts", "import { sym } from '../lib/m.js'\n", "sym", "src/m.ts", True)
        assert not verify.imports_symbol("c.ts", "import { sym } from './other'\n", "sym", "src/m.ts", True)
        assert not verify.imports_symbol("c.py", "from other import sym\n", "sym", "pkg/m.py", True)
        assert verify.names_failure("FAILED tests/t.py::test_x") and not verify.names_failure("x " * 100000 + "ERROR")
        # Through a namespace, only the module the symbol left counts.
        assert verify.imports_symbol("src/c.ts", "import * as api from './m'\napi.sym()\n", "sym", "src/m.ts", True)
        assert not verify.imports_symbol("c.ts", "import * as api from './other'\napi.sym()\n", "sym", "src/m.ts", True)
        # index.* and __init__.py resolve against their module path when exact=True.
        for source, expected in (
                ('import { login } from "./auth"\nlogin()\n', True),
                ('import { login } from "./auth/index"\nlogin()\n', True),
                ('import * as auth from "./auth"\nauth.login()\n', True),
                ('import { login } from "./other"\nlogin()\n', False)):
            assert verify.imports_symbol("src/app.ts", source, "login", "src/auth/index.ts", True) is expected, source
        # Packages sharing a directory name (old/api vs new/api) must not be confused.
        assert not verify.imports_symbol("new/client.ts", 'import { formatLabel } from "./api"\nformatLabel()\n', "formatLabel", "old/api/index.ts", True)
        assert not verify.imports_symbol("app/client.ts", 'import { formatLabel } from "../new/api"\nformatLabel()\n', "formatLabel", "old/api/index.ts", True)
        assert verify.imports_symbol("old/client.ts", 'import { formatLabel } from "./api"\nformatLabel()\n', "formatLabel", "old/api/index.ts", True)
        assert verify.imports_symbol("app/client.ts", 'import { formatLabel } from "../old/api"\nformatLabel()\n', "formatLabel", "old/api/index.ts", True)
        # TS aliases and nested Python packages still match when not contradicting sibling paths.
        assert verify.imports_symbol("app/client.ts", 'import { formatLabel } from "@acme/api"\nformatLabel()\n', "formatLabel", "packages/ui/src/api/index.ts", True)
        assert verify.imports_symbol("app/client.ts", 'import { formatLabel } from "@/api"\nformatLabel()\n', "formatLabel", "src/api/index.ts", True)
        assert verify.imports_symbol("app/client.ts", 'import { formatLabel } from "@acme/old/api"\nformatLabel()\n', "formatLabel", "old/api/index.ts", True)
        assert not verify.imports_symbol("app/client.ts", 'import { formatLabel } from "@acme/new/api"\nformatLabel()\n', "formatLabel", "old/api/index.ts", True)
        assert not verify.imports_symbol("new/client.py", "from .api import format_label\nformat_label()\n", "format_label", "old/api/__init__.py", True)
        assert not verify.imports_symbol("app.py", "from new.api import format_label\nformat_label()\n", "format_label", "old/api/__init__.py", True)
        assert verify.imports_symbol("old/client.py", "from .api import format_label\nformat_label()\n", "format_label", "old/api/__init__.py", True)
        assert verify.imports_symbol("app.py", "from old.api import format_label\nformat_label()\n", "format_label", "old/api/__init__.py", True)
        assert verify.imports_symbol("app.py", "from api import format_label\nformat_label()\n", "format_label", "backend/api/__init__.py", True)
        assert verify.imports_symbol("app.py", "from myproj.old.api import format_label\nformat_label()\n", "format_label", "old/api/__init__.py", True)
        for source, expected in (
                ("from pkg import setup\nsetup()\n", True),
                ("from pkg import *\nsetup()\n", True),
                ("import pkg\npkg.setup()\n", True),
                ("from other import setup\nsetup()\n", False)):
            assert verify.imports_symbol("app.py", source, "setup", "pkg/__init__.py", True) is expected, source
        # Each module a symbol left is kept; one that defines it again, with another signature, lost nothing.
        two = "diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1 +1 @@\n-export const h = 1\n%sdiff --git a/b.ts b/b.ts\n--- a/b.ts\n+++ b/b.ts\n@@ -1 +0,0 @@\n-export const h = 1\n"
        assert verify.removed_public_symbols(two % "") == {"h": ["a.ts", "b.ts"]}
        moved = {}
        assert verify.removed_public_symbols(two % "+export const h = 2\n", moved) == {} and moved == {"h": ["b.ts"]}
        moved = {}
        assert verify.removed_public_symbols("diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1 +0,0 @@\n-def go():\ndiff --git a/n.py b/n.py\n--- /dev/null\n+++ b/n.py\n@@ -0,0 +1 @@\n+def go():\n", moved) == {}
        assert moved == {"go": ["m.py"]}
        # a READY declares by its `declares` field, whatever its text says
        fields = {"text": "READY\nREWRITE: words.py", "declares": ["REMOVED: helper", "NEWLINE: ./cfg"]}
        assert verify.declared(fields, {"text": "READY\nREWRITE: old.py"}) == {
            "REWRITE": set(), "REFORMAT": set(), "REMOVED": {"helper"}, "NEWLINE": {"cfg"}, "DELETED": set()}

    def test_removed_from_index_or_init_with_namesake_and_colon_reason_declared(self):
        ts = {
            "src/auth/index.ts": "export function login() {}\nexport const kept = 1\n",
            "src/other.ts": "export function login() {}\n",
            "app.ts": 'import { login } from "./src/auth"\nlogin()\n',
        }
        refused = self._issues(ts, {"src/auth/index.ts": "export const kept = 1\n"})
        self._refused(refused, "index.ts", 'app.ts:1 still refers to "login"')
        declared = self._issues(ts, {"src/auth/index.ts": "export const kept = 1\n"}, declares=["removed:login"])
        self._passes(declared, "index.ts declared")
        py = {
            "pkg/__init__.py": "def setup():\n    return 1\n\ndef kept():\n    return 2\n",
            "other.py": "def setup():\n    return 3\n",
            "app.py": "from pkg import setup\nsetup()\n",
        }
        refused_py = self._issues(py, {"pkg/__init__.py": "def kept():\n    return 2\n"})
        self._refused(refused_py, "__init__.py", 'app.py:1 still refers to "setup"')
        declared = self._issues(py, {"pkg/__init__.py": "def kept():\n    return 2\n"}, declares=["removed:setup"])
        self._passes(declared, "__init__.py declared")
        # Removing formatLabel from old/api/index.ts must not flag a client importing from new/api/index.ts.
        sibling = {
            "old/api/index.ts": "export function formatLabel() { return 'old' }\nexport const kept = 1\n",
            "new/api/index.ts": "export function formatLabel() { return 'new' }\n",
            "client.ts": 'import { formatLabel } from "./new/api"\nformatLabel()\n',
        }
        self._passes(self._issues(sibling, {"old/api/index.ts": "export const kept = 1\n"}), "a sibling package")
        # Abbreviated flags like --time are rejected (allow_abbrev=False), aligning verify.py with guard.ts.
        abbrev = attempt(sys.executable, SCRIPTS / "verify.py", "/nonexistent", "/nonexistent", "test", "--time", "60", "abc", "v")
        assert abbrev.returncode != 0 and "unrecognized arguments: --time" in abbrev.stderr, abbrev.stderr


class BaselineDiff(Folders):
    """`prepare --baseline-diff` waives a check that fails on the candidate's base in the same way, and nothing else."""

    def _test(self, before, after, *flags, mode="isolated", checks=("sh check.sh",), files=None, changes=None):
        """(the result of `test`, the candidate, the run) for a worker that turned check.sh from BEFORE into AFTER, in
        a project that also holds FILES and where the worker also wrote CHANGES; CHECKS are the candidate's."""
        proj = self._folder()
        g = engine.repository(proj, {"check.sh": before, **(files or {})})
        board, post, gate = team(proj, "Baseline")
        commit = []
        if mode == "isolated":
            g("switch", "-q", "-c", "work")
        (proj / "check.sh").write_text(after)
        (proj / "new.txt").write_text("new\n")
        for name, content in (changes or {}).items():
            (proj / name).write_text(content)
        if mode == "isolated":
            g("add", "check.sh", "new.txt", *(changes or {}))
            g("commit", "-q", "-m", "work")
            commit = [g("rev-parse", "HEAD")]
            g("switch", "-q", "main")
        run(*post, "ready", "w", *commit, text="done")
        prepared = attempt(*gate, "prepare", mode, *(arg for check in checks for arg in ("--check", check)), *flags)
        if prepared.returncode:
            return prepared, None, Path(board)
        cand = json.loads(prepared.stdout)["candidate"]
        return attempt(*gate, "test", cand, "v"), cand, Path(board)

    OLD = 'echo "in $(pwd)"\necho "FAILED tests/test_old.py::test_a - assert 1 == 2"\necho "1 failed, 3 passed in 0.52s"\nexit 1\n'

    @staticmethod
    def _judged(before: str, after: str) -> "tuple[bool, str]":
        """(waived, why) for check.sh failing here as AFTER with the base's as BEFORE, judged in this process as
        `same_on_base` judges one check: `unjudgeable_verdicts` first, then `base_verdict` on the output as it
        compares it. Each side runs through `run_check` in a folder of its own."""
        with tempfile.TemporaryDirectory() as here_dir, tempfile.TemporaryDirectory() as base_dir:
            ends, logs = [], []
            for folder, script in ((here_dir, after), (base_dir, before)):
                Path(folder, "check.sh").write_text(script)
                logs.append(Path(folder, "check.log"))
                with logs[-1].open("wb") as log:
                    ends.append(verify.run_check("sh check.sh", Path(folder), 60, log))
            assert ends[0], ("it passes here: nothing to judge", after)
            unjudged = verify.unjudgeable_verdicts([("sh check.sh", ends[0], logs[0])])
            if unjudged:
                return unjudged[0]
            roots = [here_dir, os.path.realpath(here_dir), base_dir, os.path.realpath(base_dir)]
            here, there = (verify.normalized_failure(log.read_bytes().decode(errors="replace"), roots) for log in logs)
            return verify.base_verdict(ends[0], ends[1], False, here, there, "base", logs[1])

    def _not_waived(self, before: str, after: str, *why: str) -> None:
        """The failure of AFTER is not waived against BEFORE, for a reason that says each of WHY."""
        waived, reason = self._judged(before, after)
        assert waived is False, (after, reason)
        for text in why:
            assert text in reason, (after, text, reason)

    def test_a_project_below_its_repositorys_top_fails_there_as_on_the_base(self):
        """Its path stands in the output of both sides: from the top of each checkout, the project's folder included."""
        command = 'echo "FAILED $PWD/test_x.py::test_a"; exit 1'
        top = self._folder()
        g = engine.repository(top, {"package/test_x.py": "assert 1 == 2\n"})
        checkout = self._folder() / "candidate"
        g("worktree", "add", "-q", "--detach", str(checkout))
        for mode, worktree in (("shared", None), ("isolated", str(checkout))):
            run_dir, project = self._folder(), top / "package"
            at = Path(worktree or top) / "package"
            log = run_dir / "check.log"
            log.write_text("FAILED %s/test_x.py::test_a\n" % at)
            candidate = {"candidate": "c1", "path": str(at), "mode": mode, "project": str(project), "base": g("rev-parse", "HEAD"),
                         "commit": g("rev-parse", "HEAD") if worktree else None, "worktree": worktree}
            verdicts = verify.same_on_base(run_dir, project, candidate, [(command, 1, log)], 30, time.monotonic() + 60, run_dir)
            self.assertTrue(verdicts[0][0], (mode, verdicts))

    def test_a_program_zsh_cannot_start_is_an_environment_failure(self):
        for said in ("zsh:1: command not found: mytool", "zsh: command not found: mytool", "zsh:1: no such file or directory: ./tool",
                     "zsh:12: permission denied: ./tool", "/work/run.sh:3: command not found: mytool"):
            self.assertTrue(verify.environment_failure("before\n" + said + "\n"), said)
        self.assertFalse(verify.environment_failure("app.py:3: permission denied: the user may not read this\n"))

    def test_a_check_that_could_not_start_has_no_log_to_compare(self):
        ran = verify.ran_of([{"command": "a", "exit": None, "log": None, "reason": "cannot-run"},
                             {"command": "b", "exit": 1, "log": "/b.log", "reason": "exit"}])
        self.assertEqual([(command, code) for command, code, _ in ran], [("a", None), ("b", 1)])
        self.assertEqual(verify.same_on_base(Path("/"), Path("/"), {}, ran, 1, 1, "/"), {}, "nothing after it is compared")

    def test_baseline_replays_only_completed_checks_before_a_timeout(self):
        with mock.patch.dict(os.environ, {"SWARM_VERIFY_TIMEOUT": "0.5"}):
            result, _, board = self._test(self.OLD, self.OLD + "# candidate\n", "--baseline-diff",
                                         checks=("sh check.sh", "sleep 5", "echo 'FAILED later::check'; exit 1"))
        assert result.returncode and "timed out" in result.stderr, result.stderr
        assert "Waived" in result.stdout
        assert [log.name.split("-")[-2] for log in (board / "checks").glob("*-base.log")] == ["check01"]

    def test_a_failure_the_base_already_has_is_waived_and_said(self):
        # The same failure: the checkout's path, the duration and the count of passing tests are no part of it.
        same = self.OLD.replace("3 passed in 0.52s", "4 passed in 1.07s")
        result, cand, board = self._test(self.OLD, same, "--baseline-diff")
        assert result.returncode == 0 and "Waived" in result.stdout and "name each in your report: sh check.sh" in result.stdout, \
            (result.stdout, result.stderr)
        assert result.stdout.splitlines()[-1].startswith("VERIFIED " + cand)
        assert json.loads((board / "verification.json").read_text())["waived"] == ["sh check.sh"]
        assert not list(board.glob("baseline-*")) and list((board / "checks").glob("*-base.log"))
        # Asked for nothing, nothing is waived.
        result, _, _ = self._test(self.OLD, same)
        assert result.returncode and "verification failed: sh check.sh" in result.stderr and "Waived" not in result.stdout

    def test_a_clean_retry_keeps_no_waiver_of_the_attempt_before(self):
        flaky = 'test -n "$PASS_NOW" && exit 0\n' + self.OLD
        with mock.patch.dict(os.environ):  # whatever the runner's environment holds, the first attempt fails
            os.environ.pop("PASS_NOW", None)
            result, cand, board = self._test(flaky, flaky + "# changed\n", "--baseline-diff")
        assert result.returncode == 0 and json.loads((board / "verification.json").read_text())["waived"] == ["sh check.sh"]
        again = subprocess.run([sys.executable, SCRIPTS / "verify.py", board, board.parent.parent, "test", cand, "v"],
                               capture_output=True, text=True, env={**os.environ, "PASS_NOW": "1"})
        assert again.returncode == 0 and "Waived" not in again.stdout, (again.stdout, again.stderr)
        assert "waived" not in json.loads((board / "verification.json").read_text())

    def test_a_new_failure_beside_the_old_one_is_not_waived(self):
        more = self.OLD.replace("exit 1", 'echo "FAILED tests/test_new.py::test_b"\nexit 1')
        result, _, _ = self._test(self.OLD, more, "--baseline-diff")
        assert result.returncode and "Not waived: it fails on the base" in result.stdout and "other output" in result.stdout, result.stdout
        self._not_waived("exit 0\n", self.OLD, "it passes on the base")  # in this process: the verdict alone

    def test_only_the_same_failure_with_the_same_setup_is_waived(self):
        # What an earlier check sets up is there on the base too: without it the base would fail for want of the fixture.
        reads = 'cat fixture.txt || exit 1\necho "FAILED tests/test_old.py::test_a"\nexit 1\n'
        result, _, _ = self._test(reads, reads, "--baseline-diff", checks=("echo data > fixture.txt", "sh check.sh"),
                                  files={".gitignore": "fixture.txt\n"})
        assert result.returncode == 0 and "Waived" in result.stdout, (result.stdout, result.stderr)
        # A setup that works here and not on the base leaves the two runs set up differently.
        result, _, _ = self._test(self.OLD, self.OLD, "--baseline-diff", checks=("test -f new.txt", "sh check.sh"))
        assert result.returncode and "Not waived: an earlier check ends or fails otherwise on the base" in result.stdout, result.stdout
        # An earlier check that fails on both sides with other output is another setup too.
        result, _, _ = self._test(self.OLD, self.OLD, "--baseline-diff", checks=("cat new.txt 2>/dev/null; echo set up; exit 1", "sh check.sh"))
        assert result.returncode and "Not waived: an earlier check ends or fails otherwise on the base" in result.stdout, result.stdout
        # The rows that turn on the output alone are judged in this process (`_judged`); the setups above and the
        # first dependency list below need the base's checkout, and run end to end.
        # Counts name no failure: one failed test of two may be another one.
        counts = 'echo "1 failed, 1 passed in 0.10s"\nexit 1\n'
        self._not_waived(counts, counts + "# changed\n", "it prints nothing that names a failure")
        # A banner, an error that names no test, and the path of a log: none says which test failed.
        for said in ("", 'echo "make: *** [test] Error 1"\n', 'echo "error logs saved in reports/check.log"\n'):
            banner = 'echo "Running unit tests"\necho "1 failed, 1 passed"\n' + said + 'exit 1\n'
            self._not_waived(banner, banner + "# changed\n", "it prints nothing that names a failure")
        # Progress marks alone name no failure.
        marks = 'echo "..F [100%]"\nexit 1\n'
        self._not_waived(marks, marks + "# changed\n", "it prints nothing that names a failure")
        # Another exit code, or nothing printed on either side, shows no same failure.
        self._not_waived("exit 1\n", "exit 2\n", "it exits 1 on the base", "and 2 here")
        self._not_waived("exit 1\n", "exit 1\n# changed\n", "it prints nothing that names a failure")
        # A dependency list under a name of the project's own changes what the base runs with.
        result, _, _ = self._test(self.OLD, self.OLD, "--baseline-diff", files={"requirements-dev.txt": "a\n"},
                                  changes={"requirements-dev.txt": "a\nb\n"})
        assert result.returncode and "Not waived: the candidate changes requirements-dev.txt" in result.stdout, result.stdout
        npmrc = self._dependency_inputs({".npmrc": "a\n"}, {".npmrc": "b\n"})  # in this process
        assert npmrc == [".npmrc"], (".npmrc", npmrc)

    def test_an_earlier_check_that_passes_on_both_sides_is_alike_whatever_it_printed(self):
        """Seen live: `dart format` counts the files it read, and the failure after it was never compared."""
        here, there = ("Formatted 291 files (0 changed) in 1.88 seconds.\n", "Formatted 289 files (0 changed) in 1.56 seconds.\n")
        failure = "FAILED tests/test_old.py::test_a\n"

        def judged(code: int, on_base: "int | None", first: "str | None" = here) -> "tuple[bool, str]":
            ran = [("dart format", code, Path("a.log")), ("golden", 1, Path("b.log"))]
            printed = {"a.log": first, "a-base.log": there, "b.log": failure, "b-base.log": failure}
            verdicts: "dict[int, tuple[bool, str]]" = {}
            verify.replay_on_base(ran, [1], verdicts, lambda command, log: (on_base if command == "dart format" else 1, False),
                                  lambda path: printed[path.name], "base")
            return verdicts[1]
        self.assertEqual(judged(0, 0)[0], True, judged(0, 0))
        self.assertTrue(judged(0, 0, None)[0], "a log too long to compare changes nothing for a pass")
        for code, on_base, first in ((1, 1, here), (0, 1, there), (1, 0, there), (0, None, there), (1, 1, None)):
            with self.subTest(code=code, on_base=on_base, first=first):
                same, why = judged(code, on_base, first)
                self.assertFalse(same)
                self.assertIn("not set up alike: dart format", why)
        self.assertTrue(judged(1, 1, there)[0], "the same failure is the same setup, as before")

    @staticmethod
    def _dependency_inputs(files: "dict[str, str]", changes: "dict[str, str]") -> "list[str]":
        """`changed_dependency_inputs` of a candidate whose commit turns FILES into CHANGES (and adds new.txt), read in
        this process: what `same_on_base` names in "the candidate changes ..." before it asks the base anything."""
        with tempfile.TemporaryDirectory() as temp:
            proj = Path(temp).resolve()
            g = engine.repository(proj, {})
            for commit in (files, {**changes, "new.txt": "new\n"}):
                for name, content in commit.items():
                    (proj / name).write_text(content)
                g("add", "-A")
                g("commit", "-q", "-m", "x")
            return verify.changed_dependency_inputs(proj, {"worktree": str(proj), "base": g("rev-parse", "HEAD~1"),
                                                           "commit": g("rev-parse", "HEAD")})

    def test_the_base_is_asked_only_after_every_check_ran_here(self):
        # The replay of an earlier check on the base writes the marker again: a later check here must not read that.
        with tempfile.TemporaryDirectory() as outside:
            marker = os.path.join(os.path.realpath(outside), "marker")
            result, _, _ = self._test(self.OLD, self.OLD + "# changed\n", "--baseline-diff", checks=(
                "echo run >> " + marker, "sh check.sh", 'test "$(wc -l < %s)" -eq 1' % marker))
        assert result.returncode == 0 and "Waived" in result.stdout, (result.stdout, result.stderr)

    def test_the_base_runs_each_check_once_an_attempt(self):
        with tempfile.TemporaryDirectory() as outside:
            marker = os.path.join(os.path.realpath(outside), "runs")
            checks = tuple('echo x >> %s; echo "FAILED tests/t.py::test_%d"; exit 1' % (marker, n) for n in range(3))
            result, _, _ = self._test(self.OLD, self.OLD + "# changed\n", "--baseline-diff", checks=checks)
            assert result.returncode == 0 and result.stdout.count("Waived, as") == 3, (result.stdout, result.stderr)
            with open(marker) as f:
                assert len(f.readlines()) == 6  # three here, three on the base

    def test_a_check_that_could_not_run_is_never_waived(self):
        broken = 'echo "ModuleNotFoundError: No module named \'requests\'"\nexit 1\n'
        result, _, board = self._test(broken, broken, "--baseline-diff")
        assert result.returncode and "Not waived: the check could not run here" in result.stdout, result.stdout
        assert not list((board / "checks").glob("*-base.log"))  # the base was not even asked
        # The next two in this process: whether it could run is read from its own output and exit code.
        missing = 'echo "sh: line 1: mytool: command not found"\nexit 127\n'  # the shell's own code for it
        self._not_waived(missing, missing, "the check could not run here")
        wrapped = './tools/missing-tool || exit 1\n'  # the command around it gives its own exit code
        self._not_waived(wrapped, wrapped + "# changed\n", "the check could not run here")
        refused, _, _ = self._test(self.OLD, self.OLD, "--baseline-diff", mode="shared")
        assert refused.returncode and "--baseline-diff is for an isolated candidate" in refused.stderr, refused.stderr

    def test_the_fingerprint_keeps_what_names_a_failure(self):
        def run_output(root, seconds, passed, order):
            blocks = ["_________ test_a _________\nassert 1 == 2\n", "_________ test_b _________\nassert x\n"]
            return ("\x1b[31m....F.F [ 50%]\x1b[0m\n=================== FAILURES ===================\n" + "".join(blocks[::order])
                    + "=========== short test summary info ===========\n"
                    + "\n".join(["FAILED %s/t.py::test_a [gw1]" % root, "FAILED %s/t.py::test_b [gw0]" % root][::order])
                    + "\n========= 2 failed, %d passed in %ss =========\n" % (passed, seconds))
        one = verify.normalized_failure(run_output("/tmp/head", "1.20", 7, 1), ["/tmp/head", "/tmp/base"])
        assert one == verify.normalized_failure(run_output("/tmp/base", "0.31", 9, -1), ["/tmp/head", "/tmp/base"])
        assert "<ROOT>/t.py::test_a" in one and "2 failed, <N> passed in <DURATION>" in one
        assert one != verify.normalized_failure(run_output("/tmp/base", "0.31", 9, 1).replace("assert x", "assert y"), ["/tmp/base"])
        assert one != verify.normalized_failure(run_output("/tmp/base", "0.31", 9, 1).replace("2 failed", "3 failed"), ["/tmp/base"])
        assert verify.environment_failure("bash: command not found: pytest") and not verify.environment_failure("TypeError: Failed to fetch")
        # Parallel pytest output without warnings or short-summary sections still normalizes identically.
        def bare_pytest(root, seconds, passed, order):
            blocks = ["_________ test_a _________\nassert 1 == 2\n", "_________ test_b _________\nassert x\n"]
            return ("=================== FAILURES ===================\n" + "".join(blocks[::order])
                    + "========= 2 failed, %d passed in %ss =========\n" % (passed, seconds))
        bare_one = verify.normalized_failure(bare_pytest("/tmp/head", "1.20", 7, 1), ["/tmp/head", "/tmp/base"])
        assert bare_one == verify.normalized_failure(bare_pytest("/tmp/base", "0.31", 9, -1), ["/tmp/head", "/tmp/base"])
        assert bare_one != verify.normalized_failure(bare_pytest("/tmp/base", "0.31", 9, -1).replace("assert x", "assert y"), ["/tmp/base"])

    def test_a_command_naming_the_project_absolutely_is_no_comparison_on_the_base(self):
        # The base replay runs the command as written in a checkout of the base commit: an absolute path into the
        # user's folder still points there, so the replay would run the candidate's own files and judge them with
        # themselves. The comparison is refused instead, and the post says why.
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        project = Path(temp.name).resolve()
        typed = Path(temp.name)  # the folder as a shell on this Mac spells it, which may not be its real path
        assert verify.names_project("python3 %s/check.py" % project, project)
        assert verify.names_project("python3 %s/check.py --strict" % project, project)
        assert verify.names_project('sh -c "xcodebuild -project %s/App.xcodeproj"' % project, project)
        assert verify.names_project("python3 %s/check.py" % typed, typed)
        assert not verify.names_project("python3 check.py --strict", project)
        assert not verify.names_project("python3 %s2/check.py" % project, project)
        assert not verify.names_project("python3 %sApp/check.py" % project, project)

    def test_a_recorded_symlink_name_that_is_a_path_links_nothing(self):
        """The names are read back from the plan and the candidate's record, which `validate_symlinks` never sees again."""
        proj = self._folder()
        engine.repository(proj, {"a.py": "a\n"})
        work = proj / "work"
        work.mkdir()
        for name in ("../escaped", "deps/../../escaped", str(proj / "escaped"), "..", ""):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, "not one folder name"):
                    verify.apply_symlinks(proj, work, [name])
        self.assertFalse(os.path.lexists(proj / "escaped"))
        self.assertEqual(list(work.iterdir()), [])

    def test_stale_baseline_dir_does_not_block_baseline_diff_retry(self):
        proj = self._folder()
        g = engine.repository(proj, {"check.sh": self.OLD})
        board, post, gate = team(proj, "StaleBaseline")
        g("switch", "-q", "-c", "work")
        (proj / "new.txt").write_text("new\n")
        g("add", "new.txt")
        g("commit", "-q", "-m", "work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", commit, text="done")
        cand = json.loads(run(*gate, "prepare", "isolated", "--check", "sh check.sh", "--baseline-diff"))["candidate"]
        (board / f"baseline-{cand}").mkdir()
        (board / f"baseline-{cand}" / "leftover").write_text("stale\n")
        result = attempt(*gate, "test", cand, "v")
        assert result.returncode == 0 and result.stdout.splitlines()[-1].startswith("VERIFIED " + cand), (result.stdout, result.stderr)
        assert list(board.glob("baseline-*")) == [board / f"baseline-{cand}"]


class RevertProbe(Folders):
    """`prepare --revert-probe` says when the tests a candidate adds pass without its change."""

    GUARDS, WEAK = "grep -qx v2 value.txt\n", "test -f value.txt\n"
    COMMAND = "sh tests/value_test.sh"

    def _run(self, test, mode="shared", command=COMMAND, folder="", commits=False, checks=(COMMAND,), detached=False):
        """(the candidate's record once its checks ran, what they printed) for a worker that turned value.txt from v1 into
        v2 and added TEST, in the project FOLDER of a repository, by a commit in the shared checkout when it COMMITS."""
        root = self._folder()
        g = engine.repository(root, {os.path.join(folder, "value.txt"): "v1\n"})
        proj = root / folder
        board, post, gate = team(proj, "Probe")
        if mode == "isolated":
            g("switch", "-q", "-c", "work")
        (proj / "value.txt").write_text("v2\n")
        if test:
            (proj / "tests").mkdir()
            (proj / "tests" / "value_test.sh").write_text(test)
        if mode == "isolated" or commits:
            g("add", os.path.join(folder, "value.txt"), os.path.join(folder, "tests"))
            g("commit", "-q", "-m", "work")
        revision = [g("rev-parse", "HEAD")] if mode == "isolated" else []
        if mode == "isolated":
            g("switch", "-q", "main")
        run(*post, "ready", "w", *revision, text="done")
        cand = json.loads(run(*gate, "prepare", mode, *(arg for one in checks for arg in ("--check", one)),
                              "--revert-probe", command))["candidate"]
        if detached:
            token = DetachedChecks._queue(Path(board))
            with contextlib.redirect_stdout(io.StringIO()):
                assert verify.detached_checks(Path(board), proj, cand, token) == 0
            printed = ""
        else:
            printed = run(*gate, "test", cand, "v")
        assert "baseline-" not in g("worktree", "list"), "the throwaway checkout is removed"
        return json.loads((Path(board) / "verification.json").read_text()), printed

    def test_a_new_test_that_passes_without_the_change_is_recorded_and_said(self):
        options: typing.Any
        for options in ({}, {"mode": "isolated"}, {"folder": "app"}):
            record, printed = self._run(self.WEAK, **options)
            probe = record["revert_probe"]
            assert probe["passes"] is True, (options, probe)
            assert probe["command"] == self.COMMAND, probe
            assert probe["tests"] == {"paths": [os.path.join(options.get("folder", ""), "tests/value_test.sh")], "count": 1}, probe
            assert Path(probe["log"]).is_file(), probe
            assert "do not guard the change" in printed, printed
            assert printed.splitlines()[-1].startswith("VERIFIED "), printed
        record, _ = self._run(self.WEAK, detached=True)
        assert record["check"]["state"] == "green", record["check"]
        assert record["revert_probe"]["passes"] is True, record["revert_probe"]

    def test_a_new_test_that_fails_without_the_change_is_recorded_and_not_said(self):
        options: typing.Any
        # The last: the change is in the shared checkout's HEAD already, and the run's start is still without it.
        for options in ({}, {"mode": "isolated"}, {"folder": "app"}, {"detached": True}, {"commits": True}):
            record, printed = self._run(self.GUARDS, **options)
            log = record["revert_probe"].pop("log")
            assert record["revert_probe"] == {"command": self.COMMAND, "fails": True}, (options, record["revert_probe"])
            assert Path(log).is_file(), log
            assert "Revert probe" not in printed, printed

    def test_a_probe_that_says_nothing_says_why(self):
        record, printed = self._run(self.GUARDS, command="no-such-runner tests")
        assert "it could not run there" in record["revert_probe"]["skipped"], record["revert_probe"]
        assert "Revert probe not judged" in printed, printed
        record, _ = self._run("", checks=("true",), command="true")
        assert record["revert_probe"]["skipped"] == "the candidate adds or changes no test file", record["revert_probe"]

    def test_a_probe_that_failed_as_it_should_is_not_run_again_and_a_cut_short_one_is(self):
        root = self._folder()
        engine.repository(root, {"value.txt": "v1\n"})
        board, post, gate = team(root, "Probe")
        (root / "value.txt").write_text("v2\n")
        (root / "value_test.sh").write_text(self.GUARDS)
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "true", "--revert-probe", "sh value_test.sh"))["candidate"]

        def logs():
            return sorted(path.name for path in (Path(board) / "checks").glob("*-revert-probe.log"))
        with mock.patch.object(verify, "run_on_base", side_effect=KeyboardInterrupt), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            verify.test_candidate(Path(board), root, cand, "v")
        assert json.loads((Path(board) / "verification.json").read_text())["revert_probe"] == {"command": "sh value_test.sh"}
        for _ in range(2):
            assert "Revert probe" not in run(*gate, "test", cand, "v")
            assert len(logs()) == 1, logs()

    def test_a_probe_never_runs_with_links_into_the_users_folders(self):
        root = self._folder()
        g = engine.repository(root, {"value.txt": "v1\n", ".gitignore": "deps\n"})
        (root / "deps").mkdir()
        board, post, gate = team(root, "Probe")
        g("switch", "-q", "-c", "work")
        (root / "value_test.sh").write_text(self.WEAK)
        g("add", "value_test.sh")
        g("commit", "-q", "-m", "work")
        revision = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", revision, text="done")
        cand = json.loads(run(*gate, "prepare", "isolated", "--symlink", "deps", "--check", "true",
                              "--revert-probe", "echo probe > deps/written"))["candidate"]
        printed = run(*gate, "test", cand, "v")
        assert not (root / "deps" / "written").exists(), "the probe wrote in the user's own folder"
        assert "--symlink" in json.loads((Path(board) / "verification.json").read_text())["revert_probe"]["skipped"], printed
        assert "Revert probe not judged" in printed, printed

    def test_the_test_files_are_never_written_through_a_link_out_of_the_checkout(self):
        source, checkout, outside = self._folder(), self._folder(), self._folder()
        (source / "tests").mkdir()
        (source / "tests" / "a.sh").write_text("new")
        (outside / "a.sh").write_text("the user's")
        (checkout / "tests").symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "leaves the checkout"):
            verify.lay_tests_over(source, checkout, ["tests/a.sh"])
        assert (outside / "a.sh").read_text() == "the user's"
        (checkout / "test_gone.py").write_text("old")
        verify.lay_tests_over(source, checkout, ["test_gone.py"])
        assert not (checkout / "test_gone.py").exists()

    def test_the_plan_keeps_the_probe_and_refuses_one_that_cannot_tell(self):
        proj, _ = self._repo()
        board, _, gate = team(proj, "Probe")
        run(*gate, "prepare", "shared", "--check", "true", "--revert-probe", "sh t.sh", "--when-ready")
        plan_file = Path(board) / "verification-plan.json"
        # A version from before the option refuses a plan that names it: it is kept where such a one never looks.
        assert json.loads(plan_file.read_text()) == ["shared", "--check=true"], plan_file.read_text()
        plan = verify.planned(board)
        assert plan == ["shared", "--check=true", "--revert-probe=sh t.sh"], plan
        candidate = {"mode": "shared", "checks": ["true"], "classes": ["integration"]}
        assert not verify.same_plan(plan, candidate)
        assert verify.same_plan(plan, {**candidate, "revert_probe": {"command": "sh t.sh", "skipped": "why"}})
        plan_file.write_text(json.dumps(["shared", "--check=false"]))  # by such a version, after a roll back
        assert verify.planned(board) == ["shared", "--check=false"], "a probe kept with another plan is not this one's"
        run(*gate, "prepare", "shared", "--check", "true", "--revert-probe", "sh t.sh", "--when-ready")
        plan_file.write_text(json.dumps(["shared", "--check=true"]))  # the same words, saved by such a version
        assert verify.planned(board) == ["shared", "--check=true"], "a probe is of the save it was written with alone"
        for broken in ("{", "[]", '{"plan": ["shared"]}'):
            (Path(board) / verify.PROBE_FILE).write_text(broken)
            assert verify.planned(board) is None, broken
        run(*gate, "prepare", "shared", "--check", "true", "--revert-probe", "sh t.sh", "--when-ready")
        run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        assert verify.planned(board) == ["shared", "--check=true"], "the same plan recorded without the probe has none"
        for flags, why in ((("--check", "true", "--revert-probe", "sh %s/t.sh" % proj), "absolute path"),
                           (("--check", "true", "--revert-probe", " "), "it needs one and a --check"),
                           (("--no-checks", "--revert-probe", "sh t.sh"), "it needs one and a --check")):
            refused = attempt(*gate, "prepare", "shared", *flags)
            assert refused.returncode, flags
            assert why in refused.stderr, refused.stderr

    def test_a_plan_cut_short_as_it_is_recorded_is_the_earlier_one_or_the_new_one(self):
        old, new, other = ["shared", "--check=a"], ["shared", "--check=b"], "--revert-probe=q"
        for name, before, after, left in (("the probe alone", [*old, "--revert-probe=p"], [*old, other], [*old, other]),
                                          ("a first probe", old, [*old, other], [*old, other]),
                                          ("no probe any more", [*old, "--revert-probe=p"], old, old),
                                          ("the checks too", [*old, "--revert-probe=p"], [*new, other], old),
                                          ("the checks alone", [*old, other], [*new, other], old)):
            with self.subTest(name):
                board, write = self._folder(), verify.atomic_write

                def record(plan):
                    verify.record_plan(board, plan, plan[-1].split("=", 1)[1] if "--revert-probe" in plan[-1] else None)

                def interrupted(path, text):
                    if path.name == verify.PLAN_FILE:
                        raise KeyboardInterrupt
                    write(path, text)
                record(before)
                with mock.patch.object(verify, "atomic_write", interrupted), self.assertRaises(KeyboardInterrupt):
                    record(after)
                self.assertEqual(verify.planned(str(board)), left)
                record(after)
                self.assertEqual(verify.planned(str(board)), after)


class AnalysisGaps(Folders):
    """Cases the diff analysis and the check runner once got wrong."""

    def test_a_failure_is_normalized_in_linear_time(self):
        # The pattern took seconds on this input before SonarQube's S8786 rewrite.
        started = time.process_time()  # this process's own time: a busy machine is no part of it
        assert verify.normalized_failure("1" * 40000 + " x", []) == "1" * 40000 + " x"
        assert time.process_time() - started < 2

    def _prepare(self, files, changes):
        """`prepare isolated` for one worker that turned FILES into CHANGES."""
        proj = self._folder()
        g = engine.repository(proj, files)
        board, post, _ = team(proj, "Gaps")
        g("switch", "-q", "-c", "work")
        for name, content in changes.items():
            (proj / name).write_text(content)
        g("add", "-A", "--", ":/", ":(exclude).swarm")
        g("commit", "-q", "-m", "work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", commit, text="done")
        return attempt(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "isolated", "--check", "true")

    def test_a_definition_replaced_by_an_alias_or_a_re_export_keeps_its_callers(self):
        py = {"lib.py": "def helper():\n    return 1\n", "app.py": "from lib import helper\nhelper()\n"}
        aliased = self._prepare(py, {"lib.py": "def new_helper():\n    return 1\n\n\nhelper = new_helper\n"})
        assert aliased.returncode == 0, aliased.stderr
        ts = {"lib.ts": "export function helper() {}\n", "app.ts": "import { helper } from './lib'\nhelper()\n"}
        exported = self._prepare(ts, {"lib.ts": "export function newHelper() {}\nexport { newHelper as helper }\n"})
        assert exported.returncode == 0, exported.stderr
        gone = self._prepare(ts, {"lib.ts": "export function newHelper() {}\n"})
        assert gone.returncode and 'app.ts:1 still refers to "helper"' in gone.stderr, gone.stderr

    def test_a_nested_import_or_export_is_no_re_export(self):
        py = {"lib.py": "def helper():\n    return 1\n", "app.py": "from lib import helper\nhelper()\n"}
        nested = self._prepare(py, {"lib.py": "def run():\n    from other import helper\n    return helper()\n",
                                    "other.py": "def helper():\n    return 1\n"})
        assert nested.returncode and 'app.py:1 still refers to "helper"' in nested.stderr, nested.stderr
        ts = {"lib.ts": "export function helper() {}\n", "app.ts": "import { helper } from './lib'\nhelper()\n"}
        ambient = self._prepare(ts, {"lib.ts": "export function newHelper() {}\ndeclare module 'x' {\n  export { helper } from './other'\n}\n"})
        assert ambient.returncode and 'app.ts:1 still refers to "helper"' in ambient.stderr, ambient.stderr

    def test_a_removed_line_that_looks_like_a_patch_header_is_a_removed_line(self):
        diff = ("diff --git a/m.ts b/m.ts\n--- a/m.ts\n+++ b/m.ts\n@@ -1,3 +0,0 @@\n--- /dev/null\n-export const gone = 1\n"
                "--- a/other.ts\n-export const lost = 1\n@@ -9 +7 @@\n+++ b/other.ts\n+export const lost = 2\n")
        assert verify.removed_public_symbols(diff) == {"gone": ["m.ts"]}

    def test_output_left_in_the_pipe_after_exit_still_counts_toward_the_limit(self):
        process = subprocess.Popen(["/bin/sh", "-c", "head -c 1000 /dev/zero"], stdout=subprocess.PIPE, start_new_session=True)
        self.addCleanup(process.stdout.close)
        process.wait()
        # check_output's cleanup ignores these signals; run_check's finally would restore them.
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        with tempfile.TemporaryFile() as output, mock.patch.object(verify, "MAX_CHECK_OUTPUT", 100):
            with self.assertRaises(verify.CheckOutputLimit):
                verify.check_output(process, "head", 10, output)
            assert output.tell() == 100

    def test_a_parenthesized_import_reads_past_a_parenthesis_in_a_comment(self):
        source = "from pkg.m import (  # the old (v1) names\n    a,  # see (x)\n    sym,\n)\n"
        assert verify.imports_symbol("c.py", source, "sym", "pkg/m.py")
        assert not verify.imports_symbol("c.py", "from pkg.m import (\n    a,  # not sym\n)\n", "sym", "pkg/m.py")
        py = {"lib.py": "def helper():\n    return 1\n", "app.py": "from lib import helper\nhelper()\n"}
        kept = self._prepare(py, {"lib.py": "from other import (  # moved (see other)\n    helper,\n)\n",
                                  "other.py": "def helper():\n    return 1\n"})
        assert kept.returncode == 0, kept.stderr
        # A name in a comment is no re-export.
        said = self._prepare(py, {"lib.py": "from other import (\n    other_thing,  # was helper\n)\n",
                                  "other.py": "def helper():\n    return 1\n\n\nother_thing = 1\n"})
        assert said.returncode and "app.py:1" in said.stderr, said.stderr

    def test_a_base_run_over_the_output_limit_is_not_called_a_timeout(self):
        result, _, _ = BaselineDiff._test(self, "head -c 17000000 /dev/zero\nexit 1\n", BaselineDiff.OLD, "--baseline-diff")
        assert result.returncode and "Not waived" in result.stdout, (result.stdout, result.stderr)
        assert "timed out" not in result.stdout and "more than a check may print" in result.stdout, result.stdout

    def test_a_baseline_worktree_git_could_not_add_leaves_no_record(self):
        with tempfile.TemporaryDirectory() as t:
            board = Path(t)
            log = board / "check.log"
            log.write_text("FAILED tests/t.py::test_x\n")

            def git(path, *args, **_):
                if args[:2] == ("worktree", "add"):
                    raise ValueError("fatal: cannot add")
                return b""
            candidate = {"worktree": t, "base": "0" * 40, "commit": "1" * 40, "candidate": "c1", "path": t}
            with mock.patch.object(verify, "git", git):
                verdicts = verify.same_on_base(board, board, candidate, [("false", 1, log)], 10, verify.time.monotonic() + 10, board)
            assert verdicts == {0: (False, "the base could not be checked: fatal: cannot add")}, verdicts
            assert not (board / verify.BASELINES_FILE).exists()


class LandingDataLoss(Folders):
    """What lands, or is cleaned up, is what was verified, and nothing of the user's is lost on the way."""

    _verified = VerifyRegressions._verified
    _isolated_candidate = VerifyRegressions._isolated_candidate

    def test_shared_commit_lands_when_the_project_ignores_its_run_data(self):
        proj, g = self._repo()
        (proj / ".gitignore").write_text(".swarm/\n")
        g("add", ".gitignore")
        g("commit", "-m", "Ignore run data")
        (proj / "file.txt").write_text("v2")
        gate, cand, _ = self._verified(proj, "grep -qx v2 file.txt")
        run(*gate, "accept", cand)
        assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
        assert g("show", "HEAD:file.txt") == "v2" and g("ls-tree", "-r", "--name-only", "HEAD", ".swarm") == ""

    def test_shared_commit_refuses_to_drop_an_executable_bit_the_checks_relied_on(self):
        proj, g = self._repo()
        g("config", "core.filemode", "false")
        script = proj / "run.sh"
        script.write_text("#!/bin/sh\nexit 1\n")
        # An untouched file whose bit differs from the index is no part of this commit and blocks nothing.
        stray = proj / "stray.txt"
        stray.write_text("old\n")
        g("add", "run.sh", "stray.txt")
        g("commit", "-m", "Add script")
        stray.chmod(0o755)
        base = g("rev-parse", "HEAD")
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o755)
        gate, cand, _ = self._verified(proj, "./run.sh")
        run(*gate, "accept", cand)
        refused = attempt(*gate, "commit", cand, "-m", "land")
        assert refused.returncode and "run.sh" in refused.stderr and "--chmod=+x" in refused.stderr, refused.stderr
        assert "stray.txt" not in refused.stderr, refused.stderr
        assert g("rev-parse", "HEAD") == base
        g("add", "--chmod=+x", "--", "run.sh")
        assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
        assert g("ls-tree", "HEAD", "run.sh").startswith("100755 ")

    def test_shared_commit_refuses_to_drop_a_bit_set_during_the_run_on_an_unchanged_file(self):
        proj, g = self._repo()
        g("config", "core.filemode", "false")
        script = proj / "runner.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        stray = proj / "stray.txt"
        stray.write_text("old\n")
        g("add", "runner.sh", "stray.txt")
        g("commit", "-m", "Add script")
        stray.chmod(0o755)  # before the run: no part of its work
        time.sleep(0.05)
        board, post, gate = team(proj, "Review")
        time.sleep(0.05)
        # The run's work: the script made executable, its contents untouched, and another file edited. The stray
        # file is rewritten as it was: its bit still differs as it did before the run, and is no part of the work.
        stray.write_text("old\n")
        script.chmod(0o755)
        (proj / "file.txt").write_text("v2")
        cand = passed(post, gate, "test -x runner.sh")
        run(*gate, "accept", cand)
        base = g("rev-parse", "HEAD")
        refused = attempt(*gate, "commit", cand, "-m", "land")
        assert refused.returncode and "runner.sh" in refused.stderr and "--chmod=+x" in refused.stderr, refused.stderr
        assert "stray.txt" not in refused.stderr, refused.stderr
        assert g("rev-parse", "HEAD") == base
        g("add", "--chmod=+x", "--", "runner.sh")
        assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
        assert g("ls-tree", "HEAD", "runner.sh").startswith("100755 ")

    def test_shared_commit_holds_every_bit_to_the_checks_when_init_recorded_no_baseline(self):
        proj, g = self._repo()
        g("config", "core.filemode", "false")
        script = proj / "runner.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        g("add", "runner.sh")
        g("commit", "-m", "Add script")
        board, _, _ = started(proj, "Review")
        state = json.loads((Path(board) / "members.json").read_text())
        state["mode_drift"] = "unknown"  # as init leaves it when git could not list the modes
        (Path(board) / "members.json").write_text(json.dumps(state))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        script.chmod(0o755)  # the run's work: the bit alone, and another file
        (proj / "file.txt").write_text("v2")
        cand = passed(post, gate, "test -x runner.sh")
        run(*gate, "accept", cand)
        refused = attempt(*gate, "commit", cand, "-m", "land")
        assert refused.returncode and "runner.sh" in refused.stderr and "could not record" in refused.stderr, refused.stderr

    def test_shared_commit_refuses_a_bit_the_run_turned_back_against_a_new_index_mode(self):
        proj, g = self._repo()
        g("config", "core.filemode", "false")
        script = proj / "runner.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        g("add", "runner.sh")
        g("commit", "-m", "Add script")
        script.chmod(0o755)  # differs from Git's 100644 before the run: recorded at init as that difference
        board, post, gate = team(proj, "Review")
        # The run stages +x and commits it, then takes the bit off again, the contents as they were.
        g("add", "--chmod=+x", "--", "runner.sh")
        g("commit", "-m", "Make it executable")
        script.chmod(0o644)
        (proj / "file.txt").write_text("v2")
        cand = passed(post, gate, "test ! -x runner.sh")
        run(*gate, "accept", cand)
        refused = attempt(*gate, "commit", cand, "-m", "land")
        assert refused.returncode and "runner.sh" in refused.stderr and "--chmod=-x" in refused.stderr, refused.stderr

    def test_isolated_prepare_refuses_a_checkout_a_hook_left_unlike_its_commit(self):
        proj = self._folder()

        def change(g):
            (proj / "other.txt").write_text("work")
            g("add", "other.txt")
        g, base, board, post, gate = self._isolated_candidate(proj, change)
        hook = proj / ".git" / "hooks" / "post-merge"
        hook.write_text("#!/bin/sh\necho hooked > file.txt\n")
        hook.chmod(0o755)
        refused = attempt(*gate, "prepare", "isolated", "--check", "grep -qx hooked file.txt")
        assert refused.returncode and "file.txt" in refused.stderr, refused.stderr
        assert not list(Path(board).glob("integration-*")) and not (Path(board) / "verification.json").exists()
        assert g("rev-parse", "HEAD") == base and (proj / "file.txt").read_text() == "v1"

    def test_a_replacement_candidate_keeps_a_previous_checkout_that_holds_files_of_its_own(self):
        proj = self._folder()

        def change(g):
            (proj / "file.txt").write_text("v2")
            g("add", "file.txt")
        g, base, board, post, gate = self._isolated_candidate(proj, change)
        first = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        diagnostic = Path(first["path"]) / "diagnostic.log"
        diagnostic.write_text("only here")
        replaced = attempt(*gate, "prepare", "isolated", "--check", "true")
        assert replaced.returncode == 0, replaced.stderr
        assert diagnostic.read_text() == "only here"
        assert first["path"] in replaced.stderr, replaced.stderr
        # An ignored file is as much the user's: `git worktree remove` would delete it unasked.
        second = json.loads(replaced.stdout)
        (proj / ".git" / "info" / "exclude").write_text("local.env\n")
        (Path(second["path"]) / "local.env").write_text("secret")
        third = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        assert (Path(second["path"]) / "local.env").read_text() == "secret"
        run(*gate, "prepare", "isolated", "--check", "true")
        assert not Path(third["path"]).exists()  # a clean one is still removed

    def test_a_checkout_with_a_commit_of_its_own_outlives_a_replacement_and_a_prune(self):
        proj = self._folder()

        def change(g):
            (proj / "file.txt").write_text("v2")
            g("add", "file.txt")
        g, base, board, post, gate = self._isolated_candidate(proj, change)

        def committed(candidate):
            """A commit made on CANDIDATE's detached HEAD: the checkout is clean, and no ref holds the commit."""
            work = Path(candidate["path"])
            (work / "diagnostic.log").write_text("only here")
            g("add", "diagnostic.log", cwd=work)
            g("commit", "-q", "-m", "diagnostic", cwd=work)
            return work

        first = committed(json.loads(run(*gate, "prepare", "isolated", "--check", "true")))
        replaced = attempt(*gate, "prepare", "isolated", "--check", "true")
        assert replaced.returncode == 0, replaced.stderr
        assert (first / "diagnostic.log").read_text() == "only here" and str(first) in replaced.stderr, replaced.stderr
        second = committed(json.loads(replaced.stdout))
        run(*post, "read", "coordinator")
        run(*post, "close")
        for dry in (["--dry-run"], []):
            out = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm", "prune", "--days=0", *dry)
            assert "kept %s: it holds commits" % second in out and "kept %s: it holds commits" % first in out, out
        assert (second / "diagnostic.log").read_text() == "only here"
        # One at the commit Swarm made for it, or back on a commit a branch holds, is still removed.
        g("reset", "-q", "--hard", "HEAD~1", cwd=second)
        g("checkout", "-q", "--detach", "main", cwd=first)
        out = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm", "prune", "--days=0")
        assert not second.exists() and not first.exists(), out

    def test_a_redispatch_keeps_a_passed_isolated_candidate_whose_tree_is_the_same(self):
        proj = self._folder()

        def change(g):
            (proj / "file.txt").write_text("v2")
            g("add", "file.txt")
        g, base, board, post, gate = self._isolated_candidate(proj, change)
        # Planned after the READY: the plan's first dispatch prepares it, and each later one builds the merge anew.
        run(*gate, "prepare", "isolated", "--check", "grep -qx v2 file.txt", "--when-ready")
        first = json.loads((Path(board) / "verification.json").read_text())
        run(*post, "verdict", "v", text=passing(run(*gate, "test", first["candidate"], "v").splitlines()[-1]))
        time.sleep(1.1)  # a merge made again a second later is another commit of the same tree
        said = run(*post, "dispatch")
        assert "already holds these files and reports" in said, said
        assert json.loads((Path(board) / "verification.json").read_text())["candidate"] == first["candidate"]
        assert [p.name for p in Path(board).glob("integration-*")] == ["integration-" + first["candidate"]]
        assert "ACCEPTED" in run(*gate, "accept", first["candidate"])

    def test_a_second_verifier_s_test_neither_reports_the_lock_nor_takes_the_first_one_s_pass(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Two verifiers")
        run(*post, "member", "v2", "role=verifier")
        run(*post, "ready", "w", text="done")
        started, go = self._folder() / "started", self._folder() / "go"
        check = "touch %s; for i in $(seq 300); do [ -e %s ] && break; sleep 0.1; done" % (shlex.quote(str(started)), shlex.quote(str(go)))
        cand = json.loads(run(*gate, "prepare", "shared", "--check", check))["candidate"]
        # Both are sent the same candidate: the second starts while the first one's checks run.
        first = subprocess.Popen([*gate, "test", cand, "v"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 30
        while not started.exists() and first.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert started.exists(), "the first one's checks never started"
        second = subprocess.Popen([*gate, "test", cand, "v2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert second.stderr is not None
        told = second.stderr.readline()  # said as it begins to wait, or nothing once it ended
        go.touch()
        out, err = first.communicate(timeout=60)
        assert first.returncode == 0 and "VERIFIED " + cand in out, (out, err)
        waited, _ = second.communicate(timeout=60)
        # It waited its turn, and by then the candidate had passed: it runs nothing, so the pass stays the first one's.
        assert second.returncode == 0 and "post no verdict" in told and "already passed" in waited, (waited, told)
        assert "VERIFIED " + cand not in waited
        run(*post, "verdict", "v", text=passing(out.splitlines()[-1]))  # posted only after the second one ended
        assert "ACCEPTED" in run(*gate, "accept", cand)
        # A prepare still hears at once that the checkout is busy: its dispatch is owed to a waiter instead.
        with (proj / ".git" / ".verification.lock").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            refused = subprocess.run([*gate, "prepare", "shared", "--check", "true"], capture_output=True, text=True, timeout=60)
            assert refused.returncode == 1 and "already running" in refused.stderr, refused.stderr

    def test_an_isolated_candidate_whose_checkout_holds_a_mode_the_commit_does_not_is_refused(self):
        proj = self._folder()

        def change(g):
            (proj / "file.txt").write_text("v2")
            g("add", "file.txt")
        g, base, board, post, gate = self._isolated_candidate(proj, change)
        g("config", "core.filemode", "false")  # Git then sees no difference in the bit, and neither does its status
        hook = proj / ".git" / "hooks" / "post-merge"
        hook.write_text("#!/bin/sh\nchmod +x file.txt\n")
        hook.chmod(0o755)
        refused = attempt(*gate, "prepare", "isolated", "--check", "test -x file.txt")
        assert refused.returncode == 1 and "executable bit" in refused.stderr and "file.txt" in refused.stderr, refused.stderr
        assert not list(Path(board).glob("integration-*"))
        hook.unlink()
        run(*gate, "prepare", "isolated", "--check", "test ! -x file.txt")

    def test_a_planned_candidate_is_prepared_when_the_swarm_folder_is_a_link(self):
        proj, _ = self._repo()
        (proj / ".swarm").symlink_to(self._folder(), target_is_directory=True)
        board, post, _ = team(proj, "Linked")
        run(*post, "ready", "w", text="done")
        # verify.py resolves the run to where it is stored; the project is not above that folder.
        said = run(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "shared", "--check", "true", "--when-ready")
        cand = json.loads((board / "verification.json").read_text())["candidate"]
        assert "candidate %s was prepared" % cand in said, said
        request = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
        assert request["requests"] == cand and str(proj) in request["text"], request

    def test_a_planned_candidate_that_cannot_be_prepared_fails_the_command_and_asks_for_attention(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Plan")
        run(*post, "ready", "w", text="done")
        # A coding worker's candidate takes checks: the plan is recorded, and preparing from it fails.
        failed = attempt(*gate, "prepare", "shared", "--no-checks", "--when-ready")
        assert failed.returncode == 1 and "could not be prepared" in failed.stdout, (failed.stdout, failed.stderr)

        def dispatch_items():
            return [item for item in json.loads(run(*post, "attention", "--json"))["items"] if item["kind"] == "dispatch"]
        assert len(dispatch_items()) == 1, run(*post, "attention", "--json")
        run(*post, "dispatch", ok=False)
        # A plan that prepares settles it, whoever's step runs it.
        assert "prepared" in run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        assert not dispatch_items() and "owed_dispatch" not in json.loads((board / "members.json").read_text())

    def test_a_replaced_verifier_s_successor_is_sent_the_candidate_s_test_command(self):
        proj, _ = self._repo()
        board, post, _ = team(proj, "Plan")
        run(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "shared", "--check", "true", "--when-ready")
        run(*post, "ready", "w", text="done")
        cand = json.loads((board / "verification.json").read_text())["candidate"]
        run(*post, "read", "v")  # the request is read, so the handover does not list it as unread
        run(*post, "replace", "v", "v2")
        assert json.loads((board / "verification.json").read_text())["candidate"] == cand  # nothing is prepared anew
        first = run(*post, "read", "v2")
        assert "test %s v2" % cand in first, first
        assert "The candidate on the table now is %s." % cand in first, first
        # One the replaced verifier judged is not its successor's to test: the brief says so, and the rework's names itself.
        run(*post, "verdict", "v2", text=json.dumps({"outcome": "fail", "candidate": cand, "rejects": ["w"], "findings": [
            {"status": "open", "evidence": "It drops a line.", "cause": "unit", "path": "file.txt"}]}))
        ruled = json.loads((board / "board.jsonl").read_text().splitlines()[-1])["seq"]
        run(*post, "replace", "v2", "v3")
        second = run(*post, "read", "v3")
        assert "Candidate %s has its verdict in #%d: the next one to test reaches you" % (cand, ruled) in second, second
        assert "The candidate on the table now is" not in second, second
        (proj / "file.txt").write_text("reworked\n")
        run(*post, "ready", "w", "--answers=" + json.dumps({"F1": {"status": "fixed", "evidence": "The line is kept."}}), text="done")
        newer = json.loads((board / "verification.json").read_text())["candidate"]
        assert newer != cand and "test %s v3" % newer in run(*post, "read", "v3")

    def test_attention_calls_a_pass_stale_when_acceptance_would_refuse_it_and_only_then(self):
        def stale(board):
            report = json.loads(run(sys.executable, SCRIPTS / "board.py", board, "attention", "--json"))
            return [item["text"] for item in report["items"] if item["kind"] == "stale"]
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            engine.repository(proj)
            (proj / "file.txt").write_text("v2")
            gate, cand, board = self._verified(proj, "grep -qx v2 file.txt")
            # A follow-up worker's READY that changes no file leaves the pass as acceptance reads it.
            run(sys.executable, SCRIPTS / "board.py", board, "member", "follow")
            run(sys.executable, SCRIPTS / "board.py", board, "ready", "follow", text="nothing to change")
            assert not stale(board), stale(board)
            assert "ACCEPTED" in run(*gate, "accept", cand)
        proj, _ = self._repo()
        (proj / "file.txt").write_text("v2")
        gate, cand, board = self._verified(proj, "grep -qx v2 file.txt")
        (proj / "file.txt").write_text("v3")  # edited after the pass, and no report says so
        assert stale(board) and "source files changed" in stale(board)[0], stale(board)
        run(*gate, "accept", cand, ok=False)

    def test_recover_index_clears_only_the_lock_its_own_dead_publication_left(self):
        proj, g = self._repo()
        (proj / "file.txt").write_text("verified contents\n")
        gate, cand, board = self._verified(proj, "grep -qx 'verified contents' file.txt")
        run(*gate, "accept", cand)
        original = (proj / ".git/index").read_bytes()
        # The publishing process dies between the ref update and the index replacement, finally blocks unrun.
        killed = subprocess.run([sys.executable, "-c", (
            "import os, sys; sys.path.insert(0, sys.argv[1]); import verify\n"
            "real = os.replace\n"
            "def replace(src, dest):\n"
            "    if os.path.basename(src) == 'index.lock': os._exit(9)\n"
            "    return real(src, dest)\n"
            "verify.os.replace = replace\n"
            "from pathlib import Path\n"
            "verify.commit(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], 'land')\n"),
            str(SCRIPTS), str(board), str(proj), cand], capture_output=True, text=True, env=NO_GIT_ENV)
        assert killed.returncode == 9, (killed.stdout, killed.stderr)
        lock = proj / ".git/index.lock"
        revision = g("rev-parse", "HEAD")
        assert lock.exists() and g("show", "HEAD:file.txt") == "verified contents"
        recovery, owner = board / f"commit-recovery-{cand}.json", board / "index-lock.json"
        assert recovery.exists()
        record = json.loads(owner.read_text())
        # A live owner may still be publishing: its lock stays.
        owner.write_text(json.dumps({**record, "pid": os.getpid()}))
        refused = attempt(*gate, "recover-index", cand)
        assert refused.returncode and "locked" in refused.stderr and lock.exists(), refused.stderr
        owner.write_text(json.dumps(record))
        # A lock some other process made in its place is never Swarm's to remove.
        ours = lock.read_bytes()
        lock.unlink()
        lock.write_bytes(b"someone else's index")
        refused = attempt(*gate, "recover-index", cand)
        assert refused.returncode and "locked" in refused.stderr and lock.read_bytes() == b"someone else's index"
        lock.unlink()
        assert (proj / ".git/index").read_bytes() == original
        lock.write_bytes(ours)
        refused = attempt(*gate, "recover-index", cand)
        assert refused.returncode and lock.exists(), refused.stderr  # same bytes, another file
        lock.unlink()
        # The dead publication's own lock is cleared, and recovery goes on.
        subprocess.run([sys.executable, "-c", (
            "import os, sys; sys.path.insert(0, sys.argv[1]); import verify\n"
            "real = os.replace\n"
            "def replace(src, dest):\n"
            "    if os.path.basename(src) == 'index.lock': os._exit(9)\n"
            "    return real(src, dest)\n"
            "verify.os.replace = replace\n"
            "from pathlib import Path\n"
            "verify.recover_index(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])\n"),
            str(SCRIPTS), str(board), str(proj), cand], capture_output=True, text=True, env=NO_GIT_ENV)
        assert lock.exists()  # a recovery that dies leaves its own lock, which the next one clears too
        assert f"RECOVERED INDEX {revision}" in run(*gate, "recover-index", cand)
        assert not lock.exists() and not recovery.exists() and not owner.exists()
        assert g("diff", "--cached", "--name-only") == ""

    def test_a_partial_candidate_reads_the_declarations_of_the_upstream_work_it_holds(self):
        proj, g = self._repo()
        (proj / "notes.txt").write_text("line\n")
        g("add", "notes.txt")
        g("commit", "-m", "notes")
        board, post, gate = started(proj, "Partial")
        run(*post, "member", "a")
        run(*post, "member", "b", "depends=a")
        run(*post, "member", "v", "role=verifier")
        g("switch", "-q", "-c", "a")
        (proj / "notes.txt").write_text("changed")
        g("commit", "-q", "-am", "a")
        upstream = g("rev-parse", "HEAD")
        g("switch", "-q", "-c", "b")
        (proj / "other.txt").write_text("b\n")
        g("add", "other.txt")
        g("commit", "-q", "-m", "b")
        downstream = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "a", upstream, "--declare=newline:notes.txt", text="done")
        run(*post, "ready", "b", downstream, text="done")
        assert json.loads(run(*gate, "prepare", "isolated", "--check", "true", "--members", "a,b"))["partial"]
        assert json.loads(run(*gate, "prepare", "isolated", "--check", "true", "--members", "b"))["partial"]

    def test_keep_standing_keeps_an_accepted_candidate_the_prepare_changed_nothing_of(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "KeepStanding")
        (proj / "file.txt").write_text("v2\n")
        run(*post, "ready", "w", text="done")
        first = json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        line = run(*gate, "test", first["candidate"], "v").splitlines()[-1]
        run(*post, "verdict", "v", text=passing(line))
        run(*gate, "accept", first["candidate"])
        # An accepted candidate the prepare changed nothing of stays on the table: a second one would only re-run
        # the checks it passed, so none is recorded.
        reprepared = json.loads(run(*gate, "prepare", "shared", "--check", "true", "--keep-standing"))
        assert reprepared.get("standing"), reprepared
        assert reprepared["candidate"] == first["candidate"], reprepared
        current = json.loads((board / "verification.json").read_text())
        assert current.get("accepted"), current
        assert current["candidate"] == first["candidate"], current
        # If verification.json is accepted while run_plan runs, dispatch must not post a test command for it.
        (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
        real = subprocess.run

        def fake_prepare(argv, *args, **kwargs):
            if "prepare" in argv:
                return subprocess.CompletedProcess(argv, 0, json.dumps({"candidate": first["candidate"], "standing": True}) + "\n", "")
            return real(argv, *args, **kwargs)
        before_posts = (board / "board.jsonl").read_text().splitlines()
        with mock.patch.object(subprocess, "run", fake_prepare), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            board_module.main(["board.py", str(board), "dispatch"])
        assert "already accepted" in said.getvalue(), said.getvalue()
        assert (board / "board.jsonl").read_text().splitlines() == before_posts

    def test_keep_standing_keeps_a_committed_candidate_the_prepare_changed_nothing_of(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Kept")
        (proj / "file.txt").write_text("v2\n")
        run(*post, "ready", "w", text="done")
        first = json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        run(*post, "verdict", "v", text=passing(run(*gate, "test", first["candidate"], "v").splitlines()[-1]))
        run(*gate, "accept", first["candidate"])
        assert "COMMITTED" in run(*gate, "commit", first["candidate"], "-m", "land")
        # The landing moved the base the candidate was prepared onto: its files and reports are what stayed, so a
        # prepare that changed nothing of them keeps it on the table and tests nothing a second time.
        posts = (board / "board.jsonl").read_text()
        reprepared = json.loads(run(*gate, "prepare", "shared", "--check", "true", "--keep-standing"))
        assert reprepared.get("standing"), reprepared
        assert reprepared["candidate"] == first["candidate"], reprepared
        assert (board / "board.jsonl").read_text() == posts

    def test_a_planned_candidate_is_prepared_for_work_that_follows_a_committed_one(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "FollowUp")
        (proj / "file.txt").write_text("v2\n")
        run(*post, "ready", "w", text="done")
        first = json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        run(*post, "verdict", "v", text=passing(run(*gate, "test", first["candidate"], "v").splitlines()[-1]))
        run(*gate, "accept", first["candidate"])
        assert "COMMITTED" in run(*gate, "commit", first["candidate"], "-m", "land")
        # The accepted record stays on the table after its commit: the next round's READY still prepares the plan.
        run(*post, "revise", "w", "one more change")
        planned = run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        assert planned.startswith("planned:"), planned
        (proj / "file.txt").write_text("v3\n")
        said = run(*post, "ready", "w", text="done again")
        assert "was prepared from the run's plan" in said, said
        second = json.loads((board / "verification.json").read_text())
        assert second["candidate"] != first["candidate"] and not second.get("accepted"), second

    def test_a_planned_candidate_is_prepared_for_a_worker_that_reports_after_an_isolated_acceptance(self):
        proj = self._folder()

        def change(g):
            (proj / "file.txt").write_text("v2")
            g("add", "file.txt")
        g, _, board, post, gate = self._isolated_candidate(proj, change)
        first = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        run(*post, "verdict", "v", text=passing(run(*gate, "test", first["candidate"], "v").splitlines()[-1]))
        assert "ACCEPTED" in run(*gate, "accept", first["candidate"])
        # A second worker's commit moves neither the project nor the accepted candidate's own reports.
        run(*post, "member", "w2")
        planned = run(*gate, "prepare", "isolated", "--check", "true", "--when-ready")
        assert planned.startswith("planned:"), planned
        g("switch", "-q", "-c", "work2")
        (proj / "other.txt").write_text("new")
        g("add", "other.txt")
        g("commit", "-q", "-m", "more work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        said = run(*post, "ready", "w2", commit, text="done")
        assert "was prepared from the run's plan" in said, said

    def _accepted_shared(self, proj, check="true"):
        """A shared run whose one worker's change was prepared with CHECK, passed and accepted."""
        g = engine.repository(proj)
        board, post, gate = team(proj, "Accepted")
        (proj / "file.txt").write_text("v2\n")
        run(*post, "ready", "w", text="done")
        first = json.loads(run(*gate, "prepare", "shared", "--check", check))
        run(*post, "verdict", "v", text=passing(run(*gate, "test", first["candidate"], "v").splitlines()[-1]))
        run(*gate, "accept", first["candidate"])
        return g, board, post, gate, first

    def test_a_rejection_cut_short_while_the_checks_ran_withdraws_the_attempt(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Cut")
        (proj / "file.txt").write_text("v2\n")
        run(*post, "ready", "w", text="done")
        # The check leaves the roster as a NOT VERIFIED does whose writer died before the journal had it.
        cut = self._folder() / "cut.py"
        cut.write_text(
            "import json, sys\n"
            "d = sys.argv[1]\n"
            "state = json.load(open(d + '/members.json'))\n"
            "state['pending_post'] = {'seq': sum(1 for _ in open(d + '/board.jsonl')) + 1, 'agent': 'v',\n"
            "                         'text': 'NOT VERIFIED the build is broken', 'time': '2026-01-01T00:00:00+0000', 'to': ['coordinator']}\n"
            "state['pending_void'] = []\n"
            "json.dump(state, open(d + '/members.json', 'w'))\n")
        first = json.loads(run(*gate, "prepare", "shared", "--check", f"{shlex.quote(sys.executable)} {shlex.quote(str(cut))} {shlex.quote(str(board))}"))
        result = subprocess.run([str(part) for part in (*gate, "test", first["candidate"], "v")], capture_output=True, text=True)
        assert result.returncode and "withdrawn or superseded" in result.stderr, (result.stdout, result.stderr)
        assert "verified_by" not in json.loads((board / "verification.json").read_text())

    def test_a_plan_changed_after_acceptance_prepares_a_candidate_with_the_new_checks(self):
        with tempfile.TemporaryDirectory() as t:
            _, board, _, gate, first = self._accepted_shared(Path(t).resolve())
            run(*gate, "prepare", "shared", "--check", "false", "--when-ready")
            table = json.loads((board / "verification.json").read_text())
            assert table["candidate"] != first["candidate"] and table["checks"] == ["false"] and not table.get("accepted"), table

    def test_the_same_plan_after_a_shared_commit_asks_the_verifier_for_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            _, board, post, gate, first = self._accepted_shared(Path(t).resolve())
            assert "COMMITTED" in run(*gate, "commit", first["candidate"], "-m", "land")
            before = (board / "board.jsonl").read_text()
            said = run(*gate, "prepare", "shared", "--check", "true", "--when-ready") + run(*post, "dispatch")
            assert "nothing has changed since" in said, said
            assert json.loads((board / "verification.json").read_text())["candidate"] == first["candidate"]
            assert (board / "board.jsonl").read_text() == before

    def test_a_ready_over_the_files_that_landed_is_settled_with_them(self):
        # Seen in a run: a READY that had nothing to delete was prepared, checked and reviewed as a candidate of its own.
        proj = self._folder()
        g, board, post, gate, first = self._accepted_shared(proj)
        run(*post, "member", "w", "id=w-1")
        assert "COMMITTED" in run(*gate, "commit", first["candidate"], "-m", "land")
        run(*gate, "prepare", "shared", "--check", "true", "--when-ready")

        def on_table():
            return json.loads((board / "verification.json").read_text())

        def entry(name):
            return json.loads((board / "members.json").read_text())["members"][name]

        landed = entry("w")["last_landed_seq"]
        run(*post, "post", "coordinator", "--no-ask", "--brief=w", "@w BRIEF: delete the golden files again")
        said = run(*post, "ready", "w", text="nothing to delete")
        assert "nothing has changed since" in said, said
        table = on_table()
        assert table["candidate"] == first["candidate"] and table["accepted"], table
        assert table["inputs"]["w"][0] == entry("w")["last_landed_seq"] > landed, table["inputs"]
        assert entry("w")["on_call"] == "1", entry("w")
        shown = json.loads(run(*post, "attention", "--json"))
        assert {one["kind"] for one in shown["items"]} == {"unread", "unstarted"}, shown["items"]  # @v's brief, and what @coordinator reads
        # So is the READY of a successor, which holds the piece its predecessor landed.
        run(*post, "replace", "w", "w-2", "id=w-2-1", "takeover=its agent is gone")
        run(*post, "post", "coordinator", "--no-ask", "--brief=w-2", "@w-2 BRIEF: look again")
        said = run(*post, "ready", "w-2", text="still nothing")
        assert "nothing has changed since" in said, said
        assert set(on_table()["inputs"]) == {"w-2"} and on_table()["candidate"] == first["candidate"], on_table()
        # The same words over other files are work.
        (proj / "file.txt").write_text("v3\n")
        run(*post, "post", "coordinator", "--ask", "--brief=w-2", "@w-2 BRIEF: once more")
        run(*post, "ready", "w-2", text="still nothing")
        second = on_table()
        assert second["candidate"] != first["candidate"] and not second.get("accepted"), second

    def test_a_ready_that_can_change_no_candidate_prepares_none(self):
        # Seen in a run: an issue filer's READY ran the plan over the files as they were by then, and replaced the
        # candidate the verifier was testing.
        proj, _ = self._repo()
        board, post, gate = team(proj, "Observer")
        for name in ("filer", "probe"):
            run(*post, "member", name, "writes=0")
        run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        (proj / "file.txt").write_text("v2\n")
        run(*post, "ready", "w", text="done")
        first = json.loads((board / "verification.json").read_text())["candidate"]
        (proj / "file.txt").write_text("half an edit\n")
        run(*post, "ready", "filer", text="filed the issue")
        assert json.loads((board / "verification.json").read_text())["candidate"] == first
        # One that answers a finding is what the plan waits for, whatever it writes.
        failing = {"outcome": "fail", "rejects": ["filer"], "findings": [{"cause": "review", "evidence": "the issue names no file"}]}
        run(*post, "verdict", "v", text=json.dumps(failing))
        run(*post, "ready", "filer", "--answers=" + json.dumps({"F1": {"status": "fixed", "evidence": "named it"}}), text="named the file")
        assert json.loads((board / "verification.json").read_text())["candidate"] != first
        # One a writer waits for is part of the candidate.
        run(*post, "member", "w", "depends=probe")
        run(*post, "ready", "probe", text="read it")
        run(*post, "ready", "w", text="done again")
        second = json.loads((board / "verification.json").read_text())
        assert second["candidate"] != first and {"w", "probe"} <= set(second["inputs"]), second

    def test_a_reader_given_what_a_writer_left_uncovered_is_what_the_plan_waits_for(self):
        # The plan holds no candidate while a part a writer left is with a member that has not reported: that member's
        # READY is the step that completes the team, also when it writes nothing.
        proj, _ = self._repo()
        board, post, gate = team(proj, "Leftover")
        run(*post, "member", "reader", "writes=0")
        run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        (proj / "file.txt").write_text("v2\n")
        said = run(*post, "ready", "w", '--uncovered=["the index"]', text="done but for the index")
        seq = int(re.findall(r"#(\d+)", said)[0])
        assert not (board / "verification.json").exists(), "a part is left to decide on"
        run(*post, "confirm", "w", str(seq), "assign=1:reader")
        run(*post, "post", "coordinator", "--no-ask", "--brief=reader", "--re=%d" % seq, "@reader BRIEF: check the index")
        assert not (board / "verification.json").exists(), "the reader has not reported"
        run(*post, "ready", "reader", text="the index is right")
        assert json.loads((board / "verification.json").read_text())["inputs"].keys() >= {"w"}

    def test_a_ready_that_leaves_a_part_uncovered_is_not_settled_with_the_files_that_landed(self):
        proj = self._folder()
        g, board, post, gate, first = self._accepted_shared(proj)
        run(*post, "member", "w", "id=w-1")
        assert "COMMITTED" in run(*gate, "commit", first["candidate"], "-m", "land")
        run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        run(*post, "post", "coordinator", "--no-ask", "--brief=w", "@w BRIEF: add the offline mode")
        said = run(*post, "ready", "w", '--uncovered=["offline mode"]', text="did not get to it")
        assert "nothing has changed since" not in said, said
        entry = json.loads((board / "members.json").read_text())["members"]["w"]
        assert entry.get("on_call") != "1", entry

    def test_a_commit_refuses_a_link_whose_target_the_index_hides(self):
        proj, g = self._repo()
        (proj / "new.txt").write_text("new")
        os.symlink("file.txt", proj / "alias")
        g("add", "alias", "new.txt")
        g("commit", "-q", "-m", "alias")
        board, post, gate = team(proj, "Link")
        g("update-index", "--assume-unchanged", "alias")
        os.remove(proj / "alias")
        os.symlink("new.txt", proj / "alias")
        (proj / "file.txt").write_text("v2\n")
        cand = passed(post, gate, 'test "$(readlink alias)" = new.txt')
        run(*gate, "accept", cand)
        landed = attempt(*gate, "commit", cand, "-m", "land")
        assert landed.returncode and "alias" in landed.stderr, landed.stdout + landed.stderr
        assert g("show", "HEAD:file.txt") == "v1"

    def test_the_hygiene_scan_reads_the_board_under_its_lock(self):
        import fcntl
        proj, _ = self._repo()
        board, _, _ = started(proj, "Locked")
        seen = []

        class Read(Exception):
            pass

        def spy(run_dir, **_kw):
            # A load repairs a post its writer saved and has not appended yet: it must not run beside that writer.
            with open(Path(run_dir) / ".lock", "a") as probe:
                try:
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    seen.append("free")
                except BlockingIOError:
                    seen.append("held")
            raise Read()

        with mock.patch.object(verify, "load", spy), self.assertRaises(Read):
            verify.check_hygiene(board, proj, [(proj, "HEAD", [], "")], None, {})
        assert seen == ["held"], seen

    def test_a_commit_stopped_before_it_was_noted_is_noted_by_recover_index(self):
        proj, g = self._repo()
        (proj / "file.txt").write_text("v2\n")
        board, post, gate = team(proj, "Stopped")
        cand = passed(post, gate, "true")
        run(*gate, "accept", cand)
        with mock.patch.object(verify, "note_landing", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            verify.commit(board, proj, cand, "land")
        self.assertIsNone(json.loads((board / "verification.json").read_text()).get("landed"))
        self.assertIn("RECOVERED INDEX", run(*gate, "recover-index", cand))
        self.assertEqual(json.loads((board / "verification.json").read_text())["landed"], g("rev-parse", "HEAD"))
        self.assertFalse(verify.recovery_file(board, cand).exists())

    def test_a_plan_for_a_closed_run_is_refused_before_its_checks_run(self):
        proj, _ = self._repo()
        board, _, gate = team(proj, "Closed")
        state = json.loads((board / "members.json").read_text())
        (board / "members.json").write_text(json.dumps({**state, "closed": True}))
        refused = attempt(*gate, "prepare", "shared", "--check", "unit:touch ran.txt", "--quick-check", "touch ran.txt", "--when-ready")
        self.assertIn(verify.RUN_CLOSED, refused.stderr)
        self.assertFalse((proj / "ran.txt").exists())
        self.assertFalse((board / verify.START_FILE).exists())

    def test_a_claim_covers_a_file_of_a_project_below_its_repositorys_top(self):
        """Claims are named from the project folder, and Git names what changed from the repository's top."""
        top = self._folder()
        engine.repository(top, {"package/src/a.txt": "one\n"})
        project = top / "package"
        board, post, _ = started(project, "Below")
        run(*post, "member", "w", "id=w-1", "paths=src")
        run(*post, "member", "free", "id=f-1")
        for name in ("src/a.txt", "mine.txt"):
            (project / name).write_text("two\n")
        record = {"left": {}, "pending": {}}
        verify.note_left(record, project, top, "probe", board)
        self.assertEqual(list(record["left"]), ["package/mine.txt"])
        (project / "mine.txt").unlink()
        entry = {"digest": verify.left_digest(project / "src/a.txt"), "command": "probe"}
        verify.write_leftovers(project, board, {"left": {"package/src/a.txt": entry}, "pending": {}})
        verify.refuse_probe_output(board, project, "shared")
        # Who goes on call handled what landed under nobody's claim, by the same names.
        (project / "mine.txt").write_text("two\n")
        for name in ("w", "free"):
            run(*post, "ready", name, text="done")
        state, posts = verify.load(board)
        inputs = {name: [seq, ""] for seq, name in enumerate(("w", "free"), len(posts) - 1)}
        with mock.patch.object(verify, "put_on_call") as put:
            verify.mark_accepted(state, posts, {"inputs": inputs, "mode": "shared"}, project)
        self.assertEqual([call.args[1] for call in put.call_args_list], [[], ["mine.txt"]])

    def test_a_commit_refuses_a_file_the_index_still_holds_as_a_link(self):
        proj, g = self._repo()
        os.symlink("file.txt", proj / "alias")
        g("add", "alias")
        g("commit", "-q", "-m", "alias")
        board, post, gate = team(proj, "Type")
        g("update-index", "--assume-unchanged", "alias")
        os.remove(proj / "alias")
        (proj / "alias").write_text("file.txt")  # the bytes a link to file.txt is stored as
        (proj / "file.txt").write_text("v2\n")
        cand = passed(post, gate, "test ! -L alias")
        run(*gate, "accept", cand)
        landed = attempt(*gate, "commit", cand, "-m", "land")
        assert landed.returncode and "alias" in landed.stderr, landed.stdout + landed.stderr

    def test_a_submodule_whose_registration_or_url_was_removed_is_no_candidate(self):
        for remove in (lambda proj, g: os.remove(proj / ".gitmodules"),
                       lambda proj, g: g("config", "-f", ".gitmodules", "--unset", "submodule.vendor/lib.url")):
            _, proj, g = self._with_library()
            _, post, gate = team(proj, "Registration")
            remove(proj, g)
            # The guards of the landing run at `accept`: the commit would hold the pointer and no way to fetch it.
            refused = attempt(*gate, "accept", passed(post, gate, "test -f vendor/lib/file.txt"))
            assert refused.returncode and "vendor/lib" in refused.stderr and ".gitmodules" in refused.stderr, refused.stdout + refused.stderr

    def test_a_file_the_index_hides_is_still_a_change_after_a_shared_commit(self):
        proj = self._folder()
        g, board, post, gate, first = self._accepted_shared(proj)
        assert "COMMITTED" in run(*gate, "commit", first["candidate"], "-m", "land")
        g("update-index", "--assume-unchanged", "file.txt")
        (proj / "file.txt").write_text("v3\n")
        said = run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
        assert "nothing has changed since" not in said, said
        assert json.loads((board / "verification.json").read_text())["candidate"] != first["candidate"]

    def test_attention_under_a_shared_lock_repairs_nothing_through_verification(self):
        proj, _ = self._repo()
        board, post, gate = team(proj, "Shared lock")
        (proj / "file.txt").write_text("v2\n")
        passed(post, gate, "true")
        journal = board / "board.jsonl"
        with journal.open("ab") as f:
            f.write(b'{"seq":')  # a record its writer is still appending
        cut = journal.read_bytes()
        os.chmod(board / ".lock", 0o400)
        try:
            # A real process: the lock it falls back to is the shared one, which other readers hold with it.
            said = subprocess.run([*post, "attention", "--json"], capture_output=True, text=True)
        finally:
            os.chmod(board / ".lock", 0o600)
        assert said.returncode == 0, said.stderr
        assert "items" in json.loads(said.stdout), said.stdout
        assert journal.read_bytes() == cut

    def test_a_pointer_that_never_had_a_registration_survives_another_change_to_gitmodules(self):
        library, proj = self._folder(), self._folder()
        engine.repository(library)
        g = engine.repository(proj)
        g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
        g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/old")
        g("config", "-f", ".gitmodules", "--remove-section", "submodule.vendor/old")
        g("add", ".gitmodules")
        g("commit", "-q", "-m", "one registered, one not")
        board, post, gate = team(proj, "Legacy")
        g("config", "-f", ".gitmodules", "submodule.vendor/lib.branch", "main")
        cand = passed(post, gate, "true")
        assert "ACCEPTED" in run(*gate, "accept", cand)

    def test_a_commit_that_landed_is_reported_though_its_record_could_not_be_saved(self):
        proj = self._folder()
        g, board, _, _, first = self._accepted_shared(proj)
        real = verify.save_candidate

        def full(run_dir, candidate):
            if candidate.get("landed"):
                raise OSError("disk full")
            return real(run_dir, candidate)

        with mock.patch.object(verify, "save_candidate", full), contextlib.redirect_stdout(io.StringIO()) as said, \
                contextlib.redirect_stderr(io.StringIO()):
            verify.commit(board, proj, first["candidate"], "land")
        assert "COMMITTED " + first["candidate"] in said.getvalue(), said.getvalue()
        assert g("show", "HEAD:file.txt") == "v2"

    def test_exact_mismatch_preserves_verified_by_and_candidate_state(self):
        _, proj, g = self._with_library()
        board, post, gate = team(proj, "Exact")
        g("switch", "-q", "-c", "work")
        (proj / "file.txt").write_text("v2")
        g("commit", "-q", "-am", "work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", commit, text="done")
        made = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        line = run(*gate, "test", made["candidate"], "v").splitlines()[-1]
        before = json.loads((board / "verification.json").read_text())
        assert before["verified_by"] == "v"
        # Mutate the candidate's checkout (populate submodule) so exact digest fails before checks run.
        subprocess.run(["git", "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q", "vendor/lib"],
                       cwd=made["path"], check=True, capture_output=True)
        refused = subprocess.run([*gate, "test", made["candidate"], "v"], capture_output=True, text=True)
        assert refused.returncode and "changed since it was prepared" in refused.stderr, refused.stderr
        after = json.loads((board / "verification.json").read_text())
        assert after == before
        # Acceptance reads every file too, and so does the verdict that would file the pass: a pass earned on a
        # checkout that is no longer the one there is void, refused before it is posted.
        unposted = subprocess.run([*post, *engine.asking(["verdict", "v"])], input=passing(line), text=True,
                                  capture_output=True)
        assert unposted.returncode, unposted.stdout
        assert "that pass is void" in unposted.stderr, unposted.stderr
        assert json.loads((board / "verification.json").read_text()) == before
        unaccepted = subprocess.run([*gate, "accept", made["candidate"]], capture_output=True, text=True)
        assert unaccepted.returncode and "changed since it was prepared" in unaccepted.stderr, unaccepted.stderr
        # Nor is it kept as the standing candidate: `test` refuses it, so a dispatch that kept it would ask for nothing.
        again = json.loads(run(*gate, "prepare", "isolated", "--check", "true", "--keep-standing"))
        assert again["candidate"] != made["candidate"] and not again.get("standing"), again
        made_again = json.loads((board / "verification.json").read_text())
        assert made_again["candidate"] == again["candidate"]

    def test_a_standing_isolated_candidate_is_kept_only_while_it_holds_every_writers_commit(self):
        proj, g = self._repo()
        board, post, gate = team(proj, "Standing")
        g("switch", "-q", "-c", "work")
        (proj / "file.txt").write_text("v2")
        g("commit", "-q", "-am", "work")
        work = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", work, text="done")
        made = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
        # A read-only member that nothing waits for changes nothing the candidate holds: it stands.
        run(*post, "member", "scout", "profile=investigator", "writes=0", "paths=any.txt")
        run(*post, "ready", "scout", text="found it")
        run(*post, "confirm", "scout", str(len((board / "board.jsonl").read_text().splitlines())))
        kept = json.loads(run(*gate, "prepare", "isolated", "--check", "true", "--keep-standing"))
        assert kept["candidate"] == made["candidate"] and kept.get("standing"), kept
        # A new writer's commit that changes no file is still a revision acceptance must land.
        run(*post, "member", "late")
        g("switch", "-q", "-c", "late", work)
        g("commit", "-q", "--allow-empty", "-m", "marker")
        marker = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "late", marker, text="done")
        again = json.loads(run(*gate, "prepare", "isolated", "--check", "true", "--keep-standing"))
        assert again["candidate"] != made["candidate"] and not again.get("standing"), again
        g("merge-base", "--is-ancestor", marker, again["commit"])

    def test_removed_public_symbols_resets_across_diff_git_and_requires_hunk(self):
        diff = (
            "diff --git a/a.py b/a.py\n"
            "--- a/a.py\n"
            "+++ b/a.py\n"
            "@@ -1 +0,0 @@\n"
            "-def gone():\n"
            "diff --git a/b.py b/b.py\n"
            "Binary files a/b.py and b/b.py differ\n"
            "-def binary_noise():\n"
            "+def added_noise():\n"
            "diff --git a/c.py b/c.py\n"
            "--- a/c.py\n"
            "+++ b/c.py\n"
            "-def before_hunk():\n"
            "@@ -1 +1 @@\n"
            "-def real_removed():\n"
            "+def real_added():\n"
        )
        assert verify.removed_public_symbols(diff) == {"gone": ["a.py"], "real_removed": ["c.py"]}

    def _cleaned_up(self, snapshots, stubborn=()):
        """What `cleanup` of process 10 sent, as the lists of (pid, signal) and (group, signal), and what it said, where
        SNAPSHOTS are the descendants it finds each time (the last one again after that) and a STUBBORN pid never dies."""
        proc = SimpleNamespace(pid=10, poll=lambda: 0, wait=lambda **_k: 0)
        clock, err, found = [0.0], io.StringIO(), iter(snapshots)

        def killer(sent, dead):
            def kill(target, sig):
                sent.append((target, sig))
                if sig == 0 and target in dead:
                    raise ProcessLookupError
                if sig and target not in stubborn:
                    dead.add(target)
            return kill

        def sleep(seconds):
            clock[0] += seconds
        pids, groups = [], []
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        with mock.patch.object(verify, "_descendant_snapshot_with_identities", side_effect=lambda _pid: next(found, snapshots[-1])), \
                mock.patch.object(verify.os, "kill", killer(pids, set())), mock.patch.object(verify.os, "killpg", killer(groups, set())), \
                mock.patch.object(verify.time, "monotonic", side_effect=lambda: clock[0]), mock.patch.object(verify.time, "sleep", sleep), \
                mock.patch.object(verify.sys, "stderr", err):
            verify.cleanup(proc)
        return pids, groups, err.getvalue()

    def test_cleanup_signals_descendant_pids_and_reports_survivors(self):
        table = "PID PPID PGID\n 10 1 10\n 11 10 11\n 12 11 1\n"
        with mock.patch.object(verify.sys, "platform", "darwin"), \
             mock.patch.object(verify.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=table, returncode=0)):
            pids, groups, _ = verify._descendant_snapshot_with_identities(10)
        assert {10, 11, 12} <= pids and groups == {10, 11} - {os.getpgrp()}, (pids, groups)
        killed, killed_groups, said = self._cleaned_up([({10, 11, 12}, {10, 11}, {10: "t10", 11: "t11", 12: "t12"})], stubborn=(12,))
        assert (12, signal.SIGTERM) in killed, killed
        assert (12, signal.SIGKILL) in killed, killed
        assert (11, signal.SIGTERM) in killed_groups, killed_groups
        assert "12" in said, said

    def test_cleanup_rescans_and_signals_descendant_spawned_around_snapshot(self):
        # The first finds the group, the second is SIGTERM's own, and only the rescan after it sees pid 12.
        grown = [({*range(10, last + 1)}, {*range(10, last + 1)}, {pid: "t%d" % pid for pid in range(10, last + 1)}) for last in (10, 11, 12)]
        killed, killed_groups, said = self._cleaned_up(grown)
        assert (12, signal.SIGTERM) in killed, killed
        assert (12, signal.SIGTERM) in killed_groups, killed_groups
        assert said == "", said

    def test_cleanup_retains_escaped_descendant_and_skips_reused_pid(self):
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, number, signal.getsignal(number))

        # 1. Escaped descendant (12) leaves PPID tree during SIGTERM while (11) exits; 12 is still SIGKILLed & reported.
        snapshots = iter([
            ({10, 11, 12}, {10, 11}, {10: "t10", 11: "t11", 12: "t12"}),  # initial snapshot
            ({10, 11, 12}, {10, 11}, {10: "t10", 11: "t11", 12: "t12"}),  # SIGTERM seed
            ({10, 11, 12}, {10, 11}, {10: "t10", 11: "t11", 12: "t12"}),  # SIGTERM rescan
            ({10}, {10}, {10: "t10", 12: "t12"}),                         # SIGKILL validation (12 escaped PPID tree)
            ({10}, {10}, {10: "t10", 12: "t12"}),                         # SIGKILL rescan
            ({10}, {10}, {10: "t10", 12: "t12"}),                         # final survivor validation
        ])
        proc = SimpleNamespace(pid=10, poll=lambda: 0, wait=lambda **_k: 0)
        killed_pids = []

        def fake_kill(pid, sig):
            killed_pids.append((pid, sig))
            if sig == 0 and pid == 12:
                return  # 12 survives SIGTERM and SIGKILL
            if sig == 0:
                raise ProcessLookupError

        clock = [0.0]
        err = io.StringIO()
        with contextlib.ExitStack() as patches:
            for patch in (
                mock.patch.object(verify, "_descendant_snapshot_with_identities",
                                  side_effect=lambda _pid: next(snapshots, (set(), set(), {}))),
                mock.patch.object(verify.os, "kill", side_effect=fake_kill),
                mock.patch.object(verify.os, "killpg", side_effect=ProcessLookupError),
                mock.patch.object(verify.time, "monotonic", side_effect=lambda: clock[0]),
                mock.patch.object(verify.time, "sleep", side_effect=lambda dt: clock.__setitem__(0, clock[0] + dt)),
                mock.patch.object(verify.sys, "stderr", err),
            ):
                patches.enter_context(patch)
            verify.cleanup(proc)
        assert (12, signal.SIGKILL) in killed_pids, killed_pids
        assert (11, signal.SIGKILL) not in killed_pids, killed_pids
        assert "12" in err.getvalue(), err.getvalue()

        # 2. PID reuse between SIGTERM and SIGKILL (different start_time) is NOT SIGKILLed or reported.
        snapshots2 = iter([
            ({10, 12}, {10}, {10: "t10", 12: "t12"}),
            ({10, 12}, {10}, {10: "t10", 12: "t12"}),
            ({10, 12}, {10}, {10: "t10", 12: "t12"}),
            ({10, 12}, {10}, {10: "t10", 12: "t12-reused"}),
            ({10, 12}, {10}, {10: "t10", 12: "t12-reused"}),
            ({10, 12}, {10}, {10: "t10", 12: "t12-reused"}),
        ])
        killed_pids2 = []
        clock2 = [0.0]
        err2 = io.StringIO()
        with contextlib.ExitStack() as patches:
            for patch in (
                mock.patch.object(verify, "_descendant_snapshot_with_identities",
                                  side_effect=lambda _pid: next(snapshots2, (set(), set(), {}))),
                mock.patch.object(verify.os, "kill", side_effect=lambda p, s: killed_pids2.append((p, s))),
                mock.patch.object(verify.os, "killpg", side_effect=ProcessLookupError),
                mock.patch.object(verify.time, "monotonic", side_effect=lambda: clock2[0]),
                mock.patch.object(verify.time, "sleep", side_effect=lambda dt: clock2.__setitem__(0, clock2[0] + dt)),
                mock.patch.object(verify.sys, "stderr", err2),
            ):
                patches.enter_context(patch)
            verify.cleanup(proc)
        assert (12, signal.SIGKILL) not in killed_pids2, killed_pids2
        assert err2.getvalue() == "", err2.getvalue()

        # 3. First snapshot retains identity even if descendant reparents before SIGTERM; unestablished identity is not SIGKILLed.
        snapshots3 = iter([
            ({10, 12, 13}, {10}, {10: "t10", 12: "t12"}),  # 12 has identity, 13 has none
            ({10, 13}, {10}, {10: "t10", 12: "t12"}),      # 12 reparented before SIGTERM seed, still same ident
            ({10, 13}, {10}, {10: "t10", 12: "t12"}),
            ({10, 13}, {10}, {10: "t10", 12: "t12"}),
            ({10, 13}, {10}, {10: "t10", 12: "t12"}),
            ({10, 13}, {10}, {10: "t10", 12: "t12"}),
        ])
        killed_pids3 = []
        clock3 = [0.0]
        err3 = io.StringIO()
        with contextlib.ExitStack() as patches:
            for patch in (
                mock.patch.object(verify, "_descendant_snapshot_with_identities",
                                  side_effect=lambda _pid: next(snapshots3, (set(), set(), {}))),
                mock.patch.object(verify.os, "kill", side_effect=lambda p, s: killed_pids3.append((p, s))),
                mock.patch.object(verify.os, "killpg", side_effect=ProcessLookupError),
                mock.patch.object(verify.time, "monotonic", side_effect=lambda: clock3[0]),
                mock.patch.object(verify.time, "sleep", side_effect=lambda dt: clock3.__setitem__(0, clock3[0] + dt)),
                mock.patch.object(verify.sys, "stderr", err3),
            ):
                patches.enter_context(patch)
            verify.cleanup(proc)
        assert (12, signal.SIGTERM) in killed_pids3 and (12, signal.SIGKILL) in killed_pids3, killed_pids3
        assert (13, signal.SIGTERM) in killed_pids3 and (13, signal.SIGKILL) not in killed_pids3, killed_pids3

    def test_proc_stat_rows_parses_linux_proc(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc_dir = Path(tmp)
            (proc_dir / "10").mkdir()
            # comm with spaces and parens: "(my (app))"
            fields = ["S", "1", "10", "10", "0", "-1", "0"] + ["0"] * 12 + ["123456", "0"]
            (proc_dir / "10" / "stat").write_text("10 (my (app)) " + " ".join(fields))
            (proc_dir / "notapid").mkdir()
            real_open = open
            with mock.patch.object(verify.os, "listdir", return_value=["10", "notapid"]), \
                 mock.patch("builtins.open", side_effect=lambda p, *a, **kw: real_open(str(proc_dir / "10" / "stat"), *a, **kw) if p == "/proc/10/stat" else real_open(p, *a, **kw)):
                rows = verify._proc_stat_rows()
            self.assertEqual(rows, [(10, 1, 10, "123456")])


class DetachedChecks(Folders):
    """`verify.py … checks`: a candidate's checks run by the board's waiter with no verifier, the outcome recorded as
    the candidate's `check` from exit codes and fields alone. The board's part (queueing, posting) is faked here by
    writing the record it writes."""

    def setUp(self):
        self.root = self._folder()

    def _run(self, *checks, quick=(), name="proj"):
        """A run in a new repository NAME whose worker is ready, with a shared candidate of CHECKS: (board, candidate)."""
        proj = self.root / name
        proj.mkdir()
        engine.repository(proj)
        board, post, _ = team(proj, "Detached")
        run(*post, "ready", "w", text="done")
        self.gate = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        self.proj = proj
        flags = [*(arg for check in quick for arg in ("--quick-check", check)), *(arg for check in checks for arg in ("--check", check))]
        return board, json.loads(run(*self.gate, "prepare", "shared", *flags))["candidate"]

    def test_no_check_is_named_as_running_once_the_last_one_ended(self):
        """What follows can take minutes (a failure run again on the start commit), and the pane named the last check for it."""
        board, cand = self._run("true")
        token, seen, judge = self._queue(board), [], verify.judge_tree

        def judged(run, *rest):
            seen.append(json.loads((run / verify.RUNNING_FILE).read_text())["step"])
            return judge(run, *rest)
        with mock.patch.object(verify, "judge_tree", judged), contextlib.redirect_stdout(io.StringIO()):
            verify.detached_checks(board, self.proj, cand, token)
        assert seen == [None], seen

    @staticmethod
    def _queue(board, **fields):
        """Write the `check` record the board writes when it queues the candidate's checks: its token."""
        record = json.loads((board / "verification.json").read_text())
        token = fields.pop("token", None) or os.urandom(16).hex()
        record["check"] = {"state": "queued", "token": token, "digest": record["digest"], "exact": record["exact"],
                           "queued": time.time(), "started": None, "finished": None, "tries": 1, "reason": None,
                           "results": [], **fields}
        (board / "verification.json").write_text(json.dumps(record))
        return token

    @staticmethod
    def _check(board):
        return json.loads((board / "verification.json").read_text())["check"]

    def _checks(self, cand, token, env=None):
        return subprocess.run([*self.gate, "checks", cand, "--token=" + token], capture_output=True, text=True,
                              env=None if env is None else {**os.environ, **env})

    def test_check_classes_are_read_from_a_prefix_and_deduplicated_by_command(self):
        vectors = {"unit:npm run test:unit": ("unit", "npm run test:unit"), "pytest a.py::test_b": ("integration", "pytest a.py::test_b"),
                   "npm run test:unit": ("integration", "npm run test:unit"), "unit::x": ("integration", "unit::x"),
                   "hygiene:ruff check .": ("hygiene", "ruff check ."), "compile:x\ny": ("compile", "x\ny")}
        for value, expected in vectors.items():
            self.assertEqual(verify.split_check(value), expected, value)
        for blank in ("compile:", "unit:  ", ""):
            with self.assertRaisesRegex(ValueError, "nonempty command"):
                verify.split_check(blank)
        # quick checks come first as compile checks, never parsed; each command once, its first class kept
        self.assertEqual(verify.planned_checks(["lint", "unit:q"], ["unit:lint", "unit:a", "hygiene:a", "b", "b"]),
                         (["lint", "unit:q", "a", "b"], ["compile", "compile", "unit", "integration"]))
        # the plan is compared by commands and classes
        self.assertTrue(verify.same_plan(["shared", "--check=unit:x"], {"mode": "shared", "checks": ["x"], "classes": ["unit"]}))
        self.assertFalse(verify.same_plan(["shared", "--check=x"], {"mode": "shared", "checks": ["x"], "classes": ["unit"]}))
        self.assertFalse(verify.same_plan(["shared", "--check=x"], {"mode": "shared", "checks": ["x"]}))
        board, cand = self._run("unit:echo u", "echo i", "hygiene:echo u", quick=("echo q",))
        record = json.loads((board / "verification.json").read_text())
        self.assertEqual(record["checks"], ["echo q", "echo u", "echo i"])
        self.assertEqual(record["classes"], ["compile", "unit", "integration"])
        # a record whose classes do not match its commands is no candidate
        with self.assertRaisesRegex(ValueError, "check classes"):
            verify.check_checks_field(board, {**record, "classes": ["unit"]}, {})

    def test_a_prepare_by_hand_whose_checks_differ_from_the_recorded_plan_is_refused(self):
        """Seen live: a hand-made candidate of three checks was replaced by the recorded plan's four at the next READY."""
        board, first = self._run("true", "echo a")  # no plan is recorded: any checks are taken
        plan = ["shared", "--quick-check=echo q", "--check=unit:true"]
        (board / verify.PLAN_FILE).write_text(json.dumps(plan))
        table = (board / "verification.json").read_bytes()
        for flags in (("--check", "true"), ("--check", "unit:true"), ("--no-checks",),
                      ("--quick-check", "echo q", "--check", "unit:true", "--check", "echo a"),
                      ("--quick-check", "echo q", "--check", "true", "--keep-standing")):
            with self.subTest(flags):
                refused = attempt(*self.gate, "prepare", "shared", *flags)
                self.assertEqual(refused.returncode, 1, refused.stdout)
                self.assertIn("differ from the plan this run has recorded", refused.stderr)
                self.assertIn("with --when-ready", refused.stderr)
        self.assertEqual((board / "verification.json").read_bytes(), table, "the candidate on the table stands")
        same = json.loads(run(*self.gate, "prepare", "shared", "--quick-check", "echo q", "--check", "unit:true"))
        self.assertNotEqual(same["candidate"], first)
        self.assertEqual(json.loads((board / verify.PLAN_FILE).read_text()), plan)

    def _again(self, board, *checks, **fields):
        """The next candidate of the same files with CHECKS, its checks run: (its id, its check)."""
        cand = json.loads(run(*self.gate, "prepare", "shared", *(arg for check in checks for arg in ("--check", check))))["candidate"]
        done = self._checks(cand, self._queue(board, **fields))
        self.assertEqual(done.returncode, 0, done.stderr)
        return cand, self._check(board)

    def _counting(self, name, ends=0):
        """A check that counts its runs outside the checkout and exits ENDS, and how often it ran."""
        count = self.root / name
        return "echo x >> %s; exit %d" % (shlex.quote(str(count)), ends), lambda: len(count.read_text().split()) if count.exists() else 0

    def test_a_check_that_passed_on_the_same_files_is_not_run_for_the_next_candidate(self):
        """Seen live: two candidates of one digest and the same checks, and the whole suite ran twice."""
        from board.candidate import tree_note
        (quick, quicks), (suite, suites), (extra, extras) = map(self._counting, ("quick", "suite", "extra"))
        board, first = self._run("true")
        first, check = self._again(board, "unit:" + quick, "unit:" + suite)
        self.assertEqual((check["state"], quicks(), suites()), ("green", 1, 1))
        second, check = self._again(board, "unit:" + quick, "unit:" + suite)
        self.assertNotEqual(second, first)
        self.assertEqual((check["state"], quicks(), suites()), ("green", 1, 1), check)
        self.assertEqual([one["reused"] for one in check["results"]], [first, first])
        self.assertTrue(all(Path(one["log"]).is_file() for one in check["results"]))
        events = board_module.events_of(str(board))
        self.assertEqual([one["reused"] for one in events if one["kind"] == "checks-reused"],
                         [[{"command": command, "candidate": first} for command in (quick, suite)]])
        self.assertEqual(sum(one["kind"] == "check-result" for one in events), 2, "a pass not run is no measured one")
        self.assertIn("Not run again, for it passed on the same files in this run: `%s` (candidate %s), " % (quick, first),
                      tree_note(check))
        # a third names the run that measured it; a new check runs, and so does the one after it, whose pass was
        # measured with nothing put in ahead of it: the new check may have left it another setup
        _, check = self._again(board, *("unit:" + one for one in (quick, extra, suite)))
        self.assertEqual((quicks(), suites(), extras()), (1, 2, 1))
        self.assertEqual([one.get("reused") for one in check["results"]], [first, None, None])
        (self.proj / "file.txt").write_text("changed\n")
        _, check = self._again(board, "unit:" + quick, "unit:" + suite)
        self.assertEqual((check["state"], quicks(), suites()), ("green", 2, 3))
        # a log that is gone is no evidence
        Path(check["results"][0]["log"]).unlink()
        self._again(board, "unit:" + quick, "unit:" + suite)
        self.assertEqual((quicks(), suites()), (3, 3))

    def _final(self, board, narrow, final, ends=True):
        """A candidate of these files with a NARROW and a FINAL check, the final one run on it only if it ENDS: its record."""
        cand = json.loads(run(*self.gate, "prepare", "shared", "--check", "unit:" + narrow, "--final-check", "unit:" + final))["candidate"]
        self.assertEqual(self._checks(cand, self._queue(board)).returncode, 0)
        if ends:
            record = json.loads((board / "verification.json").read_text())
            (board / "verification.json").write_text(json.dumps({**record, "first_check": record["check"]}))
            self.assertEqual(self._checks(cand, self._queue(board, tier="final")).returncode, 0)
        return json.loads((board / "verification.json").read_text())

    def test_a_final_check_is_run_for_its_own_tier_alone_and_reused_by_no_other_candidate(self):
        (narrow, narrows), (final, finals) = self._counting("narrow"), self._counting("final")
        board, _ = self._run("true")
        run(sys.executable, engine.BOARD, board, "limit", "detached_checks=on")
        record = self._final(board, narrow, final, ends=False)
        self.assertEqual(record["checks"], [narrow])
        self.assertEqual(record["final_checks"], [final])
        self.assertEqual(record["final_classes"], ["unit"])
        self.assertEqual(record["check"]["state"], "green")
        self.assertEqual(narrows(), 1)
        self.assertEqual(finals(), 0)
        record = self._final(board, narrow, final)
        self.assertEqual(record["check"]["tier"], "final")
        self.assertEqual(record["check"]["state"], "green")
        self.assertEqual(narrows(), 1)
        self.assertEqual(finals(), 1)
        self.assertEqual([one["command"] for one in record["check"]["results"]], [final])
        # the same files again: the narrow pass is handed on, through the final record that took its place, the final one never
        record = self._final(board, narrow, final)
        self.assertEqual(narrows(), 1, record["check"])
        self.assertEqual(finals(), 2, record["check"])
        self.assertTrue(all("reused" not in one for one in record["check"]["results"]))
        kept = [one["checked"]["results"] for one in record["superseded"] if "checked" in one]
        self.assertEqual({one["command"] for results in kept for one in results if one["command"] in (narrow, final)}, {narrow})
        # nor as a check of every candidate, when a later plan makes it one
        _, check = self._again(board, "unit:" + narrow, "unit:" + final)
        self.assertEqual(check["state"], "green", check)
        self.assertEqual(narrows(), 1)
        self.assertEqual(finals(), 3)

    OLD_FAILURE = "echo FAILED t.py::test_old; exit 1"

    def _red_final(self, narrow, name, final: "str | list[str]" = OLD_FAILURE):
        """The result of the last of the FINAL checks after NARROW, in a new repository NAME."""
        board, _ = self._run("true", name=name)
        run(sys.executable, engine.BOARD, board, "limit", "detached_checks=on")
        (self.proj / ".git" / "info" / "exclude").write_text("build/\n.swarm/\n")
        (self.proj / "file.txt").write_text("changed\n")
        cand = json.loads(run(*self.gate, "prepare", "shared", "--check", narrow,
                              *("--final-check=unit:" + one for one in ([final] if isinstance(final, str) else final))))["candidate"]
        self.assertEqual(self._checks(cand, self._queue(board)).returncode, 0)
        record = json.loads((board / "verification.json").read_text())
        self.assertEqual(record["check"]["state"], "green", record["check"])
        (board / "verification.json").write_text(json.dumps({**record, "first_check": record["check"]}))
        self.assertEqual(self._checks(cand, self._queue(board, tier="final")).returncode, 0)
        return self._check(board)["results"][-1]

    def test_a_final_check_is_not_waived_past_one_that_passed_and_left_other_files(self):
        reads = 'test "$(cat %s 2>/dev/null)" = right || { echo FAILED t.py::test_value; exit 1; }'
        out = '"$SWARM_VERIFY_OUTPUT_DIR/value"'
        for name, narrow, final in (("output", "true", ["cp file.txt " + out, reads % out]),
                                    ("ignored", "mkdir -p build; cp file.txt build/value", reads % "build/value"),
                                    ("removed", "mkdir -p build; echo x > build/a; grep -qx changed file.txt || rm build/a", self.OLD_FAILURE),
                                    # The final checks get an output folder of their own here, and the start has one for all of them.
                                    ("tier", "echo x > " + out, reads % out),
                                    ("unread", "mkdir -p build; ln -sfn %s build/away" % self._folder(), self.OLD_FAILURE)):
            with self.subTest(name):
                result = self._red_final("unit:" + narrow, name, final)
                self.assertEqual(result["reason"], "exit", result)
                self.assertIn("did not leave the same files", result["start_why"])

    def test_what_a_check_left_is_told_by_what_it_holds(self):
        project, outside, sides = self._folder(), self._folder(), []
        (project / "deps").mkdir()
        (outside / "state").write_text("old")
        for _ in "ab":
            checkout = self._folder()
            (checkout / "deps").symlink_to(project / "deps")
            (checkout / "file").symlink_to(outside / "state")
            (checkout / "work.py").write_text("the work's own diff: %s" % checkout)
            sides.append(verify.setup_roots(checkout, None, project, ["deps"]))

        def left(places, change):
            before = verify.folder_state(places)
            change(places["checkout"])
            return verify.left_between(places, before, verify.folder_state(places))

        for name, change in (("new", lambda root: (root / "new").write_text("x")),
                             ("folder", lambda root: (root / "empty").mkdir()),
                             ("mode", lambda root: (root / "new").chmod(0o755)),
                             ("gone", lambda root: (root / "new").unlink()),
                             ("through a folder link", lambda root: (root / "deps" / "cache").write_text("x")),
                             ("through a file link", lambda root: (root / "file").write_text("x"))):
            with self.subTest(name):
                here, there = (left(places, change) for places in sides)
                self.assertTrue(here)
                self.assertEqual(here, there)
        self.assertEqual(left(sides[0], lambda root: (root / "__pycache__").mkdir()), "")
        self.assertNotEqual(*(left(places, lambda root: (root / "new").write_text(str(root))) for places in sides))
        self.assertIsNone(left(sides[0], lambda root: os.mkfifo(root / "pipe")), "what it holds cannot be read")
        self.assertIsNone(left(sides[1], lambda root: (root / "away").symlink_to(outside)), "nor what is written behind it")

    def test_a_final_check_red_before_the_work_is_waived_past_one_that_left_the_same_files(self):
        for name, narrow in (("nothing", "true"), ("same", "mkdir -p build/deep; echo x > build/deep/a; ln -sf deep/a build/link"),
                             ("cache", "mkdir -p __pycache__; cp file.txt __pycache__/a")):  # a runner's own, no check's setup
            with self.subTest(name):
                result = self._red_final("unit:" + narrow, name)
                self.assertEqual((result["reason"], result.get("start_same")), ("waived", True), result)

    def test_a_final_check_red_before_the_work_is_not_waived_past_a_test_the_work_turned_green(self):
        result = self._red_final("unit:grep -qx changed file.txt", "plain")
        self.assertEqual(result["reason"], "exit", result)
        self.assertIn("not set up alike", result["start_why"])

    def test_a_final_check_is_not_waived_on_what_an_earlier_one_left_outside_the_checkout(self):
        # The start alone passes it: there the earlier check fails and writes nothing, so the final one reads the candidate's state.
        state = self._folder() / "state"
        result = self._red_final("unit:grep -qx changed file.txt && echo new > %s" % state, "outside",
                                 "! grep -qx new %s || { echo FAILED t.py::test_new; exit 1; }" % state)
        self.assertEqual(result["reason"], "exit", result)
        self.assertIn("not set up alike", result["start_why"])

    def test_the_start_runs_the_checks_in_the_order_they_ran_on_the_candidate(self):
        board, _ = self._run("true")
        run(sys.executable, engine.BOARD, board, "limit", "detached_checks=on")
        (self.proj / ".git" / "info" / "exclude").write_text("build/\n.swarm/\n")
        (self.proj / "file.txt").write_text("changed\n")
        writes = ["mkdir -p build; echo %s > build/state" % name for name in "ab"]
        # It fails on the change alone, but at the start too after the check that writes b: the plan's order, not the one they ran in.
        final = "grep -qx a build/state && ! grep -qx changed file.txt || { echo FAILED t.py::test_new; exit 1; }"
        cand = json.loads(run(*self.gate, "prepare", "shared", *(arg for one in writes for arg in ("--check", "unit:" + one)),
                              "--final-check", "unit:" + final))["candidate"]
        with mock.patch.object(verify, "cheap_first", return_value=[1, 0]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(verify.detached_checks(board, self.proj, cand, self._queue(board)), 0)
        record = json.loads((board / "verification.json").read_text())
        self.assertEqual(record["check"]["state"], "green", record["check"])
        (board / "verification.json").write_text(json.dumps({**record, "first_check": record["check"]}))
        self.assertEqual(self._checks(cand, self._queue(board, tier="final")).returncode, 0)
        result = self._check(board)["results"][0]
        self.assertEqual(result["reason"], "exit", result)
        self.assertIn("it passes on the base", result["start_why"])

    def test_a_failure_is_the_starts_own_only_in_the_order_the_checks_ran(self):
        # The last check fails on the change alone after a wrote the state, and at the start too after b did.
        checks = [*("mkdir -p build; echo %s > build/state" % name for name in "ab"),
                  "grep -qx a build/state && ! grep -qx changed file.txt || { echo FAILED t.py::test_new; exit 1; }"]
        for name, order, reason in (("ran", [1, 0, 2], "exit"), ("plan", [0, 1, 2], "failing-before")):
            with self.subTest(name):
                board, _ = self._run("true", name=name)
                (self.proj / ".git" / "info" / "exclude").write_text("build/\n.swarm/\n")
                (self.proj / "file.txt").write_text("changed\n")
                cand = json.loads(run(*self.gate, "prepare", "shared", *(arg for one in checks for arg in ("--check", "unit:" + one))))["candidate"]
                with mock.patch.object(verify, "cheap_first", return_value=order), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(verify.detached_checks(board, self.proj, cand, self._queue(board)), 0)
                result = self._check(board)["results"][2]
                self.assertEqual(result["reason"], reason, result)
                self.assertEqual(result.get("start_why"), None if name == "plan" else mock.ANY, result)

    def test_a_final_check_that_passes_or_fails_otherwise_at_the_start_is_not_waived(self):
        for name, final, why in (("passes", "! grep -qx changed file.txt || { echo FAILED t.py::test_new; exit 1; }", "it passes on the base"),
                                 ("other", "echo FAILED t.py::test_$(cat file.txt); exit 1", "with other output")):
            with self.subTest(name):
                result = self._red_final("unit:true", name, final)
                self.assertEqual(result["reason"], "exit", result)
                self.assertIn(why, result["start_why"])

    def test_a_board_held_past_the_limit_loses_no_finished_checks(self):
        board, cand = self._run("true")
        token = self._queue(board)
        with self._board_held_past_the_limit(board, "run_checks"):
            self.assertEqual(verify.detached_checks(board, self.proj, cand, token), 0)
        check = self._check(board)
        self.assertEqual((check["state"], [one["exit"] for one in check["results"]]), ("green", [0]))

    def test_checks_a_waiter_started_wait_for_the_board_past_the_limit(self):
        board, cand = self._run("true")
        token = self._queue(board)
        with self._board_held_past_the_limit(board):
            self.assertEqual(verify.checks_action(board, self.proj, cand, token), 0)
        self.assertEqual(self._check(board)["state"], "green")

    def test_a_board_held_past_the_limit_loses_no_verifiers_test_and_no_prepared_candidate(self):
        board, cand = self._run("true")
        with self._board_held_past_the_limit(board, "run_checks"):
            verify.test_candidate(board, self.proj, cand, "v")
        self.assertEqual(json.loads((board / "verification.json").read_text())["verified_by"], "v")
        for step in ("candidate_record", "shared_hygiene"):  # before the scan reads the board, and before the record
            (self.proj / "file.txt").write_text(step)
            with self.subTest(step), self._board_held_past_the_limit(board, step):
                verify.prepare(board, self.proj, "shared", ["true"])
            last, cand = cand, json.loads((board / "verification.json").read_text())["candidate"]
            self.assertNotEqual(cand, last)

    def test_a_candidate_is_accepted_only_once_its_final_checks_passed_on_it(self):
        board, _ = self._run("true")
        run(sys.executable, engine.BOARD, board, "limit", "detached_checks=on")
        record = self._final(board, "true", "echo all", ends=False)
        for check, why in ((record["check"], "final checks have not passed"),
                           ({**record["check"], "tier": "final", "digest": "0" * 64}, "final checks have not passed"),
                           ({**record["check"], "tier": "final", "state": "running"}, "are running, not green")):
            with self.subTest(why):
                (board / "verification.json").write_text(json.dumps({**record, "check": check, "verified_by": "v", "verifier_active": True}))
                refused = attempt(*self.gate, "accept", record["candidate"])
                self.assertEqual(refused.returncode, 1, refused.stdout)
                self.assertIn(why, refused.stderr)

    def test_final_checks_are_refused_where_the_engine_could_not_run_them_once(self):
        board, _ = self._run("true")
        for flags, why in (
                (("shared", "--final-check", "x"), "at least one --check"),
                (("shared", "--no-checks", "--final-check", "x"), "at least one --check"),
                (("shared", "--check", "unit:x", "--final-check", "x"), "as a final check: give it once"),
                (("shared", "--check", "a", "--final-check", "unit: "), "nonempty command"),
                (("isolated", "--check", "a", "--members", "w", "--final-check", "x"), "a partial one is never accepted"),
                (("shared", "--check", "a", "--final-check", "x"), "detached_checks=on")):
            with self.subTest(flags):
                refused = attempt(*self.gate, "prepare", *flags)
                self.assertEqual(refused.returncode, 1, refused.stdout)
                self.assertIn(why, refused.stderr)
        refused = attempt(*self.gate, "prepare", "shared", "--when-ready", "--check", "a", "--final-check", "x")
        self.assertIn("detached_checks=on", refused.stderr)
        self.assertFalse((board / verify.PLAN_FILE).exists(), "a plan the run cannot keep is not recorded")
        # the plan is another when its final checks are, and one prepared by hand must have the plan's
        run(sys.executable, engine.BOARD, board, "limit", "detached_checks=on")
        record = {"mode": "shared", "checks": ["a"], "classes": ["integration"], "final_checks": ["x"], "final_classes": ["unit"]}
        plan = ["shared", "--check=a", "--final-check=unit:x"]
        self.assertTrue(verify.same_plan(plan, record))
        self.assertFalse(verify.same_plan(plan, {**record, "final_classes": ["compile"]}))
        self.assertFalse(verify.same_plan(plan[:2], record))
        (board / verify.PLAN_FILE).write_text(json.dumps(plan))
        self.assertIn("differ from the plan", attempt(*self.gate, "prepare", "shared", "--check", "a").stderr)
        run(*self.gate, "prepare", "shared", "--check", "a", "--final-check", "unit:x")
        # a record whose final classes do not match its commands is no candidate
        with self.assertRaisesRegex(ValueError, "final checks do not match"):
            verify.check_checks_field(board, {**record, "final_classes": []}, {})

    def test_only_a_pass_of_a_run_that_said_something_of_the_files_is_reused(self):
        for name, ends, state in (("red", 1, "code-failure"), ("missing", 127, "infrastructure")):
            with self.subTest(name):
                board, _ = self._run("true", name=name)
                first, check = self._again(board, "unit:echo a", "unit:exit %d" % ends)
                self.assertEqual(check["state"], state, check)
                _, check = self._again(board, "unit:echo a", "unit:exit %d" % ends)
                # the pass beside a code failure stands; an infrastructure run says nothing of any check
                self.assertEqual([one.get("reused") for one in check["results"]], [first if name == "red" else None, None])
        (slow, slows), (quick, quicks) = self._counting("slow"), self._counting("beside")
        board, _ = self._run("true", name="late")
        for turn in (1, 2):
            cand = json.loads(run(*self.gate, "prepare", "shared", "--check", "unit:" + quick,
                                  "--check", "unit:" + slow.replace("exit", "sleep 5; exit")))["candidate"]
            self._checks(cand, self._queue(board), {"SWARM_VERIFY_TIMEOUT": "1"})
            self.assertEqual((self._check(board)["state"], quicks(), slows()), ("timeout", 1, turn))
        # a check that changed what it read leaves no result, whatever it exited
        dirties, ran = self._counting("dirties")
        board, _ = self._run("true", name="dirtied")
        _, check = self._again(board, "unit:echo v2 > file.txt; " + dirties)
        self.assertEqual(check["reason"], "dirty")
        engine.git_in(self.proj)("checkout", "--", "file.txt")
        self._again(board, "unit:echo v2 > file.txt; " + dirties)
        self.assertEqual(ran(), 2)
        # one that failed and then passed on the same files comes and goes: it is run
        flaky, runs = self._counting("flaky")
        board, _ = self._run("true", name="unsteady")
        self._again(board, "unit:" + flaky, failed_before=[{"command": flaky, "reason": "exit"}])
        self._again(board, "unit:" + flaky)
        self.assertEqual(runs(), 2)

    def test_a_pass_whose_output_a_later_check_may_read_is_reused_only_with_all_after_it(self):
        count, counted = self._counting("made")
        makes = 'echo made > "$SWARM_VERIFY_OUTPUT_DIR/a"; ' + count
        reads = 'test -s "$SWARM_VERIFY_OUTPUT_DIR/a"'
        board, _ = self._run("true")
        self._again(board, "unit:" + makes, "unit:" + reads)
        _, check = self._again(board, "unit:" + makes, "unit:" + reads)
        self.assertEqual((check["state"], counted()), ("green", 1), "nothing is left to read it")
        _, check = self._again(board, "unit:" + makes, "unit:" + reads + " && true")
        self.assertEqual((check["state"], counted()), ("green", 2), check)
        # what a compile check built lies in ignored files no digest holds: other sources may be built there by now
        build, builds = self._counting("build")
        self._again(board, "compile:" + build, "unit:true")
        self._again(board, "compile:" + build, "unit:true")
        self.assertEqual(builds(), 1)
        self._again(board, "compile:" + build, "unit:echo new")
        self.assertEqual(builds(), 2)
        # an isolated candidate has a checkout of its own: what a pass left in another is not there
        log = board / "checks" / "a.log"
        log.write_text("")
        done = [{"command": name, "class": "unit", "exit": 0, "seconds": 1, "log": str(log), "reason": None} for name in "ab"]
        same = {"mode": "isolated", "digest": "d", "exact": "e", "symlink_digest": None}
        table = {**same, "checks": ["a", "b"], "classes": ["unit", "unit"], "check": {},
                 "superseded": [{"candidate": "c0", "checked": {**same, "results": done, "failed": []}}]}
        self.assertEqual([one and one["reused"] for one in verify.reused_results(table, log.parent, [])], ["c0", "c0"])
        table["checks"][1] = "other"
        self.assertEqual(verify.reused_results(table, log.parent, []), [None, None])
        table["checks"][1] = "b"
        for key in ("digest", "exact", "symlink_digest", "mode"):
            with self.subTest(key):
                self.assertEqual(verify.reused_results({**table, key: "x"}, log.parent, []), [None, None])

    def test_a_pass_of_a_bare_or_integration_check_is_never_reused(self):
        """Such a check may read what no digest holds; the class is the lead's word that this one does not."""
        (unit, units), (bare, bares), (whole, wholes) = map(self._counting, ("unit", "bare", "whole"))
        board, _ = self._run("true")
        first, _ = self._again(board, "unit:" + unit, bare, "integration:" + whole)
        _, check = self._again(board, "unit:" + unit, bare, "integration:" + whole)
        self.assertEqual((check["state"], units(), bares(), wholes()), ("green", 1, 2, 2), check)
        self.assertEqual([one.get("reused") for one in check["results"]], [first, None, None])
        # both classes count: the one it passed as and the one it is asked for now
        self._again(board, bare)
        self._again(board, "unit:" + bare)
        self.assertEqual(bares(), 4, "it passed as a bare check")
        self._again(board, "unit:" + bare)
        self.assertEqual(bares(), 4, "it passed as a unit check")
        self._again(board, bare)
        self.assertEqual(bares(), 5, "it is a bare check now")

    def test_a_duplicate_completion_records_once(self):
        board, cand = self._run("sleep 1")
        token = self._queue(board)
        both = [subprocess.Popen([*self.gate, "checks", cand, "--token=" + token], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for _ in range(2)]
        ended = [(process.wait(60), *process.communicate()) for process in both]
        self.assertEqual(sorted(code for code, _, _ in ended), [0, 3], ended)
        winner = next(out for code, out, _ in ended if code == 0)
        self.assertEqual(json.loads(winner), {"candidate": cand, "token": token, "state": "green", "reason": None})
        self.assertIn("stale: ", next(err for code, _, err in ended if code == 3))
        check = self._check(board)
        self.assertEqual(check["state"], "green")
        self.assertEqual(len(check["results"]), 1)
        self.assertEqual(check["results"][0]["exit"], 0)
        self.assertEqual(check["results"][0]["class"], "integration")
        # a run after the outcome is recorded writes nothing
        again = self._checks(cand, token)
        self.assertEqual(again.returncode, 3, again.stderr)
        self.assertEqual(self._check(board), check)
        self.assertFalse((board / ".checks-running.json").exists())

    def test_a_missing_command_is_infrastructure_and_not_retried(self):
        board, cand = self._run("no-such-command-for-swarm-checks")
        token = self._queue(board)
        done = self._checks(cand, token)
        self.assertEqual(done.returncode, 0, done.stderr)
        check = self._check(board)
        self.assertEqual((check["state"], check["reason"], check["tries"], check["token"]), ("infrastructure", "cannot-run", 1, token))
        self.assertEqual(check["results"][0]["exit"], 127)
        self.assertIsNotNone(check["finished"])

    def test_a_check_that_changes_the_sources_is_infrastructure_whatever_it_exits(self):
        for name, command in (("removed", "rm file.txt; exit 1"), ("edited", "echo v2 > file.txt; exit 1")):
            board, cand = self._run(command, name=name)
            done = self._checks(cand, self._queue(board))
            self.assertEqual(done.returncode, 0, done.stderr)
            check = self._check(board)
            self.assertEqual((check["state"], check["reason"]), ("infrastructure", "dirty"), name)
            self.assertEqual(check["results"][0]["reason"], "exit", name)

    def test_each_way_a_check_ends_decides_the_outcome(self):
        board, cand = self._run("exit 1")
        cases = [((), "exit 1", None, ("code-failure", "exit")),
                 ((), "head -c 17000000 /dev/zero", None, ("code-failure", "output-limit")),
                 ((), "sleep 5", {"SWARM_VERIFY_TIMEOUT": "1"}, ("timeout", "timeout")),
                 (("sleep 5",), "true", {"SWARM_VERIFY_ATTEMPT_TIMEOUT": "1"}, ("timeout", "timeout"))]
        for first, command, env, expected in cases:
            flags = [arg for check in (*first, command) for arg in ("--check", check)]
            cand = json.loads(run(*self.gate, "prepare", "shared", *flags))["candidate"]
            done = self._checks(cand, self._queue(board), env)
            self.assertEqual(done.returncode, 0, done.stderr)
            check = self._check(board)
            state, reason = expected
            self.assertEqual(check["state"], state, command)
            self.assertEqual(check["reason"], reason, command)
        # the check the attempt's deadline left unrun: no exit, no log
        self.assertEqual(check["results"][1], {"command": "true", "class": "integration", "exit": None, "seconds": 0,
                                               "log": None, "reason": "deadline"})
        reasons = [{"reason": reason} for reason in ("timeout", "exit", "cannot-run")]
        self.assertEqual(verify.outcome(reasons), ("infrastructure", "cannot-run"))
        self.assertEqual(verify.outcome(reasons[:2]), ("code-failure", "exit"))
        self.assertEqual(verify.outcome([{"reason": None}, reasons[0]]), ("timeout", "timeout"))
        self.assertEqual(verify.outcome([{"reason": None}, {"reason": "waived"}]), ("green", None))
        self.assertEqual(verify.outcome(reasons[:2], "dirty"), ("infrastructure", "dirty"))

    def test_a_process_that_cannot_start_is_tried_once_more(self):
        board, cand = self._run("true")
        token = self._queue(board)
        real = subprocess.Popen

        def popen(args, *rest, **kwargs):
            if list(args[:2]) == ["/bin/sh", "-c"]:
                raise OSError(11, "Resource temporarily unavailable")
            return real(args, *rest, **kwargs)
        out = io.StringIO()
        with mock.patch.object(verify.subprocess, "Popen", popen), contextlib.redirect_stdout(out):
            first = verify.checks_action(board, self.proj, cand, token)
            check = self._check(board)
            second = verify.checks_action(board, self.proj, cand, check["token"])
        self.assertEqual(first, 4)
        self.assertEqual((check["state"], check["tries"], check["reason"], check["results"]), ("queued", 2, "spawn-error", []))
        self.assertNotEqual(check["token"], token)
        self.assertEqual(json.loads(out.getvalue().splitlines()[0])["state"], "queued")
        self.assertEqual(second, 0)
        final = self._check(board)
        self.assertEqual((final["state"], final["reason"], final["tries"]), ("infrastructure", "spawn-error", 2))
        self.assertIsNone(final["results"][0]["exit"])
        self.assertEqual(final["results"][0]["reason"], "spawn-error")

    def test_a_busy_verification_lock_is_tried_once_more(self):
        board, cand = self._run("true")
        token = self._queue(board)
        with (self.proj / ".git" / ".verification.lock").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            with mock.patch.object(verify, "DEFAULT_ATTEMPT_TIMEOUT", 0.3), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                first = verify.checks_action(board, self.proj, cand, token)
                requeued = self._check(board)
                stale = verify.checks_action(board, self.proj, cand, token)
                second = verify.checks_action(board, self.proj, cand, requeued["token"])
        self.assertEqual((first, stale, second), (4, 3, 0))
        self.assertEqual((requeued["state"], requeued["tries"], requeued["reason"]), ("queued", 2, "lock-wait"))
        final = self._check(board)
        self.assertEqual((final["state"], final["reason"], final["results"]), ("infrastructure", "lock-wait", []))

    def test_a_quick_check_failing_on_the_starting_commit_is_named_as_failing_before(self):
        lint = "test ! -e file.txt || { echo 'file.txt:1: error: old defect'; exit 3; }"
        board, cand = self._run("true", quick=(lint,))
        with contextlib.redirect_stdout(io.StringIO()):
            record = verify.start_checks(board, self.proj, [lint])
        started = (board / "start-checks.json").read_text()
        done = self._checks(cand, self._queue(board))
        self.assertEqual(done.returncode, 0, done.stderr)
        check = self._check(board)
        self.assertEqual((check["state"], check["reason"]), ("code-failure", "failing-before"))
        self.assertEqual(check["results"][0]["class"], "compile")
        self.assertEqual(check["results"][0]["start_log"], record["checks"][lint]["log"])
        self.assertEqual(check["results"][1]["reason"], "skipped", "the candidate cannot pass whatever it says")
        self.assertEqual((board / "start-checks.json").read_text(), started)

    def test_a_command_that_cannot_run_is_the_works_failure_only_when_the_candidate_took_its_file_away(self):
        proj = self.root / "proj"
        proj.mkdir()
        engine.repository(proj)
        (proj / "run.sh").write_text("exit 0\n")
        (proj / "tool.sh").write_text("#!/bin/sh\nexit 0\n")
        (proj / "tool.sh").chmod(0o755)
        for args in (("add", "run.sh", "tool.sh"), ("commit", "-q", "-m", "scripts")):
            subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, env=NO_GIT_ENV)
        # a tool on PATH at plan time, uninstalled before the checks: the same 127, with the candidate untouched
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "swarm-start-tool").write_text("#!/bin/sh\nexit 0\n")
        (tools / "swarm-start-tool").chmod(0o755)
        env = {**NO_GIT_ENV, "PATH": str(tools) + os.pathsep + os.environ.get("PATH", "")}
        board, post, _ = team(proj, "Detached")
        self.gate = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        commands = ["bash run.sh", "./tool.sh", "swarm-start-tool"]  # dash exits 2 for a missing script, bash 127
        said = run(*self.gate, "prepare", "shared", *(arg for c in commands for arg in ("--check", c)), "--when-ready", env=env)
        self.assertEqual(said.count("START CHECK passes"), 3, said)
        # the worker deletes one script and takes the other's executable bit; the tool goes from PATH
        (proj / "run.sh").unlink()
        (proj / "tool.sh").chmod(0o644)
        (tools / "swarm-start-tool").unlink()
        run(*post, "ready", "w", text="done")
        cand = json.loads((board / "verification.json").read_text())["candidate"]
        done = self._checks(cand, self._queue(board), env)
        self.assertEqual(done.returncode, 0, done.stderr)
        results = self._check(board)["results"]
        self.assertEqual([r["exit"] for r in results], [127, 126, 127], results)
        self.assertEqual(results[0]["reason"], "exit", "a script the candidate deleted is the work's failure")
        self.assertEqual(results[1]["reason"], "exit", "an executable bit the candidate took is the work's failure")
        self.assertEqual(results[2]["reason"], "cannot-run", "a tool gone from PATH is the environment's")
        self.assertEqual(self._check(board)["state"], "infrastructure", "what cannot run still decides first")

    def test_a_command_whose_cause_git_cannot_establish_stays_cannot_run(self):

        candidate = {"mode": "shared", "path": str(self.root)}
        for failure in (OSError("git could not start"), ValueError("git could not read the folder")):
            with self.subTest(failure=type(failure).__name__):
                log = self.root / "tool.log"
                log.write_text("sh: ./tool.sh: not found\n")
                results = [{"command": "./tool.sh", "reason": "cannot-run", "log": str(log)},
                           {"command": "bash run.sh", "reason": "cannot-run", "log": None}]
                with mock.patch.object(verify, "git", side_effect=failure), \
                        contextlib.redirect_stderr(io.StringIO()) as said:
                    verify.removed_by_change(results, {"./tool.sh", "bash run.sh"}, candidate)
                self.assertEqual(results[0]["reason"], "cannot-run", "an unknown cause stays infrastructure")
                self.assertEqual(results[1]["reason"], "cannot-run", "one command's failure decides nothing of another's")
                self.assertIn("note: whether the candidate took away what './tool.sh' runs is unknown", log.read_text(),
                              "the note goes to the log the post names")
                self.assertIn("'bash run.sh' runs is unknown", said.getvalue(), "with no log the note goes to stderr")

    def test_a_runner_named_by_a_path_with_no_file_is_the_file_it_runs(self):
        vectors = {"./node": ("./node", True), "tools/python3 --version": ("tools/python3", True),
                   "node script.js": ("script.js", False), "/usr/bin/python3 tools/x.py": ("tools/x.py", False),
                   ".venv/bin/python3 tools/x.py": ("tools/x.py", False), "node": None, "python3 -m pytest": None}
        for command, expected in vectors.items():
            self.assertEqual(verify.invoked_file(command), expected, command)

    def test_a_tree_git_cannot_read_is_noted_and_an_empty_lookup_is_not(self):
        proj = self.root / "tree"
        proj.mkdir()
        engine.repository(proj)
        head = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True,
                              env=NO_GIT_ENV).stdout.strip()
        for base, noted in ((head, False), ("0" * 40, True)):
            log = self.root / "tree.log"
            log.write_text("sh: ./tool.sh: not found\n")
            results = [{"command": "./tool.sh", "reason": "cannot-run", "log": str(log)}]
            verify.removed_by_change(results, {"./tool.sh"}, {"mode": "shared", "path": str(proj), "base": base})
            self.assertEqual(results[0]["reason"], "cannot-run", "nothing tracked was taken away at %s" % base)
            self.assertEqual("is unknown" in log.read_text(), noted,
                             "only a lookup Git failed is noted (base %s): %s" % (base, log.read_text()))

    def test_a_token_changed_while_the_checks_run_writes_nothing(self):
        board, cand = self._run("true")
        swap = ("import json, sys; p = sys.argv[1]; r = json.load(open(p)); r['check']['token'] = 'other'; "
                "open(p, 'w').write(json.dumps(r))")
        command = "%s -c %s %s" % (shlex.quote(sys.executable), shlex.quote(swap), shlex.quote(str(board / "verification.json")))
        cand = json.loads(run(*self.gate, "prepare", "shared", "--check", command))["candidate"]
        done = self._checks(cand, self._queue(board))
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("stale: ", done.stderr)
        check = self._check(board)
        self.assertEqual((check["token"], check["state"], check["results"], check["finished"]), ("other", "running", [], None))
        self.assertFalse((board / ".checks-running.json").exists())

    def test_a_terminated_run_records_nothing_and_leaves_no_process(self):
        board, cand = self._run("sleep 30")
        token = self._queue(board)
        running = board / ".checks-running.json"
        process = subprocess.Popen([*self.gate, "checks", cand, "--token=" + token], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
        mark = {}
        try:
            deadline = time.monotonic() + 20
            while not mark.get("check_pgid") and time.monotonic() < deadline:
                time.sleep(0.05)
                with contextlib.suppress(OSError, ValueError):
                    mark = json.loads(running.read_text())
            self.assertEqual((mark.get("token"), mark.get("candidate"), mark.get("pid"), mark.get("pgid")),
                             (token, cand, process.pid, process.pid), mark)
            os.killpg(mark["check_pgid"], 0)  # the check runs, in a group of its own
            self.assertNotEqual(mark["check_pgid"], process.pid)
            self.assertEqual(self._check(board)["state"], "running")
            process.send_signal(signal.SIGTERM)
            self.assertEqual(process.wait(20), 128 + signal.SIGTERM)
            with self.assertRaises((ProcessLookupError, PermissionError)):  # the check went with it
                os.killpg(mark["check_pgid"], 0)
        finally:
            for group in {process.pid, mark.get("check_pgid")} - {None}:
                with contextlib.suppress(OSError):
                    os.killpg(group, signal.SIGKILL)
            process.wait(20)
        self.assertEqual(self._check(board)["state"], "running")  # the process that sent the signal records it
        self.assertFalse(running.exists())

    def test_test_is_refused_on_a_candidate_whose_checks_run_detached(self):
        board, cand = self._run("true")
        self._queue(board)
        refused = subprocess.run([*self.gate, "test", cand, "v"], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("checks run detached (state queued)", refused.stderr)
        self.assertEqual(self._check(board)["state"], "queued")

    def test_accept_needs_green_checks_and_a_pass(self):
        board, cand = self._run("true")
        self._queue(board, state="code-failure")
        refused = subprocess.run([*self.gate, "accept", cand], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("checks are code-failure, not green", refused.stderr)
        self._queue(board, state="green")
        refused = subprocess.run([*self.gate, "accept", cand], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("no passing verification for this candidate", refused.stderr)

    # What a golden test does: a folder of images nobody asked for, and a red exit.
    WRITES = "mkdir -p golden/failures && echo a > golden/failures/a.png && echo b > golden/failures/b.png"
    # The same in a folder nothing can be moved out of: the files stay and are set aside.
    STUCK = WRITES + " && chmod 555 golden/failures"

    def _ended(self, *checks, name="proj", **kwargs):
        """The checks of a new candidate run by the board's waiter: (board, candidate, its check, the post on it)."""
        board, cand = self._run(*checks, name=name, **kwargs)
        self._queue(board)
        run(sys.executable, SCRIPTS / "board.py", board, "checks", "--owed")
        posts = [json.loads(line) for line in (board / "board.jsonl").read_text().splitlines()]
        return board, cand, self._check(board), next((post["text"] for post in posts if post.get("check")), "")

    @staticmethod
    def _step(board, actor="w"):
        """A check command that logs a step of ACTOR's while it runs, as the hooks' `account` does."""
        line = json.dumps({"time": "2026-12-23T10:00:00+0000", "kind": "step", "actor": actor})
        return "echo '%s' >> %s" % (line, shlex.quote(str(board / "events.jsonl")))

    def _with_step(self, name, command, actor="w"):
        """`_ended` of COMMAND, beside which ACTOR logs a step: the run's folder is known only once it is made."""
        script = self.root / (name + ".sh")
        board, cand = self._run("sh " + shlex.quote(str(script)), name=name)
        script.write_text(self._step(board, actor) + "\n" + command + "\n")
        self._queue(board)
        run(sys.executable, SCRIPTS / "board.py", board, "checks", "--owed")
        return board, self._check(board)

    def _accept_and_commit(self, board, cand):
        """@v passes CAND, whose checks are green, and it lands: the files of the commit, and what `accept` printed."""
        record = json.loads((board / "verification.json").read_text())
        run(sys.executable, SCRIPTS / "board.py", board, "verdict", "v", text=passing("VERIFIED %s %s" % (cand, record["digest"])))
        told = run(*self.gate, "accept", cand)
        run(*self.gate, "commit", cand, "-m", "land")
        return engine.git_in(self.proj)("ls-files").split(), told

    def test_new_files_the_checks_wrote_are_moved_out_of_the_checkout(self):
        """Seen live: three candidates each left eight golden images in the checkout, and no member may delete one."""
        for ends, state, ran in (("", "green", 1), ("; exit 1", "code-failure", 2)):  # the engine runs the red one again
            with self.subTest(state):
                board, cand = self._run("true", name="moved-" + state)
                (self.proj / "mine.txt").write_text("the work, untracked\n")
                command = self.WRITES + ends
                cand = json.loads(run(*self.gate, "prepare", "shared", "--check", command))["candidate"]
                self._queue(board)
                run(sys.executable, SCRIPTS / "board.py", board, "checks", "--owed")
                check, into = self._check(board), board / "check-output" / ("%s-attempt%02d-from-checkout" % (cand, ran))
                wrote = ["golden/failures/a.png", "golden/failures/b.png"]
                self.assertEqual(check["state"], state, check)
                self.assertEqual(check["moved"], {"paths": wrote, "count": 2, "into": str(into)})
                self.assertNotIn("output", check)
                self.assertEqual([(into / name).read_text() for name in wrote], ["a\n", "b\n"], "nothing is lost")
                self.assertEqual(verify.untracked_sources(self.proj), {b"mine.txt"})
                self.assertFalse(any((self.proj / name).exists() for name in wrote))
                self.assertEqual(verify.read_leftovers(self.proj, board)["output"], {})
                said = (board / "board.jsonl").read_text()
                self.assertIn("new files in the checkout (2): %s. They are no part of the candidate, and were removed" % ", ".join(wrote), said)
                self.assertNotIn("new files here", said)

    def test_only_a_file_the_checks_made_is_moved(self):
        """One there before, one tracked by now and one changed since it was read stay where they are."""
        board, cand = self._run("true")
        candidate = verify.candidate_for(board, self.proj, cand)
        names = ["changed.txt", "made.txt", "recorded.txt", "tracked.txt"]
        for name in names:
            (self.proj / name).write_text(name)
        output = {name: verify.output_entry(self.proj / name, verify.LeftBudget()) for name in names}
        (self.proj / "changed.txt").write_text("a member's, since")
        engine.git_in(self.proj)("add", "tracked.txt")
        start = verify.tree_start(board, self.proj, candidate, board / "verification.json")
        self.assertEqual(start.recorded, set())
        into = board / "into"
        self.assertEqual(verify.clear_output(board, self.proj, output, start._replace(recorded=None), into), [],
                         "a record nobody can read says nothing of what was there")
        self.assertEqual(verify.clear_output(board, self.proj, output, start._replace(recorded={"recorded.txt"}), into), ["made.txt"])
        self.assertEqual([name for name in names if (self.proj / name).exists()], ["changed.txt", "recorded.txt", "tracked.txt"])

    def test_new_files_move_to_a_run_folder_on_another_volume(self):
        board, cand = self._run("true")
        (self.proj / "made.txt").write_text("made\n")
        output = {"made.txt": verify.output_entry(self.proj / "made.txt", verify.LeftBudget())}
        start = verify.tree_start(board, self.proj, verify.candidate_for(board, self.proj, cand), board / "verification.json")
        with mock.patch.object(os, "rename", side_effect=OSError(errno.EXDEV, "Invalid cross-device link")):
            self.assertEqual(verify.clear_output(board, self.proj, output, start, board / "into"), ["made.txt"])
        self.assertEqual((board / "into" / "made.txt").read_text(), "made\n")
        self.assertFalse((self.proj / "made.txt").exists())

    def test_checks_of_a_candidate_whose_record_is_gone_are_stale(self):
        board, cand = self._run("true")
        (board / "verification.json").unlink()
        with self.assertRaises(verify.Stale):
            verify.checks_in(board, self.proj, cand, "token", "queued")

    def test_output_set_aside_before_the_checks_is_never_moved(self):
        board, _, check, _ = self._ended(self.STUCK)
        self.assertEqual(check["output"]["count"], 2, check)
        (self.proj / "golden" / "failures").chmod(0o755)  # it could be moved now, but it was there before this run
        run(*self.gate, "prepare", "shared", "--check", self.WRITES)
        self._queue(board)
        run(sys.executable, SCRIPTS / "board.py", board, "checks", "--owed")
        check = self._check(board)
        self.assertEqual((check["state"], check["output"]["count"], check.get("moved")), ("green", 2, None), check)
        self.assertTrue((self.proj / "golden" / "failures" / "a.png").is_file())

    def test_a_check_whose_files_were_moved_out_runs_again_in_a_rerun(self):
        """The rerun of what failed may need them, and the checkout no longer holds them."""
        board, _ = self._run("echo made > gen.txt", "test -f gen.txt && exit 1")
        self._queue(board)
        table = json.loads((board / "verification.json").read_text())
        with contextlib.redirect_stdout(io.StringIO()):
            verify.detached_checks(board, self.proj, table["candidate"], table["check"]["token"])
        table = json.loads((board / "verification.json").read_text())
        self.assertEqual((table["check"]["state"], table["check"]["moved"]["paths"]), ("code-failure", ["gen.txt"]))
        from board.waiters import new_check
        self.assertNotIn("kept", new_check(table, tries=2, reason="rerun"))

    def test_new_files_the_checks_wrote_that_cannot_be_moved_keep_the_verdict_and_stay_out_of_the_commit(self):
        board, cand, check, said = self._ended(self.STUCK + "; exit 1", name="red")
        self.assertEqual((check["state"], check["reason"]), ("code-failure", "exit"), check)
        wrote = ["golden/failures/a.png", "golden/failures/b.png"]
        self.assertEqual(check["output"], {"paths": wrote, "count": 2})
        self.assertEqual(sorted(verify.read_leftovers(self.proj, board)["output"]), wrote)
        self.assertIn("The checks wrote new files here (2): %s. They were left out of the candidate" % ", ".join(wrote), said)

        board, cand = self._run(self.STUCK, name="green")
        (self.proj / "work.txt").write_text("the work\n")  # after the READY, before the candidate that holds it
        cand = json.loads(run(*self.gate, "prepare", "shared", "--check", self.STUCK))["candidate"]
        digest = json.loads((board / "verification.json").read_text())["digest"]
        self.assertEqual(self._checks(cand, self._queue(board)).returncode, 0)
        self.assertEqual(self._check(board)["state"], "green")
        # the next candidate is the same files, and its checks may write the same output anew
        again = json.loads(run(*self.gate, "prepare", "shared", "--check", self.STUCK + "; true"))
        self.assertEqual((again["digest"], again["changed_files"]), (digest, []))
        self.assertEqual(self._checks(again["candidate"], self._queue(board)).returncode, 0)
        self.assertEqual((self._check(board)["state"], self._check(board)["output"]["count"]), ("green", 2))
        landed, told = self._accept_and_commit(board, again["candidate"])
        self.assertIn("Commit with: ", told)
        self.assertEqual(landed, ["file.txt", "work.txt"])
        self.assertTrue((self.proj / wrote[0]).is_file(), "the files stay where the checks left them")

    def test_check_output_somebody_touches_is_source_again(self):
        board, cand, check, _ = self._ended(self.STUCK)
        self.assertEqual(check["state"], "green")
        output = self.proj / "golden" / "failures" / "a.png"
        held = output.read_bytes()
        output.parent.chmod(0o755)
        output.unlink()
        output.write_bytes(held)  # the same bytes, a file of somebody's own
        os.utime(output, ns=(1, 1))
        self.assertEqual(verify.untracked_sources(self.proj), {b"golden/failures/a.png"})
        with self.assertRaisesRegex(ValueError, "source files changed"):
            verify.check_inputs(board, verify.candidate_for(board, self.proj, cand))
        # and one that is staged is the work, as it stands
        engine.git_in(self.proj)("add", "golden/failures/b.png")
        self.assertIn("golden/failures/b.png", [os.fsdecode(name) for name in verify.pending_changes(self.proj)])

    def test_new_files_stay_dirty_while_a_writer_may_have_written_them(self):
        board, check = self._with_step("stepped", self.WRITES)
        self.assertEqual((check["state"], check["reason"]), ("infrastructure", "dirty"), check)
        self.assertIn("@w may have written there", check["changed"]["why"])
        self.assertEqual(verify.read_leftovers(self.proj, board)["output"], {})
        # one that only reads wrote nothing
        _, check = self._with_step("read", self.WRITES, actor="v")
        self.assertEqual(check["state"], "green", check)
        # a step is logged before its tools run: one woken after its READY may be in the middle of them
        board, cand = self._run(self.WRITES, name="woken")
        post = [sys.executable, SCRIPTS / "board.py", board]
        run(*post, "member", "w", "id=a1b2c3d4e5f60718a")
        run(*post, "post", "coordinator", "--no-ask", text="@w look at this too")
        self._checks(cand, self._queue(board))
        self.assertEqual(self._check(board)["reason"], "dirty", self._check(board))

    def test_a_writer_whose_turn_ended_before_the_files_appeared_wrote_none_of_them(self):
        """A READY queues the checks inside the worker's own turn, so its closing step falls inside their window."""
        over = " ".join(shlex.quote(str(part)) for part in (sys.executable, SCRIPTS / "board.py", "%s", "rearm"))
        for name, middle, state, why in (
                ("ended", [over + " 900 id-w", "sleep 0.1", self.WRITES], "green", None),
                ("after", [self.WRITES, "sleep 0.1", over + " 900 id-w"], "infrastructure", "before a writer's last turn had ended"),
                # a file's mtime is any tool's to set: its ctime tells
                ("dated", [self.WRITES, "touch -t 203001010000 golden/failures/*", "sleep 0.1", over + " 900 id-w"],
                 "infrastructure", "before a writer's last turn had ended"),
                ("open", [self.WRITES], "infrastructure", "@w may have written there"),
                ("retried", [over + " 0 id-w", "sleep 0.1", self.WRITES], "infrastructure", "@w may have written there"),
                ("another", [over + " 900 id-v", "sleep 0.1", self.WRITES], "infrastructure", "@w may have written there")):
            with self.subTest(name):
                script = self.root / (name + ".sh")
                board, _ = self._run("sh " + shlex.quote(str(script)), name=name)
                post = [sys.executable, SCRIPTS / "board.py", board]
                run(*post, "member", "w", "id=id-w")
                run(*post, "member", "v", "id=id-v")
                lines = [line.replace("%s", str(board)) for line in middle]
                script.write_text("\n".join([self._step(board), *lines]) + "\n")
                self._queue(board)
                # by the waiter, whose lock tells the board command in the check that its run is no abandoned one
                run(*post, "checks", "--owed")
                check = self._check(board)
                self.assertEqual(check["state"], state, check)
                if why:
                    self.assertEqual(check["reason"], "dirty", check)
                    self.assertIn(why, check["changed"]["why"])
        # one still at work from before the checks started may write while they run, with no step of its own in between
        board, cand = self._run(self.WRITES, name="early")
        verify.event(board, "step", actor="w")
        self._checks(cand, self._queue(board))
        self.assertEqual(self._check(board)["reason"], "dirty", self._check(board))

    def _scripted(self, name, *lines):
        """A run whose one check is a script of LINES, with BOARD in them its board command, RUNDIR its
        folder and STEP a step of @w's (`_step`), queued: (board, the board command as arguments)."""
        script = self.root / (name + ".sh")
        board, _ = self._run("sh " + shlex.quote(str(script)), name=name)
        post = [sys.executable, SCRIPTS / "board.py", board]
        run(*post, "member", "w", "id=id-w")
        command = " ".join(shlex.quote(str(part)) for part in post)
        script.write_text("\n".join(line.replace("BOARD", command).replace("RUNDIR", shlex.quote(str(board)))
                                    .replace("STEP", self._step(board)) for line in lines) + "\n")
        self._queue(board)
        return board, post

    def _held_run(self, *lines):
        """A run in a folder that is no repository and holds app and libs/core, whose one check is a script of LINES
        (`_scripted`'s words), @w's work in app: (board, the board command, `git` in app)."""
        self.proj = self.root / "held"
        for folder in ("app", "libs/core"):
            (self.proj / folder).mkdir(parents=True)
            engine.repository(self.proj / folder)
        board, post, self.gate = team(self.proj, "Held")
        run(*post, "member", "w", "id=id-w")
        script = self.root / "held.sh"
        command = " ".join(shlex.quote(str(part)) for part in post)
        script.write_text("\n".join(line.replace("BOARD", command).replace("STEP", self._step(board)) for line in lines) + "\n")
        (self.proj / "app" / "file.txt").write_text("the work\n")
        run(*post, "ready", "w", text="done")
        run(*self.gate, "prepare", "shared", "--check", "sh " + shlex.quote(str(script)))
        self._queue(board)
        run(*post, "checks", "--owed")
        return board, post, engine.git_in(self.proj / "app")

    HELD_WRITES = ("mkdir -p app/out libs/core/out out", "echo a > app/out/shot.png", "echo b > libs/core/out/log.txt",
                   "echo c > out/report.xml")

    def test_what_checks_write_in_a_folder_of_repositories_is_set_aside_in_each(self):
        """Such a file ended the checks `dirty`, and the candidate prepared anew took it as the work and committed it."""
        board, _, app = self._held_run("STEP", "BOARD rearm 900 id-w", "sleep 0.1", *self.HELD_WRITES,
                                       "chmod 555 app/out libs/core/out out")
        wrote = ["app/out/shot.png", "libs/core/out/log.txt", "out/report.xml"]
        check = self._check(board)
        assert check["state"] == "green", check
        assert check["output"] == {"paths": wrote, "count": 3}, check
        digest = json.loads((board / "verification.json").read_text())["digest"]
        again = json.loads(run(*self.gate, "prepare", "shared", "--check", "sh " + shlex.quote(str(self.root / "held.sh")) + "; true"))
        assert again["digest"] == digest, again
        self._queue(board)
        run(sys.executable, SCRIPTS / "board.py", board, "checks", "--owed")  # they may write the same output anew
        assert self._check(board)["state"] == "green", self._check(board)
        assert self._check(board)["output"]["count"] == 3, self._check(board)
        cand = again["candidate"]
        run(sys.executable, SCRIPTS / "board.py", board, "verdict", "v", text=passing("VERIFIED %s %s" % (cand, digest)))
        told = run(*self.gate, "accept", cand)
        assert told.count("Commit with:") == 1, told  # libs/core holds a check's output and no work
        assert "--in=app" in told, told
        assert "report.xml" not in told, told
        assert "COMMITTED" in run(*self.gate, "commit", cand, "--in=app", "-m", "land")
        assert app("ls-files").split() == ["file.txt"]
        assert (self.proj / "app" / "out" / "shot.png").is_file()

    def test_what_checks_write_in_a_folder_of_repositories_is_moved_out_of_each(self):
        board, _, app = self._held_run("STEP", "BOARD rearm 900 id-w", "sleep 0.1", *self.HELD_WRITES)
        wrote = ["app/out/shot.png", "libs/core/out/log.txt", "out/report.xml"]
        check = self._check(board)
        assert (check["state"], check["moved"]["paths"]) == ("green", wrote), check
        assert all((Path(check["moved"]["into"]) / name).is_file() for name in wrote)
        assert not any((self.proj / name).exists() for name in wrote)
        assert app("status", "--porcelain") == "M file.txt", app("status", "--porcelain")

    def test_a_writers_file_in_a_folder_of_repositories_is_never_check_output(self):
        for name in ("app/new.py", "libs/core/new.py", "new.py"):
            with self.subTest(name):
                self.root = self._folder()
                board, _, _ = self._held_run("STEP", "echo work > " + name, "BOARD rearm 900 id-w", "sleep 0.1", "touch " + name)
                check = self._check(board)
                assert check["reason"] == "dirty", check
                assert "before a writer's last turn had ended" in check["changed"]["why"], check
                assert name in check["changed"]["paths"], check

    def test_output_in_a_held_repository_is_recorded_under_its_own_lock(self):
        """A run in that repository itself reads and writes the same record."""
        board, post, _ = self._held_run("true")
        run(*self.gate, "prepare", "shared", "--check", "echo a > app/shot.png")
        self._queue(board)
        with verify.verification_lock(self.proj / "app" / ".git"):
            run(*post, "checks", "--owed")
        check = self._check(board)
        assert check["reason"] == "dirty", check
        assert "another verification action is already running" in check["changed"]["why"], check

    def _set_aside(self, board):
        return sorted(verify.read_leftovers(self.proj, board)["output"])

    def _left_alone(self, board):
        """Whether no file of a check's was taken for output: none set aside, and none moved."""
        return not self._set_aside(board) and "moved" not in self._check(board)

    def test_a_writers_file_a_check_touches_or_rewrites_is_never_check_output(self):
        for name, later in (("touch", "touch new.py"), ("chmod", "chmod 755 new.py"),
                            ("rewritten", "cp new.py n.tmp && mv n.tmp new.py")):
            with self.subTest(name):
                board, post = self._scripted(name, "STEP", "echo work > new.py", "BOARD rearm 900 id-w", "sleep 0.1", later)
                run(*post, "checks", "--owed")
                check = self._check(board)
                self.assertEqual((check["state"], check["reason"]), ("infrastructure", "dirty"), check)
                self.assertIn("before a writer's last turn had ended", check["changed"]["why"])
                self.assertTrue(self._left_alone(board))

    def test_output_of_an_earlier_candidate_written_anew_after_a_writers_turn_is_output_again(self):
        board, post = self._scripted("anew", "STEP", "BOARD rearm 900 id-w", "sleep 0.1", self.STUCK)
        for again in (False, True):
            with self.subTest(again=again):
                if again:
                    run(*self.gate, "prepare", "shared", "--check", "sh " + shlex.quote(str(self.root / "anew.sh")))
                    self._queue(board)
                run(*post, "checks", "--owed")
                self.assertEqual(self._check(board)["state"], "green", self._check(board))
                self.assertEqual(len(self._set_aside(board)), 2)

    def test_a_turns_end_whose_files_are_not_on_record_leaves_new_files_source(self):
        board, post = self._scripted("unlisted", "STEP", "BOARD rearm 900 id-w", "rm RUNDIR/.turn-files.json", self.WRITES)
        run(*post, "checks", "--owed")
        self.assertIn("is not on record", self._check(board)["changed"]["why"])
        self.assertTrue(self._left_alone(board))

    def test_a_writer_retired_while_the_checks_run_may_have_written_there(self):
        board, post = self._scripted("retired", "echo work > new.py", "BOARD member w killed=1")
        verify.event(board, "step", actor="w")
        run(*post, "checks", "--owed")
        self.assertIn("new.py was there before a writer's last turn had ended", self._check(board)["changed"]["why"])
        self.assertTrue(self._left_alone(board))

    def test_what_the_checks_write_after_a_writer_is_retired_is_their_output(self):
        """A writer killed or replaced in the middle of a turn never logs that turn's end: each later file read as its own."""
        for name, *retire in (("dropped", "BOARD member w killed=1"), ("replaced", "BOARD replace w w2"),
                              ("again", "BOARD rearm 900 id-w", "STEP", "BOARD member w killed=1")):  # its second turn is open
            with self.subTest(name):
                board, post = self._scripted(name, "STEP", *retire, "sleep 0.1", "echo built > junk.txt")
                run(*post, "checks", "--owed")
                check = self._check(board)
                # superseded and never dirty: its writer is gone, and the next candidate finds a clean checkout
                self.assertEqual((check["reason"], (check.get("moved") or {}).get("paths")), ("superseded", ["junk.txt"]), check)
                self.assertFalse((self.proj / "junk.txt").exists())
                ends = [e for e in map(json.loads, filter(None, (board / "events.jsonl").read_text().splitlines())) if e["kind"] == "turn-over"]
                self.assertEqual([e["member"] for e in ends], ["w"] * (2 if name == "again" else 1), "one end for each turn")

    def test_retiring_a_writer_at_rest_ends_no_turn_of_its(self):
        """Its last turn's end stands: a later one would make what the checks wrote until then read as its own."""
        board, post = self._scripted("rested", "STEP", "BOARD rearm 900 id-w", "sleep 0.1", "echo built > junk.txt",
                                     "BOARD member w killed=1")
        run(*post, "checks", "--owed")
        self.assertEqual(self._check(board)["moved"]["paths"], ["junk.txt"], self._check(board))

    def test_a_writer_retired_before_the_checks_started_wrote_none_of_it(self):
        board, _ = self._run(self.WRITES, name="before")
        post = [sys.executable, SCRIPTS / "board.py", board]
        run(*post, "member", "x", "role=worker", "id=id-x")
        verify.event(board, "step", actor="x")
        run(*post, "member", "x", "killed=1")
        self._queue(board)  # last: a retirement starts a waiter for checks already queued
        run(*post, "checks", "--owed")
        self.assertEqual(self._check(board)["state"], "green", self._check(board))

    def test_another_runs_writer_in_the_checkout_may_have_written_there(self):
        def at_work(other, log):
            verify.event(other, "step", actor="z")

        def ended_since(other, log):
            verify.event(other, "step", actor="z")
            verify.event(other, "turn-over", member="z", at_ns=time.time_ns() + 3600 * 10**9)

        def at_rest(other, log):
            at_work(other, log)
            verify.event(other, "turn-over", member="z", at_ns=time.time_ns())
            run(sys.executable, SCRIPTS / "board.py", other, "ready", "z", text="done")

        def isolated(other, log):
            at_work(other, log)
            run(sys.executable, SCRIPTS / "board.py", other, "member", "z", "isolated=1")

        def closed(other, log):
            at_work(other, log)
            state = json.loads((other / "members.json").read_text())
            (other / "members.json").write_text(json.dumps({**state, "closed": True}))
            time.sleep(0.05)  # the file system's clock is a coarse one

        def quiet(other, log):
            at_work(other, log)
            os.utime(log, (1, 1))
        for happens, state in ((at_work, "infrastructure"), (ended_since, "infrastructure"), (at_rest, "green"),
                               (isolated, "green"), (closed, "green"), (quiet, "green")):
            with self.subTest(happens.__name__):
                board, post = self._scripted(happens.__name__, self.WRITES)
                other = Path(run(sys.executable, SCRIPTS / "board.py", board.parent / "other", "init", "Other").strip())
                run(sys.executable, SCRIPTS / "board.py", other, "member", "z", "id=id-z")
                happens(other, other / "events.jsonl")
                run(*post, "checks", "--owed")
                check = self._check(board)
                self.assertEqual(check["state"], state, check)
                self.assertEqual(self._left_alone(board), state != "green")
                if state != "green":
                    self.assertIn("of the run " + other.name, check["changed"]["why"])

    def test_one_candidates_output_leaves_the_next_its_whole_allowance(self):
        with mock.patch.object(verify, "LEFT_DIGEST_BYTES", 100):
            board, _ = self._run("true", name="allowance")
            for name in ("a.bin", "b.bin"):
                (self.proj / name).write_bytes(b"x" * 60)
                entry = verify.output_entry(self.proj / name, verify.LeftBudget())
                self.assertIn(name, verify.record_output(board, self.proj, {"candidate": name}, {name: entry}))
            self.assertEqual(verify.untracked_sources(self.proj), set())

    def test_new_files_stay_dirty_when_the_log_cannot_tell(self):
        for name, command, why in (("gone", "rm %s", "does not say when the checks started"), ("cut", "echo '{\"kind\": \"st' >> %s", "cannot be read")):
            with self.subTest(name):
                script = self.root / (name + ".sh")
                board, cand = self._run("sh " + shlex.quote(str(script)), name=name)
                script.write_text(command % shlex.quote(str(board / "events.jsonl")) + "\n" + self.WRITES + "\n")
                self._checks(cand, self._queue(board))
                check = self._check(board)
                self.assertEqual((check["state"], check["reason"]), ("infrastructure", "dirty"), check)
                self.assertIn(why, check["changed"]["why"])

    def test_a_file_older_than_the_checks_is_not_their_output(self):
        exclude = "sed -i.bak '/hidden/d' .git/info/exclude"
        board, cand = self._run(exclude, name="proj")
        with (self.proj / ".git" / "info" / "exclude").open("a") as file:
            file.write("\nhidden.txt\n")
        (self.proj / "hidden.txt").write_text("a member's, ignored until now\n")
        self._checks(cand, self._queue(board))
        check = self._check(board)
        self.assertEqual(check["reason"], "dirty", check)
        self.assertIn("hidden.txt is older than the checks", check["changed"]["why"])

    def test_the_dirty_note_names_what_differs(self):
        # a tracked file the checks changed is no output of theirs, whatever else they wrote
        board, _, check, said = self._ended("echo v2 > file.txt; " + self.WRITES)
        self.assertEqual((check["state"], check["reason"]), ("infrastructure", "dirty"), check)
        self.assertEqual(verify.read_leftovers(self.proj, board)["output"], {})
        self.assertIn("Differs from the candidate as prepared (3): file.txt, golden/failures/a.png, golden/failures/b.png", said)
        # capped, with the total; and named for checks that found the files changed before they began
        _, cand = self._run("true", name="many")
        for number in range(30):
            (self.proj / ("n%02d.txt" % number)).write_text("x")
        board = Path(self.gate[2])
        self._queue(board)
        run(sys.executable, SCRIPTS / "board.py", board, "checks", "--owed")
        said = (board / "board.jsonl").read_text()
        self.assertIn("as prepared (30): n00.txt, ", said)
        self.assertIn("n19.txt and 10 more", said)

    def test_detached_checks_refuse_dirty_sources_before_starting(self):
        board, cand = self._run("touch should_not_run.txt; exit 1")
        token = self._queue(board)
        proj = self.root / "proj"
        (proj / "file.txt").write_text("edited before checks\n", encoding="utf-8")
        done = self._checks(cand, token)
        self.assertEqual(done.returncode, 0, done.stderr)
        check = self._check(board)
        self.assertEqual((check["state"], check["reason"], check["results"]), ("infrastructure", "dirty", []))
        self.assertFalse((proj / "should_not_run.txt").exists())

    def test_detached_checks_record_dirty_when_post_run_dirty_check_raises(self):
        for label, exc in (("oserror", OSError("gone")), ("valueerror", ValueError("missing"))):
            with self.subTest(label=label):
                board, cand = self._run("true", name=f"proj-{label}")
                token = self._queue(board)
                with mock.patch.object(verify, "dirty", side_effect=[False, exc]):
                    rc = verify.detached_checks(board, self.proj, cand, token)
                self.assertEqual(rc, 0)
                check = self._check(board)
                self.assertEqual(check["state"], "infrastructure")
                self.assertEqual(check["reason"], "dirty")

    def test_detached_checks_track_check_pgid_during_baseline_replay(self):
        board, cand = self._run("exit 1")
        proj = self.root / "proj"
        candidate = verify.candidate_for(board, proj, cand)
        head = subprocess.check_output(["git", "-C", str(proj), "rev-parse", "HEAD"], text=True).strip()
        candidate["baseline"] = True
        candidate["worktree"] = str(proj)
        candidate["base"] = head
        candidate["commit"] = head
        log = board / "fail.log"
        log.write_text("failed\n", encoding="utf-8")
        seen = []
        with tempfile.TemporaryDirectory(dir=board) as out_dir:
            verify.same_on_base(board, proj, candidate, [("echo base-replay && exit 1", 1, log)],
                                30, time.monotonic() + 30, Path(out_dir), on_start=seen.append)
        self.assertEqual(len(seen), 2)
        self.assertIsNotNone(seen[0])
        self.assertIsNone(seen[1])


class GateChecks(Folders):
    """`verify.py … gate`: per-member compile/hygiene gates on isolated commits, lock-free while running."""

    def setUp(self):
        self.root = self._folder()

    def _probe(self, proj, board, record, leftovers=None, full=("build",)):
        """The probe `start_checks` hands `measure_start`, for a test that drives one check of the folder: the
        checkout's record of unresolved leftovers too, which `start_checks` reads there."""
        logs = board / "checks"
        logs.mkdir(exist_ok=True)
        return {"project": proj, "record": record, "logs": logs, "apart": [], "full": list(full), "output": str(logs),
                "gate_output": str(logs), "deadline": [None], "quick_absent": False, "run": board,
                "leftovers": {"left": {}, "pending": {}} if leftovers is None else leftovers}

    def _project(self, *gates, name="proj"):
        proj = self.root / name
        proj.mkdir()
        engine.repository(proj)
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "g", "init", "Gates")).resolve()
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w1")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w2")
        gate_args = [arg for g in gates for arg in ("--gate", g)]
        if gate_args:
            (board / "verification-plan.json").write_text(json.dumps(["isolated", "--check=true", *gate_args]))
        return proj, board

    @staticmethod
    def _commit(proj, filename, content):
        (proj / filename).write_text(content, encoding="utf-8")
        subprocess.run(["git", "-C", str(proj), "add", filename], check=True, capture_output=True, env=NO_GIT_ENV)
        subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m", filename], check=True, capture_output=True,
                       env=NO_GIT_ENV)
        return subprocess.check_output(["git", "-C", str(proj), "rev-parse", "HEAD"], text=True, env=NO_GIT_ENV).strip()

    @staticmethod
    def _queue_gate(board, member, commit, token=None):
        token = token or os.urandom(16).hex()
        state = json.loads((board / "members.json").read_text())
        state["members"][member]["gate"] = {
            "seq": 1, "commit": commit, "token": token, "state": "queued",
            "queued": time.time(), "started": None, "finished": None,
            "waited": None, "seconds": None, "reason": None, "results": []}
        (board / "members.json").write_text(json.dumps(state))
        return token

    @staticmethod
    def _gate_state(board, member):
        return json.loads((board / "members.json").read_text())["members"][member]["gate"]

    def test_split_gate_and_prepare_refusals(self):
        self.assertEqual(verify.split_gate("tsc --noEmit"), ("compile", "tsc --noEmit"))
        self.assertEqual(verify.split_gate("hygiene:ruff check ."), ("hygiene", "ruff check ."))
        self.assertEqual(verify.split_gate("pytest a.py::t"), ("compile", "pytest a.py::t"))
        for bad in ("compile:", "compile:  ", "unit:pytest", "integration:npm test"):
            with self.assertRaises(ValueError):
                verify.split_gate(bad)
        proj, board = self._project()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        for args in (
            ("prepare", "isolated", "--check", "true", "--gate", "tsc"),
            ("prepare", "shared", "--when-ready", "--check", "true", "--gate", "tsc"),
            ("prepare", "isolated", "--when-ready", "--check", "true", "--gate", "unit:pytest"),
        ):
            res = subprocess.run([*base, *args], capture_output=True, text=True)
            self.assertEqual(res.returncode, 1, (args, res.stdout, res.stderr))

    def test_plan_normalises_gates_same_plan_ignores_and_start_checks_run(self):
        proj, board = self._project()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        base_head = subprocess.check_output(["git", "-C", str(proj), "rev-parse", "HEAD"], text=True).strip()
        out = run(*base, "prepare", "isolated", "--when-ready", "--base", base_head, "--check", "true",
                  "--gate", "false", "--gate", "hygiene:true", "--gate", "hygiene:false")
        self.assertIn("START CHECK FAILS: `false`", out)
        self.assertIn("START CHECK passes: `true`", out)
        plan = json.loads((board / "verification-plan.json").read_text())
        self.assertEqual([x for x in plan if x.startswith("--gate=")], ["--gate=compile:false", "--gate=hygiene:true"])
        self.assertEqual(verify.plan_gates(plan), [("compile", "false"), ("hygiene", "true")])
        cand = {"mode": "isolated", "checks": ["true"], "classes": ["integration"],
                "no_checks": False, "onto": base_head, "allowed": [], "baseline": False}
        self.assertTrue(verify.same_plan(plan, cand))
        # Failing on the starting commit gives result reason failing-before in gate.
        commit = self._commit(proj, "a.py", "x = 1\n")
        token = self._queue_gate(board, "w1", commit)
        res = subprocess.run([*base, "gate", "w1", "--token=" + token], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        gate = self._gate_state(board, "w1")
        self.assertEqual(gate["state"], "code-failure")
        self.assertEqual(gate["results"][0]["reason"], "failing-before")

    def test_a_board_held_past_the_limit_loses_no_finished_gate(self):
        proj, board = self._project("true")
        token = self._queue_gate(board, "w1", self._commit(proj, "a.py", "x = 1\n"))
        with self._board_held_past_the_limit(board, "run_gate_commands"):
            self.assertEqual(verify.gate_action(board, proj.resolve(), "w1", token), 0)
        gate = self._gate_state(board, "w1")
        self.assertEqual((gate["state"], [one["exit"] for one in gate["results"]]), ("green", [0]))

    def test_a_gate_a_waiter_started_waits_for_the_board_past_the_limit(self):
        proj, board = self._project("true")
        token = self._queue_gate(board, "w1", self._commit(proj, "a.py", "x = 1\n"))
        with self._board_held_past_the_limit(board):
            self.assertEqual(verify.gate_action(board, proj.resolve(), "w1", token), 0)
        self.assertEqual(self._gate_state(board, "w1")["state"], "green")

    def test_gate_resolves_a_base_ref_to_its_commit(self):
        proj, board = self._project()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        out = run(*base, "prepare", "isolated", "--when-ready", "--base", "main", "--check", "true", "--gate", "false")
        self.assertIn("START CHECK FAILS: `false`", out)
        subprocess.run(["git", "-C", str(proj), "checkout", "-q", "-b", "work"], check=True, capture_output=True)
        commit = self._commit(proj, "a.py", "x = 1\n")
        token = self._queue_gate(board, "w1", commit)
        res = subprocess.run([*base, "gate", "w1", "--token=" + token], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._gate_state(board, "w1")["results"][0]["reason"], "failing-before")

    def test_gate_judges_against_the_start_its_commit_holds_when_the_checkout_moved(self):
        proj, board = self._project()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        out = run(*base, "prepare", "isolated", "--when-ready", "--check", "true", "--gate", "false")
        self.assertIn("START CHECK FAILS: `false`", out)
        git = ["git", "-C", str(proj)]
        subprocess.run([*git, "checkout", "-q", "-b", "work"], check=True, capture_output=True)
        commit = self._commit(proj, "a.py", "x = 1\n")  # the worker's, built on the measured start
        subprocess.run([*git, "checkout", "-q", "main"], check=True, capture_output=True)
        self._commit(proj, "b.py", "y = 1\n")  # the user's checkout moves on meanwhile
        token = self._queue_gate(board, "w1", commit)
        res = subprocess.run([*base, "gate", "w1", "--token=" + token], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._gate_state(board, "w1")["results"][0]["reason"], "failing-before")
        # A commit that does not hold the measured start is judged on its own.
        subprocess.run([*git, "checkout", "-q", "--orphan", "other"], check=True, capture_output=True)
        orphan = self._commit(proj, "c.py", "z = 1\n")
        token = self._queue_gate(board, "w2", orphan)
        res = subprocess.run([*base, "gate", "w2", "--token=" + token], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._gate_state(board, "w2")["results"][0]["reason"], "exit")

    def test_a_link_that_cannot_be_removed_is_named_not_swallowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, work = Path(tmp) / "p", Path(tmp) / "w"
            (project / "deps").mkdir(parents=True)
            work.mkdir()
            os.symlink(str(project / "deps"), str(work / "deps"))
            err = io.StringIO()
            with mock.patch.object(verify.os, "unlink", side_effect=PermissionError(13, "Permission denied")), \
                    contextlib.redirect_stderr(err):
                verify.remove_symlinks(work, ["deps"], project)  # still returns: the kept checkout is the consequence
            self.assertIn("could not be removed (Permission denied)", err.getvalue())
            self.assertTrue(os.path.islink(work / "deps"))

    def test_a_gates_checkout_gets_the_plans_symlinks(self):
        proj, board = self._project()
        self._commit(proj, ".gitignore", ".swarm\nnode_modules/\n")
        (proj / "node_modules").mkdir()
        (proj / "node_modules" / "ok").write_text("x\n")
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        out = run(*base, "prepare", "isolated", "--when-ready", "--check", "true", "--gate", "test -e node_modules/ok",
                  "--symlink", "node_modules")
        self.assertNotIn("START CHECK FAILS", out, "a gate the plan does not run fails nothing")
        # Not measured at the plan: it would run with the links into the user's folder (LINKED_GATE).
        measured = json.loads((board / "start-checks.json").read_text())["apart"]["test -e node_modules/ok"]
        self.assertEqual(measured.get("skipped"), verify.LINKED_GATE, measured)
        git = ["git", "-C", str(proj)]
        subprocess.run([*git, "checkout", "-q", "-b", "work"], check=True, capture_output=True)
        commit = self._commit(proj, "a.py", "x = 1\n")
        subprocess.run([*git, "checkout", "-q", "main"], check=True, capture_output=True)
        token = self._queue_gate(board, "w1", commit)
        res = subprocess.run([*base, "gate", "w1", "--token=" + token], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        # Green: the command found the folder, and the link is no file the commands left in the checkout.
        self.assertEqual(self._gate_state(board, "w1")["state"], "green", self._gate_state(board, "w1"))
        self.assertTrue((proj / "node_modules" / "ok").exists())

    def test_start_checkout_reads_a_link_a_command_replaced_as_an_edit(self):
        proj, board = self._project()
        head = self._commit(proj, ".gitignore", ".swarm\nnode_modules/\n")  # the link is untracked under this rule
        (proj / "node_modules").mkdir()
        logs = self.root / "logs"
        logs.mkdir()

        def measure(command, folder, root, links):
            return verify.start_check(folder, command, logs / ("%d.log" % len(list(logs.iterdir()))), str(logs), root, links)
        entries = verify.start_apart(board, proj, head, ["rm node_modules && echo mine > node_modules", "true"], measure,
                                     ("node_modules",))
        # The second command no longer runs on the start's content: the file the first left is an edit, no link.
        self.assertIn("already differs", entries["true"].get("skipped", ""), entries)
        # A link removed, or replaced by a folder the ignore rule hides, is listed by Git as no change at all.
        for first in ("rm node_modules", "rm node_modules && mkdir node_modules"):
            entries = verify.start_apart(board, proj, head, [first, "true"], measure, ("node_modules",))
            self.assertIn("node_modules is no longer the link", entries["true"].get("skipped", ""), (first, entries))
            self.assertNotIn("skipped", entries[first], entries)

    def test_gate_judges_against_the_start_when_the_base_ref_moved(self):
        proj, board = self._project()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        run(*base, "prepare", "isolated", "--when-ready", "--base", "main", "--check", "true", "--gate", "false")
        git = ["git", "-C", str(proj)]
        subprocess.run([*git, "checkout", "-q", "-b", "work"], check=True, capture_output=True)
        commit = self._commit(proj, "a.py", "x = 1\n")
        subprocess.run([*git, "checkout", "-q", "main"], check=True, capture_output=True)
        self._commit(proj, "b.py", "y = 1\n")  # `main`, the plan's --base, now names another commit
        token = self._queue_gate(board, "w1", commit)
        subprocess.run([*base, "gate", "w1", "--token=" + token], check=True, capture_output=True)
        self.assertEqual(self._gate_state(board, "w1")["results"][0]["reason"], "failing-before")

    def test_start_probe_runs_gate_commands_apart_from_the_users_checkout(self):
        proj, board = self._project()
        self._commit(proj, "tracked.txt", "kept\n")
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        refused = subprocess.run([*base, "prepare", "isolated", "--when-ready", "--check", "true",
                                  "--gate", "echo regenerated >> tracked.txt && false"], capture_output=True, text=True)
        self.assertIn("START CHECK FAILS", refused.stdout)
        # the gate's own checkout would end dirty on every READY: refused now, with the user's folder untouched
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("in a checkout of the starting commit", refused.stderr)
        self.assertEqual((proj / "tracked.txt").read_text(), "kept\n")
        status = subprocess.check_output(["git", "-C", str(proj), "status", "--porcelain"], text=True)
        self.assertNotIn("tracked.txt", status)
        worktrees = subprocess.check_output(["git", "-C", str(proj), "worktree", "list", "--porcelain"], text=True)
        self.assertEqual(worktrees.count("worktree "), 1, worktrees)
        self.assertFalse((board / ".baselines.json").exists())  # nothing left for prune
        self.assertEqual([p.name for p in board.iterdir() if p.name.startswith("baseline-")], [])
        # A quick check still runs in the project folder itself. One that writes there is no check to plan with: the
        # plan is refused, and what it wrote stays (the folder may have been edited meanwhile).
        run(*base, "prepare", "isolated", "--when-ready", "--quick-check", "echo here > quick.txt", "--check", "true", ok=False)
        self.assertTrue((proj / "quick.txt").exists())

    def test_a_gate_never_runs_through_the_symlink_links_at_the_plan(self):
        proj, board = self._project()
        self._commit(proj, ".gitignore", ".swarm\nnode_modules/\n")
        (proj / "node_modules").mkdir()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        touches = "touch node_modules/probe-created"
        said = run(*base, "prepare", "isolated", "--when-ready", "--check", "true", "--gate", touches,
                   "--symlink", "node_modules", env=NO_GIT_ENV)
        # Found in review: the probe wrote through the link, and neither Git nor `links_gone` saw it.
        self.assertEqual(os.listdir(proj / "node_modules"), [], "the gate's probe wrote into the user's folder")
        entry = json.loads((board / "start-checks.json").read_text())["apart"][touches]
        self.assertEqual(entry.get("skipped"), verify.LINKED_GATE, "skipped for its own reason: %s" % entry)
        self.assertNotIn("exit", entry, "nothing ran: %s" % entry)
        self.assertIn("START CHECK not run: `%s`: %s" % (touches, verify.LINKED_GATE), said, "the skip is said")
        self.assertTrue((board / "verification-plan.json").exists(), "the plan is recorded")
        # The control, at the same commit: without --symlink the gate is measured in the throwaway checkout, which
        # holds no node_modules, so it fails there; the skip above was no base the next plan read instead.
        said = run(*base, "prepare", "isolated", "--when-ready", "--check", "true", "--gate", touches, env=NO_GIT_ENV)
        entry = json.loads((board / "start-checks.json").read_text())["apart"][touches]
        self.assertEqual(entry.get("exit"), 1, "measured without the links: %s" % entry)
        self.assertIn("START CHECK FAILS: `%s`" % touches, said, "the measurement is said")
        self.assertEqual(os.listdir(proj / "node_modules"), [], "the control wrote into the user's folder")

    def test_a_gate_skipped_for_its_links_reads_no_start_measurement(self):
        proj, board = self._project()
        self._commit(proj, ".gitignore", ".swarm\nnode_modules/\n")
        (proj / "node_modules").mkdir()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        broken = "echo old defect; exit 3"
        run(*base, "prepare", "isolated", "--when-ready", "--quick-check", broken, "--check", "true", env=NO_GIT_ENV)
        record = json.loads((board / verify.START_FILE).read_text())
        contexts = verify.start_contexts({"mode": "isolated"})
        self.assertEqual(verify.start_entry(record, broken, contexts).get("exit"), 3, "measured as a quick check")
        # Made a gate of a plan with links: skipped, and the quick check's failure is no base for it either.
        run(*base, "prepare", "isolated", "--when-ready", "--check", "true", "--gate", broken,
            "--symlink", "node_modules", env=NO_GIT_ENV)
        record = json.loads((board / verify.START_FILE).read_text())
        self.assertEqual(record["apart"][broken].get("skipped"), verify.LINKED_GATE, "skipped: %s" % record)
        self.assertIsNone(verify.start_entry(record, broken, contexts), "the gate reads another role's failure")

    def test_an_isolated_plans_full_check_never_runs_through_the_symlink_links(self):
        proj, board = self._project()
        self._commit(proj, ".gitignore", ".swarm\nnode_modules/\n")
        (proj / "node_modules").mkdir()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        writes = "touch node_modules/regenerated"
        said = run(*base, "prepare", "isolated", "--when-ready", "--check", writes, "--symlink", "node_modules")
        self.assertFalse((proj / "node_modules" / "regenerated").exists(), "the probe wrote into the user's folder")
        self.assertIn("START CHECK not run: `%s`: %s" % (writes, verify.LINKED_FULL), said, "the skip is said")

    def test_a_gates_output_folder_is_not_the_candidates_checks(self):
        proj, board = self._project()
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        leaves = 'touch "$SWARM_VERIFY_OUTPUT_DIR/token"'
        needs = 'test -f "$SWARM_VERIFY_OUTPUT_DIR/token"'
        said = run(*base, "prepare", "isolated", "--when-ready", "--check", needs, "--gate", leaves)
        self.assertIn("START CHECK FAILS: `%s`" % needs, said, "a candidate's checks never see the gate's output")
        said = run(*base, "prepare", "isolated", "--when-ready", "--quick-check", leaves, "--check", needs)
        self.assertIn("START CHECK passes: `%s`" % needs, said, "a candidate's checks share one output folder")

    def test_a_full_checks_span_holds_the_read_of_the_folder_before_it(self):
        proj, board = self._project()
        clock, given = [1000.0], []

        def now() -> float:
            return clock[0]  # read at each call: the fakes below move it

        def slow_status(*_args, **_kwargs):
            clock[0] += 30  # a `git status` that takes 30 s
            return []

        def check(_command, _cwd, timeout, _output=None, **_kwargs):
            given.append(timeout)
            return 0
        with mock.patch.object(verify.time, "monotonic", now), \
                mock.patch.object(verify, "pending_changes", slow_status), mock.patch.object(verify, "run_check", check):
            got = verify.start_checks(board, proj, ["first", "second"], full=["first", "second"])["checks"]
            with mock.patch.object(verify, "FULL_START_TIMEOUT", 20):
                spent = verify.start_checks(board, proj, ["first"], full=["first"])["checks"]
        self.assertEqual(given, [15.0], "the check got only what the read before it left of the 45 s")
        self.assertEqual(got["second"].get("skipped"), verify.FULL_SPENT, "nothing was left for the next: %s" % got)
        self.assertEqual(spent["first"].get("skipped"), verify.FULL_SPENT, "a read that spent it all runs nothing: %s" % spent)

    def _timed_reads(self, verify, proj, late_times_out):
        """A start_check of a full check under a fake clock and a fake Git: every call given a timeout runs out before
        the check (LATE_TIMES_OUT false) or after it. (entry, the checks run, the timeouts the Git calls got)."""
        clock, ran, timeouts = [1000.0], [], []

        def now() -> float:
            return clock[0]  # read at each call: the fake check moves it

        def fake_git(_path, *args, timeout=None, **_kwargs):
            timeouts.append(timeout)
            if timeout is not None and bool(ran) == late_times_out:
                raise verify.GitTimeout("git ran out")
            return str(proj).encode() + b"\n" if args[:2] == ("rev-parse", "--show-toplevel") else b""

        def check(command, _cwd, timeout, _output=None, **_kwargs):
            ran.append(command)
            clock[0] += timeout  # a check that uses all it was given
            return 0
        logs = proj / "logs"
        logs.mkdir(exist_ok=True)
        with mock.patch.object(verify.time, "monotonic", now), mock.patch.object(verify, "git", fake_git), \
                mock.patch.object(verify, "run_check", check):
            entry = verify.start_check(proj, "build", logs / "build.log", str(logs), proj,
                                       timeout=verify.FULL_START_TIMEOUT, deadline=clock[0] + verify.FULL_START_TIMEOUT)
        return entry, ran, timeouts

    def test_a_full_checks_read_before_it_that_runs_out_runs_nothing(self):
        proj, _board = self._project()
        entry, ran, timeouts = self._timed_reads(verify, proj, late_times_out=False)
        self.assertEqual(ran, [], "nothing ran after a read that ran out")
        self.assertEqual(entry, {"skipped": verify.FULL_SPENT}, "the span's skip, nothing written: %s" % entry)
        self.assertEqual(timeouts, [verify.FULL_START_TIMEOUT], "the read got what was left of the span: %s" % timeouts)

    def test_a_full_checks_read_after_it_that_runs_out_is_no_clean_folder(self):
        proj, _board = self._project()
        entry, ran, timeouts = self._timed_reads(verify, proj, late_times_out=True)
        self.assertEqual(ran, ["build"], "the check ran")
        self.assertEqual(entry.get("exit"), 0, "how it ended is kept: %s" % entry)
        self.assertEqual(entry.get("changed"), [verify.FOLDER_UNREAD % verify.LATE_READ_FLOOR],
                         "an unread folder is never read as clean: %s" % entry)
        self.assertEqual(timeouts[-1], verify.LATE_READ_FLOOR, "a check that used its span still gets its read: %s" % timeouts)
        self.assertTrue(verify.stale_start({"checks": {"build": {**entry, "where": "folder"}}}, "build", ()),
                        "measured again at the next plan")

    def test_a_git_timeout_around_a_full_check_never_records_a_pass(self):
        proj, board = self._project()
        # The real prepare, with the folder reads before (0) or after (1) the check running out of time.
        script = ("import sys; sys.path.insert(0, sys.argv[1]); import verify\n"
                  "real, reads, failing = verify.changes_besides, [], int(sys.argv[4])\n"
                  "def reading(project, links, timeout):\n"
                  "    reads.append(timeout)\n"
                  "    if timeout is not None and len(reads) - 1 == failing:\n"
                  "        raise verify.GitTimeout('git ran out')\n"
                  "    return real(project, links, timeout)\n"
                  "verify.changes_besides = reading\n"
                  "sys.argv = ['verify.py', sys.argv[2], sys.argv[3], 'prepare', 'shared', '--check', 'unit:true', "
                  "'--when-ready']\n"
                  "try:\n"
                  "    verify.main()\n"
                  "except ValueError as error:\n"
                  "    sys.exit(str(error))\n")
        plan = board / "verification-plan.json"
        plan.unlink(missing_ok=True)
        before = subprocess.run([sys.executable, "-B", "-c", script, str(SCRIPTS), str(board), str(proj), "0"],
                                capture_output=True, text=True, env=NO_GIT_ENV)
        self.assertEqual(before.returncode, 0, before.stderr)
        self.assertIn("START CHECK not run: `true`: %s" % verify.FULL_SPENT, before.stdout, "the probe is skipped")
        self.assertNotIn("START CHECK passes", before.stdout, "a probe that never ran passed")
        plan.unlink()
        after = subprocess.run([sys.executable, "-B", "-c", script, str(SCRIPTS), str(board), str(proj), "1"],
                               capture_output=True, text=True, env=NO_GIT_ENV)
        self.assertNotEqual(after.returncode, 0, "a folder unread after the check was planned: " + after.stdout)
        self.assertIn("the plan is not recorded", after.stderr, "the refusal is said")
        self.assertFalse(plan.exists(), "the refused plan was recorded")

    def test_git_with_a_timeout_raises_its_own_error_even_when_optional(self):
        expired = subprocess.TimeoutExpired(["git"], 1)
        with mock.patch.object(verify.subprocess, "run", side_effect=expired):
            with self.assertRaises(verify.GitTimeout, msg="running out is no answer from Git"):
                verify.git(self.root, "status", optional=True, timeout=1)
        self.assertTrue(issubclass(verify.GitTimeout, ValueError), "every `except ValueError` still reads it")

    def test_git_without_a_timeout_runs_with_none(self):
        done = subprocess.CompletedProcess(["git"], 0, b"out", b"")
        with mock.patch.object(verify.subprocess, "run", return_value=done) as called:
            verify.git(self.root, "status")
        self.assertIn("timeout", called.call_args.kwargs, "the timeout is passed")
        self.assertIsNone(called.call_args.kwargs.get("timeout"), "unbounded, as before")

    def test_what_a_start_measurement_left_holds_back_only_while_it_stands(self):
        proj, board = self._project()
        self._commit(proj, "tracked.txt", "kept\n")
        exclude = proj / ".git" / "info" / "exclude"
        ignores = exclude.read_text()

        def git(*args):
            subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, env=NO_GIT_ENV)

        def add(path):
            path.write_text("built\n")
        cases = [  # (what the probe did, the file, the probe's change, what happened since, still held back)
            ("added, left as it was", "junk.txt", add, lambda path: None, True),
            ("added, then removed", "junk.txt", add, lambda path: path.unlink(), False),
            ("added, then edited", "junk.txt", add, lambda path: path.write_text("mine\n"), False),
            ("added, then ignored", "junk.txt", add, lambda path: exclude.write_text(ignores + "junk.txt\n"), False),
            ("changed a tracked file, then restored", "tracked.txt", add, lambda path: git("checkout", "--", path.name), False),
            ("deleted a tracked file, still gone", "tracked.txt", lambda path: path.unlink(), lambda path: None, True),
        ]
        for label, name, change, since, held in cases:
            change(proj / name)
            # Recorded as `note_left` records it: what is in the folder is the folder's.
            left = {name: {"digest": verify.left_digest(proj / name), "command": "probe"}}
            verify.write_leftovers(proj, board, {"left": left, "pending": {}})
            since(proj / name)
            self.assertEqual(name in verify.probe_output_left(board, proj), held, label)
            exclude.write_text(ignores)
            (proj / "junk.txt").unlink(missing_ok=True)
            git("checkout", "--", "tracked.txt")
        verify.leftovers_path(proj, board).write_text("{")
        with self.assertRaises(ValueError, msg="an unreadable record is refused, never read as nothing left"):
            verify.probe_output_left(board, proj)
        self.assertIsNone(verify.refuse_probe_output(board, proj, "isolated"), "an isolated candidate is built from commits")

    def test_an_unreadable_fingerprint_is_never_read_as_the_output_gone(self):
        proj, board = self._project()
        self._commit(proj, "tracked.txt", "kept\n")
        built = verify.hashlib.sha256(b"built\n").hexdigest()
        cases = [  # (label, file, digest recorded, what it holds now (None: deleted), bytes budget, held back)
            ("recorded unreadable, readable now", "junk.txt", verify.UNREADABLE, "built\n", None, True),
            ("recorded unreadable, still unreadable", "junk.txt", verify.UNREADABLE, "built\n", 2, True),
            ("recorded readable, unreadable now", "junk.txt", built, "built\n", 2, True),
            ("recorded readable, other content now", "junk.txt", built, "mine\n", None, False),
            ("recorded unreadable, then deleted", "tracked.txt", verify.UNREADABLE, None, None, False),
        ]
        for label, name, recorded, now, small, held in cases:
            path = proj / name
            if now is None:
                path.unlink()
            else:
                path.write_text(now)
            verify.write_leftovers(proj, board, {"left": {name: {"digest": recorded, "command": "probe"}}, "pending": {}})
            with mock.patch.object(verify, "LEFT_DIGEST_BYTES", small or verify.LEFT_DIGEST_BYTES):
                self.assertEqual(name in verify.probe_output_left(board, proj), held, label)
            (proj / "junk.txt").unlink(missing_ok=True)
            subprocess.run(["git", "-C", str(proj), "checkout", "--", "tracked.txt"], check=True, capture_output=True,
                           env=NO_GIT_ENV)

    @staticmethod
    def _unblocked(call: "typing.Callable[[], object]", fifo: Path) -> "tuple[bool, object]":
        """CALL's result, run in a thread that may block on opening FIFO: (whether it ended within 2 s, its result).
        One still blocked is let go by a writer's open, so no thread outlives the test."""
        import threading
        got = []
        worker = threading.Thread(target=lambda: got.append(call()), daemon=True)
        worker.start()
        worker.join(2)  # returns at once unless the open blocks
        ended = not worker.is_alive()
        if not ended:
            os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
            worker.join(2)
        return ended, got[0] if got else None

    @unittest.skipUnless(hasattr(os, "mkfifo"), "this platform makes no FIFO")
    def test_a_fifo_left_in_place_of_a_file_is_held_back_without_blocking(self):
        proj, board = self._project()
        self._commit(proj, "tracked.txt", "kept\n")
        fifo = proj / "tracked.txt"
        fifo.unlink()
        os.mkfifo(fifo)  # Git lists it as a change to the tracked file
        record = {"left": {}}
        ended, _ = self._unblocked(lambda: verify.note_left(record, proj, proj, "probe"), fifo)
        self.assertTrue(ended, "fingerprinting the FIFO blocked")
        self.assertEqual(record["left"].get("tracked.txt", {}).get("digest"), verify.UNREADABLE, "unreadable: %s" % record)
        verify.write_leftovers(proj, board, {"left": record["left"], "pending": {}})
        ended, standing = self._unblocked(lambda: verify.probe_output_left(board, proj), fifo)
        self.assertTrue(ended, "reading what stands blocked")
        self.assertIn("tracked.txt", standing, "the FIFO is held back")
        # A FIFO swapped in after the lstat: the open neither waits for a writer nor is the FIFO read.
        ended, digest = self._unblocked(lambda: verify.regular_digest(fifo, verify.LeftBudget()), fifo)
        self.assertTrue(ended, "the open waited for a writer")
        self.assertEqual(digest, verify.UNREADABLE, "only a regular file is read")

    def test_an_oversized_left_file_is_held_back_unread(self):
        proj, _board = self._project()
        (proj / "big.txt").write_text("ten bytes\n")
        opened = mock.Mock(side_effect=AssertionError("opened"))
        with mock.patch.object(verify, "LEFT_DIGEST_BYTES", 4), mock.patch.object(verify, "open", opened, create=True):
            digest = verify.left_digest(proj / "big.txt")
        self.assertEqual(digest, verify.UNREADABLE, "a file past the budget is unreadable")
        self.assertEqual(opened.call_count, 0, "a file past the budget was opened")

    def test_a_spent_fingerprint_budget_leaves_the_rest_unreadable(self):
        import builtins
        proj, _board = self._project()
        for name in ("a.txt", "b.txt", "c.txt"):
            (proj / name).write_text(name)
        clock, opened = [1000.0], []

        def now() -> float:
            return clock[0]  # moved only by the opens below

        def slow_open(path: Path, *args: object, **kwargs: object) -> "typing.IO[bytes]":
            opened.append(Path(path).name)
            clock[0] += verify.LEFT_DIGEST_SECONDS * 0.6  # each file takes more than half of the budget
            return builtins.open(path, *args, **kwargs)
        record = {"left": {}}
        with mock.patch.object(verify.time, "monotonic", now), mock.patch.object(verify, "open", slow_open, create=True):
            verify.note_left(record, proj, proj, "probe")
        digests = {name: info["digest"] for name, info in record["left"].items()}
        self.assertEqual(digests["a.txt"], verify.hashlib.sha256(b"a.txt").hexdigest(), "read in time: %s" % digests)
        self.assertEqual(digests["b.txt"], verify.UNREADABLE, "opened, then out of time: %s" % digests)
        self.assertEqual(digests["c.txt"], verify.UNREADABLE, "reached once spent: %s" % digests)
        self.assertEqual(opened, ["a.txt", "b.txt"], "a file reached once the budget was spent was opened")

    def _times_out_when_bounded(self, verify: "types.ModuleType", proj: Path) -> "typing.Callable[..., bytes]":
        """A fake `git` for PROJ: every call given a timeout runs out, any other answers as a clean folder would, and
        the checkout's Git folder as Git does (where the verification lock and the leftovers record are)."""
        def fake_git(_path: Path, *args: str, timeout: "float | None" = None, **_kwargs: object) -> bytes:
            if args[:2] == ("rev-parse", "--absolute-git-dir"):
                return os.fsencode(str(proj / ".git")) + b"\n"
            if timeout is not None:
                raise verify.GitTimeout("git ran out")
            return str(proj).encode() + b"\n" if args[:2] == ("rev-parse", "--show-toplevel") else b""
        return fake_git

    def test_a_folder_unread_after_a_probe_refuses_every_shared_candidate(self):
        proj, board = self._project()
        record = {"head": "0" * 40, "checks": {}, "apart": {}, "left": {}}
        probe = self._probe(proj, board, record)
        leftovers = probe["leftovers"]
        ran = []

        def fake_git(path: Path, *args: str, timeout: "float | None" = None, **kwargs: object) -> bytes:
            # the reads after the check run out, those before do not
            if ran and timeout is not None:
                raise verify.GitTimeout("git ran out")
            return self._times_out_when_bounded(verify, proj)(path, *args, **kwargs)

        def check(command: str, *_args: object, **_kwargs: object) -> int:
            ran.append(command)
            return 0
        with mock.patch.object(verify, "git", fake_git), mock.patch.object(verify, "run_check", check):
            entry = verify.measure_start(probe, "build", proj, proj)
        unread = verify.FOLDER_UNREAD.split("%d")[0]
        self.assertTrue(entry.get("changed", [""])[0].startswith(unread), "no clean folder: %s" % entry)
        self.assertTrue(any(verify.is_unread(info) for info in leftovers["left"].values()), "nothing left: %s" % leftovers)
        (proj / "built.txt").write_text("what the check left\n")
        with self.assertRaises(ValueError, msg="a shared candidate took what the check left as the work") as refused:
            verify.refuse_probe_output(board, proj, "shared")
        self.assertIn("is unknown", str(refused.exception), "the refusal says what is unknown")
        # The next plan, the folder read in time: what it holds is named as the check's own.
        verify.settle_left(leftovers, proj, proj)
        self.assertEqual(list(leftovers["left"]), ["built.txt"], "the files are named: %s" % leftovers["left"])
        # And once the folder is clean, nothing stands.
        (proj / "built.txt").unlink()
        leftovers["left"] = {verify.LEFT_UNREAD_KEY % "build": {"unread": True, "command": "build"}}
        verify.settle_left(leftovers, proj, proj)
        self.assertEqual(leftovers["left"], {}, "a clean folder holds nothing the check left")

    def _rerun_cut_short(self, leaves: "str | None") -> "tuple[Path, dict[str, typing.Any], dict[str, typing.Any]]":
        """A quick check whose failure is cached, run again for a plan's full check and cut short, after writing LEAVES
        into the folder when given: (its base log, the entry returned, the record's entry)."""
        proj, board = self._project()
        logs = board / "checks"
        logs.mkdir(exist_ok=True)
        head = "0" * 40
        log = verify.start_log(logs, head, "quick", "checks")
        log.write_text("old defect\n")
        cached = {"exit": 3, "log": str(log), "digest": "d", "where": verify.START_WHERE["checks"]}
        record = {"head": head, "checks": {"quick": dict(cached)}, "apart": {}, "left": {}}
        probe = self._probe(proj, board, record)

        def cut_short(_command: str, _project: Path, timeout: float, output: "typing.IO[bytes]",
                      **_kwargs: object) -> int:
            output.write(b"still running\n")
            if leaves:
                (proj / leaves).write_text("junk\n")
            raise subprocess.TimeoutExpired("quick", timeout)
        with mock.patch.object(verify, "run_check", cut_short):
            entry = verify.measure_start(probe, "quick", proj, proj)
        return log, entry, record["checks"]["quick"]

    def test_a_quick_check_rerun_cut_short_keeps_its_base_and_its_log(self):
        log, entry, kept = self._rerun_cut_short(None)
        self.assertEqual(kept.get("exit"), 3, "the cached failure was let go: %s" % kept)
        self.assertEqual(kept.get("log"), str(log), "the base names another log: %s" % kept)
        self.assertEqual(log.read_text(), "old defect\n", "the base's log holds the cut-short rerun")
        self.assertNotIn("changed", entry, "a clean rerun reported a change: %s" % entry)

    def test_a_quick_check_rerun_cut_short_still_reports_what_it_left(self):
        _log, entry, kept = self._rerun_cut_short("junk.txt")
        self.assertEqual(kept.get("exit"), 3, "the cached failure was let go: %s" % kept)
        self.assertIn("junk.txt", entry.get("changed", []), "the plan was not told of the rerun's write: %s" % entry)

    def test_a_folder_unread_in_time_keeps_what_was_left_standing(self):
        proj, board = self._project()
        (proj / "junk.txt").write_text("built\n")
        left = {"junk.txt": {"digest": verify.left_digest(proj / "junk.txt"), "command": "probe"}}
        verify.write_leftovers(proj, board, {"left": left, "pending": {}})
        record = {"left": dict(left), "pending": {}}
        with mock.patch.object(verify, "git", self._times_out_when_bounded(verify, proj)):
            with self.assertRaises(ValueError, msg="a shared candidate was let through") as refused:
                verify.refuse_probe_output(board, proj, "shared")
            verify.settle_left(record, proj, proj)
        self.assertIn("could not be read within %d seconds" % verify.LEFT_READ_TIMEOUT, str(refused.exception),
                      "the refusal says the folder was not read in time")
        self.assertNotIn("left junk.txt", str(refused.exception), "the refusal claims the file is there")
        self.assertEqual(record["left"], left, "the next plan let go of what was left")

    def test_what_a_probe_left_is_held_back_for_every_run_in_the_checkout(self):
        proj, board = self._project()
        other = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "b", "init", "Other")).resolve()
        measured = verify.start_checks(board, proj, ["touch junk.txt"])["checks"]
        self.assertIn("junk.txt", measured["touch junk.txt"].get("changed", []), "the check wrote nothing: %s" % measured)
        path = verify.leftovers_path(proj, board)
        self.assertEqual(path, verify.leftovers_path(proj, other), "one record for the checkout")
        self.assertEqual(path.parent, Path(os.fsdecode(verify.git(proj, "rev-parse", "--absolute-git-dir")).strip()),
                         "the record is not in the run's own folder")
        entry = verify.read_leftovers(proj, other)["left"]["junk.txt"]
        self.assertEqual((entry["command"], entry["run"]), ("touch junk.txt", str(board)),
                         "the command that left it and the run: %s" % entry)
        self.assertEqual(entry["digest"], verify.left_digest(proj / "junk.txt"), "what it holds: %s" % entry)
        self.assertNotIn("left", json.loads((board / verify.START_FILE).read_text()), "the run keeps its own copy")
        # The other run's shared candidate would take it as the work: refused, and by name.
        with self.assertRaises(ValueError, msg="another run's leftover was taken as the work") as refused:
            verify.refuse_probe_output(other, proj, "shared")
        self.assertIn("junk.txt (by `touch junk.txt`)", str(refused.exception), "the refusal names it")
        # A plan of either run prunes what either left: the folder's state is the folder's, whatever run wrote it down.
        (proj / "junk.txt").unlink()
        settled = verify.read_leftovers(proj, other)
        verify.settle_left(settled, proj, proj)
        self.assertEqual(settled["left"], {}, "the other run's entry outlived its file")
        self.assertIsNone(verify.refuse_probe_output(other, proj, "shared"), "a clean folder is refused")

    def test_a_probe_cut_short_refuses_a_shared_candidate_until_a_plan_names_its_files(self):
        proj, board = self._project()

        def cut_short(_command, _cwd, _timeout, _output, **_kwargs):
            (proj / "junk.txt").write_text("half written\n")
            raise KeyboardInterrupt

        with mock.patch.object(verify, "run_check", cut_short), \
                self.assertRaises(KeyboardInterrupt, msg="the interrupt was swallowed"):
            verify.start_checks(board, proj, ["touch junk.txt"])
        with self.assertRaises(ValueError, msg="an unfinished probe's folder was taken as the work") as refused:
            verify.refuse_probe_output(board, proj, "shared")
        self.assertIn("was cut short", str(refused.exception), "the refusal says the probe never ended")
        self.assertEqual(verify.read_leftovers(proj, board)["pending"], {str(board): ["touch junk.txt"]},
                         "the probe is marked as never ended")
        # The next plan reads the folder and names what the unfinished probe left: refused by name, marker gone.
        verify.start_checks(board, proj, ["true"])
        self.assertEqual(verify.read_leftovers(proj, board)["pending"], {}, "the marker outlived the plan")
        with self.assertRaises(ValueError, msg="the file the probe left is unnamed") as named:
            verify.refuse_probe_output(board, proj, "shared")
        self.assertIn("junk.txt (by `touch junk.txt`)", str(named.exception), "the refusal names it")
        # The control: once the file is put right, nothing stands and a shared candidate is let through.
        (proj / "junk.txt").unlink()
        self.assertIsNone(verify.refuse_probe_output(board, proj, "shared"), "a clean folder is refused")

    def test_failing_before_needs_the_same_exit_and_output_as_the_start(self):
        proj, board = self._project()
        start = self._commit(proj, "check.sh", "pwd; echo old.py is broken; exit 1\n")
        base = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        run(*base, "prepare", "isolated", "--when-ready", "--base", start, "--check", "true", "--gate", "sh check.sh")
        # The same failure, printed from another checkout, is the start's.
        same = self._commit(proj, "a.py", "x = 1\n")
        token = self._queue_gate(board, "w1", same)
        subprocess.run([*base, "gate", "w1", "--token=" + token], check=True, capture_output=True)
        self.assertEqual(self._gate_state(board, "w1")["results"][0]["reason"], "failing-before")
        # The old failure fixed and a new one made: the same exit code, other output, the worker's.
        other = self._commit(proj, "check.sh", "pwd; echo new.py is broken; exit 1\n")
        token = self._queue_gate(board, "w2", other)
        subprocess.run([*base, "gate", "w2", "--token=" + token], check=True, capture_output=True)
        self.assertEqual(self._gate_state(board, "w2")["results"][0]["reason"], "exit")
        # The same output and another exit code: the worker's too.
        exits = self._commit(proj, "check.sh", "pwd; echo old.py is broken; exit 2\n")
        token = self._queue_gate(board, "w1", exits)
        subprocess.run([*base, "gate", "w1", "--token=" + token], check=True, capture_output=True)
        self.assertEqual(self._gate_state(board, "w1")["results"][0]["reason"], "exit")

    def test_lock_free_while_running_and_waited_recorded(self):
        proj, board = self._project("sleep 2")
        commit = self._commit(proj, "a.py", "x = 1\n")
        token = self._queue_gate(board, "w1", commit)
        proc = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj),
                                 "gate", "w1", "--token=" + token],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(proc.wait)
        running = board / ".gate-running-w1.json"
        deadline = time.monotonic() + 15
        while not (running.exists() and json.loads(running.read_text()).get("check_pgid")) and time.monotonic() < deadline:
            time.sleep(0.05)
        with verify.verification_lock(verify.lock_directory(proj, board), 0):
            pass  # lock is free while the gate runs
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(json.loads(out)["state"], "green")

        # Holding the lock for ~2s before the gate starts records waited >= 1.5 and seconds < waited.
        proj2, board2 = self._project("true", name="proj2")
        commit2 = self._commit(proj2, "b.py", "y = 1\n")
        token2 = self._queue_gate(board2, "w1", commit2)
        with verify.verification_lock(verify.lock_directory(proj2, board2), 0):
            proc2 = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board2), str(proj2),
                                      "gate", "w1", "--token=" + token2],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            # The gate marks itself running before it starts waiting: the 1.5 s then counts from inside its own wait.
            deadline = time.monotonic() + 15
            while self._gate_state(board2, "w1")["state"] != "running" and time.monotonic() < deadline:
                time.sleep(0.02)
            time.sleep(1.5)
        out2, err2 = proc2.communicate(timeout=60)
        self.assertEqual(proc2.returncode, 0, err2)
        gate2 = self._gate_state(board2, "w1")
        self.assertGreaterEqual(gate2["waited"], 1.4)
        # The commands' own time holds none of the wait, however slow the machine makes the commands.
        self.assertLess(gate2["seconds"], gate2["finished"] - gate2["started"] - 1.4)

    def test_two_gates_run_side_by_side(self):
        # A gate passes only while the other runs too: one after the other, the first waits in vain and fails.
        met = self.root / "met"
        met.mkdir()
        proj, board = self._project("touch {0}/$$; for i in $(seq 300); do [ $(ls {0} | wc -l) -ge 2 ] && exit 0; sleep 0.1; done; exit 1"
                                    .format(shlex.quote(str(met))))
        c1 = self._commit(proj, "a.py", "a = 1\n")
        c2 = self._commit(proj, "b.py", "b = 1\n")
        t1 = self._queue_gate(board, "w1", c1)
        t2 = self._queue_gate(board, "w2", c2)
        p1 = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", "w1", "--token=" + t1],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p2 = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", "w2", "--token=" + t2],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        _, err1 = p1.communicate(timeout=90)
        _, err2 = p2.communicate(timeout=90)
        self.assertEqual(p1.returncode, 0, err1)
        self.assertEqual(p2.returncode, 0, err2)
        self.assertEqual([self._gate_state(board, name)["state"] for name in ("w1", "w2")], ["green", "green"])

    def _gates(self, board, proj, names):
        """Each of NAMES' gates run to its end, all started at once as their waiters start them, each holding its lock."""
        waiters = [open(board / (".gate-waiter-" + name), "a") for name in names]
        for waiter in waiters:
            self.addCleanup(waiter.close)
            fcntl.flock(waiter, fcntl.LOCK_EX)
        started = [subprocess.Popen(
            [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", name, "--token=tok-" + name],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for name in names]
        for process in started:
            self.addCleanup(process.kill)
        for waiter, process in zip(waiters, started):
            _, err = process.communicate(timeout=60)
            waiter.close()
            self.assertEqual(process.returncode, 0, err)

    def test_gate_slots_runs_that_many_gates_at_once_and_the_rest_in_order(self):
        for slots, order in ((1, ["w3", "w1", "w2"]), (2, ["w1", "w3", "w2"])):
            ran = self.root / ("ran%d" % slots)
            ran.mkdir()
            # A gate ends once as many as there are slots have started: with fewer at once it runs into its time limit.
            proj, board = self._project("touch %s/$$; until [ $(ls %s | wc -l) -ge %d ]; do sleep 0.1; done; sleep 1"
                                        % (shlex.quote(str(ran)), shlex.quote(str(ran)), slots), name="slots%d" % slots)
            for command in ("limit", "gate_slots=%d" % slots), ("member", "w3"):
                run(sys.executable, str(SCRIPTS / "board.py"), str(board), *command)
            for number, name in enumerate(("w3", "w1", "w2")):
                self._queue_gate(board, name, self._commit(proj, "a.py", "a = %d\n" % number), token="tok-" + name)
            self._gates(board, proj, ("w2", "w1", "w3"))  # started in another order than they were queued in
            gates = {name: self._gate_state(board, name) for name in order}
            spans = [(gate["started"], gate["finished"]) for gate in gates.values()]
            started = sorted(gates, key=lambda name: gates[name]["started"])
            with self.subTest(slots=slots):
                self.assertEqual({gate["state"] for gate in gates.values()}, {"green"})
                self.assertEqual(max(sum(start <= at < end for start, end in spans) for at, _ in spans), slots)
                # Those that start together start in any order; the last queued waits for a slot.
                self.assertEqual(sorted(started[:slots]) + started[slots:], order)

    def test_a_gate_whose_waiter_waits_for_a_slot_runs_when_the_one_before_it_ends(self):
        go = self.root / "go"
        proj, board = self._project("until [ -e %s ]; do sleep 0.1; done" % shlex.quote(str(go)))
        script = [sys.executable, str(SCRIPTS / "board.py"), str(board)]
        run(*script, "limit", "gate_slots=1", "gate=on")
        commit = self._commit(proj, "a.py", "a = 1\n")
        for name in ("w1", "w2"):
            self._queue_gate(board, name, commit, token="tok-" + name)
        waiters = []
        looked = board / ".gate-running-w2.json"  # w2's gate removes a mark left under its name at its first look for a slot
        for name, there in (("w1", lambda: self._gate_state(board, "w1")["state"] == "running"), ("w2", lambda: not looked.exists())):
            if name == "w2":
                looked.write_text(json.dumps({"member": "w2", "token": "killed"}))
            waiters.append(subprocess.Popen([*script, "checks", "--gate=" + name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            self.addCleanup(waiters[-1].wait)
            self.addCleanup(run, *script, "kill")  # ends a waiter that never gets its slot, and the command of one that did
            deadline = time.monotonic() + 60
            while not there() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(there(), "the waiter of %s never got there" % name)
        time.sleep(1.5)
        self.assertEqual([self._gate_state(board, name)["state"] for name in ("w1", "w2")], ["running", "queued"])
        go.touch()
        for waiter in waiters:
            waiter.wait(timeout=30)
        self.assertEqual([self._gate_state(board, name)["state"] for name in ("w1", "w2")], ["green", "green"])
        self.assertGreater(self._gate_state(board, "w2")["waited"], 1)

    def test_a_dead_gate_holds_no_slot_and_a_closed_run_ends_the_wait(self):
        proj, board = self._project("true")
        run(sys.executable, str(SCRIPTS / "board.py"), str(board), "limit", "gate_slots=1")
        commit = self._commit(proj, "a.py", "a = 1\n")
        for name in ("w1", "w2"):
            self._queue_gate(board, name, commit, token="tok-" + name)
        mark = board / ".gate-running-w1.json"
        mark.write_text(json.dumps({"member": "w1", "token": "killed"}))
        self._gates(board, proj, ("w2",))  # nobody holds w1's waiter: its mark and its place in the queue count for nothing
        self.assertEqual(self._gate_state(board, "w2")["state"], "green")
        self._queue_gate(board, "w2", commit, token="tok-w2")
        with open(board / ".gate-waiter-w1", "a") as waiter:
            fcntl.flock(waiter, fcntl.LOCK_EX)
            waiting = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", "w2",
                                        "--token=tok-w2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            with self.assertRaises(subprocess.TimeoutExpired):
                waiting.wait(timeout=2)
            self.assertEqual(self._gate_state(board, "w2")["state"], "queued")
            roster = json.loads((board / "members.json").read_text())
            (board / "members.json").write_text(json.dumps(dict(roster, closed=True)))
            _, err = waiting.communicate(timeout=20)
        self.assertEqual(waiting.returncode, 3, err)

    def test_a_mark_a_killed_gate_left_is_gone_before_its_member_waits_again(self):
        proj, board = self._project("true")
        run(sys.executable, str(SCRIPTS / "board.py"), str(board), "limit", "gate_slots=1")
        commit = self._commit(proj, "a.py", "a = 1\n")
        for name in ("w1", "w2"):  # w1 first, and w2's own leftover mark: each would wait for the other
            self._queue_gate(board, name, commit, token="tok-" + name)
        (board / ".gate-running-w2.json").write_text(json.dumps({"member": "w2", "token": "killed"}))
        self._gates(board, proj, ("w1", "w2"))
        self.assertEqual([self._gate_state(board, name)["state"] for name in ("w1", "w2")], ["green", "green"])

    def test_older_commit_void_and_outcomes_and_sigterm(self):
        proj, board = self._project("sleep 2")
        c1 = self._commit(proj, "a.py", "a = 1\n")
        t1 = self._queue_gate(board, "w1", c1)
        p = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", "w1", "--token=" + t1],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        running = board / ".gate-running-w1.json"
        deadline = time.monotonic() + 15
        while not (running.exists() and json.loads(running.read_text()).get("check_pgid")) and time.monotonic() < deadline:
            time.sleep(0.05)
        self._queue_gate(board, "w1", c1, token="newer-token")
        _, err = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 3, err)
        self.assertEqual(self._gate_state(board, "w1")["token"], "newer-token")
        self.assertFalse((board / "gate-w1").exists())
        self.assertFalse(running.exists())

        # exit 2 -> code-failure; 127 -> cannot-run; stale gate-w1 directory replaced
        proj2, board2 = self._project("exit 2", name="proj_exit2")
        c2 = self._commit(proj2, "a.py", "a = 1\n")
        (board2 / "gate-w1").mkdir()
        t2 = self._queue_gate(board2, "w1", c2)
        res2 = attempt(sys.executable, str(SCRIPTS / "verify.py"), str(board2), str(proj2), "gate", "w1", "--token=" + t2)
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertEqual(self._gate_state(board2, "w1")["state"], "code-failure")

        (board2 / "verification-plan.json").write_text(json.dumps(["isolated", "--check=true", "--gate=no_such_cmd_xyz"]))
        t3 = self._queue_gate(board2, "w1", c2)
        res3 = attempt(sys.executable, str(SCRIPTS / "verify.py"), str(board2), str(proj2), "gate", "w1", "--token=" + t3)
        self.assertEqual(res3.returncode, 0, res3.stderr)
        g3 = self._gate_state(board2, "w1")
        self.assertEqual((g3["state"], g3["reason"]), ("infrastructure", "cannot-run"))

        # SIGTERM mid-run writes no terminal state
        (board2 / "verification-plan.json").write_text(json.dumps(["isolated", "--check=true", "--gate=sleep 10"]))
        t4 = self._queue_gate(board2, "w1", c2)
        p4 = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board2), str(proj2), "gate", "w1", "--token=" + t4],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        run4 = board2 / ".gate-running-w1.json"
        deadline = time.monotonic() + 15
        while not (run4.exists() and json.loads(run4.read_text()).get("check_pgid")) and time.monotonic() < deadline:
            time.sleep(0.05)
        p4.send_signal(signal.SIGTERM)
        self.assertEqual(p4.wait(timeout=15), 128 + signal.SIGTERM)
        self.assertEqual(self._gate_state(board2, "w1")["state"], "running")

        # BUSY past wait -> infrastructure/lock-wait
        t5 = self._queue_gate(board2, "w1", c2)
        with mock.patch.object(verify, "DEFAULT_ATTEMPT_TIMEOUT", 0.05), \
             mock.patch.object(verify, "verification_lock", side_effect=verify.LockBusy("busy")):
            with contextlib.redirect_stdout(io.StringIO()):
                rc = verify.gate_action(board2, proj2, "w1", t5)
        self.assertEqual(rc, 0)
        g5 = self._gate_state(board2, "w1")
        self.assertEqual((g5["state"], g5["reason"]), ("infrastructure", "lock-wait"))

    def _run_gate(self, board, proj, token):
        res = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", "w1",
                              "--token=" + token], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        gate = self._gate_state(board, "w1")
        return gate["state"], gate["reason"]

    def test_unreadable_plan_gives_no_green_gate(self):
        proj, board = self._project("true")
        token = self._queue_gate(board, "w1", self._commit(proj, "a.py", "a = 1\n"))
        (board / "verification-plan.json").write_text("{", encoding="utf-8")
        self.assertEqual(self._run_gate(board, proj, token), ("infrastructure", "plan"))

    def test_gate_checkout_a_hook_rewrote_is_infrastructure(self):
        proj, board = self._project("true")
        token = self._queue_gate(board, "w1", self._commit(proj, "a.py", "a = 1\n"))
        hook = proj / ".git" / "hooks" / "post-checkout"
        hook.write_text("#!/bin/sh\necho changed >> a.py\n", encoding="utf-8")
        hook.chmod(0o755)
        self.assertEqual(self._run_gate(board, proj, token), ("infrastructure", "checkout"))
        self.assertFalse((board / "gate-w1").exists())

    def test_gate_runs_in_the_project_folder_of_its_checkout(self):
        repo = self.root / "repo"
        repo.mkdir()
        engine.repository(repo)
        api = repo / "services" / "api"
        api.mkdir(parents=True)
        board = Path(run(sys.executable, SCRIPTS / "board.py", api / ".swarm" / "g", "init", "Gates")).resolve()
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w1")
        (board / "verification-plan.json").write_text(json.dumps(["isolated", "--check=true", "--gate=test -f marker"]))
        token = self._queue_gate(board, "w1", self._commit(repo, "services/api/marker", "x\n"))
        self.assertEqual(self._run_gate(board, api, token), ("green", None))

    def test_gate_keeps_a_checkout_retained_for_its_commits(self):
        proj, board = self._project("true")
        c1 = self._commit(proj, "a.py", "a = 1\n")
        kept = board / "gate-w1"
        subprocess.run(["git", "-C", str(proj), "worktree", "add", "--detach", str(kept), c1], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(kept), "commit", "-q", "--allow-empty", "-m", "made by a gate"], check=True,
                       capture_output=True)
        made = subprocess.check_output(["git", "-C", str(kept), "rev-parse", "HEAD"], text=True).strip()
        token = self._queue_gate(board, "w1", self._commit(proj, "b.py", "b = 1\n"))
        self.assertEqual(self._run_gate(board, proj, token), ("infrastructure", "checkout"))
        head = subprocess.run(["git", "-C", str(kept), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(head, made)

    def test_gate_replaces_the_checkout_a_killed_gate_left_at_an_amended_commit(self):
        proj, board = self._project("true")
        old = self._commit(proj, "a.py", "a = 1\n")
        left = board / "gate-w1"
        subprocess.run(["git", "-C", str(proj), "worktree", "add", "--detach", str(left), old], check=True, capture_output=True)
        (board / ".gate-checkout-w1").write_text(old)  # what the killed gate recorded before it added the checkout
        subprocess.run(["git", "-C", str(proj), "commit", "-q", "--amend", "-m", "amended"], check=True, capture_output=True)
        new = subprocess.check_output(["git", "-C", str(proj), "rev-parse", "HEAD"], text=True).strip()
        self.assertNotEqual(new, old)
        token = self._queue_gate(board, "w1", new)
        self.assertEqual(self._run_gate(board, proj, token), ("green", None))
        self.assertFalse((board / "gate-w1").exists())
        self.assertFalse((board / ".gate-checkout-w1").exists())

    def test_gate_keeps_a_recorded_checkout_whose_head_moved_with_a_one_entry_reflog(self):
        # Reflog expiry can leave one entry after HEAD moved: only the recorded commit says the gate left it there.
        proj, board = self._project("true")
        c1 = self._commit(proj, "a.py", "a = 1\n")
        kept = board / "gate-w1"
        subprocess.run(["git", "-C", str(proj), "worktree", "add", "--detach", str(kept), c1], check=True, capture_output=True)
        (board / ".gate-checkout-w1").write_text(c1)
        subprocess.run(["git", "-C", str(kept), "commit", "-q", "--allow-empty", "-m", "made in the checkout"], check=True,
                       capture_output=True)
        made = subprocess.check_output(["git", "-C", str(kept), "rev-parse", "HEAD"], text=True).strip()
        reflog = Path(subprocess.check_output(["git", "-C", str(kept), "rev-parse", "--git-path", "logs/HEAD"],
                                              text=True).strip())
        reflog = reflog if reflog.is_absolute() else kept / reflog
        reflog.write_text(reflog.read_text().splitlines(True)[-1])
        token = self._queue_gate(board, "w1", self._commit(proj, "b.py", "b = 1\n"))
        self.assertEqual(self._run_gate(board, proj, token), ("infrastructure", "checkout"))
        self.assertEqual(subprocess.check_output(["git", "-C", str(kept), "rev-parse", "HEAD"], text=True).strip(), made)

    def test_gate_replaced_while_it_waited_for_the_lock_runs_nothing(self):
        marker = self.root / "ran"
        proj, board = self._project("touch " + shlex.quote(str(marker)))
        commit = self._commit(proj, "a.py", "a = 1\n")
        token = self._queue_gate(board, "w1", commit)
        with verify.verification_lock(verify.lock_directory(proj, board), 0):
            proc = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj),
                                     "gate", "w1", "--token=" + token],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            deadline = time.monotonic() + 15
            while self._gate_state(board, "w1")["state"] != "running" and time.monotonic() < deadline:
                time.sleep(0.02)
            self._queue_gate(board, "w1", commit, token="newer-token")
        _, err = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 3, err)
        self.assertFalse(marker.exists())
        self.assertFalse((board / "gate-w1").exists())

    def test_gate_whose_command_rewrites_a_source_is_not_green(self):
        proj, board = self._project("echo changed >> a.py", "true")
        token = self._queue_gate(board, "w1", self._commit(proj, "a.py", "a = 1\n"))
        self.assertEqual(self._run_gate(board, proj, token), ("infrastructure", "dirty"))

    def test_gate_whose_command_writes_ignored_output_stays_green(self):
        proj, board = self._project("mkdir -p build && touch build/out.o")
        self._commit(proj, ".gitignore", "build/\n")
        token = self._queue_gate(board, "w1", self._commit(proj, "a.py", "a = 1\n"))
        self.assertEqual(self._run_gate(board, proj, token), ("green", None))


class M2AcceptClosePolicy(Folders):
    """M2 (0.5.2): accept=user gate in verify.accept and close=preapproved in verify.commit."""

    def setUp(self):
        self.root = self._folder()

    def _setup(self, policy_args):
        proj = self.root / ("p" + str(len(list(self.root.iterdir()))))
        proj.mkdir()
        engine.repository(proj)
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "m2", "init", "M2", *policy_args)).resolve()
        run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
        run(sys.executable, SCRIPTS / "board.py", board, "member", "v", "role=verifier")
        (proj / "file.txt").write_text("changed\n", encoding="utf-8")
        run(sys.executable, SCRIPTS / "board.py", board, "ready", "w", text="done")
        vbase = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        cand = json.loads(run(*vbase, "prepare", "shared", "--check", "true"))["candidate"]
        run(*vbase, "test", cand, "v")
        verdict = json.dumps({"outcome": "pass", "candidate": cand, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, str(SCRIPTS / "board.py"), str(board), "verdict", "v"],
                       input=verdict, text=True, check=True, capture_output=True)
        return proj, board, vbase, cand

    def test_accept_rechecks_approval_with_the_milestone_narrowed_accept(self):
        proj, board, vbase, cand = self._setup(["detached_checks=off"])
        real, calls = verify.load, []

        def narrowed_second(run_dir, **kw):
            state, posts = real(run_dir, **kw)
            calls.append(1)
            if len(calls) == 3:  # the load after the landing: a started milestone has narrowed accept to the user
                state["milestones"] = [{"name": "m", "stage": "started", "accept": "user"}]
            return state, posts

        with mock.patch.object(verify, "load", narrowed_second), self.assertRaisesRegex(ValueError, "accept is the user's"):
            verify.accept(board, proj, cand)

    def test_accept_under_user_policy_and_commit_close_by_policy(self):
        # 1. accept=user refused without approval, refused for wrong candidate, accepted with approval; close=preapproved closes on commit
        proj, board, vbase, cand = self._setup(["detached_checks=off", "accept=user", "close=preapproved"])
        r1 = subprocess.run([*vbase, "accept", cand], capture_output=True, text=True)
        self.assertEqual(r1.returncode, 1)
        self.assertIn("/swarm-approve accept", r1.stderr)
        state = json.loads((board / "members.json").read_text())
        state["approved"] = {"accept": "other-cand"}
        (board / "members.json").write_text(json.dumps(state))
        r2 = subprocess.run([*vbase, "accept", cand], capture_output=True, text=True)
        self.assertEqual(r2.returncode, 1)
        state["approved"] = {"accept": cand}
        (board / "members.json").write_text(json.dumps(state))
        run(*vbase, "accept", cand)
        out = run(*vbase, "commit", cand, "-m", "land m2")
        self.assertIn("closed: by the run's policy", out)
        after = json.loads((board / "members.json").read_text())
        self.assertTrue(after.get("closed"))
        self.assertEqual(after.get("closed_by"), "engine")

        # 2. close=coordinator keeps run open after commit
        proj2, board2, vbase2, cand2 = self._setup(["detached_checks=off", "close=coordinator"])
        run(*vbase2, "accept", cand2)
        run(*vbase2, "commit", cand2, "-m", "land m2 coord")
        self.assertFalse(json.loads((board2 / "members.json").read_text()).get("closed"))

        # 3. close=preapproved with open_gaps stays open and posts approval {what: close}
        proj3, board3, vbase3, cand3 = self._setup(["detached_checks=off", "close=preapproved"])
        run(sys.executable, SCRIPTS / "board.py", board3, "member", "helper", "writes=0")
        st3 = json.loads((board3 / "members.json").read_text())
        st3["members"]["helper"]["ceiling"] = "context"
        (board3 / "members.json").write_text(json.dumps(st3))
        run(*vbase3, "accept", cand3)
        run(*vbase3, "commit", cand3, "-m", "land with gap")
        self.assertFalse(json.loads((board3 / "members.json").read_text()).get("closed"))
        posts = [json.loads(line) for line in (board3 / "board.jsonl").read_text().splitlines() if line.strip()]
        self.assertTrue(any(p.get("approval") == {"what": "close"} for p in posts))

    def test_isolated_accept_closes_by_policy_and_emits_accepted(self):
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        def init_repo(p):
            p.mkdir()
            subprocess.run(["git", "-C", str(p), "init", "-q", "-b", "main"], check=True)
            subprocess.run(["git", "-C", str(p), "config", "user.email", "t@t"], check=True)
            subprocess.run(["git", "-C", str(p), "config", "user.name", "t"], check=True)
            subprocess.run(["git", "-C", str(p), "config", "commit.gpgsign", "false"], check=True)
            (p / "f.txt").write_text("base\n")
            subprocess.run(["git", "-C", str(p), "add", "f.txt"], check=True)
            subprocess.run(["git", "-C", str(p), "commit", "-q", "-m", "base"], check=True)
        with tempfile.TemporaryDirectory() as tmp:
            # 1. verify.py accept closes an isolated run under close=preapproved
            proj = Path(tmp) / "iso1"
            init_repo(proj)
            board = Path(b(str(proj / ".swarm" / "r1"), "init", "Iso close detached_checks=off accept=coordinator close=preapproved").strip())
            b(str(board), "member", "w")
            b(str(board), "member", "v", "role=verifier")
            subprocess.run(["git", "-C", str(proj), "checkout", "-q", "-b", "w-branch"], check=True)
            (proj / "f.txt").write_text("w1\n")
            subprocess.run(["git", "-C", str(proj), "commit", "-q", "-am", "w1"], check=True)
            rev = subprocess.check_output(["git", "-C", str(proj), "rev-parse", "HEAD"], text=True).strip()
            subprocess.run(["git", "-C", str(proj), "checkout", "-q", "main"], check=True)
            b(str(board), "ready", "w", rev, text="done")
            cand = json.loads(run(sys.executable, SCRIPTS / "verify.py", str(board), str(proj), "prepare", "isolated", "--check", "true"))["candidate"]
            run(sys.executable, SCRIPTS / "verify.py", str(board), str(proj), "test", cand, "v")
            verdict = json.dumps({"outcome": "pass", "candidate": cand, "rejects": [], "findings": [], "rulings": {}})
            subprocess.run([sys.executable, SCRIPTS / "board.py", str(board), "verdict", "v"], input=verdict, text=True, check=True, capture_output=True)
            out = run(sys.executable, SCRIPTS / "verify.py", str(board), str(proj), "accept", cand)
            self.assertIn("closed: by the run's policy", out)
            after = json.loads((board / "members.json").read_text())
            self.assertTrue(after.get("closed"))
            self.assertEqual(after.get("closed_by"), "engine")

            # 2. board.py land() (via accept=preapproved) still emits accepted transition when verify.py accept closes the run
            proj2 = Path(tmp) / "iso2"
            init_repo(proj2)
            board2 = Path(b(str(proj2 / ".swarm" / "r2"), "init", "Iso land detached_checks=off accept=preapproved close=preapproved").strip())
            b(str(board2), "member", "w")
            b(str(board2), "member", "v", "role=verifier")
            subprocess.run(["git", "-C", str(proj2), "checkout", "-q", "-b", "w-branch"], check=True)
            (proj2 / "f.txt").write_text("w2\n")
            subprocess.run(["git", "-C", str(proj2), "commit", "-q", "-am", "w2"], check=True)
            rev2 = subprocess.check_output(["git", "-C", str(proj2), "rev-parse", "HEAD"], text=True).strip()
            subprocess.run(["git", "-C", str(proj2), "checkout", "-q", "main"], check=True)
            b(str(board2), "ready", "w", rev2, text="done")
            cand2 = json.loads(run(sys.executable, SCRIPTS / "verify.py", str(board2), str(proj2), "prepare", "isolated", "--check", "true"))["candidate"]
            run(sys.executable, SCRIPTS / "verify.py", str(board2), str(proj2), "test", cand2, "v")
            subprocess.run([sys.executable, SCRIPTS / "board.py", str(board2), "verdict", "v"],
                           input=json.dumps({"outcome": "pass", "candidate": cand2, "rejects": [], "findings": [], "rulings": {}}),
                           text=True, check=True, capture_output=True)
            after2 = json.loads((board2 / "members.json").read_text())
            self.assertTrue(after2.get("closed"))
            self.assertEqual(after2.get("closed_by"), "engine")
            events2 = [json.loads(line) for line in (board2 / "events.jsonl").read_text().splitlines() if line.strip()]
            self.assertTrue(any(ev.get("kind") == "transition" and ev.get("what") == "accepted" and ev.get("candidate") == cand2 for ev in events2))

            # 3. Isolated accept retry ("Already accepted") still calls close_landed outside the lock.
            proj3 = Path(tmp) / "iso3"
            init_repo(proj3)
            board3 = Path(b(str(proj3 / ".swarm" / "r3"), "init", "Iso retry detached_checks=off accept=coordinator close=preapproved").strip())
            b(str(board3), "member", "w")
            b(str(board3), "member", "v", "role=verifier")
            subprocess.run(["git", "-C", str(proj3), "checkout", "-q", "-b", "w-branch"], check=True)
            (proj3 / "f.txt").write_text("w3\n")
            subprocess.run(["git", "-C", str(proj3), "commit", "-q", "-am", "w3"], check=True)
            rev3 = subprocess.check_output(["git", "-C", str(proj3), "rev-parse", "HEAD"], text=True).strip()
            subprocess.run(["git", "-C", str(proj3), "checkout", "-q", "main"], check=True)
            b(str(board3), "ready", "w", rev3, text="done")
            cand3 = json.loads(run(sys.executable, SCRIPTS / "verify.py", str(board3), str(proj3), "prepare", "isolated", "--check", "true"))["candidate"]
            run(sys.executable, SCRIPTS / "verify.py", str(board3), str(proj3), "test", cand3, "v")
            subprocess.run([sys.executable, SCRIPTS / "board.py", str(board3), "verdict", "v"],
                           input=json.dumps({"outcome": "pass", "candidate": cand3, "rejects": [], "findings": [], "rulings": {}}),
                           text=True, check=True, capture_output=True)
            run(sys.executable, SCRIPTS / "verify.py", str(board3), str(proj3), "accept", cand3)
            # Simulate a prior accept that exited after saving accepted=True but before close_landed completed.
            st3 = json.loads((board3 / "members.json").read_text())
            st3["closed"] = False
            st3.pop("closed_by", None)
            (board3 / "members.json").write_text(json.dumps(st3))
            retry_out = run(sys.executable, SCRIPTS / "verify.py", str(board3), str(proj3), "accept", cand3)
            self.assertIn(f"Already accepted {cand3}", retry_out)
            self.assertIn("closed: by the run's policy", retry_out)
            self.assertTrue(json.loads((board3 / "members.json").read_text()).get("closed"))

    def test_approve_accept_reports_what_landed_or_why_not(self):
        # It printed "approved accept" and exited 0 whether the acceptance landed or not: the user's toast said approved.
        proj = self.root / "approve"
        proj.mkdir()
        engine.repository(proj)
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "a", "init", "Approve",
                         "detached_checks=off", "accept=user", "close=coordinator")).resolve()
        b = lambda *a, **kw: run(sys.executable, SCRIPTS / "board.py", board, *a, **kw)
        git = lambda *a: subprocess.run(["git", "-C", str(proj), *a], check=True, capture_output=True, text=True,
                                        env=NO_GIT_ENV).stdout.strip()
        b("member", "w")
        b("member", "v", "role=verifier")
        base = git("rev-parse", "HEAD")
        git("checkout", "-q", "-b", "w-branch")
        (proj / "file.txt").write_text("worker\n", encoding="utf-8")
        git("commit", "-q", "-am", "w")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        b("ready", "w", rev, text="done")
        vbase = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        cand = json.loads(run(*vbase, "prepare", "isolated", "--check", "true"))["candidate"]
        run(*vbase, "test", cand, "v")
        subprocess.run([sys.executable, str(SCRIPTS / "board.py"), str(board), "verdict", "v"], text=True, check=True,
                       capture_output=True,
                       input=json.dumps({"outcome": "pass", "candidate": cand, "rejects": [], "findings": [], "rulings": {}}))
        (proj / "other.txt").write_text("moved\n", encoding="utf-8")  # the user's checkout moves off the candidate's base
        git("add", "other.txt")
        git("commit", "-q", "-m", "moved")
        refused = subprocess.run([sys.executable, str(SCRIPTS / "board.py"), str(board), "approve", "accept", cand],
                                 capture_output=True, text=True)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(f"approved accept {cand}, but it did not land: verification: the user checkout moved", refused.stderr)
        self.assertIn("The approval stays recorded", refused.stderr)
        self.assertEqual(json.loads((board / "members.json").read_text())["approved"], {"accept": cand})
        git("reset", "-q", "--hard", base)
        landed = subprocess.run([sys.executable, str(SCRIPTS / "board.py"), str(board), "approve", "accept", cand],
                                capture_output=True, text=True)
        self.assertEqual(landed.returncode, 0, landed.stderr)
        self.assertEqual(landed.stdout.splitlines()[0], f"approved accept {cand}")
        commit = json.loads((board / "verification.json").read_text())["commit"]
        self.assertIn(f"landed {cand}: commit {commit[:12]}", landed.stdout)
        self.assertEqual(git("rev-parse", "HEAD"), commit)


class M4VerifyTests(Folders):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def _git_project(self, extra=""):
        proj = os.path.join(self.root, f"p{len(os.listdir(self.root))}")
        git = engine.repository(proj, {"src/a.py": "zero\n"})
        d = subprocess.check_output([
            sys.executable, SCRIPTS / "board.py", os.path.join(proj, ".swarm", "m4"), "init", f"M4 {extra}".strip(),
        ], text=True).strip()
        return proj, d, git

    def test_land_milestone_call_sites_and_held_inputs(self):
        proj, d, _, cand = self._shared_milestone_accepted()
        assert json.loads((Path(d) / "members.json").read_text())["milestones"][0]["stage"] == "started"
        run(sys.executable, SCRIPTS / "verify.py", d, proj, "commit", cand, "-m", "land a")
        st = json.loads((Path(d) / "members.json").read_text())
        assert st["milestones"][0]["stage"] == "accepted"
        assert st["milestone_boundary"]["next"] == "b"

        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj2, d2, git2 = self._git_project("detached_checks=off")
        b(d2, "milestone", "a", "scope=phase a")
        b(d2, "milestone", "b", "scope=phase b")
        b(d2, "member", "wa", "milestone=a")
        b(d2, "member", "wb", "milestone=b")
        b(d2, "member", "v", "role=verifier")
        with open(os.path.join(proj2, "src", "a.py"), "w") as f:
            f.write("iso\n")
        git2("add", "src/a.py")
        git2("commit", "-q", "-m", "iso change")
        ci = git2("rev-parse", "HEAD")
        b(d2, "ready", "wa", ci, text="done iso")
        cand2 = verified(d2, proj2, "isolated")
        run(sys.executable, SCRIPTS / "verify.py", d2, proj2, "accept", cand2)
        assert json.loads((Path(d2) / "members.json").read_text())["milestones"][0]["stage"] == "accepted"

    def _shared_milestone_accepted(self, commit_first=False, policy="detached_checks=off", milestones=True):
        """A shared candidate for milestone a of a, b, accepted; with COMMIT_FIRST the worker committed its change.
        Without MILESTONES, which a POLICY with close=preapproved cannot have, it is the whole run's."""
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, git = self._git_project(policy)
        if not milestones:
            b(d, "member", "wa")
        else:
            b(d, "milestone", "a", "scope=phase a")
            b(d, "milestone", "b", "scope=phase b")
            b(d, "member", "wa", "milestone=a")
            b(d, "member", "wb", "milestone=b")
        b(d, "member", "v", "role=verifier")
        with open(os.path.join(proj, "src", "a.py"), "w") as f:
            f.write("one\n")
        if commit_first:
            git("commit", "-q", "-am", "by hand")
        b(d, "ready", "wa", text="done a")
        cand = verified(d, proj, "shared")
        run(sys.executable, SCRIPTS / "verify.py", d, proj, "accept", cand)
        return proj, d, git, cand

    def test_a_shared_milestone_lands_when_head_already_holds_its_files(self):
        proj, d, _git, cand = self._shared_milestone_accepted(commit_first=True)
        out = run(sys.executable, SCRIPTS / "verify.py", d, proj, "commit", cand, "-m", "land a")
        assert "Nothing to commit" in out, out
        st = json.loads((Path(d) / "members.json").read_text())
        assert st["milestones"][0]["stage"] == "accepted", st["milestones"]
        assert st.get("milestone_boundary", {}).get("next") == "b", st.get("milestone_boundary")

    def test_a_shared_milestone_lands_when_recover_index_finishes_its_commit(self):
        proj, d, git, cand = self._shared_milestone_accepted()
        self._commit_stopped_at_index(proj, d, cand)
        assert json.loads((Path(d) / "members.json").read_text())["milestones"][0]["stage"] == "started"
        out = run(sys.executable, SCRIPTS / "verify.py", d, proj, "recover-index", cand)
        assert "RECOVERED INDEX" in out, out
        st = json.loads((Path(d) / "members.json").read_text())
        assert st["milestones"][0]["stage"] == "accepted", st["milestones"]
        assert st["milestones"][0]["landed"] == git("rev-parse", "HEAD"), st["milestones"]

    def test_recover_index_closes_a_run_whose_policy_closes_it(self):
        proj, d, _git, cand = self._shared_milestone_accepted(policy="detached_checks=off close=preapproved", milestones=False)
        self._commit_stopped_at_index(proj, d, cand)
        run(sys.executable, SCRIPTS / "verify.py", d, proj, "recover-index", cand)
        assert json.loads((Path(d) / "members.json").read_text()).get("closed") is True

    def _commit_stopped_at_index(self, proj, d, cand):
        real_replace = os.replace

        def replace(src, dest):
            if Path(src).name == "index.lock":
                raise OSError("injected index publication failure")
            return real_replace(src, dest)

        run_folder, project = Path(d), Path(proj).resolve()
        with mock.patch.object(verify.os, "replace", side_effect=replace):
            with self.assertRaisesRegex(ValueError, "recover-index"):
                verify.commit(run_folder, project, cand, "land a")

    def test_a_board_held_past_the_limit_while_the_commit_hooks_ran_stops_no_commit(self):
        proj, d, git, cand = self._shared_milestone_accepted(milestones=False)
        before = git("rev-parse", "HEAD")
        with self._board_held_past_the_limit(Path(d), "pending_commit_hooks"):
            verify.commit(Path(d), Path(proj).resolve(), cand, "land a")
        self.assertNotEqual(git("rev-parse", "HEAD"), before)

    def test_what_landed_is_out_before_the_wait_to_close_the_run(self):
        out, seen = io.BytesIO(), []
        with contextlib.redirect_stdout(io.TextIOWrapper(out)), \
             mock.patch.object(verify, "close_by_policy", side_effect=lambda _run: seen.append(out.getvalue())):
            verify.say("ACCEPTED")
            verify.close_landed(Path("run"))
        assert seen == [b"ACCEPTED" + os.linesep.encode()], "a wait cut short would lose what was printed: %r" % seen

    def _lands_unheard(self, d, proj, *action, buffered=False, deaf=False):
        """ACTION of verify.py with nobody reading its output, nor its errors when DEAF: it lands, closes the run and says so
        by its exit code, since a caller told otherwise would try again and be refused."""
        reader, writer = os.pipe()
        os.close(reader)
        try:
            done = subprocess.run([sys.executable, "-B", *(() if buffered else ("-u",)), str(SCRIPTS / "verify.py"), str(d), str(proj), *action],
                                  stdout=writer, stderr=writer if deaf else subprocess.PIPE, text=True)
        finally:
            os.close(writer)
        self.assertEqual((done.returncode, done.stderr), (0, None if deaf else ""), action)
        self.assertIs(json.loads((Path(d) / "members.json").read_text()).get("closed"), True, action)

    def test_a_commit_nobody_reads_the_output_of_closes_its_run(self):
        policy = "detached_checks=off close=preapproved"
        for name in ("unbuffered", "buffered", "deaf", "nothing", "recovered"):
            with self.subTest(name):
                proj, d, git, cand = self._shared_milestone_accepted(policy=policy, milestones=False, commit_first=name == "nothing")
                before, action = git("rev-parse", "HEAD"), ("commit", cand, "-m", "land a")
                if name == "deaf":  # what it says of the hook goes to its errors
                    hook = Path(proj) / ".git" / "hooks" / "post-commit"
                    hook.parent.mkdir(exist_ok=True)
                    hook.write_text("#!/bin/sh\nexit 1\n")
                    hook.chmod(0o755)
                elif name == "recovered":
                    self._commit_stopped_at_index(proj, d, cand)
                    action = ("recover-index", cand)
                self._lands_unheard(d, proj, *action, buffered=name == "buffered", deaf=name == "deaf")
                self.assertEqual(git("rev-parse", "HEAD") == before, name == "nothing")

    def test_an_acceptance_nobody_reads_the_output_of_closes_its_run(self):
        proj, d, git = self._git_project("detached_checks=off close=preapproved")
        b = lambda *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        b("member", "wa")
        b("member", "v", "role=verifier")
        git("switch", "-q", "-c", "work")
        (Path(proj) / "src" / "a.py").write_text("one\n")
        git("commit", "-q", "-am", "work")
        revision = git("rev-parse", "HEAD")
        git("switch", "-q", "main")
        b("ready", "wa", revision, text="done")
        cand = verified(d, proj, "isolated")
        before = git("rev-parse", "HEAD")
        self._lands_unheard(d, proj, "accept", cand)
        self.assertNotEqual(git("rev-parse", "HEAD"), before)
        state = json.loads((Path(d) / "members.json").read_text())  # accepted, and stopped before the close
        (Path(d) / "members.json").write_text(json.dumps({**state, "closed": False}))
        self._lands_unheard(d, proj, "accept", cand)

    def test_a_milestone_nobody_hears_of_lands(self):
        proj, d, _, cand = self._shared_milestone_accepted()
        reader, writer = os.pipe()
        os.close(reader)
        self.addCleanup(os.close, writer)
        done = subprocess.run([sys.executable, "-B", "-u", str(SCRIPTS / "verify.py"), str(d), str(proj), "commit", cand, "-m", "land a"],
                              stdout=writer, stderr=subprocess.PIPE, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""), "no note that the run could not record what it did")
        self.assertEqual(json.loads((Path(d) / "members.json").read_text())["milestones"][0]["stage"], "accepted")

    def test_commit_survives_a_milestone_landing_that_raises(self):
        proj, d, git, cand = self._shared_milestone_accepted(milestones=False)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(verify, "land_milestone", side_effect=OSError("disk full")), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            verify.commit(Path(d), Path(proj).resolve(), cand, "land a")
        assert "COMMITTED" in out.getvalue(), out.getvalue()
        assert "note: the commit landed" in err.getvalue(), err.getvalue()
        assert "disk full" in err.getvalue(), err.getvalue()
        assert git("log", "-1", "--format=%s") == "land a"

    def test_commit_on_closed_run_does_not_land_milestone(self):
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, git, cand = self._shared_milestone_accepted(policy="detached_checks=off close=coordinator")
        b(d, "read", "coordinator")
        b(d, "close")
        posts_before = (Path(d) / "board.jsonl").read_text().splitlines()
        run(sys.executable, SCRIPTS / "verify.py", d, proj, "commit", cand, "-m", "land a after close")
        state = json.loads((Path(d) / "members.json").read_text())
        self.assertTrue(state.get("closed"))
        self.assertIsNone(state.get("milestone_boundary"))
        self.assertIsNone(state.get("paused_by"))
        posts_after = (Path(d) / "board.jsonl").read_text().splitlines()
        self.assertEqual(len(posts_after), len(posts_before))

    def test_gate_in_rejects_retired_member(self):
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, _ = self._git_project("detached_checks=off")
        b(d, "member", "w1")
        state = json.loads((Path(d) / "members.json").read_text())
        state["members"]["w1"]["gate"] = {"token": "tok-1", "state": "queued"}
        (Path(d) / "members.json").write_text(json.dumps(state))
        b(d, "member", "w1", "killed=1")
        proc = subprocess.run(
            [sys.executable, SCRIPTS / "verify.py", d, proj, "gate", "w1", "--token=tok-1"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 3)
        self.assertIn("retired", proc.stderr)

    def test_stale_gate_action_does_not_remove_unowned_worktree(self):
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, _ = self._git_project("detached_checks=off")
        b(d, "member", "w1")
        live_worktree = Path(d) / "gate-w1"
        live_worktree.mkdir(parents=True)
        sentinel = live_worktree / "keep.txt"
        sentinel.write_text("active")
        proc = subprocess.run(
            [sys.executable, SCRIPTS / "verify.py", d, proj, "gate", "w1", "--token=stale-tok"],
            capture_output=True, text=True,
        )
        assert proc.returncode == 3
        assert sentinel.exists(), "stale gate_action must not delete a worktree it did not create"

    def test_show_check_prints_early_failure_line_before_long_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "check.log"
            log.write_text("setup\nok\nFAILED src/app.py:42 - bad value\n" + "".join(f"noise line {i}\n" for i in range(500)))
            buf = io.StringIO()
            old_stdout = sys.stdout
            class _Tee:
                def __init__(self): self.buffer = io.BytesIO()
                def write(self, s): return buf.write(s)
                def flush(self): pass
            tee = _Tee()
            sys.stdout = tee
            try:
                verify.show_check(log, 1, "exit", 1.2)
            finally:
                sys.stdout = old_stdout
            out = buf.getvalue() + tee.buffer.getvalue().decode()
            assert "line 3: FAILED src/app.py:42 - bad value" in out, out
            # A line longer than one read (and one longer than the skip's own chunk) still counts as one line.
            long_log = Path(tmp) / "long.log"
            long_log.write_bytes(b"x" * 5000 + b"\n" + b"y" * 70000 + b"\nFAILED tests/t.py::test_a - boom\nafter\n")
            assert verify.failure_lines(long_log) == [(3, "FAILED tests/t.py::test_a - boom")], verify.failure_lines(long_log)
            # A failure far into its line is still what the excerpt shows.
            long_log.write_text(" " * 350 + "FAILED src/app.py:42 - bad value\n")
            assert verify.failure_lines(long_log) == [(1, "FAILED src/app.py:42 - bad value")], verify.failure_lines(long_log)
            bad_log = Path(tmp) / "nonutf8.log"
            bad_log.write_bytes(b"\xffsetup\nok\n\xffFAILED src/app.py:42 - bad\n")
            assert verify.failure_lines(bad_log) == [(3, "\ufffdFAILED src/app.py:42 - bad")]

    def test_prepare_symlink_links_ignored_top_level_folder_and_validates(self):
        proj_str, d, git = self._git_project("detached_checks=off")
        proj = Path(proj_str)
        (proj / ".gitignore").write_text(".swarm\nnode_modules/\n")
        (proj / "node_modules" / ".bin").mkdir(parents=True)
        tool = proj / "node_modules" / ".bin" / "lint"
        tool.write_text("#!/bin/sh\necho lint ok\n")
        tool.chmod(0o755)
        git("add", ".gitignore")
        git("commit", "-q", "-m", "ignore node_modules")
        run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
        git("checkout", "-q", "-b", "w1-br")
        (proj / "a.py").write_text("x = 1\n")
        git("add", "a.py")
        git("commit", "-q", "-m", "w1 change")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")

        # Invalid --symlink values are refused
        (proj / "unignored").mkdir()
        for bad, why in ((".git", "top-level folder name"), (".swarm", "top-level folder name"), (".SWARM", "top-level folder name"),
                         (".Git", "top-level folder name"), ("..", "top-level folder name"), ("../x", "top-level folder name"),
                         ("a/b", "top-level folder name"), ("missing", "does not exist"), ("unignored", "must be Git-ignored")):
            proc = subprocess.run(
                [sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                 "--symlink", bad, "--check", "./node_modules/.bin/lint"],
                capture_output=True, text=True,
            )
            assert proc.returncode != 0, (bad, proc.stdout, proc.stderr)
            assert why in proc.stderr, (bad, proc.stdout, proc.stderr)
        proc = subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "shared", "--symlink", "node_modules",
                               "--check", "true"], capture_output=True, text=True)
        assert proc.returncode != 0, (proc.stdout, proc.stderr)
        assert "isolated candidate" in proc.stderr, (proc.stdout, proc.stderr)

        # Valid --symlink links node_modules into the isolated checkout so ./node_modules/.bin/lint passes
        prep = json.loads(run(
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
            "--symlink", "node_modules", "--check", "./node_modules/.bin/lint",
        ))
        cand_path = Path(prep["path"])
        assert (cand_path / "node_modules").is_symlink()
        # The plan that asks for this candidate is the same plan: one read as new is prepared and checked again.
        candidate = json.loads((Path(d) / "verification.json").read_text())
        plan = ["isolated", "--check=./node_modules/.bin/lint", "--symlink=node_modules"]
        assert verify.same_plan(plan, candidate)
        assert not verify.same_plan(plan[:2], candidate)
        run(sys.executable, SCRIPTS / "board.py", d, "member", "v", "role=verifier")
        out = run(sys.executable, SCRIPTS / "verify.py", d, proj, "test", prep["candidate"], "v")
        assert "VERIFIED" in out, out
        # Accept succeeds: the injected node_modules symlink is excluded from source_digest consistently
        run(sys.executable, SCRIPTS / "board.py", d, "verdict", "v", "--re=1",
            text=json.dumps({"outcome": "pass", "candidate": prep["candidate"]}))
        out = run(sys.executable, SCRIPTS / "verify.py", d, proj, "accept", prep["candidate"])
        assert (proj / "a.py").read_text() == "x = 1\n"
        # The link is Swarm's own and goes with the checkout: left in, it kept every accepted checkout behind.
        assert "retained" not in out, out
        assert not cand_path.exists(), out
        assert tool.exists()

    def test_a_candidate_does_not_wait_for_a_worker_whose_report_cannot_change_it(self):
        proj, d, git = self._git_project("detached_checks=off")
        b = lambda *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        b("member", "w1")
        b("member", "audit", "profile=investigator", "writes=0", "paths=any.txt")
        b("ready", "w1", text="done")
        # The investigator still reads: nobody waits for it and it owes no finding, so the fix is checked now.
        assert list(verify.inputs(Path(d), "shared")) == ["w1"]
        # Its finding, once on the board, is the coordinator's to confirm before anything is prepared.
        b("ready", "audit", text="one more defect")
        with self.assertRaisesRegex(ValueError, "waiting for READY from @audit"):
            verify.inputs(Path(d), "shared")
        b("confirm", "audit", str(json.loads((Path(d) / "board.jsonl").read_text().splitlines()[-1])["seq"]))
        assert list(verify.inputs(Path(d), "shared")) == ["w1"]

    def test_a_run_of_observers_alone_waits_for_their_reports(self):
        proj, d, git = self._git_project("detached_checks=off")
        b = lambda *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        b("member", "a1", "profile=investigator", "writes=0", "paths=any.txt")
        b("member", "a2", "profile=investigator", "writes=0", "paths=any.txt")
        b("ready", "a1", text="found one")
        with self.assertRaisesRegex(ValueError, "waiting for READY from @a"):
            verify.inputs(Path(d), "shared")

    def test_prune_removes_a_linked_checkout_and_its_dry_run_says_so(self):
        proj_str, d, git = self._git_project("detached_checks=off")
        proj = Path(proj_str)
        # One rule Git reads the link as untracked under, one as ignored: both are the candidate's own.
        (proj / ".gitignore").write_text(".swarm\nnode_modules/\nvendor\n")
        for name in ("node_modules", "vendor"):
            (proj / name).mkdir()
            (proj / name / "kept").write_text("x\n")
        git("add", ".gitignore")
        git("commit", "-q", "-m", "ignore")
        run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
        git("checkout", "-q", "-b", "w1-br")
        (proj / "a.py").write_text("x = 1\n")
        git("add", "a.py")
        git("commit", "-q", "-m", "w1 change")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")
        prep = json.loads(run(sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                              "--symlink", "node_modules", "--symlink", "vendor", "--check", "true"))
        work = Path(prep["path"])
        state_path = Path(d) / "members.json"
        state = json.loads(state_path.read_text())
        state["closed"] = True  # a closed run's candidate is no longer the one on the table
        state_path.write_text(json.dumps(state))
        swarm = Path(d).parent
        dry = run(sys.executable, SCRIPTS / "board.py", swarm, "prune", "--dry-run")
        assert "remove worktree" in dry, dry
        assert "kept" not in dry, dry
        assert (work / "node_modules").is_symlink()  # a dry run removes nothing
        assert (work / "vendor").is_symlink()
        # A file of its own keeps the checkout, links and all.
        (work / "note.txt").write_text("mine\n")
        kept = run(sys.executable, SCRIPTS / "board.py", swarm, "prune")
        assert "kept" in kept, kept
        assert (work / "node_modules").is_symlink(), kept
        (work / "note.txt").unlink()
        run(sys.executable, SCRIPTS / "board.py", swarm, "prune")
        assert not work.exists()
        assert (proj / "node_modules" / "kept").exists()
        assert (proj / "vendor" / "kept").exists()

    def test_prune_reads_a_link_whose_name_git_would_quote(self):
        proj_str, d, git = self._git_project("detached_checks=off")
        proj = Path(proj_str)
        (proj / ".gitignore").write_text(".swarm\ndeps cache/\n")  # untracked under the rule: `?? "deps cache"` unless -z
        (proj / "deps cache").mkdir()
        (proj / "deps cache" / "kept").write_text("x\n")
        git("add", ".gitignore")
        git("commit", "-q", "-m", "ignore")
        run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
        git("checkout", "-q", "-b", "w1-br")
        (proj / "a.py").write_text("x = 1\n")
        git("add", "a.py")
        git("commit", "-q", "-m", "w1 change")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")
        prep = json.loads(run(sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                              "--symlink", "deps cache", "--check", "true"))
        work = Path(prep["path"])
        state_path = Path(d) / "members.json"
        state = json.loads(state_path.read_text())
        state["closed"] = True
        state_path.write_text(json.dumps(state))
        out = run(sys.executable, SCRIPTS / "board.py", Path(d).parent, "prune")
        self.assertNotIn("kept", out)
        self.assertFalse(work.exists())
        self.assertTrue((proj / "deps cache" / "kept").exists())

    def _linked_candidate(self, *extra):
        """A run with a ready worker and an isolated candidate linking node_modules and vendor: (proj, d, git, prep)."""
        proj_str, d, git = self._git_project("detached_checks=off")
        proj = Path(proj_str)
        (proj / ".gitignore").write_text(".swarm\nnode_modules/\nvendor\n")
        for name in ("node_modules", "vendor", "other"):
            (proj / name).mkdir()
            (proj / name / "kept").write_text("x\n")
        git("add", ".gitignore")
        git("commit", "-q", "-m", "ignore")
        run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
        git("checkout", "-q", "-b", "w1-br")
        (proj / "a.py").write_text("x = 1\n")
        git("add", "a.py")
        git("commit", "-q", "-m", "w1 change")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")
        prep = json.loads(run(sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                              "--symlink", "node_modules", "--symlink", "vendor", "--check", "true"))
        return proj, d, git, prep

    def test_prune_keeps_what_replaced_a_candidates_link(self):
        proj, d, _, prep = self._linked_candidate()
        work = Path(prep["path"])
        state_path = Path(d) / "members.json"
        state = json.loads(state_path.read_text())
        state["closed"] = True
        state_path.write_text(json.dumps(state))
        swarm = Path(d).parent
        prune = lambda *a: run(sys.executable, SCRIPTS / "board.py", swarm, "prune", *a)
        made = {name: os.readlink(work / name) for name in ("node_modules", "vendor")}
        # A file of the user's where the link was is no link of Swarm's: it is not read past, nor removed.
        (work / "node_modules").unlink()
        (work / "node_modules").write_text("mine\n")
        for args in (("--dry-run",), ()):
            out = prune(*args)
            assert "kept" in out, out
            assert "remove worktree" not in out, out
            assert (work / "node_modules").read_text() == "mine\n"
        # Nor is a link to another folder, put where Swarm's was.
        (work / "node_modules").unlink()
        os.symlink(made["node_modules"], str(work / "node_modules"))
        (work / "vendor").unlink()
        os.symlink(str(proj / "other"), str(work / "vendor"))
        out = prune()
        assert "kept" in out, out
        assert os.readlink(work / "vendor") == str(proj / "other"), out
        # Swarm's own links again: the checkout goes, and nothing they point to.
        (work / "vendor").unlink()
        os.symlink(made["vendor"], str(work / "vendor"))
        prune()
        assert not work.exists()
        assert all((proj / name / "kept").exists() for name in ("node_modules", "vendor", "other"))

    def test_a_superseded_checkout_keeps_a_link_that_replaced_its_own(self):
        proj, d, git, prep = self._linked_candidate()
        work = Path(prep["path"])
        (work / "vendor").unlink()
        os.symlink(str(proj / "other"), str(work / "vendor"))
        (work / "note.txt").write_text("mine\n")
        git("checkout", "-q", "w1-br")
        (proj / "b.py").write_text("y = 1\n")
        git("add", "b.py")
        git("commit", "-q", "-m", "w1 again")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="again")
        again = json.loads(run(sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                               "--symlink", "node_modules", "--symlink", "vendor", "--check", "true"))
        assert again["candidate"] != prep["candidate"]
        # Kept for note.txt, and the replacement link with it: only Swarm's own link was taken out.
        assert (work / "note.txt").exists()
        assert os.readlink(work / "vendor") == str(proj / "other")
        assert not os.path.lexists(work / "node_modules")

    def test_prune_removes_a_superseded_checkout_whose_links_were_left(self):
        proj, d, git, prep = self._linked_candidate()
        work = Path(prep["path"])
        made = {name: os.readlink(work / name) for name in ("node_modules", "vendor")}
        (work / "note.txt").write_text("mine\n")  # keeps the checkout through the supersede
        git("checkout", "-q", "w1-br")
        (proj / "b.py").write_text("y = 1\n")
        git("add", "b.py")
        git("commit", "-q", "-m", "w1 again")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="again")
        again = json.loads(run(sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                               "--symlink", "node_modules", "--symlink", "vendor", "--check", "true"))
        assert again["candidate"] != prep["candidate"]
        # As a supersede stopped before its cleanup leaves it: the links still there, nothing else of its own.
        (work / "note.txt").unlink()
        os.symlink(made["node_modules"], str(work / "node_modules"))
        os.symlink(str(proj / "other"), str(work / "vendor"))
        prune = lambda: run(sys.executable, SCRIPTS / "board.py", Path(d).parent, "prune")
        # A link put where Swarm's was is the checkout's own content.
        assert "kept %s" % work.parent in prune() or work.exists()
        assert os.readlink(work / "vendor") == str(proj / "other")
        (work / "vendor").unlink()
        os.symlink(made["vendor"], str(work / "vendor"))
        prune()
        assert not work.exists()
        assert Path(again["path"]).exists()  # the candidate on the table stays
        assert all((proj / name / "kept").exists() for name in ("node_modules", "vendor", "other"))

    def test_a_link_replaced_or_gone_is_the_checkouts_own_content_in_its_digest(self):
        proj, d, _, prep = self._linked_candidate()
        work = Path(prep["path"])
        candidate = json.loads((Path(d) / "verification.json").read_text())
        names = candidate["symlinks"]

        def digests():
            return (verify.source_digest(work, pointers=True, skip_untracked=names, link_from=candidate["project"]),
                    verify.source_digest(work, skip_untracked=names, link_from=candidate["project"]))

        # The links as made, under a rule Git lists them as untracked (`node_modules/`) and one it ignores (`vendor`).
        assert digests() == (candidate["digest"], candidate["exact"])
        made = {name: os.readlink(work / name) for name in names}
        for name in names:
            link = work / name
            link.unlink()
            link.write_text("mine\n")  # a file in the link's place
            assert not any(a == b for a, b in zip(digests(), (candidate["digest"], candidate["exact"]))), name
            link.unlink()
            assert not any(a == b for a, b in zip(digests(), (candidate["digest"], candidate["exact"]))), name  # gone
            link.mkdir()  # a real folder
            assert not any(a == b for a, b in zip(digests(), (candidate["digest"], candidate["exact"]))), name
            link.rmdir()
            os.symlink(str(proj / "other"), str(link))  # a link to another folder
            assert not any(a == b for a, b in zip(digests(), (candidate["digest"], candidate["exact"]))), name
            link.unlink()
            os.symlink(made[name], str(link))
            assert digests() == (candidate["digest"], candidate["exact"]), name
        # The engine refuses what it would have tested, and accepts it again once Swarm's own link is back.
        run(sys.executable, SCRIPTS / "board.py", d, "member", "v", "role=verifier")
        (work / "node_modules").unlink()
        (work / "node_modules").write_text("mine\n")
        with self.assertRaisesRegex(ValueError, "source files changed"):
            verify.check_inputs(Path(d), candidate)
        (work / "node_modules").unlink()
        os.symlink(made["node_modules"], str(work / "node_modules"))
        verify.check_inputs(Path(d), candidate)
        assert "VERIFIED" in run(sys.executable, SCRIPTS / "verify.py", d, proj, "test", prep["candidate"], "v")

    def test_prepare_symlink_keep_standing_and_baseline_diff(self):
        proj_str, d, git = self._git_project("detached_checks=off")
        proj = Path(proj_str)
        (proj / ".gitignore").write_text(".swarm\nnode_modules/\n")
        (proj / "node_modules" / ".bin").mkdir(parents=True)
        tool = proj / "node_modules" / ".bin" / "lint"
        tool.write_text("#!/bin/sh\necho 'error: existing.py:1: base lint fail' >&2\nexit 1\n")
        tool.chmod(0o755)
        git("add", ".gitignore")
        git("commit", "-q", "-m", "ignore node_modules")
        run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
        git("checkout", "-q", "-b", "w1-br")
        (proj / "a.py").write_text("x = 1\n")
        git("add", "a.py")
        git("commit", "-q", "-m", "w1 change")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")

        # 1. Candidate without --symlink, then --keep-standing WITH --symlink must NOT reuse the unlinked standing candidate
        prep_plain = json.loads(run(
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
            "--check", "true",
        ))
        assert prep_plain.get("standing") is not True
        prep_linked = json.loads(run(
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
            "--keep-standing", "--symlink", "node_modules", "--check", "true",
        ))
        assert prep_linked.get("standing") is not True
        assert (Path(prep_linked["path"]) / "node_modules").is_symlink()
        # Repeating with identical --symlink reuses standing candidate
        prep_same = json.loads(run(
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
            "--keep-standing", "--symlink", "node_modules", "--check", "true",
        ))
        assert prep_same.get("standing") is True
        assert prep_same["candidate"] == prep_linked["candidate"]

        # 2. --symlink + --baseline-diff injects the link into baseline checkout so identical lint failure is waived
        prep_base = json.loads(run(
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
            "--symlink", "node_modules", "--baseline-diff", "--check", "./node_modules/.bin/lint",
        ))
        # The linked candidate this one replaces leaves no checkout behind.
        assert not Path(prep_linked["path"]).exists()
        run(sys.executable, SCRIPTS / "board.py", d, "member", "v", "role=verifier")
        out = run(sys.executable, SCRIPTS / "verify.py", d, proj, "test", prep_base["candidate"], "v")
        assert "VERIFIED" in out, out

    PACKAGE = Path("node_modules", "pkg", "index.js")

    def _linked(self, check):
        """An isolated candidate of CHECK that links the project's ignored node_modules, @w1's work, for @v to test: the
        project, the run and the candidate."""
        folder, d, git = self._git_project("detached_checks=off")
        proj, board = Path(folder), Path(d)
        (proj / ".gitignore").write_text(".swarm\nnode_modules/\n")
        for name, text in (("pkg/index.js", "v1\n"), (".cache/tmp", "c1\n")):
            (proj / "node_modules" / name).parent.mkdir(parents=True)
            (proj / "node_modules" / name).write_text(text)
        git("add", ".gitignore")
        git("commit", "-q", "-m", "ignore node_modules")
        run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
        run(sys.executable, SCRIPTS / "board.py", d, "member", "v", "role=verifier")
        git("checkout", "-q", "-b", "w1-br")
        (proj / "a.py").write_text("x = 1\n")
        git("add", "a.py")
        git("commit", "-q", "-m", "w1 change")
        rev = git("rev-parse", "HEAD")
        git("checkout", "-q", "-")
        run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")
        return proj, board, self._prepared(proj, board, check)

    @staticmethod
    def _prepared(proj, board, check):
        return json.loads(run(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "isolated",
                              "--symlink", "node_modules", "--check", check))["candidate"]

    @staticmethod
    def _checked(proj, board, cand):
        """The check record once the detached checks of CAND ran."""
        token = DetachedChecks._queue(board)
        run(sys.executable, SCRIPTS / "verify.py", board, proj, "checks", cand, "--token=" + token)
        return DetachedChecks._check(board)

    def test_detached_checks_pass_over_an_unchanged_linked_folder_and_its_cache(self):
        check = self._checked(*self._linked("echo c2 > node_modules/.cache/tmp"))
        assert check["state"] == "green", check

    def test_a_linked_folder_changed_during_or_before_detached_checks_is_dirty(self):
        check = self._checked(*self._linked("echo v2 > %s" % self.PACKAGE))
        assert (check["state"], check["reason"]) == ("infrastructure", "dirty"), check
        proj, board, cand = self._linked("true")
        (proj / self.PACKAGE).write_text("v2\n")
        check = self._checked(proj, board, cand)
        assert (check["state"], check["reason"], check["results"]) == ("infrastructure", "dirty", []), check

    def test_a_package_linked_inside_a_linked_folder_is_fingerprinted_and_a_cycle_ends(self):
        proj, board, _ = self._linked("true")
        package = self._folder()
        (package / "index.js").write_text("v1\n")
        (package / "back").symlink_to(proj / "node_modules")
        (proj / "node_modules" / "linked-pkg").symlink_to(package)
        cand = self._prepared(proj, board, "true")  # again, so the fingerprint holds linked-pkg at v1
        assert self._checked(proj, board, cand)["state"] == "green"
        (package / "index.js").write_text("v2\n")
        check = self._checked(proj, board, cand)
        assert (check["state"], check["reason"]) == ("infrastructure", "dirty"), check

    def _refused_as_changed(self, *command):
        refused = attempt(sys.executable, SCRIPTS / "verify.py", *command)
        assert refused.returncode, refused
        assert "symlinked dependencies changed" in refused.stderr, refused

    def test_a_test_refuses_a_linked_folder_changed_before_or_during_it(self):
        proj, board, cand = self._linked("true")
        (proj / self.PACKAGE).write_text("v2\n")
        self._refused_as_changed(board, proj, "test", cand, "v")
        proj, board, cand = self._linked("echo v2 > %s" % self.PACKAGE)
        self._refused_as_changed(board, proj, "test", cand, "v")
        assert verify.candidate_for(board, proj.resolve(), cand).get("verified_by") is None

    def _linked_and_passed(self):
        proj, board, cand = self._linked("true")
        line = run(sys.executable, SCRIPTS / "verify.py", board, proj, "test", cand, "v").splitlines()[-1]
        run(sys.executable, SCRIPTS / "board.py", board, "verdict", "v", text=passing(line))
        return proj, board, cand

    def test_accept_refuses_a_linked_folder_changed_after_the_pass(self):
        proj, board, cand = self._linked_and_passed()
        (proj / self.PACKAGE).write_text("v2\n")
        self._refused_as_changed(board, proj, "accept", cand)

    def test_a_linked_folder_changed_after_the_acceptance_voids_it(self):
        proj, board, cand = self._linked_and_passed()
        run(sys.executable, SCRIPTS / "verify.py", board, proj, "accept", cand)
        accepted = verify.candidate_for(board, proj.resolve(), cand)
        verify.check_current(board, accepted)  # passes before the change
        (proj / self.PACKAGE).write_text("v2\n")
        with self.assertRaisesRegex(ValueError, "symlinked dependencies changed after acceptance"):
            verify.check_current(board, accepted)

    def test_a_candidate_that_links_a_folder_and_records_no_fingerprint_is_not_reused(self):
        proj, board, _ = self._linked("true")
        record = json.loads((board / "verification.json").read_text())
        assert verify.unchanged_since(proj, "isolated", record, record, record["commit"], {})
        del record["symlink_digest"]
        assert not verify.unchanged_since(proj, "isolated", record, record, record["commit"], {})
        assert verify.symlink_digest_changed({"project": str(proj), "symlinks": ["node_modules"]})
        assert not verify.symlink_digest_changed({"project": str(proj), "symlinks": [], "symlink_digest": "abc"})

    def test_the_fingerprint_of_a_linked_folder_skips_run_data_and_reads_what_its_links_name(self):
        root = self._folder()
        proj_s = root / "proj"
        ext_s = root / "ext"
        (proj_s / ".swarm" / "r1").mkdir(parents=True)
        (proj_s / "node_modules" / ".bin").mkdir(parents=True)
        ext_s.mkdir()
        ext_lint = ext_s / "lint"
        ext_lint.write_text("#!/bin/sh\necho v1\n")
        os.symlink(proj_s, proj_s / "node_modules" / "local-app")
        os.symlink(ext_lint, proj_s / "node_modules" / ".bin" / "lint")

        d1 = verify.symlink_digest(["node_modules"], proj_s)
        (proj_s / ".swarm" / "r1" / "verification.json").write_text('{"candidate":"c1"}')
        self.assertEqual(verify.symlink_digest(["node_modules"], proj_s), d1)

        ext_lint.write_text("#!/bin/sh\necho v2-longer\n")
        d2 = verify.symlink_digest(["node_modules"], proj_s)
        self.assertNotEqual(d2, d1)

        ext_lint.unlink()
        d3 = verify.symlink_digest(["node_modules"], proj_s)
        self.assertNotEqual(d3, d2)

    def test_symlink_fingerprint_refuses_a_recorded_name_that_names_a_path_out_of_the_project(self):
        """A name read back from a run's records is one folder name in the project: a path is refused, never followed,
        so no fingerprint ever answers for a folder the run does not hold."""

        with tempfile.TemporaryDirectory() as temp:
            proj, outside = Path(temp) / "proj", Path(temp) / "outside"
            (proj / "node_modules").mkdir(parents=True)
            outside.mkdir()
            (outside / "secret.txt").write_text("secret\n")
            one = verify.symlink_digest(["node_modules"], proj)
            self.assertEqual(verify.symlink_digest(["node_modules"], proj), one)
            for escaped in ("../outside", str(outside), "node_modules/../outside"):
                with self.assertRaisesRegex(ValueError, "is not one folder name"):
                    verify.symlink_digest([escaped], proj)

    def test_a_linked_file_edited_to_its_own_size_with_its_mtime_restored_is_seen(self):
        """The fingerprint held path, mode, size and mtime: a same-size edit with the mtime put back was invisible. Its
        ctime and inode are not restorable that way."""

        with tempfile.TemporaryDirectory() as temp:
            proj = Path(temp) / "proj"
            (proj / "node_modules" / "pkg").mkdir(parents=True)
            dep = proj / "node_modules" / "pkg" / "index.js"
            dep.write_text("aaaa\n")
            before = verify.symlink_digest(["node_modules"], proj)
            assert verify.symlink_digest(["node_modules"], proj) == before  # an unchanged tree is unchanged
            st = dep.stat()
            dep.write_text("bbbb\n")
            os.utime(dep, ns=(st.st_atime_ns, st.st_mtime_ns))
            after = dep.stat()
            assert (after.st_size, after.st_mtime_ns) == (st.st_size, st.st_mtime_ns)
            assert verify.symlink_digest(["node_modules"], proj) != before
            changed = {"project": str(proj), "symlinks": ["node_modules"]}
            assert verify.symlink_digest_changed(dict(changed, symlink_digest=before))
            # Replacing the file with another of the same bytes and times still moves its inode, and so its digest.
            replaced = verify.symlink_digest(["node_modules"], proj)
            st = dep.stat()
            other = dep.with_name("other.js")
            other.write_text("bbbb\n")
            os.utime(other, ns=(st.st_atime_ns, st.st_mtime_ns))
            os.replace(other, dep)
            assert verify.symlink_digest(["node_modules"], proj) != replaced

    def test_the_fingerprint_answers_nothing_about_a_path_outside_the_folder_it_walks(self):
        """One answer covers a path that is missing and one that lies outside the walked folder, so no failure kind
        and no folder the run does not hold can be told apart."""

        with tempfile.TemporaryDirectory() as temp:
            dep, outside = Path(temp) / "dep", Path(temp) / "outside"
            dep.mkdir()
            outside.mkdir()
            (dep / "f.txt").write_text("x\n")
            (outside / "f.txt").write_text("x\n")
            self.assertIsNotNone(verify._stat_follow(dep / "f.txt", dep))
            self.assertIsNone(verify._stat_follow(outside / "f.txt", dep))
            self.assertIsNone(verify._stat_follow(dep / "missing.txt", dep))


class HeldRepositories(Folders):
    """A project folder that is no repository and holds some: each is read as Git lists it and takes a commit of its own."""

    def _held(self, title):
        """Such a folder with `app` and `deps`, each ignoring `build/`, a file outside both, and a run with @w and @v."""
        proj, gits = self._folder(), {}
        for name in ("app", "deps"):
            (proj / name).mkdir()
            gits[name] = engine.repository(proj / name, {".gitignore": "build/\n", "file.txt": "v1"})
        (proj / "notes.md").write_text("in no repository")
        board, post, gate = started(proj, title)
        run(*post, "member", "w", "paths=app,deps,notes.md")
        run(*post, "member", "v", "role=verifier")
        return proj, gits, post, gate

    def _attention(self, post):
        return json.loads(run(*post, "attention", "--json"))

    def test_every_git_call_of_a_bounded_listing_is_bounded(self):
        """Seen in review 2026-12-25: `rearm` lists these files under the board lock, and the calls that find the
        repositories and the check output outside them had no limit, so a stalled one held the whole board."""
        proj = self._held("Bounded")[0]
        real, unbounded = verify.git, []

        def watched(*args, **options):
            if options.get("timeout") is None:
                unbounded.append(args[1:])
            return real(*args, **options)
        with mock.patch.object(verify, "git", watched):
            found = verify.untracked_sources(proj, deadline=time.monotonic() + 60)
        assert unbounded == [], unbounded
        assert b"notes.md" in found, found

    def test_a_candidate_lands_with_one_commit_in_each_repository_it_changed(self):
        """Seen 2026-12-24: a project of two repositories under a folder that is none. The engine could commit in
        neither, the leader's own commit was refused while the run was open, and the pane said Landed over 100
        uncommitted files. Now `accept` prints one commit a repository, the pass holds across them, and the candidate
        has landed once the last is made."""
        proj, gits, post, gate = self._held("Held")
        for name in ("app", "deps"):
            (proj / name / "file.txt").write_text("v2")
        cand = passed(post, gate, "true")
        accepted = run(*gate, "accept", cand)
        assert accepted.count("Commit with:") == 2, accepted
        assert "--in=app" in accepted, accepted
        assert "--in=deps" in accepted, accepted
        assert "notes.md" in accepted, accepted  # claimed, and in no repository: nothing commits it
        owed = self._attention(post)
        assert owed["commit_owed"] == cand, owed
        assert owed["landed"] is None, owed
        assert [goal["state"] for goal in owed["goals"]["items"]] == ["verified"], owed["goals"]
        unnamed = attempt(*gate, "commit", cand, "-m", "land")
        assert unnamed.returncode != 0, unnamed
        assert "--in=<folder>" in unnamed.stderr, unnamed
        first = run(*gate, "commit", cand, "--in=app", "-m", "land app")
        assert "COMMITTED" in first, first
        assert "--in=deps" in first, first
        assert "--in=app" not in first, first
        assert gits["app"]("show", "HEAD:file.txt") == "v2"
        assert gits["app"]("log", "-1", "--format=%s") == "land app"
        between = self._attention(post)  # the first commit moved a HEAD, and voided nothing
        assert between["commit_owed"] == cand, between
        assert between["landed"] is None, between
        assert [goal["state"] for goal in between["goals"]["items"]] == ["verified"], between["goals"]
        assert not [item for item in between["items"] if item["kind"] == "stale"], between["items"]
        assert "Already committed in app" in run(*gate, "commit", cand, "--in=app", "-m", "again")
        last = run(*gate, "commit", cand, "--in=deps", "-m", "land deps")
        assert "COMMITTED" in last, last
        assert "Commit with:" not in last, last
        assert gits["deps"]("log", "-1", "--format=%s") == "land deps"
        landed = self._attention(post)
        assert landed["commit_owed"] is None, landed
        assert landed["landed"]["candidate"] == cand, landed
        assert [goal["state"] for goal in landed["goals"]["items"]] == ["landed"], landed["goals"]
        assert not [item for item in landed["items"] if item["kind"] == "stale"], landed["items"]

    def test_an_edit_behind_an_index_mark_is_refused_before_the_candidate_is_called_landed(self):
        """Seen in review 2026-12-25: Git status passes over an entry marked assume-unchanged, so the repository was
        left out of the landing and the candidate was called landed without its edit."""
        proj, gits, post, gate = self._held("Marked")
        gits["deps"]("update-index", "--assume-unchanged", "file.txt")
        for name in ("app", "deps"):
            (proj / name / "file.txt").write_text("v2")
        cand = passed(post, gate, "true")
        refused = attempt(*gate, "accept", cand)
        assert refused.returncode != 0, refused
        assert "deps holds an edit no commit would take: file.txt" in refused.stderr, refused
        gits["deps"]("update-index", "--no-assume-unchanged", "file.txt")
        accepted = run(*gate, "accept", cand)  # the mark is no source: the same candidate, no new fingerprint
        assert accepted.count("Commit with:") == 2, accepted
        assert "--in=deps" in accepted, accepted

    def test_a_bit_the_run_changed_where_git_sees_none_is_refused_before_the_candidate_is_called_landed(self):
        """Seen in review 2026-12-25: with core.filemode false a script made executable is no change to Git status, so
        its repository was left out of the landing."""
        proj, gits, post, gate = self._held("Bits")
        gits["deps"]("config", "core.filemode", "false")
        (proj / "app" / "file.txt").write_text("v2")
        (proj / "deps" / "file.txt").chmod(0o755)
        cand = passed(post, gate, "true")
        refused = attempt(*gate, "accept", cand)
        assert refused.returncode != 0, refused
        assert "deps holds a change no commit would take: the executable bit of file.txt" in refused.stderr, refused
        # A run begun before `init` kept that record has no baseline: the bit is refused all the same.
        members = Path(gate[2]) / "members.json"
        state = json.loads(members.read_text())
        del state["mode_drift_in"]
        members.write_text(json.dumps(state))
        resumed = attempt(*gate, "accept", cand)
        assert resumed.returncode != 0, resumed
        assert "the executable bit of file.txt" in resumed.stderr, resumed
        gits["deps"]("add", "--chmod=+x", "--", "file.txt")
        accepted = run(*gate, "accept", cand)
        assert accepted.count("Commit with:") == 2, accepted
        assert "COMMITTED" in run(*gate, "commit", cand, "--in=deps", "-m", "land deps")
        assert gits["deps"]("ls-tree", "HEAD", "file.txt").startswith("100755 ")

    def test_a_record_that_names_a_folder_outside_the_project_and_the_run_is_not_followed(self):
        proj, _, post, gate = self._held("Elsewhere")
        (proj / "app" / "file.txt").write_text("v2")
        cand = passed(post, gate, "true")
        record = Path(gate[2]) / "verification.json"
        kept = json.loads(record.read_text())
        with tempfile.TemporaryDirectory() as elsewhere:
            record.write_text(json.dumps({**kept, "path": elsewhere}))
            refused = attempt(*gate, "accept", cand)
        assert refused.returncode != 0, refused
        assert "names a folder outside the project and the run" in refused.stderr, refused

    def test_a_commit_the_run_could_not_record_is_recovered_and_not_made_twice(self):
        """Seen in review 2026-12-25: the commit was published and its recovery record dropped before `landed_in` named
        it, so a stop in between left a commit Swarm did not know, and the next repository's refused as source drift."""
        proj, gits, post, gate = self._held("Recovered")
        for name in ("app", "deps"):
            (proj / name / "file.txt").write_text("v2")
        cand = passed(post, gate, "true")
        run(*gate, "accept", cand)
        real, calls = verify.save_candidate, []

        def full_disk(*args):
            calls.append(args)
            if len(calls) == 1:
                raise OSError("no space left")
            return real(*args)
        # Called here, not as a command: the suite may run each command as a process, where no patch reaches.
        with mock.patch.object(verify, "save_candidate", full_disk), self.assertRaises(ValueError) as unrecorded, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            verify.commit(Path(gate[2]).resolve(), Path(gate[3]).resolve(), cand, "land app", within="app")
        assert "landed in app, but the run could not record it" in str(unrecorded.exception), unrecorded.exception
        assert "recover-index" in str(unrecorded.exception), unrecorded.exception
        assert gits["app"]("log", "-1", "--format=%s") == "land app"
        again = attempt(*gate, "commit", cand, "--in=deps", "-m", "land deps")
        assert again.returncode != 0, again
        assert "recover-index" in again.stderr, again
        assert "RECOVERED INDEX" in run(*gate, "recover-index", cand)
        assert "Already committed in app" in run(*gate, "commit", cand, "--in=app", "-m", "again")
        assert "COMMITTED" in run(*gate, "commit", cand, "--in=deps", "-m", "land deps")
        assert self._attention(post)["landed"]["candidate"] == cand

    def test_the_last_commit_of_a_landing_the_run_could_not_record_is_recovered(self):
        """Seen in review 2026-12-25: `landed` was a second write whose failure was only noted, so the recovery record
        went and a repeated `commit` found nothing to do, with the candidate never landed."""
        proj, gits, post, gate = self._held("Last")
        for name in ("app", "deps"):
            (proj / name / "file.txt").write_text("v2")
        cand = passed(post, gate, "true")
        run(*gate, "accept", cand)
        run(*gate, "commit", cand, "--in=app", "-m", "land app")
        real = verify.save_candidate

        def full_disk(run_dir, candidate):
            if candidate.get("landed"):
                raise OSError("no space left")
            return real(run_dir, candidate)
        with mock.patch.object(verify, "save_candidate", full_disk), self.assertRaises(ValueError) as unrecorded, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            verify.commit(Path(gate[2]).resolve(), Path(gate[3]).resolve(), cand, "land deps", within="deps")
        assert "landed in deps, but the run could not record it" in str(unrecorded.exception), unrecorded.exception
        assert gits["deps"]("log", "-1", "--format=%s") == "land deps"
        assert self._attention(post)["landed"] is None
        assert "RECOVERED INDEX" in run(*gate, "recover-index", cand)
        assert self._attention(post)["landed"]["candidate"] == cand

    def test_no_candidate_replaces_one_whose_delivery_has_begun_and_can_still_be_finished(self):
        """Seen in review 2026-12-25: a `prepare` between the commits of two repositories, or before `recover-index`, took
        the candidate off the table, and neither command could finish it."""
        proj, gits, post, gate = self._held("Begun")
        for name in ("app", "deps"):
            (proj / name / "file.txt").write_text("v2")
        cand = passed(post, gate, "true")
        run(*gate, "accept", cand)
        again = (*gate, "prepare", "shared", "--check", "false")  # other checks: never the standing one
        with mock.patch.object(verify, "save_candidate", side_effect=OSError("no space left")), \
                self.assertRaises(ValueError), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            verify.commit(Path(gate[2]).resolve(), Path(gate[3]).resolve(), cand, "land app", within="app")
        pending = attempt(*again)
        assert pending.returncode != 0, pending
        assert "Run `recover-index %s` first" % cand in pending.stderr, pending
        run(*gate, "recover-index", cand)
        between = attempt(*again)
        assert between.returncode != 0, between
        assert "it has landed in app and not yet in deps" in between.stderr, between
        # A report since then ends what the accepted one can take: with `prepare` refused too, the run could go nowhere.
        run(*post, "ready", "w", text="more")
        assert "worker readiness changed" in attempt(*gate, "commit", cand, "--in=deps", "-m", "land deps").stderr
        assert json.loads(run(*again))["previous_candidate"] == cand

    def test_an_edit_staged_before_its_index_mark_is_no_hidden_one(self):
        """Seen in review 2026-12-25: the commit takes it, and `accept` refused it as one no commit would take."""
        proj, gits, post, gate = self._held("Staged")
        (proj / "deps" / "file.txt").write_text("v2")
        gits["deps"]("add", "file.txt")
        gits["deps"]("update-index", "--assume-unchanged", "file.txt")
        cand = passed(post, gate, "true")
        assert "--in=deps" in run(*gate, "accept", cand)
        assert "COMMITTED" in run(*gate, "commit", cand, "--in=deps", "-m", "land deps")
        assert gits["deps"]("show", "HEAD:file.txt") == "v2"
        assert self._attention(post)["landed"]["candidate"] == cand

    def test_work_outside_every_repository_is_named_when_no_repository_changed(self):
        """Seen in review 2026-12-25: with no commit to print, `accept` said nothing of a claimed file no commit takes."""
        proj, gits, post, gate = self._held("Outside")
        (proj / "notes.md").write_text("changed")
        cand = passed(post, gate, "true")
        accepted = run(*gate, "accept", cand)
        assert "Commit with:" not in accepted, accepted
        assert "no commit takes it: tell the user of notes.md" in accepted, accepted
        assert self._attention(post)["landed"]["candidate"] == cand

    def test_what_a_held_repository_ignores_is_no_source(self):
        """Seen 2026-12-24: build output under a folder the nested repository ignores was fingerprinted file by file, so
        six green checks ended dirty and ran again from cold."""
        proj, gits, post, gate = self._held("Ignored")
        (proj / "app" / "file.txt").write_text("v2")
        cand = passed(post, gate, "mkdir -p app/build && date > app/build/out.o")  # the check writes where Git ignores
        accepted = run(*gate, "accept", cand)
        assert accepted.count("Commit with:") == 1, accepted
        assert "--in=app" in accepted, accepted
        assert "--in=deps" not in accepted, accepted
        assert "COMMITTED" in run(*gate, "commit", cand, "--in=app", "-m", "land")
        assert gits["app"]("ls-files") == ".gitignore\nfile.txt"
        entries = {}
        verify.source_digest(proj, entries=entries)
        assert "app/file.txt" in entries, entries
        assert "notes.md" in entries, entries
        assert not [name for name in entries if "build" in name], entries

    def test_a_repository_nested_deeper_takes_a_commit_of_its_own(self):
        """Only the folders directly in the project counted: one deeper was fingerprinted file by file, its ignored
        build output too, and its work was called landed with no commit."""
        proj = self._folder()
        (proj / "libs" / "core").mkdir(parents=True)
        core = engine.repository(proj / "libs" / "core", {".gitignore": "build/\n", "file.txt": "v1"})
        (proj / "libs" / "README").write_text("in no repository")
        _, post, gate = started(proj, "Nested")
        run(*post, "member", "w", "paths=libs")
        run(*post, "member", "v", "role=verifier")
        (proj / "libs" / "core" / "file.txt").write_text("v2")
        cand = passed(post, gate, "mkdir -p libs/core/build && date > libs/core/build/out.o")
        accepted = run(*gate, "accept", cand)
        assert accepted.count("Commit with:") == 1, accepted
        assert "--in=libs/core" in accepted, accepted
        assert "tell the user" not in accepted, accepted  # nothing outside it changed
        assert self._attention(post)["commit_owed"] == cand
        assert "COMMITTED" in run(*gate, "commit", cand, "--in=libs/core", "-m", "land core")
        assert core("show", "HEAD:file.txt") == "v2"
        assert self._attention(post)["landed"]["candidate"] == cand

    def test_what_a_reader_was_pointed_at_is_no_work_outside_the_repositories(self):
        proj = self._folder()
        board, post, _ = started(proj, "Readers")
        run(*post, "member", "w", "paths=notes")
        run(*post, "member", "reader", "writes=0", "paths=docs")
        assert verify.unheld_work(board, proj) == ["notes"], verify.unheld_work(board, proj)

    def test_a_repository_inside_a_held_one_is_that_ones_own(self):
        proj = self._folder()
        for folder in ("app", "app/vendor/lib", "deep/er/tool", ".swarm/run"):
            (proj / folder).mkdir(parents=True)
            engine.repository(proj / folder)
        (proj / "link").symlink_to(proj / "deep" / "er", target_is_directory=True)
        (proj / "broken" / ".git").mkdir(parents=True)  # no repository Git can open
        assert verify.held_repositories(proj) == ["app", "deep/er/tool"]

    def test_an_isolated_plan_is_refused_before_it_is_recorded(self):
        """Such a plan was recorded, and could never make a candidate: the refusal came at the READY that completed the
        team, with the work done."""
        proj, _, post, gate = self._held("Isolated")
        plan = Path(gate[2]) / "verification-plan.json"
        run(*gate, "prepare", "shared", "--when-ready", "--check=true")
        before = plan.read_bytes()
        for flags in ([], ["--baseline-diff"], ["--gate=compile:true"], ["--base=HEAD"], ["--symlink=app"]):
            refused = attempt(*gate, "prepare", "isolated", "--when-ready", "--check=true", *flags)
            assert refused.returncode != 0, (flags, refused)
            assert "the project folder is none and holds several (app, deps)" in refused.stderr, (flags, refused)
            assert "Prepare a shared one instead" in refused.stderr, (flags, refused)
            assert plan.read_bytes() == before, flags

    def test_an_isolated_candidate_prepared_by_hand_is_refused_once_the_team_is_ready(self):
        proj, _, post, gate = self._held("By hand")
        waiting = attempt(*gate, "prepare", "isolated", "--check=true")
        assert "waiting for READY from @w" in waiting.stderr, waiting  # what `run_plan` reads as nothing to prepare yet
        run(*post, "ready", "w", text="done")
        head = engine.git_in(proj / "app")("rev-parse", "HEAD").strip()
        # Called here, not as a command: the suite may run each command as a process, where no patch reaches.
        with mock.patch.object(verify, "inputs", lambda *args, **options: {"w": [1, head]}), \
                self.assertRaises(ValueError) as refused:
            verify.prepare(Path(gate[2]).resolve(), Path(gate[3]).resolve(), "isolated", ["true"])
        assert "Prepare a shared one instead" in str(refused.exception), refused.exception

    def test_no_check_is_measured_at_the_start_and_the_plan_says_what_to_do(self):
        proj, _, post, gate = self._held("Start")
        said = run(*gate, "prepare", "shared", "--when-ready", "--quick-check=date > app/new.txt")
        assert "START CHECK not run: `date > app/new.txt`: the project folder is no Git repository" in said, said
        assert "Run it in the folder yourself before the team starts" in said, said
        assert not (proj / "app" / "new.txt").exists()
        with self.assertRaisesRegex(ValueError, "has no one commit to run the check on"):
            verify.base_checkout(proj, {"path": str(proj), "mode": "shared"})

    def test_the_diff_guards_read_each_held_repository(self):
        """They compared the project folder's own HEAD, so in a folder that is no repository none of them ever ran."""
        proj = self._folder()
        for name in ("app", "deps", "unborn"):
            (proj / name).mkdir()
            engine.repository(proj / name, {"a.py": "def gone():\n    pass\n", "b.py": "from a import gone\n", "test_x.py": "",
                                            "long.txt": "".join("line %d\n" % at for at in range(40))})
        engine.git_in(proj / "unborn")("update-ref", "-d", "HEAD")  # nothing to compare its files with
        _, post, gate = started(proj, "Guards")
        run(*post, "member", "w", "paths=app,deps")
        run(*post, "member", "v", "role=verifier")
        (proj / "app" / "long.txt").write_text("rewritten\n")
        (proj / "deps" / "a.py").write_text("")
        (proj / "deps" / "test_x.py").unlink()
        run(*post, "ready", "w", "--declare=deleted:test_x.py", text="done")
        refused = attempt(*gate, "prepare", "shared", "--check=true")
        assert "@w deps/test_x.py is a test file the candidate deletes" in refused.stderr, refused
        run(*post, "ready", "w", "--declare=deleted:deps/test_x.py", text="done")
        refused = attempt(*gate, "prepare", "shared", "--check=true")
        assert "test_x.py" not in refused.stderr, refused
        assert refused.returncode != 0, refused
        assert "app/long.txt lost 40 of its 40 lines" in refused.stderr, refused
        assert "--declare=rewrite:app/long.txt" in refused.stderr, refused
        assert "in deps: " in refused.stderr, refused
        assert "unborn" not in refused.stderr, refused
        unnamed = attempt(*gate, "prepare", "shared", "--check=true", "--allow=rewrite:long.txt", "--allow=removed:gone")
        assert "--allow rewrite:long.txt names nothing" in unnamed.stderr, unnamed
        allowed = attempt(*gate, "prepare", "shared", "--check=true", "--allow=rewrite:app/long.txt", "--allow=removed:gone")
        assert allowed.returncode == 0, allowed

    def test_what_changed_outside_every_repository_is_named_whoever_claimed_it(self):
        """Only the claimed paths were named: a file nobody claimed changed there, and the candidate landed in silence."""
        proj = self._folder()
        (proj / "app").mkdir()
        engine.repository(proj / "app")
        for name in ("kept.md", "edited.md", "removed.md"):
            (proj / name).write_text("before")
        _, post, gate = started(proj, "Unclaimed")
        run(*post, "member", "w", "paths=app")
        run(*post, "member", "v", "role=verifier")
        (proj / "edited.md").write_text("changed")
        (proj / "removed.md").unlink()
        (proj / "docs").mkdir()
        (proj / "docs" / "new.md").write_text("new")
        cand = passed(post, gate, "true")
        accepted = run(*gate, "accept", cand)
        assert "tell the user of docs/new.md, edited.md, removed.md" in accepted, accepted
        assert "kept.md" not in accepted, accepted


class MovedPushTarget(Folders):
    """The branch a run pushes to gains a commit during the run: it is seen, and the engine merges it once."""

    def _moving(self, check="true"):
        """A shared run with a plan of CHECK in a repository whose main is pushed to `origin`, and @w's work ready."""
        self.root = self._folder()
        self.remote, self.proj = self.root / "remote.git", self.root / "proj"
        engine.git_in(self.root)("init", "-q", "--bare", "-b", "main", str(self.remote))
        self.git = engine.repository(self.proj, {
            "file.txt": "v1\n", "other.txt": "v1\n", "test_a.py": "def test_a():\n    assert True\n\n\ndef test_b():\n    assert True\n"})
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "-u", "origin", "main")
        self.first = self.git("rev-parse", "HEAD")
        self.board, self.post, self.gate = team(self.proj, "Moved")
        self.plan = ("prepare", "shared", "--when-ready", "--check", check)
        run(*self.gate, *self.plan)
        (self.proj / "file.txt").write_text("the run's\n")

    def _push(self, **files):
        """Somebody else's commit of FILES (by stem) on the remote's main: its id."""
        clone = Path(tempfile.mkdtemp(dir=self.root)) / "clone"
        self.git("clone", "-q", str(self.remote), str(clone))
        git = engine.git_in(clone)
        for name, text in files.items():
            (clone / (name + ".txt")).write_text(text)
        git("add", ".")
        git("-c", "user.name=Else", "-c", "user.email=else@example.com", "-c", "commit.gpgsign=false", "commit", "-q",
            "--allow-empty", "-m", "theirs")
        git("push", "-q", "origin", "HEAD:main")
        return git("rev-parse", "HEAD")

    def _record(self):
        return json.loads((self.board / "push-target.json").read_text())

    def _table(self):
        return json.loads((self.board / "verification.json").read_text())

    def _notes(self, words="PUSH TARGET"):
        posts = [json.loads(line) for line in (self.board / "board.jsonl").read_text().splitlines()]
        return [one for one in posts if words in one["text"]]

    def _landed(self):
        """@v passes the candidate on the table and it is accepted and committed: (its id, what `commit` said)."""
        cand = self._table()["candidate"]
        run(*self.post, "verdict", "v", text=passing(run(*self.gate, "test", cand, "v").splitlines()[-1]))
        run(*self.gate, "accept", cand)
        return cand, run(*self.gate, "commit", cand, "-m", "land")

    def _owed(self, **files):
        """A run whose work landed after somebody else pushed FILES: (their commit, the candidate, what `commit` said)."""
        self._moving()
        theirs = self._push(**files)
        run(*self.post, "ready", "w", text="done")
        return (theirs, *self._landed())

    def _merge(self, cand):
        return attempt(*self.gate, "merge", cand, "-m", "Take in main")

    def test_the_plan_records_the_target_and_its_head_and_a_later_plan_keeps_them(self):
        self._moving()
        record = self._record()
        self.assertEqual((record["remote"], record["ref"], record["head"]), ("origin", "refs/heads/main", self.first))
        self._push(other="theirs\n")
        run(*self.gate, *self.plan)
        self.assertEqual(self._record()["head"], self.first)

    def test_a_target_is_where_git_itself_pushes_the_branch_and_none_where_it_names_no_one_place(self):
        self._moving()
        self.git("push", "-q", "origin", "main:release")
        self.git("fetch", "-q", "origin")
        self.git("switch", "-q", "-c", "topic", "--track", "origin/release")
        # Under Git's default a branch named otherwise than its upstream is pushed nowhere: no guess is made of it.
        self.assertIn("Git names no one branch", verify.find_target(self.proj)["why"])
        self.assertNotIn("ref", verify.find_target(self.proj))
        # Seen 2027-01-02: the one setting that makes that upstream the target is named, with whose it is to run, since
        # the guard refuses it to the leader that the plan speaks to.
        self.assertEqual(verify.find_target(self.proj)["renamed"], "release")
        (self.board / "push-target.json").unlink()
        said = run(*self.gate, *self.plan)
        self.assertIn("Its upstream origin/release has another name", said)
        self.assertIn("To make it the target: `git config push.default upstream`, which is the user's to run while the run is open "
                      "(the guard refuses it to everyone in the run). The run goes on", said)
        self.git("config", "push.default", "upstream")
        self.assertEqual(verify.find_target(self.proj)["ref"], "refs/heads/release")
        self.git("config", "push.default", "current")  # under its own name, whatever its upstream is
        own = dict(branch="refs/heads/topic", remote="origin", ref="refs/heads/topic", head="")
        self.assertEqual(verify.find_target(self.proj), own)
        self.git("push", "-q", "origin", "topic:other/topic")
        self.assertEqual(verify.find_target(self.proj), own)  # another ref with the same tail is not it
        self.git("push", "-q", "origin", "topic")
        self.assertEqual(verify.find_target(self.proj), {**own, "head": self.first})
        self.git("config", "push.default", "upstream")
        self.assertEqual(verify.find_target(self.proj), {**own, "ref": "refs/heads/release", "head": self.first})
        self.git("config", "push.default", "nothing")
        self.assertNotIn("ref", verify.find_target(self.proj))
        self.git("config", "remote.origin.push", "refs/heads/topic:refs/heads/staging")  # the remote's own mapping comes first
        self.assertEqual(verify.find_target(self.proj), {**own, "ref": "refs/heads/staging"})
        self.git("config", "remote.pushDefault", "fork")
        self.assertNotIn("remote", verify.find_target(self.proj))  # a remote with no URL
        self.git("switch", "-q", "--detach")
        self.assertIn("on no branch", verify.find_target(self.proj)["why"])

    def test_a_target_is_the_one_ref_a_dry_run_of_the_push_names_or_none(self):
        """`git push --dry-run` is the oracle: a ref is recorded only where it names that one, in one repository. It runs the
        pre-push hook, so the engine never asks it."""
        root = self._folder()
        make = engine.git_in(root)
        for name in ("origin", "fork"):
            make("init", "-q", "--bare", "-b", "main", str(root / (name + ".git")))
        git = engine.repository(root / "proj")
        for name in ("origin", "fork"):
            git("push", "-q", str(root / (name + ".git")), "main:main", "main:topic")
        git("switch", "-q", "-c", "topic")
        git("commit", "-q", "--allow-empty", "-m", "more")
        git("remote", "add", "fork", str(root / "fork.git"))
        config = root / "proj" / ".git" / "config"
        bare = config.read_text()
        head, usual, custom = "refs/heads/", "+refs/heads/*:refs/remotes/origin/*", "+refs/heads/*:refs/remotes/origin/upstream/*"
        one = "refs/heads/topic:refs/heads/staging"
        collide = [("remote.origin.fetch", "+refs/heads/%s:refs/remotes/origin/x" % name) for name in ("main", "topic")]
        several, unnamed = "more than one destination", "Git names no one branch"

        def pushes(*refspecs, fetch=usual):
            return [("remote.origin.fetch", fetch)] + [("remote.origin.push", refspec) for refspec in refspecs]
        # (settings, the upstream's branch, the branch the push goes to or why none is recorded, the remote)
        cases = [([("remote.origin.fetch", fetch), ("push.default", mode)], merge, wanted, "origin")
                 for fetch in (usual, custom) for merge in ("topic", "main") for mode, wanted in (
                     ("simple", "topic" if merge == "topic" else unnamed), ("current", "topic"), ("upstream", merge),
                     ("tracking", merge), ("matching", "topic"), ("nothing", unnamed))]
        cases += [(pushes(*given), "topic", wanted, "origin") for given, wanted in (
            ((one,), "staging"), (("+refs/heads/*:refs/heads/x/*",), "x/topic"), (("refs/heads/main:refs/heads/main", one), "staging"),
            (("refs/heads/*:refs/heads/*", "^refs/heads/main"), "topic"), (("refs/heads/*:refs/heads/*", "^refs/heads/topic"), unnamed),
            ((one, "refs/heads/topic:refs/heads/backup"), several), (("refs/heads/*:refs/heads/x/*", one), several),
            ((":", one), several), (("HEAD:refs/heads/backup", one), several), (("topic:backup", one), several),
            (("refs/heads/topic:staging",), unnamed), (("refs/heads/*:refs/for/*",), unnamed), (("refs/heads/main:refs/heads/main",), unnamed))]
        cases += [([*pushes(), *more], merge, wanted, remote) for more, merge, wanted, remote in (
            ([("remote.origin.url", str(root / "fork.git"))], "topic", several, "origin"),
            ([("remote.origin.pushurl", str(root / (name + ".git"))) for name in ("origin", "fork")], "topic", several, "origin"),
            ([("remote.origin.url", str(root / "fork.git")), ("remote.origin.pushurl", str(root / "origin.git"))], "topic", "topic", "origin"),
            ([("push.default", "current"), ("branch.topic.pushRemote", "fork")], "main", "topic", "fork"),
            ([("remote.pushDefault", "fork")], "main", "topic", "fork"),
            ([("push.default", "upstream"), ("remote.pushDefault", "fork")], "topic", unnamed, "fork"),
            ([("push.default", "upstream"), ("branch.topic.merge", "refs/heads/more")], "main", unnamed, "origin"),
            ([("push.default", "upstream"), ("remote.origin.mirror", "true")], "main", unnamed, "origin"))]
        cases += [(collide, "main", unnamed, "origin"), ([*collide, ("push.default", "current")], "main", "topic", "origin")]
        for given, merge, wanted, remote in cases:
            config.write_text(bare)
            for key, value in [("remote.origin.url", str(root / "origin.git")), ("branch.topic.remote", "origin"),
                               ("branch.topic.merge", head + merge), *given]:
                git("config", "--add", key, value)
            with self.subTest(given=given, merge=merge):
                found = verify.find_target(root / "proj")
                if wanted in (several, unnamed):
                    self.assertNotIn("ref", found)
                    self.assertIn(wanted, found["why"])
                    continue
                self.assertEqual((found.get("remote"), found.get("ref")), (remote, head + wanted), found)
                said = git("push", "--dry-run", "--porcelain").splitlines()
                self.assertEqual([line for line in said if line.startswith("To ")], ["To %s" % (root / (remote + ".git"))])
                refs = [line.split("\t")[1].split(":") for line in said if line.count("\t") >= 2]
                self.assertEqual([to for source, to in refs if source in ("HEAD", head + "topic")], [head + wanted])

    def test_a_push_target_that_a_legacy_remotes_file_names_is_not_checked(self):
        self._moving()
        self.git("config", "--remove-section", "remote.origin")
        (self.proj / ".git" / "remotes").mkdir()
        (self.proj / ".git" / "remotes" / "origin").write_text(
            "URL: %s\nPush: refs/heads/main:refs/heads/one\nPush: refs/heads/main:refs/heads/two\n" % self.remote)
        self.assertNotIn("ref", verify.find_target(self.proj))

    def test_prepare_says_on_the_board_that_the_target_moved_and_says_it_once(self):
        self._moving()
        theirs = self._push(other="theirs\n")
        run(*self.post, "ready", "w", text="done")
        last = self._record()["last"]
        self.assertEqual((last["at"], last["state"], last["head"]), ("prepare", "moved", theirs))
        note, = self._notes()
        self.assertIn("MOVED: origin refs/heads/main was at %s" % self.first[:12], note["text"])
        self.assertEqual((note["agent"], note["to"], note["ask"]), ("coordinator", ["coordinator"], False))
        self.assertNotIn("owed", self._record(), "nothing is accepted yet")
        (self.proj / "file.txt").write_text("the run's again\n")
        run(*self.post, "ready", "w", text="done")
        self.assertEqual(len(self._notes()), 1)

    def test_a_target_that_did_not_move_is_no_news_and_the_runs_own_push_is_no_move(self):
        self._moving()
        run(*self.post, "ready", "w", text="done")
        self.assertEqual(self._record()["last"]["state"], "not moved")
        cand, _ = self._landed()
        self.git("push", "-q", "origin", "main")
        self.assertIn("Nothing to commit", run(*self.gate, "commit", cand, "-m", "land"))
        self.assertEqual((self._record()["last"]["at"], self._record()["last"]["state"]), ("commit", "not moved"))
        self.assertEqual(self._notes(), [])
        self.assertIn("nothing to merge", self._merge(cand).stderr)

    def test_an_unreadable_remote_is_not_checked_and_stops_nothing(self):
        self._moving()
        self.remote.rename(self.root / "gone.git")
        run(*self.post, "ready", "w", text="done")
        self.assertEqual(self._record()["last"]["state"], "not checked")
        note, = self._notes()
        self.assertIn("not checked: origin refs/heads/main: the remote could not be read", note["text"])
        self.assertNotIn(str(self.remote), note["text"])
        cand, said = self._landed()
        self.assertIn("COMMITTED", said)
        self.assertIn("not checked (the remote could not be read)", self._merge(cand).stderr)

    def test_a_branch_that_names_no_remote_beside_one_is_told_once_how_to_be_watched(self):
        # Seen 2026-12-30: the work of a run went out by `git push origin HEAD:<another name>`, the branch had no
        # upstream, and "not checked" was recorded seven times where nobody read it.
        self._moving()
        self.git("push", "-q", "origin", "main:other")
        self.git("checkout", "-q", "-b", "local-name")
        (self.board / "push-target.json").unlink()
        said = run(*self.gate, *self.plan)
        self.assertIn("PUSH TARGET not checked: the branch has no remote to push to, though the repository has the remote origin.", said)
        self.assertIn("`git branch --set-upstream-to=<remote>/<branch>`, which is the leader's to run, and where the two names "
                      "differ `git config push.default upstream`, which is the user's to run while the run is open", said)
        self.assertNotIn("PUSH TARGET", run(*self.gate, *self.plan))
        run(*self.post, "ready", "w", text="done")  # a comparison writes the record again, and is no reason to say it twice
        self.assertNotIn("PUSH TARGET", run(*self.gate, *self.plan))
        # What it names is read: the upstream, of another name, that Git is told to push to.
        self.git("fetch", "-q", "origin")
        self.git("branch", "-q", "--set-upstream-to=origin/other")
        self.git("config", "push.default", "upstream")
        self.assertNotIn("PUSH TARGET", run(*self.gate, *self.plan))
        self.assertEqual((self._record()["ref"], self._record()["head"]), ("refs/heads/other", self.first))
        # A repository with no remote at all has nowhere to push, and is told nothing.
        self.git("checkout", "-q", "-b", "alone")
        self.git("remote", "remove", "origin")
        (self.board / "push-target.json").unlink()
        self.assertNotIn("PUSH TARGET", run(*self.gate, *self.plan))

    def test_a_push_setting_that_names_no_remote_is_to_be_cleared_before_the_upstream_advice_works(self):
        self._moving()
        self.git("push", "-q", "origin", "main:other")
        self.git("fetch", "-q", "origin")
        address = "https://example.invalid/gone.git"  # Git takes a URL there too, which may hold a credential: only the key is said
        for number, given in enumerate(({"branch.%s.pushRemote": "gone"}, {"remote.pushDefault": address},
                                        {"branch.%s.pushRemote": "gone", "remote.pushDefault": "gone"})):
            branch = "local-%d" % number
            stale = {key.replace("%s", branch): value for key, value in given.items()}
            with self.subTest(stale=stale):
                self.git("checkout", "-q", "-b", branch, "--no-track", "origin/main")
                for key, value in stale.items():
                    self.git("config", key, value)
                said = run(*self.gate, *self.plan)
                self.assertIn("clear or correct %s (" % " and ".join(stale), said)
                self.assertNotIn("example.invalid", said + (self.board / "push-target.json").read_text())
                run(*self.post, "ready", "w", text="done")
                self.assertNotIn("PUSH TARGET", run(*self.gate, *self.plan))
                # The advice on the upstream is not enough alone, and is once each setting named is gone.
                self.git("branch", "-q", "--set-upstream-to=origin/other")
                self.git("config", "push.default", "upstream")
                self.assertNotIn("ref", verify.find_target(self.proj))
                for key in stale:
                    self.git("config", "--unset", key)
                self.assertEqual(verify.find_target(self.proj)["ref"], "refs/heads/other")
        # One set after the first notice is news, and one that names a remote is none of these.
        self.git("checkout", "-q", "-b", "late", "--no-track", "origin/main")
        self.assertNotIn("clear or correct", run(*self.gate, *self.plan))
        self.git("config", "branch.late.pushRemote", "gone")
        self.git("config", "remote.pushDefault", "origin")
        self.assertIn("clear or correct branch.late.pushRemote (", run(*self.gate, *self.plan))

    def test_a_plan_made_with_no_readable_remote_goes_on_and_never_reads_as_unmoved(self):
        self._moving()
        (self.board / "push-target.json").unlink()
        away = self.root / "gone.git"
        self.remote.rename(away)
        self.assertIn("PUSH TARGET not checked", run(*self.gate, *self.plan))
        away.rename(self.remote)
        run(*self.post, "ready", "w", text="done")
        self.assertEqual(self._record()["last"]["state"], "not checked")
        self.assertEqual(len(self._notes()), 1)

    def test_a_remote_that_never_answers_is_ended_with_what_it_started(self):
        self._moving()
        pid = self.root / "pid"
        script = self.root / "ssh"
        script.write_text("#!/bin/sh\nsleep 60 &\necho $! > %s\nwait\n" % shlex.quote(str(pid)))
        script.chmod(0o755)
        self.git("config", "core.sshCommand", shlex.quote(str(script)))  # Git runs it in a shell
        self.git("remote", "set-url", "origin", "ssh://nowhere.invalid/x.git")
        with mock.patch.object(verify, "REMOTE_TIMEOUT", 3.0):
            self.assertEqual(verify.moved_target(self.proj, self._record())[0], "not checked")
        self.assertTrue(pid.exists(), "ssh never started, so nothing was there to end")
        self.assertFalse(engine.outlives(pid, 5))

    def test_the_final_checks_compare_first(self):
        self._moving()
        run(*self.post, "ready", "w", text="done")
        cand = self._table()["candidate"]
        theirs = self._push(other="theirs\n")
        record = {**self._table(), "final_checks": ["true"], "final_classes": ["unit"], "detached": True}
        (self.board / "verification.json").write_text(json.dumps(record))
        token = DetachedChecks._queue(self.board, tier="final")
        seen = []
        with mock.patch.object(verify, "run_checks", side_effect=lambda *a, **k: seen.append(self._record()["last"]) or ([], None)), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(Exception):
            verify.detached_checks(self.board, self.proj, cand, token)
        self.assertEqual([(one["at"], one["state"], one["head"]) for one in seen], [("final-checks", "moved", theirs)])
        self.assertEqual(len(self._notes()), 1)

    def test_the_merge_is_a_new_candidate_that_is_checked_reviewed_and_landed_without_a_close(self):
        theirs, cand, said = self._owed(other="theirs\n")
        landed = self.git("rev-parse", "HEAD")
        self.assertEqual(self._record()["owed"], {"candidate": cand, "commit": landed, "remote": "origin", "ref": "refs/heads/main",
                                                  "head": theirs})
        self.assertIn(" merge %s -m " % cand, said)
        done = self._merge(cand)
        self.assertEqual(done.returncode, 0, done.stderr)
        made = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("log", "-1", "--format=%P %s"), "%s %s Take in main" % (landed, theirs))
        self.assertEqual(((self.proj / "file.txt").read_text(), (self.proj / "other.txt").read_text()), ("the run's\n", "theirs\n"))
        self.assertEqual(self.git("status", "--porcelain", "--", ":!.swarm"), "")
        self.assertFalse((self.board / "integration-merge").exists())
        table = self._table()
        self.assertNotEqual(table["candidate"], cand)
        self.assertFalse(table.get("accepted"))
        self.assertFalse(table.get("verified_by"))
        self.assertEqual(table["merged"]["commit"], made)
        self.assertNotIn("owed", self._record())
        tested = run(*self.gate, "test", table["candidate"], "v")
        self.assertIn("git diff %s %s" % (landed[:12], made[:12]), tested)
        again, said = self._landed()
        self.assertEqual(again, table["candidate"])
        self.assertIn("Nothing to commit", said)
        self.assertEqual(self._table()["landed"], made)
        self.assertFalse(json.loads((self.board / "members.json").read_text()).get("closed"))
        self.git("push", "-q", "origin", "main")  # whoever pushes finds it a fast-forward
        self._push(other="again\n")
        run(*self.gate, "commit", again, "-m", "land")
        self.assertIn("nothing has changed since", run(*self.post, "dispatch"))
        self.assertIn("one merge already", self._notes()[-1]["text"])
        self.assertNotIn("owed", self._record())
        second = self._merge(again)
        self.assertEqual(second.returncode, 1)
        self.assertIn("made its one merge already", second.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), made)
        (self.proj / "file.txt").write_text("a follow-up\n")
        run(*self.post, "post", "coordinator", "--brief=w", "--ask", text="@w more")
        run(*self.post, "ready", "w", text="done")
        self.assertNotEqual(self._table()["candidate"], again)
        self.assertNotIn("merged", self._table(), "the follow-up is not that merge's candidate")

    def test_a_push_that_arrives_as_the_checkout_moves_is_said_at_the_next_prepare(self):
        """The remote is verified immediately before the checkout moves, and nothing holds it there."""
        theirs, cand, _ = self._owed(other="theirs\n")
        real, later = verify.git, [""]

        def pushed_first(project, *args, **kwargs):
            if args[:2] == ("merge", "--ff-only"):
                later[0] = self._push(late="later\n")
            return real(project, *args, **kwargs)
        with mock.patch.object(verify, "git", side_effect=pushed_first), contextlib.redirect_stdout(io.StringIO()):
            verify.merge_target(self.board, self.proj, cand, "Take in main")
        self.assertEqual(self._record()["merged"]["head"], theirs)
        run(*self.post, "dispatch")
        last = self._record()["last"]
        self.assertEqual((last["at"], last["state"], last["head"]), ("prepare", "moved", later[0]))
        note = self._notes()[-1]
        self.assertIn("is at %s" % later[0][:12], note["text"])
        self.assertIn("one merge already: tell the leader", note["text"])
        self.assertEqual(note["to"], ["coordinator"])

    def test_the_users_own_squash_setting_does_not_reach_the_merge(self):
        _, cand, _ = self._owed(other="theirs\n")
        self.git("config", "branch.main.mergeOptions", "--squash")
        done = self._merge(cand)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), self._record()["merged"]["commit"])

    def test_a_merge_the_checkout_does_not_stand_on_is_not_recorded(self):
        _, cand, _ = self._owed(other="theirs\n")
        landed, hook = self.git("rev-parse", "HEAD"), self.proj / ".git" / "hooks" / "post-merge"
        hook.parent.mkdir(exist_ok=True)
        # The merge in the throwaway checkout runs it too, on a detached HEAD: only the user's own branch is moved.
        hook.write_text("#!/bin/sh\ngit symbolic-ref -q HEAD >/dev/null && git reset -q --hard %s\nexit 0\n" % landed)
        hook.chmod(0o755)
        self.assertIn("no merge is recorded", self._merge(cand).stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), landed)
        self.assertNotIn("merged", self._record())
        hook.unlink()
        self.assertEqual(self._merge(cand).returncode, 0, "the run still has its one merge")

    def test_a_merge_that_changes_no_file_is_a_new_candidate_too(self):
        _, cand, _ = self._owed()
        self.assertEqual(self._merge(cand).returncode, 0)
        self.assertNotEqual(self._table()["candidate"], cand)

    def test_what_the_target_changed_is_no_work_of_the_runs(self):
        """A commit of the target that takes a test away is no reason to refuse the candidate of the merge."""
        self._moving()
        clone = self.root / "clone"
        self.git("clone", "-q", str(self.remote), str(clone))
        git = engine.git_in(clone)
        git("rm", "-q", "test_a.py")
        git("-c", "user.name=Else", "-c", "user.email=else@example.com", "commit", "-q", "-m", "theirs")
        git("push", "-q", "origin", "main")
        run(*self.post, "ready", "w", text="done")
        cand, _ = self._landed()
        done = self._merge(cand)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotEqual(self._table()["candidate"], cand)

    def test_a_check_the_merge_broke_did_not_fail_before_it(self):
        check = "grep -q v1 other.txt"
        self._moving(check=check)
        self._push(other="theirs\n")
        run(*self.post, "ready", "w", text="done")
        cand, _ = self._landed()
        self.assertEqual(self._merge(cand).returncode, 0)
        table = self._table()
        log = self.board / "checks" / "x.log"
        log.parent.mkdir(exist_ok=True)
        log.write_text("other.txt\n")
        result = {"command": check, "reason": "exit", "returncode": 1, "exit": 1, "log": str(log)}
        with mock.patch.object(verify, "same_on_base", return_value={}) as measured, \
                mock.patch.object(verify, "unattributed", return_value="unchanged-file"):
            verify.same_on_start(self.board, self.proj, table, [result], 30, time.monotonic() + 60, None)
        self.assertEqual(measured.call_args[0][2]["base"], table["merged"]["onto"])

    def test_a_final_check_the_merge_broke_is_not_waived(self):
        _, cand, _ = self._owed(other="theirs\n")
        self.assertEqual(self._merge(cand).returncode, 0)
        cand = self._table()["candidate"]
        record = {**self._table(), "final_checks": ["grep -q v1 other.txt"], "final_classes": ["unit"], "detached": True}
        (self.board / "verification.json").write_text(json.dumps(record))
        with contextlib.redirect_stdout(io.StringIO()):
            verify.detached_checks(self.board, self.proj, cand, DetachedChecks._queue(self.board))
            (self.board / "verification.json").write_text(json.dumps({**self._table(), "first_check": self._table()["check"]}))
            verify.detached_checks(self.board, self.proj, cand, DetachedChecks._queue(self.board, tier="final"))
        check = self._table()["check"]
        self.assertEqual((check["tier"], check["state"], check["results"][0]["reason"]), ("final", "code-failure", "exit"), check)

    def test_a_conflict_stops_with_nothing_half_merged_and_goes_to_the_leader(self):
        theirs, cand, _ = self._owed(file="theirs\n")
        state = json.loads((self.board / "members.json").read_text())
        state.setdefault("policy", {})["coordinator"] = "agent"
        (self.board / "members.json").write_text(json.dumps(state))
        landed, table = self.git("rev-parse", "HEAD"), self._table()
        done = self._merge(cand)
        self.assertEqual(done.returncode, 1)
        self.assertIn("conflicts in file.txt", done.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), landed)
        self.assertEqual(self.git("status", "--porcelain", "--", ":!.swarm"), "")
        self.assertFalse(verify.operation_open(self.proj))
        self.assertFalse((self.board / "integration-merge").exists())
        self.assertNotIn("integration-merge", self.git("worktree", "list"))
        self.assertEqual(self._table(), table)
        record = self._record()
        self.assertEqual(record["conflict"], {"head": theirs, "commit": landed, "files": ["file.txt"]})
        self.assertNotIn("owed", record)
        post, = self._notes("conflicts in")
        self.assertEqual((post["to"], post["ask"]), (["lead"], True))
        again = self._merge(cand)  # it is the leader's now: no second try, no second post
        self.assertIn("the leader has it", again.stderr)
        self.assertEqual(len(self._notes("conflicts in")), 1)

    def test_a_merge_stopped_after_the_checkout_moved_is_taken_up_again(self):
        theirs, cand, _ = self._owed(other="theirs\n")
        with mock.patch.object(verify, "adopt_merge", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            verify.merge_target(self.board, self.proj, cand, "Take in main")
        made = self.git("rev-parse", "HEAD")
        self.assertNotIn("merged", self._record())
        self.assertEqual(verify.compare_target(self.board, self.proj, "prepare", self._table())["making"]["commit"], made)
        done = self._merge(cand)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), made)
        self.assertEqual((self._record()["merged"]["commit"], self._record()["merged"]["head"]), (made, theirs))
        self.assertEqual(json.loads((self.board / "members.json").read_text())["start"], made)

    def test_another_branch_at_the_same_commit_does_not_take_the_merge(self):
        _, cand, _ = self._owed(other="theirs\n")
        landed, real = self.git("rev-parse", "HEAD"), verify.build_merge

        def then_switched(*args):
            made = real(*args)
            self.git("switch", "-q", "-c", "elsewhere")
            return made
        with mock.patch.object(verify, "build_merge", side_effect=then_switched), self.assertRaises(ValueError) as refused:
            verify.merge_target(self.board, self.proj, cand, "Take in main")
        self.assertIn("not on refs/heads/main, the branch of the plan", str(refused.exception))
        self.assertEqual((self.git("rev-parse", "HEAD"), "merged" in self._record()), (landed, False))
        # stopped once the checkout moved, and found on another branch at that commit: not this run's merge until it is back
        self.git("switch", "-q", "main")
        with mock.patch.object(verify, "adopt_merge", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            verify.merge_target(self.board, self.proj, cand, "Take in main")
        self.git("switch", "-q", "-c", "aside")
        self.assertFalse(verify.finish_merge(self.board, self.proj))
        self.assertNotIn("merged", self._record())
        self.git("switch", "-q", "main")
        self.assertEqual(self._merge(cand).returncode, 0)
        self.assertIn("merged", self._record())

    def test_a_merge_stopped_in_its_own_checkout_is_begun_again(self):
        _, cand, _ = self._owed(other="theirs\n")
        self.git("worktree", "add", "-q", "--detach", str(self.board / "integration-merge"))
        self.assertEqual(self._merge(cand).returncode, 0)

    def test_the_merge_is_refused_while_the_state_does_not_allow_it(self):
        self._moving()
        self._push(other="theirs\n")
        run(*self.post, "ready", "w", text="done")
        cand = self._table()["candidate"]
        self.assertIn("not accepted and committed", self._merge(cand).stderr)
        cand, _ = self._landed()
        head = self.git("rev-parse", "HEAD")
        (self.proj / "other.txt").write_text("in the way\n")
        self.assertIn("no commit has: other.txt", self._merge(cand).stderr)
        self.git("checkout", "-q", "--", "other.txt")
        log = (self.board / "events.jsonl").read_bytes()
        board_module.event(str(self.board), "step", actor="v")
        self.assertIn("@v may be at work", self._merge(cand).stderr)
        (self.board / "events.jsonl").write_bytes(b"torn\n")
        self.assertIn("cannot be read", self._merge(cand).stderr)
        (self.board / "events.jsonl").write_bytes(log)
        kept = (self.board / "push-target.json").read_bytes()
        (self.board / "push-target.json").write_text("{")
        self.assertIn("nothing to merge: plan again once the remote can be read", self._merge(cand).stderr)
        (self.board / "push-target.json").write_bytes(kept)
        self.git("switch", "-q", "-c", "elsewhere")
        self.assertIn("not on refs/heads/main", self._merge(cand).stderr)
        self.git("switch", "-q", "main")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        # the comparison made on the other branch took the owed merge away: `commit` again asks anew
        run(*self.gate, "commit", cand, "-m", "land")
        self.assertEqual(self._merge(cand).returncode, 0)

    def test_a_target_that_moves_on_while_the_merge_is_made_is_not_merged_stale_and_spends_no_merge(self):
        _, cand, _ = self._owed(other="theirs\n")
        landed, later = self.git("rev-parse", "HEAD"), [""]
        for step in ("compare_target", "build_merge"):  # before the fetch, and between the merge and the checkout's move
            real = getattr(verify, step)

            def then_pushed(*args, real=real, step=step):
                answer = real(*args)
                later[0] = self._push(**{step: "later\n"})
                return answer
            with mock.patch.object(verify, step, side_effect=then_pushed), self.assertRaises(ValueError) as refused, \
                    mock.patch.object(verify, "adopt_merge") as adopted, \
                    mock.patch.object(verify, "remote_heads", wraps=verify.remote_heads) as asked:
                verify.merge_target(self.board, self.proj, cand, "Take in main")
            # the head that was fetched is refused before any merge is built; the other after one was, before the checkout moves
            self.assertEqual((adopted.called, asked.call_count), (False, 1 if step == "compare_target" else 2))
            self.assertIn("moved on to %s while the merge was made" % later[0][:12], str(refused.exception))
            self.assertEqual((self.git("rev-parse", "HEAD"), "merged" in self._record()), (landed, False))
        done = self._merge(cand)  # it compares anew, and merges the head the remote holds now
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self._record()["merged"]["head"], later[0])

    def test_a_record_of_another_shape_is_read_as_none(self):
        _, cand, _ = self._owed(other="theirs\n")
        good = self._record()
        for broken in ({"ref": "refs/heads/main"}, {**good, "head": 7}, {**good, "owed": {"candidate": cand}}, {**good, "merged": "yes"},
                       {**good, "conflict": {"head": "a", "commit": "b", "files": "x"}}, {**good, "last": []}):
            (self.board / "push-target.json").write_text(json.dumps(broken))
            self.assertEqual(verify.target_record(self.board), {}, broken)
            self.assertEqual(verify.compare_target(self.board, self.proj, "prepare", self._table()), {}, broken)
            self.assertIn("no push target is on record", self._merge(cand).stderr, broken)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_rewritten_target_is_not_merged(self):
        self._moving()
        clone = self.root / "clone"
        self.git("clone", "-q", str(self.remote), str(clone))
        git = engine.git_in(clone)
        git("-c", "user.name=Else", "-c", "user.email=else@example.com", "commit", "-q", "--amend", "-m", "rewritten")
        git("push", "-q", "--force", "origin", "main")
        run(*self.post, "ready", "w", text="done")
        cand, _ = self._landed()
        self._is_the_leaders(cand, "was rewritten during the run")

    def _is_the_leaders(self, cand, why):
        """The merge of CAND is refused for WHY for good: it is owed no more, told once, and closes no run by its policy."""
        self.assertEqual(self._record()["owed"]["candidate"], cand)
        head = self.git("rev-parse", "HEAD")
        self.assertIn(why, self._merge(cand).stderr)
        self.assertNotIn("owed", self._record())
        self.assertEqual(len(self._notes(why)), 1)
        self.assertIn("the leader has it", self._merge(cand).stderr)
        self.assertEqual(len(self._notes(why)), 1)
        state = json.loads((self.board / "members.json").read_text())
        state.setdefault("policy", {})["close"] = "preapproved"
        (self.board / "members.json").write_text(json.dumps(state))
        said = run(*self.gate, "commit", cand, "-m", "land")
        self.assertIn("how this work lands is the leader's to say", said)
        self.assertNotIn("closed: by", said)
        self.assertNotIn("owed", self._record())
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_a_target_that_brings_a_submodule_is_the_leaders(self):
        self._moving()
        clone = self.root / "clone"
        self.git("clone", "-q", str(self.remote), str(clone))
        git = engine.git_in(clone)
        git("update-index", "--add", "--cacheinfo", "160000,%s,vendor" % self.first)
        git("-c", "user.name=Else", "-c", "user.email=else@example.com", "commit", "-q", "-m", "theirs")
        git("push", "-q", "origin", "main")
        run(*self.post, "ready", "w", text="done")
        cand, _ = self._landed()
        self._is_the_leaders(cand, "change vendor, a submodule")
        self.assertEqual(self._record()["conflict"]["files"], ["vendor"])

    def test_a_conflict_keeps_a_preapproved_close_waiting(self):
        _, cand, _ = self._owed(file="theirs\n")
        self._is_the_leaders(cand, "conflicts in file.txt")

    def test_an_owed_merge_keeps_a_preapproved_close_waiting(self):
        def preapproved(proj, title):
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", title, "detached_checks=off",
                             "close=preapproved")).resolve()
            return board, [sys.executable, SCRIPTS / "board.py", board], [sys.executable, SCRIPTS / "verify.py", board, proj]
        with mock.patch.dict(globals(), started=preapproved):
            _, cand, said = self._owed(other="theirs\n")
        self.assertNotIn("closed: by", said)
        self.assertEqual(self._merge(cand).returncode, 0)
        self.assertIn("closed: by the run's policy", self._landed()[1])

    def test_an_isolated_run_is_told_and_its_merge_refused(self):
        self._moving()
        record = {**self._record(), "last": {"state": "moved", "head": "b" * 40, "why": ""}}
        self.assertIn("in a shared run alone", verify.target_news(record, {"mode": "isolated"}))
        (self.board / "verification.json").write_text(json.dumps({"candidate": "c1", "project": str(self.proj), "mode": "isolated",
                                                                  "path": str(self.proj)}))
        with mock.patch.object(verify, "candidate_for", return_value={"candidate": "c1", "mode": "isolated"}), \
                self.assertRaisesRegex(ValueError, "in a shared run alone"):
            verify.merge_target(self.board, self.proj, "c1", "m")


if __name__ == "__main__":
    unittest.main()
