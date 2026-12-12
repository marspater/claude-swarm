// Whether two pane snapshots draw the same thing. The pane is drawn from the snapshot's own structure, so a poll that
// derived another object of equal content has nothing to draw: writing it redraws the whole pane, and the desktop makes
// every image on it anew, which is what moves the scroll. Keys are compared as a set, never in order: the host stores an
// atom by its shape and reads it back in that order, so a key-by-key `JSON.stringify` never compares equal.
export function sameSnapshot(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null) return false
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b)) return false
    return a.length === b.length && a.every((item, index) => sameSnapshot(item, b[index]))
  }
  const left: Record<string, unknown> = a as Record<string, unknown>
  const right: Record<string, unknown> = b as Record<string, unknown>
  for (const key of new Set([...Object.keys(left), ...Object.keys(right)])) {
    if (!sameSnapshot(left[key], right[key])) return false
  }
  return true
}
