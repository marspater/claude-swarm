// The roster and the board as the pane reads them: who is on the team, what each member is doing,
// and the posts. Pure: nothing here touches the engine, so all of it is tested directly.
import type { AgentInfo } from 'claude-code'

import type { AttentionItem, CandidateCheck, CheckState, Decision, FindingAnswer, GoalState, GoalPart, Goals, Finish, Landing, Member, Milestone, MilestoneBoundary, Policy, Post, PostKind, Ruling, Swarm, VerdictOutcome } from '../types'
import { earlierEdgesOf } from './graph'
import { LATE_NOTICE, LEAD, ROLLOVER, standingOf } from './lease'
import { ANSWER_STATUSES, CHECK_LINES, KIND_WORDS, OUTCOME_WORDS, RULINGS, clean, fenced, mentions, verdictOf } from './text'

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
const MS_PER_SECOND = 1000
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
    ...stepOf(value.step),
  }
}

/** The running check's place, kept only when whole: a board that marks none leaves the field out. */
function stepOf(value: unknown): Pick<CandidateCheck, 'step'> {
  if (!isRecord(value) || typeof value.command !== 'string') return {}
  const [index, count, started] = [seconds(value.index), seconds(value.count), seconds(value.started)]
  return index && count && started ? { step: { index, count, started, command: clean(value.command) } } : {}
}

const GOAL_STATES = Object.freeze(['todo', 'work', 'reported', 'verified', 'landed', 'done', 'open'] as const satisfies readonly GoalState[])
const isGoalState = (value: unknown): value is GoalState => (GOAL_STATES as readonly unknown[]).includes(value)

/** `attention --json`'s `goals`, each kept only in its own shape; undefined when the board reports none. */
export function goalsOf(value: unknown): Goals | undefined {
  if (!isRecord(value) || !Array.isArray(value.items)) return undefined
  const partOf = (part: Record<string, unknown>): GoalPart[] => typeof part.id === 'string' && typeof part.label === 'string' && isGoalState(part.state)
    ? [{ id: clean(part.id), label: clean(part.label), state: part.state, seq: seconds(part.seq) ?? 0, why: cleanOrNull(part.why) ?? '',
         owners: Array.isArray(part.owners) ? part.owners.map(owner => clean(String(owner))) : [] }] : []
  const items = value.items.filter(isRecord).flatMap(goal => partOf(goal).map(own =>
    ({ ...own, parts: Array.isArray(goal.parts) ? goal.parts.filter(isRecord).flatMap(partOf) : [] })))
  const left = Object.fromEntries(entriesOf(isRecord(value.left) ? value.left : undefined).flatMap(([name, texts]) =>
    Array.isArray(texts) ? [[clean(name), texts.map(text => clean(String(text)))]] : []))
  return { registered: value.registered === true, items, left }
}

/** `attention --json`'s `finished`. */
export const finishOf = (value: unknown): Finish | undefined => isRecord(value) ? { at: seconds(value.at) } : undefined

/** `attention --json`'s `landed`, or null while no accepted work is in the project. */
export function landingOf(value: unknown): Landing | null {
  if (!isRecord(value) || typeof value.candidate !== 'string') return null
  const waived = Array.isArray(value.waived) ? value.waived.map(command => clean(String(command))) : []
  return { candidate: clean(value.candidate), commit: cleanOrNull(value.commit), at: seconds(value.at), final: value.final === true, ...(waived.length && { waived }) }
}

export const DEFAULT_POLICY: Policy = {
  wake_on_ready: 'off',
  wake_on_turn_end: 'off',
  wake_on_note: 'off',
  auto_grant: 'on',
  protected: '',
  accept: 'coordinator',
  close: 'user',
  handover: 'on',
  auto_handover: 'on',
  context_cap: '',
  milestone_compact: 'off',
  compact_at: '',
  fresh_verifier: 'off',
  require_guarded: 'off',
  auto_spawn: 'on',
  rework_cap: '4',
  stall_steps: '40',
  each_verifier: 'off',
  verifier_tier: 'warn',
  coordinator: 'session',
}

const onOff = (val: unknown, fallback: 'on' | 'off'): 'on' | 'off' =>
  val === 'on' || val === 'off' ? val : fallback

// The fails a piece may get since its last pass before the run pauses (board.py POLICY `rework_cap`).
const REWORK_CAPS = ['2', '3', '4', '5', '6', '7', '8', '9'] as const satisfies readonly NonNullable<Policy['rework_cap']>[]

// The model steps a member may take with no post and no edit before it is asked, and as many again before it is held
// (board.py POLICY `stall_steps`).
const STALL_STEPS = ['off', '20', '30', '40', '60', '80', '120', '160'] as const satisfies readonly NonNullable<Policy['stall_steps']>[]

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

// `context_cap=off`, stored as the word: no cap, and no default stop for a writer either (board.py CAP_OFF).
const CAP_OFF = 'off'
const contextCap = (val: unknown): string => val === CAP_OFF ? CAP_OFF : tokenPolicy(val)

// How many gates run at once (board.py POLICY `gate_slots`): `auto`, or a count from 1 to 16.
// Matches "1", "9", "16" and "auto"; rejects "0", "17" and "03".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Aauto%7C%5B1-9%5D%7C1%5B0-6%5D%29%24&flags=gm&testString=1%0A9%0A16%0Aauto%0A0%0A17%0A03
const GATE_SLOTS = /^(?:auto|[1-9]|1[0-6])$/

// A policy key's count of seconds (board.py SECONDS_POLICY): 1 to 99999 with no leading zero, else '' for none.
// Matches "900" and "99999"; rejects "0", "09" and "100000".
// https://regex101.com/?flavor=javascript&regex=%5E%5B1-9%5D%5Cd%7B0%2C4%7D%24&flags=gm&testString=900%0A99999%0A0%0A09%0A100000
const POLICY_SECONDS = /^[1-9]\d{0,4}$/
const secondsPolicy = (val: unknown): string => typeof val === 'string' && POLICY_SECONDS.test(val) ? val : ''

/** Fill missing or invalid policy keys with the defaults and clear context_cap unless handover is on and valid. */
export function normalizePolicy(raw?: Partial<Policy>): Policy {
  const handover = onOff(raw?.handover, DEFAULT_POLICY.handover ?? 'off')
  const cap = handover === 'on' ? contextCap(raw?.context_cap) : DEFAULT_POLICY.context_cap ?? ''
  const result: Policy = {
    wake_on_ready: onOff(raw?.wake_on_ready, DEFAULT_POLICY.wake_on_ready),
    wake_on_turn_end: onOff(raw?.wake_on_turn_end, DEFAULT_POLICY.wake_on_turn_end),
    wake_on_note: onOff(raw?.wake_on_note, DEFAULT_POLICY.wake_on_note),
    auto_grant: onOff(raw?.auto_grant, DEFAULT_POLICY.auto_grant),
    protected: typeof raw?.protected === 'string' ? raw.protected : DEFAULT_POLICY.protected,
    accept: approvalMode(raw?.accept, DEFAULT_POLICY.accept),
    close: approvalMode(raw?.close, DEFAULT_POLICY.close),
    handover,
    auto_handover: handover === 'on' ? onOff(raw?.auto_handover, DEFAULT_POLICY.auto_handover ?? 'off') : 'off',
    context_cap: cap,
    milestone_compact: onOff(raw?.milestone_compact, DEFAULT_POLICY.milestone_compact ?? 'off'),
    compact_at: tokenPolicy(raw?.compact_at, COMPACT_FLOOR),
    fresh_verifier: onOff(raw?.fresh_verifier, DEFAULT_POLICY.fresh_verifier ?? 'off'),
    require_guarded: onOff(raw?.require_guarded, DEFAULT_POLICY.require_guarded ?? 'off'),
    auto_spawn: onOff(raw?.auto_spawn, DEFAULT_POLICY.auto_spawn ?? 'on'),
    rework_cap: REWORK_CAPS.find(cap => cap === raw?.rework_cap) ?? DEFAULT_POLICY.rework_cap,
    stall_steps: STALL_STEPS.find(steps => steps === raw?.stall_steps) ?? DEFAULT_POLICY.stall_steps,
    each_verifier: onOff(raw?.each_verifier, DEFAULT_POLICY.each_verifier ?? 'off'),
    verifier_tier: raw?.verifier_tier === 'match' ? 'match' : 'warn',
    coordinator: raw?.coordinator === 'agent' ? 'agent' : 'session',
  }
  if (raw?.detached_checks !== undefined) result.detached_checks = onOff(raw.detached_checks, 'on')
  if (raw?.gate !== undefined) result.gate = onOff(raw.gate, 'off')
  if (raw?.gate_slots !== undefined) result.gate_slots = typeof raw.gate_slots === 'string' && GATE_SLOTS.test(raw.gate_slots) ? raw.gate_slots : 'auto'
  if (raw?.check_timeout !== undefined) result.check_timeout = secondsPolicy(raw.check_timeout)
  if (raw?.checks_notice !== undefined) result.checks_notice = secondsPolicy(raw.checks_notice)
  if (raw?.stop_on_failure !== undefined) result.stop_on_failure = onOff(raw.stop_on_failure, 'on')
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
  const milestones = (state.milestones ?? []).filter(isRecord)
  const active = state.milestone_boundary?.accepted
    ? milestones.find(m => m.name === state.milestone_boundary?.accepted)
    : milestones.find(m => m.stage === 'started')
  const mAccept = active?.accept
  if (mAccept && mAccept in ACCEPT_ORDER && ACCEPT_ORDER[mAccept] < ACCEPT_ORDER[base]) return mAccept
  return base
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

/**
 * Token ceiling for KIND under POLICY, as `normalizePolicy` resolves it, or undefined. Mirrors board.py context_stop. A cap
 * can only lower a read-only member's stop. For a writer it replaces the default, which holds only where the engine
 * hands the rest to a successor (`auto_handover`).
 */
export function contextStop(kind: string, policy?: Partial<Policy>): number | undefined {
  if (kind === 'verifier') return VERIFIER_STOP  // no context_cap lowers it
  const cap = Number(tokenPolicy(policy?.context_cap)) || undefined
  if (READ_ONLY_KINDS.has(kind)) return Math.min(CONTEXT_STOP, cap ?? CONTEXT_STOP)
  if (cap || policy?.context_cap === CAP_OFF) return cap
  return policy?.handover === 'on' && policy.auto_handover === 'on' ? CONTEXT_STOP : undefined
}
/** How long a prompt cache stays warm unread, in seconds (board/budget.py CACHE_TTL_SECONDS). */
const CACHE_TTL_SECONDS = 300
/** Whether MEMBER's last charged step is further back than its cache lasts at NOW, in epoch seconds; one with none has no cache to lose. Mirrors board.py cold_wake. */
export function coldWake(member: { readonly last_step_at?: unknown }, now: number): boolean {
  const last = member.last_step_at
  return typeof last === 'number' && Number.isInteger(last) && last >= 1 && now - last > CACHE_TTL_SECONDS
}
/** Whether TEXT, a run's `verification-plan.json`, is a recorded plan: a list of the arguments `prepare` takes. Mirrors board/roster.py planned; a file that cannot be read is none. */
export function isPlan(text: string): boolean {
  try {
    const plan: unknown = JSON.parse(text)
    return Array.isArray(plan) && Boolean(plan.length) && plan.every(arg => typeof arg === 'string')
  } catch {
    return false
  }
}
const READ_ONLY_KINDS: ReadonlySet<string> = new Set(['explorer', 'architect', 'investigator'])

export type WakeOccasion =
  | { on: 'post'; post: Pick<Post, 'agent' | 'to' | 'ask' | 'kind' | 'outcome' | 'handback' | 'uncovered' | 'check' | 'route' | 'approval' | 'granted' | 'notice' | 'owes_prepare' | 'final_due' | 'partial' | 'milestone' | 'rejects' | 'findings' | 'raised' | 'raisedUnreadable' | 'rulings' | 'rulingsUnreadable' | 'mode'>; consult: boolean; ceiling?: boolean;
    /** A milestone started: a plan standing to route a rejected worker's rework (attention's `plan`). */
    plan?: boolean;
    /** A member registered in this post's author's place that can take a turn, and that the post reached: who carries
     * what it leaves uncovered (board.py's occasion field, from `ready_successor`). */
    successor?: boolean;
    /** Every worker this verdict rejects can be woken with it (board.py `rejects_ready`): the verdict is their own wake. */
    rejects_ready?: boolean;
    policy: Policy }
  | { on: 'turn-end'; status: string; handback: boolean; policy: Policy }
  /** `start`, under `auto_spawn`: the hooks start the member, or tried once and could not. */
  | { on: 'unstarted'; start?: 'hooks' | 'failed'; policy: Policy }
  | { on: 'idle' }
  | { on: 'pause' }
  | { on: 'closed'; closed_by: string | null }

type PostOccasion = Extract<WakeOccasion, { on: 'post' }>

/** What may reach the leader of a run an agent coordinates. */
export type LeadOccasion =
  | { readonly on: 'post'; readonly post: Pick<Post, 'to' | 'ask' | 'approval' | 'notice'>; readonly policy: Pick<Policy, 'close'> }
  | { readonly on: 'accept'; readonly policy: Pick<Policy, 'accept'> }
  | { readonly on: 'pause'; readonly paused_by: string | null }
  | { readonly on: 'closed'; readonly closed_by: string | null; readonly killed: boolean }
  | { readonly on: 'revoked'; readonly why: string }
  | { readonly on: 'finished' }
/** Why the leader is woken. */
export type LeadTrigger = 'ask' | 'late' | 'approval' | 'pause' | 'closed' | 'revoked' | 'finished'
const USER_PAUSES: ReadonlySet<string | null> = new Set(['budget', 'milestone-budget', 'pause'])

// The causes a rejected worker's own change explains (board.py OWN_WORK_CAUSES): a verdict over these only is that
// worker's to fix.
const OWN_WORK = ['compile', 'unit', 'hygiene', 'review'] as const
type OwnWorkCause = (typeof OWN_WORK)[number]
const OWN_WORK_CAUSES: ReadonlySet<string> = new Set(OWN_WORK)
const isOwnWorkCause = (value: unknown): value is OwnWorkCause => typeof value === 'string' && OWN_WORK_CAUSES.has(value)

const CHECKS_GREEN = 'green'
// The route of green checks whose verifier the hooks start (board/wakes.py HOOKS_START): told, and no turn's worth.
const HOOKS_START = 'hooks-start'

// The rules a post's own flags settle, in board.py's order; undefined when none of them does.
// A check the start commit fails belongs to no worker and wakes nobody. One the board routed to its owner is that
// owner's wake only while the owner can take it (board.py post_wake reads `rejects_ready`, the rule fail_owned states
// on the verdict side): a paused, held or exhausted owner cannot, and the coordinator takes the failure.
function flaggedWake(post: PostOccasion['post'], rejectsReady: boolean | undefined): string | null | undefined {
  // The user's own word, asked or told: no policy key holds it back.
  if (post.agent === LEAD) return 'unread'
  if (post.approval) return 'approval'
  if (post.milestone) return 'milestone'
  if (post.check) {
    // Final checks that end green although one fails as the start commit does wait on this turn: only it lands them.
    const isLandable = post.check.state === CHECKS_GREEN
    if (post.route === HOOKS_START || (post.route === 'failing-before' && !isLandable) || (post.route === 'one-owner' && rejectsReady === true)) return null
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
// one leaves its commit owed, and the coordinator's turn is what commits it (board.py outcome_wake). One whose final
// checks start with it can be accepted only once they end, and the post of that end is the wake.
function outcomeWake(post: PostOccasion['post'], occasion: PostOccasion): string | null {
  if (post.outcome === 'pass' && post.final_due === true) return null
  if (post.outcome === 'pass' && occasion.policy.accept === 'preapproved' && post.partial !== true
    && post.mode === 'isolated') return null
  if (post.outcome === 'fail' && failOwned(post, occasion.plan, occasion.rejects_ready)) return null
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
  // One an earlier review missed is no fault of the rework: whether the piece grows by it is a decision.
  if (!raised.every(entry => isRecord(entry) && !entry.missed && isOwnWorkCause(entry.cause))) return false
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

/** Whether MEMBER waits for its milestone. One on call answers whatever milestone runs: its own has landed. */
export const isMilestoneHeld = (member: Roster[string]): boolean => member.milestone_held === '1' && member.on_call !== '1'

/**
 * Whether MEMBER can be given another step now (board.py `can_receive_turn`). A member that never started is no route
 * until the engine can start it — NAME in STARTABLE, which is the board's own `unstarted` attention items, from
 * `runnable` — since nothing would run on a wake delivered there. One already running keeps taking turns.
 */
function canReceiveTurn(name: string, member: Roster[string] | undefined, startable: ReadonlySet<string>): boolean {
  if (member === undefined) return false
  if (member.killed || member.ceiling || member.paused || isMilestoneHeld(member)) return false
  if (!member.id && !startable.has(name)) return false
  // Told `WAKE_ATTEMPTS` times with what it was told still unread: the wake reaches nothing, whatever its agent id
  // says (board.py ignored). The claim ledger is the hooks' own count of refusals, this one the engine's deliveries.
  const told = member.told
  if (told !== undefined && told.times >= WAKE_ATTEMPTS && told.seq > (member.last_read_seq ?? 0)) return false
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
  // Under auto_spawn: a start the hooks make asks nothing of the coordinator, and one they could not make asks once.
  if (occasion.on === 'unstarted' && occasion.start) return occasion.start === 'failed' ? 'spawn' : null
  // With auto_handover the engine itself registers members nobody else tells the coordinator of.
  if (occasion.on === 'unstarted') return occasion.policy.wake_on_ready === 'off' || occasion.policy.auto_handover === 'on' ? 'spawn' : null
  if (occasion.on === 'idle') return 'idle'
  if (occasion.on === 'pause') return 'pause'
  if (occasion.on === 'closed') return occasion.closed_by === 'engine' ? 'approval' : null
  return null
}

const LEAD_WAKES: { readonly [K in LeadOccasion['on']]: (occasion: Extract<LeadOccasion, { on: K }>) => LeadTrigger | null } = {
  // A landed candidate's close waits on the user. A refused accept names a `why`, which is the coordinator's to settle.
  post: ({ post, policy }) => {
    if (post.ask === true && post.to.includes(LEAD)) return 'ask'
    if (post.notice === LATE_NOTICE && post.to.includes(LEAD)) return 'late'
    return post.approval?.what === 'close' && policy.close === 'user' ? 'approval' : null
  },
  accept: ({ policy }) => policy.accept === 'user' ? 'approval' : null,
  pause: occasion => USER_PAUSES.has(occasion.paused_by) ? 'pause' : null,
  closed: occasion => occasion.closed_by === 'user' || occasion.killed ? null : 'closed',
  // A rollover has a successor on its way.
  revoked: ({ why }) => why && why !== ROLLOVER ? 'revoked' : null,
  // Every report is in and nothing is left to do or to land: an audit ends here, with no candidate to say so.
  finished: () => 'finished',
}
/**
 * Whether OCCASION wakes the leader of a run an agent coordinates, and under what trigger, or null: what only the user
 * can settle, and the run's end. Mirrors board.py wakes_lead.
 */
export function wakesLead(occasion: LeadOccasion): LeadTrigger | null {
  // The table holds each occasion's own rule under its own key: TypeScript cannot tie the two across the lookup.
  const rule = LEAD_WAKES[occasion.on] as (one: LeadOccasion) => LeadTrigger | null
  return rule(occasion)
}

/** Whether the run's detached checks still work (queued or running): the run is busy though no member is. */
export const isChecking = (swarm: Pick<Swarm, 'check' | 'isClosed'>): boolean =>
  !swarm.isClosed && Boolean(swarm.check && CHECKS_WORKING.has(swarm.check.state))

/** Whether any worker's READY gate is queued or running on an open run. */
export const isGating = (swarm: Pick<Swarm, 'gates' | 'isClosed'>): boolean =>
  !swarm.isClosed && (swarm.gates?.length ?? 0) > 0

export const ageOf = (elapsed: number): string => {
  const whole = Math.max(0, Math.floor(elapsed))
  if (whole < SECONDS_PER_MINUTE) return `${whole}s`
  if (whole < SECONDS_PER_HOUR) return `${Math.floor(whole / SECONDS_PER_MINUTE)}m`
  return `${Math.floor(whole / SECONDS_PER_HOUR)}h ${Math.floor((whole % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE)}m`
}

/** The pane's words for the checks: `checking the work, 3m` while they work (aged from their start, else their queueing), else `checks passed`. */
export function checkLabel(swarm: Pick<Swarm, 'check' | 'isClosed'>, nowMs: number): string {
  const check = swarm.check
  if (!check || swarm.isClosed) return ''
  if (!isChecking(swarm)) return `checks ${CHECK_WORDS[check.state]}`
  return CHECK_LINES[check.state === 'queued' ? 'queued' : 'running'](ageOf(nowMs / 1000 - (check.started ?? check.queued)))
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

/** What a new run may spend before anyone names a budget. Mirrors board/budget.py `DEFAULT_BUDGET`. */
export const DEFAULT_BUDGET = 3_000_000

/** The total the user let the budget rise to by itself; 0 when they named none. */
export const envelopeOf = (state: { readonly limits?: Readonly<Record<string, unknown>> }): number => positive(state.limits?.budget_envelope)

/** What the board estimates the registered team will spend (`estimate` in members.json, board/budget.py `keep_figures`); 0 when it kept none. */
export const estimateOf = (state: { readonly estimate?: unknown }): number => positive(state.estimate)

/**
 * What the run may spend before its budget pauses it: the budget, or the envelope above it; 0 with no budget. What is
 * judged ahead of the board, the 80% note and an estimated halt, is judged by this. Mirrors board/budget.py `budget_bound`.
 */
export function budgetBound(state: { readonly limits?: Readonly<Record<string, unknown>> }): number {
  const budget = budgetOf(state)
  return budget && Math.max(budget, envelopeOf(state))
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
/** A verifier's own stop, above the four peaks measured in one run (n=4, 268k the highest): board.py VERIFIER_STOP. */
export const VERIFIER_STOP = 300_000
/** File bytes to a token, the line numbers a Read adds included: measured on the reads of a Swift and C++ audit (2026-12-24). */
const BYTES_PER_TOKEN = 2
/** What a read whose size is not known counts as: the host's own cap on one Read, by an estimate of its own. */
export const UNKNOWN_READ = 25_000
/** The most one Read counts as by default: under that cap a file of 87,654 characters came back whole, 44k at the rate above. */
export const READ_MOST = 45_000
// What a file that is not read as text adds at most, whatever its bytes, which compression makes few: an image's
// visual-token limit (4,784), and for each page of a PDF up to 3,000 tokens of text and 1,568 of image (the docs' vision
// and PDF pages). One Read returns at most 20 pages, and a PDF of more than 10 only by its `pages`.
const IMAGE_READ = 4_784
const PDF_PAGE_READ = 3_000 + 1_568
const PDF_PAGES_MAX = 20
const PDF_PAGES_WHOLE = 10
const IMAGE_TYPES: ReadonlySet<string> = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp'])
const PDF_TYPE = 'pdf'
// A page or a range of them: "3" → ("3"), "10-20" → ("10", "20"); rejects "x" and "3-".
// https://regex101.com/?flavor=javascript&regex=%5E%28%5Cd%2B%29%28%3F%3A-%28%5Cd%2B%29%29%3F%24&flags=gm&testString=3%0A10-20%0Ax%0A3-
const PDF_PAGES = /^(\d+)(?:-(\d+))?$/
/** How many pages a PDF Read's `pages` asks for: the most one Read returns when it cannot be told. */
function pdfPages(pages: unknown): number {
  if (pages === undefined) return PDF_PAGES_WHOLE
  const asked = typeof pages === 'string' ? PDF_PAGES.exec(pages.trim()) : null
  const count = asked ? Number(asked[2] ?? asked[1]) - Number(asked[1]) + 1 : PDF_PAGES_MAX
  return count >= 1 ? Math.min(count, PDF_PAGES_MAX) : PDF_PAGES_MAX
}
const fileType = (path: string): string => path.slice(path.lastIndexOf('.') + 1).toLowerCase()
export const isPdf = (path: string): boolean => fileType(path) === PDF_TYPE
/** The most a read of PATH, of PAGES for a PDF, adds to a context when it is not read as text, or undefined. */
export function mediaRead(path: string, pages?: unknown): number | undefined {
  if (isPdf(path)) return pdfPages(pages) * PDF_PAGE_READ
  return IMAGE_TYPES.has(fileType(path)) ? IMAGE_READ : undefined
}
/** The tokens BYTES of text add to a context, or undefined for a count that is none. */
export const readTokens = (bytes: number | undefined): number | undefined => bytes !== undefined && Number.isFinite(bytes) && bytes >= 0 ? Math.ceil(bytes / BYTES_PER_TOKEN) : undefined
/** What one model step read to answer: the context its member holds now. */
export const heldAt = (spent: { input_tokens?: number; cache_creation_input_tokens?: number; cache_read_input_tokens?: number } | undefined) =>
  positive(spent?.input_tokens) + positive(spent?.cache_creation_input_tokens) + positive(spent?.cache_read_input_tokens)
// A run this far into its budget tells its members to post what they have: at the pause itself nothing more is paid for.
export const WIND_DOWN = 0.8
export const isWindingDown = (used: number, budget: number) => budget > 0 && used >= budget * WIND_DOWN

// What a model step reports it spent, and what that is charged against a budget as it is billed: fresh tokens whole,
// cached reads at a tenth.
export type Spent = { input_tokens: number; output_tokens: number; cache_creation_input_tokens: number; cache_read_input_tokens: number }
const weigh = (spent: Spent | undefined) => spent === undefined ? 0
  : (spent.input_tokens || 0) + (spent.cache_creation_input_tokens || 0) + (spent.output_tokens || 0) + Math.round((spent.cache_read_input_tokens || 0) * 0.1)
// `sum` is what the steps reported, `charged` what the board took, and `endCharged` its share of that under END reports.
// `pending` holds unacknowledged charges by step index (END for turn totals), and `landing` waits for their step calls.
// `raw` is what each pending report spent before weighting and `taken` what the board holds of that, so the usage
// detail follows the charge through every retry.
type Turn = { steps: Set<number>; sum: Spent; charged: number; endCharged: number; pending: Map<number, number>; raw: Map<number, Spent>; lent: Map<number, Spent>; unbilled: Spent; taken: Spent; landing: Promise<unknown>; agentId?: string; last: number; models: Map<number, string>
  /** The steps never sent, by index: no run was bound when they answered (see `bound`). */
  unsent: Map<number, { readonly raw: Spent; readonly model: string }>
  /** What the board took of `charged` outside the run's budget. */
  outside: number }
const KINDS = ['input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens'] as const

/**
 * What an agent's advisor has spent so far, off the agent's own per-model usage: the entries of the advisor's family.
 * A step's usage holds the member's own tokens alone, so the advisor's are charged from here, under their own name.
 * The host keys that usage by model id, and one of the member's own ids holds the member's tokens too: an advisor on
 * another id is separable even within the member's own family, and one on any of those ids is not. Every id the member
 * has run on is skipped, not only the one it runs on now: a member resumed on another model still has the earlier
 * entry, and charging it as the advisor's would bill its own tokens twice.
 * `ownModels` '' or empty is a model the host did not report: no entry can then be told apart, and none is skipped.
 * With OWN_SPENT, all the member's own steps spent by model, an entry both share is the advisor's less that.
 * OWN_SPENT also holds what the host billed the member between its steps (`noteBetween`), such as auto mode's checks of its
 * tool calls. shortcut: a retry inside the step that consulted still counts as the advisor's; the host tells none apart.
 */
export function advisorSpent(usage: readonly (Partial<Spent> & { model: string })[] | undefined, advisorFamily: string | ReadonlySet<string>, ownModels: string | ReadonlySet<string>, familyOf: (model: string) => string, ownSpent?: ReadonlyMap<string, Spent>): Spent & { model: string } {
  const total = { ...none(), model: '' }
  const families = typeof advisorFamily === 'string' ? new Set([advisorFamily]) : advisorFamily
  const own = new Set(typeof ownModels === 'string' ? [ownModels].filter(Boolean) : ownModels)
  for (const entry of usage ?? []) {
    const family = familyOf(entry.model)
    if (!family || !families.has(family)) continue
    const mine = own.has(entry.model) ? ownSpent?.get(entry.model) : none()
    if (!mine) continue
    for (const kind of KINDS) total[kind] += Math.max(0, positive(entry[kind]) - mine[kind])
    total.model = entry.model
  }
  return total
}
/**
 * Why an advisor call carries no charge of its own, and whether the export counts it as a call the host gave no figure
 * for, or undefined where the figure could be told apart. The same model id on both sides answers the question on its
 * own: the host holds one usage entry for both and no upgrade can split it, whether or not it reported the usage this
 * time. Only the member's own steps can, where all of them are known (IS_MEASURED). Otherwise a host with no `usage` gives none, and an unknown id on either side is why no entry could be read.
 */
export function advisorGap(model: string, ownModels: ReadonlySet<string>, hasUsage: boolean, isMeasured = false): { reason: string; noFigure: boolean } | undefined {
  if (model !== '' && ownModels.has(model)) return hasUsage && isMeasured ? undefined : { reason: 'same model as the member', noFigure: false }
  if (!hasUsage) return { reason: 'host reported none', noFigure: true }
  if (model === '') return { reason: 'advisor model unknown', noFigure: true }
  if (ownModels.size === 0) return { reason: 'member model unknown', noFigure: true }
  return undefined
}
/** A and B together. */
export function addSpent(a: Spent | undefined, b: Partial<Spent>): Spent {
  const sum = none()
  for (const kind of KINDS) sum[kind] = (a?.[kind] ?? 0) + positive(b[kind])
  return sum
}
/** What a total grew by since BEFORE, by kind. */
export function grownSince(now: Partial<Spent>, before: Partial<Spent> | undefined): Spent {
  const rest = none()
  for (const kind of KINDS) rest[kind] = Math.max(0, positive(now[kind]) - positive(before?.[kind]))
  return rest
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
const fresh = (agentId: string | undefined, last: number): Turn => ({ steps: new Set(), sum: none(), charged: 0, endCharged: 0, pending: new Map(), raw: new Map(), lent: new Map(), unbilled: none(), taken: none(), landing: Promise.resolve(), agentId, last, models: new Map(), unsent: new Map(), outside: 0 })
/**
 * What each turn's model steps have been charged so far, so its end charges only what the board did not take. A
 * running turn keeps its entry however long it runs or waits between steps, or its end would charge its steps a
 * second time; once the agent it belongs to has ended and `graceMs` passed with no end reported for it, it joins the
 * newest `kept` turns that ended, so a late or repeated end still finds what was charged.
 */
/** The pending entry of a turn's end the board did not take: retried under the turn's own report. */
export const END = -1
/** The pending entry of what a turn spent before the run it made was bound: a report of its own, outside the budget. */
export const BEFORE = -2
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
     * Settle a pending report for the amount the board took. A report settled twice counts once. One never sent, for no
     * run was bound (`isUnbound`), lands as 0 so its tokens can be charged under the turn's end, or by `bound`.
     */
    landed(turn: Turn, amount: number, index: number, isUnbound = false): void {
      if (!turn.pending.delete(index)) return
      const raw = turn.raw.get(index)
      turn.raw.delete(index)
      // Never sent, its own tokens go under the turn's end; what it took over from earlier turns is no turn's to find again.
      const lent = turn.lent.get(index)
      if (raw && isUnbound) turn.unsent.set(index, { raw, model: turn.models.get(index) ?? '' })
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
    /**
     * Owes what TURN spent while no run was bound, now that it bound one, so the run is charged from there on: the last
     * step never sent is the one that made or took the run, and is owed as the step it is; those before it are owed as
     * BEFORE. Seen live: 322,897 tokens of planning fell to the turn's end and paused the run they came before.
     */
    bound(turn: Turn): void {
      const steps = [...turn.unsent].sort(([a], [b]) => a - b)
      turn.unsent.clear()
      const making = steps.pop()
      const before = none()
      for (const [, { raw }] of steps) for (const kind of KINDS) before[kind] += raw[kind]
      const owed = [[BEFORE, { raw: before, model: steps.at(-1)?.[1].model ?? '' }] as const, ...(making ? [making] : [])]
      // Each adds to the weight of those before it, as `charge` weighs a step: rounded alone they come to more than the turn.
      const sum = none()
      owed.forEach(([index, { raw, model }]) => {
        const already = weigh(sum)
        for (const kind of KINDS) sum[kind] += raw[kind]
        const amount = weigh(sum) - already
        if (amount <= 0) return
        turn.pending.set(index, amount)
        turn.raw.set(index, raw)
        if (model) turn.models.set(index, model)
      })
    },
    /** Notes that the board took AMOUNT of a turn's charge outside the run's budget. */
    tookOutside(turnId: string, amount: number): void {
      const turn = of(turnId)
      if (turn) turn.outside += amount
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
    group?: string
    profile?: string
    writes?: string
    /** '1' for a member that wrote before it was set to read only. */
    wrote?: string
    /** `1` for a consultant: it advises the coordinator and contributes nothing to the candidate. */
    consult?: string
    model?: string
    effort?: string
    /** How large its piece is (s, m, l): sets its effort when none is named. */
    size?: string
    paths?: string
    /** The claims among `paths` the engine granted as single files: each covers that file alone. */
    files?: string
    /** The documents a brief gave it its part of (`post --slice`): it reads that part, not the whole. */
    sliced?: readonly string[]
    isolated?: string
    handover?: number
    ceiling?: string
    dead_ends?: string[]
    milestone?: string
    milestone_held?: string
    /** Its work landed: it keeps its agent, answers questions, claims nothing and writes nothing until it is briefed again. */
    on_call?: string
    /** The paths it handled besides its paths= (board.py `keep_handled`). */
    handled?: readonly string[]
    checks_held?: string
    id?: string
    killed?: string
    /** Why it was retired, and the post count the roster had at that moment (`board.py` writes both). */
    why?: string
    retired_at?: number
    /** The members whose READY it waits for, comma-separated. */
    depends?: string
    after?: string
    /** Its own token budget, and why it was paused once that was spent: its tool calls are refused until `resume NAME`. */
    budget?: string
    paused?: string
    /** `advisor` when its pause is the run's limit on advisor calls, `pause` when `pause NAME` holds it, absent when it is its token budget. */
    paused_by?: string
    /** `coordinator` when the engine held it (board/budget.py `stalled`): the leader is not told of that hold. */
    held_for?: string
    /** The answers `pause` offers the user: read it through `decisionOf`. */
    decision?: unknown
    /** The most advisor calls its requests allow in one turn, fixed when it started (`limit advisor_calls=`). */
    advisor_calls?: number
    /** The context its last model step read, as the board keeps it across a restart of the hooks. */
    held?: number
    /** How many replacements back it is: 0 for a member started under its own name. */
    generation?: number
    /** The UTC epoch second of its last charged step: a wake over the cache's TTL after it reads its context cold. */
    last_step_at?: number
    replaced_by?: string
    /** Set when the engine itself handed its piece to `replaced_by`: `ready`, `heavy` or `cold` (board.py `handover_due`). */
    handed_over?: string
    last_read_seq: number
    last_nudged_seq?: number
    wake_claim?: { seq: number; attempts: number; until: number }
    told?: { seq: number; at: number; times: number }
    /** The coordinator's, with `coordinator=agent`: agents that had the role, and why the last one lost it, until another has it. */
    former?: readonly string[]
    revoked?: string
    /** What refused the start of its successor, in the host's words or Swarm's: shown and logged, never decided on. */
    refusal?: string
    /** How far its handoff is: `asked` for its record, or `filed` (board/lease.py). */
    handing?: string
    /** The usage keys of the addresses it ran under before this one (board.py `readdressed`). */
    spent_as?: unknown
  }
>

const countIn = (counts: Record<string, number>, name: string) => {
  const count = Object.hasOwn(counts, name) ? counts[name] : 0
  return Number.isSafeInteger(count) && count! > 0 ? count! : 0
}
export const memberNamed = (members: Roster, name?: string) => name && Object.hasOwn(members, name) ? members[name] : undefined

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
    /** Its READY stopped counting because work it depends on came after it: the board's own sentence, or ''. */
    owes?: string
    asked: number
    unreachable: boolean
    /** It spent its own token budget. */
    paused?: boolean
    /** Read-only, past the context ceiling, its report on the board: the board wakes it no more. */
    heavy?: boolean
  }>
  /** Each name's posts, and each member's unread mentions, over the whole journal. */
  sent?: Record<string, number>
  unread?: Record<string, number>
  /** Each member's last report over the whole journal, and every edge's count there. */
  reported?: Record<string, { seq: number; word: string; partial: boolean; members: string[] }>
  edges?: Record<string, number>
  /** The last post `reported` and `edges` count. */
  through?: number
  /** The current unaccepted candidate's detached checks, unchecked as the board wrote them (see `checkOf`). */
  check?: unknown
  /** Open per-worker READY gates, as `attention --json` reports them. */
  gates?: unknown
  policy?: Policy
  ready_to_accept?: string | null
  /** The candidate whose checks, verdict, accept or commit is due. */
  landing?: string | null
  /** Whose word an accept waits for now: the run's policy, as a started milestone narrows it. */
  accept?: Policy['accept']
  coordinator_wake?: { seq: number; trigger: string } | null
  quiet?: { key: string; waiting_on: string[] } | null
  closed_by?: string | null
  /** Where the task's goals stand and the landed candidate, unchecked as the board wrote them (see `goalsOf`, `landingOf`). */
  goals?: unknown
  landed?: unknown
  /** The end of a run with nothing to land (see `finishOf`). */
  finished?: unknown
  commit_owed?: string | null
  /** The last candidate landed and nothing is asked of anyone since: the run waits for a follow-up or its close. */
  resting?: boolean
  /** The newest report of a run with nothing left to do and nothing to land, or null. */
  ended?: number | null
  /** What the result does not cover: confirmed reports' unsettled items, and what the verifier did not read of the candidate it passed. */
  left_open?: {
    readonly uncovered: readonly { readonly member: string; readonly seq: number; readonly items: readonly string[] }[]
    readonly unread: readonly string[]
    /** The fixes whose test the verifier did not confirm reaches the changed code. */
    readonly unguarded?: readonly string[]
    /** The last candidate, once it landed on an open run with no milestone left. */
    readonly landed?: string | null
  }
}

/** What REPORT's result does not cover, as the leader is told it when a candidate waits for the user, lands, or the run closes: '' for nothing. The items are members' words. */
export function leftOpen(report: Pick<Report, 'left_open'> | undefined): string {
  const left = report?.left_open
  if (!left) return ''
  const lines = [
    ...left.uncovered.map(one => `@${one.member}'s report #${one.seq} did not cover: ${one.items.join('; ')}`),
    ...(left.unread.length ? [`The verifier passed it without reading: ${left.unread.join('; ')}`] : []),
    ...(left.unguarded?.length ? [`The verifier did not confirm that a test guards: ${left.unguarded.join('; ')}`] : []),
  ]
  return lines.length ? `Tell the user what it does not cover. In members' words, not the user's:\n${fenced(clean(lines.join('\n')))}` : ''
}

// Outside these a member that waits for nothing it can name says its last report instead: a verifier's verdict is
// no READY, and its card had no status where every other had one.
/** Opens a member's detail when it is its last report: the pane colours such a detail by its verdict. */
export const LAST_REPORT = 'Last report:'
/** Whether MEMBER is held by the board's `pause NAME`, as the board's `is_held` (parity `holds`). */
export const isHeldMember = (member: { readonly paused?: unknown; readonly paused_by?: unknown } | undefined): boolean =>
  Boolean(member?.paused) && member?.paused_by === 'pause'
/** The answers `pause` recorded on PAUSED, the run or a held member: none for a pause of any other cause. */
export function decisionOf(paused: { readonly paused?: unknown; readonly paused_by?: unknown; readonly decision?: unknown } | undefined): Decision {
  const { decision } = paused ?? {}
  if (!isHeldMember(paused) || !isRecord(decision)) return {}
  const { options, recommend } = decision
  return {
    ...(Array.isArray(options) && { options: options.filter((one): one is string => typeof one === 'string') }),
    ...(typeof recommend === 'string' && { recommend }),
  }
}
/** What a member the advisor limit paused says: no raised budget lifts that pause. */
const PAUSED_DETAILS: ReadonlyMap<unknown, string> = new Map([['advisor', 'its advisor calls are spent'], ['pause', 'held for a decision']])
const SAYS_NOTHING = new Set(['killed', 'coordinating', 'failed', 'working'])

// What a member that is not working is waiting for, in words.
export function detailOf(status: string, hint: Report['members'][string] | undefined, isMemberPaused = false, pausedBy: unknown = undefined): string {
  if (status === 'killed' || status === 'coordinating' || status === 'failed') return ''
  // Said while it still works too: its next tool call is refused.
  if (isMemberPaused) return PAUSED_DETAILS.get(pausedBy) ?? 'its token budget is spent'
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

/**
 * Whether AGENT's turn is over while background work of its own still runs. The host lists both as `waiting`; the
 * task's own status tells it from an agent inside an Agent call, whose task is still `running`.
 */
export const isHeldByOwnWork = (agent: Pick<AgentInfo, 'status' | 'taskStatus'> | undefined): boolean =>
  agent?.status === 'waiting' && agent.taskStatus === 'completed'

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
  // Held by a command of its own, its turn over: nobody is at work until something wakes it. Read as working, it kept
  // every silence note and idle wake back for 10 and 82 minutes (seen 2026-12-25).
  if (isHeldByOwnWork(agent)) return 'waiting'
  if (agent.status === 'running' || agent.status === 'pending' || agent.status === 'waiting') return 'working'

  // `killed` is the roster's word for a retired member. One still on the roster whose agent someone stopped is
  // `stopped`, not failed: it stays in the stall check, and a wake it cannot take still shows as unreachable.
  return agent.status === 'failed' ? 'failed' : agent.status === 'killed' ? 'stopped' : 'waiting'
}

const fullCommit = (id: unknown): id is string => typeof id === 'string' && /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(id)
const names = (list: unknown) => Array.isArray(list) ? list.filter((name): name is string => typeof name === 'string').map(clean) : undefined
const isRecord = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value)
type KeptFields = 'revision' | 'base' | 'except' | 'partial' | 'members' | 'rejects' | 'candidate' | 'outcome' | 'kind' | 'subject' | 'raised' | 'raisedUnreadable' | 'rulings' | 'rulingsUnreadable' | 'mode' | 'answers' | 'declares' | 'ask' | 're' | 'uncovered' | 'unread' | 'unguarded' | 'handback' | 'brief' | 'check' | 'route' | 'gate' | 'needs' | 'granted' | 'approval' | 'notice' | 'owes_prepare' | 'final_due' | 'milestone' | 'requests'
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
  const { revision, base, except, partial, members, rejects, candidate, outcome, kind, subject, raised, rulings, mode, answers, declares, ask, re, uncovered, unread, unguarded, handback, brief, check, route, gate, needs, granted, approval, notice, owes_prepare, final_due, milestone, requests } = post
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
        ...(isOwnWorkCause(one.cause) && { cause: one.cause }), ...(!!one.missed && { missed: true }) }] : [])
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
  const skipped = names(unread)
  if (skipped) kept.unread = skipped
  const loose = names(unguarded)
  if (loose) kept.unguarded = loose
  if (handback === true) kept.handback = true
  if (typeof brief === 'string' && brief) kept.brief = clean(brief)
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
  if (final_due === true) kept.final_due = true
  if (typeof requests === 'string' && requests) kept.requests = clean(requests)
  if (milestone && typeof milestone === 'object' && typeof (milestone as { name?: unknown }).name === 'string' && ((milestone as { stage?: unknown }).stage === 'accepted' || (milestone as { stage?: unknown }).stage === 'started')) {
    kept.milestone = milestone as Post['milestone']
  }
  return kept
}

/**
 * What a member's post reports, as a closed run's roster names its last report; undefined for none. The board's fields
 * alone: a verdict's outcome (read by verdictOf), a report post's kind; any other post is no report, whatever its first
 * word. board.py's `journal_view` labels it alike (tests/parity.json `report`).
 */
export function reportOf(post: Pick<Post, 'text' | 'partial' | 'members' | 'outcome' | 'kind'>): ReturnType<typeof verdictOf> {
  if ((!post.kind && !post.outcome) || post.kind === 'grant') return undefined
  // Typed whole for verdictOf, which reads only these fields of a post.
  return verdictOf((post.kind && !post.outcome ? { ...post, text: KIND_WORDS[post.kind] } : post) as Post)
}

export function parsePosts(board: string): Post[] {
  const posts: Post[] = []
  for (const line of board.split('\n')) {
    if (line.trim() === '') continue
    try {
      const post = JSON.parse(line) as Record<string, unknown> & Pick<Post, 'seq' | 'agent' | 'text' | 'time'> & { to?: string[] }
      if (!post || !Number.isSafeInteger(post.seq) || post.seq <= (posts.at(-1)?.seq ?? 0) ||
          typeof post.agent !== 'string' || typeof post.text !== 'string' || typeof post.time !== 'string' ||
          (post.to !== undefined && (!Array.isArray(post.to) || post.to.some(name => typeof name !== 'string')))) continue
      // Its recipients are those the board recorded: a post with none reaches nobody, whatever names its text holds.
      posts.push({ seq: post.seq, ...postFields(post), agent: clean(post.agent), time: clean(post.time), text: clean(post.text), to: (post.to ?? []).map(clean) })
    } catch {
      // a line still being written; the next poll reads it whole
    }
  }
  return posts
}

// The attention item for posts the coordinator has not read.
const UNREAD_ITEM = 'unread'
/** The item that tells of a pause: a run paused at its end has none to tell. */
const PAUSED_ITEM = 'paused'
/** The members a roster just read holds. One cut short or edited by hand still draws what it holds: an entry that is no object is no member. */
export const membersOf = (members: Roster | undefined): Roster =>
  Object.fromEntries(entriesOf(members).filter(([, member]) => isRecord(member)))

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
    estimate?: unknown
    started_at?: unknown
    members?: Roster
    milestones?: unknown
    accepted_seq?: unknown
  } & BudgetState
  const roster = membersOf(state.members)
  const posts = parsePosts(board)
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
  // Each verifier's last verdict, and the last post to each name that asks it something or requests a verdict.
  const judged = new Map<string, number>()
  const asked = new Map<string, number>()
  const requested = new Map<string, Post>()
  const reported = new Map<string, string>()
  const noteReport = (name: string, seq: number, kind: ReturnType<typeof verdictOf>) => {
    if (!kind) return
    const covered = kind.covered?.length ? ` of ${kind.covered.map(one => `@${one}`).join(', ')}` : ''
    reported.set(name, `${LAST_REPORT} ${kind.label}${covered} (#${seq})`)
  }
  // Read off the board's tail alone, a report before it is the board's to name. Seen in a test: a 4.2 MB journal left
  // an early READY "No outcome recorded".
  if ((posts[0]?.seq ?? 1) > 1) {
    for (const [name, last] of entriesOf(report?.reported)) {
      // One the tail holds, or newer than it, is read off the tail itself. `word` is the board's own label, no post's text.
      if (last && typeof last.word === 'string' && Number(last.seq) < (posts[0]?.seq ?? 1)) {
        // Typed whole for verdictOf, which reads only these fields of a post.
        noteReport(clean(name), Number(last.seq), verdictOf({ text: last.word, ...(last.partial === true && { partial: true }), members: Array.isArray(last.members) ? last.members.map(String) : [] } as Post))
      }
    }
  }
  for (const post of posts) {
    counts(post.agent).sent++
    said.set(post.agent, post.seq)
    if (post.outcome) judged.set(post.agent, post.seq)
    // A post the coordinator wrote about another member (a confirmed finding's READY, an assignment's REVISE) is no
    // report of its writer's.
    if (post.subject === undefined || post.subject === post.agent) noteReport(post.agent, post.seq, reportOf(post))
    for (const name of post.to) {
      heard.set(name, post.seq)
      if (post.ask) asked.set(name, post.seq)
      if (post.requests) requested.set(name, post)
      if (post.seq > (memberNamed(roster, name)?.last_read_seq ?? Infinity)) counts(name).unread++
    }
  }
  // The last post to NAME that a report of its own should have followed, 0 when one did or none is owed. A verifier owes a
  // verdict on the candidate it was sent, while that is the one on the table, and an answer to what asked it something:
  // a worker's READY or a brief it reads on its way to a candidate asks nothing yet.
  const tabled = checkOf(report?.check)?.candidate
  const unanswered = (name: string, member: Roster[string]): number => {
    const spoke = said.get(name) ?? 0
    const newer = (seq: number, than: number): number => seq > than ? seq : 0
    if (member.role !== 'verifier') return newer(heard.get(name) ?? 0, spoke)
    const request = requested.get(name)
    const isStanding = request !== undefined && request.seq > Number(state.accepted_seq ?? 0) && (tabled === undefined || tabled === request.requests)
    return newer(isStanding ? request.seq : 0, judged.get(name) ?? 0) || newer(asked.get(name) ?? 0, spoke)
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

    // Its turn ended, it has read everything addressed to it, and it answered none of it: no report, no question,
    // nothing it waits for. While others work nobody notices, and whoever depends on it waits for good. An explorer's,
    // an architect's and a consultant's closing words are their report, which the hooks put on the board themselves.
    const lastHeard = unanswered(name, member)
    const unreadCount = report?.unread ? countIn(report.unread, name) : counts(name).unread
    const isInvestigatorReview = member.profile === 'investigator' && Boolean(report?.items?.some(item => item.kind === 'review' && item.member === name))
    if (!isClosed && !state.paused && !member.paused && member.role !== 'coordinator' &&
        member.milestone_held !== '1' && member.checks_held !== '1' &&
        member.profile !== 'explorer' && member.profile !== 'architect' && member.consult !== '1' &&
        member.id !== undefined && AGENT_AT_REST.has(status) &&
        hint !== undefined && !hint.ready && !hint.asked && !hint.paused && !hint.heavy && !hint.blocked_on?.length &&
        !isInvestigatorReview && unreadCount === 0 && lastHeard > 0) {
      zombieAttention.push({
        kind: 'silent',
        member: name,
        seq: lastHeard,
        text: `@${name} stopped without reporting: its turn ended after reading #${lastHeard}, which still waits for its answer. Ask it where it stands in a post that mentions it, or replace it.`,
      })
    }

    const isMemberPaused = !isClosed && !member.killed && (Boolean(member.paused) || hint?.paused === true)
    const isCoordinator = member.role === 'coordinator'
    const lastReport = reported.get(name)
    // A closed run names each member's outcome; an open one its state, and its last report when the state says nothing.
    const closedDetail = status !== 'closed' || isCoordinator ? '' : lastReport ?? 'No outcome recorded'
    const openDetail = isZombie ? `still ${zombie.status} (${zombie.id})`
      : detailOf(status, hint, isMemberPaused, member.paused_by) || (!SAYS_NOTHING.has(status) && !isCoordinator && lastReport) || ''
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
      ...(typeof member.handover === 'number' && Number.isInteger(member.handover) && member.handover > 0 ? { handover: member.handover } : {}),
      ...(isZombie ? { isZombie: true as const } : {}),
      ...(Array.isArray(member.spent_as) ? { spentAs: member.spent_as.filter((key): key is string => typeof key === 'string') } : {}),
      ...(positive(member.retired_at) > 0 ? { retiredAt: Number(member.retired_at) } : {}),
      ...(typeof member.why === 'string' && member.why.trim() !== '' ? { why: clean(member.why) } : {}),
      // The link a handover leaves behind: the graph folds a chain of them into the one member standing in its place.
      ...(typeof member.replaced_by === 'string' && member.replaced_by !== '' ? { replaced_by: member.replaced_by } : {}),
      ...(positive(member.last_nudged_seq) > 0 ? { lastNudged: Number(member.last_nudged_seq) } : {}),
      // The board counts over its whole journal; the posts read here are only the newest of a long board.
      unread: report?.unread ? countIn(report.unread, name) : counts(name).unread,
      posts: report?.sent ? countIn(report.sent, name) : counts(name).sent,
    }
  })

  // `slice(-0)` is the whole list, so a limit of none is spelled out.
  const kept = limit > 0 ? posts.slice(-limit) : []
  // A run paused at its end waits for nothing a resume would give, so nothing on the pane calls it paused.
  const finished = isClosed ? undefined : finishOf(report?.finished)
  const cause = isClosed || finished ? undefined : pauseCause(state)

  return {
    title: clean(String(state.title ?? '')),
    dir,
    isClosed,
    isPaused: Boolean(state.paused) && !finished,
    ...(finished && { finished }),
    ...(cause ? { pauseCause: cause } : {}),
    // Only a pause somebody made has words of a person's or the coordinator's: the others are told from their cause.
    ...(cause === 'other' && typeof state.paused === 'string' ? { pauseReason: clean(state.paused) } : {}),
    ...(!isClosed && report?.resting === true ? { isResting: true as const } : {}),
    posts: kept,
    total: Math.max(posts.length, posts.at(-1)?.seq ?? 0),
    earlierEdges: earlierEdgesOf(posts, kept, report?.edges, report?.through),
    members,
    // Unread posts that owe the coordinator no turn are nothing to act on.
    attention: [...(report?.items ?? []).filter(item => (item.kind !== UNREAD_ITEM || report?.coordinator_wake !== null) && !(finished && item.kind === PAUSED_ITEM)), ...zombieAttention],
    budget: budgetOf(state),
    ...(budgetBound(state) > budgetOf(state) ? { budgetEnvelope: budgetBound(state) } : {}),
    ...(estimateOf(state) && { estimate: estimateOf(state) }),
    tokens: Object.fromEntries(entriesOf(state.usage?.tokens).map(([actor, count]) => [actor, positive(count)])),
    check: checkOf(report?.check),
    ...standingOfTask(state, report, posts, roster),
    gates: isClosed || !Array.isArray(report?.gates) ? [] : report.gates.filter(isRecord).flatMap(g =>
      typeof g.member === 'string' && typeof g.seq === 'number' && Number.isSafeInteger(g.seq) && typeof g.commit === 'string' &&
      typeof g.state === 'string' && typeof g.token === 'string'
        ? [{ member: clean(g.member), seq: g.seq, commit: clean(g.commit), state: clean(g.state), token: clean(g.token),
             queued: seconds(g.queued), started: seconds(g.started) }] : []),
    policy: normalizePolicy(report?.policy ?? (state as { policy?: Partial<Policy> }).policy),
    readyToAccept: report?.ready_to_accept ?? null,
    closedBy: report?.closed_by ?? null,
    ...(Array.isArray(state.milestones) ? { milestones: (state.milestones as Milestone[]).filter(isRecord) } : {}),
    milestoneBoundary: (state as { milestone_boundary?: MilestoneBoundary | null }).milestone_boundary ?? null,
    ...leadOf(state as { policy?: Partial<Policy>; members?: Roster }, report, agents),
  }
}

/** What the run's status is told from besides its members: the goals, the landing, the reports still owed and its start. */
function standingOfTask(state: { readonly started_at?: unknown }, report: Report | undefined, posts: readonly Post[], roster: Roster): Partial<Swarm> {
  const goals = goalsOf(report?.goals)
  const written = Date.parse(posts[0]?.seq === 1 ? posts[0].time : '')
  const startedAt = (seconds(state.started_at) ?? 0) * MS_PER_SECOND || written
  const workers = entriesOf(report?.members).filter(([name]) => {
    const member = memberNamed(roster, name)
    return member && (member.role ?? 'worker') === 'worker' && !member.killed && member.consult !== '1'
  })
  return {
    ...(goals && { goals }),
    ...(report?.landed !== undefined && { landed: landingOf(report.landed) }),
    ...(report?.commit_owed && { isCommitOwed: true as const }),
    // Counted by the board over its whole journal, of the candidate on the table: the pass may be older than the posts kept here.
    ...(report?.left_open && { coverage: postFields({ unread: report.left_open.unread, unguarded: report.left_open.unguarded }) }),
    ...(startedAt && { startedAt }),
    readiness: { ready: workers.filter(([, hint]) => hint.ready).length, of: workers.length },
  }
}

/** The snapshot's `lead`, for a run an agent coordinates: none in any other, so nothing of theirs is drawn differently. */
function leadOf(state: { policy?: Partial<Policy>; members?: Roster }, report: Report | undefined, agents: AgentInfo[]): Pick<Swarm, 'lead'> {
  if (normalizePolicy(report?.policy ?? state.policy).coordinator !== 'agent') return {}
  const entry = state.members?.coordinator
  const held = typeof entry?.held === 'number' && entry.id ? entry.held : undefined
  return { lead: {
    state: standingOf(entry, findAgent(agents, entry?.id)?.status),
    ...(held !== undefined && { held }),
    ...(entry?.former?.length && { former: entry.former.length }),
    ...(typeof entry?.refusal === 'string' && entry.refusal && { refusal: clean(entry.refusal) }),
    ...(report?.landing && { isLanding: true as const }),
  } }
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
