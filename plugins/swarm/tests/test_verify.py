#!/usr/bin/env python3
"""Exercise the verification gate against temporary Git repositories."""
import sys

sys.dont_write_bytecode = True  # a test run leaves no __pycache__ in the plugin folder
from pathlib import Path
import contextlib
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

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "swarm" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402

if typing.TYPE_CHECKING:
    import types

# A fixture's Git commands reach the temporary repository, whatever repository a hook that runs the tests is in.
# A hermetic global config the runner sets is kept: without it the owner's own hooks and signing reach the fixtures.
NO_GIT_ENV = {key: value for key, value in os.environ.items()
              if not key.startswith("GIT_") or key in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}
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
    if len(args) > 1 and args[0] == sys.executable and str(args[1]) == engine.BOARD:
        args = (*args[:2], *engine.asking(args[2:]))  # a post or report says whether it asks, as the runner does
    result = subprocess.run(args, cwd=cwd, input=text, text=True, capture_output=True, env=env)
    assert (result.returncode == 0) == ok, (args, result.stdout, result.stderr)
    return result.stdout.strip()


def verifier_now(board, name="v"):
    """NAME, or the successor the board registered in its place: since 0.8.0 a verifier is fresh for one candidate, and
    its fail or blocked verdict retires it with the next one's slot standing in its place."""
    members = json.loads((Path(board) / "members.json").read_text())["members"]
    seen = set()
    while name in members and members[name].get("killed") and members[name].get("replaced_by") and name not in seen:
        seen.add(name)
        name = members[name]["replaced_by"]
    return name


def scenario():
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp)
        def git(*args, cwd=project):
            return run("git", *args, cwd=cwd)
        git("init", "-b", "main")
        git("config", "user.name", "Swarm Test")
        git("config", "user.email", "swarm@example.invalid")
        git("config", "commit.gpgsign", "false")
        (project / "left").write_text("0")
        (project / "right").write_text("0")
        (project / "package").mkdir()
        (project / "package" / "flag").write_text("no")
        git("add", ".")
        git("commit", "-m", "Initial")
        base = git("rev-parse", "HEAD")
        board = run(sys.executable, SCRIPTS / "board.py", project / ".swarm" / "demo", "init", "Test", "detached_checks=off")

        def post(*args, text=None, ok=True):
            return run(sys.executable, SCRIPTS / "board.py", board, *args, text=text, ok=ok)

        def gate(*args, ok=True):
            return run(sys.executable, SCRIPTS / "verify.py", board, project, *args, ok=ok)

        def verifier():
            """The verifier the run holds now: a landing retires the one that passed, so the next review takes a fresh
            one, under the successor the board registered or a name of its own."""
            members = json.loads(Path(board, "members.json").read_text())["members"]
            live = [name for name, entry in members.items()
                    if entry.get("role") == "verifier" and not entry.get("killed")]
            if live:
                return live[-1]
            number = 2
            while "verifier-%d" % number in members:
                number += 1
            name = "verifier-%d" % number
            post("member", name, "role=verifier")
            return name

        def commit_change(branch, filename, content, start):
            git("switch", "-C", branch, start)
            (project / filename).write_text(content)
            git("add", "--", filename)
            git("commit", "-m", f"Change {filename}")
            return git("rev-parse", "HEAD")

        for name in ["left", "right"]:
            post("member", name)
        post("member", "verifier", "role=verifier")
        check = "test \"$(cat left)$(cat right)\" != 11"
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
        assert git("log", "-1", "--format=%an <%ae>", good["commit"]) == "Swarm Test <swarm@example.invalid>"
        # the checks print the line naming the candidate's commit; the pass names the candidate, and the board its commit
        line = gate("test", good["candidate"], verifier()).splitlines()[-1]
        assert line == "VERIFIED %s %s" % (good["candidate"], good["commit"]) and len(good["commit"]) == 40
        post("verdict", verifier(), text=passing(line))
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
        gate("test", good["candidate"], verifier(), ok=False)
        gate("accept", good["candidate"])

        # a .swarm folder that is not the project's own is source: it is fingerprinted and blocks acceptance
        fixture = project / "fixtures" / ".swarm" / "sample"
        fixture.parent.mkdir(parents=True)
        fixture.write_text("fixture")
        gate("accept", good["candidate"], ok=False)
        fixture.unlink()
        fixture.parent.rmdir()
        fixture.parent.parent.rmdir()
        gate("accept", good["candidate"])

        package = project / "package"
        nested_run = run(sys.executable, SCRIPTS / "board.py", package / ".swarm" / "demo", "init", "Nested project", "detached_checks=off")
        nested_change = commit_change("nested-work", "package/flag", "yes", good["commit"])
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

        post("ready", "left", text="left is ready in shared workspace")
        post("ready", "right", text="right is ready in shared workspace")
        (project / "new-input").write_text("before")
        shared = json.loads(gate("prepare", "shared", "--check", check))
        gate("test", shared["candidate"], verifier())
        (project / "new-input").write_text("after")
        gate("accept", shared["candidate"], ok=False)
        shared = json.loads(gate("prepare", "shared", "--check", check))
        # a shared candidate has no commit: its line names the source digest
        line = gate("test", shared["candidate"], verifier()).splitlines()[-1]
        (project / "new-input").write_text("changed after the pass")  # the pass no longer describes the sources
        assert "void" in subprocess.run([sys.executable, SCRIPTS / "board.py", board, "verdict", verifier()],
                                        input=passing(line), capture_output=True, text=True).stderr
        (project / "new-input").write_text("after")
        post("verdict", verifier(), text=passing(line))
        post("revise", "left", "another pass")
        assert "[stale]" in post("attention")  # a change reported after VERIFIED is flagged with the VERIFIED post
        gate("accept", shared["candidate"], ok=False)
        post("ready", "left", text="ready again")
        mutating = json.loads(gate("prepare", "shared", "--check", "echo changed > new-input"))
        gate("test", mutating["candidate"], verifier(), ok=False)
        gate("accept", mutating["candidate"], ok=False)

        post("member", "investigator", "profile=investigator", "writes=0")
        finding = post("ready", "investigator", text="The combined behavior is understood.").split()[1].lstrip("#")
        gate("prepare", "shared", "--check", check, ok=False)
        post("confirm", "investigator", finding)
        reviewed = json.loads(gate("prepare", "shared", "--check", check))
        line = gate("test", reviewed["candidate"], verifier()).splitlines()[-1]
        post("verdict", verifier(), text=passing(line))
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
        retire = shlex.join([sys.executable, str(SCRIPTS / "board.py"), board, "member", verifier(), "killed=1"])
        retired = json.loads(gate("prepare", "shared", "--check", retire))
        gate("test", retired["candidate"], verifier(), ok=False)
        gate("accept", retired["candidate"], ok=False)


    # A project whose own .swarm/.gitignore does not ignore run data can still be verified and accepted.
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp).resolve()
        def git(*args):
            return run("git", "-C", project, *args)
        git("init", "-b", "main")
        git("config", "user.email", "swarm@example.invalid")
        git("config", "user.name", "Swarm test")
        git("config", "commit.gpgsign", "false")
        (project / "value").write_text("0")
        (project / ".swarm").mkdir()
        (project / ".swarm" / ".gitignore").write_text("# the project's own notes\n")
        git("add", "value")
        git("commit", "-m", "Initial")
        started = subprocess.run([sys.executable, SCRIPTS / "board.py", project / ".swarm" / "demo", "init", "Kept", "detached_checks=off"],
                                 capture_output=True, text=True)
        board = started.stdout.strip()
        assert "does not ignore everything" in started.stderr
        assert (project / ".swarm" / ".gitignore").read_text() == "# the project's own notes\n"
        for args in (("member", "w"), ("member", "verifier", "role=verifier")):
            run(sys.executable, SCRIPTS / "board.py", board, *args)
        gate = [sys.executable, SCRIPTS / "verify.py", board, project]
        for index, mode in enumerate(("shared", "isolated")):
            # The first landing retires the verifier that passed it: the second mode reviews under a fresh one.
            verifier = "verifier" if index == 0 else "verifier-2"
            if index:
                run(sys.executable, SCRIPTS / "board.py", board, "member", verifier, "role=verifier")
            git("switch", "-C", "work", "main")
            (project / "value").write_text(mode)
            git("commit", "-am", "Change value")
            change = git("rev-parse", "HEAD")
            if mode == "isolated":
                git("switch", "main")
            run(sys.executable, SCRIPTS / "board.py", board, "ready", "w", *([change] if mode == "isolated" else []), text="done")
            candidate = json.loads(run(*gate, "prepare", mode, "--check", "test -s value"))
            line = run(*gate, "test", candidate["candidate"], verifier).splitlines()[-1]
            run(sys.executable, SCRIPTS / "board.py", board, "verdict", verifier, text=passing(line))
            run(*gate, "accept", candidate["candidate"])
            git("switch", "main")
            git("merge", "--ff-only", "work")

    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp).resolve()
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
        # The landing retired the verifier that passed it: the next candidate's review is another's.
        run(*post, "member", "verifier-2", "role=verifier", env=env)
        # A run with nothing a command could test says so. An empty list it did not ask for is still refused.
        run(*gate, "prepare", "shared", ok=False)
        run(*gate, "prepare", "shared", "--check", "true", "--no-checks", ok=False)
        assert "only writers are designers" in subprocess.run([*gate, "prepare", "shared", "--no-checks"], capture_output=True, text=True, env=env).stderr
        run(*post, "member", "worker", "profile=designer")
        run(*gate, "prepare", "shared", "--no-checks", env=env, ok=False)
        run(*post, "ready", "worker", text="design checked")
        bare = json.loads(run(*gate, "prepare", "shared", "--no-checks", env=env))
        assert run(*gate, "test", bare["candidate"], "verifier-2", env=env) == "VERIFIED %s %s" % (bare["candidate"],
                                                                                                bare["digest"])
        run(*post, "verdict", "verifier-2", text=passing("VERIFIED %s %s" % (bare["candidate"], bare["digest"])), env=env)
        record = Path(board) / "verification.json"
        passed = record.read_text()
        record.write_text(json.dumps(dict(json.loads(passed), no_checks=False)))
        run(*gate, "accept", bare["candidate"], ok=False, env=env)
        record.write_text(passed)
        run(*gate, "accept", bare["candidate"], env=env)

    # A submodule that is not checked out (as in a fresh worktree) is fingerprinted by its recorded commit, and a
    # Git failure other than "not a repository" is an error, never a silent fall back to hashing every file.
    sys.path.insert(0, str(SCRIPTS))
    import verify  # noqa: E402

    with tempfile.TemporaryDirectory() as temp:
        repo = Path(temp)
        def git(*args):
            return run("git", *args, cwd=repo)
        git("init", "-b", "main")
        git("config", "user.name", "Swarm Test")
        git("config", "user.email", "swarm@example.invalid")
        git("config", "commit.gpgsign", "false")
        (repo / "file").write_text("1")
        git("add", ".")
        git("commit", "-m", "Initial")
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

    # A checked-out submodule: the integration worktree has it absent, the user's checkout has it clean at the
    # recorded commit, and both must fingerprint alike or no isolated candidate could ever be accepted.
    with tempfile.TemporaryDirectory() as temp:
        library, project = Path(temp).resolve() / "library", Path(temp).resolve() / "project"
        for repo in (library, project):
            repo.mkdir()
            run("git", "init", "-b", "main", cwd=repo)
            for setting in (("user.name", "Swarm Test"), ("user.email", "swarm@example.invalid"), ("commit.gpgsign", "false")):
                run("git", "config", *setting, cwd=repo)
            (repo / "value").write_text("0")
            run("git", "add", ".", cwd=repo)
            run("git", "commit", "-m", "Initial", cwd=repo)
        def git(*args):
            return run("git", *args, cwd=project)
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


class VerifyScenario(unittest.TestCase):
    """One end-to-end scenario against temporary run folders, so `python3 -m unittest discover` finds and runs it."""

    def test_scenario(self):
        scenario()


class VerifyRegressions(unittest.TestCase):
    """Focused regression tests for verify.py fixes."""

    def _init_git(self, path, name="proj"):
        def g(*args, cwd=path):
            return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                                  env=NO_GIT_ENV).stdout.strip()
        g("init", "-b", "main")
        g("config", "user.name", "Test")
        g("config", "user.email", "test@example.com")
        g("config", "commit.gpgsign", "false")
        (path / "file.txt").write_text("v1")
        g("add", "file.txt")
        g("commit", "-m", "init")
        return g

    def test_git_strips_inherited_env_vars(self):
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            p1, p2 = Path(t1).resolve(), Path(t2).resolve()
            g1 = self._init_git(p1)
            self._init_git(p2)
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t_main, tempfile.TemporaryDirectory() as t_ng:
            sub, proj, ng = Path(t_sub).resolve(), Path(t_main).resolve(), Path(t_ng).resolve()
            gs = self._init_git(sub)
            sub_head = gs("rev-parse", "HEAD")
            gp = self._init_git(proj)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Verify reg", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            line = run(*gate, "test", cand["candidate"], "@V").splitlines()[-1]
            # Without VERIFIED post on board.jsonl, accept must fail
            run(*gate, "accept", cand["candidate"], ok=False)
            run(*post, "verdict", "v", text=passing(line))
            run(*gate, "accept", cand["candidate"])

    def test_a_folder_named_like_an_action_is_not_logged_as_an_argument(self):
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        assert verify.typed_after(["verify.py", "test/.swarm/r", "test", "test", "c1", "v"], "test") == ["c1", "v"]
        assert verify.typed_after(["verify.py", "r", "p", "accept", "c1"], "accept") == ["c1"]

    def test_every_gate_action_leaves_one_command_event_even_when_refused(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Verify events", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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

    def _replaced_verifier_board(self, legacy=False, posted=True, blocked=False, replace=True):
        """A board whose verifier ran `test` on CANDIDATE and was then replaced by @v2: POSTED, it posted the verdict
        first; else the result is preserved and nobody has filed it. BLOCKED, it also rejected the candidate after
        passing it and retested, so the pass that stands is the retest's while the only pass post is obsolete. LEGACY
        strips `verifier_active`, the record a board before 0.8.0 wrote."""
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        proj = Path(t.name).resolve()
        (proj / "app.txt").write_text("ok")
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Successor", "detached_checks=off"))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))["candidate"]
        line = run(*gate, "test", cand, "v").splitlines()[-1]
        if posted:
            run(*post, "verdict", "v", text=passing(line))
        if blocked:
            run(*post, "verdict", "v", text=verdict("blocked", cand, note="the retest is still needed"))
            line = run(*gate, "test", cand, verifier_now(board)).splitlines()[-1]
        if legacy:
            record = json.loads((board / "verification.json").read_text())
            del record["verifier_active"]
            (board / "verification.json").write_text(json.dumps(record))
        if replace:
            run(*post, "replace", verifier_now(board), "v2")
        return post, gate, cand

    def _verified_line(self, post, cand):
        """The line `verify.py test` prints for CANDIDATE, as the record has it now: a verdict's pass repeats it."""
        record = json.loads((Path(post[2]) / "verification.json").read_text())
        return "VERIFIED %s %s" % (cand, record.get("commit") or record.get("digest"))

    def _orphaned_pass_board(self):
        """A board whose verifier ran `test` on CANDIDATE and was then retired with nobody taking its place, @v2 still
        on the roster: the pass it left is preserved and unposted."""
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        proj = Path(t.name).resolve()
        (proj / "app.txt").write_text("ok")
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Orphan", "detached_checks=off"))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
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
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        proj = Path(t.name).resolve()
        (proj / "app.txt").write_text("ok")
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Detached", "detached_checks=off"))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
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

    def test_a_record_from_before_verifier_active_holds_while_its_verifier_does(self):
        """The fallback's other direction: a record written before the field, whose verifier is still on the roster, is
        the pass it was then, so another verifier is told nothing needs running rather than re-running the checks."""
        post, gate, cand = self._replaced_verifier_board(legacy=True, posted=False, replace=False)
        run(*post, "member", "v2", "role=verifier")
        tested = run(*gate, "test", cand, "v2")
        assert "already passed: @v verified it" in tested, tested
        assert "Nothing was run" in tested, tested

    def test_an_heir_that_carries_a_pass_is_bound_to_the_candidate_it_carries(self):
        """The candidate comes with the pass: the heir's later verdict that names none answers the candidate it carries,
        not the one on the table by then, so a pass another verifier gave that candidate survives it."""
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        proj = Path(t.name).resolve()
        (proj / "app.txt").write_text("ok")
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Heir", "detached_checks=off"))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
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
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("commit", "-m", "add the library")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Moved", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        proj = Path(t.name).resolve()
        (proj / "app.txt").write_text("ok")
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Changed", "detached_checks=off"))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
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

    def test_a_legacy_verdict_already_filed_is_not_carried_by_its_successor(self):
        """A pass filed as a `VERIFIED` line from before 0.4.12 is one acceptance still reads, so the verifier taking
        its filer's place is not told the pass is its to file: it runs the checks again rather than posting a verdict
        that moves the attribution of a result it never ran."""
        post, gate, cand = self._replaced_verifier_board(posted=True, replace=False)
        board = Path(post[2])
        lines = (board / "board.jsonl").read_text().splitlines()
        filed = json.loads(lines[-1])
        assert (" VERIFIED %s " % cand) in filed["text"].split("\n")[0], filed
        # as a post from before 0.4.12 recorded a verdict: no `outcome` and no `ask`, read by its line alone
        filed = {key: filed[key] for key in ("seq", "agent", "text", "time", "to")}
        (board / "board.jsonl").write_text("\n".join(lines[:-1] + [json.dumps(filed)]) + "\n")
        run(*post, "replace", "v", "v2")
        tested = run(*gate, "test", cand, "v2")
        assert "already passed: @v verified it" in tested, tested
        assert "the pass becomes yours" not in tested, tested
        assert "Nothing was run" in tested, tested
        assert json.loads((board / "verification.json").read_text())["verified_by"] == "v", "the heir took the pass"
        run(*gate, "accept", cand)  # acceptance reads that same line, so the pass v filed stands

    def test_a_pass_still_stands_for_the_verifier_that_was_replaced_after_giving_it(self):
        """0.8.0: the pass records that its verifier was active when it gave it, so replacing that verifier afterwards
        voids nothing: the successor's `test` declines, and `accept` takes the retired verifier's pass."""
        post, gate, cand = self._replaced_verifier_board(legacy=False)
        tested = run(*gate, "test", cand, "v2")
        assert "already passed: @v verified it" in tested, tested
        assert "Nothing was run" in tested, tested
        run(*gate, "accept", cand)

    def test_a_record_from_before_verifier_active_lets_the_successor_renew_the_pass(self):
        """A record written before the field goes by the roster, as it did: its verifier left, so its successor runs the
        checks again and its own pass is the one acceptance takes."""
        post, gate, cand = self._replaced_verifier_board(legacy=True)
        tested = run(*gate, "test", cand, "v2")
        assert "Nothing was run" not in tested, tested
        assert tested.splitlines()[-1].startswith("VERIFIED %s " % cand), tested
        run(*post, "verdict", "v2", text=passing(tested.splitlines()[-1]))
        run(*gate, "accept", cand)

    def test_a_worker_registered_after_prepare_holds_up_neither_accept_nor_commit(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Late", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            (proj / "file.txt").write_text("v2")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
            run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
            # Seen live: a worker for follow-up work, registered after the pass, refused both with "waiting for READY".
            run(*post, "member", "late")
            run(*gate, "accept", cand)
            run(*post, "member", "late-2")
            assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
            assert g("show", "HEAD:file.txt") == "v2"
            # A worker the candidate holds still counts: new work from it voids the pass.
            run(*post, "revise", "w", "one more thing")
            refused = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert refused.returncode != 0 and "@w" in refused.stderr and "@late" not in refused.stderr, refused.stderr

    def test_a_plan_whose_check_writes_into_the_folder_is_refused_and_a_brief_measurement_is_taken_again(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "wrote", "init", "Wrote", "detached_checks=off").strip())
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
            # Found 2026-12-10: a plan-time check left a build file, the candidate's checks then saw nothing new, and
            # the shared commit landed the file in the user's history.
            writes = ["prepare", "shared", "--check", "unit:echo built > junk.txt", "--when-ready"]
            refused = subprocess.run([*gate, *writes], capture_output=True, text=True)
            assert refused.returncode != 0, refused.stdout
            assert "the plan is not recorded: `echo built > junk.txt` wrote into the project folder" in refused.stderr, refused.stderr
            assert "No plan is recorded" in refused.stderr, refused.stderr
            assert not (board / "verification-plan.json").exists()
            assert (proj / "junk.txt").exists()  # never undone: someone may have edited the folder meanwhile
            # asked again with the file still there it is not measured (the folder differs), and still refused
            again = subprocess.run([*gate, *writes], capture_output=True, text=True)
            assert again.returncode != 0, again.stdout
            assert not (board / "verification-plan.json").exists()
            (proj / "junk.txt").unlink()
            # a check skipped because one before it edited the folder is measured again once the folder is clean
            refused = subprocess.run([*gate, "prepare", "shared", "--quick-check", "echo x > junk.txt", "--quick-check",
                                      "true", "--when-ready"], capture_output=True, text=True)
            assert "START CHECK not run: `true`" in refused.stdout, "the folder was edited before it: " + refused.stdout
            (proj / "junk.txt").unlink()
            said = run(*gate, "prepare", "shared", "--quick-check", "true", "--when-ready")
            assert "START CHECK passes: `true`" in said, "a skip for an edited folder was reused: " + said
            run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready")
            assert (board / "verification-plan.json").exists()
            # one that changes a tracked file is refused the same way, and told that ignoring a path does not help it
            (proj / "lock.txt").write_text("one\n")
            subprocess.run(["git", "-C", str(proj), "add", "lock.txt"], check=True, env=NO_GIT_ENV)
            subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m", "lock"], check=True, env=NO_GIT_ENV)
            locked = subprocess.run([*gate, "prepare", "shared", "--check", "unit:echo two >> lock.txt", "--when-ready"],
                                    capture_output=True, text=True)
            assert locked.returncode != 0, locked.stdout
            assert "A check that changes tracked files" in locked.stderr, locked.stderr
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
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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

    def test_a_probe_is_skipped_while_a_started_writer_may_be_editing(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "edit", "init", "Edit",
                             "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "woken", "init", "Woken",
                             "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "claim", "init", "Claim",
                             "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            with (proj / ".git" / "info" / "exclude").open("a") as f:
                f.write("local.flag\n")
            (proj / "local.flag").write_text("")  # in the user's folder, in no checkout of the commit
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "where", "init", "Where", "detached_checks=off").strip())
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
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
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "keep", "init", "Keep", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready", env=NO_GIT_ENV)
            kept = (board / "verification-plan.json").read_bytes()
            refused = subprocess.run([*gate, "prepare", "shared", "--check", "unit:echo built > junk.txt", "--when-ready"],
                                     capture_output=True, text=True, env=NO_GIT_ENV)
            assert refused.returncode != 0, "the writing plan was recorded: " + refused.stdout
            assert "The earlier plan still stands" in refused.stderr, "the refusal names the plan in force: " + refused.stderr
            assert (board / "verification-plan.json").exists(), "the earlier plan was removed"
            assert (board / "verification-plan.json").read_bytes() == kept, "the earlier plan was changed"
            (proj / "junk.txt").unlink()
            (proj / "file.txt").write_text("v2")
            run(*post, "ready", "w", text="done")
            candidate = json.loads((board / "verification.json").read_text())
            assert candidate["checks"] == ["true"], "the READY's candidate is not the earlier plan's: %s" % candidate["checks"]

    def test_what_a_refused_plans_check_left_holds_back_every_shared_candidate_until_it_is_gone(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "left", "init", "Left", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            run(*post, "member", "w")
            writes = "echo built > junk.txt"
            refused = subprocess.run([*gate, "prepare", "shared", "--check", "unit:" + writes, "--when-ready"],
                                     capture_output=True, text=True, env=NO_GIT_ENV)
            assert refused.returncode != 0, "the writing plan was recorded: " + refused.stdout
            # Found in review: the next plan measures nothing in the edited folder, and nothing of it wrote.
            run(*gate, "prepare", "shared", "--check", "unit:true", "--when-ready", env=NO_GIT_ENV)
            assert (board / "verification-plan.json").exists(), "the plan without the writing check is recorded"
            (proj / "file.txt").write_text("v2")
            run(*post, "ready", "w", text="done")
            assert not (board / "verification.json").exists(), "the READY's planned candidate took the check's output"
            held = subprocess.run([*gate, "prepare", "shared", "--check", "true"], capture_output=True, text=True,
                                  env=NO_GIT_ENV)
            assert held.returncode != 0, "a shared candidate took the check's output as the work: " + held.stdout
            assert "junk.txt (by `%s`)" % writes in held.stderr, "the refusal names the file and its check: " + held.stderr
            assert (proj / "junk.txt").exists(), "the file was removed: it is the user's to put right"
            (proj / "junk.txt").unlink()
            made = json.loads(run(*gate, "prepare", "shared", "--check", "true", env=NO_GIT_ENV))
            assert made.get("candidate"), "a clean folder is prepared again: %s" % made

    def test_a_quick_check_made_a_full_one_is_measured_again(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            with (proj / ".git" / "info" / "exclude").open("a") as f:
                f.write("ready.flag\n")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "role", "init", "Role", "detached_checks=off").strip())
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "roles", "init", "Roles", "detached_checks=off").strip())
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
            head = subprocess.run(["git", "-C", str(proj), "rev-parse", "HEAD"], capture_output=True, text=True,
                                  env=NO_GIT_ENV).stdout.strip()
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "based", "init", "Based", "detached_checks=off").strip())
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "again", "init", "Again", "detached_checks=off").strip())
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
            run(sys.executable, SCRIPTS / "board.py", board, "member", "w")
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "apart", "init", "Apart", "detached_checks=off").strip())
            gate = [sys.executable, "-B", str(SCRIPTS / "verify.py"), str(board), str(proj)]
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
            # a shared plan's candidates run in the folder: measured there, refused, and the file it left stays
            refused = subprocess.run([*gate, "prepare", "shared", "--check", "unit:" + report, "--when-ready"],
                                     capture_output=True, text=True, env=NO_GIT_ENV)
            assert refused.returncode != 0, "the shared plan was recorded: " + refused.stdout
            assert "wrote into the project folder" in refused.stderr, refused.stderr
            assert (proj / "report.txt").read_text() == "done\n", "the shared plan's check did not run in the folder"

    def test_a_full_check_that_fails_at_once_on_the_starting_commit_is_named_before_any_work(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "full", "init", "Full", "detached_checks=off").strip())
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
            sys.path.insert(0, str(SCRIPTS))
            import verify  # noqa: E402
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "start", "init", "Start", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
            both = subprocess.run([*gate, "prepare", "shared", "--quick-check", "true", "--no-checks"], capture_output=True, text=True)
            assert both.returncode != 0, both.stderr
            assert "not both" in both.stderr, both.stderr

    def test_a_read_only_member_nothing_waits_for_cannot_void_the_candidate(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Observers", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "cause", "profile=investigator", "writes=0")
            run(*post, "member", "sweep", "profile=investigator", "writes=0")
            run(*post, "member", "w", "depends=cause")
            run(*post, "member", "v", "role=verifier")
            for name in ("cause", "sweep"):
                run(*post, "ready", name, text="found it")
                seq = max(post_["seq"] for post_ in map(json.loads, filter(None, (Path(board) / "board.jsonl").read_text().split("\n"))))
                run(*post, "confirm", name, str(seq))
            # a new candidate waits for every worker, the observer too
            waiting = subprocess.run([*gate, "prepare", "shared", "--check", "true"], capture_output=True, text=True)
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
            refused = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert refused.returncode != 0, refused.stderr
            assert "readiness changed" in refused.stderr, refused.stderr
            saved.write_text(json.dumps(new_shape))
            # the member the writer waits for can still void it: its replacement has reported nothing
            run(*gate, "accept", cand)
            run(*post, "replace", "cause", "cause-2", "profile=investigator", "writes=0")
            voided = subprocess.run([*gate, "commit", cand, "-m", "land"], capture_output=True, text=True)
            assert voided.returncode != 0, (voided.stdout, voided.stderr)
            assert "@w" in voided.stderr, (voided.stdout, voided.stderr)

    def test_a_worker_outside_a_partial_candidate_keeps_no_observer_in_it(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Partial", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "scout", "profile=investigator", "writes=0")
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Accepted", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "scout", "profile=investigator", "writes=0")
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
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t_proj:
            sub, proj = Path(t_sub).resolve(), Path(t_proj).resolve()
            gs = self._init_git(sub)
            gp = self._init_git(proj)
            subprocess.run(["git", "-C", str(proj), "-c", "protocol.file.allow=always", "submodule", "add", str(sub), "vendor/lib"],
                           check=True, capture_output=True)
            gp("commit", "-m", "add sub")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Submodule reg", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t_proj:
            sub, proj = Path(t_sub).resolve(), Path(t_proj).resolve()
            gs = self._init_git(sub)
            gp = self._init_git(proj)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Timeout & accept_seq", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            passed = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
            for bad_timeout in ("0", "-5", "nan", "inf", "abc"):
                env = dict(os.environ, SWARM_VERIFY_TIMEOUT=bad_timeout)
                res = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True, env=env)
                assert res.returncode != 0 and "SWARM_VERIFY_TIMEOUT must be a positive number" in res.stderr
            run(*post, "verdict", "v", text=passing(passed))
            run(*gate, "accept", cand["candidate"])
            members_path = Path(board) / "members.json"
            state = json.loads(members_path.read_text())
            assert "accepted_seq" in state
            del state["accepted_seq"]
            members_path.write_text(json.dumps(state))
            run(*gate, "accept", cand["candidate"])
            assert "accepted_seq" in json.loads(members_path.read_text())

    def test_accept_retires_the_verifier_whose_pass_it_landed(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Landed pass", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            passed = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
            run(*post, "verdict", "v", text=passing(passed))

            def members():
                return json.loads((Path(board) / "members.json").read_text())["members"]
            assert "killed" not in members()["v"], members()["v"]
            run(*gate, "accept", cand["candidate"])
            # The landing retires it with no successor: a `replace` would carry the accepted milestone and never start.
            landed = members()["v"]
            assert landed.get("killed") == "1", landed
            assert landed.get("retired_by") == "landed", landed
            assert "replaced_by" not in landed, landed
            # A retry of an acceptance whose retirement write was lost repairs it: "Already accepted" is the last place
            # the write can still be made, and it is idempotent.
            roster = json.loads((Path(board) / "members.json").read_text())
            for key in ("killed", "retired_at", "retired_by", "why"):
                roster["members"]["v"].pop(key, None)
            (Path(board) / "members.json").write_text(json.dumps(roster))
            assert "Already accepted" in run(*gate, "accept", cand["candidate"])
            repaired = members()["v"]
            assert repaired.get("killed") == "1", repaired
            assert repaired.get("retired_by") == "landed", repaired

    def test_accept_keeps_the_landed_commit_as_the_runs_start_with_no_ready_between(self):
        for mode in ("isolated", "shared"):
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()

                def g(*args):
                    return subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, text=True,
                                          env=NO_GIT_ENV).stdout.strip()
                g("init", "-b", "main")
                for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
                    g("config", *setting)
                (proj / "app.txt").write_text("ok\n")
                g("add", ".")
                g("commit", "-m", "init")
                board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Landed start", "detached_checks=off")
                post = [sys.executable, SCRIPTS / "board.py", board]
                gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
                run(*post, "member", "w")
                run(*post, "member", "v", "role=verifier")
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

    def test_a_shared_commit_stays_the_runs_start_when_a_prepare_replaces_its_candidate_before_any_ready(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

            def g(*args):
                return subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, text=True,
                                      env=NO_GIT_ENV).stdout.strip()
            g("init", "-b", "main")
            for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
                g("config", *setting)
            (proj / "app.txt").write_text("ok\n")
            (proj / "other.txt").write_text("o\n")
            g("add", ".")
            g("commit", "-m", "init")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Shared landing", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            (proj / "app.txt").write_text("changed\n")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
            run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "All checks", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", ANSWERS, text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "false", "--check", "echo second-ran", "--check", "test -e missing"))
            res = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True)
            # a failing first check does not hide what the others would have said
            assert res.returncode != 0 and "second-ran" in res.stdout, res.stdout
            assert "verification failed: false; test -e missing" in res.stderr, res.stderr
            # a source review and the test results that follow it are one failed cycle for the worker
            members_path = Path(board) / "members.json"
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["w"], "source review"))
            run(*post, "verdict", verifier_now(board),
                text=verdict("fail", None, ["w"], "and the test results (adds to the above)"))
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["w"], "one more note on the same candidate"))
            assert "paused" not in json.loads(members_path.read_text())
            # new work reviewed before the next candidate exists is a new cycle too, though the old candidate is on the table
            run(*post, "revise", "w", "fixing")
            run(*post, "ready", "w", ANSWERS, text="done again")
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["w"], "the fix is wrong, seen in review"))
            assert "paused" not in json.loads(members_path.read_text())
            # a new candidate that fails is a new cycle
            run(*post, "revise", "w", "fixing")
            run(*post, "ready", "w", ANSWERS, text="done a third time")
            run(*gate, "prepare", "shared", "--check", "false")
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["w"], "still failing"))
            assert json.loads(members_path.read_text())["paused"] == "@w failed verification 3 times in a row"

    def test_negative_verdict_voids_the_pass_until_a_fresh_test(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Revoked pass", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
            refused = subprocess.run([*gate, "prepare", "shared", "--check", "test -s app.txt"], capture_output=True, text=True)
            assert refused.returncode != 0 and "waiting for READY from @w: its last one no longer counts" in refused.stderr
            run(*post, "post", "w", "@v fixed it, have a look")  # a plain reply is no report
            run(*gate, "prepare", "shared", "--check", "test -s app.txt", ok=False)
            run(*post, "ready", "w", ANSWERS, text="fixed")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
            # A blocked verdict on the candidate is no pass.
            run(*post, "verdict", "v", text=verdict("blocked", cand["candidate"]))
            run(*gate, "accept", cand["candidate"], ok=False)
            line = run(*gate, "test", cand["candidate"], verifier_now(board)).splitlines()[-1]
            run(*post, "verdict", verifier_now(board), text=passing(line))
            # Any active verifier's later rejection voids the pass, and posting the old line again does not restore it.
            run(*post, "verdict", verifier_now(board, "v2"), text=verdict("fail", None, ["w"], "regression identified; reject this candidate"))
            run(*gate, "accept", cand["candidate"], ok=False)
            run(*post, "verdict", verifier_now(board), text=passing(line), ok=False)
            run(*gate, "accept", cand["candidate"], ok=False)
            # The candidate rests on the refused report, so it cannot be tested again either: the worker reports, and a
            # new candidate is prepared.
            run(*gate, "test", cand["candidate"], verifier_now(board), ok=False)
            run(*post, "ready", "w", ANSWERS, text="regression fixed")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            line = run(*gate, "test", cand["candidate"], verifier_now(board)).splitlines()[-1]
            run(*post, "verdict", verifier_now(board), text=passing(line))
            run(*gate, "accept", cand["candidate"])

    def test_timed_out_check_leaves_no_descendant_running(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as outside:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            marker = Path(outside) / "marker"
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Timeout tree", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            # The shell has a command after the child, so it cannot exec the child in its own place. The child
            # ignores a polite termination.
            child = ("import signal, time, pathlib; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                     "time.sleep(1.5); pathlib.Path(%r).write_text('late')" % str(marker))
            check = "%s -c %s; true" % (shlex.quote(sys.executable), shlex.quote(child))
            cand = json.loads(run(*gate, "prepare", "shared", "--check", check))
            env = dict(os.environ, SWARM_VERIFY_TIMEOUT="0.3")
            res = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True, env=env)
            assert res.returncode != 0 and "timed out" in res.stderr, res.stderr
            import time
            time.sleep(2)
            assert not marker.exists(), "a descendant of the timed-out check kept running"

    def test_accept_does_not_overwrite_an_ignored_file(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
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
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Ignored", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            before = verify.source_digest(proj)
            g("worktree", "add", "-q", "-b", "agent-x", str(proj / ".claude" / "worktrees" / "agent-x"))
            (proj / ".claude" / "worktrees" / "agent-x" / "scratch").write_text("work")
            assert g("status", "--porcelain", "--untracked-files=all")  # git itself lists the worktree
            assert verify.pending_changes(proj) == []
            assert verify.source_digest(proj) == before
            # a user's own nested repository still counts
            nested = proj / "vendor"
            nested.mkdir()
            self._init_git(nested)
            assert verify.pending_changes(proj) == [b"vendor/"]
            assert verify.source_digest(proj) != before

    def test_a_linked_worktree_with_a_newline_in_its_path_is_not_source(self):
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            before = verify.source_digest(proj)
            nested = proj / "trees" / "agent\nx"
            g("worktree", "add", "-q", "-b", "agent-x", str(nested))
            (nested / "scratch").write_text("work")
            assert verify.pending_changes(proj) == []
            assert verify.source_digest(proj) == before

    def test_check_environment_drops_git_variables(self):
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        import time
        with tempfile.TemporaryDirectory() as t:
            marker = Path(t) / "marker"
            child = ("import os, time, pathlib; os.setpgid(0, 0); time.sleep(1.5); "
                     "pathlib.Path(%r).write_text('late')" % str(marker))
            check = "%s -c %s & sleep 30" % (shlex.quote(sys.executable), shlex.quote(child))
            try:
                verify.run_check(check, t, 0.4)
                raise AssertionError("expected a timeout")
            except subprocess.TimeoutExpired:
                pass
            time.sleep(2)
            assert not marker.exists(), "a descendant in its own process group kept running"

    def test_ready_head_refuses_untracked_source(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve() / "main"
            proj.mkdir()
            g = self._init_git(proj)
            (proj / ".gitignore").write_text("build/\n")
            g("add", ".gitignore")
            g("commit", "-m", "ignore build")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Untracked", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            run(*post, "member", "w")
            work = proj.parent / "worker"
            g("worktree", "add", "-b", "worker", str(work))
            (work / "build").mkdir()
            (work / "build" / "out.o").write_text("ignored")
            (work / "pkg").mkdir()
            (work / "pkg" / "new_feature.py").write_text("def feature(): return 42\n")
            res = subprocess.run([*post, "ready", "w", "HEAD", "--no-ask"], cwd=work / "build", input="added new_feature.py",
                                 capture_output=True, text=True)
            assert res.returncode != 0 and "pkg/new_feature.py" in res.stderr, res.stderr
            g("add", "pkg", cwd=work)
            g("commit", "-m", "feature", cwd=work)
            # Ignored build output does not block the report, wherever in the checkout it is made from.
            run(*post, "ready", "w", "HEAD", cwd=work / "build", text="added new_feature.py")

    def test_accept_requires_verified_after_rejection_and_timeout_flag_and_nongit_pending(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Rejection seq", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
            run(*post, "verdict", "v", text=passing(line))
            run(*post, "verdict", "v", text=verdict("blocked", note="recheck needed"))
            # Re-running test restores verified_by, but accept must still require a new VERIFIED post after the rejection.
            line2 = run(*gate, "test", cand["candidate"], verifier_now(board)).splitlines()[-1]
            run(*gate, "accept", cand["candidate"], ok=False)
            run(*post, "verdict", verifier_now(board), text=passing(line2))
            run(*gate, "accept", cand["candidate"])

            # --timeout overrides SWARM_VERIFY_TIMEOUT and validates finite positive numbers
            run(*post, "member", "v3", "role=verifier")  # the pass landed, and took its verifier with it
            cand2 = json.loads(run(*gate, "prepare", "shared", "--check", "sleep 1"))
            env = dict(os.environ, SWARM_VERIFY_TIMEOUT="invalid")
            res = subprocess.run([*gate, "test", cand2["candidate"], "v3", "--timeout", "0.2"],
                                 capture_output=True, text=True, env=env)
            assert res.returncode != 0 and "timed out" in res.stderr, res.stderr
            for bad in ("", "0", "-1", "nan", "inf", "abc"):
                run(*gate, "test", cand2["candidate"], "v3", "--timeout", bad, ok=False)

            # pending_changes outside a git repository raises ValueError, not TypeError
            sys.path.insert(0, str(SCRIPTS))
            try:
                import verify
                with self.assertRaises(ValueError):
                    verify.pending_changes(proj)
            finally:
                sys.path.remove(str(SCRIPTS))


    # The findings of the 2026-11-21 review, each test named after its number there (`low` for the unnumbered ones).

    def test_f09_ready_head_in_a_subfolder_project_leaves_out_its_run_data(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            g = self._init_git(repo)
            proj = repo / "package"
            (proj / ".swarm").mkdir(parents=True)
            (proj / ".swarm" / ".gitignore").write_text("integration-*\n")  # the project's own: run data shows in git status
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Subfolder", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            run(*post, "member", "w")
            (proj / "feature.py").write_text("x = 1\n")
            refused = subprocess.run([*post, "ready", "w", "HEAD", "--no-ask"], cwd=proj, input="added", capture_output=True, text=True)
            assert refused.returncode != 0 and "package/feature.py" in refused.stderr and ".swarm" not in refused.stderr, refused.stderr
            g("add", "package/feature.py")
            g("commit", "-m", "feature")
            assert "posted #1" in run(*post, "ready", "w", "HEAD", cwd=repo, text="added feature.py")
            # A checkout Git stops answering for between the two questions is refused in words, not with a traceback.
            sys.path.insert(0, str(SCRIPTS))
            here = os.getcwd()
            try:
                import board as board_module
                import verify
                os.chdir(repo)
                with mock.patch.object(verify, "toplevel", lambda path: None), self.assertRaises(SystemExit) as stopped:
                    board_module.main(["board.py", board, "ready", "w", "HEAD", "--no-ask"])
                assert "HEAD cannot be reported" in str(stopped.exception.code), stopped.exception.code
            finally:
                os.chdir(here)
                sys.path.remove(str(SCRIPTS))

    def test_f15_linked_swarm_folder_empty_base_and_process_table_noise(self):
        from types import SimpleNamespace
        from unittest import mock
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as elsewhere:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            (proj / ".swarm").symlink_to(Path(elsewhere).resolve(), target_is_directory=True)
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Linked", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -s app.txt"))
            assert run(*gate, "test", cand["candidate"], "v").splitlines()[-1].startswith("VERIFIED " + cand["candidate"])
            for mode in ("shared", "isolated"):
                refused = subprocess.run([*gate, "prepare", mode, "--check", "true", "--base", ""], capture_output=True, text=True)
                assert refused.returncode != 0 and "--base" in refused.stderr, (mode, refused.stderr)
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            table = "PID PPID PGID\nnot a row here\n 10 1 0\n 11 10 11\n 12 11 1\n 13 12 13\n"
            with mock.patch.object(verify.sys, "platform", "darwin"), \
                 mock.patch.object(verify.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=table, returncode=0)):
                assert verify.descendant_groups(10) == {11, 13}  # never group 0 (the caller's own) or 1 (init's)
            with mock.patch.object(verify.sys, "platform", "darwin"), \
                 mock.patch.object(verify.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=table, returncode=1)):
                assert verify.descendant_groups(10) == set()
        finally:
            sys.path.remove(str(SCRIPTS))

    def _isolated_candidate(self, proj, change):
        """A run with one worker whose commit CHANGE made, ready for `prepare isolated`."""
        g = self._init_git(proj)
        base = g("rev-parse", "HEAD")
        board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Isolated", "detached_checks=off")
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        g("switch", "-q", "-c", "work")
        change(g)
        g("commit", "-q", "-m", "work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", commit, text="done")
        return g, base, board, post, gate

    def test_low_a_commit_that_writes_run_data_is_no_candidate(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

            def change(g):
                (proj / ".swarm" / "note.txt").write_text("not source")
                g("add", "-f", ".swarm/note.txt")
            _, _, board, _, gate = self._isolated_candidate(proj, change)
            refused = subprocess.run([*gate, "prepare", "isolated", "--check", "true"], capture_output=True, text=True)
            assert refused.returncode != 0 and ".swarm/note.txt" in refused.stderr and "@w" in refused.stderr, refused.stderr
            assert not list(Path(board).glob("integration-*")) and not (Path(board) / "verification.json").exists()

    def test_low_acceptance_rolls_back_whatever_stops_it(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

            def change(g):
                (proj / "file.txt").write_text("v2")
                g("add", "file.txt")
            g, base, board, post, gate = self._isolated_candidate(proj, change)
            cand = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
            run(*post, "verdict", "v", text=passing(run(*gate, "test", cand["candidate"], "v").splitlines()[-1]))
            sys.path.insert(0, str(SCRIPTS))
            try:
                import verify
                real = verify.source_digest

                def interrupted(path, *args, **kwargs):
                    if Path(path) == proj:
                        raise KeyboardInterrupt
                    return real(path, *args, **kwargs)
                with mock.patch.object(verify, "source_digest", interrupted), self.assertRaises(KeyboardInterrupt):
                    verify.accept(Path(board), proj, cand["candidate"])
            finally:
                sys.path.remove(str(SCRIPTS))
            assert g("rev-parse", "HEAD") == base and (proj / "file.txt").read_text() == "v1"
            run(*gate, "accept", cand["candidate"])
            assert g("rev-parse", "HEAD") == cand["commit"]

    def test_a_partial_candidate_is_tested_and_never_accepted(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                g = self._init_git(proj)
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
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_low_a_check_that_ends_leaves_nothing_running(self):
        import time
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            with tempfile.TemporaryDirectory() as t:
                marker = Path(t) / "marker"
                child = "import time, pathlib; time.sleep(1.2); pathlib.Path(%r).write_text('late')" % str(marker)
                check = "%s -c %s & exit 3" % (shlex.quote(sys.executable), shlex.quote(child))
                assert verify.run_check(check, t, None) == 3
                time.sleep(1.8)
                assert not marker.exists(), "what a finished check left in the background kept running"
        finally:
            sys.path.remove(str(SCRIPTS))

    # The audit of 0.3.47.

    def test_a_rejection_on_review_wakes_only_the_rejected_worker(self):
        """Seen live (2026-11-25): a NOT PASSED for one worker that also said "@core: both fixes pass" woke @core; the
        rejected worker's REVISE woke the verifier and the coordinator; and its READY printed the coordinator's
        UNREAD notice, so it read the board again. Each was a turn at a member's whole context, for nothing."""
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            for name in ("a", "b"):
                run(*post, "member", name)
            run(*post, "member", "v", "role=verifier")

            def last_post():
                posts = [json.loads(line) for line in (board / "board.jsonl").read_text().splitlines() if line.strip()]
                return [post for post in posts if not post.get("brief")][-1]

            def last_line():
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
            before = last_line()["seq"]
            assert run(*post, "revise", "b", "fixing F1").startswith("posted #%d -> nobody" % (before + 1))
            # A worker the verdict did not reject still withdraws work the candidate holds: the verifier hears.
            assert "@v" in run(*post, "revise", "a", "one more thing")
            # And once the rejected worker has reported again, its next withdrawal is news to the verifier again.
            run(*post, "ready", "b", ANSWERS, text="b.txt, checked by hand")
            assert "@v" in run(*post, "revise", "b", "a second flaw")

    def test_a_planned_candidate_is_prepared_by_the_ready_that_completes_the_team(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            for name in ("a", "b"):
                run(*post, "member", name)
            run(*post, "member", "v", "role=verifier")

            def candidate():
                return json.loads((board / "verification.json").read_text())["candidate"]

            def last_post():
                posts = [json.loads(line) for line in (board / "board.jsonl").read_text().splitlines() if line.strip()]
                return [post for post in posts if not post.get("brief")][-1]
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
                # A NOT PASSED spends the verifier: the command comes back under the verifier in its place.
                live = command[: -len(" v")] + " " + verifier_now(board)
                done = subprocess.run(live, shell=True, capture_output=True, text=True, cwd=proj)
                return done.returncode and done.stderr
            assert "waiting for READY from @late" in held(), held()
            run(*post, "revise", "late", "looking at the thread")  # withdrawing its report answers nothing
            assert "waiting for READY from @late" in held(), held()
            run(*post, "replace", "late", "late2")  # nor does a successor, whose finding it now is
            assert "waiting for READY from @late2" in held(), held()
            # Retiring the last worker that is not ready completes the team: the plan runs then too.
            assert first in run(*post, "member", "late2", "killed=1")
            # After a rework the next READY prepares the next one, again with no word from the coordinator.
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["a"], "F2 the file is missing a line"))
            assert candidate() == first
            (proj / "added.txt").write_text("the missing work\n")
            assert "candidate" in run(*post, "ready", "a", ANSWERS, text="added the line, test -d .git passes")
            assert candidate() != first and candidate() in last_post()["text"]
            assert f"Compared with {first}, 1 changed source path: added.txt" in last_post()["text"]
            # The fingerprints the comparison reads are kept apart: each verifier attempt rewrites the record, not them.
            assert "source_entries" not in json.loads((board / "verification.json").read_text())
            # A plan that cannot be prepared is the coordinator's to hear of, from the member whose READY met it.
            (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true", "--base", "main"]))
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["b"], "F3 one more"))
            run(*post, "ready", "b", ANSWERS, text="done")
            failed = last_post()
            assert failed["agent"] == "b" and failed["to"] == ["coordinator"] and "--base is for an isolated candidate" in failed["text"], failed
            # Planned again with everyone ready: prepared at once, and the request goes to every verifier in one post.
            run(*post, "member", "v2", "role=verifier")
            before = candidate()
            again = run(*gate, "prepare", "shared", "--check", "test -d .git", "--check", "true", "--when-ready")
            request = last_post()
            assert candidate() != before and candidate() in again and request["to"] == [verifier_now(board), "v2"], (again, request)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            with tempfile.TemporaryDirectory() as t:
                root = Path(t).resolve()
                self._init_git(root)
                proj = root / "b"
                proj.mkdir()
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
                gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
                run(*post, "member", "a")
                run(*post, "member", "v", "role=verifier")
                assert run(*gate, "prepare", "shared", "--check", "true", "--when-ready").startswith("planned:")
                with verify.verification_lock(root / ".git"):  # as `board.py .swarm prune` holds it, from the top
                    assert "waits for the verification action" in run(*post, "ready", "a", text="done a")
                    assert not (board / "verification.json").exists()
                candidate = self._served(board)
                request = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
                assert request["to"] == ["v"] and request["text"].endswith("test %s v" % candidate), request
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_an_owed_dispatch_whose_waiter_ended_is_the_coordinators_to_hear(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            run(*post, "member", "a")
            state = json.loads((board / "members.json").read_text())
            dead = subprocess.Popen([sys.executable, "-c", "pass"])
            dead.wait()
            state["owed_dispatch"] = {"token": "t1", "author": "a", "pid": dead.pid}
            (board / "members.json").write_text(json.dumps(state))
            items = json.loads(run(*post, "attention", "--json"))["items"]
            assert [i["kind"] for i in items if i["kind"] == "dispatch"] == ["dispatch"], items

    def test_two_dispatches_that_meet_on_one_candidate_ask_each_verifier_once(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import board as module
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
                run(*post, "member", "a")
                run(*post, "member", "v", "role=verifier")
                run(*post, "ready", "a", text="done a")
                (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
                real, met = subprocess.run, []

                def overtaken(argv, *args, **kwargs):
                    done = real(argv, *args, **kwargs)
                    if "prepare" in argv and not met:  # another dispatch posts for the same candidate meanwhile
                        met.append(real([*post, "dispatch"], capture_output=True, text=True, check=True).stdout)
                    return done
                with mock.patch.object(module.subprocess, "run", overtaken), \
                        contextlib.redirect_stdout(io.StringIO()) as said:
                    module.main(["board.py", str(board), "dispatch"])
                requests = [p for p in map(json.loads, (board / "board.jsonl").read_text().splitlines()) if "CANDIDATE" in p["text"]]
                assert len(requests) == 1 and requests[0]["to"] == ["v"], (requests, met, said.getvalue())
                # The candidate stands by now (the dispatch that met this one posted it), or is this one's own.
                assert re.search(r"every verifier (?:already )?has its test command", said.getvalue()), said.getvalue()
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_live_waiter_keeps_serving_an_owed_dispatch_and_one_past_its_deadline_tells_the_coordinator(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import board as module
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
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
                        real = module.subprocess.run

                        def freed(argv, *args, **kwargs):
                            if "prepare" in argv:  # a prepare after the deadline would find the lock free
                                fcntl.flock(held, fcntl.LOCK_UN)
                            return real(argv, *args, **kwargs)
                        with mock.patch.object(module, "OWED_WAIT_S", 0.5), mock.patch.object(module.subprocess, "run", freed), \
                                contextlib.redirect_stdout(io.StringIO()):
                            module.main(["board.py", str(board), "dispatch", "--owed"])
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
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_process_that_reused_a_waiters_id_does_not_stand_in_for_it(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import board as module
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
                run(*post, "member", "a")
                run(*post, "member", "v", "role=verifier")
                run(*post, "ready", "a", text="done a")
                (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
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
                with mock.patch.object(module.subprocess, "run", renewed), contextlib.redirect_stdout(io.StringIO()):
                    module.main(["board.py", str(board), "dispatch"])
                assert json.loads((board / "members.json").read_text())["owed_dispatch"]["token"] == "second"
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_dispatch_owed_after_its_candidate_was_prepared_still_posts_the_request_once(self):
        # The waiter prepared the candidate and died before it posted: `dispatch`, as attention asks, posts it.
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import board as module
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
                run(*post, "member", "a")
                run(*post, "member", "v", "role=verifier")
                run(*post, "ready", "a", text="done a")
                (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
                real = subprocess.run

                def closing(argv, *args, **kwargs):
                    done = real(argv, *args, **kwargs)
                    if "prepare" in argv:
                        real([*post, "kill", "ended"], capture_output=True, text=True, check=True)
                    return done
                with mock.patch.object(module.subprocess, "run", closing), contextlib.redirect_stdout(io.StringIO()) as said:
                    module.main(["board.py", str(board), "dispatch"])
                assert "no test command is posted" in said.getvalue(), said.getvalue()
                assert '"requests"' not in (board / "board.jsonl").read_text()
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_candidate_whose_comparison_record_cannot_be_written_still_stands(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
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
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_candidate_record_that_cannot_be_read_back_is_a_failure_not_a_replacement(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import board as module
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
                run(*post, "member", "a")
                run(*post, "member", "v", "role=verifier")
                run(*post, "ready", "a", text="done a")
                (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
                real = subprocess.run

                def torn(argv, *args, **kwargs):
                    done = real(argv, *args, **kwargs)
                    if "prepare" in argv:
                        (board / "verification.json").write_text("{not json")
                    return done
                with mock.patch.object(module.subprocess, "run", torn), contextlib.redirect_stdout(io.StringIO()) as said:
                    with self.assertRaises(SystemExit) as stop:  # a failed preparation fails the command
                        module.main(["board.py", str(board), "dispatch"])
                assert stop.exception.code == 1
                assert "could not be read back" in said.getvalue() and "replaced by" not in said.getvalue(), said.getvalue()
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_planned_candidate_another_prepare_replaced_meanwhile_is_not_handed_out(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import board as module
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
                gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
                run(*post, "member", "a")
                run(*post, "member", "v", "role=verifier")
                run(*post, "ready", "a", text="done a")
                (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
                real, newer = subprocess.run, []

                def overtaken(argv, *args, **kwargs):
                    done = real(argv, *args, **kwargs)
                    if "prepare" in argv and not newer:  # a second prepare lands while this one's board is unlocked
                        (proj / "late.txt").write_text("later work\n")
                        newer.append(json.loads(real([*gate, "prepare", "shared", "--check", "true"], capture_output=True,
                                                     text=True, check=True).stdout)["candidate"])
                    return done
                with mock.patch.object(module.subprocess, "run", overtaken), \
                        contextlib.redirect_stdout(io.StringIO()) as said:
                    module.main(["board.py", str(board), "dispatch"])
                current = json.loads((board / "verification.json").read_text())["candidate"]
                assert current == newer[0] and "replaced by " + current in said.getvalue(), said.getvalue()
                assert "CANDIDATE" not in (board / "board.jsonl").read_text()
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_an_owed_dispatch_overtaken_by_the_planned_dispatch_of_a_newer_ready_leaves_that_one_requested(self):
        # The candidate that replaced this one came from the board's own plan: its dispatch posted its request, so
        # clearing the owed entry loses nothing. (A candidate prepared by hand is the coordinator's to hand out.)
        sys.path.insert(0, str(SCRIPTS))
        try:
            import board as module
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                proj = Path(t).resolve()
                self._init_git(proj)
                board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
                post = [sys.executable, SCRIPTS / "board.py", board]
                run(*post, "member", "a")
                run(*post, "member", "v", "role=verifier")
                run(*post, "ready", "a", text="done a")
                (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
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
                with mock.patch.object(module.subprocess, "run", overtaken), \
                        contextlib.redirect_stdout(io.StringIO()) as said:
                    module.main(["board.py", str(board), "dispatch"])
                current = json.loads((board / "verification.json").read_text())["candidate"]
                assert "replaced by " + current in said.getvalue(), said.getvalue()
                requests = [p for p in map(json.loads, (board / "board.jsonl").read_text().splitlines()) if p.get("requests")]
                assert [(p["requests"], p["to"]) for p in requests] == [(current, ["v"])], requests
                assert "owed_dispatch" not in json.loads((board / "members.json").read_text())
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_verifier_registered_after_the_planned_candidate_gets_its_test_command(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "plan", "init", "Plan", "detached_checks=off").strip())
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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

    def test_the_commit_after_a_shared_accept_takes_the_verified_files_whatever_was_staged(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)

            def verified(check):
                board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Index", "detached_checks=off")
                post = [sys.executable, SCRIPTS / "board.py", board]
                gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
                run(*post, "member", "w")
                run(*post, "member", "v", "role=verifier")
                run(*post, "ready", "w", text="done")
                cand = json.loads(run(*gate, "prepare", "shared", "--check", check))["candidate"]
                run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
                return gate, cand

            def landed(gate, cand):
                line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
                return subprocess.run(line[len("Commit with: "):].replace("<message>", "land"), shell=True, cwd=proj,
                                      check=True, capture_output=True, text=True).stdout

            # Staged, then edited (MM): the commit takes the bytes the check saw, not the staged ones.
            (proj / "file.txt").write_text("staged\n")
            g("add", "file.txt")
            (proj / "file.txt").write_text("checked\n")
            landed(*verified("grep -qx checked file.txt"))
            assert g("show", "HEAD:file.txt") == "checked" and g("status", "--porcelain") == ""

            # A deletion staged while the file is still there: the file stays, and there is nothing to commit.
            g("rm", "-q", "--cached", "file.txt")
            assert "Nothing to commit" in landed(*verified("test -f file.txt"))
            assert g("status", "--porcelain") == "" and g("ls-tree", "--name-only", "HEAD") == "file.txt"

            # A staged subset, beside a deletion left unstaged: both go into the commit.
            (proj / "new.txt").write_text("new\n")
            g("add", "new.txt")
            (proj / "file.txt").unlink()
            landed(*verified("test -f new.txt && test ! -e file.txt"))
            assert g("ls-tree", "--name-only", "HEAD") == "new.txt" and g("status", "--porcelain") == ""

            # A file a line-ending rule converts one way only: a fresh checkout would not bring back what the check read.
            g("config", "core.autocrlf", "input")
            (proj / "new.txt").write_bytes(b"dos\r\n")
            gate, cand = verified("test -s new.txt")
            line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
            turned = subprocess.run(line[len("Commit with: "):].replace("<message>", "land"), shell=True, cwd=proj,
                                    capture_output=True, text=True)
            assert turned.returncode and "a fresh checkout of the commit would not bring back new.txt" in turned.stderr, turned.stderr
            assert g("diff", "--cached", "--name-only") == "", "a refused commit leaves the index as it was"
            g("config", "--unset", "core.autocrlf")
            (proj / "new.txt").write_text("new\n")

            # Run data staged between the acceptance and the commit never reaches the commit.
            (proj / "new.txt").write_text("unix\n")
            gate, cand = verified("grep -qx unix new.txt")
            line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
            (proj / ".swarm" / "notes").write_text("mine")
            g("add", "-f", ".swarm/notes")
            late = subprocess.run(line[len("Commit with: "):].replace("<message>", "land"), shell=True, cwd=proj,
                                  capture_output=True, text=True)
            assert late.returncode and ".swarm/notes" in late.stderr, late.stderr
            g("reset", "-q", "--", ".swarm/notes")
            (proj / ".swarm" / "notes").unlink()
            landed(gate, cand)
            assert g("show", "--name-only", "--format=", "HEAD") == "new.txt"

            # A hook can reject the commit or change its private index, but it cannot land those changes.
            g("config", "core.hooksPath", ".commit-hooks")
            hook = proj / ".commit-hooks" / "pre-commit"
            hook.parent.mkdir()
            (proj / ".git" / "info").mkdir(exist_ok=True)
            (proj / ".git" / "info" / "exclude").write_text("/.commit-hooks/\n")
            hook.write_text("echo hooked > new.txt\ngit add new.txt\n")
            hook.chmod(0o755)
            (proj / "new.txt").write_text("newer\n")
            gate, cand = verified("grep -qx newer new.txt")
            line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
            changed = subprocess.run(line[len("Commit with: "):].replace("<message>", "land"), shell=True, cwd=proj,
                                     capture_output=True, text=True)
            assert changed.returncode and "changed the verified Git tree" in changed.stderr, changed.stderr
            assert g("show", "HEAD:new.txt") == "unix"
            assert g("diff", "--cached", "--name-only") == ""

            # An independent Git process can use the real index while the hook blocks. Its staging is preserved.
            (proj / "new.txt").write_text("newer\n")
            hook.write_text("#!/bin/sh\ntouch .swarm/hook-started\nwhile ! test -f .swarm/hook-release; do sleep .05; done\n")
            gate, cand = verified("grep -qx newer new.txt")
            run(*gate, "accept", cand)
            run(sys.executable, SCRIPTS / "board.py", gate[2], "read", "coordinator")
            run(sys.executable, SCRIPTS / "board.py", gate[2], "close")
            import time
            before = g("rev-parse", "HEAD")
            with subprocess.Popen([*gate, "commit", cand, "-m", "land"], cwd=proj,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                deadline = time.monotonic() + 5
                try:
                    while not (proj / ".swarm" / "hook-started").exists() and time.monotonic() < deadline:
                        time.sleep(0.025)
                    assert (proj / ".swarm" / "hook-started").exists()
                    g("add", "new.txt")
                    # Force a different staged tree without changing any verified working-tree file.
                    g("update-index", "--chmod=+x", "new.txt")
                finally:
                    (proj / ".swarm" / "hook-release").touch()
                _, error = process.communicate(timeout=10)
                assert process.returncode and "the Git index or HEAD changed" in error, error
            assert g("rev-parse", "HEAD") == before
            assert g("diff", "--cached", "--summary") == "mode change 100644 => 100755 new.txt"
            g("reset", "-q", "--", "new.txt")
            assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land after close")
            assert g("show", "HEAD:new.txt") == "newer" and g("status", "--porcelain") == ""

    def test_a_retried_accept_and_commit_after_a_shared_landing_still_stand(self):
        """The landing moves HEAD past the commit the candidate was prepared on: a retried accept or commit read that as
        "source files changed after acceptance" and refused, while `stands` already told it apart."""
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "again", "init", "Again", "detached_checks=off")).resolve()
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            (proj / "file.txt").write_text("work\n")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
            run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
            run(*gate, "accept", cand)
            assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
            landed = subprocess.check_output(["git", "-C", str(proj), "rev-parse", "HEAD"], text=True, env=NO_GIT_ENV).strip()
            assert landed and "Already accepted %s" % cand in run(*gate, "accept", cand)
            assert "Nothing to commit: HEAD already holds the verified files" in run(*gate, "commit", cand, "-m", "land again")
            # A change made after the landing is still a change: the reading is of the commit it landed, not of any HEAD.
            (proj / "file.txt").write_text("changed since\n")
            refused = subprocess.run([*gate, "commit", cand, "-m", "land once more"], capture_output=True, text=True, env=NO_GIT_ENV)
            assert refused.returncode != 0 and "source files changed after acceptance" in refused.stderr, refused.stderr

    def test_settle_left_names_every_pending_command_of_one_run(self):
        """minus_pending took each command out of the list being walked: a second marker for one run never settled, and
        its leftovers kept refusing shared candidates."""
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            (proj / "junk.txt").write_text("a probe wrote this\n")
            sys.path.insert(0, str(SCRIPTS))
            self.addCleanup(sys.path.remove, str(SCRIPTS))
            import verify  # noqa: E402
            store = {"left": {}, "pending": {str(proj): ["cmd-a", "cmd-b"]}}
            verify.settle_left(store, proj, proj)
            assert store["pending"] == {}, store["pending"]
            assert {entry.get("command") for entry in store["left"].values()} <= {"cmd-a", "cmd-b"}
            assert any("junk.txt" in path for path in store["left"]), store["left"]

    def test_the_printed_staging_command_stages_exactly_what_was_verified(self):
        import re
        for sub in ("", "package"):
            with tempfile.TemporaryDirectory() as t:
                repo = Path(t).resolve()
                g = self._init_git(repo)
                proj = repo / sub
                (proj / ".swarm").mkdir(parents=True)
                (proj / ".swarm" / ".gitignore").write_text("integration-*\n")  # the project's own: run data shows in git status
                # a linked worktree inside the repository, under a name the shell must have quoted
                g("worktree", "add", "-q", "-b", "agent-x", str(repo / "agent work"))
                (repo / "agent work" / "scratch").write_text("work")
                post = gate = None

                def verified(check):
                    nonlocal post, gate
                    board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Stage", "detached_checks=off")
                    post = [sys.executable, SCRIPTS / "board.py", board]
                    gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
                    run(*post, "member", "w")
                    run(*post, "member", "v", "role=verifier")
                    run(*post, "ready", "w", text="done")
                    cand = json.loads(run(*gate, "prepare", "shared", "--check", check))["candidate"]
                    run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
                    return cand

                def accepted(cand):
                    line = next(line for line in run(*gate, "accept", cand).splitlines() if line.startswith("Commit with: "))
                    assert line.endswith(" commit %s -m '<message>'" % cand), line
                    return line[len("Commit with: "):].replace("<message>", "land")

                def refused(cand):
                    result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
                    assert result.returncode, result.stdout
                    return result.stderr

                def staged():
                    return g("diff", "--cached", "--name-only").splitlines()

                # the verified change, outside the project's folder when the project is a subfolder
                (repo / "file.txt").write_text("v2")
                command = accepted(verified("grep -qx v2 %s/file.txt" % shlex.quote(str(repo))))
                swarm = (sub + "/" if sub else "") + ".swarm"
                assert any(name.startswith(swarm + "/") for name in g("status", "--porcelain", "--untracked-files=all").split())
                # the commit action stages exactly the verified file and commits it, from the project's folder
                subprocess.run(command, shell=True, cwd=proj, check=True, capture_output=True)
                assert g("show", "--name-only", "--format=", "HEAD").splitlines() == ["file.txt"]
                assert staged() == [], staged()
                (repo / "file.txt").write_text("v3")
                # run data or a linked worktree staged already is refused, naming the paths and how to unstage them
                g("reset", "-q")
                for extra in (swarm, "agent work"):
                    g("add", "-f", "--", extra)
                    cand = verified("grep -qx v3 %s/file.txt" % shlex.quote(str(repo)))
                    why = refused(cand)
                    assert "Swarm's run data or a linked worktree" in why and extra in why, why
                    remedy = re.search(r"Run `(git reset -q -- [^`]+)`", why)
                    subprocess.run(remedy[1], shell=True, cwd=proj, check=True, capture_output=True)
                    assert staged() == [], staged()
                    accepted(cand)

    # The review of the 0.3.47 audit fixes.

    def _verified(self, proj, check):
        """A new run in PROJ whose one worker is ready and whose shared candidate passed CHECK: (gate, candidate, run)."""
        board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Review", "detached_checks=off")
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", "--check", check))["candidate"]
        run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
        return gate, cand, Path(board)

    def test_shared_commit_round_trips_even_files_that_clean_to_the_parent_blob(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            (proj / ".gitattributes").write_text("file.txt filter=swarm-test\n")
            g("add", ".gitattributes")
            g("commit", "-m", "Configure fixture")
            g("config", "filter.swarm-test.clean", "head -c 2")
            (proj / "file.txt").write_text("v1 plus tested bytes")
            gate, cand, _ = self._verified(proj, "grep -qx 'v1 plus tested bytes' file.txt")
            run(*gate, "accept", cand)
            refused = subprocess.run([*gate, "commit", cand, "-m", "land"], capture_output=True, text=True)
            assert refused.returncode and "would not bring back file.txt" in refused.stderr, refused.stderr
            assert g("show", "HEAD:file.txt") == "v1"
            g("config", "filter.swarm-test.smudge", "printf 'v1 plus tested bytes'")
            assert "Nothing to commit" in run(*gate, "commit", cand, "-m", "land")

    def test_publication_reports_landed_commit_and_recovers_only_the_original_index(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        import verify
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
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
            result = subprocess.run([*gate, "recover-index", cand], capture_output=True, text=True)
            assert result.returncode and "index changed since publication" in result.stderr, result.stderr
            assert g("show", ":later.txt") == "keep my staging"
            (proj / ".git/index").write_bytes(original)
            assert f"RECOVERED INDEX {revision}" in run(*gate, "recover-index", cand)
            assert g("diff", "--cached", "--name-only") == ""

    def test_shared_accept_refuses_changes_inside_a_submodule(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("commit", "-m", "add the library")
            lib = proj / "vendor" / "lib"
            for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
                g("config", *setting, cwd=lib)
            # an untracked file, then a tracked edit, inside the submodule: the verified bytes the commit cannot hold
            for inner in ("stray.txt", "file.txt"):
                (lib / inner).write_text("inner")
                gate, cand, _ = self._verified(proj, "test -s vendor/lib/%s" % inner)
                result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            inner = proj / "vendor" / "tool"
            inner.mkdir(parents=True)
            self._init_git(inner)  # cloned or started inside the tree, never registered
            (inner / "edit.txt").write_text("uncommitted")
            gate, cand, _ = self._verified(proj, "test -s vendor/tool/edit.txt")
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and "vendor/tool/ is a Git repository of its own" in result.stderr, result.stderr
            # staged as a bare pointer, clean inside: still a repository no .gitmodules entry names
            subprocess.run(["git", "-C", str(inner), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(inner), "commit", "-qm", "inner"], check=True)
            subprocess.run(["git", "-C", str(proj), "add", "vendor/tool"], check=True, capture_output=True)
            gate, cand, _ = self._verified(proj, "test -s vendor/tool/edit.txt")
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and "vendor/tool is a Git repository of its own that no .gitmodules entry names" in result.stderr, result.stderr
            g("reset", "-q", "--", "vendor/tool")
            # ignored, it is no source and nothing stages it: a new candidate is accepted
            (proj / ".gitignore").write_text("vendor/\n")
            gate, cand, _ = self._verified(proj, "true")
            assert "ACCEPTED" in run(*gate, "accept", cand)

    def test_shared_accept_refuses_what_staging_leaves_out_of_a_submodule(self):
        import re
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("config", "-f", ".gitmodules", "submodule.vendor/lib.ignore", "all")
            g("add", ".gitmodules")
            g("commit", "-m", "add the library, its changes hidden from status")
            lib = proj / "vendor" / "lib"
            for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
                g("config", *setting, cwd=lib)

            def refused(check):
                gate, cand, _ = self._verified(proj, check)
                result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            inner = proj / "tool"
            inner.mkdir()
            gi = self._init_git(inner)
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
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and "tool is a Git repository of its own that no .gitmodules entry names" in result.stderr
            gi("reset", "-q", "--hard", "HEAD~1")
            # a path with a newline in it is quoted in a message, so it cannot break it or forge a line
            odd = proj / "odd\nACCEPTED x"
            odd.mkdir()
            self._init_git(odd)
            gate, cand, _ = self._verified(proj, "true")
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and '"odd\\nACCEPTED x/" is a Git repository of its own' in result.stderr, result.stderr
            assert "\nACCEPTED" not in result.stderr

    def test_verify_refuses_malformed_input_naming_what_to_do(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Base", "detached_checks=off")
            result = subprocess.run([sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "isolated", "--check", "true",
                                     "--base=--output=x"], capture_output=True, text=True)
            assert result.returncode and "--base takes a ref" in result.stderr, result.stderr
            # a candidate file cut short names what to do, not the field it lacks
            Path(board, "verification.json").write_text("{}")
            result = subprocess.run([sys.executable, SCRIPTS / "verify.py", board, proj, "accept", "c" * 16],
                                    capture_output=True, text=True)
            assert result.returncode and "superseded" in result.stderr, result.stderr

    def test_a_replacement_between_file_and_folder_fingerprints_alike_staged_or_not(self):
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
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
        import re
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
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
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and ".swarm/note.txt" in result.stderr, result.stderr
            remedy = re.search(r"Run `(git reset -q -- [^`]+)`", result.stderr)
            subprocess.run(remedy[1], shell=True, cwd=proj, check=True, capture_output=True)
            assert g("diff", "--cached", "--name-only", "--no-renames") == "notes.txt"
            run(*gate, "accept", cand)

    def test_shared_accept_prints_the_staging_command_without_asking_git_again(self):
        import contextlib
        import io
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Late", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier", "id=agent-v")
            run(*post, "member", "v2", "role=verifier")

            def table():
                return json.loads((board / "verification.json").read_text())

            def last():
                posts = [json.loads(line) for line in (board / "board.jsonl").read_text().splitlines() if line.strip()]
                return [post for post in posts if not post.get("brief")][-1]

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
            # Only what the resume wrote counts: an earlier coordinator request addressed to the verifier would match
            # the same filter and prove nothing about the resume.
            posts_now = [json.loads(line) for line in (board / "board.jsonl").read_text().splitlines() if line.strip()]
            successor = verifier_now(board)
            # The successor the late verdict registered is held for the candidate after the one it rejected, so a resume
            # owes it no wake at all: an earlier request or the verdict's own BRIEF is not what a resume wrote.
            after_resume = [post for post in posts_now
                            if post["seq"] > late["seq"] and successor in post.get("to", []) and not post.get("brief")]
            assert after_resume == [], after_resume  # the verdict's own BRIEF is not a resume wake
            # a verdict on the candidate on the table still ends its review and withdraws its pass
            run(*post, "post", "coordinator", "@v please review candidate %s again" % b)
            run(*post, "read", verifier_now(board))  # the verifier in v's place takes the review over
            run(*post, "verdict", verifier_now(board), text=verdict("blocked", note="the check skips the tab case"))
            assert last()["candidate"] == b, last()
            assert "verified_by" not in table(), table().get("verified_by")
            run(*gate, "accept", b, ok=False)
            run(*post, "verdict", "v2", text=passing(run(*gate, "test", b, "v2").splitlines()[-1]))
            # one naming a superseded candidate leaves the table alone, and so does acceptance
            run(*post, "verdict", verifier_now(board), text=verdict("blocked", a, note="never mind"))
            assert last()["candidate"] == a and table()["verified_by"] == "v2"
            assert "ACCEPTED" in run(*gate, "accept", b)

    def test_a_piece_verdict_withdraws_the_report_its_verifier_read(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Piece", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")

            def last():
                posts = [json.loads(line) for line in (board / "board.jsonl").read_text().splitlines() if line.strip()]
                return [post for post in posts if not post.get("brief")][-1]

            run(*post, "ready", "w", ANSWERS, text="done")
            a = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
            run(*post, "post", "coordinator", "@v please test candidate %s" % a)
            run(*post, "read", "v")
            run(*post, "verdict", "v", text=verdict("blocked", a, note="the check cannot run"))
            run(*post, "ready", "w", ANSWERS, text="fixed")
            run(*post, "read", "v")  # v has read w's new READY
            json.loads(run(*gate, "prepare", "shared", "--check", "true"))
            next_candidate = json.loads((board / "verification.json").read_text())["candidate"]
            run(*post, "post", "coordinator", "@v please test the next candidate")  # not read yet
            # The NOT PASSED answers the READY its verifier reviewed, which the candidate on the table holds.
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["w"], "still drops tabs"))
            assert last()["candidate"] == next_candidate and last()["rejects"] == ["w"], last()
            run(*gate, "prepare", "shared", "--check", "true", ok=False)  # w is no longer ready
            # A verifier that read no READY answers the candidate on the table, and names the workers it rejects.
            run(*post, "ready", "w", ANSWERS, text="fixed again")
            third = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
            run(*post, "verdict", verifier_now(board), text=verdict("fail", None, ["w"], "the old build also leaked"))
            assert last()["candidate"] == third and last()["rejects"] == ["w"], last()
            # The rejection withdrew w's READY, so the next candidate waits for the answer it owes.
            run(*gate, "prepare", "shared", "--check", "true", ok=False)

    def test_a_verdict_naming_no_candidate_answers_the_one_its_verifier_tested_or_was_asked_to(self):
        def fresh(check="true"):
            """A board with one worker and one verifier, the worker READY, and the candidate its READY made."""
            t = tempfile.TemporaryDirectory()
            self.addCleanup(t.cleanup)
            proj = Path(t.name).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Bound", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            return board, post, gate, json.loads(run(*gate, "prepare", "shared", "--check", check))["candidate"]

        def last(board):
            posts = [json.loads(line) for line in (board / "board.jsonl").read_text().splitlines() if line.strip()]
            return [post for post in posts if not post.get("brief")][-1]

        # A post that only mentions a candidate asks for no test: the verdict answers the READY it reviewed.
        board, post, gate, a = fresh()
        run(*post, "post", "coordinator", "@v candidate %s is on the table, more soon" % a)
        run(*post, "read", "v")
        run(*post, "ready", "w", text="again")
        b = json.loads(run(*gate, "prepare", "shared", "--check", "true"))["candidate"]
        run(*post, "verdict", "v", text=verdict("blocked", note="the suite cannot start"))
        assert last(board)["candidate"] == b, last(board)

        # One that asks for the candidate does bind the verdict to it, over the newer READY on the table.
        board, post, gate, a = fresh()
        run(*post, "post", "coordinator", "@v please test candidate %s" % a)
        run(*post, "read", "v")
        run(*post, "ready", "w", text="again")
        json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        run(*post, "verdict", "v", text=verdict("blocked", note="the suite cannot start"))
        assert last(board)["candidate"] == a, last(board)

        # The candidate the verifier tested answers it too, with a newer one on the table: a pass it has not posted is
        # no verdict, so the newer candidate leaves it alive to file this one.
        board, post, gate, a = fresh()
        run(*gate, "test", a, "v")
        run(*post, "ready", "w", text="again")
        json.loads(run(*gate, "prepare", "shared", "--check", "true"))
        run(*post, "verdict", "v", text=verdict("blocked", note="what I tested never built"))
        assert last(board)["candidate"] == a, last(board)

    def test_shared_accept_counts_only_a_registration_the_commit_will_hold(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            # the pointer is staged, its registration is not: .gitmodules is untracked and ignored
            g("rm", "-q", "--cached", ".gitmodules")
            (proj / ".git" / "info" / "exclude").write_text(".gitmodules\n")
            gate, cand, _ = self._verified(proj, "true")
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and "vendor/lib is a Git repository of its own that no .gitmodules entry names" in result.stderr, result.stderr

    def test_checks_that_fill_in_a_submodule_of_an_isolated_candidate_do_not_pass(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("commit", "-q", "-m", "add the library")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Filled", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            g("switch", "-q", "-c", "work")
            (proj / "file.txt").write_text("v2")
            g("commit", "-q", "-am", "work")
            commit = g("rev-parse", "HEAD")
            g("switch", "-q", "main")
            run(*post, "ready", "w", commit, text="done")
            # the candidate's checkout has the submodule empty; a check fills it in and reads a file the landed commit will not bring
            check = "git -c protocol.file.allow=always submodule update --init -q vendor/lib && test -s vendor/lib/file.txt"
            cand = json.loads(run(*gate, "prepare", "isolated", "--check", check))["candidate"]
            result = subprocess.run([*gate, "test", cand, "v"], capture_output=True, text=True)
            assert result.returncode and "the checks changed files in the candidate's checkout" in result.stderr, (result.stdout, result.stderr)
            assert "VERIFIED" not in result.stdout
            # filled in by hand between prepare and test, the checkout is no longer the one prepared
            made = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
            subprocess.run(["git", "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q", "vendor/lib"],
                           cwd=made["path"], check=True, capture_output=True)
            result = subprocess.run([*gate, "test", made["candidate"], "v"], capture_output=True, text=True)
            assert result.returncode and "changed since it was prepared" in result.stderr, (result.stdout, result.stderr)

    def test_a_deinitialised_submodule_voids_a_shared_pass_that_read_it(self):
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as t_inner, tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            inner, library, proj = Path(t_inner).resolve(), Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(inner)
            gl = self._init_git(library)
            gl("-c", "protocol.file.allow=always", "submodule", "add", str(inner), "deps/inner")
            gl("commit", "-m", "add inner")
            g = self._init_git(proj)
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
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and "vendor/lib/deps/inner is not checked out" in result.stderr, result.stderr
            (proj / "vendor" / "lib" / "deps" / "inner" / "dropped.txt").unlink()
            g("-C", "vendor/lib", "-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init")
            assert verify.source_digest(proj) == checked
            gate, cand, _ = self._verified(proj, "test -s vendor/lib/file.txt")
            g("submodule", "deinit", "-q", "-f", "vendor/lib")  # the file the check read is gone
            result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
            assert result.returncode and "source files changed" in result.stderr, (result.stdout, result.stderr)
            # the isolated view is unchanged: an empty submodule and a clean checked-out one stand for one commit
            empty = verify.source_digest(proj, pointers=True)
            g("-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init")
            assert verify.source_digest(proj, pointers=True) == empty

    def test_an_accept_retry_runs_the_index_guards_again(self):
        import re
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            (proj / "file.txt").write_text("v2")
            (proj / "new.txt").write_text("new")
            gate, cand, _ = self._verified(proj, "grep -qx v2 file.txt && test -s new.txt")
            assert "ACCEPTED" in run(*gate, "accept", cand)

            def refused():
                result = subprocess.run([*gate, "accept", cand], capture_output=True, text=True)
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
            assert again.returncode == 0 and "Nothing to commit: HEAD already holds the verified files" in again.stdout, (again.stdout, again.stderr)

    # A check's output goes to a log under the run folder; the verifier sees a summary and a bounded tail.

    def _checked(self, proj, *checks, env=None):
        """A new run in PROJ whose one worker is ready, and a shared candidate of CHECKS tested once:
        (gate, prepared candidate, run, the test's result)."""
        board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "logs", "init", "Logs", "detached_checks=off")
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        run(*post, "ready", "w", text="done")
        cand = json.loads(run(*gate, "prepare", "shared", *[arg for check in checks for arg in ("--check", check)]))
        result = subprocess.run([*gate, "test", cand["candidate"], "v"], capture_output=True, text=True, env=env)
        return gate, cand, Path(board), result

    def test_a_passing_check_shows_its_summary_and_tail_and_logs_everything(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            (proj / "app.txt").write_text("ok")
            _, cand, board, result = self._checked(proj, "echo one; echo two >&2; echo three; echo four >&2; exit 1")
            assert result.returncode
            log = board / "checks" / f"{cand['candidate']}-attempt01-check01.log"
            assert log.read_text() == "one\ntwo\nthree\nfour\n"
            assert "one\ntwo\nthree\nfour\n(the last 4 of 4 lines; " in result.stdout, result.stdout

    def test_a_timed_out_check_leaves_what_it_printed_in_its_log(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            from unittest import mock
            with tempfile.TemporaryDirectory() as t, tempfile.TemporaryFile() as output:
                with mock.patch.object(verify, "MAX_CHECK_OUTPUT", 1 << 20):
                    with self.assertRaises(verify.CheckOutputLimit):
                        verify.run_check("head -c 2097152 /dev/zero", t, 10, output)
                assert output.tell() == 1 << 20
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_background_logging_does_not_extend_a_completed_check(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        import verify
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryFile() as output:
            assert verify.run_check("yes background & printf 'foreground\\n'; exit 0", t, 0.5, output) == 0
            output.seek(0)
            assert b"foreground\n" in output.read()

    def test_checks_report_untracked_outputs_and_can_write_to_the_output_directory(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            _, _, _, result = self._checked(proj, "touch coverage.xml")
            assert result.returncode and "new untracked files: coverage.xml" in result.stderr, result.stderr
            assert "SWARM_VERIFY_OUTPUT_DIR" in result.stderr
            (proj / "coverage.xml").unlink()
            _, _, _, result = self._checked(proj, 'touch "$SWARM_VERIFY_OUTPUT_DIR/coverage.xml"')
            assert result.returncode == 0, result.stderr
            assert not (proj / "coverage.xml").exists()

    def test_logs_change_nothing_verification_records_or_accepts(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            source = proj / "file.txt"
            mtime = source.stat().st_mtime_ns
            source.write_text("v2")
            g("config", "core.trustctime", "false")
            # A same-size edit at the index timestamp must trigger Git's content check when using a private index.
            os.utime(source, ns=(mtime, mtime))
            os.utime(proj / ".git/index", ns=(mtime, mtime))
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "logs", "init", "Logs", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "cat file.txt; echo checked"))
            prepared = json.loads((board / "verification.json").read_text())
            first = run(*gate, "test", cand["candidate"], "v")
            again = run(*gate, "test", cand["candidate"], "v")
            # the line and the record are what they were: the attempt and the pass are all a test adds
            assert first.splitlines()[-1] == again.splitlines()[-1] == f"VERIFIED {cand['candidate']} {cand['digest']}", again
            tested = json.loads((board / "verification.json").read_text())
            # the attempt and the pass are all a test adds, and that the pass's verifier was active when it gave it
            assert {k: v for k, v in tested.items() if k not in ("attempt", "verified_by", "verifier_active")} == prepared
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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            from unittest import mock
            with tempfile.TemporaryDirectory() as t:
                logs = Path(t)
                # both count the logs before either has made its own
                with mock.patch.object(Path, "glob", lambda *a, **k: iter(())):
                    first, second = verify.reserve(logs, "cand"), verify.reserve(logs, "cand")
                assert (first, second) == (1, 2), (first, second)
                assert sorted(p.name for p in logs.iterdir()) == ["cand-attempt01-check01.log", "cand-attempt02-check01.log"]
                assert verify.reserve(logs, "cand") == 3
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_logs_stay_out_of_an_isolated_candidate(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            _, _, board, post, gate = self._isolated_candidate(proj, lambda g: ((proj / "file.txt").write_text("v2"), g("add", "file.txt")))
            cand = json.loads(run(*gate, "prepare", "isolated", "--check", "cat file.txt"))
            line = run(*gate, "test", cand["candidate"], "v").splitlines()[-1]
            assert line == f"VERIFIED {cand['candidate']} {cand['commit']}"
            assert (Path(board) / "checks" / f"{cand['candidate']}-attempt01-check01.log").read_text() == "v2"
            run(*post, "verdict", "v", text=passing(line))
            assert "ACCEPTED " in run(*gate, "accept", cand["candidate"])


class DiffHygiene(unittest.TestCase):
    """`prepare` refuses a candidate whose change has a mechanical defect its worker did not declare."""

    BIG = "".join(f"line {n}\n" for n in range(30))

    def _prepare(self, files, changes, report="done", mode="isolated", flags=(), keep=None, declares=(), in_process=False):
        """The result of `prepare MODE FLAGS` for one worker that turned FILES into CHANGES (None deletes) and reported
        REPORT, declaring DECLARES (`kind:target`). The project is made in KEEP, when given, and left there.
        IN_PROCESS reads the diff guards here instead (`_hygiene`), on the same board and commits."""
        with tempfile.TemporaryDirectory() as t:
            proj = Path(keep or t).resolve()

            def g(*args):
                return subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, text=True,
                                      env=NO_GIT_ENV).stdout.strip()
            g("init", "-b", "main")
            for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
                g("config", *setting)
            for name, content in files.items():
                (proj / name).parent.mkdir(parents=True, exist_ok=True)
                (proj / name).write_text(content)
            g("add", ".")
            g("commit", "-m", "init")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "hyg", "init", "Hygiene", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
            return subprocess.run([sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", mode, "--check", "true", *flags],
                                  capture_output=True, text=True)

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
        sys.path.insert(0, str(SCRIPTS)) if str(SCRIPTS) not in sys.path else None  # called hundreds of times
        import verify  # noqa: E402
        assert set(flags[::2]) <= {"--allow"}, flags
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

            def g(*args: str) -> str:
                return subprocess.run(["git", "-C", str(proj), "-c", "core.hooksPath=/dev/null", "-c", "user.name=T", "-c",
                                       "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                                      check=True, capture_output=True, text=True, env=NO_GIT_ENV).stdout.strip()
            g("init", "-q", "-b", "main")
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
        sys.path.insert(0, str(SCRIPTS)) if str(SCRIPTS) not in sys.path else None
        import verify  # noqa: E402
        assert set(flags[::2]) <= {"--allow"}, flags  # the only flag these fixtures pass
        try:
            allowed = verify.allowances(list(flags[1::2]) or None)
            recorded = verify.inputs(board, mode)
            if mode == "isolated":
                verify.check_hygiene(board, proj, base, commit[0], recorded, [verify.repository(proj)[1]], allowed)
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
        board = next((Path(temp.name) / ".swarm").glob("hyg-*"))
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        lines = 30000
        swift = 'let globs = """\n' + "    src/a/*.go\n" * lines + '"""\nlet n = helper()\n'
        start = time.monotonic()
        code = verify.strip_comments("App.swift", swift)
        assert time.monotonic() - start < 3, "quadratic: the old pattern takes over ten seconds here"
        assert "helper()" in code and code.count("/*") == lines  # the triple-quoted block is a string, kept whole
        unclosed = verify.strip_comments("a.go", "package a\n/* open\nvar x = Helper()\n")
        assert unclosed == "package a\n" and verify.strip_comments("a.go", "var a = 1 /* c */ + 2 // d\n") == "var a = 1  + 2 \n"
        start = time.monotonic()
        assert verify.imports_symbol("app.go", "package a\n" + "x /* y\n" * lines, "Helper", "a/lib.go") is False
        assert time.monotonic() - start < 3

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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            for exact in (False, True):
                assert not verify.imports_symbol("c.ts", "import { current as old } from './m'\nold()\n", "old", "m.ts", exact)
                assert verify.imports_symbol("c.ts", "import { old as current } from './m'\n", "old", "m.ts", exact)
                assert not verify.imports_symbol("c.py", "from pkg.m import current as old\nold()\n", "old", "pkg/m.py", exact)
                assert verify.imports_symbol("c.py", "from pkg.m import (\n    old as current,\n)\n", "old", "pkg/m.py", exact)
                # A comment between the names hides none of them.
                for source in ("import {\n  current, // note\n  old,\n} from './m'\n", "import { current, /* x */ old } from './m'\n",
                               "const {\n  a, // note\n  old\n} = require('./m')\n"):
                    assert verify.imports_symbol("c.ts", source, "old", "m.ts", exact), source
        finally:
            sys.path.remove(str(SCRIPTS))
        ts = {"m.ts": "export function old() {}\nexport function current() {}\n", "app.ts": "import { current as old } from './m'\nold()\n"}
        self._passes(self._issues(ts, {"m.ts": "export function current() {}\n"}), "TypeScript")
        py = {"m.py": "def old():\n    return 1\n\n\ndef current():\n    return 2\n", "app.py": "from m import current as old\nold()\n"}
        self._passes(self._issues(py, {"m.py": "def current():\n    return 2\n"}), "Python")

    def test_a_namesake_hides_no_literal_require_or_dynamic_import_of_the_module_a_symbol_left(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            for source, expected in (
                    ("const { old } = require('./lib')\nold()\n", True), ("require('./lib').old()\n", True),
                    ("const lib = require('./lib')\nlib.old()\n", True), ("const m = await import('./lib.js')\nm.old()\n", True),
                    ("const { old } = await import('./lib')\n", True), ("const { old } = require('./twin')\n", False),
                    ("require('./twin').old()\n", False), ("const t = require('./twin')\nt.old()\n", False),
                    ("const { current: old } = require('./lib')\nold()\n", False)):
                assert verify.imports_symbol("app.js", source, "old", "lib.ts", True) is expected, source
            assert not verify.imports_symbol("app.js", "const { current: old } = require('./lib')\nold()\n", "old", "lib.ts")
        finally:
            sys.path.remove(str(SCRIPTS))
        files = {"lib.ts": "export function old() {}\nexport const kept = 1\n", "twin.ts": "export function old() {}\n",
                 "app.js": "const { old } = require('./lib')\nold()\n", "use_twin.js": "const { old } = require('./twin')\nold()\n"}
        refused = self._issues(files, {"lib.ts": "export const kept = 1\n"})
        self._refused(refused, "require of the module it left", "app.js:1", unsaid=("use_twin.js",))

    def test_the_import_rules_read_the_shapes_they_were_written_for(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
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
            assert verify.imports_symbol("c.ts", "import * as api from './m'\napi.sym()\n", "sym", "src/m.ts", True)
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
            said = verify.declared("- REWRITE: src/a.py (the task asks for it)\nsee REWRITE: no.py", "```\nopen", "NEWLINE: cfg")
            assert said["REWRITE"] == {"src/a.py (the task asks for it"} and said["NEWLINE"] == {"cfg"}, said
            assert verify.meant(said["REWRITE"] | {"cfg test.txt", "b.py, see above"}, {"src/a.py", "cfg", "cfg test.txt", "b.py"}) == {
                "src/a.py", "cfg test.txt", "b.py"}
            assert verify.declared("REWRITE: ./a/b.py\n`REFORMAT: c.ts`\nREMOVED: Thing, REWRITE:\nnext") == {
                "REWRITE": {"a/b.py"}, "REFORMAT": {"c.ts"}, "REMOVED": {"Thing"}, "NEWLINE": set()}
            assert verify.declared("REMOVED: helper: unused\nREMOVED: `other`: legacy") == {
                "REWRITE": set(), "REFORMAT": set(), "REMOVED": {"helper", "other"}, "NEWLINE": set()}
            # A READY with the ready action's fields declares its declares alone, whatever its text says; an older
            # READY, which has no answers field, still declares by its lines.
            fields = {"text": "READY\nREWRITE: words.py", "answers": {}, "declares": ["REMOVED: helper", "NEWLINE: ./cfg"]}
            older = {"text": "READY\nREWRITE: old.py"}
            assert verify.declared(fields, older) == {
                "REWRITE": {"old.py"}, "REFORMAT": set(), "REMOVED": {"helper"}, "NEWLINE": {"cfg"}}
        finally:
            sys.path.remove(str(SCRIPTS))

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
        abbrev = subprocess.run([sys.executable, SCRIPTS / "verify.py", "/nonexistent", "/nonexistent", "test", "--time", "60", "abc", "v"],
                                capture_output=True, text=True)
        assert abbrev.returncode != 0 and "unrecognized arguments: --time" in abbrev.stderr, abbrev.stderr


class BaselineDiff(unittest.TestCase):
    """`prepare --baseline-diff` waives a check that fails on the candidate's base in the same way, and nothing else."""

    def _test(self, before, after, *flags, mode="isolated", checks=("sh check.sh",), files=None, changes=None):
        """(the result of `test`, the candidate, the run) for a worker that turned check.sh from BEFORE into AFTER, in
        a project that also holds FILES and where the worker also wrote CHANGES; CHECKS are the candidate's."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        proj = Path(temp.name).resolve()

        def g(*args):
            return subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, text=True,
                                  env=NO_GIT_ENV).stdout.strip()
        g("init", "-b", "main")
        for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
            g("config", *setting)
        (proj / "check.sh").write_text(before)
        for name, content in (files or {}).items():
            (proj / name).write_text(content)
        g("add", ".")
        g("commit", "-m", "init")
        board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "base", "init", "Baseline", "detached_checks=off")
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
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
        prepared = subprocess.run([*gate, "prepare", mode, *(arg for check in checks for arg in ("--check", check)), *flags],
                                  capture_output=True, text=True)
        if prepared.returncode:
            return prepared, None, Path(board)
        cand = json.loads(prepared.stdout)["candidate"]
        return subprocess.run([*gate, "test", cand, "v"], capture_output=True, text=True), cand, Path(board)

    OLD = 'echo "in $(pwd)"\necho "FAILED tests/test_old.py::test_a - assert 1 == 2"\necho "1 failed, 3 passed in 0.52s"\nexit 1\n'

    @staticmethod
    def _judged(before: str, after: str) -> "tuple[bool, str]":
        """(waived, why) for check.sh failing here as AFTER with the base's as BEFORE, judged in this process as
        `same_on_base` judges one check: `unjudgeable_verdicts` first, then `base_verdict` on the output as it
        compares it. Each side runs through `run_check` in a folder of its own."""
        sys.path.insert(0, str(SCRIPTS)) if str(SCRIPTS) not in sys.path else None
        import verify  # noqa: E402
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

    def test_baseline_replays_only_completed_checks_before_a_timeout(self):
        from unittest import mock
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
        from unittest import mock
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
        assert result.returncode and "Not waived: an earlier check ends or prints otherwise on the base" in result.stdout, result.stdout
        # The same exit and other output is another setup too.
        result, _, _ = self._test(self.OLD, self.OLD, "--baseline-diff", checks=("cat new.txt 2>/dev/null; echo set up", "sh check.sh"))
        assert result.returncode and "Not waived: an earlier check ends or prints otherwise on the base" in result.stdout, result.stdout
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

    @staticmethod
    def _dependency_inputs(files: "dict[str, str]", changes: "dict[str, str]") -> "list[str]":
        """`changed_dependency_inputs` of a candidate whose commit turns FILES into CHANGES (and adds new.txt), read in
        this process: what `same_on_base` names in "the candidate changes ..." before it asks the base anything."""
        sys.path.insert(0, str(SCRIPTS)) if str(SCRIPTS) not in sys.path else None
        import verify  # noqa: E402
        with tempfile.TemporaryDirectory() as temp:
            proj = Path(temp).resolve()

            def g(*args: str) -> str:
                return subprocess.run(["git", "-C", str(proj), "-c", "user.name=T", "-c", "user.email=t@example.com", "-c",
                                       "commit.gpgsign=false", *args], check=True, capture_output=True, text=True,
                                      env=NO_GIT_ENV).stdout.strip()
            g("init", "-q", "-b", "main")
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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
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
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_a_command_naming_the_project_absolutely_is_no_comparison_on_the_base(self):
        # The base replay runs the command as written in a checkout of the base commit: an absolute path into the
        # user's folder still points there, so the replay would run the candidate's own files and judge them with
        # themselves. The comparison is refused instead, and the post says why.
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        project = Path(temp.name).resolve()
        typed = Path(temp.name)  # the folder as a shell on this Mac spells it, which may not be its real path
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            assert verify.names_project("python3 %s/check.py" % project, project)
            assert verify.names_project("python3 %s/check.py --strict" % project, project)
            assert verify.names_project('sh -c "xcodebuild -project %s/App.xcodeproj"' % project, project)
            assert verify.names_project("python3 %s/check.py" % typed, typed)
            assert not verify.names_project("python3 check.py --strict", project)
            assert not verify.names_project("python3 %s2/check.py" % project, project)
            assert not verify.names_project("python3 %sApp/check.py" % project, project)
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_stale_baseline_dir_does_not_block_baseline_diff_retry(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        proj = Path(temp.name).resolve()

        def g(*args):
            return subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, text=True,
                                  env=NO_GIT_ENV).stdout.strip()

        g("init", "-b", "main")
        for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
            g("config", *setting)
        (proj / "check.sh").write_text(self.OLD)
        g("add", ".")
        g("commit", "-m", "init")
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "base", "init", "StaleBaseline", "detached_checks=off"))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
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
        result = subprocess.run([*gate, "test", cand, "v"], capture_output=True, text=True)
        assert result.returncode == 0 and result.stdout.splitlines()[-1].startswith("VERIFIED " + cand), (result.stdout, result.stderr)
        assert list(board.glob("baseline-*")) == [board / f"baseline-{cand}"]


class AnalysisGaps(unittest.TestCase):
    """Cases the diff analysis and the check runner once got wrong."""

    def setUp(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        import verify
        self.verify = verify

    def test_declarations_and_failure_counts_are_read_in_linear_time(self):
        # Both patterns took seconds on these inputs before SonarQube's S8786 rewrite.
        started = time.monotonic()
        assert self.verify.declared("REWRITE: a" + " " * 40000 + "b")["REWRITE"] == {"a" + " " * 40000 + "b"}
        assert self.verify.declared("REWRITE: a.py \t ")["REWRITE"] == {"a.py"}
        assert self.verify.normalized_failure("1" * 40000 + " x", []) == "1" * 40000 + " x"
        assert time.monotonic() - started < 2

    def _prepare(self, files, changes):
        """`prepare isolated` for one worker that turned FILES into CHANGES."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        proj = Path(temp.name).resolve()

        def g(*args):
            return subprocess.run(["git", "-C", str(proj), *args], check=True, capture_output=True, text=True,
                                  env=NO_GIT_ENV).stdout.strip()
        g("init", "-b", "main")
        for setting in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
            g("config", *setting)
        for name, content in files.items():
            (proj / name).parent.mkdir(parents=True, exist_ok=True)
            (proj / name).write_text(content)
        g("add", ".")
        g("commit", "-m", "init")
        board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "gap", "init", "Gaps", "detached_checks=off")
        post = [sys.executable, SCRIPTS / "board.py", board]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        g("switch", "-q", "-c", "work")
        for name, content in changes.items():
            (proj / name).write_text(content)
        g("add", "-A", "--", ":/", ":(exclude).swarm")
        g("commit", "-q", "-m", "work")
        commit = g("rev-parse", "HEAD")
        g("switch", "-q", "main")
        run(*post, "ready", "w", commit, text="done")
        return subprocess.run([sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "isolated", "--check", "true"],
                              capture_output=True, text=True)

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
        assert self.verify.removed_public_symbols(diff) == {"gone": ["m.ts"]}

    def test_output_left_in_the_pipe_after_exit_still_counts_toward_the_limit(self):
        from unittest import mock
        process = subprocess.Popen(["/bin/sh", "-c", "head -c 1000 /dev/zero"], stdout=subprocess.PIPE, start_new_session=True)
        self.addCleanup(process.stdout.close)
        process.wait()
        # check_output's cleanup ignores these signals; run_check's finally would restore them.
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        with tempfile.TemporaryFile() as output, mock.patch.object(self.verify, "MAX_CHECK_OUTPUT", 100):
            with self.assertRaises(self.verify.CheckOutputLimit):
                self.verify.check_output(process, "head", 10, output)
            assert output.tell() == 100

    def test_a_parenthesized_import_reads_past_a_parenthesis_in_a_comment(self):
        source = "from pkg.m import (  # the old (v1) names\n    a,  # see (x)\n    sym,\n)\n"
        assert self.verify.imports_symbol("c.py", source, "sym", "pkg/m.py")
        assert not self.verify.imports_symbol("c.py", "from pkg.m import (\n    a,  # not sym\n)\n", "sym", "pkg/m.py")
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
        from unittest import mock
        verify = self.verify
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


class LandingDataLoss(unittest.TestCase):
    """What lands, or is cleaned up, is what was verified, and nothing of the user's is lost on the way."""

    _init_git = VerifyRegressions._init_git
    _verified = VerifyRegressions._verified
    _isolated_candidate = VerifyRegressions._isolated_candidate

    def test_shared_commit_lands_when_the_project_ignores_its_run_data(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            (proj / ".gitignore").write_text(".swarm/\n")
            g("add", ".gitignore")
            g("commit", "-m", "Ignore run data")
            (proj / "file.txt").write_text("v2")
            gate, cand, _ = self._verified(proj, "grep -qx v2 file.txt")
            run(*gate, "accept", cand)
            assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
            assert g("show", "HEAD:file.txt") == "v2" and g("ls-tree", "-r", "--name-only", "HEAD", ".swarm") == ""

    def test_shared_commit_refuses_to_drop_an_executable_bit_the_checks_relied_on(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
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
            refused = subprocess.run([*gate, "commit", cand, "-m", "land"], capture_output=True, text=True)
            assert refused.returncode and "run.sh" in refused.stderr and "--chmod=+x" in refused.stderr, refused.stderr
            assert "stray.txt" not in refused.stderr, refused.stderr
            assert g("rev-parse", "HEAD") == base
            g("add", "--chmod=+x", "--", "run.sh")
            assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
            assert g("ls-tree", "HEAD", "run.sh").startswith("100755 ")

    def test_shared_commit_refuses_to_drop_a_bit_set_during_the_run_on_an_unchanged_file(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            g("config", "core.filemode", "false")
            script = proj / "runner.sh"
            script.write_text("#!/bin/sh\nexit 0\n")
            stray = proj / "stray.txt"
            stray.write_text("old\n")
            g("add", "runner.sh", "stray.txt")
            g("commit", "-m", "Add script")
            stray.chmod(0o755)  # before the run: no part of its work
            time.sleep(0.05)
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Review", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            time.sleep(0.05)
            # The run's work: the script made executable, its contents untouched, and another file edited. The stray
            # file is rewritten as it was: its bit still differs as it did before the run, and is no part of the work.
            stray.write_text("old\n")
            script.chmod(0o755)
            (proj / "file.txt").write_text("v2")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -x runner.sh"))["candidate"]
            run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
            run(*gate, "accept", cand)
            base = g("rev-parse", "HEAD")
            refused = subprocess.run([*gate, "commit", cand, "-m", "land"], capture_output=True, text=True)
            assert refused.returncode and "runner.sh" in refused.stderr and "--chmod=+x" in refused.stderr, refused.stderr
            assert "stray.txt" not in refused.stderr, refused.stderr
            assert g("rev-parse", "HEAD") == base
            g("add", "--chmod=+x", "--", "runner.sh")
            assert "COMMITTED" in run(*gate, "commit", cand, "-m", "land")
            assert g("ls-tree", "HEAD", "runner.sh").startswith("100755 ")

    def test_shared_commit_holds_every_bit_to_the_checks_when_init_recorded_no_baseline(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            g("config", "core.filemode", "false")
            script = proj / "runner.sh"
            script.write_text("#!/bin/sh\nexit 0\n")
            g("add", "runner.sh")
            g("commit", "-m", "Add script")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Review", "detached_checks=off")
            state = json.loads((Path(board) / "members.json").read_text())
            state["mode_drift"] = "unknown"  # as init leaves it when git could not list the modes
            (Path(board) / "members.json").write_text(json.dumps(state))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            script.chmod(0o755)  # the run's work: the bit alone, and another file
            (proj / "file.txt").write_text("v2")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test -x runner.sh"))["candidate"]
            run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
            run(*gate, "accept", cand)
            refused = subprocess.run([*gate, "commit", cand, "-m", "land"], capture_output=True, text=True)
            assert refused.returncode and "runner.sh" in refused.stderr and "could not record" in refused.stderr, refused.stderr

    def test_shared_commit_refuses_a_bit_the_run_turned_back_against_a_new_index_mode(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            g("config", "core.filemode", "false")
            script = proj / "runner.sh"
            script.write_text("#!/bin/sh\nexit 0\n")
            g("add", "runner.sh")
            g("commit", "-m", "Add script")
            script.chmod(0o755)  # differs from Git's 100644 before the run: recorded at init as that difference
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Review", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            # The run stages +x and commits it, then takes the bit off again, the contents as they were.
            g("add", "--chmod=+x", "--", "runner.sh")
            g("commit", "-m", "Make it executable")
            script.chmod(0o644)
            (proj / "file.txt").write_text("v2")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "test ! -x runner.sh"))["candidate"]
            run(*post, "verdict", "v", text=passing(run(*gate, "test", cand, "v").splitlines()[-1]))
            run(*gate, "accept", cand)
            refused = subprocess.run([*gate, "commit", cand, "-m", "land"], capture_output=True, text=True)
            assert refused.returncode and "runner.sh" in refused.stderr and "--chmod=-x" in refused.stderr, refused.stderr

    def test_isolated_prepare_refuses_a_checkout_a_hook_left_unlike_its_commit(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

            def change(g):
                (proj / "other.txt").write_text("work")
                g("add", "other.txt")
            g, base, board, post, gate = self._isolated_candidate(proj, change)
            hook = proj / ".git" / "hooks" / "post-merge"
            hook.write_text("#!/bin/sh\necho hooked > file.txt\n")
            hook.chmod(0o755)
            refused = subprocess.run([*gate, "prepare", "isolated", "--check", "grep -qx hooked file.txt"],
                                     capture_output=True, text=True)
            assert refused.returncode and "file.txt" in refused.stderr, refused.stderr
            assert not list(Path(board).glob("integration-*")) and not (Path(board) / "verification.json").exists()
            assert g("rev-parse", "HEAD") == base and (proj / "file.txt").read_text() == "v1"

    def test_a_replacement_candidate_keeps_a_previous_checkout_that_holds_files_of_its_own(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

            def change(g):
                (proj / "file.txt").write_text("v2")
                g("add", "file.txt")
            g, base, board, post, gate = self._isolated_candidate(proj, change)
            first = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
            diagnostic = Path(first["path"]) / "diagnostic.log"
            diagnostic.write_text("only here")
            replaced = subprocess.run([*gate, "prepare", "isolated", "--check", "true"], capture_output=True, text=True)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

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
            replaced = subprocess.run([*gate, "prepare", "isolated", "--check", "true"], capture_output=True, text=True)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Two verifiers", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "member", "v2", "role=verifier")
            run(*post, "ready", "w", text="done")
            cand = json.loads(run(*gate, "prepare", "shared", "--check", "sleep 2"))["candidate"]
            # Both are sent the same candidate: the second starts while the first one's checks run.
            first = subprocess.Popen([*gate, "test", cand, "v"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(0.8)
            second = subprocess.Popen([*gate, "test", cand, "v2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            out, err = first.communicate(timeout=60)
            assert first.returncode == 0 and "VERIFIED " + cand in out, (out, err)
            waited, told = second.communicate(timeout=60)
            # It waited its turn, and by then the candidate had passed: it runs nothing, so the pass stays the first one's.
            assert second.returncode == 0 and "post no verdict" in told and "already passed" in waited, (waited, told)
            assert "VERIFIED " + cand not in waited
            run(*post, "verdict", "v", text=passing(out.splitlines()[-1]))  # posted only after the second one ended
            assert "ACCEPTED" in run(*gate, "accept", cand)
            # A prepare still hears at once that the checkout is busy: its dispatch is owed to a waiter instead.
            with (proj / ".git" / ".verification.lock").open("a") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                refused = subprocess.run([*gate, "prepare", "shared", "--check", "true"], capture_output=True, text=True, timeout=10)
                assert refused.returncode == 1 and "already running" in refused.stderr, refused.stderr

    def test_an_isolated_candidate_whose_checkout_holds_a_mode_the_commit_does_not_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

            def change(g):
                (proj / "file.txt").write_text("v2")
                g("add", "file.txt")
            g, base, board, post, gate = self._isolated_candidate(proj, change)
            g("config", "core.filemode", "false")  # Git then sees no difference in the bit, and neither does its status
            hook = proj / ".git" / "hooks" / "post-merge"
            hook.write_text("#!/bin/sh\nchmod +x file.txt\n")
            hook.chmod(0o755)
            refused = subprocess.run([*gate, "prepare", "isolated", "--check", "test -x file.txt"], capture_output=True, text=True)
            assert refused.returncode == 1 and "executable bit" in refused.stderr and "file.txt" in refused.stderr, refused.stderr
            assert not list(Path(board).glob("integration-*"))
            hook.unlink()
            run(*gate, "prepare", "isolated", "--check", "test ! -x file.txt")

    def test_a_planned_candidate_is_prepared_when_the_swarm_folder_is_a_link(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as elsewhere:
            proj = Path(t).resolve()
            self._init_git(proj)
            (proj / ".swarm").symlink_to(Path(elsewhere).resolve(), target_is_directory=True)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Linked", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            # verify.py resolves the run to where it is stored; the project is not above that folder.
            said = run(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "shared", "--check", "true", "--when-ready")
            cand = json.loads((board / "verification.json").read_text())["candidate"]
            assert "candidate %s was prepared" % cand in said, said
            request = json.loads((board / "board.jsonl").read_text().splitlines()[-1])
            assert request["requests"] == cand and str(proj) in request["text"], request

    def test_a_planned_candidate_that_cannot_be_prepared_fails_the_command_and_asks_for_attention(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Plan", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(*post, "ready", "w", text="done")
            # A coding worker's candidate takes checks: the plan is recorded, and preparing from it fails.
            failed = subprocess.run([*gate, "prepare", "shared", "--no-checks", "--when-ready"], capture_output=True, text=True)
            assert failed.returncode == 1 and "could not be prepared" in failed.stdout, (failed.stdout, failed.stderr)

            def dispatch_items():
                return [item for item in json.loads(run(*post, "attention", "--json"))["items"] if item["kind"] == "dispatch"]
            assert len(dispatch_items()) == 1, run(*post, "attention", "--json")
            run(*post, "dispatch", ok=False)
            # A plan that prepares settles it, whoever's step runs it.
            assert "prepared" in run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
            assert not dispatch_items() and "owed_dispatch" not in json.loads((board / "members.json").read_text())

    def test_a_replaced_verifier_s_successor_is_sent_the_candidate_s_test_command(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Plan", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            run(sys.executable, SCRIPTS / "verify.py", board, proj, "prepare", "shared", "--check", "true", "--when-ready")
            run(*post, "ready", "w", text="done")
            cand = json.loads((board / "verification.json").read_text())["candidate"]
            run(*post, "read", "v")  # the request is read, so the handover does not list it as unread
            run(*post, "replace", "v", "v2")
            assert json.loads((board / "verification.json").read_text())["candidate"] == cand  # nothing is prepared anew
            first = run(*post, "read", "v2")
            assert "test %s v2" % cand in first, first

    def test_attention_calls_a_pass_stale_when_acceptance_would_refuse_it_and_only_then(self):
        def stale(board):
            report = json.loads(run(sys.executable, SCRIPTS / "board.py", board, "attention", "--json"))
            return [item["text"] for item in report["items"] if item["kind"] == "stale"]
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            (proj / "file.txt").write_text("v2")
            gate, cand, board = self._verified(proj, "grep -qx v2 file.txt")
            # A follow-up worker's READY that changes no file leaves the pass as acceptance reads it.
            run(sys.executable, SCRIPTS / "board.py", board, "member", "follow")
            run(sys.executable, SCRIPTS / "board.py", board, "ready", "follow", text="nothing to change")
            assert not stale(board), stale(board)
            assert "ACCEPTED" in run(*gate, "accept", cand)
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            (proj / "file.txt").write_text("v2")
            gate, cand, board = self._verified(proj, "grep -qx v2 file.txt")
            (proj / "file.txt").write_text("v3")  # edited after the pass, and no report says so
            assert stale(board) and "source files changed" in stale(board)[0], stale(board)
            run(*gate, "accept", cand, ok=False)

    def test_recover_index_clears_only_the_lock_its_own_dead_publication_left(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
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
            refused = subprocess.run([*gate, "recover-index", cand], capture_output=True, text=True)
            assert refused.returncode and "locked" in refused.stderr and lock.exists(), refused.stderr
            owner.write_text(json.dumps(record))
            # A lock some other process made in its place is never Swarm's to remove.
            ours = lock.read_bytes()
            lock.unlink()
            lock.write_bytes(b"someone else's index")
            refused = subprocess.run([*gate, "recover-index", cand], capture_output=True, text=True)
            assert refused.returncode and "locked" in refused.stderr and lock.read_bytes() == b"someone else's index"
            lock.unlink()
            assert (proj / ".git/index").read_bytes() == original
            lock.write_bytes(ours)
            refused = subprocess.run([*gate, "recover-index", cand], capture_output=True, text=True)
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            (proj / "notes.txt").write_text("line\n")
            g("add", "notes.txt")
            g("commit", "-m", "notes")
            board = run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Partial", "detached_checks=off")
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "KeepStanding", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            (proj / "file.txt").write_text("v2\n")
            run(*post, "ready", "w", text="done")
            first = json.loads(run(*gate, "prepare", "shared", "--check", "true"))
            line = run(*gate, "test", first["candidate"], "v").splitlines()[-1]
            run(*post, "verdict", "v", text=passing(line))
            run(*gate, "accept", first["candidate"])
            # An accepted candidate the prepare changed nothing of stays on the table: a second one would only re-run
            # the checks it passed, so none is recorded.
            reprepared = json.loads(run(*gate, "prepare", "shared", "--check", "true", "--keep-standing"))
            assert reprepared.get("standing") and reprepared["candidate"] == first["candidate"], reprepared
            current = json.loads((board / "verification.json").read_text())
            assert current.get("accepted") and current["candidate"] == first["candidate"], current
            # If verification.json is accepted while run_plan runs, dispatch must not post a test command for it.
            sys.path.insert(0, str(SCRIPTS))
            try:
                import board as board_module
                from unittest import mock
                (board / "verification-plan.json").write_text(json.dumps(["shared", "--check", "true"]))
                real = subprocess.run

                def fake_prepare(argv, *args, **kwargs):
                    if "prepare" in argv:
                        return subprocess.CompletedProcess(argv, 0, json.dumps({"candidate": first["candidate"], "standing": True}) + "\n", "")
                    return real(argv, *args, **kwargs)
                before_posts = (board / "board.jsonl").read_text().splitlines()
                with mock.patch.object(board_module.subprocess, "run", fake_prepare), \
                        contextlib.redirect_stdout(io.StringIO()) as said:
                    board_module.main(["board.py", str(board), "dispatch"])
                assert "already accepted" in said.getvalue(), said.getvalue()
                assert (board / "board.jsonl").read_text().splitlines() == before_posts
            finally:
                sys.path.remove(str(SCRIPTS))

    def test_keep_standing_keeps_a_committed_candidate_the_prepare_changed_nothing_of(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Kept", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "FollowUp", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()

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
        g = self._init_git(proj)
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Accepted", "detached_checks=off"))
        post = [sys.executable, SCRIPTS / "board.py", board]
        gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        (proj / "file.txt").write_text("v2\n")
        run(*post, "ready", "w", text="done")
        first = json.loads(run(*gate, "prepare", "shared", "--check", check))
        run(*post, "verdict", "v", text=passing(run(*gate, "test", first["candidate"], "v").splitlines()[-1]))
        run(*gate, "accept", first["candidate"])
        return g, board, post, gate, first

    def test_a_rejection_cut_short_while_the_checks_ran_withdraws_the_attempt(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as aside:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "cut", "init", "Cut", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            (proj / "file.txt").write_text("v2\n")
            run(*post, "ready", "w", text="done")
            # The check leaves the roster as a NOT VERIFIED does whose writer died before the journal had it.
            cut = Path(aside) / "cut.py"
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

    def test_a_commit_refuses_a_link_whose_target_the_index_hides(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            (proj / "new.txt").write_text("new")
            os.symlink("file.txt", proj / "alias")
            g("add", "alias", "new.txt")
            g("commit", "-q", "-m", "alias")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Link", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            g("update-index", "--assume-unchanged", "alias")
            os.remove(proj / "alias")
            os.symlink("new.txt", proj / "alias")
            (proj / "file.txt").write_text("v2\n")
            run(*post, "ready", "w", text="done")
            made = json.loads(run(*gate, "prepare", "shared", "--check", 'test "$(readlink alias)" = new.txt'))
            run(*post, "verdict", "v", text=passing(run(*gate, "test", made["candidate"], "v").splitlines()[-1]))
            run(*gate, "accept", made["candidate"])
            landed = subprocess.run([*gate, "commit", made["candidate"], "-m", "land"], capture_output=True, text=True)
            assert landed.returncode and "alias" in landed.stderr, landed.stdout + landed.stderr
            assert g("show", "HEAD:file.txt") == "v1"

    def test_a_submodule_whose_registration_was_removed_is_no_candidate(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("commit", "-q", "-m", "add library")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Registration", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            os.remove(proj / ".gitmodules")
            run(*post, "ready", "w", text="done")
            made = json.loads(run(*gate, "prepare", "shared", "--check", "test -f vendor/lib/file.txt"))
            run(*post, "verdict", "v", text=passing(run(*gate, "test", made["candidate"], "v").splitlines()[-1]))
            # The guards of the landing run at `accept`: the commit would hold the pointer and no way to fetch it.
            refused = subprocess.run([*gate, "accept", made["candidate"]], capture_output=True, text=True)
            assert refused.returncode and "vendor/lib" in refused.stderr and ".gitmodules" in refused.stderr, refused.stdout + refused.stderr

    def test_the_hygiene_scan_reads_the_board_under_its_lock(self):
        import fcntl
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Locked", "detached_checks=off"))
            sys.path.insert(0, str(SCRIPTS))
            try:
                import verify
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
                    verify.check_hygiene(board, proj, "HEAD", None, {}, [])
                assert seen == ["held"], seen
            finally:
                sys.path.remove(str(SCRIPTS))

    def test_a_commit_refuses_a_file_the_index_still_holds_as_a_link(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            os.symlink("file.txt", proj / "alias")
            g("add", "alias")
            g("commit", "-q", "-m", "alias")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Type", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            g("update-index", "--assume-unchanged", "alias")
            os.remove(proj / "alias")
            (proj / "alias").write_text("file.txt")  # the bytes a link to file.txt is stored as
            (proj / "file.txt").write_text("v2\n")
            run(*post, "ready", "w", text="done")
            made = json.loads(run(*gate, "prepare", "shared", "--check", "test ! -L alias"))
            run(*post, "verdict", "v", text=passing(run(*gate, "test", made["candidate"], "v").splitlines()[-1]))
            run(*gate, "accept", made["candidate"])
            landed = subprocess.run([*gate, "commit", made["candidate"], "-m", "land"], capture_output=True, text=True)
            assert landed.returncode and "alias" in landed.stderr, landed.stdout + landed.stderr

    def test_a_submodule_whose_url_was_removed_is_no_candidate(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("commit", "-q", "-m", "add library")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Url", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            g("config", "-f", ".gitmodules", "--unset", "submodule.vendor/lib.url")
            run(*post, "ready", "w", text="done")
            made = json.loads(run(*gate, "prepare", "shared", "--check", "test -f vendor/lib/file.txt"))
            run(*post, "verdict", "v", text=passing(run(*gate, "test", made["candidate"], "v").splitlines()[-1]))
            refused = subprocess.run([*gate, "accept", made["candidate"]], capture_output=True, text=True)
            assert refused.returncode and "vendor/lib" in refused.stderr and ".gitmodules" in refused.stderr, refused.stdout + refused.stderr

    def test_a_file_the_index_hides_is_still_a_change_after_a_shared_commit(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g, board, post, gate, first = self._accepted_shared(proj)
            assert "COMMITTED" in run(*gate, "commit", first["candidate"], "-m", "land")
            g("update-index", "--assume-unchanged", "file.txt")
            (proj / "file.txt").write_text("v3\n")
            said = run(*gate, "prepare", "shared", "--check", "true", "--when-ready")
            assert "nothing has changed since" not in said, said
            assert json.loads((board / "verification.json").read_text())["candidate"] != first["candidate"]

    def test_attention_under_a_shared_lock_repairs_nothing_through_verification(self):
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Shared lock", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            (proj / "file.txt").write_text("v2\n")
            run(*post, "ready", "w", text="done")
            made = json.loads(run(*gate, "prepare", "shared", "--check", "true"))
            run(*post, "verdict", "v", text=passing(run(*gate, "test", made["candidate"], "v").splitlines()[-1]))
            journal = board / "board.jsonl"
            with journal.open("ab") as f:
                f.write(b'{"seq":')  # a record its writer is still appending
            cut = journal.read_bytes()
            os.chmod(board / ".lock", 0o400)
            try:
                # A real process: the lock it falls back to is the shared one, which other readers hold with it.
                subprocess.run([*post, "attention", "--json"], capture_output=True, text=True)
            finally:
                os.chmod(board / ".lock", 0o600)
            assert journal.read_bytes() == cut

    def test_a_pointer_that_never_had_a_registration_survives_another_change_to_gitmodules(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/old")
            g("config", "-f", ".gitmodules", "--remove-section", "submodule.vendor/old")
            g("add", ".gitmodules")
            g("commit", "-q", "-m", "one registered, one not")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Legacy", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            g("config", "-f", ".gitmodules", "submodule.vendor/lib.branch", "main")
            run(*post, "ready", "w", text="done")
            made = json.loads(run(*gate, "prepare", "shared", "--check", "true"))
            run(*post, "verdict", "v", text=passing(run(*gate, "test", made["candidate"], "v").splitlines()[-1]))
            assert "ACCEPTED" in run(*gate, "accept", made["candidate"])

    def test_a_commit_that_landed_is_reported_though_its_record_could_not_be_saved(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g, board, _, _, first = self._accepted_shared(proj)
            sys.path.insert(0, str(SCRIPTS))
            try:
                import verify
                real = verify.save_candidate

                def full(run_dir, candidate):
                    if candidate.get("landed"):
                        raise OSError("disk full")
                    return real(run_dir, candidate)

                with mock.patch.object(verify, "save_candidate", full), contextlib.redirect_stdout(io.StringIO()) as said, \
                        contextlib.redirect_stderr(io.StringIO()):
                    verify.commit(board, proj, first["candidate"], "land")
            finally:
                sys.path.remove(str(SCRIPTS))
            assert "COMMITTED " + first["candidate"] in said.getvalue(), said.getvalue()
            assert g("show", "HEAD:file.txt") == "v2"

    def test_exact_mismatch_preserves_verified_by_and_candidate_state(self):
        with tempfile.TemporaryDirectory() as t_sub, tempfile.TemporaryDirectory() as t:
            library, proj = Path(t_sub).resolve(), Path(t).resolve()
            self._init_git(library)
            g = self._init_git(proj)
            g("-c", "protocol.file.allow=always", "submodule", "add", str(library), "vendor/lib")
            g("commit", "-q", "-m", "add library")
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Exact", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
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
        with tempfile.TemporaryDirectory() as t:
            proj = Path(t).resolve()
            g = self._init_git(proj)
            board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "reg", "init", "Standing", "detached_checks=off"))
            post = [sys.executable, SCRIPTS / "board.py", board]
            gate = [sys.executable, SCRIPTS / "verify.py", board, proj]
            run(*post, "member", "w")
            run(*post, "member", "v", "role=verifier")
            g("switch", "-q", "-c", "work")
            (proj / "file.txt").write_text("v2")
            g("commit", "-q", "-am", "work")
            work = g("rev-parse", "HEAD")
            g("switch", "-q", "main")
            run(*post, "ready", "w", work, text="done")
            made = json.loads(run(*gate, "prepare", "isolated", "--check", "true"))
            # A read-only member that nothing waits for changes nothing the candidate holds: it stands.
            run(*post, "member", "scout", "profile=investigator", "writes=0")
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
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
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
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_cleanup_signals_descendant_pids_and_reports_survivors(self):
        from types import SimpleNamespace
        from unittest import mock
        import io
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            table = "PID PPID PGID\n 10 1 10\n 11 10 11\n 12 11 1\n"
            with mock.patch.object(verify.sys, "platform", "darwin"), \
                 mock.patch.object(verify.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=table, returncode=0)):
                pids, groups = verify.descendant_snapshot(10)
            assert {10, 11, 12} <= pids and groups == {10, 11} - {os.getpgrp()}, (pids, groups)

            proc = SimpleNamespace(pid=10, poll=lambda: 0, wait=lambda **_k: 0)
            killed_pids, killed_pgs = [], []
            pg_dead = set()

            def fake_kill(pid, sig):
                killed_pids.append((pid, sig))
                if sig == 0 and pid == 12:
                    return  # pid 12 refuses to die
                if sig == 0:
                    raise ProcessLookupError

            def fake_killpg(pg, sig):
                killed_pgs.append((pg, sig))
                if sig == 0:
                    if pg in pg_dead:
                        raise ProcessLookupError
                    return
                pg_dead.add(pg)

            clock = [0.0]

            def fake_sleep(dt):
                clock[0] += dt

            for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                self.addCleanup(signal.signal, number, signal.getsignal(number))
            err = io.StringIO()
            # ExitStack, not a parenthesized `with`: CI still runs Python 3.8, which reads that as a tuple.
            with contextlib.ExitStack() as patches:
                for patch in (mock.patch.object(verify, "_descendant_snapshot_with_identities",
                                                return_value=({10, 11, 12}, {10, 11}, {10: "t10", 11: "t11", 12: "t12"})),
                              mock.patch.object(verify.os, "kill", side_effect=fake_kill),
                              mock.patch.object(verify.os, "killpg", side_effect=fake_killpg),
                              mock.patch.object(verify.time, "monotonic", side_effect=lambda: clock[0]),
                              mock.patch.object(verify.time, "sleep", side_effect=fake_sleep),
                              mock.patch.object(verify.sys, "stderr", err)):
                    patches.enter_context(patch)
                verify.cleanup(proc)
            assert (12, signal.SIGTERM) in killed_pids and (12, signal.SIGKILL) in killed_pids, killed_pids
            assert (11, signal.SIGTERM) in killed_pgs, killed_pgs
            assert "12" in err.getvalue(), err.getvalue()
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_cleanup_rescans_and_signals_descendant_spawned_around_snapshot(self):
        from types import SimpleNamespace
        from unittest import mock
        import io
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            # Call 1: initial group seed; Call 2: SIGTERM initial snapshot; Call 3: SIGTERM rescan sees pid 12!
            snapshots = iter([
                ({10}, {10}, {10: "t10"}),
                ({10, 11}, {10, 11}, {10: "t10", 11: "t11"}),
                ({10, 11, 12}, {10, 11, 12}, {10: "t10", 11: "t11", 12: "t12"}),
                ({10, 11, 12}, {10, 11, 12}, {10: "t10", 11: "t11", 12: "t12"}),
                ({10, 11, 12}, {10, 11, 12}, {10: "t10", 11: "t11", 12: "t12"}),
                ({10, 11, 12}, {10, 11, 12}, {10: "t10", 11: "t11", 12: "t12"}),
                ({10, 11, 12}, {10, 11, 12}, {10: "t10", 11: "t11", 12: "t12"}),
            ])
            proc = SimpleNamespace(pid=10, poll=lambda: 0, wait=lambda **_k: 0)
            killed_pids, killed_pgs = [], []
            dead_pids, dead_pgs = set(), set()

            def fake_kill(pid, sig):
                killed_pids.append((pid, sig))
                if sig == 0:
                    if pid in dead_pids:
                        raise ProcessLookupError
                    return
                dead_pids.add(pid)

            def fake_killpg(pg, sig):
                killed_pgs.append((pg, sig))
                if sig == 0:
                    if pg in dead_pgs:
                        raise ProcessLookupError
                    return
                dead_pgs.add(pg)

            clock = [0.0]

            def fake_sleep(dt):
                clock[0] += dt

            for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                self.addCleanup(signal.signal, number, signal.getsignal(number))
            err = io.StringIO()
            with contextlib.ExitStack() as patches:
                for patch in (mock.patch.object(verify, "_descendant_snapshot_with_identities",
                                                side_effect=lambda _pid: next(snapshots, ({10, 11, 12}, {10, 11, 12}, {10: "t10", 11: "t11", 12: "t12"}))),
                              mock.patch.object(verify.os, "kill", side_effect=fake_kill),
                              mock.patch.object(verify.os, "killpg", side_effect=fake_killpg),
                              mock.patch.object(verify.time, "monotonic", side_effect=lambda: clock[0]),
                              mock.patch.object(verify.time, "sleep", side_effect=fake_sleep),
                              mock.patch.object(verify.sys, "stderr", err)):
                    patches.enter_context(patch)
                verify.cleanup(proc)
            assert (12, signal.SIGTERM) in killed_pids, killed_pids
            assert (12, signal.SIGTERM) in killed_pgs, killed_pgs
            assert err.getvalue() == "", err.getvalue()
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_cleanup_retains_escaped_descendant_and_skips_reused_pid(self):
        from types import SimpleNamespace
        from unittest import mock
        import io
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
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
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_proc_stat_rows_parses_linux_proc(self):
        from unittest import mock
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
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
        finally:
            sys.path.remove(str(SCRIPTS))


class DetachedChecks(unittest.TestCase):
    """`verify.py … checks`: a candidate's checks run by the board's waiter with no verifier, the outcome recorded as
    the candidate's `check` from exit codes and fields alone. The board's part (queueing, posting) is faked here by
    writing the record it writes."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def _run(self, *checks, quick=(), name="proj"):
        """A run in a new repository NAME whose worker is ready, with a shared candidate of CHECKS: (board, candidate)."""
        proj = self.root / name
        proj.mkdir()
        VerifyRegressions._init_git(self, proj)
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "det", "init", "Detached", "detached_checks=off")).resolve()
        post = [sys.executable, SCRIPTS / "board.py", board]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
        run(*post, "ready", "w", text="done")
        self.gate = [sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj)]
        self.proj = proj
        flags = [*(arg for check in quick for arg in ("--quick-check", check)), *(arg for check in checks for arg in ("--check", check))]
        return board, json.loads(run(*self.gate, "prepare", "shared", *flags))["candidate"]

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

    @staticmethod
    def _verify():
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import verify
        return verify

    def test_check_classes_are_read_from_a_prefix_and_deduplicated_by_command(self):
        verify = self._verify()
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
        # the plan is compared by commands and classes; a record from before classes reads as integration checks
        self.assertTrue(verify.same_plan(["shared", "--check=unit:x"], {"mode": "shared", "checks": ["x"], "classes": ["unit"]}))
        self.assertFalse(verify.same_plan(["shared", "--check=x"], {"mode": "shared", "checks": ["x"], "classes": ["unit"]}))
        self.assertTrue(verify.same_plan(["shared", "--check=x"], {"mode": "shared", "checks": ["x"]}))
        board, cand = self._run("unit:echo u", "echo i", "hygiene:echo u", quick=("echo q",))
        record = json.loads((board / "verification.json").read_text())
        self.assertEqual(record["checks"], ["echo q", "echo u", "echo i"])
        self.assertEqual(record["classes"], ["compile", "unit", "integration"])
        # a record whose classes do not match its commands is no candidate
        with self.assertRaisesRegex(ValueError, "check classes"):
            verify.check_checks_field(board, {**record, "classes": ["unit"]}, {})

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
        for name, command in (("made", "echo 'x = 1' > made.py; exit 1"), ("edited", "echo v2 > file.txt; exit 1")):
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
        verify = self._verify()
        reasons = [{"reason": reason} for reason in ("timeout", "exit", "cannot-run")]
        self.assertEqual(verify.outcome(reasons), ("infrastructure", "cannot-run"))
        self.assertEqual(verify.outcome(reasons[:2]), ("code-failure", "exit"))
        self.assertEqual(verify.outcome([{"reason": None}, reasons[0]]), ("timeout", "timeout"))
        self.assertEqual(verify.outcome([{"reason": None}, {"reason": "waived"}]), ("green", None))
        self.assertEqual(verify.outcome(reasons[:2], "dirty"), ("infrastructure", "dirty"))

    def test_a_process_that_cannot_start_is_tried_once_more(self):
        verify = self._verify()
        board, cand = self._run("true")
        token = self._queue(board)
        real = subprocess.Popen

        def popen(args, *rest, **kwargs):
            if list(args[:2]) == ["/bin/sh", "-c"]:
                raise OSError(11, "Resource temporarily unavailable")
            return real(args, *rest, **kwargs)
        out = io.StringIO()
        from unittest import mock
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
        verify = self._verify()
        board, cand = self._run("true")
        token = self._queue(board)
        from unittest import mock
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
        verify = self._verify()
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
        self.assertIsNone(check["results"][1]["reason"])
        self.assertEqual((board / "start-checks.json").read_text(), started)

    def test_a_command_that_cannot_run_is_the_works_failure_only_when_the_candidate_took_its_file_away(self):
        proj = self.root / "proj"
        proj.mkdir()
        VerifyRegressions._init_git(self, proj)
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
        board = Path(run(sys.executable, SCRIPTS / "board.py", proj / ".swarm" / "det", "init", "Detached", "detached_checks=off")).resolve()
        post = [sys.executable, SCRIPTS / "board.py", board]
        run(*post, "member", "w")
        run(*post, "member", "v", "role=verifier")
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        from unittest import mock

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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        vectors = {"./node": ("./node", True), "tools/python3 --version": ("tools/python3", True),
                   "node script.js": ("script.js", False), "/usr/bin/python3 tools/x.py": ("tools/x.py", False),
                   ".venv/bin/python3 tools/x.py": ("tools/x.py", False), "node": None, "python3 -m pytest": None}
        for command, expected in vectors.items():
            self.assertEqual(verify.invoked_file(command), expected, command)

    def test_a_tree_git_cannot_read_is_noted_and_an_empty_lookup_is_not(self):
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402
        proj = self.root / "tree"
        proj.mkdir()
        VerifyRegressions._init_git(self, proj)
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
        from unittest import mock
        verify = self._verify()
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
        verify = self._verify()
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


class GateChecks(unittest.TestCase):
    """`verify.py … gate`: per-member compile/hygiene gates on isolated commits, lock-free while running."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    @staticmethod
    def _verify():
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import verify
        return verify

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
        VerifyRegressions._init_git(self, proj)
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
        verify = self._verify()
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
        verify = self._verify()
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
        from unittest import mock
        verify = self._verify()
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
        verify = self._verify()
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
        verify = self._verify()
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
        verify = self._verify()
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
        verify = self._verify()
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
        verify = self._verify()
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
        from unittest import mock
        verify = self._verify()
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
        from unittest import mock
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
        verify = self._verify()
        proj, _board = self._project()
        entry, ran, timeouts = self._timed_reads(verify, proj, late_times_out=False)
        self.assertEqual(ran, [], "nothing ran after a read that ran out")
        self.assertEqual(entry, {"skipped": verify.FULL_SPENT}, "the span's skip, nothing written: %s" % entry)
        self.assertEqual(timeouts, [verify.FULL_START_TIMEOUT], "the read got what was left of the span: %s" % timeouts)

    def test_a_full_checks_read_after_it_that_runs_out_is_no_clean_folder(self):
        verify = self._verify()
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
        verify = self._verify()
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
        from unittest import mock
        verify = self._verify()
        expired = subprocess.TimeoutExpired(["git"], 1)
        with mock.patch.object(verify.subprocess, "run", side_effect=expired):
            with self.assertRaises(verify.GitTimeout, msg="running out is no answer from Git"):
                verify.git(self.root, "status", optional=True, timeout=1)
        self.assertTrue(issubclass(verify.GitTimeout, ValueError), "every `except ValueError` still reads it")

    def test_git_without_a_timeout_runs_with_none(self):
        from unittest import mock
        verify = self._verify()
        done = subprocess.CompletedProcess(["git"], 0, b"out", b"")
        with mock.patch.object(verify.subprocess, "run", return_value=done) as called:
            verify.git(self.root, "status")
        self.assertIn("timeout", called.call_args.kwargs, "the timeout is passed")
        self.assertIsNone(called.call_args.kwargs.get("timeout"), "unbounded, as before")

    def test_what_a_start_measurement_left_holds_back_only_while_it_stands(self):
        verify = self._verify()
        proj, board = self._project()
        self._commit(proj, "tracked.txt", "kept\n")
        start, exclude = board / verify.START_FILE, proj / ".git" / "info" / "exclude"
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
            # Recorded as `note_left` records it, under another commit: what is in the folder is the folder's.
            left = {name: {"digest": verify.left_digest(proj / name), "command": "probe"}}
            start.write_text(json.dumps({"head": "0" * 40, "checks": {}, "left": left}))
            since(proj / name)
            self.assertEqual(name in verify.probe_output_left(board, proj), held, label)
            exclude.write_text(ignores)
            (proj / "junk.txt").unlink(missing_ok=True)
            git("checkout", "--", "tracked.txt")
        self.assertEqual(verify.read_start_record(start, "1" * 40)["left"], left, "a new commit keeps what was left")
        start.write_text("{")
        with self.assertRaises(ValueError, msg="an unreadable record is refused, never read as nothing left"):
            verify.probe_output_left(board, proj)
        self.assertIsNone(verify.refuse_probe_output(board, proj, "isolated"), "an isolated candidate is built from commits")

    def test_an_unreadable_fingerprint_is_never_read_as_the_output_gone(self):
        from unittest import mock
        verify = self._verify()
        proj, board = self._project()
        self._commit(proj, "tracked.txt", "kept\n")
        start = board / verify.START_FILE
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
            start.write_text(json.dumps({"head": "0" * 40, "checks": {}, "left": {name: {"digest": recorded,
                                                                                         "command": "probe"}}}))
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
        verify = self._verify()
        proj, board = self._project()
        self._commit(proj, "tracked.txt", "kept\n")
        fifo = proj / "tracked.txt"
        fifo.unlink()
        os.mkfifo(fifo)  # Git lists it as a change to the tracked file
        record = {"left": {}}
        ended, _ = self._unblocked(lambda: verify.note_left(record, proj, proj, "probe"), fifo)
        self.assertTrue(ended, "fingerprinting the FIFO blocked")
        self.assertEqual(record["left"].get("tracked.txt", {}).get("digest"), verify.UNREADABLE, "unreadable: %s" % record)
        (board / verify.START_FILE).write_text(json.dumps({"head": "0" * 40, "checks": {}, "left": record["left"]}))
        ended, standing = self._unblocked(lambda: verify.probe_output_left(board, proj), fifo)
        self.assertTrue(ended, "reading what stands blocked")
        self.assertIn("tracked.txt", standing, "the FIFO is held back")
        # A FIFO swapped in after the lstat: the open neither waits for a writer nor is the FIFO read.
        ended, digest = self._unblocked(lambda: verify.regular_digest(fifo, verify.LeftBudget()), fifo)
        self.assertTrue(ended, "the open waited for a writer")
        self.assertEqual(digest, verify.UNREADABLE, "only a regular file is read")

    def test_an_oversized_left_file_is_held_back_unread(self):
        from unittest import mock
        verify = self._verify()
        proj, _board = self._project()
        (proj / "big.txt").write_text("ten bytes\n")
        opened = mock.Mock(side_effect=AssertionError("opened"))
        with mock.patch.object(verify, "LEFT_DIGEST_BYTES", 4), mock.patch.object(verify, "open", opened, create=True):
            digest = verify.left_digest(proj / "big.txt")
        self.assertEqual(digest, verify.UNREADABLE, "a file past the budget is unreadable")
        self.assertEqual(opened.call_count, 0, "a file past the budget was opened")

    def test_a_spent_fingerprint_budget_leaves_the_rest_unreadable(self):
        from unittest import mock
        import builtins
        verify = self._verify()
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
        from unittest import mock
        verify = self._verify()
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
        from unittest import mock
        verify = self._verify()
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
        from unittest import mock
        verify = self._verify()
        proj, board = self._project()
        (proj / "junk.txt").write_text("built\n")
        left = {"junk.txt": {"digest": verify.left_digest(proj / "junk.txt"), "command": "probe"}}
        (board / verify.START_FILE).write_text(json.dumps({"head": "0" * 40, "checks": {}, "left": left}))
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
        verify = self._verify()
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
        # A record written before the checkout kept them is still read, and moved into it by the next plan.
        (proj / "legacy.txt").write_text("old\n")
        (other / verify.START_FILE).write_text(json.dumps(
            {"head": "0" * 40, "checks": {},
             "left": {"legacy.txt": {"digest": verify.left_digest(proj / "legacy.txt"), "command": "old-probe"}}}))
        with self.assertRaises(ValueError, msg="a run's own leftover record was not read") as old:
            verify.refuse_probe_output(other, proj, "shared")
        self.assertIn("legacy.txt (by `old-probe`)", str(old.exception), "the old record names it")
        verify.start_checks(other, proj, ["true"])
        self.assertNotIn("left", json.loads((other / verify.START_FILE).read_text()), "the run keeps its own copy")
        self.assertEqual(verify.read_leftovers(proj, other)["left"]["legacy.txt"]["run"], str(other),
                         "moved into the checkout's record")

    def test_a_probe_cut_short_refuses_a_shared_candidate_until_a_plan_names_its_files(self):
        from unittest import mock
        verify = self._verify()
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
        verify = self._verify()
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
        out, err = proc.communicate(timeout=20)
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
        out2, err2 = proc2.communicate(timeout=20)
        self.assertEqual(proc2.returncode, 0, err2)
        gate2 = self._gate_state(board2, "w1")
        self.assertGreaterEqual(gate2["waited"], 1.4)
        self.assertLess(gate2["seconds"], gate2["waited"])

    def test_two_gates_run_side_by_side(self):
        proj, board = self._project("sleep 2")
        c1 = self._commit(proj, "a.py", "a = 1\n")
        c2 = self._commit(proj, "b.py", "b = 1\n")
        t1 = self._queue_gate(board, "w1", c1)
        t2 = self._queue_gate(board, "w2", c2)
        t0 = time.monotonic()
        p1 = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", "w1", "--token=" + t1],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p2 = subprocess.Popen([sys.executable, str(SCRIPTS / "verify.py"), str(board), str(proj), "gate", "w2", "--token=" + t2],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        _, err1 = p1.communicate(timeout=20)
        _, err2 = p2.communicate(timeout=20)
        elapsed = time.monotonic() - t0
        self.assertEqual(p1.returncode, 0, err1)
        self.assertEqual(p2.returncode, 0, err2)
        self.assertLess(elapsed, 4.0)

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
        res2 = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board2), str(proj2), "gate", "w1", "--token=" + t2],
                              capture_output=True, text=True)
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertEqual(self._gate_state(board2, "w1")["state"], "code-failure")

        (board2 / "verification-plan.json").write_text(json.dumps(["isolated", "--check=true", "--gate=no_such_cmd_xyz"]))
        t3 = self._queue_gate(board2, "w1", c2)
        res3 = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board2), str(proj2), "gate", "w1", "--token=" + t3],
                              capture_output=True, text=True)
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
        from unittest import mock
        verify = self._verify()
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
        VerifyRegressions._init_git(self, repo)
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
        verify = self._verify()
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


class M2AcceptClosePolicy(unittest.TestCase):
    """M2 (0.5.2): accept=user gate in verify.accept and close=preapproved in verify.commit."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def _setup(self, policy_args):
        proj = self.root / ("p" + str(len(list(self.root.iterdir()))))
        proj.mkdir()
        VerifyRegressions._init_git(self, proj)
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
        from unittest import mock
        proj, board, vbase, cand = self._setup(["detached_checks=off"])
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        import verify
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
        VerifyRegressions._init_git(self, proj)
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


class M4VerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def _git_project(self, extra=""):
        proj = os.path.join(self.root, f"p{len(os.listdir(self.root))}")
        os.makedirs(os.path.join(proj, "src"), exist_ok=True)
        git = lambda *a: subprocess.check_output(["git", "-C", proj, *a], text=True).strip()
        git("init", "-q")
        git("config", "user.email", "t@t")
        git("config", "user.name", "t")
        with open(os.path.join(proj, "src", "a.py"), "w") as f:
            f.write("zero\n")
        git("add", "src/a.py")
        git("commit", "-q", "-m", "init")
        d = subprocess.check_output([
            sys.executable, SCRIPTS / "board.py", os.path.join(proj, ".swarm", "m4"), "init", f"M4 {extra}".strip(),
        ], text=True).strip()
        return proj, d, git

    def test_land_milestone_call_sites_and_held_inputs(self):
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, git = self._git_project("detached_checks=off")
        b(d, "milestone", "a", "scope=phase a")
        b(d, "milestone", "b", "scope=phase b")
        b(d, "member", "wa", "milestone=a")
        b(d, "member", "wb", "milestone=b")
        b(d, "member", "v", "role=verifier")
        with open(os.path.join(proj, "src", "a.py"), "w") as f:
            f.write("one\n")
        b(d, "ready", "wa", text="done a")
        cand = json.loads(subprocess.check_output([
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "shared", "--check", "true"], text=True))["candidate"]
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "test", cand, "v"], check=True, capture_output=True)
        verdict = json.dumps({"outcome": "pass", "candidate": cand, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, SCRIPTS / "board.py", d, "verdict", "v"], input=verdict, text=True, check=True, capture_output=True)
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "accept", cand], check=True, capture_output=True)
        assert json.loads((Path(d) / "members.json").read_text())["milestones"][0]["stage"] == "started"
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "commit", cand, "-m", "land a"], check=True, capture_output=True)
        st = json.loads((Path(d) / "members.json").read_text())
        assert st["milestones"][0]["stage"] == "accepted"
        assert st["milestone_boundary"]["next"] == "b"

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
        cand2 = json.loads(subprocess.check_output([
            sys.executable, SCRIPTS / "verify.py", d2, proj2, "prepare", "isolated", "--check", "true"], text=True))["candidate"]
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d2, proj2, "test", cand2, "v"], check=True, capture_output=True)
        verdict2 = json.dumps({"outcome": "pass", "candidate": cand2, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, SCRIPTS / "board.py", d2, "verdict", "v"], input=verdict2, text=True, check=True, capture_output=True)
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d2, proj2, "accept", cand2], check=True, capture_output=True)
        assert json.loads((Path(d2) / "members.json").read_text())["milestones"][0]["stage"] == "accepted"

    def _shared_milestone_accepted(self, commit_first=False, policy="detached_checks=off"):
        """A shared candidate for milestone a of a, b, accepted; with COMMIT_FIRST the worker committed its change. A
        POLICY with close=preapproved has no milestones."""
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, git = self._git_project(policy)
        if "close=preapproved" in policy:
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
        cand = json.loads(subprocess.check_output([
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "shared", "--check", "true"], text=True))["candidate"]
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "test", cand, "v"], check=True, capture_output=True)
        verdict = json.dumps({"outcome": "pass", "candidate": cand, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, SCRIPTS / "board.py", d, "verdict", "v"], input=verdict, text=True, check=True, capture_output=True)
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "accept", cand], check=True, capture_output=True)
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
        proj, d, _git, cand = self._shared_milestone_accepted(policy="detached_checks=off close=preapproved")
        self._commit_stopped_at_index(proj, d, cand)
        run(sys.executable, SCRIPTS / "verify.py", d, proj, "recover-index", cand)
        assert json.loads((Path(d) / "members.json").read_text()).get("closed") is True

    def _commit_stopped_at_index(self, proj, d, cand):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        import verify
        from unittest import mock
        real_replace = os.replace

        def replace(src, dest):
            if Path(src).name == "index.lock":
                raise OSError("injected index publication failure")
            return real_replace(src, dest)

        run_folder, project = Path(d), Path(proj).resolve()
        with mock.patch.object(verify.os, "replace", side_effect=replace):
            with self.assertRaisesRegex(ValueError, "recover-index"):
                verify.commit(run_folder, project, cand, "land a")

    def test_commit_survives_a_milestone_landing_that_raises(self):
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, git = self._git_project("detached_checks=off")
        b(d, "member", "wa")
        b(d, "member", "v", "role=verifier")
        with open(os.path.join(proj, "src", "a.py"), "w") as f:
            f.write("one\n")
        b(d, "ready", "wa", text="done a")
        cand = json.loads(subprocess.check_output([
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "shared", "--check", "true"], text=True))["candidate"]
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "test", cand, "v"], check=True, capture_output=True)
        verdict = json.dumps({"outcome": "pass", "candidate": cand, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, SCRIPTS / "board.py", d, "verdict", "v"], input=verdict, text=True, check=True, capture_output=True)
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "accept", cand], check=True, capture_output=True)
        out, err = io.StringIO(), io.StringIO()
        sys.path.insert(0, str(SCRIPTS))
        try:
            import verify
            from unittest import mock
            with mock.patch.object(verify, "land_milestone", side_effect=OSError("disk full")), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                verify.commit(Path(d), Path(proj).resolve(), cand, "land a")
        finally:
            sys.path.remove(str(SCRIPTS))
        assert "COMMITTED" in out.getvalue(), out.getvalue()
        assert "note: the commit landed" in err.getvalue(), err.getvalue()
        assert "disk full" in err.getvalue(), err.getvalue()
        assert git("log", "-1", "--format=%s") == "land a"

    def test_commit_on_closed_run_does_not_land_milestone(self):
        b = lambda d, *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        proj, d, git = self._git_project("detached_checks=off close=coordinator")
        b(d, "milestone", "a", "scope=phase a")
        b(d, "milestone", "b", "scope=phase b")
        b(d, "member", "wa", "milestone=a")
        b(d, "member", "wb", "milestone=b")
        b(d, "member", "v", "role=verifier")
        with open(os.path.join(proj, "src", "a.py"), "w") as f:
            f.write("one\n")
        b(d, "ready", "wa", text="done a")
        cand = json.loads(subprocess.check_output([
            sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "shared", "--check", "true"], text=True))["candidate"]
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "test", cand, "v"], check=True, capture_output=True)
        verdict = json.dumps({"outcome": "pass", "candidate": cand, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, SCRIPTS / "board.py", d, "verdict", "v"], input=verdict, text=True, check=True, capture_output=True)
        subprocess.run([sys.executable, SCRIPTS / "verify.py", d, proj, "accept", cand], check=True, capture_output=True)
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
        import io
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import verify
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
        verify = GateChecks._verify()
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
        verify = GateChecks._verify()
        proj, d, git = self._git_project("detached_checks=off")
        b = lambda *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        b("member", "w1")
        b("member", "audit", "profile=investigator", "writes=0")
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
        verify = GateChecks._verify()
        proj, d, git = self._git_project("detached_checks=off")
        b = lambda *a, **kw: run(sys.executable, SCRIPTS / "board.py", d, *a, **kw)
        b("member", "a1", "profile=investigator", "writes=0")
        b("member", "a2", "profile=investigator", "writes=0")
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
        verify = GateChecks._verify()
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

    def test_detached_checks_detect_symlink_dependency_mutation_as_dirty(self):
        def setup_linked(name, check_cmd):
            proj_str, d, git = self._git_project("detached_checks=off")
            proj = Path(proj_str)
            (proj / ".gitignore").write_text(".swarm\nnode_modules/\n")
            (proj / "node_modules" / "pkg").mkdir(parents=True)
            (proj / "node_modules" / ".cache").mkdir(parents=True)
            (proj / "node_modules" / "pkg" / "index.js").write_text("v1\n")
            (proj / "node_modules" / ".cache" / "tmp").write_text("c1\n")
            git("add", ".gitignore")
            git("commit", "-q", "-m", "ignore node_modules")
            run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
            git("checkout", "-q", "-b", "w1-br")
            (proj / "a.py").write_text(f"name = {name!r}\n")
            git("add", "a.py")
            git("commit", "-q", "-m", "w1 change")
            rev = git("rev-parse", "HEAD")
            git("checkout", "-q", "-")
            run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")
            prep = json.loads(run(
                sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                "--symlink", "node_modules", "--check", check_cmd,
            ))
            token = DetachedChecks._queue(Path(d))
            return proj, Path(d), prep["candidate"], token

        # 1. Unchanged dependency dir (and ephemeral .cache writes) passes cleanly as green
        proj1, board1, cand1, tok1 = setup_linked("clean", "echo c2 > node_modules/.cache/tmp")
        res1 = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board1), str(proj1),
                               "checks", cand1, "--token=" + tok1], capture_output=True, text=True)
        self.assertEqual(res1.returncode, 0, res1.stderr)
        check1 = DetachedChecks._check(board1)
        self.assertEqual(check1["state"], "green", check1)

        # 2. Mutating a file inside the --symlink dependency dir during checks is caught as dirty
        proj2, board2, cand2, tok2 = setup_linked("mutated", "echo v2 > node_modules/pkg/index.js")
        res2 = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board2), str(proj2),
                               "checks", cand2, "--token=" + tok2], capture_output=True, text=True)
        self.assertEqual(res2.returncode, 0, res2.stderr)
        check2 = DetachedChecks._check(board2)
        self.assertEqual(check2["state"], "infrastructure", check2)
        self.assertEqual(check2["reason"], "dirty", check2)

        # 3. Mutating a file inside the --symlink dependency dir before checks start is also caught as dirty
        proj3, board3, cand3, tok3 = setup_linked("pre-mutated", "true")
        (proj3 / "node_modules" / "pkg" / "index.js").write_text("v2\n")
        res3 = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board3), str(proj3),
                               "checks", cand3, "--token=" + tok3], capture_output=True, text=True)
        self.assertEqual(res3.returncode, 0, res3.stderr)
        check3 = DetachedChecks._check(board3)
        self.assertEqual(check3["state"], "infrastructure", check3)
        self.assertEqual(check3["reason"], "dirty", check3)
        self.assertEqual(check3["results"], [], check3)

        # 4. Mutating a file inside a symlinked package dir under --symlink node_modules is caught as dirty (and cycles don't loop)
        ext_pkg = Path(self.root) / "ext-linked-pkg"
        ext_pkg.mkdir()
        (ext_pkg / "index.js").write_text("v1\n")
        proj4, board4, cand4, tok4 = setup_linked("linked-pkg", "true")
        (ext_pkg / "back").symlink_to(proj4 / "node_modules")
        (proj4 / "node_modules" / "linked-pkg").symlink_to(ext_pkg)
        # Re-prepare so the initial digest includes linked-pkg at v1.
        prep4 = json.loads(run(
            sys.executable, SCRIPTS / "verify.py", str(board4), str(proj4), "prepare", "isolated",
            "--symlink", "node_modules", "--check", "true",
        ))
        tok4 = DetachedChecks._queue(board4)
        res4_clean = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board4), str(proj4),
                                     "checks", prep4["candidate"], "--token=" + tok4], capture_output=True, text=True)
        self.assertEqual(res4_clean.returncode, 0, res4_clean.stderr)
        self.assertEqual(DetachedChecks._check(board4)["state"], "green")

        (ext_pkg / "index.js").write_text("v2\n")
        tok4b = DetachedChecks._queue(board4)
        res4_dirty = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board4), str(proj4),
                                     "checks", prep4["candidate"], "--token=" + tok4b], capture_output=True, text=True)
        self.assertEqual(res4_dirty.returncode, 0, res4_dirty.stderr)
        check4 = DetachedChecks._check(board4)
        self.assertEqual(check4["state"], "infrastructure", check4)
        self.assertEqual(check4["reason"], "dirty", check4)

    def test_normal_validation_detects_symlink_dependency_mutation(self):
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import verify

        def setup_linked(name, check_cmd):
            proj_str, d, git = self._git_project("detached_checks=off")
            proj = Path(proj_str)
            (proj / ".gitignore").write_text(".swarm\nnode_modules/\n")
            (proj / "node_modules" / "pkg").mkdir(parents=True)
            (proj / "node_modules" / "pkg" / "index.js").write_text("v1\n")
            git("add", ".gitignore")
            git("commit", "-q", "-m", "ignore node_modules")
            run(sys.executable, SCRIPTS / "board.py", d, "member", "w1")
            run(sys.executable, SCRIPTS / "board.py", d, "member", "v", "role=verifier")
            git("checkout", "-q", "-b", "w1-br")
            (proj / "a.py").write_text(f"name = {name!r}\n")
            git("add", "a.py")
            git("commit", "-q", "-m", "w1 change")
            rev = git("rev-parse", "HEAD")
            git("checkout", "-q", "-")
            run(sys.executable, SCRIPTS / "board.py", d, "ready", "w1", rev, text="done")
            prep = json.loads(run(
                sys.executable, SCRIPTS / "verify.py", d, proj, "prepare", "isolated",
                "--symlink", "node_modules", "--check", check_cmd,
            ))
            return proj, Path(d), prep["candidate"]

        # a. Mutating linked dependency after prepare but before synchronous test_candidate
        proj_a, board_a, cand_a = setup_linked("before-test", "true")
        (proj_a / "node_modules" / "pkg" / "index.js").write_text("v2\n")
        res_a = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board_a), str(proj_a),
                                "test", cand_a, "v"], capture_output=True, text=True)
        self.assertNotEqual(res_a.returncode, 0)
        self.assertIn("symlinked dependencies changed", res_a.stderr)

        # b. Mutating linked dependency during synchronous test_candidate
        proj_b, board_b, cand_b = setup_linked("during-test", "echo v2 > node_modules/pkg/index.js")
        res_b = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board_b), str(proj_b),
                                "test", cand_b, "v"], capture_output=True, text=True)
        self.assertNotEqual(res_b.returncode, 0)
        self.assertIn("symlinked dependencies changed", res_b.stderr)
        cand_b_data = verify.candidate_for(board_b, proj_b.resolve(), cand_b)
        self.assertIsNone(cand_b_data.get("verified_by"))

        # c. Mutating linked dependency after verification passes but before accept
        proj_c, board_c, cand_c = setup_linked("before-accept", "true")
        run(sys.executable, SCRIPTS / "verify.py", board_c, proj_c, "test", cand_c, "v")
        verdict = json.dumps({"outcome": "pass", "candidate": cand_c, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, str(SCRIPTS / "board.py"), str(board_c), "verdict", "v"],
                       input=verdict, text=True, check=True, capture_output=True)
        (proj_c / "node_modules" / "pkg" / "index.js").write_text("v2\n")
        res_c = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"), str(board_c), str(proj_c),
                                "accept", cand_c], capture_output=True, text=True)
        self.assertNotEqual(res_c.returncode, 0)
        self.assertIn("symlinked dependencies changed", res_c.stderr)

        # d. Mutating linked dependency after accept fails check_current
        proj_d, board_d, cand_d = setup_linked("after-accept", "true")
        run(sys.executable, SCRIPTS / "verify.py", board_d, proj_d, "test", cand_d, "v")
        verdict_d = json.dumps({"outcome": "pass", "candidate": cand_d, "rejects": [], "findings": [], "rulings": {}})
        subprocess.run([sys.executable, str(SCRIPTS / "board.py"), str(board_d), "verdict", "v"],
                       input=verdict_d, text=True, check=True, capture_output=True)
        run(sys.executable, SCRIPTS / "verify.py", board_d, proj_d, "accept", cand_d)
        accepted_cand = verify.candidate_for(board_d, proj_d.resolve(), cand_d)
        verify.check_current(board_d, accepted_cand)  # passes before mutation
        (proj_d / "node_modules" / "pkg" / "index.js").write_text("v2\n")
        with self.assertRaisesRegex(ValueError, "symlinked dependencies changed after acceptance"):
            verify.check_current(board_d, accepted_cand)

        # e. Backward compatibility: missing symlink_digest or empty symlinks does not fail
        self.assertFalse(verify.symlink_digest_changed({"project": str(proj_d), "symlinks": ["node_modules"]}))
        self.assertFalse(verify.symlink_digest_changed({"project": str(proj_d), "symlinks": [], "symlink_digest": "abc"}))

        # f. Local package symlink to project_root skips .swarm/, regular-file symlink targets are fingerprinted,
        #    and unchanged_since() refuses to reuse legacy candidates missing symlink_digest.
        with tempfile.TemporaryDirectory() as tmp_s:
            proj_s = Path(tmp_s) / "proj"
            ext_s = Path(tmp_s) / "ext"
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

            # unchanged_since() refuses legacy isolated candidate with symlinks but no symlink_digest
            proj_l, board_l, cand_l = setup_linked("legacy-keep", "true")
            vjson = board_l / "verification.json"
            prev_rec = json.loads(vjson.read_text())
            prev_rec.pop("symlink_digest", None)
            self.assertFalse(verify.unchanged_since(proj_l, "isolated", prev_rec, prev_rec, prev_rec["commit"], {}))

    def test_symlink_fingerprint_refuses_a_recorded_name_that_names_a_path_out_of_the_project(self):
        """A name read back from a run's records is one folder name in the project: a path is refused, never followed,
        so no fingerprint ever answers for a folder the run does not hold."""
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402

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
        ctime and inode are not restorable that way, and a record written before them still answers on what it held."""
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        import verify  # noqa: E402

        with tempfile.TemporaryDirectory() as temp:
            proj = Path(temp) / "proj"
            (proj / "node_modules" / "pkg").mkdir(parents=True)
            dep = proj / "node_modules" / "pkg" / "index.js"
            dep.write_text("aaaa\n")
            before = verify.symlink_digest(["node_modules"], proj)
            assert verify.symlink_digest(["node_modules"], proj) == before  # an unchanged tree is unchanged
            legacy = verify.symlink_digest(["node_modules"], proj, 1)
            assert legacy != before and not legacy.startswith("v2:")
            st = dep.stat()
            dep.write_text("bbbb\n")
            os.utime(dep, ns=(st.st_atime_ns, st.st_mtime_ns))
            after = dep.stat()
            assert (after.st_size, after.st_mtime_ns) == (st.st_size, st.st_mtime_ns)
            assert verify.symlink_digest(["node_modules"], proj) != before
            assert verify.symlink_digest(["node_modules"], proj, 1) == legacy
            # A record from before the inode and ctime were kept compares on the fields it measured.
            changed = {"project": str(proj), "symlinks": ["node_modules"]}
            assert not verify.symlink_digest_changed(dict(changed, symlink_digest=legacy))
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
        sys.path.insert(0, str(SCRIPTS))
        import verify  # noqa: E402

        with tempfile.TemporaryDirectory() as temp:
            dep, outside = Path(temp) / "dep", Path(temp) / "outside"
            dep.mkdir()
            outside.mkdir()
            (dep / "f.txt").write_text("x\n")
            (outside / "f.txt").write_text("x\n")
            self.assertIsNotNone(verify._stat_follow(dep / "f.txt", dep))
            self.assertIsNone(verify._stat_follow(outside / "f.txt", dep))
            self.assertIsNone(verify._stat_follow(dep / "missing.txt", dep))


if __name__ == "__main__":
    unittest.main()
