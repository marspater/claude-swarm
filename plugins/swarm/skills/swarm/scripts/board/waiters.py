"""The detached processes that run checks and gates: started, recovered after a crash, and stopped."""
import contextlib
import os
import re
import signal
import subprocess
import sys
import time
import uuid

from common import SCRIPTS

from .candidate import (
    CHECKS_RUNNING, CHECKS_WAITER, FAILING, FINAL_TIER, GATE_FLAG, GATE_RUNNING_PREFIX, GATE_WAITER_PREFIX, JSON_EXT, LIVE_CHECK, UNPOSTED,
    check_of, checks_running, drop_running_record, failing_class, gate_file, gate_running_record, gate_waiter_running, running_record,
    final_due, table_of, tier_field, waiter_running, write_table,
)
from .journal import COORDINATOR, event, lock_held
from .roster import policy_of
from .store import save

BOARD_SCRIPT = os.path.join(SCRIPTS, "board.py")  # the entry point: the guards know the engine by this name
VERIFY_SCRIPT = os.path.join(SCRIPTS, "verify.py")
STOP_WAIT_S, STOP_POLL_S = 5, 0.1
CANDIDATE_ID = re.compile(r"[0-9a-f]{16}")  # as `prepare` makes one: "6f072f77ca764315", never "--help"


def spawn_gate(d, name):
    subprocess.Popen([sys.executable, "-B", BOARD_SCRIPT, os.path.abspath(d), "checks", GATE_FLAG + name],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def gate_event(d, name, gate_rec):
    results = gate_rec.get("results") or []
    first_cls = next((r.get("class") for r in results if isinstance(r, dict) and r.get("reason") not in (None, "waived")), None)
    event(d, "gate", member=name, seq=gate_rec.get("seq"), commit=gate_rec.get("commit"),
          token=gate_rec.get("token"), state=gate_rec.get("state"), waited=gate_rec.get("waited"),
          seconds=gate_rec.get("seconds"), reason=gate_rec.get("reason"), **{"class": first_cls})


def end_gate(d, state, name, reason, persist=True):
    entry = (state.get("members") or {}).get(name)
    gate_rec = entry.get("gate") if isinstance(entry, dict) else None
    if not isinstance(gate_rec, dict):
        return
    gate_rec.update(state="infrastructure", reason=reason, finished=time.time())
    if persist:
        save(d, state)
    gate_event(d, name, gate_rec)


def new_check(table, tries=1, reason=None):
    """The queued check of the candidate TABLE. What failed in the run before it stays on record (`failed_before`): the
    files are the same, so a pass now says the check comes and goes, not that it is right. The engine's own rerun
    (REASON "rerun") keeps the results that passed (`kept`, by place) and runs only the others, and before them each that
    wrote in the output folder (`output`): the rerun has a new one, and a check still to run may read what it left. It is
    of the tier the last one was: `start_final` alone goes from the first to the final."""
    last = table.get("check") or {}
    results = last.get("results") or []
    failed = [*(last.get("failed_before") or []),
              *(one for one in results if last.get("state") == "code-failure" and one.get("reason") in FAILING)]
    last_bad = max((at for at, one in enumerate(results) if one.get("reason") is not None), default=-1)
    kept = [one if one.get("reason") is None and not (one.get("output") and at < last_bad) else None
            for at, one in enumerate(results)] if reason == "rerun" else []
    return {**tier_field(last), **({"failed_before": failed} if failed else {}), **({"kept": kept} if any(kept) else {}), "state": "queued", "token": uuid.uuid4().hex, "digest": table.get("digest"), "exact": table.get("exact"),
            "queued": time.time(), "started": None, "finished": None, "tries": tries, "reason": reason, "results": []}


def check_event(d, candidate, check):
    started, finished = check.get("started"), check.get("finished")
    timed = isinstance(started, (int, float)) and isinstance(finished, (int, float))
    event(d, "check", candidate=candidate, state=check.get("state"), token=check.get("token"),
          seconds=round(finished - started, 3) if timed else None, reason=check.get("reason"), tries=check.get("tries"),
          **tier_field(check), **{"class": failing_class(check)})


def end_check(d, table, reason):
    """End the table's check as infrastructure for REASON, a cause the board itself knows."""
    table["check"].update(state="infrastructure", reason=reason, finished=time.time())
    write_table(d, table)
    check_event(d, table.get("candidate"), table["check"])


def spawn_checks(d):
    subprocess.Popen([sys.executable, "-B", BOARD_SCRIPT, os.path.abspath(d), "checks", "--owed"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def spawn_dispatch(d):
    subprocess.Popen([sys.executable, "-B", BOARD_SCRIPT, os.path.abspath(d), "dispatch", "--owed"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def owe_checks(d, table):
    """Start the checks waiter unless one runs. One that cannot be started ends the check (spawn-error), never retried."""
    if checks_running(d):
        return True
    try:
        spawn_checks(d)
        return True
    except OSError:
        end_check(d, table, "spawn-error")
        return False


def queue_checks(d, table):
    """The made branch of a planned dispatch whose checks run detached: queued once per candidate, posted to nobody."""
    # Checks that ended `superseded` decided nothing, and nobody was told: the plan has just found this candidate to
    # hold the workers' latest reports again (a question to a worker, answered by number), so they run anew. Left as
    # they were, the candidate never got checks and its verifier stayed held (found 2026-12-10).
    if "check" in table and table["check"].get("reason") != "superseded":
        print("candidate %s was prepared; its checks are %s" % (table.get("candidate"), table["check"].get("state")))
        return
    table["check"] = new_check(table)
    write_table(d, table)
    check_event(d, table.get("candidate"), table["check"])
    if owe_checks(d, table):
        print("candidate %s was prepared; its checks run detached" % table.get("candidate"))
    else:
        print("candidate %s was prepared, but its checks could not be started: run checks to try again" % table.get("candidate"))


def start_final(d: str, table: dict) -> bool:
    """Queue the final checks of the candidate TABLE, which has just passed, and start their waiter. The record of its
    first checks stays beside theirs (`first_check`). Whether they started (`owe_checks`)."""
    table["first_check"] = table.pop("check", None)
    table["check"] = {**new_check(table), "tier": FINAL_TIER}
    write_table(d, table)
    check_event(d, table.get("candidate"), table["check"])
    return owe_checks(d, table)


def group_alive(pgid):
    """Whether any process in PGID still exists."""
    if not foreign_group(pgid):
        return False
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True  # EPERM or similar: cannot establish that the group ended


def stop_recovered_group(running, written=None):
    """Stop any surviving waiter or check process group recorded in RUNNING, a record written at WRITTEN; True when no
    live check remains. The check's group is signalled only while it is still the one the record names."""
    pid, pgid, inner = running.get("pid"), running.get("pgid"), running.get("check_pgid")
    pid_alive = False
    if type(pid) is int and foreign_group(pgid):
        with contextlib.suppress(OSError):
            pid_alive = os.getpgid(pid) == pgid
    if pid_alive:
        signal_group(pgid, signal.SIGTERM)
    ours = recorded_group(inner, written)
    # None: the id names another group now, so no check of ours is left. False: unknown, never signalled, and counted
    # as live, so the check ends crashed rather than running twice.
    unknown, inner = ours is False and group_alive(inner), inner if ours else None
    if group_alive(inner):
        signal_group(inner, signal.SIGTERM)
    pid_alive = wait_recovered_group(pid, pgid, inner, pid_alive, STOP_WAIT_S)
    if group_alive(inner):
        signal_group(inner, signal.SIGKILL)
    if pid_alive:
        signal_group(pgid, signal.SIGKILL)
    pid_alive = wait_recovered_group(pid, pgid, inner, pid_alive, 0.5)
    return not unknown and not group_alive(inner) and not pid_alive


PS_SLACK_S = 2  # `ps` gives a start to the second, and the record is written just after the check starts


def recorded_group(pgid, written):
    """Whether PGID is still the check group a record written at WRITTEN names: True when its leader, the check's
    shell (whose pid is the id), started no later than the record; None when it started after it, so the id was given
    again (as after a restart); False when it cannot tell (no leader, no record time). Only True is ever signalled."""
    if not foreign_group(pgid) or written is None:
        return False
    try:
        pid_int = int(pgid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    now = time.time()  # before ps: a slow ps must not make the leader look younger
    try:
        # Every process, looked up here: PGID was read from a file, so it is never an argument.
        listed = subprocess.run(["ps", "-A", "-o", "pid=,etime="], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL).stdout
        pairs = (line.split() for line in listed.splitlines())
        elapsed = {pair[0]: pair[1] for pair in pairs if len(pair) == 2}.get(str(pid_int), "")
        days, _, clock = elapsed.rpartition("-")
        seconds = int(days or 0) * 86400 + sum(int(part) * 60 ** i for i, part in enumerate(reversed(clock.split(":"))))
    except (OSError, ValueError):  # no such process, or ps could not say
        return False
    return None if now - seconds > written + PS_SLACK_S else True


def record_written(path):
    """When the record at PATH was last written, or None."""
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def wait_recovered_group(pid, pgid, inner, pid_alive, seconds):
    """Wait up to SECONDS for group INNER and process PID (while it is in PGID) to end; return whether PID still is."""
    deadline = time.monotonic() + seconds
    while (group_alive(inner) or pid_alive) and time.monotonic() < deadline:
        time.sleep(STOP_POLL_S)
        if pid_alive:
            try:
                pid_alive = os.getpgid(pid) == pgid
            except OSError:
                pid_alive = False
    return pid_alive


def recover_checks(d, state, posts):
    """After a restart: a check queued or running with no waiter is queued again and its waiter started; one that ended
    with no post of its outcome gets a waiter that posts it; the final checks of a candidate that passed, by now, are
    started if no verdict did (`final_due`). Never ends one."""
    table = None if state.get("closed") else table_of(d)
    check = check_of(table)
    if table and final_due(d, posts, table, policy_of(state), state.get("members") or {}):
        start_final(d, table)
        check = None
    if check and not checks_running(d):
        recover_check(d, table, check, posts)
    if state.get("closed"):
        return
    for name, member in (state.get("members") or {}).items():
        if name == COORDINATOR or member.get("killed"):
            continue
        gate_rec = member.get("gate")
        if not isinstance(gate_rec, dict) or gate_waiter_running(d, name):
            continue
        if gate_rec.get("state") in LIVE_CHECK:
            recover_gate(d, state, name, gate_rec)
        elif unpublished_gate(gate_rec):
            with contextlib.suppress(OSError):  # the waiter that ran it died before it posted: one that publishes it
                spawn_gate(d, name)


GATE_UNPUBLISHED = ("killed",)  # ends the board itself caused, and published by no one


def unpublished_gate(gate_rec):
    """Whether GATE_REC ended and its outcome was never posted nor passed through to the plan."""
    return (isinstance(gate_rec, dict) and isinstance(gate_rec.get("token"), str) and gate_rec.get("state") not in LIVE_CHECK
            and not gate_rec.get("published") and gate_rec.get("reason") not in GATE_UNPUBLISHED)


def recover_check(d, table, check, posts):
    """recover_checks for the candidate's CHECK, whose waiter is gone."""
    if check.get("state") not in LIVE_CHECK:
        # The waiter that ran it died before it posted. Not owe_checks: a spawn that fails must not end it again.
        if check.get("reason") not in UNPOSTED and not any(
                isinstance(p.get("check"), dict) and p["check"].get("token") == check.get("token") for p in posts):
            with contextlib.suppress(OSError):
                spawn_checks(d)
        return
    if check["state"] != "running":
        owe_checks(d, table)
        return
    running = running_record(d)
    if running.get("token") == check.get("token") and not stop_recovered_group(
            running, record_written(os.path.join(d, CHECKS_RUNNING))):
        end_check(d, table, "crashed")
        drop_running_record(d, check.get("token"))
        with contextlib.suppress(OSError):
            spawn_checks(d)
        return
    drop_running_record(d, check.get("token"))
    check.update(state="queued", token=uuid.uuid4().hex, reason="recovered", queued=time.time(), started=None, results=[])
    write_table(d, table)
    check_event(d, table.get("candidate"), check)
    owe_checks(d, table)


def recover_gate(d, state, name, gate_rec):
    """recover_checks for NAME's live gate GATE_REC, whose waiter is gone."""
    running_path = gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT)
    if gate_rec["state"] == "running":
        running = gate_running_record(d, name)
        if running.get("token") == gate_rec.get("token") and not stop_recovered_group(
                running, record_written(running_path)):
            end_gate(d, state, name, "crashed")
            with contextlib.suppress(OSError):
                os.remove(running_path)
            owe_crashed_gate(d, state, name)
            return
        with contextlib.suppress(OSError):
            os.remove(running_path)
        gate_rec.update(state="queued", token=uuid.uuid4().hex, reason="recovered", queued=time.time(),
                        started=None, finished=None, waited=None, seconds=None, results=[])
        save(d, state)
        gate_event(d, name, gate_rec)
    with contextlib.suppress(OSError):  # left queued: the next locking command tries again
        spawn_gate(d, name)


def owe_crashed_gate(d, state, name):
    # The pass-through the waiter would have taken, owed to the dispatch waiter: this may be a read command.
    state["owed_dispatch"] = {"token": uuid.uuid4().hex, "author": name}
    state["members"][name]["gate"]["published"] = True
    save(d, state)
    if not waiter_running(d):
        try:
            spawn_dispatch(d)
        except OSError as error:
            state["owed_dispatch"]["failed"] = "the background step that prepares it could not be started (%s)" % error
            save(d, state)


def signal_group(pgid, signum):
    with contextlib.suppress(OSError):
        os.killpg(pgid, signum)


def foreign_group(pgid):
    """A process group the board may signal: a real one, and never this process's own."""
    return type(pgid) is int and pgid > 1 and pgid != os.getpgrp()


def end_group(d, running, waiter_file=CHECKS_WAITER):
    """Stop the waiter's session that RUNNING names; True when it was signalled."""
    pid, pgid, inner = running.get("pid"), running.get("pgid"), running.get("check_pgid")
    if type(pid) is not int or not foreign_group(pgid):
        return False
    try:
        if os.getpgid(pid) != pgid:  # verify.py is gone, and the id names another process now
            return False
    except OSError:
        return False
    signal_group(pgid, signal.SIGTERM)  # verify.py's handler ends the check's own session
    deadline = time.monotonic() + STOP_WAIT_S
    waiter_path = os.path.join(d, waiter_file)
    while lock_held(waiter_path) and time.monotonic() < deadline:
        time.sleep(STOP_POLL_S)
    if lock_held(waiter_path):
        signal_group(pgid, signal.SIGKILL)
        if foreign_group(inner):
            signal_group(inner, signal.SIGKILL)
    return True


def stop_checks(d, reason):
    """Under the board lock: end the checks of the candidate on the table, their processes first, then their state.
    Whether there were any to end. A command that may still run keeps its record, and is named in what this prints."""
    check = check_of(table_of(d))
    if not check:
        return False
    running = running_record(d)
    ours = running.get("token") == check.get("token")
    stopped, is_left = ours and checks_running(d) and end_group(d, running), False
    if ours and not stopped and check.get("state") in LIVE_CHECK:
        # A waiter that is gone can leave the command it ran: each runs in a session of its own.
        is_left = not stop_recovered_group(running, record_written(os.path.join(d, CHECKS_RUNNING)))
    table = table_of(d)  # read again: verify.py may have written while it was stopped
    check = check_of(table)
    if check and check.get("state") in LIVE_CHECK:
        end_check(d, table, reason)
        stopped = True
    if ours and not is_left:
        drop_running_record(d, running.get("token"))
    if is_left:
        print("the checks of candidate %s are over on the board, but a command of theirs may still run: nothing here can end "
              "it safely. `pgrep -lg %s` lists it; end it by hand" % ((table or {}).get("candidate"), running.get("check_pgid") or running.get("pgid")))
    elif stopped:
        print("stopped the checks of candidate %s" % (table or {}).get("candidate"))
    return stopped


def stop_gate(d, state, name, reason, persist=True):
    """Under the board lock: end NAME's live gate processes first, then its state."""
    entry = (state.get("members") or {}).get(name)
    if name == COORDINATOR or not isinstance(entry, dict):
        return
    gate_rec = entry.get("gate")
    if not isinstance(gate_rec, dict) or gate_rec.get("state") not in LIVE_CHECK:
        return
    # Any token: a newer READY queues over a gate still running, and that run's waiter must stop too.
    running_path = gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT)
    if gate_waiter_running(d, name):
        running = gate_running_record(d, name)
        if not end_group(d, running, GATE_WAITER_PREFIX + name) and running:
            stop_recovered_group(running, record_written(running_path))
    if gate_rec.get("state") in LIVE_CHECK:
        end_gate(d, state, name, reason, persist=persist)
    with contextlib.suppress(OSError):
        os.remove(running_path)


def stop_gates(d, state, reason):
    """Under the board lock: end every live gate's processes first, then its state."""
    for name in state.get("members") or {}:
        stop_gate(d, state, name, reason)


LATE_POLL_S = 1


def checks_late(check: dict) -> bool:
    """Whether CHECK runs, and has for longer than its attempt may before the leader is told (`notice_after`)."""
    started, after = check.get("started"), check.get("notice_after")
    return (check.get("state") == "running" and isinstance(started, (int, float)) and isinstance(after, int)
            and time.time() - started > after)


def run_verify_checks(d, table, token, fd, on_late=lambda: None):
    """verify.py `checks` of the table's candidate with TOKEN, in this waiter's session, holding the waiter lock FD. In the
    project that holds the run, whatever the table names; an id `prepare` never made starts nothing, as an option would be.
    ON_LATE is called once, as the checks have run past what the leader is told of (`checks_late`)."""
    run_dir, named = os.path.abspath(d), CANDIDATE_ID.fullmatch(str(table.get("candidate")))
    if not named:
        return
    with contextlib.suppress(OSError):  # one that cannot start leaves the check as it was: the caller ends it, crashed
        process = subprocess.Popen([sys.executable, "-B", VERIFY_SCRIPT, run_dir, os.path.dirname(os.path.dirname(run_dir)),  # NOSONAR pythonsecurity:S6350: this package's own script, an id CANDIDATE_ID matched  # nosec B603
                                    "checks", named.group(), "--token=" + token], pass_fds=(fd,), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        told = False
        while True:
            try:
                process.wait(None if told else LATE_POLL_S)
                return
            except subprocess.TimeoutExpired:
                check = check_of(table_of(d)) or {}
                if check.get("token") == token and checks_late(check):
                    told = True
                    with contextlib.suppress(OSError, ValueError):  # a notice that cannot be posted ends no check
                        on_late()
