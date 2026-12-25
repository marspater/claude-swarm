export const easeInOut = 'cubic-bezier(.4,0,.6,1)'
export const easeOut = 'cubic-bezier(.22,1,.36,1)'
/** One loop length per member status, for its dot and its graph node alike; a finished status (closed, killed) has none and rests. */
export const STATUS_LOOP_MS = Object.freeze({
  working: 2600, coordinating: 3200, waiting: 3600, paused: 4200, 'not started': 4400, stopped: 3200, failed: 3200, unreachable: 2800,
} as const)

// easeInOut's control points on the time axis; its other two are 0 and 1.
const IN_OUT_X1 = 0.4
const IN_OUT_X2 = 0.6
const HALVINGS = 24
/**
 * How much of a move easeInOut has made once the share T (0 to 1) of its time has passed: the value the CSS shows then.
 * A move cut short starts the next from here, so what is on screen never jumps.
 */
export function easeInOutAt(t: number): number {
  if (!(t > 0)) return 0
  if (t >= 1) return 1
  // The curve's time rises with its parameter: halve the span until the parameter gives T.
  let low = 0
  let high = 1
  for (let i = 0; i < HALVINGS; i++) {
    const mid = (low + high) / 2
    const time = 3 * (1 - mid) * (1 - mid) * mid * IN_OUT_X1 + 3 * (1 - mid) * mid * mid * IN_OUT_X2 + mid * mid * mid
    if (time < t) low = mid
    else high = mid
  }
  const at = (low + high) / 2
  return 3 * at * at - 2 * at * at * at
}

export const elapsedMs = (elapsed: number): number =>
  Number.isFinite(elapsed) && elapsed > 0 ? Math.floor(elapsed) : 0

export const loopDelay = (elapsed: number, duration: number, phase = 0): string => {
  if (!Number.isFinite(duration) || duration <= 0) return '0ms'
  const d = Math.floor(duration)
  if (d <= 0) return '0ms'
  const p = Number.isFinite(phase) ? Math.trunc(phase) : 0
  const offset = (((elapsedMs(elapsed) + p) % d) + d) % d
  return offset === 0 ? '0ms' : `-${offset}ms`
}

/** Deterministic FNV-1a 32-bit hash for per-worker motion variety. */
export function hashSeed(seed: string | number): number {
  const input = typeof seed === 'number' ? String(seed) : seed
  let h = 0x811c9dc5
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return h >>> 0
}

/** Deterministic variant index in [0, count - 1] derived from seed. */
export function pickVariant(seed: string | number, count: number): number {
  if (!Number.isFinite(count)) return 0
  const n = Math.floor(count)
  if (n <= 1) return 0
  return hashSeed(seed) % n
}

/** Deterministic phase offset in [0, duration - 1] ms derived from seed and salt. */
export function seededPhase(seed: string | number, salt: string | number, duration: number): number {
  if (!Number.isFinite(duration) || duration <= 0) return 0
  const d = Math.floor(duration)
  if (d <= 0) return 0
  return hashSeed(`${seed}:${salt}`) % d
}
