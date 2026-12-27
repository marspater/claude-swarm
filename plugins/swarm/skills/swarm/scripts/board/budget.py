"""Tokens: what was spent and by whom, each member's share, cold wakes, and when a budget pauses."""
import hashlib
import json
import re
import typing

from .journal import COORDINATOR, LEAD
from .roster import (
    ALLOWANCE, AUTO_MAX, COORDINATOR_BASE, COORDINATOR_PER_MEMBER, DEFAULTS, EFFORT_COST, EFFORT_LEVELS, MEMBER_CAP,
    RESERVE, ROOM_SHARE, SIZES, assigned, context_stop, kind_of, own_report, policy_of, team_of,
)
from .text import NAME

SPEND_FLOOR = 200_000  # a share of less says nothing about the run
SPEND_SHARE, PAIR_SHARE = 1 / 2, 3 / 4  # of the run's tokens with three or more members using any, of the pair's with two
# Spent by a worker or verifier without posting or reading: it is going round in circles. A step is one model response,
# so a long stretch of honest edits stays well under it. Each step re-reads the member's conversation, some 14,000
# charged tokens at 100,000 held, so the token count catches heavy spinning earlier too.
LOOP_STEPS, LOOP_TOKENS = 150, 750_000
# No run is without a bound: one made with no budget named pauses here and the user is asked. Seen live: a run nobody
# had capped spent 7.8M tokens before the user looked. Five members on a task of a few files use about this much.
DEFAULT_BUDGET = 3_000_000
TURNS_KEPT = 2000
MAX_OPTIONS, OPTION_CHARS = 4, 80  # what a `pause` may offer: the question the leader puts to the user takes four, each a button


def budget_usage(state):
    budget = int(state.get("limits", {}).get("budget", "0"))
    total = sum(state.get("usage", {}).get("tokens", {}).values())
    return budget, total


def budget_envelope(state: dict) -> int:
    """The total the user said the run's budget may rise to, or 0 when they named none."""
    return int(state.get("limits", {}).get("budget_envelope") or 0)


def budget_bound(state: dict) -> int:
    """What the run may spend before its budget pauses it: the budget, or the envelope above it. 0 with no budget. What
    tells members the run is nearly spent is measured against this, never against a budget that is about to rise."""
    budget = budget_usage(state)[0]
    return max(budget, budget_envelope(state)) if budget else 0


def raise_to_envelope(state: dict) -> int:
    """Raises a spent budget to the envelope above it, once: from there the run is an ordinary one with that budget.
    The budget it replaced, or 0 when there was nothing to raise. No pause is touched, whatever set it."""
    budget, total = budget_usage(state)
    if not budget or total < budget or budget_bound(state) == budget:
        return 0
    state["limits"]["budget"] = str(budget_envelope(state))
    if state.get("auto_budget"):
        state["auto_budget"] = "fixed"  # the team's allocation no longer sets it, or it would fall and rise again
    return budget


def envelope_note(state: dict) -> str:
    """What to say of the envelope beside the budget's figure, or nothing when the user named none."""
    budget, envelope = budget_usage(state)[0], budget_envelope(state)
    if not envelope:
        return ""
    return " (rises once to the user's envelope of %s)" % f"{envelope:,}" if envelope > budget else " (the user's envelope)"


def budget_pause(state):
    """Whether the run's pause is its budget's, by the field that says why it paused."""
    return state.get("paused_by") == "budget"


def is_held(member: dict) -> bool:
    """Whether MEMBER is held by `pause NAME`, by the field that says why it is paused, never by its reason's words."""
    return bool(member.get("paused")) and member.get("paused_by") == "pause"


def decision_of(paused: dict) -> dict:
    """The `options` and `recommend` that `pause` recorded on PAUSED, the run's state or a held member: {} for a pause
    of any other cause, whatever an earlier one left there (tests/parity.json `holds`)."""
    decision = paused.get("decision")
    return dict(decision) if is_held(paused) and isinstance(decision, dict) else {}


def decision_args(args: "list[str]") -> "tuple[list[str], dict]":
    """ARGS of a `pause` without its `--options=` and `--recommend=`, and the decision they put. ValueError says what is wrong."""
    rest, decision = [], {}
    for arg in args:
        if arg.startswith("--options="):
            try:
                options = json.loads(arg[len("--options="):])
            except ValueError:
                options = None
            if (not isinstance(options, list) or not 2 <= len(options) <= MAX_OPTIONS
                    or not all(isinstance(one, str) and one.strip() and len(one) <= OPTION_CHARS and "\n" not in one for one in options)
                    or len({one.strip() for one in options}) != len(options)):
                raise ValueError('--options is a JSON list of 2 to %d different answers of one line, at most %d characters '
                                 'each, such as ["ship it", "wait"]' % (MAX_OPTIONS, OPTION_CHARS))
            decision["options"] = [one.strip() for one in options]
        elif arg.startswith("--recommend="):
            decision["recommend"] = arg[len("--recommend="):].strip()
        else:
            rest.append(arg)
    if "recommend" in decision and decision["recommend"] not in decision.get("options", ()):
        raise ValueError("--recommend names one of the --options, word for word")
    return rest, decision


def held_name(words: "list[str]", members: "typing.Iterable[str]") -> str:
    """The member that a `pause` of WORDS, its decision already taken out, holds, or "" for a pause of the run: a first
    word that names one of MEMBERS, or an @name of nobody, which the caller refuses. Mirrored by `heldName` in
    hooks/lease.ts, which keeps the leader to the run's own pause (tests/parity.json `held_names`)."""
    word = words[0] if words else ""
    name = word.lstrip("@").lower()
    return name if name in members or (word.startswith("@") and NAME.fullmatch(name)) else ""


def hold(entry: dict, reason: str, decision: dict) -> None:
    """Pause ENTRY, the run's state or a member, for REASON until `resume`, with the DECISION it waits for."""
    entry["paused"], entry["paused_by"] = reason, "pause"
    entry.pop("decision", None)
    entry.pop("held_for", None)
    if decision:
        entry["decision"] = decision


def spent(budget):
    return f"token budget of {budget} spent"


def usage_key(member):
    """The key a member's usage is kept under: a hash of its agent address, which the hooks report turns by."""
    return hashlib.sha256(("swarm-agent:" + member.get("id", "")).encode()).hexdigest()


def usage_keys(member):
    """Every key MEMBER's usage is kept under: its address now and each it restarted from (`spent_as`). Seen in an
    audit: a member restarted on a new address showed no tokens, and its cap counted from zero again."""
    earlier = member.get("spent_as")
    return {usage_key(member), *(earlier if isinstance(earlier, list) else ())}


def charged_member(state, actor):
    """The roster name a turn's token report was charged to: the coordinator, the member holding that usage key, or
    the key itself when the roster holds no such member (an agent the board never registered)."""
    if actor == COORDINATOR:
        return COORDINATOR
    for name, member in (state.get("members") or {}).items():
        if name != COORDINATOR and member.get("id") and actor in usage_keys(member):
            return name
    return actor


def readdressed(state, member):
    """Keeps what MEMBER spent at its address now, as it moves to another. An address that spent nothing, such as one
    recorded by mistake, is not kept: another member may own it, and its spend would count twice."""
    key = usage_key(member)
    if member.get("id") and key in state.get("usage", {}).get("tokens", {}) and key not in member.setdefault("spent_as", []):
        member["spent_as"].append(key)


def used_by(state, member):
    tokens = state.get("usage", {}).get("tokens", {})
    return sum(tokens[key] for key in usage_keys(member) if type(tokens.get(key)) is int)


def keys_by_name(members):
    """{name: the keys its usage is kept under}, the coordinator's included, and the leader's, which is no member."""
    return {**{name: {COORDINATOR} if name == COORDINATOR else usage_keys(member) for name, member in members.items()}, LEAD: {LEAD}}


def member_budget(state, member):
    return int(member.get("budget") or state.get("limits", {}).get("member_budget")
               or member.get("alloc", 0) * MEMBER_CAP)


def allocation(state):
    """Each active member's share of an allocated budget, the coordinator's, and the reserve."""
    team = {name: m for name, m in team_of(state["members"]).items() if not m.get("killed")}
    # Size sets the effort when none is named, so it is counted once: only an effort named for the member, against
    # its type's default, moves the share again.
    def named(m):
        effort = m.get("effort")
        if effort not in EFFORT_LEVELS or m.get("sized"):
            return 1
        base = DEFAULTS.get(kind_of(m), ("", ""))[1]
        return EFFORT_COST[effort] / EFFORT_COST.get(base, 1)
    shares = {name: round(ALLOWANCE.get(kind_of(m), ALLOWANCE["worker"]) * SIZES.get(m.get("size") or "m", 1) * named(m))
              for name, m in team.items()}
    return shares, COORDINATOR_BASE + COORDINATOR_PER_MEMBER * len(team), int(sum(shares.values()) * RESERVE)


def allocate(state):
    """While the budget is the board's to set and nobody has started, it follows the planned team. It freezes when the
    first member starts: from then on only the user's word (`limit budget=`) moves it, so a coordinator cannot raise
    its own bound by adding members. Never stored at or below what is used, which would pause the run at once, nor over
    the envelope the user named."""
    members = state.get("members", {})
    team = team_of(members) if COORDINATOR in members else {}
    if not state.get("auto_budget") or not team:
        return
    shares, coordinator, reserve = allocation(state)
    if state["auto_budget"] is not True or any(m.get("id") for name, m in members.items() if name != COORDINATOR):
        state["auto_budget"] = "fixed"  # for good: a retired first member does not open it again
        # The total stays, but a member added since still gets a share to be stopped at: with none it could spend
        # whatever the run has left. Shares already given are kept.
        for name in shares:
            members[name].setdefault("alloc", shares[name])
        return
    for name, member in members.items():  # a member retired before any start gives its share back
        if name in shares:
            member["alloc"] = shares[name]
        else:
            member.pop("alloc", None)
    total = min(sum(shares.values()) + coordinator + reserve, AUTO_MAX, budget_envelope(state) or AUTO_MAX)
    if total > budget_usage(state)[1]:
        state.setdefault("limits", {})["budget"] = str(total)


def team_estimate(state: dict) -> int:
    """What the team as it is registered is expected to spend, the coordinator's part and the reserve included."""
    shares, coordinator, reserve = allocation(state)
    return sum(shares.values()) + coordinator + reserve


def keep_figures(state: dict) -> None:
    """Keep the team's estimate in the run while it has a budget (`estimate`, which the hooks read), and the budget it had
    when its first member started (`budget_start`). A closed run keeps both as they stood: `kill` retires the team."""
    members = state.get("members", {})
    if state.get("closed") or COORDINATOR not in members:
        return
    team = team_of(members)
    if budget_usage(state)[0] and team:
        state["estimate"] = team_estimate(state)
    else:
        state.pop("estimate", None)
    if any(member.get("id") for member in team.values()):
        state.setdefault("budget_start", budget_usage(state)[0])


def budget_line(state: dict) -> str:
    """The run's budget as it stands and who sets it: the figure the user is told, read here and never from memory. Seen
    live: a leader told the user "default 3M" of a run the board had set to 2,580,000, which then paused under it."""
    budget = budget_usage(state)[0]
    if not budget:
        return "budget: none, so nothing pauses this run"
    if not state.get("auto_budget"):
        return f"budget: {budget:,} tokens, as the user set it"
    if state["auto_budget"] is True:
        return (f"budget: {budget:,} tokens for now. The board sets it from the registered team until the first member "
                "starts, and it is fixed then: quote no figure as final before that, and read it with status")
    return f"budget: {budget:,} tokens, fixed when the first member started. Only the user raises it"


def outgrown(state: dict) -> str:
    """What to say when a member registered after the budget was fixed brings the team's estimate past it, else ''. The
    total stays: the member gets a share to be stopped at, and more tokens are the user's to give."""
    bound = budget_bound(state)
    if not bound or state.get("auto_budget") in (None, True):
        return ""
    estimate = team_estimate(state)
    if estimate <= bound:
        return ""
    return (f"{budget_line(state)}. This team is now estimated at {estimate:,}, so the run may pause before it is done: ask "
            "the user now whether to raise it, and once they name a figure run limit --raise budget=<tokens>")


def pause_over_budget(state, names):
    """Pauses each of NAMES already at its own budget, as `account` does when a turn crosses it: a budget lowered
    under what a member has spent stops it now, not a turn later."""
    for name in names:
        member = state["members"][name]
        own = member_budget(state, member)
        if (name != COORDINATOR and not member.get("killed") and member.get("id") and own
                and used_by(state, member) >= own):
            if is_held(member):  # the hold already stops it, and `resume` refuses it until the budget is raised
                continue
            # Already paused, it keeps its pause, under the budget now in force, as the run's own pause does.
            was, member["paused"] = member.get("paused"), spent(own)
            member.pop("paused_by", None)
            if not was:
                print("paused: @%s, %s. With the user's word, raise it with member %s budget=+<tokens>, then resume %s" % (name, member["paused"], name, name))


def progress(state, member):
    """Note that MEMBER posted or read: the loop check counts its turns and tokens from here. True when that changed."""
    usage, key = state.get("usage", {}), usage_key(member)
    mark = [usage.get("steps", {}).get(key, 0), usage.get("tokens", {}).get(key, 0)]
    if not member.get("id") or mark == usage.get("marks", {}).get(key, [0, 0]):
        return False
    usage.setdefault("marks", {})[key] = mark
    return True


# The name the hooks add to a step's tool counts when one of its calls changed a file: `account` takes it out again, so no
# figure of `stats` counts it as a tool, and logs it as the step's `edited`. Mirrors hooks/text.ts EDIT_MARK (tests/parity.json `edit_mark`).
EDIT_MARK = "edited"
# What the coordinator chooses from when `stalled` holds a member.
STALL_OPTIONS = ("continue", "narrow the brief", "replace")


def showed(state: dict, member: dict) -> bool:
    """Note that MEMBER posted or changed a file: `stalled` counts its steps from here. True when that changed."""
    usage, key = state.get("usage", {}), usage_key(member)
    mark = [usage.get("steps", {}).get(key, 0), 0]
    if not member.get("id") or mark == usage.get("shown", {}).get(key, [0, 0]):
        return False
    usage.setdefault("shown", {})[key] = mark
    return True


def stalled(state: dict, member: dict) -> "tuple[str, int]":
    """("ask" | "held" | "", steps) for a step of MEMBER just counted: at `stall_steps` with no post and no edit it is
    asked once where it stands, and as many steps again hold it, with STALL_OPTIONS for the coordinator."""
    limit, usage, key = policy_of(state)["stall_steps"], state["usage"], usage_key(member)
    mark = usage.get("shown", {}).get(key, [0, 0])  # steps when it last posted or edited, and whether it was asked since
    steps = usage.get("steps", {}).get(key, 0) - mark[0]
    if limit == "off" or steps < int(limit) * (2 if mark[1] else 1):
        return "", steps
    if not mark[1]:
        usage.setdefault("shown", {})[key] = [mark[0], 1]
        return "ask", steps
    showed(state, member)  # once resumed it has the whole stretch again
    hold(member, "%d model steps with no post and no edit" % steps, {"options": list(STALL_OPTIONS)})
    member["held_for"] = COORDINATOR
    return "held", steps


# What a report spent before weighting, and what started its turn: `<wake>:<fresh input>,<cache writes>,<cache reads>,<output>`.
# A step's report ends with the context that step read (`,<held>`): a turn's end sums several steps and says none.
USAGE_DETAIL = re.compile(r"([a-z]+(?:\+[a-z]+){0,3}):([0-9]{1,15}),([0-9]{1,15}),([0-9]{1,15}),([0-9]{1,15})(?:,([0-9]{1,15}))?")
TOOLS_DETAIL = re.compile(r"tools=([A-Za-z0-9_-]{1,80}:[1-9][0-9]{0,9}:[0-9]{1,15}(?:,[A-Za-z0-9_-]{1,80}:[1-9][0-9]{0,9}:[0-9]{1,15}){0,11})")
# How long a conversation's prompt cache stays warm with no read of it, in seconds: five minutes, the default TTL
# (the extended one is an hour and costs more to write). A step that resumes a member after a longer gap has to read
# its whole context again at full input price, which `stats` counts as a cold wake and prices as the reread tax.
CACHE_TTL_SECONDS = 300
# A step whose cache read is under this share of the context it held, and which wrote back at least the second share
# of it, paid for the whole context again: that is a cold prompt, whatever the gap before it was (a re-read the cache
# could not serve: a compaction, a changed prefix, a member resumed in another process).
COLD_READ_SHARE, COLD_WRITE_SHARE = 0.1, 0.5
# The cold steps `stats` groups by the context they re-read: bands of this many tokens, the last one open.
COLD_BAND, COLD_BANDS = 25_000, 8


def epoch_second(value):
    """VALUE as a UTC epoch second, or None when it is no such figure: a whole number of at least one, written as an
    int or as a float naming one (a hand-edited roster, tests/parity.json `cold_wakes`). A bool is no second, and
    neither is a string, a fraction or a negative."""
    if value is True or value is False:
        return None
    whole = type(value) is float and value.is_integer()
    return int(value) if (type(value) is int or whole) and value >= 1 else None


def cold_wake(member, now):
    """Whether waking MEMBER at NOW found its prompt cache gone: its last charged step is further back than the
    cache's TTL, so the whole context it holds is read again at full input price instead of out of the cache.

    It reads the member record and nothing else, which is what keeps a wake from depending on the run's debug log.
    A member that never stepped has no `last_step_at` and no cache of its own to lose: that is no cold wake, so the
    rule never claims a re-read it cannot price.
    """
    last = epoch_second(member.get("last_step_at"))
    return last is not None and now - last > CACHE_TTL_SECONDS


def read_whole(held: int, read: int, wrote: int) -> bool:
    """Whether a step that held HELD tokens found no cache: it READ almost none of them back, and WROTE most anew."""
    return read < held * COLD_READ_SHARE and wrote >= held * COLD_WRITE_SHARE


def heavy(name: str, member: dict, posts: "list[dict]", policy: dict, share: float = 1) -> bool:
    """Whether, under POLICY (`policy_of`), waking NAME would only pay for its context again: a member past its context stop whose report is
    on the board. With no report it is woken once more, to write one: its tools are stopped, its work is not lost.
    A verifier's report is the verdict that ended its pass past the stop (`reason`), never a fail: more may follow it.
    SHARE of the stop counts as past it for whoever asks less than a wake (`is_spent`)."""
    stop = context_stop(kind_of(member), policy)
    if stop is None or member.get("killed") or int(member.get("held", 0)) < int(share * stop):
        return False
    mine = assigned(member, posts)
    if member.get("role") == "verifier":
        return any(post["agent"] == name and post.get("reason") == "ceiling" for post in mine)
    return own_report(name, mine) is not None


DETAIL_COLUMNS = ("Steps", "Fresh input", "Cache writes", "Cache reads", "Output")


def parse_tools_detail(raw):
    """Parse `tools=Name:calls:bytes,...`; return None when malformed so the charge still lands."""
    match = TOOLS_DETAIL.fullmatch(raw)
    if not match:
        return None
    parsed = {}
    for entry in match.group(1).split(","):
        name, calls, nbytes = entry.split(":")
        prev = parsed.get(name)
        parsed[name] = {
            "calls": (prev["calls"] if prev else 0) + int(calls),
            "bytes": (prev["bytes"] if prev else 0) + int(nbytes),
        }
    return parsed


END_CHARGE = "end=1"  # the hooks' mark on a turn's end report: the part of the turn no step of it reported
# What the user's conversation spent outside the run it drives, kept under `usage.apart` by these names and in no total
# a budget reads: `before` the run was bound (the hooks' own mark on that charge), and once it `landed` and only `close`
# is owed (`account` decides that). Seen live: 541,628 tokens of the two in a run of 2.9M, which paused it.
BEFORE, LANDED = "before", "landed"
BEFORE_CHARGE = "apart=" + BEFORE


def apart_tokens(state: dict, phase: str, actor: str) -> int:
    """What ACTOR's conversation spent in PHASE (BEFORE or LANDED), outside the run's budget."""
    apart = state.get("usage", {}).get("apart")
    count = ((apart.get(phase) or {}).get("tokens") or {}).get(actor) if isinstance(apart, dict) else None
    return count if type(count) is int else 0


def advisor_limit(state: dict) -> int:
    """The advisor calls each member may make (`limit advisor_calls=`), or 0 for no limit."""
    return int(state.get("limits", {}).get("advisor_calls") or 0)


def cap_advisor(state: dict, member: dict) -> None:
    """The cap MEMBER's requests carry from its first one on, as it takes a new address: changed later it would edit the
    tools of a conversation under way, which rewrites its cache and voids its thinking. A later `limit` still pauses it."""
    if advisor_limit(state):
        member["advisor_calls"] = advisor_limit(state)
    else:
        member.pop("advisor_calls", None)


def advisor_answers(state: dict, member: dict) -> int:
    """How many advisor answers MEMBER was charged for, at every address it had. One the host bills no figure of its own
    for (an advisor on the member's own model) is not among them: only the request's own cap holds that one."""
    detail = state.get("usage", {}).get("detail", {})
    return sum(row[0] for key in usage_keys(member) if (row := detail.get(key, {}).get("advisor")))


def member_stop(state: dict, member: dict) -> "dict[str, str]":
    """The fields that pause MEMBER once it is past a limit of its own, {} while it is not."""
    own, calls = member_budget(state, member), advisor_limit(state)
    if own and used_by(state, member) >= own:
        return {"paused": spent(own)}
    if calls and advisor_answers(state, member) > calls:
        return {"paused": "limit of %d advisor call(s) passed" % calls, "paused_by": "advisor"}
    return {}


def pause_remedy(name: str, pause: dict) -> str:
    """What lifts PAUSE, the fields one of NAME's own limits (`member_stop`) or a hold sets, and the `resume` that ends it."""
    if is_held(pause):
        return "Once what it waits for is settled, resume %s" % name
    if pause.get("paused_by") == "advisor":
        return "Raise the limit with limit advisor_calls=<count>, or lift it with limit advisor_calls=, then resume %s" % name
    return "With the user's word, raise it with member %s budget=+<tokens>, then resume %s" % (name, name)


def room_left(state: dict, member: dict) -> "str | None":
    """The figures of an investigator not yet told so that is far below every bound (ROOM_SHARE), or None: its context
    stop, and each budget that is set. One at its ceiling, paused or with no held figure on record has none."""
    if (kind_of(member) != "investigator" or member.get("room_told") or member.get("ceiling") or state.get("paused")
            or member.get("paused") or type(member.get("held")) is not int):
        return None
    stop, own, used = context_stop("investigator", policy_of(state)), member_budget(state, member), used_by(state, member)
    run_budget, total = budget_bound(state), budget_usage(state)[1]
    if (stop is None or member["held"] >= int(ROOM_SHARE * stop) or (own != 0 and used >= ROOM_SHARE * own)
            or (run_budget != 0 and total >= ROOM_SHARE * run_budget)):
        return None
    spend = f", member budget {used:,}/{own:,}" if own > 0 else ""
    spend += f", run budget {total:,}/{run_budget:,}" if run_budget > 0 else ""
    return f"held {member['held']:,} of {stop:,} stop{spend}"
