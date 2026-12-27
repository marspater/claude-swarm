// The top of the pane: the banner of what waits on the person, then the header, whose figures open on a press. Drawn from
// props, with no atom of the pane's.
import type { EngineInterface } from 'claude-code'

import type { Swarm } from '../types'
import { coordinatorRow, holderOf, meterText, meterWidth, phaseOf, type ContextRoom, type CoordinatorState, type RunStage } from './lead'
import { progressBar, semanticIcon, type BarTone } from './palette'
import { PAUSE_KEY, budgetSplit, checkDetail, goalCount, headLines, runPhase, runWaitsFor, teamText, uncoveredText, userWaits, type Standing, type RunTone, type WaitKind } from './status'
import { compact } from './text'
import { STEP_ROW, disclosure, imageSlot, pillButton, type AnyRenderEvent } from './view'

type Drawing = ReturnType<typeof imageSlot>
const TONE_INKS = { calm: undefined, good: 'success', waiting: 'warning', bad: 'error' } as const satisfies Record<RunTone, 'success' | 'warning' | 'error' | undefined>
const ICON_PX = { width: 12, height: 12 } as const
const BAR_HEIGHT = 6
// The widest name of a fact, `Coordinator`, in a caption's cells and in a terminal's: every fact starts at one edge.
const NAME_COLUMNS = { rich: 9.5, terminal: 13 } as const
const COORDINATOR_WORDS_COLUMNS = 80
const capitalised = (text: string): string => `${text.charAt(0).toUpperCase()}${text.slice(1)}`

/** Who spent the run's tokens: in a run an agent coordinates the leader's share is its own figure. */
export function budgetShares(shown: Swarm): string {
  const { total, leader, coordinator, team } = budgetSplit(shown)
  if (!total) return ''
  return [shown.lead && `leader ${compact(leader)}`, `coordinator ${compact(coordinator)}`, `team ${compact(team)}`].filter(Boolean).join(' · ')
}

export interface WaitBannerProps {
  readonly shown: Swarm
  readonly isDriven: boolean
  /** Why a paused run stays paused and what moves it on, where the pane has more to say of the pause than its own step. */
  readonly pause?: string
  /** The button that moves a paused run on, where one does. */
  readonly pauseStep?: Drawing | false
  /** The buttons of what the person approves, by the kind of wait each ends; none where this conversation does not drive the run. */
  readonly approvals: { readonly [Kind in WaitKind]?: Drawing }
  readonly onOpenPost: (seq: number) => Promise<void>
}
/**
 * What waits on the person, above everything else on the pane: the first thing large, any other in a line of its own. A
 * run that is over and waits for nothing but its close is told by the header's own first lines.
 */
export function WaitBanner($: EngineInterface, e: AnyRenderEvent, { shown, isDriven, pause, pauseStep, approvals, onOpenPost }: WaitBannerProps): Drawing {
  const waits = userWaits(shown)
  const [first, ...others] = waits.filter(wait => wait.kind !== 'close')
  if (!first) return null
  const rest = [...others, ...waits.filter(wait => wait.kind === 'close')]
  const { Box, Text } = $.ui.resolve(e)
  const isPause = first.key.startsWith(PAUSE_KEY)
  const steps = [isPause && isDriven && pauseStep, ...waits.map(wait => approvals[wait.kind])].filter(Boolean)
  const heading = isDriven ? 'NEEDS YOU' : 'WAITS FOR THE USER'
  return (
    <Box key="needs-you" flexDirection="column" gap="xs" borderStyle="round" borderColor="warning" paddingX="sm" paddingY="xs" marginBottom="sm" minWidth={0}>
      <Box flexDirection="row" alignItems="center" columnGap="xs" minWidth={0}>
        {imageSlot($, e, { source: semanticIcon('warn'), alt: 'Waiting', ...ICON_PX })}
        <Text size="caption" weight="semibold" color="warning">{first.kind === 'pause' ? 'PAUSED' : heading}</Text>
      </Box>
      <Text size="heading" weight="semibold" wrap="wrap">{capitalised(first.what)}</Text>
      {first.detail !== '' && <Text wrap="wrap">{first.detail}</Text>}
      {isDriven && <Text weight="medium" color="warning" wrap="wrap">{(isPause && pause) || `Next: ${first.step}`}</Text>}
      {rest.map(wait => <Text key={`also-${wait.key}`} size="caption" wrap="wrap">{[`Also: ${wait.what}`, isDriven && wait.step].filter(Boolean).join(' · ')}</Text>)}
      {steps.length > 0 && <Box {...STEP_ROW}>{steps}</Box>}
      {first.seq > 0 && <Box {...STEP_ROW}>{pillButton($, e, { key: 'needs-you-post', label: `Open post #${first.seq}`, onPress: () => onOpenPost(first.seq) })}</Box>}
    </Box>
  )
}

/** The coordinator of a run an agent coordinates, as its card has it. */
export interface HeaderLead { readonly state: CoordinatorState; readonly room: ContextRoom; readonly stage: RunStage }
interface FactsProps {
  readonly shown: Swarm
  readonly now: number
  readonly columns: number
  readonly isDriven: boolean
  /** Where each member standing by is with its work. */
  readonly standings?: ReadonlyMap<string, Standing>
  readonly lead?: HeaderLead
  readonly checks: string
  readonly milestone: Drawing
  readonly budgetTone: BarTone
  /** What the board estimates the team to spend in all, while a budget is set. */
  readonly estimate?: number
}

/** The run's figures, a name and a value each, on two edges: what the header's own line has no room for. */
function RunFacts($: EngineInterface, e: AnyRenderEvent, { shown, now, columns, isDriven, lead, checks, milestone, budgetTone, standings, estimate }: FactsProps): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const isTerminal = e.surface === 'terminal'
  const width = meterWidth(Math.min(columns, COORDINATOR_WORDS_COLUMNS - 1))
  const bar = (ratio: number, tone: BarTone, alt: string): Drawing => imageSlot($, e, { source: progressBar(ratio, tone, false, 0, width), alt, width, height: BAR_HEIGHT })
  const count = goalCount(shown.goals)
  const { total, percent } = budgetSplit(shown)
  const uncovered = uncoveredText(shown.goals)
  const shares = budgetShares(shown)
  const phase = runPhase(shown, now)
  const row = lead && lead.stage !== 'closed' ? coordinatorRow(phaseOf(lead.state, lead.room), lead.stage) : undefined
  // A coordinator at rest waits for more than news, where the board says what comes next.
  const waitsFor = lead && phaseOf(lead.state, lead.room) === 'waiting' && lead.stage !== 'paused' ? runWaitsFor(shown, isDriven) : ''
  const envelope = shown.budgetEnvelope ? ` · envelope ${compact(shown.budgetEnvelope)}` : ''
  const share = isTerminal ? ` · ${percent}% spent` : ''
  const planned = estimate === undefined ? '' : ` · estimate ${compact(estimate)}`
  const spent = shown.budget ? `${compact(total)} of ${compact(shown.budget)}${envelope}${share}${planned}` : compact(total)
  const facts: readonly (readonly [name: string, value: Drawing | undefined | false])[] = [
    ['Goals', count && (
      <Box flexDirection="row" alignItems="center" columnGap="xs" flexWrap="wrap" minWidth={0}>
        {bar(count.done / count.of, 'success', `${count.done} of ${count.of} done`)}
        <Text size="caption" tabular>{`${count.done} of ${count.of}`}</Text>
        {uncovered !== '' && <Text size="caption" dimColor tabular>{uncovered}</Text>}
      </Box>
    )],
    ['Tokens', (total > 0 || shown.budget > 0) && (
      <Box flexDirection="column" gap="xs" minWidth={0}>
        <Box flexDirection="row" alignItems="center" columnGap="xs" flexWrap="wrap" minWidth={0}>
          {shown.budget > 0 && bar(total / shown.budget, budgetTone, `${percent}% of the budget spent`)}
          <Text size="caption" tabular wrap="wrap">{spent}</Text>
        </Box>
        {shares !== '' && <Text size="caption" dimColor tabular wrap="wrap">{shares}</Text>}
      </Box>
    )],
    ['Coordinator', row && lead && (
      <Box key="run-holder" minWidth={0}>
        <Text size="caption" color={lead.state.kind === 'returned' ? 'warning' : undefined} wrap="wrap">
          {waitsFor ? `waiting for ${waitsFor}` : row.detail}
          {/* The size of its context against the size a fresh one takes over at, beside whoever holds the role. */}
          {holderOf(lead.state, lead.room) === 'coordinator' && lead.room.held !== undefined && <Text dimColor>{` · ${meterText(lead.room, COORDINATOR_WORDS_COLUMNS)}`}</Text>}
        </Text>
      </Box>
    )],
    // While a step runs its command stands here, whole: the line above names the step and never the command.
    ['Checks', (checkDetail(shown) !== '' || (checks !== '' && phase.on !== 'checks')) && <Text size="caption" tabular wrap="wrap">{checkDetail(shown) || checks}</Text>],
    ['Milestone', milestone],
    ['Team', <Text key="run-team" size="caption" tabular wrap="wrap">{teamText(shown, standings ?? new Map())}</Text>],
  ]
  return (
    <Box key="run-facts" flexDirection="column" gap="xs" minWidth={0}>
      {facts.filter(([, value]) => value).map(([name, value]) => (
        <Box key={`fact-${name}`} flexDirection="row" minWidth={0}>
          <Box flexShrink={0} width={isTerminal ? NAME_COLUMNS.terminal : NAME_COLUMNS.rich}><Text size="caption" dimColor>{name}</Text></Box>
          <Box flexGrow={1} flexShrink={1} minWidth={0}>{value}</Box>
        </Box>
      ))}
    </Box>
  )
}

export interface RunHeaderProps extends FactsProps {
  /** The title, two lines of it at most beside the hive; TITLESTEP opens the rest. */
  readonly title: string
  readonly titleStep: Drawing | false
  readonly hive: Drawing
  /** Whether the run's line stands beside the hive, as the title does, or under both. */
  readonly isLineBeside: boolean
  /** The budget's bar, as wide as the pane. */
  readonly budgetBar: Drawing | false
  readonly pause?: string
  /** The button that closes a run which waits for nothing else. */
  readonly closeStep?: Drawing | false
  /** The buttons that raise a budget the estimate has passed, before it is spent. */
  readonly raises?: readonly Drawing[] | false
  readonly isOpen: boolean
  readonly onToggle: () => void
}

/**
 * The pane's header: the title beside the hive, and one line on where the run stands. In a wide pane that line is beside
 * the hive too (ISLINEBESIDE), so a larger hive fills the room beside both; else it is under both, over the pane's whole
 * width, as every later line is. The pane's width alone decides, never the line's text: a line that moved as its
 * figures grew would have the header jump. Everything starts at one edge.
 */
export function RunHeader($: EngineInterface, e: AnyRenderEvent, props: RunHeaderProps): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const { shown, now, isDriven, pause } = props
  const { line, tone, next, note } = headLines(shown, now, isDriven)
  const broken = (['failed', 'unreachable', 'stopped'] as const).flatMap(status => {
    const count = shown.isClosed ? 0 : shown.members.filter(one => one.status === status).length
    return count ? [`${count} ${status}`] : []
  }).join(' · ')
  // The host keeps the key of a Box, not that of a Text.
  const lines = [
    ['run-line', line, { weight: 'medium', color: TONE_INKS[tone] }],
    ['run-next-step', next, { weight: 'medium', color: 'warning' }],
    ['run-note', note, { size: 'caption' }],
    ['run-broken', broken, { size: 'caption', weight: 'medium', color: 'error' }],
    ['run-pause-reason', pause, { size: 'caption', color: 'warning' }],
  ] as const
  const said = lines.filter(([, text]) => text).map(([key, text, look]) => <Box key={key} minWidth={0}><Text {...look} tabular wrap="wrap">{text}</Text></Box>)
  const beside = line && props.isLineBeside ? 1 : 0
  return (
    <Box key="run-header" flexDirection="column" gap="xs" minWidth={0}>
      <Box flexDirection="row" alignItems="center" justifyContent="space-between" columnGap="sm" minWidth={0}>
        <Box flexDirection="column" gap="xs" flexGrow={1} flexShrink={1} minWidth={0}>
          <Text size="heading" weight="semibold" wrap="wrap">{props.title}</Text>
          {props.titleStep}
          {said.slice(0, beside)}
        </Box>
        {props.hive}
      </Box>
      {said.slice(beside)}
      {next && props.closeStep && <Box {...STEP_ROW}>{props.closeStep}</Box>}
      {props.budgetBar}
      {props.raises && props.estimate !== undefined && (
        <Box key="run-short" {...STEP_ROW}>
          <Text size="caption" color="warning" wrap="wrap">{`The team is estimated at ${compact(props.estimate)}, over the ${compact(shown.budgetEnvelope ?? shown.budget)} the run may spend`}</Text>
          {props.raises}
        </Box>
      )}
      {disclosure($, e, { key: 'run-details', label: 'Details', isOpen: props.isOpen, onPress: props.onToggle })}
      {props.isOpen && RunFacts($, e, props)}
    </Box>
  )
}
