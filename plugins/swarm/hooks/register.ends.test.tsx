import { expect, test, type Engine } from 'claude-code/testing'
import { ends, gate, ledRun, OWNED, PANE, toolCall, type On, type ToolInput } from './register.fixtures'

// The end of an agent's background command, and the notes kept for whoever coordinates, where the hooks were loaded
// anew, another run is driven, or nobody has the role. And what the leader was told of a run, kept the same way.
type Led = Awaited<ReturnType<typeof ledRun>>
interface Watched { readonly led: Led; readonly disk: Map<string, string>; readonly slow: { write?: Promise<void> }; readonly gone: Set<string>; readonly runs: (agentId: string, task: string) => Promise<void>; readonly wakes: (agentId: string, prompt?: string) => Promise<string | undefined> }
const NEXT = '/project/.swarm/next-20261228-100000'
const notice = (task: string, fields = '<status>completed</status>'): string => `<task-notification>\n<task-id>${task}</task-id>\n${fields}\n</task-notification>`

/** A run agent c1 coordinates, at rest, its record of ends on DISK; `runs` gives an agent a background command, `wakes` is the host's own resume of it, which throws for an agent in GONE. */
async function watched($: Engine, on: On): Promise<Watched> {
  const disk = new Map<string, string>()
  const printed = { value: { stdout: '' } as Record<string, unknown> }
  const gone: Watched['gone'] = new Set()
  on('agent.spawn', (_, e) => {
    if (gone.has(e.resume?.agentId ?? '')) throw new Error('the agent is gone')
    return { model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }
  })
  // `slow.write`: no write of the leader's record lands before it settles.
  const slow: Watched['slow'] = {}
  on('fs.write', async (_, e) => {
    if (e.path.endsWith('/lead-told.json')) await slow.write
    if (e.ifVersion === 0 && disk.has(e.path)) return { value: { isSet: false, version: 1 } }
    disk.set(e.path, e.text)
    return { value: { isSet: true, version: 1 } }
  })
  on('fs.list', (_, e) => ({ value: [...disk.keys()].filter(path => path.startsWith(`${e.path}/`)).map(path => ({ name: path.slice(path.lastIndexOf('/') + 1), kind: 'file' })) as never }))
  const led = await ledRun($, on, { id: 'c1' }, {}, () => printed.value)
  led.reach.fileOf = path => disk.get(path)
  await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
  await $.turn.complete({ ...ends, turnId: 'c1-first', agentId: 'c1' } as never)
  led.agents[0]!.status = 'completed'
  const runs = async (agentId: string, task: string): Promise<void> => {
    printed.value = { stdout: '', backgroundTaskId: task }
    await toolCall($, { tool: 'Bash', command: 'echo build', run_in_background: true, agentId } as ToolInput)
    printed.value = { stdout: '' }
  }
  const wakes = async (agentId: string, prompt = ''): Promise<string | undefined> => (await $.agent.spawn({
    tool_use_id: '', prompt, description: agentId === 'c1' ? '@coordinator: runs the board' : '@parser: parser', subagentType: agentId === 'c1' ? 'swarm:coordinator' : 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId },
  } as never)).deny
  return { led, disk, slow, gone, runs, wakes }
}
// More turns of the host than a reload takes to reach its read of the leader's record.
const RELOAD_STEPS = 100
const reload = ($: Engine): Promise<unknown> => $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
/** c2 has the role in c1's place. */
async function succeeds(led: Led): Promise<void> {
  Object.assign(led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
  led.agents.push({ ...led.agents[0], id: 'c2' })
  await led.clock.advance(4000)
}
const said = (led: Led): string => [...led.sends.map(send => send.text), ...led.seen.prompts].join('\n')

test('the end of the coordinator\'s own command, refused in a paused run after a reload of the hooks, is kept', async ($, on) => {
  const { led, disk, runs, wakes } = await watched($, on)
  await runs('c1', 'w1')
  await reload($)
  led.state.paused = 'the user is away'
  await led.clock.advance(4000)
  expect(await wakes('c1', notice('w1'))).toContain('does not hold the coordinator')
  await led.clock.advance(1)
  expect([...disk.keys()]).toEqual([`${OWNED}/commands/w1.json`])
})

test('the end of one of several commands of another run\'s coordinator is told to nobody in the run driven now', async ($, on) => {
  const { led, disk, runs, wakes } = await watched($, on)
  await runs('c1', 'w1')
  await runs('c1', 'w2')
  const next = { ...led.state, title: 'Next', members: { coordinator: { role: 'coordinator', id: 'n1', last_read_seq: 1 } } }
  led.reach.fileOf = path => path === `${NEXT}/members.json` ? JSON.stringify(next) : disk.get(path)
  led.agents.push({ ...led.agents[0], id: 'n1' })
  led.state.closed = true
  await led.clock.advance(4000)
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${NEXT}" read coordinator` })
  await led.clock.advance(4000)
  expect(led.seen.restore).toBe(NEXT)
  led.state.members.coordinator = next.members.coordinator
  await $.turn.start({ text: '', turnId: 'n1-first', agentId: 'n1' } as never)
  await $.turn.complete({ ...ends, turnId: 'n1-first', agentId: 'n1' } as never)
  expect(await wakes('c1')).toContain('does not hold the coordinator')
  await led.clock.advance(20_000)
  expect(said(led)).not.toContain('w1, w2')
})

test('what the user posts from the pane between two coordinators waits for the next one', async ($, on) => {
  const starting = gate()
  on('agent.spawn', async () => { await starting.wait(); return { model: 'sonnet', agentId: 'c2' } })
  const led = await ledRun($, on)
  delete led.state.members.coordinator!.id
  Object.assign(led.state.members.coordinator!, { former: ['c1'], revoked: 'rollover' })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await led.clock.advance(4000)
  await ui.press({ key: 'tab-board' })
  await ui.input({ key: 'board-compose', text: 'Please also cover leap years' })
  await led.clock.advance(1)
  expect(led.seen.prompts.join('\n')).not.toContain('The user posted')
  starting.open()
  await ui.unmount()
})

test('an end whose record is there untold is handed on when the host tells of it, once', async ($, on) => {
  const { led, disk, runs, wakes } = await watched($, on)
  await runs('c1', 'w1')
  await succeeds(led)
  // Written since the run was taken, by hooks that ended before they told it.
  disk.set(`${OWNED}/commands/w1.json`, JSON.stringify({ task: 'w1', agentId: 'c1', command: 'echo build', outcome: 'completed', output: '', why: '', isTold: false }))
  expect(await wakes('c1', notice('w1'))).toContain('does not hold the coordinator')
  await led.clock.advance(20_000)
  expect(led.sends.map(send => [send.to, send.text.split('(task w1').length - 1])).toEqual([['c2', 1]])
})

test('an end the board and the roster file cannot place is told by the roster last read', async ($, on) => {
  const { led, disk, wakes } = await watched($, on)
  await reload($)
  await led.clock.advance(4000)
  led.reach.fileOf = path => {
    if (path === `${OWNED}/members.json`) throw new Error('EIO')
    return disk.get(path)
  }
  // The board times out on the one question asked of it here.
  const record = Array.prototype.push.bind(led.seen.commands)
  Object.defineProperty(led.seen.commands, 'push', { configurable: true, value: (command: string): number => {
    if (command.startsWith('agent-run')) throw new Error('timed out')
    return record(command)
  } })
  expect(await wakes('a1', notice('b1'))).toContain('an agent coordinates this run')
  led.reach.fileOf = path => disk.get(path)
  Reflect.deleteProperty(led.seen.commands, 'push')
  await led.clock.advance(20_000)
  expect(said(led)).toContain('(task b1) ended, and @parser was not woken for it')
})

test('no control character of a command\'s end reaches a prompt', async ($, on) => {
  const { led, runs, wakes } = await watched($, on)
  await runs('c1', 'w1')
  await succeeds(led)
  await wakes('c1', notice('w1', '<output-file>/tmp/w1\u202e.output</output-file>\n<status>completed</status>'))
  await led.clock.advance(20_000)
  expect(said(led)).toContain('Its output: /tmp/w1.output')
})

test('a wake built on a board with no post is claimed at its first one, and goes out', async ($, on) => {
  const { led } = await watched($, on)
  led.list.length = 0
  led.state.members.coordinator!.last_read_seq = 0
  await led.clock.advance(4000)
  led.state.paused = 'the user is away'
  await led.clock.advance(4000)
  delete led.state.paused
  await led.clock.advance(20_000)
  expect([...new Set(led.board().filter(command => command.startsWith('claim coordinator')))]).toEqual(['claim coordinator c1 1'])
})

test('what was kept for the next coordinator is said here once the run is closed with none', async ($, on) => {
  const { led, runs, wakes } = await watched($, on)
  await runs('c1', 'w1')
  delete led.state.members.coordinator!.id
  // Paused, no successor starts: the note waits for one.
  Object.assign(led.state.members.coordinator!, { former: ['c1'], revoked: 'rollover' })
  led.state.paused = 'the user is away'
  await led.clock.advance(4000)
  expect(await wakes('c1', notice('w1'))).toContain('does not hold the coordinator')
  led.state.closed = true
  const { context } = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" close` })
  expect(context?.join('\n') ?? '').toContain('(task w1')
})

test('the coordinator\'s wake by its own command is in the run\'s log, as a member\'s is', async ($, on) => {
  const { led, runs, wakes } = await watched($, on)
  await runs('c1', 'w1')
  expect(await wakes('c1', notice('w1'))).toBeUndefined()
  expect(led.seen.commands.filter(command => command.startsWith('event wake '))).toEqual(['event wake {"member":"coordinator","trigger":"command","source":"w1"}'])
  // Seen 2026-12-30: the turn that wake started was charged with no trigger, three times in one run.
  const turn = async (turnId: string): Promise<string | undefined> => {
    await $.turn.start({ text: '', turnId, agentId: 'c1' } as never)
    await $.turn.complete({ ...ends, turnId, agentId: 'c1' } as never)
    return led.seen.commands.find(command => command.startsWith('event coordinator-turn') && command.includes(turnId))
  }
  expect(await turn('c1-command')).toContain('"wake":"command"')
  expect(await turn('c1-after')).toContain('"wake":"wake"')
})

test('a command wake whose resume throws is no cause of the agent\'s next turn', async ($, on) => {
  const { led, gone, runs, wakes } = await watched($, on)
  await runs('c1', 'w1')
  gone.add('c1')
  let thrown: unknown
  try {
    await wakes('c1', notice('w1'))
  } catch (error) {
    thrown = error
  }
  expect(String(thrown)).toContain('agent.spawn')
  gone.delete('c1')
  // The resume started no turn, so whatever starts the next one, the command did not: it was charged to `command`.
  await $.turn.start({ text: '', turnId: 'c1-later', agentId: 'c1' } as never)
  await $.turn.complete({ ...ends, turnId: 'c1-later', agentId: 'c1' } as never)
  expect(led.seen.commands.find(command => command.startsWith('event coordinator-turn') && command.includes('c1-later'))).toContain('"wake":"wake"')
})

const TOLD = `${OWNED}/lead-told.json`
const ASK = { agent: 'parser', to: ['lead'], text: '@lead Which grammar?', ask: true }
const LANDING = { agent: 'coordinator', to: ['coordinator'], text: '@coordinator Candidate c-1 landed. Report it.', ask: false, approval: { what: 'close', candidate: 'c-1' } }
/** A run whose close is the user's, with a landing and a question the leader was told of in one prompt. */
async function toldLead($: Engine, on: On): Promise<Watched> {
  const run = await watched($, on)
  run.led.state.policy = { coordinator: 'agent', accept: 'coordinator', close: 'user' }
  run.led.list.push(LANDING, ASK)
  await run.led.clock.advance(8000)
  expect(run.led.seen.prompts).toEqual([expect.stringMatching(/Candidate c-1 landed[^]*Which grammar\?/)])
  await $.turn.start({ text: '', turnId: 'lead-1' } as never)
  await $.turn.complete({ ...ends, turnId: 'lead-1' } as never)
  return run
}

test('what the leader was told is not told again after a reload, in a paused run neither, and what is new still is', async ($, on) => {
  const { led } = await toldLead($, on)
  led.state.paused = 'the user is away'
  await reload($)
  await led.clock.advance(20_000)
  expect(led.seen.prompts).toHaveLength(1)
  led.list.push({ ...ASK, text: '@lead And which lexer?' })
  await led.clock.advance(8000)
  expect(led.seen.prompts).toHaveLength(2)
  expect(led.seen.prompts[1]).toContain('And which lexer?')
  expect(led.seen.prompts[1]).not.toContain('c-1')
  expect(led.seen.prompts[1]).not.toContain('Which grammar?')
})

for (const [what, change] of [
  ['of another conversation', (kept: string) => JSON.stringify({ ...JSON.parse(kept) as object, session: 'another' })],
  ['cut short', (kept: string) => kept.slice(0, -4)],
  ['of another shape', () => '["ask:3"]'],
] as const) {
  test(`a record of what the leader was told that is ${what} keeps nothing from this one`, async ($, on) => {
    const { led, disk } = await toldLead($, on)
    disk.set(TOLD, change(disk.get(TOLD)!))
    await reload($)
    await led.clock.advance(20_000)
    expect(led.seen.prompts).toHaveLength(2)
    expect(led.seen.commands.filter(command => command.startsWith('event lead-told '))).toHaveLength(what === 'of another conversation' ? 0 : 1)
  })
}

test('a prompt to the leader that was not taken is told again after a reload', async ($, on) => {
  const { led, disk } = await watched($, on)
  led.seen.isDropped = true
  led.list.push(ASK)
  await led.clock.advance(4000)
  expect(led.seen.prompts).not.toEqual([])
  expect(disk.has(TOLD)).toBe(false)
  led.seen.isDropped = false
  const before = led.seen.prompts.length
  await reload($)
  await led.clock.advance(20_000)
  expect(led.seen.prompts).toHaveLength(before + 1)
})

test('a hold that ended and is set again in the same words is told again after a reload that came before it was told', async ($, on) => {
  const { led, disk } = await watched($, on)
  const parser = led.state.members.parser!
  const hold = { paused: 'which API', paused_by: 'pause' }
  Object.assign(parser, hold)
  await led.clock.advance(20_000)
  expect(disk.get(TOLD)).toContain('pause:@parser:which API')
  delete parser.paused
  delete parser.paused_by
  await led.clock.advance(4000)
  expect(disk.get(TOLD)).not.toContain('pause:@parser:which API')
  Object.assign(parser, hold)
  await reload($)
  await led.clock.advance(20_000)
  expect(led.seen.prompts.filter(text => text.includes('@parser is held: which API'))).toHaveLength(2)
})

test('a reload that comes while a hold that ended is still being taken out of the record waits for it', async ($, on) => {
  const { led, disk, slow } = await watched($, on)
  const parser = led.state.members.parser!
  const hold = { paused: 'which API', paused_by: 'pause' }
  Object.assign(parser, hold)
  await led.clock.advance(20_000)
  const writing = gate()
  slow.write = writing.wait()
  delete parser.paused
  delete parser.paused_by
  await led.clock.advance(4000)
  expect(disk.get(TOLD)).toContain('pause:@parser:which API')
  Object.assign(parser, hold)
  // A reload that does not wait reads the record as it still is, and only then does the write land.
  let isRead = false
  led.reach.fileOf = path => {
    const text = disk.get(path)
    if (path === TOLD) {
      isRead = true
      writing.open()
    }
    return text
  }
  const loaded = reload($)
  // No poll falls in this: each step only gives the reload time to reach its read, which one that waits never does.
  for (let step = 0; step < RELOAD_STEPS && !isRead; step++) await led.clock.advance(1)
  writing.open()
  await loaded
  await led.clock.advance(20_000)
  expect(led.seen.prompts.filter(text => text.includes('@parser is held: which API'))).toHaveLength(2)
})

test('a hold that ended while its prompt was under way is not kept as told', async ($, on) => {
  const { led, disk } = await watched($, on)
  const parser = led.state.members.parser!
  const submitting = gate()
  led.reach.submitHeld = submitting.wait()
  Object.assign(parser, { paused: 'which API', paused_by: 'pause' })
  await led.clock.advance(20_000)
  expect(led.seen.prompts.filter(text => text.includes('@parser is held: which API'))).toHaveLength(1)
  delete parser.paused
  delete parser.paused_by
  await led.clock.advance(4000)
  submitting.open()
  await led.clock.advance(4000)
  expect(JSON.parse(disk.get(TOLD)!)).toMatchObject({ keys: [] })
})

test('a hold that ended and is set again in the same words is told again', async ($, on) => {
  const { led } = await watched($, on)
  const parser = led.state.members.parser!
  const holds = async (): Promise<void> => {
    Object.assign(parser, { paused: 'which API', paused_by: 'pause' })
    await led.clock.advance(20_000)
  }
  await holds()
  delete parser.paused
  delete parser.paused_by
  await led.clock.advance(4000)
  await holds()
  expect(led.seen.prompts.filter(text => text.includes('@parser is held: which API'))).toHaveLength(2)
})

test('a question asked in the turn that lands waits for its end, and one prompt tells both', async ($, on) => {
  const { led } = await watched($, on)
  led.state.policy = { coordinator: 'agent', accept: 'coordinator', close: 'user' }
  await $.turn.start({ text: '', turnId: 'c1-lands', agentId: 'c1' } as never)
  led.agents[0]!.status = 'running'
  led.list.push(LANDING)
  await led.clock.advance(4000)
  led.list.push({ ...ASK, agent: 'coordinator', text: '@lead The branch moved. Close?' })
  await led.clock.advance(8000)
  expect(led.seen.prompts).toEqual([])
  await $.turn.complete({ ...ends, turnId: 'c1-lands', agentId: 'c1' } as never)
  led.agents[0]!.status = 'completed'
  await led.clock.advance(8000)
  expect(led.seen.prompts).toEqual([expect.stringMatching(/Candidate c-1 landed[^]*The branch moved\./)])
})
