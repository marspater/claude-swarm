import { expect, mock, test } from 'claude-code/testing'
import type { EngineInterface } from 'claude-code'
import {
  CoordinatorCard, LeaderCard, PHASE_VIEWS, coordinatorRow, holderOf, leaderRow, meterRatio, meterText, meterWidth, phaseOf,
  seenChange, type ContextRoom, type CoordinatorCardProps, type CoordinatorState, type LeadWait, type LeaderCardProps, type Phase, type RunStage,
} from './lead'
import { leadItems } from './lease'
import type { Policy, Post, Swarm } from '../types'
import { GoalsView } from './goals'
import { RunHeader, type HeaderLead } from './header'
import { GROW_MS, SUCCESSION_MS, progressBar, successionMark } from './palette'
import { BOARD, PANE, ROSTER, demoPane } from './register.fixtures'
import { attentionSentence, compact, estimateRows, formatAttentionKind, pauseLine, visualWidth } from './text'
import { easeInOutAt } from './motion'
import { MilestoneLine, findKey, nameInk, type AnyRenderEvent } from './view'

// The components are pure, so a table that hands back each element's name draws them as plain data.
const $ = { ui: { resolve: () => ({ Box: 'Box', Text: 'Text', Svg: 'Svg', Button: 'Button' }) } } as unknown as EngineInterface
const DESKTOP = { surface: 'desktop' } as unknown as AnyRenderEvent
const TERMINAL = { surface: 'terminal' } as unknown as AnyRenderEvent

interface Drawn { readonly type?: string; readonly props?: Readonly<Record<string, unknown>>; readonly children?: readonly unknown[] }
const isDrawn = (node: unknown): node is Drawn => typeof node === 'object' && node !== null
/** Every element under NODE, itself first. */
const allOf = (node: unknown): readonly Drawn[] => {
  if (Array.isArray(node)) return node.flatMap(allOf)
  return isDrawn(node) ? [node, ...(node.children ?? []).flatMap(allOf)] : []
}
const wordsOf = (node: unknown): string => {
  if (typeof node === 'string') return node
  if (Array.isArray(node)) return node.map(wordsOf).join('')
  return isDrawn(node) ? (node.children ?? []).map(wordsOf).join('') : ''
}
const textsOf = (node: unknown): readonly Drawn[] => allOf(node).filter(one => one.type === 'Text')
const sourceOf = (node: unknown, width: number): string =>
  String(allOf(node).find(one => one.type === 'Svg' && one.props?.width === width)?.props?.source ?? '')

const RESTART = 70_000
const NOW = 1_000_000
const COMMON = { mode: 'agent', state: { kind: 'working' }, room: { held: 42_000, restartAt: RESTART }, stage: 'open', isDriven: true, columns: 60, now: NOW, tokens: 340_000, stackIdentity: false, motionOffset: 0 } as const
const coordinatorCard = (over: Partial<CoordinatorCardProps> = {}, e = DESKTOP) => CoordinatorCard($, e, { ...COMMON, hue: 'claude', model: 'opus high', ...over })
const leaderCard = (over: Partial<LeaderCardProps> = {}, e = DESKTOP) => LeaderCard($, e, { ...COMMON, tokens: 120_000, waits: [], ...over })
// Cast: with its Details open the header reads no more of a snapshot than this, and no goals nor budget are drawn here.
const RUN = { dir: '/r', title: 'T', isClosed: false, attention: [], posts: [], tokens: {}, budget: 0, members: [] } as unknown as Swarm
/** The coordinator's line in the header's Details. */
const holderLine = (lead: Partial<HeaderLead>, e = DESKTOP, columns = 60): Drawn | undefined => allOf(RunHeader($, e, {
  shown: RUN, now: NOW, columns, isDriven: true, checks: '', milestone: null, budgetTone: 'accent', title: 'T', titleStep: false, hive: null, isLineBeside: false, budgetBar: false,
  isOpen: true, onToggle: () => undefined, lead: { state: COMMON.state, room: COMMON.room, stage: 'open', ...lead },
})).find(one => one.props?.key === 'run-holder')
// The widths the pane's own tests mount, and each side of every step in its layout.
const WIDTHS = [20, 27, 28, 30, 38, 39, 40, 41, 42, 47, 48, 56, 60, 79, 80, 120] as const

// Each phase: the state it comes from, then the row's word and its line, as the person reads them.
const FULL = { held: RESTART, restartAt: RESTART }
const LANDING = { ...FULL, isLanding: true }
const SOME = { held: 42_000, restartAt: RESTART }
const MESSAGES: Readonly<Record<Phase, readonly [CoordinatorState, ContextRoom, word: string, detail: string]>> = {
  unstarted: [{ kind: 'unstarted' }, { restartAt: RESTART }, 'not started', 'no coordinator has started yet'],
  starting: [{ kind: 'starting' }, { restartAt: RESTART }, 'starting', 'started, no step taken yet'],
  working: [{ kind: 'working' }, SOME, 'working', 'running the team'],
  waiting: [{ kind: 'waiting' }, SOME, 'waiting', 'waiting for news on the board'],
  'working-full': [{ kind: 'working' }, FULL, 'working', 'hands over to a fresh coordinator after this turn'],
  'waiting-full': [{ kind: 'waiting' }, FULL, 'waiting', 'hands over to a fresh coordinator next'],
  // Full with a candidate about to land: the hooks replace nobody before it is settled.
  'working-landing': [{ kind: 'working' }, LANDING, 'working', 'hands over to a fresh coordinator once this candidate is settled'],
  'waiting-landing': [{ kind: 'waiting' }, LANDING, 'waiting', 'hands over to a fresh coordinator once this candidate is settled'],
  unanswered: [{ kind: 'unanswered' }, SOME, 'not answering', 'has not answered; Swarm tries again'],
  'handing-over': [{ kind: 'handing-over' }, FULL, 'handing over', 'has one turn to write notes; a new one starts either way'],
  changing: [{ kind: 'changing' }, SOME, 'being replaced', 'a new coordinator is starting'],
  'changing-notes': [{ kind: 'changing', hasNotes: true }, SOME, 'being replaced', 'left its notes; a new coordinator is starting'],
  'changing-bare': [{ kind: 'changing', hasNotes: false }, SOME, 'being replaced', 'left no notes; a new coordinator is starting'],
  succeeding: [{ kind: 'succeeding' }, { restartAt: RESTART }, 'starting', 'new coordinator, no step taken yet'],
  'succeeding-notes': [{ kind: 'succeeding', hasNotes: true }, { restartAt: RESTART }, 'starting', "new coordinator, starts from the last one's notes"],
  'succeeding-bare': [{ kind: 'succeeding', hasNotes: false }, { restartAt: RESTART }, 'starting', 'starts from the board; the last one left no notes'],
  'returned-unreachable': [{ kind: 'returned', why: 'unreachable' }, SOME, 'unreachable', 'could not be reached; no longer has the run'],
  'returned-replaced': [{ kind: 'returned', why: 'replaced' }, SOME, 'replaced', 'replaced; no new coordinator has started'],
  'returned-unknown': [{ kind: 'returned', why: 'unknown' }, SOME, 'gone', 'no longer has the run; no reason was recorded'],
}

test('every state of the coordinator says its own words on its card and in the header', () => {
  expect(Object.keys(MESSAGES).sort()).toEqual(Object.keys(PHASE_VIEWS).sort())
  // Object.entries widens the keys to string: they are the table's own, a Phase each.
  for (const [phase, [state, room, word, detail]] of Object.entries(MESSAGES)) {
    expect(phaseOf(state, room)).toBe(phase as Phase)
    const card = coordinatorCard({ state, room })
    const said = textsOf(card).map(wordsOf)
    expect([phase, said]).toEqual([phase, expect.arrayContaining([`${word} · 340k tokens`, detail, '@coordinator  background agent · opus high', 'runs the team: briefs, checks, landing the work'])])
    // Beside whoever holds the role, its context against the size a fresh one takes over at.
    const isHeld = PHASE_VIEWS[phase as Phase].holder === 'coordinator' && room.held !== undefined
    const line = isHeld ? `${detail} · context ${compact(room.held ?? 0)} · restarts at ${compact(room.restartAt)}` : detail
    expect([wordsOf(holderLine({ state, room })), wordsOf(holderLine({ state, room }, TERMINAL))]).toEqual([line, line])
  }
})

test("the leader's card says who has the run and never speaks of posts, unread mail or the board's traffic", () => {
  const idle = 'you talk to it; the coordinator runs the team'
  const rows: readonly (readonly [Phase, string, string])[] = [
    ['unstarted', 'has the run', 'runs the team until a coordinator starts'],
    ['working', 'standing by', idle],
    ['handing-over', 'standing by', idle],
    ['changing', 'standing by', 'you talk to it; a new coordinator is taking over'],
    ['returned-unreachable', 'has the run', 'runs the team again until a new coordinator starts'],
    ['returned-replaced', 'has the run', 'runs the team again until a new coordinator starts'],
  ]
  for (const [phase, word, detail] of rows) {
    const [state, room] = MESSAGES[phase]
    const said = textsOf(leaderCard({ state, room })).map(wordsOf)
    expect([phase, said]).toEqual([phase, expect.arrayContaining(['Leader  this conversation', `${word} · 120k tokens`, detail, 'your words, budgets, approvals and the final report'])])
    for (const traffic of ['post', 'unread', '#']) expect(said.join('\n')).not.toContain(traffic)
  }
  expect(leaderRow('working', 'open', [], false).detail).toBe('the user talks to it; the coordinator runs the team')
})

test("what waits for the person outranks the leader's own state, and is asked only of the one who can answer", () => {
  const waits: readonly (readonly [LeadWait, string, string])[] = [
    ['budget', 'a token budget is spent: raise it to go on', 'a token budget is spent'],
    ['accept', 'the work is verified: /swarm-approve accept', 'the work is ready to accept'],
    ['close', 'the work is over: /swarm-approve close', 'the run is ready to close'],
    ['question', 'a question for you is on the board', 'a question for the user is on the board'],
  ]
  for (const [wait, here, away] of waits) {
    // A spent budget pauses the run: the reason is said, not the pause.
    expect(leaderRow('working', 'paused', [wait], true)).toMatchObject({ word: 'waiting for you', detail: here })
    expect(leaderRow('working', 'open', [wait], false)).toMatchObject({ word: 'waiting for the user', detail: away })
  }
  // The run back with the leader takes nothing from what is asked of the person.
  expect(leaderRow('returned-unreachable', 'open', ['question'], true).detail).toBe('a question for you is on the board')
  // A complete run is a closed one.
  expect(leaderRow('waiting', 'closed', ['complete'], true)).toMatchObject({ word: 'run closed', detail: 'the run is complete; the leader reports it in the chat' })
  expect(leaderRow('waiting', 'closed', ['complete'], false).detail).toBe('the run is complete')
  expect(leaderRow('working', 'open', ['accept', 'question', 'close'], true).detail).toBe('the work is verified: /swarm-approve accept · 2 more')
})

test('a paused run and a closed one are said as such, and a coordinator that lost the run still says so', () => {
  expect(coordinatorRow('working', 'paused')).toMatchObject({ word: 'paused', detail: 'paused with the run' })
  expect(coordinatorRow('returned-unreachable', 'paused')).toMatchObject({ word: 'unreachable' })
  expect(leaderRow('working', 'paused', [], true)).toMatchObject({ word: 'paused', detail: 'the run is paused' })
  expect(wordsOf(holderLine({ stage: 'paused' }))).toMatch(/^paused with the run · context/)
  for (const row of [coordinatorRow('working', 'closed'), leaderRow('unstarted', 'closed', ['close'], true)]) expect(row).toMatchObject({ word: 'run closed', detail: 'the run closed' })
  expect(holderLine({ stage: 'closed' })).toBe(undefined)
})

test('the attention items, the pause lines and the toasts of a run with a leader say who does what', () => {
  const items: readonly (readonly [string, string, string])[] = [
    ['lead-accept', 'READY FOR YOU', 'The work is verified and waits for your approval. Type /swarm-approve accept.'],
    ['lead-close', 'READY TO CLOSE', 'The work is over. Type /swarm-approve close to end the run, or ask for more in the chat.'],
    ['lead-question', 'QUESTION FOR YOU', '@parser asked the leader a question. Open the post to read it, then answer in the chat.'],
    ['lead-unreachable', 'COORDINATOR LOST', 'The coordinator could not be reached. The leader has the run again.'],
    ['lead-replaced', 'COORDINATOR REPLACED', 'The coordinator was replaced and no new one has started. The leader has the run again.'],
    ['lead-unknown', 'COORDINATOR GONE', 'The coordinator no longer has the run, and no reason was recorded. The leader has the run again.'],
  ]
  for (const [kind, label, sentence] of items) {
    expect([formatAttentionKind(kind), attentionSentence({ kind, member: 'parser', seq: 7, text: 'for the model' })]).toEqual([label, sentence])
  }
  // Each has words because the hooks raise it, and none has words for nothing: a complete run is a closed one, with no item.
  const run = { isClosed: false, readyToAccept: 'c1', policy: { accept: 'user', close: 'user' } as Policy, members: [],
    posts: [{ seq: 1, agent: 'parser', to: ['lead'], text: '', time: '', ask: true }, { seq: 2, agent: 'coordinator', to: ['lead'], text: '', time: '', ask: false, approval: { what: 'close', candidate: 'c1' } }] as Post[] }
  const raised = (['unreachable', 'replaced', 'unknown'] as const).flatMap(why => leadItems({ ...run, lead: { state: { kind: 'returned', why } } })).map(item => item.kind)
  expect([...new Set(raised)].sort()).toEqual(items.map(([kind]) => kind).sort())
  const milestones = { accepted: 'M1', next: 'M2', milestone: 'M1' }
  expect(pauseLine('boundary', milestones, true)).toBe('Milestone M1 landed. Say in the chat to start milestone M2; the leader passes it to the coordinator.')
  expect(pauseLine('boundary-compact', milestones, true)).toBe('Milestone M1 landed. Milestone M2 has not started yet.')
  expect(pauseLine('milestone-budget', milestones, true)).toBe('Milestone M1 spent its token budget. Type a new budget for it in the chat; the leader raises it and resumes.')
  expect(pauseLine('budget', {}, true)).toBe('The run spent its token budget. Press +500k & resume, or type a new total in the chat.')
  // Without the flag the lines are the ones a run without a leader always had.
  expect(pauseLine('milestone-budget', milestones)).toBe('Milestone M1 spent its token budget. Type a new budget for it in the chat; the coordinator raises it and resumes.')
})

test('with coordinator=session nothing new is drawn, on any surface, in any state', () => {
  const states = Object.values(MESSAGES).map(([state]) => state)
  for (const e of [DESKTOP, TERMINAL]) {
    for (const state of states) {
      expect([
        leaderCard({ mode: 'session', state, waits: ['accept'] }, e), coordinatorCard({ mode: 'session', state }, e),
      ]).toEqual([null, null])
    }
  }
})

test('the meter stands empty, part full, at the figure and past it', () => {
  const at = (held: number | undefined, columns = 60) => {
    const card = coordinatorCard({ room: { held, restartAt: RESTART }, columns })
    return { text: wordsOf(findKey(card, 'context-meter')), svg: sourceOf(card, meterWidth(columns)) }
  }
  // 120 wide: the used part's width is the ratio's.
  // The used part's rect and its width: '<rect x="0" y="0" width="60" height="6" rx="3" fill="var(--fill)"/>' → ("60"); the
  // track's, filled 'var(--track)', does not match.
  // https://regex101.com/?flavor=javascript&regex=%3Crect%20x%3D%220%22%20y%3D%220%22%20width%3D%22%28%5B%5Cd.%5D%2B%29%22%20height%3D%226%22%20rx%3D%223%22%20fill%3D%22var%5C%28--fill%5C%29%22&flags=g&testString=%3Crect%20x%3D%220%22%20y%3D%220%22%20width%3D%2260%22%20height%3D%226%22%20rx%3D%223%22%20fill%3D%22var%28--fill%29%22%2F%3E%0A%3Crect%20x%3D%220%22%20y%3D%220%22%20width%3D%22120%22%20height%3D%226%22%20rx%3D%223%22%20fill%3D%22var%28--track%29%22%2F%3E
  const filled = (svg: string) => /<rect x="0" y="0" width="([\d.]+)" height="6" rx="3" fill="var\(--fill\)"/.exec(svg)?.[1]
  expect([at(0).text, filled(at(0).svg)]).toEqual(['context 0 · restarts at 70k', undefined])
  expect([at(35_000).text, filled(at(35_000).svg)]).toEqual(['context 35k · restarts at 70k', '60'])
  expect([at(RESTART).text, filled(at(RESTART).svg)]).toEqual(['context 70k · restarts at 70k', '120'])
  // Past the figure the words say the true size while the bar stays inside its track, in the warning tone.
  expect([at(91_000).text, filled(at(91_000).svg)]).toEqual(['context 91k · restarts at 70k', '120'])
  const toneOf = (held: number) => textsOf(findKey(coordinatorCard({ room: { held, restartAt: RESTART } }), 'context-meter'))[0]?.props?.color
  expect([toneOf(69_999), toneOf(RESTART), toneOf(91_000)]).toEqual([undefined, 'warning', 'warning'])
  // A context the pane was not told is no zero: no bar at all.
  expect(at(undefined)).toEqual({ text: 'context not known yet', svg: '' })
  expect(at(42_000, 47).text).toBe('42k of 70k')
  expect(wordsOf(findKey(coordinatorCard({}, TERMINAL), 'context-meter'))).toBe('context 42k · restarts at 70k (60%)')
  // A coordinator that is not there holds none.
  for (const kind of ['unstarted', 'changing'] as const) expect(findKey(coordinatorCard({ state: { kind } }), 'context-meter')).toBe(undefined)
  expect(meterRatio({ held: 5, restartAt: 0 })).toBe(0)
})

test('a coordinator being succeeded empties its cell once, and the new one fills it once', () => {
  for (const [kind, half, start] of [['changing', 'leaving', 'transform:scale(1);opacity:1'], ['succeeding', 'arriving', 'transform:scale(0);opacity:0']] as const) {
    const still = successionMark(half)
    const first = successionMark(half, 0)
    expect(first).toContain(`.core{animation:sw-succeed ${SUCCESSION_MS}ms cubic-bezier(.4,0,.6,1) 0ms 1 both}@keyframes sw-succeed{from{${start}}}`)
    expect(first).toContain('<path class="core"')
    expect(successionMark(half, SUCCESSION_MS / 2)).toContain(`-${SUCCESSION_MS / 2}ms 1 both`)
    expect(successionMark(half, SUCCESSION_MS)).toBe(still)
    expect(still).not.toContain('animation')
    // The still cell is empty after the old one left and full once the new one came.
    expect(still.includes('class="core"')).toBe(half === 'arriving')
    const drawn = (since: number) => sourceOf(coordinatorCard({ state: { kind }, kind: { value: kind, from: 'handing-over', since } }), 12)
    expect([drawn(NOW), drawn(NOW - SUCCESSION_MS)]).toEqual([first, still])
  }
  // Left without a coordinator the cell is dashed, as a member not started is.
  expect(successionMark('leaving')).toContain('stroke-dasharray')
})

test('the meter fills from what it showed to what it shows, once', () => {
  const still = progressBar(.6, 'accent', false, 0, 120)
  const growing = (elapsed: number) => progressBar(.6, 'accent', false, 0, 120, false, { from: .3, elapsed })
  // The used part slides in from where it stood: a scale would stretch its comb and its round end on the way.
  expect(growing(0)).toContain(`.grow{animation:sw-grow ${GROW_MS}ms cubic-bezier(.4,0,.6,1) 0ms 1 both}@keyframes sw-grow{from{transform:translateX(-36px)}}`)
  expect(growing(0)).not.toContain('scaleX')
  // The part that is filled is the part that moves.
  expect(growing(0)).toContain('<g class="grow"><rect x="0" y="0" width="72"')
  expect(growing(GROW_MS / 2)).toContain(`-${GROW_MS / 2}ms 1 both`)
  expect(growing(GROW_MS)).toBe(still)
  expect(progressBar(.6, 'accent', false, 0, 120, false, { from: .6, elapsed: 0 })).toBe(still)
  const card = (since: number) => sourceOf(coordinatorCard({ held: { value: 42_000, from: 21_000, since } }), 120)
  expect([card(NOW), card(NOW - GROW_MS)]).toEqual([growing(0), still])
  // Past the figure the bar is full before and after: it does not move.
  expect(sourceOf(coordinatorCard({ room: { held: 91_000, restartAt: RESTART }, held: { value: 91_000, from: 80_000, since: NOW } }), 120)).not.toContain('animation')
})

test('a bar that falls slides back, and one that empties slides out and rests empty', () => {
  const falling = progressBar(.3, 'accent', false, 0, 120, false, { from: .6, elapsed: 0 })
  expect(falling).toContain('@keyframes sw-grow{from{transform:translateX(36px)}}')
  // Longer on the left by what it slides, so the track's start is never bare, with the comb where it will rest.
  expect(falling).toContain('<g class="grow"><rect x="-36" y="0" width="72"')
  expect(falling).toContain('M-32 0L-35 6')
  expect(falling).toContain('M8 0L5 6')
  const empty = progressBar(0, 'accent', false, 0, 120)
  const emptying = progressBar(0, 'accent', false, 0, 120, false, { from: .5, elapsed: 0 })
  expect(emptying).toContain('.grow{transform:translateX(-60px)}')
  expect(emptying).toContain('@keyframes sw-grow{from{transform:translateX(0px)}}')
  expect(emptying).toContain('<g class="grow"><rect x="0" y="0" width="60"')
  // With no motion wanted the emptied part stays out of the track.
  expect(emptying).toContain('@media(prefers-reduced-motion:reduce){.grow{animation:none}}')
  expect(progressBar(0, 'accent', false, 0, 120, false, { from: .5, elapsed: GROW_MS })).toBe(empty)
})

test('a move cut short is carried on from where it stood', () => {
  const rounded = (value: number): number => Math.round(value * 1e5) / 1e5
  // The values cubic-bezier(.4,0,.6,1) shows at a seventh, a quarter and a half of its time; the curve reads the same from both ends.
  expect([0, 100 / GROW_MS, .25, .5, 1, 2, NaN].map(t => rounded(easeInOutAt(t)))).toEqual([0, .04386, .13531, .5, 1, 1, 0])
  expect(rounded(easeInOutAt(.25) + easeInOutAt(.75))).toBe(1)

  const first = seenChange(seenChange(undefined, 21_000, 10), 42_000, 1000)
  expect(first).toEqual({ value: 42_000, from: 21_000, since: 1000, cut: undefined })
  expect(seenChange(first, 63_000, 1350)).toEqual({ value: 63_000, from: 42_000, since: 1350, cut: { from: 21_000, at: 350 } })

  // 21k to 42k of 70k was half way, at 31.5k, when 63k came: the bar goes on from 54 of 120, not from the 72 it never reached.
  const bar = (cut?: { from: number; at: number }) => sourceOf(coordinatorCard({ room: { held: 63_000, restartAt: RESTART }, held: { value: 63_000, from: 42_000, since: NOW, cut } }), 120)
  expect(bar({ from: 21_000, at: GROW_MS / 2 })).toContain('from{transform:translateX(-54px)}')
  expect(bar({ from: 21_000, at: GROW_MS })).toContain('from{transform:translateX(-36px)}')
  expect(bar()).toContain('from{transform:translateX(-36px)}')

  // The new coordinator arriving 200 ms into the old one's leaving starts 500 ms in: the core is as large in both.
  const mark = (cut?: { from: CoordinatorState['kind']; at: number }) =>
    sourceOf(coordinatorCard({ state: { kind: 'succeeding' }, kind: { value: 'succeeding', from: 'changing', since: NOW, cut } }), 12)
  expect(mark({ from: 'working', at: 200 })).toContain(`-${SUCCESSION_MS - 200}ms 1 both`)
  expect(mark({ from: 'working', at: SUCCESSION_MS })).toContain(' 0ms 1 both')
  expect(mark()).toContain(' 0ms 1 both')
})

test('a name keeps the default ink in the app and its hue in a terminal', () => {
  const title = (e: AnyRenderEvent) => allOf(coordinatorCard({}, e)).find(one => one.type === 'Text' && wordsOf(one) === '@coordinator')
  expect(title(DESKTOP)?.props?.color).toBeUndefined()
  expect(title(TERMINAL)?.props?.color).toBe('claude')
  expect([nameInk('desktop', 'merged'), nameInk('mobile', 'claude'), nameInk('terminal', 'merged')]).toEqual([undefined, undefined, 'merged'])
})

test("a bar's warning is a colour of its own", () => {
  const fillOf = (tone: 'accent' | 'warning' | 'error') => /--fill:(#[0-9a-f]{6})/.exec(progressBar(.8, tone))?.[1]
  expect(fillOf('warning')).toBe('#b84a12')
  expect(new Set([fillOf('accent'), fillOf('warning'), fillOf('error')]).size).toBe(3)
  expect(progressBar(.8, 'warning')).toContain('#fa8f45')
})

test('a change is one the pane saw: a first sight and an unchanged value never move', () => {
  const first = seenChange(undefined, 'coordinator', 10)
  expect(first).toEqual({ value: 'coordinator' })
  expect(seenChange(first, 'coordinator', 20)).toBe(first)
  const changed = seenChange(first, 'leader', 30)
  expect(changed).toEqual({ value: 'leader', from: 'coordinator', since: 30, cut: undefined })
  expect(seenChange(changed, 'leader', 40)).toBe(changed)
  expect(holderOf({ kind: 'changing' }, SOME)).toBe('between')
})

// A column is 8.77px and a caption character about .8 of one, as `view.tsx` and the members tab reckon them.
const COLUMN_PX = 8.77
const CAPTION = .8
test('every line fits its row at every width: words wrap or are cut only where nothing is lost', () => {
  const longest = Object.values(MESSAGES)
  for (const columns of WIDTHS) {
    // The card's border and padding, a column each side of each, and the slack the budget bar's row leaves.
    const inner = columns - 5
    const meter = findKey(coordinatorCard({ columns, room: { held: 142_000, restartAt: RESTART } }), 'context-meter') as Drawn
    const taken = meterWidth(columns) / COLUMN_PX + .5 + CAPTION * visualWidth(meterText({ held: 142_000, restartAt: RESTART }, columns))
    // On one line from 27 columns up; under that the words go beneath the bar, whole.
    expect([columns, taken <= inner]).toEqual([columns, columns >= 27])
    expect(meter.props?.flexWrap).toBe('wrap')
    for (const [state, room, , detail] of longest) {
      const card = coordinatorCard({ columns, state, room })
      expect(textsOf(card).find(text => wordsOf(text) === detail)?.props?.wrap).toBe('wrap')
      expect(textsOf(holderLine({ state, room }, DESKTOP, columns))[0]?.props?.wrap).toBe('wrap')
      // From 60 columns a card's line is one row, so both cards are a member card's height.
      if (columns >= 60) expect(estimateRows(detail, Math.floor((inner - 2) / CAPTION))).toBe(1)
    }
  }
})

const LAYOUT_PROPS = ['flexDirection', 'gap', 'borderStyle', 'borderDimColor', 'hover', 'paddingX', 'paddingY', 'minWidth'] as const
test("both cards share the member card's frame, bee and columns, and their icons stand in one column", async (engine, on) => {
  demoPane(on, () => BOARD, () => ROSTER)
  on('agent.list', () => ({ value: [] }))
  const clock = mock.clock(on)
  await engine.session.start({ cwd: '/project', surface: 'desktop', isInteractive: true })
  await clock.advance(2000)
  const ui = await engine.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'tab-members' })
  const member = await ui.find({ key: 'parser' })
  const bee = await ui.find({ key: 'bee-parser' })
  // A drawing and the kit's own node are both an element's name, props and children, which is all a Drawn is.
  const pick = (node: Drawn | undefined, keys: readonly string[]) => Object.fromEntries(keys.map(key => [key, node?.props?.[key]]))
  expect([member?.type, bee?.type]).toEqual(['Box', 'Box'])
  for (const [card, name] of [[leaderCard(), 'leader'], [coordinatorCard(), 'coordinator']] as const) {
    expect(pick(card as Drawn, LAYOUT_PROPS)).toEqual(pick(member as Drawn, LAYOUT_PROPS))
    const beeProps = ['flexShrink', 'paddingRight', 'minWidth', 'minHeight']
    expect(pick(findKey(card, `bee-${name}`) as Drawn, beeProps)).toEqual(pick(bee as Drawn, beeProps))
    // The status mark and the line's icon: one size and one gap, so the words beside them start in one column.
    const rows = allOf(card).filter(one => one.props?.columnGap === 'xs' && allOf(one).some(inner => inner.type === 'Svg' && inner.props?.width === 12))
    expect(rows.map(row => allOf(row).find(inner => inner.type === 'Svg')?.props?.width)).toEqual([12, 12])
  }
  await ui.unmount()
})

// The kit keeps an element's `hover` beside its props, and shows none of a mounted pane's: only a card drawn here tells.
test('a card brightens under the pointer only where a press opens it', () => {
  const goal = { state: 'todo', owners: [], seq: 0, why: '' } as const
  const goals = { registered: true, left: {}, items: [
    { ...goal, id: 'parser', label: 'Dates parse', parts: [{ ...goal, id: 'parser.iso', label: 'ISO dates' }] },
    { ...goal, id: 'push', label: 'Pushed to the PR', parts: [] }] }
  const view = GoalsView($, DESKTOP, { goals, isUnavailable: false, columns: 60, onOpenPost: async () => undefined, isOpen: () => false, onToggle: () => undefined })
  const lit = allOf([leaderCard(), coordinatorCard(), view]).filter(one => 'hover' in one && one.hover)
  expect(lit.map(one => one.props?.key)).toEqual(['goal-parser'])
})

test('a milestone whose landed commit is no text is drawn, not thrown on', () => {
  const milestones = [{ name: 'm1', scope: '', stage: 'accepted', landed: 123 }] as unknown as NonNullable<Swarm['milestones']>
  expect(wordsOf(MilestoneLine($, DESKTOP, { milestones, mode: 'list' }))).toBe('✓ m1 landed 123')
})

test('no card shows an internal word or a missing value, at any width or stage, and a terminal is given no image', () => {
  const stages: readonly RunStage[] = ['open', 'paused', 'closed']
  for (const e of [DESKTOP, TERMINAL]) {
    for (const stage of stages) {
      // One width on each side of the compact layout: the words change nowhere else.
      for (const columns of [27, 60]) {
        for (const [state, room] of Object.values(MESSAGES)) {
          const drawn = [leaderCard({ state, room, stage, columns, stackIdentity: columns < 42 }, e), coordinatorCard({ state, room, stage, columns, stackIdentity: columns < 42 }, e)]
          for (const word of ['undefined', 'NaN', 'lease', 'revoked', 'agentId']) expect(wordsOf(drawn)).not.toContain(word)
          if (e === TERMINAL) expect(allOf(drawn).some(one => one.type === 'Svg')).toBe(false)
        }
      }
    }
  }
})
