"""The task's goals: what the user asked for, each with a short label, and where each one stands.

The leader registers them (`goals ID=LABEL …`), a member is tied to the ones it works for (`member NAME goals=ID,ID`),
and the state is derived here from the board's fields alone. Nobody sets one by saying so in a post: an outward action
no member's report shows (a push, a comment on an issue) is recorded by a command (`goals done=ID:EVIDENCE`), which a
goal a member owns refuses."""
from __future__ import annotations

import re
from typing import Any, Container, Iterable

from .journal import COORDINATOR, LEAD
from .posts import latest_reports, verdict_word
from .roster import assigned, briefed, landed_commit, own_report, successor, writes
from .text import plain
from .wakes import can_receive_turn, unwoken_of

GOAL_ID = re.compile(r"[a-z][a-z0-9_]{0,23}")
GOALS_MOST, LABEL_CHARS, WHY_CHARS = 20, 80, 200
RECORDS = ("done", "open")  # what a command records of a goal, so no goal's own id
# How far one owner's piece is, least first. A goal several members share is as far as the least of them.
STEPS = ("todo", "work", "reported", "verified", "landed", "done")
SETTLED = ("landed", "done")
CLOSED_WHY = "the run closed before this was finished"
# What a pass says its verifier could not vouch for, by the verdict's own field.
CAVEATS = {"unread": "the verifier did not read", "unguarded": "no test was confirmed to guard"}


def goals_of(state: dict[str, Any]) -> list[dict[str, Any]]:
    """The goals on STATE's roster, an entry no goal can be read from left out: the file may have been edited."""
    found = state.get("goals")
    return [goal for goal in (found if isinstance(found, list) else ())
            if isinstance(goal, dict) and isinstance(goal.get("id"), str) and isinstance(goal.get("label"), str)]


def tied(member: dict[str, Any]) -> list[str]:
    """The ids of the goals MEMBER works for."""
    return list(filter(None, str(member.get("goals") or "").split(",")))


def tie_refusal(state: dict[str, Any], member: dict[str, Any]) -> str | None:
    """Why MEMBER cannot hold the goals its `goals=` names, or None."""
    names = tied(member)
    known = [goal["id"] for goal in goals_of(state)]
    unknown = [name for name in names if name not in known]
    if unknown:
        return "goals= names no goal of this run: %s. %s" % (", ".join(unknown), (
            "Its goals are: " + ", ".join(known)) if known else "Register them first: goals <id>=<label>")
    if names and member.get("role") == "verifier":
        return "goals= is for the members whose work settles a goal: a verifier judges every one of them"
    return None


def owners_of(goal_id: str, members: dict[str, Any]) -> list[str]:
    """The members that answer for goal GOAL_ID now: one replaced since is answered for by its successor, and one
    retired with nobody in its place stands only when no other member holds the goal."""
    held = [name for name, member in members.items()
            if name != COORDINATOR and isinstance(member, dict) and goal_id in tied(member) and successor(name, members) == name]
    return [name for name in held if not members[name].get("killed")] or held


def left_out(member: dict[str, Any], report: dict[str, Any], members: dict[str, Any], posts: list[dict[str, Any]]) -> list[str]:
    """What REPORT did not cover and nobody has taken since: `confirm` keeps the list on the roster as `leftover`, where
    a part given to another member is that member's, or its successor's. One retired with nobody in its place and no
    report after it leaves the part open again."""
    def is_taken(item: dict[str, Any]) -> bool:
        holder = successor(str(item.get("to")), members)
        entry = members.get(holder)
        return item.get("status") == "assigned" and isinstance(entry, dict) and (not entry.get("killed") or any(
            post["agent"] == holder and post.get("kind") in ("ready", "finding") and post["seq"] > (item.get("at") or 0) for post in posts))

    kept = member.get("leftover")
    if isinstance(kept, dict) and kept.get("seq") == report.get("seq") and isinstance(kept.get("items"), list):
        return ["%s%s" % (item.get("text"), " (%s)" % item["why"] if item.get("why") else "")
                for item in kept["items"] if isinstance(item, dict) and not is_taken(item)]
    found = report.get("uncovered")
    return [str(text) for text in found] if isinstance(found, list) else []


def is_part_awaited(member: dict[str, Any], report: dict[str, Any], members: dict[str, Any], posts: list[dict[str, Any]]) -> bool:
    """Whether a part REPORT left out is with another member that has not reported since it was told of it: a report
    counts once the coordinator or the leader wrote to that member after giving it the part. One sent before that is on
    its earlier work. A confirmation is no such word: it goes to whoever waits for the finding."""
    def is_awaited(item: dict[str, Any]) -> bool:
        holder = successor(str(item.get("to")), members)
        told = next((post["seq"] for post in posts if post["seq"] > (item.get("at") or 0) and post["agent"] in (COORDINATOR, LEAD)
                     and post.get("kind") != "ready" and any(successor(name, members) == holder for name in post.get("to", []))), None)
        return told is None or not any(
            post["agent"] == holder and post.get("kind") in ("ready", "finding") and post["seq"] > told for post in posts)

    kept = member.get("leftover")
    items = kept.get("items") if isinstance(kept, dict) and kept.get("seq") == report.get("seq") else None
    return any(isinstance(item, dict) and item.get("status") == "assigned" and is_awaited(item)
               for item in (items if isinstance(items, list) else ()))


def change_goals(state: dict[str, Any], args: Iterable[str], seq: int) -> None:
    """Apply `goals ID=LABEL … [done=ID:EVIDENCE] [open=ID:REASON]` to STATE at post SEQ; ValueError changes nothing."""
    goals = [dict(goal) for goal in goals_of(state)]
    by_id = {goal["id"]: goal for goal in goals}
    for arg in args:
        key, sep, value = arg.partition("=")
        value = " ".join(value.split())
        if not sep:
            raise ValueError("goals takes <id>=<label>, done=<id>:<what shows it> or open=<id>:<reason>, not %r" % arg)
        if key not in RECORDS:
            if not GOAL_ID.fullmatch(key):
                raise ValueError("a goal's id is lowercase letters, digits and underscores, starting with a letter, "
                                 "at most 24: not %r" % key)
            plain(value, "the label of " + key, LABEL_CHARS)
            if not value:  # registered by mistake
                by_id.pop(key, None)
            elif key in by_id:
                by_id[key]["label"] = value
            else:
                by_id[key] = {"id": key, "label": value}
            continue
        goal_id, _, why = value.partition(":")
        goal, why = by_id.get(goal_id.strip()), why.strip()
        if goal is None:
            raise ValueError("%s= names no goal of this run: %r. Its goals are: %s" % (key, goal_id.strip(), ", ".join(by_id) or "none"))
        plain(why, key + "=" + goal["id"], WHY_CHARS)
        owners = owners_of(goal["id"], state["members"])
        if key == "done" and owners:
            raise ValueError("goal %s is %s's: its READY and the candidate that lands it settle it, not a command"
                             % (goal["id"], ", ".join("@" + name for name in owners)))
        if key == "done" and not why:
            raise ValueError("done=%s: needs what shows it, such as a commit or an address: done=%s:<evidence>" % (goal["id"], goal["id"]))
        if why:
            goal["record"] = {"state": key, "why": why, "seq": seq}
        else:  # `open=ID:` takes the mark off again
            goal.pop("record", None)
    if len(by_id) > GOALS_MOST:
        raise ValueError("a run has at most %d goals: name what the user would check off, not every step" % GOALS_MOST)
    state["goals"] = list(by_id.values())


def ready_seqs(candidate: dict[str, Any]) -> dict[str, Any]:
    """The number of each worker's READY that CANDIDATE holds."""
    inputs = candidate.get("inputs")
    return {name: value[0] if isinstance(value, list) and value else value
            for name, value in (inputs if isinstance(inputs, dict) else {}).items()}


class Board:
    """What the goals are read from, worked out once: the reports, the candidate on the table and its pass."""

    def __init__(self, state: dict[str, Any], posts: list[dict[str, Any]], ready: dict[str, Any], candidate: Any, holds: bool,
                 is_landed: bool) -> None:
        """READY is `readiness`; CANDIDATE is verification.json or None; HOLDS says its pass still stands; IS_LANDED
        that what was accepted last is in the project (a shared candidate waits for its commit)."""
        self.members, self.posts, self.ready = state["members"], posts, ready
        self.closed, self.latest = bool(state.get("closed")), latest_reports(posts)
        candidate = candidate if isinstance(candidate, dict) else {}
        self.is_owed = bool(candidate.get("accepted")) and not is_landed
        self.inputs = ready_seqs(candidate)
        # What an accepted candidate held that was replaced before its commit was made: in the project only with this one.
        replaced = candidate.get("superseded")
        self.unlanded = {} if is_landed else {name: seq for one in (replaced if isinstance(replaced, list) else ())
                                              if isinstance(one, dict) and one.get("unlanded") for name, seq in ready_seqs(one).items()}
        passes = [post["seq"] for post in posts if post.get("candidate") == candidate.get("candidate") and verdict_word(post) == "VERIFIED"]
        self.passed = passes[-1] if passes and candidate.get("verified_by") and holds else 0
        verdict = next((post for post in posts if post["seq"] == self.passed), {})
        listed = {words: verdict.get(field) for field, words in CAVEATS.items()}
        self.caveat = "; ".join("%s: %s" % (words, ", ".join(map(str, some))) for words, some in listed.items()
                                if isinstance(some, list) and some)

    def piece(self, name: str) -> tuple[str, int, str]:
        """(step or "open", the post that shows it, why it is left open) for owner NAME."""
        member = self.members[name]
        report = self.ready.get(name) or (self.latest.get(name) if member.get("killed") else None)
        if report and report.get("kind") != "ready":
            report = None
        own = own_report(name, assigned(member, self.posts))
        if report is None:
            if member.get("killed"):
                return "open", 0, "@%s was retired%s" % (name, ": " + str(member["why"]) if member.get("why") else "")
            if own and (own.get("kind") == "finding" or (own.get("handback") is True and not writes(member))):
                return "reported", own["seq"], ""
            return ("work" if member.get("id") else "todo"), 0, ""
        # A report the coordinator confirmed names what it left out in the member's own words, not the confirmation's.
        seq = own["seq"] if own and own["seq"] <= report["seq"] else report["seq"]
        left = left_out(member, own, self.members, self.posts) if own else []
        if left:
            return "open", seq, "not covered: " + "; ".join(left)
        if own and is_part_awaited(member, own, self.members, self.posts):
            return "work", 0, ""
        if not writes({**member, "killed": None}):
            return "done", seq, ""  # nothing of its to land: the report the coordinator took is the result
        in_candidate = self.inputs.get(name) == report["seq"]
        if member.get("last_landed_seq") == report["seq"] != self.unlanded.get(name):
            # A later candidate still holds this READY; only an accepted one can owe the commit that puts it in the project.
            return ("verified" if in_candidate and self.is_owed else "landed"), (self.passed if in_candidate else 0) or seq, self.caveat if in_candidate else ""
        if in_candidate and self.passed:
            return "verified", self.passed, self.caveat
        return "reported", seq, ""

    def standing(self, owners: list[str], record: Any) -> tuple[str, int, str]:
        if isinstance(record, dict) and record.get("state") == "open":
            return "open", 0, str(record.get("why") or "")
        if not owners:
            if isinstance(record, dict) and record.get("state") == "done":
                return "done", 0, str(record.get("why") or "")  # its evidence is what the command was given, on no post
            return "todo", 0, ""
        pieces = [self.piece(name) for name in owners]
        left = next((piece for piece in pieces if piece[0] == "open"), None)
        if left:
            return left
        least = min(pieces, key=lambda piece: STEPS.index(piece[0]))
        if least[0] == "todo" and any(piece[0] != "todo" for piece in pieces):
            return "work", 0, ""
        return least

    def view(self, goal_id: str, label: str, owners: list[str], record: Any = None) -> dict[str, Any]:
        step, seq, why = self.standing(owners, record)
        if self.closed and step not in (*SETTLED, "open"):
            step, why = "open", CLOSED_WHY
        return {"id": goal_id, "label": label, "state": step, "owners": owners, "seq": seq, "why": why}


def goals_view(state: dict[str, Any], posts: list[dict[str, Any]], ready: dict[str, Any], candidate: Any, holds: bool,
               is_landed: bool) -> dict[str, Any]:
    """attention --json's `goals`: {"registered", "items"}. A run with no goal registered shows what each worker owns
    instead, so there is always a list to follow."""
    board, members = Board(state, posts, ready, candidate, holds, is_landed), state["members"]
    goals = goals_of(state)
    if goals:
        return {"registered": True, "items": [
            board.view(goal["id"], goal["label"], owners_of(goal["id"], members), goal.get("record")) for goal in goals]}
    workers = [name for name, member in members.items()
               if name != COORDINATOR and isinstance(member, dict) and member.get("role", "worker") == "worker"
               and member.get("consult") != "1" and successor(name, members) == name
               and (not member.get("killed") or member.get("last_landed_seq"))]
    return {"registered": False, "items": [board.view(name, str(members[name].get("owns") or "@" + name), [name]) for name in workers]}


def is_followed_up(members: dict[str, Any], posts: list[dict[str, Any]], through: int, startable: Container[str]) -> bool:
    """Whether work asked for since the landing at post THROUGH is still ahead: the coordinator or the leader put a post
    to a member that can be woken and was not yet, or to one that can be started (STARTABLE) on a brief it has not read, or a report since waits for a candidate or a confirmation. A member
    that was woken shows by its agent, which the board does not see. A member's own note or closing report asks for
    nothing, nor does a word to one that is woken no more: either would keep the landing from the user for good."""
    asked = {post["seq"] for post in posts if post["seq"] > through and post["agent"] in (COORDINATOR, LEAD)
             and not post.get("approval") and not post.get("milestone")}
    latest = latest_reports(posts)

    def is_due(name: str, member: dict[str, Any]) -> bool:
        report, owed = latest.get(name), set(unwoken_of(name, members, posts))
        has_brief = any(name in briefed(post) for post in posts if post["seq"] in owed)
        return (can_receive_turn(member, name, startable if has_brief else ()) and not asked.isdisjoint(owed)) or bool(
            report and report["seq"] > through and (report["kind"] != "ready" or writes(member)))

    return any(is_due(name, member) for name, member in members.items()
               if name != COORDINATOR and isinstance(member, dict) and not member.get("killed"))


def landed_view(state: dict[str, Any], posts: list[dict[str, Any]], candidate: Any, is_landed: bool,
                pending: bool, startable: Container[str]) -> dict[str, Any] | None:
    """attention --json's `landed`: the last candidate, once its work is in the project, or None. `final` is false while
    more is asked for (`is_followed_up`) or a milestone is PENDING. Read off the candidate's own record: a shared one
    landed by `commit` puts no post on the board (seen 2026-12-24)."""
    if not is_landed or not isinstance(candidate, dict) or not candidate.get("accepted"):
        return None
    follow_up = is_followed_up(state["members"], posts, state.get("accepted_seq", 0), startable)
    return {"candidate": candidate.get("candidate"), "commit": landed_commit(candidate) or None,
            "at": candidate.get("landed_at"), "final": not follow_up and not pending}


def goals_text(view: dict[str, Any]) -> str:
    """The lines `goals` prints: each goal, and how many are settled."""
    items = view["items"]
    lines = ["%-10s %s: %s%s%s" % (goal["state"], goal["id"], goal["label"],
                                   " (%s)" % ", ".join("@" + name for name in goal["owners"]) if goal["owners"] else "",
                                   " - " + goal["why"] if goal["why"] else "") for goal in items]
    return "\n".join([*lines, "%d of %d done" % (sum(goal["state"] in SETTLED for goal in items), len(items))])
