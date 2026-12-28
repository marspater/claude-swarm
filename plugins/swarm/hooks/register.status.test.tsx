import { expect, mock, test, type Engine } from 'claude-code/testing'
import { OWNED, PANE, agent, demoPane, drives, owning, posts, statusLines, toolCall, type Draft, type On } from './register.fixtures'
import { GOAL_VIEWS } from './goals'
import { RESTART_AT } from './lease'
import { toggleSwitch } from './palette'
import { checkDetail, standingOf } from './status'
import { compact } from './text'

const LANDED_AT = 1_798_113_286
const COMMIT = '69f4fb7ef79505250b7018ab407e7c4c31425efb'
const POLL_MS = 2000

interface Notice { readonly text: string; readonly key?: string }
interface Told { readonly status: (string | undefined)[]; readonly notices: Notice[]; readonly events: string[] }
/** What the host was asked to show the person: the pinned line, as the fixture records it in STATUS, and the system's own notices. */
function told(on: On, status: Told['status']): Told {
  const seen: Told = { status, notices: [], events: [] }
  on('ui.notify', (_, e) => { seen.notices.push({ text: e.text, key: e.key }); return { value: { isSent: true, channel: 'desktop' } as never } })
  return seen
}

interface Run { title: string; estimate?: unknown; closed?: boolean; paused?: string; paused_by?: string; started_at: number; limits: Record<string, string>; usage: { tokens: Record<string, number> }; policy: Record<string, string>; members: Record<string, Record<string, unknown>> }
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
  const engine = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  const seen = told(on, engine.seen.status)
  const board = { isDown: false }
  on('process.run', (_, e) => {
    const [action, ...args] = e.argv.slice(3)
    // As the board raises: an increment onto the budget or the envelope as saved then, or the figure itself.
    const raise = action === 'limit' ? /^(budget|budget_envelope)=(\+?)(\d+)$/.exec(args.at(-1) ?? '') : null
    if (raise) state.limits[raise[1]!] = String(Number(raise[3]) + (raise[2] ? Number(state.limits[raise[1]!]) : 0))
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
  return { ...engine, state, report, list, agents, clock, rest, next, told: seen, down: board }
}
const opened = async ($: Engine, run: ReturnType<typeof ledRun>): Promise<void> => {
  await drives($)
  await run.clock.advance(POLL_MS)
}
const landing = (over: Record<string, unknown> = {}) => ({ candidate: 'b2f6e0ad987541bd', commit: COMMIT, at: LANDED_AT, final: true, ...over })

// Seen 2026-12-25: with the pane open the pinned line went into Crab Buddy's row, which then dropped its own ground
// and left the crab on the app's gray card.
test('the app pins no line while the pane shows it, and pins it again when the pane goes', async ($, on) => {
  const run = ledRun(on)
  let isPaneShown = false
  on('ui.panes', () => ({ value: isPaneShown ? [{ id: 'swarm', title: 'Swarm Board', isShown: true, isPlaced: true, isFocused: false }] : [] }))
  await opened($, run)
  const line = run.told.status.at(-1)
  expect(line).toContain('1 member working')
  const band = { component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop', props: { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 3, bodyColumns: 60, scroll: { offset: 0, bodyRows: 3 }, view: {} } } as const
  const drawn = async (): Promise<void> => {
    await (await $.ui.mount(band)).unmount()
    await run.clock.advance(1)
  }
  await drawn()
  expect(run.told.status.at(-1)).toBe(line)

  isPaneShown = true
  await drawn()
  expect(run.told.status.at(-1)).toBeUndefined()
  // A line that changes behind the open pane stays unpinned.
  await run.next(() => { run.state.usage.tokens.w = 1_900_000 })
  expect(run.told.status.at(-1)).toBeUndefined()

  isPaneShown = false
  await drawn()
  expect(run.told.status.at(-1)).toContain('3.1M of 5.0M tokens')
})

// Seen on 0.10.0: after a switch of chats the pane was gone for a while. The run's log says when it came back; its
// closing is logged the same way with who closed it, which the test kit does not raise through the plugin's hook.
test('the run logs the pane opening', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  await $.command.run({ command: 'swarm-board', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  expect(run.seen.commands.filter(command => command.includes('event pane')).at(-1)).toContain('"opened":true')
})

test('the run logs each client that joins or leaves the session, and whether the pane was open then', async ($, on) => {
  const run = ledRun(on)
  let host: 'none' | 'shown' | 'fails' = 'none'
  let looks = 0
  on('ui.panes', () => {
    looks++
    if (host === 'fails') throw new Error('no panes')
    return { value: host === 'shown' ? [{ id: 'swarm', title: 'Swarm Board', isShown: true, isPlaced: false, isFocused: false }] : [] }
  })
  const passed: unknown[] = []
  on('session.attach', (_, e) => { passed.push(e); return { clientId: e.clientId } })
  on('session.detach', (_, e) => { passed.push(e); return { clientId: e.clientId } })
  const joins = { surface: 'desktop', clientId: 'the-client' } as const
  const leaves = { ...joins, reason: 'detach' } as const
  const told = (): unknown[] => run.seen.commands.filter(command => command.startsWith('event pane ')).map(command => JSON.parse(command.slice('event pane '.length)))
  // With no run of this conversation's there is no log, and the host is not even asked for its panes.
  await $.session.attach(joins)
  await $.session.detach(leaves)
  expect([looks, told()]).toEqual([0, []])
  // The pane opens with the run.
  await opened($, run)
  const before = told().length
  host = 'shown'
  expect(await $.session.detach(leaves)).toEqual({ clientId: 'the-client' })
  await run.clock.settle()
  // Minimised, nothing of the pane is in view: Swarm's own record says it is not open.
  await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  host = 'none'
  expect(await $.session.attach(joins)).toEqual({ clientId: 'the-client' })
  await run.clock.settle()
  host = 'fails'
  await $.session.detach({ ...leaves, reason: 'end' })
  await run.clock.settle()
  expect(told().slice(before)).toEqual([
    { detached: 'desktop', reason: 'detach', open: true, host: { shown: true, placed: false } },
    { attached: 'desktop', open: false, host: 'none' },
    { detached: 'desktop', reason: 'end', open: false, host: 'unread' },
  ])
  expect(passed).toMatchObject([joins, leaves, leaves, joins, { ...leaves, reason: 'end' }])
  expect(run.seen.commands.join()).not.toContain('the-client')
})

// Seen 2026-12-25: 42 lines "A hook blocked a background message" in one run, one for every closing report stopped
// at `prompt.submit`. What the sender alone settles is taken where the message arrives, which shows the person nothing.
test("the coordinator's own closing words are taken as they arrive, and a member's go on", async ($, on) => {
  const run = ledRun(on)
  on('session.receive', (_, e) => ({ text: e.text }))
  await opened($, run)
  const ends = (): string[] => run.seen.commands.filter(command => command.includes('turn-end'))
  const words = (from: string, said: string): string => `<agent-message from="${from}">\n[Subagent hand-back] ${said}\n</agent-message>`
  // Cast: the kit raises the event as the host does; its result is the hook's own answer.
  const arrive = (text: string, agentId?: string) => $.session.receive({ origin: { kind: 'peer' }, text, ...(agentId && { agentId }) } as never) as Promise<{ consumed?: string; text?: string }>
  const taken = await arrive(words('co-1', 'The run rests until a member reports.'))
  expect(taken.consumed).toContain("the coordinator's turn ended")
  expect(ends().at(-1)).toContain('"via":"receive"')
  expect(ends().at(-1)).toContain('The run rests until a member reports.')
  // A member's words are judged where they enter, as before; so is anything delivered to an agent.
  expect((await arrive(words('w-1', 'READY: the dates parse.'))).consumed).toBeUndefined()
  expect((await arrive(words('co-1', 'Told to a member.'), 'w-1')).consumed).toBeUndefined()
  expect(ends().length).toBe(1)
})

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
  expect(line()).toContain('waiting to check the work, <1m')
  // Seen in a run on 0.10.0: the line held the step's shell command, cut mid-word. It names the step, never the command.
  const command = "cd app && IINA_APP='/private/tmp/claude-501/build/IINA.app' scripts/verify.sh --app --sanitize=thread"
  await run.next(() => { run.report.check = check('running', { started: now, step: { index: 2, count: 5, command, started: now } }) })
  expect(line()).toContain('checking the work: step 2 of 5, <1m · ')
  expect(line()).not.toContain('cd app')
  expect(checkDetail({ isClosed: false, check: check('running', { started: now, step: { index: 2, count: 5, command, started: now } }) as never })).toBe(`step 2 of 5: ${command}`)
  expect(checkDetail({ isClosed: false, check: check('queued') as never })).toBe('')
  // Its age alone moves the line, with nothing on the board changed.
  await run.clock.advance(61_000)
  expect(line()).toContain('checking the work: step 2 of 5, 1m · ')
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
  const seen = told(on, statusLines(on))
  demoPane(on, () => posts({ agent: 'coordinator', to: [], text: 'started' }), () => JSON.stringify({ title: 'Theirs', members: { coordinator: { role: 'coordinator' } } }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(POLL_MS * 2)
  expect([seen.status, seen.notices]).toEqual([[], []])
})

interface Mounted { find(query: { readonly key: string }): Promise<{ readonly text?: string } | undefined> }
const textAt = async (pane: Mounted, key: string): Promise<string | undefined> => (await pane.find({ key }))?.text
/** The header's own lines, top to bottom. */
const headOf = (pane: Mounted): Promise<(string | undefined)[]> => Promise.all(['run-line', 'run-next-step', 'run-note'].map(key => textAt(pane, key)))

test('the header tells an ended run and its next step, and its Details the figures', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await headOf(pane)).toEqual([expect.stringMatching(/^1 working · 0 of 2 goals · 2\.9M of 5\.0M · /), undefined, undefined])
  run.state.started_at = LANDED_AT - 600
  await run.next(() => {
    run.rest()
    run.report.landed = landing()
    run.report.goals = { registered: true, left: { wiring: ['the index', 'the glossary'] }, items: [
      { id: 'parser', label: 'Dates parse', state: 'landed', owners: ['wiring'], seq: 2, why: '', parts: [] },
      { id: 'docs', label: 'The docs are right', state: 'open', owners: ['wiring'], seq: 2, why: 'not done: the index', parts: [] }] }
  })
  const ended = ['Landed as 69f4fb7 in 10m · 1 of 2 goals · 2.9M of 5.0M', 'Next: /swarm-approve close, or ask for more', 'Not done: The docs are right']
  expect(await headOf(pane)).toEqual(ended)
  expect(await pane.find({ key: 'needs-you' })).toBeUndefined()
  // The title and the hive share a row. In a pane wide enough for the largest hive the run's line is in that row too,
  // beside the hive; in a narrower one it is under both, as every later line always is.
  type Row = { readonly props?: { readonly key?: string }; readonly children?: readonly Row[] }
  const holds = (row: Row, key: string): boolean => row.props?.key === key || (row.children ?? []).some(child => holds(child, key))
  const placed = async (of: Pick<typeof pane, 'find'>): Promise<number[]> => {
    const rows = ((await of.find({ key: 'run-header' })) as Row | undefined)?.children ?? []
    return [rows.findIndex(row => holds(row, 'hive')), rows.findIndex(row => holds(row, 'run-line')), rows.findIndex(row => holds(row, 'run-next-step'))]
  }
  expect(await placed(pane)).toEqual([0, 0, 1])
  await pane.redraw({ ...PANE.props, bodyColumns: 50 })
  expect(await placed(pane)).toEqual([0, 1, 2])
  await pane.redraw(PANE.props)
  // The figures open on a press, and close on another.
  expect(await pane.find({ key: 'run-facts' })).toBeUndefined()
  await pane.press({ key: 'run-details' })
  for (const [name, value] of [['Goals', '1 of 22 parts not covered'], ['Tokens', '2.9M of 5.0Mleader 800k · coordinator 400k · team 1.7M'], ['Coordinator', `context 58k · restarts at ${compact(RESTART_AT)}`], ['Team', '1 waiting · 2 posts']] as const) {
    expect([name, await textAt(pane, `fact-${name}`)]).toEqual([name, expect.stringContaining(value)])
  }
  expect((await pane.find({ key: 'run-details' }))?.props.label).toBe('Details: open')
  await pane.press({ key: 'run-details' })
  expect(await pane.find({ key: 'run-facts' })).toBeUndefined()
  // Something else waits as well: the banner has it first, and the landing beneath it. Neither hides the other.
  await run.next(() => { run.list.push({ agent: 'wiring', to: ['lead'], text: '@lead which glossary?', ask: true }) })
  expect(await textAt(pane, 'needs-you')).toMatch(/^NEEDS YOU@wiring asks .*Also: the work landed as 69f4fb7 · \/swarm-approve close, or ask for more/s)
  await run.next(() => { run.list.pop() })
  expect(await headOf(pane)).toEqual(ended)
  // More asked for: the run is at work again, and nothing is to close.
  await run.next(() => { run.agents[1]!.status = 'running' })
  expect(await headOf(pane)).toEqual([expect.stringMatching(/^1 working · 1 of 2 goals/), undefined, undefined])
  await pane.unmount()
})

// A run at its post 41 (2026-12-27): the header said "7 waiting" of five whose work was over and two whose work the
// verifier had, and that its coordinator waited "for news on the board".
test('the Team line tells who works, who waits for the verdict and who is done, and the coordinator\'s what the run waits for', async ($, on) => {
  const run = ledRun(on)
  const auditors = ['core', 'surface', 'core-2', 'surface-2', 'core-3']
  const hint = { type: 'worker', model: 'sonnet', effort: 'high', depends: [], owns: '', ready: true, blocked_on: [], asked: 0, unreachable: false }
  const piece = (id: string, state: string, owners: readonly string[], parts: readonly object[] = []) => ({ id, label: id, state, owners, seq: 0, why: '', parts })
  const own = (name: string, state: string) => piece(name, state, [name])
  const { coordinator } = run.state.members
  run.state.members = {
    coordinator: coordinator!, verifier: { role: 'verifier', id: 'v-1', last_read_seq: 41 },
    ...Object.fromEntries(['deps', 'codeql'].map(name => [name, { role: 'worker', id: `${name}-1`, last_read_seq: 41 }])),
    ...Object.fromEntries(auditors.map(name => [name, { role: 'worker', profile: 'investigator', writes: '0', id: `${name}-1`, last_read_seq: 41 }])),
  }
  run.agents.splice(0, run.agents.length, agent('co-1', 'coordinator', 'completed', 'coordinator'), agent('v-1', 'verifier', 'running', 'verifier'),
    ...['deps', 'codeql', ...auditors].map(name => agent(`${name}-1`, name, 'completed')))
  run.list.push(...Array.from({ length: 39 }, (_, at): Draft => ({ agent: 'verifier', to: [], text: `note ${at}` })))
  run.report.members = { verifier: { ...hint, type: 'verifier', ready: false }, ...Object.fromEntries(['deps', 'codeql', ...auditors].map(name => [name, hint])) }
  // @codeql is tied to no goal: its report alone says where it stands.
  run.report.goals = { registered: true, left: {}, items: [
    piece('deps', 'reported', ['deps'], [own('deps', 'reported')]), piece('audit', 'done', auditors, auditors.map(name => own(name, 'done'))),
    piece('suite', 'work', ['verifier'], [own('verifier', 'work')]), piece('codeql', 'todo', [])] }
  await opened($, run)
  await $.turn.start({ text: '', turnId: 'co-first', agentId: 'co-1' } as never)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'co-first', reason: 'answer', agentId: 'co-1' } as never)
  await run.next(() => undefined)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await pane.press({ key: 'run-details' })
  const facts = async (): Promise<(string | undefined)[]> => [await textAt(pane, 'fact-Team'), await textAt(pane, 'run-holder')]
  expect(await facts()).toEqual(['Team1 working · 2 waiting for the verdict · 5 done · 41 posts', expect.stringContaining('waiting for the verdict of @verifier')])
  // Asked again, one that was done waits; the verdict given, the two wait for the landing.
  const asks = { kind: 'question', member: 'core', seq: 41, text: '@core has not answered @coordinator' }
  await run.next(() => { run.report.items = [asks]; run.agents[1]!.status = 'completed'; Object.assign(run.report, { goals: { registered: true, left: {}, items: ['deps', 'codeql'].map(name => own(name, 'verified')) } }) })
  expect((await facts())[0]).toContain('2 waiting for the landing')
  await pane.press({ key: 'tab-members' })
  // What it waits for changes neither the ink nor the icon of a report that was taken.
  expect((await pane.find({ type: 'Text', text: /^reported ready · waits for the landing$/ }))?.props.color).toBe('success')
  await pane.press({ key: 'tab-board' })
  await run.next(() => { run.agents[1]!.status = 'running'; run.state.closed = true })
  expect(await textAt(pane, 'run-holder')).not.toContain('waiting for')
  await pane.unmount()
})

test('a member is done only when its work under every goal is, its own piece of one goal speaking for that goal alone', async () => {
  const part = (id: string, state: string, owners = ['v']): Record<string, unknown> => ({ id, label: id, state, owners, seq: 0, why: '', parts: [] })
  const goal = (id: string, ...parts: Record<string, unknown>[]): Record<string, unknown> => ({ ...part(id, 'open'), parts })
  const tests = goal('tests', part('v', 'landed'), part('tests.shared', 'work'))
  const rows: readonly (readonly [string, readonly Record<string, unknown>[], boolean])[] = [
    ['its own piece alone, beside a part it shares there', [tests], true],
    ['a part of another goal unfinished', [tests, goal('docs', part('docs.extra', 'work'))], false],
    ['a goal with no parts unfinished', [tests, part('docs', 'work')], false],
    ['another\'s part unfinished', [tests, goal('docs', part('docs.extra', 'work', ['w']))], true],
    ['a part of another goal landed', [tests, goal('docs', part('docs.extra', 'landed'))], true],
  ]
  // Cast: the standing reads no more of a run and a member than this.
  const standing = (items: readonly Record<string, unknown>[]): boolean => standingOf(
    { goals: { items }, members: [], posts: [], attention: [], isClosed: false } as never, { name: 'v', role: 'verifier', type: 'verifier', status: 'waiting' } as never).isDone
  expect(rows.map(([name, items]) => [name, standing(items)])).toEqual(rows.map(([name, , isDone]) => [name, isDone]))
})

test('a run with nothing to land ends as finished, though the board holds it paused', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  run.state.started_at = LANDED_AT - 600
  const paused = { kind: 'paused', member: 'coordinator', seq: 0, text: 'the run is paused' }
  await run.next(() => {
    run.rest()
    Object.assign(run.state, { paused: 'the audit is saved', paused_by: 'pause' })
    run.report.items = [paused]
    run.report.finished = { at: LANDED_AT }
    run.report.goals = { registered: true, left: { wiring: ['the index'] }, items: [{ id: 'audit', label: 'The audit', state: 'done', owners: ['wiring'], seq: 2, why: '', parts: [] }] }
  })
  expect(await headOf(pane)).toEqual(['Finished in 10m · 1 of 1 goals · 2.9M of 5.0M', 'Next: /swarm-approve close, or ask for more', undefined])
  // No word of a pause, and no step that would end one.
  expect([await pane.find({ key: 'needs-you' }), await pane.find({ key: 'run-pause' })]).toEqual([undefined, undefined])
  await pane.press({ key: 'tab-attention' })
  expect(await pane.find({ type: 'Text', text: /READY TO CLOSE/ })).toBeDefined()
  expect(await pane.find({ key: 'attention-resume-run-paused-coordinator-0' })).toBeUndefined()
  expect(run.told.notices.map(notice => notice.text)).toEqual(['Swarm: the work is finished. Next: /swarm-approve close, or ask for more. 1 of 1 goals done. 1 part not covered.'])
  expect(run.told.status.at(-1)).toBe('needs you: the work is finished · 1 of 1 goals done · 2.9M of 5.0M tokens · 10m')
  // The same run with its end not reached is a paused one.
  await run.next(() => { delete run.report.finished })
  expect(await textAt(pane, 'needs-you')).toStartWith('PAUSED')
  await pane.unmount()
})

/** What the pane offers to approve with a press, by the buttons' words. */
const buttonsOf = async (pane: Mounted): Promise<{ readonly accept: string | undefined; readonly close: string | undefined }> =>
  ({ accept: await textAt(pane, 'approve-accept'), close: await textAt(pane, 'approve-close') })

for (const policy of ['user', 'coordinator', 'preapproved'] as const) {
  test(`Accept and Close run are offered under accept=${policy} and close=${policy} only where the policy leaves it to the user, and only while it waits`, async ($, on) => {
    const isUsers = policy === 'user'
    const run = ledRun(on)
    run.report.policy = { ...run.state.policy, accept: policy, close: policy }
    await opened($, run)
    const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
    expect(await buttonsOf(pane)).toEqual({ accept: undefined, close: undefined })
    await run.next(() => { run.rest(); run.report.ready_to_accept = 'c1' })
    expect(await buttonsOf(pane)).toEqual({ accept: isUsers ? 'Accept' : undefined, close: undefined })
    await run.next(() => { run.report.ready_to_accept = null; run.report.landed = landing() })
    expect(await buttonsOf(pane)).toEqual({ accept: undefined, close: isUsers ? 'Close run' : undefined })
    // Beside another wait the close is a line of the banner's, and its button is there.
    await run.next(() => { run.list.push({ agent: 'wiring', to: ['lead'], text: '@lead which glossary?', ask: true }) })
    expect(await buttonsOf(pane)).toEqual({ accept: undefined, close: isUsers ? 'Close run' : undefined })
    // At work again there is nothing to close.
    await run.next(() => { run.list.pop(); run.agents[1]!.status = 'running' })
    expect(await buttonsOf(pane)).toEqual({ accept: undefined, close: undefined })
    await pane.unmount()
  })
}

test('a press of Accept or Close run gives the board what /swarm-approve gives it, once, for the candidate on the button', async ($, on) => {
  const run = ledRun(on)
  run.report.policy = { ...run.state.policy, accept: 'user', close: 'user' }
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const approved = (): string[] => run.seen.commands.filter(command => command.startsWith('approve'))
  await run.next(() => { run.rest(); run.report.ready_to_accept = 'c1' })
  await Promise.all([pane.press({ key: 'approve-accept' }), pane.press({ key: 'approve-accept' })])
  expect(approved()).toEqual(['approve accept c1'])
  await run.next(() => { run.report.ready_to_accept = null; run.report.landed = landing() })
  await pane.press({ key: 'approve-close' })
  expect(approved()).toEqual(['approve accept c1', 'approve close'])
  // The board's answer is told as the command tells it.
  expect(run.seen.toasts).toEqual(expect.arrayContaining(['Swarm: the acceptance was approved.', 'Swarm: the run was closed.']))
  await pane.unmount()
})

test('the banner of a spent budget holds the button that lifts it, and that of an approval owed the one that gives it', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await run.next(() => { run.rest(); run.report.ready_to_accept = 'c1'; run.report.policy = { ...run.state.policy, accept: 'user' } })
  expect(await textAt(pane, 'needs-you')).toContain('/swarm-approve accept')
  expect(await buttonsOf(pane)).toEqual({ accept: 'Accept', close: undefined })
  await run.next(() => { run.report.ready_to_accept = null; Object.assign(run.state, { paused: 'token budget spent', paused_by: 'budget', limits: { budget: '2900000' } }) })
  expect((await pane.find({ key: 'needs-you-resume' }))?.text).toBe('+500k & resume')
  await pane.press({ key: 'needs-you-resume' })
  expect(run.seen.commands.filter(command => /^(limit|resume)\b/.test(command))).toEqual(['limit --raise budget=+500000', 'resume --budget'])
  await pane.unmount()
})

test('an estimate over the unspent budget offers its raises at once, and a press raises the limit with no turn taken', async ($, on) => {
  const run = ledRun(on)
  let sent = 0
  on('session.send', () => { sent += 1; return { isDelivered: true } })
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await pane.press({ key: 'run-details' })
  const raises = async (): Promise<(string | undefined)[]> => [await textAt(pane, 'run-raise-250000'), await textAt(pane, 'run-raise-500000')]
  const tokens = (): Promise<string | undefined> => textAt(pane, 'fact-Tokens')
  // No estimate, or one that is no positive figure: nothing is said of it.
  for (const estimate of [undefined, 'soon', -1, 0, null]) {
    await run.next(() => { run.state.estimate = estimate })
    expect([estimate, (await tokens())?.includes('estimate'), await raises()]).toEqual([estimate, false, [undefined, undefined]])
  }
  // A figure written as text counts, as it does for the budget.
  await run.next(() => { run.state.estimate = '7000000' })
  expect([(await tokens())?.includes('estimate 7.0M'), await raises()]).toEqual([true, ['+250k', '+500k']])
  await run.next(() => { run.state.estimate = 4_900_000 })
  expect([(await tokens())?.includes('2.9M of 5.0M · estimate 4.9M'), await raises()]).toEqual([true, [undefined, undefined]])
  await run.next(() => { run.state.estimate = 5_400_000 })
  expect(await raises()).toEqual(['+250k', '+500k'])
  expect(await textAt(pane, 'run-short')).toContain('estimated at 5.4M, over the 5.0M the run may spend')
  await pane.press({ key: 'run-details' })
  expect([await tokens(), await raises()]).toEqual([undefined, ['+250k', '+500k']])
  await pane.press({ key: 'run-details' })
  const told = (): number => run.seen.prompts.length + sent
  const [before, steps] = [told(), () => run.seen.commands.filter(command => /^(limit|resume|pause)\b/.test(command))]
  await pane.press({ key: 'run-raise-500000' })
  await run.clock.advance(POLL_MS)
  expect([run.state.limits.budget, steps()]).toEqual(['5500000', ['limit --raise budget=+500000']])
  expect([told() - before, await raises()]).toEqual([0, [undefined, undefined]])
  // An envelope is what such a run pauses at: it is the figure raised.
  await run.next(() => { run.state.limits.budget_envelope = '6000000'; run.state.estimate = 6_200_000 })
  // Raised since the pane last read the board: the press adds to what stands, and lowers nothing.
  run.state.limits.budget_envelope = '7000000'
  await pane.press({ key: 'run-raise-250000' })
  expect([steps().at(-1), run.state.limits.budget_envelope]).toEqual(['limit --raise budget_envelope=+250000', '7250000'])
  // A run already paused for its budget has the raise that resumes it, and one only looked at has none.
  await run.next(() => { run.state.estimate = 9_000_000; Object.assign(run.state, { paused: 'token budget spent', paused_by: 'budget' }) })
  expect(await raises()).toEqual([undefined, undefined])
  await pane.unmount()
})

test('a goal is a card whose subtasks and uncovered parts open on a press', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const covered = Array.from({ length: 7 }, (_, at) => `file ${at + 1}`)
  await run.next(() => {
    run.report.goals = { registered: true, left: { wiring: covered }, items: [
      { id: 'parser', label: 'Dates parse', state: 'work', owners: ['wiring'], seq: 0, why: '', parts: [
        { id: 'parser.iso', label: 'ISO dates', state: 'done', owners: ['wiring'], seq: 2, why: '' },
        { id: 'parser.rfc', label: 'RFC dates', state: 'todo', owners: [], seq: 0, why: '' }] },
      { id: 'push', label: 'Pushed to the PR', state: 'todo', owners: [], seq: 0, why: '', parts: [] }] }
  })
  await pane.press({ key: 'tab-goals' })
  const isDrawn = async (text: string): Promise<boolean> => await pane.find({ type: 'Text', text }) !== undefined
  // Closed: the goal, its state, and how many of its subtasks are settled. No subtask, and no word of a report.
  expect([await isDrawn('Dates parse'), await isDrawn(GOAL_VIEWS.work.word), await isDrawn('ISO dates'), await isDrawn('file 1')]).toEqual([true, true, false, false])
  const bars = (await pane.findAll({ type: 'Svg' })).map(svg => String(svg.props.alt))
  expect(bars).toContain('1 of 2')
  expect((await pane.find({ key: 'goal-open-parser' }))?.props.label).toBe('Dates parse: In work, closed')
  // A goal with nothing under it is no control.
  expect(await pane.find({ key: 'goal-open-push' })).toBeUndefined()
  await pane.press({ key: 'goal-open-parser' })
  expect([await isDrawn('ISO dates'), await isDrawn('RFC dates'), await isDrawn('not started'), await isDrawn('file 1')]).toEqual([true, true, true, false])
  await pane.press({ key: 'goal-left-parser' })
  expect([await isDrawn('file 5'), await isDrawn('file 6'), await isDrawn('and 2 more')]).toEqual([true, false, true])
  // A subtask's post is the evidence for it.
  await pane.press({ key: 'part-post-parser-parser.iso' })
  expect((await pane.find({ key: 'tab-board' }))?.props.variant).toBe('primary')
  await pane.press({ key: 'tab-goals' })
  await pane.press({ key: 'goal-open-parser' })
  expect(await isDrawn('ISO dates')).toBe(false)
  await pane.unmount()
})

test('the tabs open with Goals, then Board, each on the digit of its place', async ($, on) => {
  await opened($, ledRun(on))
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const tabs = (await pane.findAll({ type: 'Button' })).filter(button => String(button.key).startsWith('tab-'))
  expect(tabs.map(button => [button.key, button.props.hotkey])).toEqual([['tab-goals', '1'], ['tab-board', '2'], ['tab-attention', '3'], ['tab-members', '4'], ['tab-graph', '5']])
  await pane.unmount()
})

test('what is shown is a switch whose words and size stay as they are, and nothing in the graph bar is white', async ($, on) => {
  await opened($, ledRun(on))
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await pane.press({ key: 'tab-graph' })
  const face = async (key: string) => {
    const button = await pane.find({ key })
    const image = (await pane.findAll({ type: 'Svg' })).find(svg => String(svg.props.source) === toggleSwitch(String(button?.props.label).endsWith(': shown')))
    return { label: button?.props.label, isPlain: button?.props.plain, said: button?.text, size: [image?.props.width, image?.props.height] }
  }
  const [on1, off, on2] = [await face('hide-retired'), await (await pane.press({ key: 'hide-retired' }), face('hide-retired')), await (await pane.press({ key: 'hide-retired' }), face('hide-retired'))]
  expect([on1.label, off.label, on2.label]).toEqual(['Retired 0: shown', 'Retired 0: hidden', 'Retired 0: shown'])
  expect([on1.isPlain, on1.size, off.size]).toEqual([true, [24, 14], [24, 14]])
  // A press marks the replay's own Pause, and Go live is a plain step: only the tab bar has a white button.
  const white = async (): Promise<unknown[]> => (await pane.findAll({ type: 'Button' })).filter(button => button.props.variant === 'primary').map(button => button.key)
  await pane.press({ key: 'replay-back' })
  expect(await white()).toEqual(['tab-graph'])
  await pane.press({ key: 'replay-play' })
  expect([await white(), (await pane.find({ key: 'replay-play' }))?.text]).toEqual([['tab-graph'], 'Pause'])
  await pane.unmount()
})

test('a run that waits says so in the same words on the reply card, the minimised pane and the band', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const replyCard = async (): Promise<{ readonly border: unknown; readonly caption: string }> => {
    const reply = await $.ui.mount({ component: 'AssistantMessage', plugin: 'swarm', surface: 'desktop', props: { text: 'Swarm deployed.', isFirstOfReply: true } })
    const card = await reply.find({ key: 'swarm-reply-card' })
    const caption = await reply.find({ type: 'Text', text: /members? · \d+ posts?/ })
    await reply.unmount()
    return { border: card?.props.borderColor, caption: caption?.text ?? '' }
  }
  expect(await replyCard()).toEqual({ border: 'success', caption: '1 member · 2 posts · 1 working' })
  await run.next(() => { run.report.items = [{ kind: 'question', member: 'wiring', seq: 2, text: 'which format?' }] })
  expect(await replyCard()).toEqual({ border: 'warning', caption: '1 member · 2 posts · 1 working · 1 needs attention' })

  // Paused, with a question for the person: the pause comes first everywhere.
  await run.next(() => {
    run.state.paused = 'paused by user'
    run.state.paused_by = 'user'
    run.list.push({ agent: 'coordinator', to: ['lead'], text: '@lead which format?', ask: true })
  })
  expect(await replyCard()).toEqual({ border: 'warning', caption: 'paused · 1 member · 3 posts · 1 needs attention' })
  const widget = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  expect(await widget.find({ type: 'Text', text: 'Paused' })).toBeDefined()
  expect(await widget.find({ type: 'Text', text: 'Needs you' })).toBeUndefined()
  await widget.unmount()
  const band = await $.ui.mount({
    component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop',
    props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 3, bodyColumns: 60, scroll: { offset: 0, bodyRows: 3 }, view: {} },
  })
  expect((await band.find({ key: 'swarm-board-shortcut' }))?.props.label).toBe('Swarm Board · paused · 1 needs attention')
  await band.unmount()
})

test('the pane says first what waits for the person, on every size of it', async ($, on) => {
  const run = ledRun(on)
  await opened($, run)
  const pane = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await run.next(() => { run.rest(); run.report.landed = landing() })
  // Everything drawn, in its order on the pane.
  const text = async (): Promise<string> => JSON.stringify(await pane.findAll({}))

  // The close is the person's: no item of theirs offers to ask the coordinator for it.
  await pane.press({ key: 'tab-attention' })
  expect(await text()).toContain('READY TO CLOSE')
  expect(await pane.find({ key: 'attention-ask-lead-close-lead-0' })).toBe(undefined)
  await pane.press({ key: 'tab-goals' })
  // Minimised, the pane still says so; the band drops its line where only the button has room.
  const widget = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  expect(await widget.find({ type: 'Text', text: 'Landed, needs you' })).toBeDefined()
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
  const drawn = await text()
  expect(drawn.indexOf('PAUSED')).toBeLessThan(drawn.indexOf('Finish the export'))
  await run.next(() => { delete run.state.paused })
  expect([await banner(), await textAt(pane, 'run-next-step')]).toEqual([undefined, 'Next: /swarm-approve close, or ask for more'])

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
  await toolCall($, { tool: 'mcp__swarm__board', action: 'goals', options: ['parser=Dates parse', 'parser.iso=ISO dates', 'done=push:https://example.test/pull/7'] })
  expect(run.seen.commands).toContain('goals parser=Dates parse parser.iso=ISO dates done=push:https://example.test/pull/7')
  // A dot names a goal's part, and no other action takes one.
  for (const [action, option] of [['goals', 'parser.=x'], ['goals', '.iso=x'], ['limit', 'budget.iso=1']] as const) {
    expect((await toolCall($, { tool: 'mcp__swarm__board', action, options: [option] })).deny).toContain('options are key=value strings')
  }
  const refused = await toolCall($, { tool: 'mcp__swarm__board', action: 'goals', options: ['done=push:trust me'], agentId: 'w-1' })
  expect(refused.deny).toBeTruthy()
  const typed = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" goals done=push:x`, agentId: 'w-1' })
  expect(typed.deny).toContain('coordinator')
})
