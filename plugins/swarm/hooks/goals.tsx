// The Goals tab, the pane's line on where the run stands and the banner of what waits on the person: drawn from props,
// with no atom of the pane's.
import type { EngineInterface } from 'claude-code'

import type { Goal, GoalState, Goals, Swarm } from '../types'
import { meterWidth } from './lead'
import { progressBar, semanticIcon, type SemanticIconKind } from './palette'
import { ageOf } from './roster'
import { PAUSE_KEY, budgetSplit, goalCount, goalText, runFigures, runLine, runPhase, userWaits, type RunTone } from './status'
import { compact } from './text'
import { imageSlot, pillButton, STEP_ROW, type AnyRenderEvent } from './view'

type Drawing = ReturnType<typeof imageSlot>
type Ink = 'success' | 'warning' | 'error'
interface StateView { readonly word: string; readonly icon: SemanticIconKind; readonly mark: string; readonly ink?: Ink }
/** Each goal state in the person's words. MARK is the terminal's, where no image is drawn. */
export const GOAL_VIEWS = {
  todo: { word: 'not started', icon: 'info', mark: '○' },
  work: { word: 'in work', icon: 'info', mark: '◐' },
  reported: { word: 'reported, not verified yet', icon: 'ready', mark: '◑' },
  verified: { word: 'verified, not landed yet', icon: 'ready', mark: '◕' },
  landed: { word: 'landed', icon: 'pass', mark: '●', ink: 'success' },
  done: { word: 'done', icon: 'pass', mark: '●', ink: 'success' },
  open: { word: 'left open', icon: 'warn', mark: '!', ink: 'warning' },
} as const satisfies Record<GoalState, StateView>

const TONE_INKS: Readonly<Record<RunTone, Ink | undefined>> = { calm: undefined, good: 'success', waiting: 'warning', bad: 'error' }
const ICON_PX = { width: 12, height: 12 } as const
const BAR_HEIGHT = 6

interface GoalsProps {
  readonly goals: Goals | undefined
  readonly isUnavailable: boolean
  readonly columns: number
  readonly onOpenPost: (seq: number) => Promise<void>
}

function goalRow($: EngineInterface, e: AnyRenderEvent, goal: Goal, isRegistered: boolean, onOpenPost: GoalsProps['onOpenPost']): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const view: StateView = GOAL_VIEWS[goal.state]
  const owners = isRegistered || goal.label !== `@${goal.id}` ? goal.owners.map(owner => `@${owner}`).join(' ') : ''
  return (
    <Box key={`goal-${goal.id}`} flexDirection="column" gap="xs" borderStyle="round" borderColor={view.ink ?? 'subtle'} borderDimColor paddingX="sm" paddingY="xs" minWidth={0}>
      <Box flexDirection="row" alignItems="center" columnGap="xs" minWidth={0}>
        {imageSlot($, e, { source: semanticIcon(view.icon), alt: view.word, ...ICON_PX }) ?? <Text color={view.ink}>{view.mark}</Text>}
        <Box flexShrink={1} minWidth={0}><Text weight="semibold" wrap="wrap">{goal.label}</Text></Box>
      </Box>
      <Text size="caption" color={view.ink} dimColor={view.ink === undefined} wrap="wrap">{[view.word, owners].filter(Boolean).join(' · ')}</Text>
      {goal.why !== '' && <Text size="caption" wrap="wrap">{goal.why}</Text>}
      {goal.seq > 0 && (
        <Box {...STEP_ROW}>
          {pillButton($, e, { key: `goal-post-${goal.id}`, label: `Open post #${goal.seq}`, onPress: () => onOpenPost(goal.seq) })}
        </Box>
      )}
    </Box>
  )
}

/** The task's goals as a checklist under one bar; the members' scopes when none was registered. */
export function GoalsView($: EngineInterface, e: AnyRenderEvent, { goals, isUnavailable, columns, onOpenPost }: GoalsProps): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const count = goalCount(goals)
  if (!goals || !count) {
    return (
      <Box flexDirection="row" alignItems="center" columnGap="xs" marginTop="sm" borderStyle="round" borderColor={isUnavailable ? 'warning' : 'subtle'} borderDimColor paddingX="sm" paddingY="xs" minWidth={0}>
        {imageSlot($, e, { source: semanticIcon(isUnavailable ? 'warn' : 'info'), alt: isUnavailable ? 'Unavailable' : 'Info', ...ICON_PX })}
        <Box flexShrink={1} minWidth={0}>
          <Text dimColor wrap="wrap">{isUnavailable ? 'The goals could not be read from the board.' : 'No goals yet. They show here once the task is briefed.'}</Text>
        </Box>
      </Box>
    )
  }
  const ratio = count.done / count.of
  const width = meterWidth(columns)
  return (
    <Box flexDirection="column" marginTop="sm" gap="sm" minWidth={0}>
      <Box key="goals-progress" flexDirection="row" alignItems="center" columnGap="xs" flexWrap="wrap" minWidth={0}>
        {imageSlot($, e, { source: progressBar(ratio, 'success', false, 0, width), alt: goalText(goals), width, height: BAR_HEIGHT })}
        <Text weight="medium" tabular>{goalText(goals)}</Text>
      </Box>
      {!goals.registered && <Text size="caption" dimColor wrap="wrap">No goals were registered for this task, so each member's own scope is listed.</Text>}
      {goals.items.map(goal => goalRow($, e, goal, goals.registered, onOpenPost))}
    </Box>
  )
}

interface StandingProps { readonly shown: Swarm; readonly now: number; readonly isDriven: boolean }

/** The status line's own words at the top of the pane; under the banner, which says what the run waits for, its figures alone. */
export function RunLine($: EngineInterface, e: AnyRenderEvent, { shown, now, isDriven }: StandingProps): Drawing {
  const { Text } = $.ui.resolve(e)
  const isBannered = userWaits(shown).length > 0
  const ink = isBannered ? undefined : TONE_INKS[runPhase(shown, now, isDriven).tone]
  return <Text key="run-line" weight="medium" color={ink} tabular wrap="wrap">{isBannered ? runFigures(shown, now) : runLine(shown, now, isDriven, ageOf)}</Text>
}

/** Who spent the run's tokens: in a run an agent coordinates the leader's share is its own figure. */
export function budgetShares(shown: Swarm): string {
  const { total, leader, coordinator, team } = budgetSplit(shown)
  if (!total) return ''
  return [shown.lead && `leader ${compact(leader)}`, `coordinator ${compact(coordinator)}`, `team ${compact(team)}`].filter(Boolean).join(' · ')
}

export interface WaitBannerProps extends Omit<StandingProps, 'now'> {
  /** Why a paused run stays paused and what moves it on, where the pane has more to say of the pause than its own step. */
  readonly pause?: string
  readonly onOpenPost: (seq: number) => Promise<void>
}
/** What waits on the person, above everything else on the pane: the first thing large, any other in a line of its own. */
export function WaitBanner($: EngineInterface, e: AnyRenderEvent, { shown, isDriven, pause, onOpenPost }: WaitBannerProps): Drawing {
  const [first, ...rest] = userWaits(shown)
  if (!first) return null
  const { Box, Text } = $.ui.resolve(e)
  const isPause = first.key.startsWith(PAUSE_KEY)
  const heading = isDriven ? 'NEEDS YOU' : 'WAITS FOR THE USER'
  const sentence = (text: string): string => `${text.charAt(0).toUpperCase()}${text.slice(1)}`
  return (
    <Box key="needs-you" flexDirection="column" gap="xs" borderStyle="round" borderColor="warning" paddingX="sm" paddingY="xs" marginBottom="sm" minWidth={0}>
      <Box flexDirection="row" alignItems="center" columnGap="xs" minWidth={0}>
        {imageSlot($, e, { source: semanticIcon('warn'), alt: 'Waiting', ...ICON_PX })}
        <Text size="caption" weight="semibold" color="warning">{first.kind === 'pause' ? 'PAUSED' : heading}</Text>
      </Box>
      <Text size="heading" weight="semibold" wrap="wrap">{sentence(first.what)}</Text>
      {first.detail !== '' && <Text wrap="wrap">{first.detail}</Text>}
      {isDriven && <Text weight="medium" color="warning" wrap="wrap">{(isPause && pause) || `Next: ${first.step}`}</Text>}
      {rest.map(wait => <Text key={`also-${wait.key}`} size="caption" wrap="wrap">{`Also: ${wait.what}${isDriven ? ` · ${wait.step}` : ''}`}</Text>)}
      {first.seq > 0 && <Box {...STEP_ROW}>{pillButton($, e, { key: 'needs-you-post', label: `Open post #${first.seq}`, onPress: () => onOpenPost(first.seq) })}</Box>}
    </Box>
  )
}
