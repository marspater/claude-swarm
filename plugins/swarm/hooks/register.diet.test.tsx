import { expect, mock, test, type Engine } from 'claude-code/testing'
import { gate, OWNED, owning, posts, settle, toolCall, type Draft } from './register.fixtures'

// A run at TOKENS whose board, usage and compaction these tests drive: the coordinator has read the brief, @inv1 is on
// the team, every peek ends with the `next:` line board.py's attention block ends with, and COMPACT stands in for the
// session's own compaction call.
function dietRun(on: Parameters<typeof owning>[0], options: { tokens?: number; window?: number; messages?: () => number | undefined; grown?: () => number; quiet?: boolean; agents?: string; compact?: () => void; usageHold?: () => Promise<void> | undefined } = {}) {
  const state: { title: string; guide?: string; closed?: boolean; policy?: { compact_at?: string; coordinator?: 'agent' | 'session' }; members: {
    coordinator: { role: string; last_read_seq: number }
    inv1: { role: string; profile: string; id: string; last_read_seq: number }
  } } = { title: 'Diet swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    inv1: { role: 'worker', profile: 'investigator', id: 'inv1-1', last_read_seq: 1 },
  } }
  const list: Draft[] = [{ agent: 'coordinator', to: ['inv1'], text: '@inv1 BRIEF' }]
  // The pointer `init` moves, which names the run it made, and its roster alone: a read of the `.swarm` folder itself
  // finds none, as on disk. The long-conversation note reads that run's own policy, not the parent's.
  const { seen, answer, board } = owning(on, {
    board: () => posts(...list), roster: () => JSON.stringify(state), exists: path => path.endsWith('/current'),
    read: path => path.endsWith('/current') ? 'diet' : path === '/project/.swarm/members.json' ? '' : path.endsWith('/references/leading.md') ? state.guide : undefined,
  })
  const usage = { tokens: options.tokens ?? 10_000 }
  // A read the test holds answers once it lets go: the run can change hands while a host call is in flight.
  on('session.usage', async (_, asks) => {
    await options.usageHold?.()
    // the /context breakdown, when the test gives the messages' part: all a compaction can free
    const messages = options.messages?.()
    const breakdown = messages === undefined ? {} : { breakdown: { categories: [{ id: 'system_prompt', tokens: usage.tokens - messages }, { id: 'messages', tokens: messages }] } }
    // GROWN: what a turn that ended while the breakdown was asked for added, seen by that call alone
    const tokens = usage.tokens + (asks.breakdown ? options.grown?.() ?? 0 : 0)
    return { value: { context: { tokens, window: options.window, ...breakdown }, total: { input: 0, output: 0 } } as never }
  })
  const compactions: string[] = []
  on('session.compact', (_, e) => {
    compactions.push(String(e.instructions))
    return (options.compact?.() ?? { messages: [{ role: 'user', text: 'The summary.', toolUses: [] } as never] }) as never
  })
  const stages: { stage: string; why?: string; held?: number; least?: number; floor?: number; failure?: string; stopped?: boolean }[] = []
  const marks: string[] = []
  on('process.run', (_, e) => {
    // `init` prints the folder it made, as the board does: the note reads that run's own policy off its roster.
    if (e.argv[3] === 'init') return answer('/project/.swarm/diet\n')
    if (e.argv[3] === 'attention') {
      return answer(JSON.stringify({ items: [], members: {}, ...(options.quiet ? { quiet: { key: '2::', waiting_on: [] } } : {}) }))
    }
    if (e.argv[3] === 'event' && (e.argv[4] === 'compaction' || e.argv[4] === 'compaction-stalled')) stages.push(JSON.parse(e.argv[5] ?? '{}') as never)
    if (e.argv.includes('--peek')) {
      const page = list.map((post, index) => `* #${index + 1} @${post.agent} -> @coordinator\n  ${post.text}`).slice(state.members.coordinator.last_read_seq)
      return answer(`${page.join('\n')}\nnext: answer the question at #${list.length}\npeeked through=${list.length} new=${page.length} remaining=0\n`)
    }
    if (e.argv.some(arg => arg.startsWith('--through='))) {
      marks.push(e.argv.slice(3).join(' '))
      return answer('')
    }
    return answer(board(e))
  })
  on('agent.list', () => ({ value: [{ id: 'inv1-1', description: '@inv1', type: 'swarm:investigator', status: options.agents ?? 'running' }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  return { seen, clock, state, list, usage, compactions, stages, marks }
}

// Seen 2026-12-22: a run started in a fresh conversation that held 100k before its first word was compacted at 126k
// and came back at 111k. The host's breakdown says what the messages hold, which is all a compaction frees.
const FRESH_MESSAGES = 37_000
const GROWN_MESSAGES = 92_000
test('a first compaction that could free only the little the messages hold is not owed, and is once they hold enough', async ($, on) => {
  let messages = FRESH_MESSAGES
  const run = dietRun(on, { messages: () => messages })
  await settle(run.clock, $)
  run.usage.tokens = 126_000
  await run.clock.advance(2000)
  expect(run.compactions).toEqual([])
  expect(run.stages.at(-1)).toEqual({ stage: 'not-owed', why: 'would free too little', held: 126_000, least: 100_000, floor: 126_000 - FRESH_MESSAGES })
  messages = GROWN_MESSAGES
  run.usage.tokens = 181_000
  await run.clock.advance(2000)
  await run.clock.advance(10)
  expect(run.compactions.length).toBe(1)
})

test('a breakdown counted over a newer context decides nothing: the whole of it is judged at the next poll', async ($, on) => {
  let grown = 34_000
  const run = dietRun(on, { messages: () => FRESH_MESSAGES, grown: () => grown, window: 200_000 })
  await settle(run.clock, $)
  run.usage.tokens = 126_000
  await run.clock.advance(2000)
  // 37k of messages under the gain, but counted over 160k, past the window's cap of 150k: not the figure of 126k
  expect(run.stages.at(-1)).toEqual({ stage: 'not-owed', why: 'the context moved while it was read' })
  expect(run.compactions).toEqual([])
  run.usage.tokens = 160_000
  grown = 0
  await run.clock.advance(2000)
  await run.clock.advance(10)
  expect(run.compactions.length).toBe(1)
})

test('compaction #1: it waits one of the coordinator\'s turns for posts nobody has read, then goes ahead anyway', async ($, on) => {
  const run = dietRun(on)
  await settle(run.clock, $)
  run.usage.tokens = 190_000
  run.list.push({ agent: 'inv1', to: ['coordinator'], text: 'which parser file?', ask: true })
  await run.clock.advance(2000)
  // The posts are unread, so the compaction gives them the next turn rather than compacting them away first.
  expect(run.compactions).toEqual([])
  expect(run.stages.at(-1)).toEqual({ stage: 'not-owed', why: 'posts wait unread', held: 190_000, least: 100_000 })
  // That turn's end is as long as it waits: it compacts then, and says what it was waiting for.
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'held-1' })
  await run.clock.advance(10)
  expect(run.stages.filter(one => one.stage !== 'not-owed')).toEqual([
    { stage: 'owed', why: 'posts wait unread', held: 190_000, least: 100_000 },
    { stage: 'done', route: 'session' },
  ])
  expect(run.compactions.length).toBe(1)
  // Nothing was marked read while it waited: the posts are still there for the turn after the compaction.
  expect(run.marks).toEqual([])
})

test('compaction #2: a page is not carried or marked read while a compaction is owed, so the turn after it reads them fresh', async ($, on) => {
  // The host never settles its compaction: it is owed from the first turn's end and asked, and stays owed.
  const run = dietRun(on, { tokens: 190_000, compact: () => new Promise(() => undefined) })
  await settle(run.clock, $)
  expect(run.compactions.length).toBe(1)
  run.list.push({ agent: 'inv1', to: ['coordinator'], text: 'which parser file?', ask: true })
  await run.clock.advance(2000)
  await run.clock.advance(12_000)  // past the mention grace: the wake is handed over
  const notice = run.seen.prompts.at(-1) ?? ''
  expect(notice).toContain('and you have not read it')
  expect(notice).not.toContain('follow, as your board read prints them')
  expect(run.marks).toEqual([])
})

test('compaction #2b: a host that never settles an ask is asked again, and the third one names the wedge', async ($, on) => {
  // The call never resolves and never rejects: the count where the ask is made is the only word on it having been made.
  const run = dietRun(on, { tokens: 190_000, compact: () => new Promise(() => undefined) })
  await settle(run.clock, $)
  expect(run.compactions.length).toBe(1)
  expect(run.stages.map(line => line.why)).not.toContain('the host never settled the compaction it was asked for')
  // Each ask stands unanswered for the settle window, is dropped, and is made again; the third is no retry but a wedge.
  for (let round = 0; round < 3; round += 1) await run.clock.advance(120_000)
  expect(run.compactions.length).toBeGreaterThanOrEqual(3)
  expect(run.stages.map(line => line.why)).toContain('the host never settled the compaction it was asked for')
})

test('compaction #2c: a refusal the host gave because a turn began is no ask never settled', async ($, on) => {
  // The host refuses only because a coordinator turn began in the meantime: that says nothing of whether it can
  // compact here, so the ask is given back and two such races plus nothing else are no wedge.
  const pending: (() => void)[] = []
  const run = dietRun(on, {
    tokens: 190_000,
    compact: () => new Promise<void>((_, reject) => {
      pending.push(() => reject(new Error('a turn is running')))
    }),
  })
  await settle(run.clock, $)
  expect(pending.length).toBe(1)
  for (let race = 0; race < 2; race += 1) {
    const refuse = pending.at(-1)
    expect(refuse).toBeDefined()
    await $.turn.start({ text: 'coord turn', turnId: `ct-${race}` })
    refuse?.()
    await run.clock.advance(10)
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: `ct-${race}` })
    await run.clock.advance(2000)
  }
  expect(run.stages.map(line => line.why)).not.toContain('the host never settled the compaction it was asked for')
})

test('compaction #2d: a settle window belongs to the ask it was armed for, not to a tries figure a refusal gave back', async ($, on) => {
  // A refusal for a running turn gives its `tries` back, so the next ask carries the number the refused one had. The
  // window the refused ask left behind must not drop that next ask: it belongs to the ask it was armed for.
  const pending: (() => void)[] = []
  const run = dietRun(on, {
    tokens: 190_000,
    compact: () => new Promise<void>((_, reject) => {
      pending.push(() => reject(new Error('a turn is running')))
    }),
  })
  await settle(run.clock, $)
  expect(run.compactions.length).toBe(1)
  await $.turn.start({ text: 'coord turn', turnId: 'ct-0' })
  pending[0]?.()
  await run.clock.advance(10)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'ct-0' })
  await run.clock.advance(2000)
  expect(run.compactions.length).toBe(2)  // asked again at the next idle point
  // The refused ask's window closes at about a minute before the standing ask's: it was answered, so it says nothing
  // about the one still waiting, and nothing is asked again on its account.
  await run.clock.advance(118_000)
  expect(run.compactions.length).toBe(2)
  // The standing ask's own window closes: dropped, and made again. One ask per window, and no wedge from one of them.
  await run.clock.advance(4000)
  expect(run.compactions.length).toBe(3)
  expect(run.stages.map(line => line.why)).not.toContain('the host never settled the compaction it was asked for')
})

test('compaction #2e: a host that refuses every ask answered them all, so it names no wedge', async ($, on) => {
  // Refused, refused, refused: every one of the three asks came back with an answer, which is the opposite of a host
  // that never settles one. The command route follows the third, and `COMPACTION_UNSETTLED` names nothing here.
  const run = dietRun(on, { tokens: 190_000, compact: () => Promise.reject(new Error('not available in this session')) })
  await settle(run.clock, $)
  expect(run.compactions.length).toBeGreaterThanOrEqual(1)
  for (let retry = 0; retry < 3; retry += 1) await run.clock.advance(2000)
  expect(run.compactions.length).toBeGreaterThanOrEqual(3)
  expect(run.stages.map(line => line.why)).not.toContain('the host never settled the compaction it was asked for')
})

test('compaction #3: a carried page names the one decision that is the coordinator\'s, from attention\'s next line', async ($, on) => {
  const run = dietRun(on)
  await settle(run.clock, $)
  run.list.push({ agent: 'inv1', to: ['coordinator'], text: 'which parser file?', ask: true })
  await run.clock.advance(2000)
  await run.clock.advance(12_000)
  const carried = run.seen.prompts.at(-1) ?? ''
  expect(carried).toContain('follow, as your board read prints them')
  expect(carried).toContain('names the one decision that is yours this turn')
  expect(carried).toContain('next: answer the question at #2')
})

test('compaction #4: a failure that may pass never holds the idle wake back for its five minutes', async ($, on) => {
  const run = dietRun(on, { tokens: 190_000, quiet: true, agents: 'completed', compact: () => { throw new Error('not available in a headless (-p / SDK) session') } })
  on('command.run', () => ({ text: '' }))
  await settle(run.clock, $)
  const before = run.seen.prompts.length
  // The session's own call is refused and the /compact command raises no event: `temporary`, cooling for five minutes.
  for (let step = 0; step < 8; step++) await run.clock.advance(1000)
  await run.clock.advance(60_000)  // the /compact command's time limit, then its verdict
  expect(run.stages.findLast(one => one.stage === 'failed')).toMatchObject({ failure: 'temporary', stopped: false })
  // The run is idle throughout, and the idle wake reaches the coordinator inside the cooldown, not after it.
  expect(run.seen.prompts.slice(before).some(text => text.includes('The run is idle'))).toBe(true)
  expect(run.stages.at(-1)).toEqual({ stage: 'not-owed', why: 'a compaction failed a moment ago' })
})

test('the long-conversation note comes before the compaction floor, never at or after it', async ($, on) => {
  // One token under the floor: the note has to be shown here, or it arrives after the compaction it warns about.
  const run = dietRun(on, { tokens: 99_999 })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const made = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py /project/.swarm init "Diet swarm"` })
  expect(made.context?.join(' ')).toContain('already holds about')
  await run.clock.advance(2000)
  expect(run.stages.filter(one => one.stage === 'owed')).toEqual([])
  expect(run.compactions).toEqual([])
})

// A new run gets a coordinator agent by default: the conversation that made it is told to lead it, and is promised no
// compaction, since the board's traffic goes to the agent.
test('a run made with a coordinator agent tells its maker to lead it, and one kept in the conversation does not', async ($, on) => {
  const run = dietRun(on, { tokens: 99_999 })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const init = () => toolCall($, { tool: 'Bash', command: `python3 /p/board.py /project/.swarm init "Diet swarm"` })
  run.state.policy = { coordinator: 'agent' }
  const led = (await init()).context?.join(' ') ?? ''
  expect(led).toContain('You lead it: Read ')
  expect(led).toContain('/skills/swarm/references/leading.md now')
  // Its guide comes with the note where the hooks can read it, and once: a conversation that holds it is not sent it again.
  run.state.guide = '# Leading a run\n\nIts text.'
  expect((await init()).context?.join(' ')).toContain('You lead it by its guide, leading.md, post the charter')
  run.state.guide = 'A second copy.'
  expect((await init()).context?.join(' ')).not.toContain('A second copy.')
  expect(led).not.toContain('already holds about')
  run.state.policy = { coordinator: 'session' }
  expect((await init()).context?.join(' ')).not.toContain('You lead it')
})

test('the long-conversation note follows the threshold the compaction uses, a narrow window included', async ($, on) => {
  // 75% of a 40k window is 30k, so the note comes at 24k and names 30k: never the 100k constant on a model it would
  // compact long before that.
  const run = dietRun(on, { tokens: 25_000, window: 40_000 })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const made = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py /project/.swarm init "Diet swarm"` })
  const note = made.context?.join(' ') ?? ''
  expect(note).toContain('already holds about')
  expect(note).toContain('30k tokens')
  // That is also the floor it compacts at: 25k is under it, so nothing is owed.
  await run.clock.advance(2000)
  expect(run.stages.filter(one => one.stage === 'owed')).toEqual([])
})

test('compaction #5: a run that changes hands during a host call leaves this conversation owing nothing', async ($, on) => {
  let hold: Promise<void> | undefined
  const run = dietRun(on, { tokens: 10_000, usageHold: () => hold })
  await settle(run.clock, $)
  // Over the floor, with a post nobody has read: the ask reads the usage and its clock before it decides anything.
  run.usage.tokens = 190_000
  run.list.push({ agent: 'inv1', to: ['coordinator'], text: 'which parser file?', ask: true })
  let release = () => {}
  hold = new Promise<void>(resolve => { release = resolve })
  void run.clock.advance(2000)
  // The run closes while that answer is in flight; the next poll reads it and this conversation lets the run go.
  run.state.closed = true
  run.state.members.coordinator.last_read_seq = run.list.length
  await run.clock.advance(2000)
  release()
  await run.clock.advance(10)
  // Nothing is published for a run this conversation no longer holds, and no decision of the ask sees it as owned.
  expect(run.compactions).toEqual([])
  expect(run.stages.filter(one => one.stage === 'owed')).toEqual([])
  expect(run.stages.length).toBeGreaterThan(0)
  expect(run.stages.every(one => one.stage === 'not-owed')).toBe(true)
})

test('the long-conversation note follows the run\'s own compact_at, not the default floor', async ($, on) => {
  // compact_at=50000 lowers the threshold, and the note is four fifths of that threshold: it comes at 40k, where the
  // default 100k floor would have kept it until 80k.
  const run = dietRun(on, { tokens: 41_000 })
  run.state.policy = { compact_at: '50000' }
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const made = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py /project/.swarm init "Diet swarm" compact_at=50000` })
  const note = made.context?.join(' ') ?? ''
  expect(note).toContain('already holds about')
  expect(note).toContain('50k tokens')
  // Under the default floor the same conversation is nowhere near the note's threshold: the diet tests above cover it.
  expect(run.stages.filter(one => one.stage === 'owed')).toEqual([])
})

test('the deferral cap ends on its own: a compaction held for a pass goes ahead a minute later', async ($, on) => {
  const run = dietRun(on)
  await settle(run.clock, $)
  run.usage.tokens = 190_000
  run.list.push({ agent: 'inv1', to: ['coordinator'], text: 'which parser file?', ask: true })
  await run.clock.advance(2000)
  // The unread post is the next turn's own read, so the compaction gives that turn the first chance...
  expect(run.compactions).toEqual([])
  expect(run.stages.at(-1)).toMatchObject({ stage: 'not-owed', why: 'posts wait unread' })
  // ...and a minute with no turn end is the cap's other arm: it goes ahead anyway, so no unread post wedges it for ever.
  await run.clock.advance(61_000)
  expect(run.compactions.length).toBeGreaterThan(0)
  expect(run.stages.some(one => one.stage === 'owed')).toBe(true)
})

// A diet run whose coordinator's turns read the context they are given: TURN runs one of a step per figure in HELD, each
// read from the cache but for its last 2k, and ends it with the host naming the last. The session's own compaction call
// is refused, as seen live, so a compaction Swarm owes runs as the /compact command, unless DIRECT has the host accept it.
// COMPACT raises the event that command, the user's own /compact or the host's auto compaction raises; SKIP has the host
// skip it.
async function floorRun($: Engine, on: Parameters<typeof owning>[0], options: { window?: number; skip?: string; direct?: boolean } = {}) {
  let isRaised = false
  // DURING runs inside the session's own call, before the host answers it.
  const host: { during?: () => Promise<void> } = {}
  const answered = async (during: () => Promise<void>) => {
    await during()
    return { messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] }
  }
  const run = dietRun(on, { window: options.window ?? 1_000_000, compact: () => {
    if (!isRaised && !options.direct) throw new Error('not available in a headless (-p / SDK) session')
    if (!isRaised && host.during) return answered(host.during)
    return options.skip === undefined ? undefined : { skip: options.skip }
  } })
  const compact = async (event: { trigger: string; agentId?: string }) => {
    isRaised = true
    await $.session.compact({ ...event, messages: [{ role: 'user', text: 'Plan.', toolUses: [] }] } as never)
    isRaised = false
  }
  on('command.run', async (_, e) => {
    if (e.command === 'compact') await compact({ trigger: 'manual' })
    return { text: '' }
  })
  let usage = { input_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn' as const, usage: { model: 'm', output_tokens: 10, ...usage } }
  })
  let turns = 0
  const turn = async (held: number[], cached = true) => {
    const turnId = `floor-${++turns}`
    await $.turn.start({ text: 'coord turn', turnId })
    for (const [index, tokens] of held.entries()) {
      const wrote = cached ? Math.min(tokens, 2000) : tokens
      usage = { input_tokens: 0, cache_creation_input_tokens: wrote, cache_read_input_tokens: tokens - wrote }
      for await (const _ of $.turn.step({ turnId, index, model: 'm', messageCount: 1 })) { /* no chunks */ }
      run.usage.tokens = tokens
    }
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId })
    await run.clock.advance(10)
    // the first one waits for the session's own call to be refused three times, a second apart
    for (let retry = 0; retry < 3 && run.stages.at(-1)?.stage === 'owed'; retry += 1) await run.clock.advance(1000)
  }
  const done = () => run.stages.filter(one => one.stage === 'done').length
  const owed = () => run.stages.filter(one => one.stage === 'owed')
  await settle(run.clock, $)
  return { ...run, host, turn, compact, owed, done }
}

test('a conversation compacted once is compacted again only when it has grown 60k past its floor', async ($, on) => {
  const run = await floorRun($, on)
  await run.turn([120_000])
  expect(run.owed()).toEqual([{ stage: 'owed', held: 120_000, least: 100_000 }])
  await run.turn([110_000, 112_000])
  expect(run.stages.at(-1)).toEqual({ stage: 'not-owed', why: 'would free too little', held: 112_000, least: 100_000, floor: 110_000 })
  await run.turn([145_000])
  expect(run.done()).toBe(1)
  await run.turn([171_000])
  expect(run.owed().slice(1)).toEqual([{ stage: 'owed', held: 171_000, least: 100_000, floor: 110_000 }])
  expect(run.done()).toBe(2)
})

test('a compaction Swarm did not ask for is logged as the host\'s, and its own as its own', async ($, on) => {
  const run = await floorRun($, on)
  const hosted = () => run.stages.filter(one => one.stage === 'host')
  await run.turn([120_000])
  expect([run.done(), hosted().length]).toEqual([1, 0])
  // Seen live: the user's /compact, 196k to 119k, in a run whose report said the conversation was never compacted.
  await run.compact({ trigger: 'manual' })
  await run.clock.advance(1)
  expect(hosted()).toEqual([{ stage: 'host', trigger: 'manual' }])
  await run.compact({ trigger: 'auto' })
  await run.compact({ trigger: 'precompute' })  // prepared, and nothing replaced yet
  await run.compact({ trigger: 'manual', agentId: 'inv1-1' })  // a member's own conversation
  await run.clock.advance(1)
  expect(hosted().map(one => (one as { trigger?: string }).trigger)).toEqual(['manual', 'auto'])
})

test('the event of the compaction Swarm itself asked the session for is not logged as the host\'s', async ($, on) => {
  const run = await floorRun($, on, { direct: true })
  run.host.during = () => run.compact({ trigger: 'plugin' })
  await run.turn([120_000])
  expect(run.stages.map(one => one.stage).filter(stage => stage === 'done' || stage === 'host')).toEqual(['done'])
})

test('a compaction the host skipped is not logged as one', async ($, on) => {
  const run = await floorRun($, on, { skip: 'too short' })
  await run.compact({ trigger: 'manual' })
  await run.clock.advance(1)
  expect(run.stages.filter(one => one.stage === 'host')).toEqual([])
})

test('a compaction the session\'s own call makes has the next step measure the floor', async ($, on) => {
  const run = await floorRun($, on, { direct: true })
  await run.turn([120_000])
  expect(run.stages.at(-1)).toEqual({ stage: 'done', route: 'session' })
  await run.turn([110_000, 112_000])
  expect(run.stages.at(-1)).toEqual({ stage: 'not-owed', why: 'would free too little', held: 112_000, least: 100_000, floor: 110_000 })
  expect(run.done()).toBe(1)
})

test('a host that raises the event inside the session\'s own call has the floor measured once, by the step that followed the event', async ($, on) => {
  const run = await floorRun($, on, { direct: true })
  const answer = gate()
  run.host.during = async () => {
    await run.compact({ trigger: 'auto' })
    await answer.wait()
  }
  await run.turn([120_000])
  await answer.held
  await run.turn([110_000])
  answer.open()
  await run.clock.advance(0)
  await run.turn([130_000, 131_000])
  expect(run.stages.at(-1)).toMatchObject({ why: 'would free too little', held: 131_000, floor: 110_000 })
})

test('a compaction the session\'s own call has skipped sets no floor', async ($, on) => {
  const run = await floorRun($, on, { direct: true, skip: 'not now' })
  await run.turn([120_000])
  expect(run.stages.at(-1)).toEqual({ stage: 'skipped', route: 'session', why: 'not now' })
  await run.turn([110_000, 112_000])
  expect(run.owed().slice(1)).toEqual([{ stage: 'owed', held: 112_000, least: 100_000 }])
})

test('75% of a narrow window compacts a conversation that has not grown 60k past its floor', async ($, on) => {
  const run = await floorRun($, on, { window: 200_000 })
  await run.turn([120_000])
  await run.turn([115_000, 149_999])
  expect(run.done()).toBe(1)
  await run.turn([150_000])
  expect(run.owed().slice(1)).toEqual([{ stage: 'owed', held: 150_000, least: 100_000, floor: 115_000 }])
})

test('a window the host names as 0 is no cap: the floor still holds a compaction back', async ($, on) => {
  const run = await floorRun($, on, { window: 0 })
  await run.turn([120_000])
  await run.turn([110_000, 112_000])
  expect(run.stages.at(-1)).toMatchObject({ why: 'would free too little', held: 112_000, least: 100_000, floor: 110_000 })
  expect(run.done()).toBe(1)
})

for (const [name, event, skip, floor] of [
  ['a manual /compact', { trigger: 'manual' }, false, 110_000],
  ['the host\'s auto compaction', { trigger: 'auto' }, false, 110_000],
  ['a skipped compaction', { trigger: 'manual' }, true, undefined],
  ['a member\'s own compaction', { trigger: 'auto', agentId: 'inv1-1' }, false, undefined],
  ['a precompute', { trigger: 'precompute' }, false, undefined],
] as const) test(`${name} ${floor ? 'has the next step measure the floor' : 'sets no floor'}`, async ($, on) => {
  const run = await floorRun($, on, skip ? { skip: 'not now' } : {})
  await run.compact(event)
  await run.turn([110_000, 112_000])
  expect(run.owed()).toEqual(floor ? [] : [{ stage: 'owed', held: 112_000, least: 100_000 }])
  if (floor) expect(run.stages.at(-1)).toMatchObject({ why: 'would free too little', floor })
})

test('a step that reports no context measures no floor: the next one does', async ($, on) => {
  const run = await floorRun($, on)
  await run.compact({ trigger: 'manual' })
  await run.turn([0, 110_000, 112_000])
  expect(run.owed()).toEqual([])
  expect(run.stages.at(-1)).toMatchObject({ why: 'would free too little', floor: 110_000 })
})

test('a later step that holds less lowers the floor, and one that holds more leaves it', async ($, on) => {
  const run = await floorRun($, on)
  await run.compact({ trigger: 'manual' })
  await run.turn([110_000, 0, 101_000, 105_000])
  expect(run.stages.at(-1)).toMatchObject({ why: 'would free too little', floor: 101_000 })
  await run.turn([161_000])
  expect(run.owed()).toEqual([{ stage: 'owed', held: 161_000, least: 100_000, floor: 101_000 }])
})

for (const [name, cached] of [['warm', true], ['cold', false]] as const) test(`a ${name} first step after a compaction records the same floor`, async ($, on) => {
  const run = await floorRun($, on)
  await run.compact({ trigger: 'manual' })
  await run.turn([110_000], cached)
  expect(run.stages.at(-1)).toMatchObject({ why: 'would free too little', floor: 110_000 })
})

for (const isMeasured of [true, false]) test(`a new session forgets a floor ${isMeasured ? 'measured' : 'still to be measured'} in the last one`, async ($, on) => {
  const run = await floorRun($, on)
  await run.compact({ trigger: 'manual' })
  if (isMeasured) await run.turn([110_000])
  expect(run.owed()).toEqual([])
  run.usage.tokens = 10_000
  await settle(run.clock, $)
  await run.turn([110_000, 112_000])
  expect(run.owed()).toEqual([{ stage: 'owed', held: 112_000, least: 100_000 }])
})

test('the floor is the conversation\'s, so it outlives the run it was measured in', async ($, on) => {
  const run = await floorRun($, on)
  await run.compact({ trigger: 'manual' })
  await run.turn([110_000])
  run.state.closed = true
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" close` })
  run.state.closed = false
  const next = '/project/.swarm/next-20261116-111111'
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${next}" read coordinator` })
  await run.clock.advance(2000)
  expect(run.seen.restore).toBe(next)
  await run.turn([112_000])
  expect(run.owed()).toEqual([])
  expect(run.stages.at(-1)).toEqual({ stage: 'not-owed', why: 'would free too little', held: 112_000, least: 100_000, floor: 110_000 })
})

test('a compaction that would free too little ends the wait for unread posts: the next one owed waits its own turn', async ($, on) => {
  const run = await floorRun($, on)
  await run.compact({ trigger: 'manual' })
  await run.turn([110_000])
  run.list.push({ agent: 'inv1', to: ['coordinator'], text: 'which parser file?', ask: true })
  await run.clock.advance(2000)
  await run.turn([171_000])
  expect(run.stages.at(-1)).toMatchObject({ stage: 'not-owed', why: 'posts wait unread' })
  await run.compact({ trigger: 'manual' })
  await run.turn([110_000, 112_000])
  expect(run.stages.at(-1)).toMatchObject({ stage: 'not-owed', why: 'would free too little' })
  await run.turn([171_000])
  expect(run.stages.at(-1)).toMatchObject({ stage: 'not-owed', why: 'posts wait unread' })
  expect(run.owed()).toEqual([])
})

test('the turns of a recorded 16-turn run compact four times, not after nearly every one', async ($, on) => {
  const run = await floorRun($, on)
  let held = 145_007
  const compactedAfter: number[] = []
  for (const [index, added] of [24104, 7661, 20314, 1605, 52755, 22919, 15075, 14296, 31410, 5692, 44637, 11872, 9386, 6776, 11961, 6106].entries()) {
    const before = run.done()
    await run.turn([held, held + added])
    held += added
    if (run.done() === before) continue
    compactedAfter.push(index + 1)
    held = 110_000
  }
  expect(compactedAfter).toEqual([1, 5, 9, 12])
})
