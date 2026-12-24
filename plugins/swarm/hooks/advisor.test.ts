import { expect, test } from 'claude-code/testing'

import { advisorAtTurnStart, advisorCap, carriedAdvisor, filterAdvisor, pinnedRequest, releasesPin, requestAdvisor, samePin } from './advisor'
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
