// The leader and the coordinator of a run with `coordinator=agent`: their words and their two cards. Everything is drawn from props; a run with `coordinator=session` gets null from every component here.
import type { EngineInterface } from 'claude-code'

import type { CoordinatorStanding, MemberStatus } from '../types'
import { MEMBER_BEE_PX, memberBee, terminalStatusGlyph } from './hive'
import { easeInOutAt } from './motion'
import { GROW_MS, SUCCESSION_MS, memberAccents, progressBar, semanticIcon, statusDot, statusInk, successionMark, type HolderSpot, type SemanticIconKind } from './palette'
import { compact } from './text'
import { imageSlot, nameInk, slotFloors, type AnyRenderEvent, type HUES } from './view'

export type CoordinatorMode = 'session' | 'agent'
export type { ReturnReason } from '../types'
/** Where the coordinator stands: the pane snapshot's own type, so the cards and the roster's reader cannot drift apart. */
export type CoordinatorState = CoordinatorStanding
export type RunStage = 'open' | 'paused' | 'closed'
/** What waits for the person; the first is named on the leader's card and the rest are counted. */
export type LeadWait = keyof typeof WAIT_WORDS
/**
 * The context the coordinator holds now (its last step's, not its spend) and the figure it restarts at. The card says it
 * hands over next once HELD is RESTART_AT or more, and once the candidate is settled while one is about to land: the
 * hooks' own rule must be that comparison, or the words are false.
 */
export interface ContextRoom { readonly held?: number; readonly restartAt: number; readonly isLanding?: boolean }

/** The change before the last one: what it started from, and how long it had run when the last one cut in. */
export interface CutMove<TValue> { readonly from: TValue; readonly at: number }
/**
 * A value the pane saw change: what it was, and when. With no SINCE it is as it was first seen, and nothing moves. CUT
 * is the change this one followed: a move still on its way then is carried on from where it stood, not from its end.
 */
export interface Seen<TValue> { readonly value: TValue; readonly from?: TValue; readonly since?: number; readonly cut?: CutMove<TValue> }

/** VALUE as seen at NOW. A first sight is still: a change the pane did not see happen is never replayed. */
export function seenChange<TValue>(was: Seen<TValue> | undefined, value: TValue, now: number): Seen<TValue> {
  if (!was) return { value }
  if (was.value === value) return was
  // shortcut: a third change inside one move is carried on as if the second had started at its own FROM; upgrade if
  // changes ever arrive faster than a move lasts.
  const cut = was.since === undefined || was.from === undefined ? undefined : { from: was.from, at: Math.max(0, now - was.since) }
  return { value, from: was.value, since: now, cut }
}

const sinceOf = (seen: Seen<unknown> | undefined, now: number): number | undefined =>
  seen?.since === undefined ? undefined : Math.max(0, now - seen.since)

type Drawing = ReturnType<typeof imageSlot>
type CardHue = (typeof HUES)[number] | 'subtle'
/** What a phase says and shows. */
interface PhaseView {
  readonly holder: HolderSpot
  readonly word: string
  readonly status: MemberStatus | 'paused'
  readonly icon: SemanticIconKind
  readonly detail: string
}

/** Every state of the coordinator in the person's words: the row's status word and its line, which the header's Details says too. */
export const PHASE_VIEWS = {
  unstarted: {
    holder: 'leader', word: 'not started', status: 'not started', icon: 'info',
    detail: 'no coordinator has started yet',
  },
  starting: {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'info',
    detail: 'started, no step taken yet',
  },
  working: {
    holder: 'coordinator', word: 'working', status: 'coordinating', icon: 'info',
    detail: 'running the team',
  },
  waiting: {
    holder: 'coordinator', word: 'waiting', status: 'waiting', icon: 'info',
    detail: 'waiting for news on the board',
  },
  'working-full': {
    holder: 'coordinator', word: 'working', status: 'coordinating', icon: 'warn',
    detail: 'hands over to a fresh coordinator after this turn',
  },
  'waiting-full': {
    holder: 'coordinator', word: 'waiting', status: 'waiting', icon: 'warn',
    detail: 'hands over to a fresh coordinator next',
  },
  'working-landing': {
    holder: 'coordinator', word: 'working', status: 'coordinating', icon: 'info',
    detail: 'hands over to a fresh coordinator once this candidate is settled',
  },
  'waiting-landing': {
    holder: 'coordinator', word: 'waiting', status: 'waiting', icon: 'info',
    detail: 'hands over to a fresh coordinator once this candidate is settled',
  },
  unanswered: {
    holder: 'coordinator', word: 'not answering', status: 'unreachable', icon: 'warn',
    detail: 'has not answered; Swarm tries again',
  },
  'handing-over': {
    holder: 'coordinator', word: 'handing over', status: 'coordinating', icon: 'info',
    detail: 'has one turn to write notes; a new one starts either way',
  },
  changing: {
    holder: 'between', word: 'being replaced', status: 'waiting', icon: 'info',
    detail: 'a new coordinator is starting',
  },
  'changing-notes': {
    holder: 'between', word: 'being replaced', status: 'waiting', icon: 'info',
    detail: 'left its notes; a new coordinator is starting',
  },
  'changing-bare': {
    holder: 'between', word: 'being replaced', status: 'waiting', icon: 'warn',
    detail: 'left no notes; a new coordinator is starting',
  },
  succeeding: {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'info',
    detail: 'new coordinator, no step taken yet',
  },
  'succeeding-notes': {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'info',
    detail: 'new coordinator, starts from the last one\'s notes',
  },
  'succeeding-bare': {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'warn',
    detail: 'starts from the board; the last one left no notes',
  },
  'returned-unreachable': {
    holder: 'leader', word: 'unreachable', status: 'unreachable', icon: 'error',
    detail: 'could not be reached; no longer has the run',
  },
  'returned-replaced': {
    holder: 'leader', word: 'replaced', status: 'killed', icon: 'warn',
    detail: 'replaced; no new coordinator has started',
  },
  'returned-unknown': {
    holder: 'leader', word: 'gone', status: 'stopped', icon: 'warn',
    detail: 'no longer has the run; no reason was recorded',
  },
} as const satisfies Record<string, PhaseView>
export type Phase = keyof typeof PHASE_VIEWS

/** What waits for the person: HERE in the conversation that drives the run, AWAY where the run is only looked at. */
export const WAIT_WORDS = {
  budget: { here: 'a token budget is spent: raise it to go on', away: 'a token budget is spent' },
  accept: { here: 'the work is verified: /swarm-approve accept', away: 'the work is ready to accept' },
  close: { here: 'the work is over: /swarm-approve close', away: 'the run is ready to close' },
  question: { here: 'a question for you is on the board', away: 'a question for the user is on the board' },
  // The run is complete when it is closed, so this one is said on a closed run's card alone.
  complete: { here: 'the run is complete; the leader reports it in the chat', away: 'the run is complete' },
} as const satisfies Record<string, { readonly here: string; readonly away: string }>

export const LEADER = 'Leader'
export const COORDINATOR_ROLE = 'runs the team: briefs, checks, landing the work'
export const LEADER_ROLE = 'your words, budgets, approvals and the final report'
const LEADER_ROLE_AWAY = 'the user\'s words, budgets, approvals and the final report'
export const leaderMeta = (isDriven: boolean): string => isDriven ? 'this conversation' : 'the user\'s conversation'

const FULL_PHASES = { working: 'working-full', waiting: 'waiting-full' } as const
const LANDING_PHASES = { working: 'working-landing', waiting: 'waiting-landing' } as const

/** Whether the coordinator's context reached the figure it restarts at; an unknown context never has. */
export const isFull = (room: ContextRoom): boolean => room.held !== undefined && Boolean(room.restartAt) && room.held >= room.restartAt

export function phaseOf(state: CoordinatorState, room: ContextRoom): Phase {
  if (state.kind === 'returned') return `returned-${state.why}`
  if (state.kind === 'changing' || state.kind === 'succeeding') {
    const suffix = state.hasNotes ? '-notes' : '-bare'
    return state.hasNotes === undefined ? state.kind : `${state.kind}${suffix}`
  }
  if ((state.kind === 'working' || state.kind === 'waiting') && isFull(room)) return (room.isLanding ? LANDING_PHASES : FULL_PHASES)[state.kind]
  return state.kind
}

/** Who has the run in this state. */
export const holderOf = (state: CoordinatorState, room: ContextRoom): HolderSpot => PHASE_VIEWS[phaseOf(state, room)].holder

/** What a card says of its state. */
interface RowView { readonly word: string; readonly status: MemberStatus | 'paused'; readonly icon: SemanticIconKind; readonly detail: string }
const CLOSED_ROW = { word: 'run closed', status: 'closed', icon: 'info', detail: 'the run closed' } as const satisfies RowView

export function coordinatorRow(phase: Phase, stage: RunStage): RowView {
  if (stage === 'closed') return CLOSED_ROW
  const view: PhaseView = PHASE_VIEWS[phase]
  // Only a coordinator that has the run is paused with it; one that lost it still says so.
  if (stage === 'paused' && view.holder === 'coordinator') return { word: 'paused', status: 'paused', icon: 'paused', detail: 'paused with the run' }
  return view
}

/** The leader's own state: what waits for the person first, then a pause, then whether it has the run. */
export function leaderRow(phase: Phase, stage: RunStage, waits: readonly LeadWait[], isDriven: boolean): RowView {
  const place = isDriven ? 'here' : 'away'
  if (stage === 'closed') return waits.includes('complete') ? { ...CLOSED_ROW, detail: WAIT_WORDS.complete[place] } : CLOSED_ROW
  const [first, ...rest] = waits
  if (first) {
    const more = rest.length ? ` · ${rest.length} more` : ''
    return {
      word: isDriven ? 'waiting for you' : 'waiting for the user', status: 'waiting', icon: 'warn',
      detail: `${WAIT_WORDS[first][place]}${more}`,
    }
  }
  if (stage === 'paused') return { word: 'paused', status: 'paused', icon: 'paused', detail: 'the run is paused' }
  const { holder } = PHASE_VIEWS[phase]
  const talker = isDriven ? 'you talk to it' : 'the user talks to it'
  const byHolder = {
    leader: {
      word: 'has the run', status: 'coordinating', icon: 'info',
      detail: phase === 'unstarted' ? 'runs the team until a coordinator starts' : 'runs the team again until a new coordinator starts',
    },
    between: { word: 'standing by', status: 'idle', icon: 'info', detail: `${talker}; a new coordinator is taking over` },
    coordinator: { word: 'standing by', status: 'idle', icon: 'info', detail: `${talker}; the coordinator runs the team` },
  } as const satisfies Record<HolderSpot, RowView>
  return byHolder[holder]
}

const COMPACT_COLUMNS = 42
// The budget bar's own steps, so the two bars on the pane are one size at every width.
const BAR_STEPS = [[40, 80], [80, 120]] as const
const BAR_WIDEST = 180
export const meterWidth = (columns: number): number => BAR_STEPS.find(([under]) => columns < under)?.[1] ?? BAR_WIDEST

/** The meter's words: short where the bar leaves little room; no figure where none is known. */
export function meterText({ held, restartAt }: ContextRoom, columns: number): string {
  if (held === undefined) return 'context not known yet'
  return columns < METER_WORDS_COLUMNS ? `${compact(held)} of ${compact(restartAt)}` : `context ${compact(held)} · restarts at ${compact(restartAt)}`
}

// Under this the long words no longer fit beside the bar (the hive's own step to its small size).
const METER_WORDS_COLUMNS = 48
const PERCENT = 100
export const meterRatio = ({ held = 0, restartAt }: ContextRoom): number => restartAt ? held / restartAt : 0

/** What both cards share. NOW is the pane's clock, read at the draw. */
interface LeadProps {
  readonly mode: CoordinatorMode
  readonly state: CoordinatorState
  readonly room: ContextRoom
  readonly stage: RunStage
  readonly isDriven: boolean
  readonly columns: number
  readonly now: number
}

interface CardProps extends LeadProps {
  readonly tokens: number
  /** The members tab's own choice for every card, so all of them stay one height. */
  readonly stackIdentity: boolean
  /** The card's place in the pane's shared motion clock, as a member card's. */
  readonly motionOffset: number
}
export interface LeaderCardProps extends CardProps { readonly waits: readonly LeadWait[] }
export interface CoordinatorCardProps extends CardProps {
  readonly hue: CardHue
  readonly model: string
  readonly held?: Seen<number | undefined>
  readonly kind?: Seen<CoordinatorState['kind']>
  /** The card's buttons (Open conversation, Posts), built where the pane's state lives. */
  readonly actions?: Drawing
}

interface CardParts {
  readonly name: string
  readonly title: string
  readonly meta: string
  readonly role: string
  readonly row: RowView
  readonly hue: CardHue
  readonly hasRun: boolean
  /** Drawn in the status dot's place while a coordinator is being succeeded. */
  readonly mark?: string
  readonly meter?: Drawing
  readonly actions?: Drawing
}

// One layout for both, the member card's: identity and status beside the bee, two lines of body, then the footer. Its
// line wraps where a member's is cut: under about 60 columns a card may stand a row taller, and still says it all.
function leadCard($: EngineInterface, e: AnyRenderEvent, props: CardProps, parts: CardParts): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const { row, hue, name } = parts
  const isRich = e.surface !== 'terminal'
  const isCompact = isRich && props.columns < COMPACT_COLUMNS
  const unitSpace = isCompact ? '\u00a0' : ' '
  const accent = memberAccents[hue]
  const ink = statusInk(row.status)
  const isStacked = isRich && props.stackIdentity
  const caption = isRich ? 'caption' : undefined
  const identity = (
    <Text wrap="truncate-end">
      <Text weight="semibold" color={nameInk(e.surface, hue)}>{parts.title}</Text>
      {!isStacked && <Text size="caption" dimColor>{`  ${parts.meta}`}</Text>}
    </Text>
  )
  const status = (
    <Box flexDirection="row" alignItems={isCompact ? 'flex-start' : 'center'} columnGap="xs" minWidth={0}>
      {isRich
        ? imageSlot($, e, { source: parts.mark ?? statusDot(row.status, props.motionOffset, name), alt: row.word, width: 12, height: 12 })
        : <Text color={ink}>{terminalStatusGlyph(row.status, row.status === 'paused')}</Text>}
      <Box flexShrink={1} minWidth={0}>
        <Text tabular size={caption} dimColor wrap={isCompact ? 'wrap' : 'truncate-end'}>
          {[row.word, props.tokens && `${compact(props.tokens)}${unitSpace}tokens`].filter(Boolean).join(` ·${unitSpace}`)}
        </Text>
      </Box>
    </Box>
  )
  const detail = (
    <Box key={`detail-${name}`} flexDirection="row" alignItems="center" columnGap="xs" minWidth={0}>
      {imageSlot($, e, { source: semanticIcon(row.icon), alt: row.word, width: 12, height: 12 })}
      <Box flexShrink={1} minWidth={0}>
        <Text size={caption} weight="semibold" color={ink} wrap="wrap">{row.detail}</Text>
      </Box>
    </Box>
  )
  const role = <Text size="caption" dimColor wrap="truncate-end">{parts.role}</Text>
  return (
    <Box
      key={name}
      flexDirection="column"
      gap="xs"
      borderStyle="round"
      borderColor={isRich ? accent : hue}
      borderDimColor
      hover={{ borderDimColor: false }}
      paddingX="sm"
      paddingY="xs"
      minWidth={0}
    >
      {isRich ? (
        <Box flexDirection="row" alignItems="center" columnGap="sm" minWidth={0}>
          <Box flexDirection="column" gap="xs" flexGrow={1} flexShrink={1} minWidth={0}>
            {identity}
            {isStacked && <Text size="caption" dimColor wrap="truncate-end">{parts.meta}</Text>}
            {status}
          </Box>
          <Box key={`bee-${name}`} flexShrink={0} paddingRight="xs" {...slotFloors(MEMBER_BEE_PX.width, MEMBER_BEE_PX.height)}>
            {/* The crown is the run: whoever has it wears it. */}
            {imageSlot($, e, { source: memberBee(accent, row.status, props.motionOffset, name, row.status === 'paused', parts.hasRun), alt: `Bee for ${name}`, ...MEMBER_BEE_PX })}
          </Box>
        </Box>
      ) : identity}
      {!isRich && status}
      {detail}
      {parts.meter ?? (isRich ? <Text key="pad" size="caption">{'\u00a0'}</Text> : null)}
      {isRich ? (
        <Box
          key={`footer-${name}`}
          flexDirection="row"
          justifyContent="space-between"
          alignItems="center"
          columnGap="sm"
          rowGap="xs"
          flexWrap={isCompact ? 'wrap' : 'nowrap'}
          paddingY={parts.actions ? undefined : 'xs'}
          minWidth={0}
        >
          {parts.actions}
          <Box flexShrink={1} minWidth={0}>{role}</Box>
        </Box>
      ) : role}
      {!isRich && parts.actions}
    </Box>
  )
}

/** The leader's card: this conversation, whether it has the run, and what waits for the person. It reads no board. */
export function LeaderCard($: EngineInterface, e: AnyRenderEvent, props: LeaderCardProps): Drawing {
  if (props.mode === 'session') return null
  const phase = phaseOf(props.state, props.room)
  return leadCard($, e, props, {
    name: 'leader', title: LEADER, meta: leaderMeta(props.isDriven),
    role: props.isDriven ? LEADER_ROLE : LEADER_ROLE_AWAY,
    row: leaderRow(phase, props.stage, props.waits, props.isDriven),
    hue: 'subtle', hasRun: PHASE_VIEWS[phase].holder === 'leader',
  })
}

const filled = (room: ContextRoom, held: number | undefined): number => Math.max(0, Math.min(1, meterRatio({ ...room, held })))
/** The share of the bar that stood filled when HELD changed: where the move before had got to, or its end once it was over. */
function shownRatio(room: ContextRoom, held: number | undefined, cut: CutMove<number | undefined> | undefined): number {
  const end = filled(room, held)
  if (!cut || cut.at >= GROW_MS) return end
  const start = filled(room, cut.from)
  return start + (end - start) * easeInOutAt(cut.at / GROW_MS)
}

/** The coordinator's context against the figure it restarts at: a bar and its words, or the words alone in a terminal. */
export function ContextMeter($: EngineInterface, e: AnyRenderEvent, props: Pick<CoordinatorCardProps, 'room' | 'columns' | 'now' | 'held'>): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const { room, columns, held, now } = props
  const text = meterText(room, columns)
  const isOver = isFull(room)
  const ratio = meterRatio(room)
  const percent = `${Math.round(ratio * PERCENT)}%`
  const width = meterWidth(columns)
  // A context first known, or known no more, has no ratio to grow from: the bar is drawn where it stands.
  const growth = held?.from === undefined ? undefined : { from: shownRatio(room, held.from, held.cut), elapsed: sinceOf(held, now) }
  return (
    <Box key="context-meter" flexDirection="row" alignItems="center" columnGap="xs" flexWrap="wrap" minWidth={0}>
      {room.held !== undefined && imageSlot($, e, {
        source: progressBar(ratio, isOver ? 'warning' : 'accent', false, 0, width, false, growth),
        alt: `Context ${percent} of the restart size`, width, height: 6,
      })}
      <Text size="caption" color={isOver ? 'warning' : undefined} dimColor={!isOver} tabular>
        {e.surface === 'terminal' && room.held !== undefined ? `${text} (${percent})` : text}
      </Text>
    </Box>
  )
}

// The halves of a succession, by the state each is drawn in: once the new coordinator takes a step the plain dot is back.
const SUCCESSION_HALF = { changing: 'leaving', succeeding: 'arriving' } as const
/**
 * How far into its half the mark is. A half that cut the other one short starts where that one stood: the two are one
 * move run backwards, on an easing that reads the same from both ends, so the time left of the one is the time into the other.
 */
function markElapsed(kind: Seen<CoordinatorState['kind']> | undefined, now: number): number | undefined {
  const elapsed = sinceOf(kind, now)
  const cut = kind?.cut
  const isTurned = cut !== undefined && cut.at < SUCCESSION_MS && kind?.from !== undefined && kind.from in SUCCESSION_HALF && kind.from !== kind.value
  return elapsed === undefined || !isTurned ? elapsed : elapsed + SUCCESSION_MS - cut.at
}
// A coordinator that is not there holds no context: these cards have no meter.
const WITHOUT_CONTEXT: ReadonlySet<CoordinatorState['kind']> = new Set(['unstarted', 'changing', 'returned'])

/** The coordinator's card: the background agent that runs the team, its state, its context and its tokens. */
export function CoordinatorCard($: EngineInterface, e: AnyRenderEvent, props: CoordinatorCardProps): Drawing {
  if (props.mode === 'session') return null
  const { kind } = props.state
  const phase = phaseOf(props.state, props.room)
  const isSucceeded = props.stage === 'open' && (kind === 'changing' || kind === 'succeeding')
  return leadCard($, e, props, {
    name: 'coordinator', title: '@coordinator', meta: ['background agent', props.model].filter(Boolean).join(' · '),
    role: COORDINATOR_ROLE,
    row: coordinatorRow(phase, props.stage),
    hue: props.hue, hasRun: PHASE_VIEWS[phase].holder === 'coordinator',
    mark: isSucceeded ? successionMark(SUCCESSION_HALF[kind], markElapsed(props.kind, props.now)) : undefined,
    meter: props.stage === 'closed' || WITHOUT_CONTEXT.has(kind) ? undefined : ContextMeter($, e, props),
    actions: props.actions,
  })
}
