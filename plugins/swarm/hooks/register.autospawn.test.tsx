import { expect, mock, test } from 'claude-code/testing'
import { agent, drivenRun, drives, gate, ledRun, OWNED, owning, posts, swarmOf, toolCall, type On } from './register.fixtures'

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
function starts(on: On, led: () => Led, model = NEWEST, wait?: () => Promise<void>, type = 'swarm:worker'): Record<string, unknown>[] {
  const asked: Record<string, unknown>[] = []
  on('agent.spawn', async (_, e) => {
    asked.push({ ...e })
    await wait?.()
    led().agents.push({ id: `u${asked.length}`, description: e.description, type, status: 'running', spawnedBy: 'swarm', model })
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

for (const [name, policy] of [['on', { auto_spawn: 'on' }], ['not in the roster', {}]] as const) {
  test(`auto_spawn ${name}: the hooks start the worker once, record it, and wake nobody`, async ($, on) => {
    let led!: Led
    const asked = starts(on, () => led)
    led = await owedRun($, on, policy)
    await poll(led)
    expect(asked).toHaveLength(1)
    expect(asked[0]!.subagent_type ?? asked[0]!.subagentType).toBe('swarm:worker')
    expect(asked[0]!.description).toMatch(/^@ui: src\/ui\.ts \[start \w+-\d+\]$/)
    expect(asked[0]!.model).toBe('sonnet')
    expect(String(asked[0]!.prompt)).toContain('You are @ui in the swarm "Led swarm".')
    expect(String(asked[0]!.prompt)).toContain(`'${OWNED}' read ui`)
    expect(recorded(led)).toEqual(['started ui u1  isolated=0'])
    expect(outcomes(led)).toEqual([{ member: 'ui', started: true }])
    expect(spawnWakes(led)).toBe(0)
    expect(led.stopped).toEqual([])
  })
}

test('auto_spawn on: a worker given another effort since the board\'s report is left to the coordinator', async ($, on) => {
  let led!: Led
  const asked = starts(on, () => led)
  led = await owedRun($, on, { auto_spawn: 'on' })
  led.state.members.ui!.effort = 'high'
  await poll(led)
  expect(asked).toEqual([])
  expect(outcomes(led)).toEqual([{ member: 'ui', started: false, why: expect.stringContaining('on high effort') }])
  expect(spawnWakes(led)).toBe(1)
})

// The item says `hooks` all the same: the policy alone must hold the start back.
test('auto_spawn off: the hooks start nobody and the coordinator is woken once, as before', async ($, on) => {
  let led!: Led
  const asked = starts(on, () => led)
  led = await owedRun($, on, { auto_spawn: 'off' })
  await poll(led)
  expect(asked).toEqual([])
  expect(led.board().filter(command => !command.startsWith('read '))).toEqual(['rearm 1 c1', 'claim coordinator c1 2', `woke coordinator 2 ${'c'.repeat(32)}`])
  expect(led.sends.map(one => one.text)).toEqual(['Swarm: Members ready to start\nRun: Led swarm\n@ui: each has a brief, nothing it waits for, and no agent yet. Start each once with Agent.'])
  expect(led.seen.prompts).toEqual([])
  expect(outcomes(led)).toEqual([])
})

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
  // On the roster, for the board's own report: until then it said "nothing needs you" beside this wake.
  expect(led.board().filter(command => command.startsWith('start-failed '))).toEqual(['start-failed ui 2'])
})

test('auto_spawn on: a start the board records as failed is the coordinator\'s, and hooks loaded since do not try it again', async ($, on) => {
  let led!: Led
  const asked = starts(on, () => led)
  led = await owedRun($, on, { auto_spawn: 'on' }, { ...ITEM, start: 'failed' })
  await poll(led)
  expect(asked).toEqual([])
  expect(spawnWakes(led)).toBe(1)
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

test('auto_spawn on: a start the host never answers is the coordinator\'s after a minute, and an agent it makes later is stopped', async ($, on) => {
  let led!: Led
  let asked = 0
  const held = gate()
  on('agent.spawn', async (_, e) => {
    if (++asked > 1) return { model: e.model ?? '' }
    await held.wait()
    led.agents.push({ id: 'late', description: e.description, type: 'swarm:worker', status: 'running', spawnedBy: 'swarm', model: NEWEST })
    return { model: e.model ?? '' }
  })
  led = await owedRun($, on, { auto_spawn: 'on' })
  await poll(led, 20)
  expect(asked).toBe(1)
  expect(spawnWakes(led)).toBe(0)
  await poll(led, 15)
  expect(spawnWakes(led)).toBe(1)
  expect(outcomes(led)).toEqual([{ member: 'ui', started: false, why: expect.stringContaining('did not answer') }])
  expect(led.board().filter(command => command.startsWith('start-failed '))).toEqual(['start-failed ui 2'])
  // Its place is free: the coordinator's own start is not refused as one already under way.
  const { deny } = await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@ui: the pane', subagentType: 'swarm:worker', parentAgentId: 'c1',
    provider: { plugin: 'swarm', tier: 'core' }, parentModel: NEWEST, background: true, fork: false } as never)
  expect(deny).toBeUndefined()
  held.open()
  await poll(led, 1)
  expect(led.stopped).toEqual(['late'])
  expect(recorded(led)).toEqual([])
})

/** A run whose hooks' own start of @ui the host has not answered after its minute; `answer` lets it make @late, listed as `words` gives it. */
async function givenUp($: Engine, on: On, words: (description: string) => string = description => description): Promise<{ led: Led; answer: () => void; replace: (id: string) => Record<string, unknown> }> {
  let led!: Led
  const late = gate()
  let mark = ''
  on('agent.spawn', async (_, e) => {
    mark = e.description
    await late.wait()
    led.agents.push({ id: 'late', description: words(e.description), type: 'swarm:worker', status: 'running', spawnedBy: 'swarm', model: NEWEST })
    return { model: e.model ?? '' }
  })
  led = await owedRun($, on, { auto_spawn: 'on' })
  await poll(led, 35)
  // Another start's agent, alike in all but the mark: the same plugin, type and member, listed under a mark of its own.
  const replace = (id: string): Record<string, unknown> => {
    const agent = { id, description: `${mark.slice(0, mark.lastIndexOf('-'))}-999]`, type: 'swarm:worker', status: 'running', spawnedBy: 'swarm', model: NEWEST }
    led.agents.push(agent)
    return agent
  }
  return { led, answer: late.open, replace }
}

test('auto_spawn on: a start given up that answers late with no id costs no other start its agent, on the roster or not', async ($, on) => {
  const { led, answer, replace } = await givenUp($, on)
  replace('accepted')
  led.state.members.ui!.id = 'accepted'
  // One the board has not recorded yet, as any start is for a moment.
  replace('starting')
  answer()
  await poll(led, 3)
  expect(led.stopped).toEqual(['late'])
})

test('auto_spawn on: a start given up is looked for until its agent is seen to end, through a list that fails and a stop that is lost', async ($, on) => {
  const { led, answer } = await givenUp($, on)
  led.reach.isListLost = true
  answer()
  await poll(led, 5)
  expect(led.stopped).toEqual([])
  led.reach.isStopLost = true
  led.reach.isListLost = false
  await poll(led, 2)
  expect(led.stopped.length).toBeGreaterThan(1)
  led.reach.isStopLost = false
  await poll(led, 2)
  const { length } = led.stopped
  expect(led.agents.find(one => one.id === 'late')?.status).toBe('killed')
  await poll(led, 5)
  expect(led.stopped).toEqual(Array.from({ length }, () => 'late'))
  expect(led.sends.filter(one => one.text.includes('outside the roster'))).toEqual([])
})

test('auto_spawn on: an agent listed without its start\'s mark is not stopped, and the coordinator is told once that it may be at work', async ($, on) => {
  const { led, answer, replace } = await givenUp($, on, () => '@ui: src/ui.ts')
  // Its coordinator starts another, which reads its brief: unread, it would be woken for it at every poll.
  replace('accepted')
  Object.assign(led.state.members.ui!, { id: 'accepted', last_read_seq: led.list.length })
  let seen = 0
  // The coordinator takes a turn for each wake, as a live one does.
  const pass = async (steps: number, ms = 1000): Promise<void> => {
    for (let i = 0; i < steps; i++) {
      await led.clock.advance(ms)
      if (led.sends.length === seen) continue
      seen = led.sends.length
      await $.turn.start({ text: '', turnId: `c1-${seen}`, agentId: 'c1' } as never)
      await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: `c1-${seen}`, reason: 'answer', agentId: 'c1' } as never)
      delete led.state.members.coordinator!.told
    }
  }
  const told = (): Led['sends'] => led.sends.filter(one => one.text.includes('One may be at work outside the roster'))
  // Unanswered, it is looked for by the second for a minute, then once a minute, and nothing is told.
  await pass(65)
  await pass(1, 60_000)
  await pass(3)
  expect(told()).toEqual([])
  // The answer gives it another minute of close looks.
  answer()
  await pass(55)
  expect(told()).toEqual([])
  // The last of them tells, a minute after the answer, and no slow look after it does.
  await pass(10)
  expect(told()).toHaveLength(1)
  await pass(1, 60_000)
  await pass(5)
  expect(led.stopped).toEqual([])
  expect(told()).toHaveLength(1)
  expect(told()[0]!.text).toContain('Swarm\'s own start of @ui')
})

test('auto_spawn on: once another run is taken up, a start given up in the one before is stopped and that run\'s member of its name is not', async ($, on) => {
  const NEXT = '/project/.swarm/next-20261122-100000'
  const { led, answer, replace } = await givenUp($, on)
  const next = { title: 'Next swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, ui: { role: 'worker', id: 'again', paths: 'src/ui.ts', last_read_seq: 1 } } }
  led.reach.fileOf = path => path === `${NEXT}/members.json` ? JSON.stringify(next) : undefined
  // This conversation takes the next run up as its coordinator, which the leader of an agent-led one may not.
  delete led.state.policy
  await poll(led, 1)
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${NEXT}" read coordinator` })).deny).toBeUndefined()
  expect(led.seen.restore).toBe(NEXT)
  replace('again')
  answer()
  await poll(led, 3)
  expect(led.stopped).toEqual(['late'])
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

const OPUS = 'claude-opus-5-6'
test('auto_spawn on: green checks start a verifier with no turn of the coordinator\'s, and a start the host refuses is one', async ($, on) => {
  let isRefused = false
  let led!: Led
  const asked: Record<string, unknown>[] = []
  on('agent.spawn', (_, e) => {
    asked.push({ ...e })
    if (isRefused) return { deny: 'Concurrent subagent limit reached' }
    led.agents.push({ id: 'u1', description: e.description, type: 'swarm:verifier', status: 'running', spawnedBy: 'swarm', model: OPUS })
    return { model: e.model ?? '' }
  })
  const item = { ...ITEM, start: 'hooks' }
  led = await owedRun($, on, { auto_spawn: 'on' }, item)
  led.state.members.ui = { role: 'verifier', model: 'opus', last_read_seq: 0 }
  // an entry that is no object is no member, and stops no start
  Object.assign(led.state.members, { broken: null })
  led.list.push({ agent: 'coordinator', to: ['ui', 'coordinator'], text: '@ui @coordinator CANDIDATE c1', ask: false, route: 'hooks-start', requests: 'c1', check: { candidate: 'c1', token: 't', state: 'green' } })
  await poll(led)
  expect(asked.map(one => [one.subagent_type ?? one.subagentType, one.model])).toEqual([['swarm:verifier', 'opus']])
  expect(recorded(led)).toEqual(['started ui u1  isolated=0'])
  expect(led.sends).toEqual([])
  // Nor later, while it works: the post stays unread past the time a held one waits.
  await poll(led, 330)
  expect(asked).toHaveLength(1)
  expect(led.sends).toEqual([])
  // The next one is refused.
  isRefused = true
  led.agents.pop()
  led.state.members.ui = { role: 'verifier', model: 'opus', last_read_seq: 0 }
  item.seq = 3
  await poll(led, 10)
  expect(asked).toHaveLength(2)
  expect(spawnWakes(led)).toBe(1)
})

for (const { role, predecessor } of [{ role: 'worker', predecessor: 'parser' }, { role: 'verifier', predecessor: 'check' }]) {
  test(`auto_spawn on: the ${role} registered by a handover is started on the roster's model once its predecessor rests`, async ($, on) => {
    let led!: Led
    const asked = starts(on, () => led, OPUS, undefined, `swarm:${role}`)
    led = await owedRun($, on, { auto_spawn: 'on' })
    const before = { role, id: predecessor === 'parser' ? 'a1' : 'v1', model: 'opus', effort: 'medium', last_read_seq: 1, killed: '1', replaced_by: 'ui', handed_over: 'heavy' }
    led.state.members[predecessor] = before
    if (role === 'verifier') led.agents.push({ id: 'v1', description: '@check: checks', type: 'swarm:verifier', status: 'running' })
    led.state.members.ui = { role, paths: 'src/ui.ts', model: 'opus', effort: 'medium', last_read_seq: 0 }
    await poll(led)
    // Its predecessor still ends the turn it handed over in: a try now would be refused, and its one attempt gone.
    expect([asked, outcomes(led), spawnWakes(led)]).toEqual([[], [], 0])
    led.agents.find(one => one.id === before.id)!.status = 'completed'
    await poll(led)
    expect(asked.map(one => [one.subagent_type ?? one.subagentType, one.model])).toEqual([[`swarm:${role}`, 'opus']])
    expect(recorded(led)).toEqual(['started ui u1  isolated=0'])
    expect([outcomes(led), spawnWakes(led), led.stopped]).toEqual([[{ member: 'ui', started: true }], 0, []])
  })
}

for (const { how, answers, why } of [
  { how: 'refuses', answers: () => ({ deny: 'No such model here' }), why: 'No such model here' },
  { how: 'starts on an older model', answers: undefined, why: `The host started @ui on claude-opus-5-5, not on ${OPUS}, so it was stopped.` },
]) {
  test(`auto_spawn on: a verifier registered by a handover that the host ${how} is the coordinator's to start`, async ($, on) => {
    let led!: Led
    if (answers) on('agent.spawn', answers)
    else starts(on, () => led, 'claude-opus-5-5', undefined, 'swarm:verifier')
    led = await owedRun($, on, { auto_spawn: 'on' })
    led.state.members.check = { role: 'verifier', id: 'v1', model: 'opus', effort: 'medium', last_read_seq: 1, killed: '1', replaced_by: 'ui', handed_over: 'heavy' }
    led.state.members.ui = { role: 'verifier', model: 'opus', effort: 'medium', last_read_seq: 0 }
    await poll(led)
    expect(outcomes(led)).toEqual([{ member: 'ui', started: false, why }])
    expect(led.board().filter(command => command.startsWith('start-failed '))).toEqual(['start-failed ui 2'])
    expect(spawnWakes(led)).toBe(1)
    expect(recorded(led)).toEqual([])
  })
}

for (const [name, fields] of [
  ['a specialist', { role: 'worker', profile: 'explorer' }],
  ['a verifier on an exact model', { role: 'verifier', model: 'claude-opus-5-5' }],
  ['a worker on an exact model', { role: 'worker', paths: 'src/ui.ts', model: 'claude-sonnet-5-5' }],
  ['a writer with no paths', { role: 'worker' }],
] as const) {
  test(`auto_spawn on: ${name} the report leaves to the hooks is not started by them, and the coordinator is woken`, async ($, on) => {
    let led!: Led
    const asked = starts(on, () => led)
    led = await owedRun($, on, { auto_spawn: 'on' })
    led.state.members.ui = { ...fields, last_read_seq: 0 }
    await poll(led)
    expect([asked, outcomes(led), spawnWakes(led)]).toEqual([[], [{ member: 'ui', started: false, why: expect.stringContaining("does not leave @ui's start to the hooks") }], 1])
  })
}

/** A run this conversation coordinates itself, at rest, with @ui left to the hooks: what the host was asked and what this conversation heard. */
async function ownRun($: Engine, on: On, isRefused: boolean) {
  const members: Record<string, Record<string, unknown>> = {
    coordinator: { role: 'coordinator', last_read_seq: 9 },
    lexer: { role: 'worker', id: 'a1', isolated: '0', last_read_seq: 9 }, ui: { role: 'worker', paths: 'src/ui.ts', last_read_seq: 0 },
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

for (const { name, role, lostFor, started, wakes } of [
  { name: 'at first: it is read again and the worker recorded', role: 'worker', lostFor: 500, started: ['started ui u1  isolated=0'], wakes: 0 },
  { name: 'nor a second later: nothing is recorded and the coordinator is woken once', role: 'worker', lostFor: 1500, started: [], wakes: 1 },
  { name: 'nor a second later, of a verifier', role: 'verifier', lostFor: 1500, started: [], wakes: 1 },
]) {
  test(`auto_spawn on: the agent list cannot be read after a start, ${name}`, async ($, on) => {
    let led!: Led
    const asked = starts(on, () => led, NEWEST, async () => { led.reach.isListLost = true }, `swarm:${role}`)
    led = await owedRun($, on, { auto_spawn: 'on' })
    led.state.members.old = { role, last_read_seq: 1, killed: '1', replaced_by: 'ui', handed_over: 'heavy' }
    led.state.members.ui = { role, paths: 'src/ui.ts', last_read_seq: 0 }
    for (let i = 0; i < 100 && !asked.length; i++) await led.clock.advance(100)
    await led.clock.advance(lostFor)
    led.reach.isListLost = false
    await poll(led)
    expect(asked).toHaveLength(1)
    expect(recorded(led)).toEqual(started)
    expect(spawnWakes(led)).toBe(wakes)
    // The worker nobody could see is stopped as soon as it is: the coordinator starts it now, and no two write the same files.
    expect(led.stopped).toEqual(started.length ? [] : ['u1'])
    if (started.length) return
    led.reach.isListLost = true
    const again = { tool_use_id: 'again', prompt: 'Use the board.', description: '@ui: again', subagentType: `swarm:${role}`, parentAgentId: 'c1',
      provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false }
    expect((await $.agent.spawn(again)).deny).toContain('could not list the agents')
    led.reach.isListLost = false
    expect((await $.agent.spawn(again)).deny).toBeUndefined()
    expect(led.stopped).toEqual(['u1'])
    expect(asked).toHaveLength(2)
  })
}

// A real host ends a background Agent call before the start it made has settled (seen 2026-12-25: no member of any run
// since 23 November had an `isolated`, so the hooks never started one).
for (const { isolation, expect: said } of [{ isolation: undefined, expect: 'isolated=0' }, { isolation: 'worktree', expect: 'isolated=1' }] as const) {
  test(`a start whose Agent call ended first is still recorded with its isolation: ${said}`, async ($, on) => {
    const state = swarmOf({ ui: { role: 'worker', paths: 'src/ui.ts', last_read_seq: 0 } })
    const { answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: ['ui'], text: '@ui BRIEF' }), roster: () => JSON.stringify(state) })
    const started: string[][] = []
    on('process.run', (_, e) => {
      if (e.argv.includes('started')) started.push([...e.argv.slice(4)])
      return answer(board(e))
    })
    on('agent.list', () => ({ value: [] }))
    let endCall!: () => void
    const isCallOver = new Promise<void>(resolve => { endCall = resolve })
    on('agent.spawn', async () => {
      await isCallOver
      return { model: 'sonnet', agentId: 'u1' }
    })
    let start: Promise<unknown> | undefined
    on('tool.call', (_, e) => {
      if (e.tool === 'Agent') {
        start = $.agent.spawn({
          tool_use_id: 'ui-call', prompt: 'Use the board.', description: '@ui: go', subagentType: 'swarm:worker',
          provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
        })
      }
      return { result: {} }
    })
    mock.clock(on)
    await drives($)
    await toolCall($, { tool: 'Agent', tool_use_id: 'ui-call', subagent_type: 'swarm:worker', description: '@ui: go', prompt: 'Use the board.', ...(isolation && { isolation }) })
    endCall()
    await start
    expect(started).toEqual([['ui', 'u1', '', said]])
  })
}
