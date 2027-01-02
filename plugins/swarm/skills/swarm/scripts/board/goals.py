"""The task's goals: what the user asked for, each with a short label, and where each one stands.

The leader registers them (`goals ID=LABEL …`), a member is tied to the ones it works for (`member NAME goals=ID,ID`),
and the state is derived here from the board's fields alone. Nobody sets one by saying so in a post: an outward action
no member's report shows (a push, a comment on an issue) is recorded by a command (`goals done=ID:EVIDENCE`), which a
goal a member owns refuses. A goal's own subtasks are its parts, `ID.PART=LABEL`: the goal is as far as the least of them."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Callable, Container, Iterable, Tuple

from .journal import ASKS_NOTHING, COORDINATOR, LEAD, stamp_of
from .posts import keeps_pass, latest_reports, rejected, verdict_word
from .roster import assigned, briefed, is_writer, landed_commit, own_report, policy_of, successor
from .text import plain
from .wakes import can_receive_turn, unwoken_of

GOAL_ID = re.compile(r"[a-z][a-z0-9_]{0,23}(?:\.[a-z][a-z0-9_]{0,23})?")
# A label is read at a glance, on one line of a narrow pane: the brief has the rest.
GOALS_MOST, PARTS_MOST, LABEL_CHARS, WHY_CHARS = 20, 40, 48, 200
NAMED_CHARS = 60  # of the one uncovered part a goal left open names
RECORDS = ("done", "open")  # what a command records of a goal, so no goal's own id
# How far one owner's piece is, least first. A goal several members share is as far as the least of them.
STEPS = ("todo", "work", "reported", "verified", "landed", "done")
SETTLED = ("landed", "done")
GAPS_ABOVE = "its pass has gaps, listed under Run closeout"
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
        said = "Its goals are: " + ", ".join(known) if known else "Register them first: goals <id>=<label>"
        parts = [name for name in unknown if goal_of(name) in known and GOAL_ID.fullmatch(name)]
        if parts:  # seen 2026-12-26: a part named before it was registered, refused twice as if a goal took none
            said += ". A part is registered first, as a goal is (goals %s); or name its goal, %s" % (
                " ".join(name + "=<label>" for name in parts), ", ".join(dict.fromkeys(map(goal_of, parts))))
        return "goals= names no goal of this run: %s. %s" % (", ".join(unknown), said)
    return None


def owners_of(goal_id: str, members: dict[str, Any]) -> list[str]:
    """The members tied to goal GOAL_ID, each answered for by its successor once replaced; one retired with nobody in
    its place is still among them."""
    return [name for name, member in members.items()
            if name != COORDINATOR and isinstance(member, dict) and goal_id in tied(member) and successor(name, members) == name]


def goal_of(goal_id: str) -> str:
    """The goal GOAL_ID is a part of, or '' for a goal of its own."""
    return goal_id.partition(".")[0] if "." in goal_id else ""


def left_items(member: dict[str, Any], report: dict[str, Any], members: dict[str, Any], posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What REPORT did not cover and no other member has, each {"text", "status", "n"}: "open" until the coordinator
    decides on it, "accepted" once it did, N its number in the report. `confirm` keeps the list on the roster as `leftover`, where a part given to another
    member is that member's, or its successor's. One given to a member retired since, with nobody in its place and no
    report after it, is open again. With no such record a writer's parts are open and a reader's the limit of its report."""
    def is_taken(item: dict[str, Any]) -> bool:
        holder = successor(str(item.get("to")), members)
        entry = members.get(holder)
        return item.get("status") == "assigned" and isinstance(entry, dict) and (not entry.get("killed") or any(
            post["agent"] == holder and post.get("kind") in ("ready", "finding") and post["seq"] > (item.get("at") or 0) for post in posts))

    kept, found = member.get("leftover"), report.get("uncovered")
    if isinstance(kept, dict) and kept.get("seq") == report.get("seq") and isinstance(kept.get("items"), list):
        return [{**item, "n": number} for number, item in enumerate(kept["items"], 1) if isinstance(item, dict) and not is_taken(item)]
    fate = "open" if is_writer(member) else "accepted"
    return [{"text": text, "status": fate, "n": number} for number, text in enumerate(found if isinstance(found, list) else (), 1)]


def left_out(member: dict[str, Any], report: dict[str, Any], members: dict[str, Any], posts: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """The texts of `left_items`, and those of them that hold a goal open: the ones not accepted, and for a writer the
    accepted ones too. What a writer left is work undone: accepting it lets the candidate go ahead without it, and the
    goal says so until a member does it."""
    items, is_undone = left_items(member, report, members, posts), is_writer(member)
    return [str(item.get("text")) for item in items], [str(item.get("text")) for item in items if is_undone or item.get("status") != "accepted"]


def unsettled(members: dict[str, Any], posts: list[dict[str, Any]], ready: dict[str, Any]) -> list[tuple[str, int, list[tuple[int, str]]]]:
    """(writer, its report's number, the (number, text) of each part still to decide on) for each active writer whose
    READY left a part uncovered that the coordinator has not decided on, or gave to a member that has not reported since
    it was briefed on it (then nothing is left to decide). No candidate is prepared meanwhile (`verify.prepare`): the
    verifier would pass a piece its goal can never count, as @player's line for @hist's part did (seen 2026-12-24)."""
    found = []
    for name, counted in ready.items():
        member = members.get(name)
        if not isinstance(member, dict) or member.get("killed") or not is_writer(member) or counted.get("kind") != "ready":
            continue
        report = own_report(name, assigned(member, posts))
        if not report:
            continue
        undecided = [(item["n"], str(item.get("text"))) for item in left_items(member, report, members, posts) if item.get("status") != "accepted"]
        if undecided or is_part_awaited(member, report, members, posts):
            found.append((name, report["seq"], undecided))
    return found


def in_short(texts: list[str]) -> str:
    """TEXTS on one line: the first of them, cut, and how many more there are."""
    first = texts[0] if len(texts[0]) <= NAMED_CHARS else texts[0][:NAMED_CHARS].rstrip() + "…"
    return first + (" and %d more" % (len(texts) - 1) if len(texts) > 1 else "")


def is_part_awaited(member: dict[str, Any], report: dict[str, Any], members: dict[str, Any], posts: list[dict[str, Any]]) -> bool:
    """Whether a part REPORT left out is with another member that has not reported since it was briefed on it: a report
    counts once a post after the assignment briefs that member and cites REPORT, by its `brief` and `re` fields. One
    sent before that is on other work, whatever else the member was briefed on meanwhile."""
    def is_awaited(item: dict[str, Any]) -> bool:
        holder = successor(str(item.get("to")), members)
        told = next((post["seq"] for post in posts if post["seq"] > (item.get("at") or 0) and report["seq"] in post.get("re", [])
                     and any(successor(name, members) == holder for name in briefed(post))), None)
        return told is None or not any(
            post["agent"] == holder and post.get("kind") in ("ready", "finding") and post["seq"] > told for post in posts)

    kept = member.get("leftover")
    items = kept.get("items") if isinstance(kept, dict) and kept.get("seq") == report.get("seq") else None
    return any(isinstance(item, dict) and item.get("status") == "assigned" and is_awaited(item)
               for item in (items if isinstance(items, list) else ()))


def change_goals(state: dict[str, Any], args: Iterable[str], seq: int) -> None:
    """Apply `goals ID=LABEL … [ID.PART=LABEL …] [done=ID:EVIDENCE] [open=ID:REASON]` to STATE at post SEQ; ValueError
    names every entry refused and changes nothing. Seen 2026-12-28: told of one entry a call, the coordinator dropped
    three others from its retries, and a goal it meant to leave open closed as landed."""
    by_id = {goal["id"]: dict(goal) for goal in goals_of(state)}
    entries, refused = list(args), []
    for entry in entries:
        try:
            change_goal(by_id, state["members"], entry, seq)
        except ValueError as error:
            refused.append(str(error))
    count = sum(not goal_of(name) for name in by_id)
    if count > GOALS_MOST or len(by_id) - count > PARTS_MOST:
        refused.append("a run has at most %d goals, with %d parts among them: name what the user would check off, not every step"
                       % (GOALS_MOST, PARTS_MOST))
    if refused and len(entries) > 1:
        raise ValueError("None of the %d entries was recorded. Send them all again with this put right:\n%s" % (
            len(entries), "\n".join("- " + why for why in refused)))
    if refused:
        raise ValueError(refused[0])
    state["goals"] = list(by_id.values())


def change_goal(by_id: dict[str, dict[str, Any]], members: dict[str, Any], entry: str, seq: int) -> None:
    """Apply one ENTRY of `change_goals` to BY_ID, the goals by id; ValueError says why it is refused."""
    key, sep, value = entry.partition("=")
    value = " ".join(value.split())
    if not sep:
        raise ValueError("goals takes <id>=<label>, done=<id>:<what shows it> or open=<id>:<reason>, not %r" % entry)
    if key in RECORDS:
        record_goal(by_id, members, key, value, seq)
    else:
        label_goal(by_id, key, value)


def label_goal(by_id: dict[str, dict[str, Any]], key: str, label: str) -> None:
    """Register the goal or part KEY in BY_ID under LABEL, rename it, or with no LABEL take it off."""
    if not GOAL_ID.fullmatch(key):
        raise ValueError("a goal's id is lowercase letters, digits and underscores, starting with a letter, "
                         "at most 24, and a part's is its goal's, a dot and its own: not %r" % key)
    if goal_of(key) and goal_of(key) not in by_id:
        raise ValueError("%s is a part of no goal of this run: register %s=<label> before it" % (key, goal_of(key)))
    if not label:  # registered by mistake: a goal takes its parts with it
        for name in [name for name in by_id if key in (name, goal_of(name))]:
            del by_id[name]
    elif key in by_id:
        by_id[key]["label"] = label
    else:
        by_id[key] = {"id": key, "label": label}
    plain(label, "the label of " + key, LABEL_CHARS)  # last, so that its parts are not refused for want of it


def record_goal(by_id: dict[str, dict[str, Any]], members: dict[str, Any], key: str, value: str, seq: int) -> None:
    """Record what the entry KEY=VALUE, a `done=` or an `open=`, says of a goal in BY_ID."""
    goal_id, _, why = value.partition(":")
    goal, why = by_id.get(goal_id.strip()), why.strip()
    if goal is None:
        raise ValueError("%s= names no goal of this run: %r. Its goals are: %s" % (key, goal_id.strip(), ", ".join(by_id) or "none"))
    plain(why, key + "=" + goal["id"], WHY_CHARS)
    owners = owners_of(goal["id"], members)
    parts = [name for name in by_id if goal_of(name) == goal["id"]]
    if key == "done" and parts:
        raise ValueError("goal %s is settled by its parts: %s" % (goal["id"], ", ".join(parts)))
    if key == "done" and owners:
        # Seen 2026-12-28: a goal whose owner left it undone was finished by the coordinator, and closed as open.
        raise ValueError("goal %s is %s's: its report or verdict, and the candidate that lands it, settle it, not a command. "
                         "If somebody else did it, let it go first, then record it: %s"
                         % (goal["id"], ", ".join("@" + name for name in owners), "; ".join("`member %s goals=%s`" % (
                             name, ",".join(one for one in tied(members[name]) if one != goal["id"])) for name in owners)))
    if key == "done" and not why:
        raise ValueError("done=%s: needs what shows it, such as a commit or an address: done=%s:<evidence>" % (goal["id"], goal["id"]))
    if why:
        goal["record"] = {"state": key, "why": why, "seq": seq}
    else:  # `open=ID:` takes the mark off again
        goal.pop("record", None)


def ready_seqs(candidate: dict[str, Any]) -> dict[str, Any]:
    """The number of each worker's READY that CANDIDATE holds."""
    inputs = candidate.get("inputs")
    return {name: value[0] if isinstance(value, list) and value else value
            for name, value in (inputs if isinstance(inputs, dict) else {}).items()}


Standing = Tuple[str, int, str]  # a step or "open", the post that shows it, and why it is left open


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
        # Who passed the candidate on the table; a partial one never lands, so its pass finishes nobody's goal.
        # The board takes one pass a candidate, and any verifier's rejection withdraws it: while it stands it is the word
        # of every verifier at work when it was given (`verifiers`; one recorded before that field, the passer's).
        passer = "" if candidate.get("partial") else str(candidate.get("verified_by") or "").lstrip("@")
        # Each settles the goals it had then: one given since, to it or to its successor, was not reviewed. A record that
        # names the verifiers alone, or no goals for the passer, goes by what the roster says each has.
        among = candidate.get("verifiers")
        named = among if isinstance(among, dict) else dict.fromkeys(among if isinstance(among, list) else ())
        is_given = (self.members.get(passer) or {}).get("role") == "verifier"
        self.passed_goals: set[tuple[str, str]] = {
            (successor(str(name), self.members), goal) for name, goals in {passer: None, **named}.items()
            for goal in tied((self.members.get(name) or {}) if goals is None else {"goals": goals})} if is_given else set()
        import verify  # late: verify.py imports this package
        policy = policy_of(state)
        if policy["each_verifier"] == "on":  # then nobody's pass speaks for another
            own = verify.own_passes(self.members, posts, candidate, policy)
            self.passed_goals = {(name, goal) for name, goals in own.items() for goal in goals} if is_given else set()
            holds = holds and not verify.owed_passes(self.members, posts, candidate, policy)
        self.is_accepted = bool(candidate.get("accepted"))
        # What an accepted candidate held that was replaced before its commit was made: in the project only with this one.
        replaced = candidate.get("superseded")
        self.unlanded = {} if is_landed else {name: seq for one in (replaced if isinstance(replaced, list) else ())
                                              if isinstance(one, dict) and one.get("unlanded") for name, seq in ready_seqs(one).items()}
        # The board's post of a pass kept from the candidate this one replaced counts as the verdict it keeps: it carries
        # what that one left unread and unguarded.
        passes = [post["seq"] for post in posts if post.get("candidate") == candidate.get("candidate")
                  and (verdict_word(post) == "VERIFIED" or keeps_pass(post))]
        self.passed = passes[-1] if passes and candidate.get("verified_by") and holds and not candidate.get("partial") else 0
        verdict = next((post for post in posts if post["seq"] == self.passed), {})
        listed = {words: verdict.get(field) for field, words in CAVEATS.items()}
        self.caveat = "; ".join("%s: %s" % (words, ", ".join(map(str, some))) for words, some in listed.items()
                                if isinstance(some, list) and some)

    def reports(self, name: str) -> tuple[Any, Any]:
        """NAME's READY that the board counts, and the newest report in its own words; None for one there is not."""
        member = self.members[name]
        report = self.ready.get(name) or (self.latest.get(name) if member.get("killed") else None)
        if report and member.get("killed") and any(post["seq"] > report["seq"] and name in rejected(post) for post in self.posts):
            report = None  # sent back before it left: the piece was never done
        return report if report and report.get("kind") == "ready" else None, own_report(name, assigned(member, self.posts))

    def uncovered(self, name: str) -> list[str]:
        """What the report NAME's piece is judged by did not cover, settled or not."""
        report, own = self.reports(name)
        return left_out(self.members[name], own, self.members, self.posts)[0] if report and own else []

    def piece(self, name: str, goal_id: str = "") -> Standing:
        """(step or "open", the post that shows it, why it is left open) for owner NAME of GOAL_ID."""
        member = self.members[name]
        if member.get("role") == "verifier" and (name, goal_id) in self.passed_goals:
            # A verifier's piece is the candidate's pass, its own or the one it let stand. A new candidate, or a
            # verdict against this one, takes it back to work.
            if self.is_accepted and not self.is_owed:
                return "landed", self.passed, self.caveat
            if self.is_accepted or self.passed:
                return "verified", self.passed, self.caveat
        report, own = self.reports(name) if member.get("role") != "verifier" else (None, None)
        if report is None:
            if member.get("killed"):
                return "open", 0, "@%s was retired%s" % (name, ": " + str(member["why"]) if member.get("why") else "")
            if own and (own.get("kind") == "finding" or (own.get("handback") is True and not is_writer(member))):
                return "reported", own["seq"], ""
            return ("work" if member.get("id") else "todo"), 0, ""
        # A report the coordinator confirmed names what it left out in the member's own words, not the confirmation's.
        seq = own["seq"] if own and own["seq"] <= report["seq"] else report["seq"]
        undecided = left_out(member, own, self.members, self.posts)[1] if own else []
        if undecided:
            return "open", seq, "not covered: " + in_short(undecided)
        if own and is_part_awaited(member, own, self.members, self.posts):
            return "work", 0, ""
        if not is_writer(member):
            return "done", seq, ""  # nothing of its to land: the report the coordinator took is the result
        in_candidate = self.inputs.get(name) == report["seq"]
        if member.get("last_landed_seq") == report["seq"] != self.unlanded.get(name):
            # A later candidate still holds this READY; only an accepted one can owe the commit that puts it in the project.
            return ("verified" if in_candidate and self.is_owed else "landed"), (self.passed if in_candidate else 0) or seq, self.caveat if in_candidate else ""
        if in_candidate and self.passed:
            return "verified", self.passed, self.caveat
        return "reported", seq, ""

    def owners(self, goal_id: str) -> list[str]:
        """The members whose pieces say how far GOAL_ID is. One retired with nobody in its place counts beside the others
        while its piece is open: what it never reported is still undone, until `member NAME goals=` lets it go."""
        held = owners_of(goal_id, self.members)
        return [name for name in held if not self.members[name].get("killed") or self.piece(name, goal_id)[0] == "open"] or held

    def standing(self, pieces: list[Standing], record: Any) -> Standing:
        """How far a goal is: the least of its PIECES, or what a command recorded of one that has none."""
        if isinstance(record, dict) and record.get("state") == "open":
            return "open", 0, str(record.get("why") or "")
        if not pieces:
            if isinstance(record, dict) and record.get("state") == "done":
                return "done", 0, str(record.get("why") or "")  # its evidence is what the command was given, on no post
            return "todo", 0, ""
        left = next((piece for piece in pieces if piece[0] == "open"), None)
        if left:
            return left
        least = min(pieces, key=lambda piece: STEPS.index(piece[0]))
        if least[0] == "todo" and any(piece[0] != "todo" for piece in pieces):
            return "work", 0, ""
        return least

    def view(self, goal_id: str, label: str, owners: list[str], standing: Standing) -> dict[str, Any]:
        step, seq, why = standing
        if self.closed and step not in (*SETTLED, "open"):
            step, why = "open", CLOSED_WHY
        return {"id": goal_id, "label": label, "state": step, "owners": owners, "seq": seq, "why": why}

    def scope(self, name: str, goal_id: str = "") -> dict[str, Any]:
        """NAME's own piece of GOAL_ID, under what it owns."""
        return self.view(name, str(self.members[name].get("owns") or "@" + name), [name], self.piece(name, goal_id))

    def goal(self, goal: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
        """GOAL with its `parts`: the PARTS registered for it, then each member tied to the goal itself."""
        held = [(part, self.owners(part["id"])) for part in parts]
        steps = [self.standing([self.piece(name, part["id"]) for name in owners], part.get("record")) for part, owners in held]
        direct = self.owners(goal["id"])
        owners = list(dict.fromkeys([*(name for _, some in held for name in some), *direct]))
        return {**self.view(goal["id"], goal["label"], owners, self.standing([*steps, *(self.piece(name, goal["id"]) for name in direct)], goal.get("record"))),
                "parts": [*(self.view(part["id"], part["label"], some, step) for (part, some), step in zip(held, steps)), *(self.scope(name, goal["id"]) for name in direct)]}


def goals_view(state: dict[str, Any], posts: list[dict[str, Any]], ready: dict[str, Any], candidate: Any, holds: bool,
               is_landed: bool) -> dict[str, Any]:
    """attention --json's `goals`: {"registered", "items", "left"}. A run with no goal registered shows what each worker
    owns instead, so there is always a list to follow. `left` is what their owners' reports did not cover, by member."""
    board, members = Board(state, posts, ready, candidate, holds, is_landed), state["members"]
    goals = goals_of(state)
    if goals:
        names = {goal["id"] for goal in goals}
        # A part whose goal an edit of the file took away stands as a goal of its own.
        items = [board.goal(goal, [part for part in goals if goal_of(part["id"]) == goal["id"]])
                 for goal in goals if goal_of(goal["id"]) not in names]
    else:
        items = [{**board.scope(name), "parts": []} for name, member in members.items()
                 if name != COORDINATOR and isinstance(member, dict) and member.get("role", "worker") == "worker"
                 and member.get("consult") != "1" and successor(name, members) == name
                 and (not member.get("killed") or member.get("last_landed_seq"))]
    owners = dict.fromkeys(name for item in items for name in item["owners"])
    return {"registered": bool(goals), "items": items, "left": {name: left for name in owners if (left := board.uncovered(name))}}


def unowned_goals(view: dict[str, Any]) -> list[dict[str, Any]]:
    """The goals and parts of VIEW (`goals_view`) that no member owns and no command recorded: each stays at `todo`
    until `goals done=` or `goals open=` says otherwise. A goal with parts is settled by them, so its parts are read."""
    if not view["registered"]:
        return []
    leaves = [part for goal in view["items"] for part in ([one for one in goal["parts"] if goal_of(one["id"])] or [goal])]
    return [leaf for leaf in leaves if leaf["state"] == "todo" and not leaf["owners"]]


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
            report and report["seq"] > through and (report["kind"] != "ready" or is_writer(member)))

    return any(is_due(name, member) for name, member in members.items()
               if name != COORDINATOR and isinstance(member, dict) and not member.get("killed"))


def waived_checks(candidate: dict[str, Any]) -> list[str]:
    """The checks of the accepted CANDIDATE that failed and held nothing back, as they fail without its work too: those of
    the verifier's own run or the final one (`waived`), and those marked in the records of both tiers. Any other failure
    keeps a candidate from being accepted."""
    records = [candidate.get(key) for key in ("first_check", "check")]
    marked = [result["command"] for record in records if isinstance(record, dict)
              for result in record.get("results") or [] if isinstance(result, dict) and result.get("reason") == "waived"]
    return list(dict.fromkeys([*marked, *(candidate.get("waived") or [])]))


def landed_view(state: dict[str, Any], posts: list[dict[str, Any]], candidate: Any, is_landed: bool,
                pending: bool, startable: Container[str]) -> dict[str, Any] | None:
    """attention --json's `landed`: the last candidate, once its work is in the project, or None. `final` is false while
    more is asked for (`is_followed_up`) or a milestone is PENDING. Read off the candidate's own record: a shared one
    landed by `commit` puts no post on the board (seen 2026-12-24)."""
    if not is_landed or not isinstance(candidate, dict) or not candidate.get("accepted"):
        return None
    follow_up = is_followed_up(state["members"], posts, state.get("accepted_seq", 0), startable)
    waived = waived_checks(candidate)
    return {"candidate": candidate.get("candidate"), "commit": landed_commit(candidate) or None,
            "at": candidate.get("landed_at"), "final": not follow_up and not pending, **({"waived": waived} if waived else {})}


def finished_view(state: dict[str, Any], posts: list[dict[str, Any]], items: list[dict[str, Any]], goals: dict[str, Any],
                  ready: dict[str, Any], candidate: Any, pending: bool, startable: Container[str]) -> dict[str, Any] | None:
    """attention --json's `finished`: when the last member reported, in a run whose registered goals are all settled with
    no candidate made, so nothing will ever land; None in any other. An audit read as paused for good (seen 2026-12-24):
    its coordinator paused it, waiting for the user's close. ITEMS are the attention's."""
    members, team = state["members"], [post for post in posts if post["agent"] not in (COORDINATOR, LEAD)]
    settled = [goal["state"] in SETTLED for goal in goals["items"]]
    asks = [item for item in items if item["kind"] not in (*ASKS_NOTHING, "paused")]
    is_held = state.get("paused") and state.get("paused_by") != "pause"
    if state.get("closed") or is_held or pending or candidate is not None or asks or not (goals["registered"] and settled and all(settled) and team):
        return None
    is_reported = all(name in ready for name, member in members.items() if name != COORDINATOR and isinstance(member, dict)
                      and member.get("role", "worker") == "worker" and member.get("consult") != "1" and not member.get("killed"))
    if not is_reported or is_followed_up(members, posts, team[-1]["seq"], startable):
        return None
    return {"at": stamp_of(team[-1].get("time"))}


def goals_by_state(view: dict[str, Any]) -> dict[str, int]:
    """{state: how many of VIEW's registered goals stand there}, a goal's parts not counted; {} with none registered."""
    return dict(Counter(goal["state"] for goal in view["items"])) if view["registered"] else {}


def goals_section(view: dict[str, Any], cell: Callable[[object], str]) -> list[str]:
    """The summary's `Goals` section: a row for each goal and each part registered for it, CELL making a table's cell.
    What a pass did not vouch for is one text for all it landed, and the closeout above has it: the row points there.
    Nothing when no goal is registered: the team's table names what each member owns."""
    if not view["registered"]:
        return []
    rows = [row for goal in view["items"] for row in (goal, *(part for part in goal["parts"] if goal_of(part["id"])))]
    return ["## Goals", "", ", ".join("%d %s" % (count, state) for state, count in goals_by_state(view).items()) + ".", "",
            "| Goal | State | What | Owners | Why |", "| --- | --- | --- | --- | --- |",
            *("| %s |" % " | ".join(cell(value) for value in (
                row["id"], row["state"], row["label"], ", ".join("@" + name for name in row["owners"]),
                GAPS_ABOVE if row["why"] and row["state"] in ("verified", "landed") else row["why"])) for row in rows), ""]


def goals_text(view: dict[str, Any]) -> str:
    """The lines `goals` prints: each goal with the parts registered for it, and how many goals are settled."""
    def line(goal: dict[str, Any], indent: str = "") -> str:
        return "%s%-10s %s: %s%s%s" % (indent, goal["state"], goal["id"], goal["label"],
                                       " (%s)" % ", ".join("@" + name for name in goal["owners"]) if goal["owners"] else "",
                                       " - " + goal["why"] if goal["why"] else "")
    items, left = view["items"], view["left"]
    lines = [row for goal in items for row in (line(goal), *(line(part, "  ") for part in goal["parts"] if goal_of(part["id"])))]
    noted = "; parts the reports did not cover: %s" % ", ".join("@%s %d" % (name, len(some)) for name, some in left.items()) if left else ""
    return "\n".join([*lines, "%d of %d done%s" % (sum(goal["state"] in SETTLED for goal in items), len(items), noted)])
