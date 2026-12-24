// Where a run stands, in the person's words: one source for the status line under the prompt, the band's badge, the
// pane's header and the notices. Pure, and read off the snapshot's fields alone: nothing here costs a model step.
import type { GoalState, Goals, Post, ReturnReason, Swarm } from '../types'
import { COORDINATOR, LEAD, isTeamWorking, openAsks } from './lease'
import { acceptPolicy, ageOf, isChecking, isGating, tokensUsed } from './roster'
import { clip, compact, counted } from './text'

export type RunTone = 'calm' | 'good' | 'waiting' | 'bad'
/** What only the person can move on. `question` goes to the leader first, so it is shown and never notified of. */
export type WaitKind = 'budget' | 'accept' | 'pause' | 'returned' | 'close' | 'question'
/** One wait of the person's: KEY names this very occasion, so it is told once; SEQ is the post that shows it, 0 for none. */
export interface UserWait {
  readonly kind: WaitKind
  readonly key: string
  readonly seq: number
  /** What happened, what else there is to know of it, and the step that moves it on where this conversation drives the run. */
  readonly what: string
  readonly detail: string
  readonly step: string
}
/** ON names what the text already says, so no line beside it says it again. */
export interface RunPhase { readonly text: string; readonly tone: RunTone; readonly on?: 'checks' | 'members' }

/** Opens the key of every wait a pause makes. */
export const PAUSE_KEY = 'pause:'
const MS_PER_SECOND = 1000
const SECONDS_PER_MINUTE = 60
const COMMIT_SHOWN = 7
const COMMAND_SHOWN = 40
const REASON_SHOWN = 80
const COVERAGE_SHOWN = 160
// How many goals a notice names of those left over: the Goals tab has them all.
const GOALS_NAMED = 3
const PERCENT = 100
const SETTLED: ReadonlySet<GoalState> = new Set(['landed', 'done'])
const VERIFIED: ReadonlySet<GoalState> = new Set([...SETTLED, 'verified'])

/** The goals settled of all there are, or undefined when there is none to count. */
export function goalCount(goals: Goals | undefined): { readonly done: number; readonly of: number } | undefined {
  return goals?.items.length ? { done: goals.items.filter(goal => SETTLED.has(goal.state)).length, of: goals.items.length } : undefined
}

/** `3 of 5 goals done`; the members' scopes are counted under their own word when no goal was registered. */
export function goalText(goals: Goals | undefined, reached: ReadonlySet<GoalState> = SETTLED, word = 'done'): string {
  if (!goals?.items.length) return ''
  return `${goals.items.filter(goal => reached.has(goal.state)).length} of ${goals.items.length} ${goals.registered ? 'goals' : 'scopes'} ${word}`
}

export interface BudgetSplit { readonly total: number; readonly percent: number; readonly leader: number; readonly coordinator: number; readonly team: number }
export function budgetSplit(shown: Pick<Swarm, 'tokens' | 'budget'>): BudgetSplit {
  const total = tokensUsed(shown.tokens)
  const [leader, coordinator] = [shown.tokens[LEAD] ?? 0, shown.tokens[COORDINATOR] ?? 0]
  return { total, percent: shown.budget ? Math.round(total / shown.budget * PERCENT) : 0, leader, coordinator, team: Math.max(0, total - leader - coordinator) }
}

/** An age by the minute: the line it stands on changes once a minute, never with each second. */
const minutesOf = (seconds: number): string => seconds < SECONDS_PER_MINUTE ? '<1m' : ageOf(seconds)

/** How long the run took so far, stopped at its landing until more is asked for; '' when its start is unknown. */
export function elapsedText(shown: Pick<Swarm, 'startedAt' | 'landed' | 'isClosed' | 'members'>, now: number): string {
  const landedAt = shown.landed?.final && shown.landed.at && !isTeamWorking(shown) ? shown.landed.at * MS_PER_SECOND : 0
  if (!shown.startedAt || !now || (shown.isClosed && !landedAt)) return ''
  const end = landedAt || now
  return minutesOf(Math.max(0, end - shown.startedAt) / MS_PER_SECOND)
}

/** The toast each return to the leader shows, once; a planned handover shows none. */
const RETURN_TOASTS = {
  unreachable: 'Swarm: the coordinator could not be reached, so this conversation has the run again.',
  replaced: 'Swarm: the coordinator was replaced and no new one has started, so this conversation has the run again.',
  unknown: 'Swarm: the coordinator no longer has the run, and no reason was recorded. This conversation has it again.',
} as const satisfies Record<ReturnReason, string>
const RETURNED_WHAT = {
  unreachable: 'the coordinator could not be reached',
  replaced: 'the coordinator was replaced and no new one has started',
  unknown: 'the coordinator no longer has the run',
} as const satisfies Record<ReturnReason, string>
const PAUSED_WAITS = {
  budget: { kind: 'budget', what: 'the token budget is spent', step: 'name a new total in the chat, or press +500k & resume on the Swarm Board' },
  'milestone-budget': { kind: 'budget', what: 'a milestone\'s token budget is spent', step: 'type a new one in the chat' },
  boundary: { kind: 'pause', what: 'a milestone landed, and the next has not started', step: 'say in the chat to go on' },
  other: { kind: 'pause', what: 'the run is paused', step: 'resume it to go on' },
} as const satisfies Record<NonNullable<Swarm['pauseCause']>, Pick<UserWait, 'kind' | 'what' | 'step'>>

const isAnyWorking = (shown: Pick<Swarm, 'members'>): boolean => shown.members.some(one => one.status === 'working' || one.status === 'coordinating')

/** `goalText`, and the registered goals that did not get as far: `4 of 5 goals done. Not done: Pushed to the PR`. */
function tally(goals: Goals | undefined, reached: ReadonlySet<GoalState>, word: string): string {
  const left = goals?.registered ? goals.items.filter(goal => !reached.has(goal.state)).map(goal => goal.label) : []
  const more = left.length > GOALS_NAMED ? ` and ${left.length - GOALS_NAMED} more` : ''
  return [goalText(goals, reached, word), left.length ? `Not ${word}: ${left.slice(0, GOALS_NAMED).join(', ')}${more}` : ''].filter(Boolean).join('. ')
}

/** What VERDICT says its verifier could not vouch for, a line for each field that lists something. */
export const coverageLines = (verdict: Pick<Post, 'unread' | 'unguarded'>): readonly string[] => [
  ...(verdict.unread?.length ? [`Not read by the verifier: ${verdict.unread.join('; ')}`] : []),
  ...(verdict.unguarded?.length ? [`No test confirmed to guard: ${verdict.unguarded.join('; ')}`] : []),
]
/** `coverageLines` of the pass of CANDIDATE, for whoever decides on that work; '' for nothing. */
function coverageText(posts: Swarm['posts'], candidate: string | null | undefined): string {
  const pass = posts.findLast(post => post.outcome === 'pass' && post.candidate === candidate)
  return pass ? coverageLines(pass).map(line => clip(line, COVERAGE_SHOWN)).join('. ') : ''
}

/** What waits on the person in SHOWN, the first thing to do first; none in a closed run. */
export function userWaits(shown: Swarm): readonly UserWait[] {
  if (shown.isClosed || !shown.dir) return []
  const standing = shown.lead?.state
  const landed = shown.landed
  const isAccept = Boolean(shown.readyToAccept) &&
    acceptPolicy({ policy: shown.policy, milestones: shown.milestones, milestone_boundary: shown.milestoneBoundary }) === 'user'
  // The landing is told once the turn that made it has ended: what it still records (a push, a comment) belongs in it.
  const isClose = landed?.final && shown.policy?.close === 'user' && !shown.isPaused && !isAnyWorking(shown) && !isChecking(shown) && !isGating(shown)
  const paused = shown.isPaused ? PAUSED_WAITS[shown.pauseCause ?? 'other'] : undefined
  return [
    // A boundary Swarm compacts at moves on by itself.
    ...(paused && !(shown.pauseCause === 'boundary' && shown.policy?.milestone_compact === 'on')
      ? [{ ...paused, key: `${PAUSE_KEY}${shown.pauseCause ?? 'other'}:${shown.milestoneBoundary?.accepted ?? ''}`, seq: 0, detail: shown.pauseReason ?? '' }] : []),
    ...(isAccept ? [{ kind: 'accept' as const, key: `accept:${shown.readyToAccept}`, seq: 0, detail: [`Candidate ${shown.readyToAccept}`, tally(shown.goals, VERIFIED, 'verified'), coverageText(shown.posts, shown.readyToAccept)].filter(Boolean).join('. '), what: 'the work is verified and waits for approval', step: '/swarm-approve accept' }] : []),
    ...(standing?.kind === 'returned' ? [{ kind: 'returned' as const, key: `returned:${shown.lead?.former ?? 0}:${standing.why}`, seq: 0,
      what: RETURNED_WHAT[standing.why], detail: shown.lead?.refusal ? `What refused the start: ${shown.lead.refusal}` : '', step: 'ask in the chat for a new coordinator' }] : []),
    ...(isClose ? [{ kind: 'close' as const, key: `close:${landed.candidate}`, seq: 0,
      what: `the work landed${landed.commit ? ` as ${landed.commit.slice(0, COMMIT_SHOWN)}` : ''}`, detail: [tally(shown.goals, SETTLED, 'done'), coverageText(shown.posts, landed.candidate)].filter(Boolean).join('. '), step: '/swarm-approve close, or ask for more' }] : []),
    ...(shown.lead ? openAsks(shown.posts).map(post => ({ kind: 'question' as const, key: `question:${post.seq}`, seq: post.seq,
      what: `@${post.agent} asks a question (#${post.seq})`, detail: '', step: 'answer in the chat' })) : []),
  ]
}

/** The checks' own words: how long they have run, which one runs and its place. AGE writes the seconds. */
export function checkText(shown: Pick<Swarm, 'check' | 'isClosed'>, now: number, age: typeof minutesOf = minutesOf): string {
  const { check } = shown
  if (!check || !isChecking(shown)) return ''
  const { step } = check
  const place = check.state === 'running' && step ? ` (${step.index} of ${step.count}: ${clip(step.command, COMMAND_SHOWN)})` : ''
  return `checks ${check.state} ${age(Math.max(0, now / MS_PER_SECOND - (check.started ?? check.queued)))}${place}`
}

/** WAIT in a few words: a pause somebody made is told by the reason they gave. */
const inShort = (wait: UserWait): string => wait.kind === 'pause' && wait.detail ? clip(wait.detail, REASON_SHOWN) : wait.what

/** Whether a verdict on the candidate on the table was given: its checks then wait for no one's. */
const isJudged = ({ check, posts }: Pick<Swarm, 'check' | 'posts'>): boolean => posts.some(post => post.outcome !== undefined && post.candidate === check?.candidate)
const FAILED_CHECKS: ReadonlySet<string> = new Set(['code-failure', 'timeout', 'infrastructure'])
const readyCount = (shown: Swarm): string => shown.readiness?.of ? `${shown.readiness.ready} of ${shown.readiness.of} ready` : ''
const readyText = (shown: Swarm): string => shown.readiness?.of ? `, ${readyCount(shown)}` : ''

/**
 * What the run does now, the first that holds: what waits on the person outranks the work that goes on. IS_DRIVEN: this
 * conversation drives it. AGE writes the checks' seconds: whole minutes where the line should rest, exact on the pane.
 */
export function runPhase(shown: Swarm, now: number, isDriven = true, age: typeof minutesOf = minutesOf): RunPhase {
  if (shown.isClosed) return { text: 'closed', tone: 'calm' }
  const isIdle = !isAnyWorking(shown)
  const wait = userWaits(shown).find(one => one.kind !== 'question' || isIdle)
  if (wait?.kind === 'pause') return { text: `paused: ${inShort(wait)}`, tone: 'waiting' }
  if (wait) return { text: `${isDriven ? 'needs you' : 'waits for the user'}: ${wait.what}`, tone: 'waiting' }
  const team = shown.members.filter(one => one.role !== COORDINATOR && one.status !== 'killed')
  const working = team.filter(one => one.status === 'working')
  const isVerifying = working.length > 0 && working.every(one => one.role === 'verifier')
  const isGreen = shown.check?.state === 'green'
  const rows: readonly (readonly [holds: unknown, text: () => string, tone: RunTone, on?: RunPhase['on']])[] = [
    [shown.isPaused, () => 'paused between milestones', 'calm'],
    [isChecking(shown), () => checkText(shown, now, age), 'good', 'checks'],
    [isVerifying && isGreen, () => 'checks passed, verifying', 'good', 'checks'],
    [isVerifying, () => 'verifying', 'good'],
    [working.length, () => `${counted(working.length, 'member')} working${readyText(shown)}`, 'good', 'members'],
    [isGating(shown), () => 'checking a member\'s commit', 'good'],
    [shown.readyToAccept || shown.isCommitOwed, () => 'verified, landing', 'good'],
    [shown.check && FAILED_CHECKS.has(shown.check.state), () => 'checks failed', 'bad', 'checks'],
    [isGreen && !isJudged(shown), () => 'checks passed, waiting for the verdict', 'good', 'checks'],
    [shown.landed?.final, () => isIdle ? 'landed, open for follow-ups' : 'landed, finishing up', 'good'],
    [!team.some(one => one.id !== undefined), () => 'started, no member at work yet', 'calm'],
    // What follows is read off the board's report: without one, waiting is a guess and is not said as a fact.
    [shown.attentionUnavailable, () => 'nobody working, and the board\'s report could not be read', 'waiting'],
  ]
  const row = rows.find(([holds]) => holds)
  return row ? { text: row[1](), tone: row[2], on: row[3] } : { text: `waiting${readyText(shown)}`, tone: 'calm' }
}

export function budgetText(shown: Pick<Swarm, 'tokens' | 'budget' | 'budgetEnvelope'>): string {
  const { total } = budgetSplit(shown)
  if (!total && !shown.budget) return ''
  if (!shown.budget) return `${compact(total)} tokens`
  return `${compact(total)} of ${compact(shown.budget)} tokens${shown.budgetEnvelope ? ` · envelope ${compact(shown.budgetEnvelope)}` : ''}`
}

/** The one line a run is told by, wherever it is told: `2 members working, 1 of 3 ready · 1 of 4 goals done · 1.2M of 5M tokens · 24m`. */
export const runLine = (shown: Swarm, now: number, isDriven = true, age: typeof minutesOf = minutesOf): string =>
  [runPhase(shown, now, isDriven, age).text, runFigures(shown, now)].filter(Boolean).join(' · ')
/** The line without its phase, for a place that says the phase itself. */
export const runFigures = (shown: Swarm, now: number): string =>
  [goalText(shown.goals), budgetText(shown), elapsedText(shown, now)].filter(Boolean).join(' · ')

/**
 * What the band says beside its button: the run's one line, less what the button's badge says itself (that something
 * waits, and how many members work). The app may draw no status line, so a phase left out here is seen nowhere.
 */
export function bandLine(shown: Swarm, now: number): string {
  if (!shown.dir || shown.isClosed) return ''
  const [first] = userWaits(shown)
  const phase = runPhase(shown, now)
  const doing = phase.on === 'members' ? readyCount(shown) : phase.text
  return [first ? inShort(first) : doing, runFigures(shown, now)].filter(Boolean).join(' · ')
}

/** The notice of WAIT, for a toast and the system's own; none for a question, which wakes the leader. */
export function noticeOf(wait: UserWait, shown: Swarm): string | undefined {
  if (wait.kind === 'question') return undefined
  const standing = shown.lead?.state
  if (wait.kind === 'returned' && standing?.kind === 'returned') return RETURN_TOASTS[standing.why]
  // The step before the detail: a terminal's toast is cut after a few lines.
  return `Swarm: ${[wait.what, `Next: ${wait.step}`, wait.detail].filter(Boolean).join('. ')}.`
}
