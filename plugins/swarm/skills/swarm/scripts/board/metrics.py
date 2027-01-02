"""What a run cost and how it went, read off its log and roster: the summary's tables and `stats`."""
import itertools
import json
import math
import os
import re
import sys
import typing
from collections import Counter

from .budget import (
    BEFORE, CACHE_TTL_SECONDS, COLD_BAND, COLD_BANDS, COLD_READ_SHARE, COLD_WRITE_SHARE, LANDED, apart_tokens,
    budget_envelope, budget_usage, keys_by_name, read_whole, usage_keys,
)
from .candidate import LIVE_CHECK
from .journal import COORDINATOR, EVENTS_FILE, LEAD, RUN_NAME, SWARM_DIR, VERIFICATION_FILE, events_of, is_post, load_state, stamp_of
from .lease import led_by_agent
from .posts import CAUSES, keeps_pass, pass_coverage
from .roster import assigned, detached, kind_of, open_leftovers, own_report, policy_of


def conversation_of(state: dict) -> str:
    """The name the user's conversation is charged under: the leader beside a coordinator's agent, else the coordinator."""
    return LEAD if led_by_agent(state) else COORDINATOR


STARTING, DURING = "starting", "during"
PHASE_WORDS = {BEFORE: "before the run", STARTING: "starting it", DURING: "during it", LANDED: "after it landed"}


def conversation_phases(log: list, actor: str, landed: bool) -> "dict[str, int]":
    """{phase: tokens} of the user's conversation ACTOR, off its steps in LOG: `before` the run was bound, `starting` it
    (the rest of that turn), `during` it, and once its last candidate `landed`. A step the board counted apart says its
    phase. A log written before the board did so is read by the marks it has: the first turn's end holds what that turn
    spent before the run, and a step past the last `accept` or `commit` of a run whose candidate landed came after it."""
    phases = dict.fromkeys(PHASE_WORDS, 0)
    # A run that spent nothing before it was bound has no such step: its `host` line, newer than the marks, says the same.
    marked = any(entry.get("apart") == BEFORE or entry["kind"] == "host" for entry in log)
    landing = max((at for at, entry in enumerate(log) if landed and entry["kind"] == "command"
                   and entry.get("tool") == "verify" and entry.get("command") in ("accept", "commit")), default=len(log))
    phase = STARTING
    for at, entry in enumerate(log):
        if entry["kind"] == "coordinator-turn" and entry.get("actor", actor) == actor:
            phase = DURING  # the turn that made the run is over
        if entry["kind"] != "step" or entry.get("actor") != actor or type(entry.get("charged")) is not int:
            continue
        spent_in = LANDED if at > landing else phase
        if phase == STARTING and entry.get("end") and not marked:
            spent_in = BEFORE
        phases[entry.get("apart") or spent_in] += entry["charged"]
    return phases


def conversation_line(state: dict, log: list, landed: bool) -> str:
    """The closeout's line on when the user's conversation spent its tokens, or '' when it spent none."""
    actor = conversation_of(state)
    phases = conversation_phases(log, actor, landed)
    parts = [f"{count:,} {PHASE_WORDS[phase]}" for phase, count in phases.items() if count]
    outside = sum(apart_tokens(state, phase, actor) for phase in (BEFORE, LANDED))
    if not parts:
        return ""
    return "- The user's conversation (@%s) spent %s%s." % (
        actor, ", ".join(parts), f"; {outside:,} of it outside the budget" if outside else "")


def advisor_share(state: dict, log: list) -> str:
    """The closeout's line on what the advisor's answers took of the run, or '' when it was charged for none."""
    usage = state.get("usage", {})
    paid = sum(n for took in usage.get("charged", {}).values() for n in [took.get("advisor")] if type(n) is int)
    total = budget_usage(state)[1]
    if not paid or not total:
        return ""
    answered = sum(1 for entry in log if entry["kind"] == "advisor" and not entry.get("error") and not entry.get("unanswered"))
    return "- The advisor: %s of %s tokens (%d%%), for %d answered call(s)." % (
        f"{paid:,}", f"{total:,}", round(100 * paid / total), answered)


def closeout(state, posts, log, landed):
    """The summary's `Run closeout` section: what the run left behind and where its tokens went, and a line for each
    member whose last report left something out, each only when the run holds its evidence. Read from the posts, the
    roster and the log as recorded, so an accepted candidate or a resumed run erases none of it."""
    members, lines = state["members"], []

    def one_line(text):
        return " ".join(str(text).split())
    survived = ["%s (@%s): reported fixed, kept open by @%s in #%d" % (name, owner, post["agent"], post["seq"])
                for post in posts if isinstance(post.get("survived"), list)
                for name, owner in (pair for pair in post["survived"] if isinstance(pair, list) and len(pair) == 2)]
    if survived:
        lines.append("- What survived a fix: %s." % "; ".join(survived))
    partial = state.get("partial") if isinstance(state.get("partial"), dict) else {}
    pause = next((post for post in reversed(posts) if post.get("paused_run")), None)
    unstarted = [name for name, member in members.items() if name != COORDINATOR and member.get("killed")
                 and not member.get("replaced_by") and not member.get("id") and not any(p["agent"] == name for p in posts)]
    if partial.get("gaps"):
        lines.append("- Closed with work left undone (%s): %s stopped at the context ceiling with scope not covered." % (
            one_line(partial.get("reason", "")), " and ".join(
                "@%s (report #%s)" % (name, seq) if seq else "@%s (no report)" % name for name, seq in partial["gaps"])))
    elif pause:
        lines.append("- The board paused the run at #%d: %s." % (pause["seq"], one_line(pause["paused_run"])))
    elif unstarted:
        lines.append("- Retired before starting: %s." % ", ".join("@" + name for name in unstarted))
    # Seen live: an audit closed on two reports that each named five areas as not reached, and its summary held them
    # only as a cut-off argument in the Timeline. A member a successor replaced is spoken for by that one's report.
    for name, member in members.items():
        report = None if name == COORDINATOR or member.get("replaced_by") else own_report(name, assigned(member, posts))
        left = report.get("uncovered") if report else None
        if report and isinstance(left, list) and left:
            held = member.get("leftover") if isinstance(member.get("leftover"), dict) else {}
            fates = held["items"] if held.get("seq") == report["seq"] else []
            still = {number for number, _ in open_leftovers(name, members, posts)}

            def fate(number):
                if number > len(fates) or number in still:
                    return " (never settled)" if fates else ""
                return " (given to @%s)" % fates[number - 1]["to"] if fates[number - 1]["status"] == "assigned" else (
                    " (accepted uncovered: %s)" % one_line(fates[number - 1]["why"]))
            lines.append("- Not covered by @%s (report #%d): %s." % (
                name, report["seq"], "; ".join(one_line(one) + fate(number) for number, one in enumerate(left, 1))))
    for candidate in dict.fromkeys(post.get("candidate") for post in posts if post.get("outcome") == "pass"):
        by = next(post["agent"] for post in reversed(posts) if post.get("outcome") == "pass" and post.get("candidate") == candidate)
        said = pass_coverage(posts, candidate)
        if said["unread"]:
            lines.append("- Candidate %s passed with partial coverage: @%s did not read %s." % (candidate, by, "; ".join(map(one_line, said["unread"]))))
        if said["unguarded"]:
            lines.append("- Candidate %s passed with fixes @%s did not confirm a test guards: %s." % (candidate, by, "; ".join(map(one_line, said["unguarded"]))))
    for post in filter(keeps_pass, posts):
        kept = post["carried"]
        lines.append("- Candidate %s kept @%s's pass of candidate %s (#%s): only documents changed after it, and nobody reviewed them: %s." % (
            post.get("candidate"), str(kept.get("by")).lstrip("@"), kept.get("candidate"), kept.get("post"),
            ", ".join(map(one_line, kept.get("paths") or [])) or "none named"))
    tokens = state.get("usage", {}).get("tokens", {})
    keys = {name: ks for name, ks in keys_by_name(members).items() if name in (COORDINATOR, LEAD) or members[name].get("id")}
    by_name = {name: sum(tokens[key] for key in held) for name, ks in keys.items()
               if (held := [key for key in ks if type(tokens.get(key)) is int])}
    total = sum(count for count in tokens.values() if type(count) is int)
    if by_name and total:
        top = max(by_name, key=by_name.get)
        line = "- Where the budget went: @%s, %s of %s tokens (%d%%)" % (
            top, f"{by_name[top]:,}", f"{total:,}", round(100 * by_name[top] / total))
        charged = state["usage"].get("charged", {})
        parts = [charged[key] for key in keys[top] if key in charged]
        wakes = {}
        for part in parts if all(isinstance(part, dict) for part in parts) else ():
            for wake, n in part.items():
                wakes[wake] = wakes.get(wake, 0) + n if type(n) is int and type(wakes.get(wake, 0)) is int else None
        # Only a member counted this way from its first report: a partial record would name the wrong share.
        # Nor the user's conversation: all its wakes are the user's, and its own line below says when it spent them.
        if (top != conversation_of(state) and parts and wakes and all(type(n) is int for n in wakes.values())
                and sum(wakes.values()) == by_name[top]):
            wake = max(wakes, key=wakes.get)
            # The largest share, which is not always most of it: seen 2026-12-30, "most" stood for 27 percent.
            line += ", %d%% of that on `%s` wakes (%s)" % (round(100 * wakes[wake] / by_name[top]), wake_label(top, wake), f"{wakes[wake]:,}")
        lines.append(line + ".")
    lines += [line for line in (conversation_line(state, log, landed), advisor_share(state, log)) if line]
    return ["## Run closeout", "", *lines, ""] if lines else []


# A context only grows from one step to the next until it is compacted. The one other thing that lowers its count is a
# switch to a model whose tokenizer counts the same text shorter, by about 30% at most between today's: a fall past a
# third is a compaction.
COMPACTED_FALL = 1 / 3


def held_falls(log: list, actor: str) -> "dict[int, tuple[int, int]]":
    """{place in LOG: (held before, held after)} where ACTOR's context fell as only a compaction lowers it and no compaction is
    logged between the two steps: one the host never raised its event for, or in a log older than the `host` line. A run
    bound anew goes on in another conversation, whose size says nothing of the one before."""
    falls, before = {}, None
    for at, entry in enumerate(log):
        if (entry["kind"] == "compaction" and entry.get("stage") in COMPACTED) or (
                entry["kind"] == "command" and entry.get("command") == "bind"):
            before = None
        elif (entry["kind"] == "step" and entry.get("actor") == actor and entry.get("wake") != "advisor"
              and entry.get("apart") != BEFORE and type(entry.get("held")) is int):
            held = entry["held"]
            if before is not None and held < before * (1 - COMPACTED_FALL):
                falls[at] = (before, held)
            before = held
    return falls


COMPACTED = ("done", "host")  # the stages of a compaction that stood: Swarm's own, and one the user or the host ran


def compaction_lines(log, cell, actor=COORDINATOR):
    """The summary's `Compaction` section off the debug log: the peak contexts, each decision of Swarm's, and each
    compaction of the user's conversation (ACTOR) that was logged or shows in its size. Nothing when there is neither."""
    marks = [entry for entry in log if entry["kind"] == "compaction"]
    falls = held_falls(log, actor)
    if not marks and not falls:
        return []
    lines = ["## Compaction", ""]
    for name, words in dict([(COORDINATOR, "Peak coordinator context"), (actor, "Peak context of the user's conversation")]
                            if actor != COORDINATOR else [(COORDINATOR, "Peak coordinator context")]).items():
        held = [entry["held"] for entry in log if type(entry.get("held")) is int
                and ((entry["kind"] == "compaction" and name == actor)
                     or (entry["kind"] == "step" and entry.get("actor") == name))]
        if held:
            lines += ["%s: %s tokens." % (words, f"{max(held):,}"), ""]
    for at, entry in enumerate(log):
        if at in falls:
            lines.append("- %s seen in its size: %s tokens between two steps" % (
                entry["time"][11:19], " to ".join(f"{held:,}" for held in falls[at])))
        if entry["kind"] != "compaction":
            continue
        size = [f"{entry[key]:,}" for key in ("before", "after") if type(entry.get(key)) is int]
        lines.append("- %s %s%s%s%s" % (entry["time"][11:19], cell(entry.get("stage") or "?"),
                                        ": " + cell(entry["why"]) if entry.get("why") else "",
                                        " (route: %s)" % cell(entry["route"]) if entry.get("route") else "",
                                        " (%s, %s tokens)" % (cell(entry.get("trigger")), " to ".join(size)) if size else ""))
    done, host, failed = (sum(1 for entry in marks if entry.get("stage") == stage) for stage in ("done", "host", "failed"))
    host += len(falls)
    seen = ("The user's conversation was compacted %d time(s): %d by Swarm, %d by the user or the host" % (done + host, done, host)
            if done + host else "No compaction of the user's conversation was seen")
    return [*lines, "", "%s; %d attempt(s) of Swarm's failed." % (seen, failed), ""]


# What the host may do with the calls of a step a message lands in, which no hook sees: the wake that did it is the record.
BUSY_WAKE = "a wake reached it in the middle of a turn: the host may not run the calls of the step it lands in"


def refusal_lines(log, cell):
    """The summary's `Refusals` section: what the guards and the host turned away, by member, tool (the board tool's
    with its action) and why, and the wakes sent into a running turn, whose step's calls the host may drop."""
    counts = Counter((str(entry.get("member", "")), " ".join(str(entry[key]) for key in ("tool", "action") if entry.get(key)),
                      str(entry.get("why", entry.get("reason", ""))))
                     for entry in log if entry["kind"] == "refused")
    counts.update((str(entry.get("member", "")), "wake", BUSY_WAKE) for entry in log if entry["kind"] == "wake" and entry.get("busy") is True)
    if not counts:
        return []
    return ["## Refusals", "", "| Member | Tool | Count | Reason |", "| --- | --- | --- | --- |", *(
        "| %s |" % " | ".join(cell(v) for v in ("@" + member if member else "", tool, count, why))
        for (member, tool, why), count in counts.most_common()), ""]


# What the hooks and `account` did about a member or a coordinator that went round in a circle, as their `loop-guard`
# events name it (`guard`, and its `stage` when it has two), and how `stats` says it.
LOOP_GUARDS = {
    "same-result": "same call refused",
    "same-refusal": "turns ended on a refusal repeated",
    "nothing-shown ask": "members asked where they stand",
    "nothing-shown held": "members held",
    "idle-turns": "runs paused on empty coordinating turns",
}


def loop_guards(log: list) -> "dict[str, int]":
    """How often each of LOOP_GUARDS stopped something in LOG."""
    counts = Counter(" ".join(filter(None, (str(entry.get("guard", "")), str(entry.get("stage", "")))))
                     for entry in log if entry["kind"] == "loop-guard")
    return {key: counts[key] for key in LOOP_GUARDS}


# Why an advisor call was charged nothing of its own. `own`: the advisor answered on a model its member ran on itself,
# and the host keys usage by model id, so the two share one entry, which only hooks that saw every step of the member
# can take apart: these did not (a reload, a restart, a step cut off).
# `host`: the host reported no per-agent usage at all. `advisor` and `member`: one side's model id was unknown, so no
# entry could be read for it.
ADVISOR_OWN, ADVISOR_HOST, ADVISOR_MODEL, ADVISOR_MEMBER = "own", "host", "advisor", "member"
ADVISOR_REASONS = {
    "same model as the member": ADVISOR_OWN,
    "host reported none": ADVISOR_HOST,
    "advisor model unknown": ADVISOR_MODEL,
    "member model unknown": ADVISOR_MEMBER,
}
# What the Advisor row's Charged cell says when the run bears nothing for the calls: the reason of its first one, since
# the row holds one cell and the notes below name every reason a call of that member's had.
ADVISOR_CELLS = {
    ADVISOR_OWN: "counted in its own model's total",
    ADVISOR_HOST: "charge not reported by the host",
    ADVISOR_MODEL: "advisor model unknown",
    ADVISOR_MEMBER: "the member's own model unknown",
}


# Why a call got no answer in its response, by the word the hooks log: no advisor ran for it and nothing was charged, so
# it is no failure of the host's.
ADVISOR_UNANSWERED = {
    "tool": "were made in the same response as another tool: the response ended for that tool, so no advisor ran and "
            "nothing was charged. A call made alone in its response is answered",
    "paused": "were still open when the host paused the response, and nothing was charged for them there",
    "ended": "got no answer before their response ended, and nothing was charged for them",
}
# What the hooks wrote for each of these before they told them apart (up to 0.8.0): a constant of theirs, not a host error.
ADVISOR_OLD_ERROR = "the response ended before the advisor answered"


def advisor_unanswered(entry: dict) -> "str | None":
    """Why the call ENTRY logs got no answer, a key of ADVISOR_UNANSWERED, or None for one answered or failed."""
    why = "ended" if entry.get("error") == ADVISOR_OLD_ERROR else entry.get("unanswered")
    return why if isinstance(why, str) and why in ADVISOR_UNANSWERED else None


def advisor_gap(entry):
    """Why an advisor CALL carries no charge of its own, by the reason the hooks wrote on it: one of ADVISOR_OWN,
    ADVISOR_HOST, ADVISOR_MODEL or ADVISOR_MEMBER, or None for a call that failed or a record that states none."""
    reason = entry.get("reason")
    return None if entry.get("error") or advisor_unanswered(entry) or not isinstance(reason, str) else ADVISOR_REASONS.get(reason)


def advisor_total(entries, *fields):
    """The advisor's counts as its step records hold them, each field summed over the entries that carry it."""
    return sum(entry[field] for entry in entries for field in fields if type(entry.get(field)) is int)


def advisor_note(gap, name, count, models):
    """One reason, in words a user can act on: what the run did not charge, why, and what makes a later call charged."""
    if gap == ADVISOR_OWN:
        return ("- %d call(s) by @%s carry no charge of their own: the advisor answered on %s, the model @%s itself ran on, "
                "and the host keeps both in that model's one usage entry, so the advisor's tokens cannot be billed apart. "
                "Point the advisor at another model (the advisorModel setting) and its calls are charged."
                % (count, name, models or "the member's own model", name))
    if gap == ADVISOR_HOST:
        return ("- %d call(s) by @%s carry no usage: the host reported none for them, so no figure of them can be read. "
                "A host from Claude Code 2.1.334 on reports per-agent usage." % (count, name))
    if gap == ADVISOR_MODEL:
        return ("- %d call(s) by @%s carry no charge of their own: no advisor model was known for them, so the host's "
                "usage could be read for none of the models it holds. Name it with the advisorModel setting and later "
                "calls are charged." % (count, name))
    return ("- %d call(s) by @%s carry no charge of their own: the model @%s itself ran on was reported for none of "
            "their turns, so the advisor's tokens could not be told apart from the member's own. A call whose turn "
            "names its model is charged." % (count, name, name))


def advisor_notes(name, calls, gaps):
    """What an Advisor row's empty charge means, for @NAME, in the words a user can act on, one note a reason. Nothing
    for a call the run was charged for or one whose record states nothing about a charge."""
    notes, seen = [], {}
    for gap, entry in zip(gaps, calls):
        if gap is None:
            continue
        seen.setdefault(gap, []).append(entry)
    for gap, entries in seen.items():
        models = ", ".join(sorted({str(entry["model"]) for entry in entries if entry.get("model")}))
        notes.append(advisor_note(gap, name, len(entries), models))
    return notes


def models_ran(keys, ran):
    """How many reports each member's own models opened, off the roster's `usage.models`, summed over a member that
    restarted on a new address."""
    by_model = {}
    for name, addresses in keys.items():
        counts = by_model.setdefault(name, {})
        for key in addresses:
            found = ran.get(key)
            for model, count in (found.items() if isinstance(found, dict) else ()):
                counts[model] = counts.get(model, 0) + count
    return by_model


def advisor_lines(log, members, cell):
    """The summary's `Advisor` section: the calls, the seconds they took, and the charge the run bears for them — or,
    where it bears none, why not."""
    consulted = [entry for entry in log if entry["kind"] == "advisor"]
    # The advisor's charges by member name, off the log: a member that restarted on a new address keeps them.
    paid = [entry for entry in log if entry["kind"] == "step" and entry.get("wake") == "advisor"]
    if not consulted and not paid:
        return []
    lines = ["## Advisor", "", "| Member | Calls | Seconds | Failed | Not answered | Model | Input | Output | Charged |",
             "| --- " * 9 + "|"]
    notes = []
    for name in (*members, LEAD):
        calls = [entry for entry in consulted if entry.get("member") == name]
        mine = [entry for entry in paid if entry.get("actor") == name]
        if not calls and not mine:
            continue
        gaps = [advisor_gap(entry) for entry in calls]
        charged = advisor_total(mine, "charged")
        counts = ("", "") if not mine else (
            f"{advisor_total(mine, 'input', 'cache_write', 'cache_read'):,}", f"{advisor_total(mine, 'output'):,}")
        first = next((gap for gap in gaps if gap is not None), None)
        lines.append("| %s |" % " | ".join(cell(v) for v in (
            "@" + name, len(calls), round(sum(entry["seconds"] for entry in calls
                                              if type(entry.get("seconds")) in (int, float) and math.isfinite(entry["seconds"]))),
            sum(1 for entry in calls if entry.get("error") and not advisor_unanswered(entry)),
            sum(1 for entry in calls if advisor_unanswered(entry)),
            ", ".join(sorted({str(entry["model"]) for entry in calls if entry.get("model")})),
            *counts,
            f"{charged:,}" if charged else ADVISOR_CELLS.get(first, "no charge of their own"))))
        notes += advisor_notes(name, calls, gaps)
        notes += ["- %d call(s) by @%s %s." % (count, name, ADVISOR_UNANSWERED[why])
                  for why, count in Counter(filter(None, map(advisor_unanswered, calls))).items()]
    return lines + ["", *notes, ""] if notes else lines + [""]


def modeless_charges(log):
    """The charges no report named a model for, by member, and the tokens they billed. The board writes a charge
    without a model when the report named none, which is what a turn's end does: it bills the rest of the turn that no
    step reported, and hands no model along with it."""
    modeless, tokens = {}, {}
    for entry in log:
        if entry["kind"] != "step" or entry.get("model"):
            continue
        name = str(entry.get("actor", ""))
        modeless[name] = modeless.get(name, 0) + 1
        tokens[name] = tokens.get(name, 0) + (entry["charged"] if type(entry.get("charged")) is int else 0)
    return modeless, tokens


def model_rows(members, by_model, modeless, cell):
    """The `Models` table's rows: each member's models, and its charges the log named none for."""
    rows = []
    for name in (*members, LEAD):
        for model, count in by_model.get(name, {}).items():
            rows.append("| %s |" % " | ".join(cell(v) for v in ("@" + name, model, count)))
        if name in modeless:
            rows.append("| %s |" % " | ".join(cell(v) for v in ("@" + name, "(no model reported)", modeless[name])))
    return rows


def modeless_note(name, count, tokens):
    """What a member's model-less charges are, under the table."""
    return ("@%s: %d charge(s) with no model id, %s tokens in all. The board writes a charge without a model when the "
            "report named none, which is what a turn's end does: it bills the rest of the turn no step reported. Those "
            "tokens are in Usage, counted once; the counts above leave them out."
            % (name, count, f"{tokens:,}"))


def model_lines(log, members, keys, ran, cell):
    """The summary's `Models` section: which model answered, in how many reports, and the charges that named none."""
    by_model = models_ran(keys, ran)
    modeless, tokens = modeless_charges(log)
    if not any(by_model.values()) and not modeless:
        return []
    lines = ["## Models", "", "Which model answered, by the id the API reported, and in how many reports.", "",
             "| Member | Model | Reports |", "| --- | --- | --- |"]
    lines += model_rows(members, by_model, modeless, cell)
    lines.append("")
    for name in (*members, LEAD):
        if name in modeless:
            lines.append(modeless_note(name, modeless[name], tokens.get(name, 0)))
    if modeless:
        lines.append("")
    return lines


TURN_OUTCOMES = ("decided", "relayed", "noop")  # a `coordinator-turn` event's, as the hooks decide it from its tool calls
# Board calls that only read the run: a turn's `work_sets` leave them out.
TURN_READS = frozenset("board " + action for action in (
    "read", "show", "status", "attention", "plan", "tail", "wake", "locate", "restore", "agent-run", "stats", "ledger", "goals-read"))
WORK_SETS_SHOWN = 12  # the work sets `stats` prints, of the most turns; --json lists them all


def median_of(values):
    """The median of VALUES, or None when it is empty; halves divide evenly to an int and otherwise stay exact."""
    ordered = sorted(values)
    if not ordered:
        return None
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    total = ordered[mid - 1] + ordered[mid]
    return total // 2 if total % 2 == 0 else total / 2


def listed_sets(sets):
    """SETS, {calls: {turns, tokens}}, as the list `stats` reports: the set of most turns first."""
    return [{"calls": list(calls), **got}
            for calls, got in sorted(sets.items(), key=lambda item: (-item[1]["turns"], -item[1]["tokens"], item[0]))]


TIMELINE_CHARS = 300


def timeline_value(key: str, value: object) -> str:
    """VALUE of an event's KEY as the summary's Timeline shows it. Whole, save the words kept of a report (`kept`), cut
    at TIMELINE_CHARS with their length: seen 2026-12-30, fifteen reports a coordinator handed back were a third of a
    timeline, 2,000 characters each. Nothing else is cut: a cut once hid a run's fourth check (`logged_args`)."""
    text = str(value) if isinstance(value, (str, int, float)) else json.dumps(value)
    if key != "kept" or len(text) <= TIMELINE_CHARS:
        return text
    return "%s… (%s characters, whole in %s)" % (text[:TIMELINE_CHARS], f"{len(text):,}", EVENTS_FILE)


def wake_label(name: str, wake: str) -> str:
    """What started NAME's turns charged under WAKE, as a table says it. The hooks name every wake they send the
    coordinator by its trigger, so a bare `wake` there is a turn whose trigger was not recorded, and no kind of wake."""
    return "(no trigger recorded)" if name == COORDINATOR and wake == "wake" else wake


def until_close(log: "list[dict]") -> "typing.Iterator[dict]":
    """The entries of LOG up to the run's close: what the user's conversation did afterwards is none of the run's."""
    return itertools.takewhile(lambda entry: entry["kind"] != "transition" or entry.get("what") != "closed", log)


def noop_turns(log: list, conversation: str, led: "dict[str, object]") -> "dict[tuple[str, str], list[int]]":
    """{(name, wake): [turns, tokens]} of the coordinating turns that decided and relayed nothing, up to the run's close.
    A turn logged before its event named the `actor` is the CONVERSATION's when only its usage (LED) has such a wake."""
    found: "dict[tuple[str, str], list[int]]" = {}
    for entry in until_close(log):
        if entry["kind"] != "coordinator-turn" or entry.get("outcome") != "noop":
            continue
        wake = str(entry.get("wake") or "unknown")
        row = found.setdefault((entry.get("actor") or (conversation if wake in led else COORDINATOR), wake), [0, 0])
        row[0] += 1
        row[1] += entry["charged"] if type(entry.get("charged")) is int else 0
    return found


def turn_outcomes(log):
    """What the coordinator's turns did, in all and by the wake that started each: their `coordinator-turn` events, up to
    the run's close.

    Each turn's `charged` tokens and its `actions` (the calls that ran) are grouped into exact `action_sets` and into
    `work_sets` with the board reads left out. A turn without `actions` is grouped under the empty
    set, so the turns and tokens of either grouping sum to the run's.
    """
    turns = {**dict.fromkeys(TURN_OUTCOMES, 0), "turns": 0, "tokens": 0, "tokens_per_turn": None, "by_wake": {},
             "action_sets": {}, "work_sets": {}}
    tokens = []
    by_wake_tokens = {}
    for entry in until_close(log):
        if entry["kind"] != "coordinator-turn" or entry.get("outcome") not in TURN_OUTCOMES:
            continue
        outcome = entry["outcome"]
        charged = entry.get("charged") if type(entry.get("charged")) is int else 0
        turns[outcome] += 1
        turns["turns"] += 1
        turns["tokens"] += charged
        tokens.append(charged)
        wake_name = str(entry.get("wake") or "unknown")
        wake = turns["by_wake"].setdefault(wake_name, {**dict.fromkeys(TURN_OUTCOMES, 0), "turns": 0, "tokens": 0,
                                                       "tokens_per_turn": None})
        wake[outcome] += 1
        wake["turns"] += 1
        wake["tokens"] += charged
        by_wake_tokens.setdefault(wake_name, []).append(charged)
        raw = entry.get("actions")
        calls = tuple(sorted(raw)) if isinstance(raw, dict) else ()
        work = tuple(call for call in calls if call not in TURN_READS)
        for field, key in (("action_sets", calls), ("work_sets", work)):
            got = turns[field].setdefault(key, {"turns": 0, "tokens": 0})
            got["turns"] += 1
            got["tokens"] += charged
    turns["tokens_per_turn"] = median_of(tokens)
    for wake_name, wake in turns["by_wake"].items():
        wake["tokens_per_turn"] = median_of(by_wake_tokens[wake_name])
    for field in ("action_sets", "work_sets"):
        turns[field] = listed_sets(turns[field])
    return turns


def first_step_context(members, log):
    """Each member's held context at its first step, grouped by kind: count, median, min and max."""
    by_kind = {}
    for name, ev, gap, first in member_steps(members, log):
        if not first or type(ev.get("held")) is not int:
            continue
        kind = COORDINATOR if name == COORDINATOR else kind_of(members[name])
        by_kind.setdefault(kind, []).append(ev["held"])
    return [{"kind": kind, "members": len(values), "median": median_of(values), "min": min(values), "max": max(values)}
            for kind, values in sorted(by_kind.items())]


def compaction_floors(log: list, conversation: str) -> "list[int]":
    """What the user's CONVERSATION, the one a logged compaction is of, held at its first step after each, in log order:
    the floor the hooks keep. The
    `floor` they log with a decision is not read: it stands there again at every later decision, moves down with a
    smaller context, and is never logged for a run's last compaction. A compaction no step followed has no floor."""
    floors, compacted = [], False
    for entry in log:
        if entry["kind"] == "compaction" and entry.get("stage") in COMPACTED:
            compacted = True
        elif compacted and entry["kind"] == "step" and entry.get("actor") == conversation and entry.get("wake") != "advisor" \
                and not entry.get("end") and type(entry.get("held")) is int:
            floors.append(entry["held"])
            compacted = False
    return floors


def budget_commands(log):
    """How many `limit` commands named the run's budget or its envelope, clearing one included. As asked: a command is
    logged before the board judges it, so one it refused counts too."""
    named = ("budget=", "budget_envelope=")
    return sum(1 for entry in log if entry["kind"] == "command" and entry.get("command") == "limit"
               and any(isinstance(arg, str) and arg.startswith(named) for arg in entry.get("args") or ()))


def finding_causes(posts):
    """{cause: count} over the findings fail verdicts raised, each counted once, by the verdict that gave it its id;
    one with no cause is "unknown"."""
    counts = Counter()
    for post in posts:
        # a detached check's or gate's failure is counted apart
        if "check" not in post and "gate" not in post and post.get("outcome") == "fail":
            causes = {entry.get("id"): entry.get("cause") for entry in post.get("raised") or [] if isinstance(entry, dict)}
            counts.update(causes.get(name) if causes.get(name) in CAUSES else "unknown" for name in post.get("findings") or [])
    return dict(counts)


def gate_failures(posts):
    """{cause: count} over the findings gate failure posts raised."""
    counts = Counter()
    for post in posts:
        if "gate" in post and post.get("outcome") == "fail":
            causes = {entry.get("id"): entry.get("cause") for entry in post.get("raised") or [] if isinstance(entry, dict)}
            counts.update(causes.get(name) if causes.get(name) in CAUSES else "unknown" for name in post.get("findings") or [])
    return dict(counts)


def ready_waits(posts):
    """For each verdict (a post with `outcome`), the seconds since the last READY before it, in board order."""
    waits, ready = [], None
    for post in posts:
        stamp = stamp_of(post.get("time"))
        if post.get("kind") == "ready":
            ready = stamp
        elif "outcome" in post and "check" not in post and "gate" not in post and ready is not None and stamp is not None:
            waits.append(round(stamp - ready))
    return waits


def check_failures(posts):
    """{route, or the check's state when it has none: count} over the board's posts of detached checks that failed."""
    return dict(Counter(post.get("route") or post["check"].get("state") for post in posts
                        if isinstance(post.get("check"), dict) and post["check"].get("state") != "green"))


def verifier_starts_saved(posts):
    """Candidates whose detached checks ended red and that no verifier's verdict answered: a start they spared."""
    red = {post["check"].get("candidate") for post in posts
           if isinstance(post.get("check"), dict) and post["check"].get("state") not in (None, "green")}
    judged = {post.get("candidate") for post in posts if "outcome" in post and "check" not in post}
    return len(red - judged - {None})


def check_costs(log: "list[dict]") -> "dict[str, object]":
    """What the run's checks took and how they ended, off LOG's events: `commands`, {command: its passes, their whole
    `seconds`, the `slowest`, failures, timeouts, how often it `recovered` (failed, then passed on the same files), and
    whether it wrote in the `output` folder}, and what each guardrail did, a count each."""
    commands, flaky = {}, set()
    for entry in log:
        if entry["kind"] == "flaky":
            flaky.add((entry.get("candidate"), entry.get("command")))
        if entry["kind"] != "check-result" or not isinstance(entry.get("command"), str):
            continue
        one = commands.setdefault(entry["command"], dict.fromkeys(
            ("passes", "seconds", "slowest", "failures", "timeouts", "recovered", "output"), 0))
        reason, took = entry.get("reason"), entry.get("seconds")
        one["output"] |= int(entry.get("output") is True)
        if reason is None:
            took = math.ceil(took) if isinstance(took, (int, float)) and math.isfinite(took) else 0
            one["passes"], one["seconds"], one["slowest"] = one["passes"] + 1, one["seconds"] + took, max(one["slowest"], took)
            one["recovered"] += int(entry.get("recovered") is True)
        else:
            one["timeouts" if reason == "timeout" else "failures"] += 1
    count = lambda kind: sum(1 for entry in log if entry["kind"] == kind)
    return {"commands": commands, "timeouts": sum(one["timeouts"] for one in commands.values()),
            "stopped": count("checks-stopped"), "skipped": sum(entry["skipped"] for entry in log if entry["kind"] == "checks-stopped"
                                                               and type(entry.get("skipped")) is int),
            "reordered": count("checks-order"), "late": count("checks-late"), "flaky": len(flaky)}


def candidate_table(path):
    """The run's verification.json as a record, or {} when it is missing, unreadable or no record at all."""
    try:
        with open(os.path.join(path, VERIFICATION_FILE), encoding="utf-8") as f:  # NOSONAR pythonsecurity:S8707: a fixed name in a run folder
            table = json.load(f)
    except (OSError, ValueError):
        return {}
    return table if isinstance(table, dict) else {}


def candidate_count(path):
    """How many candidates the run prepared: the one in verification.json and each it records as superseded, which
    `prepare` carries from one to the next. A standing candidate a plan kept is not counted twice."""
    table = candidate_table(path)
    earlier = table.get("superseded") if isinstance(table.get("superseded"), list) else []
    ids = {entry.get("candidate") for entry in earlier if isinstance(entry, dict)} | {table.get("candidate")}
    return sum(1 for name in ids if isinstance(name, str))


def accepted_units(state, path):
    """What a run spent its tokens to produce, for `tokens_per_accepted_milestone`: the milestones it planned and had
    accepted, or, for a run that planned none, its one landed candidate."""
    milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else []
    if milestones:
        return sum(1 for ms in milestones if isinstance(ms, dict) and ms.get("stage") == "accepted")
    landed = bool(state.get("accepted_seq")) or candidate_table(path).get("accepted") is True
    return 1 if landed else 0


def verifier_starts(members):
    """Agents started as a verifier: each verifier's current one, and each it restarted from that spent tokens
    (`spent_as`); a replaced verifier keeps its entry. An agent that started and spent nothing leaves no record."""
    return sum((1 if member.get("id") else 0) + len(member.get("spent_as") or [])
               for name, member in members.items() if name != COORDINATOR and kind_of(member) == "verifier")


def member_steps(members, log):
    """Each step of a member of MEMBERS in LOG order: its name, the step, the seconds since that member's previous
    step (None when the log does not date them) and whether it is the member's first. An advisor's answer is its own
    conversation rather than the member's, an `end=` report bills what earlier steps missed without being a step, and
    an address the roster does not hold is no member of it: all three are left out. A member's first step started its
    conversation and found no cache to lose, so it is no cold wake."""
    previous, steps = {}, []
    for ev in log:
        if ev.get("kind") != "step" or ev.get("wake") == "advisor" or ev.get("end"):
            continue
        name = ev.get("actor")
        if not isinstance(name, str) or name not in members:
            continue
        stamp = stamp_of(ev["time"]) if isinstance(ev.get("time"), str) else None
        last = previous.get(name)
        steps.append((name, ev, None if stamp is None or last is None else stamp - last, last is None))
        if stamp is not None:
            previous[name] = stamp
    return steps


def cold_step(ev, gap):
    """Whether EV had to read its whole context again at full input price instead of from the prompt cache.

    A step records which wake it was (`cold`, 1 or 0), decided by `account` from the member's own `last_step_at`
    (`cold_wake`) as it charges the step: the figure is the board's, never a later reader's guess. A charge that moves
    no such clock (a turn's `end` report, one at a former address) records nothing, and is read off the counts its
    report carries: a cache read of almost none of the context, written back whole, is a cold prompt. One with no
    counts has only its gap from the member's previous step, and past CACHE_TTL_SECONDS it counts as cold.
    """
    held = ev.get("held")
    if type(held) is not int or held <= 0:
        return False
    if ev.get("cold") is not None:
        return ev["cold"] is True or ev["cold"] == 1
    read, wrote = ev.get("cache_read"), ev.get("cache_write")
    if type(read) is int and type(wrote) is int:
        return read_whole(held, read, wrote)
    return gap is not None and gap > CACHE_TTL_SECONDS


def band_floor(held):
    """The low token count of the band HELD falls in. The top band is open, so every context at or above its floor
    is in it and the bands a run reports are the same ones whatever its members held."""
    return min(held - held % COLD_BAND, COLD_BAND * (COLD_BANDS - 1))


def held_band(held):
    """The band a held context falls in, labelled from its floor: "0-25K" up to the open "175K+"."""
    low = band_floor(held)
    return "%dK+" % (low // 1000) if low >= COLD_BAND * (COLD_BANDS - 1) else "%d-%dK" % (low // 1000, (low + COLD_BAND) // 1000)


def context_ledger(members, log):
    """Per member, the context it carried and what waking it again cost, from the `step` lines of the debug log.

    A step is one answer the board charged, which is also one read of that member's prompt cache: it is the wake
    counted here. A cold step (`cold_step`) paid for its whole context again; the reread tax is what that reading
    cost, the held context of the step before it summed over the member's cold wakes. A member's first step has no
    previous step to price, and its advisor's answers are the run's `advisor` role, not its own rows.
    """
    rows = {}
    for name, ev, gap, first in member_steps(members, log):
        row = rows.setdefault(name, {"wakes": 0, "held": [], "charged": 0, "cold_wakes": 0, "reread_tax": 0, "last": None})
        row["wakes"] += 1
        row["charged"] += ev["charged"] if type(ev.get("charged")) is int else 0
        if type(ev.get("held")) is int:
            row["held"].append(ev["held"])
        if not first and cold_step(ev, gap):
            row["cold_wakes"] += 1
            row["reread_tax"] += row["last"] or 0
        if type(ev.get("held")) is int:
            row["last"] = ev["held"]
    ledger = [{"member": name, "role": COORDINATOR if name == COORDINATOR else kind_of(members[name]),
               "wakes": row["wakes"], "cold_wakes": row["cold_wakes"],
               "peak_held": max(row["held"]) if row["held"] else None,
               "avg_held": round(sum(row["held"]) / len(row["held"])) if row["held"] else None,
               "charged": row["charged"], "reread_tax": row["reread_tax"]} for name, row in rows.items()]
    ledger.sort(key=lambda one: (-one["reread_tax"], -one["charged"], one["member"]))
    return ledger


# What a token costs beside one of fresh input, the one place that says so: a cache read, a cache write by how long it
# is kept, an output token. `charged` weighs a read alone; these weigh what the provider bills.
PRICE_READ = 0.1
PRICE_OUTPUT = 5
PRICE_WRITE = {"5m": 1.25, "1h": 2}


def priced_loops(log):
    """{actor: its steps priced in fresh-input tokens}: `5m` and `1h` price its cache writes at each lifetime, `lifetime`
    is the one the hooks logged for that loop (a `cache` event, the newest), and `priced` the figure at it, None while
    the log names none. A step the log holds no detail for is not counted."""
    lifetimes = {e.get("actor"): e.get("ttl") for e in log if e["kind"] == "cache" and e.get("ttl") in PRICE_WRITE}
    figure = lambda e, key: e[key] if type(e.get(key)) is int else 0
    sums = {}
    for e in log:
        if e["kind"] != "step" or type(e.get("input")) is not int:
            continue
        got = sums.setdefault(e.get("actor"), {"steps": 0, "rest": 0.0, "written": 0})
        got["steps"] += 0 if e.get("end") else 1
        got["rest"] += e["input"] + PRICE_READ * figure(e, "cache_read") + PRICE_OUTPUT * figure(e, "output")
        got["written"] += figure(e, "cache_write")
    loops = {}
    for actor, got in sums.items():
        at = {life: round(got["rest"] + price * got["written"]) for life, price in PRICE_WRITE.items()}
        kept = lifetimes.get(actor)
        loops[actor] = {"steps": got["steps"], "lifetime": kept, **at, "priced": at[kept] if kept else None}
    return loops


def cold_steps(members, log):
    """The run's cold steps by the band of context they had to re-read: how many, what they were charged, and the
    mean context and gap behind each band. This is where a cap pays for itself: the band whose steps are charged
    more than capping them would cost is the one a soft threshold belongs under."""
    rows = {}
    for name, ev, gap, first in member_steps(members, log):
        if first or not cold_step(ev, gap):
            continue
        low = band_floor(ev["held"])
        row = rows.setdefault(low, {"steps": 0, "charged": 0, "held": 0, "gap": [], "members": set()})
        row["steps"] += 1
        row["charged"] += ev["charged"] if type(ev.get("charged")) is int else 0
        row["held"] += ev["held"]
        row["members"].add(name)
        if gap is not None:
            row["gap"].append(gap)
    return [{"band": held_band(rows[low]["held"] / rows[low]["steps"]), "steps": rows[low]["steps"],
             "charged": rows[low]["charged"], "members": len(rows[low]["members"]),
             "held": round(rows[low]["held"] / rows[low]["steps"]),
             "gap": round(sum(rows[low]["gap"]) / len(rows[low]["gap"])) if rows[low]["gap"] else None}
            for low in sorted(rows)]


# The gaps a verifier step is grouped by, for whether reusing a verifier across a rework pays: the first is inside
# the cache's TTL, the second inside the extended one.
REWORK_BANDS = ((CACHE_TTL_SECONDS, "under 5m"), (3600, "5-60m"), (21600, "1-6h"), (86400, "6-24h"), (None, "24h+"))


def verifier_rework(members, log):
    """Each verifier step by the gap since that verifier's own previous step, with what it read from the cache.

    The question this answers: does a fresh verifier per candidate win? A successor pays a cold read of the whole
    candidate and loses its predecessor's reasoning, which only pays while the verifier it replaces would itself have
    gone cold during the rework. Steps arriving after a long gap with a `cache_read` near zero say it would have;
    steps arriving warm say the replacement bought nothing but the lost reasoning.
    """
    rows = {}
    for name, ev, gap, first in member_steps(members, log):
        if first or gap is None or kind_of(members[name]) != "verifier":
            continue
        band = next(label for limit, label in REWORK_BANDS if limit is None or gap < limit)
        row = rows.setdefault(band, {"steps": 0, "cold": 0, "read": 0, "held": 0, "charged": 0})
        row["steps"] += 1
        row["cold"] += 1 if cold_step(ev, gap) else 0
        row["read"] += ev["cache_read"] if type(ev.get("cache_read")) is int else 0
        row["held"] += ev["held"] if type(ev.get("held")) is int else 0
        row["charged"] += ev["charged"] if type(ev.get("charged")) is int else 0
    return [{"gap": label, "steps": rows[label]["steps"], "cold": rows[label]["cold"],
             "cache_read": round(rows[label]["read"] / rows[label]["steps"]),
             "held": round(rows[label]["held"] / rows[label]["steps"]),
             "share": round(100 * rows[label]["read"] / rows[label]["held"]) if rows[label]["held"] else None,
             "charged": rows[label]["charged"]} for limit, label in REWORK_BANDS if label in rows]


def warm_over_ttl(members, log):
    """Steps that sat over CACHE_TTL_SECONDS since the member's last one and whose cache answered them anyway: what a
    rule reading the gap alone would have counted cold, so how far that rule overcounts the real re-reads."""
    return sum(1 for name, ev, gap, first in member_steps(members, log)
               if not first and gap is not None and gap > CACHE_TTL_SECONDS and not cold_step(ev, gap))


def peak_held_share(ledger):
    """How the members' peak contexts fall, for a cap to sit under: the count, the percentiles of every row that
    held a context, and its largest."""
    peaks = sorted(one["peak_held"] for one in ledger if one["peak_held"] is not None)
    if not peaks:
        return {"members": 0, "p50": None, "p75": None, "p90": None, "p99": None, "max": None}

    def at(share):
        return peaks[min(len(peaks) - 1, int(round(share * (len(peaks) - 1))))]
    return {"members": len(peaks), "p50": at(0.5), "p75": at(0.75), "p90": at(0.9), "p99": at(0.99), "max": peaks[-1]}


def run_stats(path):
    """One run's figures for `stats`, from its roster, posts and debug log as recorded; raises on an unreadable roster."""
    state = load_state(path)
    members, usage = state["members"], state.get("usage") or {}
    log = [entry for entry in events_of(path) if not entry.get("apart")]  # the run's own: what is counted apart is in no total
    tokens = {key: n for key, n in (usage.get("tokens") or {}).items() if type(n) is int}
    charged = usage.get("charged") or {}
    total = sum(tokens.values())

    def advisor_of(keys):
        return sum(n for key in keys for n in [(charged.get(key) or {}).get("advisor")] if type(n) is int)
    own = lambda member: sum(tokens.get(key, 0) for key in usage_keys(member))
    coordinator = tokens.get(COORDINATOR, 0)
    verifier = sum(own(m) for name, m in members.items() if name != COORDINATOR and kind_of(m) == "verifier")
    advisor = advisor_of(charged)
    # The advisor's tokens sit inside its member's total: taken out of the role they were charged to, so the roles sum to the total.
    coord_adv = advisor_of({COORDINATOR})
    ver_adv = sum(advisor_of(usage_keys(m)) for name, m in members.items() if name != COORDINATOR and kind_of(m) == "verifier")
    roles = {"coordinator": coordinator - coord_adv, "verifier": verifier - ver_adv, "advisor": advisor}
    if LEAD in tokens:  # the user's conversation, in a run whose coordinator is an agent
        roles[LEAD] = tokens[LEAD] - advisor_of({LEAD})
    roles["workers"] = total - sum(roles.values())
    posts = []
    with open(os.path.join(path, "board.jsonl"), "rb") as f:  # NOSONAR pythonsecurity:S8707: a fixed name in a run folder
        for raw in f:
            try:
                post = json.loads(raw)
            except ValueError:
                continue
            if is_post(post):
                posts.append(post)
    stage = lambda name: sum(1 for e in log if e["kind"] == "compaction" and e.get("stage") == name)
    context = None
    for entry in log:
        if entry["kind"] == "command" and entry.get("command") == "dispatch":
            break
        if entry["kind"] == "step" and entry.get("actor") == COORDINATOR:
            context = entry.get("held") if type(entry.get("held")) is int else None
    ran = log[:sum(1 for _ in until_close(log)) + 1]  # up to the close, its own line included
    seen = [stamp for stamp in map(stamp_of, [*(p["time"] for p in posts), *(e["time"] for e in ran)]) if stamp is not None]
    failed = sum(1 for p in posts if p.get("outcome") == "fail" and "check" not in p and "gate" not in p)
    candidates, units = candidate_count(path), accepted_units(state, path)
    held_steps = usage["steps"].get(COORDINATOR) if isinstance(usage.get("steps"), dict) else 0
    standings = (("killed", state.get("killed")), ("partial", isinstance(state.get("partial"), dict)), ("closed", state.get("closed")))
    return {
        "status": next((word for word, holds in standings if holds), "open"),
        "tokens": total, "coordinator_share": round(100 * coordinator / total) if total else None, "roles": roles,
        "context_at_dispatch": context, "members": sum(1 for name in members if name != COORDINATOR), "posts": len(posts),
        "failed_verdicts": failed,
        # The tuning figures the context bounds of 0.8.0 are set from: what producing one accepted thing cost, and how
        # much of the run was spent on candidates its verifiers sent back.
        "context_ledger": context_ledger(members, log),
        "cold_steps": cold_steps(members, log),
        "priced": priced_loops(log),
        "warm_over_ttl": warm_over_ttl(members, log),
        "verifier_rework": verifier_rework(members, log),
        "accepted_units": units,
        "tokens_per_accepted_milestone": round(total / units) if units else None,
        "rework_rate": round(failed / candidates, 3) if candidates else None,
        "check_failures": check_failures(posts), "verifier_starts_saved": verifier_starts_saved(posts),
        # A verifier's `test` while the checks run detached: refused there, and each one a turn the policy should spare.
        "detached_reruns": sum(1 for e in log if e["kind"] == "command" and e.get("tool") == "verify"
                               and e.get("command") == "test") if detached(state) else 0,
        "ceiling_stops": sum(1 for m in members.values() if m.get("ceiling")),
        "compactions_done": stage("done"), "compactions_failed": stage("failed"),
        "dropped_handbacks": sum(1 for e in log if e["kind"] == "turn-end" and e.get("dropped") is True),
        "refusals": sum(1 for e in log if e["kind"] == "refused"),
        "loop_guards": loop_guards(log),
        "elapsed_seconds": round(max(seen) - min(seen)) if seen else None,
        "coordinator_steps": held_steps if type(held_steps) is int else 0,
        "wakes": [(cause if isinstance(cause, str) else None, e["kind"] == "wake", bool(e.get("end")), e.get("charged"))
                  for e in log if e["kind"] in {"step", "wake"} for cause in [e.get("wake" if e["kind"] == "step" else "trigger")]],
        "causes": finding_causes(posts), "turns": turn_outcomes(log), "candidates": candidate_count(path),
        "verifier_starts": verifier_starts(members), "ready_to_verdict_seconds": ready_waits(posts),
        "first_step_context": first_step_context(members, log), "compaction_floors": compaction_floors(log, conversation_of(state)),
        "budget_commands": budget_commands(log),
        "budget": budget_usage(state)[0], "budget_envelope": budget_envelope(state),
        "budget_raises": sum(1 for e in log if e["kind"] == "budget-auto"),
        # `replace` marks the member it retires; a restart on a new agent (`spent_as`) is no replacement.
        "replaced": sum(1 for m in members.values() if m.get("replaced_by")),
        "widened": sum(1 for e in log if (e["kind"] == "command" and e.get("widened") is True) or e["kind"] == "grant"),
        "grants": {"engine": sum(1 for e in log if e["kind"] == "grant" and e.get("by") == "engine"),
                   "coordinator": sum(1 for e in log if e["kind"] == "grant" and e.get("by") == COORDINATOR)},
        "transitions": dict(Counter(e["what"] for e in log if e["kind"] == "transition" and e.get("what"))),
        "idle_wakes": sum(1 for e in log if e["kind"] == "wake" and e.get("trigger") == "idle"),
        # A wake sent into a running turn: the host may drop the calls of the step it lands in.
        "busy_wakes": sum(1 for e in log if e["kind"] == "wake" and e.get("busy") is True),
        "auto_spawn": {"started": sum(1 for e in log if e["kind"] == "auto-spawn" and e.get("started") is True),
                       "failed": sum(1 for e in log if e["kind"] == "auto-spawn" and e.get("started") is False)},
        "verifier_matches": sum(1 for e in log if e["kind"] == "verifier-tier"),
        "gate_failures": gate_failures(posts), "checks": check_costs(log),
        "gates": {"count": sum(1 for e in log if e["kind"] == "gate" and e.get("state") not in LIVE_CHECK),
                  "failed": sum(1 for e in log if e["kind"] == "gate" and e.get("state") == "code-failure"),
                  "waited": round(sum(e["waited"] for e in log if e["kind"] == "gate" and e.get("state") not in LIVE_CHECK
                                      and isinstance(e.get("waited"), (int, float))), 3),
                  "seconds": round(sum(e["seconds"] for e in log if e["kind"] == "gate" and e.get("state") not in LIVE_CHECK
                                       and isinstance(e.get("seconds"), (int, float))), 3)},
        "policy": policy_of(state),
        "handovers": sum(1 for e in log if e["kind"] == "handover" and e.get("written") is True),
        "reconstruction": reconstruction_stats(members, log),
        "bare_reads": bare_reads(members, log),
        "workers": sum(1 for name, m in members.items()
                       if name != COORDINATOR and m.get("role") == "worker" and (m.get("id") or m.get("spent_as"))),
        "milestones": milestone_stats(state, log),
        "tools_by_role": tool_stats(members, log),
    }


def tool_stats(members, log):
    """Per-role tool call counts, bytes returned, and step coverage from step events."""
    by_role = {}
    for ev in log:
        if ev.get("kind") != "step" or ev.get("end"):  # an end charge bills tokens and is no step
            continue
        actor = ev.get("actor")
        if ev.get("wake") == "advisor":
            role = "advisor"
        elif actor in (COORDINATOR, LEAD):
            role = actor
        elif actor in members and kind_of(members[actor]) == "verifier":
            role = "verifier"
        else:
            role = "workers"
        bucket = by_role.setdefault(role, {"steps_with_tools": 0, "steps_without_tools": 0, "tools": {}})
        tools = ev.get("tools")
        if isinstance(tools, dict):
            bucket["steps_with_tools"] += 1
            for tname, counts in tools.items():
                if not isinstance(counts, dict):
                    continue
                calls = counts.get("calls")
                nbytes = counts.get("bytes")
                if type(calls) is int and type(nbytes) is int:
                    cur = bucket["tools"].setdefault(tname, {"calls": 0, "bytes": 0})
                    cur["calls"] += calls
                    cur["bytes"] += nbytes
        else:
            bucket["steps_without_tools"] += 1
    for bucket in by_role.values():
        bucket["tools"] = dict(sorted(bucket["tools"].items(), key=lambda item: (-item[1]["bytes"], -item[1]["calls"], item[0])))
    return by_role


def milestone_end_context(log, name):
    """The coordinator's last held context in LOG before milestone NAME was accepted, or None."""
    end_ctx = None
    for ev in log:
        if ev.get("kind") == "milestone" and ev.get("name") == name and ev.get("stage") == "accepted":
            break
        if ev.get("kind") == "step" and ev.get("actor") == COORDINATOR and type(ev.get("held")) is int:
            end_ctx = ev["held"]
    return end_ctx


def milestone_stats(state, log):
    """Per-milestone stats with started_context and end_context from events.jsonl."""
    rows = []
    for ms in (state.get("milestones") if isinstance(state.get("milestones"), list) else ()):
        if not isinstance(ms, dict):
            continue
        name = ms.get("name")
        start_idx = next((i for i, e in enumerate(log)
                          if e.get("kind") == "milestone" and e.get("name") == name and e.get("stage") == "started"), None)
        start_ctx = log[start_idx].get("context") if start_idx is not None else None
        if start_ctx is None and start_idx is not None:
            for ev in log[start_idx + 1:]:
                if ev.get("kind") == "milestone" and ev.get("name") == name and ev.get("stage") == "accepted":
                    break
                if ev.get("kind") == "step" and ev.get("actor") == COORDINATOR and type(ev.get("held")) is int:
                    start_ctx = ev["held"]
                    break
        end_ctx = milestone_end_context(log, name) if ms.get("stage") in ("started", "accepted") else None
        rows.append({
            "name": name,
            "stage": ms.get("stage"),
            "budget": ms.get("budget"),
            "spent": ms.get("spent"),
            "started_context": start_ctx,
            "end_context": end_ctx,
            "overrun": bool(ms.get("overrun")),
        })
    return rows


BOARD_TOOL = "mcp__swarm__board"
HANDBACK_TOOL = "SubagentHandback"  # how a member ends its turn
EDITS = frozenset(("Edit", "Write", "NotebookEdit"))  # hooks/touched.ts EDITS (tests/parity.json `step_tools`, all three)


def reconstruction_cost(log: "list[dict]", succ: str, verifies: bool) -> "tuple[int, int, bool]":
    """(tokens, steps, found) SUCC spent in LOG catching up, before its own work began; found is False when it did not.

    A writer's begins at its first edit of a file or its first post, a verifier's (VERIFIES) at its first `test` or its
    verdict. A step's `tools` are the calls whose results it read, so the step that names an edit, or that the hooks
    marked `edited` for a file a Bash command named, came after it and is not counted. A log older than the mark, and a
    program that writes files its command does not name, show no such edit: that writer is counted up to its first post."""
    tokens = 0
    steps = 0
    for ev in log:
        kind = ev.get("kind")
        if kind == "step" and ev.get("actor") == succ:
            tools = ev.get("tools")
            if not verifies and (ev.get("edited") is True or isinstance(tools, dict) and not EDITS.isdisjoint(tools)):
                return tokens, steps, True
            if type(ev.get("charged")) is int:
                tokens += ev["charged"]
            steps += not ev.get("end")
        elif kind == "command" and (judged_by if verifies else substantive_by)(ev, succ):
            return tokens, steps, True
    return tokens, steps, False


def substantive_by(ev, succ):
    """Whether command event EV is a post, READY, revise or verdict by SUCC that is no hand-back."""
    if ev.get("command") not in {"post", "ready", "revise", "verdict"}:
        return False
    cargs = ev.get("args") or []
    return named_first(cargs) == succ and "--handback" not in cargs


def named(word: object) -> "str | None":
    """The member WORD names as the board reads one (`@W` is `w`), or None for a flag or what is no word."""
    return word.lstrip("@").lower() if isinstance(word, str) and not word.startswith("--") else None


def named_first(args: object) -> "str | None":
    """The first member a logged command's ARGS name, flags first or not; None where they name none or are no list."""
    return next((name for name in map(named, args if isinstance(args, list) else []) if name is not None), None)


def judged_by(ev: dict, succ: str) -> bool:
    """Whether command event EV is verifier SUCC's `verify.py test`, or its verdict."""
    if ev.get("tool") == "verify":
        args = ev.get("args")
        return ev.get("command") == "test" and succ in map(named, args if isinstance(args, list) else [])
    return ev.get("command") == "verdict" and substantive_by(ev, succ)


def bare_reads(members: "dict[str, dict]", log: "list[dict]") -> "dict[str, dict[str, int]] | None":
    """{wake cause: {turns, tokens}} of the members' turns that made one call, a board `read`, and ended: what the wakes
    that bought nothing cost. None for a log that marks no turn's end (`turn-over`), so nothing was measured.

    A cause is the trigger of the last `wake` event before the turn's first step, else the word the step carries. The
    calls a first step names were the turn before's, or, when no later step names one, a read quick enough to end before
    that step was logged. A turn that asked its advisor did more than read, and a read typed in Bash is left out, as what
    else that command did is in no field."""
    def turn_of(name: "str | None") -> dict:
        return turns.setdefault(name, {"tokens": 0, "first": None, "calls": Counter(), "reads": 0, "refused": False, "cause": None})

    if not any(ev.get("kind") == "turn-over" for ev in log):
        return None
    found, turns, triggers = {}, {}, {}
    for ev in log:
        kind = ev.get("kind")
        # A line of the log may hold anything: one field that is no word skips its event, never the run's figures.
        if kind == "wake":
            if isinstance(ev.get("member"), str):
                triggers[ev["member"]] = ev.get("trigger")
        elif kind == "command" and ev.get("command") == "read":
            name = named_first(ev.get("args"))
            if name is not None:
                turn_of(name)["reads"] += 1
        elif kind == "refused":
            # The steps count only the calls that ran: a turn that tried something and was refused did more than read.
            if isinstance(ev.get("member"), str):
                turn_of(ev["member"])["refused"] = True
        elif kind == "step" and isinstance(ev.get("actor"), str) and ev["actor"] in members and ev["actor"] != COORDINATOR:
            name = ev["actor"]
            turn = turn_of(name)
            tools = ev.get("tools")
            calls = {tool: counts["calls"] if type(counts.get("calls")) is int else 1
                     for tool, counts in (tools if isinstance(tools, dict) else {}).items()
                     if isinstance(counts, dict) and tool != HANDBACK_TOOL}
            turn["tokens"] += ev["charged"] if type(ev.get("charged")) is int else 0
            if ev.get("wake") == "advisor":
                turn["calls"]["advisor"] += 1
            elif turn["cause"] is None:
                turn["first"] = calls
                turn["cause"] = str((triggers.pop(name, None) if ev.get("wake") == "wake" else None) or ev.get("wake") or "unknown")
            else:
                turn["calls"].update(calls)
        elif kind == "turn-over":
            turn = turns.pop(ev["member"], None) if isinstance(ev.get("member"), str) else None
            # Two reads one step names once are no bare read: the second ended the turn before its step was logged.
            if turn and turn["reads"] == 1 and not turn["refused"] and (turn["calls"] or turn["first"]) == {BOARD_TOOL: 1}:
                row = found.setdefault(turn["cause"], {"turns": 0, "tokens": 0})
                row["turns"] += 1
                row["tokens"] += turn["tokens"]
    return found


def reconstruction_stats(members, log):
    """Per replacement, what the successor spent catching up (`reconstruction_cost`), and the context its predecessor shed."""
    rows = []
    for pred, member in members.items():
        succ = member.get("replaced_by")
        if not succ:
            continue
        shed = None
        for ev in log:
            if ev.get("kind") == "step" and ev.get("actor") == pred and type(ev.get("held")) is int:
                shed = ev["held"]
        tokens, steps, found = reconstruction_cost(log, succ, kind_of(members.get(succ, {})) == "verifier")
        rows.append({
            "member": succ,
            "predecessor": pred,
            "tokens": tokens if found else None,
            "steps": steps if found else None,
            "shed": shed,
        })
    return rows


def printed(heads, rows):
    """Print ROWS under HEADS in columns as wide as each needs: `stats` prints several tables that way."""
    table = [list(heads), *rows]
    widths = [max(len(line[i]) for line in table) for i in range(len(table[0]))]
    for line in table:
        print("  ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip())


def priced_cells(loops):
    """The `priced` table's rows for one run: the leader's and the coordinator's loops apart, every other loop as the team."""
    apart = [name for name in (LEAD, COORDINATOR) if name in loops]
    team = [one for name, one in loops.items() if name not in apart]
    rows = [(name, loops[name]) for name in apart]
    if team:
        known = all(one["priced"] is not None for one in team)
        rows.append(("team", {"steps": sum(one["steps"] for one in team), "lifetime": None,
                              "priced": sum(one["priced"] for one in team) if known else None,
                              **{life: sum(one[life] for one in team) for life in PRICE_WRITE}}))
    return [[name, str(one["steps"]), one["lifetime"] or "-", "-" if one["priced"] is None else f"{one['priced']:,}",
             *(f"{one[life]:,}" for life in PRICE_WRITE)] for name, one in rows]


def merged_turns(rows):
    """Turn ledgers of ROWS summed across runs, an unreadable run left out. `tokens_per_turn` stays on each run, since a
    median across runs is not a sum."""
    counted = (*TURN_OUTCOMES, "turns", "tokens")
    merged = {**dict.fromkeys(counted, 0), "by_wake": {}, "action_sets": {}, "work_sets": {}}
    for turns in (row["turns"] for row in rows if "turns" in row):
        for field in counted:
            merged[field] += turns[field]
        for name, wake in turns["by_wake"].items():
            got = merged["by_wake"].setdefault(name, dict.fromkeys(counted, 0))
            for field in counted:
                got[field] += wake[field]
        for field in ("action_sets", "work_sets"):
            for one in turns[field]:
                got = merged[field].setdefault(tuple(one["calls"]), {"turns": 0, "tokens": 0})
                got["turns"] += one["turns"]
                got["tokens"] += one["tokens"]
    for field in ("action_sets", "work_sets"):
        merged[field] = listed_sets(merged[field])
    return merged


def stats(root, args):
    """`stats`: a row per run of the project's .swarm folder, archived runs included, newest first. Reads only."""
    limits = [a.partition("=")[2] for a in args if re.fullmatch(r"--runs=[1-9][0-9]{0,5}", a)]
    if len(limits) > 1 or len(set(args)) != len(args) or set(args) - {"--json", *("--runs=" + n for n in limits)}:
        sys.exit("stats accepts --runs=N and --json")
    root = os.path.abspath(root)
    if os.path.basename(root) != SWARM_DIR or not os.path.isdir(root):
        sys.exit("stats takes the project's .swarm folder")
    found = [(os.path.join(base, name), name) for base in (root, os.path.join(root, "archive")) if os.path.isdir(base)
             for name in os.listdir(base) if RUN_NAME.fullmatch(name) and os.path.isdir(os.path.join(base, name))]
    found.sort(key=lambda item: (item[1].rstrip("x")[-15:], item[1]), reverse=True)
    rows = []
    for path, name in found[:int(limits[0]) if limits else None]:
        try:
            rows.append({"name": name, **run_stats(path)})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            rows.append({"name": name, "status": "unreadable"})
    causes = {}
    for row in rows:
        for cause, is_wake, is_end, spent in row.pop("wakes", ()):
            got = causes.setdefault(cause or "unknown", {"tokens": 0, "steps": 0, "wakes": 0})
            if is_wake:
                got["wakes"] += 1
            else:
                got["steps"] += not is_end
                got["tokens"] += spent if type(spent) is int else 0
    tools_by_role = {}
    for row in rows:
        for role, bucket in (row.get("tools_by_role") or {}).items():
            agg = tools_by_role.setdefault(role, {"steps_with_tools": 0, "steps_without_tools": 0, "tools": {}})
            agg["steps_with_tools"] += bucket.get("steps_with_tools", 0)
            agg["steps_without_tools"] += bucket.get("steps_without_tools", 0)
            for tname, counts in (bucket.get("tools") or {}).items():
                cur = agg["tools"].setdefault(tname, {"calls": 0, "bytes": 0})
                cur["calls"] += counts.get("calls", 0)
                cur["bytes"] += counts.get("bytes", 0)
    for agg in tools_by_role.values():
        agg["tools"] = dict(sorted(agg["tools"].items(), key=lambda item: (-item[1]["bytes"], -item[1]["calls"], item[0])))
    ledgers = [one for row in rows for one in row.get("context_ledger") or []]
    cold = {}
    for row in rows:
        for one in row.get("cold_steps") or []:
            got = cold.setdefault(one["band"], {"steps": 0, "charged": 0, "held": 0, "gaps": [], "members": 0})
            got["steps"] += one["steps"]
            got["charged"] += one["charged"]
            got["held"] += one["held"] * one["steps"]
            got["members"] += one["members"]
            if one["gap"] is not None:
                got["gaps"].append((one["gap"], one["steps"]))
    bands = [{"band": band, "steps": got["steps"], "charged": got["charged"], "members": got["members"],
              "held": round(got["held"] / got["steps"]) if got["steps"] else None,
              "gap": round(sum(gap * n for gap, n in got["gaps"]) / sum(n for _, n in got["gaps"])) if got["gaps"] else None}
             for band, got in sorted(cold.items(), key=lambda item: int(item[0].split("-")[0].rstrip("K+")))]
    result = {"runs": rows, "wake_causes": causes, "coordinator_steps": sum(r.get("coordinator_steps", 0) for r in rows),
              "turns": merged_turns(rows), "tools_by_role": tools_by_role, "cold_steps": bands,
              "peak_held": peak_held_share(ledgers)}
    if "--json" in args:
        print(json.dumps(result, indent=1))
        return
    heads = ("run", "status", "tokens", "coord%", "coordinator", "workers", "verifier", "advisor", "ctx@dispatch", "members",
             "posts", "failed", "ceiling", "compact ok/fail", "dropped", "refused", "elapsed", "tok/mstone", "rework")

    def row_cells(row):
        if row["status"] == "unreadable":
            return [row["name"], "unreadable"] + [""] * (len(heads) - 2)
        seconds, per_unit, rework = row["elapsed_seconds"], row["tokens_per_accepted_milestone"], row["rework_rate"]
        return [row["name"], row["status"], f"{row['tokens']:,}", "-" if row["coordinator_share"] is None else str(row["coordinator_share"]),
                *(f"{row['roles'][role]:,}" for role in ("coordinator", "workers", "verifier", "advisor")),
                "-" if row["context_at_dispatch"] is None else f"{row['context_at_dispatch']:,}", str(row["members"]), str(row["posts"]),
                str(row["failed_verdicts"]), str(row["ceiling_stops"]), "%d/%d" % (row["compactions_done"], row["compactions_failed"]),
                str(row["dropped_handbacks"]), str(row["refusals"]),
                "-" if seconds is None else "%dh%02dm" % (seconds // 3600, seconds % 3600 // 60),
                "-" if per_unit is None else f"{per_unit:,}", "-" if rework is None else "%d%%" % round(100 * rework)]
    printed(heads, (row_cells(row) for row in rows))
    print("\ncontext ledger (a cold wake read its whole context again: over %d s after the member's last step, or, on a"
          " step written before the board recorded the decision, a cache read under %d%% of its context written back"
          " whole):" % (CACHE_TTL_SECONDS, 100 * COLD_READ_SHARE))
    named = [(row["name"], one) for row in rows for one in row.get("context_ledger") or []]
    printed(("run", "member", "role", "wakes", "cold", "peak held", "avg held", "charged", "reread tax"),
            ([[run, one["member"], one["role"], str(one["wakes"]), str(one["cold_wakes"]),
               *("-" if one[key] is None else f"{one[key]:,}" for key in ("peak_held", "avg_held", "charged", "reread_tax"))]
              for run, one in named]))
    peaks = result["peak_held"]
    print("\npeak held per member (n=%d): p50 %s  p75 %s  p90 %s  p99 %s  max %s"
          % (peaks["members"], *("-" if peaks[key] is None else f"{peaks[key]:,}"
                                  for key in ("p50", "p75", "p90", "p99", "max"))))
    printed(("run", "member", "role", "peak held", "avg held", "wakes", "cold", "reread tax"),
            ([[run, one["member"], one["role"], f"{one['peak_held']:,}", f"{one['avg_held']:,}"
               if one["avg_held"] is not None else "-", str(one["wakes"]), str(one["cold_wakes"]), f"{one['reread_tax']:,}"]
              for run, one in sorted(named, key=lambda item: -(item[1]["peak_held"] or 0))[:10]
              if one["peak_held"] is not None]))
    print("\ncold steps by the context they re-read (%d steps also sat over the TTL with their cache still answering,"
          " which a gap alone would overcount):" % sum(row.get("warm_over_ttl") or 0 for row in rows))
    printed(("band", "steps", "members", "charged", "mean held", "mean gap s"),
            ([[one["band"], str(one["steps"]), str(one["members"]), f"{one['charged']:,}",
               "-" if one["held"] is None else f"{one['held']:,}", "-" if one["gap"] is None else str(one["gap"])]
              for one in bands]))
    print("\npriced cost per loop, in fresh-input tokens (a cache read x%s, a cache write x%s kept five minutes or x%s kept"
          " an hour, output x%s; `kept` is the lifetime the run's log names for the loop, and `priced` is empty where it"
          " names none):" % (PRICE_READ, PRICE_WRITE["5m"], PRICE_WRITE["1h"], PRICE_OUTPUT))
    printed(("run", "loop", "steps", "kept", "priced", "at 5m", "at 1h"),
            ([[row["name"], *cells] for row in rows for cells in priced_cells(row.get("priced") or {})]))
    print("\nverifier steps by the gap before them (would the verifier a fresh one replaced have gone cold?):")
    printed(("run", "gap", "steps", "cold", "mean cache read", "mean held", "read/held", "charged"),
            ([[row["name"], one["gap"], str(one["steps"]), str(one["cold"]), f"{one['cache_read']:,}", f"{one['held']:,}",
               "-" if one["share"] is None else "%d%%" % one["share"], f"{one['charged']:,}"]
              for row in rows for one in row.get("verifier_rework") or []]))
    print("\ntokens by wake cause (steps, tokens, wake events logged):")
    for cause, got in sorted(causes.items(), key=lambda item: -item[1]["tokens"]):
        print("  %-16s %5d steps %14s tokens %5d wakes" % (cause, got["steps"], f"{got['tokens']:,}", got["wakes"]))
    print("member turns that read the board once and did nothing else (tokens a wake spent for nothing):")
    printed(("run", "wake", "turns", "tokens"),
            ([[row["name"], cause, str(one["turns"]), f"{one['tokens']:,}"]
              for row in rows for cause, one in sorted((row.get("bare_reads") or {}).items())]))
    print("coordinator steps: %d" % result["coordinator_steps"])
    own = [row["auto_spawn"] for row in rows if "auto_spawn" in row]
    print("members the hooks started (auto_spawn): %d, handed back to the coordinator: %d"
          % (sum(one["started"] for one in own), sum(one["failed"] for one in own)))
    gates = [row["gates"] for row in rows if "gates" in row]
    print("gates run (gate_slots): %d, %.1f s waiting for a slot or the checkout, %.1f s running"
          % tuple(sum(one[key] for one in gates) for key in ("count", "waited", "seconds")))
    checks = [row["checks"] for row in rows if "checks" in row]
    print("checks: %d ended at their limit, %d attempts stopped at a failure (%d checks left unrun), %d run cheap first, "
          "%d told of as long, %d found flaky"
          % tuple(sum(one[key] for one in checks) for key in ("timeouts", "stopped", "skipped", "reordered", "late", "flaky")))
    printed(("run", "check", "passes", "mean s", "slowest s", "failed", "timed out", "came back"),
            ([[row["name"], command[:60], str(one["passes"]), str(round(one["seconds"] / one["passes"])) if one["passes"] else "-",
               str(one["slowest"]), str(one["failures"]), str(one["timeouts"]), str(one["recovered"])]
              for row in rows if "checks" in row for command, one in row["checks"]["commands"].items()]))
    print("verifiers registered on their writer's model family (verifier_tier): %d" % sum(row.get("verifier_matches", 0) for row in rows))
    stopped = [row["loop_guards"] for row in rows if "loop_guards" in row]
    print("loop guards: %s" % ", ".join("%s %d" % (said, sum(one[key] for one in stopped)) for key, said in LOOP_GUARDS.items()))
    turns = result["turns"]
    print("\ncoordinator turns: %d turns, %s tokens (decided %d, relayed %d, noop %d)"
          % (turns["turns"], f"{turns['tokens']:,}", turns["decided"], turns["relayed"], turns["noop"]))
    if turns["turns"]:
        turn_rows = [row for row in rows if "turns" in row and row["turns"]["turns"]]
        printed(("run", "turns", "decided", "relayed", "noop", "tokens", "median tokens/turn"),
                ([[row["name"], str(row["turns"]["turns"]), str(row["turns"]["decided"]),
                   str(row["turns"]["relayed"]), str(row["turns"]["noop"]), f"{row['turns']['tokens']:,}",
                   f"{row['turns']['tokens_per_turn']:,}"]
                  for row in turn_rows]))
        print("by wake:")
        printed(("wake", "turns", "tokens"),
                ([[wake_label(COORDINATOR, wake), str(got["turns"]), f"{got['tokens']:,}"]
                  for wake, got in sorted(turns["by_wake"].items(), key=lambda item: (-item[1]["tokens"], item[0]))]))
        print("work sets (calls besides board reads):")
        printed(("work set", "turns", "tokens"),
                ([[", ".join(one["calls"]) or "(board reads or nothing)", str(one["turns"]), f"{one['tokens']:,}"]
                  for one in turns["work_sets"][:WORK_SETS_SHOWN]]))
        if len(turns["work_sets"]) > WORK_SETS_SHOWN:
            print("%d more work sets are in --json" % (len(turns["work_sets"]) - WORK_SETS_SHOWN))
    floors = [(row["name"], row["compaction_floors"]) for row in rows if row.get("compaction_floors")]
    if floors:
        print("compaction floors:")
        printed(("run", "coordinator's first step after each (tokens)"),
                ([[name, ", ".join(f"{value:,}" for value in values)] for name, values in floors]))
    print("limit commands on the budget: %d" % sum(row.get("budget_commands", 0) for row in rows))
    enveloped = [row for row in rows if row.get("budget_envelope")]
    if enveloped:
        print("budget envelopes:")
        printed(("run", "budget", "envelope", "raised to it"),
                ([[row["name"], f"{row['budget']:,}", f"{row['budget_envelope']:,}", "yes" if row["budget_raises"] else "no"]
                  for row in enveloped]))
    first_steps = [(row["name"], one) for row in rows for one in row.get("first_step_context") or []]
    if first_steps:
        print("first-step context by kind (tokens):")
        printed(("run", "kind", "members", "median", "min", "max"),
                ([[run, one["kind"], str(one["members"]), f"{one['median']:,}", f"{one['min']:,}", f"{one['max']:,}"]
                  for run, one in first_steps]))
    if result["tools_by_role"]:
        print("\ntools by role (calls/bytes):")
        printed(("role", "steps", "with tools", "without tools", "tools"),
                ([[role, str(bucket.get("steps_with_tools", 0) + bucket.get("steps_without_tools", 0)),
                   str(bucket.get("steps_with_tools", 0)), str(bucket.get("steps_without_tools", 0)),
                   ", ".join(f"{name} {counts.get('calls', 0)}/{counts.get('bytes', 0):,} B"
                             for name, counts in (bucket.get("tools") or {}).items()) or "-"]
                  for role, bucket in sorted(result["tools_by_role"].items())]))
