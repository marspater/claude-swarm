"""How long a run's checks take: each command's limit, order and record, off the `check-result` events of this run and
the project's ledger. Numbers and exit codes alone decide here, never what a check printed."""
import os

from .candidate import FAILING
from .history import ledger_lines
from .journal import events_of
from .metrics import check_costs

LIMIT_FACTOR, LIMIT_FLOOR_S = 2, 300  # a pass at twice the slowest one recorded is a hang; a cold build is not one
NOTICE_FACTOR, NOTICE_FLOOR_S = 1.5, 600
COUNTS = ("passes", "seconds", "slowest", "recovered", "output")


def known_checks(d: str) -> "dict[str, dict[str, int]]":
    """{command: its record} over the project's closed runs and run D so far: COUNTS, and the `runs` it came back in
    (failed, then passed on the same files). A ledger nobody can read leaves this run's own."""
    try:
        name = os.path.basename(os.path.abspath(d))
        past = [record.get("checks") for record in ledger_lines(d)[0] if record["run"] != name]
    except (OSError, ValueError):
        past = []
    known = {}
    for costs in [*(held for held in past if isinstance(held, dict)), check_costs(events_of(d))]:
        commands = costs.get("commands")
        for command, one in (commands.items() if isinstance(commands, dict) else ()):
            if not isinstance(one, dict):
                continue  # a hand wrote the line
            found = {key: one[key] if type(one.get(key)) is int else 0 for key in COUNTS}
            total = known.setdefault(command, {**dict.fromkeys(COUNTS, 0), "runs": 0, "here": 0})
            slowest = max(total["slowest"], found["slowest"])
            for key in COUNTS:
                total[key] += found[key]
            total["slowest"], total["here"] = slowest, found["recovered"]  # this run's own comes last
            total["runs"] += found["recovered"] > 0
    return known


def limit_of(command: str, known: "dict[str, dict[str, int]]", default: float) -> "tuple[float, str]":
    """(seconds COMMAND may take, where that figure is from) when the user set none."""
    slowest = known.get(command, {}).get("slowest")
    return (max(LIMIT_FLOOR_S, LIMIT_FACTOR * slowest), "ledger") if slowest else (default, "default")


def notice_after(commands: "list[str]", known: "dict[str, dict[str, int]]") -> int:
    """The seconds an attempt at COMMANDS may take before the leader is told: over what their passes usually take."""
    usual = sum(one["seconds"] / one["passes"] for one in map(known.get, commands) if one and one["passes"])
    return max(NOTICE_FLOOR_S, round(NOTICE_FACTOR * usual))


def cheap_first(commands: "list[str]", classes: "list[str]", known: "dict[str, dict[str, int]]") -> "list[int]":
    """The places of COMMANDS in the order to run them: the quicker first, within each stretch between two that hold their
    place. Those are a compile (what it builds is for the rest), one known to write in the output folder, and one with no
    pass on record, of which neither is known.
    shortcut: a check that needs what another, no compile, leaves elsewhere is not seen; stop_on_failure=off keeps the plan's order."""
    order, stretch = [], []
    seconds = lambda at: known[commands[at]]["seconds"] / known[commands[at]]["passes"]
    for at, (command, cls) in enumerate(zip(commands, classes)):
        one = known.get(command)
        if cls != "compile" and one and one["passes"] and not one["output"]:
            stretch.append(at)
            continue
        order += [*sorted(stretch, key=seconds), at]
        stretch = []
    return order + sorted(stretch, key=seconds)


def flaky_checks(check: dict, results: "list[dict]", known: "dict[str, dict[str, int]]") -> "list[dict]":
    """The commands that failed on the candidate CHECK is of, now (RESULTS) or before, and are known to come and go: they
    failed and then passed on the same files in two runs, or twice in this one."""
    failed = dict.fromkeys(one.get("command") for one in [*(check.get("failed_before") or []), *results]
                           if one.get("reason") in FAILING)
    return [{"command": command, "runs": known[command]["runs"], "here": known[command]["here"]} for command in failed
            if command in known and (known[command]["runs"] > 1 or known[command]["here"] > 1)]
