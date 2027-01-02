"""Git as the board asks it: a member's own commits, what they build on, and work on branches beside the run."""
import hashlib
import json
import os
import re
import subprocess
import sys
import time

from common import atomic_write, clean_env, git, path_covers

from .journal import COMMIT, VERIFICATION_FILE, run_file
from .roster import READ_ONLY, claims, dependencies, kind_of, landed_commit, successor, writes
from .text import shown


def withdrawn_commits(name, members, posts):
    """(the commits retired @NAME reported other than the one that counted as READY when it was retired, that one or
    None). The roster records it at retirement, from readiness as it then was: a report withdrawn by a NOT PASSED, a
    revise or a dependency that stopped counting did not stand."""
    stood = members.get(name, {}).get("stood")
    commits = [post["revision"] for post in posts
               if post.get("kind") == "ready" and post.get("subject", post["agent"]) == name and post.get("revision")]
    return [commit for commit in dict.fromkeys(commits) if commit != stood], stood


def is_ancestor(repo, older, newer, strict=False):
    """Whether commit OLDER is NEWER or in its history. With STRICT, Git failing to say is an error, not a no; a
    commit this repository no longer holds is in no history here."""
    if not strict:
        return git(repo, "merge-base", "--is-ancestor", older, newer, optional=True) is not None
    env = clean_env()
    env["LC_ALL"] = "C"
    asked = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer], capture_output=True, env=env)
    if asked.returncode in (0, 1):
        return asked.returncode == 0
    # Exit 1 with nothing said is Git's "no such object"; anything else is Git failing to read, which is no answer.
    there = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", older], capture_output=True, env=env)
    if there.returncode == 1 and not there.stderr.strip() \
            and git(repo, "rev-parse", "-q", "--verify", newer + "^{commit}", optional=True) is not None:
        return False
    sys.exit("cannot tell whether %s holds the commit %s: %s" % (
        newer[:12], older[:12], asked.stderr.decode(errors="replace").strip() or "git failed"))


def upstream(member, members):
    """Every member MEMBER waits for, directly or through another."""
    seen, frontier = set(), dependencies(member)
    while frontier:
        dep = frontier.pop()
        if dep not in seen:
            seen.add(dep)
            frontier += dependencies(members.get(dep, {}))
    return seen


def withdrawn_in(repo, names, members, posts, revision, base=None):
    """(the retired member, its commit) for the first commit REVISION still holds that had not passed when one of
    NAMES, or a member whose place one of them took, was retired; None when there is none. A member put in a retired
    one's place takes its work over, so what the successor's latest READY holds is its own; what it left out is the
    retired member's still. What BASE already holds is the project's, not the candidate's. Git is asked only when such
    a member has in fact been retired, and a failure of Git's is an error: nothing is taken as clean unseen."""
    for dep in sorted(names):
        # The members whose place DEP holds, and DEP itself when it was retired with no successor.
        line = [name for name, entry in members.items() if entry.get("killed") and successor(name, members) == dep]
        if not line:
            continue
        taken = None if members.get(dep, {}).get("killed") else next((
            post["revision"] for post in reversed(posts)
            if post.get("kind") == "ready" and post.get("subject", post["agent"]) == dep and post.get("revision")), None)
        for name in line:
            left_behind, stood = withdrawn_commits(name, members, posts)
            for left in left_behind:
                # An earlier step of the work that stood, or of what the successor reports, is part of it.
                if is_ancestor(repo, left, revision, True) and not any(
                        kept and is_ancestor(repo, left, kept, True) for kept in (stood, taken, base)):
                    return name, left
    return None


def project_is_repo(d):
    """Whether the run's project is a Git repository: the only place a shared candidate's commit can be made."""
    project = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    return git(project, "rev-parse", "--git-dir", optional=True) is not None


def commit_follows(d, candidate=None):
    """Whether a shared candidate's acceptance leaves a commit to make: the run's project is a repository, or is none
    and holds some (`verify.held_repositories`). An accepted CANDIDATE says which of those it changed (`lands_in`):
    with none, its work lies in the folder and nothing follows. Unreadable, one is taken to follow: `accept` prints
    what is true, and a run told nothing would rest on work no commit holds."""
    if project_is_repo(d):
        return True
    if isinstance(candidate, dict) and candidate.get("accepted"):
        return bool(candidate.get("lands_in"))
    import verify  # late: verify.py imports this module
    try:
        return any(verify.repositories_in(os.path.dirname(os.path.dirname(os.path.abspath(d)))))
    except (OSError, ValueError):
        return True


def project_base(d, repo):
    """The project repository's HEAD commit ID when valid and present in REPO, else None."""
    project = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    head = git(project, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    if not head:
        return None
    commit = head.decode().strip()
    return commit if git(repo, "cat-file", "-e", commit + "^{commit}", optional=True) is not None else None


def carried(repo, member, members, posts, revision, base=None):
    """What `withdrawn_in` finds in MEMBER's commit REVISION among the members it waits for, directly or through
    another. What a retired member left unpassed must not ride into the candidate on the commit of a member that came
    after it, however far down the chain: the report is waived by the retirement, the work is not."""
    return withdrawn_in(repo, upstream(member, members), members, posts, revision, base)


def foreign_unpassed(repo, member, members, posts, revision, base=None):
    """What `carried` finds in the commit @MEMBER's piece is handed over at, also from whoever was synced into it: a
    successor may wait for fewer members than the one that made it."""
    merged = member.get("synced_deps") if isinstance(member.get("synced_deps"), dict) else {}
    return withdrawn_in(repo, upstream(member, members) | {successor(dep, members) for dep in merged}, members, posts, revision, base)


def lineage(name, members):
    """@NAME and every member whose place it holds, in roster order."""
    return [one for one in members if successor(one, members) == name]


def lineage_commits(name, members, posts):
    """Every commit @NAME's piece was reported with or handed over at, by whoever held it."""
    line = lineage(name, members)
    return [commit for one in line for commit in earlier_commits(one, posts)] + [
        members[one]["predecessor_commit"] for one in line if isinstance(members[one].get("predecessor_commit"), str)]


def member_worktree(project, agent):
    """(folder, HEAD) of the worktree Git registers as `agent-<AGENT>`, or None. Git failing is a ValueError."""
    folder = head = None
    for line in git(project, "worktree", "list", "--porcelain").decode(errors="replace").splitlines() + [""]:
        if line.startswith("worktree "):
            folder, head = line[len("worktree "):], None
        elif line.startswith("HEAD "):
            head = line[len("HEAD "):]
        elif not line and folder and os.path.basename(folder) == "agent-" + agent:
            return folder, head
    return None


def predecessor_work(d, name, members, posts, stood):
    """(the commit @NAME's successor builds on or None, the lines its BRIEF says of @NAME's work). Read before @NAME is
    retired, from its own worktree first: that holds what it committed after its last READY. STOOD is its READY commit
    that counts, or None."""
    member, project = members[name], os.path.dirname(os.path.dirname(os.path.abspath(d)))
    if (member.get("role") != "worker" or member.get("writes") == "0" or kind_of(member) in READ_ONLY
            or not (member.get("isolated") == "1" or project_is_repo(d))):
        return None, []
    commit, notes, reported = None, [], next(reversed(earlier_commits(name, posts)), None)
    try:
        found = member_worktree(project, member["id"]) if member.get("id") else None
        if found:
            folder, head = found
            if head and not is_ancestor(project, head, "HEAD"):  # one the project holds is no work of its own
                commit, other = head, reported
                if (stood or reported) and is_ancestor(project, head, stood or reported):  # an older commit checked out
                    commit = other = stood or reported
                elif stood and not is_ancestor(project, stood, head):  # what counted as READY outranks a side branch
                    commit, other = stood, head
                if other and not is_ancestor(project, other, commit):
                    notes.append("The commit you start from does not hold %s, %s: take over what is still needed." % (
                        other, "the head of its worktree" if other == head else "which it had reported"))
            import verify  # late: verify.py imports this module
            repo = verify.repository(verify.Path(project))
            loose = verify.pending_changes(verify.Path(folder), repo and repo[1], timeout=20)
            if loose:
                notes.append("%d uncommitted file(s), in no commit, are left in %s: %s%s. Take over what is still needed." % (
                    len(loose), folder, ", ".join(map(shown, loose[:5])), " and more" if len(loose) > 5 else ""))
    except (ValueError, OSError) as error:
        notes.append("Git could not read @%s's worktree (%s), so later commits or uncommitted files of its own there are "
                     "unknown: look before you build." % (name, " ".join(str(error).split())[:200]))
    handed = member.get("predecessor_commit")
    commit = commit or reported or handed
    if not commit:
        return None, notes
    foreign = foreign_unpassed(project, member, members, posts, commit, project_base(d, project))
    if foreign:
        return None, ["Its commit %s holds @%s's commit %s, which had not passed when @%s was retired: do not merge it, take "
                      "its own changes over by hand." % (commit, foreign[0], foreign[1][:12], foreign[0]), *notes]
    failed = [one for held in lineage(name, members) for one in earlier_commits(held, posts) if one != stood
              and is_ancestor(project, one, commit) and not (stood and is_ancestor(project, one, stood))]
    notes.insert(0, "You build on its commit %s.%s" % (commit, " It holds %s, which had not passed: fix that work forward."
                                                      % failed[-1][:12] if failed else ""))
    if handed and handed != commit and not is_ancestor(project, handed, commit):
        notes.append("That commit does not hold %s, which @%s was handed and never merged." % (handed[:12], name))
    return commit, notes


# A branch counts as work the run may repeat while its newest commit is this recent, and only the newest few are read.
# The folder of a candidate's integration checkout, in its run folder.
INTEGRATION = "integration-%s"
APART_DAYS = 30
APART_MOST = 20
APART_SCAN = 200  # branch tips work_apart reads at most, the results aside
SQUASH_SCAN = 200  # commits of the run's start `landed_squashed` reads for one merge base: more, and the branch counts as apart


# A ref a member may name as a diff's base: "origin/main", "v1.2", "HEAD~3", "0123abcd". Never an option ("--output=x")
# or a range ("a..b"), whose halves `write_diff` reads one by one.
BASE_REF = re.compile(r"(?!.*\.\.)[A-Za-z0-9][\w./@{}^~+-]*")
# The most files a diff's list names: the rest are found in the file itself.
DIFF_LISTED = 300


def nested_repository(home: str, base: str) -> "tuple[str | None, str]":
    """(the repository in HOME that BASE names as `folder:ref`, the ref), or (None, BASE) when HOME is in a repository
    itself. Raises ValueError, naming the repositories there are, for a base that names none of them."""
    import verify  # late: verify.py imports this module
    if verify.toplevel(home) is not None:
        return None, base
    found = verify.held_repositories(home)
    folder, sep, ref = base.partition(":")
    if sep and folder in found:
        return folder, ref
    if not found:
        raise ValueError("the project folder is no Git repository")
    raise ValueError("the project folder is no Git repository, but holds some: name one before the base, such as %s:HEAD~1. They are: %s" % (
        shown(found[0]), ", ".join(map(shown, found))))


def within_repository(claim: str, inside: str) -> "str | None":
    """CLAIM, a path from the project folder, as the repository in the folder INSIDE ("lib/" or "" for the project's own)
    names it: "." for all of it, None when it lies outside."""
    if not inside or path_covers(claim, inside.rstrip("/")):
        return claim if not inside else "."
    return claim[len(inside):] if path_covers(inside.rstrip("/"), claim) else None


def write_diff(d, name, base, paths=()):
    """Write what the project's HEAD holds since it parted from BASE, or for a BASE of `A..B` what B holds against A, to a
    file of its own in the run folder's `diffs`, for a member with no shell to read in ranges, and return the lines that
    say where each file is in it. With PATHS, from the project folder, only what lies under them. Commit against commit: no filter, file monitor or other program a work-tree diff may
    start, and none for textconv or an external diff. Raises ValueError."""
    home = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    nested, ref = nested_repository(home, base)
    first_ref, dots, last_ref = ref.partition("..")
    if not BASE_REF.fullmatch(first_ref) or (dots and not BASE_REF.fullmatch(last_ref)):
        raise ValueError("base is one branch, tag or commit, such as origin/main, or two as A..B")
    home, inside = (os.path.join(home, nested), nested + "/") if nested else (home, "")

    def ask(*args, optional=False):
        return (git(home, *args, optional=optional) or b"").decode(errors="replace")
    # A project below its repository's root: what lies beside it is not the run's.
    within = ask("rev-parse", "--show-prefix").rstrip("\n")
    held = [one for one in (within_repository(claim, inside) for claim in paths) if one]
    # Each path as it is spelled, in any letter case as a claim is judged. No pathspec at all would mean every file.
    scope = ("--", *(":(literal,icase)" + one for one in held)) if held else ("--", ".") if within else ()
    is_outside = bool(paths) and not held
    commit = ask("rev-parse", "--verify", "--quiet", first_ref + "^{commit}", optional=True).strip()
    tip = ask("rev-parse", "--verify", "--quiet", (last_ref or "HEAD") + "^{commit}", optional=True).strip()
    if dots:
        if not (commit and tip):
            raise ValueError("%s names no commit here" % (last_ref if commit else first_ref))
        start = commit
    else:
        since = ask("merge-base", commit, tip, optional=True).split() if commit and tip else []
        if not since:
            raise ValueError("%s is no commit this project's HEAD shares history with" % base)
        start = since[0]
    log = "" if is_outside else ask("log", "--no-color", "--no-show-signature", "--format=%h %s", "%s..%s" % (start, tip), *scope)
    patch = "" if is_outside else ask("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--find-renames",
                "--src-prefix=a/" + inside, "--dst-prefix=b/" + inside, start, tip, *scope)
    since_what = "in" if dots else "since"
    head = ["Commits %s %s (%s), newest first:" % (since_what, base, start[:12]), *log.splitlines(), ""]
    lines = head + patch.split("\n")
    folder = run_file(d, "diffs")
    os.makedirs(folder, exist_ok=True)
    if os.path.islink(folder):  # members can write in the run folder: a link there would send the file anywhere
        raise OSError("diffs in the run folder is a link")
    # Named by what it compares: the ranges an earlier answer gave stay right while the member reads by them. Two clones
    # hold the same commits, so a repository below the project is part of the name.
    scoped = "-" + hashlib.sha256("\0".join(sorted(paths)).encode("utf-8", "surrogateescape")).hexdigest()[:8] if paths else ""
    clone = hashlib.sha256(nested.encode("utf-8", "surrogateescape")).hexdigest()[:8] + "-" if nested else ""
    path = os.path.join(folder, "%s-%s%s-%s%s.patch" % (name, clone, start[:12], tip[:12], scoped))
    atomic_write(path, "\n".join(lines))
    # A line of a file's text starts with a blank, "+" or "-", so only Git's own header starts so.
    starts = [at for at, line in enumerate(lines, 1) if at > len(head) and line.startswith("diff --git ")]
    ends = [at - 1 for at in starts[1:]] + [len(lines)]
    listed = ["  lines %d-%d  %s" % (first, last, lines[first - 1].rsplit(" b/", 1)[-1]) for first, last in zip(starts, ends)]
    only = ["Only what lies under your paths= is in it: %s." % ", ".join(map(shown, paths))] if paths else []
    return ["%s: %d commit(s) and %d file(s) changed %s %s, %d lines. Uncommitted edits are not in it%s." % (
                path, len(log.splitlines()), len(starts), since_what, base, len(lines), ", nor is anything outside " + shown(within) if within else ""),
            *only,
            *listed[:DIFF_LISTED],
            *(["  and %d more: Grep the file for ^diff --git" % (len(listed) - DIFF_LISTED)] if len(listed) > DIFF_LISTED else []),
            *(["Read the ranges you need with offset and limit, never the whole file at once."] if starts else [])]


def changed_files(home, revision, base, exclude, dots="..."):
    """[(name, path)] for each file REVISION changes from BASE, its work's start, and still holds otherwise than each
    of EXCLUDE (`own_range`'s), so a file a dependency's merged commit brought in unchanged is not the member's. The net
    diff, merges included: an edit made inside a merge commit is the member's, a file committed and removed again is
    not. NAME as Git names it from the repository's root, PATH from the project folder, or None for a file outside it.
    None when Git could not list them. DOTS ".." compares the two commits themselves, with no work's start between."""
    import verify  # late: verify.py imports this module
    names = None
    for point in (base, *exclude):
        listed = verify.git(home, "diff", "--no-renames", "--name-only", "-z", point + dots + revision, optional=True)
        if listed is None:
            return None
        found = {os.fsdecode(name) for name in listed.split(b"\0") if name}
        names = found if names is None else names & found
    prefix = verify.git(home, "rev-parse", "--show-prefix", optional=True)
    if prefix is None:
        return None
    prefix = os.fsdecode(prefix.rstrip(b"\n"))
    return [(name, name[len(prefix):] if name.startswith(prefix) else None) for name in sorted(names)]


def run_start(d, repo, start):
    """The commit the run's work starts after in REPO, or None: START, the project's HEAD when `init` ran (a
    project with no commit yet then has none, and goes by the commit its quick checks started on), or, once a candidate landed, the
    commit it landed as. What came before it is nobody's work in this run."""
    import verify  # late: verify.py imports this module

    def read(name):
        try:
            with open(os.path.join(d, name), encoding="utf-8") as f:
                found = json.load(f)
            return found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            return {}
    start = start or read(verify.START_FILE).get("head")
    landed = landed_commit(read(VERIFICATION_FILE))
    found = [commit for commit in (start, landed) if isinstance(commit, str) and COMMIT.fullmatch(commit)
             and verify.git(repo, "cat-file", "-e", commit + "^{commit}", optional=True) is not None]
    if len(found) == 2 and is_ancestor(repo, found[0], found[1]):
        return found[1]
    return found[0] if found else None


def commit_before(project: str, ref: str, tip: str, before: int) -> str:
    """The commit the branch REF, now at TIP, held at BEFORE; "" for none, and for a remote's HEAD, which names another branch."""
    import verify  # late: verify.py imports this module
    if ref.endswith("/HEAD"):
        return ""
    # Strictly before: a commit made in the second the run began may be the run's own, and this guards nothing.
    held = verify.git(project, "rev-list", "-1", f"--before={before - 1}", tip, optional=True)
    return held.decode().strip() if held else ""


def merge_changes(project: str, start: str, tip: str) -> "set[str] | None":
    """The files a merge of TIP into START would leave other than START holds them, or None where Git cannot say: for a
    merge that conflicts, and before 2.38, which has no `merge-tree --write-tree`. Nothing is checked out and no ref moves."""
    import verify  # late: verify.py imports this module
    if not (COMMIT.fullmatch(start) and COMMIT.fullmatch(tip)):  # Git would read a name that starts with "-" as an option
        return None
    # A merge with conflicts exits 1. Its tree can hold START's own copy of a conflicted file, a binary one or one that TIP
    # deletes, and so would show the file as settled.
    merged = verify.git(project, "merge-tree", "--write-tree", "--no-messages", start, tip, optional=True)
    tree = merged.decode(errors="replace").strip() if merged else ""
    if not COMMIT.fullmatch(tree):
        return None
    changed = verify.git(project, "diff", "--name-only", "-z", start, tree, optional=True)
    return None if changed is None else set(changed.decode(errors="replace").split("\0"))


def landed_squashed(project: str, start: str, tip: str, known: "dict[str, set[str] | None]") -> bool:
    """Whether all that the branch at TIP changed since it left START's history is one commit of START: a branch merged
    squashed, which Git still lists as unmerged. Read by patch id, which is the change itself and no commit message, and
    with `--verbatim` its whitespace too: two indentations of a line are two changes. KNOWN keeps the ids of START's
    commits by merge base, for the branches that share one. False where Git cannot say, as before 2.39, which has no
    `--verbatim`, and past SQUASH_SCAN commits, which are not read. It says what START's history holds, not its files:
    `work_apart` asks it only of a branch whose merge Git could not read, since a squash START took back merges clean."""
    # shortcut: a squash START took back and then changed on the same lines conflicts too, and still reads as landed;
    # count the reverse patch's id against it once a run is seen paying for that.
    import verify  # late: verify.py imports this module
    base = verify.git(project, "merge-base", start, tip, optional=True)
    base = base.decode().strip() if base else ""
    if not base:
        return False
    if base not in known:
        count = verify.git(project, "rev-list", "--count", "--no-merges", f"{base}..{start}", optional=True)
        patches = verify.git(project, "log", "-p", "--no-textconv", "--no-merges", f"{base}..{start}", optional=True) if count and int(count.strip() or 0) <= SQUASH_SCAN else None
        ids = verify.git(project, "patch-id", "--verbatim", data=patches, optional=True) if patches else None
        known[base] = None if ids is None else {line.split()[0] for line in ids.decode(errors="replace").splitlines() if line.strip()}
    landed = known[base]
    change = verify.git(project, "diff", "--no-textconv", base, tip, optional=True) if landed else None
    own = verify.git(project, "patch-id", "--verbatim", data=change, optional=True) if change else None
    return bool(landed and own and own.split() and own.split()[0].decode() in landed)


def held_apart(project: str, start: str, tip: str, prefix: str) -> "dict | None":
    """What the commit TIP holds that START does not: {"commits", "files", "unmerged"}, FILES named from the project folder
    PREFIX (None for one outside it), UNMERGED where Git could not say what a merge of TIP would leave (`merge_changes`).
    None when it holds nothing more, or Git cannot say."""
    import verify  # late: verify.py imports this module
    count = verify.git(project, "rev-list", "--count", f"{start}..{tip}", optional=True)
    names = verify.git(project, "diff", "--name-only", "-z", f"{start}...{tip}", optional=True)
    # What the branch changed and START holds otherwise: a change that landed squashed leaves its branch behind
    # with the same content, and that is no work the run could repeat.
    differs = verify.git(project, "diff", "--name-only", "-z", start, tip, optional=True)
    if not count or not int(count.strip() or 0) or names is None or differs is None:
        return None  # merged already, or unreadable
    still = set(differs.decode(errors="replace").split("\0"))
    # Nor is a file a merge of the branch would leave as START has it: every change the branch made to it is in START,
    # by another commit. Seen 2026-12-30: 16 of the 25 files that refused four registrations were such, and the
    # coordinator answered each refusal with the apart= it printed, within ten seconds.
    merged = merge_changes(project, start, tip)
    if merged is not None:
        still &= merged
    files = [name[len(prefix):] if name.startswith(prefix) else None
             for name in names.decode(errors="replace").split("\0") if name and name in still]
    return {"commits": int(count.strip()), "files": files, "unmerged": merged is None} if files else None


def work_apart(project: str, start: str, before: "int | None" = None) -> "list[dict]":
    """The branches, local and the remotes', that hold commits START does not, newest first: [{"ref", "commits",
    "newest", "files"}], FILES from the project folder (None for one outside it). Only those committed to within
    APART_DAYS, at most APART_MOST, and of each only what was committed by BEFORE, the moment the run began: what a
    member of the run commits on its own branch is the run's work, not work done elsewhere. [] when Git cannot say: this saves tokens, it guards nothing, so it never stops a
    run it cannot read. Seen live: a run started beside a draft branch that already held two of its fixes, and two
    workers and a verifier were paid to write them again."""
    import verify  # late: verify.py imports this module
    if not start:
        return []
    # Git leaves out the branches START already holds, and reads at most APART_SCAN: each costs Git commands below,
    # under the board lock, on every paths= update. A START Git cannot read fails the listing, and so finds nothing.
    listed = verify.git(project, "for-each-ref", "--sort=-committerdate", f"--no-merged={start}", f"--count={APART_SCAN}",
                        "--format=%(refname)%00%(objectname)%00%(committerdate:unix)", "refs/heads", "refs/remotes", optional=True)
    prefix = verify.git(project, "rev-parse", "--show-prefix", optional=True)
    if listed is None or prefix is None:
        return []
    before = int(time.time()) if before is None else before
    prefix, oldest = prefix.decode().strip(), before - APART_DAYS * 86400
    found, seen, squashes = [], set(), {}
    for line in listed.decode(errors="replace").splitlines():
        ref, _, rest = line.partition("\0")
        tip, _, when = rest.partition("\0")
        if len(found) >= APART_MOST or not when.isdigit() or int(when) < oldest:
            break  # newest first: everything after is older still
        tip = commit_before(project, ref, tip, before)
        if not tip or tip in seen:
            continue
        seen.add(tip)
        apart = held_apart(project, start, tip, prefix)
        # Seen 2026-12-30: 13 of 24 branches beside a run had landed squashed, and START had since moved on their files.
        # Such a merge conflicts. One Git could read has already left out every file START holds as the branch does, so
        # what is still listed START lacks, whatever its history says: a squash it took back is such a branch.
        if apart and not (apart["unmerged"] and landed_squashed(project, start, tip, squashes)):
            found.append({"ref": ref.split("/", 2)[2], "commits": apart["commits"], "newest": int(when), "files": apart["files"]})
    return found


def repeats_work(d: str, state: dict, name: str, member: dict) -> "str | None":
    """The refusal of a writer's paths= that a branch outside the run's start has already changed, or None. `apart=`
    names the branches the work knowingly stands apart from, and a branch any member's names is known to the run: the
    coordinator rules on a branch once. Seen 2026-12-30: four registrations in a row were refused over the same
    branches, each answered with the list the refusal printed."""
    if not writes(member) or member.get("killed") or not claims(member) or not state.get("start") or not state.get("started_at"):
        return None
    named = lambda entry: {ref.strip() for ref in entry.get("apart", "").split(",") if ref.strip()}
    known = named(member)
    ruled = known.union(*(named(entry) for entry in state["members"].values() if isinstance(entry, dict)))
    project = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    hits: "list[tuple[str, str, str, str]]" = []
    for branch in work_apart(project, state["start"], state.get("started_at")):
        if branch["ref"] in ruled:
            continue
        hit = next((path for path in branch["files"] if path is not None and any(path_covers(c, path) for c in claims(member))), None)
        if hit:
            hits.append((hit, branch["ref"], "%d commit%s" % (branch["commits"], "" if branch["commits"] == 1 else "s"),
                         time.strftime("%Y-%m-%d", time.localtime(branch["newest"]))))
    if not hits:
        return None
    apart = ",".join(sorted(known | {hit[1] for hit in hits}))
    if len(hits) == 1:
        return ("@%s claims %s, which %s has changed in %s this run's start does not hold (newest %s): the work may be done there "
                "already. Start the run from that branch or merge it first; or, if this work stands apart from it, register "
                "with apart=%s. Nothing was changed" % (name, *hits[0], apart))
    return ("@%s claims paths that %d branches have changed in commits this run's start does not hold: %s. The work may be done "
            "there already. Start the run from one of them or merge them first; or, if this work stands apart from them, register "
            "with apart=%s. Nothing was changed" % (name, len(hits), "; ".join("%s in %s (%s, newest %s)" % hit for hit in hits), apart))


def fork_point(repo, ref):
    """The commit branch REF started from, as the "branch: Created from" entry of its reflog records it, or None."""
    log = git(repo, "reflog", "show", "--format=%H %gs", ref, "--", optional=True) or b""
    created = [commit.decode() for commit, _, subject in (line.partition(b" ") for line in log.splitlines())
               if subject.startswith(b"branch: Created from")]
    return created[-1] if created and COMMIT.fullmatch(created[-1]) else None


def checkout_start(here):
    """Where the checkout at HERE began: where its branch started, or, detached in a linked worktree, the commit the
    worktree was made at, the oldest entry of its own HEAD reflog. None when neither is known."""
    branch = git(here, "symbolic-ref", "-q", "HEAD", optional=True)
    if branch:
        return fork_point(here, branch.decode().strip())
    dirs = git(here, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir", optional=True)
    if not dirs or len(set(dirs.splitlines())) < 2:  # the main checkout's HEAD reflog goes back to the first commit
        return None
    log = (git(here, "reflog", "show", "--format=%H", "HEAD", "--", optional=True) or b"").split()
    return log[-1].decode() if log and COMMIT.fullmatch(log[-1].decode()) else None


def branch_starts(repo, revision):
    """Where each branch whose tip is REVISION started."""
    refs = git(repo, "for-each-ref", "--format=%(refname)", "--points-at", revision, "refs/heads/", optional=True) or b""
    return [start for ref in refs.decode(errors="replace").splitlines() if (start := fork_point(repo, ref))]


def fresh(repo, start, earlier):
    """START, unless it holds one of EARLIER, the member's own commits reported before: a branch made from its own work
    (a fix begun on a new branch after a rejection) began inside that work, not before it."""
    if not start or not COMMIT.fullmatch(start):
        return None
    return None if any(is_ancestor(repo, commit, start) for commit in dict.fromkeys(earlier)) else start


def earlier_commits(name, posts):
    """The commits NAME has reported READY with."""
    return [post["revision"] for post in posts if post.get("kind") == "ready" and post.get("revision")
            and post.get("subject", post["agent"]) == name]


def own_range(repo, revision, starts, merged, earlier=(), floor=None):
    """BASE and EXCEPT of a READY for REVISION, which `changed_files` reads. BASE is whichever of the project's HEAD and
    the commits the member's branch started from (STARTS, less any that holds one of EARLIER, its own reported commits)
    meets REVISION highest, or FLOOR, the run's start, when none meets it at or after FLOOR: nothing before the run is
    the member's. EXCEPT is each other start that still hides something, and each of MERGED (other members' reported
    commits) REVISION holds and BASE does not. (None, []) when no base is known at all."""

    def ancestor(older, newer):
        return is_ancestor(repo, older, newer)

    cuts = {}  # each candidate base, with the commit it meets REVISION at
    head = git(repo, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    head = head.decode().strip() if head else None
    if head and not ancestor(revision, head):  # a HEAD that holds the commit hides all of it
        met = git(repo, "merge-base", head, revision, optional=True)
        if met:
            cuts[head] = met.decode().split()[0]
    for start in dict.fromkeys(starts):  # a start equal to REVISION would hide the whole report: it is no start of this work
        if start and start not in cuts and start != revision and ancestor(start, revision) and fresh(repo, start, earlier):
            cuts[start] = start
    base = None
    for commit, cut in cuts.items():  # HEAD first: it stays the base unless a start meets the commit above it
        if base is None or (cut != cuts[base] and ancestor(cuts[base], cut)):
            base = commit
    if floor and (base is None or not ancestor(floor, cuts[base])):
        base = floor
    if base is None:
        return None, []
    rest = [commit for commit, cut in cuts.items() if commit != base and not ancestor(cut, base)]
    for commit in dict.fromkeys(merged):
        if (commit and COMMIT.fullmatch(commit) and commit not in rest and commit not in (base, revision)
                and ancestor(commit, revision) and not ancestor(commit, base)):
            rest.append(commit)
    return base, rest
