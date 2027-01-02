import { expect, mock, test, type Engine } from 'claude-code/testing'
import { wakeMessage } from './command'
import { semanticIcon } from './palette'
import { INVALIDATE_SITES, RENDER_CAUSES, isFlip, type RenderCause, type RenderTally } from './render-log'
import { CHECK_PLAN, isPlanFile, BOARD, EVERY_WAKE, OWNED, PANE, ROSTER, agent, drives, idleHost, served, swarmOf, projectHost, demoPane, ends, gate, killCommand, nearBudget, owning, posts, settle, swarmCommand, toolCall, type On, type ToolInput } from './register.fixtures'

test('with no swarm the pane says how to start one', async $ => {
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })

  expect(await ui.find({ type: 'Text', text: /No swarm in this project/ })).toBeDefined()
  await ui.unmount()
})

// The tally a `render` event carries, read from the line the pane wrote: a draw count and the causes it names.
const isTally = (value: unknown): value is RenderTally =>
  typeof value === 'object' && value !== null && 'renders' in value && typeof value.renders === 'number' &&
  'causes' in value && typeof value.causes === 'object' && value.causes !== null

test('the pane counts what it drew into the run events a second at a time, with what caused each draw', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // A run this conversation drives is the one the pane draws, and the one its counts go to.
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  // A poll of a run that changed draws, and a press draws: both are what the line is for.
  await clock.advance(2400)
  // The app draws when a poll asks; no host here answers `ui.invalidate`, so the draw is asked for by hand.
  await ui.redraw(PANE.props)
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'hide-inactive' })
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  const counted = seen.commands.filter(command => command.startsWith('event render'))
  expect(counted.length).toBeGreaterThan(0)
  const tallies: RenderTally[] = []
  for (const line of counted) {
    const tally: unknown = JSON.parse(line.replace(/^event render /, ''))
    if (!isTally(tally)) throw new Error(`a render event carries no tally: ${line}`)
    tallies.push(tally)
  }
  // The causes the draws carry, summed over the seconds they were counted in: a poll that found a changed run, and the
  // pill press, are each what the line says caused a draw.
  const countOf = (cause: RenderCause) => tallies.reduce((sum, tally) => sum + (tally.causes[cause] ?? 0), 0)
  expect(countOf('poll')).toBeGreaterThan(0)
  expect(countOf('press')).toBeGreaterThan(0)
  // Every draw is attributed to a cause the tally's own vocabulary holds, so a draw read as an unexplained one fails here.
  for (const tally of tallies) expect(RENDER_CAUSES.reduce((sum, cause) => sum + (tally.causes[cause] ?? 0), 0)).toBe(tally.renders)
  await ui.unmount()
})

test('a poll that found nothing the pane draws draws it once, and not again', async ($, on) => {
  // Another agent of the session, no member of the run: its status moves the roster's key without moving a card.
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  let status = 'running'
  on('agent.list', () => ({ value: [{ id: 'z9', description: '@helper', type: 'general-purpose', status }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const tallies = () => seen.commands.filter(command => command.startsWith('event render'))
    .map(command => JSON.parse(command.replace(/^event render /, '')) as { renders: number; causes: Record<string, number> })
  // The pane is up and drawn: the next window holds one poll, which reads the same board and the same members.
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  const before = tallies().length
  status = 'completed'
  await clock.advance(2000)
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  const drawn = tallies().slice(before).at(-1)
  // The poll draws nothing, so the window's only draw is the redraw that closes it. Two is this pane drawn again for a
  // snapshot equal to the one it holds, and every draw makes the images on it anew: the board jumps under the pointer.
  expect(drawn?.renders).toBe(1)
  await ui.unmount()
})

test('a poll redraws the card of a member whose work moved while the run\'s own mood stood still', async ($, on) => {
  served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on, agent('a1', 'parser'), agent('a2', 'verifier', 'running', 'verifier'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  // Both members read: the cards say so, and the run's mood is reading code too.
  await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'a1' })
  await toolCall($, { tool: 'Read', file_path: '/project/b.ts', agentId: 'a2' })
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /^reading code$/ })).toBeDefined()
  // The parser edits while the verifier reads: the run's mood is the reading one it already had, so a poll comparing
  // nothing else would keep the parser's card on its old line.
  await toolCall($, { tool: 'Edit', file_path: '/project/a.ts', old_string: 'a', new_string: 'b', agentId: 'a1' })
  await toolCall($, { tool: 'Read', file_path: '/project/b.ts', agentId: 'a2' })
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /^editing$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^reading code$/ })).toBeDefined()
  await ui.unmount()
})

test('a card with nothing else to say names its state: what a working member is doing, and where a retired one ended', async ($, on) => {
  const members = {
    coordinator: { role: 'coordinator', last_read_seq: 0 },
    parser: { role: 'worker', id: 'a1', last_read_seq: 0 },
    old: { killed: '1', why: 'milestone m1 accepted', retired_at: 3, last_read_seq: 0 },
  }
  served(on, { board: () => BOARD, roster: () => JSON.stringify({ title: 'Demo', members }) })
  idleHost(on, agent('a1', 'parser'))
  const clock = mock.clock(on)
  await drives($)
  await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'a1' })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  // The worker's last call was a read; the retired member keeps the post count and the reason the roster recorded.
  expect(await ui.find({ type: 'Text', text: /^reading code$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^retired after #3 \(milestone m1 accepted\)$/ })).toBeDefined()
  await ui.unmount()
})

test('the pane draws the board, the members and the graph', async ($, on) => {
  // Nothing sits beneath the plugin: each hook here stands for the engine.
  projectHost(on)
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('fs.exists', () => ({ value: true }))
  let board = BOARD
  let roster = ROSTER
  const viewed: (string | undefined)[] = []
  on('ui.view', (_, view) => { viewed.push(view.agentId); return { value: {} } })
  on('fs.read', (_, e) => ({
    value: e.path.endsWith('/current')
      ? 'demo\n'
      : e.path === '/project/.swarm/demo/board.jsonl'
        ? board
        : roster,
  }))
  let parserStatus: 'running' | 'idle' = 'running'
  on('agent.list', () => ({
    value: [
      { id: 'a1', description: '@parser', type: 'swarm:worker', status: parserStatus },
      agent('a2', 'verifier', 'completed', 'verifier'),
    ] as never,
  }))
  const clock = mock.clock(on)
  const findSvg = async (ui: Pick<Awaited<ReturnType<typeof $.ui.mount>>, 'findAll'>, alt: RegExp) =>
    (await ui.findAll({ type: 'Svg' })).find(element => alt.test(String(element.props.alt)))

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000) // one poll

  for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })

    expect((await ui.find({ type: 'Text', text: /Demo swarm/ }))?.text).toBe('Demo swarm')
    expect((await ui.find({ key: 'run-line' }))?.text).toBe('1 working · <1m')
    await ui.press({ key: 'run-details' })
    expect(await ui.find({ type: 'Text', text: /^1 working · 1 waiting · 1 not started · 1 retired · 3 posts$/ })).toBeDefined()
    await ui.press({ key: 'run-details' })
    // the half-written fourth line is left for the next poll
    expect(await ui.find({ type: 'Markdown', text: /line 4 fails/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /BRIEF/ })).toBeDefined()
    await ui.press({ key: 'collapse-history' })
    expect(await ui.find({ type: 'Markdown', text: /line 4 fails/ })).toBeDefined()
    expect(await ui.find({ type: 'Markdown', text: /Owns: date.ts/ })).toBeUndefined()
    await ui.press({ key: 'collapse-history' })
    expect(await ui.find({ type: 'Markdown', text: /Owns: date.ts/ })).toBeDefined()

    // the filter narrows the feed by sender, recipient, kind or text, and clears again
    await ui.input({ key: 'board-search', text: 'from:verifier line' })
    expect(await ui.find({ type: 'Markdown', text: /line 4 fails/ })).toBeDefined()
    expect(await ui.find({ type: 'Markdown', text: /Owns: date.ts/ })).toBeUndefined()
    await ui.input({ key: 'board-search', text: 'no such thing' })
    expect(await ui.find({ type: 'Text', text: /No posts match/ })).toBeDefined()
    await ui.press({ key: 'board-search-clear' })
    expect(await ui.find({ type: 'Markdown', text: /Owns: date.ts/ })).toBeDefined()
    // a sender's name opens that agent's own conversation
    viewed.length = 0
    await ui.press({ key: 'agent-3' })
    // the coordinator of a run this conversation does not drive is not this conversation: its posts are shown
    await ui.press({ key: 'agent-1' })
    expect(viewed).toEqual(['a2'])
    await ui.press({ key: 'board-search-clear' })

    await ui.press({ key: 'tab-members' })
    expect(await ui.find({ type: 'Text', text: /working · 1 post$/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /1 unread/ })).toBeDefined()
    // A live run's coordinator card carries a status of its own, as every member's does.
    expect(await ui.find({ type: 'Text', text: /^owns the run · \d+ members?$/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /^(?:nothing needs attention|run paused|\d+ items? to look at|landed · open for follow-ups|waiting for (?:you: \/swarm-approve accept|the user to accept))$/ })).toBeDefined()
    // Who it is and how it is doing share the art row. Details and actions start below that row.
    const cards = (await ui.findAll({ type: 'Box' })).filter(box => box.props.borderStyle === 'round' && box.key !== 'tab-bar' && !String(box.key ?? '').startsWith('off-'))
    expect(cards.length).toBeGreaterThan(2)
    for (const card of cards) {
      type Row = { type: string; key?: string; props: Record<string, unknown>; text?: string; children?: Row[] }
      const [first, second] = card.children as Row[]
      expect(String(card.text).startsWith(`@${card.key}`)).toBe(true)
      if (surface === 'terminal') {
        expect(first?.type).toBe('Text')
        expect(second?.props.flexDirection).toBe('row')
      } else {
        expect(first?.props).toMatchObject({ flexDirection: 'row', alignItems: 'center' })
        expect(card.props.borderColor).toMatch(/^#[\da-f]{6}$/i)
        expect(card.props.borderDimColor).toBe(true)
        const [identity, art] = first?.children ?? []
        expect(identity?.props).toMatchObject({ flexDirection: 'column', flexShrink: 1, minWidth: 0 })
        expect(identity?.children?.[0]?.type).toBe('Text')
        expect(identity?.children?.at(-1)?.props.flexDirection).toBe('row')
        expect(art?.props).toMatchObject({ flexShrink: 0 })
        if (surface === 'desktop') expect(art?.props).toMatchObject({ paddingRight: 'xs' })
        expect(art?.children?.[0]?.type).toBe('Svg')
        expect(art?.children?.[0]?.props).toMatchObject({ alt: `Bee for ${card.key}`, width: 48, height: 32 })
        const beeSource = art?.children?.[0]?.props.source
        expect(typeof beeSource).toBe('string')
        expect(beeSource as string).toContain(`class="bee-body" fill="${card.props.borderColor}"`)
        expect((beeSource as string).includes('<g class="bee-crown">')).toBe(card.key === 'coordinator')
      }
    }
    if (surface === 'desktop') {
      // Desktop discards SVG elements whose alt text is blank after trimming.
      expect((await ui.findAll({ type: 'Svg' })).map(svg => String(svg.props.alt ?? '').trim())).not.toContain('')
      const parserBee = async () => (await ui.find({ key: 'bee-parser' }))?.children?.[0] as { props: Record<string, unknown> } | undefined
      const wideBee = await parserBee()
      expect(String(wideBee?.props.source)).toMatch(/@keyframes w-/)
      await clock.advance(180)
      for (const bodyColumns of [42, 27, 20]) {
        await ui.redraw({ ...PANE.props, bodyColumns })
        const bees = (await ui.findAll({ type: 'Svg' })).filter(svg => String(svg.props.alt).startsWith('Bee for '))
        expect(bees).toHaveLength(cards.length)
        expect(bees.every(bee => bee.props.width === 48 && bee.props.height === 32)).toBe(true)
        expect((await parserBee())?.props.source).toBe(wideBee?.props.source)
        expect(await ui.find({ key: 'feed-parser' })).toBeDefined()
      }
      await ui.redraw(PANE.props)
    }
    // a retired member has its own control: it hides what the inactive control leaves in view
    expect(await ui.find({ type: 'Text', text: /Retired · 1/ })).toBeDefined()
    await ui.press({ key: 'hide-retired' })
    expect(await ui.find({ type: 'Text', text: /Retired · 1/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /Standing by/ })).toBeDefined()
    expect((await ui.find({ key: 'hide-retired' }))?.props.label).toBe(surface === 'terminal' ? '○ Retired 1' : 'Retired 1: hidden')
    await ui.press({ key: 'hide-retired' })
    expect((await ui.find({ key: 'hide-retired' }))?.props.label).toBe(surface === 'terminal' ? '● Retired 1' : 'Retired 1: shown')
    expect(await ui.find({ type: 'Text', text: /Retired · 1/ })).toBeDefined()

    await ui.press({ key: 'tab-graph' })
    if (surface === 'terminal') {
      // one edge each way, and the email is no mention
      expect(await ui.find({ type: 'Text', text: /1 {2}@verifier → @parser/ })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /@b/ })).toBeUndefined()
      await ui.press({ key: 'hide-inactive' })
      expect(await ui.find({ type: 'Text', text: /@verifier/ })).toBeUndefined()
      await ui.press({ key: 'hide-inactive' })
    } else {
      // a diagram, following the newest post; stepping back replays an earlier one
      const svg = await findSvg(ui, /^Post /)
      expect(Number(svg?.props.width)).toBeGreaterThan(500)
      expect(Number(svg?.props.height)).toBeGreaterThan(250)
      expect(String(svg?.props.source)).toContain('repeatCount="indefinite"')
      expect(String(svg?.props.source)).toContain('dur="2.6s"')
      expect(String(svg?.props.source)).not.toContain('pattern')
      expect(String(svg?.props.source)).not.toContain('class="surface"')
      expect(String(svg?.props.source)).toContain('parser · working')
      expect(await ui.find({ type: 'Markdown', text: /Details for the next pass/ })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /^Live$/ })).toBeDefined()
      const badge = await findSvg(ui, /^Live activity$/)
      expect(String(badge?.props.source)).toContain('@keyframes breath')
      expect(String(badge?.props.source)).toContain('animation:breath 2.4s')
      expect(String(badge?.props.source)).toContain('prefers-reduced-motion')
      expect(await ui.find({ type: 'Button', text: 'Go live' })).toBeUndefined()
      // the retired member is drawn until its own control hides it
      await ui.press({ key: 'hide-retired' })
      const focusedGraph = String((await findSvg(ui, /^Post 3 · @verifier to @parser\./))?.props.source)
      expect(focusedGraph).toContain('verifier · waiting')
      expect(focusedGraph).not.toContain('old · retired')
      expect((await ui.find({ key: 'hide-retired' }))?.props.label).toBe('Retired 1: hidden')
      await ui.press({ key: 'hide-retired' })
      await ui.press({ key: 'replay-back' })
      expect(await findSvg(ui, /^Live activity$/)).toBeUndefined()
      expect(await ui.find({ type: 'Button', text: 'Go live' })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /Post 2 of 3/ })).toBeDefined()
      expect(await ui.find({ type: 'Markdown', text: /date\.ts is ready/ })).toBeDefined()
      const replaySource = String((await findSvg(ui, /^Post /))?.props.source)
      expect(replaySource).not.toContain('later')
      expect(replaySource).not.toContain('parser · working')
      expect(replaySource).not.toContain('animateMotion')

      await ui.press({ key: 'replay-play' })
      const animated = String((await findSvg(ui, /^Post /))?.props.source)
      expect(animated).toContain('animateMotion')
      expect(animated).toContain('prefers-reduced-motion')
      expect(animated).toContain('reduced-route')
      expect(animated).toContain('packet-halo')
      expect(animated).not.toContain('indefinite')
      await clock.advance(2600)
      expect(await ui.find({ type: 'Text', text: /Post 3 of 3/ })).toBeDefined()
      expect(String((await findSvg(ui, /^Post /))?.props.source)).toContain('repeatCount="indefinite"')

      await ui.press({ key: 'replay-play' })
      expect(await ui.find({ type: 'Text', text: /Post 1 of 3/ })).toBeDefined()
      await ui.press({ key: 'tab-members' })
      await clock.advance(2000)
      await ui.press({ key: 'tab-graph' })
      expect(await ui.find({ type: 'Text', text: /Post 1 of 3/ })).toBeDefined()
      await ui.press({ key: 'replay-live' })
      expect(await ui.find({ type: 'Text', text: /^Live$/ })).toBeDefined()
    }

    await ui.press({ key: 'tab-board' })
    await ui.unmount()
  }
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const beforeSwitch = String((await findSvg(ui, /Swarm hive/))?.props.source)
  await clock.advance(317)
  await ui.press({ key: 'tab-graph' })
  const afterSwitch = String((await findSvg(ui, /Swarm hive/))?.props.source)
  expect(afterSwitch).not.toBe(beforeSwitch)
  expect(afterSwitch).toMatch(/-[1-9][0-9]*ms/)
  const routeBefore = String((await findSvg(ui, /^Post /))?.props.source)
  const badgeBefore = (await findSvg(ui, /^Live activity$/))?.props.source
  await ui.press({ key: 'tab-board' })
  await clock.advance(431)
  await ui.press({ key: 'tab-graph' })
  const routeAfter = String((await findSvg(ui, /^Post /))?.props.source)
  expect(routeAfter).not.toBe(routeBefore)
  expect(routeAfter).toMatch(/animateMotion begin="-[1-9][0-9]*ms"/)
  expect((await findSvg(ui, /^Live activity$/))?.props.source).not.toBe(badgeBefore)
  board = BOARD.slice(0, BOARD.lastIndexOf('\n') + 1) + JSON.stringify({
    seq: 4, agent: 'parser', to: ['later'], text: '@verifier quoted in a follow-up', ask: false,
    time: '2026-11-16T14:03:23+0100',
  }) + '\n' + JSON.stringify({
    seq: 5, agent: 'later', to: ['verifier'], text: 'Checked the patch.', ask: false,
    time: '2026-11-16T14:03:23+0100',
  }) + '\n'
  await clock.advance(2000 - clock.now() % 2000)
  expect(String((await findSvg(ui, /^Post /))?.props.source)).toContain('animateMotion')
  expect(await findSvg(ui, /^Post /).then(svg => svg?.props.alt)).toMatch(/^Post 4 · @parser to @later\. A mention graph of /)
  await clock.advance(1200)
  expect(await findSvg(ui, /^Post /).then(svg => svg?.props.alt)).toMatch(/^Post 5 · @later to @verifier\. A mention graph of /)
  expect(String((await findSvg(ui, /^Post /))?.props.source)).toContain('animateMotion')
  await clock.advance(370)
  // A control that hides members redraws the graph and keeps the animation clock where it was.
  await ui.press({ key: 'hide-retired' })
  expect(String((await findSvg(ui, /^Post /))?.props.source)).toContain('animateMotion begin="-370ms"')
  await ui.press({ key: 'hide-retired' })
  await clock.advance(830)
  // Post 5 is already in unified play-loop mode (Bug 2): no play -> repeat iframe reload happens at 1200ms
  const repeating = String((await findSvg(ui, /^Post /))?.props.source)
  expect(repeating).toContain('repeatCount="indefinite"')
  expect(repeating).toContain('animateMotion begin="-370ms"')
  await ui.press({ key: 'tab-board' })
  await ui.press({ key: 'graph-post-4' })
  expect(await findSvg(ui, /^Post /).then(svg => svg?.props.alt)).toMatch(/^Post 4 · @parser to @later\. A mention graph of /)
  parserStatus = 'idle'
  await clock.advance(2000)
  expect(await findSvg(ui, /^Post /).then(svg => svg?.props.alt)).toMatch(/^Post 4 · @parser to @later\. A mention graph of /)
  await ui.press({ key: 'replay-live' })
  expect(String((await findSvg(ui, /^Post /))?.props.source)).toContain('parser · waiting')
  await ui.press({ key: 'hide-inactive' })
  const filtered = String((await findSvg(ui, /^Post /))?.props.source)
  expect(filtered).not.toContain('parser · waiting')
  expect(filtered).toContain('verifier · waiting')
  await ui.press({ key: 'hide-inactive' })
  roster = ROSTER.replace('"title"', '"closed":true,"title"')
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /^Latest post$/ })).toBeDefined()
  expect(await findSvg(ui, /^Live activity$/)).toBeUndefined()
  await ui.press({ key: 'tab-members' })
  // a closed run lists who was there at the close and what each last reported, never as standing by
  expect(await ui.find({ type: 'Text', text: /^run closed · 2 posts$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^At close · 4$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Standing by/ })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^No outcome recorded$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Retired · 1$/ })).toBeDefined()
  await ui.unmount()
})

test('an image keeps the room of its slot when the drawing beneath it changes', async ($, on) => {
  demoPane(on, () => BOARD, () => ROSTER)
  let parserStatus = 'idle'
  on('agent.list', () => ({
    value: [{ id: 'a1', description: '@parser', type: 'swarm:worker', status: parserStatus }] as never,
  }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  type Row = { type: string; key?: string; props: Record<string, unknown>; children?: Row[] }
  // The hive: an image whose drawing changes with what the run is doing, inside a slot that must not.
  const hiveSlot = async () => (await ui.find({ key: 'hive' })) as Row | undefined
  const asleep = await hiveSlot()
  expect(asleep?.type).toBe('Box')
  expect(asleep?.props.minHeight).toBeGreaterThan(0)
  expect(asleep?.props.minWidth).toBeGreaterThan(0)
  const sleeping = asleep?.children?.[0]
  expect(sleeping?.type).toBe('Svg')
  // A member working draws another hive, and the slot holds the size it was drawn at.
  parserStatus = 'running'
  await clock.advance(2000)
  await ui.redraw(PANE.props)
  const awake = await hiveSlot()
  expect(awake?.props.minWidth).toBe(asleep?.props.minWidth)
  expect(awake?.props.minHeight).toBe(asleep?.props.minHeight)
  const waking = awake?.children?.[0]
  expect(waking?.type).toBe('Svg')
  expect(waking?.props.width).toBe(sleeping?.props.width)
  expect(waking?.props.height).toBe(sleeping?.props.height)
  expect(waking?.props.source).not.toBe(sleeping?.props.source)
  await ui.unmount()
})

test('the live graph holds a status change while a packet is in flight', async ($, on) => {
  let board = BOARD
  demoPane(on, () => board, () => ROSTER)
  let parserStatus: 'running' | 'idle' = 'running'
  on('agent.list', () => ({
    value: [
      { id: 'a1', description: '@parser', type: 'swarm:worker', status: parserStatus },
      agent('a2', 'verifier', 'completed', 'verifier'),
    ] as never,
  }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-graph' })
  const graph = async () => (await ui.findAll({ type: 'Svg' })).find(svg => /^Post /.test(String(svg.props.alt)))
  board = BOARD.slice(0, BOARD.lastIndexOf('\n') + 1) + [
    { seq: 4, agent: 'parser', to: ['verifier'], text: 'Fixed line 4.', ask: false },
    { seq: 5, agent: 'verifier', to: ['parser'], text: 'Checked it.', ask: false },
  ].map(post => JSON.stringify({ ...post, time: '2026-11-16T14:03:23+0100' })).join('\n') + '\n'
  await clock.advance(2000 - clock.now() % 2000)
  await clock.advance(1200)
  // Post 5 is the latest post in unified play-loop mode; a status change during STATUS_SETTLE_MS (2600ms) is held.
  expect(String((await graph())?.props.alt)).toMatch(/^Post 5 · /)
  const inFlight = String((await graph())?.props.source)
  expect(inFlight).toContain('parser · working')
  expect(inFlight).toContain('repeatCount="indefinite"')
  parserStatus = 'idle'
  await clock.advance(800)
  expect(String((await graph())?.props.source)).toBe(inFlight)
  // Still held at 1200ms, then settles at STATUS_SETTLE_MS (2600ms).
  await clock.advance(400)
  expect(String((await graph())?.props.source)).toContain('parser · working')
  await clock.advance(1400)
  expect(String((await graph())?.props.source)).toContain('parser · waiting')
  // With no packet in flight, a change soon after the last one waits out the 2600ms settle, then redraws by itself.
  board += JSON.stringify({ seq: 6, agent: 'parser', to: ['verifier'], text: 'Thanks.', ask: false, time: '2026-11-16T14:03:24+0100' }) + '\n'
  await clock.advance(2000 - clock.now() % 2000)
  await clock.advance(1200)
  expect(String((await graph())?.props.alt)).toMatch(/^Post 6 · /)
  parserStatus = 'running'
  await clock.advance(800)
  expect(String((await graph())?.props.source)).toContain('parser · waiting')
  await clock.advance(1800)
  expect(String((await graph())?.props.source)).toContain('parser · working')
  await ui.unmount()
})

test('a draw the settle asked for names the settle, and naming it draws no more', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  let parserStatus = 'idle'
  on('agent.list', () => ({ value: [{ id: 'a1', description: '@parser', type: 'swarm:worker', status: parserStatus }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-graph' })
  // A status the live graph holds while its settle runs out: the fallback redraw that finishes the settle is a draw the
  // settle asked for, so its render line can say so.
  parserStatus = 'running'
  await clock.advance(2000)
  await clock.advance(2000)
  // A second drawn after the settle's closes the window its draw counted into.
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  // The settle finished: the graph took the status it held.
  const graph = async () => (await ui.findAll({ type: 'Svg' })).find(svg => /^Post /.test(String(svg.props.alt)))
  expect(String((await graph())?.props.source)).toContain('parser · working')
  const lines = seen.commands.filter(command => command.startsWith('event render')).map(command => {
    const tally: unknown = JSON.parse(command.replace(/^event render /, ''))
    if (!isTally(tally)) throw new Error(`a render event carries no tally: ${command}`)
    return tally
  })
  // Every name a line carries is one the table holds, and the settle's own fallback is among them.
  for (const tally of lines) if (tally.why !== undefined) expect(INVALIDATE_SITES).toContain(tally.why)
  expect(lines.some(tally => tally.why === 'settle')).toBe(true)
  // Naming the site adds no draw: no second of this recording holds the rate the 50 ms floor runs at.
  for (const tally of lines) expect(tally.renders).toBeLessThanOrEqual(10)
  await ui.unmount()
})

test('a draw only the window\'s move asked for is the tree as built, counted as the scroll\'s, and a whole draw follows the rest', async ($, on) => {
  const long = JSON.stringify({ seq: 1, agent: 'parser', to: ['verifier'], text: `@verifier first line\n${'word '.repeat(2000)}`, ask: false, time: '2026-11-16T14:03:22+0100' })
  let board = long
  const { seen } = served(on, { board: () => board, roster: () => ROSTER })
  idleHost(on)
  let asked = 0
  on('ui.invalidate', (_, e) => {
    if (e.event === 'ui.render') asked++
    return { value: undefined }
  })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const at = (offset: number) => ({ ...PANE.props, scroll: { ...PANE.props.scroll, offset } })
  const scrolls = () => seen.commands.filter(command => command.startsWith('event render')).reduce((sum, command) => {
    const tally: unknown = JSON.parse(command.replace(/^event render /, ''))
    if (!isTally(tally)) throw new Error(`a render event carries no tally: ${command}`)
    return sum + (tally.causes.scroll ?? 0)
  }, 0)
  // A second drawn later closes the window the draws before it were counted into.
  const counted = async () => {
    await clock.advance(1200)
    await ui.redraw(PANE.props)
    return scrolls()
  }
  // The first draw is a whole one whatever a poll noted before it; the wheel then moves the window three rows.
  await ui.redraw(PANE.props)
  const built = JSON.stringify(await ui.drawn())
  const before = asked
  for (const offset of [1, 2, 3]) await ui.redraw(at(offset))
  expect(JSON.stringify(await ui.drawn())).toBe(built)
  // No whole draw is asked for while the window moves, and one once it rested.
  expect(asked).toBe(before)
  await clock.advance(150)
  expect(asked).toBe(before + 1)
  expect(await counted()).toBe(3)
  // The rest let the kept tree go: the next move of the window is drawn whole, and only the one after it is the scroll's.
  await ui.redraw(PANE.props)
  await ui.redraw(at(4))
  await ui.redraw(at(5))
  // A press right after a move is heard and drawn: the handlers of a kept tree are those of the draw that built it.
  await ui.press({ key: 'more-1' })
  expect(await ui.find({ key: 'more-1' })).toMatchObject({ props: { label: '▴ Show less' } })
  expect(await counted()).toBe(5)
  // A poll that reads a new post after a move draws it, with no draw asked for by hand and no press before it.
  await ui.redraw(at(6))
  await ui.redraw(at(7))
  board = `${long}\n${JSON.stringify({ seq: 2, agent: 'verifier', to: ['parser'], text: '@parser posted under the wheel', ask: false, time: '2026-11-16T14:04:22+0100' })}`
  await clock.advance(2000)
  expect(await ui.find({ text: /posted under the wheel/ })).toBeDefined()
  await ui.unmount()
})

test('the pane is built alike whatever row its window stands at', async ($, on) => {
  served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const trees: string[] = []
  await ui.press({ key: 'tab-goals' })
  for (const offset of [1, 2]) {
    await ui.redraw({ ...PANE.props, scroll: { ...PANE.props.scroll, offset } })
    // The rest lets the kept tree go, so the draw that follows it is built at this row.
    await clock.advance(200)
    await ui.redraw({ ...PANE.props, scroll: { ...PANE.props.scroll, offset } })
    trees.push(JSON.stringify(await ui.drawn()))
  }
  expect(trees[0]?.length).toBeGreaterThan(1000)
  expect(trees[1]).toBe(trees[0])
  await ui.unmount()
})

test('a window that goes back and forth between two rows gets a whole draw as often as one at rest, and the wheel keeps the tree', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const at = (offset: number) => ({ ...PANE.props, scroll: { ...PANE.props.scroll, offset } })
  const draws = () => seen.commands.filter(command => command.startsWith('event render '))
    .flatMap(command => (JSON.parse(command.slice('event render '.length)) as { draws?: [number, number, number, number][] }).draws ?? [])
  await ui.press({ key: 'tab-goals' })
  await clock.advance(200)
  await ui.redraw(at(0))
  // Seen live 2026-12-28 02:02:00: 145 ms after a whole draw at row 0, a row asked for every 17 ms, 1 and 2 by turns.
  await clock.advance(145)
  await ui.redraw(at(1))
  for (let turn = 1; turn < 32; turn++) {
    await clock.advance(17)
    await ui.redraw(at(1 + turn % 2))
  }
  // Then the wheel, a row at a time and past what a rest takes: none of its rows is one the window just left.
  for (let row = 3; row < 15; row++) {
    await clock.advance(17)
    await ui.redraw(at(row))
  }
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  const all = draws()
  const first = all.findLastIndex(([, row], idx) => row === 1 && all[idx - 1]?.[1] === 0)
  const flips = all.slice(first, first + 32)
  expect(flips.map(([, row]) => row)).toEqual(Array.from({ length: 32 }, (_, turn) => 1 + turn % 2))
  const built = flips.filter(([, , , isKept]) => !isKept).map(([time]) => time)
  // The first move back is drawn whole, then one in each rest's time: not none, as seen live, and not one a frame.
  expect(built[0]).toBe(flips[2]?.[0])
  expect(built.length).toBe(4)
  expect(built.slice(1).every((time, idx) => time - (built[idx] ?? 0) === 153)).toBe(true)
  const wheel = all.slice(first + 32, first + 44)
  expect(wheel.map(([, row, , isKept]) => [row, isKept])).toEqual(Array.from({ length: 12 }, (_, idx) => [3 + idx, 1]))
  await ui.unmount()
})

test('the render line says of each draw which row was asked for, how large the tree was and whether it was kept, and a move of Swarm\'s own is logged', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const at = (offset: number) => ({ ...PANE.props, scroll: { ...PANE.props.scroll, offset } })
  const drawn = () => seen.commands.filter(command => command.startsWith('event render '))
    .flatMap(command => (JSON.parse(command.slice('event render '.length)) as { draws?: [number, number, number, number][] }).draws ?? [])
  const scrolled = () => seen.commands.filter(command => command.startsWith('event scroll '))
    .map(command => JSON.parse(command.slice('event scroll '.length)) as Record<string, unknown>)
  await ui.redraw(PANE.props)
  await ui.redraw(at(7))
  // A second drawn later writes the line of the draws before it.
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  const kept = drawn().filter(([, , , isKept]) => isKept)
  expect(kept.map(([, offset]) => offset)).toEqual([7])
  const built = drawn().filter(([, offset, , isKept]) => !offset && !isKept).at(-1)
  // The kept tree is the one built last, so it is as large.
  expect(built?.[2]).toBeGreaterThan(10)
  expect(kept[0]?.[2]).toBe(built?.[2])
  expect(kept[0]?.[0]).toBeGreaterThan(0)
  // No press yet: nothing of Swarm's moved the window.
  expect(scrolled()).toEqual([])
  await ui.press({ key: 'tab-members' })
  await clock.advance(10)
  // The test kit moves no window and refuses the call, so the line also says it was refused.
  expect(scrolled()).toMatchObject([{ site: 'tab', to: 'start', refused: expect.any(String) }])
  await ui.unmount()
})

test('the render line says who moved the pane\'s window and where the focus ring is, and both go on as they came', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  let asked = 0
  on('ui.invalidate', (_, e) => {
    if (e.event === 'ui.render') asked++
    return { value: undefined }
  })
  const passed: unknown[] = []
  on('ui.scroll', (_, e) => { passed.push(e); return { deny: 'the host\'s own answer' } })
  on('ui.focus', { plugin: '*' }, (_, e) => { passed.push(e); return {} })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const person = { kind: 'person' } as const
  const site = { component: 'Pane', requestId: 'swarm' } as const
  const wheel = (offset: number, by: number) => ({ ...site, offset, by, contentRows: 261, bodyRows: 40, origin: person, pointer: { row: 14, column: 3 } })
  // The kit types these calls by a plugin's arguments, and raises an event given whole as the host would.
  const scroll = (e: object) => $.ui.scroll(e as never)
  const lines = () => seen.commands.filter(command => command.startsWith('event render '))
    .map(command => JSON.parse(command.slice('event render '.length)) as { draws?: unknown[]; moves?: unknown[]; ring?: string })
  // No run's pane was drawn yet: nothing is kept for a log that is not there.
  await scroll(wheel(9, 9))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  expect(lines().flatMap(line => line.moves ?? [])).toEqual([])
  const at = (offset: number) => ({ ...PANE.props, scroll: { ...PANE.props.scroll, offset } })
  const before = { commands: seen.commands.length, asked, passed: passed.length }
  const focus = { ...site, plugin: 'swarm', element: 'tab-goals', origin: person }
  await $.ui.focus(focus as never)
  const keys = { ...site, offset: 3, by: 1, contentRows: 261, bodyRows: 40, origin: { kind: 'plugin', name: 'swarm' } }
  expect(await scroll(keys)).toEqual({ deny: 'the host\'s own answer' })
  // Nothing written and no draw asked for, and the host gets each event as it raised it.
  expect([seen.commands.length, asked]).toEqual([before.commands, before.asked])
  expect(passed.slice(before.passed)).toMatchObject([focus, keys])
  // A second of the flip seen live, were each of its moves the wheel's: the board refuses a line past 4,000 characters.
  for (let turn = 0; turn < 60; turn++) {
    await scroll(wheel(1 + turn % 2, turn % 2 ? 1 : -1))
    await ui.redraw(at(1 + turn % 2))
    await clock.advance(16)
  }
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  const told = lines().filter(line => line.moves)
  const moves = told.flatMap(line => line.moves ?? [])
  const base = (told[0]?.moves?.[0] as [number])[0]
  expect(moves.slice(0, 4)).toEqual([
    [base, 'ring', 'tab-goals', 'person'], [base, 3, 1, 261, 40, 'plugin swarm'],
    [base, 1, -1, 261, 40, 'person', 14], [base + 1, 2, 1, 261, 40, 'person refused', 14],
  ])
  for (const line of told) expect([Array.isArray(line.moves), Array.isArray(line.draws), line.ring]).toEqual([true, true, 'tab-goals'])
  await ui.unmount()
})

test('a window that flips between two rows by itself is left where it is, and the wheel turned back by hand moves it', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  // The host as declared: a move that goes on is where the window then stands, and the pane is drawn there.
  let row = 0
  let hasMoved = false
  on('ui.scroll', (_, e) => { row = e.offset; hasMoved = true; return {} })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.redraw(PANE.props)
  const turn = async (by: number, waited: number, kind: object = { kind: 'person' }) => {
    await clock.advance(waited)
    hasMoved = false
    const event = { component: 'Pane', requestId: 'swarm', offset: row + by, by, contentRows: 261, bodyRows: 40, origin: kind, pointer: { row: 14, column: 3 } }
    await $.ui.scroll(event as never)
    if (hasMoved) await ui.redraw({ ...PANE.props, scroll: { ...PANE.props.scroll, offset: row } })
    return row
  }
  const turns = async (steps: readonly (readonly [by: number, waited: number])[]) => {
    const rows: number[] = []
    for (const [by, waited] of steps) rows.push(await turn(by, waited))
    return rows
  }
  // Seen live 2026-12-28 02:02:00: rows 1, 2, 1, 2 by turns at 17 ms. The first two moves go on, and none after them:
  // with the way back alone refused, every second step would pass and the window run down the pane.
  expect(await turns([[1, 145], ...Array.from({ length: 30 }, (_, idx) => [idx % 2 ? -1 : 1, 17] as const)])).toEqual([1, ...Array.from({ length: 30 }, () => 2)])
  // The wheel one way, then turned back at a hand's pace, a step of more rows, and a move of Swarm's own: all go on.
  expect(await turns([[1, 400], [1, 17], [1, 17], [-1, 200], [-1, 17], [3, 17], [-3, 17]])).toEqual([3, 4, 5, 4, 3, 6, 3])
  await turn(1, 400)
  expect(await turn(-1, 17, { kind: 'plugin', name: 'swarm' })).toBe(3)
  // One that turns back sooner stays put until the row is left as long: what follows the same way then goes on.
  expect(await turns([[1, 400], [-1, 20], [-1, 60], [-1, 80]])).toEqual([4, 4, 4, 3])
  await clock.advance(1200)
  await ui.redraw(PANE.props)
  const told = seen.commands.filter(command => command.startsWith('event scroll ')).map(command => JSON.parse(command.slice('event scroll '.length)) as { site: string; count: number })
  expect(told.every(line => line.site === 'flip')).toBe(true)
  expect(told[0]).toMatchObject({ count: 29, by: -1, offset: 1, pointer: { row: 14, column: 3 } })
  expect(told.reduce((sum, line) => sum + line.count, 0)).toBe(31)
  await ui.unmount()
})

for (const [name, move, last, now, expected] of [
  ['the way back to the row just left', { by: -1, offset: 1 }, { left: 1, leftAt: 100 }, 117, true],
  // The recorded ways back: most within 50 ms, the slowest at 145.
  ['the way back after 60 ms', { by: -1, offset: 1 }, { left: 1, leftAt: 100 }, 160, true],
  ['the way back after 140 ms', { by: -1, offset: 1 }, { left: 1, leftAt: 100 }, 240, true],
  ['the same way back at a hand\'s pace', { by: -1, offset: 1 }, { left: 1, leftAt: 100 }, 300, false],
  ['the wheel going on', { by: 1, offset: 3 }, { left: 1, leftAt: 100 }, 117, false],
  ['a step of two rows back', { by: -2, offset: 1 }, { left: 1, leftAt: 100 }, 117, false],
  ['the step that answers a refused one', { by: 1, offset: 3 }, { left: 1, leftAt: 0, refused: { by: -1, at: 100 } }, 117, true],
  ['the same answer at a hand\'s pace', { by: 1, offset: 3 }, { left: 1, leftAt: 0, refused: { by: -1, at: 100 } }, 300, false],
  ['a clock that failed', { by: -1, offset: 1 }, { left: 1, leftAt: 100 }, Number.NaN, false],
  ['the first move', { by: 1, offset: 1 }, undefined, 117, false],
] as const) {
  test(`a window's move is a flip or not: ${name}`, () => {
    expect(isFlip(last, { ...move, origin: { kind: 'person' } }, now)).toBe(expected)
    expect(isFlip(last, { ...move, origin: { kind: 'plugin', name: 'swarm' } }, now)).toBe(false)
  })
}

test('a pane whose tree cannot be drawn says so and can be closed, and is drawn whole again once it can', async ($, on) => {
  served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  // A width that is no number stands for whatever a surface refuses: the tree built from it fails the hook.
  await ui.redraw({ ...PANE.props, bodyColumns: 'wide' as never })
  expect(await ui.find({ text: /could not draw the board on this surface/ })).toBeDefined()
  expect(await ui.find({ key: 'pane-close' })).toBeDefined()
  expect(await ui.find({ key: 'tab-board' })).toBeUndefined()
  await ui.redraw(PANE.props)
  expect(await ui.find({ key: 'tab-board' })).toBeDefined()
  await ui.unmount()
})

test('a whole draw voids the draw the window\'s rest still owed', async ($, on) => {
  const long = JSON.stringify({ seq: 1, agent: 'parser', to: ['verifier'], text: `@verifier first line\n${'word '.repeat(2000)}`, ask: false, time: '2026-11-16T14:03:22+0100' })
  served(on, { board: () => long, roster: () => ROSTER })
  idleHost(on)
  let asked = 0
  on('ui.invalidate', (_, e) => {
    if (e.event === 'ui.render') asked++
    return { value: undefined }
  })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.redraw(PANE.props)
  const before = asked
  await ui.redraw({ ...PANE.props, scroll: { ...PANE.props.scroll, offset: 1 } })
  await ui.press({ key: 'more-1' })
  expect(await ui.find({ key: 'more-1' })).toMatchObject({ props: { label: '▴ Show less' } })
  await clock.advance(150)
  expect(asked).toBe(before)
  await ui.unmount()
})

test('the owning conversation retries failed wakes, acknowledges only the delivered sequence, and reports a stall once', async ($, on) => {
  const RUN = '/project/.swarm/demo-20261116-101010'
  const token = 'a'.repeat(32)
  const sends: string[] = []
  const marks: string[] = []
  const prompts: string[] = []
  let roster = JSON.parse(ROSTER)
  let restore = ''
  const clock = mock.clock(on)
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.exists', () => ({ value: false }))
  on('fs.read', (_, e) => ({
    value: e.path === `${RUN}/board.jsonl` ? BOARD : e.path === `${RUN}/members.json` ? JSON.stringify(roster) : '',
  }))
  idleHost(on, agent('a1', 'parser', 'completed'), agent('a2', 'verifier', 'completed', 'verifier'))
  on('turn.complete', () => ({ text: '' }))
  on('process.run', (_, e) => {
    const [, , directory, action, name, address, seq] = e.argv
    let stdout = ''
    if (action === 'restore') stdout = restore
    if (action === 'bind') restore = directory ?? ''
    if (action === 'claim') {
      const parser = roster.members.parser
      marks.push(`claim ${name} ${address} ${seq}`)
      parser.wake_claim = { seq: Number(seq), attempts: (parser.wake_claim?.attempts ?? 0) + 1, until: (clock.now() + 15000) / 1000 }
      stdout = token
    }
    if (action === 'attention') {
      stdout = JSON.stringify({ items: [], members: {}, quiet: { key: '3::', waiting_on: [] } })
    }
    if (action === 'woke') {
      marks.push(`woke ${name} ${address} ${seq}`)
      roster.members.parser.last_nudged_seq = Number(address)
      delete roster.members.parser.wake_claim
    }
    return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('session.send', (_, e) => {
    sends.push(`${e.to}: ${e.text}`)
    return sends.length === 1 ? { isDelivered: false, reason: 'temporary failure' } : { isDelivered: true }
  })
  on('prompt.submit', (_, e) => {
    prompts.push(e.text)
    return { text: e.text }
  })

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  expect(sends).toEqual([])
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${RUN}" read coordinator` })
  await clock.advance(1)
  expect(sends.length).toBe(1)
  expect(sends[0]).toContain('a1')
  expect(sends[0]).toContain(`'${RUN}' read parser`)
  expect(marks).toEqual(['claim parser a1 3'])
  await clock.advance(14000)
  expect(sends.length).toBe(1)
  await clock.advance(4000)
  expect(sends.length).toBe(2)
  expect(marks).toEqual(['claim parser a1 3', 'claim parser a1 3', `woke parser 3 ${token}`])
  // the coordinator's own tool call showed it is mid-turn: no stall is called until that turn ends
  await clock.advance(40000)
  expect(prompts).toEqual([])
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't', reason: 'answer' })
  await clock.advance(40000)
  expect(sends.length).toBe(2)
  expect(prompts.length).toBe(1)
  expect(prompts[0]).toContain('The run is idle')
  await clock.advance(40000)
  expect(prompts.length).toBe(1)
  // a pause that reaches the roster with nobody told is told once; no stall is called on a paused or closed run
  roster.paused = 'waiting for the user'
  await clock.advance(40000)
  expect(prompts.map(text => text.split('\n')[0])).toEqual(['Swarm: Run is idle', 'Swarm: Run paused'])
  roster.closed = true
  await clock.advance(40000)
  expect(prompts.length).toBe(2)
})

test('the Swarm board and kill commands register as immediate, and the board command only opens the pane', async ($, on) => {
  on('ui.panes', () => ({ value: [] }))
  const actions: string[] = []
  const registered: [string, true | undefined][] = []
  on('tool.register', (_, spec) => ({ value: { tool: `mcp__swarm__${spec.name}` } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', (_, spec) => {
    registered.push([spec.name, spec.immediate])

    return { value: { command: spec.name } }
  })
  on('session.cwd', () => {
    actions.push('poll')

    return { value: '/project' }
  })
  on('session.root', () => ({ value: '/project' }))
  on('fs.read', (_, e) => e.path === '/project/.swarm/current' ? { value: 'old-20261101-090000' } : { value: '' })
  on('fs.exists', () => ({ value: false }))
  on('prompt.submit', (_, e) => {
    actions.push('prompt')

    return { text: e.text }
  })
  on('ui.open', (_, e) => {
    actions.push(`open:${e.id}`)

    return { value: { isPlaced: true } }
  })
  mock.clock(on)

  on('command.run', () => ({ text: '' }))
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await swarmCommand($)
  actions.length = 0
  const shortcut = await $.ui.mount({
    component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop',
    props: { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 3, bodyColumns: 60, scroll: { offset: 0, bodyRows: 3 }, view: {} },
  })
  // Desktop has a launcher from /swarm:swarm on, before a run is bound.
  await shortcut.press({ key: 'swarm-board-shortcut' })
  expect(actions).toEqual(['open:swarm'])
  await shortcut.unmount()

  const result = await $.command.run({
    command: 'swarm-board', args: '', origin: { kind: 'composer' },
    presentation: { isFullscreen: true, columns: 80 },
  })

  expect(registered).toEqual([['swarm-board', true], ['swarm-kill', true], ['swarm-approve', true]])
  expect(actions).toEqual(['open:swarm', 'open:swarm'])
  expect(result.text).toBeUndefined()
  expect(result.context).toBeUndefined()
})

// Seen in a run on 0.10.0: a pressed tab took long to show. The press asked the app up to a dozen things one after
// another, each a draw of the tab being left, and changed the tab last.
test('a pressed tab is changed first, and what the visit left behind is cleared beside it', async ($, on) => {
  demoPane(on, () => BOARD, () => ROSTER)
  on('agent.list', () => ({ value: [] as never }))
  const sets: string[] = []
  on('state.set', (_, e, next) => { sets.push(String(e.key)); return next(e) })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-graph' })
  await ui.press({ key: 'replay-first' })
  await ui.press({ key: 'replay-play' })
  sets.length = 0
  await ui.press({ key: 'tab-members' })
  // The replay left playing is stopped by the same press, after the tab is asked for.
  expect(sets[0]).toBe('tab')
  expect(sets).toContain('isPlaying')
  expect(await ui.find({ key: 'tab-members' })).toMatchObject({ props: { variant: 'primary' } })
  await ui.unmount()
})

// Review of 0.10.1: the tab now shows before the clean-up's answers are back, so a post opened on it at once was
// closed again by the answer that came late.
test('a post opened on the new tab while the press still clears up stays open', async ($, on) => {
  const long = JSON.stringify({ seq: 1, agent: 'parser', to: ['verifier'], text: `@verifier first line\n${'word '.repeat(2000)}`, ask: false, time: '2026-11-16T14:03:22+0100' })
  demoPane(on, () => long, () => ROSTER)
  on('agent.list', () => ({ value: [] as never }))
  let release: (() => void) | undefined
  let isHolding = false
  on('state.get', async (_, e, next) => {
    if (isHolding && String(e.key) === 'expanded') {
      isHolding = false
      await new Promise<void>(resolve => { release = resolve })
    }
    return next(e)
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  // The press back to Board is held on one of its clean-up answers, the tab already drawn.
  isHolding = true
  const pressed = ui.press({ key: 'tab-board' })
  await clock.advance(0)
  expect(['held', typeof release]).toEqual(['held', 'function'])
  await ui.press({ key: 'more-1' })
  release?.()
  await pressed
  await clock.advance(0)
  expect(await ui.find({ key: 'more-1' })).toMatchObject({ props: { label: '▴ Show less' } })
  await ui.unmount()
})

// A session started in a subfolder finds the project's `.swarm` under its root, as the restore after /clear does.
test('a session started in a subfolder restores its run under the project\'s root', async ($, on) => {
  const { answer } = owning(on, {
    board: () => '', roster: () => JSON.stringify({ title: 'Demo', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } }),
    cwd: () => '/project/sub', root: () => '/project',
    read: path => path === '/project/.swarm/current' ? 'demo-20261116-101010\n' : undefined,
  })
  const restores: string[] = []
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'restore') return answer('')
    restores.push(String(e.argv[2]))
    return answer(e.argv[2] === '/project/.swarm' ? OWNED : '')
  })
  on('agent.list', () => ({ value: [] }))
  on('ui.panes', () => ({ value: [] }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project/sub', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  expect(['restored under', restores[0]]).toEqual(['restored under', '/project/.swarm'])
  const status = await toolCall($, { tool: 'mcp__swarm__board', action: 'status' })
  expect(['board tool', status.deny]).toEqual(['board tool', undefined])
})

// Asked for 2026-12-17: an ordinary session listed six agents, six role skills and the board tool it never used.
test('nothing of Swarm is offered before /swarm:swarm, and nothing after a /clear', async ($, on) => {
  on('command.register', (_, spec) => ({ value: { command: spec.name } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('session.cwd', () => ({ value: '/project' }))
  on('session.root', () => ({ value: '/project' }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('ui.panes', () => ({ value: [] }))
  on('fs.read', () => ({ value: '' }))
  on('fs.exists', () => ({ value: false }))
  on('agent.list', () => ({ value: [] }))
  on('command.run', () => ({ text: '' }))
  on('session.end', (_, e) => ({ sessionId: e.sessionId }))
  const relisted: string[] = []
  on('ui.invalidate', (_, e) => {
    relisted.push(e.event)
    return { value: undefined }
  })
  on('agent.offer', () => ({ isOffered: true }))
  on('command.describe', (_, e) => ({ description: e.description, isHidden: e.isHidden }))
  const registered: string[] = []
  on('tool.register', (_, spec) => {
    registered.push(spec.name)
    return { value: { tool: `mcp__swarm__${spec.name}` } }
  })
  mock.clock(on)
  const provider = { plugin: 'swarm@swarm-local', tier: 'user' } as const
  const offered = async () => {
    const agents = []
    for (const agent of ['Explore', 'swarm:worker', 'swarm:verifier', 'swarm:designer', 'swarm:explorer', 'swarm:investigator', 'swarm:architect']) {
      if ((await $.agent.offer({ agent, description: '', source: 'plugin', provider })).isOffered) agents.push(agent)
    }
    const commands = []
    for (const command of ['compact', 'swarm:swarm', 'swarm:plan', 'swarm-board', 'swarm-kill', 'swarm-approve']) {
      if (!(await $.command.describe({ command, description: '', isHidden: false, immediate: false, provider })).isHidden) commands.push(command)
    }
    return { agents: agents.length, commands: commands.length }
  }
  const ordinary = { agents: 1, commands: 2 }
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  expect(registered).toEqual([])
  expect(await offered()).toEqual(ordinary)
  await swarmCommand($, 'fix the parser')
  expect(await offered()).toEqual({ agents: 7, commands: 6 })
  expect(registered).toEqual(['board'])
  expect(relisted).toContain('tool.list')
  expect(relisted).toContain('command.describe')
  await $.session.end({ reason: 'clear', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  expect(await offered()).toEqual(ordinary)
  // typed again in the cleared conversation, the tool still registered: offered again
  await swarmCommand($, 'fix the lexer')
  expect(await offered()).toEqual({ agents: 7, commands: 6 })
  expect(registered).toEqual(['board', 'board'])
})

test('typing /swarm:swarm has the host read its tools and its commands anew, and nothing asks for that or is listed before', async ($, on) => {
  const { seen } = owning(on, { board: () => '', roster: () => '' })
  idleHost(on)
  on('process.run', () => ({ value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('command.run', () => ({ text: '' }))
  on('command.describe', (_, e) => ({ description: e.description, isHidden: e.isHidden }))
  mock.clock(on)
  const provider = { plugin: 'swarm@swarm-local', tier: 'user' } as const
  const listed = async (): Promise<string[]> => {
    const commands = ['swarm-board', 'swarm-kill', 'swarm-approve']
    const shown = await Promise.all(commands.map(command => $.command.describe({ command, description: '', isHidden: false, immediate: false, provider })))
    return [...seen.registered, ...commands.filter((_, idx) => !shown[idx]?.isHidden)]
  }
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  expect([seen.relisted, await listed()]).toEqual([[], []])
  await swarmCommand($, 'fix the parser')
  expect([seen.relisted, await listed()]).toEqual([['tool.list', 'command.describe'], ['board', 'swarm-board', 'swarm-kill', 'swarm-approve']])
})

test('a /clear while the board tool is being registered leaves the cleared conversation without Swarm', async ($, on) => {
  on('command.register', (_, spec) => ({ value: { command: spec.name } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('session.cwd', () => ({ value: '/project' }))
  on('session.root', () => ({ value: '/project' }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('ui.panes', () => ({ value: [] }))
  on('fs.read', () => ({ value: '' }))
  on('fs.exists', () => ({ value: false }))
  on('agent.list', () => ({ value: [] }))
  on('command.run', () => ({ text: '' }))
  on('session.end', (_, e) => ({ sessionId: e.sessionId }))
  on('agent.offer', () => ({ isOffered: true }))
  const registering = gate()
  on('tool.register', async (_, spec) => {
    await registering.wait()
    return { value: { tool: `mcp__swarm__${spec.name}` } }
  })
  mock.clock(on)
  const isOffered = async () => (await $.agent.offer({ agent: 'swarm:worker', description: '', source: 'plugin', provider: { plugin: 'swarm@swarm-local', tier: 'user' } })).isOffered
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const typed = swarmCommand($, 'fix the parser')
  await registering.held
  await $.session.end({ reason: 'clear', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  registering.open()
  await typed
  expect(await isOffered()).toBe(false)
})

test('the shortcut paints no ground of its own over a backdrop the app frosts its panels on', async ($, on) => {
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('ui.panes', () => ({ value: [] }))
  on('fs.read', (_, e) => e.path === '/project/.swarm/current' ? { value: 'old-20261101-090000' } : { value: '' })
  on('fs.exists', () => ({ value: false }))
  mock.clock(on)
  on('command.run', () => ({ text: '' }))
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await swarmCommand($)
  const props = { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 3, bodyColumns: 60, scroll: { offset: 0, bodyRows: 3 }, view: {} }
  const painted = async () => {
    const band = await $.ui.mount({ component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop', props })
    const grounds = (await band.findAll({ type: 'Box' })).map(box => box.props.backgroundColor).filter(Boolean)
    await band.unmount()
    return grounds
  }
  expect(await painted()).toEqual(['userMessageBackground'])
  // Another plugin's look, with a scene: the app asks every plugin to draw it, which is how this one hears of it.
  // The app's band card is glass then, and a solid ground would stand out on it.
  const scene = (glass: { blur: number; opacity: number } | false) =>
    $.ui.mount({ component: 'Backdrop', plugin: 'low-orbit', surface: 'desktop', props: { scene: 'orbit', plugin: 'low-orbit', glass } }).then(drawn => drawn.unmount())
  await scene({ blur: 16, opacity: 0.6 })
  expect(await painted()).toEqual([])
  // Glass turned off, the panels stay as they are, and so does the shortcut's ground.
  await scene(false)
  expect(await painted()).toEqual(['userMessageBackground'])
})

test('the shortcut leads crab-buddy\'s row and Swarm\'s own row goes', async ($, on) => {
  const opened: string[] = []
  on('ui.open', (_, e) => {
    opened.push(e.id)

    return { value: { isPlaced: true } }
  })
  type Tree = { props?: { key?: string }; children?: Tree[] }
  const box = (key: string, children: unknown[] = []) => ({ type: 'Box', props: { key }, children })
  // The harness's own hooks are a plugin named `test`: it stands in for crab-buddy.
  let shown = false
  const clock = mock.clock(on)
  on('ui.panes', () => ({ value: shown ? [{ id: 'swarm', title: 'Swarm', isShown: true, isPlaced: true, isFocused: false }] : [] }))
  let crabRow = box('crab-band', [box('crab-fill', [box('crab-text'), box('crab-buddy')])])
  on('ui.render', { component: 'AbovePrompt', plugin: 'test' }, () => crabRow as never)
  const props = { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 3, bodyColumns: 80, scroll: { offset: 0, bodyRows: 3 }, view: {} }
  const keys = (tree: Tree): string[] => [...(tree.props?.key ? [tree.props.key] : []), ...(tree.children ?? []).flatMap(keys)]

  on('session.root', () => ({ value: '/project' }))
  on('fs.read', (_, e) => e.path === '/project/.swarm/current' ? { value: 'old-20261101-090000' } : { value: '' })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('tool.register', (_, spec) => ({ value: { tool: `mcp__swarm__${spec.name}` } }))
  on('command.register', (_, spec) => ({ value: { command: spec.name } }))
  on('command.run', () => ({ text: '' }))
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await swarmCommand($)
  const band = await $.ui.mount({ component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop', props })
  // One row: the shortcut first on the crab's line, Swarm's own row left out.
  expect(keys(await band.drawn() as Tree)).toEqual(['swarm-board-shortcut', 'crab-band', 'crab-fill', 'crab-text', 'crab-buddy'])
  // Beside another plugin's row crab-buddy lays no ground of its own: Swarm lays the chat's under it, as under its
  // button, so neither stands on the app's gray card whether or not the other is drawn.
  const grounds = async (drawn: typeof band) => (await drawn.findAll({ type: 'Box' })).map(one => one.props.backgroundColor).filter(Boolean)
  expect(await grounds(band)).toEqual(['userMessageBackground', 'userMessageBackground'])
  expect(await band.find({ type: 'Button', text: /Swarm Board/ })).toBeDefined()
  await band.press({ key: 'swarm-board-shortcut' })
  expect(opened).toEqual(['swarm'])
  await band.unmount()

  for (const count of [1, 2]) {
    const captions = Array.from({ length: count }, () => ({ type: 'Text', props: {}, children: ['Waiting'] }))
    crabRow = box('crab-band', [box('crab-fill', [box('crab-text', captions), box('crab-buddy')])])
    const layout = await $.ui.mount({ component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop', props })
    const first = (await layout.drawn() as { children?: { props?: { paddingTop?: number } }[] }).children?.[0]
    expect(first?.props?.paddingTop).toBe(count === 1 ? 3 : 2)
    await layout.unmount()
  }
  shown = true
  const visible = await $.ui.mount({ component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop', props })
  // With the pane in view Swarm has no row: Crab Buddy is alone and draws its own ground. A ground laid for it here
  // reached sideways only, and the app's gray card showed above and below the crab (seen 2026-11-29).
  expect(keys(await visible.drawn() as Tree)).toEqual(['crab-band', 'crab-fill', 'crab-text', 'crab-buddy'])
  expect(await grounds(visible)).toEqual([])
  // The app closes the pane and tells the plugin nothing: the button is back within a second, not at the next redraw.
  shown = false
  await clock.advance(1000)
  expect(keys(await visible.drawn() as Tree)).toContain('swarm-board-shortcut')
  await visible.unmount()

  // A row without crab-buddy's line passes untouched and Swarm keeps its own row.
  crabRow = box('other-band', [box('other-text')])
  const plain = await $.ui.mount({ component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop', props })
  expect(keys(await plain.drawn() as Tree).sort()).toEqual(['other-band', 'other-text', 'swarm-board-shortcut'])
  await plain.unmount()
})

test('/clear keeps the poller alive, an exit stops it, and a start that cannot be checked is refused', async ($, on) => {
  let polls = 0
  let isBroken = false
  projectHost(on)
  on('session.end', (_, event) => ({ sessionId: event.sessionId }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  let restores = 0
  on('process.run', (_, event) => {
    if (event.argv.includes('restore')) restores++

    return { value: { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('fs.exists', () => {
    polls++

    return { value: false }
  })
  on('agent.list', () => {
    if (isBroken) throw new Error('agent list unavailable')

    return { value: [] }
  })
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'started' }))
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // with no run of its own and no pane up, a session looks for nobody's run
  await clock.advance(2000)
  expect(polls).toBe(0)
  await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(2000)
  expect(polls).toBeGreaterThan(0)

  // No session.start follows a /clear, so the poller must survive it.
  await $.session.end({ reason: 'clear', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  polls = 0
  await clock.advance(4000)
  expect(polls).toBeGreaterThan(0)
  // A resume goes on in the same process too: its first poll looks up the run the new session saved, once.
  restores = 0
  await $.session.end({ reason: 'resume', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  await clock.advance(6000)
  expect(restores).toBe(1)

  // The gate fails closed: a Swarm member is not started when its check throws; another agent type is untouched.
  isBroken = true
  const spawn = {
    tool_use_id: 'fixture', prompt: 'Use the board.', provider: { plugin: 'swarm', tier: 'core' as const },
    parentModel: 'sonnet', background: true, fork: false,
    resume: { agentId: 'gone' },
  }
  expect((await $.agent.spawn({ ...spawn, description: '@parser: date.ts', subagentType: 'swarm:worker' })).deny).toContain('could not check this start')
  expect((await $.agent.spawn({ ...spawn, description: 'explore', subagentType: 'Explore' })).agentId).toBe('started')

  await $.session.end({ reason: 'prompt_input_exit', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  polls = 0
  await clock.advance(4000)
  expect(polls).toBe(0)
})

test('a board too large to read is tailed, and control characters never reach the pane', async ($, on) => {
  const post = { seq: 1, agent: 'parser', to: ['coordinator'], time: '2026-11-16T14:03:22+0100',
    text: `@coordinator all \u001b[31mred\u001b[0m tests\u0007 pass\r\nsecond line\n${`${'word '.repeat(4000)}\n`.repeat(4)}` }
  let tails = 0
  projectHost(on)
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.exists', () => ({ value: true }))
  on('fs.read', (_, e) => {
    if (e.path.endsWith('/board.jsonl')) throw new Error('over 4 MiB')

    return { value: e.path.endsWith('/current') ? 'demo\n' : ROSTER }
  })
  on('process.run', (_, e) => {
    const isTail = e.argv.includes('tail')
    if (isTail) tails++

    return { value: { exitCode: isTail ? 0 : 1, stdout: isTail ? `${JSON.stringify(post)}\n` : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('agent.list', () => ({ value: [] }))
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  // another conversation's run is read once someone looks at the pane, not before
  expect(tails).toBe(0)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(0)
  expect(tails).toBeGreaterThan(0)
  // The post drew: the escape codes, the bell and the carriage return are gone, the words are not.
  expect(await ui.find({ type: 'Markdown', text: /all red tests pass/ })).toBeDefined()
  expect(JSON.stringify(await ui.drawn())).not.toMatch(/\\u001b|\\u0007|\\r/)
  // An 80,000-character post opens cut, inside the size a drawing may have.
  await ui.press({ key: 'more-1' })
  expect(await ui.find({ type: 'Markdown', text: /more characters/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /all red tests pass/ })).toBeDefined()
  expect(JSON.stringify(await ui.drawn()).length).toBeLessThan(100_000)
  await ui.unmount()
})

test('an unnamed Swarm agent is refused while the project has an open run, and a teammate keeps its address after it ends', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  let roster = ROSTER
  let agents: { id: string; teammateId: string; description: string; type: string; status: 'running' }[] =
    [{ id: 'a9', teammateId: 'art@team', description: '@art: icons', type: 'swarm:designer', status: 'running' }]
  const rearms: string[][] = []
  const starts: string[][] = []
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.exists', () => ({ value: true }))
  on('fs.read', (_, e) => ({ value: e.path.endsWith('/current') ? 'demo\n' : e.path.endsWith('.jsonl') ? '' : roster }))
  on('process.run', (_, e) => {
    if (e.argv.includes('rearm')) rearms.push(e.argv.slice(e.argv.indexOf('rearm') + 1))
    if (e.argv.includes('started')) starts.push(e.argv.slice(e.argv.indexOf('started') + 1))
    const isLookup = e.argv.includes('agent-run')

    return { value: { exitCode: isLookup || e.argv.includes('rearm') ? 0 : 1, stdout: isLookup ? run : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('agent.list', () => ({ value: agents as never }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'started' }))
  on('turn.complete', (_, e) => ({ text: e.answer }))
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const spawn = {
    tool_use_id: 'fixture', prompt: 'Help out.', description: 'help with the parser', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  }
  expect((await $.agent.spawn(spawn)).deny).toContain('open Swarm run')
  // A resumed agent is recorded as an unrecorded member only when it is the type the roster gives that member.
  const resume = { ...spawn, description: '@later: second pass' }
  await $.agent.spawn({ ...resume, resume: { agentId: 'a9' } })  // a designer, and @later is a worker
  expect(starts).toEqual([])
  agents = [...agents, { id: 'w1', teammateId: 'later@team', description: '@later: second pass', type: 'swarm:worker', status: 'running' as const }]
  await $.agent.spawn({ ...resume, resume: { agentId: 'w1' } })
  expect(starts.map(args => args[0])).toEqual(['later'])
  agents = agents.slice(0, 1)
  roster = JSON.stringify({ ...JSON.parse(ROSTER), closed: true })
  // a closed run starts no swarm: agent that is none of its members
  expect((await $.agent.spawn(spawn)).deny).toContain('swarm: agents run only inside a Swarm run the user started with /swarm:swarm')
  // a refused resume whose description names nobody still reads as a sentence
  const refused = (await $.agent.spawn({ ...spawn, resume: { agentId: 'a9' } })).deny
  expect(refused).toContain('is closed, so this member is not started')

  const turn = { agentId: 'a9', turnId: 't1', durationMs: 1200, reason: 'answer' as const, answer: 'done' }
  await $.turn.complete(turn as never)
  agents = []  // the teammate ended and left the list before its last turn completed
  await $.turn.complete({ ...turn, turnId: 't2' } as never)
  expect(rearms.map(args => args.slice(1))).toEqual([['a9', 'art@team'], ['a9', 'art@team']])
})

test('only Swarm-origin notices get the Swarm transcript label', async $ => {
  const text = 'Swarm: Delivering board mentions\nRun: Demo swarm'
  const notice = await $.ui.mount({
    plugin: 'swarm', surface: 'desktop', component: 'UserMessage',
    props: { text, origin: { kind: 'plugin', name: 'swarm' }, isExpanded: true },
  })
  expect(await notice.find({ type: 'Text', text: /Swarm · Delivering board mentions/ })).toBeDefined()
  expect(await notice.find({ type: 'Text', text: 'Run: Demo swarm' })).toBeDefined()
  await notice.unmount()

  const typed = await $.ui.mount({
    plugin: 'swarm', surface: 'desktop', component: 'UserMessage',
    props: { text, origin: { kind: 'composer' }, isExpanded: true },
  })
  expect(await typed.find({ type: 'Text', text: /Swarm · Delivering board mentions/ })).toBeUndefined()
  await typed.unmount()
})

test('a read-only specialist can report to the board under its own assignment', async ($, on) => {
  const directory = '/project/.swarm/demo-20261116-101010'
  const agents = [
    { id: 'scout-address', description: '@scout: Locate parser', type: 'swarm:explorer', status: 'running' as const },
    { id: 'other-address', description: '@other: Review layout', type: 'swarm:architect', status: 'running' as const },
  ]
  const members = {
    scout: { profile: 'explorer', role: 'worker', writes: '0', last_read_seq: 0 },
    other: { profile: 'architect', role: 'worker', writes: '0', id: 'other-address', last_read_seq: 0, killed: '1' },
  }
  const processed: { args: readonly string[]; stdin?: string }[] = []
  on('command.register', (_, spec) => ({ value: { command: spec.name } }))
  on('tool.register', (_, spec) => ({ value: { tool: `mcp__swarm__${spec.name}` } }))
  on('session.start', (_, event) => ({ cwd: event.cwd }))
  on('session.root', () => ({ value: '/project' }))
  let isTooLong = false
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.read', (_, e) => ({ value: e.path.endsWith('/lead-told.json') ? '' : JSON.stringify({ members }) }))
  on('agent.list', () => ({ value: agents as never }))
  on('tool.call', () => ({ deny: 'unexpected call' }))
  on('process.run', (_, event) => {
    const args = event.argv.slice(2)
    // the run is restored only from the project's own `.swarm`
    const restored = args[0] === '/project/.swarm' && args.includes('restore')
    if (!restored) processed.push({ args, stdin: event.init?.stdin })
    if (isTooLong && args.includes('show')) {
      const stdout = Array.from({ length: 2000 }, (_, i) => `#${i + 1} @parser ${'x'.repeat(40)}`).join('\n')
      return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    if (isTooLong && args.includes('read')) {
      return { value: { exitCode: 0, stdout: '* #3 @parser long\n  [cut to fit the page. The whole post: show --post=3]\n', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    return {
      value: { exitCode: 0, stdout: restored ? directory : 'ok', stderr: '', isStdoutTruncated: false, isStderrTruncated: false },
    }
  })
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const call = { tool: 'mcp__swarm__board' as const, agentId: 'scout-address' }
  expect((await toolCall($, { ...call, action: 'read' })).deny).toBeUndefined()
  // The board cuts a post longer than a page; how to open it whole is said in the tool's words, not the shell's.
  isTooLong = true
  const paged = await toolCall($, { ...call, action: 'read' })
  expect(String(paged.result)).toContain('[cut to fit the page. The whole post: action "show" with seq 3]')
  // `show` is cut to a page too, keeping the newest posts whole
  const history = String((await toolCall($, { ...call, action: 'show' })).result)
  expect(history.length).toBeLessThan(48200)
  expect(history).toMatch(/^Earlier posts are left out/)
  expect(history).toMatch(/\n#2000 @parser x+$/)
  expect(history.split('\n')[1]).toMatch(/^#\d+ @parser/)
  isTooLong = false
  // A member filter is taken as a member would write the name.
  expect((await toolCall($, { ...call, action: 'show', member: '@Scout' })).deny).toBeUndefined()
  expect(processed.at(-1)?.args.slice(-2)).toEqual(['show', 'scout'])
  processed.length = 1  // the assertions below count the calls from the first read on
  expect((await toolCall($, { ...call, action: 'ready', text: 'Parser is in src/parser.ts.', uncovered: undefined })).deny).toBeUndefined()
  expect((await toolCall($, { ...call, action: 'post', member: 'other', text: 'Spoofed' })).deny).toBeDefined()
  expect((await toolCall($, { ...call, action: 'post', agentId: 'other-address', text: 'Retired' })).deny).toBeDefined()
  expect(processed).toEqual([
    { args: [directory, 'read', 'scout', '--max-bytes=48000'] },
    { args: [directory, 'ready', 'scout', '--no-ask'], stdin: 'Parser is in src/parser.ts.' },
    // Each refusal is in the run's debug log: who, which tool, which of the board tool's actions, and why. An agent the
    // roster holds no id for is named by it.
    { args: [directory, 'event', 'refused', JSON.stringify({ member: 'scout-address', tool: 'mcp__swarm__board', why: 'A member filter is only valid for show.', action: 'post' })] },
    { args: [directory, 'event', 'refused', JSON.stringify({ member: 'other', tool: 'mcp__swarm__board',
      why: 'This Swarm member has been retired, so this tool call was not run. Make no more tool calls: end your turn now with one line saying where you stopped.', action: 'post' })] },
  ])
})

test('attention items open their post, members say what they wait for, and a spent budget pauses the run', async ($, on) => {
  const RUN = '/project/.swarm/demo-20261116-101010'
  const runs: string[] = []
  const prompts: string[] = []
  const clock = mock.clock(on)
  const state = {
    ...(JSON.parse(ROSTER) as { title: string; members: Record<string, unknown> }),
    limits: { budget: '1000' },
    usage: { tokens: {} as Record<string, number>, turns: new Set<string>() },
    paused: undefined as string | undefined,
  }
  const report = {
    items: [
      { kind: 'question', member: 'parser', seq: 3, text: '@parser has not answered @verifier' },
      { kind: 'unreachable', member: 'parser', seq: 3, text: '@parser could not be woken after 3 attempts. Retry it or replace it' },
    ],
    members: {
      parser: { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: 'date.ts', ready: false, blocked_on: [], asked: 0, unreachable: true },
      verifier: { type: 'verifier', model: 'opus', effort: 'high', depends: [], owns: '', ready: false, blocked_on: [], asked: 3, unreachable: false },
      later: { type: 'worker', model: 'sonnet', effort: 'medium', depends: ['parser'], owns: '', ready: false, blocked_on: ['parser'], asked: 0, unreachable: false },
      old: { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: false, blocked_on: [], asked: 0, unreachable: false },
    },
    limits: { budget: '1000' },
  }
  projectHost(on)
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.exists', () => ({ value: false }))
  on('fs.read', (_, e) => ({
    value: e.path === `${RUN}/board.jsonl` ? BOARD : e.path === `${RUN}/members.json` ? JSON.stringify(state) : '',
  }))
  idleHost(on, agent('a1', 'parser', 'completed'), agent('a2', 'verifier', 'completed', 'verifier'))
  on('session.send', () => ({ isDelivered: true }))
  on('turn.complete', () => ({ text: '' }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'started' }))
  on('process.run', (_, e) => {
    const action = e.argv[3] ?? ''
    runs.push(e.argv.slice(3).join(' '))
    let stdout = action === 'attention' ? JSON.stringify(report) : ''
    if (action === 'account') {
      const [turn, actor, count] = e.argv.slice(4)
      if (turn && actor && !state.usage.turns.has(turn)) {
        state.usage.turns.add(turn)
        state.usage.tokens[actor] = (state.usage.tokens[actor] ?? 0) + Number(count)
      }
      const total = Object.values(state.usage.tokens).reduce((sum, value) => sum + value, 0)
      const paused = !state.paused && total >= 1000
      if (paused) state.paused = 'budget spent'
      stdout = JSON.stringify({ title: state.title, total, budget: 1000, paused })
    }

    return {
      value: {
        exitCode: 0,
        stdout,
        stderr: '',
        isStdoutTruncated: false,
        isStderrTruncated: false,
      },
    }
  })
  on('prompt.submit', (_, e) => {
    prompts.push(e.text)

    return { text: e.text }
  })

  await drives($, RUN)
  await clock.advance(2000)

  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  // the tab carries the count, and each item names what happened
  // The tab is one shape closed and open, so opening it moves no tab: the same words at the same size and weight.
  // The count's status ink is dropped on the open tab's inverted pill, where it would not be read.
  const tabShape = async (): Promise<unknown> => {
    const button = await ui.find({ key: 'tab-attention' })
    const [word, count] = (button?.children ?? []) as { text?: string; props?: { size?: string; weight?: string; color?: string } }[]
    return { variant: button?.props.variant, word, text: count?.text, size: count?.props?.size, weight: count?.props?.weight, isInked: count?.props?.color !== undefined }
  }
  const closedTab = await tabShape()
  expect(closedTab).toMatchObject({ variant: 'secondary', word: 'Attention', size: 'caption', weight: 'semibold', isInked: true })
  await ui.press({ key: 'tab-attention' })
  expect(await tabShape()).toEqual({ ...(closedTab as object), variant: 'primary', isInked: false })
  // A name is in the default ink in the app, where four of the eight hues are one blue: the hexagon carries the hue.
  await ui.press({ key: 'tab-members' })
  const names = await ui.findAll({ type: 'Text', text: /^@[a-z0-9-]+$/ })
  expect(names.length).toBeGreaterThan(1)
  expect(names.filter(name => name.props.color !== undefined)).toEqual([])
  await ui.press({ key: 'tab-attention' })
  expect(await ui.find({ type: 'Text', text: /UNANSWERED/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /could not be woken/ })).toBeDefined()
  // an item leads to its post, shown in full on the board, whatever filter the board was left with
  await ui.press({ key: 'tab-board' })
  await ui.input({ key: 'board-search', text: 'no such thing' })
  expect(await ui.find({ type: 'Text', text: /No posts match/ })).toBeDefined()
  await ui.press({ key: 'tab-attention' })
  await ui.press({ key: 'attention-open-question-parser-3' })
  expect(await ui.find({ type: 'Markdown', text: /Details for the next pass/ })).toBeDefined()
  // the coordinator is asked to recover an unreachable member with its brief and history
  await ui.press({ key: 'tab-attention' })
  await ui.press({ key: 'attention-recover-unreachable-parser-3' })
  expect(prompts.at(-1)).toContain('replace command')

  // members: the plan (type, model, effort, ownership, order) and what each one waits for
  await ui.press({ key: 'tab-members' })
  expect(await ui.find({ type: 'Text', text: /cannot be woken/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /waiting for an answer to #3/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /waiting for @parser/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /owns date\.ts/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /sonnet medium/ })).toBeDefined()

  // tokens are counted per agent, cache reads at the tenth they are billed at; the budget pauses the run once
  const turn = { answer: '', durationMs: 1, isAborted: false, turnId: 't', agentId: 'a1', reason: 'answer' } as const
  const spend = (turnId: string) =>
    $.turn.complete({ ...turn, turnId, usage: { model: 'm', input_tokens: 477, output_tokens: 100, cache_creation_input_tokens: 23, cache_read_input_tokens: 1004 } })
  // an agent of this conversation that is no member of the run spends none of its budget
  await $.turn.complete({ ...turn, agentId: 'outsider', turnId: 'elsewhere', usage: { model: 'm', input_tokens: 5000, output_tokens: 100, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  expect(runs.filter(run => run.startsWith('account'))).toEqual([])
  expect(state.paused).toBeUndefined()
  await spend('first')
  await clock.advance(1)
  expect(state.paused).toBeUndefined()
  expect((await ui.find({ key: 'run-line' }))?.text).toContain('700 of 1k')
  await ui.press({ key: 'run-details' })
  // an envelope the user named stands beside the budget, and one the budget has reached says nothing more
  for (const [envelope, isShown] of [['5000', true], ['1000', false]] as const) {
    Object.assign(state.limits, { budget_envelope: envelope })
    await clock.advance(2000)
    expect([envelope, Boolean(await ui.find({ type: 'Text', text: /^700 of 1k · envelope 5k$/ }))]).toEqual([envelope, isShown])
  }
  Object.assign(state.limits, { budget_envelope: undefined })
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /700 tokens/ })).toBeDefined()
  await spend('second')
  await spend('second')
  expect(Object.values(state.usage.tokens)).toEqual([1400])
  // an end reported twice reaches the board once: the hook charges nothing the second time
  expect(runs.filter(run => run.startsWith('account')).length).toBe(2)
  expect(prompts.filter(text => text.includes('reached its budget')).length).toBe(1)
  // members mid-turn finish; nobody new is started on a spent budget
  const started = await $.agent.spawn({
    tool_use_id: 'fixture', prompt: 'Use the board.', description: '@later: next piece', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect(started.deny).toContain('token budget')
  await ui.unmount()
})

test('a member starts only on the model the roster and the limits allow', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  const members = {
    coordinator: {},
    probe: { profile: 'investigator', model: 'sonnet' },
    design: { profile: 'architect', model: 'fable' },  // escalated: an architect's default is Opus
    scout: { profile: 'investigator' },
    art: { profile: 'designer' },
    parser: {},
  }
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  let closed = false
  let twins = false
  let adoptTo = ''
  let unregistered = false
  const adoptions: string[][] = []
  on('process.run', (_, event) => {
    if (event.argv.includes('locate')) adoptions.push(event.argv.slice(event.argv.indexOf('locate') + 2))
    return {
      value: {
        exitCode: event.argv.includes('locate') ? (twins ? 3 : unregistered ? 4 : 0) : 0, stderr: '',
        stdout: event.argv.includes('restore') ? run : event.argv.includes('locate') ? adoptTo : '',
        isStdoutTruncated: false, isStderrTruncated: false,
      },
    }
  })
  on('fs.read', () => ({ value: JSON.stringify({ title: 'Demo', members, closed, limits: { fable: 'architect' } }) }))
  const startedOn: (string | undefined)[] = []
  on('agent.spawn', (_, e) => {
    startedOn.push(e.model)

    return { model: 'sonnet', agentId: 'started' }
  })
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const spawn = {
    tool_use_id: 'fixture',
    prompt: 'Use the board.',
    provider: { plugin: 'swarm', tier: 'core' as const },
    parentModel: 'sonnet',
    background: true,
    fork: false,
  }
  const probe = { ...spawn, description: '@probe: trace the retry bug', subagentType: 'swarm:investigator' }
  // the roster says sonnet; omitting model auto-injects the roster model instead of denying, while an explicit wrong model is denied
  expect((await $.agent.spawn({ ...probe, model: 'opus' })).deny).toContain('model: "sonnet"')
  expect((await $.agent.spawn(probe)).agentId).toBe('started')
  // a family name on the roster or call starts the newest model of that family
  expect(startedOn).toEqual(['claude-sonnet-5-6'])
  // fable is reserved for the architect
  expect((await $.agent.spawn({ ...spawn, description: '@design: storage plan', subagentType: 'swarm:architect' })).agentId).toBe('started')
  expect(startedOn.at(-1)).toBe('claude-fable-5-2')
  const parser = { ...spawn, description: '@parser: date.ts', subagentType: 'swarm:worker' }
  expect((await $.agent.spawn({ ...parser, model: 'claude-fable-5-2' })).deny).toContain('only for: architect')
  expect((await $.agent.spawn(parser)).agentId).toBe('started')
  // a model named only on the Agent call does not override the type's default the plan showed
  const scout = { ...spawn, description: '@scout: second trace', subagentType: 'swarm:investigator' }
  expect((await $.agent.spawn({ ...scout, model: 'sonnet' })).deny).toContain('model: "opus"')
  expect((await $.agent.spawn(scout)).agentId).toBe('started')
  // a designer starts as its own type on its default model, and not as a plain worker
  const art = { ...spawn, description: '@art: icon set', subagentType: 'swarm:designer' }
  expect((await $.agent.spawn({ ...art, subagentType: 'swarm:worker' })).deny).toContain('subagent_type "swarm:designer"')
  expect((await $.agent.spawn({ ...art, model: 'sonnet' })).deny).toContain('model: "opus"')
  expect((await $.agent.spawn(art)).agentId).toBe('started')
  // a call that names no model starts the newest model of the type's family
  expect(startedOn.at(-1)).toBe('claude-opus-5-6')
  // a member the roster does not know would start outside the limits
  expect((await $.agent.spawn({ ...parser, description: '@ghost: anything' })).deny).toContain('Register the member')
  expect((await $.agent.spawn({ ...parser, description: 'no name' })).deny).toContain('Register the member')
  // the roster decides the type: an architect's name does not start an investigator
  const disguised = await $.agent.spawn({ ...spawn, description: '@design: storage plan', subagentType: 'swarm:investigator', model: 'claude-fable-5-2' })
  expect(disguised.deny).toContain('subagent_type "swarm:architect"')
  // two unowned runs with the name: the board will not guess, and the run folders in the prompt are its hint
  twins = true
  const ghost = { ...parser, description: '@ghost: anything', prompt: 'Board: python3 b.py /project/.swarm/other-20261117-090000 read ghost' }
  expect((await $.agent.spawn(ghost)).deny).toContain('More than one open Swarm run')
  expect(adoptions.at(-1)).toEqual(['ghost', 'other-20261117-090000'])
  twins = false
  // a reused name: the conversation owns a run with @parser, and the prompt names another run's folder
  const before = adoptions.length
  expect((await $.agent.spawn({ ...parser, prompt: `Board: python3 b.py ${run} read parser` })).agentId).toBe('started')
  expect(adoptions.length).toBe(before)  // its own run named: nothing to settle
  adoptTo = '/project/.swarm/other-20261117-090000'
  const moved = { ...parser, prompt: 'Board: python3 b.py /project/.swarm/other-20261117-090000 read parser' }
  expect((await $.agent.spawn(moved)).agentId).toBe('started')
  expect(adoptions.at(-1)).toEqual(['parser', 'other-20261117-090000'])
  expect((await $.agent.spawn(parser)).agentId).toBe('started')
  expect(adoptions.length).toBe(before + 1)  // the named run is now the conversation's
  adoptTo = ''
  // a named run that cannot be adopted is refused, not started under the conversation's own run
  const stray = { ...parser, prompt: 'Board: python3 b.py /project/.swarm/gone-20261117-100000 read parser' }
  expect((await $.agent.spawn(stray)).deny).toContain('cannot drive')
  twins = true
  expect((await $.agent.spawn(stray)).deny).toContain('cannot drive')
  twins = false
  // a prompt that also names the conversation's own run starts under it
  const both = { ...parser, prompt: `Board: python3 b.py /project/.swarm/other-20261117-090000 read parser. Earlier: /project/.swarm/gone-20261117-100000` }
  expect((await $.agent.spawn(both)).agentId).toBe('started')
  // a closed run starts none of its members, nor any other swarm: agent: it drives no run
  closed = true
  expect((await $.agent.spawn(parser)).deny).toContain('is closed')
  expect((await $.agent.spawn({ ...parser, description: 'no name', isTeammate: true })).deny).toContain('swarm: agents run only inside a Swarm run')
  // with the last run closed, a new run is open and unowned: a name it does not know is refused, not waved through
  unregistered = true
  expect((await $.agent.spawn({ ...parser, description: '@ghost: anything' })).deny).toContain('Register the member')
})


test('a restored run enforces its saved budget before the first pane refresh', async ($, on) => {
  const directory = '/project/.swarm/demo-20261116-101010'
  const roster = { ...JSON.parse(ROSTER), limits: { budget: '1000' }, usage: { tokens: { coordinator: 1200 } } }
  on('command.register', (_, spec) => ({ value: { command: spec.name } }))
  on('tool.register', (_, spec) => ({ value: { tool: `mcp__swarm__${spec.name}` } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.root', () => ({ value: '/project' }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.read', () => ({ value: JSON.stringify(roster) }))
  // the run is restored only from the project's own `.swarm`
  on('process.run', (_, e) => ({
    value: { exitCode: 0, stdout: e.argv[2] === '/project/.swarm' && e.argv.includes('restore') ? directory : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false },
  }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'started' }))
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const spawn = {
    tool_use_id: 'fixture', prompt: 'Use the board.', description: '@later: next piece', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  }
  expect((await $.agent.spawn(spawn)).deny).toContain('token budget')
  roster.limits.budget = '1500'
  expect((await $.agent.spawn(spawn)).agentId).toBe('started')
})

test('a budget cut is judged against the saved budget, not an older pane snapshot', async ($, on) => {
  const state = { title: 'Team', limits: { budget: '1000000' }, members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } }
  let unreadable = false
  served(on, { board: () => '', roster: () => { if (unreadable) throw new Error('gone'); return JSON.stringify(state) } })
  idleHost(on)
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // With no run driven here, a variable or glob that might hide a board call refuses nothing; with one, it does.
  const guesses = ['S=/p/board.py; python3 $S /run limit', 'python3 /p/board.py "$RUN" l"i"mit']
  for (const plain of guesses) expect([plain, (await toolCall($, { tool: 'Bash', command: plain })).deny]).toEqual([plain, undefined])
  // Not a raise, though: the board asks no one for that, so a hidden one is refused whoever's run it names.
  expect((await toolCall($, { tool: 'Bash', command: `S=/p/board.py; uv run $S ${OWNED} limit --raise budget=9000000` })).deny).toContain('Nothing ran: set run limits')
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  for (const hidden of guesses) {
    expect([hidden, (await toolCall($, { tool: 'Bash', command: hidden })).deny]).toEqual([hidden, expect.stringContaining('Nothing ran: set run limits')])
  }
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(2000)  // the pane polls: its snapshot holds 1M
  const cut = () => toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" limit budget=2000000` })
  expect((await cut()).deny).toContain('the budget is the user\'s to set')
  await clock.advance(2000)  // polled again after that refusal: the snapshot holds 1M
  state.limits.budget = '3000000'  // the user's raise, saved before the next poll
  expect((await cut()).deny).toBeUndefined()
  // --raise has the board write the figure whatever the budget is by then: only the user's figure passes with it.
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" limit --raise budget=2000000` })).deny)
    .toContain('the budget is the user\'s to set')
  // `..` after a symlink would have the board raise another run than the one read here: refused, however it is put.
  for (const dir of [`/project/link/../.swarm/demo-20261116-101010`, `link/../.swarm/demo-20261116-101010`, `../x/../.swarm/demo-20261116-101010`]) {
    const run = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" limit budget=2000000` })
    expect([dir, run.deny]).toEqual([dir, expect.stringContaining('Nothing ran: set run limits')])
  }
  // A roster that cannot be read is no budget to judge against, whatever the pane last saw: here 3M.
  await clock.advance(2000)
  unreadable = true
  expect((await cut()).deny).toContain('the budget is the user\'s to set')
  await ui.unmount()
})


test('starting a registered member binds the run, however the board commands were typed', async ($, on) => {
  on('ui.panes', () => ({ value: [] }))
  const run = '/project/.swarm/demo-20261116-101010'
  const adopted: string[] = []
  const placed: string[] = []
  const opened: string[] = []
  const submitted: string[] = []
  const aborted: string[] = []
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('ui.place', (_, event) => { placed.push(event.id); return { value: { isPlaced: true, requestId: event.id } } })
  on('ui.open', (_, event) => { opened.push(event.id); return { value: { isPlaced: true } } })
  on('turn.start', (_, event) => ({ turnId: event.turnId }))
  on('turn.abort', (_, event) => { aborted.push(event.turnId); return { value: undefined } })
  on('prompt.submit', (_, event) => { submitted.push(event.text); return { text: event.text } })
  on('ui.render', { component: 'AssistantMessage' }, ($, event) => {
    const { Text } = $.ui.resolve(event)
    return <Text>{event.props.text}</Text>
  })
  on('agent.list', () => ({
    value: [{ id: 'probe-address', description: '@probe: trace the bug', type: 'swarm:investigator', status: 'running' as const }] as never,
  }))
  // nothing restores, and no Bash command names the run: only `locate` finds it, by the member's name
  on('process.run', (_, event) => {
    const isAdopt = event.argv.includes('locate')
    if (isAdopt) adopted.push(event.argv.at(-1) ?? '')
    const known = isAdopt && ['parser', 'probe'].includes(event.argv.at(-1) ?? '')
    return { value: { exitCode: 0, stdout: known ? run : event.argv.includes('read') ? 'brief for probe' : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('fs.read', (_, e) => ({
    value: e.path.endsWith('/members.json')
      ? JSON.stringify({ title: 'Current run title', members: { coordinator: {}, parser: {}, probe: { role: 'worker', profile: 'investigator', writes: '0' } } })
      : '',
  }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'started' }))
  on('tool.call', () => ({ result: 'unused' }))
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  expect(placed).toEqual([])
  const spawn = {
    tool_use_id: 'fixture', prompt: 'Use the board.', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  }
  // an unknown name adopts nothing, and a swarm: agent outside a run is not started; a registered one binds the run
  expect((await $.agent.spawn({ ...spawn, description: '@ghost: anything' })).deny).toContain('swarm: agents run only inside a Swarm run')
  expect((await $.agent.spawn({ ...spawn, description: '@parser: date.ts' })).agentId).toBe('started')
  expect(adopted).toEqual(['ghost', 'parser'])
  // bound now: the limits apply, and the chat holds the row that opens the pane
  expect((await $.agent.spawn({ ...spawn, description: '@ghost: anything' })).deny).toContain('Register the member')
  expect(placed).toEqual(['swarm-open-demo-20261116-101010'])
  const row = await $.ui.mount({
    plugin: 'swarm', component: 'Placed', requestId: placed[0]!, surface: 'desktop',
    props: { id: placed[0]!, plugin: 'swarm' },
  })
  expect(await row.find({ type: 'Button', text: /Open Swarm Board/ })).toBeDefined()
  // Each card is one row whose button keeps its width: nothing wraps it under the caption. Seen live: a narrow chat
  // put the button on a second line of its own.
  const oneRow = async (card: Pick<typeof row, 'find'>, key: string, button: string) => {
    const found = await card.find({ key })
    // The kit gives children as plain descriptions; the button's holder is read as one.
    const holder = found?.children.at(-1) as { type?: string; props?: Record<string, unknown> } | undefined
    return [found?.props.flexWrap, found?.props.rowGap, holder?.type, holder?.props?.flexShrink, JSON.stringify(holder).includes(button)]
  }
  expect(await oneRow(row, 'swarm-placed-card', 'open-swarm')).toEqual([undefined, undefined, 'Box', 0, true])
  await row.press({ key: 'open-swarm' })
  expect(opened).toEqual(['swarm', 'swarm'])  // once by the run itself when its first member started, once by the press
  const shortcut = await $.ui.mount({
    component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop',
    props: { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 3, bodyColumns: 60, scroll: { offset: 0, bodyRows: 3 }, view: {} },
  })
  await shortcut.press({ key: 'swarm-board-shortcut' })
  expect(opened).toEqual(['swarm', 'swarm', 'swarm'])
  await shortcut.unmount()

  await $.turn.start({ text: 'Continue coordinating', turnId: 'fixture-turn' })
  await clock.advance(2000)
  const reply = await $.ui.mount({
    component: 'AssistantMessage', plugin: 'swarm', surface: 'desktop',
    props: { text: 'Swarm deployed.\n\nParser is checking date.ts.', isFirstOfReply: true },
  })
  expect(await reply.find({ type: 'Text', text: /Parser is checking date\.ts/ })).toBeDefined()
  expect(await reply.find({ type: 'Text', text: /Current run title/ })).toBeUndefined()
  expect(await reply.find({ type: 'Text', text: /^\d+ members · 0 posts$/ })).toBeDefined()
  expect(await oneRow(reply, 'swarm-reply-card', 'swarm-board-from-reply')).toEqual([undefined, undefined, 'Box', 0, true])
  await reply.press({ key: 'swarm-board-from-reply' })
  expect(opened).toEqual(['swarm', 'swarm', 'swarm', 'swarm'])
  expect(submitted).toEqual([])
  expect(aborted).toEqual([])
  await reply.unmount()
  await row.unmount()
})

test('a specialist whose run was never bound adopts it on its first board call', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  let isRegistered = false
  // board.py's locate: 4 when an open run this conversation could drive does not know the name
  let locateExit = 0
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('ui.place', (_, event) => ({ value: { isPlaced: true, requestId: event.id } }))
  on('agent.list', () => ({
    value: [{ id: 'probe-address', description: '@probe: trace the bug', type: 'swarm:investigator', status: 'running' as const }] as never,
  }))
  on('process.run', (_, event) => ({
    value: {
      exitCode: event.argv.includes('locate') ? locateExit : 0, stderr: '', isStdoutTruncated: false, isStderrTruncated: false,
      stdout: event.argv.includes('locate') ? (isRegistered ? run : '') : event.argv.includes('read') ? 'brief for probe' : '',
    },
  }))
  on('fs.read', () => ({
    value: JSON.stringify({ members: { coordinator: {}, probe: { role: 'worker', profile: 'investigator', writes: '0' } } }),
  }))
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const call = { tool: 'mcp__swarm__board' as const, tool_use_id: 'fixture', agentId: 'probe-address', action: 'read' as const }
  expect((await toolCall($, call)).deny).toContain('There is no Swarm run here')
  // a run is near, only not bound for it: the coordinator is asked to register it
  locateExit = 4
  expect((await toolCall($, call)).deny).toContain('No Swarm run is bound to the conversation that started you')
  locateExit = 0
  isRegistered = true
  expect((await toolCall($, call)).result).toBe('brief for probe')
})

test('a specialist whose run ends while its start reads the board is not started', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  let held: () => void = () => {}
  let release: () => void = () => {}
  const holding = new Promise<void>(resolve => { held = resolve })
  const gate = new Promise<void>(resolve => { release = resolve })
  let spawned = 0
  projectHost(on)
  on('session.end', (_, e) => ({ sessionId: e.sessionId }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.read', async (_, e) => {
    if (e.path.endsWith('/board.jsonl')) {
      held()
      await gate
      return { value: '' }
    }
    return { value: JSON.stringify({ title: 'Demo', members: { coordinator: {}, probe: { role: 'worker', profile: 'investigator', writes: '0' } } }) }
  })
  on('process.run', (_, e) => ({ value: { exitCode: e.argv[3] === 'locate' ? 4 : 0, stdout: e.argv[3] === 'restore' ? run : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  on('agent.spawn', () => {
    spawned++
    return { model: 'opus', agentId: 'probe-address' }
  })
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: null, isInteractive: false })
  const starting = $.agent.spawn({
    tool_use_id: 'first-call', prompt: 'Use the board.', description: '@probe: trace the bug', subagentType: 'swarm:investigator',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'opus', background: true, fork: false,
  })
  await holding
  // the conversation ends its run (a /clear here; a /swarm:kill or a close moves the same generation) before the read returns
  await $.session.end({ reason: 'clear', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  release()
  expect([(await starting).deny, spawned]).toEqual([expect.stringContaining('the member was not started'), 0])
})

test('concurrent starts reserve a member once and a recorded agent is resumed rather than duplicated', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  const parser: { role: string; id?: string } = { role: 'worker' }
  let begin: () => void = () => {}
  let finish: () => void = () => {}
  const starting = new Promise<void>(resolve => { begin = resolve })
  const gate = new Promise<void>(resolve => { finish = resolve })
  const addresses: string[] = []
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.read', (_, e) => ({ value: isPlanFile(e.path) ? CHECK_PLAN : JSON.stringify({ title: 'Demo', members: { coordinator: {}, parser } }) }))
  on('process.run', (_, e) => {
    if (e.argv[3] === 'started' && e.argv[5]) {
      parser.id = e.argv[5]
      addresses.push(parser.id)
    }
    return { value: { exitCode: e.argv[3] === 'locate' ? 4 : 0, stdout: e.argv[3] === 'restore' ? run : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('agent.list', () => ({ value: (parser.id ? [{ id: parser.id, description: '@parser: example', type: 'swarm:worker', status: 'completed' }] : []) as never }))
  on('agent.spawn', async () => {
    begin()
    await gate
    return { model: 'sonnet', agentId: 'worker-address' }
  })
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: null, isInteractive: false })
  const spawn = {
    tool_use_id: 'first-call', prompt: 'Use the board.', description: '@parser: example', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  }
  const first = $.agent.spawn(spawn)
  await starting
  try {
    expect((await $.agent.spawn({ ...spawn, tool_use_id: 'second-call' })).deny).toContain('already starting')
  } finally {
    finish()
  }
  expect((await first).agentId).toBe('worker-address')
  expect(addresses).toEqual(['worker-address'])
  expect((await $.agent.spawn({ ...spawn, tool_use_id: 'third-call' })).deny).toContain('already has an agent')
  expect((await $.agent.spawn({ ...spawn, description: '@constructor: unregistered' })).deny).toContain('Register the member')
})

test('a tab chosen while a post is still opening stays chosen', async ($, on) => {
  const run = '/project/.swarm/opening-20261129-101010'
  const board = JSON.stringify({ seq: 1, text: 'Open question?', ask: true, agent: 'worker', time: '', to: ['coordinator'] })
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('agent.list', () => ({ value: [] }))
  on('fs.exists', () => ({ value: true }))
  on('fs.read', (_, e) => ({ value: e.path.endsWith('/current') ? 'opening-20261129-101010' : e.path === `${run}/board.jsonl` ? board : ROSTER }))
  on('process.run', (_, e) => ({ value: {
    exitCode: 0, stderr: '', isStdoutTruncated: false, isStderrTruncated: false,
    stdout: e.argv[3] === 'attention' ? JSON.stringify({ items: [{ kind: 'question', member: 'coordinator', seq: 1, text: 'Open question' }], members: {} }) : '',
  } }))
  // The open's own steps read one value after another: one held, the user picks another tab meanwhile.
  let opening: ReturnType<typeof gate> | undefined
  on('state.get', async (_, e, next) => {
    const held = opening
    if (held && e.key === 'expanded') {
      opening = undefined
      await held.wait()
    }
    return next(e)
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-attention' })
  const hold = gate()
  opening = hold
  const pending = ui.press({ key: 'attention-open-question-coordinator-1' })
  await hold.held
  await ui.press({ key: 'tab-graph' })
  hold.open()
  await pending
  // The open used to finish its steps regardless and put the Board back over the tab just chosen.
  expect(await ui.find({ key: 'board-search' })).toBeUndefined()
  await ui.press({ key: 'tab-attention' })
  await ui.press({ key: 'attention-open-question-coordinator-1' })
  expect(await ui.find({ key: 'board-search' })).toBeDefined()
  await ui.unmount()
})

test('Attention opens a post outside the recent window and a missing board clears the preview', async ($, on) => {
  const run = '/project/.swarm/history'
  let olderPage = gate()
  let delayPage = false
  let current = 'history'
  const board = Array.from({ length: 302 }, (_, i) => JSON.stringify({
    seq: i + 1, text: i === 0 ? 'Original question still open?' : 'Routine update.', agent: 'worker', time: '', to: ['coordinator'],
  })).join('\n')
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('agent.list', () => ({ value: [] }))
  on('fs.exists', () => ({ value: Boolean(current) }))
  const requested: string[] = []
  on('fs.read', (_, e) => {
    requested.push(e.path)
    return { value: e.path.endsWith('/current') ? current : e.path === `${run}/board.jsonl` ? board : ROSTER }
  })
  on('process.run', async (_, e) => {
    if (delayPage && e.argv[3] === 'show' && e.argv[4] === '--before=3') await olderPage.wait()
    return { value: {
    exitCode: 0, stderr: '', isStdoutTruncated: false, isStderrTruncated: false,
    stdout: e.argv[3] === 'attention' ? JSON.stringify({ items: [{ kind: 'question', member: 'coordinator', seq: 1, text: 'Open question' }], members: {} })
      : e.argv[3] === 'show' && e.argv[4] === '--before=3' ? board.split('\n').slice(0, 2).join('\n') : '',
    } }
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-attention' })
  await ui.press({ key: 'attention-open-question-coordinator-1' })
  expect(await ui.find({ type: 'Markdown', text: /Original question still open/ })).toBeDefined()
  // a short post the pane no longer keeps has no "Show less" to close it with: it has a button of its own
  await ui.press({ key: 'dismiss-1' })
  expect(await ui.find({ type: 'Markdown', text: /Original question still open/ })).toBeUndefined()
  expect(await ui.find({ key: 'dismiss-302' })).toBeUndefined()
  // however often earlier posts are asked for, no more are drawn than one drawing may hold
  for (let press = 0; press < 20 && await ui.find({ key: 'earlier-posts' }); press++) await ui.press({ key: 'earlier-posts' })
  expect((await ui.findAll({ type: 'Markdown' })).length).toBe(100)
  expect(await ui.find({ type: 'Text', text: /^Showing the newest 100 of 300\. Narrow the filter/ })).toBeDefined()
  expect(await ui.find({ key: 'earlier-posts' })).toBeUndefined()
  await ui.press({ key: 'history-page' })
  expect(await ui.find({ type: 'Markdown', text: /Original question still open/ })).toBeDefined()
  expect((await ui.findAll({ type: 'Markdown' })).length).toBe(2)
  // a member's feed opens on the latest window, not on the older page left open
  await ui.press({ key: 'agent-1' })  // the sender's feed, as Graph and Members open it
  expect(await ui.find({ key: 'history-latest' })).toBeUndefined()
  await ui.press({ key: 'board-search-clear' })
  await ui.press({ key: 'history-page' })
  await ui.press({ key: 'history-latest' })
  expect(await ui.find({ type: 'Markdown', text: /Original question still open/ })).toBeUndefined()
  delayPage = true
  const pendingPage = ui.press({ key: 'history-page' })
  await olderPage.held
  await ui.press({ key: 'tab-attention' })
  await ui.press({ key: 'attention-open-question-coordinator-1' })
  olderPage.open()
  await pendingPage
  expect(await ui.find({ key: 'history-latest' })).toBeUndefined()
  expect(await ui.find({ type: 'Markdown', text: /Original question still open/ })).toBeDefined()
  // the page that navigation dropped leaves no "Loading…" behind it, and another can be asked for
  await ui.press({ key: 'tab-board' })
  expect((await ui.find({ type: 'Button', key: 'history-page' }))?.props.label).toBe('Browse older posts')
  // nor does one still loading when the user leaves the tab open on their return
  olderPage = gate()
  const leftBehind = ui.press({ key: 'history-page' })
  await olderPage.held
  await ui.press({ key: 'tab-members' })
  olderPage.open()
  await leftBehind
  await ui.press({ key: 'tab-board' })
  expect(await ui.find({ key: 'history-latest' })).toBeUndefined()
  expect((await ui.find({ type: 'Button', key: 'history-page' }))?.props.label).toBe('Browse older posts')
  current = '../other-workspace'
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /could not read the board/ })).toBeDefined()
  expect(requested.some(path => path.includes('../other-workspace'))).toBe(false)
  current = ''
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /No swarm in this project/ })).toBeDefined()
  await ui.unmount()
})

test('the coordinator is told of unread mentions mid-turn and when idle, and a member turn re-arms its wake', async ($, on) => {
  const RUN = '/project/.swarm/demo-20261116-101010'
  let board = [
    { seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser BRIEF\nOwns: date.ts', ask: false, brief: 'parser' },
    { seq: 2, agent: 'parser', to: ['coordinator'], text: '@coordinator which file?', ask: true },
  ].map(post => JSON.stringify({ ...post, time: '2026-11-16T14:03:22+0100' })).join('\n') + '\n'
  const roster = JSON.stringify({
    title: 'Demo swarm',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
    },
  })
  const prompts: string[] = []
  const commands: string[] = []
  let restore = ''
  const clock = mock.clock(on)
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.exists', () => ({ value: false }))
  on('fs.read', (_, e) => ({
    value: e.path === `${RUN}/board.jsonl` ? board : e.path === `${RUN}/members.json` ? roster : '',
  }))
  idleHost(on, agent('a1', 'parser'))
  on('turn.complete', () => ({ text: '' }))
  on('process.run', (_, e) => {
    const [, , directory, action, ...rest] = e.argv
    commands.push([action, ...rest].join(' '))
    const stdout = action === 'restore' ? restore : ''
    if (action === 'bind') restore = directory ?? ''
    return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('prompt.submit', (_, e) => {
    prompts.push(e.text)
    return { text: e.text }
  })

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // the read that binds the run is itself the read: it carries no reminder
  const bound = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${RUN}" read coordinator` })
  expect(bound.context).toBeUndefined()
  await clock.advance(2000)
  const told = await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })
  expect(told.context?.join(' ')).toContain('1 board post addresses you from #2')
  expect(told.context?.join(' ')).toContain(`'${RUN}' read coordinator --attention`)
  // once per newest unread post, not on every call
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).context).toBeUndefined()
  // mid-turn nothing is submitted; once the turn ends with the post still unread, one prompt is
  await clock.advance(20000)
  expect(prompts).toEqual([])
  board += JSON.stringify({ seq: 3, agent: 'parser', to: ['coordinator'], text: '@coordinator another question?', ask: true,
    time: '2026-11-16T14:03:42+0100' }) + '\n'
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't', reason: 'answer' })
  await clock.advance(4000)
  expect(prompts.length).toBe(1)
  expect(prompts[0]).toContain('2 board posts address you from #2')
  await clock.advance(20000)
  expect(prompts.filter(text => text.includes('board posts address you')).length).toBe(1)
  // a member's finished turn asks the board to wake it again for anything it left unread
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'm', reason: 'answer', agentId: 'a1' })
  expect(commands).toContain('rearm 1 a1')
})

test('the hive follows roster actions, coordinator turns and sleep', async ($, on) => {
  const dir = '/project/.swarm/demo-20261116-101010'
  const clock = mock.clock(on)
  let worker: 'running' | 'idle' = 'idle'
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.place', () => ({ value: { isPlaced: true, requestId: 'fixture' } }))
  on('fs.read', (_, e) => ({ value: e.path.endsWith('members.json') ? ROSTER : '' }))
  on('process.run', (_, e) => ({ value: { exitCode: 0, stdout: e.argv.includes('restore') ? dir : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('agent.list', () => ({ value: [{ id: 'a1', description: '@parser', type: 'swarm:worker', status: worker }] as never }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('tool.call', () => ({ result: {} }))
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  const check = async (mood: string, coordinating: boolean) => {
    await clock.advance(2000)
    const images = await ui.findAll({ type: 'Svg' })
    expect(images.some(el => el.props.alt === 'Swarm hive: ' + mood)).toBe(true)
    expect(images.some(el => String(el.props.source).includes('@keyframes sw-aura'))).toBe(coordinating)
  }
  await check('sleep', false)
  await $.turn.start({ text: 'Work', turnId: 'c' })
  await check('forage', true)
  await toolCall($, { tool: 'Read', file_path: '/project/a' })
  await check('inspect', true)
  worker = 'running'
  await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })
  await check('verify', true)
  await toolCall($, { tool: 'Bash', command: 'touch scratch', agentId: 'outsider' })
  await check('verify', true)
  await toolCall($, { tool: 'Write', file_path: '/project/a', content: '', agentId: 'a1' })
  await check('build', true)
  await toolCall($, { tool: 'Bash', command: 'python3 board.py run post worker', agentId: 'a1' })
  await check('relay', true)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c', reason: 'answer' })
  await check('relay', false)
  worker = 'idle'
  await check('sleep', false)
  await ui.unmount()
})

test('specialists read posts from before their launch without a wake, and later or missed mentions still relay', async ($, on) => {
  const members = {
    coordinator: { role: 'coordinator', last_read_seq: 0 },
    storage: { role: 'worker', profile: 'investigator', writes: '0', last_read_seq: 0, id: '', status: 'pending' },
    views: { role: 'worker', profile: 'investigator', writes: '0', last_read_seq: 0, id: '', status: 'pending' },
  }
  const briefs = [
    { agent: 'coordinator', to: ['storage', 'views'], text: '@storage @views BRIEF\nCheck the shared seams.' },
    { agent: 'coordinator', to: ['storage'], text: '@storage BRIEF\nCover Storage.' },
    { agent: 'coordinator', to: ['views'], text: '@views BRIEF\nCover Views.' },
  ]
  let board = posts(...briefs)
  const { seen, answer, board: run } = owning(on, { board: () => board, roster: () => JSON.stringify({ title: 'Demo', members }) })
  seen.restore = OWNED
  on('process.run', (_, e) => {
    const result = run(e)
    const [, , , action, name, id] = e.argv
    if (action === 'started' && (name === 'storage' || name === 'views')) members[name].id = id!
    return answer(result)
  })
  on('agent.spawn', (_, e) => ({ model: e.model ?? 'opus', agentId: e.description.split(':')[0]!.slice(1) + '-agent' }))
  on('agent.list', () => ({ value: [members.storage, members.views].filter(m => m.id).map(m => ({
    id: m.id, description: '', type: 'swarm:investigator', status: m.status,
  })) as never }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  for (const name of ['storage', 'views']) {
    const start = await $.agent.spawn({
      tool_use_id: name, prompt: 'Read your brief.', description: `@${name}: inspect`, subagentType: 'swarm:investigator',
      provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'opus', background: true, fork: false,
    })
    expect(start.agentId).toBe(`${name}-agent`)
  }
  members.storage.status = 'running'
  await clock.advance(2000)
  expect(seen.prompts).toHaveLength(0)

  board = posts(...briefs, { agent: 'coordinator', to: ['storage'], text: '@storage Include recovery.' })
  await clock.advance(62_000)  // a running specialist is given a minute to read it first
  expect(seen.prompts).toHaveLength(1)
  expect(seen.prompts[0]).toContain(wakeMessage(4))
  expect(seen.prompts[0]).not.toContain('@views')

  members.storage.last_read_seq = 4
  members.views.status = 'idle'
  await clock.advance(12000)
  expect(seen.prompts).toHaveLength(2)
  expect(seen.prompts[1]).toContain('@views')
  expect(seen.prompts[1]).toContain(wakeMessage(3))
})

test('a task too long to hold is saved to a file, and the coordinator gets its two ends and the path', async ($, on) => {
  const { seen } = owning(on, { board: () => '', roster: () => '{}' })
  const written: Record<string, string> = {}
  const ran: string[] = []
  on('fs.write', (_, e) => {
    written[e.path] = e.text
    return { value: undefined }
  })
  on('command.run', (_, e) => {
    ran.push(e.args)
    return { text: '' }
  })
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const swarm = (args: string) => $.command.run({ command: 'swarm:swarm', args, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  await swarm('fix the parser')
  expect([ran, written]).toEqual([['fix the parser'], {}])
  const long = `fix what this log shows\n${'x'.repeat(60_000)}\nand keep the parser's tests green`
  await swarm(long)
  // the tasks folder keeps itself out of git, whatever .swarm/.gitignore holds; that file is init's, not written here
  expect(written['/project/.swarm/tasks/.gitignore']).toBe('*\n')
  expect(written['/project/.swarm/.gitignore']).toBeUndefined()
  const tasks = () => Object.keys(written).filter(key => key.endsWith('.md'))
  const [path = ''] = tasks()
  expect(path).toMatch(/^\/project\/\.swarm\/tasks\/\d{14}-\d+-[0-9a-f]{8}\.md$/)
  // a second one in the same second is a second file
  await swarm(`${long} too`)
  expect(tasks().length).toBe(2)
  expect(written[path]).toBe(long)
  expect(ran[1]!.length).toBeLessThan(9_000)
  expect(ran[1]).toMatch(/^fix what this log shows\n[^]*and keep the parser's tests green$/)
  expect(ran[1]).toContain(`All of it is in ${path}`)
  expect(seen.toasts.join(' ')).toContain('60,058 characters')
  // neither end is cut between the two halves of a character
  await swarm(`${'x'.repeat(3999)}😀${'y'.repeat(60_000)}😀${'z'.repeat(1999)}`)
  expect(/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/.test(ran[3]!)).toBe(false)
})

test('a plan\'s long task is saved the same way, and a tasks/.gitignore already there is left alone', async ($, on) => {
  let ignore = '*\n'
  owning(on, { board: () => '', roster: () => '{}', exists: true, read: path => path.endsWith('/.swarm/tasks/.gitignore') ? ignore : undefined })
  const written: Record<string, string> = {}
  const ran: string[] = []
  on('fs.write', (_, e) => {
    written[e.path] = e.text
    return { value: undefined }
  })
  on('command.run', (_, e) => {
    ran.push(e.args)
    return { text: '' }
  })
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const long = `plan this log\n${'x'.repeat(60_000)}\nend`
  await $.command.run({ command: 'swarm:plan', args: long, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  const [path = '', ...more] = Object.keys(written)
  expect([more, path]).toEqual([[], expect.stringMatching(/^\/project\/\.swarm\/tasks\/.*\.md$/)])
  expect(written[path]).toBe(long)
  expect(ran[0]).toContain(`All of it is in ${path}`)
  // one that does not ignore everything is not rewritten, and nothing is saved where git would see it: the task goes on whole
  ignore = 'node_modules\n'
  await $.command.run({ command: 'swarm:plan', args: `${long} again`, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  expect([Object.keys(written).length, ran[1]]).toEqual([1, `${long} again`])
})

test('where no main view can be moved the pane shows the member\'s conversation, and its posts only when that cannot be read', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  on('tool.call', () => ({ result: {} }))
  let status = 'running'
  let listHeld: Promise<void> | undefined
  on('agent.list', async () => {
    await listHeld
    return { value: [{ id: 'a1', description: '@parser', type: 'swarm:worker', status }] as never }
  })
  // the desktop app draws no main view
  on('ui.view', () => ({ value: { deny: 'no main view here' } }))
  const use = (tool: string, input: Record<string, unknown> = {}, isError?: true) => ({ tool_use_id: tool, tool, input, ...(isError && { isError }) })
  let said: unknown = [
    { role: 'user', text: 'Fix the parser in date.ts\u0007', toolUses: [] },
    { role: 'assistant', text: 'Looking at it.', toolUses: [use('Grep'), use('Read')] },
    { role: 'user', text: '', toolUses: [], toolResults: [] },
    { role: 'assistant', text: '', toolUses: [use('Read'), use('Bash', { command: 'npm test' }, true)] },
    { role: 'assistant', text: 'Line 4 is fixed.', toolUses: [] },
  ]
  let reads = 0
  on('session.messages', (_, e) => {
    reads++
    expect(e.agentId).toBe('a1')
    return { value: said as never }
  })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)

  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'view-parser' })
  expect(seen.toasts).toEqual([])
  // the prompt it started on, what it said, and each run of tool calls as one line
  expect(await ui.find({ type: 'Text', text: /^Prompt$/ })).toBeDefined()
  expect((await ui.find({ type: 'Markdown', text: /Fix the parser/ }))?.text).toBe('Fix the parser in date.ts')
  expect(await ui.find({ type: 'Markdown', text: /Looking at it/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Searched code, read 2 files, ran 1 check, 1 failed$/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /Line 4 is fixed/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Standing by|Active/ })).toBeUndefined()
  // the poller keeps it fresh with no press, and only while it is open
  said = [...(said as unknown[]), { role: 'assistant', text: 'Second pass done.', toolUses: [] }]
  await clock.advance(2000)
  expect(await ui.find({ type: 'Markdown', text: /Second pass done/ })).toBeDefined()
  // a long conversation is drawn from its newest entries, each cut short
  said = Array.from({ length: 300 }, (_, i) => ({ role: 'assistant', text: `step ${i} ${'word '.repeat(i === 299 ? 2000 : 1)}`, toolUses: [] }))
  await clock.advance(2000)
  const drawn = await ui.findAll({ type: 'Markdown' })
  expect(drawn.length).toBeLessThan(41)
  expect(String(drawn[0]?.text)).toMatch(/^step 0 /)  // what it started on stays in view
  expect(String(drawn.at(-1)?.text)).toMatch(/^step 299 /)
  expect(String(drawn.at(-1)?.text).length).toBeLessThan(1300)
  expect(await ui.find({ type: 'Button', text: /Show earlier/ })).toBeDefined()
  // an agent that has ended is read once more and then left alone, until it runs again
  status = 'completed'
  await clock.advance(2000)
  reads = 0
  await clock.advance(6000)
  expect(reads).toBe(0)
  status = 'running'
  await clock.advance(2000)
  expect(reads).toBe(1)
  // an agent list that never answers holds the conversation back for five seconds, not for good
  listHeld = gate().wait()
  await clock.advance(2000)
  listHeld = undefined
  await clock.advance(4000)
  expect(reads).toBe(1)
  await clock.advance(4000)
  expect(reads).toBeGreaterThan(1)
  // back to the cards, and nothing is read behind them
  await ui.press({ key: 'talk-back' })
  expect(await ui.find({ type: 'Text', text: /Active · \d/ })).toBeDefined()
  reads = 0
  await clock.advance(4000)
  expect(reads).toBe(0)
  // from a post's sender too
  await ui.press({ key: 'tab-board' })
  await ui.press({ key: 'agent-2' })
  expect(await ui.find({ type: 'Button', text: '‹ Members' })).toBeDefined()
  await ui.press({ key: 'tab-members' })
  expect(await ui.find({ type: 'Button', text: '‹ Members' })).toBeUndefined()
  // an empty conversation is still a conversation; one that cannot be read falls back to the posts, saying why
  said = []
  await ui.press({ key: 'view-parser' })
  expect(await ui.find({ type: 'Text', text: /Nothing said yet/ })).toBeDefined()
  await ui.press({ key: 'talk-back' })
  said = { deny: 'agent a1 has ended and the session saved no transcript for it.' }
  await ui.press({ key: 'view-parser' })
  expect(seen.toasts).toEqual(['Could not show @parser\'s conversation: agent a1 has ended and the session saved no transcript for it. Showing its posts instead.'])
  expect(await ui.find({ type: 'Markdown', text: /date\.ts is ready/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', text: /^Clear filter \(3 of 3\)$/ })).toBeDefined()
  await ui.unmount()
})

test('one relay notice names every specialist with its address, an exhausted one is not relayed, and no notice is told twice', async ($, on) => {
  const quiet = { role: 'worker', writes: '0', last_read_seq: 0 }
  const roster = JSON.stringify({
    title: 'Demo swarm',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 0 },
      scout: { ...quiet, profile: 'explorer', id: 's1' },
      arch: { ...quiet, profile: 'architect', id: 'r1' },
      deep: { ...quiet, profile: 'investigator' },
      // three failed wakes for an earlier mention: a newer one does not start them again
      spent: { ...quiet, profile: 'explorer', id: 'x1', wake_claim: { seq: 1, attempts: 3, until: 0 } },
    },
  })
  let board = posts({ agent: 'scout', to: ['coordinator', 'spent'], text: '@coordinator @spent which file?' })
  const { seen, answer, board: run } = owning(on, { board: () => board, roster: () => roster })
  on('process.run', (_, e) => answer(run(e)))
  on('tool.call', () => ({ result: {} }))
  on('agent.list', () => ({ value: ['s1', 'r1', 'x1'].map(id => ({ id, description: '', type: 'swarm:explorer', status: 'idle' })) as never }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })
  await clock.advance(14000)
  expect(seen.prompts.length).toBe(1)
  expect(seen.prompts[0]).toContain('Unread board mentions')
  // a notice submitted a moment ago has not started its turn yet: the next one waits instead of landing beside it
  board += posts({ agent: 'coordinator', to: [], text: '' }).replace('"seq":1', '"seq":2').replace('"to":[]', '"to":["scout","arch","deep","spent"]')
  await clock.advance(2000)
  expect(seen.prompts.length).toBe(1)
  await clock.advance(10000)
  expect(seen.prompts.length).toBe(2)
  const relay = seen.prompts[1] ?? ''
  expect(relay).toContain('Delivering board mentions')
  expect(relay).toContain('@scout (SendMessage to "s1"): Swarm board: call the board tool with action read for mentions through #2.')
  expect(relay).toContain('@arch (SendMessage to "r1"): Swarm board: call the board tool with action read for mentions through #2.')
  expect(relay).toMatch(/@deep: owed mentions through #2, but the roster has no agent address/)
  expect(relay).not.toContain('@spent')
  expect(relay).not.toContain('BOARD wake')
  // the turn those prompts start is not told again on its first tool call
  await $.turn.start({ text: relay, turnId: 'c2' })
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).context).toBeUndefined()
})

// A run whose one specialist, @probe (p1), has read its brief; as a `worker` it is an ordinary member, woken by the hooks
// themselves (SENDS). MENTION posts a peer's mention of it, HINTS makes one of its tool calls and gives the posts the
// result names, and PROBE.status undefined lists no agent for it.
function mentionRun(on: On, kind: 'investigator' | 'worker' = 'investigator') {
  const probe: { status?: string; read: number } = { status: 'running', read: 1 }
  const list = [{ agent: 'coordinator', to: ['probe'], text: '@probe BRIEF' }]
  const role = kind === 'worker' ? {} : { profile: kind, writes: '0' }
  const { seen, answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify({ title: 'Demo', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    peer: { role: 'worker', last_read_seq: 1 },
    probe: { role: 'worker', ...role, id: 'p1', last_read_seq: probe.read },
  } }) })
  on('process.run', (_, e) => {
    const printed = board(e)
    return answer(e.argv[3] === 'claim' ? 'a'.repeat(32) : printed)
  })
  const sends: string[] = []
  on('session.send', (_, e) => { sends.push(e.text); return { isDelivered: true } })
  on('tool.call', () => ({ result: {} }))
  on('agent.list', () => ({ value: (probe.status ? [{ id: 'p1', description: '@probe', type: `swarm:${kind}`, status: probe.status }] : []) as never }))
  const mention = () => list.push({ agent: 'peer', to: ['probe'], text: '@probe see src/a.ts' })
  const hints = async ($: Parameters<typeof toolCall>[0]) => {
    const { context = [] } = await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'p1' })
    // The mention hint, capturing its post number: "Swarm: post #12 on the board mentions you." → "12"; rejects "post # on the board mentions you".
    // https://regex101.com/?flavor=javascript&regex=post%20%23%28%5Cd%2B%29%20on%20the%20board%20mentions%20you&flags=gm&testString=Swarm%3A%20post%20%2312%20on%20the%20board%20mentions%20you.%0ASwarm%3A%20post%20%23%20on%20the%20board%20mentions%20you.
    return [context].flat().flatMap(text => /post #(\d+) on the board mentions you/.exec(text)?.[1] ?? [])
  }
  // The `wake` lines of the run's log, as the hooks wrote them.
  const wakes = (): unknown[] => seen.commands.filter(one => one.startsWith('event wake ')).map(one => JSON.parse(one.slice('event wake '.length)) as unknown)
  return { seen, probe, mention, hints, sends, wakes, clock: mock.clock(on) }
}

// Seen live (2026-12-30): a wake sent into a member's turn made the host drop the calls of that step, ten in one run.
test('a running worker is hinted of its mention, and woken only for what is unread a minute later', async ($, on) => {
  const { sends, wakes, mention, hints, clock } = mentionRun(on, 'worker')
  await settle(clock, $)
  mention()
  await clock.advance(2000)
  expect(await hints($)).toEqual(['2'])
  await clock.advance(56_000)
  expect(sends).toEqual([])
  await clock.advance(4000)
  expect(sends).toHaveLength(1)
  expect(sends[0]).toContain('New board mentions through #2.')
  // sent into a turn all the same: the log says so
  expect(wakes()).toEqual([{ member: 'probe', trigger: 'mention', source: '#2', busy: true }])
  expect(await hints($)).toEqual([])
})

test('a running worker that reads its mention inside the minute is sent no wake', async ($, on) => {
  const { sends, probe, mention, clock } = mentionRun(on, 'worker')
  await settle(clock, $)
  mention()
  await clock.advance(2000)
  probe.read = 2
  await clock.advance(70_000)
  expect(sends).toEqual([])
})

test('a worker at rest is woken for its mention at once, and the log does not call it busy', async ($, on) => {
  const { sends, wakes, probe, mention, clock } = mentionRun(on, 'worker')
  probe.status = 'idle'
  await settle(clock, $)
  mention()
  await clock.advance(2000)
  expect(sends).toHaveLength(1)
  expect(wakes()).toEqual([{ member: 'probe', trigger: 'mention', source: '#2' }])
})

test('a running specialist is hinted once per mention, and the coordinator relays only what is unread a minute after the first', async ($, on) => {
  const { seen, mention, hints, clock } = mentionRun(on)
  await settle(clock, $)
  expect(await hints($)).toEqual([])
  mention()
  await clock.advance(2000)
  expect(await hints($)).toEqual(['2'])
  await clock.advance(40_000)
  expect(await hints($)).toEqual([])
  // a newer mention is hinted too, and does not start the minute again
  mention()
  await clock.advance(2000)
  expect(await hints($)).toEqual(['3'])
  await clock.advance(16_000)
  expect(seen.prompts).toEqual([])
  await clock.advance(2000)
  expect(seen.prompts).toHaveLength(1)
  expect(seen.prompts[0]).toContain(wakeMessage(3))
  // one that comes after the relay is relayed at once, with neither a new minute nor a hint
  mention()
  await clock.advance(14_000)
  expect(seen.prompts).toHaveLength(2)
  expect(seen.prompts[1]).toContain(wakeMessage(4))
  expect(await hints($)).toEqual([])
})

test('a running specialist that reads its mention costs no relay, and its next mention has a minute of its own', async ($, on) => {
  const { seen, probe, mention, hints, clock } = mentionRun(on)
  await settle(clock, $)
  mention()
  await clock.advance(2000)
  probe.read = 2
  await clock.advance(70_000)
  expect(seen.prompts).toEqual([])
  // the entry went with the read: nothing is left to hint
  expect(await hints($)).toEqual([])
  mention()
  await clock.advance(58_000)
  expect(seen.prompts).toEqual([])
  expect(await hints($)).toEqual(['3'])
  await clock.advance(4000)
  expect(seen.prompts).toHaveLength(1)
})

test('a mention that arrives between a read and the next poll has a minute of its own', async ($, on) => {
  const { seen, probe, mention, hints, clock } = mentionRun(on)
  await settle(clock, $)
  mention()
  await clock.advance(58_000)
  // read and mentioned again inside one poll interval: no poll sees the board with nothing owed
  probe.read = 2
  mention()
  await clock.advance(6000)
  expect(seen.prompts).toEqual([])
  expect(await hints($)).toEqual(['3'])
  await clock.advance(58_000)
  expect(seen.prompts).toHaveLength(1)
})

test('a held mention its specialist read without a hint is not hinted after a later relay', async ($, on) => {
  const { seen, probe, mention, hints, clock } = mentionRun(on)
  await settle(clock, $)
  mention()
  await clock.advance(2000)
  // read through the board tool, whose result carries no hint, then idle when the next mention comes
  probe.read = 2
  probe.status = 'idle'
  mention()
  await clock.advance(2000)
  expect(seen.prompts).toHaveLength(1)
  probe.status = 'running'
  expect(await hints($)).toEqual([])
})

for (const status of ['idle', undefined]) {
  test(`a held mention is relayed at once when its specialist is ${status ?? 'no longer listed'}, and no hint follows`, async ($, on) => {
    const { seen, probe, mention, hints, clock } = mentionRun(on)
    await settle(clock, $)
    mention()
    await clock.advance(2000)
    expect(seen.prompts).toEqual([])
    probe.status = status
    await clock.advance(2000)
    expect(seen.prompts).toHaveLength(1)
    expect(seen.prompts[0]).toContain(wakeMessage(2))
    probe.status = 'running'
    expect(await hints($)).toEqual([])
    await clock.advance(2000)
    expect(await hints($)).toEqual([])
  })
}

test('a new session on the run starts a held mention\'s minute and its hint again', async ($, on) => {
  const { seen, mention, hints, clock } = mentionRun(on)
  await settle(clock, $)
  mention()
  await clock.advance(2000)
  expect(await hints($)).toEqual(['2'])
  await clock.advance(40_000)
  await settle(clock, $)
  expect(await hints($)).toEqual(['2'])
  await clock.advance(40_000)
  expect(seen.prompts).toEqual([])
})

test('a poll during /clear does not look the next session\'s run up under the old session', async ($, on) => {
  let session = 'old-session'
  const clock = mock.clock(on)
  const { answer } = owning(on, {
    board: () => '', roster: () => ROSTER, session: () => session,
    end: async () => {
      await clock.advance(2000)  // a poll falls inside the end
      session = 'new-session'
    },
  })
  const lookups: string[] = []
  on('agent.list', () => ({ value: [] }))
  on('process.run', (_, e) => {
    if (e.argv[3] === 'restore') lookups.push(session)
    return answer('')
  })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  lookups.length = 0
  await $.session.end({ reason: 'clear', sessionId: 'old-session', resume: { id: 'old-session' } })
  expect(lookups).toEqual([])
  await clock.advance(2000)
  expect(lookups).toEqual(['new-session'])
})

test('each model step is charged once, a spent budget stops members mid-turn and not the coordinator, and a closed run is charged nothing', async ($, on) => {
  const state = {
    title: 'Demo swarm', limits: { budget: '1000' }, closed: false, paused: undefined as string | undefined,
    usage: { tokens: {} as Record<string, number> },
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 } },
  }
  const { seen, answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }, { agent: 'parser', to: ['coordinator'], text: '@coordinator which file?' }),
    roster: () => JSON.stringify(state),
  })
  const clock = mock.clock(on)
  const charged = new Set<string>()
  let isSlow = false
  let heard: 'yes' | 'no' | 'before' = 'yes'
  const taken = new Set<string>()
  on('process.run', async (_, e) => {
    const stdout = board(e)
    if (e.argv[3] !== 'account') return answer(stdout)
    if (heard === 'no') return { value: { exitCode: 1, stdout: '', stderr: 'board unreadable', isStdoutTruncated: false, isStderrTruncated: false } }
    const [turn = '', actor = '', count] = e.argv.slice(4)
    if (heard === 'before') taken.add(turn)
    // a report the board holds already: nothing more is taken for it, now or later
    if (taken.has(turn)) return answer(JSON.stringify({ title: state.title, total: 0, budget: 1000, paused: false, accepted: 0 }))
    if (isSlow) await clock.advance(2000)  // a poll falls between the turn's end and its usage reaching the board
    if (!charged.has(turn)) state.usage.tokens[actor] = (state.usage.tokens[actor] ?? 0) + Number(count)
    charged.add(turn)
    const total = Object.values(state.usage.tokens).reduce((sum, value) => sum + value, 0)
    const paused = !state.paused && total >= 1000
    if (paused) state.paused = 'token budget of 1000 spent'
    return answer(JSON.stringify({ title: state.title, total, budget: 1000, paused }))
  })
  on('agent.list', () => ({ value: [agent('a1', 'parser')] as never }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'started' }))
  on('tool.call', () => ({ result: {} }))
  const usage = (fresh: number, cached = 0) => ({ model: 'm', input_tokens: fresh, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: cached })
  let answered = usage(0)
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: answered }
  })
  const step = async (index: number, spent: ReturnType<typeof usage>, agentId?: string) => {
    answered = spent
    for await (const _ of $.turn.step({ turnId: 'm', index, model: 'm', messageCount: 1, ...(agentId && { agentId }) })) { /* no chunks */ }
    await clock.advance(1)
  }
  const accounts = () => seen.commands.filter(command => command.startsWith('account'))
  const total = () => Object.values(state.usage.tokens).reduce((sum, value) => sum + value, 0)
  const done = { answer: '', durationMs: 1, isAborted: false, reason: 'answer' } as const

  await drives($)
  await clock.advance(14000)  // the coordinator is mid-turn, so its unread mention is not prompted

  // a step is charged as it answers, cached reads at a tenth, and never twice; the turn's end adds only what no step reported
  await step(0, usage(300, 1000), 'a1')
  expect(total()).toBe(400)
  await step(0, usage(300, 1000), 'a1')
  await $.turn.complete({ ...done, turnId: 'm', agentId: 'a1', usage: usage(300, 1000) })
  await $.turn.complete({ ...done, turnId: 'm', agentId: 'a1', usage: usage(300, 1000) })
  expect([total(), accounts().length]).toEqual([400, 1])
  await $.turn.complete({ ...done, turnId: 'm', agentId: 'a1', usage: usage(350, 1000) })
  expect([total(), accounts().length]).toEqual([450, 2])
  // the end's first report carries the context the member last held, the model the host named, and the end's mark
  expect(accounts()[1]).toMatch(/,1300 m end=1$/)
  // a step the board did not answer for is sent again at a turn's end; told then that it was taken before (0), it is
  // settled, not sent again at every later end
  heard = 'no'
  answered = usage(40)
  for await (const _ of $.turn.step({ turnId: 'r', index: 0, model: 'm', messageCount: 1, agentId: 'a1' })) { /* no chunks */ }
  await clock.advance(1)
  heard = 'before'
  await $.turn.complete({ ...done, turnId: 'r', agentId: 'a1', usage: usage(40) })
  await $.turn.complete({ ...done, turnId: 'r2', agentId: 'a1' })
  heard = 'yes'
  const sent = accounts().length
  for (const turnId of ['r3', 'r4', 'r5']) await $.turn.complete({ ...done, turnId, agentId: 'a1' })
  expect([taken.size > 0, accounts().length]).toEqual([true, sent])
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'a1' })).deny).toBeUndefined()

  // the coordinator's last step crosses the budget: until that is on the board its turn is not over, so no poll
  // prompts it on the roster as it was; and a pause prompt that does not land is told to the person
  isSlow = seen.isDeaf = true
  answered = usage(600)
  for await (const _ of $.turn.step({ turnId: 'c', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await $.turn.complete({ ...done, turnId: 'c', usage: usage(600) })
  isSlow = seen.isDeaf = false
  expect(total()).toBe(1050)
  expect(seen.prompts.map(text => text.split('\n')[0])).toEqual(['Swarm: Run paused at token budget'])
  expect(seen.toasts.join(' ')).toContain('the coordinator could not be told')
  // a prompt that did not land woke nobody, so no wake is logged for it
  expect(seen.commands.filter(command => command.startsWith('event wake '))).toEqual([])

  // the member's next tool call is refused, on the board tool too; the coordinator and other agents go on
  const refused = await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'a1' })
  expect(refused.deny).toMatch(/run is paused \(token budget of 1k spent\).*end your turn now/)
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'a1' })).deny).toContain('run is paused')
  // its final report is asked for and never refused: a refused one is demanded again, each time at the member's full context
  expect(refused.deny).toContain('everything you have found so far')
  expect((await toolCall($, { tool: 'SubagentHandback', message: 'stopped at step 3', agentId: 'a1' } as unknown as ToolInput)).deny).toBeUndefined()
  // so is the board's ready action, the one call a pause leaves open: on the board a report needs no later wake to recover
  expect(refused.deny).toContain('which is taken while the run is paused')
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'found the cause in src/a.ts:3', agentId: 'a1' })).deny ?? '').not.toContain('paused')
  // and its revise, a report as much as the READY it corrects
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'revise', text: 'the cause is in src/a.ts:4', agentId: 'a1' })).deny ?? '').not.toContain('paused')
  // a partial report goes up as a post, which marks nothing ready
  // marked by its handback field, which the board reads to count it as the member's report
  expect(refused.deny).toContain('with handback true (--handback in a board command)')
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'post', text: '@coordinator half done', ask: false, handback: true, agentId: 'a1' })).deny).toBeUndefined()
  expect(seen.commands).toContain('post parser --no-ask --handback')
  // the field is a post's alone, and the coordinator has no hand-back
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'done', ask: false, handback: true, agentId: 'a1' })).deny).toContain('belongs to the post action')
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'post', text: 'x', ask: false, handback: true })).deny).toContain('not handback')
  // the same report through Bash is let through too, but only a command that is nothing else
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" ready a "found it"`, agentId: 'a1' })).deny ?? '').not.toContain('paused')
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" ready a "found it" && make`, agentId: 'a1' })).deny).toContain('run is paused')
  // a report whose input is a quoted heredoc, a verdict's JSON object included, is still nothing else
  for (const action of ['ready', 'verdict']) {
    const typed = `python3 /p/board.py "${OWNED}" ${action} a <<'EOF'\n{"outcome": "blocked", "note": "npm test: $HOME has no Node > 18"}\nEOF`
    expect((await toolCall($, { tool: 'Bash', command: typed, agentId: 'a1' })).deny ?? '', action).not.toContain('paused')
  }
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" status` })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'outsider' })).deny).toBeUndefined()
  // a resume with a raised budget lets it through again
  state.paused = undefined
  state.limits.budget = '5000'
  await clock.advance(2000)
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'a1' })).deny).toBeUndefined()

  // once the run is closed, later turns are not charged to it, its members are still refused by name, and it is no longer owned
  state.closed = true
  const before = accounts().length
  await $.turn.complete({ ...done, turnId: 'after', usage: usage(500) })
  await step(0, usage(500))
  expect(accounts().length).toBe(before)
  const again = await $.agent.spawn({
    tool_use_id: 'fixture', prompt: 'Use the board.', description: '@parser: once more', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect(again.deny).toContain('is closed')
  const binds = () => seen.commands.filter(command => command.startsWith('bind')).length
  expect(binds()).toBe(1)
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  expect(binds()).toBe(2)
})

test('what a turn spent before it bound its run is reported apart, and the step that bound it as the step it is', async ($, on) => {
  // Seen live: nine planning requests, 322,897 tokens, fell to the end of the turn that made the run and into its budget.
  const { seen, board, answer } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: [], text: 'plan' }),
    roster: () => JSON.stringify({ title: 'Demo swarm', usage: { tokens: {} }, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }),
  })
  const clock = mock.clock(on)
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] !== 'account') return answer(stdout)
    const isBefore = e.argv.includes('apart=before')
    return answer(JSON.stringify({ title: 'Demo swarm', total: 0, budget: 0, paused: false, accepted: Number(e.argv[6]), ...(isBefore && { apart: 'before' }) }))
  })
  on('tool.call', () => ({ result: {} }))
  let fresh = 0
  const used = () => ({ model: 'm', input_tokens: fresh, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 })
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: used() }
  })
  const step = async (index: number, tokens: number) => {
    fresh = tokens
    for await (const _ of $.turn.step({ turnId: 't', index, model: 'm', messageCount: 1 })) { /* no chunks */ }
    await clock.advance(1)
  }
  // [actor, tokens, wake, whether it is marked as spent before the run]
  const charges = () => seen.commands.filter(command => command.startsWith('account')).map(command => command.split(' '))
    .map(([, , actor, tokens, detail = '', ...rest]) => [actor, tokens, detail.split(':')[0], rest.includes('apart=before')])
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await $.turn.start({ text: 'plan it', turnId: 't' })
  await step(0, 5000)
  await step(1, 7000)
  await step(2, 300)  // its answer calls the board: this request is the run's first
  expect(charges()).toEqual([])
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  await step(3, 40)
  fresh = 12_340
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 't', usage: used() })
  await clock.advance(1)
  expect(charges()).toEqual([
    ['coordinator', '40', 'user', false], ['coordinator', '12000', 'user', true], ['coordinator', '300', 'user', false],
  ])
  const turn = seen.commands.filter(command => command.startsWith('event coordinator-turn')).at(-1) ?? ''
  expect(turn).toContain('"charged":340')
})

test('a turn\'s end whose write failed is charged in full when it is reported again, under the same report', async ($, on) => {
  const run = await nearBudget($, on)
  const ten = { model: 'm', input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  await $.turn.complete({ ...ends, turnId: 'r', usage: ten })
  expect([run.state.usage.tokens.coordinator, run.failed.length]).toEqual([95, 1])
  run.isFailing = false
  await $.turn.complete({ ...ends, turnId: 'r', usage: ten })
  expect(['retried total', run.state.usage.tokens.coordinator]).toEqual(['retried total', 105])
  expect(['retried pause', run.state.paused]).toEqual(['retried pause', 'token budget of 100 spent'])
  expect(['replayed charge', run.landed]).toEqual(['replayed charge', run.failed])
  expect(run.seen.prompts.map(text => text.split('\n')[0])).toEqual(['Swarm: Run paused at token budget'])
  // once it landed, a further report adds nothing
  await $.turn.complete({ ...ends, turnId: 'r', usage: ten })
  expect([run.state.usage.tokens.coordinator, run.landed.length]).toEqual([105, 1])
})

test('an advisor charge whose response was lost is not charged again under the next step\'s report', async ($, on) => {
  const state = {
    title: 'Demo swarm', usage: { tokens: {} as Record<string, number>, detail: {} as Record<string, Record<string, number[]>> },
    members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 } },
  }
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  const clock = mock.clock(on)
  const advisorCharges: number[] = []
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] !== 'account') return answer(stdout)
    const [actor, amount, detail] = [e.argv[5] ?? '', Number(e.argv[6]), e.argv[7] ?? '']
    state.usage.tokens[actor] = (state.usage.tokens[actor] ?? 0) + amount
    if (!detail.startsWith('advisor:')) return answer(JSON.stringify({ title: state.title, total: 0, budget: 0, paused: false }))
    // The board saves the charge, as board.py does, and the hook never hears: the first response is lost.
    const row = ((state.usage.detail[actor] ??= {}).advisor ??= [0, 0, 0, 0, 0])
    const counts = detail.slice('advisor:'.length).split(',').map(Number)
    row[0]! += 1
    counts.forEach((count, index) => { row[index + 1]! += count })
    advisorCharges.push(amount)
    return advisorCharges.length === 1 ? { value: { ...answer('').value, exitCode: 1 } }
      : answer(JSON.stringify({ title: state.title, total: 0, budget: 0, paused: false }))
  })
  let advisorModel = 'opus'
  let fableInput = 0
  on('settings.read', () => ({ value: { advisorModel } }))
  let advisorInput = 0
  on('agent.list', () => ({ value: [{
    id: 'a1', description: '@parser', type: 'swarm:worker', status: 'running',
    usage: [{ model: 'claude-opus-5-6', input_tokens: advisorInput, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 },
      { model: 'claude-fable-5-2', input_tokens: fableInput }],
  }] as never }))
  on('tool.call', () => ({ result: {} }))
  let consulted = true
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const,
      serverToolUses: consulted ? [{ name: 'advisor', startedAt: 0, endedAt: 1000 }] : [],
      usage: { model: 'claude-sonnet-5-6', input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } } as never
  })
  const step = async (index: number) => {
    for await (const _ of $.turn.step({ turnId: 'member-turn', index, model: 'claude-sonnet-5-6', messageCount: 1, agentId: 'a1' })) { /* no chunks */ }
    await clock.advance(1)
  }
  await drives($)
  await clock.advance(2000)
  // The first steps find the agent's run and what the roster holds of its advisor: nothing yet.
  await step(0)
  await step(1)
  expect(advisorCharges).toEqual([])
  advisorInput = 100
  await step(2)
  expect(advisorCharges.length).toBe(1)
  consulted = false  // the agent's advisor total is the same from here on: nothing new was spent
  await step(3)
  await step(4)
  expect(advisorCharges).toEqual([advisorCharges[0]!])
  // What it spends after that is charged, and only that.
  advisorInput = 150
  await step(5)
  expect(advisorCharges).toEqual([advisorCharges[0]!, advisorCharges[0]! / 2])
  advisorModel = 'fable'
  fableInput = 20
  consulted = true
  await step(6)
  advisorInput += 15
  consulted = false
  await step(7)
  await step(8)
  expect(advisorCharges).toEqual([100, 50, 20, 15])
})

test('advisor tokens the roster already holds are not charged again by the first step after a reload', async ($, on) => {
  // sha256 of `swarm-agent:a1`, the name the board keeps the agent's usage under
  const actor = '94c9b65bf96c9e06c2d77853e988488aa7b2221c8e6aabaf673536e2855f3b09'
  const state = {
    title: 'Demo swarm', usage: { tokens: { [actor]: 100 }, detail: { [actor]: { advisor: [1, 100, 0, 0, 0] } } },
    members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 } },
  }
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  const clock = mock.clock(on)
  const advisorCharges: string[] = []
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] !== 'account') return answer(stdout)
    if ((e.argv[7] ?? '').startsWith('advisor:')) advisorCharges.push(e.argv[7]!)
    return answer(JSON.stringify({ title: state.title, total: 0, budget: 0, paused: false }))
  })
  on('settings.read', () => ({ value: { advisorModel: 'opus' } }))
  let advisorInput = 100
  on('agent.list', () => ({ value: [{
    id: 'a1', description: '@parser', type: 'swarm:worker', status: 'running',
    usage: [{ model: 'claude-opus-5-6', input_tokens: advisorInput, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }],
  }] as never }))
  on('tool.call', () => ({ result: {} }))
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const,
      serverToolUses: [{ name: 'advisor', startedAt: 0, endedAt: 1000 }],
      usage: { model: 'claude-sonnet-5-6', input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } } as never
  })
  const step = async (index: number) => {
    for await (const _ of $.turn.step({ turnId: 'member-turn', index, model: 'claude-sonnet-5-6', messageCount: 1, agentId: 'a1' })) { /* no chunks */ }
    await clock.advance(1)
  }
  await drives($)
  await clock.advance(2000)
  // The hooks remember no charge and know no run for the agent yet: the roster says what was taken.
  await step(0)
  expect(advisorCharges).toEqual([])
  advisorInput = 130
  await step(1)
  expect(advisorCharges).toEqual(['advisor:30,0,0,0'])
})

test('losing the response to an END charge preserves its amount when a step and a revised total arrive', async ($, on) => {
  const { answer, board } = owning(on, { board: () => '', roster: () => ROSTER })
  const usage = (input_tokens: number) => ({ model: 'm', input_tokens, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 })
  const attempts: number[] = []
  const persisted = new Map<string, number>()
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'account') return answer(board(e))
    const id = e.argv[4]!
    const requested = Number(e.argv[6])
    attempts.push(requested)
    if (attempts.length >= 3 && !persisted.has(id)) persisted.set(id, requested)
    if (attempts.length <= 3) return { value: { ...answer('').value, exitCode: 1 } }
    return answer(JSON.stringify({ title: 'Demo swarm', accepted: persisted.get(id), total: 0, budget: 0, paused: false }))
  })
  idleHost(on)
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: usage(100) }
  })
  mock.clock(on)
  await drives($)
  for await (const _ of $.turn.step({ turnId: 'lost-end', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await $.turn.complete({ ...ends, turnId: 'lost-end', usage: usage(250) })
  expect(attempts).toEqual([100, 100, 150])
  await $.turn.complete({ ...ends, turnId: 'lost-end', usage: usage(260) })
  await $.turn.complete({ ...ends, turnId: 'lost-end', usage: usage(260) })
  expect(attempts).toEqual([100, 100, 150, 100, 150, 10])
  expect([...persisted.values()]).toEqual([150, 100, 10])
})

test('a charge the board took neither at its step nor at its turn\'s end is charged when a later turn ends', async ($, on) => {
  const run = await nearBudget($, on)
  for await (const _ of $.turn.step({ turnId: 's', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await run.clock.advance(1)
  await $.turn.complete({ ...ends, turnId: 's' })
  expect([run.state.usage.tokens.coordinator, run.failed.length]).toEqual([95, 2])
  run.isFailing = false
  await $.turn.complete({ ...ends, turnId: 't', usage: { model: 'm', input_tokens: 1, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  expect([run.state.usage.tokens.coordinator, run.state.paused]).toEqual([106, 'token budget of 100 spent'])
  expect(run.landed).toContain(run.failed[0])
})

test('a turn that reported only its end, and whose charge the board did not take, is charged when a later turn ends', async ($, on) => {
  const run = await nearBudget($, on)
  const spent = (input_tokens: number) => ({ model: 'm', input_tokens, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 })
  await $.turn.complete({ ...ends, turnId: 'r', usage: spent(10) })
  expect([run.state.usage.tokens.coordinator, run.failed.length]).toEqual([95, 1])
  run.isFailing = false
  await $.turn.complete({ ...ends, turnId: 't', usage: spent(1) })
  expect([run.state.usage.tokens.coordinator, run.landed]).toEqual([106, [expect.any(String), run.failed[0]]])
})

test('a step whose write failed is charged at its turn\'s end under its own report, though the end carries no usage', async ($, on) => {
  const run = await nearBudget($, on)
  for await (const _ of $.turn.step({ turnId: 's', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await run.clock.advance(1)
  expect([run.state.usage.tokens.coordinator, run.failed.length]).toEqual([95, 1])
  run.isFailing = false
  await $.turn.complete({ ...ends, turnId: 's' })
  expect(['retried total', run.state.usage.tokens.coordinator]).toEqual(['retried total', 105])
  expect(['retried pause', run.state.paused]).toEqual(['retried pause', 'token budget of 100 spent'])
  expect(['replayed charge', run.landed]).toEqual(['replayed charge', run.failed])
  expect(run.seen.prompts.map(text => text.split('\n')[0])).toEqual(['Swarm: Run paused at token budget'])
})

test('a step\'s charge names the tools called before it, with their calls and result sizes', async ($, on) => {
  const roster = JSON.stringify({ title: 'Demo swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } })
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => roster })
  on('process.run', (_, e) => {
    const stdout = board(e) // records the command
    return answer(e.argv[3] === 'account' ? JSON.stringify({ title: 'Demo swarm', total: 0, budget: 0, paused: false }) : stdout)
  })
  on('agent.list', () => ({ value: [] }))
  on('tool.call', (_, e) => ({ result: { stdout: e.tool === 'Bash' && String(e.command).includes(' init ') ? `${OWNED}\n` : 'ok' } as never }))
  mock.clock(on)
  const spent = { model: 'm', input_tokens: 250, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: spent }
  })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  for await (const _ of $.turn.step({ turnId: 'work', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /project/.swarm/demo init "Demo swarm"' })
  await toolCall($, { tool: 'Bash', command: 'ls /tmp' })
  for await (const _ of $.turn.step({ turnId: 'work', index: 1, model: 'm', messageCount: 2 })) { /* no chunks */ }
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'work', usage: spent })
  const tools = seen.commands.filter(command => command.startsWith('account')).flatMap(command => command.split(' ').filter(word => word.startsWith('tools=')))
  // Two Bash calls came before the second step: its charge carries them, name, calls and bytes, and nothing of what they ran.
  expect(tools.map(word => word.split(':').slice(0, 2).join(':'))).toEqual(['tools=Bash:2'])
  expect(Number(tools[0]?.split(':')[2]) > 0).toBe(true)
})

test('the run is bound from its first planning command, and only a real read of its board answers its mentions', async ($, on) => {
  const roster = JSON.stringify({ title: 'Demo swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 } } })
  const { seen, answer, board } = owning(on, { board: () => posts({ agent: 'parser', to: ['coordinator'], text: '@coordinator which file?' }), roster: () => roster })
  on('process.run', (_, e) => {
    const stdout = board(e)
    return answer(e.argv[3] === 'account' ? JSON.stringify({ title: 'Demo swarm', total: 0, budget: 0, paused: false }) : stdout)
  })
  on('agent.list', () => ({ value: [] }))
  on('tool.call', (_, e) => ({ result: { stdout: e.tool === 'Bash' && String(e.command).includes(' init ') ? `${OWNED}\n` : '' } as never }))
  const clock = mock.clock(on)
  const binds = () => seen.commands.filter(command => command.startsWith('bind')).length
  const bash = (command: string) => toolCall($, { tool: 'Bash', command })

  // planning done before the run is bound is charged to it at the turn's end: no step's usage is lost on the way
  let spent = { model: 'm', input_tokens: 250, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: spent }
  })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  for await (const _ of $.turn.step({ turnId: 'plan', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await bash('python3 /p/board.py /project/.swarm/demo init "Demo swarm"')
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'plan', usage: spent })
  expect(seen.commands.filter(command => command.startsWith('account')).map(command => command.split(' ')[3])).toEqual(['250'])
  // The same charge carries what it spent before weighting, what started the turn (here, the user) and, as a member's
  // does, what the coordinator's conversation now holds. Seen live: every coordinator step line said `"held": null`.
  expect(seen.commands.filter(command => command.startsWith('account')).map(command => command.split(' ')[4])).toEqual(['user:250,0,0,0,250'])
  // A turn that a member's report starts is the member's wake, not the user's.
  await $.prompt.submit({ text: 'Another Claude session sent a message:\n<agent-message from="a1">\nthe build broke in src/shared</agent-message>', origin: { kind: 'peer' }, wait: false })
  await $.turn.start({ turnId: 'woken', prompt: '' } as never)
  for await (const _ of $.turn.step({ turnId: 'woken', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'woken', usage: spent })
  expect(seen.commands.filter(command => command.startsWith('account')).map(command => command.split(' ')[4]?.split(':')[0])).toEqual(['user', 'member'])
  // the turn's own line names that wake and what the board took for it, as its account command charged
  await clock.advance(0)
  const woken = seen.commands.filter(command => command.startsWith('event coordinator-turn ')).map(command => JSON.parse(command.slice('event coordinator-turn '.length)) as Record<string, unknown>).find(turn => turn.turn === 'woken')
  // the member-woken turn's is the last account command, its amount the third word after the action
  const charge = Number(seen.commands.filter(command => command.startsWith('account')).at(-1)?.split(' ')[3])
  expect([woken?.wake, woken?.source, charge > 0, woken?.charged]).toEqual(['member', 'turn-end:@parser', true, charge])

  for (const [index, command] of [
    'python3 /p/board.py /project/.swarm/demo init "Demo swarm"',
    `python3 /p/board.py "${OWNED}" member parser role=worker`,
    `python3 /p/board.py "${OWNED}" plan`,
    `python3 /p/board.py "${OWNED}" read @coordinator`,
  ].entries()) {
    seen.restore = ''  // each start is a conversation that owns nothing yet
    seen.commands.length = 0
    await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
    await bash(`python3 /p/board.py "${OWNED}" status`)
    await bash(command)
    expect([index, binds()]).toEqual([index, 1])
  }
  // owning it, a board command that only reads another run does not move the conversation there
  await bash('python3 /p/board.py /project/.swarm/other-20261117-090000 plan')
  expect(binds()).toBe(1)

  await clock.advance(2000)
  // a read is never told to read, however it names the run; the words in a commit message are no read, so the
  // mention is still owed, and told
  expect((await bash('python3 /p/board.py "$RUN" read coordinator')).context).toBeUndefined()
  const committed = await bash('git log --oneline -n 1 --grep="read coordinator notes"')
  expect(committed.context?.join(' ')).toContain('addresses you from #1')

  // a turn still stepping while hundreds of others come and go is charged once, not again at its end
  seen.commands.length = 0
  const step = async (turnId: string, index: number) => {
    for await (const _ of $.turn.step({ turnId, index, model: 'm', messageCount: 1 })) { /* no chunks */ }
  }
  spent = { ...spent, input_tokens: 100 }
  await step('long', 0)
  for (let other = 0; other < 256; other++) await step(`other-${other}`, 0)
  await step('long', 1)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'long', usage: { ...spent, input_tokens: 200 } })
  const charged = seen.commands.filter(command => command.startsWith('account')).map(command => Number(command.split(' ')[3]))
  expect(charged.reduce((sum, count) => sum + count, 0)).toBe(100 * 258)
})

test('a bind still waiting for the board when /clear fires does not bring the old run back', async ($, on) => {
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => ROSTER })
  let isClearing = false
  on('process.run', async (_, e) => {
    const stdout = board(e)
    if (e.argv[3] === 'bind' && isClearing) {
      isClearing = false
      await $.session.end({ reason: 'clear', sessionId: 's', resume: { id: 's' } })
      seen.restore = ''  // the new session has saved no run
    }
    return answer(stdout)
  })
  idleHost(on)
  mock.clock(on)
  const read = () => toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  const binds = () => seen.commands.filter(command => command.startsWith('bind')).length
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  isClearing = true
  await read()
  expect(binds()).toBe(1)
  // the conversation that follows /clear owns nothing until it binds for itself
  await read()
  expect(binds()).toBe(2)
})

test('a delayed restoration cannot take ownership from a newer binding', async ($, on) => {
  const restoration = gate()
  const previous = '/project/.swarm/previous-20261122-100000'
  const { answer, board } = owning(on, { board: () => '', roster: () => ROSTER })
  const placed: string[] = []
  const killed: string[] = []
  on('ui.place', (_, e) => { placed.push(e.id); return { value: { isPlaced: true, requestId: e.id } } })
  on('process.run', async (_, e) => {
    if (e.argv[3] === 'restore') {
      await restoration.wait()
      return answer(previous)
    }
    if (e.argv[3] === 'kill') {
      killed.push(e.argv[2]!)
      return answer('already closed\n')
    }
    return answer(board(e))
  })
  idleHost(on)
  mock.clock(on)
  const starting = $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await restoration.held
  try {
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
    expect(placed).toHaveLength(1)
  } finally {
    restoration.open()
  }
  await starting
  expect(placed).toHaveLength(1)
  await killCommand($)
  expect(killed).toEqual([OWNED])
})

test('the pane pauses, resumes and answers attention items on the board itself, only for the run this conversation drives', async ($, on) => {
  const state = {
    title: 'Demo swarm', limits: { budget: '1000' }, closed: false, paused: undefined as string | undefined,
    usage: { tokens: { coordinator: 0 } },
    members: { coordinator: { role: 'coordinator', last_read_seq: 2 }, parser: { role: 'worker', id: 'a1', last_read_seq: 2 } },
  }
  const item = (kind: string, text: string) => ({ kind, member: kind === 'paused' ? 'coordinator' : 'parser', seq: kind === 'paused' ? 0 : 2, text })
  const report = {
    items: [
      item('paused', 'The run is paused: token budget of 1000 spent'), item('ignored', '@parser was woken 3 times'),
      item('review', '@parser posted a finding'), item('rework', '@parser has 2 NOT PASSED in a row'),
      item('spend', '@parser used more than half the tokens'), item('mystery', 'a kind from a newer board'),
      item('unreachable', '@parser could not be woken after 3 attempts'),
    ],
    members: {},
  }
  const { seen, answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }, { agent: 'parser', to: ['coordinator'], text: '@coordinator FINDING' }),
    roster: () => JSON.stringify(state),
  })
  let refusal = ''
  on('process.run', (_, e) => {
    const stdout = board(e)
    const [action, ...rest] = e.argv.slice(3)
    if (refusal && action === 'resume') return { value: { exitCode: 1, stdout: '', stderr: `${refusal}\n`, isStdoutTruncated: false, isStderrTruncated: false } }
    if (action === 'pause') state.paused = rest.join(' ')
    if (action === 'resume') state.paused = undefined
    // As the board: `budget=+N` adds to the budget saved now.
    const asked = rest.find(arg => arg.startsWith('budget='))?.slice('budget='.length)
    if (action === 'limit' && asked !== undefined) state.limits.budget = asked.startsWith('+') ? String(Number(state.limits.budget) + Number(asked.slice(1))) : asked
    return answer(action === 'attention' ? JSON.stringify(report) : stdout)
  })
  idleHost(on, agent('a1', 'parser', 'idle'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const ran = () => seen.commands.filter(command => /^(pause|resume|limit|retry)\b/.test(command))

  // the header toggle runs the board's own pause and resume, and the pane shows the result at once
  await ui.press({ key: 'run-pause' })
  expect(ran()).toEqual(['pause the user paused it from the pane'])
  expect((await ui.find({ key: 'needs-you' }))?.text).toStartWith('PAUSED')
  expect((await ui.find({ key: 'run-pause' }))?.text).toBe('Resume run')
  // a command the board refuses is told in the person's words: the board's are the coordinator's
  refusal = 'token budget spent (1200 of 1000), so the run stays paused. Ask the user for a higher budget; once they name a figure, run limit --raise budget=<tokens>, then resume'
  await ui.press({ key: 'run-pause' })
  expect(seen.toasts).toEqual(['The run could not be resumed. Ask the coordinator why.'])
  refusal = ''
  await ui.press({ key: 'run-pause' })
  expect(ran().at(-1)).toBe('resume')
  expect((await ui.find({ key: 'run-pause' }))?.text).toBe('Pause run')

  // each attention kind draws, a new or unknown one too, with the action it has
  state.usage.tokens.coordinator = 1200
  state.paused = 'token budget of 1000 spent'
  await clock.advance(2000)
  await ui.press({ key: 'tab-attention' })
  for (const label of [/^PAUSED$/, /^NOT READING$/, /^FINDING TO REVIEW$/, /^REWORK$/, /^HIGH SPEND$/, /^MYSTERY$/]) expect(await ui.find({ type: 'Text', text: label })).toBeDefined()
  seen.commands.length = 0
  await ui.press({ key: 'attention-budget-paused-coordinator-0' })
  // an increment the board adds under its lock, and a resume that lifts only the budget's pause
  expect(ran()).toEqual(['limit --raise budget=+500000', 'resume --budget'])
  expect(state.limits.budget).toBe('501000')
  // still over after the raise: the board refuses the resume, and the pane says by how much
  state.usage.tokens.coordinator = 1_200_000
  state.paused = 'token budget of 501000 spent'
  await clock.advance(2000)
  refusal = 'token budget spent (1200000 of 1001000), so the run stays paused. Ask the user for a higher budget; once they name a figure, run limit --raise budget=<tokens>, then resume'
  await ui.press({ key: 'attention-budget-paused-coordinator-0' })
  expect(seen.toasts.at(-1)).toBe('The budget is now 1.0M, but the run has used 1.2M: still over by 199k, so it stays paused.')
  // under its budget now, but paused for another reason too: the board's reason is told, and the pause stands
  refusal = 'the run is paused for another reason (user), which a budget raise does not lift'
  await clock.advance(2000)
  await ui.press({ key: 'attention-budget-paused-coordinator-0' })
  expect(seen.toasts.at(-1)).toBe('The budget was raised, but nothing resumed: the run is paused for another reason too. Resume run continues it.')
  expect(state.paused).toBe('token budget of 501000 spent')
  refusal = ''
  await ui.press({ key: 'attention-retry-ignored-parser-2' })
  expect(ran().at(-1)).toBe('retry parser')
  expect(seen.prompts).toEqual([])
  await ui.press({ key: 'attention-review-review-parser-2' })
  expect(seen.prompts.at(-1)).toMatch(/^Swarm: Review @parser's finding\n.*show --post=2/)
  await ui.press({ key: 'attention-rework-rework-parser-2' })
  expect(seen.prompts.at(-1)).toMatch(/^Swarm: @parser keeps failing verification\n/)
  await ui.press({ key: 'attention-recover-unreachable-parser-2' })
  expect(seen.prompts.at(-1)).toMatch(/^Swarm: Recover @parser\n/)

  // a closed run shows its items without buttons (a run only looked at: the run switcher test)
  state.closed = true
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /^NOT READING$/ })).toBeDefined()
  for (const key of ['run-pause', 'run-budget', 'attention-budget-paused-coordinator-0', 'attention-retry-ignored-parser-2', 'attention-review-review-parser-2', 'attention-rework-rework-parser-2', 'attention-recover-unreachable-parser-2']) expect(await ui.find({ key })).toBeUndefined()
  await ui.unmount()
})

// The pane of a driven run whose coordinator is idle, one item in Attention. `wakeOf` runs the coordinator's next turn
// and answers what its event says woke it; `held.submit` holds the next prompts.
async function attentionPane($: Engine, on: On) {
  const held: { submit?: () => Promise<void> } = {}
  const { seen, answer, board } = owning(on, { board: () => BOARD, roster: () => ROSTER, submit: () => held.submit?.() })
  on('process.run', (_, e) => {
    const stdout = board(e)
    return answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [{ kind: 'spend', member: 'parser', seq: 2, text: '@parser used more than half the tokens' }], members: {} }) : stdout)
  })
  idleHost(on, agent('a1', 'parser'))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ ...ends, turnId: 'c0' })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const ask = async () => {
    await ui.press({ key: 'tab-attention' })
    await ui.press({ key: 'attention-ask-spend-parser-2' })
    await clock.advance(0)
  }
  const wakeOf = async (turnId: string, during?: () => Promise<void>) => {
    await $.turn.start({ text: '', turnId })
    await during?.()
    await $.turn.complete({ ...ends, turnId })
    await clock.advance(0)
    const line = seen.commands.findLast(command => command.startsWith('event coordinator-turn '))
    const { turn, wake, source } = JSON.parse(line?.slice('event coordinator-turn '.length) ?? '{}') as Record<string, string>
    return [turn, wake, source]
  }
  const memberEnds = () => $.prompt.submit({ text: 'Another Claude session sent a message:\n<agent-message from="a1">\nthe build broke</agent-message>', origin: { kind: 'peer' }, wait: false })
  return { seen, held, clock, ui, ask, wakeOf, memberEnds }
}

test('a turn an Attention button starts is logged as attention, one a board post or the person starts as the user\'s', async ($, on) => {
  const { seen, ui, ask, wakeOf, memberEnds } = await attentionPane($, on)
  await ask()
  expect(seen.prompts.at(-1)).toContain('Swarm: Needs your attention')
  expect(await wakeOf('t1')).toEqual(['t1', 'attention', ''])
  // the label is the one turn's, and a press mid-turn names no later one
  expect(await wakeOf('t2', ask)).toEqual(['t2', 'user', ''])
  expect(await wakeOf('t3')).toEqual(['t3', 'user', ''])
  // a wake already on its way keeps its name
  await memberEnds()
  await ask()
  expect(await wakeOf('t4')).toEqual(['t4', 'member', 'turn-end:@parser'])
  await ui.press({ key: 'tab-board' })
  await ui.input({ key: 'board-compose', text: 'Please also cover leap years' })
  expect(seen.prompts.at(-1)).toContain('The user posted to the board in your name')
  expect(await wakeOf('t5')).toEqual(['t5', 'user', ''])
  await ui.unmount()
})

test('an Attention request that is not taken names no turn, and takes no other wake\'s name with it', async ($, on) => {
  const { seen, held, clock, ui, ask, wakeOf, memberEnds } = await attentionPane($, on)
  seen.isDropped = true
  await ask()
  expect(seen.toasts).toEqual(['Could not send that request to the coordinator.'])
  expect(await wakeOf('t1')).toEqual(['t1', 'user', ''])
  // a second press that fails leaves the first one's turn its name
  seen.isDropped = false
  await ask()
  seen.isDropped = true
  await ask()
  expect(seen.toasts).toHaveLength(2)
  expect(await wakeOf('t2')).toEqual(['t2', 'attention', ''])
  // one refused only after its label was used up leaves the wake that came since alone
  seen.isDropped = false
  const late = gate()
  held.submit = late.wait
  await ask()
  await late.held
  held.submit = undefined
  await wakeOf('t3')
  await memberEnds()
  seen.isDropped = true
  late.open()
  await clock.advance(0)
  expect(seen.toasts).toHaveLength(3)
  expect(await wakeOf('t4')).toEqual(['t4', 'member', 'turn-end:@parser'])
  // nor a later request's label, the same word though it is
  seen.isDropped = false
  const stale = gate()
  held.submit = stale.wait
  await ask()
  await stale.held
  held.submit = undefined
  await wakeOf('t5')
  await ask()
  seen.isDropped = true
  stale.open()
  await clock.advance(0)
  expect(await wakeOf('t6')).toEqual(['t6', 'attention', ''])
  await ui.unmount()
})

test('the run switcher shows the project\'s other runs read-only and leaves the live run alone', async ($, on) => {
  const older = '/project/.swarm/older-20261101-090000'
  const reads: string[] = []
  const { seen, answer, board } = owning(on, {
    board: () => BOARD, roster: () => ROSTER,
    read: path => {
      reads.push(path)
      if (path.includes('/junk-')) throw new Error('no such file')
      // F23: a roster cut short between the live run and an older one does not end the walk to that one
      if (path === '/project/.swarm/broken-20261110-000000/members.json') return '{"title": "Bro'
      if (path === `${older}/members.json`) return JSON.stringify({ title: 'Older swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, scout: { role: 'worker', id: 'gone', last_read_seq: 1 } } })
      // open, unpaused, and its member owed a mention: live in every way but being this conversation's run
      if (path === `${older}/board.jsonl`) return posts({ agent: 'scout', to: ['coordinator'], text: '@coordinator the old report' }, { agent: 'coordinator', to: ['scout'], text: '@scout go on' })
      return undefined
    },
  })
  on('fs.list', () => ({
    value: ['archive', 'junk-20261001-000000', 'older-20261101-090000', 'broken-20261110-000000', OWNED.slice(OWNED.lastIndexOf('/') + 1), '.bindings']
      .map(name => ({ name, kind: 'dir', size: 0 })) as never,
  }))
  on('process.run', (_, e) => {
    const stdout = board(e)
    return answer(e.argv[3] === 'claim' ? 'a'.repeat(32) : stdout)
  })
  idleHost(on, agent('a1', 'parser', 'completed'), agent('gone', 'scout', 'completed'))
  const sends: string[] = []
  on('session.send', (_, e) => { sends.push(`${e.to}: ${e.text}`); return { isDelivered: true } })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /read-only/ })).toBeUndefined()

  await ui.press({ key: 'run-prev' })
  expect(await ui.find({ type: 'Text', text: /^Older swarm$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Not the live run · read-only$/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /the old report/ })).toBeDefined()
  expect(await ui.find({ key: 'run-pause' })).toBeUndefined()
  // every tab is there for it, and its graph never claims to be live
  await ui.press({ key: 'tab-members' })
  expect(await ui.find({ type: 'Text', text: /@scout/ })).toBeDefined()
  await ui.press({ key: 'tab-graph' })
  expect(await ui.find({ type: 'Text', text: /^Latest post$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Live$/ })).toBeUndefined()
  // an open run that is only looked at has a latest post, never a "live" to go to
  await ui.press({ key: 'replay-first' })
  expect(await ui.find({ type: 'Button', text: 'Latest' })).toBeDefined()
  expect(await ui.find({ type: 'Button', text: 'Go live' })).toBeUndefined()
  await ui.press({ key: 'replay-live' })
  await ui.press({ key: 'tab-board' })
  // it is read once: the poller, the wakes and the binding stay with the live run
  reads.length = 0
  seen.commands.length = 0
  await clock.advance(6000)
  expect(reads.filter(path => path.startsWith(older))).toEqual([])
  expect(reads.some(path => path.startsWith(OWNED))).toBe(true)
  expect(seen.commands.filter(command => command.startsWith('bind') || command.includes('scout'))).toEqual([])
  // the live run's member is woken meanwhile, the browsed run's is not
  expect(sends.length).toBeGreaterThan(0)
  expect(sends.every(send => send.includes('a1') && send.includes(`'${OWNED}' read parser`))).toBe(true)
  expect(await ui.find({ type: 'Text', text: /^Older swarm$/ })).toBeDefined()
  // the folder with no roster and `archive` are no runs: nothing lies further back, so the step back is no control
  expect(await ui.find({ type: 'Button', key: 'run-prev' })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^‹ Prev run$/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'run-next' })).toBeDefined()
  expect(seen.toasts).toEqual([])
  // one press back to the live run, by the button or by stepping forward onto it
  await ui.press({ key: 'run-live' })
  expect(await ui.find({ type: 'Text', text: /^Demo swarm$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /read-only/ })).toBeUndefined()
  // before the run list is read, both steps are offered
  expect(await ui.find({ type: 'Button', key: 'run-prev' })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'run-next' })).toBeDefined()
  await ui.press({ key: 'run-prev' })
  await ui.press({ key: 'run-next' })
  expect(await ui.find({ type: 'Text', text: /^Demo swarm$/ })).toBeDefined()
  // the live run is the newest: stepped onto, it offers the step back only
  expect(await ui.find({ type: 'Button', key: 'run-next' })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^Next run ›$/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'run-prev' })).toBeDefined()
  expect(seen.toasts).toEqual([])
  expect(seen.commands.filter(command => command.startsWith('bind')).length).toBe(0)
  await ui.unmount()
})

test('a pause nobody made in front of the coordinator is told to it once, and a teammate\'s address outlives a restart', async ($, on) => {
  const state = {
    title: 'Demo swarm', paused: undefined as string | undefined,
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, art: { role: 'worker', id: 'art@team', last_read_seq: 0 } },
  }
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    const stdout = board(e)
    const [action, ...rest] = e.argv.slice(3)
    if (action === 'pause') state.paused = rest.join(' ')
    if (action === 'resume') state.paused = undefined
    return answer(stdout)
  })
  // the address of a teammate met before the restart, as the plugin's store kept it
  const stored: Record<string, unknown> = { teammates: { a9: 'art@team' } }
  on('store.get', (_, e) => ({ value: stored[e.key] }))
  on('store.set', (_, e) => { stored[e.key] = e.value; return { value: undefined } })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  on('tool.call', (_, e) => {
    if (e.tool === 'Bash' && String(e.command).includes(' pause ')) state.paused = 'awaiting the user'
    return { result: {} }
  })
  const clock = mock.clock(on)
  const done = { answer: '', durationMs: 1, isAborted: false, reason: 'answer' } as const
  const bash = (command: string) => toolCall($, { tool: 'Bash', command })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await bash(`python3 /p/board.py "${OWNED}" read coordinator`)
  await $.turn.complete({ ...done, turnId: 'c1' })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })

  // the person's own pause from the pane, and the coordinator's own board command, are no news to it
  await ui.press({ key: 'run-pause' })
  await clock.advance(4000)
  await ui.press({ key: 'run-pause' })
  await clock.advance(4000)
  await bash(`python3 /p/board.py "${OWNED}" pause awaiting the user`)
  await $.turn.complete({ ...done, turnId: 'c2' })
  await clock.advance(4000)
  expect(state.paused).toBe('awaiting the user')
  state.paused = undefined
  await clock.advance(12000)
  expect(seen.prompts).toEqual([])

  // the board paused the run by itself: the idle coordinator is prompted, once
  state.paused = '@art failed verification 3 times in a row'
  await clock.advance(2000)
  await clock.advance(20000)
  expect(seen.prompts.length).toBe(1)
  expect(seen.prompts[0]).toMatch(/^Swarm: Run paused\nDemo swarm is paused: @art failed verification 3 times in a row\. Tell the user.*resume command/)
  expect(seen.commands).toContain(`event wake ${JSON.stringify({ member: 'coordinator', trigger: 'pause', source: 'run' })}`)
  // mid-turn it rides on the next tool result instead, and a prompt that does not land is told to the person
  state.paused = undefined
  await clock.advance(2000)
  await $.turn.start({ text: 'go on', turnId: 'c3' })
  state.paused = '@art failed verification 4 times in a row'
  await clock.advance(4000)
  expect(seen.prompts.length).toBe(1)
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).context?.join(' ')).toContain('is paused: @art failed verification 4 times')
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).context).toBeUndefined()
  await $.turn.complete({ ...done, turnId: 'c3' })
  // the turn the pause notice started names that wake and its cause on its own line
  await clock.advance(0)
  const c3 = seen.commands.find(command => command.startsWith('event coordinator-turn ') && command.includes('"turn":"c3"'))
  expect(JSON.parse(c3?.slice('event coordinator-turn '.length) ?? '{}')).toMatchObject({ wake: 'pause', source: 'run', outcome: 'noop' })
  state.paused = undefined
  await clock.advance(12000)
  seen.isDeaf = true
  state.paused = 'a third reason'
  await clock.advance(2000)
  expect(seen.toasts.at(-1)).toContain('a third reason. The coordinator could not be told.')
  await ui.unmount()

  // the teammate ends with no agent listed and no step seen since the restart: its turn is still recorded under its address
  await $.turn.complete({ ...done, turnId: 'm', agentId: 'a9', durationMs: 1200 })
  expect(seen.commands).toContain('rearm 1200 a9 art@team')
  // and one met now is kept for the next restart
  agents = [{ id: 'b2', teammateId: 'bob@team', description: '@bob', type: 'swarm:worker', status: 'running' }]
  await $.turn.complete({ ...done, turnId: 'n', agentId: 'b2' })
  expect(stored.teammates).toEqual({ a9: 'art@team', b2: 'bob@team' })
})

test('session.send relays specialist wakes and gates on budget/pause', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  const scout = { role: 'worker', profile: 'explorer', writes: '0', id: 'scout-1', last_read_seq: 0 }
  const state: { members: Record<string, unknown>; paused?: string; closed?: boolean; limits?: Record<string, string>; usage?: { tokens: Record<string, number> } } = {
    members: {
      coordinator: { last_read_seq: 0 },
      scout,
    },
  }
  let readDuringClaim = false
  let sends = 0
  const commands: string[] = []
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.read', () => ({ value: JSON.stringify(state) }))
  on('process.run', (_, e) => {
    const args = e.argv.slice(3)
    commands.push(args.join(' '))
    if (args[0] === 'restore') return { value: { exitCode: 0, stdout: run, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    if (args[0] === 'claim') {
      const seq = Number(args[3])
      if (readDuringClaim) scout.last_read_seq = seq
      if (scout.last_read_seq < seq) return { value: { exitCode: 0, stdout: '0123456789abcdef0123456789abcdef', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('session.send', () => {
    sends++
    return { isDelivered: true }
  })
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const res = await $.session.send({ to: 'scout-1', text: `  ${wakeMessage(4)}\n`, origin: { kind: 'model' } } as never)
  expect(res.isDelivered).toBe(true)
  expect(commands).toContain('claim scout scout-1 4')
  expect(commands).toContain('woke scout 4 0123456789abcdef0123456789abcdef')
  // the relay is a wake of its own in the debug log, named by the post that caused it
  expect(commands).toContain(`event wake ${JSON.stringify({ member: 'scout', trigger: 'relay', source: '#4' })}`)

  scout.last_read_seq = 4
  const stale = await $.session.send({ to: 'scout-1', text: wakeMessage(4), origin: { kind: 'model' } } as never)
  expect(stale).toEqual({ isDelivered: false, reason: '@scout already read through #4.' })
  expect(commands.filter(command => command === 'claim scout scout-1 4')).toHaveLength(1)

  readDuringClaim = true
  const caughtUp = await $.session.send({ to: 'scout-1', text: wakeMessage(5), origin: { kind: 'model' } } as never)
  expect(caughtUp).toEqual({ isDelivered: false, reason: '@scout already read through #5.' })
  expect(commands).toContain('claim scout scout-1 5')
  expect(sends).toBe(1)

  state.paused = 'by the coordinator'
  const blocked = await $.session.send({ to: 'scout-1', text: wakeMessage(6), origin: { kind: 'model' } } as never)
  expect(blocked.isDelivered).toBe(false)
})

test('agent.spawn handles model=inherit, exact older IDs, spawnEfforts, parallel bind, pruned closedRun, and dropped native resume', async ($, on) => {
  const run1 = '/project/.swarm/first-20261116-101010'
  const run2 = '/project/.swarm/second-20261116-101011'
  let activeRun = run1
  let run1Deleted = false
  let boundDir = ''
  const spawned: { model?: string; background?: boolean }[] = []
  const prompts: string[] = []
  const agents: { id: string; teammateId?: string; description: string; type: string; status: string }[] = []
  const state1 = {
    title: 'First',
    limits: { opus: 'none' },
    members: {
      coordinator: {},
      none: { role: 'worker', model: 'opus' },
      inh: { role: 'worker', model: 'inherit' },
      inh2: { role: 'worker', model: 'inherit' },
      inh3: { role: 'worker', model: 'inherit' },
      exact: { role: 'worker', model: 'claude-opus-4-6' },
      bedrock: { role: 'worker', model: 'us.anthropic.claude-opus-4-6-v1' },
      w1: { role: 'worker' },
      w2: { role: 'worker' },
    },
  }
  const state2 = {
    title: 'Second',
    members: { coordinator: {}, w1: { role: 'worker' }, w2: { role: 'worker' } },
  }
  on('settings.read', () => ({ deny: 'fixture settings unavailable' }))
  projectHost(on)
  on('session.end', () => ({ sessionId: 'fixture-conversation' }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('agent.list', () => ({ value: agents as never }))
  let effortDeny: string | undefined
  on('tool.call', async (_, e) => {
    if (e.tool === 'Agent') {
      const res = await $.agent.spawn({
        tool_use_id: e.tool_use_id ?? 'eff-1', prompt: 'Use the board.', description: '@w1: test', subagentType: 'swarm:worker',
        provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'claude-sonnet-5-6', background: false, fork: false,
      })
      effortDeny = res.deny
    }
    return { result: {} }
  })
  on('fs.read', (_, e) => {
    if (run1Deleted && e.path.startsWith(run1)) return { deny: 'ENOENT' }
    if (isPlanFile(e.path)) return { value: CHECK_PLAN }
    if (e.path.startsWith(run1)) return { value: JSON.stringify(state1) }
    if (e.path.startsWith(run2)) return { value: JSON.stringify(state2) }
    return { value: '' }
  })
  on('process.run', (_, e) => {
    const args = e.argv.slice(3)
    if (args[0] === 'restore') return { value: { exitCode: 0, stdout: activeRun, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    if (args[0] === 'bind') { boundDir = e.argv[2] ?? ''; return { value: { exitCode: 0, stdout: boundDir, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } } }
    if (args[0] === 'locate') return { value: { exitCode: 0, stdout: run2, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('agent.spawn', (_, e) => {
    spawned.push({ model: e.model, background: e.background })
    prompts.push(e.prompt)
    return { model: e.model ?? 'sonnet', agentId: `id-${spawned.length}` }
  })
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const base = {
    tool_use_id: 't1', prompt: 'Use the board.', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'claude-sonnet-5-6', background: false, fork: false,
  }
  // `opus=none` is enforced even for a member literally named `none`
  expect((await $.agent.spawn({ ...base, description: '@none: test', model: 'opus' })).deny).toContain('allows opus only for: none')
  // A limited member starts on its registered model. Its prompt covers session overrides too.
  expect((await $.agent.spawn({ ...base, description: '@w1: test' })).agentId).toBe('id-1')
  expect(prompts.at(-1)).toContain('restricted families: opus')
  // `model=inherit` rewrites to parentModel and `background: true` when !isTeammate
  expect((await $.agent.spawn({ ...base, description: '@inh: test' })).agentId).toBe('id-2')
  expect(prompts.at(-1)).toStartWith('Use the board.')
  expect(spawned.at(-1)).toEqual({ model: 'claude-sonnet-5-6', background: true })
  // F7: the docs say to omit model or pass the matching family. A coordinator on an older model of that family
  // still starts the member on its own model, and a refusal never advises model: "inherit", which Agent does not take.
  const olderParent = { ...base, parentModel: 'claude-sonnet-4-5' }
  const other = await $.agent.spawn({ ...olderParent, description: '@inh2: test', model: 'haiku' })
  expect(other.deny).toContain('pass the coordinator\'s own family (model: "sonnet")')
  expect(other.deny).not.toContain('"inherit"')
  expect((await $.agent.spawn({ ...olderParent, description: '@inh2: test', model: 'sonnet' })).deny).toBeUndefined()
  expect(spawned.at(-1)?.model).toBe('claude-sonnet-4-5')
  expect((await $.agent.spawn({ ...olderParent, description: '@inh3: test', model: 'Sonnet' })).deny).toBeUndefined()
  expect(spawned.at(-1)?.model).toBe('claude-sonnet-4-5')
  // exact older ID and Bedrock ID pass when e.model is omitted or matches family
  state1.limits = {} as never
  expect((await $.agent.spawn({ ...base, description: '@exact: test' })).agentId).toBe('id-5')
  expect(spawned.at(-1)?.model).toBe('claude-opus-4-6')
  expect((await $.agent.spawn({ ...base, description: '@bedrock: test', model: 'opus' })).agentId).toBe('id-6')
  expect(spawned.at(-1)?.model).toBe('us.anthropic.claude-opus-4-6-v1')
  // spawnEfforts enforcement via tool.call('Agent')
  await toolCall($, { tool: 'Agent', tool_use_id: 'eff-1', effort: 'high' } as never)
  expect(effortDeny).toContain('medium effort')

  // Parallel bind on an unbound run succeeds for both workers
  activeRun = ''
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const [r1, r2] = await Promise.all([
    $.agent.spawn({ ...base, description: '@w1: parallel 1' }),
    $.agent.spawn({ ...base, description: '@w2: parallel 2' }),
  ])
  expect(r1.agentId).toBeDefined()
  expect(r2.agentId).toBeDefined()
  expect(boundDir).toBe(run2)

  // Pruned closedRun does not brick subsequent spawns
  await $.session.end({ sessionId: 's1', reason: 'clear' } as never)
  run1Deleted = true
  expect((await $.agent.spawn({ ...base, description: '@w1: after prune' })).agentId).toBeDefined()
})

// Seen 2026-12-30: the hooks filled the roster's effort into three starts, and auto mode refused all three, a call's
// input having changed after its review. The call runs as the model wrote it, and the refusal names the value to pass.
test('an Agent call that leaves an effort off its type\'s out is refused with the value to pass, and its input is never rewritten', async ($, on) => {
  const state = { title: 'Efforts', members: { coordinator: { role: 'coordinator' }, sized: { role: 'worker', size: 's' }, set: { role: 'worker', effort: 'max' }, plain: { role: 'worker' } } as Record<string, unknown> }
  const { answer } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => answer(e.argv[3] === 'restore' ? OWNED : ''))
  on('agent.list', () => ({ value: [] }))
  on('agent.spawn', () => ({ model: 'claude-sonnet-5-6', agentId: 'new-1' }))
  const ran: unknown[] = []
  let refusal: string | undefined
  on('tool.call', async (_, e) => {
    if (e.tool !== 'Agent') return { result: {} }
    ran.push(e.effort)
    const started = await $.agent.spawn({ tool_use_id: e.tool_use_id ?? '', prompt: 'Use the board.', description: String(e.description), subagentType: String(e.subagent_type),
      provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'claude-sonnet-5-6', background: false, fork: false })
    refusal = started.deny
    return { result: {} }
  })
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const start = async (name: string, id: string, effort?: string): Promise<void> => {
    await toolCall($, { tool: 'Agent', tool_use_id: id, description: `@${name}: its piece`, prompt: 'Use the board.', subagent_type: 'swarm:worker', ...(effort && { effort }) } as never)
  }
  await start('sized', 'e1')
  expect(ran.at(-1)).toBeUndefined()
  expect(refusal).toContain('Pass effort: "low"')
  await start('set', 'e2')
  expect(ran.at(-1)).toBeUndefined()
  expect(refusal).toContain('Pass effort: "max"')
  await start('sized', 'e3', 'low')
  expect(ran.at(-1)).toBe('low')
  expect(refusal).toBeUndefined()
  // The type's own effort needs no word on the call.
  await start('plain', 'e4')
  expect(ran.at(-1)).toBeUndefined()
  expect(refusal).toBeUndefined()
  await start('set', 'e5', 'high')
  expect(refusal).toContain('on max effort')
})

// Seen live (2026-12-30): auto mode refused three starts before any reached the hooks, and the run's log had no line of them.
test('a start the host refuses before it reaches the hooks is in the run\'s log, and one the hooks heard is not', async ($, on) => {
  const state = { title: 'Starts', members: { coordinator: { role: 'coordinator' }, plain: { role: 'worker' } } }
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    const printed = board(e)
    return answer(e.argv[3] === 'restore' ? OWNED : printed)
  })
  on('agent.list', () => ({ value: [] }))
  on('agent.spawn', () => ({ model: 'claude-sonnet-5-6', agentId: 'new-1' }))
  let reaches = false
  on('tool.call', async (_, e) => {
    if (e.tool !== 'Agent') return { result: {} }
    if (reaches) {
      await $.agent.spawn({ tool_use_id: e.tool_use_id ?? '', prompt: 'Use the board.', description: String(e.description), subagentType: String(e.subagent_type),
        provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'claude-sonnet-5-6', background: false, fork: false })
    }
    return { isError: true as const, result: undefined, text: 'Auto mode gave no verdict on this call:\n  a hook changed its input.' }
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const HOST = 'host'
  const hostRefusals = (): { rule?: string }[] => seen.commands.filter(one => one.startsWith('event refused '))
    .map(one => JSON.parse(one.slice('event refused '.length)) as { rule?: string }).filter(one => one.rule === HOST)
  const start = async (id: string, type: string): Promise<void> => {
    await toolCall($, { tool: 'Agent', tool_use_id: id, description: '@plain: its piece', prompt: 'Use the board.', subagent_type: type } as never)
    await clock.advance(0)
  }
  await start('h1', 'swarm:worker')
  expect(hostRefusals()).toEqual([{ member: 'coordinator', tool: 'Agent', why: 'Auto mode gave no verdict on this call: a hook changed its input.', rule: HOST }])
  // a start the hooks heard failed later, or was refused by them with a line of its own
  reaches = true
  await start('h2', 'swarm:worker')
  expect(hostRefusals()).toHaveLength(1)
  // an agent that is none of the run's
  reaches = false
  await start('h3', 'general-purpose')
  expect(hostRefusals()).toHaveLength(1)
})

test('turn.step passes charge() delta, account() vs refresh() budget pause notifies once, and openPost/filter/ui.close behave cleanly', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  const state: { title: string; members: Record<string, unknown>; paused?: string; closed?: boolean; limits: Record<string, string>; usage: { tokens: Record<string, number> } } = {
    title: 'Demo', limits: { budget: '100' }, usage: { tokens: { coordinator: 95 } },
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', id: 'a1', last_read_seq: 0 }, 'fix-1': { role: 'worker', last_read_seq: 0 }, fix: { role: 'worker', last_read_seq: 0 } },
  }
  const accounted: number[] = []
  const prompts: string[] = []
  const board = [
    JSON.stringify({ seq: 1, agent: 'fix', to: ['coordinator'], text: '@coordinator PASSED', ask: false, time: '2026-11-16T10:00:00Z' }),
    JSON.stringify({ seq: 2, agent: 'fix-1', to: ['coordinator'], text: '@coordinator NOT PASSED: line 1', ask: false, outcome: 'fail', time: '2026-11-16T10:01:00Z' }),
    JSON.stringify({ seq: 10, agent: 'parser', to: ['coordinator'], text: '@coordinator READY', ask: false, kind: 'ready', time: '2026-11-16T10:02:00Z' }),
  ].join('\n')
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('prompt.submit', (_, e) => { prompts.push(e.text); return { text: e.text } })
  on('turn.complete', () => ({ text: '' }))
  on('fs.read', (_, e) => ({ value: e.path.endsWith('members.json') ? JSON.stringify(state) : board }))
  on('agent.list', () => ({ value: [] }))
  const usage = (fresh: number, cached = 0) => ({ model: 'm', input_tokens: fresh, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: cached })
  let answered = usage(0)
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: answered }
  })
  const step = async (turnId: string, index: number, spent: ReturnType<typeof usage>) => {
    answered = spent
    for await (const _ of $.turn.step({ turnId, index, model: 'm', messageCount: 1 })) { /* no chunks */ }
    await clock.advance(1)
  }
  const done = { answer: '', durationMs: 1, isAborted: false, reason: 'answer' } as const
  on('process.run', (_, e) => {
    const args = e.argv.slice(3)
    if (args[0] === 'restore') return { value: { exitCode: 0, stdout: run, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    if (args[0] === 'account') {
      const amt = Number(args[3])
      accounted.push(amt)
      state.usage.tokens.coordinator = (state.usage.tokens.coordinator ?? 0) + amt
      const paused = state.usage.tokens.coordinator >= 100
      if (paused) state.paused = 'token budget of 100 spent'
      return { value: { exitCode: 0, stdout: JSON.stringify({ title: 'Demo', total: state.usage.tokens.coordinator, budget: 100, paused }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    if (args[0] === 'attention') return { value: { exitCode: 0, stdout: JSON.stringify({ items: [], members: {}, limits: state.limits }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // Two steps with cache_read_input_tokens=4 accumulate in turn.sum and charge delta=1 on step 2
  await step('t-cr', 0, usage(0, 4))
  await step('t-cr', 1, usage(0, 4))
  await $.turn.complete({ ...done, turnId: 't-cr', usage: usage(0, 8) })
  expect(accounted).toEqual([1])

  // Budget crossing via account() before Poll #1 still submits the budget pause prompt
  await step('t-over', 0, usage(5, 0))
  await $.turn.complete({ ...done, turnId: 't-over', usage: usage(5, 0) })
  await clock.advance(2000)
  expect(prompts.some(p => p.startsWith('Swarm: Run paused at token budget'))).toBe(true)

  // Structured Board filter: `@fix` does not match `@fix-1`, `passed` does not match `NOT PASSED`, `#1` does not match `#10`, `from:@parser` works
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.input({ key: 'board-search', text: '@fix passed' })
  expect(await ui.find({ type: 'Text', text: /#1 ·/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /#2 ·/ })).toBeUndefined()
  await ui.input({ key: 'board-search', text: 'from:@parser #10' })
  expect(await ui.find({ type: 'Text', text: /#10 ·/ })).toBeDefined()
  await ui.unmount()
})

test('wave 2 UI: off-tab clock, dimmed replay guards, markdown fences, hide-inactive empty, placed, widget, and terminal graph', async ($, on) => {
  projectHost(on)
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('fs.exists', () => ({ value: true }))
  const dir = '/project/.swarm/ui-20261116-101010'
  let board = [
    { seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser BRIEF\n```ts\nconst a = 1\nconst b = 2\n```\n| col1 | col2 |\n| --- | --- |', ask: false, brief: 'parser', time: '2026-11-16T14:03:22+0100' },
    { seq: 2, agent: 'coordinator', to: ['parser'], text: '@all sync', ask: false, time: '2026-11-16T14:03:23+0100' },
  ].map(p => JSON.stringify(p)).join('\n') + '\n'
  let roster = JSON.stringify({
    title: 'UI swarm',
    paused: '',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 2 },
      parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
      old: { role: 'worker', killed: '1', last_read_seq: 0 },
    },
  })
  let attentionItems: unknown[] = [{ kind: 'question', member: 'parser', seq: 1, text: 'Need input' }]
  on('fs.read', (_, e) => ({
    value: e.path.endsWith('/current') ? 'ui-20261116-101010\n'
      : e.path === `${dir}/board.jsonl` ? board
        : roster,
  }))
  on('agent.list', () => ({ value: [agent('a1', 'parser', 'idle')] as never }))
  on('process.run', (_, e) => {
    if (e.argv.includes('attention')) {
      return { value: { exitCode: 0, stdout: JSON.stringify({ items: attentionItems, members: {} }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)

  // formatMarkdown preserves fenced code blocks and GFM tables without adding trailing two spaces inside fences
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const md = await ui.find({ type: 'Markdown', text: /const a = 1/ })
  expect(String(md?.props.text)).toContain('```ts\nconst a = 1\nconst b = 2\n```')
  expect(String(md?.props.text)).toContain('| col1 | col2 |\n| --- | --- |')

  // Off-tab Graph clock does not pre-start for unseen posts, while preserving return-visit continuity
  board += JSON.stringify({ seq: 3, agent: 'parser', to: ['coordinator'], text: '@coordinator done', ask: false, time: '2026-11-16T14:03:24+0100' }) + '\n'
  await clock.advance(2000)
  await clock.advance(500) // 500ms while still on Board tab
  await ui.press({ key: 'tab-graph' })
  const firstVisit = String((await ui.findAll({ type: 'Svg' })).find(el => /^Post /.test(String(el.props.alt)))?.props.source)
  expect(firstVisit).toContain('animateMotion begin="0ms"')
  await ui.press({ key: 'tab-board' })
  await clock.advance(400)
  await ui.press({ key: 'tab-graph' })
  const returnVisit = String((await ui.findAll({ type: 'Svg' })).find(el => /^Post /.test(String(el.props.alt)))?.props.source)
  expect(returnVisit).toContain('animateMotion begin="-400ms"')

  // At the newest post Next leads nowhere: it is text, not a control, and Live stays
  expect(await ui.find({ type: 'Button', key: 'replay-next' })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^Next ›$/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'replay-back' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Live$/ })).toBeDefined()

  // Hide inactive empty state in Members tab once the retired members are hidden too: each has its own control
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'hide-inactive' })
  await ui.press({ key: 'hide-retired' })
  expect(await ui.find({ type: 'Text', text: /All members are inactive\./ })).toBeDefined()
  await ui.press({ key: 'hide-retired' })
  await ui.press({ key: 'hide-inactive' })
  await ui.unmount()

  // Placed excludes killed members and reflects paused state; widget surfaces paused & attention
  roster = JSON.stringify({
    title: 'UI swarm',
    paused: 'paused by user',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 2 },
      parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
      old: { role: 'worker', killed: '1', last_read_seq: 0 },
    },
  })
  await clock.advance(2000)
  const placed = await $.ui.mount({ plugin: 'swarm', component: 'Placed', props: { plugin: 'swarm', id: 'swarm-open-ui-20261116-101010' }, surface: 'desktop' })
  expect(await placed.find({ type: 'Text', text: /paused · 1 member · 3 posts/ })).toBeDefined()
  await placed.unmount()

  const widget = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  expect(await widget.find({ type: 'Text', text: /^Paused$/ })).toBeDefined()
  expect(await widget.find({ type: 'Text', text: /1 needs attention/ })).toBeDefined()
  await widget.unmount()

  // Terminal Graph pads bars to 8 cells and filters (via @all) when !expandAll
  const term = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await term.press({ key: 'tab-graph' })
  expect(await term.find({ type: 'Text', text: /█+░*/ })).toBeDefined()
  expect(await term.find({ type: 'Text', text: /\(via @all\)/ })).toBeUndefined()
  await term.press({ key: 'expand-all' })
  expect(await term.find({ type: 'Text', text: /\(via @all\)/ })).toBeDefined()
  await term.unmount()
})

test('a post already opened is not announced again, a run made from memory is pointed at the skill, and a deleted run is no error', async ($, on) => {
  const RUN = '/project/.swarm/demo-20261116-101010'
  const board = [
    { seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser BRIEF\nOwns: date.ts', ask: false, brief: 'parser' },
    { seq: 2, agent: 'parser', to: ['coordinator'], text: '@coordinator which file?', ask: true },
    { seq: 3, agent: 'verifier', to: ['coordinator'], text: '@coordinator NOT PASSED: the test fails', ask: false, outcome: 'fail' },
  ].map(post => JSON.stringify({ ...post, time: '2026-11-16T14:03:22+0100' })).join('\n') + '\n'
  const roster = JSON.stringify({
    title: 'Demo swarm',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
      verifier: { role: 'verifier', id: 'a2', last_read_seq: 1 },
    },
  })
  const prompts: string[] = []
  let isGone = false
  let held = 300_000
  const clock = mock.clock(on)
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('session.usage', () => ({ value: { startedAt: 0, context: { tokens: held, window: 1_000_000 }, rateLimits: [] } as never }))
  on('fs.exists', () => ({ value: false }))
  on('fs.read', (_, e) => {
    if (isGone) throw new Error('ENOENT')
    return { value: e.path === `${RUN}/board.jsonl` ? board : e.path === `${RUN}/members.json` ? roster : '' }
  })
  on('agent.list', () => ({ value: [agent('a1', 'parser')] as never }))
  on('tool.call', (_, e) => ({ result: e.tool === 'Bash' && String(e.command).includes(' init ') ? { stdout: `made it\n${RUN}\nok\n`, stderr: '' } : {} }))
  on('turn.complete', () => ({ text: '' }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('prompt.submit', (_, e) => {
    prompts.push(e.text)
    return { text: e.text }
  })

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // `init` always points at the skill, since a run can be made from memory; a long conversation is named with it.
  // The run folder is found on whichever line of the output holds it.
  const made = await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /project/.swarm/demo init "Demo swarm" && echo ok' })
  expect(made.context?.join(' ')).toContain('skills/swarm/SKILL.md')
  expect(made.context?.join(' ')).toContain('already holds about 300k tokens')
  // and the briefs go on the board before any start: the compaction comes while the team works
  expect(made.context?.join(' ')).toContain('Post the briefs first (a brief starts nobody)')
  held = 20_000
  const again = await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /project/.swarm/demo init "Demo swarm"' })
  expect(again.context?.join(' ')).toContain('name the token budget')
  expect(again.context?.join(' ')).not.toContain('already holds')
  await clock.advance(2000)
  // one member's posts were shown: the other member's post is still owed, and said so on that very result
  const some = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py ${RUN} show parser` })
  expect(some.context?.join(' ')).toContain('1 board post addresses you from #3')
  // a show piped to `head` or redirected to a file was not seen: the post stays owed
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py ${RUN} show --post=3 | head -1` })
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py ${RUN} show --post=3 > /tmp/x` })
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't0', reason: 'answer' })
  await clock.advance(30000)
  expect(prompts.filter(text => text.includes('addresses you')).length).toBeGreaterThan(0)
  prompts.length = 0
  // opening that post is reading it: no reminder then, and no prompt when idle
  const shown = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py ${RUN} show --post=3` })
  expect(shown.context).toBeUndefined()
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).context).toBeUndefined()
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't', reason: 'answer' })
  await clock.advance(30000)
  expect(prompts.filter(text => text.includes('addresses you'))).toEqual([])
  // the run folder is deleted under the pane: the next polls are quiet and a tool call is not disturbed
  isGone = true
  await clock.advance(6000)
  const after = await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })
  expect(after.context).toBeUndefined()
  expect(after.deny).toBeUndefined()
})

// Seen 2026-12-07: two READYs that listed what they left out woke the coordinator at once, for turns that did nothing.
for (const uncovered of [undefined, ['the settings sheet']]) test(`a READY${uncovered ? ' that lists what it left out' : ''} is held while others still work, and a run made inside a command substitution is still bound`, async ($, on) => {
  const RUN = '/project/.swarm/demo-20261116-101010'
  const board = [
    { seq: 1, agent: 'coordinator', to: ['parser', 'lexer'], text: '@parser @lexer BRIEF', ask: false, brief: 'parser,lexer' },
    { seq: 2, agent: 'parser', to: ['coordinator'], text: 'READY\ndone', ask: false, kind: 'ready', ...(uncovered && { uncovered }) },
  ].map(post => JSON.stringify({ ...post, time: '2026-11-16T14:03:22+0100' })).join('\n') + '\n'
  const roster = JSON.stringify({
    title: 'Demo swarm', policy: EVERY_WAKE,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
      lexer: { role: 'worker', id: 'a2', last_read_seq: 1 },
    },
  })
  const prompts: string[] = []
  const commands: string[] = []
  let lexer = 'running'
  let advice = false
  const consulted = board + JSON.stringify({ seq: 3, agent: 'sage', to: ['coordinator'], text: 'READY\nuse the adapter', ask: false, kind: 'ready', time: '2026-11-16T14:05:22+0100' }) + '\n'
  const withSage = JSON.stringify({ ...JSON.parse(roster), members: { ...JSON.parse(roster).members, sage: { role: 'worker', profile: 'architect', consult: '1', id: 'a3', last_read_seq: 1 } } })
  const clock = mock.clock(on)
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.exists', () => ({ value: false }))
  on('fs.read', (_, e) => ({
    value: e.path === `${RUN}/board.jsonl` ? (advice ? consulted : board) : e.path === `${RUN}/members.json` ? (advice ? withSage : roster)
      : e.path === '/project/.swarm/current' ? pointer : '',
  }))
  on('agent.list', () => ({ value: [
    agent('a1', 'parser', 'completed'),
    { id: 'a2', description: '@lexer', type: 'swarm:worker', status: lexer },
  ] as never }))
  // the pointer names the run once a command's init has made it
  let pointer = ''
  on('tool.call', () => {
    pointer = 'demo-20261116-101010\n'
    return { result: { stdout: '', stderr: '' } }
  })
  on('turn.complete', () => ({ text: '' }))
  on('process.run', (_, e) => {
    const [, , directory, action] = e.argv
    commands.push(`${action} ${directory}`)
    const stdout = action === 'attention' ? JSON.stringify({ items: [], members: {} }) : ''
    return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('prompt.submit', (_, e) => {
    prompts.push(e.text)
    return { text: e.text }
  })

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // the folder never reaches the output and no board call can be read off the command: the pointer names the run
  const made = await toolCall($, { tool: 'Bash', command: 'R=$(python3 /p/board.py /project/.swarm/demo init "Demo swarm")' })
  expect(commands).toContain(`bind ${RUN}`)
  expect(made.context?.join(' ')).toContain('skills/swarm/SKILL.md')
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't', reason: 'answer' })
  // one of two workers reported: nothing the coordinator can act on, so it is left asleep while the other works
  await clock.advance(60000)
  expect(prompts.filter(text => text.includes('addresses you'))).toEqual([])
  // the last worker stops: now the report is worth a turn
  lexer = 'completed'
  await clock.advance(16000)
  expect(prompts.filter(text => text.includes('addresses you')).length).toBe(1)
  // a consultant's READY is the answer that was asked for: it is not held, whoever else is working
  lexer = 'running'
  advice = true
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't2', reason: 'answer' })
  await clock.advance(16000)
  expect(prompts.filter(text => /address(es)? you/.test(text)).length).toBe(2)
})

test('wave 3 fixes: multi-word kind filter, non-round budget pause dedup, specialistBoard guards, conflicting exact model IDs', async ($, on) => {
  const run = '/project/.swarm/demo-20261116-101010'
  const state: {
    title: string
    members: Record<string, unknown>
    paused?: string
    closed?: boolean
    limits: Record<string, string>
    usage: { tokens: Record<string, number> }
  } = {
    title: 'Demo',
    limits: { budget: '1000' },
    usage: { tokens: { coordinator: 950 } },
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 0 },
      exact: { role: 'worker', model: 'claude-opus-4-6', last_read_seq: 0 },
      scout: { role: 'worker', profile: 'explorer', writes: '0', id: 's1', last_read_seq: 0 },
      fix: { role: 'worker', last_read_seq: 0 },
    },
  }
  const prompts: string[] = []
  const board = [
    JSON.stringify({ seq: 1, agent: 'fix', to: ['coordinator'], text: '@coordinator VERIFIED', ask: false, outcome: 'pass', time: '2026-11-16T10:00:00Z' }),
    JSON.stringify({ seq: 2, agent: 'fix', to: ['coordinator'], text: '@coordinator NOT PASSED: line 1', ask: false, outcome: 'fail', time: '2026-11-16T10:01:00Z' }),
    JSON.stringify({ seq: 3, agent: 'fix', to: ['coordinator'], text: '@coordinator NOT VERIFIED: check failed', ask: false, outcome: 'blocked', time: '2026-11-16T10:02:00Z' }),
  ].join('\n')
  projectHost(on)
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('prompt.submit', (_, e) => { prompts.push(e.text); return { text: e.text } })
  on('turn.complete', () => ({ text: '' }))
  on('fs.read', (_, e) => ({ value: isPlanFile(e.path) ? CHECK_PLAN : e.path.endsWith('members.json') ? JSON.stringify(state) : board }))
  on('agent.list', () => ({ value: [agent('s1', 'scout: explore', 'running', 'explorer')] as never }))
  on('agent.spawn', (_, e) => ({ model: e.model ?? 'sonnet', agentId: 'spawned' }))
  const usage = (fresh: number) => ({ model: 'm', input_tokens: fresh, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 })
  let answered = usage(0)
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: answered }
  })
  let failReady = false
  on('process.run', (_, e) => {
    const args = e.argv.slice(3)
    if (args[0] === 'restore') return { value: { exitCode: 0, stdout: run, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    if (args[0] === 'account') {
      const amt = Number(args[3])
      state.usage.tokens.coordinator = (state.usage.tokens.coordinator ?? 0) + amt
      const paused = state.usage.tokens.coordinator >= 1000
      if (paused) state.paused = 'token budget of 1000 spent'
      return { value: { exitCode: 0, stdout: JSON.stringify({ title: 'Demo', total: state.usage.tokens.coordinator, budget: 1000, paused }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    if (args[0] === 'ready' && failReady) {
      return { value: { exitCode: 1, stdout: '', stderr: 'usage: board.py <dir> ready <agent> <text>\n', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    if (args[0] === 'show') {
      return { value: { exitCode: 0, stdout: `shown:${args.slice(1).join(' ')}`, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    if (args[0] === 'attention') return { value: { exitCode: 0, stdout: JSON.stringify({ items: [], members: {}, limits: state.limits }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })

  // 1. Conflicting exact model ID of the same family on agent.spawn is denied rather than silently overwritten
  const baseSpawn = {
    tool_use_id: 't1', prompt: 'Use the board.', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'claude-sonnet-5-6', background: false, fork: false,
  }
  const conflict = await $.agent.spawn({ ...baseSpawn, description: '@exact: test', model: 'claude-opus-4-5' })
  expect(conflict.deny).toContain('The roster has @exact on claude-opus-4-6, but this call would start it on claude-opus-4-5')

  // 2. specialistBoard treats empty member="" as undefined when seq is passed, and translates ready/revise usage errors
  const showSeq = await toolCall($, { tool: 'mcp__swarm__board', tool_use_id: 'b1', agentId: 's1', action: 'show', member: '  ', seq: 2 } as never)
  expect(showSeq.result).toBe('shown:--post=2')
  failReady = true
  const readyErr = await toolCall($, { tool: 'mcp__swarm__board', tool_use_id: 'b2', agentId: 's1', action: 'ready', text: 'done' } as never)
  expect(readyErr.deny).toContain('action "ready" with text')
  failReady = false

  // 3. Budget pause with 1000 tokens (compact = 1k vs raw = 1000) fires only once across account() and subsequent refresh() polls
  answered = usage(60)
  for await (const _ of $.turn.step({ turnId: 'b-1000', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await clock.advance(1)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'b-1000', usage: usage(60) })
  await clock.advance(15000)
  expect(prompts.filter(p => p.includes('paused')).length).toBe(1)

  // 4. specialistBoard refuses calls when the run is paused or over budget even if halted was not pre-populated
  const pausedCall = await toolCall($, { tool: 'mcp__swarm__board', tool_use_id: 'b3', agentId: 's1', action: 'read' } as never)
  expect(pausedCall.deny).toContain('paused')

  // 5. Board search filter matches multi-word negative kinds (`not passed`, `kind:not passed`, `kind:not-verified`)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.input({ key: 'board-search', text: 'not passed' })
  expect(await ui.find({ type: 'Text', text: /#2 ·/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /#1 ·/ })).toBeUndefined()
  await ui.input({ key: 'board-search', text: 'kind:not-verified' })
  expect(await ui.find({ type: 'Text', text: /#3 ·/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /#1 ·/ })).toBeUndefined()
  await ui.input({ key: 'board-search', text: 'verified' })
  expect(await ui.find({ type: 'Text', text: /#1 ·/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /#3 ·/ })).toBeUndefined()
  await ui.unmount()
})

test('an agent outside the roster is not resumed into the run and does not pause its members by spending', async ($, on) => {
  const state = {
    title: 'Demo swarm', limits: { budget: '1000' }, paused: undefined as string | undefined,
    usage: { tokens: { coordinator: 900 } as Record<string, number> },
    members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 } },
  }
  const { seen, answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  const clock = mock.clock(on)
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] !== 'account') return answer(stdout)
    const actor = e.argv[5] ?? ''
    state.usage.tokens[actor] = (state.usage.tokens[actor] ?? 0) + Number(e.argv[6])
    const total = Object.values(state.usage.tokens).reduce((sum, value) => sum + value, 0)
    const paused = !state.paused && total >= 1000
    if (paused) state.paused = 'token budget of 1000 spent'
    return answer(JSON.stringify({ title: state.title, total, budget: 1000, paused }))
  })
  on('agent.list', () => ({ value: [
    agent('a1', 'parser'),
    { id: 'outsider', description: 'Continue previous work', type: 'swarm:worker', status: 'running' },
  ] as never }))
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  on('tool.call', () => ({ result: {} }))
  let spent = 0
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const,
      usage: { model: 'm', input_tokens: spent, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } }
  })
  const step = async (turnId: string, tokens: number, agentId: string) => {
    spent = tokens
    for await (const _ of $.turn.step({ turnId, index: 0, model: 'm', messageCount: 1, agentId })) { /* no chunks */ }
    await clock.advance(1)
  }
  const accounts = () => seen.commands.filter(command => command.startsWith('account')).length
  const reads = (agentId: string) => toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId })

  await drives($)
  await clock.advance(2000)
  expect((await reads('a1')).deny).toBeUndefined()

  // An unrelated swarm: agent is not resumed while the run is open: it belongs to no run.
  const resumed = await $.agent.spawn({
    tool_use_id: 'again', prompt: 'Go on.', description: 'Continue previous work', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
    resume: { agentId: 'outsider' },
  } as never)
  expect(resumed.deny).toContain('is no member of this Swarm run')
  // Still running from before, its model step would cross the budget, were it the run's: nothing is charged and no member is stopped.
  await step('foreign', 200, 'outsider')
  expect(accounts()).toBe(0)
  expect((await reads('a1')).deny).toBeUndefined()
  // A member's step that crosses it stops the members at once, and still not the outsider.
  await step('own', 200, 'a1')
  expect((await reads('a1')).deny).toContain('run is paused')
  expect((await reads('outsider')).deny).toBeUndefined()
})

test('a mention older than the tail of a large board is still delivered', async ($, on) => {
  const state = {
    title: 'Demo swarm',
    members: { coordinator: { role: 'coordinator', last_read_seq: 2000 }, parser: { role: 'worker', id: 'a1', last_read_seq: 0 } },
  }
  const tail = JSON.stringify({ seq: 2000, agent: 'coordinator', to: [], text: 'a later note for nobody', ask: false, time: '2026-11-16T14:03:22+0100' }) + '\n'
  const { seen, answer, board } = owning(on, { stat: () => ({ size: 5_000_000, mtimeMs: 1 }), board: () => tail, roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    const stdout = board(e)
    const action = e.argv[3]
    return answer(action === 'tail' ? tail : action === 'wake' ? '@parser a1 through #1\n' : action === 'claim' ? 'a'.repeat(32) : stdout)
  })
  idleHost(on, agent('a1', 'parser', 'idle'))
  const sends: string[] = []
  on('session.send', (_, e) => { sends.push(e.text); return { isDelivered: true } })
  const clock = mock.clock(on)

  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c', reason: 'answer' })
  await clock.advance(4000)
  expect(seen.commands).toContain('claim parser a1 1')
  expect(sends.join('\n')).toContain('mentions through #1')
  expect(seen.commands).toContain(`woke parser 1 ${'a'.repeat(32)}`)
})

test('a mention of the coordinator older than the tail of a large board still prompts it', async ($, on) => {
  const state = {
    title: 'Demo swarm',
    members: { coordinator: { role: 'coordinator', last_read_seq: 5 }, parser: { role: 'worker', id: 'a1', last_read_seq: 2000 } },
  }
  const tail = JSON.stringify({ seq: 2000, agent: 'coordinator', to: [], text: 'a later note for nobody', ask: false, time: '2026-11-16T14:03:22+0100' }) + '\n'
  const { seen, answer, board } = owning(on, { stat: () => ({ size: 5_000_000, mtimeMs: 1 }), board: () => tail, roster: () => JSON.stringify(state) })
  // The board counts over the whole journal: #7 asks the coordinator something, and the tail starts long after it.
  const report_ = { text: '' }
  report_.text = JSON.stringify({ items: [{ kind: 'question', member: 'parser', seq: 7, text: '@parser asks: which file?' }], members: {}, sent: {}, unread: { coordinator: 1 }, unread_through: { coordinator: 7 } })
  on('process.run', (_, e) => {
    const stdout = board(e)
    const action = e.argv[3]
    return answer(action === 'tail' ? tail : action === 'attention' ? report_.text : stdout)
  })
  idleHost(on, agent('a1', 'parser', 'idle'))
  const clock = mock.clock(on)

  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c', reason: 'answer' })
  for (let waited = 0; waited < 16_000; waited += 2000) await clock.advance(2000)
  expect(seen.prompts.filter(text => text.includes('Unread board mentions'))).toHaveLength(1)
  // Read, the board names none, and nothing more is asked.
  state.members.coordinator.last_read_seq = 2000
  report_.text = JSON.stringify({ items: [], members: {}, sent: {}, unread: {}, unread_through: {} })
  for (let waited = 0; waited < 16_000; waited += 2000) await clock.advance(2000)
  expect(seen.prompts.filter(text => text.includes('Unread board mentions'))).toHaveLength(1)
})

test('a retired member that is still mid-turn has its tool calls refused, and its replacement does not', async ($, on) => {
  const state = swarmOf({
    parser: { role: 'worker', id: 'old', killed: '1', last_read_seq: 1 },
    'parser-2': { role: 'worker', id: 'new', last_read_seq: 1 },
  })
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser-2'], text: '@parser-2 BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  idleHost(on, agent('old', 'parser'), agent('new', 'parser-2'))
  const clock = mock.clock(on)

  await drives($)
  await clock.advance(2000)
  expect((await toolCall($, { tool: 'Bash', command: './test.sh', agentId: 'old' })).deny).toContain('has been retired')
  expect((await toolCall($, { tool: 'Bash', command: './test.sh', agentId: 'new' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).deny).toBeUndefined()
})

test('a replacement is not started while the member it replaces is still running', async ($, on) => {
  const state = swarmOf({
    parser: { role: 'worker', id: 'old', killed: '1', replaced_by: 'parser-2', last_read_seq: 1 },
    'parser-2': { role: 'worker', last_read_seq: 1 },
  })
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser-2'], text: '@parser-2 BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  let status = 'running'
  on('agent.list', () => ({ value: [{ id: 'old', description: '@parser', type: 'swarm:worker', status }] as never }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'new' }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  const start = () => $.agent.spawn({
    tool_use_id: 'successor', prompt: 'Use the board.', description: '@parser-2: take over', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })

  await drives($)
  await clock.advance(2000)
  const held = await start()
  expect(held.deny).toContain('@parser, which @parser-2 replaces, is still running as agent old')
  status = 'completed'
  const started = await start()
  expect(started.deny).toBeUndefined()
  expect(started.agentId).toBe('new')
})

for (const [how, lost] of [['fails', () => { throw new Error('the list is unavailable') }], ['never answers', () => new Promise<never>(() => {})]] as const) {
  test(`a list of agents that ${how} holds back a member with a retired one to wait for, and nobody else`, async ($, on) => {
    const state = swarmOf({
      parser: { role: 'worker', id: 'old', killed: '1', isolated: '0', replaced_by: 'parser-2', paths: 'src/parser', last_read_seq: 1 },
      'parser-2': { role: 'worker', last_read_seq: 1 },
      grammar: { role: 'worker', paths: 'src/parser/grammar.ts', last_read_seq: 1 },
      docs: { role: 'worker', paths: 'docs', last_read_seq: 1 },
    })
    served(on, { board: () => posts({ agent: 'coordinator', to: ['parser-2'], text: '@parser-2 BRIEF' }), roster: () => JSON.stringify(state) })
    let isLost = false
    on('agent.list', () => isLost ? lost() : { value: [{ id: 'old', description: '@parser', type: 'swarm:worker', status: 'completed' }] as never })
    on('agent.spawn', () => ({ model: 'sonnet', agentId: 'new' }))
    on('tool.call', () => ({ result: {} }))
    const clock = mock.clock(on)
    const start = async (name: string): Promise<string | undefined> => {
      const started = $.agent.spawn({ tool_use_id: `t-${name}`, prompt: 'Use the board.', description: `@${name}: go`, subagentType: 'swarm:worker',
        provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false })
      for (let i = 0; i < 4; i++) await clock.advance(2000)
      return (await started).deny
    }
    await drives($)
    await clock.advance(2000)
    isLost = true
    expect(await start('parser-2')).toContain('whether retired @parser still runs beside @parser-2 is unknown')
    expect(await start('grammar')).toContain('whether retired @parser still runs beside @grammar is unknown')
    expect(await start('docs')).toBeUndefined()
    isLost = false
    expect(await start('parser-2')).toBeUndefined()
  })
}

test('hardening: retired enforcement, immediate sync after coordinator commands, and zombie replace notice', async ($, on) => {
  const state: Record<string, unknown> = {
    title: 'Swarm',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      parser: { role: 'worker', id: 'tm-1', killed: '1', last_read_seq: 1 },
      worker: { role: 'worker', id: 'w-1', last_read_seq: 1 },
    },
  }
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['worker'], text: '@worker BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  on('agent.list', () => ({ value: [agent('tm-1', 'parser', 'waiting'), agent('w-1', 'worker', 'waiting')] as never }))
  on('tool.call', (_, e) => {
    if (e.tool === 'Bash' && String(e.command).includes('replace')) {
      const members = state.members as Record<string, Record<string, unknown>>
      members.worker = { ...members.worker, killed: '1', replaced_by: 'worker-2' }
      members['worker-2'] = { role: 'worker', last_read_seq: 1 }
    }
    return { result: {} }
  })
  mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // Binding via read immediately populates retired (including native teammate id) before any poll.
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  expect((await toolCall($, { tool: 'Bash', command: 'echo hi', agentId: 'tm-1' })).deny).toContain('has been retired')

  // Coordinator replace immediately syncs retired and attaches zombie notice when w-1 is waiting.
  const rep = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" replace worker worker-2` })
  expect(rep.context?.join('\n')).toContain('@worker was retired, but agent w-1 is still waiting')
  expect((await toolCall($, { tool: 'Bash', command: 'echo hi', agentId: 'w-1' })).deny).toContain('has been retired')
})

test('hardening: transitive predecessor chain, overlapping paths, spawnIsolations, and exact model guidance', async ($, on) => {
  const startedCalls: string[][] = []
  const state = swarmOf({
    a: { role: 'worker', id: 'a-old', killed: '1', replaced_by: 'a-2', last_read_seq: 1 },
    'a-2': { role: 'worker', killed: '1', replaced_by: 'a-3', last_read_seq: 1 },
    'a-3': { role: 'worker', last_read_seq: 1 },
    x: { role: 'worker', id: 'x-old', killed: '1', paths: 'src/api', last_read_seq: 1 },
    y: { role: 'worker', paths: 'src/api/routes.ts', last_read_seq: 1 },
    wt: { role: 'worker', paths: 'src/read', last_read_seq: 1 },
    // What a reader's paths= name is what it reads: it held no file, and one that starts takes none.
    'r-old': { role: 'worker', writes: '0', id: 'r-old', killed: '1', paths: 'src/read', last_read_seq: 1 },
    reader: { role: 'worker', writes: '0', paths: 'src/api', last_read_seq: 1 },
    'was-writer': { role: 'worker', writes: '0', wrote: '1', id: 'x-old', killed: '1', paths: 'src/turned', last_read_seq: 1 },
    late: { role: 'worker', paths: 'src/turned', last_read_seq: 1 },
    exact: { role: 'worker', model: 'claude-opus-4-6', last_read_seq: 1 },
  })
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['wt'], text: '@wt BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  on('process.run', (_, e) => {
    if (e.argv.includes('started')) startedCalls.push([...e.argv.slice(4)])
    return answer(board(e))
  })
  on('agent.list', () => ({ value: [agent('a-old', 'a', 'waiting'), agent('x-old', 'x'), agent('r-old', 'r-old')] as never }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'wt-1' }))
  let wtSpawn: Awaited<ReturnType<typeof $.agent.spawn>> | undefined
  on('tool.call', async (_, e) => {
    if (e.tool === 'Agent' && e.tool_use_id === 'wt-call') {
      wtSpawn = await $.agent.spawn({
        tool_use_id: 'wt-call', prompt: 'Use the board.', description: '@wt: go', subagentType: 'swarm:worker',
        provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
      })
    }
    return { result: {} }
  })
  mock.clock(on)

  await drives($)

  // Transitive chain a -> a-2 -> a-3 blocked while a-old is waiting.
  const chainDeny = await $.agent.spawn({
    tool_use_id: 't1', prompt: 'Use the board.', description: '@a-3: go', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect(chainDeny.deny).toContain('@a, which @a-3 replaces, is still waiting as agent a-old')

  // Overlapping paths with killed x-old still running blocks y.
  const pathDeny = await $.agent.spawn({
    tool_use_id: 't2', prompt: 'Use the board.', description: '@y: go', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect(pathDeny.deny).toContain('@x, which previously owned overlapping paths, is still running as agent x-old')

  const startOf = (name: string) => $.agent.spawn({
    tool_use_id: `t-${name}`, prompt: 'Use the board.', description: `@${name}: go`, subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect((await startOf('reader')).deny ?? '').not.toContain('previously owned overlapping paths')
  expect((await startOf('late')).deny).toContain('@was-writer, which previously owned overlapping paths')

  // Exact model guidance does not tell coordinator to pass exact ID.
  const modelDeny = await $.agent.spawn({
    tool_use_id: 't3', prompt: 'Use the board.', description: '@exact: go', model: 'sonnet', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect(modelDeny.deny).toContain('Omit model or pass model: "opus" on the Agent call')

  // spawnIsolations passes isolated=1 for worktree.
  await toolCall($, {
    tool: 'Agent', tool_use_id: 'wt-call', subagent_type: 'swarm:worker', description: '@wt: go',
    prompt: 'Use the board.', isolation: 'worktree',
  })
  expect(wtSpawn?.agentId).toBe('wt-1')
  expect(startedCalls.at(-1)).toEqual(['wt', 'wt-1', '', 'isolated=1'])
})

test('hardening: runtime file edit guards, shared git commit guard, coordinator bg/Monitor guard, and READY question grace', async ($, on) => {
  const boardLines = posts(
    { agent: 'coordinator', to: ['alice', 'bob', 'ver'], text: '@alice @bob @ver BRIEF' },
    { agent: 'alice', to: ['coordinator'], text: '@coordinator READY: done, should we deploy?' },
  )
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    bob: { role: 'worker', id: 'bob-1', paths: 'src/bob', isolated: '1', last_read_seq: 1 },
    ver: { role: 'verifier', id: 'ver-1', last_read_seq: 1 },
  })
  const { seen } = served(on, {
    board: () => boardLines,
    roster: () => JSON.stringify(state),
  })
  idleHost(on, agent('alice-1', 'alice'), agent('bob-1', 'bob'), agent('ver-1', 'ver', 'running', 'verifier'))
  const clock = mock.clock(on)

  await drives($)
  await clock.advance(2000)

  // File edit guards inside cwd
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/.swarm/r/board.jsonl', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('.swarm/')
  expect((await toolCall($, { tool: 'Write', file_path: '/project/src/alice/a.ts', content: 'x', agentId: 'ver-1' })).deny).toContain('read-only')
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/bob/b.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('claimed by @bob')
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/README.md', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('claimed paths')
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toBeUndefined()
  // Outside cwd (/tmp and worktrees) are untouched
  expect((await toolCall($, { tool: 'Write', file_path: '/tmp/design.html', content: '<html/>', agentId: 'ver-1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Edit', file_path: '/worktrees/wt1/src/bob/b.ts', old_string: 'a', new_string: 'b', agentId: 'bob-1' })).deny).toBeUndefined()

  // A wait on a substring process match is refused; an exact one runs
  expect((await toolCall($, { tool: 'Bash', command: 'while pgrep -f xcodebuild >/dev/null; do sleep 10; done', agentId: 'alice-1' })).deny).toMatch(/pgrep -x NAME.*you started\.$/)
  expect((await toolCall($, { tool: 'Bash', command: 'while pgrep -x xcodebuild >/dev/null; do sleep 10; done', agentId: 'alice-1' })).deny).toBeUndefined()

  // Shared git commit guard
  for (const command of ['git -C . commit', 'cd . && git commit', 'cd /tmp/wt && git -C /project commit']) {
    expect((await toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })).deny).toContain('Shared-checkout writers')
  }
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m "wip"', agentId: 'alice-1' })).deny).toContain('Shared-checkout writers must not commit or move the shared branch')
  // A merge is refused as a commit is, and the refusal names it rather than only `git commit`.
  expect((await toolCall($, { tool: 'Bash', command: 'git merge feature', agentId: 'alice-1' })).deny).toContain('`merge`')
  // every subcommand the guard refuses is named: the list is the guard's own
  expect((await toolCall($, { tool: 'Bash', command: 'git revert HEAD', agentId: 'alice-1' })).deny).toContain('`revert`')
  expect((await toolCall($, { tool: 'Bash', command: 'git -C /tmp/wt commit -m "wip"', agentId: 'alice-1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: 'cd /tmp/wt && git commit -m "wip"', agentId: 'alice-1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m "wip"', agentId: 'bob-1' })).deny).toBeUndefined()

  // Coordinator Monitor & background Bash guards
  expect((await toolCall($, { tool: 'Monitor', command: 'tail -f log' } as never)).deny).toContain('Monitor')
  expect((await toolCall($, { tool: 'Bash', command: 'sleep 10 && echo hi', run_in_background: true })).deny).toContain('background watcher')
  const bgOk = await toolCall($, { tool: 'Bash', command: 'bun test', run_in_background: true })
  expect(bgOk.deny).toBeUndefined()
  expect(bgOk.context?.join('\n')).toContain('wakes you once')

  // READY with unquoted '?' is NOT delayed 10 minutes (delivered after 10s MENTION_GRACE_MS)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'coord-turn', reason: 'answer' })
  await clock.advance(12_000)
  expect(seen.prompts.some(t => t.includes('board post'))).toBe(true)
})

test('guard regressions: commit wrappers, worktree paths, ignored claims, case, and fail-closed', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice,notes,Shared', isolated: '0', last_read_seq: 1 },
    bob: { role: 'worker', id: 'bob-1', paths: 'src/bob', isolated: '1', last_read_seq: 1 },
    dan: { role: 'worker', id: 'dan-1', paths: 'Docs', isolated: '0', last_read_seq: 1 },
    exp: { role: 'worker', id: 'exp-1', paths: 'notes', profile: 'explorer', writes: '0', last_read_seq: 1 },
    cons: { role: 'worker', id: 'cons-1', paths: 'src/alice/c', consult: '1', last_read_seq: 1 },
  })
  let lookupFails = false
  let lookupExits = false
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }),
    read: path => (path === '/project/.claude/worktrees/w/.git' ? 'gitdir: /project/.git/worktrees/w\n' : undefined),
    roster: () => JSON.stringify(state),
  })
  on('process.run', async (_, e) => {
    if (lookupFails && e.argv.includes('agent-run')) throw new Error('lookup failed')
    if (lookupExits && e.argv.includes('agent-run')) return { value: { exitCode: 1, stdout: '', stderr: 'roster unreadable', isStdoutTruncated: false, isStderrTruncated: false } }
    return answer(board(e))
  })
  on('agent.list', () => ({
    value: ['alice', 'bob', 'dan', 'exp', 'cons'].map(n => ({ id: `${n}-1`, description: `@${n}`, type: 'swarm:worker', status: 'running' })) as never,
  }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const bash = (command: string, agentId = 'alice-1') => toolCall($, { tool: 'Bash', command, agentId })
  const edit = (file_path: string, agentId = 'alice-1') => toolCall($, { tool: 'Edit', file_path, old_string: 'a', new_string: 'b', agentId })

  // R1/R8: commit guard sees through wrappers, multi-line commands, subdirectories and background operators.
  for (const command of [
    'git commit -m "$(cat <<\'EOF\'\nmsg\nEOF\n)"',
    'cat <<< "x"\ngit commit -m wip',
    "# don't push\ngit commit -m wip",
    'sleep 1 & git commit -m x',
    'cd src && git commit -m x',
    'git -C src commit',
    '(cd src && git commit -m x)',
    'env git commit -m x',
    'if true; then git commit -m x; fi',
    'time git commit -m x',
  ]) {
    expect((await bash(command)).deny, command).toContain('Shared-checkout writers')
  }
  expect((await bash('git -C /tmp/wt commit -m x')).deny).toBeUndefined()
  expect((await bash('cd /tmp/wt && git commit -m x')).deny).toBeUndefined()
  expect((await bash('git -C /project/.claude/worktrees/w commit -m x')).deny).toBeUndefined()
  expect((await bash('cd .claude/worktrees/w/src && git commit -m x')).deny).toBeUndefined()
  // A plain folder under .claude/worktrees is not a worktree: git commits to the main checkout from it.
  expect((await bash('cd .claude/worktrees/plain && git commit -m x')).deny).toContain('Shared-checkout writers')
  // A cd that failed, or one kept inside a subshell, pipeline or background job, leaves the commit in the checkout.
  for (const command of [
    'command cd /tmp/swarm-missing || git commit -m wip',
    'cd /tmp/wt && git commit -m x || git commit -m y',
    'cd /tmp/wt; git commit -m x',
    '(cd /tmp/wt); git commit -m wip',
    '(cd /tmp/wt) && git commit -m wip',
    'cd /tmp/wt | true; git commit -m wip',
    'cd /tmp/wt & git commit -m wip',
    '! cd /tmp/wt && git commit -m wip',
  ]) {
    expect((await bash(command)).deny, command).toContain('Shared-checkout writers')
  }
  for (const command of ['(cd /tmp/wt && git commit -m x)', 'cd /tmp/wt || exit 1; git commit -m x', '{ cd /tmp/wt && git commit -m x; }']) {
    expect((await bash(command)).deny, command).toBeUndefined()
  }
  expect((await bash('git -C /project/.claude/worktrees/plain/sub commit -m x')).deny).toContain('Shared-checkout writers')
  expect((await bash('git commit -m x', 'bob-1')).deny).toBeUndefined()

  // R2: an isolated writer's paths= match inside its own worktree.
  expect((await edit('/project/.claude/worktrees/agent-bob-1/src/bob/b.ts', 'bob-1')).deny).toBeUndefined()
  expect((await edit('/project/.claude/worktrees/agent-bob-1/src/alice/a.ts', 'bob-1')).deny).toContain('claimed by @alice')
  expect((await edit('/project/.claude/worktrees/agent-bob-1/.swarm/x', 'bob-1')).deny).toContain('.swarm/')

  // R3: read-only, consult and other ignored members hold no claim.
  expect((await edit('/project/notes/n.md')).deny).toBeUndefined()
  expect((await edit('/project/src/alice/c/x.ts')).deny).toBeUndefined()
  // R7: path claims compare case-insensitively.
  expect((await edit('/project/docs/d.md')).deny).toContain('claimed by @dan')
  expect((await edit('/project/shared/s.md', 'dan-1')).deny).toContain('claimed by @alice')

  // R4: a guard that throws (a malformed roster entry) refuses edits but lets board commands through.
  const alice = state.members.alice as Record<string, unknown>
  alice.paths = 5
  await bash(`python3 /p/board.py "${OWNED}" read alice`)
  await clock.advance(5000)
  expect((await edit('/project/src/alice/a.ts')).deny).toContain('could not check')
  expect((await bash(`python3 /p/board.py "${OWNED}" read alice`)).deny).toBeUndefined()
  alice.paths = 'src/alice,notes,Shared'

  // R4: a failed run lookup for a member the roster names (not yet cached) also fails closed.
  // A member the owned roster names keeps its guard when the run lookup throws or exits with an error.
  for (const fail of [() => { lookupFails = true }, () => { lookupExits = true }]) {
    fail()
    expect((await edit('/project/src/bob/b.ts', 'exp-1')).deny).toContain('read-only')
    expect((await bash('git commit -m x')).deny).toContain('Shared-checkout writers')
    expect((await bash(`python3 /p/board.py "${OWNED}" read exp`, 'exp-1')).deny).toBeUndefined()
    lookupFails = lookupExits = false
  }
})

test('a retired member whose build is still running in its worktree is reported with the processes to stop', async ($, on) => {
  const state = swarmOf({
    parser: { role: 'worker', id: 'a1b2', isolated: '1', last_read_seq: 1 } as Record<string, unknown>,
    shared: { role: 'worker', id: 'c3d4', isolated: '0', last_read_seq: 1 } as Record<string, unknown>,
  })
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  on('process.run', (_, e) => {
    if (e.argv[0] === 'lsof') {
      return answer('p101\nn/project\np202\nn/project/.claude/worktrees/agent-a1b2/Tests\np303\nn/project/.claude/worktrees/agent-a1b2c3\np404\nn/project/.claude/worktrees/agent-a1b2\n')
    }
    if (e.argv[0] === 'ps') return answer(e.argv.at(-1) === '202,404' ? '  202 /usr/bin/xcodebuild\n  404 /bin/zsh\n' : '')
    return answer(board(e))
  })
  // the agent itself has ended: only what it launched is left
  on('agent.list', () => ({ value: [] }))
  on('tool.call', (_, e) => {
    const retiring = e.tool === 'Bash' ? /(?:member (parser|shared) killed=1|replace (shared) )/.exec(String(e.command))?.slice(1).find(Boolean) as 'parser' | 'shared' | undefined : undefined
    if (retiring) state.members[retiring].killed = '1'
    return { result: {} }
  })
  mock.clock(on)

  await drives($)
  const gone = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" member parser killed=1` })
  expect(gone.context?.join('\n')).toContain('@parser was retired, but 2 processes it started are still running in its worktree: 202 (xcodebuild), 404 (zsh)')
  expect(gone.context?.join('\n')).toContain('kill 202 404')
  expect(gone.context?.join('\n')).not.toContain('303')
  // a shared writer's build cannot be attributed: said when it is replaced, and not when it is simply removed
  const removed = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" member shared killed=1` })
  expect(removed.context?.join('\n') ?? '').not.toContain('@shared was retired')
  const other = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" replace shared shared-2` })
  expect(other.context?.join('\n')).toContain('@shared was retired. A build or test it started in the shared folder cannot be told')
})

test('a member whose agent ended without a report is flagged while others work, and the coordinator hears once', async ($, on) => {
  const state = {
    title: 'Demo swarm', policy: EVERY_WAKE,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 4 },
      quiet: { role: 'worker', id: 'q1', last_read_seq: 1 },
      asker: { role: 'worker', id: 'k1', last_read_seq: 2 },
      busy: { role: 'worker', id: 'b1', last_read_seq: 3 },
      done: { role: 'worker', id: 'd1', last_read_seq: 4 },
    },
  }
  const hint = (ready = false) => ({ type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready, blocked_on: [], asked: 0, unreachable: false })
  const { seen, answer, board } = owning(on, {
    board: () => posts(
      { agent: 'coordinator', to: ['quiet'], text: '@quiet BRIEF' },
      { agent: 'coordinator', to: ['asker'], text: '@asker BRIEF' },
      { agent: 'coordinator', to: ['busy'], text: '@busy BRIEF' },
      { agent: 'coordinator', to: ['done'], text: '@done BRIEF' },
      { agent: 'asker', to: ['coordinator'], text: '@coordinator which file?' },
      { agent: 'done', to: ['coordinator'], text: 'READY\nall done' },
    ),
    roster: () => JSON.stringify(state),
  })
  on('process.run', (_, e) => {
    const stdout = board(e)
    return answer(e.argv[3] === 'attention'
      ? JSON.stringify({
        items: [{ kind: 'question', member: 'coordinator', seq: 5, text: '@asker asked @coordinator in #5 and has no answer.' }],
        members: { quiet: hint(), asker: hint(), busy: hint(), done: hint(true) },
      })
      : stdout)
  })
  // quiet, asker and done have ended; busy is still at work
  idleHost(on, agent('q1', 'quiet', 'completed'), agent('k1', 'asker', 'completed'), agent('b1', 'busy'), agent('d1', 'done', 'completed'))
  const clock = mock.clock(on)
  const told = async () => (await toolCall($, { tool: 'Bash', command: 'ls' })).context?.join('\n') ?? ''

  await drives($)
  await clock.advance(2000)
  // a turn may have just ended: nothing is said within the first minute
  expect(await told()).not.toContain('stopped without reporting')
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-attention' })
  expect(await ui.find({ type: 'Text', text: /@quiet stopped without reporting/ })).toBeDefined()
  // any item can be put in front of the coordinator from the pane: a post it ignored, and a member that went quiet
  expect((await ui.find({ key: 'attention-ask-question-coordinator-5' }))?.props.label).toBe('Tell coordinator')
  await ui.press({ key: 'attention-ask-question-coordinator-5' })
  expect(seen.prompts.at(-1)).toContain('Swarm: Needs your attention\n@asker asked @coordinator in #5 and has no answer. It is board post #5: read it with the board\'s show --post=5.')
  expect((await ui.find({ key: 'attention-ask-silent-quiet-1' }))?.props.label).toBe('Ask coordinator to handle')
  await ui.press({ key: 'attention-ask-silent-quiet-1' })
  expect(seen.prompts.at(-1)).toContain('@quiet stopped without reporting')
  await ui.unmount()
  await clock.advance(62_000)
  // asked itself first (register.liveness.test.tsx); a wake the host does not deliver leaves it to the coordinator
  const notice = await told()
  expect(notice).toContain('@quiet stopped without reporting: its turn ended after reading #1')
  // a member that asked, one that is still working and one that reported are not flagged
  expect(notice).not.toMatch(/@(asker|busy|done) stopped/)
  await clock.advance(62_000)
  expect(await told()).not.toContain('stopped without reporting')
})

// The tests below are named for the findings of the 2026-11-21 bug analysis they pin. They run on the test kit's
// engine, not a live one.

test('F3: the shared-checkout commit guard reads a commit however it is quoted, wrapped, nested or pointed elsewhere', async ($, on) => {
  const state = swarmOf({ alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 } })
  served(on, {
    stat: path => path === '/link' || path === '/project' ? { realPath: '/project' } : undefined,
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }),
    read: path => (path === '/project/.claude/worktrees/w/.git' ? 'gitdir: /project/.git/worktrees/w\n' : undefined),
    roster: () => JSON.stringify(state),
  })
  idleHost(on, agent('alice-1', 'alice'))
  // /link is another name for the checkout
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const bash = (command: string) => toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })
  for (const command of [
    // quoted and escaped words
    '"git" commit -m x', '\\git commit -m x', 'git "commit" -m x', "'git' 'commit'", '/usr/bin/git commit',
    // keywords and prefixes before the command
    'if git commit -m wip; then true; fi', 'while git commit -m x; do :; done', 'until git commit -m x; do :; done',
    'FOO=1 env git commit -m x', 'true; elif git commit; then :',
    // a repository named some other way than by the folder
    'cd /tmp/wt && git --git-dir /project/.git commit -m x', 'cd /tmp/wt && git --git-dir=/project/.git --work-tree=/project commit',
    'cd /tmp/wt && GIT_DIR=/project/.git git commit -m x', 'GIT_WORK_TREE=/project git -C /tmp/wt commit',
    // a folder that cannot be followed
    'cd -P src && git commit', 'cd /tmp/wt && cd - && git commit -m x', 'pushd src && git commit', 'cd /tmp/wt; popd; git commit -m x',
    // the checkout by another name
    'cd /link && git commit -m x', 'git -C /link/src commit',
    // commands inside substitutions, arithmetic and nested shells
    'echo "$(git commit -m x)"', 'x=`git commit -m x`', 'echo $((1 + $(git commit -m x | wc -l)))', 'diff <(git commit -m x) /dev/null',
    'echo "$(cd /tmp/wt; true)" && git commit -m "a; b"', 'bash -c "git commit -m x"', "sh -lc 'cd src && git commit'", 'eval "git commit -m x"',
    // what used to throw the scanner off the next line
    '(( 1 << 4 ))\ngit commit -m wip', "echo $'\\'' && git commit -m wip", "cat <<'EO'F\nbody\nEOF\ngit commit -m wip",
  ]) {
    expect((await bash(command)).deny, command).toContain('Shared-checkout writers')
  }
  for (const command of [
    'cd -P /tmp/wt && git commit -m x', 'pushd /tmp/wt && git commit', 'echo "$(cd /tmp/wt && git commit -m x)"',
    'bash -c "cd /tmp/wt && git commit -m x"', 'git log --grep commit', 'echo git commit', 'echo "git commit"',
    "echo '$(git commit)'", "cat <<'EOF'\ngit commit -m x\nEOF", 'git -C /project/.claude/worktrees/w commit -m x',
    '(( 1 << 4 ))\ngit status',
  ]) {
    expect((await bash(command)).deny, command).toBeUndefined()
  }
})

test('F4, F25, F28: an isolated member is guarded in its worktree wherever the coordinator runs, and only in its own', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    bob: { role: 'worker', id: 'bob-1', paths: 'src/bob', isolated: '1', last_read_seq: 1 },
    carol: { role: 'worker', id: 'carol-1', paths: 'src/carol', isolated: '1', last_read_seq: 1 },
    ver: { role: 'verifier', id: 'ver-1', last_read_seq: 1 },
    exp: { role: 'worker', id: 'exp-1', profile: 'explorer', writes: '0', last_read_seq: 1 },
  })
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }),
    // the coordinator's own conversation runs in a worktree of the main checkout
    read: path => (path === '/project/.git' ? 'gitdir: /main/.git/worktrees/coordinator\n' : undefined),
    roster: () => JSON.stringify(state),
  })
  on('agent.list', () => ({
    value: ['alice', 'bob', 'carol', 'ver', 'exp'].map(n => ({ id: `${n}-1`, description: `@${n}`, type: n === 'ver' ? 'swarm:verifier' : n === 'exp' ? 'swarm:explorer' : 'swarm:worker', status: 'running' })) as never,
  }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const edit = async (file_path: string, agentId: string) => (await toolCall($, { tool: 'Edit', file_path, old_string: 'a', new_string: 'b', agentId })).deny
  const own = '/main/.claude/worktrees/agent-bob-1'
  // F4: beside the coordinator's worktree, under the main checkout, the roster's rules still hold
  expect(await edit(`${own}/src/bob/b.ts`, 'bob-1')).toBeUndefined()
  expect(await edit(`${own}/src/alice/a.ts`, 'bob-1')).toContain('claimed by @alice')
  expect(await edit(`${own}/README.md`, 'bob-1')).toContain('claimed paths')
  expect(await edit(`${own}/src/bob/b.ts`, 'ver-1')).toContain('read-only')
  // CR3-3: the main checkout itself is blocked for isolated writers even from a linked worktree; unrelated folders stay outside
  expect(await edit('/main/src/bob/b.ts', 'bob-1')).toContain('isolated to its own worktree')
  expect(await edit('/elsewhere/.claude/worktrees/agent-bob-1/README.md', 'bob-1')).toBeUndefined()
  // F28: a worker has the board command, a specialist the board tool
  expect(await edit(`${own}/.swarm/x`, 'bob-1')).toBe('Direct edits inside .swarm/ are not allowed. Read and post with the board tool, or the board command (board.py) in Bash.')
  expect(await edit('/project/.swarm/x', 'exp-1')).toBe('Direct edits inside .swarm/ are not allowed. Use the board tool to read or post.')
  // F25: a worktree is edited by its own member only
  expect(await edit('/project/.claude/worktrees/bob/src/alice/a.ts', 'alice-1')).toContain("cannot edit inside another member's worktree")
  expect(await edit('/main/.claude/worktrees/agent-carol-1/src/bob/b.ts', 'bob-1')).toContain("cannot edit inside @carol's worktree")
  expect(await edit('/main/.claude/worktrees/agent-carol-1/src/carol/c.ts', 'carol-1')).toBeUndefined()
})

test('F25: a pause typed for a run this conversation does not own halts nobody here', async ($, on) => {
  const other = '/project/.swarm/other-20261116-101010'
  const { answer, board } = owning(on, {
    board: () => '',
    roster: () => JSON.stringify({ title: 'Other', paused: 'by its own coordinator', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, zed: { role: 'worker', id: 'zed-1', last_read_seq: 0 } } }),
  })
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? other : board(e)))
  idleHost(on, agent('zed-1', 'zed'))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${other}" pause` })
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'zed-1' } as never)).deny).toBeUndefined()
})

test('a retired agent whose run was archived is still refused its tools', async ($, on) => {
  const archived = '/project/.swarm/archive/old-20261116-101010'
  const { answer, board } = owning(on, {
    board: () => '',
    roster: () => JSON.stringify({ title: 'Old', closed: true, members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, zed: { role: 'worker', id: 'zed-1', killed: '1', last_read_seq: 0 } } }),
  })
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? archived : board(e)))
  idleHost(on, agent('zed-1', 'zed'))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/a.ts', old_string: 'a', new_string: 'b', agentId: 'zed-1' })).deny).toBeDefined()
})

test('a member\'s Posts press does not undo a tab press the person made while it was still reading', async ($, on) => {
  served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on, agent('a1', 'parser'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await ui.press({ key: 'tab-members' })
  // The Posts press is still on its way to the board when the person presses Graph: its last write would take the pane
  // back to the Board with a filter set, so it is dropped instead.
  const feeding = ui.press({ key: 'feed-parser' })
  await ui.press({ key: 'tab-graph' })
  await feeding
  expect(await ui.find({ type: 'Text', text: /@parser → @verifier/ })).toBeDefined()
  await ui.unmount()
})

test('a card with no detail of its own inks its line by the state it is in, never by an empty verdict', async ($, on) => {
  const roster = JSON.stringify({
    title: 'Demo swarm',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 2 },
      parser: { role: 'worker', id: 'a1', last_read_seq: 2 },
      old: { role: 'worker', killed: '1', last_read_seq: 0 },
    },
  })
  served(on, { board: () => BOARD, roster: () => roster })
  idleHost(on, agent('a1', 'parser'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(2000)
  await ui.press({ key: 'tab-members' })
  // Every drawing of the line's alt, the state dot's beside the line's own icon.
  const arts = async (alt: string) => (await ui.findAll({ type: 'Svg' })).filter(svg => svg.props.alt === alt).map(svg => String(svg.props.source))
  // A working member's line is its state's own, so it draws the ink of a working member and the state's icon: an empty
  // detail is no warning, and its line alone names the state.
  const working = await ui.find({ type: 'Text', text: /^working$/ })
  expect(working?.props.color).toBe('success')
  expect(await arts('working')).toContain(semanticIcon('info'))
  expect(await arts('working')).not.toContain(semanticIcon('warn'))
  // A retired one is inactive, not failed: neither the error colour nor the error icon, which the stored-detail
  // branches (LAST_REPORT, a verdict) still give a member that reported.
  const retired = await ui.find({ type: 'Text', text: /^retired$/ })
  expect(retired?.props.color).toBe('subtle')
  expect(await arts('retired')).not.toContain(semanticIcon('error'))
  expect(await arts('retired')).toContain(semanticIcon('info'))
  await ui.unmount()
})

test('a run an agent coordinates draws its leader and its coordinator on cards of their own and says who has the run; any other run draws neither', async ($, on) => {
  const state = {
    title: 'Demo', policy: { coordinator: 'agent' } as Record<string, string>, usage: { tokens: { coordinator: 9000, lead: 4000 } },
    members: {
      coordinator: { role: 'coordinator', id: 'c1', held: 121_000, last_read_seq: 0 } as Record<string, unknown>,
      parser: { role: 'worker', id: 'a1', last_read_seq: 0 },
    },
  }
  served(on, { board: () => BOARD, roster: () => JSON.stringify(state) })
  idleHost(on, agent('c1', 'coordinator: runs the board', 'waiting', 'coordinator'), agent('a1', 'parser'))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" plan` })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'run-details' })
  const holder = async (): Promise<string | undefined> => (await ui.find({ key: 'run-holder' }))?.text
  const drawn = async (text: RegExp): Promise<boolean> => await ui.find({ type: 'Text', text }) !== undefined
  // At its restart size and at rest: the header and its card say the handover comes next, and the meter says against what.
  expect(await holder()).toBe('hands over to a fresh coordinator next · context 121k · restarts at 120k')
  expect([await drawn(/^Leader$/), await drawn(/^@coordinator$/), await drawn(/^hands over to a fresh coordinator next$/)]).toEqual([true, true, true])
  expect(await drawn(/^context 121k · restarts at 120k$/)).toBe(true)
  expect([await drawn(/^standing by · 4k tokens$/), await drawn(/^waiting · 9k tokens$/)]).toEqual([true, true])
  // The team's groups hold the team alone: the coordinator is on no second card.
  expect((await ui.findAll({ type: 'Text', text: /^@?coordinator$/ })).length).toBe(1)
  // Its agent could not be reached: the leader has the run again, on the header and on both cards.
  Object.assign(state.members.coordinator, { id: undefined, held: undefined, former: ['c1'], revoked: 'unreachable' })
  await clock.advance(2000)
  expect(await holder()).toBe('could not be reached; no longer has the run')
  expect([await drawn(/^has the run/), await drawn(/^could not be reached; no longer has the run$/), await drawn(/^context /)]).toEqual([true, true, false])
  // The same run, coordinated by this conversation: nothing of the two cards or the line.
  state.policy = {}
  Object.assign(state.members.coordinator, { former: undefined, revoked: undefined })
  await clock.advance(2000)
  expect([await drawn(/^Leader$/), await drawn(/has the run/), await drawn(/^context /), await holder()]).toEqual([false, false, false, undefined])
  await ui.unmount()
})
