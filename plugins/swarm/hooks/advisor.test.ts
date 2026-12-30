import { expect, test } from 'claude-code/testing'

import { advisorAtTurnStart, advisorCap, carriedAdvisor, filterAdvisor, keepSpared, keptAdvisor, memberRules, pinnedRequest, releasesPin, requestAdvisor, samePin } from './advisor'
import { COORDINATOR_TYPE } from './lease'
import { LATEST } from './models'

// The advisor pin of Phase 1 of the context-bounds plan, as the request handler combines it: `requestAdvisor` is the one
// function the handler asks which pin a request carries, and these are the four ways the pin lives and ends. Its helpers
// are covered by `units.test.ts`; the handler itself cannot be reached from a test, which is why the decision moved
// here. Seen 2026-12-19: a typed `/swarm:swarm` raised `command.run` (which pinned) and `turn.start` (which released)
// before the turn that bound its run, so the pin lasted no request at all and a mid-turn `bind` flipped the advisor —
// the cache rewrite the pin exists to stop.
const FABLE = LATEST.fable!
const OPUS = LATEST.opus!
const adviser = (advisor: string) =>
  JSON.stringify({ model: 'claude-sonnet-5-6', tools: [{ name: 'advisor', model: advisor }], messages: [{ role: 'user', content: 'go' }] })
const advisorOf = (sent: string) => (JSON.parse(sent) as { tools?: { name?: string; model?: string }[] }).tools?.[0]

test('a coordinator request carries the pin and a member request never does', () => {
  expect(requestAdvisor(undefined, OPUS)).toBe(OPUS)
  // A member reads the roster's limits live: the coordinator's pin says nothing about a member's own advisor.
  expect(requestAdvisor('agent-7', OPUS)).toBeUndefined()
  expect(requestAdvisor(undefined, undefined)).toBeUndefined()
})

test('the pin is carried into both requests that read no run at all, before the first bind and after the close', () => {
  // The two early returns of the handler: no run folder, and a roster that says the run is closed.
  expect(advisorOf(pinnedRequest(requestAdvisor(undefined, OPUS), adviser(FABLE)))?.model).toBe(OPUS)
  // A member request goes out as the host wrote it, with no pin applied at all.
  expect(pinnedRequest(requestAdvisor('agent-7', OPUS), adviser(FABLE))).toBe(adviser(FABLE))
})

test('a turn start with no run to read keeps the pin, and an open run speaks in its place', () => {
  // The typed-command order: the entry point pinned, `turn.start` runs before the turn binds anything.
  expect(advisorAtTurnStart(OPUS, undefined, false)).toBe(OPUS)
  // An open run's preference is the boundary's own word: a non-bar `advisor=fable` promotes here and nowhere else.
  expect(advisorAtTurnStart(OPUS, {}, false)).toBe(OPUS)
  expect(advisorAtTurnStart(OPUS, { limits: { advisor: 'fable' } }, false)).toBe(FABLE)
  expect(advisorAtTurnStart(OPUS, { limits: { fable: 'none' } }, false)).toBe(OPUS)
  // A conversation that never pinned starts none.
  expect(advisorAtTurnStart(undefined, {}, false)).toBeUndefined()
})

test('only a release drops the pin at a turn start, and an open run outranks it', () => {
  // A turn that ended with no run bound, or a run let go: the pin its turns carried goes here.
  expect(advisorAtTurnStart(OPUS, undefined, true)).toBeUndefined()
  // A run this conversation drives and reads speaks although the flag was raised: its own preference is where its
  // turns start, and it keeps a pin live so a mid-turn limit still cannot swap the advisor.
  expect(advisorAtTurnStart(OPUS, {}, true)).toBe(OPUS)
  expect(advisorAtTurnStart(OPUS, { limits: { advisor: 'fable' } }, true)).toBe(FABLE)
  // The two-argument call is the unconditional release the helper had before the flag existed.
  expect(advisorAtTurnStart(OPUS, undefined)).toBeUndefined()
})

test('a request keeps a pin its run cannot speak for, and reads the run only without one', () => {
  // A closed run leaves no limits to read, so the pin carries the request: `carriedAdvisor(pin, limits)`.
  expect(carriedAdvisor(requestAdvisor(undefined, OPUS), { fable: 'none' })).toBe(OPUS)
  expect(carriedAdvisor(requestAdvisor(undefined, undefined), { advisor: 'fable' })).toBe(FABLE)
})

test('fable=none after a pinned Fable moves the advisor to Opus instead of taking the tool away for the turn', () => {
  // The pin is Fable, the bar is set mid-turn: the turn keeps an advisor, and it is the newest Opus the run leaves open.
  expect(advisorOf(filterAdvisor(adviser(FABLE), ['fable'], FABLE))?.model).toBe(OPUS)
  // The bar itself holds: an Opus the run also bars takes the tool away.
  expect(advisorOf(filterAdvisor(adviser(FABLE), ['fable', 'opus'], FABLE))).toBeUndefined()
  // advisor=off bars every family, and the run's own word outranks the pin.
  expect(advisorOf(filterAdvisor(adviser(FABLE), Object.keys(LATEST), FABLE))).toBeUndefined()
  // A Fable the host never offered still reads as Opus, as before.
  expect(advisorOf(filterAdvisor(adviser(OPUS), [], FABLE))?.model).toBe(OPUS)
  // What the request is told the advisor answered on is the model actually written, not the pin asked for.
  const told: string[] = []
  filterAdvisor(adviser(FABLE), ['fable'], FABLE, undefined, undefined, model => { told.push(model) })
  expect(told).toEqual([OPUS])
})

test('a completion that awaited across a newer /swarm:swarm leaves its pin alone', () => {
  // The turn's own pin generation with no run bound: the next turn start drops it.
  expect(releasesPin('', 4, 4)).toBe(true)
  // A `/swarm:swarm` typed while that completion read its roster pinned again: the newer pin is that turn's to end.
  expect(releasesPin('', 4, 5)).toBe(false)
  // A turn that ends with a run still bound releases nothing: the run speaks for itself at the boundary.
  expect(releasesPin('/project/.swarm/demo-20261116-101010', 4, 4)).toBe(false)
  // The stale load's release reads the same generation: a kill, a /clear or a newer pin moved past it, and it stays.
  expect(samePin(4, 4)).toBe(true)
  expect(samePin(4, 5)).toBe(false)
})

test('a member\'s requests carry the advisor calls it may make, a tighter cap of the host\'s kept', () => {
  const uses = (sent: string) => (JSON.parse(sent) as { tools: { max_uses?: number }[] }).tools[0]?.max_uses
  const capped = (body: string, calls?: number) => filterAdvisor(body, [], undefined, undefined, undefined, undefined, calls)
  expect(uses(capped(adviser(OPUS), 2))).toBe(2)
  expect(capped(adviser(OPUS))).toBe(adviser(OPUS))
  const hosted = (max_uses: number) => JSON.stringify({ tools: [{ name: 'advisor', model: OPUS, max_uses }], messages: [] })
  expect([uses(capped(hosted(1), 2)), uses(capped(hosted(5), 2))]).toEqual([1, 2])
  // One the host declares later, inside the transcript, is held to the same.
  const added = JSON.stringify({ messages: [{ role: 'system', content: [{ type: 'tool_addition', tool: { type: 'tool_definition', definition: { name: 'advisor', model: OPUS } } }] }] })
  expect(capped(added, 2)).toContain('"max_uses":2')
})

test('a member keeps the cap it started with: a limit set later would rewrite its cache', () => {
  const limits = { advisor_calls: '5' }
  expect(advisorCap({ id: 'a1', advisor_calls: 2 }, limits)).toBe(2)
  expect(advisorCap({ id: 'a1' }, limits)).toBeUndefined()  // it started with none
  expect([advisorCap({}, limits), advisorCap(undefined, limits)]).toEqual([5, 5])  // its address is not on the board yet
  expect([advisorCap(undefined, {}), advisorCap(undefined, { advisor_calls: 'many' }), advisorCap(undefined, undefined)]).toEqual([undefined, undefined, undefined])
})

const SONNET = LATEST.sonnet!
const asked = (over: Partial<Parameters<typeof memberRules>[0]> = {}) =>
  memberRules({ name: 'core', type: 'swarm:worker', member: { role: 'worker', id: 'a1', last_read_seq: 1 }, limits: {}, isSent: false, ...over })
const SMALL = { role: 'worker', id: 'a1', last_read_seq: 1, size: 's' }
const offering = (messages: unknown[] = [{ role: 'user', content: 'go' }], model = SONNET, advisor: Record<string, unknown> = { name: 'advisor', type: 'advisor_20260301', model: OPUS }) =>
  JSON.stringify({ model, tools: [{ name: 'Read' }, advisor], messages })
/** What a member's request carries of the advisor, filtered as the handler does, and why it goes without one. */
const carried = (body: string, rules = asked()) => {
  let dropped: string | undefined
  const sent = filterAdvisor(body, [], OPUS, undefined, undefined, undefined, rules?.maxUses, rules, why => { dropped = why })
  const tools = (JSON.parse(sent) as { tools: { name: string; model?: string; max_uses?: number }[] }).tools
  return { sent, dropped, advisor: tools.find(tool => tool.name === 'advisor') }
}

test('a member may call the advisor once a turn with no limit set, and the coordinator as often as it likes in either mode', () => {
  expect(carried(offering()).advisor?.max_uses).toBe(1)
  // before the board has its address the rules are the same, or its second request would edit its tools
  expect(asked({ member: undefined })?.maxUses).toBe(1)
  expect(asked({ limits: { advisor_calls: '3' }, member: { last_read_seq: 0 } })?.maxUses).toBe(3)
  // a member that started with no limit keeps the default when one is set later
  expect(asked({ limits: { advisor_calls: '3' } })?.maxUses).toBe(1)
  // the conversation has no rules at all (no agent id), and an agent that coordinates is known by its name, or by its type while it starts
  expect(asked({ name: 'coordinator' })).toBeUndefined()
  expect(asked({ name: '', type: COORDINATOR_TYPE, member: undefined })).toBeUndefined()
  expect(asked({ name: '', type: undefined, member: undefined })).toBeUndefined()
  expect(filterAdvisor(offering(), [], OPUS)).toBe(offering())
})

test('the rules alone take a request past the early return', () => {
  const sent = filterAdvisor(offering(), [], undefined, undefined, undefined, undefined, undefined, asked({ member: SMALL }))
  expect(sent).not.toContain('advisor')
})

test('a member as strong as the advisor goes without one, by the model its request names', () => {
  expect(carried(offering(undefined, OPUS)).advisor).toBeUndefined()
  expect(carried(offering(undefined, FABLE)).advisor).toBeUndefined()
  expect(carried(offering(undefined, SONNET)).advisor?.model).toBe(OPUS)
  // the advisor is judged as it goes out: a Fable the pin moves to Opus is an Opus
  expect(carried(offering(undefined, OPUS, { name: 'advisor', model: FABLE })).advisor).toBeUndefined()
  // a model of no known family ranks nowhere
  expect(carried(offering(undefined, 'house-model')).advisor?.model).toBe(OPUS)
})

test('a small or low-effort piece goes without an advisor, as its first request settled it', () => {
  expect(carried(offering(), asked({ member: SMALL })).advisor).toBeUndefined()
  expect(carried(offering(), asked({ member: { role: 'worker', last_read_seq: 1, effort: 'low' } })).advisor).toBeUndefined()
  // a size changed since would edit the tools of a conversation under way, in either direction
  expect(asked({ member: SMALL, isSpared: false })?.isSpared).toBe(false)
  expect(asked({ isSpared: true })?.isSpared).toBe(true)
})

test('no later declaration brings back an advisor the member goes without, nor is one reported', () => {
  const definition = { name: 'advisor', type: 'advisor_20260301', model: OPUS }
  const added = { role: 'system', content: [{ type: 'tool_addition', tool: { type: 'tool_definition', definition } }] }
  const named = { role: 'system', content: [{ type: 'tool_addition', tool: { type: 'tool_reference', name: 'advisor' } }] }
  const go = { role: 'user', content: 'go' }
  for (const [model, rules] of [[SONNET, asked({ member: SMALL })], [OPUS, asked()]] as const) {
    const told: string[] = []
    const sent = filterAdvisor(offering([go, added, named], model), [], OPUS, undefined, undefined, one => { told.push(one) }, 1, rules)
    expect(JSON.parse(sent)).toEqual({ model, tools: [{ name: 'Read' }], messages: [go] })
    expect(told).toEqual([])
  }
})

test('a conversation that was sent with the advisor keeps it: no size, model or message of its newest request takes it away', () => {
  // Seen 2026-12-28: a member that held 130k and read as cold lost it on a request that carried its newest message alone
  // (`thread: continue`), where the thinking under the tools does not show; its next whole request was written again.
  const seen = asked({ isSent: true })
  const sent = [
    offering([{ role: 'assistant', content: [{ type: 'thinking' }] }]),
    JSON.stringify({ model: SONNET, thread: { type: 'continue' }, messages: [{ role: 'user', content: [{ type: 'tool_result', content: 'ok' }] }] }),
    offering([{ role: 'user', content: 'a wake' }]),
  ].map(body => {
    let dropped: string | undefined
    const request = JSON.parse(filterAdvisor(body, [], OPUS, undefined, undefined, undefined, 1, seen, why => { dropped = why })) as { tools?: { name: string }[] }
    return [request.tools?.some(tool => tool.name === 'advisor'), dropped]
  })
  expect(sent).toEqual([[true, undefined], [undefined, undefined], [true, undefined]])
  // Nor does a size that is set only now, or a model that reaches the advisor's.
  expect(carried(offering(), asked({ member: SMALL, isSent: true }))).toMatchObject({ dropped: undefined, advisor: { max_uses: 1 } })
  // What is kept over a reload of the hooks says so too.
  expect(asked({ member: SMALL, isSent: true })?.isSpared).toBe(false)
  expect(carried(offering(undefined, OPUS), seen)).toMatchObject({ dropped: undefined, advisor: { model: OPUS } })
})

test('a member that goes without the advisor it was offered says why', () => {
  expect(carried(offering(), asked({ member: SMALL })).dropped).toBe('a small or low-effort piece')
  expect(carried(offering(undefined, OPUS)).dropped).toBe('no stronger than the member\'s own model')
  // a bar of the user's holds whatever was sent before
  let dropped: string | undefined
  expect(filterAdvisor(offering(), ['opus'], undefined, undefined, undefined, undefined, 1, asked({ isSent: true }), why => { dropped = why })).not.toContain('advisor')
  expect(dropped).toBe('barred by the run\'s limits')
  expect(carried(offering()).dropped).toBeUndefined()
  // a request that was offered none loses none
  expect(carried(JSON.stringify({ model: SONNET, tools: [], messages: [] }), asked({ member: SMALL })).dropped).toBeUndefined()
})

test('two members settled at once are both kept, and a store that fails holds up no later one', async () => {
  let saved: unknown
  let isFailing = false
  const store = {
    get: async () => { await Promise.resolve(); if (isFailing) throw new Error('no store'); return saved },
    set: async (_: string, value: unknown) => { await Promise.resolve(); saved = value },
  }
  await Promise.all([keepSpared(store, 'run\na', true), keepSpared(store, 'run\nb', false)])
  expect(saved).toEqual({ 'run\na': true, 'run\nb': false })
  isFailing = true
  await keepSpared(store, 'run\nc', true)
  isFailing = false
  await keepSpared(store, 'run\nd', true)
  expect(saved).toEqual({ 'run\na': true, 'run\nb': false, 'run\nd': true })
})

test('that a request carried the advisor is kept over a reload, where the member\'s model has since reached the advisor\'s', async () => {
  let saved: unknown
  const store = { get: async () => { await Promise.resolve(); return saved }, set: async (_: string, value: unknown) => { await Promise.resolve(); saved = value } }
  await Promise.all([keepSpared(store, 'run\na', false), keepSpared(store, 'run\na', 'sent'), keepSpared(store, 'run\nb', false)])
  expect(keptAdvisor(saved, 'run\na')).toBe('sent')
  expect(carried(offering(undefined, OPUS), asked({ isSent: keptAdvisor(saved, 'run\na') === 'sent' }))).toMatchObject({ dropped: undefined, advisor: { model: OPUS } })
  expect(keptAdvisor(saved, 'run\nb')).toBe(false)
  for (const broken of [undefined, null, 'sent', { 'run\na': 'yes' }]) expect(keptAdvisor(broken, 'run\na')).toBeUndefined()
})

test('an advisor the conversation has called is never dropped from it', () => {
  const inside = (block: unknown) => offering([{ role: 'assistant', content: [{ type: 'text', text: 'on it' }, block] }])
  const traces = {
    call: { type: 'server_tool_use', name: 'advisor', input: {} },
    answer: { type: 'advisor_tool_result', content: { type: 'advisor_result', text: 'x' } },
    refusal: { type: 'advisor_tool_result', content: { type: 'advisor_tool_result_error', error_code: 'max_uses_exceeded' } },
    nested: { type: 'tool_result', content: [{ type: 'group', content: { type: 'advisor' } }] },
  }
  // A call may still be open: without its tool the API refuses the request.
  for (const [name, block] of Object.entries(traces)) expect([name, carried(inside(block), asked({ member: SMALL })).advisor?.max_uses]).toEqual([name, 1])
})

test('a refused call past the cap leaves the member\'s next request as it was', () => {
  const history = [{ role: 'assistant', content: [{ type: 'server_tool_use', name: 'advisor' },
    { type: 'advisor_tool_result', content: { type: 'advisor_tool_result_error', error_code: 'max_uses_exceeded' } }] }]
  expect((JSON.parse(carried(offering(history)).sent) as { messages: unknown }).messages).toEqual(history)
})
