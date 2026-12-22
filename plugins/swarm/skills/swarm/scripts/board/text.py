"""What the board reads off a text: mentions, quoted code, questions and shell orders. Knows no run."""
import json
import os
import re

# @name at a word start; an email or a path (a@b.com, pkg/@scope) is not a mention
MENTION = re.compile(r"(?<![A-Za-z0-9_.@/])@([A-Za-z][A-Za-z0-9_-]*)")
# A post's author named as its source: a citing word, the name, then the post's number. Mirrored in hooks/text.ts, whose
# `\b` and case folding are ASCII: so are these ("éper @a #5" cites, "ſee @a #5" does not).
# "and" or a comma only carries a citation on ("per @a #5 and @b #6"): between two addressees it cites nothing.
_CITE = r"@[A-Za-z][A-Za-z0-9_-]*(?:['’]s)?[ \t]*\(?(?:(?:posts?|in)[ \t]+)?#[0-9]+\)?"
CITED = re.compile(r"(?:\b(?:from|per|see|by|in|of|via|cf\.?)[ \t]+|\()%s(?:[ \t]*(?:,|and|&)[ \t]*%s)*" % (_CITE, _CITE), re.IGNORECASE | re.ASCII)
NAME = re.compile(r"[a-z](?:[a-z0-9_-]*[a-z0-9])?")  # ends in a letter or digit: "@name-" in prose is @name
# The first line says what a post is. Mentions before the word stay on that line: a word on line two is prose.
# ASCII word characters, as in MENTION and the pane's mirror: "@José READY" is no report to either.
REPORT_WORD = re.compile(r"^(?:@[\w-]+[ \t,:]*)*(READY|REVISE|BRIEF|SHUTDOWN|FINDING|VERIFIED|NOT (?:PASSED|VERIFIED))\b", re.ASCII)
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


def shown(path):
    """A path as a message names it: one with a control character or a byte that is no UTF-8 is quoted, so it can
    neither break the message nor forge a line of it."""
    name = os.fsdecode(path)
    return name if name.isprintable() else json.dumps(name)


def one_of(value, allowed, what):
    if value not in allowed:
        raise ValueError("%s is one of %s, not %r" % (what, ", ".join(allowed), value))
    return value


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


def mentions(text):
    """The names TEXT mentions outside code. The name as written also reaches a roster made before names had to end
    in a letter or digit. A name that only says whose post is cited ("per @lead #5", "from @novelty (post #6)")
    addresses nobody: seen live, a note to one member that named two others as its sources woke both for nothing."""
    return {form for m in MENTION.findall(CITED.sub(" ", unquoted(text))) for form in (m.lower(), m.lower().rstrip("-_"))}


def body_lines(text):
    """TEXT's lines, broken wherever `str.splitlines` breaks one, a bare CR and U+2028 too: a line set apart only by
    those would print unframed and pass for a post's own head. A text of LF alone splits as `split("\\n")` does."""
    return (text + "\n").splitlines()
