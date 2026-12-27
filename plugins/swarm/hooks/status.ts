// Where a run stands, in the person's words: one source for the status line under the prompt, the band's badge, the
// pane's header and the notices. Pure, and read off the snapshot's fields alone: nothing here costs a model step.
import type { Finish, GoalState, Goals, Landing, Member, Policy, Post, ReturnReason, Swarm } from '../types'
import { COORDINATOR, LEAD, isTeamWorking, openAsks } from './lease'
import { IDLE, NOT_IN_SESSION, acceptPolicy, ageOf, isChecking, isGating, needsMemberAttention, tokensUsed, type Report } from './roster'
import { SPECIALISTS } from './models'
import { CHECK_LINES, TOASTS, clean, clip, compact, counted, fenced, fitParts } from './text'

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

/** The end the run's work came to, landed or with nothing to land, while nothing asked for since is under way. */
export function endOf(shown: Pick<Swarm, 'landed' | 'finished' | 'members'>): Landing | Finish | undefined {
  if (isTeamWorking(shown)) return undefined
  return shown.landed?.final ? shown.landed : shown.finished
}

/** How long the run took so far, stopped at its end until more is asked for; '' when its start is unknown. */
export function elapsedText(shown: Pick<Swarm, 'startedAt' | 'landed' | 'finished' | 'isClosed' | 'members'>, now: number): string {
  const endedAt = (endOf(shown)?.at ?? 0) * MS_PER_SECOND
  if (!shown.startedAt || !now || (shown.isClosed && !endedAt)) return ''
  return minutesOf(Math.max(0, (endedAt || now) - shown.startedAt) / MS_PER_SECOND)
}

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

const isTeamAtWork = (one: Swarm['members'][number]): boolean => one.role !== COORDINATOR && one.status === 'working'
const isAnyWorking = (shown: Pick<Swarm, 'members'>): boolean => shown.members.some(one => one.status === 'working' || one.status === 'coordinating')

/** The registered goals that did not get as far: `Not done: Pushed to the PR`. */
function goalsShort(goals: Goals | undefined, reached: ReadonlySet<GoalState>, word: string): string {
  const left = goals?.registered ? goals.items.filter(goal => !reached.has(goal.state)).map(goal => goal.label) : []
  const more = left.length > GOALS_NAMED ? ` and ${left.length - GOALS_NAMED} more` : ''
  return left.length ? `Not ${word}: ${left.slice(0, GOALS_NAMED).join(', ')}${more}` : ''
}
/** How many parts of their work the owners' reports say they did not cover, each counted once. */
export function uncoveredText(goals: Goals | undefined): string {
  const count = Object.values(goals?.left ?? {}).reduce((sum, texts) => sum + texts.length, 0)
  return count ? `${counted(count, 'part')} not covered` : ''
}
const sentences = (...said: readonly string[]): string => said.filter(Boolean).join('. ')
const tally = (goals: Goals | undefined, reached: ReadonlySet<GoalState>, word: string): string =>
  sentences(goalText(goals, reached, word), goalsShort(goals, reached, word), uncoveredText(goals))

/** What VERDICT says its verifier could not vouch for, a line for each field that lists something. */
export const coverageLines = (verdict: Pick<Post, 'unread' | 'unguarded'>): readonly string[] => [
  ...(verdict.unread?.length ? [`Not read by the verifier: ${verdict.unread.join('; ')}`] : []),
  ...(verdict.unguarded?.length ? [`No test confirmed to guard: ${verdict.unguarded.join('; ')}`] : []),
]
/** `coverageLines` of the pass of the candidate on the table, for whoever decides on that work; '' for nothing. */
const coverageText = (coverage: Swarm['coverage']): string => coverageLines(coverage ?? {}).map(line => clip(line, COVERAGE_SHOWN)).join('. ')

const landedText = (landed: Landing): string => landed.commit ? `landed as ${landed.commit.slice(0, COMMIT_SHOWN)}` : 'landed'
/** What ends a run whose work is over, by who closes it: nothing to do where it closes by itself. */
const CLOSE_STEPS = { user: '/swarm-approve close, or ask for more', coordinator: 'ask the coordinator to close it when done', preapproved: '' } as const satisfies Record<Policy['close'], string>

/** What waits on the person in SHOWN, the first thing to do first; none in a closed run. */
export function userWaits(shown: Swarm): readonly UserWait[] {
  if (shown.isClosed || !shown.dir) return []
  const standing = shown.lead?.state
  const landed = shown.landed
  const isAccept = Boolean(shown.readyToAccept) &&
    acceptPolicy({ policy: shown.policy, milestones: shown.milestones, milestone_boundary: shown.milestoneBoundary }) === 'user'
  // The end is told once the turn that made it has ended: what it still records (a push, a comment) belongs in it.
  const end = endOf(shown)
  const isClose = end && shown.policy?.close === 'user' && !shown.isPaused && !isAnyWorking(shown) && !isChecking(shown) && !isGating(shown)
  const paused = shown.isPaused ? PAUSED_WAITS[shown.pauseCause ?? 'other'] : undefined
  return [
    ...(paused && !(shown.pauseCause === 'boundary' && shown.isMovingOn)
      ? [{ ...paused, key: `${PAUSE_KEY}${shown.pauseCause ?? 'other'}:${shown.milestoneBoundary?.accepted ?? ''}`, seq: 0, detail: shown.pauseReason ?? '' }] : []),
    ...(isAccept ? [{ kind: 'accept' as const, key: `accept:${shown.readyToAccept}`, seq: 0, detail: [`Candidate ${shown.readyToAccept}`, tally(shown.goals, VERIFIED, 'verified'), coverageText(shown.coverage)].filter(Boolean).join('. '), what: 'the work is verified and waits for approval', step: '/swarm-approve accept' }] : []),
    ...(standing?.kind === 'returned' ? [{ kind: 'returned' as const, key: `returned:${shown.lead?.former ?? 0}:${standing.why}`, seq: 0,
      what: RETURNED_WHAT[standing.why], detail: shown.lead?.refusal ? `What refused the start: ${shown.lead.refusal}` : '', step: 'ask in the chat for a new coordinator' }] : []),
    ...(isClose ? [{ kind: 'close' as const, key: landed?.final ? `close:${landed.candidate}` : `close:finished:${end.at}`, seq: 0,
      what: landed?.final ? `the work ${landedText(landed)}` : 'the work is finished', detail: sentences(tally(shown.goals, SETTLED, 'done'), coverageText(shown.coverage)), step: CLOSE_STEPS.user }] : []),
    ...(shown.lead ? openAsks(shown.posts).map(post => ({ kind: 'question' as const, key: `question:${post.seq}`, seq: post.seq,
      what: `@${post.agent} asks a question (#${post.seq})`, detail: '', step: 'answer in the chat' })) : []),
  ]
}

/**
 * What the leader relays of CANDIDATE's landing in one step: the COMMIT, the goals left over and what waits on the
 * person, off SHOWN's fields, with the members HELD for a decision of theirs. Labels and reasons are agents' words, so
 * they stand in a fence. ISRUNNING: the coordinator's turn that made it still goes on.
 */
export function landingText(shown: Swarm, { candidate, commit, waived = [] }: Pick<Landing, 'candidate'> & Partial<Landing>, held: readonly string[] = [], isRunning = false): string {
  const { goals } = shown
  const left = goals?.registered ? goals.items.filter(goal => !SETTLED.has(goal.state)) : []
  const waits = [...userWaits(shown).filter(wait => wait.kind !== 'close').map(wait => `${wait.what} (${wait.step})`), ...held.map(name => `@${name} is held for a decision`)]
  return [
    `Candidate ${candidate} landed${commit ? ` as commit ${commit}` : ''}. Report it to the user now, from this notice alone: it holds what the board records, so read nothing first. A push shows only as a goal.`,
    goalText(goals) && `${goalText(goals)}.`,
    left.length ? `Not done yet, in the agents' words. The coordinator has the same list, so post it nothing about these:\n${
      fenced(clean(left.map(goal => `${goal.id} [${goal.state}]: ${goal.label}${goal.why && ` - ${clip(goal.why, COVERAGE_SHOWN)}`}`).join('\n')))}` : '',
    waived.length ? `Tell the user which checks were waived, as they fail without this work too:\n${fenced(waived.map(command => clip(command, COVERAGE_SHOWN)).join('; '))}` : '',
    waits.length ? `Waits on the user: ${waits.join('; ')}.` : 'Nothing else waits on the user.',
    isRunning && !shown.isClosed && 'The coordinator\'s turn is still running, so say that a push or a comment may still follow. Send the coordinator nothing.',
    shown.isClosed ? 'The run is closed since: send the coordinator nothing.' : 'The run stays open for what they still want, and they end it with /swarm-approve close.',
  ].filter(Boolean).join(' ')
}

/** The checks' own words: how long they have run, which one runs and its place. AGE writes the seconds. */
export function checkText(shown: Pick<Swarm, 'check' | 'isClosed'>, now: number, age: typeof minutesOf = minutesOf): string {
  const { check } = shown
  if (!check || !isChecking(shown)) return ''
  const { step } = check
  const took = age(Math.max(0, now / MS_PER_SECOND - (check.started ?? check.queued)))
  if (check.state === 'queued') return CHECK_LINES.queued(took)
  return step ? CHECK_LINES.step(step.index, step.count, took) : CHECK_LINES.running(took)
}

/** The step the checks run now, with its whole command: for the header's Details, which have the room. */
export function checkDetail(shown: Pick<Swarm, 'check' | 'isClosed'>): string {
  const step = isChecking(shown) && shown.check?.state === 'running' ? shown.check.step : undefined
  return step ? CHECK_LINES.detail(step.index, step.count, step.command) : ''
}

/** WAIT in a few words: a pause somebody made is told by the reason they gave. */
const inShort = (wait: UserWait): string => wait.kind === 'pause' && wait.detail ? clip(wait.detail, REASON_SHOWN) : wait.what

/** Whether a verdict on the candidate on the table was given: its checks then wait for no one's. */
const isJudged = ({ check, posts }: Pick<Swarm, 'check' | 'posts'>): boolean => posts.some(post => post.outcome !== undefined && post.candidate === check?.candidate)
const FAILED_CHECKS: ReadonlySet<string> = new Set(['code-failure', 'timeout', 'infrastructure'])
export const readyCount = (shown: Swarm): string => shown.readiness?.of ? `${shown.readiness.ready} of ${shown.readiness.of} ready` : ''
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
  const working = team.filter(isTeamAtWork)
  const isVerifying = working.length > 0 && working.every(one => one.role === 'verifier')
  const isGreen = shown.check?.state === 'green'
  const rows: readonly (readonly [holds: unknown, text: () => string, tone: RunTone, on?: RunPhase['on']])[] = [
    [shown.isPaused, () => 'paused between milestones', 'calm'],
    [isChecking(shown), () => checkText(shown, now, age), 'good', 'checks'],
    [isVerifying && isGreen, () => 'checks passed, verifying', 'good', 'checks'],
    [isVerifying, () => 'verifying', 'good'],
    [working.length, () => `${counted(working.length, 'member')} working${readyText(shown)}`, 'good', 'members'],
    [isGating(shown), () => CHECK_LINES.gate, 'good'],
    [shown.readyToAccept || shown.isCommitOwed, () => 'verified, landing', 'good'],
    [shown.check && FAILED_CHECKS.has(shown.check.state), () => 'checks failed', 'bad', 'checks'],
    [isGreen && !isJudged(shown), () => 'checks passed, waiting for the verdict', 'good', 'checks'],
    [shown.landed?.final, () => isIdle ? 'landed, open for follow-ups' : 'landed, finishing up', 'good'],
    [shown.finished, () => isIdle ? 'finished, open for follow-ups' : 'finishing up', 'good'],
    [!team.some(one => one.id !== undefined), () => 'started, no member at work yet', 'calm'],
    // What follows is read off the board's report: without one, waiting is a guess and is not said as a fact.
    [shown.attentionUnavailable, () => 'nobody working, and the board\'s report could not be read', 'waiting'],
  ]
  const row = rows.find(([holds]) => holds)
  return row ? { text: row[1](), tone: row[2], on: row[3] } : { text: `waiting${readyText(shown)}`, tone: 'calm' }
}

/** The Members tab's groups, in its order. The header's Team line counts by the same. */
export const MEMBER_GROUPS = ['Needs attention', 'Active', 'Standing by', 'At close', 'Retired', 'Other'] as const
export type MemberGroup = (typeof MEMBER_GROUPS)[number]
const GROUP_OF_STATUS: ReadonlyMap<string, MemberGroup> = new Map([
  ['working', 'Active'], ['coordinating', 'Active'], [IDLE, 'Standing by'], ['waiting', 'Standing by'], [NOT_IN_SESSION, 'Standing by'],
  ['not started', 'Standing by'], ['closed', 'At close'], ['killed', 'Retired'],
])
export const groupOf = (member: Member): MemberGroup => needsMemberAttention(member) ? 'Needs attention' : GROUP_OF_STATUS.get(member.status) ?? 'Other'

/**
 * Where a member standing by is with its work: DONE when its report was taken and nothing is asked of it, else what it
 * waits ON, '' where the board does not say. ISREPORTED when its report waits, which its card does not say by itself.
 */
export interface Standing { readonly isDone: boolean; readonly on: string; readonly isReported: boolean }
const UNREPORTED: ReadonlySet<GoalState> = new Set(['todo', 'work', 'open'])
const UNSAID: Standing = { isDone: false, on: '', isReported: false }
type Hint = Report['members'][string]
/** Whom the question of post SEQ waits for. */
function askedOf(shown: Swarm, seq: number): string {
  const to = shown.posts.find(post => post.seq === seq)?.to ?? []
  if (to.includes(LEAD)) return 'the user'
  if (to.includes(COORDINATOR)) return 'the coordinator'
  return to.length ? to.map(name => `@${name}`).join(' and ') : 'an answer'
}
/** How far the board has each piece of work MEMBER holds: its own under each goal, else the parts it shares. */
function piecesOf(shown: Swarm, { name }: Member): readonly GoalState[] {
  const leaves = (shown.goals?.items ?? []).flatMap(goal => goal.parts.length ? goal.parts : [goal])
  const own = leaves.filter(leaf => leaf.id === name && leaf.owners.includes(name))
  return (own.length ? own : leaves.filter(leaf => leaf.owners.includes(name))).map(leaf => leaf.state)
}
/** The standing of MEMBER, by the board's own words on it: HINT, and its work under the goals. ISSETTLED tells of one tied to no goal whether its report leaves nothing to land. */
export function standingOf(shown: Swarm, member: Member, hint?: Hint, isSettled = false): Standing {
  if (shown.isClosed || groupOf(member) !== 'Standing by') return UNSAID
  if (hint?.asked) return { ...UNSAID, on: askedOf(shown, hint.asked) }
  if (hint?.blocked_on?.length) return { ...UNSAID, on: hint.blocked_on.map(name => `@${name}`).join(' and ') }
  // Something was asked of it since: its last report is not its last word.
  if (member.unread || shown.attention.some(item => item.kind === 'question' && item.member === member.name)) return UNSAID
  const untied: GoalState = isSettled ? 'done' : 'reported'
  const found = piecesOf(shown, member)
  const pieces = found.length || !hint?.ready ? found : [untied]
  // A piece left open is the coordinator's to settle or let go, and the board does not say which.
  if (!pieces.length || pieces.some(state => UNREPORTED.has(state))) return UNSAID
  if (pieces.every(state => SETTLED.has(state))) return { ...UNSAID, isDone: true }
  const isCoordinators = pieces.includes('reported') && (hint ? !hint.ready : SPECIALISTS.includes(member.type))
  const isJudgedNext = shown.members.some(one => one.role === 'verifier' && one.status !== 'killed')
  const rows: readonly (readonly [holds: boolean, on: string])[] = [
    [isCoordinators, 'the coordinator'],
    [!pieces.includes('reported'), 'the landing'],
    [isChecking(shown), 'the checks'],
    [isJudgedNext, 'the verdict'],
  ]
  return { isDone: false, on: rows.find(([holds]) => holds)?.[1] ?? 'the coordinator', isReported: true }
}

/** The team in one line, `1 working · 2 waiting for the verdict · 5 done · 41 posts`: the Members tab's groups, those standing by told by what STANDINGS has of them. */
export function teamText(shown: Swarm, standings: ReadonlyMap<string, Standing>): string {
  const team = shown.members.filter(one => one.role !== COORDINATOR)
  const words = team.map(member => {
    const group = groupOf(member)
    const { isDone, on } = standings.get(member.name) ?? UNSAID
    if (group !== 'Standing by') return TEAM_WORDS[group]
    if (isDone) return 'done'
    if (on) return `waiting for ${on}`
    return member.status === 'not started' ? 'not started' : 'waiting'
  })
  const rank = (word: string): number => { const at = TEAM_ORDER.indexOf(word); return at < 0 ? TEAM_ORDER.indexOf('waiting') - 0.5 : at }
  const said = [...new Set(words)].sort((a, b) => rank(a) - rank(b)).map(word => `${words.filter(one => one === word).length} ${word}`)
  return [...said, counted(shown.total ?? shown.posts.length, 'post')].join(' · ')
}
const TEAM_WORDS = { 'Needs attention': 'to look at', Active: 'working', 'At close': 'at the close', Retired: 'retired', Other: 'other' } as const satisfies Record<Exclude<MemberGroup, 'Standing by'>, string>
// A wait that names what it is for stands before a bare one.
const TEAM_ORDER: readonly string[] = ['working', 'to look at', 'waiting', 'not started', 'done', 'at the close', 'retired', 'other']

/** How many members a wait names before it counts them. */
const WAITED_NAMED = 2
/** What SHOWN waits for when its coordinator rests, as the board has it; '' when it does not say. */
export function runWaitsFor(shown: Swarm, isDriven: boolean): string {
  const working = shown.members.filter(isTeamAtWork)
  const names = working.length > WAITED_NAMED ? counted(working.length, 'member') : working.map(one => `@${one.name}`).join(' and ')
  const rows: readonly (readonly [holds: unknown, on: string])[] = [
    [userWaits(shown).length, isDriven ? 'you' : 'the user'],
    [isChecking(shown), 'the checks'],
    [working.length && working.every(one => one.role === 'verifier'), `the verdict of ${names}`],
    [working.length, names],
    [isGating(shown), 'a member\'s gate'],
  ]
  return rows.find(([holds]) => holds)?.[1] ?? ''
}

export function budgetText(shown: Pick<Swarm, 'tokens' | 'budget' | 'budgetEnvelope'>): string {
  const { total } = budgetSplit(shown)
  if (!total && !shown.budget) return ''
  if (!shown.budget) return `${compact(total)} tokens`
  const envelope = shown.budgetEnvelope ? ` · envelope ${compact(shown.budgetEnvelope)}` : ''
  return `${compact(total)} of ${compact(shown.budget)} tokens${envelope}`
}

/** The one line a run is told by, wherever it is told: `2 members working, 1 of 3 ready · 1 of 4 goals done · 1.2M of 5M tokens · 24m`. */
export const runLine = (shown: Swarm, now: number, isDriven = true, age: typeof minutesOf = minutesOf): string =>
  [runPhase(shown, now, isDriven, age).text, runFigures(shown, now)].filter(Boolean).join(' · ')
/** The line without its phase, for a place that says the phase itself. */
export const runFigures = (shown: Swarm, now: number): string =>
  [goalText(shown.goals), budgetText(shown), elapsedText(shown, now)].filter(Boolean).join(' · ')

export const capitalised = (text: string): string => `${text.charAt(0).toUpperCase()}${text.slice(1)}`
/** The header's own lines. LINE is the run's in as few words as hold it; NEXT is the step an ended run waits for, with NOTE for what its end leaves out. */
export interface HeadLines { readonly line: string; readonly tone: RunTone; readonly next: string; readonly note: string }

/** What the pane's header says. The figures its line leaves out stand in its Details, and any other wait in the banner above it. */
export function headLines(shown: Swarm, now: number, isDriven = true): HeadLines {
  const phase = runPhase(shown, now, isDriven, ageOf)
  const count = goalCount(shown.goals)
  const { total } = budgetSplit(shown)
  const elapsed = elapsedText(shown, now)
  const waits = userWaits(shown)
  const isBannered = waits.some(wait => wait.kind !== 'close')
  const end = shown.isClosed || shown.isPaused || isAnyWorking(shown) || isBannered ? undefined : endOf(shown)
  const ended = shown.landed?.final ? landedText(shown.landed) : 'finished'
  const working = shown.members.filter(isTeamAtWork).length
  // A phase that is the wait is said by the banner, and no line says it twice.
  const isSaidAbove = isBannered && phase.tone === 'waiting'
  const rows: readonly (readonly [holds: unknown, text: string, tone: RunTone])[] = [
    // An end whose time is not known has no length to tell.
    [end, end?.at && elapsed ? `${ended} in ${elapsed}` : ended, 'good'],
    [working && (isSaidAbove || phase.on === 'members'), `${working} working`, 'good'],
    [isSaidAbove, '', 'calm'],
  ]
  const [, opening, tone] = rows.find(([holds]) => holds) ?? [true, phase.text, phase.tone]
  const isWaited = waits.some(wait => wait.kind === 'close')
  const steps = { user: isWaited && (isDriven ? `Next: ${CLOSE_STEPS.user}` : 'Waits for the user to close it'), coordinator: isDriven && `Next: ${CLOSE_STEPS.coordinator}`, preapproved: '' }
  return {
    line: [
      capitalised(opening),
      count && `${count.done} of ${count.of} ${shown.goals?.registered ? 'goals' : 'scopes'}`,
      shown.budget ? `${compact(total)} of ${compact(shown.budget)}` : total && `${compact(total)} tokens`,
      end ? '' : elapsed,
    ].filter(Boolean).join(' · '),
    tone,
    next: (end && steps[shown.policy?.close ?? 'coordinator']) || '',
    note: end ? sentences(goalsShort(shown.goals, SETTLED, 'done'), coverageText(shown.coverage)) : '',
  }
}

/**
 * What the band says beside its button: the run's one line, less what the button's badge says itself (that something
 * waits, and how many members work). The app may draw no status line, so a phase left out here is seen nowhere. With
 * ROOM for fewer characters than the line has, its figures are left out whole, the run's age first: the pane has them.
 */
export function bandLine(shown: Swarm, now: number, room = Number.POSITIVE_INFINITY): string {
  if (!shown.dir || shown.isClosed) return ''
  const [first] = userWaits(shown)
  const phase = runPhase(shown, now)
  const doing = phase.on === 'members' ? readyCount(shown) : phase.text
  return fitParts([first ? inShort(first) : doing, goalText(shown.goals), budgetText(shown), elapsedText(shown, now)], room)
}

/** The notice of WAIT, for a toast and the system's own; none for a question, which wakes the leader. */
export function noticeOf(wait: UserWait, shown: Swarm): string | undefined {
  if (wait.kind === 'question') return undefined
  const standing = shown.lead?.state
  if (wait.kind === 'returned' && standing?.kind === 'returned') return TOASTS.returned[standing.why]
  // The step before the detail: a terminal's toast is cut after a few lines.
  const said = [wait.what, `Next: ${wait.step}`, wait.detail].filter(Boolean).join('. ')
  return TOASTS.said(`${said}.`)
}
