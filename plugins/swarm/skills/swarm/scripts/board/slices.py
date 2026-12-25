"""What a member reads instead of a long document, and the notes it leaves: files of its own in the run folder."""
import hashlib
import os
import re

from common import atomic_write

from .journal import run_file
from .text import shown

SLICE_FLAG = "--slice="
SLICE_USAGE = "--slice takes a document and what to take from it, as --slice=AUDIT.md:B7,B10 or --slice=AUDIT.md:L40-95"
NOTE_LIMIT = 12000
# A run of lines. Matches "L40-95" -> ("40", "95"); rejects "40-95" and "L40".
# https://regex101.com/?flavor=python&regex=L%28%5Cd%2B%29-%28%5Cd%2B%29&flags=gm&testString=L40-95%0A40-95%0AL40
LINES = re.compile(r"L(\d+)-(\d+)")
# A Markdown heading. Matches "## B7 Seek" -> ("##"); rejects "#tag" and "    # code".
# https://regex101.com/?flavor=python&regex=%20%7B0%2C3%7D%28%23%7B1%2C6%7D%29%28%3F%3A%5Cs%7C%24%29&flags=gm&testString=%23%23%20B7%20Seek%0A%23tag%0A%20%20%20%20%23%20code
HEADING = re.compile(r" {0,3}(#{1,6})(?:\s|$)")
# A code fence. Matches "```py" and "~~~"; rejects "``x``".
# https://regex101.com/?flavor=python&regex=%5Cs%2A%28%60%7B3%2C%7D%7C~%7B3%2C%7D%29&flags=gm&testString=%60%60%60py%0A~~~%0A%60%60x%60%60
FENCE = re.compile(r"\s*(`{3,}|~{3,})")
# A list item. Matches "  - B7: x" -> ("  ") and "3. x" -> (""); rejects "-x" and "3.5 s".
# https://regex101.com/?flavor=python&regex=%28%5Cs%2A%29%28%3F%3A%5B-%2A%2B%5D%7C%5Cd%2B%5B.%29%5D%29%5Cs&flags=gm&testString=%20%20-%20B7%3A%20x%0A3.%20x%0A-x%0A3.5%20s
ITEM = re.compile(r"(\s*)(?:[-*+]|\d+[.)])\s")


def headings(lines: "list[str]") -> "dict[int, int]":
    """{index: level} of the headings of LINES, those inside a code fence left out."""
    found, fence = {}, ""
    for at, line in enumerate(lines):
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence):
                fence = ""
        elif mark:
            fence = mark[1]
        else:
            head = HEADING.match(line)
            if head:
                found[at] = len(head[1])
    return found


def block(lines: "list[str]", heads: "dict[int, int]", at: int) -> "tuple[int, int]":
    """[start, end) of what line AT belongs to: a heading's whole section, a table row, a list item with what is indented
    under it, or a paragraph."""
    if at in heads:
        return at, next((other for other in sorted(heads) if other > at and heads[other] <= heads[at]), len(lines))
    if lines[at].lstrip().startswith("|"):
        return at, at + 1
    start = at
    while start and lines[start - 1].strip() and start - 1 not in heads and not ITEM.match(lines[start]):
        start -= 1
    item = ITEM.match(lines[start])
    end = at + 1
    while end < len(lines) and end not in heads:
        line = lines[end]
        if item:  # its own indented lines, and a blank one only between them
            deeper = len(line) - len(line.lstrip()) > len(item[1])
            follows = end + 1 < len(lines) and len(lines[end + 1]) - len(lines[end + 1].lstrip()) > len(item[1])
            if not (deeper if line.strip() else follows):
                break
        elif not line.strip() or ITEM.match(line):
            break
        end += 1
    return start, end


def table_head(lines: "list[str]", at: int) -> "list[int]":
    """The first two lines of the table row AT is in: its column names and the rule under them."""
    first = at
    while first and lines[first - 1].lstrip().startswith("|"):
        first -= 1
    return [one for one in (first, first + 1) if one < at]


def extract(text: str, keys: "list[str]") -> "list[int]":
    """The indexes of the lines of TEXT that KEYS name: `L40-95` those lines, any other key every block a line holding it as
    a whole word is in. Raises ValueError for a key that names nothing."""
    lines = text.split("\n")
    heads, wanted = headings(lines), set()
    for key in keys:
        ranged = LINES.fullmatch(key)
        if ranged:
            first, last = int(ranged[1]), int(ranged[2])
            if not 1 <= first <= last <= len(lines):
                raise ValueError("%s is outside its %d lines" % (key, len(lines)))
            wanted.update(range(first - 1, last))
            continue
        # KEY as a word of its own. For B7: matches "B7: seek" and "(B7)"; rejects "B70" and "AB7".
        # https://regex101.com/?flavor=python&regex=%28%3F%3C%21%5Cw%29B7%28%3F%21%5Cw%29&flags=gm&testString=B7%3A%20seek%0A%28B7%29%0AB70%0AAB7
        word = re.compile(r"(?<!\w)%s(?!\w)" % re.escape(key))
        found = [at for at, line in enumerate(lines) if word.search(line)]
        if not found:
            raise ValueError("it holds no %s" % shown(key))
        for at in found:
            wanted.update(range(*block(lines, heads, at)))
            if at not in heads and lines[at].lstrip().startswith("|"):
                wanted.update(table_head(lines, at))
    return sorted(wanted)


def spans(indexes: "list[int]") -> "list[tuple[int, int]]":
    """The runs of consecutive numbers in the sorted INDEXES, as (first, last)."""
    runs = []
    for at in indexes:
        if runs and runs[-1][1] == at - 1:
            runs[-1] = (runs[-1][0], at)
        else:
            runs.append((at, at))
    return runs


def own_folder(d: str, name: str) -> str:
    """The folder NAME in run folder D, made when there is none."""
    folder = run_file(d, name)
    os.makedirs(folder, exist_ok=True)
    if os.path.islink(folder):  # members can write in the run folder: a link there would send the file anywhere
        raise OSError("%s in the run folder is a link" % name)
    return folder


def write_slice(d: str, flag: str) -> "tuple[str, str]":
    """Write the parts of a document that FLAG (`DOC:KEY[,KEY]`) names to a file in the run folder's `context`, and return
    (the document's real path, the line that tells a brief's reader of it). A relative DOC is in the project and stays in
    it; an absolute one may be anywhere. Raises ValueError or OSError."""
    named, _, typed = flag.rpartition(":")
    keys = [key.strip() for key in typed.split(",") if key.strip()]
    if not named or not keys or any(ord(char) < 32 for char in flag):
        raise ValueError(SLICE_USAGE)
    home = os.path.realpath(os.path.dirname(os.path.dirname(os.path.abspath(d))))
    document = os.path.realpath(os.path.join(home, named))
    if not os.path.isabs(named) and not document.startswith(home + os.sep):
        raise ValueError("%s is outside the project: name it by its absolute path" % shown(named))
    with open(document, encoding="utf-8", errors="replace") as f:
        text = f.read()
    lines = text.split("\n")
    try:
        taken = extract(text, keys)
    except ValueError as error:
        raise ValueError("%s: %s" % (shown(named), error)) from error
    parts = ["Lines %d-%d of %s:\n%s" % (first + 1, last + 1, document, "\n".join(lines[first:last + 1]))
             for first, last in spans(taken)]
    body = "\n\n".join(parts) + "\n"
    # Beside the members' reports kept as <name>.md. Named by what it holds: a document edited later gives a file of its own, and a brief already posted keeps its text.
    path = os.path.join(own_folder(d, "context"), "slice-%s.md" % hashlib.sha256(body.encode()).hexdigest()[:16])
    atomic_write(path, body)
    return document, "Your part of %s (%s) is in %s: %d of its %d lines. Read that file, not the document." % (
        document, ", ".join(keys), path, len(taken), len(lines))


def notes_path(d: str, name: str) -> str:
    """Where @NAME's notes are kept under run folder D."""
    return os.path.join(os.path.realpath(d), "notes", name + ".md")


def add_note(d: str, name: str, text: str) -> str:
    """Add TEXT to @NAME's notes and return the line that says where it is."""
    folder = own_folder(d, "notes")
    path = os.path.join(folder, name + ".md")
    if os.path.islink(path):
        raise OSError("%s is a link" % path)
    before = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            before = f.read()
    atomic_write(path, before + text + "\n\n")
    first = before.count("\n") + 1
    return "noted in %s, lines %d-%d. Cite those lines in your report instead of repeating them." % (
        path, first, first + text.count("\n"))


def notes_line(d: str, name: str) -> str:
    """What a successor's brief says of @NAME's notes, or '' when it left none."""
    path = notes_path(d, name)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            count = f.read().count("\n")
    except OSError:
        return ""
    return " Its notes are in %s (%d lines): read them before any file they cover." % (path, count)
