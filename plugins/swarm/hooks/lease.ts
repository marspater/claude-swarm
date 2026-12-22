// Who coordinates a run with `coordinator=agent`, read off the roster's coordinator entry (board/lease.py writes it): pure.

import type { ParsedBoardCall } from './command'
import type { Roster } from './roster'

/** The agent type that may hold a run's coordinator role. */
export const COORDINATOR_TYPE = 'swarm:coordinator'
export const COORDINATOR = 'coordinator'
/** The user's conversation in such a run: no member, it posts and is asked under this name. */
export const LEAD = 'lead'

/** The part of a cached roster this reads. */
interface LeasedRun {
  readonly closed: boolean
  readonly policy?: { readonly coordinator?: string }
  readonly members: Roster
}

/** Whether RUN is open and made for an agent to coordinate, held by one or not. */
export const isAgentLed = (run: LeasedRun | undefined): boolean => run?.closed === false && run.policy?.coordinator === 'agent'
/** The address of the agent that coordinates RUN; undefined while its conversation does, as in every closed run. */
export const holderOf = (run: LeasedRun | undefined): string | undefined => run?.closed === false ? run.members[COORDINATOR]?.id || undefined : undefined
/** Whether an agent known by IDS had RUN's coordinator role and has it no more: revoked, or the run closed. */
export function lostRole(run: LeasedRun | undefined, ids: readonly (string | undefined)[]): boolean {
  const entry = run?.members[COORDINATOR]
  if (!run || !entry) return false
  const had = [...entry.former ?? [], ...(run.closed && entry.id ? [entry.id] : [])]
  return ids.some(id => id !== undefined && had.includes(id))
}

export const ROLE_LOST = 'You no longer hold the coordinator\'s role in this Swarm run, so this call was not run. Make no more tool calls: end your turn now, in one line.'
export const ROLE_NOT_HELD = 'This agent does not hold the coordinator\'s role in this Swarm run, so this call was not run: only the leader\'s conversation and Swarm\'s own hooks start a coordinator. End your turn now, in one line.'
export const ROLE_COMMANDS_DENIAL = 'Nothing ran: who coordinates the run is recorded by Swarm\'s hooks alone, never by a board command typed or hidden in one.'
export const INIT_IS_THE_LEADERS = 'A new run is made by the user\'s conversation, never by this run\'s coordinator.'

// What the leader may still ask of the board while an agent coordinates: the run's own stops and figures, and views that mark nothing.
const LEADER_ACTIONS: readonly string[] = ['post', 'pause', 'resume', 'limit', 'show', 'status', 'plan', 'attention', 'export']
export const LEADER_DENIAL = `Nothing ran: an agent coordinates this run, and the team is its to direct. You may post to it (text starting @coordinator), ${LEADER_ACTIONS.slice(1).join(', ')}. The user ends the run with /swarm-kill or /swarm-approve close.`
/** Whether the leader may take board ACTION on NAME: a member's own pause is the coordinator's to lift, the run's is not. */
export const leaderMay = (action: string, name = ''): boolean => LEADER_ACTIONS.includes(action) && !(action === 'resume' && name)
/** The same of a board command typed in Bash, where a post names its sender. */
export const leaderMayRun = (call: ParsedBoardCall): boolean => leaderMay(call.action, call.subarg) && (call.action !== 'post' || call.subarg === LEAD)
