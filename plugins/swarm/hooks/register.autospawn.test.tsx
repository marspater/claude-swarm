import { expect, test } from 'claude-code/testing'
import { agent, drivenRun, gate, ledRun, OWNED, type On } from './register.fixtures'

type Engine = Parameters<typeof ledRun>[0]
type Led = Awaited<ReturnType<typeof ledRun>>
const NEWEST = 'claude-sonnet-5-6'
const ITEM = { kind: 'unstarted', member: 'ui', seq: 2, text: '@ui has a brief and no agent.' }

/** A run whose coordinator's agent rests and whose @ui, briefed and with no agent, the board's report calls the hooks' to start. */
async function owedRun($: Engine, on: On, policy: Record<string, string>, item: Record<string, unknown> = { ...ITEM, start: 'hooks' }): Promise<Led> {
  const led = await ledRun($, on, undefined, { policy: { coordinator: 'agent', ...policy } })
  led.state.members.ui = { role: 'worker', paths: 'src/ui.ts', last_read_seq: 0 }
  led.list.push({ agent: 'coordinator', to: ['ui'], text: '@ui BRIEF', ask: false, brief: 'ui' })
  // As the board: a member with an agent is no longer unstarted.
  Object.defineProperty(led.report, 'items', { enumerable: true, get: () => led.state.members.ui?.id ? [] : [item] })
  await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1-first', reason: 'answer', agentId: 'c1' } as never)
  led.agents[0]!.status = 'completed'
  return led
}
/**
 * The host's side of a start: each is recorded, and the agent it makes is listed on MODEL. The test kit gives a plugin's
 * own `$.agent.spawn` no agent id, so every start here is known by the list, never by the answer.
 */
function starts(on: On, led: () => Led, model = NEWEST, wait?: () => Promise<void>): Record<string, unknown>[] {
  const asked: Record<string, unknown>[] = []
  on('agent.spawn', async (_, e) => {
    asked.push({ ...e })
    await wait?.()
    led().agents.push({ id: `u${asked.length}`, description: e.description, type: 'swarm:worker', status: 'running', spawnedBy: 'swarm', model })
    return { model: e.model ?? '' }
  })
  return asked
}
const poll = async (led: Led, times = 5): Promise<void> => {
  for (let i = 0; i < times; i++) await led.clock.advance(2000)
}
const spawnWakes = (led: Led): number => led.sends.filter(one => one.text.includes('Members ready to start')).length
const recorded = (led: Led): string[] => led.board().filter(command => command.startsWith('started '))
const outcomes = (led: Led): unknown[] => led.seen.commands.filter(command => command.startsWith('event auto-spawn '))
  .map(command => JSON.parse(command.slice('event auto-spawn '.length)))

test('auto_spawn on: the hooks start the worker once, record it, and wake nobody', async ($, on) => {
  let led!: Led
  const asked = starts(on, () => led)
  led = await owedRun($, on, { auto_spawn: 'on' })
  await poll(led)
  expect(asked).toHaveLength(1)
  expect(asked[0]!.subagent_type ?? asked[0]!.subagentType).toBe('swarm:worker')
  expect(asked[0]!.description).toBe('@ui: src/ui.ts')
  expect(asked[0]!.model).toBe('sonnet')
  expect(String(asked[0]!.prompt)).toContain('You are @ui in the swarm "Led swarm".')
  expect(String(asked[0]!.prompt)).toContain(`'${OWNED}' read ui`)
  expect(recorded(led)).toEqual(['started ui u1  isolated=0'])
  expect(outcomes(led)).toEqual([{ member: 'ui', started: true }])
  expect(spawnWakes(led)).toBe(0)
  expect(led.stopped).toEqual([])
})

// The same expectation for both, so a run with the key off does what one made before the key did. The item says `hooks`
// all the same: the policy alone must hold the start back.
for (const [name, policy] of [['off', { auto_spawn: 'off' }], ['not in the roster', {}]] as const) {
  test(`auto_spawn ${name}: the hooks start nobody and the coordinator is woken once, as before`, async ($, on) => {
    let led!: Led
    const asked = starts(on, () => led)
    led = await owedRun($, on, policy)
    await poll(led)
    expect(asked).toEqual([])
    expect(led.board().filter(command => !command.startsWith('read '))).toEqual(['rearm 1 c1', 'claim coordinator c1 2', `woke coordinator 2 ${'c'.repeat(32)}`])
    expect(led.sends.map(one => one.text)).toEqual(['Swarm: Members ready to start\nRun: Led swarm\n@ui: each has a brief, nothing it waits for, and no agent yet. Start each once with Agent.'])
    expect(led.seen.prompts).toEqual([])
    expect(outcomes(led)).toEqual([])
  })
}

test('auto_spawn on: a start the host refuses is tried once, and the coordinator is woken once for it', async ($, on) => {
  let asked = 0
  on('agent.spawn', () => {
    asked++
    return { deny: 'Concurrent subagent limit reached' }
  })
  const led = await owedRun($, on, { auto_spawn: 'on' })
  await poll(led, 10)
  expect(asked).toBe(1)
  expect(spawnWakes(led)).toBe(1)
  expect(recorded(led)).toEqual([])
  expect(outcomes(led)).toEqual([{ member: 'ui', started: false, why: 'Concurrent subagent limit reached' }])
})

test('auto_spawn on: a member the host starts on an older model is stopped, never recorded, and left to the coordinator', async ($, on) => {
  let led!: Led
  const asked = starts(on, () => led, 'claude-sonnet-5-5')
  led = await owedRun($, on, { auto_spawn: 'on' })
  await poll(led)
  expect(asked).toHaveLength(1)
  expect(led.stopped).toEqual(['u1'])
  expect(recorded(led)).toEqual([])
  expect(spawnWakes(led)).toBe(1)
  expect(outcomes(led)).toEqual([{ member: 'ui', started: false, why: 'The host started @ui on claude-sonnet-5-5, not on claude-sonnet-5-6, so it was stopped.' }])
})

test('auto_spawn on: while a start is under way no second one is made, by a poll or by the coordinator, and nobody is woken', async ($, on) => {
  let led!: Led
  const held = gate()
  const asked = starts(on, () => led, NEWEST, held.wait)
  led = await owedRun($, on, { auto_spawn: 'on' })
  led.report.quiet = { key: '2::1', waiting_on: ['unstarted'] }
  led.agents.forEach(agent => { agent.status = 'completed' })
  await poll(led)
  const { deny } = await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@ui: the pane', subagentType: 'swarm:worker', parentAgentId: 'c1',
    provider: { plugin: 'swarm', tier: 'user' }, parentModel: NEWEST, background: true, fork: false } as never)
  expect(deny).toBe('@ui is already starting.')
  expect(asked).toHaveLength(1)
  expect(led.sends).toEqual([])
  held.open()
  await poll(led, 1)
  expect(recorded(led)).toEqual(['started ui u1  isolated=0'])
})

test('auto_spawn on: a member that was starting when the conversation was cleared is stopped and not recorded; the run it drives on starts another', async ($, on) => {
  let led!: Led
  const held = gate()
  starts(on, () => led, NEWEST, held.wait)
  led = await owedRun($, on, { auto_spawn: 'on' })
  await poll(led, 2)
  await $.session.end({ reason: 'clear', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  held.open()
  await poll(led, 3)
  expect(led.stopped).toEqual(['u1'])
  expect(recorded(led)).toEqual(['started ui u2  isolated=0'])
  expect(outcomes(led)).toEqual([{ member: 'ui', started: true }])
})

test('auto_spawn on: a member the board does not leave to the hooks is still the coordinator\'s to start', async ($, on) => {
  let led!: Led
  const asked = starts(on, () => led)
  led = await owedRun($, on, { auto_spawn: 'on' }, ITEM)
  await poll(led)
  expect(asked).toEqual([])
  expect(spawnWakes(led)).toBe(1)
})

test('auto_spawn on: nobody is started before the team is, while the user may still be reading the plan', async ($, on) => {
  let led!: Led
  const asked = starts(on, () => led)
  led = await owedRun($, on, { auto_spawn: 'on' })
  delete led.state.members.parser!.id
  delete led.state.members.lexer!.id
  await poll(led)
  expect(asked).toEqual([])
  expect(spawnWakes(led)).toBe(0)
})

/** A run this conversation coordinates itself, at rest, with @ui left to the hooks: what the host was asked and what this conversation heard. */
async function ownRun($: Engine, on: On, isRefused: boolean) {
  const members: Record<string, Record<string, unknown>> = {
    coordinator: { role: 'coordinator', last_read_seq: 9 },
    lexer: { role: 'worker', id: 'a1', isolated: '0', last_read_seq: 9 }, ui: { role: 'worker', last_read_seq: 0 },
  }
  const agents: unknown[] = [agent('a1', 'lexer')]
  const asked: Record<string, unknown>[] = []
  on('agent.spawn', (_, e) => {
    asked.push({ ...e })
    if (isRefused) return { deny: 'Concurrent subagent limit reached' }
    agents.push({ id: 'u1', description: e.description, type: 'swarm:worker', status: 'running', spawnedBy: 'swarm', model: NEWEST })
    return { model: e.model ?? '' }
  })
  const { seen, clock } = await drivenRun($, on, {
    roster: () => ({ title: 'Own swarm', policy: { auto_spawn: 'on' }, members }), agents,
    report: () => ({ items: [{ ...ITEM, start: 'hooks' }], members: {}, policy: { auto_spawn: 'on' } }),
  })
  for (let i = 0; i < 4; i++) await clock.advance(2000)
  return { asked, recorded: seen.commands.filter(command => command.startsWith('started ')), wakes: seen.prompts.filter(text => text.includes('Members ready to start')) }
}
for (const { name, isRefused, recorded, wakes } of [
  { name: 'starts it as this conversation\'s own agent and prompts nobody', isRefused: false, recorded: ['started ui u1  isolated=0'], wakes: 0 },
  { name: 'refused by the host, prompts this conversation once', isRefused: true, recorded: [], wakes: 1 },
]) {
  test(`auto_spawn on, in a run this conversation coordinates: ${name}`, async ($, on) => {
    const own = await ownRun($, on, isRefused)
    expect(own.asked).toHaveLength(1)
    expect(own.asked[0]!.parentAgentId ?? own.asked[0]!.parent_agent_id).toBeUndefined()
    expect(own.recorded).toEqual(recorded)
    expect(own.wakes).toHaveLength(wakes)
  })
}
