"""What the posts say of the work: readiness, reports, questions, verdicts, and the ledger of findings."""
import json
import os
import re
import sys
from collections import Counter

from .journal import ASKS_NOTHING, COMMIT, COORDINATOR, REPORT_KINDS, VERIFICATION_FILE, is_handback
from .roster import (
    FAMILIES, assigned, assignment_start, briefed, dependencies, family, has_pending_milestones, held, kind_of,
    model_of, open_gaps, soft, successor, targets, team_of, writes,
)
from .text import NAME, REPORT_WORD, asks, body_lines, mentions, one_of, plain, unfenced, unquoted

BRIEF_FLAG = "--brief="
NEEDS_FLAG = "--needs="
SEE_POST = "see the post"


def idle_complete(state: dict, posts: "list[dict]", items: "list[dict]", landed) -> bool:
    """Whether the run has nothing left to do and every member has said so: open, unlanded, no milestone pending, no
    attention item that asks anything of anyone, at least one active member and no writer or verifier among them, and
    each of those a report on the board since the coordinator last addressed it. Read off those fields, never off a
    post's words. Kept apart from resting(), whose takeover by `bind --takeover` must not follow this: a writer-free
    run whose members all reported is still one a new conversation has no reason to take. Mirrors hooks/roster.ts
    idleComplete, a roster entry that is no object among them: both read past an entry no action could read as a
    member, rather than one side crashing where the other says the run is done."""
    if landed or state.get("closed") or has_pending_milestones(state):
        return False
    if [item for item in items if item["kind"] not in ASKS_NOTHING]:
        return False
    members = state.get("members")
    members = members if isinstance(members, dict) else {}
    active = {name: member for name, member in members.items()
              if name != COORDINATOR and isinstance(member, dict) and not member.get("killed")}
    if not active or any(writes(member) for member in active.values()):
        return False
    if any(member.get("role") == "verifier" for member in active.values()):  # a verifier holds a piece to judge
        return False
    if unaddressed_gaps(members, posts):  # a scope left unfinished at the ceiling nobody has picked up
        return False
    for name, member in active.items():  # a report of its own since the coordinator last asked it something
        asked = max([post["seq"] for post in posts if post.get("agent") == COORDINATOR and name in post.get("to", [])] or [0])
        # The newest statement of its current assignment (see `assigned`) after that ask, whatever its kind: a REVISE
        # there withdraws the work, and a hand-back after an older READY is the later word, so the order of the posts
        # decides and never the kinds' precedence. A scope change that posts no withdrawal (there was no READY or
        # FINDING to withdraw) leaves the old hand-back on the board, and it says nothing about the new scope.
        said = [post for post in assigned(member, [post for post in posts if post.get("agent") == name])
                if post["seq"] > asked and (post.get("kind") in REPORT_KINDS or is_handback(post))]
        if not said or said[-1].get("kind") == "revise":
            return False
    return True


def unaddressed_gaps(members, posts):
    """The ceiling scopes still open that no coordinator post has answered since: [(name, its statement's number)].
    A member that stopped at the ceiling leaving `uncovered` items, with no successor down its `replaced_by` chain that
    covered them, keeps the run from being done until the coordinator answers that statement, by naming the member or
    the post. An answered gap is no reason to keep a run awake: the coordinator is steering it."""
    open_ = []
    for name, seq in open_gaps(members, posts):
        # A gap with a statement of its own is answered by a `re` naming it or by a post naming the member. A
        # statement-less one has no number of its own to reply to: `answer_boundary` is only the time it must come
        # after, and the post that boundary lands on may belong to another member, so a reply to that one answers that
        # member and not this gap (2026-12-20: `re=[2]` cleared @ab's gap by answering @cd).
        boundary = seq if seq is not None else answer_boundary(members[name], posts, name)
        answered = [post for post in posts if post.get("agent") == COORDINATOR and post["seq"] > boundary
                    and (name in post.get("to", []) or (seq is not None and seq in (post.get("re") or [])))]
        if not answered:
            open_.append((name, seq))
    return open_


def answer_boundary(member, posts, name):
    """The number a coordinator's answer to NAME's statement-less gap must come after: NAME's newest post on MEMBER's
    current assignment, else the change of assignment itself. A member that says nothing about the scope has no
    statement to answer, so the word that set the scope answers nothing: the brief sits at or before the change, and
    only a coordinator post after it is the coordinator steering this scope (2026-12-20: point 0 let the brief answer
    the gap, and `idle_complete` then called the run done). A time bound only, never a post number to reply to: the
    newest post at the change may be another member's."""
    mine = assigned(member, [post for post in posts if post.get("agent") == name])
    return max([post["seq"] for post in mine] or [assignment_start(member)])


def unmet(member, members, ready, reported=None):
    """The dependencies MEMBER still waits for. One it needs (depends=) must be READY. One it only comes after (after=)
    is also done once its member was retired with no successor: a fan-in then goes on with the reports there are.
    REPORTED is the post number of MEMBER's own READY, when that is what is being judged: a report made before the
    retirement was built on the retired member's work, a rejected commit perhaps, and does not stand again.
    Ported from the `after` edges of Deuz-SDK's swarm scheduler (MIT, Copyright (c) 2026 Umutcan Edizaslan)."""
    after = soft(member)

    def gone(dep):
        retired = members.get(dep, {})
        return dep in after and retired.get("killed") and (reported is None or reported > retired.get("retired_at", 0))
    return [dep for dep in dependencies(member) if dep not in ready and not gone(dep)]


def latest_reports(posts):
    latest = {}
    for post in posts:
        if post.get("kind") in REPORT_KINDS:
            latest[post.get("subject", post["agent"])] = post
    return latest


def rejected(post, members):
    """The workers a verifier's NOT PASSED is about: those its first line names, or failing that every worker it reaches.
    A post records them when it is written, so a later change of groups or roles moves no verdict; older posts are
    worked out from the roster as it stands."""
    recorded = post.get("rejects")
    if isinstance(recorded, list) and all(isinstance(name, str) for name in recorded):
        return recorded
    if "outcome" in post or "ask" in post:  # a verdict action's post records whom it rejects; a newer post is no verdict
        return []
    word = REPORT_WORD.match(post["text"])
    if not word or word[1] != "NOT PASSED" or members.get(post["agent"], {}).get("role") != "verifier":
        return []
    reached = post.get("to", [])
    head = post["text"].split("\n", 1)[0]
    named = mentions(head)

    def rejectable(name, explicit=False):
        entry = members.get(name, {})
        if entry.get("role") != "worker" or entry.get("consult") == "1":
            return False
        return explicit or kind_of(entry) != "investigator"

    head_workers = [name for name in targets(head, members, include_killed=True, sender=post["agent"])
                    if name in reached and members.get(name, {}).get("role") == "worker"]
    first = [name for name in head_workers
             if rejectable(
                 name, explicit=(name in named or ("all" not in named and members.get(name, {}).get("group") in named)))]
    if head_workers:
        return first
    return [name for name in reached if rejectable(name)]


def readiness(members, posts):
    ready, refused = {}, {}
    for post in posts:
        for name in rejected(post, members):
            refused[name] = post["seq"]
    # Evaluate the latest reports in board order so prerequisites must still be current.
    # A question the coordinator put to a worker after its READY (`post --ask`) sends it back to work: the READY
    # counts again once the worker answers by number (`re`) or reports READY anew. Seen live: checks were queued on a
    # READY the coordinator had just asked the worker to rework, failed on the worker's own build, and woke the
    # coordinator for nothing.
    asked = {recipient for _, asker, recipient in unanswered(members, posts) if asker == COORDINATOR}
    for name, post in sorted(latest_reports(posts).items(), key=lambda entry: entry[1]["seq"]):
        member = members.get(name, {})
        # A NOT PASSED withdraws the report it answers: the fix is on the record only once the worker reports again.
        if (post["kind"] == "ready" and member.get("role") == "worker" and not member.get("killed")
                and name not in asked
                and refused.get(name, 0) < post["seq"]
                and not unmet(member, members, ready, post["seq"])):
            ready[name] = post
    return ready


def unread_of(name, members, posts):
    return [p["seq"] for p in posts if p["seq"] > members[name]["last_read_seq"] and name in p["to"]]


# What makes a post that names a candidate a request to its verifier: "test", "run it again", "re-check", "review".
REQUEST = re.compile(r"\b(?:re-?)?(?:test|verify|review|run|check)\b", re.I)


def open_candidates(d):
    """The candidates of run D a verdict can answer, as (the one on the table, {id: the reports it held}), read off
    verification.json: the one on the table, unless it was accepted, and those it replaced, which hold no report once
    it was accepted, so a verdict on one withdraws nothing it was made of. ({} when none is on record.)"""
    try:
        with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
            candidate = json.load(f)
    except (FileNotFoundError, ValueError):
        candidate = None
    if not isinstance(candidate, dict) or not isinstance(candidate.get("candidate"), str):
        return None, {}
    accepted = bool(candidate.get("accepted"))
    current = None if accepted else candidate["candidate"]
    known = {entry["candidate"]: None if accepted else entry.get("inputs") for entry in candidate.get("superseded") or []
             if isinstance(entry, dict) and isinstance(entry.get("candidate"), str)}
    if not accepted:
        known[current] = candidate.get("inputs")
    return current, known


def requested(sender, members, posts, current, known):
    """The candidate the newest request SENDER has read names: a post to it that asks for a test, by the newest known
    candidate it names, the one on the table first. A post that merely mentions a candidate asks for nothing."""
    def cited(text):
        found = [name for name in known if re.search(r"(?<![0-9A-Za-z])%s(?![0-9A-Za-z])" % re.escape(name), text)]
        if current in found:
            return current
        return found[-1] if found else None

    through = members.get(sender, {}).get("last_read_seq", 0)
    return next((cited(p["text"]) for p in reversed(posts) if p["seq"] <= through and p["agent"] != sender
                 and sender in p["to"] and REQUEST.search(p["text"]) and cited(p["text"])), None)


def answered(d, sender, named, members, posts):
    """The candidate VERIFIER SENDER's verdict answers, as (its id, the reports it held, why, the id on the table,
    sure): NAMED, the verdict's candidate, which must be one on record; else the one the verifier is testing and has given no
    verdict on, as verify.py records it; else the one the newest request it has read names, which is not sure; else
    the one on the table. A verdict written while a replacement was prepared answers the candidate it was about, not
    whatever is on the table by the time it is posted. All None when no candidate is being verified."""
    current, known = open_candidates(d)
    if named is not None and named not in known:  # a mistyped id, never a verdict on none
        sys.exit("no candidate %s is open to a verdict: %s. Nothing was posted" % (named, (
            "give the id `prepare` printed (%s), or leave candidate out" % ", ".join(sorted(known))) if known
            else "none is, so leave candidate out"))
    tested = members.get(sender, {}).get("tested")
    for answer, why, sure in ((named, "which it names", True),
                              (tested if tested in known else None, "the one you tested last", True),
                              (requested(sender, members, posts, current, known), "the one the latest request you read names", False),
                              (current, "", True)):
        if answer:
            held = known[answer]
            return answer, held if isinstance(held, dict) else None, why, current, sure
    return None, None, None, None, False


def in_play(d, name, members, posts=()):
    """True when the candidate being tested or waiting to be accepted holds NAME's work: a change to that report
    kills the candidate, so its verifier has to hear. Not once a verifier's NOT PASSED on the board rejected NAME on
    it and NAME has not reported since: that verdict killed the candidate already, and its author knows. Read off
    POSTS, so only a verdict that reached the board counts, and a new READY ends it. Seen live: a verifier rejected a
    candidate on review alone, and the worker's REVISE woke it, and the coordinator, to answer that they were waiting."""
    try:
        with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
            candidate = json.load(f)
    except (OSError, ValueError):
        return False
    if not (isinstance(candidate, dict) and not candidate.get("accepted") and name in held(candidate, members)):
        return False
    # A confirmed finding is a READY in the coordinator's name with the investigator as its subject, as readiness reads it.
    reported = max((post["seq"] for post in posts if post.get("subject", post["agent"]) == name and post.get("kind") == "ready"), default=0)
    return not any(post["seq"] > reported and post.get("candidate") == candidate.get("candidate")
                   and name in rejected(post, members) for post in posts)


def question_flags(cmd, args, posts):
    """(ask, re, ARGS without them): the --ask or --no-ask a post or revise must carry exactly one of, and the posts
    its --re=N[,N] answers. A ready with neither asks nothing, and its post holds `ask: false` as if it had said so: the
    action itself tells the board what comes next. Seen live: three members of three each lost a step to that refusal.
    The board reads these fields, never the wording, to know what is asked and answered."""
    said = {arg for arg in args if arg in ("--ask", "--no-ask")}
    if len(said) != 1 and (said or cmd != "ready"):
        # One line with the form to type: a run begun before 0.4.12 meets this on its first post and loses one turn.
        name = next((arg for arg in args if not arg.startswith("--")), "NAME")
        sys.exit("%s takes --ask when it asks its recipients something, or --no-ask when it does not: exactly one of the "
                 "two, as in %s %s --no-ask %s. Nothing was posted"
                 % (cmd, cmd, name, {"post": "<text>", "ready": "[COMMIT|HEAD]", "revise": "<reason>"}[cmd]))
    replies, rest = replies_in(args, posts)
    return "--ask" in said, replies, [arg for arg in rest if arg not in ("--ask", "--no-ask")]


def brief_target(sender, given, members):
    """The members `post --brief=NAME[,NAME]` (GIVEN, each flag typed) briefs, in the house comma form: each a registered,
    active member that is not the coordinator, a group or @all resolved to its members as the roster stands now, each
    once. Only the coordinator briefs."""
    if sender != COORDINATOR or len(given) != 1:
        sys.exit("--brief=NAME[,NAME] marks the coordinator's brief, given once. Nothing was posted")
    names = []
    for typed in given[0].split(","):
        name = typed.strip().lstrip("@").lower()
        # A registered member by its own name, even one older than today's naming rule (`member` keeps those); any other
        # word must be a whole name, so `parser/typo` never resolves to the `@parser` that `targets` finds inside it.
        if name in members:
            found = [name]
        elif NAME.fullmatch(name):
            found = [n for n in targets("@" + name, members, sender=sender) if n != COORDINATOR]
        else:
            found = []
        if not name or name == COORDINATOR or not found or any(members[n].get("killed") for n in found):
            sys.exit("--brief names registered members that are still active, not %r. Nothing was posted" % typed)
        names += [n for n in found if n not in names]
    return ",".join(names)


def replies_in(args, posts):
    """(the posts --re=N[,N] among ARGS answers, ARGS without it)."""
    replies = []
    for arg in args:
        if arg.startswith("--re="):
            for part in arg[len("--re="):].split(","):
                if not re.fullmatch(r"[0-9]{1,9}", part.strip()) or not 1 <= int(part) <= len(posts):
                    sys.exit("--re takes the numbers of posts on this board that this one answers, such as --re=4,7; %r is "
                             "none. Nothing was posted" % part)
                replies.append(int(part))
    return list(dict.fromkeys(replies)), [arg for arg in args if not arg.startswith("--re=")]


def unanswered(members, posts):
    """Track pending questions per asker and recipient in board order."""
    pending = {}
    for post in posts:
        text = post["text"]
        sender = post["agent"]
        responder = successor(sender, members)
        if "ask" in post:  # its fields say what it asks and answers, and whether it is a report: never its first word
            # A report's question is read whole by `read`, not tracked here; a `revise` is the one kind that is tracked.
            asking = bool(post["ask"]) and not ((post.get("kind") not in (None, "revise")) or "outcome" in post)
            cited, named = [str(seq) for seq in post.get("re", [])], []
        else:
            # Legacy: a post written before 0.4.12 carries no `ask` field, so its wording is all there is to read.
            report = post.get("kind") or "outcome" in post or REPORT_WORD.match(text)
            asking = not report and asks(text)
            text = unquoted(text)  # `re #99` in a code span cites nothing
            # "re #4" or "re: #4", and every number of "re #4, #7 and #9" or "re #4 #7 #9"
            cited = [seq for run in re.findall(r"\bre(?:\s+|\s*:\s*)((?:#[0-9]+(?:\s*(?:,|and|&)?\s*))+)", text, re.IGNORECASE)
                     for seq in re.findall(r"#([0-9]+)", run)]
            # A bare "#7" cites too, but only a question put to the poster: "@regions Thanks #7" answers it.
            named = [] if report or cited else re.findall(r"(?<![A-Za-z0-9_&])#([0-9]+)", text)
        # Only a citation settles: a post that cites nothing may be about anything, and the asker still waits. It
        # settles by the question's number, whoever the post reaches, so a bare `re #7` closes it and wakes nobody.
        # The asker withdraws its own question the same way, and the coordinator's ruling settles it for everyone it
        # was put to: a member asked in the same post owes no second answer.
        for key, seqs in pending.items():
            for seq in (cited + named if key[1] == responder else cited if sender in (key[0], COORDINATOR) else []):
                seqs.pop(seq.lstrip("0"), None)
        # A worker's READY is its answer to what the coordinator asked of it before: the rework it was sent back for is
        # in the report, and `readiness` held the old READY back until now. Read off the post's kind and its sender,
        # never its words. A member's own question to a peer still closes only by its number.
        # A confirmed finding is a READY in the coordinator's name: it answers for its subject, the investigator.
        if post.get("kind") == "ready":
            pending.pop((COORDINATOR, successor(post.get("subject", sender), members)), None)
        for recipient in post.get("to") or ():  # `readiness` reads a READY about to be posted, addressed to nobody yet
            target = successor(recipient, members)
            if asking and target in members and not members[target].get("killed"):
                pending.setdefault((sender, target), {})[str(post["seq"])] = post["seq"]
    # A removed member is waiting for nothing: its questions close with it.
    return sorted((seq, asker, recipient) for (asker, recipient), seqs in pending.items() for seq in seqs.values()
                  if not members.get(asker, {}).get("killed"))


def runnable(name, members, posts, ready, held=()):
    """Whether NAME can act now, so starting its agent costs no idle wait: a worker once its dependencies are READY,
    a verifier once every non-consultant worker is, once a worker its reviews= names is, or once a post after its
    brief asks it for an early review. Never a verifier HELD waits for the detached checks (held_verifiers)."""
    member = members[name]
    if name in held or member.get("milestone_held") == "1":
        return False
    # The coordinator's brief released its hold: its work is what it was asked for. A slot since given other work has
    # that work's own dependencies.
    if member.get("start_now") == "1" and member.get("role") == "verifier":
        return True
    if member.get("role") != "verifier":
        return not unmet(member, members, ready)
    if all(n in ready for n, e in team_of(members).items()
           if e.get("role") == "worker" and e.get("consult") != "1" and e.get("milestone_held") != "1"):
        return True
    # With reviews= it reviews each named worker's READY as it arrives: one of them standing is work for it.
    watched = set(filter(None, member.get("reviews", "").split(",")))
    if any(n in ready and members[n].get("role") == "worker" for n in (ready if "all" in watched else watched)):
        return True

    def brief(p):  # NAME's brief: by its fields; an older post, any brief that reached it
        return name in briefed(p) if "ask" in p else name in p["to"] and bool(briefed(p))

    # A second brief asks for no review. A READY or REVISE reaches a verifier on its own, and while a worker is
    # unready never does, even when it names one. @all and a group are news it reads on its first turn anyway:
    # only its name or @verifiers asks it to start.
    briefs = [p["seq"] for p in posts if brief(p)]
    # The request is the coordinator's: a member that names the verifier in an interim note starts no review of half
    # the work. Seen live: one such mention cost a verifier a round of interim verdicts, one of them wrong.
    return bool(briefs) and any(p["seq"] > briefs[0] and name in p["to"] and not p.get("kind") and not briefed(p)
                                and p["agent"] == COORDINATOR and mentions(p["text"]) & {name, "verifiers"} for p in posts)


def rework(state, posts):
    """The NOT PASSED posts each worker has received in a row, one for each candidate it failed in: a second
    verdict on the same candidate, such as test results added to a source review, is the same failure. A verifier's
    VERIFIED covers every worker and starts the count again, as does an accepted candidate. A replacement carries its
    predecessor's count: the piece failed, whoever held it, so replacing a worker never buys three more cycles."""
    members, failed, latest = state["members"], {}, {}
    for post in posts:
        if post.get("kind") == "ready":
            # New work: a verdict on it is a new failure, whatever candidate is on the table. A confirmed finding is
            # posted by the coordinator about its investigator.
            latest.pop(successor(post.get("subject", post["agent"]), members), None)
        # What the post records makes it a verifier's, whatever its author's role is now; an older post records
        # nothing, and goes by the role.
        word = verdict_word(post, members)
        if post["seq"] <= state.get("accepted_seq", 0) or not word:
            continue
        if word == "VERIFIED" and post.get("partial"):  # a partial pass clears only the workers it held
            for name in post.get("members", []):
                failed.pop(successor(name, members), None)
                latest.pop(successor(name, members), None)
        elif word == "VERIFIED":
            failed, latest = {}, {}
        elif word == "NOT PASSED":
            for name in dict.fromkeys(successor(name, members) for name in rejected(post, members)):
                # A verdict made with no candidate on the table is counted on its own.
                if post.get("candidate") is None or latest.get(name) != post["candidate"]:
                    failed.setdefault(name, []).append(post["seq"])
                latest[name] = post.get("candidate")
    return failed


def repeated(state, posts, found=None):
    """rework(), each worker's failures counted from the oldest defect still open against it: a verdict that closes
    every earlier defect and raises a new one starts the count again, since nothing has failed twice. A verifier that
    rewords a defect closes nothing by it, so its verdicts go on counting. With no open defect on record, every
    failure counts."""
    found = ledger(state, posts) if found is None else found
    counted = {}
    for name, seqs in rework(state, posts).items():
        since = min((f["seq"] for f in found.values() if f["open"] and name in f["owners"]), default=0)
        counted[name] = [seq for seq in seqs if seq >= since] or seqs
    return counted


def stronger(state, name):
    """The model family one step above NAME's, when a worker that keeps failing may be replaced on it once: a worker
    below Opus whose piece has not been moved to a stronger model before, where the run's limits allow workers that
    family. "" otherwise. A replacement on the same model, such as one for an unreachable worker, used nothing up."""
    members = state["members"]
    member, limits = members[name], state.get("limits", {})
    own = family(model_of(member))
    if kind_of(member) != "worker" or own not in ("haiku", "sonnet"):
        return ""
    held, seen = name, set()
    while held not in seen:  # back through the members that held the piece before
        seen.add(held)
        before = next((n for n, m in members.items() if m.get("replaced_by") == held), None)
        if before is None:
            break
        ranks = [FAMILIES.index(family(model_of(members[n]))) if family(model_of(members[n])) in FAMILIES else -1
                 for n in (before, held)]
        if ranks[0] < ranks[1]:
            return ""
        held = before
    step = FAMILIES[FAMILIES.index(own) + 1]
    # A limit that names this member allows the family to it alone, not to the new name its replacement takes.
    return step if step not in limits or "worker" in limits[step].split(",") else ""


# The finding ledger. Every defect a verifier's NOT PASSED raises gets an id from the board, the worker answers each id
# in its next READY, and only the verifier closes one. Ported from OpenSwarm's findingLedger.ts (MIT, Copyright (c) 2026
# Heewon Oh) onto the board's record: the ledger is worked out from the posts and never stored, so a replay changes
# nothing. Ids come from the board, never from a model: a verifier rewords a defect from round to round, so neither a
# label of its own nor a hash of the text would stay stable.
FINDING_ID = r"(?<![\w-])(F\d+)\b"
BULLET = re.compile(r"(?:[-*]|\d+[.)])[ \t]+")  # at the start of a line only: an indented item is detail of the one above
# `F<n>:` or `[F<n>]` only: "F1 score is low" is prose, no tag.
ID_TAG = re.compile(r"\s*(?:\[%s\]\s*(?:[:\-—–]\s*)?|%s\s*:\s*)" % (FINDING_ID, FINDING_ID), re.I | re.A)
CLOSE_WORDS, OPEN_WORDS = "resolved|closed|verified", "still open|open|unresolved|not fixed"
# A line that is essentially `F<n>: <ruling>`, bulleted or not. After the ruling word comes nothing, or ` — reason`,
# ` - reason` or `: reason`: "verified the bug still reproduces" and "closed-form estimate" are prose, no rulings.
RULING_LINE = re.compile(
    r"^[ \t]*(?:[-*][ \t]*)?(?:\[%s\][ \t]*[:\-—–]?|%s[ \t]*[:\-—–])[ \t]*(%s|%s)[.!]?(?:[ \t]*(?:—|–|:)[ \t]*\S.*|[ \t]+-[ \t]+\S.*)?[ \t]*$"
    % (FINDING_ID, FINDING_ID, CLOSE_WORDS, OPEN_WORDS), re.I | re.M | re.A)
# An `open` ruling anywhere in the text. Loose on purpose: it can only keep an id open, never close one.
LOOSE_OPEN = re.compile(r"%s\]?[ \t]*[:\-—–][ \t]*(?:%s)\b" % (FINDING_ID, OPEN_WORDS), re.I | re.A)
# One answer: `F<n>: fixed|disputed — evidence`. The evidence runs to the end of the line or to the next answer.
RESPONSE_LINE = re.compile(
    r"\[?%s\]?[ \t]*[:\-—–][ \t]*(fixed|disputed)\b[ \t]*(?:[:\-—–][ \t]*)?([^\n]*?)"
    r"(?=[ \t]+(?:[-*][ \t]*)?\[?F\d+\]?[ \t]*[:\-—–][ \t]*(?:fixed|disputed)\b|[ \t]*$)" % FINDING_ID, re.I | re.M | re.A)
DISPUTE_PAUSE = 1  # reviews in a row that keep open what the worker disputed, before the run is paused
# A verifier's verdict is the `verdict` action's fields; the first word of its text is written from them. An older post
# carries no `outcome` and is read by that word, as it was written.
OUTCOMES = {"pass": "VERIFIED", "fail": "NOT PASSED", "blocked": "NOT VERIFIED"}
KIND_WORDS = {"ready": "READY", "revise": "REVISE", "finding": "FINDING"}  # mirrors KIND_WORDS in hooks/text.ts
RULINGS, ANSWERS = ("resolved", "open"), ("fixed", "disputed")
# What a new finding's root cause is (tests/parity.json `causes`): `stats` counts failures by it.
CAUSES = ("compile", "unit", "integration", "seam", "hygiene", "spec-miss", "design", "review", "infra")
# The causes a rejected worker's own change explains: a verdict over these only is that worker's to fix, with nothing
# for the coordinator to rule on. A seam, an integration, a design or a spec miss is not one worker's to settle, and an
# infra failure is nobody's change at all: those wake the coordinator whatever they reject.
OWN_WORK_CAUSES = ("compile", "unit", "hygiene", "review")
ID = re.compile(r"F[1-9]\d*")


def verdict_word(post, members):
    """VERIFIED, NOT PASSED or NOT VERIFIED when POST is a verifier's verdict, else None: the `outcome` the verdict
    action records. An older post goes by its first word, when it records a verifier's verdict or its author is one."""
    if "outcome" in post or "ask" in post:  # a post this version wrote is a verdict by its field alone
        return OUTCOMES.get(post.get("outcome"))
    word = REPORT_WORD.match(post["text"])
    if word and word[1] in OUTCOMES.values() and (
            "rejects" in post or post.get("rules") or members.get(post["agent"], {}).get("role") == "verifier"):
        return word[1]
    return None


# A verdict's or a READY's text fields are kept twice, in its text and its fields: bounded, so one record stays a
# small part of what `tail` returns, and a defect's evidence points to a log rather than holding it.
EVIDENCE_MAX, NOTE_MAX, FINDINGS_MAX = 4_000, 12_000, 40


def evidence(value, what):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("%s needs evidence: where, and the check or reasoning that shows it" % what)
    return plain(value.strip(), what + "'s evidence", EVIDENCE_MAX)


def finding_id(value, what):
    if not isinstance(value, str) or not ID.fullmatch(value.upper()):
        raise ValueError("%s is a finding id the board gave, such as F1, not %r" % (what, value))
    return value.upper()


def verdict_rejects(given, outcome):
    """The workers a verdict GIVEN with OUTCOME rejects, as names: a fail names some, and only a fail does."""
    rejects = given.get("rejects", [])
    if not isinstance(rejects, list) or not all(isinstance(name, str) and name.strip() for name in rejects):
        raise ValueError("rejects is a list of worker names")
    rejects = list(dict.fromkeys(name.strip().lstrip("@").lower() for name in rejects))
    if outcome == "fail" and not rejects:
        raise ValueError("a fail names the workers it rejects, and only a fail does")
    if rejects and outcome != "fail":
        raise ValueError("only a fail rejects workers")
    return rejects


def finding_record(entry, what):
    """One entry of a verdict's findings, WHAT by its place, checked for shape: (its status, {"evidence", "id" when
    given, "revision" and "cause" when given}). A resolved one names the id it closes."""
    extra = set(entry) - {"id", "revision", "status", "evidence", "cause"}
    if extra:
        raise ValueError("%s takes id, revision, status, evidence and cause, not %s" % (what, ", ".join(sorted(extra))))
    status = one_of(entry.get("status", "open"), RULINGS, what + "'s status")
    record = {"evidence": evidence(entry.get("evidence"), what)}
    if entry.get("id") is not None:
        record["id"] = finding_id(entry["id"], what + "'s id")
    revision = entry.get("revision")
    if revision is not None:
        if not isinstance(revision, str) or not COMMIT.fullmatch(revision.lower()):
            raise ValueError("%s's revision is the full commit id it was judged on" % what)
        record["revision"] = revision.lower()
    if entry.get("cause") is not None:
        record["cause"] = one_of(entry["cause"], CAUSES, what + "'s cause")
    if status == "resolved" and "id" not in record:
        raise ValueError("%s is resolved, so it names the id it closes" % what)
    return status, record


def sort_findings(findings, ruled):
    """Check each of FINDINGS and sort it: a resolved one goes into RULED with its evidence. (The records it raises,
    the places of the new ones that name no cause.)"""
    raised, uncaused = [], []
    for index, entry in enumerate(findings, 1):
        status, record = finding_record(entry, "finding %d" % index)
        if status != "resolved":
            raised.append(record)
            if "id" not in record and "cause" not in record:
                uncaused.append(index)
        elif ruled.get(record["id"], ("resolved",))[0] != "resolved":
            raise ValueError("%s is both resolved and open" % record["id"])
        else:
            ruled[record["id"]] = ("resolved", record["evidence"])
    return raised, uncaused


def verdict_findings(given, outcome):
    """A verdict GIVEN's defects and rulings, checked for shape and against OUTCOME: (the findings it raises,
    {id: (ruling, why)}). Only a fail raises one, and a pass keeps none open."""
    findings, rulings = given.get("findings", []), given.get("rulings", {})
    if not isinstance(findings, list) or not all(isinstance(entry, dict) for entry in findings):
        raise ValueError("findings is a list of objects: id (none for a new one), revision, status, evidence, cause")
    if len(findings) > FINDINGS_MAX:
        raise ValueError("a verdict holds at most %d findings: name the rest in one that points to a file" % FINDINGS_MAX)
    if not isinstance(rulings, dict):
        raise ValueError('rulings is an object such as {"F1": "resolved"}')
    ruled = {finding_id(name, "a ruling's key"): (one_of(ruling, RULINGS, "a ruling"), "") for name, ruling in rulings.items()}
    raised, uncaused = sort_findings(findings, ruled)
    if outcome != "fail" and raised:
        raise ValueError("only a fail raises findings; rule on an id with rulings")
    if uncaused:  # one raised again keeps the cause it was raised with
        raise ValueError("finding %d is new, so it names its cause, one of %s" % (uncaused[0], ", ".join(CAUSES)))
    # A pass closes every finding it covers, whatever its rulings say: one it keeps open would read as a contradiction.
    kept = sorted(name for name, (ruling, _) in ruled.items() if ruling == "open")
    if outcome == "pass" and kept:
        raise ValueError("a pass closes the findings it covers, so it keeps none open (%s): give a fail to keep one" % kept[0])
    again = [entry["id"] for entry in raised if "id" in entry]
    clash = sorted(set(again) & {name for name, (ruling, _) in ruled.items() if ruling == "resolved"}) or sorted(
        {name for name in again if again.count(name) > 1})
    if clash:
        raise ValueError("%s is raised twice, or raised and resolved at once" % clash[0])
    return raised, ruled


def verdict_fields(raw):
    """The verdict action's input, a JSON object, checked for shape: {"outcome", "candidate", "rejects", "findings",
    "rulings", "note"}. Raises ValueError with what is wrong. Whether the ids, workers and candidate are this run's is
    the caller's to check, under the lock."""
    try:
        given = json.loads(raw)
    except ValueError:
        raise ValueError("a verdict is a JSON object") from None
    if not isinstance(given, dict):
        raise ValueError("a verdict is a JSON object")
    extra = set(given) - {"outcome", "candidate", "rejects", "findings", "rulings", "note"}
    if extra:
        raise ValueError("a verdict takes outcome, candidate, rejects, findings, rulings and note, not %s" % ", ".join(sorted(extra)))
    outcome = one_of(given.get("outcome"), tuple(OUTCOMES), "outcome")
    candidate = given.get("candidate")
    if candidate is not None and (not isinstance(candidate, str) or not re.fullmatch(r"[\w.-]{1,100}", candidate)):
        raise ValueError("candidate is the id `prepare` printed")
    rejects = verdict_rejects(given, outcome)
    raised, ruled = verdict_findings(given, outcome)
    note = given.get("note", "")
    if not isinstance(note, str):
        raise ValueError("note is text")
    return {"outcome": outcome, "candidate": candidate, "rejects": rejects, "raised": raised, "ruled": ruled,
            "note": plain(note.strip(), "note", NOTE_MAX)}


def verdict_text(given, candidate, line=""):
    """The text every reader sees of a verdict, written from its fields: who it addresses and its word, each defect as
    a bullet with its id, each ruling on a line of its own, then the note. LINE follows a pass's candidate id."""
    head = " ".join("@" + name for name in given["rejects"]) or "@" + COORDINATOR
    lines = [" ".join(part for part in (head, OUTCOMES[given["outcome"]], candidate, line) if part)]
    for entry in given["raised"]:
        body = entry["evidence"].replace("\n", "\n  ")
        lines.append("- %s%s%s" % (entry["id"] + ": " if "id" in entry else "", body,
                                   " (at %s)" % entry["revision"][:12] if "revision" in entry else ""))
    lines += ["%s: %s%s" % (name, ruling, " — " + why.replace("\n", " ") if why else "")
              for name, (ruling, why) in given["ruled"].items()]
    return "\n".join(lines + (["", given["note"]] if given["note"] else []))


def answers_of(post, known):
    """{id: (fixed or disputed, the evidence)} for the ids in KNOWN that a READY answers: its `answers` field; an older
    READY, which has none, by its lines."""
    if "answers" not in post:
        return answers_in(post["text"], known)
    return {name: (answer["status"], answer["evidence"]) for name, answer in post["answers"].items() if name in known}


def rulings_in(text):
    """{id: "resolved" or "open"} as a verifier's text rules. `F2: resolved` (or closed, verified) closes, only as a whole
    line; `F2: open`, `still open` or `not fixed` keeps open, read anywhere. "fixed" closes nothing: it is the worker's
    word, and a verifier quoting the worker must not close an id. Where an id carries both, open wins."""
    rulings, text = {}, unfenced(text, include_indented=True)
    for match in RULING_LINE.finditer(text):
        name = (match[1] or match[2]).upper()
        if rulings.get(name) != "open":
            rulings[name] = "resolved" if match[3].lower() in CLOSE_WORDS.split("|") else "open"
    for match in LOOSE_OPEN.finditer(text):
        rulings[match[1].upper()] = "open"
    return rulings


def answers_in(text, known):
    """{id: (fixed or disputed, the evidence)} for the ids in KNOWN that a worker's report answers. An answer with no
    evidence is none, and neither are two different answers to one id, since neither can be trusted."""
    seen, conflicted = {}, set()
    for match in RESPONSE_LINE.finditer(unfenced(text, include_indented=True)):
        name, evidence = match[1].upper(), match[3].strip()
        if name not in known:
            continue
        answer = (match[2].lower(), evidence) if evidence else None
        if name in seen and seen[name] != answer:
            conflicted.add(name)
        seen[name] = answer
    return {name: answer for name, answer in seen.items() if answer and name not in conflicted}


def tagged(text):
    """[(the id a NOT PASSED puts on a defect, the defect's text)]: an id on a bullet, or one in brackets right after
    the verdict word for a verdict that is one defect in prose."""
    lines, found = unfenced(text, include_indented=True).split("\n"), []
    for line in lines:
        mark = BULLET.match(line)
        tag = mark and not RULING_LINE.fullmatch(line) and ID_TAG.match(line, mark.end())
        if tag:
            found.append(((tag[1] or tag[2]).upper(), line[tag.end():].strip()))
    word = REPORT_WORD.match(lines[0])
    whole = word and re.match(r"[ \t]*\[(F\d+)\]", lines[0][word.end():], re.I | re.A)
    if whole:
        summary = re.sub(r"^(?:[ \t.:,;—–-]|@[A-Za-z0-9][A-Za-z0-9_-]*)+", "", lines[0][word.end() + whole.end():]).strip()
        if not summary:
            summary = next((line.strip() for line in lines[1:] if line.strip() and not RULING_LINE.fullmatch(line)), "")
        found.append((whole[1].upper(), summary))
    return found


def ledger(state, posts):
    """{id: finding} for every defect raised since the last accepted candidate, in the order raised. A finding holds
    its owners, text, the post that raised it, whether it is open, the reviews in a row that kept it
    open right after its worker disputed it (streak), each owner's last answer and the verdict that last judged it."""
    members, found, latest = state["members"], {}, {}
    for post in posts:
        if post["seq"] <= state.get("accepted_seq", 0):
            continue
        if post.get("kind") == "ready":
            worker = successor(post.get("subject", post["agent"]), members)
            latest.pop(worker, None)
            owed = {name: f for name, f in found.items() if f["open"] and worker in f["owners"]}
            answers = answers_of(post, owed.keys())
            for name, finding in owed.items():  # an open id the report leaves out, or answers with no evidence, is unanswered
                finding["answers"][worker] = (*answers.get(name, ("missing", "")), post["seq"])
            continue
        # Only what the post itself records makes it a verifier's verdict or ruling: its author's role may have changed
        # since, and a later change neither erases a defect nor turns a worker's word into a ruling. A verdict action's
        # post is read by its fields alone; an older one by its text.
        fields = "outcome" in post
        # Legacy only: a post with `ask` and no `outcome` is no verdict, whatever else it holds or says.
        if not fields and ("ask" in post or ("rejects" not in post and not post.get("rules"))):
            continue
        word = OUTCOMES.get(post["outcome"]) if fields else (w := REPORT_WORD.match(post["text"])) and w[1]
        if word == "VERIFIED":  # a pass closes what it covers: the verifier saw every open id and passed
            for finding in found.values():
                # Owners are their successors' (as a NOT PASSED's are below), so the workers a pass covered are too.
                if not post.get("partial") or set(finding["owners"]) <= {successor(m, members) for m in post.get("members", [])}:
                    finding["open"] = False
                    finding["streak"] = 0
                    finding["answers"] = {}
            continue
        rulings = post.get("rulings", {}) if fields else rulings_in(post["text"])
        # A replaced worker's findings are its successor's: the defects are still in the work it took over.
        names = [successor(name, members) for name in rejected(post, members)] if word == "NOT PASSED" else []
        if not names and word == "NOT PASSED":
            continue  # a verdict on a candidate since replaced reviewed none of the standing work: it rules on nothing
        if not names:  # any other post of a verifier's can close an id, and nothing more
            for name, ruling in rulings.items():
                if name in found and ruling == "resolved":
                    found[name]["open"] = False
                    found[name]["streak"] = 0
                    found[name]["answers"] = {}
            continue
        raised = ({entry["id"]: entry["evidence"] for entry in post.get("raised", [])} if fields
                  else dict(tagged(post["text"])))
        # A second verdict on one candidate, such as test results added to a source review, is the same review.
        again = post.get("candidate") is not None and all(latest.get(name) == post["candidate"] for name in names)
        commits = {entry["id"]: entry["revision"] for entry in post.get("raised", []) if entry.get("revision")}
        causes = {entry["id"]: entry["cause"] for entry in post.get("raised", []) if entry.get("cause")}
        for name, finding in found.items():
            if not set(finding["owners"]) & set(names):
                # A verdict action's post closes an id it resolves, whoever owns it, as a verifier's other posts do.
                if fields and finding["open"] and rulings.get(name) == "resolved":
                    finding.update(open=False, streak=0, answers={})
                continue
            if not finding["open"] and name not in raised:  # raising a closed id again reopens it; a bare ruling does not
                continue
            finding["open"] = name in raised or rulings.get(name) != "resolved"
            if raised.get(name):  # the verifier's latest wording is what the worker answers, at the commit it names
                finding["text"] = raised[name]
                finding.pop("revision", None)
                if name in commits:
                    finding["revision"] = commits[name]
                if name in causes:  # a finding raised before 0.4.13 takes the first cause given
                    finding.setdefault("cause", causes[name])
            if not finding["open"]:
                finding["streak"] = 0
                finding["answers"] = {}
                continue
            # Silence is no ruling: a verdict that raises only something else leaves the id open and judges nothing
            # about it. A second verdict on one candidate is the same review, but the first of them to rule on an
            # answer is the ruling on it. Each owner answers for itself: one that fixed its part does not settle
            # another's dispute.
            unruled = [kind for owner, (kind, _, seq) in finding["answers"].items()
                       if owner in names and seq > finding["judged"].get(owner, 0)]
            if (name in raised or rulings.get(name) == "open") and (unruled or not again):
                if unruled:  # with no answer since the last ruling, a review judges nothing new: the streak stands
                    finding["streak"] = finding["streak"] + 1 if "disputed" in unruled else 0
                for owner in names:  # a verdict about one owner leaves another's answer still to be judged
                    if owner in finding["owners"]:
                        finding["judged"][owner] = post["seq"]
        for name in post.get("findings", []):
            found[name] = {"id": name, "owners": names, "text": raised.get(name, ""), "seq": post["seq"], "open": True,
                           "streak": 0, "judged": dict.fromkeys(names, post["seq"]), "answers": {},
                           "by": post["agent"], **({"revision": commits[name]} if name in commits else {}),
                           **({"cause": causes[name]} if name in causes else {})}
        for name in names:
            latest[name] = post.get("candidate")
    # A member retired with no successor takes its findings with it: nobody is left to answer them.
    return {name: f for name, f in found.items() if any(not members.get(owner, {}).get("killed") for owner in f["owners"])}


def disputes(found):
    """The open findings a worker disputed and a verifier kept open, DISPUTE_PAUSE reviews in a row. A worker that has
    answered since, by fixing it or disputing it anew, has moved on: the next review says where that stands."""
    return [finding for finding in found.values() if finding["open"] and finding["streak"] >= DISPUTE_PAUSE and disputers(finding)]


def disputers(finding):
    """The owners whose dispute of FINDING a verdict has judged and kept open."""
    return [owner for owner, (kind, _, seq) in finding["answers"].items()
            if kind == "disputed" and seq < finding["judged"].get(owner, 0)]


ROUTES_MAX_BYTES = 1_000_000


def journal_view(posts):
    """What the pane cannot read off a board past its read limit: each member's last report and every route, over the
    whole journal, and the post they are counted through, so the pane joins them only to the tail that ends there."""
    reported = {}
    for post in posts:
        if post.get("subject", post["agent"]) != post["agent"]:  # a post about another member is no report of its writer's
            continue
        # fields first (outcome, then kind), as noteReport in hooks/roster.ts; a plain post with `ask` is no report.
        # Legacy: a post written before 0.4.12 has no `ask` field, so its first word is all there is to read.
        word = OUTCOMES.get(post.get("outcome")) or KIND_WORDS.get(post.get("kind"))
        if not word and "ask" not in post and "outcome" not in post and "kind" not in post:
            word = (w := REPORT_WORD.match(post["text"])) and w[1]
        if word and word != "BRIEF":  # each member's last report, for a closed run's roster
            reported[post["agent"]] = {"seq": post["seq"], "word": word, "partial": bool(post.get("partial")),
                                       "members": post.get("members", [])}
    routes = edges(posts)
    # The pane reads at most 4 MiB of a command's output, and a report cut short is no report: its attention items
    # would go with it. A route map past this is left out, and the pane counts routes off the tail it read.
    if len(json.dumps(routes)) > ROUTES_MAX_BYTES:
        return {"reported": reported}
    return {"reported": reported, "edges": routes, "through": posts[-1]["seq"] if posts else 0}


def edges(posts):
    """How often each member addressed each other over the whole journal, keyed as the pane's graph keys them
    (hooks/graph.ts edgesOf): `from>to`, `from>to>all` for one reached through @all alone, `from>@all`, `from>@none`.
    Read as the board routes a post (mentions): a cited author ("per @bob #5") is no mention."""
    counts = Counter()
    for post in posts:
        to = post.get("to", [])
        named = mentions(post["text"]) if "@" in post["text"] else set()  # read once per post
        broadcast = "all" in named
        if broadcast:
            counts[post["agent"] + ">@all"] += 1
        elif not to:
            counts[post["agent"] + ">@none"] += 1
        for name in to:
            counts["%s>%s%s" % (post["agent"], name, ">all" if broadcast and name.lower() not in named else "")] += 1
    return dict(counts)


def show(post):
    head = "#%d %s @%s -> %s" % (post["seq"], post["time"][11:19], post["agent"], " ".join("@" + t for t in post["to"]) or "-")
    return head + "\n" + "\n".join("  " + line for line in body_lines(post["text"])) + "\n"


def report_label(seq: "int | None") -> str:
    """How a gap (open_gaps) names the member's last report: its number, or that it made none."""
    return "report #%d" % seq if seq else "no report"


def gaps_text(gaps: list) -> str:
    """The coordinator's post when the run's policy would close it while GAPS (open_gaps) are open."""
    return ("@coordinator The run did not close by its policy: %s stopped at the context ceiling with scope not covered. "
            "Give the rest to a fresh member (%s), or end the run without it: close --partial=REASON" % (
                " and ".join("@%s (%s)" % (name, report_label(seq)) for name, seq in gaps),
                "; ".join("replace %s <new>" % name for name, _ in gaps)))
