import type { McpToolInputs } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import { wakeMessage } from './command'
import { ends, BOARD, BRIEFED, CHECKED, OWNED, PANE, ROSTER, ROSTER_STATE, agent, drives, idleHost, served, swarmOf, projectHost, boundaryRun, checkRun, commandCompactionFixture, drivenRun, economyRun, gate, growPast, handBackRun, hostHandBack, lsFiles, owning, plainHandBack, posts, regrow, settle, toolCall, wakeRun, type Draft } from './register.fixtures'

test('a /compact command whose call returns before its compaction event is settled by that event', async ($, on) => {
  const { usage, stages, asked, raise } = commandCompactionFixture(on, $, () => true)
  const clock = mock.clock(on)
  await growPast($, clock, usage)
  expect(asked).toHaveLength(1)
  await clock.advance(1000)
  await raise()
  await clock.advance(10)
  expect(stages.filter(line => line.stage !== 'not-owed' && line.stage !== 'owed')).toEqual([{ stage: 'done', route: 'command' }])
})

test('a /compact command that raises no event in time fails as temporary, is asked once more after a pause, and then stops', async ($, on) => {
  const { seen, usage, stages, asked } = commandCompactionFixture(on, $, () => false)
  const clock = mock.clock(on)
  await growPast($, clock, usage)
  expect(asked).toHaveLength(1)
  await clock.advance(60_000)
  const failed = () => stages.filter(line => line.stage === 'failed')
  const why = 'the /compact command raised no compaction in time'
  expect(failed()).toEqual([{ stage: 'failed', route: 'command', why, failure: 'temporary', stopped: false }])
  expect(seen.toasts.at(-1)).toContain('Swarm asks once more after a pause')
  await regrow($, clock, usage, 'ct-cooling')
  expect([asked.length, stages.at(-1)]).toEqual([1, { stage: 'not-owed', why: 'a compaction failed a moment ago' }])
  await clock.advance(300_000)
  await regrow($, clock, usage, 'ct-again')
  expect(asked).toHaveLength(2)
  await clock.advance(60_000)
  expect(failed().at(-1)).toEqual({ stage: 'failed', route: 'command', why, failure: 'temporary', stopped: true })
  expect(seen.toasts.at(-1)).toContain('Swarm does not ask again in this session')
  await regrow($, clock, usage, 'ct-stopped')
  expect([asked.length, stages.at(-1)]).toEqual([2, { stage: 'not-owed', why: 'compaction failed in this session' }])
})

// units.test.ts reads `re"ad"` as no board call; the hook must refuse it, not pass it as a command it cannot check.
test('a member\'s board command whose action is quoted apart is refused before Bash runs', async ($, on) => {
  const state = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '1', last_read_seq: 1 },
  } }
  served(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice')] as never }))
  const ran: string[] = []
  on('tool.call', (_, e) => {
    ran.push(String((e as { command?: unknown }).command ?? ''))
    return { result: {} }
  })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  ran.length = 0
  for (const action of ['re"ad"', '"read"x', '"read']) {
    const command = `python3 /p/board.py ${OWNED} ${action} alice`
    expect((await toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })).deny, command).toContain('The board refused this command')
  }
  expect(ran).toEqual([])
})

// An amount to add and a total are two things the user says: each authorises its own form alone. An amount is one
// raise: the write the board took uses it up, and one that did not happen keeps it for the retry.
test('the user\'s "raise it by 500k" authorises one increment and no total, and "set the budget to 3M" the total and no increment', async ($, on) => {
  const state = { title: 'Demo swarm', limits: { budget: '1000000' }, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
  } }
  const { seen, answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }), roster: () => JSON.stringify(state) })
  // The board writes the last `budget=` of a limit, as board.py does: `+N` adds, a figure sets.
  const write = (words: string[]) => {
    const asked = words.findLast(word => word.startsWith('budget='))?.slice('budget='.length)
    if (asked !== undefined) state.limits.budget = String(asked.startsWith('+') ? Number(state.limits.budget) + Number(asked) : Number(asked))
  }
  const fails = { board: false, bash: false, bashWrites: true }
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] !== 'limit') return answer(stdout)
    if (fails.board) return { value: { exitCode: 1, stdout: '', stderr: 'board.py: the roster is locked', isStdoutTruncated: false, isStderrTruncated: false } }
    write(e.argv.slice(4))
    return answer('')
  })
  on('agent.list', () => ({ value: [] }))
  on('tool.call', (_, e) => {
    const command = String((e as { command?: unknown }).command ?? '')
    if (e.tool === 'Bash' && command.includes(' limit ') && fails.bashWrites) write(command.split(' '))
    return fails.bash && e.tool === 'Bash' ? { isError: true as const, result: 'exit 1' } : { result: {} }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  const limit = (...options: string[]) => toolCall($, { tool: 'mcp__swarm__board', action: 'limit', options } as never)
  const bash = (options: string) => toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" limit ${options}` })
  const USERS = 'the budget is the user\'s to set'
  const raiseBy500k = () => $.prompt.submit({ text: 'raise it by 500k', origin: { kind: 'composer' }, wait: false })
  await raiseBy500k()
  // an increment always raises: the board tool adds --raise for it, whatever it adds
  expect((await limit('budget=+500000')).deny).toBeUndefined()
  expect([seen.commands.at(-1), state.limits.budget]).toEqual(['limit --raise budget=+500000', '1500000'])
  // one request, one increment: the same amount again needs the user's word again, by either way
  expect((await limit('--raise', 'budget=+500000')).deny).toContain(USERS)
  expect((await bash('--raise budget=+500000')).deny).toContain(USERS)
  expect(state.limits.budget).toBe('1500000')
  // and it names no total
  await raiseBy500k()
  expect((await limit('--raise', 'budget=500000')).deny).toContain(USERS)
  expect((await bash('--raise budget=500000')).deny).toContain(USERS)
  // a write the board refused applied nothing: the word is kept, and the retry uses it
  fails.board = true
  expect((await limit('budget=+500000')).deny).toContain('the roster is locked')
  fails.board = false
  expect((await limit('budget=+500000')).deny).toBeUndefined()
  expect((await limit('budget=+500000')).deny).toContain(USERS)
  expect(state.limits.budget).toBe('2000000')
  // two raises at once share no word: one is refused
  await raiseBy500k()
  const both = await Promise.all([limit('budget=+500000'), limit('budget=+500000')])
  expect(both.map(one => one.deny?.includes(USERS) ?? false).sort()).toEqual([false, true])
  expect(state.limits.budget).toBe('2500000')
  // nor do two in one command
  await raiseBy500k()
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" limit --raise budget=+500000; python3 /p/board.py "${OWNED}" limit --raise budget=+500000` })).deny).toContain(USERS)
  // a command the hooks refuse before it runs keeps the word
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" limit --raise budget=+500000`, run_in_background: true } as never)).deny).toContain('Do not run background watcher')
  // a Bash command that failed with the budget as it was keeps the word; one that failed after the raise does not
  fails.bash = true
  fails.bashWrites = false
  expect((await bash('--raise budget=+500000')).isError).toBe(true)
  fails.bashWrites = true
  expect((await bash('--raise budget=+500000')).isError).toBe(true)
  fails.bash = false
  expect(state.limits.budget).toBe('3000000')
  expect((await bash('--raise budget=+500000')).deny).toContain(USERS)
  // a total writes the same budget however often it is set: it stays the user's word
  await $.prompt.submit({ text: 'set the budget to 3M', origin: { kind: 'composer' }, wait: false })
  expect((await limit('--raise', 'budget=3000000')).deny).toBeUndefined()
  expect((await limit('--raise', 'budget=3000000')).deny).toBeUndefined()
  expect((await bash('--raise budget=3000000')).deny).toBeUndefined()
  expect((await limit('--raise', 'budget=+3000000')).deny).toContain(USERS)
  expect((await bash('--raise budget=+3000000')).deny).toContain(USERS)
})

// What the run may rise to by itself is the user's word, as the budget is: at `limit` and in the title `init` is given.
test('an envelope takes a figure the user wrote, and lowering or clearing it takes none', async ($, on) => {
  // a run that has spent: one with nothing spent is held to the user's word as the conversation takes it (below)
  const state = { title: 'Demo swarm', limits: { budget: '3000000', budget_envelope: '5000000' }, usage: { tokens: { coordinator: 1 } }, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }
  const { seen } = served(on, { board: () => posts({ agent: 'coordinator', to: [], text: 'started' }), roster: () => JSON.stringify(state) })
  idleHost(on)
  const clock = mock.clock(on)
  await settle(clock, $)
  const USERS = 'the budget is the user\'s to set'
  const PLAIN = 'Nothing ran: start the run'
  const tool = (...options: string[]) => toolCall($, { tool: 'mcp__swarm__board', action: 'limit', options } as never)
  const init = (title: string) => toolCall($, { tool: 'mcp__swarm__board', action: 'init', name: 'next', title } as never)
  const bash = (command: string) => toolCall($, { tool: 'Bash', command })
  const limit = (options: string) => bash(`python3 /p/board.py "${OWNED}" limit ${options}`)
  const start = (title: string) => bash(`python3 /p/board.py /project/.swarm/next init ${title}`)
  const lastLimit = () => seen.commands.findLast(command => command.startsWith('limit'))
  const refused: readonly [string, () => ReturnType<typeof bash>, string][] = [
    ['raise by the tool', () => tool('budget_envelope=8000000'), USERS],
    ['raise by the tool, said so', () => tool('--raise', 'budget_envelope=8000000'), USERS],
    ['raise in Bash', () => limit('--raise budget_envelope=8000000'), USERS],
    ['beside a cut', () => tool('budget=2000000', 'budget_envelope=8000000'), USERS],
    ['an increment', () => tool('--raise', 'budget_envelope=+500000'), USERS],
    ['no plain count', () => tool('--raise', 'budget_envelope=8e6'), USERS],
    ['a shell variable', () => limit('--raise budget_envelope=$E'), USERS],
    ['init by the tool', () => init('Sweep budget_envelope=8000000'), USERS],
    ['init with a policy after it', () => init('Sweep budget_envelope=8000000 gate=on'), USERS],
    ['init in Bash', () => start('"Sweep" budget_envelope=8000000'), USERS],
    ['init in Bash, in the quoted title', () => start("'Sweep budget_envelope=8000000'"), USERS],
    ['init through a variable', () => bash('S=/p/board.py; python3 $S /project/.swarm/next init Sweep budget_env"elope"=8000000'), PLAIN],
  ]
  for (const [label, call, why] of refused) expect([label, (await call()).deny?.includes(why)]).toEqual([label, true])
  expect(seen.commands.filter(command => /^(?:limit|init)\b/.test(command))).toEqual([])
  // lowered or cleared, it lets the run spend less: nobody's word is needed, and no --raise is added
  for (const option of ['budget_envelope=4000000', 'budget_envelope=', 'budget_envelope=0']) {
    expect([option, (await tool(option)).deny, lastLimit()]).toEqual([option, undefined, `limit ${option}`])
    expect([option, (await limit(option)).deny]).toEqual([option, undefined])
  }
  // a title the shell still changes names no envelope that can be read: it is not refused for what it might spell
  await ['"Why does it fail?"', "'Fix the `parse` crash'", '"Cost under $5 for {a,b}"'].reduce<Promise<void>>(async (earlier, title) => {
    await earlier
    expect([title, (await start(title)).deny]).toEqual([title, undefined])
  }, Promise.resolve())
  // once the user has written the figure, every way takes it, and only that figure
  await $.prompt.submit({ text: 'start with 3M, up to 8M if it needs it', origin: { kind: 'composer' }, wait: false })
  expect([(await tool('budget_envelope=8000000')).deny, lastLimit()]).toEqual([undefined, 'limit --raise budget_envelope=8000000'])
  expect((await limit('--raise budget_envelope=8000000')).deny).toBeUndefined()
  expect((await tool('budget_envelope=9000000')).deny).toContain(USERS)
  expect((await init('Sweep budget_envelope=9000000')).deny).toContain(USERS)
  expect((await start('"Sweep" budget_envelope=8000000')).deny).toBeUndefined()
})

// A command that holds the script and the option's name in variables is read by no guard before it runs, so what is
// judged is the roster of the run it made, as this conversation takes it. A run that has spent is an older one resumed.
const NEXT_RUN = '/project/.swarm/next-20261117-101010'
// Where the board's action stands in the hooks' own call: python3, the script, the run folder, then the action.
const ACTION_AT = 3
const POLL_MS = 2000
const HIDDEN_ENVELOPE = 'X=elope; S=/p/board.py; python3 $S /project/.swarm/next init "Sweep budget_env$X=8000000"'
async function takesRunMade($: Parameters<typeof toolCall>[0], on: Parameters<typeof owning>[0], state: { roster: string; said?: string; isRefused?: boolean | '--raise' | (() => boolean); started?: readonly { id: string; teammateId?: string }[]; commands?: readonly string[]; second?: { said: string; roster: string } }): Promise<{ limits: string[]; taken: string; context: string; commandsSeen: string[]; clock: ReturnType<typeof mock.clock> }> {
  let pointer = 'old-20261116-101010'
  const { seen, answer, board } = owning(on, {
    exists: true,
    board: () => posts({ agent: 'coordinator', to: [], text: 'started' }),
    read: path => path === '/project/.swarm/current' ? `${pointer}\n` : undefined,
    roster: () => state.roster,
  })
  on('process.run', (_, e) => e.argv[ACTION_AT] === 'limit' && (state.isRefused === true || (typeof state.isRefused === 'function' && state.isRefused()) || (typeof state.isRefused === 'string' && e.argv.includes(state.isRefused))) ? { value: { exitCode: 1, stdout: '', stderr: 'locked', isStdoutTruncated: false, isStderrTruncated: false } } : answer(board(e)))
  on('agent.list', () => ({ value: (state.started ?? []).map(agent => ({ ...agent, description: '@parser', type: 'swarm:worker', status: 'running' })) as never }))
  let made = 'next-20261117-101010'
  on('tool.call', () => {
    pointer = made
    return { result: { stdout: `/project/.swarm/${made}\n`, stderr: '' } }
  })
  const usage = { model: 'sonnet', input_tokens: 100, output_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage }
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  if (state.said) await $.prompt.submit({ text: state.said, origin: { kind: 'composer' }, wait: false })
  const context = await (state.commands ?? [HIDDEN_ENVELOPE]).reduce<Promise<string>>(async (earlier, command) => {
    const said = await earlier
    const made = await toolCall($, { tool: 'Bash', command })
    expect([command, made.deny]).toEqual([command, undefined])
    return `${said} ${(made.context ?? []).join(' ')}`
  }, Promise.resolve(''))
  if (state.second) {
    // said while this conversation drives the run just made, and then it makes another
    await $.prompt.submit({ text: state.second.said, origin: { kind: 'composer' }, wait: false })
    state.roster = state.second.roster
    made = 'third-20261118-101010'
    const again = await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /project/.swarm/third init "Sweep budget_envelope=8000000"' })
    expect(again.deny).toBeUndefined()
  }
  return { limits: seen.commands.filter(command => command.startsWith('limit')), taken: seen.restore, context, commandsSeen: seen.commands, clock }
}
const ALREADY_SPENT = 120_000
const madeWith = (limits: Record<string, string>, used = 0, isAllocated = true): string =>
  JSON.stringify({ title: 'Sweep', ...(isAllocated ? { auto_budget: true } : {}), limits, usage: { tokens: { coordinator: used } }, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } })

test('a run made with an envelope nobody named loses it as the conversation takes it', async ($, on) => {
  const { limits, taken, context } = await takesRunMade($, on, { roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }) })
  expect([limits, taken]).toEqual([['limit budget_envelope='], NEXT_RUN])
  expect(context).toContain('took back a budget envelope of 8.0M')
})

// However the command spelled it: read off no command, so no spelling is a way round. A script file's init is read by
// nothing, and its run is held when a board command first names it.
const UNREAD_WAYS: readonly (readonly [string, readonly string[]])[] = [
  ['a variable in the title', ['E=budget_envelope=8000000; python3 /p/board.py /project/.swarm/next init Sweep "$E"']],
  ['braces', ['python3 /p/board.py /project/.swarm/next init {Sweep,budget_envelope}=8000000']],
  ['a script file', ['bash /tmp/start.sh', `python3 /p/board.py "${NEXT_RUN}" read coordinator`]],
]
UNREAD_WAYS.forEach(([way, commands]) => {
  test(`a run made with an envelope nobody named loses it: ${way}`, async ($, on) => {
    const { limits, taken } = await takesRunMade($, on, { roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }), commands })
    expect([limits, taken]).toEqual([['limit budget_envelope='], NEXT_RUN])
  })
})

// The budget the same way: `limit --raise` beside the `init`, both behind variables, met no guard. `limit budget=` ends
// the board's allocation for good, so a run without it holds a figure somebody set.
const BUDGET_WAYS: readonly (readonly [string, string, string | undefined, readonly string[]])[] = [
  ['a raise nobody named is set back', madeWith({ budget: '9000000' }, 0, false), undefined, ['limit budget=3000000']],
  ['a budget nobody lifted is set again', madeWith({}, 0, false), undefined, ['limit budget=3000000']],
  ['a raise and an envelope go in one command', madeWith({ budget: '9000000', budget_envelope: '12000000' }, 0, false), undefined, ['limit budget=3000000 budget_envelope=']],
  ['the figure the user wrote stands', madeWith({ budget: '9000000' }, 0, false), 'set the budget to 9M', []],
  // the board ends an envelope with the cut: the one the user named is set again
  ['a raise nobody named beside the envelope the user wrote', madeWith({ budget: '9000000', budget_envelope: '12000000' }, 0, false), 'it may rise to 12M', ['limit budget=3000000', 'limit --raise budget_envelope=12000000']],
  ['a cut stands', madeWith({ budget: '1000000' }, 0, false), undefined, []],
  ['the board\'s own allocation stands', madeWith({ budget: '7400000' }), undefined, []],
  ['a run that has spent keeps its raise', madeWith({ budget: '9000000' }, ALREADY_SPENT, false), undefined, []],
  ['a member id nobody started an agent under proves no run under way', JSON.stringify({ title: 'Sweep', limits: { budget: '9000000' }, members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 0 } } }), undefined, ['limit budget=3000000']],
]
BUDGET_WAYS.forEach(([what, roster, said, expected]) => {
  test(`the budget of a run just made is the user's too: ${what}`, async ($, on) => {
    const { limits, taken } = await takesRunMade($, on, { roster, ...(said ? { said } : {}) })
    expect([limits, taken]).toEqual([[...expected], NEXT_RUN])
  })
})

const STARTED_ROSTER = JSON.stringify({ title: 'Sweep', limits: { budget: '9000000' }, members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 0 } } })
const STARTED_AS: readonly (readonly [string, { id: string; teammateId?: string }])[] = [
  ['under its agent id', { id: 'a1' }],
  // the roster keeps a teammate's address, which is not the id the host lists it under
  ['under its teammate address', { id: 'agent-7', teammateId: 'a1' }],
]
STARTED_AS.forEach(([how, agent]) => {
  test(`a run with a member the host started ${how} keeps its raise`, async ($, on) => {
    const { limits, taken } = await takesRunMade($, on, { roster: STARTED_ROSTER, started: [agent] })
    expect([limits, taken]).toEqual([[], NEXT_RUN])
  })
})

test('a cut that ended the user\'s envelope, which could not be set again, is said as that with the command that sets it', async ($, on) => {
  const { limits, context } = await takesRunMade($, on, { roster: madeWith({ budget: '9000000', budget_envelope: '12000000' }, 0, false), said: 'it may rise to 12M', isRefused: '--raise' })
  // the refused raise is answered before the board sees it
  expect(limits).toEqual(['limit budget=3000000'])
  expect(context).toContain('could not set it again')
  expect(context).toContain('limit --raise budget_envelope=12000000')
  expect(context).not.toContain('could not take back')
})

test('a figure the user named while this conversation drove one run is no word on the next run it makes', async ($, on) => {
  const { limits, taken } = await takesRunMade($, on, {
    roster: madeWith({ budget: '3000000' }),
    second: { said: 'it may rise to 8M', roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }) },
  })
  expect([limits, taken]).toEqual([['limit budget_envelope='], '/project/.swarm/third-20261118-101010'])
})

test('an envelope that could not be cleared is cleared at the next poll', async ($, on) => {
  let isRefused = true
  const { limits, clock, commandsSeen } = await takesRunMade($, on, { roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }), isRefused: () => isRefused })
  expect(limits).toEqual([])
  isRefused = false
  await clock.advance(POLL_MS)
  expect(commandsSeen.filter(command => command.startsWith('limit'))).toEqual(['limit budget_envelope='])
})

test('an envelope still to be cleared is cleared before a step is charged, so the board cannot raise to it first', async ($, on) => {
  let isRefused = true
  const { commandsSeen } = await takesRunMade($, on, { roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }), isRefused: () => isRefused })
  isRefused = false
  for await (const _ of $.turn.step({ turnId: 'c1', index: 0, model: 'sonnet', messageCount: 1 })) { /* no chunks */ }
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer', usage: { model: 'sonnet', input_tokens: 100, output_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } } as never)
  const acted = commandsSeen.filter(command => command.startsWith('limit') || command.startsWith('account')).map(command => command.split(' ')[0])
  expect(acted.slice(0, 2)).toEqual(['limit', 'account'])
})

test('a run made with the envelope the user wrote keeps it', async ($, on) => {
  const { limits, taken } = await takesRunMade($, on, { roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }), said: 'start with 3M, up to 8M if it needs it' })
  expect([limits, taken]).toEqual([[], NEXT_RUN])
})

test('a run that has spent keeps its envelope when a conversation takes it: it was not made here', async ($, on) => {
  const { limits, taken } = await takesRunMade($, on, { roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }, ALREADY_SPENT) })
  expect([limits, taken]).toEqual([[], NEXT_RUN])
})

test('a run whose roster cannot be read is taken for one with an envelope nobody named', async ($, on) => {
  expect((await takesRunMade($, on, { roster: '{' })).limits).toEqual(['limit budget_envelope='])
})

test('a run whose envelope could not be cleared is taken all the same, and the coordinator is told to clear it', async ($, on) => {
  const { taken, context } = await takesRunMade($, on, { roster: madeWith({ budget: '3000000', budget_envelope: '8000000' }), isRefused: true })
  expect(taken).toBe(NEXT_RUN)
  expect(context).toContain('could not take back a budget envelope of 8.0M')
})

test('a report that quotes the frame\'s closing tag is read to the frame\'s own close, its last sentence included', async ($, on) => {
  const { posted } = handBackRun(on)
  const clock = mock.clock(on)
  await settle(clock, $)
  await $.turn.start({ text: '', turnId: 'p1', agentId: 'a1' } as never)
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })).deny).toBeUndefined()
  const report = `The hand-back parser stopped at the first </agent-message> it met. ${'It matched lazily. '.repeat(20)}\n</agent-message>\nFINAL-SENTENCE: the closer is now read at column zero.`
  await hostHandBack($, 'a1', report)
  expect(posted).toHaveLength(1)
  expect(posted[0]?.text).toContain('FINAL-SENTENCE: the closer is now read at column zero.')
  expect(posted[0]?.text).not.toContain('That "other Claude session"')
})

test('a hand-back posted in parts carries its question on the last part alone, and one cut short leaves no question open', async ($, on) => {
  const { seen, posted, fails, state } = handBackRun(on)
  const clock = mock.clock(on)
  await settle(clock, $)
  const long = `${'A'.repeat(11_000)}TAIL-FINDING ${'B'.repeat(500)}. Should the sweep go on?`
  await $.turn.start({ text: '', turnId: 'p1', agentId: 'a1' } as never)
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })).deny).toBeUndefined()
  await hostHandBack($, 'a1', long)
  // one question, one open ask: the engine counts a post with ask true as a question until one answers it
  expect(posted.map(post => post.flags)).toEqual([['--no-ask', '--handback'], ['--ask', '--handback']])
  // the second part refused: the first went up asking nothing, and the coordinator gets the report whole
  fails.at = 4
  state.members.parser!.last_read_seq = 4
  await $.turn.start({ text: '', turnId: 'p2', agentId: 'a1' } as never)
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })).deny).toBeUndefined()
  const heard = await hostHandBack($, 'a1', long.replace('TAIL-FINDING', 'LATER-FINDING'))
  expect(posted.slice(2).map(post => post.flags)).toEqual([['--no-ask', '--handback']])
  expect([heard.drop, seen.prompts.at(-1)?.includes('LATER-FINDING'), seen.prompts.at(-1)?.includes('Should the sweep go on?')]).toEqual([undefined, true, true])
})

test('closing words that ask a question after the member\'s own post reach the coordinator, not a file', async ($, on) => {
  const { seen, posted, kept } = handBackRun(on)
  const clock = mock.clock(on)
  await settle(clock, $)
  await $.turn.start({ text: '', turnId: 'p1', agentId: 'a1' } as never)
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'post', text: '@coordinator parser tests pass', agentId: 'a1' })).deny).toBeUndefined()
  // words that ask nothing after the member's own post stay beside it
  expect((await hostHandBack($, 'a1', 'Posted the update.')).drop).toBeDefined()
  expect(Object.values(kept)).toEqual(['Posted the update.'])
  await $.turn.start({ text: '', turnId: 'p2', agentId: 'a1' } as never)
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'post', text: '@coordinator lexer seam checked', agentId: 'a1' })).deny).toBeUndefined()
  const asked = await hostHandBack($, 'a1', 'Posted. Should I also cover the lexer seam?')
  expect(Object.values(kept)).toEqual(['Posted the update.'])
  expect([asked.drop, seen.prompts.at(-1)?.includes('Should I also cover the lexer seam?')]).toEqual([undefined, true])
  expect(posted.every(post => post.flags[0] === '--no-ask')).toBe(true)
})

for (const isAsked of [true, false]) test(`a turn of board reads after a question put to the member is heard, and one after a post that asks nothing is kept (${isAsked})`, async ($, on) => {
  // the coordinator's post after the member's READY: a question by its field, or the same words without it
  const { posted, kept } = handBackRun(on, [{ agent: 'coordinator', to: ['parser'], text: '@parser which file holds the grammar?', ask: isAsked }])
  const clock = mock.clock(on)
  await settle(clock, $)
  await $.turn.start({ text: '', turnId: 'p1', agentId: 'a1' } as never)
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'a1' })).deny).toBeUndefined()
  await hostHandBack($, 'a1', 'src/grammar.ts holds it; the parser reads nothing else.')
  expect([posted.length, Object.keys(kept).length]).toEqual(isAsked ? [1, 0] : [0, 1])
})

test('a known member is refused its edits and commands while its run\'s roster cannot be read', async ($, on) => {
  const state = { title: 'Guard swarm', closed: false, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  // Once the closed roster has been read, the run's folder is gone from under it (as when it is archived).
  let closedReads = 0
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }),
    roster: () => {
      if (state.closed && closedReads++ > 0) throw new Error('ENOENT: the roster cannot be read')
      return JSON.stringify(state)
    },
    exists: true,
  })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice')] as never }))
  const ran: string[] = []
  on('tool.call', (_, e) => {
    ran.push(e.tool)
    return { result: {} }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  // the member's own board call places it in the run
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'alice-1' })).deny).toBeUndefined()
  // the run closes: its turn's charge reads it closed and lets it go, and the roster cannot be read after that
  state.closed = true
  await $.turn.start({ text: '', turnId: 'a-1', agentId: 'alice-1' } as never)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'a-1', agentId: 'alice-1',
    usage: { model: 'm', input_tokens: 10, output_tokens: 3, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } } as never)
  expect(closedReads).toBeGreaterThan(1)
  ran.length = 0
  const edit = await toolCall($, { tool: 'Edit', file_path: '/project/src/bob/b.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })
  const bash = await toolCall($, { tool: 'Bash', command: 'rm -rf src/bob', agentId: 'alice-1' })
  expect([edit.deny, bash.deny]).toEqual([expect.stringContaining('could not read the run\'s roster'), expect.stringContaining('could not read the run\'s roster')])
  expect(ran).toEqual([])
})

test('a member whose run is paused or spent while it starts or resumes is stopped, not retired', async ($, on) => {
  const state = { title: 'Held swarm', limits: { budget: '1000' }, usage: { tokens: {} as Record<string, number> }, paused: undefined as string | undefined,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      alice: { role: 'worker', id: '', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
      bob: { role: 'worker', id: 'bob-1', paths: 'src/bob', isolated: '0', last_read_seq: 1 },
    } }
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    if (e.argv[3] === 'started') state.members.alice.id = e.argv[5] ?? ''
    return answer(board(e))
  })
  on('agent.list', () => ({ value: [agent('bob-1', 'bob: lexer', 'completed')] as never }))
  const meanwhile = { change: () => {} }
  on('agent.spawn', (_, e) => {
    meanwhile.change()
    return { model: 'sonnet', agentId: e.resume?.agentId ?? 'alice-1' }
  })
  const stopped: string[] = []
  on('tool.call', (_, e) => {
    if (e.tool === 'TaskStop' && e.task_id) stopped.push(e.task_id)
    return { result: {} }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  const spawn = { tool_use_id: 'start', prompt: 'Read your brief.', subagentType: 'swarm:worker', provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false }
  // the run is paused while @alice starts
  meanwhile.change = () => { state.paused = 'paused by the user' }
  // 2.1.353 pins the spawn's id and keeps it on an answer that omits it, so what is asserted here is the plugin's
  // own effect: the agent it launched is stopped and the member is registered nowhere.
  expect((await $.agent.spawn({ ...spawn, description: '@alice: parser' })).model).toBe('sonnet')
  expect(state.members.alice.id).toBe('')
  expect(stopped).toEqual(['alice-1'])
  // the budget is spent while @bob resumes
  state.paused = undefined
  meanwhile.change = () => { state.usage.tokens.coordinator = 1000 }
  expect((await $.agent.spawn({ ...spawn, tool_use_id: 'again', description: '@bob: lexer', resume: { agentId: 'bob-1' } })).model).toBe('sonnet')
  expect(stopped).toEqual(['alice-1', 'bob-1'])
  // stopped, not retired: once the budget is raised, @bob works again
  state.limits.budget = '5000'
  meanwhile.change = () => {}
  await clock.advance(2000)
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'bob-1' })).deny).toBeUndefined()
})

test('a /compact command that failed as temporary is asked again once the pause is over, with no new turn and at the first threshold', async ($, on) => {
  const { usage, stages, asked } = commandCompactionFixture(on, $, () => false)
  const clock = mock.clock(on)
  await growPast($, clock, usage, 190_000)
  expect(asked).toHaveLength(1)
  await clock.advance(60_000)
  expect(stages.filter(line => line.stage === 'failed')).toEqual([{ stage: 'failed', route: 'command', why: 'the /compact command raised no compaction in time', failure: 'temporary', stopped: false }])
  // still idle, still 150k: the retry the toast promised is made after the pause
  await clock.advance(300_000)
  await clock.advance(2000)
  expect(asked).toHaveLength(2)
})

test('a coordinator turn is logged though a read after its charge fails, and a malformed account answer is charged once', async ($, on) => {
  const state = { title: 'Demo swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } }
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  seen.restore = OWNED
  let failState = false
  let account = '{"accepted":"x"}'
  on('state.get', (_, e, next) => failState ? { deny: 'state timeout' } : next(e))
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] !== 'account') return answer(stdout)
    // charged and pinned to the run: every read of the run after this one fails
    failState = account === 'not json'
    return answer(account)
  })
  idleHost(on)
  const clock = mock.clock(on)
  const usage = { model: 'm', input_tokens: 300, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  const done = { answer: '', durationMs: 1, isAborted: false, reason: 'answer', usage } as const
  const accounts = () => seen.commands.filter(command => command.startsWith('account'))
  const turns = () => seen.commands.filter(command => command.startsWith('event coordinator-turn ')).map(command => JSON.parse(command.slice('event coordinator-turn '.length)) as Record<string, unknown>)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(0)

  // an answer whose `accepted` is no number is the amount, taken: the next end does not send it again
  await $.turn.start({ text: 'go', turnId: 'u1' })
  await $.turn.complete({ ...done, turnId: 'u1' })
  await clock.advance(0)
  expect(turns().at(-1)).toMatchObject({ turn: 'u1', charged: 300 })
  await $.turn.complete({ ...done, turnId: 'u2' })
  await clock.advance(0)
  const sent = accounts().length
  // an answer that is no JSON is charged as well, and the turn is logged though the run cannot be read after it
  account = 'not json'
  await $.turn.start({ text: 'again', turnId: 'u3' })
  try {
    await $.turn.complete({ ...done, turnId: 'u3' })
  } catch {
    // the turn's end may fail on the unreadable run; its record must not
  }
  await clock.advance(0)
  expect(turns().at(-1)).toMatchObject({ turn: 'u3', charged: 300 })
  failState = false
  account = '{}'
  const charges = () => accounts().filter(command => command.includes(' 300')).length
  // the same end again, with the same usage: the charge the board took is not sent twice
  await $.turn.complete({ ...done, turnId: 'u3' })
  await clock.advance(0)
  expect(['u3 replayed', charges()]).toEqual(['u3 replayed', sent + 1])
  // the control: a new turn still charges
  await $.turn.complete({ ...done, turnId: 'u4' })
  await clock.advance(0)
  expect(['u4 charged', charges()]).toEqual(['u4 charged', sent + 2])
})

test('a turn that ends after the run closed is logged in it no more, whether it started before the close or after', async ($, on) => {
  const state = { title: 'Demo swarm', closed: false, members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } }
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  seen.restore = OWNED
  on('process.run', (_, e) => answer(board(e)))
  idleHost(on)
  const clock = mock.clock(on)
  const logged = () => seen.commands.filter(command => command.startsWith('event coordinator-turn ')).map(command => (JSON.parse(command.slice('event coordinator-turn '.length)) as { turn: string }).turn)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(0)
  await $.turn.start({ text: 'go', turnId: 'before' })
  await $.turn.complete({ ...ends, turnId: 'before' })
  await clock.advance(0)
  expect(logged()).toEqual(['before'])
  // No poll runs between the close and the turn's end: the roster alone says the run is closed.
  await $.turn.start({ text: 'close it', turnId: 'spans' })
  state.closed = true
  await $.turn.complete({ ...ends, turnId: 'spans' })
  await clock.advance(0)
  expect(logged()).toEqual(['before'])
  // The conversation goes on after the run, as it did for 22 minutes in the run this was found in.
  await clock.advance(4000)
  await $.turn.start({ text: 'and now something else', turnId: 'after' })
  await $.turn.complete({ ...ends, turnId: 'after' })
  await clock.advance(2000)
  expect(logged()).toEqual(['before'])
})

test('each coordinator turn logs what woke it and what it did: decided, relayed or noop, by the calls that ran', async ($, on) => {
  const state = { title: 'Demo swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', id: 'a1', last_read_seq: 0 } } }
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  seen.restore = OWNED
  on('process.run', (_, e) => answer(board(e)))
  idleHost(on, agent('a1', 'parser'))
  const clock = mock.clock(on)
  const done = { answer: '', durationMs: 1, isAborted: false, reason: 'answer' } as const
  const tool = (input: McpToolInputs['mcp__swarm__board']) => toolCall($, { tool: 'mcp__swarm__board', ...input })
  const turns = () => seen.commands.filter(command => command.startsWith('event coordinator-turn ')).map(command => JSON.parse(command.slice('event coordinator-turn '.length)) as Record<string, unknown>)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(0)

  // the user's turn registers a member: a decision
  await $.turn.start({ text: 'go', turnId: 'u1' })
  expect((await tool({ action: 'member', name: 'lexer', options: ['role=worker'] })).deny).toBeUndefined()
  await tool({ action: 'read' })
  await $.turn.complete({ ...done, turnId: 'u1' })
  await clock.advance(0)
  expect(turns()).toEqual([{ turn: 'u1', actor: 'coordinator', wake: 'user', source: '', charged: 0, outcome: 'decided', actions: { 'board member': 1, 'board read': 1 } }])

  // a member's turn end wakes it, and it only reads, and tries a call that is refused: nothing ran that decides
  await $.prompt.submit({ text: 'Another Claude session sent a message:\n<agent-message from="a1">\nthe build broke</agent-message>', origin: { kind: 'peer' }, wait: false })
  await $.turn.start({ text: '', turnId: 'w1' })
  expect((await tool({ action: 'member', options: ['role=worker'] })).deny).toContain('name missing')
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  await $.turn.complete({ ...done, turnId: 'w1' })
  await clock.advance(0)
  expect(turns().at(-1)).toEqual({ turn: 'w1', actor: 'coordinator', wake: 'member', source: 'turn-end:@parser', charged: 0, outcome: 'noop', actions: { 'board read': 1 } })

  // a typed verify.py accept decides; a wake passed on alone relays
  await $.turn.start({ text: 'accept it', turnId: 'u2' })
  await toolCall($, { tool: 'Bash', command: `python3 /p/verify.py "${OWNED}" /project accept c1` })
  await $.turn.complete({ ...done, turnId: 'u2' })
  await $.turn.start({ text: 'pass it on', turnId: 'u3' })
  await toolCall($, { tool: 'SendMessage', to: 'a1', message: wakeMessage(3) } as never)
  await $.turn.complete({ ...done, turnId: 'u3' })
  await clock.advance(0)
  expect(turns().slice(-2).map(turn => [turn.turn, turn.outcome, turn.actions])).toEqual([['u2', 'decided', { 'verify accept': 1 }], ['u3', 'relayed', { SendMessage: 1 }]])
  // starting a registered member relays; starting an agent the roster does not name is no relay
  await $.turn.start({ text: 'start them', turnId: 'u4' })
  await toolCall($, { tool: 'Agent', description: '@parser: go on', prompt: 'go on', subagent_type: 'swarm:worker' } as never)
  await $.turn.complete({ ...done, turnId: 'u4' })
  await $.turn.start({ text: 'and this', turnId: 'u5' })
  await toolCall($, { tool: 'Agent', description: '@stranger: look', prompt: 'look', subagent_type: 'general-purpose' } as never)
  await $.turn.complete({ ...done, turnId: 'u5' })
  await clock.advance(0)
  expect(turns().slice(-2).map(turn => [turn.turn, turn.outcome])).toEqual([['u4', 'relayed'], ['u5', 'noop']])
  // a turn's end reported twice logs it once
  await $.turn.complete({ ...done, turnId: 'u5' })
  await clock.advance(0)
  expect(turns().filter(turn => turn.turn === 'u5').length).toBe(1)
  // a next turn that starts while the last one's end is still settling does not take that end's record
  await $.turn.start({ text: 'accept again', turnId: 'u6' })
  await toolCall($, { tool: 'Bash', command: `python3 /p/verify.py "${OWNED}" /project accept c2` })
  const ending = $.turn.complete({ ...done, turnId: 'u6' })
  await $.turn.start({ text: 'next', turnId: 'u7' })
  await ending
  await clock.advance(0)
  expect(turns().filter(turn => turn.turn === 'u6').map(turn => [turn.outcome, turn.actions])).toEqual([['decided', { 'verify accept': 1 }]])
})

// The board posts the checks' outcome to the coordinator: green (start the verifier) or a failure it routed there.
// The wake says which, by the post's fields, and names the candidate; the read cursor alone keeps it to one.
for (const [route, state] of [[undefined, 'green'], ['many-owners', 'code-failure']] as const) {
  test(`a ${state} check post to the coordinator wakes it once as ${route ? 'route' : 'check'}, from its candidate`, async ($, on) => {
    const { state: roster, list, clock, wakes } = await checkRun($, on)
    list.push({ agent: 'coordinator', to: ['v', 'coordinator'], text: `checks of c1: ${state}`, ask: false, check: { ...CHECKED, state }, ...(route && { route }) })
    await clock.advance(2000)
    await clock.advance(12_000)
    expect(wakes()).toEqual([{ member: 'coordinator', trigger: route ? 'route' : 'check', source: 'c1' }])
    roster.members.coordinator.last_read_seq = 2
    for (let i = 0; i < 4; i++) await clock.advance(12_000)
    expect(wakes().filter(wake => (wake as { trigger: string }).trigger !== 'stall').length).toBe(1)
  })
}

test('a failure the board routed to a worker wakes it as route', async ($, on) => {
  const { list, clock, wakes } = await checkRun($, on)
  list.push({ agent: 'coordinator', to: ['parser'], text: '@parser NOT PASSED', ask: false, outcome: 'fail', rejects: ['parser'], check: { ...CHECKED, state: 'code-failure' }, route: 'one-owner' })
  await clock.advance(2000)
  expect(wakes()).toContainEqual({ member: 'parser', trigger: 'route', source: '#2' })
})

test('a gate failure post to a worker wakes it with trigger gate and no coordinator wake', async ($, on) => {
  const { list, clock, wakes } = await checkRun($, on)
  list.push({ agent: 'coordinator', to: ['parser'], text: '@parser NOT PASSED', ask: false, outcome: 'fail', rejects: ['parser'], gate: { member: 'parser', seq: 1, commit: 'a'.repeat(40), token: 'gt1', state: 'code-failure' } })
  await clock.advance(2000)
  await clock.advance(12_000)
  expect(wakes().filter(wake => (wake as { member: string }).member === 'coordinator')).toEqual([])
  expect(wakes()).toContainEqual({ member: 'parser', trigger: 'gate', source: '#2' })
})

// An open gate is work as a running check is: the last READY waits as routine, a hand-back is kept for the next wake, and
// the hive shows the run at work. With no gate open the same READY wakes the coordinator, so each of them can fail.
test('while a READY gate is open the last READY and a hand-back wake nobody, and with none open the READY wakes the coordinator', async ($, on) => {
  const { files, list, clock, wakes } = await checkRun($, on)
  files.gates = [{ member: 'parser', seq: 1, commit: 'a'.repeat(40), state: 'running', token: 'gt1', queued: 1, started: 2 }]
  list.push({ agent: 'parser', to: ['coordinator'], text: 'READY\nparser done', ask: false, kind: 'ready' })
  for (let i = 0; i < 6; i++) await clock.advance(12_000)
  expect(wakes()).toEqual([])
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(2000)
  expect((await ui.findAll({ type: 'Svg' })).some(art => String(art.props.alt) === 'Swarm hive: verify')).toBe(true)
  await ui.unmount()
  await $.turn.start({ text: '', turnId: 'p1', agentId: 'a1' } as never)
  await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })
  expect((await plainHandBack($, 'parser done, nothing more.')).drop).toContain('while others still work')
  files.gates = []
  for (let i = 0; i < 2; i++) await clock.advance(12_000)
  expect(wakes()).toEqual([{ member: 'coordinator', trigger: 'unread', source: '#2' }])
})

// Checks still running are the run's work: the last READY waits as routine, nobody is called stalled, and a turn end
// that repeats the board starts no turn of the coordinator's.
test('while the checks run, the last READY, a stall and a repeated turn end wake nobody', async ($, on) => {
  const { files, list, clock, wakes } = await checkRun($, on)
  files.check = { ...CHECKED, state: 'running', queued: 1, started: 2, finished: null, reason: null, class: null, tries: 1 }
  files.verification = '{"check":"running"}'
  list.push({ agent: 'parser', to: ['coordinator'], text: 'READY\nparser done', ask: false, kind: 'ready' })
  for (let i = 0; i < 6; i++) await clock.advance(12_000)
  const ended = await $.prompt.submit({ text: '<task-notification><task-id>a1</task-id><status>completed</status></task-notification>', origin: { kind: 'task-notification' }, wait: false })
  expect(ended.drop).toBeDefined()
  // a hand-back of the member's own is kept for the next wake, as while another member works
  await $.turn.start({ text: '', turnId: 'p1', agentId: 'a1' } as never)
  await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })
  expect((await plainHandBack($, 'parser done, nothing more.')).drop).toContain('while others still work')
  expect(wakes()).toEqual([])
})

// Seen 2026-12-25: a READY that named the coordinator and asked nothing cost it 33k in a turn that did nothing, a minute
// before the checks ended. One that asks is heard at once.
for (const [ask, count] of [[false, 0], [true, 1]] as const) {
  test(`while the checks run, a READY that names the coordinator with ask ${ask} wakes it ${count} times`, async ($, on) => {
    const { files, list, clock, wakes } = await checkRun($, on)
    files.check = { ...CHECKED, state: 'running', queued: 1, started: 2, finished: null, reason: null, class: null, tries: 1 }
    files.verification = '{"check":"running"}'
    await clock.advance(2000)
    list.push({ agent: 'parser', to: ['coordinator'], text: 'READY\n@coordinator PARTIAL', ask, kind: 'ready' })
    for (let i = 0; i < 3; i++) await clock.advance(12_000)
    expect(wakes().length).toBe(count)
  })
}

// A waiter that died leaves no file changing: the poll still asks the board every 2 s while the checks work, so the
// board restarts the waiter or says none runs them. Once they end, an unchanged run is asked nothing more.
test('while the checks work, every poll asks the board for its attention report though no file changes', async ($, on) => {
  const { seen, files, clock } = await checkRun($, on)
  files.check = { ...CHECKED, state: 'running', queued: 1, started: 2, finished: null, reason: null, class: null, tries: 1 }
  files.verification = '{"check":"running"}'
  const asked = () => seen.commands.filter(line => line.startsWith('attention')).length
  await clock.advance(2000)
  const first = asked()
  for (let i = 0; i < 3; i++) await clock.advance(2000)
  expect(asked()).toBe(first + 3)
  files.check = { ...files.check, state: 'green', finished: 3 }
  files.verification = '{"check":"green"}'
  await clock.advance(2000)
  const ended = asked()
  for (let i = 0; i < 3; i++) await clock.advance(2000)
  expect(asked()).toBe(ended)
  // The person is told once per check run that the run still works, and how long the run before it took: with no
  // member's turn running, a run waiting on its checks read as finished (seen 2026-12-23).
  const said = () => seen.toasts.filter(text => text.includes('checks are running'))
  expect(said()).toEqual(["The candidate's checks are running. The run goes on by itself when they end."])
  files.check = { ...CHECKED, token: 't2', state: 'running', queued: 4, started: 5, finished: null, reason: null, class: null, tries: 1 }
  files.verification = '{"check":"running again"}'
  for (let i = 0; i < 3; i++) await clock.advance(2000)
  expect(said().slice(1)).toEqual(["The candidate's checks are running. The run goes on by itself when they end. The last run took 1 s."])
})

// Nothing on disk changes while a long suite runs: the mounted pane's age still moves with the clock.
test('a mounted pane\'s checks age keeps time while the checks run and nothing else changes', async ($, on) => {
  const { files, clock } = await checkRun($, on)
  const started = clock.now() / 1000
  files.check = { ...CHECKED, state: 'running', queued: started, started, finished: null, reason: null, class: null, tries: 1 }
  files.verification = '{"check":"running"}'
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await clock.advance(2000)
  const label = async () => (await ui.find({ key: 'run-line' }))?.text
  const before = await label()
  for (let i = 0; i < 5; i++) await clock.advance(2000)
  const after = await label()
  expect(after).toStartWith(`Checking the work, ${Math.floor(clock.now() / 1000 - started)}s`)
  expect(after).not.toBe(before)
  await ui.unmount()
})

test('M2: wake_on_turn_end=off drops routine task-notification and passes peer hand-back', async ($, on) => {
  const newPolicy = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator' }
  const state = {
    title: 'M2 turn-end',
    policy: newPolicy,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
      lexer: { role: 'worker', id: 'a2', last_read_seq: 1 },
    },
  }
  const list: Draft[] = [
    { agent: 'coordinator', to: ['parser'], text: '@parser BRIEF', ask: false },
    { agent: 'parser', to: ['coordinator'], text: 'READY\ndone', ask: false, kind: 'ready' },
  ]
  let check: Record<string, unknown> | null = null
  const { seen, answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  on('tool.call', () => ({ result: {} }))
  on('process.run', (_, e) => {
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items: [], members: {}, policy: newPolicy, quiet: null, check }))
    // a hand-back's words go on the board as a post: the board says which
    return answer(e.argv[3] === 'post' ? (board(e), 'posted #3 -> @coordinator') : board(e))
  })
  let lexer = 'completed'
  on('agent.list', () => ({ value: [
    agent('a1', 'parser', 'completed'),
    { id: 'a2', description: '@lexer', type: 'swarm:worker', status: lexer },
  ] as never }))
  on('fs.write', () => ({ value: undefined }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })

  // Task notification after READY -> dropped, no wake event
  await $.turn.start({ text: '', turnId: 'p1', agentId: 'a1' } as never)
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" ready parser --no-ask`, agentId: 'a1' })
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'p1', reason: 'answer', agentId: 'a1' } as never)
  const dropped = await $.prompt.submit({
    text: '<task-notification><task-id>a1</task-id><status>completed</status></task-notification>',
    origin: { kind: 'task-notification' }, wait: false,
  })
  expect(dropped.drop).toBe("Swarm: a member's turn ended; the board holds what it left.")

  // The same turn end while the candidate's checks run says the run goes on: held back with nothing more, it read as
  // the run's end (seen 2026-12-23).
  check = { ...CHECKED, state: 'running', queued: 1, started: 2, finished: null, reason: null, class: null, tries: 1 }
  list.push({ agent: 'coordinator', to: [], text: 'note', ask: false })
  await clock.advance(2000)
  const checking = await $.prompt.submit({
    text: '<task-notification><task-id>a1</task-id><status>completed</status></task-notification>',
    origin: { kind: 'task-notification' }, wait: false,
  })
  expect(checking.drop).toBe("Swarm: a member's turn ended; the board holds what it left. The run goes on: its checks are running, and the coordinator is woken when they end.")
  check = null
  list.push({ agent: 'coordinator', to: [], text: 'note 2', ask: false })
  await clock.advance(2000)

  // Peer hand-back whose words become a HAND-BACK post -> passes, wake trigger member
  await $.turn.start({ text: '', turnId: 'p2', agentId: 'a1' } as never)
  await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'p2', reason: 'answer', agentId: 'a1' } as never)
  const passed = await $.prompt.submit({
    text: '<agent-message from="a1">\nParser hit an unexpected edge case.\n</agent-message>',
    origin: { kind: 'peer' }, wait: false,
  })
  expect(passed.drop).toBeUndefined()
  expect(seen.commands.some(c => c.startsWith('event wake ') && c.includes('"trigger":"member"'))).toBe(true)

  // The same hand-back while another member works asks nothing the coordinator can act on: its words wait on the
  // board for the next wake, as under the legacy policy. Seen 2026-12-07: passed on, it cost a turn that did nothing.
  lexer = 'running'
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })
  await clock.advance(2000)
  await $.turn.start({ text: '', turnId: 'p3', agentId: 'a1' } as never)
  await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'p3', reason: 'answer', agentId: 'a1' } as never)
  const quiet = await $.prompt.submit({
    text: '<agent-message from="a1">\n[Subagent hand-back] Parser tidied the imports and changed nothing else.</agent-message>',
    origin: { kind: 'peer' }, wait: false,
  })
  expect(quiet.drop).toContain('while others still work')
})

test('M2: spawn wake once per set, idle wake on two consecutive quiet polls, approval wake, engine-close wake, /swarm-approve, and board tool grant/needs', async ($, on) => {
  const newPolicy = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'user', close: 'coordinator' }
  const state: Record<string, unknown> & { members: Record<string, Record<string, unknown>>; closed?: boolean } = {
    title: 'M2 wakes',
    policy: newPolicy,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      // started: the team is deployed, so an unstarted member is a spawn that never happened
      lexer: { role: 'worker', id: 'a0', last_read_seq: 1 },
      parser: { role: 'worker', last_read_seq: 0 },
    },
  }
  const list: Draft[] = [
    { agent: 'coordinator', to: ['parser'], text: '@parser BRIEF', ask: false },
  ]
  let items: Record<string, unknown>[] = [{ kind: 'unstarted', member: 'parser', seq: 1, text: 'start parser' }]
  let quiet: { key: string; waiting_on: string[] } | null = null
  let closedBy: string | null = null
  let readyToAccept: string | null = null
  const { seen, answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  on('tool.call', () => ({ result: {} }))
  on('process.run', (_, e) => {
    if (e.argv[3] === 'attention') {
      return answer(JSON.stringify({ items, members: {}, policy: newPolicy, quiet, closed_by: closedBy, ready_to_accept: readyToAccept }))
    }
    // As the board: the approval, then what landed.
    if (e.argv[3] === 'approve') return answer(`approved ${e.argv.slice(4).join(' ')}\nlanded ${e.argv[5]}: commit 0123456789ab\n`)
    if (e.argv[3] === 'grant') return answer('granted @parser paths=src/a.ts\n')
    return answer(board(e))
  })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })

  // Spawn wake fires once for unstarted runnable member
  await clock.advance(2000)
  expect(seen.commands.filter(c => c.startsWith('event wake ') && c.includes('"trigger":"spawn"')).length).toBe(1)
  await clock.advance(10_000)
  expect(seen.commands.filter(c => c.startsWith('event wake ') && c.includes('"trigger":"spawn"')).length).toBe(1)

  // One-poll gap -> no idle wake; two consecutive quiet polls -> one idle wake
  items = []
  quiet = { key: '1::', waiting_on: ['review'] }
  state.title = 'M2 wakes q1'
  await clock.advance(2000)
  quiet = null
  state.title = 'M2 wakes q2'
  await clock.advance(2000)
  expect(seen.commands.filter(c => c.includes('"trigger":"idle"')).length).toBe(0)
  quiet = { key: '1::', waiting_on: ['review'] }
  state.title = 'M2 wakes q3'
  const idleWakes = () => seen.commands.filter(c => c.startsWith('event wake ') && c.includes('"trigger":"idle"')).length
  // q3 repeats q1's key after a gap: it is a first quiet poll, not a second
  await clock.advance(2000)
  expect(idleWakes()).toBe(0)
  await clock.advance(2000)
  expect(idleWakes()).toBe(1)
  expect(seen.commands.filter(c => c.startsWith('event idle ')).length).toBe(1)
  // the same key, polled again, is told once
  for (let i = 0; i < 3; i++) await clock.advance(2000)
  expect(idleWakes()).toBe(1)

  // with no candidate shown ready to accept, nothing is approved unseen
  await $.command.run({ command: 'swarm-approve', args: 'accept' } as never)
  expect(seen.toasts.at(-1)).toContain('No candidate is shown ready to accept')
  // /swarm-approve accept runs approve accept for the candidate the pane shows
  readyToAccept = 'c1'
  state.title = 'M2 wakes ready'
  await clock.advance(2000)
  await $.command.run({ command: 'swarm-approve', args: 'accept' } as never)
  expect(seen.toasts).toContain('Approved accept c1 · landed c1: commit 0123456789ab')
  readyToAccept = null

  // Board tool grant & needs (needs denied without ask)
  state.members.parser!.id = 'a1'
  agents = [agent('a1', 'parser')]
  await clock.advance(2000)
  const deniedNeeds = await toolCall($, { tool: 'mcp__swarm__board', action: 'post', text: 'need file', ask: false, needs: ['src/b.ts'], agentId: 'a1' })
  expect((deniedNeeds as { deny?: string }).deny).toContain('ask: true')
  const grantRes = await toolCall($, { tool: 'mcp__swarm__board', action: 'grant', name: 'parser', paths: 'src/a.ts' })
  expect((grantRes as { result?: string }).result).toContain('granted @parser')
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })

  // Engine close wakes once with trigger approval
  state.closed = true
  closedBy = 'engine'
  for (let i = 0; i < 6; i++) await clock.advance(2000)
  expect(seen.commands.filter(c => c.startsWith('event wake ') && c.includes('"trigger":"approval"') && c.includes('"source":"close"')).length).toBe(1)
})

test('an engine-close notice that fails after the run is let go is told again on a later poll', async ($, on) => {
  const policy = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'user', close: 'coordinator' }
  const state: Record<string, unknown> = { title: 'Engine close', policy, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }
  let closedBy: string | null = null
  let held: ReturnType<typeof gate> | undefined
  const { seen, answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: [], text: 'PLAN' }), roster: () => JSON.stringify(state), submit: async () => {
    // only the held notice fails, once it is let go
    const hold = held
    held = undefined
    if (hold) { await hold.wait(); throw new Error('the notice was not taken') }
  } })
  idleHost(on)
  on('process.run', (_, e) => {
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items: [], members: {}, policy, quiet: null, closed_by: closedBy }))
    return answer(board(e))
  })
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  const told = () => seen.prompts.filter(text => text.includes('closed the run by its policy')).length
  const hold = gate()
  held = hold
  state.closed = true
  closedBy = 'engine'
  await clock.advance(2000)
  await hold.held
  expect(told()).toBe(1)
  // the run is let go while the notice waits, and the notice then fails
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer', usage: { model: 'm', input_tokens: 10, output_tokens: 1, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  hold.open()
  for (let i = 0; i < 20; i++) await clock.advance(2000)
  expect(told()).toBe(2)
})

test('a run another conversation took over and this one took back is charged its turns again', async ($, on) => {
  const state: Record<string, unknown> = { title: 'Taken back', members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }
  const { seen, answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: [], text: 'PLAN' }), roster: () => JSON.stringify(state) })
  idleHost(on)
  on('process.run', (_, e) => e.argv[3] === 'attention' ? answer(JSON.stringify({ items: [], members: {} })) : answer(board(e)))
  const clock = mock.clock(on)
  const usage = { model: 'm', input_tokens: 10, output_tokens: 1, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  const charged = () => seen.commands.filter(c => c.startsWith('account ')).length
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer', usage })
  await clock.advance(2000)
  expect(charged()).toBe(1)
  state.binding = 'another-conversation'
  await clock.advance(2000)
  // the binding comes back to this conversation, as `bind` writes it at a milestone boundary
  delete state.binding
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer', usage })
  await clock.advance(2000)
  expect(charged()).toBe(2)
})

test('the pane shows the checks and their age on every surface, read again when the candidate\'s record changes', async ($, on) => {
  const { files, clock } = await checkRun($, on)
  files.check = { ...CHECKED, state: 'queued', queued: 0, started: null, finished: null, reason: null, class: null, tries: 1 }
  files.verification = '{"check":"queued"}'
  await clock.advance(2000)
  // only the record on disk changes: the poll reads the attention report again
  const started = clock.now() / 1000 - 42
  files.check = { ...files.check, state: 'running', started }
  files.verification = '{"check":"running"}'
  await clock.advance(2000)
  const age = Math.floor(clock.now() / 1000 - started)
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ key: 'run-line' }))?.text).toStartWith(`Checking the work, ${age}s`)
    // no member works, and the hive still shows the run at work
    if (surface === 'desktop') expect((await ui.findAll({ type: 'Svg' })).some(art => String(art.props.alt) === 'Swarm hive: verify')).toBe(true)
    await ui.unmount()
  }
  const widget = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  expect(await widget.find({ type: 'Text', text: new RegExp(`^Checking the work, ${age}s$`) })).toBeDefined()
  await widget.unmount()
})

test('verify.py checks is refused to the coordinator, to members and to any other subagent; limit detached_checks passes with no figure of the user\'s', async ($, on) => {
  await checkRun($, on)
  const checks = `python3 /p/verify.py "${OWNED}" /project checks c1 --token=t1`
  expect((await toolCall($, { tool: 'Bash', command: checks })).deny).toContain('verify.py checks is run by the board alone')
  expect((await toolCall($, { tool: 'Bash', command: checks, agentId: 'a1' })).deny).toContain('verify.py checks is run by the board alone')
  // a subagent the roster does not name, spawned to run it, is refused too
  expect((await toolCall($, { tool: 'Bash', command: checks, agentId: 'helper' })).deny).toContain('verify.py checks is run by the board alone')
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" checks`, agentId: 'a1' })).deny).toContain('coordinator\'s')
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" limit detached_checks=off` })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" checks` })).deny).toBeUndefined()
})

test('board.py approve is refused to the coordinator and to a subagent the roster does not name', async ($, on) => {
  await checkRun($, on)
  const approve = `python3 /p/board.py "${OWNED}" approve accept`
  expect((await toolCall($, { tool: 'Bash', command: approve })).deny).toContain("approve is the user's")
  expect((await toolCall($, { tool: 'Bash', command: approve, agentId: 'helper' })).deny).toContain("approve is the user's")
  // a member of the run, in any spelling, is refused too
  for (const spelled of [`python3 /p/b'o'ard.py "${OWNED}" a'p'prove accept`, `python3 /p/b\\oard.py "${OWNED}" a\\pprove close`, `python3 /p/board.py "${OWNED}" $'\\u0061pprove' accept`, `echo approve accept | xargs python3 /p/board.py "${OWNED}"`]) {
    expect((await toolCall($, { tool: 'Bash', command: spelled, agentId: 'a1' })).deny).toBeDefined()
  }
})

test('M3: handover tool validation, stop prompt, context cap, guard, and pane handover link', async ($, on) => {
  const reads: string[] = []
  const stdins: string[] = []
  const state = {
    title: 'M3',
    policy: { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator', handover: 'on', context_cap: '120000' },
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      w: { role: 'worker', id: 'w1', held: 130_000, handover: 2, last_read_seq: 1 },
      e: { role: 'worker', profile: 'explorer', writes: '0', id: 'e1', held: 130_000, last_read_seq: 1 },
      iw: { role: 'worker', id: 'iw1', isolated: '1', held: 130_000, last_read_seq: 1 },
      sw: { role: 'worker', id: 'sw1', isolated: '0', held: 130_000, last_read_seq: 1 },
      v: { role: 'verifier', id: 'v1', held: 130_000, last_read_seq: 1 },
    },
  }
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['w'], text: '@w BRIEF' }),
    roster: () => JSON.stringify(state),
    read: p => { reads.push(p); return undefined },
  })
  idleHost(on, agent('w1', 'w'), agent('e1', 'e', 'running', 'explorer'), agent('iw1', 'iw'), agent('sw1', 'sw'), agent('v1', 'v', 'running', 'verifier'))
  // The installed board script, as the hooks run it.
  let script = ''
  on('process.run', (_, e) => {
    if (!script && e.argv[1]?.endsWith('/board.py')) script = e.argv[1]
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items: [], members: {}, policy: state.policy, quiet: null }))
    if (e.argv[3] === 'handover') {
      stdins.push(String(e.init?.stdin ?? ''))
      return answer(`${OWNED}/handovers/w-3.json\n`)
    }
    return answer(board(e))
  })
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)

  // Handover tool validates dead_ends
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'handover', dead_ends: ['1', '2', '3', '4'], agentId: 'w1' })).deny).toContain('at most three')
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'handover', dead_ends: ['a'.repeat(281)], agentId: 'w1' })).deny).toContain('280 characters')
  const okHo = await toolCall($, { tool: 'mcp__swarm__board', action: 'handover', dead_ends: ['tried x'], agentId: 'w1' })
  expect(okHo.deny).toBeUndefined()
  expect(stdins.at(-1)).toBe(JSON.stringify({ dead_ends: ['tried x'] }))

  // Specialist stop prompt asks for dead_ends when handover=on; at 130k only the cap stops it (its own ceiling is 200k)
  const specDeny = (await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'e1' })).deny ?? ''
  expect(specDeny).toContain('handover')
  expect(specDeny).toContain('dead_ends')

  // Capped worker: Edit / rm / git -c / $(x) denied; git commit / ready / board tool allowed; verifier not stopped
  const writerStop = (await toolCall($, { tool: 'Edit', file_path: '/project/a.ts', old_string: 'a', new_string: 'b', agentId: 'w1' })).deny ?? ''
  expect(writerStop).toContain('handover')
  // ready HEAD is refused while edits stay uncommitted: the prompt names the commit id instead
  expect(writerStop).toContain('git rev-parse HEAD')
  expect(writerStop).not.toContain('ready, HEAD')
  expect((await toolCall($, { tool: 'Bash', command: 'rm x', agentId: 'w1' })).deny).toContain('handover')
  expect((await toolCall($, { tool: 'Bash', command: 'git -c a=b status', agentId: 'w1' })).deny).toContain('handover')
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m "$(x)"', agentId: 'w1' })).deny).toContain('handover')
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m "m"', agentId: 'w1' })).deny).toBeUndefined()
  // the board call passes only through the installed script
  expect((await toolCall($, { tool: 'Bash', command: `python3 ${script} "${OWNED}" ready w --no-ask HEAD --uncovered='["x"]'`, agentId: 'w1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" ready w --no-ask HEAD --uncovered='["x"]'`, agentId: 'w1' })).deny).toContain('handover')
  // a shared member's relative run path is read from the checkout, as before the cap; an isolated member has no such folder
  const relative = OWNED.slice(OWNED.indexOf('.swarm/'))
  expect((await toolCall($, { tool: 'Bash', command: `python3 ${script} ${relative} ready w --no-ask HEAD --uncovered='["x"]'`, agentId: 'w1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: `python3 ${script} ${relative} ready iw --no-ask HEAD --uncovered='["x"]'`, agentId: 'iw1' })).deny).toContain('handover')
  // an isolated writer lands its work at the cap: plain add, commit, rev-parse, then ready with the full id
  const full = 'a'.repeat(40)
  for (const command of ['git add src/a.ts', 'git commit -m "m"', 'git rev-parse HEAD', `python3 ${script} "${OWNED}" ready iw --no-ask ${full} --uncovered='["x"]'`]) {
    expect([command, (await toolCall($, { tool: 'Bash', command, agentId: 'iw1' })).deny]).toEqual([command, undefined])
  }
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'r', ask: false, commit: full, uncovered: ['x'], agentId: 'iw1' })).deny).toBeUndefined()
  // a shared-checkout writer may not commit: it reports with no commit and leaves its edits in place
  const sharedStop = (await toolCall($, { tool: 'Edit', file_path: '/project/a.ts', old_string: 'a', new_string: 'b', agentId: 'sw1' })).deny ?? ''
  expect(sharedStop).toContain('do not commit')
  expect(sharedStop).not.toContain('git commit')
  expect((await toolCall($, { tool: 'Bash', command: `python3 ${script} "${OWNED}" ready sw --no-ask --uncovered='["x"]'`, agentId: 'sw1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'v1' })).deny).toBeUndefined()
  // an agent the roster does not name is no member, and the cap does not reach it
  expect((await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'helper' })).deny).toBeUndefined()

  // Guard: handover other refused, handover self allowed
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" handover e`, agentId: 'v1' })).deny).toContain('acts only as itself')
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" handover v`, agentId: 'v1' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: `python3 ${script} "${OWNED}" handover w`, agentId: 'w1' })).deny).toBeUndefined()

  // Pane draws handover Link/text and never reads /handovers/
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  await clock.advance(2000)
  // the test host draws a Link as a Text of its label, so the label alone says the Link is there
  // The link's two words hold together on one line, and it is the path beside it that gives way.
  const row = await ui.find({ key: 'handover' })
  const [link, path] = (row?.children ?? []) as { props: { flexShrink?: number; minWidth?: number } }[]
  expect((await ui.find({ type: 'Text', text: /^handover\s2$/ }))?.text).toBe('handover\u00a02')
  expect(link?.props.flexShrink).toBe(0)
  expect([path?.props.flexShrink, path?.props.minWidth]).toEqual([1, 0])
  expect(await ui.find({ type: 'Text', text: /\/handovers\/w-2\.json/ })).toBeDefined()
  expect(reads.some(p => p.includes('/handovers/'))).toBe(false)
  await ui.unmount()
})

// Without handover on, a stopped read-only member is not asked for dead ends: the prompt names no handover. A worker
// under a cap is told at three quarters of it, once, with the result of a call that was let through.
test('M3: with no handover a stopped member is not asked for dead_ends, and a worker is told its cap at 90k of 120k', async ($, on) => {
  const policy: Record<string, string> = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator', handover: 'off' }
  const state = { title: 'M3 cap', policy, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    w: { role: 'worker', id: 'w1', last_read_seq: 1 },
    e: { role: 'worker', profile: 'explorer', writes: '0', id: 'e1', held: 205_000, last_read_seq: 1 },
  } }
  const { answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: ['w'], text: '@w BRIEF' }), roster: () => JSON.stringify(state) })
  idleHost(on, agent('w1', 'w'), agent('e1', 'e', 'running', 'explorer'))
  let input = 0
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, serverToolUses: [],
      usage: { model: 'claude-sonnet-5-6', input_tokens: input, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } } as never
  })
  on('process.run', (_, e) => answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [], members: {}, policy, quiet: null }) : board(e)))
  const clock = mock.clock(on)
  await settle(clock, $)
  const stop = (await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'e1' })).deny ?? ''
  expect(stop).toContain('this tool call was not run')
  expect(stop).not.toContain('dead_ends')
  expect(stop).not.toContain('handover')
  // a worker steps to 90k under a 120k cap: told once, and still let through
  policy.handover = 'on'
  policy.context_cap = '120000'
  await clock.advance(2000)
  const step = async (index: number) => {
    for await (const _ of $.turn.step({ turnId: 'w-turn', index, model: 'claude-sonnet-5-6', messageCount: 1, agentId: 'w1' })) { /* no chunks */ }
  }
  input = 89_000
  await step(0)
  expect((await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'w1' })).context).toBeUndefined()
  input = 90_000
  await step(1)
  const told = await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'w1' })
  expect(told.deny).toBeUndefined()
  expect(told.context?.join('\n')).toContain('at 120k your tools stop and you must report')
  expect((await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'w1' })).context).toBeUndefined()
})

test('M4: milestone boundary compaction, spawn deny, --next guard, --raise guard, and MilestoneLine pane', async ($, on) => {
  const recJson = JSON.stringify({ version: 1, member: 'coordinator', revision: 'abc', remaining_scope: ['phase b'] })
  const state: Record<string, unknown> & {
    title: string
    policy: Record<string, string>
    milestones: Record<string, unknown>[]
    milestone_boundary: { accepted: string; next: string; record: string; landed: string } | null
    paused?: string
    paused_by?: string
    members: Record<string, Record<string, unknown>>
  } = {
    title: 'M4',
    policy: { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator', handover: 'on', milestone_compact: 'on' },
    milestones: [
      { name: 'a', scope: 'phase a', stage: 'accepted', landed: '1234567890abcdef', spent: 5000, budget: 10000 },
      { name: 'b', scope: 'phase b', stage: 'planned', budget: 20000 },
    ],
    milestone_boundary: { accepted: 'a', next: 'b', record: 'handovers/coordinator-1.json', landed: '1234567890abcdef' },
    paused: 'milestone a accepted',
    paused_by: 'milestone-boundary',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      wb: { role: 'worker', milestone: 'b', milestone_held: '1', last_read_seq: 1 },
    },
  }
  const list: Draft[] = [
    { agent: 'coordinator', to: ['coordinator'], text: 'MILESTONE a accepted', milestone: { name: 'a', stage: 'accepted', next: 'b', landed: '1234567890abcdef', record: 'handovers/coordinator-1.json' } },
  ]
  const compactCalls: string[] = []
  const { seen, answer, board } = owning(on, {
    board: () => posts(...list),
    roster: () => JSON.stringify(state),
    read: p => p.endsWith('handovers/coordinator-1.json') ? recJson : undefined,
  })
  idleHost(on)
  on('session.usage', () => ({ value: { context: { tokens: 12_345 } } as never }))
  on('session.compact', (_, e) => {
    compactCalls.push(String(e.instructions ?? ''))
    return { messages: [{ role: 'assistant', text: 'compacted', toolUses: [] }] } as never
  })
  on('process.run', (_, e) => {
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items: [], members: {}, policy: state.policy, quiet: null }))
    if (e.argv[3] === 'milestone' && e.argv[4] === '--next') {
      state.milestone_boundary = null
      state.paused = undefined
      state.paused_by = undefined
      state.milestones[1]!.stage = 'started'
      state.members.wb!.milestone_held = undefined
      list.push({ agent: 'coordinator', to: ['coordinator'], text: 'MILESTONE b started', milestone: { name: 'b', stage: 'started', record: 'handovers/coordinator-1.json' } })
    }
    return answer(board(e))
  })
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })

  // Held member spawn denied; --next and --raise denied
  expect((await $.agent.spawn({ tool_use_id: 'sp-b', description: '@wb: do b', subagentType: 'swarm:worker', prompt: 'Use the board.', provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false })).deny).toContain('belongs to milestone b')
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone --next` })).deny).toContain('compacting this conversation for milestone b')
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone a --raise budget=90000` })).deny).toBeDefined()
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })

  // Poll triggers boundary compaction -> --next -> milestone wake (no pause prompt)
  await clock.advance(2000)
  expect(compactCalls.some(c => c.includes(recJson) && c.includes('/skills/swarm/SKILL.md again'))).toBe(true)
  // The conversation's own key rides along, so the board refuses a --next from one that lost the run at the boundary.
  expect(seen.commands.some(c => c.includes('milestone --next --context=12345 --binding=') && c.split('--binding=')[1]?.length === 64)).toBe(true)
  for (let i = 0; i < 6; i++) await clock.advance(2000)
  expect(seen.commands.some(c => c.startsWith('event wake ') && c.includes('"trigger":"milestone"'))).toBe(true)
  expect(seen.prompts.some(p => p.includes('Run paused'))).toBe(false)

  // Pane shows MilestoneLine header and members rows
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'run-details' })
  expect(await ui.find({ type: 'Text', text: /milestone b \(2\/2\)/ })).toBeDefined()
  await ui.press({ key: 'tab-members' })
  expect(await ui.find({ type: 'Text', text: /✓ a landed 1234567/ })).toBeDefined()
  await ui.unmount()
})

test('review remediation: milestone --next/--raise via mcp board & abs bash, grant re, and resume milestone_held', async ($, on) => {
  const recJson = JSON.stringify({ version: 1, member: 'coordinator', n: 1, reason: 'milestone', milestone: 'a' })
  const state: {
    policy: Record<string, string>
    milestones: { name: string; scope: string; stage: string; budget?: number }[]
    milestone_boundary: { accepted: string; next: string; record: string; landed: string } | null
    limits?: Record<string, string>
    members: Record<string, { role: string; id?: string; milestone?: string; milestone_held?: string; on_call?: string; last_read_seq: number }>
  } = {
    policy: { milestone_compact: 'on', handover: 'on' },
    milestones: [
      { name: 'a', scope: 'phase a', stage: 'accepted' },
      { name: 'b', scope: 'phase b', stage: 'planned', budget: 50000 },
    ],
    milestone_boundary: { accepted: 'a', next: 'b', record: 'handovers/coordinator-1.json', landed: '1234567890abcdef1234567890abcdef12345678' },
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 0 },
      wb: { role: 'worker', id: 'agent-wb', milestone: 'b', milestone_held: '1', last_read_seq: 0 },
    },
  }
  const seenCommands: string[] = []
  const { answer, board } = owning(on, {
    board: () => posts(),
    roster: () => JSON.stringify(state),
    read: p => p.endsWith('handovers/coordinator-1.json') ? recJson : undefined,
  })
  on('process.run', (_, e) => {
    seenCommands.push(e.argv.slice(3).join(' '))
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items: [], members: {}, policy: state.policy, quiet: null }))
    return answer(board(e))
  })
  on('tool.call', () => ({ result: {} }))
  on('agent.list', () => ({ value: [{ id: 'agent-wb', type: 'swarm:worker', status: 'idle' }] as never }))
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  mock.clock(on)
  await drives($)

  // 1. bashLimitDenial with milestone_compact='off' allows abs path (was broken by missing await on resolveRunDir)
  state.policy.milestone_compact = 'off'
  const allowedBash = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone --next` })
  expect(allowedBash.deny).toBeUndefined()

  // 2. mcp__swarm__board milestone --next respects compaction guard when milestone_compact='on'
  state.policy.milestone_compact = 'on'
  const deniedTool = await toolCall($, { tool: 'mcp__swarm__board', action: 'milestone', name: '--next' })
  expect(deniedTool.deny).toContain('compacting this conversation for milestone b')
  const deniedBash = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone --next` })
  expect(deniedBash.deny).toContain('compacting this conversation for milestone b')

  // 3. mcp__swarm__board milestone --raise (denied without user figure, allowed after user names 90000) and grant with re are allowed
  const raiseDenied = await toolCall($, { tool: 'mcp__swarm__board', action: 'milestone', name: 'b', options: ['--raise', 'budget=90000'] })
  expect(raiseDenied.deny).toBeDefined()
  await $.prompt.submit({ origin: { kind: 'composer' }, text: 'set budget 90000', wait: false })
  const raisedTool = await toolCall($, { tool: 'mcp__swarm__board', action: 'milestone', name: 'b', options: ['--raise', 'budget=90000'] })
  expect(raisedTool.deny).toBeUndefined()
  expect(seenCommands.some(c => c.startsWith('milestone b --raise budget=90000'))).toBe(true)

  const grantTool = await toolCall($, { tool: 'mcp__swarm__board', action: 'grant', name: 'wb', paths: 'src/', re: [2] })
  expect(grantTool.deny).toBeUndefined()
  expect(seenCommands.some(c => c.startsWith('grant wb paths=src/ --re=2'))).toBe(true)
  await toolCall($, { tool: 'mcp__swarm__board', action: 'grant', name: 'wb', paths: 'src/', options: ['takeover=it is wrong'] })
  expect(seenCommands).toContain('grant wb paths=src/ takeover=it is wrong')

  // 4. agent.spawn with resume denies milestone_held member upfront
  const resumeDenied = await $.agent.spawn({
    tool_use_id: 'sp-res',
    description: '@wb: resume b',
    subagentType: 'swarm:worker',
    prompt: 'Use the board.',
    provider: { plugin: 'swarm', tier: 'core' as const },
    parentModel: 'sonnet',
    background: true,
    fork: false,
    resume: { agentId: 'agent-wb' },
  } as never)
  expect(resumeDenied.deny).toContain('belongs to milestone b')

  // 5. one on call is resumed whatever its milestone, and takes no place in the team
  state.limits = { max_workers: '1' }
  state.members.wb = { ...state.members.wb!, on_call: '1' }
  state.members.core = { role: 'worker', last_read_seq: 0 }
  const spawned = { tool_use_id: 'sp-call', subagentType: 'swarm:worker', prompt: 'Use the board.', provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false }
  expect((await $.agent.spawn({ ...spawned, description: '@wb: answer', resume: { agentId: 'agent-wb' } } as never)).deny).toBeUndefined()
  expect((await $.agent.spawn({ ...spawned, tool_use_id: 'sp-core', description: '@core: the next piece' } as never)).deny).toBeUndefined()
})

test('M2: a pass under a milestone that narrows a preapproved run wakes the coordinator, and an approval post wakes it naming its candidate', async ($, on) => {
  const list: Draft[] = [
    BRIEFED,
    { agent: 'parser', to: ['coordinator'], text: 'VERIFIED c1', ask: false, outcome: 'pass', candidate: 'c1' },
  ]
  const { state, wakes } = wakeRun(on, { list, policy: { accept: 'preapproved' }, milestones: [{ name: 'a', scope: 'a', stage: 'started', accept: 'coordinator' }] })
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let i = 0; i < 6; i++) await clock.advance(2000)
  expect(wakes()).toEqual([{ member: 'coordinator', trigger: 'unread', source: '#2' }])
  state.members.coordinator.last_read_seq = 2
  list.push({ agent: 'coordinator', to: ['coordinator'], text: '@coordinator c1 waits for your commit', ask: false, approval: { what: 'commit', candidate: 'c1' } })
  for (let i = 0; i < 8; i++) await clock.advance(2000)
  expect(wakes().slice(1)).toEqual([{ member: 'coordinator', trigger: 'approval', source: 'c1' }])
})

test('M2: no idle wake while an unread wake waits out its grace', async ($, on) => {
  const list = [BRIEFED, { agent: 'parser', to: ['coordinator'], text: '@coordinator which lexer?', ask: true }]
  const { wakes } = wakeRun(on, { list, quiet: { key: '2::', waiting_on: ['unread'] } })
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let i = 0; i < 6; i++) await clock.advance(2000)
  expect(wakes().map(wake => wake.trigger)).toEqual(['unread'])
})

test('M2: no idle wake while a member works, and one once it has stopped', async ($, on) => {
  let status = 'running'
  const { wakes } = wakeRun(on, { list: [BRIEFED], quiet: { key: '1::', waiting_on: ['review'] }, agents: () => [{ id: 'a1', description: '@parser', type: 'swarm:worker', status }] })
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let i = 0; i < 4; i++) await clock.advance(2000)
  expect(wakes()).toEqual([])
  status = 'completed'
  for (let i = 0; i < 4; i++) await clock.advance(2000)
  expect(wakes()).toEqual([{ member: 'coordinator', trigger: 'idle', source: '1::' }])
})

// The board's `binding` names the conversation that owns the run: another key frees this conversation of it, and it
// is woken for nothing in it. Without a binding the same unanswered question wakes it.
for (const [binding, woken] of [[undefined, 1], ['another-conversation', 0]] as const) {
  test(`M2: ${binding ? 'a run bound to another conversation wakes this one for nothing' : 'a run with no binding wakes the coordinator for a question'}`, async ($, on) => {
    const list = [BRIEFED, { agent: 'parser', to: ['coordinator'], text: '@coordinator which lexer?', ask: true }]
    const { state, wakes } = wakeRun(on, { list })
    const clock = mock.clock(on)
    await settle(clock, $)
    state.binding = binding
    for (let i = 0; i < 6; i++) await clock.advance(2000)
    expect(wakes()).toHaveLength(woken)
    // A run taken over is no longer this conversation's: its board tool drives it no more.
    const status = await toolCall($, { tool: 'mcp__swarm__board', action: 'status' })
    expect(['board tool', status.deny]).toEqual(['board tool', binding ? 'There is no Swarm run here: the board tool works only inside a Swarm run the user started with /swarm:swarm.' : undefined])
  })
}

test('M2: no idle wake while the run\'s compaction is under way', async ($, on) => {
  const { seen } = wakeRun(on, { list: [BRIEFED], quiet: { key: '1::', waiting_on: ['review'] } })
  on('session.usage', () => ({ value: { context: { tokens: 190_000 }, total: { input: 0, output: 0 } } as never }))
  const compacting = gate()
  on('session.compact', async () => {
    await compacting.wait()
    return { messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] as never }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  await compacting.held
  for (let i = 0; i < 4; i++) await clock.advance(2000)
  expect(seen.commands.filter(c => c.startsWith('event idle '))).toEqual([])
  compacting.open()
  await clock.settle()
})

test('M4: a budget on a new or planned milestone, or a first one on a started milestone, needs no figure of the user\'s; raising a started one does', async ($, on) => {
  const milestones: Record<string, unknown>[] = [{ name: 'a', scope: 'a', stage: 'started' }, { name: 'b', scope: 'b', stage: 'planned', budget: 50000 }]
  const { seen } = wakeRun(on, { list: [BRIEFED], milestones })
  const clock = mock.clock(on)
  await settle(clock, $)
  const tool = (name: string, options: string[]) => toolCall($, { tool: 'mcp__swarm__board', action: 'milestone', name, options })
  const bash = (rest: string) => toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone ${rest}` })
  expect((await tool('n', ['scope=x', 'budget=800000'])).deny).toBeUndefined()
  expect((await bash('n2 scope=y budget=800000')).deny).toBeUndefined()
  expect((await tool('b', ['budget=70000'])).deny).toBeUndefined()
  expect((await tool('a', ['budget=5000'])).deny).toBeUndefined()
  expect((await bash('a budget=5000')).deny).toBeUndefined()
  // none of them is sent as a raise
  expect(seen.commands.filter(c => c.startsWith('milestone ') && c.includes('--raise'))).toEqual([])
  milestones[0]!.budget = 5000
  expect((await tool('a', ['budget=9000'])).deny).toContain('the budget is the user\'s')
  expect((await bash('a budget=9000')).deny).toContain('the budget is the user\'s')
  expect((await bash('a --raise budget=9000')).deny).toContain('the budget is the user\'s')
})

test('M4: a milestone compaction that failed as temporary is asked again only after the pause', async ($, on) => {
  const { asked } = boundaryRun(on, { headless: true })
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let tries = 0; tries < 3; tries++) await clock.advance(1000)
  expect(asked).toHaveLength(1)
  expect(asked[0]).not.toContain('SKILL.md')
  await clock.advance(60_000)
  for (let i = 0; i < 5; i++) await clock.advance(2000)
  expect(asked).toHaveLength(1)
  await clock.advance(300_000)
  for (let i = 0; i < 5; i++) await clock.advance(2000)
  expect(asked).toHaveLength(2)
})

// Neither the session's call nor /compact compacts: the run stays paused at the boundary, is told once, and --next is never run.
test('M4: a failed milestone compaction leaves the run paused, with one boundary wake, the toast and the record', async ($, on) => {
  const { seen, state, wakes } = boundaryRun(on, { headless: true, refuseCommand: true })
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let tries = 0; tries < 3; tries++) await clock.advance(1000)
  for (let i = 0; i < 8; i++) await clock.advance(2000)
  expect(seen.commands.some(c => c.startsWith('milestone --next'))).toBe(false)
  expect(state.paused_by).toBe('milestone-boundary')
  expect(seen.toasts.filter(t => t.includes('could not be compacted, so milestone b has not started'))).toHaveLength(1)
  // Nothing on the board says it failed: until then the run goes on by itself, and from then on it waits for the person.
  const lines = seen.status.filter(Boolean)
  expect([lines[0], lines.at(-1)]).toEqual([expect.stringContaining('paused between milestones'), expect.stringContaining('paused: a milestone landed, and the next has not started')])
  expect(wakes()).toEqual([{ member: 'coordinator', trigger: 'milestone', source: 'a' }])
  const told = seen.prompts.filter(p => p.includes('Milestone a accepted'))
  expect(told).toHaveLength(1)
  expect(told[0]).toContain('The conversation could not be compacted. The run waits at the boundary')
  expect(seen.prompts.some(p => p.includes('Run paused'))).toBe(false)
  const failed = seen.commands.filter(c => c.startsWith('event compaction ')).map(c => JSON.parse(c.slice('event compaction '.length)) as Record<string, unknown>)
  expect(failed.filter(line => line.stage === 'failed' && line.milestone === 'b' && line.stopped === true)).toHaveLength(1)
})

// milestone_compact off compacts nothing and says so by one boundary prompt, keyed on the accepted post the coordinator has not read.
for (const [read, woken] of [[0, 1], [1, 0]] as const) {
  test(`M4: with milestone_compact off the boundary post ${read ? 'already read' : 'unread'} wakes the coordinator ${woken} time${woken === 1 ? '' : 's'}, and nothing is compacted`, async ($, on) => {
    const { seen, state, wakes, compacts } = boundaryRun(on, { compact: 'off', read })
    const clock = mock.clock(on)
    await settle(clock, $)
    for (let i = 0; i < 6; i++) await clock.advance(2000)
    expect(wakes()).toHaveLength(woken)
    if (woken) {
      expect(wakes()[0]).toEqual({ member: 'coordinator', trigger: 'milestone', source: 'a' })
      expect(seen.prompts.filter(p => p.includes('Milestone a accepted'))).toHaveLength(1)
      expect(seen.prompts[0]).not.toContain('could not be compacted')
      state.members.coordinator.last_read_seq = 1
      for (let i = 0; i < 6; i++) await clock.advance(2000)
      expect(wakes()).toHaveLength(1)
    }
    expect(compacts()).toBe(0)
    expect(seen.commands.some(c => c.startsWith('milestone --next'))).toBe(false)
  })
}

test('M4: a failed milestone --next after a compaction that stood tells the coordinator --next failed, not the compaction', async ($, on) => {
  const { seen, compacts } = boundaryRun(on, { next: { exitCode: 1, stderr: 'the board is locked' } })
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let i = 0; i < 6; i++) await clock.advance(2000)
  const told = seen.prompts.filter(p => p.includes('Milestone a accepted'))
  expect(told).toHaveLength(1)
  expect(told[0]).toContain('milestone --next failed (the board is locked)')
  expect(told[0]).not.toContain('could not be compacted')
  // The way on it names passes the guard, and nothing is compacted again.
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone --next` })).deny).toBeUndefined()
  expect(compacts()).toBe(1)
})

// A compaction that ends after another conversation took the run over starts nothing in it.
for (const [when, polls] of [['after the run changed hands', 3], ['before any poll saw another conversation bind it', 0]] as const) {
  test(`M4: a milestone compaction that ends ${when} runs no milestone --next`, async ($, on) => {
    const compacting = gate()
    const { seen, state } = boundaryRun(on, { compacting })
    const clock = mock.clock(on)
    await settle(clock, $)
    await compacting.held
    state.binding = 'another-conversation'
    for (let i = 0; i < polls; i++) await clock.advance(2000)
    compacting.open()
    for (let i = 0; i < 3; i++) await clock.advance(2000)
    expect(seen.commands.some(c => c.startsWith('milestone --next'))).toBe(false)
  })
}

// A key that cannot be read leaves the board no owner to compare: no --next goes without one, and the run waits, told why.
test('M4: a milestone compaction that ends with the conversation key unreadable runs no milestone --next without --binding', async ($, on) => {
  const compacting = gate()
  let isKeyGone = false
  const { seen, state } = boundaryRun(on, { compacting, session: () => {
    if (isKeyGone) throw new Error('the session is going away')
    return 'fixture-conversation'
  } })
  const clock = mock.clock(on)
  await settle(clock, $)
  await compacting.held
  // bound to this conversation, so every poll asks for the key too
  state.binding = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode('fixture-conversation')))].map(b => b.toString(16).padStart(2, '0')).join('')
  isKeyGone = true
  compacting.open()
  for (let i = 0; i < 6; i++) await clock.advance(2000)
  expect(seen.commands.some(c => c.startsWith('milestone --next'))).toBe(false)
  expect(seen.toasts.some(t => t.includes("Milestone --next failed (this conversation's key could not be read)"))).toBe(true)
})

// Bound by another conversation while this one's turn runs: the boundary's compaction it owed is not asked at that turn's end.
test('M4: a boundary compaction owed during a busy turn is dropped when another conversation binds the run', async ($, on) => {
  const { seen, state, compacts } = boundaryRun(on, {})
  const clock = mock.clock(on)
  await drives($)
  // the coordinator's turn still runs as the poll owes the compaction
  await clock.advance(2000)
  expect(compacts()).toBe(0)
  state.binding = 'another-conversation'
  await clock.advance(2000)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  for (let i = 0; i < 3; i++) await clock.advance(2000)
  expect(compacts()).toBe(0)
  expect(seen.commands.some(c => c.startsWith('milestone --next'))).toBe(false)
})

// A relative run folder after a `cd` is read by the board from the folder the shell went to, not the session's.
test('M4: milestone --next with a relative run folder is refused while Swarm compacts, wherever a cd took the shell', async ($, on) => {
  const compacting = gate()
  // the session's folder holds a run of that name too, with no boundary
  boundaryRun(on, { compacting, files: p => p === `/project/${OWNED.slice(OWNED.lastIndexOf('/') + 1)}/members.json` ? '{"members":{"coordinator":{"role":"coordinator"}}}' : undefined })
  const clock = mock.clock(on)
  await settle(clock, $)
  await compacting.held
  const relative = `cd /project/.swarm && python3 /p/board.py ${OWNED.slice(OWNED.lastIndexOf('/') + 1)} milestone --next`
  expect((await toolCall($, { tool: 'Bash', command: relative })).deny).toContain('absolute path')
  compacting.open()
})

// /swarm:swarm resume typed in the conversation that compacts leaves the boundary's compaction owed: its failure is told and opens --next.
test('M4: /swarm:swarm resume during a milestone compaction does not leave the run at the boundary untold', async ($, on) => {
  const compacting = gate()
  const { seen } = boundaryRun(on, { headless: true, refuseCommand: true, compacting })
  const clock = mock.clock(on)
  await settle(clock, $)
  await compacting.held
  await $.command.run({ command: 'swarm:swarm', args: 'resume', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  compacting.open()
  for (let tries = 0; tries < 3; tries++) await clock.advance(1000)
  for (let i = 0; i < 8; i++) await clock.advance(2000)
  expect(seen.prompts.filter(p => p.includes('Milestone a accepted'))).toHaveLength(1)
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone --next` })).deny).toBeUndefined()
})

// A boundary notice the coordinator never got is told again: its accepted post is not marked as told.
test('M4: with milestone_compact off a boundary notice that was not taken is sent again', async ($, on) => {
  const { seen, wakes } = boundaryRun(on, { compact: 'off', read: 0 })
  seen.isDeaf = true
  const clock = mock.clock(on)
  await settle(clock, $)
  for (let i = 0; i < 3; i++) await clock.advance(2000)
  seen.isDeaf = false
  for (let i = 0; i < 4; i++) await clock.advance(2000)
  expect(seen.prompts.filter(p => p.includes('Milestone a accepted')).length).toBeGreaterThanOrEqual(2)
  expect(wakes()).toEqual([{ member: 'coordinator', trigger: 'milestone', source: 'a' }])
})

test('M2: wake_on_turn_end=off passes a notification whose status is missing or empty, and closing words that could not be kept', async ($, on) => {
  const policy = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator' }
  const state = { title: 'M2 turn-end', policy, members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 } } }
  const list = [BRIEFED, { agent: 'parser', to: ['coordinator'], text: 'READY\ndone', ask: false, kind: 'ready' }]
  const { answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  // the board takes each READY: the turn closes on that write
  on('tool.call', (_, e) => ({ result: { stdout: String((e as { command?: unknown }).command ?? '').includes(' ready ') ? 'posted #2 -> @coordinator\n' : '' } }))
  on('process.run', (_, e) => answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [], members: {}, policy, quiet: null }) : board(e)))
  on('agent.list', () => ({ value: [agent('a1', 'parser', 'completed')] as never }))
  on('fs.write', () => { throw new Error('disk full') })
  mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  const endOnReady = async (turnId: string) => {
    await $.turn.start({ text: '', turnId, agentId: 'a1' } as never)
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" ready parser --no-ask`, agentId: 'a1' })
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId, reason: 'answer', agentId: 'a1' } as never)
  }
  for (const [turnId, status] of [['p1', ''], ['p2', '<status></status>']] as const) {
    await endOnReady(turnId)
    const told = await $.prompt.submit({ text: `<task-notification><task-id>a1</task-id>${status}</task-notification>`, origin: { kind: 'task-notification' }, wait: false })
    expect(told.drop).toBeUndefined()
  }
  // its own board write closed the turn, and its words could not be kept in a file: they are said whole
  await endOnReady('p3')
  const said = await $.prompt.submit({
    text: '<agent-message from="a1">\n[Subagent hand-back]\nThe lexer keeps tabs now; the parser reads them as spaces.\n</agent-message>',
    origin: { kind: 'peer' }, wait: false,
  })
  expect(said.drop).toBeUndefined()
  // a message with no hand-back frame after its own board write is no closing words: kept nowhere, it is heard
  await endOnReady('p4')
  const message = await $.prompt.submit({ text: '<agent-message from="a1">\nShould the lexer also accept CRLF?\n</agent-message>', origin: { kind: 'peer' }, wait: false })
  expect(message.drop).toBeUndefined()
})

test('the pane names the candidate ready to accept and offers /swarm-approve only for the run this session drives, which approves that candidate alone', async ($, on) => {
  const older = '/project/.swarm/older-20261101-090000'
  const policy = { accept: 'user' }
  const { seen, answer, board } = owning(on, {
    board: () => BOARD, roster: () => ROSTER,
    read: path => path === `${older}/members.json` ? JSON.stringify({ title: 'Older swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }) : undefined,
  })
  on('fs.list', () => ({ value: ['older-20261101-090000', OWNED.slice(OWNED.lastIndexOf('/') + 1)].map(name => ({ name, kind: 'dir', size: 0 })) as never }))
  on('process.run', (_, e) => {
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items: [], members: {}, policy, ready_to_accept: e.argv[2] === older ? 'c-older' : 'c-live' }))
    return answer(e.argv[3] === 'approve' ? `approved ${e.argv.slice(4).join(' ')}\nlanded ${e.argv[5]}: commit 0123456789ab\n` : board(e))
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const banner = async (): Promise<string | undefined> => (await ui.find({ key: 'needs-you' }))?.text
  expect(await banner()).toBe('NEEDS YOUThe work is verified and waits for approvalCandidate c-liveNext: /swarm-approve acceptAccept')
  await ui.press({ key: 'run-prev' })
  expect(await banner()).toBe('WAITS FOR THE USERThe work is verified and waits for approvalCandidate c-older')
  await ui.unmount()
  // the approval names the candidate shown for the driven run, never the browsed one
  await $.command.run({ command: 'swarm-approve', args: 'accept' } as never)
  expect(seen.toasts).toContain('Approved accept c-live · landed c-live: commit 0123456789ab')
})

test('a wake claim that runs out with no file changed lets the run be seen idle', async ($, on) => {
  const policy = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator' }
  const until = 10
  const state = { title: 'M2 claim', policy, members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, parser: { role: 'worker', id: 'a1', last_read_seq: 0, wake_claim: { seq: 1, attempts: 3, until } } } }
  const { seen, answer, board } = owning(on, { board: () => posts(BRIEFED), roster: () => JSON.stringify(state) })
  const clock = mock.clock(on)
  // the board's own rule: a claim not yet run out keeps the run from being quiet
  const quiet = () => clock.now() / 1000 < until ? null : { key: '1::', waiting_on: ['unreachable'] }
  on('process.run', (_, e) => answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [], members: {}, policy, quiet: quiet() }) : board(e)))
  idleHost(on, agent('a1', 'parser', 'completed'))
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  for (let i = 0; i < 10; i++) await clock.advance(2000)
  expect(seen.commands.filter(c => c.startsWith('event wake ') && c.includes('"trigger":"idle"')).length).toBe(1)
  expect(seen.prompts.some(text => text.includes('Wake attempts exhausted for @parser'))).toBe(true)
})

test('briefed members before any start: no spawn or idle wake until one has started', async ($, on) => {
  const policy = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator' }
  const names = ['lexer', 'parser', 'checker', 'verifier']
  const members: Record<string, Record<string, unknown>> = { coordinator: { role: 'coordinator', last_read_seq: 4 } }
  names.forEach(name => { members[name] = { role: name === 'verifier' ? 'verifier' : 'worker', last_read_seq: 0 } })
  const state = { title: 'M2 approval wait', policy, members }
  const list = names.map(name => ({ agent: 'coordinator', to: [name], text: `@${name} BRIEF`, ask: false, brief: name }))
  const { seen, answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  const unstarted = () => names.flatMap((name, index) => members[name]!.id ? [] : [{ kind: 'unstarted', member: name, seq: index + 1, text: `start ${name}` }])
  on('process.run', (_, e) => answer(e.argv[3] === 'attention'
    ? JSON.stringify({ items: unstarted(), members: {}, policy, quiet: { key: `4::${unstarted().length}`, waiting_on: ['unstarted'] } })
    : board(e)))
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  const wakes = (trigger: string) => seen.commands.filter(c => c.startsWith('event wake ') && c.includes(`"trigger":"${trigger}"`)).length
  for (let i = 0; i < 8; i++) await clock.advance(2000)
  expect(wakes('spawn')).toBe(0)
  expect(wakes('idle')).toBe(0)
  expect(seen.prompts.some(text => text.includes('Members ready to start'))).toBe(false)
  // the user approved and the coordinator started one: the others' starts are owed now
  members.lexer!.id = 'a1'
  agents = [agent('a1', 'lexer')]
  for (let i = 0; i < 3; i++) await clock.advance(2000)
  expect(wakes('spawn')).toBe(1)
  expect(seen.prompts.some(text => text.includes('@checker, @parser, @verifier: each has a brief, nothing it waits for, and no agent yet.'))).toBe(true)
})

test('a swarm member spawned with isolation remote is refused while worktree starts', async ($, on) => {
  served(on, { board: () => '', roster: () => JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator' }, w: { role: 'worker' } } }) })
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'a1' }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const remote = await toolCall($, { tool: 'Agent', tool_use_id: 'r1', subagent_type: 'swarm:worker', description: '@w: go', prompt: 'go', isolation: 'remote' } as never)
  expect(remote.deny).toContain('isolation: "remote"')
  const wt = await toolCall($, { tool: 'Agent', tool_use_id: 'w1', subagent_type: 'swarm:worker', description: '@w: go', prompt: 'go', isolation: 'worktree' })
  expect(wt.deny).toBeUndefined()
})

test('coordinator edits inside the project are refused during an open run and allowed outside or after close', async ($, on) => {
  let closed = false
  const refusals: Record<string, unknown>[] = []
  const { answer, board } = owning(on, {
    stat: path => path === '/tmp/dangling' ? { kind: 'file', size: 0, mtimeMs: 1, isLink: true } : undefined,
    board: () => '',
    roster: () => JSON.stringify({ title: 'T', closed, members: { coordinator: { role: 'coordinator' }, w: { role: 'worker', id: 'a1', paths: 'src' } } }),
    // A link that is there but cannot be read: where it leads is unknown, and it may lead into the project.
    exists: path => path === '/tmp/project-link',
  })
  // A link that leads nowhere yet: the host answers with no landing place, and a write through it would make the file.
  on('process.run', (_, e) => {
    if (e.argv[3] === 'event' && e.argv[4] === 'refused') refusals.push(JSON.parse(e.argv[5] ?? '{}') as Record<string, unknown>)
    return answer(board(e))
  })
  idleHost(on, agent('a1', 'w'))
  const clock = mock.clock(on)
  await settle(clock, $)
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' })).deny).toContain('Register a worker')
  expect((await toolCall($, { tool: 'Write', file_path: '/project/.swarm/note.md', content: 'x' })).deny).toContain('Register a worker')
  expect((await toolCall($, { tool: 'NotebookEdit', notebook_path: '/project/a.ipynb', new_source: 'x' })).deny).toContain('Register a worker')
  expect(refusals.map(r => r.tool)).toEqual(['Edit', 'Write', 'NotebookEdit'])
  expect((await toolCall($, { tool: 'Write', file_path: '/tmp/brief.txt', content: 'ok' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Write', file_path: '/tmp/project-link/src/a.ts', content: 'x' })).deny).toContain('could not resolve')
  expect((await toolCall($, { tool: 'Write', file_path: '/tmp/dangling', content: 'x' })).deny).toContain('could not resolve')
  expect((await toolCall($, { tool: 'Edit', agentId: 'a1', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' })).deny).toBeUndefined()
  closed = true
  await clock.advance(2000)
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' })).deny).toBeUndefined()
})

test('a run bound by the hooks logs the engine it runs on once, with the release and build time only where the host gives them', async ($, on) => {
  let host: { version: string; base?: string; builtAt?: string } = { version: '2.1.280+src' }
  const { seen } = served(on, { board: () => '', roster: () => ROSTER })
  on('session.version', () => ({ value: host }))
  idleHost(on)
  const clock = mock.clock(on)
  const logged = () => seen.commands.filter(command => command.startsWith('event host '))
    .map(command => JSON.parse(command.slice('event host '.length)) as unknown)
  await drives($)
  await clock.advance(2000)
  await clock.advance(2000)
  expect(logged()).toEqual([{ version: '2.1.280+src' }])
  host = { version: '2.1.281', base: '2.1.281', builtAt: '2026-12-27T10:15:00Z' }
  await drives($, '/project/.swarm/other-20261227-101500')
  await clock.advance(2000)
  expect(logged().at(-1)).toEqual({ version: '2.1.281', base: '2.1.281', built_at: '2026-12-27T10:15:00Z' })
})

test('coordinator edit guard resolves relative paths against session cwd rather than run checkout', async ($, on) => {
  // the shell stands in a subfolder of the project, whose `.swarm` holds the run
  served(on, { board: () => '', roster: () => JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator' } } }), cwd: () => '/project/subdir', root: () => '/project' })
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($, OWNED, '/project/subdir')
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  expect((await toolCall($, { tool: 'Edit', file_path: '../src/a.ts', old_string: 'a', new_string: 'b' })).deny).toContain('Register a worker')
  expect((await toolCall($, { tool: 'Edit', file_path: '../../outside/a.ts', old_string: 'a', new_string: 'b' })).deny).toBeUndefined()
})

test('member Bash writes outside paths= are refused with --ask --needs hint while caches and /tmp pass', async ($, on) => {
  const state = swarmOf({ w: { role: 'worker', id: 'w1', paths: 'src/owned.ts', last_read_seq: 1 } })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => lsFiles(e.argv) ?? answer(board(e)))
  idleHost(on, agent('w1', 'w'))
  const clock = mock.clock(on)
  await settle(clock, $)
  expect((await toolCall($, { tool: 'Bash', agentId: 'w1', command: 'echo x > src/owned.ts' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', agentId: 'w1', command: 'echo x > /tmp/out.log && pytest -q' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', agentId: 'w1', command: 'mkdir -p .pytest_cache/v' })).deny).toBeUndefined()
  const outside = await toolCall($, { tool: 'Bash', agentId: 'w1', command: 'echo x > src/other.ts' })
  expect(outside.deny).toContain('--ask --needs=src/other.ts')
  const swarmWrite = await toolCall($, { tool: 'Bash', agentId: 'w1', command: 'touch .swarm/hack' })
  expect(swarmWrite.deny).toContain('.swarm/')
})

test('member Bash write guard: a cache folder passes neither .swarm/ nor a claim, a failed cd is checked where it leaves the shell, an unread target is refused for every member', async ($, on) => {
  const state = swarmOf({
    w: { role: 'worker', id: 'w1', paths: 'src/owned', last_read_seq: 1 },
    o: { role: 'worker', id: 'o1', paths: 'src/dist', last_read_seq: 1 },
    p: { role: 'worker', id: 'p1', last_read_seq: 1 },
    v: { role: 'verifier', id: 'v1', last_read_seq: 1 },
  }, { title: 'T' })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => lsFiles(e.argv) ?? answer(board(e)))
  on('agent.list', () => ({ value: ['w', 'o', 'p', 'v'].map(name => ({ id: `${name}1`, description: `@${name}`, type: name === 'v' ? 'swarm:verifier' : 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  mock.env(on, { TMPDIR: '/tmp/T' })
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (agentId: string, command: string) => (await toolCall($, { tool: 'Bash', agentId, command })).deny
  // A run folder or a claimed folder named like a cache is still what it is.
  expect(await bash('w1', 'touch .swarm/build/members.json')).toContain('.swarm/')
  expect(await bash('p1', 'echo x > .swarm/r/dist/members.json')).toContain('.swarm/')
  expect(await bash('w1', 'echo x > src/dist/y.ts')).toContain('claimed by @o')
  expect(await bash('v1', 'echo x > src/dist/y.ts')).toContain('claimed by @o')
  // BSD sed's backup goes where the suffix leads, an option-like one too: into @o's claim.
  expect(await bash('w1', "sed -i '.bak/../../dist/peer.ts' src/owned/p src/owned/o.ts")).toContain('claimed by @o')
  expect(await bash('w1', 'sed -i -x/../../dist/peer.ts p src/owned/o.ts')).toContain('claimed by @o')
  expect(await bash('w1', 'sed --in-place -e p src/owned/o.ts')).toBeUndefined()
  // Build output no one claims needs no claim, from a read-only member too; source does.
  expect(await bash('w1', 'echo x > build/log.txt')).toBeUndefined()
  expect(await bash('v1', 'pytest -q > coverage/out.txt')).toBeUndefined()
  expect(await bash('v1', 'echo x > src/a.ts')).toContain('read-only')
  // The forms the first version let through.
  expect(await bash('w1', 'cd /tmp/nope; echo x > src/other.ts')).toContain('may only edit its claimed paths (src/owned), not "src/other.ts". The command also runs where the `cd` before it failed')
  expect(await bash('w1', 'echo x >& src/other.ts')).toContain('--ask --needs=src/other.ts')
  expect(await bash('w1', `bash -c "echo x > src/other.ts"`)).toContain('--ask --needs=src/other.ts')
  expect(await bash('w1', '{ cd src/owned; echo x > ../other.ts; }')).toContain('cannot name')
  expect(await bash('w1', 'cd src/owned && cd -P .. && echo x > b.ts')).toContain('cannot name')
  // A member with no paths= has no claim to check, and is still kept out of what it cannot be shown to miss.
  expect(await bash('p1', 'echo x > "$RUN/members.json"')).toContain('cannot name')
  expect(await bash('p1', 'echo x > src/free.ts')).toBeUndefined()
  expect(await bash('v1', 'rm -f src/*.orig')).toContain('cannot name')
  expect(await bash('w1', 'cd src/owned && echo x > a.ts')).toBeUndefined()
  // A mode that starts with "-" is still a write to the file after it; `${TMPDIR/…}` is no temporary folder.
  expect(await bash('w1', 'chmod -x src/other.ts')).toContain('--ask --needs=src/other.ts')
  expect(await bash('w1', 'chmod -x src/owned/a.sh')).toBeUndefined()
  expect(await bash('w1', 'echo x > "${TMPDIR/#*//project}/src/other.ts"')).toContain('cannot name')
  expect(await bash('w1', 'echo x > "$TMPDIR/out.log"')).toBeUndefined()
})

test('member Bash write guard: a git pathspec with a quoted glob is held to the claims as the folder before the glob', async ($, on) => {
  const state = swarmOf({
    w: { role: 'worker', id: 'w1', paths: 'app/blog', last_read_seq: 1 },
    n: { role: 'worker', id: 'n1', paths: 'app/[id]', last_read_seq: 1 },
    s: { role: 'worker', id: 's1', paths: 'src', last_read_seq: 1 },
  }, { title: 'T' })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => lsFiles(e.argv) ?? answer(board(e)))
  on('agent.list', () => ({ value: ['w', 'n', 's'].map(name => ({ id: `${name}1`, description: `@${name}`, type: 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  mock.env(on, {})
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (agentId: string, command: string) => (await toolCall($, { tool: 'Bash', agentId, command })).deny
  // The folder before the glob is the member's own, with no other claim inside: allowed.
  expect(await bash('w1', "git rm -r 'app/blog/[slug]'")).toBeUndefined()
  expect(await bash('s1', "cd src && git rm '*.ts'")).toBeUndefined()
  // `app` holds @w's claim, so @n's glob under it is refused; the exact path is @n's own.
  expect(await bash('n1', "git restore 'app/[id]/page.tsx'")).toContain('claimed by @w')
  expect(await bash('n1', "git --literal-pathspecs restore 'app/[id]/page.tsx'")).toBeUndefined()
  // A glob in the first part takes the folder the shell stands in, which holds the run.
  expect(await bash('s1', "git rm '*.ts'")).toContain('.swarm/')
  // A `..` after the glob leaves no folder to hold it to.
  expect(await bash('s1', "git rm -r 'src/[a]/../../app/*'")).toContain('cannot name')
  // Nor does a `..` after a name before it: Git folds `app/x/..` as written, the guard through a link there.
  expect(await bash('w1', "git rm -f -- 'app/blog/../other*'")).toContain('cannot name')
})

test('member Bash write guard: a command named only when the line runs is refused for every member, asking for the name spelled out', async ($, on) => {
  const state = swarmOf({
    s: { role: 'worker', id: 's1', paths: 'src', last_read_seq: 1 },
    v: { role: 'verifier', id: 'v1', last_read_seq: 1 },
  }, { title: 'T' })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => lsFiles(e.argv) ?? answer(board(e)))
  on('agent.list', () => ({ value: ['s', 'v'].map(name => ({ id: `${name}1`, description: `@${name}`, type: name === 'v' ? 'swarm:verifier' : 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  mock.env(on, {})
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (agentId: string, command: string) => (await toolCall($, { tool: 'Bash', agentId, command })).deny
  // Each writes outside @s's claim once the line runs, and named no target the guard could check (finding 2, PR 28).
  for (const command of ['X=rm; $X ../other/file', '$(echo rm) -r ../other', `CMD='rm ../other/a'; bash -c "$CMD"`,
    'X=GIT_DIR env "$X=/other/.git" git rm src/a.ts',
    // The last word of a subshell, an expansion an arithmetic command evaluates, and a word only spelled like an assignment.
    '(cd src && $X)', '(( n += $s ))', 'command x=$s']) {
    expect([command, await bash('s1', command)]).toEqual([command, expect.stringContaining('Spell the command name')])
  }
  expect(await bash('v1', '"$PYTHON" x.py')).toContain('Spell the command name')
  // A function's body is held to the claim where it is defined; an alias, which stands for any words, is refused.
  expect(await bash('s1', 'f() { rm other/a.ts; }; f')).toContain('--ask --needs=other/a.ts')
  expect(await bash('s1', "trap 'rm ../other/a' EXIT")).toContain('cannot name')
  expect(await bash('s1', 'alias r=rm\nr ../other/a')).toContain('Type the commands themselves')
  expect(await bash('s1', "trap '' INT")).toBeUndefined()
  expect(await bash('s1', 'f() { rm src/a.ts; }; f')).toBeUndefined()
  // The name spelled out, with an expansion as an argument only, runs as before.
  expect(await bash('s1', 'python3 x.py "$A"')).toBeUndefined()
  expect(await bash('s1', 'rm src/a.ts')).toBeUndefined()
})

test('a refused Bash command is logged with its programs and the rule that matched, and with nothing else of it', async ($, on) => {
  const state = swarmOf({ s: { role: 'worker', id: 's1', paths: 'src', last_read_seq: 1 } }, { title: 'T' })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  const refused: Record<string, unknown>[] = []
  on('process.run', (_, e) => {
    if (e.argv[3] === 'event' && e.argv[4] === 'refused') refused.push(JSON.parse(e.argv[5] ?? '{}') as Record<string, unknown>)
    return lsFiles(e.argv) ?? answer(board(e))
  })
  idleHost(on, agent('s1', 's'))
  mock.env(on, {})
  const clock = mock.clock(on)
  await settle(clock, $)
  const refusals = [
    ['TOKEN=hunter2 /opt/private/flutter test > "$OUT/x"', 's1', ['flutter'], 'unnamed-file'],
    ['cd src && $TOOL hunter2', 's1', ['cd', '?'], 'unnamed-command'],
    ['cat a | tee other/a.ts', 's1', ['cat', 'tee'], 'path'],
    ['echo hunter2 > ~/x; git commit -m x', undefined, ['echo', 'git'], 'unnamed-file+commit'],
  ] as const
  for (const [command, agentId] of refusals) {
    const answered = await toolCall($, { tool: 'Bash', command, ...(agentId ? { agentId } : {}) })
    // The host is given the denial alone.
    expect([command, Object.keys(answered)]).toEqual([command, ['deny']])
  }
  expect(refused.map(line => [line.programs, line.rule])).toEqual(refusals.map(([, , programs, rule]) => [programs, rule]))
  expect(JSON.stringify(refused)).not.toContain('hunter2')
  expect(JSON.stringify(refused)).not.toContain('private')
})

for (const [label, env, denial] of [
  ['an inherited GIT_DIR', { GIT_DIR: '/other/.git' }, 'environment sets GIT_DIR'],
  ['an inherited GIT_CONFIG_PARAMETERS', { GIT_CONFIG_PARAMETERS: "'core.worktree'='/other'" }, 'environment sets GIT_CONFIG_PARAMETERS'],
  // It only stops Git's search upward: the repository, and the file a write names, are the same ones.
  ['an inherited GIT_CEILING_DIRECTORIES', { GIT_CEILING_DIRECTORIES: '/project' }, undefined],
  ['no Git variable', {}, undefined],
  ['an environment it cannot read', undefined, "could not read the session's Git variables"],
] as const) {
  test(`member Bash write guard: a git write under ${label} in the session's environment is ${denial ? 'refused' : 'allowed'}`, async ($, on) => {
    const state = { title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, s: { role: 'worker', id: 's1', paths: 'src', last_read_seq: 1 } } }
    const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
    on('process.run', (_, e) => lsFiles(e.argv) ?? answer(board(e)))
    idleHost(on, agent('s1', 's'))
    if (env) mock.env(on, env)
    const clock = mock.clock(on)
    await settle(clock, $)
    const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 's1', command })).deny
    const deny = await bash('git rm src/a.ts')
    if (denial) expect([label, deny]).toEqual([label, expect.stringContaining(denial)])
    else expect([label, deny]).toEqual([label, undefined])
    // Only a git write reads the environment: another command's targets stay known.
    expect([label, 'rm', await bash('rm src/a.ts')]).toEqual([label, 'rm', undefined])
  })
}

test('member Bash write guard: a cache-named folder waives nothing for a file Git tracks, or when Git cannot say', async ($, on) => {
  const state = swarmOf({
    w: { role: 'worker', id: 'w1', paths: 'src/owned', last_read_seq: 1 },
    i: { role: 'worker', id: 'i1', paths: 'pkg', isolated: '1', last_read_seq: 1 },
    v: { role: 'verifier', id: 'v1', last_read_seq: 1 },
  }, { title: 'T' })
  const tracked = ['/project:/project/src/dist/index.ts', '/project/.claude/worktrees/agent-i1:/project/.claude/worktrees/agent-i1/lib/build/x.ts']
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state), exists: path => path === '/project/.git' })
  on('process.run', (_, e) => lsFiles(e.argv, tracked, ['/project:/project/broken/build']) ?? answer(board(e)))
  on('agent.list', () => ({ value: ['w', 'i', 'v'].map(name => ({ id: `${name}1`, description: `@${name}`, type: name === 'v' ? 'swarm:verifier' : 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (agentId: string, command: string) => (await toolCall($, { tool: 'Bash', agentId, command })).deny
  // Tracked source under a folder named like build output is source.
  expect(await bash('v1', 'echo x > src/dist/index.ts')).toContain('read-only')
  expect(await bash('w1', 'echo x > src/dist/index.ts')).toContain('claimed paths')
  // A case-insensitive disk writes the tracked file under any case of its name.
  expect(await bash('v1', 'echo x > src/dist/INDEX.ts')).toContain('read-only')
  // Read in the member's own worktree, which Git tracks apart from the checkout.
  expect(await bash('i1', 'echo x > lib/build/x.ts')).toContain('claimed paths')
  // A new file beside tracked source is source too: the folder is no build output, whatever it is called.
  expect(await bash('v1', 'echo x > src/dist/new.ts')).toContain('read-only')
  expect(await bash('w1', 'echo x > src/dist/deep/new.ts')).toContain('claimed paths')
  expect(await bash('i1', 'echo x > lib/build/y.js')).toContain('claimed paths')
  // A folder of that name Git tracks nothing in is output.
  expect(await bash('v1', 'echo x > src/build/new.js')).toBeUndefined()
  expect(await bash('i1', 'echo x > lib/dist/y.js')).toBeUndefined()
  // An answer Git could not give waives nothing.
  expect(await bash('v1', 'echo x > broken/build/x')).toContain('read-only')
  // A git command that takes the whole work tree writes files no word names, another member's among them.
  for (const agent of ['w1', 'i1', 'v1']) {
    for (const command of ['git clean -fdx', 'git reset --hard', 'git stash', 'git stash pop']) expect([agent, command, await bash(agent, command)]).toEqual([agent, command, expect.stringContaining('whole work tree')])
    for (const command of ['git clean -n', 'git stash list']) expect([agent, command, await bash(agent, command)]).toEqual([agent, command, undefined])
  }
  // Untracked output, nested or not, still needs no claim.
  expect(await bash('v1', 'echo x > tests/__pycache__/m.pyc')).toBeUndefined()
  expect(await bash('w1', 'mkdir -p .pytest_cache/v')).toBeUndefined()
})

test('member Bash write guard: a project Git does not hold has no tracked file, so its cache folders need no claim', async ($, on) => {
  const state = { title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, v: { role: 'verifier', id: 'v1', last_read_seq: 1 } } }
  let gitFolder = ''
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state), exists: path => path === gitFolder })
  // Git answers every question about this folder with "not a repository".
  let isGitBroken = false
  on('process.run', (_, e) => {
    if (e.argv[0] !== 'git') return answer(board(e))
    return isGitBroken ? { deny: 'git could not run' } : { value: { exitCode: 128, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  idleHost(on, agent('v1', 'v', 'running', 'verifier'))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'v1', command })).deny
  expect(await bash('echo x > tests/__pycache__/m.pyc')).toBeUndefined()
  expect(await bash('echo x > src/a.ts')).toContain('read-only')
  // A `.git` above the folder, at `/` too, is a repository Git failed to read: nothing is waived.
  for (gitFolder of ['/project/.git', '/.git']) expect([gitFolder, await bash('echo x > tests/__pycache__/m.pyc')]).toEqual([gitFolder, expect.stringContaining('read-only')])
  gitFolder = ''
  expect(await bash('echo x > tests/__pycache__/m.pyc')).toBeUndefined()
  // A lookup that failed is no proof that there is no repository: nothing is waived.
  isGitBroken = true
  expect(await bash('echo x > tests/__pycache__/m.pyc')).toContain('read-only')
})

test('member Bash write guard: a repository at / that Git failed to read still holds every file', async ($, on) => {
  const state = { title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, v: { role: 'verifier', id: 'v1', last_read_seq: 1 } } }
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state), exists: path => path === '/.git' })
  on('process.run', (_, e) => e.argv[0] === 'git' ? { value: { exitCode: 128, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } } : answer(board(e)))
  idleHost(on, agent('v1', 'v', 'running', 'verifier'))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'v1', command })).deny
  // Outside the session's folder, and found only by the `.git` at the root.
  expect(await bash('echo x > /elsewhere/a.ts')).toContain('read-only')
  expect(await bash('echo x > src/a.ts')).toContain('read-only')
})

test('member Bash write guard: a write through a folder reaches the files claimed inside it', async ($, on) => {
  const state = swarmOf({
    o: { role: 'worker', id: 'o1', paths: 'src/dest/a', last_read_seq: 1 },
    p: { role: 'worker', id: 'p1', last_read_seq: 1 },
  })
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('agent.list', () => ({ value: ['o', 'p'].map(name => ({ id: `${name}1`, description: `@${name}`, type: 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'p1', command })).deny
  for (const command of ['cp -t src/dest a b', 'cp a b src/dest', 'cp a b src/dest/', 'mv a src/dest/', 'install a src/dest', 'ln -sf a src/dest', 'rm -rf src/dest', 'rm -rf src', 'chmod -R 755 src', 'find src -delete']) {
    expect([command, await bash(command)]).toEqual([command, expect.stringContaining('claimed by @o (paths=src/dest/a)')])
  }
  expect(await bash('cp a src/free/a')).toBeUndefined()
  expect(await bash('cp -r a src/free')).toBeUndefined()
  expect(await bash('mkdir -p src/dest')).toBeUndefined()
  expect(await bash('rm -rf src/free')).toBeUndefined()
  expect(await bash('cp a src/dest/b')).toBeUndefined()
  // rtk's `bypass` wrapper changes nothing: the write it wraps is read as itself and its claim still owned
  expect(await bash('rtk bypass rm -rf src')).toContain('claimed by @o (paths=src/dest/a)')
  expect(await bash('rtk bypass cp a src/dest/a')).toContain('claimed by @o (paths=src/dest/a)')
  // a git write behind it is refused as the git write it is
  expect(await bash('rtk bypass git rm -rf src/dest/a')).toContain('instead')
  expect(await bash('rtk bypass git checkout -- .')).toContain('instead')
  expect(await bash('rtk bypass git add src/free/a')).toBeUndefined()
})

test('isolated member relative Bash writes resolve against its worktree and symlinked /tmp writes into repo are denied', async ($, on) => {
  const state = swarmOf({ bob: { role: 'worker', id: 'bob-1', isolated: '1', paths: 'src/bob', last_read_seq: 1 } })
  served(on, { stat: path => path === '/tmp/project-link' ? { realPath: '/project' } : undefined, board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on, agent('bob-1', 'bob'))
  const clock = mock.clock(on)
  await settle(clock, $)
  expect((await toolCall($, { tool: 'Bash', agentId: 'bob-1', command: 'touch src/bob/b.ts' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', agentId: 'bob-1', command: 'touch /project/src/bob/b.ts' })).deny).toContain('isolated to its own worktree')
  const linked = await toolCall($, { tool: 'Bash', agentId: 'bob-1', command: 'echo x > /tmp/project-link/.swarm/r/members.json' })
  expect(linked.deny).toContain('.swarm/')
})

test('member Bash write guard: a $TMPDIR target is resolved, so a link under it into the checkout is refused', async ($, on) => {
  const state = { title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, p: { role: 'worker', id: 'p1', last_read_seq: 1 } } }
  served(on, { stat: path => path === '/tmp/T/link' ? { realPath: '/project' } : undefined, board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on, agent('p1', 'p'))
  mock.env(on, { TMPDIR: '/tmp/T' })
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'p1', command })).deny
  expect(await bash('echo x > "$TMPDIR/link/.swarm/r/members.json"')).toContain('.swarm/')
  expect(await bash('f="$TMPDIR/link/.swarm/r/members.json"; echo x > "$f"')).toContain('.swarm/')
  expect(await bash('echo x > "$TMPDIR/out.log" && cp a ${TMPDIR}/b')).toBeUndefined()
  expect(await bash('d=$(mktemp -d) && cd "$d" && echo x > out.log')).toBeUndefined()
  expect(await bash('d=$(mktemp -d /tmp/T/link/.swarm/x.XXXXXX) && echo x > "$d/a"')).toContain('.swarm/')
})

test('member write guard: a claim the engine granted as one file covers nothing under its name', async ($, on) => {
  // Seen in review 2026-12-25: a granted file name made a folder covered every file in it.
  const state = { title: 'T', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    p: { role: 'worker', id: 'p1', last_read_seq: 1, paths: 'src/mine,src/new', files: 'src/new' },
    q: { role: 'worker', id: 'q1', last_read_seq: 1 },
  } }
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on, agent('p1', 'p'), agent('q1', 'q'))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string, agentId = 'p1') => (await toolCall($, { tool: 'Bash', agentId, command })).deny
  expect(await bash('echo x > src/new')).toBeUndefined()
  expect(await bash('echo x > src/mine/deep.ts')).toBeUndefined()
  expect(await bash('mkdir src/new && echo x > src/new/deep.ts')).toContain('"src/new" was granted to @p as one file')
  // Seen in review 2026-12-25: made a folder, the name still let `rm -rf` take everything under it.
  expect(await bash('rm -rf src/new')).toContain('no command that takes a whole folder may name it')
  expect(await bash('rm src/new')).toBeUndefined()
  expect(await bash('rm -rf src/mine')).toBeUndefined()
  // Nor does it keep another writer out of what lies under the name; the file itself stays its holder's.
  expect(await bash('echo x > src/new/other.ts', 'q1')).toBeUndefined()
  expect(await bash('echo x > src/new', 'q1')).toContain('is claimed by @p')
  expect(await bash('rm -rf src/new', 'q1')).toContain('is claimed by @p')
  expect(await bash('echo x > src/mine/other.ts', 'q1')).toContain('is claimed by @p')
})

test('member write guard: a member on call edits nothing, not even what it handled, and holds it back from nobody', async ($, on) => {
  const state = { title: 'T', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    p: { role: 'worker', id: 'p1', last_read_seq: 1, paths: 'src/a.ts', on_call: '1' },
    q: { role: 'worker', id: 'q1', last_read_seq: 1, paths: 'src/q.ts,src/a.ts' },
    r: { role: 'worker', id: 'r1', last_read_seq: 1, paths: 'src/r.ts' },
  } }
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on, agent('p1', 'p'), agent('q1', 'q'), agent('r1', 'r'))
  const clock = mock.clock(on)
  await settle(clock, $)
  const edit = async (agentId: string) => (await toolCall($, { tool: 'Edit', agentId, file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' })).deny
  expect(await edit('p1')).toContain('on call: its work landed')
  expect((await toolCall($, { tool: 'Bash', agentId: 'p1', command: 'echo x > src/a.ts' })).deny).toContain('on call: its work landed')
  expect(await edit('q1')).toBeUndefined()
  state.members.q.paths = 'src/q.ts'
  await clock.advance(4000)
  expect(await edit('r1')).toContain('@p handled it: ask there')
})

test('what members read and change is kept once each, and a member that begins a large file hears which resting teammate holds it', async ($, on) => {
  const member = (id: string, more: Record<string, unknown> = {}) => ({ role: 'worker', id, last_read_seq: 1, ...more })
  const state = { title: 'T', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    p: member('p1', { on_call: '1', paths: 'src/p.ts' }), q: member('q1', { paths: 'src/q.ts' }), busy: member('b1', { paths: 'src/b.ts' }), r: member('r1', { paths: 'src/r.ts' }), v: { ...member('v1'), role: 'verifier' },
  } }
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => answer(board(e)))
  let listHeld: Promise<void> | undefined
  on('agent.list', async () => {
    await listHeld
    return { value: [agent('p1', 'p', 'completed'), agent('q1', 'q'), agent('b1', 'busy'), agent('r1', 'r'), agent('v1', 'v', 'running', 'verifier')] as never }
  })
  on('tool.call', (_, e) => {
    const call = e as { tool: string; offset?: number; limit?: number }
    const startLine = call.offset ?? 1
    return { result: call.tool === 'Read' ? { type: 'text', file: { startLine, numLines: Math.min(call.limit ?? 1200, 2000 - startLine + 1), totalLines: 2000 } } : {} } as never
  })
  const clock = mock.clock(on)
  await drives($)
  const read = async (agentId: string, offset?: number, limit?: number, file = 'big.ts') => (await toolCall($, { tool: 'Read', agentId, file_path: `/project/src/${file}`, ...offset ? { offset } : {}, ...limit ? { limit } : {} })).context ?? []
  const touches = () => seen.commands.filter(command => command.startsWith('event touched ')).map(command => JSON.parse(command.slice('event touched '.length)) as Record<string, string>)
  // Half of the file makes nobody its reader; the second half does, and nothing is said while nobody at rest holds it.
  expect(await read('p1')).toEqual([])
  expect(await read('b1')).toEqual([])
  expect(await read('b1', 1201)).toEqual([])
  expect(await read('p1', 1201)).toEqual([])
  const [line, ...more] = await read('q1')
  expect(more).toEqual([])
  expect(line).toContain('@p already read all 2000 lines of src/big.ts')
  expect(line).not.toContain('@busy')
  // Said once, and not to one whose first read already brought the whole file: there is nothing left to save it.
  expect(await read('q1')).toEqual([])
  expect(await read('q1', 1201)).toEqual([])
  expect(await read('r1', 1, 2000)).toEqual([])
  expect(await read('v1')).toEqual([])
  await toolCall($, { tool: 'Edit', agentId: 'q1', file_path: '/project/src/q.ts', old_string: 'a', new_string: 'b' })
  await toolCall($, { tool: 'Edit', agentId: 'q1', file_path: '/project/src/q.ts', old_string: 'b', new_string: 'c' })
  expect(touches().filter(one => one.member === 'q')).toEqual([
    { member: 'q', path: 'src/big.ts', how: 'read' }, { member: 'q', path: 'src/q.ts', how: 'edit' }])
  // Once it has written on the board its next edit counts again: the board tells by it whether two members got further.
  await toolCall($, { tool: 'mcp__swarm__board', agentId: 'q1', action: 'post', text: '@p why?', ask: true })
  await toolCall($, { tool: 'Edit', agentId: 'q1', file_path: '/project/src/q.ts', old_string: 'c', new_string: 'd' })
  expect(touches().filter(one => one.how === 'edit')).toHaveLength(2)
  // An agent list that never answers holds the read for five seconds, and the read stands without the line.
  await read('p1', 1, 2000, 'large.ts')
  listHeld = gate().wait()
  let context: readonly string[] | undefined
  const reading = read('q1', undefined, undefined, 'large.ts').then(told => { context = told })
  await clock.advance(4000)
  expect(context).toBeUndefined()
  await clock.advance(1000)
  expect(context).toEqual([])
  await reading
})

test('member Bash write guard: a copy into a folder that exists writes the file in it, and removing a link takes the link away', async ($, on) => {
  const state = { title: 'T', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    p: { role: 'worker', id: 'p1', last_read_seq: 1, paths: 'src/a.ts,src/mine' },
    q: { role: 'worker', id: 'q1', last_read_seq: 1, paths: 'src/peer' },
  } }
  served(on, { stat: path => {
    if (path === '/project/src/mine/link') return { kind: 'dir', realPath: '/project/src/peer' }
    if (path === '/project/src' && srcKind) return { kind: srcKind, realPath: '/project/src' }
    return undefined
  }, board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on, agent('p1', 'p'))
  let srcKind: string | undefined = 'dir'
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'p1', command })).deny
  // `src` is a folder: only `src/a.ts` is written, which @p claims. One that is a file, or cannot be read, is written itself.
  expect(await bash('cp /tmp/a.ts src')).toBeUndefined()
  expect(await bash('cp /tmp/b.ts src')).toContain('may only edit its claimed paths')
  expect(await bash('cp /tmp/a.ts src && chmod 755 src')).toContain('may only edit its claimed paths')
  srcKind = 'file'
  expect(await bash('cp /tmp/a.ts src')).toContain('may only edit its claimed paths')
  srcKind = undefined
  expect(await bash('cp /tmp/a.ts src')).toContain('may only edit its claimed paths')
  // The link is @p's own, what it points to is @q's: removing the link is @p's to do, writing through it is not.
  expect(await bash('rm src/mine/link')).toBeUndefined()
  expect(await bash('echo x > src/mine/link')).toContain('claimed by @q')
  expect(await bash('rm src/mine/link/f.ts')).toContain('claimed by @q')
  // A link taken away or renamed whole is still the link alone; through it (`link/`), it is what it points to.
  expect(await bash('rm -r src/mine/link')).toBeUndefined()
  expect(await bash('mv src/mine/link src/mine/kept')).toBeUndefined()
  expect(await bash('rm -r src/mine/link/')).toContain('claimed by @q')
  expect(await bash('mv src/mine/link/f.ts src/mine/f.ts')).toContain('claimed by @q')
})

test('member Bash write guard: a tree that holds the run folder is refused like a write into it', async ($, on) => {
  const state = { title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, p: { role: 'worker', id: 'p1', last_read_seq: 1 } } }
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on, agent('p1', 'p'))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'p1', command })).deny
  for (const command of ['rm -rf /project', 'rm -rf .', 'rm -rf ..', 'rm -rf /', 'find . -delete', 'chmod -R 700 /project']) {
    expect([command, await bash(command)]).toEqual([command, expect.stringContaining('.swarm/')])
  }
  expect(await bash('rm -rf build src/gen')).toBeUndefined()
})

test('member Bash write guard: a worktree folder itself, and the folder of every worktree, are no shared member\'s to write', async ($, on) => {
  const state = swarmOf({
    p: { role: 'worker', id: 'p1', last_read_seq: 1 },
    b: { role: 'worker', id: 'b1', isolated: '1', paths: 'src/bob', last_read_seq: 1 },
  })
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('agent.list', () => ({ value: ['p', 'b'].map(name => ({ id: `${name}1`, description: `@${name}`, type: 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'p1', command })).deny
  expect(await bash('chmod -R 755 /project/.claude/worktrees/agent-b1')).toContain("@b's worktree")
  expect(await bash('rm -rf .claude/worktrees')).toContain("every member's worktree")
  expect(await bash('rm -rf .claude')).toContain("every member's worktree")
  expect(await bash('rm -rf .claude/cache')).toBeUndefined()
})

test('isolated member relative Bash writes resolve against its own worktree when the coordinator works in a worktree too', async ($, on) => {
  const state = swarmOf({ bob: { role: 'worker', id: 'bob-1', isolated: '1', paths: 'src/bob', last_read_seq: 1 } }, { title: 'T' })
  // the coordinator's shell stands in its own worktree; the run is the project's
  served(on, { board: () => '', roster: () => JSON.stringify(state), cwd: () => '/project/.claude/worktrees/lead', root: () => '/project' })
  idleHost(on, agent('bob-1', 'bob'))
  const clock = mock.clock(on)
  await settle(clock, $)
  expect((await toolCall($, { tool: 'Bash', agentId: 'bob-1', command: 'touch src/bob/b.ts' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', agentId: 'bob-1', command: 'touch src/alice/b.ts' })).deny).toContain('--ask --needs=src/alice/b.ts')
  // The lead's worktree is read from the project now, not from the shell: it is another member's worktree.
  expect((await toolCall($, { tool: 'Bash', agentId: 'bob-1', command: 'touch /project/.claude/worktrees/lead/src/bob/b.ts' })).deny).toContain('an isolated member edits only its own')
})

for (const [window, fireAt] of [[200_000, 100_000], [120_000, 90_000]] as const) {
  test(`compaction threshold is min(100k, 75% of ${window})`, async ($, on) => {
    const { usage, stages } = economyRun(on)
    usage.window = window
    usage.tokens = fireAt - 1
    on('session.compact', () => ({ messages: [{ role: 'user', text: 'Summary.', toolUses: [] }] as never }))
    const clock = mock.clock(on)
    await settle(clock, $)
    expect(stages.some(s => s.stage === 'owed')).toBe(false)
    usage.tokens = fireAt
    await clock.advance(2000)
    await clock.settle()
    expect(stages.filter(s => s.stage === 'owed')).toEqual([{ stage: 'owed', held: fireAt, least: fireAt }])
  })
}

test('/swarm:swarm --native-teams answers with the removal notice', async ($, on) => {
  owning(on, { board: () => '', roster: () => JSON.stringify({ members: { coordinator: { role: 'coordinator' } } }) })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(0)
  const out = await $.skill.prompt({ pluginName: 'swarm', skill: 'swarm:swarm', text: '/swarm:swarm --native-teams fix it' } as never)
  expect(out.text).toContain('removed --native-teams in 0.5.5')
})

test('pane visual consistency: uniform member card structure across coordinator and workers, unified pill controls, and 48x32 bees on resize', async ($, on) => {
  const closedDir = '/project/.swarm/closed-20261206-190000'
  const roster = JSON.stringify({
    title: 'Closed hotfix run',
    closed: true,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 3 },
      'board-fix': { role: 'worker', id: 'w1', owns: 'board.py claims and pruning', model: 'sonnet', effort: 'medium', last_read_seq: 3 },
      'hooks-cmd': { role: 'worker', id: 'w2', owns: 'hooks/command.ts splitter', model: 'sonnet', effort: 'medium', last_read_seq: 3 },
    },
  })
  const board = [
    { seq: 1, agent: 'coordinator', to: ['board-fix', 'hooks-cmd'], text: '@board-fix @hooks-cmd BRIEF', ask: false, brief: 'board-fix,hooks-cmd', time: '2026-12-06T19:00:00+0100' },
    { seq: 2, agent: 'board-fix', to: ['coordinator'], text: '@coordinator READY\nFixed board.py.', ask: false, kind: 'ready', time: '2026-12-06T19:01:00+0100' },
    { seq: 3, agent: 'hooks-cmd', to: ['coordinator'], text: '@coordinator READY\nFixed command.ts.', ask: false, kind: 'ready', time: '2026-12-06T19:02:00+0100' },
  ].map(p => JSON.stringify(p)).join('\n') + '\n'
  projectHost(on)
  on('session.id', () => ({ value: 'other-conv' }))
  on('fs.exists', () => ({ value: true }))
  on('fs.list', () => ({ value: [{ name: 'earlier-20261205-100000', kind: 'dir' }, { name: 'closed-20261206-190000', kind: 'dir' }] as never }))
  on('fs.read', (_, e) => ({
    value: e.path.endsWith('/current') ? 'closed-20261206-190000\n'
      : e.path === `${closedDir}/board.jsonl` ? board
        : roster,
  }))
  on('agent.list', () => ({ value: [] }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, bodyColumns: 56 } })

  // Run bar buttons share uniform secondary pill chrome (no plain text buttons mixed with pills).
  for (const key of ['run-prev', 'run-export', 'pane-close']) {
    const btn = await ui.find({ type: 'Button', key })
    expect(btn?.props.variant).toBe('secondary')
    expect(btn?.props.plain).toBeUndefined()
  }
  expect(await ui.find({ type: 'Button', key: 'run-next' })).toBeUndefined()
  // A step that is off is the same pill as the others, dimmed: the host's own button, so no taller than its neighbours.
  // The outline is as tall as a pill only without the vertical padding the app gives a bordered box.
  expect((await ui.find({ type: 'Box', key: 'off-run-next' }))?.props).toMatchObject({ borderStyle: 'single', paddingY: 0 })
  expect(await ui.find({ type: 'Button', key: 'off-run-next' })).toBeUndefined()
  expect((await ui.find({ type: 'Text', text: /^Next run ›$/ }))?.props.dimColor).toBe(true)
  // An action is never dimmed: a dim Close read as one that was off.
  for (const key of ['run-prev', 'run-export', 'pane-close']) expect((await ui.find({ type: 'Button', key }))?.props.dimColor).toBeUndefined()
  expect((await ui.find({ type: 'Text', text: /^Close$/ }))?.props.dimColor).toBeUndefined()
  // The tabs sit in one bordered bar of their own, centred.
  expect((await ui.find({ type: 'Box', key: 'tab-bar' }))?.props).toMatchObject({ borderStyle: 'round', borderDimColor: true, alignSelf: 'center', paddingX: 0.5, paddingY: 0.35 })

  // Graph replay transport buttons all share uniform secondary pill chrome alongside Play.
  await ui.press({ key: 'tab-graph' })
  for (const key of ['replay-first', 'replay-back', 'replay-play', 'graph-routes']) {
    const btn = await ui.find({ type: 'Button', key })
    expect(btn?.props.variant).toBe('secondary')
    expect(btn?.props.plain).toBeUndefined()
  }
  expect(await ui.find({ type: 'Button', key: 'replay-next' })).toBeUndefined()
  expect(await ui.find({ type: 'Button', key: 'replay-last' })).toBeUndefined()

  // Members tab: @coordinator and workers share identical 3-band structure (header + 2-row body + aligned footer).
  await ui.press({ key: 'tab-members' })
  const checkMemberParity = async () => {
    const cards = (await ui.findAll({ type: 'Box' })).filter(box => box.props.borderStyle === 'round' && box.key !== 'tab-bar' && !String(box.key ?? '').startsWith('off-'))
    expect(cards).toHaveLength(3)
    const headerRowCounts = new Set<number>()
    for (const card of cards) {
      type Node = { type?: string; key?: string; props?: Record<string, unknown>; children?: Node[] }
      const children = (card.children ?? []) as Node[]
      expect(children).toHaveLength(3)
      const [header, bodyBox, footer] = children
      const identityCol = header?.children?.[0]
      headerRowCounts.add((identityCol?.children ?? []).length)
      expect((bodyBox?.children ?? [])).toHaveLength(2)
      expect(footer?.props?.justifyContent).toBe('space-between')
      const beeSvg = header?.children?.[1]?.children?.[0]
      expect(beeSvg?.props).toMatchObject({ width: 48, height: 32 })
    }
    // Group-wide stackIdentity keeps every card's header line count identical at every window width.
    expect(headerRowCounts.size).toBe(1)
  }

  for (const bodyColumns of [80, 56, 38, 28]) {
    await ui.redraw({ ...PANE.props, bodyColumns })
    await checkMemberParity()
  }

  // Card action buttons use uniform secondary pill chrome and footer carries coordinator/report status.
  for (const key of ['feed-coordinator', 'view-board-fix', 'feed-board-fix', 'view-hooks-cmd', 'feed-hooks-cmd']) {
    const btn = await ui.find({ type: 'Button', key })
    expect(btn?.props.variant).toBe('secondary')
    expect(btn?.props.plain).toBeUndefined()
  }
  expect(await ui.find({ type: 'Text', text: /^Last report: READY \(#2\)$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Its conversation is not available here\.$/ })).toBeDefined()
  // The coordinator's card says what it owns and what the run needs of it, where a worker's has its paths and report.
  expect(await ui.find({ type: 'Text', text: /^owns the run · 2 members$/ })).toBeDefined()
  // This run is closed: it needs nothing of the coordinator, and the card says no more.
  expect(await ui.find({ type: 'Text', text: /^(?:nothing needs attention|run paused|\d+ items? to look at|landed · open for follow-ups|waiting for (?:you: \/swarm-approve accept|the user to accept))$/ })).toBeUndefined()
  await ui.unmount()

  // Terminal renders each worker's detail once (no duplicate footer detail) while keeping coordinator's unavailable caption.
  const term = await $.ui.mount({ ...PANE, surface: 'terminal' })
  // A border costs a terminal two rows: there the tabs have no bar. A step that is off is the dimmed button there too.
  expect((await term.find({ type: 'Box', key: 'tab-bar' }))?.props.borderStyle).toBeUndefined()
  expect((await term.find({ type: 'Button', key: 'off-run-next' }))?.props.dimColor).toBe(true)
  await term.press({ key: 'tab-members' })
  expect(await term.findAll({ type: 'Text', text: /^Last report: READY \(#2\)$/ })).toHaveLength(1)
  expect(await term.findAll({ type: 'Text', text: /^Last report: READY \(#3\)$/ })).toHaveLength(1)
  expect(await term.findAll({ type: 'Text', text: /^Its conversation is not available here\.$/ })).toHaveLength(1)
  await term.unmount()
})

test('a writer with no context_cap is stopped at 200k only while the board hands its work over', async ($, on) => {
  const policy: Record<string, string> = { accept: 'coordinator', close: 'user', handover: 'on', auto_handover: 'on' }
  const state = {
    title: 'Default stop',
    policy,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      w: { role: 'worker', id: 'w1', held: 205_000, last_read_seq: 1 },
      u: { role: 'worker', id: 'u1', held: 195_000, last_read_seq: 1 },
    },
  }
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['w', 'u'], text: '@w @u BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  idleHost(on, agent('w1', 'w'), agent('u1', 'u'))
  on('process.run', (_, e) => e.argv[3] === 'attention'
    ? answer(JSON.stringify({ items: [], members: {}, policy, quiet: null }))
    : answer(board(e)))
  const clock = mock.clock(on)
  await drives($)
  const edit = async (agentId: string): Promise<string> => {
    await clock.advance(2000)
    return (await toolCall($, { tool: 'Edit', file_path: '/project/a.ts', old_string: 'a', new_string: 'b', agentId })).deny ?? ''
  }
  expect(await edit('w1')).toMatch(/past the ceiling of 200k.*uncovered listing what you did not reach/s)
  expect(await edit('u1')).toBe('')
  // it still commits what stands, and reports
  expect((await toolCall($, { tool: 'Bash', command: 'git status', agentId: 'w1' })).deny).toBeUndefined()
  policy.context_cap = 'off'
  expect(['off', await edit('w1')]).toEqual(['off', ''])
  policy.context_cap = '350000'
  expect(['350000', await edit('w1')]).toEqual(['350000', ''])
  delete policy.context_cap
  policy.auto_handover = 'off'
  expect(['auto_handover=off', await edit('w1')]).toEqual(['auto_handover=off', ''])
  Object.assign(policy, { handover: 'off', auto_handover: 'on' })
  expect(['handover=off', await edit('w1')]).toEqual(['handover=off', ''])
})

test('a verifier is stopped at 300k whatever context_cap says, told its verdict exit, and keeps the board tool', async ($, on) => {
  const state = {
    title: 'Verifier stop',
    policy: { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator', handover: 'on', context_cap: '120000' },
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      u: { role: 'verifier', id: 'u1', held: 299_999, last_read_seq: 1 },
      v: { role: 'verifier', id: 'v1', held: 300_000, last_read_seq: 1 },
    },
  }
  const { answer, board } = owning(on, {
    stat: () => ({ size: 1, mtimeMs: 1 }),
    board: () => posts({ agent: 'coordinator', to: ['v'], text: '@v BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  idleHost(on, agent('u1', 'u', 'running', 'verifier'), agent('v1', 'v', 'running', 'verifier'))
  const written: string[] = []
  on('process.run', (_, e) => {
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items: [], members: {}, policy: state.policy, quiet: null }))
    if (['handover', 'post', 'verdict'].includes(e.argv[3] ?? '')) {
      written.push(`${e.argv[3]} ${e.argv[4]}`)
      return answer('posted #2 -> @coordinator\n')
    }
    return answer(board(e))
  })
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)

  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'u1' })).deny).toBeUndefined()
  for (const call of [{ tool: 'Read', file_path: '/project/a.ts' }, { tool: 'Bash', command: 'git diff' }]) {
    const deny = (await toolCall($, { ...call, agentId: 'v1' } as never)).deny ?? ''
    expect(deny).toMatch(/dead_ends.*past the ceiling of 300k.*handback true.*fail verdict for each owner.*outcome "blocked".*in unread/s)
    expect(deny).not.toContain('ready action')
  }
  for (const call of [
    { action: 'handover', dead_ends: ['tried x: y failed'] },
    { action: 'post', text: '@coordinator the fixture is stale', ask: false, handback: true },
    { action: 'verdict', outcome: 'fail', candidate: 'c1', rejects: ['w'], findings: [{ cause: 'unit', evidence: 'a.ts:1' }] },
    { action: 'verdict', outcome: 'blocked', candidate: 'c1', text: 'the seam was not reached' },
  ]) expect([call.action, (await toolCall($, { tool: 'mcp__swarm__board', ...call, agentId: 'v1' } as never)).deny]).toEqual([call.action, undefined])
  expect(written).toEqual(['handover v', 'post v', 'verdict v', 'verdict v'])
  expect(String((await toolCall($, { tool: 'Bash', command: 'true' })).context)).toContain('Replace it once its closing verdict is on the board')
})

test('contextCeiling treats writes=0 non-specialist workers as read-only without capLanding instructions', async ($, on) => {
  const state = {
    title: 'RO-Worker',
    policy: {
      wake_on_ready: 'off',
      wake_on_turn_end: 'off',
      wake_on_note: 'off',
      auto_grant: 'off',
      protected: '',
      accept: 'coordinator',
      close: 'coordinator',
      handover: 'on',
      context_cap: '120000',
    },
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      rw: { role: 'worker', writes: '0', id: 'rw1', held: 130_000, last_read_seq: 1 },
    },
  }
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['rw'], text: '@rw BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  idleHost(on, agent('rw1', 'rw'))
  on('process.run', (_, e) => answer(
    e.argv[3] === 'attention'
      ? JSON.stringify({ items: [], members: {}, policy: state.policy, quiet: null })
      : board(e),
  ))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)

  const deny = (await toolCall($, { tool: 'Bash', command: 'git status', agentId: 'rw1' })).deny ?? ''
  expect(deny).toContain('past the ceiling of 120k')
  expect(deny).not.toContain('git rev-parse HEAD')
  expect(deny).not.toContain('Commit only what is consistent')
  expect(deny).not.toContain('You work in the shared checkout: do not commit')
})

test('a call the host starts while its step still streams is judged on what that step holds', async ($, on) => {
  const state = {
    title: 'Crossing',
    policy: { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator', handover: 'on', context_cap: '30000' },
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      w: { role: 'worker', id: 'w1', held: 13_000, last_read_seq: 1 },
    },
  }
  const { answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: ['w'], text: '@w BRIEF' }), roster: () => JSON.stringify(state) })
  idleHost(on, agent('w1', 'w'))
  on('process.run', (_, e) => answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [], members: {}, policy: state.policy, quiet: null }) : board(e)))
  let input = 13_000, isHung = false
  on('turn.step', async function* (_, e) {
    yield { kind: 'text' as const, index: 0, text: 'x' }
    if (isHung) await new Promise(() => undefined)
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: { model: 'm', input_tokens: input, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } }
  })
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  const write = () => toolCall($, { tool: 'Bash', command: 'ls', agentId: 'w1' })
  /** The step's one call, started at its first chunk as the host does, and what became of it. */
  const during = async (index: number) => {
    let call: ReturnType<typeof write> | undefined
    for await (const _ of $.turn.step({ turnId: 'w-turn', index, model: 'm', messageCount: 1, agentId: 'w1' })) call ??= write()
    return (await call)?.deny
  }
  expect(await during(0)).toBeUndefined()
  input = 50_000
  expect(await during(1)).toContain('past the ceiling of 30k')
  // A response that hangs holds no call for good: it is judged on the step before.
  isHung = true
  const steps = $.turn.step({ turnId: 'w-turn', index: 2, model: 'm', messageCount: 1, agentId: 'w1' })
  await steps.next()
  const call = write()
  await clock.advance(5000)
  expect((await call).deny).toContain('past the ceiling of 30k')
})

test('forensic #7: idle wake fires when attention quiet transitions from null to quiet without file edits', async ($, on) => {
  const policy = { wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '', accept: 'coordinator', close: 'coordinator' }
  const state = {
    title: 'Lock idle',
    policy,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
    },
  }
  let quiet: { key: string; waiting_on: string[] } | null = null
  const { seen, answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }),
    roster: () => JSON.stringify(state),
  })
  on('process.run', (_, e) => answer(
    e.argv[3] === 'attention'
      ? JSON.stringify({ items: [], members: {}, policy, quiet })
      : board(e),
  ))
  idleHost(on, agent('a1', 'parser', 'idle'))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  // Poll 1: .verification.lock held -> quiet is null
  await clock.advance(2000)
  expect(seen.commands.filter(c => c.startsWith('event wake ') && c.includes('"trigger":"idle"')).length).toBe(0)
  // Lock releases with no file edit -> Poll 2 & 3 see quiet and fire idle wake
  quiet = { key: '1::', waiting_on: ['all'] }
  await clock.advance(2000)
  await clock.advance(2000)
  expect(seen.commands.filter(c => c.startsWith('event wake ') && c.includes('"trigger":"idle"')).length).toBe(1)
})

test('forensic #13: boardCallsRan immediately syncs ownedRoster on milestone and grant without waiting for poll', async ($, on) => {
  const state = {
    title: 'Milestone Grant',
    paused: 'milestone boundary' as string | undefined,
    paused_by: 'milestone-boundary' as string | undefined,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      wb: { role: 'worker', id: 'wb1', paths: 'src/a.ts', last_read_seq: 1 },
    },
  }
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('agent.list', () => ({ value: [agent('wb1', 'wb')] as never }))
  on('tool.call', (_, e) => {
    const cmd = e.tool === 'Bash' ? String(e.command ?? '') : ''
    if (cmd.includes('milestone --next')) {
      state.paused = undefined
      state.paused_by = undefined
    }
    if (cmd.includes('grant wb')) {
      state.members.wb.paths = 'src/a.ts,src/b.ts'
    }
    return { result: {} }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone --next` })
  expect((await toolCall($, { tool: 'Edit', agentId: 'wb1', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' })).deny).toBeUndefined()
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" grant wb paths=src/a.ts,src/b.ts` })
  expect((await toolCall($, { tool: 'Edit', agentId: 'wb1', file_path: '/project/src/b.ts', old_string: 'a', new_string: 'b' })).deny).toBeUndefined()
})

test('forensic #14 & #17: isOwedRoutine wakes promptly on ceiling/uncovered READY posts and deliver skips milestone_held specialists', async ($, on) => {
  const policy = {
    wake_on_ready: 'off',
    wake_on_turn_end: 'off',
    wake_on_note: 'off',
    auto_grant: 'off',
    protected: '',
    accept: 'coordinator',
    close: 'coordinator',
    handover: 'on',
    context_cap: '120000',
  }
  const state = {
    title: 'Routine & Held',
    policy,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      w1: { role: 'worker', id: 'a1', ceiling: '1', last_read_seq: 1 },
      w2: { role: 'worker', id: 'a2', last_read_seq: 1 },
      designer: { role: 'specialist', profile: 'designer', milestone: 'b', milestone_held: '1', last_read_seq: 0 },
    },
  }
  const { seen, answer, board } = owning(on, {
    board: () => [
      { seq: 1, time: '2026-11-16T14:03:22+0100', agent: 'coordinator', to: ['designer'], text: '@designer BRIEF', ask: false, brief: 'designer' },
      { seq: 2, time: '2026-11-16T14:03:22+0100', agent: 'w1', to: ['coordinator'], kind: 'ready', text: 'READY: part A done', ask: false, uncovered: ['part B'] },
    ].map(post => JSON.stringify(post)).join('\n'),
    roster: () => JSON.stringify(state),
  })
  on('process.run', (_, e) => answer(
    e.argv[3] === 'attention'
      ? JSON.stringify({ items: [], members: { designer: { blocked_on: [] } }, policy, quiet: null })
      : board(e),
  ))
  idleHost(on, agent('a1', 'w1', 'idle'), agent('a2', 'w2'))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  for (let i = 0; i < 6; i++) await clock.advance(2000)
  expect(seen.prompts.length).toBe(1)
  expect(seen.prompts.some(text => text.includes('@designer'))).toBe(false)
})

test('forensic #18: account budget-pause prompt.submit ignores stale sessionEpoch or generation', async ($, on) => {
  const state = {
    title: 'Epoch',
    paused: undefined as string | undefined,
    limits: { budget: '100' },
    members: { coordinator: { role: 'coordinator', last_read_seq: 1 } },
  }
  const submitGate = gate()
  const { seen, answer, board } = owning(on, {
    board: () => '',
    roster: () => JSON.stringify(state),
    submit: () => submitGate.wait(),
  })
  seen.isDeaf = true
  on('process.run', (_, e) => {
    if (e.argv[3] === 'account') {
      state.paused = 'token budget of 100 spent'
      return answer(JSON.stringify({ title: state.title, total: 100, budget: 100, paused: true }))
    }
    return answer(board(e))
  })
  on('tool.call', () => ({ result: {} }))
  const usage = { model: 'sonnet', input_tokens: 100, output_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  for await (const _ of $.turn.step({ turnId: 'c1', index: 0, model: 'sonnet', messageCount: 1 })) { /* no chunks */ }
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer', usage } as never)
  await submitGate.held
  await $.session.end({ sessionId: 's1', reason: 'clear' } as never)
  submitGate.open()
  await Promise.resolve()
  await Promise.resolve()
  expect(seen.toasts.some(t => t.includes('could not be told'))).toBe(false)
})

test('CodeRabbit #3 & #4: session-scoped increment restoration and timeout fallback settled guard', async ($, on) => {
  const state = {
    title: 'BudgetEpoch',
    limits: { budget: '1000000' },
    members: { coordinator: { role: 'coordinator', last_read_seq: 1 } },
  }
  let pendingRosterGate: ReturnType<typeof gate> | undefined
  let skipRosterReads = 0
  let failStateGet = false
  const { answer, board } = owning(on, {
    board: () => '',
    roster: () => JSON.stringify(state),
    hold: path => {
      if (path === `${OWNED}/members.json` && pendingRosterGate) {
        if (skipRosterReads > 0) { skipRosterReads--; return undefined }
        const g = pendingRosterGate
        pendingRosterGate = undefined
        return g.wait()
      }
      return undefined
    },
  })
  on('state.get', (_, e, next) => failStateGet ? { deny: 'state timeout' } : next(e))
  on('process.run', (_, e) => answer(board(e)))
  on('agent.list', () => ({ value: [] }))
  on('tool.call', () => ({ result: { stdout: '' } }))
  const clock = mock.clock(on)
  await settle(clock, $)

  // #3: increment reserved in session 1 must NOT be restored into session 2 after /clear
  await $.prompt.submit({ text: 'raise it by 500k', origin: { kind: 'composer' }, wait: false })
  const rosterGate = gate()
  // Skip the first members.json read (inside bashLimitDenial) and hold the second (after takeIncrements)
  skipRosterReads = 1
  pendingRosterGate = rosterGate
  const session1Raise = toolCall($, {
    tool: 'Bash',
    tool_use_id: 'tu-clear-1',
    command: `python3 /p/board.py "${OWNED}" limit --raise budget=+500000`,
  })
  await rosterGate.held
  // Clear session (bumps sessionEpoch and clears userIncrements), then start a fresh session
  await $.session.end({ sessionId: 's1', reason: 'clear' } as never)
  await drives($)
  rosterGate.open()
  await session1Raise
  // New session must NOT have inherited session 1's +500000 increment
  const session2Deny = await toolCall($, {
    tool: 'mcp__swarm__board',
    action: 'limit',
    options: ['--raise', 'budget=+500000'],
  } as never)
  expect(session2Deny.deny).toContain('the budget is the user\'s to set')

  // #4: when tool.call fails into toolCallFallback after takeIncrements, fallback restores increments for retry
  await $.prompt.submit({ text: 'raise it by 500k', origin: { kind: 'composer' }, wait: false })
  failStateGet = true
  const fallbackResult = await toolCall($, {
    tool: 'Bash',
    tool_use_id: 'tu-fallback-1',
    run_in_background: true,
    command: `python3 /p/board.py "${OWNED}" limit --raise budget=+500000`,
  } as never)
  failStateGet = false
  expect(fallbackResult.deny).toContain('set run limits')
  // Because fallback restored the increment in the same session, a fresh retry succeeds
  const retryResult = await toolCall($, {
    tool: 'mcp__swarm__board',
    action: 'limit',
    options: ['--raise', 'budget=+500000'],
  } as never)
  expect(retryResult.deny).toBeUndefined()
})

test('/swarm-approve tells a landing that failed as that failure, never as approved, and a refused close as not closed', async ($, on) => {
  let refused: { action: string; stdout?: string; stderr: string } | undefined
  const { seen } = await drivenRun($, on, {
    roster: () => ROSTER_STATE,
    report: () => ({ items: [], members: {}, policy: { accept: 'user', close: 'user' }, ready_to_accept: 'c1' }),
    refuse: () => refused,
  })
  const notLanded = 'approved accept c1, but it did not land: verification: the checks failed. The approval stays recorded and the coordinator was told why: it accepts c1 once that is resolved, or brings you a new candidate to approve'
  refused = { action: 'approve', stdout: 'approved accept c1\n', stderr: `${notLanded}\n` }
  await $.command.run({ command: 'swarm-approve', args: 'accept' } as never)
  expect(['accept that did not land', seen.toasts.at(-1)]).toEqual(['accept that did not land', notLanded.replace('approved', 'Approved')])
  refused = { action: 'approve', stderr: 'close is not the user\'s under this run\'s policy\n' }
  await $.command.run({ command: 'swarm-approve', args: 'close' } as never)
  expect(['refused close', seen.toasts.at(-1)]).toEqual(['refused close', 'The run was not closed: close is not the user\'s under this run\'s policy'])
  refused = { action: 'approve', stderr: '' }
  await $.command.run({ command: 'swarm-approve', args: 'close' } as never)
  expect(['close refused with no reason', seen.toasts.at(-1)]).toEqual(['close refused with no reason', 'The run was not closed, and the board gave no reason. Ask the coordinator why.'])
})

test('Resume run is offered only where the board resumes the run; elsewhere it is disabled and the header says what moves the run on', async ($, on) => {
  const paused = { kind: 'paused', member: 'coordinator', seq: 0, text: 'The run is paused: by the board' }
  let roster: Record<string, unknown> = {
    ...ROSTER_STATE, paused: 'milestone m1 accepted', paused_by: 'milestone-boundary', policy: { milestone_compact: 'off' },
    milestones: [{ name: 'm1', scope: 'a', stage: 'accepted', landed: 'abc' }, { name: 'm2', scope: 'b', stage: 'planned' }],
    milestone_boundary: { accepted: 'm1', next: 'm2', record: 'handovers/coordinator-1.json', landed: 'abc' },
  }
  const { clock } = await drivenRun($, on, { roster: () => roster, report: () => ({ items: [paused], members: {} }) })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const steps = async () => ({ resume: Boolean(await ui.find({ key: 'run-pause' })), off: Boolean(await ui.find({ key: 'off-run-pause' })), raise: Boolean(await ui.find({ key: 'run-budget' })), banner: (await ui.find({ key: 'needs-you-resume' }))?.text })
  expect(['boundary', await steps()]).toEqual(['boundary', { resume: false, off: true, raise: false, banner: undefined }])
  expect(['boundary line', Boolean(await ui.find({ type: 'Text', text: /^Milestone m1 landed\. Ask the coordinator to start milestone m2, or type \/swarm:swarm resume in a new session\.$/ }))]).toEqual(['boundary line', true])
  await ui.press({ key: 'tab-attention' })
  expect(['boundary item disabled', Boolean(await ui.find({ key: 'off-attention-resume-run-paused-coordinator-0' }))]).toEqual(['boundary item disabled', true])
  expect(['boundary item enabled', Boolean(await ui.find({ key: 'attention-resume-run-paused-coordinator-0' }))]).toEqual(['boundary item enabled', false])
  roster = { ...ROSTER_STATE, paused: 'milestone m1 budget spent', paused_by: 'milestone-budget', usage: { tokens: { coordinator: 150 } }, milestones: [{ name: 'm1', scope: 'a', stage: 'started', budget: 100, spent_at_start: 0 }] }
  await clock.advance(2000)
  expect(['milestone budget', await steps()]).toEqual(['milestone budget', { resume: false, off: true, raise: false, banner: undefined }])
  expect(['milestone line', Boolean(await ui.find({ type: 'Text', text: /^Milestone m1 spent its token budget\. Type a new budget for it in the chat; the coordinator raises it and resumes\.$/ }))]).toEqual(['milestone line', true])
  roster = { ...ROSTER_STATE, paused: 'token budget of 100 spent', paused_by: 'budget', limits: { budget: '100' }, usage: { tokens: { coordinator: 150 } } }
  await clock.advance(2000)
  expect(['run budget', await steps()]).toEqual(['run budget', { resume: false, off: false, raise: true, banner: '+500k & resume' }])
  roster = { ...ROSTER_STATE, paused: 'the user paused it from the pane', paused_by: 'pause' }
  await clock.advance(2000)
  expect(['plain pause', await steps()]).toEqual(['plain pause', { resume: true, off: false, raise: false, banner: 'Resume run' }])
  await ui.unmount()
})

test('the Attention tab and a refused pane step speak to the person, and an unknown kind keeps the board\'s words', async ($, on) => {
  const items = [
    { kind: 'ignored', member: 'parser', seq: 2, text: '@parser was woken 3 times and has not read its mentions. Run retry parser, or replace it' },
    { kind: 'mystery', member: 'parser', seq: 0, text: 'a kind from a newer board' },
  ]
  const { seen } = await drivenRun($, on, {
    roster: () => ROSTER_STATE,
    report: () => ({ items, members: {} }),
    refuse: () => ({ action: 'retry', stderr: '@parser is not unreachable: run replace parser parser-2 instead\n' }),
  })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-attention' })
  expect(['person\'s sentence', Boolean(await ui.find({ type: 'Text', text: /^@parser was woken several times and has not read its mentions\.$/ }))]).toEqual(['person\'s sentence', true])
  expect(['no coordinator step', Boolean(await ui.find({ type: 'Text', text: /Run retry parser/ }))]).toEqual(['no coordinator step', false])
  expect(['unknown kind', Boolean(await ui.find({ type: 'Text', text: /^a kind from a newer board$/ }))]).toEqual(['unknown kind', true])
  await ui.press({ key: 'attention-retry-ignored-parser-2' })
  expect(['refused retry', seen.toasts.at(-1)]).toEqual(['refused retry', 'The member could not be retried. Ask the coordinator why.'])
  await ui.unmount()
})

test('a run that waits on the person says so in the header and on the coordinator\'s card, not as members waiting', async ($, on) => {
  let report: Record<string, unknown> = { items: [], members: {}, policy: { accept: 'user', close: 'user' }, ready_to_accept: 'c1' }
  // The report is read again when the roster changes: each step renames the run.
  const landed = { candidate: 'c1', commit: null, at: null, final: true }
  let title = 'Demo swarm'
  const { clock } = await drivenRun($, on, { roster: () => ({ ...ROSTER_STATE, title }), report: () => report })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const shows = async (line: RegExp) => Boolean(await ui.find({ type: 'Text', text: line }))
  const head = async () => [(await ui.find({ key: 'run-line' }))?.text, (await ui.find({ key: 'run-next-step' }))?.text]
  // The banner says what the run waits for: the header's own line says neither that again nor how many members rest.
  expect(['accept banner', await shows(/^Next: \/swarm-approve accept$/), await shows(/^Candidate c1$/), ...await head()]).toEqual(['accept banner', true, true, '<1m', undefined])
  await ui.press({ key: 'tab-members' })
  expect(['accept card', Boolean(await ui.find({ type: 'Text', text: /^waiting for you: \/swarm-approve accept$/ }))]).toEqual(['accept card', true])
  report = { items: [], members: {}, policy: { accept: 'user', close: 'user' }, ready_to_accept: null, resting: true, landed }
  title = 'Demo swarm landed'
  await clock.advance(2000)
  expect(await head()).toEqual(['Landed', 'Next: /swarm-approve close, or ask for more'])
  expect(await ui.find({ key: 'needs-you' })).toBeUndefined()
  expect(['rest card', Boolean(await ui.find({ type: 'Text', text: /^landed · open for follow-ups$/ }))]).toEqual(['rest card', true])
  report = { ...report, policy: { accept: 'user', close: 'coordinator' } }
  title = 'Demo swarm landed again'
  await clock.advance(2000)
  expect(await head()).toEqual(['Landed', 'Next: ask the coordinator to close it when done'])
  await ui.unmount()
})

test('the coordinator between turns, a member this session lists no agent of, and one whose agent ended each have a status of their own', async ($, on) => {
  await drivenRun($, on, {
    roster: () => ROSTER_STATE,
    report: () => ({ items: [], members: {} }),
    agents: [agent('a2', 'verifier', 'completed', 'verifier')],
  })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  const status = async (word: string) => Boolean(await ui.find({ type: 'Text', text: new RegExp(`^${word} ·\\s\\d+\\sposts?`) }))
  for (const word of ['idle', 'not in session', 'waiting', 'retired']) expect([word, await status(word)]).toEqual([word, true])
  expect(['coordinator idle, not coordinating', Boolean(await ui.find({ type: 'Text', text: /^coordinating$/ }))]).toEqual(['coordinator idle, not coordinating', false])
  await ui.unmount()
})
