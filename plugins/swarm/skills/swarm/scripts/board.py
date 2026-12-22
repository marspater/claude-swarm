#!/usr/bin/env python3
"""Shared message board for a swarm: numbered posts, @mentions, unread cursors.

usage: board.py DIR init TITLE [detached_checks=on|off]  prints the run folder it created; use that as DIR from then on. The plan's checks run detached, outside every turn, unless off
       board.py DIR member NAME [key=value ...]   add or update (role= profile= writes= consult= group= depends= after= owns= paths= model= effort= size=<s|m|l> id= isolated= budget=<tokens> or budget=+<tokens> to add to the one in force, killed=1 why=<reason it was retired>, after_checks=1|0 on a verifier: start it only once the detached checks pass, or at the last READY; unset follows the run's policy)
       board.py DIR limit [--raise] [key=value ...]  set run limits (--raise to raise or lift the budget): max_workers= max_members= budget=<tokens> (budget=+<tokens> adds to the saved one) member_budget=<tokens> <model>=<types>, and detached_checks=on|off (no --raise: where the checks run, from the next candidate on)
       board.py DIR checks                        run the detached checks of the candidate on the table again, once they ended timeout or infrastructure; checks --owed is the waiter that runs them, which nobody types
       board.py DIR event KIND [JSON]                   add a line to the run's debug log, events.jsonl (the hooks' own)
       board.py DIR plan                          the team as a table: type, model, effort, dependencies, ownership
       board.py DIR attention [--json]            what needs someone: a paused run or member, unread posts, unanswered questions, findings to review, rework, disputed findings, heavy spend, loops, unstarted, unreachable, ignoring or blocked members, stale verification, conflicting commits
       board.py DIR retry NAME                    let delivery try an unreachable or unresponsive member again
       board.py DIR replace OLD NEW [key=value ...]  retire OLD and register NEW with its brief, dependencies and history
       board.py DIR post FROM --ask|--no-ask [--re=N[,N]] [--handback] [--brief=NAME[,NAME]] [TEXT]  TEXT from stdin when omitted; --brief=NAME[,NAME] marks the coordinator's brief for each member named (a group or all for its members; several make a shared brief), the one thing that makes a post a brief; @all, @group, @verifiers and @dependents (of FROM) reach several. --ask when it asks its recipients something, --no-ask when not (one is required); --re names the posts it answers, and only it settles a question; --handback marks the post as FROM's closing report (a paused member's own, or the hooks' for it; no other action takes it)
       board.py DIR read ME                       print posts ME has not read, mark them read: posts that mention ME, and the current READYs ME works from, in full; others as one line
       board.py DIR read ME --all                 the same, every post in full
       board.py DIR read ME --headers             the same, every post as one line
       board.py DIR read ME --max-bytes=N          page the unread output without consuming the next unread post; a post longer than a page is cut and names the show command that prints it whole
       board.py DIR read coordinator --attention  the same, then what attention prints once nothing unread is left
       board.py DIR read coordinator --peek       print what the read would print and mark nothing, then a last line "peeked through=N new=E remaining=R": the post that read would mark read through, the new posts it showed, those left for the next page
       board.py DIR read coordinator --through=N  the read of the posts up to #N alone, never paged (--max-bytes is ignored): a peek's page marked read as reading it would have marked it (the hooks' wake that carries the posts)
       board.py DIR show [NAME | --post=N [--json]]  print history, optionally for one member or post; marks nothing
       board.py DIR verdict NAME [--re=N[,N]]     a verifier's verdict, a JSON object on stdin (--re names the posts it answers; a verdict never asks): {"outcome": "pass"|"fail"|"blocked", "candidate": ID, "rejects": [worker...], "findings": [{"id", "revision", "status": "open"|"resolved", "evidence", "cause"}], "rulings": {"F1": "resolved"|"open"}, "note": TEXT}; a finding with no id is new, the board numbers it, and it names its root cause: compile, unit, integration, seam, hygiene, spec-miss, design, review or infra (one raised again keeps its own)
       board.py DIR ready NAME [--ask|--no-ask] [--re=N[,N]] [COMMIT|HEAD] [--answers=JSON] [--declare=KIND:TARGET ...] [--uncovered=JSON]  record readiness and tell the coordinator, the dependents it lets start, and the verifiers once every worker is ready; HEAD is the checkout's own commit. --answers answers each open finding, {"F1": {"status": "fixed"|"disputed", "evidence": TEXT}}; --declare takes rewrite:<path>, reformat:<path>, newline:<path> or removed:<symbol>, as prepare's --allow; --uncovered lists what the report left out (["x"], or [] for nothing), required of a member stopped at the context ceiling and of its successor; a COMMIT may change only files the member's paths= cover and no other writer claims
       board.py DIR sync NAME [--check-only]      from NAME's checkout, merge the READY commits of its dependencies that HEAD lacks; --check-only lists them
       board.py DIR confirm NAME SEQ              accept an investigator finding and release its dependents
       board.py DIR revise NAME --ask|--no-ask [--re=N[,N]] [REASON]  withdraw readiness before starting a fix
       board.py DIR wake                          list pending wakes, including the post sequence
       board.py DIR claim NAME ID SEQ             claim delivery through SEQ and print its token
       board.py DIR woke NAME SEQ TOKEN           acknowledge a successful delivery
       board.py DIR unclaim NAME SEQ TOKEN        give back a claim nothing was sent for: it counts as no failed attempt
       board.py DIR rearm TURN_MS ID...           after agent ID's turn of TURN_MS: wake it again for mentions it left unread
       board.py DIR pause [REASON]                 pause automation while awaiting a decision
       board.py DIR resume [NAME | --budget]       resume automation, or one member its own token budget paused; --budget lifts only a pause the budget set
       board.py DIR milestone NAME| --next ...     define or update a milestone, or start the next milestone after compaction (--binding=KEY: only while that conversation holds the run)
       board.py DIR handover NAME                  write a handover record for NAME, reading optional {"dead_ends": [...]} on stdin
       board.py DIR bind KEY                       bind this run to a private lookup key
       board.py .swarm restore KEY                 find the run for a private lookup key
       board.py .swarm adopt KEY NAME [HINT]       bind the one open run that has member NAME; exit 3 when ambiguous, 4 when an open run lacks it, 5 when HINT names an ineligible run
       board.py .swarm locate KEY NAME [HINT]      find the one open run that has member NAME without binding it
       board.py .swarm agent-run KEY ID [ADDRESS]  find the run owning agent ID, or the address it was started under
       board.py DIR started NAME ID EXPECTED [isolated=0|1]  record a started agent's ID if it matches EXPECTED
       board.py DIR close [--partial=REASON]      mark the run finished; --partial ends it with a scope left unfinished at the context ceiling
       board.py DIR kill [REASON]                 end the run now, whatever its state: retire every member, close it, post SHUTDOWN
       board.py DIR account TURN_HASH ACTOR_KEY TOKENS  record a completed turn once (a turn's end report, what no step of it reported, ends with end=1)
       board.py DIR status                        members, unread counts, who mentioned whom
       board.py DIR export [--out=PATH]           write a Markdown report of the run (default DIR/summary.md; PATH stays inside the project or run) and print its path
       board.py .swarm stats [--runs=N] [--json]  one row per run, archived ones too, newest first: tokens by role and by wake, coordinator context at the first dispatch, failed verdicts, ceiling stops, compactions, refusals, elapsed time, tokens per accepted milestone and rework rate, then each member's context ledger (wakes, cold wakes, peak and mean held context, the tokens cold wakes read again), the peak-context distribution a cap is set under, and the run's cold steps by the band of context they re-read; --json adds each run's finding causes, coordinator turns (decided, relayed, noop, by wake), candidates, verifier starts, seconds from the last READY to each verdict, replaced members, widened claims, handovers, reconstruction, workers and policy; reads only, takes no lock, is no board tool
       board.py .swarm prune [--days=N] [--dry-run]  remove integration checkouts no candidate needs, archive closed runs idle for N days (default 14)
       board.py DIR tail [BYTES]                  the newest whole posts of board.jsonl within BYTES (default 3000000), raw

`init` takes <project>/.swarm/<name> and creates <project>/.swarm/<name>-<timestamp>, so every
run has its own folder. A run folder holds board.jsonl, one {"seq","agent","text","time","to"}
per line (a coordinator's brief adds "brief", the member it is for, from 0.4.13 on; every post of 0.4.12 on
"ask", and "re" when it answers posts; a member's closing report "handback": true), and members.json: {"title","closed","killed","binding","limits","usage","accepted_seq","pending_post","members":{name:{role,group,model,id,
last_read_seq,last_nudged_seq,wake_claim,told,killed,replaced_by,retired_at,stood,after,budget,paused,synced_deps,start,tested,
delivered,clipped,generation,last_step_at,predecessor_commit,handed_over}}}; a retired member's "stood" is the commit that counted as READY when it left; a verifier's "tested" is the
candidate it is testing and has posted no verdict on, and "delivered" the current READY posts it works from that
`read` has shown it in full ("clipped" those it could show only in part); "ceiling" marks a read-only member or a verifier whose
context reached its stop, and "why" says why a member was retired. "generation" is how many replacements back a member is: 0
for one started under its own name, and one more for each `replace` that made it a successor (a roster from before 0.8.0
has none, and reads as 0). "last_step_at" is the UTC epoch second of the member's last charged step, which tells a wake
that found its prompt cache warm from one that found it cold. "predecessor_commit" is the commit a successor builds on, and
"handed_over" on a retired member why the engine itself replaced it (`handover_due`). A run's "policy" {"detached_checks": "on"|"off", "compact_at": TOKENS|"", ...} says where the plan's checks run (no policy, as before 0.5.0, is off),
a candidate's "check" in verification.json is their outcome). A run's "killed" is the reason `kill` closed it, and
"partial" {"reason","gaps":[[name,seq]]} what `close --partial` closed it with. A verdict records "outcome", "candidate",
"rejects", "raised" [{id,evidence,revision,cause}], "rulings" {id: resolved|open}, "findings" (the ids it gave), and a fail "survived"
[[id,owner]], the ids its owner answered fixed that it keeps open, and "paused_run" when it paused the run. A READY records
"answers" {id: {status, evidence}} and "declares" ["KIND: target"]; one with a commit records "revision",
and "base" and "except": the files the reporter's own work changes are those `git diff BASE...REVISION` names that
REVISION also holds otherwise than each of EXCEPT. BASE is never before the run's "start", the project's HEAD at `init`.
"""
import contextlib
import datetime
import hashlib
import fcntl  # ponytail: POSIX only; swap in msvcrt.locking if Windows support is needed
import json
import math
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import uuid
from collections import Counter

# The late `import verify` would otherwise write __pycache__ into the plugin folder, which may be read-only.
sys.dont_write_bytecode = True
from common import atomic_write, clean_env, git, path_covers  # noqa: E402

# @name at a word start; an email or a path (a@b.com, pkg/@scope) is not a mention
MENTION = re.compile(r"(?<![A-Za-z0-9_.@/])@([A-Za-z][A-Za-z0-9_-]*)")
# A post's author named as its source: a citing word, the name, then the post's number. Mirrored in hooks/text.ts, whose
# `\b` and case folding are ASCII: so are these ("éper @a #5" cites, "ſee @a #5" does not).
# "and" or a comma only carries a citation on ("per @a #5 and @b #6"): between two addressees it cites nothing.
_CITE = r"@[A-Za-z][A-Za-z0-9_-]*(?:['’]s)?[ \t]*\(?(?:(?:posts?|in)[ \t]+)?#[0-9]+\)?"
CITED = re.compile(r"(?:\b(?:from|per|see|by|in|of|via|cf\.?)[ \t]+|\()%s(?:[ \t]*(?:,|and|&)[ \t]*%s)*" % (_CITE, _CITE), re.IGNORECASE | re.ASCII)
NAME = re.compile(r"[a-z](?:[a-z0-9_-]*[a-z0-9])?")  # ends in a letter or digit: "@name-" in prose is @name
COORDINATOR = "coordinator"
VERIFICATION_FILE = "verification.json"  # the candidate on the table, in a run folder
BRIEF_FLAG = "--brief="
GATE_FLAG = "--gate="
NEEDS_FLAG = "--needs="
SWARM_DIR = ".swarm"  # the project folder that holds every run
LOCK_FILE = ".lock"
VERIFY_SCRIPT = "verify.py"
SEE_POST = "see the post"
FAILED_IN_A_ROW = "@%s failed verification %d times in a row"
HANDOVER_USAGE = 'handover reads {"dead_ends": ["what was tried and failed", ...]} on stdin'
WAKE_LEASE_SECONDS = 15
WAKE_ATTEMPTS = 3
REWORK_WARNING, REWORK_PAUSE = 2, 3  # failed verification cycles in a row
SPEND_FLOOR = 200_000  # a share of less says nothing about the run
SPEND_SHARE, PAIR_SHARE = 1 / 2, 3 / 4  # of the run's tokens with three or more members using any, of the pair's with two
# Spent by a worker or verifier without posting or reading: it is going round in circles. A step is one model response,
# so a long stretch of honest edits stays well under it. Each step re-reads the member's conversation, some 14,000
# charged tokens at 100,000 held, so the token count catches heavy spinning earlier too.
LOOP_STEPS, LOOP_TOKENS = 150, 750_000
AGENT_STATE = ("wake_claim", "last_nudged_seq", "told", "delivered", "clipped", "tested", "held", "last_step_at")  # what one agent read, was told, holds and last stepped: not its successor's
# No run is without a bound: one made with no budget named pauses here and the user is asked. Seen live: a run nobody
# had capped spent 7.8M tokens before the user looked. Five members on a task of a few files use about this much.
DEFAULT_BUDGET = 3_000_000
TURNS_KEPT = 2000
COMMIT = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
RUN_NAME = re.compile(r"[a-zA-Z0-9_.-]+-\d{8}-\d{6}x*")
BIND_KEY = re.compile(r"[a-f0-9]{64}")
# The first line says what a post is. Mentions before the word stay on that line: a word on line two is prose.
# ASCII word characters, as in MENTION and the pane's mirror: "@José READY" is no report to either.
REPORT_WORD = re.compile(r"^(?:@[\w-]+[ \t,:]*)*(READY|REVISE|BRIEF|SHUTDOWN|FINDING|VERIFIED|NOT (?:PASSED|VERIFIED))\b", re.ASCII)


def briefed(post):
    """The members POST briefs, [] when none (tests/parity.json `brief`, as a comma list). A post with `ask` by its fields:
    the `brief` `post --brief=NAME[,NAME]` sets, or, written by 0.4.12, the `addressed` its first line assigned. Legacy:
    a post written before 0.4.12 has no `ask`, so its wording is all there is to read: a first line led by BRIEF briefs
    its first @mention."""
    if "ask" in post:
        return [n for n in post["brief"].split(",") if n] if "brief" in post else list(post.get("addressed", []))
    head = post["text"].split("\n", 1)[0]
    word, first = REPORT_WORD.match(head), MENTION.search(head)
    return [first[1].lower()] if word and word[1] == "BRIEF" and first else []
# Code spans and URLs carry question marks that ask nothing, as do `name?: type` and `a?.b` left outside a span.
# What is taken out leaves a space: with nothing there, the words on either side would join into one.
# Blanks and line starts are JavaScript's, as the pane reads them: its \s has U+FEFF and lacks U+001C-U+001F and U+0085,
# and its ^ also follows a CR, U+2028 or U+2029.
_BLANK = re.compile("[\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")


# Every place unquoted() may act on: a backtick, a line's first character when it is a blank or a tilde (a fence,
# indented or not), and a word that runs into "://". The scan jumps between them, so plain text costs no Python step.
_QUOTE_START = re.compile("`|(?:^|(?<=[\n\r\u2028\u2029]))[ ~]|(?<![A-Za-z0-9_])[A-Za-z0-9_]+://")


def unquoted(text):
    """TEXT with code and URLs, where an @name or a ? is no mention and no question, each replaced by a space so the
    words on either side stay apart, as the pane's unquoted() does: a fence, a run of three or more backticks closed by
    a later run at least as long that stands alone on its line (indented three spaces at most, only blanks after it, as
    CommonMark closes one), or the same of tildes opening a line; a code span,
    closed by the next run of exactly its length on its line; a URL up to its trailing punctuation. A run nothing
    closes is plain text. One pass: the pattern this replaced rescanned the rest of the text per opener, seconds on one
    long run of backticks or tildes (S5852)."""
    n = len(text)

    def runs(ch):
        length = [0] * (n + 1)
        for j in range(n - 1, -1, -1):
            length[j] = length[j + 1] + 1 if text[j] == ch else 0
        return length
    ticks, tildes, spaces = runs("`"), runs("~"), runs(" ")

    breaks = "\n\r  "
    bare_tail = [True] * (n + 1)  # only blanks follow each place on its line
    for j in range(n - 1, -1, -1):
        bare_tail[j] = text[j] in breaks or (text[j] in " \t" and bare_tail[j + 1])

    def fence_at(j, marks):  # the run of MARKS opening the line at j
        line_start = j == 0 or text[j - 1] in breaks
        return marks[j + spaces[j]] if line_start and spaces[j] <= 3 else 0

    def closer_at(j, marks):  # that run when it may close a fence: `~~~ x` opens one, never closes it
        length = fence_at(j, marks)
        return length if length and bare_tail[j + spaces[j] + length] else 0
    # The longest closing run of ticks and of tildes at or after each place. And where the next run of each length starts
    # on the same line: a span closes only on a run of exactly its own length.
    ticks_later, tildes_later, span, same_length = [0] * (n + 1), [0] * (n + 1), [-1] * n, {}
    for j in range(n - 1, -1, -1):
        run = ticks[j] if j == 0 or text[j - 1] != "`" else 0
        ticks_later[j], tildes_later[j] = ticks_later[j + 1], tildes_later[j + 1]
        # closer_at inlined: a call per place was most of the scan on Python 3.8, and only a line's start can close.
        if (j == 0 or text[j - 1] in breaks) and spaces[j] <= 3:
            at = j + spaces[j]
            if ticks[at] > ticks_later[j] and bare_tail[at + ticks[at]]:
                ticks_later[j] = ticks[at]
            if tildes[at] > tildes_later[j] and bare_tail[at + tildes[at]]:
                tildes_later[j] = tildes[at]
        # A span ends with its line, whatever ends the line: \r and \r\n as \n. `a\rb` was once read as one span.
        if text[j] in breaks:
            same_length = {}
        if run:
            span[j] = same_length.get(run, -1)
            same_length[run] = j

    def opens(p, after):  # a run of backticks that opens a fence: it starts its line, and no backtick follows on it
        start = p
        while start > 0 and p - start <= 3 and text[start - 1] == " ":
            start -= 1
        if p - start > 3 or (start > 0 and text[start - 1] not in breaks):
            return False
        while after < n and text[after] not in breaks:
            if text[after] == "`":
                return False
            after += 1
        return True

    wordch = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")

    def word(c):
        return c in wordch

    def end_of(p):  # where the quote starting at P ends; -1, or -2 - the place to go on from
        if text[p] == "`":
            r = ticks[p]
            after = p + r
            # A run that opens no fence is a span when one closes on its line: `x ```a``` y` leaves a later fence alone.
            # With neither, it is still closed as a fence, as before: text that may be code stays hidden.
            if r >= 3 and ticks_later[after] >= r and (span[p] < 0 or opens(p, after)):
                close = after
                while closer_at(close, ticks) < r:
                    close += 1
                return close + spaces[close] + ticks[close + spaces[close]]
            return span[p] + r if span[p] >= 0 else -2 - after
        opener = fence_at(p, tildes)
        if opener >= 3:
            after = p + spaces[p] + opener
            if tildes_later[after] >= opener:
                close = after
                while closer_at(close, tildes) < opener:
                    close += 1
                return close + spaces[close] + tildes[close + spaces[close]]
        if word(text[p]) and (p == 0 or not word(text[p - 1])):
            stop = p
            while stop < n and word(text[stop]):
                stop += 1
            if not text.startswith("://", stop):
                return -2 - stop
            start = stop = stop + 3
            while stop < n and not _BLANK.match(text, stop):
                stop += 1
            kept = stop
            while kept > start and text[kept - 1] in "!)":  # "https://a.b?!" asks, as "https://a.b?" does; "?." does not
                kept -= 1
            kept = kept - 1 if kept > start and text[kept - 1] == "?" else stop
            while kept > start and text[kept - 1] in ".,;:!)":
                kept -= 1
            if stop > start:
                return max(kept, start + 1)
        return -1
    out, last, p = [], 0, 0
    while p < n:
        found = _QUOTE_START.search(text, p)
        if not found:
            break
        p = found.start()
        end = end_of(p)
        if end < 0:
            p = p + 1 if end == -1 else -2 - end
            continue
        out += [text[last:p], " "]
        p = last = end
    return "".join(out) + text[last:]
# `c ? a : b` asks nothing, and neither does `a ?? b`; "sure??" and "A? (Option A : yes)" do.
# One blank after the mark and one before the colon are enough to look for: the class between them takes any more,
# and a quantifier on each blank would backtrack cubically on a long run of spaces.
QUESTION = re.compile(r"(?<![ \t]\?)(?:(?<![ \t])\?|\?(?![ \t][^\n?]*[ \t]:))(?!\?|\.?[A-Za-z0-9_]|:)")
# An optional type named in prose asks nothing either: "inferred String? because", "takes Int?, so". A capitalised
# word with a lowercase letter, its mark followed by a word that carries the statement on. At a line's end, or
# before any other word, it still reads as a question: "may I edit ListView? it is outside my paths" asks.
# A default or a return type follows one too (`Int? = nil`, `String? -> Bool`), and so does "or nil". "or" alone,
# "if" and a closing parenthesis do not: "Swift? or Kotlin", "ListView? if yes I start" and "(is it ListView?)" ask.
OPTIONAL = re.compile(r"(?<![@A-Za-z0-9_])[A-Z][A-Z0-9_]*[a-z][A-Za-z0-9_]*\?"
                      r"(?=[ \t]+(?:because|since|so|and|but|as|is|was|are|were|in|at|on|by|for|from|to|with|not|nil|null|none)(?![A-Za-z0-9_])"
                      r"|[ \t]+or[ \t]+(?:nil|null|none)(?![A-Za-z0-9_])|[ \t]*(?:[,;\]>=]|->))")


# A clause that opens like a question keeps its optional type's mark: "May I edit ListView? and its tests too" asks.
# Each name and separator run ends where its class does, so a failed word backtracks into nothing.
# Blanks are spaces and tabs, as in OPTIONAL and the pane's mirror.
INTERROGATIVE = re.compile(r"[ \t]*(?![ \t])(?:@[A-Za-z0-9_-]+(?![A-Za-z0-9_-])[ \t,:]*(?![ \t,:]))*"
                           r"(?:may|can|could|should|shall|will|would|do|does|did|is|are|was|were|has|have|had"
                           r"|which|what|who|whom|whose|where|when|why|how)(?![A-Za-z0-9_])", re.IGNORECASE | re.ASCII)
# A clause ends at a question mark or a line's end, and at `.`, `:`, `;` or `!` only before a blank or a line's end:
# the dot in src/config.ts ends nothing.
STOP = re.compile(r"[.:;!](?=[ \t\n])|[?\n]")
# A question quoted whole on one line is somebody else's, told as part of a report: `the verifier posts "@w does it
# parse CRLF?"` asks nothing. Seen live: a finding's scenario quoted one, and the coordinator paid a turn to say so.
# A brief that tells its reader to run a command. After "run" or "execute" any command counts: one in a code span, or a
# bare one with a flag (`Run ls -la first`). After a looser verb only a known program in a code span does: "Read
# `src/a.ts`" and "use `parseDate`" order nothing. Neither does "Do not run `x`".
SHELL_ORDER = re.compile(
    r"\b(?:"
    r"(?:run|execute)[ \t]+(?:the[ \t]+)?(?:`([^`\n]+)`|([\w./-]+(?:[ \t]+[\w./-]+){0,2}[ \t]+--?[A-Za-z][\w-]*))"
    r"|(?:read|start with|use|call|check with)[ \t]+(?:the[ \t]+)?"
    r"`((?:git|python3?|bunx?|npm|npx|pnpm|yarn|pytest|make|cargo|go|xcodebuild|swift|sh|bash|zsh|\./)\b[^`\n]*)`)", re.I)
# A `gh` or `git` command in a code span after "with", "via" or "using" is an order, as only a shell gives its output:
# "read it with `gh issue view 1454`", "read the changes with `git diff`". After an opening bracket or a colon it must
# carry arguments, as a bare one there is as often a subject: "first (`gh issue list --state open`)" and "since 8 Nov:
# `git log --since=2026-11-08`" match, "Shared folder: `git commit` is refused" does not. Nor does a rule or a subject
# under another verb: "Do not use `git stash`", "Never `git push`", "why `git worktree add` fails". Seen live: three
# investigators briefed in those words reported "no shell" and skipped the duplicate check.
# Each blank run ends where a class that cannot be blank begins, so no long unclosed span is read twice.
SHELL_WITH = re.compile(r"\b(?:with|via|using)[ \t]+`((?:gh|git)[ \t]+[a-z][\w-]*(?:[ \t]+[^`\s][^`\n]*)?)`", re.I)
SHELL_SPAN = re.compile(r"(?:\([ \t]*|:[ \t]+)`((?:gh|git)[ \t]+[a-z][\w-]*[ \t]+[^`\s][^`\n]*)`", re.I)
# A command a prohibition names right before it is no order: "Avoid using `git log`", "Avoid: `git log -p`", "Do not
# read it with `git log`". The prohibition must end at the match, with only these words between: one anywhere else in
# the sentence ("If the tests do not pass, run `git diff`") leaves the order standing. Read from a short slice, so a
# long brief costs nothing more. Before a colon or a bracket only a verb may stand between: "do not read it: `git log
# -p` lists them" forbids something else and orders the command. A "not" that asks ("Why not run `git diff`?", "How
# about not reading it with `git log`?") or follows a comma, setting the command against an order before it ("Do it,
# not with `git log -p`"), forbids nothing.
# "Not" counts only after an auxiliary ("do not", "can't"), never in "no reason not to run" or "commit without"; "without"
# clears nothing. This rule reads wording and fails closed: an order read as a prohibition is the cost, so an unclear
# form stays refused. A negated "avoid" ("do not avoid running it with …") is an order, so it clears nothing.
NOT = (r"(?:(?<!\bwhy )(?<!\babout )\b(?:(?<![,;] )(?:(?<!\bnot )(?<!n't )(?<!\bnever )avoid(?:ing)?|never|nor)|cannot"
       r"|(?:do|does|did|must|should|shall|will|would|need|can|could|may|might) not)\b|n't)")
VERB = r"use|using|run|running|call|calling|execute|executing"
FORBIDDEN = re.compile(NOT + r"(?:[ \t]+(?:to|ever|%s|read|reading|start|starting|check|checking|it|them|any|the))*[ \t]*\Z" % VERB, re.I)
FORBIDDEN_ORDER = re.compile(NOT + r"(?:[ \t]+(?:to|ever))*[ \t]*\Z", re.I)
FORBIDDEN_SPAN = re.compile(NOT + r"(?:[ \t]+(?:%s))?[ \t]*\Z" % VERB, re.I)


def shell_order(text):
    """The first command TEXT orders run, or None. A lint that reads wording, as nothing structured says what a brief
    asks for. It fails closed: only a prohibition right before a command clears that command."""
    for pattern, forbids in ((SHELL_ORDER, FORBIDDEN_ORDER), (SHELL_WITH, FORBIDDEN), (SHELL_SPAN, FORBIDDEN_SPAN)):
        for order in pattern.finditer(text):
            # Blank runs as one space, so the one-space lookbehinds in NOT read "Why  not" as "Why not".
            if not forbids.search(re.sub(r"[ \t]+", " ", text[max(0, order.start() - 60):order.start()])):
                return order
    return None
# A question quoted whole on one line is somebody else's, told as part of a report: `the verifier posts "@w does it
# parse CRLF?"` asks nothing. Seen live: a finding's scenario quoted one, and the coordinator paid a turn to say so.
SPOKEN = re.compile(r'"[^"\n]*"')


def asks(text):
    """Whether TEXT asks something. Quotes go first: an optional type inside a code span is already gone."""
    # Whole spans are taken in order, so a closing quote never opens the next one.
    text = SPOKEN.sub(lambda span: " " if "?" in span[0] else span[0], unquoted(text))
    scanned, start = 0, 0

    def optional(m):
        # The clause starts after the last stop before the type. Each stretch is searched once, and a type's own mark
        # is a stop, so no clause is read twice: many types in a long text stay linear. The search ends at the type,
        # which opens with a letter, so a mark just before it is rightly no stop.
        nonlocal scanned, start
        for stop in STOP.finditer(text, scanned, m.start()):
            start = stop.end()
        scanned = m.start()
        return m[0] if INTERROGATIVE.match(text, start) else " "
    return QUESTION.search(OPTIONAL.sub(optional, text)) is not None


SUMMARY_CHARS = 200
ARG_COUNTS = {
    "init": (1, None), "restore": (1, 1), "adopt": (2, None), "locate": (2, None),
    "agent-run": (2, 3), "started": (3, 4), "member": (1, None),
    "limit": (0, None), "dispatch": (0, 1), "plan": (0, 0), "attention": (0, 1), "retry": (1, 1),
    "replace": (2, None), "post": (1, None), "verdict": (1, None), "ready": (1, None), "revise": (1, None),
    "confirm": (1, 2), "read": (1, 6), "show": (0, 2), "wake": (0, 0),
    "claim": (3, 3), "unclaim": (3, 3), "woke": (3, 3), "rearm": (2, None), "bind": (1, 2),
    "pause": (0, None), "resume": (0, 1), "close": (0, 1), "kill": (0, None), "status": (0, 0), "account": (3, 7), "tail": (0, 1),
    "event": (1, 2), "checks": (0, 1),
    "prune": (0, 2), "sync": (1, 2), "export": (0, 1),
    "grant": (2, 3), "approve": (1, 2), "handover": (1, 1), "milestone": (1, None),
}
READ_COMMANDS = {"show", "status", "plan", "attention", "wake", "export"}
USAGE = __doc__.split("\n\n")[1]


EVENTS_FILE = "events.jsonl"
# The wake decisions already written to the log above, so a poll that reads the same ones again writes no line twice.
SUPPRESSED_FILE = ".wake-suppressed"
SUPPRESSED_EVENTS = 50  # ledger lines one poll writes at most: a longer backlog catches up on the polls after it
# Commands polled or run many times a second by the pane, and the ones that record their own, richer event.
UNLOGGED = {"tail", "wake", "show", "status", "plan", "attention", "account", "event", "locate", "agent-run", "restore"}
# Their arguments are binding keys, claim tokens and agent addresses: the command is logged, its arguments are not.
UNLOGGED_ARGS = {"bind", "adopt", "claim", "unclaim", "woke", "rearm", "started"}


def event(d, kind, /, **fields):
    """One line of the run's debug log: what happened and when, for whoever reads a run afterwards (`export` prints
    it as the summary's timeline). Appended whole, under no lock, and never the reason a command fails."""
    try:
        if os.path.isfile(os.path.join(d, "members.json")):
            line = json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": kind, **fields})
            with open(os.path.join(d, EVENTS_FILE), "a", encoding="utf-8") as f:
                # On a line of its own even after a write a crash cut short: a blank line is skipped by the reader.
                f.write("\n" + line + "\n")
    except (OSError, TypeError, ValueError):
        pass


def logged_args(cmd, args):
    return [] if cmd in UNLOGGED_ARGS else [arg if len(arg) <= 160 else arg[:160] + "…" for arg in args[:8]
                                            if not arg.startswith("--binding=")]  # a conversation's key, as bind's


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


def events_of(d):
    try:
        with open(os.path.join(d, EVENTS_FILE), "rb") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    found = []
    for raw in lines:
        try:
            line = raw.decode("utf-8")
            entry = json.loads(line)
        except ValueError:  # a line cut by a crash, or one that is not UTF-8
            continue
        if isinstance(entry, dict) and isinstance(entry.get("kind"), str) and isinstance(entry.get("time"), str):
            found.append(entry)
    return found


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


# The posts this process loaded, by run: `save` derives `checks_held` from them without reading board.jsonl again.
LOADED_POSTS = {}
# The roster's record of the candidates a verifier capped on and was given one successor for: a second cap on the same
# candidate registers none, and wakes the coordinator to decide (raise context_cap, or split the candidate).
CAPPED_SUCCESSIONS = "capped_successions"


def loaded_posts(d):
    """The posts of run D as this process loaded them, with every one it appended since; [] for a run it never read."""
    return LOADED_POSTS.get(os.path.abspath(str(d)), [])


def actionable_candidate(table):
    """The candidate on the table a verifier could take now: unaccepted, its detached checks green or none to run (a
    partial candidate holds none: a verifier tests it by hand). None otherwise."""
    if not isinstance(table, dict) or table.get("accepted"):
        return None
    check = check_of(table)
    if table.get("no_checks") or not isinstance(check, dict) or check.get("state") == "green":
        return table
    return None


def holds_for_candidate(name, member, candidate, waiting, asked, posts):
    """Whether verifier NAME waits instead of being started now: the candidate's detached checks are not green yet, the
    checks of the candidate whose plan runs are being queued, or the candidate it succeeded a verdict on is still the
    one on the table. A coordinator's question open to it wakes it regardless."""
    if name in asked:
        return False
    if name in waiting and not (candidate and candidate.get("verified_by") != name):
        return True
    return not member.get("killed") and waits_for_next_candidate(name, member, candidate, posts)


def waits_for_next_candidate(name, member, candidate, posts):
    """Whether NAME, a verifier's successor, still waits for its candidate: the one its predecessor's verdict rejected,
    which reads as `actionable_candidate` while its workers rework it. Released by any other candidate on the table, and
    by a coordinator post addressed to it after the brief that registered it — a coordinator that owes no rework (a
    finding it rules no defect, a check it means to have re-taken) starts the successor on the candidate that stands,
    instead of leaving a slot nothing ever releases (`member.after_candidate`, `member.after_brief`)."""
    after = member.get("after_candidate")
    if after is None:
        return False
    if candidate is not None and candidate.get("candidate") != after:
        return False
    since = member.get("after_brief") or 0
    return not any(p["seq"] > since and p["agent"] == COORDINATOR and name in p["to"] for p in posts)


def capped_successions(state):
    """The candidates a verifier's ceiling succession has already been spent on: one a candidate, then the coordinator."""
    names = state.get(CAPPED_SUCCESSIONS)
    if not isinstance(names, list):
        names = state[CAPPED_SUCCESSIONS] = []
    return names


def successor_name(old, members):
    """The slot a successor of OLD takes: `old-2`, `old-3`, … the first name no member and no group holds."""
    number = 2
    while not usable_name("%s-%d" % (old, number), members):
        number += 1
    return "%s-%d" % (old, number)


def hold_checks(d, state):
    """Derive member.checks_held: a verifier that waits for its candidate is woken for it and nothing else (`deliver`
    reads the field as it reads milestone_held), so a note, a REVISE or a resume leaves it asleep. Released while an
    unaccepted candidate waits for its verdict and this verifier has given none, while the coordinator has a question
    open to it, and — for a successor — once a candidate other than the one its predecessor rejected is on the table."""
    members = state.get("members") if isinstance(state.get("members"), dict) else {}
    posts = loaded_posts(d)
    asked = {recipient for _, asker, recipient in unanswered(members, posts) if asker == COORDINATOR}
    table = None if state.get("closed") else table_of(d)
    candidate = actionable_candidate(table)
    # No candidate on the table holds nobody: a verifier with nothing to test is the coordinator's to start.
    waiting = (holding(members, detached_for(table, state))
               if isinstance(table, dict) and not table.get("accepted") else set())
    changed = False
    for name, member in members.items():
        if not isinstance(member, dict):
            continue
        if member.get("start_now") == "1" and member.get("id"):  # released, and started: the hold is spent
            member.pop("start_now")
            changed = True
        if holds_for_candidate(name, member, candidate, waiting, asked, posts):
            if member.get("checks_held") != "1":
                member["checks_held"] = "1"
                changed = True
            continue
        if member.pop("after_candidate", None) is not None:
            # Released for what is on the table now, and called by the board to review it: a coordinator's own brief
            # starts a successor whose candidate the rework never changed, even while no worker is ready to say so.
            member.pop("after_brief", None)
            member["start_now"] = "1"
            changed = True
        if member.pop("checks_held", None) is not None:
            changed = True
    return changed


def save(d, state):
    hold_milestones(state)
    hold_checks(d, state)
    allocate(state)
    atomic_write(os.path.join(d, "members.json"), json.dumps(state, indent=1))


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


# verify.py's refusal while another verification action holds the checkout, and how long a waiter waits it out.
BUSY = "another verification action is already running"
OWED_WAIT_S, OWED_POLL_S = 2 * 60 * 60, 0.2


def lock_held(path):
    """Whether another process holds the lock file PATH: told by the lock, never by a process id."""
    try:
        with open(path, "a") as probe:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def verification_running(d: str) -> bool:
    """Whether a verification action holds the lock of run D's checkout: the coordinator's own `commit` among them,
    which runs the repository's commit hooks, for minutes, after the turn that started it has ended."""
    import verify  # late
    try:
        folder = verify.lock_directory(verify.Path(os.path.dirname(os.path.dirname(os.path.abspath(d)))), d)
        return lock_held(str(folder / ".verification.lock"))
    except (OSError, ValueError):
        return False


def waiter_running(d):
    """Whether an owed dispatch's waiter runs for run D: it holds the waiter lock for as long as it serves."""
    return lock_held(os.path.join(d, ".dispatch-waiter"))


def run_closed(d):
    """Whether run D's roster says it is closed, read with no lock: for a waiter polling while it holds none."""
    try:
        return bool(load_state(d).get("closed"))
    except (OSError, ValueError):
        return False


def wait_for_gate(d, gate, deadline):
    """Wait until no verification action holds the lock file GATE: True once it is free, False past DEADLINE or once
    run D is closed (looked at about once a second), so a killed run's waiter does not wait out the deadline."""
    look = time.monotonic() + 1
    with open(gate, "a") as held:  # polled, so the deadline holds however long the action runs
        while True:
            try:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                if time.monotonic() > deadline:
                    return False
            if time.monotonic() >= look:
                if run_closed(d):
                    return False
                look = time.monotonic() + 1
            time.sleep(OWED_POLL_S)


# Detached checks (0.5.0). The plan's checks run in a waiter of their own (`checks --owed`) once a candidate is
# prepared, outside every model turn. The outcome is the candidate's `check` in verification.json: the board writes
# `queued` and the ends it causes itself (killed, superseded, crashed, spawn-error), verify.py `checks` the rest.
POLICY = {
    "detached_checks": (("on", "off"), "on", "off"),
    "gate": (("on", "off"), "off", "off"),
    "wake_on_ready": (("on", "off"), "off", "on"),
    "wake_on_turn_end": (("on", "off"), "off", "on"),
    "wake_on_note": (("on", "off"), "off", "on"),
    "auto_grant": (("on", "off"), "off", "off"),
    "protected": (None, "", ""),
    "accept": (("user", "coordinator", "preapproved"), "coordinator", "coordinator"),
    # A new run is the user's to close: one the coordinator closed after its commit left a follow-up nothing to go on
    # with but a new team reading from zero (seen 2026-12-07: 610k tokens of member context dropped at the close).
    "close": (("user", "coordinator", "preapproved"), "user", "coordinator"),
    "handover": (("on", "off"), "on", "off"),
    "auto_handover": (("on", "off"), "off", "off"),  # see `handover_due`
    "context_cap": (None, "", ""),
    "milestone_compact": (("on", "off"), "off", "off"),
    # The context the hooks compact the coordinator's conversation at, when the model's window allows no lower one: unset
    # reads as their own floor (hooks/register.tsx HEAVY_CONVERSATION), so a run may raise it and no run need set it.
    "compact_at": (None, "", ""),
}
CONTEXT_CAP = re.compile(r"[1-9]\d{4,6}", re.ASCII)
# The policy keys that hold a token figure, written as the count or "" for none. Mirrors hooks/roster.ts TOKEN_POLICY.
TOKEN_POLICY = ("context_cap", "compact_at")
# The lowest `compact_at` a run may name: a coordinator holds more than this straight after a compaction, so a lower
# trigger owes a new one at every turn end and the diet becomes a loop. Mirrors hooks/roster.ts COMPACT_FLOOR.
COMPACT_FLOOR = 50000
INIT_ONLY_POLICY = {"accept", "close"}
POLICY_ARG = re.compile(r"(%s)=(\S*)" % "|".join(POLICY))
POLICY_TAIL = re.compile(r"(?<!\S)(%s)=(\S*)\Z" % "|".join(POLICY))
PROTECTED_ROOT_SEGMENTS = {".git", ".github", SWARM_DIR}
PROTECTED_BASENAMES = {"claude.md", "agents.md"}
PROTECTED_ROOT_FILES = {
    "package.json", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "yarn.lock",
    "bun.lock", "bun.lockb", "pyproject.toml", "poetry.lock", "uv.lock", "pipfile", "pipfile.lock",
    "cargo.toml", "cargo.lock", "package.swift", "package.resolved", "go.mod", "go.sum", "go.work",
}
CHECKS_WAITER, CHECKS_RUNNING = ".checks-waiter", ".checks-running.json"
GATE_WAITER_PREFIX, GATE_RUNNING_PREFIX, JSON_EXT = ".gate-waiter-", ".gate-running-", ".json"
LIVE_CHECK = ("queued", "running")
# The state a gate that passed ends in: what lets its worker's commit into a candidate.
GATE_PASSED = "green"
RERUNNABLE = ("timeout", "infrastructure")
FAILING = ("exit", "signal", "output-limit", "failing-before")  # a result that is a code failure, as verify.py records it
# A route whose post the coordinator reads when it next acts, and is not woken for: the failure is the start commit's,
# not the candidate's, so a turn spent on it decides nothing (seen live: 135k tokens to learn that), and one the engine
# gave to the worker it belongs to (one-owner) was already woken there, so the coordinator has no ruling to make.
NO_WAKE_ROUTES = ("failing-before", "one-owner")


def start_note(entry):
    """What a failed check's run on the start commit said: the log it fails there the same way with (a compared
    failure), the log of a run that only shows the same command failing there (the start record's word), or why it
    could not be judged there."""
    if entry.get("start_log") and entry.get("start_same"):
        return " (the start commit fails it the same way: log %s)" % entry["start_log"]
    if entry.get("start_log"):
        return " (the same command failed on the start commit: log %s)" % entry["start_log"]
    if entry.get("start_why"):
        return " (not the same on the start commit: %s)" % entry["start_why"]
    return ""


def sameness_measured(failing):
    """Whether every failed check was compared with the start commit and failed there the same way: what lets the route
    say so and wake nobody. A `start_log` that came from the start record (`verify.py`'s `settle`) only says the same
    command failed there, and one command can fail on another test on each side, so it is no such evidence: that
    failure routes as it did."""
    return bool(failing) and all(one.get("start_same") for one in failing)
UNPOSTED = ("killed", "superseded")  # ends the board itself caused: whoever caused them knows
NO_RECOVERY = {"checks", "event", "account", "stats", "tail", "plan"}
STOP_WAIT_S, STOP_POLL_S = 5, 0.1
QUEUED_STALE_S = 60  # a check queued this long with no waiter: none was started, or none can be
LOG_TAIL = 64 << 10
PATH_WORD = re.compile(r"[\w./-]+")


def policy_of(state):
    """Full policy dict for STATE: stored value first if valid, else the legacy default."""
    stored = state.get("policy") if isinstance(state, dict) and isinstance(state.get("policy"), dict) else {}
    resolved = {key: policy_value(key, allowed, legacy, stored.get(key)) for key, (allowed, _new, legacy) in POLICY.items()}
    if resolved.get("handover") != "on":
        resolved["context_cap"] = ""
        resolved["auto_handover"] = "off"
    return resolved


def below_compact_floor(key, val):
    """Whether VAL, a token count for KEY, sits under the floor `compact_at` keeps (`COMPACT_FLOOR`)."""
    return key == "compact_at" and int(val) < COMPACT_FLOOR


def token_policy_value(command, key, val):
    """VAL for token policy KEY as COMMAND (`init` or `limit`) takes it: `off` clears it ("" at init, None at limit), a
    count out of range or under the key's floor is refused by name, and only `compact_at` keeps a floor."""
    if val == "off":
        return "" if command == "init" else None
    if not CONTEXT_CAP.fullmatch(val) or below_compact_floor(key, val):
        sys.exit("%s: %s is a token count of %d to 9999999, or off"
                 % (command, key, COMPACT_FLOOR if key == "compact_at" else 10000))
    return val


def policy_value(key, allowed, legacy, val):
    """Stored VAL for policy KEY when valid, else LEGACY."""
    if key in TOKEN_POLICY:
        valid = isinstance(val, str) and bool(CONTEXT_CAP.fullmatch(val)) and not below_compact_floor(key, val)
    elif allowed is None:
        valid = isinstance(val, str)
    else:
        valid = val in allowed
    return val if valid else legacy


def cap(state):
    """Configured context_cap as int, or None when unset or handover is off."""
    val = policy_of(state).get("context_cap", "")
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


# Attention items that tell of a state and ask nothing of anyone: a landed run that shows only these is at rest.
INFORMATIONAL = ("spend", "heavy")
# Attention items idle_complete may see and still call a run done: those two, and the coordinator's own review of a
# report already on the board. The name says what the set is for: these are the items that ask nothing of anyone, and a
# review item is advisory. `attention()` appends one for every member whose latest post is a FINDING with no later post
# ever clearing it, so reading the plan's "no non-INFORMATIONAL item" literally would leave the predicate false on the
# very run it was written from (2026-12-19: three investigators' findings, every one reported, nothing owed, and the
# idle wake beside them ran `board pause`). Nothing blocks on a review, and an unread report still wakes the coordinator
# through the `unread` item, which this does not tolerate. Mirrors hooks/roster.ts ASKS_NOTHING.
ASKS_NOTHING = INFORMATIONAL + ("review",)
# The post kinds that hold a member's report in its own words: own_report, open_gaps and idle_complete each read a
# member's newest statement through them. Mirrors hooks/roster.ts REPORT_KINDS.
REPORT_KINDS = frozenset(("finding", "ready", "revise"))


def resting(d: "str | None", state: dict, posts: "list[dict]") -> bool:
    """Whether run D is done and open for a follow-up: its last candidate landed, and nothing is on the board since
    its acceptance but the board's own word of the landing (its `approval` and `milestone` posts, which the engine
    writes after `accepted_seq` is set), and no milestone is started, planned or waiting at a boundary: after
    `milestone --next` the last milestone's landed candidate still stands, with only the start post after it.
    Read off those fields, never off a post's words."""
    if d is None or state.get("closed") or has_pending_milestones(state) or not landed_commit(table_of(d)):
        return False
    through = state.get("accepted_seq", 0)
    return all(post.get("approval") or post.get("milestone") for post in posts if post["seq"] > through)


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


def context_stop(kind, cap_val=None):
    """Token ceiling for KIND under optional integer CAP_VAL, or None. Mirrors hooks/roster.ts contextStop.

    A verifier stops where the read-only specialists do. Measured: verifier peak context is 213,370 tokens at the p50
    over 19 real runs, and a stop at 100k cuts four of five passes mid-flight, so 200k (CONTEXT_STOP) is the figure
    a pass survives. It exits through a blocked verdict or a hand-back, never a READY, and the policy cap set for
    writers does not lower it: that figure is a writer's handover ceiling, and a pass spends more."""
    if kind == "verifier":
        return CONTEXT_STOP
    stops = []
    if kind in READ_ONLY:
        stops.append(CONTEXT_STOP)
    if isinstance(cap_val, int) and not isinstance(cap_val, bool):
        stops.append(cap_val)
    return min(stops) if stops else None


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
    """The uncovered list of NAME's newest READY, or None."""
    mine_ready = [p for p in assigned(member, posts) if p.get("agent") == name and p.get("kind") == "ready"]
    newest = mine_ready[-1] if mine_ready else None
    return list(newest["uncovered"]) if newest and isinstance(newest.get("uncovered"), list) else None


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
    """NAME's distinct closing words from run D's turn-end events, oldest first."""
    closing_words = []
    for ev in events_of(d):
        kept = ev.get("kept")
        if ev.get("kind") == "turn-end" and ev.get("member") == name and isinstance(kept, str) and kept and kept not in closing_words:
            closing_words.append(kept)
    return closing_words


def write_handover(d, state, posts, name, reason, successor=None, ready=None, *, swallow_error=False, out=None, **extra):
    """Build and write a version-1 handover record for NAME, set member.handover, and emit the handover event."""
    members = state["members"]
    if name == COORDINATOR and reason != "milestone":
        raise ValueError("coordinator handover is only valid for milestone")
    member = members[name]
    n = (member.get("handover") if type(member.get("handover")) is int else 0) + 1
    written_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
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
    """Retire every live member of MILESTONE, keeping its standing READY revision as stood; return their names."""
    members = state.get("members") or {}
    ready_map = readiness(members, posts)
    retired = []
    for name, member in members.items():
        if name == COORDINATOR or not isinstance(member, dict) or member.get("killed") or member.get("milestone") != milestone:
            continue
        if name in ready_map and ready_map[name].get("revision"):
            member["stood"] = ready_map[name]["revision"]
        member["killed"] = "1"
        member["why"] = "milestone %s accepted" % milestone
        member["retired_at"] = len(posts)
        for pop_k in ("wake_claim", "told", "last_nudged_seq", "paused"):
            member.pop(pop_k, None)
        stop_gate(d, state, name, "killed", persist=False)
        retired.append(name)
    return retired


# What a retired verifier stops holding: a wake it was owed, a pause, the hold it waited under, and the ceiling it
# stopped at. `ceiling` is the assignment's and would follow it nowhere, so it goes with the rest.
RETIRED_CLEARED = ("wake_claim", "told", "last_nudged_seq", "paused", "checks_held", "ceiling", "start_now",
                   "after_candidate", "after_brief", "tested")


def retire_member(d, state, posts, name, member, reason, why):
    """Retire MEMBER under the board lock, saying who ended it: the hooks stop its agent and refuse its tools, and
    `retired_by` says whether the engine retired it at its own verdict, at a landing, or in its place."""
    member["killed"] = "1"
    member["retired_at"] = len(posts)
    member["retired_by"] = reason
    member["why"] = why
    for key in RETIRED_CLEARED:
        member.pop(key, None)
    stop_gate(d, state, name, "killed", persist=False)


def retire_pass_verifier(d, state, posts, candidate):
    """Retire the verifier whose pass CANDIDATE landed. A kill, never a `replace`: a successor inheriting the milestone
    the landing just closed could never start (`keeps_accepted_milestone`). Returns its name, or None for a candidate
    nobody verified and for one already retired."""
    name = candidate.get("verified_by") if isinstance(candidate, dict) else None
    members = state.get("members") if isinstance(state.get("members"), dict) else {}
    member = members.get(name) if isinstance(name, str) else None
    if not isinstance(member, dict) or member.get("killed") or member.get("role") != "verifier":
        return None
    retire_member(d, state, posts, name, member, "landed", "its candidate %s landed" % candidate.get("candidate"))
    event(d, "transition", what="verifier-retired", member=name, candidate=candidate.get("candidate"), why="landed")
    return name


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
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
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
    # A verifier is not a milestone member, so its pass outlives the acceptance that ended the work it checked.
    retire_pass_verifier(d, state, posts, candidate)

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


def wakes_coordinator(occasion):
    """Whether OCCASION wakes the coordinator, and under what trigger, or None. Mirrors hooks/roster.ts wakesCoordinator."""
    on = occasion.get("on")
    policy = occasion.get("policy") or {}
    if on == "post":
        return post_wake(occasion, policy)
    if on == "turn-end":
        return turn_end_wake(occasion, policy)
    if on == "unstarted":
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
    if post.get("approval"):
        return "approval"
    if post.get("milestone"):
        return "milestone"
    if post.get("check"):
        route = post.get("route")
        # A check the start commit fails belongs to no worker: nobody is given a turn for it. One the board routed to
        # its owner is that owner's wake only while the owner can take it, and the coordinator's otherwise — the rule
        # the verdict side reads (`fail_owned`), which is why a paused, held or exhausted owner wakes the coordinator.
        if route == "failing-before" or (route == "one-owner" and occasion.get("rejects_ready")):
            return None
        return "route" if route else "check"
    if post.get("ask") is True:
        return None if post.get("granted") is True else "unread"
    if "ask" not in post or post.get("notice"):
        return "unread"
    if post.get("outcome"):
        return outcome_wake(post, occasion, policy)
    return kind_wake(post, occasion, policy)


def outcome_wake(post, occasion, policy):
    """post_wake for a verdict: a full PASS of an isolated candidate waits under preapproved accept, since accepting one
    lands it without a turn, and a FAIL whose defects are all its rejected workers' own work, with a plan standing to
    route the rework, is already their wake.

    A shared candidate's acceptance leaves its commit owed (`commit_owed`) — the acceptance prints the command and
    nothing runs it — so its PASS wakes the coordinator for the turn that commits. Suppressing that wake is the stall
    this rule once shipped without the engine-owned commit that would have made it safe."""
    if (post.get("outcome") == "pass" and policy.get("accept") == "preapproved"
            and post.get("partial") is not True and post.get("mode") == "isolated"):
        return None
    # A verifier that stopped at its ceiling and whose successor the board already registered: the slot carries the
    # review, so a turn here would only relay it. A second cap on the same candidate registers none and wakes, as does
    # any other blocked verdict. Read off the fields the engine wrote, never off the note.
    if post.get("outcome") == "blocked" and post.get("reason") == "ceiling" and post.get("succession") is True:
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
    if any(not isinstance(entry, dict) or entry.get("cause") not in OWN_WORK_CAUSES for entry in raised):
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


def ready_to_accept(d, posts, members, table=None):
    """The candidate id on verification.json (TABLE, when the caller already read it) if it is ready to accept right
    now, else None. A pass recorded by `verify.py test` is not yet one to act on: `accept` takes the verifier's VERIFIED
    post beside it, so POSTS (and MEMBERS, to read an older post's author) must show one. `verify.py`'s own `files_pass`
    and `verdict_cutoff` answer that here, so the accept the report recommends is the one the command will take."""
    table = table_of(d) if table is None else table
    if not table or table.get("accepted") or table.get("partial") or not table.get("verified_by"):
        return None
    check = table.get("check")
    if isinstance(check, dict) and (check.get("state") != "green" or check.get("digest") != table.get("digest")):
        return None
    cand = table.get("candidate")
    if not isinstance(cand, str) or stale_pass(d, table) is not None:
        return None
    import verify  # late, as this module takes verify: one matcher for the post an accept takes
    cutoff = verify.verdict_cutoff({"members": members}, posts, table)
    if not any(post["seq"] > cutoff and verify.files_pass(post, members, table["verified_by"], table) for post in posts):
        return None
    return cand


def detached(state):
    """Whether this run's checks run detached: a roster with no policy (a run started before 0.5.0) reads as off."""
    return policy_of(state)["detached_checks"] == "on"


def gate_on(state):
    """Whether this run's per-worker READY gates are enabled: absent policy or gate reads as off."""
    return policy_of(state)["gate"] == "on"


def gate_file(d, prefix, name, suffix=""):
    """The gate file for NAME in run folder D. A member name is one name, so one that would name a path anywhere else
    is refused rather than opened or removed: the run folder holds every gate file."""
    path = os.path.join(d, prefix + name + suffix)
    if (not isinstance(name, str) or name in ("", ".", "..") or name != os.path.basename(name)
            or os.path.dirname(path) != os.path.normpath(d)):
        raise ValueError("member name %r does not name a gate file in %s" % (name, d))
    return path


def gate_waiter_running(d, name):
    return lock_held(gate_file(d, GATE_WAITER_PREFIX, name))


def gate_running_record(d, name):
    path = gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT)
    try:
        with open(path, encoding="utf-8") as f:
            running = json.load(f)
    except (OSError, ValueError):
        return {}
    return running if isinstance(running, dict) else {}


def spawn_gate(d, name):
    subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), os.path.abspath(d), "checks", GATE_FLAG + name],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def gate_event(d, name, gate_rec):
    results = gate_rec.get("results") or []
    first_cls = next((r.get("class") for r in results if isinstance(r, dict) and r.get("reason") not in (None, "waived")), None)
    event(d, "gate", member=name, seq=gate_rec.get("seq"), commit=gate_rec.get("commit"),
          token=gate_rec.get("token"), state=gate_rec.get("state"), waited=gate_rec.get("waited"),
          seconds=gate_rec.get("seconds"), reason=gate_rec.get("reason"), **{"class": first_cls})


def end_gate(d, state, name, reason, persist=True):
    entry = (state.get("members") or {}).get(name)
    gate_rec = entry.get("gate") if isinstance(entry, dict) else None
    if not isinstance(gate_rec, dict):
        return
    gate_rec.update(state="infrastructure", reason=reason, finished=time.time())
    if persist:
        save(d, state)
    gate_event(d, name, gate_rec)


def plan_has_gates(d):
    plan = planned(d)
    return bool(plan and plan[0] == "isolated" and any(a.startswith(GATE_FLAG) for a in plan[1:]))


def gated_ready(d, state, member, revision):
    return gate_on(state) and bool(revision) and member.get("isolated") != "0" and plan_has_gates(d)


def open_gates(state, posts, live_only=False):
    """Members in readiness whose gate for that READY seq has not passed: one still queued or running, one that found a
    defect, and one that ended with nothing to judge (`timeout`, an infrastructure failure). Only a gate that actually
    passed lets a commit into a candidate; the others wait for a new READY, which is a new gate. LIVE_ONLY is the pane's
    list of gates still running, which is what it draws."""
    if not gate_on(state):
        return []
    members = state.get("members") or {}
    ready = readiness(members, posts)
    waiting = []
    for name, info in ready.items():
        gate_rec = (members.get(name) or {}).get("gate")
        if not isinstance(gate_rec, dict) or gate_rec.get("seq") != info.get("seq"):
            continue
        current = gate_rec.get("state")
        if current in LIVE_CHECK if live_only else current != GATE_PASSED:
            waiting.append(name)
    return waiting


def gate_item(d, state, posts):
    """attention's `gate` item: a gate that ended with nothing to judge, so its commit is in no candidate and the
    member was told nothing it could act on. It stands until the member reports READY again (a new gate) or the run
    closes; a gate that found a defect speaks through its NOT PASSED post and its findings instead."""
    if d is None or not gate_on(state) or state.get("closed"):
        return None
    members = state.get("members") or {}
    for name, info in readiness(members, posts).items():
        gate_rec = (members.get(name) or {}).get("gate")
        if not isinstance(gate_rec, dict) or gate_rec.get("seq") != info.get("seq") or gate_rec.get("state") not in RERUNNABLE:
            continue
        why = gate_rec.get("reason") or gate_rec.get("state")
        return {"kind": "gate", "member": name, "seq": info.get("seq"),
                "text": "@%s's gate on its READY ended %s: not a rejection of anyone's work, and its commit is in no "
                        "candidate. Have it report READY again once the gate can run, or tell the user it cannot"
                        % (name, why)}
    return None


def table_of(d):
    """verification.json of run D as a dict, or None."""
    try:
        with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
            table = json.load(f)
    except (OSError, ValueError):
        return None
    return table if isinstance(table, dict) else None


def check_of(table):
    """The `check` of the candidate on the table while it is unaccepted, else None."""
    if not table or table.get("accepted") or not isinstance(table.get("check"), dict):
        return None
    return table["check"]


def write_table(d, table):
    """Under the board lock, always: verify.py writes the same file under it."""
    import verify  # late: verify.py imports this module
    verify.save_candidate(verify.Path(d), table)


def checks_running(d):
    """Whether the checks waiter of run D runs: it, and the verify.py process it passes the lock to, hold it."""
    return lock_held(os.path.join(d, CHECKS_WAITER))


def detached_for(table, state):
    """Whether TABLE's candidate runs its checks detached: the policy it was prepared under, else (prepared before
    0.5.0 recorded it) the run's."""
    recorded = table.get("detached") if isinstance(table, dict) else None
    return recorded if isinstance(recorded, bool) else detached(state)


def holds_back(member, on):
    """Whether verifier MEMBER starts only once the checks are green: its after_checks=, else the policy ON."""
    flag = member.get("after_checks")
    return flag == "1" if flag in ("0", "1") else on


def holding(members, on):
    return {name for name, member in members.items()
            if member.get("role") == "verifier" and not member.get("killed") and holds_back(member, on)}


def held_verifiers(d, state):
    """The verifiers that wait while the unaccepted candidate's checks are anything but green."""
    table = None if d is None or state.get("closed") else table_of(d)
    check = check_of(table)
    if not check or check.get("state") == "green":
        return set()
    return holding(state["members"], detached_for(table, state))


def waiting_verifiers(d: "str | None", state: dict) -> "set[str]":
    """The verifiers no one starts now: `held_verifiers`, and every holding one while a verification action runs for a
    plan that queues checks. The plan's `prepare` runs with the board lock let go and writes the check record only
    when it returns: a poll in between saw a ready team and no check, and the verifier was started with no candidate
    to test (seen 2026-12-07: 204k tokens). The lock is the signal, so a `prepare` that failed holds nobody."""
    held = held_verifiers(d, state)
    if held or d is None or state.get("closed") or not detached(state):
        return held
    # As `prepare --when-ready` records them: a quick check is a check of the candidate too.
    if any(arg.startswith(("--check=", "--quick-check=")) for arg in planned(d) or ()) and verification_running(d):
        return holding(state["members"], True)
    return held


def new_check(table, tries=1, reason=None):
    return {"state": "queued", "token": uuid.uuid4().hex, "digest": table.get("digest"), "exact": table.get("exact"),
            "queued": time.time(), "started": None, "finished": None, "tries": tries, "reason": reason, "results": []}


def failing_class(check):
    """The class of the first result that is not green, or None."""
    return next((result.get("class") for result in check.get("results") or []
                 if isinstance(result, dict) and result.get("reason") not in (None, "waived")), None)


def check_event(d, candidate, check):
    started, finished = check.get("started"), check.get("finished")
    timed = isinstance(started, (int, float)) and isinstance(finished, (int, float))
    event(d, "check", candidate=candidate, state=check.get("state"), token=check.get("token"),
          seconds=round(finished - started, 3) if timed else None, reason=check.get("reason"), tries=check.get("tries"),
          **{"class": failing_class(check)})


def end_check(d, table, reason):
    """End the table's check as infrastructure for REASON, a cause the board itself knows."""
    table["check"].update(state="infrastructure", reason=reason, finished=time.time())
    write_table(d, table)
    check_event(d, table.get("candidate"), table["check"])


def spawn_checks(d):
    subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), os.path.abspath(d), "checks", "--owed"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def spawn_dispatch(d):
    subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), os.path.abspath(d), "dispatch", "--owed"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def owe_checks(d, table):
    """Start the checks waiter unless one runs. One that cannot be started ends the check (spawn-error), never retried."""
    if checks_running(d):
        return True
    try:
        spawn_checks(d)
        return True
    except OSError:
        end_check(d, table, "spawn-error")
        return False


def stale_candidate_refusal(candidate: "str | None", why: Exception, has_plan: bool) -> str:
    """Why `checks` queues nothing for CANDIDATE, whose files changed since it was prepared (WHY), and what makes the
    next one. `dispatch` only where a plan is recorded (HAS_PLAN): without one it prepares nothing."""
    remedy = ("Run dispatch, which prepares the candidate from the files as they are now and queues its checks" if has_plan
              else "It was prepared by hand and no plan is recorded, so dispatch would prepare nothing: run the same "
                   "verify.py prepare again on the files as they are now, then checks")
    return ("nothing to rerun: candidate %s is no longer what its checks would test (%s). %s; when a check itself wrote "
            "the files, remove them first and have it write under an ignored path" % (candidate, why, remedy))


def queue_checks(d, table):
    """The made branch of a planned dispatch whose checks run detached: queued once per candidate, posted to nobody."""
    # Checks that ended `superseded` decided nothing, and nobody was told: the plan has just found this candidate to
    # hold the workers' latest reports again (a question to a worker, answered by number), so they run anew. Left as
    # they were, the candidate never got checks and its verifier stayed held (found 2026-12-10).
    if "check" in table and table["check"].get("reason") != "superseded":
        print("candidate %s was prepared; its checks are %s" % (table.get("candidate"), table["check"].get("state")))
        return
    table["check"] = new_check(table)
    write_table(d, table)
    check_event(d, table.get("candidate"), table["check"])
    if owe_checks(d, table):
        print("candidate %s was prepared; its checks run detached" % table.get("candidate"))
    else:
        print("candidate %s was prepared, but its checks could not be started: run checks to try again" % table.get("candidate"))


def group_alive(pgid):
    """Whether any process in PGID still exists."""
    if not foreign_group(pgid):
        return False
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True  # EPERM or similar: cannot establish that the group ended


def stop_recovered_group(running, written=None):
    """Stop any surviving waiter or check process group recorded in RUNNING, a record written at WRITTEN; True when no
    live check remains. The check's group is signalled only while it is still the one the record names."""
    pid, pgid, inner = running.get("pid"), running.get("pgid"), running.get("check_pgid")
    pid_alive = False
    if type(pid) is int and foreign_group(pgid):
        with contextlib.suppress(OSError):
            pid_alive = os.getpgid(pid) == pgid
    if pid_alive:
        signal_group(pgid, signal.SIGTERM)
    ours = recorded_group(inner, written)
    # None: the id names another group now, so no check of ours is left. False: unknown, never signalled, and counted
    # as live, so the check ends crashed rather than running twice.
    unknown, inner = ours is False and group_alive(inner), inner if ours else None
    if group_alive(inner):
        signal_group(inner, signal.SIGTERM)
    pid_alive = wait_recovered_group(pid, pgid, inner, pid_alive, STOP_WAIT_S)
    if group_alive(inner):
        signal_group(inner, signal.SIGKILL)
    if pid_alive:
        signal_group(pgid, signal.SIGKILL)
    pid_alive = wait_recovered_group(pid, pgid, inner, pid_alive, 0.5)
    return not unknown and not group_alive(inner) and not pid_alive


PS_SLACK_S = 2  # `ps` gives a start to the second, and the record is written just after the check starts


def recorded_group(pgid, written):
    """Whether PGID is still the check group a record written at WRITTEN names: True when its leader, the check's
    shell (whose pid is the id), started no later than the record; None when it started after it, so the id was given
    again (as after a restart); False when it cannot tell (no leader, no record time). Only True is ever signalled."""
    if not foreign_group(pgid) or written is None:
        return False
    try:
        pid_int = int(pgid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    now = time.time()  # before ps: a slow ps must not make the leader look younger
    try:
        # Every process, looked up here: PGID was read from a file, so it is never an argument.
        listed = subprocess.run(["ps", "-A", "-o", "pid=,etime="], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL).stdout
        elapsed = dict(line.split() for line in listed.splitlines() if len(line.split()) == 2).get(str(pid_int), "")
        days, _, clock = elapsed.rpartition("-")
        seconds = int(days or 0) * 86400 + sum(int(part) * 60 ** i for i, part in enumerate(reversed(clock.split(":"))))
    except (OSError, ValueError):  # no such process, or ps could not say
        return False
    return None if now - seconds > written + PS_SLACK_S else True


def record_written(path):
    """When the record at PATH was last written, or None."""
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def wait_recovered_group(pid, pgid, inner, pid_alive, seconds):
    """Wait up to SECONDS for group INNER and process PID (while it is in PGID) to end; return whether PID still is."""
    deadline = time.monotonic() + seconds
    while (group_alive(inner) or pid_alive) and time.monotonic() < deadline:
        time.sleep(STOP_POLL_S)
        if pid_alive:
            try:
                pid_alive = os.getpgid(pid) == pgid
            except OSError:
                pid_alive = False
    return pid_alive


def recover_checks(d, state, posts):
    """After a restart: a check queued or running with no waiter is queued again and its waiter started; one that ended
    with no post of its outcome gets a waiter that posts it. Never ends one."""
    table = None if state.get("closed") else table_of(d)
    check = check_of(table)
    if check and not checks_running(d):
        recover_check(d, table, check, posts)
    if state.get("closed"):
        return
    for name, member in (state.get("members") or {}).items():
        if name == COORDINATOR or member.get("killed"):
            continue
        gate_rec = member.get("gate")
        if not isinstance(gate_rec, dict) or gate_waiter_running(d, name):
            continue
        if gate_rec.get("state") in LIVE_CHECK:
            recover_gate(d, state, name, gate_rec)
        elif unpublished_gate(gate_rec):
            with contextlib.suppress(OSError):  # the waiter that ran it died before it posted: one that publishes it
                spawn_gate(d, name)


GATE_UNPUBLISHED = ("killed",)  # ends the board itself caused, and published by no one


def unpublished_gate(gate_rec):
    """Whether GATE_REC ended and its outcome was never posted nor passed through to the plan."""
    return (isinstance(gate_rec, dict) and isinstance(gate_rec.get("token"), str) and gate_rec.get("state") not in LIVE_CHECK
            and not gate_rec.get("published") and gate_rec.get("reason") not in GATE_UNPUBLISHED)


def recover_check(d, table, check, posts):
    """recover_checks for the candidate's CHECK, whose waiter is gone."""
    if check.get("state") not in LIVE_CHECK:
        # The waiter that ran it died before it posted. Not owe_checks: a spawn that fails must not end it again.
        if check.get("reason") not in UNPOSTED and not any(
                isinstance(p.get("check"), dict) and p["check"].get("token") == check.get("token") for p in posts):
            with contextlib.suppress(OSError):
                spawn_checks(d)
        return
    if check["state"] != "running":
        owe_checks(d, table)
        return
    running = running_record(d)
    if running.get("token") == check.get("token") and not stop_recovered_group(
            running, record_written(os.path.join(d, CHECKS_RUNNING))):
        end_check(d, table, "crashed")
        with contextlib.suppress(OSError):
            os.remove(os.path.join(d, CHECKS_RUNNING))
        with contextlib.suppress(OSError):
            spawn_checks(d)
        return
    with contextlib.suppress(OSError):
        os.remove(os.path.join(d, CHECKS_RUNNING))
    check.update(state="queued", token=uuid.uuid4().hex, reason="recovered", queued=time.time(), started=None, results=[])
    write_table(d, table)
    check_event(d, table.get("candidate"), check)
    owe_checks(d, table)


def recover_gate(d, state, name, gate_rec):
    """recover_checks for NAME's live gate GATE_REC, whose waiter is gone."""
    running_path = gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT)
    if gate_rec["state"] == "running":
        running = gate_running_record(d, name)
        if running.get("token") == gate_rec.get("token") and not stop_recovered_group(
                running, record_written(running_path)):
            end_gate(d, state, name, "crashed")
            with contextlib.suppress(OSError):
                os.remove(running_path)
            owe_crashed_gate(d, state, name)
            return
        with contextlib.suppress(OSError):
            os.remove(running_path)
        gate_rec.update(state="queued", token=uuid.uuid4().hex, reason="recovered", queued=time.time(),
                        started=None, finished=None, waited=None, seconds=None, results=[])
        save(d, state)
        gate_event(d, name, gate_rec)
    with contextlib.suppress(OSError):  # left queued: the next locking command tries again
        spawn_gate(d, name)


def owe_crashed_gate(d, state, name):
    # The pass-through the waiter would have taken, owed to the dispatch waiter: this may be a read command.
    state["owed_dispatch"] = {"token": uuid.uuid4().hex, "author": name}
    state["members"][name]["gate"]["published"] = True
    save(d, state)
    if not waiter_running(d):
        try:
            spawn_dispatch(d)
        except OSError as error:
            state["owed_dispatch"]["failed"] = "the background step that prepares it could not be started (%s)" % error
            save(d, state)


def signal_group(pgid, signum):
    with contextlib.suppress(OSError):
        os.killpg(pgid, signum)


def foreign_group(pgid):
    """A process group the board may signal: a real one, and never this process's own."""
    return type(pgid) is int and pgid > 1 and pgid != os.getpgrp()


def end_group(d, running, waiter_file=CHECKS_WAITER):
    """Stop the waiter's session that RUNNING names; True when it was signalled."""
    pid, pgid, inner = running.get("pid"), running.get("pgid"), running.get("check_pgid")
    if type(pid) is not int or not foreign_group(pgid):
        return False
    try:
        if os.getpgid(pid) != pgid:  # verify.py is gone, and the id names another process now
            return False
    except OSError:
        return False
    signal_group(pgid, signal.SIGTERM)  # verify.py's handler ends the check's own session
    deadline = time.monotonic() + STOP_WAIT_S
    waiter_path = os.path.join(d, waiter_file)
    while lock_held(waiter_path) and time.monotonic() < deadline:
        time.sleep(STOP_POLL_S)
    if lock_held(waiter_path):
        signal_group(pgid, signal.SIGKILL)
        if foreign_group(inner):
            signal_group(inner, signal.SIGKILL)
    return True


def running_record(d):
    try:
        with open(os.path.join(d, CHECKS_RUNNING), encoding="utf-8") as f:
            running = json.load(f)
    except (OSError, ValueError):
        return {}
    return running if isinstance(running, dict) else {}


def stop_checks(d, reason):
    """Under the board lock: end the checks of the candidate on the table, their processes first, then their state."""
    check = check_of(table_of(d))
    if not check:
        return
    running = running_record(d)
    stopped = checks_running(d) and running.get("token") == check.get("token") and end_group(d, running)
    table = table_of(d)  # read again: verify.py may have written while it was stopped
    check = check_of(table)
    if check and check.get("state") in LIVE_CHECK:
        end_check(d, table, reason)
        stopped = True
    with contextlib.suppress(OSError):
        os.remove(os.path.join(d, CHECKS_RUNNING))
    if stopped:
        print("stopped the checks of candidate %s" % (table or {}).get("candidate"))


def stop_gate(d, state, name, reason, persist=True):
    """Under the board lock: end NAME's live gate processes first, then its state."""
    entry = (state.get("members") or {}).get(name)
    if name == COORDINATOR or not isinstance(entry, dict):
        return
    gate_rec = entry.get("gate")
    if not isinstance(gate_rec, dict) or gate_rec.get("state") not in LIVE_CHECK:
        return
    # Any token: a newer READY queues over a gate still running, and that run's waiter must stop too.
    running_path = gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT)
    if gate_waiter_running(d, name):
        running = gate_running_record(d, name)
        if not end_group(d, running, GATE_WAITER_PREFIX + name) and running:
            stop_recovered_group(running, record_written(running_path))
    if gate_rec.get("state") in LIVE_CHECK:
        end_gate(d, state, name, reason, persist=persist)
    with contextlib.suppress(OSError):
        os.remove(running_path)


def stop_gates(d, state, reason):
    """Under the board lock: end every live gate's processes first, then its state."""
    for name in state.get("members") or {}:
        stop_gate(d, state, name, reason)


def superseded_checks(d, table):
    """Whether the checks of a candidate the board has since moved past are still to end: running, they hold the
    verification lock, so the BUSY a planned prepare met is theirs and stopping them lets the new candidate be
    prepared; queued, they would take the lock before it once it frees."""
    import verify  # late: verify.py imports this module
    check = check_of(table)
    if not check or check.get("state") not in LIVE_CHECK:
        return False
    if check["state"] == "running" and (running_record(d).get("token") != check.get("token") or not checks_running(d)):
        return False
    try:
        verify.check_inputs(verify.Path(os.path.abspath(d)), table)
    except Exception:  # whatever makes the candidate no longer current
        return True
    return False


def result_line(result):
    why = "" if result.get("reason") in (None, "waived", "exit") else " (%s)" % result.get("reason")
    waived = " (waived: it fails the same way on the base)" if result.get("reason") == "waived" else ""
    return "%s `%s`: exit %s in %ss, log %s%s%s" % (result.get("class"), result.get("command"), result.get("exit"),
                                                  result.get("seconds"), result.get("log"), why, waived)


def relative_word(word, roots):
    """WORD, a path-like word of a log, relative to the candidate checkout, or None when it is no such path."""
    word = word.rstrip(".")
    for root in roots:
        if word.startswith(root + "/"):
            word = word[len(root) + 1:]
            break
    if os.path.isabs(word) or not ("/" in word or "." in word[1:]):
        return None
    word = os.path.normpath(word)
    return None if word == "." or word.startswith("..") else word


def mentioned_paths(table, failing):
    """The paths the last LOG_TAIL bytes of each failing log name, relative to the candidate checkout. Wording read: a
    check's output is prose, not a field. Any error reaches the caller, which routes to the coordinator (fails closed)."""
    roots = list(dict.fromkeys([table["path"].rstrip("/"), os.path.realpath(table["path"])]))
    found = set()
    for result in failing:
        with open(result["log"], "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - LOG_TAIL))
            text = f.read().decode("utf-8", "replace")
        found.update(filter(None, (relative_word(word, roots) for word in PATH_WORD.findall(text))))
    return found


def changes_by_worker(d, table, posts):
    """{path from the project: {workers}} over the READY ranges the candidate holds, as `ready` recorded each."""
    home = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    by_seq = {post["seq"]: post for post in posts}
    owners = {}
    for name, (seq, revision) in table["inputs"].items():
        post = by_seq.get(seq) or {}
        if not revision or not post.get("base"):
            continue  # no commit, or no range on record: nothing names its files
        files = changed_files(home, revision, post["base"], post.get("except") or [])
        if files is None:
            raise ValueError("git could not list the files of @%s's READY" % name)
        for _, path in files:
            if path is not None:
                owners.setdefault(path, set()).add(name)
    return owners


def route_of(d, table, failing, posts):
    """(owner or None, why, the named files the owners changed) for a code failure. Fails closed: whatever cannot be
    read sends it to the coordinator."""
    if not failing or any(result.get("reason") == "failing-before" for result in failing):
        return None, "no-owner", []
    try:
        changed = changes_by_worker(d, table, posts)
        all_hits, all_owners = set(), set()
        unattributed_known, unattributed_missing = False, False
        for result in failing:
            mentioned = mentioned_paths(table, [result])
            hit = mentioned & set(changed)
            if not hit:
                if any(os.path.isfile(os.path.join(table["path"], path)) for path in mentioned):
                    unattributed_known = True
                else:
                    unattributed_missing = True
                continue
            all_hits.update(hit)
            all_owners.update(name for path in hit for name in changed[path])
    except Exception:  # fail closed: an unreadable log or range routes to the coordinator
        return None, "no-owner", []
    if len(all_owners) > 1:
        return None, "many-owners", sorted(all_hits)
    if unattributed_missing:
        return None, "no-owner", []
    if unattributed_known:
        return None, "unchanged-file", []
    if len(all_owners) == 1:
        return all_owners.pop(), "one-owner", sorted(all_hits)
    return None, "no-owner", []


def rerun_no_owner(d, table, posts):
    """Whether the checks on the table are run once more before anyone hears of them: they ended a code failure that
    no worker's change explains, no result failed before the work, it is this candidate's first run, and the candidate
    still holds. The failure is then often the machine's (seen live: an xcodebuild test host crashed, the coordinator
    paid 216k tokens for it, and the rerun passed)."""
    check = check_of(table)
    if not check or check.get("state") != "code-failure" or check.get("tries", 1) != 1:
        return False
    failing = [one for one in check.get("results") or [] if isinstance(one, dict) and one.get("reason") in FAILING]
    if not failing or any(one.get("reason") == "failing-before" for one in failing):
        return False
    if route_of(d, table, failing, posts)[1] != "no-owner":
        return False
    import verify  # late: verify.py imports this module
    try:
        verify.check_inputs(verify.Path(os.path.abspath(d)), table)
    except (OSError, ValueError, KeyError, TypeError):  # the work moved on: nobody would test these files again
        return False
    return True


ROUTE_WHY = {"failing-before": "the start commit fails the check in the same way",
             "no-owner": "the logs name no file a worker changed, or the check failed before any work",
             "unchanged-file": "the logs name only files no worker changed",
             "many-owners": "the files the logs name were changed by more than one worker",
             "owner-stopped": "the worker hit its context ceiling and was stopped"}


def queued_check(d, state):
    """Whether the open run's candidate on the table has checks queued."""
    check = {} if state.get("closed") else check_of(table_of(d)) or {}
    return check.get("state") == "queued"


def run_verify_checks(d, table, token, fd):
    """verify.py `checks` of the table's candidate with TOKEN, in this waiter's session, holding the waiter lock FD."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), VERIFY_SCRIPT)
    with contextlib.suppress(OSError):  # one that cannot start leaves the check as it was: the caller ends it, crashed
        subprocess.run([sys.executable, "-B", script, os.path.abspath(d), str(table.get("project")), "checks",
                        str(table.get("candidate")), "--token=" + token], pass_fds=(fd,), stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def check_view(d, state):
    """attention --json's `check`: the unaccepted candidate's, on an open run, or None."""
    table = None if d is None or state.get("closed") else table_of(d)
    check = check_of(table)
    if not check:
        return None
    view = {key: check.get(key) for key in ("token", "state", "queued", "started", "finished", "reason", "tries")}
    return {"candidate": table.get("candidate"), **view, "class": failing_class(check)}


def checks_item(d, state):
    """attention's `checks` item: checks that ended with no result to judge, or that no waiter runs."""
    table = None if d is None or state.get("closed") else table_of(d)
    check = check_of(table)
    if not check:
        return None
    name, now = table.get("candidate"), check.get("state")
    queued = check.get("queued")
    if now in RERUNNABLE and check.get("reason") not in UNPOSTED:
        # As the post of the outcome: `checks` is refused for `dirty`, whose files changed since it was prepared.
        again = ("Run dispatch to prepare it anew from the files as they are now" if check.get("reason") == "dirty"
                 else "Run checks to run them again")
        text = "The checks of candidate %s ended %s (%s): not a rejection of anyone's work. %s" % (
            name, now, check.get("reason"), again)
    elif now in LIVE_CHECK and isinstance(queued, (int, float)) and time.time() - queued > QUEUED_STALE_S and not checks_running(d):
        text = ("The checks of candidate %s are %s, but nothing is running them. A board command such as read coordinator "
                "tries to start them again; if this item stays, tell the user the checks cannot start" % (name, now))
    else:
        return None
    return {"kind": "checks", "member": COORDINATOR, "seq": 0, "text": text}


def planned(d):
    """The `prepare` arguments the coordinator recorded with `verify.py ... prepare ... --when-ready`, or None."""
    try:
        with open(os.path.join(d, "verification-plan.json"), encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError):
        return None
    return plan if isinstance(plan, list) and plan and all(isinstance(arg, str) for arg in plan) else None


def load_state(d):
    with open(os.path.join(d, "members.json"), encoding="utf-8") as f:
        state = json.load(f)
    members = state.get("members") if isinstance(state, dict) else None
    if not isinstance(members, dict) or COORDINATOR not in members or not isinstance(state.get("title"), str):
        raise ValueError("invalid swarm roster")
    return state


def is_post(post):
    if not (isinstance(post, dict) and type(post.get("seq")) is int
            and all(isinstance(post.get(key), str) for key in ("agent", "text", "time"))
            and ("to" not in post or (isinstance(post["to"], list) and all(isinstance(name, str) for name in post["to"])))):
        return False
    # Commits go on git's command line (`sync` merges them, the pane logs them): only full IDs. A post is kept without
    # the ones that are not, since they only say more about a report that stands without them.
    full = lambda commit: isinstance(commit, str) and COMMIT.fullmatch(commit) is not None
    for key in ("revision", "base"):
        if post.get(key) is not None and not full(post[key]):
            del post[key]
    if "except" in post and not ("base" in post and isinstance(post["except"], list) and post["except"]
                                 and all(full(commit) for commit in post["except"])):
        del post["except"]
    return True


SHARED_LOCK = "SWARM_BOARD_SHARED_LOCK"  # set while this process holds the board's lock shared, with other readers


@contextlib.contextmanager
def lock_flag(shared):
    """SHARED_LOCK for as long as the lock is held, and what it was before once it is not: a caller in this process
    (a test, verify.py) that loads a run afterwards holds no shared lock and repairs as usual."""
    before = os.environ.get(SHARED_LOCK)
    # In the environment, not a global: verify.py imports this file as another module than the one that runs.
    os.environ[SHARED_LOCK] = "1" if shared else "0"
    try:
        yield
    finally:
        if before is None:
            os.environ.pop(SHARED_LOCK, None)
        else:
            os.environ[SHARED_LOCK] = before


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


def shown(path):
    """A path as a message names it: one with a control character or a byte that is no UTF-8 is quoted, so it can
    neither break the message nor forge a line of it."""
    name = os.fsdecode(path)
    return name if name.isprintable() else json.dumps(name)


def append_post(d, post):
    with open(os.path.join(d, "board.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(post) + "\n")
        f.flush()
        os.fsync(f.fileno())
    mine = LOADED_POSTS.get(os.path.abspath(str(d)))
    if mine is not None:
        mine.append(post)


def dependencies(member):
    return list(dict.fromkeys(member["depends"].split(","))) if member.get("depends") else []


def soft(member):
    """The dependencies MEMBER only comes after (after=): it waits for each to finish, with a report or without one."""
    return set(member["after"].split(",")) & set(dependencies(member)) if member.get("after") else set()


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


def withdrawn_commits(name, members, posts):
    """(the commits retired @NAME reported other than the one that counted as READY when it was retired, that one or
    None). The roster records it at retirement, from readiness as it then was: a report withdrawn by a NOT PASSED, a
    revise or a dependency that stopped counting did not stand."""
    stood = members.get(name, {}).get("stood")
    commits = [post["revision"] for post in posts
               if post.get("kind") == "ready" and post.get("subject", post["agent"]) == name and post.get("revision")]
    return [commit for commit in dict.fromkeys(commits) if commit != stood], stood


def is_ancestor(repo, older, newer, strict=False):
    """Whether commit OLDER is NEWER or in its history. With STRICT, Git failing to say is an error, not a no; a
    commit this repository no longer holds is in no history here."""
    if not strict:
        return git(repo, "merge-base", "--is-ancestor", older, newer, optional=True) is not None
    env = clean_env()
    env["LC_ALL"] = "C"
    asked = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer], capture_output=True, env=env)
    if asked.returncode in (0, 1):
        return asked.returncode == 0
    # Exit 1 with nothing said is Git's "no such object"; anything else is Git failing to read, which is no answer.
    there = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", older], capture_output=True, env=env)
    if there.returncode == 1 and not there.stderr.strip() \
            and git(repo, "rev-parse", "-q", "--verify", newer + "^{commit}", optional=True) is not None:
        return False
    sys.exit("cannot tell whether %s holds the commit %s: %s" % (
        newer[:12], older[:12], asked.stderr.decode(errors="replace").strip() or "git failed"))


def upstream(member, members):
    """Every member MEMBER waits for, directly or through another."""
    seen, frontier = set(), dependencies(member)
    while frontier:
        dep = frontier.pop()
        if dep not in seen:
            seen.add(dep)
            frontier += dependencies(members.get(dep, {}))
    return seen


def withdrawn_in(repo, names, members, posts, revision, base=None):
    """(the retired member, its commit) for the first commit REVISION still holds that had not passed when one of
    NAMES, or a member whose place one of them took, was retired; None when there is none. A member put in a retired
    one's place takes its work over, so what the successor's latest READY holds is its own; what it left out is the
    retired member's still. What BASE already holds is the project's, not the candidate's. Git is asked only when such
    a member has in fact been retired, and a failure of Git's is an error: nothing is taken as clean unseen."""
    for dep in sorted(names):
        # The members whose place DEP holds, and DEP itself when it was retired with no successor.
        line = [name for name, entry in members.items() if entry.get("killed") and successor(name, members) == dep]
        if not line:
            continue
        taken = None if members.get(dep, {}).get("killed") else next((
            post["revision"] for post in reversed(posts)
            if post.get("kind") == "ready" and post.get("subject", post["agent"]) == dep and post.get("revision")), None)
        for name in line:
            left_behind, stood = withdrawn_commits(name, members, posts)
            for left in left_behind:
                # An earlier step of the work that stood, or of what the successor reports, is part of it.
                if is_ancestor(repo, left, revision, True) and not any(
                        kept and is_ancestor(repo, left, kept, True) for kept in (stood, taken, base)):
                    return name, left
    return None


def project_is_repo(d):
    """Whether the run's project is a Git repository: the only place a shared candidate's commit can be made."""
    project = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    return git(project, "rev-parse", "--git-dir", optional=True) is not None


def project_base(d, repo):
    """The project repository's HEAD commit ID when valid and present in REPO, else None."""
    project = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    head = git(project, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    if not head:
        return None
    commit = head.decode().strip()
    return commit if git(repo, "cat-file", "-e", commit + "^{commit}", optional=True) is not None else None


def carried(repo, member, members, posts, revision, base=None):
    """What `withdrawn_in` finds in MEMBER's commit REVISION among the members it waits for, directly or through
    another. What a retired member left unpassed must not ride into the candidate on the commit of a member that came
    after it, however far down the chain: the report is waived by the retirement, the work is not."""
    return withdrawn_in(repo, upstream(member, members), members, posts, revision, base)


def lineage(name, members):
    """@NAME and every member whose place it holds, in roster order."""
    return [one for one in members if successor(one, members) == name]


def lineage_commits(name, members, posts):
    """Every commit @NAME's piece was reported with or handed over at, by whoever held it."""
    line = lineage(name, members)
    return [commit for one in line for commit in earlier_commits(one, posts)] + [
        members[one]["predecessor_commit"] for one in line if isinstance(members[one].get("predecessor_commit"), str)]


def member_worktree(project, agent):
    """(folder, HEAD) of the worktree Git registers as `agent-<AGENT>`, or None. Git failing is a ValueError."""
    folder = head = None
    for line in git(project, "worktree", "list", "--porcelain").decode(errors="replace").splitlines() + [""]:
        if line.startswith("worktree "):
            folder, head = line[len("worktree "):], None
        elif line.startswith("HEAD "):
            head = line[len("HEAD "):]
        elif not line and folder and os.path.basename(folder) == "agent-" + agent:
            return folder, head
    return None


def predecessor_work(d, name, members, posts, stood):
    """(the commit @NAME's successor builds on or None, the lines its BRIEF says of @NAME's work). Read before @NAME is
    retired, from its own worktree first: that holds what it committed after its last READY. STOOD is its READY commit
    that counts, or None."""
    member, project = members[name], os.path.dirname(os.path.dirname(os.path.abspath(d)))
    if (member.get("role") != "worker" or member.get("writes") == "0" or kind_of(member) in READ_ONLY
            or not (member.get("isolated") == "1" or project_is_repo(d))):
        return None, []
    commit, notes = None, []
    try:
        found = member_worktree(project, member["id"]) if member.get("id") else None
        if found:
            folder, head = found
            if head and not is_ancestor(project, head, "HEAD"):  # one the project holds is no work of its own
                commit = head
            import verify  # late: verify.py imports this module
            repo = verify.repository(verify.Path(project))
            loose = verify.pending_changes(verify.Path(folder), repo and repo[1], timeout=20)
            if loose:
                notes.append("%d uncommitted file(s), in no commit, are left in %s: %s%s. Take over what is still needed." % (
                    len(loose), folder, ", ".join(map(shown, loose[:5])), " and more" if len(loose) > 5 else ""))
    except (ValueError, OSError) as error:
        notes.append("Git could not read @%s's worktree (%s), so later commits or uncommitted files of its own there are "
                     "unknown: look before you build." % (name, " ".join(str(error).split())[:200]))
    handed = member.get("predecessor_commit")
    commit = commit or next(reversed(earlier_commits(name, posts)), None) or handed
    if not commit:
        return None, notes
    failed = [one for held in lineage(name, members) for one in earlier_commits(held, posts) if one != stood
              and is_ancestor(project, one, commit) and not (stood and is_ancestor(project, one, stood))]
    notes.insert(0, "You build on its commit %s.%s" % (commit, " It holds %s, which had not passed: fix that work forward."
                                                      % failed[-1][:12] if failed else ""))
    if handed and handed != commit and not is_ancestor(project, handed, commit):
        notes.append("That commit does not hold %s, which @%s was handed and never merged." % (handed[:12], name))
    return commit, notes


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


# The model and effort each agent type runs at unless the roster says otherwise.
DEFAULTS = {"worker": ("sonnet", "medium"), "verifier": ("sonnet", "medium"), "explorer": ("haiku", "medium"),
            "investigator": ("opus", "medium"), "architect": ("opus", "high"), "designer": ("opus", "high")}
# The newest model of each family, as hooks/models.ts (LATEST) holds it; tests/parity.json carries the one table both read.
LATEST = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5", "fable": "claude-fable-5-2"}
# Specialists read and report through the board tool. A designer is a profile that writes files, like a worker.
READ_ONLY = {"explorer", "investigator", "architect"}
PROFILES = {*READ_ONLY, "designer"}
FAMILIES = ("haiku", "sonnet", "opus", "fable")
LIMITS = {"max_effort", "advisor", "max_workers", "max_members", "budget", "member_budget", *FAMILIES}
INHERITED = ("role", "group", "profile", "writes", "depends", "after", "owns", "paths", "model", "effort", "consult", "size", "reviews",
             "after_checks", "milestone")
MEMBER_FIELDS = {*INHERITED, "id", "killed", "isolated", "budget", "why", "apart"}  # why: the reason it was retired
# A branch counts as work the run may repeat while its newest commit is this recent, and only the newest few are read.
# The folder of a candidate's integration checkout, in its run folder.
INTEGRATION = "integration-%s"
APART_DAYS = 30
APART_MOST = 20
APART_SCAN = 200  # branch tips work_apart reads at most, the results aside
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
            member.get("owns", ""), set(claims(member)), set(dependencies(member)))


def writes(entry):
    """Whether ENTRY is an active writer, whose paths= keep every other member out: the members the hooks' Edit guard
    holds a claim against."""
    return (entry.get("role") == "worker" and not entry.get("killed") and entry.get("writes") != "0"
            and entry.get("consult") != "1" and kind_of(entry) not in READ_ONLY)


def changed_files(home, revision, base, exclude):
    """[(name, path)] for each file REVISION changes from BASE, its work's start, and still holds otherwise than each
    of EXCLUDE (`own_range`'s), so a file a dependency's merged commit brought in unchanged is not the member's. The net
    diff, merges included: an edit made inside a merge commit is the member's, a file committed and removed again is
    not. NAME as Git names it from the repository's root, PATH from the project folder, or None for a file outside it.
    None when Git could not list them."""
    import verify  # late: verify.py imports this module
    names = None
    for point in (base, *exclude):
        listed = verify.git(home, "diff", "--no-renames", "--name-only", "-z", "%s...%s" % (point, revision), optional=True)
        if listed is None:
            return None
        found = {os.fsdecode(name) for name in listed.split(b"\0") if name}
        names = found if names is None else names & found
    prefix = verify.git(home, "rev-parse", "--show-prefix", optional=True)
    if prefix is None:
        return None
    prefix = os.fsdecode(prefix.rstrip(b"\n"))
    return [(name, name[len(prefix):] if name.startswith(prefix) else None) for name in sorted(names)]


def run_start(d, repo, start):
    """The commit the run's work starts after in REPO, or None: START, the project's HEAD when `init` ran (a run from
    before 0.4.12 recorded none, and goes by the commit its quick checks started on), or, once a candidate landed, the
    commit it landed as. What came before it is nobody's work in this run."""
    import verify  # late: verify.py imports this module

    def read(name):
        try:
            with open(os.path.join(d, name), encoding="utf-8") as f:
                found = json.load(f)
            return found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            return {}
    start = start or read(verify.START_FILE).get("head")
    landed = landed_commit(read(VERIFICATION_FILE))
    found = [commit for commit in (start, landed) if isinstance(commit, str) and COMMIT.fullmatch(commit)
             and verify.git(repo, "cat-file", "-e", commit + "^{commit}", optional=True) is not None]
    if len(found) == 2 and is_ancestor(repo, found[0], found[1]):
        return found[1]
    return found[0] if found else None


def off_claims(name, member, members, files):
    """[(name, why)] for each of FILES (from `changed_files`) that NAME may not change, judged as the hooks' Edit guard
    judges an edit: another active writer's claim keeps it out, and with paths= of its own only what they cover is its."""
    own, refused = claims(member), []
    for shown, path in files:
        other = None if path is None else next(((n, c) for n, e in members.items()
                                                 if n not in (name, COORDINATOR) and writes(e)
                                                 for c in claims(e) if path_covers(c, path)), None)
        if other:
            refused.append((shown, "claimed by @%s, paths=%s" % other))
        elif own and (path is None or not any(path_covers(c, path) for c in own)):
            refused.append((shown, "outside its paths=%s" % ",".join(own)))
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
                # A folder claims everything under it.
                low, other_low = mine.casefold(), theirs.casefold()
                if low == other_low or low.startswith(other_low + "/") or other_low.startswith(low + "/"):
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
    if name == COORDINATOR and {"id", "killed", "depends"} & changes.keys():
        raise ValueError("the coordinator cannot be assigned an agent address, retired, or made dependent")
    if "killed" in changes and changes["killed"] != "1":
        raise ValueError("use killed=1 to retire a member, or replace to register a successor")
    if member.get("after_checks") and member.get("role") != "verifier" and {"role", "after_checks"} & changes.keys():
        raise ValueError("after_checks= is a verifier's: 1 starts it only once the detached checks pass, 0 at the last READY")
    for flag in ("writes", "consult", "isolated", "after_checks"):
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


def commit_before(project: str, ref: str, tip: str, before: int) -> str:
    """The commit the branch REF, now at TIP, held at BEFORE; "" for none, and for a remote's HEAD, which names another branch."""
    import verify  # late: verify.py imports this module
    if ref.endswith("/HEAD"):
        return ""
    # Strictly before: a commit made in the second the run began may be the run's own, and this guards nothing.
    held = verify.git(project, "rev-list", "-1", f"--before={before - 1}", tip, optional=True)
    return held.decode().strip() if held else ""


def held_apart(project: str, start: str, tip: str, prefix: str) -> "dict | None":
    """What the commit TIP holds that START does not: {"commits", "files"}, FILES named from the project folder PREFIX
    (None for one outside it). None when it holds nothing more, or Git cannot say."""
    import verify  # late: verify.py imports this module
    count = verify.git(project, "rev-list", "--count", f"{start}..{tip}", optional=True)
    names = verify.git(project, "diff", "--name-only", "-z", f"{start}...{tip}", optional=True)
    # What the branch changed and START holds otherwise: a change that landed squashed leaves its branch behind
    # with the same content, and that is no work the run could repeat.
    differs = verify.git(project, "diff", "--name-only", "-z", start, tip, optional=True)
    if not count or not int(count.strip() or 0) or names is None or differs is None:
        return None  # merged already, or unreadable
    still = set(differs.decode(errors="replace").split("\0"))
    files = [name[len(prefix):] if name.startswith(prefix) else None
             for name in names.decode(errors="replace").split("\0") if name and name in still]
    return {"commits": int(count.strip()), "files": files} if files else None


def work_apart(project: str, start: str, before: "int | None" = None) -> "list[dict]":
    """The branches, local and the remotes', that hold commits START does not, newest first: [{"ref", "commits",
    "newest", "files"}], FILES from the project folder (None for one outside it). Only those committed to within
    APART_DAYS, at most APART_MOST, and of each only what was committed by BEFORE, the moment the run began: what a
    member of the run commits on its own branch is the run's work, not work done elsewhere. [] when Git cannot say: this saves tokens, it guards nothing, so it never stops a
    run it cannot read. Seen live: a run started beside a draft branch that already held two of its fixes, and two
    workers and a verifier were paid to write them again."""
    import verify  # late: verify.py imports this module
    if not start:
        return []
    # Git leaves out the branches START already holds, and reads at most APART_SCAN: each costs Git commands below,
    # under the board lock, on every paths= update. A START Git cannot read fails the listing, and so finds nothing.
    listed = verify.git(project, "for-each-ref", "--sort=-committerdate", f"--no-merged={start}", f"--count={APART_SCAN}",
                        "--format=%(refname)%00%(objectname)%00%(committerdate:unix)", "refs/heads", "refs/remotes", optional=True)
    prefix = verify.git(project, "rev-parse", "--show-prefix", optional=True)
    if listed is None or prefix is None:
        return []
    before = int(time.time()) if before is None else before
    prefix, oldest = prefix.decode().strip(), before - APART_DAYS * 86400
    found, seen = [], set()
    for line in listed.decode(errors="replace").splitlines():
        ref, _, rest = line.partition("\0")
        tip, _, when = rest.partition("\0")
        if len(found) >= APART_MOST or not when.isdigit() or int(when) < oldest:
            break  # newest first: everything after is older still
        tip = commit_before(project, ref, tip, before)
        if not tip or tip in seen:
            continue
        seen.add(tip)
        apart = held_apart(project, start, tip, prefix)
        if apart:
            found.append({"ref": ref.split("/", 2)[2], "commits": apart["commits"], "newest": int(when), "files": apart["files"]})
    return found


def repeats_work(d: str, state: dict, name: str, member: dict) -> "str | None":
    """The refusal of a writer's paths= that a branch outside the run's start has already changed, or None. `apart=`
    names the branches the member's work knowingly stands apart from."""
    if not writes(member) or member.get("killed") or not claims(member) or not state.get("start") or not state.get("started_at"):
        return None
    known = {ref.strip() for ref in member.get("apart", "").split(",") if ref.strip()}
    project = os.path.dirname(os.path.dirname(os.path.abspath(d)))
    for branch in work_apart(project, state["start"], state.get("started_at")):
        if branch["ref"] in known:
            continue
        hit = next((path for path in branch["files"] if path is not None and any(path_covers(c, path) for c in claims(member))), None)
        if hit:
            return ("@%s claims %s, which %s has changed in %s this run's start does not hold (newest %s): the work may be done there "
                    "already. Start the run from that branch or merge it first; or, if this work stands apart from it, register "
                    "with apart=%s. Nothing was changed"
                    % (name, hit, branch["ref"], "%d commit%s" % (branch["commits"], "" if branch["commits"] == 1 else "s"),
                       time.strftime("%Y-%m-%d", time.localtime(branch["newest"])), ",".join(sorted(known | {branch["ref"]}))))
    return None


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
    team = team_of(state["members"])
    workers = sum(1 for m in team.values() if m.get("role") != "verifier")
    return workers, len(team)


def family_limit_errors(state):
    limits, team = state.get("limits", {}), team_of(state["members"])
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


def unread_of(name, members, posts):
    return [p["seq"] for p in posts if p["seq"] > members[name]["last_read_seq"] and name in p["to"]]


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


def verified_pass(d, verifier, named):
    """The current candidate when NAMED is its id and this verifier's pass of it holds; else False. With detached
    checks, a pass of a candidate whose checks are green, for this digest, is this verifier's from here on: the caller
    records `verified_by` once nothing else refuses the verdict."""
    candidate = table_of(d)
    if not candidate or candidate.get("candidate") != named:
        return False
    if candidate.get("verified_by") != verifier:
        candidate = claimed_pass(d, verifier, candidate)
        if not candidate:
            return False
    stale = stale_pass(d, candidate)
    if stale:
        sys.exit("that pass is void: %s. Give the verdict blocked, or post a note, and wait for a new candidate." % stale)
    return candidate


def claimed_pass(d, verifier, candidate):
    """CANDIDATE as VERIFIER's pass would leave it, when its checks ran detached and passed (or it has none), or when it
    holds a preserved pass VERIFIER carries, or False. A verifier replaced between its test and its verdict files that
    pass itself (`verify.pass_claims`): the result is its now, and no candidate is left with a pass nobody may post."""
    import verify  # late: verify.py imports this module
    check, named, by = candidate.get("check"), candidate.get("candidate"), candidate.get("verified_by")
    if isinstance(check, dict) and check.get("state") != "green":
        sys.exit("candidate %s's checks are %s: a pass needs them green for this candidate. Wait for the CANDIDATE post "
                 "that reports them green; report anything else as blocked or as a note." % (named, check.get("state")))
    green = isinstance(check, dict) and check.get("token") and check.get("digest") == candidate.get("digest")
    claimed = verify.pass_claims(d, candidate, verifier) if by else ""
    # An orphaned pass has no verifier left to post its verdict. Where its checks ran detached and are green for this
    # candidate, they are the evidence a `test` would add, so the verdict is all that is missing; a shared candidate's
    # renewal is `test`'s to run, and this refusal names it.
    carried = claimed == "heir" or (claimed == "orphan" and green)
    if by and not carried:
        if claimed == "orphan":
            how = ("run test on it and post the pass it records" if "check" not in candidate else
                   "prepare the candidate again so its checks test these files, then post your verdict")
            sys.exit("candidate %s's pass has no verifier left to post it: %s" % (named, how))
        sys.exit("candidate %s was already passed by @%s: post no verdict on it, only what your own review finds" % (named, by))
    if not (green or candidate.get("no_checks") or carried) or not verify.is_active_verifier(d, verifier):
        return False
    return {**candidate, "verified_by": verifier, "verifier_active": True}


def stale_pass(d, candidate, closed=False):
    """Why CANDIDATE's pass no longer holds, or None while it does. A pass describes the sources and reports it ran on:
    a change since then voids it, accepted or not. A closed run keeps the answer `close` recorded."""
    if closed:
        return candidate.get("stale")
    import verify  # late: verify.py imports this module
    if (retired := verifier_gone(d, candidate)):
        return retired
    try:
        verify.check_current(verify.Path(d), candidate)
    except (ValueError, OSError, KeyError, TypeError) as error:
        return str(error) or type(error).__name__
    return None


def verifier_gone(d, candidate):
    """Why CANDIDATE's pass no longer holds when the verifier that gave it has left, or None: `accept` takes a pass
    only from a verifier active when it gave it (verify.pass_holds), so neither does anything that judges one here."""
    import verify  # late: verify.py imports this module
    by = candidate.get("verified_by")
    if not by or verify.pass_holds(d, candidate):
        return None
    return "@%s, who passed it, is no longer an active verifier, so `accept` takes no pass of its" % by.lstrip("@")


STALE_CHECK_S = 30


def recent_stale_pass(d, candidate, count):
    """stale_pass for attention, which every board change asks: the answer is kept beside the run for STALE_CHECK_S
    while the candidate, its attempt and the number of posts are the same, since it reads every source file.
    shortcut: an edit no post reports shows up to STALE_CHECK_S late here; `accept` and a VERIFIED post always check
    anew. Upgrade to a stat-based fingerprint if that delay is ever felt."""
    if (retired := verifier_gone(d, candidate)):  # a retirement adds no post, so the kept answer would not see it
        return retired
    key, path = [candidate.get("candidate"), candidate.get("attempt"), count], os.path.join(d, ".stale-pass.json")
    try:
        with open(path, encoding="utf-8") as f:
            kept = json.load(f)
        if kept["key"] == key and 0 <= time.time() - kept["at"] < STALE_CHECK_S:
            return kept["stale"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    stale = stale_pass(d, candidate)
    try:
        atomic_write(path, json.dumps({"key": key, "at": time.time(), "stale": stale}))
    except OSError:
        pass  # asked again next time
    return stale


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


def void_pass(d, members, rejected_names=()):
    """A verifier's rejection withdraws the pass of the candidate on the table: only a fresh test restores it. A NOT
    PASSED naming only workers a partial candidate does not hold leaves that candidate's pass alone."""
    path = os.path.join(d, VERIFICATION_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            candidate = json.load(f)
    except (FileNotFoundError, ValueError):
        return
    if (isinstance(candidate, dict) and candidate.get("partial") and rejected_names
            and not set(rejected_names) & held(candidate, members)):
        return
    if isinstance(candidate, dict) and not candidate.get("accepted") and (
            "verified_by" in candidate or "verifier_active" in candidate or "attempt" in candidate):
        candidate.pop("verified_by", None)
        candidate.pop("verifier_active", None)  # a record naming no verifier holds no flag either
        candidate.pop("attempt", None)
        atomic_write(path, json.dumps(candidate, indent=2))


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


def fork_point(repo, ref):
    """The commit branch REF started from, as the "branch: Created from" entry of its reflog records it, or None."""
    log = git(repo, "reflog", "show", "--format=%H %gs", ref, "--", optional=True) or b""
    created = [commit.decode() for commit, _, subject in (line.partition(b" ") for line in log.splitlines())
               if subject.startswith(b"branch: Created from")]
    return created[-1] if created and COMMIT.fullmatch(created[-1]) else None


def checkout_start(here):
    """Where the checkout at HERE began: where its branch started, or, detached in a linked worktree, the commit the
    worktree was made at, the oldest entry of its own HEAD reflog. None when neither is known."""
    branch = git(here, "symbolic-ref", "-q", "HEAD", optional=True)
    if branch:
        return fork_point(here, branch.decode().strip())
    dirs = git(here, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir", optional=True)
    if not dirs or len(set(dirs.splitlines())) < 2:  # the main checkout's HEAD reflog goes back to the first commit
        return None
    log = (git(here, "reflog", "show", "--format=%H", "HEAD", "--", optional=True) or b"").split()
    return log[-1].decode() if log and COMMIT.fullmatch(log[-1].decode()) else None


def branch_starts(repo, revision):
    """Where each branch whose tip is REVISION started."""
    refs = git(repo, "for-each-ref", "--format=%(refname)", "--points-at", revision, "refs/heads/", optional=True) or b""
    return [start for ref in refs.decode(errors="replace").splitlines() if (start := fork_point(repo, ref))]


def fresh(repo, start, earlier):
    """START, unless it holds one of EARLIER, the member's own commits reported before: a branch made from its own work
    (a fix begun on a new branch after a rejection) began inside that work, not before it."""
    if not start or not COMMIT.fullmatch(start):
        return None
    return None if any(is_ancestor(repo, commit, start) for commit in dict.fromkeys(earlier)) else start


def earlier_commits(name, posts):
    """The commits NAME has reported READY with."""
    return [post["revision"] for post in posts if post.get("kind") == "ready" and post.get("revision")
            and post.get("subject", post["agent"]) == name]


def own_range(repo, revision, starts, merged, earlier=(), floor=None):
    """BASE and EXCEPT of a READY for REVISION, which `changed_files` reads. BASE is whichever of the project's HEAD and
    the commits the member's branch started from (STARTS, less any that holds one of EARLIER, its own reported commits)
    meets REVISION highest, or FLOOR, the run's start, when none meets it at or after FLOOR: nothing before the run is
    the member's. EXCEPT is each other start that still hides something, and each of MERGED (other members' reported
    commits) REVISION holds and BASE does not. (None, []) when no base is known at all."""

    def ancestor(older, newer):
        return is_ancestor(repo, older, newer)

    cuts = {}  # each candidate base, with the commit it meets REVISION at
    head = git(repo, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    head = head.decode().strip() if head else None
    if head and not ancestor(revision, head):  # a HEAD that holds the commit hides all of it
        met = git(repo, "merge-base", head, revision, optional=True)
        if met:
            cuts[head] = met.decode().split()[0]
    for start in dict.fromkeys(starts):  # a start equal to REVISION would hide the whole report: it is no start of this work
        if start and start not in cuts and start != revision and ancestor(start, revision) and fresh(repo, start, earlier):
            cuts[start] = start
    base = None
    for commit, cut in cuts.items():  # HEAD first: it stays the base unless a start meets the commit above it
        if base is None or (cut != cuts[base] and ancestor(cuts[base], cut)):
            base = commit
    if floor and (base is None or not ancestor(floor, cuts[base])):
        base = floor
    if base is None:
        return None, []
    rest = [commit for commit, cut in cuts.items() if commit != base and not ancestor(cut, base)]
    for commit in dict.fromkeys(merged):
        if (commit and COMMIT.fullmatch(commit) and commit not in rest and commit not in (base, revision)
                and ancestor(commit, revision) and not ancestor(commit, base)):
            rest.append(commit)
    return base, rest


def successor(name, members):
    seen = set()
    while name in members and members[name].get("killed") and members[name].get("replaced_by") and name not in seen:
        seen.add(name)
        name = members[name]["replaced_by"]
    return name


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
    if member.get("milestone_held") == "1" or member.get("killed") or member.get("ceiling") or member.get("paused"):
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
                "failing-before": "a check the start commit fails the same way"}


def suppression_of(occasion, successor_now, rejects_now):
    """The reason OCCASION wakes nobody where the rules would have, or None: the same decision with every suppression
    out of the way is what says a wake was held back rather than never owed.

    Two of the three routes are the wake rules' own decisions and nothing was routed to an owner; only a check the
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


def run_file(d, name):
    """NAME inside run folder D, which must be a folder holding a run: refuse anything that would walk out of it."""
    folder = os.path.realpath(d)
    if not os.path.isfile(os.path.join(folder, "members.json")):
        raise OSError("not a run folder")
    path = os.path.join(folder, name)
    if not path.startswith(folder + os.sep) or os.path.dirname(path) != folder:
        raise OSError("not a run file")
    return path


def saved_keys(stored):
    """The decision keys a stored ledger (SUPPRESSED_FILE's contents) holds: {"keys": [...]} as written now, or the
    list of "seq:why" keys older runs wrote."""
    keys = stored.get("keys") if isinstance(stored, dict) else stored
    return {key for key in keys if isinstance(key, str)} if isinstance(keys, list) else set()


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
        with open(run_file(d, SUPPRESSED_FILE), "w", encoding="utf-8") as f:
            json.dump({"keys": sorted(keys)}, f)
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
    if member.get("start_now") == "1":  # the coordinator's brief released its hold: its work is what it was asked for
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


def one_of(value, allowed, what):
    if value not in allowed:
        raise ValueError("%s is one of %s, not %r" % (what, ", ".join(allowed), value))
    return value


# A verdict's or a READY's text fields are kept twice, in its text and its fields: bounded, so one record stays a
# small part of what `tail` returns, and a defect's evidence points to a log rather than holding it.
EVIDENCE_MAX, NOTE_MAX, FINDINGS_MAX = 4_000, 12_000, 40


def plain(text, what, limit):
    """TEXT when every reader can take it: UTF-8 can carry it (JSON can escape a lone surrogate, which no read could
    print), and it is at most LIMIT characters. Raises ValueError otherwise."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("%s holds a character UTF-8 cannot carry, such as a lone surrogate" % what) from None
    if len(text) > limit:
        raise ValueError("%s is %d characters, over %d: put the rest in a file and name its path" % (what, len(text), limit))
    return text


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


def fenced(lines):
    """The indexes of LINES inside a fenced code block, the fence lines included: a pasted log or traceback there is
    quoted output, and no line of it raises, answers or rules on a finding."""
    opened, found = None, set()
    for index, line in enumerate(lines):
        mark = re.match(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if opened is None:
            if not mark or (mark[1][0] == "`" and "`" in mark[2]):
                continue
            opened = mark[1]
            found.add(index)
            continue
        found.add(index)
        # Only a fence of the opener's own mark, at least as long and with nothing after it, closes the block: a
        # shorter one inside a longer is part of what is quoted.
        if mark and mark[1][0] == opened[0] and len(mark[1]) >= len(opened) and not mark[2].strip():
            opened = None
    return found


def quoted_code(lines):
    return fenced(lines) | {index for index, line in enumerate(lines) if re.match(r"^(?: {4}| {0,3}\t)", line)}


def unfenced(text, *, include_indented=False):
    lines = text.split("\n")
    quoted = quoted_code(lines) if include_indented else fenced(lines)
    return "\n".join("" if index in quoted else line for index, line in enumerate(lines))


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


def attention(state, posts, d=None):
    """What needs someone, each item naming the post that shows it, and a view of every member."""
    members = state["members"]
    team, ready = team_of(members), readiness(members, posts)
    items, asked = [], {}
    held = waiting_verifiers(d, state)
    if state.get("paused"):
        items.append({"kind": "paused", "member": COORDINATOR, "seq": 0, "text": "The run is paused: " + state["paused"]})
    budget, total = budget_usage(state)
    if budget and total >= budget and state.get("paused") != spent(budget):  # nobody is woken, whatever the pause says
        items.append({"kind": "paused", "member": COORDINATOR, "seq": 0,
                      "text": "The token budget is spent (%s of %s), so nobody is woken. Ask the user for a higher budget; once they name a figure, run limit --raise budget=<tokens>, then resume"
                              % (f"{total:,}", f"{budget:,}")})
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
    for name, failed in repeated(state, posts, found).items():
        # A replacement that has not failed yet carries its predecessor's count and nothing to act on.
        own = any(p["seq"] == failed[-1] and name in rejected(p, members) for p in posts)
        if name in team and own and len(failed) >= REWORK_WARNING:
            step = stronger(state, name)
            items.append({"kind": "rework", "member": name, "seq": failed[-1],
                          "text": (FAILED_IN_A_ROW + ". ") % (name, len(failed)) + (
                              "Replace it once on %s without asking the user: stop its agent, run `replace %s <new name> "
                              "model=%s`, resume if the run is paused (a paused run starts no member), then spawn the "
                              "successor. The count carries over, so the successor's next NOT PASSED pauses the run"
                              % (step.capitalize(), name, step)
                              if step else "Stop the rework and ask the user how to go on")})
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
    for key in tokens.keys() - {COORDINATOR}:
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
    run_cap = cap(state)
    for name, member in team.items():
        if heavy(name, member, posts, run_cap):
            report = max(p["seq"] for p in posts if p["agent"] == name)
            rec_note = (" Its handover record: %s." % handover_path(d, name, member["handover"])) if d is not None and type(member.get("handover")) is int else ""
            items.append({"kind": "heavy", "member": name, "seq": report,
                          "text": "@%s holds %s tokens of context and is not woken any more: each wake would read all of it "
                                  "again, at full price once its cache is cold. Its report is #%d.%s For more work on its piece, "
                                  "replace it: replace %s %s-2" % (name, f"{int(member['held']):,}", report, rec_note, name, name)})
    for name, member in team.items():
        if member.get("paused"):
            items.append({"kind": "member_paused", "member": name, "seq": 0,
                          "text": "@%s is paused: %s. With the user's word, raise it with member %s budget=+<tokens>, then resume %s"
                                  % (name, member["paused"], name, name)})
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
    # Whose agent the engine could start now: a member that never began is a delivery route only for one of these, and
    # the wake rules read the same answer (see `can_receive_turn`).
    startable = set()
    for name, member in team.items():  # briefed, but no agent: a spawn that never happened or was cut off
        owed = unwoken_of(name, members, posts)
        if not member.get("id") and owed and runnable(name, members, posts, ready, held):
            startable.add(name)
            items.append({"kind": "unstarted", "member": name, "seq": owed[0],
                          "text": "@%s has a brief and no agent. Start it once with Agent; the hooks record its id "
                                  "(run member %s id=<agent id> only if status still shows none)" % (name, name)})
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
        return verdict_word(post, members) == "VERIFIED" and not post.get("partial")

    verified = [p for p in posts if passed(p)]
    candidate = None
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
        why = recent_stale_pass(d, candidate, len(posts))
        if why:
            items.append({"kind": "stale", "member": candidate["verified_by"], "seq": verified[-1]["seq"] if verified else 0,
                          "text": "The pass of candidate %s no longer holds: %s" % (candidate.get("candidate"), why)})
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
    if isinstance(owed, dict) and (owed.get("failed") or (d is not None and not waiter_running(d))):
        items.append({"kind": "dispatch", "member": COORDINATOR, "seq": 0,
                      "text": "The planned candidate was never prepared: %s. Run dispatch to prepare it now" % (
                          owed.get("failed") or "the background step that waits for the verification lock ended before "
                          "the lock was free")})
    closed = bool(state.get("closed"))
    if closed:  # a finished run asks for nothing: what was left open is history
        items, asked = [], {}
    view = {name: {"type": kind_of(member), "model": model_of(member), "effort": effort_of(member),
                   "depends": dependencies(member), "owns": member.get("owns", ""),
                   "ready": name in ready,
                   "blocked_on": [] if closed or name in ready or member.get("killed") else unmet(member, members, ready),
                   "asked": asked.get(name, 0), "unreachable": not closed and name in awake and unreachable(name, members, posts),
                   "paused": bool(member.get("paused")), "heavy": not closed and heavy(name, member, posts, cap(state))}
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
    cand_table = table_of(d) if not closed and d is not None else None
    rta = None if cand_table is None else ready_to_accept(d, posts, members, cand_table)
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
        and cand_table.get("mode") == "shared" and project_is_repo(d)) else None
    rests = not commit_owed and not [item for item in items if item["kind"] not in INFORMATIONAL] and resting(d, state, posts)
    # A run nothing is left to do in, every member's report on the board, is done too though nothing landed: the idle
    # wake would ask its coordinator to find work there is none of. Seen 2026-12-19: two seconds after the last
    # investigator's report, a wake ran `board pause` and nothing else.
    done = idle_complete(state, posts, items, bool(landed_commit(candidate)))
    if (closed or state.get("paused") or rta is not None or has_claim or bool(gates) or rests or done or commit_owed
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
                 "waiting_on": sorted({item["kind"] for item in items})}
    report = {"items": items, "members": view, "sent": sent, "unread": unread, "unread_through": through,
              "check": check_now, "gates": gates, "policy": policy, "ready_to_accept": rta,
              "coordinator_wake": coord_wake, "quiet": quiet, "resting": bool(rests),
              "approved": dict(state.get("approved") or {}), "closed_by": state.get("closed_by"),
              "accept": wake_policy["accept"],
              "commit_owed": commit_owed,
              "candidate_mode": (cand_table or {}).get("mode") if rta else None,
              # Whether a shared candidate's commit exists to be made: a project that is no Git repository lands it
              # another way, so the step below must not promise one.
              "repository": project_is_repo(d) if rta else None}
    # The one line a wake lands as: what to do next, from the items just built (the pane and the carried page read it).
    report["next_action"] = next_action(report)
    return report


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

# What each attention item asks the coordinator to do, in one line: what a wake lands as a decision instead of a page
# to read. `{where}` is the post or the item the reason points at. Mirrors hooks/text.ts NEXT_ACTIONS is not needed:
# the line is the board's, carried in `attention --json` and in the attention block a read prints.
NEXT_ACTIONS = {
    "paused": "settle why the run is paused and resume it ({where})",
    "question": "answer the question at {where}, or take it to the user",
    "unread": "read the board from {where} and act on it",
    "review": "rule on the report at {where}",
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
}


def accept_step(report, candidate):
    """What accepting CANDIDATE takes, from the report's effective acceptance policy, its approvals and how the
    candidate lands: the user's word first when accepting is theirs and none is recorded for this candidate, since the
    verify would be refused and name no step; then the commit a shared candidate still needs, its work lying in the
    checkout uncommitted until it is made, where an isolated one is in the checkout once accepted. `accept` is the
    stricter of the run's policy and a started milestone's (see `attention`), and a report written before the mode
    existed falls back to the run's own wording."""
    asked = report.get("accept", (report.get("policy") or {}).get("accept"))
    approved = report.get("approved") if isinstance(report.get("approved"), dict) else {}
    if asked == "user" and approved.get("accept") != candidate:
        return "ask the user to approve candidate %s with /swarm-approve accept, then accept it" % candidate
    if report.get("candidate_mode") == "shared" and report.get("repository") is False:
        return ("accept candidate %s with verify and land it as its accept prints: this project is no Git repository, "
                "so no commit follows" % candidate)
    if report.get("candidate_mode") == "shared":
        return ("accept candidate %s with verify, then commit it by the command its accept prints: a shared candidate "
                "lands on that commit" % candidate)
    return "accept candidate %s with verify, then report it landed" % candidate


def next_action(report):
    """The one line saying what the coordinator does next: the candidate waiting on its acceptance, else the first item
    that asks somebody to move (the two that only tell of a state ask nothing), else nothing.

    Written from the report's structured items alone, so a wake that still lands carries a decision and not a re-read."""
    ready = report.get("ready_to_accept")
    if ready:
        return {"kind": "accept", "member": COORDINATOR, "seq": 0, "text": accept_step(report, ready)}
    item = next((one for one in report.get("items") or [] if one.get("kind") not in INFORMATIONAL), None)
    if item is None:
        owed = report.get("commit_owed")
        if owed:
            return {"kind": "commit", "member": COORDINATOR, "seq": 0,
                    "text": "commit the accepted candidate %s by the command its acceptance printed: the checkout holds "
                            "it uncommitted until then" % owed}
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


def attention_text(report):
    lines = ["[%s] %s%s" % (item["kind"], "#%d " % item["seq"] if item["seq"] else "", item["text"]) for item in report["items"]]
    tail = "%d item(s) need attention; `show --post=N` prints one post" % len(lines) if lines else "nothing needs attention"
    next_line = next_action_text(report)
    return "\n".join([*lines, tail] + ([next_line] if next_line else []))


def budget_usage(state):
    budget = int(state.get("limits", {}).get("budget", "0"))
    total = sum(state.get("usage", {}).get("tokens", {}).values())
    return budget, total


def budget_pause(state):
    """Whether the run's pause is its budget's, by the field that says why it paused."""
    if "paused_by" in state:
        return state["paused_by"] == "budget"
    # Legacy: a pause set before 0.4.12 has no `paused_by`; its reason is the board's own `spent` text.
    return str(state.get("paused", "")).startswith("token budget of ")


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


def member_generation(member):
    """How many replacements back MEMBER is: 0 for one started under its own name, and for a roster from before 0.8.0
    that has no `generation` at all (tests/parity.json `generations`). A count written as a whole float is the number
    it names, as an assignment is; a bool, a fraction, a string or a negative is no count."""
    generation = member.get("generation")
    whole = type(generation) is float and generation.is_integer()
    return int(generation) if (type(generation) is int or whole) and generation >= 0 else 0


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
    """{name: the keys its usage is kept under}, the coordinator's included."""
    return {name: {COORDINATOR} if name == COORDINATOR else usage_keys(member) for name, member in members.items()}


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
    its own bound by adding members. Never stored at or below what is used: that would pause the run at once."""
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
    total = min(sum(shares.values()) + coordinator + reserve, AUTO_MAX)
    if total > budget_usage(state)[1]:
        state.setdefault("limits", {})["budget"] = str(total)


def pause_over_budget(state, names):
    """Pauses each of NAMES already at its own budget, as `account` does when a turn crosses it: a budget lowered
    under what a member has spent stops it now, not a turn later."""
    for name in names:
        member = state["members"][name]
        own = member_budget(state, member)
        if (name != COORDINATOR and not member.get("killed") and member.get("id") and own
                and used_by(state, member) >= own):
            # Already paused, it keeps its pause, under the budget now in force, as the run's own pause does.
            was, member["paused"] = member.get("paused"), spent(own)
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


# What a report spent before weighting, and what started its turn: `<wake>:<fresh input>,<cache writes>,<cache reads>,<output>`.
# A step's report ends with the context that step read (`,<held>`): a turn's end sums several steps and says none.
USAGE_DETAIL = re.compile(r"([a-z]+(?:\+[a-z]+){0,3}):([0-9]{1,15}),([0-9]{1,15}),([0-9]{1,15}),([0-9]{1,15})(?:,([0-9]{1,15}))?")
TOOLS_DETAIL = re.compile(r"tools=([A-Za-z0-9_-]{1,80}:[1-9][0-9]{0,9}:[0-9]{1,15}(?:,[A-Za-z0-9_-]{1,80}:[1-9][0-9]{0,9}:[0-9]{1,15}){0,11})")
# A read-only member's context past this is read again whole at every wake, and written again whole, at full price,
# once its cache has gone cold. Seen live: three investigators resumed at 290k cost about 0.9M before one tool call.
# The hooks hold the same figure (CONTEXT_STOP) and stop such a member's tools there.
CONTEXT_STOP = 200_000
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
    A roster from before 0.8.0 has no `last_step_at`, and a member that never stepped has no cache of its own to
    lose: neither is a cold wake, so the rule never claims a re-read it cannot price.
    """
    last = epoch_second(member.get("last_step_at"))
    return last is not None and now - last > CACHE_TTL_SECONDS
# How the hooks head a member's final report when they put it on the board for it (its turn ended with none there).
HANDBACK = "HAND-BACK"


def is_handback(post):
    """Whether POST is a member's closing report, its own or the hooks' for it: its `handback` field (post
    --handback). Legacy: a post written before 0.4.12 has no `ask` field and no `handback`, so its heading is read."""
    return post.get("handback") is True if "ask" in post else HANDBACK in post["text"][:80]


def heavy(name, member, posts, cap_val=None):
    """Whether waking NAME would only pay for its context again: a member past its context stop whose report is
    on the board. With no report it is woken once more, to write one: its tools are stopped, its work is not lost."""
    stop = context_stop(kind_of(member), cap_val)
    return (stop is not None and not member.get("killed") and int(member.get("held", 0)) >= stop
            and own_report(name, assigned(member, posts)) is not None)


# Provisional figures, from few samples: one run with 15 cold steps. Measure again before auto_handover is on by default.
HANDOVER_READY_HELD = 125_000  # held at a READY that leaves work uncovered
HANDOVER_COLD_HELD = 100_000  # held at a wake whose prompt cache is gone
HANDOVER_GENERATIONS = 2


def at_rest(name, member, posts):
    """Whether NAME answered all it was given: its last report (READY, finding, verdict or hand-back) comes after every
    post to it that it was woken for or read. A member inside a ten-minute build looks as cold as one that ended."""
    report = next((p["seq"] for p in reversed(posts) if p["agent"] == name and (
        p.get("kind") in ("ready", "finding") or "outcome" in p or is_handback(p))), None)
    given = max(member.get("last_read_seq", 0), member.get("last_nudged_seq", 0))
    return report is not None and not any(report < p["seq"] <= given and name in p["to"] for p in posts)


def handover_due(state, posts, name, now):
    """Why NAME's piece changes hands before NAME is given anything more: "ready", its READY left work uncovered;
    "cold", a wake would buy its context again; or "". The hooks ask nothing of this: `ready` and `claim` alone decide."""
    member = state["members"].get(name)
    if (name == COORDINATOR or not isinstance(member, dict) or policy_of(state)["auto_handover"] != "on"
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
    return "cold" if held >= HANDOVER_COLD_HELD and cold_wake(member, now) else ""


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


def open_gaps(members, posts):
    """[(name, its newest statement's number or None)] for each member stopped at the context ceiling, live or retired,
    whose scope nobody finished: neither it nor a successor down its `replaced_by` chain has, as its newest statement
    on its current assignment, a report whose `uncovered` field is []. A REVISE, a report with outstanding items or
    with no `uncovered` field, and a hand-back (work ran after the report, and it carries no `uncovered`) leave it open."""
    mine = {}
    for post in posts:  # indexed once: a long chain of replacements reads each member's posts once
        mine.setdefault(post["agent"], []).append(post)
    newest = {}
    for name, member in members.items():
        if not isinstance(member, dict):  # a hand-edited roster: no entry to read, and it holds no scope
            continue
        own = assigned(member, mine.get(name, []))
        newest[name] = next((post for post in reversed(own) if post.get("kind") in REPORT_KINDS
                             or is_handback(post)), None)

    def covered(name):
        seen = set()
        while isinstance(members.get(name), dict) and name not in seen:
            seen.add(name)
            if (newest.get(name) or {}).get("uncovered") == []:
                return True
            name = members[name].get("replaced_by")
        return False
    return [(name, (newest.get(name) or {}).get("seq")) for name, member in members.items()
            if isinstance(member, dict) and member.get("ceiling") and not covered(name)]


def owes_uncovered(name, members):
    """Why NAME's READY must carry `uncovered`, or None: it stopped at the context ceiling, or it took over the scope of
    one that did, and its newest report is what says whether that scope is finished, now and after any later report."""
    if members[name].get("ceiling"):
        return "stopped at the context ceiling"
    for gap, member in members.items():
        later, seen = member.get("replaced_by") if member.get("ceiling") else None, {gap}
        while later and later not in seen:
            if later == name:
                return "took over @%s's scope, left at the context ceiling" % gap
            seen.add(later)
            later = members.get(later, {}).get("replaced_by")
    return None


def closeout(state, posts):
    """The summary's `Run closeout` section: at most three lines, and one for each member whose last report left
    something out, each only when the run holds its evidence. Read from the posts and the roster as recorded, so an
    accepted candidate or a resumed run erases none of it."""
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
        if isinstance(left, list) and left:
            lines.append("- Not covered by @%s (report #%d): %s." % (name, report["seq"], "; ".join(one_line(one) for one in left)))
    tokens = state.get("usage", {}).get("tokens", {})
    keys = {name: ks for name, ks in keys_by_name(members).items() if name == COORDINATOR or members[name].get("id")}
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
        if (parts and wakes and all(type(n) is int for n in wakes.values())
                and sum(wakes.values()) == by_name[top]):
            wake = max(wakes, key=wakes.get)
            line += ", most of it on `%s` wakes (%s)" % (wake, f"{wakes[wake]:,}")
        lines.append(line + ".")
    return ["## Run closeout", "", *lines, ""] if lines else []
def compaction_lines(log, cell):
    """The summary's `Compaction` section off the debug log: the coordinator's peak context, each decision, and whether
    the conversation was ever compacted. Nothing when the log holds no compaction line."""
    marks = [entry for entry in log if entry["kind"] == "compaction"]
    if not marks:
        return []
    held = [entry["held"] for entry in log if type(entry.get("held")) is int
            and (entry["kind"] == "compaction" or (entry["kind"] == "step" and entry.get("actor") == COORDINATOR))]
    done, failed = (sum(1 for entry in marks if entry.get("stage") == stage) for stage in ("done", "failed"))
    lines = ["## Compaction", ""]
    if held:
        lines += ["Peak coordinator context: %s tokens." % f"{max(held):,}", ""]
    for entry in marks:
        lines.append("- %s %s%s%s" % (entry["time"][11:19], cell(entry.get("stage") or "?"),
                                      ": " + cell(entry["why"]) if entry.get("why") else "",
                                      " (route: %s)" % cell(entry["route"]) if entry.get("route") else ""))
    return lines + ["", ("The conversation was compacted (%d done)" % done if done else "The conversation was never compacted")
                    + "; %d attempt(s) failed." % failed, ""]


def refusal_lines(log, cell):
    """The summary's `Refusals` section: what the guards turned away, by member, tool and the first line of why."""
    counts = Counter((str(entry.get("member", "")), str(entry.get("tool", "")), str(entry.get("why", entry.get("reason", ""))))
                     for entry in log if entry["kind"] == "refused")
    if not counts:
        return []
    return ["## Refusals", "", "| Member | Tool | Count | Reason |", "| --- | --- | --- | --- |", *(
        "| %s |" % " | ".join(cell(v) for v in ("@" + member if member else "", tool, count, why))
        for (member, tool, why), count in counts.most_common()), ""]


DETAIL_COLUMNS = ("Steps", "Fresh input", "Cache writes", "Cache reads", "Output")

# What the hooks write on an advisor call whose charge they could not read (register.tsx `advised`): `usage: not
# reported` from 0.4.13 on, and the reason among these four from 0.6.4 on.
ADVISOR_UNREPORTED = "not reported"
# Why an advisor call was charged nothing of its own. `own`: the advisor answered on a model its member ran on itself,
# and the host keys usage by model id, so the two share one entry and no figure of the advisor's can be told apart.
# `host`: the host reported no per-agent usage at all. `advisor` and `member`: one side's model id was unknown, so no
# entry could be read for it. `legacy`: a record from before 0.6.4, which stated no reason.
ADVISOR_OWN, ADVISOR_HOST, ADVISOR_MODEL, ADVISOR_MEMBER, ADVISOR_LEGACY = "own", "host", "advisor", "member", "legacy"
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
    ADVISOR_LEGACY: "charge not reported by the host",
}


def advisor_gap(entry, own_models):
    """Why an advisor CALL carries no charge of its own: one of ADVISOR_OWN, ADVISOR_HOST, ADVISOR_MODEL,
    ADVISOR_MEMBER or ADVISOR_LEGACY, or None for a call that failed or a record that states nothing about a charge.
    The reason is read where the hooks wrote one (0.6.4 on); a record from before it carries only `usage`, read the way
    that version meant it: the advisor's model among the ones its member itself ran on puts both in one entry, else no
    figure of the call's can be read."""
    if entry.get("error"):
        return None
    reason = entry.get("reason")
    if isinstance(reason, str) and reason in ADVISOR_REASONS:
        return ADVISOR_REASONS[reason]
    if entry.get("usage") != ADVISOR_UNREPORTED:
        return None
    # A model the record stored as anything but a string names no model of the member's: it falls to the old sentence
    # rather than raising on the membership test, which would take every later export of the run with it.
    model = entry.get("model")
    return ADVISOR_OWN if isinstance(model, str) and model in own_models else ADVISOR_LEGACY


def advisor_own_models(own, keys):
    """The models a member is known to have run on itself, off the roster's `ownModels`: its reports that were not the
    advisor's, summed over a member that restarted on a new address. A record from before that field kept none, and no
    model of a run's is evidence in it either way: its legacy calls keep the host-gap sentence rather than claim a merge
    nothing in the run shows."""
    return {model for key in keys for model in (own.get(key) if isinstance(own.get(key), dict) else ())}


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
    if gap == ADVISOR_MEMBER:
        return ("- %d call(s) by @%s carry no charge of their own: the model @%s itself ran on was reported for none of "
                "their turns, so the advisor's tokens could not be told apart from the member's own. A call whose turn "
                "names its model is charged." % (count, name, name))
    return "- %d call(s) carry no usage: the host did not report their charge." % count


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


def advisor_lines(log, members, keys, cell, own_models=None):
    """The summary's `Advisor` section: the calls, the seconds they took, and the charge the run bears for them — or,
    where it bears none, why not."""
    consulted = [entry for entry in log if entry["kind"] == "advisor"]
    # The advisor's charges by member name, off the log: a member that restarted on a new address keeps them.
    paid = [entry for entry in log if entry["kind"] == "step" and entry.get("wake") == "advisor"]
    if not consulted and not paid:
        return []
    own = {name: advisor_own_models(own_models or {}, addresses) for name, addresses in keys.items()}
    lines = ["## Advisor", "", "| Member | Calls | Seconds | Failed | Model | Input | Output | Charged |",
             "| --- " * 8 + "|"]
    notes = []
    for name in members:
        calls = [entry for entry in consulted if entry.get("member") == name]
        mine = [entry for entry in paid if entry.get("actor") == name]
        if not calls and not mine:
            continue
        gaps = [advisor_gap(entry, own.get(name, set())) for entry in calls]
        charged = advisor_total(mine, "charged")
        counts = ("", "") if not mine else (
            f"{advisor_total(mine, 'input', 'cache_write', 'cache_read'):,}", f"{advisor_total(mine, 'output'):,}")
        first = next((gap for gap in gaps if gap is not None), None)
        lines.append("| %s |" % " | ".join(cell(v) for v in (
            "@" + name, len(calls), round(sum(entry["seconds"] for entry in calls
                                              if type(entry.get("seconds")) in (int, float) and math.isfinite(entry["seconds"]))),
            sum(1 for entry in calls if entry.get("error")),
            ", ".join(sorted({str(entry["model"]) for entry in calls if entry.get("model")})),
            *counts,
            f"{charged:,}" if charged else ADVISOR_CELLS.get(first, "no charge of their own"))))
        notes += advisor_notes(name, calls, gaps)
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
    for name in members:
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
    for name in members:
        if name in modeless:
            lines.append(modeless_note(name, modeless[name], tokens.get(name, 0)))
    if modeless:
        lines.append("")
    return lines


def pre_run_line(log):
    """The lines under Usage for what the coordinator spent before the run began: the charge a turn's end reports,
    which is exactly the part of the turn no step of it reported, and so where the planning done before `init`
    opened the run is billed. Bounded to the first turn — a later turn's end was spent inside the run — and silent
    when that turn's end reported nothing. A record from before the hooks marked their end charge names no model for
    it, which is how 0.6.4's Models section reads such a charge, so that is the fallback — described as a first-turn
    charge of unknown timing, never as planning before the run, which nothing in that record says."""
    first = []
    for entry in log:
        if entry["kind"] == "coordinator-turn":
            break  # the first turn ended: what follows is the run's own work
        if entry["kind"] == "step" and entry.get("actor") == COORDINATOR:
            first.append(entry)
    marked = [entry for entry in first if entry.get("end")]
    if not marked:  # a record from before the mark: the charge that named no model is the turn's end
        marked = [entry for entry in first if not entry.get("model")]
    spent = sum(entry["charged"] for entry in marked if type(entry.get("charged")) is int)
    if not spent:
        return []
    if marked[0].get("end"):
        what = "Before the run: the coordinator's first turn ended with %d charge(s) no step of the run reported" % len(marked)
        why = "the planning it did before `init` opened the run"
    else:  # the start record does not say when in that turn it was spent, and the wording must not either
        what = "Coordinator's first turn: %d charge(s) with no model id" % len(marked)
        why = "a record from before the end mark, so the charge may be planning before `init` or work inside the turn"
    return ["%s, %s tokens in all — %s. Counted once, in the rows above." % (what, f"{spent:,}", why), ""]


def peeked_line(through: int, new: int, remaining: int) -> str:
    """The last line of `read coordinator --peek`, which the hooks read (PEEKED in hooks/text.ts; parity `peeked`)."""
    return "peeked through=%d new=%d remaining=%d" % (through, new, remaining)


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


def account(d, args):
    tools_detail = None
    end = bool(args) and args[-1] == END_CHARGE
    if end:  # last, so a tools= detail before it still reads
        args = args[:-1]
    if len(args) > 4 and args[-1].startswith("tools="):
        tools_detail = parse_tools_detail(args[-1])
        args = args[:-1]
    turn, actor, count = args[:3]
    detail = USAGE_DETAIL.fullmatch(args[3]) if len(args) > 3 else None
    if len(args) > 3 and not detail:
        sys.exit("invalid usage detail")
    # The model that answered, by the id the API reported: a member's own, or its advisor's under the `advisor` wake.
    model = args[4] if len(args) > 4 else ""
    families = args[5].split(",") if len(args) > 5 else []
    if families and (not detail or detail[1] != "advisor" or not model
                     or not set(families) <= {"haiku", "sonnet", "opus", "fable"}):
        sys.exit("invalid advisor families")
    if model and not re.fullmatch(r"[A-Za-z0-9._:@/\[\]-]{1,100}", model):
        sys.exit("invalid model id")
    if not BIND_KEY.fullmatch(turn) or (actor != COORDINATOR and not BIND_KEY.fullmatch(actor)):
        sys.exit("invalid usage key")
    if not re.fullmatch(r"[1-9][0-9]{0,15}", count):
        sys.exit("expected a positive token count")
    state = load_state(d)
    if state.get("closed"):  # a turn that ends after the run did is not the run's
        budget, total = budget_usage(state)
        print(json.dumps({"title": state["title"], "total": total, "budget": budget, "paused": False}))
        return
    usage = state.setdefault("usage", {})
    tokens = usage.setdefault("tokens", {})
    turns = usage.setdefault("turns", {})
    recorded = turn not in turns
    if recorded:
        turns[turn] = int(count)
        tokens[actor] = tokens.get(actor, 0) + turns[turn]
        steps = usage.setdefault("steps", {})
        steps[actor] = steps.get(actor, 0) + 1
        # The member's own clock, read by `stats` to tell a wake that found its prompt cache warm from one that did not.
        stepped = state["members"].get(charged_member(state, actor))
        now = int(time.time())
        # A turn moves the clock only when it is the member's own step on the address it runs under now. An advisor
        # answered in a conversation of its own, an `end=` report bills what earlier steps missed without being one,
        # and a charge that arrives at an address the member was restarted from belongs to the agent that left: all
        # three bill their tokens and none of them says anything about the cache this member left behind.
        own = isinstance(stepped, dict) and not end and (actor == COORDINATOR or actor == usage_key(stepped))
        steps_here = own and not (detail and detail[1] == "advisor")
        # Whether this step found the cache gone, decided here off the roster field `last_step_at` alone and recorded
        # on the step either way: the log then holds what the board decided, warm or cold, instead of a gap a later
        # reader has to guess a TTL and a cache write from.
        cold = steps_here and cold_wake(stepped, now)
        if steps_here:
            stepped["last_step_at"] = now
        if detail:
            # Kept beside the weighted count, never in place of it: budgets and pauses read `tokens` alone.
            row = usage.setdefault("detail", {}).setdefault(actor, {}).setdefault(detail[1], [0] * len(DETAIL_COLUMNS))
            # What the budget took for the row, as it took it: the raw counts weigh to it only within rounding. Kept
            # only for a row counted this way from its first report: one begun by an older version stays an estimate.
            took = usage.setdefault("charged", {}).setdefault(actor, {})
            if row[0] == 0 or detail[1] in took:
                took[detail[1]] = took.get(detail[1], 0) + turns[turn]
            row[:] = [had + more for had, more in zip(row, [1, *map(int, detail.groups()[1:5])])]
            if detail[6]:  # kept on the roster, so it outlasts the hooks' own memory of it across a restart
                run_cap = cap(state)
                pol_handover = policy_of(state)["handover"] == "on"
                for m_name, member in state["members"].items():
                    if member.get("id") and usage_key(member) == actor:
                        member["held"] = int(detail[6])
                        stop = context_stop(kind_of(member), run_cap)
                        if stop is not None and member["held"] >= stop and not member.get("ceiling"):
                            # The assignment's, not the agent's: it outlasts retirement and passes to no successor.
                            member["ceiling"] = "1"
                            if pol_handover:
                                _, acc_posts = load(d, repair=False)
                                reason = "ceiling" if kind_of(member) in READ_ONLY and member["held"] >= CONTEXT_STOP else "cap"
                                write_handover(d, state, acc_posts, m_name, reason, swallow_error=True)
        if model:
            # What each actor really ran on, counted in reports: the roster names a family, and the coordinator none.
            ran = usage.setdefault("models", {}).setdefault(actor, {})
            ran[model] = ran.get(model, 0) + 1
            if detail and detail[1] == "advisor":
                advisors = usage.setdefault("advisorModels", {}).setdefault(actor, [])
                for used in families or [model]:
                    if used not in advisors:
                        advisors.append(used)
            else:
                # The same count without the advisor's reports: the shared one cannot say which of a model's reports
                # were the member's own, so a model only an advisor answered on is no evidence the member ran on it.
                own = usage.setdefault("ownModels", {}).setdefault(actor, {})
                own[model] = own.get(model, 0) + 1
        # Only a retried report repeats a turn, and it does so at once: the oldest entries are never asked about again.
        for old in list(turns)[:-TURNS_KEPT]:
            del turns[old]
    budget, total = budget_usage(state)
    paused = bool(budget and total >= budget and not state.get("paused"))
    if paused:
        state["paused"], state["paused_by"] = spent(budget), "budget"
    result = {"title": state["title"], "total": total, "budget": budget, "paused": paused}
    if not state.get("paused"):
        for ms in (state.get("milestones") if isinstance(state.get("milestones"), list) else ()):
            if isinstance(ms, dict) and ms.get("stage") == "started" and ms.get("budget"):
                ms_used = total - (ms.get("spent_at_start") or 0)
                if ms_used >= ms["budget"]:
                    state["paused"] = ("milestone %s budget of %s spent; raise it with milestone %s "
                                       "--raise budget=<tokens> (the user's figure), then resume"
                                       % (ms["name"], f"{ms['budget']:,}", ms["name"]))
                    state["paused_by"] = "milestone-budget"
                    ms["overrun"] = True
                    result["milestone_paused"] = ms["name"]
                    event(d, "milestone", name=ms["name"], stage="overrun", budget=ms["budget"], used=ms_used)
                break
    # Older runs stored only True for a recorded report, with no amount to echo on a retry.
    if type(turns[turn]) is int:
        result["accepted"] = turns[turn]
    # A member over its own budget stops alone: the others keep running.
    for name, member in state["members"].items():
        own = member_budget(state, member)
        if (name != COORDINATOR and not member.get("killed") and member.get("id") and actor in usage_keys(member)
                and own and used_by(state, member) >= own and not member.get("paused")):
            member["paused"] = spent(own)
            result["member_paused"] = name
    if recorded or paused or "member_paused" in result or "milestone_paused" in result:
        save(d, state)
    if recorded:  # once the roster holds the charge: a retry after a failed save is this step's one line, not its second
        name = charged_member(state, actor)
        event(d, "step", actor=name, charged=int(count), **({"model": model} if model else {}), **(dict(zip(
            ("wake", "input", "cache_write", "cache_read", "output", "held"),
            (detail[1], *(int(n) if n else None for n in detail.groups()[1:])))) if detail else {}),
            **({"tools": tools_detail} if tools_detail else {}), **({"cold": 1 if cold else 0} if steps_here else {}),
            **({"end": True} if end else {}))
    print(json.dumps(result))


def binding_file(root, key):
    if os.path.basename(os.path.abspath(root)) != SWARM_DIR or not BIND_KEY.fullmatch(key):
        sys.exit("invalid run binding")
    return os.path.join(root, ".bindings", key)


def saved_runs(root):
    if not os.path.isdir(root):
        return
    names = (name for name in os.listdir(root) if RUN_NAME.fullmatch(name))
    for name in sorted(names, key=lambda name: (name.rstrip("x")[-15:], name), reverse=True):
        try:
            yield name, load_state(os.path.join(root, name))
        except (OSError, ValueError):
            continue


TURN_OUTCOMES = ("decided", "relayed", "noop")  # a `coordinator-turn` event's, as the hooks decide it from its tool calls


def stamp_of(text):
    """A post's or event's time as seconds, or None when it is no such time."""
    with contextlib.suppress(ValueError, TypeError):
        return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%S%z").timestamp()
    return None


def turn_outcomes(log):
    """What the coordinator's turns did, in all and by the wake that started each: their `coordinator-turn` events."""
    turns = {**dict.fromkeys(TURN_OUTCOMES, 0), "by_wake": {}}
    for entry in log:
        if entry["kind"] == "coordinator-turn" and entry.get("outcome") in TURN_OUTCOMES:
            turns[entry["outcome"]] += 1
            wake = turns["by_wake"].setdefault(str(entry.get("wake") or "unknown"), dict.fromkeys(TURN_OUTCOMES, 0))
            wake[entry["outcome"]] += 1
    return turns


def finding_causes(posts):
    """{cause: count} over the findings fail verdicts raised, each counted once, by the verdict that gave it its id;
    one with no cause (raised before 0.4.13) is "unknown", and so is each of a fail written before the verdict action
    (no `outcome`; the workers it failed in `rejects`)."""
    counts = Counter()
    for post in posts:
        # a detached check's or gate's failure is counted apart; a fail from before the verdict action has no `outcome`
        if "check" not in post and "gate" not in post and (
                post.get("outcome") == "fail" or ("outcome" not in post and post.get("rejects"))):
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


def candidate_table(path):
    """The run's verification.json as a record, or {} when it is missing, unreadable or no record at all."""
    try:
        with open(os.path.join(path, VERIFICATION_FILE), encoding="utf-8") as f:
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
    accepted, or, for a run that planned none (every run before 0.7.0), its one landed candidate."""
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

    A step of 0.8.0 on records which wake it was (`cold`, 1 or 0), decided by `account` from the member's own
    `last_step_at` (`cold_wake`) as it charges the step: the figure is the board's, warm or cold, never a later
    reader's guess. Only a step from before that field existed records nothing, and is read off the counts its report
    carries: a cache read of almost none of the context, written back whole, is a cold prompt. An older step still
    reports no counts, so its gap from the member's own previous step is all there is to read, and one past
    CACHE_TTL_SECONDS counts as cold.
    """
    held = ev.get("held")
    if type(held) is not int or held <= 0:
        return False
    if ev.get("cold") is not None:
        return ev["cold"] is True or ev["cold"] == 1
    read, wrote = ev.get("cache_read"), ev.get("cache_write")
    if type(read) is int and type(wrote) is int:
        return read < held * COLD_READ_SHARE and wrote >= held * COLD_WRITE_SHARE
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
    members, usage, log = state["members"], state.get("usage") or {}, events_of(path)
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
    roles["workers"] = total - sum(roles.values())
    posts = []
    with open(os.path.join(path, "board.jsonl"), "rb") as f:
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
    seen = [stamp for stamp in map(stamp_of, [*(p["time"] for p in posts), *(e["time"] for e in log)]) if stamp is not None]
    failed = sum(1 for p in posts if p.get("outcome") == "fail" and "check" not in p and "gate" not in p)
    candidates, units = candidate_count(path), accepted_units(state, path)
    return {
        "status": "killed" if state.get("killed") else "partial" if isinstance(state.get("partial"), dict) else "closed" if state.get("closed") else "open",
        "tokens": total, "coordinator_share": round(100 * coordinator / total) if total else None, "roles": roles,
        "context_at_dispatch": context, "members": sum(1 for name in members if name != COORDINATOR), "posts": len(posts),
        "failed_verdicts": failed,
        # The tuning figures the context bounds of 0.8.0 are set from: what producing one accepted thing cost, and how
        # much of the run was spent on candidates its verifiers sent back.
        "context_ledger": context_ledger(members, log),
        "cold_steps": cold_steps(members, log),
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
        # The hooks' boolean `dropped`. Legacy (logs before 0.4.12 have no such key): `outcome`'s first word `dropped`.
        "dropped_handbacks": sum(1 for e in log if e["kind"] == "turn-end" and (
            e["dropped"] is True if "dropped" in e else str(e.get("outcome", "")).startswith("dropped"))),
        "refusals": sum(1 for e in log if e["kind"] == "refused"),
        "elapsed_seconds": round(max(seen) - min(seen)) if seen else None,
        "coordinator_steps": usage.get("steps", {}).get(COORDINATOR, 0) if isinstance(usage.get("steps"), dict) else 0,
        "wakes": [(e.get("wake"), e.get("charged")) if e["kind"] == "step" else (e.get("trigger"), None)
                  for e in log if e["kind"] in {"step", "wake"}],
        "causes": finding_causes(posts), "turns": turn_outcomes(log), "candidates": candidate_count(path),
        "verifier_starts": verifier_starts(members), "ready_to_verdict_seconds": ready_waits(posts),
        # `replace` marks the member it retires; a restart on a new agent (`spent_as`) is no replacement.
        "replaced": sum(1 for m in members.values() if m.get("replaced_by")),
        "widened": sum(1 for e in log if (e["kind"] == "command" and e.get("widened") is True) or e["kind"] == "grant"),
        "grants": {"engine": sum(1 for e in log if e["kind"] == "grant" and e.get("by") == "engine"),
                   "coordinator": sum(1 for e in log if e["kind"] == "grant" and e.get("by") == COORDINATOR)},
        "transitions": dict(Counter(e["what"] for e in log if e["kind"] == "transition" and e.get("what"))),
        "idle_wakes": sum(1 for e in log if e["kind"] == "wake" and e.get("trigger") == "idle"),
        "gate_failures": gate_failures(posts),
        "gates": {"count": sum(1 for e in log if e["kind"] == "gate" and e.get("state") not in LIVE_CHECK),
                  "failed": sum(1 for e in log if e["kind"] == "gate" and e.get("state") == "code-failure"),
                  "waited": round(sum(e["waited"] for e in log if e["kind"] == "gate" and e.get("state") not in LIVE_CHECK
                                      and isinstance(e.get("waited"), (int, float))), 3),
                  "seconds": round(sum(e["seconds"] for e in log if e["kind"] == "gate" and e.get("state") not in LIVE_CHECK
                                       and isinstance(e.get("seconds"), (int, float))), 3)},
        "policy": policy_of(state),
        "handovers": sum(1 for e in log if e["kind"] == "handover" and e.get("written") is True),
        "reconstruction": reconstruction_stats(members, log),
        "workers": sum(1 for name, m in members.items()
                       if name != COORDINATOR and m.get("role") == "worker" and (m.get("id") or m.get("spent_as"))),
        "milestones": milestone_stats(state, log),
        "tools_by_role": tool_stats(members, log),
    }


def tool_stats(members, log):
    """Per-role tool call counts, bytes returned, and step coverage from step events."""
    by_role = {}
    for ev in log:
        if ev.get("kind") != "step":
            continue
        actor = ev.get("actor")
        if ev.get("wake") == "advisor":
            role = "advisor"
        elif actor == COORDINATOR:
            role = "coordinator"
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


def reconstruction_cost(log, succ):
    """(tokens, steps, found) SUCC spent in LOG before its first substantive command; found is False when it made none."""
    tokens = 0
    steps = 0
    for ev in log:
        kind = ev.get("kind")
        if kind == "step" and ev.get("actor") == succ:
            if type(ev.get("charged")) is int:
                tokens += ev["charged"]
            steps += 1
        elif kind == "command" and substantive_by(ev, succ):
            return tokens, steps, True
    return tokens, steps, False


def substantive_by(ev, succ):
    """Whether command event EV is a post, READY, revise or verdict by SUCC that is no hand-back."""
    if ev.get("command") not in {"post", "ready", "revise", "verdict"}:
        return False
    cargs = ev.get("args") or []
    first_pos = next((a for a in cargs if isinstance(a, str) and not a.startswith("--")), None)
    return first_pos == succ and "--handback" not in cargs


def reconstruction_stats(members, log):
    """Per-replacement reconstruction tokens/steps before first substantive command, plus predecessor shed."""
    rows = []
    for pred, member in members.items():
        succ = member.get("replaced_by")
        if not succ:
            continue
        shed = None
        for ev in log:
            if ev.get("kind") == "step" and ev.get("actor") == pred and type(ev.get("held")) is int:
                shed = ev["held"]
        tokens, steps, found_cmd = reconstruction_cost(log, succ)
        rows.append({
            "member": succ,
            "predecessor": pred,
            "tokens": tokens if found_cmd else None,
            "steps": steps if found_cmd else None,
            "shed": shed,
        })
    return rows


def printed(heads, rows):
    """Print ROWS under HEADS in columns as wide as each needs: `stats` prints several tables that way."""
    table = [list(heads), *rows]
    widths = [max(len(line[i]) for line in table) for i in range(len(table[0]))]
    for line in table:
        print("  ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip())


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
        for cause, spent in row.pop("wakes", ()):
            got = causes.setdefault(cause or "unknown", {"tokens": 0, "steps": 0, "wakes": 0})
            if spent is None:
                got["wakes"] += 1
            else:
                got["steps"] += 1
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
              "tools_by_role": tools_by_role, "cold_steps": bands, "peak_held": peak_held_share(ledgers)}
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
    print("\nverifier steps by the gap before them (would the verifier a fresh one replaced have gone cold?):")
    printed(("run", "gap", "steps", "cold", "mean cache read", "mean held", "read/held", "charged"),
            ([[row["name"], one["gap"], str(one["steps"]), str(one["cold"]), f"{one['cache_read']:,}", f"{one['held']:,}",
               "-" if one["share"] is None else "%d%%" % one["share"], f"{one['charged']:,}"]
              for row in rows for one in row.get("verifier_rework") or []]))
    print("\ntokens by wake cause (steps, tokens, wake events logged):")
    for cause, got in sorted(causes.items(), key=lambda item: -item[1]["tokens"]):
        print("  %-16s %5d steps %14s tokens %5d wakes" % (cause, got["steps"], f"{got['tokens']:,}", got["wakes"]))
    print("coordinator steps: %d" % result["coordinator_steps"])


def prune(root, args):
    """Remove the integration checkouts no candidate needs any more and archive closed runs nobody has touched."""
    spans = [a.partition("=")[2] for a in args if re.fullmatch(r"--days=[0-9]{1,5}", a)]
    if len(spans) > 1 or len(set(args)) != len(args) or set(args) - {"--dry-run", *("--days=" + span for span in spans)}:
        sys.exit("prune accepts --days=N and --dry-run")
    root = os.path.abspath(root)  # Git is handed paths under it: a relative one that starts with "-" would read as an option
    if os.path.basename(root) != SWARM_DIR or not os.path.isdir(root):
        sys.exit("prune takes the project's .swarm folder")
    would, older = "would " if "--dry-run" in args else "", time.time() - int(spans[0] if spans else 14) * 86400
    import verify  # late: verify.py imports this module
    project = verify.Path(root).parent  # the folder .swarm is in, also where .swarm is a link to somewhere else
    git_dir = verify.git(project, "rev-parse", "--absolute-git-dir", optional=True)
    removed = archived = 0

    def registered():
        # NUL-ended records, as verify.linked_worktrees reads them: a path may hold a newline, or end in a blank. Git
        # before 2.36 has no -z, and its newline form still serves every other path.
        listed, end = verify.git(project, "worktree", "list", "--porcelain", "-z", optional=True), b"\0"
        if listed is None:
            listed, end = verify.git(project, "worktree", "list", "--porcelain", optional=True) or b"", b"\n"
        return {os.path.realpath(os.fsdecode(line[len(b"worktree "):])) for line in listed.split(end)
                if line.startswith(b"worktree ")}

    gone = set()  # worktrees a dry run reports it would remove: a real prune has removed them before it looks
    with open(os.path.join(root, ".adopt.lock"), "w") as choosing:
        fcntl.flock(choosing, fcntl.LOCK_EX)  # no run is adopted or bound while runs move
        runs = list(saved_runs(root))
        if git_dir:
            # Held so that no candidate is being prepared: its checkout exists before its record does.
            with verify.verification_lock(verify.Path(os.fsdecode(git_dir.rstrip(b"\n")))):
                known = registered()
                for run, state in runs:
                    try:
                        with open(os.path.join(root, run, VERIFICATION_FILE), encoding="utf-8") as f:
                            candidate = json.load(f)
                    except (OSError, ValueError):
                        candidate = {}
                    if not isinstance(candidate, dict):
                        candidate = {}
                    kept = None if state.get("closed") or candidate.get("accepted") else INTEGRATION % candidate.get("candidate")
                    # The commit Swarm made for each candidate's checkout: one on any other commit no ref holds is kept.
                    made = {INTEGRATION % c.get("candidate"): c.get("commit")
                            for c in [candidate, *(candidate.get("superseded") if isinstance(candidate.get("superseded"), list) else [])]
                            if isinstance(c, dict) and isinstance(c.get("commit"), str)}
                    linked = {INTEGRATION % c.get("candidate"): c
                              for c in [candidate, *(candidate.get("superseded") if isinstance(candidate.get("superseded"), list) else [])]
                              if isinstance(c, dict) and isinstance(c.get("symlinks"), list)}
                    baselines_path = os.path.join(root, run, verify.BASELINES_FILE)
                    try:
                        with open(baselines_path, encoding="utf-8") as f:
                            raw_baselines = json.load(f)
                    except (OSError, ValueError):
                        raw_baselines = []
                    recorded_baselines = {b for b in raw_baselines if isinstance(b, str)} if isinstance(raw_baselines, list) else set()
                    remaining_baselines = set(recorded_baselines)
                    run_entries = set(os.listdir(os.path.join(root, run)))
                    for name in sorted(run_entries):
                        path = os.path.join(root, run, name)
                        # Only ever a folder of this name directly inside a run folder: never a member's own checkout.
                        # Baseline directories are removed only when recorded by verification, never manually created ones.
                        is_integration = name.startswith("integration-")
                        is_baseline = name.startswith("baseline-") and name in recorded_baselines
                        is_gate = name.startswith("gate-")
                        if (not is_integration and not is_baseline and not is_gate) or name == kept or os.path.islink(path) or not os.path.isdir(path):
                            continue
                        if is_gate and gate_waiter_running(os.path.join(root, run), name[5:]):
                            continue
                        # Forced only where a gate recorded adding it and it still stands there; any other is checked as ours are.
                        ours = is_gate and verify.gate_checkout_ours(verify.Path(path))
                        # Asked before anything is removed, so a dry run reports exactly what a prune would do.
                        # A candidate's --symlink links are Swarm's own, not a file the checkout holds: Git lists one
                        # as untracked, or as ignored when a rule names it without a slash. They go only with the checkout.
                        # Only while still the link Swarm made: a file or other link put in its place is the user's.
                        links = {mark + os.fsencode(os.path.relpath(
                            os.path.join(os.path.realpath(str(linked[name].get("path"))), link), os.path.realpath(path)))
                                 for link in (linked[name]["symlinks"] if is_integration and name in linked else ())
                                 if verify.swarm_link(str(linked[name].get("path")), link, linked[name].get("project"))
                                 for mark in (b"?? ", b"!! ")}
                        if os.path.realpath(path) not in known:
                            print("kept %s: Git does not know it as a worktree" % path)
                        elif not ours and (
                                (wt_status := verify.git(path, "status", "--porcelain", "-z", "--untracked-files=all", "--ignored", optional=True)) is None
                                or [line for line in wt_status.split(b"\0") if line and line not in links]):  # -z: no quoting
                            # Ignored files count: `git worktree remove` refuses untracked ones but deletes those.
                            print("kept %s: worktree has uncommitted changes, or untracked or ignored files" % path)
                        elif not ours and verify.holds_commits(path, made.get(name)):
                            print("kept %s: it holds commits no branch has. Put a branch on them, or reset it, to remove it" % path)
                        elif would or (verify.remove_gate_checkout(project, verify.Path(path)) if ours else (
                                verify.unlink_candidate(linked.get(name) or {}),
                                verify.git(project, "worktree", "remove", path, optional=True))[1] is not None):
                            print("%sremove worktree %s" % (would, path))
                            gone.add(os.path.realpath(path))
                            remaining_baselines.discard(name)
                            removed += 1
                        else:
                            print("kept %s: Git could not remove it" % path)
                    if not would and recorded_baselines:
                        remaining_baselines &= run_entries
                        if remaining_baselines != recorded_baselines:
                            if remaining_baselines:
                                atomic_write(baselines_path, json.dumps(sorted(remaining_baselines)) + "\n")
                            else:
                                try:
                                    os.unlink(baselines_path)
                                except OSError:
                                    pass
                if not would:
                    verify.git(project, "worktree", "prune", optional=True)
        worktrees = [wt for wt in (registered() if git_dir else ()) if not would or wt not in gone]
        try:  # the run the pane shows when a conversation has none of its own stays where the pointer says
            with open(os.path.join(root, "current"), encoding="utf-8") as f:
                shown = f.read().strip()
        except OSError:
            shown = ""

        def mtime_of(path):
            try:
                return os.lstat(path).st_mtime
            except OSError:
                return 0

        moved = set()
        for run, state in runs:
            if run == shown:
                continue
            source, target = os.path.join(root, run), os.path.join(root, "archive", run)
            newest = max((mtime_of(os.path.join(folder, name)) for folder, _, names in os.walk(source) for name in names), default=0)
            if not state.get("closed") or newest > older or os.path.exists(target):
                continue
            source_real = os.path.realpath(source)
            if any(wt == source_real or wt.startswith(source_real + os.sep) for wt in worktrees):
                print("kept %s: contains active git worktree" % run)
                continue
            if not would:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                try:
                    held = open(os.path.join(source, LOCK_FILE), "a")
                except OSError:  # a read-only copy has no board command writing in it
                    held = open(os.path.join(source, "members.json"), "rb")
                with held:
                    # A board command at work in the folder finishes first: moved under it, its next write would fail.
                    # Taken after the .swarm folder's lock, as `adopt` takes the two.
                    fcntl.flock(held, fcntl.LOCK_EX)
                    os.rename(source, target)
            print("%sarchive %s" % (would, run))
            moved.add(run)
            archived += 1
        # A pointer to a run folder that is gone (deleted by hand) shows the pane nothing: it goes too.
        if shown and not os.path.isdir(os.path.join(root, shown)):
            if not would:
                os.unlink(os.path.join(root, "current"))
            print("%sremove the pointer to %s, which is gone" % (would, shown))
        # A conversation's pointer to a run that was archived or deleted finds nothing: `restore` looks the run up anew.
        bindings, stale = os.path.join(root, ".bindings"), 0
        for key in sorted(os.listdir(bindings)) if os.path.isdir(bindings) else []:
            try:
                with open(os.path.join(bindings, key), encoding="utf-8") as f:
                    named = f.read().strip()
            except (OSError, UnicodeError):
                continue
            if BIND_KEY.fullmatch(key) and (not RUN_NAME.fullmatch(named) or named in moved
                                           or not os.path.isdir(os.path.join(root, named))):
                if not would:
                    os.unlink(os.path.join(bindings, key))
                stale += 1
        if stale:
            print("%sremove %d stale binding(s)" % (would, stale))
    print("%sremove %d worktree(s) and archive %d run(s)" % (would, removed, archived))


def mentions(text):
    """The names TEXT mentions outside code. The name as written also reaches a roster made before names had to end
    in a letter or digit. A name that only says whose post is cited ("per @lead #5", "from @novelty (post #6)")
    addresses nobody: seen live, a note to one member that named two others as its sources woke both for nothing."""
    return {form for m in MENTION.findall(CITED.sub(" ", unquoted(text))) for form in (m.lower(), m.lower().rstrip("-_"))}


def targets(text, members, *, include_killed=False, sender=None):
    """The names a post reaches: its @name, @group and @all mentions, @verifiers (every verifier) and @dependents (whoever
    depends on SENDER), expanded to live members (or all when include_killed)."""
    mentioned = mentions(text)
    return [n for n, m in members.items() if (include_killed or not m.get("killed")) and (
        mentioned & {"all", n, m.get("group")} or ("verifiers" in mentioned and m.get("role") == "verifier")
        or ("dependents" in mentioned and sender is not None and sender in dependencies(m)))]


def body_lines(text):
    """TEXT's lines, broken wherever `str.splitlines` breaks one, a bare CR and U+2028 too: a line set apart only by
    those would print unframed and pass for a post's own head. A text of LF alone splits as `split("\\n")` does."""
    return (text + "\n").splitlines()


def show(post):
    head = "#%d %s @%s -> %s" % (post["seq"], post["time"][11:19], post["agent"], " ".join("@" + t for t in post["to"]) or "-")
    return head + "\n" + "\n".join("  " + line for line in body_lines(post["text"])) + "\n"


def private(d):
    """Run data holds code, check output and whatever a member printed: only its owner may open the run folder.
    Everything inside it, the journal and the verification logs among them, is then out of other accounts' reach."""
    if os.path.basename(os.path.dirname(os.path.abspath(d))) != SWARM_DIR:  # only a run folder, as `init` makes them
        return
    try:
        status = os.stat(d)
        if status.st_uid == os.getuid() and status.st_mode & 0o077:
            os.chmod(d, 0o700)
    except OSError:  # a read-only copy, or a folder another account owns: left as it is
        pass


def init_args(args):
    """(title, policy) from init's arguments: trailing policy tokens leave the title, last value per key wins."""
    title, found = " ".join(args).rstrip(), {}
    while (match := POLICY_TAIL.search(title)):
        key, val = match[1], match[2]
        allowed, _new, _legacy = POLICY[key]
        if key in TOKEN_POLICY:
            val = token_policy_value("init", key, val)
        elif allowed is None:
            try:
                val = clean_protected(val)
            except ValueError:
                sys.exit("init: %s takes relative paths or globs, separated by commas" % key)
        elif val not in allowed:
            sys.exit("init: %s takes %s" % (key, "/".join(allowed)))
        found.setdefault(key, val)
        title = title[:match.start()].rstrip()
    policy = {key: found.get(key, new_val) for key, (_allowed, new_val, _legacy) in POLICY.items() if key != "context_cap"}
    if found.get("context_cap"):
        if policy.get("handover") != "on":
            sys.exit("context_cap needs handover=on")
        policy["context_cap"] = found["context_cap"]
    if policy.get("auto_handover") == "on" and policy.get("handover") != "on":
        sys.exit("auto_handover needs handover=on")
    return title, policy


def new_run_folder(parent, name):
    """Make a fresh run folder for NAME under PARENT and return its name."""
    run = "%s-%s" % (name, time.strftime("%Y%m%d-%H%M%S"))
    while True:  # mkdir is atomic, so two runs started in the same second get two folders
        try:
            os.mkdir(os.path.join(parent, run), 0o700)
            return run
        except FileExistsError:
            run += "x"


def ignore_swarm(parent):
    """Keep the whole .swarm folder PARENT out of git; a .gitignore already there is the project's own."""
    try:
        with open(os.path.join(parent, ".gitignore"), "x", encoding="utf-8") as f:
            f.write("*\n")
    except FileExistsError:
        with open(os.path.join(parent, ".gitignore"), encoding="utf-8") as f:
            if "*" not in [line.strip() for line in f]:
                print("note: %s does not ignore everything, so run data will show in git status. "
                      "Verification leaves it out of the source fingerprint either way."
                      % os.path.join(parent, ".gitignore"), file=sys.stderr)


def new_policy(policy: "dict | str | None") -> dict:
    """A new run's policy: POLICY itself, the defaults, or those with detached_checks set to the word POLICY is."""
    if isinstance(policy, dict):
        return policy
    made = {key: new_val for key, (_allowed, new_val, _legacy) in POLICY.items()}
    if isinstance(policy, str):
        made["detached_checks"] = policy
    return made


def note_apart(apart: "list[dict]") -> None:
    """Tell the coordinator of the branches that hold commits its run does not start from, when there are any."""
    if not apart:
        return
    count = "1 branch holds" if len(apart) == 1 else "%d branches hold" % len(apart)
    named = "; ".join("%s (+%d, %s)" % (a["ref"], a["commits"], time.strftime("%Y-%m-%d", time.localtime(a["newest"]))) for a in apart[:5])
    print("note: %s commits this checkout does not, so the run cannot see that work: %s%s. Check them before "
          "planning what may be done there already. A writer whose paths= one of them changed is refused unless its "
          "member command carries apart=<ref> (several: comma-separated)"
          % (count, named, "; …" if len(apart) > 5 else ""), file=sys.stderr)


def init(d, title, policy=None):
    policy = new_policy(policy)
    parent, name = os.path.split(os.path.abspath(d))
    if os.path.basename(parent) != SWARM_DIR:  # never write a "*" .gitignore anywhere else
        sys.exit("DIR must be <project>/.swarm/<swarm-name>")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", name) or not title.strip():
        sys.exit("init requires a run name starting with a letter or digit and using letters, digits, dots, underscores or hyphens, and a nonempty title")
    os.makedirs(parent, exist_ok=True)
    # Under the lock `prune` and `adopt` hold: the pointer written here is not one `prune` is about to take away,
    # and of two runs started at once neither reads a .gitignore the other is still writing.
    with open(os.path.join(parent, ".adopt.lock"), "w") as choosing:
        fcntl.flock(choosing, fcntl.LOCK_EX)
        run = new_run_folder(parent, name)
        d = os.path.join(parent, run)
        ignore_swarm(parent)
        open(os.path.join(d, "board.jsonl"), "a").close()
        state = {"title": title, "members": {COORDINATOR: {"role": COORDINATOR, "last_read_seq": 0}},
                 "limits": {"budget": str(DEFAULT_BUDGET)}, "auto_budget": True, "policy": policy}
        # With core.filemode=false, the executable bits that already differ from Git's: verify.py's commit holds the
        # run to every other bit it changed. Seen in a test: a script made executable by the run landed without it.
        import verify  # late: verify.py imports this module
        try:
            drift = verify.mode_drift(verify.Path(os.path.dirname(parent)))
        except (OSError, ValueError):
            drift = "unknown"  # no baseline: the commit then holds every differing bit to the checks
        if drift is not None:
            state["mode_drift"] = drift
        # The commit the run starts from: `ready` holds no member to a file committed before it.
        head = verify.git(os.path.dirname(parent), "rev-parse", "--verify", "-q", "HEAD^{commit}", optional=True)
        if head:
            state["start"] = head.decode().strip()
            state["started_at"] = int(time.time())  # `work_apart` reads no commit made after it
        save(d, state)
        atomic_write(os.path.join(parent, "current"), run + "\n")
    print(d)
    note_apart(work_apart(os.path.dirname(parent), state.get("start", ""), state.get("started_at")))
    print("note: the run pauses at %s tokens until the team is registered; `plan` then shows the budget allocated from it. "
          "When the user names another total, set it with limit --raise budget=<tokens>, or limit --raise budget= for none" % f"{DEFAULT_BUDGET:,}", file=sys.stderr)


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


def report_label(seq: "int | None") -> str:
    """How a gap (open_gaps) names the member's last report: its number, or that it made none."""
    return "report #%d" % seq if seq else "no report"


def gaps_text(gaps: list) -> str:
    """The coordinator's post when the run's policy would close it while GAPS (open_gaps) are open."""
    return ("@coordinator The run did not close by its policy: %s stopped at the context ceiling with scope not covered. "
            "Give the rest to a fresh member (%s), or end the run without it: close --partial=REASON" % (
                " and ".join("@%s (%s)" % (name, report_label(seq)) for name, seq in gaps),
                "; ".join("replace %s <new>" % name for name, _ in gaps)))


def close_by_policy(d):
    """Verify's entry after `commit` lands: close the run if open and policy.close == 'preapproved'."""
    d = os.path.abspath(d)
    with open(os.path.join(d, LOCK_FILE), "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state, posts = load(d)
        if state.get("closed") or has_pending_milestones(state) or policy_of(state)["close"] != "preapproved":
            return False
        members = state["members"]
        gaps = open_gaps(members, posts)
        if gaps:
            event(d, "transition", what="close-refused", why="gaps")
            post = {"seq": len(posts) + 1, "agent": COORDINATOR,
                    "text": gaps_text(gaps),
                    "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "to": [COORDINATOR], "ask": False,
                    "approval": {"what": "close"}}
            state["pending_post"] = post
            save(d, state)
            append_post(d, post)
            del state["pending_post"]
            save(d, state)
            return False
        stop_checks(d, "killed")
        stop_gates(d, state, "killed")
        state["closed"] = True
        state["closed_by"] = "engine"
        state.pop("paused", None)
        state.pop("paused_by", None)
        save(d, state)
        event(d, "transition", what="closed", by="engine")
        print("closed: by the run's policy")
        return True


def main(argv):
    if len(argv) < 3:
        sys.exit(USAGE)
    d, cmd, args = argv[1], argv[2], argv[3:]
    if cmd == "stats":  # beside the board's actions, not among them: the pane and the tool schema never offer it
        return stats(d, args)
    if cmd not in ARG_COUNTS:
        sys.exit(USAGE)
    minimum, maximum = ARG_COUNTS[cmd]
    if len(args) < minimum or (maximum is not None and len(args) > maximum):
        sys.exit(f"wrong number of arguments for {cmd}\n{USAGE}")
    if cmd == "init":
        return init(d, *init_args(args))
    if cmd == "restore":
        path = binding_file(d, args[0])
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                name = f.read().strip()
            if RUN_NAME.fullmatch(name):
                try:
                    saved = load_state(os.path.join(d, name))
                    if saved.get("binding") == args[0] and not saved.get("closed"):
                        print(os.path.abspath(os.path.join(d, name)))
                        return
                except (OSError, ValueError):
                    pass
        # A crash can commit the roster before the private pointer is written.
        candidates = [name for name, state in saved_runs(d) if state.get("binding") == args[0] and not state.get("closed")]
        if len(candidates) == 1:
            print(os.path.abspath(os.path.join(d, candidates[0])))
        return
    if cmd == "prune":
        return prune(d, args)
    if cmd == "agent-run":
        binding_file(d, args[0])
        ids = set(args[1:])

        def has_agent(state):
            return state.get("binding") == args[0] and any(m.get("id") in ids for m in state["members"].values())

        matches = [(os.path.join(d, name), name, state) for name, state in saved_runs(d) if has_agent(state)]
        open_matches = [path for path, _, state in matches if not state.get("closed")]
        # With no open run, the latest that had the agent: a native teammate's address comes back in each run of the
        # conversation, and a killed run must still own it so its tool calls stay refused. Two open runs stay unknown.
        if len(open_matches) == 1:
            print(os.path.abspath(open_matches[0]))
        elif not open_matches:
            archive = os.path.join(d, "archive")
            matches += [(os.path.join(archive, name), name, state) for name, state in saved_runs(archive) if has_agent(state)]
            matches.sort(key=lambda item: (item[1].rstrip("x")[-15:], item[1]), reverse=True)
            if matches:
                print(os.path.abspath(matches[0][0]))
        return
    if cmd in {"adopt", "locate"}:
        # The conversation that starts a registered member owns its run, however its board commands were typed.
        # It never guesses: a run named in HINT (the member's prompt) wins, then a run this conversation
        # already owns, then the only unowned run with the member. Two unowned candidates are refused.
        key, name, hint = args[0], args[1].lstrip("@").lower(), " ".join(args[2:])
        binding_file(d, key)
        # Two conversations starting members at the same moment must not both see a run as unowned and
        # both choose it: the choice and the binding happen under one lock for the whole .swarm folder.
        # It is always taken before a run's own lock, never after, so the two cannot deadlock.
        if os.path.isdir(d):
            try:
                choosing = open(os.path.join(d, ".adopt.lock"), "w")
                fcntl.flock(choosing, fcntl.LOCK_EX)  # held until the process exits
            except OSError:
                if cmd != "locate":
                    raise
        runs = list(saved_runs(d))
        mine, unowned, open_runs = [], [], 0
        for run, found in runs:
            member = found.get("members", {}).get(name)
            if not found.get("closed") and found.get("binding") in (None, key):
                open_runs += 1
            if found.get("closed") or not member or member.get("killed") or found.get("binding") not in (None, key):
                continue
            (unowned if found.get("binding") is None else mine).append(run)
        pool = mine or unowned
        eligible = mine + unowned
        named_eligible = [run for run in eligible if re.search(r"(?<![\w.-])%s(?![\w.-])" % re.escape(run), hint)]
        named_all = [run for run, _ in runs if re.search(r"(?<![\w.-])%s(?![\w.-])" % re.escape(run), hint)]
        if len(named_eligible) > 1 or (not named_eligible and not named_all and len(pool) > 1):
            print("ambiguous: " + " ".join(named_eligible if len(named_eligible) > 1 else pool), file=sys.stderr)
            sys.exit(3)
        if not named_eligible and named_all:
            sys.exit(5)
        chosen = named_eligible[0] if len(named_eligible) == 1 else pool[0] if pool else None
        if chosen is None:
            # A run this conversation could drive is open and does not know the name: an unregistered member.
            sys.exit(4 if open_runs else 0)
        if cmd == "locate":
            print(os.path.abspath(os.path.join(d, chosen)))
            return
        d, cmd, args = os.path.join(d, chosen), "bind", [key]
        adopted = True
    else:
        adopted = False
    if not os.path.exists(os.path.join(d, "members.json")):
        sys.exit("no swarm run at %s; `init` prints the run folder to use as DIR" % d)
    if cmd == "bind" and not adopted:  # a run must not change owner while `adopt` is choosing one
        binding_file(os.path.dirname(os.path.abspath(d)), args[0])
        choosing = open(os.path.join(os.path.dirname(os.path.abspath(d)), ".adopt.lock"), "w")
        fcntl.flock(choosing, fcntl.LOCK_EX)

    private(d)  # a run made before runs were private is closed on its next command

    if cmd == "event":
        # The hooks' own entries in the debug log: a wake dropped, a hand-back put on the board, an advisor call.
        if not re.fullmatch(r"[a-z][a-z-]{0,30}", args[0]):
            sys.exit("an event kind is a lowercase word")
        try:
            fields = json.loads(args[1]) if len(args) > 1 else {}
        except ValueError:
            fields = None
        if not isinstance(fields, dict) or len(args[1] if len(args) > 1 else "") > 4000:
            sys.exit("an event's detail is one JSON object of at most 4,000 characters")
        event(d, args[0], **{key: value for key, value in fields.items() if key not in {"time", "kind"}})
        return
    if cmd not in UNLOGGED and cmd != "member" and not (cmd == "checks" and args):  # the checks waiter's: nobody typed it
        # Every other command, as it was typed: the order things happened in is what a run's post-mortem needs first.
        # Written before the board's lock is taken: what was asked and when, not the order the board applied it in.
        # `member`'s is written as it ends, under the lock, as it alone knows whether it widened a claim (member_logged).
        event(d, "command", command=cmd, args=logged_args(cmd, args))

    if cmd == "tail":
        # For a reader with a size limit (the pane reads at most 4 MiB): whole lines only, newest last. Takes no lock.
        if args and not re.fullmatch(r"[1-9][0-9]{0,8}", args[0]):
            sys.exit("tail takes a byte count")
        budget = int(args[0]) if args else 3_000_000
        with open(os.path.join(d, "board.jsonl"), "rb") as f:
            size = f.seek(0, os.SEEK_END)
            if size > budget:
                f.seek(size - budget - 1)
                data = f.read(budget + 1).partition(b"\n")[2]
            else:
                f.seek(0)
                data = f.read(budget)
        end = data.rfind(b"\n")
        data = data[:end + 1] if end != -1 else b""
        if size > budget and not data:
            sys.exit("tail: final post exceeds byte budget")
        sys.stdout.buffer.write(data)
        return

    try:
        lock = open(os.path.join(d, LOCK_FILE), "a")
        lock_mode = fcntl.LOCK_EX
    except OSError:
        if cmd not in READ_COMMANDS:
            raise
        try:
            lock = open(os.path.join(d, LOCK_FILE), "rb")
        except FileNotFoundError:  # an old read-only copy may lack a lock file
            lock = open(os.path.join(d, "members.json"), "rb")
        lock_mode = fcntl.LOCK_SH
    with lock, lock_flag(lock_mode == fcntl.LOCK_SH), (
            member_logged(d, args) if cmd == "member" else contextlib.nullcontext({})) as member_log:
        fcntl.flock(lock, lock_mode)  # released when the process exits
        if cmd == "account":
            return account(d, args)
        state, posts = load(d, repair=lock_mode == fcntl.LOCK_EX)
        if lock_mode == fcntl.LOCK_EX and cmd not in NO_RECOVERY:
            recover_checks(d, state, posts)  # the next board command after a restart: the pane asks every 2 s
        if lock_mode == fcntl.LOCK_EX and cmd not in (READ_COMMANDS | {"account", "event", "tail", "checks"}):
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as vf:
                    vc = json.load(vf)
            except (OSError, ValueError):
                vc = None
            landed = landed_commit(vc)
            try:
                settled = bool(landed) and land_milestone(d, state, posts, vc, landed)
            except (OSError, ValueError) as error:  # never blocks the command, kill included; reloaded below
                print("note: milestone could not be settled (%s); the next board command tries again" % error, file=sys.stderr)
                settled = True  # the reload drops what land_milestone changed in memory before it failed
            if settled:
                state, posts = load(d, repair=False)
        members = state["members"]
        budget, total = budget_usage(state)
        over_budget = bool(budget and total >= budget)
        if state.get("closed") and cmd in {"member", "started", "replace", "post", "verdict", "limit", "retry", "pause", "resume", "handover", "milestone", "grant", "approve"}:
            sys.exit("the run is closed")

        def unread(name):
            return unread_of(name, members, posts)

        def unwoken(name):  # unread mentions nobody has woken the member for yet
            return unwoken_of(name, members, posts)

        def known(name):
            name = name.lstrip("@").lower()
            if name not in members:
                sys.exit("unknown member @%s; members: %s" % (name, " ".join("@" + n for n in members)))
            return name

        submitted = ""  # set by `post`: what names its submission, should it be cut short and typed again

        def post_message(sender, text, recipients, *, save_roster=False, told=True, void_rejects=None, **extra):
            # `ask` on every post this version writes: one without it is read as a legacy post, by its wording.
            post = {"seq": len(posts) + 1, "agent": sender, "text": text,
                    "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "to": recipients, "ask": False, **extra}
            if post.get("kind") == "ready":
                current = readiness(members, [*posts, post])
                subject = post.get("subject", sender)
                # A `--no-ask` report reaches nobody it merely names: what it asks, it reaches.
                named = targets(text, members, sender=sender) if post.get("ask") is True else []
                # A dependent is woken by the READY that lets it start, not by each one before it; a mention it asked reaches.
                recipients = [name for name in recipients if name in named or subject not in dependencies(members[name])
                              or not unmet(members[name], members, current)]
                post["to"] = recipients
                if any(entry.get("role") == "worker" and entry.get("consult") != "1" and entry.get("milestone_held") != "1" and name not in current
                       for name, entry in team_of(members).items()):
                    # A verifier hears before the last READY only of the workers its reviews= names: reviewed while
                    # the worker's context is still warm, at the price of one verifier wake for each.
                    recipients = [name for name in recipients if members[name].get("role") != "verifier"
                                  or {subject, "all"} & set(filter(None, members[name].get("reviews", "").split(",")))]
                    post["to"] = recipients
                    held = held_verifiers(d, state)
                elif planned(d) and not state.get("closed") and detached(state):
                    # This READY completes the team: the plan prepares the next candidate under the policy as it is now
                    # and queues its checks, so the candidate on the table now is the one it moves past.
                    held = holding(members, True)
                else:
                    held = held_verifiers(d, state)
                    if not planned(d) and not state.get("closed"):
                        post["owes_prepare"] = True
                # A verifier that starts on green checks hears of the work from the CANDIDATE post that says so.
                recipients = post["to"] = [name for name in recipients if name not in held]
            marked = progress(state, members[sender])
            if save_roster:
                state["pending_post"] = post
                if submitted:
                    state["pending_from"] = submitted
                if void_rejects is not None:
                    state["pending_void"] = list(void_rejects)
                save(d, state)
            append_post(d, post)
            if void_rejects is not None:
                # While the roster still says a void is owed: cut short after this, the next load does it again.
                void_pass(d, members, void_rejects)
            if save_roster:
                del state["pending_post"]
                state.pop("pending_void", None)
                state.pop("pending_from", None)
            if save_roster or marked:
                save(d, state)
            print("posted #%d -> %s" % (post["seq"], " ".join("@" + t for t in recipients) or "nobody"))
            event(d, "post", seq=post["seq"], sender=sender, to=recipients,
                  # By its fields alone (every post written here has `ask`), a brief by its `brief`.
                  word=OUTCOMES.get(post.get("outcome")) or KIND_WORDS.get(post.get("kind")) or ("BRIEF" if briefed(post) else ""),
                  **{key: post[key] for key in ("outcome", "rejects", "candidate", "requests", "findings", "rulings") if post.get(key)})
            # Only to whoever ran the command. Seen live: a worker's `ready` posted the planned candidate in the
            # coordinator's name, printed the coordinator's backlog, and the worker read the board again at 150k tokens.
            owed = unread(sender) if told else []
            if owed:  # the one notice that reaches a member whatever started it and whatever hooks are loaded
                print("UNREAD: %d post(s) address @%s from #%d on. Read them now: read %s"
                      % (len(owed), sender, owed[0], sender))
            return post

        def close_run(by="engine"):
            """Close the run under the already-held board lock. The engine's close waits for open context-ceiling gaps;
            the user's ends the run with them, recorded as the partial end it is: their word is not asked for twice."""
            gaps = open_gaps(members, posts)
            if gaps and by != "user":
                event(d, "transition", what="close-refused", why="gaps")
                post = post_message(COORDINATOR, gaps_text(gaps),
                                    [COORDINATOR], save_roster=True, told=False, approval={"what": "close"})
                posts.append(post)
                return False
            if gaps:
                state["partial"] = {"reason": "closed by the user", "gaps": [[name, seq] for name, seq in gaps]}
            stop_checks(d, "killed")
            stop_gates(d, state, "killed")
            candidate, stale = judge_last_pass()  # before `closed`: `export` reads what is judged while the run is open
            state["closed"] = True
            state["closed_by"] = by
            state.pop("paused", None)
            state.pop("paused_by", None)
            save(d, state)
            event(d, "transition", what="closed", by=by)
            print("closed: by the user" if by == "user" else "closed: by the run's policy")
            if gaps:
                print("note: closed with scope left at the context ceiling: %s"
                      % " and ".join("@%s (%s)" % (name, report_label(seq)) for name, seq in gaps))
            pass_notes(candidate, stale)
            return True

        def pass_notes(candidate, stale):
            """Say what became of the last candidate's pass when the run closes without it accepted."""
            if stale:
                print("note: the last candidate, %s, passed earlier, now stale: %s. It is not the run's pass and was never "
                      "accepted" % (candidate.get("candidate"), stale))
            elif isinstance(candidate, dict) and candidate.get("verified_by") and candidate.get("partial"):
                print("note: the last candidate, %s, passed but was partial: it held only %s, so it is not the run's pass "
                      "and was never accepted" % (candidate.get("candidate"), ", ".join("@" + n for n in candidate.get("members", []))))
            elif isinstance(candidate, dict) and candidate.get("verified_by") and not candidate.get("accepted"):
                print("note: candidate %s passed verification and was never accepted, so the project does not hold it. "
                      "If the work went out another way (pull requests from the members' branches), `prune` removes its checkout"
                      % candidate.get("candidate"))

        def land(cand, by="engine"):
            """Run `verify.py accept CAND` outside the board lock and post/close per policy."""
            nonlocal state, posts, members
            run_dir = os.path.abspath(d)
            project = os.path.dirname(os.path.dirname(run_dir))
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), VERIFY_SCRIPT)
            fcntl.flock(lock, fcntl.LOCK_UN)
            try:
                done = subprocess.run([sys.executable, "-B", script, run_dir, project, "accept", cand],
                                      capture_output=True, text=True, stdin=subprocess.DEVNULL)
            except OSError as error:  # the pass is saved: the coordinator hears of it below, as of any refusal
                done = subprocess.CompletedProcess([], 1, "", str(error))
            state, posts = relocked()
            members = state["members"]
            if state.get("closed"):  # killed or closed while the lock was let go
                if done.returncode == 0 and state.get("closed_by") == "engine":
                    table = table_of(d) or {}
                    event(d, "transition", what="accepted", candidate=cand, by=by, mode=table.get("mode") or "isolated")
                    return True
                return False
            if done.returncode != 0:
                lines = [ln.strip() for ln in done.stderr.strip().splitlines() if ln.strip()]
                why = lines[-1] if lines else "accept failed"
                event(d, "transition", what="accept-refused", candidate=cand, why=why)
                post = post_message(COORDINATOR, "@coordinator Candidate %s was not accepted (%s). "
                                    "Resolve it, then run: verify.py %s %s accept %s" % (cand, why, run_dir, project, cand),
                                    [COORDINATOR], told=False, approval={"what": "accept", "candidate": cand, "why": why})
                posts.append(post)
                return False
            table = table_of(d) or {}
            mode = table.get("mode") or "isolated"
            event(d, "transition", what="accepted", candidate=cand, by=by, mode=mode)
            if mode == "shared":
                stdout = done.stdout.strip()
                post = post_message(COORDINATOR, "@coordinator Candidate %s is accepted (shared checkout). Commit with:\n%s" % (cand, stdout),
                                    [COORDINATOR], told=False, approval={"what": "commit", "candidate": cand})
                posts.append(post)
                event(d, "transition", what="commit-owed", candidate=cand)
                return True
            if has_pending_milestones(state):
                return True
            if policy_of(state)["close"] == "preapproved":
                return close_run(by="engine")
            post = post_message(COORDINATOR, "@coordinator Candidate %s landed. Report it. %s" % (cand, (
                                    "The run stays open for the user's follow-ups (close=user): they end it with "
                                    "/swarm-approve close, and you do not ask them to."
                                    if policy_of(state)["close"] == "user" else
                                    "Close the run once the user says they are finished (close=coordinator).")),
                                [COORDINATOR], told=False, approval={"what": "close", "candidate": cand})
            posts.append(post)
            return True

        def judge_last_pass():
            """The last candidate and why its pass no longer holds, recorded for `export` once the run is closed."""
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    candidate = json.load(f)
            except (OSError, ValueError):
                candidate = None
            stale = None
            if isinstance(candidate, dict) and candidate.get("verified_by") and not candidate.get("accepted"):
                # Judged while the run is open, as the board judges a VERIFIED post, and kept for `export` afterwards.
                stale = stale_pass(d, candidate, bool(state.get("closed")))
                if stale and not state.get("closed"):
                    candidate["stale"] = stale
                    atomic_write(os.path.join(d, VERIFICATION_FILE), json.dumps(candidate, indent=2))
            return candidate, stale

        def waiting(member):
            """Whether MEMBER may be woken. One that is `heavy` is not: every path that wakes goes through here."""
            return (not state.get("closed") and not state.get("paused") and not over_budget and not member.get("killed")
                    and not member.get("paused")
                    and not heavy(next(n for n, m in members.items() if m is member), member, posts, cap(state)))

        def checkout_head(why, tail):
            """This checkout's HEAD commit, refused while it has edits HEAD does not hold: WHY says what they would spoil."""
            # Resolved here, in the member's own checkout: a worktree-isolated agent is refused a command
            # that feeds `git rev-parse` into another, so it cannot pass the ID itself in one call.
            import verify  # late: verify.py imports this module; its git() ignores an inherited GIT_DIR
            here = os.getcwd()
            found = verify.git(here, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
            if found is None:
                sys.exit("HEAD is no commit here: run `%s` from your checkout%s" % (cmd, tail))
            # HEAD of a checkout with edits in it is not the work being reported: the edits are. A new file
            # nobody added counts: verification merges the commit and would never see it.
            try:
                top = verify.toplevel(here)
                if top is None:
                    raise ValueError("it is not inside a Git checkout")
                # Run data is the .swarm folder of this run's project, which need not be the top of the
                # repository: the same path is left out of the member's own checkout.
                project = verify.repository(verify.Path(os.path.dirname(os.path.dirname(os.path.abspath(d)))))
                loose = verify.pending_changes(verify.Path(os.fsdecode(top.rstrip(b"\n"))), project and project[1])
            except (ValueError, OSError) as error:
                sys.exit("git could not read this checkout, so HEAD cannot be %s: %s" % ("reported" if cmd == "ready" else "used", error))
            if loose:
                names = ", ".join(shown(path) for path in loose[:5]) + (" and more" if len(loose) > 5 else "")
                sys.exit("this checkout has uncommitted changes or untracked files, so %s: %s. "
                         "Commit them or add them to .gitignore first%s" % (why, names, tail))
            return here, found.decode().strip()

        def relocked():
            """The board as it stands once the lock, let go while git worked, is held again: the caller checks anew
            whatever it had checked, since any member's command may have run meanwhile."""
            fcntl.flock(lock, fcntl.LOCK_EX)
            return load(d)

        def run_plan(author, waiter=False):
            """Prepare the run's planned candidate, if one is planned and the team is ready, and hand the verifiers its
            test command in the coordinator's name. Called after each step that can complete the team: a READY, a
            confirmed finding, a retirement, the plan itself. The board's state decides this step, so no turn of the
            coordinator's is spent on it. Seen live: each candidate cost the coordinator a wake at 180k tokens to run
            one command and post its output. The lock is let go meanwhile: verify.py takes it, and a merge may take
            long. The candidate on the table is kept when it already holds these files and reports. Returns "busy" when
            another verification action held the checkout (the dispatch is then owed, see owe_dispatch), "failed" with
            the reason in `failure`, "done" once every verifier has the candidate's test command, or None when there is
            nothing to dispatch yet."""
            nonlocal state, posts, members
            plan = planned(d)
            if not plan:
                return None
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    standing_table = json.load(f)
            except (OSError, ValueError):
                standing_table = None
            if isinstance(standing_table, dict) and standing_table.get("accepted"):
                # The accepted record stays on the table after its commit, so it holds the plan back only while it still
                # describes the reports and the files: a later READY or edit is new work. Seen in a test: after the
                # commit, no candidate of the run's was ever prepared again.
                import verify  # late: verify.py imports this module
                held_in = standing_table.get("inputs") if isinstance(standing_table.get("inputs"), dict) else {}
                # `stands` reads the accepted candidate's own workers alone: a worker registered since, or a
                # report or withdrawal posted since, is new work it does not see.
                # An observer the candidate left out, by verify.observers' own rule, is no worker registered since.
                left_out = [name for name, entry in team_of(members).items()
                            if entry.get("role") == "worker" and entry.get("consult") != "1" and entry.get("milestone_held") != "1" and name not in held_in]
                owing = {owner for found in ledger(state, posts).values() if found["open"] for owner in found["owners"]}
                watching = verify.observers(members, [*(n for n in held_in if n in members), *left_out], owing)
                is_new = (any(p["seq"] > state.get("accepted_seq", 0) and p.get("kind") in {"ready", "revise"} for p in posts)
                          or any(name not in watching for name in left_out))
                try:
                    # A plan recorded since asks for other checks, and those have not run.
                    is_new = is_new or not (verify.same_plan(plan, standing_table)
                                            and verify.stands(verify.Path(os.path.abspath(d)), standing_table))
                except Exception:  # what it cannot judge is prepared, as before this check
                    is_new = True
                if not is_new:
                    print("candidate %s was already accepted and nothing has changed since: no new candidate is prepared"
                          % standing_table.get("candidate"))
                    return "done"
            waiting_gates = open_gates(state, posts)
            if waiting_gates:
                if isinstance(standing_table, dict) and not standing_table.get("accepted"):
                    check = check_of(standing_table)
                    if check and check.get("state") in LIVE_CHECK and superseded_checks(d, standing_table):
                        stop_checks(d, "superseded")
                print("the planned candidate waits for the gate of " + ", ".join("@" + name for name in waiting_gates))
                return None
            plan_args = [arg for arg in plan if not arg.startswith(GATE_FLAG)]
            fcntl.flock(lock, fcntl.LOCK_UN)
            run_dir = os.path.abspath(d)
            project = os.path.dirname(os.path.dirname(run_dir))
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), VERIFY_SCRIPT)
            done = subprocess.run([sys.executable, "-B", script, run_dir, project, "prepare", *plan_args, "--keep-standing"],
                                  capture_output=True, text=True, stdin=subprocess.DEVNULL)
            state, posts = relocked()
            members = state["members"]
            why = done.stderr.strip()
            if state.get("closed"):  # closed while the lock was let go: a closed journal takes no request
                print("the run closed while its planned candidate was prepared: no test command is posted")
                return "done"
            if BUSY in why and superseded_checks(d, table_of(d)):
                # This run's checks, queued or running, of a candidate this step moved past: they test nothing that can pass.
                stop_checks(d, "superseded")
            if BUSY in why:
                # Another verification action holds the checkout (a test, a prune, another project's prepare). Owed,
                # in the run's own state, to a waiter that takes it up once that action lets go. Seen in a test: the
                # READY that completed the team prepared nothing, and nobody asked again.
                owe_dispatch(author, waiter)
                print("the planned candidate waits for the verification action running in this checkout: it is "
                      "prepared, and its test command posted, when that action ends")
                return "busy"
            made = json.loads(done.stdout.strip().split("\n")[-1]) if done.returncode == 0 else {}
            if made:
                try:
                    with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                        table = json.load(f)
                except (OSError, ValueError) as error:
                    table = error
                current = table.get("candidate") if isinstance(table, dict) else None
                if not isinstance(current, str):
                    made, why = {}, "verification: candidate %s was prepared, but its record could not be read back (%s)" % (
                        made.get("candidate"), table if isinstance(table, Exception) else "no candidate in it")
                elif made.get("candidate") != current:
                    # Another prepare replaced this candidate while the lock was let go: its command tests nothing that
                    # can pass. Seen in a test: the older candidate's command was posted after the newer one's.
                    print("candidate %s was replaced by %s before its test command could be posted; the newer one's stands"
                          % (made.get("candidate"), current))
                    return "done"
                elif table.get("accepted"):
                    print("candidate %s was already accepted; no test command is posted" % current)
                    return "done"
            verifiers = [name for name, entry in members.items() if entry.get("role") == "verifier" and not entry.get("killed")]
            if made and isinstance(state.get("owed_dispatch"), dict) and state["owed_dispatch"].get("failed"):
                # A failure nobody waits on any more, and the plan has prepared since, whoever's step ran it.
                state.pop("owed_dispatch")
                save(d, state)
            if made and detached_for(table, state) and table.get("checks") and not table.get("no_checks"):
                if isinstance(table.get("check"), dict) and table["check"].get("state") == "green":
                    asked = {name for p in posts if p.get("requests") == table["candidate"] for name in p.get("to", ())}
                    waiting = [name for name in verifiers if name not in asked]
                    if not waiting:
                        print("candidate %s was prepared; its checks are %s" % (table.get("candidate"), table["check"].get("state")))
                        return "done"
                    mark = {"candidate": table.get("candidate"), "token": table["check"].get("token"), "state": "green"}
                    post = green_post(table, mark, recipients=waiting, told=author == COORDINATOR)
                    posts.append(post)
                    print("candidate %s was prepared; its green checks were posted to %s" % (
                        table.get("candidate"), ", ".join("@" + name for name in waiting)))
                    return "done"
                queue_checks(d, table)  # the checks run in a waiter, and only their outcome is posted
                return "done"
            if made:
                # Each verifier is asked once for a candidate, whichever dispatch reached it first: two dispatches can
                # meet on one candidate, and a second test of it clears the first one's result. Read off the requests
                # themselves (`requests` on the post), not off a note that names the candidate.
                asked = {name for p in posts if p.get("requests") == made["candidate"] for name in p.get("to", ())}
                waiting = [name for name in verifiers if name not in asked]
                if verifiers and not waiting:
                    print("candidate %s on the table already holds these files and reports, and every verifier has its "
                          "test command" % made["candidate"] if made.get("standing")
                          else "candidate %s: every verifier already has its test command" % made["candidate"])
                    return "done"
                verifiers = waiting
            if made:
                # One post for every verifier: each runs the command with its own name last.
                command = shlex.join(["python3", script, run_dir, project, "test", made["candidate"]])
                if verifiers:
                    last = (verifiers[0], "") if len(verifiers) == 1 else ("<you>", ", with your own name in place of <you>")
                    comparison = ""
                    count = made.get("changed_file_count")
                    if count is not None:
                        files = made["changed_files"]
                        preview = ": " + ", ".join(map(shown, files)) if files else ""
                        if count > len(files):
                            preview += " (+%d more)" % (count - len(files))
                        paths = "path" if count == 1 else "paths"
                        comparison = f"Compared with {made['previous_candidate']}, {count} changed source {paths}{preview}. "
                    if detached_for(table, state) and table.get("no_checks"):
                        ask = "It was prepared with --no-checks: review, then post your verdict."
                    else:
                        ask = "Review every READY you have not answered against your brief, then run exactly%s:\n%s %s" % (
                            last[1], command, last[0])
                    post_message(COORDINATOR, "%s CANDIDATE %s (path %s, digest %s), prepared from the run's plan now that "
                                 "every worker is READY. %sA NOT PASSED needs no word to the coordinator: the READY that answers it "
                                 "prepares the next candidate. %s" % (
                                     " ".join("@" + name for name in verifiers), made["candidate"], made["path"],
                                     made["digest"], comparison, ask), verifiers,
                                 requests=made["candidate"], told=author == COORDINATOR)
                print("candidate %s was prepared from the run's plan%s" % (
                    made["candidate"], " and its test command posted to the verifier" if verifiers
                    else ". No verifier is registered: its test command is\n%s <verifier>" % command))
                return "done"
            if "waiting for READY from" in why or "worker readiness changed" in why or "there are no active workers" in why:
                if author == COORDINATOR and cmd == "dispatch" and not waiter:
                    print("planned: the step that completes the team prepares this candidate and posts its test command "
                          "to the verifier. Nothing is prepared yet (%s)" % why.replace("verification: ", ""))
                return None
            failure["why"] = why
            if author == COORDINATOR:
                # The coordinator's own command reads this; a waiter's output nobody reads, so its caller keeps the
                # failure on the owed dispatch, where attention shows it.
                print("the planned candidate could not be prepared: " + why)
            else:
                # Not this READY's to settle alone: the coordinator hears, and so does each worker a line names.
                poster = COORDINATOR if (waiter or author not in members or members[author].get("killed")) else author
                told = [COORDINATOR, *(n for n in targets(why, members, sender=poster) if n not in (poster, COORDINATOR))]
                post_message(poster, "@coordinator The planned candidate could not be prepared after this READY:\n" + why,
                             told, told=not waiter and poster == author, notice="prepare-failed")
                print("the planned candidate could not be prepared: " + why)
            return "failed"

        failure = {"why": ""}

        def owe_dispatch(author, waiter):
            """Record, under the board lock, that the plan's dispatch waits for the verification lock, and start the one
            waiter that serves it. `token` is new with each refusal, so a dispatch clears only what it served."""
            # A token of its own for each refusal, never reused: a counter would start again once an entry is cleared,
            # and a dispatch still waiting for the lock could then take a newer refusal's entry for the one it served.
            state["owed_dispatch"] = {"token": uuid.uuid4().hex, "author": author}
            save(d, state)
            # A waiter that still holds the waiter lock keeps serving it: one started now would only find that lock
            # taken and end. Told by the lock, not by a process id another process may have been given since.
            if waiter or waiter_running(d):
                return
            try:
                spawn_dispatch(d)
            except OSError as error:  # what was saved stays saved; the dispatch waits for `dispatch`, and attention says so
                state["owed_dispatch"]["failed"] = "the background step that prepares it could not be started (%s)" % error
                save(d, state)
                print("note: this was saved, but the planned candidate's dispatch could not be started (%s). Run dispatch "
                      "once the verification action ends" % error)

        def serve_owed():
            """The waiter: once the verification lock is let go, dispatch what is owed, until nothing is. One at a time,
            by the waiter lock; a refusal made after it looked is seen on its last look, after it lets that lock go."""
            nonlocal state, posts, members
            import verify  # late: verify.py imports this module
            run_dir = os.path.abspath(d)
            gate = verify.lock_directory(verify.Path(os.path.dirname(os.path.dirname(run_dir))), run_dir) / ".verification.lock"
            deadline = time.monotonic() + OWED_WAIT_S
            with open(os.path.join(d, ".dispatch-waiter"), "a") as waiter:
                try:
                    fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return  # another waiter serves it
                while True:
                    owed = state.get("owed_dispatch")
                    if not isinstance(owed, dict) or state.get("closed"):
                        state.pop("owed_dispatch", None)
                        save(d, state)
                        fcntl.flock(waiter, fcntl.LOCK_UN)
                        state, posts = relocked()
                        if isinstance(state.get("owed_dispatch"), dict) and not state.get("closed"):
                            try:  # owed after it looked, while no other waiter could start: taken up again
                                fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                continue
                            except BlockingIOError:
                                return
                        return
                    if owed.get("failed"):
                        return  # attention shows it until `dispatch` serves it
                    if time.monotonic() > deadline:
                        why = "the verification lock of this checkout stayed held for %d minutes" % (OWED_WAIT_S // 60)
                        owed["failed"] = why
                        post_message(COORDINATOR, "@coordinator The planned candidate is still not prepared: %s. Run "
                                     "`dispatch` once it is free" % why, [COORDINATOR], save_roster=True, notice="dispatch-stuck")
                        return
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    acquired = wait_for_gate(d, gate, deadline)
                    state, posts = relocked()
                    if not acquired:
                        continue  # past the deadline, or closed: said at the top, and nothing is prepared after it
                    owed = state.get("owed_dispatch")
                    if not isinstance(owed, dict):
                        continue
                    members = state["members"]
                    outcome = run_plan(owed.get("author") or COORDINATOR, waiter=True)
                    if outcome == "busy":
                        continue
                    current = state.get("owed_dispatch")
                    if isinstance(current, dict) and current.get("token") == owed.get("token"):
                        if outcome == "failed":
                            current["failed"] = failure["why"] or "the planned candidate could not be prepared"
                        else:
                            state.pop("owed_dispatch")
                        save(d, state)

        def announce(table):
            """Post the outcome of the table's ended check, once per token: from the waiter that ran it, or from a later
            one that finds it unposted because the waiter that ran it died first."""
            check = check_of(table)
            if (not check or check.get("state") in LIVE_CHECK or check.get("reason") in UNPOSTED
                    or any(isinstance(p.get("check"), dict) and p["check"].get("token") == check.get("token") for p in posts)):
                return
            if check.get("state") == "code-failure":
                import verify  # late: verify.py imports this module
                if verify.superseded(verify.Path(os.path.abspath(d)), table):
                    check.update(state="infrastructure", reason="superseded")
                    write_table(d, table)
                    check_event(d, table.get("candidate"), check)
                    return
            mark = {"candidate": table.get("candidate"), "token": check.get("token"), "state": check.get("state")}
            if mark["state"] == "green":
                post = green_post(table, mark)
            elif mark["state"] == "code-failure" and rerun_no_owner(d, table, posts):
                table["check"] = new_check(table, tries=2, reason="rerun")
                write_table(d, table)
                check_event(d, mark["candidate"], table["check"])
                return
            elif mark["state"] == "code-failure":
                post = route_post(table, mark)
            else:
                lines = "\n".join(map(result_line, check.get("results") or []))
                # A rerun of `dirty` checks tests files that changed since: the next candidate is the dispatch's to make.
                again = ("The files changed since it was prepared (a member went on, or a check wrote into the tree): "
                         "`board.py %s dispatch` prepares the candidate anew" if check.get("reason") == "dirty"
                         else "`board.py %s checks` runs them again") % os.path.abspath(d)
                post = post_message(COORDINATOR, "@coordinator The checks of candidate %s ended %s (%s): not a rejection of "
                                    "anyone's work.%s\n%s." % (
                                        mark["candidate"], mark["state"], check.get("reason"), "\n" + lines if lines else "",
                                        again), [COORDINATOR], told=False, check=mark)
            posts.append(post)
            if mark["state"] == "green":  # the candidate is this verifier's now: the roster says so for `deliver`
                save(d, state)

        def green_post(table, mark, recipients=None, told=False):
            """The one CANDIDATE post of green checks: every verifier, and the coordinator when one of them has no agent
            to wake (or there is none), since it starts them."""
            verifiers = ([name for name, entry in members.items() if entry.get("role") == "verifier" and not entry.get("killed")]
                         if recipients is None else recipients)
            to = verifiers + ([COORDINATOR] if not verifiers or any(not members[n].get("id") for n in verifiers) else [])
            lines = "\n".join(map(result_line, table["check"].get("results") or []))
            return post_message(COORDINATOR, "%s CANDIDATE %s (path %s, digest %s): its checks ran detached.\n%s\nThe checks "
                                "passed: run nothing. Review the diff and the READY reports, then post your verdict." % (
                                    " ".join("@" + name for name in to), mark["candidate"], table.get("path"),
                                    table.get("digest"), lines), to, told=told, requests=mark["candidate"], check=mark)

        def failure_note(entry):
            log_path = entry.get("log")
            if not log_path:
                return ""
            import verify  # late: verify.py imports this module
            try:
                hits = verify.failure_lines(verify.Path(log_path))
            except (OSError, ValueError):
                return " (log unreadable)"  # said, so a missing pointer is not read as a log with no failing line
            return " (lines %s)" % ", ".join(str(n) for n, _ in hits) if hits else ""

        def route_post(table, mark):
            """A code failure, sent to the one worker whose change the logs name, else to the coordinator."""
            failing = [one for one in table["check"].get("results") or [] if isinstance(one, dict) and one.get("reason") in FAILING]
            if sameness_measured(failing):
                return start_post(table, mark, failing)
            owner, why, files = route_of(d, table, failing, posts)
            owner = owner and successor(owner, members)
            if owner and owner in members and not members[owner].get("killed"):
                if heavy(owner, members[owner], posts, cap(state)):
                    why = "owner-stopped"
                else:
                    return owner_post(table, mark, failing, owner, files)
            elif why == "one-owner":
                why = "no-owner"  # its owner is retired with no successor
            twice = " twice" if (table["check"].get("tries") or 1) > 1 else ""
            text = "@coordinator The checks of candidate %s failed%s, and no one worker's change explains it (%s): %s.\n%s\n" \
                   "Give it to the worker it belongs to, or settle it yourself." % (
                       mark["candidate"], twice, why, ROUTE_WHY[why],
                       "\n".join(result_line(one) + failure_note(one) + start_note(one) for one in failing))
            post = post_message(COORDINATOR, text, [COORDINATOR], told=False, check=mark, route=why)
            event(d, "route", candidate=mark["candidate"], finding=None, to=COORDINATOR, why=why, token=mark["token"])
            return post

        def start_post(table, mark, failing):
            """A code failure the start commit has too: no worker is given it and the coordinator is not woken for it,
            the post waiting on its board with the others it reads when it next acts."""
            twice = " twice" if (table["check"].get("tries") or 1) > 1 else ""
            text = ("@coordinator The checks of candidate %s failed%s, and they fail the same way on the start commit "
                    "%s: nothing this candidate holds causes them, and no worker's change explains them either. Nothing "
                    "to fix in this candidate: the commit the run started from fails them (logs beside each).\n%s" % (
                        mark["candidate"], twice, str(table.get("base") or "")[:12],
                        "\n".join(result_line(one) + failure_note(one) + start_note(one) for one in failing)))
            post = post_message(COORDINATOR, text, [COORDINATOR], told=False, check=mark, route="failing-before")
            event(d, "route", candidate=mark["candidate"], finding=None, to=COORDINATOR, why="failing-before",
                  token=mark["token"])
            return post

        def owner_post(table, mark, failing, owner, files):
            """The engine's NOT PASSED of OWNER: a finding the board numbers, as a verdict's, with the check's class as
            its cause, and the verdict's pause once the worker has failed REWORK_PAUSE times in a row."""
            first = failing[0]
            number = 1 + max((int(name[1:]) for entry in posts for name in entry.get("findings", [])), default=0)
            raised = {"id": "F%d" % number, "cause": first.get("class") if first.get("class") in CAUSES else "integration",
                      "evidence": "%s check `%s` %s; log %s%s; names %s" % (
                          first.get("class"), first.get("command"),
                          "exit %s" % first.get("exit") if first.get("reason") == "exit" else first.get("reason"),
                          first.get("log"), failure_note(first), ", ".join(files))}
            given = {"outcome": "fail", "rejects": [owner], "raised": [raised], "ruled": {},
                     "note": "Found by the candidate's detached checks, not by a verifier: fix it, then answer %s in your "
                             "next READY." % raised["id"]}
            text = verdict_text(given, mark["candidate"])
            fields = {"outcome": "fail", "rejects": [owner], "findings": [raised["id"]], "raised": [raised], "rulings": {},
                      "candidate": mark["candidate"], "digest": table.get("digest"), "check": mark, "route": "one-owner"}
            stuck = ""
            if not state.get("paused"):  # the verdict's pause, as `verdict` counts it
                seq = len(posts) + 1
                failed = repeated(state, posts + [{"seq": seq, "agent": COORDINATOR, "text": text, "to": [owner], **fields}])
                stuck = next((FAILED_IN_A_ROW % (name, len(seqs)) for name, seqs in failed.items()
                              if seqs[-1] == seq and len(seqs) >= REWORK_PAUSE), "")
            if stuck:
                state["paused"], state["paused_by"] = stuck, "check"
                fields["paused_run"] = stuck
            post = post_message(COORDINATOR, text, [owner], save_roster=bool(stuck), told=False, **fields)
            event(d, "route", candidate=mark["candidate"], finding=raised["id"], to=owner, why="one-owner", token=mark["token"])
            return post

        def successor_slot(old, after, word):
            """Register the slot a fresh verifier takes for the candidate AFTER its predecessor's verdict.

            A verifier is fresh for one candidate: one that gave a fail or blocked verdict has spent its pass, and
            keeping it through the rework rounds is what makes it sit cold and re-read its whole brief once the next
            candidate is ready. The spawn stays the coordinator's — nothing in production calls `agent.spawn` — so the
            slot is registered `checks_held` and the board wakes the coordinator to start it once its candidate is
            actionable (Mode B). Returns the new member's name, or None when a successor could never start.
            """
            if keeps_accepted_milestone(members[old], state):
                return None
            new = successor_name(old, members)
            entry = {key: value for key, value in members[old].items() if key in INHERITED}
            if members[old].get("sized"):  # an effort its size gave it: the successor takes its own from the size
                entry.pop("effort", None)
            if members[old].get("budget"):  # a cap named for the piece stays on it
                entry["budget"] = members[old]["budget"]
            if "alloc" in members[old]:  # the piece changes hands, and its share with it
                entry["alloc"] = members[old]["alloc"]
            entry["generation"] = member_generation(members[old]) + 1
            entry["last_read_seq"] = len(posts)
            entry["checks_held"] = "1"
            if word == "NOT PASSED" and after:
                # A fail rejected work nobody has reworked yet. A blocked verdict rejected none: the candidate on the
                # table is still the one to test, so its successor starts on it as soon as its checks allow.
                entry["after_candidate"] = after
            members[new] = entry
            members[old]["replaced_by"] = new
            retire_member(d, state, posts, old, members[old], "verdict",
                          "gave %s on %s" % (word, ("candidate " + after) if after else "the candidate on the table"))
            for member in members.values():  # whoever waited for the old verifier waits for the successor
                for key in ("depends", "after"):
                    if member.get(key):
                        member[key] = ",".join(dict.fromkeys(
                            new if dep == old else dep for dep in member[key].split(",") if dep))
            open_findings = [(name, found) for name, found in ledger(state, posts).items() if found.get("open")]
            ruled = ("\nRule on every open one in your verdict on that candidate, {\"F1\": \"resolved\"} or "
                     "{\"F1\": \"open\"}:\n" + "\n".join(
                         "- %s (#%d): %s" % (name, found["seq"], found["text"] or SEE_POST)
                         for name, found in open_findings)
                     ) if open_findings else "\nNo finding is open: the candidate after this one is yours to review whole."
            waits = ("you verify the candidate prepared after the one it rejected, whole, and no earlier one. You start "
                     "once that candidate exists and its checks are green: the coordinator launches your agent then."
                     ) if entry.get("after_candidate") else (
                "you verify the candidate still on the table, whole, once its checks allow.")
            if "after_candidate" in entry:  # the brief about to be posted: a later one starts it early
                entry["after_brief"] = len(posts) + 1
            posts.append(post_message(
                COORDINATOR, "@%s BRIEF (replaces %s)\n@%s gave %s on %s and is retired: %s%s"
                % (new, old, old, word, ("candidate " + after) if after else "the candidate on the table", waits, ruled),
                [new], save_roster=True, brief=new))
            event(d, "transition", what="verifier-successor", member=new, replaces=old, candidate=after or "",
                  held=entry.get("after_candidate") or "")
            return new

        def retire_verifier(old, after, word, why):
            """Retire a verifier with no successor: the candidate's one ceiling succession is spent, or a successor
            would keep the milestone the run has accepted. The coordinator decides what happens to its piece."""
            retire_member(d, state, posts, old, members[old], "verdict", why)
            save(d, state)
            event(d, "transition", what="verifier-retired", member=old, candidate=after or "", why="verdict")
            print("verifier @%s retired after %s on candidate %s, with no successor: %s"
                  % (old, word, after or "none", why))

        def replace_verifier(old, after, word, capped):
            """Act on a verdict that spent its verifier: register the successor slot, or retire it alone and let the
            coordinator decide. Capped says it stopped at its context ceiling, which spends the candidate's one."""
            successor = successor_slot(old, after, word) if not (capped and after and after in capped_successions(state)) else None
            if successor and capped and after:
                capped_successions(state).append(after)
            if successor:
                save(d, state)
                print("verifier @%s retired after %s; @%s is registered and waits, held, for its candidate: start it with "
                      "Agent once the board asks" % (old, word, successor))
                return
            if capped and after:
                why = ("candidate %s already spent its verifier on the ceiling; the coordinator decides (raise "
                       "context_cap, or split the candidate)" % after)
            elif keeps_accepted_milestone(members[old], state):
                why = "a successor would keep the milestone the run has accepted and could never start"
            else:
                why = "no candidate for a successor to take"
            retire_verifier(old, after, word, why)

        def serve_checks():
            """The checks waiter (`checks --owed`): run the queued checks of the candidate on the table through verify.py,
            one token at a time, and post each outcome. One waiter at a time, by its lock, which verify.py holds as well."""
            nonlocal state, posts, members
            with open(os.path.join(d, CHECKS_WAITER), "a") as waiter:
                try:
                    fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return  # another waiter serves them
                while True:
                    table = None if state.get("closed") else table_of(d)
                    announce(table)
                    check = check_of(table)
                    if not check or check.get("state") != "queued":
                        # Let go, then a last look: what was queued after it looked, while no other waiter could start.
                        fcntl.flock(waiter, fcntl.LOCK_UN)
                        state, posts = relocked()
                        members = state["members"]
                        if not queued_check(d, state):
                            return
                        try:
                            fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            return
                        continue
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    run_verify_checks(d, table, check["token"], waiter.fileno())
                    state, posts = relocked()
                    members = state["members"]
                    crashed(check["token"])

        def gate_failure_post(name, gate_rec, failing):
            """The engine's NOT PASSED of NAME for a failed gate, addressed to NAME only."""
            next_num = 1 + max((int(fid[1:]) for entry in posts for fid in entry.get("findings", [])), default=0)
            raised, lines = [], []
            for idx, r in enumerate(failing):
                fid = "F%d" % (next_num + idx)
                why = "exit %s" % r.get("exit") if r.get("reason") == "exit" else r.get("reason")
                # A command that already failed on the starting commit names that log too: it is the evidence.
                start = r.get("start_log") if r.get("reason") == "failing-before" else None
                baseline = " (the starting commit fails it too: log %s)" % start if start else ""
                evidence = "%s gate `%s`: %s in %ss%s; log %s%s" % (
                    r.get("class"), r.get("command"), why, r.get("seconds"), baseline, r.get("log"), failure_note(r))
                cause = r.get("class") if r.get("class") in CAUSES else "compile"
                raised.append({"id": fid, "evidence": evidence, "cause": cause, "revision": gate_rec.get("commit")})
                lines.append("- %s: %s" % (fid, evidence))
            fids = [entry["id"] for entry in raised]
            # A gate that fails on the commit the READY started from lands nothing whatever the member changes: the
            # run cannot pass it, and only the coordinator (or the user) decides what happens to it.
            baseline = [r for r in failing if r.get("reason") == "failing-before"]
            fix = "Fix it, commit, and report READY again answering %s in answers." % ", ".join(fids)
            land = ("%s %s on the commit your READY started from, so this READY cannot land whatever you change: tell the "
                    "user." % (", ".join(fids), "fails" if len(baseline) == 1 else "fail"))
            text = "NOT PASSED @%s: the gate on your READY #%s (commit %s) failed\n%s\n%s" % (
                name, gate_rec.get("seq"), str(gate_rec.get("commit") or "")[:12], "\n".join(lines), land if baseline else fix)
            gate_mark = {"member": name, "seq": gate_rec.get("seq"), "commit": gate_rec.get("commit"),
                         "token": gate_rec.get("token"), "state": gate_rec.get("state")}
            fields = {"outcome": "fail", "rejects": [name], "findings": fids, "raised": raised,
                      "rulings": {}, "gate": gate_mark}
            stuck = ""
            if not state.get("paused"):
                seq = len(posts) + 1
                failed = repeated(state, posts + [{"seq": seq, "agent": COORDINATOR, "text": text, "to": [name], **fields}])
                stuck = next((FAILED_IN_A_ROW % (who, len(seqs)) for who, seqs in failed.items()
                              if seqs[-1] == seq and len(seqs) >= REWORK_PAUSE), "")
            if stuck:
                state["paused"], state["paused_by"] = stuck, "gate"
                fields["paused_run"] = stuck
            to = [name]
            if heavy(name, members[name], posts, cap(state)):
                # As route_post: a worker past its context stop is not woken, so the coordinator hears of it too.
                to.append(COORDINATOR)
                text = "@coordinator @%s is stopped at its context ceiling (%s): give this to a successor or settle it.\n%s" % (
                    name, ROUTE_WHY["owner-stopped"], text)
                event(d, "route", member=name, finding=fids[0], to=COORDINATOR, why="owner-stopped", token=gate_rec.get("token"))
            post = post_message(COORDINATOR, text, to, save_roster=bool(stuck), told=False, **fields)
            posts.append(post)

        def gate_unknown_post(name, gate_rec):
            """The engine's notice of NAME's gate that ended with nothing to judge: not a rejection of anyone's work, and
            the commit it gated is in no candidate. Addressed to the coordinator; NAME hears it too."""
            why = gate_rec.get("reason") or gate_rec.get("state")
            text = ("The gate on @%s's READY #%s (commit %s) ended %s: not a rejection of anyone's work, and the commit "
                    "is in no candidate until a gate of it passes. Have @%s report READY again once the gate can run, or "
                    "tell the user it cannot" % (name, gate_rec.get("seq"), str(gate_rec.get("commit") or "")[:12], why, name))
            gate_mark = {"member": name, "seq": gate_rec.get("seq"), "commit": gate_rec.get("commit"),
                         "token": gate_rec.get("token"), "state": gate_rec.get("state")}
            posts.append(post_message(COORDINATOR, text, [COORDINATOR, name], told=False, gate=gate_mark))

        def publish_gate(name, token):
            """NAME's ended gate TOKEN, once: its NOT PASSED post, or the pass-through to the plan, then `published` on
            it. A waiter that dies first leaves it unpublished, and recovery starts one that publishes it."""
            nonlocal state, posts, members
            entry = members.get(name)
            gate_rec = entry.get("gate") if isinstance(entry, dict) else None
            latest = latest_reports(posts).get(name)
            if (entry and not entry.get("killed") and isinstance(latest, dict) and latest.get("kind") == "ready"
                    and latest.get("seq") == gate_rec.get("seq")):
                failing = [r for r in (gate_rec.get("results") or []) if isinstance(r, dict)
                       and r.get("reason") in FAILING] if gate_rec.get("state") == "code-failure" else []
                told = any(isinstance(p.get("gate"), dict) and p["gate"].get("token") == token for p in posts)
                # Only a gate that passed lets this worker's commit into a candidate. One that found a defect is that
                # worker's NOT PASSED, and one that ended with nothing to judge (a timeout, a checkout that could not be
                # made) is announced as that: it used to run the plan as if it had passed, and nobody heard of it.
                current = gate_rec.get("state")
                if current == GATE_PASSED:
                    run_plan(name)  # lets the lock go: state is read again below
                elif current in LIVE_CHECK:
                    pass  # not ended: its waiter, or the recovery that started one, finishes it
                elif failing and not told:
                    gate_failure_post(name, gate_rec, failing)
                elif not told:
                    gate_unknown_post(name, gate_rec)
            entry = state["members"].get(name)
            gate_rec = entry.get("gate") if isinstance(entry, dict) else None
            if isinstance(gate_rec, dict) and gate_rec.get("token") == token:
                gate_rec["published"] = True
                save(d, state)

        def serve_gate(name):
            """The per-member gate waiter (`checks --gate=NAME`): serve queued gates for NAME via verify.py gate."""
            nonlocal state, posts, members
            run_dir = os.path.abspath(d)
            project = os.path.dirname(os.path.dirname(run_dir))
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), VERIFY_SCRIPT)
            with open(gate_file(d, GATE_WAITER_PREFIX, name), "a") as waiter:
                try:
                    fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return
                while True:
                    entry = members.get(name)
                    gate_rec = entry.get("gate") if isinstance(entry, dict) else None
                    if unpublished_gate(gate_rec) and not state.get("closed"):
                        publish_gate(name, gate_rec["token"])  # its waiter died before it did
                        continue
                    if state.get("closed") or not isinstance(gate_rec, dict) or gate_rec.get("state") != "queued":
                        fcntl.flock(waiter, fcntl.LOCK_UN)
                        state, posts = relocked()
                        members = state["members"]
                        entry = members.get(name)
                        gate_rec = entry.get("gate") if isinstance(entry, dict) else None
                        if state.get("closed") or not isinstance(gate_rec, dict) or gate_rec.get("state") != "queued":
                            return
                        try:
                            fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            continue
                        except BlockingIOError:
                            return
                    token = gate_rec["token"]
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    with contextlib.suppress(OSError):
                        subprocess.run([sys.executable, "-B", script, run_dir, project, "gate", name,
                                        "--token=" + token], pass_fds=(waiter.fileno(),),
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    state, posts = relocked()
                    members = state["members"]
                    entry = members.get(name)
                    gate_rec = entry.get("gate") if isinstance(entry, dict) else None
                    if not isinstance(gate_rec, dict) or gate_rec.get("token") != token:
                        continue
                    if gate_rec.get("state") in LIVE_CHECK:  # gates never requeue: verify wrote no outcome, nor will
                        running = gate_running_record(d, name)
                        if running.get("token") == token and foreign_group(running.get("check_pgid")):
                            signal_group(running["check_pgid"], signal.SIGKILL)  # its command runs in a session of its own
                        with contextlib.suppress(OSError):
                            os.remove(gate_file(d, GATE_RUNNING_PREFIX, name, JSON_EXT))
                        end_gate(d, state, name, "crashed")
                    publish_gate(name, token)

        def crashed(token):
            """verify.py ended and left the check it ran with TOKEN queued or running: it wrote no outcome, nor will."""
            table = None if state.get("closed") else table_of(d)
            check = check_of(table)
            if check and check.get("token") == token and check.get("state") in LIVE_CHECK:
                running = running_record(d)
                if running.get("token") == token and foreign_group(running.get("check_pgid")):
                    # Each command runs in a session of its own: one verify.py died running would go on in the checkout.
                    signal_group(running["check_pgid"], signal.SIGKILL)
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(d, CHECKS_RUNNING))
                end_check(d, table, "crashed")

        def unmerged(repo, deps, revision):
            """The dependencies, of {name: READY post}, whose READY commit REVISION does not contain."""
            return [dep for dep, post in deps.items() if post.get("revision") and not is_ancestor(repo, post["revision"], revision)]

        def replace_member(old, new, typed, trigger=""):
            """Put NEW in @OLD's place with the TYPED fields, its BRIEF on the board. Every refusal comes before the first
            write, and the roster is saved with the BRIEF pending in it: cut short before that save @OLD stands as it
            was, after it the next load posts the BRIEF. TRIGGER is the `handover_due` reason when the engine does it."""
            # A removed member can still be replaced: that is how the members waiting for it get a successor.
            if old == COORDINATOR or new in members or not usable_name(new, members):
                sys.exit("replace needs an existing member and a new, unused name that is not a group's")
            if members[old].get("replaced_by"):
                sys.exit("@%s was already replaced by @%s; replace @%s instead" % (old, members[old]["replaced_by"], members[old]["replaced_by"]))
            before_counts, before_family = roster_counts(state), set(family_limit_errors(state))
            entry = {key: value for key, value in members[old].items() if key in INHERITED}
            if members[old].get("sized"):  # an effort its size gave it: the successor takes its own from the size
                entry.pop("effort", None)
            # One more generation than the member it succeeds; a roster from before 0.8.0 has none to count from.
            entry["generation"] = member_generation(members[old]) + 1
            given = assignments(typed, MEMBER_FIELDS - {"killed", "why"})
            if members[old].get("budget"):  # a cap named for the piece stays on it: the default would be a raise nobody gave
                entry["budget"] = members[old]["budget"]
            entry.update(given)
            if "milestone" not in given and keeps_accepted_milestone(entry, state):
                sys.exit("@%s's milestone %s was accepted, so @%s would keep it and never start: give it an open one "
                         "(milestone=NAME) or register a member for the piece (member NAME …); nothing was changed"
                         % (old, entry["milestone"], new))
            if "milestone" in given:  # as `member` takes it
                why = milestone_refusal(new, given["milestone"], entry.get("role", "worker"), given.get("id"),
                                        state.get("milestones") if isinstance(state.get("milestones"), list) else [])
                if why:
                    sys.exit(why + "; nothing was changed")
                if not given["milestone"]:
                    entry.pop("milestone", None)
            if members[old].get("profile") in READ_ONLY and "profile" in given and given["profile"] not in READ_ONLY and "writes" not in given:
                entry.pop("writes", None)  # as in `member`: a specialist turned worker or designer writes again unless told otherwise
            if (kind_of(entry) == "investigator" and family(model_of(entry)) == "fable"
                    and not (kind_of(members[old]) == "investigator" and family(model_of(members[old])) in {"opus", "fable"}
                             and effort_of(entry) == "medium")):
                sys.exit("Fable escalation requires replacing an Opus investigator with model=fable effort=medium")
            entry["last_read_seq"] = len(posts)
            if "alloc" in members[old]:  # the piece changes hands, and its share with it
                entry["alloc"] = members[old]["alloc"]
            # As at a retirement: the commit that counted when it left, so work built on a report that stood stays good.
            ready_post = readiness(members, posts).get(old)
            standing = (ready_post or {}).get("revision")
            commit, work = predecessor_work(d, old, members, posts, standing or members[old].get("stood"))
            if commit:
                entry["predecessor_commit"] = commit
                if isinstance(members[old].get("synced_deps"), dict):  # merged into that commit, so in the successor's too
                    entry["synced_deps"] = dict(members[old]["synced_deps"])
                if members[old].get("isolated") == "1" or given.get("isolated") == "1":  # `sync` refuses the shared checkout
                    work.append("First, from your own worktree, run `board.py %s sync %s`: it merges that commit."
                                % (os.path.abspath(d), new))
            if standing:
                members[old]["stood"] = standing
            if trigger:
                members[old]["handed_over"] = trigger
            members[old]["killed"] = "1"
            members[old]["replaced_by"] = new
            members[old].pop("paused", None)
            # Folded before it is validated, as `member` does: a verifier is refused a wait given as after= too. Only
            # the names this command asks for are checked as new: an inherited wait for a retired member stays.
            asked = ",".join(filter(None, [given.get("depends", ""), given.get("after", "")]))
            named = {"depends", "after"} & given.keys()
            merge_after(entry, given, members[old].get("after", ""))
            if named:
                given["depends"] = asked
            if entry.get("role") != "verifier" and "after_checks" not in given:
                entry.pop("after_checks", None)  # a verifier's own, dropped with its role as `reviews` is
            validate_member(new, entry, given, members)
            if "reviews" in given:
                set_reviews(entry, given["reviews"], members)
            elif entry.get("role") != "verifier":
                entry.pop("reviews", None)
            if given.get("id"):  # started as it is registered, as in `member`
                started_as(entry)
            if given.get("group") in {"", "-"}:
                entry.pop("group", None)
            if "depends" in given:
                entry["depends"] = ",".join(dependencies(entry))
            members[new] = entry
            # Resolved through the chain: a question put to an earlier, already retired member is the successor's too.
            open_questions = [seq for seq, _, recip in unanswered(members, posts) if successor(recip, members) == new]
            for member in members.values():  # whoever waited for the old member now waits for the new one
                if member.get("depends"):
                    member["depends"] = ",".join(dict.fromkeys(new if dep == old else dep for dep in dependencies(member)))
                if member.get("after"):
                    member["after"] = ",".join(dict.fromkeys(new if dep == old else dep for dep in member["after"].split(",")))
                if member.get("reviews"):  # and whoever reviewed its READY early reviews the successor's, if still a non-consultant worker
                    if entry.get("role") == "worker" and entry.get("consult") != "1":
                        updated = list(dict.fromkeys(new if dep == old else dep for dep in member["reviews"].split(",") if dep))
                    else:
                        updated = list(dict.fromkeys(dep for dep in member["reviews"].split(",") if dep and dep != old))
                    if updated:
                        member["reviews"] = ",".join(updated)
                    else:
                        member.pop("reviews", None)
            stranded(new, members)
            # Only what this command asks for: an inherited wait for a removed member is the blocked
            # state Attention already lists, and replacing the waiter must stay possible.
            if any(dep not in members or members[dep].get("role") != "worker" or members[dep].get("killed")
                   or members[dep].get("consult") == "1" for dep in dependencies(given)):
                sys.exit("dependencies must be registered, active non-consultant workers; nothing was changed")
            looped = cyclic(members)
            if looped:
                sys.exit("dependency cycle through @%s: a member that waited for @%s would wait for itself; nothing was changed"
                         % (looped, old))
            # Whoever waited for the old member waits for the successor now: a milestone it names holds them all.
            if ({"depends", "after", "milestone"} & given.keys()) and crosses_milestones(new, members):
                sys.exit(CROSSED_MILESTONES + "; nothing was changed")
            hold_milestones(state)
            if given.get("id") and entry.get("milestone_held") == "1":
                sys.exit(held_refusal(state, new, entry) + "; nothing was changed")
            errors = added_limit_errors(state, before_counts, before_family)
            if errors:
                sys.exit("over the run's limits, nothing was changed: " + "; ".join(errors))
            stop_gate(d, state, old, "killed", persist=False)
            if model_of(entry).lower() == "inherit" and any(f in state.get("limits", {}) for f in FAMILIES):
                print(f"note: @{new} has model=inherit, which cannot be checked against family limits here", file=sys.stderr)
            briefs = [p for p in posts if p["agent"] == COORDINATOR and old in p["to"] and briefed(p)]
            # A post with `ask` is the old member's brief by the members its fields name: its own when it names the old
            # member alone, shared when it names others too. Legacy: an older one goes by its
            # `to`, with the first line telling a brief addressed to the member from one that names it further down;
            # one that reached others too is shared: it goes along, but never stands in for the member's own. When
            # none was addressed to it, those that name it stand in.
            def addressed(p):
                head, _, rest = p["text"].partition("\n")
                return old in targets(head, members, include_killed=True, sender=COORDINATOR) or old not in mentions(rest)
            heads = [(p, [n for n in briefed(p) if n != new]) for p in briefs if "ask" in p and old in briefed(p)]
            heads += [(p, [n for n in p["to"] if n != new]) for p in briefs if "ask" not in p and addressed(p)]
            heads.sort(key=lambda head: head[0]["seq"])
            own = [p for p, reached in heads if reached == [old]] or ([] if heads else [p for p in briefs if "ask" not in p])
            shared = [p for p, reached in heads if len(reached) > 1]

            def brief_body(post):  # a brief by its field may have no BRIEF word: its first line loses its mentions
                lines = post["text"].split("\n")
                head = REPORT_WORD.match(lines[0])
                # Only the BRIEF heading goes: `SHUTDOWN handling must …` in a brief by its field is the task's own words.
                first = (lines[0][head.end():] if head and head[1] == "BRIEF" else re.sub(r"^(?:@[\w-]+[ \t,:]*)*", "", lines[0], flags=re.A)).strip()
                return "\n".join(([first] if first else []) + lines[1:])

            parts = ["Shared brief #%d: %s" % (p["seq"], brief_body(p)) for p in shared] + [brief_body(p) for p in own[-1:]]
            body = "\n".join(parts) or "(@%s had no brief on the board)" % old
            history = " ".join("#%d" % p["seq"] for p in posts if p["agent"] == old) or "none"
            # what the old member was sent and never read (or left unanswered) would otherwise be lost with it
            owed_seqs = sorted({p["seq"] for p in posts if old in p["to"] and p["seq"] > members[old]["last_read_seq"]}
                               | set(open_questions))
            owed = " ".join("#%d" % seq for seq in owed_seqs)
            if policy_of(state)["handover"] == "on":
                meta = {}
                rec = write_handover(d, state, posts, old, "replace", successor=new, ready=ready_post,
                                     swallow_error=True, out=meta)
                rec_line = "Handover record: " + (meta["path"] if meta.get("written") else "not written (%s)" % meta.get("error"))
                if rec["revision"]:
                    rev_line = "Revision: %s (%s; %s)" % (rec["revision"], rec["revision_from"], "verified" if rec["verified"] else "not verified")
                else:
                    rev_line = "Revision: none recorded"
                scope_val = rec["remaining_scope"]
                if scope_val is None:
                    scope_line = "Remaining scope: not recorded"
                elif not scope_val:
                    scope_line = "Remaining scope: none"
                else:
                    scope_line = "Remaining scope:\n" + "\n".join("- " + str(item) for item in scope_val)
                findings_block = ""
                if rec["open_findings"]:
                    f_lines = [
                        "- %s (#%d%s): %s" % (
                            f["id"], f["seq"], ", " + f["cause"] if f.get("cause") else "", f["text"] or SEE_POST)
                        for f in rec["open_findings"]
                    ]
                    findings_block = (
                        "\nThe verifier's open findings on this work are yours. Answer each in your READY's answers, "
                        "{\"F1\": {\"status\": \"fixed\" or \"disputed\", \"evidence\": \"...\"}}:\n" + "\n".join(f_lines)
                    )
                nc = rec["next_check"]
                if nc:
                    if nc.get("exit") is not None or nc.get("log"):
                        nc_detail = " (exit %s; log %s)" % (nc.get("exit"), nc.get("log"))
                    else:
                        nc_detail = ""
                    nc_line = "Next check: %s `%s`%s" % (nc.get("class") or "integration", nc.get("command"), nc_detail)
                else:
                    nc_line = "Next check: none recorded"
                de_block = ("\nDead ends @%s reported (do not repeat them):\n" % old
                            + "\n".join("- " + entry for entry in rec["dead_ends"])) if rec["dead_ends"] else ""
                cw_block = ("\nClosing words: " + ", ".join(rec["closing_words"])) if rec["closing_words"] else ""
                tail = "\n%s\n%s\n%s%s\n%s%s%s" % (rec_line, rev_line, scope_line, findings_block, nc_line, de_block, cw_block)
            else:
                inherited = ["%s (#%d): %s" % (name, finding["seq"], finding["text"][:160] or SEE_POST)
                             for name, finding in ledger(state, posts).items() if finding["open"] and new in finding["owners"]]
                tail = ("\nThe verifier's open findings on this work are yours. Answer each in your READY's answers, "
                        "{\"F1\": {\"status\": \"fixed\" or \"disputed\", \"evidence\": \"...\"}}:\n- " + "\n- ".join(inherited)) if inherited else ""
            post_message(COORDINATOR, "@%s BRIEF (replaces %s)\n%s\nPredecessor: %s was retired. %sIts posts: %s. "
                         "Read them before you start, with the show command for %s, and do not redo what they report as done.%s%s"
                         % (new, old, body, old, "".join(one + " " for one in work), history, old,
                            " It left these posts addressed to it unread or unanswered, which are now yours to answer: %s." % owed if owed else "",
                            tail),
                         [new], save_roster=True, told=not trigger, brief=new)
            if not trigger:
                print("spawn @%s as swarm:%s; the hooks record its id (run member %s id=<agent id> only if status still "
                      "shows none)" % (new, kind_of(entry), new))
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    landed = json.load(f).get("accepted")
            except (OSError, ValueError, AttributeError):
                landed = False
            if entry.get("role") == "verifier" and not landed:
                # The request for the candidate on the table went to the old verifier, by name, and dispatch counts
                # it as sent: the plan runs again, keeps that candidate and sends its command to the successor. An
                # accepted candidate asks for no test.
                run_plan(COORDINATOR)

        def hand_over(name):
            """The member registered in @NAME's place when `handover_due` says so and it could be, else ''. Never ends the
            command it runs in: a refused replacement has written nothing, and the roster is read back as it stands."""
            nonlocal state, posts, members
            trigger = handover_due(state, posts, name, time.time())
            if not trigger:
                return ""
            member, held = members[name], members[name]["held"]
            own = member_budget(state, member)
            why = ""
            try:
                # What its predecessor had left of its budget, never a fresh cap.
                replace_member(name, next_name(name, members), ["budget=%d" % (own - used_by(state, member))] if own else [], trigger)
            except (SystemExit, ValueError, OSError) as error:
                why = str(error)
            state, posts = load(d)
            members = state["members"]
            new = members[name].get("replaced_by", "")
            event(d, "transition", what="handover" if new else "handover-refused", member=name, successor=new,
                  held=held, trigger=trigger, why=why[:300])
            return new

        if cmd == "started":
            name = known(args[0])
            member = members[name]
            address, expected = args[1], args[2]
            isolated = None
            if len(args) == 4:
                if args[3] not in {"isolated=0", "isolated=1"}:
                    sys.exit("started optional 4th argument must be isolated=0 or isolated=1")
                isolated = args[3].partition("=")[2]
            if member.get("killed") or name == COORDINATOR:
                sys.exit("the assignment is no longer active")
            if member.get("milestone_held") == "1":
                cur_ms = next((m.get("name") for m in (state.get("milestones") or []) if m.get("stage") == "started"), "current")
                sys.exit("@%s belongs to milestone %s, which starts once milestone %s is accepted, its commit has landed and `milestone --next` has run"
                         % (name, member.get("milestone"), cur_ms))
            validate_member(name, member, {"id": address}, members)
            if member.get("id") == address:
                dirty = False
                for key in ("wake_claim", "last_nudged_seq", "told"):
                    if key in member:
                        member.pop(key, None)
                        dirty = True
                if isolated is not None and member.get("isolated") != isolated:
                    member["isolated"] = isolated
                    dirty = True
                if dirty:
                    save(d, state)
                return
            if member.get("id", "") != expected:
                sys.exit("the roster address changed while the agent was starting")
            # What the old agent read, the new one has not.
            for key in AGENT_STATE:
                member.pop(key, None)
            readdressed(state, member)
            member["id"] = address
            started_as(member)
            if isolated is not None:
                member["isolated"] = isolated
            else:
                member.pop("isolated", None)
            save(d, state)

        elif cmd == "member":
            name = args[0].lstrip("@").lower()
            # a member registered before names had to end in a letter or digit stays manageable
            if name not in members and not usable_name(name, members):
                sys.exit("bad member name %r: use lowercase letters, digits, underscores and hyphens, ending in a letter or digit, and not a group's name or %s"
                         % (name, ", ".join(sorted(RESERVED))))
            before_counts, before_family = roster_counts(state), set(family_limit_errors(state))
            was_fable_inv = (name in members and kind_of(members[name]) == "investigator"
                             and family(model_of(members[name])) == "fable")
            created = name not in members
            member = members.setdefault(name, {"role": "worker", "last_read_seq": len(posts), "generation": 0})
            previous = member.copy()
            changes = assignments(args[1:], MEMBER_FIELDS)
            if re.fullmatch(r"\+[0-9]{1,15}", changes.get("budget", "")):
                # An increment on the budget in force for it now, under the lock, as `limit budget=+N` does.
                standing = 0 if created else member_budget(state, member)
                if not standing:
                    sys.exit("budget=%s raises @%s's budget, and it has none: give the figure, budget=<tokens>"
                             % (changes["budget"], name))
                changes["budget"] = str(standing + int(changes["budget"][1:]))
            if created and "killed" in changes:
                sys.exit("@%s is not on the roster, so there is nobody to retire. Nothing was changed" % name)
            # A retired member's record is history: its role still says whose verdicts and reports its posts were.
            if previous.get("killed") and changes.keys() - {"killed", "why"}:
                sys.exit("@%s has been retired, so its assignment no longer changes. To put a member in its place, %s"
                         % (name, put_in_place([name], state)))
            if "id" in changes and changes["id"] != member.get("id"):
                for key in AGENT_STATE:
                    member.pop(key, None)
                readdressed(state, member)
                if "isolated" not in changes:
                    member.pop("isolated", None)
            milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else []
            if "milestone" in changes:
                why = milestone_refusal(name, changes["milestone"], changes.get("role", member.get("role", "worker")),
                                        changes.get("id") or member.get("id"), milestones)
                if why:
                    sys.exit(why)
                if not changes["milestone"]:
                    member.pop("milestone", None)
                    changes.pop("milestone", None)
            elif created and milestones and changes.get("role", member.get("role", "worker")) != "verifier":
                default_ms = next((m["name"] for m in milestones if isinstance(m, dict) and m.get("stage") == "started"), None) or next(
                    (m["name"] for m in milestones if isinstance(m, dict) and m.get("stage") == "planned"), None)
                if default_ms:
                    changes["milestone"] = default_ms
            if member.get("profile") in READ_ONLY and "profile" in changes and changes["profile"] not in READ_ONLY and "writes" not in changes:
                member.pop("writes", None)  # a specialist turned worker or designer writes again unless told otherwise
            waited = set(dependencies(previous))
            member.update(changes)
            merge_after(member, changes, previous.get("after", ""))
            if "reviews" in changes:
                set_reviews(member, changes["reviews"], members)
            elif member.get("role") != "verifier":
                member.pop("reviews", None)
            if member.get("killed"):  # a retired member runs no more turns: nothing is paused
                member.pop("paused", None)
                member.setdefault("retired_at", len(posts))
                standing = readiness({**members, name: previous}, posts).get(name, {}).get("revision")
                if standing and "killed" not in previous:
                    member["stood"] = standing  # the commit that counted when it left: work built on it stays good
            validate_member(name, member, changes, members)
            if {"paths", "apart"} & changes.keys():
                # Not named `repeated`: that is a function this command reads elsewhere, and a local would hide it.
                done_apart = repeats_work(d, state, name, member)
                if done_apart:
                    raise ValueError(done_apart)
            hold_milestones(state)
            if changes.get("id") and member.get("milestone_held") == "1":
                sys.exit(held_refusal(state, name, member))
            if changes.get("id"):  # after validation, which takes any effort= as named: one left empty comes from the size
                started_as(member)
            if changes.get("group") in {"", "-"}:
                member.pop("group", None)
            if "role" in changes or "consult" in changes:
                stranded(name, members)
            if (changes.keys() - {"killed", "why"} and kind_of(member) == "investigator"
                    and family(model_of(member)) == "fable"):
                if not was_fable_inv:
                    sys.exit("an investigator starts on Opus. Fable is the escalation after an Opus investigator fails: "
                             "board.py DIR replace OLD NEW model=fable effort=medium")
                if effort_of(member) != "medium":
                    sys.exit("a Fable investigator runs at medium effort")
            if ("depends" in changes or "milestone" in changes) and crosses_milestones(name, members, "milestone" in changes):
                sys.exit(CROSSED_MILESTONES)
            if "depends" in changes:
                deps = dependencies(member)
                member["depends"] = ",".join(deps)
                # Only the names this command adds, as `replace` checks them: a wait the member already had for one
                # retired since stays, or an after= could never be added to it.
                if any(dep not in members or members[dep].get("role") != "worker"
                       or members[dep].get("killed") or members[dep].get("consult") == "1" for dep in deps if dep not in waited):
                    sys.exit("dependencies must be registered, active non-consultant workers")
                frontier = list(deps)
                seen = set()
                while frontier:
                    dep = frontier.pop()
                    if dep == name:
                        sys.exit("dependency cycle")
                    if dep not in seen:
                        seen.add(dep)
                        frontier.extend(dependencies(members.get(dep, {})))
            ceiling = state.get("limits", {}).get("max_effort")
            if not created and ceiling in EFFORT_LEVELS and not member.get("killed"):
                old, new = effort_of(previous), effort_of(member)
                if (old in EFFORT_LEVELS and new in EFFORT_LEVELS
                        and EFFORT_LEVELS.index(new) > max(EFFORT_LEVELS.index(ceiling), EFFORT_LEVELS.index(old))):
                    sys.exit("effort increase exceeds the run's %s ceiling" % ceiling)
            errors = added_limit_errors(state, before_counts, before_family)
            if errors:
                sys.exit("over the run's limits, nothing was changed: " + "; ".join(errors))
            member_log["widened"] = widens(previous, member, changes)  # once nothing above can refuse it
            if "budget" in changes:  # only now, when nothing above can refuse the change it reports
                pause_over_budget(state, [name])
            if model_of(member).lower() == "inherit" and any(f in state.get("limits", {}) for f in FAMILIES):
                print(f"note: @{name} has model=inherit, which cannot be checked against family limits here", file=sys.stderr)
            if not created and not member.get("killed") and assignment_scope(previous) != assignment_scope(member):
                member["assigned_at"] = len(posts)  # what it reported before is the old assignment's: see `assigned`
            if (not member.get("killed") and assignment_scope(previous) != assignment_scope(member)
                    and latest_reports(posts).get(name, {}).get("kind") in {"ready", "finding"}):
                recipients = [name] + [n for n, entry in team_of(members).items() if n != name and (
                    name in dependencies(entry) or (entry.get("role") == "verifier" and in_play(d, name, members, posts)))]
                what = ("Review your scope and report again." if member.get("role") == "worker" else
                        "You are a %s now: your earlier report is withdrawn, and a %s posts no READY." % (member["role"], member["role"]))
                # It reaches the member ahead of the coordinator's own instruction. Seen live: a member ended its turn
                # on this notice alone, saying it could not act on it yet, and its hand-back woke the coordinator.
                what += (" The coordinator's instruction follows in a later post: read the board again for it before you "
                         "answer or report, and do not end your turn on this notice alone.")
                return post_message(COORDINATOR, f"@{name} Your assignment changed. {what}",
                                    recipients, kind="revise", subject=name, save_roster=True)
            if "killed" in changes and not previous.get("killed"):
                stop_gate(d, state, name, "killed", persist=False)
                # Whoever only came after the retired member, and waits for nobody else, starts now: no READY will say so.
                through = readiness(members, posts)
                freed = [n for n, entry in team_of(members).items()
                         if name in soft(entry) and n not in through and not unmet(entry, members, through)]
                old_members = {**members, name: previous}
                old_ready = readiness(old_members, posts)
                workers = {w for w, e in team_of(members).items() if e.get("role") == "worker" and e.get("consult") != "1" and e.get("milestone_held") != "1"}
                # A member that never started and posted nothing held nothing the verifier has: a verifier addressed
                # since the newest READY already has the work. Seen live: retiring one woke the verifier only to answer
                # that nothing changes, and its hand-back woke the coordinator.
                started = previous.get("id") or any(p["agent"] == name for p in posts)
                newest = max((p["seq"] for p in through.values()), default=0)
                if workers and workers <= through.keys() and any(
                    e.get("role") == "worker" and e.get("consult") != "1" and e.get("milestone_held") != "1" and w not in old_ready
                    for w, e in team_of(old_members).items()
                ):
                    freed.extend(n for n, entry in team_of(members).items() if entry.get("role") == "verifier" and (
                        started or not any(n in p.get("to", ()) for p in posts if p["seq"] >= newest)))
                freed = list(dict.fromkeys(freed))
                if freed:
                    post_message(COORDINATOR, "%s @%s was retired and reports nothing. Go on without it (if you merged its commit, drop that merge from your branch), and name in "
                                        "your report what is missing for that." % (" ".join("@" + n for n in freed), name),
                                 freed, save_roster=True)
                    return run_plan(COORDINATOR)
            save(d, state)
            if changes.get("killed"):
                run_plan(COORDINATOR)  # so may a retirement, of the last worker that was not ready

        elif cmd == "checks":  # the coordinator's rerun; with --owed or --gate=NAME, the waiter's own
            if len(args) == 1 and args[0].startswith(GATE_FLAG):
                target = args[0][len(GATE_FLAG):].lstrip("@").lower()
                if not target or target not in members or target == COORDINATOR:
                    return
                return serve_gate(target)
            if args and args != ["--owed"]:
                sys.exit("checks takes no argument but --owed or --gate=NAME")
            if args:
                return serve_checks()
            if state.get("closed"):
                sys.exit("the run is closed")
            table = table_of(d)
            check = check_of(table)
            now = check.get("state") if check else "not queued for any candidate"
            # A candidate prepared by hand has no check yet, and a red one whose cause the coordinator settled itself
            # (an environment fault reads as code-failure) is the same candidate still. Seen 2026-12-07: both were
            # refused, the coordinator took a second hand-made candidate's checks for running, and the run sat idle.
            # One a verifier already tested by hand is past that: `accept` would then wait for a green it never needed.
            # One prepared with --no-checks has nothing to run: no waiter is started for it, and no check recorded
            # (found in review: a hand-prepared one entered queueing and ended spawn-error with nothing to run).
            unqueued = bool(table) and not table.get("accepted") and "check" not in table and bool(table.get("candidate")) \
                and bool(table.get("checks")) and not table.get("no_checks") \
                and not table.get("attempt") and not table.get("verified_by") and detached_for(table, state)
            if now not in (*RERUNNABLE, "code-failure") and not unqueued:
                sys.exit("nothing to rerun: checks are %s" % now)
            # A candidate a READY has left behind (withdrawn by a NOT PASSED, revised, or reported anew) is one whose
            # checks end `superseded` without running, and nobody is told: said here instead of queued for nothing.
            import verify  # late: verify.py imports this module
            if verify.superseded(verify.Path(os.path.abspath(d)), table):
                sys.exit("nothing to rerun: candidate %s no longer holds the workers' latest reports, so its checks would "
                         "decide nothing. It needs a fresh READY from the worker that was sent back: when the failure was "
                         "the environment's and you put it right, tell that worker so and to report READY again; the plan "
                         "then makes the next candidate and queues its checks" % table.get("candidate"))
            # Nor a candidate whose files are no longer the ones it was prepared from: its checks end `dirty` again,
            # each time they are asked for (found 2026-12-10).
            try:
                verify.check_inputs(verify.Path(os.path.abspath(d)), table)
            except (ValueError, OSError, KeyError) as stale:
                sys.exit(stale_candidate_refusal(table.get("candidate"), stale, planned(d) is not None))
            table["check"] = new_check(table)
            write_table(d, table)
            check_event(d, table.get("candidate"), table["check"])
            if not owe_checks(d, table):  # the check ended spawn-error, which a later `checks` reruns
                sys.exit("checks of %s could not be started: the waiter did not launch, so nothing runs. Run checks "
                         "again to retry" % table.get("candidate"))
            print("checks of %s queued%s" % (table.get("candidate"), "" if unqueued else " again"))

        elif cmd == "dispatch":  # verify.py's, after `prepare --when-ready` recorded the plan
            if args and args != ["--owed"]:
                sys.exit("dispatch takes no argument but --owed")
            if args:
                serve_owed()  # the waiter a refused dispatch started
            else:
                if state.get("closed"):
                    sys.exit("the run is closed")
                before = state.get("owed_dispatch") if isinstance(state.get("owed_dispatch"), dict) else None
                outcome = run_plan(COORDINATOR)
                current = state.get("owed_dispatch")
                # Served by hand (attention asked for it): cleared, unless a newer refusal came meanwhile or it failed.
                if before and outcome in ("done", None) and isinstance(current, dict) and current.get("token") == before.get("token"):
                    state.pop("owed_dispatch")
                    save(d, state)
                if outcome == "failed":
                    # Kept where attention shows it, and the command fails. Seen in an audit: the failure was printed,
                    # the command exited 0, and nothing on the board said a candidate was owed.
                    state["owed_dispatch"] = {"token": uuid.uuid4().hex, "author": COORDINATOR,
                                              "failed": failure["why"] or "the planned candidate could not be prepared"}
                    save(d, state)
                    sys.exit(1)

        elif cmd == "limit":
            raising = "--raise" in args
            # Beside the limits: policy keys, no --raise.
            policy_raw = [(match[1], match[2]) for match in map(POLICY_ARG.fullmatch, args) if match]
            for key, val in policy_raw:
                if key in INIT_ONLY_POLICY:
                    sys.exit("accept= and close= are the user's terms for this run, set at init: they do not change with limit")
            policy = []
            for key, val in policy_raw:
                allowed, _new, _legacy = POLICY[key]
                if key in TOKEN_POLICY:
                    val = token_policy_value("limit", key, val)
                elif allowed is None:
                    try:
                        val = clean_protected(val)
                    except ValueError:
                        sys.exit("limit: %s takes relative paths or globs, separated by commas" % key)
                elif val not in allowed:
                    sys.exit("limit: %s takes %s" % (key, "/".join(allowed)))
                policy.append((key, val))
            if policy:
                cur_pol = policy_of(state)
                eff_handover = next((v for k, v in reversed(policy) if k == "handover"), cur_pol["handover"])
                eff_cap = next((v for k, v in reversed(policy) if k == "context_cap"), cur_pol.get("context_cap") or None)
                if eff_cap and eff_handover != "on":
                    sys.exit("context_cap needs handover=on")
                eff_auto = next((v for k, v in reversed(policy) if k == "auto_handover"), cur_pol["auto_handover"])
                if eff_auto == "on" and eff_handover != "on":
                    sys.exit("auto_handover needs handover=on")
            changes = assignments([arg for arg in args if arg != "--raise" and not POLICY_ARG.fullmatch(arg)], LIMITS)
            if re.fullmatch(r"\+[0-9]{1,15}", changes.get("budget", "")):
                # An increment, applied here under the lock to the budget as saved now: a figure the pane worked out
                # from an older view could lower a budget raised since.
                standing = int(state.get("limits", {}).get("budget") or 0)
                if not standing:
                    sys.exit("budget=%s raises the run's budget, and the run has none: give the figure, budget=<tokens>"
                             % changes["budget"])
                changes["budget"] = str(standing + int(changes["budget"][1:]))
            if any(changes[k] != "" and not re.fullmatch(r"[0-9]{1,15}", changes[k])
                   for k in changes if k in ("max_workers", "max_members", "budget", "member_budget")):
                sys.exit("limits are max_workers=N max_members=N budget=TOKENS member_budget=TOKENS and <model>=<types>, "
                         "for models: " + " ".join(FAMILIES))
            if changes.get("max_effort") not in (None, "", *EFFORT_LEVELS):
                sys.exit("invalid max_effort")
            if changes.get("advisor") not in (None, "", "off", "opus", "fable"):
                sys.exit("advisor takes opus, fable, or off")
            for model in FAMILIES:
                if changes.get(model):  # stored as the list it is: "architect,,architect" and "," are not two more forms
                    changes[model] = ",".join(dict.fromkeys(token for token in changes[model].split(",") if token))
                    if not changes[model]:
                        sys.exit("%s takes agent types (%s), member names, or none" % (model, ", ".join(DEFAULTS)))
                for token in changes.get(model, "").split(","):
                    if token in {"", "none"} or token in DEFAULTS:
                        continue
                    if not NAME.fullmatch(token):
                        sys.exit("%s=%s: list agent types (%s), member names, or none" % (model, changes[model], ", ".join(DEFAULTS)))
                    if token not in members:  # a name registered later is fine; a typo would lock the model for everyone
                        print("note: %s=%s names no agent type and no member yet. Types are: %s" % (model, token, ", ".join(DEFAULTS)))
            # A budget the run has already spent could only stop it at once, members mid-work and a verifier mid-test
            # included. Seen live: a coordinator asked to "limit the tokens" set 1.3M on a run that had used 7.7M.
            _, used = budget_usage(state)
            if changes.get("budget") and not state.get("paused") and 0 < int(changes["budget"]) <= used:
                sys.exit("The run has already used %s tokens, so budget=%s would pause it at once and stop every member "
                         "mid-work. Set a budget above what is used (used plus what the rest may cost), or stop the run "
                         "with pause" % (f"{used:,}", changes["budget"]))
            # Judged here, under the lock, against the budget as it stands now: the hooks judged a cut against the one
            # they read, which the user may have lowered since. A raise, or lifting the budget, says so with --raise,
            # which the hooks allow only with a figure the user wrote.
            standing = int(state.get("limits", {}).get("budget") or 0)
            if "budget" in changes and not raising and standing and (
                    not changes["budget"] or not int(changes["budget"]) or int(changes["budget"]) > standing):
                sys.exit("budget=%s would %s the run's budget of %s: that is the user's figure. Once they have named it, "
                         "run it again with --raise" % (changes["budget"], "lift" if not changes["budget"] or not int(changes["budget"])
                                                        else "raise", f"{standing:,}"))
            limits = state.setdefault("limits", {})
            freed = []
            if "budget" in changes:  # the user's figure, or none: the board allocates no more
                state.pop("auto_budget", None)
                for name, member in members.items():  # nor stops anyone at a share of a budget it no longer sets
                    member.pop("alloc", None)
                    # A pause that share set lifts with it: there is no budget left for `resume NAME` to raise, and a
                    # member left paused for a budget that is gone is a run nothing goes on with (seen in the pr62 sweep).
                    if (name != COORDINATOR and member.get("paused", "").startswith("token budget of ")
                            and not member_budget(state, member)):
                        del member["paused"]
                        freed.append(name)
            for k, v in changes.items():
                if v == "" or (k in ("budget", "member_budget") and not int(v)):  # a budget of zero is no budget
                    limits.pop(k, None)
                else:
                    limits[k] = v
            budget, total = budget_usage(state)
            if budget and total >= budget:
                if not state.get("paused"):  # as `account` does when a turn crosses it
                    state["paused"], state["paused_by"] = spent(budget), "budget"
                    print("paused: %s (%d used). Ask the user for a higher budget; once they name a figure, run limit --raise "
                          "budget=<tokens>, then resume" % (state["paused"], total))
                elif budget_pause(state):
                    state["paused"], state["paused_by"] = spent(budget), "budget"
            if "member_budget" in changes:
                pause_over_budget(state, members)
            if policy:
                updated = {**(state.get("policy") if isinstance(state.get("policy"), dict) else {})}
                for k, v in policy:
                    if v is None:
                        updated.pop(k, None)
                    else:
                        updated[k] = v
                state["policy"] = updated
            if freed:
                print("lifted the token budget pause of %s: the raise removed the share it was based on"
                      % " and ".join("@" + name for name in freed))
            save(d, state)
            print("limits: " + (" ".join("%s=%s" % kv for kv in state["limits"].items()) or "none"))
            if policy:
                print("policy: " + ", ".join("%s=%s" % (k, "off" if v is None else v) for k, v in policy))
            for error in limit_errors(state):
                print("over limit: " + error)

        elif cmd == "plan":
            team = team_of(members)
            print("Team plan: %s" % state["title"])
            print("  %-16s %-13s %-8s %-7s %-18s %s" % ("member", "type", "model", "effort", "waits for", "owns"))
            for name, member in team.items():
                print("  %-16s %-13s %-8s %-7s %-18s %s" % ("@" + name, kind_of(member), family(model_of(member)), effort_of(member),
                                                           ",".join(dependencies(member)) or "-", member.get("owns") or member.get("paths") or "-"))
            models = Counter(family(model_of(member)) for member in team.values())
            print("  %d members: %s" % (len(team), ", ".join("%d %s" % (count, model) for model, count in models.most_common())))
            if state.get("limits"):
                print("  limits: " + " ".join("%s=%s" % kv for kv in state["limits"].items()))
            for error in limit_errors(state):
                print("  over limit: " + error)
            if state.get("auto_budget") and team:
                _, coordinator, reserve = allocation(state)
                frozen = state["auto_budget"] != True or any(m.get("id") for m in team.values())
                # Once fixed, the coordinator's share and the reserve are whatever the members' shares leave of it.
                print("  budget: %s tokens, allocated from this team%s: %s%s" % (
                    f"{budget:,}", " and fixed since the first member started" if frozen else "",
                    ", ".join("@%s %s" % (n, f"{team[n].get('alloc', 0):,}") for n in team if "alloc" in team[n]),
                    "" if frozen else ", coordinator %s, reserve %s" % (f"{coordinator:,}", f"{reserve:,}")))
                if not frozen:
                    print("  note: a piece is sized m unless told: member <name> size=s for one file or question, size=l for a "
                          "piece across sub-systems. Only the user changes the total: limit --raise budget=<tokens>")
            if budget and team:
                # The budget stands, whoever set it, so the plan is what has to fit it: said before anyone starts, not
                # at the pause. An allocated one is short too when the team is estimated past what the board allocates.
                shares, coordinator, reserve = allocation(state)
                estimate = sum(shares.values()) + coordinator + reserve
                if estimate > budget:
                    costly = sorted(shares, key=shares.get, reverse=True)[:3]
                    print("  over budget: this team is estimated at %s tokens, the budget is %s. Before anyone starts, merge or "
                          "drop pieces, shrink one with size=s, lower an effort, or ask the user about the budget. Costliest: %s"
                          % (f"{estimate:,}", f"{budget:,}", ", ".join("@%s %s" % (n, f"{shares[n]:,}") for n in costly)))
            if not budget:
                print("  note: no token budget is set. `limit budget=<tokens>` pauses the run when it is spent")
            if len(team) > 1:
                print("  note: a post to @all wakes all %d members for a turn each. Mention a name or a group when fewer need it" % len(team))
            for ms in (state.get("milestones") if isinstance(state.get("milestones"), list) else ()):
                if not isinstance(ms, dict):
                    continue
                ms_b = ms.get("budget")
                if ms.get("stage") == "accepted":
                    ms_u = ms.get("spent", 0)
                elif ms.get("stage") == "started":
                    ms_u = total - (ms.get("spent_at_start") or 0)
                else:
                    ms_u = 0
                b_txt = (" budget %d, used %d" % (ms_b, ms_u)) if ms_b else ""
                a_txt = (" accept %s" % ms["accept"]) if ms.get("accept") else ""
                print("  milestone %s %s%s%s" % (ms["name"], ms["stage"], b_txt, a_txt))

        elif cmd == "milestone":
            if args[0] == "--next":
                ctx_val = next_milestone_context(state, args[1:])
                boundary = state.get("milestone_boundary")
                if not isinstance(boundary, dict) or not boundary.get("next"):
                    sys.exit("no milestone boundary is pending")
                nxt_name = boundary["next"]
                milestones = state.get("milestones") if isinstance(state.get("milestones"), list) else []
                nxt = next((m for m in milestones if isinstance(m, dict) and m.get("name") == nxt_name), None)
                if nxt is None:
                    sys.exit("next milestone %s not found" % nxt_name)
                nxt["stage"] = "started"
                nxt["base"] = boundary.get("landed") or state.get("start")
                nxt["spent_at_start"] = total
                nxt["started_seq"] = len(posts)
                rec_rel = boundary.get("record")
                state.pop("milestone_boundary", None)
                if state.get("paused_by") == "milestone-boundary":
                    state.pop("paused", None)
                    state.pop("paused_by", None)
                seq_next = len(posts) + 1
                event(d, "milestone", name=nxt_name, stage="started", context=ctx_val,
                      base=nxt["base"], budget=nxt.get("budget"), seq=seq_next)
                # The transition is saved with its start post below, as land_milestone does: a stop between the two
                # left the next milestone started, no boundary to retry from and no post.
                unstarted = [n for n, m in members.items()
                             if n != COORDINATOR and not m.get("killed") and m.get("milestone") == nxt_name and not m.get("id")]
                m_list_str = " ".join("@" + n for n in unstarted) or "none"
                rec_part = (" Handover record: %s." % rec_rel) if rec_rel else ""
                post = {
                    "seq": seq_next,
                    "agent": COORDINATOR,
                    "text": "MILESTONE %s started (%s). Start its members: %s.%s" % (
                        nxt_name, nxt.get("scope", ""), m_list_str, rec_part),
                    "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "to": [COORDINATOR],
                    "ask": False,
                    "milestone": {"name": nxt_name, "stage": "started", "record": rec_rel},
                }
                state["pending_post"] = post
                save(d, state)
                append_post(d, post)
                del state["pending_post"]
                save(d, state)
                print("milestone %s started: %s have no agent yet" % (nxt_name, m_list_str))
            else:
                if not state.get("start"):
                    sys.exit("milestones need a Git project with a commit: each boundary is a commit")
                ms_name = args[0]
                if not NAME.fullmatch(ms_name):
                    sys.exit("invalid milestone name: %s" % ms_name)
                raising = "--raise" in args[1:]
                given = assignments([a for a in args[1:] if a != "--raise"], {"scope", "budget", "accept"})
                milestones = state.setdefault("milestones", [])
                existing = next((m for m in milestones if isinstance(m, dict) and m.get("name") == ms_name), None)
                if existing is not None and existing.get("stage") == "accepted":
                    sys.exit("milestone %s was accepted; its record no longer changes" % ms_name)
                if existing is None and not (given.get("scope") or "").strip():
                    sys.exit("scope= is required when creating a milestone")
                if "scope" in given:
                    sc = plain(given["scope"], "scope", 500)
                    if not sc or "\n" in sc:
                        sys.exit("scope= must be a nonempty single line of at most 500 characters")
                else:
                    sc = existing["scope"]
                if "budget" in given:
                    b_raw = given["budget"]
                    if b_raw in ("", "0"):
                        new_budget = None
                    elif re.fullmatch(r"\d{1,15}", b_raw, re.ASCII):
                        new_budget = int(b_raw)
                    else:
                        sys.exit("budget= takes a non-negative integer token count (0 or empty clears it)")
                else:
                    new_budget = existing.get("budget") if existing else None
                if "accept" in given:
                    a_raw = given["accept"]
                    if a_raw == "":
                        new_accept = None
                    elif a_raw in ACCEPT_ORDER:
                        pol_accept = policy_of(state)["accept"]
                        if ACCEPT_ORDER[a_raw] > ACCEPT_ORDER.get(pol_accept, 1):
                            sys.exit("a milestone's accept= may ask for more approval than the run's policy (%s), never less" % pol_accept)
                        new_accept = a_raw
                    else:
                        sys.exit("accept= takes user, coordinator, preapproved, or empty")
                else:
                    new_accept = existing.get("accept") if existing else None
                if existing is not None and existing.get("stage") == "started":
                    cur_b = existing.get("budget")
                    used_ms = total - (existing.get("spent_at_start") or 0)
                    if not raising and cur_b is not None and (new_budget is None or new_budget > cur_b):
                        sys.exit("raising milestone %s's budget requires --raise (only with the user's figure)" % ms_name)
                    if new_budget is not None and 0 < new_budget <= used_ms:
                        sys.exit("milestone %s has used %d tokens, so budget=%d would pause it at once" % (ms_name, used_ms, new_budget))
                if existing is None:
                    # Started at once when none runs or waits: also after the last one landed, or it would stay planned.
                    is_first = not state.get("milestone_boundary") and not any(
                        isinstance(m, dict) and m.get("stage") in ("started", "planned") for m in milestones)
                    entry = {"name": ms_name, "scope": sc, "stage": "started" if is_first else "planned"}
                    if new_budget is not None:
                        entry["budget"] = new_budget
                    if new_accept is not None:
                        entry["accept"] = new_accept
                    if is_first:
                        entry["base"] = state["start"]
                        entry["spent_at_start"] = total
                        entry["started_seq"] = len(posts)
                        for m_n, m_e in members.items():
                            if m_n != COORDINATOR and not m_e.get("killed") and m_e.get("role", "worker") != "verifier" and not m_e.get("milestone"):
                                m_e["milestone"] = ms_name
                        event(d, "milestone", name=ms_name, stage="started", context=None,
                              base=entry["base"], budget=new_budget, seq=None)
                    milestones.append(entry)
                else:
                    existing["scope"] = sc
                    if new_budget is None:
                        existing.pop("budget", None)
                    else:
                        existing["budget"] = new_budget
                    if new_accept is None:
                        existing.pop("accept", None)
                    else:
                        existing["accept"] = new_accept
                save(d, state)
                if budget:
                    total_ms_b = sum(m.get("budget") or 0 for m in milestones if isinstance(m, dict))
                    if total_ms_b > budget:
                        print("note: sum of milestone budgets (%d) exceeds run budget (%d)" % (total_ms_b, budget))
                for ms in milestones:
                    ms_b = ms.get("budget")
                    if ms.get("stage") == "accepted":
                        ms_u = ms.get("spent", 0)
                    elif ms.get("stage") == "started":
                        ms_u = total - (ms.get("spent_at_start") or 0)
                    else:
                        ms_u = 0
                    b_txt = (" budget %d, used %d" % (ms_b, ms_u)) if ms_b else ""
                    a_txt = (" accept %s" % ms["accept"]) if ms.get("accept") else ""
                    print("milestone %s %s%s%s" % (ms["name"], ms["stage"], b_txt, a_txt))

        elif cmd == "attention":
            if args and args != ["--json"]:
                sys.exit("attention accepts only --json")
            report = attention(state, posts, d)
            if "--json" in args:  # the pane's: it also draws the routes
                print(json.dumps({**report, **journal_view(posts)}))
            else:
                print(attention_text(report))

        elif cmd == "retry":
            name = known(args[0])
            if name == COORDINATOR or members[name].get("killed"):
                sys.exit("only active team members can be retried")
            for key in ("wake_claim", "told", "last_nudged_seq"):
                members[name].pop(key, None)
            save(d, state)
            print("delivery to @%s will be tried again" % name)

        elif cmd == "handover":
            if policy_of(state)["handover"] != "on":
                sys.exit("handover records are off for this run: limit handover=on")
            target = known(args[0])
            if target == COORDINATOR:
                sys.exit("handover takes a member name, not coordinator")
            fcntl.flock(lock, fcntl.LOCK_UN)
            raw_in = sys.stdin.read().strip()
            state, posts = relocked()
            members = state["members"]
            if state.get("closed"):
                sys.exit("the run is closed")
            if target not in members:
                sys.exit("unknown member @%s" % target)
            if policy_of(state)["handover"] != "on":
                sys.exit("handover records are off for this run: limit handover=on")
            if raw_in:
                try:
                    payload = json.loads(raw_in)
                except ValueError:
                    sys.exit(HANDOVER_USAGE)
                if not isinstance(payload, dict) or set(payload) - {"dead_ends"}:
                    sys.exit(HANDOVER_USAGE)
                if "dead_ends" in payload:
                    raw_de = payload["dead_ends"]
                    if not isinstance(raw_de, list) or not all(isinstance(entry, str) for entry in raw_de):
                        sys.exit(HANDOVER_USAGE)
                    cleaned = [entry.strip() for entry in raw_de if entry.strip()]
                    if len(cleaned) > 3:
                        sys.exit("at most three dead ends; nothing was written")
                    members[target]["dead_ends"] = [
                        (entry[:279] + "…") if len(entry) > 280 else entry for entry in cleaned
                    ]
            meta = {}
            try:
                write_handover(d, state, posts, target, "request", out=meta)
            except OSError as err:
                save(d, state)
                sys.exit("could not write the handover record: %s" % err)
            save(d, state)
            print(meta["path"])

        elif cmd == "replace":
            replace_member(known(args[0]), args[1].lstrip("@").lower(), args[2:])

        elif cmd == "grant":
            name = known(args[0])
            member = members[name]
            if member.get("killed") or not writes(member):
                sys.exit("@%s is not an active writer" % name)
            replies, rest = replies_in(args[1:], posts)
            given = assignments(rest, {"paths"})
            if not given.get("paths", "").strip():
                sys.exit("grant takes NAME paths=P[,P]")
            if not claims(member):
                sys.exit("@%s claims no paths=, so it already has every unclaimed file: nothing to grant" % name)
            probe = {"role": member.get("role"), "paths": ""}
            try:
                validate_member(name, probe, {"paths": given["paths"]}, members)
            except ValueError as error:
                sys.exit(str(error))
            requested = claims(probe)
            if not requested:
                sys.exit("grant takes NAME paths=P[,P]")
            existing = claims(member)
            added = [p for p in requested if not any(path_covers(c, p) for c in existing)]
            if not added:
                sys.exit("@%s's paths= already cover %s: nothing to grant" % (name, ", ".join(requested)))
            probe["paths"] = ",".join(dict.fromkeys([*existing, *added]))
            clash = claimed_twice(name, probe, members)
            if clash:
                sys.exit("@%s and @%s both claim %s. Only one writer may claim a path; give it to one of them"
                         % (name, clash[0], clash[1]))
            member["paths"] = probe["paths"]
            validate_member(name, member, {"paths": member["paths"]}, members)
            post_message(COORDINATOR, "@%s granted paths=%s; your paths= are now %s"
                         % (name, ",".join(added), member["paths"]), [name],
                         save_roster=True, kind="grant", **({"re": replies} if replies else {}))
            event(d, "grant", member=name, paths=added, by=COORDINATOR, re=replies or None)
            print("granted @%s paths=%s" % (name, ",".join(added)))

        elif cmd == "approve":
            what = args[0]
            if what not in ("accept", "close"):
                sys.exit("approve takes accept or close")
            if what == "accept":
                eff_accept = accept_policy(state)
                if eff_accept != "user":
                    sys.exit("accept is not the user's under this run's policy (accept=%s): nothing to approve" % eff_accept)
                cand = ready_to_accept(d, posts, members)
                if cand is None:
                    sys.exit("no candidate is ready to accept")
                if len(args) > 1 and args[1] != cand:  # the user approved the candidate shown, not one that replaced it
                    sys.exit("candidate %s is ready to accept, not %s: review %s, then approve again" % (cand, args[1], cand))
                state.setdefault("approved", {})["accept"] = cand
                save(d, state)
                event(d, "transition", what="approved", key="accept", candidate=cand)
                print("approved accept %s" % cand)
                last = posts[-1]["seq"] if posts else 0
                land(cand, by="user")
                # Told by the table, not by land's answer: a policy close refused after the landing answers False too.
                landed = table_of(d) or {}
                if landed.get("candidate") == cand and landed.get("accepted") is True:
                    if landed.get("mode") == "shared":
                        print("accepted %s in the shared checkout: the coordinator's commit lands it" % cand)
                    else:
                        print("landed %s: commit %s" % (cand, (landed.get("commit") or "")[:12]))
                else:
                    why = next((p["approval"].get("why") for p in posts if p["seq"] > last
                                and isinstance(p.get("approval"), dict) and p["approval"].get("what") == "accept"), None)
                    if why is None:
                        sys.exit("approved accept %s, but it did not land: the run was closed meanwhile" % cand)
                    sys.exit("approved accept %s, but it did not land: %s. The approval stays recorded and the coordinator "
                             "was told why: it accepts %s once that is resolved, or brings you a new candidate to approve"
                             % (cand, why.rstrip("."), cand))
            else:
                if len(args) > 1:
                    sys.exit("approve close takes no candidate")
                pol = policy_of(state)
                if pol["close"] != "user":
                    sys.exit("close is not the user's under this run's policy (close=%s): nothing to approve" % pol["close"])
                state.setdefault("approved", {})["close"] = True
                save(d, state)
                event(d, "transition", what="approved", key="close")
                print("approved close")
                close_run(by="user")

        elif cmd in {"post", "verdict"}:
            question = {}
            needs = []
            if cmd == "post":  # the flags go anywhere among the arguments
                ask, replies, args = question_flags(cmd, args, posts)
                handback = "--handback" in args  # a member's closing report, posted by it or by the hooks for it
                brief_flags = [arg[len(BRIEF_FLAG):] for arg in args if arg.startswith(BRIEF_FLAG)]
                needs_flags = [arg[len(NEEDS_FLAG):] for arg in args if arg.startswith(NEEDS_FLAG)]
                if "--brief" in args:  # with no `=`, its member would be read as the text
                    sys.exit("--brief takes the member as --brief=NAME. Nothing was posted")
                if "--needs" in args:
                    sys.exit("--needs takes paths as --needs=P[,P]. Nothing was posted")
                if needs_flags:
                    if not ask:
                        sys.exit("--needs requires --ask. Nothing was posted")
                    for raw_needs in needs_flags:
                        if any(c in raw_needs for c in ("\n", "\r", "\0", "\\")):
                            sys.exit("--needs cannot contain control characters or backslashes. Nothing was posted")
                        for item in raw_needs.split(","):
                            tok = item.strip()
                            if tok and tok not in needs:
                                needs.append(tok)
                    if not needs:
                        sys.exit("--needs requires at least one path. Nothing was posted")
                args = [arg for arg in args if arg != "--handback" and not arg.startswith(BRIEF_FLAG) and not arg.startswith(NEEDS_FLAG)]
                question = {"ask": ask, **({"re": replies} if replies else {}), **({"handback": True} if handback else {}),
                            **({"needs": needs} if needs else {})}
                if not args:
                    sys.exit("post takes the sender's name")
            else:  # a verdict answers posts it names, and never asks: `ask` stays False
                if any(arg.startswith("--needs") for arg in args):
                    sys.exit("--needs is only for post. Nothing was posted")
                replies, args = replies_in(args, posts)
                question = {"re": replies} if replies else {}
                if len(args) != 1:
                    sys.exit("verdict takes the verifier's name, and --re=N[,N] for the posts it answers; it asks nothing, "
                             "and the verdict itself is a JSON object on stdin. Nothing was posted")
            sender = known(args[0])
            if members[sender].get("killed"):
                sys.exit(f"@{sender} has been retired")
            if needs and (sender == COORDINATOR or not writes(members[sender])):
                sys.exit("--needs is only for active writers. Nothing was posted")
            if cmd == "verdict" and members[sender].get("role") != "verifier":
                sys.exit("only a verifier gives a verdict")
            text = " ".join(args[1:]).strip()
            if not text:
                sender_id = members[sender].get("id")
                fcntl.flock(lock, fcntl.LOCK_UN)
                text = sys.stdin.read().strip()
                if not text:
                    sys.exit("a verdict is a JSON object on stdin" if cmd == "verdict" else "empty post")
                state, posts = relocked()
                members = state["members"]
                if state.get("closed"):
                    sys.exit("the run is closed")
                if sender not in members or members[sender].get("killed"):
                    sys.exit(f"@{sender} has been retired")
                if sender != COORDINATOR and members[sender].get("id") != sender_id:
                    sys.exit(f"@{sender}'s agent changed while reading stdin. Nothing was posted")
            if cmd == "post" and brief_flags:
                question["brief"] = brief_target(sender, brief_flags, members)
            # The command as typed, before a verdict's defects are numbered: the same one typed again after it was cut
            # short is the post a load has since recovered, and adds no second one.
            submitted = hashlib.sha256(json.dumps([sender, text]).encode()).hexdigest()
            given = None
            if cmd == "verdict":
                try:
                    given = verdict_fields(text)
                except ValueError as error:
                    sys.exit("%s. Nothing was posted" % error)
                if members[sender].get("role") != "verifier":
                    sys.exit("only a verifier gives a verdict")
                for name in given["rejects"]:  # named by the verifier, so an investigator's work is rejectable too
                    entry = members.get(name)
                    if not entry or entry.get("role") != "worker" or entry.get("consult") == "1":
                        sys.exit("@%s is no worker whose work a verdict rejects. Nothing was posted" % name)
            # Kept until its sender types again, however many posts others add meanwhile: by its saved number, not by
            # being the newest. Typed again it is acknowledged, once; anything else from that sender ends the wait.
            recovered = state.get("recovered_post")
            at = recovered.get("seq") if isinstance(recovered, dict) else None
            if type(at) is int and 1 <= at <= len(posts) and posts[at - 1]["agent"] == sender:
                del state["recovered_post"]
                # Saved here, not only on the path below: a plain post never saves the roster, and a record left in it
                # outlives the post that ended the wait. Typed again later, the same words are then taken for the
                # recovered post and print its number while nothing is posted.
                save(d, state)
                if recovered.get("from") == submitted:
                    print("posted #%d -> %s" % (at, " ".join("@" + t for t in posts[at - 1]["to"]) or "nobody"))
                    return
            # A report typed as a post records no readiness: verification would wait for it forever.
            if given:
                word = OUTCOMES[given["outcome"]]
            else:
                protocol = REPORT_WORD.match(text)
                word = protocol[1] if protocol else ""
            if not given and members[sender].get("role") == "verifier" and word in OUTCOMES.values():
                sys.exit("%s is a verdict, and a verdict is the verdict action: outcome pass, fail or blocked, with its "
                         "candidate, the workers it rejects, its findings and its rulings. Nothing was posted" % word)
            if not given and members[sender].get("role") == "verifier" and rulings_in(text):
                sys.exit("a ruling on a finding is a verdict's rulings field, such as {\"F1\": \"resolved\"}: in a post it "
                         "closes nothing. Nothing was posted")
            if sender != COORDINATOR and (word in {"READY", "REVISE"} or (word == "FINDING" and kind_of(members[sender]) == "investigator")):
                if members[sender].get("role") != "worker":
                    sys.exit("%s is a worker's report and records nothing from a verifier, whose verdict is VERIFIED, "
                             "NOT PASSED or NOT VERIFIED. Start the post with another word" % word)
                how = "ready %s (report on stdin)" % sender if word in {"READY", "FINDING"} else "revise %s <reason>" % sender
                sys.exit("this is a plain post, so it records no readiness. Use: board.py DIR %s" % how)
            # A pass counts only for the candidate verify.py tested and recorded as this verifier's pass.
            if word == "VERIFIED" and not given:
                sys.exit("only a verifier's verdict action can pass a candidate")
            passed = word == "VERIFIED" and verified_pass(d, sender, given["candidate"])
            if word == "VERIFIED" and not passed:
                sys.exit("a pass names the candidate `verify.py test` passed for you. Wait for the candidate; report anything "
                         "else as blocked or as a note. A pass a later fail or blocked verdict withdrew is restored only by "
                         "running the test again, or, for detached checks, by posting the pass again.")
            if given:
                text = verdict_text(given, given["candidate"], passed and (passed.get("commit") or passed.get("digest")) or "")
            recipients = [name for name in targets(text, members, sender=sender) if name != sender]
            briefs = [n for n in question.get("brief", "").split(",") if n]  # a verdict's has neither `ask` nor `brief`
            # A brief reaches the members it is for, and only them: a member its prose names has nothing briefed to it
            # and was woken for it (seen in #24 and #25: @fix-swift twice, 54k tokens, named only in the text).
            recipients = briefs or recipients
            # A post aimed at a member the board retired reaches the one in its place: the piece's findings and its
            # review went with it, so "@v rule on F1" means the verifier that holds F1 now.
            for name in targets(text, members, include_killed=True, sender=sender):
                handed = successor(name, members)
                if (members[name].get("killed") and handed != name and not members[handed].get("killed")
                        and handed not in recipients):
                    recipients.append(handed)
            if sender == COORDINATOR and not given and not recipients:
                # Seen 2026-12-10: after the last milestone landed its team was retired, and the follow-up posted to it
                # went to nobody with exit 0. By the mentions the post is addressed with, as `targets` reads them.
                gone = sorted(n for n in targets(text, members, include_killed=True, sender=sender)
                              if n != sender and members[n].get("killed"))
                if gone:
                    sys.exit("%s retired (%s), so this post would reach nobody. For more work on that piece %s, then "
                             "post to it; to only note something, write the name without @. Nothing was posted"
                             % (" and ".join("@" + n for n in gone) + (" is" if len(gone) == 1 else " are"),
                                "; ".join(sorted({members[n].get("why") or "removed" for n in gone})),
                                put_in_place(gone, state)))
            if briefs and (order := shell_order(text)):
                # Refused, the brief is corrected in the same step. Seen live: three investigators told to read
                # `git diff` rebuilt it by comparing two copies of a 5,000-line file.
                # The members the brief is for: one the text only refers to runs nothing.
                without = [name for name in briefs if kind_of(members[name]) in READ_ONLY]
                if without:
                    sys.exit("%s no shell (%s read and search only), so the brief cannot have %s run `%s`. Run it yourself, "
                             "writing its output outside the project (under $TMPDIR), and name the file it is in; or give that "
                             "step to a member with a shell. Nothing was posted"
                             % (" and ".join("@" + name for name in without) + (" has" if len(without) == 1 else " have"),
                                ", ".join(sorted({kind_of(members[name]) + "s" for name in without})),
                                "it" if len(without) == 1 else "them", next(part for part in order.groups() if part).strip()))
            stuck, verdict = "", {}
            if given:  # read by the board from these fields alone; the text is written from them
                verdict = {"outcome": given["outcome"], "rulings": {name: ruling for name, (ruling, _) in given["ruled"].items()}}
                if passed:
                    verdict.update(candidate=passed["candidate"], digest=passed.get("commit") or passed.get("digest"))
                    if passed.get("mode"):  # how it lands, read by the wake rules: an isolated acceptance needs no turn
                        verdict["mode"] = passed["mode"]
            if passed and passed.get("partial"):  # a pass of some workers' pieces, never the run's
                verdict.update(partial=True, members=passed.get("members", []))
            if word == "NOT PASSED" and given:
                verdict["rejects"] = list(given["rejects"])
            answer = why = current = None
            should_void = False
            if word in {"NOT PASSED", "NOT VERIFIED"} and given:
                answer, held, why, current, sure = answered(d, sender, given["candidate"], members, posts)
                if answer:  # the candidate a verdict answers, so `resume` knows whose review is finished
                    verdict["candidate"] = answer
                if answer and current is None:
                    if "rejects" in verdict:  # about a candidate the accepted one replaced: it rejects no standing report
                        verdict["rejects"] = []
                elif answer == current:
                    should_void = True
                elif held is not None and "rejects" in verdict:
                    # A verdict on a candidate since replaced withdraws the reports it held that still stand. A worker's
                    # newer report it withdraws only when the verifier has read it and nothing ties the verdict to the
                    # old candidate but the request it read last: a piece's NOT PASSED answers the READY reviewed.
                    latest, seen = latest_reports(posts), members[sender].get("last_read_seq", 0)

                    def answers(name):
                        standing = latest.get(name, {}).get("seq")
                        was = held[name][0] if isinstance(held.get(name), list) and held[name] else None
                        return standing is not None and (standing == was or (not sure and standing <= seen))

                    verdict["rejects"] = [name for name in verdict["rejects"] if answers(name)]
            spared = []
            if verdict.get("rejects"):
                # A worker the verdict only mentions, its own report standing, has nothing to act on: it reads the
                # post at its next wake. Seen live: "@core: both fixes pass" in a NOT PASSED for another worker woke
                # @core at 130k tokens to answer that no change was asked of it.
                # As the verdict leaves it: a worker that depends on a rejected one is no longer ready, and hears.
                standing = readiness(members, [*posts, {"seq": len(posts) + 1, "agent": sender, "text": text, "to": recipients, **verdict}])
                spared = [name for name in recipients if name not in verdict["rejects"] and name in standing
                          and members[name].get("role") == "worker" and members[name].get("consult") != "1"]
                recipients = [name for name in recipients if name not in spared]
            # The verifier's verdict on the candidate it was testing: a later verdict naming none no longer answers it.
            done = members[sender].get("tested") if members[sender].get("role") == "verifier" else None
            done = bool(done) and done in (answer, passed and passed.get("candidate"))
            if done:
                del members[sender]["tested"]
            new = []
            if given:
                standing = ledger(state, posts)
                unknown = sorted(set(given["ruled"]) - set(standing), key=lambda name: int(name[1:]))
                if unknown:
                    sys.exit("%s is no finding of this run since the last accepted candidate. Nothing was posted" % unknown[0])
            if given and word == "NOT PASSED" and verdict.get("rejects"):
                # Each new defect gets its id here: the worker answers by id, and the next verdict rules by id. Ids come
                # from the board alone; one raised again must be an id of a worker this verdict rejects.
                number = 1 + max((int(name[1:]) for entry in posts for name in entry.get("findings", [])), default=0)
                owners = {successor(name, members) for name in verdict["rejects"]}
                for entry in given["raised"]:
                    if "id" not in entry:
                        entry["id"] = "F%d" % (number + len(new))
                        new.append(entry["id"])
                    elif not owners & set(standing.get(entry["id"], {}).get("owners", ())):
                        sys.exit("%s is no finding of %s: give a new defect no id, and the board numbers it. Nothing was "
                                 "posted" % (entry["id"], ", ".join("@" + name for name in sorted(owners))))
                    elif standing[entry["id"]].get("cause"):  # carried over, it keeps its cause; one given is only checked
                        entry["cause"] = standing[entry["id"]]["cause"]
                if new:
                    verdict["findings"] = new
            if given:
                verdict["raised"] = given["raised"]
                text = verdict_text(given, answer or given["candidate"],
                                    passed and (passed.get("commit") or passed.get("digest")) or "")
            if word == "NOT PASSED" and verdict.get("rejects"):
                # What a fix did not settle, kept on the post: the ledger forgets it at the next accepted candidate.
                seq = len(posts) + 1
                was = ledger(state, posts)
                now = ledger(state, posts + [{"seq": seq, "agent": sender, "text": text, "to": recipients, **verdict}])
                survived = [[name, owner] for name, finding in was.items() if finding["open"]
                            for owner, (kind, _, at) in finding["answers"].items()
                            if kind == "fixed" and at > finding["judged"].get(owner, 0)
                            and now.get(name, {}).get("open") and now[name]["judged"].get(owner) == seq]
                if survived:
                    verdict["survived"] = survived
            if word == "NOT PASSED" and members[sender].get("role") == "verifier" and not state.get("paused"):
                # Paused by the verdict itself, so a resumed run is stopped again only by a further one. Counted as the
                # board will count it once posted: a second verdict on one candidate is no new failure.
                seq = len(posts) + 1
                after = posts + [{"seq": seq, "agent": sender, "text": text, "to": recipients, **verdict}]
                failed = repeated(state, after)
                stuck = next((FAILED_IN_A_ROW % (name, len(seqs)) for name, seqs in failed.items()
                              if seqs[-1] == seq and len(seqs) >= REWORK_PAUSE), "")
                # A worker that disputed a finding and a verifier that keeps it open will not settle it between them:
                # another round of rework only repeats the two positions.
                kept = [finding for finding in disputes(ledger(state, after)) if seq in finding["judged"].values()]
                if kept and not stuck:
                    stuck = "@%s disputes %s and @%s keeps it open" % (
                        ", @".join(sorted({owner for finding in kept for owner in disputers(finding)})),
                        ", ".join(finding["id"] for finding in kept), sender)
                if stuck:
                    state["paused"], state["paused_by"] = stuck, "verdict"
                    verdict["paused_run"] = stuck  # on the post too: `resume` and `close` clear the state's
            if passed and (table_of(d) or {}).get("verified_by") != sender:
                write_table(d, passed)  # a pass of green detached checks, recorded once nothing above refused it
            grant_added = []
            grant_refused = None
            if needs:
                if COORDINATOR not in recipients:
                    recipients.append(COORDINATOR)
                pol = policy_of(state)
                if pol["auto_grant"] == "on":
                    project_dir = os.path.dirname(os.path.dirname(os.path.abspath(d)))
                    own_claims = claims(members[sender])
                    if len(needs) > 5:
                        grant_refused = (needs[0], "too-many")
                    elif not own_claims:
                        grant_refused = (needs[0], "not-writer")
                    else:
                        cleaned_needs = []
                        for raw_p in needs:
                            if raw_p.startswith("/") or ".." in raw_p.split("/"):
                                grant_refused = (raw_p, "broad")
                                break
                            segs = [s for s in raw_p.split("/") if s not in ("", ".")]
                            if not segs:
                                grant_refused = (raw_p, "broad")
                                break
                            if any(c in raw_p for c in "*?["):
                                grant_refused = (raw_p, "pattern")
                                break
                            cleaned_p = "/".join(segs)
                            if is_protected(cleaned_p, pol):
                                grant_refused = (raw_p, "protected")
                                break
                            full_p = os.path.join(project_dir, cleaned_p)
                            if os.path.islink(full_p) and not os.path.isfile(full_p):
                                grant_refused = (raw_p, "not-a-file")
                                break
                            if not os.path.isfile(full_p):
                                grant_refused = (raw_p, "not-a-file")
                                break
                            other_claim = any(
                                n not in (sender, COORDINATOR) and writes(e)
                                and any(path_covers(c, cleaned_p) or path_covers(cleaned_p, c) for c in claims(e))
                                for n, e in members.items())
                            if other_claim:
                                grant_refused = (raw_p, "claimed")
                                break
                            if any(path_covers(c, cleaned_p) for c in own_claims):
                                grant_refused = (raw_p, "covered")
                                break
                            cleaned_needs.append(cleaned_p)
                        if grant_refused is None:
                            grant_added = list(dict.fromkeys(cleaned_needs))
                            members[sender]["paths"] = ",".join(dict.fromkeys([*own_claims, *grant_added]))
                            question["granted"] = True
            # A verdict that spends its verifier says so on the post, before it is written: the wake rules read these
            # fields, and one of them (a ceiling verdict whose successor the board registered) wakes nobody.
            capped = given is not None and word == "NOT VERIFIED" and bool(members[sender].get("ceiling"))
            after_verdict = (verdict.get("candidate") or (table_of(d) or {}).get("candidate")) if given else None
            spends_verifier = False
            if given and word in {"NOT PASSED", "NOT VERIFIED"} and not stuck and not state.get("closed"):
                # One ceiling succession a candidate: the first cap hands the candidate to a fresh verifier, and a
                # second leaves the decision to the coordinator rather than spawning forever. A successor that would
                # inherit an accepted milestone could never start, so that verdict wakes the coordinator instead.
                spends_verifier = (not (capped and after_verdict and after_verdict in capped_successions(state))
                                   and not keeps_accepted_milestone(members[sender], state))
            if capped:
                verdict["reason"] = "ceiling"
                verdict["succession"] = spends_verifier
            # An asking post changes who is held: a verifier with a question open to it is woken for it. So does a
            # coordinator's post to a successor whose candidate is still the one its predecessor rejected: `hold_checks`
            # derives the release, and a roster nobody wrote leaves the hooks holding it.
            releases = sender == COORDINATOR and any(members.get(name, {}).get("after_candidate") is not None
                                                     for name in recipients)
            post = post_message(sender, text, recipients,
                                save_roster=bool(stuck) or done or should_void or bool(grant_added) or releases
                                or bool(question.get("ask")),
                                void_rejects=verdict.get("rejects", ()) if should_void else None, **verdict, **question)
            posts.append(post)  # on disk already: the plan below reads gates and readiness from posts
            if given and word in {"NOT PASSED", "NOT VERIFIED"} and not stuck and not state.get("closed"):
                replace_verifier(sender, after_verdict, word, capped)
            if grant_added:
                post_message(COORDINATOR, "@%s granted paths=%s; your paths= are now %s"
                             % (sender, ",".join(grant_added), members[sender]["paths"]),
                             [sender], told=False, kind="grant", re=[post["seq"]])
                event(d, "grant", member=sender, paths=grant_added, by="engine", re=[post["seq"]])
            elif grant_refused is not None:
                event(d, "transition", what="grant-refused", member=sender, path=grant_refused[0],
                      why=grant_refused[1], seq=post["seq"])
            if passed:
                eff_accept = accept_policy(state)
                event(d, "transition", what="ready-to-accept", candidate=passed["candidate"],
                      verifier=sender, accept=eff_accept)
                if eff_accept == "preapproved" and not passed.get("partial"):
                    land(passed["candidate"], by="engine")
            # An answer that cites nothing closes nothing: said now, it is corrected in the same step.
            still = [(seq, asker) for seq, asker, asked in unanswered(members, posts)
                     if not word and asked == sender and asker in post["to"]]
            if still:
                print("OPEN: %s still open to you; only --re=N closes it, and a post naming nobody wakes nobody: "
                      "post %s --no-ask --re=%d <answer>" % (", ".join("#%d from @%s" % pair for pair in still), sender, still[0][0]))
            if current is not None and answer != current:
                print("note: this verdict is recorded as answering candidate %s, %s, so candidate %s, the one being verified "
                      "now, keeps its test and its pass. If it is about %s, post it again with that id in its first line"
                      % (answer, why, current, current))
            if verdict.get("partial"):
                print("note: this pass is of a partial candidate holding %s. It is not the run's pass, and verify.py never "
                      "accepts it" % ", ".join("@" + name for name in verdict["members"]))
            if spared:
                print("note: %s not woken: this verdict rejects only %s. To ask something of a worker whose report "
                      "stands, post to it apart from the verdict" % (
                          " and ".join("@" + name for name in spared) + (" is" if len(spared) == 1 else " are"),
                          ", ".join("@" + name for name in verdict["rejects"])))
            if new:
                print("recorded: %s. The worker answers each id in its next READY; a verdict's rulings close one, "
                      "such as {\"%s\": \"resolved\"}" % (", ".join(new), new[0]))
            if stuck:
                print("paused: %s. The coordinator asks the user how to go on" % stuck)
            if cmd == "post" and post.get("re"):
                # An answer by number may settle the coordinator's question that held this member's READY back
                # (`readiness`), and so may the coordinator withdrawing it: the team may be complete again, with no
                # new READY to say so.
                run_plan(sender)

        elif cmd in {"ready", "revise"}:
            ask, replies, args = question_flags(cmd, args, posts)  # the flags go anywhere among the arguments
            question = {"ask": ask, **({"re": replies} if replies else {})}
            if "--handback" in args:
                sys.exit("--handback marks a hand-back post, and only post takes it. Nothing was posted")
            if any(arg.startswith("--brief") for arg in args):  # a report is no brief: revise's reason would swallow it
                sys.exit("--brief marks the coordinator's brief, and only post takes it. Nothing was posted")
            if not args:
                sys.exit("%s takes the worker's name" % cmd)
            sender = known(args[0])
            member = members[sender]
            if state.get("closed") or member.get("role") != "worker" or member.get("killed"):
                sys.exit("only an active worker of an open run can " + cmd)
            if cmd == "ready":
                answers, declares, rest, uncovered = {}, [], [], None
                for arg in args[1:]:
                    if arg.startswith("--answers="):
                        try:
                            raw = json.loads(arg[len("--answers="):])
                        except ValueError:
                            raw = None
                        if not isinstance(raw, dict) or not all(isinstance(one, dict) and set(one) <= {"status", "evidence"}
                                                                for one in raw.values()):
                            sys.exit('--answers is a JSON object, {"F1": {"status": "fixed" or "disputed", "evidence": '
                                     '"<where, and the check that shows it>"}}. Nothing was posted')
                        try:
                            answers.update({finding_id(name, "an answer's key"): {
                                "status": one_of(one.get("status"), ANSWERS, name + "'s status"),
                                "evidence": evidence(one.get("evidence"), "the answer to " + name)} for name, one in raw.items()})
                        except ValueError as error:
                            sys.exit("%s. Nothing was posted" % error)
                    elif arg.startswith("--declare="):
                        declares.append(arg[len("--declare="):])
                    elif arg.startswith("--uncovered="):
                        try:
                            uncovered = json.loads(arg[len("--uncovered="):])
                        except ValueError:
                            uncovered = None
                        if not isinstance(uncovered, list) or not all(isinstance(one, str) and one.strip() for one in uncovered):
                            sys.exit('--uncovered is a JSON list of what the report left out, such as ["the settings sheet"], '
                                     'or [] when it covered everything. Nothing was posted')
                        uncovered = [one.strip() for one in uncovered]
                    elif arg.startswith("--"):
                        sys.exit("ready takes --ask or --no-ask, --re=N, --answers=JSON, --declare=KIND:TARGET and "
                                 "--uncovered=JSON, not %s" % arg.split("=")[0])
                    else:
                        rest.append(arg)
                if len(rest) > 1:
                    sys.exit("ready takes one commit")
                if uncovered is None and (owed := owes_uncovered(sender, members)):
                    sys.exit("@%s %s, so its report says what it left out: --uncovered='[\"<what it did not reach>\"]', or "
                             "--uncovered='[]' when it covered everything. Nothing was posted" % (sender, owed))
                cover = {} if uncovered is None else {"uncovered": uncovered}
                if declares:
                    import verify  # late: verify.py imports this module
                    try:
                        declares = verify.allowances(declares)
                    except ValueError as error:
                        sys.exit(str(error).replace("--allow", "--declare") + ". Nothing was posted")
                through = readiness(members, posts)
                blocked = unmet(member, members, through)
                if blocked:
                    sys.exit("waiting for " + ", ".join(blocked) + " to report READY first (your depends=). Nothing was "
                             "posted; report again once they have")
                revision = rest[0] if rest else None
                if revision is not None and (member.get("writes") == "0" or kind_of(member) in READ_ONLY):
                    sys.exit("a read-only report cannot include a commit")
                if revision not in (None, "HEAD"):
                    revision = revision.lower()  # git reads either case; the board keeps one
                    if not COMMIT.fullmatch(revision):
                        sys.exit("expected a full commit ID, or HEAD from your checkout")
                conflicts, base, exclude, start = {}, None, [], None
                deps = {dep: through[dep] for dep in dependencies(member) if dep in through}
                reported = latest_reports(posts).get(sender, {}).get("seq")
                scope = (assignment_scope(member), member.get("id"))  # a replaced or restarted agent is another

                def latest_rejection():
                    return next((post["seq"] for post in reversed(posts) if sender in rejected(post, members)), None)

                rejection = latest_rejection()

                def revalidate(when):
                    if state.get("closed") or member.get("role") != "worker" or member.get("killed"):
                        sys.exit("only an active worker of an open run can ready, and @%s no longer is one: the board changed "
                                 "%s. Nothing was posted" % (sender, when))
                    if revision is not None and (member.get("writes") == "0" or kind_of(member) in READ_ONLY):
                        sys.exit("a read-only report cannot include a commit, and @%s was made read-only while git checked "
                                 "it. Nothing was posted" % sender)
                    if (unmet(member, members, through) or [dep for dep in dependencies(member) if dep in through] != list(deps)
                            or latest_reports(posts).get(sender, {}).get("seq") != reported
                            or any(through.get(dep, {}).get("seq") != post["seq"] for dep, post in deps.items())):
                        sys.exit("a dependency's report, @%s's own or its dependencies changed %s, "
                                 "so nothing was posted. Read the board, then report again" % (sender, when))
                    # A first READY has no earlier report a scope change withdraws: the work was done for the old scope.
                    if (assignment_scope(member), member.get("id")) != scope:
                        sys.exit("@%s's assignment changed %s, so nothing was posted. Read the "
                                 "board, check the work against the new assignment, then report again" % (sender, when))
                    if latest_rejection() != rejection:
                        sys.exit("@%s's work was rejected %s, so nothing was posted. Read the verdict, then report again"
                                 % (sender, when))

                if revision is not None:
                    import verify  # late: verify.py imports this module
                    repo = home = os.path.dirname(os.path.dirname(os.path.abspath(d)))  # the project, which holds every member's commits
                    # Compared with the reports that stay current once this one is posted: a member that depends on the
                    # sender loses its READY to it and will sync this commit anyway.
                    peers = {n: p["revision"] for n, p in readiness(members, [*posts, {"seq": len(posts) + 1, "agent": sender,
                             "text": "READY", "kind": "ready"}]).items() if n != sender and p.get("revision")}
                    synced = member.get("synced_deps") if isinstance(member.get("synced_deps"), dict) else {}
                    merged = [post.get("revision") for post in deps.values()] + [str(rev) for rev in synced.values()]
                    earlier = lineage_commits(sender, members, posts)
                    # Where the member's work began, as far as the board knows: the start its checkout recorded, and the
                    # base each READY of its own recorded (a fix on a new branch began inside the work it reported).
                    starts = [member["start"]] if isinstance(member.get("start"), str) else []
                    starts += [post["base"] for post in posts if post.get("kind") == "ready" and post.get("base")
                               and post.get("subject", post["agent"]) == sender]
                    run_began = state.get("start")
                    # Git may take long (a large repository, hooks): every other board command runs meanwhile, and
                    # what was checked above is checked again once the lock is back.
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    if revision == "HEAD":
                        repo, revision = checkout_head("HEAD is not what you are reporting", ", or give the full commit ID")
                        if verify.git(home, "rev-parse", "--git-dir", optional=True) is None:
                            home = repo  # a project outside Git has no repository of its own to hold the commit
                        start = fresh(home, checkout_start(repo), earlier)
                    # A mistyped ID would otherwise stand as a report until verification failed to merge it, and so
                    # would a commit only a separate clone holds.
                    if verify.git(home, "cat-file", "-e", revision + "^{commit}", optional=True) is None:
                        sys.exit("%s is no commit in the project's repository. Commit your work in a worktree of the project "
                                 "(or fetch it into the project's repository) and give its full ID, or HEAD from your checkout"
                                 % revision)
                    held = carried(home, member, members, posts, revision, project_base(d, home))
                    if held:
                        sys.exit("your commit still holds @%s's commit %s, which had not passed when @%s was retired. "
                                 "Rebuild your work without it, then report again. Nothing was posted"
                                 % (held[0], held[1][:12], held[0]))
                    # A dependency's commit missing from this one would be merged beside it, untested with it.
                    behind = unmerged(home, deps, revision)
                    if behind:
                        sys.exit("your commit does not contain the READY commit of %s. Run `board.py DIR sync %s` from your "
                                 "checkout, check the result, then report again" % (", ".join("@" + n for n in behind), sender))
                    clashes = verify.trial_merge(home, None, revision, peers)
                    # A branch that merely ends at this commit says where the work began only when nothing better is
                    # known and it is the one such branch: of several, any could be somebody else's.
                    known_starts = [one for one in (start, *starts) if one]
                    guessed = [] if known_starts else branch_starts(home, revision)
                    # Never from before the run: a commit the run started on (a feature branch's earlier work, or a
                    # landed candidate) is nobody's here, and with no start known the run's own is the one there is.
                    # What other members reported, dependencies or not, is theirs wherever this commit holds it.
                    first = run_start(d, home, run_began)
                    base, exclude = own_range(home, revision, [*(guessed if len(guessed) == 1 else []), *known_starts],
                                              [*merged, *peers.values()], earlier, first)
                    if base is None:
                        sys.exit("the board cannot tell which files commit %s changes: neither the run nor @%s's checkout "
                                 "records the commit its work started from, so its paths cannot be checked against the "
                                 "claims. Name that commit with a branch made at it, from the checkout: git switch -c "
                                 "<branch> <the commit the work started from>, git merge --ff-only %s, then ready %s HEAD. "
                                 "Or report READY without a commit. Nothing was posted" % (revision[:12], sender, revision, sender))
                    # A Bash write slips past the hooks' Edit guard: the commit is held to the claims here instead.
                    changed = changed_files(home, revision, base, exclude)
                    if changed is None:
                        sys.exit("git could not list the files commit %s changes, so its paths cannot be checked against "
                                 "the claims. Nothing was posted" % revision[:12])
                    report = sys.stdin.read().strip("\r\n")
                    if not report.strip():
                        sys.exit("READY needs a report on stdin")
                    state, posts = relocked()
                    members = state["members"]
                    member = members[sender]
                    through = readiness(members, posts)
                    revalidate("while git checked the commit")
                    # Judged against the roster as it is now. A member that reports no commit (the shared checkout)
                    # is not checked: its edits went through the Edit guard, and nothing here names its files.
                    refused = off_claims(sender, member, members, changed)
                    if refused:
                        sys.exit("@%s's commit changes %s that %s may not: %s. Drop %s from the commit, or have the coordinator "
                                 "widen paths= (member %s paths=...). Nothing was posted" % (
                                     sender, "a file" if len(refused) == 1 else "%d files" % len(refused), "it",
                                     "; ".join("%s (%s)" % (shown(n), why) for n, why in refused[:10])
                                     + ("; and %d more" % (len(refused) - 10) if len(refused) > 10 else ""),
                                     "it" if len(refused) == 1 else "them", sender))
                    stays = readiness(members, [*posts, {"seq": len(posts) + 1, "agent": sender, "text": "READY", "kind": "ready"}])
                    # A peer that reported while git worked, a `ready` running beside this one included, was never
                    # compared: it is now, under the lock, so of two overlapping reports the later one names the clash.
                    arrived = {n: p["revision"] for n, p in stays.items()
                               if n != sender and p.get("revision") and peers.get(n) != p["revision"]}
                    if arrived:
                        for peer in arrived:
                            clashes.pop(peer, None)  # found against the commit it reported before
                        clashes.update(verify.trial_merge(home, None, revision, arrived))
                        peers.update(arrived)
                    conflicts = {peer: {"seq": stays[peer]["seq"], "files": files} for peer, files in clashes.items()
                                 if stays.get(peer, {}).get("revision") == peers[peer]}
                    if start and member.get("start") != start:
                        member["start"] = start  # where its branch began, for a later READY given as a bare commit ID
                    else:
                        start = None
                    if first and state.get("start") != first:
                        # A landed candidate's commit, kept once the next `prepare` replaces verification.json.
                        state["start"] = first
                        start = start or first  # saved with the post below
                else:
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    report = sys.stdin.read().strip("\r\n")
                    if not report.strip():
                        sys.exit("READY needs a report on stdin")
                    state, posts = relocked()
                    members = state["members"]
                    member = members[sender]
                    through = readiness(members, posts)
                    revalidate("while reading stdin")
                # A report that passes over an open finding sends the verifier into a review of work nobody claims
                # to have done: refused here, it is corrected in the same step.
                # An investigator answers a rejected finding with a new one, which the coordinator reviews whole.
                owed = {name: finding for name, finding in ledger(state, posts).items()
                        if finding["open"] and sender in finding["owners"]
                        and kind_of(member) != "investigator" and member.get("consult") != "1"}
                silent = sorted(owed.keys() - answers.keys(), key=lambda name: int(name[1:]))
                if silent:
                    sys.exit("the report leaves open findings unanswered: %s. Answer each in answers (the board tool's "
                             "field, or --answers=JSON): {\"%s\": {\"status\": \"fixed\", \"evidence\": \"<where, and the check "
                             "that shows it>\"}}, or status \"disputed\" with the evidence that it is no defect. Nothing "
                             "was posted" % ("; ".join("%s (%s)" % (name, owed[name]["text"][:120] or "post #%d" % owed[name]["seq"])
                                                       for name in silent), silent[0]))
                if kind_of(member) == "investigator":
                    # A new finding withdraws the one the coordinator confirmed: whoever built on that one hears,
                    # as it would of a `revise`.
                    confirmed = sender in through
                    told = [COORDINATOR] + [name for name, entry in team_of(members).items() if confirmed and name != sender and (
                        sender in dependencies(entry) or (entry.get("role") == "verifier" and in_play(d, sender, members, posts)))]
                    # Which report stands now, by number: a second report may add findings and leave the first's
                    # open, and no field says which finding it changes, so the note claims no replacement. Seen
                    # live: "This replaces the finding confirmed before" over a second pass that only added two.
                    before = next((post["seq"] for post in reversed(posts) if post["agent"] == sender
                                   and post.get("kind") in {"finding", "ready"}), None) if confirmed else None
                    waits = (" Work built on #%d waits until the coordinator confirms #%d." % (before, len(posts) + 1)
                             if before is not None and len(told) > 1 else "")
                    note = "" if before is None else "Current READY is #%d. Previous READY was #%d.%s\n" % (
                        len(posts) + 1, before, waits)
                    post_message(sender, "FINDING awaiting coordinator review\n" + note + report, told, kind="finding",
                                 **question, **cover)
                    return
                # The answers and declarations are fields the board reads; the lines are for the reader.
                text = "\n".join(["READY" + (" " + revision if revision else ""), report]
                                 + ["%s: %s — %s" % (name, one["status"], one["evidence"].replace("\n", " "))
                                    for name, one in answers.items()] + declares)
                fields = {"answers": answers, **({"declares": declares} if declares else {}), **cover}
            else:
                revision, conflicts, base, exclude, start, fields = None, {}, None, [], None, {}
                text = ("REVISE " + " ".join(args[1:])).strip()
            # An investigator withdrawing a finding nobody confirmed changes nothing for anyone but the coordinator.
            notify = kind_of(member) != "investigator" or sender in readiness(members, posts)
            is_consultant = member.get("consult") == "1"
            recipients = [name for name, entry in members.items() if not entry.get("killed") and
                          name != sender and (name == COORDINATOR or (notify and (
                              (entry.get("role") == "verifier" and not is_consultant) or sender in dependencies(entry))))]
            if cmd == "revise" and not in_play(d, sender, members, posts):
                # With no candidate that holds this member's work, a withdrawal costs nobody a turn: `prepare` refuses a
                # member that is not ready, and the READY that follows tells who needs it. A candidate being tested or
                # waiting to be accepted is another matter: it is dead from here on, so its verifier and the coordinator hear.
                # A member waiting on this one always hears, as does the coordinator when a finding it may confirm is withdrawn.
                recipients = [name for name in recipients if sender in dependencies(members[name])
                              or (name == COORDINATOR and kind_of(member) == "investigator")]
            if cmd == "revise" or (ask and kind_of(member) != "investigator" and not is_consultant):
                # A mention reaches a `revise` whatever it is: a `revise --ask` to @coordinator is no question to nobody.
                # A READY reaches whom it asks, and a `--no-ask` READY reaches nobody it merely names: a member that must
                # act on something a report said hears it in a post of its own, so commentary never becomes work.
                recipients.extend(name for name in targets(report if cmd == "ready" else text, members, sender=sender)
                                  if name != sender and name not in recipients)
            if ask and not recipients:
                sys.exit("%s --ask reaches nobody: mention who it asks, such as @coordinator. Nothing was posted" % cmd)
            posted = post_message(sender, text, recipients, kind=cmd, revision=revision, **fields, **question, **({"conflicts": conflicts} if conflicts else {}),
                                  **({"base": base} if base else {}), **({"except": exclude} if exclude else {}))
            posts.append(posted)  # on disk already: the plan below reads this READY's gate from posts
            if start:
                save(d, state)
            for peer, clash in conflicts.items():
                print("conflict: @%s's READY #%d and this commit both change %s. Agree with @%s who changes what before "
                      "the candidate is prepared" % (peer, clash["seq"], ", ".join(clash["files"]), peer))
            taken = hand_over(sender) if cmd == "ready" else ""
            if taken:
                for name in posted["to"]:
                    # Its READY no longer counts, so whoever waits for the piece is not woken for it: @TAKEN's READY will.
                    if name != COORDINATOR and not ask and unwoken(name) == [posted["seq"]]:
                        members[name]["last_nudged_seq"] = posted["seq"]
                save(d, state)
                print("@%s takes over what you left uncovered, and you are retired: make no more tool calls and end your turn"
                      % taken)
                return
            member = members[sender]
            if cmd == "ready" and kind_of(member) in READ_ONLY:
                # A read-only member's report is the background others would each read the sources for again: kept as
                # a file a brief can name. Seen live: three workers each read the same protocol and tooling documents.
                os.makedirs(os.path.join(d, "context"), exist_ok=True)
                kept = os.path.join(os.path.abspath(d), "context", sender + ".md")
                with open(kept, "w", encoding="utf-8") as f:
                    f.write(report + "\n")
                print("context: this report is kept at %s for briefs to name" % kept)
            if cmd == "ready":
                if gated_ready(d, state, member, revision):
                    token = uuid.uuid4().hex
                    member["gate"] = {"seq": posted["seq"], "commit": revision, "token": token, "state": "queued",
                                      "queued": time.time(), "started": None, "finished": None,
                                      "waited": None, "seconds": None, "reason": None, "results": []}
                    save(d, state)
                    gate_event(d, sender, member["gate"])
                    if not gate_waiter_running(d, sender):
                        try:
                            spawn_gate(d, sender)
                        except OSError:
                            member["gate"]["published"] = True  # passed through by the run_plan below
                            end_gate(d, state, sender, "spawn-error")
                run_plan(sender)

        elif cmd == "sync":
            name = known(args[0])
            member = members[name]
            if args[1:] not in ([], ["--check-only"]):
                sys.exit("sync accepts only --check-only")
            if state.get("closed") or member.get("role") != "worker" or member.get("killed"):
                sys.exit("only an active worker of an open run can sync")
            if member.get("writes") == "0" or kind_of(member) in READ_ONLY:  # as `ready` refuses it a commit
                sys.exit("a read-only member reports no commit, so it has nothing to sync")
            through = readiness(members, posts)
            blocked = unmet(member, members, through)
            if blocked:
                sys.exit("waiting for " + ", ".join(blocked) + " to report READY first (your depends=): nothing to sync "
                         "yet. Sync again once they have")
            deps = {dep: through[dep] for dep in dependencies(member) if dep in through and through[dep].get("revision")}
            earlier = lineage_commits(name, members, posts)
            scope = assignment_scope(member)
            import verify  # late: verify.py imports this module
            # A merge may take long (a large repository, hooks): every other board command runs meanwhile, and the
            # record is written to the board as it stands once the lock is back. One sync a member at a time: a second
            # would merge into the same checkout and write its own, older, list of what was merged over this one's.
            syncing = open(os.path.join(d, ".sync-%s.lock" % name), "w")  # held until this command ends
            try:
                fcntl.flock(syncing, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                sys.exit("another sync for @%s is still running: wait for it, then sync again" % name)
            agent = member.get("id")
            fcntl.flock(lock, fcntl.LOCK_UN)
            here = os.getcwd()
            head = verify.git(here, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
            if head is None:
                sys.exit("HEAD is no commit here: run `sync` from your checkout")
            # A merge belongs in the member's own worktree: run from the project, it would land on the user's branch.
            if verify.toplevel(here) == verify.toplevel(os.path.dirname(os.path.dirname(os.path.abspath(d)))) and not args[1:]:
                sys.exit("this is the project's own checkout, not your worktree: run `sync` from the worktree you work in")
            # Said here, before the member builds on it: `ready` would refuse the commit only once the work was done.
            base_commit = project_base(d, here)
            held = carried(here, member, members, posts, head.decode().strip(), base_commit)
            if held:
                sys.exit("HEAD still holds @%s's commit %s, which had not passed when @%s was retired: `ready` will refuse a "
                         "commit built on it. Rebuild your branch without it before you go on" % (held[0], held[1][:12], held[0]))
            behind = unmerged(here, deps, head.decode().strip())
            # The commit the piece was handed over at, merged first. Never in `synced_deps`: `ready` leaves what those
            # commits change out of the claims check, and a predecessor's changes are the successor's to answer for.
            old = next((one for one in lineage(name, members) if members[one].get("replaced_by") == name), "")
            pieces = {dep: deps[dep]["revision"] for dep in behind}
            if old and member.get("predecessor_commit") and not is_ancestor(here, member["predecessor_commit"], head.decode().strip()):
                pieces = {old: member["predecessor_commit"], **pieces}
            if args[1:]:
                for dep, revision in pieces.items():
                    print("unmerged: @%s %s (%s)" % (dep, revision, "READY #%d" % deps[dep]["seq"] if dep in deps else "handed over"))
                if pieces:
                    sys.exit(1)
                print("in sync: HEAD contains every dependency's READY commit")
                return
            for dep, revision in pieces.items():  # before the first merge: a dependency's commit may hold what HEAD does not
                held = carried(here, member, members, posts, revision, base_commit)
                if held:
                    sys.exit("@%s's commit %s holds @%s's commit %s, which had not passed when @%s was retired: `ready` would "
                             "refuse a commit built on it. Nothing was merged; ask @%s to drop that commit from its branch and report READY again"
                             % (dep, revision[:12], held[0], held[1][:12], held[0], dep))
            if pieces:
                checkout_head("a merge would mix them into its commit", "")
            # Where this checkout's branch began, before anything is merged: a later READY reports the work from there.
            start = fresh(here, checkout_start(here), earlier)
            synced = {dep: post["revision"] for dep, post in deps.items() if dep not in behind}
            try:
                for dep, revision in pieces.items():
                    try:
                        verify.git(here, "merge", "--no-autostash", "--no-edit", "--no-ff", revision)
                    except ValueError as error:
                        verify.git(here, "merge", "--abort", optional=True)
                        if verify.git(here, "rev-parse", "-q", "--verify", "MERGE_HEAD", optional=True) is not None:
                            sys.exit("merging @%s's commit %s failed and git could not abort it: %s. The checkout is in the "
                                     "middle of that merge: finish it or run `git merge --abort`, then sync again"
                                     % (dep, revision[:12], error))
                        sys.exit("merging @%s's commit %s failed, so it was aborted: %s. If it conflicts, %smerge it "
                                 "yourself; if Git asks for an identity or a signing key, configure "
                                 "it for this repository. Then sync again" % (
                                     dep, revision[:12], error, "resolve it with @%s on the board or " % dep if dep in deps else ""))
                    if dep in deps:
                        synced[dep] = revision
                    print("merged @%s's commit %s" % (dep, revision[:12]))
            finally:  # merges made before one failed are in the checkout, so the record holds them too
                state, posts = relocked()
                members = state["members"]
                member = members[name]
                # Written for the agent that merged, in its checkout: one put in its place meanwhile works elsewhere.
                # Added to what earlier syncs merged: after a merge that failed, their commits are in HEAD all the same.
                had = member.get("synced_deps") if isinstance(member.get("synced_deps"), dict) else {}
                record = {**had, **synced}
                if member.get("id") == agent and not member.get("killed") and (
                        member.get("synced_deps") != record or (start and member.get("start") != start)):
                    member["synced_deps"] = record
                    if start:
                        member["start"] = start
                    save(d, state)
            if (member.get("killed") or member.get("role") != "worker" or assignment_scope(member) != scope
                    or member.get("id") != agent):
                sys.exit("@%s's assignment changed while sync ran. The merges it made are in the checkout and recorded: "
                         "read the board and check them against the new assignment before you report" % name)
            now = readiness(members, posts)
            moved = [dep for dep, revision in synced.items() if now.get(dep, {}).get("revision") != revision]
            if moved:  # reported again, or withdrawn, while the merge ran
                print("note: %s changed while sync ran, so HEAD may not hold the READY commit now on the board: "
                      "sync again" % ", ".join("@" + dep for dep in moved))
            print("in sync: HEAD contains every dependency's READY commit" if not pieces else
                  "synced: check the merged work, then report with ready %s HEAD" % name)

        elif cmd == "confirm":
            if len(args) == 1:  # the finding's number alone: its `kind` and `agent` fields name the investigator
                author = next((p["agent"] for p in posts if str(p["seq"]) == args[0] and p.get("kind") == "finding"), None)
                if author is None:
                    sys.exit("confirm takes the number of an investigator's FINDING post, with or without its name before it")
                args = [author, args[0]]
            name = known(args[0])
            member = members[name]
            if state.get("closed") or member.get("role") != "worker" or member.get("killed") or kind_of(member) != "investigator":
                sys.exit("only findings from active investigators on an open run can be confirmed")
            latest = latest_reports(posts).get(name, {})
            if latest.get("kind") != "finding" or str(latest["seq"]) != args[1]:
                sys.exit("only the investigator's latest unconfirmed finding can be confirmed")
            through = readiness(members, posts)
            if unmet(member, members, through, latest["seq"]) or any(through[dep]["seq"] > latest["seq"] for dep in dependencies(member) if dep in through):
                sys.exit("the finding's prerequisites changed; ask for an updated finding")
            recipients = [dep for dep, entry in team_of(members).items() if name in dependencies(entry) or entry.get("role") == "verifier"]
            posted = post_message(COORDINATOR, "READY %s\nConfirmed %s's finding #%d. Read it with show --post=%d (or the board tool's show action with seq: %d)."
                                  % (name, name, latest["seq"], latest["seq"], latest["seq"]), recipients, kind="ready", subject=name, revision=None)
            posts.append(posted)
            run_plan(COORDINATOR)  # a confirmed finding may be the report that completes the team

        elif cmd == "read":
            # A reader pays in full only for posts addressed to it; the rest of the board costs it a line each.
            headers, everything, peek = "--headers" in args, "--all" in args, "--peek" in args
            readers = [a for a in args if not a.startswith("--")]
            limits = [a for a in args if a.startswith("--max-bytes=")]
            bounds = [a for a in args if a.startswith("--through=")]
            attend = "--attention" in args
            if ((headers and everything) or len(readers) != 1 or len(limits) > 1 or len(bounds) > 1 or len(set(args)) != len(args)
                    or set(args) - {*readers, *limits, *bounds, "--headers", "--all", "--attention", "--peek"}):
                sys.exit("read requires one member and accepts --all, --headers, --max-bytes=N, --attention, --peek or --through=N")
            if limits and not re.fullmatch(r"--max-bytes=[0-9]{1,9}", limits[0]):
                sys.exit("--max-bytes must be between 256 and 1000000")
            maximum = int(limits[0].partition("=")[2]) if limits else None
            if maximum is not None and not 256 <= maximum <= 1_000_000:
                sys.exit("--max-bytes must be between 256 and 1000000")
            me = known(readers[0])
            if attend and me != COORDINATOR:
                sys.exit("--attention is for the coordinator only")
            # The hooks' wake that carries the coordinator's unread posts: a peek prints them, --through marks that page.
            if (peek or bounds) and me != COORDINATOR:
                sys.exit("--peek and --through are for the coordinator only")
            if bounds and not (re.fullmatch(r"--through=\d{1,9}", bounds[0], re.ASCII) and int(bounds[0].partition("=")[2]) <= len(posts)):
                sys.exit("--through takes the number of a post on the board")
            # A post past the bound arrived after the page it marks was shown: it stays unread.
            bound = int(bounds[0].partition("=")[2]) if bounds else len(posts)
            if bounds:
                # The mark acknowledges a page already shown, whole: paged again, a post the reader now gets in full
                # (its verifier retired after the peek) could fill the page and leave a delivered post unread.
                maximum = None
            new = [p for p in posts if members[me]["last_read_seq"] < p["seq"] <= bound]
            latest, role, deps = latest_reports(posts), members[me].get("role"), dependencies(members[me])
            current = readiness(members, posts)

            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    table = json.load(f)
                on_table = table.get("candidate") if isinstance(table, dict) else None
            except (OSError, ValueError):
                on_table = None

            def needed(p):
                """A READY that counts now and the reader works from: a dependency's for a worker, any worker's for a
                verifier. Withheld from its `to` until it could act, the reader would otherwise pay a show for each.
                One a NOT PASSED rejected, a retired member's, or one whose own dependencies fell back is no work to
                build on. For a verifier, also the test request for the candidate on the table: a successor agent
                (a new address through `started`) reads on from its predecessor's cursor, and dispatch counts the
                request as the member's, so it would never see the command it is to run."""
                if role == "verifier" and on_table and p.get("requests") == on_table and me in p.get("to", ()):
                    return True
                subject = p.get("subject", p["agent"])
                if p.get("kind") != "ready" or current.get(subject) is not p:
                    return False
                if role == "verifier":
                    return members.get(subject, {}).get("role") == "worker" and members[subject].get("consult") != "1"
                return role == "worker" and subject in deps

            reader = members[me]
            delivered = set(reader.get("delivered", []))
            # A needed READY shown only in part: never delivered in full, but its start is not printed again either,
            # since the cut already says to show the whole post.
            clipped = set(reader.get("clipped", []))

            def passed_on(p):
                """A worker's READY the coordinator need not hold in full, where it is re-read at every step: someone
                else reviews it, and it asks nothing and names the coordinator nowhere, as a report needing a decision does."""
                subject = p.get("subject", p["agent"])
                return (p.get("kind") == "ready" and p["agent"] != COORDINATOR and members.get(p["agent"], {}).get("consult") != "1"
                        # Legacy: a report from before 0.4.12 has no `ask` field, and its wording says whether it asks.
                        and not (p["ask"] if "ask" in p else asks(p["text"])) and COORDINATOR not in mentions(p["text"])
                        and any(e.get("role") == "verifier" or subject in dependencies(e) for e in team_of(members).values()))
            # A needed READY the reader passed without its body: registered or replaced after it, given the
            # dependency later, or read with --headers or as a summary. Each is shown in full once.
            replay = [] if headers else [p for p in posts if p["seq"] <= reader["last_read_seq"]
                                         and p["seq"] not in delivered | clipped and needed(p)]
            printed = size = 0

            def fit(output, seq):
                """OUTPUT as it fits the page, or None once the page is full."""
                nonlocal size
                if maximum is None:
                    return output
                size += len(output.encode("utf-8")) + 1
                if size > maximum and printed:
                    return None
                if size > maximum:
                    # One post longer than a page would block every later read: its start is shown and the cursor moves on.
                    note = "\n  [cut to fit the page. The whole post: show --post=%d]\n" % seq
                    output = output.encode("utf-8")[:maximum - len(note.encode("utf-8")) - 1].decode("utf-8", "ignore") + note
                return output

            def say(line):  # a status line, counted so the attention block knows what room is left
                nonlocal size
                size += len(line.encode("utf-8")) + 1
                print(line)

            for p in replay:
                whole = show(p)
                output = fit(whole, p["seq"])
                if output is None:
                    break
                print(output)
                printed += 1
                (delivered if output == whole else clipped).add(p["seq"])
            replayed, emitted = printed, 0
            for p in new:  # a page the replay filled takes none of them: `size` is already past it
                mine, full = me in p["to"], needed(p) and not headers
                routine = me == COORDINATOR and not (everything or headers) and passed_on(p)
                if headers or routine or not (mine or everything or full):
                    lines = body_lines(p["text"])
                    summary = " | ".join(lines[:2 if p.get("kind") or briefed(p) else 1])
                    summary = summary[:SUMMARY_CHARS] + "…" if len(summary) > SUMMARY_CHARS else summary
                    p = dict(p, text=summary + (" [full: show --post=%d]" % p["seq"] if routine else ""))
                whole = ("* " if mine and not routine else "") + show(p)
                output = fit(whole, p["seq"])
                if output is None:
                    break
                print(output)
                printed += 1
                emitted += 1
                if full:
                    (delivered if output == whole else clipped).add(p["seq"])
            remaining = len(replay) - replayed + len(new) - emitted
            if replayed:
                say(f"{replayed} earlier report(s) you work from, shown in full")
            if replayed == len(replay):
                layout = ("one line per post" if headers else "all posts are shown in full" if everything else
                          "posts marked * mention you and are shown in full")
                say(f"{emitted} new post(s); {layout}" if emitted else
                    f"{remaining} new post(s) deferred to next page" if remaining else "no new posts")
            if remaining:
                say(f"{remaining} more post(s) remain. Read again for the next page.")
            if reader.get("role") == "worker" and not reader.get("killed") and reader.get("writes") != "0" and kind_of(reader) not in READ_ONLY:
                # A dependency's READY commit the board has not seen this writer merge: said where it reads before it
                # builds, at its start and after each rework upstream. `ready` would refuse the commit only once the
                # work was done on the old one.
                through = readiness(members, posts)
                merged = reader.get("synced_deps") if isinstance(reader.get("synced_deps"), dict) else {}
                behind = [dep for dep in dependencies(reader)
                          if through.get(dep, {}).get("revision") and merged.get(dep) != through[dep]["revision"]]
                if behind:
                    say("sync first: the board has not seen your checkout take the READY commit of %s. Before you build, "
                        "run `board.py DIR sync %s` from your worktree: it merges what is missing and nothing else"
                        % (", ".join("@" + dep for dep in behind), me))
            sys.stdout.flush()
            # Kept to the posts that are still some subject's latest report, or the request for the candidate on the
            # table: a replaced one is never needed again.
            changed = False
            current_posts = {p["seq"] for p in latest.values()} | {p["seq"] for p in posts if on_table and p.get("requests") == on_table}
            for key, seqs in (("delivered", delivered), ("clipped", clipped - delivered)):
                seqs = sorted(seqs & current_posts)
                if seqs != reader.get(key, []):
                    if seqs:
                        reader[key] = seqs
                    else:
                        reader.pop(key, None)
                    changed = True
            if emitted:
                reader["last_read_seq"] = new[emitted - 1]["seq"]
                progress(state, reader)
            # A member that has read what it was woken for is reachable and attentive: both counts start again.
            done = [key for key in ("wake_claim", "told") if key in reader and (
                reader[key].get("seq", 0) <= reader["last_read_seq"] or not unread(me))]
            for key in done:
                del reader[key]
            if (emitted or done or changed) and not peek:  # a peek moved the cursor only in memory, for the block below
                save(d, state)
            if attend and not remaining:  # after the cursor moved, so what was just read is not listed as unread
                report = attention(state, posts, d)
                block = attention_text(report)
                if maximum is not None and size + len(block.encode("utf-8")) + 1 > maximum:
                    block = "%d item(s) need attention, too many for this page. Run: attention" % len(report["items"])
                print(block)
            if peek:  # the hooks' line, never part of the page: N is what they pass to --through
                print(peeked_line(reader["last_read_seq"], emitted, remaining))

        elif cmd == "show":
            as_json = "--json" in args
            rest = [a for a in args if a != "--json"]
            if as_json and len(rest) == 1 and re.fullmatch(r"--before=[1-9][0-9]{0,8}", rest[0]):
                stop = min(len(posts), int(rest[0].partition("=")[2]) - 1)
                page, size = [], 0
                for post in reversed(posts[max(0, stop - 12):stop]):
                    line = json.dumps(post, ensure_ascii=False)
                    size += len(line.encode("utf-8")) + 1
                    if page and size > 60_000:
                        break
                    page.append(line)
                print("\n".join(reversed(page)))
                return
            if len(rest) > 1 or (as_json and not (rest and re.fullmatch(r"--post=[0-9]{1,9}", rest[0]))):
                sys.exit("show takes a member name, --post=N [--json], or --before=N --json")
            who = rest[0].lstrip("@").lower() if rest else None
            if who and not re.fullmatch(r"--post=[0-9]{1,9}", who) and who not in members:
                sys.exit("show takes a member name or --post=N; members: %s" % " ".join("@" + n for n in members))
            if who and who.startswith("--post="):
                seq = int(who.partition("=")[2])
                if not 1 <= seq <= len(posts):
                    sys.exit("no post with that sequence")
                print(json.dumps(posts[seq - 1]) if as_json else show(posts[seq - 1]))
                return
            for p in posts:
                if who is None or who == p["agent"] or who in p["to"]:
                    print(show(p))

        elif cmd == "wake":
            ready, held = readiness(members, posts), waiting_verifiers(d, state)
            for name, member in members.items():
                owed = unwoken(name)
                # A member not yet started is started once it can act: one started early idles past its cache.
                if name != COORDINATOR and waiting(member) and owed and (member.get("id") or runnable(name, members, posts, ready, held)):
                    claim = member.get("wake_claim", {})
                    exhausted = claim.get("attempts", 0) >= WAKE_ATTEMPTS and claim.get("until", 0) <= time.time()
                    suffix = " (attempts exhausted)" if exhausted else ""
                    print("@%s %s through #%d%s" % (name, member.get("id") or "NOT-SPAWNED", owed[-1], suffix))

        elif cmd == "claim":
            name = known(args[0])
            member = members[name]
            if not re.fullmatch(r"[0-9]{1,9}", args[2]):
                return
            seq = int(args[2])
            previous = member.get("wake_claim", {})
            now = time.time()
            if (name == COORDINATOR or not waiting(member) or member.get("id") != args[1]
                    or seq not in unwoken(name) or previous.get("until", 0) > now):
                return
            # Failed attempts belong to the member, not to one post: a newer mention does not start the count
            # again, or a member that cannot be reached would never be reported while posts keep arriving.
            # A delivered wake (`woke`) or `retry` clears them.
            attempts = previous.get("attempts", 0)
            if attempts >= WAKE_ATTEMPTS:
                if previous.get("seq") != seq:  # still unreachable, now for the newest mention
                    member["wake_claim"] = dict(previous, seq=seq)
                    save(d, state)
                return
            taken = hand_over(name)
            if taken:  # no token, so the hooks send nothing; the successor's BRIEF brings the coordinator to start it
                sys.exit("@%s is not woken: @%s takes over its piece" % (name, taken))
            member = members[name]
            token = uuid.uuid4().hex
            member["wake_claim"] = {"token": token, "seq": seq, "attempts": attempts + 1,
                                    "until": now + WAKE_LEASE_SECONDS}
            save(d, state)
            print(token)

        elif cmd == "unclaim":  # a claim its taker sent nothing for: no attempt that failed, so it is not counted as one
            member = members[known(args[0])]
            claim = member.get("wake_claim", {})
            # By its token, once: a send that went out is answered by `woke` or by the lease, never given back here.
            if claim.get("token") == args[2] and str(claim.get("seq")) == args[1]:
                if claim.get("attempts", 0) > 1:
                    member["wake_claim"] = dict(claim, token="", attempts=claim["attempts"] - 1, until=0)
                else:
                    del member["wake_claim"]
                save(d, state)

        elif cmd == "woke":
            if state.get("closed"):
                return
            name = known(args[0])
            member = members[name]
            if member.get("killed"):
                sys.exit(f"@{name} has been retired")
            if not re.fullmatch(r"[0-9]{1,9}", args[1]):
                sys.exit("wake claim no longer matches")
            seq = int(args[1])
            claim = member.get("wake_claim", {})
            if claim.get("token") != args[2] or claim.get("seq") != seq:
                sys.exit("wake claim no longer matches")
            member["last_nudged_seq"] = max(seq, member.get("last_nudged_seq", 0))
            member.pop("wake_claim")
            # Wakes count across mentions until the member reads: a newer mention must not start the count again.
            member["told"] = {"seq": seq, "at": time.time(), "times": member.get("told", {}).get("times", 0) + 1}
            save(d, state)

        elif cmd == "rearm":  # an agent's turn ended: a wake it did not answer with a read is owed again
            if state.get("closed"):
                return
            if not re.fullmatch(r"[0-9]{1,15}", args[0]):
                sys.exit("turn duration must be a non-negative integer in milliseconds")
            duration = int(args[0])
            started = time.time() - duration / 1000
            changed = False
            for name, member in members.items():
                if (member.get("killed") or member.get("paused") or member.get("id") not in args[1:] or not unread(name) or unwoken(name)
                        or ignored(name, members, posts)):
                    continue
                told = member.get("told", {})
                # A wake that landed while this turn ran is still queued and starts the next one, so it is not
                # owed again yet. Whether it landed before or during the turn is a comparison of two clocks
                # and can be wrong by a moment, so a second turn that ends with the mention still unread is
                # owed the wake whatever the clocks say: the doubt costs one turn at most, never the wake.
                if told.get("at", 0) <= started or told.get("ended"):
                    member.pop("last_nudged_seq", None)
                    told.pop("ended", None)
                else:
                    told["ended"] = True
                if told:
                    member["told"] = told
                changed = True
            if changed:
                save(d, state)

        elif cmd == "bind":
            path = binding_file(os.path.dirname(os.path.abspath(d)), args[0])
            if not RUN_NAME.fullmatch(os.path.basename(os.path.abspath(d))):
                sys.exit("invalid run folder")
            if args[1:] not in ([], ["--takeover"]):
                sys.exit("bind takes a key, and --takeover")
            # `--takeover` is the hooks' word that the user typed /swarm:swarm resume in the taking conversation: without it
            # a stray `read coordinator` from another session took the run, and was compacted for it (seen 2026-12-10).
            # A run at rest is taken the same way, or one whose conversation is gone could never be closed.
            takes = bool(args[1:]) and (bool(state.get("milestone_boundary")) or resting(d, state, posts))
            if state.get("binding") not in (None, args[0]) and not takes:
                sys.exit("another conversation owns this run. A new conversation takes one over with /swarm:swarm resume, "
                         "and only while the run waits at a milestone boundary or rests (its last candidate landed, "
                         "nothing posted since)")
            if state.get("closed"):
                if state.get("binding") != args[0]:
                    sys.exit("the run is closed")
                # Still this conversation's, and nothing to restore: the pointer goes on naming its open run.
                print(os.path.abspath(d))
                return
            state["binding"] = args[0]
            save(d, state)
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            atomic_write(path, os.path.basename(os.path.abspath(d)) + "\n")
            print(os.path.abspath(d))

        elif cmd == "resume" and args and args != ["--budget"]:  # one member stopped by its own budget
            name = known(args[0])
            member = members[name]
            if not member.get("paused"):
                sys.exit("@%s is not paused" % name)
            used, own = used_by(state, member), member_budget(state, member)
            if own and used >= own:
                sys.exit("@%s has used %s of its %s tokens. With the user's word, raise it first: member %s budget=+<tokens>"
                         % (name, f"{used:,}", f"{own:,}", name))
            del member["paused"]
            # Its tool calls were refused, so it stopped mid-work with nothing unread to wake it for.
            return post_message(COORDINATOR, "@%s Your token budget pause is lifted. Go on from where it stopped you." % name,
                                [name], save_roster=True)

        elif cmd in {"pause", "resume"}:
            if cmd == "pause":
                state["paused"], state["paused_by"] = " ".join(args).strip() or "by the coordinator", "pause"
            else:
                if args == ["--budget"] and state.get("paused") and not budget_pause(state):
                    # The resume that follows a budget raise lifts only what the budget stopped.
                    sys.exit("the run is paused for another reason (%s), which a budget raise does not lift: it stays "
                             "paused until the coordinator resumes it" % state["paused"])
                if state.get("paused_by") == "milestone-boundary":
                    cur_b = state.get("milestone_boundary") or {}
                    sys.exit("the run waits at the boundary after milestone %s: `milestone --next` starts %s. Under "
                             "milestone_compact=on Swarm runs it once the coordinator's conversation is compacted; "
                             "otherwise, or if that compaction fails, the coordinator runs it"
                             % (cur_b.get("accepted", ""), cur_b.get("next", "the next milestone")))
                started_ms = next((m for m in (state.get("milestones") or []) if isinstance(m, dict) and m.get("stage") == "started"), None)
                if started_ms and started_ms.get("budget"):
                    ms_used = total - (started_ms.get("spent_at_start") or 0)
                    if ms_used >= started_ms["budget"]:
                        sys.exit("milestone %s has used %d of its %d tokens: raise it first, milestone %s --raise budget=<tokens>"
                                 % (started_ms["name"], ms_used, started_ms["budget"], started_ms["name"]))
                if over_budget:
                    sys.exit(f"token budget spent ({total} of {budget}), so the run stays paused. Ask the user for a higher "
                             f"budget; once they name a figure, run limit --raise budget=<tokens>, then resume")
                # A pause refuses a member's next tool call, so one in the middle of its work ended its turn there
                # and nothing addresses it. Only those are told: a member that is ready, blocked, waiting for a
                # confirmation or an answer, or already owed a wake needs no turn.
                ready, reports = readiness(members, posts), latest_reports(posts)
                asking = {asker for _, asker, _ in unanswered(members, posts)}
                words = ((p, verdict_word(p, members)) for p in posts)
                verified_seq = max((p["seq"] for p, w in words if w and not (w == "VERIFIED" and p.get("partial"))),
                                   default=0)  # a partial pass is not the run's
                # A verifier is told of the work once every worker is ready (see `ready`): before that it was not
                # reviewing anything a pause could have stopped.
                unverified = any(p["seq"] > verified_seq for n, p in ready.items() if members.get(n, {}).get("consult") != "1") and all(
                    name in ready for name, entry in team_of(members).items()
                    if entry.get("role") == "worker" and entry.get("consult") != "1" and entry.get("milestone_held") != "1")
                # A candidate, partial ones included, whose reports are all still current: a verifier asked to test it
                # that has posted no verdict on it was stopped in the middle of that review.
                try:
                    with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                        candidate = json.load(f)
                except (OSError, ValueError):
                    candidate = None
                live = (isinstance(candidate, dict) and not candidate.get("accepted") and isinstance(candidate.get("inputs"), dict)
                        and all(isinstance(seen, list) and seen and ready.get(n, {}).get("seq") == seen[0]
                                for n, seen in candidate["inputs"].items()))

                def reviewing(name):  # answered only by a verdict after the latest request: a re-test is asked anew
                    tested = str(candidate.get("candidate")) if live else None
                    # A request to test it, as `answered` reads one: a note that only mentions the candidate asks nothing.
                    asked = max((p["seq"] for p in posts if tested and name in p["to"] and tested in p["text"]
                                 and REQUEST.search(p["text"])), default=0)
                    return bool(asked) and not any(
                        p["seq"] > asked and p["agent"] == name and verdict_word(p, members)
                        and (p.get("candidate") == tested or ("outcome" not in p and tested in p["text"].split("\n")[0]))
                        # a NOT PASSED of workers this candidate does not hold leaves its review unfinished
                        and (not p.get("rejects") or set(p["rejects"]) & set(candidate["inputs"])) for p in posts)

                halted = [name for name, member in team_of(members).items() if member.get("id") and not member.get("paused")
                          and member.get("milestone_held") != "1" and member.get("checks_held") != "1"
                          and name not in asking and (
                    (member.get("role") == "worker" and name not in ready and not unmet(member, members, ready)
                     and reports.get(name, {}).get("kind") != "finding" and (not unread(name) or bool(member.get("told", {}).get("ended"))))
                    or (member.get("role") == "verifier" and (bool(member.get("told", {}).get("ended"))
                                                              or (not unread(name) and (unverified or reviewing(name)))))
                )]
                was_paused = state.pop("paused", None)
                state.pop("paused_by", None)
                team = team_of(members)
                if (was_paused and team and not any(member.get("id") for member in team.values())
                        and any(name not in ready and not member.get("paused") for name, member in team.items())):
                    # No member has an address to wake. The pane's resume runs outside a coordinator turn.
                    return post_message(COORDINATOR, "@coordinator The run resumed before anyone started. "
                                        "Continue the existing plan and launch eligible members within the recorded "
                                        "model limits. Swarm handles the advisor automatically.", [COORDINATOR], save_roster=True,
                                        notice="resumed")
                if was_paused and halted:
                    return post_message(COORDINATOR, "%s The run is resumed. Go on from where the pause stopped you."
                                        % " ".join("@" + name for name in halted), halted, save_roster=True)
            save(d, state)

        elif cmd == "kill":  # the user's stop: no precondition, since whatever is open is what the user wants ended
            # `close` retires nobody, so a closed run may still have members at work: they are retired, and the closed
            # board gets no post.
            closed = state.get("closed")
            retired = [name for name, member in members.items() if name != COORDINATOR and not member.get("killed")]
            if closed and not retired:
                print("already closed")
                return
            stop_checks(d, "killed")
            stop_gates(d, state, "killed")
            if not closed:
                judge_last_pass()  # before the members are retired, while the pass is judged as on an open run
            reason = " ".join(args).strip() or "killed by the user"
            for name in retired:
                # The id and the rest stay, so the hooks still know each agent and refuse its tool calls.
                members[name]["killed"] = "1"
                for key in ("wake_claim", "told", "last_nudged_seq", "paused"):
                    members[name].pop(key, None)
            state["closed"] = True
            state.setdefault("killed", reason)
            state.pop("paused", None)
            state.pop("paused_by", None)
            if closed:
                save(d, state)
            else:
                post = {"seq": len(posts) + 1, "agent": COORDINATOR, "text": "SHUTDOWN\nThe user killed the run: " + reason,
                        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "to": [], "ask": False}
                members[COORDINATOR]["last_read_seq"] = post["seq"]  # nothing is owed on a run nobody will read again
                state["pending_post"] = post  # roster and post land together, as in `replace`
                save(d, state)
                append_post(d, post)
                del state["pending_post"]
                save(d, state)
            print("killed: %d member(s) retired, run closed" % len(retired))
            for name in retired:
                if members[name].get("id"):
                    print("@%s %s" % (name, members[name]["id"]))

        elif cmd == "close":
            pol = policy_of(state)
            if pol["close"] == "user" and not (state.get("approved") or {}).get("close"):
                sys.exit("close is the user's under this run's policy: the run stays open for their follow-ups, and they end it by "
                         "typing /swarm-approve close. Report what is done; do not ask them to close it")
            owed = unread(COORDINATOR)
            if owed:
                sys.exit("@coordinator has not read %d post(s) addressed to it, from #%d on. Run: read coordinator, then close"
                         % (len(owed), owed[0]))
            reasons = [a.partition("=")[2].strip() for a in args if a.startswith("--partial=")]
            if len(reasons) != len(args) or len(args) > 1 or (reasons and not reasons[0]):
                sys.exit("close accepts only --partial=REASON, with the reason the run ends with work left undone")
            gaps = open_gaps(members, posts)
            if gaps and not reasons:
                sys.exit("not closed: %s at the context ceiling with scope not covered. Only a report's uncovered field "
                         "closes it (ready --uncovered='[]'): a \"Not covered: none\" line in a report's text, as runs "
                         "before 0.4.12 wrote, closes nothing. Either give the rest to a fresh member, briefed on what "
                         "the report lists as not covered (%s), or end the run without it: close --partial=REASON" % (
                             " and ".join("@%s stopped (%s)" % (name, report_label(seq)) for name, seq in gaps),
                             "; ".join("replace %s <new>" % name for name, _ in gaps)))
            if reasons and not gaps:
                sys.exit("--partial is for a run that ends with a scope left unfinished at the context ceiling, and none "
                         "is. Run: close")
            if reasons:
                state["partial"] = {"reason": reasons[0], "gaps": [[name, seq] for name, seq in gaps]}
            stop_checks(d, "killed")  # past every refusal: a close that is refused stops nothing
            stop_gates(d, state, "killed")
            candidate, stale = judge_last_pass()
            state["closed"] = True
            state.pop("paused", None)
            state.pop("paused_by", None)
            save(d, state)
            pass_notes(candidate, stale)

        elif cmd == "export":
            outs = [a.partition("=")[2] for a in args if a.startswith("--out=")]
            if len(outs) != len(args) or (outs and not outs[0]):
                sys.exit("export accepts only --out=PATH")
            path = os.path.abspath(outs[0] if outs else os.path.join(d, "summary.md"))
            # The board tool writes past the Write tool's permission prompt: keep the report in the project or the run.
            # PROJECT/.swarm/RUN, or PROJECT/.swarm/archive/RUN once prune has moved it: the project is above `.swarm`.
            swarm = os.path.dirname(os.path.abspath(d))
            if os.path.basename(swarm) == "archive" and os.path.basename(os.path.dirname(swarm)) == SWARM_DIR:
                swarm = os.path.dirname(swarm)
            real, project = os.path.realpath(path), os.path.dirname(swarm)
            if not any(os.path.commonpath([real, base]) == base for base in map(os.path.realpath, (project, d))):
                sys.exit("export writes only inside the project or the run folder")
            ready, tokens = readiness(members, posts), state.get("usage", {}).get("tokens", {})

            def cell(value):
                return str(value).replace("|", "\\|").replace("\n", " ") or "-"

            lines = ["# " + state["title"], "",
                     "Status: %s. %d posts." % (
                         ("closed, partial: " + cell(state["partial"].get("reason", "")) if isinstance(state.get("partial"), dict)
                          else "closed") if state.get("closed") else "paused: " + state["paused"]
                         if state.get("paused") else "open", len(posts)), ""] + closeout(state, posts) + ["## Team", "",
                     "| Member | Type | Model | Effort | Owns | Ready | Tokens |", "| --- | --- | --- | --- | --- | --- | --- |"]
            authors = {post["agent"] for post in posts}
            usage = state.get("usage", {})
            ran = usage.get("models", {}) if isinstance(usage.get("models"), dict) else {}
            # The coordinator is the conversation itself, on whatever model that was at each step: named from what
            # its steps reported. Seen live: a summary of three Sonnet rows hid that the deploy turn ran on Opus.
            lines.append("| %s |" % " | ".join(cell(v) for v in (
                "@" + COORDINATOR, COORDINATOR, ", ".join(ran.get(COORDINATOR, {})) or "the conversation's", "", "the run",
                "", f"{tokens.get(COORDINATOR, 0):,}")))
            for name, member in members.items():
                if name != COORDINATOR:
                    # Seen live: members registered and never spawned read as unfinished work with a plain "no".
                    lines.append("| %s |" % " | ".join(cell(v) for v in (
                        "@" + name + (" (retired)" if member.get("killed") else " (paused)" if member.get("paused") else ""),
                        kind_of(member), model_of(member), effort_of(member), member.get("owns") or member.get("paths", ""),
                        # A verifier reports no READY: its verdict is under Verification.
                        "yes" if name in ready else "not started" + (
                            " (retired: %s)" % member["why"] if member.get("killed") and member.get("why") else "")
                        if not (member.get("id") or name in authors)
                        else "" if member.get("role") == "verifier" else "no",
                        f"{used_by(state, member):,}")))
            lines += ["", "Tokens: %s in all%s, %s of them the coordinator's." % (
                f"{total:,}", " of a %s budget" % f"{budget:,}" if budget else "", f"{tokens.get(COORDINATOR, 0):,}"),
                ""]
            detail = usage.get("detail", {})
            keys = {name: sorted(ks) for name, ks in keys_by_name(members).items()}  # a restarted member's addresses, summed
            if detail:
                # By what started the turn: the table that says which wakes are worth avoiding. `Charged` is what the
                # budget took for the row; a run from before that was kept shows the raw counts weighed, marked `~`.
                took = usage.get("charged", {}) if isinstance(usage.get("charged"), dict) else {}
                lines += ["## Usage", "", "| Member | Type | Wake | %s | Charged |" % " | ".join(DETAIL_COLUMNS), "| --- " * 9 + "|"]
                for name, member in members.items():
                    rows, took_by = {}, {}
                    for key in keys[name]:
                        for wake, row in detail.get(key, {}).items():
                            rows[wake] = [a + b for a, b in zip(rows.get(wake, [0] * len(DETAIL_COLUMNS)), row)]
                            got, had = took.get(key, {}).get(wake), took_by.get(wake, 0)
                            took_by[wake] = had + got if type(got) is int and type(had) is int else None
                    for wake, row in sorted(rows.items()):
                        exact = took_by[wake]
                        charged = f"{exact:,}" if type(exact) is int else "~%s" % f"{row[1] + row[2] + row[4] + round(row[3] * 0.1):,}"
                        lines.append("| %s |" % " | ".join(cell(v) for v in (
                            "@" + name, "coordinator" if name == COORDINATOR else kind_of(member), wake,
                            *(f"{n:,}" for n in row), charged)))
                lines.append("")
                lines += pre_run_line(events_of(d))
            log = events_of(d)
            lines += model_lines(log, members, keys, ran, cell)
            # The advisor answers on its own model, inside a member's step: no roster row and no family limit of the
            # run's covers it unless it is counted and shown here.
            lines += advisor_lines(log, members, keys, cell, usage.get("ownModels", {}))
            lines += compaction_lines(log, cell) + refusal_lines(log, cell)
            lines += ["## Verification", ""]
            try:
                with open(os.path.join(d, VERIFICATION_FILE), encoding="utf-8") as f:
                    candidate = json.load(f)
            except (OSError, ValueError):
                candidate = None
            if isinstance(candidate, dict):
                passed = candidate.get("verified_by") and not candidate.get("accepted")
                stale = passed and stale_pass(d, candidate, bool(state.get("closed")))
                lines.append("Candidate %s (%s%s), %s: %s." % (
                    candidate.get("candidate"), candidate.get("mode"),
                    ", partial: " + ", ".join("@" + n for n in candidate.get("members", [])) if candidate.get("partial") else "",
                    candidate.get("commit") or candidate.get("digest"),
                    "accepted" if candidate.get("accepted") else
                    "passed earlier, now stale: %s; verified by @%s" % (stale, candidate["verified_by"]) if stale else
                    "passed, verified by @%s" % candidate["verified_by"] if passed else "not passed"))
                if candidate.get("allowed"):
                    lines.append("The coordinator allowed these past the diff guards: %s." % "; ".join(map(str, candidate["allowed"])))
                if candidate.get("waived"):
                    lines.append("Waived as failing on the base in the same way: %s." % "; ".join(map(str, candidate["waived"])))
            else:
                lines.append("No candidate was prepared.")
            lines += ["", "## Transcript", ""]
            for p in posts:
                lines += ["### #%d %s @%s -> %s" % (p["seq"], p["time"].replace("T", " ")[:19], p["agent"],
                                                    " ".join("@" + t for t in p["to"]) or "-"), ""]
                lines += ["> " + line if line else ">" for line in body_lines(p["text"])] + [""]
            if log:
                # Every board command, post, wake decision and advisor call in the order it happened. Step charges are
                # left to the file: one line each there, with what the step read, wrote and held. A turn's end is one of
                # them, which is why the count is of step charges and not of model answers.
                steps = sum(1 for entry in log if entry["kind"] == "step")
                lines += ["## Timeline", "", "From `%s` in the run folder, which also holds %d step charge(s), one a line." % (EVENTS_FILE, steps), ""]
                for entry in log:
                    # `refused` lines are grouped in `## Refusals`, printed whenever any exist. `render` is the pane's
                    # own count, one line a second, read in the file and never part of the run's story.
                    if entry["kind"] not in {"step", "refused", "render"}:
                        rest = {key: value for key, value in entry.items() if key not in {"time", "kind"} and value not in ("", None, [])}
                        lines.append("- %s `%s` %s" % (entry["time"][11:19], entry["kind"], cell(", ".join(
                            "%s=%s" % (key, value if isinstance(value, (str, int, float)) else json.dumps(value)) for key, value in rest.items()))))
                lines.append("")
            atomic_write(path, "\n".join(lines))
            print(path)

        elif cmd == "status":
            status = " (closed)" if state.get("closed") else " (paused)" if state.get("paused") else ""
            print("%s: %d posts%s" % (state["title"], len(posts), status))
            if total or budget:
                amount = f"{total} of {budget}" if budget else str(total)
                print(f"Usage: {amount} tokens")
            for name, m in members.items():
                mine = [p["seq"] for p in posts if p["agent"] == name]
                extra = " ".join("%s=%s" % kv for kv in m.items() if not kv[0].startswith("last_") and kv[0] not in {"wake_claim", "told", "synced_deps", "start", "tested", "delivered", "clipped"})
                print("  @%-14s last post %-5s unread mentions %d  %s" % (name, "#%d" % mine[-1] if mine else "-", len(unread(name)), extra))
            edges = Counter((p["agent"], n) for p in posts for n in p["to"])
            for (a, b), count in edges.most_common():
                print("  @%s -> @%s x%d" % (a, b, count))

        else:
            sys.exit(USAGE)


if __name__ == "__main__":
    try:
        main(sys.argv)
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"board: {error}")
