"""What needs someone now, and the next action it asks for."""
import json
import os
import time

from .budget import (
    LOOP_STEPS, LOOP_TOKENS, PAIR_SHARE, SPEND_FLOOR, SPEND_SHARE, budget_usage, decision_of, envelope_note, heavy, is_held, pause_remedy, spent, usage_key, usage_keys,
    used_by,
)
from .candidate import (
    LIVE_CHECK, QUEUED_STALE_S, check_view, checks_item, checks_running, gate_item, gate_waiter_running, landing_candidate, open_gates, ready_to_accept,
    recent_stale_pass, resting, table_of, verification_running, verifier_due, waiter_running, waiting_verifiers,
)
from .commits import commit_follows
from .goals import finished_view, goals_view, landed_view, unowned_goals, unsettled
from .handover import handover_path
from .lease import led_by_agent
from .journal import COORDINATOR, LEAD, INFORMATIONAL, VERIFICATION_FILE
from .posts import (
    SEE_POST, disputers, disputes, idle_complete, judged_reports, latest_reports, ledger, owed_again, rejected, repeated, rework, runnable,
    newest_report, stronger, unaddressed_gaps, unanswered, unmet, unread_of, pass_coverage, verdict_word,
)
from .roster import (
    accept_policy, call_effort, dependencies, effort_of, family, family_allowed, gate_on, has_pending_milestones, hooks_start, kind_of, landed_commit, limit_errors, model_of,
    open_leftovers, policy_of, successor, team_of, writer_above,
)
from .wakes import (
    WAKE_ATTEMPTS, ignored, ready_successor, record_suppressed, rejects_ready, suppression_of, unreachable,
    unwoken_of, upstream_block, wakes_coordinator,
)

# How an uncovered item is settled: its report's author and number, twice.
LEFTOVER_HOW = ("Settle each by its number: `confirm %s %d assign=<n>[,<n>]:<member>` gives it to a member (brief that member), "
                "`confirm %s %d accept=<n>[,<n>]:<reason>` records it as accepted uncovered: that, and no successor, for "
                "what is no member's work now (the commit, a check of the final run or of CI, a limit the report declares)")
LEFTOVER_CHARS = 160


def leftover_list(left):
    """The open items of LEFT (`open_leftovers`) with their numbers, each cut to a line's worth."""
    return "; ".join("%d. %s" % (number, text if len(text) <= LEFTOVER_CHARS else text[:LEFTOVER_CHARS] + "…") for number, text in left)


FAILED_IN_A_ROW = "@%s failed verification %d times in a row"
FAILED_SINCE_ACCEPT = "@%s failed verification %d times since its last pass"
REWORK_WARNING, REWORK_PAUSE = 2, 3  # failed verification cycles in a row


def rework_pause(state, posts):
    """(why the fail POSTS end with pauses the run or "", the worker it met `rework_cap` for or None). First the defect
    that came back (`repeated`); then the fails since the last pass whatever they name (`rework`): a verdict that closes
    each earlier defect and raises a new one starts only the first count again."""
    seq = posts[-1]["seq"]
    for name, seqs in repeated(state, posts).items():
        if seqs[-1] == seq and len(seqs) >= REWORK_PAUSE:
            return FAILED_IN_A_ROW % (name, len(seqs)), None
    limit = int(policy_of(state)["rework_cap"])
    for name, seqs in rework(state, posts).items():
        if seqs[-1] == seq and len(seqs) >= limit:
            return FAILED_SINCE_ACCEPT % (name, len(seqs)) + " (rework_cap=%d)" % limit, name
    return "", None


def target_owed(d):
    """The candidate whose merge with a moved push target the run owes, by verify.py's own record, or None."""
    if d is None:
        return None
    try:
        with open(os.path.join(d, "push-target.json"), encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or "owed" not in record:
        return None
    import verify  # late: verify.py imports this package
    return record["owed"]["candidate"] if verify.target_shaped(record) else None


def attention(state, posts, d=None):
    """What needs someone, each item naming the post that shows it, and a view of every member."""
    members = state["members"]
    team, (ready, lapsed) = team_of(members), judged_reports(members, posts)
    items, asked = [], {}
    held = waiting_verifiers(d, state)
    budget, total = budget_usage(state)
    if state.get("paused"):
        items.append({"kind": "paused", "member": COORDINATOR, "seq": 0, "text": "The run is paused: " + state["paused"]
                      + (envelope_note(state) if state["paused"] == spent(budget) else ""), **decision_of(state)})
    if budget and total >= budget and state.get("paused") != spent(budget):  # nobody is woken, whatever the pause says
        items.append({"kind": "paused", "member": COORDINATOR, "seq": 0,
                      "text": "The token budget is spent (%s of %s)%s, so nobody is woken. Ask the user for a higher budget; once they name a figure, run limit --raise budget=<tokens>, then resume"
                              % (f"{total:,}", f"{budget:,}", envelope_note(state))})
    if not state.get("closed"):
        owed = unread_of(COORDINATOR, members, posts)
        if owed:  # a coordinator that follows the run some other way leaves reports and questions unseen
            items.append({"kind": "unread", "member": COORDINATOR, "seq": owed[0],
                          "text": "@coordinator has not read %d %s addressed to it, from #%d on. Run: read coordinator"
                                  % (len(owed), "post" if len(owed) == 1 else "posts", owed[0])})
        for name, post in latest_reports(posts).items():
            if name in team and post.get("kind") == "finding":
                items.append({"kind": "review", "member": name, "seq": post["seq"],
                              "text": "@%s's finding needs the coordinator to review the evidence" % name})
    found = ledger(state, posts)
    since_pass, rework_cap = rework(state, posts), int(policy_of(state)["rework_cap"])
    for name, failed in repeated(state, posts, found).items():
        # A replacement that has not failed yet carries its predecessor's count and nothing to act on.
        own = any(p["seq"] == failed[-1] and name in rejected(p) for p in posts)
        if name in team and own and len(failed) >= REWORK_WARNING:
            step = stronger(state, name)
            items.append({"kind": "rework", "member": name, "seq": failed[-1],
                          "text": (FAILED_IN_A_ROW + ". ") % (name, len(failed)) + (
                              "Replace it once on %s without asking the user: stop its agent, run `replace %s <new name> "
                              "model=%s`, resume if the run is paused (a paused run starts no member), then spawn the "
                              "successor. The count carries over, so the successor's next NOT PASSED pauses the run"
                              % (step.capitalize(), name, step)
                              if step else "Stop the rework and ask the user how to go on")})
        elif name in team and own and len(since_pass[name]) >= rework_cap:
            items.append({"kind": "rework", "member": name, "seq": failed[-1],
                          "text": (FAILED_SINCE_ACCEPT + ", each time on something new. Stop the rework and ask the user how "
                                   "to go on") % (name, len(since_pass[name]))})
    for finding in disputes(found):
        owners = [name for name in disputers(finding) if name in team]
        if owners:
            verifier_name = successor(finding["by"], members)
            items.append({"kind": "dispute", "member": owners[0], "seq": max(finding["judged"].values()),
                          "text": "@%s disputes %s and @%s keeps it open: %s. Settle it: decide, or give a consultant the "
                                  "finding and both positions. Then resume, and have @%s rule {\"%s\": \"resolved\"} in a verdict or tell @%s to fix it"
                                  % (owners[0], finding["id"], verifier_name, finding["text"][:160] or SEE_POST,
                                     verifier_name, finding["id"], owners[0])})
    usage = state.get("usage", {})
    tokens = usage.get("tokens", {})
    # A member that restarted spent under several keys: they are one actor.
    owner = {key: name for name, member in members.items() if name != COORDINATOR for key in usage_keys(member)}
    actors = {}
    for key in tokens.keys() - {COORDINATOR, LEAD}:
        actors[owner.get(key, key)] = actors.get(owner.get(key, key), 0) + tokens[key]
    # Two members are compared with each other: one doing most of a pair's work is common, nearly all of it is not.
    pair = sum(actors.values()) if len(actors) == 2 else 0
    if (total >= SPEND_FLOOR and len(actors) >= 3) or pair >= SPEND_FLOOR:
        whole, share, of = (pair, PAIR_SHARE, "the %s tokens the run's two members used") if pair else (total, SPEND_SHARE, "the run's %s tokens")
        for name, member in team.items():
            used = used_by(state, member)
            if used > whole * share:
                items.append({"kind": "spend", "member": name, "seq": 0,
                              "text": "@%s has used %s of %s (%d%%)" % (name, f"{used:,}", of % f"{whole:,}", used * 100 // whole)})
    policy = policy_of(state)
    for name, member in team.items():
        if heavy(name, member, posts, policy):
            report = max(p["seq"] for p in posts if p["agent"] == name)
            rec_note = (" Its handover record: %s." % handover_path(d, name, member["handover"])) if d is not None and type(member.get("handover")) is int else ""
            items.append({"kind": "heavy", "member": name, "seq": report,
                          "text": "@%s holds %s tokens of context and is not woken any more: each wake would read all of it "
                                  "again, at full price once its cache is cold. Its report is #%d.%s %s, "
                                  "replace it: replace %s %s-2" % (
                                      name, f"{int(member['held']):,}", report, rec_note,
                                      "For any candidate still without a pass" if member.get("role") == "verifier"
                                      else "For more work on its piece", name, name)})
    for name, member in team.items():
        above = writer_above(state, member) if member.get("role") == "verifier" and not state.get("closed") else None
        if above:
            step = above[1].capitalize()
            if not family_allowed(state, above[1], "verifier"):
                follows = "The run's limits keep a verifier off %s" % step
            elif policy["verifier_tier"] == "match":
                follows = "Its next slot is registered on %s (verifier_tier=match)" % step
            else:
                follows = "Its next slot stays where it is unless you name model=%s or set verifier_tier=match" % above[1]
            items.append({"kind": "tier", "member": name, "seq": 0,
                          "text": "@%s is on %s and reviews the work of @%s, which is on %s. %s" % (
                              name, family(model_of(member)).capitalize(), above[0], step, follows)})
    for name, member in team.items():
        if member.get("paused"):
            items.append({"kind": "member_paused", "member": name, "seq": 0,
                          "text": "@%s is %s: %s. %s" % (name, "held" if is_held(member) else "paused", member["paused"], pause_remedy(name, member)),
                          **({"paused_by": member["paused_by"]} if member.get("paused_by") else {}), **decision_of(member)})
        elif member.get("role") in {"worker", "verifier"} and member.get("id"):
            key = usage_key(member)
            mark = usage.get("marks", {}).get(key, [0, 0])  # steps and tokens when it last posted or read
            turns, used = usage.get("steps", {}).get(key, 0) - mark[0], tokens.get(key, 0) - mark[1]
            if turns >= LOOP_STEPS or used > LOOP_TOKENS:
                items.append({"kind": "loop", "member": name, "seq": 0,
                              "text": "@%s has taken %d model steps and %s tokens since it last posted or read the board. "
                                      "Ask it where it stands, or stop it" % (name, turns, f"{used:,}")})
    for seq, asker, recipient in unanswered(members, posts):
        items.append({"kind": "question", "member": recipient, "seq": seq,
                      "text": "@%s has not answered @%s" % (recipient, asker)})
        asked.setdefault(asker, seq)
    leftovers = [{"member": name, "seq": members[name]["leftover"]["seq"], "items": [text for _, text in left]}
                 for name in members if (left := open_leftovers(name, members, posts))]
    for entry in leftovers:
        name = entry["member"]
        items.append({"kind": "uncovered", "member": name, "seq": entry["seq"],
                      "text": "@%s's confirmed report left %d item(s) uncovered that nobody has settled: %s. %s" % (
                          name, len(entry["items"]), leftover_list(open_leftovers(name, members, posts)), LEFTOVER_HOW % ((name, entry["seq"]) * 2))})
    # A writer's own READY, which no `confirm` has taken yet: nobody holds what it left, and no candidate is prepared.
    for name, seq, undecided in unsettled(members, posts, ready):
        if undecided and not open_leftovers(name, members, posts):
            # One stopped at its context finishes nothing: told to `replace` it and to `confirm` too, the coordinator did both.
            is_stopped = heavy(name, members[name], posts, policy)
            first = ("`replace` gives all of it to the successor, and then no `confirm` is needed. Without a successor: "
                     if is_stopped else "")
            last = "" if is_stopped else "; or @%s finishes it and reports again with --uncovered='[]'" % name
            items.append({"kind": "uncovered", "member": name, "seq": seq,
                          "text": "@%s's READY #%d left %d part(s) uncovered that no member holds, and no candidate is prepared "
                                  "meanwhile: %s. %s%s (the candidate then goes ahead without it, and its goal stays open)%s" % (
                                      name, seq, len(undecided), leftover_list(undecided), first,
                                      LEFTOVER_HOW % ((name, seq) * 2), last)})
    # Whose agent the engine could start now: a member that never began is a delivery route only for one of these, and
    # the wake rules read the same answer (see `can_receive_turn`).
    startable = set()
    over = limit_errors(state) if policy_of(state)["auto_spawn"] == "on" else []
    for name, member in team.items():  # briefed, but no agent: a spawn that never happened or was cut off
        owed = unwoken_of(name, members, posts)
        if not member.get("id") and owed and runnable(name, members, posts, ready, held):
            startable.add(name)
            by_hooks = hooks_start(state, name, verifier_due(member, table_of(d) if d is not None else None, ready))
            # The hooks try once for a brief. A try that failed leaves the start to the coordinator until a new one comes.
            failed = by_hooks and member.get("start_failed") == owed[0]
            items.append({"kind": "unstarted", "member": name, "seq": owed[0],
                          "text": "@%s has a brief and no agent. The hooks start it (auto_spawn=on): start it with Agent "
                                  "only when a wake asks you to" % name if by_hooks and not failed else
                                  "@%s has a brief and no agent, and the roster is over the run's limits: %s. Retire a member or raise the limit first, "
                                  "then the start is made" % (name, "; ".join(over)) if over else
                                  "@%s has a brief and no agent%s. Start it once with Agent%s; the hooks record its id "
                                  "(run member %s id=<agent id> only if status still shows none)" % (
                                      name, ", and the hooks could not start it" if failed else "",
                                      ', effort: "%s"' % call_effort(member) if call_effort(member) else "", name),
                          **({"start": "failed" if failed else "hooks"} if by_hooks else {})})
    awake = [name for name, member in team.items() if not member.get("paused")]  # a paused member is woken by nobody
    for name in awake:
        if unreachable(name, members, posts):
            items.append({"kind": "unreachable", "member": name, "seq": unwoken_of(name, members, posts)[-1],
                          "text": "@%s could not be woken after %d attempts. Retry it or replace it" % (name, WAKE_ATTEMPTS)})
    for name in awake:
        if ignored(name, members, posts):
            items.append({"kind": "ignored", "member": name, "seq": unread_of(name, members, posts)[-1],
                          "text": "@%s was woken %d times and has not read its mentions. Run retry %s, or replace it" % (name, WAKE_ATTEMPTS, name)})
    for name, member in team.items():
        if name in ready:
            continue
        for dep in unmet(member, members, ready):
            why = upstream_block(dep, member, members, posts, ready, held)
            if why:
                last = [p["seq"] for p in posts if p["agent"] == dep]
                items.append({"kind": "blocked", "member": name, "seq": last[-1] if last else 0,
                              "text": "@%s waits for @%s, which %s" % (name, dep, why)})
    def passed(post):  # a partial candidate's pass is not the run's
        return verdict_word(post) == "VERIFIED" and not post.get("partial")

    verified = [p for p in posts if passed(p)]
    candidate, outdated = None, None
    if d is not None:
        try:
            with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                candidate = json.load(f)
        except (OSError, ValueError):
            pass
    if (isinstance(candidate, dict) and candidate.get("verified_by") and not candidate.get("accepted")
            and not candidate.get("partial") and not state.get("closed")):
        # A pass on the table is judged as acceptance judges it, not by the posts after it. Seen in an audit: a
        # follow-up worker's READY that changed no file was called stale, and a file edited with no report was not.
        outdated = recent_stale_pass(d, candidate, len(posts))
        if outdated:
            items.append({"kind": "stale", "member": candidate["verified_by"], "seq": verified[-1]["seq"] if verified else 0,
                          "text": "The pass of candidate %s no longer holds: %s" % (candidate.get("candidate"), outdated)})
    elif verified and verified[-1]["seq"] > state.get("accepted_seq", 0):
        changed = [p for p in posts if p["seq"] > verified[-1]["seq"] and p.get("kind") in {"ready", "revise"}
                   and members.get(p.get("subject", p["agent"]), {}).get("consult") != "1"]
        if changed:
            subj = changed[0].get("subject", changed[0]["agent"])
            items.append({"kind": "stale", "member": verified[-1]["agent"], "seq": verified[-1]["seq"],
                          "text": "VERIFIED (#%d) is older than @%s's change (#%d)" % (verified[-1]["seq"], subj, changed[0]["seq"])})
    for name, post in ready.items():  # a trial merge `ready` ran, while both reports it compared are current
        for peer, clash in post.get("conflicts", {}).items():
            if ready.get(peer, {}).get("seq") == clash["seq"]:
                items.append({"kind": "conflict", "member": name, "seq": post["seq"],
                              "text": "@%s's commit and @%s's (#%d) both change %s, so merging them will conflict. "
                                      "Have them agree who changes what" % (name, peer, clash["seq"], ", ".join(clash["files"]))})
    if (checks := checks_item(d, state)):
        items.append(checks)
    if (gate := gate_item(d, state, posts)):
        items.append(gate)
    owed = state.get("owed_dispatch")
    # One owed to a verifier's successor (`queued`) has a waiter starting, or started again by the next command.
    starting = isinstance(owed, dict) and time.time() - owed.get("queued", 0) < 2 * QUEUED_STALE_S
    if isinstance(owed, dict) and (owed.get("failed") or (d is not None and not starting and not waiter_running(d))):
        items.append({"kind": "dispatch", "member": COORDINATOR, "seq": 0,
                      "text": "The planned candidate was never prepared: %s. Run dispatch to prepare it now" % (
                          owed.get("failed") or "the background step that waits for the verification lock ended before "
                          "the lock was free")})
    closed = bool(state.get("closed"))
    is_accepted = isinstance(candidate, dict) and bool(candidate.get("accepted"))
    # A project that is no Git work tree and holds none the candidate changed has no commit to wait for.
    is_landed = is_accepted and bool(landed_commit(candidate) or not commit_follows(d, candidate))
    holds = not any(item["kind"] == "stale" for item in items) and not (closed and isinstance(candidate, dict) and candidate.get("stale"))
    goals = goals_view(state, posts, ready, candidate, holds, is_landed)
    # A goal no member owns moves only by a command, and nothing ever asked for one (seen 2026-12-24: "tests pass" sat
    # at todo beside the passed checks, and the run paused at 2 of 6). Asked once the work is in: a candidate accepted,
    # or every worker reported in a run that prepared none. By the goal's fields, never by what a post says was done.
    is_reported = all(name in ready for name, member in team.items()
                      if member.get("role", "worker") == "worker" and member.get("consult") != "1" and not member.get("killed"))
    for goal in unowned_goals(goals) if (is_accepted or (candidate is None and is_reported and ready)) and not closed else ():
        items.append({"kind": "goal", "member": COORDINATOR, "seq": 0,
                      "text": "No member owns goal %s (%s), so only a command says where it stands. Record it: `goals "
                              "done=%s:<what shows it>` once it is done, or `goals open=%s:<reason>` when it is left for "
                              "later" % (goal["id"], goal["label"], goal["id"], goal["id"])})
    finished = finished_view(state, posts, items, goals, ready, candidate, has_pending_milestones(state), startable)
    if closed:  # a finished run asks for nothing: what was left open is history
        items, asked = [], {}
    view = {name: {"type": kind_of(member), "model": model_of(member), "effort": effort_of(member),
                   "depends": dependencies(member), "owns": member.get("owns", ""),
                   "ready": name in ready, "owes": "" if closed else owed_again(name, members, ready, lapsed),
                   "blocked_on": [] if closed or name in ready or member.get("killed") else unmet(member, members, ready),
                   "asked": asked.get(name, 0), "unreachable": not closed and name in awake and unreachable(name, members, posts),
                   "paused": bool(member.get("paused")), "heavy": not closed and heavy(name, member, posts, policy_of(state))}
            for name, member in members.items() if name != COORDINATOR}
    # Counted over the whole journal: the pane reads only the newest posts of a board past its read limit.
    sent, unread, through = {}, {}, {}
    for post in posts:
        sent[post["agent"]] = sent.get(post["agent"], 0) + 1
        for name in post.get("to", []):
            seen = members[name].get("last_read_seq") if isinstance(members.get(name), dict) else None
            if isinstance(seen, int) and post["seq"] > seen:
                unread[name] = unread.get(name, 0) + 1
                through[name] = post["seq"]
    # `unread_through` is each one's newest unread post: the pane prompts the coordinator for one older than its tail.
    gates = [] if closed or not gate_on(state) else [
        {"member": name, "seq": g["seq"], "commit": g["commit"], "state": g["state"],
         "token": g["token"], "queued": g.get("queued"), "started": g.get("started")}
        for name in open_gates(state, posts, live_only=True) for g in [members[name]["gate"]]]
    policy = policy_of(state)
    # One read of the candidate table: it names both the candidate waiting to be accepted and how it lands, which is
    # what the next line says (a shared candidate is committed after the accept, an isolated one is already in).
    last_table = table_of(d) if d is not None else None
    last_cand = (last_table or {}).get("candidate")
    cand_table = None if closed else last_table
    rta = None if cand_table is None else ready_to_accept(d, posts, cand_table, policy, members)
    coord_seen = (members.get(COORDINATOR) or {}).get("last_read_seq", 0)
    coord_wake = None
    wake_policy = dict(policy, accept=accept_policy(state))  # a started milestone may narrow accept; the report keeps the run's
    # What a post's wake decision reads besides the post: a milestone started is a plan the rework routes through, and a
    # member registered in the author's place that the post addressed carries the piece the author leaves uncovered:
    # one wake the coordinator need not take.
    plan_standing = any(isinstance(m, dict) and m.get("stage") == "started" for m in state.get("milestones") or [])
    suppressed = []
    for post in reversed(posts):
        if post["seq"] <= coord_seen:
            break
        author = members.get(post.get("agent")) or {}
        successor_now, rejects_now = (ready_successor(post, members, startable),
                                      rejects_ready(post, members, startable))
        occasion = {"on": "post", "post": post,
                    "consult": author.get("consult") == "1",
                    "ceiling": bool(author.get("ceiling")),
                    "plan": plan_standing,
                    "successor": successor_now, "rejects_ready": rejects_now,
                    "policy": wake_policy}
        trig = wakes_coordinator(occasion)
        if trig:
            coord_wake = {"seq": post["seq"], "trigger": trig}
            break
        # What the diet held back, for the ledger: the same decision with the suppressions out of the way. A wake nobody
        # measures is a saving nobody can weigh, so each one is one event line (see `record_suppressed`).
        why = suppression_of(occasion, successor_now, rejects_now)
        if why:
            suppressed.append((post["seq"], why))
    record_suppressed(d, suppressed, coord_seen)
    check_now = check_view(d, state)
    has_claim = any(isinstance(m.get("wake_claim"), dict) and m["wake_claim"].get("until", 0) > time.time()
                    for m in members.values())
    # A run whose last candidate landed, with no post since and nothing asked of anyone, is done and open for a
    # follow-up: it waits on the user, and no wake unblocks that. Seen 2026-12-07: an idle wake cost 59k tokens.
    # Its own landing posts are no follow-up (unread, they are an item), and an item that asks nothing of anyone keeps
    # no run awake: either cost the idle wake this rule removes (seen 2026-12-10, on every accept=user landing).
    # A shared candidate's acceptance lands in the checkout uncommitted: `land` posted the command, and until the commit
    # is made the run is neither at rest nor quiet — the next line names the commit rather than a run asleep on it.
    # A project that is no Git work tree has no commit to make: verify.py would refuse the one the step named.
    commit_owed = (cand_table or {}).get("candidate") if (
        isinstance(cand_table, dict) and cand_table.get("accepted") and not cand_table.get("landed")
        and cand_table.get("mode") == "shared" and commit_follows(d, cand_table)) else None
    # The merge of a push target that moved, owed once the candidate is committed (verify.py writes `owed`): refused
    # while a member is at work, so the run does not rest on it and the next wake names it.
    merge_owed = None if state.get("closed") else target_owed(d)  # a closed run owes nothing: the record stays as history
    rests = not commit_owed and not merge_owed and not [item for item in items if item["kind"] not in INFORMATIONAL] and resting(d, state, posts)
    # A run nothing is left to do in, every member's report on the board, is done too though nothing landed: the idle
    # wake would ask its coordinator to find work there is none of. Seen 2026-12-19: two seconds after the last
    # investigator's report, a wake ran `board pause` and nothing else.
    done = idle_complete(state, posts, items, bool(landed_commit(candidate)))
    # A hold is a decision somebody is asked for, as a paused run is: with nothing else to do, no wake settles it.
    asks = [item for item in items if item["kind"] not in INFORMATIONAL]
    waits_on_hold = bool(asks) and all(item["kind"] == "member_paused" and item.get("paused_by") == "pause" for item in asks)
    if (closed or state.get("paused") or waits_on_hold or rta is not None or has_claim or bool(gates) or rests or done or commit_owed
            or (d is not None and (waiter_running(d) or checks_running(d)
                                   or any(gate_waiter_running(d, n) for n, m in members.items()
                                          if n != COORDINATOR and isinstance(m, dict) and not m.get("killed"))
                                   # Last: it asks Git for the checkout's folder, and only when all else is quiet.
                                   or verification_running(d)))):
        quiet = None
    else:
        last_seq = posts[-1]["seq"] if posts else 0
        cand_id = check_now["candidate"] if isinstance(check_now, dict) else ""
        check_state = check_now["state"] if isinstance(check_now, dict) else ""
        quiet = {"key": "%d:%s:%s" % (last_seq, cand_id, check_state),
                 "waiting_on": sorted({item["kind"] for item in items}) + [
                     "what @%s's report #%d left uncovered (settle it with confirm)" % gap for gap in unaddressed_gaps(members, posts) if gap[1]]}
    report = {"items": items, "members": view, "sent": sent, "unread": unread, "unread_through": through,
              "check": check_now, "gates": gates, "policy": policy, "ready_to_accept": rta,
              "coordinator_wake": coord_wake, "quiet": quiet, "resting": bool(rests),
              # The newest report of a run with nothing left to do and nothing to land: its leader is told once for each.
              "ended": newest_report(posts) if done else None,
              "approved": dict(state.get("approved") or {}), "closed_by": state.get("closed_by"),
              "accept": wake_policy["accept"],
              "commit_owed": commit_owed,
              "merge_owed": merge_owed,
              # The candidate whose checks, verdict, accept or commit is due: a coordinator is not replaced meanwhile. None once its pass no longer holds.
              "landing": commit_owed or (None if closed or outdated else landing_candidate(cand_table, ready, posts)),
              # What the run's result does not cover, by field: the leader's wake at the landing carries it, and at the
              # close. `landed` is the candidate that landed: a shared checkout's commit writes no post that says so.
              "left_open": {"uncovered": leftovers, **pass_coverage(posts, last_cand),
                            "landed": last_cand if not closed and landed_commit(last_table) and not has_pending_milestones(state) else None},
              # Where the task stands, for the person: each goal's state, the work that is in the project, and the end of
              # a run that has nothing to put there.
              "goals": goals, "landed": landed_view(state, posts, candidate, is_landed, has_pending_milestones(state), startable),
              "finished": finished,
              "candidate_mode": (cand_table or {}).get("mode") if rta else None,
              # Whether a shared candidate's commit exists to be made: a project that is no Git repository lands it
              # another way, so the step below must not promise one.
              "repository": commit_follows(d) if rta else None}
    # The one line a wake lands as: what to do next, from the items just built (the pane and the carried page read it).
    report["next_action"] = next_action(report)
    return report


# What each attention item asks the coordinator to do, in one line: what a wake lands as a decision instead of a page
# to read. `{where}` is the post or the item the reason points at. Mirrors hooks/text.ts NEXT_ACTIONS is not needed:
# the line is the board's, carried in `attention --json` and in the attention block a read prints.
NEXT_ACTIONS = {
    "paused": "settle why the run is paused and resume it ({where})",
    "question": "answer the question at {where}, or take it to the user",
    "unread": "read the board from {where} and act on it",
    "review": "rule on the report at {where}",
    "uncovered": "settle what the report at {where} left uncovered",
    "rework": "decide whether the rework at {where} goes on",
    "dispute": "rule on the disputed finding at {where}",
    "loop": "stop the member looping at {where}",
    "member_paused": "resume the member {where} names, or report it",
    "unstarted": "start the member {where} names",
    "unreachable": "reach the member {where} names",
    "ignored": "get the member {where} names to read its posts",
    "blocked": "unblock the wait at {where}",
    "stale": "have the candidate re-verified ({where} is the pass)",
    "conflict": "have the writers agree who changes what ({where})",
    "checks": "clear the candidate's checks, which ended with nothing to judge ({where})",
    "gate": "have the gate's member report READY again ({where})",
    "dispatch": "run dispatch to prepare the planned candidate",
    "goal": "give the goal nobody owns to a member, or record where it stands",
}


def accept_step(report, candidate):
    """What accepting CANDIDATE takes, from the report's effective acceptance policy, its approvals and how the
    candidate lands: the user's word first when accepting is theirs and none is recorded for this candidate, since the
    verify would be refused and name no step; then the commit a shared candidate still needs, its work lying in the
    checkout uncommitted until it is made, where an isolated one is in the checkout once accepted. `accept` is the
    stricter of the run's policy and a started milestone's (see `attention`)."""
    asked = report.get("accept", (report.get("policy") or {}).get("accept"))
    approved = report.get("approved") if isinstance(report.get("approved"), dict) else {}
    if asked == "user" and approved.get("accept") != candidate:
        return "ask the user to approve candidate %s with /swarm-approve accept, then accept it" % candidate
    if report.get("candidate_mode") == "shared" and report.get("repository") is False:
        return ("accept candidate %s with verify and land it as its accept prints: this project is no Git repository, "
                "so no commit follows" % candidate)
    if report.get("candidate_mode") == "shared":
        return ("accept candidate %s with verify, then commit it by each command its accept prints: a shared candidate "
                "lands on that commit, or on one in each repository its project folder holds" % candidate)
    return "accept candidate %s with verify, then report it landed" % candidate


def next_action(report):
    """The one line saying what the coordinator does next: the candidate waiting on its acceptance, else the first item
    that asks somebody to move (the two that only tell of a state ask nothing), else nothing.

    Written from the report's structured items alone, so a wake that still lands carries a decision and not a re-read."""
    ready = report.get("ready_to_accept")
    if ready:
        return {"kind": "accept", "member": COORDINATOR, "seq": 0, "text": accept_step(report, ready)}
    asking = [one for one in report.get("items") or [] if one.get("kind") not in INFORMATIONAL]
    item = next((one for one in asking if one.get("start") != "hooks"), None)
    if item is None:
        owed = report.get("commit_owed")
        if owed:
            return {"kind": "commit", "member": COORDINATOR, "seq": 0,
                    "text": "commit the accepted candidate %s by each command its acceptance printed (accept again "
                            "prints what is left): the checkout holds it uncommitted until then" % owed}
        if report.get("merge_owed"):
            return {"kind": "merge", "member": COORDINATOR, "seq": 0,
                    "text": "the push target moved: once no member is at work, merge it into the landed candidate %s "
                            "with verify.py merge (commit again prints the command)" % report["merge_owed"]}
        if asking:
            return {"kind": "none", "member": COORDINATOR, "seq": 0, "text": "nothing needs you: the hooks start the members that can act"}
        return {"kind": "none", "member": COORDINATOR, "seq": 0, "text": "nothing needs you: the board is read and the run rests"}
    seq = item.get("seq") or 0
    who = str(item.get("member") or COORDINATOR)
    # A post is named by its number alone: the member an item names is the one it is about, which is not always the one
    # that wrote the post — a verifier's verdict, a check's refusal and a member's dispute all name somebody else.
    where = "post #%d" % seq if seq else "@" + who
    return {"kind": item["kind"], "member": item.get("member"), "seq": seq,
            "text": NEXT_ACTIONS.get(item["kind"], "settle {where}").replace("{where}", where)}


def next_action_text(report):
    """The `next:` line a read's attention block ends with, and nothing when no item asks anybody to move."""
    action = report["next_action"]
    return "" if action["kind"] == "none" else "next: " + action["text"]


def checks_wait(state, posts, d, report=None):
    """The line that tells the leader of an agent's run that its checks run and when the coordinator is next due, "" at
    any other time. Seen 2026-12-25: two READYs left for the coordinator's next turn, as they should be, read as a
    stalled run, and the leader woke it by hand."""
    if not led_by_agent(state) or state.get("closed") or state.get("paused") or not checks_running(d):
        return ""
    check = check_view(d, state)
    if not check or check["state"] not in LIVE_CHECK:
        return ""
    since = check["started"] or check["queued"]
    clock = " since %s" % time.strftime("%H:%M", time.localtime(since)) if isinstance(since, (int, float)) else ""
    due = (report or attention(state, posts, d))["coordinator_wake"]
    if due:
        # The hooks' ROUTINE_GRACE_MS (register.tsx): the board does not know which posts they call routine.
        after = "@coordinator is due for #%d: at once, or within ten minutes when that is a routine report." % due["seq"]
    else:
        waiting = unread_of(COORDINATOR, state["members"], posts)
        held = "; until then %s for its next turn, as intended" % (
            "post #%d waits" % waiting[0] if len(waiting) == 1 else
            "%d posts from #%d on wait" % (len(waiting), waiting[0])) if waiting else ""
        after = ("@coordinator is next due when they end in a failure no one worker owns, or at the verifier's verdict"
                 "%s. The run is not stalled: do not nudge it." % held)
    return "Checks of candidate %s are %s%s. %s" % (check["candidate"], check["state"], clock, after)


def attention_text(report):
    lines = ["[%s] %s%s" % (item["kind"], "#%d " % item["seq"] if item["seq"] else "", item["text"]) for item in report["items"]]
    tail = "%d item(s) need attention; `show --post=N` prints one post" % len(lines) if lines else "nothing needs attention"
    next_line = next_action_text(report)
    return "\n".join([*lines, tail] + ([next_line] if next_line else []))
