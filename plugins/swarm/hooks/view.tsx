// Pane pieces that hold no atom: drawn from props, and `openBoard`, which opens the pane; they live apart from the hooks.
import type { EngineInterface, ResolveInput } from 'claude-code'

import type { Milestone, MilestoneBoundary, Post, Swarm } from '../types'
import { CLIP, counted, formatMarkdown, verdictOf } from './text'
import { acceptPolicy, isChecking, isGating } from './roster'
import { SWITCH_PX, chevron, emblemStateOf, liveIndicator, memberAccents, memberHex, progressBar, semanticIcon, swarmEmblem, toggleSwitch, verdictIconOf } from './palette'
import { graphHeight, graphWidth } from './graph'
import { noteRenderCause } from './render-log'
import { userWaits } from './status'

export const PANE = 'swarm'
const TITLE = 'Swarm Board'
const SHORTCUT = 'swarm-board-shortcut'
// A commit shown by its first seven characters.
const SHORT_COMMIT = 7

// Roster order picks the member's hue across the board and cards.
export const HUES = ['claude', 'suggestion', 'planMode', 'ide', 'merged', 'permission', 'remember', 'autoAccept'] as const
/**
 * The ink of a name or a title that has a hue. A terminal draws each colour name as its own. The app gives four of the
 * eight one blue, and its brand ink is under 4.5:1 on its dark surfaces: there the text keeps the default ink, and the
 * hexagon, the card's border and the bee carry the hue.
 */
export const nameInk = <THue extends string>(surface: string, hue: THue): THue | undefined => (surface === 'terminal' ? hue : undefined)

type Node = { type?: string; props?: { key?: unknown }; children?: unknown[] }

export function findKey(node: unknown, key: string): Node | undefined {
  if (!node || typeof node !== 'object') return undefined
  const n = node as Node
  if (n.props?.key === key) return n
  for (const child of n.children ?? []) {
    const match = findKey(child, key)
    if (match) return match
  }
  return undefined
}

export function textCount(node: unknown): number {
  if (!node || typeof node !== 'object') return 0
  const n = node as Node
  return n.type === 'Text' ? 1 : (n.children ?? []).reduce<number>((sum, child) => sum + textCount(child), 0)
}

export interface ShortcutBadge {
  readonly text: string
  readonly color: 'warning' | 'success' | 'claude'
  readonly isPrimary: boolean
}

// The pane's own measures, in CSS pixels: a column is 8.77 across, as `graph.ts` measures a label's legibility with it,
// and a line is taken as 24, the larger of what the pane's chrome gives one (the tab bar's half-line padding puts it
// near 17). The larger figure is the one that keeps a slot from ever asking for more room than the image itself does.
const SLOT_COLUMN_PX = 8.77
const SLOT_ROW_PX = 24

/** The room an image's slot asks for, in the pane's cells: floors, so an image drawn larger still sets its row. */
export function slotFloors(width: number, height: number): { minWidth: number; minHeight: number } {
  const cells = (px: number, of: number) => Math.floor((px / of) * 10) / 10
  return { minWidth: cells(width, SLOT_COLUMN_PX), minHeight: cells(height, SLOT_ROW_PX) }
}

/**
 * An image held in a slot of its own: the `Svg` at the size its site declares, inside a `Box` of that same size in the
 * pane's own cells. The desktop draws every image on the pane anew on each render, and an image it has just made asks
 * for no size until it is drawn: the slot then keeps the row the image was drawn in, so nothing above or below it moves
 * and the board does not jump under the pointer.
 */
export function imageSlot(
  $: EngineInterface,
  e: AnyRenderEvent,
  props: { key?: string; source: string; alt: string; width: number; height: number; isInteractive?: boolean },
) {
  if (e.surface === 'terminal') return null
  const { Box, Svg } = $.ui.resolve(e)
  return (
    <Box key={props.key} flexShrink={0} alignItems="center" justifyContent="center" {...slotFloors(props.width, props.height)}>
      <Svg source={props.source} alt={props.alt} width={props.width} height={props.height} isInteractive={props.isInteractive} />
    </Box>
  )
}

/** A bar as wide as what holds it, from its left edge: an estimate of that width is short of it, never in the middle of it. */
export function wideBar($: EngineInterface, e: AnyRenderEvent, props: Parameters<typeof imageSlot>[2]) {
  const { Box } = $.ui.resolve(e)
  const bar = imageSlot($, e, props)
  return bar && <Box flexDirection="row">{bar}</Box>
}

/** What an open run is doing, in a few words and their colour. */
export interface RunStanding { readonly text: string; readonly color: ShortcutBadge['color'] }
/**
 * What an open run is doing: paused, working, coordinating, checking, waiting for the person, landed. The one order of
 * them, for the band's badge and the minimised pane. IS_DRIVEN: this conversation drives the run, so its person is `you`.
 * CHECKS are the running checks' own words, with their age, where the caller has them.
 */
export function runStanding(shown: Swarm, isDriven = true, checks = 'checks running'): RunStanding | undefined {
  const working = shown.members.filter(m => m.status === 'working').length
  const coordinating = shown.members.filter(m => m.status === 'coordinating').length
  const waits = userWaits(shown)
  const needs = isDriven ? 'needs you' : 'waits for the user'
  // First that holds names the run: a pause outranks the members' own work.
  const row = ([
    [shown.isPaused, 'paused', 'warning'],
    [working > 0, `${working} working`, 'success'],
    // Only the person can answer these. This conversation's own turn, which reads as coordinating, must not hide them.
    [waits.some(wait => wait.kind === 'returned' || wait.kind === 'question'), needs, 'warning'],
    [coordinating > 0, `${coordinating} coordinating`, 'claude'],
    // No member works while a candidate's checks run: without this row the run read as finished (seen 2026-12-23).
    [isChecking(shown), checks, 'success'],
    [isGating(shown), 'checks running', 'success'],
    [waitsForAcceptance(shown), isDriven ? 'waiting for you' : needs, 'warning'],
    [waits.some(wait => wait.kind === 'close'), `${shown.landed?.final ? 'landed' : 'finished'}, ${needs}`, 'warning'],
    [shown.isResting === true, 'landed', 'success'],
  ] as const).find(([holds]) => holds)
  return row && { text: row[1], color: row[2] }
}

/** The Swarm Board shortcut's badge: where the run stands (`runStanding`) and its attention count. */
export function shortcutBadge(shown: Swarm | undefined): ShortcutBadge {
  if (shown === undefined || shown.dir === '' || shown.isClosed) return { text: '', color: 'claude', isPrimary: false }
  const working = shown.members.filter(m => m.status === 'working').length
  const attention = shown.attention.length
  const activity = runStanding(shown)?.text
  const text = [activity, attention > 0 ? attentionCount(attention) : undefined].filter(Boolean).join(' · ')
  const calm = working > 0 || isChecking(shown) || isGating(shown) ? 'success' : 'claude'
  return { text, color: shown.isPaused || attention > 0 ? 'warning' : calm, isPrimary: !shown.isPaused || attention > 0 }
}

/** How many attention items an open run holds, as the band, the widget and the pane say it: `1 needs attention`, `2 need attention`. */
export const attentionCount = (items: number): string => `${items} ${items === 1 ? 'needs' : 'need'} attention`

/**
 * What a card in the chat says of SHOWN: its border, and its caption, which says the same in words. With no run to show
 * the caption is OTHERWISE.
 */
export function runCard($: EngineInterface, e: AnyRenderEvent, shown: Swarm | undefined, otherwise: string) {
  const { Text } = $.ui.resolve(e)
  if (!shown) return { borderColor: 'subtle', caption: <Text size="caption" dimColor wrap="truncate-end">{otherwise}</Text> } as const
  const posts = ` · ${counted(shown.total ?? shown.posts.length, 'post')}`
  if (shown.isClosed) return { borderColor: 'subtle', caption: <Text size="caption" dimColor tabular wrap="truncate-end">{`closed${posts}`}</Text> } as const
  const team = shown.members.filter(m => m.role !== 'coordinator' && m.status !== 'killed').length
  const working = shown.members.filter(m => m.status === 'working').length
  const attention = shown.attention.length
  const calm = working > 0 ? 'success' : 'claude'
  return {
    borderColor: shown.isPaused || attention > 0 ? 'warning' : calm,
    caption: (
      <Text size="caption" dimColor tabular wrap="truncate-end">
        {shown.isPaused && <Text color="warning" weight="medium">paused</Text>}
        {`${shown.isPaused ? ' · ' : ''}${counted(team, 'member')}${posts}`}
        {!shown.isPaused && working > 0 && <Text color="success" weight="medium">{` · ${working} working`}</Text>}
        {attention > 0 && <Text color="warning" weight="medium">{` · ${attentionCount(attention)}`}</Text>}
      </Text>
    ),
  } as const
}

/** Whether the open run waits for the person's `/swarm-approve accept`: a candidate is ready and acceptance is the user's. */
export function waitsForAcceptance(shown: Pick<Swarm, 'isClosed' | 'readyToAccept' | 'policy' | 'milestones' | 'milestoneBoundary'>): boolean {
  return !shown.isClosed && Boolean(shown.readyToAccept) &&
    acceptPolicy({ policy: shown.policy, milestones: shown.milestones, milestone_boundary: shown.milestoneBoundary }) === 'user'
}

export type RichRenderEvent = Extract<AnyRenderEvent, { surface: 'desktop' | 'vscode' | 'mobile' }>

// The host's own render events, one literal surface each: `$.ui.resolve` also takes a plugin's component now, whose
// surface is no literal, and with it in the union `e.surface !== 'terminal'` no longer narrows the table to one with Svg.
export type AnyRenderEvent = ResolveInput

/**
 * The pane's controls share one pill, so every one has the same height and chrome:
 * - an action is the pill (`pillButton`), primary when it is the step to take;
 * - what is shown or not is a switch and a word (`switchButton`), whose word never changes with it;
 * - what opens in place is a chevron and a line (`disclosure`);
 * - a step that cannot be taken now is that pill's empty outline, as tall as the pills beside it (`disabledControl`);
 * - a tab is a pill inside the one bordered bar that holds the tabs, centred (`TAB_BAR`);
 * - a label that does nothing has no pill at all.
 */
// Half a character and a third of a row unit are both about 3px: the border sits just outside the first and last tab,
// and `alignSelf` keeps the box as wide as its tabs instead of the pane.
export const TAB_BAR = { borderStyle: 'round', borderColor: 'subtle', borderDimColor: true, paddingX: 0.5, paddingY: 0.35, alignSelf: 'center', justifyContent: 'center' } as const
// A row that holds steps: `stretch` makes an outlined step as tall as the pills, whose own height is fixed. A label
// in such a row goes through `rowLabel`, or it would sit at the top.
export const STEP_ROW = { flexDirection: 'row', columnGap: 'xs', rowGap: 'xs', alignItems: 'stretch', flexWrap: 'wrap', minWidth: 0 } as const
// A row of switches: no pill to stretch beside, and more room between, since no border sets one off from the next.
export const SWITCH_ROW = { ...STEP_ROW, alignItems: 'center', columnGap: 'sm' } as const
export const DISABLED_PILL = { borderStyle: 'single', borderColor: 'subtle', paddingX: 'md', paddingY: 0, minHeight: 1.25, flexShrink: 0, alignItems: 'center', justifyContent: 'center' } as const

/**
 * Compact pill button for toolbars and card actions. TONE `caution` marks the one that stops something that runs
 * (Pause run, a replay's Pause).
 */
export function pillButton(
  $: EngineInterface,
  e: AnyRenderEvent,
  props: {
    key: string
    label: string
    onPress: () => void | Promise<unknown>
    variant?: 'primary' | 'secondary'
    tone?: 'caution'
  },
) {
  const { Button, Text } = $.ui.resolve(e)
  const onPress = () => {
    noteRenderCause('press')
    return props.onPress()
  }
  return (
    <Button key={props.key} variant={props.variant ?? 'secondary'} label={props.label} onPress={onPress}>
      <Text size="caption" weight="medium" color={props.tone === 'caution' ? 'warning' : undefined}>{props.label}</Text>
    </Button>
  )
}

export function rowLabel($: EngineInterface, e: AnyRenderEvent, label: string) {
  const { Box, Text } = $.ui.resolve(e)
  return <Box key={`label-${label}`} alignItems="center"><Text size="caption" weight="semibold" dimColor>{label}</Text></Box>
}

/**
 * A step that cannot be taken now: an empty outline the size of the pill it is when it can. In the app a bordered box
 * pads itself 12px above and below unless told otherwise, so it has no vertical padding and its row stretches it
 * (`STEP_ROW`; the host has no `alignSelf: 'stretch'`) to the height the pills beside it set, whatever the app's density.
 * `minHeight` is only the floor for a row that holds no pill, under a pill's height at every line height the app has. `single` is a pill's own corner
 * (`round` is rounder).
 * A terminal draws no such outline, so there it is the host's button, dimmed. The key is `off-<key>`, so nothing
 * looking for the step itself finds a button to press.
 */
export function disabledControl($: EngineInterface, e: AnyRenderEvent, key: string, label: string) {
  const { Box, Button, Text } = $.ui.resolve(e)
  const text = <Text key={key} size="caption" weight="medium" dimColor>{label}</Text>
  if (e.surface === 'terminal') {
    return <Button key={`off-${key}`} variant="secondary" dimColor label={label} onPress={() => undefined}>{text}</Button>
  }
  return (
    <Box key={`off-${key}`} {...DISABLED_PILL}>{text}</Box>
  )
}

interface SwitchProps { readonly key: string; readonly label: string; readonly isOn: boolean; readonly onPress: () => void | Promise<unknown> }

/** What a switch says where no image is drawn. */
const switchText = (label: string, isOn: boolean): string => `${isOn ? '●' : '○'} ${label}`

function switchFace($: EngineInterface, e: AnyRenderEvent, label: string, isOn: boolean) {
  const { Box, Text } = $.ui.resolve(e)
  return (
    <Box flexDirection="row" alignItems="center" columnGap="xs">
      {imageSlot($, e, { source: toggleSwitch(isOn), alt: isOn ? 'shown' : 'hidden', ...SWITCH_PX })}
      <Text size="caption" weight="medium" dimColor={!isOn}>{label}</Text>
    </Box>
  )
}

/** Whether something is drawn, as a switch: on is shown. The label says what, and stays as it is, so a press moves nothing. */
export function switchButton($: EngineInterface, e: AnyRenderEvent, { key, label, isOn, onPress }: SwitchProps) {
  if (e.surface === 'terminal') return pillButton($, e, { key, label: switchText(label, isOn), onPress })
  const { Button } = $.ui.resolve(e)
  const press = () => {
    noteRenderCause('press')
    return onPress()
  }
  return <Button key={key} plain label={`${label}: ${isOn ? 'shown' : 'hidden'}`} onPress={press}>{switchFace($, e, label, isOn)}</Button>
}

/** A switch with nothing to show, which is no control. */
export function disabledSwitch($: EngineInterface, e: AnyRenderEvent, key: string, label: string) {
  if (e.surface === 'terminal') return disabledControl($, e, key, switchText(label, false))
  const { Box } = $.ui.resolve(e)
  return <Box key={`off-${key}`}>{switchFace($, e, label, false)}</Box>
}

interface DisclosureProps { readonly key: string; readonly label: string; readonly isOpen: boolean; readonly onPress: () => void }

/** A line that opens what is under it. */
export function disclosure($: EngineInterface, e: AnyRenderEvent, { key, label, isOpen, onPress }: DisclosureProps) {
  const { Box, Button, Text } = $.ui.resolve(e)
  const press = () => {
    noteRenderCause('press')
    onPress()
  }
  // The label is what a surface without images draws and what a screen reader says, so it tells whether it is open.
  return (
    <Box key={`${key}-row`} flexDirection="row">
      <Button key={key} plain label={`${label}: ${isOpen ? 'open' : 'closed'}`} onPress={press}>
        <Box flexDirection="row" alignItems="center" columnGap="xs">
          {imageSlot($, e, { source: chevron(isOpen), alt: isOpen ? 'open' : 'closed', width: 12, height: 12 }) ?? <Text dimColor>{isOpen ? '▾' : '▸'}</Text>}
          <Text size="caption" weight="medium" dimColor>{label}</Text>
        </Box>
      </Button>
    </Box>
  )
}

export function GraphMembersStrip(
  $: EngineInterface,
  e: AnyRenderEvent,
  props: {
    members: Swarm['members']
    hueOf: (name: string) => (typeof HUES)[number] | 'subtle'
    onFeed: (name: string) => Promise<void>
  },
) {
  const { Box, Text, Button } = $.ui.resolve(e)
  const StripSvg = e.surface !== 'terminal' ? $.ui.resolve(e).Svg : undefined
  const { members, hueOf, onFeed } = props
  if (members.length === 0) return null
  return (
    <Box key="graph-members" flexDirection="row" columnGap="sm" rowGap="xs" flexWrap="wrap" alignItems="center" minWidth={0}>
      <Text size="caption" weight="semibold" dimColor>Feed of</Text>
      {members.map(member => {
        const hue = hueOf(member.name)
        const isCoord = member.role === 'coordinator'
        return (
          <Box key={`graph-feed-wrap-${member.name}`} flexDirection="row" alignItems="center" columnGap="xs">
            {StripSvg ? (
              imageSlot($, e, { source: memberHex(memberAccents[hue], isCoord), alt: member.name, width: 12, height: 12 })
            ) : (
              <Text color={hue}>{isCoord ? '⬢' : '⬡'}</Text>
            )}
            <Button key={`graph-feed-${member.name}`} plain label={`@${member.name}`} onPress={() => onFeed(member.name)}>
              <Text size="caption" weight="medium" color={nameInk(e.surface, hue)}>@{member.name}</Text>
            </Button>
          </Box>
        )
      })}
    </Box>
  )
}

export function GraphPostCard(
  $: EngineInterface,
  e: RichRenderEvent,
  props: {
    post: Post
    postKind: ReturnType<typeof verdictOf>
    time: string
    detailsOpen: boolean
    strippedGraphBody: string
    graphPostBody: string
    hue: (typeof HUES)[number] | 'subtle'
    isCoordinator?: boolean
    onOpenAgent: () => Promise<void>
    onToggleDetails: () => Promise<void>
  },
) {
  const { Box, Text, Button, Markdown } = $.ui.resolve(e)
  const { post, postKind, time, detailsOpen, strippedGraphBody, graphPostBody, hue, isCoordinator, onOpenAgent, onToggleDetails } = props
  return (
    <Box
      key="graph-post"
      flexDirection="column"
      gap="xs"
      borderStyle="round"
      borderColor={postKind?.color ?? 'subtle'}
      borderDimColor
      hover={{ borderDimColor: false }}
      paddingX="sm"
      paddingY="xs"
      minWidth={0}
    >
      <Box flexDirection="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" columnGap="sm" minWidth={0}>
        <Box flexDirection="row" alignItems="center" columnGap="xs" flexWrap="wrap" minWidth={0}>
          {imageSlot($, e, { source: memberHex(memberAccents[hue], isCoordinator), alt: post.agent, width: 12, height: 12 })}
          <Button
            key="graph-post-agent"
            plain
            label={`@${post.agent}`}
            onPress={onOpenAgent}
          >
            <Text weight="semibold" color={nameInk(e.surface, hue)}>@{post.agent}</Text>
          </Button>
          <Text size="caption" dimColor>{post.to.length ? `→ ${(detailsOpen ? post.to : post.to.slice(0, 2)).map(name => `@${name}`).join(' ')}` : '· no mentions'}</Text>
          {post.to.length > 2 && !(detailsOpen && strippedGraphBody.length > CLIP) && (
            pillButton($, e, { key: 'graph-post-recipients', label: detailsOpen ? 'Show fewer' : `+${post.to.length - 2} more`, onPress: onToggleDetails })
          )}
          {postKind !== undefined && (
            <Box flexDirection="row" alignItems="center" columnGap="xs">
              {imageSlot($, e, { source: semanticIcon(verdictIconOf(postKind.label)), alt: postKind.label, width: 12, height: 12 })}
              <Text size="caption" weight="semibold" color={postKind.color}>{postKind.covered?.length ? `${postKind.label} · ${postKind.covered.map(name => `@${name}`).join(' ')}` : postKind.label}</Text>
            </Box>
          )}
        </Box>
        <Text size="caption" dimColor tabular>{`#${post.seq}${time ? ` · ${time}` : ''}`}</Text>
      </Box>
      {detailsOpen && postKind?.covered && (
        <Text size="caption" color="warning">{`Partial pass of ${postKind.covered.map(name => `@${name}`).join(', ') || 'some workers'}: their pieces only, not the run's pass.`}</Text>
      )}
      {graphPostBody !== '' && (
        <Box flexShrink={1} minWidth={0}>
          <Markdown text={formatMarkdown(graphPostBody)} />
        </Box>
      )}
      {strippedGraphBody.length > CLIP && (
        <Box flexDirection="row" alignItems="center">
          {pillButton($, e, { key: 'graph-post-details', label: detailsOpen ? '▴ Show less' : '▾ Show more', onPress: onToggleDetails })}
        </Box>
      )}
    </Box>
  )
}

// One open, whether or not the pane is up: the host gives an open id its title and the focus again, never a second
// pane. It used to close the pane first and reopen it. Seen 2026-11-25 with that in place: a desktop tab named
// "Plugin" whose close mark did nothing while the pane's own Close button worked. The reopen is the suspect, not proven.
export function openBoard($: EngineInterface) {
  return $.ui.open({ id: PANE, title: TITLE, focus: true })
}

// The band's button that opens the pane.
function shortcutButton($: EngineInterface, e: AnyRenderEvent, badge: ShortcutBadge, showBadge: boolean) {
  const { Text, Button } = $.ui.resolve(e)
  const variant = badge.isPrimary ? 'primary' : 'secondary'
  const onPress = () => void openBoard($).catch(() => undefined)
  if (!showBadge) return <Button key={SHORTCUT} variant={variant} label="Swarm Board" onPress={onPress} />
  return (
    <Button key={SHORTCUT} variant={variant} label={`Swarm Board · ${badge.text}`} onPress={onPress}>
      Swarm Board
      <Text size="caption" weight="medium" color={badge.isPrimary ? undefined : badge.color} tabular>{` · ${badge.text}`}</Text>
    </Button>
  )
}

export function shortcut($: EngineInterface, e: AnyRenderEvent, isFrosted: boolean, singleCaption = false, shown?: Swarm, emblemOffset = 0, besidePeer = false, line = '') {
  const { Box, Text } = $.ui.resolve(e)
  const caption = line && <Box key="swarm-band-line" flexShrink={1} minWidth={0}><Text size="caption" dimColor tabular wrap="truncate-end">{line}</Text></Box>
  const badge = shortcutBadge(shown)
  const button = shortcutButton($, e, badge, badge.text !== '' && !singleCaption)
  if (e.surface === 'terminal') return button
  const state = shown ? emblemStateOf(shown) : 'idle'
  if (e.surface !== 'desktop') {
    return (
      <Box flexDirection="row" alignItems="center" flexShrink={line ? 1 : 0} minWidth={0} columnGap="xs">
        {imageSlot($, e, { source: swarmEmblem(state, emblemOffset), alt: 'Swarm', width: 16, height: 16 })}
        {button}
        {caption}
      </Box>
    )
  }
  // Cover the composer's tinted inset with the same theme surface as the crab.
  // Keep the honeycomb emblem beside the native Button (not trapped inside a separate outer border)
  // so the entire button pill highlights uniformly from edge to edge on mouse hover.
  // When placed beside Crab Buddy, keep flexShrink={0} and positive right clearance so Crab Buddy's
  // negative left inset margin overlaps only the matching background padding and never clips the button.
  return (
    <Box
      flexDirection="row"
      alignItems="center"
      flexShrink={line ? 1 : 0}
      minWidth={0}
      columnGap="xs"
      // Over a backdrop the card is glass (a BackdropKit theme): a solid ground would stand on it as a coloured block.
      backgroundColor={isFrosted ? undefined : 'userMessageBackground'}
      marginLeft={-2}
      paddingLeft={2}
      marginRight={besidePeer ? 0 : -2}
      paddingRight={2}
      marginTop={-2}
      paddingTop={singleCaption ? 3 : 2}
      marginBottom={-1.16}
      paddingBottom={singleCaption ? 0.16 : 1.16}
    >
      {imageSlot($, e, { source: swarmEmblem(state, emblemOffset), alt: 'Swarm', width: 16, height: 16 })}
      {button}
      {caption}
    </Box>
  )
}

export function GraphCanvas(
  $: EngineInterface,
  e: RichRenderEvent,
  props: {
    source: string | undefined
    isLegible: boolean
    post: Post
    columns: number
    drawnMembers: Swarm['members']
    hiddenRoutes: number
    legendHeight?: number
    fallbackRoutes: ReturnType<typeof shortcut>
  },
) {
  const { Box, Text } = $.ui.resolve(e)
  const { source, isLegible, post, columns, drawnMembers, hiddenRoutes, legendHeight, fallbackRoutes } = props
  if (source === undefined) {
    return (
      <Box key="route-list" flexDirection="column" gap="xs" minWidth={0}>
        <Text dimColor>{isLegible ? 'Too many routes to draw at once, so they are listed.' : 'The pane is too narrow to draw this graph legibly, so its routes are listed.'}</Text>
        {fallbackRoutes}
      </Box>
    )
  }
  const named = post.to.map(name => `@${name}`).join(', ')
  const audience = named ? ` to ${named}` : ' · no mentions'
  return (
    <Box flexDirection="column" gap="sm" alignItems="center" minWidth={0}>
      {imageSlot($, e, {
        key: 'message-routes',
        source,
        width: graphWidth(columns, drawnMembers, legendHeight),
        height: graphHeight(columns, drawnMembers, legendHeight),
        alt: `Post ${post.seq} · @${post.agent}${audience}. A mention graph of ${counted(drawnMembers.length, 'member')}: List the routes below for each one in words.`,
        isInteractive: true,
      })}
      {hiddenRoutes > 0 && (
        <Text size="caption" dimColor>{`${counted(hiddenRoutes, 'quieter route')} not drawn: one drawing holds only so many.`}</Text>
      )}
    </Box>
  )
}

export function GraphRouteList(
  $: EngineInterface,
  e: RichRenderEvent,
  props: {
    listed: boolean
    onToggle: () => void
    content: ReturnType<typeof shortcut>
  },
) {
  const { Box } = $.ui.resolve(e)
  const { listed, onToggle, content } = props
  return (
    <Box flexDirection="column" gap="sm" minWidth={0}>
      {/* The host reads a drawing's alt and nothing inside it: the routes in words are one press away, in reach of the keyboard. */}
      <Box flexDirection="row" alignItems="center">
        {pillButton($, e, { key: 'graph-routes', label: listed ? 'Hide the route list' : 'List the routes', onPress: onToggle })}
      </Box>
      {listed && <Box key="graph-route-list" flexDirection="column" minWidth={0}>{content}</Box>}
    </Box>
  )
}

interface BroadcastProps { readonly hasBroadcast: boolean; readonly isExpanded: boolean; readonly onToggleExpand: () => Promise<boolean> }

/** Whether a post to @all is drawn as a route to each member it reached; no control where no post went to @all. */
export function broadcastSwitch($: EngineInterface, e: AnyRenderEvent, { hasBroadcast, isExpanded, onToggleExpand }: BroadcastProps) {
  return hasBroadcast
    ? switchButton($, e, { key: 'expand-all', label: '@all routes', isOn: isExpanded, onPress: onToggleExpand })
    : disabledSwitch($, e, 'expand-all', '@all routes')
}

export function GraphControls(
  $: EngineInterface,
  e: RichRenderEvent,
  props: {
    shown: Swarm
    isLiveVisible: boolean
    live: boolean
    browsed: boolean
    index: number
    last: number
    playing: boolean
    isExpanded: boolean
    hasBroadcast: boolean
    liveOffset: number
    timelineRatio: number
    timelineBarWidth: number
    timelineOffset: number
    inactiveControl: ReturnType<typeof shortcut>
    retiredControl: ReturnType<typeof shortcut>
    onSeek: (seq: number) => Promise<void>
    onPlay: () => Promise<void>
    onToggleExpand: () => Promise<boolean>
  },
) {
  const { Box, Text } = $.ui.resolve(e)
  const { shown, isLiveVisible, live, browsed: isBrowsed, index, last, playing, isExpanded, hasBroadcast, liveOffset, timelineRatio, timelineBarWidth, timelineOffset, inactiveControl, retiredControl, onSeek, onPlay, onToggleExpand } = props
  // A step that leads nowhere is text, not a control that does nothing; active steps share one uniform pill size with Play.
  const step = (key: string, label: string, seq: number | undefined) => seq === undefined
    ? disabledControl($, e, key, label)
    : pillButton($, e, { key, label, onPress: () => onSeek(seq) })
  return (
    <Box
      key="graph-controls"
      flexDirection="column"
      gap="xs"
      borderStyle="round"
      borderColor="subtle"
      borderDimColor
      hover={{ borderDimColor: false }}
      paddingX="sm"
      paddingY="xs"
      minWidth={0}
    >
      <Box flexDirection="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" columnGap="sm" rowGap="xs" minWidth={0}>
        {isLiveVisible ? (
          <Box flexDirection="row" alignItems="center" gap="xs">
            {imageSlot($, e, { key: 'live-indicator', source: liveIndicator(liveOffset), alt: 'Live activity', width: 16, height: 16 })}
            <Text size="caption" weight="semibold" color="success">Live</Text>
          </Box>
        ) : (
          <Box flexDirection="row" alignItems="center" gap="xs">
            <Text size="caption" dimColor={!shown.isPaused || shown.isClosed || !live} color={live && shown.isPaused && !shown.isClosed ? 'warning' : undefined} weight={live && shown.isPaused && !shown.isClosed ? 'semibold' : 'medium'} tabular>
              {live ? (shown.isPaused && !shown.isClosed ? 'Paused' : 'Latest post') : `Post ${index + 1} of ${shown.posts.length}`}
            </Text>
            {!live && pillButton($, e, {
              key: 'replay-live',
              label: shown.isClosed || isBrowsed ? 'Latest' : 'Go live',
              onPress: () => onSeek(0),
            })}
          </Box>
        )}
        <Box {...SWITCH_ROW}>
          {rowLabel($, e, 'Show')}
          {broadcastSwitch($, e, { hasBroadcast, isExpanded, onToggleExpand })}
          {inactiveControl}
          {retiredControl}
        </Box>
      </Box>
      <Box {...STEP_ROW}>
        {rowLabel($, e, 'Replay')}
        {step('replay-first', 'First', index > 0 ? shown.posts[0]!.seq : undefined)}
        {step('replay-back', '‹ Prev', index > 0 ? shown.posts[index - 1]!.seq : undefined)}
        {last > 0
          ? pillButton($, e, { key: 'replay-play', label: playing ? 'Pause' : 'Play', tone: playing ? 'caution' : undefined, onPress: onPlay })
          : disabledControl($, e, 'replay-play', 'Play')}
        {step('replay-next', 'Next ›', index < last ? shown.posts[index + 1]!.seq : undefined)}
        {step('replay-last', 'Last', index < last ? shown.posts[last]!.seq : undefined)}
      </Box>
      {shown.posts.length > 1 && imageSlot($, e, {
        source: progressBar(timelineRatio, isLiveVisible ? 'success' : 'accent', playing, timelineOffset, timelineBarWidth),
        alt: `Timeline position ${index + 1} of ${shown.posts.length}`,
        width: timelineBarWidth,
        height: 6,
      })}
    </Box>
  )
}

function milestoneRow(m: Milestone, tokensUsed?: number): string {
  if (m.stage === 'accepted') return `✓ ${m.name} landed ${(m.landed ?? '').slice(0, SHORT_COMMIT)}`
  if (m.stage !== 'started') return `· ${m.name} planned`
  const used = Math.max(0, (tokensUsed ?? 0) - (m.spent_at_start ?? 0))
  const of = m.budget ? ` of ${m.budget.toLocaleString()}` : ''
  return `▶ ${m.name} used ${used.toLocaleString()}${of}`
}

/** Pure milestone summary/list for the pane header and members tab; holds no atom. */
export function MilestoneLine($: EngineInterface, e: ResolveInput, { milestones, boundary, tokensUsed, compacting, mode }: {
  milestones?: readonly Milestone[]
  boundary?: MilestoneBoundary | null
  tokensUsed?: number
  compacting?: boolean
  mode: 'header' | 'list'
}) {
  if (!milestones || milestones.length === 0) return null
  const { Box, Text } = $.ui.resolve(e)
  if (mode === 'header') {
    if (boundary) {
      return (
        <Text size="caption" color="warning" wrap="truncate-end">
          {`milestone ${boundary.accepted} accepted · ${compacting ? 'compacting' : 'next milestone not started'}`}
        </Text>
      )
    }
    const idx = milestones.findIndex(m => m.stage === 'started')
    const cur = idx >= 0 ? milestones[idx]! : milestones.at(-1)!
    const num = idx >= 0 ? idx + 1 : milestones.length
    return <Text size="caption" dimColor wrap="truncate-end">{`milestone ${cur.name} (${num}/${milestones.length})`}</Text>
  }
  return (
    <Box flexDirection="column">
      {milestones.map(m => {
        const row = milestoneRow(m, tokensUsed)
        return (
          <Text key={`ms-${m.name}`} size="caption" color={m.overrun ? 'warning' : undefined} dimColor={m.stage === 'planned'} wrap="truncate-end">
            {`${row}${m.overrun ? ' (over budget)' : ''}`}
          </Text>
        )
      })}
    </Box>
  )
}
