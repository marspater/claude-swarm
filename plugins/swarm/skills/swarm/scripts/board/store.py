"""Reads and saves a run whole: the roster with the fields derived from it, and the posts beside it."""
import json
import os

from common import atomic_write

from .budget import allocate
from .candidate import actionable_candidate, candidate_stands, detached_for, holding, table_of, void_pass
from .journal import COORDINATOR, LOADED_POSTS, SHARED_LOCK, append_post, is_post, load_state, loaded_posts
from .posts import readiness, unanswered
from .roster import CONTEXT_STOP, READ_ONLY, hold_milestones, kind_of, targets


def waits_for_next_candidate(name, member, candidate, posts):
    """Whether NAME, a verifier's successor, still waits for its candidate: the one its predecessor's verdict rejected,
    which reads as `actionable_candidate` while its workers rework it. It is released by another candidate on the
    table, and by a coordinator post addressed to it after the brief that registered it — a coordinator that owes no
    rework (a finding it rules no defect, a check it means to have re-taken) starts the successor on the candidate that
    stands, instead of a slot nothing ever releases (member.after_candidate, member.after_brief)."""
    after = member.get("after_candidate")
    if after is None:
        return False
    if candidate is not None and candidate.get("candidate") != after:
        return False
    since = member.get("after_brief") or 0
    return not any(p["seq"] > since and p["agent"] == COORDINATOR and name in p["to"] for p in posts)


def hold_checks(d, state):
    """Derive member.checks_held: a verifier that waits for the detached checks is woken for a candidate and nothing
    else (`deliver` reads the field as it reads milestone_held), so a note, a REVISE or a resume leaves it asleep.
    Released while an unaccepted candidate waits for its verdict and this verifier has given none, and while the
    coordinator has a question open to it."""
    members = state.get("members") if isinstance(state.get("members"), dict) else {}
    asked = {recipient for _, asker, recipient in unanswered(members, loaded_posts(d)) if asker == COORDINATOR}
    table = None if state.get("closed") else table_of(d)
    candidate = actionable_candidate(table)
    # No candidate on the table holds nobody: a verifier with nothing to test is the coordinator's to start.
    waiting = (holding(members, detached_for(table, state))
               if isinstance(table, dict) and not table.get("accepted") else set())
    changed = False
    for name, member in members.items():
        if not isinstance(member, dict):
            continue
        if member.get("after_candidate") is not None:
            if waits_for_next_candidate(name, member, candidate, loaded_posts(d)):
                if member.get("checks_held") != "1":
                    member["checks_held"] = "1"
                    changed = True
                continue
            # Released for what is on the table now, and called by the board to review it: a coordinator's own brief
            # starts a successor whose candidate the rework never changed, even while no worker is ready to say so.
            member.pop("after_candidate")
            member.pop("after_brief", None)
            member["start_now"] = "1"
            changed = True
        if member.get("start_on") is not None and not member.get("killed"):
            # A blocked verdict's successor, released onto that candidate alone: one reworked or superseded since is no
            # work, and the slot waits as any verifier does.
            stands = (isinstance(table, dict) and table.get("candidate") == member["start_on"]
                      and candidate_stands(table, readiness(members, loaded_posts(d))))
            if stands != (member.get("start_now") == "1"):
                changed = True
                if stands:
                    member["start_now"] = "1"
                else:
                    member.pop("start_now", None)
        if name in waiting and name not in asked and not (candidate and candidate.get("verified_by") != name):
            if member.get("checks_held") != "1":
                member["checks_held"] = "1"
                changed = True
        elif member.pop("checks_held", None) is not None:
            changed = True
    return changed


def save(d, state):
    hold_milestones(state)
    hold_checks(d, state)
    allocate(state)
    atomic_write(os.path.join(d, "members.json"), json.dumps(state, indent=1))


def load(d, *, repair=True):
    # Under the shared lock nothing is repaired, whoever asks: verify.py's reads reach here with no word on the lock.
    repair = repair and os.environ.get(SHARED_LOCK) != "1"
    state = load_state(d)
    path = os.path.join(d, "board.jsonl")
    posts = []
    try:
        f, writable = open(path, "rb+" if repair else "rb"), repair
    except OSError:  # a read-only copy can still be shown; it is simply not repaired
        f, writable = open(path, "rb"), False
    with f:
        while line := f.readline():
            if not line.strip():
                if not line.endswith(b"\n"):
                    if writable:
                        f.truncate(f.tell() - len(line))
                    break
                continue
            try:
                post = json.loads(line)
            except ValueError as error:
                if line.endswith(b"\n"):
                    raise ValueError(f"invalid board record after post #{len(posts)}") from error
                # A killed writer may leave one incomplete record. Preserve all committed lines.
                if writable:
                    f.truncate(f.tell() - len(line))
                break
            if not is_post(post) or post["seq"] != len(posts) + 1:
                raise ValueError(f"invalid board record after post #{len(posts)}")
            posts.append(post)
            if not line.endswith(b"\n") and writable:
                f.write(b"\n")
    for member in state["members"].values():
        # A roster from before the `ceiling` flag (0.4.8) kept only the context the member held: read from that.
        if not member.get("ceiling") and kind_of(member) in READ_ONLY and type(member.get("held")) is int and member["held"] >= CONTEXT_STOP:
            member["ceiling"] = "1"
    pending = state.pop("pending_post", None)
    pending_void = state.pop("pending_void", None)
    pending_from = state.pop("pending_from", None)
    if pending is not None:
        if not is_post(pending):  # appended as it is, it would make the whole journal unreadable
            raise ValueError("the pending board update in members.json is not a post")
        # A replacement commits its roster and brief together. Recover after either interrupted write.
        if pending["seq"] == len(posts) + 1:
            if writable:
                append_post(d, pending)
            posts.append(pending)
        elif not posts or posts[-1] != pending:
            raise ValueError("a pending board update conflicts with the saved history")
        if writable and isinstance(pending_void, list):
            void_pass(d, state["members"], pending_void)
        if writable:  # a read-only copy shows the recovered post and repairs nothing
            if pending_from:  # its command never said "posted": typed again, it is this post and no second one
                state["recovered_post"] = {"seq": pending["seq"], "from": pending_from}
            save(d, state)
    for post in posts:
        if "to" not in post:
            post["to"] = [name for name in targets(post["text"], state["members"], sender=post["agent"]) if name != post["agent"]]
    LOADED_POSTS[os.path.abspath(str(d))] = list(posts)  # a copy: `append_post` and its caller each add the post once
    # Derived on every read, and written when it changed: the hooks' wake list and `deliver` read it, so a command that
    # only reads (`status`, `attention`) must not leave a held verifier looking wakeable.
    if repair and hold_checks(d, state):
        atomic_write(os.path.join(d, "members.json"), json.dumps(state, indent=1))
    return state, posts
