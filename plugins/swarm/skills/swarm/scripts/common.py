"""Low-level helpers the board package and verify.py share. Imports neither of them."""
import os
import subprocess

RUN_CLOSED = "the run is closed"
HEAD_COMMIT = "HEAD^{commit}"
SCRIPTS = os.path.dirname(os.path.abspath(__file__))  # the folder of board.py and verify.py
GIT_ENV_STRIP = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
}


def clean_env():
    return {k: v for k, v in os.environ.items() if k not in GIT_ENV_STRIP}


def path_covers(claim, path):
    """Whether CLAIM, a member's paths= entry, covers PATH: the twin of the hooks' `pathCovers` (roster.ts), so both
    judge a claim alike (tests/parity.json `covers`). A folder covers everything under it; case is ignored."""
    if claim == ".":
        return True
    owner, target = claim.lower(), path.lower()
    return target == owner or target.startswith(owner + "/")


def atomic_write(path, value):
    import tempfile  # late: with shutil under it, half the import time of a command that writes nothing
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class GitTimeout(ValueError):
    """Git ran past the TIMEOUT `git` was given. A ValueError, so every caller that reads a Git failure still does;
    raised under `optional` too, since running out of time is no answer from Git."""


def git(path: "str | os.PathLike[str]", *args: str, optional: bool = False,
        index: "str | os.PathLike[str] | None" = None, data: "bytes | None" = None,
        timeout: "float | None" = None) -> "bytes | None":
    try:
        # Git translates its messages; toplevel() reads one, so they are asked for untranslated.
        env = clean_env()
        env["LC_ALL"] = "C"
        if index:  # an index of the caller's own, the repository's left as it is
            env["GIT_INDEX_FILE"] = index
        result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, env=env, input=data,
                                timeout=timeout)
    except subprocess.TimeoutExpired:
        raise GitTimeout("git %s did not end within %.1f seconds" % (" ".join(args[:3]), timeout)) from None
    except FileNotFoundError:
        if optional:
            return None
        raise ValueError("Git is required for isolated verification") from None
    if result.returncode == 0:
        return result.stdout
    if optional:
        return None
    raise ValueError(result.stderr.decode(errors="replace").strip() or "git failed")
