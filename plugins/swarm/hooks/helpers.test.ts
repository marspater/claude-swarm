import { expect, test } from 'claude-code/testing'
import type { EngineInterface } from 'claude-code'
import type { Policy, Swarm } from '../types'
import { shellWords } from './command'
import { leadItems, successorPrompt } from './lease'
import { acceptPolicy, availableToAct, parse, type Roster } from './roster'
import { boardAnswer, takenRun } from './runs'
import { figuresIn, holdsQuestion, incrementsIn, milestoneCompact, oneLine } from './text'

test('Attention says a verified milestone waits for the user where the milestone narrows the run\'s accept', () => {
  const run = {
    lead: { state: { kind: 'working' } }, isClosed: false, readyToAccept: 'ab12', policy: { accept: 'coordinator', close: 'coordinator' } as Policy, posts: [], members: [],
    milestones: [{ name: 'm1', scope: '', stage: 'started', accept: 'user' }],
  } as const satisfies Parameters<typeof leadItems>[0]
  expect(leadItems(run).map(item => item.kind)).toEqual(['lead-accept'])
  expect(leadItems({ ...run, milestones: [] })).toEqual([])
})

test('the commands a successor coordinator is given run in a project whose path holds a space or a quote', () => {
  const project = "/Users/me/Bob's apps/one"
  const run = { dir: `${project}/.swarm/r-1`, project, scripts: '/plug in/scripts' }
  const lines = successorPrompt(run, [], '').split('\n')
  const words = (label: string): readonly string[] | null | undefined => shellWords(lines.find(line => line.startsWith(label))?.slice(label.length) ?? '')
  expect(words('BOARD: ')).toEqual(['python3', '/plug in/scripts/board.py', run.dir])
  expect(words('VERIFY: ')).toEqual(['python3', '/plug in/scripts/verify.py', run.dir, project])
})

test('a show cut to its newest page keeps the end of a post that is one line longer than the page', async () => {
  const answer = async (stdout: string): Promise<string> => {
    const $ = { plugin: { root: '/p' }, clock: { after: () => undefined }, process: { run: async () => ({ exitCode: 0, stdout, stderr: '', isStdoutTruncated: false }) } } as unknown as EngineInterface
    const said = await boardAnswer($, '/r', ['show'], undefined, { action: 'show' } as Parameters<typeof boardAnswer>[4], () => undefined, 100)
    return 'result' in said ? said.result.slice(said.result.indexOf('\n') + 1) : said.deny
  }
  // As the board prints a post: its text indented, a blank line after it.
  const long = `#1 12:00:00 @a -> @b\n  ${'x'.repeat(200)}END\n\n`
  expect((await answer(long)).trimEnd()).toBe(`${'x'.repeat(95)}END`)
  // Whole lines on the page still start it.
  expect(await answer(`#1 12:00:00 @a -> @b\n  ${'x'.repeat(200)}\n  last line\n\n`)).toBe('  last line\n\n')
})

test('a milestone entry that is no object is left out of a run, not thrown on', () => {
  const started = { name: 'm1', scope: '', stage: 'started', accept: 'user' }
  const roster = JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } }, milestones: [null, 'm0', started] })
  expect(parse('/r', '', roster, []).milestones).toEqual([started] as NonNullable<Swarm['milestones']>)
  // The poll passes the roster's own list, unread by `parse`.
  const { milestones } = JSON.parse(roster) as Parameters<typeof acceptPolicy>[0]
  expect(acceptPolicy({ milestones })).toBe('user')
  expect(acceptPolicy({ milestones, milestone_boundary: { accepted: 'm1' } as Parameters<typeof acceptPolicy>[0]['milestone_boundary'] })).toBe('user')
})

test('a member entry that is no object is no member of a run, not thrown on', () => {
  const members = { coordinator: { role: 'coordinator', last_read_seq: 0 }, listed: [], word: 'a hand edit', none: null, count: 3, parser: { role: 'worker', id: 'a1', last_read_seq: 0 } }
  expect(parse('/r', '', JSON.stringify({ title: 'T', members }), []).members.map(one => one.name)).toEqual(['coordinator', 'parser'])
})

test('any question mark in a report\'s own words may ask, and none in code, a link or a quote', () => {
  // `String?` and a ternary ask nothing: the turn they cost is accepted, since a question missed waits unseen.
  const asking = ['Must I edit ListView? and its tests too.', 'The type is String?', 'it is c ? a : b', '```\nwhy?\n```\nmay I go on?',
    'the 5" panel: may I widen it? the 7" one stays', 'it said "no and may I go on? then "stop"']
  const silent = ['Done.', '`let a: String?`', '```\nlet a: String?\n```', 'the brief said "is it done?" and it is', 'see https://e.com/q?x=1']
  // The words themselves, so that a failure names the ones misread.
  expect(asking.filter(words => !holdsQuestion(words))).toEqual([])
  expect(silent.filter(words => holdsQuestion(words))).toEqual([])
})

test('a member with no read mark that was told three times is no route for a wake, as the board reads it', () => {
  const members = { w: { killed: '1', replaced_by: 'w2' }, w2: { id: 'w2-1', told: { times: 3, seq: 5, at: 0 } } } as unknown as Roster
  expect(availableToAct('w', members)).toBe(false)
})

test('a decimal with no unit is no figure a hundred times its size', () => {
  expect(figuresIn('it cost $100.50 so far')).toEqual([])
  expect(figuresIn('budget 2.5 tokens')).toEqual([3])
  expect(incrementsIn('raise it by 2,5 tokens')).toEqual([3])
  expect(figuresIn('1.500.000 or 12 000 or 250_000 or 40,000')).toEqual([1_500_000, 12_000, 250_000, 40_000])
})

test('a handover record is clipped between characters, never inside one', () => {
  expect(milestoneCompact(`${'x'.repeat(7998)}😀${'y'.repeat(100)}`, '/r/a.json', '2', '1'))
    .toContain(`${'x'.repeat(7998)}…`)
})

test('a run is read as made, not waited on for good, when the host never answers with its agents', async () => {
  const roster = JSON.stringify({ members: { w: { id: 'a1' } }, limits: {} })
  const $ = { fs: { read: async () => roster }, agent: { list: () => new Promise<never>(() => undefined) },
    clock: { after: (_: number, late: () => void) => { late(); return { cancel: () => undefined } } } } as unknown as EngineInterface
  expect((await takenRun($, '/r')).state).toBe('made')
})

// Seen live (2026-12-30): "Send them all again with this put right:" was all the log had of a refusal that listed five entries.
test('a refusal that lists what to put right is logged whole, on one line', () => {
  const refusal = 'board: None of the 2 entries was recorded. Send them all again with this put right:\n  - entry 1: no goal 7\n\n  - entry 2: a date is needed\n'
  expect(oneLine(refusal)).toBe('board: None of the 2 entries was recorded. Send them all again with this put right: - entry 1: no goal 7 - entry 2: a date is needed')
  expect(oneLine('one line')).toBe('one line')
})
