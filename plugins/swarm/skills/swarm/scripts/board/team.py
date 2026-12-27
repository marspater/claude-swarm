"""Who handles and knows what in a run, from the roster, the posts' fields and the files its members touched: never from a
post's words."""
import hashlib
import json
import os
import time

from common import path_covers

from .handover import handover_due, is_spent, record_of, seen_as
from .journal import COORDINATOR, event, run_file, stamp_of
from .posts import ledger
from .roster import claims, handlers, successor
from .slices import notes_path
from .text import shown

TOUCHED_FILE = "touched.jsonl"  # one line for each file a member read or changed, appended by the hooks as it happens
TOUCHED_BYTES = 2_000_000  # shortcut: a full index takes no more lines, so later reads go unnamed; rotate it when a run hits it
TOUCHES = ("read", "edit")  # a file read whole, changed
ROW_PATHS = 6  # the most paths of one kind a row names
ROW_HEAD = "The team, by what each has. Ask one about its files, by name with @, before you read them yourself (`who` has more):"
SPENT_HEAD = "These can answer nothing more, so ask them nothing. What each left is in the record its line names, a post by the board tool's show action (seq: <n>):"
ROW_HEADS = (ROW_HEAD, SPENT_HEAD)  # each followed by its rows, a line each
SPENT = ("context spent", "retired")  # what `seen_as` says of a member that can answer nothing more
ASKS_IN_A_ROW = 3  # the questions two members may put to each other with no READY and no edit between


def add_touch(d: str, fields: dict) -> None:
    """Append one line of the hooks' to the index: FIELDS are the member, the path from the project folder and how."""
    name, path, how = (str(fields.get(key, "")) for key in ("member", "path", "how"))
    file = run_file(d, TOUCHED_FILE)
    if (how not in TOUCHES or not name or not path or len(path) > 400 or os.path.isabs(path) or ".." in path.split("/")
            or not os.path.isdir(d) or os.path.islink(file) or (os.path.exists(file) and os.path.getsize(file) > TOUCHED_BYTES)):
        return
    with open(file, "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": fields["time"], "member": name, "how": how, "path": path}) + "\n")


def touched(d: str) -> "dict[str, dict[str, dict[str, str]]]":
    """{member: {how: {path: when last}}} of the index, a line cut short left out."""
    found = {}
    try:
        with open(run_file(d, TOUCHED_FILE), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return found
    for line in lines:
        try:
            entry = json.loads(line)
            found.setdefault(entry["member"], {}).setdefault(entry["how"], {})[entry["path"]] = entry["time"]
        except (ValueError, KeyError, TypeError):
            continue
    return found


def findings_at(state: dict, posts: list) -> "dict[str, list[str]]":
    """{path: ["F1 (open)", "F2"]} for every finding placed on a file."""
    standing, placed = ledger(state, posts), {}
    for post in posts:
        for one in post.get("raised") or []:
            if one.get("path") and one.get("id"):
                placed[one["id"]] = one["path"]
    found = {}
    for name, path in placed.items():
        found.setdefault(path, []).append(name + (" (open)" if standing.get(name, {}).get("open") else ""))
    return found


def some(paths: "list[str]") -> str:
    return ", ".join(shown(path) for path in paths[:ROW_PATHS]) + (
        " and %d more" % (len(paths) - ROW_PATHS) if len(paths) > ROW_PATHS else "")


def team_rows(d: str, state: dict, posts: list) -> "dict[str, tuple[str, str]]":
    """{name: (its state, the rest of its row)} for every member that owns, changed or read something. A verifier has
    none: nobody asks it about work it is to judge."""
    index, placed, found = touched(d), findings_at(state, posts), {}
    for name, member in state["members"].items():
        if name == COORDINATOR or member.get("role") == "verifier":
            continue
        mine, own = index.get(name, {}), claims(member)
        changed = [path for path in mine.get("edit", {}) if path not in own]
        before = [path for path in member.get("handled", []) if path not in own and path not in changed]
        read = [path for path in mine.get("read", {}) if path not in changed and path not in before and not any(path_covers(one, path) for one in own)]
        ids = [one for path, those in placed.items() if any(path_covers(claim, path) for claim in [*own, *before, *changed]) for one in those]
        said = [part for part in (
            shown(member["owns"])[:120] if member.get("owns") else "",
            "paths " + some(own) + (" lines " + member["lines"] if member.get("lines") else "") if own else "",
            "handled before " + some(before) if before else "",
            "changed " + some(changed) if changed else "",
            "read in full " + some(read) if read else "",
            "findings " + ", ".join(ids[:ROW_PATHS]) if ids else "",
            "notes: `who @%s`" % name if os.path.isfile(notes_path(d, name)) else "",
        ) if part]
        # Retired with nothing written: nobody to ask, and nothing to read.
        if not said or (is_spent(state, posts, name) and "its record: none" in record_of(d, state, posts, name)):
            continue
        seen = seen_as(state, posts, name)
        if seen in SPENT:
            said.append(record_of(d, state, posts, name))
        found[name] = (seen, "; ".join(said))
    return found


def said_rows(rows: "dict[str, tuple[str, str]]") -> str:
    """ROWS of `team_rows` as a brief and `who` print them: whom to ask first, then who can answer nothing more. The names
    stand without `@`: a mention would wake every one of them."""
    lines = []
    for head, is_gone in zip(ROW_HEADS, (False, True)):
        those = ["- %s (%s): %s" % (name, seen, said) for name, (seen, said) in rows.items() if (seen in SPENT) == is_gone]
        lines += [head, *those] if those else []
    return "\n".join(lines)


def team_lines(d: str, state: dict, posts: list, readers: "list[str]") -> "tuple[dict[str, str], str]":
    """(the mark of each row, the rows a brief for READERS says): those none of them was told as they stand, their own left
    out for a single reader. A row is told again only when it changed, never for a member's state alone."""
    marks, rows = {}, {}
    before = [told if isinstance(told, dict) else {} for told in (state["members"][name].get("owners_told") for name in readers)]
    for name, (seen, said) in team_rows(d, state, posts).items():
        if [name] == readers:
            continue
        marks[name] = hashlib.sha256(said.encode()).hexdigest()[:8]
        if any(told.get(name) != marks[name] for told in before):
            rows[name] = (seen, said)
    return marks, said_rows(rows)


def who_handled(d: str, state: dict, posts: list, path: str) -> str:
    """The line `who` prints for PATH: each member that handled it, by name, with its state, who else read it in full, and
    the findings on it."""
    index, members = touched(d), state["members"]
    can_ask = [name for name, member in members.items() if name != COORDINATOR and member.get("role") != "verifier"]

    def told(name):
        return "@%s (%s%s)" % (name, seen_as(state, posts, name), "; " + record_of(d, state, posts, name) if is_spent(state, posts, name) else "")

    held = [name for name, _ in handlers(members, path)]
    held += [name for name in can_ask if name not in held and any(path_covers(path, one) for one in index.get(name, {}).get("edit", {}))]
    read = [name for name in can_ask if name not in held and path in index.get(name, {}).get("read", {})]
    ids = [one for at, those in findings_at(state, posts).items() if path_covers(path, at) for one in those]
    return "%s: %s%s%s" % (path, ", ".join(map(told, held)) or "no member handled it",
                           "; read in full by " + ", ".join(map(told, read)) if read else "", "; findings " + ", ".join(ids) if ids else "")


def has_context(state: dict, posts: list, name: str) -> bool:
    """Whether NAME, on call, would do more work itself: neither spent nor due to hand its piece to a fresh member as soon
    as it is briefed, which would read everything again whoever got the work."""
    member = state["members"][name]
    if member.get("on_call") != "1" or not member.get("id") or is_spent(state, posts, name):
        return False
    briefed = {key: value for key, value in member.items() if key not in ("on_call", "milestone_held")}
    # Judged with the brief on the board, unanswered: until then its landed READY counts, which holds a hand-over back.
    brief = {"seq": len(posts) + 1, "agent": COORDINATOR, "to": [name], "text": "", "ask": True}
    return not handover_due({**state, "members": {**state["members"], name: briefed}}, [*posts, brief], name, time.time())


def cold_removal(state: dict, posts: list, name: str, why: str) -> str:
    """Why @NAME may not be retired or replaced: on call it costs nothing, and what it read goes with it. "" when it may,
    as with WHY."""
    if why or state.get("closed") or not has_context(state, posts, name):
        return ""
    return ("@%s is on call, at no cost and with context to spare: retired, what it read is lost and the next one reads it all again. "
            "Give it the work, post --brief=%s --ask, or leave it on call. To remove it, add takeover='<why>', which the run records" % (name, name))


def cold_takeover(d: str, state: dict, posts: list, name: str, paths: "list[str]", why: str) -> "tuple[str, str]":
    """(why @NAME may not be given PATHS, what the coordinator is told when it may). A member on call that handled one and
    has context to spare knows it already: a new owner reads it all again, unless WHY says what makes that worth it. One
    that can answer nothing more holds nothing back, and its record is named."""
    held, asks, gone = {}, {}, {}
    for path in paths:
        for other, known in handlers(state["members"], path):
            if other == name or successor(other, state["members"]) == name:
                continue
            if is_spent(state, posts, other):
                gone.setdefault(other, []).append(path)
            elif known == "on call":  # one that would only hand the work on holds nothing back, and still answers
                (held if has_context(state, posts, other) else asks).setdefault(other, []).append(path)
    if held and not why:
        return "; ".join("@%s handled %s and is on call with context to spare: give it the work, post --brief=%s --ask, and it has "
                         "its paths back" % (other, some(those), other) for other, those in held.items()) + (
            ". To have @%s read it all again, add takeover='<why>', which the run records" % name), ""
    said = ["note: @%s takes over %s from @%s, on call: have it ask @%s" % (name, some(those), other, other) for other, those in {**held, **asks}.items()]
    said += ["note: @%s handled %s and can answer nothing more; %s" % (other, some(those), record_of(d, state, posts, other))
             for other, those in gone.items() if "its record: none" not in record_of(d, state, posts, other)]
    return "", "\n".join(said)


def record_takeover(d: str, state: dict, name: str, paths: "list[str]", why: str, removed: str = "") -> None:
    """Keep in the run's log that the coordinator gave PATHS to @NAME over the members on call that handled them, or took
    REMOVED off the team."""
    over = sorted({other for path in paths for other, known in handlers(state["members"], path) if other != name and known == "on call"}
                  | ({removed} if removed else set()))
    if over and why:
        event(d, "takeover", member=name, paths=paths, over=over, why=why)


def circling(d: str, posts: list, asker: str, asked: str) -> "list[int]":
    """The questions @ASKER and @ASKED put to each other since either last reported READY or changed a file, or since one of
    them last went to the coordinator to settle (`settles`), when they are at their limit; else []."""
    pair, index = {asker, asked}, touched(d)
    since = max((post["seq"] for post in posts if (post["agent"] in pair and post.get("kind") == "ready") or sorted(pair) in post.get("settles", [])), default=0)
    edited = max((stamp_of(when) or 0 for name in pair for when in index.get(name, {}).get("edit", {}).values()), default=0)
    seqs = [post["seq"] for post in posts if post["seq"] > since and post.get("ask") and post["agent"] in pair
            and pair - {post["agent"]} <= set(post["to"]) and (stamp_of(post.get("time", "")) or 0) >= edited]
    return seqs if len(seqs) >= ASKS_IN_A_ROW else []
