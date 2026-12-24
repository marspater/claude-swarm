// The leader and the coordinator of a run with `coordinator=agent`: their words, their two cards and the header's line on
// who has the run. Everything is drawn from props; a run with `coordinator=session` gets null from every component here.
import type { EngineInterface } from 'claude-code'

import type { CoordinatorStanding, MemberStatus, ReturnReason } from '../types'
import { MEMBER_BEE_PX, memberBee, terminalStatusGlyph } from './hive'
import { HOLDER_MARK_PX, holderMark, memberAccents, progressBar, semanticIcon, statusDot, statusInk, successionMark, type HolderSpot, type SemanticIconKind } from './palette'
import { compact } from './text'
import { imageSlot, slotFloors, type AnyRenderEvent, type HUES } from './view'

export type CoordinatorMode = 'session' | 'agent'
export type { ReturnReason }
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

/** A value the pane saw change: what it was, and when. With no SINCE it is as it was first seen, and nothing moves. */
export interface Seen<TValue> { readonly value: TValue; readonly from?: TValue; readonly since?: number }

/** VALUE as seen at NOW. A first sight is still: a change the pane did not see happen is never replayed. */
export function seenChange<TValue>(was: Seen<TValue> | undefined, value: TValue, now: number): Seen<TValue> {
  if (!was) return { value }
  return was.value === value ? was : { value, from: was.value, since: now }
}

const sinceOf = (seen: Seen<unknown> | undefined, now: number): number | undefined =>
  seen?.since === undefined ? undefined : Math.max(0, now - seen.since)

type Drawing = ReturnType<typeof imageSlot>
type CardHue = (typeof HUES)[number] | 'subtle'
/** What a phase says and shows. HEADER is given the leader's name, which says whose conversation it is. */
interface PhaseView {
  readonly holder: HolderSpot
  readonly word: string
  readonly status: MemberStatus | 'paused'
  readonly icon: SemanticIconKind
  readonly detail: string
  readonly header: (leader: string) => string
}

/** Every state of the coordinator in the person's words: the row's status word, its line, and the header's line. */
export const PHASE_VIEWS = {
  unstarted: {
    holder: 'leader', word: 'not started', status: 'not started', icon: 'info',
    detail: 'no coordinator has started yet',
    header: leader => `${leader} has the run · no coordinator has started yet`,
  },
  starting: {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'info',
    detail: 'started, no step taken yet',
    header: () => 'The coordinator has the run · starting',
  },
  working: {
    holder: 'coordinator', word: 'working', status: 'coordinating', icon: 'info',
    detail: 'running the team',
    header: () => 'The coordinator has the run · working',
  },
  waiting: {
    holder: 'coordinator', word: 'waiting', status: 'waiting', icon: 'info',
    detail: 'waiting for news on the board',
    header: () => 'The coordinator has the run · waiting for news on the board',
  },
  'working-full': {
    holder: 'coordinator', word: 'working', status: 'coordinating', icon: 'warn',
    detail: 'hands over to a fresh coordinator after this turn',
    header: () => 'The coordinator has the run · hands over after this turn',
  },
  'waiting-full': {
    holder: 'coordinator', word: 'waiting', status: 'waiting', icon: 'warn',
    detail: 'hands over to a fresh coordinator next',
    header: () => 'The coordinator has the run · hands over next',
  },
  'working-landing': {
    holder: 'coordinator', word: 'working', status: 'coordinating', icon: 'info',
    detail: 'hands over to a fresh coordinator once this candidate is settled',
    header: () => 'The coordinator has the run · hands over once this candidate is settled',
  },
  'waiting-landing': {
    holder: 'coordinator', word: 'waiting', status: 'waiting', icon: 'info',
    detail: 'hands over to a fresh coordinator once this candidate is settled',
    header: () => 'The coordinator has the run · hands over once this candidate is settled',
  },
  unanswered: {
    holder: 'coordinator', word: 'not answering', status: 'unreachable', icon: 'warn',
    detail: 'has not answered; Swarm tries again',
    header: () => 'The coordinator has the run · not answering, Swarm tries again',
  },
  'handing-over': {
    holder: 'coordinator', word: 'handing over', status: 'coordinating', icon: 'info',
    detail: 'has one turn to write notes; a new one starts either way',
    header: () => 'The coordinator has the run · handing over to a new one',
  },
  changing: {
    holder: 'between', word: 'being replaced', status: 'waiting', icon: 'info',
    detail: 'a new coordinator is starting',
    header: () => 'The run is passing to a new coordinator',
  },
  'changing-notes': {
    holder: 'between', word: 'being replaced', status: 'waiting', icon: 'info',
    detail: 'left its notes; a new coordinator is starting',
    header: () => 'The run is passing to a new coordinator',
  },
  'changing-bare': {
    holder: 'between', word: 'being replaced', status: 'waiting', icon: 'warn',
    detail: 'left no notes; a new coordinator is starting',
    header: () => 'The run is passing to a new coordinator',
  },
  succeeding: {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'info',
    detail: 'new coordinator, no step taken yet',
    header: () => 'A new coordinator has the run · starting',
  },
  'succeeding-notes': {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'info',
    detail: 'new coordinator, starts from the last one\'s notes',
    header: () => 'A new coordinator has the run · starting',
  },
  'succeeding-bare': {
    holder: 'coordinator', word: 'starting', status: 'waiting', icon: 'warn',
    detail: 'starts from the board; the last one left no notes',
    header: () => 'A new coordinator has the run · starting without notes',
  },
  'returned-unreachable': {
    holder: 'leader', word: 'unreachable', status: 'unreachable', icon: 'error',
    detail: 'could not be reached; no longer has the run',
    header: leader => `${leader} has the run again · the coordinator could not be reached`,
  },
  'returned-replaced': {
    holder: 'leader', word: 'replaced', status: 'killed', icon: 'warn',
    detail: 'replaced; no new coordinator has started',
    header: leader => `${leader} has the run again · the coordinator was replaced and no new one has started`,
  },
  'returned-unknown': {
    holder: 'leader', word: 'gone', status: 'stopped', icon: 'warn',
    detail: 'no longer has the run; no reason was recorded',
    header: leader => `${leader} has the run again · the coordinator lost it, and no reason was recorded`,
  },
} as const satisfies Record<string, PhaseView>
export type Phase = keyof typeof PHASE_VIEWS

/** What waits for the person: HERE in the conversation that drives the run, AWAY where the run is only looked at. */
export const WAIT_WORDS = {
  budget: { here: 'a token budget is spent: raise it to go on', away: 'a token budget is spent' },
  accept: { here: 'the work is verified: /swarm-approve accept', away: 'the work is ready to accept' },
  close: { here: 'the last work landed: /swarm-approve close', away: 'the run is ready to close' },
  question: { here: 'a question for you is on the board', away: 'a question for the user is on the board' },
  // The run is complete when it is closed, so this one is said on a closed run's card alone.
  complete: { here: 'the run is complete; the leader reports it in the chat', away: 'the run is complete' },
} as const satisfies Record<string, { readonly here: string; readonly away: string }>

export const LEADER = 'Leader'
export const COORDINATOR_ROLE = 'runs the team: briefs, checks, landing the work'
export const LEADER_ROLE = 'your words, budgets, approvals and the final report'
const LEADER_ROLE_AWAY = 'the user\'s words, budgets, approvals and the final report'
export const leaderMeta = (isDriven: boolean): string => isDriven ? 'this conversation' : 'the user\'s conversation'

const NOTES_SUFFIX = { true: '-notes', false: '-bare' } as const
const FULL_PHASES = { working: 'working-full', waiting: 'waiting-full' } as const
const LANDING_PHASES = { working: 'working-landing', waiting: 'waiting-landing' } as const

/** Whether the coordinator's context reached the figure it restarts at; an unknown context never has. */
export const isFull = (room: ContextRoom): boolean => room.held !== undefined && Boolean(room.restartAt) && room.held >= room.restartAt

export function phaseOf(state: CoordinatorState, room: ContextRoom): Phase {
  if (state.kind === 'returned') return `returned-${state.why}`
  if (state.kind === 'changing' || state.kind === 'succeeding') {
    return state.hasNotes === undefined ? state.kind : `${state.kind}${NOTES_SUFFIX[`${state.hasNotes}`]}`
  }
  if ((state.kind === 'working' || state.kind === 'waiting') && isFull(room)) return (room.isLanding ? LANDING_PHASES : FULL_PHASES)[state.kind]
  return state.kind
}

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

export function holderText(phase: Phase, stage: RunStage, isDriven: boolean): string | undefined {
  if (stage === 'closed') return undefined
  const view: PhaseView = PHASE_VIEWS[phase]
  if (stage === 'paused' && view.holder === 'coordinator') return 'The coordinator has the run · paused'
  return view.header(`The leader (${leaderMeta(isDriven)})`)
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

/** What both cards and the header line share. NOW is the pane's clock, read at the draw. */
interface LeadProps {
  readonly mode: CoordinatorMode
  readonly state: CoordinatorState
  readonly room: ContextRoom
  readonly stage: RunStage
  readonly isDriven: boolean
  readonly columns: number
  readonly now: number
}
export interface HolderLineProps extends LeadProps { readonly holder?: Seen<HolderSpot> }

/** The header's line on who has the run, on a line of its own: cut nowhere, at any width. */
export function HolderLine($: EngineInterface, e: AnyRenderEvent, props: HolderLineProps): Drawing {
  if (props.mode === 'session') return null
  const phase = phaseOf(props.state, props.room)
  const said = holderText(phase, props.stage, props.isDriven)
  if (said === undefined) return null
  // The size of its context against the size a fresh one takes over at, beside whoever holds the role.
  const isHeld = PHASE_VIEWS[phase].holder === 'coordinator' && props.room.held !== undefined
  const text = isHeld ? `${said} · ${meterText(props.room, METER_WORDS_COLUMNS)}` : said
  const { Box, Text } = $.ui.resolve(e)
  const { holder } = PHASE_VIEWS[phase]
  const isReturned = props.state.kind === 'returned'
  const passed = props.holder?.from === undefined ? undefined : { from: props.holder.from, elapsed: sinceOf(props.holder, props.now) }
  return (
    <Box key="run-holder" flexDirection="row" alignItems="center" columnGap="xs" minWidth={0}>
      {imageSlot($, e, { source: holderMark(holder, isReturned ? 'waiting' : 'coordinating', passed), alt: text, ...HOLDER_MARK_PX })}
      <Box flexShrink={1} minWidth={0}>
        <Text size="caption" color={isReturned ? 'warning' : undefined} dimColor={!isReturned} wrap="wrap">{text}</Text>
      </Box>
    </Box>
  )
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
      <Text weight="semibold" color={hue}>{parts.title}</Text>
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
          {`${row.word}${props.tokens ? ` ·${unitSpace}${compact(props.tokens)}${unitSpace}tokens` : ''}`}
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
  const growth = held?.from === undefined ? undefined : { from: meterRatio({ ...room, held: held.from }), elapsed: sinceOf(held, now) }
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
// A coordinator that is not there holds no context: these cards have no meter.
const WITHOUT_CONTEXT: readonly CoordinatorState['kind'][] = ['unstarted', 'changing', 'returned']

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
    mark: isSucceeded ? successionMark(SUCCESSION_HALF[kind], sinceOf(props.kind, props.now)) : undefined,
    meter: props.stage === 'closed' || WITHOUT_CONTEXT.includes(kind) ? undefined : ContextMeter($, e, props),
    actions: props.actions,
  })
}
