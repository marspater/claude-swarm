// Who coordinates a run with `coordinator=agent`, read off the roster's coordinator entry (board/lease.py writes it): pure.

import { looseWords, QUOTED_CHAR, shellQuote, UNREAD, withoutRedirects, type ParsedBoardCall } from './command'
import type { EngineParts } from './guard'
import type { CoordinatorState, ReturnReason } from './lead'
import type { AttentionItem, Post, Swarm } from '../types'
import { DEFAULT_EFFORT, DEFAULT_MODEL, LATEST, familyOf, sizedEffort } from './models'
import { acceptPolicy, type Roster } from './roster'

/** The agent type that may hold a run's coordinator role. */
export const COORDINATOR_TYPE = 'swarm:coordinator'
export const COORDINATOR = 'coordinator'
/** The user's conversation in such a run: no member, it posts and is asked under this name. */
export const LEAD = 'lead'
// The `notice` of the post that tells the leader an attempt's checks run long (board/journal.py LATE_NOTICE).
export const LATE_NOTICE = 'checks-late'

/** Why a lease ended when a successor is on its way (board/lease.py writes the reason). */
export const ROLLOVER = 'rollover'
/** Why it ended when its agent could not be reached. */
export const UNREACHABLE = 'unreachable'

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
  const had = new Set([...entry.former ?? [], ...(run.closed && entry.id ? [entry.id] : [])])
  return ids.some(id => id !== undefined && had.has(id))
}

export const ROLE_LOST = 'You no longer hold the coordinator\'s role in this Swarm run, so this call was not run. Make no more tool calls: end your turn now, in one line.'
export const ROLE_NOT_HELD = 'This agent does not hold the coordinator\'s role in this Swarm run, so this call was not run: only the leader\'s conversation and Swarm\'s own hooks start a coordinator. End your turn now, in one line.'
export const ROLE_COMMANDS_DENIAL = 'Nothing ran: who coordinates the run is recorded by Swarm\'s hooks alone, never by a board command typed or hidden in one.'
export const POSTS_AS_ITSELF = 'Nothing ran: the coordinator posts under its own name, with the board tool. @lead is the user\'s conversation, and only it writes under that name.'
export const INIT_IS_THE_LEADERS = 'A new run is made by the user\'s conversation, never by this run\'s coordinator.'

// What the leader may still ask of the board while an agent coordinates: the run's own stops, figures and goals, and views that mark nothing.
const LEADER_ACTIONS: readonly string[] = ['post', 'pause', 'resume', 'limit', 'goals', 'show', 'status', 'plan', 'attention', 'export', 'ledger']
export const LEADER_DENIAL = `Nothing ran: an agent coordinates this run, and the team is its to direct. You may post to it (text starting @coordinator), ${LEADER_ACTIONS.slice(1).join(', ')}. The user ends the run with /swarm-kill or /swarm-approve close.`
/** LEADER_DENIAL with what each part of the refused command was, so the allowed ones are sent again in one call. */
export function leaderDenial(parts: EngineParts | undefined): string {
  if (!parts) return LEADER_DENIAL
  const { allowed, refused, unread } = parts
  const list = (said: readonly string[]): string => said.map(part => `\`${part}\``).join(', ')
  return [
    LEADER_DENIAL,
    ...(refused.length ? [`Not yours in this command: ${list(refused)}.`] : []),
    ...(unread.length ? [`Not readable: ${list(unread)}. Type the board script and the run folder in full, not in variables, or use the board tool.`] : []),
    ...(allowed.length ? [`Yours, and allowed when sent without the rest: ${list(allowed)}.`] : []),
  ].join(' ')
}
/** Whether the leader may take board ACTION on NAME: a member's own pause is the coordinator's to set and lift, the run's is not. */
export const leaderMay = (action: string, name = ''): boolean => LEADER_ACTIONS.includes(action) && !((action === 'resume' || action === 'pause') && name)
// The words of a `pause` that offer the user answers: the board takes them out before it reads who is held.
const DECISION_FLAGS: readonly string[] = ['--options=', '--recommend=']
const isDecision = (word: string): boolean => DECISION_FLAGS.some(flag => word.startsWith(flag))
// The @s a name may be typed with. "@parser" → "parser"; "a@b" is unchanged.
// https://regex101.com/?flavor=javascript&regex=%5E%40%2B&flags=gm&testString=%40parser%0Aa%40b
const LEADING_AT = /^@+/
// A member's name (board/text.py NAME). Matches "parser", "release-2"; rejects "parser is stuck", "-x", "a-".
// https://regex101.com/?flavor=javascript&regex=%5E%5Ba-z%5D%28%3F%3A%5Ba-z0-9_-%5D*%5Ba-z0-9%5D%29%3F%24&flags=gm&testString=parser%0Arelease-2%0Aparser%20is%20stuck%0A-x%0Aa-
const MEMBER_NAME = /^[a-z](?:[a-z0-9_-]*[a-z0-9])?$/
/** The member a `pause` of WORDS holds, or '' for a pause of the run: board/budget.py `held_name` (parity `held_names`). */
export function heldName(words: readonly string[], members: Roster): string {
  const word = words.find(one => !isDecision(one)) ?? ''
  const name = word.replace(LEADING_AT, '').toLowerCase()
  return Object.hasOwn(members, name) || (word.startsWith('@') && MEMBER_NAME.test(name)) ? name : ''
}
// What the shell may still turn into another word, or into several, where it is not quoted.
const EXPANDS = `$\`*?[{(~${UNREAD}`
const mayExpand = (word: string): boolean => [...word].some((ch, at, all) => EXPANDS.includes(ch) && all[at - 1] !== QUOTED_CHAR)
/** Whom a `pause` or `resume` typed in Bash names in a run of MEMBERS, '' for the run itself. A word nobody can read before the shell has run it counts as a name. */
function stoppedName(call: ParsedBoardCall, members: Roster): string {
  const words = withoutRedirects(looseWords(call.rest, true)).words.slice(1)
  if (call.action === 'resume') return words.length === 1 && words[0] === '--budget' ? '' : words[0] ?? ''
  const first = words.findIndex(word => !isDecision(word))
  return (first < 0 ? words : words.slice(0, first + 1)).find(mayExpand) ?? heldName(words, members)
}
/** Whether the leader may run a board command typed in Bash in a run of MEMBERS, where a post names its sender. */
export function leaderMayRun(call: ParsedBoardCall, members: Roster = {}): boolean {
  const isStop = call.action === 'pause' || call.action === 'resume'
  return leaderMay(call.action, isStop ? stoppedName(call, members) : call.subarg) && (call.action !== 'post' || call.subarg === LEAD)
}

/** The most characters of one board page the agent that coordinates reads, and of one Bash output. */
export const ROLE_PAGE = 16_000
// Of a clipped output, the share kept from its start: an exit error or a stack trace ends it.
const CLIP_HEAD = 0.5
/** OUTPUT at most LIMIT characters long, its middle left out and said to be. */
export function clipMiddle(output: string, limit: number): string {
  if (output.length <= limit) return output
  const note = `\n[Swarm: ${output.length - limit} or more characters are left out here. Narrow the command, or read the part you need from a file.]\n`
  const room = Math.max(0, limit - note.length)
  const start = Math.ceil(room * CLIP_HEAD)
  return `${output.slice(0, start)}${note}${output.slice(output.length - (room - start))}`
}

/**
 * How the agent that holds the role stands to its last wake: `open` for another one, `waiting` while one is on its way,
 * `unanswered` once a delivered one has started no turn for QUIET ms, `lost` once ATTEMPTS sends or deliveries came to nothing.
 */
export type Reach = 'open' | 'waiting' | 'unanswered' | 'lost'
export function reachOf(entry: Roster[string] | undefined, now: number, attempts: number, quiet: number): Reach {
  const claim = entry?.wake_claim
  if (claim && claim.until * 1000 > now) return 'waiting'
  if (claim && claim.attempts >= attempts) return 'lost'
  const told = entry?.told
  if (!told) return 'open'
  if (now - told.at * 1000 < quiet) return 'waiting'
  return told.times >= attempts ? 'lost' : 'unanswered'
}

/** An agent's statuses while a turn of its runs. `waiting` is one whose turn ended while members it started still run: at rest. */
export const AGENT_BUSY: ReadonlySet<string> = new Set(['running', 'pending'])
// Why a coordinator lost the run, in the pane's words: one whose successor could not be started was replaced by nobody.
const RETURNED: Readonly<Record<string, ReturnReason>> = { [UNREACHABLE]: 'unreachable', 'start-failed': 'replaced' }
const FILED = 'filed'
/**
 * Where the coordinator of a run made with `coordinator=agent` stands, for the pane: off the roster's coordinator ENTRY
 * and the STATUS the host gives its agent, and nothing else. One that took no step yet holds no context (`held`).
 */
export function standingOf(entry: Pick<Roster[string], 'id' | 'revoked' | 'handing' | 'former' | 'told' | 'held'> | undefined, status: string | undefined): CoordinatorState {
  if (!entry?.id) {
    if (entry?.revoked === ROLLOVER) return { kind: 'changing', ...(entry.handing && { hasNotes: entry.handing === FILED }) }
    if (entry?.revoked || entry?.former?.length) return { kind: 'returned', why: RETURNED[entry.revoked ?? ''] ?? 'unknown' }
    return { kind: 'unstarted' }
  }
  if (entry.handing) return { kind: 'handing-over' }
  const isBusy = status !== undefined && AGENT_BUSY.has(status)
  // A wake sent a second time, and still no turn: the first started none. `told` stands until a turn of its ends.
  if (!isBusy && (entry.told?.times ?? 0) > 1) return { kind: 'unanswered' }
  if (entry.held === undefined) return { kind: entry.former?.length ? 'succeeding' : 'starting' }
  return { kind: isBusy ? 'working' : 'waiting' }
}

/** Opens the kind of every item that waits on the person. */
export const LEAD_ITEM = 'lead-'
/**
 * What a led RUN's Attention tab adds to the board's own items, for the person: what waits on them, and a run that came
 * back to its leader. Drawn by the pane alone: the hooks decide on the board's items, never on these.
 */
export function leadItems(run: Pick<Swarm, 'lead' | 'isClosed' | 'readyToAccept' | 'policy' | 'milestones' | 'milestoneBoundary' | 'posts' | 'landed' | 'finished' | 'members'>): AttentionItem[] {
  if (!run.lead || run.isClosed) return []
  const item = (kind: string, member = LEAD, seq = 0): AttentionItem => ({ kind: `${LEAD_ITEM}${kind}`, member, seq, text: '' })
  const { state } = run.lead
  const closed = run.posts.findLast(post => post.approval?.what === 'close')
  const isLanded = run.policy?.close === 'user' && awaitsClose(run)
  return [
    ...(state.kind === 'returned' ? [item(state.why)] : []),
    ...(run.readyToAccept && acceptPolicy({ policy: run.policy, milestones: run.milestones, milestone_boundary: run.milestoneBoundary }) === 'user' ? [item('accept')] : []),
    ...(isLanded ? [item('close', LEAD, closed?.seq)] : []),
    ...openAsks(run.posts).map(post => item('question', post.agent, post.seq)),
  ]
}

/** Whether a member of the team is at work; the coordinator's own turn is none of theirs. */
export const isTeamWorking = (run: Pick<Swarm, 'members'>): boolean => run.members.some(one => one.role !== COORDINATOR && one.status === 'working')

/**
 * Whether the run's work is over, landed or with nothing to land, and nothing asked for since is under way: `final` and
 * `finished` are the board's word on it, and a member at work shows by its agent alone. Read off the board's `landed`,
 * since a shared candidate's commit puts no post on the board (seen 2026-12-24: nobody was told); off the approval post
 * where a board has no `landed`.
 */
export const awaitsClose = (run: Pick<Swarm, 'landed' | 'finished' | 'posts' | 'members'>): boolean =>
  run.landed === undefined ? run.posts.some(post => post.approval?.what === 'close') : (run.landed?.final === true || run.finished !== undefined) && !isTeamWorking(run)

/** The posts that tell the leader the checks of CANDIDATE, which run now, take long. */
export const lateChecks = (posts: readonly Post[], candidate: string | undefined): readonly Post[] =>
  posts.filter(post => candidate !== undefined && post.notice === LATE_NOTICE && post.candidate === candidate && post.to.includes(LEAD))
/** The questions put to the leader that no later post of its own cites, oldest first. */
export const openAsks = (posts: readonly Post[]): readonly Post[] => posts.filter(post => post.ask === true && post.to.includes(LEAD) &&
  !posts.some(answer => answer.agent === LEAD && answer.seq > post.seq && answer.re?.includes(post.seq)))

// A restart cost 74k (seen live: 26k for the handover turn, 48k until its successor held 46k and rested). The board counts a read at a
// tenth: at 120k a fresh one saves 0.1 * (120k - 46k) = 7.4k a step, so it pays within ten steps, about three wakes; at 70k it takes 31.
/** What the coordinator's agent may hold before a fresh one takes its place, at rest and with no candidate about to land. */
export const RESTART_AT = 120_000
/** What the hooks ask of an agent that holds HELD, in the one turn it gets for it. */
export const handoffAsk = (held: string): string => 'Swarm: Hand over now\n' +
  `Your context is at ${held}, so a fresh coordinator takes your place when this turn ends, whether or not you leave a record. ` +
  'Call the board tool\'s handover with name "coordinator" and dead_ends: at most three entries of what was tried and why it failed. Start nothing new. ' +
  'Then end your turn with what you were about to do next, and each decision the board does not show: those words are kept in the record.'

// The kinds of member the hooks start themselves. Specialists are the coordinator's: resumed by its SendMessage they keep their board tool.
const HOOK_STARTED: readonly string[] = ['worker', 'verifier']
/**
 * Whether the hooks may start NAME themselves, off the roster alone: a worker on its type's own model, or a verifier, or
 * the worker the engine registered by a handover, on the family the roster names; on its type's own effort and in a
 * shared checkout, and never a writer with no paths=. As board.py `hooks_start` (parity `hooks_start`), which also reads the policy, the
 * run's limits and, for a verifier, the candidate.
 */
export function hooksStart(members: Roster, name: string): boolean {
  const member = Object.hasOwn(members, name) ? members[name] : undefined
  const kind = member?.profile || member?.role || 'worker'
  if (!member || !HOOK_STARTED.includes(kind) || member.consult === '1' || member.paused) return false
  if (kind === 'worker' && member.writes !== '0' && !member.paths?.split(',').some(Boolean)) return false
  if ((member.effort || sizedEffort(kind, member.size)) !== DEFAULT_EFFORT[kind]) return false
  const everyone = Object.values(members)
  const own = familyOf(DEFAULT_MODEL[kind] ?? '')
  const model = member.model || own
  const isAnyFamily = kind === 'verifier' || everyone.some(one => one.handed_over && one.replaced_by === name)
  if (isAnyFamily ? !Object.hasOwn(LATEST, model) : model !== own) return false
  return everyone.some(one => (one.profile || one.role || 'worker') === 'worker' && one.isolated === '0') && !everyone.some(one => one.isolated === '1')
}

/** What a member of the hooks' own is started with: the coordinator's prompt word for word (agents/coordinator.md, step 4). */
export const workerPrompt = (name: string, title: string, scripts: string, dir: string): string =>
  `You are @${name} in the swarm "${title}".\nYour brief is on the board. Start with: python3 ${shellQuote(`${scripts}/board.py`)} ${shellQuote(dir)} read ${name}`

/** What a list of agents says of one, as far as a start of the hooks' own reads it. */
interface ListedAgent { readonly id: string; readonly description: string; readonly spawnedBy?: string; readonly model?: string }
/**
 * Which agents a start of the hooks' own made, and whether it is the one asked for: a single agent, on the very model.
 * ANSWER's id names it; without one it is what LISTED holds under the MARK that ends the description of that start alone.
 */
export function startedWorker(answer: { readonly model: string; readonly agentId?: string }, listed: readonly ListedAgent[],
  want: { readonly mark: string; readonly plugin: string; readonly model: string }): { readonly ids: readonly string[]; readonly model: string; readonly isRight: boolean } {
  const isMine = (agent: ListedAgent): boolean => answer.agentId ? agent.id === answer.agentId
    : agent.spawnedBy === want.plugin && agent.description.endsWith(want.mark)
  const mine = listed.filter(isMine)
  const ids = answer.agentId ? [answer.agentId] : mine.map(agent => agent.id)
  const model = mine[0]?.model ?? answer.model
  // A host may set a prefix or a suffix around the id: "us.anthropic.claude-sonnet-5-6-v1".
  return { ids, model, isRight: ids.length === 1 && Boolean(want.model) && model.toLowerCase().includes(want.model.toLowerCase()) }
}

/** The first message of a coordinator the hooks start in another's place: the lines the leader's own start gives, the leader's words, and the RECORD's path if one was filed. */
export function successorPrompt(run: { readonly dir: string; readonly project: string; readonly scripts: string; readonly limits?: Readonly<Record<string, string>> }, posts: readonly Post[], record: string): string {
  const said = posts.filter(post => post.agent === LEAD)
  const charter = said.findLast(post => post.brief === COORDINATOR)
  const later = said.filter(post => post !== charter && post.seq > (charter?.seq ?? 0)).map(post => `#${post.seq}`)
  const limits = Object.entries(run.limits ?? {}).map(([name, value]) => `${name}=${value}`).join(', ')
  const dir = shellQuote(run.dir)
  return [
    `Run folder: ${run.dir}`, `Project: ${run.project}`, `BOARD: python3 ${shellQuote(`${run.scripts}/board.py`)} ${dir}`, `VERIFY: python3 ${shellQuote(`${run.scripts}/verify.py`)} ${dir} ${shellQuote(run.project)}`,
    '', 'You succeed an earlier coordinator of this run: its team is at work, so register, brief and start nobody twice.',
    record ? `Its handoff record: ${record}. Read that first.` : 'It left no handoff record.',
    ...(later.length ? [`The leader's later posts to it, which stand: ${later.join(', ')}. Read them with show.`] : []),
    // A change may have gone out in a wake that nobody received, so they are said as they stand now.
    ...(limits ? [`The run's limits now: ${limits}.`] : []),
    'Then read the board: the board tool\'s read, attention included.',
    '', charter ? `The charter, post #${charter.seq}, as the leader wrote it:\n\n${charter.text}` : 'The board holds no charter: ask @lead for it before anything else.',
  ].join('\n')
}
