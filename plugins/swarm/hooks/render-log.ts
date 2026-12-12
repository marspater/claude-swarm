// What the pane draws, and why: one line a second into the run's events.jsonl (`render`), so a recording can be read
// against the number of draws instead of guessed at. Kept out of `register.tsx` so both it and `view.tsx` (whose
// pills are most presses) feed one bucket; it holds no host atom.
export const RENDER_CAUSES = ['poll', 'press', 'clock', 'other'] as const
export type RenderCause = (typeof RENDER_CAUSES)[number]
export type RenderTally = { readonly renders: number; readonly causes: Partial<Record<RenderCause, number>> }

const SECOND_MS = 1000
let cause: RenderCause = 'other'
let bucket: { renders: number; causes: Partial<Record<RenderCause, number>>; since: number } = { renders: 0, causes: {}, since: 0 }

/** The cause of the draws that follow: a poll that found something, a press, a clock tick. */
export function noteRenderCause(next: RenderCause): void {
  cause = next
}

/** One draw at NOW: the second's tally once its second is up, and nothing before that. */
export function countRender(now: number): RenderTally | undefined {
  bucket.renders += 1
  bucket.causes[cause] = (bucket.causes[cause] ?? 0) + 1
  cause = 'other'
  if (bucket.since === 0) bucket.since = now
  if (now - bucket.since < SECOND_MS) return undefined
  const done: RenderTally = { renders: bucket.renders, causes: bucket.causes }
  bucket = { renders: 0, causes: {}, since: now }
  return done
}

/** A run the pane stops showing starts its count again: the lines belong to the run they were drawn for. */
export function forgetRenders(): void {
  bucket = { renders: 0, causes: {}, since: 0 }
  cause = 'other'
}
