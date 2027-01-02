#!/usr/bin/env python3
"""Prepare, test and accept one candidate covering every worker in a Swarm run, or test a partial one early."""
import argparse
from contextlib import contextmanager, nullcontext, redirect_stdout, suppress
import errno
import fcntl
import filecmp
from fnmatch import fnmatchcase
import functools
import hashlib
import io
import json
import math
import os
from pathlib import Path
import posixpath
import re
import selectors
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Iterator, List, NamedTuple, NoReturn, TextIO, Tuple
import uuid

sys.dont_write_bytecode = True
from common import HEAD_COMMIT, RUN_CLOSED, GitTimeout, atomic_write, clean_env, git, path_covers  # noqa: F401,E402  (re-exported: tests patch these names here)
from board.candidate import FINAL_TIER, check_of, checks_running, final_owed, finals_of, first_check, is_document, paths_said, running_record, table_of, tier_field, tier_tested
from board.goals import tied
from board.posts import keeps_pass
from board.pace import cheap_first, flaky_checks, known_checks, limit_of, notice_after
from board.handover import landed_ready
from board.journal import STAMP
from board.lease import led_by_agent
from board.roster import PROBE_FILE, briefed, own_claim, put_on_call
from board.waiters import stop_checks
from board import COORDINATOR, EVENTS_FILE, FAILING, LEAD, RUN_NAME, TURN_FILES, accept_policy, append_post, claims, close_by_policy, detached, event, is_held, gate_has_slot, land_milestone, TEST_FILE, verdict_word, dependencies, latest_reports, ledger, load, load_state, may_have_written, planned, policy_of, private, readiness, route_of, save, shown, successor, coverage_note, unsettled, withdrawn_in, writes

NO_REPOSITORY = "not a git repository"  # Git's own words, which toplevel() looks for
PLAN_FILE = "verification-plan.json"  # the `prepare` arguments recorded with --when-ready


def time_left(deadline: "float | None") -> "float | None":
    """What is left until DEADLINE (`time.monotonic`) for one Git call, None for no DEADLINE; GitTimeout once none is
    left, as when the call itself runs out."""
    if deadline is None:
        return None
    left = deadline - time.monotonic()
    if left <= 0:
        raise GitTimeout("no time was left for git")
    return left


def linked_worktrees(root: "Path | bytes | str", *, deadline: "float | None" = None) -> "list[list[bytes]]":
    """Registered linked worktrees inside the repository, as paths Git names them from its root: they are other
    checkouts, not this one's source. DEADLINE (`time.monotonic`) bounds the Git calls (`time_left`)."""
    # NUL-ended records: a path may hold a newline. Git before 2.36 has no -z, and its newline form still serves the rest.
    out, end = git(root, "worktree", "list", "--porcelain", "-z", optional=True, timeout=time_left(deadline)), b"\0"
    if out is None:
        out, end = git(root, "worktree", "list", "--porcelain", optional=True,
                       timeout=time_left(deadline)) or b"", b"\n"
    top = Path(os.fsdecode(root)).resolve()
    inside = []
    for line in out.split(end):
        if line.startswith(b"worktree "):
            try:
                rel = Path(os.fsdecode(line[9:])).resolve().relative_to(top)
            except ValueError:
                continue
            if rel.parts:
                inside.append(os.fsencode(rel.as_posix()).split(b"/"))
    return inside


def not_source(found: "tuple[Path, list[bytes]]", run_data: "list[bytes] | None" = None, *,
               deadline: "float | None" = None) -> "list[list[bytes]]":
    """What the fingerprint leaves out, as paths Git names from the repository root: Swarm's run data (the project's
    .swarm folder, or RUN_DATA for a checkout whose top folder is not the run's project) and linked worktrees inside
    the repository. FOUND is what `repository` returns; DEADLINE bounds the Git calls (`time_left`)."""
    root, own = found
    return [run_data or own, *linked_worktrees(root, deadline=deadline)]


def new_sources(root: "Path | str", skip: "list[list[bytes]]", index: "str | None" = None, *,
                deadline: "float | None" = None) -> "list[bytes]":
    """The untracked files of ROOT's checkout that are source: outside SKIP (what `not_source` returns), and none that
    is a check's recorded output (`set_aside`). DEADLINE bounds the Git calls (`time_left`)."""
    names = [name for name in git(root, "ls-files", "-z", "--others", "--exclude-standard", index=index,
                                  timeout=time_left(deadline)).split(b"\0")
             if name and not in_worktree(name, skip)]
    aside = set_aside(root, names, deadline=deadline)
    return [name for name in names if name not in aside]


def stage_verified(root, skip, index):
    """Stage in INDEX exactly what verification fingerprints: tracked changes and the untracked files the ignore rules
    let through, outside SKIP and no check's output (`new_sources`). A plain `git add -A` would also stage run data the project's
    ignore rules let through, and a linked worktree inside the repository as an embedded repository, neither of which
    any check read. `git add -A` with an exclude pathspec fails once that path is ignored, so new files are named one
    by one, as the fingerprint lists them; tracked ones take the exclusion, which `git add -u` never refuses."""
    if git(root, "ls-files", "-z", index=index):  # with nothing tracked, `git add -u` says its pathspec matched nothing
        git(root, "-c", "core.splitIndex=false", "add", "-u", "--", ":/",
            *(":(top,literal,exclude)" + os.fsdecode(b"/".join(path)) for path in skip), index=index)
    new = new_sources(root, skip, index)
    if new:
        git(root, "--literal-pathspecs", "-c", "core.splitIndex=false", "add", "--pathspec-from-file=-",
            "--pathspec-file-nul", index=index, data=b"\0".join(new))


def in_worktree(name, worktrees):
    parts = name.rstrip(b"/").split(b"/")
    return any(parts[:len(w)] == w for w in worktrees)


def trial_merge(project, base, revision, others):
    """The files merging REVISION with each of OTHERS ({peer: commit}) would conflict on, by peer, without touching any
    checkout. BASE, when given, is the merge base to use. Git before 2.38 has no `merge-tree --write-tree`: nothing then."""
    conflicts = {}
    for peer, other in others.items():
        command = ["git", "-C", str(project), "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z"]
        try:
            result = subprocess.run(command + (["--merge-base=" + base] if base else []) + [revision, other],
                                    capture_output=True, env=clean_env())
        except FileNotFoundError:
            return {}
        # Exit 1 is a conflict, or a commit Git does not know, which prints no file; anything else says nothing.
        files = [os.fsdecode(name) for name in result.stdout.split(b"\0")[1:] if name] if result.returncode == 1 else []
        if files:
            conflicts[peer] = files
    return conflicts


def toplevel(project: "Path | str", *, deadline: "float | None" = None) -> "bytes | None":
    """The repository root, or None outside a repository. Any other Git failure is an error, never 'no repository':
    a fallback there would fingerprint ignored files and call a broken checkout verified. DEADLINE bounds the call
    (`time_left`), and running out of it is raised as such."""
    try:
        return git(project, "rev-parse", "--show-toplevel", timeout=time_left(deadline))
    except GitTimeout:
        raise
    except ValueError as error:
        if NO_REPOSITORY in str(error) or "Git is required" in str(error):
            return None
        raise ValueError(f"git could not read {project}: {error}") from None


def checked_out(path, *, deadline=None):
    """True when PATH is the top of a repository of its own, as a checked-out submodule is. DEADLINE bounds the Git
    call (`time_left`)."""
    top = toplevel(path, deadline=deadline) if (path / ".git").exists() else None
    return top is not None and Path(os.fsdecode(top.rstrip(b"\n"))).resolve() == path.resolve()


def repository(project: Path, *, deadline: "float | None" = None) -> "tuple[Path, list[bytes]] | None":
    """The repository root and the project's own .swarm folder as Git names it from there, or None outside one.
    DEADLINE bounds the Git call (`time_left`)."""
    top = toplevel(project, deadline=deadline)
    if top is None:
        return None
    root = Path(os.fsdecode(top.rstrip(b"\n"))).resolve()
    return root, os.fsencode((project.resolve() / ".swarm").relative_to(root).as_posix()).split(b"/")


def _hash_entry(update, path, mode):
    if stat.S_ISLNK(mode):
        content = hashlib.sha256(os.fsencode(os.readlink(path)))
        update(b"link\0" + content.digest())
    elif stat.S_ISREG(mode):
        # A concurrent replacement with a pipe must never block the fingerprint.
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as f:
            before = os.fstat(f.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ValueError(f"source changed while fingerprinting {path}")
            update(b"x" if before.st_mode & stat.S_IXUSR else b"f")
            content = hashlib.sha256()
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                content.update(chunk)
            after = path.lstat()
            if any(getattr(before, key) != getattr(after, key) for key in (
                    "st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns")):
                raise ValueError(f"source changed while fingerprinting {path}")
            update(content.digest())
    else:
        raise ValueError(f"cannot fingerprint {path}")


def _hash_dir(update, root_dir):
    entries = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        for d in dirnames:
            p = Path(dirpath) / d
            if p.is_symlink():
                entries.append(p.relative_to(root_dir))
        for fn in filenames:
            entries.append((Path(dirpath) / fn).relative_to(root_dir))
    for rel in sorted(entries):
        name = os.fsencode(rel)
        update(len(name).to_bytes(8, "big") + name)
        _hash_entry(update, root_dir / rel, (root_dir / rel).lstat().st_mode)


# Git status told to read every submodule, whatever the repository's own setting leaves out.
ALL_SUBMODULES = "--ignore-submodules=none"


def repositories_in(project: "Path | str", *, deadline: "float | None" = None) -> "Iterator[str]":
    """Each repository below PROJECT, a folder that is none itself, by its path from there. One inside another is that
    one's own matter, as `landing_guards` reads it. The walk's own listing shows a `.git`: a folder costs no call more."""
    top = os.fspath(project)
    for dirpath, dirnames, filenames in os.walk(top):
        if dirpath == top:
            dirnames[:] = [name for name in dirnames if name not in (".git", ".swarm")]
        elif (".git" in dirnames or ".git" in filenames) and checked_out(Path(dirpath), deadline=deadline):
            dirnames[:] = []
            yield Path(dirpath).relative_to(top).as_posix()
        else:
            dirnames[:] = [name for name in dirnames if name != ".git"]


def held_repositories(project: "Path | str", *, deadline: "float | None" = None) -> "list[str]":
    """The repositories a project folder that is none itself holds, at any depth, by path: where its work is committed,
    one commit a repository (`commit --in`). Read by the fingerprint, `accept`, `commit` and the board alike.
    DEADLINE bounds the Git calls (`time_left`)."""
    return sorted(repositories_in(project, deadline=deadline))


def _walked_files(root, nested, held=()):
    """Every file and linked folder under ROOT, a folder Git does not hold, each named from it. A repository in HELD
    is one name: Git lists its files, so its ignore rules hold (seen 2026-12-24: a build folder a nested repository
    ignores was fingerprinted file by file, and green checks ended dirty)."""
    files = [os.fsencode(name) for name in held]
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        rel_dir = here.relative_to(root)
        dirnames[:] = [
            d for d in dirnames
            if d != ".git" and (nested or rel_dir != Path(".") or d != ".swarm") and (rel_dir / d).as_posix() not in held
        ]
        files.extend(os.fsencode((here / d).relative_to(root)) for d in dirnames if (here / d).is_symlink())
        files.extend(os.fsencode((here / fn).relative_to(root)) for fn in filenames)
    return files


DEP_SKIP_DIRS = {".cache", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
# What leads the --symlink dependency fingerprint in a record: which fields it hashed. A file's relative path, mode, size
# and mtime, and its inode and ctime, neither of which a tool restores the way it restores an mtime, so a same-size edit
# with its mtime put back is seen. Content is never hashed, so an edit made in place, with its mtime and ctime both
# restored by something that can (a debugger, a filesystem-level write), is still invisible: this is a metadata
# fingerprint, never an integrity receipt.
DEP_DIGEST_MARKER = "v2:"


def _read_link_target(path):
    """Return encoded symlink target for PATH, or empty bytes on OSError."""
    try:
        return os.fsencode(os.readlink(path))
    except OSError:
        return b""


def _inside(root, path):
    """Whether PATH, with any `..` resolved and links left as the walk named them, lies inside ROOT: the only paths a
    fingerprint may ever be asked about."""
    return os.path.abspath(os.fspath(path)).startswith(os.path.abspath(os.fspath(root)) + os.sep)


def _stat_follow(path, root):
    """Return os.stat(PATH) following symlinks, or None when it cannot be read or names anything outside ROOT. One
    answer covers both, so no failure kind, and no folder the run does not hold, is distinguishable from another."""
    if not _inside(root, path):
        return None
    try:
        # Not a path from outside: _inside refused every one that leaves ROOT, so this answers for a folder under the
        # run's own project, and what it says is what the fingerprint records.
        return os.stat(path)  # NOSONAR pythonsecurity:S6549
    except OSError:
        return None


def _queue_subdir(path, name, rel, st, subdirs, visited):
    """Queue directory PATH for traversal if not skipped or already visited."""
    if name in DEP_SKIP_DIRS:
        return
    key = (st.st_dev, st.st_ino)
    if key not in visited:
        visited.add(key)
        subdirs.append((path, rel))


def _swarm_dir_keys(base):
    """Return {(st_dev, st_ino)} for BASE/.swarm (if any) so symlinks into the project root skip run data."""
    keys = set()
    swarm_st = _stat_follow(base / ".swarm", base)
    if swarm_st is not None and stat.S_ISDIR(swarm_st.st_mode):
        keys.add((swarm_st.st_dev, swarm_st.st_ino))
    return keys


def _dep_file_metadata(st):
    """The metadata a dependency file's fingerprint holds for STAT_RESULT ST: its mode, size and mtime, then its inode
    and ctime, which no user tool restores the way it restores an mtime."""
    found = st.st_mode.to_bytes(4, "big") + st.st_size.to_bytes(8, "big") + st.st_mtime_ns.to_bytes(8, "big", signed=True)
    return found + st.st_ino.to_bytes(8, "big") + st.st_ctime_ns.to_bytes(8, "big", signed=True)


def _hash_dep_entry(update, entry, rel_prefix, subdirs, visited, root, skip_keys=()):
    """Hash one directory entry's metadata (relative path, mode, size, mtime, inode and ctime — never
    content) and queue subdirs."""
    name_bytes = os.fsencode(entry.name)
    rel = name_bytes if not rel_prefix else rel_prefix + b"/" + name_bytes
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        update(b"err\0" + rel + b"\0")
        return
    mode = st.st_mode
    if stat.S_ISLNK(mode):
        update(b"l\0" + rel + b"\0" + mode.to_bytes(4, "big") + _read_link_target(entry.path) + b"\0")
        target_st = _stat_follow(entry.path, root)
        if target_st is None:
            update(b"lm\0")
        elif stat.S_ISDIR(target_st.st_mode):
            _queue_subdir(entry.path, entry.name, rel, target_st, subdirs, visited)
        elif stat.S_ISREG(target_st.st_mode):
            update(b"lf\0" + _dep_file_metadata(target_st))
        return
    if stat.S_ISDIR(mode):
        if entry.name not in DEP_SKIP_DIRS and (st.st_dev, st.st_ino) not in skip_keys:
            update(b"d\0" + rel + b"\0" + mode.to_bytes(4, "big"))
            _queue_subdir(entry.path, entry.name, rel, st, subdirs, visited)
        return
    update(b"f\0" + rel + b"\0" + _dep_file_metadata(st))


def _hash_dep_dir(update, root_dir, skip_keys=()):
    """Fast metadata fingerprint of a --symlink dependency directory, skipping ephemeral cache subdirs."""
    # ROOT_DIR is `link_at`'s answer: one folder name inside the run's project, canonicalised. Whether it is still
    # there is what the fingerprint records, never a fact about a folder the run does not hold.
    try:
        root_stat = os.stat(root_dir)  # NOSONAR pythonsecurity:S6549
    except OSError:
        update(b"missing\0")
        return
    if not stat.S_ISDIR(root_stat.st_mode):
        update(b"notdir\0" + root_stat.st_mode.to_bytes(4, "big") + root_stat.st_size.to_bytes(8, "big")
               + root_stat.st_mtime_ns.to_bytes(8, "big", signed=True))
        return
    visited = {(root_stat.st_dev, root_stat.st_ino), *skip_keys}
    root = os.fspath(root_dir)
    stack = [(root, b"")]
    while stack:
        dirpath, rel_prefix = stack.pop()
        # DIRPATH is a folder _queue_subdir queued under ROOT_DIR, never one leafed in from a record.
        try:
            with os.scandir(dirpath) as it:  # NOSONAR pythonsecurity:S6549
                items = sorted(it, key=lambda e: e.name)
        except OSError:
            update(b"unreadable\0" + rel_prefix + b"\0")
            continue
        subdirs = []
        for entry in items:
            _hash_dep_entry(update, entry, rel_prefix, subdirs, visited, root, skip_keys)
        stack.extend(reversed(subdirs))


def symlink_digest(symlinks, link_from):
    """Fast metadata-based fingerprint (path, mode, size, mtime, inode and ctime — never content) of --symlink
    dependency directories under LINK_FROM; not a cryptographic integrity check."""
    if not symlinks or not link_from:
        return None
    digest = hashlib.sha256()
    base = Path(os.path.realpath(os.fspath(link_from)))
    skip_keys = _swarm_dir_keys(base)
    for name in sorted(symlinks):
        # One folder name in LINK_FROM, as `validate_symlinks` let it in: a recorded name that is a path, or leaves
        # the project, is refused rather than followed, so no fingerprint ever answers for it.
        path = link_at(link_from, name)
        if path is None:
            raise ValueError("--symlink %r is not one folder name in %s" % (name, link_from))
        digest.update(b"symlink-dep\0" + os.fsencode(name) + b"\0")
        _hash_dep_dir(digest.update, path, skip_keys)
    return DEP_DIGEST_MARKER + digest.hexdigest()


def symlink_digest_changed(candidate):
    """Whether CANDIDATE's --symlink dependency fingerprint changed since preparation."""
    symlinks = candidate.get("symlinks")
    return bool(symlinks) and symlink_digest(symlinks, candidate.get("project")) != candidate.get("symlink_digest")


def _links_left(project, rel_prefix, names, link_from):
    """Of the --symlink NAMES of a candidate's checkout: those still the link Swarm made, as Git names them from its
    root, under which PROJECT lies at REL_PREFIX, and those gone or replaced."""
    kept, gone = set(), []
    for name in names:
        if swarm_link(project, name, link_from):
            kept.add(os.fsencode(name if rel_prefix == Path(".") else f"{rel_prefix.as_posix()}/{name}"))
        else:
            gone.append(os.fsencode(name))
    return kept, gone


def _listed_files(project, rel_prefix, found, nested, skip_untracked, link_from, besides=(), is_held=False):
    """The source files Git lists in the repository FOUND, with every tracked name's "mode object stage", the
    submodules' recorded commits, and the --symlink names that are no longer Swarm's link.
    An untracked file in BESIDES, or recorded as a check's output (`set_aside`), is none of them."""
    root = found[0]
    # Every tracked name with its "mode object stage"; a submodule's mode is 160000 and its object the recorded commit.
    tracked = {name: meta.split() for meta, _, name in (
        entry.partition(b"\t") for entry in git(root, "ls-files", "-z", "--stage").split(b"\0") if entry)}
    gitlinks = {name: meta[1] for name, meta in tracked.items() if meta[0] == b"160000"}
    # Run data is never source, whatever the project's .swarm/.gitignore says; a nested repository's is the user's.
    skip = not_source(found)[1:] if nested else not_source(found)
    ignored_links, gone = _links_left(project, rel_prefix, skip_untracked, link_from) if skip_untracked and not nested else (set(), [])
    untracked = [
        file for file in git(root, "ls-files", "-z", "--others", "--exclude-standard").split(b"\0")
        if file and file not in ignored_links and file not in besides
    ]
    if is_held or not nested:  # any other nested repository's files are all the user's
        aside = set_aside(root, untracked)
        untracked = [file for file in untracked if file not in aside]
    files = [file for file in [*tracked, *untracked] if file and not in_worktree(file, skip)]
    return files, tracked, gitlinks, gone


def _source_mode(path, name, tracked, gitlinks):
    """The mode of the source entry at PATH, or None for one that is no entry of its own."""
    try:
        mode = path.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        # A deleted file is absent whether or not the index still lists it: staging the deletion changes no source.
        return None
    if stat.S_ISDIR(mode) and name in tracked and name not in gitlinks and not (path / ".git").exists():
        # A tracked file replaced by a folder: the files in it are listed on their own, as they are once staged.
        return None
    return mode


def _hash_repository(update, path, pointers, seen_roots):
    update(b"repo\0" + bytes.fromhex(source_digest(path, nested=True, seen_roots=seen_roots, pointers=pointers)))


def _hash_submodule(update, path, recorded, pointers, seen_roots):
    """Fingerprint the submodule at PATH, whose recorded commit is RECORDED."""
    if not checked_out(path):
        if any(path.iterdir()):
            update(b"dir\0")
            _hash_dir(update, path)
        else:
            update(b"gitlink\0" + recorded)
        return
    sub_head = git(path, "rev-parse", "HEAD", optional=True) if pointers else None
    if sub_head and not git(path, "status", "--porcelain", "--untracked-files=normal", ALL_SUBMODULES):
        # A clean submodule stands for its commit, the one staging records: the recorded one, or a new one
        # whose pointer is staged or not yet, alike.
        update(b"gitlink\0" + sub_head.strip())
    else:
        _hash_repository(update, path, pointers, seen_roots)


def _hash_git_folder(update, path, is_tracked, pointers, seen_roots):
    """Fingerprint a folder that holds a .git: a nested repository, or a folder with a .git that is none."""
    sub_top = toplevel(path)
    if sub_top is not None and Path(os.fsdecode(sub_top.rstrip(b"\n"))).resolve() == path.resolve() and path.resolve() not in seen_roots:
        _hash_repository(update, path, pointers, seen_roots)
        return
    update(b"dir\0")
    if not is_tracked:
        _hash_dir(update, path)


def _hash_source(update, path, mode, name, listed, pointers, seen_roots):
    """Fingerprint one source entry; LISTED is the tracked names and the submodules' recorded commits."""
    tracked, gitlinks = listed
    if stat.S_ISLNK(mode) or stat.S_ISREG(mode):
        _hash_entry(update, path, mode)
    elif stat.S_ISDIR(mode) and name in gitlinks:
        _hash_submodule(update, path, gitlinks[name], pointers, seen_roots)
    elif stat.S_ISDIR(mode) and (path / ".git").exists():
        _hash_git_folder(update, path, name in tracked, pointers, seen_roots)
    else:
        raise ValueError(f"cannot fingerprint {path}")


def _into(digest, entry):
    """What feeds DIGEST and, when there is one, the ENTRY's own fingerprint."""
    if entry is None:
        return digest.update

    def update(data):
        digest.update(data)
        entry.update(data)
    return update


def source_digest(project, nested=False, seen_roots=None, pointers=False, entries=None, head=None, skip_untracked=(),
                  link_from=None, besides=(), heads=None, is_held=False):
    """Fingerprint the sources. The project's own .swarm folder holds run data and is left out; a folder of that
    name anywhere else, a nested repository's included, is the user's and counts as source.
    With POINTERS, as for an isolated candidate, a clean checked-out submodule stands for its commit, as an empty one
    does: the integration checkout never has it checked out, and the commit that lands records only the pointer.
    Without, the checks read the submodule's files in place, so a checked-out one is fingerprinted by its contents,
    which staging its pointer does not change, and one deinitialised after a pass no longer matches it.
    ENTRIES, when supplied, collects each source entry's fingerprint for comparing candidates.
    SKIP_UNTRACKED names the --symlink links of a candidate's checkout, made from LINK_FROM: one is left out only while
    it is still that link. One gone or replaced counts, as a file of the checkout's own and as a mark that none is left.
    BESIDES names untracked files to fingerprint the sources without, as `git ls-files` names them.
    A folder that is no repository and holds some (`held_repositories`) fingerprints each as Git lists it, its entries
    named from the project; HEADS gives the commit one of them is read as of, by folder, as HEAD does for a checkout.
    IS_HELD says PROJECT is such a one: a check's output there is set aside, as its commit leaves it out."""
    resolved_project = project.resolve()
    seen_roots = seen_roots or set()
    if resolved_project in seen_roots:
        raise ValueError(f"cyclic repository at {project}")
    seen_roots = seen_roots | {resolved_project}
    found = repository(project)
    held = set()
    if found is None:
        root, head = resolved_project, b"non-git"
        held = {os.fsencode(name) for name in held_repositories(root)} if not nested else set()
        files, tracked, gitlinks, gone = _walked_files(root, nested, [os.fsdecode(name) for name in held]), {}, {}, []
        if not nested:
            aside = set_aside(root, [name for name in files if name not in held]).union(besides)
            files = [name for name in files if name not in aside]
    else:
        root = found[0]
        rel_prefix = resolved_project.relative_to(root.resolve())
        files, tracked, gitlinks, gone = _listed_files(project, rel_prefix, found, nested, skip_untracked, link_from,
                                                         besides, is_held)
        # HEAD, when given, stands for the checkout's own: the files as they are, fingerprinted as of another commit.
        head = head or git(root, "rev-parse", "HEAD", optional=True) or b"unborn"
    digest = hashlib.sha256(head + b"\0")
    for name in gone:
        # The digest of a checkout whose link was there has no such mark, whatever Git lists or ignores in its place.
        digest.update(b"link-gone\0" + name + b"\0")
    for name in sorted(set(files)):
        path = root / os.fsdecode(name)
        if name in held:
            # As `_hash_repository` feeds it, with each of its files an entry of its own: a commit there moves its HEAD,
            # never the entries, which is what a landed candidate is compared by.
            inner = None if entries is None else {}
            digest.update(len(name).to_bytes(8, "big") + name + b"repo\0" + bytes.fromhex(source_digest(
                path, nested=True, seen_roots=seen_roots, pointers=pointers, entries=inner, head=(heads or {}).get(os.fsdecode(name)),
                besides={one[len(name) + 1:] for one in besides if one.startswith(name + b"/")}, is_held=True)))
            if entries is not None and inner is not None:
                entries.update({"%s/%s" % (os.fsdecode(name), key): value for key, value in inner.items()})
            continue
        mode = _source_mode(path, name, tracked, gitlinks)
        if mode is None:
            continue
        digest.update(len(name).to_bytes(8, "big") + name)
        entry = None if entries is None else hashlib.sha256()
        _hash_source(_into(digest, entry), path, mode, name, (tracked, gitlinks), pointers, seen_roots)
        if entry is not None:
            entries[os.fsdecode(name)] = entry.hexdigest()
    return digest.hexdigest()


BOARD_WAIT = 30  # seconds a command asks for the board's lock before it gives up
BOARD_POLL = 0.05


class BoardBusy(ValueError):
    """The board's lock was not taken in time. No LockBusy: that is the verification lock's, which its callers queue behind."""


def board_busy(lock: Path, record: Path) -> str:
    """The refusal of a command that did not get LOCK in time, naming who holds it as the holder's RECORD says."""
    try:
        holder = json.loads(record.read_text(encoding="utf-8"))
        who = "process %d (%s)" % (holder["pid"], shown(holder["command"]))
    except (OSError, ValueError, KeyError, TypeError):  # none yet, cut short, or of a holder that writes none
        who = "a process that left no record of itself"
    return ("The board is busy: %s has held its lock %s for over %d seconds. Try again; if that process hangs, it has to be ended first"
            % (who, lock, BOARD_WAIT))


@contextmanager
def board_lock(run: Path, patient: bool = False) -> "Iterator[None]":
    """The board's lock, waited for BOARD_WAIT seconds at most, or for good when PATIENT: a take that puts on record what
    was done since the lock was let go would lose that by giving up, and so would one of `checks` or `gate`, which only
    the board's waiter starts: nobody reads their refusal, and the waiter ends what they were to run as crashed.
    Who holds it is in `<the lock file>.holder` meanwhile, for the refusal alone: the lock itself says whether it is
    held. `board/commands.py` writes and reads the same record, and takes the lock again by the same rule."""
    path = run / ".lock"
    record = path.with_name(path.name + ".holder")
    with path.open("a") as lock:
        deadline = time.monotonic() + BOARD_WAIT
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not patient and time.monotonic() >= deadline:
                    raise BoardBusy(board_busy(path, record)) from None
            time.sleep(BOARD_POLL)
        # Folders by their name alone, so the action is still in the part that is kept.
        command = " ".join(os.path.basename(word) if word.startswith("/") else word for word in sys.argv)[:200]
        with suppress(OSError):  # a folder it cannot write in costs the name, never the command
            record.write_text(json.dumps({"pid": os.getpid(), "command": command, "started": time.time()}) + "\n", encoding="utf-8")
        try:
            yield
        finally:
            with suppress(OSError):
                record.unlink()


def read_board(run):
    """The roster and the posts, read under the board's lock: a load completes a post its writer has saved and not yet
    appended, so beside that writer it would append the post a second time. For a caller that does not hold the lock,
    in the middle of its work: `prepare`, with the candidate built."""
    with board_lock(run, patient=True):
        return load(run)


def lock_directory(project, run):
    """Where the verification lock of PROJECT's checkout lives: its Git folder, which every project in the checkout
    shares, or RUN's .swarm folder outside Git."""
    git_dir = git(project, "rev-parse", "--absolute-git-dir", optional=True)
    return Path(os.fsdecode(git_dir.rstrip(b"\n"))) if git_dir else Path(run).parent


LOCK_GRACE = 0.5


class LockBusy(ValueError):
    """The verification lock was not taken in time: told apart from a refusal inside the locked action."""


@contextmanager
def verification_lock(directory, wait=0):
    """Held for one verification action in the checkout. Refused at once when another holds it, or after WAIT seconds
    of asking: a verifier's test waits its turn, since every verifier is sent the same candidate and a refusal read
    as a result was posted as NOT VERIFIED, which withdrew the pass the other verifier had just earned."""
    with (directory / ".verification.lock").open("a") as lock:
        # Never refused in under LOCK_GRACE: the board's `attention` probes this lock for an instant to see whether an
        # action runs, and a refusal over that would be read as another action in the way.
        deadline, told = time.monotonic() + max(wait, LOCK_GRACE), not wait
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockBusy("another verification action is already running in this checkout") from None
            if not told:
                print("Waiting for the verification action running in this checkout (another verifier's test?) to end. "
                      "This is no result: post no verdict on it", file=sys.stderr, flush=True)
                told = True
            time.sleep(0.2)
        yield


def observers(members, workers, owing):
    """The WORKERS whose report cannot change the candidate: one that writes nothing, that no member the candidate
    does hold waits for (`dependencies`, the relation readiness itself reads), and that owes no open finding. Read off
    the roster and the ledger, never off what a report says. Seen live: a sweep investigator nobody depended on was
    replaced three seconds after the candidate was prepared, which voided it and woke the verifier twice for nothing."""
    watching = {name for name in workers if members[name].get("writes") == "0" and name not in owing}
    while True:
        # Only a worker the candidate records: one left out of a partial candidate, or registered after it, keeps no
        # observer in it that the candidate's own workers do not wait for.
        needed = {dep for name in workers if name not in watching for dep in dependencies(members[name])}
        if not watching & needed:
            return watching
        watching -= needed


def inputs(run, mode, subset=None, *, allow_closed=False, among=None):
    """The READY post and commit of every contributing worker, or of the workers SUBSET names for a partial candidate.
    AMONG, for a candidate already prepared, is the workers it holds."""
    state, posts = load(run)
    if state.get("closed") and not allow_closed:
        raise ValueError(RUN_CLOSED)
    return inputs_in(state, posts, mode, subset, among)


def inputs_in(state, posts, mode, subset=None, among=None):
    """`inputs` for a board already read: the board asks it before it starts a planned prepare."""
    members = state["members"]
    # A member held by `pause NAME` counts as one that is not ready, its report standing or not.
    held = {name for name, member in members.items() if is_held(member)}
    ready = {name: post for name, post in readiness(members, posts).items() if name not in held}
    # A consultant advises the coordinator: it contributes nothing to the candidate. A worker registered after the
    # candidate was prepared is not in it either. Seen live: a worker added for follow-up work held up `accept`.
    # ...unless an open finding is its to answer: a pass would close it and acceptance move the ledger past it. Read
    # from the ledger, so it holds through a `revise` and for the successor of a replaced worker, until a new READY.
    owing = {owner for finding in ledger(state, posts).values() if finding["open"] for owner in finding["owners"]}
    workers = [name for name, member in members.items()
               if member.get("role") == "worker" and not member.get("killed") and member.get("consult") != "1"
               and member.get("milestone_held") != "1"
               and (among is None or name in among or (name not in ready and name in owing))]
    stray = sorted(set(subset or ()) - set(workers))
    if stray:
        raise ValueError("--members takes the active workers a candidate holds, and not " + ", ".join("@" + n for n in stray))
    result = {}
    # A new candidate does not wait for a worker whose report cannot change it (`observers`) and that has reported
    # nothing yet: it is left out of the candidate anyway, below. Seen live: two fixes stood READY for six minutes with
    # no check queued, while the candidate waited for two read-only investigators nobody depended on to finish reading,
    # and the coordinator slept. A finding on the board is the coordinator's to confirm first, as before, and a run of
    # observers alone has their reports for its product and waits for them.
    reported = latest_reports(posts)
    watching = {name for name in (observers(members, workers, owing) if among is None and subset is None else ())
                if reported.get(name, {}).get("kind") != "finding"}
    if len(watching) == len(workers):
        watching = set()
    for name in workers:
        member = members[name]
        if subset is not None and name not in subset:
            continue
        if name not in ready and name in watching:
            continue
        if name in held:
            raise ValueError(f"waiting for READY from @{name}: it is held ({members[name]['paused']}); resume {name} lifts that")
        if name not in ready:
            reported = latest_reports(posts).get(name, {}).get("kind") == "ready"
            raise ValueError(f"waiting for READY from @{name}" + (
                ": its last one no longer counts, because a NOT PASSED followed it, a member it depends on is not "
                "ready, or a question the coordinator put to it since is still open" if reported else ""))
        post = ready[name]
        revision = post.get("revision")
        wants_commit = mode == "isolated" and member.get("writes") != "0"
        if wants_commit != bool(revision):
            raise ValueError(f"@{name} READY must {'include' if wants_commit else 'omit'} a commit")
        result[name] = [post["seq"], revision]
    if not result:
        raise ValueError("there are no active workers")
    if among is None:
        # A new candidate waits for every worker's READY, as above, and records the ones that can change it. From then
        # on the names are the candidate's own (AMONG), so one prepared before this rule keeps every worker it recorded.
        # A run of observers alone has their reports for its product: all of them are recorded.
        counted = {name: report for name, report in result.items() if name not in observers(members, result, owing)}
        return counted or result
    return result


def save_candidate(run, candidate):
    atomic_write(run / "verification.json", json.dumps(candidate, indent=2))


def candidate_for(run, project, identifier):
    with (run / "verification.json").open(encoding="utf-8") as file:
        candidate = json.load(file)
    if not isinstance(candidate, dict):
        raise ValueError("verification.json is not a candidate; prepare a new one")
    if candidate.get("candidate") != identifier or candidate.get("project") != str(project):
        raise ValueError("that verification candidate has been superseded or belongs to another project")
    candidate["path"] = candidate_folder(run, project, candidate.get("path"))
    return candidate


def candidate_folder(run, project, recorded):
    """Where a candidate is: the project itself as the command line named it, or a checkout in the run folder by its
    real path, which is the name `prepare` recorded. ValueError for a record that names any other folder: none is followed."""
    folder, kept = os.path.realpath(str(recorded)), os.path.realpath(str(run))
    if folder == os.path.realpath(str(project)):
        return str(project)
    if not folder.startswith(kept + os.sep):
        raise ValueError("that verification candidate names a folder outside the project and the run; prepare a new one")
    return folder


def check_no_checks(run, recorded):
    coders = sorted(name for name, member in load_state(run)["members"].items()
                    if name in recorded and member.get("writes") != "0" and member.get("profile") != "designer")
    if coders:
        raise ValueError("--no-checks is for a run whose only writers are designers; give --check commands that test the work of "
                         + ", ".join("@" + name for name in coders))


CHECK_CLASSES = ("compile", "unit", "integration", "hygiene")
CHECK_CLASS = re.compile(r"^(compile|unit|integration|hygiene):(?!:)(.*)$", re.S)


GATE_CLASS = re.compile(r"^(compile|hygiene|unit|integration):(?!:)(.*)$", re.DOTALL)


def split_check(value):
    """(class, command) of one `--check` value: `unit:npm test` is a unit check, and a value with no class prefix (or
    one like `unit::x`, a command of its own) is an integration check, whole."""
    found = CHECK_CLASS.match(value)
    cls, command = (found.group(1), found.group(2)) if found else ("integration", value)
    if not command.strip():
        raise ValueError("each verification check must be a nonempty command")
    return cls, command


def split_gate(value):
    """(class, command) of one `--gate` value: `compile` or `hygiene`, bare values as `compile`; `unit` and
    `integration` refused."""
    found = GATE_CLASS.match(value)
    if found:
        cls, command = found.group(1), found.group(2)
        if cls in ("unit", "integration"):
            raise ValueError("a gate runs compile or hygiene commands on one worker's commit; give unit and "
                             "integration checks with --check")
    else:
        cls, command = "compile", value
    if not command.strip():
        raise ValueError("each gate must be a nonempty command")
    return cls, command


def plan_gates(plan):
    """[(class, command)] of `--gate` entries in PLAN; empty unless PLAN is isolated."""
    if not plan or plan[0] != "isolated":
        return []
    gates, rest = [], list(plan[1:])
    while rest:
        key, equals, value = rest.pop(0).partition("=")
        if key == "--gate":
            if not equals:
                value = rest.pop(0) if rest else ""
            gates.append(split_gate(value))
    return gates


def plan_base(plan):
    """The `--base` ref recorded in PLAN, or None."""
    rest, base = list(plan[1:]) if plan else [], None
    while rest:
        key, equals, value = rest.pop(0).partition("=")
        if key == "--base":
            if not equals:
                value = rest.pop(0) if rest else None
            base = value
    return base


def planned_checks(quick, checks):
    """(commands, classes) a candidate records for these `--quick-check` and `--check` values: quick ones first, as
    compile checks and never parsed, then each command once, its first occurrence keeping its class."""
    if any(not command.strip() for command in quick):
        raise ValueError("each verification check must be a nonempty command")
    found = {}
    for cls, command in [*(("compile", command) for command in quick), *map(split_check, checks)]:
        found.setdefault(command, cls)
    return list(found), list(found.values())


def final_tier(commands: "list[str]", finals: "list[str]") -> "tuple[list[str], list[str]]":
    """(commands, classes) of these `--final-check` values: the checks run once, on the candidate that passed. One of
    COMMANDS, the checks every candidate runs, is refused: it would have passed on the same files already."""
    commands_once, classes = planned_checks([], finals)
    if both := [command for command in commands_once if command in commands]:
        raise ValueError("`%s` is given as a check of every candidate and as a final check: give it once" % both[0])
    if finals and not commands:
        raise ValueError("--final-check runs on a candidate that passed: give at least one --check or --quick-check for "
                         "every candidate beside it")
    return commands_once, classes


def check_checks_field(run, candidate, recorded):
    # An empty list passes only when `prepare --no-checks` asked for it: a candidate that lost its commands does not.
    deliberate = candidate.get("no_checks") is True and candidate.get("checks") == []
    if deliberate:
        check_no_checks(run, recorded)
    elif (not isinstance(candidate.get("checks"), list) or not candidate["checks"]
          or any(not isinstance(check, str) or not check.strip() for check in candidate["checks"])):
        raise ValueError("the candidate is missing verification commands; prepare a new candidate")
    classes = candidate.get("classes")
    if (not isinstance(classes, list) or len(classes) != len(candidate["checks"])
            or any(cls not in CHECK_CLASSES for cls in classes)):
        raise ValueError("the candidate's check classes do not match its commands; prepare a new candidate")
    finals, final_classes = finals_of(candidate)
    if len(finals) != len(final_classes) or any(cls not in CHECK_CLASSES for cls in final_classes):
        raise ValueError("the candidate's final checks do not match their classes; prepare a new candidate")


def subset_of(candidate):
    """The workers a partial candidate holds, or None for one that holds every worker."""
    return candidate["members"] if candidate.get("partial") else None


def check_inputs(run, candidate):
    recorded = inputs(run, candidate["mode"], subset_of(candidate), among=candidate.get("members"))
    check_checks_field(run, candidate, recorded)
    if candidate["inputs"] != recorded:
        raise ValueError("worker readiness changed; prepare and test a new candidate")
    work = Path(candidate["path"])
    if candidate["mode"] == "isolated" and git(work, "rev-parse", "HEAD").decode().strip() != candidate["commit"]:
        raise ValueError("the integration checkout changed commit")
    if source_digest(work, pointers=candidate["mode"] == "isolated",
                     skip_untracked=candidate.get("symlinks") or (), link_from=candidate.get("project")) != candidate["digest"]:
        raise ValueError("source files changed; prepare and test a new candidate")
    if symlink_digest_changed(candidate):
        raise ValueError("symlinked dependencies changed; prepare and test a new candidate")


def is_run_data(name, run_data):
    """A path, as Git names it from the repository root, that is the project's own .swarm folder or lies under it."""
    return name.rstrip(b"/").split(b"/")[:len(run_data)] == run_data


def pending_changes(project: Path, run_data: "list[bytes] | None" = None, codes: bool = False, *,
                    git_index: "str | None" = None, timeout: "float | None" = None) -> "list[Any]":
    """Paths git reports as changed or untracked, other than a check's recorded output (`set_aside`) and Swarm's own
    run data: the project's .swarm folder, or
    RUN_DATA for a checkout whose top folder is not the run's project. With CODES, (XY, path) pairs of git's status.
    TIMEOUT, when given, is the whole read's: its Git calls share it, and GitTimeout says it ran out."""
    # One span for every call: a timeout each would let the read take several times what the caller allowed.
    deadline = None if timeout is None else time.monotonic() + timeout
    found = repository(project, deadline=deadline)
    if found is None:
        raise ValueError(NO_REPOSITORY)
    skip = not_source(found, run_data, deadline=deadline)
    entries = git(project, "--no-optional-locks", "status", "--porcelain", "-z", "--untracked-files=all",
                  ALL_SUBMODULES, index=git_index, timeout=time_left(deadline)).split(b"\0")
    listed, index = [], 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if not entry:
            continue
        paths = [entry[3:]]
        if any(letter in entry[:2] for letter in (b"R", b"C")):
            paths.append(entries[index])  # the other side of a rename can cross the .swarm boundary
            index += 1
        listed.extend((entry[:2], path) for path in paths
                       if not in_worktree(path, skip))
    untracked = [path for code, path in listed if code == b"??"]
    aside = set_aside(found[0], untracked, deadline=deadline)
    return [(code, path) if codes else path for code, path in listed if code != b"??" or path not in aside]


# Diff hygiene: mechanical checks on what a candidate changes, made at `prepare` so that a candidate with one of these
# defects never costs a verifier's review. Ported from OpenSwarm (MIT, Copyright (c) 2026 Heewon Oh): rewriteGuard.ts,
# reformatMix.ts and callerCheckGuard.ts. Where upstream repairs a file or reads the worker's summary, this reads the
# READY reports and only refuses: nothing here edits a source.
REWRITE_MIN_LINES = 20  # a shorter file may be rewritten freely: rewriting 15 lines is an edit
REWRITE_MAX_DELETED_RATIO = 0.3  # above the floor, losing more than this share of a file's lines is a rewrite
MAX_REFERENCE_HITS = 2000  # more references than this to removed symbols is refused, never guessed at
# Leading whitespace is meaning in these, so `git diff -w` cannot tell a re-indent from a change of logic there.
INDENT_SENSITIVE = re.compile(r"(\.(py|pyi|ya?ml|mk|mdx?|coffee|haml|pug|slim)$)|(^|/)(GNUm|m|M)akefile$")
# Lockfiles and build output are written by tools: never a worker's choice of formatting.
GENERATED = re.compile(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|uv\.lock)$"
                       r"|\.min\.js$|(^|/)(dist|build)/")
SOURCE_GLOBS = ("*.py", "*.pyi", "*.ts", "*.tsx", "*.js", "*.jsx", "*.mjs", "*.cjs", "*.swift", "*.rs", "*.go")
# Every setting that changes the shape of diff or grep output is pinned, so that no configuration of the user's or the
# repository's can make the parser below see nothing and pass a broken change.
GIT_PINNED = ("-c", "color.ui=never", "-c", "color.diff=never", "-c", "color.grep=never", "-c", "diff.noprefix=false",
              "-c", "diff.mnemonicPrefix=false", "-c", "diff.relative=false", "-c", "core.quotePath=false",
              "-c", "grep.fullName=false", "-c", "grep.column=false", "-c", "grep.lineNumber=false")
# Top-level only: methods share names across classes (`__init__`, `run`) and are no edge of the import graph.
PY_DEFINITION = re.compile(r"(?:async\s+)?(?:def|class)\s+([A-Za-z]\w*)\b", re.ASCII)
TS_EXPORT = re.compile(r"\s*export\s+(?:(?:default|declare|async|abstract)\s+)*(?:function\s*\*?\s*|class\s+|"
                       r"(?:const\s+enum|const|let|var|enum|type|interface)\s+)([A-Za-z_$][\w$]*)\b", re.ASCII)
NAME = r"[A-Za-z_$][\w$]*"
# Unindented lines only (top level), so Swift's modifiers are the ones a file-scope declaration takes: `static` or `override`
# is none. Not private/fileprivate, but `private(set)`, which hides the setter alone. Rust: `pub`, also
# `pub(crate)`. Go: a capital letter is the export, and a method (`func (r T) Name`) does not match.
DEFINITIONS = {
    ".swift": re.compile(r"(?:(?:public|open|internal|package|final|indirect|dynamic|weak|unowned|nonisolated|(?:unowned|nonisolated)\(unsafe\)|"
                         r"(?:fileprivate|private|internal|package)\(set\)|@\w+(?:\([^)]*\))?)\s+)*"
                         r"(?:func|class|struct|enum|protocol|actor|typealias|let|var)\s+([A-Za-z_]\w*)\b", re.ASCII),
    ".rs": re.compile(r"pub(?:\([^)]*\))?\s+(?:(?:async|unsafe|const|extern(?:\s+\"[^\"]*\")?)\s+)*"
                      r"(?:fn|struct|enum|trait|type|const|static(?:\s+mut)?|mod)\s+([A-Za-z_]\w*)\b", re.ASCII),
    ".go": re.compile(r"(?:func|type|var|const)\s+([A-Z]\w*)\b", re.ASCII),
}
GO_NAMES = re.compile(r"(?:var|const)\s+(\w+(?:\s*,\s*\w+)+)", re.ASCII)
TS_LIST = re.compile(r"export\s*(?:type\s*)?\{([^}]*)\}\s*;?\s*(?://.*)?$", re.ASCII)  # with a `from` it defines nothing


def declared(*sources):
    """{REWRITE, REFORMAT, REMOVED, NEWLINE, DELETED: the exact targets SOURCES declare}: a READY's `declares` field, each
    `KIND: target` as `allowances` writes them, or the coordinator's own allowances in the same shape. No text declares
    anything."""
    found = {"REWRITE": set(), "REFORMAT": set(), "REMOVED": set(), "NEWLINE": set(), "DELETED": set()}
    for source in sources:
        for line in source.get("declares", []):
            kind, _, target = line.partition(": ")
            found[kind].add(target[2:] if target.startswith("./") else target)
    return found


def is_python(name):
    return name.endswith((".py", ".pyi"))


def defined_symbols(name, line):
    """The public names LINE of the file NAME defines at the top level.
    shortcut: not a Python constant, the second name of `export const a = 1, b = 2`, nor one of an export list that spans
    lines; read them once a run is seen to break a caller of one."""
    extension = posixpath.splitext(name)[1]
    if extension == ".go" and (match := GO_NAMES.match(line)):
        return [one for one in re.findall(r"\w+", match[1]) if one[0].isupper()]
    if extension not in DEFINITIONS and not is_python(name) and (match := TS_LIST.match(line)):
        return [part.split()[-1] for part in match[1].split(",") if part.split()[-1:] not in ([], ["default"])]
    match = DEFINITIONS.get(extension, PY_DEFINITION if is_python(name) else TS_EXPORT).match(line)
    return [match[1]] if match else []


def comment_only(name, line):
    text = line.strip()
    if name.endswith((".go", ".rs")) and re.match(r"\*+[\w(]", text):  # `*p = Helper()` assigns through a pointer
        return False
    return text.startswith("#" if is_python(name) else ("//", "/*", "*"))


def mentions(clause, symbol):
    return re.search(r"(?<![\w$])%s(?![\w$])" % re.escape(symbol), clause, re.ASCII) is not None


PY_FROM = re.compile(r"^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]+(\((?:[^)#]|#[^\n]*\n)*\)|[^\n#]*(?:\\\n[^\n#]*)*)", re.ASCII | re.M)


def gives(clause, symbol):
    """Whether an import or export CLAUSE gives out the name SYMBOL: `sym`, `type sym` or `other as sym`, never
    `sym as other`."""
    return any(part.split()[-1:] == [symbol] for part in re.sub(r"#[^\n]*|[()\\]", " ", clause).split(","))


def takes(clause, symbol):
    """Whether an import CLAUSE takes the name SYMBOL from its module: `sym`, `type sym`, `sym as other` or a default
    import bound as `sym`, never `other as sym`, whose local name is no binding of the module's. A comment between the
    names is dropped first: one left in front of a name would hide it."""
    return any(re.sub(r"^type\s+", "", part.strip()).split()[:1] == [symbol]
               for part in re.sub(r"#[^\n]*|//[^\n]*|/\*.*?\*/|[(){}\\]", " ", clause, flags=re.S).split(","))


def alt_stems(definition, stem):
    """Alternative module names when DEFINITION is a package entry (`index.*` in JS/TS or `__init__.py[i]` in Python)."""
    parts = definition.rsplit("/", 2)
    return {stem, parts[-2]} if len(parts) >= 2 and parts[-2] else {stem}


def _ts_path_matches(path, stems, importer=None, definition=None):
    raw = re.sub(r"\.[cm]?[jt]sx?$", "", path.rstrip("/"))
    if definition is not None:
        def_mod = re.sub(r"(\.d)?\.[cm]?[jt]sx?$", "", definition)
        is_pkg = def_mod == "index" or def_mod.endswith("/index")
        def_dir = def_mod[:-6] if def_mod.endswith("/index") else ("" if def_mod == "index" else None)
        is_rel = raw in (".", "..") or raw.startswith(("./", "../"))
        if is_pkg:
            if is_rel and importer is not None:
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(importer), raw))
                if resolved == ".":
                    resolved = ""
                return resolved == def_mod or (def_dir is not None and resolved == def_dir)
            # Strip tsconfig/bundler alias prefixes (@scope/, @/, ~/, #/, $/, or leading @~#$ on a single segment).
            bare = re.sub(r"^(?:[@~#$][^/]*/|/)", "", raw)
            bare = bare.lstrip("@~#$")
            if "/" in bare:
                return (bare == def_mod or (def_dir is not None and bare == def_dir)
                        or def_mod.endswith("/" + bare) or bare.endswith("/" + def_mod)
                        or (def_dir is not None and (def_dir.endswith("/" + bare) or (def_dir != "" and bare.endswith("/" + def_dir)))))
            return bare in stems
        if is_rel and importer is not None:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(importer), raw))
            if not resolved.startswith(".."):
                return resolved == def_mod
    return raw.rsplit("/", 1)[-1] in stems


def ts_imports(source, symbol, stem=None, importer=None, definition=None):
    """Does a TypeScript or JavaScript file pull SYMBOL in from some module? With STEM, only an import that matches
    the defining module counts (resolving relative package imports against IMPORTER when given)."""
    stems = None if stem is None else {stem} if isinstance(stem, str) else set(stem)
    sym = re.escape(symbol)
    # import { a, sym as b } from / import sym from / import type { sym } from / export { sym } from. The clause is
    # anchored to real import shapes, so it cannot span from an unrelated `export const` to a later `from`.
    for clause, path in re.findall(r"\b(?:import|export)\s+(?:type\s+)?((?:%s\s*,\s*)?(?:\{[^}]*\}|\*\s*as\s+%s)|%s)\s*from\s*['\"]([^'\"]*)"
                                   % (NAME, NAME, NAME), source, re.ASCII):
        if stems is not None and not _ts_path_matches(path, stems, importer, definition):
            continue
        if takes(clause, symbol):
            return True
        space = re.search(r"\*\s*as\s+(%s)" % NAME, clause, re.ASCII)  # `import * as api from './lib'`, then `api.sym`
        if stems is not None and space and re.search(
                r"(?<![\w$.])%s\s*\??\.\s*%s(?![\w$])" % (re.escape(space[1]), sym), source, re.ASCII):
            return True
    def named(argument):
        """Whether a `require(...)` or `import(...)` ARGUMENT can be the defining module: with STEM, only a literal path to it."""
        literal = re.fullmatch(r"\s*['\"]([^'\"]*)['\"]\s*", argument)
        return stems is None or (literal is not None and _ts_path_matches(literal[1], stems, importer, definition))

    # const { sym } = require('x') / const { sym } = await import('x'), but not `{ other: sym }`
    for clause, argument in re.findall(r"(?:const|let|var)\s*\{([^}]*)\}\s*=\s*(?:require|await\s+import)\s*\(([^)]*)",
                                       source, re.ASCII):
        if named(argument) and takes(clause.replace(":", " "), symbol):
            return True
    # require('x').sym / (await import('x')).sym
    if any(named(argument) for argument in re.findall(r"(?:require|import)\s*\(([^)]*)\)\)?\s*\??\.\s*%s(?![\w$])" % sym,
                                                      source, re.ASCII)):
        return True
    # The names bound to whole modules: `import * as X`, `export * as X` (with STEM, read above), `const X = require(...)`.
    spaces = ([] if stems is not None else re.findall(r"\*\s+as\s+(%s)\s+from\s*['\"]" % NAME, source, re.ASCII)) + [
        name for name, argument in re.findall(r"(?:const|let|var)\s+(%s)\s*=\s*(?:require|await\s+import)\s*\(([^)]*)" % NAME,
                                              source, re.ASCII) if named(argument)]
    return any(re.search(r"(?<![\w$.])%s\s*\??\.\s*%s(?![\w$])" % (re.escape(space), sym), source, re.ASCII)
               for space in spaces)


def py_imports(source, symbol, definition, exact=False, importer=None):
    """Does a Python file pull SYMBOL in: `from m import sym`, `from m import *` of the defining module, or `alias.sym`?
    With EXACT, `from m import sym` counts only when m is the defining module."""
    def_mod = re.sub(r"\.pyi?$", "", definition)
    stem = def_mod.rsplit("/", 1)[-1]
    is_pkg = stem == "__init__"
    def_dir = def_mod[:-9] if def_mod.endswith("/__init__") else ("" if def_mod == "__init__" else None)
    stems = alt_stems(definition, stem) if is_pkg else {stem}

    def py_matches(module, child=None):
        if module.startswith(".") and importer is not None:
            dots = len(module) - len(module.lstrip("."))
            base_parts = [p for p in posixpath.dirname(importer).split("/") if p]
            if dots - 1 > len(base_parts):
                return False
            prefix = base_parts[:len(base_parts) - (dots - 1)]
            tail = [p for p in module[dots:].split(".") if p]
            if child:
                tail.append(child)
            resolved = "/".join(prefix + tail)
            return resolved == def_mod or (def_dir is not None and resolved == def_dir)
        parts = [p for p in module.lstrip(".").split(".") if p]
        if child:
            parts.append(child)
        mod_path = "/".join(parts)
        if is_pkg:
            if "/" in mod_path:
                return (mod_path == def_mod or (def_dir is not None and (mod_path == def_dir or def_dir.endswith("/" + mod_path)
                        or (def_dir != "" and mod_path.endswith("/" + def_dir))))
                        or def_mod.endswith("/" + mod_path) or mod_path.endswith("/" + def_mod))
            return mod_path in stems
        if "/" in mod_path:
            return mod_path == def_mod or def_mod.endswith("/" + mod_path)
        return (parts[-1] if parts else "") in stems

    bound = []
    for module, clause in PY_FROM.findall(source):
        clause = re.sub(r"#[^\n]*|[()\\]", " ", clause)
        if clause.strip() == "*":
            if py_matches(module):
                return True
            continue
        if takes(clause, symbol) and (not exact or py_matches(module)):
            return True
        for part in clause.split(","):  # `from pkg import api [as a]`: only the defining module binds `a.sym`
            imported = re.fullmatch(r"\s*(\w+)(?:\s+as\s+(\w+))?\s*", part, re.ASCII)
            if imported and py_matches(module, imported[1]):
                bound.append(imported[2] or imported[1])
    for names in re.findall(r"^[ \t]*import[ \t]+([^\n#]+)", source, re.ASCII | re.M):
        for part in names.split(","):
            alias = re.fullmatch(r"\s*([\w.]+)(?:\s+as\s+(\w+))?\s*", part, re.ASCII)
            # `import requests` does not make `requests.get` a caller of a `get` removed elsewhere.
            if alias and py_matches(alias[1]):
                bound.append(alias[2] or alias[1])
    return any(re.search(r"(?<![\w.])%s(?:\.\w+)*\.%s\b" % (re.escape(name), re.escape(symbol)), source, re.ASCII)
               for name in bound)


def use_paths(tree):
    """The full paths (lists of segments) a Rust `use` tree names: `crate::{a, b::{c}}` gives crate/a and crate/b/c."""
    if "{" not in tree:
        yield [part.strip() for part in tree.split("::") if part.strip()]
        return
    prefix, _, rest = tree.partition("{")
    parts, depth, start, inner = [], 0, 0, rest[:rest.rfind("}")] if "}" in rest else rest
    for index, char in enumerate(inner + ","):
        depth += char == "{"
        depth -= char == "}"
        if char == "," and depth == 0:
            parts.append(inner[start:index])
            start = index + 1
    for part in parts:
        for path in use_paths(part):
            yield [seg.strip() for seg in prefix.split("::") if seg.strip()] + path


def refers_to(name, code, symbol, definition, exact=False, package=None, redefined=()):
    """Whether a Swift, Rust or Go file (CODE, comments dropped) refers to SYMBOL removed from DEFINITION. Swift: any
    mention in another file, as every file of a module sees the others. Rust: a `use` naming it or `path::Name`. Go: a
    bare mention in a file of the same folder (one package), or `.Name` from another folder. With EXACT (another file
    defines the name too) Rust and Go need the defining module: `module::Name` or a `use` path with the module
    before the name; Go `package.Name` from another folder (PACKAGE, else the folder's name) and a bare mention in the
    folder itself; neither when the folder is among REDEFINED, the folders that define the name now (outside a test file)."""
    sym = re.escape(symbol)
    if name == definition:
        return False
    if name.endswith(".rs"):
        clauses = re.findall(r"\buse\b([^;]*);", code)
        uses = (re.sub(r"\bas\s+\w+", "", clause) for clause in clauses)
        # shortcut: a glob counts when it ends in the file's module (`crate` for lib.rs/main.rs); it fails closed, so it may
        # over-refuse a glob of a same-named module elsewhere. --allow removed:<symbol> waives it.
        parts = definition[:-3].split("/")
        module = {"crate"} if parts[-1] in ("lib", "main") else {parts[-2] if parts[-1] == "mod" and len(parts) > 1 else parts[-1]}
        globs = (g for clause in clauses for g in re.findall(r"(\w+)\s*::\s*\*", clause))
        if exact:
            return (any(len(path) > 1 and path[-1] == symbol and path[-2] in module for use in uses for path in use_paths(use))
                    or any(m[1] in module for m in re.finditer(r"(\w+)\s*::\s*%s(?!\w)" % sym, code, re.ASCII))
                    or any(g in module for g in globs))
        return (any(mentions(clause, symbol) for clause in uses) or re.search(r"::\s*%s(?!\w)" % sym, code, re.ASCII) is not None
                or any(g in module for g in globs))
    if name.endswith(".go"):
        folder = posixpath.dirname(definition)
        if exact and folder in redefined:  # a Go package is its folder: another of its files still defines the name
            return False
        bare = re.search(r"(?<![\w.])%s(?!\w)" % sym, code, re.ASCII) is not None
        if posixpath.dirname(name) == folder:
            return bare
        if not exact:
            return re.search(r"\.\s*%s(?!\w)" % sym, code, re.ASCII) is not None
        qualifier = package or posixpath.basename(folder)
        return bool(qualifier) and re.search(r"(?<![\w.])%s\s*\.\s*%s(?!\w)" % (re.escape(qualifier), sym), code, re.ASCII) is not None
    return mentions(code, symbol)


# Strings first, so a `//` inside one starts no comment; one pass, an unclosed `/*` is a comment to the end of the file.
COMMENTS = r'(%s)|/\*(?s:.*?)(?:\*/|\Z)|//[^\n]*'


def strip_comments(name, code):
    """CODE of the Swift, Rust or Go file NAME without its comments, strings kept (raw strings, Swift triple-quoted blocks)."""
    strings = r'"(?:\\.|[^"\\\n])*"'
    if name.endswith(".go"):
        strings += "|`[^`]*`"
    elif name.endswith(".swift"):
        strings = r'(?P<raw>#+)"(?s:.*?)"(?P=raw)|"""(?s:.*?)(?:"""|\Z)|' + strings
    elif name.endswith(".rs"):
        strings = r'\bb?r(?P<raw>#*)"(?s:.*?)"(?P=raw)|' + strings
    return re.sub(COMMENTS % strings, lambda m: m[1] or "", code)


def imports_symbol(name, source, symbol, definition, exact=False, package=None, redefined=()):
    """Whether file NAME, holding SOURCE, plausibly refers to SYMBOL removed from the file DEFINITION. With EXACT,
    only an import that names the defining module counts: for a symbol another file defines too."""
    if name.endswith((".swift", ".rs", ".go")):
        # Only the `//` lines go first: without the line that opens a block comment, the ones in it would read as code.
        code = strip_comments(name, "\n".join("" if line.strip().startswith("//") else line for line in source.split("\n")))
        # Swift cannot name the module a mention comes from where a namesake is defined elsewhere: satisfied.
        return not (exact and name.endswith(".swift")) and refers_to(name, code, symbol, definition, exact, package, redefined)
    code = "\n".join("" if comment_only(name, line) else line for line in source.split("\n"))
    if is_python(name):
        return py_imports(code, symbol, definition, exact, importer=name)
    stem = re.sub(r"(\.d)?\.[cm]?[jt]sx?$", "", definition.rsplit("/", 1)[-1])
    stems = alt_stems(definition, stem) if stem == "index" else {stem}
    return ts_imports(code, symbol, stems if exact else None, importer=name, definition=definition)


def go_block_names(lines, number):
    """The capitalised names line NUMBER (1-based) of the Go file LINES declares inside a top-level `var (`, `const (` or
    `type (` block: the nearest unindented line above it must open one."""
    declared = re.match(r"\t([A-Za-z_]\w*(?:[ \t]*,[ \t]*[A-Za-z_]\w*)*)", lines[number - 1])
    for index in range(number - 2, -1, -1):
        above = lines[index]
        if above[:1] not in (" ", "\t", ""):
            return [n for n in re.findall(r"\w+", declared[1]) if n[0].isupper()] if declared and re.match(
                r"(?:var|const|type)\s*\(", above) else []
    return []


def removed_public_symbols(diff, moved=None, source=None):
    """{symbol: the files it was removed from} for the public symbols a unified diff removes. One the same file defines
    again (a changed signature) is not removed from it; one a file loses and only another file defines is put in
    MOVED, when given, with the files it left. SOURCE(side, path), when given, gives the lines of the old or new file, which
    tells whether an indented Go line is declared in a var/const/type block."""
    removed, added, old, new, in_hunk, old_n, new_n = {}, {}, "", "", False, 0, 0

    def symbols(path, text, number, side):
        if found := defined_symbols(path, text):
            return found
        lines = source(side, path) if source and path.endswith(".go") and text.startswith("\t") else None
        return go_block_names(lines, number) if lines and number <= len(lines) else []
    for line in diff.split("\n"):
        # A file's headers come before its first hunk: inside one, `--- x` is a removed line `-- x`.
        if line.startswith("diff --git "):
            old = new = ""
            in_hunk = False
        elif line.startswith("@@ "):
            in_hunk = True
            old_n, new_n = map(int, re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line).groups())
        # An unquoted Git patch header ends in a tab when its path has spaces.
        elif not in_hunk and (header := re.fullmatch(r"--- (?:a/([^\t]+)\t?|/dev/null)", line)):
            old = header[1] or ""
        elif not in_hunk and (header := re.fullmatch(r"\+\+\+ (?:b/([^\t]+)\t?|/dev/null)", line)):
            new = header[1] or ""
        elif in_hunk and line.startswith("-") and old:
            for symbol in symbols(old, line[1:], old_n, "old"):
                removed.setdefault(symbol, []).append(old)
            old_n += 1
        elif in_hunk and line.startswith("+") and new:
            for symbol in symbols(new, line[1:], new_n, "new"):
                added.setdefault(symbol, set()).add(new)
            new_n += 1
    left = {symbol: [name for name in dict.fromkeys(names) if name not in added.get(symbol, ())]
            for symbol, names in removed.items()}
    if moved is not None:
        moved.update({symbol: names for symbol, names in left.items() if names and symbol in added})
    return {symbol: names for symbol, names in left.items() if names and symbol not in added}


def caller_issues(root, revisions, excluded, allowed, known=None):
    """A line for each file that still imports a public symbol the candidate removes. ALLOWED symbols are declared."""
    spec = ["--", *(":(top)" + glob for glob in SOURCE_GLOBS), *excluded]
    moved = {}

    cache = {}  # one read for each (side, path): a Go diff asks about every changed line of a file

    def source(side, path):
        if (side, path) not in cache:
            cache[side, path] = read(side, path)
        return cache[side, path]

    def read(side, path):
        if side == "old" or len(revisions) > 1:
            data = git(root, "cat-file", "-p", f"{revisions[0] if side == 'old' else revisions[1]}:{path}", optional=True)
        else:
            data = (root / path).read_bytes() if (root / path).is_file() else None
        return None if data is None else data.decode(errors="replace").split("\n")
    removed = removed_public_symbols(git(
        root, *GIT_PINNED, "diff", "--no-ext-diff", "--no-color", "--no-textconv", "--no-renames", "--src-prefix=a/",
        "--dst-prefix=b/", "--unified=0", *revisions, *spec).decode(errors="replace"), moved, source)
    removed = {**moved, **removed}
    if known is not None:
        known.update(removed)
    removed = {symbol: names for symbol, names in removed.items() if symbol not in allowed}
    if not removed:
        return []
    # One grep for every removed symbol. Exit status 1 is "no match"; anything else is an error, never a pass.
    env = clean_env()
    env["LC_ALL"] = "C"
    grep = subprocess.run(["git", "-C", str(root), *GIT_PINNED, "grep", "--no-color", "-z", "-n", "-I", "-F", "-w", "--untracked",
                           *(arg for symbol in removed for arg in ("-e", symbol)), *spec], capture_output=True, env=env)
    if grep.returncode not in (0, 1):
        raise ValueError("cannot look for callers of removed symbols: "
                         + (grep.stderr.decode(errors="replace").strip() or "git grep failed"))
    aside = set() if len(revisions) > 1 else {os.fsdecode(name) for name in set_aside(root, git(
        root, "ls-files", "-z", "--others", "--exclude-standard").split(b"\0"))}  # a check's output calls nothing
    hits = []
    for name, number, text in re.findall(rb"([^\0]+)\0(\d+)\0([^\n]*)\n", grep.stdout):  # a path may hold a newline
        if os.fsdecode(name) not in aside:
            hits.append((os.fsdecode(name), number.decode(), text.decode(errors="replace")))

    def provides(name, symbol):
        """Whether the file a symbol left still gives it to its importers under that name: a Python module that
        imports it or binds the name at the top level, a TypeScript one that exports it. A TypeScript import alone
        exports nothing, `sym as other` gives out another name, and a mention in a string or a call is none of that.
        A Rust one gives out what it names in a `pub use`. A star of either gives out what the module it names defines."""
        path = root / name
        if not path.is_file():
            return False
        code = "\n".join("" if comment_only(name, line) else line
                         for line in path.read_text(encoding="utf-8", errors="replace").split("\n"))
        sym = re.escape(symbol)
        homes = {n for n, _, text in hits if n != name and symbol in defined_symbols(n, text)}

        def star(statement):
            return any(imports_symbol(name, statement, symbol, home, True) for home in homes)
        # Only an unindented line is module level: an import in a function body or an export in a `declare module`
        # block gives the module nothing.
        if is_python(name):
            return (any(star(m[0]) if m[2].strip() == "*" else gives(m[2], symbol)
                        for m in PY_FROM.finditer(code) if m[0][0] not in " \t")
                    or re.search(r"^%s[ \t]*(?::[^=\n]*)?=" % sym, code, re.M | re.ASCII) is not None)
        if name.endswith(".rs"):
            return any(path and (path[-1].split()[-1:] == [symbol] or path[-1] == "*" and star("use %s;" % "::".join(path)))
                       for tree in re.findall(r"^pub(?:\([^)]*\))?\s+use\s+([^;]*);", code, re.M) for path in use_paths(tree))
        return (any(gives(clause, symbol) for clause in re.findall(r"^export\s*(?:type\s*)?\{([^}]*)\}", code, re.M | re.ASCII))
                or any(star("import { %s } from '%s'" % (symbol, module)) for module in re.findall(
                    r"^export\s*(?:type\s*)?\*\s*from\s*['\"]([^'\"]*)", code, re.M)))

    by_symbol, elsewhere, redefined = {}, set(), {}
    for symbol, origin in ((symbol, origin) for symbol, names in removed.items() for origin in names):
        # The module still gives the name out (an alias, a re-export): its importers are not broken.
        if provides(origin, symbol):
            continue
        found = [hit for hit in hits if mentions(hit[2], symbol)]
        # Still defined somewhere (`def main` in another script, a second `export const config`, the file it moved
        # to): a caller may bind to that one, and a grep cannot tell a broken reference from a working one. What it
        # can tell is an import that names the module the symbol left, and that one is broken. Each module the symbol
        # left is asked for itself.
        if symbol in moved or any(symbol in defined_symbols(name, text) for name, _, text in found):
            elsewhere.add((symbol, origin))
            redefined[symbol] = {posixpath.dirname(n) for n, _, t in found if n.endswith(".go") and not n.endswith("_test.go")
                                 and symbol in defined_symbols(n, t)}  # a test file is outside the package's build
        if found:
            by_symbol[symbol, origin] = found
    total = sum(map(len, by_symbol.values()))
    if total > MAX_REFERENCE_HITS:
        return ["%d references to removed public symbols (%s) are more than the %d this check reads; check the callers "
                "by hand, then declare each symbol with `--declare=removed:<symbol>` on the BOARD ready command (the board "
                "tool's `declares`: [\"removed:<symbol>\"])"
                % (total, ", ".join(dict.fromkeys(symbol for symbol, _ in by_symbol)), MAX_REFERENCE_HITS)]
    issues, sources, named = [], {}, set()
    for (symbol, origin), found in by_symbol.items():
        for name, number, text in found:
            if comment_only(name, text) or (name, symbol) in named:
                continue
            if name not in sources:
                sources[name] = (root / name).read_text(encoding="utf-8", errors="replace")
            package = None
            if origin.endswith(".go"):  # Go's qualifier is the package clause of the file the symbol left
                package = next((m[1] for line in source("old", origin) or () if (m := re.match(r"package\s+(\w+)", line))), None)
            if imports_symbol(name, sources[name], symbol, origin, (symbol, origin) in elsewhere, package,
                              redefined.get(symbol, ())):
                named.add((name, symbol))
                issues.append('%s:%s still refers to "%s", which the candidate removes from %s: update or remove this caller, '
                              "or declare it with `--declare=removed:%s` on the BOARD ready command (the board tool's `declares`) if the reference "
                              "is to another %s"
                              % (shown(name), number, symbol, shown(origin), symbol, symbol))
    return issues


def hygiene_issues(root, base, commit, reports, skip, removed=None, paths_out=None, prefix=""):
    """What is wrong with the shape of the candidate's change against BASE, one line for each defect: a file rewritten
    whole, a trailing newline lost, formatting mixed with real changes, a removed public symbol something still
    imports. COMMIT is the candidate's, or None when the candidate is the checkout's own files. REPORTS are the READY
    posts and the coordinator's allowances, which declare a case as meant (see `declared`). SKIP is what `not_source`
    returns. PREFIX leads each path of ROOT as a member names it, for a repository the project folder holds (`app/`)."""
    revisions = [base, commit] if commit else [base]
    excluded = [":(top,literal,exclude)" + os.fsdecode(b"/".join(path)) for path in skip]

    def stat(*flags):
        fields = git(root, "diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--numstat", "-z", *flags, *revisions,
                     "--", ":/", *excluded).split(b"\0")
        counts = {}
        for field in fields:
            added, deleted, name = (field.split(b"\t", 2) + [b"", b""])[:3]
            if added.isdigit() and deleted.isdigit():  # a binary file has "-" for both
                counts[os.fsdecode(name)] = (int(added), int(deleted))
        return counts

    def before(name):
        return git(root, "cat-file", "-p", f"{base}:{name}", optional=True)

    def after(name):
        if commit:
            return git(root, "cat-file", "-p", f"{commit}:{name}", optional=True)
        path = root / name
        return path.read_bytes() if path.is_file() and not path.is_symlink() else None

    changed, unspaced = stat(), stat("-w")
    new = {os.fsdecode(name) for name in git(root, "diff", "--no-renames", "--name-only", "--diff-filter=A", "-z", *revisions,
                                             "--", ":/", *excluded).split(b"\0") if name}
    if not commit:  # the checkout's own files: an untracked one is a new file no diff shows
        new |= {os.fsdecode(name) for name in new_sources(root, skip)}
    # Whitespace only: the file has a change, and it disappears under -w.
    blank = {name for name, (added, deleted) in changed.items() if added + deleted and not sum(unspaced.get(name, (0, 0)))}
    allowed, issues, paths = declared(*reports), [], set(changed) | new
    if paths_out is not None:
        paths_out.update(prefix + path for path in paths)
    rewritten, unended, respaced = ({path for path in paths if prefix + path in allowed[kind]}
                                    for kind in ("REWRITE", "NEWLINE", "REFORMAT"))
    for name, (_, deleted) in sorted(changed.items()):
        if name in new:
            continue
        old, now = before(name), after(name)
        if old is None or now is None:  # a file deleted, or moved (a rename is a deletion here), is no rewrite
            continue
        lines = old.count(b"\n") + (not old.endswith(b"\n")) if old else 0
        if (name not in blank and deleted and lines >= REWRITE_MIN_LINES and deleted / lines > REWRITE_MAX_DELETED_RATIO
                and name not in rewritten):
            issues.append("%s lost %d of its %d lines (%d%%): that is a rewrite. Restore the file and make only the intended "
                          "change with targeted edits, or declare it with `--declare=rewrite:%s` on the BOARD ready command (the board tool's `declares`) if the task is "
                          "to rewrite it"
                          % (prefix + name, deleted, lines, round(100 * deleted / lines), prefix + name))
        if (old.endswith(b"\n") and now and b"\0" not in now and not now.endswith(b"\n")
                and name not in unended):
            issues.append("%s lost the newline at its end: put it back, or declare it with `--declare=newline:%s` on the BOARD ready command (the board "
                          "tool's `declares`) if the file is meant to end without one" % (prefix + name, prefix + name))
    reformatted = sorted(name for name in blank if not INDENT_SENSITIVE.search(name) and not GENERATED.search(name)
                         and name not in respaced)
    real = sorted({name for name in changed if name not in blank or INDENT_SENSITIVE.search(name)} | new)
    if reformatted and real:
        issues.append("%s changed in whitespace only, beside real changes (%s): revert the formatting there, or declare "
                      "each with `--declare=reformat:<path>` on the BOARD ready command (the board tool's `declares`) if it is meant"
                      % (", ".join(prefix + name for name in reformatted),
                         ", ".join(prefix + name for name in real[:5]) + (" and more" if len(real) > 5 else "")))
    where = "in %s: " % prefix.rstrip("/") if prefix else ""
    return issues + [where + issue for issue in caller_issues(root, revisions, excluded, allowed["REMOVED"], removed)]


def deleted_tests(root, base, commit, skip):
    """The test files COMMIT, or the checkout's own files when it is None, no longer has of BASE's, sorted. A renamed
    one is among them, as every guard here reads a rename. SKIP is what `not_source` returns."""
    excluded = [":(top,literal,exclude)" + os.fsdecode(b"/".join(path)) for path in skip]
    names = git(root, "diff", "--no-renames", "--no-ext-diff", "--name-only", "--diff-filter=D", "-z", base,
                *([commit] if commit else []), "--", ":/", *excluded) or b""
    return sorted(name for name in map(os.fsdecode, names.split(b"\0")) if TEST_FILE.search(name))


def deletion_issues(deleted, project, members, reports, allowed):
    """A line for each of DELETED, test files by their path from the repository's root, that nobody declared: to the
    worker of REPORTS, {name: its READY}, whose `paths=` hold it, by its own READY alone, or, where nobody claims it, by
    any of them. ALLOWED is the coordinator's word."""
    prefix = os.fsdecode((git(project, "rev-parse", "--show-prefix", optional=True) or b"").rstrip(b"\n"))
    allowed, issues = declared({"declares": list(allowed)})["DELETED"], []
    for name in deleted:
        path = name[len(prefix):] if name.startswith(prefix) else name  # claims are named from the project folder
        owners = [owner for owner in reports if own_claim(members.get(owner, {}), path)]
        if name in allowed | declared(*(reports[owner] for owner in owners or reports))["DELETED"]:
            continue
        issues.append("%s%s is a test file the candidate deletes (a renamed one counts): put it back, or declare it with "
                      "`--declare=deleted:%s` on the BOARD ready command (the board tool's `declares`) if it is meant"
                      % ("".join("@%s " % owner for owner in owners), name, name))
    return issues


def allowances(given):
    """`--allow` values as declaration lines, KIND: target. The coordinator's own word on a case it has checked: the
    name matching of the caller check resolves no module path, so it can name a caller that imports another symbol
    of that name, and nobody should have to wake a worker to say so."""
    lines = []
    for value in given or ():
        kind, _, target = value.partition(":")
        if (kind.upper() not in {"REWRITE", "REFORMAT", "REMOVED", "NEWLINE", "DELETED"} or not target.strip() or "\n" in target
                or (kind.upper() == "REMOVED" and any(c.isspace() for c in target.strip()))):
            raise ValueError("--allow takes rewrite:<path>, reformat:<path>, newline:<path>, deleted:<path> or removed:<symbol>")
        lines.append("%s: %s" % (kind.upper(), target.strip()))
    return list(dict.fromkeys(lines))


def check_hygiene(run, project, homes, commit, recorded, allowed=()):
    """Raise when the candidate's change has a hygiene defect that neither its workers declared in their READY reports
    nor the coordinator allowed (ALLOWED, what `allowances` returns). PROJECT is the project folder, which RUN need not lie
    in: `.swarm` may be a link. HOMES is (root, the commit its change is read
    against, what the fingerprint leaves out, what leads its paths) of each repository the candidate lies in: more than one only where COMMIT is None."""
    root, base = homes[0][:2]
    state, posts = read_board(run)
    reports = {seq for seq, _ in recorded.values()}
    if commit:
        # A partial candidate holds the commits of the workers its members built on, and their changes come with the
        # declarations made for them: a ready worker's whose commit the candidate holds and its base does not.
        reports |= {post["seq"] for name, post in readiness(state["members"], posts).items()
                    if name not in recorded and post.get("revision")
                    and git(root, "merge-base", "--is-ancestor", post["revision"], commit, optional=True) is not None
                    and git(root, "merge-base", "--is-ancestor", post["revision"], base, optional=True) is None}
    sources = [*(post for post in posts if post["seq"] in reports), {"declares": list(allowed)}]
    removed, paths = {}, set()
    issues = [issue for home, since, skip, prefix in homes
              for issue in hygiene_issues(home, since, commit, sources, skip, removed, paths, prefix)]
    deleted = [prefix + name for home, since, skip, prefix in homes for name in deleted_tests(home, since, commit, skip)]
    paths.update(deleted)  # a binary one is in no line count
    issues += deletion_issues(deleted, project, state["members"], {
        post.get("subject", post["agent"]): post for post in posts if post["seq"] in reports}, allowed)
    # An allowance waives what it names exactly: one naming nothing the candidate changed would waive nothing, silently.
    for line in allowed:
        kind, _, target = line.partition(": ")
        target = target[2:] if target.startswith("./") else target
        if target not in (removed if kind == "REMOVED" else paths):
            raise ValueError("--allow %s:%s names nothing the candidate %s: the target must be exactly one %s, with nothing "
                             "after it (no reason, no quotes)" % (kind.lower(), target, "removes" if kind == "REMOVED" else "changes",
                                                                  "removed symbol" if kind == "REMOVED" else "changed path"))
    if issues:
        raise ValueError("the candidate is not ready for a verifier:\n- %s\nSend each to its worker; a new READY and a new "
                         "`prepare` follow the fix. One you have checked yourself, such as a caller a passing type check "
                         "clears, you can allow on `prepare` with --allow rewrite:<path>, reformat:<path>, "
                         "newline:<path>, deleted:<path> or removed:<symbol>: the candidate records it and the verifier reports it" % "\n- ".join(issues))


def check_current(run, candidate, *, allow_closed=False):
    """Raise unless a passing candidate still describes the reports and the sources it ran on: the one question the
    verdict route (`stale_pass`), acceptance and `test`'s renewal all ask of a pass."""
    if not candidate.get("accepted"):
        check_inputs(run, candidate)
        if not exact_holds(candidate):
            raise ValueError("the candidate's checkout changed since it was prepared (a submodule filled in or emptied?); "
                             "prepare and test a new candidate")
        return None
    # Accepted: its checkout may be gone, and the project itself now holds what was tested.
    project = Path(candidate["project"])
    recorded = inputs(run, candidate["mode"], subset_of(candidate), allow_closed=allow_closed, among=candidate.get("members"))
    check_checks_field(run, candidate, recorded)
    if candidate["inputs"] != recorded:
        raise ValueError("worker readiness changed after acceptance")
    if candidate["mode"] == "isolated" and git(project, "rev-parse", "HEAD").decode().strip() != candidate["commit"]:
        raise ValueError("the project moved off the accepted commit")
    # No link is left to skip: the project holds what was tested, and no checkout of it still has them.
    if source_digest(project, pointers=candidate["mode"] == "isolated") != candidate["digest"]:
        landed_files_stand(candidate)
    if symlink_digest_changed(candidate):
        raise ValueError("symlinked dependencies changed after acceptance")


def landed_files_stand(candidate):
    """Refuse unless a shared candidate whose own commit is HEAD still describes what it tested: the retry of an
    `accept` or a `commit` after the landing, which moved HEAD past the commit the candidate was prepared on. The
    fingerprint holds HEAD, so the as-of-commit digest is the one that answers for a landed candidate."""
    landed, project = candidate.get("landed"), Path(candidate["project"])
    held = candidate.get("landed_in")
    if candidate["mode"] == "shared" and isinstance(held, dict) and held:
        # One commit a repository the project holds: each is read as of the commit its own was made on.
        if (all((git(project / folder, "rev-parse", "HEAD", optional=True) or b"").decode().strip() == made["commit"]
                for folder, made in held.items())
                and source_digest(project, heads={folder: (made["base"] + "\n").encode() if made["base"] else b"unborn"
                                                  for folder, made in held.items()}) == candidate["digest"]):
            return
        raise ValueError("source files changed after acceptance")
    before = git(project, "rev-parse", "--verify", "-q", landed + "^", optional=True) if landed else None
    if (candidate["mode"] == "shared" and landed and git(project, "rev-parse", "HEAD").decode().strip() == landed
            and source_digest(project, head=before or b"unborn") == candidate["digest"]):
        return
    raise ValueError("source files changed after acceptance")


def plan_arguments(plan: "list[str]") -> "tuple[dict[str, list[str]], set[str]]":
    """({option: its values}, the other flags) of PLAN, the `prepare` arguments `--when-ready` recorded."""
    given: "dict[str, list[str]]" = {key: [] for key in ("--check", "--quick-check", "--final-check", "--base", "--allow", "--symlink",
                                                       "--revert-probe")}
    flags, rest = set(), list(plan[1:])
    while rest:
        key, equals, value = rest.pop(0).partition("=")
        if key in given:
            given[key].append(value if equals else rest.pop(0) if rest else "")
        else:
            flags.add(key)
    return given, flags


Tiers = Tuple[Tuple[List[str], List[str]], Tuple[List[str], List[str]]]  # (commands, classes) of every candidate's checks, and of the final ones


def plan_checks(given: "dict[str, list[str]]") -> Tiers:
    """The checks of a plan's options GIVEN (`plan_arguments`), by tier. ValueError when they cannot be read."""
    commands, classes = planned_checks(given["--quick-check"], given["--check"])
    return (commands, classes), final_tier(commands, given["--final-check"])


def checks_of(candidate: "dict[str, Any]") -> Tiers:
    """The checks CANDIDATE was prepared with, by tier, as `plan_checks` gives a plan's."""
    return (candidate.get("checks") or [], candidate.get("classes") or []), finals_of(candidate)


def off_plan(plan: "list[str] | None", checks: Tiers) -> bool:
    """Whether PLAN, when there is one, asks for other checks than CHECKS."""
    if plan is None:
        return False
    try:
        return plan_checks(plan_arguments(plan)[0]) != checks
    except ValueError:  # a plan whose checks cannot be read asks for no known ones
        return True


def refuse_off_plan(run: Path, checks: Tiers) -> None:
    """Refuse a `prepare` by hand of CHECKS while the run's recorded plan asks for others: the next READY would prepare
    the plan's candidate and replace this one, its checks run for nothing."""
    if not off_plan(planned(str(run)), checks):
        return
    raise ValueError("these checks differ from the plan this run has recorded, and the next READY would prepare the plan's "
                     "candidate in place of this one. Run the same command with --when-ready: that records these checks as "
                     "the plan and prepares the candidate as soon as the team is ready")


def probe_command(candidate: "dict[str, Any]") -> "str | None":
    """The --revert-probe command CANDIDATE was prepared with, if any."""
    return (candidate.get("revert_probe") or {}).get("command")


def same_plan(plan, candidate):
    """Whether PLAN, the `prepare` arguments `--when-ready` recorded, asks for the candidate CANDIDATE was prepared as."""
    given, flags = plan_arguments(plan)
    try:
        checks = plan_checks(given)
        symlinks = validate_symlinks(Path(candidate["project"]), given["--symlink"]) if given["--symlink"] else []
    except ValueError:
        return False
    return (plan[0] == candidate.get("mode") and checks == checks_of(candidate)
            and ("--no-checks" in flags) == bool(candidate.get("no_checks"))
            and (given["--base"] or [None])[-1] == candidate.get("onto")
            and list(allowances(given["--allow"] or None)) == list(candidate.get("allowed") or [])
            and list(symlinks) == list(candidate.get("symlinks") or [])
            and ("--baseline-diff" in flags) == bool(candidate.get("baseline"))
            and (given["--revert-probe"] or [None])[-1] == probe_command(candidate))


def stands(run, candidate):
    """Whether an accepted candidate still describes the reports and the files: as it was accepted, or as its own commit
    landed them. `check_current` holds both readings in one branch, so a retry of `accept` or of `commit` and this
    question cannot answer differently."""
    try:
        check_current(run, candidate, allow_closed=True)
        return True
    except ValueError:
        return False


def is_active_verifier(run, verifier):
    """Whether VERIFIER is a verifier still on the roster: the test `test` and `accept` ask about the verifier about to
    act. A pass already given goes by `pass_holds`, which keeps it once its verifier was active when it gave it."""
    member = load_state(run)["members"].get(verifier.lstrip("@").lower(), {})
    return member.get("role") == "verifier" and not member.get("killed")


def pass_record(state, verifier):
    """What a candidate records of the pass VERIFIER gives it on roster STATE: itself, that it was active then, which keeps
    the pass once it leaves (`pass_holds`), and every verifier at work then with the goals it had, which the one pass settles: one
    with no agent yet has looked at nothing, and a goal given later was not reviewed."""
    return {"verified_by": verifier, "verifier_active": True, "verifiers": {
        name: member.get("goals") or "" for name, member in sorted(state["members"].items())
        if member.get("role") == "verifier" and member.get("id") and not member.get("killed")}}


def pass_holds(candidate):
    """Whether CANDIDATE's recorded pass still stands: `verifier_active`, written with the pass, says the verifier was
    on the roster when it gave the verdict, and a retirement after it voids nothing. The field is a presence flag — both
    writers check the roster under the lock and then write it, so it is never written False. A pass the board keeps over
    a change of documents (`board.commands.keep_pass`) takes the flag from the candidate that held it."""
    return bool(candidate.get("verified_by") and candidate.get("verifier_active"))


def exact_holds(candidate):
    """Whether CANDIDATE's checkout still holds what its record was written from: `accept` re-reads it, so a pass
    carried over files that changed under it (a submodule filled in or emptied) would be refused there."""
    exact = candidate.get("exact")
    if exact is None:
        return True
    return source_digest(Path(candidate["path"]), skip_untracked=candidate.get("symlinks") or (),
                         link_from=candidate.get("project")) == exact


def pass_claims(run, candidate, verifier):
    """How VERIFIER may file CANDIDATE's preserved pass as its own — "own", "heir" (it took the giver's place) or
    "orphan" (the giver left with nobody to take its place) — or "" when it may not. A verifier replaced between its
    test and its verdict would otherwise leave a pass nobody can post: the next one is told nothing needs running, and
    `accept` wants that verdict post."""
    if not pass_holds(candidate):
        return ""
    by, who = candidate.get("verified_by"), verifier.lstrip("@").lower()  # `pass_holds` answered "" without one
    if by.lstrip("@").lower() == who:
        return "own"
    if pass_filed(run, candidate):  # a verdict acceptance would still take filed it: nothing left to post
        return ""
    heir = successor(by.lstrip("@").lower(), load_state(run)["members"])
    if heir == who:
        return "heir"
    # Its verifier left the roster and so did whoever took its place: neither can post the verdict acceptance asks
    # for, so another verifier on the roster renews the pass by running the checks itself.
    if not is_active_verifier(run, by) and not is_active_verifier(run, heir):
        return "orphan"
    return ""


def pass_filed(run, candidate):
    """Whether a verdict acceptance would still take has filed CANDIDATE's recorded pass: `accept` reads only verdicts
    past the newest input and the newest rejection, so an obsolete pass is no reason to keep the result from the
    verifier that renews it."""
    by = candidate.get("verified_by")
    _, posts = load(run, repair=False)
    cutoff = verdict_cutoff(posts, candidate)
    return any(p["seq"] > cutoff and files_pass(p, by, candidate) for p in posts)


# What the board's post of a kept pass and the candidate it is for both name of the verdict kept.
KEPT_VERDICT = ("candidate", "post", "by")


def files_pass(post, verifier, candidate):
    """Whether POST is VERIFIER's verdict filing CANDIDATE's pass, as `accept` reads one: its single matcher, so a pass
    the successor may claim is never one acceptance already has, and the other way round. A verdict action records the
    candidate and its commit or digest. So does the board's own post of a pass kept from the candidate this one replaced
    (`keeps_pass`): it files VERIFIER's pass where the candidate's record names the same verdict, both of them the
    engine's alone to write."""
    identifier = candidate.get("candidate")
    digest = candidate.get("commit") or candidate.get("digest")
    if (post.get("candidate"), post.get("digest")) != (identifier, digest):
        return False
    if keeps_pass(post):
        kept, recorded = post["carried"], candidate.get("carried")
        return (post.get("agent") == COORDINATOR and kept.get("by") == verifier and isinstance(recorded, dict)
                and all(kept.get(key) == recorded.get(key) for key in KEPT_VERDICT))
    return post.get("agent") == verifier and verdict_word(post) == "VERIFIED"


def filed_pass(posts, candidate, policy):
    """The post acceptance would take as CANDIDATE's pass under POLICY, or None: one that files it past the cutoff, with
    every new test confirmed where the run asks for that."""
    by, cutoff = candidate.get("verified_by"), verdict_cutoff(posts, candidate)
    return next((post for post in posts
                 if post["seq"] > cutoff and files_pass(post, by, candidate) and is_guarded(post, policy)), None)


def pass_to_keep(run, previous, candidate, changed):
    """What CANDIDATE records of the pass it keeps from the PREVIOUS one it replaces (`carried`: that candidate, the post
    that files its pass, who gave it and for which verifiers), or None. Kept only over a change of documents alone: CHANGED
    is every path that differs, a removed one too and both names of a moved one. Only between two candidates prepared
    alike and linked to the same dependencies (`symlink_digest`: what a linked folder holds is no path that differs, and
    the verifier reviewed the code against it), and only a pass acceptance would have taken: on the board, its checks
    green, nobody's own still owed. Never
    from an accepted candidate, whose pass its commit used up, nor from a partial one. The checks of CANDIDATE still run,
    and the board records the pass once they are green (`board.commands.kept_verdict`): so only where they run detached,
    since no verifier runs them here."""
    if (not changed or not all(map(is_document, changed)) or previous.get("accepted") or previous.get("partial")
            or not (candidate.get("detached") and candidate["checks"]) or not same_settings(previous, candidate)
            or previous.get("symlink_digest") != candidate.get("symlink_digest") or not pass_holds(previous)):
        return None
    check = first_check(previous)
    if isinstance(check, dict) and (check.get("state") != "green" or check.get("digest") != previous.get("digest")):
        return None
    state, posts = load(run, repair=False)
    policy = policy_of(state)
    if policy["each_verifier"] == "on":  # each verifier's pass is its own there: none is kept in another's name
        return None
    post = filed_pass(posts, previous, policy)
    if post is None:
        return None
    return {"candidate": previous["candidate"], "post": post["seq"], "by": previous["verified_by"],
            "verifiers": previous.get("verifiers")}


def is_guarded(post, policy):
    """Whether the pass POST files may land under POLICY: any pass, or under require_guarded=on only one whose
    `unguarded` is []. The verdict is refused so when it is posted; this holds one posted before the key was turned on."""
    return policy.get("require_guarded") != "on" or post.get("unguarded") == []


def goals_reviewed(post, candidate):
    """The goals its verifier had when it gave the pass POST files (`reviewed`), or, of one posted before that field, when
    the checks passed. Never what the roster says now: a goal given since was not reviewed."""
    kept, named = post.get("reviewed"), candidate.get("verifiers")
    if isinstance(kept, list):
        return {goal for goal in kept if isinstance(goal, str)}
    return set(tied({"goals": named.get(post["agent"])})) if isinstance(named, dict) else set()


def own_passes(members, posts, candidate, policy):
    """{who gave a pass of CANDIDATE that acceptance would take, each as whoever holds its place now: the goals those
    passes reviewed}. A successor with a goal none of them did has a review of its own to make."""
    cutoff, own, givers = verdict_cutoff(posts, candidate), {}, set()
    for post in posts:
        giver = post["agent"]
        if post["seq"] > cutoff and files_pass(post, giver, candidate) and is_guarded(post, policy):
            givers.add(giver)
            own.setdefault(successor(giver, members), set()).update(goals_reviewed(post, candidate))
    return {holder: goals for holder, goals in own.items()
            if holder in givers or set(tied(members.get(holder) or {})) <= goals}


def owed_passes(members, posts, candidate, policy):
    """The verifiers whose own pass of CANDIDATE is still missing under each_verifier=on, sorted: each at work now, and
    whoever took the place of one that was when the first pass was given. Nobody with the key off, nor for a partial
    or an accepted candidate. One retired with nobody in its place owes nothing, or the run could never go on."""
    if policy.get("each_verifier") != "on" or candidate.get("partial") or candidate.get("accepted"):
        return []
    owing = {name for name, member in members.items() if member.get("id")}
    owing |= {successor(name, members) for name in candidate.get("verifiers") or ()}
    owing.difference_update(own_passes(members, posts, candidate, policy))
    return sorted(name for name in owing if name in members and members[name].get("role") == "verifier"
                  and not members[name].get("killed"))


def owed_note(owed):
    """What is said of a candidate that waits for the OWED verifiers."""
    return "%s own pass is still owed (each_verifier=on)" % " and ".join("@%s's" % name for name in owed)


def joins_pass(run, candidate, verifier):
    """Whether VERIFIER adds a pass of its own beside the one CANDIDATE records, under each_verifier=on: the checks ran
    for the first, so only the review is its own. One it holds the place of is claimed instead (`pass_claims`)."""
    return (policy_of(load_state(run))["each_verifier"] == "on" and not candidate.get("partial") and pass_holds(candidate)
            and is_active_verifier(run, verifier) and not pass_claims(run, candidate, verifier))


def input_seq(value):
    """The sequence of one recorded input, `[seq, revision]` as `prepare` writes it."""
    return value[0] if isinstance(value, (list, tuple)) and value and isinstance(value[0], int) else 0


def verdict_cutoff(posts, candidate):
    """The sequence a verdict on CANDIDATE must be past for acceptance to read it: the newest of its inputs and the
    newest rejection of it (a verdict naming another candidate counts only when it replaced this one). The inputs are
    `{file: [seq, revision]}` pairs, so each one's own sequence decides; a pair read as no input at all would let an
    accept through before the READY that asked for it."""
    latest_input = max([input_seq(value) for value in candidate.get("inputs", {}).values()] or [0])
    latest_rejection = max(
        (
            p["seq"]
            for p in posts
            if verdict_word(p) in {"NOT PASSED", "NOT VERIFIED"}
            and p.get("candidate") in (None, candidate.get("candidate"))  # a late verdict on a candidate this one replaced
        ),
        default=0,
    )
    return max(latest_input, latest_rejection)


def passing_verifier(run, candidate):
    """CANDIDATE's verifier once its recorded pass stands, or the reason `accept` takes none of it."""
    by = candidate.get("verified_by")
    if not by:
        raise ValueError("no passing verification for this candidate")
    if not pass_holds(candidate):
        raise ValueError("@%s is not an active verifier of this run (retired, or not a verifier): only an active "
                         "verifier's test or verdict passes a candidate" % by.lstrip("@"))
    return by


def active_verifier(run, verifier):
    if not verifier.lstrip("@"):
        raise ValueError("no passing verification for this candidate")
    if not is_active_verifier(run, verifier):
        raise ValueError("@%s is not an active verifier of this run (retired, or not a verifier): only an active "
                         "verifier's test or verdict passes a candidate" % verifier.lstrip("@"))


def refuse_isolated(project: Path) -> None:
    """Refuse an isolated candidate, and with it a gate, a baseline diff, a --base and a --symlink, in a project folder
    that is no repository: it is built from commits in one."""
    if repository(project) is not None:
        return
    held = held_repositories(project)
    raise ValueError("an isolated candidate is built from commits in one Git repository, and the project folder is none%s. "
                     "Prepare a shared one instead (prepare shared, without --gate, --baseline-diff, --base, --members or "
                     "--symlink), with the writers in the project folder itself%s" % (
                         " and holds several (%s)" % ", ".join(map(shown, held[:5])) if len(held) > 1 else
                         " and holds %s" % shown(held[0]) if held else "",
                         ", or start a run of its own in the one repository the work is in" if held else ""))


def isolated_base(project, onto, recorded):
    """The commit an isolated candidate is built on, the checkout's branch and its top folder, with a note on stderr
    for each member that did not branch from that commit."""
    base = git(project, "rev-parse", "--verify", (onto or "HEAD") + COMMIT_PEEL).decode().strip()
    branch = git(project, "symbolic-ref", "-q", "HEAD", optional=True)
    # A member that branched from somewhere else brings that history into the candidate with it: what is
    # tested is then neither the base nor the member's own branch. Said, not refused: it can be meant.
    astray = [name for name, (_, revision) in recorded.items() if revision
              and git(project, "merge-base", "--is-ancestor", base, revision, optional=True) is None]
    if astray:
        print("note: %s did not branch from the candidate's base %s%s. If the members branched from another "
              "ref, prepare again with --base <that ref>" % (", ".join("@" + name for name in astray), base[:12],
                                                            "" if onto else " (the checkout's HEAD)"), file=sys.stderr)
    root = Path(os.fsdecode(git(project, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()
    return base, branch, root


def merge_members(integration, recorded):
    """Merge each recorded member's commit into the INTEGRATION checkout, in the order recorded."""
    for name, (_, revision) in recorded.items():
        if revision:
            # The merge commit lands on the user's branch at acceptance, so it is made under the
            # repository's own identity and signing settings, never under one of Swarm's.
            try:
                git(integration, "merge", "--no-autostash", "--no-edit", "--no-ff", revision)
            except ValueError as error:
                raise ValueError(f"could not merge @{name}'s commit {revision[:12]}: {error}. If Git asks for an identity "
                                 "or a signing key, configure it for this repository, then prepare again") from None


def check_integration_checkout(integration, run_data):
    """Refuse an INTEGRATION checkout whose files or executable bits differ from its commit after merging."""
    # The fingerprint is of the checkout's files, and later ones are compared with it: they stand for the commit
    # only if these are the commit's. A hook that rewrote one after a merge would pass what never lands.
    unlike = pending_changes(integration, run_data)
    if unlike:
        raise ValueError("the integration checkout differs from its commit after merging, in %s (a post-merge or "
                         "post-checkout hook?), so the checks would read files the commit does not hold. Stop "
                         "the hook from writing tracked or new files, then prepare again"
                         % ", ".join(shown(os.fsdecode(name)) for name in unlike[:5]))
    # With core.filemode=false that status sees no executable bit, and neither does acceptance's merge: a
    # check that needs the bit would pass here on a mode the commit never brings.
    flipped = mode_drift(integration)
    if flipped and keeps_modes(integration):
        raise ValueError("the integration checkout's executable bit differs from the mode its commit records, in %s "
                         "(a post-merge or post-checkout hook, with core.filemode false?), so the checks would read "
                         "a mode the commit does not hold. Record the mode in the worker's commit with `git add "
                         "--chmod`, or stop the hook from changing it, then prepare again"
                         % ", ".join(map(shown, sorted(flipped)[:5])))


def check_withdrawn(run, integration, commit, base, recorded):
    """Refuse a candidate that holds a retired member's commit that had not passed."""
    # Whatever chain it came down: `ready` reads only the members a worker waits for.
    state, posts = read_board(run)
    try:
        held = withdrawn_in(integration, state["members"], state["members"], posts, commit, base)
    except SystemExit as error:
        raise ValueError(str(error)) from None
    if held:
        raise ValueError("the candidate holds @%s's commit %s, which had not passed when @%s was retired; it came in with "
                         "%s. Have that work rebuilt without it, then prepare again" % (
                             held[0], held[1][:12], held[0], ", ".join(
                                 "@" + name for name, (_, revision) in recorded.items() if revision and git(
                                     integration, "merge-base", "--is-ancestor", held[1], revision, optional=True) is not None)
                             or "a member's commit"))


def check_candidate_diff(integration, base, commit, recorded, run_data):
    """Refuse a candidate whose changes from BASE touch Swarm's run data or update a submodule."""
    diff = git(integration, "diff", "--no-renames", ALL_SUBMODULES, "--raw", "-z", base, commit).split(b"\0")
    for meta, name in zip(diff[::2], diff[1::2]):
        # The fingerprint leaves the project's .swarm folder out, so a commit that writes there would be
        # merged into the board's own folder at acceptance without ever having been tested.
        if is_run_data(name, run_data):
            raise ValueError("%s changes %s, which is Swarm's run data and no source. Its commit must leave the "
                             "project's .swarm folder alone" % (
                                 ", ".join("@" + member for member, (_, revision) in recorded.items() if revision
                                           and git(integration, "diff", "--no-renames", "--name-only", "-z", base, revision,
                                                   "--", ":(top,literal)" + os.fsdecode(name), optional=True))
                                 or "a member's commit", shown(name)))
        if b"160000" in meta.lstrip(b":").split()[:2]:
            raise ValueError(f"cannot verify submodule update at {shown(name)} in isolated mode; "
                             "land submodule pointer changes by hand")


def integrate(run, project, integration, base, root, recorded, allowed):
    """Build the INTEGRATION checkout of an isolated candidate on BASE and check it: (its commit, the project folder
    in it)."""
    git(project, "worktree", "add", "--detach", str(integration), base)
    merge_members(integration, recorded)
    commit = git(integration, "rev-parse", "HEAD").decode().strip()
    _, run_data = repository(project)
    check_integration_checkout(integration, run_data)
    check_withdrawn(run, integration, commit, base, recorded)
    check_candidate_diff(integration, base, commit, recorded, run_data)
    work = integration / project.relative_to(root)
    if not work.is_dir():
        raise ValueError("the requested project directory is missing in the candidate")
    check_hygiene(run, project, [(integration, base, [run_data], "")], commit, recorded, allowed)
    return commit, work


def candidate_record(run, identifier, project, work, mode, placed, checks, classes, recorded, entries, subset, baseline,
                     allowed, finals=((), ()), probe=None):
    """The record of a new candidate, its fingerprints taken now; ENTRIES fills with each source entry's. PLACED holds
    its base, onto, commit, branch and integration checkout, and the --symlink names linked into it. FINALS is the
    (commands, classes) of its final checks (`final_tier`)."""
    symlinks = placed["symlinks"]
    base, onto, commit, branch, integration = (placed[key] for key in ("base", "onto", "commit", "branch", "integration"))
    candidate = {
        "candidate": identifier, "project": str(project), "path": str(work),
        "mode": mode, "base": base, "onto": onto, "commit": commit, "checks": checks or [], "no_checks": checks is None,
        "classes": list(classes) if classes is not None else ["integration"] * len(checks or []),
        "branch": os.fsdecode(branch).strip() if branch else None,
        "worktree": str(integration) if integration else None,
        "inputs": recorded,
        "digest": source_digest(work, pointers=mode == "isolated",
                                entries=entries if mode == "shared" else None, skip_untracked=symlinks, link_from=project),
        # Every file as prepared: the digest reads a clean submodule of an isolated checkout as its commit, so one
        # filled in afterwards, with files the landed commit will not bring, would go unseen.
        "exact": source_digest(work, entries=entries, skip_untracked=symlinks, link_from=project) if mode == "isolated" else None,
        "partial": subset is not None, "members": sorted(recorded), "baseline": baseline,
        # The policy it was prepared under: a later `limit detached_checks=` takes effect at the next candidate.
        "detached": detached(load_state(run)),
        **({"symlinks": list(symlinks), "symlink_digest": symlink_digest(symlinks, project)} if symlinks else {}),
    }
    if allowed:  # the record of what the coordinator let through, for the verifier's report and the export
        candidate["allowed"] = list(allowed)
    if finals[0]:
        candidate["final_checks"], candidate["final_classes"] = finals
    if probe is not None:
        candidate["revert_probe"] = {"command": probe}  # `revert_probe` adds what it found
    merged = target_record(run).get("merged")
    if merged and not merged.get("landed") and mode == "shared":
        candidate["merged"] = merged
    return candidate


def work_base(root: Path, start: object) -> str:
    """The commit the run's work in the checkout ROOT is read against: START, where it began or last landed, or where
    HEAD parted from it. HEAD itself for a run that recorded none, or on a branch that has nothing of it."""
    found = git(root, "merge-base", start, "HEAD", optional=True) if isinstance(start, str) and start else None
    return found.decode().strip() if found else "HEAD"


def held_heads(project: Path) -> "dict[str, str]":
    """{folder: its HEAD} of the repositories PROJECT holds, one with no commit yet left out."""
    heads = {folder: git(project / folder, "rev-parse", "--verify", "-q", HEAD_COMMIT, optional=True)
             for folder in held_repositories(project)}
    return {folder: head.decode().strip() for folder, head in heads.items() if head}


def shared_hygiene(run, project, recorded, allowed):
    """Check a shared candidate's files against the commit the run's work starts from (`work_base`), when there is one:
    in a project folder that is no repository, those of each repository it holds against that one's."""
    # Never against HEAD: a member may commit in the shared checkout, and its commit would hide what it did (found in
    # review: a committed deletion of a test file passed). Outside every repository, or in one with no commit yet,
    # there is nothing to compare them with. Scanned after the fingerprint above was
    # taken: an edit made since is one `test` refuses, so no source passes that this scan did not read.
    found = repository(project)
    state, _ = read_board(run)
    if found is not None:
        head = git(found[0], "rev-parse", "--verify", "-q", HEAD_COMMIT, optional=True)
        homes = [(found[0], work_base(found[0], state.get("start")), not_source(found), "")] if head else []
    else:
        starts = state.get("start_in")
        starts = starts if isinstance(starts, dict) else {}
        homes = [(project / folder, work_base(project / folder, starts.get(folder)), held_skip(project / folder), folder + "/")
                 for folder in held_heads(project)]
    if homes:
        check_hygiene(run, project, homes, None, recorded, allowed)


def read_previous(run):
    """The candidate on the table as verification.json holds it; None when there is none to read."""
    try:
        with (run / "verification.json").open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def unchanged_since(project, mode, previous, candidate, commit, recorded):
    """Whether the PREVIOUS candidate holds the same files as CANDIDATE, its checkout still as prepared."""
    if mode == "isolated":
        # Both fingerprints hold the commit, and a merge made again is a new commit of the same files: the
        # tree says whether they are the same, and the checkout the pass was tested in must still be there, as prepared.
        def tree(commit):
            return isinstance(commit, str) and git(project, "rev-parse", "--verify", "-q", commit + "^{tree}", optional=True)

        previous_symlinks = previous.get("symlinks") or () if isinstance(previous, dict) else ()
        return (isinstance(previous, dict) and (tree(previous.get("commit")) or None) == tree(commit)
                and Path(str(previous.get("path"))).is_dir()
                and source_digest(Path(previous["path"]), pointers=True, skip_untracked=previous_symlinks,
                                 link_from=previous.get("project")) == previous.get("digest")
                # Every file, as `test` reads it: a checkout it refuses is no candidate to keep.
                and (previous.get("exact") is None
                     or source_digest(Path(previous["path"]), skip_untracked=previous_symlinks,
                                    link_from=previous.get("project")) == previous["exact"])
                and not symlink_digest_changed(previous)
                # Every writer's commit, one registered since included: equal trees hold no empty commit.
                and all(git(project, "merge-base", "--is-ancestor", revision, previous["commit"], optional=True)
                        is not None for _, revision in recorded.values() if revision))
    return isinstance(previous, dict) and all(previous.get(key) == candidate[key] for key in ("digest", "exact"))


def same_sources(run, previous, entries):
    """Whether an accepted PREVIOUS candidate holds the source entries ENTRIES, as its landing left them.

    Its digest holds the checkout's HEAD, which the landing moved: the files, which are what a candidate is, do not."""
    old = sources_of(run, previous)
    return isinstance(old, dict) and bool(entries) and old == entries


def same_settings(previous, candidate, landed=False):
    """Whether PREVIOUS was prepared as CANDIDATE is: the same mode, project, checks, allowances and links, and, unless
    LANDED, the same base."""
    same = ("mode", "project", "checks", "no_checks", "baseline", "partial")
    if not landed:
        # A landing moves the base the accepted candidate was prepared onto: its files and reports are what stayed.
        same = same + ("base", "onto")
    return (all(previous.get(key) == candidate[key] for key in same)
            and previous.get("classes") == candidate["classes"] and finals_of(previous) == finals_of(candidate)
            and previous.get("allowed", []) == candidate.get("allowed", [])
            and list(previous.get("symlinks") or []) == list(candidate.get("symlinks") or [])
            and probe_command(previous) == probe_command(candidate)
            # A merge that changed no file is a new candidate too, until one that holds it landed.
            and candidate.get("merged") in (None, previous.get("merged")))


def stands_again(previous, candidate, recorded, landed=False):
    """Whether the unchanged PREVIOUS candidate is CANDIDATE again: not accepted, or LANDED and accepted, with the same
    settings and reports."""
    return (isinstance(previous.get("candidate"), str)
            and bool(previous.get("accepted")) == landed
            and same_settings(previous, candidate, landed)
            and isinstance(previous.get("members"), list) and previous.get("inputs") == {
                name: report for name, report in recorded.items() if name in previous["members"]})


def awaits_commit(candidate, project):
    """Whether shared CANDIDATE was accepted in a repository and its commit not made: its work is not in the project."""
    return bool(candidate.get("accepted") and candidate.get("mode") == "shared" and not candidate.get("landed")
                and (repository(project) is not None or candidate.get("lands_in")))


# What two candidates must share for a check's result on one to hold for the other.
SAME_FILES = ("mode", "digest", "exact", "symlink_digest")


def checked_of(candidate: "dict[str, Any]") -> "dict[str, Any]":
    """{"checked": what CANDIDATE's detached checks said of which files} for the record a candidate that replaces it keeps
    (`reused_results`), or {} when they said nothing of them: they never ended, or ended as infrastructure, `dirty` too.
    Those of every candidate only: a final check's result is of the candidate it ran on and is handed to no other."""
    check = first_check(candidate)
    if (not isinstance(check, dict) or check.get("state") not in ("green", "code-failure", "timeout")
            or check.get("digest") != candidate.get("digest")):
        return {}
    return {"checked": {**{key: candidate.get(key) for key in SAME_FILES}, "results": check.get("results") or [],
                        "failed": [one.get("command") for one in check.get("failed_before") or []]}}


def supersede(run, project, mode, previous, candidate, entries):
    """Record on CANDIDATE the PREVIOUS one it replaces: (the comparison of their source entries, {} when unknown).
    The comparison is kept on the record too (`compared`): the post of its detached checks is written from the record."""
    earlier = previous.get("superseded") if isinstance(previous.get("superseded"), list) else []
    if previous.get("accepted") and not awaits_commit(previous, project):  # what was replaced before its commit landed with this one
        earlier = [{key: value for key, value in one.items() if key != "unlanded"} if isinstance(one, dict) else one for one in earlier]
    # With its commit: `prune` removes a checkout left behind only while it is still on the commit made for it.
    # And where its links are: one whose removal here was interrupted is left to `prune`, which reads them from this.
    kept = {key: previous[key] for key in ("worktree", "path", "project", "symlinks") if previous.get(key)}
    candidate["superseded"] = [*earlier, {"candidate": previous["candidate"], "inputs": previous.get("inputs"),
                                          "commit": previous.get("commit"), **kept, **checked_of(previous),
                                          **({"unlanded": True} if awaits_commit(previous, project) else {})}]
    old_entries = sources_of(run, previous)
    if (isinstance(old_entries, dict) and previous.get("mode") == mode
            and previous.get("project") == str(project)):
        changed = sorted(name for name in old_entries.keys() | entries.keys()
                         if old_entries.get(name) != entries.get(name))
        candidate["compared"] = {"previous_candidate": previous["candidate"], "changed_files": changed[:20],
                                 "changed_file_count": len(changed)}
        kept = pass_to_keep(run, previous, candidate, changed)  # from every path: the list above is cut at twenty
        if kept:
            candidate["carried"] = kept
        return candidate["compared"]
    return {}


def unfinished(run, project, candidate):
    """What is left to do before the accepted CANDIDATE may be replaced, or "": its delivery has begun and can still be
    finished, which only the candidate on the table can be. One whose files or reports changed since takes no commit
    any more, and a recovery whose HEAD moved on is refused too: the next candidate delivers what those left."""
    identifier = candidate["candidate"]
    recovery = recovery_file(run, identifier)
    if recovery.is_file():
        record = json.loads(recovery.read_text(encoding="utf-8"))
        found = repository(project / (record.get("within") or ""))
        if found is not None and ref_state(found[0]) in ((record["revision"], record["ref"]), (record["parent"], record["ref"])):
            return "a commit of it may have landed unrecorded. Run `recover-index %s` first" % identifier
    held = candidate.get("landed_in") or {}
    left = [folder for folder in candidate.get("lands_in") or () if folder not in held]
    if held and left and stands(run, candidate):
        return "it has landed in %s and not yet in %s. Finish it first with `commit %s --in=<folder> -m <message>`" % (
            ", ".join(map(shown, held)), ", ".join(map(shown, left)), identifier)
    return ""


def record_candidate(run, identifier, entries, candidate):
    """Write the new candidate's source entries, then the candidate itself."""
    # Apart from the candidate's record, which each verifier attempt rewrites: this never changes. Only the
    # next candidate's comparison reads it, so a failed write costs that comparison, never this candidate.
    try:
        atomic_write(run / SOURCES_FILE, json.dumps({"candidate": identifier, "entries": entries}))
    except OSError as error:
        print(f"note: the next candidate will not list the files it changes: {error}", file=sys.stderr)
    save_candidate(run, candidate)


def settle_candidate(run, project, mode, subset, keep_standing, identifier, candidate, recorded, entries, commit):
    """Under the board lock: keep the candidate on the table or record CANDIDATE. (The previous candidate, the
    standing one or None, the comparison with the one replaced.)"""
    current_inputs = inputs(run, mode, subset)
    check_checks_field(run, candidate, current_inputs)
    if current_inputs != recorded:
        raise ValueError("worker readiness changed; prepare and test a new candidate")
    previous = read_previous(run)
    # A candidate whose files and reports are an accepted one's: the landing put them on the target already, so a
    # second candidate would only re-run the checks it passed.
    landed = isinstance(previous, dict) and bool(previous.get("accepted"))
    # The same files, checks and reports of the same workers as the candidate on the table: a READY that
    # changed nothing it holds (a follow-up worker's, or a second one racing the first) makes no new candidate,
    # so a pass that stands is not thrown away and the verifier is not sent to test the same thing twice.
    unchanged = (same_sources(run, previous, entries) if landed
                 else unchanged_since(project, mode, previous, candidate, commit, recorded))
    standing, comparison = None, {}
    if keep_standing and unchanged and stands_again(previous, candidate, recorded, landed):
        standing = previous
    # The candidates this one replaces, with the reports each held: a verdict on one of them that arrives
    # late is the board's to tell from a verdict on this one.
    elif isinstance(previous, dict) and isinstance(previous.get("candidate"), str):
        owed = unfinished(run, project, previous) if landed else ""
        if owed:
            raise ValueError("candidate %s is still being delivered: %s" % (previous["candidate"], owed))
        comparison = supersede(run, project, mode, previous, candidate, entries)
    if standing is None:
        if subset is None:  # again, as `prepare` asked before the slow steps: a `confirm` may have given a part out since
            refuse_unsettled(*load(run))
        record_candidate(run, identifier, entries, candidate)
    return previous, standing, comparison


def remove_integration(project, integration):
    """Remove the INTEGRATION checkout when there is one."""
    if integration is not None and integration.exists():
        git(project, "worktree", "remove", "--force", str(integration), optional=True)


def drop_stale(run, project, previous):
    """Remove the checkout of the PREVIOUS candidate this one supersedes, unless it holds work of its own."""
    # The candidate this one supersedes leaves its checkout behind. An accepted one is the record of what was
    # tested and stays, and nothing outside this run's folder is ever removed.
    stale = Path(previous.get("worktree") or "") if isinstance(previous, dict) and not previous.get("accepted") else None
    if stale and stale.parent == run and stale.name.startswith("integration-") and stale.exists():
        unlink_candidate(previous)
        if not remove_checkout(project, stale, previous.get("commit")):
            print(f"The checkout of the candidate this one replaces is kept at {stale}: it holds changes, files or commits of its own, "
                  "which removing it would lose", file=sys.stderr)


def link_at(folder: "str | Path", name: object) -> "str | None":
    """Where the --symlink link NAME lies in FOLDER, or None unless NAME is one plain file name there, as
    `validate_symlinks` let it in. The names are read back from a run's records: whatever one holds, nothing outside
    FOLDER is ever looked at or removed for it."""
    if not isinstance(name, str) or name in ("", ".", ".."):
        return None
    base = os.path.basename(name)
    root = os.path.realpath(folder)
    path = os.path.join(root, base)
    return path if base == name and path.startswith(root + os.sep) else None


def swarm_link(folder: "str | Path", name: object, project: "str | Path | None") -> bool:
    """Whether FOLDER/NAME is still the link `apply_symlinks` made from PROJECT: a link the user replaced, or a file or
    folder put in its place, is the checkout's own content."""
    path = link_at(folder, name)
    if path is None or not project:
        return False
    try:
        # Not a path from outside: FOLDER is a checkout the run recorded in its own state file, which only the
        # engine writes, under the board lock; `link_at` keeps NAME to one file name inside it.
        return os.readlink(path) == str(Path(project) / name)  # NOSONAR pythonsecurity:S2083
    except OSError:
        return False


def remove_symlinks(folder: "str | Path", symlinks: "list[str] | tuple[str, ...] | None", project: "str | Path | None") -> None:
    """Take the --symlink links out of FOLDER, a checkout's project folder, so that Git reads the checkout as it made
    it. Only ever a link Swarm made from PROJECT, never what it points to; one that cannot be removed stays, and the
    checkout is then kept as one holding a file of its own."""
    for name in symlinks or ():
        path = link_at(folder, name)
        if path is None or not swarm_link(folder, name, project):
            continue
        try:
            os.unlink(path)
        except OSError as error:
            # Not fatal, and not silent: the checkout is kept for the file it then holds, and this says which and why.
            print(f"The --symlink link {path} could not be removed ({error.strerror or error}): its checkout is kept",
                  file=sys.stderr)


def unlink_candidate(candidate: dict) -> None:
    """`remove_symlinks` in CANDIDATE's own checkout, and only where its folder lies inside its worktree."""
    worktree, folder = candidate.get("worktree"), candidate.get("path")
    if not (candidate.get("symlinks") and worktree and folder):
        return
    root, inside = os.path.realpath(worktree), os.path.realpath(folder)
    if inside == root or inside.startswith(root + os.sep):
        remove_symlinks(inside, candidate["symlinks"], candidate.get("project"))


def plan_symlinks(plan: "list[str] | None") -> "list[str]":
    """The --symlink names of a recorded plan, as `prepare --when-ready` validated them."""
    return plan_arguments(plan or [])[0]["--symlink"]


def validate_symlinks(project: Path, raw_symlinks: "list[str] | tuple[str, ...] | None") -> "tuple[str, ...]":
    """Validate --symlink values: ignored top-level folder names in PROJECT, no '..', never .git or .swarm (in any
    case: a volume that ignores case reads .SWARM as the run data)."""
    seen = []
    for raw in raw_symlinks or ():
        given = raw.strip().rstrip("/")
        name = os.path.basename(given)  # one name, never a path: what is looked at below lies in PROJECT itself
        if not name or name != given or ".." in name or name.lower() in {".", ".git", ".swarm"}:
            raise ValueError(f"--symlink {raw!r} must be a top-level folder name, not .git or .swarm")
        # Not a path from outside: PROJECT is the run's own record of its project, and NAME one file name (above).
        if not (project / name).is_dir():  # NOSONAR pythonsecurity:S6549
            raise ValueError(f"--symlink {name!r} does not exist as a directory in {project}")
        if git(project, "check-ignore", "-q", name, optional=True) is None:
            raise ValueError(f"--symlink {name!r} must be Git-ignored")
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def apply_symlinks(project: Path, work: Path, symlinks: "list[str] | tuple[str, ...]") -> None:
    """Symlink validated ignored top-level folders from PROJECT into isolated checkout WORK."""
    for name in symlinks:
        target = link_at(work, name)
        if target is None:  # read back from a run's records, which may hold a path
            raise ValueError(f"--symlink {name!r} is not one folder name in {work}")
        if git(work, "ls-files", "--", name):
            raise ValueError(f"--symlink {name!r} is tracked in the candidate's commit")
        if os.path.lexists(target):
            raise ValueError(f"--symlink {name!r} already exists in the candidate checkout")
        os.symlink(str(project / name), target)  # NOSONAR pythonsecurity:S2083: `link_at` lets in one folder name only


def refuse_unsettled(state, posts):
    """Raises while a writer's READY leaves a part uncovered that nobody holds, or that is with a member not reported
    since (`unsettled`): worded as an unready team, which the board reads as nothing to prepare yet. Only for a new
    candidate: one prepared before the part was named keeps its pass."""
    held = unsettled(state["members"], posts, readiness(state["members"], posts))
    if held:
        raise ValueError("waiting for READY from %s" % "; ".join(
            "the member that takes what @%s's report #%d left uncovered (%s)" % (name, seq, (
                "settle it: confirm %s %d assign=<n>:<member>, or accept=<n>:<reason> to go ahead without it" % (name, seq)
                if undecided else "given to a member that has not reported since it was briefed on it")) for name, seq, undecided in held))


def prepare(run: Path, project: Path, mode: str, checks: "list[str] | None", onto: "str | None" = None,
            subset: "list[str] | None" = None, baseline: bool = False, allowed: "list[str] | tuple[str, ...]" = (),
            keep_standing: bool = False, classes: "list[str] | None" = None, symlinks: "tuple[str, ...]" = (),
            finals: "tuple[list[str], list[str]]" = ([], []), probe: "str | None" = None) -> None:
    """CHECKS is None for a candidate with nothing a command could test, such as a designer's assets. CLASSES names
    each check's class (integration when not given).
    KEEP_STANDING leaves the candidate on the table in place when this one would be the same thing again.
    ONTO names the commit an isolated candidate is built on when that is not the checkout's own HEAD.
    SUBSET names the workers of a partial candidate, which is tested and never accepted.
    FINALS is the (commands, classes) of its final checks (`final_tier`). PROBE is its --revert-probe command."""
    identifier = uuid.uuid4().hex[:16]
    finish_merge(run, project)
    with board_lock(run):
        recorded = inputs(run, mode, subset)
        if subset is None:
            refuse_unsettled(*load(run))
        if checks is None:
            check_no_checks(run, recorded)
    # After the team's readiness: the board reads a refusal for an unready team as "nothing to prepare yet".
    refuse_probe_output(run, project, mode)
    if mode == "isolated":
        refuse_isolated(project)
    work = project
    integration = None
    base = commit = branch = None
    try:
        if mode == "isolated":
            base, branch, root = isolated_base(project, onto, recorded)
            integration = run / f"integration-{identifier}"
            commit, work = integrate(run, project, integration, base, root, recorded, allowed)
            apply_symlinks(project, work, symlinks)
        entries = {}
        placed = {"base": base, "onto": onto, "commit": commit, "branch": branch, "integration": integration,
                  "symlinks": symlinks}
        candidate = candidate_record(run, identifier, project, work, mode, placed, checks, classes, recorded, entries,
                                     subset, baseline, allowed, finals, probe)
        if mode != "isolated":
            shared_hygiene(run, project, recorded, allowed)
        with board_lock(run, patient=True):
            previous, standing, comparison = settle_candidate(run, project, mode, subset, keep_standing, identifier,
                                                              candidate, recorded, entries, commit)
        if standing is not None:
            remove_integration(project, integration)
            compare_target(run, project, "prepare", standing)
            print(json.dumps({"candidate": standing["candidate"], "path": standing.get("path"), "commit": standing.get("commit"),
                              "digest": standing["digest"], "partial": standing.get("partial", False), "standing": True}))
            return
    except BaseException:  # an interrupt too: a half-built integration worktree is never left behind
        remove_integration(project, integration)
        raise
    drop_stale(run, project, previous)
    if candidate.get("detached") and checks:
        # Seen 2026-12-07: a coordinator prepared a second candidate by hand, took its checks for running, and the run
        # sat idle. The plan's own prepare is followed by the board's queueing, which says so in its turn.
        print("note: no checks run for a candidate until they are queued. One the plan made is queued by the board; for "
              "one prepared by hand, run the board's checks action", file=sys.stderr)
    compare_target(run, project, "prepare", candidate)
    print(json.dumps({"candidate": identifier, "path": str(work), "commit": commit,
                      "digest": candidate["digest"], "partial": candidate["partial"], **comparison}))


SOURCES_FILE = "candidate-sources.json"


def sources_of(run, candidate):
    """The fingerprint of each source entry of CANDIDATE as prepared, for comparing the next one with it; None unknown."""
    try:
        saved = json.loads((run / SOURCES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = None
    if isinstance(saved, dict) and saved.get("candidate") == candidate.get("candidate"):
        return saved.get("entries")
    return candidate.get("source_entries")  # a run prepared before the fingerprints moved out of verification.json


def remove_checkout(project, path, commit=None):
    """Remove the integration checkout at PATH unless that would lose something: a change, a file of its own,
    ignored ones included, which `git worktree remove` deletes unasked, or a commit made there since COMMIT, the
    candidate's own. True once it is gone."""
    held = git(path, "status", "--porcelain", "--ignored", "--untracked-files=all", ALL_SUBMODULES,
               optional=True)
    return (held == b"" and not holds_commits(path, commit)
            and git(project, "worktree", "remove", str(path), optional=True) is not None)


def holds_commits(path, commit=None):
    """Whether the checkout at PATH is on commits that removing it would leave to no ref: any its HEAD reaches that
    no branch, tag or remote does, nor COMMIT, the one Swarm made for it (a candidate's merge has no ref of its own).
    Seen in an audit: a commit made on an integration checkout's detached HEAD left it clean, and it was removed.
    True when Git cannot say."""
    return git(path, "rev-list", "--max-count=1", "HEAD", "--not", "--branches", "--tags", "--remotes",
               *([commit] if commit else []), optional=True) != b""


DEFAULT_CHECK_TIMEOUT = 900
DEFAULT_ATTEMPT_TIMEOUT = 3600
MAX_CHECK_OUTPUT = 16 << 20


class CheckOutputLimit(ValueError):
    pass


def check_output(process, command, timeout, output):
    deadline = None if timeout is None else time.monotonic() + timeout
    remaining_bytes = MAX_CHECK_OUTPUT
    fd = process.stdout.fileno()
    with selectors.DefaultSelector() as events:
        events.register(process.stdout, selectors.EVENT_READ)
        while process.poll() is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(command, timeout)
            if not events.select(0.05 if deadline is None else max(0, min(0.05, deadline - time.monotonic()))):
                continue
            if process.poll() is not None:
                break
            chunk = os.read(fd, 65536)
            if not chunk:
                process.wait(timeout=None if deadline is None else max(0, deadline - time.monotonic()))
                break
            output.write(chunk[:remaining_bytes])
            remaining_bytes -= len(chunk)
            if remaining_bytes < 0:
                raise CheckOutputLimit(f"output exceeded {MAX_CHECK_OUTPUT >> 20} MiB")
    cleanup(process)
    # Pipes can still contain the shell's final output, or be held open by a detached helper.
    os.set_blocking(fd, False)
    while True:
        try:
            chunk = os.read(fd, min(65536, remaining_bytes + 1))  # one byte more shows an overrun
        except BlockingIOError:
            break
        if not chunk:
            break
        output.write(chunk[:remaining_bytes])
        remaining_bytes -= len(chunk)
        if remaining_bytes < 0:
            raise CheckOutputLimit(f"output exceeded {MAX_CHECK_OUTPUT >> 20} MiB")
    return process.returncode


def run_check(command, cwd, timeout, output=None, *, output_dir=None, on_start=None):
    """Run a check in its own process group, streaming combined output to a bounded log when supplied. ON_START is
    called with the process as soon as it runs."""
    def interrupted(number, _frame):
        raise SystemExit(128 + number)

    # The group no longer dies with this process, so a signal sent to it has to reach the cleanup below,
    # and the handlers are in place before the check can start.
    previous = {number: signal.signal(number, interrupted) for number in (signal.SIGTERM, signal.SIGHUP)}
    previous[signal.SIGINT] = signal.getsignal(signal.SIGINT)  # cleanup ignores it; the finally restores it
    process = None
    try:
        env = clean_env()
        if output_dir is not None:
            env["SWARM_VERIFY_OUTPUT_DIR"] = str(output_dir)
        process = subprocess.Popen(["/bin/sh", "-c", command], cwd=cwd, stdin=subprocess.DEVNULL,  # NOSONAR pythonsecurity:S6350: running the check the plan names is what this does
                                   stdout=None if output is None else subprocess.PIPE,
                                   stderr=None if output is None else subprocess.STDOUT,
                                   env=env, start_new_session=True)
        if on_start is not None:
            on_start(process)
        if output is not None:
            return check_output(process, command, timeout, output)
        returncode = process.wait(timeout=timeout)
        cleanup(process)  # what it left in the background ends with it too
        return returncode
    except BaseException:
        if process is not None:
            cleanup(process)
        raise
    finally:
        if process is not None and process.stdout is not None:
            process.stdout.close()
        for number, handler in previous.items():
            signal.signal(number, handler)


def _proc_stat_rows():
    """Read (pid, ppid, pgid, starttime) rows from /proc/<pid>/stat on Linux in one pass."""
    rows = []
    try:
        entries = os.listdir("/proc")
    except OSError:
        return rows
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat", encoding="utf-8", errors="replace") as f:
                data = f.read()
        except OSError:
            continue
        rpar = data.rfind(")")
        if rpar == -1:
            continue
        rest = data[rpar + 2:].split()
        # rest[1]=ppid, rest[2]=pgrp, rest[19]=starttime (fields 4, 5, 22 in proc(5))
        if len(rest) > 19 and rest[1].isdigit() and rest[2].isdigit() and rest[19].isdigit():
            rows.append((int(entry), int(rest[1]), int(rest[2]), rest[19]))
    return rows


def _ps_rows():
    """Read (pid, ppid, pgid, lstart) rows from one `ps` call on macOS/BSD."""
    try:
        listed = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,lstart="], capture_output=True, text=True)
    except OSError:
        return []
    if listed.returncode != 0:
        return []
    rows = []
    for line in listed.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[0].isdigit() and fields[1].isdigit() and fields[2].isdigit():
            ident = " ".join(fields[3:]) if len(fields) >= 4 else None
            rows.append((int(fields[0]), int(fields[1]), int(fields[2]), ident))
    return rows


def _in_session(pid, session):
    try:
        return os.getsid(pid) == session
    except OSError:  # gone since the scan, or not ours to ask about
        return False


def _descendant_snapshot_with_identities(pid):
    """(pids, groups, identities) below PID from a single process-table scan, with what else is in the session PID leads:
    a process forked just after one scan has another parent by the next, once the shell that forked it was ended."""
    rows = _proc_stat_rows() if sys.platform.startswith("linux") else _ps_rows()
    below, grew = {pid} | {child for child, _, _, _ in rows if _in_session(child, pid)}, True
    while grew:
        grew = False
        for child, parent, _, _ in rows:
            if parent in below and child not in below:
                below.add(child)
                grew = True
    pids = {child for child in below if child > 1 and child != os.getpid()}
    # Group 0 is the caller's own to killpg, and group 1 is init's.
    groups = {group for child, _, group, _ in rows if child in below and group > 1} - {os.getpgrp()}
    identities = {child: ident for child, _, _, ident in rows if ident}
    return pids, groups, identities


MAX_CLEANUP_RESCANS = 3


def cleanup(process):
    """Best-effort termination of PROCESS's process group and reachable descendants.

    Snapshots descendants before signaling, sends SIGTERM then SIGKILL to both
    process groups and individual PIDs, and performs a short bounded re-scan
    loop in each phase to catch children spawned right around the snapshot.
    Discovered (pid, start_time) identities are retained across SIGTERM -> SIGKILL
    (excluding PIDs that already exited during SIGTERM, and validated against PID
    reuse) so descendants that escape via setsid() and parent exit are still
    terminated and reported. SIGKILL is never escalated to a PID whose identity
    cannot be established.

    OS-level limitation: processes that have already daemonized (created a new
    session) and been reparented to init/PID 1 before the snapshot
    cannot be discovered via PPID traversal and may outlive cleanup.
    """
    # A second signal must not cut the cleanup short, the snapshot below included: they are ignored until the
    # groups are gone. The caller's finally restores the previous handlers.
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.SIG_IGN)
    first_pids, groups, first_idents = _descendant_snapshot_with_identities(process.pid)
    groups.add(process.pid)
    known = {p: first_idents[p] for p in (first_pids | {process.pid}) if p in first_idents}
    rejected = set()

    def pid_alive(pid):
        if pid == process.pid and process.poll() is not None:
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    def group_gone(group):
        if group == process.pid:
            process.poll()
        try:
            os.killpg(group, 0)
        except (ProcessLookupError, PermissionError):  # macOS answers EPERM for a group of exited processes
            return True
        return False

    def signal_all(target_pids, target_groups, sig):
        for group in target_groups:
            if not group_gone(group):
                try:
                    os.killpg(group, sig)
                except (ProcessLookupError, PermissionError):
                    pass
        for pid in target_pids:
            if pid_alive(pid):
                try:
                    os.kill(pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass

    def wait_gone(deadline, target_pids):
        while (not all(group_gone(g) for g in groups) or any(pid_alive(p) for p in target_pids)) and time.monotonic() < deadline:
            time.sleep(0.02)

    def seed_phase_pids(sig):
        phase_pids, more, all_idents = _descendant_snapshot_with_identities(process.pid)
        groups.update(more)
        if sig == signal.SIGTERM:
            phase_pids.add(process.pid)
            for p in phase_pids:
                if p in all_idents:
                    known[p] = all_idents[p]
            phase_pids.update(p for p, ident in known.items() if all_idents.get(p) == ident)
            return phase_pids
        retained = {p: ident for p, ident in known.items() if all_idents.get(p) == ident}
        rejected.update(p for p in known if p not in retained)
        known.clear()
        known.update(retained)
        for p in phase_pids | {process.pid}:
            if p in all_idents and p not in known and p not in rejected:
                known[p] = all_idents[p]
        return set(known)

    def terminate_phase(sig):
        phase_pids = seed_phase_pids(sig)
        signal_all(phase_pids, groups, sig)
        for _ in range(MAX_CLEANUP_RESCANS):
            fresh_pids, fresh_groups, fresh_idents = _descendant_snapshot_with_identities(process.pid)
            if sig == signal.SIGTERM:
                for p in fresh_pids:
                    if p in fresh_idents:
                        known[p] = fresh_idents[p]
                extra_pids = fresh_pids - phase_pids
            else:
                verified = {p for p in fresh_pids if p in fresh_idents and p not in rejected}
                for p in verified:
                    known.setdefault(p, fresh_idents[p])
                extra_pids = {p for p in verified if known.get(p) == fresh_idents[p]} - phase_pids
            extra_groups = fresh_groups - groups
            if not extra_pids and not extra_groups:
                break
            phase_pids.update(extra_pids)
            groups.update(extra_groups)
            signal_all(extra_pids, extra_groups, sig)
        wait_gone(time.monotonic() + 0.5, phase_pids)
        if sig == signal.SIGTERM:
            for pid in [p for p in known if not pid_alive(p)]:
                known.pop(pid, None)

    for number in (signal.SIGTERM, signal.SIGKILL):
        terminate_phase(number)
    final_pids, _, final_idents = _descendant_snapshot_with_identities(process.pid)
    retained_final = {p for p, ident in known.items() if final_idents.get(p) == ident}
    pids = {p for p in final_pids if p not in rejected and (p not in known or final_idents.get(p) == known[p])} | retained_final
    if process.pid not in rejected and (process.pid not in known or final_idents.get(process.pid) == known.get(process.pid)):
        pids.add(process.pid)

    survivors = sorted(p for p in pids if pid_alive(p))
    if survivors:
        print(f"warning: cleanup could not terminate pid(s): {', '.join(map(str, survivors))}", file=sys.stderr)
    if process.pid in survivors:
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
    else:
        process.wait()


# What the verifier sees of a check's output; the log holds all of it. Everything printed stays in its conversation
# and is read again on every later step. A short pass is shown whole; a longer one only its summary line ("Ran 115
# tests ... OK") and a few before it; a failure enough of a traceback or a compiler error to act on, however long
# its lines are.
WHOLE_LINES, WHOLE_BYTES = 20, 1000
PASS_LINES, PASS_BYTES = 5, 600
FAIL_LINES, FAIL_BYTES = 60, 4000


def lines_in(log):
    count, last = 0, b"\n"
    with log.open("rb") as file:
        while chunk := file.read(1 << 20):  # a long log is counted a piece at a time, never held whole
            count += chunk.count(b"\n")
            last = chunk[-1:]
    return count + (last != b"\n")


def excerpt(log, count, lines, limit):
    """(lines kept, text): the last LINES lines of LOG, which holds COUNT, at most LIMIT bytes. Whole lines are
    kept where any fit; a single longer line is cut on a character boundary."""
    with log.open("rb") as file:
        start = max(0, file.seek(0, os.SEEK_END) - limit)
        file.seek(start)
        tail = file.read()
        window = (tail[:-1] if tail.endswith(b"\n") else tail).split(b"\n") if count else []
    kept = window[-lines:]
    if start and len(kept) == len(window):  # its first line began before the window
        if len(kept) > 1:
            kept = kept[1:]
        else:
            kept[0] = kept[0].lstrip(bytes(range(0x80, 0xC0)))  # no half of a UTF-8 character
    return len(kept), b"\n".join(kept).decode(errors="replace")


def log_name(identifier, number, index):
    return f"{identifier}-attempt{number:02d}-check{index:02d}.log"


def probe_log(logs: Path, identifier: str, number: "int | None") -> Path:
    return logs / f"{identifier}-attempt{number:02d}-revert-probe.log"


def reserve(logs, identifier):
    """The next attempt's number, taken by creating its first log exclusively: two tests that counted the same
    logs at once still never write into one file."""
    number = 1 + max((int(log.name[len(identifier) + 1:].split("-", 1)[0][len("attempt"):])
                      for log in logs.glob(f"{identifier}-attempt*-check*.log")), default=0)
    while True:
        try:
            (logs / log_name(identifier, number, 1)).open("xb").close()
            return number
        except FileExistsError:
            number += 1


# The baseline comparison: a check that fails on the candidate is run again on the candidate's base, and waived only
# when it fails there in the same way. Ported from OpenSwarm's verify/runner.ts (MIT, Copyright (c) 2026 Heewon Oh).
DEPENDENCY_INPUTS = {"package.json", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "Cargo.toml",
                     "Cargo.lock", "go.mod", "go.sum", "requirements.txt", "pyproject.toml", "uv.lock", "poetry.lock",
                     ".npmrc", ".yarnrc.yml", "pip.conf"}  # where packages come from decides which ones arrive
DEPENDENCY_NAMES = re.compile(r"(requirements|constraints)[\w.-]*\.(txt|in)|Pipfile|setup\.(py|cfg)|Gemfile|pom\.xml|"
                              r"build\.gradle(\.kts)?|.*\.lock")
COMPARED_BYTES = 8 << 20  # a log longer than this is not compared, and so not waived: both are read whole
# A line that counts and names nothing: "1 failed, <N> passed in <DURATION>", "Ran 3 tests in <DURATION>", "FAILED
# (failures=1)", a row of progress marks. Two runs that agree only on such lines may have failed in different tests.
COUNTS_ONLY = re.compile(r"[=\-\s]*(?:(?:(?:\d+|<N>) [a-z]+,? ?)+(?:in <DURATION>)?|Ran \d+ tests? in <DURATION>|"
                         r"(?:FAILED|OK)(?: \([\w=, ]*\))?|[.sxXFEP]+)?[=\-\s]*")
# A line that says what failed: a failure word beside a test's id (`a::b`, `(pkg.mod.Case.test)`, `test_x`, `TestX`)
# or a place in a file (`src/a.rs:4`). A banner, a count, `make: *** [test] Error 1` or the path of a log says none
# of that.
# ponytail: a heuristic over free text; read a structured report (JUnit XML) if one tool's failures slip through.
FAILURE_WORD = re.compile(r"\b(?:FAIL(?:ED|URE|S)?|ERROR|[Ee]rror\w*|\w*Exception|panicked|assert\w*|not ok)\b|[✗✕✘×]")
FAILURE_ID = re.compile(r"\w::\w|\(\w+(?:\.\w+)+\)|[\w/-][\w./-]{0,200}\.\w{1,16}:\d+|\b[Tt]est(?:_\w+|[A-Z]\w*)")


def names_failure(line):
    line = line[:4000]  # no test's name is longer, and a line of megabytes is read no further
    return bool(FAILURE_WORD.search(line) and FAILURE_ID.search(line)) and not COUNTS_ONLY.fullmatch(line)


def failure_lines(log, most=3):
    """Return up to MOST (lineno, text) pairs from LOG for lines matching names_failure."""
    hits = []
    with log.open("rb") as f:
        lineno = 0
        while True:
            raw = f.readline(4096)
            if not raw:
                break
            lineno += 1
            if not raw.endswith(b"\n"):
                while True:
                    chunk = f.read(65536)
                    if not chunk or b"\n" in chunk:
                        # Seek back to right after the newline if there's more in chunk
                        if b"\n" in chunk:
                            nl = chunk.index(b"\n")
                            f.seek(-(len(chunk) - nl - 1), os.SEEK_CUR)
                        break
            text = raw.decode(errors="replace").rstrip("\r\n")
            if names_failure(text):
                # The excerpt starts at the line's start, or at the failure word when that lies past the excerpt.
                word = FAILURE_WORD.search(text[:4000])
                start = 0 if word.end() <= 300 else word.start()
                hits.append((lineno, text[start:start + 300]))
                if len(hits) >= most:
                    break
    return hits


# The toolchain could not run: that is no verdict on the change, on either side, so it is never waived.
ENVIRONMENT_FAILURE = [re.compile(pattern, flags) for pattern, flags in (
    (r"ModuleNotFoundError:\s*No module named\b", re.I), (r"ImportError:\s*No module named\b", re.I),
    (r"Cannot find module ['\"]", re.I), (r"Failed to initialize cache at", re.I),
    (r"(?:^|[^A-Za-z]|\x1b\[[0-9;]*m)(?:error|×)(?:\x1b\[[0-9;]*m)*:?(?:\x1b\[[0-9;]*m)*[ \t]+Failed to (?:download|fetch|prepare|sync)\b", re.M),
    (r"Network connectivity is disabled, but the\s+requested data wasn't found in the cache", 0),
    (r"No solution found when resolving dependencies", re.I),
    (r"(?:Network is unreachable|Temporary failure in name resolution|Could not resolve host|nodename nor servname provided)", re.I),
    (r"No virtual environment found", re.I), (r"command not found:? (?:uv|python3?|pytest|ruff|npm|cargo|go)\b", re.I),
    (r"could not find [`']?Cargo\.toml", re.I), (r"failed to (?:load|read) manifest for workspace member", re.I),
    (r"Cargo\.toml.*(?:No such file or directory|os error 2)", re.I),
    # A shell that could not start a program, whatever exit code the command around it then gave.
    (r"^\S+: (?:(?:line )?\d+: )?\S+: (?:command not found|not found|No such file or directory|Permission denied)\s*$", re.M),
    # zsh names the program last: "zsh:1: command not found: x", in a script "run.sh:3: command not found: x".
    (r"^(?:zsh(?::\d+)?: (?:command not found|no such file or directory|permission denied)|\S+:\d+: command not found): ", re.M))]


def normalized_failure(output, roots):
    """A check's OUTPUT with what differs between two runs of one failure taken out: the checkouts' own paths (ROOTS),
    colours, durations, how many tests passed or were skipped, progress lines, and the order in which parallel
    workers finished. What names the failure stays, so a second failure or a changed assertion still differs."""
    def totals(counts):  # `failed` and `error` counts stay
        return re.sub(r"(?<!\d)\d+ (passed|skipped|deselected|xfailed|xpassed|warnings?)", r"<N> \1", counts)

    for root in sorted(filter(None, roots), key=len, reverse=True):  # a nested path before the one that holds it
        output = output.replace(root, "<ROOT>")
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)
    output = re.sub(r"(?<!=)(=+ .*? in )\d+(?:\.\d+)?s( =+)", lambda m: totals(m[1]) + "<DURATION>" + m[2], output)
    output = re.sub(r"^(\d+ [a-z]+(?:, \d+ [a-z]+)* in )\d+(?:\.\d+)?s(?: \(\d+:\d{2}:\d{2}\))?$",
                    lambda m: totals(m[1]) + "<DURATION>", output, flags=re.M)
    output = re.sub(r"^[.sxXFEP]+ *\[ *\d+%\]\n?", "", output, flags=re.M)
    output = re.sub(r"(Ran \d+ tests? in )\d+(?:\.\d+)?s", r"\1<DURATION>", output)
    output = re.sub(r"(finished in )\d+(?:\.\d+)?s", r"\1<DURATION>", output, flags=re.I)
    output = re.sub(r"\[gw\d+\]", "[gw<WORKER>]", output)

    def ordered(text, heading, until, split):
        found = re.search(heading, text, re.M)
        if not found:
            return text
        end = re.search(until, text[found.end():], re.M)
        end = len(text) if end is None else found.end() + end.start()
        return text[:found.end()] + split(text[found.end():end]) + text[end:]

    output = ordered(output, r"^={3,} FAILURES ={3,}\n", r"^={3,} .* ={3,}$",
                     lambda body: "".join(sorted(filter(None, re.split(r"(?=^_{8})", body, flags=re.M)))))
    return ordered(output, r"^={3,} short test summary info ={3,}\n", r"^={3,} .* ={3,}$",
                   lambda body: "".join(line + "\n" for line in sorted(filter(None, body.split("\n")))))


def environment_failure(output):
    return any(pattern.search(output) for pattern in ENVIRONMENT_FAILURE)


BASELINES_FILE = ".baselines.json"


def record_baseline(run, name, add=True):
    """Track baseline worktree directory names created by verification so `board.py prune` cleans only ours."""
    path = Path(run) / BASELINES_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        names = [entry for entry in raw if isinstance(entry, str)] if isinstance(raw, list) else []
    except (OSError, ValueError):
        names = []
    if add:
        if name not in names:
            names.append(name)
    else:
        names = [entry for entry in names if entry != name]
    if names:
        atomic_write(path, json.dumps(sorted(names)) + "\n")
    else:
        try:
            path.unlink()
        except OSError:
            pass


def unjudgeable_verdicts(ran):
    """{index in RAN: (False, why)} of the failed checks whose output cannot be compared with the base's at all."""
    verdicts = {}
    for index, (_, returncode, log) in enumerate(ran):
        if not returncode:
            continue
        if log.stat().st_size > COMPARED_BYTES:
            verdicts[index] = (False, "its output is over %d MB, more than is compared" % (COMPARED_BYTES >> 20))
        # 126 and 127 are the shell's own: the command could not be run, or was not found.
        elif returncode in (126, 127) or environment_failure(log.read_bytes().decode(errors="replace")):
            verdicts[index] = (False, "the check could not run here (a missing module, tool or network), which is no result "
                                      "on either side")
    return verdicts


def changed_names(project, candidate, start=None, from_root=False):
    """The files the candidate changes against its base, sorted. An isolated candidate's commits say them; a shared one
    holds the project's folder, which says them as it differs from its own commit, or given START, from where the run's
    work began (`work_base`), so what a member committed there is among them. Git names a shared one's
    untracked files from the project folder and its tracked ones from the repository's root: FROM_ROOT, all from there."""
    worktree, commit = candidate.get("worktree"), candidate.get("commit")
    if worktree and commit:
        names = git(worktree, "diff", "--no-renames", "--name-only", "-z", candidate["base"], commit).split(b"\0")
    else:
        names = (git(project, "diff", "--no-renames", "--name-only", "-z", candidate.get("base") or work_base(project, start)).split(b"\0")
                 + git(project, "ls-files", "--others", "--exclude-standard", *(("--full-name",) if from_root else ()), "-z").split(b"\0"))
    return sorted({os.fsdecode(name) for name in names if name})


def changed_dependency_inputs(project, candidate):
    """The files the candidate changes against its base that are dependency inputs, sorted."""
    return [name for name in changed_names(project, candidate)
            if os.path.basename(name) in DEPENDENCY_INPUTS or DEPENDENCY_NAMES.fullmatch(os.path.basename(name))]


def base_checkout(project, candidate):
    """(the commit a candidate's failures are measured against, how a checkout of it finds the folder its checks run
    in). An isolated candidate names that commit as its base and its worktree holds the folder; a shared one holds the
    project's folder itself, so the commit is the one that folder stands on."""
    worktree = candidate.get("worktree")
    if candidate.get("base") and worktree:
        return candidate["base"], (lambda checkout: checkout / Path(candidate["path"]).relative_to(worktree))
    found = repository(project)
    if found is None:
        raise ValueError("the project folder is no Git repository, so it has no one commit to run the check on")
    base = candidate.get("base") or (git(project, "rev-parse", "--verify", "-q", HEAD_COMMIT, optional=True) or b"").decode().strip()
    if not base:
        raise ValueError("the project has no starting commit to measure a candidate's failures against")
    return base, (lambda checkout: checkout / Path(candidate["path"]).relative_to(found[0]))


def run_on_base(command, work, timeout, deadline, base_log, output_dir, on_start):
    """(exit code of COMMAND on the base, whether it printed more than a check may). The code is None when it timed out
    or overran."""
    overran = False
    try:
        with base_log.open("wb") as output:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, 0)
            on_base = run_check(command, work, min(timeout, remaining), output, output_dir=output_dir, on_start=on_start)
    except subprocess.TimeoutExpired:
        on_base = None
    except CheckOutputLimit:
        on_base, overran = None, True
    finally:
        if on_start is not None:
            on_start(None)
    return on_base, overran


def base_verdict(returncode, on_base, overran, here, there, short, base_log):
    """(whether the failed check fails on the base in the same way, why) by how it ended there: RETURNCODE and HERE
    are the candidate's exit code and printed failure, ON_BASE, THERE and OVERRAN the base's."""
    if overran:
        why = "its output on the base is over %d MiB, more than a check may print" % (MAX_CHECK_OUTPUT >> 20)
    elif on_base is None:
        why = "it timed out on the base"
    elif on_base == 0:
        why = "it passes on the base %s" % short
    elif on_base != returncode:
        why = "it exits %d on the base %s and %d here" % (on_base, short, returncode)
    elif there is None:
        why = "its output on the base is over %d MB, more than is compared" % (COMPARED_BYTES >> 20)
    elif here != there:
        why = "it fails on the base %s too, with other output (log: %s)" % (short, base_log)
    # Nothing, progress marks, counts, a banner: the same count may be another test on each side.
    elif not any(map(names_failure, here.split("\n"))):
        why = "it prints nothing that names a failure on either side, so nothing shows the two are one"
    else:
        return True, "it fails on the base %s with the same output (log: %s)" % (short, base_log)
    return False, why


def base_log_of(log):
    """Where the base's run of the check whose log is LOG prints its output: beside it, named for the base."""
    return log.with_name(log.stem + "-base.log")


TEST_CACHES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}  # what a runner keeps for itself, no check's setup


def setup_roots(checkout: Path, output_dir: "Path | None", project: Path, symlinks: "list[str] | tuple[str, ...]") -> "dict[str, Path]":
    """The places a check may leave something for a later one, by a name that is the same on both sides: the checkout,
    the output folder and the project's folders the checkout's --symlink links lead to."""
    return {"checkout": checkout, **({"output": output_dir} if output_dir else {}), **{"link " + name: project / name for name in symlinks}}


def entry_state(path: str) -> "tuple[Any, ...]":
    """What changes when the entry at PATH does, or for a link the one file behind it. A folder has no more than its name:
    its times change with a cache in it."""
    info = os.lstat(path)
    if stat.S_ISDIR(info.st_mode):
        return ()
    state = (info.st_mode, info.st_size, info.st_ctime_ns)
    if not stat.S_ISLNK(info.st_mode) or os.path.isdir(path):
        return state
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return state
    return (*state, info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_ctime_ns)


def folder_state(roots: "dict[str, Path]") -> "dict[tuple[str, str], tuple[Any, ...]] | None":
    """{(name of the root, path in it): `entry_state`} of what is under ROOTS, ignored files included. Left out are Git's own
    folder, linked worktrees, TEST_CACHES and the folders of Swarm's runs, which change meanwhile. None when it cannot be
    read whole: a link to a folder outside ROOTS too, since what is written behind it is not seen."""
    def unreadable(error):
        raise error

    tops = [os.path.realpath(root) for root in roots.values()]

    def is_inside(target):
        return any(os.path.commonpath((top, target)) == top for top in tops)

    found: "dict[tuple[str, str], tuple[Any, ...]]" = {}
    try:
        for label, root in roots.items():
            apart = {os.path.join(root, os.fsdecode(b"/".join(path))) for path in linked_worktrees(root)}
            for home, folders, files in os.walk(root, onerror=unreadable):
                in_swarm = os.path.basename(home) == ".swarm"
                folders[:] = [name for name in folders if name not in TEST_CACHES and name != ".git"
                              and os.path.join(home, name) not in apart
                              and not (in_swarm and os.path.exists(os.path.join(home, name, "members.json")))]
                for path in (os.path.join(home, name) for name in (*folders, *files)):
                    if os.path.islink(path) and os.path.isdir(path) and not is_inside(os.path.realpath(path)):
                        return None
                    found[label, os.path.relpath(path, root)] = entry_state(path)
    except (OSError, ValueError):
        return None
    return found


def entry_holds(path: Path, budget: "LeftBudget") -> "list[str | None]":
    """What is at PATH, the same on both sides when a check left the same there."""
    if not os.path.lexists(path):
        return ["gone"]
    if path.is_dir() and not path.is_symlink():
        return ["folder"]
    link = os.readlink(path) if path.is_symlink() else ""
    if link and (path.is_dir() or not path.exists()):
        return ["link", link]
    digest = left_digest(path.resolve(), budget)
    if digest is None or digest == UNREADABLE:
        raise ValueError("%s could not be read" % path)
    return ["file", link, digest, str(os.access(path, os.X_OK))]


def left_between(roots: "dict[str, Path]", before: "dict[tuple[str, str], tuple[Any, ...]] | None",
                 after: "dict[tuple[str, str], tuple[Any, ...]] | None") -> "str | None":
    """What a check added, changed or removed under ROOTS between two `folder_state`s, as a digest of the paths and what they
    hold now: "" for nothing, None when it cannot be told. What no check touched is not in it, the work's own diff too."""
    if before is None or after is None:
        return None
    budget = LeftBudget()
    try:
        left = [[label, path, *entry_holds(roots[label] / path, budget)]
                for label, path in sorted(before.keys() | after.keys()) if before.get((label, path)) != after.get((label, path))]
    except (OSError, ValueError):
        return None
    return hashlib.sha256(json.dumps(left).encode()).hexdigest() if left else ""


def replay_on_base(ran, asked, verdicts, run_base, printed, short, left_alike=lambda index: True):
    """Fill VERDICTS for the ASKED checks of RAN by running each on the base (RUN_BASE) and comparing what it PRINTED.
    LEFT_ALIKE says, once a check ran there, whether it left the same on both sides."""
    diverged = None
    for index, (command, returncode, log) in enumerate(ran[:asked[-1] + 1]):
        if diverged is not None:
            if index in asked:
                verdicts[index] = (False, "an earlier check %s, so the two runs are not set up alike: %s" % diverged)
            continue
        base_log = base_log_of(log)
        on_base, overran = run_base(command, base_log)
        here, there = printed(log), printed(base_log)
        # One that passes on both sides left the same setup, whatever it printed: a formatter counts the files it read.
        if on_base != returncode or returncode and (here is None or here != there):
            diverged = ("ends or fails otherwise on the base", command)
        elif not left_alike(index):
            diverged = ("did not leave the same files on the base, or what it left could not be read", command)
        if index in asked:
            verdicts[index] = base_verdict(returncode, on_base, overran, here, there, short, base_log)


def names_project(command, project):
    """Whether COMMAND names PROJECT's own folder by an absolute path. The base replay runs the command as written in a
    checkout of the base commit, so such a path still points at the user's folder: the base would run the candidate's
    files and be compared with itself. The caller refuses the comparison instead."""
    for form in {str(project), str(Path(project).resolve())}:
        if not form:
            continue  # an empty form is found in every command
        at = command.find(form)
        while at >= 0:
            after = at + len(form)
            if after == len(command) or not (command[after].isalnum() or command[after] in "._-"):
                return True
            at = command.find(form, at + 1)
    return False


def same_on_base(run, project, candidate, ran, timeout, deadline, candidate_output, on_start=None, measured=None,
                 left=None):
    """{index in RAN: (whether that failed check fails on the candidate's base in the same way, why)}. RAN is every
    check as it ended here: (command, exit code, log). The base runs them once, in order, up to the last one in
    question, so what an earlier check sets up is there on both sides. The same exit code is not enough: the candidate
    may hold the old failure and a new one, so only identical failure output is waived, and a check with unstable or
    no output stays failed. Once a check ends with another code on the base, or fails there with other output, the two
    runs are no longer set up alike, and nothing after it is waived; one that passes on both is alike whatever it printed. A check that names PROJECT by an absolute path is judged false outright: the replay
    would run the candidate's own files and compare it with itself. MEASURED, {command: how it ended on this base}, is
    read before a check is run there and gets each one that was. LEFT, asked for with it, holds what each check of RAN left here
    (`left_between`; None for unknown): nothing is waived after one that left something else on the base."""
    ran = ran[:next((index for index, (_, code, _) in enumerate(ran) if code is None), len(ran))]
    verdicts = unjudgeable_verdicts(ran)
    asked = [index for index, (_, returncode, _) in enumerate(ran) if returncode and index not in verdicts]
    if not asked:
        return verdicts
    try:
        base, folder_in = base_checkout(project, candidate)
        inputs = changed_dependency_inputs(project, candidate)
    except (OSError, ValueError) as error:  # no such folder on the base, no commit it stands on: no comparison
        return {**verdicts, **dict.fromkeys(asked, (False, "the base could not be read: %s" % error))}
    if inputs:
        why = "the candidate changes %s, so the base runs with other dependencies" % ", ".join(inputs)
        return {**verdicts, **dict.fromkeys(asked, (False, why))}
    if any(names_project(command, project) for command, _, _ in ran[:asked[-1] + 1]):
        why = ("the check, or one before it, names %s by an absolute path, so the base would run the candidate's own files: give it a "
               "path relative to the folder it runs in" % project)
        return {**verdicts, **dict.fromkeys(asked, (False, why))}
    short = base[:12]
    with tempfile.TemporaryDirectory(dir=run, prefix=f"baseline-{candidate['candidate']}-") as base_dir, \
         tempfile.TemporaryDirectory(dir=run, prefix="baseline-output-") as output_dir:
        baseline = Path(base_dir)
        record_baseline(run, baseline.name, add=True)
        work = None
        symlinks = candidate.get("symlinks") or []
        try:
            git(project, "worktree", "add", "--detach", str(baseline), base)
            work = folder_in(baseline)
            if symlinks:
                apply_symlinks(project, work, symlinks)
            # The top of each checkout: a project below it keeps the same path from there on both sides.
            here = Path(candidate.get("worktree") or (repository(project) or (project,))[0])
            roots = [str(here), str(here.resolve()), str(baseline),  # NOSONAR pythonsecurity:S6549: resolved for its name alone, which is taken out of the logs compared
                     str(baseline.resolve()), str(candidate_output),
                     output_dir]

            def printed(path):
                return None if path.stat().st_size > COMPARED_BYTES else normalized_failure(path.read_bytes().decode(errors="replace"), roots)

            places = setup_roots(baseline, Path(output_dir), project, symlinks)

            def run_base(command, base_log):
                known = (measured or {}).get(command)
                if known and Path(known["log"]).is_file():
                    roots.extend(known["roots"])  # the checkout that log names was another one
                    if known["log"] != str(base_log):
                        base_log.write_bytes(Path(known["log"]).read_bytes())
                    return known["exit"], known["overran"]
                had_all = deadline - time.monotonic() >= timeout
                before = None if left is None else folder_state(places)
                on_base, overran = run_on_base(command, work, timeout, deadline, base_log, output_dir, on_start)
                if measured is not None and (on_base is not None or overran or had_all):  # else cut short: it says nothing
                    measured[command] = {"exit": on_base, "overran": overran, "log": str(base_log),
                                         "left": None if left is None else left_between(places, before, folder_state(places)),
                                         "roots": [str(baseline), str(baseline.resolve()), output_dir]}
                return on_base, overran
            replay_on_base(ran, asked, verdicts, run_base, printed, short, lambda index: left is None or (
                left[index] is not None and left[index] == ((measured or {}).get(ran[index][0]) or {}).get("left")))
        except (OSError, ValueError) as error:  # no such folder on the base, a worktree Git could not make: no comparison
            for index in asked:
                verdicts.setdefault(index, (False, "the base could not be checked: %s" % error))
        finally:
            if work is not None:
                remove_symlinks(work, symlinks, project)
            if baseline.exists():
                git(project, "worktree", "remove", "--force", str(baseline), optional=True)
            # Gone, or never a worktree (Git could not add it) and so removed with the temporary folder.
            if not (baseline / ".git").exists():
                record_baseline(run, baseline.name, add=False)
    return verdicts


# The routes a code failure takes when no worker's change explains it: the only ones where a run of the failing checks
# on the start commit says something no other measured fact does.
UNATTRIBUTED = ("no-owner", "unchanged-file")


def unattributed(run, candidate, failing):
    """The router's why for the failed FAILING results when no worker's change explains them (UNATTRIBUTED), else "".

    The router's own reading, asked here because this is where the run on the start commit can be made: the router
    itself speaks under the board's lock, which no check may hold for minutes. A roster or a range that cannot be read
    routes as it always has, to the coordinator."""
    try:
        _, posts = load(run, repair=False)
        why = route_of(run, candidate, failing, posts)[1]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return why if why in UNATTRIBUTED else ""


def same_on_start(run, project, candidate, results, timeout, deadline, output_dir, on_start=None):
    """Mark each failed result of RESULTS that fails the same way on the start commit `failing-before`, with that
    commit's log and `start_same` (the two outputs were compared, which is what lets the route post say so and wake
    nobody), or the reason it could not be judged (`start_why`).

    Only a failure no worker's change explains is measured: one a worker's file names goes back to that worker as it
    stands. The start commit is measured as `--baseline-diff` measures a candidate's base (`same_on_base`, in a
    throwaway checkout of the commit, comparing what it printed), so this extends that path rather than making a second
    one; the post reads the marking off the result. A candidate whose checks already failed on the starting commit, and
    a retry of the same candidate, are not measured again: the caller passes only a check's first run."""
    failing = [result for result in results if result.get("reason") in FAILING]
    if not failing or any(result.get("reason") == "failing-before" for result in failing):
        return
    if not unattributed(run, candidate, failing):
        return
    # Without the merge, when it holds one: a failure the target's commits brought is not one from before the work.
    base = (candidate.get("merged") or {}).get("onto") or work_base(project, load_state(run).get("start"))
    if not candidate.get("base") and base != "HEAD":
        candidate = {**candidate, "base": base}  # a shared checkout's HEAD may hold what a member committed
    results = as_ran(results)
    verdicts = placed(results, same_on_base(run, project, candidate, ran_of(results), timeout, deadline, output_dir,
                                            on_start=on_start))
    for index, result in enumerate(results):
        if result.get("reason") not in ("exit", "signal", "cannot-run"):
            continue
        same, why = verdicts.get(index, (False, ""))
        if same and result.get("log"):
            result["reason"], result["start_log"] = "failing-before", str(base_log_of(Path(result["log"])))
            result["start_same"] = True
        elif why:
            result["start_why"] = why


def lay_tests_over(source: Path, checkout: Path, names: "list[str]") -> None:
    """Make each of the files NAMES in CHECKOUT what it is in SOURCE, or gone where SOURCE has none."""
    inside = checkout.resolve()
    for name in names:
        target = checkout / name
        parent = target.parent.resolve()
        if parent != inside and inside not in parent.parents:  # a folder there that is a link: never write through it
            raise ValueError("%s lies behind a link that leaves the checkout" % shown(name))
        if os.path.lexists(target):
            target.unlink()
        if os.path.lexists(source / name):
            parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / name, target, follow_symlinks=False)


def revert_probe(run: Path, project: Path, candidate: "dict[str, Any]", timeout: float, deadline: float, log: Path,
                 on_start=None) -> "dict[str, Any] | None":
    """CANDIDATE's `revert_probe` record after its --revert-probe command ran once on the commit its work began from, with
    the test files it changes laid over that commit; None when none was asked for or it has its answer. The tests should
    fail there. When they pass, the record gets `passes` with the `base`, the `tests` (`capped`) and the `log`; when
    nothing can be said, `skipped` with why; when they fail, `fails` and the `log`, which nobody is told. A record with
    none of the three has no answer yet: the probe never ran, or was cut short. A checkout whose dependencies are
    missing fails too: only the failures `environment_failure` knows are told from a test's own."""
    asked = candidate.get("revert_probe")
    if not asked or any(answer in asked for answer in ("passes", "fails", "skipped")):
        return None
    command = asked["command"]
    if candidate.get("symlinks"):
        return {**asked, "skipped": LINKED_PROBE}
    try:
        found = repository(project)
        if found is None:
            raise ValueError("the project folder is no Git repository, so no commit holds the code without the change")
        start = load_state(run).get("start")
        # Not a shared checkout's HEAD, which may hold what a member committed.
        base = candidate.get("base") or work_base(project, start)
        base = os.fsdecode(git(project, "rev-parse", "--verify", base + COMMIT_PEEL) or b"").strip()
        tests = [name for name in changed_names(project, candidate, start, from_root=True) if TEST_FILE.search(name)]
        source = Path(candidate.get("worktree") or found[0])
        if not any(os.path.lexists(source / name) for name in tests):
            raise ValueError("the candidate adds or changes no test file")
    except (OSError, ValueError) as error:
        return {**asked, "skipped": str(error)}

    def measure(_, folder, checkout, _links):
        try:
            lay_tests_over(source, checkout, tests)
        except (OSError, ValueError) as error:
            return {"skipped": "the test files could not be laid over the base: %s" % error}
        with tempfile.TemporaryDirectory(dir=run, prefix="baseline-output-") as output_dir:
            code, overran = run_on_base(command, folder, timeout, deadline, log, output_dir, on_start)
        if code is None:
            return {"skipped": "it printed more than a check may" if overran else "it did not end in time", "log": str(log)}
        if code in (126, 127) or code and environment_failure(log.read_bytes().decode(errors="replace")):
            return {"skipped": "it could not run there (a missing module, tool or network), or the tests need a module the "
                               "change adds", "log": str(log)}
        return {"fails": True, "log": str(log)} if code else {"passes": True, "base": base, "tests": capped(tests), "log": str(log)}

    ended = start_apart(run, project, base, [command], measure)[command]
    ended.pop("changed", None)  # what it did to a checkout that is gone
    return {**asked, **ended}


def merge_note(candidate: "dict[str, Any]") -> str:
    """The merge CANDIDATE holds, as a line for its verifier, whose `git diff` shows none of it, or ""."""
    merged = candidate.get("merged")
    if not merged:
        return ""
    return ("This candidate holds one merge of %s %s, which moved during the run: %s joins the accepted work %s and the target's "
            "%s. Review it too: `git diff %s %s` is what came in, `git show %s` how the two were joined."
            % (merged["remote"], merged["ref"], merged["commit"][:12], merged["onto"][:12], merged["head"][:12],
               merged["onto"][:12], merged["commit"][:12], merged["commit"][:12]))


def revert_note(candidate: "dict[str, Any]") -> str:
    """What CANDIDATE's verifier is told beside its checks: the merge it holds, and what its revert probe found; "" for
    nothing."""
    return "\n".join(filter(None, (merge_note(candidate), probe_note(candidate))))


def probe_note(candidate: "dict[str, Any]") -> str:
    """What CANDIDATE's revert probe found, as a line for its verifier, or "" when it asks for nothing."""
    probe = candidate.get("revert_probe") or {}
    if probe.get("passes"):
        return ("Revert probe: `%s` passes on %s without the change, with the candidate's test files laid over it (%s): these "
                "tests do not guard the change (log: %s)" % (probe["command"], probe["base"][:12], paths_said(probe["tests"]), probe["log"]))
    if probe.get("skipped"):
        return "Revert probe not judged: `%s`: %s" % (probe["command"], probe["skipped"])
    return ""


FINAL_START_FILE = "final-start.json"  # how each final check that failed on a candidate ended on the run's first commit


def final_start(run: Path, needed: "list[str]") -> "dict[str, dict[str, Any]]":
    """How the final checks NEEDED ended on the run's first commit, as FINAL_START_FILE keeps it, when it holds each of
    them in this order with its log in the run's own `checks` folder; else {}: a check whose log is read instead leaves
    no file for one that runs after it, so it is all of them or none."""
    logs = os.path.realpath(run / "checks") + os.sep
    try:
        measured = json.loads((run / FINAL_START_FILE).read_text(encoding="utf-8"))
        kept = [os.path.realpath(measured[command]["log"]) for command in needed]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    whole = list(measured)[:len(needed)] == needed and all(log.startswith(logs) and os.path.isfile(log) for log in kept)
    return measured if whole else {}


def left_here(result: "dict[str, Any]", is_final: bool) -> "str | None":
    """What RESULT's check left for the final checks of this candidate, or None when that is not known. An ordinary check's
    output folder, and the files moved out after it, are not there for them, nor may be what another candidate's run left."""
    left = result.get("left")
    return None if left and (result.get("reused") or result.get("output") and not is_final) else left


def final_on_start(run: Path, project: Path, candidate: "dict[str, Any]", results: "list[dict[str, Any]]", timeout: float,
                   deadline: float, output_dir: "Path | None", on_start=None) -> None:
    """Waive each failed final check of RESULTS that fails the same way on the commit the run began from (`began`), with
    that commit's log and `start_same`, or say why it is not the same (`start_why`).

    Nobody tried it there before the work, so a suite that was red already would void every pass. Whatever file it
    names, it is measured: a red suite may name one that a worker changed. The checks before it run there first, as they
    did here, those every candidate runs and then the final ones: alone, it could fail for want of a file one of them
    makes, in the words of a new failure. Without a log of each, nothing is waived, and nothing after one that ends
    otherwise there, a test the work turned green too, or that leaves other files there (`left_here`): a later one may
    read them, and fail in the same words for another reason. What a check leaves anywhere else is on no record. That run is made once (FINAL_START_FILE), and a later failure after the same checks is compared with its logs."""
    failed = [result for result in results if result["reason"] in ("exit", "signal")]
    began = load_state(run).get("began")
    if not failed or not began:
        return
    first = (first_check(candidate) or {}).get("results") or []
    before = ran_of(first)
    if len(before) != len(candidate["checks"]) or not all(log.is_file() for _, _, log in before):
        for result in failed:
            result["start_why"] = "how the checks before the final ones ended here is not on record, so the start was not set up alike"
        return
    both = as_ran([*first, *results])
    ran = ran_of(both)
    needed = [command for command, _, _ in ran[:max(at for at, (_, code, _) in enumerate(ran) if code) + 1]]
    measured = final_start(run, needed)
    left = [left_here(one, any(one is result for result in results)) for one in both if one["reason"] not in NOT_RUN]
    verdicts = placed(both, same_on_base(run, project, {**candidate, "base": began}, ran, timeout, deadline,
                                                       output_dir, on_start=on_start, measured=measured, left=left))
    for index, result in enumerate(both):
        if result["reason"] not in ("exit", "signal") or not any(result is one for one in results):
            continue
        same, why = verdicts.get(index, (False, "a check before it ended with no exit code, so the start was not set up alike"))
        if same:
            result.update(reason="waived", start_log=str(base_log_of(Path(result["log"]))), start_same=True)
        else:
            result["start_why"] = why
    if measured:
        atomic_write(run / FINAL_START_FILE, json.dumps(measured, indent=1) + "\n")


COMMIT_PEEL = "^{commit}"  # a ref read as the commit it names
# Why no check is measured before the work in a project folder that is no repository, whatever it holds.
START_NO_REPOSITORY = ("the project folder is no Git repository, so no commit says what it held before the work. Run it in "
                       "the folder yourself before the team starts: what fails then is no worker's, and nothing later can "
                       "tell the two apart")
START_FILE = "start-checks.json"  # how each quick check ended on the commit the run started from
QUICK_TIMEOUT = 120  # a quick check is one the coordinator's own call can wait for
# The plan's full checks get this long between them on the starting commit: a missing tool, module or generated file
# fails in seconds, and that is what is asked, inside the one call that plans the run. Seen 2026-12-07: an xcodebuild
# that failed in 7 s before any work was found after all of it.
FULL_START_TIMEOUT = 45
# START_FILE's two sets of entries and the `where` each entry names: the user's folder, or a throwaway checkout.
START_WHERE = {"checks": "folder", "apart": "apart"}


def start_commit(project, onto=None):
    """(the commit PROJECT's folder holds, or "", and why no quick check can be measured there, or ""). ONTO is the
    plan's `--base`: the folder is that commit's files only when its HEAD is that commit."""
    found = git(project, "rev-parse", "--verify", "-q", HEAD_COMMIT, optional=True)
    if not found:
        return "", ("the project has no starting commit (its repository holds no commit yet)"
                    if git(project, "rev-parse", "--git-dir", optional=True) else START_NO_REPOSITORY)
    head = found.decode().strip()
    if not onto:
        return head, ""
    wanted = git(project, "rev-parse", "--verify", "-q", onto + COMMIT_PEEL, optional=True)
    if wanted is None or wanted.decode().strip() != head:
        return head, "the plan's --base %s is not the commit the folder holds (%s)" % (onto, head[:12])
    return head, ""


def failure_digest(log, roots):
    """sha256 of what LOG holds once `normalized_failure` takes ROOTS and run noise out, or None when it cannot be
    read or is too long to compare: a failure no digest names is matched by none."""
    try:
        if log is None or Path(log).stat().st_size > COMPARED_BYTES:
            return None
        printed = normalized_failure(Path(log).read_bytes().decode(errors="replace"), roots)
    except OSError:
        return None
    return hashlib.sha256(printed.encode()).hexdigest()


# A full check the plan's span for them ran out on before it could start.
FULL_SPENT = "the checks before it used the time a plan gives them"
# An isolated plan's full check is not run with the --symlink links: it would write through them into the user's own
# folders, and one cut short at FULL_START_TIMEOUT could leave them half-written (`npm ci` empties the folder first).
LINKED_FULL = ("not measured on the starting commit: it would run with the --symlink links into the project's own "
               "folders, which a check cut short could leave half-written")
# Nor is a gate: what it writes through a link lands in the user's own folder, and neither Git's status of the
# throwaway checkout nor `links_gone` sees a change inside the link's target (found in review: a `touch` there).
LINKED_GATE = ("not measured on the starting commit: it would run with the --symlink links into the project's own "
               "folders, and what it wrote through them would land there unseen")
# Nor a revert probe: private copies of dependency folders cost gigabytes and minutes, for what is advice only.
LINKED_PROBE = ("it would run with the --symlink links into the project's own folders, and what it wrote through them "
                "would land there unseen")
# A full check measured without what the plan's quick checks leave for it, since one of them did not run in this plan:
# a candidate runs them first in one output folder, so its exit says nothing of the starting commit.
QUICK_ABSENT = ("its exit is not judged: a quick check before it did not run in this plan, and it may need what that "
                "check leaves in $SWARM_VERIFY_OUTPUT_DIR")
# `left_digest` of a path it cannot read, or that its budget does not cover: never read as a change, so a path
# held back stays so until it is removed, ignored, restored or both sides read and differ (`still_left`).
UNREADABLE = "unreadable"
# Each Git read of what a start measurement left (`note_left`, `standing_left`): a status takes seconds even in a
# large checkout, and this stays well inside what a plan's call already waits for a quick check (QUICK_TIMEOUT).
LEFT_READ_TIMEOUT = 30
# What the fingerprints of one call's left files spend between them (`LeftBudget`). Output a check leaves is a few
# small files; a file past what is left of the bytes, or reached once the seconds are spent, is UNREADABLE unread.
LEFT_DIGEST_SECONDS = 10
LEFT_DIGEST_BYTES = 64 << 20
LEFT_BLOCK = 1 << 20
# Opened without waiting on a FIFO or a device, and without following a link put there after the lstat.
LEFT_OPEN_FLAGS = getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
# The "left" key of a check whose folder could not be read after it (`note_left`): NUL is in no path Git names.
LEFT_UNREAD_KEY = "\0unread\0%s"
# What a start measurement left unresolved, and the probes running now: beside the checkout's verification lock
# (`leftovers_path`), which every project in the checkout shares, so a run refuses what another run's probe left.
# Read and written only with that lock held.
LEFTOVERS_FILE = ".probe-leftovers.json"
# The read of the folder after a full check gets at least this long, past the span when the check used it all: what a
# check left there is asked of every plan, and a check cut short at the span's end may have left the most.
LATE_READ_FLOOR = 5
# The "changed" of a full check whose folder could not be read after it: not known to be clean, so measured again at
# the next plan, and refused as one that wrote (the plan's `wrote`) until a read says otherwise.
FOLDER_UNREAD = "(what it left is unknown: the folder could not be read within %d seconds after it)"


# Why a start probe does not run: a worker may be editing the folder it would measure, so what the folder holds is
# not the check's output.
START_BUSY = "a member may be editing the folder now"


def may_be_editing(name, member, posts):
    """Whether MEMBER may be editing the shared checkout now: a writer with an agent, neither killed nor paused, that
    has not reported READY since it was last started, woken or revised. Roster fields and post kinds only, never a
    post's words. A wake after its READY is the ordinary "fix this now" and it edits again; so does its own REVISE. A
    false positive costs one plan the probe it would have measured, which the next plan measures again."""
    if name == COORDINATOR or not writes(member) or member.get("isolated") == "1":
        return False
    if not member.get("id") or member.get("killed") or member.get("paused"):
        return False
    start = member.get("assigned_at", 0)
    said = [post for post in posts if post.get("seq", 0) > start and post.get("agent") == name]
    # Its closing words are its last: a member that handed back takes no further edit in this scope.
    if said and said[-1].get("handback"):
        return False
    # Its latest own word was not a READY: a REVISE or a note leaves it where it may still be working.
    if said and said[-1].get("kind") != "ready":
        return True
    readies = [post for post in said if post.get("kind") == "ready"]
    if not readies:
        return True
    # Anything addressed to it since that READY is a wake it has not answered yet, as `unread_of` reads one.
    since = readies[-1].get("seq", 0)
    return any(post.get("seq", 0) > since and name in (post.get("to") or ()) for post in posts)


def roster_claims(run):
    """([(member, claim)] of the members that may be editing the checkout now, [(member, claim)] of every member's
    claim). A start measurement never takes the first for its own output, and a refusal never advises a checkout for a
    file the second holds. A roster that cannot be read holds none, so a read that failed gives away nothing."""
    try:
        state, posts = load(run, repair=False)
    except (OSError, ValueError):
        return [], []
    live, every = [], []
    for name, member in (state.get("members") or {}).items():
        for claim in claims(member):
            every.append((name, claim))
            if may_be_editing(name, member, posts):
                live.append((name, claim))
    return live, every


def from_project(project: Path, root: Path, name: str) -> str:
    """NAME, a path from ROOT, the top of PROJECT's checkout, as a claim names it: from the project folder."""
    return os.path.relpath(root.resolve() / name, project.resolve())


def claimed_now(claims, path):
    """Whether PATH, named from the project folder, lies under a claim of `roster_claims`."""
    return any(path_covers(claim, path) for _, claim in claims)


def run_start_check(command: str, project: Path, log: Path, output_dir: str, timeout: float) -> "dict[str, Any]":
    """COMMAND run once in PROJECT with its output in LOG: {"exit": code, "log": LOG}, or {"skipped": why, "log": LOG}
    when it ran past TIMEOUT or printed past the output limit."""
    with log.open("wb") as output:
        try:
            return {"exit": run_check(command, project, timeout, output, output_dir=output_dir), "log": str(log)}
        except subprocess.TimeoutExpired:
            why = ("it did not end within %d seconds, so it is no quick check" % timeout if timeout == QUICK_TIMEOUT
                   else "it was still running after %d seconds, so it did not fail at once" % round(timeout))
            return {"skipped": why, "log": str(log)}
        except CheckOutputLimit as error:
            return {"skipped": str(error), "log": str(log)}


def start_check(project: Path, command: str, log: Path, output_dir: str, root: "Path | str",
                links: "set[bytes] | tuple[bytes, ...]" = (), timeout: float = QUICK_TIMEOUT,
                deadline: "float | None" = None, busy: bool = False) -> "dict[str, Any]":
    """How COMMAND ended in PROJECT as its commit holds it: {"exit": code, "log": LOG, "digest": its failure's, as
    `failure_digest` gives it with ROOT, PROJECT's checkout, taken out}, or {"skipped": why} when the folder is already
    edited or the check is no quick one; "changed" names files it left changed, "tracked" those Git tracks. DEADLINE (`time.monotonic`), when
    given, bounds the read of the folder before the check and cuts TIMEOUT to what is left of it after that read
    (FULL_SPENT once none is); the read after the check gets what is left, at least LATE_READ_FLOOR, and one that runs
    out of it is FOLDER_UNREAD. BUSY: a member may be editing the folder now, so nothing it holds is this check's
    output: the probe is not run at all, and the entry is the skip an edited folder gets, which the next plan measures
    again."""
    if busy:
        return {"skipped": START_BUSY, "edited": True}
    # Only the commit's own files are the start: a folder already edited would be measured as the run's work is.
    # LINKS, the --symlink links a throwaway checkout was given, are no edit: Git lists one as untracked when the
    # ignore rule names a directory only (`node_modules/`), and the gate command was then never measured.
    try:
        edited = changes_besides(project, links, time_left(deadline))
    except GitTimeout:  # nothing ran, so nothing was written
        return {"skipped": FULL_SPENT}
    if edited:
        return {"skipped": "the folder already differs from its commit in %s"
                % ", ".join(shown(os.fsdecode(name)) for _, name in edited[:5]), "edited": True}
    if deadline is not None:  # the read above came out of the span: the check gets what is left, never all of it
        timeout = min(timeout, deadline - time.monotonic())
        if timeout <= 0:
            return {"skipped": FULL_SPENT}
    entry = run_start_check(command, project, log, output_dir, timeout)
    if entry.get("exit"):
        entry["digest"] = failure_digest(log, [str(root), str(Path(root).resolve()), str(output_dir)])
    late = None if deadline is None else max(LATE_READ_FLOOR, deadline - time.monotonic())
    try:
        wrote = changes_besides(project, links, late)
        left = [shown(os.fsdecode(name)) for _, name in wrote[:8]]
        tracked = [shown(os.fsdecode(name)) for code, name in wrote if code != b"??"][:8]
    except GitTimeout:  # never read as clean: the check ran, and may have written
        left, tracked = [FOLDER_UNREAD % late], []
    if left:  # said, never undone: the files are the user's
        entry["changed"] = left
    if tracked:
        entry["tracked"] = tracked
    return entry


def changes_besides(project: Path, links: "set[bytes] | tuple[bytes, ...]", timeout: "float | None") -> "list[tuple[bytes, bytes]]":
    """What PROJECT's folder differs from its commit in, LINKS left out: (XY, path) pairs (`pending_changes`, within
    TIMEOUT)."""
    return [(code, name) for code, name in pending_changes(project, codes=True, timeout=timeout) if name not in links]


def start_apart(run: Path, project: Path, head: str, commands: "list[str]", measure: "Callable[..., dict[str, Any]]",
                symlinks: "list[str] | tuple[str, ...]" = ()) -> "dict[str, dict[str, Any]]":
    """MEASURE(command, folder, root) for each of COMMANDS in a checkout of HEAD made for them and removed after, so
    nothing they write reaches the user's folder: {command: entry}, each {"skipped": why} when no checkout could be
    made. Named `baseline-…` and recorded so: `prune` treats one a killed prepare left as it treats a baseline's."""
    entries = {}
    if not commands:
        return entries
    with tempfile.TemporaryDirectory(dir=run, prefix="baseline-start-") as temp:
        work = Path(temp)
        record_baseline(run, work.name, add=True)
        try:
            git(project, "worktree", "add", "--detach", str(work), head)
            found = repository(project)
            if found is None:
                raise ValueError("Git names no repository for the project")
            folder = work / project.resolve().relative_to(found[0])
            if not folder.is_dir():
                raise ValueError("the project folder is not in commit %s" % head[:12])
            apply_symlinks(project, folder, symlinks)  # as the gate's own checkout has them; removed with the checkout
            links = {os.fsencode(os.path.relpath(folder / name, work)) for name in symlinks}
            for command in commands:
                # Read again for each: a command before may have removed a link or put something of its own there,
                # which Git does not always list (an ignored folder), and the next would run on another checkout.
                gone = links_gone(folder, symlinks, project)
                if gone:
                    entries[command] = {"skipped": "the checkout of the start already differs: %s is no longer the link made there"
                                                   % ", ".join(gone)}
                    continue
                # "changed" is kept: nothing of the user's, but a candidate's checkout would end `dirty` the same way.
                entries[command] = measure(command, folder, work, links)
                # And read after it: a link it took away is no change to Git under an ignore rule, but one to a
                # candidate's checkout (`_links_left`), which then ends `dirty` the same way.
                replaced_links(entries[command], links_gone(folder, symlinks, project))
        except (OSError, ValueError) as error:
            for command in commands:
                entries.setdefault(command, {"skipped": "no checkout of the start could be made: %s" % error})
        finally:
            if work.exists():
                git(project, "worktree", "remove", "--force", str(work), optional=True)
            if not (work / ".git").exists():
                record_baseline(run, work.name, add=False)
    return entries


def links_gone(folder: Path, symlinks: "list[str] | tuple[str, ...]", project: Path) -> "list[str]":
    """The --symlink names in FOLDER that are no longer the link `apply_symlinks` made from PROJECT."""
    return [name for name in symlinks if not swarm_link(folder, name, project)]


def replaced_links(entry: "dict[str, Any]", gone: "list[str]") -> None:
    """Name in ENTRY's "changed" the --symlink links GONE after its command ran."""
    if gone:
        entry["changed"] = [*entry.get("changed", ()), *("%s (no longer the --symlink link)" % name for name in gone)]


class LeftBudget:
    """What the fingerprints of one call's left files spend between them: LEFT_DIGEST_SECONDS from its making, and
    LEFT_DIGEST_BYTES read."""

    def __init__(self) -> None:
        self.deadline = time.monotonic() + LEFT_DIGEST_SECONDS
        self.bytes = LEFT_DIGEST_BYTES

    def spent(self) -> bool:
        return time.monotonic() >= self.deadline


def no_wait_opener(name: str, flags: int) -> int:
    """`open`'s opener for a left file: LEFT_OPEN_FLAGS added, so the open itself neither blocks nor follows a link."""
    return os.open(name, flags | LEFT_OPEN_FLAGS)


def regular_digest(path: Path, budget: LeftBudget) -> str:
    """sha256 of the regular file at PATH, read within BUDGET, or UNREADABLE: what was opened is read only once its
    descriptor says it is a regular file, since PATH may have been replaced after the caller's lstat."""
    digest = hashlib.sha256()
    with open(path, "rb", buffering=0, opener=no_wait_opener) as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return UNREADABLE
        while not budget.spent():
            block = handle.read(min(LEFT_BLOCK, budget.bytes + 1))
            if not block:
                return digest.hexdigest()
            budget.bytes -= len(block)
            if budget.bytes < 0:  # grown past what was left since the lstat
                return UNREADABLE
            digest.update(block)
    return UNREADABLE


def left_digest(path: Path, budget: "LeftBudget | None" = None) -> "str | None":
    """sha256 of what PATH holds (of the name it points to, for a link), None when nothing is there (a deletion that
    still stands), or UNREADABLE: anything but a regular file or a link, a file past what is left of BUDGET (one
    shared by the paths of one call; a fresh one when not given), or one that cannot be read."""
    budget = budget or LeftBudget()
    try:
        found = os.lstat(path)
        if stat.S_ISLNK(found.st_mode):
            return hashlib.sha256(b"link\0" + os.fsencode(os.readlink(path))).hexdigest()
        # A FIFO opened for reading waits for a writer, and a huge file is read whole: neither is opened.
        if not stat.S_ISREG(found.st_mode) or found.st_size > budget.bytes or budget.spent():
            return UNREADABLE
        return regular_digest(path, budget)
    except FileNotFoundError:
        return None
    except OSError:  # a folder Git lists (a submodule's) or a file it cannot read: compared as such, never waved through
        return UNREADABLE


def still_left(root: Path, path: str, info: object, budget: "LeftBudget | None" = None) -> bool:
    """Whether PATH, from ROOT, still holds what a start measurement left there (INFO's "digest"); an entry that is
    not one is read as standing. UNREADABLE on either side is no difference: only a removal, or two readable
    fingerprints that differ, says the check's output is gone."""
    if not isinstance(info, dict):
        return True
    now, then = left_digest(root / path, budget), info.get("digest")
    return now == then or (now is not None and UNREADABLE in (now, then))


def is_unread(info: object) -> bool:
    """Whether a "left" entry stands for a check whose folder could not be read after it (`note_left`)."""
    return isinstance(info, dict) and bool(info.get("unread"))


def left_stands(root: Path, path: str, info: object, pending: "set[str]", budget: LeftBudget) -> bool:
    """Whether the "left" entry INFO for PATH still stands, PENDING being what the folder differs in now: one for an
    unread folder while it differs in anything, any other while PATH is pending and holds what was left."""
    if is_unread(info):
        return bool(pending)
    return path in pending and still_left(root, path, info, budget)


def standing_left(left: "dict[str, Any]", project: Path) -> "dict[str, Any]":
    """The entries of LEFT (`note_left`) for a file PROJECT's folder still differs in, holding what the check left:
    one removed, restored, ignored or edited since is none. GitTimeout when the folder cannot be read within
    LEFT_READ_TIMEOUT: what stands is then unknown, and no entry is let go."""
    if not left:
        return {}
    deadline = time.monotonic() + LEFT_READ_TIMEOUT
    root = (repository(project, deadline=deadline) or (project,))[0]
    pending = {os.fsdecode(name) for name in pending_changes(project, timeout=time_left(deadline))}
    budget = LeftBudget()
    return {path: info for path, info in left.items() if left_stands(root, path, info, pending, budget)}


def note_left(record: "dict[str, Any]", folder: Path, root: Path, command: str,
              run: "Path | str | None" = None) -> None:
    """Record in RECORD's "left" each file FOLDER now differs in, with what it holds, as COMMAND's output of RUN, the
    run that measured it: `start_check` runs nothing in an edited folder, so each is that check's. Kept across plans
    and commits for `probe_output_left`: a later plan without COMMAND measures nothing while the folder is edited, and
    its shared candidate would take the files as the work (found in review: a check left junk.txt, the next plan with
    `true` was recorded). A folder Git cannot read within LEFT_READ_TIMEOUT is recorded as such (LEFT_UNREAD_KEY),
    never as nothing left."""
    unread = LEFT_UNREAD_KEY % command
    by = {"command": command}
    if run is not None:
        by["run"] = str(run)
    try:
        names = [os.fsdecode(name) for name in pending_changes(folder, timeout=LEFT_READ_TIMEOUT)]
    except GitTimeout:
        record["left"][unread] = {"unread": True, **by}
        return
    record["left"].pop(unread, None)  # every file the folder differs in is named now, the unknown ones among them
    budget = LeftBudget()
    live, _ = roster_claims(run) if run is not None else ([], [])
    for name in names:
        if claimed_now(live, from_project(folder, root, name)):
            continue  # a member's own edit while it works, never this check's output
        record["left"][name] = {"digest": left_digest(root / name, budget), **by}


def settle_left(store: "dict[str, Any]", project: Path, root: Path) -> None:
    """Keep in STORE's "left" what still stands in PROJECT's folder (`standing_left`), and name what an unread folder
    held (`note_left`) or a probe that never ended left, by the files it differs in now. The entries of every run are
    judged and pruned, whatever run recorded them: what stands is the folder's own. A folder Git cannot read in time
    keeps every entry."""
    try:
        store["left"] = standing_left(store["left"], project)
    except GitTimeout:
        return
    unread = [(str(info.get("command")), info.get("run")) for info in store["left"].values() if is_unread(info)]
    for command, run in unread:  # note_left writes to store["left"]: the commands are taken off it first
        note_left(store, project, root, command, run)
    for run, commands in sorted(store["pending"].items()):
        # minus_pending takes each command out of this very list: walked as it changes, a second marker for one run was
        # never settled, and its leftovers kept refusing shared candidates.
        for command in commands.copy():
            note_left(store, project, root, command, run)  # an unread folder keeps it: note_left records it so
            minus_pending(store, run, command)


def leftovers_path(project: Path, run: Path) -> Path:
    """The checkout's record of what a start measurement left unresolved: beside the verification lock, which every
    project in the checkout shares (`lock_directory`), so every run in it reads and prunes the one record."""
    return lock_directory(project, run) / LEFTOVERS_FILE


def read_leftovers(project: Path, run: Path) -> "dict[str, Any]":
    """{"left": {path: entry}, "pending": {run: [command]}, "output": {path: entry}} as the checkout's record holds it,
    an empty one when there is none. What cannot be read is refused, never taken as nothing left. Call with the
    verification lock held."""
    path = leftovers_path(project, run)
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"left": {}, "pending": {}, "output": {}}
    except (OSError, ValueError) as error:  # what it says is unknown: refused, never taken as nothing left
        refuse_leftovers(path, error)
    if not isinstance(found, dict):
        refuse_leftovers(path, "it holds no record")
    left, pending, output = (found.get(key, {}) for key in ("left", "pending", "output"))
    if not all(isinstance(entries, dict) for entries in (left, pending, output)):
        refuse_leftovers(path, "its entries are no record")
    return {"left": left, "pending": pending, "output": output}


def refuse_leftovers(path: Path, error: object) -> NoReturn:
    """Refuse a leftovers record that cannot be read: what a probe left is unknown, so no shared candidate is made."""
    raise ValueError("%s cannot be read (%s): remove it, and plan again (prepare --when-ready) to measure the start "
                     "anew" % (path, error)) from None


def write_leftovers(project: Path, run: Path, store: "dict[str, Any]") -> None:
    """Write STORE to the checkout's record (`read_leftovers`) under the verification lock the caller holds, and remove
    the file when nothing is unresolved. A probe that never ended keeps its pending marker here (`plus_pending`)."""
    path = leftovers_path(project, run)
    if not store["left"] and not store["pending"] and not store.get("output"):
        path.unlink(missing_ok=True)
        return
    atomic_write(path, json.dumps(store, indent=2))


def output_entry(path: Path, budget: LeftBudget) -> "dict[str, Any]":
    """What PATH, a file a check wrote, holds and is. The time and the inode beside the content: a file of the same
    bytes that a member writes there later is that member's work."""
    found = os.lstat(path)
    return {"digest": left_digest(path, budget), "mode": found.st_mode, "inode": found.st_ino, "mtime_ns": found.st_mtime_ns}


def set_aside(root: "Path | str", names: "list[bytes]", *, deadline: "float | None" = None) -> "set[bytes]":
    """Those of NAMES, untracked files of ROOT's checkout, that are output its record says a candidate's checks wrote
    (`record_output`), untouched since: no source, so no candidate holds them and no commit takes them. Anything else
    is source: a file changed since, one that cannot be read, or every one while the record cannot be read. Read
    without the verification lock, too: the record is replaced whole."""
    if not names:
        return set()
    git_dir = git(root, "rev-parse", "--absolute-git-dir", optional=True, timeout=time_left(deadline))
    # A folder that is no repository keeps its record where its verification lock is (`lock_directory`).
    home = Path(os.fsdecode(git_dir.rstrip(b"\n"))) if git_dir else Path(root, ".swarm")
    try:
        output = json.loads((home / LEFTOVERS_FILE).read_text(encoding="utf-8"))["output"]
    except (OSError, ValueError, KeyError, TypeError):
        return set()
    aside = set()
    for name in names if isinstance(output, dict) else ():
        info = output.get(os.fsdecode(name))
        if not isinstance(info, dict) or info.get("digest") in (None, UNREADABLE):
            continue
        with suppress(OSError):
            # A budget of its own: each was within one when recorded, and no other candidate's output may turn it to source.
            now = output_entry(Path(root) / os.fsdecode(name), LeftBudget())
            if all(info.get(key) == value for key, value in now.items()):
                aside.add(name)
    return aside


def record_output(run: Path, project: Path, candidate: "dict[str, Any]", output: "dict[str, Any]") -> "list[str]":
    """Add OUTPUT, the files CANDIDATE's checks wrote, to the record of the checkout each lies in, and drop what no
    longer stands. The names of all that stands of this candidate's, an earlier run of its checks included. The caller
    holds PROJECT's verification lock. A repository PROJECT holds, when it is none itself, has a record and a lock of
    its own: what lists that repository's files, its commit too, then leaves the output out."""
    found = repository(project)
    if found is not None:
        return record_in(run, project, found[0], candidate, output)
    held, rest, standing = held_repositories(project), dict(output), []
    for folder in held:
        inside = {name: rest.pop(name) for name in output if name.startswith(folder + "/")}
        home = project / folder
        if inside or leftovers_path(home, run).exists():
            with verification_lock(lock_directory(home, run)):
                standing += ["%s/%s" % (folder, name) for name in record_in(
                    run, home, home, candidate, {name[len(folder) + 1:]: entry for name, entry in inside.items()})]
    return sorted([*standing, *record_in(run, project, project, candidate, rest)])


def record_in(run: Path, project: Path, root: Path, candidate: "dict[str, Any]", output: "dict[str, Any]") -> "list[str]":
    """`record_output` for the files of one checkout, PROJECT's, named from ROOT, under its verification lock."""
    store = read_leftovers(project, run)
    by = {"run": str(run), "candidate": candidate["candidate"]}
    store["output"].update({name: {**entry, **by} for name, entry in output.items()})
    if not store["output"]:
        return []
    write_leftovers(project, run, store)
    standing = {os.fsdecode(name) for name in set_aside(root, [os.fsencode(name) for name in store["output"]])}
    if set(output) - standing:
        raise ValueError("%s changed while it was recorded as check output" % shown(min(set(output) - standing)))
    if len(standing) < len(store["output"]):
        store["output"] = {name: entry for name, entry in store["output"].items() if name in standing}
        write_leftovers(project, run, store)
    return sorted(name for name, entry in store["output"].items() if entry.get("candidate") == candidate["candidate"])


def plus_pending(store: "dict[str, Any]", run: "Path | str", command: str) -> None:
    """Record in STORE that COMMAND's probe runs in the project folder for RUN now: one cut short (Ctrl-C, a kill)
    leaves nothing of its own output recorded, and the marker refuses the next shared candidate until a plan reads the
    folder and names the files (`settle_left`)."""
    commands = store["pending"].setdefault(str(run), [])
    if command not in commands:
        commands.append(command)


def minus_pending(store: "dict[str, Any]", run: "Path | str", command: str) -> None:
    """Take COMMAND's probe of RUN out of STORE's pending markers: it ended, and the folder was read after it."""
    commands = store["pending"].get(str(run)) or []
    if command not in commands:
        return
    commands.remove(command)
    if not commands:
        del store["pending"][str(run)]


def pending_entries(store: "dict[str, Any]") -> "dict[str, Any]":
    """{LEFT_UNREAD_KEY % command: entry} of the probes STORE says never ended: what each left is unknown, as for a
    folder Git could not read after a check (`is_unread`), and refused until a plan names the files it holds."""
    entries = {}
    for run, commands in sorted(store["pending"].items()):
        for command in commands:
            entries[LEFT_UNREAD_KEY % command] = {"unread": True, "pending": True, "command": command, "run": run}
    return entries


def is_pending(info: object) -> bool:
    """Whether a "left" entry stands for a probe that never ended (`plus_pending`)."""
    return isinstance(info, dict) and bool(info.get("pending"))


def probe_output_left(run: Path, project: Path) -> "dict[str, Any]":
    """{file: its "left" entry} of what a plan's start measurement left in PROJECT's folder and that still stands
    there as it was left (`standing_left`): the checkout's record of every run's, a probe that never ended among them
    as unknown. GitTimeout when the folder cannot be read in time."""
    store = read_leftovers(project, run)
    left = {**store["left"], **pending_entries(store)}
    return standing_left(left, project) if left else {}


def left_by(info: object) -> str:
    """The command a "left" entry names."""
    return str(info.get("command")) if isinstance(info, dict) else "?"


def refuse_probe_output(run: Path, project: Path, mode: str) -> None:
    """Refuse a shared candidate while a plan's start measurement left files in the folder (`probe_output_left`), or
    while what it left is unknown: a probe that never ended, or a folder unread after one. The candidate would take
    them as the work, and its commit would land them. Nothing is removed: the files are the user's to put right."""
    if mode == "isolated":
        return
    live, every = roster_claims(run)
    root = (repository(project) or (project,))[0]
    try:
        # A file a member that may be editing claims is that member's work, never a check's output.
        left = {path: info for path, info in probe_output_left(run, project).items()
                if not claimed_now(live, from_project(project, root, path))}
    except GitTimeout:
        raise ValueError(
            "the project folder could not be read within %d seconds, so whether what a check run when the plan was "
            "made left there still stands is unknown, and a shared candidate would take it as the work: prepare again "
            "once Git answers in time" % LEFT_READ_TIMEOUT) from None
    interrupted = sorted({left_by(info) for info in left.values() if is_pending(info)})
    if interrupted:
        raise ValueError(
            "a check run when the plan was made was cut short (`%s`), so whether it left files in the project folder is "
            "unknown, and a shared candidate would take them as the work: plan again (prepare --when-ready), which reads "
            "the folder anew and names the files it holds, then put right those the check left"
            % " and ".join("`%s`" % command for command in interrupted))
    unknown = sorted({left_by(info) for info in left.values() if is_unread(info)})
    if unknown:
        raise ValueError(
            "what %s left in the project folder when the plan was made is unknown (the folder could not be read within "
            "%d seconds after it), and a shared candidate would take it as the work: plan again (prepare --when-ready), "
            "which reads the folder anew and names the files it holds, then put right those the check left"
            % (" and ".join("`%s`" % command for command in unknown), LEFT_READ_TIMEOUT))
    if left:
        advice = ("remove a file it added, restore one it changed (git checkout -- FILE; one Git tracks is the user's to put back "
                  "where you may not) or have Git ignore the path"
                  if not any(claimed_now(every, from_project(project, root, path)) for path in left)
                  else "remove a file it added or have Git ignore the path, and leave a file a member claims to that "
                       "member: it is that member's work, never the check's")
        raise ValueError(
            "a check run when the plan was made left %s in the project folder, and a shared candidate would take it as "
            "the work: %s, then prepare again" % (", ".join("%s (by `%s`)" % (shown(path), left_by(info))
                                                             for path, info in sorted(left.items())[:8]), advice))


def start_entry(record, command, contexts):
    """The entry START_FILE's RECORD holds for COMMAND, measured in the first of CONTEXTS ("checks": the project
    folder, "apart": a throwaway checkout) that has one usable as a base (not `brief`), or None. An entry from before
    0.4.13 names no context (`where`) and is none."""
    for context in contexts:
        found = record.get(context)
        entry = found.get(command) if isinstance(found, dict) else None
        if isinstance(entry, dict) and entry.get("where") == START_WHERE[context] and not entry.get("brief"):
            return entry
    return None


def start_contexts(candidate):
    """Where the start entries a check of CANDIDATE compares with were measured: a shared candidate runs in the
    project folder; an isolated one in a checkout, like the throwaway one, or, for a quick check, the folder."""
    return ("checks",) if candidate.get("mode") == "shared" else ("apart", "checks")


def read_start_record(path: Path, head: str) -> "dict[str, Any]":
    """The start measurements recorded at PATH for commit HEAD, both contexts present; an empty record for any other
    commit or an unreadable file."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    record = record if isinstance(record, dict) else {}
    if record.get("head") != head or not isinstance(record.get("checks"), dict):
        record = {"head": head, "checks": {}}
    if not isinstance(record.get("apart"), dict):
        record["apart"] = {}
    return record


def stale_start(record: "dict[str, Any]", command: str, apart: "list[str] | tuple[str, ...]",
                full: "list[str] | tuple[str, ...]" = ()) -> bool:
    """COMMAND is measured again: one measured elsewhere or before contexts were recorded (a pass in a throwaway
    checkout is none in the user's folder); a `brief` entry, which says what the folder was like at one plan and is no
    base for any comparison (kept, a check moved to --quick-check was never measured in full, and one put right still
    read as failing: found 2026-12-10); a check in FULL, the plan's other checks, which only a `brief` entry
    measures (an entry from when it was a quick check was read as the start, found in review); one that left files
    behind, until it leaves none; and one skipped for an edited folder, which may be clean now."""
    context = "apart" if command in apart else "checks"
    entry = record[context].get(command)
    return bool(command in full or not isinstance(entry, dict) or entry.get("where") != START_WHERE[context]
                or entry.get("brief") or entry.get("changed") or entry.get("edited"))


def brief_start_check(folder: Path, command: str, log: Path, output_dir: str, root: Path,
                      links: "set[bytes] | tuple[bytes, ...]", deadline: "list[float | None]",
                      busy: bool = False) -> "dict[str, Any]":
    """One of the plan's other checks, measured within what is left of the FULL_START_TIMEOUT span that ends at
    DEADLINE[0] (`time.monotonic`; set by the first of them, so the quick checks before take none of it), or skipped
    when less than a second is left: a `brief` entry either way. The span holds the read of the folder before the check
    and its run; the kill of one cut short comes past it, and so may the read of the folder after it, by at most
    LATE_READ_FLOOR (`start_check`), and, for one that left files, `note_left`'s read by at most LEFT_READ_TIMEOUT,
    which bound when the next one starts."""
    if deadline[0] is None:
        deadline[0] = time.monotonic() + FULL_START_TIMEOUT
    elif deadline[0] - time.monotonic() < 1:
        return {"skipped": FULL_SPENT, "brief": True}
    return {**start_check(folder, command, log, output_dir, root, links, FULL_START_TIMEOUT, deadline[0], busy=busy),
            "brief": True}


def start_log(logs: Path, head: str, command: str, context: str) -> Path:
    """The log of COMMAND's start measurement in CONTEXT: named by the command and where it ran, so one measured again
    writes over its own log, never over another's."""
    return logs / ("start-%s-%s%s.log" % (head[:12], hashlib.sha256(command.encode()).hexdigest()[:10],
                                          "-apart" if context == "apart" else ""))


def probe_entry(probe: "dict[str, Any]", command: str, folder: Path, root: Path, links: "set[bytes] | tuple[bytes, ...]",
                log: Path) -> "dict[str, Any]":
    """COMMAND measured in FOLDER as PROBE's plan will run it: a gate with the gates' own output folder, which a
    candidate's checks never see (`run_gate_commands` runs the gates on their own); one of the plan's other checks
    briefly, and never with --symlink LINKS into the user's folders (LINKED_FULL, LINKED_GATE: `brief`, so no reader
    takes the skip as a base and the next plan measures it again). A full check that fails while a quick check of
    this plan did not run (PROBE's "quick_absent") is not judged (QUICK_ABSENT)."""
    full = command in probe["full"]
    if links:  # only a throwaway checkout has them, and only gates and full checks are measured there
        return {"skipped": LINKED_FULL if full else LINKED_GATE, "brief": True}
    gate_only = command in probe["apart"] and not full
    output_dir = probe["gate_output"] if gate_only else probe["output"]
    # An isolated plan's checkout is nobody's folder to edit: only the project folder is measured busy.
    busy = bool(probe.get("busy")) and folder == probe["project"]
    if not full:
        return start_check(folder, command, log, output_dir, root, links, busy=busy)
    entry = brief_start_check(folder, command, log, output_dir, root, links, probe["deadline"], busy)
    if entry.get("exit") and probe["quick_absent"]:
        entry["skipped"] = QUICK_ABSENT  # its exit and what it left stay: the plan still refuses one that wrote
    return entry


def folder_entry(previous: "dict[str, Any]", entry: "dict[str, Any]", base_log: "Path | None") -> "dict[str, Any]":
    """What the project folder's record holds for a check measured as ENTRY over PREVIOUS. BASE_LOG is given for a
    quick check run again only for its output (`start_checks`), which logged apart: one that ended is the base now,
    its log moved over BASE_LOG; one skipped keeps the base it measured, with what it left this time, which the plan
    reports and refuses (`wrote`). What a check left in the folder is still there: its entry stands until the folder
    is clean again."""
    if base_log is not None and "skipped" not in entry and entry.get("log"):
        os.replace(entry["log"], base_log)
        entry["log"] = str(base_log)
    if previous.get("changed") and entry.get("edited"):
        return previous
    if base_log is not None and "skipped" in entry:
        return {**previous, **{key: entry[key] for key in ("changed", "tracked") if entry.get(key)}}
    return entry


def measure_start(probe: "dict[str, Any]", command: str, folder: Path, root: Path,
                  links: "set[bytes] | tuple[bytes, ...]" = ()) -> "dict[str, Any]":
    """COMMAND measured in FOLDER, the project's own or a throwaway checkout's under ROOT, and recorded in PROBE's
    record under that context; what it left in the folder is noted (`note_left`). A probe in the project folder is
    marked pending in the checkout's record before it starts and cleared once the folder is read after it, so one cut
    short (`plus_pending`) leaves a refusal behind rather than an edited folder nobody accounts for."""
    context = "checks" if folder == probe["project"] else "apart"
    record = probe["record"]
    previous = record[context].get(command) or {}
    log = start_log(probe["logs"], record["head"], command, context)
    # A quick check run again only for its output (`start_checks`) logs apart: its base's log stays as it was
    # unless the run ends, so a rerun cut short keeps the failure it measured with its own evidence (found in review).
    rerun = context == "checks" and not stale_start(record, command, probe["apart"], probe["full"])
    marked = context == "checks"
    if marked:
        plus_pending(probe["leftovers"], probe["run"], command)
        write_leftovers(probe["project"], probe["run"], probe["leftovers"])
    entry = probe_entry(probe, command, folder, root, links, log.with_name(log.stem + "-rerun.log") if rerun else log)
    entry["where"] = START_WHERE[context]
    if "skipped" in entry and command not in probe["apart"] and command not in probe["full"]:
        probe["quick_absent"] = True  # what it leaves for the full checks after it is not in this plan's output
    # A throwaway checkout is new at each plan: one edited there was edited by a command before it.
    if context == "apart":
        record[context][command] = entry
        return entry
    record[context][command] = folder_entry(previous, entry, log if rerun else None)
    if entry.get("changed"):
        note_left(probe["leftovers"], folder, root, command, probe["run"])
    minus_pending(probe["leftovers"], probe["run"], command)  # the folder was read after it, and what stands is named
    write_leftovers(probe["project"], probe["run"], probe["leftovers"])
    return record[context][command]


def drop_folder_entries(record: "dict[str, Any]", apart: "list[str] | tuple[str, ...]") -> bool:
    """Take out of RECORD's folder entries ("checks") each command of APART, measured apart now (a gate, an isolated
    plan's full check): such an entry is another role's, and a reader must not fall back to it (`start_entry`, the
    gates' `failing-before`). Whether any was taken out."""
    checks = record.get("checks")
    if not isinstance(checks, dict):
        return False
    dropped = False
    for command in apart:
        if command in checks:
            del checks[command]
            dropped = True
    return dropped


def forget_folder_entries(path: Path, apart: "list[str] | tuple[str, ...]") -> None:
    """`drop_folder_entries` on the record at PATH, whatever commit it is for, by a plan that measures nothing (its
    --base is not the folder's commit): a gate of a candidate built on a later commit still reads that record."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(record, dict) and drop_folder_entries(record, apart):
        atomic_write(path, json.dumps(record, indent=2))


def note_rewrites(probe: "dict[str, Any]", commands: "list[str]", isolated: bool) -> None:
    """Try each of COMMANDS, not measured since the project folder is edited, in a checkout of the starting commit, and
    name in its entry's "rewrites" what no candidate could take from it: the tracked files it changed, or for an
    ISOLATED plan every file. Its exit is no measurement: that checkout lacks what is installed in the folder.
    One that names the project by an absolute path stays untried: it would write in the user's folder from there.
    shortcut: a check that fails there for that before it writes is recorded as today, and its candidate ends dirty."""
    def tried(command: str, folder: Path, root: Path, links: "set[bytes] | tuple[bytes, ...]") -> "dict[str, Any]":
        log = start_log(probe["logs"], probe["record"]["head"], command, "apart")
        return probe_entry(probe, command, folder, root, links, log.with_name(log.stem + "-tried.log"))

    commands = [command for command in commands if not names_project(command, probe["project"])]
    for command, entry in start_apart(probe["run"], probe["project"], probe["record"]["head"], commands, tried).items():
        if entry.get("changed" if isolated else "tracked"):
            probe["record"]["checks"][command]["rewrites"] = entry["changed" if isolated else "tracked"]


def clear_start_output(probe: "dict[str, Any]", start: "TreeStart", into: Path) -> None:
    """Move the new files PROBE's checks wrote in the project folder since START to INTO, as each candidate's are
    (`clear_output`): an entry then names them as "moved", and as "changed" only what is still there, which refuses
    the plan. All at once and last, since the checks share the folder; files not known to be theirs stay."""
    run, project = probe["run"], probe["project"]
    wrote = [entry for entry in probe["record"]["checks"].values() if entry.get("changed")]
    if not wrote:
        return
    with suppress(OSError, ValueError):
        created = untracked_sources(project) - start.untracked
        output = check_output_of(run, {"path": str(project), "mode": "shared"}, created, start)
        moved = clear_output(run, project, output, start, into)
        if not moved:
            return
        for name in moved:
            probe["leftovers"]["left"].pop(name, None)
        for entry in wrote:  # before the folder is read again, which may fail: the files are gone from it either way
            entry["moved"], entry["into"] = capped(moved), str(into)
        left = [shown(os.fsdecode(name)) for name in pending_changes(project, timeout=LEFT_READ_TIMEOUT)[:8]]
        for entry in wrote:
            if left:
                entry["changed"] = left
            else:
                del entry["changed"]


def start_checks(run: Path, project: Path, commands: "list[str]", onto: "str | None" = None,
                 apart: "list[str] | tuple[str, ...]" = (), symlinks: "tuple[str, ...]" = (),
                 full: "list[str] | tuple[str, ...]" = (), clears: bool = False) -> "dict[str, Any]":
    """Each quick check, run once in PROJECT on the commit the run starts from, before any member's work: {command:
    {"exit": code, "log": path, "digest": d} or {"skipped": why}} under that commit's id. The commands in APART (the
    gate's, and an isolated plan's other checks) run in a checkout of that commit of their own, as a gate or an
    isolated candidate runs them, never in the user's folder, and so whatever that folder holds. The file keeps each
    context's entries apart ("checks": the folder, "apart": the checkout), each naming its own (`where`), so a command
    measured in one is measured again for the other; what is returned is the entry of each command where this plan
    measures it. A failure found here is the repository's, not the run's, and is known before a worker
    spends a cycle on it. Seen live: a format check already failing on
    main cost a whole verification cycle, and a worker was given a file outside its piece to get past it.
    The commands in FULL (the plan's other checks) share FULL_START_TIMEOUT: enough to fail at once, not to pass. Their
    entries carry "brief": a warning for the plan, never the base a candidate's failure is compared with
    (`started_failing`), since the folder may have been put right since and nothing measures it again. One that would
    run with the --symlink links is not run (LINKED_FULL), nor is a gate (LINKED_GATE).
    One run per commit, command and context, but for the quick checks of a plan with a full check to measure: they run
    again first, into this plan's output folder, as a candidate runs them before its full checks.
    What an earlier measurement left in the folder is judged here, for every run in the checkout (`read_leftovers`).
    With CLEARS, a shared plan's, the new files these checks wrote there are moved out (`clear_start_output`).
    One skipped for an edited folder is tried in a checkout of the commit, for what it writes alone (`note_rewrites`)."""
    head, why = start_commit(project, onto)
    path = run / START_FILE
    if why:  # nothing measured stands for the base: not recorded under it, and asked again by the next plan
        forget_folder_entries(path, apart)
        return {"head": head, "checks": {command: {"skipped": why} for command in commands}}
    record = read_start_record(path, head)
    # Read once for the plan: every probe in the project folder is skipped while a member may be editing it.
    busy = bool(roster_claims(run)[0])
    drop_folder_entries(record, apart)
    root = (repository(project) or (project,))[0]
    leftovers = read_leftovers(project, run)
    settle_left(leftovers, project, root)
    logs = run / "checks"
    logs.mkdir(exist_ok=True)
    # One output folder for the candidate's checks, as `test` gives them one, and one for the gates, which run on
    # their own: what a check leaves there for the next is there on both sides, and only there.
    with tempfile.TemporaryDirectory(dir=run, prefix="start-output-") as output_dir, \
            tempfile.TemporaryDirectory(dir=run, prefix="start-output-") as gate_output:
        probe = {"project": project, "record": record, "logs": logs, "apart": apart, "full": full,
                 "output": output_dir, "gate_output": gate_output, "deadline": [None], "quick_absent": False,
                 "run": run, "leftovers": leftovers, "busy": busy}
        measure = functools.partial(measure_start, probe)
        # A full check is always measured again (`stale_start`), and in a fresh output folder: the quick checks before
        # it run again too, or what they leave there is missing and a check that reads it fails at the start alone.
        again = any(command not in apart or not symlinks for command in full)
        todo = [command for command in commands if stale_start(record, command, apart, full)
                or (again and command not in apart and command not in full)]
        before = None
        if clears:
            with tempfile.NamedTemporaryFile(dir=run, prefix="start-began-") as mark:
                before = tree_start(run, project, {"path": str(project), "mode": "shared"}, Path(mark.name))
        for command in todo:
            if command not in apart:
                measure(command, project, root)
        if before:
            clear_start_output(probe, before, moved_to(run / "check-output" / ("start-%s" % head[:12])))
        note_rewrites(probe, [c for c in todo if c not in apart and record["checks"][c].get("edited")], isolated=not clears)
        measured = start_apart(run, project, head, [c for c in todo if c in apart], measure, symlinks)
        record["apart"].update({command: {**entry, "where": "apart"} for command, entry in measured.items()})
    write_leftovers(project, run, leftovers)
    atomic_write(path, json.dumps(record, indent=2))
    return {"head": head, "checks": {command: record["apart" if command in apart else "checks"][command]
                                     for command in commands}}


def started_failing(run, candidate, project):
    """{command: log} of the quick checks that already failed on the commit CANDIDATE is built on. Nothing when no
    start was recorded, when it was another commit's, or when the project is no repository to name one. Each is read
    where CANDIDATE runs its checks (`start_contexts`)."""
    try:
        record = json.loads((run / START_FILE).read_text(encoding="utf-8"))
        contexts = start_contexts(candidate)
        entries = {command: start_entry(record, command, contexts)
                   for context in contexts for command in (record.get(context) or {})}
        failing = {command: entry.get("log") for command, entry in entries.items() if entry and entry.get("exit")}
        if not failing:
            return {}
        base = candidate.get("base") or git(project, "rev-parse", "HEAD").decode().strip()
        return failing if record.get("head") == base else {}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}


def started_runnable(run: Path, candidate: dict, project: Path) -> "set[str]":
    """The commands the commit CANDIDATE is built on could run: recorded at the start with any exit but the shell's
    own 126 and 127. Nothing when no start was recorded or it was another commit's, and nothing for a candidate that
    is not shared: the start is measured in the user's folder, and an isolated candidate's checkout lacks the tools
    and modules installed there, so a command that cannot run in it says nothing of the change."""
    if candidate.get("mode") != "shared":
        return set()
    try:
        record = json.loads((run / START_FILE).read_text(encoding="utf-8"))
        base = candidate.get("base") or git(project, "rev-parse", "HEAD").decode().strip()
        if record.get("head") != base:
            return set()
        # The folder's own entries alone: a run in a throwaway checkout says nothing of the user's folder.
        return {command for command, entry in record["checks"].items()
                if entry.get("where") == "folder" and "exit" in entry and entry["exit"] not in (126, 127)}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return set()


SCRIPT_RUNNERS = re.compile(r"(?:ba|da|k|z)?sh|python[0-9.]*|node|ruby|perl")  # `RUNNER file`: the file is run
SHELL_SYNTAX = re.compile(r"[|&;<>()$`*?\[{~\n\\]")  # past one plain word, which file runs is not read


def invoked_file(command: str) -> "tuple[str, bool] | None":
    """(the file COMMAND runs, whether it runs it directly) for a plain command whose first word is a path (`./x`,
    `tools/x`) or a script runner given the file first (`sh x.sh`, `python3 tools/x.py`); None for anything else, a
    bare name looked up on PATH included."""
    if SHELL_SYNTAX.search(command):
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if not words or "=" in words[0]:
        return None
    if SCRIPT_RUNNERS.fullmatch(os.path.basename(words[0])) and len(words) > 1 and not words[1].startswith("-"):
        return words[1], False
    # A runner given no file is a path like any other: `./node` is the project's own file (found in review).
    return (words[0], True) if "/" in words[0] else None


def removed_by_candidate(candidate: dict, command: str) -> bool:
    """Whether CANDIDATE's own tree took away the file COMMAND runs (`invoked_file`), resolved from the candidate's
    project folder: a file its base commit tracks is gone from it (deleted or renamed), or, run directly, lost the
    executable bit the base records. False whenever that is not established."""
    found = invoked_file(command)
    top = repository(Path(candidate["path"])) if found else None
    if top is None:
        return False
    # A shared candidate records no base: it is the folder's HEAD, as `started_runnable` reads it.
    base = candidate.get("base") or os.fsdecode(
        (git(top[0], "rev-parse", "--verify", "-q", "HEAD" + COMMIT_PEEL, optional=True) or b"").strip())
    if not base:
        return False
    word, direct = found
    name = os.path.relpath(os.path.normpath(os.path.join(candidate["path"], word)), str(top[0]))
    if name == os.curdir or name.split(os.sep)[0] == os.pardir:
        return False
    # Not optional: a lookup Git failed (no such tree) raises for `removed_by_change`'s note, where an empty answer
    # (no such path at the base) is the only one read as "not tracked".
    listed = git(top[0], "--literal-pathspecs", "ls-tree", "-z", base, "--", name)
    mode = listed.split(b" ", 1)[0]
    if mode not in (b"100644", b"100755", b"120000"):
        return False  # not tracked at the base as a file: nothing of the candidate's was taken away
    try:
        now = os.lstat(top[0] / name)
    except FileNotFoundError:
        return True
    except OSError:  # NotADirectoryError and the like: unreadable, so not established
        return False
    return direct and mode == b"100755" and stat.S_ISREG(now.st_mode) and not now.st_mode & stat.S_IXUSR


def removed_by_change(results: "list[dict]", runnable: "set[str]", candidate: dict) -> None:
    """Mark as a failure of the work (`exit`) each result that could not run though the starting commit ran its
    command (RUNNABLE) and CANDIDATE's own tree took away the file it runs (`removed_by_candidate`). As infrastructure
    it was "not a rejection of anyone's work", and a rerun only repeated it (found 2026-12-10: a worker's `git mv` of
    the test script). A matching start alone shows nothing: a tool uninstalled since gives the same 127."""
    for result in results:
        if result["reason"] != "cannot-run" or result["command"] not in runnable:
            continue
        try:
            taken = removed_by_candidate(candidate, result["command"])
        except (OSError, ValueError) as error:  # Git or the file could not be read: the cause stays unknown
            note = f"note: whether the candidate took away what {result['command']!r} runs is unknown: {error}"
            # The detached waiter's stderr goes nowhere: the result's log, which its post names, is read.
            try:
                with open(result["log"], "a", encoding="utf-8") as log:
                    log.write("\n" + note + "\n")
            except (OSError, TypeError, KeyError):  # no log to write to (None or unwritable)
                print(note, file=sys.stderr)
            continue
        if taken:
            result["reason"] = "exit"


def positive_timeout(raw, name):
    try:
        timeout = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a positive number") from None
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"{name} must be a positive number")
    return timeout


def untracked_sources(project: Path, *, deadline: "float | None" = None) -> "set[bytes]":
    """The untracked files that are source: of PROJECT's repository, named from its root; or, when PROJECT is none, of
    each one it holds, and every file outside them, named from PROJECT. DEADLINE bounds the Git calls (`time_left`)."""
    found = repository(project, deadline=deadline)
    if found is not None:
        return set(new_sources(found[0], not_source(found, deadline=deadline), deadline=deadline))
    held = held_repositories(project, deadline=deadline)
    names = outside_files(project, held, deadline=deadline)
    for folder in held:
        home = project / folder
        names |= {os.fsencode(folder) + b"/" + name for name in new_sources(home, held_skip(home, deadline=deadline), deadline=deadline)}
    return names


def held_skip(home: Path, *, deadline: "float | None" = None) -> "list[list[bytes]]":
    """What the fingerprint leaves out of HOME, a repository the project folder holds: linked worktrees. Its own .swarm
    folder is the user's, as the fingerprint reads it."""
    return linked_worktrees(home, deadline=deadline)


def check_limits(run: Path, commands: "list[str]", timeout_arg: "str | None" = None) -> "tuple[list[tuple[float, str]], float]":
    """([(seconds the command may take, where that figure is from) for each of COMMANDS], seconds the whole attempt may
    take). The user's own figure wins: the flag, the run's policy, the environment; then what the command took before
    (`limit_of`). The attempt has at least the limits' sum, so that a check is ended at its own limit and not at its
    neighbours' expense."""
    given = next(((raw, name) for raw, name in (
        (timeout_arg, "--timeout"), (policy_of(load_state(run))["check_timeout"] or None, "check_timeout"),
        (os.environ.get("SWARM_VERIFY_TIMEOUT", "").strip() or None, "SWARM_VERIFY_TIMEOUT")) if raw is not None), None)
    if given:
        limits = [(positive_timeout(*given), given[1])] * len(commands)
    else:
        known = known_checks(str(run))
        limits = [limit_of(command, known, DEFAULT_CHECK_TIMEOUT) for command in commands]
    whole = os.environ.get("SWARM_VERIFY_ATTEMPT_TIMEOUT", "").strip()
    return limits, (positive_timeout(whole, "SWARM_VERIFY_ATTEMPT_TIMEOUT") if whole
                    else max(DEFAULT_ATTEMPT_TIMEOUT, sum(seconds for seconds, _ in limits)))


def longest(limits: "list[tuple[float, str]]") -> float:
    """What a replay of the checks on another commit may take for each."""
    return max((seconds for seconds, _ in limits), default=DEFAULT_CHECK_TIMEOUT)


def attempt_logs(run, candidate):
    """(logs folder, attempt number, output folder) for one run of CANDIDATE's checks. Under the run folder, so inside
    the project's .swarm folder: never in the candidate's checkout, where the fingerprint would read them, and never
    staged by `commit`. An earlier attempt's logs stay."""
    logs = run / "checks"
    logs.mkdir(exist_ok=True)
    number = reserve(logs, candidate["candidate"]) if candidate["checks"] else None
    output_dir = run / "check-output" / f"{candidate['candidate']}-attempt{number:02d}" if number is not None else None
    if output_dir is not None:
        output_dir.mkdir(parents=True)
    return logs, number, output_dir


def exit_reason(code):
    """Why a check that ended with CODE failed, or None for a pass. 126 and 127 are the shell's own: the command
    could not be run, or was not found."""
    if code == 0:
        return None
    if code in (126, 127):
        return "cannot-run"
    return "exit" if code > 0 else "signal"


def run_one(command, cwd, log, limit, output_dir, on_start, detached):
    """(exit code or None, reason) of COMMAND run once with its output in LOG. A process that cannot start is a
    result only for detached checks; for `test` it stays the error it was."""
    try:
        with log.open("wb") as output:
            code = run_check(command, cwd, limit, output, output_dir=output_dir, on_start=on_start)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except CheckOutputLimit:
        return None, "output-limit"
    except OSError:
        if not detached:
            raise
        return None, "spawn-error"
    return code, exit_reason(code)


def abort_note(reason, timeout, remaining):
    """What `test` says of a check it cut short, or None."""
    if reason == "timeout":
        return f"timed out after {timeout:g}s" if timeout <= remaining else "timed out at the attempt deadline"
    if reason == "output-limit":
        return f"output exceeded {MAX_CHECK_OUTPUT >> 20} MiB"
    return None


def show_check(log, returncode, note, elapsed):
    """What `test` prints of one check that ran: its end, and the lines of its log worth reading."""
    size, count = log.stat().st_size, lines_in(log)
    hits = failure_lines(log) if returncode != 0 else []
    header = "\n".join(f"line {lineno}: {text}" for lineno, text in hits)
    header_bytes = len(header.encode()) + (1 if header else 0)
    if returncode != 0:
        shown_lines, tail = excerpt(log, count, FAIL_LINES, max(0, FAIL_BYTES - header_bytes))
    elif count <= WHOLE_LINES and size <= WHOLE_BYTES:
        shown_lines, tail = excerpt(log, count, WHOLE_LINES, WHOLE_BYTES)
    else:
        shown_lines, tail = excerpt(log, count, PASS_LINES, PASS_BYTES)
    print("%s in %.1fs, %d lines (%d bytes) of output, log: %s" % (
        note.capitalize() if returncode is None else f"Exit {returncode}", elapsed, count, size, log), flush=True)
    if header:
        sys.stdout.buffer.write(header.encode() + b"\n")
        sys.stdout.buffer.flush()
    if tail:
        # As bytes: the output may hold what the terminal's encoding cannot.
        sys.stdout.buffer.write(tail.encode() + b"\n")
        sys.stdout.buffer.flush()
    if returncode != 0:
        print(f"(the last {shown_lines} of {count} lines; Grep the log for the rest, then Read the lines you need: {log})",
              flush=True)


NOT_RUN = ("deadline", "skipped")  # the reasons of a check that never ran, and so has no log and no exit
STOPS = (*FAILING, "timeout")  # the reasons after which nothing still to run can pass the candidate


def placed(results: "list[dict]", verdicts: "dict[int, tuple]") -> "dict[int, tuple]":
    """VERDICTS, which `same_on_base` gives by place among the checks that ran (`ran_of`), by place in RESULTS."""
    ran = [index for index, result in enumerate(results) if result["reason"] not in NOT_RUN]
    return {ran[at]: verdict for at, verdict in verdicts.items()}


def files_in(folder):
    """(name, size, last change) of everything under FOLDER: two of them differ once something was written there."""
    found = set()
    for home, folders, files in os.walk(folder):
        for name in (*folders, *files):
            path = os.path.join(home, name)
            try:
                info = os.lstat(path)
            except OSError:  # gone since it was listed
                continue
            found.add((path, info.st_size, info.st_ctime_ns))
    return found


def run_checks(candidate, logs, number, output_dir, limits, deadline, on_start=None, *, detached=False, on_step=None,
               on_result=None, kept=(), order=None, stop=False):
    """Each of CANDIDATE's checks run once in its checkout, each for at most its place in LIMITS (`check_limits`), in the
    candidate's order or in ORDER, places in it, until DEADLINE: (results in the candidate's order, {index: what cut that
    check short}). With STOP the ones after a check that failed (STOPS) are not run: `skipped`. A result is {command, class, exit, ran_at (when it started), seconds, log, reason}, reason None for a pass, and of a DETACHED run
    `left`, for a candidate with final checks, what it left for a later one (`left_between`), and
    `output` when the check wrote in OUTPUT_DIR, or files that were then moved out of the checkout: a later one may
    read them and no other run has them. ON_START is called
    with each check's process as it starts and with None as it ends, ON_STEP with each check's index and its turn before it, ON_RESULT with its result. DETACHED prints nothing: `test` shows each one.
    KEPT holds, by index, the result an earlier run of the same files left, or None: a check that has one is not run
    (`reused`, when it is another candidate's run, names that one)."""
    aborted, stopped = {}, False
    commands, classes = candidate["checks"], candidate["classes"]
    results: "list[dict[str, Any]]" = [{} for _ in commands]  # each is filled in its turn
    held = set()  # the output folder is new to this run
    places = {}
    if detached and candidate.get("final_checks"):  # `final_on_start` alone asks
        checkout = Path(candidate.get("worktree") or (repository(Path(candidate["path"])) or (candidate["path"],))[0])
        places = setup_roots(checkout, output_dir, Path(candidate["project"]), candidate.get("symlinks") or ())
    around = folder_state(places) if places else None
    for turn, index in enumerate(range(len(commands)) if order is None else order, 1):
        command, (timeout, limit_from) = commands[index], limits[index]
        if index < len(kept) and kept[index]:
            results[index] = kept[index]
            continue
        remaining = deadline - time.monotonic()
        if stopped or remaining <= 0:
            results[index] = {"command": command, "class": classes[index], "exit": None, "seconds": 0, "log": None,
                              "reason": "deadline" if remaining <= 0 else "skipped"}
            continue
        if not detached:
            print(f"$ {command}", flush=True)
        log = logs / log_name(candidate["candidate"], number, index + 1)
        started, ran_at = time.monotonic(), time.time()
        if on_step is not None:
            on_step(index, turn)
        returncode, reason = run_one(command, candidate["path"], log, min(timeout, remaining), output_dir, on_start, detached)
        elapsed = time.monotonic() - started
        if on_start is not None:
            on_start(None)
        note = abort_note(reason, timeout, remaining)
        if note:
            aborted[index] = note
        if not detached:
            show_check(log, returncode, note, elapsed)
        result = results[index] = {"command": command, "class": classes[index], "exit": returncode, "ran_at": ran_at, "seconds": round(elapsed, 3),
                                   "log": str(log) if log.exists() else None, "reason": reason}
        if reason == "timeout" and timeout <= remaining:  # at its own limit, not at the attempt's end
            result.update(limit=round(timeout, 3), limit_from=limit_from)
        if detached and (now := files_in(output_dir)) != held:
            result["output"], held = True, now
        if places:
            earlier, around = around, folder_state(places)
            result["left"] = left_between(places, earlier, around)
        if on_result is not None:
            on_result(result)
        stopped = stop and reason in STOPS
    return results, aborted


def as_ran(results: "list[dict[str, Any]]") -> "list[dict[str, Any]]":
    """RESULTS in the order their checks ran, or as given when that is not on record: one that a version which kept no time
    left has no `ran_at`. It need not be the plan's order (`cheap_first`, a result kept from an earlier run), and what
    one check wrote last is what the next one reads."""
    if not all("ran_at" in result for result in results if result["reason"] not in NOT_RUN):
        return results
    return sorted(results, key=lambda result: result.get("ran_at", math.inf))


def ran_of(results):
    """(command, exit code, log) of each check that ran, as the baseline comparison reads them. One that could not start
    may have no log, and no exit either, which ends the comparison before it."""
    return [(result["command"], result["exit"], Path(result["log"] or os.devnull)) for result in results if result["reason"] not in NOT_RUN]


def note_result(run: Path, candidate: "dict[str, Any]", result: "dict[str, Any]") -> None:
    """The `check-result` event of one check of CANDIDATE that ran, which its next limit and order are read from.
    `recovered`: it failed before on these same files, and passed."""
    before = {one.get("command") for one in (candidate.get("check") or {}).get("failed_before") or ()}
    event(run, "check-result", candidate=candidate["candidate"], recovered=result["reason"] is None and result["command"] in before,
          **tier_field(candidate.get("check")), **{key: result.get(key) for key in ("command", "class", "exit", "seconds", "reason", "output", "limit", "limit_from")})

def test_candidate(run, project, identifier, verifier, timeout_arg=None):
    verifier = verifier.lstrip("@").lower()
    started_attempt = time.monotonic()
    timing = os.environ.get("SWARM_VERIFY_TIMINGS") == "1"

    attempt = uuid.uuid4().hex
    with board_lock(run):
        candidate = candidate_for(run, project, identifier)
        limits, attempt_timeout = check_limits(run, candidate["checks"], timeout_arg)
        deadline = started_attempt + attempt_timeout
        if "check" in candidate:
            raise ValueError("candidate %s's checks run detached (state %s): review it and post your verdict; test runs "
                             "nothing here" % (identifier, (candidate["check"] or {}).get("state")))
        active_verifier(run, verifier)
        if candidate.get("accepted"):
            raise ValueError("this candidate was accepted; prepare a new candidate to test again")
        check_inputs(run, candidate)  # before anything is cleared: a test that cannot run voids nothing
        passed_by = candidate.get("verified_by")
        if passed_by and passed_by != verifier and pass_holds(candidate) and exact_holds(candidate):
            # Every verifier is sent the same candidate. A second test would take the pass from the verifier that
            # earned it before that one has posted its line, which the board then refuses as no longer its own.
            claimed = pass_claims(run, candidate, verifier)
            if not claimed and joins_pass(run, candidate, verifier):
                print(f"Candidate {identifier}: its checks passed for @{passed_by}, and nothing it holds has changed since, so "
                      "nothing was re-run. This run takes a pass from each verifier (each_verifier=on): finish your own review, "
                      f"then post your verdict on {identifier} {candidate.get('commit') or candidate.get('digest')}")
                state = load_state(run)
                state["members"][verifier]["tested"] = identifier  # a verdict that names none answers this one
                save(run, state)
                return
            if not claimed:
                print(f"Candidate {identifier} already passed: @{passed_by} verified it, and nothing it holds has changed since. "
                      "Nothing was run. This is no result of yours: post no verdict on it, only what your own review finds")
                return
            if claimed == "heir":
                # Its verifier was replaced before it posted the verdict: the result is preserved and this one carries it.
                print(f"Candidate {identifier} already passed: @{passed_by} verified it and you hold its place, so nothing was "
                      f"re-run. Post your verdict pass for {identifier} {candidate.get('commit') or candidate.get('digest')} "
                      "yourself: the pass becomes yours")
                # The candidate comes with the pass: a verdict of this verifier's that names none answers this one, as it
                # would after a `test` that ran here, rather than whichever candidate is on the table by then.
                state = load_state(run)
                state["members"][verifier]["tested"] = identifier
                save(run, state)
                return
            # `orphan`: the verifier that gave the pass left with nobody to take its place, so no verdict acceptance
            # would take can be posted. Fall through and run the checks here: the pass this verifier records is the one
            # acceptance then reads.
        # Every file as it is while the checks run: the candidate's own digest reads a clean submodule of an isolated
        # checkout as its commit, so checks that filled one in, with files the landed commit will not bring, went unseen.
        symlinks = candidate.get("symlinks") or ()
        exact = candidate.get("exact") or (source_digest(Path(candidate["path"]), skip_untracked=symlinks, link_from=candidate.get("project"))
                                           if candidate["mode"] == "isolated" else None)
        if exact is not None and source_digest(Path(candidate["path"]), skip_untracked=symlinks,
                                               link_from=candidate.get("project")) != exact:
            raise ValueError("the candidate's checkout changed since it was prepared (a submodule filled in or emptied?); "
                             "prepare and test a new candidate")
        candidate.pop("verified_by", None)
        candidate.pop("verifier_active", None)  # the last pass's: a record naming no verifier holds no flag either
        candidate.pop("verifiers", None)
        candidate.pop("waived", None)  # the last attempt's: this one says anew what it waives
        candidate["attempt"] = attempt
        save_candidate(run, candidate)
        # The candidate this verifier is testing, until it posts a verdict on it: a verdict that names none answers
        # this one, even once another candidate has replaced it.
        state = load_state(run)
        state["members"][verifier]["tested"] = identifier
        save(run, state)
        start = tree_start(run, project, candidate, run / "verification.json") if candidate["checks"] else None

    work = Path(candidate["path"])
    untracked_before = start.untracked if start else set()
    started_checks = time.monotonic()
    if timing:
        print(f"Verification setup and source validation: {started_checks - started_attempt:.2f}s")
    logs, number, output_dir = attempt_logs(run, candidate)
    results, aborted = run_checks(candidate, logs, number, output_dir, limits, deadline,
                                  on_result=functools.partial(note_result, run, candidate))
    failed = [f"{result['command']} (not run: attempt deadline reached)" for result in results if result["reason"] == "deadline"]
    waived, ran = [], ran_of(results)
    # The base is asked only once every check has run here: its replay of the earlier checks may write what a later
    # check reads outside the checkout. Once for the attempt, however many checks failed.
    verdicts = (same_on_base(run, project, candidate, ran, longest(limits), deadline, output_dir)
                if candidate.get("baseline") else {})
    # A quick check that failed before the run began fails here for the repository's reason, perhaps with one of the
    # candidate's on top: named apart, by the record of the commit this candidate is built on, and never waived by it.
    before = started_failing(run, candidate, project)
    for index, (command, returncode, log) in enumerate(ran):
        if index in aborted:
            failed.append(f"{command} ({aborted[index]})")
        elif returncode and command in before and not verdicts.get(index, (False,))[0]:
            print("$ %s\nFailed before the run began too, on the commit this candidate is built on (log: %s): compare that "
                  "log with this one, and reject a worker only for what is new here" % (command, before[command]), flush=True)
            failed.append(f"{command} (already failing on the starting commit: {before[command]})")
        elif index in verdicts:
            same, why = verdicts[index]
            print("$ %s\n%s: %s" % (command, "Waived, as no failure of the candidate's" if same else "Not waived", why),
                  flush=True)
            (waived if same else failed).append(command)
        elif returncode:
            failed.append(command)
    if start and output_dir is not None and candidate["mode"] == "shared":
        # Whatever the checks exited: a file left here is in the way of the next candidate too.
        with suppress(OSError, ValueError):  # not known to be the checks' own: they stay, and are named below
            created = untracked_sources(work) - untracked_before
            moved = clear_output(run, project, check_output_of(run, candidate, created, start), start, moved_to(output_dir))
            if moved:
                print("The checks wrote new files in the checkout (%d): %s. They are no part of the candidate, and were removed from it: they are in %s"
                      % (len(moved), paths_said(capped(moved)), moved_to(output_dir)))
    started_validation = time.monotonic()
    if timing:
        print(f"Verification checks and baseline replay: {started_validation - started_checks:.2f}s")
    if failed:
        # Every check ran: a cycle that stops at the first failure hides the rest until the next candidate.
        raise ValueError("verification failed: " + "; ".join(failed))
    probed = (revert_probe(run, project, candidate, longest(limits), deadline, probe_log(logs, identifier, number))
              if candidate.get("revert_probe") else None)

    with board_lock(run, patient=True):
        # Before the candidate is read: a rejection cut short while the checks ran is completed here, and withdraws
        # this attempt as it would have. Read first, the attempt it withdrew was published as a pass.
        load(run)
        candidate = candidate_for(run, project, identifier)
        if candidate.get("attempt") != attempt:
            raise ValueError("the verification attempt was withdrawn or superseded")
        active_verifier(run, verifier)
        if candidate["checks"]:
            created = sorted(untracked_sources(work) - untracked_before)
            if created:
                names = ", ".join(shown(os.fsdecode(name)) for name in created[:8])
                more = f" and {len(created) - 8} more" if len(created) > 8 else ""
                raise ValueError(f"verification checks left new untracked files: {names}{more}. "
                                 "Remove the generated files. Prepare a candidate with checks that write to "
                                 "$SWARM_VERIFY_OUTPUT_DIR or clean up before exit, or add a targeted ignore rule.")
        check_inputs(run, candidate)
        if exact is not None and source_digest(Path(candidate["path"]), skip_untracked=symlinks,
                                               link_from=candidate.get("project")) != exact:
            raise ValueError("the checks changed files in the candidate's checkout (a submodule they filled in or emptied?), "
                             "so what they read is not what the commit holds; prepare and test a new candidate")
        candidate.update(pass_record(load_state(run), verifier))
        if waived:
            candidate["waived"] = waived
        if probed:
            candidate["revert_probe"] = probed
        save_candidate(run, candidate)
    if timing:
        print(f"Verification final source validation: {time.monotonic() - started_validation:.2f}s")
    if waived:
        print("Failing on the base in the same way, and so waived; name each in your report: " + "; ".join(waived))
    if candidate.get("allowed"):
        print("Allowed by the coordinator at prepare, past the diff guards; name each in your report: "
              + "; ".join(candidate["allowed"]))
    if revert_note(candidate):
        print(revert_note(candidate))
    print(f"VERIFIED {identifier} {candidate['commit'] or candidate['digest']}")


# Detached checks (`checks`): the board's waiter runs a candidate's checks with no verifier, and the outcome is a field
# of the candidate's record, `check`, which the board reads. Nothing here reads what a check printed.
RUNNING_FILE = ".checks-running.json"  # the process running a candidate's checks, for the board to stop it by
RETRIED = ("spawn-error", "lock-wait")  # causes worth one more try; every other one is final
OUTCOMES = (("infrastructure", ("cannot-run", "spawn-error")),
            ("code-failure", ("exit", "signal", "output-limit", "failing-before")),
            ("timeout", ("timeout", "deadline")),  # most decisive first
            ("infrastructure", ("skipped",)))  # never green while one is unrun, whatever stopped it


class Stale(Exception):
    """The checks are no longer this process's to record (another token, another state, another candidate, a closed
    run): exit 3, and nothing written."""


def interrupted(number, _frame):
    raise SystemExit(128 + number)


def settle(results, verdicts, before):
    """Mark each failed result the baseline waived (VERDICTS, as `same_on_base` gives them), or that failed on the
    starting commit too (BEFORE, as `started_failing` gives it), as `test` tells them apart.

    BEFORE is read off the start record, which knows the command and its exit, never which test failed: `start_log`
    here says the same command failed there, not that it failed the same way, so it carries no `start_same` and the
    board's route post treats it as unmeasured (one that was compared sets `start_same` in `same_on_start`)."""
    for index, result in enumerate(results):
        if result["reason"] not in ("exit", "signal", "cannot-run"):
            continue
        if verdicts.get(index, (False,))[0]:
            result["reason"] = "waived"
        elif result["command"] in before:
            result["reason"], result["start_log"] = "failing-before", before[result["command"]]


def outcome(results, cause=None):
    """(state, reason) of a run of the checks: CAUSE, a reason of the whole run, makes it infrastructure; otherwise
    infrastructure > code-failure > timeout > green, the reason that of the first result of the winning kind."""
    if cause:
        return "infrastructure", cause
    for state, reasons in OUTCOMES:
        first = next((result["reason"] for result in results if result["reason"] in reasons), None)
        if first:
            return state, first
    return "green", None


def failing_class(results):
    return next((result["class"] for result in results if result["reason"] not in (None, "waived", "skipped")), None)


def check_event(run, candidate):
    check = candidate["check"]
    seconds = check["finished"] - check["started"] if check.get("finished") and check.get("started") else None
    event(run, "check", candidate=candidate["candidate"], state=check["state"], token=check["token"], seconds=seconds,
          reason=check.get("reason"), tries=check.get("tries"), **tier_field(check),
          **{"class": failing_class(check.get("results") or [])})


def checks_in(run, project, identifier, token, state):
    """The candidate whose checks are TOKEN's and in STATE, read under the board's lock; Stale otherwise."""
    try:
        candidate = candidate_for(run, project, identifier)
    except (FileNotFoundError, ValueError) as error:
        raise Stale(str(error)) from None
    if load_state(run).get("closed"):
        raise Stale(RUN_CLOSED)
    check = candidate.get("check")
    if not isinstance(check, dict) or check.get("token") != token:
        raise Stale("the checks of candidate %s are no longer token %s" % (identifier, token))
    if check.get("state") != state:
        raise Stale("the checks of candidate %s are %s, not %s" % (identifier, check.get("state"), state))
    return candidate


def mark_running(run, identifier, token, process, step=None):
    """Who runs the checks: this process, the waiter's session it is in, and the running check's own group. STEP names
    the check that runs, for the person who watches: its place, how many there are, its command and its start."""
    atomic_write(run / RUNNING_FILE, json.dumps({"candidate": identifier, "token": token, "pid": os.getpid(), "step": step,
                                                 "pgid": os.getpgid(0), "check_pgid": None if process is None else process.pid}))


def unmark_running(run, token):
    """Remove the file only while it is this process's own: a duplicate run of the same token that came to nothing
    leaves the one that runs alone."""
    path = run / RUNNING_FILE
    try:
        mark = json.loads(path.read_text(encoding="utf-8"))
        if mark.get("token") == token and mark.get("pid") == os.getpid():
            path.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def conclude(run, candidate, state, reason, results, **found):
    """Record how a run of CANDIDATE's checks ended, under the board's lock: STATE, or for a cause worth one more try
    on the first, the checks queued again under a fresh token. FOUND is what the board's post names: `changed`
    (`tree_changes`), `output` (`capped`) and `moved` (`capped`, and the folder `into`), each left out when empty.
    The exit code: 0, or 4 for queued again."""
    check = candidate["check"]
    check.update({key: value for key, value in found.items() if value})
    if state == "infrastructure" and reason in RETRIED and check.get("tries", 1) < 2:
        check.update(state="queued", tries=2, token=uuid.uuid4().hex, results=[], reason=reason, started=None, finished=None)
    else:
        check.update(state=state, reason=reason, results=results, finished=time.time())
        flaky = flaky_checks(check, results, known_checks(str(run)))
        if flaky:
            check["flaky"] = flaky
        for one in flaky:
            event(run, "flaky", candidate=candidate["candidate"], **one)
        check.pop("kept", None)  # part of the results now
    save_candidate(run, candidate)
    check_event(run, candidate)
    print(json.dumps({"candidate": candidate["candidate"], "token": check["token"], "state": check["state"],
                      "reason": check["reason"]}))
    return 4 if check["state"] == "queued" else 0


def dirty(candidate, untracked_before, besides=()):
    """Whether the checks changed what they read: new untracked sources, another commit, or other files. BESIDES names
    the untracked files a shared candidate's checks wrote, judged apart (`check_output_of`)."""
    work, isolated = Path(candidate["path"]), candidate["mode"] == "isolated"
    if untracked_sources(work) - untracked_before - set(besides):
        return True
    if isolated and git(work, "rev-parse", "HEAD").decode().strip() != candidate["commit"]:
        return True
    symlinks = candidate.get("symlinks") or ()
    if source_digest(work, pointers=isolated, skip_untracked=symlinks,
                     link_from=candidate.get("project"), besides=besides) != candidate["digest"]:
        return True
    if symlink_digest_changed(candidate):
        return True
    return candidate.get("exact") is not None and source_digest(work, skip_untracked=symlinks,
                                                                link_from=candidate.get("project")) != candidate["exact"]


CHANGED_MOST = 20  # the paths a check's record names of the ones that differ, beside their count


def capped(names: "list[str]") -> "dict[str, Any]":
    """NAMES as a check's record holds them: the first CHANGED_MOST, and how many there are."""
    return {"paths": names[:CHANGED_MOST], "count": len(names)} if names else {}


def tree_changes(run: Path, candidate: "dict[str, Any]", why: "str | None" = None) -> "dict[str, Any]":
    """What the files of a `dirty` CANDIDATE differ in from the ones it was prepared from, for the board's post
    (`capped`), with WHY when more is known than the paths say."""
    try:
        prepared, now = sources_of(run, candidate), {}
        if not isinstance(prepared, dict):
            raise ValueError("the files it was prepared from are not on record")
        source_digest(Path(candidate["path"]), entries=now, skip_untracked=candidate.get("symlinks") or (),
                      link_from=candidate.get("project"))
        names = sorted(name for name in prepared.keys() | now.keys() if prepared.get(name) != now.get(name))
        if not names and why is None:
            why = ("the --symlink dependencies changed" if symlink_digest_changed(candidate)
                   else "no file differs now: the checkout is on another commit, or what changed was put back")
    except (OSError, ValueError) as error:
        names, why = [], why or str(error)
    return {**(capped(names) or {"paths": [], "count": 0}), "why": why}


class TreeStart(NamedTuple):
    """What the checkout held as a candidate's checks started: what they wrote is told from a writer's by it."""
    began: int  # the file system's own time of the start
    listed: int  # the clock's time as UNTRACKED was listed, comparable to a `turn-over` line's
    untracked: "set[bytes]"
    retired: "set[str]"  # the members already retired: one retired later may have written while the checks ran
    recorded: "set[str] | None"  # recorded check output that was there (`output_on_record`), which UNTRACKED leaves out


def tree_start(run: Path, project: Path, candidate: "dict[str, Any]", mark: Path) -> TreeStart:
    """What CANDIDATE's checkout holds now that its checks start, MARK being the file just written for that start."""
    retired = {name for name, member in load_state(run)["members"].items() if member.get("killed")}
    return TreeStart(os.stat(mark).st_ctime_ns, time.time_ns(), untracked_sources(Path(candidate["path"])), retired,
                     output_on_record(run, project) if candidate["mode"] == "shared" else None)


def turns_in(run: Path, token: "str | None" = None) -> "tuple[dict[str, bool], dict[str, int]]":
    """({actor with a step: whether its last came after the checks TOKEN names started}, {member whose turn ended after
    its last step: when, in ns}) by RUN's log. A log that does not hold TOKEN's start, or a line of it that cannot be
    read, is a ValueError."""
    started, stepped, ended = token is None, {}, {}
    for line in (run / EVENTS_FILE).read_bytes().splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line.decode("utf-8"))
        except ValueError:
            entry = None
        if not isinstance(entry, dict):
            raise ValueError("a line of the run's log cannot be read")
        kind = entry.get("kind")
        if (kind, entry.get("token"), entry.get("state")) == ("check", token, "running"):
            started = True
        elif kind == "step":
            stepped[str(entry.get("actor"))] = started
            ended.pop(str(entry.get("actor")), None)
        elif kind == "turn-over":
            if type(entry.get("at_ns")) is not int:
                raise ValueError("a turn's end in the run's log has no time")
            ended[str(entry.get("member"))] = entry["at_ns"]
    if not started:
        raise ValueError("the run's log does not say when the checks started")
    return stepped, ended


def writers_since(run: Path, token: "str | None", retired: "set[str]") -> "tuple[list[str], int]":
    """(the writers that may be at work in the checkout, when the last turn of any other ended, in ns, 0 for none), by
    the run's log for the checks TOKEN names, or by all of it for None. At work is one with a `step` line and no
    `turn-over` line after it (a step is logged once the model answered, before the tools it called have run), or one
    that may be editing now. One of RETIRED, who were before the checks started, is not, unless it stepped since; for
    None, where no line says what came since, they are left out."""
    stepped, ended = turns_in(run, token)
    state, posts = load(run, repair=False)
    members = state["members"]
    # One killed since may have written before it was; an actor the roster does not hold is nobody known to only read.
    readers = {COORDINATOR, LEAD, *(name for name, member in members.items() if not may_have_written(member))}
    if token is None:
        readers |= retired
    working = {name for name, during in stepped.items() if name not in readers and name not in ended
               and (during or name not in retired)}
    working |= {name for name, member in members.items() if may_be_editing(name, member, posts)}
    return sorted(working), max((at for name, at in ended.items() if name not in readers), default=0)


# A run whose log took no line for this long before the checks started has nobody at work: a session that ended without
# closing its run leaves a step with no turn's end behind, and would have every new file read as its writer's for good.
OTHER_RUN_QUIET_NS = 3600 * 10**9


def other_runs(run: Path, root: Path, names: "set[bytes]") -> "list[Path]":
    """The runs beside RUN whose members may write one of NAMES, files of ROOT's checkout: those of its own project,
    and of every project a file lies in.
    shortcut: a run of a project elsewhere in the checkout that writes outside its own folder is not found; keep a
    registry of runs beside the verification lock if that is ever seen."""
    folders = {run.parent, *(folder / ".swarm" for name in names for folder in (root / os.fsdecode(name)).parents
                             if folder == root or root in folder.parents)}
    return sorted(path.parent for folder in folders for path in folder.glob("*/members.json")
                  if RUN_NAME.fullmatch(path.parent.name) and not path.parent.samefile(run))


def refuse_other_writers(run: Path, root: Path, created: "set[bytes]", start: TreeStart) -> None:
    """ValueError when a writer of another run (`other_runs`) may have written one of CREATED since START. Its log holds
    no line for these checks, so any turn of its that is open now, or ended since, counts."""
    for other in other_runs(run, root, created):
        log = other / EVENTS_FILE
        if not log.exists() or log.stat().st_mtime_ns < start.listed - OTHER_RUN_QUIET_NS:
            continue
        state = load_state(other)
        # Its roster as it stood when the checks started: written since, it no longer says who was retired by then.
        settled = (other / "members.json").stat().st_ctime_ns < start.began
        if settled and state.get("closed"):
            continue
        apart = {name for name, member in state["members"].items()
                 if member.get("isolated") == "1" or (settled and member.get("killed"))}
        working, rested = writers_since(other, None, apart)
        if working or rested >= start.listed:
            raise ValueError("%s of the run %s may have written there while the checks ran, so a new file is not known to "
                             "be the checks' own" % (", ".join("@" + shown(name) for name in working) or "a writer",
                                                     shown(other.name)))


def files_at_rest(run: Path, rested: int, start: TreeStart) -> "set[bytes]":
    """The untracked files that were there once the last writer's turn had ended, at RESTED: START's, or for a turn that
    ended since, the board's record of that end. ValueError when it kept none."""
    if rested < start.listed:
        return start.untracked
    try:
        noted = json.loads((run / TURN_FILES).read_text(encoding="utf-8"))
        if noted["at_ns"] == rested:
            return {os.fsencode(name) for name in noted["names"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass  # as one that is of another turn's end
    raise ValueError("which files were there when a writer's last turn ended is not on record")


def output_on_record(run: Path, project: Path) -> "set[str] | None":
    """The recorded check output (`record_output`) that is in PROJECT's checkout now, named as `untracked_sources` names
    a file; None when a record cannot be read, so nothing says what was there."""
    found = repository(project)
    root = found[0] if found is not None else project
    names = set()
    try:
        for folder in ("",) if found is not None else ("", *(name + "/" for name in held_repositories(project))):
            names |= {folder + name for name in read_leftovers(project / folder, run)["output"]
                      if os.path.lexists(root / folder / name)}
    except (OSError, ValueError):
        return None
    return names


def clear_output(run: Path, project: Path, output: "dict[str, Any]", start: TreeStart, into: Path) -> "list[str]":
    """Move OUTPUT, the new files a shared candidate's checks wrote (`check_output_of`), out of PROJECT's checkout to the
    folder INTO: the names of the ones moved. One that was there before the checks (START), that is tracked by now, or that
    is no longer as OUTPUT read it stays, and so does one that cannot be moved. Moved and not deleted: a file the user
    put there while the checks ran is told from theirs by nothing. The caller holds PROJECT's verification lock; a
    repository PROJECT holds has its own (`record_output`), and its files stay while that is taken."""
    if start.recorded is None or not output:
        return []
    found = repository(project)
    root = found[0] if found is not None else project
    untracked, moved = untracked_sources(project), []
    rest = [name for name in sorted(output) if name not in start.recorded and os.fsencode(name) in untracked]
    for folder in ("",) if found is not None else (*(name + "/" for name in held_repositories(project)), ""):
        names = [name for name in rest if name.startswith(folder)]
        rest = [name for name in rest if name not in names]
        lock = verification_lock(lock_directory(project / folder, run)) if folder and names else nullcontext()
        with suppress(OSError, ValueError), lock:
            for name in names:
                with suppress(OSError):
                    if output_entry(root / name, LeftBudget()) == output[name]:
                        (into / name).parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(root / name), str(into / name))  # .swarm may be a link to another volume
                        moved.append(name)
    return sorted(moved)


def moved_to(output_dir: Path) -> Path:
    """Where the files an attempt's checks left in the checkout go (`clear_output`): beside its own output folder."""
    return output_dir.with_name(output_dir.name + "-from-checkout")


def check_output_of(run: Path, candidate: "dict[str, Any]", created: "set[bytes]", start: TreeStart) -> "dict[str, Any]":
    """{path: its record} of CREATED, the untracked files that are new since START, when each is the checks' own output:
    a shared candidate's, and absent when every writer's last turn had ended. ValueError says why they are not. A file
    older than the start was there, unseen (an ignore rule gone). No later time is evidence: a check that touches a
    writer's file moves its ctime, and one that rewrites it gives it a new inode."""
    if candidate["mode"] != "shared":
        raise ValueError("files the checks write are set aside in a shared checkout only")
    # A verifier's `test` has no token, so no line of the log says when it started: any step without its turn's end counts.
    writers, rested = writers_since(run, (candidate.get("check") or {}).get("token"), start.retired)
    if writers:
        raise ValueError("%s may have written there while the checks ran, so a new file is not known to be the checks' own"
                         % ", ".join("@" + shown(name) for name in writers))
    path = Path(candidate["path"])
    root = (repository(path) or (path.resolve(),))[0]
    refuse_other_writers(run, root, created, start)
    at_rest = files_at_rest(run, rested, start)
    budget, output = LeftBudget(), {}
    for name in sorted(created):
        path = root / os.fsdecode(name)
        entry = output_entry(path, budget)
        if entry["digest"] in (None, UNREADABLE):
            raise ValueError("%s cannot be read as check output: no plain file, or more than is read" % shown(name))
        born = os.lstat(path).st_ctime_ns  # never the mtime, which a tool can set
        if born < start.began:
            raise ValueError("%s is older than the checks" % shown(name))
        if name in at_rest:
            raise ValueError("%s was there before a writer's last turn had ended" % shown(name))
        output[os.fsdecode(name)] = entry
    return output


def judge_tree(run: Path, candidate: "dict[str, Any]", start: TreeStart) -> "tuple[dict[str, Any] | None, dict[str, Any]]":
    """(what a `dirty` tree differs in, or None for the candidate as prepared; the files its checks wrote beside it).
    The candidate's own digest, taken without those files, is what says that nothing else changed."""
    why = None
    try:
        if not dirty(candidate, start.untracked):
            return None, {}
        created = untracked_sources(Path(candidate["path"])) - start.untracked
        output = check_output_of(run, candidate, created, start) if created else {}
        if output and not dirty(candidate, start.untracked, created):
            return None, output
    except (OSError, ValueError) as error:
        why = str(error)
    return tree_changes(run, candidate, why), {}


def superseded(run, candidate):
    """Whether the reports CANDIDATE holds are no longer the workers' latest: its checks decide nothing of them."""
    try:
        return candidate["inputs"] != inputs(run, candidate["mode"], subset_of(candidate), among=candidate.get("members"))
    except ValueError:
        return True


def kept_results(check, logs):
    """The results CHECK keeps from the run before it (`kept`), each with its log as the file of that name in LOGS: a
    path the record gives is not followed, for a baseline comparison writes beside it. None, so run again, without one."""
    found = []
    for one in check.get("kept") or ():
        log = logs / os.path.basename(str(one.get("log"))) if one else None
        found.append({**one, "log": str(log)} if log is not None and log.is_file() else None)
    return found


def reused_results(candidate: "dict[str, Any]", logs: Path, kept: "list[dict | None]") -> "list[dict | None]":
    """The results CANDIDATE's checks need not be run for, by place: those KEPT from its own run before, and each pass a
    candidate it replaced holds of the same command on the same files (`checked_of`), `reused` naming that candidate. A
    command that ever failed on these files is run, and so is one that other checks ran ahead of then, and one that is or
    was `integration`, as a bare check is, and so is every final check, a rerun's own KEPT ones aside. So is one that may have left something for a check still to run, where this run
    may not have it: in an output folder, in files moved out, in another isolated checkout, or as what a
    `compile` check built, which other sources may have been built over since."""
    passed: "dict[str, dict[str, Any]]" = {}
    before: "dict[str, list[str]]" = {}  # the checks that ran ahead of each pass, in order
    failed = {one.get("command") for one in candidate["check"].get("failed_before") or []}
    is_final = candidate["check"].get("tier") == FINAL_TIER
    for earlier in () if is_final else candidate.get("superseded") or []:
        checked = earlier.get("checked") if isinstance(earlier, dict) else None
        if not isinstance(checked, dict) or any(checked.get(key) != candidate.get(key) for key in SAME_FILES):
            continue
        failed.update(checked["failed"])
        for place, one in enumerate(checked["results"]):
            if one["reason"] is None and one["exit"] == 0:
                passed[one["command"]] = {"reused": earlier["candidate"], **one}
                before[one["command"]] = [ran["command"] for ran in checked["results"][:place]]
            elif one["reason"] not in NOT_RUN:
                failed.add(one["command"])
    found, run_after = [], False
    for index in reversed(range(len(candidate["checks"]))):
        command = candidate["checks"][index]
        one = kept[index] if index < len(kept) else None
        # Only after the same checks in the same order: one put in, taken out or changed ahead of it may have left it
        # another setup, in the checkout or in an output folder, and its old pass says nothing of that.
        if (one is None and command in passed and command not in failed and before[command] == candidate["checks"][:index]
                and "integration" not in (passed[command].get("class", "integration"), candidate["classes"][index])):
            result = passed[command]
            log = logs / os.path.basename(str(result.get("log")))  # as `kept_results` reads one
            leaves = (result.get("output") or candidate["mode"] == "isolated"
                      or "compile" in (result.get("class"), candidate["classes"][index]))
            if log.is_file() and not (run_after and leaves):
                one = {**result, "class": candidate["classes"][index], "log": str(log)}
        run_after = run_after or one is None
        found.append(one)
    return found[::-1]


def detached_checks(run, project, identifier, token):
    """Run the queued checks TOKEN names, with the verification lock held, and record their outcome. The exit code."""
    began_at = time.monotonic()
    with board_lock(run, patient=True):
        candidate = checks_in(run, project, identifier, token, "queued")
        tested = tier_tested(candidate)
        commands = tested["checks"]
        limits, attempt_timeout = check_limits(run, commands)
        deadline = began_at + attempt_timeout
        policy, known = policy_of(load_state(run)), known_checks(str(run))
        is_final = candidate["check"].get("tier") == FINAL_TIER
        # A failure the base may waive ends nothing: the rest can still pass the candidate.
        stop = policy["stop_on_failure"] == "on" and not candidate.get("baseline") and not is_final
        order = cheap_first(commands, tested["classes"], known) if stop else list(range(len(commands)))
        if superseded(run, candidate):  # a READY came while they waited for the lock: run nothing nobody will use
            return conclude(run, candidate, "infrastructure", "superseded", [])
        try:
            changed = dirty(candidate, untracked_sources(Path(candidate["path"])))
            why = None
        except (OSError, ValueError) as error:
            changed, why = True, str(error)
        if changed:
            return conclude(run, candidate, "infrastructure", "dirty", [], changed=tree_changes(run, candidate, why))
        candidate["check"].update(state="running", started=time.time(),
                                  notice_after=int(policy["checks_notice"] or notice_after(commands, known)))
        save_candidate(run, candidate)
        mark_running(run, identifier, token, None)
        start = tree_start(run, project, candidate, run / RUNNING_FILE)
    check_event(run, candidate)
    if is_final:
        compare_target(run, project, "final-checks", candidate)
    if order != sorted(order):
        event(run, "checks-order", candidate=identifier, order=[at + 1 for at in order])
    logs, number, output_dir = attempt_logs(run, candidate)

    step = None

    def on_start(process):
        mark_running(run, identifier, token, process, step)

    def on_step(index, turn):
        nonlocal step
        step = {"index": turn, "count": len(commands), "command": commands[index], "started": time.time(),
                "limit": round(limits[index][0])}

    kept = reused_results(tested, logs, kept_results(candidate["check"], logs))
    reused = [{"command": one["command"], "candidate": one["reused"]} for one in kept if one and one.get("reused")]
    if reused:
        event(run, "checks-reused", candidate=identifier, reused=reused)
    results, _ = run_checks(tested, logs, number, output_dir, limits, deadline, on_start, detached=True, on_step=on_step,
                            on_result=functools.partial(note_result, run, candidate),
                            kept=kept, order=order, stop=stop)
    skipped = sum(1 for result in results if result["reason"] == "skipped")
    if skipped:
        event(run, "checks-stopped", candidate=identifier, skipped=skipped,
              command=next(result["command"] for result in results if result["reason"] in STOPS))
    step = None  # what runs from here on compares with the start commit: none of the candidate's own checks
    mark_running(run, identifier, token, None)
    verdicts = (same_on_base(run, project, candidate, ran_of(results), longest(limits), deadline, output_dir, on_start=on_start)
                if candidate.get("baseline") and not is_final else {})
    # A final check's failure is compared with the start itself, which says more than an old entry of the same command.
    settle(results, placed(results, verdicts), {} if is_final else started_failing(run, candidate, project))
    if is_final:  # whatever the plan compares the others with: `start_same` is what keeps a waived one from landing
        final_on_start(run, project, candidate, results, longest(limits), deadline, output_dir, on_start)
    elif not candidate.get("baseline") and candidate["check"].get("tries", 1) == 1:
        # A failure no worker's change explains is run once on the start commit, so the board can say it was already
        # failing rather than route it as new. Seen live: a start probe that gave up at 45 s, then a 135k-token
        # coordinator turn spent learning what this run would have said.
        same_on_start(run, project, candidate, results, longest(limits), deadline, output_dir, on_start)
    removed_by_change(results, started_runnable(run, candidate, project), candidate)
    probed = (revert_probe(run, project, candidate, longest(limits), deadline, probe_log(logs, identifier, number), on_start)
              if candidate.get("revert_probe") and not is_final and outcome(results)[0] == "green" else None)
    # Before the outcome: checks that changed what they read say nothing of the work, whatever they exited.
    changed, output = judge_tree(run, candidate, start)
    with board_lock(run, patient=True):
        candidate = checks_in(run, project, identifier, token, "running")
        written, moved = [], {}
        if changed is None and candidate["mode"] == "shared":
            try:
                if output and output_dir is not None:
                    names = clear_output(run, project, output, start, moved_to(output_dir))
                    moved = {**capped(names), "into": str(moved_to(output_dir))} if names else {}
                    output = {name: entry for name, entry in output.items() if name not in names}
                written = record_output(run, project, candidate, output)
            except (OSError, ValueError) as error:
                if output:  # not on record, they are source: the next candidate would take them
                    changed = tree_changes(run, candidate, str(error))
        for result in results if moved else ():
            result["output"] = True  # which of them wrote the files is not known, and a rerun does not find them
        if probed:
            candidate["revert_probe"] = probed
        if is_final:  # named in the run's summary
            candidate["waived"] = [result["command"] for result in results if result["reason"] == "waived"]
        cause = "dirty" if changed else None
        if not changed and superseded(run, candidate):
            cause = "superseded"
        return conclude(run, candidate, *outcome(results, cause), results, changed=changed, output=capped(written),
                        moved=moved)


def lock_waited(run, project, identifier, token):
    """The queued checks TOKEN names, which did not get the verification lock in time: queued again once, then
    infrastructure. The exit code."""
    with board_lock(run, patient=True):
        return conclude(run, checks_in(run, project, identifier, token, "queued"), "infrastructure", "lock-wait", [])


def checks_action(run, project, identifier, token):
    """`verify.py RUN PROJECT checks CANDIDATE --token=TOKEN`, run by the board's waiter alone. The exit code: 0 for an
    outcome recorded, 4 for queued again, 3 for stale (nothing written), 128+n for a signal (nothing written: the
    process that sent it records the checks)."""
    previous = {number: signal.signal(number, interrupted) for number in (signal.SIGTERM, signal.SIGHUP)}
    try:
        with board_lock(run, patient=True):
            # Named before the wait for the lock, which can last an hour: a kill or close meanwhile stops this
            # process, and one that came first leaves the checks no longer queued.
            checks_in(run, project, identifier, token, "queued")
            mark_running(run, identifier, token, None)
        try:
            with verification_lock(lock_directory(project, run), DEFAULT_ATTEMPT_TIMEOUT):
                return detached_checks(run, project, identifier, token)
        except LockBusy:
            return lock_waited(run, project, identifier, token)
    except Stale as error:
        print(f"stale: {error}", file=sys.stderr)
        return 3
    finally:
        unmark_running(run, token)
        for number, handler in previous.items():
            signal.signal(number, handler)


GATE_CHECKOUT = "checkout"  # the gate's reason when its checkout could not be made, or differs from its commit


def gate_running_path(run, name):
    return run / f".gate-running-{name}.json"


def mark_gate_running(run, name, token, process):
    """Record the process running NAME's gate for `stop_gates`."""
    atomic_write(gate_running_path(run, name), json.dumps({
        "member": name, "token": token, "pid": os.getpid(), "pgid": os.getpgid(0),
        "check_pgid": None if process is None else process.pid}))


def unmark_gate_running(run, name, token):
    path = gate_running_path(run, name)
    try:
        mark = json.loads(path.read_text(encoding="utf-8"))
        if mark.get("token") == token and mark.get("pid") == os.getpid():
            path.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def gate_event(run, name, gate_rec):
    seconds = gate_rec.get("seconds")
    event(run, "gate", member=name, seq=gate_rec.get("seq"), commit=gate_rec.get("commit"),
          token=gate_rec.get("token"), state=gate_rec.get("state"), waited=gate_rec.get("waited"),
          seconds=seconds, reason=gate_rec.get("reason"),
          **{"class": failing_class(gate_rec.get("results") or [])})


def gate_in(run, name, token, expected_state):
    """(state, member_entry, gate_rec) under the board lock if NAME's gate has TOKEN and EXPECTED_STATE; else Stale."""
    state = load_state(run)
    if state.get("closed"):
        raise Stale(RUN_CLOSED)
    entry = (state.get("members") or {}).get(name)
    if isinstance(entry, dict) and entry.get("killed"):
        raise Stale(f"@{name} was retired")
    gate_rec = entry.get("gate") if isinstance(entry, dict) else None
    if not isinstance(gate_rec, dict) or gate_rec.get("token") != token:
        raise Stale(f"the gate of @{name} is no longer token {token}")
    if gate_rec.get("state") != expected_state:
        raise Stale(f"the gate of @{name} is {gate_rec.get('state')}, not {expected_state}")
    return state, entry, gate_rec


def gate_record_path(work):
    """The file in which the gate records the commit it adds its checkout WORK (`<run>/gate-<name>`) at."""
    return work.with_name(".gate-checkout-" + work.name[len("gate-"):])


def gate_checkout_ours(work):
    """Whether the checkout at WORK is one a gate added and left where it added it: its HEAD is still the commit the
    gate recorded. A reflog proves nothing (expiry can leave one entry after HEAD moved). False when the record or
    Git cannot say."""
    try:
        made = gate_record_path(work).read_text(encoding="utf-8").strip()
    except OSError:
        return False
    head = git(work, "rev-parse", "--verify", "-q", "HEAD", optional=True) if (work / ".git").exists() else None
    return bool(made) and head is not None and head.decode().strip() == made


def remove_gate_checkout(project, work):
    """Force-remove the gate checkout WORK, and its record once it is gone. Whether it is gone."""
    git(project, "worktree", "remove", "--force", str(work), optional=True)
    if work.exists():
        return False
    with suppress(OSError):
        gate_record_path(work).unlink()
    return True


def gate_worktree_add(project, work, commit):
    """Create a detached worktree at WORK for COMMIT under the verification lock, checked as `integrate` checks its
    own: (error reason or None, the project folder in it, or None when nothing was created)."""
    if work.exists():
        if (work / ".git").exists() and not gate_checkout_ours(work):
            return GATE_CHECKOUT, None  # no gate's own, or moved since: kept, as `prune` keeps it
        remove_gate_checkout(project, work)
    atomic_write(gate_record_path(work), commit)  # before the add: a kill between the two leaves no unrecorded checkout
    try:
        git(project, "worktree", "add", "--detach", str(work), commit)
    except (ValueError, OSError):
        return GATE_CHECKOUT, None
    root, run_data = repository(project)
    folder = work / project.resolve().relative_to(root)
    try:
        check_integration_checkout(work, run_data)
    except (ValueError, OSError):
        return GATE_CHECKOUT, folder
    return (None if folder.is_dir() else GATE_CHECKOUT), folder


def gate_checkout_changed(project, work, commit):
    """Whether the gate's commands changed what they read in WORK: another HEAD than COMMIT, or a tracked file, mode
    or new unignored file the commit does not hold. Ignored build output changes nothing. True when Git cannot say."""
    try:
        head = git(work, "rev-parse", "HEAD").decode().strip()
        check_integration_checkout(work, repository(project)[1])
    except (ValueError, OSError):
        return True
    return head != commit


def gate_plan(run, project):
    """(the plan's gate commands, None when it cannot be read; its --base as a commit id where Git knows it:
    started_failing compares it with one)."""
    plan = planned(str(run))
    if plan is None:
        return None, None
    base = plan_base(plan)
    found = git(project, "rev-parse", "--verify", "-q", base + COMMIT_PEEL, optional=True) if base else None
    return plan_gates(plan), found.decode().strip() if found else base


def gate_without_commands(cmds):
    """(state, reason) of a gate with no command to run: green for a plan that has none, infrastructure for one that
    cannot be read."""
    return ("green", None) if cmds == [] else ("infrastructure", "plan")


def gate_started_failing(run, project, commit, results, roots):
    """{command: start log} of the RESULTS that failed as they did on the recorded start, when the gated COMMIT holds
    that start: judged by the worker's own history, never by where the user's folder or the plan's --base ref has
    moved since. A failure is the start's only with the same exit code and the same output once ROOTS are taken out
    (`failure_digest`); any difference, an entry with no digest, or Git unable to say, is the worker's. The gate runs
    in a checkout, so each entry is read as an isolated candidate's is (`start_contexts`)."""
    try:
        record = json.loads((run / START_FILE).read_text(encoding="utf-8"))
        head = record.get("head")
    except (OSError, ValueError, AttributeError):
        return {}
    if not isinstance(head, str) or not head or git(
            project, "merge-base", "--is-ancestor", head, commit, optional=True) is None:
        return {}
    before = {}
    for result in results:
        entry = start_entry(record, result["command"], start_contexts({"mode": "isolated"}))
        if (entry and entry.get("exit") and entry.get("exit") == result.get("exit")
                and entry.get("digest") and entry["digest"] == failure_digest(result.get("log"), roots)):
            before[result["command"]] = entry.get("log")
    return before


def run_gate_commands(run, project, gate, cmds, base, folder):
    """(results, cause) of the gate GATE (name, token, commit) running CMDS in FOLDER: cause `dirty` when they changed
    what they read, as detached checks judge it, else None."""
    name, token, commit = gate
    limits, attempt_timeout = check_limits(run, [command for _, command in cmds])
    deadline = time.monotonic() + attempt_timeout
    synthetic = {"candidate": f"gate-{name}", "path": str(folder),
                 "checks": [c for _, c in cmds], "classes": [cls for cls, _ in cmds],
                 "mode": "isolated", "baseline": False}
    if base:
        synthetic["base"] = base
    # The folders the plan links into its candidate, linked here too: a gate command that needs one fails without it.
    symlinks = plan_symlinks(planned(str(run)))
    try:
        apply_symlinks(project, folder, symlinks)
    except (ValueError, OSError):
        return [], GATE_CHECKOUT
    logs, number, output_dir = attempt_logs(run, synthetic)

    def on_start(process):
        mark_gate_running(run, name, token, process)

    try:
        results, _ = run_checks(synthetic, logs, number, output_dir, limits, deadline, on_start, detached=True)
    finally:
        remove_symlinks(folder, symlinks, project)  # before the checkout is read for what the commands changed
    work = run / f"gate-{name}"
    settle(results, {}, gate_started_failing(run, project, commit, results,
                                             [str(work), str(work.resolve()), str(output_dir)]))
    # A command that rewrote a source would let a later one pass on files the commit does not hold.
    return results, ("dirty" if gate_checkout_changed(project, run / f"gate-{name}", commit) else None)


GATE_SLOT_POLL_S = 1  # each look takes the board lock


@contextmanager
def gate_turn(run, name, token):
    """`gate_in` of NAME's queued gate, under the board lock, once one of the run's gate slots is its own. It waits for
    as long as the gates before it run, each within its own time limit, and ends as Stale when the run closes or a newer
    READY takes its place."""
    while True:
        with board_lock(run, patient=True):
            found = gate_in(run, name, token, "queued")
            # NAME's waiter runs one gate at a time: a mark still here is one a killed gate left, and would hold a slot.
            with suppress(OSError):
                gate_running_path(run, name).unlink()
            if gate_has_slot(str(run), found[0], name):
                yield found
                return
        time.sleep(GATE_SLOT_POLL_S)


def gate_action(run, project, name, token):
    """`verify.py RUN PROJECT gate NAME --token=T`, run by the board's gate waiter alone."""
    name = name.lstrip("@").lower()
    previous = {number: signal.signal(number, interrupted) for number in (signal.SIGTERM, signal.SIGHUP)}
    work = run / f"gate-{name}"
    commit = None
    created = False
    try:
        t0 = time.monotonic()
        with gate_turn(run, name, token) as (state, _, gate_rec):
            cmds, base = gate_plan(run, project)
            if not cmds:
                term_state, term_reason = gate_without_commands(cmds)
                gate_rec.update(state=term_state, reason=term_reason, results=[], started=time.time(),
                                finished=time.time(), waited=0.0, seconds=0.0)
                save(str(run), state)
                gate_event(run, name, gate_rec)
                print(json.dumps({"member": name, "token": token, "state": term_state, "reason": term_reason}))
                return 0
            commit = gate_rec["commit"]
            gate_rec.update(state="running", started=time.time())
            save(str(run), state)
            mark_gate_running(run, name, token, None)
            gate_event(run, name, gate_rec)

        results = []
        try:
            with verification_lock(lock_directory(project, run), DEFAULT_ATTEMPT_TIMEOUT):
                waited = round(time.monotonic() - t0, 3)
                # A newer READY may have replaced this gate while it waited: run nothing then.
                with board_lock(run, patient=True):
                    gate_in(run, name, token, "running")
                cause, folder = gate_worktree_add(project, work, commit)
                created = folder is not None
        except LockBusy:
            waited = round(time.monotonic() - t0, 3)
            cause = "lock-wait"

        if cause is None:
            results, cause = run_gate_commands(run, project, (name, token, commit), cmds, base, folder)
        term_state, term_reason = outcome(results, cause)
        seconds = round(sum(r.get("seconds") or 0 for r in results), 3)
        with board_lock(run, patient=True):
            state, _, gate_rec = gate_in(run, name, token, "running")
            gate_rec.update(state=term_state, reason=term_reason, results=results,
                            finished=time.time(), waited=waited, seconds=seconds)
            save(str(run), state)
            gate_event(run, name, gate_rec)
            print(json.dumps({"member": name, "token": token, "state": term_state, "reason": term_reason}))
            return 0
    except Stale as error:
        print(f"stale: {error}", file=sys.stderr)
        return 3
    finally:
        if created:
            try:
                with verification_lock(lock_directory(project, run), DEFAULT_ATTEMPT_TIMEOUT):
                    if work.exists() and (gate_checkout_ours(work) or not holds_commits(work, commit)):
                        remove_gate_checkout(project, work)
            except (OSError, ValueError):
                pass
        unmark_gate_running(run, name, token)
        for number, handler in previous.items():
            signal.signal(number, handler)


def stray_submodules(root):
    """The submodules under ROOT, at any depth, that are not checked out and yet hold files, as paths from ROOT."""
    strays = []
    for meta, _, name in (entry.partition(b"\t") for entry in git(root, "ls-files", "-z", "--stage").split(b"\0")):
        if meta.startswith(b"160000 "):
            path = root / os.fsdecode(name)
            if checked_out(path):
                strays += [os.fsdecode(name) + "/" + inner for inner in stray_submodules(path)]
            elif path.is_dir() and any(path.iterdir()):
                strays.append(os.fsdecode(name))
    return strays


def landing_guards(found, skip=None):
    """Raises while the index or the checkout holds something the one commit after a shared `accept` would take unread
    or leave out. What is merely staged apart from the verified files is no matter: `commit` stages them anew. FOUND is
    what `repository` returns; SKIP is what the fingerprint leaves out of it when that is not `not_source(FOUND)`, as
    in a repository the project holds, whose own .swarm folder is the user's."""
    # The one commit after a shared acceptance takes the index. Run data or a linked worktree staged already
    # would go into it unread: the fingerprint, and so the status read below, leave both out.
    skip = not_source(found) if skip is None else skip
    # Without --no-renames a staged rename out of run data names only its new path.
    staged = [os.fsdecode(name) for name in git(found[0], "diff", "--cached", "--name-only", "--no-renames", "-z")
              .split(b"\0") if name and in_worktree(name, skip)]
    if staged:
        raise ValueError("the Git index holds %s, which is Swarm's run data or a linked worktree and no source, and the "
                         "commit after `accept` takes the index. Run `git reset -q -- %s` to unstage it (no file "
                         "changes), accept again, then commit with the command `accept` prints"
                         % (", ".join(map(shown, staged[:5])) + (" and more" if len(staged) > 5 else ""),
                            " ".join(shlex.quote(":(top,literal)" + name) for name in staged)))
    # `git add` here cannot stage what changed inside a submodule, so the commit would leave out bytes the
    # checks read; the fingerprint holds them, so nothing else catches this.
    pointers = {os.fsdecode(name): meta.split()[1].decode() for meta, _, name in (
        entry.partition(b"\t") for entry in git(found[0], "ls-files", "-z", "--stage").split(b"\0"))
        if meta.startswith(b"160000 ")}
    submodules = list(pointers)
    # A pointer no .gitmodules entry backs is one nobody else can resolve: refused once the commit would record
    # or move it, staged already or not.
    def entries(key, *source):  # {submodule name: value} of the .gitmodules entries `submodule.<name>.<key>`
        listed = git(found[0], "config", "-z", *(source or ("-f", ".gitmodules")), "--get-regexp",
                     r"^submodule\..*\.%s$" % key, optional=True) or b""
        return {name[len(b"submodule."):-len(key) - 1]: value for name, _, value in (
            entry.partition(b"\n") for entry in listed.split(b"\0") if entry)}
    # Registered is a path with a URL to fetch it from: `git submodule init` refuses an entry that has none.
    urls = entries("url")
    registered = {path for name, path in entries("path").items() if urls.get(name)}
    # The commit holds .gitmodules as staging takes it: untracked and ignored, it stays out, and registers nothing there.
    if (git(found[0], "ls-files", "--error-unmatch", "--", ":(top,literal).gitmodules", optional=True) is None
            and git(found[0], "check-ignore", "-q", "--", ".gitmodules", optional=True) is not None):
        registered = set()
    loose = [name for name in submodules if os.fsencode(name) not in registered and git(
        found[0], "status", "--porcelain", ALL_SUBMODULES, "--", ":(top,literal)" + name)]
    # The registration alone removed: the pointer stays as it was, and the commit would take its .gitmodules entry away.
    # Read against HEAD's: a pointer that had no entry there loses none, whatever else in .gitmodules changes.
    head = ("--blob", "HEAD:.gitmodules")
    head_urls = entries("url", *head)
    had = {path for name, path in entries("path", *head).items() if head_urls.get(name)}
    dropped = [name for name in submodules if os.fsencode(name) not in registered and os.fsencode(name) in had
               and name not in loose]
    if dropped:
        raise ValueError("the commit after `accept` would keep the submodule %s and remove its .gitmodules entry or its url, so a "
                         "fresh clone could not fetch what the checks read. Restore the entry, or remove the submodule "
                         "(`git rm <path>`), then prepare and test a new candidate" % ", ".join(map(shown, dropped)))
    if loose:
        raise ValueError("%s is a Git repository of its own that no .gitmodules entry names, so the commit after "
                         "`accept` would record a pointer to it and none of its files. Add it as a submodule, or "
                         "unstage it (`git reset -q -- <path>`, or `git rm --cached <path>` once it is committed) and "
                         "ignore it or move it out, then prepare and test a new candidate" % ", ".join(map(shown, loose)))
    dirty = [name for name in submodules if checked_out(found[0] / name) and git(
        found[0] / name, "status", "--porcelain", "--untracked-files=normal", ALL_SUBMODULES)]
    if dirty:
        raise ValueError("the submodule %s holds changes of its own, which `git add` in this repository cannot "
                         "stage, so the commit after `accept` would leave them out. Commit them inside the "
                         "submodule, then prepare and test a new candidate" % ", ".join(map(shown, dirty)))
    # Not checked out, a submodule's folder holds nothing of it: files put there are read by the checks and held
    # by the fingerprint, and `git add` stages none of them. Inside a checked-out submodule no status shows them.
    strays = stray_submodules(found[0])
    if strays:
        raise ValueError("the submodule %s is not checked out, yet files sit in its folder, which the checks read and "
                         "the commit after `accept` cannot hold. Move them out, or check the submodule out (`git "
                         "submodule update --init --recursive`), then prepare and test a new candidate" % ", ".join(map(shown, strays)))
    # `git add -A` leaves the new commit of a submodule whose .gitmodules entry says ignore = all unstaged, so
    # the commit would keep the old pointer while the checks ran on the new one.
    unstaged = [name for name in submodules if checked_out(found[0] / name)
                and (git(found[0] / name, "rev-parse", "HEAD", optional=True) or b"").decode().strip() not in ("", pointers[name])
                and not git(found[0], "add", "-A", "--dry-run", "--", ":(top,literal)" + name, optional=True)]
    if unstaged:
        raise ValueError("the submodule %s is at a new commit that `git add -A` leaves unstaged (its .gitmodules entry "
                         "says ignore = all), so the commit after `accept` would keep the old pointer. Run `git add -f "
                         "-- %s` to stage it (no file changes), accept again, then commit with the command `accept` prints"
                         % (", ".join(map(shown, unstaged)), " ".join(shlex.quote(":(top,literal)" + name) for name in unstaged)))
    # Git lists an untracked repository of its own as one name with a slash, and `git add` records it as a pointer
    # to its commit that nothing can resolve, with none of the files the checks read.
    nested = [os.fsdecode(name) for name in git(found[0], "ls-files", "-z", "--others", "--exclude-standard").split(b"\0")
              if name.endswith(b"/") and not in_worktree(name, skip)]
    if nested:
        raise ValueError("%s is a Git repository of its own inside this one and no submodule, so the commit after "
                         "`accept` would record a pointer to it and none of its files. Add it as a submodule, ignore "
                         "it or move it out, then prepare and test a new candidate" % ", ".join(map(shown, nested)))


def landing(run, project, identifier, folders=()):
    """The command that makes the one commit after a shared acceptance, or one for each of FOLDERS: the repositories a
    project that is none itself holds, which the candidate changed."""
    command = "python3 %s %s %s commit %s" % (
        shlex.quote(os.path.abspath(__file__)), shlex.quote(str(run)), shlex.quote(str(project)), identifier)
    if not folders:
        return "Commit with: %s -m '<message>'" % command
    return "\n".join(["The project folder is no Git repository and holds %d the candidate changed: one commit each, with a "
                      "message of its own. The candidate has landed once every one is made." % len(folders),
                      *("Commit with: %s --in=%s -m '<message>'" % (command, shlex.quote(folder)) for folder in folders)])


def hidden_edits(root):
    """The tracked files of the repository ROOT that differ from its index behind a mark Git status passes over
    (assume-unchanged, skip-worktree): the fingerprint read them, and `git add` would leave them out of the commit.
    A skip-worktree entry with no file is a sparse checkout's and no edit, nor is one staged as it stands."""
    marked = set()
    for entry in (git(root, "ls-files", "-v", "-z") or b"").split(b"\0"):
        tag, _, name = entry.partition(b" ")
        # `h` is assume-unchanged, `S` skip-worktree, `s` both.
        if name and (tag.islower() or tag == b"S") and (tag.lower() != b"s" or os.path.lexists(os.path.join(os.fsencode(root), name))):
            marked.add(name)
    if not marked:
        return []
    live = Path(os.fsdecode((git(root, "rev-parse", "--path-format=absolute", "--git-path", "index") or b"").rstrip(b"\n")))
    with tempfile.TemporaryDirectory(prefix="swarm-marks-") as scratch:
        private = os.path.join(scratch, "index")
        snapshot = index_snapshot(live)
        if snapshot is None:
            return []
        Path(private).write_bytes(snapshot[0])  # the marks are cleared in a copy: the repository's own index is left as it is
        # Its own time too: Git rechecks by content only a file written within the index's timestamp resolution.
        os.utime(private, ns=(snapshot[1], snapshot[1]))
        git(root, "update-index", "--no-assume-unchanged", "--no-skip-worktree", "-z", "--stdin", index=private,
            data=b"\0".join(sorted(marked)) + b"\0")
        seen = (git(root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=no", index=private) or b"").split(b"\0")
    return sorted(os.fsdecode(line[3:]) for line in seen if line[1:2] != b" " and line[3:] in marked)


def run_flips(run, project, folder):
    """The tracked files of the held repository FOLDER whose executable bit differs from Git's otherwise than `init`
    recorded (`mode_drift_in`), where core.filemode is false and Git status shows no such change: {path: the mode Git
    records}. Every differing bit of a run begun before that record was kept, as where `init` could not read them:
    with no baseline none can be told from the run's own. None on a volume that keeps no bit."""
    now = mode_drift(project / folder)
    if not now:
        return {}
    recorded = load_state(run).get("mode_drift_in")
    before = recorded.get(folder, {}) if isinstance(recorded, dict) else "unknown"
    flips = {path: mode for path, mode in now.items() if not isinstance(before, dict) or before.get(path) != mode}
    return flips if flips and keeps_modes(project / folder) else {}


def changed_repositories(run, project):
    """The repositories PROJECT holds (`held_repositories`) with a change to commit, by folder. Raises for one with an
    edit Git status does not show: by status alone it would be left out, and the candidate called landed without it."""
    held = held_repositories(project)
    for folder in held:
        flips = run_flips(run, project, folder)
        if flips:
            raise ValueError("%s holds a change no commit would take: the executable bit of %s differs from the one Git "
                             "records, and core.filemode is false there, so Git status passes over it. Stage the mode "
                             "with %s (no file changes), then accept again" % (shown(folder), ", ".join(map(shown, sorted(flips)[:5])), "; ".join(
                                 shlex.join(["git", "-C", str(project / folder), "add", "--chmod=" + ("-x" if mode == "100755" else "+x"),
                                             "--", ":(top,literal)" + path]) for path, mode in sorted(flips.items())[:5])))
        hidden = hidden_edits(project / folder)
        if hidden:
            raise ValueError("%s holds an edit no commit would take: %s is marked assume-unchanged or skip-worktree in its "
                             "index, so Git status passes over it. Clear the mark (`git -C %s update-index "
                             "--no-assume-unchanged --no-skip-worktree -- %s`), then accept again" % (
                                 shown(folder), ", ".join(map(shown, hidden[:5])), shlex.quote(str(project / folder)),
                                 " ".join(map(shlex.quote, hidden[:5]))))
    return [folder for folder in held
            if git(project / folder, "--no-optional-locks", "status", "--porcelain", "--untracked-files=no", ALL_SUBMODULES)
            or new_sources(project / folder, held_skip(project / folder))]


OUTSIDE_FILE = "outside-files.json"  # the files no repository of the project folder held as the run began


def outside_files(project: Path, held: "list[str]", *, deadline: "float | None" = None) -> "set[bytes]":
    """The files of PROJECT, a folder that is no repository, outside the ones it holds (HELD), by path from it: no
    commit takes them. Without a check's own output (`set_aside`). DEADLINE bounds the Git call (`time_left`)."""
    names = [name for name in _walked_files(project, False, held) if os.fsdecode(name) not in held]
    return set(names) - set_aside(project, names, deadline=deadline)


def outside_stats(project: Path, held: "list[str]") -> "dict[str, list[int]]":
    """{path: [mode, size, mtime]} of `outside_files`. A file gone since it was listed is none."""
    stats = {}
    for name in outside_files(project, held):
        with suppress(FileNotFoundError):
            found = os.lstat(os.path.join(os.fsencode(project), name))
            stats[os.fsdecode(name)] = [found.st_mode, found.st_size, found.st_mtime_ns]
    return stats


def note_outside(run: Path, project: Path, held: "list[str]") -> None:
    """Record at the start of RUN what lies outside the repositories PROJECT holds, for `unheld_work`."""
    atomic_write(run / OUTSIDE_FILE, json.dumps(outside_stats(project, held)))


def unheld_work(run: Path, project: Path) -> "list[str]":
    """What lies in no repository PROJECT holds, so in no commit: the paths the roster's writers claim there, and each
    other file made, changed or removed since `init` listed them (`note_outside`; a run begun before that record has
    the claims alone)."""
    held = held_repositories(project)
    claimed = {path.strip().strip("/") for member in load_state(run)["members"].values()
               if isinstance(member, dict) and may_have_written(member)
               for path in str(member.get("paths") or "").split(",")}
    named = {path for path in claimed if path and not any(path_covers(folder, path) or path_covers(path, folder) for folder in held)}
    try:
        before = json.loads((run / OUTSIDE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = None
    if isinstance(before, dict):
        now = outside_stats(project, held)
        named |= {path for path in before.keys() | now.keys() if before.get(path) != now.get(path)
                  and not any(path_covers(claim, path) for claim in named)}
    return sorted(named)


def held_landing(run, project, identifier, candidate):
    """What `accept` prints for a shared candidate in a project that is no repository: the commits still to make, or None."""
    left = [folder for folder in candidate.get("lands_in") or () if folder not in (candidate.get("landed_in") or {})]
    if not left:
        return None
    return landing(run, project, identifier, left) + outside_note(run, project, "\nNo commit holds what lies outside them")


def outside_note(run, project, lead):
    """LEAD and the paths no repository PROJECT holds takes a commit for (`unheld_work`), or nothing."""
    outside = unheld_work(run, project)
    return "%s: tell the user of %s" % (lead, ", ".join(map(shown, outside[:10])) + (" and more" if len(outside) > 10 else "")) if outside else ""


def ref_state(root):
    parent = git(root, "rev-parse", "-q", "--verify", "HEAD", optional=True)
    branch = git(root, "symbolic-ref", "--quiet", "HEAD", optional=True)
    return ((parent or b"").decode().strip(), os.fsdecode(branch).rstrip("\n") if branch else "HEAD")


def index_snapshot(path):
    try:
        with path.open("rb") as index:
            return index.read(), os.fstat(index.fileno()).st_mtime_ns
    except FileNotFoundError:
        return None


def index_digest(snapshot):
    return hashlib.sha256(snapshot[0]).hexdigest() if snapshot is not None else None


LOCK_IDENTITY = ("dev", "ino", "size", "mtime_ns")


def lock_owner(run):
    """Where a publication records the index lock it holds, under the board lock of RUN that every publication takes."""
    return run / "index-lock.json"


def stale_lock(lock, owner):
    """Whether LOCK is the very file a Swarm publication made and recorded in OWNER, and that publication is gone. The
    caller holds the board lock the recorded one held, so no publication of this run is part way; the process and host
    say it ended; device, inode, size and mtime say the lock is that file and none Git or anyone made since."""
    try:
        record = json.loads(owner.read_text(encoding="utf-8"))
        now = lock.lstat()
    except (OSError, ValueError):
        return False
    pid = record.get("pid") if isinstance(record, dict) else None
    if (not isinstance(pid, int) or pid <= 0 or pid == os.getpid() or record.get("lock") != str(lock)
            or record.get("host") != socket.gethostname()
            or [record.get(key) for key in LOCK_IDENTITY] != [getattr(now, "st_" + key) for key in LOCK_IDENTITY]):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except OSError:  # EPERM: alive, under another user
        return False
    return False


def publish_index(root, live, original, private, parent, ref, revision, owner, recovery=None, within=None):
    """Install PRIVATE as the index and, with REVISION, move REF to it. The RECOVERY record stays for the caller to drop once
    the landing is noted: a stop in between leaves `recover-index` something to note it from."""
    # Respect Git's index lock. A concurrently staged change takes precedence over publishing our staging area.
    lock = live.with_name(live.name + ".lock")
    try:
        try:
            locked = lock.open("xb")
        except FileExistsError:
            # Only a lock this run's own dead publication left is cleared: one that may be Git's never is.
            if not stale_lock(lock, owner):
                raise
            lock.unlink()
            owner.unlink(missing_ok=True)
            locked = lock.open("xb")
    except FileExistsError:
        raise ValueError("the Git index is locked by another operation; retry after it finishes") from None
    published = False
    try:
        with locked:
            locked.write(Path(private).read_bytes())
        # Recorded before anything can stop part way, so that a publication that dies leaves a lock the next one can
        # tell for its own. A death before this leaves a lock nobody clears unasked.
        made = lock.lstat()
        atomic_write(owner, json.dumps({"lock": str(lock), "pid": os.getpid(), "host": socket.gethostname(),
                                        **{key: getattr(made, "st_" + key) for key in LOCK_IDENTITY}}))
        if index_snapshot(live) != original or ref_state(root) != (parent, ref):
            raise ValueError("the Git index or HEAD changed during the commit; inspect it and retry")
        if revision:
            atomic_write(recovery, json.dumps({"revision": revision, "parent": parent, "ref": ref, "index": index_digest(original),
                                               **({} if within is None else {"within": within})}))
            args = ("--no-deref",) if ref == "HEAD" else ()
            try:
                git(root, "update-ref", "-m", "commit: verified Swarm candidate", *args,
                    ref, revision, parent or "0" * len(revision))
            except ValueError:
                recovery.unlink(missing_ok=True)
                raise
        try:
            os.replace(lock, live)
        except OSError as error:
            if revision:
                raise ValueError(f"commit {revision} landed on {ref}, but the Git index could not be updated: {error}") from error
            raise
        published = True
    finally:
        if not published:
            lock.unlink(missing_ok=True)
        owner.unlink(missing_ok=True)


def commit_hook(root, name, *args, index=None):
    # rev-parse respects core.hooksPath and linked worktrees, including on Git versions without `git hook run`.
    path = git(root, "rev-parse", "--path-format=absolute", "--git-path", f"hooks/{name}")
    hook = Path(os.fsdecode(path.rstrip(b"\n")))
    if not hook.is_file() or not os.access(hook, os.X_OK):
        return
    env = clean_env()
    if index is not None:
        env["GIT_INDEX_FILE"] = index
        env["GIT_EDITOR"] = ":"
    command = [str(hook), *args]
    try:
        result = subprocess.run(command, cwd=root, capture_output=True, env=env)
    except OSError as error:
        if error.errno != errno.ENOEXEC:
            raise
        result = subprocess.run(["/bin/sh", *command], cwd=root, capture_output=True, env=env)
    if result.returncode:
        detail = os.fsdecode(result.stderr or result.stdout).strip()
        raise ValueError(f"{name} hook exited {result.returncode}" + (f": {detail}" if detail else ""))


def pending_commit_hooks(root, private, scratch, message):
    msg = Path(scratch) / "COMMIT_EDITMSG"
    msg.write_bytes(git(root, "stripspace", data=os.fsencode(message + "\n")))
    commit_hook(root, "pre-commit", index=private)
    commit_hook(root, "prepare-commit-msg", str(msg), "message", index=private)
    commit_hook(root, "commit-msg", str(msg), index=private)
    msg.write_bytes(git(root, "stripspace", data=msg.read_bytes()))
    if not msg.stat().st_size:
        raise ValueError("the commit message is empty")
    return msg


def mode_drift(project):
    """The tracked files whose executable bit differs from the one Git records, as paths from the top of the checkout,
    when core.filemode is false (Git then sees no such difference), each with the mode Git records; None when it is
    true or there is no checkout."""
    found = repository(project)
    if found is None or git(found[0], "config", "--bool", "--get", "core.filemode", optional=True) != b"false\n":
        return None
    root, drift = found[0], {}
    for entry in git(root, "ls-files", "-s", "-z").split(b"\0"):
        mode, _, name = entry.partition(b"\t")
        mode = mode.split()[0] if mode else b""
        if mode not in (b"100644", b"100755"):
            continue
        try:
            if bool((root / os.fsdecode(name)).lstat().st_mode & stat.S_IXUSR) != (mode == b"100755"):
                drift[os.fsdecode(name)] = mode.decode()
        except OSError:
            continue
    return drift


def keeps_modes(root):
    """Whether the volume under ROOT keeps an executable bit as set, both ways: on one that reports every file
    executable, the bit the checks saw says nothing, and Git sets core.filemode=false for that very reason."""
    fd, probe = tempfile.mkstemp(dir=root, prefix=".swarm-mode-")
    try:
        os.close(fd)
        os.chmod(probe, 0o700)
        on = os.stat(probe).st_mode & stat.S_IXUSR
        os.chmod(probe, 0o600)
        return bool(on) and not os.stat(probe).st_mode & stat.S_IXUSR
    finally:
        os.unlink(probe)


def recovery_file(run, identifier):
    return run / f"commit-recovery-{identifier}.json"


def recover_index(run, project, identifier):
    with board_lock(run), tempfile.TemporaryDirectory() as scratch:
        candidate = candidate_for(run, project, identifier)
        recovery = recovery_file(run, identifier)
        if not recovery.is_file():
            raise ValueError("there is no pending index recovery for this candidate")
        record = json.loads(recovery.read_text(encoding="utf-8"))
        within = record.get("within")  # the repository a project that is none itself holds, which the commit was made in
        found = repository(project if within is None else project / within)
        if found is None:
            raise ValueError("the project is no longer a Git repository")
        root, _ = found
        revision, ref = record["revision"], record["ref"]
        current = ref_state(root)
        if current == (record["parent"], ref):
            recovery.unlink()
            print("HEAD is at the original parent. No index recovery was needed.")
            return
        if current != (revision, ref):
            raise ValueError("HEAD moved since publication; inspect the index before changing it")
        live = Path(os.fsdecode(git(root, "rev-parse", "--path-format=absolute", "--git-path", "index").rstrip(b"\n")))
        original = index_snapshot(live)
        private = os.path.join(scratch, "index")
        if index_digest(original) != record["index"]:
            # Publication may already have installed the index before the process stopped.
            if git(root, "diff", "--cached", "--quiet", revision, optional=True) is None:
                raise ValueError("the index changed since publication; inspect the staged changes before changing it")
        else:
            git(root, "-c", "core.splitIndex=false", "read-tree", revision, index=private)
            publish_index(root, live, original, private, revision, ref, None, lock_owner(run), recovery, within)
        # The commit that stopped before this landed the candidate: noted as it would have.
        landed = note_landing(run, candidate, revision, within, record["parent"])
        recovery.unlink(missing_ok=True)
    say(f"RECOVERED INDEX {revision}")
    if landed:
        settle_landed(run, project, candidate)


def say(line: str, stream: "TextIO | None" = None) -> None:
    """Print LINE on STREAM (the output when not given) at once, for a command whose work has landed: a reader that is gone
    (a closed pipe) ends nothing still to do, and changes no exit code, or its caller would try again what is done."""
    out: Any = stream or sys.stdout
    try:
        print(line, file=out, flush=True)
    except ValueError:  # a closed stream, or a character it cannot hold
        pass
    except OSError:
        # What could not be sent stays in the buffer, and Python's own flush at the end would fail on it and exit 120.
        with suppress(OSError, ValueError):
            nowhere = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(nowhere, out.fileno())
            finally:
                os.close(nowhere)


def said(step: "Callable[..., Any]", *args: object) -> Any:
    """STEP(*ARGS), a step of the board's after a landing, with what it prints said by `say`: a print that failed in it
    would read as the step's own failure."""
    printed = io.StringIO()
    try:
        with redirect_stdout(printed):
            return step(*args)
    finally:
        if printed.getvalue():
            say(printed.getvalue().rstrip("\n"))


def close_landed(run):
    """close_by_policy after a commit landed: Git already holds it, so a failure to close is a note, never an error exit
    (a retried `commit` is refused once the sources moved past the acceptance)."""
    try:
        said(close_by_policy, run)
    except (OSError, ValueError) as error:
        say(f"note: the commit landed, but the run could not be closed by its policy ({error}); close it with: "
            f"{shlex.join([sys.executable, str(Path(__file__).with_name('board.py')), str(run), 'close'])}", sys.stderr)


def note_landing(run, candidate, revision, within=None, base=""):
    """Record REVISION as the commit accepted CANDIDATE landed as, and settle its milestone. Under the board lock.
    WITHIN names the repository a project that is none itself holds, which REVISION was made in on BASE: the candidate
    has landed once each one it changed has its commit. Whether it has."""
    if within is not None:
        candidate["landed_in"] = {**(candidate.get("landed_in") or {}), within: {"commit": revision, "base": base}}
        if any(folder not in candidate["landed_in"] for folder in candidate.get("lands_in") or ()):
            save_candidate(run, candidate)
            return False
    # The commit this candidate landed as: HEAD moving to it is no change to what was accepted (see `stands`).
    # Recorded again (a repeated `commit`, a recovered index), it landed when it first did.
    if candidate.get("landed") != revision or not candidate.get("landed_at"):
        candidate["landed"], candidate["landed_at"] = revision, int(time.time())
    # The commit is published: failing here would hide a landing that happened. The two writes stand apart: a shared
    # candidate without `landed` gives the board's fallback nothing to settle from.
    try:
        save_candidate(run, candidate)
    except (OSError, ValueError) as error:
        # A held repository's commit, unrecorded, would read as a change after the acceptance, and a repeated `commit`
        # would find nothing to do: the caller keeps the recovery record, and `recover-index` notes it again.
        if within is not None:
            raise
        # Without the note, the next dispatch prepares a candidate anew, which is the only cost.
        say(f"note: the commit landed, but its id could not be noted on the candidate ({error})", sys.stderr)
    try:
        # The run's start too, as `accept` keeps it: the next `prepare` replaces verification.json, READY or not.
        state, posts = load(run)
        if within is None:
            state["start"] = revision
        else:  # a project that is no repository has no commit of its own to start from
            state["start_in"] = {**(state.get("start_in") or {}), **{
                folder: made["commit"] for folder, made in candidate["landed_in"].items()}}
        save(run, state)
        said(land_milestone, run, state, posts, candidate, revision)
    except (OSError, ValueError) as error:
        say(f"note: the commit landed, but the run could not record it ({error}); the next board command settles "
            "its milestone when the candidate holds it", sys.stderr)
    return True


def recover_command(run, project, candidate):
    """The `recover-index` command for CANDIDATE, as a line to print: its id is the one the run's own record holds,
    never the word the caller typed."""
    # Quoted word by word, as `landing` writes its line: nothing here runs it.
    return "%s %s %s %s recover-index %s" % tuple(map(shlex.quote, (
        sys.executable, os.path.abspath(__file__), str(run), str(project), str(candidate["candidate"]))))


def commit_home(project, candidate, within):
    """(what `repository` returns, what the fingerprint leaves out of it) for the commit of CANDIDATE: the project's
    own repository, or the one named WITHIN among those a project that is none itself holds."""
    found = repository(project)
    if found is not None:
        if within is not None:
            raise ValueError("--in names a repository inside a project folder that is none itself: this project is one, "
                             "so commit without it")
        return found, not_source(found)
    owed = [folder for folder in candidate.get("lands_in") or ()]
    if not owed:
        raise ValueError("the project is not a Git repository, so there is nothing to commit")
    if within not in owed:
        raise ValueError("the project folder is no Git repository and holds %d the candidate changed: commit each with "
                         "--in=<folder> and a message of its own. They are: %s" % (len(owed), ", ".join(map(shown, owed))))
    home = repository(project / within)
    if home is None or not checked_out(project / within):
        raise ValueError("%s is no longer a Git repository of its own" % shown(within))
    return home, held_skip(project / within)


TARGET_FILE = "push-target.json"  # where the run's branch pushes, its head at the plan, and what became of it. The hooks read `owed`.
TARGET_CHECKOUT = "integration-merge"  # the throwaway checkout, in the run's folder, the one merge is made in
REMOTE_TIMEOUT = 10.0  # a remote that does not answer holds up a candidate no longer
FETCH_TIMEOUT = 120.0


def remote_git(project: Path, limit: float, *args: str) -> "bytes | None":
    """What `git ARGS` that asks a remote printed, or None when it failed or ran past LIMIT seconds. It never asks for a
    credential, and is ended with every process it started: an ssh left behind would hold the pipe open. What it said
    on stderr is dropped, since that may name a URL with a credential in it."""
    env = {**clean_env(), "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS_REQUIRE": "never",
           "GCM_INTERACTIVE": "never"}
    process = subprocess.Popen(["git", "-C", str(project), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, env=env, start_new_session=True)
    try:
        out = process.communicate(timeout=limit)[0]
    except BaseException as error:  # an interrupt too: in a session of its own, none reaches it
        with suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        if isinstance(error, subprocess.TimeoutExpired):
            return None
        raise
    return out if process.returncode == 0 else None


def settings(project: Path, key: str) -> "list[str]":
    """Every value the Git setting KEY has in PROJECT, the one that counts last."""
    return os.fsdecode(git(project, "config", "--get-all", key, optional=True) or b"").splitlines()


def push_urls(project: Path, remote: str) -> "list[str]":
    """The URLs a push to REMOTE goes to, each of them. Never recorded or printed: one may hold a credential."""
    return os.fsdecode(git(project, "remote", "get-url", "--push", "--all", remote, optional=True) or b"").splitlines()


def remote_url(project: Path, remote: str) -> str:
    """The one URL a push to REMOTE goes to, or "", which no Git command reaches: with several there is no one target."""
    urls = push_urls(project, remote)
    return urls[0] if len(urls) == 1 else ""


def branch_of(project: Path) -> str:
    """The branch PROJECT's checkout is on, as a full ref, or ""."""
    return os.fsdecode(git(project, "symbolic-ref", "-q", "HEAD", optional=True) or b"").strip()


def head_of(checkout: Path) -> str:
    return (git(checkout, "rev-parse", "HEAD") or b"").decode().strip()


def remote_heads(project: Path, remote: str, refs: "list[str]") -> "tuple[dict[str, str], str] | None":
    """({ref: its head} of the REFS that REMOTE holds, the branch its HEAD names or ""), or None when it cannot be read."""
    out = remote_git(project, REMOTE_TIMEOUT, "ls-remote", "--symref", "--", remote_url(project, remote), "HEAD", *refs)
    if out is None:
        return None
    heads, default = {}, ""
    for line in os.fsdecode(out).splitlines():
        value, _, name = line.partition("\t")
        if name == "HEAD" and value.startswith("ref: "):
            default = value[len("ref: "):]
        elif name in refs:  # a pattern matches by the tail of a name, so other refs are listed too
            heads[name] = value
    return heads, default


def may_push(refspec: str, branch: str) -> bool:
    """Whether the push REFSPEC may send BRANCH, a full ref. A source written short (`HEAD`, `topic`, `:`) counts as one that
    may: Git reads it by rules of its own."""
    source = refspec.lstrip("+").partition(":")[0]
    return not refspec.startswith("^") and (not source.startswith("refs/") or fnmatchcase(branch, source))


def default_ref(mode: str, branch: str, merges: "list[str]", upstream: str, remote: str, tracking: str) -> str:
    """The ref push.default MODE sends BRANCH to on REMOTE where no push refspec names one, or "". UPSTREAM is the remote
    of its upstream, MERGES that upstream's branches, TRACKING what `%(push)` says."""
    # Pushed to another remote than it is fetched from, `simple` is `current`. An older Git names no `%(push)` for it.
    if mode == "simple" and upstream and upstream != remote:
        return branch
    if not tracking:
        return ""
    if mode in ("upstream", "tracking"):
        return merges[0] if len(merges) == 1 and upstream == remote else ""
    if mode in ("current", "matching") or (mode == "simple" and (upstream != remote or merges == [branch])):
        return branch
    return ""


BRANCH_REFS = "refs/heads/"  # what a local branch's full ref starts with


def pushed_ref(project: Path, branch: str, remote: str) -> "tuple[str, str, str]":
    """(the ref of REMOTE that `git push` sends BRANCH to, "", ""), or ("", why that is no one ref for certain, the one
    upstream of another name there that `simple` alone keeps a push from)."""
    short = branch[len(BRANCH_REFS):]
    unnamed = "Git names no one branch that a push of %s goes to" % short
    pushes = settings(project, "remote.%s.push" % remote)
    reach = sum(may_push(one, branch) for one in pushes)
    if reach > 1 or len(push_urls(project, remote)) > 1:
        return "", "a push of %s goes to more than one destination" % short, ""
    if settings(project, "remote.%s.mirror" % remote)[-1:] not in ([], ["false"]):
        return "", unnamed, ""  # it sends every ref there is and takes away the others, whatever `%(push)` says
    said = os.fsdecode(git(project, "for-each-ref", "--format=%(push)%00%(push:remoteref)%00%(upstream:remotename)", branch, optional=True) or b"")
    tracking, named, upstream = (said.rstrip("\n").split("\0") + ["", "", ""])[:3]
    # `%(push:remoteref)` answers for a remote's push refspecs alone, and `%(push)` names the ref that tracks the
    # destination here, whose name a fetch refspec chose: the destination itself is what push.default makes it.
    renamed = ""
    if pushes or named:
        ref = named if reach else ""  # else named by a legacy `.git/remotes` file, whose other lines are not read
    else:
        mode, merges = (settings(project, "push.default") or ["simple"])[-1], settings(project, "branch.%s.merge" % short)
        ref = default_ref(mode, branch, merges, upstream, remote, tracking)
        if not ref and mode == "simple" and upstream == remote and len(merges) == 1 and merges[0] != branch and merges[0].startswith(BRANCH_REFS):
            renamed = merges[0][len(BRANCH_REFS):]
    return (ref, "", "") if ref.startswith(BRANCH_REFS) else ("", unnamed, renamed)


def find_target(project: Path) -> "dict[str, Any]":
    """Where the branch PROJECT's checkout is on pushes: {branch, remote, ref, head}, HEAD "" while the remote holds no
    such branch. What cannot be told is left out, with `why`: without `remote` there is nothing to ask at all."""
    if repository(project) is None:
        return {"why": "the project folder is no Git repository"}
    branch = branch_of(project)
    if not branch:
        return {"why": "the checkout is on no branch"}
    remote = os.fsdecode(git(project, "for-each-ref", "--format=%(push:remotename)", branch, optional=True) or b"").strip()
    if not remote or not push_urls(project, remote):
        # A remote the branch does not name is where a push by hand goes: `git push origin HEAD:other`, which no setting shows.
        others = os.fsdecode(git(project, "remote", optional=True) or b"").split()
        # Git reads these before any upstream. Their keys alone: a value may be a URL that holds a credential.
        stale = [key for key in ("branch.%s.pushRemote" % branch[len(BRANCH_REFS):], "remote.pushDefault")
                 if not all(push_urls(project, name) for name in settings(project, key)[-1:])]
        return {"branch": branch, "why": "the branch has no remote to push to",
                **({"beside": others[0]} if others else {}), **({"stale": " and ".join(stale)} if stale else {})}
    ref, why, renamed = pushed_ref(project, branch, remote)
    if not ref:
        return {"branch": branch, "remote": remote, "why": why, **({"renamed": renamed} if renamed else {})}
    read = remote_heads(project, remote, [ref])
    if read is None:
        return {"branch": branch, "remote": remote, "why": "the remote could not be read when the plan was made"}
    return {"branch": branch, "remote": remote, "ref": ref, "head": read[0].get(ref, "")}


# The guard refuses everyone in an open run a write to Git's config, this one included: the hooks' write guard.
PUSH_TO_UPSTREAM = "`git config push.default upstream`, which is the user's to run while the run is open (the guard refuses it to everyone in the run)"


def target_record(run: Path) -> "dict[str, Any]":
    """The run's TARGET_FILE, or {} when it has none or it cannot be read."""
    try:
        record = json.loads((run / TARGET_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) and target_shaped(record) else {}


TARGET_TEXTS = {"owed": ("candidate", "commit", "remote", "ref", "head"), "making": ("commit", "onto", "remote", "ref", "head"),
                "merged": ("commit", "remote", "ref", "head"), "conflict": ("head", "commit")}


def target_shaped(record: "dict[str, Any]") -> bool:
    """Whether RECORD holds what its readers take from it: a member can write in the run folder, and a record of
    another shape is read as none, never as a target."""
    texts = all(isinstance(record.get(key, ""), str) for key in ("branch", "remote", "ref", "head", "why"))
    whole = "ref" not in record or all(isinstance(record.get(key), str) for key in ("branch", "remote", "ref", "head"))
    parts = all(isinstance(record[part], dict) and all(isinstance(record[part].get(key), str) for key in keys)
                for part, keys in TARGET_TEXTS.items() if part in record)
    files = "conflict" not in record or (parts and isinstance(record["conflict"].get("files"), list)
                                         and all(isinstance(name, str) for name in record["conflict"]["files"]))
    return texts and whole and parts and files and isinstance(record.get("last", {}), dict)


def save_target(run: Path, record: "dict[str, Any]") -> None:
    atomic_write(run / TARGET_FILE, json.dumps(record) + "\n")


def record_target(run: Path, project: Path) -> None:
    """Record where the run's work is pushed, and the head there, as its plan is made. A later plan keeps the head the
    first one read: what moved since then moved during the run."""
    kept: "dict[str, Any]" = {}
    try:
        kept = target_record(run)
        if "ref" in kept and kept.get("branch") == branch_of(project):
            return
        record = find_target(project)
        save_target(run, record)
    except (OSError, ValueError) as error:  # never a reason to refuse a plan
        record = {"remote": "", "why": "it could not be recorded: %s" % error}
    event(run, "push-target", at="plan", state="recorded" if "ref" in record else "not checked", head=record.get("head"),
          why=record.get("why"))
    if "ref" not in record and "remote" in record:
        # Seen 2027-01-02: the branch had its upstream, of another name, and nothing said that one setting was missing.
        renamed = record.get("renamed")
        fix = (" Its upstream %s/%s has another name, which Git's default (push.default=simple) refuses to push to. To make it the "
               "target: %s." % (record["remote"], renamed, PUSH_TO_UPSTREAM) if isinstance(renamed, str) else "")
        print("PUSH TARGET not checked: %s.%s The run goes on, and cannot say whether the target moves" % (record["why"], fix))
    # Said once: a later plan that reads the same says nothing, whatever a comparison wrote to the record meanwhile.
    elif isinstance(record.get("beside"), str) and any(record.get(key) != kept.get(key) for key in ("branch", "why", "beside", "stale")):
        # Seen 2026-12-30: a run's work went out by `git push origin HEAD:<branch>`, and seven steps recorded
        # "not checked" where nobody read it.
        clear = ("clear or correct %s (no remote here has that name, and it wins over an upstream), then " % record["stale"]
                 if "stale" in record else "")
        print("PUSH TARGET not checked: %s, though the repository has the remote %s. Work pushed there by hand is not watched. "
              "Where the leader's charter names such a push, the branch needs an upstream first: "
              "%s`git branch --set-upstream-to=<remote>/<branch>`, which is the leader's to run, and where the two names differ "
              "%s. The run goes on, and cannot say whether the target moves" % (record["why"], record["beside"], clear, PUSH_TO_UPSTREAM))


def moved_target(project: Path, record: "dict[str, Any]") -> "tuple[str, str, str]":
    """("moved", "not moved" or "not checked", the head the remote holds now or "", why it was not checked)."""
    if "ref" not in record:
        return "not checked", "", record.get("why") or "no target is on record"
    if branch_of(project) != record["branch"]:
        return "not checked", "", "the checkout is not on %s, the branch of the plan" % record["branch"]
    read = remote_heads(project, record["remote"], [record["ref"]])
    if read is None:
        return "not checked", "", "the remote could not be read"
    head = read[0].get(record["ref"], "")
    if head == record["head"]:
        return "not moved", head, ""
    if not head:
        return "not checked", "", "the remote no longer holds that branch"
    # The run's own push, or its merge: the checkout holds that head already.
    if git(project, "merge-base", "--is-ancestor", head, "HEAD", optional=True) is not None:
        return "not moved", head, ""
    return "moved", head, ""


def compare_target(run: Path, project: Path, at: str, candidate: "dict[str, Any]") -> "dict[str, Any]":
    """Ask the remote whether the push target moved since the plan, record the answer (AT names the step) and say on the
    board what is new in it. The record after it: `owed` in it, the merge the run may make now, is there only once shared
    CANDIDATE landed. Never raises: what cannot be read is "not checked", and stops nothing."""
    record = target_record(run)
    if not record:  # no plan was recorded
        return record
    try:
        state, head, why = moved_target(project, record)
        record["last"] = {"at": at, "state": state, "head": head, "why": why}
        record.pop("owed", None)
        if (state == "moved" and candidate["mode"] == "shared" and candidate.get("landed") and not record.get("merged")
                and (record.get("conflict") or {}).get("head") != head):
            record["owed"] = {"candidate": candidate["candidate"], "commit": candidate["landed"], "remote": record["remote"],
                              "ref": record["ref"], "head": head}
        told = [state, head or why]
        news = target_news(record, candidate) if state != "not moved" and "remote" in record and told != record.get("told") else ""
        if news:
            record["told"] = told
        save_target(run, record)
        event(run, "push-target", at=at, state=state, head=head, why=why)
        if news:
            post_note(run, news)
    except (OSError, ValueError) as error:
        # The hooks go by the file: one that could not be written must not leave an older `owed` to be acted on here.
        record.pop("owed", None)
        event(run, "push-target", at=at, state="not checked", why=str(error))
    return record


def target_news(record: "dict[str, Any]", candidate: "dict[str, Any]") -> str:
    """What the last comparison in RECORD found, for the board: a move, or that it is not known."""
    last, name = record["last"], "%s %s" % (record["remote"], record.get("ref") or record["branch"])
    if last["state"] != "moved":
        return "PUSH TARGET not checked: %s: %s. Whether it moved during the run is not known." % (name, last["why"])
    if record.get("merged"):
        then = "The run made its one merge already: tell the leader, who decides how this one lands."
    elif candidate["mode"] != "shared":
        then = "The engine merges a moved target in a shared run alone: tell the leader, who decides how this work lands."
    else:
        then = ("Change no base now: once an accepted candidate is committed, `commit` prints the command for the one merge the "
                "engine makes of it.")
    return "PUSH TARGET MOVED: %s was at %s when the plan was made and is at %s, which this checkout does not hold. %s" % (
        name, record["head"][:12] or "no commit", last["head"][:12], then)


def post_note(run: Path, text: str, is_for_lead: bool = False) -> None:
    """Post TEXT in the coordinator's name to itself, read at its next turn and waking nobody by default; or, FOR LEAD,
    as a question to the leader, where an agent coordinates the run."""
    with board_lock(run, patient=True):
        state, posts = load(run)
        if state.get("closed"):
            return
        is_asked = is_for_lead and led_by_agent(state)
        post = {"seq": len(posts) + 1, "agent": COORDINATOR, "text": ("@%s " % LEAD if is_asked else "") + text,
                "time": time.strftime(STAMP), "to": [LEAD if is_asked else COORDINATOR], "ask": is_asked}
        state["pending_post"] = post
        save(run, state)
        append_post(run, post)
        del state["pending_post"]
        save(run, state)


def settle_landed(run: Path, project: Path, candidate: "dict[str, Any]") -> None:
    """After shared CANDIDATE landed: say which merge the run owes when its push target moved, else close it by its policy."""
    record = target_record(run)
    if candidate.get("merged") and record.get("merged"):  # no later candidate is that merge's
        record["merged"]["landed"] = True
        with suppress(OSError):
            save_target(run, record)
    record = compare_target(run, project, "commit", candidate)
    owed = record.get("owed")
    if not owed:
        if record.get("conflict") and not record.get("merged") and (record.get("last") or {}).get("state") != "not moved":
            say("PUSH TARGET: the engine cannot merge %s %s, and how this work lands is the leader's to say. The run stays "
                "open until then" % (record["remote"], record["ref"]))
            return
        close_landed(run)
        return
    say("PUSH TARGET MOVED: %s %s is at %s, so a push would be refused. The run stays open for its one merge of it, once no "
        "member is at work and the last piece has landed: %s %s %s %s merge %s -m '<message>'" % ((
            owed["remote"], owed["ref"], owed["head"][:12]) + tuple(map(shlex.quote, (
                "python3", os.path.abspath(__file__), str(run), str(project), str(candidate["candidate"]))))))


def members_at_work(run: Path) -> "list[str]":
    """The members of RUN that may be at work: one with a step and no end of its turn after it in the run's log, or one
    that may be editing. ValueError when the log cannot be read, which says nothing of who is at rest."""
    try:
        stepped, ended = turns_in(run)
    except OSError as error:
        raise ValueError("the run's log cannot be read (%s), so who is at work is not known" % error) from None
    state, posts = load(run, repair=False)
    return sorted(name for name, member in state["members"].items() if name != COORDINATOR and not member.get("killed")
                  and ((name in stepped and name not in ended) or may_be_editing(name, member, posts)))


def refuse_merge(run: Path, project: Path, candidate: "dict[str, Any]") -> None:
    """Raises while the checkout is not exactly what accepted CANDIDATE landed, or somebody may be changing it."""
    if not candidate.get("accepted") or not candidate.get("landed"):
        raise ValueError("candidate %s is not accepted and committed: the merge is made into accepted work alone" % candidate["candidate"])
    if head_of(project) != candidate["landed"]:
        raise ValueError("the checkout is not on %s, the commit candidate %s landed as" % (candidate["landed"][:12], candidate["candidate"]))
    if operation_open(project):
        raise ValueError("finish the Git operation already in progress before the merge")
    changed = pending_changes(project)
    if changed:
        raise ValueError("the checkout holds changes no commit has: %s" % ", ".join(shown(os.fsdecode(name)) for name in changed[:5]))
    check_current(run, candidate)
    working = members_at_work(run)
    if working:
        raise ValueError("%s may be at work in the checkout: merge once every member's turn has ended" % ", ".join("@" + name for name in working))
    # Asked before anything is merged: a merge no candidate can be prepared of would never be verified.
    if planned(str(run)) is None:
        raise ValueError("no plan is recorded, so nothing would prepare the merged tree as a candidate")
    refuse_unsettled(*load(run))
    inputs(run, "shared")


def merge_target(run: Path, project: Path, identifier: str, message: str) -> None:
    """The run's one merge of the push target that moved, into the work accepted candidate IDENTIFIER landed. It is made
    in a throwaway checkout and the user's is fast-forwarded to it, so a conflict, or a stop midway, leaves nothing half
    merged there. The remote's head is verified immediately before the checkout moves, not held through it: a push that
    arrives later is said on the board by the next comparison, the new candidate's `prepare`. The caller has the merged
    tree prepared as that candidate."""
    if finish_merge(run, project):
        return
    with board_lock(run):
        if load_state(run).get("closed"):
            raise ValueError(RUN_CLOSED)
        candidate = candidate_for(run, project, identifier)
        if candidate["mode"] != "shared":
            raise ValueError("the engine merges a moved push target in a shared run alone: tell the leader, who decides how "
                             "this work lands")
        record = target_record(run)
        if "ref" not in record:
            raise ValueError("no push target is on record (%s), so there is nothing to merge: plan again once the remote can be read" % (record.get("why") or "no plan was recorded"))
        if record.get("merged"):
            raise ValueError("the run made its one merge already (%s); `board.py %s dispatch` prepares its candidate. Tell the "
                             "leader if the target moved again" % (record["merged"]["commit"][:12], run))
        refuse_merge(run, project, candidate)
    record = compare_target(run, project, "merge", candidate)  # it may have moved on since the merge was owed
    if "owed" not in record:
        last, clash = record.get("last") or {}, record.get("conflict") or {}
        if clash and clash["head"] == last.get("head"):
            raise ValueError("the engine cannot merge %s into the accepted work%s, and the leader has it" % (
                clash["head"][:12], " (%s)" % ", ".join(map(shown, clash["files"])) if clash["files"] else ""))
        raise ValueError("the push target is %s%s: there is nothing to merge. `commit %s` compares again" % (
            last.get("state", "not checked"), " (%s)" % last["why"] if last.get("why") else "", identifier))
    owed = record["owed"]
    if (remote_git(project, FETCH_TIMEOUT, "fetch", "--quiet", "--no-tags", "--no-recurse-submodules", "--",
                   remote_url(project, owed["remote"]), owed["ref"]) is None
            or git(project, "cat-file", "-e", owed["head"] + "^{commit}", optional=True) is None):
        raise ValueError("%s %s could not be fetched: nothing was merged. Run this again once the remote answers" % (owed["remote"], owed["ref"]))
    refuse_moved_on(owed, (git(project, "rev-parse", "--verify", "-q", "FETCH_HEAD^{commit}", optional=True) or b"").decode().strip())
    if record["head"] and git(project, "merge-base", "--is-ancestor", record["head"], owed["head"], optional=True) is None:
        put_to_leader(run, record, "rewritten", "%s %s was rewritten during the run: %s no longer holds %s, and a merge would "
                      "bring back what was taken out. Nothing was merged." % (owed["remote"], owed["ref"], owed["head"][:12], record["head"][:12]), [])
    made = build_merge(run, project, record, message)
    with board_lock(run, patient=True):
        if candidate_for(run, project, identifier) != candidate:
            raise ValueError("the accepted candidate changed during the merge")
        refuse_merge(run, project, candidate)  # again: the remote and the hooks took their time
        refuse_branch(project, record)
        now = remote_heads(project, owed["remote"], [owed["ref"]])
        refuse_moved_on(owed, now[0].get(owed["ref"], "") if now else "")
        record["making"] = {**owed, "onto": owed["commit"], "commit": made}
        save_target(run, record)
        try:
            # `--no-squash`: a branch.<name>.mergeOptions of the user's would stage the merge and leave HEAD where it was.
            git(project, "merge", "--ff-only", "--no-squash", "--no-autostash", "--no-overwrite-ignore", made)
        except ValueError as error:
            raise ValueError(f"{error}\nnothing was merged: move them aside and run this again") from None
        if head_of(project) != made:  # a hook moved it on: the run's one merge is the commit that was made, or none
            raise ValueError("the checkout is at %s, not at %s, the merge that was made: no merge is recorded. Tell the leader" % (
                head_of(project)[:12], made[:12]))
        adopt_merge(run, record)
    written = pending_changes(project)
    if written:
        say("note: the checkout holds changes the merge did not bring (a post-merge or post-checkout hook?), and the new candidate "
            "would take them: %s" % ", ".join(shown(os.fsdecode(name)) for name in written[:5]), sys.stderr)


def refuse_branch(project: Path, record: "dict[str, Any]") -> None:
    """Raises unless the checkout is on the branch of the plan: another one at the same commit would take the merge."""
    if branch_of(project) != record["branch"]:
        raise ValueError("the checkout is not on %s, the branch of the plan: nothing was merged. Switch back and run this again" % record["branch"])


def refuse_moved_on(owed: "dict[str, Any]", head: str) -> None:
    """Raises unless HEAD, what the remote held when it was just asked, is the head the merge is owed of: one made of an
    older head would spend the run's one merge and leave the checkout behind its target. It says nothing of a push that
    arrives after the answer. Nothing is recorded, so the next try compares anew."""
    if head != owed["head"]:
        raise ValueError("%s %s %s while the merge was made: nothing was merged. Run `commit` again: it compares anew and prints "
                         "the merge that is owed now" % (owed["remote"], owed["ref"], "moved on to %s" % head[:12] if head else "could not be read"))


def put_to_leader(run: Path, record: "dict[str, Any]", state: str, why: str, files: "list[str]") -> NoReturn:
    """Raises WHY the merge RECORD owes cannot be made of the head the target has now, once the leader is told. `conflict`
    then holds that head, so it is owed no more, and the run is not closed by its policy meanwhile."""
    owed = record["owed"]
    post_note(run, why + " How this work lands is the leader's to say.", is_for_lead=True)
    # After the post: stopped between the two, the next try posts again and the leader is told either way.
    record["conflict"] = {"head": owed["head"], "commit": owed["commit"], "files": files[:20]}
    del record["owed"]
    save_target(run, record)
    event(run, "push-target", at="merge", state=state, head=owed["head"], files=files[:20])
    raise ValueError(why + " It is on the board for the leader: resolve nothing yourself") from None


def build_merge(run: Path, project: Path, record: "dict[str, Any]", message: str) -> str:
    """The commit that merges the target RECORD owes into the accepted work, made in a checkout of its own that is gone
    afterwards. A conflict, or a change the checkout cannot take, is recorded and put to the leader."""
    owed, home = record["owed"], run / TARGET_CHECKOUT
    git(project, "worktree", "remove", "--force", "--force", str(home), optional=True)  # one an earlier try was stopped in, locked or not
    try:
        git(project, "worktree", "add", "--force", "--detach", str(home), owed["commit"])
        try:
            # Under the repository's own identity, signing and hooks, as a member's merge is: it lands on the user's branch.
            git(home, "-c", "rerere.enabled=false", "merge", "--no-autostash", "--no-ff", "-m", message, owed["head"])
        except ValueError as error:
            files = [os.fsdecode(name) for name in (git(home, "diff", "--name-only", "--diff-filter=U", "-z") or b"").split(b"\0") if name]
            if not files:
                raise ValueError(f"the merge could not be made: {error}. Nothing was merged") from None
            why = ("The merge of %s %s (%s) into the accepted work (%s) conflicts in %s. It was given up: the checkout stands on the "
                   "accepted commit, with nothing half merged, and nothing is pushed." % (
                       owed["remote"], owed["ref"], owed["head"][:12], owed["commit"][:12], ", ".join(map(shown, files[:20]))))
            put_to_leader(run, record, "conflict", why, files)
        made, found = head_of(home), repository(project)
        run_data = found[1] if found else []
        entries = (git(home, "diff", "--no-renames", ALL_SUBMODULES, "--raw", "-z", owed["commit"], made) or b"").split(b"\0")
        barred = [os.fsdecode(name) for meta, name in zip(entries[::2], entries[1::2])
                  if is_run_data(name, run_data) or b"160000" in meta.lstrip(b":").split()[:2]]
        if barred:
            put_to_leader(run, record, "barred", "The commits of %s %s (%s) change %s, a submodule or Swarm's run data, which the "
                          "checkout cannot take unseen. Nothing was merged." % (
                              owed["remote"], owed["ref"], owed["head"][:12], ", ".join(map(shown, barred[:5]))), barred)
        return made
    finally:
        git(project, "worktree", "remove", "--force", str(home), optional=True)


def finish_merge(run: Path, project: Path) -> bool:
    """Record the merge an earlier try moved the checkout to and was stopped before recording. Whether there was one."""
    with board_lock(run, patient=True):
        record = target_record(run)
        making = record.get("making")
        # On another branch at the same commit it is not this run's merge: left as it is, for a return to the plan's branch.
        if not making or head_of(project) != making["commit"] or branch_of(project) != record.get("branch"):
            return False
        adopt_merge(run, record)
        return True


def adopt_merge(run: Path, record: "dict[str, Any]") -> None:
    """Record the merge RECORD says is in the making, which the checkout is on, as the run's one. Under the board lock."""
    merged = record.pop("making")
    state = load(run)[0]
    state["start"] = merged["commit"]  # what the target's commits changed is no member's work
    save(run, state)
    record["merged"] = merged
    record.pop("owed", None)
    save_target(run, record)  # last: cut short before it, `finish_merge` does this again
    event(run, "push-target", at="merge", state="merged", head=merged["head"], commit=merged["commit"])
    say("MERGED %s %s (%s) into the accepted work as %s. It is a new candidate: its checks run again and its verifier reviews the "
        "merge" % (merged["remote"], merged["ref"], merged["head"][:12], merged["commit"]))


def operation_open(root):
    """Whether a merge, a rebase, a cherry-pick or a revert stands half done in the repository ROOT."""
    return any(Path(os.fsdecode(git(root, "rev-parse", "--path-format=absolute", "--git-path", marker).rstrip(b"\n"))).exists()
               for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer"))


def commit(run, project, identifier, message, within=None):
    """Land the immutable verified tree, and publish its index only after the ref update succeeds. WITHIN names the
    repository to commit in when the project folder is none itself and holds some (`held_repositories`)."""
    nothing_to_commit = landed = False
    with tempfile.TemporaryDirectory() as scratch:
        with board_lock(run):
            candidate = candidate_for(run, project, identifier)
            if candidate["mode"] == "isolated":
                raise ValueError("an isolated candidate's commits are in the checkout once it is accepted: there is nothing to commit")
            if not candidate.get("accepted"):
                raise ValueError("this candidate is not accepted: run `accept` first")
            recovery = recovery_file(run, identifier)
            if recovery.exists():
                raise ValueError(f"a commit may already have landed; run `recover-index {identifier}` for this run")
            found, skip = commit_home(project, candidate, within)
            if within is not None and within in (candidate.get("landed_in") or {}):
                print("Already committed in %s: %s" % (shown(within), candidate["landed_in"][within]["commit"]))
                return
            root = found[0]
            parent, ref = ref_state(root)
            if operation_open(root):
                raise ValueError("finish the Git operation already in progress before committing")
            check_current(run, candidate, allow_closed=True)
            landing_guards(found, skip)
            live = Path(os.fsdecode(git(root, "rev-parse", "--path-format=absolute", "--git-path", "index").rstrip(b"\n")))
            original = index_snapshot(live)
            private = os.path.join(scratch, "index")
            if original is not None:
                data, mtime = original
                Path(private).write_bytes(data)
                # Git uses this timestamp to recheck files written within the index's timestamp resolution.
                os.utime(private, ns=(mtime, mtime))
            stage_verified(root, skip, private)
            tree = git(root, "write-tree", index=private).decode().strip()
            names = [name for name in git(root, "diff", "--cached", "--name-only", "--no-renames", "-z", index=private)
                     .split(b"\0") if name]
            modes = dict((entry.partition(b"\t")[2], entry.split()[0]) for entry in
                         git(root, "ls-files", "-s", "-z", index=private).split(b"\0") if entry)
            unread = [shown(os.fsdecode(name)) for name in names if in_worktree(name, skip)]
            if unread:
                raise ValueError("the commit would hold %s, which is Swarm's run data or a linked worktree and no source"
                                 % ", ".join(unread[:5]))
            # What Git stores is the file as its filters and line-ending rules convert it: a file a fresh checkout would
            # not bring back as the checks read it was never tested in the form the commit holds.
            checkout = Path(scratch) / "checkout"
            checkout.mkdir()
            git(root, "checkout-index", "--all", f"--prefix={checkout}/", index=private)
            turned, flipped, changed = [], [], set(names)
            # Each path whose bit already differed at `init`, with the mode Git recorded for it then.
            # "unknown" when `init` could not read them: every differing bit is then held to what the checks ran.
            drift = load_state(run).get("mode_drift")
            drifted = drift if isinstance(drift, dict) else None
            unknown = drift == "unknown"
            relinked = []
            for name, mode in modes.items():
                path = os.fsdecode(name)
                source, restored = root / path, checkout / path
                if mode == b"120000" and not in_worktree(name, skip):
                    # Git status passes over an entry marked assume-unchanged or skip-worktree, so staging leaves the
                    # target the index held: the checks followed the link on disk. As a file where links are files.
                    # Its kind too: a file holding the target's name is no link, though Git stores a link as those bytes.
                    def target(link):
                        try:
                            return (True, os.fsencode(os.readlink(link))) if link.is_symlink() else (False, link.read_bytes())
                        except OSError:
                            return None
                    if target(source) != target(restored):
                        relinked.append(shown(path))
                    continue
                if in_worktree(name, skip) or mode not in (b"100644", b"100755"):
                    continue
                try:
                    same = filecmp.cmp(source, restored, shallow=False)
                    # With core.filemode=false `git add` keeps the mode the index had, whatever the checks ran. Only
                    # files this commit changes, or whose difference is not the one `init` recorded: the same index
                    # mode, so the same bit on disk. A stray bit from before the run would refuse every commit, while
                    # one the run staged and then took back off would land unseen.
                    if same and bool(source.lstat().st_mode & stat.S_IXUSR) != (mode == b"100755") and (
                            name in changed or unknown or (drifted is not None and drifted.get(path) != mode.decode())):
                        flipped.append(path)
                except FileNotFoundError:
                    # A sparse checkout omits these paths from both the source and the private checkout.
                    same = not source.exists() and not restored.exists()
                if not same:
                    turned.append(shown(path))
            if relinked:
                raise ValueError("the commit would record the link %s, not what the checks read there: another target, or no link "
                                 "(its index entry is marked assume-unchanged or skip-worktree?). Clear the mark (`git "
                                 "update-index --no-assume-unchanged --no-skip-worktree <path>`), then prepare and test a "
                                 "new candidate" % ", ".join(relinked[:5]))
            if turned:
                raise ValueError("a fresh checkout of the commit would not bring back %s as the checks read it (a line-ending "
                                 "or filter rule converts it one way only). Fix the file or its .gitattributes rule, then "
                                 "prepare and test a new candidate" % ", ".join(turned[:5]))
            if flipped and keeps_modes(root):
                raise ValueError("the commit would record %s with another executable bit than the checks ran it with "
                                 "(core.filemode is false, so staging keeps the mode the index had). Stage the mode "
                                 "with %s (no file changes), then commit again%s" % (", ".join(map(shown, flipped[:5])), "; ".join(
                                     shlex.join(["git", "add", "--chmod=" + ("+x" if (root / path).lstat().st_mode & stat.S_IXUSR
                                                                             else "-x"), "--", ":(top,literal)" + path])
                                     for path in flipped), ". The run could not record at its start which bits already "
                                 "differed, so every one that differs is held to the checks" if unknown else ""))
            left = [shown(os.fsdecode(path)) for code, path in pending_changes(
                project if within is None else project / within, codes=True, git_index=private) if code[1:] != b" "]
            if left:
                raise ValueError("staging left %s apart from the index, so the commit would not hold the verified files; "
                                 "prepare and test a new candidate" % ", ".join(left[:5]))
            if source_digest(project) != candidate["digest"]:
                landed_files_stand(candidate)
            if tree == (git(root, "rev-parse", "-q", "--verify", "HEAD^{tree}", optional=True) or b"").decode().strip():
                publish_index(root, live, original, private, parent, ref, None, lock_owner(run))
                say("Nothing to commit: HEAD already holds the verified files")
                landed = note_landing(run, candidate, parent, within, parent)
                nothing_to_commit = True
        if nothing_to_commit:
            if landed:
                settle_landed(run, project, candidate)
            else:
                say(held_landing(run, project, identifier, candidate) or "")
            return
        # Release the board lock for hooks and signing, which can block on a build or user input.
        msg = pending_commit_hooks(root, private, scratch, message)
        if git(root, "write-tree", index=private).decode().strip() != tree:
            raise ValueError("a commit hook changed the verified Git tree; no commit was made")
        signing = git(root, "config", "--bool", "--get", "commit.gpgsign", optional=True) == b"true\n"
        revision = git(root, "commit-tree", tree, *(("-p", parent) if parent else ()),
                       *(("-S",) if signing else ()), "-F", str(msg)).decode().strip()
        # The hooks ran outside the board lock. Check the acceptance and source again before the ref update.
        with board_lock(run, patient=True):
            if candidate_for(run, project, identifier) != candidate:
                raise ValueError("the accepted candidate changed during the commit")
            check_current(run, candidate, allow_closed=True)
            try:
                publish_index(root, live, original, private, parent, ref, revision, lock_owner(run), recovery, within)
            except ValueError as error:
                if not recovery.is_file():
                    raise
                raise ValueError(f"{error}\nRecover the index with: {recover_command(run, project, candidate)}") from error
            try:
                landed = note_landing(run, candidate, revision, within, parent)
            except (OSError, ValueError) as error:  # only a held repository's commit raises here
                raise ValueError(f"commit {revision} landed in {shown(within)}, but the run could not record it ({error}). "
                                 f"Record it with: {recover_command(run, project, candidate)}") from error
            recovery.unlink(missing_ok=True)
        say(f"COMMITTED {identifier} {revision}" + (f" in {shown(within)}" if within is not None else ""))
        try:
            commit_hook(root, "post-commit")
        except (OSError, ValueError) as error:
            say(f"Post-commit hook failed: {error}", sys.stderr)
        if landed:
            settle_landed(run, project, candidate)
        else:
            say(held_landing(run, project, identifier, candidate) or "")


def mark_accepted(state: dict, posts: list, candidate: dict, project: Path) -> None:
    """Record on roster STATE that CANDIDATE is accepted: where the board counts failed verification cycles from again,
    and on each member it holds the READY of its that landed (`landed_ready`). A writer with nothing more to do goes on
    call: its agent and what it knows stay, its claims go."""
    state["accepted_seq"] = len(posts)
    members, ready = state["members"], readiness(state["members"], posts)
    held = [name for name in candidate["inputs"] if name in members]
    claimed = [claim for name in held for claim in claims(members[name])]
    for name in held:
        member = members[name]
        member["last_landed_seq"] = input_seq(candidate["inputs"][name])
        if (not writes(member) or not member.get("id") or name not in ready or not landed_ready(state, posts, name)
                or any(post["seq"] > member["last_landed_seq"] and name in briefed(post) for post in posts)):
            continue
        # A writer that claims no path handled what landed under nobody else's claim. A project Git cannot read lists
        # nothing: who handled a file is worth no refused acceptance.
        try:
            changed = [] if claims(member) else changed_names(project, candidate, state.get("start"), from_root=True)
            root = (repository(project) or (project,))[0]
            own = [path for path in (from_project(project, root, name) for name in changed)
                   if not any(path_covers(claim, path) for claim in claimed)]
        except ValueError:
            own = []
        put_on_call(member, own)


def _accept_locked(run, project, identifier):
    candidate = candidate_for(run, project, identifier)
    if candidate.get("partial"):
        raise ValueError("candidate %s holds only %s: a partial candidate tests pieces early and is never accepted. "
                         "Prepare one without --members once every worker is ready"
                         % (identifier, ", ".join("@" + name for name in candidate["members"])))
    if "check" in candidate and (candidate["check"] or {}).get("state") != "green":
        raise ValueError("candidate %s's checks are %s, not green: nothing a pass says can be accepted"
                         % (identifier, (candidate["check"] or {}).get("state")))
    if final_owed(candidate):
        raise ValueError("candidate %s's final checks have not passed on it: the engine runs them once its verifier's "
                         "VERIFIED is on the board, and `board.py %s checks` starts them where nothing runs them"
                         % (identifier, run))
    if not candidate.get("verified_by"):
        raise ValueError("no passing verification for this candidate: a verifier's NOT PASSED or NOT VERIFIED "
                         "withdraws an earlier pass. The candidate needs a new VERIFIED: the verifier runs test again, "
                         "or, where its checks run detached, reviews it and posts its verdict")
    if candidate.get("accepted"):
        check_current(run, candidate)
        state, posts = load(run)
        if "accepted_seq" not in state:
            mark_accepted(state, posts, candidate, project)
            save(run, state)
        # The index may have changed since the first acceptance, and the fingerprint leaves run data out: the
        # commit this retry prints the command for is guarded as the first one was.
        found = repository(project) if candidate["mode"] != "isolated" else None
        if found is not None:
            landing_guards(found)
        say(f"Already accepted {identifier}")
        if found is not None:
            say(landing(run, project, identifier))
        elif candidate["mode"] != "isolated" and (owed := held_landing(run, project, identifier, candidate)):
            say(owed)
        return candidate, None, "", True
    passing_verifier(run, candidate)
    check_current(run, candidate)  # its inputs, and the exact checkout `test` read, as the verdict route asks too
    state, posts = load(run)
    if accept_policy(state) == "user" and (state.get("approved") or {}).get("accept") != identifier:
        raise ValueError(f"accept is the user's under this run's policy: tell them candidate {identifier} passed; "
                         f"they approve it by typing /swarm-approve accept")
    verifier = candidate["verified_by"]
    # `files_pass` is the one matcher for the post this takes: `attention` recommends an accept by the same call, so
    # the report and this cannot disagree about which VERIFIED line lands the candidate.
    expected_line = f"VERIFIED {identifier} {candidate.get('commit') or candidate.get('digest')}"
    cutoff_seq = verdict_cutoff(posts, candidate)
    passes = [p for p in posts if p["seq"] > cutoff_seq and files_pass(p, verifier, candidate)]
    if not passes:
        raise ValueError(f"@{verifier} has not posted {expected_line} on the board")
    if not any(is_guarded(p, policy_of(state)) for p in passes):
        raise ValueError(f"this run takes a pass only with every new test confirmed (require_guarded=on), and @{verifier}'s "
                         f"pass of {identifier} was given before that and does not say so: @{verifier} confirms each fix's "
                         f"new test reaches the changed code and passes it again with unguarded []")
    owed = owed_passes(state["members"], posts, candidate, policy_of(state))
    if owed:
        raise ValueError(f"candidate {identifier} is not passed yet: {owed_note(owed)}. Wait for it, or retire a verifier "
                         "the run no longer needs")
    guidance, aside = None, ""  # ASIDE is said and owes nothing: with no GUIDANCE the candidate has landed
    if candidate["mode"] == "isolated":
        # A candidate built on a named base is accepted from whatever branch sits on that base, not from the
        # branch the checkout happened to be on when it was prepared.
        if "branch" in candidate and not candidate.get("onto"):
            branch = git(project, "symbolic-ref", "-q", "HEAD", optional=True)
            if (os.fsdecode(branch).strip() if branch else None) != candidate["branch"]:
                raise ValueError("the user checkout switched branches since the candidate was prepared: switch it back, or "
                                 "prepare a new candidate (dispatch, when a plan is recorded) and have it verified again")
        head = git(project, "rev-parse", "HEAD").decode().strip()
        if candidate.get("onto") and head not in {candidate["base"], candidate["commit"]}:
            raise ValueError("this candidate was built on %s, not on the checkout: deliver the verified commits from "
                             "the members' branches, or check out that base and accept again" % candidate["onto"])
        if head not in {candidate["base"], candidate["commit"]}:
            raise ValueError("the user checkout moved off the candidate's base: prepare a new candidate on it (dispatch, "
                             "when a plan is recorded) and have it verified again")
        if pending_changes(project):
            raise ValueError("the user checkout has pending changes; keep the verified candidate and report the blocker")
        moved = head != candidate["commit"]
        if moved:
            # By default a fast-forward overwrites an ignored file in the way of the new commit, a parent
            # folder's name included; refused, git names each one and the checkout stays as it was.
            try:
                git(project, "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", candidate["commit"])
            except ValueError as error:
                raise ValueError(f"{error}\nmove them aside and accept again") from None
        try:
            if git(project, "rev-parse", "HEAD").decode().strip() != candidate["commit"]:
                raise ValueError("the checkout did not reach the verified commit")
            if source_digest(project, pointers=True) != candidate["digest"]:
                raise ValueError("the checkout reached the commit but its files differ from the tested candidate")
        except BaseException as error:  # an interrupt too
            # A refused acceptance leaves the checkout where it found it; --keep never discards a local change.
            if moved and git(project, "reset", "--keep", head, optional=True) is None:
                raise ValueError(f"{error or type(error).__name__}; the checkout could not be rolled back safely") from error
            raise
    elif (found := repository(project)) is not None:
        # Built before the candidate is saved as accepted: a retry after that takes the "already accepted" path.
        landing_guards(found)
        guidance = landing(run, project, identifier)
    elif (changed := changed_repositories(run, project)):
        # No repository itself, and it holds some with the candidate's work in them: one commit each (`commit --in`).
        for folder in changed:
            home = repository(project / folder)
            if home is None:
                raise ValueError("%s is no longer a Git repository of its own" % shown(folder))
            landing_guards(home, held_skip(project / folder))
        candidate["lands_in"] = changed
        guidance = held_landing(run, project, identifier, candidate)
    elif held_repositories(project):
        # The candidate changed none of them: what it wrote lies outside, where nothing commits it.
        aside = outside_note(run, project, "The candidate changed no repository this folder holds, so no commit takes it")
    state, posts = load(run)
    if accept_policy(state) == "user" and (state.get("approved") or {}).get("accept") != identifier:
        raise ValueError(f"accept is the user's under this run's policy: tell them candidate {identifier} passed; "
                         f"they approve it by typing /swarm-approve accept")
    mark_accepted(state, posts, candidate, project)
    # What landed is where the run's work starts now, as `ready` keeps it; no READY may come before the next `prepare`.
    landed = candidate["commit"] if candidate["mode"] == "isolated" else (
        candidate.get("landed") or (git(project, "rev-parse", "--verify", "-q", "HEAD", optional=True) or b"").decode().strip())
    if landed:
        state["start"] = landed
    elif candidate["mode"] == "shared":
        state["start_in"] = held_heads(project)
    save(run, state)
    candidate["accepted"] = True
    if guidance is None:  # no commit follows: an isolated candidate, or a project with no repository
        candidate["landed_at"] = int(time.time())
    save_candidate(run, candidate)
    milestone_note = ""
    if candidate.get("mode") == "isolated" and candidate.get("commit"):
        try:
            said(land_milestone, run, *load(run), candidate, candidate["commit"])
        except (OSError, ValueError) as error:
            milestone_note = f"note: the candidate was accepted, but its milestone could not be settled ({error}); the next board command settles it"
    return candidate, guidance or aside or None, milestone_note, False


def accept(run, project, identifier):
    with board_lock(run):
        candidate, guidance, milestone_note, already_accepted = _accept_locked(run, project, identifier)
        partly = coverage_note(load(run)[1], identifier)
    if already_accepted:
        if candidate["mode"] == "isolated":
            close_landed(run)
        return
    say(f"ACCEPTED {identifier} {candidate['commit'] or candidate['digest']}")
    if partly:
        say(partly)
    if milestone_note:
        say(milestone_note, sys.stderr)
    if guidance:
        say(guidance)
    integration = candidate.get("worktree") or candidate["path"]
    if candidate["mode"] == "isolated":
        unlink_candidate(candidate)
    if candidate["mode"] == "isolated" and not remove_checkout(project, Path(integration), candidate["commit"]):
        say(f"Integration checkout retained at {integration}")
    if candidate["mode"] == "isolated":
        close_landed(run)


def typed_after(argv, action):
    """ARGV's words after its action: the action is the word after the run and project folders (argv[3]), so a folder
    named like an action (`verify.py test/.swarm/r test test c1 v`) is never taken for it."""
    return argv[argv.index(action, 3) + 1:]


def log_command(run, action, typed):
    """The command as typed, in the run's debug log beside board.py's own (tool="verify" tells them apart): written before
    the verification lock is taken, so a refused busy command shows too. recover-index is a repair, not a step: unlogged."""
    if action != "recover-index":
        event(run, "command", tool="verify", command=action,
              args=[arg if len(arg) <= 160 else arg[:160] + "…" for arg in typed])


class Preparation(NamedTuple):
    """The arguments of one `prepare`, checked, before anything is locked, stopped or written."""
    quick: "list[str]"
    raw: "list[str]"  # the --check values as given, class and all
    commands: "list[str]"
    classes: "list[str]"
    finals: "tuple[list[str], list[str]]"
    subset: "list[str] | None"
    allowed: "list[str] | tuple[str, ...]"
    symlinks: "tuple[str, ...]"
    gates: "list[tuple[str, str]]"
    probe: "str | None"
    plan: "list[str] | None"  # what --when-ready records


def read_prepare(args: argparse.Namespace, run: Path, project: Path) -> Preparation:
    """What `prepare` was asked for, or ValueError."""
    quick = list(dict.fromkeys(args.quick_check or []))
    raw = args.check or []
    # Quick ones first: the cheapest failure is found first, and one list is what a candidate records.
    commands, classes = planned_checks(quick, raw)
    finals = final_tier(commands, args.final_check or [])
    if bool(commands) == args.no_checks:
        raise ValueError("prepare takes --check or --quick-check commands, or --no-checks, and not both")
    if args.base is not None and args.mode != "isolated":
        raise ValueError("--base is for an isolated candidate; a shared one is the checkout as it stands")
    if args.base is not None and (not args.base.strip() or args.base.startswith("-")):
        # One starting with "-" would reach `git rev-parse` as an option.
        raise ValueError("--base takes a ref, such as a branch name or a commit")
    subset = None
    if args.members is not None and args.mode != "isolated":
        # A shared candidate is the whole checkout, edits of the other workers included: no part of it stands alone.
        raise ValueError("--members is for an isolated candidate; a shared one always holds every worker's edits")
    if args.members is not None and finals[0]:
        raise ValueError("--final-check runs on a candidate that passed, and a partial one is never accepted: leave it out")
    if finals[0] and not detached(load_state(run)):
        raise ValueError("--final-check is run by the engine once a candidate passed, which it does only with "
                         "detached_checks=on: turn that on with limit, or give the command with --check")
    if args.members is not None:
        subset = list(dict.fromkeys(n.strip().lstrip("@").lower() for n in args.members.split(",") if n.strip()))
        if not subset:
            raise ValueError("--members takes worker names, separated by commas")
    if args.baseline_diff and (args.mode != "isolated" or args.no_checks):
        # A shared candidate runs in the user's checkout, with dependencies no fresh checkout of its base has.
        raise ValueError("--baseline-diff is for an isolated candidate with checks")
    if args.revert_probe is not None:
        if args.no_checks or not args.revert_probe.strip():
            raise ValueError("--revert-probe takes the command that runs the candidate's tests, and runs once its checks passed: "
                             "it needs one and a --check")
        if names_project(args.revert_probe, project):
            raise ValueError("--revert-probe names the project by an absolute path, so it would run the changed files and not "
                             "the ones before them: give it a path relative to the folder it runs in")
    allowed = allowances(args.allow)
    if args.symlink and args.mode != "isolated":
        raise ValueError("--symlink is for an isolated candidate; a shared one already has the folder")
    if args.mode == "isolated" and (args.when_ready or args.symlink):
        refuse_isolated(project)  # before the plan is recorded: every READY after it would only find this out
    symlinks = validate_symlinks(project, args.symlink)
    gates, seen_gates = [], set()
    if args.gate:
        if not args.when_ready:
            raise ValueError("--gate is recorded with --when-ready: the board runs it on each worker's READY")
        if args.mode == "shared":
            raise ValueError("--gate is for an isolated candidate: a worker in the shared checkout cannot be gated alone")
        for raw_gate in args.gate:
            cls, cmd = split_gate(raw_gate)
            if cmd not in seen_gates:
                seen_gates.add(cmd)
                gates.append((cls, cmd))
    plan = None
    if args.when_ready:
        if subset is not None:
            raise ValueError("--when-ready plans the whole candidate; a partial one is prepared by hand")
        # The command as given, for `ready` to run again: every later READY that completes the team makes a
        # candidate from it, so no turn of the coordinator's is spent on a step the board's state decides.
        plan = [args.mode]
        plan.extend("--quick-check=" + check for check in quick)
        # As given, class and all: `same_plan` and the next prepare parse it as this one did.
        plan.extend("--check=" + check for check in raw if split_check(check)[1] not in quick)
        plan.extend("--final-check=" + check for check in args.final_check or [])
        plan.extend(f"--gate={cls}:{cmd}" for cls, cmd in gates)
        if args.no_checks:
            plan.append("--no-checks")
        if args.base is not None:
            plan.append("--base=" + args.base)
        for rule in args.allow or []:
            plan.append("--allow=" + rule)
        for link_name in symlinks:
            plan.append("--symlink=" + link_name)
        if args.baseline_diff:
            plan.append("--baseline-diff")
        if args.revert_probe is not None:
            plan.append("--revert-probe=" + args.revert_probe)  # last, as `planned` gives it back
    return Preparation(quick, raw, commands, classes, finals, subset, allowed, symlinks, gates, args.revert_probe, plan)


def record_plan(run: Path, plan: "list[str]", probe: "str | None") -> None:
    """Record PLAN as the run's, its --revert-probe command PROBE apart from it, where `planned` reads both.
    The probe goes first: cut short between the two, the earlier plan stands without its own, which is advice only. Where
    the other arguments are the earlier plan's, the plan file has nothing left to change and the new plan stands whole.
    The plan ends in a newline, which no version from before the option writes: the same plan saved by one is another text."""
    if probe is None:
        (run / PROBE_FILE).unlink(missing_ok=True)
    else:
        plan = plan[:-1]
        atomic_write(run / PROBE_FILE, json.dumps({"plan": json.dumps(plan) + "\n", "probe": probe}))
    atomic_write(run / PLAN_FILE, json.dumps(plan) + "\n")


def own_checks(run: Path) -> "dict[str, Any] | None":
    """The candidate on RUN's table whose own checks run now, and so hold the checkout's verification lock, or None."""
    table = table_of(run)
    check = check_of(table)
    return table if (check and check.get("state") == "running" and checks_running(run)
                     and running_record(run).get("token") == check.get("token")) else None


def make_way(run: Path, plan: "list[str]") -> bool:
    """Stop the checks RUN has running when PLAN, about to be recorded, asks for another candidate than theirs: they
    decide nothing any more, and hold the lock the plan needs. Whether they were stopped."""
    with board_lock(run):
        table = own_checks(run)
        # A partial candidate is no plan's: its checks are the coordinator's own, to wait for or to stop.
        return table is not None and not table.get("partial") and not same_plan(plan, table) and stop_checks(run, "superseded")


def busy_with_own(run: Path) -> str:
    """What to add to the refusal while RUN's own checks hold the lock, or ""."""
    table = own_checks(run)
    return "" if table is None else (
        ": the checks of candidate %s, which this run's plan started. They go on; `board.py %s checks --stop` ends them"
        % (table["candidate"], run))


def board_action(run: Path, project: Path, *command: str) -> int:
    """Run the board's COMMAND on RUN once the verification lock is let go. Its exit code."""
    # By the run's path through the project: the board reads the project off that path, and RUN is where the
    # run is stored, which is somewhere else when .swarm is a link.
    return subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("board.py")),
                           str(project / ".swarm" / run.name), *command]).returncode


@contextmanager
def action_lock(run: Path, project: Path, plan: "list[str] | None", wait: int) -> "Iterator[None]":
    """The verification lock for one action. For one that records PLAN the checks it makes void are stopped first
    (`make_way`), and queued again when it was then refused: the plan they belong to still stands."""
    stopped = plan is not None and make_way(run, plan)
    try:
        with verification_lock(lock_directory(project, run), wait):
            yield
        stopped = False
    except LockBusy as busy:
        raise LockBusy(str(busy) + busy_with_own(run)) from None
    finally:
        if stopped:
            board_action(run, project, "checks")


def main() -> None:
    try:
        act()
    except BoardBusy as error:
        sys.exit(str(error))  # in the board's own words, which start the line


def act():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("run", type=Path)
    parser.add_argument("project", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare", allow_abbrev=False)
    prep.add_argument("mode", choices=("shared", "isolated"))
    prep.add_argument("--check", action="append")
    prep.add_argument("--quick-check", action="append", metavar="COMMAND",
                      help="a check of seconds (a formatter, a linter): run before the other checks, and with --when-ready "
                           "once at once on the commit the run starts from, so a failure already there is known as such")
    prep.add_argument("--final-check", action="append", metavar="CLASS:COMMAND",
                      help="a check run once, by the engine, on the candidate its verifier passed and before it is accepted: "
                           "the whole suite, where each --check covers only what changed")
    prep.add_argument("--gate", action="append", metavar="CLASS:COMMAND",
                      help="compile or hygiene check run on each worker's isolated READY when gate=on (with --when-ready)")
    prep.add_argument("--no-checks", action="store_true")
    prep.add_argument("--base", help="build an isolated candidate on this ref instead of the checkout's HEAD")
    prep.add_argument("--allow", action="append", metavar="KIND:TARGET",
                      help="let one case past the diff guards: rewrite:<path>, reformat:<path>, newline:<path> or removed:<symbol>")
    prep.add_argument("--symlink", action="append", metavar="DIR",
                      help="ignored top-level folder to symlink into an isolated candidate checkout")
    prep.add_argument("--baseline-diff", action="store_true",
                      help="waive a check that fails on the candidate's base with the same output (isolated only)")
    prep.add_argument("--revert-probe", metavar="COMMAND",
                      help="once the checks passed, run this on the starting commit with the candidate's test files laid over "
                           "it, where it should fail: a pass there is recorded, since those tests do not guard the change")
    prep.add_argument("--members", help="a partial candidate of these workers, comma-separated: tested, never accepted")
    prep.add_argument("--keep-standing", action="store_true",
                      help="prepare nothing when the candidate on the table already holds these files, checks and reports")
    prep.add_argument("--when-ready", action="store_true",
                      help="record this command as the run's plan: the READY that completes the team prepares the "
                           "candidate and posts its test command to the verifier, now and after each rework")
    test = actions.add_parser("test", allow_abbrev=False)
    test.add_argument("candidate")
    test.add_argument("verifier")
    test.add_argument("--timeout", help="per-check timeout in seconds (overrides SWARM_VERIFY_TIMEOUT)")
    detached = actions.add_parser("checks", allow_abbrev=False,
                                  help="run a candidate's queued checks with no verifier (the board's waiter alone runs it)")
    detached.add_argument("candidate")
    detached.add_argument("--token", required=True)
    gate_cmd = actions.add_parser("gate", allow_abbrev=False,
                                  help="run a member's queued gate (the board's waiter alone runs it)")
    gate_cmd.add_argument("member")
    gate_cmd.add_argument("--token", required=True)
    actions.add_parser("accept", allow_abbrev=False).add_argument("candidate")
    landed = actions.add_parser("commit", allow_abbrev=False)
    landed.add_argument("candidate")
    landed.add_argument("-m", "--message", required=True)
    landed.add_argument("--in", dest="within", metavar="FOLDER",
                        help="the repository to commit in, for a project folder that is none itself and holds some")
    merging = actions.add_parser("merge", allow_abbrev=False,
                                 help="merge the push target that moved during the run into the committed candidate, once a run")
    merging.add_argument("candidate")
    merging.add_argument("-m", "--message", required=True)
    actions.add_parser("recover-index", allow_abbrev=False).add_argument("candidate")
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    run = args.run.resolve(strict=True)
    if run.parent != (project / ".swarm").resolve() or not (run / "members.json").is_file():
        raise ValueError("expected an initialized Swarm run in the specified project")
    private(run)
    log_command(run, args.action, typed_after(sys.argv, args.action))
    if args.action == "checks":
        sys.exit(checks_action(run, project, args.candidate, args.token))
    if args.action == "gate":
        sys.exit(gate_action(run, project, args.member, args.token))
    dispatching = False
    asked = read_prepare(args, run, project) if args.action == "prepare" else None
    with action_lock(run, project, asked and asked.plan, DEFAULT_ATTEMPT_TIMEOUT if args.action == "test" else 0):
        if asked is not None:
            quick, raw, gates, symlinks = asked.quick, asked.raw, asked.gates, asked.symlinks
            if asked.plan is not None:
                if load_state(run).get("closed"):  # before a check runs in the folder: `prepare` would refuse only after
                    raise ValueError(RUN_CLOSED)
                start_cmds = quick + [cmd for _, cmd in gates if cmd not in quick]
                apart = [cmd for _, cmd in gates if cmd not in quick]
                # The plan's other checks too, each for a short time and after the rest.
                full = [] if args.no_checks else list(dict.fromkeys(
                    cmd for cmd in (split_check(check)[1] for check in raw) if cmd not in start_cmds))
                start_cmds += full
                if args.mode == "isolated":  # its candidates run them in a checkout: measured in one, never the folder
                    apart += full
                record = start_checks(run, project, start_cmds, args.base, apart, symlinks, full,
                                      clears=args.mode == "shared") if start_cmds else {"checks": {}}
                for command in start_cmds:
                    entry = record["checks"][command]
                    if "skipped" in entry:  # one that ran keeps its exit (QUICK_ABSENT)
                        print("START CHECK %s: `%s`: %s" % ("not judged" if "exit" in entry else "not run", command,
                                                            entry["skipped"]))
                    elif entry["exit"]:
                        print("START CHECK FAILS: `%s` exits %d on the starting commit %s, before any member's work (log: %s). "
                              "It will fail for every candidate until that is fixed: when the log names a missing tool, "
                              "module or generated file, put the folder right now, before the team starts; else give the "
                              "files it names to a worker in the briefs now, or tell the user and plan without it"
                              % (command, entry["exit"], record["head"][:12], entry["log"]))
                    else:
                        print("START CHECK passes: `%s` on the starting commit %s" % (command, record["head"][:12]))
                    if entry.get("moved"):
                        print("START CHECK `%s` wrote new files in the folder: %s. They are no source, and were moved to %s, as "
                              "each candidate's will be" % (command, paths_said(entry["moved"]), entry["into"]))
                    if entry.get("changed"):
                        print("START CHECK `%s` left files changed in %s: %s" % (
                            command, "a checkout of the starting commit" if command in apart else "the folder",
                            ", ".join(entry["changed"])))
                # The folder was clean before each ran, so what it holds now is the checks' own output. Every candidate
                # would hold it, a shared commit would land it (found 2026-12-10: a build file in the user's commit),
                # and elsewhere the candidate's checks end dirty. Refused now, while it is one step to put right; the
                # files stay as they are, since someone may have edited the folder meanwhile. In a throwaway checkout
                # the user's folder is untouched, but a candidate's or a gate's checkout would end `dirty` the same
                # way on every run: refused too, once the probe ended (one cut short says nothing of a full run).
                wrote = [command for command in start_cmds if record["checks"][command].get("changed")
                         and (command not in apart or "exit" in record["checks"][command])]
                if wrote:
                    # Nothing was written: the plan the run had, if any, is still the one each READY uses.
                    standing = ("The earlier plan still stands" if planned(str(run)) is not None
                                else "No plan is recorded")
                    inside = [command for command in wrote if command not in apart]
                    named = " and ".join("`%s`" % command for command in wrote)
                    if inside:
                        tracked = list(dict.fromkeys(name for command in inside for name in record["checks"][command].get("tracked", ())))
                        # A coordinator nobody attends cannot restore a tracked file (the guard refuses `git checkout`).
                        advice = (
                            "A check that changes files Git tracks cannot be planned: run this command again without it, "
                            "and tell the user that it was left out and that %s %s theirs to put back (git checkout -- "
                            "FILE): until then a shared candidate is refused, since it would hold that change as the "
                            "work. A new file it left is to be removed too" % (", ".join(tracked), "is" if len(tracked) == 1 else "are")
                            if tracked else
                            "Remove the new files it left, have it write under a path Git ignores (list the path in "
                            ".git/info/exclude if the project's .gitignore is not yours to change) and run this command "
                            "again. One that would only write again cannot be planned: run this command again without it, "
                            "and tell the user it was left out")
                        raise ValueError(
                            "the plan is not recorded: %s wrote into the project folder%s (see START CHECK above). %s. %s"
                            % (named, ", or a checkout of the starting commit" if inside != wrote else "", standing, advice))
                    raise ValueError(
                        "the plan is not recorded: %s wrote files Git does not ignore in a checkout of the starting "
                        "commit (see START CHECK above; the project folder is untouched), and each candidate's or "
                        "gate's checkout would end dirty for it. %s. Have it write under a path Git ignores, or into "
                        "$SWARM_VERIFY_OUTPUT_DIR, and leave each --symlink link in place, and run this command "
                        "again; a check that changes tracked files cannot be planned: run this command again "
                        "without it, and tell the user it was left out"
                        % (named, standing))
                rewriting = {command: record["checks"][command]["rewrites"] for command in start_cmds
                             if record["checks"][command].get("rewrites")}
                if rewriting:
                    raise ValueError(
                        "the plan is not recorded: %s, so each candidate's checks would end dirty for it. It was tried in a "
                        "checkout of the starting commit, since the project folder is edited, and the folder is untouched. "
                        "%s: run this command again without it, and tell the user it was left out" % (" and ".join(
                            "`%s` changes files %s (%s)" % (command, "Git tracks" if args.mode == "shared" else "Git does not ignore",
                                                            ", ".join(names)) for command, names in rewriting.items()),
                            "The earlier plan still stands" if planned(str(run)) is not None else "No plan is recorded"))
                record_plan(run, asked.plan, asked.probe)  # only now: a refused plan leaves the earlier one
                record_target(run, project)
                dispatching = True
            if not dispatching:
                if asked.subset is None:  # no plan can hold a partial candidate, which is never accepted
                    refuse_off_plan(run, ((asked.commands, asked.classes), asked.finals))
                prepare(run, project, args.mode, None if args.no_checks else asked.commands, args.base, asked.subset,
                        args.baseline_diff, asked.allowed, args.keep_standing, asked.classes, symlinks, asked.finals, asked.probe)
        elif args.action == "test":
            test_candidate(run, project, args.candidate, args.verifier, args.timeout)
        elif args.action == "commit":
            if not args.message.strip():
                raise ValueError("the commit needs a message")
            commit(run, project, args.candidate, args.message, args.within)
        elif args.action == "merge":
            if not args.message.strip():
                raise ValueError("the merge needs a message")
            merge_target(run, project, args.candidate, args.message)
            dispatching = True
        elif args.action == "recover-index":
            recover_index(run, project, args.candidate)
        else:
            accept(run, project, args.candidate)
    if dispatching:
        # Prepared and handed to the verifier by the board, as each later READY will have it: one path for both. Run
        # once the lock above is let go, since the board's prepare takes it.
        sys.exit(board_action(run, project, "dispatch"))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"verification: {error}")
