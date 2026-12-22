"""The board engine: numbered posts, @mentions, the roster and the candidate on the table.

What verify.py and the tests read off `board` is re-exported here; a module of the package imports from the module that
defines a name, never from here. `board.py` beside this folder is the entry point.

Each module imports only from those before it: text, journal, roster, budget, posts, commits, wakes, candidate, store,
waiters, handover, triage, metrics, commands. verify.py imports this package, so a module takes verify inside a function.
"""
from common import path_covers

from .budget import allocation, budget_usage, cold_wake, heavy, parse_tools_detail, usage_key
from .candidate import (
    FAILING, GATE_RUNNING_PREFIX, JSON_EXT, checks_running, gate_file, gate_waiter_running, held_verifiers,
    open_gates, rerun_no_owner, resting, route_of, running_record, sameness_measured, start_note, superseded_checks,
    table_of, verifier_gone, waiter_running,
)
from .commands import ARG_COUNTS, close_by_policy, main, peeked_line
from .commits import commit_before, is_ancestor, predecessor_work, project_is_repo, withdrawn_in, work_apart
from .handover import handover_due, handover_next_check, land_milestone, retire_milestone_members, write_handover
from .journal import (
    COORDINATOR, EVENTS_FILE, SHARED_LOCK, append_post, event, events_of, is_post, load_state, lock_held, private,
)
from .metrics import (
    accepted_units, cold_step, cold_steps, context_ledger, held_band, peak_held_share, verifier_rework, warm_over_ttl,
)
from .posts import (
    ANSWERS, CAUSES, KIND_WORDS, OUTCOMES, RULINGS, answers_in, answers_of, edges, idle_complete, journal_view,
    latest_reports, ledger, readiness, rejected, rework, rulings_in, unaddressed_gaps, verdict_word,
)
from .roster import (
    CONTEXT_STOP, DEFAULTS, LATEST, MEMBER_CAP, POLICY, POLICY_TAIL, accept_policy, assigned, assignment_start,
    briefed, claims, context_stop, dependencies, detached, gate_on, landed_commit, member_generation, open_gaps,
    own_report, planned, policy_of, sized_effort, successor, targets, validate_member, writes,
)
from .store import load, save
from .text import QUESTION, REPORT_WORD, SHELL_SPAN, SHELL_WITH, asks, fenced, shown, unfenced, unquoted
from .triage import attention, next_action
from .waiters import end_gate, foreign_group, gate_event, queue_checks, stop_gate
from .wakes import (
    SUPPRESSED_EVENTS, SUPPRESSED_FILE, WAKE_ATTEMPTS, available_to_act, can_receive_turn, fail_owned,
    ready_successor, record_suppressed, rejects_ready, suppression_of, wakes_coordinator,
)
