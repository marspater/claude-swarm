// For the tests that hold a reader to a time: how much slower than a quiet machine this one runs now, read off a fixed loop.

// How long the loop runs, how many turns it takes between two looks at the clock, and how many it gets through on a
// quiet machine in that time.
const WINDOW_MS = 100
const BATCH = 10_000
const QUIET_TURNS = 40_000_000
const SPIN_STEP = 7

/** The loop's turns in WINDOW_MS, as this machine runs now. */
export function turnsNow(): number {
  const at = performance.now()
  let turns = 0
  let sum = 0
  while (performance.now() - at < WINDOW_MS) {
    for (let turn = 0; turn < BATCH; turn++) sum += turn % SPIN_STEP
    turns += BATCH
  }
  return sum ? turns : BATCH
}

/**
 * Whether work that took TOOK ms kept to LIMIT ms, as this machine runs now: other test files and other sessions share
 * its cores, and a reader that grew to the square of its input is slower by far more than they make it. The machine is
 * timed only when the plain limit was missed. The plugin's own test runner turns the loop many times slower than it
 * reads text, so there the limit is a loose one: `bun test`, which the checker runs too, holds the close one.
 */
export const withinLimit = (took: number, limit: number): boolean => took < limit || took < limit * Math.max(1, QUIET_TURNS / turnsNow())
