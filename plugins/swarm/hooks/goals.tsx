// The Goals tab: a card for each goal, whose subtasks open on a press. Drawn from props, with no atom of the pane's.
import type { EngineInterface } from 'claude-code'

import type { Goal, GoalPart, GoalState, Goals } from '../types'
import { meterWidth } from './lead'
import { chevron, progressBar, semanticIcon, type SemanticIconKind } from './palette'
import { goalCount, goalText } from './status'
import { counted } from './text'
import { disclosure, imageSlot, wideBar, type AnyRenderEvent } from './view'

type Drawing = ReturnType<typeof imageSlot>
type Ink = 'success' | 'warning'
interface StateView { readonly word: string; readonly icon: SemanticIconKind; readonly mark: string; readonly ink?: Ink }
/** Each goal state in a word or two. MARK is the terminal's, where no image is drawn; INK is the tag's, none for what has not begun. */
export const GOAL_VIEWS = {
  todo: { word: 'Not started', icon: 'info', mark: '○' },
  work: { word: 'In work', icon: 'ready', mark: '◐', ink: 'warning' },
  reported: { word: 'Reported', icon: 'ready', mark: '◑', ink: 'warning' },
  verified: { word: 'Verified', icon: 'ready', mark: '◕', ink: 'warning' },
  landed: { word: 'Landed', icon: 'pass', mark: '●', ink: 'success' },
  done: { word: 'Done', icon: 'pass', mark: '●', ink: 'success' },
  open: { word: 'Left open', icon: 'warn', mark: '!', ink: 'warning' },
} as const satisfies Record<GoalState, StateView>
// See-through, so one tint does on a light ground and a dark one.
const TAG_GROUNDS = { success: '#4cc4802e', warning: '#e0ae4f2e', none: '#8c8c8c2e' } as const satisfies Record<Ink | 'none', string>

const ICON_PX = { width: 12, height: 12 } as const
const BAR_HEIGHT = 6
// How many uncovered parts a card lists: the posts have the rest.
const LEFT_SHOWN = 5
// Under this a subtask's row has no room for its member's name beside its own.
const OWNER_COLUMNS = 48
// A bar as wide as a card's inside, in the pane's own pixels a column, as the replay's timeline is.
const CARD_BORDER_COLUMNS = 3
const COLUMN_PX = 8.5
const BAR_LEAST = 120

interface GoalsProps {
  readonly goals: Goals | undefined
  readonly isUnavailable: boolean
  readonly columns: number
  readonly onOpenPost: (seq: number) => Promise<void>
  /** Whether KEY, a goal's id or that of its list of uncovered parts, was pressed open. */
  readonly isOpen: (key: string) => boolean
  readonly onToggle: (key: string) => void
}

const isSettled = (state: GoalState): boolean => state === 'landed' || state === 'done'

function partRow($: EngineInterface, e: AnyRenderEvent, goal: Goal, part: GoalPart, { columns, onOpenPost }: GoalsProps): Drawing {
  const { Box, Button, Text } = $.ui.resolve(e)
  const view: StateView = GOAL_VIEWS[part.state]
  const owners = part.owners.map(owner => `@${owner}`).join(' ')
  // A member with nothing said of what it owns is named by its name alone.
  const who = columns < OWNER_COLUMNS || part.label === owners ? '' : owners
  return (
    <Box key={`part-${goal.id}-${part.id}`} flexDirection="row" alignItems="center" justifyContent="space-between" columnGap="sm" minWidth={0}>
      <Box flexDirection="row" alignItems="center" columnGap="xs" flexShrink={1} minWidth={0}>
        {imageSlot($, e, { source: semanticIcon(view.icon), alt: view.word, ...ICON_PX }) ?? <Text color={view.ink}>{view.mark}</Text>}
        <Box flexShrink={1} minWidth={0}><Text size="caption" wrap="truncate-end">{part.label}</Text></Box>
        {who !== '' && <Box flexShrink={0}><Text size="caption" dimColor>{who}</Text></Box>}
      </Box>
      <Box flexDirection="row" alignItems="center" columnGap="xs" flexShrink={0}>
        {!isSettled(part.state) && <Text size="caption" color={part.state === 'open' ? 'warning' : undefined} dimColor={part.state !== 'open'}>{view.word.toLowerCase()}</Text>}
        {part.seq > 0 && (
          <Button key={`part-post-${goal.id}-${part.id}`} plain label={`Open post #${part.seq}`} onPress={() => onOpenPost(part.seq)}>
            <Box><Text size="caption" underline tabular>{`#${part.seq}`}</Text></Box>
          </Button>
        )}
      </Box>
    </Box>
  )
}

/** What is under GOAL's card once it is open: its reason or its evidence, its subtasks, and what the reports did not cover. */
function goalBody($: EngineInterface, e: AnyRenderEvent, goal: Goal, left: readonly string[], props: GoalsProps): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const leftKey = `${goal.id}:left`
  const isListed = props.isOpen(leftKey)
  return (
    <Box key={`goal-body-${goal.id}`} flexDirection="column" gap="xs" paddingLeft="md" minWidth={0}>
      {goal.why !== '' && <Text size="caption" color={goal.state === 'open' ? 'warning' : undefined} dimColor={goal.state !== 'open'} wrap="wrap">{goal.why}</Text>}
      {goal.parts.map(part => partRow($, e, goal, part, props))}
      {left.length > 0 && disclosure($, e, { key: `goal-left-${goal.id}`, label: `${counted(left.length, 'part')} not covered`, isOpen: isListed, onPress: () => props.onToggle(leftKey) })}
      {isListed && left.length > 0 && (
        <Box key={`goal-left-list-${goal.id}`} flexDirection="column" paddingLeft="md" minWidth={0}>
          {left.slice(0, LEFT_SHOWN).map(text => <Text key={`goal-left-${goal.id}-${text}`} size="caption" dimColor wrap="truncate-end">{text}</Text>)}
          {left.length > LEFT_SHOWN && <Text size="caption" dimColor>{`and ${left.length - LEFT_SHOWN} more`}</Text>}
        </Box>
      )}
    </Box>
  )
}

function goalCard($: EngineInterface, e: AnyRenderEvent, goal: Goal, props: GoalsProps): Drawing {
  const { Box, Button, Text } = $.ui.resolve(e)
  const { goals, columns } = props
  const view: StateView = GOAL_VIEWS[goal.state]
  const left = goal.owners.flatMap(owner => goals?.left[owner] ?? [])
  // A scope that is its own goal has one piece, itself: its post is shown on that row.
  const shown: Goal = goal.parts.length || !goal.seq ? goal : { ...goal, parts: [goal] }
  const hasMore = shown.parts.length > 0 || left.length > 0 || goal.why !== ''
  const isOpen = hasMore && props.isOpen(goal.id)
  const settled = goal.parts.filter(part => isSettled(part.state)).length
  const ratio = goal.parts.length ? settled / goal.parts.length : Number(isSettled(goal.state))
  const count = goal.parts.length ? `${settled} of ${goal.parts.length}` : view.word
  const width = Math.max(BAR_LEAST, Math.round((columns - CARD_BORDER_COLUMNS) * COLUMN_PX))
  const face = (
    <Box flexDirection="column" gap="xs" minWidth={0}>
      <Box flexDirection="row" alignItems="center" justifyContent="space-between" columnGap="sm" minWidth={0}>
        <Box flexDirection="row" alignItems="center" columnGap="xs" flexShrink={1} minWidth={0}>
          {imageSlot($, e, { source: semanticIcon(view.icon), alt: view.word, ...ICON_PX }) ?? <Text color={view.ink}>{view.mark}</Text>}
          <Box flexShrink={1} minWidth={0}><Text weight="semibold" wrap={isOpen ? 'wrap' : 'truncate-end'}>{goal.label}</Text></Box>
        </Box>
        <Box flexDirection="row" alignItems="center" columnGap="xs" flexShrink={0}>
          <Box backgroundColor={e.surface === 'terminal' ? undefined : TAG_GROUNDS[view.ink ?? 'none']} paddingX="xs">
            <Text size="caption" weight="medium" color={view.ink} dimColor={view.ink === undefined}>{view.word}</Text>
          </Box>
          {hasMore && (imageSlot($, e, { source: chevron(isOpen), alt: isOpen ? 'open' : 'closed', ...ICON_PX }) ?? <Text dimColor>{isOpen ? '▾' : '▸'}</Text>)}
        </Box>
      </Box>
      {wideBar($, e, { source: progressBar(ratio, goal.state === 'open' ? 'warning' : 'success', false, 0, width), alt: count, width, height: BAR_HEIGHT })}
    </Box>
  )
  return (
    <Box key={`goal-${goal.id}`} flexDirection="column" gap="xs" borderStyle="round" borderColor="subtle" borderDimColor hover={hasMore ? { borderDimColor: false } : undefined} paddingX="sm" paddingY="xs" minWidth={0}>
      {hasMore
        ? <Button key={`goal-open-${goal.id}`} plain label={`${goal.label}: ${view.word}, ${isOpen ? 'open' : 'closed'}`} onPress={() => props.onToggle(goal.id)}>{face}</Button>
        : face}
      {isOpen && goalBody($, e, shown, left, props)}
    </Box>
  )
}

/** The task's goals under one bar, a card each; the members' scopes when none was registered. */
export function GoalsView($: EngineInterface, e: AnyRenderEvent, props: GoalsProps): Drawing {
  const { Box, Text } = $.ui.resolve(e)
  const { goals, isUnavailable, columns } = props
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
  const width = meterWidth(columns)
  return (
    <Box flexDirection="column" marginTop="sm" gap="sm" minWidth={0}>
      <Box key="goals-progress" flexDirection="row" alignItems="center" columnGap="xs" flexWrap="wrap" minWidth={0}>
        {imageSlot($, e, { source: progressBar(count.done / count.of, 'success', false, 0, width), alt: goalText(goals), width, height: BAR_HEIGHT })}
        <Text weight="medium" tabular>{goalText(goals)}</Text>
      </Box>
      {!goals.registered && <Text size="caption" dimColor wrap="wrap">No goals were registered for this task, so each member's own scope is listed.</Text>}
      {goals.items.map(goal => goalCard($, e, goal, props))}
    </Box>
  )
}
