"""Who is woken by what: the coordinator's wakes, a member's turn, and deliveries that went unanswered."""
import json
import time

from common import atomic_write

from .journal import COORDINATOR, LATE_NOTICE, LEAD, event, run_file, saved_keys
from .lease import ROLLOVER
from .posts import OWN_WORK_CAUSES, runnable, unread_of
from .roster import successor

WAKE_LEASE_SECONDS = 15
WAKE_ATTEMPTS = 3
# The wake decisions already written to the log above, so a poll that reads the same ones again writes no line twice.
SUPPRESSED_FILE = ".wake-suppressed"
SUPPRESSED_EVENTS = 50  # ledger lines one poll writes at most: a longer backlog catches up on the polls after it
# A route whose post the coordinator reads when it next acts, and is not woken for: the failure is the start commit's,
# not the candidate's, so a turn spent on it decides nothing (seen live: 135k tokens to learn that), and one the engine
# gave to the worker it belongs to (one-owner) was already woken there, so the coordinator has no ruling to make.
# Green checks whose verifier the hooks start (hooks-start) tell of a start that asks nothing: one that fails wakes it as
# `unstarted`.
HOOKS_START = "hooks-start"
NO_WAKE_ROUTES = ("failing-before", "one-owner", HOOKS_START)


def wakes_coordinator(occasion):
    """Whether OCCASION wakes the coordinator, and under what trigger, or None. Mirrors hooks/roster.ts wakesCoordinator."""
    on = occasion.get("on")
    policy = occasion.get("policy") or {}
    if on == "post":
        return post_wake(occasion, policy)
    if on == "turn-end":
        return turn_end_wake(occasion, policy)
    if on == "unstarted":
        # Under auto_spawn: a start the hooks make asks nothing of the coordinator, and one they could not make asks once.
        if occasion.get("start"):
            return "spawn" if occasion["start"] == "failed" else None
        # With auto_handover the engine itself registers members nobody else tells the coordinator of.
        return "spawn" if policy.get("wake_on_ready") == "off" or policy.get("auto_handover") == "on" else None
    if on == "idle":
        return "idle"
    if on == "pause":
        return "pause"
    if on == "closed":
        return "approval" if occasion.get("closed_by") == "engine" else None
    return None


def post_wake(occasion, policy):
    """wakes_coordinator for a post: its marks first, then its kind."""
    post = occasion.get("post") or {}
    if COORDINATOR not in (post.get("to") or ()):
        return None
    if post.get("agent") == LEAD:  # the user's own word, asked or told: no policy key holds it back
        return "unread"
    if post.get("approval"):
        return "approval"
    if post.get("milestone"):
        return "milestone"
    if post.get("check"):
        route = post.get("route")
        # A check the start commit fails belongs to no worker: nobody is given a turn for it. One the board routed to
        # its owner is that owner's wake only while the owner can take it, and the coordinator's otherwise — the rule
        # the verdict side reads (`fail_owned`), which is why a paused, held or exhausted owner wakes the coordinator.
        # Final checks that end green although one fails as the start commit does wait on this turn: only it lands them.
        is_landable = post["check"].get("state") == "green"
        if route == HOOKS_START or (route == "failing-before" and not is_landable) or (route == "one-owner" and occasion.get("rejects_ready")):
            return None
        return "route" if route else "check"
    if post.get("ask") is True:
        return None if post.get("granted") is True else "unread"
    if "ask" not in post or post.get("notice"):
        return "unread"
    if post.get("outcome"):
        return outcome_wake(post, occasion, policy)
    return kind_wake(post, occasion, policy)


def wakes_lead(occasion):
    """Whether OCCASION wakes the leader of a run an agent coordinates, and under what trigger, or None: what only the
    user can settle, and the run's end. Everything else is the coordinator's. Mirrors hooks/roster.ts wakesLead."""
    on = occasion.get("on")
    policy = occasion.get("policy") or {}
    if on == "post":
        post = occasion.get("post") or {}
        approval = post.get("approval")
        if post.get("ask") is True and LEAD in (post.get("to") or ()):
            return "ask"
        if post.get("notice") == LATE_NOTICE and LEAD in (post.get("to") or ()):
            return "late"
        # A landed candidate's close waits on the user. A refused accept names a `why`, which is the coordinator's to settle.
        return "approval" if isinstance(approval, dict) and approval.get("what") == "close" and policy.get("close") == "user" else None
    if on == "accept":  # a candidate that passed and waits on the word `accept=user` keeps for the user
        return "approval" if policy.get("accept") == "user" else None
    if on == "pause":
        return "pause" if occasion.get("paused_by") in ("budget", "milestone-budget", "pause") else None  # its coordinator pauses it for the user
    if on == "closed":
        return None if occasion.get("closed_by") == "user" or occasion.get("killed") else "closed"
    if on == "finished":  # every report is in and nothing is left to do or to land: an audit ends here, with no candidate to say so
        return "finished"
    if on == "revoked":  # a rollover has a successor on its way
        return "revoked" if occasion.get("why") and occasion.get("why") != ROLLOVER else None
    return None


def outcome_wake(post, occasion, policy):
    """post_wake for a verdict: a full PASS of an isolated candidate waits under preapproved accept, since accepting one
    lands it without a turn, and a FAIL whose defects are all its rejected workers' own work, with a plan standing to
    route the rework, is already their wake.

    A shared candidate's acceptance leaves its commit owed (`commit_owed`) — the acceptance prints the command and
    nothing runs it — so its PASS wakes the coordinator for the turn that commits. Suppressing that wake is the stall
    this rule once shipped without the engine-owned commit that would have made it safe. A PASS whose final checks start
    with it (`final_due`) can be accepted only once they end, and the post of that end is the wake."""
    if post.get("outcome") == "pass" and post.get("final_due") is True:
        return None
    if (post.get("outcome") == "pass" and policy.get("accept") == "preapproved"
            and post.get("partial") is not True and post.get("mode") == "isolated"):
        return None
    if post.get("outcome") == "fail" and fail_owned(post, occasion.get("plan"), occasion.get("rejects_ready")):
        return None
    return "unread"


def fail_owned(post, plan, rejects_ready):
    """Whether POST is a FAIL every finding of which belongs to a worker it rejects and addressed: those workers were
    woken with the verdict itself, so the coordinator has nothing to decide and a turn would only relay it.

    A plan standing matters: with no milestone to route the rework, the coordinator's own judgement is what starts it.
    Every finding must name a cause a rejected worker's own change explains (`OWN_WORK_CAUSES`): a seam, an integration,
    a design or a spec miss is not that worker's to settle, and a finding recorded before causes existed cannot be read
    as owned. A ruling kept `open` is a worker's dispute over a defect. Fails closed: anything it cannot read as owned
    wakes the coordinator, as before."""
    rejects = post.get("rejects")
    raised = post.get("raised")
    named = post.get("to")
    if not plan or not isinstance(rejects, list) or not rejects:
        return False
    if not isinstance(raised, list) or not raised:
        return False
    if not isinstance(named, list) or not all(name in named for name in rejects):
        return False
    # A verdict nobody can act on is no wake: waking the rejected worker is the whole of this verdict's arrival only
    # when that worker can take a turn. At its ceiling, paused or retired with nothing in its place it cannot, and a
    # suppressed wake would leave the rework to nobody at all.
    if not rejects_ready:
        return False
    # One an earlier review missed (`missed`) is no fault of the rework: whether the piece grows by it is a decision.
    if any(not isinstance(entry, dict) or entry.get("missed") or entry.get("cause") not in OWN_WORK_CAUSES for entry in raised):
        return False
    rulings = post.get("rulings")
    if rulings is None:  # a verdict that named no ruling has none open
        return True
    # A rulings field nobody can read as a mapping is read as open, as the hooks read it: fail closed.
    return isinstance(rulings, dict) and "open" not in rulings.values()


def kind_wake(post, occasion, policy):
    """post_wake past the marks: a hand-back, then the post's kind."""
    if post.get("handback") is True:
        if occasion.get("ceiling"):
            return "unread"
        return "unread" if policy.get("wake_on_turn_end") == "on" else None
    kind = post.get("kind")
    if kind == "ready":
        return ready_wake(post, occasion, policy)
    if kind == "revise":
        return "unread" if policy.get("wake_on_ready") == "on" else None
    if kind == "finding":
        return "unread"
    if kind == "grant":
        return None
    return "unread" if policy.get("wake_on_note") == "on" else None


def ready_wake(post, occasion, policy):
    """kind_wake for a READY: it wakes when it leaves scope uncovered, owes a prepare, or is a ceiling's or a consult's.
    An uncovered piece the run has a successor for wakes nobody here (`occasion["successor"]`): the member registered in
    that place can take a turn, so the piece is carried without a decision. With no such successor an uncovered piece
    nobody else would pick up is the coordinator's — a wake that fires needlessly costs one turn, one that hides a piece
    costs the run."""
    uncovered = post.get("uncovered")
    if occasion.get("ceiling") or occasion.get("consult") or post.get("owes_prepare") is True:
        return "unread"
    # A run that asked to be woken on every READY is woken on this one too: its own setting outranks the branch below.
    if policy.get("wake_on_ready") == "on":
        return "unread"
    if isinstance(uncovered, list) and uncovered:
        return None if occasion.get("successor") is True else "unread"
    return None


def turn_end_wake(occasion, policy):
    if policy.get("wake_on_turn_end") == "on" or occasion.get("status") != "completed":
        return "member"
    return "member" if occasion.get("handback") else None


def unwoken_of(name, members, posts):
    """The unread posts nobody has woken NAME for yet. A verifier that waits for a candidate (`checks_held`) owes none:
    everything addressed to it is read with the candidate, and nothing else is its work."""
    if members[name].get("checks_held") == "1":
        return []
    return [n for n in unread_of(name, members, posts) if n > members[name].get("last_nudged_seq", 0)]


def unreachable(name, members, posts):
    owed, claim = unwoken_of(name, members, posts), members[name].get("wake_claim", {})
    # The last attempt has its lease to succeed in before the member counts as unreachable.
    # Failed attempts belong to the member, so a mention newer than the claim does not hide them.
    return bool(owed) and claim.get("attempts", 0) >= WAKE_ATTEMPTS and claim.get("until", 0) <= time.time()


def ignored(name, members, posts):
    """Woken WAKE_ATTEMPTS times in a row and still has not read its mentions."""
    return bool(unread_of(name, members, posts)) and members[name].get("told", {}).get("times", 0) >= WAKE_ATTEMPTS


def can_receive_turn(member, name=None, startable=()):
    """Whether MEMBER can be given another step now: registered, not retired or paused, under its ceiling, not held for
    a milestone that has not started (`runnable` refuses to start such a one), and not out of wake attempts (`claim`
    stamps no further claim on a member that has had `WAKE_ATTEMPTS` until `retry` or a delivery clears them).

    A member that has never started is no route either until the engine can start it: NAME absent from STARTABLE (the
    `unstarted` items `attention` builds, from `runnable`) means nothing would run on a wake delivered to it, so being
    registered is not enough. One already started keeps taking turns whatever its dependencies say.

    Told `WAKE_ATTEMPTS` times with what it was told still unread, a member is no route either (`ignored`): the wake
    reached nothing, whatever its agent id says.

    One predicate for both sides of a wake: a READY leaves the coordinator asleep while somebody can act on it, and a
    FAIL keeps it awake while nobody can."""
    if not isinstance(member, dict):
        return False
    # One on call answers whatever milestone runs: its own has landed.
    if (member.get("milestone_held") == "1" and member.get("on_call") != "1") or member.get("killed") or member.get("ceiling") or member.get("paused"):
        return False
    if "id" not in member and (name is None or name not in startable):
        return False
    told = member.get("told")
    if isinstance(told, dict) and told.get("times", 0) >= WAKE_ATTEMPTS and told.get("seq", 0) > member.get("last_read_seq", 0):
        return False
    claim = member.get("wake_claim")
    if not isinstance(claim, dict):
        return True
    attempts = claim.get("attempts")
    return (attempts if isinstance(attempts, int) else 0) < WAKE_ATTEMPTS


def available_to_act(name, members, startable=()):
    """Whether a wake for NAME's piece reaches somebody else: the member registered in its place, when there is one, and
    only while that one can receive a turn (started, or one the engine can start: STARTABLE). NAME itself never
    qualifies — a member that ended its turn is addressed by nothing, so being able to receive a turn is no delivery
    route for its own piece, which without a successor only the coordinator can hand on (the READY side;
    `rejects_ready` adds the member itself, since a verdict addresses it)."""
    handed = successor(name, members)
    return handed != name and can_receive_turn(members.get(handed), handed, startable)


# The reasons a wake the rules would have taken is held back, each one the engine's own decision and no reading of
# words: an owned FAIL, a READY a successor the post reached carries, and a check the board routed to its owner.
SUPPRESSIONS = {"owned-fail": "a FAIL whose findings are its rejected workers' own",
                "ready-successor": "a READY's uncovered scope a successor was told about",
                "one-owner": "a check the board routed to its owner",
                "failing-before": "a check the start commit fails the same way",
                HOOKS_START: "green checks whose verifier the hooks start"}


def suppression_of(occasion, successor_now, rejects_now):
    """The reason OCCASION wakes nobody where the rules would have, or None: the same decision with every suppression
    out of the way is what says a wake was held back rather than never owed.

    All but one of the routes are the wake rules' own decisions and nothing was routed to an owner; only a check the
    board gave to the worker that owns it is `one-owner`. A baseline failure (`failing-before`) belongs to the start
    commit, so the ledger says so rather than crediting a worker with a failure it never owned."""
    post = occasion.get("post") or {}
    if wakes_coordinator(dict(occasion, successor=False, rejects_ready=False, post=dict(post, route=None))) is None:
        return None
    # The route names the decision where there is one: a check the board gave to an owner is that owner's and a
    # baseline failure is the start commit's, whatever shape the post was written in.
    route = post.get("route")
    if route in NO_WAKE_ROUTES:
        return route
    if rejects_now and post.get("outcome") == "fail":
        return "owned-fail"
    if successor_now:
        return "ready-successor"
    return "one-owner"


def record_suppressed(d, suppressed, seen=0):
    """One `wake-suppressed` event per new one of SUPPRESSED ([(seq, why)]), and none twice: the decision is read on
    every poll, so the ledger keeps the decisions it has written and writes each once.

    A decision is one post's reason (`seq:why`), kept rather than a watermark: whether a post wakes the coordinator can
    change under it — a `retry` makes a rejected worker wakeable and its post suppressed — so a post older than the
    newest one written may still owe a line, and only the key it would be written as says whether it has one. Keys at
    or below SEEN (the posts the coordinator has read) are dropped: a decision there is no saving any more, and the
    set stays the size of the unread posts. One poll writes SUPPRESSED_EVENTS lines at most, so a backlog costs that
    much per poll and the rest comes on the next one. Best effort, under no lock: what it cannot write costs a line in
    the ledger, never the read it was made for."""
    if not suppressed or d is None:
        return
    try:
        with open(run_file(d, SUPPRESSED_FILE), encoding="utf-8") as f:
            kept = saved_keys(json.load(f))
    except (OSError, ValueError):
        kept = set()
    stored = kept
    kept = {key for key in kept if not key.split(":")[0].isdigit() or int(key.split(":")[0]) > seen}
    fresh = [key for key in dict.fromkeys("%d:%s" % (seq, why) for seq, why in sorted(suppressed)) if key not in kept]
    written = fresh[:SUPPRESSED_EVENTS]
    keys = kept | set(written)
    if not written and keys == stored:  # nothing new and nothing to forget
        return
    for key in written:
        seq, _, why = key.partition(":")
        event(d, "wake-suppressed", seq=int(seq), why=why, rule=SUPPRESSIONS.get(why, ""))
    try:
        atomic_write(run_file(d, SUPPRESSED_FILE), json.dumps({"keys": sorted(keys)}))  # puts a file in a link's place
    except OSError:
        pass


def ready_successor(post, members, startable=()):
    """Whether a READY's uncovered piece is carried without a decision: the member registered in the author's place can
    take a turn, and the post reaches it. A READY names the coordinator and nothing else, so a successor the post never
    addressed may not know the piece exists, and the wake stays."""
    handed = successor(post.get("agent"), members)
    return (handed != post.get("agent") and handed in (post.get("to") or ())
            and can_receive_turn(members.get(handed), handed, startable))


def rejects_ready(post, members, startable=()):
    """Whether every worker POST rejects can be woken with it: a verdict is their own wake only when it lands, and a
    worker at its ceiling, paused, retired, held for a milestone, never started where nothing can start it, or with
    nobody to take its place cannot act on one. Fail-closed: a name the board cannot read wakes the coordinator."""
    rejects = post.get("rejects")
    if not isinstance(rejects, list) or not rejects:
        return False
    for name in rejects:
        if not isinstance(name, str) or name not in members:
            return False
        # The verdict is addressed to the worker, so delivery to it is a route: it or its successor can take the turn.
        if not (can_receive_turn(members[name], name, startable) or available_to_act(name, members, startable)):
            return False
    return True


def upstream_block(dep: str, member: dict, members: dict, posts: list, ready, held) -> "str | None":
    """Why DEP, which MEMBER waits on, holds it up, or None when it does not (yet)."""
    upstream = members.get(dep, {})
    if not upstream:
        return "is missing"
    if upstream.get("killed"):
        return "was retired"
    if upstream.get("paused"):
        return "is paused: %s" % upstream["paused"]
    if unreachable(dep, members, posts):
        return "is unreachable"
    if ignored(dep, members, posts):
        return "is ignoring its mentions"
    if "id" not in upstream and "id" in member and runnable(dep, members, posts, ready, held):
        return "was never started"
    return None
