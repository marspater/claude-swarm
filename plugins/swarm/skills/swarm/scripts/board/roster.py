"""The members and what the roster says of them: policy, profiles, paths, dependencies, milestones, assignments."""
import contextlib
import json
import math
import os
import re
import stat
import sys
from typing import Collection, Iterable, Iterator

from common import path_covers

from .journal import BIND_KEY, COORDINATOR, LOCK_FILE, REPORT_KINDS, SWARM_DIR, event, is_handback, logged_args
from .text import NAME, mentions, shown

AGENT_STATE = ("wake_claim", "last_nudged_seq", "told", "delivered", "clipped", "tested", "held", "last_step_at", "room_told")  # what one agent read, was told, holds and last stepped: not its successor's
ROOM_SHARE = 0.75  # of its context stop and of each budget set: below it an investigator still has room to go on


def briefed(post):
    """The members POST briefs, [] when none: its `brief` field, as `post --brief=NAME[,NAME]` sets it
    (tests/parity.json `brief`, as a comma list)."""
    return [n for n in post.get("brief", "").split(",") if n]


@contextlib.contextmanager
def member_logged(d, args):
    """The `member` command's line in the debug log, written as it ends, under the board's lock: with `widened: true`
    when the handler sets it in the dict this yields, which it does only past its last refusal. A refused one is
    logged too."""
    told = {}
    try:
        yield told
    finally:
        event(d, "command", command="member", args=logged_args("member", args), **({"widened": True} if told.get("widened") else {}))


def widens(previous, member, changes):
    """Whether a `member` command's CHANGES add to the paths= of a member whose agent was running (PREVIOUS, its entry
    before; MEMBER, after): a claim on a path none of its stored claims covers, or none left at all, which claims the
    whole project. A new agent (another id= in the same command), or a member that claimed nothing before, is no widening."""
    old, new = claims(previous), claims(member)
    if not previous.get("id") or changes.get("id", previous["id"]) != previous["id"] or "paths" not in changes or not old or member.get("killed"):
        return False
    return not new or any(not any(path_covers(claim, path) for claim in old) for path in new)


def narrows(previous, member, changes):
    """Whether a `member` command's CHANGES do nothing but take away some of the paths= that PREVIOUS, its entry before,
    held. No paths left claims the whole project, and one on call goes back to work on any change: neither narrows."""
    return (changes.keys() <= {"paths", "apart"} and previous.get("on_call") != "1" and bool(claims(member))
            and member.get("lines") == previous.get("lines") and all(own_claim(previous, path) for path in claims(member)))


def hold_milestones(state):
    """Derive member.milestone_held from state.milestones so it never drifts across saves."""
    milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else None
    members = state.get("members") if isinstance(state.get("members"), dict) else {}
    if not milestones:
        for member in members.values():
            if isinstance(member, dict):
                member.pop("milestone_held", None)
        return
    started = {m.get("name") for m in milestones if isinstance(m, dict) and m.get("stage") == "started"}
    for name, member in members.items():
        if name != COORDINATOR and isinstance(member, dict):
            hold_member(member, started)


def hold_member(member, started):
    """Set or clear MEMBER's milestone_held: a live member whose milestone is not among STARTED is held."""
    ms = member.get("milestone")
    if not member.get("killed") and ms and ms not in started:
        member["milestone_held"] = "1"
    else:
        member.pop("milestone_held", None)


def keeps_accepted_milestone(member: "dict[str, object]", state: "dict[str, object]") -> bool:
    """Whether a successor that inherits MEMBER's milestone could never start: that milestone was accepted, so
    `hold_member` holds the successor for good and the spawn hook refuses it."""
    milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else []
    named = member.get("milestone")
    return bool(named) and any(isinstance(m, dict) and m.get("name") == named and m.get("stage") == "accepted"
                               for m in milestones)


def put_in_place(names: "list[str]", state: "dict[str, object]") -> str:
    """What puts a member in the place of the retired NAMES: `replace` of one whose successor can start, else a member
    of its own, since a replacement keeps the accepted milestone its predecessor was retired with."""
    members = state["members"]
    plain = [name for name in names if not keeps_accepted_milestone(members[name], state)]
    if plain:
        return "register a member for it (member NAME …) or replace one (replace %s NEW)" % plain[0]
    return ("register a member for it (member NAME …); a replacement would keep @%s's accepted milestone and never "
            "start" % names[0])


def milestone_refusal(name, ms_name, role, has_id, milestones):
    """Why member NAME (ROLE, with an agent id when HAS_ID) may not take milestone MS_NAME, or None."""
    if not ms_name:
        return "milestone= cannot be empty for a worker while milestones exist" if milestones and role == "worker" else None
    target = next((m for m in milestones if isinstance(m, dict) and m.get("name") == ms_name), None)
    if target is None or target.get("stage") == "accepted":
        return "milestone %s does not exist or was already accepted" % ms_name
    if has_id and target.get("stage") != "started":
        return "@%s has an agent id and cannot move to milestone %s (stage %s)" % (name, ms_name, target.get("stage"))
    return None


CROSSED_MILESTONES = "a later milestone waits for the earlier one by itself: drop depends="


def crosses_milestones(name, members, dependents=True):
    """Whether NAME waits for a member of another milestone, or (DEPENDENTS) a live member of another waits for it."""
    ms = members[name].get("milestone")
    if not ms:
        return False
    if any(members.get(dep, {}).get("milestone") != ms for dep in dependencies(members[name]) if dep in members):
        return True
    return dependents and any(other != name and not entry.get("killed") and name in dependencies(entry)
                              and entry.get("milestone") != ms for other, entry in members.items())


def held_refusal(state, name, member):
    """The refusal for an agent id on held member NAME."""
    cur_ms = next((m.get("name") for m in (state.get("milestones") or []) if m.get("stage") == "started"), "current")
    return ("@%s belongs to milestone %s, which starts once milestone %s is accepted, its commit has landed and "
            "`milestone --next` has run" % (name, member.get("milestone"), cur_ms))


def set_reviews(member, asked, members):
    """Set MEMBER's reviews= to ASKED, as `member` and `replace` take it: registered active non-consultant workers or all, on a verifier."""
    asked = list(dict.fromkeys(n.strip().lstrip("@").lower() for n in asked.split(",") if n.strip()))
    if asked and member.get("role") != "verifier":
        sys.exit("reviews= is a verifier's: it names the workers whose READY it reviews as each arrives")
    unknown = [n for n in asked if n != "all" and (n not in members or members[n].get("role") != "worker")]
    if unknown:
        sys.exit("reviews= takes registered workers, or all, and not " + ", ".join("@" + n for n in unknown))
    retired = [n for n in asked if n != "all" and members[n].get("killed") == "1"]
    if retired:
        sys.exit("reviews= cannot name retired member(s): " + ", ".join("@" + n for n in retired))
    consultants = [n for n in asked if n != "all" and members[n].get("consult") == "1"]
    if consultants:
        sys.exit("reviews= cannot name consultant(s): " + ", ".join("@" + n for n in consultants))
    member["reviews"] = ",".join(asked)
    if not asked:
        member.pop("reviews", None)


# Detached checks (0.5.0). The plan's checks run in a waiter of their own (`checks --owed`) once a candidate is
# prepared, outside every model turn. The outcome is the candidate's `check` in verification.json: the board writes
# `queued` and the ends it causes itself (killed, superseded, crashed, spawn-error), verify.py `checks` the rest.
POLICY = {
    "detached_checks": (("on", "off"), "on"),
    "gate": (("on", "off"), "off"),
    # How many of the run's gates run their commands at once; `auto` reads this machine's CPUs (`candidate.gate_slots`).
    "gate_slots": (("auto", *map(str, range(1, 17))), "auto"),
    "wake_on_ready": (("on", "off"), "off"),
    "wake_on_turn_end": (("on", "off"), "off"),
    "wake_on_note": (("on", "off"), "off"),
    # On in a new run: each of the three coordinator turns that held a `grant` in a measured run cost 20k to 60k tokens.
    "auto_grant": (("on", "off"), "on"),
    "protected": (None, ""),
    "accept": (("user", "coordinator", "preapproved"), "coordinator"),
    # A new run is the user's to close: one the coordinator closed after its commit left a follow-up nothing to go on
    # with but a new team reading from zero (seen 2026-12-07: 610k tokens of member context dropped at the close).
    "close": (("user", "coordinator", "preapproved"), "user"),
    "handover": (("on", "off"), "on"),
    # On in a new run since the measurement `handover_due` names: a member woken with its cache gone bought 100k to 220k
    # of context again, 5 to 10% of each build run recorded.
    "auto_handover": (("on", "off"), "on"),
    "context_cap": (None, ""),
    "milestone_compact": (("on", "off"), "off"),
    # A verifier is fresh for each candidate: one that gave a fail or blocked verdict is retired and a successor slot
    # registered in its place, started only once the next candidate is actionable. Off until a measured run says it
    # saves (0.8.0 Phase 4): on, it retires a verifier the rework rounds used to keep, and every run's loop changes.
    "fresh_verifier": (("on", "off"), "off"),
    # A pass whose verifier did not confirm that each fix's new test reaches the changed code is refused (`verdict`).
    "require_guarded": (("on", "off"), "off"),
    # The hooks start a plain worker, a verifier or a handover's successor that can act (`hooks_start`) instead of waking the
    # coordinator to: such wakes cost 124,840 tokens in the run of 2026-12-24. On since a live run (tests/live_canary.py
    # `handover`): a worker handed over at 140,590 tokens held, and the hooks started its successor two seconds after it
    # was registered, in a run of 254,266 tokens. A verifier started by the hooks has not been seen live.
    "auto_spawn": (("on", "off"), "on"),
    # The fails a piece may get since its last pass before the run pauses, whatever defects they name: one above the
    # pause for a defect that comes back (triage.py REWORK_PAUSE), which so fires first.
    "rework_cap": (("2", "3", "4", "5", "6", "7", "8", "9"), "4"),
    # A candidate passes only when each verifier at work gave a pass of its own (`verify.owed_passes`), not on the first.
    "each_verifier": (("on", "off"), "off"),
    # A verifier on a lower model family than a writer it reviews (`writer_above`): attention says so, and under `match` its
    # next slot is registered on that writer's family. Warns alone until a run shows the match pays: one verifier costs
    # 0.3 to 1.3 million tokens.
    "verifier_tier": (("warn", "match"), "warn"),
    # The model steps a member may take with no post and no edit before it is asked where it stands; as many again hold it
    # for the coordinator (`budget.stalled`). The longest such stretch of five recorded runs was 31. A named set, so a
    # figure too low to work under cannot be typed.
    "stall_steps": (("off", "20", "30", "40", "60", "80", "120", "160"), "40"),
    # The context the hooks compact the coordinator's conversation at, when the model's window allows no lower one: unset
    # reads as their own floor (hooks/register.tsx HEAVY_CONVERSATION), so a run may raise it and no run need set it.
    "compact_at": (None, ""),
    # The seconds one check may take, the user's own figure over every other: unset reads as twice the command's slowest
    # recorded pass (pace.py). Seen 2026-12-25: checks took 75 of 319 minutes, and nothing ended or named a slow one.
    "check_timeout": (None, ""),
    # The seconds an attempt's checks may take before the leader is told, once. It ends nothing.
    "checks_notice": (None, ""),
    # A check that fails leaves the ones still to run unrun, for the candidate cannot pass any more. Off runs them all.
    "stop_on_failure": (("on", "off"), "on"),
    # Who coordinates: the user's conversation, or an agent of its own whose id the coordinator's entry then holds.
    "coordinator": (("session", "agent"), "session"),
}
CONTEXT_CAP = re.compile(r"[1-9]\d{4,6}", re.ASCII)
CAP_OFF = "off"  # `context_cap=off`, stored as the word: no cap, and no default stop for a writer either
# The policy keys that hold a token figure, written as the count or "" for none. Mirrors hooks/roster.ts TOKEN_POLICY.
TOKEN_POLICY = ("context_cap", "compact_at")
# The policy keys that hold seconds, written as the count or "" for none. Mirrors hooks/roster.ts SECONDS_POLICY.
SECONDS_POLICY = ("check_timeout", "checks_notice")
# 1 to 99999 with no leading zero: "900" is taken, "0", "09" and "1.5" are not.
# https://regex101.com/?flavor=python&regex=%5B1-9%5D%5Cd%7B0%2C4%7D&testString=900%0A0%0A09%0A1.5
SECONDS_FIGURE = re.compile(r"[1-9]\d{0,4}", re.ASCII)
FIGURE_POLICY = (*TOKEN_POLICY, *SECONDS_POLICY)
# The lowest `compact_at` a run may name: a coordinator holds more than this straight after a compaction, so a lower
# trigger owes a new one at every turn end and the diet becomes a loop. Mirrors hooks/roster.ts COMPACT_FLOOR.
COMPACT_FLOOR = 50000
# Set by `init` alone. `accept` and `close` are the user's terms; `coordinator` decides who may write to the board.
INIT_ONLY_POLICY = {"accept", "close", "coordinator"}
POLICY_ARG = re.compile(r"(%s)=(\S*)" % "|".join(POLICY))
POLICY_TAIL = re.compile(r"(?<!\S)(%s)=(\S*)\Z" % "|".join(POLICY))
INIT_TAIL = re.compile(r"(?<!\S)(%s)=(\S*)\Z" % "|".join([*POLICY, "budget_envelope"]))  # what may follow `init`'s title
PROTECTED_ROOT_SEGMENTS = {".git", ".github", SWARM_DIR}
PROTECTED_BASENAMES = {"claude.md", "agents.md"}
PROTECTED_ROOT_FILES = {
    "package.json", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "yarn.lock",
    "bun.lock", "bun.lockb", "pyproject.toml", "poetry.lock", "uv.lock", "pipfile", "pipfile.lock",
    "cargo.toml", "cargo.lock", "package.swift", "package.resolved", "go.mod", "go.sum", "go.work",
}


def policy_of(state):
    """Full policy dict for STATE: stored value first if valid, else the default."""
    stored = state.get("policy") if isinstance(state, dict) and isinstance(state.get("policy"), dict) else {}
    resolved = {key: policy_value(key, allowed, default, stored.get(key)) for key, (allowed, default) in POLICY.items()}
    if resolved.get("handover") != "on":
        resolved["context_cap"] = ""
        resolved["auto_handover"] = "off"
    return resolved


def below_compact_floor(key, val):
    """Whether VAL, a token count for KEY, sits under the floor `compact_at` keeps (`COMPACT_FLOOR`)."""
    return key == "compact_at" and int(val) < COMPACT_FLOOR


def figure_policy_value(command, key, val):
    """VAL for policy KEY, one of FIGURE_POLICY, as COMMAND (`init` or `limit`) takes it: `off` clears it ("" at init, None at limit), save
    for `context_cap`, which keeps the word: a run that names none has a writer's default stop, and `off` removes that. A
    count out of range or under the key's floor is refused by name, and only `compact_at` keeps a floor."""
    if val == "off" and key == "context_cap":
        return CAP_OFF
    if val == "off":
        return "" if command == "init" else None
    if key in SECONDS_POLICY:
        if not SECONDS_FIGURE.fullmatch(val):
            sys.exit("%s: %s is a count of seconds from 1 to 99999, or off" % (command, key))
        return val
    if not CONTEXT_CAP.fullmatch(val) or below_compact_floor(key, val):
        sys.exit("%s: %s is a token count of %d to 9999999, or off"
                 % (command, key, COMPACT_FLOOR if key == "compact_at" else 10000))
    return val


def policy_value(key, allowed, default, val):
    """Stored VAL for policy KEY when valid, else DEFAULT."""
    if key in SECONDS_POLICY:
        valid = isinstance(val, str) and bool(SECONDS_FIGURE.fullmatch(val))
    elif key in TOKEN_POLICY:
        valid = isinstance(val, str) and (bool(CONTEXT_CAP.fullmatch(val)) and not below_compact_floor(key, val)
                                          or key == "context_cap" and val == CAP_OFF)
    elif allowed is None:
        valid = isinstance(val, str)
    else:
        valid = val in allowed
    return val if valid else default


def cap(state):
    """Configured context_cap as int, or None when unset, `off` or handover is off."""
    return cap_in(policy_of(state))


def cap_in(policy):
    """The context_cap figure POLICY, as `policy_of` resolves it, names, or None."""
    val = policy.get("context_cap", "")
    return int(val) if CONTEXT_CAP.fullmatch(val) else None


ACCEPT_ORDER = {"user": 0, "coordinator": 1, "preapproved": 2}


def accept_policy(state):
    """Stricter of policy.accept and the active milestone's accept. Mirrors hooks/roster.ts acceptPolicy."""
    base = policy_of(state)["accept"]
    milestones = state.get("milestones") if isinstance(state, dict) and isinstance(state.get("milestones"), list) else []
    boundary = state.get("milestone_boundary") if isinstance(state, dict) and isinstance(state.get("milestone_boundary"), dict) else None
    active = None
    if boundary and boundary.get("accepted"):
        active = next((m for m in milestones if isinstance(m, dict) and m.get("name") == boundary["accepted"]), None)
    else:
        active = next((m for m in milestones if isinstance(m, dict) and m.get("stage") == "started"), None)
    m_accept = active.get("accept") if isinstance(active, dict) else None
    if m_accept in ACCEPT_ORDER and ACCEPT_ORDER[m_accept] < ACCEPT_ORDER.get(base, 1):
        return m_accept
    return base


def landed_commit(candidate):
    """Return the landed commit of an accepted candidate dict, else None/False."""
    return isinstance(candidate, dict) and candidate.get("accepted") and (candidate.get("landed") or candidate.get("commit"))


def context_stop(kind, policy):
    """Token ceiling for KIND under POLICY, as `policy_of` resolves it, or None. Mirrors hooks/roster.ts contextStop.

    A cap can only lower a read-only member's stop. For a writer it replaces the default, which holds only where the
    engine hands the rest to a successor: with `auto_handover` off a writer would stop and nobody take it on. Seen
    2026-12-24: two writers spent 1.42M tokens in the steps they took at 200k or more."""
    if kind == "verifier":
        return VERIFIER_STOP  # no context_cap lowers it
    named = cap_in(policy)
    if kind in READ_ONLY:
        return CONTEXT_STOP if named is None else min(CONTEXT_STOP, named)
    if named is not None or policy.get("context_cap") == CAP_OFF:
        return named
    return CONTEXT_STOP if policy.get("handover") == "on" and policy.get("auto_handover") == "on" else None


def clean_protected(raw):
    """Normalise a comma-separated protected= policy value."""
    cleaned = []
    for item in raw.split(","):
        token = item.strip()
        if not token:
            continue
        if token.startswith("/") or any(c in token for c in ("\n", "\r", "\0", "\\")):
            raise ValueError("protected= takes relative paths or globs, separated by commas")
        parts = [seg for seg in token.split("/") if seg not in ("", ".")]
        if ".." in parts or not parts:
            raise ValueError("protected= takes relative paths or globs, separated by commas")
        cleaned.append("/".join(parts))
    return ",".join(dict.fromkeys(cleaned))


def is_protected(path, policy):
    """Whether project-relative PATH matches the built-in protected set or policy.protected."""
    low = path.lower()
    first, _, _ = low.partition("/")
    if first in PROTECTED_ROOT_SEGMENTS or first.startswith(".claude"):
        return True
    if os.path.basename(low) in PROTECTED_BASENAMES:
        return True
    if "/" not in low and (low in PROTECTED_ROOT_FILES or low.endswith(LOCK_FILE)):
        return True
    extra = policy.get("protected", "")
    return any(entry and policy_protects(entry, path, low) for entry in (extra.split(",") if extra else ()))


def policy_protects(entry, path, low):
    """Whether one policy.protected ENTRY, a glob or a path, covers PATH (LOW is its lower case)."""
    import fnmatch
    if any(c in entry for c in "*?["):
        return fnmatch.fnmatchcase(low, entry.lower())
    return path_covers(entry, path)


AUTO_GRANT_MAX = 35  # the most files one request may name and still be granted with no coordinator
GRANT_FAULTS = {  # why a path is not granted (`grant_fault`), in the words the manual `grant` refuses it with
    "outside": "leads outside the project", "not-a-file": "is no regular file or folder, or lies under something that is no folder"}


def grant_fault(project: str, path: str, policy: dict, allow_protected: bool = False) -> "str | None":
    """Why PATH, relative to the folder PROJECT, cannot be granted, or None: "protected", "outside", "link" or "not-a-file".
    It may be a file still to be made: its nearest ancestor there is, found without following a link, is then judged in its
    place, so a dangling link or a file used as a folder is no way through. Real paths are compared on both sides.
    ALLOW_PROTECTED is the coordinator's own `grant`, which may also name a folder or a path reached by a link inside the
    project: the engine grants neither, since a link gives a protected or claimed file a second name."""
    if not allow_protected and is_protected(path, policy):
        return "protected"
    root = os.path.realpath(project)
    full = nearest = os.path.join(root, path)
    while not os.path.lexists(nearest):
        nearest = os.path.dirname(nearest)
    real = os.path.realpath(nearest)
    if os.path.commonpath([root, real]) != root:
        return "outside"
    if real != nearest and not allow_protected:
        return "link"
    is_there = nearest == full
    fits = (is_there and os.path.isfile(full)) or ((allow_protected or not is_there) and os.path.isdir(nearest))
    return None if fits else "not-a-file"


def file_claims(member: dict) -> "list[str]":
    """The claims of MEMBER's the engine granted as single files (`files`, beside `paths`): each covers that one file,
    never what lies under its name, so a file a writer turns into a folder gives it nothing more. The write hook
    holds a write to it (`repositoryRefusal`); the coordinator's `grant` of the same path makes it an ordinary claim."""
    return [path for path in str(member.get("files") or "").split(",") if path]


def own_claim(member: dict, path: str) -> "str | None":
    """The claim of MEMBER's that covers PATH, or None: one granted as a single file covers itself alone, for its holder
    and against the others. The twin of the hooks' `ownClaim` (tests/parity.json `own_claim`)."""
    single = file_claims(member)
    return next((c for c in claims(member) if path_covers(c, path) and (c not in single or path_covers(path, c))), None)


def auto_grant(project: str, name: str, needs: "list[str]", members: dict, policy: dict) -> "tuple[list[str], tuple[str, str] | None]":
    """(the files NAME's request for NEEDS is granted, None), or ([], (the path refused, why)): all of them or none."""
    if len(needs) > AUTO_GRANT_MAX:
        return [], (needs[0], "too-many")
    if not claims(members[name]):
        return [], (needs[0], "not-writer")
    files = []
    for raw in needs:
        path = "/".join(part for part in raw.split("/") if part not in ("", "."))
        fault = request_fault(project, name, raw, path, members, policy)
        if fault:
            return [], (raw, fault)
        files.append(path)
    return list(dict.fromkeys(files)), None


def request_fault(project: str, name: str, raw: str, path: str, members: dict, policy: dict) -> "str | None":
    """Why the engine does not grant NAME the one path it asked for as RAW (PATH, cleaned), or None."""
    if raw.startswith("/") or ".." in raw.split("/") or not path:
        return "broad"
    if any(c in raw for c in "*?["):
        return "pattern"
    # A name with a slash after it asks for a folder, which nothing on disk shows while it is still to be made.
    fault = "not-a-file" if raw.endswith("/") else grant_fault(project, path, policy)
    if fault:
        return fault
    if any(other not in (name, COORDINATOR) and writes(entry) and (own_claim(entry, path) or any(path_covers(path, c) for c in claims(entry)))
           for other, entry in members.items()):
        return "claimed"
    if any(other != name and known == "on call" for other, known in handlers(members, path)):
        return "on-call"  # whoever knows it answers a question about it: only the coordinator gives it to another
    return None if own_claim(members[name], path) is None else "covered"


def detached(state):
    """Whether this run's checks run detached."""
    return policy_of(state)["detached_checks"] == "on"


def gate_on(state):
    """Whether this run's per-worker READY gates are enabled: absent policy or gate reads as off."""
    return policy_of(state)["gate"] == "on"


PROBE_FILE = "verification-plan-probe.json"  # {"plan": the text of the plan file, "probe"}: the --revert-probe command of the recorded plan


def planned(d):
    """The `prepare` arguments the coordinator recorded with `verify.py ... prepare ... --when-ready`, or None. Its
    --revert-probe is kept in PROBE_FILE, with the text of the plan file it was saved with: a version from before that option refuses a whole
    plan that names it, and never opens that file. One kept with another text is an earlier save's."""
    try:
        with open(os.path.join(d, "verification-plan.json"), encoding="utf-8") as f:
            saved = f.read()
        plan = json.loads(saved)
    except (OSError, ValueError):
        return None
    if not (isinstance(plan, list) and plan and all(isinstance(arg, str) for arg in plan)):
        return None
    try:
        with open(os.path.join(d, PROBE_FILE), encoding="utf-8") as f:  # NOSONAR pythonsecurity:S8707: a fixed name in the run folder the command was given
            kept = json.load(f)
    except FileNotFoundError:
        return plan
    except (OSError, ValueError):  # as a plan that cannot be read
        return None
    if not (isinstance(kept, dict) and "plan" in kept and isinstance(kept.get("probe"), str)):
        return None
    return [*plan, "--revert-probe=" + kept["probe"]] if kept["plan"] == saved else plan


def dependencies(member):
    return list(dict.fromkeys(member["depends"].split(","))) if member.get("depends") else []


def soft(member):
    """The dependencies MEMBER only comes after (after=): it waits for each to finish, with a report or without one."""
    return set(member["after"].split(",")) & set(dependencies(member)) if member.get("after") else set()


def merge_after(member, changes, before=""):
    """Fold an after= given in CHANGES into MEMBER's dependencies, and keep after= within them. A nonempty after= adds
    to BEFORE, what the member came after until now; an empty one clears it."""
    if changes.get("after"):
        member["after"] = ",".join(dict.fromkeys(filter(None, [*before.split(","), *changes["after"].split(",")])))
    if "after" in changes:
        member["depends"] = ",".join(dict.fromkeys([*dependencies(member), *filter(None, changes["after"].split(","))]))
        changes["depends"] = member["depends"]
    if member.get("after") is not None:
        member["after"] = ",".join(dep for dep in dict.fromkeys(member["after"].split(",")) if dep in dependencies(member))
        if not member["after"]:
            del member["after"]


def cyclic(members):
    """An active member that waits, through its dependencies, for itself; None when nobody does."""
    for start, member in members.items():
        frontier, seen = [] if member.get("killed") else dependencies(member), set()
        while frontier:
            dep = frontier.pop()
            if dep == start:
                return start
            if dep in members and dep not in seen:
                seen.add(dep)
                frontier += dependencies(members[dep])
    return None


# The model and effort each agent type runs at unless the roster says otherwise.
DEFAULTS = {"worker": ("sonnet", "medium"), "verifier": ("sonnet", "medium"), "explorer": ("haiku", "medium"),
            "investigator": ("opus", "medium"), "architect": ("opus", "high"), "designer": ("opus", "high")}
# The newest model of each family, as hooks/models.ts (LATEST) holds it; tests/parity.json carries the one table both read.
LATEST = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-6", "opus": "claude-opus-5-6", "fable": "claude-fable-5-2"}
# Specialists read and report through the board tool. A designer is a profile that writes files, like a worker.
READ_ONLY = {"explorer", "investigator", "architect"}
PROFILES = {*READ_ONLY, "designer"}
FAMILIES = ("haiku", "sonnet", "opus", "fable")
LIMITS = {"max_effort", "advisor", "max_workers", "max_members", "budget", "budget_envelope", "member_budget", "advisor_calls",
          *FAMILIES}
INHERITED = ("role", "group", "profile", "writes", "depends", "after", "owns", "paths", "lines", "model", "effort", "consult", "size", "reviews",
             "after_checks", "milestone", "goals", "whole")
# What a successor takes of its predecessor's entry: `files` and `sliced` are the engine's own records, no field `member` sets.
HANDED_ON = (*INHERITED, "files", "sliced")
MEMBER_FIELDS = {*INHERITED, "id", "killed", "isolated", "budget", "why", "apart"}  # why: the reason it was retired
# The budget a run gets from its planned team, in charged tokens, until the user names one. A piece costs what its
# type usually spends, times the size the coordinator read from the task and the effort it runs at.
# Measured: a worker's piece 0.4-1.1M, a verifier 0.3-1.3M, the coordinator about 0.3M in a fresh conversation, an
# investigator about 0.45M by the 200k context ceiling. The architect, the explorer and the factors are estimates:
# tune them against the Usage table of exported runs.
ALLOWANCE = {"worker": 700_000, "designer": 700_000, "verifier": 600_000, "investigator": 500_000, "architect": 400_000,
             "explorer": 150_000}
SIZES = {"s": 0.5, "m": 1, "l": 2}
EFFORT_COST = {"low": 0.7, "medium": 1, "high": 1.5, "xhigh": 2, "max": 2.5}
COORDINATOR_BASE, COORDINATOR_PER_MEMBER = 300_000, 40_000
RESERVE = 0.2      # of the members' shares, for rework and replacements
MEMBER_CAP = 1.5   # a member is stopped alone at this multiple of its share: a runaway, not a tight piece
AUTO_MAX = 8_000_000  # a plan that needs more is the user's decision: limit budget=<tokens>
RESERVED = {"all", "verifiers", "dependents"}  # mentions that reach several members, so no member or group takes them


def assignments(args, allowed):
    changes = {}
    for arg in args:
        key, sep, value = arg.partition("=")
        if not sep or key not in allowed or key in changes:
            raise ValueError(f"invalid or repeated option {arg!r}; expected one of {', '.join(sorted(allowed))}")
        changes[key] = value
    # Older callers sometimes named the worker or verifier through profile instead of role.
    role = changes.get("profile")
    if role in {"worker", "verifier"}:
        if changes.get("role", role) != role:
            raise ValueError("role conflicts with the selected profile")
        changes.update(role=role, profile="")
    return changes


def claims(member):
    """The files and folders a member claims with paths=, as paths from the project folder."""
    return [path for path in (member.get("paths") or "").split(",") if path]


def assignment_scope(member):
    return (kind_of(member), member.get("writes") != "0", member.get("consult") == "1",
            member.get("owns", ""), set(claims(member)), member.get("lines", ""), set(dependencies(member)))


def is_writer(entry):
    """Whether ENTRY is registered to write, retired, on call or not."""
    return (entry.get("role") == "worker" and entry.get("writes") != "0" and entry.get("consult") != "1"
            and kind_of(entry) not in READ_ONLY)


def writes(entry):
    """Whether ENTRY is an active writer, whose paths= keep every other member out: the members the hooks' Edit guard
    holds a claim against. One on call holds none: its paths= are the record of what it handled."""
    return is_writer(entry) and not entry.get("killed") and entry.get("on_call") != "1"


def may_have_written(member: dict) -> bool:
    """Whether MEMBER, retired since or not, may have written files: anyone but a member that only reads and always did
    (`wrote`). The paths= of one that only reads are what it reads."""
    return member.get("wrote") == "1" or is_writer(member) or (bool(claims(member)) and not only_reads(member))


def only_reads(member: dict) -> bool:
    """Whether MEMBER is a worker registered to read: a specialist, or writes=0."""
    return member.get("role") == "worker" and (member.get("writes") == "0" or kind_of(member) in READ_ONLY)


SCOPE_FILES = 20_000  # the most files `reading_sizes` measures: a scope with more is not measured at all
SCOPE_BYTES_PER_TOKEN = 2.0  # hooks/roster.ts BYTES_PER_TOKEN
SCOPE_BYTES = 8_000_000  # the most of one file `line_lengths` reads: 1.5 s when every line is empty, under the board's lock
WRITER_READS = 0.5  # of its files a writer reads: of 32 writers in six runs to 2026-12-28 one hit its stop, and counted whole 15 were over
# A writer registered `whole=1` moves, splits or rewrites its files: it reads each whole and writes it out again, and both
# stay in its context. Seen 2026-12-30: two splitters given 216k and 153k of files, counted whole, held 185k and 203k,
# 43 steps of theirs at 150k or more, and the second stopped three checks short. Only the coordinator knows a piece is
# one, from the charter: no field says how much of a file an edit reads.
SCOPE_TOKENS = 60_000  # what one member reads in full and still has room to trace and report


BINARY_SNIFF = 8_000  # the first bytes Git looks at for a zero one
SPLITS_SHOWN = 8  # the files over the line, and the ranges of one, that a refusal names
# lines=: the first and the last line, from 1. Accepts "1-3120"; rejects "0-5", "12" and "5-".
# https://regex101.com/?flavor=python&regex=%5B1-9%5D%5B0-9%5D%7B0%2C8%7D-%5B1-9%5D%5B0-9%5D%7B0%2C8%7D&flags=gm&testString=1-3120%0A0-5%0A12%0A5-
LINE_RANGE = re.compile(r"[1-9][0-9]{0,8}-[1-9][0-9]{0,8}")


def files_below(top: str) -> "Iterator[str]":
    """The files in folder TOP and below it, or TOP itself when it is one, by name, with every hidden one left out."""
    if not os.path.isdir(top):
        yield top
    for folder, folders, files in os.walk(top):  # follows no link
        folders[:] = sorted(name for name in folders if not name.startswith("."))
        yield from (os.path.join(folder, name) for name in sorted(files) if not name.startswith("."))


def is_binary(path: str) -> bool:
    """Whether PATH reads as no text, told as Git tells it: a zero byte near its start."""
    with open(path, "rb") as f:
        return b"\0" in f.read(BINARY_SNIFF)


def walked_with(top: str, tops: "Collection[str]") -> bool:
    """Whether `files_below` one of the folders TOPS gives what is at TOP too: it lies under one, and no name on the way
    is hidden. "core/a" lies under "core"; "core/.cache" is walked only when it is named itself."""
    while os.path.basename(top) and not os.path.basename(top).startswith("."):
        top = os.path.dirname(top)
        if top in tops:
            return True
    return False


def reading_sizes(home: str, paths: "list[str]") -> "dict[str, int]":
    """{path from HOME: bytes} of the regular files PATHS name below the project HOME, each once and no link followed. A
    large file that is no text counts nothing: nobody reads an image or a library in full. Raises Unmeasured past
    SCOPE_FILES files: a size of the first ones would let the rest through unseen."""
    root = os.path.realpath(home)
    tops = dict.fromkeys(os.path.normpath(os.path.join(root, path)) for path in paths)
    # A link on the way may lead out of the project.
    tops = {top: None for top in tops if os.path.realpath(top) == top}
    # Each file comes once: 80 nested paths over 4,000 files took 46 seconds under the board's lock.
    inside = (name for top in tops if not walked_with(top, tops) for name in files_below(top))
    sizes = {}
    for count, name in enumerate(inside, 1):
        if count > SCOPE_FILES:
            raise Unmeasured("paths=%s hold over %s files, more than the board measures" % (shown(",".join(paths)), f"{SCOPE_FILES:,}"))
        with contextlib.suppress(OSError):  # gone since it was listed, or never there
            status = os.lstat(name)
            if stat.S_ISREG(status.st_mode) and not (status.st_size > BINARY_SNIFF and is_binary(name)):
                sizes[os.path.relpath(name, root)] = status.st_size
    return sizes


class Unmeasured(ValueError):
    """More to read than the board measures. The words say what, for a refusal."""


def line_lengths(home: str, path: str) -> "Iterator[int]":
    """The bytes of each line of the project file PATH, one at a time; none when it is no regular file below HOME, or a
    link leads there. Raises Unmeasured past SCOPE_BYTES."""
    name = os.path.join(os.path.realpath(home), path)
    if os.path.realpath(name) != os.path.normpath(name) or not os.path.isfile(name):
        return
    left = SCOPE_BYTES
    with open(name, "rb") as f:  # NOSONAR pythonsecurity:S8707: a regular file below the project folder, no link on the way (checked above)
        while True:
            length = len(f.readline(left + 1))  # one line may be the whole file
            if length > left:
                raise Unmeasured("the board reads no more than the first %d MB of a file to measure its lines, and %s goes on past that"
                                 % (SCOPE_BYTES // 1_000_000, shown(path)))
            if not length:
                return
            left -= length
            yield length


def range_size(home: str, path: str, part: "tuple[int, int]") -> "tuple[int, int]":
    """(the lines of the project file PATH up to the last of PART, the bytes of those in PART). Reads no further."""
    first, last = part
    count = size = 0
    for count, length in enumerate(line_lengths(home, path), 1):
        if count >= first:
            size += length
        if count >= last:
            break
    return count, size


def line_range(member: dict) -> "tuple[int, int] | None":
    """The (first, last) line of its one file that MEMBER is to read, by `lines=`, or None for the whole of its paths=."""
    first, _, last = member.get("lines", "").partition("-")
    return (int(first), int(last)) if last else None


def range_said(member: dict) -> str:
    """What a brief tells MEMBER of its `lines=`, or ''."""
    return "Your part: lines %s of %s. Read them with offset and limit; the rest of the file is not yours." % (
        member["lines"], shown(member["paths"])) if member.get("lines") else ""


def reading_size(home: str, member: dict) -> int:
    """The tokens MEMBER has to read: its lines=, else the files of its paths=, below the project HOME, and of a writer's the
    WRITER_READS it opens, or all of them when it is registered `whole=1`."""
    part = line_range(member)
    total = range_size(home, member["paths"], part)[1] if part else sum(reading_sizes(home, claims(member)).values())
    return int(total * (WRITER_READS if is_writer(member) and member.get("whole") != "1" else 1) / SCOPE_BYTES_PER_TOKEN)


def reading_room(state: dict, member: dict) -> "tuple[int, int]":
    """(the context stop of MEMBER's kind, the most tokens of files it may be given under it)."""
    stop = context_stop(kind_of(member), policy_of(state)) or CONTEXT_STOP
    return stop, int(ROOM_SHARE * stop)


def writer_refusal(home: str, state: dict, name: str, member: dict, held: "Collection[str]" = ()) -> str:
    """Why the writer @NAME may not claim what MEMBER does, or '': files that leave it no room in its context. Nothing it
    HELD already is refused it, nor anything where the policy gives a writer no stop. Seen live: a writer of 27 files
    stopped at its ceiling after 34 steps with nothing compiled."""
    if context_stop(kind_of(member), policy_of(state)) is None or all(any(path_covers(own, path) for own in held) for path in claims(member)):
        return ""
    stop, room = reading_room(state, member)
    try:
        tokens = reading_size(home, member)
        if tokens <= room:
            return ""
        had = reading_size(home, dict(member, paths=",".join(held)))
        files = len(reading_sizes(home, claims(member)))
    except Unmeasured as why:
        return "@%s cannot be given these files: %s, so it cannot tell whether they fit its context. Name fewer files or smaller folders" % (name, why)
    # No split makes a single file smaller, and files still to be made weigh nothing.
    if tokens <= had or files == 1:
        return ""
    line = "A writer is stopped at %dk held, and has room for %dk of files%s" % (
        stop // 1000, room // 1000, ", each counted whole for one that rewrites them (whole=1)" if member.get("whole") == "1" else "")
    if held:
        return ("@%s has about %dk tokens of files in its paths= and would have about %dk with these. %s: give them to another member, "
                "or register one for them" % (name, round(had / 1000), round(tokens / 1000), line))
    return ("@%s would have about %dk tokens of files in its paths=%s. %s: split it, and register one member for each part. Where a "
            "folder holds more than the member edits, name the files" % (name, round(tokens / 1000), member["paths"], line))


def split_at(lengths: "Iterable[int]", total: int, room: int) -> "list[str]":
    """The `lines=` ranges that cut a file of these line LENGTHS, TOTAL bytes in all, into parts of about SCOPE_TOKENS
    each, none over the ROOM of tokens its reader has; [] when one line alone is over it, which no range makes smaller."""
    most = room * SCOPE_BYTES_PER_TOKEN
    ranges, first, read, part, number = [], 1, 0, 0, 0
    parts = math.ceil(total / SCOPE_BYTES_PER_TOKEN / min(SCOPE_TOKENS, room))
    for number, length in enumerate(lengths, 1):
        if length > most:
            return []
        if part + length > most:
            ranges.append("lines=%d-%d" % (first, number - 1))
            first, part = number, 0
        read, part = read + length, part + length
        if read * parts >= total * (len(ranges) + 1):
            ranges.append("lines=%d-%d" % (first, number))
            first, part = number + 1, 0
    if first <= number:
        ranges.append("lines=%d-%d" % (first, number))
    return ranges


def range_refusal(home: str, member: dict, part: "tuple[int, int]") -> str:
    """Why MEMBER may not be given PART, the lines of its `lines=`, or ''."""
    try:
        count, _ = range_size(home, member["paths"], part)
    except Unmeasured as why:
        return "lines=%s cannot be measured: %s. Name a range before that, or a smaller file" % (member["lines"], why)
    if part[0] <= count:
        return ""
    return "lines=%s names no line of %s, which %s" % (
        member["lines"], shown(member["paths"]), "has %d" % count if count else "is no file with lines here: lines= takes one file")


def split_advice(home: str, member: dict, room: int) -> str:
    """How to cut the largest files of MEMBER's paths= that are over ROOM tokens each, as the end of a refusal, or ''."""
    said = ""
    whole = {path: size for path, size in reading_sizes(home, claims(member)).items() if size / SCOPE_BYTES_PER_TOKEN > room}
    for path, size in sorted(whole.items(), key=lambda one: -one[1])[:SPLITS_SHOWN]:
        said += ". %s alone is about %dk (%s bytes)" % (shown(path), round(size / SCOPE_BYTES_PER_TOKEN / 1000), f"{size:,}")
        try:
            ranges = split_at(line_lengths(home, path), size, room)
        except Unmeasured as why:
            said += ", with no ranges to offer: %s" % why
            continue
        if len(ranges) > 1:
            said += ": give it to %d members, each with paths=%s and one of %s%s" % (
                len(ranges), shown(path), ", ".join(ranges[:SPLITS_SHOWN]), ", and so on" if len(ranges) > SPLITS_SHOWN else "")
    return said


def scope_refusal(home: str, state: dict, name: str, member: dict, held: "Collection[str]" = ()) -> str:
    """Why @NAME may not be registered to read what MEMBER names below the project HOME, or ''. An investigator is held to
    what leaves it room to report, and so is a writer (`writer_refusal`, which takes HELD). Seen in three runs: ten
    investigators, some given a question and no files, all ended at their context stop, and one run closed with parts
    nobody had read."""
    part = line_range(member)
    if part and (refusal := range_refusal(home, member, part)):
        return refusal
    if is_writer(member):
        return writer_refusal(home, state, name, member, held)
    if kind_of(member) != "investigator":
        return ""
    if not claims(member):
        return ("@%s is an investigator with no paths=: name the files and folders it has to read, paths=src/a.ts,src/net, so that "
                "the board can tell whether they fit its context. owns= keeps the question" % name)
    stop, room = reading_room(state, member)
    try:
        tokens = reading_size(home, member)
    except Unmeasured as why:
        return "@%s cannot be registered: %s, so it cannot tell whether they fit its context. Name fewer files or smaller folders" % (name, why)
    if tokens <= room:
        return ""
    said = ("@%s would have about %dk tokens to read in its paths=%s%s. An investigator is stopped at %dk held, and past %dk of files "
            "it has no room to trace and report: split it, and register one member for each part"
            % (name, round(tokens / 1000), member["paths"], " lines=" + member["lines"] if part else "", stop // 1000, room // 1000))
    return said if part else said + split_advice(home, member, room)


def put_on_call(member: dict, changed: "Iterable[str]" = ()) -> None:
    """MEMBER's work landed: it keeps its agent and answers questions, claims nothing and writes nothing until it is
    given work again (`back_to_work`). CHANGED are files that landed as its own, for one that claims no paths=."""
    member["on_call"] = "1"
    keep_handled(member, changed)


def keep_handled(member: dict, paths: "Iterable[str]") -> None:
    """Add PATHS to what MEMBER handled besides its paths= (`handled`).
    shortcut: the newest HANDLED_MAX paths, as every hook reads the roster; raise it when a run hits it."""
    handled = [path for path in dict.fromkeys([*member.get("handled", []), *paths]) if path not in claims(member)]
    if handled:
        member["handled"] = handled[-HANDLED_MAX:]


HANDLED_MAX = 200


def handler_state(member: dict) -> str:
    """What the roster alone says of a member that handled a file: `seen_as` tells work from rest off the board."""
    if member.get("killed"):
        return "retired"
    if member.get("ceiling"):
        return "context spent"
    return "on call" if member.get("on_call") == "1" else "active"


def handlers(members: dict, path: str) -> "list[tuple[str, str]]":
    """(name, `handler_state`) of each worker whose agent handled PATH, a file or a folder: by its paths=, what it was
    granted, and what landed as its own (`handled`). Never by a post's words, and never a verifier, which owns no file.
    The twin of the hooks' `handlers` (tests/parity.json `handlers`)."""
    def did(member: dict) -> bool:
        return own_claim(member, path) is not None or any(path_covers(one, path) for one in member.get("handled", [])) or any(
            path_covers(path, one) for one in [*claims(member), *member.get("handled", [])])

    return [(name, handler_state(member)) for name, member in members.items()
            if name != COORDINATOR and member.get("role") == "worker" and member.get("consult") != "1" and member.get("id") and did(member)]


def back_to_work(state: dict, name: str) -> "str | None":
    """Take NAME off call, its claims its own again, or return why it cannot be. One whose milestone landed goes on in
    the started one, else in the next planned one, else in none."""
    member, members = state["members"][name], state["members"]
    before_counts, before_family = roster_counts(state), set(family_limit_errors(state))
    del member["on_call"]
    member.pop("stood", None)
    clash = claimed_twice(name, member, members)
    if clash:
        return ("@%s is on call, and @%s holds %s now: have @%s ask it, or give @%s other work with member %s paths=<P>"
                % (name, clash[0], clash[1], clash[0], name, name))
    if keeps_accepted_milestone(member, state):
        ahead = [m for m in state["milestones"] if isinstance(m, dict) and m.get("stage") in ("started", "planned")]
        ahead.sort(key=lambda m: m["stage"] != "started")
        if ahead:
            member["milestone"] = ahead[0]["name"]
        else:
            del member["milestone"]
    hold_milestones(state)
    errors = added_limit_errors(state, before_counts, before_family)
    return "over the run's limits: " + "; ".join(errors) if errors else None


def off_claims(name, member, members, files):
    """[(name, why)] for each of FILES (from `changed_files`) that NAME may not change, judged as the hooks' Edit guard
    judges an edit: another active writer's claim keeps it out, and with paths= of its own only what they cover is its."""
    own, refused = claims(member), []
    for shown, path in files:
        other = None if path is None else next(((n, c) for n, e in members.items()
                                                 if n not in (name, COORDINATOR) and writes(e)
                                                 for c in [own_claim(e, path)] if c), None)
        if other:
            refused.append((shown, "claimed by @%s, paths=%s" % other))
        elif own and (path is None or own_claim(member, path) is None):
            under = next((c for c in own if path is not None and path_covers(c, path)), None)
            refused.append((shown, "outside its paths=%s" % ",".join(own) if under is None else
                            "under %s, which was granted as one file" % under))
    return refused


def claimed_twice(name, member, members):
    """The first path two active writers both claim, with the other member's name, or None."""
    if not writes(member):
        return None
    for other, entry in members.items():
        if other == name or not writes(entry):
            continue
        for mine in claims(member):
            for theirs in claims(entry):
                # A folder claims everything under it, a claim granted as one file only itself (`own_claim`).
                low, other_low = mine.casefold(), theirs.casefold()
                if (low == other_low or (low.startswith(other_low + "/") and theirs not in file_claims(entry))
                        or (other_low.startswith(low + "/") and mine not in file_claims(member))):
                    return other, mine if len(mine) >= len(theirs) else theirs
    return None


def validate_member(name, member, changes, members):
    if "paths" in changes:
        cleaned = []
        for raw in changes["paths"].split(","):
            token = raw.strip()
            if not token:
                continue
            if token.startswith("/") or any(c in token for c in ("\n", "\r", "\0", "\\")):
                raise ValueError("paths= takes files and folders relative to the project folder, separated by commas")
            parts = [seg for seg in token.split("/") if seg not in ("", ".")]
            if ".." in parts:
                raise ValueError("paths= takes files and folders relative to the project folder, separated by commas")
            if not parts:
                raise ValueError("paths= must name specific files or folders relative to the project folder, not '.'")
            cleaned.append("/".join(parts))
        member["paths"] = ",".join(dict.fromkeys(cleaned))
    if changes.get("lines"):
        part = line_range(changes) if LINE_RANGE.fullmatch(changes["lines"]) else None
        if not part or part[0] > part[1]:
            raise ValueError("lines= takes the first and the last line, such as lines=1-3120")
        if not only_reads(member) or len(claims(member)) != 1:
            raise ValueError("lines= is for a member that only reads and whose paths= is one file: it gives it a part of that file")
    elif {"lines", "paths", "role", "profile", "writes"} & changes.keys():  # another file's lines, or a writer's
        if "lines" in changes or "paths" in changes or not only_reads(member):
            member.pop("lines", None)
    if "role" in changes and member["role"] not in ({COORDINATOR} if name == COORDINATOR else {"worker", "verifier"}):
        raise ValueError(f"invalid role for @{name}")
    if member.get("role") == "verifier" and member.get("depends") and {"role", "depends"} & changes.keys():
        raise ValueError("a verifier is told when every worker is ready and waits for no member: depends= is for workers. "
                         "Clear it with depends=")
    if ("profile" in changes and member["profile"] not in {"", *PROFILES}) or (
            {"role", "profile"} & changes.keys() and member.get("profile") and member["role"] != "worker"):
        raise ValueError("specialist and designer profiles belong to workers")
    if name == COORDINATOR:
        raise ValueError("the coordinator is the conversation itself")
    if changes.get("group") not in (None, "", "-") and (
            not NAME.fullmatch(changes["group"]) or changes["group"] in RESERVED
            or changes["group"] == name or changes["group"] in members):
        raise ValueError("a group name uses lowercase letters, digits, underscores and hyphens, and is neither %s nor a "
                         "member's name" % ", ".join(sorted(RESERVED)))
    if "budget" in changes:  # 0 or - clears it, as budget=0 clears the run's
        if changes["budget"] in {"", "-"} or (re.fullmatch(r"[0-9]{1,15}", changes["budget"]) and not int(changes["budget"])):
            member.pop("budget", None)
        elif not re.fullmatch(r"[0-9]{1,15}", changes["budget"]):
            raise ValueError("budget= takes a token count; 0 or - clears it")
    if "model" in changes and changes["model"] not in {"", "inherit", *FAMILIES} and (
            any(c.isspace() for c in changes["model"]) or not any(f in changes["model"].lower() for f in FAMILIES)):
        raise ValueError("model must be inherit, a model family (%s), or a model ID containing one" % ", ".join(FAMILIES))
    if "killed" in changes and changes["killed"] != "1":
        raise ValueError("use killed=1 to retire a member, or replace to register a successor")
    if member.get("after_checks") and member.get("role") != "verifier" and {"role", "after_checks"} & changes.keys():
        raise ValueError("after_checks= is a verifier's: 1 starts it only once the detached checks pass, 0 at the last READY")
    for flag in ("writes", "consult", "isolated", "after_checks", "whole"):
        if flag in changes and changes[flag] not in {"", "0", "1"}:
            raise ValueError(f"{flag} must be 0 or 1")
    if "size" in changes and changes["size"] not in {"", *SIZES}:
        raise ValueError("size is s, m or l: how large this member's piece of the task is")
    if "effort" in changes and changes["effort"] not in ("", *EFFORT_LEVELS):
        raise ValueError("effort must be low, medium, high, xhigh, or max")
    if "effort" in changes:  # named now, whatever it started on
        member.pop("sized", None)
    if member.get("profile") in READ_ONLY:
        if "profile" in changes and "writes" not in changes:
            member["writes"] = "0"
        if "writes" in changes and member.get("writes") != "0":
            raise ValueError("specialist profiles are read-only")
    if member.get("consult") == "1" and (kind_of(member) != "architect" or member.get("writes") != "0"):
        raise ValueError("consult=1 is only valid for a read-only architect")
    if "id" in changes and (not changes["id"] or any(c.isspace() for c in changes["id"]) or any(
            other != name and entry.get("id") == changes["id"] for other, entry in members.items())):
        raise ValueError("agent addresses must be nonempty and unique within the run, including retired members")
    clash = claimed_twice(name, member, members)
    if clash:
        raise ValueError("@%s and @%s both claim %s. No path has two writers: give it to one of them and have the other "
                         "depend on that member or post what it needs changed there" % (name, clash[0], clash[1]))


def usable_name(name, members):
    """A new member's name: one a mention can carry, that no group already answers to."""
    return bool(NAME.fullmatch(name)) and name not in RESERVED and all(entry.get("group") != name for entry in members.values())


def stranded(name, members):
    """Refuse a member that is no worker or is a consultant while others wait for it: readiness() and
    retiring consultants would leave dependents stuck."""
    waiting = [n for n, entry in team_of(members).items() if name in dependencies(entry)]
    if waiting and (members[name].get("role") != "worker" or members[name].get("consult") == "1"):
        sys.exit("@%s stays a non-consultant worker while %s wait(s) for it; change their depends= first. Nothing was changed"
                 % (name, ", ".join("@" + n for n in waiting)))


def kind_of(member):
    """The agent type behind a member: its profile (a specialist or the designer), else its role."""
    return member.get("profile") or member.get("role", "worker")


def model_of(member):
    return member.get("model") or DEFAULTS.get(kind_of(member), ("", ""))[0]


# The effort a piece runs at when none is named follows its size: a small piece one step under its type's default, a
# large one a step over, never past high. An estimate, like the sizes: tune it against the Usage table.
EFFORT_STEPS = ("low", "medium", "high")
EFFORT_LEVELS = (*EFFORT_STEPS, "xhigh", "max")


def sized_effort(kind, size):
    base = DEFAULTS.get(kind, ("", ""))[1]
    if base not in EFFORT_STEPS or size not in ("s", "l"):
        return base
    return EFFORT_STEPS[max(0, min(len(EFFORT_STEPS) - 1, EFFORT_STEPS.index(base) + (1 if size == "l" else -1)))]


def effort_of(member):
    effort = member.get("effort")
    return sized_effort(kind_of(member), member.get("size")) if effort in (None, "") else effort


def call_effort(member):
    """The `effort` an Agent call that starts MEMBER must name, or '': the roster's, where it is off its type's own. No
    hook fills it in: auto mode refuses a call whose input a hook changed after its review (seen 2026-12-30)."""
    effort = effort_of(member)
    return "" if effort == DEFAULTS.get(kind_of(member), ("", ""))[1] else effort


def hooks_start(state, name, testable=True):
    """Whether the hooks start @NAME's agent themselves, under `auto_spawn`: a worker on its type's own model, or a
    verifier, or the worker the engine registered by a handover (`handed_over`), on the model the roster gives it.
    Each on its type's own effort, since a start of theirs can name none, and in a run whose workers share the
    checkout. One already started there says so: until then only the charter, which is prose, knows whether the run's
    writers are isolated. A writer with no paths= is the coordinator's to start, and so is any member of a roster over
    the run's limits. A verifier only while a candidate is TESTABLE. Mirrors hooks/lease.ts hooksStart, which reads
    the roster and leaves the policy, the limits and the candidate to this answer."""
    members = state["members"]
    member = members[name]
    kind, model = kind_of(member), model_of(member)
    if policy_of(state)["auto_spawn"] != "on" or kind not in ("worker", "verifier") or member.get("consult") == "1" or member.get("paused"):
        return False
    if (is_writer(member) and not claims(member)) or limit_errors(state):
        return False
    # Against the defaults, not for a field's absence: a successor inherits what its predecessor was started on.
    if call_effort(member):
        return False
    # A start of theirs names a family, which the host runs on its newest model: an exact id or `inherit` it cannot give.
    if kind == "verifier" or any(one.get("handed_over") and one.get("replaced_by") == name for one in members.values()):
        if model not in FAMILIES or (kind == "verifier" and not testable):
            return False
    elif model != DEFAULTS[kind][0]:
        return False
    return (any(one.get("isolated") == "0" for one in members.values() if kind_of(one) == "worker")
            and not any(one.get("isolated") == "1" for one in members.values()))


def started_as(member):
    """Records what MEMBER starts on. A default changed later, or a size, then moves no member already running, and a
    report of the run says what it really ran on."""
    if member.get("effort") in (None, ""):  # taken from its size, which the allocation has already counted
        member["effort"], member["sized"] = effort_of(member), "1"
    if not member.get("model"):
        member["model"] = family(model_of(member))


def family(model):
    return next((name for name in FAMILIES if name in model.lower()), model)


def team_of(members):
    return {n: m for n, m in members.items() if n != COORDINATOR and not m.get("killed")}


def roster_counts(state):
    # One on call is given no work, so it takes no place from a member that is.
    team = {n: m for n, m in team_of(state["members"]).items() if m.get("on_call") != "1"}
    workers = sum(1 for m in team.values() if m.get("role") != "verifier")
    return workers, len(team)


def family_limit_errors(state):
    limits = state.get("limits", {})
    team = {name: entry for name, entry in team_of(state["members"]).items() if entry.get("on_call") != "1"}  # as in `roster_counts`
    errors = []
    ceiling = limits.get("max_effort")
    if ceiling in EFFORT_LEVELS:
        for member, entry in team.items():
            effort = effort_of(entry)
            if effort not in EFFORT_LEVELS:
                errors.append("@%s has unsupported effort %r; set effort=%s or lower" % (member, effort, ceiling))
            elif EFFORT_LEVELS.index(effort) > EFFORT_LEVELS.index(ceiling):
                errors.append("@%s exceeds the run's %s effort ceiling" % (member, ceiling))
    for name in FAMILIES:
        if name in limits:
            allowed = set(limits[name].split(",")) - {"none", ""}
            for member, entry in team.items():
                if family(model_of(entry)) == name and kind_of(entry) not in allowed and member not in allowed:
                    errors.append("@%s (%s) would run on %s, which this run allows only for: %s. Register it with another model="
                                  % (member, kind_of(entry), name, ", ".join(sorted(allowed)) or "nobody"))
    return errors


def family_allowed(state, step, kind):
    """Whether the run's limits let any member of KIND run on model family STEP. One that names a member by its own name
    allows the family to it alone, not to the new name its replacement takes."""
    limits = state.get("limits", {})
    return step not in limits or kind in limits[step].split(",")


def writer_above(state, verifier):
    """(name, family) of the writer on the highest model family above VERIFIER's own, among those it reviews, or None. A
    verifier tests the whole candidate, so it reviews every active writer but another milestone's, whatever its reviews=
    names. A model of no known family, as `inherit` is, ranks nowhere."""
    own, found = family(model_of(verifier)), None
    if own not in FAMILIES:
        return None
    for name, entry in state["members"].items():
        step = family(model_of(entry))
        if (step not in FAMILIES or not writes(entry) or entry.get("milestone_held") == "1"
                or len({entry.get("milestone"), verifier.get("milestone")} - {None}) == 2):
            continue
        if FAMILIES.index(step) > FAMILIES.index(found[1] if found else own):
            found = (name, step)
    return found


def match_writer(state, entry):
    """Put ENTRY, a verifier about to be registered, on the family of the `writer_above` it where `verifier_tier=match` and
    the run's limits allow; return that writer's (name, family), or None when ENTRY stays as it is."""
    above = writer_above(state, entry) if entry.get("role") == "verifier" and policy_of(state)["verifier_tier"] == "match" else None
    if above is None or not family_allowed(state, above[1], "verifier"):
        return None
    entry["model"] = above[1]
    return above


def limit_errors(state):
    """Every way the roster breaks the run's limits, as sentences the coordinator can act on."""
    limits = state.get("limits", {})
    workers, team_count = roster_counts(state)
    errors = []
    if "max_workers" in limits and workers > int(limits["max_workers"]):
        errors.append("%d workers, but this run allows %s" % (workers, limits["max_workers"]))
    if "max_members" in limits and team_count > int(limits["max_members"]):
        errors.append("%d members, but this run allows %s" % (team_count, limits["max_members"]))
    return errors + family_limit_errors(state)


def added_limit_errors(state, before_counts, before_family):
    limits = state.get("limits", {})
    before_workers, before_team = before_counts
    after_workers, after_team = roster_counts(state)
    errors = []
    if "max_workers" in limits and after_workers > int(limits["max_workers"]) and after_workers > before_workers:
        errors.append("%d workers, but this run allows %s" % (after_workers, limits["max_workers"]))
    if "max_members" in limits and after_team > int(limits["max_members"]) and after_team > before_team:
        errors.append("%d members, but this run allows %s" % (after_team, limits["max_members"]))
    return errors + [error for error in family_limit_errors(state) if error not in before_family]


def held(candidate, members):
    """The workers whose work CANDIDATE holds: those whose reports it records, and every worker they depend on, since a
    dependent's commit contains its dependency's and its readiness falls with it."""
    names, frontier = set(), list(candidate.get("inputs") or {})
    while frontier:
        name = frontier.pop()
        if name not in names:
            names.add(name)
            frontier += dependencies(members.get(name, {}))
    return names


def successor(name, members):
    seen = set()
    while name in members and members[name].get("killed") and members[name].get("replaced_by") and name not in seen:
        seen.add(name)
        name = members[name]["replaced_by"]
    return name


def member_generation(member):
    """How many replacements back MEMBER is: 0 for one started under its own name, or with no `generation` at all
    (tests/parity.json `generations`). A count written as a whole float is the number
    it names, as an assignment is; a bool, a fraction, a string or a negative is no count."""
    generation = member.get("generation")
    whole = type(generation) is float and generation.is_integer()
    return int(generation) if (type(generation) is int or whole) and generation >= 0 else 0


# A read-only member's context past this is read again whole at every wake, and written again whole, at full price,
# once its cache has gone cold. Seen live: three investigators resumed at 290k cost about 0.9M before one tool call.
# The hooks hold the same figure (CONTEXT_STOP) and stop such a member's tools there. It is a writer's default too,
# while the run hands work over by itself (`context_stop`).
CONTEXT_STOP = 200_000
# A verifier's own stop. Four verifiers of one run (n=4) peaked at 68k, 115k, 213k and 268k: this is above every one.
VERIFIER_STOP = 300_000


def next_name(old, members):
    """The name an automatic successor of OLD takes: w-2, then w-3, the first no member and no group has."""
    base = re.sub(r"-[0-9]+$", "", old) if member_generation(members[old]) else old
    number = 2
    while (new := "%s-%d" % (base, number)) in members or not usable_name(new, members):
        number += 1
    return new


def assignment_start(member):
    """The number MEMBER's assignment last changed after, or 0 for none: a whole positive number, that and no other
    shape. A hand edit writes `3.0`, which is the board's 3 (hooks/roster.ts reads a whole number the same way);
    anything else there is malformed and reads as no assignment at all rather than as a different boundary."""
    start = member.get("assigned_at", 0)
    if isinstance(start, bool):
        return 0
    if isinstance(start, int):
        return start if start > 0 else 0
    if isinstance(start, float) and start.is_integer() and start > 0:
        return int(start)
    return 0


def assigned(member, posts):
    """The POSTS since MEMBER's assignment last changed: a report made for the one before covers none of the new one.
    Seen in an audit: an old report kept a member with a new scope from being woken, and let the run close."""
    start = assignment_start(member)
    return [post for post in posts if post["seq"] > start] if start else posts


def own_report(name, posts):
    """NAME's last report in its own words: its latest FINDING, READY or REVISE, else its hand-back, else None. A
    coordinator's confirmation is filed under the member too, but holds none of what the member covered."""
    mine = [post for post in posts if post["agent"] == name]
    return (next((post for post in reversed(mine) if post.get("kind") in REPORT_KINDS), None)
            or next((post for post in reversed(mine) if is_handback(post)), None))


def newest_statement(member, own):
    """The newest of OWN, MEMBER's posts, that states where its current assignment stands, a report or a hand-back, or
    None. Unlike `own_report`, a hand-back after a report counts: work ran after that report."""
    return next((post for post in reversed(assigned(member, own)) if post.get("kind") in REPORT_KINDS or is_handback(post)), None)


def open_gaps(members, posts):
    """[(name, its newest statement's number or None)] for each member stopped at the context ceiling, live or retired,
    whose scope nobody finished: neither it nor a successor down its `replaced_by` chain has, as its newest statement
    on its current assignment, a report whose `uncovered` field is []. A REVISE, a report with outstanding items or
    with no `uncovered` field, and a hand-back (work ran after the report, and it carries no `uncovered`) leave it open.
    A verifier gives no READY, so it leaves no gap: the candidate still waits for its verdict."""
    mine = {}
    for post in posts:  # indexed once: a long chain of replacements reads each member's posts once
        mine.setdefault(post["agent"], []).append(post)
    newest = {}
    for name, member in members.items():
        if not isinstance(member, dict):  # a hand-edited roster: no entry to read, and it holds no scope
            continue
        newest[name] = newest_statement(member, mine.get(name, []))

    def covered(name):
        seen = set()
        while isinstance(members.get(name), dict) and name not in seen:
            seen.add(name)
            if (newest.get(name) or {}).get("uncovered") == []:
                return True
            name = members[name].get("replaced_by")
        return False
    return [(name, (newest.get(name) or {}).get("seq")) for name, member in members.items()
            if isinstance(member, dict) and member.get("ceiling") and member.get("role") != "verifier" and not covered(name)]


def open_leftovers(name, members, posts):
    """[(number, text)] of what NAME's confirmed report left uncovered and nobody has settled: `confirm` keeps the
    items in the member's `leftover`, {"seq", "items": [{"text", "status": "open", "assigned" or "accepted", "to", "at",
    "why"}]}. One given to a member that was retired since, with nobody in its place and no report after it, is open
    again. A replaced member's items went to its successor with the piece."""
    member = members.get(name)
    left = member.get("leftover") if isinstance(member, dict) else None
    if not isinstance(left, dict) or member.get("replaced_by"):
        return []

    def is_settled(item):
        if item.get("status") != "assigned":
            return item.get("status") == "accepted"
        holder = successor(item.get("to"), members)
        entry = members.get(holder)
        return isinstance(entry, dict) and (not entry.get("killed") or any(
            post["agent"] == holder and post.get("kind") in {"ready", "finding"} and post["seq"] > (item.get("at") or 0) for post in posts))
    return [(number, item["text"]) for number, item in enumerate(left["items"], 1) if not is_settled(item)]


IS_A_WRITER = "is a writer"


def owes_uncovered(name, members):
    """Why NAME's READY must carry `uncovered`, or None: it stopped at the context ceiling, or it took over the scope of
    one that did, and its newest report is what says whether that scope is finished, now and after any later report; or
    it is a writer (`writes`, the hooks' `holdsClaim`), whose undone part holds the candidate back until it is settled."""
    if members[name].get("ceiling"):
        return "stopped at the context ceiling"
    for gap, member in members.items():
        later, seen = member.get("replaced_by") if member.get("ceiling") else None, {gap}
        while later and later not in seen:
            if later == name:
                return "took over @%s's scope, left at the context ceiling" % gap
            seen.add(later)
            later = members.get(later, {}).get("replaced_by")
    return IS_A_WRITER if writes(members[name]) else None


def targets(text, members, *, include_killed=False, sender=None):
    """The names a post reaches: its @name, @group and @all mentions, @verifiers (every verifier) and @dependents (whoever
    depends on SENDER), expanded to live members (or all when include_killed)."""
    mentioned = mentions(text)
    return [n for n, m in members.items() if (include_killed or not m.get("killed")) and (
        mentioned & {"all", n, m.get("group")} or ("verifiers" in mentioned and m.get("role") == "verifier")
        or ("dependents" in mentioned and sender is not None and sender in dependencies(m)))]


def has_pending_milestones(state):
    """Whether STATE is at a milestone boundary or still has started/planned milestones."""
    if state.get("milestone_boundary"):
        return True
    milestones = state.get("milestones")
    return isinstance(milestones, list) and any(
        isinstance(m, dict) and m.get("stage") in ("started", "planned") for m in milestones
    )


def next_milestone_context(state, extra):
    """The --context=N of `milestone --next`'s EXTRA arguments, or None; exits when --binding=KEY names a conversation
    that no longer holds the run (another took it at the boundary)."""
    ctx_val = None
    for arg in extra:
        key, _, value = arg.partition("=")
        if key == "--context" and re.fullmatch(r"\d{1,15}", value, re.ASCII):
            ctx_val = int(value)
        elif key == "--binding" and BIND_KEY.fullmatch(value):
            if state.get("binding") not in (None, value):
                sys.exit("another conversation took this run at the milestone boundary: the next milestone is its to start")
        else:
            sys.exit("milestone --next accepts only --context=N and --binding=KEY")
    return ctx_val
