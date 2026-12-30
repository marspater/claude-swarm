// What a coordinator turn did, read off the calls that ran in it: pure, read by register.tsx for its
// `coordinator-turn` event. A call is named `board <action>`, `verify <action>`, or a tool's own name.

/**
 * The actions that act on the run: they change its state, or write a file into its folder (`export` writes the
 * summary). A turn that ran one of them is `decided` (tests/parity.json `decided_actions`). Reading the board
 * (`status`, `read`, `show`, `plan`, `attention`, `tail`, `wake`, `locate`, `restore`, `agent-run`, `stats`, and
 * `goals` with nothing to change, named `goals-read`) acts on nothing, so a turn that only read is honestly `noop`.
 */
export const DECIDED_ACTIONS = Object.freeze({
  board: Object.freeze(['init', 'member', 'limit', 'replace', 'confirm', 'pause', 'resume', 'retry', 'close', 'kill', 'prune', 'bind', 'post', 'grant', 'handover', 'milestone', 'checks', 'export', 'goals']),
  verify: Object.freeze(['prepare', 'accept', 'commit', 'merge']),
} as const)
/** The calls that only pass work on: a turn with one and no decision is `relayed` (tests/parity.json `relayed_actions`). */
export const RELAYED_ACTIONS = Object.freeze({
  board: Object.freeze(['dispatch']),
  tools: Object.freeze(['SendMessage', 'Agent']),
} as const)

export type TurnOutcome = 'decided' | 'relayed' | 'noop'

const DECIDED: ReadonlySet<string> = new Set([
  ...DECIDED_ACTIONS.board.map(action => `board ${action}`),
  ...DECIDED_ACTIONS.verify.map(action => `verify ${action}`),
])
const RELAYED: ReadonlySet<string> = new Set([...RELAYED_ACTIONS.board.map(action => `board ${action}`), ...RELAYED_ACTIONS.tools])

/** What a turn did, from the names of the calls that ran in it. */
export function turnOutcome(calls: Iterable<string>): TurnOutcome {
  const ran = [...calls]
  if (ran.some(call => DECIDED.has(call))) return 'decided'
  return ran.some(call => RELAYED.has(call)) ? 'relayed' : 'noop'
}

/** This many coordinating turns in a row that decided and relayed nothing pause the run for the user. */
export const IDLE_TURNS = 3
// The turns that count toward it neither way. The user started one, and a question to the coordinator is no loop; a
// pause's own turn only tells the user of it.
const UNCOUNTED_WAKES: ReadonlySet<string> = new Set(['pause'])
const USER_WAKE = 'user'
/** The idle turns in a row after one that WAKE started and that came to OUTCOME, BEFORE of them standing before it. */
export function idleTurns(before: number, wake: string, outcome: TurnOutcome): number {
  if (UNCOUNTED_WAKES.has(wake)) return before
  return outcome === 'noop' && wake !== USER_WAKE ? before + 1 : 0
}

// The most distinct calls an event names, and the longest name: the event's detail stays far under the board's 4,000 characters.
const ACTIONS_KEPT = 24
const NAME_CHARS = 32

/**
 * The calls a turn ran, each named once with its count; bounded, so a turn of many calls still logs. Names that are
 * one once cut to their length are one entry, their counts summed.
 */
export function turnActions(calls: ReadonlyMap<string, number>): Record<string, number> {
  const kept = [...calls].slice(0, ACTIONS_KEPT).reduce((summed, [name, count]) => {
    const key = name.slice(0, NAME_CHARS)
    return summed.set(key, (summed.get(key) ?? 0) + count)
  }, new Map<string, number>())
  return Object.fromEntries(kept)
}
