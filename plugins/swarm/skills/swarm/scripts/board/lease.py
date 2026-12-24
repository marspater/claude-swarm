"""Who coordinates a run with `coordinator=agent`: one agent at a time, by the lease on the roster's coordinator entry."""
from .journal import COORDINATOR, LEAD
from .roster import AGENT_STATE, policy_of

# Why a lease ended: its agent could not be reached, it hands over to a successor, or that successor did not start.
UNREACHABLE, ROLLOVER, START_FAILED = REVOKED = ("unreachable", "rollover", "start-failed")
# How far a holder's handoff is (`handing`): asked for its record, or filed it. Gone with the lease its successor takes.
ASKED, FILED = "asked", "filed"


def led_by_agent(state: dict) -> bool:
    """Whether STATE's run is coordinated by an agent of its own, the user's conversation being its leader."""
    return policy_of(state)["coordinator"] == "agent"


def take(state: dict, address: str, expected: str) -> bool:
    """Gives the lease to the agent at ADDRESS, if EXPECTED still names who holds it ("" for nobody). False when that
    agent holds it already. A revoked address never gets it back: its calls are refused from the revocation on."""
    members = state["members"]
    entry = members[COORDINATOR]
    if not led_by_agent(state):
        raise ValueError("the coordinator is the conversation itself: this run was not made with coordinator=agent")
    if address in entry.get("former", []):
        raise ValueError("that agent no longer holds the coordinator's role")
    if not address or any(c.isspace() for c in address) or any(
            name != COORDINATOR and member.get("id") == address for name, member in members.items()):
        raise ValueError("agent addresses must be nonempty and unique within the run, including retired members")
    if entry.get("id") == address:
        return False
    if entry.get("id", "") != expected or entry.get("id"):
        raise ValueError("another agent holds the coordinator's role: it is revoked first")
    for key in (*AGENT_STATE, "revoked", "refusal", "handing", "dead_ends"):
        entry.pop(key, None)
    entry["id"] = address
    return True


def ask_record(state: dict, address: str) -> bool:
    """Marks that the holder at ADDRESS is asked for its handoff record. False when it was before: it is asked once."""
    entry = state["members"][COORDINATOR]
    if not address or entry.get("id") != address:
        raise ValueError("that agent does not hold the coordinator's role")
    if entry.get("handing"):
        return False
    entry["handing"] = ASKED
    return True


def revoke(state: dict, address: str, why: str, refusal: str = "") -> bool:
    """Takes the lease from the agent at ADDRESS and keeps the address, so its calls are refused. Asked again with
    nobody in its place, only the reason changes (a rollover whose successor did not start, and the REFUSAL its start
    met: words for a person, which nothing decides on). True when STATE changed."""
    entry = state["members"][COORDINATOR]
    if why not in REVOKED:
        raise ValueError("revoke takes an agent address and why: %s" % ", ".join(REVOKED))
    former = entry.get("former", [])
    if address and entry.get("id") == address:
        for key in (*AGENT_STATE, "id"):
            entry.pop(key, None)
        entry["former"] = [*former, address]
    elif address not in former:
        raise ValueError("that agent does not hold the coordinator's role")
    elif entry.get("id") or entry.get("revoked") == why:
        return False
    entry["revoked"] = why
    entry.pop("refusal", None)
    if refusal:
        entry["refusal"] = refusal
    return True


def leads(state: dict, name: str) -> bool:
    """Whether NAME is the leader's own in STATE's run, which no member or group takes."""
    return name.lstrip("@").lower() == LEAD and led_by_agent(state)
