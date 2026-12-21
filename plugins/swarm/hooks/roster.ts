// The roster and the board as the pane reads them: who is on the team, what each member is doing,
// and the posts. Pure: nothing here touches the engine, so all of it is tested directly.
import type { AgentInfo } from 'claude-code'

import type { AttentionItem, CandidateCheck, CheckState, FindingAnswer, Member, Milestone, MilestoneBoundary, Policy, Post, PostKind, Ruling, Swarm, VerdictOutcome } from '../types'
import { earlierEdgesOf } from './graph'
import { ANSWER_STATUSES, KIND_WORDS, OUTCOME_WORDS, RULINGS, clean, mentions, verdictOf } from './text'

export { mentions }

// ponytail: keeps the newest 300 posts; page through board.jsonl if a swarm outgrows that
export const KEPT = 300

export type BudgetState = {
  limits?: Record<string, string>
  usage?: { tokens?: Record<string, number> }
}

// A roster is a file anyone may have edited: a budget that is no positive number is no budget, and a count that is
// none adds nothing, so neither can halt a run or keep one from halting.
const positive = (value: unknown) => {
  const n = typeof value === 'string' && value.trim() !== '' ? Number(value) : value
  return typeof n === 'number' && Number.isFinite(n) && n > 0 ? n : 0
}

// The board's check states, and the two in which the checks still work: no terminal state is written yet.
export const CHECK_STATES = Object.freeze(['queued', 'running', 'green', 'code-failure', 'timeout', 'infrastructure'] as const satisfies readonly CheckState[])
const CHECKS_WORKING: ReadonlySet<CheckState> = new Set(['queued', 'running'])
// The pane's words for each check state: the board's own state words stay in its records.
const CHECK_WORDS = {
  queued: 'queued', running: 'running', green: 'passed', 'code-failure': 'failed', timeout: 'timed out', infrastructure: 'could not run',
} as const satisfies Record<CheckState, string>
const SECONDS_PER_MINUTE = 60
const SECONDS_PER_HOUR = 3600
const isCheckState = (value: unknown): value is CheckState => (CHECK_STATES as readonly unknown[]).includes(value)
const seconds = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null
const cleanOrNull = (value: unknown): string | null => typeof value === 'string' ? clean(value) : null

/** `attention --json`'s `check`, kept only in its own shape: no known state, candidate or token is none. */
export function checkOf(value: unknown): CandidateCheck | null {
  if (!isRecord(value) || !isCheckState(value.state) || typeof value.candidate !== 'string' || typeof value.token !== 'string') return null
  return {
    candidate: clean(value.candidate),
    token: clean(value.token),
    state: value.state,
    queued: seconds(value.queued) ?? 0,
    started: seconds(value.started),
    finished: seconds(value.finished),
    reason: cleanOrNull(value.reason),
    class: cleanOrNull(value.class),
    tries: seconds(value.tries) ?? 1,
  }
}

export const LEGACY_POLICY: Policy = {
  wake_on_ready: 'on',
  wake_on_turn_end: 'on',
  wake_on_note: 'on',
  auto_grant: 'off',
  protected: '',
  accept: 'coordinator',
  close: 'coordinator',
  handover: 'off',
  auto_handover: 'off',
  context_cap: '',
  milestone_compact: 'off',
  compact_at: '',
}

const onOff = (val: unknown, fallback: 'on' | 'off'): 'on' | 'off' =>
  val === 'on' || val === 'off' ? val : fallback

const approvalMode = (val: unknown, fallback: Policy['accept']): Policy['accept'] =>
  val === 'user' || val === 'coordinator' || val === 'preapproved' ? val : fallback

// A token-count policy key's value: five to seven digits with no leading zero, else '' for none (board.py TOKEN_POLICY).
// https://regex101.com/?flavor=javascript&regex=%5E%5B1-9%5D%5Cd%7B4%2C6%7D%24&flags=gm&testString=100000%0A099999%0A1234
const POLICY_TOKENS = /^[1-9]\d{4,6}$/
// The lowest `compact_at` a run may name (board.py COMPACT_FLOOR): a coordinator holds more than this straight after a
// compaction, so a lower trigger would owe a new one at every turn end.
const COMPACT_FLOOR = 50_000
// The lowest token count any of those keys may name: the floor of the digits themselves, which is context_cap's own
// minimum and what a lower compact_at is measured against (board.py token_policy_value).
const TOKEN_MIN = 10_000
/** A token key's value when it reads as a count of at least FLOOR, else '' for none (board.py `policy_value`). */
const tokenPolicy = (val: unknown, floor = TOKEN_MIN): string =>
  typeof val === 'string' && POLICY_TOKENS.test(val) && Number(val) >= floor ? val : ''

/** Fill missing or invalid policy keys with legacy defaults and clear context_cap unless handover is on and valid. */
export function normalizePolicy(raw?: Partial<Policy>): Policy {
  const handover = onOff(raw?.handover, LEGACY_POLICY.handover ?? 'off')
  const cap = handover === 'on' ? tokenPolicy(raw?.context_cap) : LEGACY_POLICY.context_cap ?? ''
  const result: Policy = {
    wake_on_ready: onOff(raw?.wake_on_ready, LEGACY_POLICY.wake_on_ready),
    wake_on_turn_end: onOff(raw?.wake_on_turn_end, LEGACY_POLICY.wake_on_turn_end),
    wake_on_note: onOff(raw?.wake_on_note, LEGACY_POLICY.wake_on_note),
    auto_grant: onOff(raw?.auto_grant, LEGACY_POLICY.auto_grant),
    protected: typeof raw?.protected === 'string' ? raw.protected : LEGACY_POLICY.protected,
    accept: approvalMode(raw?.accept, LEGACY_POLICY.accept),
    close: approvalMode(raw?.close, LEGACY_POLICY.close),
    handover,
    // The successor's whole context is the handover record, so a run without one hands nothing over.
    auto_handover: handover === 'on' ? onOff(raw?.auto_handover, LEGACY_POLICY.auto_handover ?? 'off') : 'off',
    context_cap: cap,
    milestone_compact: onOff(raw?.milestone_compact, LEGACY_POLICY.milestone_compact ?? 'off'),
    compact_at: tokenPolicy(raw?.compact_at, COMPACT_FLOOR),
  }
  if (raw?.detached_checks !== undefined) result.detached_checks = onOff(raw.detached_checks, 'off')
  if (raw?.gate !== undefined) result.gate = onOff(raw.gate, 'off')
  return result
}

const ACCEPT_ORDER: Readonly<Record<Policy['accept'], number>> = { user: 0, coordinator: 1, preapproved: 2 }

/** Stricter of policy.accept and the active milestone's accept. Mirrors board.py accept_policy. */
export function acceptPolicy(state: {
  policy?: Partial<Pick<Policy, 'accept'>>
  milestones?: readonly Milestone[]
  milestone_boundary?: MilestoneBoundary | null
}): Policy['accept'] {
  const rawBase = state.policy?.accept
  const base: Policy['accept'] = rawBase === 'user' || rawBase === 'coordinator' || rawBase === 'preapproved' ? rawBase : 'coordinator'
  const milestones = state.milestones ?? []
  const active = state.milestone_boundary?.accepted
    ? milestones.find(m => m.name === state.milestone_boundary?.accepted)
    : milestones.find(m => m.stage === 'started')
  const mAccept = active?.accept
  if (mAccept && mAccept in ACCEPT_ORDER && ACCEPT_ORDER[mAccept] < ACCEPT_ORDER[base]) return mAccept
  return base
}

/**
 * How many replacements back a member is, mirroring board.py `member_generation` (tests/parity.json `generations`):
 * 0 for one started under its own name, one more for each `replace` that made it a successor, and 0 for a roster
 * written before 0.8.0, which has no such field.
 */
export function memberGeneration(member: { generation?: unknown }): number {
  const generation = member.generation
  return typeof generation === 'number' && Number.isInteger(generation) && generation >= 0 ? generation : 0
}

/**
 * Whether waking MEMBER at NOW found its prompt cache gone, mirroring board.py `cold_wake` (tests/parity.json
 * `cold_wakes`): its last charged step is further back than the cache's TTL, so the context it holds is read again
 * whole. Read off the member record alone, never the run's debug log. A roster from before 0.8.0 has no
 * `last_step_at`, and a member that never stepped has no cache of its own to lose: neither is a cold wake.
 */
export function coldWake(member: { last_step_at?: unknown }, now: number): boolean {
  const last = member.last_step_at
  if (typeof last !== 'number' || !Number.isInteger(last) || last < 1) return false
  return now - last > CACHE_TTL_SECONDS
}

/** Tokens spent since M started. */
export const milestoneUsed = (state: BudgetState, m: Milestone): number =>
  Math.max(0, tokensUsed(state.usage?.tokens) - (m.spent_at_start ?? 0))

/**
 * Why a paused run stays paused, in the order the board's `resume` refuses one: `boundary` (it waits at a milestone
 * boundary), `milestone-budget` (the started milestone spent its own budget), `budget` (the run spent its own), else
 * `other`, which `resume` lifts. Read off `paused_by` and the budgets, never the pause's words; undefined when not paused.
 */
export type PauseCause = NonNullable<Swarm['pauseCause']>
export function pauseCause(state: BudgetState & { readonly paused?: unknown; readonly paused_by?: unknown; readonly milestones?: unknown }): PauseCause | undefined {
  if (!state.paused) return undefined
  if (state.paused_by === 'milestone-boundary') return 'boundary'
  const started = Array.isArray(state.milestones)
    ? (state.milestones as unknown[]).filter(isRecord).find(m => m.stage === 'started' && typeof m.budget === 'number' && m.budget > 0) as Milestone | undefined
    : undefined
  if (started?.budget && milestoneUsed(state, started) >= started.budget) return 'milestone-budget'
  const budget = budgetOf(state)
  return budget && tokensUsed(state.usage?.tokens) >= budget ? 'budget' : 'other'
}

/** Token ceiling for KIND under optional CAP, or undefined. Mirrors board.py context_stop. */
export function contextStop(kind: string, cap?: number): number | undefined {
  // A verifier stops where the read-only specialists do (200k, measured: verifier peak context is 213,370 at the p50
  // over 19 runs, and a 100k stop cuts four passes of five mid-flight). Its exit is a blocked verdict or a hand-back,
  // and a cap set for writers' handovers does not lower it: a pass spends more than a writer's ceiling.
  if (kind === 'verifier') return CONTEXT_STOP
  const stops: number[] = []
  if (READ_ONLY_KINDS.has(kind)) stops.push(CONTEXT_STOP)
  if (typeof cap === 'number' && Number.isFinite(cap) && cap > 0) stops.push(cap)
  return stops.length > 0 ? Math.min(...stops) : undefined
}
const READ_ONLY_KINDS: ReadonlySet<string> = new Set(['explorer', 'architect', 'investigator'])

export type WakeOccasion =
  | { on: 'post'; post: Pick<Post, 'agent' | 'to' | 'ask' | 'kind' | 'outcome' | 'handback' | 'uncovered' | 'check' | 'route' | 'approval' | 'granted' | 'notice' | 'owes_prepare' | 'partial' | 'milestone' | 'rejects' | 'findings' | 'raised' | 'raisedUnreadable' | 'rulings' | 'rulingsUnreadable' | 'mode' | 'reason' | 'succession'>; consult: boolean; ceiling?: boolean;
    /** A milestone started: a plan standing to route a rejected worker's rework (attention's `plan`). */
    plan?: boolean;
    /** A member registered in this post's author's place that can take a turn, and that the post reached: who carries
     * what it leaves uncovered (board.py's occasion field, from `ready_successor`). */
    successor?: boolean;
    /** Every worker this verdict rejects can be woken with it (board.py `rejects_ready`): the verdict is their own wake. */
    rejects_ready?: boolean;
    policy: Policy }
  | { on: 'turn-end'; status: string; handback: boolean; policy: Policy }
  | { on: 'unstarted'; policy: Policy }
  | { on: 'idle' }
  | { on: 'pause' }
  | { on: 'closed'; closed_by: string | null }

type PostOccasion = Extract<WakeOccasion, { on: 'post' }>

// The causes a rejected worker's own change explains (board.py OWN_WORK_CAUSES): a verdict over these only is that
// worker's to fix.
const OWN_WORK = ['compile', 'unit', 'hygiene', 'review'] as const
type OwnWorkCause = (typeof OWN_WORK)[number]
const OWN_WORK_CAUSES: ReadonlySet<string> = new Set(OWN_WORK)
const isOwnWorkCause = (value: unknown): value is OwnWorkCause => typeof value === 'string' && OWN_WORK_CAUSES.has(value)

// The rules a post's own flags settle, in board.py's order; undefined when none of them does.
// A check the start commit fails belongs to no worker and wakes nobody. One the board routed to its owner is that
// owner's wake only while the owner can take it (board.py post_wake reads `rejects_ready`, the rule fail_owned states
// on the verdict side): a paused, held or exhausted owner cannot, and the coordinator takes the failure.
function flaggedWake(post: PostOccasion['post'], rejectsReady: boolean | undefined): string | null | undefined {
  if (post.approval) return 'approval'
  if (post.milestone) return 'milestone'
  if (post.check) {
    if (post.route === 'failing-before' || (post.route === 'one-owner' && rejectsReady === true)) return null
    return post.route ? 'route' : 'check'
  }
  if (post.ask === true) return post.granted === true ? null : 'unread'
  if (post.ask === undefined || post.notice) return 'unread'
  return undefined
}

function readyWake({ post, consult, ceiling, policy, successor }: PostOccasion): string | null {
  if (ceiling || consult || post.owes_prepare === true) return 'unread'
  // A run that asked to be woken on every READY is woken on this one too (board.py ready_wake).
  if (policy.wake_on_ready === 'on') return 'unread'
  const uncovered = Array.isArray(post.uncovered) && post.uncovered.length > 0
  // A piece a successor the post addressed holds starts nobody here: that member can take a turn and carries it. With
  // none, an uncovered piece nobody else would pick up is the coordinator's.
  if (uncovered) return successor === true ? null : 'unread'
  return null
}

// A full PASS of an isolated candidate under a preapproved accept lands without a turn, so it wakes nobody; a shared
// one leaves its commit owed, and the coordinator's turn is what commits it (board.py outcome_wake).
function outcomeWake(post: PostOccasion['post'], occasion: PostOccasion): string | null {
  if (post.outcome === 'pass' && occasion.policy.accept === 'preapproved' && post.partial !== true
    && post.mode === 'isolated') return null
  if (post.outcome === 'fail' && failOwned(post, occasion.plan, occasion.rejects_ready)) return null
  // A verifier that stopped at its ceiling and whose successor the board registered: the slot carries the review, so
  // a turn here would only relay it. A second cap on one candidate registers none and wakes, as any other blocked one.
  if (post.outcome === 'blocked' && post.reason === 'ceiling' && post.succession === true) return null
  return 'unread'
}

/**
 * Whether POST is a FAIL every finding of which belongs to a worker it rejects and addressed: those workers were woken
 * with the verdict itself, so the coordinator has nothing to decide and a turn would only relay it. Mirrors board.py
 * fail_owned, and fails closed: anything it cannot read as owned wakes the coordinator.
 */
export function failOwned(post: PostOccasion['post'], plan: boolean | undefined, rejectsReady: boolean | undefined): boolean {
  const rejects = post.rejects ?? []
  const raised = post.raised ?? []
  const named = post.to ?? []
  if (!plan || rejects.length === 0 || raised.length === 0) return false
  if (!rejects.every(name => named.includes(name))) return false
  // An entry no record could be read from leaves the FAIL unreadable as a whole, as the board reads it.
  if (post.raisedUnreadable === true) return false
  // Every finding must name a cause a rejected worker's own change explains; a seam, an integration, a design or a
  // spec miss is not one worker's to settle (board.py OWN_WORK_CAUSES).
  // An entry that is no record is no owned finding either (board.py fail_owned's `isinstance`), and reading its
  // `cause` would throw where the board wakes.
  if (!raised.every(entry => isRecord(entry) && isOwnWorkCause(entry.cause))) return false
  // A verdict nobody can act on is no wake: waking the rejected worker is the whole of its arrival only when that
  // worker can take a turn (board.py fail_owned).
  if (rejectsReady !== true) return false
  // A rulings field nobody could read as a mapping is read as open, as the board reads it: fail closed. The marker
  // survives parsing (`postFields`), so a malformed field is never read as a verdict that named no ruling.
  if (post.rulingsUnreadable === true) return false
  if (post.rulings === undefined) return true  // a verdict that named no ruling has none open
  return !Object.values(post.rulings).includes('open')
}

function postWake(occasion: PostOccasion): string | null {
  const { post, policy } = occasion
  if (!post.to.includes('coordinator')) return null
  const flagged = flaggedWake(post, occasion.rejects_ready)
  if (flagged !== undefined) return flagged
  if (post.outcome) return outcomeWake(post, occasion)
  if (post.handback === true) return occasion.ceiling || policy.wake_on_turn_end === 'on' ? 'unread' : null
  if (post.kind === 'ready') return readyWake(occasion)
  if (post.kind === 'revise') return policy.wake_on_ready === 'on' ? 'unread' : null
  if (post.kind === 'finding') return 'unread'
  if (post.kind === 'grant') return null
  return policy.wake_on_note === 'on' ? 'unread' : null
}

function turnEndWake(occasion: Extract<WakeOccasion, { on: 'turn-end' }>): string | null {
  if (occasion.policy.wake_on_turn_end === 'on' || occasion.status !== 'completed') return 'member'
  return occasion.handback ? 'member' : null
}

/** How many failed deliveries a member's wake claim takes before `claim` refuses it (board.py `WAKE_ATTEMPTS`). */
const WAKE_ATTEMPTS = 3

/** No member's agent can be started, the answer for a caller that reads no scheduling state (board.py `startable`). */
const NONE_STARTABLE: ReadonlySet<string> = new Set()

/**
 * Whether MEMBER can be given another step now (board.py `can_receive_turn`). A member that never started is no route
 * until the engine can start it — NAME in STARTABLE, which is the board's own `unstarted` attention items, from
 * `runnable` — since nothing would run on a wake delivered there. One already running keeps taking turns.
 */
function canReceiveTurn(name: string, member: Roster[string] | undefined, startable: ReadonlySet<string>): boolean {
  if (member === undefined) return false
  if (member.killed || member.ceiling || member.paused || member.milestone_held === '1') return false
  if (!member.id && !startable.has(name)) return false
  // Told `WAKE_ATTEMPTS` times with what it was told still unread: the wake reaches nothing, whatever its agent id
  // says (board.py ignored). The claim ledger is the hooks' own count of refusals, this one the engine's deliveries.
  const told = member.told
  if (told !== undefined && told.times >= WAKE_ATTEMPTS && told.seq > member.last_read_seq) return false
  const attempts = member.wake_claim?.attempts
  return (typeof attempts === 'number' ? attempts : 0) < WAKE_ATTEMPTS
}

/**
 * Whether a wake for NAME's piece reaches somebody else (board.py `available_to_act`): the member registered in its
 * place, when there is one, and only while that one can receive a turn. NAME itself never qualifies — a member that
 * ended its turn is addressed by nothing — so this is the occasion's `successor` field: which READY leaves the
 * coordinator asleep. `rejectsWakeable` adds the member itself, since a verdict does address it.
 */
export function availableToAct(name: string, members: Roster, startable: ReadonlySet<string> = NONE_STARTABLE): boolean {
  const owner = pieceOwner(name, members)
  return owner !== undefined && canReceiveTurn(owner, members[owner], startable)
}

/** The member registered in NAME's place, or undefined when nothing replaced it (board.py `successor`). */
function pieceOwner(name: string, members: Roster): string | undefined {
  const seen = new Set<string>()
  let at = name
  for (let next = members[at]?.replaced_by; members[at]?.killed && next && !seen.has(at); next = members[at]?.replaced_by) {
    seen.add(at)
    at = next
  }
  return at === name ? undefined : at
}

/**
 * Whether a READY's uncovered piece is carried without a decision (board.py `ready_successor`): the member registered
 * in the author's place can take a turn, and the post reached it. A READY names the coordinator and nothing else, so a
 * successor the post never addressed may not know the piece exists.
 */
export function readyReachesSuccessor(post: { readonly agent: string; readonly to: readonly string[] }, members: Roster,
                                       startable: ReadonlySet<string> = NONE_STARTABLE): boolean {
  const owner = pieceOwner(post.agent, members)
  return owner !== undefined && post.to.includes(owner) && canReceiveTurn(owner, members[owner], startable)
}

/**
 * Whether every worker POST rejects can be woken with it (board.py `rejects_ready`), fail-closed: a name the roster
 * does not hold wakes the coordinator.
 */
export function rejectsWakeable(post: { readonly rejects?: readonly string[] }, members: Roster,
                                  startable: ReadonlySet<string> = NONE_STARTABLE): boolean {
  const rejects = post.rejects ?? []
  return rejects.length > 0 && rejects.every(name => {
    const member = members[name]
    // Addressed to the worker, so delivery to it is a route: it or its successor can take the turn.
    return member !== undefined && (canReceiveTurn(name, member, startable) || availableToAct(name, members, startable))
  })
}

/** Whether OCCASION wakes the coordinator, and under what trigger, or null. Mirrors board.py wakes_coordinator. */
export function wakesCoordinator(occasion: WakeOccasion): string | null {
  if (occasion.on === 'post') return postWake(occasion)
  if (occasion.on === 'turn-end') return turnEndWake(occasion)
  if (occasion.on === 'unstarted') return occasion.policy.wake_on_ready === 'off' ? 'spawn' : null
  if (occasion.on === 'idle') return 'idle'
  if (occasion.on === 'pause') return 'pause'
  if (occasion.on === 'closed') return occasion.closed_by === 'engine' ? 'approval' : null
  return null
}

// Attention items `idleComplete` may see and still call a run done: the items that ask nothing of anyone, which are the
// two that only tell of a state and the coordinator's own review of a report already on the board (board.py
// ASKS_NOTHING). A review item is advisory, and `attention()` appends one for every member whose latest post is a
// FINDING with no later post clearing it, so reading the plan's "no non-INFORMATIONAL item" literally would leave this
// false on the very run it was written from.
const ASKS_NOTHING: ReadonlySet<string> = new Set(['spend', 'heavy', 'review'])
// The post kinds that hold a member's report in its own words, and the heading a hand-back written before 0.4.12 is
// known by, that board holding no `ask` field (board.py REPORT_KINDS, which own_report, open_gaps and idle_complete
// all read a member's newest statement through).
const REPORT_KINDS: ReadonlySet<string> = new Set(['finding', 'ready', 'revise'])
const HANDBACK_MARK = 'HAND-BACK'

/** A roster entry as `idleComplete` reads it, each field kept only in its own shape. */
type IdleMember = { readonly role?: string; readonly profile?: string; readonly writes?: string; readonly consult?: string;
  readonly killed?: string | boolean | number; readonly ceiling?: string; readonly replaced_by?: string;
  readonly assigned_at?: number }

/** A post as `idleComplete` reads it. */
type IdlePost = Pick<Post, 'seq' | 'agent' | 'to' | 'kind' | 'handback' | 'ask' | 'text' | 'uncovered' | 're'>

const textOf = (value: unknown): string | undefined => typeof value === 'string' ? value : undefined
// A roster flag as both sides read it, board.py's `not member.get(key)`: a hand-edited roster says `true` where the
// board writes `"1"`, and either is the flag set (or, for `0` and `false`, not set).
const flagOf = (value: unknown): string | boolean | number | undefined =>
  typeof value === 'string' || typeof value === 'boolean' || typeof value === 'number' ? value : undefined
// The number a member's assignment last changed after, or undefined for none: a whole positive number, that and no
// other shape (board.py assignment_start). A hand edit writes `3.0`, which is the board's 3; anything else there is
// malformed and reads as no assignment at all rather than as a different boundary.
const assignedAt = (value: unknown): number | undefined =>
  typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : undefined
const idleMemberOf = (value: unknown): IdleMember | undefined => isRecord(value)
  ? { role: textOf(value.role), profile: textOf(value.profile), writes: textOf(value.writes), consult: textOf(value.consult),
    killed: flagOf(value.killed), ceiling: textOf(value.ceiling), replaced_by: textOf(value.replaced_by),
    assigned_at: assignedAt(value.assigned_at) }
  : undefined

/** Whether MEMBER is an active writer, whose paths= keep every other member out: board.py `writes`. */
const isWriter = (member: IdleMember): boolean =>
  member.role === 'worker' && !member.killed && member.writes !== '0' && member.consult !== '1' &&
  !READ_ONLY_KINDS.has(member.profile || member.role || 'worker')

/** Whether STATE is at a milestone boundary, or still has a milestone started or planned: board.py has_pending_milestones. */
const hasPendingMilestones = (state: { readonly milestone_boundary?: MilestoneBoundary | null; readonly milestones?: readonly Milestone[] }): boolean =>
  Boolean(state.milestone_boundary) || (state.milestones ?? []).some(milestone => milestone.stage === 'started' || milestone.stage === 'planned')

/** Whether POST is a member's closing words, posted on the board: its `handback` field, or its heading on a board that has no `ask`. */
const isHandback = (post: IdlePost): boolean =>
  post.ask === undefined ? post.text.slice(0, 80).includes(HANDBACK_MARK) : post.handback === true

/** Whether POST holds a report or closing words of its own: the kinds own_report reads, or a hand-back. */
const isStatement = (post: IdlePost): boolean => (post.kind !== undefined && REPORT_KINDS.has(post.kind)) || isHandback(post)

/** POSTS since MEMBER's assignment last changed, as board.py assigned reads them. */
const assignedTo = (member: IdleMember, posts: readonly IdlePost[]): readonly IdlePost[] => {
  const start = member.assigned_at
  return start === undefined ? posts : posts.filter(post => post.seq > start)
}

/** Whether a statement left nothing out: its `uncovered` field is present and empty. */
const coversAll = (post: IdlePost | undefined): boolean => Array.isArray(post?.uncovered) && post.uncovered.length === 0

/**
 * The ceiling scopes still open that no coordinator post has answered since, as board.py unaddressed_gaps reads them: a
 * member that stopped at the context ceiling leaving `uncovered` items, with no successor down its `replaced_by`
 * chain that covered them, keeps the run from being done until the coordinator answers that statement, by naming the
 * member or the post. An answered gap is no reason to keep a run awake: the coordinator is steering it.
 */
const hasUnaddressedGap = (members: Readonly<Record<string, IdleMember>>, posts: readonly IdlePost[]): boolean =>
  openGapStatements(members, posts).some(({ name, member, seq }) => {
    // A gap with a statement of its own is answered by a `re` naming it or by a post naming the member. A
    // statement-less one has no number of its own to reply to: `answerBoundary` is only the time it must come after,
    // and the post that boundary lands on may belong to another member, so a reply to that one answers that member and
    // not this gap (2026-12-20: `re=[2]` cleared @ab's gap by answering @cd).
    const boundary = seq ?? answerBoundary(member, posts, name)
    return !posts.some(post => post.agent === 'coordinator' && post.seq > boundary &&
      (post.to.includes(name) || (seq !== undefined && (post.re ?? []).includes(seq))))
  })

/** Each ceiling scope nobody covered: the member, and the number of the statement it left the work at, if one. */
const openGapStatements = (members: Readonly<Record<string, IdleMember>>, posts: readonly IdlePost[]): readonly { readonly name: string; readonly member: IdleMember; readonly seq: number | undefined }[] =>
  Object.entries(members).flatMap(([name, member]) => {
    if (!member.ceiling || coveredBy(members, posts, name)) return []
    return [{ name, member, seq: newestStatement(member, posts.filter(post => post.agent === name))?.seq }]
  })

/**
 * The number a coordinator's answer to NAME's statement-less gap must come after: NAME's newest post on MEMBER's
 * current assignment, else the change of assignment itself (board.py answer_boundary). A member that says nothing
 * about the scope has no statement to answer, so the word that set the scope answers nothing either: only a
 * coordinator post after the change is it steering this scope. A time bound only, never a post number to reply to:
 * the newest post at the change may be another member's.
 */
const answerBoundary = (member: IdleMember, posts: readonly IdlePost[], name: string): number =>
  assignedTo(member, posts.filter(post => post.agent === name))
    .reduce((last, post) => Math.max(last, post.seq), member.assigned_at ?? 0)

/** MEMBER's newest statement on its current assignment: what says whether its scope is finished. */
const newestStatement = (member: IdleMember, mine: readonly IdlePost[]): IdlePost | undefined =>
  assignedTo(member, mine).findLast(isStatement)

/** Whether NAME, or a successor down its `replaced_by` chain, left nothing out at the ceiling: board.py open_gaps. */
const coveredBy = (members: Readonly<Record<string, IdleMember>>, posts: readonly IdlePost[], at: string): boolean => {
  const seen = new Set<string>()
  let name = at
  while (!seen.has(name) && members[name] !== undefined) {
    seen.add(name)
    const member = members[name]
    if (member !== undefined && coversAll(newestStatement(member, posts.filter(post => post.agent === name)))) return true
    name = member?.replaced_by ?? ''
  }
  return false
}

/**
 * Whether the run has nothing left to do and every member has said so: open, unlanded, no milestone pending, no
 * attention item that asks anything of anyone, at least one active member and no writer or verifier among them, and
 * each of those a report on the board since the coordinator last addressed it. Read off those fields, never off a
 * post's words. Kept apart from the board's `resting`, whose takeover by `bind --takeover` must not follow this.
 * Mirrors board.py idle_complete.
 */
export function idleComplete(
  state: {
    readonly closed?: unknown
    readonly milestone_boundary?: MilestoneBoundary | null
    readonly milestones?: readonly Milestone[]
    readonly members?: unknown
  },
  posts: readonly IdlePost[],
  items: readonly Pick<AttentionItem, 'kind'>[],
  landed: boolean,
): boolean {
  if (landed || Boolean(state.closed) || hasPendingMilestones(state)) return false
  if (items.some(item => !ASKS_NOTHING.has(item.kind))) return false
  const active = entriesOf(isRecord(state.members) ? state.members : undefined).flatMap(([name, raw]) => {
    const member = name === 'coordinator' ? undefined : idleMemberOf(raw)
    return member === undefined || member.killed ? [] : [{ name, member }]
  })
  if (active.length === 0 || active.some(({ member }) => isWriter(member) || member.role === 'verifier')) return false
  // A scope left unfinished at the ceiling that nobody has picked up keeps the run from being done.
  const roster = entriesOf(isRecord(state.members) ? state.members : undefined).flatMap(([name, raw]) => {
    const member = idleMemberOf(raw)
    return member === undefined ? [] : [{ name, member }]
  })
  if (hasUnaddressedGap(Object.fromEntries(roster.map(({ name, member }) => [name, member])), posts)) return false
  // Its newest statement of its current assignment since the coordinator last asked it something: a follow-up posted
  // after it is still owed, a REVISE there has withdrawn the work, and a hand-back after an older READY is the later
  // word. An assignment change that posts no withdrawal leaves the old hand-back on the board, and it says nothing
  // about the new scope.
  return active.every(({ name, member }) => {
    const asked = posts.filter(post => post.agent === 'coordinator' && post.to.includes(name))
      .reduce((last, post) => Math.max(last, post.seq), 0)
    const said = assignedTo(member, posts.filter(post => post.agent === name && post.seq > asked)).filter(isStatement)
    return said.length > 0 && said[said.length - 1]?.kind !== 'revise'
  })
}

/** Whether the run's detached checks still work (queued or running): the run is busy though no member is. */
export const isChecking = (swarm: Pick<Swarm, 'check' | 'isClosed'>): boolean =>
  !swarm.isClosed && Boolean(swarm.check && CHECKS_WORKING.has(swarm.check.state))

/** Whether any worker's READY gate is queued or running on an open run. */
export const isGating = (swarm: Pick<Swarm, 'gates' | 'isClosed'>): boolean =>
  !swarm.isClosed && (swarm.gates?.length ?? 0) > 0

const ageOf = (elapsed: number): string => {
  const whole = Math.max(0, Math.floor(elapsed))
  if (whole < SECONDS_PER_MINUTE) return `${whole}s`
  if (whole < SECONDS_PER_HOUR) return `${Math.floor(whole / SECONDS_PER_MINUTE)}m`
  return `${Math.floor(whole / SECONDS_PER_HOUR)}h ${Math.floor((whole % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE)}m`
}

/** The pane's words for the checks: `checks running 3m` while they work (aged from their start, else their queueing), else `checks green`. */
export function checkLabel(swarm: Pick<Swarm, 'check' | 'isClosed'>, nowMs: number): string {
  const check = swarm.check
  if (!check || swarm.isClosed) return ''
  if (!isChecking(swarm)) return `checks ${CHECK_WORDS[check.state]}`
  return `checks ${check.state} ${ageOf(nowMs / 1000 - (check.started ?? check.queued))}`
}

/**
 * What started a wake for unread posts, and what caused it: a post carrying `check` is woken as `route` when the board
 * routed a failure in it, else as `check`, its source the candidate; an approval notice that names a candidate as
 * `approval`, its source that candidate; any other post (or one known only by its number) as `unread`, its source the
 * newest such post. Read off the posts' fields alone.
 */
export function unreadWake(pending: readonly Pick<Post, 'seq' | 'check' | 'route' | 'approval'>[]): { triggers: string[]; sources: string[] } {
  const approved = pending.flatMap(post => post.approval?.candidate ? [post.approval.candidate] : [])
  const checks = pending.filter(post => post.check && !post.approval?.candidate)
  const plain = pending.findLast(post => !post.check && !post.approval?.candidate)?.seq
  return {
    triggers: [...(plain ? ['unread'] : []), ...new Set(checks.map(post => post.route ? 'route' : 'check')), ...(approved.length ? ['approval'] : [])],
    sources: [...(plain ? [`#${plain}`] : []), ...new Set(checks.map(post => post.check!.candidate)), ...new Set(approved)],
  }
}

export function budgetOf(state: { readonly limits?: Readonly<Record<string, unknown>> }): number {
  return positive(state.limits?.budget)
}

// A map read from the roster: a value that is no plain object, a string or a list, holds no entries.
const entriesOf = <T>(value: Record<string, T> | null | undefined): [string, T][] =>
  value !== null && typeof value === 'object' && !Array.isArray(value) ? Object.entries(value) : []

export function tokensUsed(tokens?: Record<string, unknown> | null): number {
  return entriesOf(tokens).reduce<number>((sum, [, count]) => sum + positive(count), 0)
}

// A member's context is read again by every step it takes, so a long read-only sweep costs with the square of its
// length. Seen live: three investigators grew from 23k to 290k tokens in 34 steps and spent a 3M budget with nothing
// posted. Past NOTE a member is told once; past STOP a read-only member may only report.
// ponytail: fixed thresholds; make them a run limit (`context=`) if a run needs a longer-lived specialist.
// A read-only member is told at EARLY to post its findings as it goes.
export const CONTEXT_EARLY = 90_000
export const CONTEXT_NOTE = 150_000
export const CONTEXT_STOP = 200_000
/** How long a conversation's prompt cache stays warm with no read of it, in seconds: mirrors board.py CACHE_TTL_SECONDS. */
export const CACHE_TTL_SECONDS = 300
/** What one model step read to answer: the context its member holds now. */
export const heldAt = (spent: { input_tokens?: number; cache_creation_input_tokens?: number; cache_read_input_tokens?: number } | undefined) =>
  positive(spent?.input_tokens) + positive(spent?.cache_creation_input_tokens) + positive(spent?.cache_read_input_tokens)
export const contextState = (held: number): 'ok' | 'note' | 'stop' => held >= CONTEXT_STOP ? 'stop' : held >= CONTEXT_NOTE ? 'note' : 'ok'

// 0.8.0 Phase 3A: where a piece changes hands by itself. Both figures come from measurement, never taste
// (handoffs/CLAU-52/measured-baselines.md: worker peak context p50 93,780, p75 149,384; a handover at >=125k avoids 34%
// of the worker reread tax). Mirrors board.py HANDOVER_READY_HELD and the two beside it.
export const HANDOVER_READY_HELD = 125_000
export const HANDOVER_COLD_HELD = 100_000
export const HANDOVER_SUCCESSIONS = 2

/** What a handover rule reads off a member: the roster fields board.py `handover_waives` and `handover_figures` read. */
export type HandoverMember = {
  readonly role?: string
  readonly profile?: string
  readonly writes?: string
  readonly killed?: string
  readonly milestone_held?: string
  readonly last_step_at?: number
  readonly generation?: unknown
}
/** What it reads off the run: board.py `policy_of`'s answer and the two states nothing hands over in. */
export type HandoverState = { readonly policy?: Partial<Policy>; readonly paused?: unknown; readonly closed?: unknown }

/** Whether MEMBER is one no automatic handover touches: a verifier, or a read-only member with no writer's context to shed. */
const handoverWaives = (member: HandoverMember): boolean => Boolean(member.killed) ||
  member.role === 'verifier' || (member.profile ?? member.role) === 'verifier' || member.writes === '0' ||
  READ_ONLY_KINDS.has(member.profile ?? member.role ?? 'worker')

/**
 * The trigger MEMBER's piece changes hands under before the count of successions it has had ("ready", "cold", or ""):
 * a READY that leaves work uncovered past HANDOVER_READY_HELD is the natural boundary; a wake of a member holding
 * HANDOVER_COLD_HELD or more after its prompt cache went cold would buy that context again. Mirrors board.py
 * handoverWould.
 */
export function handoverWould(state: HandoverState, member: HandoverMember, held: number, uncovered: number, now: number): 'ready' | 'cold' | '' {
  if (state.closed || state.paused || normalizePolicy(state.policy).auto_handover !== 'on') return ''
  if (handoverWaives(member) || member.milestone_held === '1') return ''
  if (!Number.isInteger(held) || held <= 0) return ''
  const last = member.last_step_at
  const gap = typeof last === 'number' && Number.isFinite(last) && Number.isFinite(now) ? now - last : undefined
  if (Number.isInteger(uncovered) && uncovered > 0 && held >= HANDOVER_READY_HELD) return 'ready'
  if (gap !== undefined && held >= HANDOVER_COLD_HELD && gap > CACHE_TTL_SECONDS) return 'cold'
  return ''
}

/** The trigger MEMBER is succeeded under now, or "" for none of the engine's making. Mirrors board.py handoverDue. */
export function handoverDue(state: HandoverState, member: HandoverMember, held: number, uncovered: number, now: number): 'ready' | 'cold' | '' {
  return memberGeneration(member) >= HANDOVER_SUCCESSIONS ? '' : handoverWould(state, member, held, uncovered, now)
}

/** Whether MEMBER's piece would change hands now but already has HANDOVER_SUCCESSIONS times: the coordinator splits it. */
export function handoverCapped(state: HandoverState, member: HandoverMember, held: number, uncovered: number, now: number): boolean {
  return memberGeneration(member) >= HANDOVER_SUCCESSIONS && handoverWould(state, member, held, uncovered, now) !== ''
}
// A run this far into its budget tells its members to post what they have: at the pause itself nothing more is paid for.
export const WIND_DOWN = 0.8
export const isWindingDown = (used: number, budget: number) => budget > 0 && used >= budget * WIND_DOWN

// What a model step reports it spent, and what that is charged against a budget as it is billed: fresh tokens whole,
// cached reads at a tenth.
type Spent = { input_tokens: number; output_tokens: number; cache_creation_input_tokens: number; cache_read_input_tokens: number }
const weigh = (spent: Spent | undefined) => spent === undefined ? 0
  : (spent.input_tokens || 0) + (spent.cache_creation_input_tokens || 0) + (spent.output_tokens || 0) + Math.round((spent.cache_read_input_tokens || 0) * 0.1)
// `sum` is what the steps reported, `charged` what the board took, and `endCharged` its share of that under END reports.
// `pending` holds unacknowledged charges by step index (END for turn totals), and `landing` waits for their step calls.
// `raw` is what each pending report spent before weighting and `taken` what the board holds of that, so the usage
// detail follows the charge through every retry.
type Turn = { steps: Set<number>; sum: Spent; charged: number; endCharged: number; pending: Map<number, number>; raw: Map<number, Spent>; lent: Map<number, Spent>; unbilled: Spent; taken: Spent; landing: Promise<unknown>; agentId?: string; last: number; models: Map<number, string> }
const KINDS = ['input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens'] as const

/**
 * What an agent's advisor has spent so far, off the agent's own per-model usage: the entries of the advisor's family.
 * A step's usage holds the member's own tokens alone, so the advisor's are charged from here, under their own name.
 * The host keys that usage by model id, and one of the member's own ids holds the member's tokens too: an advisor on
 * another id is separable even within the member's own family, and one on any of those ids is not. Every id the member
 * has run on is skipped, not only the one it runs on now: a member resumed on another model still has the earlier
 * entry, and charging it as the advisor's would bill its own tokens twice.
 * `ownModels` '' or empty is a model the host did not report: no entry can then be told apart, and none is skipped.
 */
export function advisorSpent(usage: readonly (Partial<Spent> & { model: string })[] | undefined, advisorFamily: string | ReadonlySet<string>, ownModels: string | ReadonlySet<string>, familyOf: (model: string) => string): Spent & { model: string } {
  const total = { ...none(), model: '' }
  const families = typeof advisorFamily === 'string' ? new Set([advisorFamily]) : advisorFamily
  const own = typeof ownModels === 'string' ? (ownModels === '' ? new Set<string>() : new Set([ownModels])) : ownModels
  for (const entry of usage ?? []) {
    const family = familyOf(entry.model)
    if (!family || !families.has(family) || own.has(entry.model)) continue
    for (const kind of KINDS) total[kind] += positive(entry[kind])
    total.model = entry.model
  }
  return total
}
/**
 * Why an advisor call carries no charge of its own, and whether the export counts it as a call the host gave no figure
 * for, or undefined where the figure could be told apart. The same model id on both sides answers the question on its
 * own: the host holds one usage entry for both and no upgrade can split it, whether or not it reported the usage this
 * time. Otherwise a host with no `usage` gives none, and an unknown id on either side is why no entry could be read.
 */
export function advisorGap(model: string, ownModels: ReadonlySet<string>, hasUsage: boolean): { reason: string; noFigure: boolean } | undefined {
  if (model !== '' && ownModels.has(model)) return { reason: 'same model as the member', noFigure: false }
  if (!hasUsage) return { reason: 'host reported none', noFigure: true }
  if (model === '') return { reason: 'advisor model unknown', noFigure: true }
  if (ownModels.size === 0) return { reason: 'member model unknown', noFigure: true }
  return undefined
}
/** What the board is charged for SPENT less what it already TOOK, weighed as a step is, and the raw counts of that. */
export function owedOf(spent: Spent, took: Spent | undefined): { amount: number; detail: string } {
  const rest = none()
  for (const kind of KINDS) rest[kind] = Math.max(0, spent[kind] - (took?.[kind] ?? 0))
  // The difference of the two weighed totals, not the weight of the difference: cached reads round once over the
  // total, so sampling the same usage more often charges no more.
  return { amount: Math.max(0, weigh(spent) - weigh(took)), detail: `${rest.input_tokens},${rest.cache_creation_input_tokens},${rest.cache_read_input_tokens},${rest.output_tokens}` }
}
const none = (): Spent => ({ input_tokens: 0, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 })
const fresh = (agentId: string | undefined, last: number): Turn => ({ steps: new Set(), sum: none(), charged: 0, endCharged: 0, pending: new Map(), raw: new Map(), lent: new Map(), unbilled: none(), taken: none(), landing: Promise.resolve(), agentId, last, models: new Map() })
/**
 * What each turn's model steps have been charged so far, so its end charges only what the board did not take. A
 * running turn keeps its entry however long it runs or waits between steps, or its end would charge its steps a
 * second time; once the agent it belongs to has ended and `graceMs` passed with no end reported for it, it joins the
 * newest `kept` turns that ended, so a late or repeated end still finds what was charged.
 */
/** The pending entry of a turn's end the board did not take: retried under the turn's own report. */
export const END = -1
export function ledger(kept = 256, graceMs = 600_000) {
  const running = new Map<string, Turn>()
  const ended = new Map<string, Turn>()
  // What a turn's end could not report: counts too few to weigh anything, kept for the agent's next charge.
  const carried = new Map<string, Spent>()
  // COUNTS with what the agent's earlier turns left, which is then left no more: taken by a report that is sent.
  // What a report takes over is kept apart from its turn's own counts (`lent`, beside `raw`): the turn's remainder is
  // worked out from its own alone, and the rest goes back if that report is never sent.
  const take = (turn: Turn, index: number, agentId: string | undefined, counts: Spent): Spent => {
    const left = carried.get(agentId ?? '')
    if (left) turn.lent.set(index, left)
    carried.delete(agentId ?? '')
    return { ...counts }
  }
  const leave = (agentId: string | undefined, counts: Spent) => {
    const left = carried.get(agentId ?? '') ?? none()
    for (const kind of KINDS) left[kind] += counts[kind]
    carried.set(agentId ?? '', left)
  }
  const of = (turnId: string) => running.get(turnId) ?? ended.get(turnId)
  const end = (turnId: string, turn: Turn) => {
    running.delete(turnId)
    ended.delete(turnId)
    ended.set(turnId, turn)
    if (ended.size > kept) {
      // The oldest the board owes nothing for goes first: one with a charge still pending is kept while it can be.
      const settled = [...ended].find(([id, old]) => id !== turnId && old.pending.size === 0)
      if (settled) ended.delete(settled[0])
    }
  }
  return {
    of,
    get running() { return running.size },
    /** Drops what the coordinator's turns left: counts spent in one run are not reported with a charge in the next. */
    unbind() {
      carried.delete('')
    },
    clear() {
      running.clear()
      ended.clear()
      carried.clear()
    },
    /**
     * What this report adds to the turn's charge: a step's own usage, or at the turn's end its whole usage (what its
     * steps reported, when the end carries none) less what the board took (`landed`) and the step charges still pending,
     * which are retried under their own report. A step's share is what it adds to the turn's weighed sum, so cached
     * reads round once over the turn, not once a step. Nothing counts as charged until the board acknowledges it, so a
     * failed write is owed again when the report is retried, and a retry after it landed adds nothing.
     */
    charge(turnId: string, spent: Spent | undefined, index?: number, agentId?: string, now = 0): number {
      let turn = of(turnId)
      if (index === undefined) {
        const closed = turn ?? fresh(agentId, now)
        const total = weigh(spent ?? closed.sum)
        const pending = [...closed.pending.values()].reduce((sum, amount) => sum + amount, 0)
        // The end's detail is the turn's less what the board holds and what the steps still owe, as its charge is.
        const whole = spent ?? closed.sum, rest = none()
        for (const kind of KINDS) {
          const owing = [...closed.raw].reduce((sum, [index, raw]) => index === END ? sum : sum + raw[kind], 0)
          rest[kind] = Math.max(0, (whole[kind] || 0) - closed.taken[kind] - owing)
        }
        const owed = Math.max(0, total - closed.charged - pending)
        // An end that owes nothing sends no report: its counts go with the agent's next one. Once, however often it ends.
        if (owed === 0 && !closed.raw.has(END) && KINDS.some(kind => rest[kind] > 0)) {
          leave(closed.agentId ?? agentId, rest)
        }
        // A repeated end leaves the detail of the end still pending as it is: its retry carries that one.
        if (!closed.pending.has(END)) closed.raw.set(END, owed > 0 ? take(closed, END, closed.agentId ?? agentId, rest) : rest)
        end(turnId, closed)
        return owed
      }
      if (spent === undefined) return 0
      // A step that reports after its turn's end was charged with the end.
      if (ended.has(turnId)) return 0
      if (!turn) {
        turn = fresh(agentId, now)
        running.set(turnId, turn)
      }
      turn.last = now
      if (turn.steps.has(index)) return 0
      turn.steps.add(index)
      const before = weigh(turn.sum)
      for (const key of Object.keys(turn.sum) as (keyof Spent)[]) turn.sum[key] += spent[key] || 0
      for (const kind of KINDS) turn.unbilled[kind] += spent[kind] || 0
      const after = weigh(turn.sum)
      const delta = after - before
      if (delta > 0) {
        turn.pending.set(index, delta)
        turn.raw.set(index, take(turn, index, turn.agentId, turn.unbilled))
        turn.unbilled = none()
      }
      return delta
    },
    /**
     * Settle a pending report for the amount the board took. A report settled twice counts once. One never sent
     * lands as 0 so its tokens can be charged under the turn's end.
     */
    landed(turn: Turn, amount: number, index: number): void {
      if (!turn.pending.delete(index)) return
      const raw = turn.raw.get(index)
      turn.raw.delete(index)
      // Never sent, its own tokens go under the turn's end; what it took over from earlier turns is no turn's to find again.
      const lent = turn.lent.get(index)
      turn.lent.delete(index)
      turn.models.delete(index)
      if (lent && amount <= 0) leave(turn.agentId, lent)
      if (raw && amount > 0) for (const kind of KINDS) turn.taken[kind] += raw[kind]
      turn.charged += amount
      if (index === END) turn.endCharged += amount
      if (turn.pending.size === 0 && ended.size > kept) {
        for (const [id, old] of ended) {
          if (ended.size <= kept) break
          // Never the turn settled just now: its caller goes on to its end, which would charge it whole as a new turn.
          if (old !== turn && old.pending.size === 0) ended.delete(id)
        }
      }
    },
    /** What a pending report spent, as the board's `account` takes it: fresh input, cache writes, cache reads, output. */
    detail(turn: Turn, index: number): string {
      const raw = turn.raw.get(index), lent = turn.lent.get(index)
      return raw ? KINDS.map(kind => raw[kind] + (lent?.[kind] ?? 0)).join(',') : ''
    },
    /**
     * Keep a turn's end charge pending under the same report until the board takes it, and the model that answered the
     * turn with it: the retry reports the same step line, which names a model only while this has one.
     */
    held(turn: Turn, amount: number, model = ''): void {
      if (model) turn.models.set(END, model)
      if (amount > 0) turn.pending.set(END, amount)
    },
    /**
     * The model REPORT was spent on, kept by its index so a charge the board did not take is retried under the same
     * step line, model and all. Left empty where the host named none: the board's line says so rather than guessing.
     */
    named(turn: Turn, index: number, model: string): void {
      if (model) turn.models.set(index, model)
    },
    /** The model REPORT was spent on, or '' when the host named none. */
    model(turn: Turn, index: number): string {
      return turn.models.get(index) ?? ''
    },
    /** The ended turns with a charge the board has not taken yet, oldest first. */
    owed(): [string, Turn][] {
      return [...ended].filter(([, turn]) => turn.pending.size > 0)
    },
    /** Ends the running turns of agents that are no longer live and stepped last `graceMs` or more ago. */
    prune(isLive: (agentId: string) => boolean, now: number): void {
      for (const [turnId, turn] of running) {
        if (turn.agentId !== undefined && !isLive(turn.agentId) && now - turn.last >= graceMs) end(turnId, turn)
      }
    },
  }
}


export type Roster = Record<
  string,
  {
    role?: string
    backend?: string
    group?: string
    profile?: string
    writes?: string
    /** `1` for a consultant: it advises the coordinator and contributes nothing to the candidate. */
    consult?: string
    model?: string
    effort?: string
    /** How large its piece is (s, m, l): sets its effort when none is named. */
    size?: string
    paths?: string
    isolated?: string
    handover?: number
    ceiling?: string
    dead_ends?: string[]
    milestone?: string
    milestone_held?: string
    checks_held?: string
    id?: string
    killed?: string
    /** Why it was retired, and the post count the roster had at that moment (`board.py` writes both). */
    why?: string
    retired_at?: number
    /** Who retired it: the board at its own verdict (`verdict`), or at the landing of the candidate it passed
     * (`landed`). Either way its agent has nothing left to do, and the poll stops it. */
    retired_by?: string
    /** `1` once the board released a held successor to be started now (its candidate is on the table). */
    start_now?: string
    /** The members whose READY it waits for, comma-separated. */
    depends?: string
    after?: string
    /** Its own token budget, and why it was paused once that was spent: its tool calls are refused until `resume NAME`. */
    budget?: string
    paused?: string
    /** The context its last model step read, as the board keeps it across a restart of the hooks. */
    held?: number
    /** How many replacements back it is: 0 for a member started under its own name, and for a roster from before 0.8.0. */
    generation?: number
    /** The UTC epoch second of its last charged step: a wake over the cache's TTL after it reads its context cold. */
    last_step_at?: number
    replaced_by?: string
    last_read_seq: number
    last_nudged_seq?: number
    wake_claim?: { seq: number; attempts: number; until: number }
    told?: { seq: number; at: number; times: number }
    /** The usage keys of the addresses it ran under before this one (board.py `readdressed`). */
    spent_as?: unknown
  }
>

const countIn = (counts: Record<string, number>, name: string) => {
  const count = Object.hasOwn(counts, name) ? counts[name] : 0
  return Number.isSafeInteger(count) && count! > 0 ? count! : 0
}
export const memberNamed = (members: Roster, name?: string) => name && Object.hasOwn(members, name) ? members[name] : undefined

/**
 * The retired member whose place NAME took on the roster: the one whose `replaced_by` is NAME (board.py
 * `predecessor_of`: a chain hands over one link at a time, so the first match is the immediate predecessor).
 * Undefined for a member that took nobody's, and for every name in a roster from before 0.8.0.
 */
export function predecessorOf(members: Roster, name?: string): { name: string; id: string } | undefined {
  if (!name) return undefined
  for (const [old, member] of Object.entries(members)) {
    if (member.replaced_by === name && member.killed) return { name: old, id: member.id ?? '' }
  }
  return undefined
}

/** The slot a successor of NAME takes: `name-2`, `name-3`, …, the first name the roster does not hold (board.py
 * `successor_name`, which the board's `replace` checks again against groups and unusable names). */
export function successorName(members: Roster, name: string): string {
  let number = 2
  while (Object.hasOwn(members, `${name}-${number}`)) number += 1
  return `${name}-${number}`
}

// What `board.py attention --json` answers: the items, and each member as the board sees it.
export type Report = {
  items: AttentionItem[]
  /** Each name's newest unread post, over the whole journal. */
  unread_through?: Record<string, number>
  members: Record<string, {
    type: string
    model: string
    effort: string
    depends: string[]
    owns: string
    ready: boolean
    blocked_on: string[]
    asked: number
    unreachable: boolean
    /** It spent its own token budget. */
    paused?: boolean
    /** Read-only, past the context ceiling, its report on the board: the board wakes it no more. */
    heavy?: boolean
  }>
  /** Each name's posts, and each member's unread mentions, over the whole journal. Absent from an older board. */
  sent?: Record<string, number>
  unread?: Record<string, number>
  /** Each member's last report over the whole journal, and every edge's count there. Absent from an older board. */
  reported?: Record<string, { seq: number; word: string; partial: boolean; members: string[] }>
  edges?: Record<string, number>
  /** The last post `reported` and `edges` count. */
  through?: number
  /** The current unaccepted candidate's detached checks, unchecked as the board wrote them (see `checkOf`). Absent from an older board. */
  check?: unknown
  /** Open per-worker READY gates, as `attention --json` reports them. Absent from an older board. */
  gates?: unknown
  policy?: Policy
  ready_to_accept?: string | null
  coordinator_wake?: { seq: number; trigger: string } | null
  quiet?: { key: string; waiting_on: string[] } | null
  closed_by?: string | null
  /** The last candidate landed and nothing is asked of anyone since: the run waits for a follow-up or its close. Absent from an older board. */
  resting?: boolean
}

// Outside these a member that waits for nothing it can name says its last report instead: a verifier's verdict is
// no READY, and its card had no status where every other had one.
/** Opens a member's detail when it is its last report: the pane colours such a detail by its verdict. */
export const LAST_REPORT = 'Last report:'
const SAYS_NOTHING = new Set(['killed', 'coordinating', 'failed', 'working'])

// What a member that is not working is waiting for, in words.
export function detailOf(status: string, hint: Report['members'][string] | undefined, _isPaused = false, isMemberPaused = false): string {
  if (status === 'killed' || status === 'coordinating' || status === 'failed') return ''
  // Said while it still works too: its next tool call is refused.
  if (isMemberPaused) return 'its token budget is spent'
  if (status === 'working') return ''
  if (status === 'unreachable') return 'cannot be woken'
  if (status === 'stopped') return 'its agent was stopped'
  if (hint?.heavy) return 'context ceiling reached'
  if (hint?.asked) return `waiting for an answer to #${hint.asked}`
  if (Array.isArray(hint?.blocked_on) && hint.blocked_on.length) return `waiting for ${hint.blocked_on.map(name => `@${name}`).join(', ')}`
  if (hint?.ready) return 'reported ready'

  return ''
}

/** The names a text mentions, in lower case, code and URLs left out: members, groups and `all` alike. */

/** The live members a post reaches, as board.py's targets reads them: `@verifiers` is every verifier, `@dependents` whoever waits for the sender. */
export function targets(text: string, roster: Roster, sender?: string): string[] {
  const mentioned = mentions(text)

  return Object.keys(roster).filter(name => {
    const member = roster[name]

    return (
      member !== undefined &&
      !member.killed &&
      (mentioned.has('all') ||
        mentioned.has(name) ||
        (member.group !== undefined && mentioned.has(member.group)) ||
        (mentioned.has('verifiers') && member.role === 'verifier') ||
        (mentioned.has('dependents') && sender !== undefined && (member.depends ?? '').split(',').includes(sender)))
    )
  })
}

/** Whether a paths= claim covers a path: board.py's `path_covers`, kept equal by tests/parity.json `covers`. */
export function pathCovers(ownerPath: string, targetPath: string): boolean {
  if (ownerPath === '.') return true
  // Case-insensitive, like the board's claimed_twice, so both sides agree on what overlaps.
  const owner = ownerPath.toLowerCase()
  const target = targetPath.toLowerCase()
  return target === owner || target.startsWith(`${owner}/`)
}

const RUNNING_AGENT_STATUSES = new Set(['running', 'pending', 'waiting'])

/** Finds the newest agent matching `id`, preferring one that is running: an idle one is no newer than a later failure. */
export function findAgent(agents: AgentInfo[], id: string | undefined): AgentInfo | undefined {
  if (id === undefined) return undefined
  const matches = agents.filter(one => one.id === id || one.teammateId === id)
  return matches.findLast(one => RUNNING_AGENT_STATUSES.has(one.status)) ?? matches.at(-1)
}

/** The coordinator between turns, and a member whose agent this session does not list (started in another, say). */
export const IDLE = 'idle'
export const NOT_IN_SESSION = 'not in session'
/** Statuses of a member with an agent that is not at work: `waiting` once its agent ended, `not in session` when none is listed. */
export const AGENT_AT_REST: ReadonlySet<string> = new Set(['waiting', NOT_IN_SESSION])

export function statusOf(
  role: string,
  member: Roster[string],
  agents: AgentInfo[],
): string {
  if (member.killed) return 'killed'
  if (role === 'coordinator') return IDLE
  if (!member.id) return 'not started'
  const agent = findAgent(agents, member.id)
  if (agent === undefined) return NOT_IN_SESSION
  if (agent.status === 'running' || agent.status === 'pending' || agent.status === 'waiting') return 'working'

  // `killed` is the roster's word for a retired member. One still on the roster whose agent someone stopped is
  // `stopped`, not failed: it stays in the stall check, and a wake it cannot take still shows as unreachable.
  return agent.status === 'failed' ? 'failed' : agent.status === 'killed' ? 'stopped' : 'waiting'
}

const fullCommit = (id: unknown): id is string => typeof id === 'string' && /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(id)
const names = (list: unknown) => Array.isArray(list) ? list.filter((name): name is string => typeof name === 'string').map(clean) : undefined
const isRecord = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value)
type KeptFields = 'revision' | 'base' | 'except' | 'partial' | 'members' | 'rejects' | 'candidate' | 'outcome' | 'kind' | 'subject' | 'raised' | 'raisedUnreadable' | 'rulings' | 'rulingsUnreadable' | 'mode' | 'answers' | 'declares' | 'ask' | 're' | 'uncovered' | 'handback' | 'brief' | 'addressed' | 'check' | 'route' | 'gate' | 'needs' | 'granted' | 'approval' | 'notice' | 'owes_prepare' | 'milestone'
const isOutcome = (value: unknown): value is VerdictOutcome => typeof value === 'string' && Object.hasOwn(OUTCOME_WORDS, value)
const isPostKind = (value: unknown): value is PostKind => typeof value === 'string' && Object.hasOwn(KIND_WORDS, value)
const isRuling = (value: unknown): value is Ruling => RULINGS.some(ruling => ruling === value)
const isMode = (value: unknown): value is NonNullable<Post['mode']> => value === 'shared' || value === 'isolated'
const isAnswer = (value: unknown): value is FindingAnswer =>
  isRecord(value) && ANSWER_STATUSES.some(status => status === value.status) && typeof value.evidence === 'string'
/**
 * The fields board.py adds to a post, as a board line or `show --json` gives them, each kept only in its own shape.
 * A READY's commit, its base and the commits it also leaves out go into a git command line when its diff is opened:
 * only full commit ids, and `except` only beside a base and only when it holds some, all of them full. The pane and
 * the wake rules decide on the rest (a verdict's outcome, a post's `ask`), never on its words.
 */
export function postFields(post: Record<string, unknown>): Pick<Post, KeptFields> {
  const { revision, base, except, partial, members, rejects, candidate, outcome, kind, subject, raised, rulings, mode, answers, declares, ask, re, uncovered, handback, brief, addressed, check, route, gate, needs, granted, approval, notice, owes_prepare, milestone } = post
  const kept: Pick<Post, KeptFields> = {}
  if (fullCommit(revision)) kept.revision = revision
  if (fullCommit(base)) {
    kept.base = base
    if (Array.isArray(except) && except.length > 0 && except.every(fullCommit)) kept.except = except
  }
  if (partial === true) kept.partial = true
  const covered = names(members)
  if (covered) kept.members = covered
  const rejected = names(rejects)
  if (rejected) kept.rejects = rejected
  if (typeof candidate === 'string') kept.candidate = clean(candidate)
  if (isOutcome(outcome)) kept.outcome = outcome
  if (isPostKind(kind) || kind === 'grant') kept.kind = kind
  if (typeof subject === 'string') kept.subject = clean(subject)
  if (Array.isArray(raised)) {
    // `cause` decides whether a FAIL is a rejected worker's own to settle (see failOwned), so it is kept: a known one
    // only, since anything else would read as owned work the board never meant. An entry no record could be read from
    // is kept as that fact: the board refuses the whole list once one is unreadable, and the wake must follow.
    if (raised.some(one => !isRecord(one))) kept.raisedUnreadable = true
    kept.raised = raised.filter(isRecord).flatMap(one => typeof one.id === 'string' && typeof one.evidence === 'string'
      ? [{ id: clean(one.id), evidence: clean(one.evidence), ...(typeof one.revision === 'string' && { revision: clean(one.revision) }),
        ...(isOwnWorkCause(one.cause) && { cause: one.cause }) }] : [])
  }
  if (isMode(mode)) kept.mode = mode
  if (isRecord(rulings)) {
    kept.rulings = Object.fromEntries(Object.entries(rulings).flatMap(([id, ruling]) => isRuling(ruling) ? [[clean(id), ruling]] : []))
  } else if (rulings !== undefined && rulings !== null) {
    // A field present in no shape that reads as a mapping keeps saying so: the board reads its rulings as open, and a
    // post that lost the field would read as one that named none.
    kept.rulingsUnreadable = true
  }
  if (isRecord(answers)) {
    kept.answers = Object.fromEntries(Object.entries(answers).flatMap(([id, answer]) =>
      isAnswer(answer) ? [[clean(id), { status: answer.status, evidence: clean(answer.evidence) }]] : []))
  }
  const declared = names(declares)
  if (declared) kept.declares = declared
  if (typeof ask === 'boolean') kept.ask = ask
  if (Array.isArray(re)) kept.re = re.filter((seq): seq is number => Number.isSafeInteger(seq) && seq > 0)
  const left = names(uncovered)
  if (left) kept.uncovered = left
  if (handback === true) kept.handback = true
  if (typeof brief === 'string' && brief) kept.brief = clean(brief)
  const assigned = names(addressed)
  if (assigned) kept.addressed = assigned
  const checked = checkOf(check)
  if (checked) kept.check = { candidate: checked.candidate, token: checked.token, state: checked.state }
  if (typeof route === 'string' && route) kept.route = clean(route)
  if (isRecord(gate) && typeof gate.member === 'string' && typeof gate.seq === 'number' && Number.isSafeInteger(gate.seq) && typeof gate.commit === 'string' &&
      typeof gate.token === 'string' && typeof gate.state === 'string') {
    kept.gate = { member: clean(gate.member), seq: gate.seq, commit: clean(gate.commit), token: clean(gate.token), state: clean(gate.state) }
  }
  const needed = names(needs)
  if (needed) kept.needs = needed
  if (granted === true) kept.granted = true
  if (isRecord(approval) && (approval.what === 'accept' || approval.what === 'commit' || approval.what === 'close')) {
    kept.approval = {
      what: approval.what,
      ...(typeof approval.candidate === 'string' && { candidate: clean(approval.candidate) }),
      ...(typeof approval.why === 'string' && { why: clean(approval.why) }),
    }
  }
  if (typeof notice === 'string' && notice) kept.notice = clean(notice)
  if (owes_prepare === true) kept.owes_prepare = true
  if (milestone && typeof milestone === 'object' && typeof (milestone as { name?: unknown }).name === 'string' && ((milestone as { stage?: unknown }).stage === 'accepted' || (milestone as { stage?: unknown }).stage === 'started')) {
    kept.milestone = milestone as Post['milestone']
  }
  return kept
}

/**
 * What a member's post reports, as a closed run's roster names its last report; undefined for none. The board's fields
 * first: a verdict's outcome (read by verdictOf), a report post's kind; a plain post of 0.4.12 on (it has `ask`) is no
 * report, whatever its first word. Legacy: a post with no `ask`, an older board's, is read by its first word. board.py's
 * `journal_view` labels it alike (tests/parity.json `report`).
 */
export function reportOf(post: Pick<Post, 'text' | 'partial' | 'members' | 'outcome' | 'kind' | 'ask'>): ReturnType<typeof verdictOf> {
  if ((post.ask !== undefined && !post.kind && !post.outcome) || post.kind === 'grant') return undefined
  // Typed whole for verdictOf, which reads only these fields of a post.
  const kind = verdictOf((post.kind && !post.outcome ? { ...post, text: KIND_WORDS[post.kind] } : post) as Post)
  return kind?.label === 'BRIEF' ? undefined : kind
}

export function parsePosts(board: string, roster: Roster): Post[] {
  const posts: Post[] = []
  for (const line of board.split('\n')) {
    if (line.trim() === '') continue
    try {
      const post = JSON.parse(line) as Record<string, unknown> & Pick<Post, 'seq' | 'agent' | 'text' | 'time'> & { to?: string[] }
      if (!post || !Number.isSafeInteger(post.seq) || post.seq <= (posts.at(-1)?.seq ?? 0) ||
          typeof post.agent !== 'string' || typeof post.text !== 'string' || typeof post.time !== 'string' ||
          (post.to !== undefined && (!Array.isArray(post.to) || post.to.some(name => typeof name !== 'string')))) continue
      // board.py records the recipients; a board written before it did is read by its mentions
      const to =
        post.to ?? targets(post.text, roster, post.agent).filter(name => name !== post.agent)
      posts.push({ seq: post.seq, ...postFields(post), agent: clean(post.agent), time: clean(post.time), text: clean(post.text), to: to.map(clean) })
    } catch {
      // a line still being written; the next poll reads it whole
    }
  }
  return posts
}

export function parse(
  dir: string,
  board: string,
  rosterText: string,
  agents: AgentInfo[],
  limit = KEPT,
  report?: Report,
  coordinating = false,
): Swarm {
  const state = (JSON.parse(rosterText) ?? {}) as {
    title?: string
    closed?: boolean
    paused?: string
    paused_by?: string
    members?: Roster
    milestones?: unknown
  } & BudgetState
  // A roster cut short or edited by hand still draws what it holds: an entry that is no object is left out.
  const roster: Roster = Object.fromEntries(entriesOf(state.members).filter(([, member]) => member && typeof member === 'object'))
  const posts = parsePosts(board, roster)
  const activity = new Map<string, { sent: number; unread: number }>()
  const counts = (name: string) => {
    let member = activity.get(name)
    if (!member) {
      member = { sent: 0, unread: 0 }
      activity.set(name, member)
    }
    return member
  }
  // The last post each member made, and the last one addressed to it.
  const said = new Map<string, number>()
  const heard = new Map<string, number>()
  // The last report each member made, for a closed run's roster.
  const reported = new Map<string, string>()
  const noteReport = (name: string, post: Pick<Post, 'seq' | 'text' | 'partial' | 'members' | 'outcome' | 'kind' | 'subject' | 'ask'>) => {
    // A post the coordinator wrote about another member (a confirmed finding's READY, an assignment's REVISE) is no
    // report of its writer's.
    if (post.subject !== undefined && post.subject !== name) return
    const kind = reportOf(post)
    if (!kind) return
    const covered = kind.covered?.length ? ` of ${kind.covered.map(one => `@${one}`).join(', ')}` : ''
    reported.set(name, `${LAST_REPORT} ${kind.label}${covered} (#${post.seq})`)
  }
  // Read off the board's tail alone, a report before it is the board's to name. Seen in a test: a 4.2 MB journal left
  // an early READY "No outcome recorded".
  if ((posts[0]?.seq ?? 1) > 1) {
    for (const [name, last] of entriesOf(report?.reported)) {
      // One the tail holds, or newer than it, is read off the tail itself.
      if (last && typeof last.word === 'string' && Number(last.seq) < (posts[0]?.seq ?? 1)) noteReport(clean(name), { seq: Number(last.seq), text: last.word, ...(last.partial === true ? { partial: true as const } : {}), members: Array.isArray(last.members) ? last.members.map(String) : [] })
    }
  }
  for (const post of posts) {
    counts(post.agent).sent++
    said.set(post.agent, post.seq)
    noteReport(post.agent, post)
    for (const name of post.to) {
      heard.set(name, post.seq)
      if (post.seq > (memberNamed(roster, name)?.last_read_seq ?? Infinity)) counts(name).unread++
    }
  }
  const isClosed = state.closed === true
  const liveAgents = isClosed ? [] : agents
  const zombieAttention: AttentionItem[] = []
  const members: Member[] = Object.entries(roster).map(([name, member]) => {
    const hint = report?.members && Object.hasOwn(report.members, name) ? report.members[name] : undefined
    // A closed run has no live state: a member is retired, or was there at the close.
    const base = isClosed ? (member.killed ? 'killed' : 'closed')
      : member.role === 'coordinator' && coordinating && !member.killed ? 'coordinating' : statusOf(member.role ?? 'worker', member, liveAgents)
    const status = !isClosed && hint?.unreachable && base !== 'working' && base !== 'killed' ? 'unreachable' : base
    const zombie = !isClosed && member.killed && member.id ? findAgent(liveAgents, member.id) : undefined
    const isZombie = zombie !== undefined && (zombie.status === 'running' || zombie.status === 'pending' || zombie.status === 'waiting')
    if (isZombie) {
      zombieAttention.push({
        kind: 'retired-running',
        member: name,
        seq: 0,
        text: `@${name} was retired, but agent ${zombie.id} is still ${zombie.status}. Stop it before reusing its files.`,
      })
    }

    // Its agent ended, it has read everything addressed to it, and it answered none of it: no report, no question,
    // nothing it waits for. While others work nobody notices, and whoever depends on it waits for good.
    const lastHeard = heard.get(name) ?? 0
    const unreadCount = report?.unread ? countIn(report.unread, name) : counts(name).unread
    const isInvestigatorReview = member.profile === 'investigator' && Boolean(report?.items?.some(item => item.kind === 'review' && item.member === name))
    if (!isClosed && !state.paused && !member.paused && (member.role ?? 'worker') === 'worker' &&
        member.profile !== 'explorer' && member.profile !== 'architect' && member.consult !== '1' &&
        member.id !== undefined && AGENT_AT_REST.has(status) &&
        hint !== undefined && !hint.ready && !hint.asked && !hint.paused && !hint.heavy && !hint.blocked_on?.length &&
        !isInvestigatorReview && unreadCount === 0 && lastHeard > 0 && (said.get(name) ?? 0) < lastHeard) {
      zombieAttention.push({
        kind: 'silent',
        member: name,
        seq: lastHeard,
        text: `@${name} stopped without reporting: its agent ended after reading #${lastHeard} and it has posted nothing since. Ask it where it stands in a post that mentions it, or replace it.`,
      })
    }

    const isMemberPaused = !isClosed && !member.killed && (Boolean(member.paused) || hint?.paused === true)
    const isHeavy = !isClosed && !member.killed && hint?.heavy === true
    const isCoordinator = member.role === 'coordinator'
    const lastReport = reported.get(name)
    // A closed run names each member's outcome; an open one its state, and its last report when the state says nothing.
    const closedDetail = status !== 'closed' || isCoordinator ? '' : lastReport ?? 'No outcome recorded'
    const openDetail = isZombie ? `still ${zombie.status} (${zombie.id})`
      : detailOf(status, hint, Boolean(state.paused), isMemberPaused) || (!SAYS_NOTHING.has(status) && !isCoordinator && lastReport) || ''
    return {
      name,
      id: member.id,
      role: member.role ?? 'worker',
      profile: member.profile,
      model: hint?.model ?? member.model ?? '',
      effort: hint?.effort ?? member.effort ?? '',
      type: hint?.type ?? (member.profile || member.role || 'worker'),
      depends: hint?.depends ?? [],
      owns: clean(typeof hint?.owns === 'string' ? hint.owns : ''),
      status,
      detail: isClosed ? closedDetail : openDetail,
      ...(isMemberPaused ? { isPaused: true as const } : {}),
      ...(isHeavy ? { isHeavy: true as const } : {}),
      ...(typeof member.handover === 'number' && Number.isInteger(member.handover) && member.handover > 0 ? { handover: member.handover } : {}),
      ...(typeof member.ceiling === 'string' ? { ceiling: member.ceiling } : {}),
      ...(typeof member.milestone === 'string' && member.milestone ? { milestone: member.milestone } : {}),
      ...(member.milestone_held === '1' ? { milestone_held: '1' as const } : {}),
      ...(member.checks_held === '1' ? { checks_held: '1' as const } : {}),
      ...(isZombie ? { isZombie: true as const } : {}),
      ...(Array.isArray(member.spent_as) ? { spentAs: member.spent_as.filter((key): key is string => typeof key === 'string') } : {}),
      ...(positive(member.retired_at) > 0 ? { retiredAt: Number(member.retired_at) } : {}),
      ...(typeof member.why === 'string' && member.why.trim() !== '' ? { why: clean(member.why) } : {}),
      ...(positive(member.last_nudged_seq) > 0 ? { lastNudged: Number(member.last_nudged_seq) } : {}),
      // The board counts over its whole journal; the posts read here are only the newest of a long board.
      unread: report?.unread ? countIn(report.unread, name) : counts(name).unread,
      posts: report?.sent ? countIn(report.sent, name) : counts(name).sent,
    }
  })

  // `slice(-0)` is the whole list, so a limit of none is spelled out.
  const kept = limit > 0 ? posts.slice(-limit) : []
  const cause = isClosed ? undefined : pauseCause(state)

  return {
    title: clean(String(state.title ?? '')),
    dir,
    isClosed,
    isPaused: Boolean(state.paused),
    ...(cause ? { pauseCause: cause } : {}),
    ...(!isClosed && report?.resting === true ? { isResting: true as const } : {}),
    posts: kept,
    total: Math.max(posts.length, posts.at(-1)?.seq ?? 0),
    earlierEdges: earlierEdgesOf(posts, kept, report?.edges, report?.through),
    members,
    attention: [...(report?.items ?? []), ...zombieAttention],
    budget: budgetOf(state),
    tokens: Object.fromEntries(entriesOf(state.usage?.tokens).map(([actor, count]) => [actor, positive(count)])),
    check: checkOf(report?.check),
    gates: isClosed || !Array.isArray(report?.gates) ? [] : report.gates.filter(isRecord).flatMap(g =>
      typeof g.member === 'string' && typeof g.seq === 'number' && Number.isSafeInteger(g.seq) && typeof g.commit === 'string' &&
      typeof g.state === 'string' && typeof g.token === 'string'
        ? [{ member: clean(g.member), seq: g.seq, commit: clean(g.commit), state: clean(g.state), token: clean(g.token),
             queued: seconds(g.queued), started: seconds(g.started) }] : []),
    policy: normalizePolicy(report?.policy ?? (state as { policy?: Partial<Policy> }).policy),
    readyToAccept: report?.ready_to_accept ?? null,
    closedBy: report?.closed_by ?? null,
    ...(Array.isArray((state as { milestones?: Milestone[] }).milestones) ? { milestones: (state as { milestones?: Milestone[] }).milestones } : {}),
    milestoneBoundary: (state as { milestone_boundary?: MilestoneBoundary | null }).milestone_boundary ?? null,
  }
}

const INACTIVE_STATUSES = new Set(['waiting', NOT_IN_SESSION, IDLE, 'not started', 'killed', 'closed'])

export const isMemberBudgetPaused = (m: Member) => m.isPaused === true || m.detail === 'its token budget is spent'

const isMemberZombie = (m: Member) => m.isZombie === true || (m.status === 'killed' && m.detail !== '')

export const needsMemberAttention = (m: Member) =>
  ['failed', 'unreachable', 'stopped'].includes(m.status) || isMemberBudgetPaused(m) || isMemberZombie(m)

/** The members a run is done with, drawn apart from those standing by: hiding one is no reason to hide the other. */
export const retiredOf = (members: Swarm['members']) =>
  new Set(members.filter(m => m.status === 'killed' && !needsMemberAttention(m)).map(m => m.name))

export const inactiveOf = (members: Swarm['members']) =>
  new Set(members.filter(m => INACTIVE_STATUSES.has(m.status) && m.status !== 'killed' && !needsMemberAttention(m)).map(m => m.name))
