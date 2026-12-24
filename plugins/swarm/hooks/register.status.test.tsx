import { expect, mock, test, type Engine } from 'claude-code/testing'
import { OWNED, PANE, agent, demoPane, drives, owning, posts, toolCall, type Draft, type On } from './register.fixtures'
import { GOAL_VIEWS } from './goals'
import { RESTART_AT } from './lease'
import { compact } from './text'

const LANDED_AT = 1_798_113_286
const COMMIT = '69f4fb7ef79505250b7018ab407e7c4c31425efb'
const POLL_MS = 2000

interface Notice { readonly text: string; readonly key?: string }
interface Told { readonly status: (string | undefined)[]; readonly notices: Notice[]; readonly events: string[] }
/** What the host was asked to show the person: the pinned line and the system's own notices. */
function told(on: On): Told {
  const seen: Told = { status: [], notices: [], events: [] }
  on('ui.status', (_, e) => { seen.status.push(e.text); return { value: undefined } })
  on('ui.notify', (_, e) => { seen.notices.push({ text: e.text, key: e.key }); return { value: { isSent: true, channel: 'desktop' } as never } })
  return seen
}

interface Run { title: string; closed?: boolean; paused?: string; paused_by?: string; started_at: number; limits: Record<string, string>; usage: { tokens: Record<string, number> }; policy: Record<string, string>; members: Record<string, Record<string, unknown>> }
/** A run an agent coordinates, with one worker, whose attention report the test sets field by field. */
function ledRun(on: On, options: { coordinator?: 'agent' | 'session'; atClock?: () => Promise<void> } = {}) {
  const state: Run = {
    title: 'Finish the export', started_at: 1, limits: { budget: '5000000' }, usage: { tokens: { lead: 800_000, coordinator: 400_000, w: 1_700_000 } },
    policy: { coordinator: options.coordinator ?? 'agent', close: 'user' },
    members: { coordinator: { role: 'coordinator', ...(options.coordinator !== 'session' && { id: 'co-1', held: 58_000 }), last_read_seq: 9 }, wiring: { role: 'worker', id: 'w-1', last_read_seq: 9 } },
  }
  const report: Record<string, unknown> = { items: [], members: { wiring: { ready: false } }, quiet: null, policy: { ...state.policy, accept: 'coordinator' },
    goals: { registered: true, items: [
      { id: 'parser', label: 'Dates parse', state: 'work', owners: ['wiring'], seq: 0, why: '' },
      { id: 'push', label: 'Pushed to the PR', state: 'todo', owners: [], seq: 0, why: '' }] }, landed: null }
  const list: Draft[] = [{ agent: 'lead', to: ['coordinator'], text: '@coordinator BRIEF' }, { agent: 'coordinator', to: ['wiring'], text: '@wiring BRIEF' }]
  const agents = [agent('co-1', 'coordinator', 'running', 'coordinator'), agent('w-1', 'wiring')]
  const seen = told(on)
  const engine = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  const board = { isDown: false }
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'attention') return engine.answer(engine.board(e))
    return board.isDown ? { value: { exitCode: 1, stdout: '', stderr: 'locked', isStdoutTruncated: false, isStderrTruncated: false } } : engine.answer(JSON.stringify(report))
  })
  on('agent.list', () => ({ value: agents as never }))
  on('tool.call', () => ({ result: {} }))
  // `atClock` runs before each look at the clock is answered. Cast: the wrapper takes the one event the clock names here.
  const { atClock } = options
  const clock = mock.clock(!atClock ? on : ((name: string, answer: (...asked: unknown[]) => unknown) =>
    on(name as 'clock.now', (async (...asked: unknown[]) => { if (name === 'clock.now') await atClock(); return answer(...asked) }) as never)) as On)
  const rest = (): void => { for (const one of agents) one.status = 'completed' }
  /** One change on the board, and the poll that reads it. */
  const next = async (change: () => void): Promise<void> => {
    change()
    state.members.coordinator!.last_read_seq = Number(state.members.coordinator!.last_read_seq) + 1
    await clock.advance(POLL_MS)
    await clock.advance(1)
  }
  return { ...engine, state, report, list, clock, rest, next, told: seen, down: board }
}
const opened = async ($: Engine, run: ReturnType<typeof ledRun>): Promise<void> => {
  await drives($)
  await run.clock.advance(POLL_MS)
}
const landing = (over: Record<string, unknown> = {}) => ({ candidate: 'b2f6e0ad987541bd', commit: COMMIT, at: LANDED_AT, final: true, ...over })

// The analysed run of 2026-12-24: a shared candidate landed by `commit`, so no post on the board carries an approval,
// the coordinator's agent ended, and nobody told the user.
test('a landing that no post announces is told once by the plugin, with no prompt and no model step', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  expect(run.told.status.at(-1)).toContain('1 member working, 0 of 1 ready · 0 of 2 goals done · 2.9M of 5.0M tokens')

  // Landed, and the coordinator is still in its turn: it may yet record the push.
  await run.next(() => { run.report.landed = landing(); run.report.resting = true })
  expect(run.seen.toasts.filter(text => text.includes('landed'))).toEqual([])

  await run.next(() => {
    run.rest()
    run.report.goals = { registered: true, items: [
      { id: 'parser', label: 'Dates parse', state: 'landed', owners: ['wiring'], seq: 2, why: '' },
      { id: 'push', label: 'Pushed to the PR', state: 'todo', owners: [], seq: 0, why: '' }] }
  })
  const words = 'Swarm: the work landed as 69f4fb7. Next: /swarm-approve close, or ask for more. 1 of 2 goals done. Not done: Pushed to the PR.'
  expect(run.seen.toasts.filter(text => text.includes('landed'))).toEqual([words])
  expect(run.told.notices).toEqual([{ text: words, key: 'swarm-close' }])
  expect(run.told.status.at(-1)).toContain('needs you: the work landed as 69f4fb7 · 1 of 2 goals done')

  await run.next(() => undefined)
  expect(run.told.notices.length).toBe(1)
  expect(run.seen.prompts).toEqual([])

  // A follow-up: the run is at work again, and its own landing is news of its own.
  await run.next(() => { run.report.landed = landing({ final: false }) })
  expect(run.told.status.at(-1)).not.toContain('needs you')
  await run.next(() => { run.report.landed = landing({ candidate: 'next' }) })
  expect(run.told.notices.length).toBe(2)
  expect(run.seen.prompts).toEqual([])
})

test('a spent budget, an approval owed and a returned role are each told once, and a second pause again', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const kinds = (): (string | undefined)[] => run.told.notices.map(notice => notice.key)
  await run.next(() => { run.rest(); run.report.ready_to_accept = 'c1'; run.report.accept = 'user'; run.report.policy = { ...run.state.policy, accept: 'user' } })
  expect(kinds()).toEqual(['swarm-accept'])
  expect(run.told.status.at(-1)).toContain('needs you: the work is verified and waits for approval')
  await run.next(() => { run.report.ready_to_accept = null; run.state.paused = 'stopped to ask'; run.state.paused_by = 'pause' })
  expect(run.told.status.at(-1)).toContain('paused: stopped to ask · ')
  await run.next(() => { delete run.state.paused })
  await run.next(() => { run.state.paused = 'stopped to ask' })
  expect(kinds()).toEqual(['swarm-accept', 'swarm-pause', 'swarm-pause'])
  await run.next(() => { run.state.usage.tokens.w = 9_000_000; run.state.paused_by = 'budget' })
  expect(kinds().at(-1)).toBe('swarm-budget')
  expect(run.told.status.at(-1)).toContain('needs you: the token budget is spent')
  await run.next(() => {
    delete run.state.paused
    run.state.usage.tokens.w = 1
    run.state.members.coordinator = { role: 'coordinator', last_read_seq: 20, revoked: 'unreachable', former: ['co-1'] }
  })
  expect(kinds().at(-1)).toBe('swarm-returned')
  expect(run.seen.toasts.filter(text => text.includes('could not be reached')).length).toBe(1)
})

test('the pinned line follows the run through its checks and goes with it', async ($, on) => {
  const run = ledRun(on, { coordinator: 'session' })
  await opened($, run)
  const line = (): string | undefined => run.told.status.at(-1)
  const now = run.clock.now() / 1000
  const check = (state: string, more: Record<string, unknown> = {}) => ({ candidate: 'c1', token: 't1', state, queued: now, started: null, finished: null, reason: null, class: null, tries: 1, ...more })
  run.rest()
  await run.next(() => { run.report.check = check('queued') })
  expect(line()).toContain('checks queued <1m')
  await run.next(() => { run.report.check = check('running', { started: now, step: { index: 2, count: 5, command: 'swift test', started: now } }) })
  expect(line()).toContain('checks running <1m (2 of 5: swift test)')
  // Its age alone moves the line, with nothing on the board changed.
  await run.clock.advance(61_000)
  expect(line()).toContain('checks running 1m (2 of 5')
  await run.next(() => { run.report.check = check('code-failure') })
  expect(line()).toContain('checks failed')
  await run.next(() => { run.report.check = check('green'); run.report.ready_to_accept = 'c1' })
  expect(line()).toContain('verified, landing')
  // A board that gives no report is said to give none: its waiting would be a guess.
  await run.next(() => { run.down.isDown = true })
  expect(line()).toContain('nobody working, and the board\'s report could not be read')
  await run.next(() => { run.state.closed = true })
  expect(line()).toBe(undefined)
})

test('a conversation that drives no run is shown no line and told nothing', async ($, on) => {
  const seen = told(on)
  demoPane(on, () => posts({ agent: 'coordinator', to: [], text: 'started' }), () => JSON.stringify({ title: 'Theirs', members: { coordinator: { role: 'coordinator' } } }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(POLL_MS * 2)
  expect([seen.status, seen.notices]).toEqual([[], []])
})

test('the pane opens on what waits for the person, and its Goals tab lists each goal with its evidence', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await run.next(() => {
    run.rest()
    run.report.landed = landing()
    run.report.goals = { registered: true, items: [
      { id: 'parser', label: 'Dates parse', state: 'landed', owners: ['wiring'], seq: 2, why: '' },
      { id: 'docs', label: 'The docs are right', state: 'open', owners: ['wiring'], seq: 2, why: 'not covered: the index' }] }
  })
  // Everything drawn, in its order on the pane.
  const text = async (): Promise<string> => JSON.stringify(await pane.findAll({}))
  expect(await text()).toContain('NEEDS YOU')
  const drawn = await text()
  expect(drawn.indexOf('NEEDS YOU')).toBeLessThan(drawn.indexOf('Finish the export'))
  expect(await text()).toContain('leader 800k · coordinator 400k · team 1.7M')
  expect(await text()).toContain(`context 58k · restarts at ${compact(RESTART_AT)}`)
  await pane.press({ key: 'tab-goals' })
  await run.clock.advance(1)
  for (const part of ['Goals 1/2', '1 of 2 goals done', 'Dates parse', GOAL_VIEWS.open.word, 'not covered: the index', 'Open post #2']) expect(await text()).toContain(part)

  // The close is the person's: no item of theirs offers to ask the coordinator for it.
  await pane.press({ key: 'tab-attention' })
  expect(await text()).toContain('READY TO CLOSE')
  expect(await pane.find({ key: 'attention-ask-lead-close-lead-0' })).toBe(undefined)
  await pane.press({ key: 'tab-goals' })
  // Minimised, the pane still says so; the band drops its line where only the button has room.
  const widget = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  expect(await widget.find({ type: 'Text', text: 'Needs you' })).toBeDefined()
  await widget.unmount()
  const bandLines = await Promise.all([60, 34].map(async bodyColumns => {
    const band = await $.ui.mount({
      component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop',
      props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 3, bodyColumns, scroll: { offset: 0, bodyRows: 3 }, view: {} },
    })
    const line = (await band.find({ key: 'swarm-band-line' }))?.text
    await band.unmount()
    return line
  }))
  expect(bandLines).toEqual([expect.stringContaining('the work landed as 69f4fb7'), undefined])

  // A pause somebody made is no call for help: it says so, with the reason given.
  await run.next(() => { run.state.paused = 'stopped to ask'; run.state.paused_by = 'pause' })
  const banner = async (): Promise<string | undefined> => (await pane.find({ key: 'needs-you' }))?.text
  expect(await banner()).toStartWith('PAUSEDThe run is pausedstopped to ask')
  await run.next(() => { delete run.state.paused })
  expect(await banner()).toStartWith('NEEDS YOUThe work landed as 69f4fb7')

  await run.next(() => { run.report.goals = { registered: false, items: [{ id: 'wiring', label: 'the export wiring', state: 'work', owners: ['wiring'], seq: 0, why: '' }] } })
  expect(await text()).toContain('No goals were registered')
  expect(await text()).toContain('the export wiring')

  // What the verifier could not vouch for is on its verdict; one that covered everything has nothing to say.
  await run.next(() => {
    for (const listed of [{ unread: [], unguarded: [] }, { unread: ['Tests/ExportTests.swift'], unguarded: ['the retry'] }]) {
      run.list.push({ agent: 'verifier', to: ['coordinator'], text: 'the pass', outcome: 'pass', candidate: 'c1', ask: false, ...listed })
    }
  })
  await pane.press({ key: 'tab-board' })
  expect((await pane.findAll({ type: 'Text', text: /^(?:Not read by the verifier|No test confirmed)/ })).map(line => line.text))
    .toEqual(['Not read by the verifier: Tests/ExportTests.swift', 'No test confirmed to guard: the retry'])
})

test('a line drawn for a run this conversation has left is not pinned', async ($, on) => {
  let calls = 0, heldAt = 0
  let open = (): void => undefined
  const run = ledRun(on, { atClock: async () => {
    calls++
    if (calls === heldAt) await new Promise<void>(resolve => { open = resolve })
  } })
  await opened($, run)
  const before = calls
  await run.clock.advance(POLL_MS)
  const inOnePoll = calls - before
  expect(inOnePoll).toBeGreaterThan(0)
  heldAt = calls + inOnePoll  // the poll's last look at the clock is the line's own
  run.state.usage.tokens.w = 3_700_000
  await run.clock.advance(POLL_MS)
  const pinned = run.told.status.length
  await $.session.start({ cwd: '/elsewhere', surface: 'desktop', isInteractive: true })
  open()
  await run.clock.advance(1)
  expect(run.told.status.slice(pinned).filter(Boolean)).toEqual([])
})

test('the leader registers the goals and asks how they stand, before an agent coordinates the run and after', async ($, on) => {
  const run = ledRun(on)
  delete run.state.members.coordinator!.id  // as `init` leaves it: no coordinator was started yet
  await opened($, run)
  const asks = (...options: string[]) => toolCall($, { tool: 'mcp__swarm__board', action: 'goals', ...(options.length && { options }) })
  expect((await asks('parser=Dates parse')).deny).toBe(undefined)
  await run.next(() => { run.state.members.coordinator!.id = 'co-1' })
  expect((await asks('docs=The docs are right')).deny).toBe(undefined)
  expect((await asks()).deny).toBe(undefined)
  expect(run.seen.commands.filter(command => command.startsWith('goals'))).toEqual(['goals parser=Dates parse', 'goals docs=The docs are right', 'goals'])
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'member', name: 'wb' })).deny).toContain('an agent coordinates this run')
})

test('goals are the coordinator\'s to register: a member is refused, and the options reach the board as typed', async ($, on) => {
  const run = ledRun(on, { coordinator: 'session' })
  await opened($, run)
  await toolCall($, { tool: 'mcp__swarm__board', action: 'goals', options: ['parser=Dates parse', 'done=push:https://example.test/pull/7'] })
  expect(run.seen.commands).toContain('goals parser=Dates parse done=push:https://example.test/pull/7')
  const refused = await toolCall($, { tool: 'mcp__swarm__board', action: 'goals', options: ['done=push:trust me'], agentId: 'w-1' })
  expect(refused.deny).toBeTruthy()
  const typed = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" goals done=push:x`, agentId: 'w-1' })
  expect(typed.deny).toContain('coordinator')
})
