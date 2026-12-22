import { expect, mock, test, type Engine } from 'claude-code/testing'
import { OWNED, owning, posts, settle, toolCall, type On } from './register.fixtures'

// A /swarm-kill while the skill's reference files are being read: the load that began before the kill belongs to the
// conversation the kill closed. The epoch alone cannot tell, since a kill changes no epoch — so the load passed an
// epoch-only check, invoked Swarm again and cleared `killedRun` (CodeRabbit, 2026-12-20). Captured with the epoch, the
// dismissal generation now ends that load with the run it killed: Swarm's tools and agents are not offered again, and
// the skill's text stays away until a new /swarm:swarm.
test('a /swarm-kill during the reference load leaves Swarm unoffered and the skill away until a new run', async ($, on) => {
  const state: Record<string, unknown> = { title: 'Kill swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  let release!: () => void
  const held = new Promise<void>(resolve => { release = resolve })
  const { seen, answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }),
    roster: () => JSON.stringify(state),
    read: path => path.includes('/skills/swarm/references/') ? '# A reference\n\nIts text.' : undefined,
    hold: path => path.includes('/skills/swarm/references/') ? held : undefined,
  })
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'kill') return answer(board(e))
    board(e)
    state.closed = true
    for (const member of Object.values(state.members as Record<string, Record<string, string>>)) if (member.role !== 'coordinator') member.killed = '1'
    return answer('killed: 1 member(s) retired, run closed\n@alice alice-1\n')
  })
  on('agent.list', () => ({ value: [] as never }))
  on('tool.call', () => ({ result: {} }))
  on('session.compact', () => ({ messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] as never }))
  on('command.run', () => ({ text: '' }))
  on('skill.prompt', (_, e) => ({ text: e.text }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  await clock.advance(2000)
  const run = (command: string, args: string) => $.command.run({ command, args, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })

  // The typed /swarm:swarm is loading its references when the kill lands.
  const loading = run('swarm', 'do the thing')
  await clock.advance(10)
  const killed = await run('swarm-kill', 'the user changed course')
  expect(killed.text).toContain('1 member(s) retired')
  release()
  await loading
  // The load that began before the kill binds nothing, and the conversation keeps the skill away.
  expect(seen.commands.filter(command => command.startsWith('bind ')).length).toBe(1)
  expect((await $.skill.prompt({ skill: 'swarm', text: 'FULL SKILL', pluginName: 'swarm' })).text).toContain('ended with /swarm-kill')
})

// CodeRabbit, 2026-12-20: the pending load's own check ran before its await, so a kill that landed while the references
// were read still let that request return the whole skill, into the conversation Swarm had already left.
test('a skill load the kill interrupted while its references were read returns none of the skill', async ($, on) => {
  const state: { title: string; closed?: boolean; members: Record<string, Record<string, string | number>> } = { title: 'Kill swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  let release!: () => void
  const held = new Promise<void>(resolve => { release = resolve })
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }),
    roster: () => JSON.stringify(state),
    read: path => path.includes('/skills/swarm/references/') ? '# A reference\n\nIts text.' : undefined,
    hold: path => path.includes('/skills/swarm/references/') ? held : undefined,
  })
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'kill') return answer(board(e))
    board(e)
    state.closed = true
    for (const member of Object.values(state.members)) if (member.role !== 'coordinator') member.killed = '1'
    return answer('killed: 1 member(s) retired, run closed\n@alice alice-1\n')
  })
  on('agent.list', () => ({ value: [] as never }))
  on('tool.call', () => ({ result: {} }))
  on('session.compact', () => ({ messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] as never }))
  on('command.run', () => ({ text: '' }))
  on('skill.prompt', (_, e) => ({ text: e.text }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  await clock.advance(2000)
  const run = (command: string, args: string) => $.command.run({ command, args, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })

  // The user's skill load is reading its five references when the kill lands.
  const loading = $.skill.prompt({ skill: 'swarm', text: 'FULL SKILL', pluginName: 'swarm' })
  await clock.advance(10)
  const killed = await run('swarm-kill', 'the user changed course')
  expect(killed.text).toContain('1 member(s) retired')
  release()
  const answered = await loading
  // The conversation the skill was asked for is gone: the request gets the note, not the skill it was holding.
  expect(answered.text).toContain('no longer here')
  expect(answered.text).not.toContain('FULL SKILL')
})

// A run whose first wake, alice's READY, has carried verification's reference: CARRIED lists the wakes that did, READY
// posts another of hers and lets it wake the coordinator. HOST.isSkipped has the host skip a compaction.
async function marksRun($: Engine, on: On) {
  const list: ({ agent: string; to: string[]; text: string } & Record<string, unknown>)[] = [
    { agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' },
    { agent: 'alice', to: ['coordinator'], text: 'READY\nalice done', kind: 'ready', owes_prepare: true },
  ]
  const state = { title: 'Marks swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'a1', last_read_seq: 1 },
  } }
  const { seen, answer, board } = owning(on, {
    board: () => posts(...list), roster: () => JSON.stringify(state),
    // A reference file per phase, so the wake that carries one is told from the others.
    read: path => {
      const phase = /references\/(\w+)\.md$/.exec(path)?.[1]
      return phase ? `# ${phase} reference\n\nIts text.` : undefined
    },
  })
  on('process.run', (_, e) => answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [], members: {} }) : board(e)))
  on('agent.list', () => ({ value: [{ id: 'a1', description: '@alice', type: 'swarm:worker', status: 'completed' }] as never }))
  on('tool.call', () => ({ result: {} }))
  on('command.run', () => ({ text: '' }))
  const host = { isSkipped: true, tokens: 10_000, compactions: 0 }
  on('session.usage', () => ({ value: { context: { tokens: host.tokens }, total: { input: 0, output: 0 } } as never }))
  on('session.compact', () => ++host.compactions && host.isSkipped
    ? { skip: 'nothing to compact' }
    : { messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] as never })
  const clock = mock.clock(on)
  await settle(clock, $)
  // The typed command reads the five references into this conversation, as its load does.
  await $.command.run({ command: 'swarm:swarm', args: 'fix the parser', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  const carried = () => seen.prompts.filter(text => text.includes('read references/verification.md no more'))
  const wakes = seen.prompts.length
  const ready = async () => {
    const before = seen.prompts.length
    list.push({ agent: 'alice', to: ['coordinator'], text: 'READY\nalice again', kind: 'ready', owes_prepare: true })
    await clock.advance(12_000)
    expect(seen.prompts.length).toBeGreaterThan(before)
  }
  const readAll = () => { state.members.coordinator.last_read_seq = list.length }
  await clock.advance(12_000)
  // The wake that opens verification carries its reference once.
  expect(seen.prompts.length).toBeGreaterThan(wakes)
  expect(carried()).toHaveLength(1)
  return { host, clock, carried, ready, readAll }
}

test('a compaction the host skipped leaves the phase marks alone, and one that happened owes them again', async ($, on) => {
  const { host, carried, ready } = await marksRun($, on)
  const compact = () => $.session.compact({ trigger: 'manual', messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] } as never)
  // A compaction the host skipped: the references are still in the conversation, their marks with them, so a later wake
  // carries no second copy.
  await compact()
  await ready()
  expect(carried()).toHaveLength(1)
  // One that happened replaced the text with its summary: each phase is owed its reference again.
  host.isSkipped = false
  await compact()
  await ready()
  expect(carried()).toHaveLength(2)
})

for (const isSkipped of [false, true]) test(`a compaction the session's own call ${isSkipped ? 'has skipped leaves the phase marks alone' : 'makes owes the phases their references again'}`, async ($, on) => {
  const { host, clock, carried, ready, readAll } = await marksRun($, on)
  host.isSkipped = isSkipped
  host.tokens = 190_000
  readAll()
  await clock.advance(2000)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'heavy' })
  await clock.advance(10)
  expect(host.compactions).toBe(1)
  await ready()
  expect(carried()).toHaveLength(isSkipped ? 1 : 2)
})
