// What the pane draws, and why: one line a second into the run's events.jsonl (`render`), so a recording can be read
// against the number of draws instead of guessed at. Kept out of `register.tsx` so both it and `view.tsx` (whose
// pills are most presses) feed one bucket; it holds no host atom.
import type { UiFocusInput, UiScrollInput } from 'claude-code'

// `scroll` is a draw the host asked for as the pane's window moved a row, answered with the tree as last built.
export const RENDER_CAUSES = ['poll', 'press', 'clock', 'scroll', 'other'] as const
export type RenderCause = (typeof RENDER_CAUSES)[number]
// One table of names for what asked for a draw: `causes` says whether a poll, a press or a clock asked, which cannot
// tell a settle's fallback from a diff landing. A draw names the site that asked for it, so a burst on a recording is
// read against that site rather than guessed at.
export const INVALIDATE_SITES = ['settle', 'age', 'talk', 'browse', 'edges', 'diff', 'export', 'band', 'open', 'close', 'pages', 'history', 'routes', 'theme', 'title', 'details', 'goals', 'status', 'scroll'] as const
export type InvalidateSite = (typeof INVALIDATE_SITES)[number]
export type RenderTally = {
  readonly renders: number
  readonly causes: Partial<Record<RenderCause, number>>
  /** The site that asked for the last draw counted, when one asked under a name. */
  readonly why?: InvalidateSite
  /** The longest a tab's press waited for the tab's first draw, in ms, when a tab was pressed. */
  readonly pressMs?: number
}
/**
 * A move of the pane's window as the host told of it, before it was made: how many of the line's draws stood before it,
 * the row asked for, the rows it moves by, the rows the tree has, the rows the window shows, who moves it, and the
 * window's row under the pointer when a wheel moved it; WHO ends in `refused` where Swarm left the window where it was. Short, for a line past 4,000 characters is cut.
 */
export type MoveEntry = readonly [after: number, offset: number, by: number, contentRows: number, bodyRows: number, who: string, pointerRow?: number]
/** The focus ring moving onto the element of a key, or onto one of the host's own (''): the one element the host says it holds. */
export type RingEntry = readonly [after: number, ring: 'ring', key: string, who: string]

const whoOf = (origin: UiScrollInput['origin'] | UiFocusInput['origin']): string => origin.kind === 'plugin' ? `plugin ${origin.name}` : origin.kind

/** What the log keeps of the scroll event E, after AFTER draws. */
export function moveEntry(after: number, e: Pick<UiScrollInput, 'offset' | 'by' | 'contentRows' | 'bodyRows' | 'origin' | 'pointer'>, isRefused = false): MoveEntry {
  const entry = [after, e.offset, e.by, e.contentRows, e.bodyRows, `${whoOf(e.origin)}${isRefused ? ' refused' : ''}`] as const
  return e.pointer ? [...entry, e.pointer.row] : entry
}

/** What the log keeps of the focus event E, after AFTER draws. */
export function ringEntry(after: number, e: Pick<UiFocusInput, 'element' | 'origin'>): RingEntry {
  return [after, 'ring', e.element ?? '', whoOf(e.origin)]
}

// Measured by the draws of a run of 2026-12-28 whose window flipped: of its one-row ways back, 271 came within 145 ms
// (median 27) and the next after 502. A wheel turned back by hand sooner than this stays put until this long after the
// last move that went on.
export const FLIP_MS = 150
/** The person's last move of the window that went on: the row it left, and when; and the last one refused since. */
export interface LastMove {
  readonly left: number
  readonly leftAt: number
  readonly refused?: { readonly by: number; readonly at: number }
}
/**
 * Whether the move E at NOW is a window flipping between two rows by itself, seen live at every frame: a step of one row
 * back to the row just left. The step that answers a refused one is refused with it: a source that goes one up and one
 * down whatever row the window is at would otherwise pass every second step, and the window run off that way.
 */
export function isFlip(last: LastMove | undefined, e: Pick<UiScrollInput, 'offset' | 'by' | 'origin'>, now: number): boolean {
  if (!last || e.origin.kind !== 'person' || Math.abs(e.by) !== 1) return false
  const isReturn = e.offset === last.left && now - last.leftAt < FLIP_MS
  const isAnswer = last.refused?.by === -e.by && now - last.refused.at < FLIP_MS
  return isReturn || isAnswer
}

// The host surface an invalidate needs: `$.ui.invalidate` and nothing else.
type Rerenderable = { readonly ui: { invalidate(event: 'ui.render'): void } }

const SECOND_MS = 1000
let cause: RenderCause = 'other'
let why: InvalidateSite | undefined
let bucket: { renders: number; causes: Partial<Record<RenderCause, number>>; why?: InvalidateSite; pressMs?: number; since: number } =
  { renders: 0, causes: {}, since: 0 }

/** A pressed tab drawn MS after its press: the next render line carries the longest such wait of its second. */
export function notePressToDraw(ms: number): void {
  if (Number.isFinite(ms)) bucket.pressMs = Math.max(bucket.pressMs ?? 0, Math.max(0, Math.round(ms)))
}

/** The cause of the draws that follow: a poll that found something, a press, a clock tick. */
export function noteRenderCause(next: RenderCause): void {
  cause = next
}

/** Whether the draw now asked for is one nothing of Swarm asked for: no poll, press or clock noted it, and no site named it. */
export function isUnasked(): boolean {
  return cause === 'other' && why === undefined
}

/** The pane drawn again, under the name of the site that asked: the next render line carries it. */
export function invalidateRender($: Rerenderable, site: InvalidateSite): void {
  why = site
  $.ui.invalidate('ui.render')
}

/** One draw at NOW: the second's tally once its second is up, and nothing before that. */
export function countRender(now: number): RenderTally | undefined {
  bucket.renders += 1
  bucket.causes[cause] = (bucket.causes[cause] ?? 0) + 1
  cause = 'other'
  if (why !== undefined) {
    bucket.why = why
    why = undefined
  }
  if (bucket.since === 0) bucket.since = now
  if (now - bucket.since < SECOND_MS) return undefined
  const done: RenderTally = { renders: bucket.renders, causes: bucket.causes, ...(bucket.why ? { why: bucket.why } : {}), ...(bucket.pressMs === undefined ? {} : { pressMs: bucket.pressMs }) }
  bucket = { renders: 0, causes: {}, since: now }
  return done
}

/** A run the pane stops showing starts its count again: the lines belong to the run they were drawn for. */
export function forgetRenders(): void {
  bucket = { renders: 0, causes: {}, since: 0 }
  cause = 'other'
  why = undefined
}
