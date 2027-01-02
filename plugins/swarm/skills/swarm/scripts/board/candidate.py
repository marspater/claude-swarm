"""The candidate on the table and each member's gate, as the files say they stand. Starts and stops nothing."""
import contextlib
import json
import os
import re
import sys
import time

from common import atomic_write

from .commits import changed_files
from .journal import COORDINATOR, VERIFICATION_FILE, event, loaded_posts, lock_held
from .goals import unsettled
from .posts import is_team_ready, readiness
from .roster import detached, gate_on, has_pending_milestones, held, landed_commit, may_have_written, planned, policy_of, successor
from .text import relative_word, shown

GATE_FLAG = "--gate="


def actionable_candidate(table):
    """The candidate on the table a verifier could take now: unaccepted, its detached checks green or none to run (a
    partial candidate holds none: a verifier tests it by hand). None otherwise."""
    if not isinstance(table, dict) or table.get("accepted"):
        return None
    check = check_of(table)
    if table.get("no_checks") or not isinstance(check, dict) or check.get("state") == "green":
        return table
    return None


def candidate_stands(table: "dict | None", ready: dict) -> bool:
    """Whether the candidate on the table, a partial one included, is unaccepted and every report it holds still counts,
    by READY, what `readiness` finds."""
    return (isinstance(table, dict) and not table.get("accepted") and isinstance(table.get("inputs"), dict)
            and all(isinstance(seen, list) and seen and ready.get(name, {}).get("seq") == seen[0]
                    for name, seen in table["inputs"].items()))


def verifier_due(member: dict, table: "dict | None", ready: dict) -> bool:
    """Whether verifier MEMBER has something to test: the candidate on TABLE is one it could take now and stands. Not the
    one its predecessor's blocked verdict was about (`retest`): whether that one is tried again is the coordinator's word."""
    return (table is not None and actionable_candidate(table) is not None and candidate_stands(table, ready)
            and member.get("retest") != table.get("candidate"))


def landing_candidate(table: "dict | None", ready: dict, posts: "list[dict]") -> "str | None":
    """The candidate on the way to landing: it stands, its checks run or are green, and no verdict went against it. Its
    checks, its verdict or its accept is what the run waits for then. None for any other, a partial one among them: it is
    never accepted."""
    if not isinstance(table, dict) or table.get("partial") or not candidate_stands(table, ready):
        return None
    check = check_of(table)
    if check and check.get("state") not in (*LIVE_CHECK, GATE_PASSED):
        return None
    name = table.get("candidate")
    judged = next((post["outcome"] for post in reversed(posts) if post.get("outcome") and post.get("candidate") == name), "pass")
    return name if judged == "pass" else None


# verify.py's refusal while another verification action holds the checkout, and how long a waiter waits it out.
BUSY = "another verification action is already running"


def verification_running(d: str) -> bool:
    """Whether a verification action holds the lock of run D's checkout: the coordinator's own `commit` among them,
    which runs the repository's commit hooks, for minutes, after the turn that started it has ended."""
    import verify  # late
    try:
        folder = verify.lock_directory(verify.Path(os.path.dirname(os.path.dirname(os.path.abspath(d)))), d)
        return lock_held(str(folder / ".verification.lock"))
    except (OSError, ValueError):
        return False


def waiter_running(d):
    """Whether an owed dispatch's waiter runs for run D: it holds the waiter lock for as long as it serves."""
    return lock_held(os.path.join(d, ".dispatch-waiter"))


CHECKS_WAITER, CHECKS_RUNNING = ".checks-waiter", ".checks-running.json"
GATE_WAITER_PREFIX, GATE_RUNNING_PREFIX, JSON_EXT = ".gate-waiter-", ".gate-running-", ".json"
LIVE_CHECK = ("queued", "running")
# The state a gate that passed ends in: what lets its worker's commit into a candidate.
GATE_PASSED = "green"
RERUNNABLE = ("timeout", "infrastructure")
FAILING = ("exit", "signal", "output-limit", "failing-before")  # a result that is a code failure, as verify.py records it


def start_note(entry):
    """What a failed check's run on the start commit said: the log it fails there the same way with (a compared
    failure), the log of a run that only shows the same command failing there (the start record's word), or why it
    could not be judged there."""
    if entry.get("start_log") and entry.get("start_same"):
        return " (the start commit fails it the same way: log %s)" % entry["start_log"]
    if entry.get("start_log"):
        return " (the same command failed on the start commit: log %s)" % entry["start_log"]
    if entry.get("start_why"):
        return " (not the same on the start commit: %s)" % entry["start_why"]
    return ""


def sameness_measured(failing):
    """Whether every failed check was compared with the start commit and failed there the same way: what lets the route
    say so and wake nobody. A `start_log` that came from the start record (`verify.py`'s `settle`) only says the same
    command failed there, and one command can fail on another test on each side, so it is no such evidence: that
    failure routes as it did."""
    return bool(failing) and all(one.get("start_same") for one in failing)


UNPOSTED = ("killed", "superseded", "stopped")  # ends the board itself caused: whoever caused them knows
NO_RECOVERY = {"checks", "event", "account", "stats", "tail", "plan"}
QUEUED_STALE_S = 60  # a check queued this long with no waiter: none was started, or none can be
LOG_TAIL = 64 << 10
PATH_WORD = re.compile(r"[\w./-]+")


def resting(d: "str | None", state: dict, posts: "list[dict]") -> bool:
    """Whether run D is done and open for a follow-up: its last candidate landed, and nothing is on the board since
    its acceptance but the board's own word of the landing (its `approval` and `milestone` posts, which the engine
    writes after `accepted_seq` is set), and no milestone is started, planned or waiting at a boundary: after
    `milestone --next` the last milestone's landed candidate still stands, with only the start post after it.
    Read off those fields, never off a post's words."""
    if d is None or state.get("closed") or has_pending_milestones(state) or not landed_commit(table_of(d)):
        return False
    through = state.get("accepted_seq", 0)
    return all(post.get("approval") or post.get("milestone") for post in posts if post["seq"] > through)


def ready_to_accept(d, posts, table=None, policy=None, members=None):
    """`passed_candidate`, once its final checks have passed too: what `accept` takes."""
    table = table_of(d) if table is None else table
    return None if table and final_owed(table) else passed_candidate(d, posts, table, policy, members)


def final_due(d, posts, table, policy, members):
    """Whether the final checks of the candidate TABLE are to start now: it passed, and they were never started on it."""
    return (bool(table) and final_owed(table) and (check_of(table) or {}).get("tier") != FINAL_TIER
            and passed_candidate(d, posts, table, policy, members) is not None)


def passed_candidate(d, posts, table=None, policy=None, members=None):
    """The candidate id on verification.json (TABLE, when the caller already read it) if its verifier's pass is on the
    board and holds, whatever its final checks say, else None. A pass recorded by `verify.py test` is not yet one to act on: `accept` takes the verifier's VERIFIED
    post beside it, so POSTS must show one. `verify.py`'s own `files_pass`
    and `verdict_cutoff` answer that here, so the accept the report recommends is the one the command will take.
    POLICY is the run's: under require_guarded=on a pass that left a test unconfirmed is none (`verify.is_guarded`),
    and under each_verifier=on none of MEMBERS may still owe its own (`verify.owed_passes`)."""
    table = table_of(d) if table is None else table
    if not table or table.get("accepted") or table.get("partial") or not table.get("verified_by"):
        return None
    check = first_check(table)
    if isinstance(check, dict) and (check.get("state") != "green" or check.get("digest") != table.get("digest")):
        return None
    cand = table.get("candidate")
    if not isinstance(cand, str):
        return None
    import verify  # late, as this module takes verify: one matcher for the post an accept takes
    cutoff = verify.verdict_cutoff(posts, table)
    if not any(post["seq"] > cutoff and verify.files_pass(post, table["verified_by"], table)
               and verify.is_guarded(post, policy or {}) for post in posts):
        return None
    if verify.owed_passes(members or {}, posts, table, policy or {}):
        return None
    return cand if stale_pass(d, table) is None else None  # last: it reads every source file


def gate_file(d, prefix, name, suffix=""):
    """The gate file for NAME in run folder D. A member name is one name, so one that would name a path anywhere else
    is refused rather than opened or removed: the run folder holds every gate file."""
    path = os.path.join(d, prefix + name + suffix)
    if (not isinstance(name, str) or name in ("", ".", "..") or name != os.path.basename(name)
            or os.path.dirname(path) != os.path.normpath(d)):
        raise ValueError("member name %r does not name a gate file in %s" % (name, d))
    return path


def gate_waiter_running(d, name):
    return lock_held(gate_file(d, GATE_WAITER_PREFIX, name))


def gate_running_record(d, name):
    path = gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT)
    try:
        with open(path, encoding="utf-8") as f:
            running = json.load(f)
    except (OSError, ValueError):
        return {}
    return running if isinstance(running, dict) else {}


CPUS_PER_GATE = 4  # a compile takes about this many: `gate_slots=auto` gives each running gate its own


def gate_slots(state):
    """How many gates of the run may run at once."""
    slots = policy_of(state)["gate_slots"]
    return max(1, (os.cpu_count() or 1) // CPUS_PER_GATE) if slots == "auto" else int(slots)


def gate_has_slot(d, state, name):
    """Under the board lock: whether NAME's queued gate may start now, after every gate queued before it. Only a gate
    whose waiter lives counts: nothing else will end a dead one's turn. A gate a newer READY queued over still runs, so
    what runs is told by its running mark and not by the member's state."""
    queued = lambda one: (state["members"][one]["gate"].get("queued") or 0, one)
    running = before = 0
    for other, member in state["members"].items():
        gate_rec = member.get("gate")
        if other in (COORDINATOR, name) or not isinstance(gate_rec, dict) or not gate_waiter_running(d, other):
            continue
        if gate_running_record(d, other):
            running += 1
        elif gate_rec.get("state") == "queued" and queued(other) < queued(name):
            before += 1
    return running + before < gate_slots(state)


def plan_has_gates(d):
    plan = planned(d)
    return bool(plan and plan[0] == "isolated" and any(a.startswith(GATE_FLAG) for a in plan[1:]))


def gated_ready(d, state, member, revision):
    return gate_on(state) and bool(revision) and member.get("isolated") != "0" and plan_has_gates(d)


def open_gates(state, posts, live_only=False):
    """Members in readiness whose gate for that READY seq has not passed: one still queued or running, one that found a
    defect, and one that ended with nothing to judge (`timeout`, an infrastructure failure). Only a gate that actually
    passed lets a commit into a candidate; the others wait for a new READY, which is a new gate. LIVE_ONLY is the pane's
    list of gates still running, which is what it draws."""
    if not gate_on(state):
        return []
    members = state.get("members") or {}
    ready = readiness(members, posts)
    waiting = []
    for name, info in ready.items():
        gate_rec = (members.get(name) or {}).get("gate")
        if not isinstance(gate_rec, dict) or gate_rec.get("seq") != info.get("seq"):
            continue
        current = gate_rec.get("state")
        if current in LIVE_CHECK if live_only else current != GATE_PASSED:
            waiting.append(name)
    return waiting


def gate_item(d, state, posts):
    """attention's `gate` item: a gate that ended with nothing to judge, so its commit is in no candidate and the
    member was told nothing it could act on. It stands until the member reports READY again (a new gate) or the run
    closes; a gate that found a defect speaks through its NOT PASSED post and its findings instead."""
    if d is None or not gate_on(state) or state.get("closed"):
        return None
    members = state.get("members") or {}
    for name, info in readiness(members, posts).items():
        gate_rec = (members.get(name) or {}).get("gate")
        if not isinstance(gate_rec, dict) or gate_rec.get("seq") != info.get("seq") or gate_rec.get("state") not in RERUNNABLE:
            continue
        why = gate_rec.get("reason") or gate_rec.get("state")
        return {"kind": "gate", "member": name, "seq": info.get("seq"),
                "text": "@%s's gate on its READY ended %s: not a rejection of anyone's work, and its commit is in no "
                        "candidate. Have it report READY again once the gate can run, or tell the user it cannot"
                        % (name, why)}
    return None


TURN_FILES = ".turn-files.json"  # {"at_ns", "names"}: `note_turn_files`' record of the last writer's turn end
TURN_FILES_TIMEOUT = 10  # seconds for its Git calls together


def table_of(d):
    """verification.json of run D as a dict, or None."""
    try:
        with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
            table = json.load(f)
    except (OSError, ValueError):
        return None
    return table if isinstance(table, dict) else None


def note_turn_files(d: str, at_ns: int) -> None:
    """A writer's turn ended at AT_NS while the checks of run D's shared candidate run: record the checkout's untracked
    files, but the output an earlier check is known to have written: these checks may write it anew. One named there may
    be the writer's, whatever its times say later (`verify.check_output_of`). A listing Git fails leaves the record of an earlier end, which verify reads as none for this one."""
    table = table_of(d)
    if not table or table.get("mode") != "shared" or (check_of(table) or {}).get("state") != "running":
        return
    import verify  # late
    with contextlib.suppress(OSError, ValueError):
        found = verify.untracked_sources(verify.Path(table["path"]), deadline=time.monotonic() + TURN_FILES_TIMEOUT)
        names = sorted(map(os.fsdecode, found))
        atomic_write(os.path.join(d, TURN_FILES), json.dumps({"at_ns": at_ns, "names": names}))


def end_open_turn(d: str, name: str, member: dict) -> None:
    """MEMBER, called NAME, is being retired: log the end of a turn of its still open, with the files there now, as the
    hooks do for one that ends by itself. No later line would, and each file written after it would pass for its own.
    One at rest keeps the end it has. A log that cannot be read says nothing, so nothing is logged."""
    if not may_have_written(member):
        return
    import verify  # late
    with contextlib.suppress(OSError, ValueError):
        stepped, ended = verify.turns_in(verify.Path(d))
        if name in stepped and name not in ended:
            at_ns = time.time_ns()
            event(d, "turn-over", member=name, at_ns=at_ns)
            note_turn_files(d, at_ns)


def check_of(table):
    """The `check` of the candidate on the table while it is unaccepted, else None."""
    if not table or table.get("accepted") or not isinstance(table.get("check"), dict):
        return None
    return table["check"]


FINAL_TIER = "final"  # `tier` on the check record of a candidate's final checks; the checks of every candidate have none


def tier_field(check: "dict | None") -> dict:
    """The `tier` of CHECK's record, for an event or a post that names it: only a final one has any."""
    return {"tier": check["tier"]} if check and check.get("tier") else {}


def first_check(table: "dict | None") -> "dict | None":
    """The record of the checks every candidate runs, which a pass is judged on: `check`, or where the final ones
    have taken that place, the one they were started over (`first_check`)."""
    table = table or {}
    check = table.get("check")
    return table.get("first_check") if isinstance(check, dict) and check.get("tier") == FINAL_TIER else check


def finals_of(table: dict) -> "tuple[list[str], list[str]]":
    """(commands, classes) of the final checks of candidate TABLE, empty without any."""
    return table.get("final_checks") or [], table.get("final_classes") or []


def tier_tested(table: dict) -> dict:
    """Candidate TABLE with the checks its `check` record is of: its final ones for the final tier, else as it is. To
    run and to name them only: the record saved is always TABLE itself."""
    if tier_field(table.get("check")).get("tier") != FINAL_TIER:
        return table
    commands, classes = finals_of(table)
    return {**table, "checks": commands, "classes": classes}


def final_owed(table: dict) -> bool:
    """Whether candidate TABLE has final checks that have not passed on its files: it cannot be accepted yet."""
    check = table.get("check")
    return bool(table.get("final_checks")) and not (
        isinstance(check, dict) and check.get("tier") == FINAL_TIER and check.get("state") == "green"
        and check.get("digest") == table.get("digest"))


def final_note(table: dict) -> str:
    """What the verifier of candidate TABLE is told of its final checks still to run, or ""."""
    return (" The engine runs its final checks after your pass: %s. Run none of them yourself." % ", ".join(
        "`%s`" % command for command in finals_of(table)[0])) if final_owed(table) else ""


def red_before(table: dict) -> "list[dict]":
    """The final checks of candidate TABLE that ended green although they fail, as they do on the commit the run began
    from (`verify.final_on_start`)."""
    return [one for one in (check_of(table) or {}).get("results") or [] if one.get("reason") == "waived" and one.get("start_same")]


def write_table(d, table):
    """Under the board lock, always: verify.py writes the same file under it."""
    import verify  # late: verify.py imports this module
    verify.save_candidate(verify.Path(d), table)


def checks_running(d):
    """Whether the checks waiter of run D runs: it, and the verify.py process it passes the lock to, hold it."""
    return lock_held(os.path.join(d, CHECKS_WAITER))


def detached_for(table, state):
    """Whether TABLE's candidate runs its checks detached: the policy it was prepared under, else (prepared before
    0.5.0 recorded it) the run's."""
    recorded = table.get("detached") if isinstance(table, dict) else None
    return recorded if isinstance(recorded, bool) else detached(state)


def holds_back(member, on):
    """Whether verifier MEMBER starts only once the checks are green: its after_checks=, else the policy ON."""
    flag = member.get("after_checks")
    return flag == "1" if flag in ("0", "1") else on


def holding(members, on):
    return {name for name, member in members.items()
            if member.get("role") == "verifier" and not member.get("killed") and holds_back(member, on)}


def held_verifiers(d, state):
    """The verifiers that wait while the unaccepted candidate's checks are anything but green."""
    table = None if d is None or state.get("closed") else table_of(d)
    check = check_of(table)
    if not check or check.get("state") == "green":
        return set()
    return holding(state["members"], detached_for(table, state))


def waiting_verifiers(d: "str | None", state: dict) -> "set[str]":
    """The verifiers no one starts now: `held_verifiers`, and every holding one while a verification action runs for a
    plan that queues checks. The plan's `prepare` runs with the board lock let go and writes the check record only
    when it returns: a poll in between saw a ready team and no check, and the verifier was started with no candidate
    to test (seen 2026-12-07: 204k tokens). The lock is the signal, so a `prepare` that failed holds nobody. The same
    while the team is ready and that plan prepares nothing because a READY left a part unsettled (`unsettled`)
    or has a gate that has not passed: the coordinator, woken for the part, was told to start the verifier too, minutes before any green (seen 2026-12-27).
    Not while a candidate it could take stands, nor before the team is ready, when `reviews=` starts one early. Also a
    verifier's successor, until the dispatch owed to it (`for`) has brought its command or failed."""
    owed, held = state.get("owed_dispatch"), held_verifiers(d, state)
    by_checks = bool(held)
    if isinstance(owed, dict) and owed.get("for") and not owed.get("failed") and not state.get("closed"):
        held = held | {owed["for"]}
    if by_checks or d is None or state.get("closed") or not detached(state):
        return held
    import verify  # late
    given = verify.plan_arguments(planned(d) or [])[0]
    if not (given["--check"] or given["--quick-check"]):  # a quick check is a check of the candidate too
        return held
    members, posts, table = state["members"], loaded_posts(d), table_of(d)
    ready = readiness(members, posts)
    is_testable = bool(actionable_candidate(table)) and candidate_stands(table, ready)
    is_unprepared = not is_testable and is_team_ready(members, ready) and bool(unsettled(members, posts, ready) or open_gates(state, posts))
    return held | holding(members, True) if is_unprepared or verification_running(d) else held


def failing_class(check):
    """The class of the first result that is not green, or None."""
    return next((result.get("class") for result in check.get("results") or []
                 if isinstance(result, dict) and result.get("reason") not in (None, "waived", "skipped")), None)


def stale_candidate_refusal(candidate: "str | None", why: Exception, has_plan: bool) -> str:
    """Why `checks` queues nothing for CANDIDATE, whose files changed since it was prepared (WHY), and what makes the
    next one. `dispatch` only where a plan is recorded (HAS_PLAN): without one it prepares nothing."""
    remedy = ("Run dispatch, which prepares the candidate from the files as they are now and queues its checks" if has_plan
              else "It was prepared by hand and no plan is recorded, so dispatch would prepare nothing: run the same "
                   "verify.py prepare again on the files as they are now, then checks")
    return ("nothing to rerun: candidate %s is no longer what its checks would test (%s). %s; when a check itself wrote "
            "the files, remove them first and have it write under an ignored path" % (candidate, why, remedy))


def running_record(d):
    try:
        with open(os.path.join(d, CHECKS_RUNNING), encoding="utf-8") as f:
            running = json.load(f)
    except (OSError, ValueError):
        return {}
    return running if isinstance(running, dict) else {}


def drop_running_record(d: str, token: "str | None") -> None:
    """Remove the running record when it is of the checks TOKEN names: another candidate's is all that says which command
    a crash left running."""
    if running_record(d).get("token") == token:
        with contextlib.suppress(OSError):
            os.remove(os.path.join(d, CHECKS_RUNNING))  # NOSONAR pythonsecurity:S8707: a fixed name in the run folder the command was given


def superseded_checks(d, table):
    """Whether the checks of a candidate the board has since moved past, or that a plan recorded since asks others
    of, are still to end: running, they hold the verification lock, so the BUSY a planned prepare met is theirs and
    stopping them lets the new candidate be prepared; queued, they would take the lock before it once it frees."""
    import verify  # late: verify.py imports this module
    check = check_of(table)
    if not check or check.get("state") not in LIVE_CHECK:
        return False
    if check["state"] == "running" and (running_record(d).get("token") != check.get("token") or not checks_running(d)):
        return False
    if not table.get("partial") and verify.off_plan(planned(d), verify.checks_of(table)):  # no plan holds a partial one
        return True
    try:
        verify.check_inputs(verify.Path(os.path.abspath(d)), table)
    except Exception:  # whatever makes the candidate no longer current
        return True
    return False


def mentioned_paths(table, failing):
    """The paths the last LOG_TAIL bytes of each failing log name, relative to the candidate checkout. Wording read: a
    check's output is prose, not a field. Any error reaches the caller, which routes to the coordinator (fails closed)."""
    roots = list(dict.fromkeys([table["path"].rstrip("/"), os.path.realpath(table["path"])]))
    found = set()
    for result in failing:
        with open(result["log"], "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - LOG_TAIL))
            text = f.read().decode("utf-8", "replace")
        found.update(filter(None, (relative_word(word, roots) for word in PATH_WORD.findall(text))))
    return found


def judged_commits(d, answer, rejects, members, posts):
    """{worker: the commit a verdict on candidate ANSWER judges its work at} for each of REJECTS: the candidate's own, or,
    with no candidate, the worker's newest READY's. {} for a shared candidate, whose files are in no commit."""
    if answer:
        table = table_of(d) or {}
        known = [table, *(one for one in table.get("superseded") or [] if isinstance(one, dict))]
        commit = next((one.get("commit") for one in known if one.get("candidate") == answer), None)
        return {successor(name, members): commit for name in rejects} if commit else {}
    ready = {successor(post.get("subject", post["agent"]), members): post.get("revision")
             for post in posts if post.get("kind") == "ready"}
    return {name: ready[name] for name in (successor(one, members) for one in rejects) if ready.get(name)}


def place_findings(d, raised, pairs):
    """Hold each new finding of RAISED to the work done since the last review of the piece, and drop a `missed` that says
    nothing. PAIRS is, for each worker rejected, (the commit the verdict before judged, the one this one does): with either
    unknown, or both the same, nothing is compared. ValueError names a finding with no `path`, or one in a file no such
    pair's diff holds that is not `missed`. A diff Git cannot read holds no file."""
    fresh = [entry for entry in raised if "id" not in entry]
    if any(not old or not new or old == new for old, new in pairs):
        for entry in fresh:
            entry.pop("missed", None)
        return
    home, changed = os.path.dirname(os.path.dirname(os.path.abspath(d))), set()
    for old, new in pairs if any("path" in entry for entry in fresh) else ():
        changed.update(path for _, path in changed_files(home, new, old, (), dots="..") or () if path is not None)
    for number, entry in enumerate(fresh, 1):
        if "path" not in entry:
            raise ValueError("new finding %d names no file: this is not the first verdict on the piece, so each new finding "
                             "gives its file in path" % number)
        if entry["path"] in changed:
            entry.pop("missed", None)
        elif not entry.get("missed"):
            raise ValueError("%s is not among the files changed since %s, which the last verdict on the piece judged. If that "
                             "review missed the defect, give the finding missed: true (the coordinator then decides on it); "
                             "a remark that fails nothing goes in the note"
                             % (entry["path"], " and ".join(sorted(old[:12] for old, _ in pairs))))


def changes_by_worker(d, table, posts):
    """{path from the project: {workers}} over the READY ranges the candidate holds, as `ready` recorded each."""
    home = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    by_seq = {post["seq"]: post for post in posts}
    owners = {}
    for name, (seq, revision) in table["inputs"].items():
        post = by_seq.get(seq) or {}
        if not revision or not post.get("base"):
            continue  # no commit, or no range on record: nothing names its files
        files = changed_files(home, revision, post["base"], post.get("except") or [])
        if files is None:
            raise ValueError("git could not list the files of @%s's READY" % name)
        for _, path in files:
            if path is not None:
                owners.setdefault(path, set()).add(name)
    return owners


# A test file, by a folder or a name every common runner uses: "tests/a.py", "src/__tests__/a.ts", "test_a.py", "a.test.ts",
# "a_test.go", "FooTests.swift". Not "latest.py", "contest/a.py" or "src/testing.ts".
TEST_FILE = re.compile(r"(?:^|/)(?:[Tt]ests?|__tests__|[Ss]pecs?)/|(?:^|/)test_[^/]*$|[._-](?:tests?|spec)\.[^/.]+$|(?:Tests?|Spec)\.[^/.]+$")


# A document, by what it is called or where it lies: a file a repository describes itself in, or prose under a documentation
# folder. "README.md", "pkg/CHANGELOG.rst", "docs/audits/a.md", "changelog/pending/1.md". Not "docs/conf.py" or
# "docs/requirements.txt", which are no prose, nor "CLAUDE.md", "docs/AGENTS.md", "agents/worker.md", "skills/x/docs/a.md",
# ".github/x/README.md" or "tests/docs/a.md": a program reads an instruction file, a member's method, a template and test
# data, and a change to one changes what it does.
# shortcut: a folder's name says who reads its prose; upgrade to a policy naming the run's documents if a project keeps
# prose a program reads under docs/.
PROSE = frozenset((".md", ".markdown", ".rst", ".adoc"))
DOCUMENT_FOLDERS = frozenset(("doc", "docs", "documentation", "changelog", "changelogs"))
DOCUMENT_NAMES = frozenset(("readme", "changelog", "changes", "history", "contributing", "code_of_conduct", "security",
                            "support", "privacy", "license", "licence", "notice", "authors"))
PROGRAM_FOLDERS = frozenset(("agents", "skills", "commands", "prompts", "templates", "fixtures", "testdata", "snapshots",
                             "__snapshots__"))
# What an agent is told, in any folder, "CLAUDE.local.md" too: the name before its first dot.
INSTRUCTION_NAMES = frozenset(("claude", "agents", "skill", "gemini", "copilot-instructions"))


def is_document(path: str) -> bool:
    """Whether PATH is a document, which no check runs and no program reads. The test rule (`TEST_FILE`, in any case), a
    hidden folder, a folder of PROGRAM_FOLDERS and a name of INSTRUCTION_NAMES each win over its folder: unsure is no
    document."""
    lowered = path.lower()
    *folders, name = lowered.split("/")
    stem, extension = os.path.splitext(name)
    read_by_a_program = TEST_FILE.search(path) or TEST_FILE.search(lowered) or stem.split(".")[0] in INSTRUCTION_NAMES or any(
        one.startswith(".") or one in PROGRAM_FOLDERS for one in folders)
    if extension not in PROSE or read_by_a_program:
        return False
    return stem in DOCUMENT_NAMES or not DOCUMENT_FOLDERS.isdisjoint(folders)


def changed_tests(d: str, state: dict, table: dict) -> "list[str]":
    """The test files candidate TABLE of run D changes, sorted; none where Git cannot say (no repository)."""
    import verify  # late: verify.py imports this module
    try:
        project = os.path.dirname(os.path.dirname(os.path.abspath(d)))
        return [path for path in verify.changed_names(project, table, state.get("start")) if TEST_FILE.search(path)]
    except ValueError:
        return []


def route_of(d, table, failing, posts):
    """(owner or None, why, the named files the owners changed) for a code failure. Fails closed: whatever cannot be
    read sends it to the coordinator."""
    if not failing or any(result.get("reason") == "failing-before" for result in failing):
        return None, "no-owner", []
    try:
        changed = changes_by_worker(d, table, posts)
        all_hits, all_owners = set(), set()
        unattributed_known, unattributed_missing = False, False
        for result in failing:
            mentioned = mentioned_paths(table, [result])
            hit = mentioned & set(changed)
            if not hit:
                if any(os.path.isfile(os.path.join(table["path"], path)) for path in mentioned):
                    unattributed_known = True
                else:
                    unattributed_missing = True
                continue
            all_hits.update(hit)
            all_owners.update(name for path in hit for name in changed[path])
    except Exception:  # fail closed: an unreadable log or range routes to the coordinator
        return None, "no-owner", []
    if len(all_owners) > 1:
        return None, "many-owners", sorted(all_hits)
    if unattributed_missing:
        return None, "no-owner", []
    if unattributed_known:
        return None, "unchanged-file", []
    if len(all_owners) == 1:
        return all_owners.pop(), "one-owner", sorted(all_hits)
    return None, "no-owner", []


def failed_anew(check: dict, failing: "list[dict]") -> bool:
    """Whether FAILING, results of CHECK, fail for the first time on this candidate's files: in its first run, or in a
    later one that is the first to reach them."""
    before = {one.get("command") for one in check.get("failed_before") or []}
    return check.get("tries", 1) == 1 or bool(before) and not any(one.get("command") in before for one in failing)


def rerun_no_owner(d, table, posts):
    """Whether the checks on the table are run once more before anyone hears of them: they ended a code failure that
    no worker's change explains, no result failed before the work, it is this candidate's first run, and the candidate
    still holds. The failure is then often the machine's (seen live: an xcodebuild test host crashed, the coordinator
    paid 216k tokens for it, and the rerun passed). A check the first run left unrun has its first run in the second. One
    that ran past its limit is never run again unasked."""
    check = check_of(table)
    if not check or check.get("state") != "code-failure":
        return False
    results = [one for one in check.get("results") or [] if isinstance(one, dict)]
    failing = [one for one in results if one.get("reason") in FAILING]
    if (not failing or not failed_anew(check, failing)
            or any(one.get("reason") in ("failing-before", "timeout") for one in results)):
        return False
    if route_of(d, table, failing, posts)[1] != "no-owner":
        return False
    import verify  # late: verify.py imports this module
    try:
        verify.check_inputs(verify.Path(os.path.abspath(d)), table)
    except (OSError, ValueError, KeyError, TypeError):  # the work moved on: nobody would test these files again
        return False
    return True


ROUTE_WHY = {"failing-before": "the start commit fails the check in the same way",
             "no-owner": "the logs name no file a worker changed, or the check failed before any work",
             "unchanged-file": "the logs name only files no worker changed",
             "many-owners": "the files the logs name were changed by more than one worker",
             "owner-stopped": "the worker hit its context ceiling and was stopped"}


def queued_check(d, state):
    """Whether the open run's candidate on the table has checks queued."""
    check = {} if state.get("closed") else check_of(table_of(d)) or {}
    return check.get("state") == "queued"


def check_view(d, state):
    """attention --json's `check`: the unaccepted candidate's, on an open run, or None."""
    table = None if d is None or state.get("closed") else table_of(d)
    check = check_of(table)
    if not check:
        return None
    view = {key: check.get(key) for key in ("token", "state", "queued", "started", "finished", "reason", "tries")}
    running = running_record(d) if check.get("state") == "running" else {}
    # Which of the checks runs now, as verify.py marks it beside the process: none once another run's mark is left.
    step = running.get("step") if running.get("token") == check.get("token") else None
    return {"candidate": table.get("candidate"), **view, **tier_field(check), "class": failing_class(check), "step": step}


LIMIT_FROM = {"--timeout": "set with --timeout", "check_timeout": "the run's check_timeout",
              "SWARM_VERIFY_TIMEOUT": "SWARM_VERIFY_TIMEOUT", "ledger": "from its slowest recorded pass",
              "default": "the default, for no pass of it is on record"}
LATE_LINES, LATE_BYTES = 8, 1200  # of the log of a check that ran past its limit


def timeout_note(d: str, check: dict) -> str:
    """What CHECK's record says of each check ended at its limit, with the end of its log, and what can be done; ""
    where none was. The log's lines are a program's words: quoted, and never read here."""
    import verify  # late: verify.py imports this module
    late = [one for one in check.get("results") or [] if one.get("reason") == "timeout" and one.get("limit_from")]
    if not late:
        return ""
    lines = []
    for one in late:
        lines.append("`%s` was ended at %g s, %s, with everything it started. Log %s" % (
            one["command"], one["limit"], LIMIT_FROM.get(one["limit_from"], one["limit_from"]), one.get("log")))
        try:
            log = verify.Path(one["log"])
            end = verify.excerpt(log, verify.lines_in(log), LATE_LINES, LATE_BYTES)[1]
        except (OSError, ValueError, TypeError):
            end = ""
        lines += ["  | " + line for line in end.splitlines()]
    return "\n%s\nNothing runs it again by itself. Choose: raise the limit with `board.py %s limit check_timeout=SECONDS` " \
           "(it holds for every check of the run) and run `checks`; drop the check, by recording the plan again without " \
           "it; or have what makes it slow fixed." % ("\n".join(lines), os.path.abspath(d))


def flaky_note(check: dict) -> str:
    """The line that names CHECK's checks known to be flaky (`flaky`), "" for none."""
    known = ["`%s` (in %d runs, %d time(s) in this one)" % (one["command"], one["runs"], one["here"])
             for one in check.get("flaky") or []]
    return "\nFlaky, no accident of this candidate: %s failed and then passed on the same files before. It still " \
           "decides; its repair belongs in a piece of its own." % ", ".join(known) if known else ""


def paths_said(found):
    """The paths a check's record names (`verify.capped`), and how many more there are."""
    more = found["count"] - len(found["paths"])
    return ", ".join(map(shown, found["paths"])) + (" and %d more" % more if more > 0 else "")


def tree_note(check):
    """What CHECK's record says beside the results, a line each, "" for nothing: the paths a `dirty` candidate differs
    in, the checks not run because they passed on the same files before, and the files its checks wrote: those moved out
    of the checkout, and those set aside in it."""
    lines, changed, output, moved = [], check.get("changed"), check.get("output"), check.get("moved")
    if changed and check.get("reason") == "dirty":
        said = "Differs from the candidate as prepared (%d): %s" % (changed["count"], paths_said(changed)) \
            if changed["count"] else "The candidate could not be matched with the files as they are"
        lines.append(said + (". Why: %s." % changed["why"] if changed.get("why") else "."))
    reused = [one for one in check.get("results") or [] if one.get("reused")]
    if reused:
        lines.append("Not run again, for it passed on the same files in this run: %s." % ", ".join(
            "`%s` (candidate %s)" % (one["command"], one["reused"]) for one in reused))
    if moved:
        lines.append("The checks wrote new files in the checkout (%d): %s. They are no part of the candidate, and were removed "
                     "from the checkout: they are in %s." % (moved["count"], paths_said(moved), moved["into"]))
    if output:
        lines.append("The checks wrote new files here (%d): %s. They were left out of the candidate, and neither its commit "
                     "nor a later candidate takes them. A member whose work one of them is runs `git add` on it and "
                     "reports READY." % (output["count"], paths_said(output)))
    return "".join("\n" + line for line in lines)


def checks_item(d, state):
    """attention's `checks` item: checks that ended with no result to judge, or that no waiter runs."""
    table = None if d is None or state.get("closed") else table_of(d)
    check = check_of(table)
    if not check:
        return None
    name, now = table.get("candidate"), check.get("state")
    queued = check.get("queued")
    if check.get("reason") == "stopped":  # nobody posts it, and nothing goes on until its coordinator says how
        text = ("You stopped the checks of candidate %s: run checks to run them again, or record another plan with "
                "prepare --when-ready" % name)
    elif now in RERUNNABLE and check.get("reason") not in UNPOSTED:
        # As the post of the outcome: `checks` is refused for `dirty`, whose files changed since it was prepared.
        again = ("Run dispatch to prepare it anew from the files as they are now" if check.get("reason") == "dirty"
                 else "Raise its limit (limit check_timeout=SECONDS), drop the check or have it fixed, then run checks"
                 if check.get("reason") == "timeout" else "Run checks to run them again")
        text = "The checks of candidate %s ended %s (%s): not a rejection of anyone's work. %s%s" % (
            name, now, check.get("reason"), again, tree_note(check))
    elif now in LIVE_CHECK and isinstance(queued, (int, float)) and time.time() - queued > QUEUED_STALE_S and not checks_running(d):
        text = ("The checks of candidate %s are %s, but nothing is running them. A board command such as read coordinator "
                "tries to start them again; if this item stays, tell the user the checks cannot start" % (name, now))
    else:
        return None
    return {"kind": "checks", "member": COORDINATOR, "seq": 0, "text": text}


def came_and_went(table):
    """The checks of the candidate TABLE that failed and then passed on the same files, once each: its result that failed."""
    check = (table or {}).get("check") or {}
    passed = {one.get("command") for one in check.get("results") or [] if one.get("reason") is None}
    return list({one["command"]: one for one in check.get("failed_before") or [] if one.get("command") in passed}.values())


def verified_pass(d, verifier, named):
    """The current candidate when NAMED is its id and this verifier's pass of it holds; else False. With detached
    checks, a pass of a candidate whose checks are green, for this digest, is this verifier's from here on: the caller
    records `verified_by` once nothing else refuses the verdict. Under each_verifier=on a pass beside another's leaves the
    record as it is (`verify.joins_pass`)."""
    import verify  # late: verify.py imports this module
    candidate = table_of(d)
    if not candidate or candidate.get("candidate") != named:
        return False
    if candidate.get("verified_by") != verifier and not verify.joins_pass(verify.Path(d), candidate, verifier):
        candidate = claimed_pass(d, verifier, candidate)
        if not candidate:
            return False
    stale = stale_pass(d, candidate)
    if stale:
        sys.exit("that pass is void: %s. Give the verdict blocked, or post a note, and wait for a new candidate." % stale)
    return candidate


def claimed_pass(d, verifier, candidate):
    """CANDIDATE as VERIFIER's pass would leave it, when its checks ran detached and passed (or it has none), or when it
    holds a preserved pass VERIFIER carries, or False. A verifier replaced between its test and its verdict files that
    pass itself (`verify.pass_claims`): the result is its now, and no candidate is left with a pass nobody may post."""
    import verify  # late: verify.py imports this module
    check, named, by = first_check(candidate), candidate.get("candidate"), candidate.get("verified_by")
    final = candidate["check"] if check is not candidate.get("check") else None
    if final and not by and final.get("state") != "green":  # they ran on an earlier pass, which no longer holds
        sys.exit("candidate %s's final checks are %s: a pass needs them green. Wait for the CANDIDATE post that says so; "
                 "report anything else as blocked or as a note." % (named, final.get("state")))
    if isinstance(check, dict) and check.get("state") != "green":
        sys.exit("candidate %s's checks are %s: a pass needs them green for this candidate. Wait for the CANDIDATE post "
                 "that reports them green; report anything else as blocked or as a note." % (named, check.get("state")))
    green = isinstance(check, dict) and check.get("token") and check.get("digest") == candidate.get("digest")
    claimed = verify.pass_claims(d, candidate, verifier) if by else ""
    # An orphaned pass has no verifier left to post its verdict. Where its checks ran detached and are green for this
    # candidate, they are the evidence a `test` would add, so the verdict is all that is missing; a shared candidate's
    # renewal is `test`'s to run, and this refusal names it.
    carried = claimed == "heir" or (claimed == "orphan" and green)
    if by and not carried:
        if claimed == "orphan":
            how = ("run test on it and post the pass it records" if "check" not in candidate else
                   "prepare the candidate again so its checks test these files, then post your verdict")
            sys.exit("candidate %s's pass has no verifier left to post it: %s" % (named, how))
        sys.exit("candidate %s was already passed by @%s: post no verdict on it, only what your own review finds" % (named, by))
    if not (green or candidate.get("no_checks") or carried) or not verify.is_active_verifier(d, verifier):
        return False
    return {**candidate, **verify.pass_record(verify.load_state(verify.Path(d)), verifier)}


def stale_pass(d, candidate, closed=False):
    """Why CANDIDATE's pass no longer holds, or None while it does. A pass describes the sources and reports it ran on:
    a change since then voids it, accepted or not. The candidate prepared after a change of documents alone may keep
    it (`verify.pass_to_keep`): that is then its own pass, of its own sources. A closed run keeps the answer `close`
    recorded."""
    if closed:
        return candidate.get("stale")
    import verify  # late: verify.py imports this module
    if (retired := verifier_gone(candidate)):
        return retired
    try:
        verify.check_current(verify.Path(d), candidate)
    except (ValueError, OSError, KeyError, TypeError) as error:
        return str(error) or type(error).__name__
    return None


def verifier_gone(candidate):
    """Why CANDIDATE's pass no longer holds when the verifier that gave it has left, or None: `accept` takes a pass
    only from a verifier active when it gave it (verify.pass_holds), so neither does anything that judges one here."""
    import verify  # late: verify.py imports this module
    by = candidate.get("verified_by")
    if not by or verify.pass_holds(candidate):
        return None
    return "@%s, who passed it, is no longer an active verifier, so `accept` takes no pass of its" % by.lstrip("@")


STALE_CHECK_S = 30


def recent_stale_pass(d, candidate, count):
    """stale_pass for attention, which every board change asks: the answer is kept beside the run for STALE_CHECK_S
    while the candidate, its attempt and the number of posts are the same, since it reads every source file.
    shortcut: an edit no post reports shows up to STALE_CHECK_S late here; `accept` and a VERIFIED post always check
    anew. Upgrade to a stat-based fingerprint if that delay is ever felt."""
    if (retired := verifier_gone(candidate)):  # a retirement adds no post, so the kept answer would not see it
        return retired
    key, path = [candidate.get("candidate"), candidate.get("attempt"), count], os.path.join(d, ".stale-pass.json")
    try:
        with open(path, encoding="utf-8") as f:
            kept = json.load(f)
        if kept["key"] == key and 0 <= time.time() - kept["at"] < STALE_CHECK_S:
            return kept["stale"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    stale = stale_pass(d, candidate)
    try:
        atomic_write(path, json.dumps({"key": key, "at": time.time(), "stale": stale}))
    except OSError:
        pass  # asked again next time
    return stale


def void_pass(d, members, rejected_names=()):
    """A verifier's rejection withdraws the pass of the candidate on the table: only a fresh test restores it. A NOT
    PASSED naming only workers a partial candidate does not hold leaves that candidate's pass alone. A pass the candidate
    keeps from the one it replaced (`carried`) goes with it, also one not yet recorded: its checks still run."""
    path = os.path.join(d, VERIFICATION_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            candidate = json.load(f)
    except (FileNotFoundError, ValueError):
        return
    if (isinstance(candidate, dict) and candidate.get("partial") and rejected_names
            and not set(rejected_names) & held(candidate, members)):
        return
    if isinstance(candidate, dict) and not candidate.get("accepted") and (
            "verified_by" in candidate or "verifier_active" in candidate or "attempt" in candidate or "carried" in candidate):
        candidate.pop("carried", None)
        candidate.pop("verified_by", None)
        candidate.pop("verifier_active", None)  # a record naming no verifier holds no flag either
        candidate.pop("verifiers", None)
        candidate.pop("attempt", None)
        atomic_write(path, json.dumps(candidate, indent=2))
