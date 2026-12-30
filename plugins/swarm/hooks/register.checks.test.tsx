import { expect, mock, test, type Engine } from 'claude-code/testing'
import { agent, type Draft, ends, EVERY_WAKE, gate, killable, killCommand, ledRun, OWNED, owning, PANE, posts, settle, swarmCommand, toolCall, type On, type ToolInput } from './register.fixtures'

// What a call is taken for: an edit or none, a page read whole or cut, a run's own command or another's, a request of
// this run's or of one let go since.
const NEXT = '/project/.swarm/next-20261228-100000'
/** The roster of NEXT, a run this conversation takes in the middle of a test. */
const nextRun = (path: string): string | undefined => path === `${NEXT}/members.json`
  ? JSON.stringify({ title: 'Next', policy: EVERY_WAKE, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }) : undefined
const BRIEF: Draft = { agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }
const ASKED: Draft = { agent: 'parser', to: ['coordinator'], text: '@coordinator Which grammar?', ask: true, kind: 'note' }
const bash = ($: Engine, command: string, agentId?: string) => toolCall($, { tool: 'Bash', command, ...(agentId && { agentId }) } as ToolInput)
type Members = Record<string, Record<string, unknown>>

/** A run this conversation coordinates; `calls` runs beneath each tool call, `run` answers a process first. */
function sessionRun(on: On, members: Members, more: { calls?: () => Promise<unknown>; run?: (argv: readonly string[]) => unknown; read?: (path: string) => string | undefined; agents?: unknown[]; report?: Record<string, unknown> } = {}) {
  const state: { members: Members } & Record<string, unknown> = { title: 'Session swarm', policy: EVERY_WAKE, members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, ...members } }
  const list: Draft[] = [BRIEF]
  // The installed board script, as the hooks run it.
  const installed = { script: '' }
  const engine = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state), read: path => more.read?.(path) })
  on('process.run', async (_, e) => {
    if (e.argv[1]?.endsWith('/board.py')) installed.script ||= e.argv[1]
    const given = await more.run?.(e.argv)
    if (given !== undefined) return given as never
    return engine.answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [], members: {}, ...more.report }) : engine.board(e))
  })
  on('agent.list', () => ({ value: (more.agents ?? [agent('a1', 'parser')]) as never }))
  on('tool.call', async () => ({ result: await more.calls?.() ?? { stdout: '' } }))
  return { ...engine, state, list, installed }
}

for (const [command, isEdit] of [['echo x > src/parser.ts', true], ['cd src && sed -i "" s/a/b/ parser.ts', true], ['echo x > tmp/a', true],
  // Git tracks a file in `src/dist`, and none in the other folders named like build output.
  ['echo x > src/dist/code.ts', true], ['cd src && echo x > dist/new.ts', true], ['echo x > build/out.js', false],
  ['cd /tmp && echo x > a', false], ['rm -rf node_modules/.cache/a', false], ['swift test 2>&1 | tee /tmp/out', false], ['git status', false]] as const) {
  test(`a member's \`${command}\` ${isEdit ? 'is an edit' : 'is no edit'} for its step's charge`, async ($, on) => {
    on('turn.step', async function* (_, e) {
      yield { kind: 'text' as const, index: 0, text: 'x' }
      return { turnId: e.turnId, index: e.index, answer: 'x', toolUses: [], stopReason: 'tool_use' as const, usage: { model: 'm', input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } }
    })
    const led = await ledRun($, on)
    led.reach.tracked = ['/project:/project/src/dist/code.ts']
    led.state.members.parser!.paths = 'src/parser.ts,src/a,src/dist,tmp/a,node_modules'
    await led.clock.advance(4000)
    expect((await bash($, command, 'a1')).deny).toBeUndefined()
    for await (const _ of $.turn.step({ turnId: 'a1-loop', index: 0, model: 'm', messageCount: 1, agentId: 'a1' })) void _
    await led.clock.advance(100)
    expect(led.seen.commands.findLast(one => one.startsWith('account '))?.includes('edited:1:0')).toBe(isEdit)
  })
}

test('a post a poll learned of while the board was printed is still owed', async ($, on) => {
  const during: { value?: () => Promise<void> } = {}
  const run = sessionRun(on, { parser: { role: 'worker', id: 'a1', last_read_seq: 1 } }, { calls: async () => { await during.value?.(); return { stdout: '#1 @coordinator: BRIEF' } } })
  const clock = mock.clock(on)
  await settle(clock, $)
  await $.turn.start({ text: '', turnId: 't1' })
  // Printed before the member posts; the answer reaches the hooks after the poll that read the post.
  during.value = async () => { run.list.push(ASKED); await clock.advance(4000) }
  await bash($, `python3 /p/board.py "${OWNED}" show`)
  during.value = undefined
  await $.turn.complete({ ...ends, turnId: 't1' })
  for (let i = 0; i < 10; i++) await clock.advance(2000)
  expect(run.seen.prompts.join('\n')).toContain('Unread board mentions')
})

test('a board the coordinating agent was shown cut is not taken as read', async ($, on) => {
  const printed = { value: { stdout: '' } }
  const led = await ledRun($, on, { id: 'c1' }, {}, () => printed.value)
  await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
  led.list.push(ASKED)
  await led.clock.advance(4000)
  printed.value = { stdout: 'a line of an older post\n'.repeat(2000) }
  await bash($, `python3 /p/board.py "${OWNED}" show`, 'c1')
  await $.turn.complete({ ...ends, turnId: 'c1-first', agentId: 'c1' } as never)
  led.agents[0]!.status = 'completed'
  for (let i = 0; i < 10; i++) await led.clock.advance(2000)
  expect(led.sends.map(send => send.to)).toEqual(['c1'])
})

test('a member\'s edit is refused in a run paused since the last poll', async ($, on) => {
  const led = await ledRun($, on)
  await led.clock.advance(4000)
  led.state.paused = 'the user is away'
  const edit = await toolCall($, { tool: 'Edit', file_path: '/project/src/parser.ts', old_string: 'a', new_string: 'b', agentId: 'a1' })
  expect(edit.deny).toContain('is paused (the user is away)')
})

test('a scan of processes that failed is said to the coordinator that retires a member', async ($, on) => {
  const run = sessionRun(on, { parser: { role: 'worker', id: 'a1', isolated: '1', last_read_seq: 1 } }, { run: argv => {
    if (argv[0] === 'lsof' && argv[1] !== '-v') throw new Error('timed out')
    return undefined
  } })
  const clock = mock.clock(on)
  await settle(clock, $)
  run.state.members.parser!.killed = '1'
  const { context } = await bash($, `python3 /p/board.py "${OWNED}" member parser killed=1`)
  expect(context?.join('\n')).toContain('lsof gave no list of processes, so what it left running in its worktree (agent-a1) is unknown')
})

test('the result of a resume brings no notice of the pause it ended', async ($, on) => {
  const during: { value?: () => void } = {}
  const run = sessionRun(on, { parser: { role: 'worker', id: 'a1', last_read_seq: 1 } }, { calls: async () => { during.value?.() } })
  const clock = mock.clock(on)
  await settle(clock, $)
  await $.turn.start({ text: '', turnId: 't1' })
  run.state.paused = 'the user is away'
  await clock.advance(4000)
  during.value = () => { delete run.state.paused }
  const { context } = await bash($, `python3 /p/board.py "${OWNED}" resume`)
  expect(context?.join('\n') ?? '').not.toContain('the user is away')
})

for (const [what, id, dir, refusal] of [
  ['its own run passes', 'a1', OWNED, undefined], ['its own run passes under its teammate address', 'parser@team', OWNED, undefined],
  ['another run is refused', 'a1', NEXT, 'could not read the run\'s roster'],
] as const) {
  test(`while the roster cannot be read, a member's board command on ${what}`, async ($, on) => {
    const files = { isLost: false }
    const run = sessionRun(on, { parser: { role: 'worker', id, isolated: '0', last_read_seq: 1 } }, { read: path => {
      if (files.isLost && path.endsWith('/members.json')) throw new Error('EIO')
      return undefined
    }, agents: [{ ...agent('a1', 'parser'), ...(id !== 'a1' && { teammateId: id }) }] })
    const clock = mock.clock(on)
    await settle(clock, $)
    await bash($, 'ls', 'a1')
    files.isLost = true
    expect((await bash($, `python3 ${run.installed.script} "${dir}" read parser`, 'a1')).deny ?? '').toEqual(refusal === undefined ? '' : expect.stringContaining(refusal))
  })
}

test('an agent of the run starts no member of it where this conversation coordinates', async ($, on) => {
  sessionRun(on, { helper: { role: 'worker', id: 'g1', last_read_seq: 1 }, parser: { role: 'worker', paths: 'src', last_read_seq: 0 } }, { agents: [agent('g1', 'helper')] })
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'started' }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const start = async (more: Record<string, unknown>): Promise<string> => (await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@parser: x', subagentType: 'swarm:worker', background: true, ...more } as never)).deny ?? ''
  const refusal = 'Only the run\'s coordinator starts its members'
  expect(await start({ parentAgentId: 'g1' })).toContain(refusal)
  expect(await start({})).not.toContain(refusal)
})

for (const typed of ['after the kill', 'while the kill runs'] as const) {
  test(`a /swarm:swarm typed ${typed}, in the coordinator's turn, keeps the conversation: nothing is compacted at that turn's end`, async ($, on) => {
    const closing = gate()
    const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, { afterClosing: closing.wait })
    on('agent.list', () => ({ value: [] }))
    on('command.run', () => ({ text: '' }))
    const clock = mock.clock(on)
    await settle(clock, $)
    await $.turn.start({ text: '', turnId: 't1' })
    const killing = killCommand($)
    await closing.held
    if (typed === 'while the kill runs') await swarmCommand($, 'fix the parser')
    closing.open()
    await killing
    if (typed === 'after the kill') await swarmCommand($, 'fix the parser')
    await $.turn.complete({ ...ends, turnId: 't1' })
    await clock.advance(5000)
    expect(compacted).toEqual([])
  })
}

test('empty fields a model fills in are none, for the coordinator and for a member', async ($, on) => {
  const run = sessionRun(on, { parser: { role: 'worker', id: 'a1', last_read_seq: 1 } })
  const clock = mock.clock(on)
  await settle(clock, $)
  const board = async (input: Record<string, unknown>): Promise<string | undefined> => (await toolCall($, { tool: 'mcp__swarm__board', ...input } as ToolInput)).deny
  expect(await board({ action: 'status', options: [], slice: [] })).toBeUndefined()
  expect(await board({ action: 'post', text: 'Go on.', slice: [], needs: [] })).toBeUndefined()
  expect(await board({ action: 'read', name: 'Parser', title: '', options: [], slice: [], agentId: 'a1' })).toBeUndefined()
  expect(await board({ action: 'post', text: 'Done.', needs: [], agentId: 'a1' })).toBeUndefined()
  expect(run.seen.commands.filter(command => command.startsWith('post '))).toEqual(['post coordinator --no-ask', 'post parser --no-ask'])
  // A slice that is given stays refused outside the coordinator's post.
  const slice = ['AUDIT.md:B7']
  expect(await board({ action: 'status', slice })).toContain('slice')
  expect(await board({ action: 'read', slice, agentId: 'a1' })).toContain('slice belongs to the coordinator')
  expect(await board({ action: 'post', text: 'Done.', slice, agentId: 'a1' })).toContain('slice belongs to the coordinator')
})

test('a post from the pane whose run was let go while the board took it is no news of the next run\'s', async ($, on) => {
  const posted = gate()
  const run = sessionRun(on, { parser: { role: 'worker', id: 'a1', last_read_seq: 1 } }, {
    run: async argv => { if (argv[3] === 'post') await posted.wait(); return undefined },
    read: nextRun,
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-board' })
  const typed = ui.input({ key: 'board-compose', text: 'Please also cover leap years' })
  await posted.held
  run.state.closed = true
  await clock.advance(4000)
  await bash($, `python3 /p/board.py "${NEXT}" read coordinator`)
  expect(run.seen.restore).toBe(NEXT)
  posted.open()
  await typed
  await clock.advance(4000)
  const { context } = await bash($, 'ls')
  expect([...run.seen.prompts, ...context ?? []].join('\n')).not.toContain('The user posted')
  await ui.unmount()
})

test('a silent member\'s wake that fails after its run was let go is no news of the next run\'s', async ($, on) => {
  const waking = gate()
  on('session.send', async () => { await waking.wait(); return { isDelivered: false, reason: 'gone' } })
  const run = sessionRun(on, { parser: { role: 'worker', id: 'a1', last_read_seq: 1 } }, {
    agents: [agent('a1', 'parser', 'completed')], read: nextRun, report: { items: [{ kind: 'silent', member: 'parser', seq: 1, text: '@parser ended its turn with no report.' }] },
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let i = 0; i < 28; i++) await clock.advance(2000)
  void clock.advance(8000)
  await waking.held
  await bash($, `python3 /p/board.py "${NEXT}" read coordinator`)
  waking.open()
  await clock.advance(1)
  const { context } = await bash($, 'ls')
  expect(run.seen.restore).toBe(NEXT)
  expect([...run.seen.prompts, ...context ?? []].join('\n')).not.toContain('@parser ended its turn')
})

test('a coordinator asked for its record as the user kills its run is sent nothing after', async ($, on) => {
  const handing = gate()
  const sends: unknown[] = []
  on('session.send', (_, e) => { sends.push(e.to); return { isDelivered: true } })
  const run = sessionRun(on, {}, {
    agents: [{ id: 'c1', description: '@coordinator: runs the board', type: 'swarm:coordinator', status: 'completed' }],
    run: async argv => { if (argv[3] === 'handing') await handing.wait(); return undefined },
  })
  Object.assign(run.state, { policy: { coordinator: 'agent' } })
  Object.assign(run.state.members.coordinator!, { id: 'c1', held: 200_000 })
  const clock = mock.clock(on)
  const started = settle(clock, $)
  for (let i = 0; i < 5; i++) void clock.advance(2000)
  await handing.held
  run.state.closed = true
  await killCommand($)
  handing.open()
  await started
  await clock.advance(1)
  expect(run.seen.commands).toContain('kill')
  expect(sends).toEqual([])
  expect(run.seen.commands.filter(command => command.startsWith('claim'))).toEqual([])
})

test('a kill\'s compaction that ends after /swarm:swarm was typed again leaves the new run\'s start known', async ($, on) => {
  const compacting = gate()
  killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, {
    compact: async () => { await compacting.wait(); return { messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] } },
  })
  on('agent.list', () => ({ value: [] }))
  on('command.run', () => ({ text: '' }))
  const clock = mock.clock(on)
  await settle(clock, $)
  await killCommand($)
  void clock.advance(10)
  await compacting.held
  await swarmCommand($, 'fix the parser')
  compacting.open()
  await clock.advance(10)
  const init = await bash($, 'python3 /p/board.py /project/.swarm init "Next"')
  expect((init.context ?? []).some(one => one.includes('A run was made'))).toBe(false)
})

for (const id of ['a1', 'parser@team']) {
  test(`the card of a member the roster has as ${id} says what its last call did`, async ($, on) => {
    sessionRun(on, { parser: { role: 'worker', id, last_read_seq: 1 } }, { agents: [{ ...agent('a1', 'parser'), ...(id !== 'a1' && { teammateId: id }) }] })
    const clock = mock.clock(on)
    await settle(clock, $)
    await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'a1' })
    const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
    await ui.press({ key: 'tab-members' })
    await clock.advance(4000)
    expect(await ui.find({ type: 'Text', text: /^reading code/ })).toBeDefined()
    await ui.unmount()
  })
}
