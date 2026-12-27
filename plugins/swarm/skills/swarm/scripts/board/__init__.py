"""The board engine: numbered posts, @mentions, the roster and the candidate on the table.

What verify.py and the tests read off `board` is re-exported here; a module of the package imports from the module that
defines a name, never from here. `board.py` beside this folder is the entry point.

Each module imports only from those before it: text, journal, slices, roster, lease, budget, posts, commits, wakes, candidate, store,
waiters, handover, team, goals, triage, metrics, history, pace, commands. verify.py imports this package, so a module takes verify inside a function.
"""
import sys

# As in board.py: `import board` from verify.py or a test must not write __pycache__ into the plugin folder either.
sys.dont_write_bytecode = True

from common import path_covers  # noqa: E402

from .budget import DEFAULT_BUDGET, allocation, budget_bound, budget_usage, cold_wake, decision_args, decision_of, heavy, held_name, is_held, parse_tools_detail, usage_key
from .candidate import (
    FAILING, GATE_RUNNING_PREFIX, JSON_EXT, checks_running, gate_file, gate_has_slot, gate_waiter_running, held_verifiers,
    landing_candidate, open_gates, rerun_no_owner, resting, route_of, running_record, sameness_measured, start_note, superseded_checks,
    TEST_FILE, TURN_FILES, table_of, verifier_gone, waiter_running,
)
from .commands import ARG_COUNTS, close_by_policy, main, peeked_line
from .commits import commit_before, is_ancestor, predecessor_work, project_is_repo, withdrawn_in, work_apart
from .goals import unsettled
from .handover import handover_due, handover_next_check, land_milestone, retire_milestone_members, write_handover
from .journal import (
    COORDINATOR, EVENTS_FILE, LEAD, RUN_NAME, SHARED_LOCK, append_post, event, events_of, is_post, load_state, lock_held, private,
)
from .metrics import (
    accepted_units, cold_step, cold_steps, context_ledger, held_band, peak_held_share, priced_loops, verifier_rework, warm_over_ttl,
)
from .posts import (
    ANSWERS, CAUSES, KIND_WORDS, OUTCOMES, RULINGS, answers_of, edges, idle_complete, journal_view,
    latest_reports, ledger, readiness, rejected, rework, rulings_in, unaddressed_gaps, coverage_note, verdict_word,
)
from .roster import (
    CONTEXT_STOP, DEFAULTS, LATEST, MEMBER_CAP, POLICY, POLICY_TAIL, accept_policy, assigned, assignment_start,
    briefed, claims, context_stop, dependencies, detached, gate_on, hooks_start, landed_commit, may_have_written, member_generation, open_gaps,
    own_report, planned, policy_of, sized_effort, successor, targets, validate_member, writes,
)
from .store import load, save
from .text import REPORT_WORD, SHELL_SPAN, SHELL_WITH, fenced, shown, unfenced, unquoted
from .triage import attention, next_action
from .waiters import end_gate, foreign_group, gate_event, queue_checks, stop_gate
from .wakes import (
    SUPPRESSED_EVENTS, SUPPRESSED_FILE, WAKE_ATTEMPTS, available_to_act, can_receive_turn, fail_owned,
    ready_successor, record_suppressed, rejects_ready, suppression_of, wakes_coordinator, wakes_lead,
)

# Every name above is a re-export: listed, so a linter does not read them as unused imports.
__all__ = [
    "DEFAULT_BUDGET", "ANSWERS", "ARG_COUNTS", "CAUSES", "CONTEXT_STOP", "COORDINATOR", "DEFAULTS", "EVENTS_FILE", "FAILING", "LEAD",
    "GATE_RUNNING_PREFIX", "JSON_EXT", "KIND_WORDS", "LATEST", "MEMBER_CAP", "OUTCOMES", "POLICY", "POLICY_TAIL",
    "REPORT_WORD", "RULINGS", "RUN_NAME", "SHARED_LOCK", "TURN_FILES", "may_have_written", "SHELL_SPAN", "SHELL_WITH", "SUPPRESSED_EVENTS",
    "SUPPRESSED_FILE", "WAKE_ATTEMPTS", "accept_policy", "accepted_units", "allocation", "answers_of",
    "append_post", "assigned", "assignment_start", "attention", "available_to_act", "briefed",
    "budget_bound", "budget_usage", "can_receive_turn", "checks_running", "claims", "close_by_policy", "cold_step", "cold_steps",
    "cold_wake", "commit_before", "context_ledger", "context_stop", "decision_args", "decision_of", "dependencies", "detached", "edges", "end_gate",
    "event", "events_of", "fail_owned", "fenced", "foreign_group", "gate_event", "gate_file", "gate_has_slot", "gate_on",
    "gate_waiter_running", "handover_due", "handover_next_check", "heavy", "held_band", "held_name", "held_verifiers",
    "hooks_start", "idle_complete", "is_ancestor", "is_held", "is_post", "journal_view", "land_milestone", "landed_commit", "latest_reports",
    "ledger", "load", "load_state", "lock_held", "main", "member_generation", "next_action", "open_gaps",
    "open_gates", "own_report", "parse_tools_detail", "path_covers", "peak_held_share", "peeked_line", "planned",
    "policy_of", "predecessor_work", "priced_loops", "private", "project_is_repo", "queue_checks", "readiness", "ready_successor",
    "record_suppressed", "rejected", "rejects_ready", "rerun_no_owner", "resting", "retire_milestone_members",
    "rework", "route_of", "rulings_in", "running_record", "sameness_measured", "save", "shown", "sized_effort",
    "start_note", "stop_gate", "successor", "superseded_checks", "suppression_of", "table_of", "targets",
    "unaddressed_gaps", "unfenced", "unquoted", "unsettled", "coverage_note", "usage_key", "validate_member", "verdict_word", "verifier_gone",
    "verifier_rework", "waiter_running", "wakes_coordinator", "wakes_lead", "warm_over_ttl", "withdrawn_in", "work_apart",
    "write_handover", "writes",
]
