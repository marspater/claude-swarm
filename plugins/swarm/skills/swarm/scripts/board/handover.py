"""What a member leaves to its successor, and a milestone's landing, which writes such records too."""
import json
import os
import time

from common import atomic_write

from .budget import budget_usage, cold_wake, heavy, member_budget, used_by
from .candidate import table_of
from .journal import STAMP, COMMIT, COORDINATOR, append_post, event, events_of, is_handback
from .lease import FILED
from .posts import ledger, readiness, rejected, unmet
from .roster import CONTEXT_STOP, assigned, briefed, cap, claims, handler_state, handlers, kind_of, member_generation, newest_statement, own_report, policy_of, put_on_call, successor, writes
from .store import save
from .waiters import stop_gate

HANDOVER_USAGE = 'handover reads {"dead_ends": ["what was tried and failed", ...]} on stdin'


def handover_path(d, name, n):
    """Absolute path of NAME's Nth handover record under run folder D."""
    return os.path.join(os.path.abspath(d), "handovers", "%s-%d.json" % (name, n))


def handover_revision(state, posts, name, ready, extra):
    """(revision, revision_from, ready_seq) a handover records for NAME: as EXTRA gives them, else its standing READY,
    its stood, or the start."""
    if "revision" in extra:
        return extra["revision"], extra.get("revision_from"), extra.get("ready_seq")
    member = state["members"][name]
    standing_ready = ready if ready is not None else readiness(state["members"], posts).get(name)
    if standing_ready and standing_ready.get("revision"):
        return standing_ready["revision"], "ready", standing_ready.get("seq")
    if member.get("stood"):
        return member["stood"], "stood", None
    if state.get("start"):
        return state["start"], "start", None
    return None, None, None


def handover_verified(candidate_obj, name, revision):
    """Whether the verified or accepted candidate CANDIDATE_OBJ holds NAME at REVISION."""
    return bool(
        isinstance(candidate_obj, dict) and revision is not None
        and (candidate_obj.get("verified_by") or candidate_obj.get("accepted"))
        and isinstance(candidate_obj.get("inputs"), dict)
        and isinstance(candidate_obj["inputs"].get(name), list)
        and len(candidate_obj["inputs"][name]) >= 2
        and candidate_obj["inputs"][name][1] == revision
    )


def handover_remaining(member, posts, name):
    """The uncovered list of NAME's newest READY or FINDING, or None."""
    mine_ready = [p for p in assigned(member, posts) if p.get("agent") == name and p.get("kind") in ("ready", "finding")]
    newest = mine_ready[-1] if mine_ready else None
    return list(newest["uncovered"]) if newest and isinstance(newest.get("uncovered"), list) else None


def finished_ready(members, posts, name):
    """The READY that ended NAME's assignment, or None: its newest statement, with nothing left uncovered, neither
    rejected nor followed by a new brief since, and made on dependencies that still stand. Not NAME's own `readiness`,
    which holds a READY back once the coordinator asks its author for more: the ask that hands a finished piece on is one."""
    post = newest_statement(members[name], [post for post in posts if post["agent"] == name])
    if not post or post.get("kind") != "ready" or post.get("uncovered") != []:
        return None
    # A dependency that reported anew since counts as `readiness` counts it: this READY was not made on that report.
    stood = {other: report for other, report in readiness(members, posts).items() if report["seq"] < post["seq"]}
    if unmet(members[name], members, stood, post["seq"]):
        return None
    return None if any(later["seq"] > post["seq"] and name in [*rejected(later), *briefed(later)] for later in posts) else post


def handover_findings(state, posts, name, reason, successor):
    """The open findings a handover for NAME carries: its successor's on a replace, every one for the coordinator."""
    open_findings = []
    for fid, finding in ledger(state, posts).items():
        if finding["open"] and finding_matches(finding["owners"], name, reason, successor):
            open_findings.append({
                "id": fid,
                "seq": finding["seq"],
                "revision": finding.get("revision"),
                "cause": finding.get("cause"),
                "text": (finding.get("text") or "")[:160],
            })
    return open_findings


def finding_matches(owners, name, reason, successor):
    if reason == "replace" and successor:
        return successor in owners
    return name == COORDINATOR or name in owners


def handover_next_check(candidate_obj, name):
    """The check NAME has to make pass next on the candidate it is in: its first failing result, else its first check."""
    if not isinstance(candidate_obj, dict) or name not in (candidate_obj.get("members") or []):
        return None
    chk = candidate_obj.get("check") if isinstance(candidate_obj.get("check"), dict) else None
    fail_res = first_failure(chk)
    if fail_res:
        return {
            "class": fail_res.get("class") or "integration",
            "command": fail_res.get("command"),
            "exit": fail_res.get("exit"),
            "log": fail_res.get("log"),
            "reason": fail_res.get("reason"),
        }
    if candidate_obj.get("checks") and (not chk or chk.get("state") != "green"):
        classes = candidate_obj.get("classes") if isinstance(candidate_obj.get("classes"), list) else []
        return {
            "class": classes[0] if classes else "integration",
            "command": candidate_obj["checks"][0],
            "exit": None,
            "log": None,
            "reason": None,
        }
    return None


def first_failure(chk):
    """The first result of check record CHK that did not pass and was not waived, or None."""
    results = chk.get("results") if chk and isinstance(chk.get("results"), list) else []
    return next((r for r in results if isinstance(r, dict) and r.get("reason") not in (None, "waived")), None)


def handover_closing_words(d, name):
    """NAME's distinct closing words from run D's turn-end events, oldest first; a coordinator's last alone, as it ends
    a turn at every wake and its latest words say where it stands."""
    closing_words = []
    for ev in events_of(d):
        kept = ev.get("kept")
        if ev.get("kind") == "turn-end" and ev.get("member") == name and isinstance(kept, str) and kept and kept not in closing_words:
            closing_words.append(kept)
    return closing_words[-1:] if name == COORDINATOR else closing_words


def close_record(d, state):
    """The path of the record the outgoing coordinator filed, its closing words added: they came after it. '' for none."""
    entry = state["members"][COORDINATOR]
    if entry.get("handing") != FILED:
        return ""
    path = handover_path(d, COORDINATOR, entry["handover"])
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        atomic_write(path, json.dumps(dict(record, closing_words=handover_closing_words(d, COORDINATOR)), indent=1) + "\n")
    except (OSError, ValueError):  # the successor starts all the same, on what of it can be read
        pass
    return path


def write_handover(d, state, posts, name, reason, successor=None, ready=None, *, swallow_error=False, out=None, **extra):
    """Build and write a version-1 handover record for NAME, set member.handover, and emit the handover event."""
    members = state["members"]
    if name == COORDINATOR and reason not in ("milestone", "restart"):
        raise ValueError("coordinator handover is only valid for a milestone or its own restart")
    member = members[name]
    n = (member.get("handover") if type(member.get("handover")) is int else 0) + 1
    written_at = time.strftime(STAMP)
    revision, revision_from, ready_seq = handover_revision(state, posts, name, ready, extra)
    candidate_obj = table_of(d)
    candidate_id = candidate_obj.get("candidate") if isinstance(candidate_obj, dict) else None
    verified = handover_verified(candidate_obj, name, revision)
    remaining_scope = extra["remaining_scope"] if "remaining_scope" in extra else handover_remaining(member, posts, name)
    open_findings = handover_findings(state, posts, name, reason, successor)
    next_check = handover_next_check(candidate_obj, name)
    dead_ends = list(member.get("dead_ends") or [])
    posts_seqs = [p["seq"] for p in posts if p.get("agent") == name]
    closing_words = handover_closing_words(d, name)
    held = member.get("held")
    succ_val = successor if reason == "replace" else None
    record = {
        "version": 1,
        "member": name,
        "n": n,
        "kind": kind_of(member),
        "reason": reason,
        "written": written_at,
        "successor": succ_val,
        "revision": revision,
        "revision_from": revision_from,
        "ready_seq": ready_seq,
        "verified": verified,
        "candidate": candidate_id,
        "remaining_scope": remaining_scope,
        "open_findings": open_findings,
        "next_check": next_check,
        "dead_ends": dead_ends,
        "posts": posts_seqs,
        "closing_words": closing_words,
        "held": held,
    }
    for m_key in ("milestone", "next_milestone"):
        if m_key in extra:
            record[m_key] = extra[m_key]
    store_handover(d, state, record, swallow_error, out)
    return record


def store_handover(d, state, record, swallow_error, out):
    """Write handover RECORD, set its member's handover number, fill OUT, and emit the handover event."""
    name, n = record["member"], record["n"]
    path = handover_path(d, name, n)
    write_error = None
    written = False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        atomic_write(path, json.dumps(record, indent=1) + "\n")
        state["members"][name]["handover"] = n
        written = True
    except OSError as err:
        write_error = str(err)
        if not swallow_error:
            event(d, "handover", member=name, n=n, revision=record["revision"], dead_ends=len(record["dead_ends"]),
                  reason=record["reason"], successor=record["successor"], held=record["held"], cap=cap(state), written=False)
            raise
    if out is not None:
        out["path"] = path
        out["error"] = write_error
        out["written"] = written
    event(d, "handover", member=name, n=n, revision=record["revision"], dead_ends=len(record["dead_ends"]),
          reason=record["reason"], successor=record["successor"], held=record["held"], cap=cap(state), written=written)


def retire_milestone_members(d, state, posts, milestone):
    """Put every worker of MILESTONE whose agent still holds its context on call, and retire its other members, keeping
    each one's standing READY revision as stood; return the names of the retired."""
    members = state.get("members") or {}
    ready_map = readiness(members, posts)
    retired = []
    for name, member in members.items():
        if name == COORDINATOR or not isinstance(member, dict) or member.get("killed") or member.get("milestone") != milestone:
            continue
        if name in ready_map and ready_map[name].get("revision"):
            member["stood"] = ready_map[name]["revision"]
        if (member.get("role") == "worker" and member.get("id") and not member.get("ceiling") and name in ready_map
                and not heavy(name, member, posts, policy_of(state))):
            put_on_call(member)
            continue
        member["killed"] = "1"
        member["why"] = "milestone %s accepted" % milestone
        member["retired_at"] = len(posts)
        for pop_k in ("wake_claim", "told", "last_nudged_seq", "paused"):
            member.pop(pop_k, None)
        stop_gate(d, state, name, "killed", persist=False)
        retired.append(name)
    return retired


def open_boundary(d, state, posts, cur, planned_list, landed):
    """Write the coordinator's milestone handover and hold the run at the boundary to PLANNED_LIST[0]; return the
    record's path relative to run D."""
    nxt = planned_list[0]
    meta = {}
    write_handover(
        d, state, posts, COORDINATOR, "milestone",
        revision=landed,
        remaining_scope=[m.get("scope", "") for m in planned_list],
        milestone=cur["name"],
        next_milestone={k: nxt.get(k) for k in ("name", "scope", "budget", "accept") if nxt.get(k) is not None},
        swallow_error=False,
        out=meta,
    )
    rec_rel = os.path.relpath(meta["path"], os.path.abspath(d))
    cur["record"] = rec_rel
    state["milestone_boundary"] = {
        "accepted": cur["name"],
        "next": nxt["name"],
        "record": rec_rel,
        "landed": landed,
    }
    if not state.get("paused") or state.get("paused_by") == "milestone-budget":
        state["paused"] = "milestone %s accepted; milestone %s starts when milestone --next runs" % (cur["name"], nxt["name"])
        state["paused_by"] = "milestone-boundary"
    return rec_rel


def landing_milestone(state, candidate, landed):
    """The started milestone CANDIDATE settles by landing new commit LANDED with one of its members, or None."""
    if state.get("closed"):
        return None
    milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else None
    if not milestones or not isinstance(candidate, dict):
        return None
    cur = next((m for m in milestones if isinstance(m, dict) and m.get("stage") == "started"), None)
    if cur is None or not isinstance(landed, str) or not COMMIT.fullmatch(landed) or landed == cur.get("base"):
        return None
    inputs_map = candidate.get("inputs") if isinstance(candidate.get("inputs"), dict) else {}
    members = state.get("members") or {}
    if not any(isinstance(members.get(n), dict) and members[n].get("milestone") == cur.get("name") for n in inputs_map):
        return None
    return cur


def milestone_post(posts, cur, nxt, landed, rec_rel):
    """The coordinator's MILESTONE post for accepted milestone CUR, NXT the one after it or None."""
    if nxt is not None:
        text = "MILESTONE %s accepted: candidate %s landed as %s. Next: %s (%s). Handover record: %s. The run waits at the boundary until milestone --next." % (
            cur["name"], cur["candidate"], landed, nxt["name"], nxt.get("scope", ""), rec_rel)
    else:
        text = "MILESTONE %s accepted: candidate %s landed as %s. It was the last milestone." % (
            cur["name"], cur["candidate"], landed)
    return {
        "seq": len(posts) + 1,
        "agent": COORDINATOR,
        "text": text,
        "time": time.strftime(STAMP),
        "to": [COORDINATOR],
        "ask": False,
        "milestone": {
            "name": cur["name"],
            "stage": "accepted",
            "next": nxt["name"] if nxt else None,
            "landed": landed,
            "record": rec_rel,
        },
    }


def land_milestone(d, state, posts, candidate, landed):
    """Settle the started milestone if CANDIDATE landed a new commit for it. Called under board lock."""
    cur = landing_milestone(state, candidate, landed)
    if cur is None:
        return False
    milestones = state["milestones"]
    _budget, total = budget_usage(state)
    cur["stage"] = "accepted"
    cur["candidate"] = candidate.get("candidate")
    cur["landed"] = landed
    cur["spent"] = total - (cur.get("spent_at_start") or 0)

    retired = retire_milestone_members(d, state, posts, cur["name"])

    planned_list = [m for m in milestones if isinstance(m, dict) and m.get("stage") == "planned"]
    nxt = planned_list[0] if planned_list else None
    rec_rel = None
    if nxt is not None:
        rec_rel = open_boundary(d, state, posts, cur, planned_list, landed)

    post = milestone_post(posts, cur, nxt, landed, rec_rel)
    state["pending_post"] = post
    save(d, state)
    append_post(d, post)
    del state["pending_post"]
    save(d, state)
    event(d, "milestone", name=cur["name"], stage="accepted", candidate=candidate.get("candidate"),
          landed=landed, spent=cur["spent"], record=rec_rel, retired=retired,
          next=nxt["name"] if nxt else None)
    print("MILESTONE %s accepted at %s%s" % (
        cur["name"], landed, ("; the run waits at the boundary for %s" % nxt["name"]) if nxt else ""))
    return True


# Measured again on 2026-12-22 over the three recorded runs with writers and a verifier, auto_handover off in each: 17
# member steps woken past the cache's life at 100k or more held cost 2.48M tokens (8.0%, 5.2% and 10.0% of the runs), each
# buying its whole context again, 104k to 222k a step. A successor starts at 18k (a verifier at 41k) and costs the
# coordinator one turn to start, so at 100k the first step is about even and every later one is cheaper.
HANDOVER_READY_HELD = 125_000  # held at a READY that leaves work uncovered
HANDOVER_COLD_HELD = 100_000  # held at a wake whose prompt cache is gone
HANDOVER_GENERATIONS = 2
START_FROM = "Start from: "  # begins the line of a successor's BRIEF that names the commit it builds on


def is_plain_note(post: dict) -> bool:
    """Whether POST is a note that asks nothing, by its fields: no question, candidate, brief, report or verdict."""
    return not any(post.get(field) for field in ("ask", "requests", "brief", "kind", "outcome"))


def at_rest(name, member, posts):
    """Whether NAME answered all it was given: its last report (READY, finding, verdict or hand-back) comes after every
    post to it that it was woken for or read. A member inside a ten-minute build looks as cold as one that ended.
    A verifier owes a plain note no answer, so one it read keeps it at work no longer: seen 2026-12-25, a note after its
    verdict kept a verifier at 234k from its cold hand-over an hour later. A writer's note is often its next order."""
    verifier = member.get("role") == "verifier"
    report = next((p["seq"] for p in reversed(posts) if p["agent"] == name and (
        p.get("kind") in ("ready", "finding") or "outcome" in p or is_handback(p))), None)
    given = max(member.get("last_read_seq", 0), member.get("last_nudged_seq", 0))
    return report is not None and not any(
        report < p["seq"] <= given and name in p["to"] and not (verifier and is_plain_note(p)) for p in posts)


def seen_as(state: dict, posts: list, name: str) -> str:
    """What someone who would ask NAME needs to know of it: "at work", "at rest", "on call", "context spent" or "retired"."""
    member = state["members"][name]
    known = handler_state(member)
    if known in ("retired", "context spent"):
        return known
    if heavy(name, member, posts, policy_of(state)):
        return "context spent"
    if known == "on call":
        return known
    last = max((p["seq"] for p in posts if p["agent"] == name), default=0)
    given = max(member.get("last_read_seq", 0), member.get("last_nudged_seq", 0))
    is_busy = own_report(name, assigned(member, posts)) is None or any(last < p["seq"] <= given and name in p["to"] for p in posts)
    return "at work" if is_busy else "at rest"


def is_spent(state: dict, posts: list, name: str) -> bool:
    """Whether NAME can answer nothing more: retired, or past its context stop with its report on the board."""
    member = state["members"][name]
    return bool(member.get("killed")) or heavy(name, member, posts, policy_of(state))


def record_of(d: str, state: dict, posts: list, name: str) -> str:
    """Where what NAME knew is written: its handover record and its last report, or that there is neither."""
    member, report = state["members"][name], own_report(name, posts)
    found = [os.path.relpath(handover_path(d, name, member["handover"]), os.path.abspath(d))] if member.get("handover") else []
    found += ["show --post=%d" % report["seq"]] if report else []
    after = successor(name, state["members"])
    return "its record: %s%s" % (" and ".join(found) or "none", "; @%s has its piece" % after if after != name else "")


def who_handled(d: str, state: dict, posts: list, path: str) -> str:
    """The line `who` prints for PATH: each member that handled it, by name, with its state."""
    found = []
    for name, _ in handlers(state["members"], path):
        seen = seen_as(state, posts, name)
        found.append("@%s (%s%s)" % (name, seen, "; " + record_of(d, state, posts, name) if is_spent(state, posts, name) else ""))
    return "%s: %s" % (path, ", ".join(found) or "no member handled it")


ASK_PATHS = 6  # the most paths the brief names of one member


def whom_to_ask(d: str, state: dict, posts: list, reader: str) -> "tuple[list[str], str]":
    """(what they rest on, the lines) for writer READER's brief: every other member that handled files, which READER reads
    and does not own. The first part leaves states out, so a brief repeats the lines only when who handled what changed."""
    known, lines = [], []
    for name, member in state["members"].items():
        paths = [*claims(member), *member.get("handled", [])]
        if name == reader or not paths or not any(name == one for one, _ in handlers({name: member}, paths[0])):
            continue
        if member.get("killed") and not member.get("handover") and own_report(name, posts) is None:
            continue  # retired with nothing written: nobody to ask and nothing to read
        shown = ", ".join(paths[:ASK_PATHS]) + (" and %d more" % (len(paths) - ASK_PATHS) if len(paths) > ASK_PATHS else "")
        spent = "; " + record_of(d, state, posts, name) if is_spent(state, posts, name) else ""
        known.append("%s: %s" % (name, shown))
        lines.append("- @%s (%s%s): %s" % (name, seen_as(state, posts, name), spent, shown))
    return known, "\n".join(["Files others handled. Ask that member about one, by name, before you work it out again:", *lines]) if lines else ""


def on_call_notice(state: dict, name: str, paths: "list[str]") -> str:
    """What the coordinator is told when NAME gets PATHS that a member on call handled, or ''."""
    held = {}
    for path in paths:
        for other, known in handlers(state["members"], path):
            if other != name and known == "on call":
                held.setdefault(other, []).append(path)
    return "\n".join("note: @%s handled %s and is on call: give it the work (post --brief=%s --ask) or have @%s ask it"
                     % (other, ", ".join(found), other, name) for other, found in held.items())


def landed_ready(state, posts, name):
    """Whether NAME's newest READY is the one an accepted candidate held: its work has landed, and none of it is taken
    back when the piece changes hands. The run's `accepted_seq` cannot say so: a writer that reported after the candidate
    was prepared is not in it. A member with no `last_landed_seq` landed nothing."""
    newest = max((post["seq"] for post in posts if post["agent"] == name and post.get("kind") == "ready"), default=0)
    return 0 < newest == state["members"][name].get("last_landed_seq")


def handover_due(state, posts, name, now):
    """Why NAME's piece changes hands before NAME is given anything more, under `auto_handover`: `handover_cause`'s
    answer, or "" with the policy off. The hooks ask nothing of this: `ready` and `claim` alone decide."""
    return handover_cause(state, posts, name, now) if policy_of(state)["auto_handover"] == "on" else ""


def handover_cause(state, posts, name, now):
    """Why NAME's piece would change hands, whatever the policy says: "ready", its READY left work uncovered; "heavy",
    its work has landed, or it is a verifier past `CONTEXT_STOP` with another candidate to test, and it is asked for more
    while it holds what every step of that would read again; "cold", a wake would buy its context again; or ""."""
    member = state["members"].get(name)
    if (name == COORDINATOR or not isinstance(member, dict)
            or state.get("closed") or state.get("paused") or member.get("killed") or member.get("paused")
            or member.get("milestone_held") == "1" or member.get("checks_held") == "1"
            or member_generation(member) >= HANDOVER_GENERATIONS):
        return ""
    verifier, held, own = member.get("role") == "verifier", member.get("held"), member_budget(state, member)
    if (not (verifier or writes(member)) or type(held) is not int or (own and used_by(state, member) >= own)
            or not at_rest(name, member, posts)):
        return ""
    if not verifier and held >= HANDOVER_READY_HELD and handover_remaining(member, posts, name):
        return "ready"
    # A finished piece whose READY counts may be in a candidate: a note to its writer must not take that READY back.
    standing = name in readiness(state["members"], posts) and not handover_remaining(member, posts, name)
    # Warm too, once its work has landed: each step of the new task reads all it holds again. Seen 2026-12-22: 418k
    # tokens on three follow-ups at 150k to 180k held, the cache warm throughout; 7% and 9% of two earlier runs. Not
    # before acceptance, when what it holds is what the rework needs.
    if not verifier and not standing and held >= HANDOVER_READY_HELD and landed_ready(state, posts, name):
        return "heavy"
    # Its own stop is higher so that it can end the pass it is in, not so that it starts another there.
    if verifier and held >= CONTEXT_STOP and any(
            post["seq"] > member.get("last_read_seq", 0) and post.get("requests") and name in post["to"] for post in posts):
        return "heavy"
    if held < HANDOVER_COLD_HELD or not cold_wake(member, now):
        return ""
    return "" if standing else "cold"
