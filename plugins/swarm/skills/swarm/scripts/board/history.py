"""The ledger across a project's runs: one line for each run that closed (`<project>/.swarm/ledger.jsonl`)."""
import json
import os
import re
import sys
import time
from collections import Counter

from .journal import COORDINATOR, STAMP, SWARM_DIR, events_of
from .metrics import run_stats
from .posts import rejected
from .roster import successor
from .store import load

LEDGER_FILE = "ledger.jsonl"
RULES_KEPT = 30  # refusals differ without end once a text names something no mask knows: the most frequent are kept
# What a refusal says of this one call, masked so that the same refusal of two calls counts as one rule: quoted text,
# a @name, a path, a number. "@w may not write "src/a.ts"" and "@v may not write "b"" both give "@… may not write …";
# "Unknown board action." is left as it is.
# https://regex101.com/?flavor=python&regex=%22%5B%5E%22%5D%2A%22%7C%60%5B%5E%60%5D%2A%60%7C%28%3F%3C%21%5Cw%29%40%5B%5Cw.-%5D%2B%7C%5B%5Cw.~%24-%5D%2A%2F%5B%5Cw.%2F~%24-%5D%2B%7C%23%3F%5Cb%5Cd%5B%5Cd%2C.%5D%2A%5Cb&flags=g&testString=%40w%20may%20not%20write%20%22src%2Fa.ts%22%0A%40v%20may%20not%20write%20%22b%22%0AUnknown%20board%20action.
PARTICULARS = re.compile(r"""\"[^\"]*\"|`[^`]*`|(?<!\w)@[\w.-]+|[\w.~$-]*/[\w./~$-]+|#?\b\d[\d,.]*\b""")


def swarm_folder(d: str) -> str:
    """The project's `.swarm` that holds run folder D, archived or not; D itself when it is that folder."""
    folder = os.path.abspath(d)
    while os.path.basename(folder) != SWARM_DIR and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    if os.path.basename(folder) != SWARM_DIR:
        raise ValueError("%s is in no %s folder" % (d, SWARM_DIR))
    return folder


def plugin_version() -> str:
    """The version of the plugin this file belongs to, "unknown" where its manifest cannot be read."""
    root = os.path.abspath(__file__)
    for _ in range(5):  # board, scripts, swarm, skills, the plugin
        root = os.path.dirname(root)
    try:
        with open(os.path.join(root, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            return str(json.load(f)["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown"


def refusal_rule(why: str) -> str:
    """WHY, a refusal's first line, without what it says of the one call it refused."""
    return PARTICULARS.sub(lambda held: "@…" if held[0].startswith("@") else "…", why)[:160]


def run_record(d: str) -> dict:
    """The ledger's line for the run in D, from its files as they stand."""
    state, posts = load(d, repair=False)
    members, figures, sent_back = state["members"], run_stats(d), Counter()
    for post in posts:
        if post.get("outcome") == "fail":  # by the piece's last holder, so that a replacement continues its count
            sent_back.update({successor(name, members) for name in rejected(post)} - {COORDINATOR})
    refused = Counter((str(entry.get("tool", "")), refusal_rule(str(entry.get("why", ""))))
                      for entry in events_of(d) if entry["kind"] == "refused")
    return {
        "run": os.path.basename(os.path.abspath(d)), "closed_at": time.strftime(STAMP), "version": plugin_version(),
        **{key: figures[key] for key in (
            "status", "elapsed_seconds", "tokens", "roles", "members", "candidates", "failed_verdicts", "ceiling_stops",
            "causes", "gate_failures", "check_failures")},
        "sent_back": dict(sent_back),
        "refused": [{"tool": tool, "rule": rule, "count": count}
                    for (tool, rule), count in refused.most_common(RULES_KEPT)],
    }


def record_run(d: str) -> None:
    """Append the run in D, closed and saved by the caller, to the project's ledger. The caller holds the run's lock.
    The run is over whatever happens here: a line that cannot be written is told of, never the reason a close fails."""
    try:
        line = json.dumps(run_record(d), ensure_ascii=False)
        handle = os.open(os.path.join(swarm_folder(d), LEDGER_FILE),
                         os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o644)
        with os.fdopen(handle, "a", encoding="utf-8") as f:
            f.write("\n" + line + "\n")  # on a line of its own even after a write a crash cut short, as in `event`
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print("note: the run is closed, but %s holds no line for it: %s" % (LEDGER_FILE, error), file=sys.stderr)
