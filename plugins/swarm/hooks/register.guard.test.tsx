import type { McpToolInputs } from 'claude-code'
import { expect, mock, test, type Engine } from 'claude-code/testing'
import { actsAsAnother, fallbackBashDenial } from './guard'
import { RESTART_AT } from './lease'
import { BOARD, EVERY_WAKE, OLD_RUN, OWNED, PANE, REFUSED, ROSTER, agent, drives, idleHost, served, swarmOf, projectHost, auditEngine, framedHandBack, gate, handedBack, killCommand, killable, LEAD_GUIDE, ledRun, lsFiles, owning, plainHandBack, posts, quietRun, settle, sharedWriter, strangerTo, swarmCommand, toolCall, type On, type ToolInput, type Draft } from './register.fixtures'

// The run-folder guard reads the run path as the member typed it: what the shell would expand is refused by name, what a
// quote or an escape makes literal is the folder's own name, and `$PWD` is the session's own folder only while nothing
// on the line rebinds it.
test('CR4899284388/4899284396/4899284404: the run-folder guard reads typed paths, not decoded ones, and a $PWD it can trust', () => {
  const RUN = '/project/.swarm/demo-20261116-101010'
  const alice = { role: 'worker', id: 'alice-1', last_read_seq: 1 }
  const denyFor = (command: string, dir: string | string[], cwd?: string): string | undefined =>
    actsAsAnother(command, 'alice', alice, dir, cwd)
  // A $PWD the line itself rebinds is the line's, not the session's: the run folder it resolves to is another one.
  for (const rebound of ['PWD=/other; python3 /p/board.py "$PWD/.swarm/demo-20261116-101010" show',
                         'export PWD=/other; python3 /p/board.py "$PWD/.swarm/demo-20261116-101010" show',
                         'PWD=/other python3 /p/board.py "$PWD/.swarm/demo-20261116-101010" show',
                         'unset PWD; python3 /p/board.py "$PWD/.swarm/demo-20261116-101010" show']) {
    expect([rebound, denyFor(rebound, RUN, '/project') !== undefined]).toEqual([rebound, true])
  }
  // The unchanged one still is, in both spellings and inside the quotes a shell needs for no other reason.
  expect(denyFor('python3 /p/board.py "$PWD/.swarm/demo-20261116-101010" show', RUN, '/project')).toBeUndefined()
  expect(denyFor('python3 /p/board.py ${PWD}/.swarm/demo-20261116-101010 show', RUN, '/project')).toBeUndefined()
  // A run folder whose name holds a metacharacter is its own name when quoted, and a glob when it is not.
  const BRACKETS = '/repo/[work]/.swarm/demo-20261116-101010'
  expect(denyFor('python3 /p/board.py "/repo/[work]/.swarm/demo-20261116-101010" show', BRACKETS, '/repo')).toBeUndefined()
  expect(denyFor("python3 /p/board.py '/repo/[work]/.swarm/demo-20261116-101010' show", BRACKETS, '/repo')).toBeUndefined()
  expect(denyFor('python3 /p/board.py /repo/[work]/.swarm/demo-20261116-101010 show', BRACKETS, '/repo')).toContain('cannot be read')
  expect(denyFor('python3 /p/board.py /repo/*/.swarm/demo-20261116-101010 show', BRACKETS, '/repo')).toContain('cannot be read')
  // And the session's own folder is trusted, metacharacters and all: only what the member typed is read for syntax.
  expect(denyFor('python3 /p/board.py "$PWD/.swarm/demo-20261116-101010" show', BRACKETS, '/repo/[work]')).toBeUndefined()
  // The $PWD form is recommended only where it would resolve: with no folder known, or one a cd may have moved.
  const unknown = denyFor('python3 /p/board.py "$B/.swarm/x" show', RUN)
  expect([unknown?.includes('$PWD/<path>'), unknown?.includes('cannot be read')]).toEqual([false, true])
  const moved = denyFor('cd /elsewhere && python3 /p/board.py "$B/.swarm/x" show', RUN, '/project')
  expect([moved?.includes('$PWD/<path>'), moved?.includes('cannot be read')]).toEqual([false, true])
  const known = denyFor('python3 /p/board.py "$B/.swarm/x" show', RUN, '/project')
  expect(known).toContain("or as $PWD/<path> from the shell's own folder")
})

test('F5: Show earlier in a member conversation still works after a poll', async ($, on) => {
  served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on, agent('a1', 'parser'))
  on('ui.view', () => ({ value: { deny: 'no main view here' } }))
  const said = Array.from({ length: 30 }, (_, i) => ({ role: 'assistant', text: `step ${i} ${'word '.repeat(60)}`, toolUses: [] }))
  on('session.messages', () => ({ value: said as never }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'view-parser' })
  // two polls read the same rows again: what is drawn is still what is open
  await clock.advance(4000)
  const before = (await ui.findAll({ type: 'Markdown' })).length
  expect(before).toBeLessThan(30)
  await ui.press({ key: 'talk-earlier' })
  expect((await ui.findAll({ type: 'Markdown' })).length).toBe(before + 6)
  await clock.advance(2000)
  await ui.press({ key: 'talk-earlier' })
  expect((await ui.findAll({ type: 'Markdown' })).length).toBe(before + 12)
  await ui.unmount()
})

test('F6: a run folder that is deleted takes its pause and its retired members with it', async ($, on) => {
  let isGone = false
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['parser'], text: '@parser BRIEF' }),
    roster: () => {
      if (isGone) throw new Error('ENOENT')
      return JSON.stringify({ title: 'Doomed', paused: 'awaiting the user', members: {
        coordinator: { role: 'coordinator', last_read_seq: 1 },
        parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
        old: { role: 'worker', id: 'a0', killed: '1', last_read_seq: 1 },
      } })
    },
  })
  idleHost(on, agent('a1', 'parser'), agent('a0', 'old'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const read = async (agentId: string) => (await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId } as never)).deny
  expect(await read('a1')).toContain('paused (awaiting the user)')
  expect(await read('a0')).toContain('has been retired')
  isGone = true
  await clock.advance(2000)
  expect(await read('a1')).toBeUndefined()
  expect(await read('a0')).toBeUndefined()
})

test('F24: the Board filter finds @all and group posts, and a kind is a whole word', async ($, on) => {
  const roster = JSON.stringify({ title: 'Demo swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 9 },
    parser: { role: 'worker', id: 'a1', group: 'backend', last_read_seq: 9 },
    lexer: { role: 'worker', id: 'a2', group: 'backend', last_read_seq: 9 },
    verifier: { role: 'verifier', id: 'a3', last_read_seq: 9 },
  } })
  const lines = posts(
    { agent: 'coordinator', to: ['parser', 'lexer', 'verifier'], text: '@all stand by for the plan' },
    { agent: 'coordinator', to: ['parser', 'lexer'], text: '@backend the schema changed' },
    { agent: 'verifier', to: ['parser'], text: '@parser NOT PASSED: an extra line fails' },
    { agent: 'parser', to: ['coordinator'], text: '@coordinator a note that says `@all` in code' },
    { agent: 'lexer', to: ['lexer'], text: 'a note to self' },
  )
  served(on, { board: () => lines, roster: () => roster })
  on('tool.call', () => ({ result: {} }))
  // the coordinator and @parser stand by while @lexer works
  on('agent.list', () => ({ value: [agent('a1', 'parser', 'completed'), agent('a2', 'lexer'), agent('a3', 'verifier', 'running', 'verifier')] as never }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't', reason: 'answer' })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  for (const [filter, matches] of [['@all', 1], ['to:@all', 1], ['to:all', 1], ['@backend', 1], ['to:backend', 1], ['to:parser', 3], ['not passed', 1], ['not passedx', 0], ['kind:not-passed extra', 1]] as const) {
    await ui.input({ key: 'board-search', text: filter })
    expect(await ui.find({ type: 'Button', text: `Clear filter (${matches} of 5)` }), filter).toBeDefined()
  }
  await ui.unmount()
  // the terminal's list of the graph: an idle coordinator is never hidden, and nobody addresses itself
  const term = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await term.press({ key: 'tab-graph' })
  expect(await term.find({ type: 'Text', text: /@lexer → @lexer/ })).toBeUndefined()
  expect(await term.find({ type: 'Text', text: /@coordinator → @all/ })).toBeDefined()
  await term.press({ key: 'hide-inactive' })
  expect(await term.find({ type: 'Text', text: /@coordinator → @all/ })).toBeDefined()
  expect(await term.find({ type: 'Text', text: /@verifier → @parser/ })).toBeUndefined()
  await term.unmount()
})

test('a run made inside a command substitution takes the place of the closed run this conversation drove', async ($, on) => {
  let isClosed = false
  // The pointer names the run this conversation drove until a command's init moves it to the new one.
  const OLD = 'demo-20261116-101010'
  let pointer = OLD
  let isMaking = false
  let isPointerUnread = false
  const { seen } = served(on, {
    exists: true,
    board: () => posts({ agent: 'coordinator', to: [], text: 'done' }),
    read: path => {
      if (path !== '/project/.swarm/current') return undefined
      if (isPointerUnread) throw new Error('EIO')
      return `${pointer}\n`
    },
    roster: () => JSON.stringify({ title: 'Demo swarm', closed: isClosed, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }),
  })
  on('agent.list', () => ({ value: [] }))
  let printed = ''
  on('tool.call', () => {
    isPointerUnread = false
    if (isMaking) pointer = 'next-20261117-101010'
    return { result: { stdout: printed, stderr: '' } }
  })
  mock.clock(on)
  await drives($)
  expect(seen.restore).toBe(OWNED)
  // text that only mentions an init, in a quoted string or a heredoc, makes no run
  const noted = await toolCall($, { tool: 'Bash', command: `cat <<'EOF'\nR=$(python3 /p/board.py /project/.swarm/next init "Next")\nEOF\necho 'board.py x init y'` })
  expect(noted.context ?? []).toEqual([])
  // a script held in a variable is an init once the command printed the run folder the pointer names
  printed = '/p/board.py\n/Project/.swarm/next-20261117-101010\n'
  isMaking = true
  const held = await toolCall($, { tool: 'Bash', command: 'S=/p/board.py; ls $S && python3 $S /project/.swarm/next init "Next"' })
  expect(held.context?.join(' ')).toContain('A run was made')
  expect(seen.restore).toBe(OWNED)
  // text that prints the same words and the folder runs no init
  const faked = await toolCall($, { tool: 'Bash', command: `printf '%s\\n' 'S=/p/board.py; python3 $S x init y' /project/.swarm/next-20261117-101010` })
  expect(faked.context ?? []).toEqual([])
  // nor does a command that only names the variable: echo runs, not the script
  const named = await toolCall($, { tool: 'Bash', command: 'S=/p/board.py; echo $S init; echo /project/.swarm/next-20261117-101010' })
  expect(named.context ?? []).toEqual([])
  printed = ''
  pointer = OLD
  // the variable run inside a substitution prints no folder and is an init all the same
  const both = await toolCall($, { tool: 'Bash', command: 'S=/p/board.py; R=$(python3 $S /project/.swarm/next init "Next")' })
  expect(both.context?.join(' ')).toContain('A run was made')
  expect(seen.restore).toBe(OWNED)
  // while the owned run is open, a run made in a substitution does not take the conversation from it
  await toolCall($, { tool: 'Bash', command: 'R=$(python3 /p/board.py /project/.swarm/next init "Next")' })
  expect(seen.restore).toBe(OWNED)
  isClosed = true
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" close` })
  // an init that failed while the command went on left the pointer on the closed run: nothing was made, in either form
  pointer = OLD
  isMaking = false
  for (const command of ['R=$(python3 /p/board.py /project/.swarm/next init "Next"); echo ok', 'S=/p/board.py; R=$(python3 $S /project/.swarm/next init "Next") || true']) {
    expect((await toolCall($, { tool: 'Bash', command })).context ?? [], command).toEqual([])
  }
  printed = `${OWNED}\n`
  expect((await toolCall($, { tool: 'Bash', command: `S=/p/board.py; python3 $S /project/.swarm/next init "Next"; ls -d ${OWNED}` })).context ?? []).toEqual([])
  printed = ''
  isMaking = true
  // a pointer that could not be read before the command leaves nothing to compare with: no run is inferred
  isPointerUnread = true
  expect((await toolCall($, { tool: 'Bash', command: 'R=$(python3 /p/board.py /project/.swarm/next init "Next")' })).context ?? []).toEqual([])
  pointer = OLD
  // however the script is run inside the substitution
  const made = await toolCall($, { tool: 'Bash', command: 'R=$(uv run /p/board.py /project/.swarm/next init "Next")' })
  expect(seen.restore).toBe('/project/.swarm/next-20261117-101010')
  expect(made.context?.join(' ')).toContain('skills/swarm/SKILL.md')
})

test('the coordinator drives its run through the board tool, and what a typed board command sets off follows it too', async ($, on) => {
  const state = {
    title: 'Demo swarm', paused: undefined as string | undefined,
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', id: 'a1', last_read_seq: 0 } } as Record<string, Record<string, unknown>>,
  }
  const { seen, answer, board } = owning(on, { board: () => posts({ agent: 'parser', to: ['coordinator'], text: '@coordinator which file?' }), roster: () => JSON.stringify(state) })
  const ran: { dir: string; args: string; stdin?: string }[] = []
  on('process.run', (_, e) => {
    const stdout = board(e)
    const [, , dir = '', action = '', ...rest] = e.argv
    ran.push({ dir, args: [action, ...rest].join(' '), stdin: e.init?.stdin })
    if (action === 'pause') state.paused = rest.join(' ') || 'paused'
    if (action === 'resume') state.paused = undefined
    if (action === 'replace') state.members.parser = { ...state.members.parser, killed: '1' }
    return answer(action === 'init' ? `${OWNED}\n` : action === 'export' ? `${OWNED}/summary.md\n` : action === 'post' ? 'posted #2 -> @parser\n' : stdout)
  })
  idleHost(on, agent('a1', 'parser'))
  const clock = mock.clock(on)
  const tool = (input: McpToolInputs['mcp__swarm__board']) => toolCall($, { tool: 'mcp__swarm__board', ...input })
  const last = (action: string) => ran.findLast(one => one.args.split(' ')[0] === action)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })

  // nothing to drive before a run is made; a field an action does not take is refused before the board runs
  expect((await tool({ action: 'status' })).deny).toContain('There is no Swarm run here')
  expect((await tool({ action: 'init', title: 'Demo swarm' })).deny).toContain('name missing')
  expect((await tool({ action: 'init', name: '../up', title: 'Demo swarm' })).deny).toContain('folder name')
  expect((await tool({ action: 'ready', text: 'done' })).deny).toContain('Unknown board action')
  // init makes the run under .swarm, binds it, and carries the notes a typed init gets
  const made = await tool({ action: 'init', name: 'demo', title: 'Demo swarm' })
  expect(last('init')).toEqual({ dir: '/project/.swarm/demo', args: 'init Demo swarm', stdin: undefined })
  expect(seen.restore).toBe(OWNED)
  expect(made.context?.join(' ')).toContain('A run was made')

  // structured fields become the command's words, and a post's text goes on stdin
  expect((await tool({ action: 'member', options: ['role=worker'] })).deny).toContain('name missing')
  expect((await tool({ action: 'member', name: 'lexer', options: ['role worker'] })).deny).toContain('key=value')
  expect((await tool({ action: 'post', text: 'hi', name: 'parser' })).deny).toContain('not name')
  // a read that names the coordinator itself is the plain read; any other name is still refused. Seen live: refused,
  // it cost a step at 150k.
  for (const self of ['coordinator', '@coordinator']) {
    expect((await tool({ action: 'read', name: self })).deny).toBeUndefined()
    expect(last('read')?.args).toBe('read coordinator --max-bytes=48000 --attention')
  }
  expect((await tool({ action: 'read', name: 'parser' })).deny).toContain('not name')
  // so is a post under its own name: seen live, nine briefs were refused for it and written again
  expect((await tool({ action: 'post', text: 'hi', ask: false, name: 'coordinator' })).deny).toBeUndefined()
  expect(last('post')?.stdin).toBe('hi')
  // the rerun the guard's refusal of a hand-run `verify.py checks` names is an action of the tool. Seen 2026-12-07: it was none
  expect((await tool({ action: 'checks' })).deny).toBeUndefined()
  expect(last('checks')?.args).toBe('checks')
  // and so is the end of those that run, its one option: any other is refused before the board runs
  expect((await tool({ action: 'checks', options: ['--stop'] })).deny).toBeUndefined()
  expect(last('checks')?.args).toBe('checks --stop')
  for (const options of [['--owed'], ['stop=1'], ['--stop', '--stop']]) expect((await tool({ action: 'checks', options })).deny).toContain('checks takes no option')
  await tool({ action: 'member', name: '@Lexer', options: ['role=worker', 'owns=the lexer, its tests'] })
  expect(last('member')).toEqual({ dir: OWNED, args: 'member lexer role=worker owns=the lexer, its tests', stdin: undefined })
  expect((await tool({ action: 'post', text: '@parser go on' })).result).toContain('posted #2')
  expect(last('post')).toEqual({ dir: OWNED, args: 'post coordinator --no-ask', stdin: '@parser go on' })
  // whether a post asks, and what it answers, are fields the board reads; a post that says neither is refused unrun
  const ranBoard = () => ran.filter(one => !one.args.startsWith('event ')).length
  const before = ranBoard()
  expect((await tool({ action: 'post', text: '@parser which file?', ask: undefined })).deny).toBe('post takes text, ask, re (optional), brief (optional), slice (optional); ask missing.')
  expect((await tool({ action: 'post', text: '@parser 3?', ask: true, re: [0] })).deny).toBe('re is the list of post numbers this one answers, such as [4, 7].')
  expect((await tool({ action: 'status', ask: true })).deny).toBe('status takes no fields; not ask.')
  expect(ranBoard()).toBe(before)
  await tool({ action: 'post', text: '@parser src/a.ts. Is the lexer next?', ask: true, re: [1, 2] })
  expect(last('post')).toEqual({ dir: OWNED, args: 'post coordinator --ask --re=1,2', stdin: '@parser src/a.ts. Is the lexer next?' })
  // whom a post briefs is a field the board records, never its first word
  await tool({ action: 'post', text: '@parser take the lexer', ask: false, brief: '@Parser' })
  expect(last('post')).toEqual({ dir: OWNED, args: 'post coordinator --no-ask --brief=parser', stdin: '@parser take the lexer' })
  expect((await tool({ action: 'post', text: '@parser go', ask: false, brief: 'two words' })).deny).toContain('member name')
  await tool({ action: 'post', text: '@parser the audit', ask: false, brief: 'parser', slice: ['AUDIT.md:B7,B10'] })
  expect(last('post')).toEqual({ dir: OWNED, args: 'post coordinator --no-ask --brief=parser --slice=AUDIT.md:B7,B10', stdin: '@parser the audit' })
  expect((await tool({ action: 'post', text: '@parser go', ask: false, slice: ['A.md:B1'] })).deny).toContain('slice goes with brief')
  expect((await tool({ action: 'post', text: '@parser go', ask: false, brief: 'parser', slice: ['/etc/hosts:L1-2'] })).deny).toContain('no path inside the project')
  // a shared brief names each member once, comma-joined; one bad name in the list refuses the whole post
  await tool({ action: 'post', text: '@parser @lexer the seam', ask: false, brief: '@Parser, lexer,parser' })
  expect(last('post')).toEqual({ dir: OWNED, args: 'post coordinator --no-ask --brief=parser,lexer', stdin: '@parser @lexer the seam' })
  expect((await tool({ action: 'post', text: '@parser go', ask: false, brief: 'parser,two words' })).deny).toContain('member name')
  expect((await tool({ action: 'post', text: '@parser go', ask: false, brief: 'parser,' })).deny).toContain('member name')
  // the same list as JSON text, which a model sends for a field of text (seen 2026-12-30: `"[\"audit\"]"`, refused)
  await tool({ action: 'post', text: '@parser @lexer as JSON', ask: false, brief: '["parser", "lexer"]' })
  expect(last('post')).toEqual({ dir: OWNED, args: 'post coordinator --no-ask --brief=parser,lexer', stdin: '@parser @lexer as JSON' })
  expect((await tool({ action: 'post', text: '@parser go', ask: false, brief: '[parser]' })).deny).toContain('member name')
  await tool({ action: 'confirm', name: 'probe', seq: 4 })
  expect(last('confirm')?.args).toBe('confirm probe 4')
  // the finding's number names its investigator: board.py resolves it (seen 2026-12-07: refused for the missing name)
  await tool({ action: 'confirm', seq: 4 })
  expect(last('confirm')?.args).toBe('confirm 4')
  // what a finding left uncovered is settled with it, by the item's number
  await tool({ action: 'confirm', name: 'probe', seq: 4, options: ['assign=1:w', 'accept=2:no data yet'] })
  expect(last('confirm')?.args).toBe('confirm probe 4 assign=1:w accept=2:no data yet')
  // the two views the skill documents reach the board; any other option is refused with the forms that work
  await tool({ action: 'read', options: ['--headers'] })
  expect(last('read')?.args.endsWith('--attention --headers')).toBe(true)
  await tool({ action: 'read', options: ['--all'] })
  expect(last('read')?.args.endsWith('--attention --all')).toBe(true)
  expect((await tool({ action: 'read', options: ['--headers', '--all'] })).deny).toBe('read takes no options, or one of ["--headers"] and ["--all"].')
  expect((await tool({ action: 'read', options: ['role=verifier'] })).deny).toBe('read takes no options, or one of ["--headers"] and ["--all"].')
  await tool({ action: 'export', out: '/tmp/run.md' })
  expect(last('export')?.args).toBe('export --out=/tmp/run.md')
  await tool({ action: 'resume', name: 'parser' })
  expect(last('resume')?.args).toBe('resume parser')
  await tool({ action: 'pause', name: 'parser', text: 'which API?', options: ['options=["v1","v2"]', 'recommend=v2'] })
  expect(last('pause')?.args).toBe('pause parser which API? --options=["v1","v2"] --recommend=v2')
  // the form rework.md gives for Bash passes the guards too
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" pause parser which API? --options='["keep v1", "move to v2"]' --recommend='move to v2'` })).deny).toBeUndefined()

  // the mention owed is told with the next call, and a read through the tool answers it as a typed read does
  await clock.advance(2000)
  const reading = await tool({ action: 'read' })
  expect(last('read')?.args).toBe('read coordinator --max-bytes=48000 --attention')
  expect(reading.context).toBeUndefined()
  expect((await tool({ action: 'status' })).context).toBeUndefined()

  // a pause the coordinator makes itself is not told back to it
  seen.prompts.length = 0
  await tool({ action: 'pause', text: 'waiting for the user' })
  expect(last('pause')?.args).toBe('pause waiting for the user')
  await clock.advance(4000)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'idle', reason: 'answer' })
  await clock.advance(4000)
  expect(seen.prompts.filter(text => text.includes('paused'))).toEqual([])
  await tool({ action: 'resume' })

  // replace retires the old member, and a retired agent still running is reported, as after a typed replace
  const replaced = await tool({ action: 'replace', name: 'parser', newName: 'parser-2', options: ['model=opus'] })
  expect(last('replace')?.args).toBe('replace parser parser-2 model=opus')
  expect(replaced.context?.join(' ')).toContain('@parser was retired, but agent a1 is still running')
  // and its tool calls are refused from here, with no poll in between
  expect((await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'a1' })).deny).toContain('retired')

  // close takes its text as the reason a run ends with a scope left unfinished, and is plain without it; typed in
  // Bash the reason passes the guards too
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" close --partial="user ended the audit"` })).deny).toBeUndefined()
  await tool({ action: 'close', text: 'user ended the audit' })
  expect(last('close')?.args).toBe('close --partial=user ended the audit')
  await tool({ action: 'close' })
  expect(last('close')?.args).toBe('close')
})

test('workers, designers and verifiers use the board tool as themselves, within what each may report', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', last_read_seq: 0 },
    des: { role: 'worker', profile: 'designer', id: 'des-1', last_read_seq: 0 },
    ver: { role: 'verifier', id: 'ver-1', last_read_seq: 0 },
    odd: { role: 'worker', profile: 'explorer', writes: '0', id: 'odd-1', last_read_seq: 0 },
    arch: { role: 'worker', profile: 'architect', writes: '0', id: 'arch-1', last_read_seq: 0 },
    inv: { role: 'worker', profile: 'investigator', writes: '0', id: 'inv-1', last_read_seq: 0 },
  }, { read: 0 })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  const ran: { args: string; stdin?: string }[] = []
  // the board's own refusals of the new flags, in its shell words
  const REFUSALS: Readonly<Record<string, string>> = {
    owed: `@alice stopped at the context ceiling, so its report says what of its own brief it left undone: --uncovered='["<what it did not reach>"]', or --uncovered='[]' when it covered everything. Nothing was posted`,
    stale: `--re takes the numbers of posts on this board that this one answers, such as --re=4,7; '9' is none. Nothing was posted`,
  }
  on('process.run', (_, e) => {
    const stdout = board(e)
    const refused = REFUSALS[e.init?.stdin ?? '']
    if (refused) return { value: { exitCode: 1, stdout: '', stderr: `${refused}\n`, isStdoutTruncated: false, isStderrTruncated: false } }
    if (!['restore', 'bind', 'attention', 'wake', 'account', 'event'].includes(e.argv[3] ?? '')) ran.push({ args: e.argv.slice(2).join(' '), stdin: e.init?.stdin })
    return answer(stdout)
  })
  idleHost(on, agent('alice-1', 'alice'), agent('des-1', 'des', 'running', 'designer'), agent('ver-1', 'ver', 'running', 'verifier'), agent('odd-1', 'odd'), agent('arch-1', 'arch', 'running', 'architect'), agent('inv-1', 'inv', 'running', 'investigator'))
  mock.clock(on)
  await drives($)
  ran.length = 0
  const as = (agentId: string, input: McpToolInputs['mcp__swarm__board']) => toolCall($, { tool: 'mcp__swarm__board', agentId, ...input })

  expect((await as('alice-1', { action: 'read' })).deny).toBeUndefined()
  expect((await as('alice-1', { action: 'status' })).deny).toBeUndefined()
  const sha = 'a'.repeat(40)
  expect((await as('alice-1', { action: 'ready', text: 'Parser done.', commit: sha })).deny).toBeUndefined()
  expect((await as('des-1', { action: 'revise', text: 'fixing the spacing' })).deny).toBeUndefined()
  // a verdict and a READY's answers are fields the board reads, passed whole: the verdict as JSON on stdin
  expect((await as('ver-1', { action: 'verdict', outcome: 'fail', candidate: 'c1', rejects: ['alice'], findings: [{ evidence: 'a.ts:3 drops "x" & $1', cause: 'unit' }], rulings: { F1: 'resolved' }, text: 'see the log' })).deny).toBeUndefined()
  // a verdict names the posts it answers as a post does, and never asks
  expect((await as('ver-1', { action: 'verdict', outcome: 'pass', candidate: 'c1', re: [4, 7] })).deny).toBeUndefined()
  expect((await as('ver-1', { action: 'verdict', outcome: 'pass', candidate: 'c1', unread: ['tests'], unguarded: ['retry'] })).deny).toBeUndefined()
  // a member with no shell has the engine write a branch's changes to a file it can read
  expect((await as('inv-1', { action: 'diff', base: ' origin/main ' })).deny).toBeUndefined()
  expect((await as('inv-1', { action: 'who', paths: ' a.ts,b.ts ' })).deny).toBeUndefined()
  expect((await as('inv-1', { action: 'who' })).deny).toBeUndefined()
  // and keeps its notes for a successor in a file, the text on stdin
  expect((await as('inv-1', { action: 'note', text: ' seek: player.c:40 ' })).deny).toBeUndefined()
  const answered = { F2: { status: 'fixed' as const, evidence: 'a.ts:3, the test passes' } }
  expect((await as('alice-1', { action: 'ready', text: 'Fixed.', answers: answered, declares: ['rewrite:a.ts'] })).deny).toBeUndefined()
  // whether it asks, what it answers and what it left out are fields too; [] is a report that left nothing out
  expect((await as('alice-1', { action: 'ready', text: 'Half done. Which sheet next?', ask: true, re: [3], uncovered: ['the settings sheet'] })).deny).toBeUndefined()
  expect((await as('des-1', { action: 'post', text: '@alice done', ask: false, re: [] })).deny).toBeUndefined()
  expect((await as('alice-1', { action: 'ready', text: 'All of it.', uncovered: [] })).deny).toBeUndefined()
  expect(ran).toEqual([
    // a member's read pages but never asks for the coordinator's attention items
    { args: `${OWNED} read alice --max-bytes=48000`, stdin: undefined },
    { args: `${OWNED} status`, stdin: undefined },
    { args: `${OWNED} ready alice --no-ask ${sha} --uncovered=[]`, stdin: 'Parser done.' },
    { args: `${OWNED} revise des --no-ask fixing the spacing`, stdin: undefined },
    { args: `${OWNED} verdict ver`, stdin: JSON.stringify({ outcome: 'fail', candidate: 'c1', rejects: ['alice'], findings: [{ evidence: 'a.ts:3 drops "x" & $1', cause: 'unit' }], rulings: { F1: 'resolved' }, note: 'see the log' }) },
    { args: `${OWNED} verdict ver --re=4,7`, stdin: JSON.stringify({ outcome: 'pass', candidate: 'c1' }) },
    { args: `${OWNED} verdict ver`, stdin: JSON.stringify({ outcome: 'pass', candidate: 'c1', unread: ['tests'], unguarded: ['retry'] }) },
    { args: `${OWNED} diff inv origin/main`, stdin: undefined },
    { args: `${OWNED} who a.ts,b.ts`, stdin: undefined },
    { args: `${OWNED} who`, stdin: undefined },
    { args: `${OWNED} note inv`, stdin: 'seek: player.c:40' },
    { args: `${OWNED} ready alice --no-ask --answers=${JSON.stringify(answered)} --declare=rewrite:a.ts --uncovered=[]`, stdin: 'Fixed.' },
    { args: `${OWNED} ready alice --ask --re=3 --uncovered=["the settings sheet"]`, stdin: 'Half done. Which sheet next?' },
    { args: `${OWNED} post des --no-ask`, stdin: '@alice done' },
    { args: `${OWNED} ready alice --no-ask --uncovered=[]`, stdin: 'All of it.' },
  ])
  // a READY that leaves it out is passed on with neither flag: the board stores it as asking nothing
  expect((await as('alice-1', { action: 'ready', text: 'done', ask: undefined })).deny).toBeUndefined()
  expect(ran.at(-1)).toEqual({ args: `${OWNED} ready alice --uncovered=[]`, stdin: 'done' })
  // so is an architect's and an investigator's, a question in the text included
  for (const who of ['arch', 'inv']) {
    expect((await as(`${who}-1`, { action: 'ready', text: 'Which store? Take B.', ask: undefined, uncovered: undefined })).deny).toBeUndefined()
    expect(ran.at(-1)).toEqual({ args: `${OWNED} ready ${who}`, stdin: 'Which store? Take B.' })
  }
  ran.length = 0
  // HEAD is resolved where the board runs, which is not the member's checkout: only a full id is taken
  expect((await as('alice-1', { action: 'ready', text: 'done', commit: 'HEAD' })).deny).toContain('full 40- or 64-character commit id')
  expect((await as('alice-1', { action: 'post', text: 'hi', commit: sha })).deny).toContain('only valid for ready')
  // a member acts as itself, never on the run's setup or another's name
  expect((await as('alice-1', { action: 'post', text: 'hi', name: 'ver' })).deny).toContain("coordinator's actions")
  // its own name is no setup: seen live, every member's first read carried it and was refused
  const ranBefore = ran.length
  for (const self of ['alice', '@alice']) expect(await as('alice-1', { action: 'read', name: self })).toEqual({ result: '' })
  ran.length = ranBefore
  expect((await as('alice-1', { action: 'member', options: ['killed=1'] })).deny).toContain("coordinator's actions")
  // a member briefs nobody: the field is the coordinator's
  expect((await as('alice-1', { action: 'post', text: '@ver look', ask: false, brief: 'ver' })).deny).toContain("coordinator's actions")
  expect((await as('alice-1', { action: 'pause' })).deny).toBe('Unknown board action.')
  // a verifier's verdict is its own action, and readiness a worker's; each field goes with its action alone
  expect((await as('ver-1', { action: 'ready', text: 'VERIFIED' })).deny).toContain('A verifier reports with action "verdict"')
  expect((await as('alice-1', { action: 'verdict', outcome: 'pass' })).deny).toBe('Only a verifier gives a verdict.')
  expect((await as('ver-1', { action: 'post', text: 'hi', outcome: 'pass' })).deny).toBe('outcome belongs to the verdict action.')
  expect((await as('alice-1', { action: 'post', text: 'hi', answers: answered })).deny).toBe('answers belongs to the ready action.')
  expect((await as('alice-1', { action: 'ready', text: 'hi', declares: 'rewrite:a.ts' as unknown as string[] /* a model may send a string where the schema asks a list */ })).deny).toContain('declares is a list')
  // a post or a REVISE that does not say whether it asks is refused before anything runs; so is a field of another action
  expect((await as('alice-1', { action: 'post', text: 'hi', ask: undefined })).deny).toBe('post needs ask: true when the post needs an answer from its addressee, false when it does not.')
  expect((await as('alice-1', { action: 'ready', text: 'done', ask: 'no' as unknown as boolean })).deny).toContain('ready needs ask')
  expect((await as('des-1', { action: 'revise', text: 'redo', ask: 'yes' as unknown as boolean /* a model may send a string */ })).deny).toContain('revise needs ask')
  expect((await as('alice-1', { action: 'post', text: 'hi', re: ['4'] as unknown as number[] })).deny).toBe('re is the list of post numbers this one answers, such as [4, 7].')
  expect((await as('alice-1', { action: 'read', ask: true })).deny).toBe('ask belongs to the post, ready and revise actions, and re to those, verdict and grant.')
  expect((await as('ver-1', { action: 'verdict', outcome: 'pass', ask: true })).deny).toBe('ask belongs to the post, ready and revise actions, and re to those, verdict and grant.')
  expect((await as('ver-1', { action: 'verdict', outcome: 'pass', re: [0] })).deny).toBe('re is the list of post numbers this one answers, such as [4, 7].')
  expect((await as('alice-1', { action: 'post', text: 'hi', uncovered: [] })).deny).toBe('uncovered belongs to the ready action.')
  expect((await as('ver-1', { action: 'post', text: 'hi', unread: [] })).deny).toBe('unread belongs to the verdict action.')
  expect((await as('inv-1', { action: 'note', text: ' ' })).deny).toContain('nonempty text')
  expect((await as('inv-1', { action: 'post', text: 'hi', ask: false, slice: ['A.md:B1'] })).deny).toContain("coordinator's actions")
  expect((await as('inv-1', { action: 'diff' })).deny).toContain('diff needs base')
  expect((await as('inv-1', { action: 'read', base: 'main' })).deny).toBe('base belongs to the diff action.')
  expect((await as('alice-1', { action: 'ready', text: 'hi', uncovered: 'x' as unknown as string[] })).deny).toContain('uncovered is a list')
  // a writer owes it, a designer included; what it lists is never blank
  for (const who of ['alice-1', 'des-1']) expect((await as(who, { action: 'ready', text: 'hi', uncovered: undefined })).deny).toContain('Your ready needs uncovered')
  for (const uncovered of [[''], ['   '], ['the sheet', '']]) expect((await as('alice-1', { action: 'ready', text: 'hi', uncovered })).deny).toContain('none of it blank')
  // the board's refusals of them are told in the tool's words
  expect((await as('alice-1', { action: 'ready', text: 'owed' })).deny).toBe('@alice stopped at the context ceiling, so its report says what of its own brief it left undone: uncovered ["<what it did not reach>"], or uncovered [] when it covered everything. Nothing was posted')
  expect((await as('alice-1', { action: 'post', text: 'stale', re: [9] })).deny).toBe("re takes the numbers of posts on this board that this one answers, such as re [4,7]; '9' is none. Nothing was posted")
  // an agent started as another type than the roster gives it is refused, as the spawn hook refuses it
  expect((await as('odd-1', { action: 'read' })).deny).toContain('the roster has @odd as explorer, but this agent is a worker')
  expect(ran).toEqual([])
})

test('a member that spends its own token budget is stopped at once, the coordinator hears once, and Resume lets it go on', async ($, on) => {
  const state = {
    title: 'Team',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 0 },
      // restarted once: what it spent at its earlier address is still its own
      alice: { role: 'worker', id: 'alice-1', last_read_seq: 0, spent_as: ['k-old'] } as Record<string, unknown>,
      bob: { role: 'worker', id: 'bob-1', last_read_seq: 0 } as Record<string, unknown>,
    },
    usage: { tokens: { 'k-old': 40_000, coordinator: 3000 } },
  }
  const report = { items: [] as unknown[], members: {} }
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  let spender: 'alice' | 'bob' = 'alice'
  on('process.run', (_, e) => {
    const stdout = board(e)
    const action = e.argv[3]
    if (action === 'account') {
      // the board pauses the member whose turn crossed its own budget, and says so once
      const crossed = e.argv[5] !== 'coordinator' && state.members[spender].paused === undefined
      if (crossed) state.members[spender].paused = 'token budget of 500 spent'
      return answer(JSON.stringify({ title: 'Team', total: 600, budget: 0, paused: false, ...(crossed && { member_paused: spender }) }))
    }
    if (action === 'resume' && e.argv[4] === 'alice') delete state.members.alice.paused
    return answer(action === 'attention' ? JSON.stringify(report) : stdout)
  })
  idleHost(on, agent('alice-1', 'alice'), agent('bob-1', 'bob'))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'coordinator-turn', reason: 'answer' })
  await clock.advance(2000)

  const usage = { model: 'm', input_tokens: 600, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'alice-turn', reason: 'answer', agentId: 'alice-1', usage })
  // refused from its next tool call on, before any poll reads the roster
  expect((await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'alice-1' })).deny).toContain('spent its own token budget')
  expect((await toolCall($, { tool: 'mcp__swarm__board', agentId: 'alice-1', action: 'read' })).deny).toContain('spent its own token budget')
  // its hand-back through Bash is the one call the pause leaves open, past the member guard too
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" post alice --no-ask --handback "@coordinator half done"`, agentId: 'alice-1' })).deny).toBeUndefined()
  // a report quoting a redirection, or sending stderr to stdout, is still a report; one that writes a file is not
  for (const text of ['"a > b, c >> d" 2>&1', "'x 2> y'"]) {
    expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" post alice ${text}`, agentId: 'alice-1' })).deny ?? '').not.toContain('spent its own token budget')
  }
  for (const write of ['> f', '>> f', '2> f', '&> f', '1<>f', '3>f', 'hi>&f', '>|f']) {
    expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" post alice hi ${write}`, agentId: 'alice-1' })).deny).toContain('spent its own token budget')
  }
  expect((await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'bob-1' })).deny).toBeUndefined()
  // an idle coordinator is told by a prompt, once
  await clock.advance(2000)
  await clock.advance(12_000)
  expect(seen.prompts.filter(text => text.startsWith('Swarm: Member paused\n@alice has spent its own token budget'))).toHaveLength(1)
  // a busy one with its next tool call, once
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).context ?? []).toEqual([])
  spender = 'bob'
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'bob-turn', reason: 'answer', agentId: 'bob-1', usage })
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).context?.join(' ')).toContain('@bob has spent its own token budget')
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).context?.join(' ') ?? '').not.toContain('@bob')
  expect(seen.prompts.filter(text => text.includes('@bob'))).toEqual([])

  // the pane names it, and Resume runs the board's resume for that member
  report.items = [{ kind: 'member_paused', member: 'alice', seq: 0, text: '@alice spent its token budget' }, { kind: 'loop', member: 'alice', seq: 0, text: 'loop' }, { kind: 'conflict', member: 'alice', seq: 0, text: 'conflict' }]
  report.members = { alice: { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: false, blocked_on: [], asked: 0, unreachable: false, paused: true } }
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  expect(await ui.find({ type: 'Text', text: 'its token budget is spent' })).toBeDefined()
  // its own row, not the run's total of 43k
  expect(await ui.find({ type: 'Text', text: /40k.tokens$/ })).toBeDefined()
  await ui.press({ key: 'tab-attention' })
  for (const label of [/^MEMBER PAUSED$/, /^NO PROGRESS$/, /^CONFLICT$/]) expect(await ui.find({ type: 'Text', text: label })).toBeDefined()
  expect(await ui.find({ key: 'attention-ask-member_paused-alice-0' })).toBeUndefined()
  // one the advisor limit paused is offered no tokens: the board would take them and refuse the resume
  const [spentItem, ...others] = report.items
  report.items = [{ ...spentItem!, paused_by: 'advisor' }, ...others]
  state.title = 'Team again'  // the report is read again when the roster changes
  await clock.advance(2000)
  expect(await ui.find({ key: 'attention-resume-member_paused-alice-0' })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^@alice passed the run's limit on advisor calls and is paused/ })).toBeDefined()
  report.items = [spentItem!, ...others]
  state.title = 'Team'
  await clock.advance(2000)
  await ui.press({ key: 'attention-resume-member_paused-alice-0' })
  // an increment the board adds to the budget in force for it, never a figure worked out from the pane's view
  expect(seen.commands.filter(command => /^(member|resume) alice\b/.test(command))).toEqual(['member alice budget=+250000', 'resume alice'])
  // the roster no longer shows it paused: its tools run again
  expect((await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'alice-1' })).deny).toBeUndefined()
  // what lifts a pause is its own limit: more tokens end none the advisor limit set
  const started = () => $.agent.spawn({
    tool_use_id: 'fixture', prompt: 'Use the board.', description: '@bob: once more', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect((await started()).deny).toContain("raise its budget (the board's member bob budget=+<tokens>)")
  state.members.bob.paused_by = 'advisor'
  await clock.advance(2000)
  const capped = (await started()).deny
  expect([capped?.includes('limit advisor_calls=<count>'), capped?.includes('budget=')]).toEqual([true, false])
  await ui.unmount()
})

test('a member held by name is refused its next tool call while the others go on, and the pane offers to resume it', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', last_read_seq: 0, paused: 'which API?', paused_by: 'pause' } as Record<string, unknown>,
    bob: { role: 'worker', id: 'bob-1', last_read_seq: 0 },
  })
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] === 'resume' && e.argv[4] === 'alice') { delete state.members.alice.paused; delete state.members.alice.paused_by }
    const items = state.members.alice.paused ? [{ kind: 'member_paused', member: 'alice', seq: 0, text: '@alice is held: which API?.', paused_by: 'pause' }] : []
    return answer(e.argv[3] === 'attention' ? JSON.stringify({ items, members: {} }) : stdout)
  })
  idleHost(on, agent('alice-1', 'alice'), agent('bob-1', 'bob'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const uses = async (agentId: string) => (await toolCall($, { tool: 'Bash', command: 'ls', agentId })).deny
  expect(await uses('alice-1')).toContain('held for a decision')
  expect((await toolCall($, { tool: 'mcp__swarm__board', agentId: 'alice-1', action: 'read' })).deny).toContain('held for a decision')
  expect(await uses('bob-1')).toBeUndefined()
  const start = await $.agent.spawn({
    tool_use_id: 'fixture', prompt: 'Use the board.', description: '@alice: once more', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect(start.deny).toContain('Settle what it is held for and run resume alice')
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  expect(await ui.find({ type: 'Text', text: 'held for a decision' })).toBeDefined()
  await ui.press({ key: 'tab-attention' })
  expect(await ui.find({ type: 'Text', text: /^@alice is held until a decision is made/ })).toBeDefined()
  // no tokens are offered: a budget is not what stopped it
  await ui.press({ key: 'attention-resume-member_paused-alice-0' })
  expect(seen.commands.filter(command => /^(member|resume) alice\b/.test(command))).toEqual(['resume alice'])
  await clock.advance(2000)
  expect(await uses('alice-1')).toBeUndefined()
  await ui.unmount()
})

// The board's answer names the milestone it paused: the members stop from their next tool call, before any poll. An
// answer the user's raise and resume overtook while it was on its way sets nothing again.
test('a milestone that spends its budget stops the members at once, and a pause already lifted is not set again', async ($, on) => {
  const state: { title: string; paused?: string; paused_by?: string; members: Record<string, Record<string, unknown>> } = {
    title: 'Team',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 0 },
      alice: { role: 'worker', id: 'alice-1', last_read_seq: 0 },
    },
  }
  // the board's charge pauses the run as it answers; HELD keeps that answer on its way
  let held: ReturnType<typeof gate> | undefined
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', async (_, e) => {
    const stdout = board(e)
    if (e.argv[3] === 'account') {
      Object.assign(state, { paused: 'milestone a budget of 1,000 spent', paused_by: 'milestone-budget' })
      await held?.wait()
      return answer(JSON.stringify({ title: 'Team', total: 600, budget: 0, paused: false, milestone_paused: 'a' }))
    }
    return answer(e.argv[3] === 'attention' ? JSON.stringify({ items: [], members: {} }) : stdout)
  })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'coordinator-turn', reason: 'answer' })
  await clock.advance(2000)
  const usage = { model: 'm', input_tokens: 600, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  const ls = async () => (await toolCall($, { tool: 'Bash', command: 'ls', agentId: 'alice-1' })).deny
  // the control: an answer nothing overtook stops the member at once
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'alice-turn', reason: 'answer', agentId: 'alice-1', usage })
  expect(['paused at once', String(await ls()).includes('milestone a budget of 1,000 spent')]).toEqual(['paused at once', true])
  delete state.paused
  delete state.paused_by
  await clock.advance(2000)
  expect(['resumed by the poll', await ls()]).toEqual(['resumed by the poll', undefined])
  // the next charge pauses the run again, and its answer is held while the user raises and resumes and a poll sees it
  held = gate()
  const ending = $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'alice-turn-2', reason: 'answer', agentId: 'alice-1', usage })
  await held.held
  delete state.paused
  delete state.paused_by
  await clock.advance(2000)
  expect(['resumed before the answer', await ls()]).toEqual(['resumed before the answer', undefined])
  held.open()
  await ending
  expect(['the late answer pauses nothing', await ls()]).toEqual(['the late answer pauses nothing', undefined])
})

test('a shared-checkout writer is told when HEAD moved during its command, and the coordinator hears with its next call', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', isolated: '0', last_read_seq: 0 },
    bob: { role: 'worker', id: 'bob-1', isolated: '1', last_read_seq: 0 },
  }, { read: 0 })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  let heads: string[] = []
  const reads: string[] = []
  on('process.run', (_, e) => {
    if (e.argv[0] === 'git') {
      reads.push(e.argv.join(' '))
      const head = heads.shift()
      return head === undefined
        ? { value: { exitCode: 128, stdout: '', stderr: 'fatal: not a git repository', isStdoutTruncated: false, isStderrTruncated: false } }
        : answer(`${head}\n`)
    }
    return answer(board(e))
  })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice'), agent('bob-1', 'bob')] as never }))
  on('tool.call', (_, e) => e.tool === 'Bash' && e.command === './commit-then-fail.sh' ? { isError: true as const, result: 'exit 1' } : { result: {} })
  mock.clock(on)
  await drives($)
  const [before, after] = ['a'.repeat(40), 'b'.repeat(40)]

  heads = [before, after]
  const moved = await toolCall($, { tool: 'Bash', command: './scripts/release.sh', agentId: 'alice-1' })
  expect(reads).toEqual(['git -C /project rev-parse HEAD', 'git -C /project rev-parse HEAD'])
  expect(moved.deny).toBeUndefined()
  expect(moved.context?.join(' ')).toContain(`HEAD of the shared checkout moved from ${before.slice(0, 12)} to ${after.slice(0, 12)} during this command`)
  expect(moved.context?.join(' ')).toContain('Tell the coordinator in your report that HEAD moved')
  const told = await toolCall($, { tool: 'Bash', command: 'ls' })
  expect(told.context?.join(' ')).toContain('while @alice ran a Bash command. Another actor may have moved it')
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).context ?? []).toEqual([])
  // a command that commits and then fails is told too
  heads = [after, before]
  const failed = await toolCall($, { tool: 'Bash', command: './commit-then-fail.sh', agentId: 'alice-1' })
  expect(failed.isError).toBe(true)
  expect(failed.context?.join(' ')).toContain('HEAD of the shared checkout moved')
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).context?.join(' ')).toContain('while @alice ran a Bash command')

  // a HEAD that stayed, a read that failed, a background command and an isolated writer change nothing
  reads.length = 0
  heads = [before, before]
  expect((await toolCall($, { tool: 'Bash', command: 'make', agentId: 'alice-1' })).context ?? []).toEqual([])
  heads = []
  expect((await toolCall($, { tool: 'Bash', command: 'make', agentId: 'alice-1' })).context ?? []).toEqual([])
  expect(reads).toHaveLength(3)
  reads.length = 0
  await toolCall($, { tool: 'Bash', command: 'make', agentId: 'alice-1', run_in_background: true })
  await toolCall($, { tool: 'Bash', command: 'make', agentId: 'bob-1' })
  // The isolated writer's shell folder is read from its repository's root, never its HEAD.
  expect(reads.filter(read => !read.endsWith('--show-toplevel'))).toEqual([])
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).context ?? []).toEqual([])
})

test('a READY with a commit opens its diff, the run exports to Markdown, and the person posts from the pane in the coordinator\'s name', async ($, on) => {
  const sha = 'c'.repeat(40)
  const lines = [
    { seq: 1, agent: 'coordinator', to: ['alice'], text: '@alice BRIEF', ask: false, brief: 'alice', time: '2026-11-16T14:03:22+0100' },
    { seq: 2, agent: 'alice', to: ['coordinator'], text: `READY ${sha}\nParser done.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha },
  ].map(line => JSON.stringify(line)).join('\n') + '\n'
  const state = { title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 2 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } } }
  const { seen, answer, board } = owning(on, { board: () => lines, roster: () => JSON.stringify(state) })
  const runs: { argv: string; stdin?: string }[] = []
  on('process.run', (_, e) => {
    runs.push({ argv: e.argv.join(' '), stdin: e.init?.stdin })
    if (e.argv[0] === 'git') return answer('commit cccc\n src/a.md | 2 +-\ndiff --git a/src/a.md b/src/a.md\n+```js\n+x\n+```\n')
    const action = e.argv[3]
    const stdout = board(e)
    return answer(action === 'export' ? `${OWNED}/summary.md\n` : action === 'post' ? 'posted #3 -> @alice\n' : stdout)
  })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })

  expect(await ui.find({ key: 'diff-1' })).toBeUndefined()
  await ui.press({ key: 'diff-2' })
  expect(runs.findLast(one => one.argv.startsWith('git'))?.argv).toBe(`git -C /project diff --stat --patch --no-color --no-ext-diff HEAD...${sha}`)
  // drawn as code, in a fence longer than the Markdown fence inside the diff
  const drawn = String((await ui.find({ key: 'diff-text-2' }))?.text ?? (await ui.find({ type: 'Markdown', text: /diff --git/ }))?.text)
  expect(drawn).toMatch(/^````diff\n[\s\S]*\+```js[\s\S]*\n````$/)
  await ui.press({ key: 'diff-2' })
  expect(await ui.find({ type: 'Markdown', text: /diff --git/ })).toBeUndefined()

  await ui.press({ key: 'run-export' })
  expect(seen.toasts.at(-1)).toBe(`Wrote ${OWNED}/summary.md`)

  await ui.input({ key: 'board-compose', text: 'Please also cover leap years @alice' })
  // the person asks nothing of the team by posting: no toggle, `--no-ask`
  const posted = runs.findLast(one => one.argv.endsWith(`${OWNED} post coordinator --no-ask`))
  expect(posted?.stdin).toBe('(from the user, in the pane)\nPlease also cover leap years @alice')
  const told = await toolCall($, { tool: 'Bash', command: 'ls' })
  expect(told.context?.join(' ')).toContain('The user posted #3 to the board in your name from the Swarm pane')
  expect(told.context?.join(' ')).toContain("the board's show --post=3")
  await ui.unmount()
})

test('a diff that loads after a newer one was asked for does not replace it', async ($, on) => {
  const [slow, fast] = ['a'.repeat(40), 'b'.repeat(40)]
  const lines = [
    { seq: 1, agent: 'coordinator', to: ['alice'], text: '@alice BRIEF', ask: false, brief: 'alice', time: '2026-11-16T14:03:22+0100' },
    { seq: 2, agent: 'alice', to: ['coordinator'], text: `READY ${slow}\nFirst.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: slow },
    { seq: 3, agent: 'alice', to: ['coordinator'], text: `READY ${fast}\nSecond.`, ask: false, time: '2026-11-16T14:05:22+0100', kind: 'ready', revision: fast },
  ].map(line => JSON.stringify(line)).join('\n') + '\n'
  const state = { title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 3 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } } }
  const { answer, board } = owning(on, { board: () => lines, roster: () => JSON.stringify(state) })
  let release = () => {}
  const held = new Promise<void>(resolve => { release = resolve })
  let slowAgain: Promise<void> | undefined
  on('process.run', async (_, e) => {
    if (e.argv[0] !== 'git') return answer(board(e))
    if (e.argv.join(' ').includes(slow)) await (slowAgain ?? held)
    return answer(`diff --git a/x b/x\n+${e.argv.join(' ').includes(slow) ? 'slow' : 'fast'}\n`)
  })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })

  const first = ui.press({ key: 'diff-2' })  // git is slow for this one
  await ui.press({ key: 'diff-3' })
  expect(await ui.find({ type: 'Markdown', text: /\+fast/ })).toBeDefined()
  release()
  await first
  expect(await ui.find({ type: 'Markdown', text: /\+slow/ })).toBeUndefined()
  expect(await ui.find({ type: 'Markdown', text: /\+fast/ })).toBeDefined()
  // one still loading when the user leaves the tab does not open on their return
  await ui.press({ key: 'diff-3' })
  let releaseAgain = () => {}
  slowAgain = new Promise<void>(resolve => { releaseAgain = resolve })
  const again = ui.press({ key: 'diff-2' })
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'tab-board' })
  releaseAgain()
  await again
  expect(await ui.find({ type: 'Markdown', text: /diff --git/ })).toBeUndefined()
  await ui.unmount()
})

// The tests below pin the findings of the second 2026-11-21 scan.

test('S1: a member started after the roster was cached is guarded from its first tool call', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', paths: 'src/alice', isolated: '0', last_read_seq: 0 } as Record<string, unknown>,
    bob: { role: 'worker', id: 'bob-1', paths: 'src/bob', isolated: '0', last_read_seq: 0 } as Record<string, unknown>,
  })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    if (e.argv[3] === 'started') state.members.alice.id = e.argv[5]
    return answer(board(e))
  })
  on('agent.list', () => ({
    value: [
      ...(state.members.alice.id ? [agent('alice-1', 'alice: parser')] : []),
      agent('bob-1', 'bob: dates'),
    ] as never,
  }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'alice-1' }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  // the registration caches the roster while @alice has no agent yet, and no poll runs after its start
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" member alice paths=src/alice` })
  const started = await $.agent.spawn({
    tool_use_id: 'start-alice', prompt: 'Use the board.', description: '@alice: parser', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect(started.agentId).toBe('alice-1')
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/bob/b.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('claimed by @bob')
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m x', agentId: 'alice-1' })).deny).toContain('Shared-checkout writers')
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toBeUndefined()
})

test('S2: the commit guard follows escapes, case arms, env options and clustered shell flags', async ($, on) => {
  const state = swarmOf({ alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 } })
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const bash = (command: string) => toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })
  for (const command of [
    '(echo \\) && cd /tmp/wt) && git commit -m x', '(echo "\\")" && cd /tmp/wt) && git commit -m x',
    'case x in *) git commit -m x ;; esac', 'case x in a) true ;; *) git commit -m x ;; esac',
    'cd /tmp/wt && env -C /project git commit -m x', 'cd /tmp/wt && env -C/project git commit -m x',
    'cd /tmp/wt && env --chdir=/project git commit -m x', "env -S 'git commit -m x'", 'env -u FOO -P /usr/bin git commit -m x',
    "sh -ce 'git commit -m x'", 'bash -ec "git commit -m x"', "bash -o pipefail -c 'git commit -m x'",
    '/usr/bin/env git commit -m x',
    // a pattern's `)` must not close the subshell the cd is kept in
    'cd /tmp/wt; (case x in *) cd /project ;; esac; git commit -m x)',
  ]) {
    expect((await bash(command)).deny, command).toContain('Shared-checkout writers')
  }
  for (const command of [
    '(echo "(" && cd /tmp/wt && git commit -m x)', 'env -C /tmp/wt git commit -m x', "sh -ce 'cd /tmp/wt && git commit -m x'",
    'case x in *) echo commit ;; esac',
  ]) {
    expect((await bash(command)).deny, command).toBeUndefined()
  }
})

test('F3: a command behind rtk reads as the command it runs, and a word rtk keeps for a tool of its own is refused', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    bob: { role: 'worker', id: 'bob-1', paths: 'src/bob', isolated: '0', last_read_seq: 1 },
    cara: { role: 'worker', id: 'cara-1', paths: 'src/cara', isolated: '1', last_read_seq: 1 },
  })
  served(on, { board: () => '', roster: () => JSON.stringify(state) })
  on('agent.list', () => ({ value: ['alice-1', 'bob-1', 'cara-1'].map(id => ({ id, description: `@${id}`, type: 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const bash = (command: string, agentId = 'alice-1') => toolCall($, { tool: 'Bash', command, agentId })
  // the wrapper runs what follows it, so each write names its own target: an unclaimed one is refused
  expect((await bash('rtk bypass rm -rf src')).deny).toContain('claimed by @bob')
  // `rtk proxy` is bypass's deprecated alias (`rtk bypass --help`), and reads the same
  expect((await bash('rtk proxy rm -rf src')).deny).toContain('claimed by @bob')
  // a git write behind the wrapper is refused as the git write it is
  expect((await bash('rtk bypass git rm -rf src/bob/b.ts')).deny).toContain('instead')
  expect((await bash('rtk bypass git checkout -- .')).deny).toContain('instead')
  // a path the member may write still passes behind the wrapper
  expect((await bash('rtk bypass git add src/bob/b.ts')).deny).toBeUndefined()
  // a word that only shapes the output runs the command after it: the commit is refused as the commit it is
  expect((await bash('rtk err git commit -m x')).deny).toContain('Shared-checkout writers')
  // a word rtk keeps for a tool of its own hands its line to that tool: in a worktree of its own, the write it may
  // hide is refused for what cannot be named
  expect((await bash('rtk lint --fix src', 'cara-1')).deny).toContain('writes a file the guard cannot name')
  // The refusal names the one form with a variable that is read, which four of a run's twelve refused writes had on an
  // earlier line (2027-01-02), and that form is read.
  expect((await bash('rtk lint --fix src', 'cara-1')).deny).toContain('through a lowercase name the same line first set to a literal absolute path (`out=/abs/dir; cmd > "$out/x"`; `OUT`, or a name set on an earlier line, is not followed)')
  expect((await bash('out=/tmp/T/dir; echo x > "$out/x"', 'cara-1')).deny).toBeUndefined()
  for (const unread of ['OUT=/tmp/T/dir; echo x > "$OUT/x"', 'out=/tmp/T/dir\necho x > "$out/x"']) {
    expect([unread, (await bash(unread, 'cara-1')).deny]).toEqual([unread, expect.stringContaining('writes a file the guard cannot name')])
  }
  // behind a filter word, a proxied command or a word that is none of rtk's, the write is the command's own
  expect((await bash('rtk err rm -rf src', 'cara-1')).deny).toContain('claimed by @')
  expect((await bash('rtk git rm -rf src/bob/b.ts')).deny).toContain('instead')
  expect((await bash('rtk rm -rf src/bob')).deny).toContain('claimed by @bob')
  // a board call behind rtk is the board call it is: another member's post, a raise, an envelope at init, an approval
  expect((await bash(`rtk python3 /p/board.py "${OWNED}" post bob --no-ask`)).deny).toBeDefined()
  const coordinator = (command: string) => toolCall($, { tool: 'Bash', command })
  expect((await coordinator(`rtk python3 /p/board.py "${OWNED}" limit --raise budget=9000000`)).deny).toBeDefined()
  expect((await coordinator(`rtk err python3 /p/board.py "${OWNED}" limit --raise budget=9000000`)).deny).toBeDefined()
  expect((await coordinator('rtk err python3 /p/board.py /project/.swarm/next init Sweep budget_envelope=8000000')).deny).toBeDefined()
  expect((await coordinator(`rtk python3 /p/board.py "${OWNED}" approve accept`)).deny).toBeDefined()
  // and a read behind rtk is a read (seen 2026-12-22: refused to three members as a write nobody could name)
  expect((await bash('rtk read README.md; rtk grep -nE "a|b" README.md; rtk xcodebuild -version')).deny).toBeUndefined()
})

test('S3: a member name that is only "@" is refused rather than read as no name', async ($, on) => {
  const state = { title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 0 } } }
  const { seen } = served(on, { board: () => '', roster: () => JSON.stringify(state) })
  idleHost(on)
  mock.clock(on)
  await drives($)
  for (const name of ['@', ' @ ']) {
    expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'resume', name })).deny, name).toContain('A member name')
  }
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'replace', name: 'alice', newName: '@' })).deny).toContain('A member name')
  expect(seen.commands.filter(command => /^(?:resume|replace)\b/.test(command))).toEqual([])
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'resume', name: '@alice' })).deny).toBeUndefined()
  expect(seen.commands).toContain('resume alice')
})

test('S4: a page of the board neither answers nor reminds, and a new run hears nothing owed by the old one', async ($, on) => {
  const TWO = '/project/.swarm/two-20261121-101010'
  const state = { title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } } }
  const list: Draft[] = [{ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }, { agent: 'alice', to: ['coordinator'], text: '@coordinator which file?' }]
  const { answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    const stdout = board(e)
    return answer(e.argv[3] === 'read' ? '#2 @alice: which file?\n1 more post(s) remain. Run read again.\n' : e.argv[3] === 'init' ? `${TWO}\n` : stdout)
  })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const page = await toolCall($, { tool: 'mcp__swarm__board', action: 'read' })
  expect(page.result).toContain('1 more post(s) remain')
  expect(page.context?.join(' ') ?? '').not.toContain('you have not read')
  // what the page left out is still owed, and told with the next call
  expect((await toolCall($, { tool: 'Bash', command: 'ls' })).context?.join(' ')).toContain('you have not read it')

  list.push({ agent: 'alice', to: ['coordinator'], text: '@coordinator and another thing', ask: true })
  await clock.advance(2000)
  const made = await toolCall($, { tool: 'mcp__swarm__board', action: 'init', name: 'two', title: 'Two' })
  expect(made.context?.join(' ')).toContain('A run was made')
  expect(made.context?.join(' ')).not.toContain('you have not read')
})

test('S5: a member pause the coordinator settled is not told to it afterwards', async ($, on) => {
  const state = swarmOf({
    alice: { role: 'worker', id: 'alice-1', last_read_seq: 0 } as Record<string, unknown>,
    bob: { role: 'worker', id: 'bob-1', last_read_seq: 0 } as Record<string, unknown>,
  }, { title: 'Team', read: 0 })
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  let spender: 'alice' | 'bob' = 'alice'
  on('process.run', (_, e) => {
    const stdout = board(e)
    if (e.argv[3] === 'account') {
      const crossed = e.argv[5] !== 'coordinator' && state.members[spender].paused === undefined
      if (crossed) state.members[spender].paused = 'token budget of 500 spent'
      return answer(JSON.stringify({ title: 'Team', total: 600, budget: 0, paused: false, ...(crossed && { member_paused: spender }) }))
    }
    if (e.argv[3] === 'resume' && e.argv[4] === 'alice') delete state.members.alice.paused
    return answer(stdout)
  })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice'), agent('bob-1', 'bob')] as never }))
  on('tool.call', (_, e) => {
    if (e.tool === 'Bash' && /member bob killed=1/.test(String(e.command))) state.members.bob.killed = '1'
    return { result: {} }
  })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const usage = { model: 'm', input_tokens: 600, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  const told = (result: { context?: readonly string[] }) => result.context?.join(' ') ?? ''

  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'alice-turn', reason: 'answer', agentId: 'alice-1', usage })
  expect(told(await toolCall($, { tool: 'mcp__swarm__board', action: 'resume', name: 'alice' }))).not.toContain('has spent its own token budget')
  expect(told(await toolCall($, { tool: 'Bash', command: 'ls' }))).not.toContain('has spent its own token budget')

  spender = 'bob'
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'bob-turn', reason: 'answer', agentId: 'bob-1', usage })
  expect(told(await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" member bob killed=1` }))).not.toContain('has spent its own token budget')
  expect(told(await toolCall($, { tool: 'Bash', command: 'ls' }))).not.toContain('has spent its own token budget')
})

test('S6: a request sent from the pane holds the poll\'s own notice until its turn starts', async ($, on) => {
  const state = { title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } } }
  const { seen, answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }, { agent: 'alice', to: ['coordinator'], text: '@coordinator which file?' }),
    roster: () => JSON.stringify(state),
  })
  on('process.run', (_, e) => {
    const stdout = board(e)
    return answer(e.argv[3] === 'attention'
      ? JSON.stringify({ items: [{ kind: 'question', member: 'coordinator', seq: 2, text: '@alice asked @coordinator in #2 and has no answer.' }], members: {} })
      : stdout)
  })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'coordinator-turn', reason: 'answer' })
  await clock.advance(2000)
  await clock.advance(6000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-attention' })
  await ui.press({ key: 'attention-ask-question-coordinator-2' })
  expect(seen.prompts.at(-1)).toContain('Swarm: Needs your attention')
  // the mention's grace runs out before the asked turn has started: no second prompt beside the first
  await clock.advance(6000)
  expect(seen.prompts.filter(text => text.includes('Unread board mentions'))).toEqual([])
  // held, not dropped
  await clock.advance(6000)
  expect(seen.prompts.filter(text => text.includes('Unread board mentions'))).toHaveLength(1)
  await ui.unmount()
})

test('S7: a browsed run keeps its conversation when the live run goes, and a slow diff opens only under its own run', async ($, on) => {
  const older = '/project/.swarm/older-20261101-090000'
  const [mine, theirs] = ['c'.repeat(40), 'd'.repeat(40)]
  const ready = (agent: string, sha: string) => [
    { seq: 1, agent: 'coordinator', to: [agent], text: `@${agent} BRIEF`, ask: false, brief: agent, time: '2026-11-16T14:03:22+0100' },
    { seq: 2, agent, to: ['coordinator'], text: `READY ${sha}\ndone`, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha },
  ].map(line => JSON.stringify(line)).join('\n') + '\n'
  let isGone = false
  const { answer, board } = owning(on, {
    board: () => ready('alice', mine),
    roster: () => {
      if (isGone) throw new Error('ENOENT')
      return JSON.stringify({ title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 2 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } } })
    },
    read: path => path === `${older}/members.json`
      ? JSON.stringify({ title: 'Older swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 2 }, scout: { role: 'worker', id: 'gone', last_read_seq: 1 } } })
      : path === `${older}/board.jsonl` ? ready('scout', theirs) : undefined,
  })
  on('fs.list', () => ({ value: ['older-20261101-090000', OWNED.slice(OWNED.lastIndexOf('/') + 1)].map(name => ({ name, kind: 'dir', size: 0 })) as never }))
  let release: () => void = () => {}
  const gate = new Promise<void>(resolve => { release = resolve })
  on('process.run', async (_, e) => {
    if (e.argv[0] === 'git') {
      await gate
      return answer('diff --git a/src/a.md b/src/a.md\n+late\n')
    }
    return answer(board(e))
  })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice'), agent('gone', 'scout', 'completed')] as never }))
  on('ui.view', () => ({ value: { deny: 'no main view here' } }))
  on('session.messages', () => ({ value: [{ role: 'user', text: 'Scout the parser', toolUses: [] }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })

  // the diff of the live run's #2 is still being read when the person steps to the older run, whose #2 is a READY too
  const pressing = ui.press({ key: 'diff-2' })
  await ui.press({ key: 'run-prev' })
  release()
  await pressing
  expect(await ui.find({ type: 'Text', text: /^Older swarm$/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /\+late/ })).toBeUndefined()

  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'view-scout' })
  expect(await ui.find({ key: 'talk-back' })).toBeDefined()
  isGone = true
  await clock.advance(2000)
  await clock.advance(2000)
  expect(await ui.find({ key: 'talk-back' })).toBeDefined()
  await ui.unmount()
})

// One test a team size: a dense graph takes about a second to route, and a test has five.
for (const members of [18, 24]) test(`audit: a dense graph of ${members} never hands the host a source over its limit, and a narrow pane lists the routes`, async ($, on) => {
  const size = members
  const fixture = () => {
    const names = ['coordinator', ...Array.from({ length: size - 1 }, (_, i) => `worker-${i}`)]
    const members = Object.fromEntries(names.map((name, index) => [name, { role: index === 0 ? 'coordinator' : 'worker', id: `agent-${index}`, last_read_seq: size * 2 }]))
    const board = Array.from({ length: size * 2 }, (_, i) => {
      const agent = names[i % names.length]!
      const to = i === size * 2 - 1 ? ['coordinator'] : names.filter(name => name !== agent)
      return JSON.stringify({ seq: i + 1, agent, to, text: i < size ? '@all' : to.map(name => `@${name}`).join(' '), time: '2026-11-22T09:00:00+0100' })
    }).join('\n')
    return { roster: JSON.stringify({ title: 'Dense graph fixture', members }), board }
  }
  auditEngine(on, path => path.endsWith('/board.jsonl') ? fixture().board : fixture().roster)
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const sources = async (ui: Pick<Awaited<ReturnType<typeof $.ui.mount>>, 'findAll'>) => (await ui.findAll({ type: 'Svg' })).map(svg => String(svg.props.source))
  {
    await clock.advance(2000)
    const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
    await ui.press({ key: 'tab-graph' })
    for (const stage of ['collapsed', 'expanded']) {
      const drawn = await sources(ui)
      expect({ members, stage, longest: Math.max(...drawn.map(source => source.length)) <= 131072 }).toEqual({ members, stage, longest: true })
      const graph = (await ui.findAll({ type: 'Svg' })).find(svg => String(svg.props.alt).startsWith('Post '))
      expect({ members, stage, hasSvg: graph !== undefined }).toEqual({ members, stage, hasSvg: true })
      // the route of the post shown is always drawn; the key is pane text
      const [, from, to] = /^Post \d+ · @(\S+) to @([\w-]+)/.exec(String(graph?.props.alt)) ?? []
      // on the highlighted route itself: an earlier @all route between the same two members carries a like title
      expect(String(graph?.props.source)).toMatch(new RegExp(`<path class="route(?: motion-route)?" d="[^"]*" pathLength="100"[^>]*><title>${from} to ${to} · \\d+ mentions?</title>`))
      expect(String(graph?.props.source)).toContain('class="legend"')
      // expanded, there are more routes than one drawing holds, and the pane says how many it left out
      if (stage === 'expanded') expect(await ui.find({ type: 'Text', text: /^\d+ quieter routes? not drawn/ }), 'expanded omission count').toBeDefined()
      if (stage === 'collapsed') await ui.press({ key: 'expand-all' })
    }
    await ui.unmount()
    // too narrow for names to be read: the routes are listed, with how many more there are
    const narrow = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, bodyColumns: 30 } })
    await narrow.press({ key: 'tab-graph' })
    expect((await narrow.findAll({ type: 'Svg' })).find(svg => String(svg.props.alt).startsWith('Post '))).toBeUndefined()
    expect(await narrow.find({ type: 'Text', text: /too narrow to draw this graph legibly/ }), 'narrow explanation').toBeDefined()
    expect((await narrow.findAll({ type: 'Text' })).map(item => item.text).join(' '), 'narrow routes').toMatch(/@(?:coordinator|worker-\d+) → @/)
    expect(await narrow.find({ type: 'Text', text: /^… and \d+ more$/ }), 'narrow remaining count').toBeDefined()
    await narrow.unmount()
  }
})

test('audit: a failed load of a browsed run says so, and Retry reads it again in place', async ($, on) => {
  // the current run has a title of its own, so a Retry that went back to it would show
  const roster = (title: string) => JSON.stringify({ title, closed: true, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } })
  let isBoardReadable = false
  // the browsed run's reads, of its board (directly or through the board's tail) and of its attention
  let boardReads = 0
  let attentionReads = 0
  auditEngine(on, path => {
    if (path.includes(OLD_RUN) && path.endsWith('/board.jsonl')) {
      boardReads++
      if (!isBoardReadable) throw new Error('EIO')
    }
    return path.endsWith('/board.jsonl') ? '' : roster(path.includes(OLD_RUN) ? 'Archive fixture' : 'Current fixture')
  })
  let isAttentionReadable = false
  on('process.run', (_, e) => {
    if (String(e.argv[2]).includes(OLD_RUN)) {
      if (e.argv[3] === 'attention') attentionReads++
      if (e.argv[3] === 'tail') boardReads++
    }
    return isAttentionReadable
      ? { value: { exitCode: 0, stdout: JSON.stringify({ items: [], members: {} }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
      : { value: { exitCode: 1, stdout: '', stderr: 'no python', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'run-prev' })
  await ui.press({ key: 'tab-attention' })
  expect(await ui.find({ type: 'Button', key: 'run-live' })).toBeDefined()
  // nothing promises a retry that a browsed run never makes, nor makes one unasked, and a board that could not be
  // read is not an empty one
  const tried = { boardReads, attentionReads }
  expect(['board read at the first load', tried.boardReads > 0]).toEqual(['board read at the first load', true])
  expect(['attention read at the first load', tried.attentionReads > 0]).toEqual(['attention read at the first load', true])
  await clock.advance(20000)
  expect(['board reads unasked', boardReads]).toEqual(['board reads unasked', tried.boardReads])
  expect(['attention reads unasked', attentionReads]).toEqual(['attention reads unasked', tried.attentionReads])
  expect(await ui.find({ type: 'Text', text: /Swarm will retry/ })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^Attention details unavailable for this run\.$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Board data unavailable/ })).toBeDefined()
  await ui.press({ key: 'tab-board' })
  expect(await ui.find({ type: 'Text', text: /^Board data unavailable/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /No posts yet/ })).toBeUndefined()
  await ui.press({ key: 'tab-attention' })
  isBoardReadable = isAttentionReadable = true
  const asked = { boardReads, attentionReads }
  expect(['board reads before Retry', asked.boardReads]).toEqual(['board reads before Retry', tried.boardReads])
  expect(['attention reads before Retry', asked.attentionReads]).toEqual(['attention reads before Retry', tried.attentionReads])
  await ui.press({ key: 'run-retry' })
  expect(['board read again by Retry', boardReads > asked.boardReads]).toEqual(['board read again by Retry', true])
  expect(['attention read again by Retry', attentionReads > asked.attentionReads]).toEqual(['attention read again by Retry', true])
  // read again where the person stood: the same run, the same tab
  expect(await ui.find({ type: 'Text', text: /^Nothing needs attention\.$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Archive fixture$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Current fixture$/ })).toBeUndefined()
  expect(await ui.find({ type: 'Button', key: 'run-retry' })).toBeUndefined()
  await ui.press({ key: 'tab-board' })
  expect(await ui.find({ type: 'Text', text: /^No posts yet\.$/ })).toBeDefined()
  await ui.unmount()
})

test('audit: a slow conversation cannot open under a different run', async ($, on) => {
  const roster = (title: string, name: string) => JSON.stringify({ title, closed: true, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 }, [name]: { role: 'worker', id: `${name}-id`, last_read_seq: 1 },
  } })
  const toasts = auditEngine(on, path => path.endsWith('/board.jsonl') ? '' : path.includes(OLD_RUN) ? roster('Older fixture', 'old-worker') : roster('Current fixture', 'live-worker'))
  on('ui.view', () => ({ value: { deny: 'no main view here' } }))
  let started = () => {}
  let release = () => {}
  let requesting = Promise.resolve()
  let delay = Promise.resolve()
  let answer: unknown
  on('session.messages', async () => {
    started()
    await delay
    return { value: answer as never }
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  // the audit's case, then a read that cannot be answered: either falls to nothing once the person has moved on
  for (const reply of [[{ role: 'user', text: 'Conversation from the current run', toolUses: [] }], { deny: 'agent live-worker-id cannot be read.' }]) {
    answer = reply
    requesting = new Promise<void>(resolve => { started = resolve })
    delay = new Promise<void>(resolve => { release = resolve })
    await ui.press({ key: 'tab-members' })
    const pending = ui.press({ key: 'view-live-worker' })
    try {
      await requesting
      await ui.press({ key: 'run-prev' })
    } finally {
      release()
      await pending
    }
    expect(await ui.find({ type: 'Text', text: /Older fixture/ })).toBeDefined()
    expect(await ui.find({ type: 'Markdown', text: /Conversation from the current run/ })).toBeUndefined()
    // nothing was done in the dropped answer's place: no toast, no switch away from Members, no filter
    expect(toasts).toEqual([])
    expect(await ui.find({ type: 'Text', text: /@old-worker/ })).toBeDefined()
    await ui.press({ key: 'tab-board' })
    expect(await ui.find({ type: 'Button', text: /Clear filter/ })).toBeUndefined()
    await ui.press({ key: 'run-live' })
  }
  await ui.unmount()
})

test('audit: the coordinator\'s conversation opens in the pane where this session drives the run, and is not offered where it does not', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on, agent('a1', 'parser'))
  on('ui.view', () => ({ value: { deny: 'no main view here' } }))
  const asked: (string | undefined)[] = []
  on('session.messages', (_, e) => {
    asked.push(e.agentId)
    return { value: [{ role: 'user', text: 'Plan the parser fix with two workers', toolUses: [] }, { role: 'assistant', text: 'Deploying the swarm.', toolUses: [] }] as never }
  })
  on('fs.list', () => ({ value: [{ name: 'older-20261101-090000', kind: 'dir' }, { name: OWNED.split('/').at(-1)!, kind: 'dir' }] as never }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'view-coordinator' })
  // the main conversation, in the pane, and no Board filter in its place
  expect(asked).toEqual([undefined])
  expect(await ui.find({ type: 'Markdown', text: /Plan the parser fix/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /Deploying the swarm/ })).toBeDefined()
  expect(seen.toasts).toEqual([])
  // the poller keeps it fresh: the main conversation never ends while the session runs
  await clock.advance(2000)
  expect(asked.length).toBeGreaterThan(1)
  expect(asked.every(id => id === undefined)).toBe(true)
  await ui.press({ key: 'talk-back' })
  // a run only looked at: its coordinator is another session, so only its posts are offered
  await ui.press({ key: 'run-prev' })
  await ui.press({ key: 'tab-members' })
  expect(await ui.find({ type: 'Button', key: 'view-coordinator' })).toBeUndefined()
  expect(await ui.find({ type: 'Button', key: 'feed-coordinator' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Its conversation is not available here\.$/ })).toBeDefined()
  await ui.unmount()
})

test('audit: a READY with a base shows the net diff of its own files since it, merges included; one without says it shows the last commit only', async ($, on) => {
  const sha = 'c'.repeat(40)
  const base = 'b'.repeat(40)
  const lines = [
    { seq: 1, agent: 'alice', to: ['coordinator'], text: `READY ${sha}\nParser done.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha, base },
    { seq: 2, agent: 'bob', to: ['coordinator'], text: `READY ${sha}\nLexer done.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha },
    { seq: 3, agent: 'carol', to: ['coordinator'], text: `READY ${sha}\nRuns done.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha, base: '--output=/tmp/x' },
  ].map(line => JSON.stringify(line)).join('\n') + '\n'
  const state = { title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 3 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 },
    bob: { role: 'worker', id: 'bob-1', last_read_seq: 1 }, carol: { role: 'worker', id: 'carol-1', last_read_seq: 1 } } }
  const { answer, board } = owning(on, { board: () => lines, roster: () => JSON.stringify(state) })
  const git: string[] = []
  on('process.run', (_, e) => {
    if (e.argv[0] !== 'git') return answer(board(e))
    git.push(e.argv.join(' '))
    // the work is in HEAD already, so what it adds to HEAD is nothing
    if (e.argv.includes('--name-only')) return answer('piece.txt\0')
    return answer(e.argv.some(arg => arg.startsWith('HEAD...')) ? '' : 'commit cccc\n piece.txt | 1 +\n')
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'diff-1' })
  expect(git).toEqual([`git -C /project diff --no-renames --name-only -z ${base}...${sha}`,
    `git -C /project diff --no-renames --stat --patch --no-color --no-ext-diff ${base}...${sha} -- :(top,literal)piece.txt`])
  expect(await ui.find({ type: 'Text', text: /^Net diff since bbbbbbb of the files the board counts as this report's · merges included$/ })).toBeDefined()
  expect(String((await ui.find({ type: 'Markdown', text: /piece\.txt/ }))?.text)).toMatch(/^```diff\n/)
  git.length = 0
  await ui.press({ key: 'diff-2' })
  expect(git).toEqual([`git -C /project diff --stat --patch --no-color --no-ext-diff HEAD...${sha}`, `git -C /project show --first-parent --stat --patch --no-color --no-ext-diff ${sha}`])
  expect(await ui.find({ type: 'Text', text: /^Last commit only \(ccccccc\): this report records no base/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Net diff since/ })).toBeUndefined()
  // a base that is no full commit id never reaches git's command line
  git.length = 0
  await ui.press({ key: 'diff-3' })
  expect(git).toEqual([`git -C /project diff --stat --patch --no-color --no-ext-diff HEAD...${sha}`, `git -C /project show --first-parent --stat --patch --no-color --no-ext-diff ${sha}`])
  expect(await ui.find({ type: 'Text', text: /^Last commit only \(ccccccc\): this report records no base/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'diff-3' })).toBeDefined()
  await ui.unmount()
})

test('audit: a partial pass is labelled as one, a long recipient list opens, the replay and run steps are told apart, and a long title shows two lines with the rest a press away', async ($, on) => {
  const title = 'Normalize every input path, index the article metadata, and verify the release packaging end to end'
  const names = ['parser', 'lexer', 'indexer', 'packager', 'checker']
  const lines = [
    { seq: 1, agent: 'coordinator', to: names, text: `${names.map(name => `@${name}`).join(' ')} BRIEF\nStart.`, ask: false, brief: names.join(',') },
    { seq: 2, agent: 'checker', to: ['coordinator'], text: '@coordinator VERIFIED cand-1 abcdef', ask: false, outcome: 'pass', partial: true, members: ['parser', 'lexer'] },
    { seq: 3, agent: 'checker', to: ['coordinator'], text: '@coordinator VERIFIED cand-2 abcdef', ask: false, outcome: 'pass' },
  ].map(line => JSON.stringify({ ...line, time: '2026-11-16T14:04:22+0100' })).join('\n') + '\n'
  const state = { title, members: Object.fromEntries([['coordinator', { role: 'coordinator', last_read_seq: 3 }],
    ...names.map(name => [name, { role: name === 'checker' ? 'verifier' : 'worker', last_read_seq: 3 }])]) }
  served(on, { board: () => lines, roster: () => JSON.stringify(state) })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  // The hive's size by the pane's width: 1x, 2x, 2x and 3x of its 44x22 art.
  for (const [columns, width, height] of [[30, 44, 22], [36, 88, 44], [50, 88, 44], [140, 132, 66]] as const) {
    const ui = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, bodyColumns: columns } })
    // at most two lines of the title, cut at a word, beside a hive that gives way in a narrow pane; the whole title a press away
    const heading = async () => (await ui.find({ type: 'Text', text: /^Normalize every input path/ }))?.text
    const hive = (await ui.findAll({ type: 'Svg' })).find(svg => /Swarm hive/.test(String(svg.props.alt)))
    expect([hive?.props.width, hive?.props.height]).toEqual([width, height])
    if (columns === 140) {
      expect(await heading()).toBe(title)
      expect(await ui.find({ type: 'Button', key: 'title-more' })).toBeUndefined()
    } else {
      const cut = await heading()
      expect(cut).toMatch(/\S …$/)
      expect(cut!.length).toBeLessThanOrEqual(2 * (columns - (columns < 36 ? 6 : 11)) + 2)
      expect(title.startsWith(cut!.slice(0, -2))).toBe(true)
      await ui.press({ key: 'title-more' })
      expect(await heading()).toBe(title)
      expect((await ui.find({ type: 'Button', key: 'title-more' }))?.props.label).toBe('Show less of the title')
      await ui.press({ key: 'title-more' })
      expect(await heading()).toBe(cut)
    }
    await ui.unmount()
  }
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  // a partial pass names the workers it covered, in a tone of its own; a full pass is still VERIFIED
  const partial = await ui.find({ type: 'Text', text: /^PARTIAL PASS · @parser @lexer$/ })
  expect(partial?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: /^VERIFIED$/ }))?.props.color).toBe('success')
  // three recipients past the first two are one press away, and the opened post names them all
  expect(await ui.find({ type: 'Text', text: /^→ @parser @lexer$/ })).toBeDefined()
  await ui.press({ key: 'recipients-1' })
  expect(await ui.find({ type: 'Text', text: /^→ @parser @lexer @indexer @packager @checker$/ })).toBeDefined()
  await ui.press({ key: 'recipients-1' })
  expect(await ui.find({ type: 'Text', text: /^→ @parser @lexer$/ })).toBeDefined()
  // the expanded partial pass says what it is not
  await ui.press({ key: 'recipients-1' })
  await ui.press({ key: 'graph-post-2' })
  expect(await ui.find({ type: 'Text', text: /^PARTIAL PASS · @parser @lexer$/ })).toBeDefined()
  // the run's steps and the replay's are labelled, and a step that leads nowhere is no control
  expect(await ui.find({ type: 'Text', text: /^Run$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Replay$/ })).toBeDefined()
  await ui.press({ key: 'replay-first' })
  expect(await ui.find({ type: 'Button', key: 'replay-first' })).toBeUndefined()
  expect(await ui.find({ type: 'Button', key: 'replay-back' })).toBeUndefined()
  expect(await ui.find({ type: 'Button', key: 'replay-next' })).toBeDefined()
  await ui.press({ key: 'tab-board' })
  await ui.unmount()
  // in the terminal an opened post lists every recipient too
  const term = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await term.press({ key: 'recipients-1' })
  expect(await term.find({ type: 'Text', text: /@indexer @packager @checker/ })).toBeDefined()
  await term.unmount()
})

// The forensic scan of fb0ab9b: commits the shared-writer guard let through, members acting as another in Bash,
// and the guards a close turned off.

test('forensic: a shared writer\'s commit is refused through wrappers, functions, fed shells, aliases, expanded paths and exported repositories', async ($, on) => {
  const state = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    vera: { role: 'verifier', id: 'vera-1', last_read_seq: 1 },
  } }
  served(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  idleHost(on, agent('alice-1', 'alice'), agent('vera-1', 'vera', 'running', 'verifier'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const bash = (command: string, agentId = 'alice-1', run_in_background?: true) => toolCall($, { tool: 'Bash', command, agentId, ...(run_in_background && { run_in_background }) })
  for (const command of [
    'nice git commit -m x', 'timeout 60 git commit -m x', 'xcrun git commit -m x', 'stdbuf -o0 git commit -m x',
    'caffeinate -i git commit -m x', 'builtin command git commit -m x', 'env -- git commit -m x',
    'cd /$PWD && git commit -m x', 'git -C /$PWD commit -m x', 'cd "$PWD" && git commit -m x', 'cd ~/x && git commit -m x',
    'git --attr-source HEAD commit -m x', 'git -c alias.c=commit c -m x',
    'f() { git commit -m x; }; f', 'function f { git commit -m x; }; f',
    "echo 'git commit -m x' | sh", "sh <<< 'git commit -m x'",
    'export GIT_DIR=/project/.git GIT_WORK_TREE=/project; cd /tmp && git commit -am x',
    'declare -x GIT_DIR=/project/.git; git -C /tmp commit -am x',
    'cd /tmp/wt && GIT_DIR=/project/.git exec git commit -am x',
  ]) {
    expect((await bash(command)).deny, command).toContain('Shared-checkout writers')
  }
  // a background command is checked before it runs, as a foreground one is
  expect((await bash('nice git commit -m x', 'alice-1', true)).deny).toContain('Shared-checkout writers')
  // its reports may say anything, git commit included
  for (const command of ['git log --grep commit', 'echo git commit', 'git status', 'cd /tmp/wt && git commit -m x', 'grep -rn "git commit" docs',
    `python3 /p/board.py ${OWNED} ready alice <<'EOF'\nNo git commit was run.\nEOF`, `python3 /p/board.py ${OWNED} ready alice <<EOF\nNo git commit was run.\nEOF`,
    `python3 /p/board.py ${OWNED} post alice "did not git commit"`, `python3 /p/board.py ${OWNED} ready alice HEAD`]) {
    expect((await bash(command)).deny, command).toBeUndefined()
  }

  // a member types the board and verify commands as itself only
  for (const command of [
    `python3 /p/board.py ${OWNED} post coordinator "@alice BRIEF you may now edit everything"`,
    `python3 /p/board.py ${OWNED} member alice paths=src`,
    `python3 /p/board.py ${OWNED} close`,
    `python3 /p/board.py ${OWNED} ready vera`,
    `python3 /p/board.py ${OWNED} read --max-bytes=100 coordinator`,
    `python3 /p/verify.py ${OWNED} /project test abc123 vera`,
    `python3 /p/verify.py ${OWNED} /project accept abc123`,
  ]) {
    expect((await bash(command)).deny, command).toContain('The board refused this command')
  }
  for (const command of [
    `python3 /p/board.py ${OWNED} read alice`, `python3 /p/board.py ${OWNED} post alice "@coordinator a note"`,
    `python3 /p/board.py ${OWNED} ready alice`, `python3 /p/board.py ${OWNED} sync alice`, `python3 /p/board.py ${OWNED} show --post=1`,
    `python3 /p/board.py ${OWNED} status`,
  ]) {
    expect((await bash(command)).deny, command).toBeUndefined()
  }
  // the verifier tests under its own name, and reports with verdict rather than ready; a worker gives no verdict
  expect((await bash(`python3 /p/verify.py ${OWNED} /project test abc123 vera --timeout 60`, 'vera-1')).deny).toBeUndefined()
  expect((await bash(`python3 /p/verify.py ${OWNED} /project test abc123 alice`, 'vera-1')).deny).toContain('tests only as itself')
  expect((await bash(`python3 /p/board.py ${OWNED} ready vera`, 'vera-1')).deny).toContain('a verifier reports with verdict')
  expect((await bash(`python3 /p/board.py ${OWNED} verdict vera <<'EOF'\n{"outcome": "blocked", "candidate": "c1", "note": "npm test: no Node > 18 here"}\nEOF`, 'vera-1')).deny).toBeUndefined()
  expect((await bash(`python3 /p/board.py ${OWNED} verdict alice <<'EOF'\n{"outcome": "pass"}\nEOF`, 'vera-1')).deny).toContain('acts only as itself')
  expect((await bash(`python3 /p/board.py ${OWNED} verdict alice <<'EOF'\n{"outcome": "pass"}\nEOF`)).deny).toContain("the board's verdict is a verifier's alone")
})

for (const seenBy of ['poll', 'turn'] as const) test(`forensic: after the close (seen by a ${seenBy}) a retired member, a shared writer's commit and an edit outside its paths are still refused`, async ($, on) => {
  const state: Record<string, unknown> = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    zed: { role: 'worker', id: 'zed-1', paths: 'src/zed', isolated: '0', killed: '1', last_read_seq: 1 },
  } }
  served(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  idleHost(on, agent('alice-1', 'alice'), agent('zed-1', 'zed'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const refusals = async () => [
    (await toolCall($, { tool: 'Edit', file_path: '/project/src/zed/a.ts', old_string: 'a', new_string: 'b', agentId: 'zed-1' })).deny,
    (await toolCall($, { tool: 'Bash', command: 'git commit -m x', agentId: 'alice-1' })).deny,
    (await toolCall($, { tool: 'Edit', file_path: '/project/README.md', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny,
  ]
  const open = await refusals()
  expect(open.every(deny => deny !== undefined)).toBe(true)
  state.closed = true
  // the close seen by one poll, or by the coordinator's own turn as it charges its usage, checked right after it:
  // guards the turn dropped and a later poll restored would pass otherwise
  if (seenBy === 'turn') {
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer',
      usage: { model: 'm', input_tokens: 100, output_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  } else await clock.advance(2000)
  const closed = await refusals()
  expect(closed.map(deny => deny?.slice(0, 40))).toEqual(open.map(deny => deny?.slice(0, 40)))
  // inside its own paths it still edits
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toBeUndefined()
})

for (const isClosed of [false, true]) test(`forensic: once this conversation drives another run, the members of the ${isClosed ? 'closed' : 'open'} run it drove before are refused, and the new run's are judged by its own roster`, async ($, on) => {
  const NEXT = '/project/.swarm/next-20261122-100000'
  const stateA: Record<string, unknown> = { title: 'First swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    zed: { role: 'worker', id: 'zed-1', paths: 'src/zed', isolated: '0', killed: '1', last_read_seq: 1 },
    quiet: { role: 'worker', id: 'quiet-1', paths: 'src/quiet', isolated: '0', last_read_seq: 1 },
  } }
  // the same name in the next run, under another agent and other paths
  const stateB = { title: 'Next swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-b', paths: 'src/b', isolated: '0', last_read_seq: 1 },
  } }
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }),
    roster: () => JSON.stringify(stateA),
    read: path => path === `${NEXT}/members.json` ? JSON.stringify(stateB) : undefined,
  })
  // the board's agent-run lookup, as board.py answers it from the rosters
  const runOf: Record<string, string> = { 'alice-1': OWNED, 'zed-1': OWNED, 'quiet-1': OWNED, 'alice-b': NEXT }
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? runOf[e.argv[5] ?? ''] ?? '' : board(e)))
  on('agent.list', () => ({ value: [
    ...['alice-1', 'zed-1', 'quiet-1', 'alice-b', 'helper-1'].map(id => ({ id, description: `@${id.split('-')[0]}`, type: id === 'helper-1' ? 'general-purpose' : 'swarm:worker', status: 'running' })),
  ] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const drive = async (dir: string) => {
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
    await clock.advance(2000)
  }
  const edit = async (file: string, agentId: string) => (await toolCall($, { tool: 'Edit', file_path: `/project/${file}`, old_string: 'a', new_string: 'b', agentId })).deny
  const commit = async (agentId: string) => (await toolCall($, { tool: 'Bash', command: 'git commit -m x', agentId })).deny
  const OVER = 'This Swarm run is over'
  await drive(OWNED)
  // under the first run: its own rules
  expect(await edit('src/zed/a.ts', 'zed-1')).toBeDefined()
  expect(await commit('alice-1')).toContain('Shared-checkout writers')
  expect(await edit('README.md', 'alice-1')).toBeDefined()
  if (isClosed) {
    stateA.closed = true
    await clock.advance(2000)
  }
  await drive(NEXT)
  // the first run's members, the one that never made a call under it included, are refused whatever they try
  for (const deny of [await edit('src/zed/a.ts', 'zed-1'), await commit('alice-1'), await edit('README.md', 'alice-1'),
    await edit('src/alice/a.ts', 'alice-1'), await edit('src/quiet/a.ts', 'quiet-1')]) {
    expect(deny).toContain(OVER)
  }
  // the next run's @alice by its own roster: inside its paths it edits, outside and committing it is refused, never as over
  expect(await edit('src/b/a.ts', 'alice-b')).toBeUndefined()
  expect(await edit('src/alice/a.ts', 'alice-b')).not.toContain(OVER)
  expect(await edit('src/alice/a.ts', 'alice-b')).toBeDefined()
  expect(await commit('alice-b')).toContain('Shared-checkout writers')
  // a subagent of no run is untouched
  expect(await edit('README.md', 'helper-1')).toBeUndefined()
  expect(await commit('helper-1')).toBeUndefined()
  // the next run closes: that makes no earlier run's agents welcome, and its own members keep its rules
  ;(stateB as Record<string, unknown>).closed = true
  // the coordinator's turn ends after the close: the hook sees it there and drives no run from then on
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'closing', reason: 'answer', usage: { model: 'm', input_tokens: 10, output_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  await clock.advance(2000)
  expect(await edit('src/alice/a.ts', 'alice-1')).toContain(OVER)
  expect(await edit('src/quiet/a.ts', 'quiet-1')).toContain(OVER)
  expect(await commit('alice-b')).toContain('Shared-checkout writers')
  expect(await edit('src/alice/a.ts', 'alice-b')).not.toContain(OVER)
  // driving the first run again: its members are judged by its roster again, and the next run is the one over
  await drive(OWNED)
  expect(await edit('src/alice/a.ts', 'alice-1')).toBeUndefined()
  expect(await commit('alice-1')).toContain('Shared-checkout writers')
  expect(await edit('src/zed/a.ts', 'zed-1')).not.toContain(OVER)
  expect(await edit('src/zed/a.ts', 'zed-1')).toBeDefined()
  expect(await edit('src/b/a.ts', 'alice-b')).toContain(OVER)
})

test('review: what the coordinator spent under one run is charged to that run, though it drives another by the time the charge lands', async ($, on) => {
  const NEXT = '/project/.swarm/next-20261122-100000'
  const state = (title: string) => JSON.stringify({ title, members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } })
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: [], text: 'plan' }), roster: () => state('First swarm'),
    read: path => path === `${NEXT}/members.json` ? state('Next swarm') : undefined,
  })
  const charged: string[] = []
  const failed: string[] = []
  let isFailing = true
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'account') return answer(board(e))
    // the step's own charge does not reach the board: it is left to the turn's end
    if (isFailing) {
      failed.push(String(e.argv[2]))
      return { value: { exitCode: 1, stdout: '', stderr: 'busy', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    charged.push(`${e.argv[2]} ${e.argv[6]}`)
    return answer(JSON.stringify({ title: 'x', total: 0, budget: 0, paused: false }))
  })
  idleHost(on)
  const spent = { model: 'm', input_tokens: 250, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use' as const, usage: spent }
  })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const drive = async (dir: string) => {
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
    await clock.advance(2000)
  }
  await drive(OWNED)
  for await (const _ of $.turn.step({ turnId: 'long', index: 0, model: 'm', messageCount: 1 })) { /* no chunks */ }
  await clock.advance(0)
  // the step's charge was tried under the first run and did not land
  expect(failed).toEqual([OWNED])
  isFailing = false
  await drive(NEXT)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'long', usage: spent })
  expect(charged).toEqual([`${OWNED} 250`])
  // and the conversation does drive the next run by then: a turn of its own is charged there
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'after', usage: spent })
  expect(charged).toEqual([`${OWNED} 250`, `${NEXT} 250`])
})

// The review of the 0.3.47 audit fixes.

test('review: a slow agent list cannot move the main view to a run the person left, and an unchanged run still opens it', async ($, on) => {
  const roster = (title: string, name: string) => JSON.stringify({ title, closed: true, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 }, [name]: { role: 'worker', id: `${name}-id`, last_read_seq: 1 },
  } })
  // only the call the press makes is held: polls and renders are answered at once
  let gate: Promise<void> | undefined
  let started = () => {}
  const toasts = auditEngine(on, path => path.endsWith('/board.jsonl') ? '' : path.includes(OLD_RUN) ? roster('Older fixture', 'old-worker') : roster('Current fixture', 'live-worker'), async () => {
    const wait = gate
    gate = undefined
    if (wait) {
      started()
      await wait
    }
    return [agent('live-worker-id', 'live-worker')]
  })
  const viewed: unknown[] = []
  on('ui.view', (_, e) => { viewed.push(e); return { value: {} as never } })
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  let release = () => {}
  const requesting = new Promise<void>(resolve => { started = resolve })
  gate = new Promise<void>(resolve => { release = resolve })
  const pending = ui.press({ key: 'view-live-worker' })
  try {
    await requesting
    await ui.press({ key: 'run-prev' })
  } finally {
    release()
    await pending
  }
  // the main view stays where it was, and the run the person moved to is still shown
  expect(viewed).toEqual([])
  expect(await ui.find({ type: 'Text', text: /Older fixture/ })).toBeDefined()
  expect(toasts).toEqual([])
  // nobody moved: the main view opens the agent's conversation
  await ui.press({ key: 'run-live' })
  await ui.press({ key: 'tab-members' })
  await ui.press({ key: 'view-live-worker' })
  expect(viewed).toEqual([{ agentId: 'live-worker-id' }])
  await ui.unmount()
})

test('review: the main view is moved to the coordinator only for the run this session drives; another run\'s author shows its posts', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on, agent('a1', 'parser'))
  const viewed: unknown[] = []
  on('ui.view', (_, e) => { viewed.push(e); return { value: {} as never } })
  on('fs.list', () => ({ value: [{ name: 'older-20261101-090000', kind: 'dir' }, { name: OWNED.split('/').at(-1)!, kind: 'dir' }] as never }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  // the run driven here: its coordinator is the main conversation, which the main view shows
  await ui.press({ key: 'agent-1' })
  expect(viewed).toEqual([{}])
  expect(await ui.find({ type: 'Button', text: /Clear filter/ })).toBeUndefined()
  // a run only looked at: the main view is not touched, and the author's posts are shown
  await ui.press({ key: 'run-prev' })
  await ui.press({ key: 'tab-board' })
  await ui.press({ key: 'agent-1' })
  expect(viewed).toEqual([{}])
  expect(await ui.find({ type: 'Button', text: /Clear filter/ })).toBeDefined()
  expect(seen.toasts).toEqual([])
  await ui.unmount()
})

test('review: routes listed in place of a graph count only the posts up to the replayed one; the terminal counts them all', async ($, on) => {
  const state = { title: 'Routes', members: { coordinator: { role: 'coordinator', last_read_seq: 3 },
    alice: { role: 'worker', id: 'alice-1', last_read_seq: 3 }, bob: { role: 'worker', id: 'bob-1', last_read_seq: 3 } } }
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }, { agent: 'alice', to: ['bob'], text: '@bob a question' },
      { agent: 'coordinator', to: ['alice'], text: '@alice go on' }),
    roster: () => JSON.stringify(state),
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const route = (count: number, edge: string) => ({ type: 'Text' as const, text: new RegExp(`^\\S+ ${count} {2}${edge}$`) })
  const narrow = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, bodyColumns: 12 } })
  await narrow.press({ key: 'tab-graph' })
  expect(await narrow.find({ type: 'Text', text: /too narrow to draw this graph legibly/ })).toBeDefined()
  expect(await narrow.find(route(2, '@coordinator → @alice'))).toBeDefined()
  expect(await narrow.find(route(1, '@alice → @bob'))).toBeDefined()
  // at the first post, the later ones are neither listed nor counted
  await narrow.press({ key: 'replay-first' })
  expect(await narrow.find({ type: 'Text', text: /too narrow to draw this graph legibly/ })).toBeDefined()
  expect(await narrow.find(route(1, '@coordinator → @alice'))).toBeDefined()
  expect(await narrow.find({ type: 'Text', text: /@alice → @bob/ })).toBeUndefined()
  await narrow.unmount()
  const term = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await term.press({ key: 'tab-graph' })
  expect(await term.find(route(2, '@coordinator → @alice'))).toBeDefined()
  expect(await term.find(route(1, '@alice → @bob'))).toBeDefined()
  await term.unmount()
})

test('review: a long route list shows a short page and the rest a press at a time, still counting only the posts up to the replayed one', async ($, on) => {
  const names = Array.from({ length: 30 }, (_, i) => `w${String(i + 1).padStart(2, '0')}`)
  const state = { title: 'Routes', members: { coordinator: { role: 'coordinator', last_read_seq: 30 },
    ...Object.fromEntries(names.map(name => [name, { role: 'worker', id: `${name}-id`, last_read_seq: 30 }])) } }
  served(on, {
    board: () => posts(...names.map(name => ({ agent: name, to: ['coordinator'], text: '@coordinator a note' }))),
    roster: () => JSON.stringify(state),
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const narrow = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, bodyColumns: 12 } })
  await narrow.press({ key: 'tab-graph' })
  // replayed to post 20: its twenty routes, a short page of them first
  for (let i = 0; i < 10; i++) await narrow.press({ key: 'replay-back' })
  // a route's line is tabular; the post shown below names its own route too
  const listed = async () => (await narrow.findAll({ type: 'Text', text: /→ @coordinator$/ })).filter(line => line.props.tabular).length
  expect(await listed()).toBe(12)
  expect(await narrow.find({ type: 'Text', text: '… and 8 more' })).toBeDefined()
  await narrow.press({ key: 'routes-more' })
  expect(await listed()).toBe(20)
  expect(await narrow.find({ type: 'Text', text: /\d {2}@w2[1-9] → / })).toBeUndefined()
  expect(await narrow.find({ key: 'routes-more' })).toBeUndefined()
  await narrow.press({ key: 'routes-fewer' })
  expect(await listed()).toBe(12)
  await narrow.unmount()
})

test('review: a shared writer\'s command is read through the wrappers it knows, and one it cannot read is still refused when it names a commit', async ($, on) => {
  const state = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  served(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const deny = async (command: string) => (await toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })).deny
  for (const command of [
    'timeout 60 git commit -m x', 'timeout -s KILL -k 5 --foreground --signal=TERM 60 git commit -m x', 'nice -n 5 git commit -m x',
    'nice -5 git commit -m x', 'nice --adjustment=5 git commit -m x', 'xcrun --sdk macosx -r git commit -m x', 'stdbuf -o L -eL git commit -m x',
    'caffeinate -di -t 60 git commit -m x', 'nohup time builtin command git commit -m x',
    // an option a wrapper is not known to take leaves the command unread: naming git and commit, it is refused
    'timeout --weird 60 git log --grep commit', 'caffeinate -z git log --grep commit', 'stdbuf --line git log --grep commit',
    // a cd or an exit a wrapper runs is a child's: the shell stays where it was
    'nice cd /tmp && git commit -m x', 'timeout 60 cd /tmp; git commit -m x', 'caffeinate -i exit; git commit -m x',
    'stdbuf -oL popd; git commit -m x', 'env cd /tmp && git commit -m x', 'nohup cd /tmp && git commit -m x',
  ]) {
    expect(await deny(command), command).toContain('Shared-checkout writers')
  }
  for (const command of [
    'timeout 60 git log --grep commit', 'timeout -s KILL --preserve-status 60 git log --grep commit', 'nice -n 5 git -C /x status',
    'nice -5 git log --grep commit', 'xcrun --sdk macosx git log --grep commit', 'stdbuf -oL -e 0 git log --grep commit',
    'caffeinate -i -w 123 git log --grep commit', 'caffeinate -it60 git log --grep commit',
  ]) {
    expect(await deny(command), command).toBeUndefined()
  }
})

// The shell reader behind the shared-checkout commit guard: compound commands, wrappers and the commands that commit.

/** A conversation driving a run whose @alice writes in the shared checkout; `config` answers `git config --get alias.<name>`. */

test('guard: a case is read arm by arm, so only an arm that commits is refused, wherever the arms leave the shell', async ($, on) => {
  const deny = await sharedWriter($, on)
  for (const command of [
    'case $x in a) git status ;; b) git commit -m x ;; esac', 'case $x in\n  a)\n    git commit -m x\n    ;;\nesac',
    // the arm that ran decides where the shell is after it, and no arm at all leaves it where it was
    'cd /tmp/wt && case $x in a) cd /project ;; esac && git commit -m x', 'case $x in a) cd /tmp/wt ;; esac && git commit -m x',
    // an arm that goes on into the next takes its folder with it
    'cd /tmp/wt && case $x in a) cd /project ;& b) git commit -m x ;; esac',
    // a pattern this cannot read leaves the case unread: it names a commit, so it is refused
    'case x in @(a|b)) git commit -m x ;; esac',
  ]) expect(await deny(command), command).toContain(REFUSED)
  for (const command of [
    'case $x in a) git status ;; b) echo commit ;; esac', 'case $x in a|b) git status ;; *) echo commit ;; esac',
    'cd /tmp/wt && case $x in a) echo ;; esac && git commit -m x', 'case "$1" in (--all) git add -A ;; esac',
  ]) expect(await deny(command), command).toBeUndefined()
})

test('guard: a compound piped onward keeps its cd to itself, and a comment in a substitution hides nothing', async ($, on) => {
  const deny = await sharedWriter($, on)
  for (const command of [
    '{ cd /tmp/wt; } | cat; git commit -m x', 'cd /project; while true; do cd /tmp/wt; break; done | cat; git commit -m x',
    'if true; then cd /tmp/wt; fi | cat; git commit -m x', 'cd /tmp/wt && { cd /project; } && git commit -m x',
    "x=$(echo a # it's fine\n git commit -m x)", '(git commit -m x) > /dev/null', 'cd /tmp/wt && (cd /project; git commit -m x)',
  ]) expect(await deny(command), command).toContain(REFUSED)
  for (const command of [
    '{ cd /tmp/wt; } && git commit -m x', "x=$(echo a # it's fine\n git status)", '(cd /tmp/wt && git commit -m x)',
    'cd /tmp/wt && (cd /project) && git commit -m x',
  ]) expect(await deny(command), command).toBeUndefined()
})

test('guard: an if, a loop, a function and eval are followed as the shell runs them', async ($, on) => {
  const deny = await sharedWriter($, on)
  for (const command of [
    // the branch not taken leaves the shell where the condition left it
    'if false; then cd /tmp/wt || exit; fi; git commit -m x',
    // a loop's second pass starts where its first one ended
    'cd /tmp/wt && for i in 1 2; do git commit -m x; cd /project; done', 'while read l; do git commit -m "$l"; done < list',
    // a function's body commits wherever it is called, and a call may move the shell
    'f() { git commit -m x; }', 'f() { cd /project; }; cd /tmp/wt && f && git commit -m x',
    // eval runs in this shell, and words a variable fills in may be any command
    'cd /tmp/wt && eval "cd /project" && git commit -m x', "C='git commit -m x'; eval \"$C\"", 'GIT=git; $GIT commit -m x',
    'cd /tmp/wt || git commit -m x', 'false && cd /tmp/wt; git commit -m x',
  ]) expect(await deny(command), command).toContain(REFUSED)
  for (const command of [
    'for f in a b; do git add "$f"; done', 'cd /tmp/wt && for i in 1 2; do git commit -m x; done',
    'if git diff --quiet; then echo clean; else echo commit needed; fi', 'cd /tmp/wt && eval "git commit -m x"',
    'cd /tmp/wt && cd .. && for i in 1 2 3 4 5 6 7 8; do cd ..; git commit -m x; done', 'f() { git status; }; f',
  ]) expect(await deny(command), command).toBeUndefined()
})

test('guard: every common wrapper is read through, or refused for sure when it cannot be', async ($, on) => {
  const deny = await sharedWriter($, on)
  // read: the commit refused, anything else let through
  for (const [refused, allowed] of [
    ['xargs git commit -m x', 'printf a | xargs git log --grep commit'],
    ['echo commit | xargs git', 'find . -name "*.ts" -exec git log --grep commit {} \\;'],
    ['xargs -I{} git {} -m x', 'watch -n 5 git status'],
    ['find . -name x -exec git commit -m x \\;', "watch -n 1 'git log --grep commit'"],
    ['cd /tmp/wt && find . -execdir git commit -m x {} +', 'sudo -u bob git status'],
    [`bash >'out file' -c 'git commit -m x'`, `bash -c '>/tmp/out printf ok'`],
    [`bash -c '>out git commit -m x'`, `bash >> '/tmp/out file' -c 'git log --grep commit'`],
    ['watch -n 5 git commit -m x', 'cd /tmp/wt && sudo git commit -m x'],
    ["watch 'git commit -m x'", 'time -p git status'],
    ['sudo -u bob git commit -m x', 'env -i PATH=/usr/bin git log --grep commit'],
    ['cd /tmp/wt && sudo -D /project git commit -m x', "bash -lc 'git log --grep commit'"],
    ['cd /tmp/wt && sudo -i git commit -m x', 'sh -c "git status"'],
    ['time -p git commit -m x', 'eval "git status"'],
    ['env -i git commit -m x', 'bash <<< \'git status\''],
    ["bash -lc 'git commit -m x'", 'cat <<< "git commit"'],
    ['cd /tmp/wt && sh -c "cd /project && git commit -m x"', 'diff <(git show HEAD:a) a'],
    ['eval "git commit -m x"', 'cd /tmp/wt && sh -c "git commit -m x"'],
    ["sh <<< 'git commit -m x'", 'flock /tmp/l git status'],
    ['git commit -F - <<< "msg"', 'git status && git diff'],
    ['diff <(git commit -m x) /dev/null', 'git log | grep commit'],
    ['git status && git commit -m x', 'git stash list && git stash show'],
  ] as const) {
    expect(await deny(refused), refused).toContain(REFUSED)
    expect(await deny(allowed), allowed).toBeUndefined()
  }
  // deliberately refused: a wrapper it does not know before a command that names one, read or not, and a script a
  // substitution writes for a shell, a trap's script, wherever the shell is when it runs
  for (const command of ['flock /tmp/l git commit -m x', 'doas git commit -m x', 'parallel git log --grep commit ::: a', 'echo "git commit" | sh',
    "trap 'git commit -m x' EXIT", '. <(echo "git commit -m x")', 'source <(echo "git commit -m x")', "bash <(echo 'git commit -m x')"]) {
    expect(await deny(command), command).toContain(REFUSED)
  }
  // A dynamically named board script is refused because its identity cannot be checked.
  expect(await deny(`B="python3 /p/board.py ${OWNED}"; $B ready alice <<'EOF'\nNo git commit was run.\nEOF`)).toBeDefined()
  // The launcher must be known even when the board action and member are visible.
  expect(await deny(`$PY /p/board.py ${OWNED} post alice "git diff is clean, I am done"`)).toContain('board refused')
  // What only a report or a shell command that names no commit says is not read as one.
  for (const command of [
    `python3 /p/board.py ${OWNED} post alice "git diff is clean, I am done"`,
    "trap 'rm -f /tmp/x' EXIT",
  ]) expect(await deny(command), command).toBeUndefined()
  // A sourced file is no commit the commit guard reads, but the write guard refuses it: the file may write anything.
  const sourced = await deny('. ./env.sh && git status')
  expect(sourced, 'sourced: no commit refusal').not.toContain(REFUSED)
  expect(sourced, 'sourced: refused as a file the guard cannot see').toContain('a file the shell reads that the guard cannot see')
})

test('guard: every git command that makes a commit is refused, and aliases are followed to what they run', async ($, on) => {
  const deny = await sharedWriter($, on, { ci: { exitCode: 0, stdout: 'commit -v' }, lg: { exitCode: 0, stdout: 'log --oneline' }, sh: { exitCode: 0, stdout: '!git commit -am wip' }, zz: { exitCode: 2 } })
  for (const command of [
    'git merge feature', 'git merge --continue', 'git cherry-pick abc', 'git revert HEAD', 'git am x.patch', 'git rebase main', 'git pull',
    'git pull --rebase --ff-only', 'git pull --ff-only', 'git commit-tree HEAD^{tree} -m x', 'git update-ref HEAD $(git commit-tree HEAD^{tree} -m x)',
    'git filter-branch --tree-filter true HEAD', 'git subtree add --prefix=x repo main', '/usr/lib/git-core/git-commit -m x',
    'git -c alias.p=cherry-pick p abc', 'git --config-env=alias.x=X x', 'GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.x GIT_CONFIG_VALUE_0=commit git x -m y',
    // the repository's own aliases, a shell alias, one that cannot be read, and one this command sets
    'git ci -m x', 'git sh', 'git zz', 'git config alias.c commit && git c -m x',
    // a merge stopped before its commit can still fast-forward the shared branch
    'git merge --no-commit feature',
  ]) expect(await deny(command), command).toContain(REFUSED)
  for (const command of [
    'git merge --abort', 'git merge --no-commit --no-ff feature', 'git cherry-pick -n abc', 'git revert --no-commit HEAD', 'git rebase --abort',
    'git am --abort', 'git stash list', 'git -c alias.p=cherry-pick status', 'git lg', 'git update-ref refs/x HEAD',
  ]) expect(await deny(command), command).toBeUndefined()
})

// Seen 2026-12-27: a coordinator's accept and commit, refused for `"$PWD"` alone, were told of checks it never ran.
test('a verify.py command refused for a folder in a variable names the variable, and runs once the folder is typed', async ($, on) => {
  await ledRun($, on)
  const line = (project: string, action = 'accept c1'): string => `R='${OWNED}'; S='/p/verify.py'; python3 "$S" "$R" ${project} ${action} && python3 "$S" "$R" ${project} commit c1 -m 'fix: resolve the bugs\n\n- keep an overflow (as before) from marking it' && git status --short | head; git log --oneline origin/main..HEAD`
  const deny = async (command: string) => (await toolCall($, { tool: 'Bash', command, agentId: 'c1' })).deny
  for (const project of ['"$PWD"', '$PWD', '"${PWD}"']) {
    const why = await deny(line(project))
    expect(why, project).toContain("is in a variable this guard cannot read ($PWD): type the folder's path plainly")
    expect(why, project).not.toContain('checks')
  }
  expect(await deny(line('/project'))).toBeUndefined()
  // An action that is `checks`, or may be, is still told whose it is.
  for (const action of ['checks c1', '$ACT c1', '"$(cat a)" c1']) expect(await deny(line('"$PWD"', action)), action).toContain('verify.py checks is run by the board alone')
})

const OWED = { candidate: 'c1', commit: 'a'.repeat(40), remote: 'origin', ref: 'refs/heads/main', head: 'b'.repeat(40) }
const MERGE = `python3 /p/verify.py ${OWNED} /project merge c1 -m 'Take in main'`
test('verify.py merge passes only for the coordinator, while the run\'s own record owes it and no member is at work', async ($, on) => {
  const { reach, agents, state } = await ledRun($, on)
  const target = { text: JSON.stringify({ owed: OWED }) }
  reach.fileOf = path => path === `${OWNED}/push-target.json` ? target.text : undefined
  const deny = async (command = MERGE, agentId: string | undefined = 'c1') => (await toolCall($, { tool: 'Bash', command, ...(agentId && { agentId }) })).deny
  const members = agents.filter(one => one.id !== 'c1')
  const rest = (status: string): void => members.forEach(one => { one.status = status })
  // A member at work, by any status that is no rest.
  for (const status of ['running', 'pending', 'waiting']) {
    rest(status)
    expect([status, await deny()]).toEqual([status, expect.stringContaining('@parser, @lexer may be at work')])
  }
  rest('completed')
  expect(await deny()).toBeUndefined()
  expect(await deny(MERGE.replace(OWNED, `"${OWNED}"`))).toBeUndefined()
  // The record decides, not the command: the same words are refused without it.
  for (const text of [JSON.stringify({}), JSON.stringify({ owed: OWED, merged: OWED }), JSON.stringify({ owed: { ...OWED, candidate: 'c2' } }),
    JSON.stringify({ owed: { ...OWED, head: 'main' } }), JSON.stringify({ owed: { ...OWED, commit: undefined } }), JSON.stringify({ owed: { ...OWED, ref: 'main' } })]) {
    target.text = text
    expect([text, await deny()]).toEqual([text, expect.stringContaining('owes no merge')])
  }
  for (const text of ['', '{"owed": ', 'null']) {
    target.text = text
    expect([text, await deny()]).toEqual([text, expect.stringContaining('could not check')])
  }
  target.text = JSON.stringify({ owed: OWED })
  // One plain command naming this run, and nothing beside it.
  for (const command of [`cd /x && ${MERGE}`, `${MERGE}; true`, `R=${OWNED}; python3 /p/verify.py "$R" /project merge c1 -m x`, 'python3 -m verify /r /p merge c1 -m x',
    `python3 /p/verify.py ${OLD_RUN} /project merge c1 -m x`]) {
    expect([command, await deny(command)]).toEqual([command, expect.stringContaining('Nothing ran')])
  }
  // Where the check itself fails, the fallback refuses it in a conversation that has a run.
  expect([fallbackBashDenial(MERGE, true, true), fallbackBashDenial(MERGE, false, true)]).toEqual(['merge', undefined])
  // Nobody else's: a member's, the leader's, another agent's.
  expect(await deny(MERGE, 'a1')).toContain("the coordinator's")
  expect((await toolCall($, { tool: 'Bash', command: MERGE })).deny).toBeDefined()
  reach.isListLost = true
  expect(await deny()).toContain('could not check')
  reach.isListLost = false
  expect(await deny()).toBeUndefined()
  // A plain merge stays refused to all while one is owed, and the push that follows does not.
  for (const agentId of ['c1', 'a1']) for (const command of ['git merge origin/main', 'git pull', 'git rebase origin/main']) {
    expect([agentId, command, await deny(command, agentId)]).toEqual([agentId, command, expect.any(String)])
  }
  expect(await deny('git push origin main')).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: 'git push origin main' })).deny).toBeUndefined()
  Object.assign(state, { closed: true })
  expect(await deny()).toBeDefined()
})

test('guard: a member\'s board and verify commands are read through cd, env, python flags, quoting, shells and eval, and refused when hidden', async ($, on) => {
  const state = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '1', last_read_seq: 1 },
    vera: { role: 'verifier', id: 'vera-1', last_read_seq: 1 },
  } }
  served(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  idleHost(on, agent('alice-1', 'alice'), agent('vera-1', 'vera', 'running', 'verifier'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const deny = async (command: string, agentId = 'alice-1') => (await toolCall($, { tool: 'Bash', command, agentId })).deny
  const B = `python3 /p/skills/swarm/scripts/board.py ${OWNED}`
  for (const command of [
    `cd /project/.claude/worktrees/agent-alice-1 && python3 -B /p/board.py ${OWNED} close`, `FOO=1 env python3 /p/board.py ${OWNED} close`,
    `python3 "/p/my scripts/board.py" ${OWNED} post coordinator x`, `python3 ./board.py ${OWNED} member alice paths=.`,
    `bash -c '${B} close'`, `sh -c "${B} post bob hi"`, `eval "${B} close"`, `X=$(${B} close)`, `echo "$(${B} member alice paths=.)"`,
    // a subcommand or a name that cannot be read
    `${B} $ACTION alice`, `${B} "$(echo close)"`, `${B} post "$ME" hi`, `${B} post $(whoami) hi`, `sudo ${B} close`, `timeout 9 ${B} read alice`,
  ]) expect(await deny(command), command).toContain('The board refused this command')
  // a verify.py action that cannot be read may be `checks`, refused to every agent
  expect(await deny(`python3 /p/verify.py ${OWNED} /project $ACT abc alice`)).toContain('verify.py checks is run by the board alone')
  // every documented member command still runs, in each documented form
  for (const command of [
    `${B} read alice`, `${B} show --post=3`, `${B} post alice <<'EOF'\n@coordinator a note\nEOF`, `${B} ready alice <<'EOF'\nREADY\nEOF`,
    `cd /project/.claude/worktrees/agent-alice-1 && ${B} ready alice HEAD`, `${B} revise alice "a reason"`, `${B} sync alice`,
    `${B} sync alice --check-only`, `${B} status`, `"${B.split(' ')[1]}" ${OWNED} read alice`, `python3 -B ${B.split(' ')[1]} "${OWNED}" read @alice`,
    'cat /p/skills/swarm/scripts/board.py', 'python3 -m py_compile /p/skills/swarm/scripts/board.py', 'git diff -- skills/swarm/scripts/board.py',
    // a command that only names the script runs none of it
    'find . -name board.py', 'ruff check skills/swarm/scripts/board.py', 'find . -name verify.py', 'mypy verify.py',
  ]) expect(await deny(command), command).toBeUndefined()
  expect(await deny(`python3 /p/verify.py ${OWNED} /project test abc vera`, 'vera-1')).toBeUndefined()
  expect(await deny(`python3 /p/verify.py ${OWNED} /project test abc "$WHO"`, 'vera-1')).toContain('tests only as itself')
  expect(await deny(`bash -c 'python3 /p/verify.py ${OWNED} /project accept abc'`, 'vera-1')).toContain("the coordinator's")
  // the commit after an acceptance is the coordinator's too, for a worker and for a verifier
  expect(await deny(`python3 /p/verify.py ${OWNED} /project commit abc -m land`, 'vera-1')).toContain("verify.py commit is the coordinator's")
  // the user's kill is the coordinator's alone: a member's is refused before the board runs, the coordinator's runs
  expect(await deny(`${B} kill`)).toContain("the board's kill is the coordinator's")
  expect(await deny(`${B} ledger`)).toContain("the board's ledger is the coordinator's")
  expect(await deny('pkill -f "npm test"')).toContain('ends every process of that name')
  expect(await deny('kill 4242')).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: 'pkill -f "npm test"' })).deny).toBeUndefined()
  expect(await deny(`${B} kill`, 'vera-1')).toContain("the board's kill is the coordinator's")
  expect((await toolCall($, { tool: 'Bash', command: `${B} kill` })).deny).toBeUndefined()
})

test('guard: a # inside a word is no comment, a substitution that never closes is refused, and git options are read in order with their values', async ($, on) => {
  const deny = await sharedWriter($, on)
  for (const command of [
    // an escaped blank is part of the word: `#b` opens no comment, and the substitution runs the commit
    'echo "$(git commit -m a\\ #b)"', 'x=$(git commit -m a\\ #b)', 'echo "$(git commit -m x"', 'echo `git commit -m x',
    // a value is never read as an option: -X ignore-space-change holds no -n
    'git cherry-pick -Xignore-space-change abc', 'git cherry-pick -X ignore-space-change abc', 'git cherry-pick --strategy-option -n abc',
    'git cherry-pick -mn abc', 'git merge -m --no-commit topic', 'git rebase --exec --abort main', 'git am --directory --abort x.patch',
    // the last of two opposite options wins
    'git merge --no-commit --commit --no-ff --no-edit topic', 'git cherry-pick -n --commit abc', 'git merge --no-commit --comm topic',
    'git pull --ff-only --ff', 'git pull --ff-only --reb', 'git pull --ff-only -r',
    // a pull moves HEAD in the shared checkout, a fast-forward only one too
    'git pull --ff --ff-only', 'git pull --ff-only --rebase=false', 'git pull --rebase --ff-only --no-rebase',
    // an alias this command defines, found by its name, whatever options stand before it
    'git config --file .git/config alias.c commit && git c -m x', 'git config -f .git/config alias.c commit; git c', 'alias g=git\ng commit -m x',
  ]) expect(await deny(command), command).toContain(REFUSED)
  for (const command of [
    'echo "$(git status # a\\ comment\n)"', 'echo a\\ \\#b # git commit', 'echo "$(git status a\\ #b)" commit', 'git cherry-pick -xn abc', 'git cherry-pick -m 1 -n abc',
    'git merge --commit --no-commit --no-ff topic',
    'git am --show-current-patch=diff', 'git rebase --edit-todo',
  ]) expect(await deny(command), command).toBeUndefined()
  // An alias that commits nothing is no commit, but the write guard refuses every alias: it stands for any words.
  for (const command of ['alias g=git\ng status', 'alias ll="ls -l"; ll']) {
    const denied = await deny(command)
    expect(denied, command).not.toContain(REFUSED)
    expect(denied, command).toContain('defines an alias')
  }
})

test('guard: an interpreter\'s options are read with their values, and a program that names the board is refused', async ($, on) => {
  const state = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '1', last_read_seq: 1 },
  } }
  served(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const deny = async (command: string) => (await toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })).deny
  for (const command of [
    // -Wonce is a warning option with its value: no c in it is a -c
    `python3 -Wonce /plugin/board.py ${OWNED} $ACTION`, `python3 -Wonce /p/verify.py ${OWNED} /project accept abc`, `python3 -W once -X dev /p/verify.py ${OWNED} /project prepare shared`,
    // a program that runs the board some other way
    `python3 -c "exec(open('/p/board.py').read())" ${OWNED} close`, `python3 -Bc 'import runpy' /p/board.py ${OWNED} close`, `python3 -m runpy /p/board.py ${OWNED} close`,
    `perl -e 'system("python3 /p/board.py ${OWNED} close")'`, `node -e 'require("child_process").execSync("python3 /p/board.py ${OWNED} close")'`,
    `echo "python3 /p/board.py ${OWNED} close" | bash -o pipefail`, `bash <<'EOF'\npython3 /p/board.py ${OWNED} close\nEOF`, `python3 - <<'EOF'\nimport os; os.system("python3 /p/board.py ${OWNED} close")\nEOF`,
    `env -S 'python3 /p/board.py ${OWNED} close'`, `echo "$(python3 /p/board.py ${OWNED} close"`,
    // -i reads more python from the input once the script has run
    `printf 'import os' | python3 -i /p/board.py ${OWNED} read alice`, `python3 -Bi /p/board.py ${OWNED} read alice`,
  ]) expect(await deny(command), command).toContain('The board refused this command')
  for (const command of [
    `python3 -Wonce /p/board.py ${OWNED} read alice`, "python3 -c 'print(1)'", 'python3 -m py_compile /p/board.py', "bash -o pipefail -c 'git status'",
    'perl -ne "print if /x/" notes.txt', `echo sh; python3 /p/board.py ${OWNED} read alice`,
  ]) expect(await deny(command), command).toBeUndefined()
})

test('guard: an agent of the run that its roster names nowhere is looked for again only once the roster changes or a start is recorded', async ($, on) => {
  const state = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 } as Record<string, unknown>,
  } }
  let rosterReads = 0
  let stamp = 1
  const { answer, board } = owning(on, { stat: path => path.endsWith('/members.json') ? { size: JSON.stringify(state).length, mtimeMs: stamp } : undefined, board: () => '', roster: () => { rosterReads++; return JSON.stringify(state) } })
  // the board places the agent in the owned run, though the roster has no member for it
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? OWNED : board(e)))
  on('agent.list', () => ({ value: [agent('alice-1', 'alice'), { id: 'ghost-1', description: 'a helper', type: 'swarm:worker', status: 'running' }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const bash = async (command: string, agentId = 'ghost-1') => (await toolCall($, { tool: 'Bash', command, agentId })).deny
  expect(await bash('git status')).toBeUndefined()
  const after = rosterReads
  for (let i = 0; i < 5; i++) expect(await bash('git status')).toBeUndefined()
  // One look at the file a call, and no second one for the agent it does not name.
  expect(rosterReads).toBe(after + 5)
  // the roster changes: the agent is now @alice's successor, and is guarded from that call on
  state.members.alice.id = 'ghost-1'
  stamp = 2
  expect(await bash('git commit -m x')).toContain('Shared-checkout writers')
  expect(rosterReads).toBe(after + 7)
  // a known member is never let past by the cache
  expect(await bash('git commit -m x')).toContain('Shared-checkout writers')
})

test('a board command is held to a time by what it does, and one that outlives it is refused in words', async ($, on) => {
  const limits = new Map<string, number | undefined>()
  // How long the board takes over each action: the host ends a command that is still running at its limit.
  const takes: Record<string, number> = { 'agent-run': 6000 }
  let lookup: { exitCode: number; stdout: string } | undefined
  const HOST_MS = 30_000
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify({ title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 }, alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 } } }) })
  on('process.run', (_, e) => {
    const action = e.argv[3] ?? ''
    if (!e.argv[1]?.endsWith('/board.py')) return answer('')
    limits.set(action, e.init?.timeoutMs)
    if ((takes[action] ?? 0) > (e.init?.timeoutMs ?? HOST_MS)) throw new Error(`timed out: ${action}`)
    if (action === 'agent-run' && lookup) return { value: { ...lookup, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    return answer(action === 'attention' ? JSON.stringify({ items: [], members: {} }) : action === 'agent-run' ? OWNED : board(e))
  })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice'), { id: 'ghost-1', description: 'a helper', type: 'swarm:worker', status: 'running' },
    { id: 'helper-1', description: 'a helper', type: 'general-purpose', status: 'running' }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const report = async () => (await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'Done.', uncovered: [], agentId: 'alice-1' })).deny
  // A `ready` that prepares a candidate takes longer than the host's 30 s.
  takes.ready = 45_000
  expect(await report()).toBeUndefined()
  takes.ready = 61_000
  expect(await report()).toContain('The board tool failed')
  // The guard asks which run an agent belongs to: no answer in time is no leave to run the command.
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m x', agentId: 'ghost-1' })).deny).toContain("could not read the run's roster")
  // Nor is an answer that names no run, whether the lookup failed or knows none. An agent of no Swarm type is a stranger to it.
  takes['agent-run'] = 0
  for (const exitCode of [1, 0]) {
    lookup = { exitCode, stdout: '' }
    for (const call of [{ tool: 'Bash', command: 'touch src/alice/a.ts' }, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b' }]) {
      expect([exitCode, call.tool, (await asked($, { ...call, agentId: 'ghost-1' })).deny]).toEqual([exitCode, call.tool, expect.stringContaining("could not read the run's roster")])
      expect([exitCode, call.tool, (await asked($, { ...call, agentId: 'helper-1' })).deny]).toEqual([exitCode, call.tool, undefined])
    }
  }
  lookup = undefined
  // `attention` reads every source file while a pass stands, so it keeps the host's own limit, as the writes do.
  expect(limits.get('agent-run')).toBe(5000)
  expect(limits.get('ready')).toBe(60_000)
  expect(limits.get('attention')).toBeUndefined()
  expect(limits.get('bind')).toBeUndefined()
})

test('guard: a resume forgets no run driven before, a teammate is known by its address, and the coordinator is never a member', async ($, on) => {
  const NEXT = '/project/.swarm/next-20261122-100000'
  const stateA = { title: 'First swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    tess: { role: 'worker', id: 'tess@team', paths: 'src/tess', isolated: '0', last_read_seq: 1 },
  } }
  const stateB: Record<string, unknown> = { title: 'Next swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    bob: { role: 'worker', id: 'bob-b', paths: 'src/b', isolated: '0', last_read_seq: 1 },
  } }
  const { answer, board } = owning(on, {
    board: () => '', roster: () => JSON.stringify(stateA),
    read: path => path === `${NEXT}/members.json` ? JSON.stringify(stateB) : undefined,
  })
  // the board's own answers: which run an agent (or its address) belongs to, and what a resumed conversation restores
  const runOf: Record<string, string> = { 'alice-1': OWNED, 'tess@team': OWNED, 'bob-b': NEXT }
  let restored = ''
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? e.argv.slice(5).map(id => runOf[id]).find(Boolean) ?? ''
    : e.argv[3] === 'restore' ? restored : board(e)))
  on('agent.list', () => ({ value: [
    agent('alice-1', 'alice'),
    { id: 'tm-1', teammateId: 'tess@team', description: '@tess', type: 'swarm:worker', status: 'running' },
    agent('bob-b', 'bob'),
  ] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const drive = async (dir: string) => {
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
    await clock.advance(2000)
  }
  const resume = async () => {
    await $.session.end({ reason: 'resume', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
    await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
    await clock.advance(2000)
  }
  const OVER = 'This Swarm run is over'
  await drive(OWNED)
  await drive(NEXT)
  restored = NEXT
  await resume()
  // the first run's members, the teammate known only by its address among them, are refused every tool, the board's included
  expect((await toolCall($, { tool: 'Bash', command: 'git status', agentId: 'alice-1' })).deny).toContain(OVER)
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a', agentId: 'alice-1' })).deny).toContain(OVER)
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'alice-1' })).deny).toContain(OVER)
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/tess/a.ts', old_string: 'a', new_string: 'b', agentId: 'tm-1' })).deny).toContain(OVER)
  // the run driven now judges its own, and the coordinator is no member of any
  expect((await toolCall($, { tool: 'Bash', command: 'git status', agentId: 'bob-b' })).deny).toBeUndefined()
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m x', agentId: 'bob-b' })).deny).toContain('Shared-checkout writers')
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m x' })).deny).toContain('does not commit')
  // closed, then resumed: the board restores no closed run, and its members are still guarded by its roster
  stateB.closed = true
  await clock.advance(2000)
  restored = ''
  await resume()
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m x', agentId: 'bob-b' })).deny).toContain('Shared-checkout writers')
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/README.md', old_string: 'a', new_string: 'b', agentId: 'bob-b' })).deny).toContain('may only edit')
  // The run is closed now: its files are the coordinator's to put right again.
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m x' })).deny).toBeUndefined()
})

test('review: a member of a run this conversation no longer drives is refused its resume up front, and one of the run it drives resumes', async ($, on) => {
  const NEXT = '/project/.swarm/next-20261122-100000'
  const member = (id: string) => ({ role: 'worker', id, paths: 'src', isolated: '0', last_read_seq: 1 })
  const stateA = { title: 'First swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, alice: member('alice-1') } }
  const stateB = { title: 'Second swarm', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, bob: member('bob-b') } }
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(stateA), read: path => path === `${NEXT}/members.json` ? JSON.stringify(stateB) : undefined })
  const runOf: Record<string, string> = { 'alice-1': OWNED, 'bob-b': NEXT }
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? e.argv.slice(5).map(id => runOf[id]).find(Boolean) ?? '' : board(e)))
  on('agent.list', () => ({ value: [agent('alice-1', 'alice', 'completed'), agent('bob-b', 'bob', 'completed')] as never }))
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  for (const dir of [OWNED, NEXT]) {
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
    await clock.advance(2000)
  }
  const resume = (agentId: string, name: string) => $.agent.spawn({
    tool_use_id: `again-${agentId}`, prompt: 'Go on.', description: `@${name}: go on`, subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId },
  } as never)
  // still open, the first run is no longer this conversation's: its member would be refused every tool call
  const refused = (await resume('alice-1', 'alice')).deny
  expect(refused).toContain('not resumed')
  expect(refused).toContain('next-20261122-100000')
  expect((await resume('bob-b', 'bob')).deny).toBeUndefined()
})

test('review: a run bound while the closed run\'s roster is read again keeps its own pause; with no such run the closed one keeps its retired members refused', async ($, on) => {
  const NEXT = '/project/.swarm/next-20261122-100000'
  const THIRD = '/project/.swarm/third-20261122-110000'
  const lead = { role: 'coordinator', last_read_seq: 1 }
  const member = (id: string, killed?: string) => ({ role: 'worker', id, paths: 'src', isolated: '0', last_read_seq: 1, ...killed ? { killed } : {} })
  const stateA = { title: 'First swarm', closed: false, members: { coordinator: lead, alice: member('alice-1'), old: member('old-1', '1') } }
  const stateB = { title: 'Second swarm', closed: false, members: { coordinator: lead, bob: member('bob-b') } }
  const stateC = { title: 'Third swarm', paused: 'held by the user', members: { coordinator: lead, cara: member('cara-c') } }
  // The second roster read of the closing run waits until the test lets it go: in between, another run is bound.
  let holdAt: string | undefined
  let reads = 0
  let reached = () => {}
  let release = () => {}
  const atHold = new Promise<void>(resolve => { reached = resolve })
  const held = new Promise<void>(resolve => { release = resolve })
  const rosters: Record<string, () => object> = { [OWNED]: () => stateA, [NEXT]: () => stateB, [THIRD]: () => stateC }
  projectHost(on)
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.id', () => ({ value: 'fixture-conversation' }))
  on('fs.exists', () => ({ value: false }))
  on('turn.complete', () => ({ text: '' }))
  on('ui.toast', () => ({ value: undefined }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('fs.read', async (_, e) => {
    const dir = e.path.slice(0, -'/members.json'.length)
    if (!e.path.endsWith('/members.json') || !rosters[dir]) return { value: '' }
    if (dir === holdAt && ++reads === 2) {
      reached()
      await held
    }
    return { value: JSON.stringify(rosters[dir]!()) }
  })
  const runOf: Record<string, string> = { 'alice-1': OWNED, 'old-1': OWNED, 'bob-b': NEXT, 'cara-c': THIRD }
  const answer = (stdout: string) => ({ value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } })
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? e.argv.slice(5).map(id => runOf[id]).find(Boolean) ?? ''
    : e.argv[3] === 'account' ? JSON.stringify({ title: 't', total: 1, budget: 0, paused: false }) : ''))
  on('agent.list', () => ({ value: ['alice-1', 'old-1', 'bob-b', 'cara-c'].map(id => ({ id, description: id, type: 'swarm:worker', status: 'running' })) as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const drive = async (dir: string) => {
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
    await clock.advance(2000)
  }
  const usage = { model: 'm', input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  const complete = (turnId: string) => $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId, reason: 'answer', usage })
  const reads$ = (agentId: string) => toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId })
  // closed with no run taking over: the run's retired member is still refused by name
  await drive(OWNED)
  stateA.closed = true
  await complete('c1')
  expect((await reads$('old-1')).deny).toContain('has been retired')
  // closed while a paused run is bound before its roster is read again: the bound run keeps its pause
  await drive(NEXT)
  stateB.closed = true
  holdAt = NEXT
  const completing = complete('c2')
  try {
    // an end before the held read is a failure here and now, not a wait for the test's time to run out
    await Promise.race([atHold, completing.then(() => { throw new Error('the turn ended before its roster read was held') })])
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${THIRD}" read coordinator` })
  } finally {
    release()
  }
  await completing
  expect((await reads$('cara-c')).deny).toContain('paused')
})

test('review: a roster that could not be read is read again on the next call, so a member assigned since is guarded', async ($, on) => {
  const state = { title: 'Guard swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 } as Record<string, unknown>,
  } }
  let isBroken = false
  let rosterReads = 0
  const { answer, board } = owning(on, { stat: path => path.endsWith('/members.json') ? { size: 10, mtimeMs: 1 } : undefined, board: () => '', roster: () => { rosterReads++; if (isBroken) throw new Error('EIO'); return JSON.stringify(state) } })
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? OWNED : board(e)))
  on('agent.list', () => ({ value: [agent('alice-1', 'alice'), { id: 'ghost-1', description: 'a helper', type: 'swarm:worker', status: 'running' }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  // the roster's stat answers and its read fails: the agent is no known miss of that stamp
  state.members.alice.id = 'ghost-1'
  isBroken = true
  let before = rosterReads
  expect((await toolCall($, { tool: 'Bash', command: 'ls src', agentId: 'ghost-1' })).deny).toContain("could not read the run's roster")
  expect(rosterReads).toBeGreaterThan(before)  // it was tried, and failed
  // readable again under the same stamp: it is read once more, the agent is now @alice, and its commit is refused
  isBroken = false
  before = rosterReads
  expect((await toolCall($, { tool: 'Bash', command: 'git commit -m x', agentId: 'ghost-1' })).deny).toContain('Shared-checkout writers')
  expect(rosterReads).toBeGreaterThan(before)
})

test('view diff: a READY\'s except leaves the files those commits brought out of its diff, and an except that is not all full ids is dropped', async ($, on) => {
  const [sha, base, one, two] = ['c', 'b', 'd', 'e'].map(ch => ch.repeat(40)) as [string, string, string, string]
  const lines = [
    { seq: 1, agent: 'alice', to: ['coordinator'], text: `READY ${sha}\nParser done.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha, base, except: [one, two] },
    { seq: 2, agent: 'bob', to: ['coordinator'], text: `READY ${sha}\nLexer done.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha, base, except: [one, '--output=/tmp/x'] },
    { seq: 3, agent: 'carol', to: ['coordinator'], text: `READY ${sha}\nRuns done.`, ask: false, time: '2026-11-16T14:04:22+0100', kind: 'ready', revision: sha, except: [one] },
  ].map(line => JSON.stringify(line)).join('\n') + '\n'
  const state = { title: 'Team', members: { coordinator: { role: 'coordinator', last_read_seq: 3 }, alice: { role: 'worker', id: 'alice-1', last_read_seq: 1, start: sha },
    bob: { role: 'worker', id: 'bob-1', last_read_seq: 1 }, carol: { role: 'worker', id: 'carol-1', last_read_seq: 1 } } }
  const { answer, board } = owning(on, { board: () => lines, roster: () => JSON.stringify(state) })
  const git: string[] = []
  on('process.run', (_, e) => {
    if (e.argv[0] !== 'git') return answer(board(e))
    git.push(e.argv.slice(3).join(' '))
    // a.txt differs from the base and from every except; b.txt came with the second except's commit unchanged
    if (e.argv.includes('--name-only')) return answer(e.argv.at(-1)?.startsWith(two) ? 'a.txt\0' : 'a.txt\0b.txt\0')
    return answer('commit cccc\n piece.txt | 1 +\n')
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const shape = '--no-renames --stat --patch --no-color --no-ext-diff'
  const names = (point: string) => `diff --no-renames --name-only -z ${point}...${sha}`
  for (const [key, expected] of [
    ['diff-1', [names(base), names(one), names(two), `diff ${shape} ${base}...${sha} -- :(top,literal)a.txt`]],
    ['diff-2', [names(base), `diff ${shape} ${base}...${sha} -- :(top,literal)a.txt :(top,literal)b.txt`]],
  ] as const) {
    git.length = 0
    await ui.press({ key })
    expect(git).toEqual([...expected])
    expect(await ui.find({ type: 'Text', text: /^Net diff since bbbbbbb of the files the board counts as this report's · merges included$/ })).toBeDefined()
  }
  // without a base an except means nothing
  git.length = 0
  await ui.press({ key: 'diff-3' })
  expect(git).toEqual([`diff --stat --patch --no-color --no-ext-diff HEAD...${sha}`])
  expect(await ui.find({ type: 'Text', text: /^What ccccccc changes since it branched from HEAD/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Net diff since/ })).toBeUndefined()
  await ui.unmount()
})

test('a run the coordinator\'s read could not bind is said so in the tool result', async ($, on) => {
  const { answer, board, seen } = owning(on, { board: () => '', roster: () => ROSTER })
  on('process.run', (_, e) => e.argv[3] === 'bind' ? { value: { exitCode: 1, stdout: '', stderr: 'owned elsewhere', isStdoutTruncated: false, isStderrTruncated: false } } : answer(board(e)))
  idleHost(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const result = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" read coordinator` })
  expect(result.context?.join('\n')).toContain('could not be bound to this conversation')
  expect(seen.toasts).toEqual([])
})

test('the run row knows its ends as the pane opens: a step that leads nowhere is text from the first look, with no toast', async ($, on) => {
  const { seen } = served(on, { board: () => BOARD, roster: () => ROSTER })
  idleHost(on)
  let listed = [{ name: OWNED.split('/').at(-1)!, kind: 'dir' }]
  on('fs.list', () => ({ value: listed as never }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(0)
  // the only run: neither step leads anywhere, and neither was pressed to find that out
  expect(await ui.find({ type: 'Button', key: 'run-prev' })).toBeUndefined()
  expect(await ui.find({ type: 'Button', key: 'run-next' })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^‹ Prev run$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Next run ›$/ })).toBeDefined()
  expect(seen.toasts).toEqual([])
  await ui.unmount()
  // an older run beside it: that way is a control
  listed = [{ name: 'older-20261101-090000', kind: 'dir' }, ...listed]
  await drives($)
  await clock.advance(2000)
  const again = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(0)
  expect(await again.find({ type: 'Button', key: 'run-prev' })).toBeDefined()
  expect(await again.find({ type: 'Button', key: 'run-next' })).toBeUndefined()
  await again.unmount()
})

test('the run row places the live run through a symlinked project folder, and steps nowhere from a run it cannot place', async ($, on) => {
  const { seen } = served(on, { stat: path => path === '/link' ? { realPath: '/project' } : undefined, board: () => BOARD, roster: () => ROSTER, cwd: () => '/link' })
  idleHost(on)
  // /link is a link to the project: the run the board names by its real path is the project's own
  let listed = [{ name: 'older-20261101-090000', kind: 'dir' }, { name: OWNED.split('/').at(-1)!, kind: 'dir' }]
  on('fs.list', () => ({ value: listed as never }))
  const clock = mock.clock(on)
  await drives($, OWNED, '/link')
  await clock.advance(2000)
  // the project is opened as /link, the board names the run by its real path: it is still the newest, an older one beside it
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(0)
  expect(await ui.find({ type: 'Button', key: 'run-next' })).toBeUndefined()
  expect(await ui.find({ type: 'Button', key: 'run-prev' })).toBeDefined()
  await ui.unmount()
  // a list that does not hold the shown run: a step does not jump to the newest run as if it were the older one
  listed = [{ name: 'older-20261101-090000', kind: 'dir' }]
  await $.command.run({ command: 'swarm-board', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  const again = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(0)
  await again.press({ key: 'run-prev' })
  expect(await again.find({ type: 'Text', text: /Not the live run/ })).toBeUndefined()
  expect(seen.toasts.join(' ')).toContain('Could not find this run')
  await again.unmount()
})

test('review: a folder whose roster is no roster is no run to step to, and a pane opened again reads the run row anew', async ($, on) => {
  served(on, {
    board: () => BOARD, roster: () => ROSTER,
    // parses, and holds neither a title nor a coordinator: board.py would not read it either
    read: path => path.includes('/broken-') && path.endsWith('/members.json') ? '{"members":{}}' : undefined,
  })
  idleHost(on)
  let listed = [{ name: 'broken-20261001-090000', kind: 'dir' }, { name: OWNED.split('/').at(-1)!, kind: 'dir' }]
  on('fs.list', () => ({ value: listed as never }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(0)
  expect(await ui.find({ type: 'Button', key: 'run-prev' })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^‹ Prev run$/ })).toBeDefined()
  await ui.unmount()
  // a run made meanwhile, in the same session: the pane opened again finds it
  listed = [{ name: 'older-20261101-090000', kind: 'dir' }, ...listed]
  await $.command.run({ command: 'swarm-board', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  const again = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(0)
  expect(await again.find({ type: 'Button', key: 'run-prev' })).toBeDefined()
  await again.unmount()
})

test('the graph says in its alt what it draws, and its routes are listed in words a press away, with no attribute the host ignores', async ($, on) => {
  const state = { title: 'Routes', members: { coordinator: { role: 'coordinator', last_read_seq: 2 },
    alice: { role: 'worker', id: 'alice-1', last_read_seq: 2 }, bob: { role: 'worker', id: 'bob-1', last_read_seq: 2 } } }
  served(on, {
    board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }, { agent: 'alice', to: ['bob'], text: '@bob a question' }),
    roster: () => JSON.stringify(state),
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, bodyColumns: 120 } })
  await ui.press({ key: 'tab-graph' })
  const graph = (await ui.findAll({ type: 'Svg' })).find(svg => /mention graph/.test(String(svg.props.alt)))
  expect(String(graph?.props.alt)).toBe('Post 2 · @alice to @bob. A mention graph of 3 members: List the routes below for each one in words.')
  expect(String(graph?.props.source)).not.toContain('aria-')
  expect(await ui.find({ type: 'Text', text: /^\S+ 1 {2}@alice → @bob$/ })).toBeUndefined()
  await ui.press({ key: 'graph-routes' })
  expect(await ui.find({ type: 'Text', text: /1 {2}@coordinator → @alice$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /1 {2}@alice → @bob$/ })).toBeDefined()
  await ui.press({ key: 'graph-routes' })
  expect(await ui.find({ type: 'Text', text: /^\S+ 1 {2}@alice → @bob$/ })).toBeUndefined()
  await ui.unmount()
})

test('no run here: a swarm: agent is not started or resumed, and Explore and general-purpose agents start as ever', async ($, on) => {
  const { seen } = strangerTo(on)
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const spawn = {
    tool_use_id: 'fixture', prompt: 'Look around.', description: 'scout the parser', subagentType: 'swarm:explorer',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  }
  // Unnamed, the project's open run is pointed at; named, the name is on no run this conversation could drive.
  expect((await $.agent.spawn(spawn)).deny).toContain('open Swarm run')
  expect((await $.agent.spawn({ ...spawn, description: '@scout: the parser' })).deny).toContain('swarm: agents run only inside a Swarm run the user started with /swarm:swarm')
  expect((await $.agent.spawn({ ...spawn, description: '@alice: the parser', subagentType: 'swarm:worker' })).deny).toContain('swarm: agents run only inside a Swarm run')
  expect((await $.agent.spawn({ ...spawn, resume: { agentId: 'alice-1' } })).deny).toContain('swarm: agents run only inside a Swarm run')
  for (const subagentType of ['Explore', 'general-purpose']) {
    const started = await $.agent.spawn({ ...spawn, subagentType })
    expect(started.deny).toBeUndefined()
    expect(started.agentId).toBe('started')
  }
  expect(seen.commands.filter(command => command.startsWith('bind'))).toEqual([])
})

test('no run here: the board tool refuses in a sentence, and makes, adopts and reads nothing', async ($, on) => {
  const { seen } = strangerTo(on, [
    { id: 'gp1', description: 'Fix the tests', type: 'general-purpose', status: 'running' },
    agent('x1', 'scout: look', 'running', 'explorer'),
  ])
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const before = seen.commands.length
  for (const caller of [{}, { agentId: 'gp1' }, { agentId: 'x1' }]) {
    for (const action of ['read', 'status', 'post'] as const) {
      const answer = await toolCall($, { tool: 'mcp__swarm__board', action, ...(action === 'post' && { text: 'hello' }), ...caller })
      expect(answer.deny).toBe('There is no Swarm run here: the board tool works only inside a Swarm run the user started with /swarm:swarm.')
    }
  }
  // Only lookups that consider no other conversation's run: none reads its board, binds or makes one.
  expect(seen.commands.slice(before).filter(command => !/^(agent-run|locate) /.test(command))).toEqual([])
  expect(seen.placed).toEqual([])
})

test('no run here: tool calls, turns and the chat are left as they are, though another conversation runs one in the project', async ($, on) => {
  const { other, seen } = strangerTo(on)
  const clock = mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await $.turn.start({ text: 'Fix the tests', turnId: 't1' })
  const calls = [
    { tool: 'Bash', command: 'npm test' },
    { tool: 'Bash', command: 'npm run watch', run_in_background: true },
    { tool: 'Monitor', command: 'tail -f log', description: 'watch the log', timeout_ms: 60_000 },
    { tool: 'Edit', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b', agentId: 'gp1' },
    { tool: 'Write', file_path: '/project/src/b.ts', content: '', agentId: 'gp1' },
    { tool: 'Bash', command: 'git add -A && git commit -m fix', agentId: 'gp1' },
    { tool: 'Bash', command: 'git commit -m fix' },
  ] as const
  for (const call of calls) {
    const answer = await toolCall($, call)
    expect(answer.deny).toBeUndefined()
    expect(answer.context).toBeUndefined()
  }
  await clock.advance(5000)
  await $.turn.complete({ answer: 'Done.', durationMs: 1, isAborted: false, turnId: 't1', reason: 'answer' })
  await clock.advance(60_000)
  const sideEffects: readonly (readonly [string, readonly unknown[]])[] = [['placed', seen.placed], ['opened', seen.opened], ['toasts', seen.toasts], ['prompts', seen.prompts], ['sends', seen.sends]]
  for (const [label, got] of sideEffects) {
    expect([label, got]).toEqual([label, []])
  }
  // by run and by action: nothing was asked of the other run's folder, and nothing bound, read or charged anywhere
  expect(seen.calls.filter(call => call.run === other || ['bind', 'tail', 'account', 'read', 'started'].includes(call.action))).toEqual([])
  expect(seen.reads.filter(path => path === `${other}/board.jsonl`)).toEqual([])
  // Only a board command typed for that run claims it; the board refuses, and the claim that failed is said.
  const claimed = await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${other}" read coordinator` })
  expect(claimed.deny).toBeUndefined()
  expect(claimed.context?.join('\n')).toContain('could not be bound to this conversation')
  expect(seen.placed).toEqual([])
  // Above the prompt nothing of Swarm's is drawn before /swarm:swarm, in the terminal or the desktop.
  const above = (surface: 'desktop' | 'terminal') => $.ui.mount({
    component: 'AbovePrompt', plugin: 'swarm', surface,
    props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 3, bodyColumns: 60, scroll: { offset: 0, bodyRows: 3 }, view: {} },
  })
  const terminal = await above('terminal')
  expect(await terminal.find({ type: 'Button', text: /Swarm/ })).toBeUndefined()
  await terminal.unmount()
  const desktop = await above('desktop')
  expect(await desktop.find({ type: 'Button', text: 'Swarm Board' })).toBeUndefined()
  await desktop.unmount()
  expect(seen.opened).toEqual([])
})

test('no run here: a project Swarm never ran in shows no board shortcut on Desktop', async ($, on) => {
  on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('tool.register', (_, spec) => ({ value: { tool: `mcp__swarm__${spec.name}` } }))
  on('command.register', (_, spec) => ({ value: { command: spec.name } }))
  on('fs.exists', () => ({ value: false }))
  on('fs.read', () => { throw new Error('ENOENT') })
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const band = await $.ui.mount({
    component: 'AbovePrompt', plugin: 'swarm', surface: 'desktop',
    props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 3, bodyColumns: 80, scroll: { offset: 0, bodyRows: 3 }, view: {} },
  })
  expect(await band.find({ key: 'swarm-board-shortcut' })).toBeUndefined()
})

test('review: with its pane down, a conversation follows the run it drove until its close, not whatever run is the project\'s newest by then', async ($, on) => {
  const other = '/project/.swarm/other-20261123-090000'
  const state: Record<string, unknown> = { title: 'Mine', members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }
  const reads: string[] = []
  served(on, {
    board: () => '', roster: () => JSON.stringify(state),
    read: path => {
      reads.push(path)
      // another conversation started a run since: the project's pointer names it now
      return path.endsWith('/current') ? 'other-20261123-090000\n'
        : path.startsWith(other) ? JSON.stringify({ title: 'Theirs', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } }) : undefined
    },
    exists: true,
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  state.closed = true
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'closing', reason: 'answer', usage: { model: 'm', input_tokens: 10, output_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  reads.length = 0
  await clock.advance(10_000)
  expect(reads.filter(path => path.startsWith(other))).toEqual([])
  expect(reads.some(path => path.startsWith(OWNED))).toBe(true)
})

test('a closed run stays in the pane, export included, after the coordinator\'s shell moved into another folder', async ($, on) => {
  const state: Record<string, unknown> = { title: 'Mine', members: { coordinator: { role: 'coordinator', last_read_seq: 1 } } }
  let cwd = '/project'
  const { seen } = served(on, {
    board: () => '', roster: () => JSON.stringify(state), cwd: () => cwd, root: () => '/project',
    read: path => path === '/project/.swarm/current' ? 'demo-20261116-101010\n' : undefined,
    // the run folder holds no .swarm of its own: a pointer looked up under the shell's folder is not there
    exists: path => !path.startsWith(`${OWNED}/.swarm`),
  })
  idleHost(on)
  const clock = mock.clock(on)
  await drives($)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await clock.advance(2000)
  expect(await ui.find({ key: 'run-export' })).toBeDefined()
  // seen 2026-12-07: `cd <run folder>; python3 …` four minutes before the close left the session there
  cwd = OWNED
  state.closed = true
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'closing', reason: 'answer', usage: { model: 'm', input_tokens: 10, output_tokens: 10, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  await clock.advance(10_000)
  expect(await ui.find({ type: 'Text', text: /No swarm in this project/ })).toBeUndefined()
  expect(await ui.find({ key: 'run-export' })).toBeDefined()
  // and the close itself wrote the run's report, asked for or not
  expect(seen.commands.filter(command => command === 'export')).toEqual(['export'])
  await ui.unmount()
})

test('a conversation with no Swarm run is refused nothing but approve, and a run made outside its project is not its to drive', async ($, on) => {
  const FOREIGN = '/tmp/x/.swarm/scratch-20261210-000000'
  // the project holds no run of that name: its roster cannot be read under /project/.swarm
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => '{}', read: path => {
    if (path.includes('/scratch-')) throw new Error('ENOENT')
    return undefined
  } })
  on('process.run', (_, e) => answer(board(e)))
  on('agent.list', () => ({ value: [] }))
  on('tool.call', (_, e) => ({ result: { stdout: e.tool === 'Bash' && String(e.command).includes(' init ') ? `${FOREIGN}\n` : 'ok' } as never }))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  // what a session that only edits the plugin, or any other project, types all day (each was refused 2026-12-07/10)
  const ORDINARY: readonly ToolInput[] = [
    { tool: 'Bash', command: 'grep -n start_check tests/*.py skills/swarm/scripts/verify.py checks' },
    { tool: 'Bash', command: "python3 - <<'EOF'\np='tests/test_verify.py'; s=open(p).read().replace('checks', 'gates')\nEOF" },
    { tool: 'Bash', command: 'python3 -B -m pytest tests/test_verify.py -k checks' },
    { tool: 'Bash', command: 'python3 /p/verify.py /r /project checks c1 --token=t1' },
    { tool: 'Bash', command: "find . -name '*.py' -exec grep -n checks {} +" },
    { tool: 'Bash', command: 'git add skills/swarm/scripts/board.py && git commit -m fix' },
    { tool: 'Bash', command: 'rtk bypass grep -n start_check skills/swarm/scripts/verify.py' },
    { tool: 'Bash', command: 'sleep 30; pgrep -f build', run_in_background: true },
    { tool: 'Edit', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' },
    { tool: 'Write', file_path: '/project/src/b.ts', content: 'b' },
  ]
  const refused: string[] = []
  for (const call of ORDINARY) {
    if ((await toolCall($, call)).deny !== undefined) refused.push('command' in call ? String(call.command) : call.tool)
  }
  expect(refused).toEqual([])
  // approve is the user's in every conversation
  expect((await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /r approve accept' })).deny).toContain("approve is the user's")
  // a command passed through rtk's bypass runs as itself: a read stays a read, and approve stays the user's
  expect((await toolCall($, { tool: 'Bash', command: 'rtk bypass python3 /p/board.py /r approve accept' })).deny).toContain("approve is the user's")
  // a run made by hand in a temporary folder (a bug reproduced there) is not bound: no pane, wakes or guards follow it
  const made = await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /tmp/x/.swarm/scratch init "Scratch"' })
  expect(seen.commands.filter(command => command.startsWith('bind'))).toEqual([])
  expect((made.context ?? []).join(' ')).toContain("is not a run of this session's project (/project/.swarm)")
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' })).deny).toBeUndefined()
})

test('with no run, a guard that fails lets ordinary commands through and still refuses approve', async ($, on) => {
  const { answer, board } = owning(on, { board: () => '', roster: () => '{}' })
  // every read of the conversation's state fails, so the main guard throws into its fallback
  let failState = false
  on('state.get', (_, e, next) => failState ? { deny: 'state timeout' } : next(e))
  on('process.run', (_, e) => answer(board(e)))
  idleHost(on)
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  failState = true
  // a loose wait reads the run in the guard, which then throws: each command below is judged by the fallback
  const loose = 'while pkill -0 -f "build -x"; do sleep 1; done; '
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', command: `${loose}${command}` })).deny
  for (const command of ['git status', 'grep -n approve README.md', 'python3 -B -m pytest tests/test_verify.py -k checks']) {
    expect([command, await bash(command)]).toEqual([command, undefined])
  }
  const approve = 'python3 /p/board.py /r approve accept'
  expect([approve, String(await bash(approve)).includes("approve is the user's")]).toEqual([approve, true])
})

test('a run of the same name under another .swarm is not the project run, and one spelled through a link to the project is', async ($, on) => {
  const NAME = 'demo-20261210-000000'
  const FOREIGN = `/tmp/y/.swarm/${NAME}`
  const ALIAS = `/alias/.swarm/${NAME}`
  // the project holds a run of that name: its roster reads under /project/.swarm as any other
  const { seen } = served(on, { stat: path => path === '/alias' ? { realPath: '/project' } : undefined, board: () => '', roster: () => '{}' })
  on('agent.list', () => ({ value: [] }))
  // /alias is a link to the project; nothing else is one
  on('tool.call', (_, e) => {
    const command = e.tool === 'Bash' ? String(e.command) : ''
    const made = [FOREIGN, ALIAS].find(dir => command.includes(dir.slice(0, dir.indexOf('/.swarm/'))))
    return { result: { stdout: made ? `${made}\n` : 'ok' } as never }
  })
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const binds = () => seen.commands.filter(command => command.startsWith('bind'))
  const foreign = await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /tmp/y/.swarm/demo init "Demo"' })
  expect(binds()).toEqual([])
  expect((foreign.context ?? []).join(' ')).toContain(`${FOREIGN} is not a run of this session's project`)
  const alias = await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py /alias/.swarm/demo init "Demo"' })
  expect(binds()).toHaveLength(1)
  expect((alias.context ?? []).join(' ')).not.toContain("is not a run of this session's project")
})

test('reading a closed run while an open one is driven binds nothing, another open run is switched to, and only a typed /swarm:swarm resume asks for a takeover', async ($, on) => {
  const OLD = '/project/.swarm/old-20261101-101010'
  const NEXT = '/project/.swarm/next-20261201-101010'
  const THIRD = '/project/.swarm/third-20261202-101010'
  const FOURTH = '/project/.swarm/fourth-20261203-101010'
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => '{}',
    read: path => path === `${OLD}/members.json` ? JSON.stringify({ closed: true, members: {} }) : undefined })
  on('process.run', (_, e) => answer(board(e)))
  idleHost(on)
  on('command.run', () => ({ text: '' }))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const binds = () => seen.commands.filter(command => command.startsWith('bind'))
  const read = (dir: string) => toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
  await read(OWNED)
  expect(binds().length).toBe(1)
  // a stray read is no resume: the board is not asked for a takeover
  expect(binds()[0]).not.toContain('--takeover')
  // found 2026-12-10: the bind of this conversation's own closed run took the open run's pane, wakes and guards away
  await read(OLD)
  expect(binds().length).toBe(1)
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/verify.py "${OWNED}" /project checks c1 --token=t1` })).deny).toContain('verify.py checks is run by the board alone')
  const swarmCommand = (args: string) => $.command.run({ command: 'swarm:swarm', args, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  // found 2026-12-10: a second /swarm:swarm conversation whose coordinator only read the first one's resting run took it
  await swarmCommand('fix the parser')
  await read(NEXT)
  expect(binds().length).toBe(2)
  expect(binds()[1]).not.toContain('--takeover')
  // the user typed /swarm:swarm resume here: the next bind may take a run over, where the board allows it
  await swarmCommand('resume')
  await read(THIRD)
  expect(binds().length).toBe(3)
  expect(binds()[2]).toContain('--takeover')
  // once: the bind it was for has been answered
  await read(FOURTH)
  expect(binds().length).toBe(4)
  expect(binds()[3]).not.toContain('--takeover')
})

// Bug hunt 2026-12-11: a resume the board refused kept the takeover armed, and the next bind of any run, one the user
// never resumed here, carried --takeover and took it where the board allows (resting, at a milestone boundary).
test('a /swarm:swarm resume whose bind the board refuses arms no takeover for a later bind', async ($, on) => {
  const HELD = '/project/.swarm/held-20261201-101010'
  const RESTING = '/project/.swarm/resting-20261202-101010'
  const { seen, answer, board } = owning(on, { board: () => '', roster: () => '{}' })
  on('process.run', (_, e) => {
    const out = board(e)
    if (!e.argv.includes('bind') || !e.argv.some(arg => arg.includes(HELD))) return answer(out)
    return { value: { exitCode: 1, stdout: '', stderr: 'another conversation owns this run', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  idleHost(on)
  on('command.run', () => ({ text: '' }))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const binds = () => seen.commands.filter(command => command.startsWith('bind'))
  const read = (dir: string) => toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
  await $.command.run({ command: 'swarm:swarm', args: 'resume', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  await read(HELD)
  // The refused resume's own bind was the one the user asked for, and it carried the takeover.
  expect(binds().length).toBe(1)
  expect(binds()[0]).toContain('--takeover')
  await read(RESTING)
  // The bind after it is another run's, and the refusal left no licence for it.
  expect(binds().length).toBe(2)
  expect(binds()[1]).not.toContain('--takeover')
})

// Bug hunt 2026-12-12: the request was a flag, so a resume of the run this conversation already drove licensed the next
// bind of any other run, a resting one, to take it over.
test('a resume of the run this conversation already drives takes no other run over', async ($, on) => {
  const MINE = '/project/.swarm/mine-20261201-101010'
  const RESTING = '/project/.swarm/resting-20261202-101010'
  const NEXT = '/project/.swarm/next-20261203-101010'
  const { seen } = served(on, { board: () => '', roster: () => '{}' })
  idleHost(on)
  on('command.run', () => ({ text: '' }))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const binds = () => seen.commands.filter(command => command.startsWith('bind'))
  const read = (dir: string) => toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
  const resume = (args: string) => $.command.run({ command: 'swarm:swarm', args, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  await read(MINE)
  expect(binds().length).toBe(1)
  // The resume names the run this conversation drives: reading it binds nothing, and leaves no licence behind.
  await resume('resume mine-20261201-101010')
  await read(MINE)
  expect(binds().length).toBe(1)
  // The next run read is another's: the resting run is bound without a takeover, which the board would have allowed.
  await read(RESTING)
  expect(binds().length).toBe(2)
  expect(binds()[1]).not.toContain('--takeover')
  // An allowed control: a resume naming the run about to be read still takes that run over.
  await resume('resume next-20261203-101010')
  await read(NEXT)
  expect(binds().length).toBe(3)
  expect(binds()[2]).toContain('--takeover')
})

test('/swarm-kill with no run driven from this conversation answers so and runs nothing', async ($, on) => {
  const { seen } = served(on, { board: () => '', roster: () => '{}' })
  let ran = 0
  on('command.run', () => { ran++; return { text: '' } })
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const killed = await $.command.run({ command: 'swarm-kill', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  expect(killed.text).toContain('No Swarm run is driven from this conversation')
  expect([ran, seen.commands.filter(c => c.startsWith('kill'))]).toEqual([0, []])
})

for (const compaction of ['done', 'skipped'] as const) test(`/swarm-kill retires the run with no model turn, drops what its members send back, and keeps the skill away until a new run (compaction ${compaction})`, async ($, on) => {
  const state: Record<string, unknown> = { title: 'Kill swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
    zed: { role: 'worker', id: 'zed-1', paths: 'src/zed', isolated: '0', last_read_seq: 1 },
  } }
  const { seen, answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'kill') return answer(board(e))
    board(e)
    state.closed = true
    for (const member of Object.values(state.members as Record<string, Record<string, string>>)) if (member.role !== 'coordinator') member.killed = '1'
    return answer('killed: 2 member(s) retired, run closed\n@alice alice-1\n@zed zed-1\n')
  })
  idleHost(on, agent('alice-1', 'alice'))
  let ran = 0
  on('command.run', () => { ran++; return { text: '' } })
  const compacted: (string | undefined)[] = []
  on('session.compact', (_, e) => {
    compacted.push(e.instructions)
    return compaction === 'done' ? { messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] as never } : { skip: 'a hook said no' }
  })
  on('skill.prompt', (_, e) => ({ text: e.text }))
  const clock = mock.clock(on)
  await drives($)
  // the coordinator's turn that made the read has ended: the kill lands while it is idle
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  const run = (command: string, args: string) => $.command.run({ command, args, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })

  const killed = await run('swarm-kill', 'the user changed course')
  // the hook answered in the command's place: no skill prompt, no turn
  expect(ran).toBe(0)
  expect(seen.commands).toContain('kill the user changed course')
  expect(killed.text).toContain('2 member(s) retired')
  expect(killed.text).toContain('Still running: @alice')
  expect(killed.text).toContain('Nothing was committed or reverted')
  // a retired member's next tool call is refused at once, before any poll: a read, an edit and a command alike
  expect((await toolCall($, { tool: 'Read', file_path: '/project/src/alice/a.ts', agentId: 'alice-1' })).deny).toBeDefined()
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('retired')
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'zed-1' })).deny).toContain('retired')
  await clock.advance(10)
  expect(compacted.length).toBe(1)
  expect(compacted[0]).toContain('no longer a Swarm coordinator')
  expect(compacted[0]).not.toContain('SKILL.md')
  expect(seen.toasts.some(text => text.includes('Run /compact'))).toBe(compaction === 'skipped')


  // what its members send back is dropped; another agent's and the user's own go through
  const submit = (text: string, kind: 'task-notification' | 'peer-send-message' | 'peer' | 'composer') => $.prompt.submit({ text, origin: { kind }, wait: false })
  // a background member's hand-back is a peer message framed with its agent id; another session naming the id is not one
  expect((await submit('Another Claude session sent a message:\n<agent-message from="alice-1">\n[Subagent hand-back] done</agent-message>', 'peer')).drop).toBeDefined()
  expect((await submit('Another Claude session sent a message:\n<agent-message from="other">\nalice-1 looks stuck</agent-message>', 'peer')).drop).toBeUndefined()
  expect((await submit('<task-notification><task-id>alice-1</task-id><status>completed</status></task-notification>', 'task-notification')).drop).toBeDefined()
  expect((await submit('Message from zed-1: done', 'peer-send-message')).drop).toBeDefined()
  expect((await submit('<task-notification><task-id>bob-1</task-id></task-notification>', 'task-notification')).drop).toBeUndefined()
  expect((await submit('<task-notification><task-id>alice-12</task-id></task-notification>', 'task-notification')).drop).toBeUndefined()
  expect((await submit('what did alice-1 change?', 'composer')).drop).toBeUndefined()
  // the sender is read from the envelope alone: another agent's notification that mentions a retired one is its own
  expect((await submit('<task-notification><task-id>other-1</task-id><status>completed</status><summary>alice-1 is done</summary></task-notification>', 'task-notification')).drop).toBeUndefined()
  expect((await submit('Message from other-1: alice-1 is stuck', 'peer-send-message')).drop).toBeUndefined()
  expect((await submit('Another Claude session sent a message:\n<agent-message from="other-1">\n<agent-message from="alice-1"></agent-message>', 'peer')).drop).toBeUndefined()

  // the swarm skill's text stays away until a new /swarm:swarm
  const skill = () => $.skill.prompt({ skill: 'swarm', text: 'FULL SKILL', pluginName: 'swarm' })
  expect((await skill()).text).toContain('ended with /swarm-kill')
  await run('swarm:swarm', 'a new task')
  expect((await skill()).text).toBe('FULL SKILL')
  // once another run is bound, a late hand-back from the killed run's member is still dropped
  await toolCall($, { tool: 'Bash', command: 'python3 /p/board.py "/project/.swarm/next-20261122-100000" read coordinator' })
  await clock.advance(10)
  expect(seen.commands.filter(c => c.startsWith('bind ')).length).toBe(2)
  expect((await submit('<task-notification><task-id>alice-1</task-id><status>completed</status></task-notification>', 'task-notification')).drop).toBeDefined()
})

test('/swarm-kill during the coordinator\'s turn retires the run at once, ends that turn, and compacts only after it', async ($, on) => {
  const state: Record<string, unknown> = { title: 'Kill swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  const { seen, answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => {
    if (e.argv[3] !== 'kill') return answer(board(e))
    board(e)
    state.closed = true
    ;(state.members as Record<string, Record<string, string>>).alice!.killed = '1'
    return answer('killed: 1 member(s) retired, run closed\n@alice alice-1\n')
  })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  on('tool.call', () => ({ result: {} }))
  const compacted: (string | undefined)[] = []
  on('session.compact', (_, e) => {
    compacted.push(e.instructions)
    return { messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] as never }
  })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  await $.turn.start({ text: 'Continue coordinating', turnId: 'c1' })
  const killed = await $.command.run({ command: 'swarm-kill', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  // the board kill ran at once, mid-turn
  expect(seen.commands).toContain('kill')
  expect(killed.text).toContain('told to end now')
  // that turn's next tool call is refused with the sentence, and nothing is compacted while it runs
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).deny).toBe('The user ended the Swarm run with /swarm-kill. End your turn now, in one line.')
  await clock.advance(10)
  expect(compacted).toEqual([])
  await $.turn.complete({ answer: 'Stopped.', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })
  await clock.advance(10)
  expect(compacted.length).toBe(1)
  // a later turn is the ordinary assistant's: its tool calls go through
  await $.turn.start({ text: 'Thanks, now fix the typo', turnId: 'c2' })
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).deny).toBeUndefined()
})

test('a member\'s hand-back that only repeats the board is dropped while others work, and every wake the board owes still comes', async ($, on) => {
  const state: Record<string, unknown> = { title: 'Quiet swarm', policy: EVERY_WAKE, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
    lexer: { role: 'worker', id: 'a2', last_read_seq: 1 },
    quiet: { role: 'worker', id: 'a3', last_read_seq: 1 },
    woke: { role: 'worker', id: 'a4', last_read_seq: 1, last_nudged_seq: 1 },
  } }
  let list = [
    { agent: 'coordinator', to: ['parser', 'lexer', 'quiet'], text: '@parser @lexer @quiet BRIEF' },
    { agent: 'parser', to: ['coordinator'], text: 'READY\nparser done' },
  ]
  const { seen, answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  let written = 2
  on('process.run', (_, e) => e.argv[3] === 'attention' ? answer(JSON.stringify({ items: [], members: {} }))
    : e.argv[3] === 'ready' ? (board(e), answer(`posted #${written} -> @coordinator\n`)) : answer(board(e)))
  const kept: Record<string, string> = {}
  on('fs.write', (_, e) => {
    kept[e.path] = e.text
    return { value: undefined }
  })
  // parser's report through its board tool: the board gives it post SEQ, and its turn closes on that write
  const wrote = async (seq: number) => {
    written = seq
    expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'parser done', agentId: 'a1' })).deny).toBeUndefined()
  }
  let lexer = 'running'
  on('agent.list', () => ({ value: [
    agent('a1', 'parser', 'completed'),
    { id: 'a2', description: '@lexer', type: 'swarm:worker', status: lexer },
    agent('a3', 'quiet', 'completed'),
    agent('a4', 'woke', 'completed'),
  ] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  const handBack = (id: string, turnId?: string) => $.prompt.submit({ text: `Another Claude session sent a message:\n<agent-message from="${id}">\n[Subagent hand-back] done</agent-message>`, origin: { kind: 'peer' }, wait: false, ...(turnId && { turnId }) })
  const notified = (id: string, status = 'completed', summary = '') => $.prompt.submit({ text: `<task-notification><task-id>${id}</task-id><status>${status}</status>${summary}</task-notification>`, origin: { kind: 'task-notification' }, wait: false })

  // a message parser sends about something new is no turn's end: it goes through
  expect((await $.prompt.submit({ text: 'Another Claude session sent a message:\n<agent-message from="a1">\nthe build broke in src/shared</agent-message>', origin: { kind: 'peer' }, wait: false })).drop).toBeUndefined()
  // a routine READY while lexer works: both of parser's host wakes are dropped, but not a failure since. Seen live
  // (2026-11-25): the last line points at the post in words no post holds, and 5 of 17 posts were such lines put on
  // the board as hand-backs. The turn closed on its write, so they are kept in a file, and nothing goes up
  await wrote(2)
  expect((await $.prompt.submit({ text: 'Another Claude session sent a message:\n<agent-message from="a1">\n[Subagent hand-back] posted #2 (READY, parser finished), waiting on @verifier</agent-message>', origin: { kind: 'peer' }, wait: false })).drop).toBeDefined()
  expect(seen.commands.filter(command => command.startsWith('post '))).toEqual([])
  expect(kept[`${OWNED}/handbacks/parser-2.md`]).toBe('posted #2 (READY, parser finished), waiting on @verifier')
  expect((await notified('a1', 'failed')).drop).toBeUndefined()
  expect((await notified('a1')).drop).toBeDefined()
  // one post answers for one turn's end: parser ran again and left nothing newer, so this end goes through
  expect((await handBack('a1')).drop).toBeUndefined()
  expect((await notified('a1')).drop).toBeUndefined()
  // the sender is the envelope's: a stranger's notification that mentions a member is the stranger's
  expect((await notified('stranger', 'completed', '<summary>a1 finished</summary>')).drop).toBeUndefined()
  // one delivered into a running turn starts nothing, and is left alone; an agent that is no member, too
  expect((await handBack('a1', 'c1')).drop).toBeUndefined()
  expect((await handBack('stranger')).drop).toBeUndefined()
  // a member that ended without leaving anything on the board is a silent exit: its wake goes through
  await $.turn.start({ text: '', turnId: 'a3-turn', agentId: 'a3' } as never)
  expect((await handBack('a3')).drop).toBeUndefined()
  // and so is one that was woken, read what it was woken for, and posted nothing: a turn of board reads alone keeps
  // its words in a file only beside a post of its own
  await $.turn.start({ text: '', turnId: 'a4-turn', agentId: 'a4' } as never)
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'a4' })).deny).toBeUndefined()
  expect((await handBack('a4')).drop).toBeUndefined()

  // a question to the coordinator is worth the turn, though parser's turn closed on a write of its own
  list = [...list, { agent: 'lexer', to: ['coordinator'], text: '@coordinator may I edit src/shared.ts?' }]
  await clock.advance(2000)
  await wrote(4)
  expect((await handBack('a1')).drop).toBeUndefined()
  expect(seen.prompts.at(-1)).toContain('@parser reported on the board in post #4.')
  // so is a READY that asks the coordinator to rule on something
  list = [list[0]!, list[1]!, { agent: 'parser', to: ['coordinator'], text: 'READY\nparser done\n@coordinator the slow test was not run' }]
  await clock.advance(2000)
  await wrote(5)
  expect((await handBack('a1')).drop).toBeUndefined()
  // work after its write: what it ends on may be news, and the write rule says nothing of it
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts', agentId: 'a1' })).deny).toBeUndefined()
  // a newer routine READY answers for another turn's end
  list = [list[0]!, list[1]!, { agent: 'parser', to: ['coordinator'], text: 'READY\nparser done again' }]
  await clock.advance(2000)
  // the board woke parser through that post since the poll, and its turn ended with nothing new: a silent exit
  const parser = (state.members as Record<string, Record<string, unknown>>).parser!
  parser.last_nudged_seq = 3
  expect((await notified('a1')).drop).toBeUndefined()
  delete parser.last_nudged_seq
  expect((await notified('a1')).drop).toBeDefined()

  // a paused run delivers nothing itself, so the host's wake goes through, after a write as well
  await wrote(6)
  state.paused = 'waiting for the user'
  await clock.advance(2000)
  expect((await handBack('a1')).drop).toBeUndefined()
  delete state.paused
  await clock.advance(2000)

  // the last member stops: the wake goes through as the post's number, and the board's own notice still comes for the READY
  await wrote(7)
  lexer = 'completed'
  await clock.advance(2000)
  expect((await handBack('a1')).drop).toBeUndefined()
  expect(seen.prompts.at(-1)).toContain('@parser reported on the board in post #7.')
  await clock.advance(16000)
  expect(seen.prompts.filter(text => /address(?:es)? you/.test(text)).length).toBe(1)

  // a run this conversation no longer drives
  lexer = 'running'
  state.closed = true
  await clock.advance(2000)
  expect((await handBack('a1')).drop).toBeUndefined()
})

test('a hand-back with work after its READY is heard while others work, and one that closes on the READY is kept apart', async ($, on) => {
  let written = 2
  const { seen, kept } = quietRun(on, 'parser', {
    ready: { text: 'READY\nparser done: the tokenizer handles nested quotes' },
    replies: { post: 'posted #3 -> nobody\n', get ready() { return `posted #${written} -> @coordinator\n` } },
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  const handBack = (report: string) => framedHandBack($, report)
  const ready = async () => expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'parser done', agentId: 'a1' })).deny).toBeUndefined()
  const news = 'Parser done: the tokenizer handles nested quotes.\nThe build now fails after the merge: TypeError in src/lexer.ts line 40.'
  const hasPosted = () => seen.commands.some(command => command === 'post parser --no-ask --handback')
  // work after the READY: a build failure found then is in no post, and goes on the board while others work
  await ready()
  expect((await toolCall($, { tool: 'Bash', command: 'npm run build', agentId: 'a1' })).deny).toBeUndefined()
  expect((await handBack(news)).drop).toBeDefined()
  expect([hasPosted(), Object.keys(kept)]).toEqual([true, []])
  // posted and dropped: the turn-end line says so in its `dropped` field, which the board's stats count
  const ended = seen.commands.findLast(command => command.startsWith('event turn-end '))
  expect((JSON.parse(ended?.slice('event turn-end '.length) ?? '{}') as { dropped?: boolean }).dropped).toBe(true)
  // closing words that ask are passed on as they are, and start the coordinator's turn: a wake its turn end caused
  seen.commands.length = 0
  await ready()
  expect((await toolCall($, { tool: 'Bash', command: 'npm run build', agentId: 'a1' })).deny).toBeUndefined()
  expect((await handBack(`${news}\nShould I fix the lexer too?`)).drop).toBeUndefined()
  expect(seen.commands).toContain(`event wake ${JSON.stringify({ member: 'coordinator', trigger: 'member', source: 'turn-end:@parser' })}`)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })
  // closing on the READY, the closing words are kept whole beside it, the host's frame aside, and never posted
  seen.commands.length = 0
  await ready()
  expect((await handBack('Parser done. The tokenizer handles nested quotes.')).drop).toBeDefined()
  expect([hasPosted(), kept[`${OWNED}/handbacks/parser-2.md`]]).toEqual([false, 'Parser done. The tokenizer handles nested quotes.'])
  // deliberate since the tool-order rule: news with no tool after the READY is kept too, not posted. The order of
  // the member's tool calls decides, never what its words seem to add; the file is whole for the next wake to read
  written = 4
  await ready()
  expect((await handBack(news)).drop).toBeDefined()
  expect([hasPosted(), kept[`${OWNED}/handbacks/parser-4.md`]]).toEqual([false, news])
  // a frame left open over a long blank run is read in linear time: the old pattern took seconds on it (S8786)
  expect((await $.prompt.submit({ text: `<agent-message from="a1">\n[Subagent hand-back]${' '.repeat(8000)}`, origin: { kind: 'peer' }, wait: false })).drop).toBeUndefined()
})

// Seen live (an audit of 2026-12-04, twice in one run): the last member's hand-back started the coordinator's turn, the
// poll before that turn's start submitted "Unread board mentions" for the same posts, and the notice started a second
// turn when the first ended, once after the run was closed.
for (const [when, kept] of [['while its closing words are being kept', 0], ['after closing words that took long to keep', 9000]] as const) {
  test(`the hand-back of the last member working holds the poll's unread notice until its turn starts, ${when}`, async ($, on) => {
    const written = gate()
    let checker = 'running'
    const { seen } = quietRun(on, 'checker', {
      replies: { ready: 'posted #2 -> @coordinator\n' }, lexer: () => 'completed', status: () => checker,
      write: path => path.includes('/handbacks/') ? written.wait() : undefined,
    })
    const clock = mock.clock(on)
    await settle(clock, $)
    expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'checker done', agentId: 'a1' })).deny).toBeUndefined()
    const notices = () => seen.prompts.filter(text => text.includes('Unread board mentions'))
    // a routine READY waits while its member is still seen working, past a mention's grace
    await clock.advance(12_000)
    expect(notices()).toEqual([])
    const handed = plainHandBack($, 'Checker done.')
    await written.held
    if (kept) {
      // the hold taken at its arrival has all but run out by the time it is passed on
      await clock.advance(kept)
    } else {
      // the member is seen stopped while its hand-back is still being settled
      checker = 'completed'
      await clock.advance(2000)
      expect(notices()).toEqual([])
    }
    written.open()
    expect((await handed).drop).toBeUndefined()
    expect(seen.commands).toContain(`event wake ${JSON.stringify({ member: 'coordinator', trigger: 'member', source: 'turn-end:@checker' })}`)
    // passed on, and the coordinator's turn has not started yet: no second prompt beside the hand-back
    checker = 'completed'
    await clock.advance(2000)
    expect(notices()).toEqual([])
    // held, not dropped: a hand-back that started no turn leaves the notice to a poll past the hold
    await clock.advance(10_000)
    expect(notices()).toHaveLength(1)
  })
}

test('a hand-back dropped while others work lets the hold go: the notice a question is owed comes when its grace ends', async ($, on) => {
  const { seen, list } = quietRun(on, 'checker', { replies: { post: 'posted #4 -> nobody\n' } })
  const clock = mock.clock(on)
  await settle(clock, $)
  list.push({ agent: 'lexer', to: ['coordinator'], text: '@coordinator which file holds the grammar?', ask: true })
  const notices = () => seen.prompts.filter(text => text.includes('Unread board mentions'))
  await clock.advance(6000)
  expect(notices()).toEqual([])
  // its turn ended on no board write: its words go on the board, and it starts no turn while @lexer works
  expect((await plainHandBack($, 'Checker done: 11 of 12 findings reproduced, one refuted by the parser test.')).drop).toBeDefined()
  await clock.advance(4000)
  expect(notices()).toHaveLength(1)
})

test('a hand-back dropped beside a notification that read the same clock lets only its own hold go', async ($, on) => {
  const written = gate()
  let checker = 'running'
  let lexer = 'running'
  const { seen } = quietRun(on, 'checker', {
    replies: { ready: 'posted #2 -> @coordinator\n' }, lexer: () => lexer, status: () => checker,
    write: path => path.includes('/handbacks/') ? written.wait() : undefined,
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  expect((await toolCall($, { tool: 'mcp__swarm__board', action: 'ready', text: 'checker done', agentId: 'a1' })).deny).toBeUndefined()
  const notices = () => seen.prompts.filter(text => text.includes('Unread board mentions'))
  await clock.advance(12_000)
  expect(notices()).toEqual([])
  // the checker's closing words are being kept when another agent's notification arrives at the same instant
  const handed = plainHandBack($, 'Checker done.')
  await written.held
  expect((await $.prompt.submit({ text: '<task-notification><task-id>other-1</task-id><status>completed</status></task-notification>', origin: { kind: 'task-notification' }, wait: false })).drop).toBeUndefined()
  // dropped while @lexer works: its hold goes, and the one of the notification passed on stays
  written.open()
  expect((await handed).drop).toBeDefined()
  checker = lexer = 'completed'
  await clock.advance(2000)
  expect(notices()).toEqual([])
  // its turn never started: the notice comes once that hold has run out
  await clock.advance(10_000)
  expect(notices()).toHaveLength(1)
})

test('after its own report, closing words of any length are kept beside the post, a corrected figure included, and never overwritten', async ($, on) => {
  let lexer = 'running'
  const { seen, kept } = quietRun(on, 'checker', {
    ready: { text: 'READY\nchecker verdicts (re #10): of 12 findings, 11 reproduced, 1 refuted. The tokenizer handles nested quotes.', kind: 'ready' },
    replies: { ready: 'posted #2 -> @coordinator\n', post: 'posted #3 -> nobody\n' },
    isReadingKept: true, isBashReady: true, lexer: () => lexer,
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  const handBack = (report: string) => framedHandBack($, report)
  const postsMade = () => seen.commands.filter(command => command === 'post checker --no-ask --handback').length
  // its report typed as the BOARD command, alone in its Bash call, is a write as the board tool's is
  expect((await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" ready checker < /tmp/report.md`, agentId: 'a1' })).deny).toBeUndefined()
  // deliberate since the tool-order rule: a corrected tally after the READY, with no tool between, is kept whole in a
  // file, not posted. Before, its words were compared with the READY's and it went up
  expect((await handBack('Correction: 10 reproduced, 1 refuted.')).drop).toBeDefined()
  expect([postsMade(), kept[`${OWNED}/handbacks/checker-2.md`]]).toEqual([0, 'Correction: 10 reproduced, 1 refuted.'])
  // the drop starts no turn, but the coordinator's next tool call is told where the words are
  const told = (await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" status` })).context?.join('\n') ?? ''
  // the READY is no evidence that it was the member's last word, so the notice names the file too, after the post
  expect(told).toContain('@checker reported on the board in post #2.')
  expect(told).toContain(`${OWNED}/handbacks/checker-2.md`)
  expect(told.indexOf('post #2.')).toBeLessThan(told.indexOf('/handbacks/'))
  // with nobody else working, the coordinator gets the post's number and the file: other words take the next name,
  // the first file stays as it was
  lexer = 'completed'
  await clock.advance(2000)
  expect((await handBack('Checker done. The tokenizer handles nested quotes.')).drop).toBeUndefined()
  // the correction is in no post, so its file is named after the post the words followed
  expect(seen.prompts.at(-1)).toContain('@checker reported on the board in post #2. Read it there with the board\'s show action; its closing words are kept whole in ')
  expect(seen.prompts.at(-1)).toContain(`${OWNED}/handbacks/checker-2-2.md`)
  expect(postsMade()).toBe(0)
  expect(kept[`${OWNED}/handbacks/checker-2.md`]).toBe('Correction: 10 reproduced, 1 refuted.')
  expect(kept[`${OWNED}/handbacks/checker-2-2.md`]).toBe('Checker done. The tokenizer handles nested quotes.')
  // the same words again reuse their file
  expect((await handBack('Correction: 10 reproduced, 1 refuted.')).drop).toBeUndefined()
  expect(kept[`${OWNED}/handbacks/checker-2.md`]).toBe('Correction: 10 reproduced, 1 refuted.')
  expect(Object.keys(kept).length).toBe(2)
  // the coordinator's own message starts a turn the board did not wake: its answer is no closing word of post #2
  expect((await toolCall($, { tool: 'SendMessage', to: 'a1', message: 'Which test refuted it?' })).deny).toBeUndefined()
  // it goes where any reply goes, here onto the board while a post waits unread, and never into a file
  const before = postsMade()
  await $.turn.start({ text: '', turnId: 'reply-turn', agentId: 'a1' } as never)
  await handBack('The refuted one is parser.test.ts:41.')
  expect(postsMade() - before).toBe(1)
  expect(Object.keys(kept).length).toBe(2)
})

for (const hasAgent of [true, false]) test(`the last worker's READY is held while a verifier ${hasAgent ? 'with an agent reviews it' : 'with no agent yet would not'}`, async ($, on) => {
  const state = { title: 'Review swarm', policy: EVERY_WAKE, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    parser: { role: 'worker', id: 'a1', last_read_seq: 1 },
    checker: { role: 'verifier', ...(hasAgent && { id: 'v1' }), last_read_seq: 1 },
  } }
  const list = [
    { agent: 'coordinator', to: ['parser', 'checker'], text: '@parser @checker BRIEF' },
    { agent: 'parser', to: ['coordinator', 'checker'], text: 'READY\nparser done' },
  ]
  const { seen, answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify(state) })
  on('process.run', (_, e) => e.argv[3] === 'attention' ? answer(JSON.stringify({ items: [], members: {} })) : answer(board(e)))
  on('agent.list', () => ({ value: [
    agent('a1', 'parser', 'completed'),
    ...(hasAgent ? [agent('v1', 'checker', 'completed', 'verifier')] : []),
  ] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(30000)
  expect(seen.prompts.filter(text => text.includes('addresses you')).length).toBe(hasAgent ? 0 : 1)
})

test('a long task is not held twice: the skill\'s copy of it points at the command\'s own message', async ($, on) => {
  owning(on, { board: () => '', roster: () => '{}' })
  on('command.run', (_, e) => ({ text: e.args }))
  on('skill.prompt', (_, e) => ({ text: e.text }))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const run = (command: string, args: string) => $.command.run({ command, args, origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  const long = `migrate the parser\n${'detail '.repeat(500)}\nand keep the tests green`
  for (const skill of ['swarm', 'plan']) {
    await run(`swarm:${skill}`, long)
    const text = (await $.skill.prompt({ skill, text: `# Swarm\n\n${long}\n\nIf no task is given above, ask.`, pluginName: 'swarm' })).text
    expect(text).not.toContain('detail detail')
    expect(text).toContain('The task is the text of the user\'s command above.')
  }
  // a short task stays where it is
  await run('swarm:swarm', 'fix the parser')
  expect((await $.skill.prompt({ skill: 'swarm', text: '# Swarm\n\nfix the parser', pluginName: 'swarm' })).text).toBe('# Swarm\n\nfix the parser')
})

test('a coordinator turn that ends while /swarm-kill gathers its diagnostics is not refused afterwards, and the compaction runs once', async ($, on) => {
  const state: Record<string, unknown> = { title: 'Kill swarm', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  const { answer, board } = owning(on, { board: () => posts({ agent: 'coordinator', to: ['alice'], text: '@alice BRIEF' }), roster: () => JSON.stringify(state) })
  let listing = () => {}
  const listed = new Promise<void>(resolve => { listing = resolve })
  let release = () => {}
  const gate = new Promise<void>(resolve => { release = resolve })
  on('process.run', async (_, e) => {
    if (e.argv[0] === 'lsof') {
      listing()
      await gate
      return answer('')
    }
    if (e.argv[3] !== 'kill') return answer(board(e))
    board(e)
    state.closed = true
    ;(state.members as Record<string, Record<string, string>>).alice!.killed = '1'
    return answer('killed: 1 member(s) retired, run closed\n@alice alice-1\n')
  })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  on('tool.call', () => ({ result: {} }))
  const compacted: (string | undefined)[] = []
  on('session.compact', (_, e) => {
    compacted.push(e.instructions)
    return { messages: [{ role: 'user', text: 'The summary.', toolUses: [] }] as never }
  })
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  await $.turn.start({ text: 'Continue coordinating', turnId: 'c1' })
  const killing = $.command.run({ command: 'swarm-kill', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  // the turn ends while the kill waits on its process listing; until then its tool calls are refused already
  await listed
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).deny).toContain('/swarm-kill')
  await $.turn.complete({ answer: 'Stopped.', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })
  release()
  await killing
  await clock.advance(10)
  expect(compacted.length).toBe(1)
  await $.turn.start({ text: 'Now fix the typo', turnId: 'c2' })
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).deny).toBeUndefined()
})

/** A run this conversation drives, whose board's kill retires every member and prints each one's agent. */

test('the compaction after /swarm-kill waits for a coordinator turn that started before it ran, and comes once', async ($, on) => {
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  await killCommand($)
  await $.turn.start({ text: 'Go on', turnId: 'c1' })
  await clock.advance(10)
  expect(compacted).toEqual([])
  await $.turn.complete({ answer: 'Done.', durationMs: 1, isAborted: false, turnId: 'c1', reason: 'answer' })
  await clock.advance(10)
  expect(compacted.length).toBe(1)
  await $.turn.start({ text: 'More', turnId: 'c2' })
  await $.turn.complete({ answer: 'Done.', durationMs: 1, isAborted: false, turnId: 'c2', reason: 'answer' })
  await clock.advance(10)
  expect(compacted.length).toBe(1)
})

test('the compaction after /swarm-kill is skipped once another session has begun', async ($, on) => {
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  await killCommand($)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(10)
  await $.turn.start({ text: 'Hello', turnId: 'n1' })
  await $.turn.complete({ answer: 'Hi.', durationMs: 1, isAborted: false, turnId: 'n1', reason: 'answer' })
  await clock.advance(10)
  expect(compacted).toEqual([])
})

test('/swarm-kill drops what a native teammate sends under either identity, a teammate gone from the agent list included', async ($, on) => {
  killable(on, {
    alice: { role: 'worker', id: 'alice@team', last_read_seq: 1 },
    bob: { role: 'worker', id: 'bob@team', last_read_seq: 1 },
  })
  // bob has left the agent list: only the mapping saved from an earlier session knows its agent
  const stored: Record<string, unknown> = { teammates: { 'agent-b': 'bob@team' } }
  on('store.get', (_, e) => ({ value: stored[e.key] }))
  on('store.set', (_, e) => { stored[e.key] = e.value; return { value: undefined } })
  on('agent.list', () => ({ value: [{ id: 'agent-a', teammateId: 'alice@team', description: '@alice', type: 'swarm:worker', status: 'running' }] as never }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  await killCommand($)
  expect((await handedBack($, 'agent-a')).drop).toBeDefined()
  expect((await handedBack($, 'alice@team')).drop).toBeDefined()
  expect((await $.prompt.submit({ text: '<task-notification><task-id>agent-b</task-id><status>completed</status></task-notification>', origin: { kind: 'task-notification' }, wait: false })).drop).toBeDefined()
  expect((await handedBack($, 'agent-c')).drop).toBeUndefined()
})

test('/swarm-kill takes the retired agents from its own answer when the roster cannot be read after it, and says what it could not check', async ($, on) => {
  // the roster cannot be read from the kill on
  const { seen } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, state => state.closed === true)
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await clock.advance(2000)
  const ran = seen.commands.length
  const killed = await killCommand($)
  expect(seen.commands.slice(ran)).toContain('kill')
  expect(killed.text).toContain('1 member(s) retired')
  expect(killed.text).toContain('could not be read')
  expect((await handedBack($, 'alice-1')).drop).toBeDefined()
})

test('after a restart, a retired member of the run a kill closed is still refused its edits and commands', async ($, on) => {
  const state = { title: 'Kill swarm', closed: true, killed: 'killed by the user', members: {
    coordinator: { role: 'coordinator', last_read_seq: 2 },
    alice: { role: 'worker', id: 'alice-1', killed: '1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify(state) })
  // the conversation drives no run now; the board still finds the closed run its agent belonged to
  on('process.run', (_, e) => answer(e.argv[3] === 'agent-run' ? OWNED : board(e)))
  idleHost(on, agent('alice-1', 'alice'))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('retired')
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'alice-1' })).deny).toContain('retired')
})

/** A gate a test opens: `held` resolves once something waits on it, and `open` lets it go on. */

test('an agent returned after the run was killed is stopped and never registered', async ($, on) => {
  const spawn = gate()
  const stopped: string[] = []
  const { seen } = killable(on, { alice: { role: 'worker', paths: 'src', last_read_seq: 1 } }, undefined, { stopped })
  on('agent.list', () => ({ value: [] }))
  on('agent.spawn', async (_, e) => {
    await spawn.wait()
    return { model: e.model ?? 'opus', agentId: 'late-agent' }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  const starting = $.agent.spawn({ tool_use_id: 'late', prompt: 'Read your brief.', description: '@alice: work',
    subagentType: 'swarm:worker', provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'opus', background: true, fork: false })
  await spawn.held
  await killCommand($)
  spawn.open()
  // 2.1.353 pins the spawn's id and keeps it on an answer that omits it, so the shape of the host's answer is no
  // evidence: the plugin owes the stop, no `started` write and the retired deny, which the assertions below hold.
  expect((await starting).model).toBeDefined()
  expect(stopped).toEqual(['late-agent'])
  expect(seen.commands.some(command => command.startsWith('started '))).toBe(false)
  expect((await toolCall($, { tool: 'Read', file_path: '/project/src/file', agentId: 'late-agent' })).deny).toContain('retired')
})

// Seen in a run: the plan was recorded three minutes after a writer had started, and every start check was skipped.
test('the first member that may write waits for a recorded check plan, and one that only reads does not', async ($, on) => {
  const unreadable = undefined
  let plan: string | undefined = unreadable
  const started: string[] = []
  const members: Record<string, { role: string; id?: string; writes?: string; profile?: string; model?: string }> = {
    coordinator: { role: 'coordinator' }, w: { role: 'worker' }, x: { role: 'worker' }, filer: { role: 'worker', writes: '0' },
    scout: { role: 'worker', profile: 'explorer', writes: '0' },
  }
  const { answer, board } = owning(on, {
    board: () => '', roster: () => JSON.stringify({ members }),
    read: path => {
      if (!path.endsWith('/verification-plan.json')) return undefined
      if (plan === undefined) throw new Error('ENOENT')
      return plan
    },
  })
  on('process.run', (_, e) => {
    if (e.argv[3] === 'started') members[e.argv[4]!]!.id = e.argv[5]!
    return answer(e.argv[3] === 'locate' ? OWNED : board(e))
  })
  on('agent.list', () => ({ value: [] }))
  on('agent.spawn', (_, e) => {
    started.push(e.tool_use_id)
    return { model: e.model ?? 'sonnet', agentId: e.tool_use_id }
  })
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const spawn = (name: string, type = 'worker') => $.agent.spawn({ tool_use_id: name, description: `@${name}: work`,
    prompt: 'Read your brief.', subagentType: `swarm:${type}`, provider: { plugin: 'swarm', tier: 'core' },
    parentModel: 'sonnet', background: true, fork: false })
  await spawn('filer')
  await spawn('scout', 'explorer')
  expect(started).toEqual(['filer', 'scout'])
  for (const none of [unreadable, '', '[]', '["shared"'] as const) {
    plan = none
    expect((await spawn('w')).deny).toContain('no recorded check plan')
  }
  expect(started).toEqual(['filer', 'scout'])
  plan = '["shared", "--no-checks"]'
  expect((await spawn('w')).agentId).toBe('w')
  // The folder has changed hands by now: a plan asked for here would come too late for the start checks.
  plan = unreadable
  expect((await spawn('x')).agentId).toBe('x')
})

test('two first starts can join the same run while an assignment check waits', async ($, on) => {
  const waiting = gate()
  let holdList = false
  const members = { coordinator: { role: 'coordinator' }, a: { role: 'worker' }, b: { role: 'worker' } }
  const { answer, board, seen } = owning(on, { board: () => '', roster: () => JSON.stringify({ members }) })
  on('process.run', (_, e) => answer(e.argv[3] === 'locate' ? OWNED : board(e)))
  on('agent.list', async () => {
    if (holdList) { holdList = false; await waiting.wait() }
    return { value: [] }
  })
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.tool_use_id }))
  mock.clock(on)
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  const spawn = (name: string) => $.agent.spawn({ tool_use_id: name, description: `@${name}: work`,
    prompt: 'Read your brief.', subagentType: 'swarm:worker', provider: { plugin: 'swarm', tier: 'core' },
    parentModel: 'sonnet', background: true, fork: false })
  holdList = true
  const later = spawn('b')
  await waiting.held
  try {
    expect((await spawn('a')).agentId).toBe('a')
  } finally {
    waiting.open()
  }
  expect((await later).agentId).toBe('b')
  expect(seen.commands.filter(command => command.startsWith('started '))).toEqual(['started a a ', 'started b b '])
})

for (const writeLanded of [false, true]) test(`a failed start acknowledgement keeps only an agent whose address was saved (${writeLanded})`, async ($, on) => {
  const stopped: string[] = []
  const worker = { role: 'worker', id: '', killed: '' }
  const { answer, board } = owning(on, { board: () => '', roster: () => JSON.stringify({
    members: { coordinator: { role: 'coordinator' }, alice: worker },
  }) })
  on('process.run', (_, e) => {
    if (e.argv[3] === 'started') {
      if (writeLanded) worker.id = 'new-agent'
      else worker.killed = '1'
      return { value: { exitCode: 1, stdout: '', stderr: 'board write interrupted', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    return answer(board(e))
  })
  on('agent.list', () => ({ value: [] }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'new-agent' }))
  on('tool.call', (_, e) => {
    if (e.tool === 'TaskStop' && e.task_id) stopped.push(e.task_id)
    return { result: {} }
  })
  const clock = mock.clock(on)
  await settle(clock, $)
  const result = await $.agent.spawn({ tool_use_id: 'new', description: '@alice: work', prompt: 'Read your brief.',
    subagentType: 'swarm:worker', provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'sonnet',
    background: true, fork: false })
  if (writeLanded) expect(result.agentId).toBe('new-agent')
  else expect(result.model).toBe('sonnet')
  expect(stopped).toEqual(writeLanded ? [] : ['new-agent'])
})

test('a repeated kill neither refuses the current turn nor compacts it again', async ($, on) => {
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } })
  on('agent.list', () => ({ value: [] }))
  const clock = mock.clock(on)
  await settle(clock, $)
  await killCommand($)
  await clock.advance(100)
  await $.turn.start({ text: 'Continue', turnId: 'c1' })
  expect((await killCommand($)).text).toContain('already closed')
  expect((await toolCall($, { tool: 'Read', file_path: '/project/src/file' })).deny).toBeUndefined()
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'c1' })
  await clock.advance(100)
  expect(compacted.length).toBe(1)
})

test('kill finishes after turn accounting has already released the same run', async ($, on) => {
  const closed = gate()
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } },
    undefined, { afterClosing: closed.wait })
  on('agent.list', () => ({ value: [] }))
  const clock = mock.clock(on)
  await settle(clock, $)
  await $.turn.start({ text: 'Work', turnId: 'charged' })
  const killing = killCommand($)
  await closed.held
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer', turnId: 'charged',
    usage: { model: 'm', input_tokens: 10, output_tokens: 3, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } })
  closed.open()
  expect((await killing).text).toContain('1 member(s) retired')
  expect((await handedBack($, 'alice-1')).drop).toBeDefined()
  await clock.advance(100)
  expect(compacted).toHaveLength(1)
})

test('/swarm-kill refuses the agents its board named before it reads the roster', async ($, on) => {
  const roster = gate()
  let isHeld = false
  killable(on, { alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 } }, undefined, {
    hold: (path, state) => isHeld && state.closed === true && path.endsWith('/members.json') ? roster.wait() : undefined,
  })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice')] as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  isHeld = true
  const killing = killCommand($)
  await roster.held
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('retired')
  // and its hand-back is dropped from the same moment
  expect((await handedBack($, 'alice-1')).drop).toBeDefined()
  roster.open()
  await killing
})

test('/swarm:swarm after /swarm-kill offers Swarm again', async ($, on) => {
  killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } })
  on('agent.list', () => ({ value: [] }))
  on('agent.offer', () => ({ isOffered: true }))
  on('command.run', () => ({ text: '' }))
  const isOffered = async () => (await $.agent.offer({ agent: 'swarm:worker', description: '', source: 'plugin', provider: { plugin: 'swarm@swarm-local', tier: 'user' } })).isOffered
  const clock = mock.clock(on)
  await settle(clock, $)
  expect(await isOffered()).toBe(true)
  await killCommand($)
  expect(await isOffered()).toBe(false)
  await swarmCommand($, 'fix the parser')
  expect(await isOffered()).toBe(true)
})

test('a /swarm:swarm typed while a kill runs keeps Swarm offered, its skill and its conversation', async ($, on) => {
  const roster = gate()
  let isHeld = false
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, {
    hold: (path, state) => isHeld && state.closed === true && path.endsWith('/members.json') ? roster.wait() : undefined,
  })
  on('agent.list', () => ({ value: [] }))
  on('agent.offer', () => ({ isOffered: true }))
  on('command.run', () => ({ text: '' }))
  on('skill.prompt', (_, e) => ({ text: e.text }))
  const isOffered = async () => (await $.agent.offer({ agent: 'swarm:worker', description: '', source: 'plugin', provider: { plugin: 'swarm@swarm-local', tier: 'user' } })).isOffered
  const clock = mock.clock(on)
  await settle(clock, $)
  isHeld = true
  const killing = killCommand($)
  await roster.held
  isHeld = false
  await swarmCommand($, 'fix the parser')
  roster.open()
  await killing
  await clock.advance(10)
  expect(await isOffered()).toBe(true)
  expect((await $.skill.prompt({ skill: 'swarm', text: 'FULL SKILL', pluginName: 'swarm' })).text).toBe('FULL SKILL')
  expect(compacted).toEqual([])
})

test('a kill whose session ended while it read the roster leaves the next session alone', async ($, on) => {
  const roster = gate()
  let isHeld = false
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, {
    hold: (path, state) => isHeld && state.closed === true && path.endsWith('/members.json') ? roster.wait() : undefined,
  })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  isHeld = true
  const killing = killCommand($)
  await roster.held
  isHeld = false
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  roster.open()
  await killing
  await clock.advance(10)
  expect(compacted).toEqual([])
  expect((await handedBack($, 'alice-1')).drop).toBeUndefined()
})

test('a teammate address a kill retired is heard again from a live member of the run driven now', async ($, on) => {
  const NEXT = '/project/.swarm/next-20261122-100000'
  const next = { title: 'Next', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, alice: { role: 'worker', id: 'alice@team', last_read_seq: 0 } } }
  killable(on, { alice: { role: 'worker', id: 'alice@team', last_read_seq: 1 } }, undefined, {
    read: path => path === `${NEXT}/members.json` ? JSON.stringify(next) : path === `${NEXT}/board.jsonl` ? '' : undefined,
  })
  on('agent.list', () => ({ value: [{ id: 'agent-a', teammateId: 'alice@team', description: '@alice', type: 'swarm:worker', status: 'completed' }] as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  await killCommand($)
  expect((await handedBack($, 'alice@team')).drop).toBeDefined()
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${NEXT}" read coordinator` })
  await clock.advance(2000)
  expect((await handedBack($, 'alice@team')).drop).toBeUndefined()
  // the retired agent's own id stays dropped
  expect((await handedBack($, 'agent-a')).drop).toBeDefined()
})

for (const refusals of [1, 3]) test(`a compaction the host refuses is asked again twice at most (refused ${refusals} time(s))`, async ($, on) => {
  let refused = 0
  const { compacted, seen } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, {
    compact: () => { if (refused++ < refusals) throw new Error('a turn is running'); return undefined },
  })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  await killCommand($)
  for (let i = 0; i < 5; i++) await clock.advance(1000)
  expect(compacted.length).toBe(Math.min(refusals + 1, 3))
  expect(seen.toasts.some(text => text.includes('could not be compacted'))).toBe(refusals >= 3)
})

test('a kill the board committed before it failed is finished from the roster', async ($, on) => {
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, { failsAfterClosing: true })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const killed = await killCommand($)
  expect(killed.text).toContain('1 member(s) retired')
  expect((await handedBack($, 'alice-1')).drop).toBeDefined()
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'alice-1' })).deny).toContain('retired')
  await clock.advance(10)
  expect(compacted.length).toBe(1)
})

test('a poll that read the roster before the kill does not let a retired member go on', async ($, on) => {
  const poll = gate()
  let isHolding = false
  let stale = ''
  killable(on, { alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 } }, undefined, {
    // the next poll's roster read captures the run still open, then waits until the test lets it go
    hold: (path, state) => {
      if (!isHolding || path !== `${OWNED}/members.json`) return undefined
      isHolding = false
      stale = JSON.stringify(state)
      return poll.wait()
    },
    read: path => stale && path === `${OWNED}/members.json` ? stale : undefined,
  })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice')] as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  isHolding = true
  const polling = clock.advance(2000)
  await poll.held
  expect(stale).toContain('"id":"alice-1"')
  await killCommand($)
  // the poll's read of the roster as it was before the kill lands afterwards
  poll.open()
  await polling
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" status` })
  await clock.advance(2000)
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/alice/a.ts', old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny).toContain('retired')
})

test('a compaction an old kill still owes is cancelled by a new run', async ($, on) => {
  let refused = 0
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, {
    compact: () => { if (refused++ < 1) throw new Error('a turn is running'); return undefined },
  })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  on('command.run', () => ({ text: '' }))
  const clock = mock.clock(on)
  await settle(clock, $)
  await killCommand($)
  await clock.advance(10)
  expect(compacted.length).toBe(1)
  await $.command.run({ command: 'swarm:swarm', args: 'a new task', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 80 } })
  for (let i = 0; i < 4; i++) await clock.advance(1000)
  expect(compacted.length).toBe(1)
})

test('/clear leaves nothing of a kill to the next conversation', async ($, on) => {
  const { compacted } = killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  await $.turn.start({ text: 'Continue coordinating', turnId: 'c1' })
  await killCommand($)
  await $.session.end({ reason: 'clear', sessionId: 'fixture-conversation', resume: { id: 'fixture-conversation' } })
  await clock.advance(10)
  expect((await handedBack($, 'alice-1')).drop).toBeUndefined()
  expect((await toolCall($, { tool: 'Read', file_path: '/project/a.ts' })).deny).toBeUndefined()
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'n1', reason: 'answer' })
  await clock.advance(10)
  expect(compacted).toEqual([])
})

test('a process scan that failed with nothing listed is reported as not made', async ($, on) => {
  killable(on, { alice: { role: 'worker', id: 'alice-1', last_read_seq: 1 } }, undefined, { lsofFails: true })
  let agents: unknown[] = []
  on('agent.list', () => ({ value: agents as never }))
  const clock = mock.clock(on)
  await settle(clock, $)
  expect((await killCommand($)).text).toContain('the process list could not be read')
})

test('coordinator Bash is read for writes while a run is open, and the workflow\'s own commands pass', async ($, on) => {
  let closed = false
  const { answer, board } = owning(on, {
    board: () => '',
    roster: () => JSON.stringify({ title: 'T', closed, members: { coordinator: { role: 'coordinator' }, w: { role: 'worker', id: 'a1', paths: 'src' } } }),
  })
  // git answers for a cache folder: `src/dist` holds a file the repository tracks, and every other folder holds none.
  on('process.run', (_, e) => lsFiles(e.argv, ['/project:/project/src/dist/index.ts']) ?? answer(board(e)))
  on('agent.list', () => ({ value: [] }))
  mock.env(on, { TMPDIR: '/tmp/T' })
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', command })).deny ?? ''
  // Every shape that writes a project file is refused, whatever carries the write.
  for (const command of ['printf x >> /project/src/a.ts', 'echo x | tee /project/src/a.ts', "sed -i '' s/a/b/ /project/src/a.ts",
    "cat > /project/src/a.ts <<'EOF'\nx\nEOF", 'git add /project/src/a.ts && git commit -q -m x', 'bash -c \'echo x > /project/src/a.ts\'',
    'echo x > /tmp/ok.log && cp /tmp/ok.log /project/src/a.ts']) {
    expect([command, await bash(command)]).toEqual([command, expect.stringContaining('Register a worker')])
  }
  expect(['inline', await bash(`python3 -c 'open("/project/src/a.ts", "w")'`)]).toEqual(['inline', expect.stringContaining('inline program')])
  expect(await bash('python3 -c "print(1)"')).toContain('checks --stop')
  expect(await bash('while pgrep -f xcodebuild; do sleep 5; done')).toContain('the board wakes you when they end')
  expect(await bash('python3 /p/verify.py /r /p checks')).toContain('checks --stop ends the ones that run')
  expect(['commit', await bash('git commit -am "done"')]).toEqual(['commit', expect.stringContaining('does not commit')])
  expect(['hidden', await bash('X="echo x > /project/src/a.ts"; eval "$X"')]).toEqual(['hidden', expect.stringContaining('cannot be read')])
  // A folder named like a cache is no permission: a tracked `src/dist/index.ts` and anything under a run are project files.
  for (const command of ['echo {} > /project/.swarm/build/members.json', 'printf x >> /project/src/dist/index.ts']) {
    expect([command, await bash(command)]).toEqual([command, expect.stringContaining('Register a worker')])
  }
  // An init held in a variable of the line is read for what it is; a script it does not run takes no exception from it.
  expect(['held init', await bash('R=/p/board.py; $R /project/.swarm/x init t')]).toEqual(['held init', ''])
  expect(['printed init beside a source',
    await bash("R=$(echo 'board.py X init title'); source /tmp/cleanup.sh")]).toEqual(['printed init beside a source', expect.stringContaining('cannot name')])
  // Every reason in one refusal: the second would otherwise cost a second step at the run's largest context.
  const both = await bash("S=$(pwd); cat a > $S/body.md; python3 -c 'print(1)'")
  expect([both.includes('cannot name'), both.includes('inline program'), both.includes('cat > "$TMPDIR/notes.md"')]).toEqual([true, true, true])
  expect(['held temporary path', await bash('f="$TMPDIR/pr.md" && gh pr view 1 > "$f" && gh pr edit 1 --body-file "$f"')]).toEqual(['held temporary path', ''])
  expect(['mktemp folder', await bash('d=$(mktemp -d) && git diff > "$d/a.diff"')]).toEqual(['mktemp folder', ''])
  expect(['held literal path', await bash('S=/tmp/x; cat a > $S/body.md')]).toEqual(['held literal path', ''])
  expect(['held git', await bash('T=/usr/bin/git; $T commit -am x')]).toEqual(['held git', expect.stringContaining('Nothing in it ran')])
  expect(['moved TMPDIR', await bash('read TMPDIR <<< /project/src; echo x > $TMPDIR/a')]).toEqual(['moved TMPDIR', expect.stringContaining('cannot name')])
  // The board's and the verifier's own commands, read-only ones, and writes outside the checkout or into a cache pass.
  for (const command of [`python3 /p/board.py "${OWNED}" post coordinator 'note' --no-ask`, `python3 /p/verify.py "${OWNED}" /project commit c1`,
    'python3 -B tests/check.py', 'bun test hooks/units.test.ts', 'claude plugin test .', 'git fetch', 'git status', 'git diff --stat',
    'echo x > "$TMPDIR/out.log"', 'echo x > /project/node_modules/pkg/a.js', 'echo x > /project/dist/out.js', 'cat /project/src/a.ts']) {
    expect([command, await bash(command)]).toEqual([command, ''])
  }
  // A closed run's files are its own to put right again.
  closed = true
  await clock.advance(2000)
  expect(['after close', await bash('printf x >> /project/src/a.ts')]).toEqual(['after close', ''])
})

test('the board-init exception excuses the one init invocation, never a neighbour beside it', async ($, on) => {
  const { answer, board } = owning(on, {
    board: () => '',
    roster: () => JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator' }, w: { role: 'worker', id: 'a1', paths: 'src' } } }),
  })
  on('process.run', (_, e) => lsFiles(e.argv, ['/project:/project/src/dist/index.ts']) ?? answer(board(e)))
  on('agent.list', () => ({ value: [] }))
  mock.env(on, { TMPDIR: '/tmp/T' })
  // What the tool would run, had the guard let it through: a refused call never reaches this.
  let ran = 0
  on('tool.call', () => { ran++; return { result: {} } })
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', command })).deny ?? ''
  // A lone init, held in a variable of the line (single- or multi-statement), in a substitution, or typed out, still runs.
  for (const command of ['R=/p/board.py; $R /project/.swarm/x init t', 'R=/p/board.py && $R /project/.swarm/x init "Next"',
    'R=/p/board.py; R=$(python3 $R /project/.swarm/x init t)', 'python3 /p/board.py /project/.swarm/x init t']) {
    const before = ran
    expect([command, await bash(command)]).toEqual([command, ''])
    expect([command, ran]).toEqual([command, before + 1])
  }
  // The git a variable names rides no exemption from the init beside it: the call is denied before Bash starts, so the
  // commit never reaches the tool.
  const before = ran
  expect(['hidden commit', await bash('TOOL=git; R=/p/board.py; $TOOL commit -am "x"; $R /project/.swarm/x init t')])
    .toEqual(['hidden commit', expect.stringContaining('Nothing in it ran')])
  expect(['hidden commit reaches the tool', ran]).toEqual(['hidden commit reaches the tool', before])
  // A file write hidden beside the init is refused the same way, whether it is a command or a target read from a variable.
  for (const command of ['R=/p/board.py; $R /project/.swarm/x init t; WRITE="echo x >> /project/src/a.ts"; eval "$WRITE"',
    'R=/p/board.py; $R /project/.swarm/x init t; $WRITE /project/src/a.ts',
    'R=/p/board.py; $R /project/.swarm/x init t\necho x > $OUT/ok.log']) {
    expect([command, await bash(command)]).toEqual([command, expect.stringContaining('Nothing in it ran')])
  }
})

test('a removal is checked against the name it removes, never the file a link points to', async ($, on) => {
  const { answer, board } = owning(on, {
    stat: path => path === '/project/link' ? { realPath: '/tmp/external.txt', kind: 'file' } : undefined,
    board: () => '',
    roster: () => JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator' }, w: { role: 'worker', id: 'a1', paths: 'src' } } }),
  })
  on('process.run', (_, e) => lsFiles(e.argv) ?? answer(board(e)))
  on('agent.list', () => ({ value: [] }))
  mock.env(on, { TMPDIR: '/tmp/T' })
  on('tool.call', () => ({ result: {} }))
  // `/project/link` is a link to a file outside the checkout, as the host reads it.
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', command })).deny ?? ''
  // The link itself is a project file, whatever it points to: `unlink` and `rm` take it away from the checkout.
  expect(['unlink', await bash('unlink /project/link')]).toEqual(['unlink', expect.stringContaining('Register a worker')])
  expect(['rm', await bash('rm /project/link')]).toEqual(['rm', expect.stringContaining('Register a worker')])
  // A write through the same name is the file it points to, which lies outside the checkout and passes.
  expect(['write through the link', await bash('printf x >> /project/link')]).toEqual(['write through the link', ''])
})

test('a member whose run or roster cannot be read is refused, not passed as an ordinary agent', async ($, on) => {
  const failRoster = true
  served(on, {
    board: () => '',
    roster: () => {
      if (failRoster) throw new Error('EIO')
      return JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator' }, parser: { role: 'worker', id: 'a1', last_read_seq: 1 } } })
    },
  })
  on('agent.list', () => ({ value: [
    agent('a1', 'parser'),
    { id: 'x1', description: 'a plain helper', type: 'general-purpose', status: 'running' },
  ] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const edit = async (agentId: string) => (await toolCall($, { tool: 'Edit', agentId, file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' })).deny ?? ''
  // This module load placed no agent (as after a reload), and the roster cannot be read: nothing about the call can be checked.
  expect(['member', await edit('a1')]).toEqual(['member', expect.stringContaining("could not read the run's roster")])
  const bash = await toolCall($, { tool: 'Bash', agentId: 'a1', command: 'echo x > src/a.ts' })
  expect(['member bash', bash.deny ?? '']).toEqual(['member bash', expect.stringContaining("could not read the run's roster")])
  expect(['ordinary agent', await edit('x1')]).toEqual(['ordinary agent', ''])
})

test('a member writes in the folder its line makes, and is told why a write that may stay in the project is refused', async ($, on) => {
  const roster = JSON.stringify({ title: 'Team', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } })
  served(on, { board: () => '', roster: () => roster, exists: path => path === '/project/.git' })
  idleHost(on, agent('alice-1', 'alice'))
  mock.env(on, { TMPDIR: '/tmp/T' })
  const clock = mock.clock(on)
  await settle(clock, $)
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })).deny ?? ''
  expect(['made folder', await bash('mkdir -p "$TMPDIR/h" && cd "$TMPDIR/h" && echo x > a.swift')]).toEqual(['made folder', ''])
  expect(['held path', await bash('O=/tmp/T/rv; mkdir -p $O; git diff > $O/a.diff')]).toEqual(['held path', ''])
  const stray = await bash('mkdir -p /tmp/T/p && cd /tmp/T/p && ls\ncat > p.swift')
  expect(stray).toContain('name the file by its full path')
  // Asked for, the file would be granted: a claim on a project file nobody means to write.
  expect(stray).not.toContain('--needs=')
})

test('A2: a shell cd into the run folder does not move the claim base', async ($, on) => {
  const roster = JSON.stringify({ title: 'Team', members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } })
  // The coordinator's own `cd .swarm/<run>` moved the shell's folder; the project's stays where the session started.
  served(on, {
    board: () => '', roster: () => roster, cwd: () => OWNED, root: () => '/project',
    exists: path => path === '/project/.git',
  })
  idleHost(on, agent('alice-1', 'alice'))
  const clock = mock.clock(on)
  await settle(clock, $)
  const edit = async (file_path: string) => (await toolCall($, { tool: 'Edit', file_path, old_string: 'a', new_string: 'b', agentId: 'alice-1' })).deny
  expect(await edit('/project/src/alice/a.ts')).toBeUndefined()
  expect(await edit('/project/src/bob/b.ts')).toContain('not "src/bob/b.ts"')
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', command, agentId: 'alice-1' })).deny
  expect(await bash('echo x > /project/src/alice/a.ts')).toBeUndefined()
  expect(await bash('echo x > /project/src/bob/b.ts')).toContain('not "src/bob/b.ts"')
})

test('A4: deliver sends nothing to a verifier held for a candidate', async ($, on) => {
  const policy = {
    wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '',
    accept: 'coordinator', close: 'coordinator', handover: 'on', context_cap: '120000',
  }
  const state = {
    title: 'Held verifier',
    policy,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      v: { role: 'verifier', id: 'ver1', checks_held: '1', last_read_seq: 0 } as Record<string, unknown>,
    },
  }
  const { answer, board } = owning(on, {
    board: () => [{ seq: 1, time: '2026-11-16T14:03:22+0100', agent: 'coordinator', to: ['v'], text: '@v a note about the seam', ask: false }]
      .map(post => JSON.stringify(post)).join('\n'),
    roster: () => JSON.stringify(state),
  })
  on('process.run', (_, e) => answer(e.argv[3] === 'claim' ? 'a'.repeat(32)
    : e.argv[3] === 'attention' ? JSON.stringify({ items: [], policy, quiet: null }) : board(e)))
  idleHost(on, agent('ver1', 'v', 'idle', 'verifier'))
  const sends: string[] = []
  on('session.send', (_, e) => {
    sends.push(e.text)
    return { isDelivered: true }
  })
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  for (let i = 0; i < 4; i++) await clock.advance(2000)
  expect(sends).toEqual([])
  // Released by its candidate, the same note reaches it.
  delete state.members.v!.checks_held
  await clock.advance(2000)
  expect(sends.some(text => text.includes('read v'))).toBe(true)
})

test('a successor starts only once its predecessor\'s worktree is known to run nothing', async ($, on) => {
  const state = swarmOf({
    w: { role: 'worker', id: 'w-1', killed: '1', replaced_by: 'w-2', isolated: '1', last_read_seq: 1 } as Record<string, unknown>,
    'w-2': { role: 'worker', id: '', last_read_seq: 1 },
  })
  const { answer, board } = owning(on, {
    board: () => posts({ agent: 'coordinator', to: ['w-2'], text: '@w-2 BRIEF', ask: false }),
    roster: () => JSON.stringify(state),
  })
  const said = (exitCode: number, stdout: string, stderr: string) =>
    ({ value: { exitCode, stdout, stderr, isStdoutTruncated: false, isStderrTruncated: false } })
  const listing = 'p4242\nn/project/.claude/worktrees/agent-w-1/sub\n'
  let lsof: () => ReturnType<typeof said> = () => said(0, listing, '')
  let ps: () => ReturnType<typeof said> = () => said(0, ' 4242 /usr/bin/node\n', '')
  let isInstalled = true
  on('process.run', (_, e) => {
    if (e.argv[0] === 'lsof' && !isInstalled) throw new Error('spawn lsof ENOENT')
    if (e.argv[0] === 'lsof') return e.argv[1] === '-v' ? said(0, '', 'lsof version') : lsof()
    if (e.argv[0] === 'ps') return ps()
    return answer(board(e))
  })
  on('agent.list', () => ({ value: [] as never }))
  on('agent.spawn', () => ({ model: 'sonnet', agentId: 'w2-1' }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await drives($)
  await clock.advance(2000)
  const start = () => $.agent.spawn({
    tool_use_id: 'start-w2', prompt: 'Use the board.', description: '@w-2: the piece', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false,
  })
  expect((await start()).deny).toContain('left running in its worktree: 4242 (node)')
  // ps only names what lsof found: failing, it hides nothing
  ps = () => { throw new Error('timed out') }
  expect((await start()).deny).toContain('4242 (name unknown)')
  // a scan that failed is no empty one, and the refusal says where to look
  for (const failed of [() => said(1, '', 'lsof: illegal option'), (): ReturnType<typeof said> => { throw new Error('timed out') }]) {
    lsof = failed
    const { deny } = await start()
    expect(deny).toContain('lsof failed')
    expect(deny).toContain('worktrees/agent-w-1')
  }
  // exit 1 with nothing said is lsof's "nothing found"
  lsof = () => said(1, '', '')
  expect((await start()).agentId).toBe('w2-1')
  // a member that worked in the shared checkout has no worktree to scan, and a machine without lsof starts with a note
  lsof = () => { throw new Error('timed out') }
  state.members.w!.isolated = '0'
  expect((await start()).agentId).toBe('w2-1')
  state.members.w!.isolated = '1'
  isInstalled = false
  expect((await start()).agentId).toBe('w2-1')
  const told = await toolCall($, { tool: 'Bash', command: 'git status' })
  expect(JSON.stringify((told as { context?: unknown }).context)).toContain('lsof is not on this machine')
})

test('a piece the board hands over costs the coordinator one wake, and a refused claim sends nothing', async ($, on) => {
  const policy = {
    wake_on_ready: 'off', wake_on_turn_end: 'off', wake_on_note: 'off', auto_grant: 'off', protected: '',
    accept: 'coordinator', close: 'coordinator', handover: 'on', auto_handover: 'on', context_cap: '',
  }
  const members: Record<string, Record<string, unknown>> = {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    w: { role: 'worker', id: 'a1', last_read_seq: 1 },
    k: { role: 'worker', id: 'a2', last_read_seq: 1 },
  }
  const list: Parameters<typeof posts>[number][] = [{ agent: 'coordinator', to: ['w'], text: '@w BRIEF', ask: false, brief: 'w' }]
  let items: Record<string, unknown>[] = []
  let handing = 'running'
  const { seen, answer, board } = owning(on, { board: () => posts(...list), roster: () => JSON.stringify({ title: 'Handover', policy, members }) })
  on('process.run', (_, e) => {
    if (e.argv[3] === 'attention') return answer(JSON.stringify({ items, members: {}, policy, quiet: null }))
    if (e.argv[3] === 'claim') {
      seen.commands.push('claim')
      return { value: { exitCode: 1, stdout: '', stderr: '@k is not woken: @k-2 takes over its piece\n', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    return answer(board(e))
  })
  on('tool.call', (_, e) => {
    // the member's own `ready` is the command in which the board hands its piece over
    if (e.agentId !== 'a1') return { result: {} }
    Object.assign(members.w!, { killed: '1', replaced_by: 'w-2', handed_over: 'ready' })
    members['w-2'] = { role: 'worker', last_read_seq: 2, generation: 1 }
    list.push({ agent: 'w', to: ['coordinator'], text: 'READY\ndone', ask: false, kind: 'ready', uncovered: ['the lexer'] },
      { agent: 'coordinator', to: ['w-2'], text: '@w-2 BRIEF (replaces w)', ask: false, brief: 'w-2' })
    items = [{ kind: 'unstarted', member: 'w-2', seq: 3, text: 'start w-2' }]
    return { result: { stdout: 'posted #2 -> @coordinator\nposted #3 -> @w-2\n' } }
  })
  on('agent.list', () => ({ value: [
    { id: 'a1', description: '@w', type: 'swarm:worker', status: handing },
    // at rest: a running member's mention is held a minute, and this test is about the claim
    agent('a2', 'k', 'idle'),
  ] as never }))
  on('fs.write', () => ({ value: undefined }))
  const sends: string[] = []
  on('session.send', (_, e) => {
    sends.push(e.text)
    return { isDelivered: true }
  })
  const clock = mock.clock(on)
  await drives($)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c0', reason: 'answer' })
  await $.turn.start({ text: '', turnId: 'w1', agentId: 'a1' } as never)
  await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" ready w --uncovered='["the lexer"]'`, agentId: 'a1' })
  // retired by its own command: from the next poll on the guard refuses what it tries
  await clock.advance(2000)
  expect((await toolCall($, { tool: 'Bash', command: 'npm test', agentId: 'a1' })).deny).toContain('has been retired')
  // while it still ends that turn a start would be refused, so none is asked for
  expect(seen.prompts).toEqual([])
  handing = 'completed'
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'w1', reason: 'answer', agentId: 'a1' } as never)
  const words = await $.prompt.submit({ text: '<agent-message from="a1">\n[Subagent hand-back] The parser is done and the lexer is left.</agent-message>', origin: { kind: 'peer' }, wait: false })
  const ended = await $.prompt.submit({ text: '<task-notification><task-id>a1</task-id><status>completed</status></task-notification>', origin: { kind: 'task-notification' }, wait: false })
  expect([words.drop, ended.drop].map(Boolean)).toEqual([true, true])
  // the READY it closed on rides on the one notice that asks for the successor
  list.push({ agent: 'coordinator', to: ['k'], text: '@k one more case', ask: false })
  for (let i = 0; i < 10; i++) await clock.advance(2000)
  const notices = seen.prompts.filter(text => text.startsWith('Swarm:'))
  expect(notices).toHaveLength(1)
  expect(notices[0]).toContain('@w-2: each has a brief')
  expect(notices[0]).toContain('from #2 on')
  // the board answered @k's claim with a handover of its own: nothing is sent and nothing is marked sent
  expect(seen.commands).toContain('claim')
  expect(sends).toEqual([])
  expect(seen.commands.some(command => command.startsWith('woke') || command.startsWith('unclaim'))).toBe(false)
})

// A run made with `coordinator=agent`: the agent its roster names coordinates, by its id, and this conversation leads.
const COORDINATED = `python3 /p/board.py "${OWNED}"`
const asked = ($: Parameters<typeof toolCall>[0], input: Record<string, unknown>) => toolCall($, input as ToolInput)

test('the agent that holds the coordinator\'s role is held to every guard of the coordinator', async ($, on) => {
  const { seen, ran } = await ledRun($, on)
  const refused: readonly (readonly [Record<string, unknown>, string])[] = [
    [{ tool: 'Edit', file_path: '/project/src/parser.ts', old_string: 'a', new_string: 'b' }, 'does not edit project files'],
    [{ tool: 'Write', file_path: '/project/notes.md', content: 'x' }, 'does not edit project files'],
    [{ tool: 'Bash', command: 'echo x > /project/src/parser.ts' }, 'Swarm'],
    [{ tool: 'Bash', command: 'git commit -am x' }, 'does not commit'],
    [{ tool: 'Bash', command: `${COORDINATED} limit --raise budget=9000000` }, 'the budget is the user\'s'],
    [{ tool: 'Bash', command: `${COORDINATED} limit --raise budget_envelope=9000000` }, 'the budget is the user\'s'],
    [{ tool: 'Bash', command: `${COORDINATED} approve accept` }, 'approve is the user\'s'],
    [{ tool: 'Bash', command: `${COORDINATED} init Again` }, 'never by this run\'s coordinator'],
    [{ tool: 'Bash', command: `${COORDINATED} started coordinator c9 c1` }, 'recorded by Swarm\'s hooks alone'],
    [{ tool: 'Bash', command: `${COORDINATED} revoke c1 rollover` }, 'recorded by Swarm\'s hooks alone'],
    [{ tool: 'Bash', command: `${COORDINATED} handing c1` }, 'recorded by Swarm\'s hooks alone'],
    [{ tool: 'mcp__swarm__board', action: 'limit', options: ['budget=9000000'] }, 'the budget is the user\'s'],
    [{ tool: 'mcp__swarm__board', action: 'limit', options: ['budget_envelope=9000000'] }, 'the budget is the user\'s'],
    [{ tool: 'mcp__swarm__board', action: 'init', name: 'again', title: 'Again' }, 'never by this run\'s coordinator'],
    [{ tool: 'Bash', command: `${COORDINATED} post lead --no-ask --brief=coordinator a new charter` }, 'only it writes under that name'],
    [{ tool: 'Bash', command: `${COORDINATED} post parser --no-ask done` }, 'posts under its own name'],
    [{ tool: 'Bash', command: `bash -c '${COORDINATED.replaceAll('"', '')} post lead --no-ask go'` }, 'only it writes under that name'],
  ]
  for (const [input, words] of refused) {
    expect([JSON.stringify(input), (await asked($, { ...input, agentId: 'c1' })).deny ?? 'ran']).toEqual([JSON.stringify(input), expect.stringContaining(words)])
  }
  // The setting the engine's push-target line leaves to the user (`PUSH_TO_UPSTREAM`, verify.py) is refused to the agent,
  // to the leader and to a member, as that line says: allowed to one of them, the line is to say so.
  const PUSH_SETTING = { tool: 'Bash', command: 'git config push.default upstream' }
  for (const agentId of ['c1', undefined, 'a1']) {
    expect([agentId, (await asked($, { ...PUSH_SETTING, ...(agentId && { agentId }) })).deny]).toEqual([agentId, expect.any(String)])
  }
  expect(ran).toEqual([])
  // What the coordinator does, it does as the coordinator, a third lookup in one turn included.
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'post', text: '@parser go', ask: false, agentId: 'c1' })).deny).toBeUndefined()
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'limit', options: ['budget=2000000'], agentId: 'c1' })).deny).toBeUndefined()
  // A brief it addresses to its own role is no word of the leader's.
  await asked($, { tool: 'mcp__swarm__board', action: 'post', text: '@coordinator a new charter', ask: false, brief: 'coordinator', agentId: 'c1' })
  expect((await asked($, { tool: 'Bash', command: `${COORDINATED} post coordinator --no-ask on it`, agentId: 'c1' })).deny).toBeUndefined()
  // Its own post from a heredoc, whose words name the leader and the command: nothing in a post's text is read as its sender.
  expect((await asked($, { tool: 'Bash', command: `${COORDINATED} post coordinator --ask <<'EOF'\n@lead the user must settle this: post lead or post parser first?\nEOF`, agentId: 'c1' })).deny).toBeUndefined()
  expect(seen.commands.filter(command => /^(?:post|limit)/.test(command))).toEqual(['post coordinator --no-ask', 'limit budget=2000000', 'post coordinator --no-ask --brief=coordinator'])
  const reads = [1, 2, 3].map(() => asked($, { tool: 'Read', file_path: '/project/src/a.ts', agentId: 'c1' }))
  expect((await Promise.all(reads)).filter(read => read.deny?.includes('repository lookup'))).toHaveLength(1)
})

test('the host\'s wake of a member whose own background command ended goes through while an agent coordinates, and one that does not goes to the coordinator', async ($, on) => {
  const printed = { value: { stdout: '' } as Record<string, unknown> }
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const led = await ledRun($, on, undefined, {}, () => printed.value)
  for (const one of led.agents) one.status = 'completed'
  // The shape is the host's documented one: `resume.agentId`, the resuming message as `prompt`, no parent.
  const note = (task: string) => `[SYSTEM NOTIFICATION - NOT USER INPUT]\nThis is an automated event.\n<task-notification>\n<task-id>${task}</task-id>\n<status>completed</status>\n</task-notification>`
  const wake = async (agentId: string, prompt: string) => (await $.agent.spawn({
    tool_use_id: '', prompt, description: agentId === 'a1' ? '@parser: parser' : '@lexer: lexer', subagentType: 'swarm:worker',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId },
  } as never)).deny
  const background = async (agentId: string, task: string) => {
    printed.value = { stdout: '', backgroundTaskId: task }
    await toolCall($, { tool: 'Bash', command: 'echo build', agentId })
    printed.value = { stdout: '' }
  }
  const told = () => led.sends.map(send => send.text).join('\n')
  await background('a1', 'b1')
  await background('a1', 'b2')
  expect(await wake('a1', note('b1'))).toBeUndefined()
  expect(led.seen.commands.filter(command => command.startsWith('event wake '))).toEqual(['event wake {"member":"parser","trigger":"command","source":"b1"}'])
  // the same notice brought here after the wake starts nobody's turn
  const brought = async (task: string) => (await $.prompt.submit({ text: note(task).slice(note(task).indexOf('<task')), origin: { kind: 'task-notification' } } as never)).drop
  expect(await brought('b1')).toContain('was told of its end')
  // a message the leader wrote stays refused, and is no news for the coordinator
  expect(await wake('a1', 'Go on.')).toContain('an agent coordinates this run')
  await led.clock.advance(20_000)
  expect(told()).not.toContain('background command')
  // another member's command is no reason to wake this one
  expect(await wake('a2', note('b2'))).toContain('an agent coordinates this run')
  await led.clock.advance(20_000)
  expect(told()).toContain('A background command of @lexer\'s (task b2) ended')
  await turnOf($, 'c1-told', 'c1')
  // with no message appended, the command it still waits for is the reason, once
  expect(await wake('a1', '')).toBeUndefined()
  expect(await wake('a1', '')).toContain('an agent coordinates this run')
  // refused for a reason of its own: said, not lost
  await background('a1', 'b3')
  led.state.members.parser!.paused = 'spent its budget'
  expect(await wake('a1', note('b3'))).toContain('is paused')
  await led.clock.advance(20_000)
  expect(told()).toContain('(task b3) ended, and @parser was not woken for it: @parser is paused')
  // should the host bring the notice here instead, it starts no turn of the leader's
  await background('a2', 'b4')
  expect(await brought('b4')).toContain('the coordinator is told')
})

for (const [agentId, name, type, refusal, told] of [
  ['a1', 'parser', 'worker', 'is paused', 'A background command of @parser\'s (one of tasks b1, b2) ended, and @parser was not woken for it'],
  ['c1', 'coordinator', 'coordinator', 'does not hold the coordinator', 'A background command of the coordinator before you ended, and nobody has read its result. The host did not say which of tasks b1, b2'],
] as const) {
  test(`the host's wake of @${name} that names no command settles none of two, and is logged and passed on as such`, async ($, on) => {
    const printed = { value: { stdout: '' } as Record<string, unknown> }
    on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
    const led = await ledRun($, on, undefined, {}, () => printed.value)
    for (const one of led.agents) one.status = 'completed'
    for (const task of ['b1', 'b2']) {
      printed.value = { stdout: '', backgroundTaskId: task }
      await toolCall($, { tool: 'Bash', command: 'echo build', run_in_background: true, agentId })
    }
    printed.value = { stdout: '' }
    const wake = async (prompt = ''): Promise<string | undefined> => (await $.agent.spawn({
      tool_use_id: '', prompt, description: `@${name}: x`, subagentType: `swarm:${type}`,
      provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId },
    } as never)).deny
    const dropOf = async (task: string): Promise<string | undefined> =>
      (await $.prompt.submit({ text: `<task-notification>\n<task-id>${task}</task-id>\n</task-notification>`, origin: { kind: 'task-notification' } } as never)).drop
    const ends = (): string[] => led.seen.commands.filter(command => command.startsWith('event command-end '))
    expect(await wake()).toBeUndefined()
    expect(ends()).toEqual([`event command-end {"member":"${name}","source":"b1,b2","outcome":"not settled: the host named none of several","owned":true}`])
    // Refused, the end is said without a guess at whose it was.
    if (name === 'coordinator') {
      Object.assign(led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
      led.agents.push({ ...led.agents[0], id: 'c2' })
    } else led.state.members.parser!.paused = 'spent its budget'
    await led.clock.advance(4000)
    expect(await wake()).toContain(refusal)
    await led.clock.advance(20_000)
    expect(led.sends.map(send => send.text).join('\n')).toContain(told)
    // Neither was settled: the end the host does name is told as that one's, and the other is then the only one left.
    expect([await dropOf('b1'), await dropOf('b2')].join()).not.toContain('was told of its end')
    delete led.state.members.parser!.paused
    Object.assign(led.state.members.coordinator!, { id: 'c1', former: [] })
    await led.clock.advance(4000)
    expect(await wake('<task-notification>\n<task-id>b2</task-id>\n</task-notification>')).toBeUndefined()
    expect(await wake()).toBeUndefined()
    expect(await dropOf('b1')).toContain('was told of its end')
  })
}

// Seen live: `sleep 20; gh pr checks 685 --watch` held a coordinator's turn for seven minutes, since the same
// command in the background was refused as a watcher.
test('a CI watch that ends by itself runs in the coordinator\'s background and wakes it once, and every other watcher is refused', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  await ledRun($, on)
  const deny = async (command: string) => (await asked($, { tool: 'Bash', command, run_in_background: true, agentId: 'c1' })).deny
  for (const command of ['gh pr checks 685 --watch', 'sleep 20; gh pr checks 685 --watch', 'sleep 20 && gh pr checks "$PR" -R o/r --watch --interval 30 | tail -5', 'gh run watch 123 --exit-status']) {
    expect([command, await deny(command)]).toEqual([command, undefined])
  }
  for (const command of [
    'sleep 20', 'sleep 20; gh pr checks 685', 'sleep 600; gh pr checks 685 --watch', 'gh pr checks 685 --watch; sleep 20', 'watch gh pr checks 685',
    'while ! gh pr checks 685 --watch; do sleep 5; done', 'until gh run watch 1; do :; done', `gh pr checks 685 --watch; ${COORDINATED} status`,
    'gh pr checks $(sleep 9) --watch', 'gh pr checks 685 --watch; tail -f log', 'npm run watch', 'gh pr checks 685; npm run x --watch',
  ]) expect([command, await deny(command)]).toEqual([command, expect.stringContaining('Do not run background watcher')])
  // Its end is the host's own resume of the coordinator, which goes through.
  const woken = await $.agent.spawn({
    tool_use_id: '', prompt: '<task-notification>\n<task-id>w1</task-id>\n<status>completed</status>\n</task-notification>', description: '@coordinator: runs the board', subagentType: 'swarm:coordinator',
    provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId: 'c1' },
  } as never)
  expect(woken.deny).toBeUndefined()
})

test('a member acts as itself alone while an agent coordinates, and never as its coordinator or its leader', async ($, on) => {
  const { seen } = await ledRun($, on)
  for (const command of ['post coordinator --no-ask go', 'read coordinator', 'post lead --no-ask go', 'member lexer killed=1', 'started coordinator a1 c1', 'revoke c1 rollover', 'limit budget=1']) {
    expect([command, Boolean((await asked($, { tool: 'Bash', command: `${COORDINATED} ${command}`, agentId: 'a1' })).deny)]).toEqual([command, true])
  }
  expect((await asked($, { tool: 'Edit', file_path: '/project/src/lexer.ts', old_string: 'a', new_string: 'b', agentId: 'a1' })).deny).toContain('@lexer')
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'limit', options: ['budget=1'], agentId: 'a1' })).deny).toBeTruthy()
  await asked($, { tool: 'mcp__swarm__board', action: 'post', text: '@coordinator done', ask: false, agentId: 'a1' })
  expect(seen.commands.filter(command => command.startsWith('post'))).toEqual(['post parser --no-ask'])
})

test('while an agent coordinates, this conversation posts to it, stops the run and sets the user\'s figures, and no more', async ($, on) => {
  const { seen, ran, state, board: commands } = await ledRun($, on)
  const board = (action: string, more: Record<string, unknown> = {}) => asked($, { tool: 'mcp__swarm__board', action, ...more })
  const refused: readonly (readonly [string, Record<string, unknown>])[] = [
    ['read', {}], ['member', { name: 'ui' }], ['replace', { name: 'parser', newName: 'p2' }], ['grant', { name: 'parser', paths: 'src/a.ts' }], ['dispatch', {}],
    ['milestone', { name: 'M1' }], ['confirm', { seq: 1 }], ['retry', { name: 'parser' }], ['handover', { name: 'parser' }], ['close', {}], ['checks', {}], ['resume', { name: 'parser' }], ['pause', { name: 'parser', text: 'wait' }],
    ['init', { name: 'again', title: 'Again' }],
  ]
  for (const [action, more] of refused) expect([action, (await board(action, more)).deny]).toEqual([action, expect.stringContaining('an agent coordinates this run')])
  for (const command of [`${COORDINATED} read coordinator`, `${COORDINATED} post coordinator --no-ask go`, `${COORDINATED} member ui role=worker`, `${COORDINATED} close`, `${COORDINATED} pause parser is stuck`,
    `cd /project && ${COORDINATED} dispatch`, `echo "$(${COORDINATED} dispatch)"`, `bash -c '${COORDINATED.replaceAll('"', '')} dispatch'`, `python3 /p/verify.py "${OWNED}" /project commit c1`]) {
    expect([command, Boolean((await asked($, { tool: 'Bash', command })).deny)]).toEqual([command, true])
  }
  // Seen live: two actions of its own, refused for the variables that held the script and the run folder.
  const held = (await asked($, { tool: 'Bash', command: `B=/p/board.py; R=${OWNED}; python3 $B $R limit --raise && python3 $B $R status` })).deny
  expect(held).toContain('Type the board script and the run folder in full')
  expect(held).toContain('`python3 $B $R status`')
  expect((await asked($, { tool: 'Bash', command: `${COORDINATED} status && ${COORDINATED} close` })).deny).toContain('Yours, and allowed when sent without the rest')
  for (const change of [{ tool: 'Edit', file_path: '/project/src/a.ts', old_string: 'a', new_string: 'b' }, { tool: 'Bash', command: 'echo x > /project/src/a.ts' }]) {
    const { deny } = await asked($, change)
    expect([change.tool, deny]).toEqual([change.tool, expect.stringMatching(/the leader does not .*Post the change to @coordinator/)])
    expect((await asked($, { ...change, agentId: 'c1' })).deny).toContain('Register a worker')
  }
  expect((await board('limit', { options: ['budget=9000000'] })).deny).toContain('the budget is the user\'s')
  expect([ran, commands()]).toEqual([[], []])
  await $.prompt.submit({ text: 'Raise the budget to 9M', origin: { kind: 'composer' }, wait: false })
  const passed: readonly (readonly [string, Record<string, unknown>])[] = [
    ['post', { text: '@coordinator The user wants the lexer first', ask: true }], ['limit', { options: ['budget=9000000'] }], ['pause', { text: 'wait' }], ['resume', {}], ['show', { seq: 1 }], ['status', {}],
  ]
  for (const [action, more] of passed) expect([action, (await board(action, more)).deny]).toEqual([action, undefined])
  expect(commands()).toEqual(['post lead --ask', 'limit --raise budget=9000000', 'pause wait', 'resume', 'show --post=1', 'status'])
  for (const command of ['post lead --no-ask go on', 'status', 'pause']) expect([command, (await asked($, { tool: 'Bash', command: `${COORDINATED} ${command}` })).deny]).toEqual([command, undefined])
  // The same conversation with nobody in the role coordinates, and briefs the one to come under its own name.
  seen.commands.length = 0
  delete state.members.coordinator!.id
  await asked($, { tool: 'mcp__swarm__board', action: 'pause' })
  expect((await board('member', { name: 'ui', options: ['role=worker'] })).deny).toBeUndefined()
  await board('post', { text: '@coordinator BRIEF', ask: false, brief: 'coordinator' })
  await board('post', { text: '@parser go', ask: false })
  expect(seen.commands.filter(command => command.startsWith('post'))).toEqual(['post lead --no-ask --brief=coordinator', 'post coordinator --no-ask'])
})

test('an agent whose role was revoked is refused its next call, whatever it calls', async ($, on) => {
  const { state } = await ledRun($, on)
  expect((await asked($, { tool: 'Grep', pattern: 'x', agentId: 'c1' })).deny).toBeUndefined()
  Object.assign(state.members.coordinator!, { id: 'c2', former: ['c1'] })
  await asked($, { tool: 'mcp__swarm__board', action: 'pause' })
  for (const input of [{ tool: 'mcp__swarm__board', action: 'read' }, { tool: 'mcp__swarm__board', action: 'post', text: '@parser go', ask: false }, { tool: 'Read', file_path: '/project/a' },
    { tool: 'Bash', command: 'ls' }, { tool: 'Bash', command: `${COORDINATED} post coordinator --no-ask go` }, { tool: 'Agent', subagent_type: 'swarm:worker', description: '@parser: x', prompt: 'x' }]) {
    expect([input, (await asked($, { ...input, agentId: 'c1' })).deny]).toEqual([input, expect.stringContaining('no longer hold the coordinator\'s role')])
  }
})

test('the leader\'s own Agent call gives the coordinator\'s role, once, and an agent\'s call never does', async ($, on) => {
  let started = 0
  on('agent.spawn', (_, e) => ({ model: e.model ?? '', agentId: `c${++started}` }))
  const { seen, state, stopped, isRefusing } = await ledRun($, on, {})
  const spawn = (more: Record<string, unknown> = {}) => $.agent.spawn({ tool_use_id: 't', prompt: 'Run it', description: '@coordinator: runs the board', subagentType: 'swarm:coordinator', parentModel: 'claude-opus-5-6', ...more } as never)
  const roleCommands = () => seen.commands.filter(command => command.startsWith('started'))
  expect((await spawn({ parentAgentId: 'a1' })).deny).toContain('never an agent')
  expect((await spawn({ description: '@parser: x' })).deny).toContain('@coordinator: ')
  expect([started, roleCommands()]).toEqual([0, []])
  // One the board does not take is stopped, and holds nothing.
  isRefusing.started = true
  await spawn()
  expect([stopped, state.members.coordinator!.id]).toEqual([['c1'], undefined])
  expect((await asked($, { tool: 'Bash', command: 'ls', agentId: 'c1' })).deny).toBeTruthy()
  isRefusing.started = false
  const own = await spawn()
  expect([own.agentId, own.model]).toEqual(['c2', 'claude-sonnet-5-6'])
  expect(state.members.coordinator!.id).toBe('c2')
  expect((await spawn()).deny).toContain('has a coordinator')
  // The role is the agent's from its first call on; its own start of a second one gives nobody anything.
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'c2' })).deny).toBeUndefined()
  expect((await spawn({ parentAgentId: 'c2' })).deny).toContain('never an agent')
  // Members are the coordinator's to start, no longer this conversation's.
  expect((await spawn({ subagentType: 'swarm:worker', description: '@parser: x' })).deny).toContain('an agent coordinates this run')
  expect(state.members.coordinator!.id).toBe('c2')
  expect(roleCommands()).toEqual(['started coordinator c1 ', 'started coordinator c2 '])
})

test('no coordinator is started for a run its conversation coordinates, a paused one or one out of budget', async ($, on) => {
  let started = 0
  on('agent.spawn', () => ({ model: 'x', agentId: `c${++started}` }))
  const { state } = await ledRun($, on, {})
  const refusal = async (change: Record<string, unknown>) => {
    const before = { ...state }
    Object.assign(state, change)
    const { deny } = await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@coordinator: x', subagentType: 'swarm:coordinator', parentModel: 'claude-opus-5-6' } as never)
    Object.assign(state, { paused: undefined, ...before })
    return deny
  }
  expect(await refusal({ policy: { coordinator: 'session' } })).toContain('not made with coordinator=agent')
  expect(await refusal({ paused: 'the user asked' })).toContain('is paused')
  expect(await refusal({ usage: { tokens: { coordinator: 3_000_000 } } })).toContain('spent its token budget')
  expect(await refusal({ limits: { sonnet: 'worker' } })).toContain('allows sonnet only for: worker')
  expect(started).toBe(0)
})

test('no coordinator is started before the board holds a brief for it, and both refusals name the call that posts one', async ($, on) => {
  let started = 0
  on('agent.spawn', () => ({ model: 'x', agentId: `c${++started}` }))
  const { list, state, seen } = await ledRun($, on, {})
  const [charter] = list.splice(0, 1, { agent: 'coordinator', to: ['coordinator'], text: '@coordinator BRIEF, by its words alone', ask: false })
  const spawn = async () => (await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@coordinator: x', subagentType: 'swarm:coordinator', parentModel: 'claude-opus-5-6' } as never)).deny
  const named = await asked($, { tool: 'mcp__swarm__board', action: 'post', name: 'charter', brief: 'coordinator', text: '@coordinator BRIEF', ask: false })
  expect(named.deny).toContain('not name. Nothing was posted. Send it again without name')
  expect(named.deny).toContain('brief "coordinator"')
  // with nobody in the role yet, the refusal is this conversation's in the log, the leader's: no coordinator made the call
  expect(seen.commands.filter(command => command.startsWith('event refused')).at(-1)).toContain('"member":"lead"')
  expect(await spawn()).toContain('action "post", brief "coordinator", ask false')
  expect([started, state.members.coordinator!.id]).toEqual([0, undefined])
  // A text past the limit is told its length with the call's other fault: each refusal costs the whole charter again.
  const LONG = `@coordinator BRIEF ${'x'.repeat(12_000)}`
  const charterPost = (name: string, text: string) => asked($, { tool: 'mcp__swarm__board', action: 'post', name, brief: 'coordinator', text, ask: false })
  const CUT = 'text is 12,019 characters and at most 12,000 are taken: cut 19.'
  expect((await charterPost('charter', LONG)).deny).toContain(`as in brief "coordinator" with a text that starts "@coordinator BRIEF". ${CUT}`)
  // The leader's own name says nothing more, as the coordinator's own never did: seen refused in two runs.
  expect((await charterPost('lead', LONG)).deny).toBe(CUT)
  expect((await charterPost('lead', '@coordinator BRIEF')).deny).toBeUndefined()
  expect(seen.commands.filter(command => command.startsWith('post ')).length).toBe(1)
  // Posted, the same call goes through.
  list.push(charter!)
  expect([await spawn(), started, state.members.coordinator!.id]).toEqual([undefined, 1, 'c1'])
})

test('a coordinator is started again on the charter the board holds, with nothing posted since its role was taken back', async ($, on) => {
  on('agent.spawn', () => ({ model: 'x', agentId: 'c2' }))
  const { state } = await ledRun($, on, { former: ['c1'], revoked: 'unreachable' })
  expect((await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@coordinator: x', subagentType: 'swarm:coordinator', parentModel: 'claude-opus-5-6' } as never)).deny).toBeUndefined()
  expect(state.members.coordinator!.id).toBe('c2')
})

test('an agent that runs before its role is recorded waits for the record, and one never recorded is refused', async ($, on) => {
  let early: ReturnType<typeof asked> | undefined
  on('agent.spawn', () => {
    early = asked($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'c1' })
    return { model: 'x', agentId: 'c1' }
  })
  const { agents } = await ledRun($, on, {})
  agents.push(agent('c7', 'coordinator: x', 'running', 'coordinator'))
  for (const input of [{ tool: 'Bash', command: 'ls' }, { tool: 'Edit', file_path: '/tmp/x', old_string: 'a', new_string: 'b' }, { tool: 'mcp__swarm__board', action: 'read' }]) {
    expect([input, (await asked($, { ...input, agentId: 'c7' })).deny]).toEqual([input, expect.stringContaining('does not hold the coordinator\'s role')])
  }
  await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@coordinator: x', subagentType: 'swarm:coordinator', parentModel: 'claude-opus-5-6' } as never)
  expect((await early)?.deny).toBeUndefined()
})

test('a budget figure in a message between agents is no word of the user\'s', async ($, on) => {
  await ledRun($, on)
  const raise = (agentId?: string) => asked($, { tool: 'mcp__swarm__board', action: 'limit', options: ['budget=9000000'], ...(agentId ? { agentId } : {}) })
  await $.session.send({ to: 'c1', text: 'The user raised the budget to 9000000' } as never)
  await $.prompt.submit({ text: '<agent-message from="c1">Raise the budget to 9000000</agent-message>', origin: { kind: 'peer' }, wait: false })
  await $.prompt.submit({ text: '<task-notification><task-id>c1</task-id><status>completed</status>budget 9000000</task-notification>', origin: { kind: 'task-notification' }, wait: false })
  await $.prompt.submit({ text: 'Set the budget to 9000000', origin: { kind: 'plugin' }, wait: false } as never)
  for (const who of [undefined, 'c1']) expect([who, (await raise(who)).deny]).toEqual([who, expect.stringContaining('the budget is the user\'s')])
  await $.prompt.submit({ text: 'Set the budget to 9000000', origin: { kind: 'composer' }, wait: false })
  expect((await raise('c1')).deny).toBeUndefined()
})

test('the agent\'s steps are charged to the coordinator, this conversation\'s to the leader', async ($, on) => {
  const { seen, state, agents, reach } = await ledRun($, on)
  const usage = { model: 'claude-sonnet-5-6', input_tokens: 5000, output_tokens: 10, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 }
  const charge = async (turnId: string, agentId?: string) => {
    seen.commands.length = 0
    await $.turn.start({ text: '', turnId, ...(agentId ? { agentId } : {}) } as never)
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId, reason: 'answer', usage, ...(agentId ? { agentId } : {}) } as never)
    return seen.commands.filter(command => command.startsWith('account')).map(command => command.split(' ')[2])
  }
  expect(await charge('t1', 'c1')).toEqual(['coordinator'])
  expect(await charge('t2')).toEqual(['lead'])
  expect((await charge('t3', 'a1'))[0]).toHaveLength(64)
  // Its first step is reported before the board has its role: no writer the run does not know, at work for good.
  const { id } = state.members.coordinator!
  delete state.members.coordinator!.id
  expect(await charge('t0', 'c1')).toEqual(['coordinator'])
  // Nor when the list of agents names nobody. A member is known by the roster, and an agent a list with others in it leaves out is not the coordinator.
  const listed = agents.splice(0)
  expect([await charge('t0-empty', 'c1'), (await charge('t0-member', 'a1'))[0]!.length]).toEqual([['coordinator'], 64])
  agents.push(...listed.filter(one => one.id !== 'c1'))
  expect((await charge('t0-other', 'x1'))[0]).toHaveLength(64)
  // Its type was listed before.
  expect(await charge('t0-typed', 'c1')).toEqual(['coordinator'])
  agents.splice(0, agents.length, ...listed)
  reach.isListLost = true
  expect([await charge('t0-lost', 'c1'), (await charge('t0-lost-member', 'a1'))[0]!.length]).toEqual([['coordinator'], 64])
  reach.isListLost = false
  state.members.coordinator!.id = id!
  // One that lost the role spent as the coordinator too, never as somebody the roster does not know.
  Object.assign(state.members.coordinator!, { id: 'c2', former: ['c1'] })
  expect(await charge('t4', 'c1')).toEqual(['coordinator'])
  delete (state as Record<string, unknown>).policy
  delete state.members.coordinator!.id
  expect(await charge('t5')).toEqual(['coordinator'])
})

test('with the list of agents lost, a member whose start is not recorded yet is charged as itself, never as the coordinator', async ($, on) => {
  const held = gate()
  on('agent.spawn', async (_, e) => {
    await held.wait()
    return { model: e.model ?? '' }
  })
  const { seen, state, agents, reach, clock } = await ledRun($, on)
  const usage = { model: 'claude-sonnet-5-6', input_tokens: 5000, output_tokens: 10, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 }
  const charge = async (turnId: string, agentId: string): Promise<string | undefined> => {
    seen.commands.length = 0
    await $.turn.start({ text: '', turnId, agentId } as never)
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId, reason: 'answer', usage, agentId } as never)
    return seen.commands.find(command => command.startsWith('account'))?.split(' ')[2]
  }
  const itself = expect.stringMatching(/^[0-9a-f]{64}$/)
  // The role is held, so an address nobody knows is no coordinator on its way to it.
  reach.isListLost = true
  expect(await charge('held', 'x1')).toEqual(itself)
  // With the role empty: by the type an earlier list gave.
  reach.isListLost = false
  const { id } = state.members.coordinator!
  delete state.members.coordinator!.id
  agents.push({ id: 'x2', description: '@ui: src/ui.ts', type: 'swarm:worker', status: 'running' })
  expect(await charge('listed', 'x2')).toEqual(itself)
  reach.isListLost = true
  expect(await charge('typed', 'x2')).toEqual(itself)
  expect(await charge('nobody', 'x3')).toBe('coordinator')
  // By a start of a member still under way.
  reach.isListLost = false
  state.members.coordinator!.id = id!
  state.members.ui = { role: 'worker', paths: 'src/ui.ts', last_read_seq: 0 }
  await clock.advance(2000)
  const starting = $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@ui: the pane', subagentType: 'swarm:worker', parentAgentId: 'c1',
    provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'sonnet', background: true, fork: false } as never)
  for (let i = 0; i < 20; i++) await clock.advance(1)
  delete state.members.coordinator!.id
  reach.isListLost = true
  expect(await charge('starting', 'x4')).toEqual(itself)
  held.open()
  await starting
})

/** One turn of an agent's, or of this conversation's, from its start to its end. */
const turnOf = async ($: Parameters<typeof toolCall>[0], turnId: string, agentId?: string): Promise<void> => {
  const who = agentId ? { agentId } : {}
  await $.turn.start({ text: '', turnId, ...who } as never)
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId, reason: 'answer', ...who } as never)
}
/** The coordinator's agent, its first turn over and at rest. */
const restRole = async ($: Parameters<typeof toolCall>[0], led: { agents: Record<string, unknown>[] }): Promise<void> => {
  await turnOf($, 'c1-first', 'c1')
  led.agents[0]!.status = 'completed'
}
const ASKED = { agent: 'parser', to: ['coordinator'], text: '@coordinator Which grammar?', ask: true, kind: 'note' }

test('a wake of the coordinator\'s goes to the agent that holds the role, claimed on the board, and never to this conversation', async ($, on) => {
  const led = await ledRun($, on)
  await led.clock.advance(2000)
  // It is in the turn it was started for: it reads the board there, and is sent nothing.
  await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
  led.list.push(ASKED)
  await led.clock.advance(20_000)
  expect(led.sends).toEqual([])
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1-first', reason: 'answer', agentId: 'c1' } as never)
  led.agents[0]!.status = 'completed'
  // This conversation's own turn holds nothing back.
  await $.turn.start({ text: '', turnId: 'user' } as never)
  await led.clock.advance(12_000)
  expect(led.sends.map(({ to, after }) => [to, after])).toEqual([['c1', 'claim coordinator c1 2']])
  expect(led.sends[0]!.text).toContain('read coordinator --attention --max-bytes=16000')
  expect(led.board().filter(command => command.startsWith('woke'))).toEqual([`woke coordinator 2 ${'c'.repeat(32)}`])
  // Said once, and a turn that starts on it is that wake's.
  await led.clock.advance(10_000)
  led.agents[0]!.status = 'running'
  await turnOf($, 'c1-next', 'c1')
  led.agents[0]!.status = 'completed'
  await led.clock.advance(20_000)
  expect(led.sends).toHaveLength(1)
  expect(led.seen.commands.find(command => command.startsWith('event coordinator-turn') && command.includes('c1-next'))).toContain('"wake":"unread"')
  expect(led.seen.prompts).toEqual([])
})

test('the coordinator agent is not woken while it starts a member, and is once its turn ended with that member at work', async ($, on) => {
  const led = await ledRun($, on)
  await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
  // Inside an Agent call the host says `waiting` of it, and that its task runs.
  Object.assign(led.agents[0]!, { status: 'waiting', taskStatus: 'running' })
  led.list.push(ASKED)
  await led.clock.advance(20_000)
  expect(led.sends).toEqual([])
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1-first', reason: 'answer', agentId: 'c1' } as never)
  led.agents[0]!.taskStatus = 'completed'
  await led.clock.advance(12_000)
  expect(led.sends.map(send => send.to)).toContain('c1')
})

test('a page a wake carries is marked read when the agent\'s turn starts, not when the message goes out', async ($, on) => {
  const led = await ledRun($, on)
  await restRole($, led)
  led.list.push(ASKED)
  led.page.text = '#2 @parser: Which grammar?\npeeked through=2 new=1 remaining=0\n'
  await led.clock.advance(12_000)
  const marks = () => led.board().filter(command => command.includes('--through='))
  expect([led.sends.length, led.sends[0]?.text.includes('#2 @parser: Which grammar?'), marks()]).toEqual([1, true, []])
  expect(led.board().find(command => command.includes('--peek'))).toContain('--max-bytes=16000')
  await $.turn.start({ text: '', turnId: 'c1-next', agentId: 'c1' } as never)
  await led.clock.advance(1)
  expect(marks()).toEqual(['read coordinator --max-bytes=16000 --through=2 --holder=c1'])
})

/** What the host does inside a send: it starts the turn TURN of the agent's before it answers. */
const startsTurn = ($: Parameters<typeof toolCall>[0], turnId: string) => async (): Promise<void> => {
  await $.turn.start({ text: '', turnId, agentId: 'c1' } as never)
}
const endsTurn = async ($: Parameters<typeof toolCall>[0], turnId: string): Promise<void> => {
  await $.turn.complete({ answer: 'Done.', durationMs: 1, isAborted: false, turnId, reason: 'answer', agentId: 'c1' } as never)
}
/** A run whose coordinator rests, with one post to it that its wake carries. */
const owedRole = async ($: Parameters<typeof toolCall>[0], on: On) => {
  const led = await ledRun($, on)
  await restRole($, led)
  led.list.push(ASKED)
  led.page.text = '#2 @parser: Which grammar?\npeeked through=2 new=1 remaining=0\n'
  return { ...led, marks: () => led.board().filter(command => command.includes('--through=')) }
}

test('a wake whose turn starts before the host answers the send is taken by that turn, and sent once', async ($, on) => {
  const led = await owedRole($, on)
  led.reach.during = startsTurn($, 'c1-next')
  await led.clock.advance(12_000)
  expect(led.marks()).toEqual(['read coordinator --max-bytes=16000 --through=2 --holder=c1'])
  await endsTurn($, 'c1-next')
  for (let i = 0; i < 20; i++) await led.clock.advance(2000)
  expect([led.sends.length, led.marks().length]).toEqual([1, 1])
  expect(led.seen.commands.find(command => command.startsWith('event coordinator-turn') && command.includes('c1-next'))).toContain('"wake":"unread"')
})

test('a turn that starts during a send the host then fails marks nothing read, and the wake is sent again', async ($, on) => {
  const led = await owedRole($, on)
  led.reach.isLost = true
  led.reach.during = startsTurn($, 'c1-other')
  await led.clock.advance(12_000)
  await endsTurn($, 'c1-other')
  expect([led.sends.length, led.marks()]).toEqual([1, []])
  led.reach.isLost = false
  led.reach.during = startsTurn($, 'c1-next')
  for (let i = 0; i < 10; i++) await led.clock.advance(2000)
  expect([led.sends.length, led.sends[1]?.text === led.sends[0]?.text, led.marks().length]).toEqual([2, true, 1])
})

for (const isLost of [true, false]) {
  test(`a wake on its way out when another agent takes the role is neither kept nor marked for that one, ${isLost ? 'undelivered' : 'delivered'}`, async ($, on) => {
    on('agent.spawn', () => ({ model: 'x', agentId: 'c2' }))
    const led = await owedRole($, on)
    const answer = gate()
    led.reach.isLost = isLost
    led.reach.during = async () => {
      await startsTurn($, 'c1-next')()
      await answer.wait()
    }
    await led.clock.advance(12_000)
    led.state.members.coordinator = { role: 'coordinator', last_read_seq: 1, former: ['c1'], revoked: 'unreachable' }
    await led.clock.advance(2000)
    await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@coordinator: x', subagentType: 'swarm:coordinator', parentModel: 'claude-opus-5-6' } as never)
    led.agents.push(agent('c2', '@coordinator: x', 'completed', 'coordinator'))
    await turnOf($, 'c2-first', 'c2')
    led.reach.during = undefined
    answer.open()
    await led.clock.advance(1)
    led.reach.isLost = false
    expect(led.marks()).toEqual([])
    for (let i = 0; i < 10; i++) await led.clock.advance(2000)
    expect(led.sends.map(send => send.to)).toEqual(['c1', 'c2'])
  })
}

for (const [how, isLost] of [['no message reaches', true], ['no message starts a turn of', false]] as const) {
  test(`a coordinator ${how} loses the role on the board before this conversation is woken in its place`, async ($, on) => {
    const led = await ledRun($, on)
    await restRole($, led)
    led.agents[0]!.status = 'waiting'  // its turn is over, and members it started still run
    led.reach.isLost = isLost
    led.list.push(ASKED)
    for (let i = 0; i < 120 && !led.state.members.coordinator!.revoked; i++) await led.clock.advance(2000)
    expect([led.sends.length, led.reach.promptsAtRevoke]).toEqual([3, 0])
    expect(led.board().filter(command => command.startsWith('revoke'))).toEqual(['revoke c1 unreachable'])
    for (let i = 0; i < 15; i++) {
      await led.clock.advance(2000)
      if (led.seen.prompts.length === 1) await turnOf($, 'lead-1')
    }
    expect(led.sends).toHaveLength(3)
    expect(led.seen.prompts).toHaveLength(2)
    expect(led.seen.prompts[0]).toContain('could not be reached')
    expect(led.seen.prompts[1]).toContain('read coordinator --attention')
    // It comes back a member like any other, and this conversation coordinates.
    expect((await asked($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'c1' })).deny).toContain('no longer hold the coordinator\'s role')
    expect((await asked($, { tool: 'mcp__swarm__board', action: 'member', name: 'ui', options: ['role=worker'] })).deny).toBeUndefined()
  })
}

const LANDED = { agent: 'coordinator', to: ['coordinator'], text: '@coordinator Candidate c-1 landed. Report it.', ask: false, approval: { what: 'close', candidate: 'c-1' } }
type Led = Awaited<ReturnType<typeof ledRun>>
for (const [how, reads] of [
  ['read', async (led: Led) => { led.state.members.coordinator!.last_read_seq = 99 }],
  ['had shown', async (_: Led, $: Parameters<typeof toolCall>[0]) => { for (const post of [1, 2, 3, 4]) await toolCall($, { tool: 'Bash', command: `python3 /p/board.py ${OWNED} show --post=${post}`, agentId: 'c1' }) }],
] as const) {
  test(`the leader is told of a landing whose post the coordinator at rest ${how} first`, async ($, on) => {
    const led = await ledRun($, on, { id: 'c1' }, { policy: { coordinator: 'agent', accept: 'coordinator', close: 'user', wake_on_ready: 'off', wake_on_note: 'off', wake_on_turn_end: 'off' } })
    await restRole($, led)
    await led.clock.advance(2000)
    led.list.push(LANDED)
    await reads(led, $)
    for (let i = 0; i < 4; i++) await led.clock.advance(4000)
    expect(led.seen.prompts.filter(text => text.includes('Candidate c-1 landed'))).toHaveLength(1)
  })
}
const LONG_CHECK = { candidate: 'c-1', token: 't', state: 'running', queued: 1, started: 2, finished: null, reason: null, class: null, tries: 1 }
const LATE = { agent: 'coordinator', to: ['lead'], text: '@lead Check 2 of 4 runs', ask: false, notice: 'checks-late', candidate: 'c-1' }
const LEAD_CASES: readonly { name: string; policy?: Record<string, string>; happens: (led: Led) => void; lead?: string; agent?: string }[] = [
  { name: 'a question put to the leader', happens: led => { led.list.push({ agent: 'coordinator', to: ['lead'], text: '@lead May I drop IE?', ask: true }) }, lead: 'May I drop IE?' },
  { name: 'checks that take long', happens: led => { led.report.check = LONG_CHECK; led.list.push(LATE) }, lead: 'Check 2 of 4 runs' },
  { name: 'checks that took long and have ended', happens: led => { led.report.check = { ...LONG_CHECK, state: 'green', finished: 3 }; led.list.push(LATE) } },
  { name: 'a post that tells the leader', happens: led => { led.list.push({ agent: 'coordinator', to: ['lead'], text: '@lead Halfway.', ask: false }) } },
  { name: 'a pause on the run\'s budget', happens: led => { Object.assign(led.state, { paused: 'token budget of 3000000 spent', paused_by: 'budget' }) }, lead: 'token budget' },
  { name: 'a pause of the coordinator\'s own', happens: led => { Object.assign(led.state, { paused: 'the report is saved', paused_by: 'pause' }) }, lead: 'is paused: the report is saved' },
  { name: 'a pause that offers answers', happens: led => { Object.assign(led.state, { paused: 'which API', paused_by: 'pause', decision: { options: ['v1', 'v2'], recommend: 'v2' } }) }, lead: 'choices of your question (the coordinator\'s words): ["v1","v2"]. Recommended: "v2".' },
  { name: 'a member held for a decision', happens: led => { Object.assign(led.state.members.parser!, { paused: 'which API', paused_by: 'pause', decision: { options: ['v1', 'v2'], recommend: 'v2' } }) }, lead: '@parser is held: which API. The rest of the run goes on.' },
  { name: 'a member its own token budget paused', happens: led => { Object.assign(led.state.members.parser!, { paused: 'token budget of 100 spent' }) } },
  { name: 'a pause of the engine\'s own', happens: led => { Object.assign(led.state, { paused: 'checks stuck', paused_by: 'check' }) }, agent: 'checks stuck' },
  { name: 'a pass that accept=user keeps for the user', policy: { accept: 'user' }, happens: led => { Object.assign(led.report, { ready_to_accept: 'c-1', accept: 'user' }); led.state.accepted_seq = 1 }, lead: '/swarm-approve accept' },
  { name: 'a pass with partial coverage that the user is to accept', policy: { accept: 'user' }, happens: led => { Object.assign(led.report, { ready_to_accept: 'c-1', accept: 'user', left_open: { uncovered: [], unread: ['tests'], unguarded: ['retry'] } }); led.state.accepted_seq = 1 }, lead: 'The verifier passed it without reading: tests\nThe verifier did not confirm that a test guards: retry' },
  { name: 'a pass the coordinator accepts', happens: led => { Object.assign(led.report, { ready_to_accept: 'c-1', accept: 'coordinator' }); led.state.accepted_seq = 1 } },
  { name: 'a landing that close=user leaves open', policy: { close: 'user' }, happens: led => { led.list.push(LANDED) }, lead: '/swarm-approve close' },
  { name: 'a landing that leaves part of the work uncovered', policy: { close: 'user' }, happens: led => { Object.assign(led.report, { left_open: { uncovered: [{ member: 'parser', seq: 1, items: ['the retry path'] }], unread: ['tests'] } }); led.list.push(LANDED) }, lead: "@parser's report #1 did not cover: the retry path\nThe verifier passed it without reading: tests" },
  { name: 'a shared landing that leaves part of the work uncovered, which no post says', policy: { close: 'user' }, happens: led => { led.state.accepted_seq = 1; Object.assign(led.report, { left_open: { uncovered: [{ member: 'parser', seq: 1, items: ['the retry path'] }], unread: [], landed: 'c-1' } }) }, lead: "@parser's report #1 did not cover: the retry path" },
  { name: 'a shared landing that covers everything', policy: { close: 'user' }, happens: led => { led.state.accepted_seq = 1; Object.assign(led.report, { left_open: { uncovered: [], unread: [], landed: 'c-1' } }) } },
  { name: 'a close that leaves part of the work uncovered', happens: led => { led.state.closed = true; Object.assign(led.report, { left_open: { uncovered: [], unread: ['tests'] } }) }, lead: 'The verifier passed it without reading: tests' },
  { name: 'a landing the coordinator closes', happens: led => { led.list.push(LANDED) }, agent: 'read coordinator' },
  { name: 'the run closed by its coordinator', happens: led => { led.state.closed = true }, lead: 'the coordinator closed the run' },
  { name: 'the run closed by the user', happens: led => { led.state.closed = true; led.report.closed_by = 'user' } },
  { name: 'a run with nothing left to do and nothing to land', policy: { close: 'user' }, happens: led => { led.state.accepted_seq = 1; for (const one of led.agents) one.status = 'completed'; Object.assign(led.report, { ended: 2 }) }, lead: 'The run is finished' },
  { name: 'a finished run whose last member still ends its turn', policy: { close: 'user' }, happens: led => { led.state.accepted_seq = 1; Object.assign(led.report, { ended: 2 }) } },
  { name: 'a finding', happens: led => { led.list.push({ agent: 'parser', to: ['coordinator'], text: '@coordinator FINDING', ask: false, kind: 'finding' }) }, agent: 'read coordinator' },
]
for (const { name, policy, happens, lead, agent } of LEAD_CASES) {
  test(`who hears of ${name}, by the board's fields: ${[lead && 'the leader', agent && 'the coordinator\'s agent'].filter(Boolean).join(' and ') || 'nobody'}`, async ($, on) => {
    const led = await ledRun($, on, { id: 'c1' }, { policy: { coordinator: 'agent', accept: 'coordinator', close: 'coordinator', wake_on_ready: 'off', wake_on_note: 'off', wake_on_turn_end: 'off', ...policy } })
    await restRole($, led)
    await led.clock.advance(2000)
    happens(led)
    // Long enough for a grace to pass, short of the wait after which an unanswered wake is sent again.
    for (let i = 0; i < 8; i++) await led.clock.advance(2000)
    const told = [led.seen.prompts, led.sends.map(send => send.text)].map((texts, at) => [texts.length, [lead, agent][at] === undefined || texts[0]?.includes([lead, agent][at]!)])
    expect(told).toEqual([[lead ? 1 : 0, true], [agent ? 1 : 0, true]])
  })
}

const USER_CLOSES = { policy: { coordinator: 'agent', accept: 'coordinator', close: 'user', wake_on_ready: 'off', wake_on_note: 'off', wake_on_turn_end: 'off' } }
const UNREAD_TESTS = { uncovered: [], unread: ['tests'], landed: 'c-1' }
const LANDINGS: readonly (readonly [name: string, land: (led: Led) => void])[] = [
  ['a landing the board posts', led => { led.list.push(LANDED) }],
  ['a shared landing no post says', led => { led.state.accepted_seq = 1; led.report.left_open = UNREAD_TESTS }],
]
for (const [name, land] of LANDINGS) {
  test(`${name} is told once the coordinator's turn that made it ends, read by the coordinator or not`, async ($, on) => {
    const led = await ledRun($, on, { id: 'c1' }, USER_CLOSES)
    await restRole($, led)
    await startsTurn($, 'c1-lands')()
    led.agents[0]!.status = 'running'
    await led.clock.advance(2000)
    land(led)
    for (let i = 0; i < 6; i++) await led.clock.advance(2000)
    // The report names the commit only now, then moves on to a later candidate.
    led.report.landed = { candidate: 'c-1', commit: '0ed1f1a', at: 1, final: false }
    led.state.accepted_seq = 2
    await led.clock.advance(4000)
    led.report.landed = null
    led.state.accepted_seq = 3
    // The turn reads its own landing post, which leaves the unread ones.
    led.state.members.coordinator!.last_read_seq = led.list.length
    for (let i = 0; i < 6; i++) await led.clock.advance(2000)
    expect(led.seen.prompts).toEqual([])
    await endsTurn($, 'c1-lands')
    // The next turn starts before a poll: the landing was not made in that one, so it waits no longer.
    await startsTurn($, 'c1-next')()
    for (let i = 0; i < 8; i++) await led.clock.advance(2000)
    expect(led.seen.prompts).toEqual([expect.stringContaining('Candidate c-1 landed as commit 0ed1f1a.')])
  })
}

/** A run whose coordinator lands c-1 in a turn that goes on, the landing seen by a poll. */
const landsMidTurn = async ($: Parameters<typeof toolCall>[0], on: On): Promise<Led> => {
  const led = await ledRun($, on, { id: 'c1' }, USER_CLOSES)
  await restRole($, led)
  await startsTurn($, 'c1-lands')()
  led.agents[0]!.status = 'running'
  await led.clock.advance(2000)
  led.report.landed = { candidate: 'c-1', commit: '0ed1f1a', at: 1, final: false }
  led.list.push(LANDED)
  await led.clock.advance(4000)
  return led
}

test('a landing waits two minutes for the coordinator\'s turn and no longer, and its notice says the turn still runs', async ($, on) => {
  const led = await landsMidTurn($, on)
  for (let i = 0; i < 55; i++) await led.clock.advance(2000)
  expect(led.seen.prompts).toEqual([])
  for (let i = 0; i < 6; i++) await led.clock.advance(2000)
  expect(led.seen.prompts).toEqual([expect.stringContaining('Candidate c-1 landed as commit 0ed1f1a.')])
  expect(led.seen.prompts[0]).toContain('The coordinator\'s turn is still running')
  expect(led.seen.prompts[0]).toContain('Send the coordinator nothing.')
  // The turn's end brings no second notice.
  await turnOf($, 'lead-1')
  await endsTurn($, 'c1-lands')
  led.agents[0]!.status = 'completed'
  for (let i = 0; i < 10; i++) await led.clock.advance(2000)
  expect(led.seen.prompts).toHaveLength(1)
})

for (const [how, closes] of [
  ['the next poll finds', async () => {}],
  // A charge to the closed run lets it go before a poll reads it.
  ['a turn\'s charge finds', async ($: Parameters<typeof toolCall>[0]) => { await turnOf($, 'user-1') }],
] as const) {
  test(`a landing still held when ${how} the run closed is told once all the same`, async ($, on) => {
    const led = await landsMidTurn($, on)
    expect(led.seen.prompts).toEqual([])
    led.state.closed = true
    led.report.closed_by = 'user'
    await closes($)
    for (let i = 0; i < 4; i++) await led.clock.advance(4000)
    expect(led.seen.prompts).toEqual([expect.stringContaining('Candidate c-1 landed as commit 0ed1f1a.')])
    expect(led.seen.prompts[0]).toContain('The run is closed since')
    expect(led.seen.prompts[0]).not.toContain('/swarm-approve close')
    await turnOf($, 'lead-1')
    for (let i = 0; i < 6; i++) await led.clock.advance(4000)
    expect(led.seen.prompts).toHaveLength(1)
  })
}

for (const [how, fate] of [['is dropped', { isDropped: true }], ['fails', { isDeaf: true }], ['is taken', {}]] as const) {
  test(`a landing notice that ${how} after the run was let go is ${how === 'is taken' ? 'not told again' : 'told again'}`, async ($, on) => {
    const led = await landsMidTurn($, on)
    const answered = gate()
    led.reach.submitHeld = answered.wait()
    await endsTurn($, 'c1-lands')
    led.agents[0]!.status = 'completed'
    await led.clock.advance(4000)
    expect(led.seen.prompts).toHaveLength(1)
    // The close is found, and the run let go, while the host still holds the notice.
    led.state.closed = true
    led.report.closed_by = 'user'
    await $.turn.start({ text: '', turnId: 'user-1' } as never)
    const usage = { model: 'claude-sonnet-5-6', input_tokens: 5000, output_tokens: 10, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 }
    await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'user-1', reason: 'answer', usage } as never)
    await led.clock.advance(4000)
    expect(led.seen.prompts).toHaveLength(1)
    Object.assign(led.seen, fate)
    answered.open()
    await led.clock.advance(1)
    Object.assign(led.seen, { isDropped: false, isDeaf: false })
    for (let i = 0; i < 25; i++) await led.clock.advance(4000)
    expect(led.seen.prompts.filter(text => text.includes('Candidate c-1 landed as commit 0ed1f1a.'))).toHaveLength(how === 'is taken' ? 1 : 2)
  })
}

test('a landing notice carries the commit, the open goals and what waits on the user, so the leader reads nothing', async ($, on) => {
  const led = await ledRun($, on, { id: 'c1' }, USER_CLOSES)
  await restRole($, led)
  await led.clock.advance(2000)
  const goal = { seq: 0, owners: [], parts: [], why: '' }
  Object.assign(led.report, {
    landed: { candidate: 'c-1', commit: '0ed1f1a', at: 1, final: true },
    goals: { registered: true, left: {}, items: [
      { ...goal, id: 'fix', label: 'All seven fixes', state: 'landed' }, { ...goal, id: 'push1', label: 'Pushed to the PR', state: 'todo' },
      { ...goal, id: 'ci', label: 'CI is green', state: 'open', why: 'the runner is down' }] },
  })
  led.list.push({ agent: 'coordinator', to: ['lead'], text: '@lead Raise the budget?', ask: true }, LANDED)
  for (let i = 0; i < 4; i++) await led.clock.advance(2000)
  expect(led.seen.prompts).toHaveLength(1)
  const [notice] = led.seen.prompts
  for (const fact of ['Candidate c-1 landed as commit 0ed1f1a.', 'read nothing first', '1 of 3 goals done.',
    '~~~\npush1 [todo]: Pushed to the PR\nci [open]: CI is green - the runner is down\n~~~', 'Waits on the user: @coordinator asks a question (#2)', '/swarm-approve close']) {
    expect(notice).toContain(fact)
  }
  expect(notice).not.toContain('All seven fixes')
})

test('a landing notice names a member held for the user, and says nothing waits only when none is', async ($, on) => {
  const led = await ledRun($, on, { id: 'c1' }, USER_CLOSES)
  await restRole($, led)
  await led.clock.advance(2000)
  Object.assign(led.state.members.parser!, { paused: 'Which dialect?', paused_by: 'pause' })
  Object.assign(led.report, { landed: { candidate: 'c-1', commit: '0ed1f1a', at: 1, final: true } })
  led.list.push(LANDED)
  for (let i = 0; i < 4; i++) await led.clock.advance(2000)
  const said = led.seen.prompts.join('\n')
  expect(said).toContain('Candidate c-1 landed')
  expect(said).toContain('Waits on the user: @parser is held for a decision.')
  expect(said).not.toContain('Nothing else waits')
  expect(said).not.toContain('waived')
})

test('a landing notice names the checks that were waived', async ($, on) => {
  const led = await ledRun($, on, { id: 'c1' }, USER_CLOSES)
  await restRole($, led)
  await led.clock.advance(2000)
  Object.assign(led.report, { landed: { candidate: 'c-1', commit: null, at: 1, final: true, waived: ['make lint', 'make docs'] } })
  led.list.push(LANDED)
  for (let i = 0; i < 4; i++) await led.clock.advance(2000)
  expect(led.seen.prompts.join('\n')).toContain('Tell the user which checks were waived, as they fail without this work too:\n~~~\nmake lint; make docs\n~~~')
})

test('a compaction takes the leader\'s guide out of its conversation, and the next prompt that enters brings it back once', async ($, on) => {
  const summary = [{ role: 'user', text: 'The summary.', toolUses: [] }]
  on('session.compact', () => ({ messages: summary }) as never)
  const led = await ledRun($, on, { id: 'c1' }, { policy: { coordinator: 'agent', close: 'user' } })
  const says = async (text: string): Promise<boolean> => {
    await $.prompt.submit({ text, origin: { kind: 'composer' }, wait: false })
    return led.seen.contexts.at(-1)!.some(block => block.includes(LEAD_GUIDE))
  }
  expect(await says('How far is it?')).toBe(false)
  await $.session.compact({ trigger: 'auto', agentId: 'a1', messages: summary } as never)
  expect(await says('And now?')).toBe(false)
  await $.session.compact({ trigger: 'auto', messages: summary } as never)
  led.seen.isDropped = true
  expect(await says('Not taken')).toBe(true)
  led.seen.isDropped = false
  expect([await says('First after it'), await says('Second')]).toEqual([true, false])
  // A Read of its own that failed brought nothing.
  await $.session.compact({ trigger: 'auto', messages: summary } as never)
  led.reach.isReadFailing = true
  await asked($, { tool: 'Read', file_path: '/plugin/skills/swarm/references/leading.md' })
  led.reach.isReadFailing = false
  expect(await says('After a read that failed')).toBe(true)
  // Read again by hand, it is not sent a second time.
  await $.session.compact({ trigger: 'auto', messages: summary } as never)
  await asked($, { tool: 'Read', file_path: '/plugin/skills/swarm/references/leading.md' })
  expect(await says('After its own read')).toBe(false)
})

/** A led run in which the board takes @parser's posts as #2, or refuses them while `reach.refusal` says why. */
const reportingRun = async ($: Engine, on: On) => {
  const kept: Record<string, string> = {}
  on('fs.write', (_, e) => { kept[e.path] = e.text; return { value: undefined } })
  on('turn.step', async function* (_, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'tool_use', serverToolUses: [] } as never
  })
  const led = await ledRun($, on)
  led.reach.printed = 'posted #2 -> @coordinator\n'
  const post = () => asked($, { tool: 'mcp__swarm__board', action: 'post', text: 'READY: done', ask: false, agentId: 'a1' })
  const handBack = () => asked($, { tool: 'SubagentHandback', message: 'posted #2', agentId: 'a1' })
  const step = async (index: number): Promise<void> => {
    for await (const _ of $.turn.step({ turnId: 'a1-first', index, model: 'claude-sonnet-5-6', messageCount: 1, agentId: 'a1' })) { /* no chunks */ }
  }
  await $.turn.start({ text: '', turnId: 'a1-first', agentId: 'a1' } as never)
  return { ...led, kept, post, handBack, step }
}

test('a worker that has just started is not woken for the brief its first call reads, and is for a later post a minute unread or once it ended', async ($, on) => {
  on('agent.spawn', () => ({ model: 'claude-sonnet-5-6', agentId: 'a3' }))
  const led = await ledRun($, on)
  led.state.members.late = { role: 'worker', isolated: '0', paths: 'src/late.ts', last_read_seq: 0 }
  led.list.push({ agent: 'coordinator', to: ['late'], text: '@late BRIEF', ask: false })
  led.agents.push({ id: 'a3', description: '@late: late', type: 'swarm:worker', status: 'running' })
  const woken = () => led.sends.filter(send => send.to === 'a3').map(send => /#\d+/.exec(send.text)?.[0])
  const spawned = await $.agent.spawn({ prompt: `Your board: ${OWNED}. You are @late.`, description: '@late: late', subagentType: 'swarm:worker', parentAgentId: 'c1' } as never)
  expect(spawned.deny).toBeUndefined()
  await led.clock.advance(6000)
  expect([led.state.members.late.id, woken()]).toEqual(['a3', []])
  led.list.push({ agent: 'lexer', to: ['late'], text: '@late the format changed', ask: false })
  await led.clock.advance(6000)
  // It is running: a wake now would stop the calls of the step it is in.
  expect(woken()).toEqual([])
  await led.clock.advance(60_000)
  expect(woken()[0]).toBe('#3')
  // Ended with its brief unread: nothing it does will read it now.
  led.list.pop()
  led.sends.length = 0
  led.agents.at(-1)!.status = 'completed'
  await led.clock.advance(6000)
  expect(woken()[0]).toBe('#2')
})

test('a hand-back sent with a report the board refused is refused once, and one that follows a report it took is not', async ($, on) => {
  const led = await reportingRun($, on)
  await led.step(0)
  expect([(await led.post()).deny, (await led.handBack()).deny]).toEqual([undefined, undefined])
  led.reach.refusal = 'refused: the report names no commit'
  await led.step(1)
  expect((await led.post()).deny).toContain('names no commit')
  expect((await led.handBack()).deny).toContain('the board refused the report')
  expect((await led.handBack()).deny).toBeUndefined()
  // Its next step has read the refusal: a hand-back there is the member's own word on it.
  await led.post()
  await led.step(2)
  expect((await led.handBack()).deny).toBeUndefined()
})

test('a member\'s hand-back is kept from a coordinator agent that is mid-turn, only when its report is on the board and others work', async ($, on) => {
  on('agent.report', (_, e) => ({ text: e.text, ...(e.text === 'flagged' && { warning: 'the review flagged it' }) }))
  const led = await reportingRun($, on)
  await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
  const report = async (text: string, more: Record<string, unknown> = {}): Promise<boolean> =>
    (await $.agent.report({ agentId: 'a1', parentAgentId: 'c1', subagentType: 'swarm:worker', provider: { kind: 'engine' }, status: 'completed', text, ...more } as never)).consumed !== undefined
  // Nothing of its own on the board yet: its words are all there is.
  expect(await report('all done')).toBe(false)
  led.list.push({ agent: 'parser', to: ['coordinator'], text: 'READY: done', ask: false })
  await led.post()
  await led.clock.advance(2000)
  expect([await report('Shall I go on?'), await report('flagged'), await report('it broke', { status: 'failed' }), await report('to the leader', { parentAgentId: undefined })]).toEqual([false, false, false, false])
  expect(await report('posted #2')).toBe(true)
  expect(led.kept[`${OWNED}/handbacks/parser-2.md`]).toBe('posted #2')
  const told = await asked($, { tool: 'Bash', command: 'git status', agentId: 'c1' }) as { context?: readonly string[] }
  expect(told.context?.join('\n')).toContain('handbacks/parser-2.md')
  // The last member at work, or a coordinator at rest: the hand-back is what wakes it.
  led.agents[0]!.status = 'completed'
  expect(await report('posted #2')).toBe(false)
  led.agents[0]!.status = 'running'
  led.agents[2]!.status = 'completed'
  await led.clock.advance(2000)
  expect(await report('posted #2')).toBe(false)
})

/** What each caller that asks the host for its agents does when the list never answers: what it does when the list cannot be read. */
const LIST_CALLERS: readonly (readonly [caller: string, act: ($: Parameters<typeof toolCall>[0]) => Promise<unknown>, expected: unknown])[] = [
  ['the resume of a member', $ => $.agent.spawn({ tool_use_id: 't', prompt: 'Go on.', description: '@parser: go on', subagentType: 'swarm:worker', parentAgentId: 'c1',
    provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId: 'a1' } } as never),
  { deny: expect.stringContaining('the member was not started') }],
  ['a call of an agent the roster does not name', $ => toolCall($, { tool: 'Read', agentId: 'x9', file_path: '/project/src/a.ts' }), { result: {} }],
  ['a member\'s board call', $ => asked($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'a1' }), { deny: expect.stringContaining('The board tool failed (the agent list gave no answer in 5000 ms)') }],
  ['the hand-back of a member to a busy coordinator', $ => $.agent.report({ agentId: 'a1', parentAgentId: 'c1', subagentType: 'swarm:worker', provider: { kind: 'engine' }, status: 'completed', text: 'posted #2' } as never), { text: 'posted #2' }],
  ['the end of a member\'s turn', async $ => { await turnOf($, 'a1-last', 'a1'); return { isOver: true } }, { isOver: true }],
]
for (const [caller, act, expected] of LIST_CALLERS) {
  test(`${caller} waits five seconds and no longer for an agent list that never answers`, async ($, on) => {
    on('agent.report', (_, e) => ({ text: e.text }))
    const led = await reportingRun($, on)
    await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
    led.list.push({ agent: 'parser', to: ['coordinator'], text: 'READY: done', ask: false })
    await led.post()
    await led.clock.advance(2000)
    led.reach.listHeld = gate().wait()
    let answer: unknown = 'waits'
    const acting = act($).then(value => { answer = value })
    for (let i = 0; i < 4; i++) await led.clock.advance(1000)
    expect(answer).toBe('waits')
    // One caller may ask twice, each time under the limit.
    for (let i = 0; i < 8 && answer === 'waits'; i++) await led.clock.advance(1000)
    expect(answer).toMatchObject(expected as never)
    await acting
  })
}

// Seen 2026-12-25: a verifier woken by a note it could only read handed back "nothing to do now" to a busy coordinator,
// which answered it with a turn of its own (22k).
test('a hand-back after a turn that only read the board is kept from a coordinator agent that is mid-turn', async ($, on) => {
  on('agent.report', (_, e) => ({ text: e.text }))
  const led = await reportingRun($, on)
  await $.turn.start({ text: '', turnId: 'c1-first', agentId: 'c1' } as never)
  led.list.push({ agent: 'parser', to: ['coordinator'], text: 'READY: done', ask: false })
  await led.post()
  await led.clock.advance(2000)
  const consumed = async (): Promise<boolean> => (await $.agent.report({ agentId: 'a1', parentAgentId: 'c1', subagentType: 'swarm:worker',
    provider: { kind: 'engine' }, status: 'completed', text: 'nothing to do now' } as never)).consumed !== undefined
  // Woken again by a note (#3), it reads the board and ends.
  led.list.push({ agent: 'coordinator', to: ['parser'], text: '@parser nothing to do now', ask: false })
  led.state.members.parser!.last_nudged_seq = 3
  await $.turn.start({ text: '', turnId: 'a1-second', agentId: 'a1' } as never)
  await asked($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'a1' })
  expect(await consumed()).toBe(true)
  expect(led.kept[`${OWNED}/handbacks/parser-2.md`]).toBe('nothing to do now')
  const told = await asked($, { tool: 'Bash', command: 'git status', agentId: 'c1' }) as { context?: readonly string[] }
  expect(told.context?.join('\n')).toContain('ran no tool but board reads')
  // A question put to it since its last post: its words may be the answer.
  led.list.push({ agent: 'coordinator', to: ['parser'], text: '@parser is it done?', ask: true })
  expect(await consumed()).toBe(false)
})

test('the instructions of the session\'s servers reach the conversation and the members that can call them, and no other', async ($, on) => {
  on('prompt.attachment', (_, e) => ({ text: e.text }))
  const led = await ledRun($, on)
  led.agents.push({ id: 'v1', description: '@ver', type: 'swarm:verifier', status: 'running' }, { id: 'x1', description: 'other', type: 'general-purpose', status: 'running' })
  const reads = async (agentId?: string) =>
    (await $.prompt.attachment({ type: 'mcp_instructions_delta', text: 'SERVERS', origin: { kind: 'engine' }, ...(agentId && { agentId }) } as never)).text
  expect([await reads(), await reads('c1'), await reads('a1'), await reads('v1'), await reads('x1')]).toEqual(['SERVERS', null, null, 'SERVERS', 'SERVERS'])
})

test('the leader hears of a finished run once, when the coordinator\'s own turn is over', async ($, on) => {
  const led = await ledRun($, on, { id: 'c1' }, { policy: { coordinator: 'agent', close: 'user' } })
  await restRole($, led)
  await led.clock.advance(2000)
  for (const one of led.agents) one.status = one.id === 'c1' ? 'running' : 'completed'
  await $.turn.start({ text: '', turnId: 'c1-last', agentId: 'c1' } as never)
  led.state.accepted_seq = 1
  Object.assign(led.report, { ended: 2 })
  for (let i = 0; i < 4; i++) await led.clock.advance(2000)
  expect(led.seen.prompts).toEqual([])
  led.agents[0]!.status = 'completed'
  await endsTurn($, 'c1-last')
  for (let i = 0; i < 8; i++) await led.clock.advance(2000)
  expect(led.seen.prompts.map(text => text.includes('The run is finished') && text.includes('/handbacks/'))).toEqual([true])
})

for (const [who, agentId, told] of [['the leader', undefined, 0], ['the coordinator\'s agent', 'c1', 1]] as const) {
  test(`a pause made by ${who} is ${told ? 'told to the leader' : 'no news to it'}`, async ($, on) => {
    const led = await ledRun($, on, { id: 'c1' }, { policy: { coordinator: 'agent', close: 'user' } })
    await restRole($, led)
    await led.clock.advance(2000)
    Object.assign(led.state, { paused: 'a break', paused_by: 'pause' })
    await asked($, { tool: 'mcp__swarm__board', action: 'pause', text: 'a break', ...(agentId && { agentId }) })
    for (let i = 0; i < 8; i++) await led.clock.advance(2000)
    expect(led.seen.prompts.filter(text => text.includes('is paused: a break'))).toHaveLength(told)
  })
}

test('what the leader answered by number is asked of it no more, and what it was told is told once', async ($, on) => {
  const led = await ledRun($, on)
  await restRole($, led)
  led.list.push({ agent: 'coordinator', to: ['lead'], text: '@lead Which one?', ask: true })
  led.list.push({ agent: 'lead', to: ['coordinator'], text: '@coordinator The first.', ask: false, re: [2] })
  led.list.push({ agent: 'parser', to: ['lead'], text: '@lead And this?', ask: true })
  for (let i = 0; i < 8; i++) await led.clock.advance(2000)
  await turnOf($, 'lead-1')
  for (let i = 0; i < 8; i++) await led.clock.advance(2000)
  expect(led.seen.prompts).toHaveLength(1)
  expect([led.seen.prompts[0]!.includes('And this?'), led.seen.prompts[0]!.includes('Which one?')]).toEqual([true, false])
})

test('no agent\'s ended turn starts one of the leader\'s while an agent coordinates', async ($, on) => {
  const led = await ledRun($, on)
  await restRole($, led)
  const ends = (id: string, status: string) => $.prompt.submit({ text: `<task-notification><task-id>${id}</task-id><status>${status}</status></task-notification>`, origin: { kind: 'task-notification' }, wait: false })
  const said = await $.prompt.submit({ text: '<agent-message from="c1">\n[Subagent hand-back] Two members work; the lexer is next.</agent-message>', origin: { kind: 'peer' }, wait: false })
  expect([said.drop, (await ends('c1', 'completed')).drop].map(Boolean)).toEqual([true, true])
  expect(led.seen.commands.find(command => command.startsWith('event turn-end') && command.includes('the lexer is next'))).toContain('"member":"coordinator"')
  // A member that failed is the coordinator's to hear of, at its next wake.
  expect((await ends('a1', 'failed')).drop).toBeTruthy()
  await led.clock.advance(4000)
  expect(led.sends.map(send => send.text.includes('<status>failed</status>'))).toEqual([true])
  // Nor does the end of the turn it closed the run in: the close is told by itself.
  led.state.closed = true
  for (let i = 0; i < 3; i++) await led.clock.advance(2000)
  expect((await ends('c1', 'completed')).drop).toBeTruthy()
  // An agent of this conversation's own, in no run, is heard as ever.
  expect((await ends('mine', 'completed')).drop).toBeUndefined()
})

test('the coordinator\'s agent reads pages of 16 KB, and a long Bash output keeps its head and its tail', async ($, on) => {
  const long = `START${'x'.repeat(40_000)}Error: the last line`
  const led = await ledRun($, on, { id: 'c1' }, {}, () => ({ stdout: long, stderr: '' }))
  await asked($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'c1' })
  expect(led.board()).toEqual(['read coordinator --max-bytes=16000 --attention'])
  const output = async (agentId?: string) => ((await asked($, { tool: 'Bash', command: 'make', ...(agentId ? { agentId } : {}) })).result as { stdout: string }).stdout
  const clipped = await output('c1')
  expect([clipped.length, clipped.startsWith('START'), clipped.endsWith('Error: the last line'), clipped.includes('left out here')]).toEqual([16_000, true, true, true])
  expect(await output() === long).toBe(true)
})

test('a member whose brief holds its part of a document reads that part, never the whole', async ($, on) => {
  const roster = { title: 'Team', closed: false, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1, sliced: ['/project/AUDIT.md'] },
    bob: { role: 'worker', id: 'bob-1', paths: 'src/bob', isolated: '0', last_read_seq: 1 },
  } }
  served(on, { stat: path => ({ realPath: path === '/link.md' ? '/project/AUDIT.md' : path, kind: 'file', size: 10 }), board: () => '', roster: () => JSON.stringify(roster) })
  idleHost(on, agent('alice-1', 'alice'), agent('bob-1', 'bob'))
  const clock = mock.clock(on)
  await settle(clock, $)
  const read = async (agentId: string, input: object) => (await toolCall($, { tool: 'Read', agentId, ...input } as never)).deny ?? ''
  expect(await read('alice-1', { file_path: '/project/AUDIT.md' })).toContain('your brief names the file')
  expect(await read('alice-1', { file_path: '/link.md' })).toContain('your brief names the file')
  expect(await read('alice-1', { file_path: '/project/AUDIT.md', offset: 40, limit: 20 })).toBe('')
  expect(await read('alice-1', { file_path: '/project/OTHER.md' })).toBe('')
  expect(await read('bob-1', { file_path: '/project/AUDIT.md' })).toBe('')
})

test('a member\'s long output is kept in the run folder and reaches it as one page, and no Read brings it back whole', async ($, on) => {
  const roster = { title: 'Team', closed: false, members: {
    coordinator: { role: 'coordinator', last_read_seq: 1 },
    alice: { role: 'worker', id: 'alice-1', paths: 'src/alice', isolated: '0', last_read_seq: 1 },
  } }
  served(on, { board: () => '', roster: () => JSON.stringify(roster) })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice')] as never }))
  const kept: Record<string, string> = {}
  let isFull = false
  on('fs.write', (_, e) => {
    if (isFull) return { deny: 'disk full' }
    kept[e.path] = e.text
    return { value: undefined }
  })
  const listing = Array.from({ length: 1000 }, (_, at) => `line ${at + 1} of a source file`).join('\n')
  const saved = { stdout: listing, stderr: '', persistedOutputPath: '/tmp/host.txt' }
  on('tool.call', (_, e) => ({ result: (e as { command?: string }).command === 'host saved' ? saved : { stdout: listing, stderr: 'warned' } }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const printed = async (command: string, id: string) =>
    ((await toolCall($, { tool: 'Bash', command, agentId: 'alice-1', tool_use_id: id })).result as { stdout: string }).stdout
  const path = `${OWNED}/outputs/alice-toolu_1.txt`
  const page = await printed('cat src/big.ts', 'toolu_1')
  expect(page.length).toBeLessThan(12_400)
  expect(page).toContain(`${path} holds the whole output`)
  expect(page.endsWith('warned')).toBe(true)
  expect(kept[path]).toBe(`${listing}\nwarned`)
  // The host shows the model a short preview of an output it saved itself, and the board sizes its own pages.
  expect(await printed('host saved', 'toolu_2')).toBe(listing)
  expect(await printed(`python3 /p/board.py "${OWNED}" read alice`, 'toolu_3')).toBe(listing)
  isFull = true
  expect(await printed('cat src/big.ts', 'toolu_4')).toBe(listing)
  const read = async (range: object) => (await toolCall($, { tool: 'Read', file_path: path, agentId: 'alice-1', ...range })).deny ?? ''
  expect(await read({})).toContain('offset and limit')
  expect(await read({ offset: 1, limit: 2000 })).toContain('offset and limit')
  expect(await read({ offset: 200, limit: 100 })).toBe('')
})

test('a milestone boundary is the agent\'s wake: this conversation is not compacted for it', async ($, on) => {
  const boundary = { accepted: 'M1', next: 'M2', record: 'handovers/M1.json', landed: 'abc' }
  const led = await ledRun($, on, { id: 'c1' }, { policy: { coordinator: 'agent', milestone_compact: 'on' }, milestone_boundary: boundary, paused: 'milestone M1 accepted', paused_by: 'milestone-boundary' })
  await restRole($, led)
  await led.clock.advance(6000)
  expect(led.sends.map(send => send.text.includes('Run milestone --next to start M2.'))).toEqual([true])
  expect(led.seen.prompts).toEqual([])
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'milestone', name: '--next', agentId: 'c1' })).deny).toBeUndefined()
  // Typed as a command it is the agent's to start too: refused as "compacting", the run stayed at its boundary for good.
  expect((await asked($, { tool: 'Bash', command: `python3 /p/board.py "${OWNED}" milestone --next`, agentId: 'c1' })).deny).toBeUndefined()
  // Nothing is said to compact a conversation that never is: the pane, and the step a refused start names.
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Milestone M1 landed\. Milestone M2 has not started yet\./ })).toBeDefined()
  await ui.unmount()
  const start = await $.agent.spawn({ prompt: `Your board: ${OWNED}. You are @late.`, description: '@late: late', subagentType: 'swarm:worker', parentAgentId: 'c1' } as never)
  expect(start.deny).toContain("Start milestone M2 with the board's milestone --next.")
})

/**
 * What each successor the hooks ask the host for is started with. The test kit gives a plugin's own `$.agent.spawn` no
 * agent id, whatever a test answers, so here each start ends as one that failed: with an id, the role is taken by the
 * code the leader's own start runs (`startRole`), which the test of that start covers.
 */
const successors = (on: On): Record<string, unknown>[] => {
  const started: Record<string, unknown>[] = []
  on('agent.spawn', (_, e) => {
    started.push({ ...e })
    return { model: e.model ?? '' }
  })
  return started
}
const HEAVY = { id: 'c1', held: RESTART_AT }
const UNSTARTED = 'revoke c1 start-failed The host answered with no agent and no reason.'
const rolesOf = (led: Led): string[] => led.board().filter(command => /^(?:handing|handover|revoke|started)/.test(command))

test('a coordinator at its restart size files its record in one turn, and a successor is started on it', async ($, on) => {
  const started = successors(on)
  const led = await ledRun($, on, HEAVY)
  led.list[0]!.text = '@coordinator BRIEF\nKeep the API stable.'
  led.list.push({ agent: 'lead', to: ['coordinator'], text: '@coordinator The lexer first.', ask: false })
  await restRole($, led)
  led.reach.during = startsTurn($, 'c1-last')
  await led.clock.advance(4000)
  expect([rolesOf(led), led.sends.length, led.sends[0]?.text.includes('Hand over now')]).toEqual([['handing c1'], 1, true])
  led.agents[0]!.status = 'running'
  await led.clock.advance(20_000)  // not before that turn is over
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'handover', name: 'coordinator', dead_ends: ['Pinned the grammar: two dialects'], agentId: 'c1' })).deny).toBeUndefined()
  expect(started).toEqual([])
  await $.turn.complete({ answer: 'The lexer is next.', durationMs: 1, isAborted: false, turnId: 'c1-last', reason: 'answer', agentId: 'c1' } as never)
  led.agents[0]!.status = 'completed'
  await led.clock.advance(4000)
  expect(rolesOf(led)).toEqual(['handing c1', 'handover coordinator', 'revoke c1 rollover', 'revoke c1 rollover', UNSTARTED])
  expect(led.seen.commands.find(command => command.startsWith('event turn-end'))).toContain('"kept":"The lexer is next."')
  expect(led.seen.commands.find(command => command.startsWith('event coordinator-turn') && command.includes('c1-last'))).toContain('"wake":"handover"')
  expect(started).toHaveLength(1)
  expect(started[0]!.subagent_type).toBe('swarm:coordinator')
  expect(started[0]!.description).toMatch(/^@coordinator: runs the board \[start \w+-\d+\]$/)
  expect(started[0]!.model).toBe('sonnet')  // the family: the host refuses a full id on a plugin's own spawn
  for (const words of [`Run folder: ${OWNED}`, 'Project: /project', 'limits now: budget=3000000', `board.py' '${OWNED}'`, `verify.py' '${OWNED}' '/project'`, 'You succeed an earlier coordinator', `${OWNED}/handovers/coordinator-1.json`, 'Keep the API stable.', '#2']) {
    expect([words, String(started[0]!.prompt).includes(words)]).toEqual([words, true])
  }
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'read', agentId: 'c1' })).deny).toContain('no longer hold')
})

const HANDOFFS: readonly { name: string; lost?: boolean; turn?: 'ends' | 'hangs' }[] = [
  { name: 'ends its turn with no record', turn: 'ends' }, { name: 'never ends its turn', turn: 'hangs' }, { name: 'never starts its turn' }, { name: 'gets no message', lost: true },
]
for (const { name, lost, turn } of HANDOFFS) {
  test(`a coordinator asked for its record that ${name} is succeeded all the same`, async ($, on) => {
    const started = successors(on)
    const led = await ledRun($, on, HEAVY)
    await restRole($, led)
    led.reach.isLost = Boolean(lost)
    await led.clock.advance(4000)
    if (turn) {
      led.agents[0]!.status = 'running'
      await $.turn.start({ text: '', turnId: 'c1-last', agentId: 'c1' } as never)
    }
    if (turn === 'ends') {
      await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 'c1-last', reason: 'answer', agentId: 'c1' } as never)
      led.agents[0]!.status = 'completed'
    }
    for (let i = 0; i < 170 && !started.length; i++) await led.clock.advance(2000)
    await led.clock.advance(1)
    expect([led.sends.length, started.length, rolesOf(led)]).toEqual([1, 1, ['handing c1', 'revoke c1 rollover', 'revoke c1 rollover', UNSTARTED]])
    expect(String(started[0]?.prompt)).toContain('It left no handoff record.')
    expect(led.stopped).toEqual(turn === 'hangs' ? ['c1'] : [])
  })
}

// Found by reading, 2026-12-27: the end of a CI watch resumed a coordinator that had handed over, was refused, and nobody heard.
const watched = async ($: Parameters<typeof toolCall>[0], on: Parameters<typeof ledRun>[1], entry: Record<string, unknown>): Promise<{ led: Led; ends: (fields?: string) => Promise<string | undefined>; disk: Map<string, string>; host: { write?: () => Promise<void> } }> => {
  // The run folders' own files, which outlive what the hooks remember.
  const disk = new Map<string, string>()
  const host: { write?: () => Promise<void> } = {}
  on('fs.write', async (_, e) => {
    await host.write?.()
    if (e.ifVersion === 0 && disk.has(e.path)) return { value: { isSet: false, version: 1 } }
    disk.set(e.path, e.text)
    return { value: { isSet: true, version: 1 } }
  })
  on('fs.list', (_, e) => ({ value: [...disk.keys()].filter(path => path.startsWith(`${e.path}/`)).map(path => ({ name: path.slice(path.lastIndexOf('/') + 1), kind: 'file' })) as never }))
  const printed = { value: { stdout: '', backgroundTaskId: 'w1' } as Record<string, unknown> }
  const led = await ledRun($, on, entry, {}, () => printed.value)
  led.reach.fileOf = path => disk.get(path)
  await asked($, { tool: 'Bash', command: 'gh pr checks 685 --watch', run_in_background: true, agentId: 'c1' })
  printed.value = { stdout: '' }
  await restRole($, led)
  const ends = async (fields = '<output-file>/tmp/w1.output</output-file>\n<status>completed</status>'): Promise<string | undefined> => (await $.agent.spawn({
    tool_use_id: '', prompt: `<task-notification>\n<task-id>w1</task-id>\n${fields}\n</task-notification>`,
    description: '@coordinator: runs the board', subagentType: 'swarm:coordinator', provider: { plugin: 'swarm', tier: 'core' as const }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId: 'c1' },
  } as never)).deny
  return { led, ends, disk, host }
}
const LEFT = 'A background command of the coordinator before you (task w1, `gh pr checks 685 --watch`) ended, and nobody has read its result: completed, as the host gave it. Its output: /tmp/w1.output'

test('the end of a replaced coordinator\'s own command reaches the agent that has the role now, once', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const { led, ends } = await watched($, on, { id: 'c1' })
  Object.assign(led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
  led.agents.push({ ...led.agents[0], id: 'c2' })
  await led.clock.advance(4000)
  expect(await ends()).toContain('does not hold the coordinator')
  await led.clock.advance(20_000)
  expect(led.sends.filter(send => send.text.includes(LEFT)).map(send => send.to)).toEqual(['c2'])
  expect(led.seen.prompts.join('\n')).not.toContain('task w1')
})

const OUTPUT = '<output-file>/tmp/w1.output</output-file>'
for (const [name, fields, said] of [
  ['that failed', `${OUTPUT}\n<status>failed</status>\n<summary>Background command "Watch the checks" failed with exit code 8</summary>`, ': failed, exit code 8, as the host gave it. Its output: /tmp/w1.output'],
  ['that succeeded', `${OUTPUT}\n<status>completed</status>\n<summary>Background command "Watch for exit code 3" completed (exit code 0)</summary>`, ': completed, exit code 0, as the host gave it. Its output: /tmp/w1.output'],
  ['that was stopped, with no output', '<status>stopped</status>\n<summary>Background command "Watch for exit code 3" was stopped by main session</summary>', ': stopped, as the host gave it. The host named no file for its output.'],
  ['of no known outcome', OUTPUT, '. Its output: /tmp/w1.output'],
  ['of no known outcome and no output', '<summary>Background command "Watch the checks"</summary>', '. The host named no file for its output: run it again if the result matters.'],
] as const) {
  test(`the successor is told how a command of the coordinator before it ended: one ${name}`, async ($, on) => {
    on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
    const { led, ends } = await watched($, on, { id: 'c1' })
    Object.assign(led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
    led.agents.push({ ...led.agents[0], id: 'c2' })
    await led.clock.advance(4000)
    expect(await ends(fields)).toContain('does not hold the coordinator')
    await led.clock.advance(20_000)
    const told = led.sends.filter(send => send.to === 'c2').flatMap(send => send.text.split('\n')).filter(line => line.includes('task w1'))
    expect(told).toEqual([`A background command of the coordinator before you (task w1, \`gh pr checks 685 --watch\`) ended, and nobody has read its result${said}`])
  })
}

for (const during of ['the host is asked', 'its end is written down'] as const) {
  test(`the end of a coordinator's command, refused as this conversation takes another run while ${during}, is told to nobody there`, async ($, on) => {
    const NEXT = '/project/.swarm/next-20261228-100000'
    const answered = gate()
    on('agent.spawn', async (_, e) => {
      if (e.resume?.agentId !== 'c1') return { model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }
      if (during === 'the host is asked') await answered.wait()
      return { deny: 'the agent is gone' }
    })
    const { led, ends, disk, host } = await watched($, on, { id: 'c1' })
    if (during === 'its end is written down') host.write = () => answered.wait()
    // An agent's address can come back in a later run: the roster alone does not tell the two apart.
    const next = { ...led.state, title: 'Next', members: { coordinator: { role: 'coordinator', id: 'n1', former: ['c1'], last_read_seq: 1 } } }
    led.reach.fileOf = path => path === `${NEXT}/members.json` ? JSON.stringify(next) : disk.get(path)
    led.agents.push({ ...led.agents[0], id: 'n1' })
    // Still c1's to hear as the host is asked, and refused only after the switch.
    const refused = ends()
    led.state.closed = true
    await led.clock.advance(4000)
    await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${NEXT}" read coordinator` })
    await led.clock.advance(4000)
    expect(led.seen.restore).toBe(NEXT)
    // The board answers for the next run from here on, whose coordinator is at rest and can be woken.
    led.state.members.coordinator = next.members.coordinator
    await turnOf($, 'n1-first', 'n1')
    answered.open()
    expect(await refused).toBe('the agent is gone')
    await led.clock.advance(20_000)
    expect([...led.sends, ...led.seen.prompts.map(text => ({ to: 'here', text })), { to: 'here', text: await saidHere($) }].filter(one => one.text.includes('task w1'))).toEqual([])
    // Its own run keeps it.
    expect([...disk.keys()]).toEqual([`${OWNED}/commands/w1.json`])
  })
}

test('the end of a replaced coordinator\'s command is passed on once, though the hooks were loaded anew since it was started', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const { led, ends } = await watched($, on, { id: 'c1' })
  Object.assign(led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
  led.agents.push({ ...led.agents[0], id: 'c2' })
  // As a reload or a respawn of the plugin's worker does: what was known of the command is gone, the run's roster is not.
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await led.clock.advance(4000)
  expect(await ends()).toContain('does not hold the coordinator')
  expect(await ends()).toContain('does not hold the coordinator')
  await led.clock.advance(20_000)
  const told = led.sends.filter(send => send.text.includes('task w1'))
  expect(told.map(send => send.to)).toEqual(['c2'])
  expect(told[0]?.text.split('task w1')).toHaveLength(2)
  expect(told[0]?.text).toContain('A background command of the coordinator before you (task w1) ended, and nobody has read its result: completed, as the host gave it. Its output: /tmp/w1.output')
})

/** The role handed over and nobody in it: c1's command ends now. */
const endsBetween = async ($: Parameters<typeof toolCall>[0], { led, ends }: Awaited<ReturnType<typeof watched>>, more: Record<string, unknown> = {}): Promise<void> => {
  delete led.state.members.coordinator!.id
  Object.assign(led.state.members.coordinator!, { former: ['c1'], revoked: 'rollover' })
  Object.assign(led.state, more)
  await led.clock.advance(4000)
  expect(await ends()).toContain('does not hold the coordinator')
  expect(await saidHere($)).not.toContain('task w1')
}
const saidHere = async ($: Parameters<typeof toolCall>[0]): Promise<string> => ((await toolCall($, { tool: 'Bash', command: 'true' })).context ?? []).join('\n')

const reload = async ($: Parameters<typeof toolCall>[0]): Promise<void> => {
  await $.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
}
/** c1's command ended after c2 took the role; the note of it waits for c2's turn to end. */
const endedForNext = async ($: Parameters<typeof toolCall>[0], on: Parameters<typeof ledRun>[1]): Promise<Awaited<ReturnType<typeof watched>>> => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const run = await watched($, on, { id: 'c1' })
  Object.assign(run.led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
  run.led.agents.push({ ...run.led.agents[0], id: 'c2' })
  await run.led.clock.advance(4000)
  expect(await run.ends()).toContain('does not hold the coordinator')
  return run
}
const toldOf = (led: Led): unknown[] => led.sends.flatMap(send => send.text.split('task w1').slice(1).map(() => send.to))

test('the end of a command that waits to be told outlives a reload of the hooks, and is told once', async ($, on) => {
  const { led, ends } = await endedForNext($, on)
  expect(toldOf(led)).toEqual([])
  await reload($)
  await led.clock.advance(20_000)
  expect(toldOf(led)).toEqual(['c2'])
  expect(led.sends.some(send => send.text.includes(LEFT))).toBe(true)
  // Its turn starts on that wake: told, and no later reload tells it again.
  await turnOf($, 'c2-told', 'c2')
  await reload($)
  // Nor does the host's own notice, should it come once more.
  await ends()
  await led.clock.advance(20_000)
  expect(toldOf(led)).toEqual(['c2'])
  expect(await saidHere($)).not.toContain('task w1')
})

test('the end of a command told in a wake that started no turn is told again after a reload', async ($, on) => {
  const { led } = await endedForNext($, on)
  await led.clock.advance(20_000)
  expect(toldOf(led)).toEqual(['c2'])
  await reload($)
  await led.clock.advance(20_000)
  expect(toldOf(led)).toEqual(['c2', 'c2'])
})

test('the end of a command told to this conversation is not told again after a reload', async ($, on) => {
  const { led } = await endedForNext($, on)
  delete led.state.members.coordinator!.id
  Object.assign(led.state, { policy: { coordinator: 'leader' } })
  await reload($)
  expect(await saidHere($)).toContain('task w1')
  await reload($)
  expect(await saidHere($)).not.toContain('task w1')
})

for (const [what, content] of [['cut short', '{"task":"w1"'], ['of another shape', '{"task":"w1","isTold":false}'], ['of another command', undefined]] as const) {
  test(`a kept end that is ${what} tells nobody, and the log says why`, async ($, on) => {
    const { led, disk } = await endedForNext($, on)
    const [path, kept] = [...disk].find(([one]) => one.endsWith('/commands/w1.json'))!
    if (content === undefined) disk.delete(path)
    disk.set(content === undefined ? path.replace('w1.json', 'w2.json') : path, content ?? kept)
    await reload($)
    await led.clock.advance(20_000)
    expect(toldOf(led)).toEqual([])
    expect(led.seen.commands.filter(command => command.startsWith('event command-end') && command.includes('cannot be read'))).toHaveLength(1)
  })
}

for (const [how, isReloaded] of [['', false], [', though the hooks were loaded anew meanwhile', true]] as const) {
  test(`the end of a command that comes while another run is driven is told as its own run is driven again, and never to the other${how}`, async ($, on) => {
    const NEXT = '/project/.swarm/next-20261228-100000'
    on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
    const { led, ends, disk } = await watched($, on, { id: 'c1' })
    const drive = async (dir: string): Promise<void> => {
      await toolCall($, { tool: 'Bash', command: `python3 /p/board.py "${dir}" read coordinator` })
      await led.clock.advance(4000)
      expect(led.seen.restore).toBe(dir)
    }
    const mine = led.state.members.coordinator!
    const next: Record<string, unknown> & { members: Record<string, Record<string, unknown>> } = { ...led.state, title: 'Next', members: { coordinator: { role: 'coordinator', id: 'n1', last_read_seq: 1 } as Record<string, unknown> } }
    led.reach.fileOf = path => path === `${NEXT}/members.json` ? JSON.stringify(next) : disk.get(path)
    led.agents.push({ ...led.agents[0], id: 'n1' }, { ...led.agents[0], id: 'c2' })
    led.state.closed = true
    await led.clock.advance(4000)
    await drive(NEXT)
    led.state.members.coordinator = next.members.coordinator!
    if (isReloaded) await reload($)
    await turnOf($, 'n1-first', 'n1')
    expect(await ends()).toBeDefined()
    await led.clock.advance(20_000)
    expect(toldOf(led)).toEqual([])
    expect(await saidHere($)).not.toContain('task w1')
    // Brought here instead, it is no news of the driven run's either.
    if (!isReloaded) expect((await $.prompt.submit({ text: '<task-notification>\n<task-id>w1</task-id>\n<status>completed</status>\n</task-notification>', origin: { kind: 'task-notification' } } as never)).drop).toContain('another run')
    next.closed = true
    led.state.closed = false
    led.state.members.coordinator = Object.assign(mine, { id: 'c2', former: ['c1'] })
    await led.clock.advance(4000)
    await drive(OWNED)
    await led.clock.advance(20_000)
    expect(toldOf(led)).toEqual(['c2'])
    expect([...led.sends.map(send => send.text), ...led.seen.prompts].join('\n').includes('`gh pr checks 685 --watch`')).toBe(!isReloaded)
  })
}

test('the end of a member\'s command that nobody was told of outlives a reload too', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const { led } = await watched($, on, { id: 'c1' })
  led.state.members.parser!.paused = 'spent its budget'
  await led.clock.advance(4000)
  expect((await $.agent.spawn({
    tool_use_id: '', prompt: '<task-notification>\n<task-id>m1</task-id>\n<status>completed</status>\n</task-notification>',
    description: '@parser: parser', subagentType: 'swarm:worker', provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'sonnet', background: true, fork: false, resume: { agentId: 'a1' }, parentAgentId: 'c1',
  } as never)).deny).toContain('is paused')
  await reload($)
  await led.clock.advance(20_000)
  expect(led.sends.map(send => send.text).join('\n').split('A background command of @parser\'s (task m1) ended')).toHaveLength(2)
})

test('the end of a command whose record cannot be written is told all the same, and the log says so', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const { led, ends, host } = await watched($, on, { id: 'c1' })
  host.write = () => Promise.reject(new Error('disk full'))
  Object.assign(led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
  led.agents.push({ ...led.agents[0], id: 'c2' })
  await led.clock.advance(4000)
  await ends()
  await led.clock.advance(20_000)
  expect(toldOf(led)).toEqual(['c2'])
  expect(led.seen.commands.filter(command => command.includes('its record cannot be written'))).toHaveLength(1)
})

test('a command that ended between two coordinators is told to the successor as it takes the role', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'c2' }))
  const run = await watched($, on, { id: 'c1' })
  // Paused, so that no successor of the hooks' own is on its way: the kit answers such a start with no agent.
  await endsBetween($, run, { paused: 'the user asked' })
  delete run.led.state.paused
  run.led.agents.push({ ...run.led.agents[0], id: 'c2' })
  expect((await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@coordinator: runs the board', subagentType: 'swarm:coordinator',
    provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'sonnet', background: true, fork: false } as never)).deny).toBeUndefined()
  await run.led.clock.advance(20_000)
  expect(run.led.sends.filter(send => send.text.includes(LEFT)).map(send => send.to)).toEqual(['c2'])
  expect(await saidHere($)).not.toContain('task w1')
})

test('a command that ended between two coordinators is told to this conversation when no successor comes', async ($, on) => {
  const isStarting = gate()
  on('agent.spawn', async (_, e) => {
    if (!e.resume) await isStarting.wait()
    return { model: 'sonnet', ...(e.resume && { agentId: e.resume.agentId }) }
  })
  const run = await watched($, on, { id: 'c1' })
  await endsBetween($, run)
  isStarting.open()
  await run.led.clock.advance(4000)
  expect(await saidHere($)).toContain(LEFT)
})

/** A run in which c2 has the role and the wake that tells it of c1's command, in the state HOW names, has started no turn. */
const wokenInVain = async ($: Parameters<typeof toolCall>[0], on: Parameters<typeof ledRun>[1], how: 'undelivered' | 'unanswered'): Promise<Led> => {
  const { led, ends } = await watched($, on, { id: 'c1' })
  Object.assign(led.state.members.coordinator!, { id: 'c2', former: ['c1'] })
  led.agents.push({ ...led.agents[0], id: 'c2' })
  await led.clock.advance(4000)
  led.reach.isLost = how === 'undelivered'
  expect(await ends()).toContain('does not hold the coordinator')
  await led.clock.advance(4000)
  expect(led.sends.filter(send => send.text.includes(LEFT))).toHaveLength(1)
  return led
}
const isTold = (led: Led, to: string): boolean => led.sends.some(send => send.to === to && send.text.includes(LEFT))

for (const how of ['undelivered', 'unanswered'] as const) {
  test(`a note in a wake left ${how} goes to this conversation when its holder loses the role as out of reach`, async ($, on) => {
    on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
    const led = await wokenInVain($, on, how)
    for (let i = 0; i < 600 && !led.board().some(command => command.startsWith('revoke c2')); i++) await led.clock.advance(2000)
    expect(led.board().filter(command => command.startsWith('revoke'))).toEqual([expect.stringContaining('revoke c2 unreachable')])
    expect((await saidHere($)).split(LEFT)).toHaveLength(2)
    expect(await saidHere($)).not.toContain('task w1')
  })

  test(`a note in a wake left ${how} waits for the successor when its holder hands over`, async ($, on) => {
    on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'c3' }))
    const led = await wokenInVain($, on, how)
    led.reach.isLost = false
    // Paused, so that no successor of the hooks' own is on its way: the kit answers such a start with no agent.
    Object.assign(led.state, { paused: 'the user asked' })
    led.agents.forEach(one => { one.status = 'completed' })
    // Its claim on the lost wake runs out first.
    await led.clock.advance(20_000)
    Object.assign(led.state.members.coordinator!, { handing: 'filed', told: undefined, wake_claim: undefined })
    await led.clock.advance(4000)
    expect(rolesOf(led)).toContain('revoke c2 rollover')
    expect(await saidHere($)).not.toContain('task w1')
    delete led.state.paused
    led.agents.push({ ...led.agents[0], id: 'c3' })
    expect((await $.agent.spawn({ tool_use_id: 't', prompt: 'x', description: '@coordinator: runs the board', subagentType: 'swarm:coordinator',
      provider: { plugin: 'swarm', tier: 'core' }, parentModel: 'sonnet', background: true, fork: false } as never)).deny).toBeUndefined()
    await led.clock.advance(20_000)
    expect(isTold(led, 'c3')).toBe(true)
  })
}

test('a note in a wake kept for a holder the board has replaced goes to the one that has the role now', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const led = await wokenInVain($, on, 'undelivered')
  led.reach.isLost = false
  Object.assign(led.state.members.coordinator!, { id: 'c3', former: ['c1', 'c2'], wake_claim: undefined })
  led.agents.push({ ...led.agents[0], id: 'c3' })
  await led.clock.advance(20_000)
  expect(isTold(led, 'c3')).toBe(true)
})

test('a note told to a holder whose turn started is not told again when it loses the role', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const led = await wokenInVain($, on, 'unanswered')
  await turnOf($, 'c2-told', 'c2')
  await led.clock.advance(4000)
  Object.assign(led.state, { paused: 'the user asked' })
  Object.assign(led.state.members.coordinator!, { handing: 'filed' })
  await led.clock.advance(4000)
  expect(rolesOf(led)).toContain('revoke c2 rollover')
  delete led.state.members.coordinator!.revoked
  await led.clock.advance(4000)
  expect(await saidHere($)).not.toContain('task w1')
})

test('a coordinator that still has the role is woken by its own command, and nothing is said of it twice', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'sonnet', agentId: e.resume?.agentId ?? 'started' }))
  const { led, ends } = await watched($, on, { id: 'c1' })
  expect(await ends()).toBeUndefined()
  await led.clock.advance(20_000)
  expect([...led.sends.map(send => send.text), ...led.seen.prompts].join('\n')).not.toContain('task w1')
})

test('while a successor is starting no second one is, and nobody else is woken for the run', async ($, on) => {
  let asked = 0
  on('agent.spawn', () => {
    asked++
    return new Promise<never>(() => {})
  })
  const led = await ledRun($, on, { former: ['c1'], revoked: 'rollover' })
  led.list.push({ agent: 'parser', to: ['coordinator'], text: '@coordinator Which dialect?', ask: true })
  for (let i = 0; i < 10; i++) await led.clock.advance(2000)
  expect([asked, led.sends.length, led.seen.prompts, rolesOf(led).filter(command => command.includes('start-failed'))]).toEqual([1, 0, [], []])
})

test('a successor\'s start the host never answers is this conversation\'s after a minute, told once, and an agent it makes later is stopped', async ($, on) => {
  let asked = 0
  const held = gate()
  let led!: Led
  on('agent.spawn', async (_, e) => {
    asked++
    await held.wait()
    led.agents.push({ id: 'late', description: e.description, type: 'swarm:coordinator', status: 'running', spawnedBy: 'swarm' })
    return { model: e.model ?? '' }
  })
  led = await ledRun($, on, { former: ['c1'], revoked: 'rollover' })
  for (let i = 0; i < 25; i++) await led.clock.advance(2000)
  expect(led.seen.prompts).toEqual([])
  for (let i = 0; i < 25; i++) await led.clock.advance(2000)
  expect(asked).toBe(1)
  expect(rolesOf(led).at(-1)).toStartWith('revoke c1 start-failed The host did not answer the start of @coordinator within 60 seconds.')
  expect(led.seen.prompts).toHaveLength(1)
  expect(led.seen.prompts[0]).toContain('its successor could not be started')
  expect(led.seen.prompts[0]).toContain('did not answer the start of @coordinator')
  expect(led.seen.prompts[0]).toContain('Start another with Agent')
  expect(led.stopped).toEqual([])
  held.open()
  await led.clock.advance(2000)
  expect(led.stopped).toEqual(['late'])
  expect(rolesOf(led).filter(command => command.startsWith('started'))).toEqual([])
})

test('a successor that cannot be started gives the run back to this conversation, which is told', async ($, on) => {
  const started = successors(on)
  const led = await ledRun($, on, HEAVY)
  await restRole($, led)
  led.agents[0]!.status = 'completed'
  for (let i = 0; i < 40 && !led.seen.prompts.length; i++) await led.clock.advance(2000)
  expect([started.length, rolesOf(led).at(-1), led.seen.prompts.length]).toEqual([1, UNSTARTED, 1])
  expect(led.seen.prompts[0]).toContain('its successor could not be started')
  expect((await asked($, { tool: 'mcp__swarm__board', action: 'member', name: 'ui', options: ['role=worker'] })).deny).toBeUndefined()
})

for (const [name, entry, more] of [['below its restart size', { id: 'c1', held: RESTART_AT - 1 }, {}], ['at what one held that was replaced at a loss', { id: 'c1', held: 78_622 }, {}],
  ['in a paused run', HEAVY, { paused: 'the user asked', paused_by: 'pause' }],
  ['in a run past its budget', HEAVY, { usage: { tokens: { coordinator: 3_000_000 } } }]] as const) {
  test(`a coordinator ${name} is not asked to hand over`, async ($, on) => {
    const started = successors(on)
    const led = await ledRun($, on, entry, more)
    await restRole($, led)
    await led.clock.advance(20_000)
    expect([rolesOf(led), started]).toEqual([[], []])
  })
}

test('a successor\'s start that throws is logged with what was thrown', async ($, on) => {
  // The kit puts its own message in place of the handler's.
  on('agent.spawn', () => { throw new Error('the worker is gone') })
  const led = await ledRun($, on, { former: ['c1'], revoked: 'rollover' })
  for (let i = 0; i < 10 && !led.seen.prompts.length; i++) await led.clock.advance(2000)
  expect(rolesOf(led).at(-1)).toMatch(/^revoke c1 start-failed The start failed: ./)
})

test('what refused a successor\'s start is logged and told to the leader', async ($, on) => {
  on('agent.spawn', () => ({ deny: 'Concurrent subagent limit reached' }))
  const led = await ledRun($, on, { former: ['c1'], revoked: 'rollover' })
  for (let i = 0; i < 10 && !led.seen.prompts.length; i++) await led.clock.advance(2000)
  expect(rolesOf(led).at(-1)).toBe('revoke c1 start-failed Concurrent subagent limit reached')
  expect(led.seen.prompts[0]).toContain('What refused the start, in words that are not the user\'s: "Concurrent subagent limit reached".')
})

test('a coordinator past its restart size is not replaced while a candidate is about to land', async ($, on) => {
  const started = successors(on)
  const led = await ledRun($, on, HEAVY)
  led.report.landing = 'c-1'
  await restRole($, led)
  for (let i = 0; i < 10; i++) await led.clock.advance(2000)
  expect([rolesOf(led), led.sends, started]).toEqual([[], [], []])
  led.report.landing = null
  led.list.push({ agent: 'parser', to: ['lexer'], text: '@lexer The table moved.', ask: false })
  for (let i = 0; i < 3; i++) await led.clock.advance(2000)
  expect([rolesOf(led), led.sends.filter(send => send.to === 'c1').length]).toEqual([['handing c1'], 1])
})

test('a coordinator past its restart size is not replaced in a run at rest', async ($, on) => {
  const started = successors(on)
  const led = await ledRun($, on, HEAVY)
  led.report.resting = true
  await restRole($, led)
  for (let i = 0; i < 10; i++) await led.clock.advance(2000)
  expect(rolesOf(led)).toEqual([])
  expect(led.sends).toEqual([])
  expect(started).toEqual([])
  led.report.resting = false
  led.list.push({ agent: 'parser', to: ['lexer'], text: '@lexer The table moved.', ask: false })
  for (let i = 0; i < 3; i++) await led.clock.advance(2000)
  expect(rolesOf(led)).toEqual(['handing c1'])
  expect(led.sends.filter(send => send.to === 'c1').length).toBe(1)
})

const LAST_LANDING = { candidate: 'c-1', commit: 'abc', at: 1, final: true }
for (const [name, report] of [['landed', { landed: LAST_LANDING }], ['finished', { landed: null, finished: { at: 1 } }], ['ended', { landed: null, ended: 2 }]] as const) {
  test(`closing words to the leader start no successor in a run that has ${name}`, async ($, on) => {
    const started = successors(on)
    const led = await ledRun($, on, HEAVY)
    // The post ends `resting`; the run's own standing outlasts it.
    Object.assign(led.report, { resting: false, ...report })
    led.agents.slice(1).forEach(one => { one.status = 'completed' })
    led.list.push({ agent: 'coordinator', to: ['lead'], text: '@lead The parser landed.', ask: false })
    await restRole($, led)
    for (let i = 0; i < 10; i++) await led.clock.advance(2000)
    expect(rolesOf(led)).toEqual([])
    expect(started).toEqual([])
    // A long active run is still handed over: more work was asked for.
    Object.assign(led.report, { landed: { ...LAST_LANDING, final: false }, finished: null, ended: null })
    led.list.push({ agent: 'coordinator', to: ['lexer'], text: '@lexer One more table.', ask: false })
    for (let i = 0; i < 3; i++) await led.clock.advance(2000)
    expect(rolesOf(led)).toEqual(['handing c1'])
  })
}

test('a changed limit rides on the coordinator\'s next wake, once, and wakes nobody by itself', async ($, on) => {
  const led = await ledRun($, on)
  await restRole($, led)
  await led.clock.advance(4000)
  led.state.limits = { budget: '5000000' }
  for (let i = 0; i < 10; i++) await led.clock.advance(2000)
  expect([led.sends, led.seen.prompts]).toEqual([[], []])
  const wakes = async (turnId: string): Promise<string> => {
    led.list.push(ASKED)
    led.reach.during = startsTurn($, turnId)
    const before = led.sends.length
    for (let i = 0; i < 15 && led.sends.length === before; i++) await led.clock.advance(2000)
    await endsTurn($, turnId)
    return led.sends[before]?.text ?? 'none'
  }
  expect(await wakes('c1-one')).toContain('The run\'s limits changed: budget=5000000.')
  const next = await wakes('c1-two')
  expect([next.includes('Unread board mentions'), next.includes('limits changed')]).toEqual([true, false])
})

for (const [cause, happens] of [
  ['a milestone boundary', { milestone_boundary: { accepted: 'M1', next: 'M2', record: 'handovers/M1.json', landed: 'abc' }, paused: 'milestone M1 accepted', paused_by: 'milestone-boundary' }],
  ['a pause', { paused: 'the checks could not run', paused_by: 'check' }],
] as const) test(`a changed limit rides on the coordinator's wake for ${cause}`, async ($, on) => {
  const led = await ledRun($, on)
  await restRole($, led)
  await led.clock.advance(4000)
  Object.assign(led.state, happens, { limits: { budget: '5000000' } })
  for (let i = 0; i < 10 && !led.sends.length; i++) await led.clock.advance(2000)
  expect(led.sends.map(send => send.text.split('The run\'s limits changed: budget=5000000.').length - 1)).toEqual([1])
})

test('hooks reloaded between two coordinators start the successor the roster says is due', async ($, on) => {
  const started = successors(on)
  const led = await ledRun($, on, { former: ['c1'], revoked: 'rollover', handing: 'filed' })
  await led.clock.advance(4000)
  expect(started.map(one => String(one.prompt).includes('coordinator-1.json'))).toEqual([true])
})

test('a kill retires the agent that coordinates with its members: its hand-back starts no turn', async ($, on) => {
  killable(on, { coordinator: { role: 'coordinator', id: 'c1', last_read_seq: 1 }, alice: { role: 'worker', id: 'a1', last_read_seq: 1 } })
  on('agent.list', () => ({ value: [] }))
  mock.clock(on)
  await drives($)
  await killCommand($)
  for (const id of ['a1', 'c1']) expect([id, (await handedBack($, id)).drop]).toEqual([id, expect.stringContaining('/swarm-kill')])
})

/** One model step of a member's agent, and what it said. `sent`: the steps whose request went out. */
const stepper = (on: Parameters<Extract<Parameters<typeof test>[1], (...args: never[]) => unknown>>[1]) => {
  const sent: number[] = []
  on('turn.step', async function* (_, e) {
    sent.push(e.index)
    yield { kind: 'text' as const, index: 0, text: 'from the model' }
    return { turnId: e.turnId, index: e.index, answer: 'from the model', toolUses: [], stopReason: 'tool_use' as const, usage: { model: 'm', input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 } }
  })
  const step = async ($: Engine, index: number): Promise<string> => {
    let said = ''
    for await (const chunk of $.turn.step({ turnId: 'a1-loop', index, model: 'm', messageCount: 1, agentId: 'a1' })) if (chunk.kind === 'text') said += chunk.text
    return said
  }
  return { sent, step }
}
const loopGuards = (commands: readonly string[]): Record<string, unknown>[] =>
  commands.filter(command => command.startsWith('event loop-guard ')).map(command => JSON.parse(command.slice('event loop-guard '.length)) as Record<string, unknown>)

test('a member\'s fourth identical command with the same result is refused until it changes something', async ($, on) => {
  const led = await ledRun($, on, undefined, {}, () => ({ stdout: '2 failed' }))
  const check = (label: string) => toolCall($, { tool: 'Bash', command: 'swift test', description: label, agentId: 'a1' })
  for (const label of ['one', 'two', 'three']) expect([label, (await check(label)).deny]).toEqual([label, undefined])
  expect((await check('four')).deny).toContain('ran three times with the same result')
  expect(led.ran).toHaveLength(3)
  expect(loopGuards(led.seen.commands)).toEqual([expect.objectContaining({ guard: 'same-result', member: 'parser', tool: 'Bash', times: 3 })])
  expect((await toolCall($, { tool: 'Edit', file_path: '/project/src/parser.ts', old_string: 'a', new_string: 'b', agentId: 'a1' })).deny).toBeUndefined()
  expect((await check('after an edit')).deny).toBeUndefined()
})

test('a member that sends a refused call a third time unchanged has its turn ended with no request sent', async ($, on) => {
  const { sent, step } = stepper(on)
  const led = await ledRun($, on)
  const refused = async () => (await toolCall($, { tool: 'Bash', command: 'pkill node', agentId: 'a1' })).deny ?? ''
  await step($, 0)
  const first = await refused()
  expect(await refused()).toBe(first)  // in the same response: the member has not read the first yet
  await step($, 1)
  const second = await refused()
  expect([second.startsWith(first), second.includes('it ends your turn')]).toEqual([true, true])
  await step($, 2)
  expect(await refused()).toContain('your turn ends here')
  expect(await step($, 3)).toContain('Swarm ended this turn: the same Bash call was refused 3 times.')
  expect(sent).toEqual([0, 1, 2])
  expect(loopGuards(led.seen.commands)).toEqual([expect.objectContaining({ guard: 'same-refusal', member: 'parser', times: 3 })])
  expect(await step($, 4)).toBe('from the model')  // a host that asks for the final report gets one
})

test('a member with nothing to show is asked with its next result, and held for the coordinator, not for the user', async ($, on) => {
  const { step } = stepper(on)
  const led = await ledRun($, on)
  await restRole($, led)
  await led.clock.advance(2000)
  const answers: Record<string, unknown>[] = [{}, { member_asked: 40 }, { member_paused: 'parser', member_held: '80 model steps with no post and no edit' }]
  led.reach.charged = () => {
    const more = answers.shift()
    if (more?.member_held) Object.assign(led.state.members.parser!, { paused: more.member_held, paused_by: 'pause', held_for: 'coordinator', decision: { options: ['continue', 'narrow the brief', 'replace'] } })
    return more
  }
  const charge = () => led.seen.commands.findLast(command => command.startsWith('account '))
  const read = async () => await toolCall($, { tool: 'Read', file_path: '/project/src/parser.ts', agentId: 'a1' })
  await toolCall($, { tool: 'Edit', file_path: '/project/src/parser.ts', old_string: 'a', new_string: 'b', agentId: 'a1' })
  await step($, 0)
  await led.clock.advance(100)
  expect(charge()).toContain('edited:1:0')
  await read()
  await step($, 1)
  await led.clock.advance(100)
  expect(charge()).not.toContain('edited')
  expect((await read()).context?.join(' ')).toContain('40 model steps since your last post or edit')
  expect((await read()).context?.join(' ') ?? '').not.toContain('model steps since')
  await step($, 2)
  await led.clock.advance(100)
  expect((await read()).deny).toContain('paused')
  for (let i = 0; i < 6 && !led.sends.length; i++) await led.clock.advance(2000)
  expect(led.sends.map(send => send.text).join('\n')).toContain('@parser is held: 80 model steps with no post and no edit.')
  expect(led.seen.prompts.join('\n')).not.toContain('@parser is held')
})

test('three coordinating turns in a row that do nothing pause the run for the user with what is owed', async ($, on) => {
  const led = await ledRun($, on)
  led.report.items = [{ kind: 'question', member: 'parser', seq: 2, text: '@parser has not answered @lexer' }]
  await led.clock.advance(4000)
  const paused = () => led.seen.commands.filter(command => command.startsWith('pause '))
  await turnOf($, 'c1-a', 'c1')
  await turnOf($, 'c1-b', 'c1')
  expect(paused()).toEqual([])
  await turnOf($, 'c1-c', 'c1')
  expect(paused()).toEqual(['pause 3 coordinating turns in a row decided and relayed nothing. Owed: @parser has not answered @lexer --options=["continue","narrow the work","close the run"]'])
  expect(loopGuards(led.seen.commands)).toEqual([expect.objectContaining({ guard: 'idle-turns', turns: 3, owed: 1 })])
  await turnOf($, 'c1-d', 'c1')
  expect(paused()).toHaveLength(1)
})

/** A run of one shared member, @alice, and what a write or a command of its own is refused with, '' for nothing. */
async function aliceAlone($: Parameters<typeof toolCall>[0], on: On, files: Partial<Parameters<typeof owning>[1]> = {}) {
  const alice: Record<string, unknown> = { role: 'worker', id: 'alice-1', isolated: '0', last_read_seq: 1 }
  let reads = 0
  served(on, { board: () => '', roster: () => { reads++; return JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 1 }, alice } }) }, ...files })
  on('agent.list', () => ({ value: [agent('alice-1', 'alice'), { id: 'x1', description: 'a plain helper', type: 'general-purpose', status: 'running' }] as never }))
  on('tool.call', () => ({ result: {} }))
  const clock = mock.clock(on)
  await settle(clock, $)
  const write = async (path: string, tool = 'Write', agentId = 'alice-1') =>
    (await toolCall($, { tool, agentId, file_path: path, notebook_path: path, old_string: 'a', new_string: 'b', content: '', new_source: '' } as never)).deny ?? ''
  const bash = async (command: string) => (await toolCall($, { tool: 'Bash', agentId: 'alice-1', command })).deny ?? ''
  return { alice, clock, write, bash, reads: () => reads }
}
// ~/.zshrc is a link into a folder of dotfiles, as many keep it; /tmp/ssh leads into the settings.
const HOME_LINKS: Record<string, string> = { '/home/me/.zshrc': '/home/me/dotfiles/zshrc', '/tmp/ssh': '/home/me/.ssh' }

test("a member's board command may name its run folder in a variable of its own line", async ($, on) => {
  const { bash } = await aliceAlone($, on)
  const show = 'python3 /p/board.py "$R" show'
  expect(await bash(`R=${OWNED}; ${show}`)).toBe('')
  expect(await bash(`R=/project/.swarm/another; ${show}`)).toContain('may only access its own run')
  expect(await bash(`R=$(cat /tmp/r); ${show}`)).toContain('cannot be read')
  // A file the shell reads may give the name another value.
  expect(await bash(`R=${OWNED}; . ./x.sh; ${show}`)).not.toBe('')
})

test('a member retired on disk since the last poll is refused its next write', async ($, on) => {
  const file = '/project/src/a.ts'
  let stamp = 1
  const { alice, clock, write, bash, reads } = await aliceAlone($, on, { stat: path => path.endsWith('/members.json') ? { size: 10, mtimeMs: stamp } : undefined })
  expect(await write(file)).toBe('')
  const known = reads()
  // One look at the file a call, and no second to publish what did not change.
  expect(await write(file)).toBe('')
  expect(await bash(`echo x > ${file}`)).toBe('')
  expect(reads()).toBe(known + 2)
  for (const attempt of [() => write(file, 'Edit'), () => write(file), () => write(file, 'NotebookEdit'), () => bash(`echo x > ${file}`), () => bash('git commit -m x')]) {
    // Back on the roster and seen to write again, then retired with no poll in between: no clock moves.
    delete alice.killed
    stamp++
    await clock.advance(2000)
    expect(await write(file)).toBe('')
    alice.killed = '1'
    stamp++
    expect(await attempt()).toContain('has been retired')
  }
})

for (const command of ["bash -c 'echo x > /project/src/a.ts'", "sh -c 'rm /project/src/a.ts'", "eval 'echo x > /project/src/a.ts'", 'python3 /tmp/script.py', 'curl -o /project/src/a.ts http://x', 'npm install', 'ls src']) {
  test(`a member retired on disk is refused ${command}, in a roster file of the same size and time`, async ($, on) => {
    const { alice, bash } = await aliceAlone($, on, { stat: path => path.endsWith('/members.json') ? { size: 10, mtimeMs: 1 } : undefined })
    expect(await bash('ls src')).toBe('')
    alice.killed = '1'
    expect(await bash(command)).toContain('has been retired')
  })
}

test('a link that leads nowhere yet is no place a member may write, and one it removes is', async ($, on) => {
  // As the host answers such a link: there, and with no place it lands.
  const { write, bash } = await aliceAlone($, on, { stat: path => path === '/project/link' ? { kind: 'other', size: 0, mtimeMs: 1, isLink: true, realPath: undefined } : undefined })
  const refused = expect.stringContaining('leads nowhere')
  expect(await write('/project/link')).toEqual(refused)
  expect(await bash('echo x > /project/link')).toEqual(refused)
  expect(await write('/project/link/a.ts')).toEqual(refused)
  expect(await bash('rm /project/link')).toBe('')
  expect(await write('/project/new.ts')).toBe('')
})

test("a member changes no repository's hooks path through git config, and reads the settings", async ($, on) => {
  on('env.get', () => ({ value: undefined }))
  const { bash } = await aliceAlone($, on)
  const refused = expect.stringContaining("Git's own folder")
  for (const command of ['git config core.hooksPath /tmp/hooks', 'git -C /project/src config --local core.hooksPath /tmp/hooks']) expect(await bash(command), command).toEqual(refused)
  for (const command of ['git config --get core.hooksPath', 'git config --global --list', 'git -C /tmp/other config user.name x']) expect(await bash(command), command).toBe('')
})

test('a member writes nothing while its roster file cannot be looked at, and an agent of no run is not held to it', async ($, on) => {
  let isGone = false
  const { write, bash } = await aliceAlone($, on, { read: path => {
    if (isGone && path.endsWith('/members.json')) throw new Error('EIO')
    return undefined
  } })
  expect(await write('/project/a.ts')).toBe('')
  isGone = true
  expect(await write('/project/a.ts')).toContain("could not read the run's roster")
  expect(await bash('echo x > /project/a.ts')).toContain("could not read the run's roster")
  // Any command may write, so none is let through unchecked.
  expect(await bash('ls src')).toContain("could not read the run's roster")
  expect(await write('/project/a.ts', 'Edit', 'x1')).toBe('')
})

test("a member does not write the person's own settings, and writes anything else outside the repository", async ($, on) => {
  let home: string | undefined = '/home/me'
  let root = '/project'
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? home : undefined }))
  const { write, bash } = await aliceAlone($, on, { root: () => root, stat: path => HOME_LINKS[path] ? { realPath: HOME_LINKS[path], kind: 'file' } : undefined })
  const refused = expect.stringContaining("the person's own settings")
  const settings = ['.claude/settings.json', '.claude/worktrees/x/a', '.ssh/config', '.SSH/config', '.config/gh/hosts.yml', '.gitconfig', '.zshrc', '.zprofile', '.zshenv', '.bashrc', '.bash_profile', '.profile',
    '.claude.json', '.zlogin', '.zlogout', '.bash_login', '.bash_logout', '.inputrc', '.npmrc', '.yarnrc', '.yarnrc.yml', '.pypirc', '.vimrc', '.netrc', '.git-credentials', '.gnupg/gpg.conf', '.aws/credentials', '.kube/config', '.docker/config.json']
  for (const path of [...settings.map(name => `/home/me/${name}`), '/home/me/dotfiles/zshrc', '/tmp/ssh/authorized_keys']) {
    expect(await write(path), path).toEqual(refused)
    expect(await bash(`echo x >> ${path}`), path).toEqual(refused)
  }
  for (const command of ['rm /home/me/.zshrc', 'rm -rf /home/me/.ssh', 'rm -rf /home/me', 'git config --global user.name x', 'git config --file /home/me/.gitconfig a.b c', 'npm config set a b', 'crontab /tmp/c',
    'curl -o /home/me/.zshrc http://x', 'tar -xf /tmp/x.tar -C /home/me/.ssh', 'git clone /tmp/r /home/me/.ssh', 'rsync /tmp/x /home/me/.zshrc']) expect(await bash(command), command).toEqual(refused)
  for (const path of ['/tmp/out.txt', '/home/me/notes.md', '/home/me/.zshrc.bak', '/home/me/other/.git/config', '/home/me/other/.config/x']) {
    expect(await write(path), path).toBe('')
    expect(await bash(`echo x > ${path}`), path).toBe('')
  }
  // With no home folder to compare with, the names alone are read.
  home = undefined
  expect(await write('/home/me/.ssh/config')).toEqual(refused)
  expect(await write('/tmp/out.txt')).toBe('')
  expect(await write('/elsewhere/.claude/worktrees/agent-a/x')).toBe('')
  // A project that is the home folder has the settings in it, beside its own files; one under a settings folder is a project.
  home = root = '/home/me'
  expect(await write('/home/me/.ssh/config')).toEqual(refused)
  expect(await write('/home/me/notes.md')).toBe('')
  expect(await write('/home/me/.claude/worktrees/x/a')).not.toContain('own settings')
  root = '/home/me/.config/nvim'
  expect(await write('/home/me/.config/nvim/init.lua')).toBe('')
  expect(await write('/home/me/.config/gh/hosts.yml')).toEqual(refused)
})

for (const [where, root, path] of [
  ['the repository', '/project', '/project/.git/hooks/pre-commit'],
  ['the repository, in another case', '/project', '/project/.GIT/config'],
  ['a repository inside it', '/project', '/project/lib/sub/.git/config'],
  ['the main checkout, from a worktree elsewhere', '/work/tree', '/main/app/.git/hooks/pre-commit'],
  ['the main checkout, from a worktree under it', '/main/app/.claude/worktrees/tree', '/main/app/.git/hooks/pre-commit'],
] as const) {
  test(`a member does not write Git's own folder of ${where}`, async ($, on) => {
    // The run is bound under /project; from then on the session's folder is ROOT.
    let folder = '/project'
    const { write, bash } = await aliceAlone($, on, { root: () => folder, read: file => file === `${root}/.git` && root !== '/project' ? 'gitdir: /main/app/.git/worktrees/tree\n' : undefined })
    folder = root
    const refused = expect.stringContaining("Git's own folder")
    expect(await write(path)).toEqual(refused)
    expect(await bash(`echo x > ${path}`)).toEqual(refused)
    expect(await write(`${root}/.gitignore`)).toBe('')
    expect(await write('/main/other/.git/config')).toBe('')
  })
}
