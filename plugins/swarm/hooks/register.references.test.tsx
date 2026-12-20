import { expect, mock, test } from 'claude-code/testing'
import { OWNED, owning, posts, toolCall } from './register.fixtures'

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
