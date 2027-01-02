"""Shared message board for a swarm: numbered posts, @mentions, unread cursors.

usage: board.py DIR init TITLE [detached_checks=on|off] [budget_envelope=<tokens>]  prints the run folder it created; use that as DIR from then on. The plan's checks run detached, outside every turn, unless off; budget_envelope= as in limit
       board.py DIR member NAME [key=value ...]   add or update (role= profile= writes= consult= group= depends= after= owns= paths= lines=<from-to> goals=<id,id.part> model= effort= size=<s|m|l> id= isolated= budget=<tokens> or budget=+<tokens> to add to the one in force, killed=1 why=<reason it was retired>, after_checks=1|0 on a verifier: start it only once the detached checks pass, or at the last READY; unset follows the run's policy)
       board.py DIR limit [--raise] [key=value ...]  set run limits (--raise to raise or lift the budget): max_workers= max_members= budget=<tokens> (budget=+<tokens> adds to the saved one) budget_envelope=<tokens> (budget_envelope=+<tokens> adds to the saved one; the user's ceiling: a spent budget rises to it once, with no pause; --raise to set or raise it, empty clears it, a budget cut clears it) member_budget=<tokens> advisor_calls=<count> (the advisor calls each member may make: its requests carry the cap from its start, and one past it over several turns is paused, counting an advisor on the member's own model only where its tokens can be measured apart) <model>=<types>, and detached_checks=on|off (no --raise: where the checks run, from the next candidate on)
       board.py DIR checks                        run the detached checks of the candidate on the table again, once they ended timeout or infrastructure, or its final checks that nobody started; checks --stop ends the ones queued or running, with every process they started, and keeps the candidate; checks --owed is the waiter that runs them, which nobody types
       board.py DIR event KIND [JSON]                   add a line to the run's debug log, events.jsonl (the hooks' own; the kind touched goes to touched.jsonl, the index of files read and changed)
       board.py DIR goals [ID=LABEL ...] [ID.PART=LABEL ...] [done=ID:EVIDENCE] [open=ID:REASON]  register what the user asked for, a label of at most 48 characters each, a goal's own subtasks as its parts, and print where each stands (an empty label drops one). member NAME goals=ID[,ID.PART] ties the members whose work settles it, and the board derives its state; done= records an outward action no member owns, with what shows it; open= says why one is left open (open=ID: takes that back)
       board.py DIR plan                          the team as a table: type, model, effort, dependencies, ownership
       board.py DIR attention [--json]            what needs someone: a paused run or member, unread posts, unanswered questions, findings to review, rework, disputed findings, heavy spend, loops, unstarted, unreachable, ignoring or blocked members, stale verification, conflicting commits
       board.py DIR retry NAME                    let delivery try an unreachable or unresponsive member again
       board.py DIR replace OLD NEW [key=value ...]  retire OLD and register NEW with its brief, dependencies and history; takeover=<why> on member, replace or grant gives a path to one member though another, on call, handled it, or removes the one on call
       board.py DIR post FROM --ask|--no-ask [--re=N[,N]] [--handback] [--brief=NAME[,NAME] [--slice=DOC:KEY[,KEY] ...]] [TEXT]  TEXT from stdin when omitted; --brief=NAME[,NAME] marks the coordinator's brief for each member named (a group or all for its members; several make a shared brief), the one thing that makes a post a brief; --slice=DOC:KEY[,KEY] writes the sections, table rows and list items of DOC that hold KEY (or its lines L40-95) to a file in DIR/context and names it in the brief; @all, @group, @verifiers and @dependents (of FROM) reach several. --ask when it asks its recipients something, --no-ask when not (one is required); --re names the posts it answers, and only it settles a question; --handback marks the post as FROM's closing report (a paused member's own, or the hooks' for it; no other action takes it)
       board.py DIR read ME                       print posts ME has not read, mark them read: posts that mention ME, and the current READYs ME works from, in full; others as one line
       board.py DIR read ME --all                 the same, every post in full
       board.py DIR read ME --headers             the same, every post as one line
       board.py DIR read ME --max-bytes=N          page the unread output without consuming the next unread post; a post longer than a page is cut and names the show command that prints it whole
       board.py DIR read coordinator --attention  the same, then what attention prints once nothing unread is left
       board.py DIR read coordinator --peek       print what the read would print and mark nothing, then a last line "peeked through=N new=E remaining=R": the post that read would mark read through, the new posts it showed, those left for the next page
       board.py DIR read coordinator --through=N [--holder=ID]  the read of the posts up to #N alone, never paged (--max-bytes is ignored): a peek's page marked read as reading it would have marked it (the hooks' wake that carries the posts); refused when the agent ID that was shown it holds the role no more
       board.py DIR show [NAME | --post=N [--json]]  print history, optionally for one member or post; marks nothing
       board.py DIR who [PATH|@NAME ...]          the team: each member's piece, state, paths, files changed and read in full, findings, notes; with PATH who handled or read that file, with @NAME its notes too; marks nothing
       board.py DIR verdict NAME [--re=N[,N]]     a verifier's verdict, a JSON object on stdin (--re names the posts it answers; a verdict never asks): {"outcome": "pass"|"fail"|"blocked", "candidate": ID, "rejects": [worker...], "findings": [{"id", "revision", "status": "open"|"resolved", "evidence", "cause", "path", "missed"}], "rulings": {"F1": "resolved"|"open"}, "unread": [WHAT...], "unguarded": [FIX...], "note": TEXT}; a finding with no id is new, the board numbers it, and it names its root cause: compile, unit, integration, seam, hygiene, spec-miss, design, review or infra (one raised again keeps its own), and, from the second verdict on a piece, its file in path, with missed: true when that file did not change since the last one
       board.py DIR ready NAME [--ask|--no-ask] [--re=N[,N]] [COMMIT|HEAD] [--answers=JSON] [--declare=KIND:TARGET ...] [--uncovered=JSON]  record readiness and tell the coordinator, the dependents it lets start, and the verifiers once every worker is ready; HEAD is the checkout's own commit. --answers answers each open finding, {"F1": {"status": "fixed"|"disputed", "evidence": TEXT}}; --declare takes rewrite:<path>, reformat:<path>, newline:<path>, deleted:<path> or removed:<symbol>, as prepare's --allow; --uncovered lists what the report left out (["x"], or [] for nothing), required of a writer, and of a member stopped at the context ceiling and of its successor; a COMMIT may change only files the member's paths= cover and no other writer claims
       board.py DIR sync NAME [--check-only]      from NAME's checkout, merge the READY commits of its dependencies that HEAD lacks; --check-only lists them
       board.py DIR confirm NAME SEQ [assign=N[,N]:MEMBER ...] [accept=N[,N]:REASON ...]  accept an investigator finding and release its dependents. What the finding left uncovered stays open, in attention, until each item, by its number in the report, is given to a member or accepted uncovered with a reason: with the confirm or by the same command later
       board.py DIR diff NAME BASE                 for a read-only member, which has no shell: write what the project's HEAD changed since it parted from BASE, or what A..B changed, to a file in DIR/diffs, and print where each file is in it. A project folder that only holds repositories takes FOLDER:BASE
       board.py DIR note NAME [TEXT]               add TEXT, or stdin, to NAME's own notes in DIR/notes and print the lines they take: what a successor's brief names
       board.py DIR revise NAME --ask|--no-ask [--re=N[,N]] [REASON]  withdraw readiness before starting a fix
       board.py DIR wake                          list pending wakes, including the post sequence
       board.py DIR claim NAME ID SEQ             claim delivery through SEQ and print its token
       board.py DIR woke NAME SEQ TOKEN           acknowledge a successful delivery
       board.py DIR unclaim NAME SEQ TOKEN        give back a claim nothing was sent for: it counts as no failed attempt
       board.py DIR rearm TURN_MS ID...           after agent ID's turn of TURN_MS: wake it again for mentions it left unread
       board.py DIR pause [NAME] [REASON] [--options=JSON --recommend=OPTION]  pause automation while awaiting a decision, or hold one member (a reason is then required); the options are the answers the user is offered
       board.py DIR resume [NAME | --budget]       resume automation, or one member that is held or that its own token budget paused; --budget lifts only a pause the budget set
       board.py DIR milestone NAME| --next ...     define or update a milestone, or start the next milestone after compaction (--binding=KEY: only while that conversation holds the run)
       board.py DIR handover NAME                  write a handover record for NAME, reading optional {"dead_ends": [...]} on stdin
       board.py DIR bind KEY                       bind this run to a private lookup key
       board.py .swarm restore KEY                 find the run for a private lookup key
       board.py .swarm adopt KEY NAME [HINT]       bind the one open run that has member NAME; exit 3 when ambiguous, 4 when an open run lacks it, 5 when HINT names an ineligible run
       board.py .swarm locate KEY NAME [HINT]      find the one open run that has member NAME without binding it
       board.py .swarm agent-run KEY ID [ADDRESS]  find the run owning agent ID, or the address it was started under
       board.py DIR started NAME ID EXPECTED [isolated=0|1]  record a started agent's ID if it matches EXPECTED
       board.py DIR start-failed NAME SEQ         mark that the hooks could not start NAME's agent for its brief #SEQ: their own, with auto_spawn=on
       board.py DIR handing ID                    mark that the coordinator's agent ID was asked for its handoff record: the hooks' own, with coordinator=agent
       board.py DIR revoke ID WHY [REFUSAL]       take the coordinator's role from agent ID (unreachable, rollover or start-failed, with what refused the successor's start): the hooks' own, with coordinator=agent
       board.py DIR close [--partial=REASON]      mark the run finished; --partial ends it with a scope left unfinished at the context ceiling
       board.py DIR kill [REASON]                 end the run now, whatever its state: retire every member, close it, post SHUTDOWN
       board.py DIR account TURN_HASH ACTOR_KEY TOKENS  record a completed turn once (a turn's end report, what no step of it reported, ends with end=1; what the turn that made the run spent before it, with apart=before)
       board.py DIR status                        members, unread counts, who mentioned whom
       board.py DIR export [--out=PATH]           write a Markdown report of the run (default DIR/summary.md; PATH stays inside the project or run) and print its path
       board.py .swarm stats [--runs=N] [--json]  one row per run, archived ones too, newest first: tokens by role and by wake, coordinator context at the first dispatch, failed verdicts, ceiling stops, compactions, refusals, elapsed time, tokens per accepted milestone and rework rate, then each member's context ledger (wakes, cold wakes, peak and mean held context, the tokens cold wakes read again), the peak-context distribution a cap is set under, and the run's cold steps by the band of context they re-read; --json adds each run's finding causes, coordinator turns (decided, relayed, noop, by wake), candidates, verifier starts, seconds from the last READY to each verdict, replaced members, widened claims, handovers, reconstruction (what a successor spent before its first edit or post, a verifier's before its first test or verdict), bare reads (member turns that read the board once and did nothing else, by wake cause), workers and policy; reads only, takes no lock, is no board tool
       board.py DIR ledger [--last N]             what repeats over the project's closed runs (all, or the last N): causes of findings, pieces that needed more than one cycle, refusals by rule, tokens by role, what successors spent catching up, automatic handovers with their trigger and held tokens, reread tax by member, member turns that only read the board, paths= rejected together
       board.py .swarm prune [--days=N] [--dry-run]  remove integration checkouts no candidate needs, archive closed runs idle for N days (default 14)
       board.py DIR tail [BYTES]                  the newest whole posts of board.jsonl within BYTES (default 3000000), raw

`init` takes <project>/.swarm/<name> and creates <project>/.swarm/<name>-<timestamp>, so every
run has its own folder. A run folder holds board.jsonl, one {"seq","agent","text","time","to"}
per line (every post has "ask", a coordinator's brief adds "brief", the member it is for,
and "re" when it answers posts; a member's closing report "handback": true), and members.json: {"title","closed","killed","binding","limits","usage","accepted_seq","pending_post","members":{name:{role,group,model,id,
last_read_seq,last_nudged_seq,wake_claim,told,killed,replaced_by,retired_at,stood,after,budget,paused,synced_deps,start,tested,
delivered,clipped,sliced,mapped,owners_told,generation,last_step_at,room_told,predecessor_commit,handed_over,last_landed_seq,start_on,retest,rotating}}}; a retired member's "stood" is the commit that counted as READY when it left; a verifier's "tested" is the
candidate it is testing and has posted no verdict on, and "delivered" the current READY posts it works from that
`read` has shown it in full ("clipped" those it could show only in part); "sliced" are the documents a brief gave it its part of; "mapped" the paths a brief listed the files of, "owners_told" a digest of each team row a brief told it; "ceiling" marks a member whose context
reached its stop (context_stop), and "why" says why a member was retired, and "leftover" holds what
an investigator's confirmed finding left uncovered, {"seq", "items": [{"text", "status", "to", "at", "why"}]}. "generation" is how many replacements back a member is: 0
for one started under its own name, and one more for each `replace` that made it a successor. "last_step_at" is the UTC epoch second of the member's last charged step, which tells a wake
that found its prompt cache warm from one that found it cold. "room_told" marks an investigator whose `ready` was refused once
for leaving part of its brief out far below every bound (ROOM_SHARE). "held_for" is "coordinator" on a member `stalled` holds. "predecessor_commit" is the commit a successor builds on, and
"handed_over" on a retired member why the engine itself replaced it (`handover_due`). "on_call" marks a writer whose work landed: it answers and writes nothing until briefed again; "handled" are paths it
handled besides its paths=. "last_landed_seq" is the READY of the
member's that the last accepted candidate to hold it held, and "start_on" the candidate a blocked verdict's successor is
released onto for as long as it stands. "rotating" is the number of the fail or blocked verdict a verifier still on the
roster is to be succeeded for, there only while the command that posted it runs or was cut short. A run's "policy" {"detached_checks": "on"|"off", "compact_at": TOKENS|"", ...} says where the plan's checks run,
a candidate's "check" in verification.json is their outcome). A run's "killed" is the reason `kill` closed it, and
"partial" {"reason","gaps":[[name,seq]]} what `close --partial` closed it with. A verdict records "outcome", "candidate",
"rejects", "raised" [{id,evidence,revision,cause,path,missed}], "rulings" {id: resolved|open}, "findings" (the ids it gave), and a fail "survived"
[[id,owner]], the ids its owner answered fixed that it keeps open, "judged" {worker: the commit judged}, and "paused_run" when it paused the run. A READY records
"answers" {id: {status, evidence}} and "declares" ["KIND: target"]; one with a commit records "revision",
and "base" and "except": the files the reporter's own work changes are those `git diff BASE...REVISION` names that
REVISION also holds otherwise than each of EXCEPT. BASE is never before the run's "start", the project's HEAD at `init`.
"""
import contextlib
import copy
import hashlib
import fcntl  # ponytail: POSIX only; swap in msvcrt.locking if Windows support is needed
import json
import math
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import uuid
from typing import Any, Callable
from collections import Counter

from common import HEAD_COMMIT, RUN_CLOSED, atomic_write, path_covers

from .budget import (
    BEFORE, BEFORE_CHARGE, DEFAULT_BUDGET, DETAIL_COLUMNS, EDIT_MARK, END_CHARGE, LANDED, TURNS_KEPT, USAGE_DETAIL, advisor_answers,
    advisor_limit, allocation, apart_tokens, budget_bound, budget_envelope, budget_line, budget_pause, budget_usage, cap_advisor,
    charged_member, cold_wake, decision_args, envelope_note, heavy, held_name, hold, is_held, keys_by_name, member_budget, member_stop, outgrown,
    parse_tools_detail, pause_over_budget, pause_remedy, progress, raise_to_envelope, read_whole, readdressed, room_left,
    showed, spent, stalled, team_estimate, usage_key, usage_keys, used_by,
)
from .candidate import (
    BUSY, CHECKS_WAITER, FAILING, GATE_FLAG, GATE_PASSED, GATE_RUNNING_PREFIX, GATE_WAITER_PREFIX,
    JSON_EXT, LIVE_CHECK, NO_RECOVERY, note_turn_files, QUEUED_STALE_S, RERUNNABLE, ROUTE_WHY, UNPOSTED, candidate_stands, check_of, detached_for, gate_file,
    gate_running_record, gate_waiter_running, gated_ready, held_verifiers, holding, judged_commits, open_gates, place_findings, queued_check,
    came_and_went, changed_tests, failed_anew, verifier_due, flaky_note, timeout_note, passed_candidate, ready_to_accept, rerun_no_owner, resting, route_of, running_record, sameness_measured,
    drop_running_record, end_open_turn, red_before, stale_candidate_refusal, tree_note, final_due, final_note, final_owed, tier_field,
    stale_pass, start_note, superseded_checks, table_of, verified_pass, void_pass, waiter_running, waiting_verifiers,
    write_table,
)
from .commits import (
    INTEGRATION, branch_starts, carried, changed_files, checkout_start, foreign_unpassed, fresh, is_ancestor, lineage,
    lineage_commits, own_range, predecessor_work, project_base, project_is_repo, repeats_work, run_start, work_apart, write_diff,
)
from .goals import change_goals, goals_section, goals_text, tie_refusal, tied
from .handover import (
    HANDOVER_USAGE, START_FROM, close_record, finished_ready, handover_cause, handover_due, is_plain_note, is_spent, land_milestone,
    record_of, write_handover,
)
from .history import print_ledger, record_run
from .journal import (
    ROSTER_FILE, STAMP, BoardBusy, BoardLock, ask_lock,
    BIND_KEY, COMMIT, COORDINATOR, LATE_NOTICE, EVENTS_FILE, LEAD, LOCK_FILE, OWED_WAIT_S, RUN_NAME, SWARM_DIR, UNLOGGED,
    VERIFICATION_FILE, append_post, binding_file, event, events_of, load_state, lock_flag, logged_args, private,
    refusal_logged, saved_runs, wait_for_gate,
)
from .lease import FILED, ROLLOVER, UNREACHABLE, ask_record, leads, led_by_agent, revoke, take
from .metrics import (
    advisor_lines, closeout, compaction_lines, conversation_of, model_lines, noop_turns, refusal_lines, stats, timeline_value,
    wake_label,
)
from .posts import (
    NOT_PASSED,
    ANSWERS, BRIEF_FLAG, CAUSES, COVERAGE, KIND_WORDS, NEEDS_FLAG, OUTCOMES, REQUEST, SEE_POST, answered, brief_target,
    disputers, disputes, evidence, finding_id, gaps_text, in_play, journal_view, keeps_pass, last_judged, latest_reports, ledger,
    askers, judged_reports, owed_again, question_flags, readiness, rejected, replies_in, report_askers, report_label, rulings_in, runnable, show, unanswered,
    unmet, coverage_note, kept_from, unread_of, verdict_fields, verdict_text, verdict_word,
)
from .roster import (
    ACCEPT_ORDER, AGENT_STATE, CAP_OFF, CROSSED_MILESTONES, DEFAULTS, EFFORT_LEVELS, FAMILIES, GRANT_FAULTS, HANDED_ON, INIT_ONLY_POLICY,
    INIT_TAIL, LIMITS, MEMBER_FIELDS, POLICY, POLICY_ARG, READ_ONLY, RESERVED, SCOPE_TOKENS, FIGURE_POLICY, accept_policy,
    added_limit_errors, assignment_scope, assignments, auto_grant, briefed, cap, claimed_twice, claims, clean_protected,
    call_effort, context_stop, crosses_milestones, cyclic, dependencies, detached, effort_of, family, family_limit_errors, file_claims, grant_fault, handlers,
    has_pending_milestones, held_refusal, hold_milestones, hooks_start, keeps_accepted_milestone, kind_of, match_writer,
    landed_commit, limit_errors, may_have_written, member_generation, member_logged, merge_after, milestone_refusal, model_of, narrows,
    next_milestone_context, next_name, off_claims, only_reads, open_gaps, open_leftovers, owes_uncovered, planned, policy_of, put_in_place,
    back_to_work, is_writer, keep_handled, range_said, reading_size, roster_counts, scope_refusal, set_reviews, soft, started_as, stranded, successor, targets, team_of, figure_policy_value, Unmeasured,
    usable_name, validate_member, widens, writes,
)
from .slices import LEAN_TESTS, NOTE_LIMIT, SLICE_FLAG, SLICE_USAGE, add_note, file_map, notes_line, notes_path, own_folder, write_slice
from .store import load, save
from .team import ROW_HEADS, add_touch, circling, cold_removal, cold_takeover, record_takeover, said_rows, team_lines, team_rows, who_handled
from .text import (
    MENTION, NAME, REPORT_WORD, SUMMARY_CHARS, body_lines, mentions, one_of, plain, result_line, shell_order, shown,
)
from .triage import LEFTOVER_HOW, attention, attention_text, rework_pause, checks_wait
from .waiters import (
    CANDIDATE_ID, VERIFY_SCRIPT, check_event, checks_late, end_check, end_gate, foreign_group, gate_event, new_check, owe_checks, queue_checks,
    recover_checks, run_verify_checks, signal_group, spawn_dispatch, spawn_gate, start_final, stop_checks, stop_gate, stop_gates,
    unpublished_gate,
)
from .wakes import HOOKS_START, WAKE_ATTEMPTS, WAKE_LEASE_SECONDS, ignored, unwoken_of

ADOPT_LOCK = ".adopt.lock"
IGNORE_FILE = ".gitignore"
NOTHING_CHANGED = "; nothing was changed"

ARG_COUNTS = {
    "init": (1, None), "restore": (1, 1), "adopt": (2, None), "locate": (2, None),
    "agent-run": (2, 3), "started": (3, 4), "start-failed": (2, 2), "revoke": (2, 3), "handing": (1, 1), "member": (1, None),
    "limit": (0, None), "dispatch": (0, 1), "plan": (0, 0), "attention": (0, 1), "retry": (1, 1),
    "replace": (2, None), "post": (1, None), "verdict": (1, None), "ready": (1, None), "revise": (1, None),
    "confirm": (1, None), "diff": (2, 2), "read": (1, 6), "show": (0, 2), "wake": (0, 0), "who": (0, None),
    "claim": (3, 3), "unclaim": (3, 3), "woke": (3, 3), "rearm": (2, None), "bind": (1, 2),
    "pause": (0, None), "resume": (0, 1), "close": (0, 1), "kill": (0, None), "status": (0, 0), "account": (3, 7), "tail": (0, 1),
    "event": (1, 2), "checks": (0, 1), "goals": (0, None), "note": (1, None), "ledger": (0, 2),
    "prune": (0, 2), "sync": (1, 2), "export": (0, 1),
    "grant": (2, 3), "approve": (1, 2), "handover": (1, 1), "milestone": (1, None),
}
READ_COMMANDS = {"diff", "who", "show", "status", "plan", "attention", "wake", "export"}
USAGE = __doc__.split("\n\n")[1]


def apart_lines(state: dict) -> "list[str]":
    """The lines under Usage for what the user's conversation spent outside the run: before it was bound, and once it
    had landed and only its close was owed."""
    actor = conversation_of(state)
    words = {BEFORE: "Before the run: @%s spent %s tokens in the turn that made it, before its `init`.",
             LANDED: "After it landed: @%s spent %s tokens while the run waited only for its close."}
    lines = [said % (actor, f"{count:,}") + " They are outside the budget and in no row above."
             for phase, said in words.items() if (count := apart_tokens(state, phase, actor))]
    return [line for said in lines for line in (said, "")]


def pre_run_line(log, actor=COORDINATOR):
    """The lines under Usage for what the user's conversation (ACTOR) spent before the run began, in a log that does not
    count it apart: the charge a turn's end reports, which is exactly the part of the turn no step of it reported, and so
    where the planning done before `init` opened the run is billed. Bounded to the first turn — a later turn's end was
    spent inside the run — and silent when that turn's end reported nothing."""
    if any(entry.get("apart") == BEFORE for entry in log):
        return []
    first = []
    for entry in log:
        if entry["kind"] == "coordinator-turn" and entry.get("actor", actor) == actor:
            break  # its first turn ended: what follows is the run's own work
        if entry["kind"] == "step" and entry.get("actor") == actor:
            first.append(entry)
    marked = [entry for entry in first if entry.get("end")]
    spent = sum(entry["charged"] for entry in marked if type(entry.get("charged")) is int)
    if not spent:
        return []
    return ["Before the run: the %s's first turn ended with %d charge(s) no step of the run reported, %s tokens "
            "in all — the planning it did before `init` opened the run. Counted once, in the rows above."
            % ("leader" if actor == LEAD else COORDINATOR, len(marked), f"{spent:,}"), ""]


def peeked_line(through: int, new: int, remaining: int) -> str:
    """The last line of `read coordinator --peek`, which the hooks read (PEEKED in hooks/text.ts; parity `peeked`)."""
    return "peeked through=%d new=%d remaining=%d" % (through, new, remaining)


def budget_report(state: dict) -> dict:
    """The figures `account` answers with and the hooks judge a turn by. `budget_envelope` is absent when none is set."""
    budget, total = budget_usage(state)
    envelope = budget_envelope(state)
    return {"title": state["title"], "total": total, "budget": budget, **({"budget_envelope": envelope} if envelope else {})}


def owes_only_close(d: str, state: dict, actor: str) -> bool:
    """Whether ACTOR is the user's conversation and the run rests on a landed candidate with nothing owed but its close:
    what `attention` reports as `resting`, asked only once a candidate landed."""
    if actor != (LEAD if led_by_agent(state) else COORDINATOR) or not landed_commit(table_of(d)):
        return False
    state, posts = load(d, repair=False)
    return attention(state, posts, d)["resting"]


def account(d, args):
    tools_detail = None
    end, before = args[-1] == END_CHARGE, args[-1] == BEFORE_CHARGE
    if end or before:  # last, so a tools= detail before it still reads
        args = args[:-1]
    if len(args) > 4 and args[-1].startswith("tools="):
        tools_detail = parse_tools_detail(args[-1])
        args = args[:-1]
    edited = bool(tools_detail and tools_detail.pop(EDIT_MARK, None))
    turn, actor, count = args[:3]
    detail = USAGE_DETAIL.fullmatch(args[3]) if len(args) > 3 else None
    if len(args) > 3 and not detail:
        sys.exit("invalid usage detail")
    # The model that answered, by the id the API reported: a member's own, or its advisor's under the `advisor` wake.
    model = args[4] if len(args) > 4 else ""
    families = args[5].split(",") if len(args) > 5 else []
    if families and (not detail or detail[1] != "advisor" or not model
                     or not set(families) <= {"haiku", "sonnet", "opus", "fable"}):
        sys.exit("invalid advisor families")
    if model and not re.fullmatch(r"[A-Za-z0-9._:@/\[\]-]{1,100}", model):
        sys.exit("invalid model id")
    if not BIND_KEY.fullmatch(turn) or (actor not in (COORDINATOR, LEAD) and not BIND_KEY.fullmatch(actor)):
        sys.exit("invalid usage key")
    if not re.fullmatch(r"[1-9][0-9]{0,15}", count):
        sys.exit("expected a positive token count")
    if before and actor not in (COORDINATOR, LEAD):
        sys.exit("only the user's conversation spends anything before a run is bound")
    state = load_state(d)
    if state.get("closed"):  # a turn that ends after the run did is not the run's
        print(json.dumps({**budget_report(state), "paused": False}))
        return
    usage = state.setdefault("usage", {})
    turns = usage.setdefault("turns", {})
    recorded = turn not in turns
    worked = None  # the member whose own step this is, unless the run counts it apart
    # A retried report is answered as it was booked: what the run owed then may have changed since.
    if not recorded:
        apart = (usage.get("turns_apart") or {}).get(turn, "")
    elif before:
        apart = BEFORE
    else:
        apart = LANDED if owes_only_close(d, state, actor) else ""
    if recorded:
        # What is outside the run has books of its own, in the same shape, which no total or budget reads.
        book = usage.setdefault("apart", {}).setdefault(apart, {}) if apart else usage
        tokens = book.setdefault("tokens", {})
        if apart:
            usage.setdefault("turns_apart", {})[turn] = apart
        turns[turn] = int(count)
        tokens[actor] = tokens.get(actor, 0) + turns[turn]
        # An `end=1` charge bills what no step reported and is no step itself, whatever phase it falls under.
        counted = 0 if end else 1
        steps = book.setdefault("steps", {})
        steps[actor] = steps.get(actor, 0) + counted
        # The member's own clock, read by `stats` to tell a wake that found its prompt cache warm from one that did not.
        stepped = state["members"].get(charged_member(state, actor))
        now = int(time.time())
        # A turn moves the clock only when it is the member's own step on the address it runs under now. An advisor
        # answered in a conversation of its own, an `end=` report bills what earlier steps missed without being one,
        # and a charge that arrives at an address the member was restarted from belongs to the agent that left: all
        # three bill their tokens and none of them says anything about the cache this member left behind.
        own = isinstance(stepped, dict) and not end and not before and (actor == COORDINATOR or actor == usage_key(stepped))
        steps_here = own and not (detail and detail[1] == "advisor")
        # Whether this step found the cache gone, decided here off the roster field `last_step_at` alone and recorded
        # on the step either way: the log then holds what the board decided, warm or cold, instead of a gap a later
        # reader has to guess a TTL and a cache write from.
        cold = steps_here and cold_wake(stepped, now)
        if steps_here and not apart and actor != COORDINATOR:
            worked = stepped
        if cold and actor == COORDINATOR and detail and detail[6]:
            # Its cache may hold for an hour (`cacheTtl` in its agent file, a main conversation on a subscription): past
            # five minutes only the counts tell whether it did.
            cold = read_whole(int(detail[6]), int(detail[4]), int(detail[3]))
        if steps_here:
            stepped["last_step_at"] = now
        if detail:
            # Kept beside the weighted count, never in place of it: budgets and pauses read `tokens` alone.
            row = book.setdefault("detail", {}).setdefault(actor, {}).setdefault(detail[1], [0] * len(DETAIL_COLUMNS))
            # What the budget took for the row, as it took it: the raw counts weigh to it only within rounding.
            took = book.setdefault("charged", {}).setdefault(actor, {})
            took[detail[1]] = took.get(detail[1], 0) + turns[turn]
            row[:] = [had + more for had, more in zip(row, [counted, *map(int, detail.groups()[1:5])])]
            lease = state["members"][COORDINATOR]
            if detail[6] and actor == COORDINATOR and lease.get("id"):
                lease["held"] = int(detail[6])
            elif detail[6]:  # kept on the roster, so it outlasts the hooks' own memory of it across a restart
                policy = policy_of(state)
                for m_name, member in state["members"].items():
                    if member.get("id") and usage_key(member) == actor:
                        member["held"] = int(detail[6])
                        stop = context_stop(kind_of(member), policy)
                        if stop is not None and member["held"] >= stop and not member.get("ceiling"):
                            # The assignment's, not the agent's: it outlasts retirement and passes to no successor.
                            member["ceiling"] = "1"
                            if policy["handover"] == "on":
                                _, acc_posts = load(d, repair=False)
                                # The user's figure stopped it, unless it is past its kind's own stop as well.
                                own_stop = context_stop(kind_of(member), {}) or math.inf
                                reason = "cap" if cap(state) is not None and member["held"] < own_stop else "ceiling"
                                write_handover(d, state, acc_posts, m_name, reason, swallow_error=True)
        if model:
            # What each actor really ran on, counted in reports: the roster names a family, and the coordinator none.
            ran = usage.setdefault("models", {}).setdefault(actor, {})
            ran[model] = ran.get(model, 0) + 1
            if detail and detail[1] == "advisor":
                advisors = usage.setdefault("advisorModels", {}).setdefault(actor, [])
                for used in families or [model]:
                    if used not in advisors:
                        advisors.append(used)
        # Only a retried report repeats a turn, and it does so at once: the oldest entries are never asked about again.
        for old in list(turns)[:-TURNS_KEPT]:
            del turns[old]
            usage.get("turns_apart", {}).pop(old, None)
    rose_from = raise_to_envelope(state)
    budget, total = budget_usage(state)
    paused = bool(budget and total >= budget and not state.get("paused"))
    if paused:
        state["paused"], state["paused_by"] = spent(budget), "budget"
    result = {**budget_report(state), "paused": paused, **({"apart": apart} if apart else {})}
    if not state.get("paused"):
        for ms in (state.get("milestones") if isinstance(state.get("milestones"), list) else ()):
            if isinstance(ms, dict) and ms.get("stage") == "started" and ms.get("budget"):
                ms_used = total - (ms.get("spent_at_start") or 0)
                if ms_used >= ms["budget"]:
                    state["paused"] = ("milestone %s budget of %s spent; raise it with milestone %s "
                                       "--raise budget=<tokens> (the user's figure), then resume"
                                       % (ms["name"], f"{ms['budget']:,}", ms["name"]))
                    state["paused_by"] = "milestone-budget"
                    ms["overrun"] = True
                    result["milestone_paused"] = ms["name"]
                    event(d, "milestone", name=ms["name"], stage="overrun", budget=ms["budget"], used=ms_used)
                break
    result["accepted"] = turns[turn]
    # A member over its own budget, or past its advisor calls, stops alone: the others keep running.
    for name, member in state["members"].items():
        if (name != COORDINATOR and not member.get("killed") and member.get("id") and actor in usage_keys(member)
                and not member.get("paused") and (stop := member_stop(state, member))):
            member.pop("paused_by", None)
            member.update(stop)
            result["member_paused"] = name
    # One that only ran and read for too long is asked where it stands, then held for the coordinator.
    if worked is not None and not worked.get("killed") and not worked.get("paused") and not state.get("paused"):
        if edited:
            showed(state, worked)
        stage, quiet_steps = stalled(state, worked)
        if stage:
            name = charged_member(state, actor)
            result.update({"member_asked": quiet_steps} if stage == "ask" else {"member_paused": name, "member_held": worked["paused"]})
            event(d, "loop-guard", guard="nothing-shown", stage=stage, member=name, steps=quiet_steps)
    if recorded or rose_from or paused or "member_paused" in result or "milestone_paused" in result:
        save(d, state)
    if rose_from:
        event(d, "budget-auto", budget=budget, was=rose_from, used=total)
    if recorded:  # once the roster holds the charge: a retry after a failed save is this step's one line, not its second
        name = charged_member(state, actor)
        event(d, "step", actor=name, charged=int(count), **({"model": model} if model else {}), **(dict(zip(
            ("wake", "input", "cache_write", "cache_read", "output", "held"),
            (detail[1], *(int(n) if n else None for n in detail.groups()[1:])))) if detail else {}),
            **({"tools": tools_detail} if tools_detail else {}), **({"edited": True} if edited else {}), **({"cold": int(bool(cold))} if steps_here else {}),
            **({"end": True} if end else {}), **({"apart": apart} if apart else {}))
    print(json.dumps(result))


def prune(root, args):
    """Remove the integration checkouts no candidate needs any more and archive closed runs nobody has touched."""
    spans = [a.partition("=")[2] for a in args if re.fullmatch(r"--days=[0-9]{1,5}", a)]
    if len(spans) > 1 or len(set(args)) != len(args) or set(args) - {"--dry-run", *("--days=" + span for span in spans)}:
        sys.exit("prune accepts --days=N and --dry-run")
    root = os.path.abspath(root)  # Git is handed paths under it: a relative one that starts with "-" would read as an option
    if os.path.basename(root) != SWARM_DIR or not os.path.isdir(root):
        sys.exit("prune takes the project's .swarm folder")
    would, older = "would " if "--dry-run" in args else "", time.time() - int(spans[0] if spans else 14) * 86400
    import verify  # late: verify.py imports this module
    project = verify.Path(root).parent  # the folder .swarm is in, also where .swarm is a link to somewhere else
    git_dir = verify.git(project, "rev-parse", "--absolute-git-dir", optional=True)
    removed = archived = 0

    def registered():
        # NUL-ended records, as verify.linked_worktrees reads them: a path may hold a newline, or end in a blank. Git
        # before 2.36 has no -z, and its newline form still serves every other path.
        listed, end = verify.git(project, "worktree", "list", "--porcelain", "-z", optional=True), b"\0"
        if listed is None:
            listed, end = verify.git(project, "worktree", "list", "--porcelain", optional=True) or b"", b"\n"
        return {os.path.realpath(os.fsdecode(line[len(b"worktree "):])) for line in listed.split(end)
                if line.startswith(b"worktree ")}

    gone = set()  # worktrees a dry run reports it would remove: a real prune has removed them before it looks
    with open(os.path.join(root, ADOPT_LOCK), "w") as choosing:
        fcntl.flock(choosing, fcntl.LOCK_EX)  # no run is adopted or bound while runs move
        runs = list(saved_runs(root))
        if git_dir:
            # Held so that no candidate is being prepared: its checkout exists before its record does.
            with verify.verification_lock(verify.Path(os.fsdecode(git_dir.rstrip(b"\n")))):
                known = registered()
                for run, state in runs:
                    try:
                        with open(os.path.join(root, run, VERIFICATION_FILE), encoding="utf-8") as f:
                            candidate = json.load(f)
                    except (OSError, ValueError):
                        candidate = {}
                    if not isinstance(candidate, dict):
                        candidate = {}
                    kept = None if state.get("closed") or candidate.get("accepted") else INTEGRATION % candidate.get("candidate")
                    # The commit Swarm made for each candidate's checkout: one on any other commit no ref holds is kept.
                    made = {INTEGRATION % c.get("candidate"): c.get("commit")
                            for c in [candidate, *(candidate.get("superseded") if isinstance(candidate.get("superseded"), list) else [])]
                            if isinstance(c, dict) and isinstance(c.get("commit"), str)}
                    linked = {INTEGRATION % c.get("candidate"): c
                              for c in [candidate, *(candidate.get("superseded") if isinstance(candidate.get("superseded"), list) else [])]
                              if isinstance(c, dict) and isinstance(c.get("symlinks"), list)}
                    baselines_path = os.path.join(root, run, verify.BASELINES_FILE)
                    try:
                        with open(baselines_path, encoding="utf-8") as f:
                            raw_baselines = json.load(f)
                    except (OSError, ValueError):
                        raw_baselines = []
                    recorded_baselines = {b for b in raw_baselines if isinstance(b, str)} if isinstance(raw_baselines, list) else set()
                    remaining_baselines = set(recorded_baselines)
                    run_entries = set(os.listdir(os.path.join(root, run)))
                    for name in sorted(run_entries):
                        path = os.path.join(root, run, name)
                        # Only ever a folder of this name directly inside a run folder: never a member's own checkout.
                        # Baseline directories are removed only when recorded by verification, never manually created ones.
                        is_integration = name.startswith("integration-")
                        is_baseline = name.startswith("baseline-") and name in recorded_baselines
                        is_gate = name.startswith("gate-")
                        if (not is_integration and not is_baseline and not is_gate) or name == kept or os.path.islink(path) or not os.path.isdir(path):
                            continue
                        if is_gate and gate_waiter_running(os.path.join(root, run), name[5:]):
                            continue
                        # Forced only where a gate recorded adding it and it still stands there; any other is checked as ours are.
                        ours = is_gate and verify.gate_checkout_ours(verify.Path(path))
                        # Asked before anything is removed, so a dry run reports exactly what a prune would do.
                        # A candidate's --symlink links are Swarm's own, not a file the checkout holds: Git lists one
                        # as untracked, or as ignored when a rule names it without a slash. They go only with the checkout.
                        # Only while still the link Swarm made: a file or other link put in its place is the user's.
                        links = {mark + os.fsencode(os.path.relpath(
                            os.path.join(os.path.realpath(str(linked[name].get("path"))), link), os.path.realpath(path)))
                                 for link in (linked[name]["symlinks"] if is_integration and name in linked else ())
                                 if verify.swarm_link(str(linked[name].get("path")), link, linked[name].get("project"))
                                 for mark in (b"?? ", b"!! ")}
                        if os.path.realpath(path) not in known:
                            print("kept %s: Git does not know it as a worktree" % path)
                        elif not ours and (
                                (wt_status := verify.git(path, "status", "--porcelain", "-z", "--untracked-files=all", "--ignored", optional=True)) is None
                                or [line for line in wt_status.split(b"\0") if line and line not in links]):  # -z: no quoting
                            # Ignored files count: `git worktree remove` refuses untracked ones but deletes those.
                            print("kept %s: worktree has uncommitted changes, or untracked or ignored files" % path)
                        elif not ours and verify.holds_commits(path, made.get(name)):
                            print("kept %s: it holds commits no branch has. Put a branch on them, or reset it, to remove it" % path)
                        elif would or (verify.remove_gate_checkout(project, verify.Path(path)) if ours else (
                                verify.unlink_candidate(linked.get(name) or {}),
                                verify.git(project, "worktree", "remove", path, optional=True))[1] is not None):
                            print("%sremove worktree %s" % (would, path))
                            gone.add(os.path.realpath(path))
                            remaining_baselines.discard(name)
                            removed += 1
                        else:
                            print("kept %s: Git could not remove it" % path)
                    if not would and recorded_baselines:
                        remaining_baselines &= run_entries
                        if remaining_baselines != recorded_baselines:
                            if remaining_baselines:
                                atomic_write(baselines_path, json.dumps(sorted(remaining_baselines)) + "\n")
                            else:
                                try:
                                    os.unlink(baselines_path)
                                except OSError:
                                    pass
                if not would:
                    verify.git(project, "worktree", "prune", optional=True)
        worktrees = [wt for wt in (registered() if git_dir else ()) if not would or wt not in gone]
        try:  # the run the pane shows when a conversation has none of its own stays where the pointer says
            with open(os.path.join(root, "current"), encoding="utf-8") as f:
                shown = f.read().strip()
        except OSError:
            shown = ""

        def mtime_of(path):
            try:
                return os.lstat(path).st_mtime
            except OSError:
                return 0

        moved = set()
        for run, state in runs:
            if run == shown:
                continue
            source, target = os.path.join(root, run), os.path.join(root, "archive", run)
            newest = max((mtime_of(os.path.join(folder, name)) for folder, _, names in os.walk(source) for name in names), default=0)
            if not state.get("closed") or newest > older or os.path.exists(target):
                continue
            source_real = os.path.realpath(source)
            if any(wt == source_real or wt.startswith(source_real + os.sep) for wt in worktrees):
                print("kept %s: contains active git worktree" % run)
                continue
            if not would:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                try:
                    held = open(os.path.join(source, LOCK_FILE), "a")
                except OSError:  # a read-only copy has no board command writing in it
                    held = open(os.path.join(source, ROSTER_FILE), "rb")
                with held:
                    # A board command at work in the folder finishes first: moved under it, its next write would fail.
                    # Taken after the .swarm folder's lock, as `adopt` takes the two.
                    try:
                        ask_lock(held)
                    except BoardBusy as error:
                        print("kept %s: %s" % (run, error))
                        continue
                    os.rename(source, target)
            print("%sarchive %s" % (would, run))
            moved.add(run)
            archived += 1
        # A pointer to a run folder that is gone (deleted by hand) shows the pane nothing: it goes too.
        if shown and not os.path.isdir(os.path.join(root, shown)):
            if not would:
                os.unlink(os.path.join(root, "current"))
            print("%sremove the pointer to %s, which is gone" % (would, shown))
        # A conversation's pointer to a run that was archived or deleted finds nothing: `restore` looks the run up anew.
        bindings, stale = os.path.join(root, ".bindings"), 0
        for key in sorted(os.listdir(bindings)) if os.path.isdir(bindings) else []:
            try:
                with open(os.path.join(bindings, key), encoding="utf-8") as f:
                    named = f.read().strip()
            except (OSError, UnicodeError):
                continue
            if BIND_KEY.fullmatch(key) and (not RUN_NAME.fullmatch(named) or named in moved
                                           or not os.path.isdir(os.path.join(root, named))):
                if not would:
                    os.unlink(os.path.join(bindings, key))
                stale += 1
        if stale:
            print("%sremove %d stale binding(s)" % (would, stale))
    print("%sremove %d worktree(s) and archive %d run(s)" % (would, removed, archived))


NEW_RUN_COORDINATOR = "agent"


def init_args(args):
    """(title, policy, envelope) from init's arguments: trailing policy tokens leave the title, last value per key wins.
    A budget_envelope= leaves it the same way, and is taken once: of two figures the user named one."""
    title, found, envelope = " ".join(args).rstrip(), {}, None
    while (match := INIT_TAIL.search(title)):
        key, val = match[1], match[2]
        if key == "budget_envelope":
            if envelope is not None or not re.fullmatch(r"[0-9]{0,15}", val):
                sys.exit("init: budget_envelope takes one token count")
            envelope = int(val or 0)
            title = title[:match.start()].rstrip()
            continue
        allowed, _default = POLICY[key]
        if key in FIGURE_POLICY:
            val = figure_policy_value("init", key, val)
        elif allowed is None:
            try:
                val = clean_protected(val)
            except ValueError:
                sys.exit("init: %s takes relative paths or globs, separated by commas" % key)
        elif val not in allowed:
            sys.exit("init: %s takes %s" % (key, "/".join(allowed)))
        found.setdefault(key, val)
        title = title[:match.start()].rstrip()
    # A limit written after the title is no part of it, and `init` sets none: refused, since a title that kept it would
    # show the figure in the pane while the run held the default (seen 2026-12-24: "… proposals budget=10000000").
    limit = re.search(r"(?<!\S)(%s)=(\S*)\Z" % "|".join(sorted(LIMITS - {"budget_envelope"})), title)
    if limit:
        sys.exit("init: %s is a limit, and init takes none. Run init without it, then limit %s%s"
                 % (limit[0], "--raise " if limit[1] == "budget" else "", limit[0]))
    policy = {key: found.get(key, default) for key, (_allowed, default) in POLICY.items() if key != "context_cap"}
    # A new run gets a coordinator agent unless its init says `coordinator=session`. POLICY keeps `session` for a roster
    # that names none: a run made before this default, or one written by hand, is not handed to an agent nobody started.
    policy["coordinator"] = found.get("coordinator", NEW_RUN_COORDINATOR)
    if policy.get("handover") != "on" and "auto_handover" not in found:
        policy["auto_handover"] = "off"  # its default follows the records it needs: only one asked for by name is refused
    if found.get("context_cap"):
        if policy.get("handover") != "on" and found["context_cap"] != CAP_OFF:
            sys.exit("context_cap needs handover=on")
        policy["context_cap"] = found["context_cap"]
    if policy.get("auto_handover") == "on" and policy.get("handover") != "on":
        sys.exit("auto_handover needs handover=on")
    if envelope and envelope < DEFAULT_BUDGET:
        sys.exit("budget_envelope=%d is under the %d tokens a new run may spend first, so it is a budget: run init without "
                 "it, then limit budget=%d. For a lower budget that may rise to it, limit --raise budget=<tokens> "
                 "budget_envelope=%d" % (envelope, DEFAULT_BUDGET, envelope, envelope))
    return title, policy, envelope or 0


def new_run_folder(parent, name):
    """Make a fresh run folder for NAME under PARENT and return its name."""
    run = "%s-%s" % (name, time.strftime("%Y%m%d-%H%M%S"))
    while True:  # mkdir is atomic, so two runs started in the same second get two folders
        try:
            os.mkdir(os.path.join(parent, run), 0o700)
            return run
        except FileExistsError:
            run += "x"


def ignore_swarm(parent):
    """Keep the whole .swarm folder PARENT out of git; a .gitignore already there is the project's own."""
    try:
        with open(os.path.join(parent, IGNORE_FILE), "x", encoding="utf-8") as f:
            f.write("*\n")
    except FileExistsError:
        with open(os.path.join(parent, IGNORE_FILE), encoding="utf-8") as f:
            if "*" not in [line.strip() for line in f]:
                print("note: %s does not ignore everything, so run data will show in git status. "
                      "Verification leaves it out of the source fingerprint either way."
                      % os.path.join(parent, IGNORE_FILE), file=sys.stderr)


def new_policy(policy: "dict | str | None") -> dict:
    """A new run's policy: POLICY itself, the defaults, or those with detached_checks set to the word POLICY is."""
    if isinstance(policy, dict):
        return policy
    made = {key: default for key, (_allowed, default) in POLICY.items()}
    if isinstance(policy, str):
        made["detached_checks"] = policy
    return made


def note_apart(apart: "list[dict]") -> None:
    """Tell the coordinator of the branches that hold commits its run does not start from, when there are any."""
    if not apart:
        return
    count = "1 branch holds" if len(apart) == 1 else "%d branches hold" % len(apart)
    named = "; ".join("%s (+%d, %s)" % (a["ref"], a["commits"], time.strftime("%Y-%m-%d", time.localtime(a["newest"]))) for a in apart[:5])
    print("note: %s commits this checkout does not, so the run cannot see that work: %s%s. Check them before "
          "planning what may be done there already. A writer whose paths= one of them changed is refused unless its "
          "member command carries apart=<ref> (several: comma-separated)"
          % (count, named, "; …" if len(apart) > 5 else ""), file=sys.stderr)


def init(d, title, policy=None, envelope=0):
    policy = new_policy(policy)
    parent, name = os.path.split(os.path.abspath(d))
    if os.path.basename(parent) != SWARM_DIR:  # never write a "*" .gitignore anywhere else
        sys.exit("DIR must be <project>/.swarm/<swarm-name>")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", name) or not title.strip():
        sys.exit("init requires a run name starting with a letter or digit and using letters, digits, dots, underscores or hyphens, and a nonempty title")
    os.makedirs(parent, exist_ok=True)
    # Under the lock `prune` and `adopt` hold: the pointer written here is not one `prune` is about to take away,
    # and of two runs started at once neither reads a .gitignore the other is still writing.
    with open(os.path.join(parent, ADOPT_LOCK), "w") as choosing:
        fcntl.flock(choosing, fcntl.LOCK_EX)
        run = new_run_folder(parent, name)
        d = os.path.join(parent, run)
        ignore_swarm(parent)
        open(os.path.join(d, "board.jsonl"), "a").close()
        state = {"title": title, "members": {COORDINATOR: {"role": COORDINATOR, "last_read_seq": 0}},
                 "limits": {"budget": str(DEFAULT_BUDGET), **({"budget_envelope": str(envelope)} if envelope else {})},
                 "auto_budget": True, "policy": policy}
        # With core.filemode=false, the executable bits that already differ from Git's: verify.py's commit holds the
        # run to every other bit it changed. Seen in a test: a script made executable by the run landed without it.
        import verify  # late: verify.py imports this module
        try:
            drift = verify.mode_drift(verify.Path(os.path.dirname(parent)))
        except (OSError, ValueError):
            drift = "unknown"  # no baseline: the commit then holds every differing bit to the checks
        if drift is not None:
            state["mode_drift"] = drift
        elif not project_is_repo(d):  # the same of each one it holds, which `accept` holds the run's own bits against
            state["mode_drift_in"] = {}
            state["start_in"] = verify.held_heads(verify.Path(os.path.dirname(parent)))  # as `start`, of each it holds
            held = verify.held_repositories(os.path.dirname(parent))
            if held:
                verify.note_outside(verify.Path(d), verify.Path(os.path.dirname(parent)), held)
            for folder in held:
                try:
                    held_drift = verify.mode_drift(verify.Path(os.path.dirname(parent), folder))
                except (OSError, ValueError):
                    held_drift = "unknown"
                if held_drift is not None:
                    state["mode_drift_in"][folder] = held_drift
        # The commit the run starts from: `ready` holds no member to a file committed before it.
        head = verify.git(os.path.dirname(parent), "rev-parse", "--verify", "-q", HEAD_COMMIT, optional=True)
        if head:
            state["start"] = state["began"] = head.decode().strip()  # `start` moves on with each landing
            state["started_at"] = int(time.time())  # `work_apart` reads no commit made after it
        save(d, state)
        atomic_write(os.path.join(parent, "current"), run + "\n")
    print(d)
    note_apart(work_apart(os.path.dirname(parent), state.get("start", ""), state.get("started_at")))
    print("note: " + budget_line(state), file=sys.stderr)
    if envelope:
        print(f"note: when it is spent it rises once to the user's envelope of {envelope:,}, and the run pauses there", file=sys.stderr)
        return
    print("note: when the user names another total, set it with limit --raise budget=<tokens>, or limit --raise budget= for none", file=sys.stderr)


def project_of(d: str) -> str:
    """The project folder of run folder D."""
    return os.path.dirname(os.path.dirname(os.path.abspath(d)))


def close_by_policy(d):
    """Verify's entry after `commit` lands: close the run if open and policy.close == 'preapproved'. Waits for the board's
    lock without a limit: the landing is not repeated, so a close given up here is one nothing makes later."""
    d = os.path.abspath(d)
    with BoardLock(open(os.path.join(d, LOCK_FILE), "a")) as lock:
        lock.take(patient=True)
        state, posts = load(d)
        if state.get("closed") or has_pending_milestones(state) or policy_of(state)["close"] != "preapproved":
            return False
        members = state["members"]
        gaps = open_gaps(members, posts)
        if gaps:
            event(d, "transition", what="close-refused", why="gaps")
            post = {"seq": len(posts) + 1, "agent": COORDINATOR,
                    "text": gaps_text(gaps),
                    "time": time.strftime(STAMP), "to": [COORDINATOR], "ask": False,
                    "approval": {"what": "close"}}
            state["pending_post"] = post
            save(d, state)
            append_post(d, post)
            del state["pending_post"]
            save(d, state)
            return False
        stop_checks(d, "killed")
        stop_gates(d, state, "killed")
        state["closed"] = True
        state["closed_by"] = "engine"
        state.pop("paused", None)
        state.pop("paused_by", None)
        save(d, state)
        event(d, "transition", what="closed", by="engine")
        record_run(d)
        print("closed: by the run's policy")
        return True


def still_accepted(d: str, state: dict, posts: list, plan: list, table: dict) -> "dict | None":
    """The READY reports the accepted candidate TABLE stands for now, by worker, or None when there is work no accepted
    candidate holds: other files, another plan or worker, an open finding, or a report that is itself the product. Read
    off the recorded inputs, the roster and the digest of the files, never off what a report says. Seen in a run: a
    READY that had nothing to delete was prepared, checked and reviewed as a candidate of its own. Raises what `verify`
    raises for a team that is not ready."""
    import verify  # late: verify.py imports this module
    members, held = state["members"], table["inputs"]
    if any(found["open"] for found in ledger(state, posts).values()) or not verify.same_plan(plan, table):
        return None
    now = verify.inputs_in(state, posts, table["mode"])
    # A report that leaves a part uncovered is no landed piece, whatever the files: prepare's own refusal, as its team's.
    verify.refuse_unsettled(state, posts)
    # A replacement carries on the piece its predecessor landed: no worker the candidate never held.
    if set(now) != {successor(name, members) for name in held}:
        return None
    since = {name: report for name, report in now.items() if report != held.get(name)}
    # A read-only member's report is counted only where others build on it, or where reports are all the run makes.
    if any(not writes(members[name]) for name in since):
        return None
    if any(revision and not is_ancestor(table["project"], revision, table["commit"]) for _, revision in since.values()):
        return None
    return now if verify.stands(verify.Path(os.path.abspath(d)), {**table, "inputs": now, "members": list(now)}) else None


def compared_line(compared: "dict[str, Any]", posts: "list[dict[str, Any]]") -> str:
    """What a CANDIDATE post says of the candidate it replaces, from the comparison `prepare` made (COMPARED, {} when it
    made none): the source paths that differ, and, where that candidate holds a pass and every path is named, who gave
    it and where, so that the review is of those paths. The engine's checks run on every candidate whatever it says.
    A pass that candidate only kept (`keeps_pass`) is named by no verdict of its own, so nothing narrows the review:
    nobody read the documents it changed."""
    count = compared.get("changed_file_count")
    if count is None:
        return ""
    files, previous = compared["changed_files"], compared["previous_candidate"]
    preview = ": " + ", ".join(map(shown, files)) if files else ""
    if count > len(files):
        preview += " (+%d more)" % (count - len(files))
    line = "Compared with %s, %d changed source %s%s. " % (previous, count, "path" if count == 1 else "paths", preview)
    verdict = next((post for post in reversed(posts) if post.get("candidate") == previous and post.get("outcome")), {})
    if verdict.get("outcome") == "pass" and 0 < count == len(files):
        line += ("@%s passed %s in #%d: review these paths and what reads them against that verdict. Every other file "
                 "is as it was then. " % (verdict["agent"], previous, verdict["seq"]))
    return line


def kept_verdict(state: "dict[str, Any]", posts: "list[dict[str, Any]]", table: "dict[str, Any]") -> "dict[str, Any] | None":
    """The post whose pass candidate TABLE keeps now that its own checks are green, or None. `prepare` recorded the pass
    (`carried`, `verify.pass_to_keep`: a change of documents alone to a passed candidate) and a rejection since dropped
    it (`void_pass`). Asked again here, as the run stands now: each verifier's own pass is not asked for, no finding is
    open, no verdict came after the kept one, and that one still confirms every new test where the run asks for that."""
    kept, policy = table.get("carried"), policy_of(state)
    # Another verifier's own pass, given between the end of the checks and this post of it, is not written over.
    if (not isinstance(kept, dict) or table.get("verified_by") not in (None, kept.get("by")) or policy["each_verifier"] == "on"
            or any(finding["open"] for finding in ledger(state, posts).values())):
        return None
    import verify  # late: verify.py imports this module
    verdict = next((post for post in posts if post["seq"] == kept.get("post")), None)
    # A verdict since is the newer word, whatever it says and whichever candidate it names. One that takes back the pass
    # this record keeps has dropped it already (`kept_from`); asked again here for a record written before that.
    if not verdict or any(post.get("outcome") for post in posts if post["seq"] > verdict["seq"]):
        return None
    return verdict if verify.is_guarded(verdict, policy) else None


def kept_pass_fields(table: "dict[str, Any]", verdict: "dict[str, Any]") -> "dict[str, Any]":
    """The fields of the board's post that candidate TABLE keeps the pass VERDICT files: what `verify.files_pass` matches,
    the documents that changed, and what that verdict left unread or unguarded, which holds for this candidate too
    (`is_guarded` reads it here)."""
    kept = table["carried"]
    return {"candidate": table["candidate"], "digest": table.get("commit") or table.get("digest"),
            "carried": {"candidate": kept["candidate"], "post": kept["post"], "by": kept["by"],
                        "paths": (table.get("compared") or {}).get("changed_files") or []},
            **{key: verdict[key] for key in ("unread", "unguarded", "reviewed") if key in verdict}}


def kept_pass_text(table: "dict[str, Any]", verdict: "dict[str, Any]", step: str, asked: bool) -> str:
    """What the board says of candidate TABLE keeping the pass VERDICT files, before STEP, what happens next: whose pass,
    of which candidate, and the documents nobody reviewed. ASKED, the coordinator is told how to have them reviewed."""
    kept, compared = table["carried"], table.get("compared") or {}
    files, count = compared.get("changed_files") or [], compared.get("changed_file_count") or 0
    more = " (+%d more)" % (count - len(files)) if count > len(files) else ""
    review = " To have them reviewed first, ask a verifier: its NOT PASSED withdraws the pass." if asked else ""
    return ("%sThe checks of candidate %s passed, and it keeps @%s's pass of candidate %s (#%d): only documents changed "
            "since, and nobody reviewed them (%s%s).%s%s" % (
                "@coordinator " if asked else "", table["candidate"], kept["by"].lstrip("@"), kept["candidate"],
                verdict["seq"], ", ".join(map(shown, files)), more, step, review))


def replace_member(d: str, state: "dict[str, Any]", posts: "list[dict[str, Any]]", old: str, new: str, typed: "list[str]",
                   trigger: str = "", *, post_message: "Callable[..., Any]", run_plan: "Callable[..., Any]",
                   tell_match: "Callable[..., None]") -> None:
    """Put NEW in @OLD's place with the TYPED fields, its BRIEF on the board. Every refusal comes before the first
    write, and the roster is saved with the BRIEF pending in it: cut short before that save @OLD stands as it
    was, after it the next load posts the BRIEF. TRIGGER is the `handover_due` reason when the engine does it. POST_MESSAGE,
    RUN_PLAN and TELL_MATCH are `main`'s own: the board's lock and the loaded roster are its."""
    members = state["members"]
    # A removed member can still be replaced: that is how the members waiting for it get a successor.
    if old == COORDINATOR or new in members or leads(state, new) or not usable_name(new, members):
        sys.exit("replace needs an existing member and a new, unused name that is not a group's")
    if members[old].get("replaced_by"):
        sys.exit("@%s was already replaced by @%s; replace @%s instead" % (old, members[old]["replaced_by"], members[old]["replaced_by"]))
    before_counts, before_family = roster_counts(state), set(family_limit_errors(state))
    entry = {key: value for key, value in members[old].items() if key in HANDED_ON}
    if members[old].get("sized"):  # an effort its size gave it: the successor takes its own from the size
        entry.pop("effort", None)
    # One more generation than the member it succeeds.
    entry["generation"] = member_generation(members[old]) + 1
    given = assignments(typed, (MEMBER_FIELDS | {"takeover"}) - {"killed", "why"})
    over = given.pop("takeover", "").strip()
    if refusal := cold_removal(state, posts, old, over or trigger):
        sys.exit(refusal + NOTHING_CHANGED)
    was_on_call = members[old].get("on_call") == "1"
    if members[old].get("budget"):  # a cap named for the piece stays on it: the default would be a raise nobody gave
        entry["budget"] = members[old]["budget"]
    entry.update(given)
    if "milestone" not in given and keeps_accepted_milestone(entry, state):
        sys.exit("@%s's milestone %s was accepted, so @%s would keep it and never start: give it an open one "
                 "(milestone=NAME) or register a member for the piece (member NAME …); nothing was changed"
                 % (old, entry["milestone"], new))
    if "milestone" in given:  # as `member` takes it
        why = milestone_refusal(new, given["milestone"], entry.get("role", "worker"), given.get("id"),
                                state.get("milestones") if isinstance(state.get("milestones"), list) else [])
        if why:
            sys.exit(why + NOTHING_CHANGED)
        if not given["milestone"]:
            entry.pop("milestone", None)
    if members[old].get("profile") in READ_ONLY and "profile" in given and given["profile"] not in READ_ONLY and "writes" not in given:
        entry.pop("writes", None)  # as in `member`: a specialist turned worker or designer writes again unless told otherwise
    if (kind_of(entry) == "investigator" and family(model_of(entry)) == "fable"
            and not (kind_of(members[old]) == "investigator" and family(model_of(members[old])) in {"opus", "fable"}
                     and effort_of(entry) == "medium")):
        sys.exit("Fable escalation requires replacing an Opus investigator with model=fable effort=medium")
    entry["last_read_seq"] = len(posts)
    if "alloc" in members[old]:  # the piece changes hands, and its share with it
        entry["alloc"] = members[old]["alloc"]
    # As at a retirement: the commit that counted when it left, so work built on a report that stood stays good.
    ready_post = readiness(members, posts).get(old)
    standing = (ready_post or {}).get("revision")
    commit, work = predecessor_work(d, old, members, posts, standing or members[old].get("stood"))
    start_from, narrowed = "", [] if not claims(entry) else [
        path for path in claims(members[old]) or ["."] if not any(path_covers(mine, path) for mine in claims(entry))]
    if commit and narrowed:  # `ready` would refuse it for the files outside the new claim
        work[0] = "Its commit %s was made under a paths= you do not hold, so do not merge it." % commit
    elif commit:
        entry["predecessor_commit"] = commit
        if isinstance(members[old].get("synced_deps"), dict):  # merged into that commit, so in the successor's too
            entry["synced_deps"] = dict(members[old]["synced_deps"])
        start_from = "\n%s%s" % (START_FROM, work.pop(0))
        if members[old].get("isolated") == "1" or given.get("isolated") == "1":  # `sync` refuses the shared checkout
            start_from += (" First, from your own worktree, run `board.py %s sync %s`: it merges that commit."
                           % (os.path.abspath(d), new))
    if standing:
        members[old]["stood"] = standing
    if trigger:
        members[old]["handed_over"] = trigger
    members[old]["killed"] = "1"
    members[old].setdefault("retired_at", len(posts))
    members[old]["replaced_by"] = new
    members[old].pop("paused", None)
    # Folded before it is validated, as `member` does: a verifier is refused a wait given as after= too. Only
    # the names this command asks for are checked as new: an inherited wait for a retired member stays.
    asked = ",".join(filter(None, [given.get("depends", ""), given.get("after", "")]))
    named = {"depends", "after"} & given.keys()
    merge_after(entry, given, members[old].get("after", ""))
    if named:
        given["depends"] = asked
    if entry.get("role") != "verifier" and "after_checks" not in given:
        entry.pop("after_checks", None)  # a verifier's own, dropped with its role as `reviews` is
    validate_member(new, entry, given, members)
    # A writer's successor is never refused what it inherits: a refused handover leaves the work without an owner, which is worse.
    if refusal := scope_refusal(project_of(d), state, new, entry, claims(members[old]) if is_writer(members[old]) else ()):
        sys.exit(refusal + NOTHING_CHANGED)
    why = tie_refusal(state, entry) if {"goals", "role"} & given.keys() else None
    if why:
        sys.exit(why + NOTHING_CHANGED)
    if "reviews" in given:
        set_reviews(entry, given["reviews"], members)
    elif entry.get("role") != "verifier":
        entry.pop("reviews", None)
    if given.get("id"):  # started as it is registered, as in `member`
        started_as(entry)
        cap_advisor(state, entry)
    if given.get("group") in {"", "-"}:
        entry.pop("group", None)
    if "depends" in given:
        entry["depends"] = ",".join(dependencies(entry))
    new_paths = []
    if "paths" in given and writes(entry):
        new_paths = [path for path in claims(entry) if not any(path_covers(one, path) for one in claims(members[old]))]
        refusal, notice = cold_takeover(d, state, posts, new, new_paths, over)
        if refusal:
            sys.exit(refusal + NOTHING_CHANGED)
        if notice:
            print(notice)
    above = None if "model" in given else match_writer(state, entry)
    members[new] = entry
    # Resolved through the chain: a question put to an earlier, already retired member is the successor's too.
    open_questions = [seq for seq, _, recip in unanswered(members, posts) if successor(recip, members) == new]
    for member in members.values():  # whoever waited for the old member now waits for the new one
        if member.get("depends"):
            member["depends"] = ",".join(dict.fromkeys(new if dep == old else dep for dep in dependencies(member)))
        if member.get("after"):
            member["after"] = ",".join(dict.fromkeys(new if dep == old else dep for dep in member["after"].split(",")))
        if member.get("reviews"):  # and whoever reviewed its READY early reviews the successor's, if still a non-consultant worker
            if entry.get("role") == "worker" and entry.get("consult") != "1":
                updated = list(dict.fromkeys(new if dep == old else dep for dep in member["reviews"].split(",") if dep))
            else:
                updated = list(dict.fromkeys(dep for dep in member["reviews"].split(",") if dep and dep != old))
            if updated:
                member["reviews"] = ",".join(updated)
            else:
                member.pop("reviews", None)
    stranded(new, members)
    # Only what this command asks for: an inherited wait for a removed member is the blocked
    # state Attention already lists, and replacing the waiter must stay possible.
    if any(dep not in members or members[dep].get("role") != "worker" or members[dep].get("killed")
           or members[dep].get("consult") == "1" for dep in dependencies(given)):
        sys.exit("dependencies must be registered, active non-consultant workers; nothing was changed")
    looped = cyclic(members)
    if looped:
        sys.exit("dependency cycle through @%s: a member that waited for @%s would wait for itself; nothing was changed"
                 % (looped, old))
    # Whoever waited for the old member waits for the successor now: a milestone it names holds them all.
    if ({"depends", "after", "milestone"} & given.keys()) and crosses_milestones(new, members):
        sys.exit(CROSSED_MILESTONES + NOTHING_CHANGED)
    hold_milestones(state)
    if given.get("id") and entry.get("milestone_held") == "1":
        sys.exit(held_refusal(state, new, entry) + NOTHING_CHANGED)
    errors = added_limit_errors(state, before_counts, before_family)
    if errors:
        sys.exit("over the run's limits, nothing was changed: " + "; ".join(errors))
    record_takeover(d, state, new, new_paths, over, old if was_on_call else "")  # past every refusal
    stop_gate(d, state, old, "killed", persist=False)
    end_open_turn(d, old, members[old])
    if model_of(entry).lower() == "inherit" and any(f in state.get("limits", {}) for f in FAMILIES):
        print(f"note: @{new} has model=inherit, which cannot be checked against family limits here", file=sys.stderr)
    done = finished_ready(members, posts, old)
    # What OLD was asked up to the report that settled it is no work of NEW's: those briefs are named, for the rules
    # they set, and only what came after is quoted. Seen in a run: a member asked to delete some files was handed
    # the first brief of three writers, and a verifier the id of a candidate three behind.
    judged = max((p["seq"] for p in posts if p["agent"] == old and "outcome" in p), default=0)
    stood = {(ready_post or {}).get("seq"), (done or {}).get("seq"), members[old].get("last_landed_seq")}
    # A READY that left work uncovered, or a blocked verdict, settles nothing.
    settled = max((p["seq"] for p in posts if p["agent"] == old and (
        p.get("outcome") in ("pass", "fail") or p["seq"] in stood and not p.get("uncovered"))), default=0)
    # The old member's own briefs are those its fields name it alone in; one that names others too is shared, and
    # goes along, but never stands in for the member's own.
    briefs = [(p, [n for n in briefed(p) if n != new]) for p in posts
              if p["agent"] == COORDINATOR and old in briefed(p) and p["seq"] > settled]
    own = [p for p, reached in briefs if reached == [old]]
    shared = [p for p, reached in briefs if len(reached) > 1]
    line = set(lineage(new, members))
    earlier = [p["seq"] for p in posts if p["agent"] == COORDINATOR and p["seq"] <= settled and line & set(briefed(p))]

    def brief_body(post):  # a brief by its field may have no BRIEF word: its first line loses its mentions
        lines = post["text"].split("\n")
        for at in [lines.index(head) for head in reversed(ROW_HEADS) if head in lines]:  # the team as it stood then, the engine's words
            rows = next((k for k, row in enumerate(lines[at + 1:], at + 1) if not row.startswith("- ")), len(lines))
            lines[at:rows] = []
        if post.get("brief") == old:  # the commit OLD was to start from: NEW is given its own
            lines = lines[:1] + [line for line in lines[1:] if not line.startswith(START_FROM)]
        head = REPORT_WORD.match(lines[0])
        # Only the BRIEF heading goes: `SHUTDOWN handling must …` in a brief by its field is the task's own words.
        first = (lines[0][head.end():] if head and head[1] == "BRIEF" else re.sub(r"^(?:@[\w-]+[ \t,:]*)*", "", lines[0], flags=re.A)).strip()
        first = first.lstrip(":").lstrip()  # `BRIEF: do this`
        return "\n".join(([first] if first else []) + lines[1:])

    # What a last report that left work over does not cover: a brief posted after it, or one OLD had not read by then,
    # which `ready` only warns of. By then is the report's own `read`, not where OLD's reader stands now: a brief it read
    # after it reported would count as done. A report from before that field has only the reader as it stands.
    left_over = next((p for p in reversed(posts) if p["agent"] == old and p.get("kind") in ("ready", "finding")), {})
    read = left_over["read"] if type(left_over.get("read")) is int else members[old]["last_read_seq"]
    covered = min(left_over["seq"], read) if left_over.get("uncovered") else None
    still_asked = [] if covered is None else [p["seq"] for p, _ in briefs if p["seq"] > covered]
    history = " ".join("#%d" % p["seq"] for p in posts if p["agent"] == old) or "none"
    # what the old member was sent and never read (or left unanswered) would otherwise be lost with it
    owed_seqs = sorted({p["seq"] for p in posts if old in p["to"] and p["seq"] > members[old]["last_read_seq"]}
                       | set(open_questions))
    if members[old].get("role") == "verifier":  # a plain note after its last verdict may be an order for the next candidate
        owed_seqs = sorted({*owed_seqs, *(p["seq"] for p in posts if p["seq"] > judged and p["agent"] == COORDINATOR
                                          and old in p["to"] and is_plain_note(p))})
    owed = " ".join("#%d" % seq for seq in owed_seqs)
    parts = ["Shared brief #%d: %s" % (p["seq"], brief_body(p)) for p in shared]
    if done:  # its own brief would have the successor do that work again
        waiting = [p for p in posts if p["seq"] in owed_seqs and p not in shared
                   and (p["seq"] in open_questions or (p["agent"] == COORDINATOR and p["seq"] > done["seq"]))]
        parts += ["Paths: " + ", ".join(claims(entry))] if claims(entry) else []
        parts.append("@%s's work is done and reported in #%d: do only what %s, and none of that work again." % (
            old, done["seq"], "the posts quoted here ask" if waiting else
            "the coordinator's next post to you asks (none waits for you yet)"))
        parts += [show(p).rstrip("\n") for p in waiting]
    elif settled or len(own) < 2:  # after a report each brief of its own is more work
        parts += [("Brief #%d: " % p["seq"] if p["seq"] in still_asked else "") + brief_body(p) for p in own]
    else:
        # With nothing settled every brief of its own is the piece, in order: no field says whether the newest replaces
        # the task or adds to it. Seen 2026-12-30: a successor was given an addendum alone, with no task, path or rule.
        parts += ["Brief #%d: %s" % (p["seq"], brief_body(p)) for p in own]
        parts.append("Where two of these briefs disagree, the later one holds.")
    if entry.get("lines"):
        parts.append(range_said(entry))
    if earlier:
        parts.append("Its earlier briefs, reported on in #%d: %s. Read them, each with the board tool's show action (seq: <n>), for the rules %s"
                     % (settled, " ".join("#%d" % seq for seq in earlier), "and checks they set."
                        if entry.get("role") == "verifier" else "they set: the work they ask for is done."))
    if entry.get("role") == "verifier":
        on_table = table_of(d) or {}
        at = None if on_table.get("accepted") else on_table.get("candidate")
        ruled = at and next((p["seq"] for p in reversed(posts) if p["agent"] in line and p.get("candidate") == at
                             and p.get("outcome") in ("pass", "fail")), None)
        parts.append(("The candidate on the table now is %s." % at if at and not ruled else
                      "Candidate %s has its verdict in #%d: the next one to test reaches you in a post of its own." % (at, ruled)
                      if ruled else "No candidate is on the table now: the next one reaches you in a post of its own.")
                     # The plan runs again below, and may put a newer one on the table.
                     + " An id in an older post is an older candidate's, and a post after this one that names another replaces it.")
    body = "\n".join(parts) or "(@%s had no brief on the board)" % old
    lead = ""
    if policy_of(state)["handover"] == "on":
        meta = {}
        rec = write_handover(d, state, posts, old, "replace", successor=new, ready=ready_post,
                             swallow_error=True, out=meta)
        rec_line = "Handover record: " + (meta["path"] if meta.get("written") else "not written (%s)" % meta.get("error"))
        if rec["revision"]:
            rev_line = "Revision: %s (%s; %s)" % (rec["revision"], rec["revision_from"], "verified" if rec["verified"] else "not verified")
        else:
            rev_line = "Revision: none recorded"
        scope_val = rec["remaining_scope"]
        if scope_val is None:
            scope_line = "Remaining scope: not recorded"
        elif not scope_val:
            scope_line = "Remaining scope: none"
        else:
            # First, before the brief it is left of: below a whole task it was read as a footnote. Seen 2026-12-30: a
            # successor with three checks left was handed the whole split again, and a post of the coordinator's put it right.
            quoted = "The brief below is"
            if still_asked:
                quoted = "That report does not cover %s: do all it asks too.\nAny other brief below is" % (
                    ", ".join("brief #%d" % seq for seq in still_asked))
            lead = ("Left of this piece by @%s's last report, and what you do:\n%s\n%s @%s's own, quoted for its rules: "
                    "what it asks beyond these parts is done.\n" % (old, "\n".join("- " + str(item) for item in scope_val), quoted, old))
            scope_line = "Remaining scope: the %d part(s) this brief opens with" % len(scope_val)
        findings_block = ""
        if rec["open_findings"]:
            f_lines = [
                "- %s (#%d%s): %s" % (
                    f["id"], f["seq"], ", " + f["cause"] if f.get("cause") else "", f["text"] or SEE_POST)
                for f in rec["open_findings"]
            ]
            findings_block = (
                "\nThe verifier's open findings on this work are yours. Answer each in your READY's answers, "
                "{\"F1\": {\"status\": \"fixed\" or \"disputed\", \"evidence\": \"...\"}}:\n" + "\n".join(f_lines)
            )
        nc = rec["next_check"]
        if nc:
            if nc.get("exit") is not None or nc.get("log"):
                nc_detail = " (exit %s; log %s)" % (nc.get("exit"), nc.get("log"))
            else:
                nc_detail = ""
            nc_line = "Next check: %s `%s`%s" % (nc.get("class") or "integration", nc.get("command"), nc_detail)
        else:
            nc_line = "Next check: none recorded"
        de_block = ("\nDead ends @%s reported (do not repeat them):\n" % old
                    + "\n".join("- " + entry for entry in rec["dead_ends"])) if rec["dead_ends"] else ""
        cw_block = ("\nClosing words: " + ", ".join(rec["closing_words"])) if rec["closing_words"] else ""
        tail = "\n%s\n%s\n%s%s\n%s%s%s" % (rec_line, rev_line, scope_line, findings_block, nc_line, de_block, cw_block)
    else:
        inherited = ["%s (#%d): %s" % (name, finding["seq"], finding["text"][:160] or SEE_POST)
                     for name, finding in ledger(state, posts).items() if finding["open"] and new in finding["owners"]]
        tail = ("\nThe verifier's open findings on this work are yours. Answer each in your READY's answers, "
                "{\"F1\": {\"status\": \"fixed\" or \"disputed\", \"evidence\": \"...\"}}:\n- " + "\n- ".join(inherited)) if inherited else ""
    post_message(COORDINATOR, "@%s BRIEF (replaces %s)\n%s%s\nPredecessor: %s was retired. %sIts posts: %s. "
                 "Read %s before you start, with the board tool's show action (%s), and do not redo what they report as done.%s%s%s"
                 % (new, old, lead, body, old, "".join(one + " " for one in work), history,
                    "#%d" % done["seq"] if done else "them", "seq: %d" % done["seq"] if done else "member: " + old, notes_line(d, old) + start_from,
                    " It left these posts addressed to it unread or unanswered, which are now yours to answer: %s." % owed if owed else "",
                    tail),
                 [new], save_roster=True, told=not trigger, brief=new)
    tell_match(new, above)
    report = latest_reports(posts).get(old, {})
    if report.get("uncovered") and members[old].get("role") == "worker":
        print("what @%s's #%d left uncovered is @%s's with the piece: it needs no confirm" % (old, report["seq"], new))
    if not trigger and hooks_start(state, new):
        print("the hooks start @%s (auto_spawn=on): start it only when a wake asks you to" % new)
    elif not trigger:
        print("spawn @%s as swarm:%s; the hooks record its id (run member %s id=<agent id> only if status still "
              "shows none)" % (new, kind_of(entry), new))
    try:
        with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:  # NOSONAR pythonsecurity:S8707: a fixed name in a run folder
            landed = json.load(f).get("accepted")
    except (OSError, ValueError, AttributeError):
        landed = False
    if entry.get("role") == "verifier" and not landed:
        # The request for the candidate on the table went to the old verifier, by name, and dispatch counts
        # it as sent: the plan runs again, keeps that candidate and sends its command to the successor. An
        # accepted candidate asks for no test.
        run_plan(COORDINATOR)
        import verify  # late: verify.py imports this module
        table = table_of(d)
        if table and not planned(d) and not verify.superseded(verify.Path(os.path.abspath(d)), table):
            print("no plan is recorded, so nothing sent @%s candidate %s: post it the test command or the green "
                  "checks yourself" % (new, table.get("candidate")))


def hand_over(d: str, state: "dict[str, Any]", posts: "list[dict[str, Any]]", name: str, *, post_message: "Callable[..., Any]",
              run_plan: "Callable[..., Any]", tell_match: "Callable[..., None]") -> "tuple[str, dict[str, Any], list[dict[str, Any]]]":
    """The member registered in @NAME's place when `handover_due` says so and it could be, else ''. Never ends the
    command it runs in: a refused replacement has written nothing, and the roster is read back as it stands. Returned
    with that state and those posts. The last three are what `replace_member` takes."""
    trigger = handover_due(state, posts, name, time.time())
    if not trigger:
        return "", state, posts
    members = state["members"]
    member, held = members[name], members[name]["held"]
    own = member_budget(state, member)
    why = ""
    try:
        # What its predecessor had left of its budget, never a fresh cap.
        replace_member(d, state, posts, name, next_name(name, members), ["budget=%d" % (own - used_by(state, member))] if own else [],
                       trigger, post_message=post_message, run_plan=run_plan, tell_match=tell_match)
    except (SystemExit, ValueError, OSError) as error:
        why = str(error)
    state, posts = load(d)
    members = state["members"]
    new = members[name].get("replaced_by", "")
    event(d, "transition", what="handover" if new else "handover-refused", member=name, successor=new,
          held=held, trigger=trigger, why=why[:300])
    return new, state, posts


def run_plan(d: str, state: "dict[str, Any]", posts: "list[dict[str, Any]]", author: str, waiter: bool = False, *, is_typed: bool,
             outside_lock: "Callable[..., Any]", post_message: "Callable[..., Any]", owe_dispatch: "Callable[..., None]",
             green_post: "Callable[..., Any]") -> "tuple[str | None, str]":
    """Prepare the run's planned candidate, if one is planned and the team is ready, and hand the verifiers its
    test command in the coordinator's name. Called after each step that can complete the team: a READY, a
    confirmed finding, a retirement, the plan itself. The board's state decides this step, so no turn of the
    coordinator's is spent on it. Seen live: each candidate cost the coordinator a wake at 180k tokens to run
    one command and post its output. The lock is let go meanwhile: verify.py takes it, and a merge may take
    long. The candidate on the table is kept when it already holds these files and reports. Returns the outcome and
    the reason of one that failed: "busy" when another verification action held the checkout (the dispatch is then owed,
    see OWE_DISPATCH), "failed", "done" once every verifier has the candidate's test command, or None when there is
    nothing to dispatch yet. IS_TYPED when `dispatch` itself asked. OUTSIDE_LOCK(step) gives (what STEP returned, the
    state, the posts), read again once the lock is back; it and the other three are `main`'s own."""
    members = state["members"]
    plan = planned(d)
    if not plan:
        return None, ""
    import verify  # late: verify.py imports this module
    try:
        with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
            standing_table = json.load(f)
    except (OSError, ValueError):
        standing_table = None
    if isinstance(standing_table, dict) and standing_table.get("accepted"):
        # The accepted record stays on the table after its commit, so it holds the plan back only while it still
        # describes the work: another tree, plan or team is new work. Seen in a test: after the commit, no
        # candidate of the run's was ever prepared again.
        try:
            held = still_accepted(d, state, posts, plan, standing_table)
        except Exception:  # what it cannot judge is prepared, as before this check
            held = None
        if held is not None:
            if held != standing_table["inputs"]:
                # A report over the very files that landed: it landed with them. Left unsettled it would read as
                # work no candidate holds, and its writer would never go on call.
                standing_table.update(inputs=held, members=list(held))
                verify.mark_accepted(state, posts, standing_table, verify.Path(standing_table["project"]))
                save(d, state)
                write_table(d, standing_table)  # last: cut short before it, the next plan settles them again
            print("candidate %s was already accepted and nothing has changed since: no new candidate is prepared"
                  % standing_table.get("candidate"))
            return "done", ""
    waiting_gates = open_gates(state, posts)
    if waiting_gates:
        if isinstance(standing_table, dict) and not standing_table.get("accepted"):
            check = check_of(standing_table)
            if check and check.get("state") in LIVE_CHECK and superseded_checks(d, standing_table):
                stop_checks(d, "superseded")
        print("the planned candidate waits for the gate of " + ", ".join("@" + name for name in waiting_gates))
        return None, ""
    plan_args = [arg for arg in plan if not arg.startswith(GATE_FLAG)]

    def is_held(why):
        """Whether WHY is an unready team, which is no failure: the coordinator's own `dispatch` is told."""
        if not any(said in why for said in ("waiting for READY from", "worker readiness changed", "there are no active workers")):
            return False
        if author == COORDINATOR and is_typed and not waiter:
            print("planned: the step that completes the team prepares this candidate and posts its test command "
                  "to the verifier. Nothing is prepared yet (%s)" % why.replace("verification: ", ""))
        return True

    # Asked of the board in memory first, by prepare's own rules: a held candidate starts no process.
    try:
        verify.inputs_in(state, posts, plan_args[0])
        verify.refuse_unsettled(state, posts)
    except Exception as error:  # what is no unready team is prepare's to report, as before this check
        if is_held(str(error)):
            if superseded_checks(d, table_of(d)):
                stop_checks(d, "superseded")
            return None, ""
    run_dir = os.path.abspath(d)
    project = os.path.dirname(os.path.dirname(run_dir))
    done, state, posts = outside_lock(lambda: subprocess.run(
        [sys.executable, "-B", VERIFY_SCRIPT, run_dir, project, "prepare", *plan_args, "--keep-standing"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL))
    members = state["members"]
    why = done.stderr.strip()
    if state.get("closed"):  # closed while the lock was let go: a closed journal takes no request
        print("the run closed while its planned candidate was prepared: no test command is posted")
        return "done", ""
    if BUSY in why and superseded_checks(d, table_of(d)):
        # This run's checks, queued or running, of a candidate this step moved past: they test nothing that can pass.
        stop_checks(d, "superseded")
    if BUSY in why:
        # Another verification action holds the checkout (a test, a prune, another project's prepare). Owed,
        # in the run's own state, to a waiter that takes it up once that action lets go. Seen in a test: the
        # READY that completed the team prepared nothing, and nobody asked again.
        owe_dispatch(author, waiter)
        print("the planned candidate waits for the verification action running in this checkout: it is "
              "prepared, and its test command posted, when that action ends")
        return "busy", ""
    made = json.loads(done.stdout.strip().split("\n")[-1]) if done.returncode == 0 else {}
    table: "dict[str, Any]" = {}
    if made:
        unread = "no candidate in it"
        try:
            with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                read = json.load(f)
            table = read if isinstance(read, dict) else {}
        except (OSError, ValueError) as error:
            unread = str(error)
        current = table.get("candidate")
        if not isinstance(current, str):
            made, why = {}, "verification: candidate %s was prepared, but its record could not be read back (%s)" % (
                made.get("candidate"), unread)
        elif made.get("candidate") != current:
            # Another prepare replaced this candidate while the lock was let go: its command tests nothing that
            # can pass. Seen in a test: the older candidate's command was posted after the newer one's.
            print("candidate %s was replaced by %s before its test command could be posted; the newer one's stands"
                  % (made.get("candidate"), current))
            return "done", ""
        elif table.get("accepted"):
            print("candidate %s was already accepted; no test command is posted" % current)
            return "done", ""
    verifiers = [name for name, entry in members.items() if entry.get("role") == "verifier" and not entry.get("killed")]
    if made and isinstance(state.get("owed_dispatch"), dict) and state["owed_dispatch"].get("failed"):
        # A failure nobody waits on any more, and the plan has prepared since, whoever's step ran it.
        state.pop("owed_dispatch")
        save(d, state)
    if made and detached_for(table, state) and table.get("checks") and not table.get("no_checks"):
        if isinstance(table.get("check"), dict) and table["check"].get("state") == "green":
            asked = {name for p in posts if p.get("requests") == table["candidate"] for name in p.get("to", ())}
            waiting = [name for name in verifiers if name not in asked]
            if not waiting:
                print("candidate %s was prepared; its checks are %s" % (table.get("candidate"), table["check"].get("state")))
                return "done", ""
            mark = {"candidate": table.get("candidate"), "token": table["check"].get("token"), "state": "green",
                    **tier_field(table["check"])}
            post = green_post(table, mark, recipients=waiting, told=author == COORDINATOR)
            posts.append(post)
            print("candidate %s was prepared; its green checks were posted to %s" % (
                table.get("candidate"), ", ".join("@" + name for name in waiting)))
            return "done", ""
        queue_checks(d, table)  # the checks run in a waiter, and only their outcome is posted
        return "done", ""
    if made:
        # Each verifier is asked once for a candidate, whichever dispatch reached it first: two dispatches can
        # meet on one candidate, and a second test of it clears the first one's result. Read off the requests
        # themselves (`requests` on the post), not off a note that names the candidate.
        asked = {name for p in posts if p.get("requests") == made["candidate"] for name in p.get("to", ())}
        waiting = [name for name in verifiers if name not in asked]
        if verifiers and not waiting:
            print("candidate %s on the table already holds these files and reports, and every verifier has its "
                  "test command" % made["candidate"] if made.get("standing")
                  else "candidate %s: every verifier already has its test command" % made["candidate"])
            return "done", ""
        verifiers = waiting
    if made:
        # One post for every verifier: each runs the command with its own name last.
        command = shlex.join(["python3", VERIFY_SCRIPT, run_dir, project, "test", made["candidate"]])
        if verifiers:
            last = (verifiers[0], "") if len(verifiers) == 1 else ("<you>", ", with your own name in place of <you>")
            comparison = compared_line(made, posts)
            if detached_for(table, state) and table.get("no_checks"):
                ask = "It was prepared with --no-checks: review, then post your verdict."
            else:
                ask = "Review every READY you have not answered against your brief, then run exactly%s:\n%s %s" % (
                    last[1], command, last[0])
            post_message(COORDINATOR, "%s CANDIDATE %s (path %s, digest %s), prepared from the run's plan now that "
                         "every worker is READY. %sA NOT PASSED needs no word to the coordinator: the READY that answers it "
                         "prepares the next candidate. %s" % (
                             " ".join("@" + name for name in verifiers), made["candidate"], made["path"],
                             made["digest"], comparison, ask), verifiers,
                         requests=made["candidate"], told=author == COORDINATOR)
        print("candidate %s was prepared from the run's plan%s" % (
            made["candidate"], " and its test command posted to the verifier" if verifiers
            else ". No verifier is registered: its test command is\n%s <verifier>" % command))
        return "done", ""
    if is_held(why):
        return None, ""
    if author == COORDINATOR:
        # The coordinator's own command reads this; a waiter's output nobody reads, so its caller keeps the
        # failure on the owed dispatch, where attention shows it.
        print("the planned candidate could not be prepared: " + why)
    else:
        # Not this READY's to settle alone: the coordinator hears, and so does each worker a line names.
        poster = COORDINATOR if (waiter or author not in members or members[author].get("killed")) else author
        told = [COORDINATOR, *(n for n in targets(why, members, sender=poster) if n not in (poster, COORDINATOR))]
        post_message(poster, "@coordinator The planned candidate could not be prepared after this READY:\n" + why,
                     told, told=not waiter and poster == author, notice="prepare-failed")
        print("the planned candidate could not be prepared: " + why)
    return "failed", why


def main(argv):
    if len(argv) < 3:
        sys.exit(USAGE)
    d, cmd, args = argv[1], argv[2], argv[3:]
    if cmd == "stats":  # beside the board's actions, not among them: the pane and the tool schema never offer it
        return stats(d, args)
    if cmd not in ARG_COUNTS:
        sys.exit(USAGE)
    minimum, maximum = ARG_COUNTS[cmd]
    if len(args) < minimum or (maximum is not None and len(args) > maximum):
        sys.exit(f"wrong number of arguments for {cmd}\n{USAGE}")
    if cmd == "init":
        return init(d, *init_args(args))
    if cmd == "restore":
        path = binding_file(d, args[0])
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                name = f.read().strip()
            if RUN_NAME.fullmatch(name):
                try:
                    saved = load_state(os.path.join(d, name))
                    if saved.get("binding") == args[0] and not saved.get("closed"):
                        print(os.path.abspath(os.path.join(d, name)))
                        return
                except (OSError, ValueError):
                    pass
        # A crash can commit the roster before the private pointer is written.
        candidates = [name for name, state in saved_runs(d) if state.get("binding") == args[0] and not state.get("closed")]
        if len(candidates) == 1:
            print(os.path.abspath(os.path.join(d, candidates[0])))
        return
    if cmd == "prune":
        return prune(d, args)
    if cmd == "ledger":
        return print_ledger(d, args)
    if cmd == "agent-run":
        binding_file(d, args[0])
        ids = set(args[1:])

        def has_agent(state):
            return state.get("binding") == args[0] and any(
                m.get("id") in ids or ids & set(m.get("former", ())) for m in state["members"].values())

        matches = [(os.path.join(d, name), name, state) for name, state in saved_runs(d) if has_agent(state)]
        open_matches = [path for path, _, state in matches if not state.get("closed")]
        # With no open run, the latest that had the agent: a native teammate's address comes back in each run of the
        # conversation, and a killed run must still own it so its tool calls stay refused. Two open runs stay unknown.
        if len(open_matches) == 1:
            print(os.path.abspath(open_matches[0]))
        elif not open_matches:
            archive = os.path.join(d, "archive")
            matches += [(os.path.join(archive, name), name, state) for name, state in saved_runs(archive) if has_agent(state)]
            matches.sort(key=lambda item: (item[1].rstrip("x")[-15:], item[1]), reverse=True)
            if matches:
                print(os.path.abspath(matches[0][0]))
        return
    if cmd in {"adopt", "locate"}:
        # The conversation that starts a registered member owns its run, however its board commands were typed.
        # It never guesses: a run named in HINT (the member's prompt) wins, then a run this conversation
        # already owns, then the only unowned run with the member. Two unowned candidates are refused.
        key, name, hint = args[0], args[1].lstrip("@").lower(), " ".join(args[2:])
        binding_file(d, key)
        # Two conversations starting members at the same moment must not both see a run as unowned and
        # both choose it: the choice and the binding happen under one lock for the whole .swarm folder.
        # It is always taken before a run's own lock, never after, so the two cannot deadlock.
        if os.path.isdir(d):
            try:
                choosing = open(os.path.join(d, ADOPT_LOCK), "w")
                fcntl.flock(choosing, fcntl.LOCK_EX)  # held until the process exits
            except OSError:
                if cmd != "locate":
                    raise
        runs = list(saved_runs(d))
        mine, unowned, open_runs = [], [], 0
        for run, found in runs:
            member = found.get("members", {}).get(name)
            if not found.get("closed") and found.get("binding") in (None, key):
                open_runs += 1
            if found.get("closed") or not member or member.get("killed") or found.get("binding") not in (None, key):
                continue
            (unowned if found.get("binding") is None else mine).append(run)
        pool = mine or unowned
        eligible = mine + unowned
        named_eligible = [run for run in eligible if re.search(r"(?<![\w.-])%s(?![\w.-])" % re.escape(run), hint)]
        named_all = [run for run, _ in runs if re.search(r"(?<![\w.-])%s(?![\w.-])" % re.escape(run), hint)]
        if len(named_eligible) > 1 or (not named_eligible and not named_all and len(pool) > 1):
            print("ambiguous: " + " ".join(named_eligible if len(named_eligible) > 1 else pool), file=sys.stderr)
            sys.exit(3)
        if not named_eligible and named_all:
            sys.exit(5)
        chosen = next(iter(named_eligible or pool), None)  # several were refused as ambiguous above
        if chosen is None:
            # A run this conversation could drive is open and does not know the name: an unregistered member.
            sys.exit(4 if open_runs else 0)
        if cmd == "locate":
            print(os.path.abspath(os.path.join(d, chosen)))
            return
        d, cmd, args = os.path.join(d, chosen), "bind", [key]
        adopted = True
    else:
        adopted = False
    if not os.path.exists(os.path.join(d, ROSTER_FILE)):
        sys.exit("no swarm run at %s; `init` prints the run folder to use as DIR" % d)
    if cmd == "bind" and not adopted:  # a run must not change owner while `adopt` is choosing one
        binding_file(os.path.dirname(os.path.abspath(d)), args[0])
        choosing = open(os.path.join(os.path.dirname(os.path.abspath(d)), ADOPT_LOCK), "w")
        fcntl.flock(choosing, fcntl.LOCK_EX)

    private(d)  # a run made before runs were private is closed on its next command

    if cmd == "event":
        # The hooks' own entries in the debug log: a wake dropped, a hand-back put on the board, an advisor call.
        if not re.fullmatch(r"[a-z][a-z-]{0,30}", args[0]):
            sys.exit("an event kind is a lowercase word")
        try:
            fields = json.loads(args[1]) if len(args) > 1 else {}
        except ValueError:
            fields = None
        if not isinstance(fields, dict) or len(args[1] if len(args) > 1 else "") > 4000:
            sys.exit("an event's detail is one JSON object of at most 4,000 characters")
        if args[0] == "touched":  # a file a member read or changed: its own index, which `who` and a brief are made from
            with contextlib.suppress(OSError):
                add_touch(d, {**fields, "time": time.strftime(STAMP)})
            return
        event(d, args[0], **{key: value for key, value in fields.items() if key not in {"time", "kind"}})
        return
    is_logged = cmd not in UNLOGGED and not (cmd == "checks" and args and args != ["--stop"])  # the waiter's: nobody typed it
    if is_logged and cmd != "member":
        # Every other command, as it was typed: the order things happened in is what a run's post-mortem needs first.
        # Written before the board's lock is taken: what was asked and when, not the order the board applied it in.
        # `member`'s is written as it ends, under the lock, as it alone knows whether it widened a claim (member_logged).
        event(d, "command", command=cmd, args=logged_args(cmd, args))

    if cmd == "tail":
        # For a reader with a size limit (the pane reads at most 4 MiB): whole lines only, newest last. Takes no lock.
        if args and not re.fullmatch(r"[1-9][0-9]{0,8}", args[0]):
            sys.exit("tail takes a byte count")
        budget = int(args[0]) if args else 3_000_000
        with open(os.path.join(d, "board.jsonl"), "rb") as f:
            size = f.seek(0, os.SEEK_END)
            if size > budget:
                f.seek(size - budget - 1)
                data = f.read(budget + 1).partition(b"\n")[2]
            else:
                f.seek(0)
                data = f.read(budget)
        end = data.rfind(b"\n")
        data = data[:end + 1] if end != -1 else b""
        if size > budget and not data:
            sys.exit("tail: final post exceeds byte budget")
        sys.stdout.buffer.write(data)
        return

    try:
        lock = BoardLock(open(os.path.join(d, LOCK_FILE), "a"))  # NOSONAR pythonsecurity:S8707: a fixed name in the run folder the command was given
        is_shared = False
    except OSError:
        if cmd not in READ_COMMANDS:
            raise
        try:
            lock = BoardLock(open(os.path.join(d, LOCK_FILE), "rb"), shared=True)  # NOSONAR pythonsecurity:S8707: a fixed name in the run folder the command was given
        except FileNotFoundError:  # an old read-only copy may lack a lock file
            lock = BoardLock(open(os.path.join(d, ROSTER_FILE), "rb"), shared=True)  # NOSONAR pythonsecurity:S8707: a fixed name in the run folder the command was given
        is_shared = True
    with refusal_logged(d, cmd) if is_logged else contextlib.nullcontext(), lock, lock_flag(is_shared), (
            member_logged(d, args) if cmd == "member" else contextlib.nullcontext({})) as member_log:
        # A waiter started in the background owes a step, and nobody would read its refusal: it waits as long as it takes.
        is_waiter = cmd in ("checks", "dispatch") and bool(args) and (args[0] == "--owed" or args[0].startswith(GATE_FLAG))
        try:
            lock.take(patient=is_waiter)  # released when the command ends
        except BoardBusy as error:
            sys.exit(str(error))
        if cmd == "account":
            return account(d, args)
        state, posts = load(d, repair=not is_shared)
        if not is_shared and cmd not in NO_RECOVERY:
            recover_checks(d, state, posts)  # the next board command after a restart: the pane asks every 2 s
        if not is_shared and cmd not in (READ_COMMANDS | {"account", "event", "tail", "checks"}):
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as vf:
                    vc = json.load(vf)
            except (OSError, ValueError):
                vc = None
            landed = landed_commit(vc)
            try:
                settled = bool(landed) and land_milestone(d, state, posts, vc, landed)
            except (OSError, ValueError) as error:  # never blocks the command, kill included; reloaded below
                print("note: milestone could not be settled (%s); the next board command tries again" % error, file=sys.stderr)
                settled = True  # the reload drops what land_milestone changed in memory before it failed
            if settled:
                state, posts = load(d, repair=False)
        members = state["members"]
        budget, total = budget_usage(state)
        over_budget = bool(budget and total >= budget)
        if state.get("closed") and (cmd in {"member", "started", "start-failed", "revoke", "handing", "replace", "post", "verdict", "limit", "retry", "pause", "resume", "handover", "milestone", "grant", "approve"} or (cmd == "goals" and args)):
            sys.exit(RUN_CLOSED)

        def unread(name):
            return unread_of(name, members, posts)

        def unwoken(name):  # unread mentions nobody has woken the member for yet
            return unwoken_of(name, members, posts)

        def known(name):
            name = name.lstrip("@").lower()
            if name not in members:
                sys.exit("unknown member @%s; members: %s" % (name, " ".join("@" + n for n in members)))
            return name

        def stopped_mid_work():
            """The members a pause that is over stopped in the middle of their work. It refuses a member's next tool call,
            so one at work ended its turn there and nothing addresses it. A member that is ready, blocked, waiting for a
            confirmation or an answer, or already owed a wake needs no turn, so it is none of them."""
            ready, reports = readiness(members, posts), latest_reports(posts)
            asking = {asker for _, asker, _ in unanswered(members, posts)}
            words = ((p, verdict_word(p) or keeps_pass(p)) for p in posts)  # a kept pass is the newest word on the work too
            verified_seq = max((p["seq"] for p, w in words if w and not (w == "VERIFIED" and p.get("partial"))),
                               default=0)  # a partial pass is not the run's
            # A verifier is told of the work once every worker is ready (see `ready`): before that it was not
            # reviewing anything a pause could have stopped.
            unverified = any(p["seq"] > verified_seq for n, p in ready.items() if members.get(n, {}).get("consult") != "1") and all(
                name in ready for name, entry in team_of(members).items()
                if entry.get("role") == "worker" and entry.get("consult") != "1" and entry.get("milestone_held") != "1")
            # A candidate, partial ones included, whose reports are all still current: a verifier asked to test it
            # that has posted no verdict on it was stopped in the middle of that review.
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    candidate = json.load(f)
            except (OSError, ValueError):
                candidate = None
            live = candidate_stands(candidate, ready)

            def reviewing(name):  # answered only by a verdict after the latest request: a re-test is asked anew
                tested = str(candidate.get("candidate")) if live else None
                # A request to test it, as `answered` reads one: a note that only mentions the candidate asks nothing.
                asked = max((p["seq"] for p in posts if tested and name in p["to"] and tested in p["text"]
                             and REQUEST.search(p["text"])), default=0)
                return bool(asked) and not any(
                    p["seq"] > asked and p["agent"] == name and verdict_word(p)
                    and (p.get("candidate") == tested or ("outcome" not in p and tested in p["text"].split("\n")[0]))
                    # a NOT PASSED of workers this candidate does not hold leaves its review unfinished
                    and (not p.get("rejects") or set(p["rejects"]) & set(candidate["inputs"])) for p in posts)

            return [name for name, member in team_of(members).items() if member.get("id") and not member.get("paused")
                    and member.get("milestone_held") != "1" and member.get("checks_held") != "1"
                    and name not in asking and (
                (member.get("role") == "worker" and name not in ready and not unmet(member, members, ready)
                 and reports.get(name, {}).get("kind") != "finding" and (not unread(name) or bool(member.get("told", {}).get("ended"))))
                or (member.get("role") == "verifier" and (bool(member.get("told", {}).get("ended"))
                                                          or (not unread(name) and (unverified or reviewing(name)))))
            )]

        submitted = ""  # set by `post`: what names its submission, should it be cut short and typed again

        def post_message(sender, text, recipients, *, save_roster=False, told=True, void_rejects=None, **extra):
            post = {"seq": len(posts) + 1, "agent": sender, "text": text,
                    "time": time.strftime(STAMP), "to": recipients, "ask": False, **extra}
            if post.get("kind") == "ready":
                current = readiness(members, [*posts, post])
                subject = post.get("subject", sender)
                addressed, asked_by = recipients, report_askers(sender, post.get("re", ()), members, posts)
                # A `--no-ask` report reaches nobody it merely names: what it asks, it reaches.
                named = targets(text, members, sender=sender) if post.get("ask") is True else []
                # A dependent is woken by the READY that lets it start, not by each one before it; a mention it asked reaches.
                recipients = [name for name in recipients if name in named or subject not in dependencies(members[name])
                              or not unmet(members[name], members, current)]
                post["to"] = recipients
                if any(entry.get("role") == "worker" and entry.get("consult") != "1" and entry.get("milestone_held") != "1" and name not in current
                       for name, entry in team_of(members).items()):
                    # A verifier hears before the last READY only of the workers its reviews= names: reviewed while
                    # the worker's context is still warm, at the price of one verifier wake for each.
                    recipients = [name for name in recipients if members[name].get("role") != "verifier"
                                  or {subject, "all"} & set(filter(None, members[name].get("reviews", "").split(",")))]
                    post["to"] = recipients
                    held = held_verifiers(d, state)
                elif planned(d) and not state.get("closed") and detached(state):
                    # This READY completes the team: the plan prepares the next candidate under the policy as it is now
                    # and queues its checks, so the candidate on the table now is the one it moves past.
                    held = holding(members, True)
                else:
                    held = held_verifiers(d, state)
                    if not planned(d) and not state.get("closed"):
                        post["owes_prepare"] = True
                # A verifier that starts on green checks hears of the work from the CANDIDATE post that says so.
                # Whoever asked what the report answers waits for that answer, not for its turn.
                recipients = post["to"] = [name for name in addressed if name in asked_by or (name in recipients and name not in held)]
            marked = sender in members and any([progress(state, members[sender]), showed(state, members[sender])])
            if save_roster:
                state["pending_post"] = post
                if submitted:
                    state["pending_from"] = submitted
                if void_rejects is not None:
                    state["pending_void"] = list(void_rejects)
                save(d, state)
            append_post(d, post)
            if void_rejects is not None:
                # While the roster still says a void is owed: cut short after this, the next load does it again.
                void_pass(d, members, void_rejects)
            if save_roster:
                del state["pending_post"]
                state.pop("pending_void", None)
                state.pop("pending_from", None)
            if save_roster or marked:
                save(d, state)
            print("posted #%d -> %s" % (post["seq"], " ".join("@" + t for t in recipients) or "nobody"))
            event(d, "post", seq=post["seq"], sender=sender, to=recipients,
                  # By its fields alone, a brief by its `brief`.
                  word=OUTCOMES.get(post.get("outcome")) or KIND_WORDS.get(post.get("kind")) or ("BRIEF" if briefed(post) else ""),
                  **{key: post[key] for key in ("outcome", "rejects", "candidate", "requests", "findings", "rulings") if post.get(key)})
            # Only to whoever ran the command. Seen live: a worker's `ready` posted the planned candidate in the
            # coordinator's name, printed the coordinator's backlog, and the worker read the board again at 150k tokens.
            owed = unread(sender) if told else []
            if owed:  # the one notice that reaches a member whatever started it and whatever hooks are loaded
                print("UNREAD: %d post(s) address @%s from #%d on. Read them now: read %s"
                      % (len(owed), sender, owed[0], sender))
            return post

        # Said in the brief, which only such a successor reads, not in the verifier's file, which every verifier loads: a
        # verifier that an ordinary `replace` put in another's place keeps its rework rounds.
        ONE_VERDICT = ("You give one verdict and end your turn: after a fail or a blocked verdict the board retires you "
                       "too and registers a fresh verifier.")

        def tell_match(new, above):
            """Log and print that verifier NEW was registered on the family of the writer ABOVE (`match_writer`), if it was."""
            if above:
                event(d, "verifier-tier", member=new, writer=above[0], model=above[1])
                print("@%s is registered on %s, as @%s is (verifier_tier=match)" % (new, above[1].capitalize(), above[0]))

        def successor_verifier(old):
            """Retire verifier OLD once the verdict its `rotating` names is on the board and register its successor with the findings still
            open to rule on: a fresh verifier per candidate, in the engine. Its start is the hooks'
            as any verifier's is (`hooks_start`), but for a retry of the candidate a blocked verdict was on (`retest`):
            started by them, a check nobody can run would spend verifier after verifier. After a fail the slot waits under `after_candidate` for the
            candidate the rework prepares; after a blocked verdict it starts on the candidate that stands. `rotating` is
            saved with the verdict and goes in the save that registers the successor, its brief pending there: cut short
            anywhere between, the next command finishes it, once."""
            verdict = posts[members[old].pop("rotating") - 1]
            after, word = verdict.get("candidate"), verdict_word(verdict)
            new = next_name(old, members)
            entry = {key: value for key, value in members[old].items() if key in HANDED_ON}
            entry["generation"] = member_generation(members[old]) + 1
            if members[old].get("sized"):  # an effort its size gave it: the successor takes its own from the size
                entry.pop("effort", None)
            if members[old].get("budget"):  # a cap named for the piece stays on it
                entry["budget"] = members[old]["budget"]
            if "alloc" in members[old]:  # the piece changes hands, and its share with it
                entry["alloc"] = members[old]["alloc"]
            entry["last_read_seq"] = len(posts)
            entry["checks_held"] = "1"
            if after and word == NOT_PASSED:
                # A fail rejected work nobody has reworked yet. A blocked verdict rejected none: the candidate on the
                # table is still the one to test, so its successor starts on it as soon as its checks allow.
                entry["after_candidate"] = after
            elif members[old].get("start_now") == "1" and "start_on" not in members[old]:
                # The coordinator released the retired one onto the candidate that stands, and a blocked verdict
                # rejected nothing: its successor is released onto it too, whoever is ready.
                entry["start_now"] = "1"
            elif after:
                # Released onto it while it stands (`hold_checks`): one that holds only some of the workers was reviewed
                # before the rest were ready, and is to be again.
                entry["start_on"] = after
            if after and word != NOT_PASSED:
                entry["retest"] = after
            above = match_writer(state, entry)
            members[new] = entry
            members[old]["killed"] = "1"
            members[old].setdefault("retired_at", len(posts))
            members[old]["replaced_by"] = new
            members[old]["why"] = "replaced by @%s after its %s" % (new, word)
            for pop_k in ("checks_held", "paused", "told", "wake_claim", "last_nudged_seq"):
                members[old].pop(pop_k, None)
            for member in members.values():  # whoever waited for the old verifier waits for the successor
                for key in ("depends", "after"):
                    if member.get(key):
                        member[key] = ",".join(dict.fromkeys(
                            new if dep == old else dep for dep in member[key].split(",") if dep))
            stop_gate(d, state, old, "killed", persist=False)
            end_open_turn(d, old, members[old])
            # What tests the candidate it starts on went to OLD by name, and dispatch counts that as sent. As in `replace`,
            # the plan runs again and sends NEW its command: owed in the save that registers it, and served by the waiter.
            # A candidate prepared by hand has the coordinator's own requests, which go along in the brief.
            on_table = table_of(d) or {}
            due = on_table.get("candidate") if not on_table.get("accepted") else None
            if due == entry.get("after_candidate"):  # rejected: the next one brings its own request
                due = None
            again, requests = bool(due and planned(d) and not on_table.get("partial")), []
            if again:
                state["owed_dispatch"] = {"token": uuid.uuid4().hex, "author": old, "for": new, "queued": time.time()}
            elif due:
                import verify  # late: verify.py imports this module
                # By fields alone: a request the engine wrote names its candidate; of the coordinator's, whatever it posted
                # to the verifier once the last report in the candidate was on the board, before which it had no candidate.
                since = max(map(verify.input_seq, (on_table.get("inputs") or {}).values()), default=0)
                held_by = set(lineage(new, members))
                requests = [p for p in posts if p["agent"] == COORDINATOR and held_by & set(p["to"]) and not briefed(p)
                            and (p["requests"] == due if "requests" in p else p["seq"] > since and not p.get("kind"))]
            sent = "\nWhat @%s was sent about candidate %s is yours now. In a command, put your name, %s, for the retired one's:\n%s" % (
                old, due, new, "\n".join("#%d: %s" % (p["seq"], p["text"]) for p in requests)) if requests else ""
            open_findings = [(name, found) for name, found in ledger(state, posts).items() if found.get("open")]
            held = ("\nRule on every open one in your verdict on that candidate, {\"F1\": \"resolved\"} or "
                    "{\"F1\": \"open\"}:\n" + "\n".join(
                        "- %s (#%d): %s" % (name, found["seq"], found["text"] or SEE_POST) for name, found in open_findings)
                    ) if open_findings else "\nNo finding is open: the candidate after this one is yours to review whole."
            waits = ("you verify the candidate prepared after it, whole, and no earlier one. You start when that "
                     "candidate exists and its checks are green.") if entry.get(
                "after_candidate") else "you verify the candidate still on the table%s, whole, once its checks allow." % (", " + due if due else "")
            # Fresh, but held to what its predecessor was asked: the checks and the repository's rules are in those briefs,
            # which a successor's own read, starting after them, never shows.
            asked = " ".join("#%d" % p["seq"] for p in posts if p["agent"] == COORDINATOR and old in p["to"] and briefed(p))
            earlier = ("\nWhat @%s was asked to check is yours to check: read its briefs first (%s), each with the board tool's show action (seq: <n>). A candidate they name is an earlier one."
                       % (old, asked)) if asked else ""
            if "after_candidate" in entry:  # the brief about to be posted: a later one starts it early
                entry["after_brief"] = len(posts) + 1
            posts.append(post_message(
                COORDINATOR, "@%s BRIEF (replaces %s)\n@%s gave %s on candidate %s and is retired: %s %s%s"
                % (new, old, old, word, after or "none", waits, ONE_VERDICT, earlier + sent + held),
                [new], save_roster=True, brief=new))
            save(d, state)
            tell_match(new, above)
            if again:
                start_waiter()
            event(d, "transition", what="verifier-successor", member=new, replaces=old, candidate=after,
                  held=entry.get("after_candidate") or "")
            print("verifier @%s retired after %s; @%s registered, to be started once its candidate is "
                  "actionable, or at once if the coordinator posts it a brief" % (old, word, new))

        def close_run(by="engine"):
            """Close the run under the already-held board lock. The engine's close waits for open context-ceiling gaps;
            the user's ends the run with them, recorded as the partial end it is: their word is not asked for twice."""
            gaps = open_gaps(members, posts)
            if gaps and by != "user":
                event(d, "transition", what="close-refused", why="gaps")
                post = post_message(COORDINATOR, gaps_text(gaps),
                                    [COORDINATOR], save_roster=True, told=False, approval={"what": "close"})
                posts.append(post)
                return False
            if gaps:
                state["partial"] = {"reason": "closed by the user", "gaps": [[name, seq] for name, seq in gaps]}
            stop_checks(d, "killed")
            stop_gates(d, state, "killed")
            candidate, stale = judge_last_pass()  # before `closed`: `export` reads what is judged while the run is open
            state["closed"] = True
            state["closed_by"] = by
            state.pop("paused", None)
            state.pop("paused_by", None)
            save(d, state)
            event(d, "transition", what="closed", by=by)
            record_run(d)
            print("closed: by the user" if by == "user" else "closed: by the run's policy")
            if gaps:
                print("note: closed with scope left at the context ceiling: %s"
                      % " and ".join("@%s (%s)" % (name, report_label(seq)) for name, seq in gaps))
            pass_notes(candidate, stale)
            return True

        def pass_notes(candidate, stale):
            """Say what became of the last candidate's pass when the run closes without it accepted."""
            if stale:
                print("note: the last candidate, %s, passed earlier, now stale: %s. It is not the run's pass and was never "
                      "accepted" % (candidate.get("candidate"), stale))
            elif isinstance(candidate, dict) and candidate.get("verified_by") and candidate.get("partial"):
                print("note: the last candidate, %s, passed but was partial: it held only %s, so it is not the run's pass "
                      "and was never accepted" % (candidate.get("candidate"), ", ".join("@" + n for n in candidate.get("members", []))))
            elif isinstance(candidate, dict) and candidate.get("verified_by") and not candidate.get("accepted"):
                print("note: candidate %s passed verification and was never accepted, so the project does not hold it. "
                      "If the work went out another way (pull requests from the members' branches), `prune` removes its checkout"
                      % candidate.get("candidate"))

        def land(cand, by="engine"):
            """Run `verify.py accept CAND` outside the board lock and post/close per policy."""
            nonlocal state, posts, members
            run_dir = os.path.abspath(d)
            project = os.path.dirname(os.path.dirname(run_dir))
            lock.release()
            named = CANDIDATE_ID.fullmatch(str(cand))
            try:
                if not named:  # `accept --help` exits 0, which is no landing
                    raise OSError("its record names an id `prepare` never makes")
                done = subprocess.run([sys.executable, "-B", VERIFY_SCRIPT, run_dir, project, "accept", named.group()],  # NOSONAR pythonsecurity:S6350: this package's own script, an id CANDIDATE_ID matched
                                      capture_output=True, text=True, stdin=subprocess.DEVNULL)
            except OSError as error:  # the pass is saved: the coordinator hears of it below, as of any refusal
                done = subprocess.CompletedProcess([], 1, "", str(error))
            state, posts = relocked()
            members = state["members"]
            if state.get("closed"):  # killed or closed while the lock was let go
                if done.returncode == 0 and state.get("closed_by") == "engine":
                    table = table_of(d) or {}
                    event(d, "transition", what="accepted", candidate=cand, by=by, mode=table.get("mode") or "isolated")
                    return True
                return False
            if done.returncode != 0:
                lines = [ln.strip() for ln in done.stderr.strip().splitlines() if ln.strip()]
                why = lines[-1] if lines else "accept failed"
                event(d, "transition", what="accept-refused", candidate=cand, why=why)
                post = post_message(COORDINATOR, "@coordinator Candidate %s was not accepted (%s). "
                                    "Resolve it, then run: verify.py %s %s accept %s" % (cand, why, run_dir, project, cand),
                                    [COORDINATOR], told=False, approval={"what": "accept", "candidate": cand, "why": why})
                posts.append(post)
                return False
            table = table_of(d) or {}
            mode = table.get("mode") or "isolated"
            event(d, "transition", what="accepted", candidate=cand, by=by, mode=mode)
            if mode == "shared":
                stdout = done.stdout.strip()
                post = post_message(COORDINATOR, "@coordinator Candidate %s is accepted (shared checkout). Commit with:\n%s" % (cand, stdout),
                                    [COORDINATOR], told=False, approval={"what": "commit", "candidate": cand})
                posts.append(post)
                event(d, "transition", what="commit-owed", candidate=cand)
                return True
            if has_pending_milestones(state):
                return True
            if policy_of(state)["close"] == "preapproved":
                return close_run(by="engine")
            partly = coverage_note(posts, cand)
            post = post_message(COORDINATOR, "@coordinator Candidate %s landed. Report it. %s%s" % (cand, (
                                    "The run stays open for the user's follow-ups (close=user): they end it with "
                                    "/swarm-approve close, and you do not ask them to."
                                    if policy_of(state)["close"] == "user" else
                                    "Close the run once the user says they are finished (close=coordinator)."), "\n" + partly if partly else ""),
                                [COORDINATOR], told=False, approval={"what": "close", "candidate": cand})
            posts.append(post)
            return True

        def judge_last_pass():
            """The last candidate and why its pass no longer holds, recorded for `export` once the run is closed."""
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    candidate = json.load(f)
            except (OSError, ValueError):
                candidate = None
            stale = None
            if isinstance(candidate, dict) and candidate.get("verified_by") and not candidate.get("accepted"):
                # Judged while the run is open, as the board judges a VERIFIED post, and kept for `export` afterwards.
                stale = stale_pass(d, candidate, bool(state.get("closed")))
                if stale and not state.get("closed"):
                    candidate["stale"] = stale
                    atomic_write(os.path.join(d, VERIFICATION_FILE), json.dumps(candidate, indent=2))
            return candidate, stale

        def waiting(member):
            """Whether MEMBER may be woken. One that is `heavy` is not: every path that wakes goes through here."""
            return (not state.get("closed") and not state.get("paused") and not over_budget and not member.get("killed")
                    and not member.get("paused")
                    and not heavy(next(n for n, m in members.items() if m is member), member, posts, policy_of(state)))

        def checkout_head(why, tail):
            """This checkout's HEAD commit, refused while it has edits HEAD does not hold: WHY says what they would spoil."""
            # Resolved here, in the member's own checkout: a worktree-isolated agent is refused a command
            # that feeds `git rev-parse` into another, so it cannot pass the ID itself in one call.
            import verify  # late: verify.py imports this module; its git() ignores an inherited GIT_DIR
            here = os.getcwd()
            found = verify.git(here, "rev-parse", "--verify", HEAD_COMMIT, optional=True)
            if found is None:
                sys.exit("HEAD is no commit here: run `%s` from your checkout%s" % (cmd, tail))
            # HEAD of a checkout with edits in it is not the work being reported: the edits are. A new file
            # nobody added counts: verification merges the commit and would never see it.
            try:
                top = verify.toplevel(here)
                if top is None:
                    raise ValueError("it is not inside a Git checkout")
                # Run data is the .swarm folder of this run's project, which need not be the top of the
                # repository: the same path is left out of the member's own checkout.
                project = verify.repository(verify.Path(os.path.dirname(os.path.dirname(os.path.abspath(d)))))
                loose = verify.pending_changes(verify.Path(os.fsdecode(top.rstrip(b"\n"))), project and project[1])
            except (ValueError, OSError) as error:
                sys.exit("git could not read this checkout, so HEAD cannot be %s: %s" % ("reported" if cmd == "ready" else "used", error))
            if loose:
                names = ", ".join(shown(path) for path in loose[:5]) + (" and more" if len(loose) > 5 else "")
                sys.exit("this checkout has uncommitted changes or untracked files, so %s: %s. "
                         "Commit them or add them to .gitignore first%s" % (why, names, tail))
            return here, found.decode().strip()

        def relocked():
            """The board as it stands once the lock, let go while git worked, is held again: the caller checks anew
            whatever it had checked, since any member's command may have run meanwhile. Waited for without a limit: what
            was done outside the lock (a commit accepted, a candidate prepared) is on the board only once it is back."""
            lock.take(patient=True)
            return load(d)

        def dispatch_plan(author, waiter=False):
            """`run_plan` on this command's board: its outcome, the reason of one that failed kept in `failure`."""
            def outside_lock(step):
                nonlocal state, posts, members
                lock.release()
                result = step()
                state, posts = relocked()
                members = state["members"]
                return result, state, posts

            outcome, failure["why"] = run_plan(
                d, state, posts, author, waiter, is_typed=cmd == "dispatch", outside_lock=outside_lock,
                post_message=post_message, owe_dispatch=owe_dispatch, green_post=green_post)
            return outcome

        failure = {"why": ""}

        def only_watches(name, before):
            """Whether NAME's READY can change no candidate, by `verify.observers` on the board BEFORE it. In a team of
            such members alone the reports are the product, and each may be the one the plan waits for."""
            import verify  # late: verify.py imports this module
            team = [one for one, entry in team_of(members).items()
                    if entry.get("role") == "worker" and entry.get("consult") != "1" and entry.get("milestone_held") != "1"]
            watching = verify.observers(members, team, {
                owner for found in ledger(state, before).values() if found["open"] for owner in found["owners"]})
            # A part a writer left uncovered may be with this member, whatever it writes: the plan waited for its report.
            if verify.unsettled(members, before, verify.readiness(members, before)):
                return False
            return name in watching and len(watching) < len(team)

        def owe_dispatch(author, waiter):
            """Record, under the board lock, that the plan's dispatch waits for the verification lock, and start the one
            waiter that serves it. `token` is new with each refusal, so a dispatch clears only what it served."""
            # A token of its own for each refusal, never reused: a counter would start again once an entry is cleared,
            # and a dispatch still waiting for the lock could then take a newer refusal's entry for the one it served.
            state["owed_dispatch"] = {"token": uuid.uuid4().hex, "author": author}
            save(d, state)
            if not waiter:
                start_waiter()

        def start_waiter():
            """Start the waiter that serves the owed dispatch, unless one runs."""
            # A waiter that still holds the waiter lock keeps serving it: one started now would only find that lock
            # taken and end. Told by the lock, not by a process id another process may have been given since.
            if waiter_running(d):
                return
            try:
                spawn_dispatch(d)
            except OSError as error:  # what was saved stays saved; the dispatch waits for `dispatch`, and attention says so
                state["owed_dispatch"]["failed"] = "the background step that prepares it could not be started (%s)" % error
                save(d, state)
                print("note: this was saved, but the planned candidate's dispatch could not be started (%s). Run dispatch "
                      "once the verification action ends" % error)

        def serve_owed():
            """The waiter: once the verification lock is let go, dispatch what is owed, until nothing is. One at a time,
            by the waiter lock; a refusal made after it looked is seen on its last look, after it lets that lock go."""
            nonlocal state, posts, members
            import verify  # late: verify.py imports this module
            run_dir = os.path.abspath(d)
            gate = verify.lock_directory(verify.Path(os.path.dirname(os.path.dirname(run_dir))), run_dir) / ".verification.lock"
            deadline = time.monotonic() + OWED_WAIT_S
            with open(os.path.join(d, ".dispatch-waiter"), "a") as waiter:
                try:
                    fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return  # another waiter serves it
                while True:
                    owed = state.get("owed_dispatch")
                    if not isinstance(owed, dict) or state.get("closed"):
                        state.pop("owed_dispatch", None)
                        save(d, state)
                        fcntl.flock(waiter, fcntl.LOCK_UN)
                        state, posts = relocked()
                        if isinstance(state.get("owed_dispatch"), dict) and not state.get("closed"):
                            try:  # owed after it looked, while no other waiter could start: taken up again
                                fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                continue
                            except BlockingIOError:
                                return
                        return
                    if owed.get("failed"):
                        return  # attention shows it until `dispatch` serves it
                    if time.monotonic() > deadline:
                        why = "the verification lock of this checkout stayed held for %d minutes" % (OWED_WAIT_S // 60)
                        owed["failed"] = why
                        post_message(COORDINATOR, "@coordinator The planned candidate is still not prepared: %s. Run "
                                     "`dispatch` once it is free" % why, [COORDINATOR], save_roster=True, notice="dispatch-stuck")
                        return
                    lock.release()
                    acquired = wait_for_gate(d, gate, deadline)
                    state, posts = relocked()
                    if not acquired:
                        continue  # past the deadline, or closed: said at the top, and nothing is prepared after it
                    owed = state.get("owed_dispatch")
                    if not isinstance(owed, dict):
                        continue
                    members = state["members"]
                    outcome = dispatch_plan(owed.get("author") or COORDINATOR, waiter=True)
                    if outcome == "busy":
                        continue
                    current = state.get("owed_dispatch")
                    if isinstance(current, dict) and current.get("token") == owed.get("token"):
                        if outcome == "failed":
                            current["failed"] = failure["why"] or "the planned candidate could not be prepared"
                        else:
                            state.pop("owed_dispatch")
                        save(d, state)

        def announce(table):
            """Post the outcome of the table's ended check, once per token: from the waiter that ran it, or from a later
            one that finds it unposted because the waiter that ran it died first."""
            check = check_of(table)
            if (not check or check.get("state") in LIVE_CHECK or check.get("reason") in UNPOSTED
                    or any(isinstance(p.get("check"), dict) and p["check"].get("token") == check.get("token") for p in posts)):
                return
            if check.get("state") == "code-failure":
                import verify  # late: verify.py imports this module
                if verify.superseded(verify.Path(os.path.abspath(d)), table):
                    check.update(state="infrastructure", reason="superseded")
                    write_table(d, table)
                    check_event(d, table.get("candidate"), check)
                    return
            mark = {"candidate": table.get("candidate"), "token": check.get("token"), "state": check.get("state"), **tier_field(check)}
            if mark["state"] == "green" and mark.get("tier") and ready_to_accept(d, posts, table, policy_of(state), members):
                return final_passed(table, mark)
            if mark["state"] == "green" and mark.get("tier") and blocked_since(mark["candidate"]):
                post = blocked_post(table, mark, blocked_since(mark["candidate"]))
            elif mark["state"] == "green" and not mark.get("tier") and (verdict := kept_verdict(state, posts, table)):
                return keep_pass(table, mark, verdict)
            elif mark["state"] == "green":
                post = green_post(table, mark)
            elif mark["state"] == "code-failure" and rerun_no_owner(d, table, posts):
                table["check"] = new_check(table, tries=check.get("tries", 1) + 1, reason="rerun")
                write_table(d, table)
                check_event(d, mark["candidate"], table["check"])
                return
            elif mark["state"] == "code-failure":
                if mark.get("tier"):  # the pass was of the narrow checks, and the work does not hold against these
                    void_pass(d, members)
                    table = table_of(d)
                post = route_post(table, mark)
            else:
                lines = "\n".join(map(result_line, check.get("results") or []))
                # A rerun of `dirty` checks tests files that changed since: the next candidate is the dispatch's to make.
                late = timeout_note(d, check)
                again = "" if late else "\n%s." % ("Put right what does not belong, then `board.py %s dispatch` prepares the candidate anew" if check.get("reason") == "dirty"
                         else "`board.py %s checks` runs them again") % os.path.abspath(d)
                post = post_message(COORDINATOR, "@coordinator The checks of candidate %s ended %s (%s): not a rejection of "
                                    "anyone's work.%s%s" % (
                                        mark["candidate"], mark["state"], check.get("reason"),
                                        ("\n" + lines if lines else "") + tree_note(check) + late + flaky_note(check),
                                        again), [COORDINATOR], told=False, check=mark)
            posts.append(post)
            if mark["state"] == "green":  # the candidate is this verifier's now: the roster says so for `deliver`
                save(d, state)

        def ready_transition(table, verifier):
            """Candidate TABLE, passed by VERIFIER and by every check, goes on as the run's accept policy says. One whose
            final checks fail as they did before the work is never landed by the engine."""
            eff_accept = accept_policy(state)
            event(d, "transition", what="ready-to-accept", candidate=table["candidate"], verifier=verifier, accept=eff_accept)
            if eff_accept == "preapproved" and not table.get("partial") and not red_before(table):
                land(table["candidate"], by="engine")

        def accept_step(cand):
            """What the post of a passed candidate CAND says comes next, by who accepts it under the run's policy."""
            run_dir = os.path.abspath(d)
            return {"coordinator": " Run: verify.py %s %s accept %s" % (run_dir, os.path.dirname(os.path.dirname(run_dir)), cand),
                    "user": " It waits for the user's /swarm-approve accept."}.get(accept_policy(state), "")

        def keep_pass(table, mark, verdict):
            """Candidate TABLE keeps the pass VERDICT files for the candidate it replaced (`kept_verdict`): recorded and
            posted as the verdict action does, then on as after any pass. No verifier is asked, so none is woken."""
            kept = table["carried"]
            table.update(verified_by=kept["by"], verifier_active=True)
            if kept.get("verifiers") is not None:
                table["verifiers"] = kept["verifiers"]
            write_table(d, table)  # first: cut short here, the next waiter finds no post of this token and posts it
            fields = kept_pass_fields(table, verdict)
            due = final_due(d, posts + [{"seq": posts[-1]["seq"] + 1, "agent": COORDINATOR, **fields}], table, policy_of(state), members)
            # Woken only where the next step is the coordinator's: final checks post their own end, and preapproved lands it.
            to = [] if due or accept_policy(state) == "preapproved" else [COORDINATOR]
            step = " Its final checks start now, and it can be accepted once they pass." if due else accept_step(table["candidate"])
            lines = "\n".join(map(result_line, table["check"].get("results") or [])) + tree_note(table["check"])
            posts.append(post_message(COORDINATOR, "%s\n%s" % (kept_pass_text(table, verdict, step, bool(to)), lines), to,
                                      told=False, check=mark, **fields))
            event(d, "transition", what="pass-kept", candidate=table["candidate"], previous=kept["candidate"],
                  verifier=kept["by"], verdict=kept["post"])
            if not final_owed(table):
                ready_transition(table, kept["by"])
            elif due:
                start_final(d, table)

        def final_passed(table, mark):
            """The final checks of candidate TABLE passed and its verdict stands: no second one is asked for."""
            if red_before(table):
                return final_red_before(table, mark, red_before(table))
            cand, verifier = mark["candidate"], table["verified_by"]
            lines = "\n".join(map(result_line, table["check"].get("results") or [])) + tree_note(table["check"])
            # Under preapproved the landing posts what is left to do: this one is then the record alone.
            to = [] if accept_policy(state) == "preapproved" else [COORDINATOR]
            posts.append(post_message(COORDINATOR, "%sThe final checks of candidate %s passed, and the pass of @%s stands.%s\n%s" % (
                "@coordinator " if to else "", cand, verifier.lstrip("@"), accept_step(cand), lines), to, told=False, check=mark))
            ready_transition(table, verifier)

        def final_red_before(table, mark, red):
            """The final checks RED of candidate TABLE fail as they do on the commit the run began from: its pass stands,
            no worker is given them, and nothing lands until `accept` is run or approved."""
            cand, run_dir = mark["candidate"], os.path.abspath(d)
            step = ("It waits for the user's /swarm-approve accept." if accept_policy(state) == "user" else
                    "To accept it as it is: verify.py %s %s accept %s" % (run_dir, os.path.dirname(os.path.dirname(run_dir)), cand))
            posts.append(post_message(COORDINATOR, "@coordinator The final checks of candidate %s fail, and in the same way on "
                                      "the commit the run began from: nothing in this run causes it, and the pass of @%s "
                                      "stands. Name them in your report to the user. %s\n%s" % (
                                          cand, table["verified_by"].lstrip("@"), step,
                                          "\n".join(result_line(one) + (failure_note(one) + start_note(one) if one in red else "")
                                                    for one in table["check"]["results"]) + tree_note(table["check"])),
                                      [COORDINATOR], told=False, check=mark, route="failing-before"))
            event(d, "route", candidate=cand, finding=None, to=COORDINATOR, why="failing-before", token=mark["token"])
            ready_transition(table, table["verified_by"])

        def blocked_since(cand):
            """The verifier whose blocked verdict on candidate CAND is the newest word on it: no verdict and no check of
            that candidate was posted after it. None otherwise: a later check of it is announced as any is."""
            about = [p for p in posts if (p.get("check") or {}).get("candidate") == cand
                     or (verdict_word(p) and p.get("candidate") in (None, cand))]
            first = next((at for at, p in enumerate(about) if p.get("check")), len(about))
            last = about[-1] if len(about) > first else {}
            return last["agent"] if last.get("outcome") == "blocked" else None

        def blocked_post(table, mark, verifier):
            """Final checks that passed after VERIFIER withdrew its pass with a blocked verdict: whether that candidate
            is tried again is the coordinator's word, so the verifier is not asked a second time by the engine. The post
            names the one that can give a verdict now: under `fresh_verifier`, or after a `replace`, not VERIFIER."""
            heir = successor(verifier, members)  # a retired verifier takes no post
            entry = members.get(heir, {})
            if entry.get("killed"):
                step = "%s, and ask that one for the verdict: @%s is retired" % (put_in_place([heir], state), heir)
            else:
                step = "ask for the verdict by a post to @%s%s%s" % (
                    heir, "" if heir == verifier else ", which took its place",
                    "" if entry.get("id") else ", and start it if it has no agent yet")
            lines = "\n".join(map(result_line, table["check"].get("results") or [])) + tree_note(table["check"])
            return post_message(COORDINATOR, "@coordinator The final checks of candidate %s passed, after @%s's blocked verdict "
                                "withdrew its pass. Nothing is ready to accept: settle what blocked it, then %s.\n%s" % (mark["candidate"], verifier, step, lines),
                                [COORDINATOR], told=False, check=mark)

        def green_post(table, mark, recipients=None, told=False):
            """The one CANDIDATE post of green checks: every verifier, and the coordinator when one of them has no agent
            to wake (or there is none). It starts them, and is woken to, unless the hooks do: the post then says so by its
            `route`, and waits for the coordinator's next turn. Decided as the post is written: a start of theirs that
            fails wakes the coordinator by itself."""
            verifiers = ([name for name, entry in members.items() if entry.get("role") == "verifier" and not entry.get("killed")]
                         if recipients is None else recipients)
            unstarted = [n for n in verifiers if not members[n].get("id")]
            to = verifiers + ([COORDINATOR] if unstarted or not verifiers else [])
            ready = readiness(members, posts)
            by_hooks = bool(unstarted) and not state.get("paused") and all(
                members[n].get("milestone_held") != "1" and "start_failed" not in members[n] and any(n in briefed(p) for p in posts)
                and hooks_start(state, n, verifier_due(members[n], table, ready)) for n in unstarted)
            lines = "\n".join(map(result_line, table["check"].get("results") or [])) + tree_note(table["check"])
            unsteady = came_and_went(table)
            if unsteady:
                lines += ("\nThese failed first and passed when run again on the same files:\n%s\nSuch a check is flaky, or "
                          "depends on order, or shows a race in the work. Read what failed in its log, and raise it as a finding "
                          "unless you can name a cause outside the work." % "\n".join(
                              result_line(one) + failure_note(one) for one in unsteady)) + flaky_note(table["check"])
            import verify  # late: verify.py imports this module
            probed = verify.revert_note(table)
            lines += "\n" + probed if probed else ""
            starts = "\nThe hooks start %s (auto_spawn=on)." % " ".join("@" + n for n in unstarted) if by_hooks else ""
            # Seen 2026-12-30: a second candidate's post named no change, and its verifier found the four files by their
            # modification times, at 172k tokens held a step.
            compared = compared_line(table.get("compared") or {}, posts)
            return post_message(COORDINATOR, "%s CANDIDATE %s (path %s, digest %s): its checks ran detached.\n%s\n%sThe checks "
                                "passed: run nothing. Review the diff and the READY reports, then post your verdict.%s%s" % (
                                    " ".join("@" + name for name in to), mark["candidate"], table.get("path"),
                                    table.get("digest"), lines, compared, final_note(table), starts), to, told=told, requests=mark["candidate"],
                                check=mark, **({"route": HOOKS_START} if by_hooks else {}))

        def failure_note(entry):
            log_path = entry.get("log")
            if not log_path:
                return ""
            import verify  # late: verify.py imports this module
            try:
                hits = verify.failure_lines(verify.Path(log_path))
            except (OSError, ValueError):
                return " (log unreadable)"  # said, so a missing pointer is not read as a log with no failing line
            return " (lines %s)" % ", ".join(str(n) for n, _ in hits) if hits else ""

        def route_post(table, mark):
            """A code failure, sent to the one worker whose change the logs name, else to the coordinator."""
            failing = [one for one in table["check"].get("results") or [] if isinstance(one, dict) and one.get("reason") in FAILING]
            if sameness_measured(failing):
                return start_post(table, mark, failing)
            owner, why, files = route_of(d, table, failing, posts)
            owner = owner and successor(owner, members)
            if owner and owner in members and not members[owner].get("killed"):
                if heavy(owner, members[owner], posts, policy_of(state)):
                    why = "owner-stopped"
                else:
                    return owner_post(table, mark, failing, owner, files)
            elif why == "one-owner":
                why = "no-owner"  # its owner is retired with no successor
            twice = "" if failed_anew(table["check"], failing) else " twice"
            text = "@coordinator The checks of candidate %s failed%s, and no one worker's change explains it (%s): %s.\n%s\n" \
                   "Give it to the worker it belongs to, or settle it yourself." % (
                       mark["candidate"], twice, why, ROUTE_WHY[why],
                       "\n".join(result_line(one) + failure_note(one) + start_note(one) for one in failing)
                       + tree_note(table["check"]) + timeout_note(d, table["check"]) + flaky_note(table["check"]))
            post = post_message(COORDINATOR, text, [COORDINATOR], told=False, check=mark, route=why)
            event(d, "route", candidate=mark["candidate"], finding=None, to=COORDINATOR, why=why, token=mark["token"])
            return post

        def start_post(table, mark, failing):
            """A code failure the start commit has too: no worker is given it and the coordinator is not woken for it,
            the post waiting on its board with the others it reads when it next acts."""
            twice = " twice" if (table["check"].get("tries") or 1) > 1 else ""
            text = ("@coordinator The checks of candidate %s failed%s, and they fail the same way on the start commit "
                    "%s: nothing this candidate holds causes them, and no worker's change explains them either. Nothing "
                    "to fix in this candidate: the commit the run started from fails them (logs beside each).\n%s" % (
                        mark["candidate"], twice, str(table.get("base") or "")[:12],
                        "\n".join(result_line(one) + failure_note(one) + start_note(one) for one in failing)
                        + tree_note(table["check"])))
            post = post_message(COORDINATOR, text, [COORDINATOR], told=False, check=mark, route="failing-before")
            event(d, "route", candidate=mark["candidate"], finding=None, to=COORDINATOR, why="failing-before",
                  token=mark["token"])
            return post

        def pause_rework(to, text, fields, by, author):
            """Pause the run when the fail AUTHOR is about to post, FIELDS with TEXT, is one too many for its worker, and
            return why, or "". Kept on the post too (`paused_run`): `resume` and `close` clear the state's."""
            if state.get("paused"):
                return ""
            stuck, capped = rework_pause(state, posts + [{"seq": len(posts) + 1, "agent": author, "text": text, "to": to, **fields}])
            if stuck:
                state["paused"], state["paused_by"] = stuck, by
                fields["paused_run"] = stuck
            if capped:
                event(d, "transition", what="rework-cap", member=capped)  # `stats` counts it
            return stuck

        def owner_post(table, mark, failing, owner, files):
            """The engine's NOT PASSED of OWNER: a finding the board numbers, as a verdict's, with the check's class as
            its cause, and the verdict's pause (`rework_pause`)."""
            first = failing[0]
            number = 1 + max((int(name[1:]) for entry in posts for name in entry.get("findings", [])), default=0)
            raised = {"id": "F%d" % number, "cause": first.get("class") if first.get("class") in CAUSES else "integration",
                      "evidence": "%s check `%s` %s; log %s%s; names %s" % (
                          first.get("class"), first.get("command"),
                          "exit %s" % first.get("exit") if first.get("reason") == "exit" else first.get("reason"),
                          first.get("log"), failure_note(first), ", ".join(files))}
            given = {"outcome": "fail", "rejects": [owner], "raised": [raised], "ruled": {},
                     "note": "Found by the candidate's detached checks, not by a verifier: fix it, then answer %s in your "
                             "next READY." % raised["id"] + tree_note(table["check"]) + flaky_note(table["check"])}
            text = verdict_text(given, mark["candidate"])
            fields = {"outcome": "fail", "rejects": [owner], "findings": [raised["id"]], "raised": [raised], "rulings": {},
                      "candidate": mark["candidate"], "digest": table.get("digest"), "check": mark, "route": "one-owner"}
            stuck = pause_rework([owner], text, fields, "check", COORDINATOR)  # the verdict's pause, as `verdict` counts it
            post = post_message(COORDINATOR, text, [owner], save_roster=bool(stuck), told=False, **fields)
            event(d, "route", candidate=mark["candidate"], finding=raised["id"], to=owner, why="one-owner", token=mark["token"])
            return post

        def tell_late(token):
            """Tell the leader, once for the attempt TOKEN names, that its checks have run past `notice_after`: the step, the
            minutes and the limit. It asks nothing and ends nothing."""
            nonlocal state, posts, members
            state, posts = relocked()
            members = state["members"]
            check = check_of(None if state.get("closed") else table_of(d))
            if not check or check.get("token") != token or not checks_late(check):
                return
            name, step = table_of(d)["candidate"], running_record(d).get("step") or {}
            minutes = round((time.time() - check["started"]) / 60)
            doing = "Check %s of %s runs, `%s`, since %s, and is ended at %s s." % (
                step["index"], step["count"], step["command"], time.strftime("%H:%M", time.localtime(step["started"])),
                step["limit"]) if step else "All have ended; a failure is being compared with the start commit."
            event(d, "checks-late", candidate=name, token=token, minutes=minutes, limit=check["notice_after"], step=step.get("command"))
            leader = LEAD if led_by_agent(state) else COORDINATOR
            post_message(COORDINATOR, "@%s The checks of candidate %s have run for %d min, past the %d s after which you are "
                         "told. %s Nothing is asked of you: the run goes on when they end.%s `limit checks_notice=SECONDS` moves "
                         "this notice." % (leader, name, minutes, check["notice_after"], doing,
                                           "" if leader == LEAD else " `checks --stop` ends them now."),
                         [leader], told=False, notice=LATE_NOTICE, candidate=name)

        def serve_checks():
            """The checks waiter (`checks --owed`): run the queued checks of the candidate on the table through verify.py,
            one token at a time, and post each outcome. One waiter at a time, by its lock, which verify.py holds as well."""
            nonlocal state, posts, members
            with open(os.path.join(d, CHECKS_WAITER), "a") as waiter:
                try:
                    fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return  # another waiter serves them
                while True:
                    table = None if state.get("closed") else table_of(d)
                    announce(table)
                    check = check_of(table)
                    if not check or check.get("state") != "queued":
                        # Let go, then a last look: what was queued after it looked, while no other waiter could start.
                        fcntl.flock(waiter, fcntl.LOCK_UN)
                        state, posts = relocked()
                        members = state["members"]
                        if not queued_check(d, state):
                            return
                        try:
                            fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            return
                        continue
                    lock.release()
                    def late(token=check["token"]):
                        try:
                            tell_late(token)
                        finally:
                            lock.release()
                    run_verify_checks(d, table, check["token"], waiter.fileno(), late)
                    state, posts = relocked()
                    members = state["members"]
                    crashed(check["token"])

        def gate_failure_post(name, gate_rec, failing):
            """The engine's NOT PASSED of NAME for a failed gate, addressed to NAME only."""
            next_num = 1 + max((int(fid[1:]) for entry in posts for fid in entry.get("findings", [])), default=0)
            raised, lines = [], []
            for idx, r in enumerate(failing):
                fid = "F%d" % (next_num + idx)
                why = "exit %s" % r.get("exit") if r.get("reason") == "exit" else r.get("reason")
                # A command that already failed on the starting commit names that log too: it is the evidence.
                start = r.get("start_log") if r.get("reason") == "failing-before" else None
                baseline = " (the starting commit fails it too: log %s)" % start if start else ""
                evidence = "%s gate `%s`: %s in %ss%s; log %s%s" % (
                    r.get("class"), r.get("command"), why, r.get("seconds"), baseline, r.get("log"), failure_note(r))
                cause = r.get("class") if r.get("class") in CAUSES else "compile"
                raised.append({"id": fid, "evidence": evidence, "cause": cause, "revision": gate_rec.get("commit")})
                lines.append("- %s: %s" % (fid, evidence))
            fids = [entry["id"] for entry in raised]
            # A gate that fails on the commit the READY started from lands nothing whatever the member changes: the
            # run cannot pass it, and only the coordinator (or the user) decides what happens to it.
            baseline = [r for r in failing if r.get("reason") == "failing-before"]
            fix = "Fix it, commit, and report READY again answering %s in answers." % ", ".join(fids)
            land = ("%s %s on the commit your READY started from, so this READY cannot land whatever you change: tell the "
                    "user." % (", ".join(fids), "fails" if len(baseline) == 1 else "fail"))
            text = "NOT PASSED @%s: the gate on your READY #%s (commit %s) failed\n%s\n%s" % (
                name, gate_rec.get("seq"), str(gate_rec.get("commit") or "")[:12], "\n".join(lines), land if baseline else fix)
            gate_mark = {"member": name, "seq": gate_rec.get("seq"), "commit": gate_rec.get("commit"),
                         "token": gate_rec.get("token"), "state": gate_rec.get("state")}
            fields = {"outcome": "fail", "rejects": [name], "findings": fids, "raised": raised,
                      "rulings": {}, "gate": gate_mark}
            stuck = pause_rework([name], text, fields, "gate", COORDINATOR)
            to = [name]
            if heavy(name, members[name], posts, policy_of(state)):
                # As route_post: a worker past its context stop is not woken, so the coordinator hears of it too.
                to.append(COORDINATOR)
                text = "@coordinator @%s is stopped at its context ceiling (%s): give this to a successor or settle it.\n%s" % (
                    name, ROUTE_WHY["owner-stopped"], text)
                event(d, "route", member=name, finding=fids[0], to=COORDINATOR, why="owner-stopped", token=gate_rec.get("token"))
            post = post_message(COORDINATOR, text, to, save_roster=bool(stuck), told=False, **fields)
            posts.append(post)

        def gate_unknown_post(name, gate_rec):
            """The engine's notice of NAME's gate that ended with nothing to judge: not a rejection of anyone's work, and
            the commit it gated is in no candidate. Addressed to the coordinator; NAME hears it too."""
            why = gate_rec.get("reason") or gate_rec.get("state")
            text = ("The gate on @%s's READY #%s (commit %s) ended %s: not a rejection of anyone's work, and the commit "
                    "is in no candidate until a gate of it passes. Have @%s report READY again once the gate can run, or "
                    "tell the user it cannot" % (name, gate_rec.get("seq"), str(gate_rec.get("commit") or "")[:12], why, name))
            gate_mark = {"member": name, "seq": gate_rec.get("seq"), "commit": gate_rec.get("commit"),
                         "token": gate_rec.get("token"), "state": gate_rec.get("state")}
            posts.append(post_message(COORDINATOR, text, [COORDINATOR, name], told=False, gate=gate_mark))

        def publish_gate(name, token):
            """NAME's ended gate TOKEN, once: its NOT PASSED post, or the pass-through to the plan, then `published` on
            it. A waiter that dies first leaves it unpublished, and recovery starts one that publishes it."""
            nonlocal state, posts, members
            entry = members.get(name)
            gate_rec = entry.get("gate") if isinstance(entry, dict) else None
            latest = latest_reports(posts).get(name)
            if (entry and not entry.get("killed") and isinstance(latest, dict) and latest.get("kind") == "ready"
                    and latest.get("seq") == gate_rec.get("seq")):
                failing = [r for r in (gate_rec.get("results") or []) if isinstance(r, dict)
                       and r.get("reason") in FAILING] if gate_rec.get("state") == "code-failure" else []
                told = any(isinstance(p.get("gate"), dict) and p["gate"].get("token") == token for p in posts)
                # Only a gate that passed lets this worker's commit into a candidate. One that found a defect is that
                # worker's NOT PASSED, and one that ended with nothing to judge (a timeout, a checkout that could not be
                # made) is announced as that: it used to run the plan as if it had passed, and nobody heard of it.
                current = gate_rec.get("state")
                if current == GATE_PASSED:
                    dispatch_plan(name)  # lets the lock go: state is read again below
                elif current in LIVE_CHECK:
                    pass  # not ended: its waiter, or the recovery that started one, finishes it
                elif failing and not told:
                    gate_failure_post(name, gate_rec, failing)
                elif not told:
                    gate_unknown_post(name, gate_rec)
            entry = state["members"].get(name)
            gate_rec = entry.get("gate") if isinstance(entry, dict) else None
            if isinstance(gate_rec, dict) and gate_rec.get("token") == token:
                gate_rec["published"] = True
                save(d, state)

        def serve_gate(name):
            """The per-member gate waiter (`checks --gate=NAME`): serve queued gates for NAME via verify.py gate."""
            nonlocal state, posts, members
            run_dir = os.path.abspath(d)
            project = os.path.dirname(os.path.dirname(run_dir))
            with open(gate_file(d, GATE_WAITER_PREFIX, name), "a") as waiter:
                try:
                    fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return
                while True:
                    entry = members.get(name)
                    gate_rec = entry.get("gate") if isinstance(entry, dict) else None
                    if unpublished_gate(gate_rec) and not state.get("closed"):
                        publish_gate(name, gate_rec["token"])  # its waiter died before it did
                        continue
                    if state.get("closed") or not isinstance(gate_rec, dict) or gate_rec.get("state") != "queued":
                        fcntl.flock(waiter, fcntl.LOCK_UN)
                        state, posts = relocked()
                        members = state["members"]
                        entry = members.get(name)
                        gate_rec = entry.get("gate") if isinstance(entry, dict) else None
                        if state.get("closed") or not isinstance(gate_rec, dict) or gate_rec.get("state") != "queued":
                            return
                        try:
                            fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            continue
                        except BlockingIOError:
                            return
                    token = gate_rec["token"]
                    lock.release()
                    with contextlib.suppress(OSError):
                        subprocess.run([sys.executable, "-B", VERIFY_SCRIPT, run_dir, project, "gate", name,
                                        "--token=" + token], pass_fds=(waiter.fileno(),),
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    state, posts = relocked()
                    members = state["members"]
                    entry = members.get(name)
                    gate_rec = entry.get("gate") if isinstance(entry, dict) else None
                    if not isinstance(gate_rec, dict) or gate_rec.get("token") != token:
                        continue
                    if gate_rec.get("state") in LIVE_CHECK:  # gates never requeue: verify wrote no outcome, nor will
                        running = gate_running_record(d, name)
                        if running.get("token") == token and foreign_group(running.get("check_pgid")):
                            signal_group(running["check_pgid"], signal.SIGKILL)  # its command runs in a session of its own
                        with contextlib.suppress(OSError):
                            os.remove(gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT))
                        end_gate(d, state, name, "crashed")
                    publish_gate(name, token)

        def crashed(token):
            """verify.py ended and left the check it ran with TOKEN queued or running: it wrote no outcome, nor will."""
            table = None if state.get("closed") else table_of(d)
            check = check_of(table)
            if check and check.get("token") == token and check.get("state") in LIVE_CHECK:
                running = running_record(d)
                if running.get("token") == token and foreign_group(running.get("check_pgid")):
                    # Each command runs in a session of its own: one verify.py died running would go on in the checkout.
                    signal_group(running["check_pgid"], signal.SIGKILL)
                drop_running_record(d, token)
                end_check(d, table, "crashed")

        def unmerged(repo, deps, revision):
            """The dependencies, of {name: READY post}, whose READY commit REVISION does not contain."""
            return [dep for dep, post in deps.items() if post.get("revision") and not is_ancestor(repo, post["revision"], revision)]

        if not is_shared and cmd not in NO_RECOVERY and not state.get("closed"):
            for name in [name for name, member in members.items() if "rotating" in member and not member.get("killed") and not state.get("paused")]:
                with contextlib.redirect_stdout(sys.stderr):  # what this command prints may be read as JSON
                    successor_verifier(name)
            owed = state.get("owed_dispatch")
            if (isinstance(owed, dict) and owed.get("for") and not owed.get("failed") and cmd != "dispatch"
                    and time.time() - owed.get("queued", 0) > QUEUED_STALE_S):  # cut short before its waiter was started
                start_waiter()

        if cmd == "started":
            name = known(args[0])
            member = members[name]
            address, expected = args[1], args[2]
            isolated = None
            if len(args) == 4:
                if args[3] not in {"isolated=0", "isolated=1"}:
                    sys.exit("started optional 4th argument must be isolated=0 or isolated=1")
                isolated = args[3].partition("=")[2]
            if name == COORDINATOR:
                if take(state, address, expected):
                    save(d, state)
                    event(d, "transition", what="coordinator-started")
                return
            if member.get("killed"):
                sys.exit("the assignment is no longer active")
            if member.get("milestone_held") == "1":
                cur_ms = next((m.get("name") for m in (state.get("milestones") or []) if m.get("stage") == "started"), "current")
                sys.exit("@%s belongs to milestone %s, which starts once milestone %s is accepted, its commit has landed and `milestone --next` has run"
                         % (name, member.get("milestone"), cur_ms))
            validate_member(name, member, {"id": address}, members)
            if member.get("id") == address:
                dirty = False
                for key in ("wake_claim", "last_nudged_seq", "told"):
                    if key in member:
                        member.pop(key, None)
                        dirty = True
                if isolated is not None and member.get("isolated") != isolated:
                    member["isolated"] = isolated
                    dirty = True
                if dirty:
                    save(d, state)
                return
            if member.get("id", "") != expected:
                sys.exit("the roster address changed while the agent was starting")
            # What the old agent read, the new one has not.
            for key in AGENT_STATE:
                member.pop(key, None)
            readdressed(state, member)
            member["id"] = address
            member.pop("start_failed", None)
            started_as(member)
            cap_advisor(state, member)
            if isolated is not None:
                member["isolated"] = isolated
            else:
                member.pop("isolated", None)
            save(d, state)

        elif cmd == "revoke":  # the hooks' own: a coordinator's agent loses the role before anyone else acts in it
            if revoke(state, *args):
                save(d, state)
                refusal = {"refusal": args[2]} if args[2:] and args[2] else {}
                event(d, "transition", what="coordinator-revoked", why=args[1], **refusal)
            if args[1] == ROLLOVER:  # the handoff record its successor is started on, asked again after a reload too
                print(close_record(d, state))

        elif cmd == "start-failed":  # the hooks' own: their one try is spent, so the start is the coordinator's
            if re.fullmatch(r"[0-9]{1,15}", args[1]) is None:
                sys.exit("start-failed takes the number of the brief the start was for")
            member = members[known(args[0])]
            if not member.get("id") and not member.get("killed"):
                member["start_failed"] = int(args[1])
                save(d, state)

        elif cmd == "handing":  # the hooks' own: the coordinator's agent is asked for its record, once
            if ask_record(state, args[0]):
                save(d, state)
                event(d, "transition", what="coordinator-handing", held=members[COORDINATOR].get("held"))

        elif cmd == "member":
            name = args[0].lstrip("@").lower()
            # a member registered before names had to end in a letter or digit stays manageable
            if name not in members and not usable_name(name, members):
                sys.exit("bad member name %r: use lowercase letters, digits, underscores and hyphens, ending in a letter or digit, and not a group's name or %s"
                         % (name, ", ".join(sorted(RESERVED))))
            before_counts, before_family = roster_counts(state), set(family_limit_errors(state))
            was_fable_inv = (name in members and kind_of(members[name]) == "investigator"
                             and family(model_of(members[name])) == "fable")
            created = name not in members
            member = members.setdefault(name, {"role": "worker", "last_read_seq": len(posts), "generation": 0})
            previous = member.copy()
            changes = assignments(args[1:], MEMBER_FIELDS | {"takeover"})
            over = changes.pop("takeover", "").strip()
            if leads(state, name) or leads(state, changes.get("group", "")):
                sys.exit("@lead is the user's conversation in this run: no member or group takes that name")
            if re.fullmatch(r"\+[0-9]{1,15}", changes.get("budget", "")):
                # An increment on the budget in force for it now, under the lock, as `limit budget=+N` does.
                standing = 0 if created else member_budget(state, member)
                if not standing:
                    sys.exit("budget=%s raises @%s's budget, and it has none: give the figure, budget=<tokens>"
                             % (changes["budget"], name))
                changes["budget"] = str(standing + int(changes["budget"][1:]))
            if created and "killed" in changes:
                sys.exit("@%s is not on the roster, so there is nobody to retire. Nothing was changed" % name)
            # A retired member's record is history: its role still says whose verdicts and reports its posts were. Only
            # its goals can still be let go, or what it never reported would hold them open for good.
            is_letting_go = "goals" in changes and set(tied(changes)) <= set(tied(previous))
            if previous.get("killed") and changes.keys() - {"killed", "why", *(["goals"] if is_letting_go else [])}:
                sys.exit("@%s has been retired, so its assignment no longer changes. To put a member in its place, %s"
                         % (name, put_in_place([name], state)))
            if "id" in changes and changes["id"] != member.get("id"):
                for key in AGENT_STATE:
                    member.pop(key, None)
                readdressed(state, member)
                if "isolated" not in changes:
                    member.pop("isolated", None)
            milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else []
            if "milestone" in changes:
                why = milestone_refusal(name, changes["milestone"], changes.get("role", member.get("role", "worker")),
                                        changes.get("id") or member.get("id"), milestones)
                if why:
                    sys.exit(why)
                if not changes["milestone"]:
                    member.pop("milestone", None)
                    changes.pop("milestone", None)
            elif created and milestones and changes.get("role", member.get("role", "worker")) != "verifier":
                default_ms = next((m["name"] for m in milestones if isinstance(m, dict) and m.get("stage") == "started"), None) or next(
                    (m["name"] for m in milestones if isinstance(m, dict) and m.get("stage") == "planned"), None)
                if default_ms:
                    changes["milestone"] = default_ms
            if member.get("profile") in READ_ONLY and "profile" in changes and changes["profile"] not in READ_ONLY and "writes" not in changes:
                member.pop("writes", None)  # a specialist turned worker or designer writes again unless told otherwise
            waited = set(dependencies(previous))
            member.update(changes)
            merge_after(member, changes, previous.get("after", ""))
            if "reviews" in changes:
                set_reviews(member, changes["reviews"], members)
            elif member.get("role") != "verifier":
                member.pop("reviews", None)
            if member.get("killed"):  # a retired member runs no more turns: nothing is paused
                member.pop("paused", None)
                member.setdefault("retired_at", len(posts))
                standing = readiness({**members, name: previous}, posts).get(name, {}).get("revision")
                if standing and "killed" not in previous:
                    member["stood"] = standing  # the commit that counted when it left: work built on it stays good
            validate_member(name, member, changes, members)
            if (created or {"paths", "lines", "profile", "role", "writes", "consult", "whole"} & changes.keys()) and not member.get("killed"):
                # What it held is measured again when `whole` changes how its files count.
                is_weighed_alike = (previous.get("whole") == "1") == (member.get("whole") == "1")
                if refusal := scope_refusal(project_of(d), state, name, member, claims(previous) if is_writer(previous) and is_weighed_alike else ()):
                    sys.exit(refusal + NOTHING_CHANGED)
            if previous.get("id") and "paths" in changes:
                keep_handled(member, claims(previous))
            if previous.get("on_call") == "1" and not member.get("killed") and assignment_scope(previous) != assignment_scope(member):
                if refusal := back_to_work(state, name):
                    sys.exit(refusal + ". Nothing was changed")
            if previous.get("id") and is_writer(previous) and not is_writer(member):
                member["wrote"] = "1"  # it reads from now on, and what it wrote before stays its own
            why = tie_refusal(state, member) if {"goals", "role"} & changes.keys() else None
            if why:
                sys.exit(why)
            if {"paths", "apart"} & changes.keys():
                # Not named `repeated`: that is a function this command reads elsewhere, and a local would hide it.
                done_apart = repeats_work(d, state, name, member)
                if done_apart:
                    raise ValueError(done_apart)
            hold_milestones(state)
            if changes.get("id") and member.get("milestone_held") == "1":
                sys.exit(held_refusal(state, name, member))
            if changes.get("id"):  # after validation, which takes any effort= as named: one left empty comes from the size
                started_as(member)
                if changes["id"] != previous.get("id"):
                    cap_advisor(state, member)
            if changes.get("group") in {"", "-"}:
                member.pop("group", None)
            if "role" in changes or "consult" in changes:
                stranded(name, members)
            if (changes.keys() - {"killed", "why"} and kind_of(member) == "investigator"
                    and family(model_of(member)) == "fable"):
                if not was_fable_inv:
                    sys.exit("an investigator starts on Opus. Fable is the escalation after an Opus investigator fails: "
                             "board.py DIR replace OLD NEW model=fable effort=medium")
                if effort_of(member) != "medium":
                    sys.exit("a Fable investigator runs at medium effort")
            if ("depends" in changes or "milestone" in changes) and crosses_milestones(name, members, "milestone" in changes):
                sys.exit(CROSSED_MILESTONES)
            if "depends" in changes:
                deps = dependencies(member)
                member["depends"] = ",".join(deps)
                # Only the names this command adds, as `replace` checks them: a wait the member already had for one
                # retired since stays, or an after= could never be added to it.
                if any(dep not in members or members[dep].get("role") != "worker"
                       or members[dep].get("killed") or members[dep].get("consult") == "1" for dep in deps if dep not in waited):
                    sys.exit("dependencies must be registered, active non-consultant workers")
                frontier = list(deps)
                seen = set()
                while frontier:
                    dep = frontier.pop()
                    if dep == name:
                        sys.exit("dependency cycle")
                    if dep not in seen:
                        seen.add(dep)
                        frontier.extend(dependencies(members.get(dep, {})))
            ceiling = state.get("limits", {}).get("max_effort")
            if not created and ceiling in EFFORT_LEVELS and not member.get("killed"):
                old, new = effort_of(previous), effort_of(member)
                if (old in EFFORT_LEVELS and new in EFFORT_LEVELS
                        and EFFORT_LEVELS.index(new) > max(EFFORT_LEVELS.index(ceiling), EFFORT_LEVELS.index(old))):
                    sys.exit("effort increase exceeds the run's %s ceiling" % ceiling)
            errors = added_limit_errors(state, before_counts, before_family)
            if errors:
                sys.exit("over the run's limits, nothing was changed: " + "; ".join(errors))
            member_log["widened"] = widens(previous, member, changes)  # once nothing above can refuse it
            if member.get("killed") and previous.get("on_call") == "1" and not previous.get("killed"):
                if refusal := cold_removal({**state, "members": {**members, name: previous}}, posts, name, over):
                    sys.exit(refusal + NOTHING_CHANGED)
                record_takeover(d, state, name, [], over, name)
                print("note: @%s was on call at no cost, and nobody can ask it now: `who` on its files gives its record" % name)
            if "paths" in changes and writes(member):
                new_paths = [path for path in claims(member) if not any(path_covers(held, path) for held in claims(previous))]
                refusal, notice = cold_takeover(d, state, posts, name, new_paths, over)
                if refusal:
                    sys.exit(refusal + NOTHING_CHANGED)
                record_takeover(d, state, name, new_paths, over)
                if notice:
                    print(notice)
            if "budget" in changes:  # only now, when nothing above can refuse the change it reports
                pause_over_budget(state, [name])
            if model_of(member).lower() == "inherit" and any(f in state.get("limits", {}) for f in FAMILIES):
                print(f"note: @{name} has model=inherit, which cannot be checked against family limits here", file=sys.stderr)
            # A member whose READY stands and that only gave files away has nothing to do again. Seen live: three members
            # were woken to report the same READY anew, for 278k tokens.
            is_reassigned = (not member.get("killed") and assignment_scope(previous) != assignment_scope(member)
                             and not (narrows(previous, member, changes) and name in readiness(members, posts)))
            if not created and is_reassigned:
                member["assigned_at"] = len(posts)  # what it reported before is the old assignment's: see `assigned`
                # Its release onto the old work, or its wait for one: the new work has its own to wait for.
                for release in ("start_now", "start_on", "after_candidate", "after_brief"):
                    member.pop(release, None)
            if (is_reassigned
                    and latest_reports(posts).get(name, {}).get("kind") in {"ready", "finding"}):
                recipients = [name] + [n for n, entry in team_of(members).items() if n != name and (
                    name in dependencies(entry) or (entry.get("role") == "verifier" and in_play(d, name, members, posts)))]
                what = ("Review your scope and report again." if member.get("role") == "worker" else
                        "You are a %s now: your earlier report is withdrawn, and a %s posts no READY." % (member["role"], member["role"]))
                # It reaches the member ahead of the coordinator's own instruction. Seen live: a member ended its turn
                # on this notice alone, saying it could not act on it yet, and its hand-back woke the coordinator.
                what += (" The coordinator's instruction follows in a later post: read the board again for it before you "
                         "answer or report, and do not end your turn on this notice alone.")
                return post_message(COORDINATOR, f"@{name} Your assignment changed. {what}",
                                    recipients, kind="revise", subject=name, save_roster=True)
            if "killed" in changes and not previous.get("killed"):
                stop_gate(d, state, name, "killed", persist=False)
                end_open_turn(d, name, previous)
                table = table_of(d) or {}
                # another verifier's pass settles its goals too (`verify.pass_record`)
                given = table.get("verifiers") or {}
                settled = (table.get("verified_by") and not table.get("partial") and name in given
                           and (not isinstance(given, dict) or set(tied(member)) <= set(tied({"goals": given[name]})))
                           and policy_of(state)["each_verifier"] != "on")
                if (tied(member) and not settled and latest_reports(posts).get(name, {}).get("kind") != "ready"
                        and not any(post["agent"] == name and post.get("outcome") == "pass" for post in posts)):
                    print("note: @%s never %s, so its goals (%s) stay open: once its piece is done elsewhere or not needed, let them go with `member %s goals=`"
                          % (name, "passed a candidate" if member.get("role") == "verifier" else "reported", ", ".join(tied(member)), name))
                # Whoever only came after the retired member, and waits for nobody else, starts now: no READY will say so.
                through = readiness(members, posts)
                freed = [n for n, entry in team_of(members).items()
                         if name in soft(entry) and n not in through and not unmet(entry, members, through)]
                old_members = {**members, name: previous}
                old_ready = readiness(old_members, posts)
                workers = {w for w, e in team_of(members).items() if e.get("role") == "worker" and e.get("consult") != "1" and e.get("milestone_held") != "1"}
                # A member that never started and posted nothing held nothing the verifier has: a verifier addressed
                # since the newest READY already has the work. Seen live: retiring one woke the verifier only to answer
                # that nothing changes, and its hand-back woke the coordinator.
                started = previous.get("id") or any(p["agent"] == name for p in posts)
                newest = max((p["seq"] for p in through.values()), default=0)
                if workers and workers <= through.keys() and any(
                    e.get("role") == "worker" and e.get("consult") != "1" and e.get("milestone_held") != "1" and w not in old_ready
                    for w, e in team_of(old_members).items()
                ):
                    freed.extend(n for n, entry in team_of(members).items() if entry.get("role") == "verifier" and (
                        started or not any(n in p.get("to", ()) for p in posts if p["seq"] >= newest)))
                freed = list(dict.fromkeys(freed))
                if freed:
                    post_message(COORDINATOR, "%s @%s was retired and reports nothing. Go on without it (if you merged its commit, drop that merge from your branch), and name in "
                                        "your report what is missing for that." % (" ".join("@" + n for n in freed), name),
                                 freed, save_roster=True)
                    return dispatch_plan(COORDINATOR)
            save(d, state)
            if created and (short := outgrown(state)):
                print("note: " + short)
            if (created or {"effort", "size", "profile", "role"} & changes.keys()) and not member.get("id") and not member.get("killed") and (
                    effort := call_effort(member)):
                print('@%s is on %s effort, off its type\'s own: pass effort: "%s" on the Agent call that starts it' % (name, effort, effort))
            if {"paths", "lines", "writes", "profile"} & changes.keys() and claims(member) and only_reads(member) and not member.get("killed"):
                try:
                    tokens = reading_size(project_of(d), member)
                except Unmeasured as why:  # an investigator was refused before the roster was saved: the others read no scope whole
                    print("What @%s has to read is not measured: %s" % (name, why))
                else:
                    print("@%s has about %dk tokens to read in its paths=%s%s%s" % (name, round(tokens / 1000), ",".join(claims(member)), " lines=" + member["lines"] if member.get("lines") else "", (
                        ". One member reads about %dk and still has room to report: split the scope, or tell the user what will be left out"
                        % (SCOPE_TOKENS // 1000)) if tokens > SCOPE_TOKENS else ""))
            if changes.get("killed"):
                dispatch_plan(COORDINATOR)  # so may a retirement, of the last worker that was not ready

        elif cmd == "checks":  # the coordinator's rerun, and its --stop; with --owed or --gate=NAME, the waiter's own
            if len(args) == 1 and args[0].startswith(GATE_FLAG):
                target = args[0][len(GATE_FLAG):].lstrip("@").lower()
                if not target or target not in members or target == COORDINATOR:
                    return
                return serve_gate(target)
            if args == ["--owed"]:
                return serve_checks()
            if args and args != ["--stop"]:
                sys.exit("checks takes --stop, which ends the checks running now, or no argument, which runs them again")
            if state.get("closed"):
                sys.exit(RUN_CLOSED)
            table = table_of(d)
            check = check_of(table)
            if args:
                if not check or check.get("state") not in LIVE_CHECK:
                    sys.exit("nothing to stop: no checks of this run's candidate are queued or running")
                stop_checks(d, "stopped")
                print("Run checks to run them again, or record another plan with prepare --when-ready")
                return
            if final_due(d, posts, table, policy_of(state), members):  # its verdict was posted and they never started
                if not start_final(d, table):
                    sys.exit("the final checks of %s could not be started. Run checks again to retry" % table.get("candidate"))
                print("final checks of %s queued" % table.get("candidate"))
                return
            now = check.get("state") if check else "not queued for any candidate"
            # A candidate prepared by hand has no check yet, and a red one whose cause the coordinator settled itself
            # (an environment fault reads as code-failure) is the same candidate still. Seen 2026-12-07: both were
            # refused, the coordinator took a second hand-made candidate's checks for running, and the run sat idle.
            # One a verifier already tested by hand is past that: `accept` would then wait for a green it never needed.
            # One prepared with --no-checks has nothing to run: no waiter is started for it, and no check recorded
            # (found in review: a hand-prepared one entered queueing and ended spawn-error with nothing to run).
            unqueued = bool(table) and not table.get("accepted") and "check" not in table and bool(table.get("candidate")) \
                and bool(table.get("checks")) and not table.get("no_checks") \
                and not table.get("attempt") and not table.get("verified_by") and detached_for(table, state)
            if now not in (*RERUNNABLE, "code-failure") and not unqueued:
                sys.exit("nothing to rerun: checks are %s%s" % (now, ". checks --stop ends them" if now in LIVE_CHECK else ""))
            # A candidate a READY has left behind (withdrawn by a NOT PASSED, revised, or reported anew) is one whose
            # checks end `superseded` without running, and nobody is told: said here instead of queued for nothing.
            import verify  # late: verify.py imports this module
            if verify.superseded(verify.Path(os.path.abspath(d)), table):
                sys.exit("nothing to rerun: candidate %s no longer holds the workers' latest reports, so its checks would "
                         "decide nothing. It needs a fresh READY from the worker that was sent back: when the failure was "
                         "the environment's and you put it right, tell that worker so and to report READY again; the plan "
                         "then makes the next candidate and queues its checks" % table.get("candidate"))
            # Nor a candidate whose files are no longer the ones it was prepared from: its checks end `dirty` again,
            # each time they are asked for (found 2026-12-10).
            try:
                verify.check_inputs(verify.Path(os.path.abspath(d)), table)
            except (ValueError, OSError, KeyError) as stale:
                sys.exit(stale_candidate_refusal(table.get("candidate"), stale, planned(d) is not None))
            table["check"] = new_check(table)
            write_table(d, table)
            check_event(d, table.get("candidate"), table["check"])
            if not owe_checks(d, table):  # the check ended spawn-error, which a later `checks` reruns
                sys.exit("checks of %s could not be started: the waiter did not launch, so nothing runs. Run checks "
                         "again to retry" % table.get("candidate"))
            print("checks of %s queued%s" % (table.get("candidate"), "" if unqueued else " again"))

        elif cmd == "dispatch":  # verify.py's, after `prepare --when-ready` recorded the plan
            if args and args != ["--owed"]:
                sys.exit("dispatch takes no argument but --owed")
            if args:
                serve_owed()  # the waiter a refused dispatch started
            else:
                if state.get("closed"):
                    sys.exit(RUN_CLOSED)
                before = state.get("owed_dispatch") if isinstance(state.get("owed_dispatch"), dict) else None
                event(d, "plan", args=planned(d) or [])
                outcome = dispatch_plan(COORDINATOR)
                print(budget_line(state))
                current = state.get("owed_dispatch")
                # Served by hand (attention asked for it): cleared, unless a newer refusal came meanwhile or it failed.
                if before and outcome in ("done", None) and isinstance(current, dict) and current.get("token") == before.get("token"):
                    state.pop("owed_dispatch")
                    save(d, state)
                if outcome == "failed":
                    # Kept where attention shows it, and the command fails. Seen in an audit: the failure was printed,
                    # the command exited 0, and nothing on the board said a candidate was owed.
                    state["owed_dispatch"] = {"token": uuid.uuid4().hex, "author": COORDINATOR,
                                              "failed": failure["why"] or "the planned candidate could not be prepared"}
                    save(d, state)
                    sys.exit(1)

        elif cmd == "limit":
            raising = "--raise" in args
            # Beside the limits: policy keys, no --raise.
            policy_raw = [(match[1], match[2]) for match in map(POLICY_ARG.fullmatch, args) if match]
            for key, val in policy_raw:
                if key == "coordinator":
                    sys.exit("coordinator= is set at init, for the whole run: it does not change with limit")
                if key in INIT_ONLY_POLICY:
                    sys.exit("accept= and close= are the user's terms for this run, set at init: they do not change with limit")
            policy = []
            for key, val in policy_raw:
                allowed, _default = POLICY[key]
                if key in FIGURE_POLICY:
                    val = figure_policy_value("limit", key, val)
                elif allowed is None:
                    try:
                        val = clean_protected(val)
                    except ValueError:
                        sys.exit("limit: %s takes relative paths or globs, separated by commas" % key)
                elif val not in allowed:
                    sys.exit("limit: %s takes %s" % (key, "/".join(allowed)))
                policy.append((key, val))
            if policy:
                cur_pol = policy_of(state)
                eff_handover = next((v for k, v in reversed(policy) if k == "handover"), cur_pol["handover"])
                eff_cap = next((v for k, v in reversed(policy) if k == "context_cap"), cur_pol.get("context_cap") or None)
                if eff_cap and eff_cap != CAP_OFF and eff_handover != "on":
                    sys.exit("context_cap needs handover=on")
                asked_auto = next((v for k, v in reversed(policy) if k == "auto_handover"), None)
                if asked_auto == "on" and eff_handover != "on":
                    sys.exit("auto_handover needs handover=on")
                if asked_auto is None and eff_handover != "on" and cur_pol["auto_handover"] == "on":
                    policy.append(("auto_handover", "off"))  # it goes with the records it needs
            changes = assignments([arg for arg in args if arg != "--raise" and not POLICY_ARG.fullmatch(arg)], LIMITS)
            for key, what in (("budget", "budget"), ("budget_envelope", "envelope")):
                if re.fullmatch(r"\+[0-9]{1,15}", changes.get(key, "")):
                    # An increment, applied here under the lock to the figure as saved now: a total the pane worked out
                    # from an older view could lower one raised since.
                    standing = int(state.get("limits", {}).get(key) or 0)
                    if not standing:
                        sys.exit("%s=%s raises the run's %s, and the run has none: give the figure, %s=<tokens>"
                                 % (key, changes[key], what, key))
                    changes[key] = str(standing + int(changes[key][1:]))
            if any(changes[k] != "" and not re.fullmatch(r"[0-9]{1,15}", changes[k])
                   for k in changes if k in ("max_workers", "max_members", "budget", "budget_envelope", "member_budget", "advisor_calls")):
                sys.exit("limits are max_workers=N max_members=N budget=TOKENS budget_envelope=TOKENS member_budget=TOKENS advisor_calls=N and <model>=<types>, "
                         "for models: " + " ".join(FAMILIES))
            if changes.get("max_effort") not in (None, "", *EFFORT_LEVELS):
                sys.exit("invalid max_effort")
            if changes.get("advisor") not in (None, "", "off", "opus", "fable"):
                sys.exit("advisor takes opus, fable, or off")
            if changes.get("advisor_calls") and not int(changes["advisor_calls"]):
                sys.exit("advisor_calls takes a count from 1 for each member; advisor=off takes the advisor away")
            for model in FAMILIES:
                if changes.get(model):  # stored as the list it is: "architect,,architect" and "," are not two more forms
                    changes[model] = ",".join(dict.fromkeys(token for token in changes[model].split(",") if token))
                    if not changes[model]:
                        sys.exit("%s takes agent types (%s), member names, or none" % (model, ", ".join(DEFAULTS)))
                for token in changes.get(model, "").split(","):
                    if token in {"", "none"} or token in DEFAULTS:
                        continue
                    if not NAME.fullmatch(token):
                        sys.exit("%s=%s: list agent types (%s), member names, or none" % (model, changes[model], ", ".join(DEFAULTS)))
                    if token not in members:  # a name registered later is fine; a typo would lock the model for everyone
                        print("note: %s=%s names no agent type and no member yet. Types are: %s" % (model, token, ", ".join(DEFAULTS)))
            # A budget the run has already spent could only stop it at once, members mid-work and a verifier mid-test
            # included. Seen live: a coordinator asked to "limit the tokens" set 1.3M on a run that had used 7.7M.
            _, used = budget_usage(state)
            if changes.get("budget") and not state.get("paused") and 0 < int(changes["budget"]) <= used:
                sys.exit("The run has already used %s tokens, so budget=%s would pause it at once and stop every member "
                         "mid-work. Set a budget above what is used (used plus what the rest may cost), or stop the run "
                         "with pause" % (f"{used:,}", changes["budget"]))
            # Judged here, under the lock, against the budget as it stands now: the hooks judged a cut against the one
            # they read, which the user may have lowered since. A raise, or lifting the budget, says so with --raise,
            # which the hooks allow only with a figure the user wrote.
            standing = int(state.get("limits", {}).get("budget") or 0)
            if "budget" in changes and not raising and standing and (
                    not changes["budget"] or not int(changes["budget"]) or int(changes["budget"]) > standing):
                sys.exit("budget=%s would %s the run's budget of %s: that is the user's figure. Once they have named it, "
                         "run it again with --raise" % (changes["budget"], "lift" if not changes["budget"] or not int(changes["budget"])
                                                        else "raise", f"{standing:,}"))
            # The envelope is judged against the budget this command leaves. A cut ends the one that stood, so that no
            # raise undoes the cut; a raise past it takes it along, since the user has named the higher total.
            left = int(changes["budget"] or 0) if "budget" in changes else standing
            envelope = budget_envelope(state)
            stands = envelope if left and left >= standing else 0
            named = int(changes.get("budget_envelope") or 0)
            if named and not left:
                sys.exit("budget_envelope=%d is the total the run's budget may rise to, and the run has none: name both, "
                         "budget=<tokens> budget_envelope=%d" % (named, named))
            if named and named < left:
                sys.exit("budget_envelope=%d is under the run's budget of %d. To spend less, cut the budget: budget=%d"
                         % (named, left, named))
            if named > stands and not raising:
                sys.exit("budget_envelope=%d lets the run spend more: that is the user's figure. Once they have named it, "
                         "run it again with --raise" % named)
            if envelope and "budget_envelope" not in changes and "budget" in changes:
                changes["budget_envelope"] = str(max(stands, left) if stands else "")
                if not stands:
                    print("cleared the envelope of %s with the cut: the budget stays where this command puts it" % f"{envelope:,}")
            limits = state.setdefault("limits", {})
            freed = []
            if "budget" in changes:  # the user's figure, or none: the board allocates no more
                state.pop("auto_budget", None)
                for name, member in members.items():  # nor stops anyone at a share of a budget it no longer sets
                    member.pop("alloc", None)
            if envelope and not int(changes.get("budget_envelope", "1") or 0) and state.get("auto_budget") is True:
                # The envelope capped what the board allocates: with it gone the allocation would rise past it, by
                # nobody's word. The budget stays where it is saved, as it does once a member has started.
                state["auto_budget"] = "fixed"
            for k, v in changes.items():
                if v == "" or (k in ("budget", "budget_envelope", "member_budget") and not int(v)):  # zero is no budget
                    limits.pop(k, None)
                else:
                    limits[k] = v
            if "budget" in changes or "member_budget" in changes:
                for name, member in members.items():
                    # A pause for a budget that is gone lifts with it: there is none left for `resume NAME` to raise, and a
                    # member left paused for it is a run nothing goes on with (seen in the pr62 sweep).
                    if (name != COORDINATOR and member.get("paused", "").startswith("token budget of ") and not is_held(member)
                            and not member_budget(state, member)):
                        del member["paused"]
                        freed.append(name)
            rose_from = raise_to_envelope(state)
            budget, total = budget_usage(state)
            if budget and total >= budget:
                if not state.get("paused"):  # as `account` does when a turn crosses it
                    state["paused"], state["paused_by"] = spent(budget), "budget"
                    print("paused: %s%s (%d used). Ask the user for a higher budget; once they name a figure, run limit --raise "
                          "budget=<tokens>, then resume" % (state["paused"], envelope_note(state), total))
                elif budget_pause(state):
                    state["paused"], state["paused_by"] = spent(budget), "budget"
            if "member_budget" in changes:
                pause_over_budget(state, members)
            if policy:
                updated = {**(state.get("policy") if isinstance(state.get("policy"), dict) else {})}
                for k, v in policy:
                    if v is None:
                        updated.pop(k, None)
                    else:
                        updated[k] = v
                state["policy"] = updated
            if freed:
                print("lifted the token budget pause of %s: no token budget stops it now"
                      % " and ".join("@" + name for name in freed))
                # The resume of a paused run tells them. In one that goes on nothing else would: `resume NAME` finds no pause.
                halted = [] if state.get("paused") or state.get("closed") else [name for name in stopped_mid_work() if name in freed]
                if halted:
                    posts.append(post_message(COORDINATOR, "%s Your pause is lifted. Go on from where it stopped you."
                                              % " ".join("@" + name for name in halted), halted, save_roster=True))
            save(d, state)
            if rose_from:
                event(d, "budget-auto", budget=budget, was=rose_from, used=total)
                print("the budget of %s was spent, so it rose to the envelope of %s%s" % (
                    f"{rose_from:,}", f"{budget:,}", ". Run resume to lift its pause" if budget_pause(state) and total < budget else ""))
            print("limits: " + (" ".join("%s=%s" % kv for kv in state["limits"].items()) or "none"))
            if policy:
                print("policy: " + ", ".join("%s=%s" % (k, "off" if v is None else v) for k, v in policy))
                held_pass = table_of(d) or {}
                # A pass given before the key was turned on is held by it from now (`verify.is_guarded`): said here, once.
                if passed_candidate(d, posts, held_pass) and not passed_candidate(d, posts, held_pass, policy_of(state)):
                    print("Candidate %s's pass left a test unconfirmed, so it is not accepted under require_guarded=on: @%s confirms "
                          "each and passes it again with unguarded [], or run limit require_guarded=off"
                          % (held_pass["candidate"], held_pass["verified_by"]))
                import verify  # late: verify.py imports this module
                if passed_candidate(d, posts, held_pass) and (owed := verify.owed_passes(members, posts, held_pass, policy_of(state))):
                    print("Candidate %s is not accepted yet: %s. Ask for it with a post, or run limit each_verifier=off"
                          % (held_pass["candidate"], verify.owed_note(owed)))
            if changes and led_by_agent(state) and members[COORDINATOR].get("id"):
                print("The coordinator is told of the limits with its next wake: post nothing about them.")
            for error in limit_errors(state):
                print("over limit: " + error)

        elif cmd == "plan":
            team = team_of(members)
            print("Team plan: %s" % state["title"])
            print("  %-16s %-13s %-8s %-7s %-18s %s" % ("member", "type", "model", "effort", "waits for", "owns"))
            for name, member in team.items():
                print("  %-16s %-13s %-8s %-7s %-18s %s" % ("@" + name, kind_of(member), family(model_of(member)), effort_of(member),
                                                           ",".join(dependencies(member)) or "-", member.get("owns") or member.get("paths") or "-"))
            models = Counter(family(model_of(member)) for member in team.values())
            print("  %d members: %s" % (len(team), ", ".join("%d %s" % (count, model) for model, count in models.most_common())))
            if state.get("limits"):
                print("  limits: " + " ".join("%s=%s" % kv for kv in state["limits"].items()))
            for error in limit_errors(state):
                print("  over limit: " + error)
            if state.get("auto_budget") and team:
                _, coordinator, reserve = allocation(state)
                frozen = state["auto_budget"] != True or any(m.get("id") for m in team.values())
                # Once fixed, the coordinator's share and the reserve are whatever the members' shares leave of it.
                print("  budget: %s tokens, %s%s: %s%s" % (
                    f"{budget:,}", "the user's envelope" if budget == budget_envelope(state) else "allocated from this team",
                    " and fixed since the first member started" if frozen else "",
                    ", ".join("@%s %s" % (n, f"{team[n].get('alloc', 0):,}") for n in team if "alloc" in team[n]),
                    "" if frozen else ", coordinator %s, reserve %s" % (f"{coordinator:,}", f"{reserve:,}")))
                if not frozen:
                    print("  note: a piece is sized m unless told: member <name> size=s for one file or question, size=l for a "
                          "piece across sub-systems. Only the user changes the total: limit --raise budget=<tokens>")
            if budget_bound(state) > budget:
                print("  envelope: a spent budget rises once to the user's %s tokens, and the run pauses there" % f"{budget_envelope(state):,}")
            if budget and team:
                # The budget stands, whoever set it, so the plan is what has to fit it: said before anyone starts, not
                # at the pause. An allocated one is short too when the team is estimated past what the board allocates.
                shares, estimate, bound = allocation(state)[0], team_estimate(state), budget_bound(state)
                if estimate > bound:
                    costly = sorted(shares, key=shares.get, reverse=True)[:3]
                    print("  over budget: this team is estimated at %s tokens, the %s is %s. Before anyone starts, merge or "
                          "drop pieces, shrink one with size=s, lower an effort, or ask the user about the budget. Costliest: %s"
                          % (f"{estimate:,}", "envelope" if bound > budget else "budget", f"{bound:,}", ", ".join("@%s %s" % (n, f"{shares[n]:,}") for n in costly)))
            if not budget:
                print("  note: no token budget is set. `limit budget=<tokens>` pauses the run when it is spent")
            if len(team) > 1:
                print("  note: a post to @all wakes all %d members for a turn each. Mention a name or a group when fewer need it" % len(team))
            # Seen 2026-12-22: with no plan recorded the coordinator prepared three candidates by hand, a turn of 90k
            # to 140k tokens each, for a step the board's own state decides.
            if (any(m.get("role") == "verifier" for m in team.values()) and planned(d) is None and not table_of(d)
                    and not any(m.get("id") for m in team.values())):
                print("  note: no check plan is recorded, so each READY that completes the team will wake you to prepare its "
                      "candidate by hand. Record the checks now, before anyone starts: verify.py <run> <project> prepare "
                      "<shared|isolated> --when-ready --quick-check '<cmd>' --check=<class>:'<cmd>' --final-check=<class>:'<cmd>' "
                      "(the last one run once, on the candidate that passed). The board then "
                      "prepares each candidate, runs its checks and hands it to the verifier with no turn of yours")
            for ms in (state.get("milestones") if isinstance(state.get("milestones"), list) else ()):
                if not isinstance(ms, dict):
                    continue
                ms_b = ms.get("budget")
                if ms.get("stage") == "accepted":
                    ms_u = ms.get("spent", 0)
                elif ms.get("stage") == "started":
                    ms_u = total - (ms.get("spent_at_start") or 0)
                else:
                    ms_u = 0
                b_txt = (" budget %d, used %d" % (ms_b, ms_u)) if ms_b else ""
                a_txt = (" accept %s" % ms["accept"]) if ms.get("accept") else ""
                print("  milestone %s %s%s%s" % (ms["name"], ms["stage"], b_txt, a_txt))

        elif cmd == "milestone":
            if args[0] == "--next":
                ctx_val = next_milestone_context(state, args[1:])
                boundary = state.get("milestone_boundary")
                if not isinstance(boundary, dict) or not boundary.get("next"):
                    sys.exit("no milestone boundary is pending")
                nxt_name = boundary["next"]
                milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else []
                nxt = next((m for m in milestones if isinstance(m, dict) and m.get("name") == nxt_name), None)
                if nxt is None:
                    sys.exit("next milestone %s not found" % nxt_name)
                nxt["stage"] = "started"
                nxt["base"] = boundary.get("landed") or state.get("start")
                nxt["spent_at_start"] = total
                rec_rel = boundary.get("record")
                state.pop("milestone_boundary", None)
                if state.get("paused_by") == "milestone-boundary":
                    state.pop("paused", None)
                    state.pop("paused_by", None)
                seq_next = len(posts) + 1
                event(d, "milestone", name=nxt_name, stage="started", context=ctx_val,
                      base=nxt["base"], budget=nxt.get("budget"), seq=seq_next)
                # The transition is saved with its start post below, as land_milestone does: a stop between the two
                # left the next milestone started, no boundary to retry from and no post.
                unstarted = [n for n, m in members.items()
                             if n != COORDINATOR and not m.get("killed") and m.get("milestone") == nxt_name and not m.get("id")]
                m_list_str = " ".join("@" + n for n in unstarted) or "none"
                by_hooks = [n for n in unstarted if hooks_start(state, n)]
                starts = "Start its members: %s." % (" ".join("@" + n for n in unstarted if n not in by_hooks) or "none")
                if by_hooks:
                    starts += " The hooks start %s once briefed (auto_spawn=on)." % " ".join("@" + n for n in by_hooks)
                rec_part = (" Handover record: %s." % rec_rel) if rec_rel else ""
                post = {
                    "seq": seq_next,
                    "agent": COORDINATOR,
                    "text": "MILESTONE %s started (%s). %s%s" % (nxt_name, nxt.get("scope", ""), starts, rec_part),
                    "time": time.strftime(STAMP),
                    "to": [COORDINATOR],
                    "ask": False,
                    "milestone": {"name": nxt_name, "stage": "started", "record": rec_rel},
                }
                state["pending_post"] = post
                save(d, state)
                append_post(d, post)
                del state["pending_post"]
                save(d, state)
                print("milestone %s started: %s have no agent yet" % (nxt_name, m_list_str))
            else:
                if not state.get("start"):
                    sys.exit("milestones need a Git project with a commit: each boundary is a commit")
                ms_name = args[0]
                if not NAME.fullmatch(ms_name):
                    sys.exit("invalid milestone name: %s" % ms_name)
                raising = "--raise" in args[1:]
                given = assignments([a for a in args[1:] if a != "--raise"], {"scope", "budget", "accept"})
                milestones = state.setdefault("milestones", [])
                existing = next((m for m in milestones if isinstance(m, dict) and m.get("name") == ms_name), None)
                if existing is not None and existing.get("stage") == "accepted":
                    sys.exit("milestone %s was accepted; its record no longer changes" % ms_name)
                if existing is None and not (given.get("scope") or "").strip():
                    sys.exit("scope= is required when creating a milestone")
                if "scope" in given:
                    sc = plain(given["scope"], "scope", 500)
                    if not sc or "\n" in sc:
                        sys.exit("scope= must be a nonempty single line of at most 500 characters")
                else:
                    sc = existing["scope"]
                if "budget" in given:
                    b_raw = given["budget"]
                    if re.fullmatch(r"\d{0,15}", b_raw, re.ASCII):
                        new_budget = int(b_raw or 0) or None
                    else:
                        sys.exit("budget= takes a non-negative integer token count (0 or empty clears it)")
                else:
                    new_budget = existing.get("budget") if existing else None
                if "accept" in given:
                    a_raw = given["accept"]
                    if a_raw == "":
                        new_accept = None
                    elif a_raw in ACCEPT_ORDER:
                        pol_accept = policy_of(state)["accept"]
                        if ACCEPT_ORDER[a_raw] > ACCEPT_ORDER.get(pol_accept, 1):
                            sys.exit("a milestone's accept= may ask for more approval than the run's policy (%s), never less" % pol_accept)
                        new_accept = a_raw
                    else:
                        sys.exit("accept= takes user, coordinator, preapproved, or empty")
                else:
                    new_accept = existing.get("accept") if existing else None
                if existing is not None and existing.get("stage") == "started":
                    cur_b = existing.get("budget")
                    used_ms = total - (existing.get("spent_at_start") or 0)
                    if not raising and cur_b is not None and (new_budget is None or new_budget > cur_b):
                        sys.exit("raising milestone %s's budget requires --raise (only with the user's figure)" % ms_name)
                    if new_budget is not None and 0 < new_budget <= used_ms:
                        sys.exit("milestone %s has used %d tokens, so budget=%d would pause it at once" % (ms_name, used_ms, new_budget))
                if existing is None:
                    # Started at once when none runs or waits: also after the last one landed, or it would stay planned.
                    is_first = not state.get("milestone_boundary") and not any(
                        isinstance(m, dict) and m.get("stage") in ("started", "planned") for m in milestones)
                    entry = {"name": ms_name, "scope": sc, "stage": "started" if is_first else "planned"}
                    if new_budget is not None:
                        entry["budget"] = new_budget
                    if new_accept is not None:
                        entry["accept"] = new_accept
                    if is_first:
                        entry["base"] = state["start"]
                        entry["spent_at_start"] = total
                        for m_n, m_e in members.items():
                            if m_n != COORDINATOR and not m_e.get("killed") and m_e.get("role", "worker") != "verifier" and not m_e.get("milestone"):
                                m_e["milestone"] = ms_name
                        event(d, "milestone", name=ms_name, stage="started", context=None,
                              base=entry["base"], budget=new_budget, seq=None)
                    milestones.append(entry)
                else:
                    existing["scope"] = sc
                    if new_budget is None:
                        existing.pop("budget", None)
                    else:
                        existing["budget"] = new_budget
                    if new_accept is None:
                        existing.pop("accept", None)
                    else:
                        existing["accept"] = new_accept
                save(d, state)
                if budget:
                    total_ms_b, bound = sum(m.get("budget") or 0 for m in milestones if isinstance(m, dict)), budget_bound(state)
                    if total_ms_b > bound:
                        print("note: sum of milestone budgets (%d) exceeds run %s (%d)"
                              % (total_ms_b, "envelope" if bound > budget else "budget", bound))
                for ms in milestones:
                    ms_b = ms.get("budget")
                    if ms.get("stage") == "accepted":
                        ms_u = ms.get("spent", 0)
                    elif ms.get("stage") == "started":
                        ms_u = total - (ms.get("spent_at_start") or 0)
                    else:
                        ms_u = 0
                    b_txt = (" budget %d, used %d" % (ms_b, ms_u)) if ms_b else ""
                    a_txt = (" accept %s" % ms["accept"]) if ms.get("accept") else ""
                    print("milestone %s %s%s%s" % (ms["name"], ms["stage"], b_txt, a_txt))

        elif cmd == "goals":
            if args:
                change_goals(state, args, len(posts))
                save(d, state)
            report = attention(state, posts, d)
            print("\n".join(filter(None, (goals_text(report["goals"]), checks_wait(state, posts, d, report)))))

        elif cmd == "attention":
            if args and args != ["--json"]:
                sys.exit("attention accepts only --json")
            report = attention(state, posts, d)
            if "--json" in args:  # the pane's: it also draws the routes
                print(json.dumps({**report, **journal_view(posts)}))
            else:
                print("\n".join(filter(None, (attention_text(report), checks_wait(state, posts, d, report)))))

        elif cmd == "retry":
            name = known(args[0])
            if name == COORDINATOR or members[name].get("killed"):
                sys.exit("only active team members can be retried")
            for key in ("wake_claim", "told", "last_nudged_seq"):
                members[name].pop(key, None)
            save(d, state)
            print("delivery to @%s will be tried again" % name)

        elif cmd == "handover":
            target = known(args[0])
            # An agent that coordinates leaves its successor a record whatever the key says, which is about the members'.
            is_role = target == COORDINATOR and led_by_agent(state) and bool(members[COORDINATOR].get("id"))
            if policy_of(state)["handover"] != "on" and not is_role:
                sys.exit("handover records are off for this run: limit handover=on")
            if target == COORDINATOR and not is_role:
                sys.exit("handover takes a member name, not coordinator")
            lock.release()
            raw_in = sys.stdin.read().strip()
            state, posts = relocked()
            members = state["members"]
            if state.get("closed"):
                sys.exit(RUN_CLOSED)
            if target not in members:
                sys.exit("unknown member @%s" % target)
            if policy_of(state)["handover"] != "on" and not is_role:
                sys.exit("handover records are off for this run: limit handover=on")
            if raw_in:
                try:
                    payload = json.loads(raw_in)
                except ValueError:
                    sys.exit(HANDOVER_USAGE)
                if not isinstance(payload, dict) or set(payload) - {"dead_ends"}:
                    sys.exit(HANDOVER_USAGE)
                if "dead_ends" in payload:
                    raw_de = payload["dead_ends"]
                    if not isinstance(raw_de, list) or not all(isinstance(entry, str) for entry in raw_de):
                        sys.exit(HANDOVER_USAGE)
                    cleaned = [entry.strip() for entry in raw_de if entry.strip()]
                    if len(cleaned) > 3:
                        sys.exit("at most three dead ends; nothing was written")
                    members[target]["dead_ends"] = [
                        (entry[:279] + "…") if len(entry) > 280 else entry for entry in cleaned
                    ]
            meta = {}
            try:
                write_handover(d, state, posts, target, "restart" if is_role else "request", out=meta)
            except OSError as err:
                save(d, state)
                sys.exit("could not write the handover record: %s" % err)
            if is_role and members[COORDINATOR].get("handing"):
                members[COORDINATOR]["handing"] = FILED
            save(d, state)
            print(meta["path"])

        elif cmd == "replace":
            replace_member(d, state, posts, known(args[0]), args[1].lstrip("@").lower(), args[2:],
                           post_message=post_message, run_plan=dispatch_plan, tell_match=tell_match)

        elif cmd == "grant":
            name = known(args[0])
            member = members[name]
            if member.get("on_call") == "1":
                sys.exit("@%s is on call: its work landed, and it writes nothing. Give it the work first, with post --brief=%s --ask. "
                         "Nothing was granted" % (name, name))
            if member.get("killed") or not writes(member):
                sys.exit("@%s is not an active writer" % name)
            replies, rest = replies_in(args[1:], posts)
            given = assignments(rest, {"paths", "takeover"})
            if not given.get("paths", "").strip():
                sys.exit("grant takes NAME paths=P[,P]")
            if not claims(member):
                sys.exit("@%s claims no paths=, so it already has every unclaimed file: nothing to grant" % name)
            probe = {"role": member.get("role"), "paths": ""}
            try:
                validate_member(name, probe, {"paths": given["paths"]}, members)
            except ValueError as error:
                sys.exit(str(error))
            requested = claims(probe)
            if not requested:
                sys.exit("grant takes NAME paths=P[,P]")
            existing = claims(member)
            # A path the engine granted as one file is granted again as an ordinary claim, a folder's included.
            single = file_claims(member)
            added = [p for p in requested if not any(path_covers(c, p) and c not in single for c in existing)]
            if not added:
                sys.exit("@%s's paths= already cover %s: nothing to grant" % (name, ", ".join(requested)))
            for path in added:
                fault = grant_fault(os.path.dirname(os.path.dirname(os.path.abspath(d))), path, {}, allow_protected=True)
                if fault:
                    sys.exit("%s cannot be granted: it %s. Nothing was granted" % (path, GRANT_FAULTS[fault]))
            probe["paths"] = ",".join(dict.fromkeys([*existing, *added]))
            probe["files"] = ",".join(p for p in single if p not in added)
            clash = claimed_twice(name, probe, members)
            if clash:
                sys.exit("@%s and @%s both claim %s. Only one writer may claim a path; give it to one of them"
                         % (name, clash[0], clash[1]))
            if refusal := scope_refusal(project_of(d), state, name, dict(member, paths=probe["paths"]), existing):
                sys.exit(refusal + ". Nothing was granted")
            over = given.get("takeover", "").strip()
            refusal, notice = cold_takeover(d, state, posts, name, added, over)
            if refusal:
                sys.exit(refusal + ". Nothing was granted")
            member["paths"] = probe["paths"]
            member["files"] = probe["files"]
            if not member["files"]:
                del member["files"]
            validate_member(name, member, {"paths": member["paths"]}, members)
            post_message(COORDINATOR, "@%s granted paths=%s; your paths= are now %s"
                         % (name, ",".join(added), member["paths"]), [name],
                         save_roster=True, kind="grant", **({"re": replies} if replies else {}))
            event(d, "grant", member=name, paths=added, by=COORDINATOR, re=replies or None)
            print("granted @%s paths=%s" % (name, ",".join(added)))
            record_takeover(d, state, name, added, over)
            if notice:
                print(notice)

        elif cmd == "approve":
            what = args[0]
            if what not in ("accept", "close"):
                sys.exit("approve takes accept or close")
            if what == "accept":
                eff_accept = accept_policy(state)
                if eff_accept != "user":
                    sys.exit("accept is not the user's under this run's policy (accept=%s): nothing to approve" % eff_accept)
                cand = ready_to_accept(d, posts, policy=policy_of(state), members=members)
                if cand is None:
                    waits = passed_candidate(d, posts, policy=policy_of(state), members=members)
                    sys.exit("candidate %s passed, but its final checks have not: nothing to approve yet" % waits if waits else
                             "no candidate is ready to accept")
                if len(args) > 1 and args[1] != cand:  # the user approved the candidate shown, not one that replaced it
                    sys.exit("candidate %s is ready to accept, not %s: review %s, then approve again" % (cand, args[1], cand))
                state.setdefault("approved", {})["accept"] = cand
                save(d, state)
                event(d, "transition", what="approved", key="accept", candidate=cand)
                print("approved accept %s" % cand)
                last = posts[-1]["seq"] if posts else 0
                land(cand, by="user")
                # Told by the table, not by land's answer: a policy close refused after the landing answers False too.
                landed = table_of(d) or {}
                if landed.get("candidate") == cand and landed.get("accepted") is True:
                    if landed.get("mode") == "shared":
                        print("accepted %s in the shared checkout: the coordinator's commit lands it" % cand)
                    else:
                        print("landed %s: commit %s" % (cand, (landed.get("commit") or "")[:12]))
                    if partly := coverage_note(posts, cand):
                        print(partly)
                else:
                    why = next((p["approval"].get("why") for p in posts if p["seq"] > last
                                and isinstance(p.get("approval"), dict) and p["approval"].get("what") == "accept"), None)
                    if why is None:
                        sys.exit("approved accept %s, but it did not land: the run was closed meanwhile" % cand)
                    sys.exit("approved accept %s, but it did not land: %s. The approval stays recorded and the coordinator "
                             "was told why: it accepts %s once that is resolved, or brings you a new candidate to approve"
                             % (cand, why.rstrip("."), cand))
            else:
                if len(args) > 1:
                    sys.exit("approve close takes no candidate")
                pol = policy_of(state)
                if pol["close"] != "user":
                    sys.exit("close is not the user's under this run's policy (close=%s): nothing to approve" % pol["close"])
                state.setdefault("approved", {})["close"] = True
                save(d, state)
                event(d, "transition", what="approved", key="close")
                print("approved close")
                close_run(by="user")

        elif cmd in {"post", "verdict"}:
            question = {}
            needs = []
            recalled = []
            spent_note = ""
            if cmd == "post":  # the flags go anywhere among the arguments
                ask, replies, args = question_flags(cmd, args, posts)
                handback = "--handback" in args  # a member's closing report, posted by it or by the hooks for it
                brief_flags = [arg[len(BRIEF_FLAG):] for arg in args if arg.startswith(BRIEF_FLAG)]
                needs_flags = [arg[len(NEEDS_FLAG):] for arg in args if arg.startswith(NEEDS_FLAG)]
                if "--brief" in args:  # with no `=`, its member would be read as the text
                    sys.exit("--brief takes the member as --brief=NAME. Nothing was posted")
                if "--needs" in args:
                    sys.exit("--needs takes paths as --needs=P[,P]. Nothing was posted")
                if needs_flags:
                    if not ask:
                        sys.exit("--needs requires --ask. Nothing was posted")
                    for raw_needs in needs_flags:
                        if any(c in raw_needs for c in ("\n", "\r", "\0", "\\")):
                            sys.exit("--needs cannot contain control characters or backslashes. Nothing was posted")
                        for item in raw_needs.split(","):
                            tok = item.strip()
                            if tok and tok not in needs:
                                needs.append(tok)
                    if not needs:
                        sys.exit("--needs requires at least one path. Nothing was posted")
                slices = [arg[len(SLICE_FLAG):] for arg in args if arg.startswith(SLICE_FLAG)]
                if slices and not brief_flags:
                    sys.exit("--slice goes with --brief: it says what the briefed member reads. Nothing was posted")
                if "--slice" in args:
                    sys.exit(SLICE_USAGE + ". Nothing was posted")
                args = [arg for arg in args if arg != "--handback" and not arg.startswith((BRIEF_FLAG, NEEDS_FLAG, SLICE_FLAG))]
                question = {"ask": ask, **({"re": replies} if replies else {}), **({"handback": True} if handback else {}),
                            **({"needs": needs} if needs else {})}
                if not args:
                    sys.exit("post takes the sender's name")
            else:  # a verdict answers posts it names, and never asks: `ask` stays False
                if any(arg.startswith("--needs") for arg in args):
                    sys.exit("--needs is only for post. Nothing was posted")
                replies, args = replies_in(args, posts)
                question = {"re": replies} if replies else {}
                if len(args) != 1:
                    sys.exit("verdict takes the verifier's name, and --re=N[,N] for the posts it answers; it asks nothing, "
                             "and the verdict itself is a JSON object on stdin. Nothing was posted")
            if cmd == "post" and args and leads(state, args[0]):
                # The leader writes to the coordinator alone, whatever names its text holds: the team is the coordinator's.
                if needs or handback or slices or brief_flags not in ([], [COORDINATOR]):
                    sys.exit("the leader's post takes --ask or --no-ask, --re and --brief=coordinator. Nothing was posted")
                text = " ".join(args[1:]).strip()
                if not text:
                    lock.release()
                    text = sys.stdin.read().strip()
                    state, posts = relocked()
                    members = state["members"]
                if state.get("closed"):
                    sys.exit(RUN_CLOSED)
                if not text:
                    sys.exit("empty post")
                if brief_flags:
                    question["brief"] = COORDINATOR
                post_message(LEAD, text, [COORDINATOR], told=False, **question)
                return
            sender = known(args[0])

            def cut_short():
                """The number of SENDER's post a load recovered, until it types again, or None. A verdict among them may
                have retired its author since: typed again it is acknowledged all the same, and nothing else is taken."""
                saved = state.get("recovered_post")
                at = saved.get("seq") if isinstance(saved, dict) else None
                return at if type(at) is int and 1 <= at <= len(posts) and posts[at - 1]["agent"] == sender else None

            if members[sender].get("killed") and cut_short() is None:
                sys.exit(f"@{sender} has been retired")
            if needs and (sender == COORDINATOR or not writes(members[sender])):
                sys.exit("--needs is only for active writers. Nothing was posted")
            if cmd == "verdict" and members[sender].get("role") != "verifier":
                sys.exit("only a verifier gives a verdict")
            text = " ".join(args[1:]).strip()
            if not text:
                sender_id = members[sender].get("id")
                lock.release()
                text = sys.stdin.read().strip()
                if not text:
                    sys.exit("a verdict is a JSON object on stdin" if cmd == "verdict" else "empty post")
                state, posts = relocked()
                members = state["members"]
                if state.get("closed"):
                    sys.exit(RUN_CLOSED)
                if sender not in members or (members[sender].get("killed") and cut_short() is None):
                    sys.exit(f"@{sender} has been retired")
                if sender != COORDINATOR and members[sender].get("id") != sender_id:
                    sys.exit(f"@{sender}'s agent changed while reading stdin. Nothing was posted")
                if needs and not writes(members[sender]):  # made read-only meanwhile
                    sys.exit("--needs is only for active writers. Nothing was posted")
            if cmd == "post" and brief_flags:
                question["brief"] = brief_target(sender, brief_flags, members)
                recalled = [name for name in question["brief"].split(",") if members[name].get("on_call") == "1"]
                if recalled and not question["ask"]:  # its landed READY would count for the new work until it reports
                    sys.exit("@%s is on call, its last work landed: a brief that gives it more takes --ask. Nothing was posted"
                             % " and @".join(recalled))
                for name in recalled:
                    if refusal := back_to_work(state, name):
                        sys.exit(refusal + ". Nothing was posted")
            # The command as typed, before a verdict's defects are numbered: the same one typed again after it was cut
            # short is the post a load has since recovered, and adds no second one.
            submitted = hashlib.sha256(json.dumps([sender, text]).encode()).hexdigest()
            given = None
            if cmd == "verdict":
                try:
                    given = verdict_fields(text, policy_of(state)["fresh_verifier"] == "on")
                except ValueError as error:
                    sys.exit("%s. Nothing was posted" % error)
                if members[sender].get("role") != "verifier":
                    sys.exit("only a verifier gives a verdict")
                for name in given["rejects"]:  # named by the verifier, so an investigator's work is rejectable too
                    entry = members.get(name)
                    if not entry or entry.get("role") != "worker" or entry.get("consult") == "1":
                        sys.exit("@%s is no worker whose work a verdict rejects. Nothing was posted" % name)
            # Kept until its sender types again, however many posts others add meanwhile: by its saved number, not by
            # being the newest. Typed again it is acknowledged, once; anything else from that sender ends the wait.
            at = cut_short()
            if at is not None:
                recovered = state.pop("recovered_post")
                # Saved here, not only on the path below: a plain post never saves the roster, and a record left in it
                # outlives the post that ended the wait. Typed again later, the same words are then taken for the
                # recovered post and print its number while nothing is posted.
                save(d, state)
                if recovered.get("from") == submitted:
                    print("posted #%d -> %s" % (at, " ".join("@" + t for t in posts[at - 1]["to"]) or "nobody"))
                    return
                if members[sender].get("killed"):
                    sys.exit(f"@{sender} has been retired")
            # A report typed as a post records no readiness: verification would wait for it forever.
            if given:
                word = OUTCOMES[given["outcome"]]
            else:
                protocol = REPORT_WORD.match(text)
                word = protocol[1] if protocol else ""
            if not given and members[sender].get("role") == "verifier" and word in OUTCOMES.values():
                sys.exit("%s is a verdict, and a verdict is the verdict action: outcome pass, fail or blocked, with its "
                         "candidate, the workers it rejects, its findings and its rulings. Nothing was posted" % word)
            if not given and members[sender].get("role") == "verifier" and rulings_in(text):
                sys.exit("a ruling on a finding is a verdict's rulings field, such as {\"F1\": \"resolved\"}: in a post it "
                         "closes nothing. Nothing was posted")
            if sender != COORDINATOR and (word in {"READY", "REVISE"} or (word == "FINDING" and kind_of(members[sender]) == "investigator")):
                if members[sender].get("role") != "worker":
                    sys.exit("%s is a worker's report and records nothing from a verifier, whose verdict is VERIFIED, "
                             "NOT PASSED or NOT VERIFIED. Start the post with another word" % word)
                field = " --uncovered='[]'" if owes_uncovered(sender, members) else ""
                how = "ready %s%s (report on stdin)" % (sender, field) if word in {"READY", "FINDING"} else "revise %s <reason>" % sender
                if word == "FINDING":  # seen 2026-12-25: eight interim findings of three investigators refused, each sent again
                    sys.exit("a post that opens with FINDING reads as your final report, and a post records none. Nothing was "
                             "posted. An interim finding: post it again opening with its id, such as F1. The final report: board.py DIR %s" % how)
                sys.exit("this is a plain post, so it records no readiness. Use: board.py DIR %s" % how)
            # A pass counts only for the candidate verify.py tested and recorded as this verifier's pass.
            if word == "VERIFIED" and not given:
                sys.exit("only a verifier's verdict action can pass a candidate")
            passed = word == "VERIFIED" and verified_pass(d, sender, given["candidate"])
            if word == "VERIFIED" and not passed:
                sys.exit("a pass names the candidate `verify.py test` passed for you. Wait for the candidate; report anything "
                         "else as blocked or as a note. A pass a later fail or blocked verdict withdrew is restored only by "
                         "running the test again, or, for detached checks, by posting the pass again.")
            if passed and (unsaid := [field for field in COVERAGE if given[field] is None]) and (tests := changed_tests(d, state, passed)):
                # Seen live: a pass whose note said "test diff only skimmed" was accepted as any other, and the tests were
                # the evidence. Three of its five fixes had a test that never reached them. The fields say it where the
                # acceptor and the closeout read it.
                sys.exit("candidate %s changes test files (%s), so its pass also gives %s. Nothing was posted" % (
                    passed["candidate"], ", ".join(tests[:3]) + (" and %d more" % (len(tests) - 3) if len(tests) > 3 else ""),
                    "; and ".join("%s, %s" % (field, COVERAGE[field][0]) for field in unsaid)))
            if passed and not passed.get("partial") and given["unguarded"] != [] and policy_of(state)["require_guarded"] == "on":
                event(d, "transition", what="pass-refused", candidate=passed["candidate"], verifier=sender)  # `stats` counts it
                sys.exit("this run takes a pass only with every new test confirmed (require_guarded=on), and this one %s. Confirm "
                         "that each fix's new test reaches the changed code and pass with unguarded [], or give a fail or "
                         "blocked verdict. Nothing was posted" % (
                             "gives no unguarded" if given["unguarded"] is None else "leaves %d unguarded" % len(given["unguarded"])))
            if given:
                text = verdict_text(given, given["candidate"], passed and (passed.get("commit") or passed.get("digest")) or "")
            recipients = [name for name in targets(text, members, sender=sender) if name != sender]
            briefs = [n for n in question.get("brief", "").split(",") if n]  # a verdict's has neither `ask` nor `brief`
            # A brief reaches the members it is for, and only them: a member its prose names has nothing briefed to it
            # and was woken for it (seen in #24 and #25: @fix-swift twice, 54k tokens, named only in the text).
            recipients = briefs or recipients
            if briefs and not slices and not MENTION.sub("", text).strip():
                sys.exit("the brief to %s says nothing but whom it is for: it would start an agent with no work. Write the task in it. "
                         "Nothing was posted" % " and ".join("@" + name for name in briefs))
            if cmd == "post" and led_by_agent(state) and LEAD in mentions(text):
                recipients = [*recipients, LEAD]
            if sender == COORDINATOR and not given and not recipients:
                # Seen 2026-12-10: after the last milestone landed its team was retired, and the follow-up posted to it
                # went to nobody with exit 0. By the mentions the post is addressed with, as `targets` reads them.
                gone = sorted(n for n in targets(text, members, include_killed=True, sender=sender)
                              if n != sender and members[n].get("killed"))
                if gone:
                    sys.exit("%s retired (%s), so this post would reach nobody. For more work on that piece %s, then "
                             "post to it; to only note something, write the name without @. Nothing was posted"
                             % (" and ".join("@" + n for n in gone) + (" is" if len(gone) == 1 else " are"),
                                "; ".join(sorted({members[n].get("why") or "removed" for n in gone})),
                                put_in_place(gone, state)))
            if briefs and (order := shell_order(text)):
                # Refused, the brief is corrected in the same step. Seen live: three investigators told to read
                # `git diff` rebuilt it by comparing two copies of a 5,000-line file.
                # The members the brief is for: one the text only refers to runs nothing.
                without = [name for name in briefs if kind_of(members[name]) in READ_ONLY]
                if without:
                    sys.exit("%s no shell (%s read and search only), so the brief cannot have %s run `%s`. For a branch's diff, "
                             "name the base: the member's own board action, diff with base, writes it to a file it can read. Else run it yourself, "
                             "writing its output outside the project (under $TMPDIR), and name the file it is in; or give that "
                             "step to a member with a shell. Nothing was posted"
                             % (" and ".join("@" + name for name in without) + (" has" if len(without) == 1 else " have"),
                                ", ".join(sorted({kind_of(members[name]) + "s" for name in without})),
                                "it" if len(without) == 1 else "them", next(part for part in order.groups() if part).strip()))
            if cmd == "post" and slices:  # past every refusal of the brief itself, so none leaves a file nobody reads
                try:
                    cut = [write_slice(d, flag) for flag in slices]
                except (OSError, ValueError) as error:
                    sys.exit("%s. Nothing was posted" % error)
                text = "\n".join([text, *(line for _, line in cut)])
                for name in briefs:  # the hooks refuse these members a Read of the whole document
                    members[name]["sliced"] = list(dict.fromkeys([*members[name].get("sliced", []), *(document for document, _ in cut)]))
            # A question to a member that can answer nothing more would stay open for good: its asker gets the member that
            # has the piece now, and the record. One named in the text alone counts too, as a retired member is no recipient.
            if cmd == "post" and sender != COORDINATOR and question["ask"] and not needs:
                # A retired one counts by its own name, or when the mentions reach nobody else: @all asks the living.
                asked = {*recipients, *(mentions(text) & members.keys() if recipients else
                                        targets(text, members, include_killed=True, sender=sender))} - {sender, COORDINATOR}
                departed = [name for name in members if name in asked and (
                    members[name].get("killed") or members[name].get("role") == "worker" and is_spent(state, posts, name))]
                recipients = [name for name in recipients if name not in departed]
                records = "; ".join("@%s: %s" % (name, record_of(d, state, posts, name)) for name in departed)
                if departed:
                    heirs = sorted({heir for heir in (successor(name, members) for name in departed)
                                    if heir not in (*departed, sender) and not is_spent(state, posts, heir)})
                    gone = " and ".join("@%s %s" % (name, "is retired" if members[name].get("killed") else "has its context spent") for name in departed)
                    if not recipients:
                        sys.exit("%s, so this question would reach nobody. Ask %s. %s. Nothing was posted"
                                 % (gone, " or ".join("@" + name for name in heirs) or "@coordinator", records))
                    spent_note = "%s and will not answer. %s" % (gone, records)
            # Two members that only ask each other get no further by a next question: the coordinator settles it.
            settles = []
            if cmd == "post" and sender != COORDINATOR and question["ask"]:
                for name, seqs in [(name, circling(d, posts, sender, name)) for name in recipients if name != COORDINATOR]:
                    if seqs:
                        settles.append(sorted((sender, name)))
                        recipients = [one for one in recipients if one != name]
                        recipients += [COORDINATOR] if COORDINATOR not in recipients else []
                        text += "\n\nSent to the coordinator to settle: %s and %s asked each other in %s, with no READY or edit between." % (
                            sender, name, ", ".join("#%d" % seq for seq in seqs))
                        print("note: this question went to @coordinator, not @%s: you two asked each other %d times with no READY or edit between"
                              % (name, len(seqs)))
            if cmd == "post":
                recipients += [name for name in askers(sender, replies, members, posts) if name not in recipients]
            # Once for the paths it has: a later brief to the same member repeats it only when they changed.
            listed = ""
            briefed_one = members[briefs[0]] if cmd == "post" and len(briefs) == 1 else {}
            mapped = "%s %s" % (briefed_one["paths"], briefed_one["lines"]) if briefed_one.get("lines") else briefed_one.get("paths")
            if briefed_one.get("mapped") != mapped:
                listed = range_said(briefed_one) or file_map(project_of(d), claims(briefed_one))
                if listed:
                    text += "\n" + listed + ("\n" + LEAN_TESTS if writes(briefed_one) else "")
                    briefed_one["mapped"] = mapped
            # A verifier is told of nobody to ask about the work it judges, so a brief it shares carries no rows either.
            told_to = [] if any(members[name].get("role") == "verifier" for name in briefs) else [name for name in briefs if name != COORDINATOR]
            if cmd == "post" and told_to:
                marks, lines = team_lines(d, state, posts, told_to)
                if lines:
                    text += "\n" + lines
                    listed = listed or lines  # the roster is saved with the post
                    for name in told_to:
                        members[name]["owners_told"] = marks
            stuck, verdict = "", {}
            if given:  # read by the board from these fields alone; the text is written from them
                verdict = {"outcome": given["outcome"], **{field: given[field] for field in COVERAGE if given[field] is not None}, "rulings": {name: ruling for name, (ruling, _) in given["ruled"].items()}}
                if passed:
                    verdict.update(candidate=passed["candidate"], digest=passed.get("commit") or passed.get("digest"))
                    if passed.get("mode"):  # how it lands, read by the wake rules: an isolated acceptance needs no turn
                        verdict["mode"] = passed["mode"]
            if passed and passed.get("partial"):  # a pass of some workers' pieces, never the run's
                verdict.update(partial=True, members=passed.get("members", []))
            if word == NOT_PASSED and given:
                verdict["rejects"] = list(given["rejects"])
            elif given and members[sender].get("ceiling"):
                verdict["reason"] = "ceiling"  # its pass ended at the context stop: `heavy` wakes it no more
            answer = why = current = kept_of = None
            should_void = False
            if word in {NOT_PASSED, "NOT VERIFIED"} and given:
                answer, held, why, current, sure = answered(d, sender, given["candidate"], members, posts)
                # One the candidate on the table keeps its pass from holds the same code, documents apart: the verdict is
                # of that one too, and answers it. Recorded under the older id it would take back a pass this one lands on.
                if current is not None and answer in kept_from(table_of(d), posts):
                    kept_of, answer = answer, current
                if answer:  # the candidate a verdict answers, so `resume` knows whose review is finished
                    verdict["candidate"] = answer
                if answer and current is None:
                    if "rejects" in verdict:  # about a candidate the accepted one replaced: it rejects no standing report
                        verdict["rejects"] = []
                elif answer == current:
                    should_void = True
                elif held is not None and "rejects" in verdict:
                    # A verdict on a candidate since replaced withdraws the reports it held that still stand. A worker's
                    # newer report it withdraws only when the verifier has read it and nothing ties the verdict to the
                    # old candidate but the request it read last: a piece's NOT PASSED answers the READY reviewed.
                    latest, seen = latest_reports(posts), members[sender].get("last_read_seq", 0)

                    def answers(name):
                        standing = latest.get(name, {}).get("seq")
                        was = held[name][0] if isinstance(held.get(name), list) and held[name] else None
                        return standing is not None and (standing == was or (not sure and standing <= seen))

                    verdict["rejects"] = [name for name in verdict["rejects"] if answers(name)]
            spared, unmoved = [], []
            if given and (given["rejects"] or given["outcome"] == "pass"):
                # A worker the verdict only mentions, its own report standing, has nothing to act on: it reads the
                # post at its next wake. Seen live: "@core: both fixes pass" in a NOT PASSED for another worker woke
                # @core at 130k tokens to answer that no change was asked of it, and three passes that named their
                # workers woke four of them for 222k. One that waits for this member's answer to a question is told.
                # As the verdict leaves it: a worker that depends on a rejected one is no longer ready, and hears.
                asks = {asker for _, asker, asked in unanswered(members, posts) if asked == sender}
                after = [*posts, {"seq": len(posts) + 1, "agent": sender, "text": text, "to": recipients, **verdict}]
                standing = readiness(members, after)
                # A late fail may reject no report that stands: whoever it names as rejected still hears what was found.
                told = verdict.get("rejects") or given["rejects"]
                spared = [name for name in recipients if name not in told and name in standing and name not in asks
                          and members[name].get("role") == "worker" and members[name].get("consult") != "1"]
                recipients = [name for name in recipients if name not in spared]
            if verdict.get("rejects"):
                judged, earlier = judged_commits(d, answer, verdict["rejects"], members, posts), last_judged(state, after)
                try:
                    place_findings(d, given["raised"], {(earlier.get(name), judged.get(name)) for name in (
                        successor(one, members) for one in verdict["rejects"])})
                except ValueError as error:
                    sys.exit("%s. Nothing was posted" % error)
                if judged:  # what the next verdict's new findings are placed against
                    verdict["judged"] = judged
                if given["raised"] and all(entry.get("missed") for entry in given["raised"]) and "open" not in verdict["rulings"].values():
                    # Nothing its worker changed is wrong, and nothing else here is its to fix: whether the piece grows by
                    # what an earlier review missed is the coordinator's to say.
                    unmoved = [name for name in recipients if name in verdict["rejects"]]
                    recipients = [name for name in recipients if name not in unmoved]
                if any(entry.get("missed") for entry in given["raised"]) and COORDINATOR not in recipients:
                    recipients.append(COORDINATOR)
            # A rejected worker that is retired, or has neither an agent nor a post, acts on no verdict: whose the rework
            # is now is the coordinator's to say. Seen live: a fail of a successor retired unstarted went to nobody.
            if given and COORDINATOR not in recipients and any(
                    members[name].get("killed") or "id" not in members[name] and all(post["agent"] != name for post in posts)
                    for name in given["rejects"]):
                recipients.append(COORDINATOR)
            # The verifier's verdict on the candidate it was testing: a later verdict naming none no longer answers it.
            done = members[sender].get("tested") if members[sender].get("role") == "verifier" else None
            done = bool(done) and done in (answer, passed and passed.get("candidate"))
            if done:
                del members[sender]["tested"]
            new = []
            if given:
                standing = ledger(state, posts)
                unknown = sorted(set(given["ruled"]) - set(standing), key=lambda name: int(name[1:]))
                if unknown:
                    sys.exit("%s is no finding of this run since the last accepted candidate. Nothing was posted" % unknown[0])
            if given and word == NOT_PASSED and verdict.get("rejects"):
                # Each new defect gets its id here: the worker answers by id, and the next verdict rules by id. Ids come
                # from the board alone; one raised again must be an id of a worker this verdict rejects.
                number = 1 + max((int(name[1:]) for entry in posts for name in entry.get("findings", [])), default=0)
                owners = {successor(name, members) for name in verdict["rejects"]}
                for entry in given["raised"]:
                    if "id" not in entry:
                        entry["id"] = "F%d" % (number + len(new))
                        new.append(entry["id"])
                    elif not owners & set(standing.get(entry["id"], {}).get("owners", ())):
                        sys.exit("%s is no finding of %s: give a new defect no id, and the board numbers it. Nothing was "
                                 "posted" % (entry["id"], ", ".join("@" + name for name in sorted(owners))))
                    elif standing[entry["id"]].get("cause"):  # carried over, it keeps its cause; one given is only checked
                        entry["cause"] = standing[entry["id"]]["cause"]
                if new:
                    verdict["findings"] = new
            if given:
                verdict["raised"] = given["raised"]
                table = table_of(d) or {}
                if table.get("candidate") == (answer or given["candidate"]):  # the coordinator hears it with the verdict
                    given["unsteady"] = [one["command"] for one in came_and_went(table)]
                    given["flaky"] = flaky_note(table.get("check") or {}).strip()
                if given.get("unsteady"):
                    verdict["unsteady"] = given["unsteady"]
                text = verdict_text(given, answer or given["candidate"],
                                    passed and (passed.get("commit") or passed.get("digest")) or "")
            if word == NOT_PASSED and verdict.get("rejects"):
                # What a fix did not settle, kept on the post: the ledger forgets it at the next accepted candidate.
                seq = len(posts) + 1
                was = ledger(state, posts)
                now = ledger(state, posts + [{"seq": seq, "agent": sender, "text": text, "to": recipients, **verdict}])
                survived = [[name, owner] for name, finding in was.items() if finding["open"]
                            for owner, (kind, _, at) in finding["answers"].items()
                            if kind == "fixed" and at > finding["judged"].get(owner, 0)
                            and now.get(name, {}).get("open") and now[name]["judged"].get(owner) == seq]
                if survived:
                    verdict["survived"] = survived
            if word == NOT_PASSED and members[sender].get("role") == "verifier" and not state.get("paused"):
                # Paused by the verdict itself, so a resumed run is stopped again only by a further one. Counted as the
                # board will count it once posted: a second verdict on one candidate is no new failure.
                seq = len(posts) + 1
                after = posts + [{"seq": seq, "agent": sender, "text": text, "to": recipients, **verdict}]
                stuck = pause_rework(recipients, text, verdict, "verdict", sender)
                # A worker that disputed a finding and a verifier that keeps it open will not settle it between them:
                # another round of rework only repeats the two positions.
                kept = [finding for finding in disputes(ledger(state, after)) if seq in finding["judged"].values()]
                if kept and not stuck:
                    stuck = "@%s disputes %s and @%s keeps it open" % (
                        ", @".join(sorted({owner for finding in kept for owner in disputers(finding)})),
                        ", ".join(finding["id"] for finding in kept), sender)
                    state["paused"], state["paused_by"] = stuck, "verdict"
                    verdict["paused_run"] = stuck
            if passed and passed["verified_by"] == sender and (table_of(d) or {}).get("verified_by") != sender:
                write_table(d, passed)  # a pass of green detached checks, recorded once nothing above refused it
            owed = []
            if passed:  # the run's pass waits for each verifier's own: the ones left are told, and the acceptor reads why
                import verify  # late: verify.py imports this module
                verdict["reviewed"] = tied(members[sender])  # what this pass speaks for, whatever the roster says later
                owed = verify.owed_passes(members, posts + [{"seq": len(posts) + 1, "agent": sender, **verdict}], passed, policy_of(state))
                if owed:
                    text += "\n\nNot the run's pass yet: %s." % verify.owed_note(owed)
                    recipients += [name for name in owed if name not in recipients]
                elif final_due(d, posts + [{"seq": len(posts) + 1, "agent": sender, **verdict}], passed, policy_of(state), members):
                    verdict["final_due"] = True  # a field: the wake waits for their end, whatever the text says
                    text += "\n\nIts final checks start now, and it can be accepted once they pass."
            grant_added = []
            grant_refused = None
            if needs:
                if COORDINATOR not in recipients:
                    recipients.append(COORDINATOR)
                pol = policy_of(state)
                if pol["auto_grant"] == "on":
                    grant_added, grant_refused = auto_grant(os.path.dirname(os.path.dirname(os.path.abspath(d))), sender, needs, members, pol)
                    wider = ",".join(dict.fromkeys([*claims(members[sender]), *grant_added]))
                    if grant_added and (too_large := scope_refusal(project_of(d), state, sender, dict(members[sender], paths=wider),
                                                                   claims(members[sender]))):
                        grant_added, grant_refused = [], (grant_added[0], "too-large")
                        text += "\n\nNot granted by the engine: %s." % too_large  # the coordinator, woken by the request, reads why
                    if grant_added:
                        members[sender]["paths"] = wider
                        members[sender]["files"] = ",".join(dict.fromkeys([*file_claims(members[sender]), *grant_added]))
                        question["granted"] = True
            # A fresh verifier for the next candidate: this one has spent its pass on the work it just judged, and
            # a paused or closed run asks for no successor. The spawn is the coordinator's, once the next candidate
            # is actionable (Mode B): nothing is started, and no candidate is prepared while its workers rework.
            rotates = bool(given and word in {NOT_PASSED, "NOT VERIFIED"} and not stuck and not state.get("paused") and not state.get("closed")
                           and policy_of(state)["fresh_verifier"] == "on")
            if rotates:
                members[sender]["rotating"] = len(posts) + 1
            # Work sent back is work again: a rejected member left on call could neither fix it nor report.
            for name in dict.fromkeys(successor(one, members) for one in verdict.get("rejects") or ()):
                if name not in members or members[name].get("on_call") != "1":
                    continue
                recalled.append(name)
                refusal = back_to_work(copy.deepcopy(state), name)
                if not refusal:
                    back_to_work(state, name)
                    continue
                text += "\n\n%s. Until then it can neither fix this nor report." % refusal
                if COORDINATOR not in recipients:
                    recipients.append(COORDINATOR)
            # An asking post changes who is held: a verifier with a question open to it is woken for it.
            post = post_message(sender, text, recipients,
                                save_roster=rotates or bool(stuck) or done or should_void or bool(grant_added) or bool(question.get("ask"))
                                or bool(cmd == "post" and slices) or bool(listed) or bool(recalled),
                                void_rejects=verdict.get("rejects", ()) if should_void else None, **verdict, **question,
                                **({"settles": settles} if settles else {}))
            posts.append(post)  # on disk already: the plan below reads gates and readiness from posts
            if spent_note:
                print("note: " + spent_note)
            if grant_added:
                post_message(COORDINATOR, "@%s granted paths=%s; your paths= are now %s"
                             % (sender, ",".join(grant_added), members[sender]["paths"]),
                             [sender], told=False, kind="grant", re=[post["seq"]])
                event(d, "grant", member=sender, paths=grant_added, by="engine", re=[post["seq"]])
            elif grant_refused is not None:
                event(d, "transition", what="grant-refused", member=sender, path=grant_refused[0],
                      why=grant_refused[1], seq=post["seq"])
                if grant_refused[1] == "on-call":
                    print("note: not granted by the engine, as a member on call knows the file. %s. Ask it what you need"
                          % who_handled(d, state, posts, "/".join(part for part in grant_refused[0].split("/") if part not in ("", "."))))
            if owed:
                event(d, "transition", what="pass-owed", candidate=passed["candidate"], verifier=sender)  # `stats` counts it
            elif passed:
                if not final_owed(passed):
                    ready_transition(passed, sender)
                elif verdict.get("final_due"):
                    start_final(d, passed)
            if rotates:
                successor_verifier(sender)
            # An answer that cites nothing closes nothing: said now, it is corrected in the same step.
            still = [(seq, asker) for seq, asker, asked in unanswered(members, posts)
                     if not word and asked == sender and asker in post["to"]]
            if still:
                print("OPEN: %s still open to you; only --re=N closes it, and a post naming nobody wakes nobody: "
                      "post %s --no-ask --re=%d <answer>" % (", ".join("#%d from @%s" % pair for pair in still), sender, still[0][0]))
            for name in briefs:
                if writes(members[name]):
                    print("@%s may edit: %s" % (name, ", ".join(claims(members[name]))) if claims(members[name])
                          else "@%s has no paths=" % name)
            if kept_of:
                print("note: this verdict names candidate %s, whose pass candidate %s keeps: only documents changed since. It "
                      "is recorded as answering %s, and withdraws that pass" % (kept_of, current, current))
            if current is not None and answer != current:
                print("note: this verdict is recorded as answering candidate %s, %s, so candidate %s, the one being verified "
                      "now, keeps its test and its pass. If it is about %s, post it again with that id in its first line"
                      % (answer, why, current, current))
            if verdict.get("partial"):
                print("note: this pass is of a partial candidate holding %s. It is not the run's pass, and verify.py never "
                      "accepts it" % ", ".join("@" + name for name in verdict["members"]))
            if spared:
                print("note: %s not woken: this verdict %s. To ask something of a worker whose report "
                      "stands, post to it apart from the verdict" % (
                          " and ".join("@" + name for name in spared) + (" is" if len(spared) == 1 else " are"),
                          "rejects only " + ", ".join("@" + name for name in verdict["rejects"]) if verdict.get("rejects") else "asks nothing of a worker"))
            if unmoved:
                print("note: %s not woken: every defect here is one an earlier review missed, so the coordinator decides on it"
                      % (" and ".join("@" + name for name in unmoved) + (" is" if len(unmoved) == 1 else " are")))
            if new:
                print("recorded: %s. The worker answers each id in its next READY; a verdict's rulings close one, "
                      "such as {\"%s\": \"resolved\"}" % (", ".join(new), new[0]))
            if stuck:
                print("paused: %s. The coordinator asks the user how to go on" % stuck)
            if cmd == "post" and sender == COORDINATOR:
                for name in post["to"]:
                    if members.get(name, {}).get("on_call") == "1":
                        print("note: @%s is on call: it answers this and writes nothing. More work for it goes in post --brief=%s --ask" % (name, name))
            if cmd == "post" and sender == COORDINATOR and post.get("ask") and policy_of(state)["auto_handover"] != "on":
                # With the policy on, the board hands the piece on at the wake. Off, the coordinator is told here, at the
                # one moment it decides who gets the task, and with the figures: a line in a guide was passed over in
                # every recorded run.
                for name in post["to"]:
                    cause = "" if name == COORDINATOR else handover_cause(state, posts, name, time.time())
                    if cause not in ("heavy", "cold"):
                        continue
                    held = members[name]["held"]
                    costs = ("each step of this task reads them again, about %s a step" % f"{held // 10:,}"
                             if cause == "heavy" else "its cache has run out, so the wake for this buys all %s again" % f"{held:,}")
                    print("note: @%s holds %s tokens and %s. `replace %s %s` gives the task to a fresh agent with the record "
                          "of what @%s did; auto_handover=on does that by itself"
                          % (name, f"{held:,}", costs, name, next_name(name, members), name))
            if cmd == "post" and post.get("re"):
                # An answer by number may settle the coordinator's question that held this member's READY back
                # (`readiness`), and so may the coordinator withdrawing it: the team may be complete again, with no
                # new READY to say so.
                dispatch_plan(sender)

        elif cmd in {"ready", "revise"}:
            ask, replies, args = question_flags(cmd, args, posts)  # the flags go anywhere among the arguments
            question = {"ask": ask, **({"re": replies} if replies else {})}
            if "--handback" in args:
                sys.exit("--handback marks a hand-back post, and only post takes it. Nothing was posted")
            if any(arg.startswith("--brief") for arg in args):  # a report is no brief: revise's reason would swallow it
                sys.exit("--brief marks the coordinator's brief, and only post takes it. Nothing was posted")
            if not args:
                sys.exit("%s takes the worker's name" % cmd)
            if cmd == "ready":  # its flags go anywhere too: a writer always sends one, often before its name
                args = sorted(args, key=lambda arg: arg.startswith("--"))
            sender = known(args[0])
            member = members[sender]
            if state.get("closed") or member.get("role") != "worker" or member.get("killed"):
                sys.exit("only an active worker of an open run can " + cmd)
            on_call_refusal = ("@%s is on call: its work landed, and it answers questions with post --no-ask --re=N. It reports "
                               "again once the coordinator briefs it on more work. Nothing was posted" % sender)
            if member.get("on_call") == "1":
                sys.exit(on_call_refusal)
            if cmd == "ready":
                answers, declares, rest, uncovered = {}, [], [], None
                for arg in args[1:]:
                    if arg.startswith("--answers="):
                        try:
                            raw = json.loads(arg[len("--answers="):])
                        except ValueError:
                            raw = None
                        if not isinstance(raw, dict) or not all(isinstance(one, dict) and set(one) <= {"status", "evidence"}
                                                                for one in raw.values()):
                            sys.exit('--answers is a JSON object, {"F1": {"status": "fixed" or "disputed", "evidence": '
                                     '"<where, and the check that shows it>"}}. Nothing was posted')
                        try:
                            answers.update({finding_id(name, "an answer's key"): {
                                "status": one_of(one.get("status"), ANSWERS, name + "'s status"),
                                "evidence": evidence(one.get("evidence"), "the answer to " + name)} for name, one in raw.items()})
                        except ValueError as error:
                            sys.exit("%s. Nothing was posted" % error)
                    elif arg.startswith("--declare="):
                        declares.append(arg[len("--declare="):])
                    elif arg.startswith("--uncovered="):
                        try:
                            uncovered = json.loads(arg[len("--uncovered="):])
                        except ValueError:
                            uncovered = None
                        if not isinstance(uncovered, list) or not all(isinstance(one, str) and one.strip() for one in uncovered):
                            sys.exit('--uncovered is a JSON list of what the report left out, such as ["the settings sheet"], '
                                     'or [] when it covered everything. Nothing was posted')
                        uncovered = [one.strip() for one in uncovered]
                    elif arg.startswith("--"):
                        sys.exit("ready takes --ask or --no-ask, --re=N, --answers=JSON, --declare=KIND:TARGET and "
                                 "--uncovered=JSON, not %s" % arg.split("=")[0])
                    else:
                        rest.append(arg)
                if len(rest) > 1:
                    sys.exit("ready takes one commit")
                if uncovered is None and (owed := owes_uncovered(sender, members)):
                    sys.exit("@%s %s, so its report says what of its own brief it left undone: --uncovered='[\"<what it did not "
                             "reach>\"]', or --uncovered='[]' when it covered everything. Nothing was posted" % (sender, owed))
                # With how far its sender had read by then (`read`): a brief it reads afterwards is no part of this report.
                cover = {} if uncovered is None else {"uncovered": uncovered, "read": member.get("last_read_seq", 0)}
                if declares:
                    import verify  # late: verify.py imports this module
                    try:
                        declares = verify.allowances(declares)
                    except ValueError as error:
                        sys.exit(str(error).replace("--allow", "--declare") + ". Nothing was posted")
                through = readiness(members, posts)
                blocked = unmet(member, members, through)
                if blocked:
                    sys.exit("waiting for " + ", ".join(blocked) + " to report READY first (your depends=). Nothing was "
                             "posted; report again once they have")
                revision = rest[0] if rest else None
                if revision is not None and revision.upper() == "HEAD":
                    revision = "HEAD"
                if revision is not None and (member.get("writes") == "0" or kind_of(member) in READ_ONLY):
                    sys.exit("a read-only report cannot include a commit")
                if revision not in (None, "HEAD"):
                    revision = revision.lower()  # git reads either case; the board keeps one
                    if not COMMIT.fullmatch(revision):
                        sys.exit("expected a full commit ID, or HEAD from your checkout")
                conflicts, base, exclude, start = {}, None, [], None
                deps = {dep: through[dep] for dep in dependencies(member) if dep in through}
                reported = latest_reports(posts).get(sender, {}).get("seq")
                scope = (assignment_scope(member), member.get("id"))  # a replaced or restarted agent is another

                def latest_rejection():
                    return next((post["seq"] for post in reversed(posts) if sender in rejected(post)), None)

                rejection = latest_rejection()

                def revalidate(when):
                    if state.get("closed") or member.get("role") != "worker" or member.get("killed"):
                        sys.exit("only an active worker of an open run can ready, and @%s no longer is one: the board changed "
                                 "%s. Nothing was posted" % (sender, when))
                    if revision is not None and (member.get("writes") == "0" or kind_of(member) in READ_ONLY):
                        sys.exit("a read-only report cannot include a commit, and @%s was made read-only while git checked "
                                 "it. Nothing was posted" % sender)
                    if member.get("on_call") == "1":
                        sys.exit(on_call_refusal)
                    if (unmet(member, members, through) or [dep for dep in dependencies(member) if dep in through] != list(deps)
                            or latest_reports(posts).get(sender, {}).get("seq") != reported
                            or any(through.get(dep, {}).get("seq") != post["seq"] for dep, post in deps.items())):
                        sys.exit("a dependency's report, @%s's own or its dependencies changed %s, "
                                 "so nothing was posted. Read the board, then report again" % (sender, when))
                    # A first READY has no earlier report a scope change withdraws: the work was done for the old scope.
                    if (assignment_scope(member), member.get("id")) != scope:
                        sys.exit("@%s's assignment changed %s, so nothing was posted. Read the "
                                 "board, check the work against the new assignment, then report again" % (sender, when))
                    if latest_rejection() != rejection:
                        sys.exit("@%s's work was rejected %s, so nothing was posted. Read the verdict, then report again"
                                 % (sender, when))

                if revision is not None:
                    import verify  # late: verify.py imports this module
                    repo = home = os.path.dirname(os.path.dirname(os.path.abspath(d)))  # the project, which holds every member's commits
                    # Compared with the reports that stay current once this one is posted: a member that depends on the
                    # sender loses its READY to it and will sync this commit anyway.
                    peers = {n: p["revision"] for n, p in readiness(members, [*posts, {"seq": len(posts) + 1, "agent": sender,
                             "text": "READY", "kind": "ready"}]).items() if n != sender and p.get("revision")}
                    synced = member.get("synced_deps") if isinstance(member.get("synced_deps"), dict) else {}
                    merged = [post.get("revision") for post in deps.values()] + [str(rev) for rev in synced.values()]
                    earlier = lineage_commits(sender, members, posts)
                    # Where the member's work began, as far as the board knows: the start its checkout recorded, and the
                    # base each READY of its own recorded (a fix on a new branch began inside the work it reported).
                    starts = [member["start"]] if isinstance(member.get("start"), str) else []
                    starts += [post["base"] for post in posts if post.get("kind") == "ready" and post.get("base")
                               and post.get("subject", post["agent"]) == sender]
                    run_began = state.get("start")
                    # Git may take long (a large repository, hooks): every other board command runs meanwhile, and
                    # what was checked above is checked again once the lock is back.
                    lock.release()
                    if revision == "HEAD":
                        repo, revision = checkout_head("HEAD is not what you are reporting", ", or give the full commit ID")
                        if verify.git(home, "rev-parse", "--git-dir", optional=True) is None:
                            home = repo  # a project outside Git has no repository of its own to hold the commit
                        start = fresh(home, checkout_start(repo), earlier)
                    # A mistyped ID would otherwise stand as a report until verification failed to merge it, and so
                    # would a commit only a separate clone holds.
                    if verify.git(home, "cat-file", "-e", revision + "^{commit}", optional=True) is None:
                        sys.exit("%s is no commit in the project's repository. Commit your work in a worktree of the project "
                                 "(or fetch it into the project's repository) and give its full ID, or HEAD from your checkout"
                                 % revision)
                    held = carried(home, member, members, posts, revision, project_base(d, home))
                    if held:
                        sys.exit("your commit still holds @%s's commit %s, which had not passed when @%s was retired. "
                                 "Rebuild your work without it, then report again. Nothing was posted"
                                 % (held[0], held[1][:12], held[0]))
                    # A dependency's commit missing from this one would be merged beside it, untested with it.
                    behind = unmerged(home, deps, revision)
                    if behind:
                        sys.exit("your commit does not contain the READY commit of %s. Run `board.py DIR sync %s` from your "
                                 "checkout, check the result, then report again" % (", ".join("@" + n for n in behind), sender))
                    clashes = verify.trial_merge(home, None, revision, peers)
                    # A branch that merely ends at this commit says where the work began only when nothing better is
                    # known and it is the one such branch: of several, any could be somebody else's.
                    known_starts = [one for one in (start, *starts) if one]
                    guessed = [] if known_starts else branch_starts(home, revision)
                    # Never from before the run: a commit the run started on (a feature branch's earlier work, or a
                    # landed candidate) is nobody's here, and with no start known the run's own is the one there is.
                    # What other members reported, dependencies or not, is theirs wherever this commit holds it.
                    first = run_start(d, home, run_began)
                    base, exclude = own_range(home, revision, [*(guessed if len(guessed) == 1 else []), *known_starts],
                                              [*merged, *peers.values()], earlier, first)
                    if base is None:
                        sys.exit("the board cannot tell which files commit %s changes: neither the run nor @%s's checkout "
                                 "records the commit its work started from, so its paths cannot be checked against the "
                                 "claims. Name that commit with a branch made at it, from the checkout: git switch -c "
                                 "<branch> <the commit the work started from>, git merge --ff-only %s, then ready %s --uncovered='[]' HEAD. "
                                 "Or report READY without a commit. Nothing was posted" % (revision[:12], sender, revision, sender))
                    # A Bash write slips past the hooks' Edit guard: the commit is held to the claims here instead.
                    changed = changed_files(home, revision, base, exclude)
                    if changed is None:
                        sys.exit("git could not list the files commit %s changes, so its paths cannot be checked against "
                                 "the claims. Nothing was posted" % revision[:12])
                    report = sys.stdin.read().strip("\r\n")
                    if not report.strip():
                        sys.exit("READY needs a report on stdin")
                    state, posts = relocked()
                    members = state["members"]
                    member = members[sender]
                    through = readiness(members, posts)
                    revalidate("while git checked the commit")
                    # Judged against the roster as it is now. A member that reports no commit (the shared checkout)
                    # is not checked: its edits went through the Edit guard, and nothing here names its files.
                    refused = off_claims(sender, member, members, changed)
                    if refused:
                        sys.exit("@%s's commit changes %s that %s may not: %s. Drop %s from the commit, or have the coordinator "
                                 "widen paths= (member %s paths=...). Nothing was posted" % (
                                     sender, "a file" if len(refused) == 1 else "%d files" % len(refused), "it",
                                     "; ".join("%s (%s)" % (shown(n), why) for n, why in refused[:10])
                                     + ("; and %d more" % (len(refused) - 10) if len(refused) > 10 else ""),
                                     "it" if len(refused) == 1 else "them", sender))
                    stays = readiness(members, [*posts, {"seq": len(posts) + 1, "agent": sender, "text": "READY", "kind": "ready"}])
                    # A peer that reported while git worked, a `ready` running beside this one included, was never
                    # compared: it is now, under the lock, so of two overlapping reports the later one names the clash.
                    arrived = {n: p["revision"] for n, p in stays.items()
                               if n != sender and p.get("revision") and peers.get(n) != p["revision"]}
                    if arrived:
                        for peer in arrived:
                            clashes.pop(peer, None)  # found against the commit it reported before
                        clashes.update(verify.trial_merge(home, None, revision, arrived))
                        peers.update(arrived)
                    conflicts = {peer: {"seq": stays[peer]["seq"], "files": files} for peer, files in clashes.items()
                                 if stays.get(peer, {}).get("revision") == peers[peer]}
                    if start and member.get("start") != start:
                        member["start"] = start  # where its branch began, for a later READY given as a bare commit ID
                    else:
                        start = None
                    if first and state.get("start") != first:
                        # A landed candidate's commit, kept once the next `prepare` replaces verification.json.
                        state["start"] = first
                        start = start or first  # saved with the post below
                else:
                    lock.release()
                    report = sys.stdin.read().strip("\r\n")
                    if not report.strip():
                        sys.exit("READY needs a report on stdin")
                    state, posts = relocked()
                    members = state["members"]
                    member = members[sender]
                    through = readiness(members, posts)
                    revalidate("while reading stdin")
                # A report that passes over an open finding sends the verifier into a review of work nobody claims
                # to have done: refused here, it is corrected in the same step.
                # An investigator answers a rejected finding with a new one, which the coordinator reviews whole.
                owed = {name: finding for name, finding in ledger(state, posts).items()
                        if finding["open"] and sender in finding["owners"]
                        and kind_of(member) != "investigator" and member.get("consult") != "1"}
                silent = sorted(owed.keys() - answers.keys(), key=lambda name: int(name[1:]))
                if silent:
                    sys.exit("the report leaves open findings unanswered: %s. Answer each in answers (the board tool's "
                             "field, or --answers=JSON): {\"%s\": {\"status\": \"fixed\", \"evidence\": \"<where, and the check "
                             "that shows it>\"}}, or status \"disputed\" with the evidence that it is no defect. Nothing "
                             "was posted" % ("; ".join("%s (%s)" % (name, owed[name]["text"][:120] or "post #%d" % owed[name]["seq"])
                                                       for name in silent), silent[0]))
                # Refused once: an investigator far from every bound that leaves part of its brief out may go on.
                room = room_left(state, member) if uncovered else None
                if room:
                    member["room_told"] = "1"
                    save(d, state)
                    sys.exit("@%s still has room: %s; no time limit applies. Continue your brief, or send ready again to stop "
                             "here. Nothing was posted" % (sender, room))
                if kind_of(member) == "investigator":
                    # A new finding withdraws the one the coordinator confirmed: whoever built on that one hears,
                    # as it would of a `revise`.
                    confirmed = sender in through
                    told = [COORDINATOR] + [name for name, entry in team_of(members).items() if confirmed and name != sender and (
                        sender in dependencies(entry) or (entry.get("role") == "verifier" and in_play(d, sender, members, posts)))]
                    # Which report stands now, by number: a second report may add findings and leave the first's
                    # open, and no field says which finding it changes, so the note claims no replacement. Seen
                    # live: "This replaces the finding confirmed before" over a second pass that only added two.
                    before = next((post["seq"] for post in reversed(posts) if post["agent"] == sender
                                   and post.get("kind") in {"finding", "ready"}), None) if confirmed else None
                    waits = (" Work built on #%d waits until the coordinator confirms #%d." % (before, len(posts) + 1)
                             if before is not None and len(told) > 1 else "")
                    note = "" if before is None else "Current READY is #%d. Previous READY was #%d.%s\n" % (
                        len(posts) + 1, before, waits)
                    told += [name for name in report_askers(sender, replies, members, posts) if name not in told]
                    post_message(sender, "FINDING awaiting coordinator review\n" + note + report, told, kind="finding",
                                 **question, **cover)
                    return
                # The answers and declarations are fields the board reads; the lines are for the reader.
                text = "\n".join(["READY" + (" " + revision if revision else ""), report]
                                 + ["%s: %s — %s" % (name, one["status"], one["evidence"].replace("\n", " "))
                                    for name, one in answers.items()] + declares)
                fields = {"answers": answers, **({"declares": declares} if declares else {}), **cover}
            else:
                revision, conflicts, base, exclude, start, fields = None, {}, None, [], None, {}
                text = ("REVISE " + " ".join(args[1:])).strip()
            # An investigator withdrawing a finding nobody confirmed changes nothing for anyone but the coordinator.
            notify = kind_of(member) != "investigator" or sender in readiness(members, posts)
            is_consultant = member.get("consult") == "1"
            recipients = [name for name, entry in members.items() if not entry.get("killed") and
                          name != sender and (name == COORDINATOR or (notify and (
                              (entry.get("role") == "verifier" and not is_consultant) or sender in dependencies(entry))))]
            if cmd == "revise" and not in_play(d, sender, members, posts):
                # With no candidate that holds this member's work, a withdrawal costs nobody a turn: `prepare` refuses a
                # member that is not ready, and the READY that follows tells who needs it. A candidate being tested or
                # waiting to be accepted is another matter: it is dead from here on, so its verifier and the coordinator hear.
                # A member waiting on this one always hears, as does the coordinator when a finding it may confirm is withdrawn.
                recipients = [name for name in recipients if sender in dependencies(members[name])
                              or (name == COORDINATOR and kind_of(member) == "investigator")]
            if cmd == "revise" or (ask and kind_of(member) != "investigator" and not is_consultant):
                # A mention reaches a `revise` whatever it is: a `revise --ask` to @coordinator is no question to nobody.
                # A READY reaches whom it asks, and a `--no-ask` READY reaches nobody it merely names: a member that must
                # act on something a report said hears it in a post of its own, so commentary never becomes work.
                recipients.extend(name for name in targets(report if cmd == "ready" else text, members, sender=sender)
                                  if name != sender and name not in recipients)
            asked_by = report_askers(sender, replies, members, posts)
            recipients.extend(name for name in asked_by if name not in recipients)
            if ask and not recipients:
                sys.exit("%s --ask reaches nobody: mention who it asks, such as @coordinator. Nothing was posted" % cmd)
            posted = post_message(sender, text, recipients, kind=cmd, revision=revision, **fields, **question, **({"conflicts": conflicts} if conflicts else {}),
                                  **({"base": base} if base else {}), **({"except": exclude} if exclude else {}))
            posts.append(posted)  # on disk already: the plan below reads this READY's gate from posts
            if start:
                save(d, state)
            for peer, clash in conflicts.items():
                print("conflict: @%s's READY #%d and this commit both change %s. Agree with @%s who changes what before "
                      "the candidate is prepared" % (peer, clash["seq"], ", ".join(clash["files"]), peer))
            taken = ""
            if cmd == "ready":
                taken, state, posts = hand_over(d, state, posts, sender, post_message=post_message, run_plan=dispatch_plan, tell_match=tell_match)
                members = state["members"]
            if taken:
                for name in posted["to"]:
                    # Its READY no longer counts, so whoever waits for the piece is not woken for it: @TAKEN's READY will.
                    # Whoever it answers still is.
                    if name not in (COORDINATOR, *asked_by) and not ask and unwoken(name) == [posted["seq"]]:
                        members[name]["last_nudged_seq"] = posted["seq"]
                save(d, state)
                print("@%s takes over what you left uncovered, and you are retired: make no more tool calls and end your turn"
                      % taken)
                return
            member = members[sender]
            if cmd == "ready" and kind_of(member) in READ_ONLY:
                # A read-only member's report is the background others would each read the sources for again: kept as
                # a file a brief can name. Seen live: three workers each read the same protocol and tooling documents.
                # The post is on disk already: a copy that cannot be written is told of, never a failed command.
                try:
                    kept = os.path.join(os.path.abspath(own_folder(d, "context")), sender + ".md")
                    atomic_write(kept, report.encode("utf-8", "replace").decode("utf-8") + "\n")
                    print("context: this report is kept at %s for briefs to name" % kept)
                except OSError as error:
                    print("note: the report is posted, but no copy of it is kept in the context folder: %s" % error)
            if cmd == "ready":
                if gated_ready(d, state, member, revision):
                    token = uuid.uuid4().hex
                    member["gate"] = {"seq": posted["seq"], "commit": revision, "token": token, "state": "queued",
                                      "queued": time.time(), "started": None, "finished": None,
                                      "waited": None, "seconds": None, "reason": None, "results": []}
                    save(d, state)
                    gate_event(d, sender, member["gate"])
                    if not gate_waiter_running(d, sender):
                        try:
                            spawn_gate(d, sender)
                        except OSError:
                            member["gate"]["published"] = True  # passed through by the run_plan below
                            end_gate(d, state, sender, "spawn-error")
                # Its report changes no candidate, so it asks for none: run for it, the plan would read the files as
                # they are now, a writer's half-made edit included. Seen in a run: an issue filer's READY replaced the
                # candidate under verification. What it answered counts as open here: only its READY lets the plan go on.
                if not only_watches(sender, posts[:-1]):
                    dispatch_plan(sender)

        elif cmd == "sync":
            name = known(args[0])
            member = members[name]
            if args[1:] not in ([], ["--check-only"]):
                sys.exit("sync accepts only --check-only")
            if state.get("closed") or member.get("role") != "worker" or member.get("killed"):
                sys.exit("only an active worker of an open run can sync")
            if member.get("writes") == "0" or kind_of(member) in READ_ONLY:  # as `ready` refuses it a commit
                sys.exit("a read-only member reports no commit, so it has nothing to sync")
            through = readiness(members, posts)
            blocked = unmet(member, members, through)
            if blocked:
                sys.exit("waiting for " + ", ".join(blocked) + " to report READY first (your depends=): nothing to sync "
                         "yet. Sync again once they have")
            deps = {dep: through[dep] for dep in dependencies(member) if dep in through and through[dep].get("revision")}
            earlier = lineage_commits(name, members, posts)
            scope = assignment_scope(member)
            import verify  # late: verify.py imports this module
            # A merge may take long (a large repository, hooks): every other board command runs meanwhile, and the
            # record is written to the board as it stands once the lock is back. One sync a member at a time: a second
            # would merge into the same checkout and write its own, older, list of what was merged over this one's.
            syncing = open(os.path.join(d, ".sync-%s.lock" % name), "w")  # held until this command ends
            try:
                fcntl.flock(syncing, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                sys.exit("another sync for @%s is still running: wait for it, then sync again" % name)
            agent = member.get("id")
            lock.release()
            here = os.getcwd()
            head = verify.git(here, "rev-parse", "--verify", HEAD_COMMIT, optional=True)
            if head is None:
                sys.exit("HEAD is no commit here: run `sync` from your checkout")
            # A merge belongs in the member's own worktree: run from the project, it would land on the user's branch.
            if verify.toplevel(here) == verify.toplevel(os.path.dirname(os.path.dirname(os.path.abspath(d)))) and not args[1:]:
                sys.exit("this is the project's own checkout, not your worktree: run `sync` from the worktree you work in")
            # Said here, before the member builds on it: `ready` would refuse the commit only once the work was done.
            base_commit = project_base(d, here)
            held = carried(here, member, members, posts, head.decode().strip(), base_commit)
            if held:
                sys.exit("HEAD still holds @%s's commit %s, which had not passed when @%s was retired: `ready` will refuse a "
                         "commit built on it. Rebuild your branch without it before you go on" % (held[0], held[1][:12], held[0]))
            behind = unmerged(here, deps, head.decode().strip())
            # The commit the piece was handed over at, merged first. Never in `synced_deps`: `ready` leaves what those
            # commits change out of the claims check, and a predecessor's changes are the successor's to answer for.
            old = next((one for one in lineage(name, members) if members[one].get("replaced_by") == name), "")
            pieces = {dep: deps[dep]["revision"] for dep in behind}
            handed = member.get("predecessor_commit") if old else None
            if handed and not is_ancestor(here, handed, head.decode().strip()):
                foreign = foreign_unpassed(here, member, members, posts, handed, base_commit)
                if foreign:  # retired since the piece was handed over: the dependencies merge without it
                    print("not merged: @%s's commit %s holds @%s's commit %s, which had not passed when @%s was retired. Take "
                          "over @%s's own changes by hand" % (old, handed[:12], foreign[0], foreign[1][:12], foreign[0], old))
                else:
                    pieces = {old: handed, **pieces}
            if args[1:]:
                for dep, revision in pieces.items():
                    print("unmerged: @%s %s (%s)" % (dep, revision, "READY #%d" % deps[dep]["seq"] if dep in deps else "handed over"))
                if pieces:
                    sys.exit(1)
                print("in sync: HEAD contains every dependency's READY commit")
                return
            for dep, revision in pieces.items():  # before the first merge: a dependency's commit may hold what HEAD does not
                held = carried(here, member, members, posts, revision, base_commit)
                if held:
                    sys.exit("@%s's commit %s holds @%s's commit %s, which had not passed when @%s was retired: `ready` would "
                             "refuse a commit built on it. Nothing was merged; ask @%s to drop that commit from its branch and report READY again"
                             % (dep, revision[:12], held[0], held[1][:12], held[0], dep))
            if pieces:
                checkout_head("a merge would mix them into its commit", "")
            # Where this checkout's branch began, before anything is merged: a later READY reports the work from there.
            start = fresh(here, checkout_start(here), earlier)
            synced = {dep: post["revision"] for dep, post in deps.items() if dep not in behind}
            try:
                for dep, revision in pieces.items():
                    try:
                        verify.git(here, "merge", "--no-autostash", "--no-edit", "--no-ff", revision)
                    except ValueError as error:
                        verify.git(here, "merge", "--abort", optional=True)
                        if verify.git(here, "rev-parse", "-q", "--verify", "MERGE_HEAD", optional=True) is not None:
                            sys.exit("merging @%s's commit %s failed and git could not abort it: %s. The checkout is in the "
                                     "middle of that merge: finish it or run `git merge --abort`, then sync again"
                                     % (dep, revision[:12], error))
                        sys.exit("merging @%s's commit %s failed, so it was aborted: %s. If it conflicts, %smerge it "
                                 "yourself; if Git asks for an identity or a signing key, configure "
                                 "it for this repository. Then sync again" % (
                                     dep, revision[:12], error, "resolve it with @%s on the board or " % dep if dep in deps else ""))
                    if dep in deps:
                        synced[dep] = revision
                    print("merged @%s's commit %s" % (dep, revision[:12]))
            finally:  # merges made before one failed are in the checkout, so the record holds them too
                state, posts = relocked()
                members = state["members"]
                member = members[name]
                # Written for the agent that merged, in its checkout: one put in its place meanwhile works elsewhere.
                # Added to what earlier syncs merged: after a merge that failed, their commits are in HEAD all the same.
                had = member.get("synced_deps") if isinstance(member.get("synced_deps"), dict) else {}
                record = {**had, **synced}
                if member.get("id") == agent and not member.get("killed") and (
                        member.get("synced_deps") != record or (start and member.get("start") != start)):
                    member["synced_deps"] = record
                    if start:
                        member["start"] = start
                    save(d, state)
            if (member.get("killed") or member.get("role") != "worker" or assignment_scope(member) != scope
                    or member.get("id") != agent):
                sys.exit("@%s's assignment changed while sync ran. The merges it made are in the checkout and recorded: "
                         "read the board and check them against the new assignment before you report" % name)
            now = readiness(members, posts)
            moved = [dep for dep, revision in synced.items() if now.get(dep, {}).get("revision") != revision]
            if moved:  # reported again, or withdrawn, while the merge ran
                print("note: %s changed while sync ran, so HEAD may not hold the READY commit now on the board: "
                      "sync again" % ", ".join("@" + dep for dep in moved))
            print("in sync: HEAD contains every dependency's READY commit" if not pieces else
                  "synced: check the merged work, then report with ready %s --uncovered='[]' HEAD" % name)

        elif cmd == "diff":
            name = known(args[0])
            if state.get("closed") or members[name].get("killed") or kind_of(members[name]) not in READ_ONLY:
                sys.exit("diff is for an active explorer, investigator or architect of an open run: any other member runs git itself")
            lock.release()  # it reads the repository alone, and a large one takes a while
            try:
                print("\n".join(write_diff(d, name, args[1], claims(members[name]))))
            except (OSError, ValueError) as error:
                sys.exit("no diff was written: %s" % error)

        elif cmd == "note":
            name = known(args[0])
            if state.get("closed") or members[name].get("killed") or name == COORDINATOR:
                sys.exit("note is for an active member of an open run")
            text = " ".join(args[1:]).strip()
            if not text:
                member_id = members[name].get("id")
                lock.release()
                text = sys.stdin.read().strip()
                state, posts = relocked()
                members = state["members"]
                if state.get("closed") or members.get(name, {}).get("killed") or members.get(name, {}).get("id") != member_id:
                    sys.exit("@%s is no longer the member that wrote this note. Nothing was noted" % name)
            if not text or len(text) > NOTE_LIMIT:
                sys.exit("a note is a text of at most %d characters. Nothing was noted" % NOTE_LIMIT)
            try:
                print(add_note(d, name, text))
            except OSError as error:
                sys.exit("nothing was noted: %s" % error)

        elif cmd == "confirm":
            settling = [arg for arg in args if arg.startswith(("assign=", "accept="))]
            args = [arg for arg in args if arg not in settling]
            if len(args) not in (1, 2):
                sys.exit("confirm takes the finding's number, with or without its investigator before it, then any assign=<n>[,<n>]:<member> "
                         "and accept=<n>[,<n>]:<reason>")
            if len(args) == 1:  # the finding's number alone: its `kind` and `agent` fields name the investigator
                author = next((p["agent"] for p in posts if str(p["seq"]) == args[0] and p.get("kind") == "finding"), None)
                if author is None:
                    sys.exit("confirm takes the number of an investigator's FINDING post, with or without its name before it")
                args = [author, args[0]]
            name = known(args[0])
            member = members[name]

            def settle(left):
                """LEFT's items as SETTLING leaves them. Exits, with nothing changed, on one it cannot take."""
                entries = [dict(item) for item in left]
                for arg in settling:
                    how, _, rest = arg.partition("=")
                    numbers, _, rest = rest.partition(":")
                    rest = rest.strip()
                    if not re.fullmatch(r"[1-9]\d{0,3}(?:,[1-9]\d{0,3})*", numbers, re.ASCII) or not rest:
                        sys.exit("%s is the items' numbers, then a colon and %s, such as %s. Nothing was changed" % (
                            how, *(("a member", "assign=1,2:parser") if how == "assign" else ("a reason", "accept=3:no such data exists yet"))))
                    at = [int(number) for number in numbers.split(",")]
                    if max(at) > len(entries):
                        sys.exit("@%s's report left %d item(s) uncovered: there is no item %d. Nothing was changed" % (name, len(entries), max(at)))
                    if how == "assign":
                        to = known(rest)
                        if to == COORDINATOR or members[to].get("role") != "worker" or members[to].get("killed") or members[to].get("ceiling") or members[to].get("consult") == "1":
                            sys.exit("@%s is no active worker, investigator, explorer or architect to give an item to. Nothing was changed" % to)
                        fate = {"status": "assigned", "to": to, "at": len(posts)}
                    else:
                        try:
                            fate = {"status": "accepted", "why": plain(rest, "reason", 500)}
                        except ValueError as error:
                            sys.exit("%s. Nothing was changed" % error)
                    for number in at:
                        entries[number - 1] = {"text": entries[number - 1]["text"], **fate}
                return entries

            def say_open():
                still = open_leftovers(name, members, posts)
                if still:
                    seq = member["leftover"]["seq"]
                    print("@%s's report #%d left %d item(s) uncovered, open until each is settled:\n%s\n%s" % (
                        name, seq, len(still), "\n".join("  %d. %s" % one for one in still), LEFTOVER_HOW % ((name, seq) * 2)))
                elif member.get("leftover"):
                    given = sorted({item["to"] for item in member["leftover"]["items"] if item.get("status") == "assigned"})
                    print("every item @%s's report #%d left uncovered is settled%s" % (name, member["leftover"]["seq"], (
                        ". Brief %s on its part with re=%d: only a report after that brief counts for it" % (
                            ", ".join("@" + to for to in given), member["leftover"]["seq"])) if given else ""))
            held = member.get("leftover")
            # What a writer left is work undone: its READY's own list is settled by the numbers too, and stays the
            # writer's until then. Accepted, the candidate goes ahead without the part and its goal stays open.
            is_own_list = is_writer(member) and bool(settling)
            is_its_report = any(p["agent"] == name and str(p["seq"]) == args[1] for p in posts)
            if settling and member.get("replaced_by") and is_its_report:  # `replace` gave the successor the piece, what its reports left with it
                event(d, "confirm-moot", member=name, seq=int(args[1]))  # the log keeps no exit code: this tells it from a refused one
                print("nothing to settle: @%s has @%s's whole piece since `replace`, what #%s left uncovered included. Brief "
                      "@%s on it; to give a part to another member, brief that one too" % (
                          successor(name, members), name, args[1], successor(name, members)))
                return
            if settling and isinstance(held, dict) and str(held.get("seq")) == args[1]:  # confirmed before
                if state.get("closed"):
                    sys.exit(RUN_CLOSED)
                held["items"] = settle(held["items"])
                save(d, state)
                say_open()
                dispatch_plan(COORDINATOR)  # the last part settled may be all the planned candidate waited for
                return
            latest = latest_reports(posts).get(name, {})
            uncovered = [{"text": " ".join(str(one).split()), "status": "open"}
                         for one in (latest["uncovered"] if isinstance(latest.get("uncovered"), list) else [])]
            if (settling and uncovered and latest.get("kind") == "ready" and str(latest["seq"]) == args[1] and not state.get("closed")
                    and member.get("role") == "worker" and not member.get("killed")):
                # An architect's, a report writer's or a writer's READY is no finding to confirm, yet what it left out is
                # settled the same way (seen 2026-12-24: a writer's part another member did held two goals open for good).
                member["leftover"] = {"seq": latest["seq"], "items": settle(uncovered)}
                save(d, state)
                say_open()
                dispatch_plan(COORDINATOR)
                return
            if is_own_list and latest.get("kind") == "ready":
                sys.exit("@%s's READY #%s is settled by the numbers of what it left uncovered, and %s. Nothing was changed" % (
                    name, latest.get("seq"), "it left nothing" if not uncovered else "confirm names #%s" % args[1]))
            if state.get("closed") or member.get("role") != "worker" or member.get("killed") or kind_of(member) != "investigator":
                sys.exit("only findings from active investigators on an open run can be confirmed")
            if latest.get("kind") != "finding" or str(latest["seq"]) != args[1]:
                sys.exit("only the investigator's latest unconfirmed finding can be confirmed")
            through = readiness(members, posts)
            if unmet(member, members, through, latest["seq"]) or any(through[dep]["seq"] > latest["seq"] for dep in dependencies(member) if dep in through):
                sys.exit("the finding's prerequisites changed; ask for an updated finding")
            recipients = [dep for dep, entry in team_of(members).items() if name in dependencies(entry) or entry.get("role") == "verifier"]
            entries = settle(uncovered)
            member.pop("leftover", None)  # an earlier report's: this one says what is left now
            if entries:
                member["leftover"] = {"seq": latest["seq"], "items": entries}
            is_shell_missing = not state.get("no_shell_said") and all(kind_of(entry) in READ_ONLY for entry in team_of(members).values())
            if is_shell_missing:
                state["no_shell_said"] = True  # once per run: saved with the post below
            posted = post_message(COORDINATOR, "READY %s\nConfirmed %s's finding #%d. Read it with show --post=%d (or the board tool's show action with seq: %d)."
                                  % (name, name, latest["seq"], latest["seq"], latest["seq"]), recipients, save_roster=True, kind="ready",
                                  subject=name, revision=None)
            posts.append(posted)
            if is_shell_missing:
                print("note: no active member has a shell, so nobody can run a check a finding names. Register the author of the "
                      "report as a worker with writes=0")
            dispatch_plan(COORDINATOR)  # a confirmed finding may be the report that completes the team
            member = members[name]  # the plan lets the lock go, and reads the roster again
            say_open()

        elif cmd == "read":
            # A reader pays in full only for posts addressed to it; the rest of the board costs it a line each.
            headers, everything, peek = "--headers" in args, "--all" in args, "--peek" in args
            readers = [a for a in args if not a.startswith("--")]
            limits = [a for a in args if a.startswith("--max-bytes=")]
            bounds = [a for a in args if a.startswith("--through=")]
            holders = [a for a in args if a.startswith("--holder=")]
            attend = "--attention" in args
            if ((headers and everything) or len(readers) != 1 or len(limits) > 1 or len(bounds) > 1 or len(holders) > 1 or len(set(args)) != len(args)
                    or set(args) - {*readers, *limits, *bounds, *holders, "--headers", "--all", "--attention", "--peek"}):
                sys.exit("read requires one member and accepts --all, --headers, --max-bytes=N, --attention, --peek or --through=N")
            if limits and not re.fullmatch(r"--max-bytes=[0-9]{1,9}", limits[0]):
                sys.exit("--max-bytes must be between 256 and 1000000")
            maximum = int(limits[0].partition("=")[2]) if limits else None
            if maximum is not None and not 256 <= maximum <= 1_000_000:
                sys.exit("--max-bytes must be between 256 and 1000000")
            me = known(readers[0])
            if attend and me != COORDINATOR:
                sys.exit("--attention is for the coordinator only")
            # The hooks' wake that carries the coordinator's unread posts: a peek prints them, --through marks that page.
            if (peek or bounds) and me != COORDINATOR:
                sys.exit("--peek and --through are for the coordinator only")
            if bounds and not (re.fullmatch(r"--through=\d{1,9}", bounds[0], re.ASCII) and int(bounds[0].partition("=")[2]) <= len(posts)):
                sys.exit("--through takes the number of a post on the board")
            if holders and not bounds:
                sys.exit("--holder is for --through only")
            if holders and holders[0].partition("=")[2] != members[me].get("id"):  # the cursor is the role's, the page was one agent's
                sys.exit("that agent no longer coordinates this run, so nothing was marked read")
            # A post past the bound arrived after the page it marks was shown: it stays unread.
            bound = int(bounds[0].partition("=")[2]) if bounds else len(posts)
            if bounds:
                # The mark acknowledges a page already shown, whole: paged again, a post the reader now gets in full
                # (its verifier retired after the peek) could fill the page and leave a delivered post unread.
                maximum = None
            new = [p for p in posts if members[me]["last_read_seq"] < p["seq"] <= bound]
            latest, role, deps = latest_reports(posts), members[me].get("role"), dependencies(members[me])
            current = readiness(members, posts)

            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    table = json.load(f)
                on_table = table.get("candidate") if isinstance(table, dict) else None
            except (OSError, ValueError):
                on_table = None

            def needed(p):
                """A READY that counts now and the reader works from: a dependency's for a worker, any worker's for a
                verifier. Withheld from its `to` until it could act, the reader would otherwise pay a show for each.
                One a NOT PASSED rejected, a retired member's, or one whose own dependencies fell back is no work to
                build on. For a verifier, also the test request for the candidate on the table: a successor agent
                (a new address through `started`) reads on from its predecessor's cursor, and dispatch counts the
                request as the member's, so it would never see the command it is to run."""
                if role == "verifier" and on_table and p.get("requests") == on_table and me in p.get("to", ()):
                    return True
                subject = p.get("subject", p["agent"])
                if p.get("kind") != "ready" or current.get(subject) is not p:
                    return False
                if role == "verifier":
                    return members.get(subject, {}).get("role") == "worker" and members[subject].get("consult") != "1"
                return role == "worker" and subject in deps

            reader = members[me]
            delivered = set(reader.get("delivered", []))
            # A needed READY shown only in part: never delivered in full, but its start is not printed again either,
            # since the cut already says to show the whole post.
            clipped = set(reader.get("clipped", []))

            def passed_on(p):
                """A worker's READY the coordinator need not hold in full, where it is re-read at every step: someone
                else reviews it, and it asks nothing and names the coordinator nowhere, as a report needing a decision does."""
                subject = p.get("subject", p["agent"])
                return (p.get("kind") == "ready" and p["agent"] != COORDINATOR and members.get(p["agent"], {}).get("consult") != "1"
                        and p.get("ask") is False and COORDINATOR not in mentions(p["text"])
                        and any(e.get("role") == "verifier" or subject in dependencies(e) for e in team_of(members).values()))
            # A needed READY the reader passed without its body: registered or replaced after it, given the
            # dependency later, or read with --headers or as a summary. Each is shown in full once.
            replay = [] if headers else [p for p in posts if p["seq"] <= reader["last_read_seq"]
                                         and p["seq"] not in delivered | clipped and needed(p)]
            printed = size = 0

            def fit(output, seq):
                """OUTPUT as it fits the page, or None once the page is full."""
                nonlocal size
                if maximum is None:
                    return output
                size += len(output.encode("utf-8")) + 1
                if size > maximum and printed:
                    return None
                if size > maximum:
                    # One post longer than a page would block every later read: its start is shown and the cursor moves on.
                    note = "\n  [cut to fit the page. The whole post: show --post=%d]\n" % seq
                    output = output.encode("utf-8")[:maximum - len(note.encode("utf-8")) - 1].decode("utf-8", "ignore") + note
                return output

            def say(line):  # a status line, counted so the attention block knows what room is left
                nonlocal size
                size += len(line.encode("utf-8")) + 1
                print(line)

            if not headers and (again := owed_again(me, members, *judged_reports(members, posts))):
                say(again)  # first: the posts below are what it reads next, and none of them says so
            for p in replay:
                whole = show(p)
                output = fit(whole, p["seq"])
                if output is None:
                    break
                print(output)
                printed += 1
                (delivered if output == whole else clipped).add(p["seq"])
            replayed, emitted = printed, 0
            for p in new:  # a page the replay filled takes none of them: `size` is already past it
                mine, full = me in p["to"], needed(p) and not headers
                routine = me == COORDINATOR and not (everything or headers) and passed_on(p)
                if headers or routine or not (mine or everything or full):
                    lines = body_lines(p["text"])
                    summary = " | ".join(lines[:2 if p.get("kind") or briefed(p) else 1])
                    summary = summary[:SUMMARY_CHARS] + "…" if len(summary) > SUMMARY_CHARS else summary
                    p = dict(p, text=summary + (" [full: show --post=%d]" % p["seq"] if routine else ""))
                whole = ("* " if mine and not routine else "") + show(p)
                output = fit(whole, p["seq"])
                if output is None:
                    break
                print(output)
                printed += 1
                emitted += 1
                if full:
                    (delivered if output == whole else clipped).add(p["seq"])
            remaining = len(replay) - replayed + len(new) - emitted
            if replayed:
                say(f"{replayed} earlier report(s) you work from, shown in full")
            if replayed == len(replay):
                layout = "all posts are shown in full" if everything else "posts marked * mention you and are shown in full"
                if headers:
                    layout = "one line per post"
                if emitted:
                    say(f"{emitted} new post(s); {layout}")
                else:
                    say(f"{remaining} new post(s) deferred to next page" if remaining else "no new posts")
            if remaining:
                say(f"{remaining} more post(s) remain. Read again for the next page.")
            if reader.get("role") == "worker" and not reader.get("killed") and reader.get("writes") != "0" and kind_of(reader) not in READ_ONLY:
                # A dependency's READY commit the board has not seen this writer merge: said where it reads before it
                # builds, at its start and after each rework upstream. `ready` would refuse the commit only once the
                # work was done on the old one.
                through = readiness(members, posts)
                merged = reader.get("synced_deps") if isinstance(reader.get("synced_deps"), dict) else {}
                behind = [dep for dep in dependencies(reader)
                          if through.get(dep, {}).get("revision") and merged.get(dep) != through[dep]["revision"]]
                if behind:
                    say("sync first: the board has not seen your checkout take the READY commit of %s. Before you build, "
                        "run `board.py DIR sync %s` from your worktree: it merges what is missing and nothing else"
                        % (", ".join("@" + dep for dep in behind), me))
            sys.stdout.flush()
            # Kept to the posts that are still some subject's latest report, or the request for the candidate on the
            # table: a replaced one is never needed again.
            changed = False
            current_posts = {p["seq"] for p in latest.values()} | {p["seq"] for p in posts if on_table and p.get("requests") == on_table}
            for key, seqs in (("delivered", delivered), ("clipped", clipped - delivered)):
                seqs = sorted(seqs & current_posts)
                if seqs != reader.get(key, []):
                    if seqs:
                        reader[key] = seqs
                    else:
                        reader.pop(key, None)
                    changed = True
            if emitted:
                reader["last_read_seq"] = new[emitted - 1]["seq"]
                progress(state, reader)
            # A member that has read what it was woken for is reachable and attentive: both counts start again.
            done = [key for key in ("wake_claim", "told") if key in reader and (
                reader[key].get("seq", 0) <= reader["last_read_seq"] or not unread(me))]
            for key in done:
                del reader[key]
            if (emitted or done or changed) and not peek:  # a peek moved the cursor only in memory, for the block below
                save(d, state)
            if attend and not remaining:  # after the cursor moved, so what was just read is not listed as unread
                report = attention(state, posts, d)
                block = attention_text(report)
                if maximum is not None and size + len(block.encode("utf-8")) + 1 > maximum:
                    block = "%d item(s) need attention, too many for this page. Run: attention" % len(report["items"])
                print(block)
            if peek:  # the hooks' line, never part of the page: N is what they pass to --through
                print(peeked_line(reader["last_read_seq"], emitted, remaining))

        elif cmd == "who":
            asked = [part.strip() for part in ",".join(args).split(",")]
            paths, team = [part for part in asked if not part.startswith("@")], team_rows(d, state, posts)
            for name in [known(part[1:]) for part in asked if part.startswith("@")]:
                if members[name].get("role") == "verifier":
                    print("@%s is a verifier: its notes are its own until its verdict, and nobody asks it about work it judges" % name)
                    continue
                print("@%s (%s): %s" % (name, *team[name]) if name in team else "@%s has handled no file" % name)
                if os.path.isfile(notes_path(d, name)):
                    with open(notes_path(d, name), encoding="utf-8", errors="replace") as f:  # NOSONAR pythonsecurity:S8707: a roster name (NAME) under the run folder
                        kept = f.read()
                    print("Its notes%s:\n%s" % (", the last %d characters of %s" % (NOTE_LIMIT, notes_path(d, name)) if len(kept) > NOTE_LIMIT
                                              else "", kept[-NOTE_LIMIT:].strip()))
            if not args:
                print(said_rows(team))
            probe = {"role": "worker", "writes": "0"}  # it claims nothing, so nobody's claim refuses it
            try:
                validate_member("who", probe, {"paths": ",".join(paths)}, members)
            except ValueError as error:
                sys.exit(str(error))
            for path in claims(probe):
                print(who_handled(d, state, posts, path))

        elif cmd == "show":
            as_json = "--json" in args
            rest = [a for a in args if a != "--json"]
            if as_json and len(rest) == 1 and re.fullmatch(r"--before=[1-9][0-9]{0,8}", rest[0]):
                stop = min(len(posts), int(rest[0].partition("=")[2]) - 1)
                page, size = [], 0
                for post in reversed(posts[max(0, stop - 12):stop]):
                    line = json.dumps(post, ensure_ascii=False)
                    size += len(line.encode("utf-8")) + 1
                    if page and size > 60_000:
                        break
                    page.append(line)
                print("\n".join(reversed(page)))
                return
            if len(rest) > 1 or (as_json and not (rest and re.fullmatch(r"--post=[0-9]{1,9}", rest[0]))):
                sys.exit("show takes a member name, --post=N [--json], or --before=N --json")
            who = rest[0].lstrip("@").lower() if rest else None
            if who and not re.fullmatch(r"--post=[0-9]{1,9}", who) and who not in members:
                sys.exit("show takes a member name or --post=N; members: %s" % " ".join("@" + n for n in members))
            if who and who.startswith("--post="):
                seq = int(who.partition("=")[2])
                if not 1 <= seq <= len(posts):
                    sys.exit("no post with that sequence")
                print(json.dumps(posts[seq - 1]) if as_json else show(posts[seq - 1]))
                return
            for p in posts:
                if who is None or who == p["agent"] or who in p["to"]:
                    print(show(p))

        elif cmd == "wake":
            ready, held = readiness(members, posts), waiting_verifiers(d, state)
            for name, member in members.items():
                owed = unwoken(name)
                # A member not yet started is started once it can act: one started early idles past its cache.
                if name != COORDINATOR and waiting(member) and owed and (member.get("id") or runnable(name, members, posts, ready, held)):
                    claim = member.get("wake_claim", {})
                    exhausted = claim.get("attempts", 0) >= WAKE_ATTEMPTS and claim.get("until", 0) <= time.time()
                    suffix = " (attempts exhausted)" if exhausted else ""
                    print("@%s %s through #%d%s" % (name, member.get("id") or "NOT-SPAWNED", owed[-1], suffix))

        elif cmd == "claim":
            name = known(args[0])
            member = members[name]
            if not re.fullmatch(r"[0-9]{1,9}", args[2]):
                return
            seq = int(args[2])
            previous = member.get("wake_claim", {})
            now = time.time()
            # A coordinator is woken for more than its posts (an idle run, a member to start), so its claim names any
            # post up to the newest, and only an agent that holds the role has one to give.
            owes = not state.get("closed") and 0 < seq <= len(posts) if name == COORDINATOR else waiting(member) and seq in unwoken(name)
            if not member.get("id") or member["id"] != args[1] or not owes or previous.get("until", 0) > now:
                return
            # Failed attempts belong to the member, not to one post: a newer mention does not start the count
            # again, or a member that cannot be reached would never be reported while posts keep arriving.
            # A delivered wake (`woke`) or `retry` clears them.
            attempts = previous.get("attempts", 0)
            if attempts >= WAKE_ATTEMPTS:
                if previous.get("seq") != seq:  # still unreachable, now for the newest mention
                    member["wake_claim"] = dict(previous, seq=seq)
                    save(d, state)
                return
            taken = ""
            if name != COORDINATOR:
                taken, state, posts = hand_over(d, state, posts, name, post_message=post_message, run_plan=dispatch_plan, tell_match=tell_match)
                members = state["members"]
            if taken:  # no token, so the hooks send nothing; the successor's BRIEF brings the coordinator to start it
                sys.exit("@%s is not woken: @%s takes over its piece" % (name, taken))
            member = members[name]
            token = uuid.uuid4().hex
            member["wake_claim"] = {"token": token, "seq": seq, "attempts": attempts + 1,
                                    "until": now + WAKE_LEASE_SECONDS}
            save(d, state)
            print(token)

        elif cmd == "unclaim":  # a claim its taker sent nothing for: no attempt that failed, so it is not counted as one
            member = members[known(args[0])]
            claim = member.get("wake_claim", {})
            # By its token, once: a send that went out is answered by `woke` or by the lease, never given back here.
            if claim.get("token") == args[2] and str(claim.get("seq")) == args[1]:
                if claim.get("attempts", 0) > 1:
                    member["wake_claim"] = dict(claim, token="", attempts=claim["attempts"] - 1, until=0)
                else:
                    del member["wake_claim"]
                save(d, state)

        elif cmd == "woke":
            if state.get("closed"):
                return
            name = known(args[0])
            member = members[name]
            if member.get("killed"):
                sys.exit(f"@{name} has been retired")
            if not re.fullmatch(r"[0-9]{1,9}", args[1]):
                sys.exit("wake claim no longer matches")
            seq = int(args[1])
            claim = member.get("wake_claim", {})
            # A read that landed first took the claim with it: the member has what the wake was for, and nothing is left to
            # record. Seen 2026-12-30: twelve such `woke`s of the hooks stood in one run's log as refused commands.
            if not claim and member.get("last_read_seq", 0) >= seq:
                return
            if claim.get("token") != args[2] or claim.get("seq") != seq:
                sys.exit("wake claim no longer matches")
            member["last_nudged_seq"] = max(seq, member.get("last_nudged_seq", 0))
            member.pop("wake_claim")
            # Wakes count across mentions until the member reads: a newer mention must not start the count again.
            member["told"] = {"seq": seq, "at": time.time(), "times": member.get("told", {}).get("times", 0) + 1}
            save(d, state)

        elif cmd == "rearm":  # an agent's turn ended: a wake it did not answer with a read is owed again
            if state.get("closed"):
                return
            if not re.fullmatch(r"[0-9]{1,15}", args[0]):
                sys.exit("turn duration must be a non-negative integer in milliseconds")
            duration = int(args[0])
            started = time.time() - duration / 1000
            changed = False
            for name, member in members.items():
                # What tells a writer at rest from one at work (`verify.writers_since`). A duration of 0 is the hooks'
                # second try at a wake, and no turn's end.
                if duration and member.get("id") in args[1:]:
                    at_ns = time.time_ns()
                    event(d, "turn-over", member=name, at_ns=at_ns)
                    if name != COORDINATOR and may_have_written(member):
                        note_turn_files(d, at_ns)
                if name == COORDINATOR:  # a turn it ended answers every wake it was sent, read or not
                    changed |= member.get("id") in args[1:] and member.pop("told", None) is not None
                    continue
                if (member.get("killed") or member.get("paused") or member.get("id") not in args[1:] or not unread(name) or unwoken(name)
                        or ignored(name, members, posts)):
                    continue
                told = member.get("told", {})
                # A wake that landed while this turn ran is still queued and starts the next one, so it is not
                # owed again yet. Whether it landed before or during the turn is a comparison of two clocks
                # and can be wrong by a moment, so a second turn that ends with the mention still unread is
                # owed the wake whatever the clocks say: the doubt costs one turn at most, never the wake.
                if told.get("at", 0) <= started or told.get("ended"):
                    member.pop("last_nudged_seq", None)
                    told.pop("ended", None)
                else:
                    told["ended"] = True
                if told:
                    member["told"] = told
                changed = True
            if changed:
                save(d, state)

        elif cmd == "bind":
            path = binding_file(os.path.dirname(os.path.abspath(d)), args[0])
            if not RUN_NAME.fullmatch(os.path.basename(os.path.abspath(d))):
                sys.exit("invalid run folder")
            if args[1:] not in ([], ["--takeover"]):
                sys.exit("bind takes a key, and --takeover")
            if state.get("closed"):
                if state.get("binding") != args[0]:
                    sys.exit(RUN_CLOSED)
                # Still this conversation's, and nothing to restore: the pointer goes on naming its open run.
                print(os.path.abspath(d))
                return
            # `--takeover` is the hooks' word that the user typed /swarm:swarm resume in the taking conversation: without it
            # a stray `read coordinator` from another session took the run, and was compacted for it (seen 2026-12-10).
            # A run at rest is taken the same way, or one whose conversation is gone could never be closed.
            takes = bool(args[1:]) and (bool(state.get("milestone_boundary")) or resting(d, state, posts))
            if state.get("binding") not in (None, args[0]) and not takes:
                sys.exit("another conversation owns this run. A new conversation takes one over with /swarm:swarm resume, "
                         "and only while the run waits at a milestone boundary or rests (its last candidate landed, "
                         "nothing posted since)")
            holder = members[COORDINATOR].get("id")
            if holder and state.get("binding") not in (None, args[0]):
                revoke(state, holder, UNREACHABLE)  # an agent of the conversation that had the run, which this one cannot reach
            state["binding"] = args[0]
            save(d, state)
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            atomic_write(path, os.path.basename(os.path.abspath(d)) + "\n")
            print(os.path.abspath(d))

        elif cmd == "resume" and args and args != ["--budget"]:  # one member stopped by its own budget
            name = known(args[0])
            member = members[name]
            if not member.get("paused"):
                sys.exit("@%s is not paused" % name)
            used, own = used_by(state, member), member_budget(state, member)
            if own and used >= own:
                sys.exit("@%s has used %s of its %s tokens. With the user's word, raise it first: member %s budget=+<tokens>"
                         % (name, f"{used:,}", f"{own:,}", name))
            stop = member_stop(state, member)
            if stop:  # what stops it now, which may be another limit than the one that paused it
                sys.exit("@%s has had %d advisor answers, over the %d each member may have. %s"
                         % (name, advisor_answers(state, member), advisor_limit(state), pause_remedy(name, stop)))
            was_held = is_held(member)
            for key in ("paused", "paused_by", "decision", "held_for"):
                member.pop(key, None)
            ready = readiness(members, posts)
            if was_held and (not member.get("id") or name in ready or unmet(member, members, ready)):
                # Held before it started, after it had reported or while it waits for another: nothing to go on with.
                save(d, state)
                print("@%s is no longer held" % name)
                dispatch_plan(COORDINATOR)  # its READY counts for a candidate again, and may be all the plan waited for
                return
            # Its tool calls were refused, so it stopped mid-work with nothing unread to wake it for.
            return post_message(COORDINATOR, "@%s Your pause is lifted. Go on from where it stopped you." % name,
                                [name], save_roster=True)

        elif cmd in {"pause", "resume"}:
            if cmd == "pause":
                try:
                    rest, decision = decision_args(args)
                except ValueError as error:
                    sys.exit("%s%s" % (error, NOTHING_CHANGED))
                named = held_name(rest, members)
                if named:
                    member = members[known(named)]
                    if named == COORDINATOR or member.get("killed"):
                        sys.exit("@%s cannot be held: %s%s" % (named, "it is retired" if member.get("killed") else
                                                               "to stop the whole run, give a reason that does not begin with a name", NOTHING_CHANGED))
                    reason = " ".join(rest[1:]).strip()
                    if not reason:
                        sys.exit("pause %s takes a reason, and holds that member alone. To pause the run, give a reason that "
                                 "does not begin with a member's name%s" % (named, NOTHING_CHANGED))
                    if member.get("paused") and not is_held(member):
                        sys.exit("@%s is already paused: %s. %s%s" % (named, member["paused"], pause_remedy(named, member), NOTHING_CHANGED))
                    hold(member, reason, decision)
                    print("@%s is held, and the rest of the run goes on: its next tool call is refused, and no candidate is "
                          "prepared with its work. Lift it with resume %s" % (named, named))
                else:
                    hold(state, " ".join(rest).strip() or "by the coordinator", decision)
            else:
                if args == ["--budget"] and state.get("paused") and not budget_pause(state):
                    # The resume that follows a budget raise lifts only what the budget stopped.
                    sys.exit("the run is paused for another reason (%s), which a budget raise does not lift: it stays "
                             "paused until the coordinator resumes it" % state["paused"])
                if state.get("paused_by") == "milestone-boundary":
                    cur_b = state.get("milestone_boundary") or {}
                    sys.exit("the run waits at the boundary after milestone %s: `milestone --next` starts %s. Under "
                             "milestone_compact=on Swarm runs it once the coordinator's conversation is compacted; "
                             "otherwise, or if that compaction fails, the coordinator runs it"
                             % (cur_b.get("accepted", ""), cur_b.get("next", "the next milestone")))
                started_ms = next((m for m in (state.get("milestones") or []) if isinstance(m, dict) and m.get("stage") == "started"), None)
                if started_ms and started_ms.get("budget"):
                    ms_used = total - (started_ms.get("spent_at_start") or 0)
                    if ms_used >= started_ms["budget"]:
                        sys.exit("milestone %s has used %d of its %d tokens: raise it first, milestone %s --raise budget=<tokens>"
                                 % (started_ms["name"], ms_used, started_ms["budget"], started_ms["name"]))
                if over_budget:
                    sys.exit(f"token budget spent ({total} of {budget}){envelope_note(state)}, so the run stays paused. Ask the user for a higher "
                             f"budget; once they name a figure, run limit --raise budget=<tokens>, then resume")
                ready, halted = readiness(members, posts), stopped_mid_work()
                was_paused = state.pop("paused", None)
                state.pop("paused_by", None)
                state.pop("decision", None)
                team = team_of(members)
                if (was_paused and team and not any(member.get("id") for member in team.values())
                        and any(name not in ready and not member.get("paused") for name, member in team.items())):
                    # No member has an address to wake. The pane's resume runs outside a coordinator turn.
                    return post_message(COORDINATOR, "@coordinator The run resumed before anyone started. "
                                        "Continue the existing plan and launch eligible members within the recorded "
                                        "model limits. Swarm handles the advisor automatically.", [COORDINATOR], save_roster=True,
                                        notice="resumed")
                if was_paused and halted:
                    return post_message(COORDINATOR, "%s The run is resumed. Go on from where the pause stopped you."
                                        % " ".join("@" + name for name in halted), halted, save_roster=True)
            save(d, state)

        elif cmd == "kill":  # the user's stop: no precondition, since whatever is open is what the user wants ended
            # `close` retires nobody, so a closed run may still have members at work: they are retired, and the closed
            # board gets no post.
            closed = state.get("closed")
            retired = [name for name, member in members.items() if name != COORDINATOR and not member.get("killed")]
            if closed and not retired:
                print("already closed")
                return
            stop_checks(d, "killed")
            stop_gates(d, state, "killed")
            if not closed:
                judge_last_pass()  # before the members are retired, while the pass is judged as on an open run
            reason = " ".join(args).strip() or "killed by the user"
            for name in retired:
                # The id and the rest stay, so the hooks still know each agent and refuse its tool calls.
                members[name]["killed"] = "1"
                for key in ("wake_claim", "told", "last_nudged_seq", "paused"):
                    members[name].pop(key, None)
            state["closed"] = True
            state.setdefault("killed", reason)
            state.pop("paused", None)
            state.pop("paused_by", None)
            if closed:
                save(d, state)
            else:
                post = {"seq": len(posts) + 1, "agent": COORDINATOR, "text": "SHUTDOWN\nThe user killed the run: " + reason,
                        "time": time.strftime(STAMP), "to": [], "ask": False}
                members[COORDINATOR]["last_read_seq"] = post["seq"]  # nothing is owed on a run nobody will read again
                state["pending_post"] = post  # roster and post land together, as in `replace`
                state["closed_by"] = "user"
                save(d, state)
                append_post(d, post)
                del state["pending_post"]
                save(d, state)
                event(d, "transition", what="closed", by="user")
                record_run(d)
            print("killed: %d member(s) retired, run closed" % len(retired))
            for name in retired:
                if members[name].get("id"):
                    print("@%s %s" % (name, members[name]["id"]))

        elif cmd == "close":
            pol = policy_of(state)
            if pol["close"] == "user" and not (state.get("approved") or {}).get("close"):
                sys.exit("close is the user's under this run's policy: the run stays open for their follow-ups, and they end it by "
                         "typing /swarm-approve close. Report what is done; do not ask them to close it")
            owed = unread(COORDINATOR)
            if owed:
                sys.exit("@coordinator has not read %d post(s) addressed to it, from #%d on. Run: read coordinator, then close"
                         % (len(owed), owed[0]))
            reasons = [a.partition("=")[2].strip() for a in args if a.startswith("--partial=")]
            if len(reasons) != len(args) or len(args) > 1 or (reasons and not reasons[0]):
                sys.exit("close accepts only --partial=REASON, with the reason the run ends with work left undone")
            gaps = open_gaps(members, posts)
            if gaps and not reasons:
                sys.exit("not closed: %s at the context ceiling with scope not covered. Only a report's uncovered field "
                         "closes it (ready --uncovered='[]'): a \"Not covered: none\" line in a report's text "
                         "closes nothing. Either give the rest to a fresh member, briefed on what "
                         "the report lists as not covered (%s), or end the run without it: close --partial=REASON" % (
                             " and ".join("@%s stopped (%s)" % (name, report_label(seq)) for name, seq in gaps),
                             "; ".join("replace %s <new>" % name for name, _ in gaps)))
            if reasons and not gaps:
                sys.exit("--partial is for a run that ends with a scope left unfinished at the context ceiling, and none "
                         "is. Run: close")
            if reasons:
                state.setdefault("partial", {"reason": reasons[0], "gaps": [[name, seq] for name, seq in gaps]})
            stop_checks(d, "killed")  # past every refusal: a close that is refused stops nothing
            stop_gates(d, state, "killed")
            candidate, stale = judge_last_pass()
            already = state.get("closed")
            state["closed"] = True
            state.pop("paused", None)
            state.pop("paused_by", None)
            save(d, state)
            if not already:  # the run's end is the first one: `stats` counts no turn past it
                event(d, "transition", what="closed", by=COORDINATOR)
            record_run(d)
            pass_notes(candidate, stale)

        elif cmd == "export":
            outs = [a.partition("=")[2] for a in args if a.startswith("--out=")]
            if len(outs) != len(args) or (outs and not outs[0]):
                sys.exit("export accepts only --out=PATH")
            path = os.path.abspath(outs[0] if outs else os.path.join(d, "summary.md"))
            # The board tool writes past the Write tool's permission prompt: keep the report in the project or the run.
            # PROJECT/.swarm/RUN, or PROJECT/.swarm/archive/RUN once prune has moved it: the project is above `.swarm`.
            swarm = os.path.dirname(os.path.abspath(d))
            if os.path.basename(swarm) == "archive" and os.path.basename(os.path.dirname(swarm)) == SWARM_DIR:
                swarm = os.path.dirname(swarm)
            real, project = os.path.realpath(path), os.path.dirname(swarm)
            if not any(os.path.commonpath([real, base]) == base for base in map(os.path.realpath, (project, d))):
                sys.exit("export writes only inside the project or the run folder")
            if os.path.isdir(path) or not os.path.isdir(os.path.dirname(path)):
                sys.exit("export writes a file in a folder that exists, and %s is not one" % path)
            ready, tokens = readiness(members, posts), state.get("usage", {}).get("tokens", {})

            def cell(value):
                return str(value).replace("|", "\\|").replace("\n", " ") or "-"

            log, actor = events_of(d), conversation_of(state)
            run_status = "paused: " + state["paused"] if state.get("paused") else "open"
            if state.get("closed"):
                cut = state.get("partial")
                run_status = "closed, partial: " + cell(cut.get("reason", "")) if isinstance(cut, dict) else "closed"
            lines = ["# " + state["title"], "", "Status: %s. %d posts." % (run_status, len(posts)), ""] + closeout(state, posts, log, bool(landed_commit(table_of(d)))) + goals_section(attention(state, posts, d)["goals"], cell) + ["## Team", "",
                     "| Member | Type | Model | Effort | Owns | Ready | Tokens |", "| --- | --- | --- | --- | --- | --- | --- |"]
            authors = {post["agent"] for post in posts}
            usage = state.get("usage", {})
            ran = usage.get("models", {}) if isinstance(usage.get("models"), dict) else {}
            # The coordinator is the conversation itself, on whatever model that was at each step: named from what
            # its steps reported. Seen live: a summary of three Sonnet rows hid that the deploy turn ran on Opus.
            lines.append("| %s |" % " | ".join(cell(v) for v in (
                "@" + COORDINATOR, COORDINATOR, ", ".join(ran.get(COORDINATOR, {})) or "the conversation's", "", "the run",
                "", f"{tokens.get(COORDINATOR, 0):,}")))
            if LEAD in tokens:
                lines.append("| %s |" % " | ".join(cell(v) for v in (
                    "@" + LEAD, "leader", ", ".join(ran.get(LEAD, {})) or "the conversation's", "", "the user's conversation", "", f"{tokens[LEAD]:,}")))
            for name, member in members.items():
                if name != COORDINATOR:
                    # Seen live: members registered and never spawned read as unfinished work with a plain "no".
                    lines.append("| %s |" % " | ".join(cell(v) for v in (
                        "@" + name + (" (retired)" if member.get("killed") else " (paused)" if member.get("paused") else ""),
                        kind_of(member), model_of(member), effort_of(member), member.get("owns") or member.get("paths", ""),
                        # A verifier reports no READY: its verdict is under Verification.
                        "yes" if name in ready else "not started" + (
                            " (retired: %s)" % member["why"] if member.get("killed") and member.get("why") else "")
                        if not (member.get("id") or name in authors)
                        else "" if member.get("role") == "verifier" else "no",
                        f"{used_by(state, member):,}")))
            lines += ["", "Tokens: %s in all%s, %s of them the coordinator's.%s" % (
                f"{total:,}", " of a %s budget%s" % (f"{budget:,}", envelope_note(state)) if budget else "", f"{tokens.get(COORDINATOR, 0):,}",
                f" Outside the budget: {outside:,} of @{actor}'s." if (outside := sum(
                    apart_tokens(state, phase, actor) for phase in (BEFORE, LANDED))) else ""), ""]
            detail = usage.get("detail", {})
            keys = {name: sorted(ks) for name, ks in keys_by_name(members).items()}  # a restarted member's addresses, summed
            if detail:
                # By what started the turn: the table that says which wakes are worth avoiding. `Charged` is what the
                # budget took for the row.
                took = usage.get("charged", {})
                noops = noop_turns(log, actor, detail.get(LEAD, {}))
                lines += ["## Usage", "", "| Member | Type | Wake | %s | Charged | No-op turns |" % " | ".join(DETAIL_COLUMNS), "| --- " * 10 + "|"]
                for name, member in [*members.items(), (LEAD, {})]:
                    rows, took_by = {}, {}
                    for key in keys[name]:
                        for wake, row in detail.get(key, {}).items():
                            rows[wake] = [a + b for a, b in zip(rows.get(wake, [0] * len(DETAIL_COLUMNS)), row)]
                            took_by[wake] = took_by.get(wake, 0) + took.get(key, {}).get(wake, 0)
                    for wake, row in sorted(rows.items()):
                        lines.append("| %s |" % " | ".join(cell(v) for v in (
                            "@" + name, {COORDINATOR: COORDINATOR, LEAD: "leader"}.get(name) or kind_of(member), wake_label(name, wake),
                            *(f"{n:,}" for n in row), f"{took_by[wake]:,}",
                            "%d (%s)" % (noops[name, wake][0], f"{noops[name, wake][1]:,}") if (name, wake) in noops else "")))
                lines.append("")
                if noops:
                    turns, idle = (sum(row[at] for row in noops.values()) for at in (0, 1))
                    lines += [f"No-op turns: {turns} coordinating turn(s) decided and relayed nothing, {idle:,} tokens in all.", ""]
                lines += apart_lines(state) + pre_run_line(log, actor)
            lines += model_lines(log, members, keys, ran, cell)
            # The advisor answers on its own model, inside a member's step: no roster row and no family limit of the
            # run's covers it unless it is counted and shown here.
            lines += advisor_lines(log, members, cell)
            lines += compaction_lines(log, cell, actor) + refusal_lines(log, cell)
            lines += ["## Verification", ""]
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    candidate = json.load(f)
            except (OSError, ValueError):
                candidate = None
            if isinstance(candidate, dict):
                passed = candidate.get("verified_by") and not candidate.get("accepted")
                stale = passed and stale_pass(d, candidate, bool(state.get("closed")))
                verdict_line = "not passed"
                if candidate.get("accepted"):
                    verdict_line = "accepted"
                elif stale:
                    verdict_line = "passed earlier, now stale: %s; verified by @%s" % (stale, candidate["verified_by"])
                elif passed:
                    import verify  # late: verify.py imports this module
                    owed = verify.owed_passes(members, posts, candidate, policy_of(state))
                    verdict_line = "passed, verified by @%s%s" % (candidate["verified_by"], "; " + verify.owed_note(owed) if owed else
                                                                      "; its final checks have not passed" if final_owed(candidate) else "")
                lines.append("Candidate %s (%s%s), %s: %s." % (
                    candidate.get("candidate"), candidate.get("mode"),
                    ", partial: " + ", ".join("@" + n for n in candidate.get("members", [])) if candidate.get("partial") else "",
                    candidate.get("commit") or candidate.get("digest"), verdict_line))
                if candidate.get("allowed"):
                    lines.append("The coordinator allowed these past the diff guards: %s." % "; ".join(map(str, candidate["allowed"])))
                if candidate.get("waived"):
                    lines.append("Waived as failing on the base in the same way: %s." % "; ".join(map(str, candidate["waived"])))
            else:
                lines.append("No candidate was prepared.")
            lines += ["", "## Transcript", ""]
            for p in posts:
                lines += ["### #%d %s @%s -> %s" % (p["seq"], p["time"].replace("T", " ")[:19], p["agent"],
                                                    " ".join("@" + t for t in p["to"]) or "-"), ""]
                lines += ["> " + line if line else ">" for line in body_lines(p["text"])] + [""]
            if log:
                # Every board command, post, wake decision and advisor call in the order it happened. Step charges are
                # left to the file: one line each there, with what the step read, wrote and held. A turn's end is one of
                # them, which is why the count is of step charges and not of model answers.
                steps = sum(1 for entry in log if entry["kind"] == "step")
                lines += ["## Timeline", "", "From `%s` in the run folder, which also holds %d step charge(s), one a line." % (EVENTS_FILE, steps), ""]
                for entry in log:
                    # `refused` lines are grouped in `## Refusals`, printed whenever any exist. `render` is the pane's
                    # own count, one line a second, read in the file and never part of the run's story, as `heartbeat` is the
                    # poll's, and `scroll` the person's own hand on the pane. `turn-over` is beside the `rearm` that wrote it.
                    if entry["kind"] not in {"step", "refused", "render", "heartbeat", "turn-over", "scroll"}:
                        rest = {key: value for key, value in entry.items() if key not in {"time", "kind"} and value not in ("", None, [])}
                        lines.append("- %s `%s` %s" % (entry["time"][11:19], entry["kind"], cell(", ".join(
                            "%s=%s" % (key, timeline_value(key, value)) for key, value in rest.items()))))
                lines.append("")
            atomic_write(path, "\n".join(lines))
            print(path)

        elif cmd == "status":
            status = " (paused)" if state.get("paused") else ""
            if state.get("closed"):
                status = " (closed)"
            print("%s: %d posts%s" % (state["title"], len(posts), status))
            if total or budget:
                amount = f"{total} of {budget}" if budget else str(total)
                print(f"Usage: {amount} tokens{envelope_note(state)}")
            print(budget_line(state))
            if state.get("estimate"):
                print(f"estimate: this team is expected to spend {state['estimate']:,} tokens"
                      + (", more than the budget" if state["estimate"] > budget_bound(state) else ""))
            waits = checks_wait(state, posts, d)
            if waits:
                print(waits)
            for name, m in members.items():
                mine = [p["seq"] for p in posts if p["agent"] == name]
                extra = " ".join("%s=%s" % kv for kv in m.items() if not kv[0].startswith("last_") and kv[0] not in {"wake_claim", "told", "synced_deps", "start", "tested", "delivered", "clipped", "refusal"})
                print("  @%-14s last post %-5s unread mentions %d  %s" % (name, "#%d" % mine[-1] if mine else "-", len(unread(name)), extra))
            edges = Counter((p["agent"], n) for p in posts for n in p["to"])
            for (a, b), count in edges.most_common():
                print("  @%s -> @%s x%d" % (a, b, count))

        else:
            sys.exit(USAGE)
