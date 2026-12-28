import { expect, test, type Engine } from 'claude-code/testing'
import { type Draft, type On, ends, gate, ledRun } from './register.fixtures'

// Two stalls of one run (2026-12-25), rebuilt from its records with the board's own `attention` answer at each instant.
// What the host lists for a member whose turn ended: `waiting`, its task `completed`, while a background command of its
// own runs, and plain `completed` with none. The records do not say which it lists once that command has ended.
const RESTS = [
  ['its own command still runs', { status: 'waiting', taskStatus: 'completed' }],
  ['nothing of it runs', { status: 'completed', taskStatus: 'completed' }],
] as const
const HINT = { ready: false, asked: 0, paused: false, heavy: false, blocked_on: [] }
const RUN_POLICY = { coordinator: 'agent', accept: 'coordinator', close: 'user', wake_on_ready: 'off', wake_on_note: 'off', wake_on_turn_end: 'off' }
const BRIEF: Draft = { agent: 'coordinator', to: ['core', 'windows', 'verifier'], text: '@core @windows @verifier BRIEF', ask: false, brief: 'core,windows,verifier' }
const listed = (id: string, name: string, type: string) => ({ id, description: `@${name}: its task`, type: `swarm:${type}`, status: 'completed', taskStatus: 'completed' })

/** A run an agent coordinates, second in its role, at rest with every member; POSTS follow the brief, REPORT is the board's answer. */
async function restingRun($: Engine, on: On, members: Record<string, Record<string, unknown>>, posts: readonly Draft[], report: Record<string, unknown>, read: number) {
  const led = await ledRun($, on, undefined, {
    policy: RUN_POLICY,
    members: {
      coordinator: { role: 'coordinator', id: 'c2', former: ['c1'], handover: 1, last_read_seq: read, last_nudged_seq: 1 },
      ...members,
    },
  })
  led.list.splice(0, led.list.length, BRIEF, ...posts)
  led.agents.splice(0, led.agents.length, listed('c1', 'coordinator', 'coordinator'), listed('c2', 'coordinator', 'coordinator'),
    ...Object.entries(members).filter(([, one]) => one.id).map(([name, one]) => listed(String(one.id), name, String(one.role))))
  Object.assign(led.report, report)
  await turnOf($, 'c2-first', 'c2')
  /** The turn of the member ID ends in REST, and the host's notice of it arrives as the run's did. */
  const endsIn = async (id: string, rest: Readonly<Record<string, string>>): Promise<void> => {
    const at = led.agents.find(one => one.id === id)!
    Object.assign(at, { status: 'running', taskStatus: 'running' })
    await $.turn.start({ text: '', turnId: `${id}-last`, agentId: id } as never)
    await led.clock.advance(4000)
    led.sends.length = 0
    await $.turn.complete({ ...ends, turnId: `${id}-last`, agentId: id } as never)
    Object.assign(at, rest)
    await $.prompt.submit({ text: `<task-notification>\n<task-id>${id}</task-id>\n<status>completed</status>\n</task-notification>`, origin: { kind: 'task-notification' }, wait: false } as never)
  }
  const events = (kind: string): Record<string, unknown>[] => led.seen.commands.filter(command => command.startsWith(`event ${kind} `))
    .map(command => JSON.parse(command.slice(`event ${kind} `.length)) as Record<string, unknown>)
  return { ...led, endsIn, events }
}
const turnOf = async ($: Engine, turnId: string, agentId: string): Promise<void> => {
  await $.turn.start({ text: '', turnId, agentId } as never)
  await $.turn.complete({ ...ends, turnId, agentId } as never)
}
type Resting = Awaited<ReturnType<typeof restingRun>>
/** 10:07:32: the verifier has read its candidate, started a build and ended its turn; nothing else is at work. */
const atVerifier = ($: Engine, on: On): Promise<Resting> => restingRun($, on, {
  windows: { role: 'worker', id: 'w1', last_read_seq: 1 },
  verifier: { role: 'verifier', id: 'v1', last_read_seq: 3, last_nudged_seq: 3 },
}, [
  { agent: 'windows', to: ['coordinator'], text: 'READY', ask: false, kind: 'ready', uncovered: [] },
  { agent: 'coordinator', to: ['verifier'], text: '@verifier CANDIDATE c1', ask: false, requests: 'c1', check: { candidate: 'c1', token: 't1', state: 'green' } },
], { members: { windows: { ...HINT, ready: true }, verifier: HINT }, unread: {}, quiet: { key: '3::', waiting_on: [] } }, 2)
/** 10:47:15: a worker's READY is unread, the other worker ends its turn on a measurement, the next verifier is held. */
const atWorker = ($: Engine, on: On): Promise<Resting> => restingRun($, on, {
  core: { role: 'worker', id: 'k3', last_read_seq: 2, last_nudged_seq: 2 },
  windows: { role: 'worker', id: 'w2', last_read_seq: 1 },
  verifier: { role: 'verifier', last_read_seq: 0 },
}, [
  { agent: 'coordinator', to: ['core'], text: '@core one more change', ask: true },
  { agent: 'windows', to: ['coordinator'], text: 'READY', ask: false, kind: 'ready', uncovered: [] },
], {
  members: { core: HINT, windows: { ...HINT, ready: true }, verifier: HINT }, unread: { coordinator: 1, verifier: 1 }, unread_through: { coordinator: 3, verifier: 1 },
  items: [{ kind: 'unread', member: 'coordinator', seq: 3, text: '@coordinator has not read 1 post' }, { kind: 'question', member: 'core', seq: 2, text: '@core has not answered @coordinator' }],
  quiet: { key: '3:c2:infrastructure', waiting_on: ['question', 'unread'] },
}, 2)
const wait = async (run: Resting, seconds: number): Promise<void> => {
  for (let at = 0; at < seconds; at += 2) await run.clock.advance(2000)
}

for (const [rest, status] of RESTS) {
  for (const [stall, build, id] of [['a verifier with its candidate unjudged', atVerifier, 'v1'], ['a worker with a READY unread beside it', atWorker, 'k3']] as const) {
    test(`replay: the turn of ${stall} ends while ${rest}, and somebody is woken`, async ($, on) => {
      const run = await build($, on)
      await run.endsIn(id, status)
      await wait(run, 180)
      expect(run.sends.length).toBeGreaterThan(0)
    })
  }
}

const sentTo = (run: Resting): unknown[] => run.sends.map(one => one.to)

for (const [name, build, id, seq] of [['verifier with a candidate and no verdict', atVerifier, 'v1', 3], ['worker with a question unanswered', atWorker, 'k3', 2]] as const) {
  test(`a ${name} is asked as its turn ends, on no timer, and the coordinator hears only of a second silence`, async ($, on) => {
    const run = await build($, on)
    await run.endsIn(id, RESTS[0][1])
    // No time has passed: the host's notice of the turn's end is what sent it.
    await run.clock.advance(0)
    expect(sentTo(run)).toEqual([id])
    expect(run.sends[0]!.text).toContain(`#${seq} still has no answer`)
    await run.endsIn(id, RESTS[0][1])
    await run.clock.advance(0)
    expect(sentTo(run)).toEqual(['c2'])
    expect(run.sends[0]!.text).toContain('Swarm asked it once already')
    await turnOf($, 'c2-told', 'c2')
    await wait(run, 90)
    expect(run.sends.filter(one => one.to === id || one.text.includes('Swarm asked it once already'))).toHaveLength(1)
  })
}

// Seen live 2026-12-28: a member whose READY later ones had outdated was woken, answered that its own still stood, and
// two more wakes went by before it reported again.
const OWED = 'Your READY #3 no longer counts: @core\'s #4 came after it. Check your work against that and report READY again, in a line if nothing changed.'
for (const [owes, first] of [[OWED, `${OWED}\n`], ['', ''], [undefined, '']] as const) {
  const said = owes === undefined ? 'says nothing of its READY' : `says ${owes ? 'its READY is owed again' : 'nothing is owed'}`
  test(`a member woken for a mention hears first what the board says it owes: the report ${said}`, async ($, on) => {
    const run = await restingRun($, on, {
      core: { role: 'worker', id: 'k3', last_read_seq: 2 },
      windows: { role: 'worker', id: 'w1', last_read_seq: 1 },
    }, [{ agent: 'core', to: ['windows'], text: '@windows look again', ask: true }],
    { members: { core: HINT, windows: { ...HINT, ...(owes !== undefined && { owes }) } }, unread: { windows: 1 }, unread_through: { windows: 2 }, quiet: { key: '2::', waiting_on: [] } }, 2)
    await run.endsIn('k3', RESTS[1][1])
    await wait(run, 60)
    const wake = run.sends.find(one => one.to === 'w1')?.text ?? ''
    expect(wake.startsWith(`${first}New board mentions through #2. Run: python3 `)).toBe(true)
  })

  test(`a silent member hears first what the board says it owes: the report ${said}`, async ($, on) => {
    const run = await atWorker($, on)
    Object.assign(run.report, { members: { core: { ...HINT, ...(owes !== undefined && { owes }) } } })
    await run.endsIn('k3', RESTS[0][1])
    await run.clock.advance(0)
    expect(sentTo(run)).toEqual(['k3'])
    expect(run.sends[0]!.text.startsWith(`${first}Swarm: your turn ended and #2 still has no answer`)).toBe(true)
  })
}

test('a silence the member answers never reaches the coordinator', async ($, on) => {
  const run = await atVerifier($, on)
  await run.endsIn('v1', RESTS[0][1])
  await run.clock.advance(0)
  expect(sentTo(run)).toEqual(['v1'])
  run.list.push({ agent: 'verifier', to: ['coordinator'], text: 'PASS', ask: false, outcome: 'pass', candidate: 'c1' })
  await run.endsIn('v1', RESTS[1][1])
  await wait(run, 90)
  expect(run.sends.filter(one => one.text.includes('Swarm asked it once already'))).toEqual([])
  expect(sentTo(run)).not.toContain('v1')
})

test('a wake for something else carries the READY that no rule wakes for', async ($, on) => {
  const run = await atWorker($, on)
  run.page.text = '#3 @windows: READY\npeeked through=3 new=1 remaining=0\n'
  await run.endsIn('k3', RESTS[1][1])
  await run.clock.advance(0)
  await run.endsIn('k3', RESTS[1][1])
  await run.clock.advance(0)
  expect(run.sends.map(one => one.text)).toEqual([expect.stringContaining('#3 @windows: READY')])
})

test('the poll leaves a heartbeat with what it decides on, and says once why a wake is held', async ($, on) => {
  const run = await atWorker($, on)
  // A question to the coordinator while it is in a turn: owed, and held for the turn.
  Object.assign(run.agents.find(one => one.id === 'c2')!, { status: 'running', taskStatus: 'running' })
  await $.turn.start({ text: '', turnId: 'c2-second', agentId: 'c2' } as never)
  run.list.push({ agent: 'windows', to: ['coordinator'], text: 'Which one?', ask: true })
  await wait(run, 320)
  expect(run.events('held').map(one => one.reason)).toEqual(['busy'])
  expect(run.events('held')[0]!.waiting).toContain('unread')
  const [beat, ...more] = run.events('heartbeat')
  expect(more).toEqual([])
  expect(beat).toMatchObject({ busy: true, owed: 4, prompted: 0 })
  expect(Number(beat!.polls)).toBeGreaterThan(100)
})

test('a poll whose call the host never answers is logged and freed, and the next one still wakes, alone', async ($, on) => {
  const run = await atWorker($, on)
  const hung = gate()
  run.reach.recordHeld = hung.wait()
  await wait(run, 4)
  delete run.reach.recordHeld
  await wait(run, 56)
  expect(run.events('poll-stuck')).toHaveLength(1)
  await run.endsIn('k3', RESTS[0][1])
  await run.clock.advance(0)
  expect(sentTo(run)).toEqual(['k3'])
  // The freed poll comes back late: it sends nothing of its own.
  hung.open()
  await wait(run, 10)
  expect(sentTo(run)).toEqual(['k3'])
})

for (const [rest, status, isHeld] of [[...RESTS[0], true], [...RESTS[1], false]] as const) {
  test(`a quiet run whose coordinator rests while ${rest} is ${isHeld ? 'left alone for ten minutes' : 'woken at once'}`, async ($, on) => {
    const run = await restingRun($, on, { windows: { role: 'worker', id: 'w1', last_read_seq: 2 } }, [
      { agent: 'windows', to: ['coordinator'], text: 'READY', ask: false, kind: 'ready', uncovered: [] },
    ], { members: { windows: { ...HINT, ready: true } }, unread: {}, quiet: { key: '2::', waiting_on: [] } }, 2)
    Object.assign(run.agents.find(one => one.id === 'c2')!, status)
    await turnOf($, 'w1-last', 'w1')
    await wait(run, 540)
    expect(run.events('idle').length > 0).toBe(!isHeld)
    // A command that never ends holds it back no longer than ten minutes.
    await wait(run, 90)
    expect(run.events('idle').length).toBeGreaterThan(0)
  })
}

test('a member that goes from an Agent call to its own command alone is seen to be at rest, though nothing else changed', async ($, on) => {
  const run = await atWorker($, on)
  const core = run.agents.find(one => one.id === 'k3')!
  Object.assign(core, { status: 'waiting', taskStatus: 'running' })
  await wait(run, 70)
  expect(sentTo(run)).not.toContain('k3')
  Object.assign(core, { taskStatus: 'completed' })
  await wait(run, 70)
  expect(sentTo(run)).toContain('k3')
})

test('a wake lost on a member held by its own command is made ready to send again', async ($, on) => {
  const run = await atWorker($, on)
  Object.assign(run.agents.find(one => one.id === 'k3')!, RESTS[0][1])
  Object.assign(run.state.members.core!, { last_read_seq: 1, last_nudged_seq: 2, told: { seq: 2, at: await run.clock.now() / 1000, times: 1 } })
  await wait(run, 40)
  expect(run.seen.commands).toContain('rearm 0 k3')
})

for (const [from, member, expected] of [['core', 'windows', 'k3'], ['coordinator', 'windows', 'c2']] as const) {
  test(`the answer of a member on call, its milestone landed, wakes @${from} that asked, and nobody else`, async ($, on) => {
    const run = await restingRun($, on, {
      core: { role: 'worker', id: 'k3', last_read_seq: 2, last_nudged_seq: 2 },
      windows: { role: 'worker', id: 'w1', on_call: '1', milestone: 'a', milestone_held: '1', last_read_seq: 2, last_nudged_seq: 2 },
    }, [
      { agent: from, to: [member], text: `@${member} why is it one?`, ask: true },
      { agent: member, to: [from], text: 'the parser counts from it', ask: false, re: [2] },
    ], { members: { core: { ...HINT, ready: from === 'coordinator' }, windows: { ...HINT, ready: true } }, unread: { [from]: 1 }, unread_through: { [from]: 3 }, quiet: { key: '3::', waiting_on: [] } }, from === 'coordinator' ? 2 : 3)
    await run.endsIn('w1', RESTS[1][1])
    await wait(run, 60)
    expect([...new Set(sentTo(run))]).toEqual([expected])
  })
}

test('a question wakes a member on call though its milestone has landed', async ($, on) => {
  const run = await restingRun($, on, {
    core: { role: 'worker', id: 'k3', last_read_seq: 2 },
    windows: { role: 'worker', id: 'w1', on_call: '1', milestone: 'a', milestone_held: '1', last_read_seq: 1 },
  }, [{ agent: 'core', to: ['windows'], text: '@windows why is it one?', ask: true }],
  { members: { core: HINT, windows: { ...HINT, ready: true } }, unread: { windows: 1 }, unread_through: { windows: 2 }, quiet: { key: '2::', waiting_on: [] } }, 2)
  await run.endsIn('k3', RESTS[1][1])
  await wait(run, 60)
  expect([...new Set(sentTo(run))]).toEqual(['w1'])
})
