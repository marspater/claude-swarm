import { easeInOut, easeOut, loopDelay, seededPhase } from './motion'
import type { Swarm } from '../types'

// The card border and its SVG use the same accent in both themes. The host's theme tokens are resolved outside the SVG.
export const memberAccents = {
  claude: '#c26952',
  suggestion: '#628fd2',
  planMode: '#338f83',
  ide: '#b87932',
  merged: '#9176c3',
  permission: '#bb6295',
  remember: '#7985c9',
  autoAccept: '#648d42',
  subtle: '#858589',
} as const

export interface PaletteToken {
  readonly light: string
  readonly lightP3: string
  readonly dark: string
  readonly darkP3: string
}

/** Unified Beehive Color Palette: OKLCH-authored, WCAG >= 3:1 UI verified, with in-gamut Display P3 variants. */
export const beehivePalette = {
  honeyCore: {
    light: '#e8a848',
    lightP3: 'color(display-p3 .8721 .6692 .3511)',
    dark: '#f2bd6a',
    darkP3: 'color(display-p3 .9166 .7493 .4652)',
  },
  honeyDeep: {
    light: '#996314',
    lightP3: 'color(display-p3 .5696 .3976 .1553)',
    dark: '#f0b74f',
    darkP3: 'color(display-p3 .9068 .7265 .3816)',
  },
  honeyBurnt: {
    // A bar's warning fill: between the honey and the failed red in hue, 3.9:1 on waxTrack light and 5.2:1 dark.
    light: '#b84a12',
    lightP3: 'color(display-p3 .67 .3173 .1458)',
    dark: '#fa8f45',
    darkP3: 'color(display-p3 .9237 .5814 .3325)',
  },
  honeySpark: {
    light: '#f5cc66',
    lightP3: 'color(display-p3 .9349 .8060 .4617)',
    dark: '#fde08d',
    darkP3: 'color(display-p3 .9733 .8825 .5954)',
  },
  waxTrack: {
    light: '#e4ddd1',
    lightP3: 'color(display-p3 .8894 .8676 .8244)',
    dark: '#3a352e',
    darkP3: 'color(display-p3 .2241 .2085 .1834)',
  },
  waxBorder: {
    // 3.1:1 on waxTrack in both spaces, light and dark: the 3:1 progressBar promises for its track border.
    light: '#837a6d',
    lightP3: 'color(display-p3 .5077 .4797 .433)',
    // 3.1:1 on waxTrack in both spaces too.
    dark: '#8b8070',
    darkP3: 'color(display-p3 .5378 .5035 .4461)',
  },
  waxHairline: {
    light: '#d5cbbd',
    lightP3: 'color(display-p3 .8286 .7974 .747)',
    dark: '#453e36',
    darkP3: 'color(display-p3 .266 .2441 .2153)',
  },
  wingBack: {
    light: '#4b8f91',
    lightP3: 'color(display-p3 .3602 .5544 .5647)',
    dark: '#99c8c8',
    darkP3: 'color(display-p3 .6379 .7791 .7816)',
  },
  wingFront: {
    light: '#5b989a',
    lightP3: 'color(display-p3 .409 .589 .6)',
    dark: '#b9dcdc',
    darkP3: 'color(display-p3 .7523 .8586 .8606)',
  },
  wingInfo: {
    light: '#287578',
    lightP3: 'color(display-p3 .2454 .4525 .4664)',
    dark: '#7ec7c9',
    darkP3: 'color(display-p3 .5592 .773 .7837)',
  },
} as const satisfies Record<string, PaletteToken>

// Desktop status colors use exact in-gamut D65 Display P3 coordinates with WCAG-compliant light and dark themes.
const statusTokens = {
  coordinating: {
    light: '#ba5b3d',
    lightP3: 'color(display-p3 .6818 .3772 .2681)',
    dark: '#df7b5c',
    darkP3: 'color(display-p3 .8222 .5021 .3876)',
    ink: 'claude',
  },
  working: {
    light: '#2d8a56',
    lightP3: 'color(display-p3 .2864 .5337 .3551)',
    dark: '#4cc480',
    darkP3: 'color(display-p3 .4333 .7586 .5248)',
    ink: 'success',
  },
  waiting: {
    light: '#966919',
    lightP3: 'color(display-p3 .562 .4192 .1691)',
    dark: '#e0ae4f',
    darkP3: 'color(display-p3 .8479 .6901 .3727)',
    ink: 'warning',
  },
  paused: {
    light: '#966919',
    lightP3: 'color(display-p3 .562 .4192 .1691)',
    dark: '#e0ae4f',
    darkP3: 'color(display-p3 .8479 .6901 .3727)',
    ink: 'warning',
  },
  failed: {
    light: '#c54451',
    lightP3: 'color(display-p3 .7149 .3024 .3294)',
    dark: '#eb6f7a',
    darkP3: 'color(display-p3 .8606 .4629 .4877)',
    ink: 'error',
  },
  stopped: {
    light: '#b85334',
    lightP3: 'color(display-p3 .6724 .3484 .2367)',
    dark: '#ea8662',
    darkP3: 'color(display-p3 .8646 .5447 .4135)',
    ink: 'error',
  },
  unreachable: {
    light: '#9a5b7a',
    lightP3: 'color(display-p3 .5698 .3685 .4734)',
    dark: '#d68fb2',
    darkP3: 'color(display-p3 .7989 .5729 .692)',
    ink: 'error',
  },
  inactive: {
    light: '#74716c',
    lightP3: 'color(display-p3 .4529 .4435 .4255)',
    dark: '#9e9a93',
    darkP3: 'color(display-p3 .6169 .6044 .5792)',
    ink: 'subtle',
  },
} as const

export type StatusToken = keyof typeof statusTokens

// The colour of each status that has one of its own; any other (`idle`, `not in session`, `not started`, a closed run's)
// is drawn inactive: the coordinator between turns and a member this session lists no agent of are not waiting on anything.
const STATUS_KEYS = {
  working: 'working', waiting: 'waiting', coordinating: 'coordinating', paused: 'paused', failed: 'failed', stopped: 'stopped', unreachable: 'unreachable',
} as const satisfies Partial<Record<string, StatusToken>>

export function statusKey(status: string): StatusToken {
  return Object.hasOwn(STATUS_KEYS, status) ? STATUS_KEYS[status as keyof typeof STATUS_KEYS] : 'inactive'
}

export function statusInk(status: string) {
  return statusTokens[statusKey(status)].ink
}

function themeVars(entries: readonly (readonly [string, PaletteToken])[]): string {
  const light = entries.map(([name, t]) => `--${name}:${t.light}`).join(';')
  const dark = entries.map(([name, t]) => `--${name}:${t.dark}`).join(';')
  const lightP3 = entries.map(([name, t]) => `--${name}:${t.lightP3}`).join(';')
  const darkP3 = entries.map(([name, t]) => `--${name}:${t.darkP3}`).join(';')
  return (
    `svg{${light}}` +
    `svg[data-mode=dark]{${dark}}` +
    `@media(prefers-color-scheme:dark){svg:not([data-mode=light]){${dark}}}` +
    `@supports(color:color(display-p3 1 0 0)){` +
    `svg{${lightP3}}` +
    `svg[data-mode=dark]{${darkP3}}` +
    `@media(prefers-color-scheme:dark){svg:not([data-mode=light]){${darkP3}}}}`
  )
}

export const statusCss = themeVars(
  (Object.entries(statusTokens) as [StatusToken, PaletteToken][]).map(([key, token]) => [`status-${key}`, token] as const),
)

/** Wax-hairline section divider with a centered 3-cell interlocking honeycomb ornament. */
export function hexDivider(width: number): string {
  const w = Number.isFinite(width) && width > 0 ? Math.min(MAX_BAR_WIDTH, Math.max(48, Math.round(width))) : 200
  const cx = w / 2
  const leftW = Math.max(0, cx - 12)
  const rightX = Math.min(w, cx + 12)
  const rightW = Math.max(0, w - rightX)
  // Exact regular pointy-top lattice: r = 2.6, half-width = 2.25, center spacing = 4.5 (shared walls meet cleanly).
  const cell = (x: number, y: number) =>
    `M${x.toFixed(2)} ${(y - 2.6).toFixed(2)}L${(x + 2.25).toFixed(2)} ${(y - 1.3).toFixed(2)}V${(y + 1.3).toFixed(2)}L${x.toFixed(2)} ${(y + 2.6).toFixed(2)}L${(x - 2.25).toFixed(2)} ${(y + 1.3).toFixed(2)}V${(y - 1.3).toFixed(2)}Z`
  const style =
    themeVars([
      ['hairline', beehivePalette.waxHairline],
      ['honey', beehivePalette.honeyCore],
    ]) +
    '.cell{fill:var(--honey);fill-opacity:.16;stroke:var(--hairline);stroke-width:1;stroke-linejoin:round}' +
    '.cell-c{fill:var(--honey);fill-opacity:.3;stroke:var(--honey);stroke-opacity:.68;stroke-width:1;stroke-linejoin:round}'
  const defs =
    '<defs>' +
    '<linearGradient id="dl" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="var(--hairline)" stop-opacity="0"/><stop offset="14%" stop-color="var(--hairline)" stop-opacity="1"/><stop offset="100%" stop-color="var(--hairline)" stop-opacity="1"/></linearGradient>' +
    '<linearGradient id="dr" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="var(--hairline)" stop-opacity="1"/><stop offset="86%" stop-color="var(--hairline)" stop-opacity="1"/><stop offset="100%" stop-color="var(--hairline)" stop-opacity="0"/></linearGradient>' +
    '</defs>'
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} 9" width="${w}" height="9"><style>${style}</style>${defs}` +
    (leftW > 0 ? `<rect x="0" y="4" width="${leftW}" height="1" fill="url(#dl)"/>` : '') +
    (rightW > 0 ? `<rect x="${rightX}" y="4" width="${rightW}" height="1" fill="url(#dr)"/>` : '') +
    `<path class="cell" d="${cell(cx - 4.5, 4.5)}"/><path class="cell" d="${cell(cx + 4.5, 4.5)}"/><path class="cell-c" d="${cell(cx, 4.5)}"/></svg>`
  )
}

/** 12x12 pointy-top hexagon member badge, concentrically double-ringed for the coordinator. */
export function memberHex(accent: string, isCoordinator = false): string {
  const outer = 'M6 1.2L10.16 3.6V8.4L6 10.8L1.84 8.4V3.6Z'
  const mid = 'M6 2.8L8.77 4.4V7.6L6 9.2L3.23 7.6V4.4Z'
  const coordCore = 'M6 4.4L7.39 5.2V6.8L6 7.6L4.61 6.8V5.2Z'
  const core = 'M6 4L7.73 5V7L6 8L4.27 7V5Z'
  const body = isCoordinator
    ? `<path d="${outer}" fill="none" stroke="${accent}" stroke-opacity=".78" stroke-width="1" stroke-linejoin="round"/>` +
      `<path d="${mid}" fill="${accent}" fill-opacity=".22" stroke="${accent}" stroke-width="1.1" stroke-linejoin="round"/>` +
      `<path d="${coordCore}" fill="${accent}"/>`
    : `<path d="${DOT_HEX_OUTER}" fill="${accent}" fill-opacity=".22" stroke="${accent}" stroke-width="1.3" stroke-linejoin="round"/>` +
      `<path d="${core}" fill="${accent}"/>`
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12">${body}</svg>`
}

/** 12x12 hexagonal section header icon tinted by status tone. */
export function sectionHex(tone: StatusToken): string {
  const color = `var(--status-${tone})`
  const core = 'M6 4L7.73 5V7L6 8L4.27 7V5Z'
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><style>${statusCss}</style>` +
    `<path d="${DOT_HEX_OUTER}" fill="${color}" fill-opacity=".18" stroke="${color}" stroke-width="1.3" stroke-linejoin="round"/>` +
    `<path d="${core}" fill="${color}"/></svg>`
  )
}

// 12x12 regular pointy-top hexagonal cell geometry centered at (6, 6).
const DOT_HEX_FILL = 'M6 2L9.46 4V8L6 10L2.54 8V4Z'
const DOT_HEX_OUTER = 'M6 1.5L9.9 3.75V8.25L6 10.5L2.1 8.25V3.75Z'

/** 12x12 hexagonal cell status dot with distinct per-status glyphs, zero-clipping pulse rings, and reduced-motion opt-out. */
export function statusDot(status: string, elapsed = 0, seed = ''): string {
  const key = statusKey(status)
  const color = `var(--status-${key})`
  const phaseOf = (duration: number) => (seed ? seededPhase(seed, 'status-dot', duration) : 0)
  const delayOf = (duration: number) => loopDelay(elapsed, duration, phaseOf(duration))

  let extraCss = ''
  let animCss = ''
  let animTarget = ''
  let glyph = ''

  if (status === 'working') {
    extraCss = '.pulse{opacity:0}'
    animTarget = '.pulse,.core-dot'
    animCss =
      `.pulse{transform-box:fill-box;transform-origin:center;animation:sw-pulse 2.6s ${easeOut} ${delayOf(2600)} infinite}` +
      `.core-dot{transform-box:fill-box;transform-origin:center;animation:sw-core 2.6s ${easeInOut} ${delayOf(2600)} infinite}` +
      '@keyframes sw-pulse{0%{transform:scale(.96);opacity:0}18%{opacity:.52}82%,100%{transform:scale(1.34);opacity:0}}' +
      '@keyframes sw-core{0%,100%{transform:scale(1)}45%{transform:scale(1.06)}}'
    glyph =
      `<path class="pulse" d="${DOT_HEX_FILL}" fill="none" stroke="${color}" stroke-width="1.15" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>` +
      `<path class="core-dot" d="${DOT_HEX_FILL}" fill="${color}"/>` +
      '<circle cx="5.1" cy="4.8" r=".7" fill="#fff" opacity=".44"/>'
  } else if (status === 'coordinating') {
    extraCss = '.aura{opacity:0}'
    animTarget = '.aura,.coord-core'
    animCss =
      `.aura{transform-box:fill-box;transform-origin:center;animation:sw-aura 3.2s ${easeOut} ${delayOf(3200)} infinite}` +
      `.coord-core{transform-box:fill-box;transform-origin:center;animation:sw-ccore 3.2s ${easeInOut} ${delayOf(3200)} infinite}` +
      '@keyframes sw-aura{0%{transform:scale(.95);opacity:0}20%{opacity:.52}82%,100%{transform:scale(1.18);opacity:0}}' +
      '@keyframes sw-ccore{0%,100%{transform:scale(1)}50%{transform:scale(1.07)}}'
    glyph =
      `<path class="aura" d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.15" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>` +
      `<path d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-opacity=".55" stroke-width="1.15" stroke-linejoin="round"/>` +
      `<path d="M6 3.1L8.9 6L6 8.9L3.1 6Z" class="coord-core" fill="${color}"/>` +
      '<circle cx="5.4" cy="5.2" r=".55" fill="#fff" opacity=".38"/>'
  } else if (status === 'waiting') {
    animTarget = '.breathe'
    animCss =
      `.breathe{transform-box:fill-box;transform-origin:center;animation:sw-wait 3.6s ${easeInOut} ${delayOf(3600)} infinite}` +
      '@keyframes sw-wait{0%,100%{transform:scale(1);opacity:1}50%{transform:scale(.76);opacity:.52}}'
    glyph =
      `<path d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round"/>` +
      `<circle class="breathe" cx="6" cy="6" r="1.5" fill="${color}"/>`
  } else if (status === 'paused') {
    animTarget = '.pause-bar'
    animCss =
      `.pause-bar{animation:sw-pause 4.2s ${easeInOut} ${delayOf(4200)} infinite}` +
      '@keyframes sw-pause{0%,100%{opacity:1}50%{opacity:.55}}'
    glyph =
      `<path d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.4" stroke-linejoin="round"/>` +
      `<rect class="pause-bar" x="4" y="4" width="1.5" height="4" rx=".5" fill="${color}"/>` +
      `<rect class="pause-bar" x="6.5" y="4" width="1.5" height="4" rx=".5" fill="${color}"/>`
  } else if (status === 'not started') {
    animTarget = '.queued'
    animCss =
      `.queued{animation:sw-queue 4.4s ${easeInOut} ${delayOf(4400)} infinite}` +
      '@keyframes sw-queue{0%,100%{opacity:.85}50%{opacity:.5}}'
    glyph = `<path class="queued" d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.5" stroke-dasharray="2.5 2" stroke-dashoffset="-1" stroke-linecap="round"/>`
  } else if (status === 'closed') {
    extraCss = themeVars([['cap', beehivePalette.honeyCore]])
    animTarget = '.cap'
    animCss =
      `.cap{animation:sw-cap 5.4s ${easeInOut} ${delayOf(5400)} infinite}` +
      '@keyframes sw-cap{0%,100%{fill-opacity:.14}50%{fill-opacity:.24}}'
    glyph =
      `<path class="cap" d="${DOT_HEX_OUTER}" fill="var(--cap)" fill-opacity=".14" stroke="${color}" stroke-width="1.5" stroke-linejoin="round"/>` +
      `<circle cx="6" cy="6" r="1.3" fill="${color}"/>`
  } else if (status === 'killed') {
    animTarget = '.retired'
    animCss =
      `.retired{animation:sw-retire 4.8s ${easeInOut} ${delayOf(4800)} infinite}` +
      '@keyframes sw-retire{0%,100%{opacity:1}50%{opacity:.68}}'
    glyph =
      `<path class="retired" d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.45" stroke-linejoin="round"/>` +
      `<path d="M3.6 8.4L8.4 3.6" fill="none" stroke="${color}" stroke-width="1.45" stroke-linecap="round"/>`
  } else if (status === 'stopped') {
    animTarget = '.halt'
    animCss =
      `.halt{animation:sw-halt 3.2s ${easeInOut} ${delayOf(3200)} infinite}` +
      '@keyframes sw-halt{0%,100%{opacity:1}50%{opacity:.52}}'
    glyph =
      `<path d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.4" stroke-linejoin="round"/>` +
      `<rect class="halt" x="4" y="4" width="4" height="4" rx=".6" fill="${color}"/>`
  } else if (status === 'failed') {
    animTarget = '.alert'
    animCss =
      `.alert{animation:sw-alert 3.2s ${easeInOut} ${delayOf(3200)} infinite}` +
      '@keyframes sw-alert{0%,100%{opacity:.08}50%{opacity:.2}}'
    glyph =
      `<path class="alert" d="${DOT_HEX_OUTER}" fill="${color}" opacity=".14"/>` +
      `<path d="M3.5 3.5L8.5 8.5M8.5 3.5L3.5 8.5" fill="none" stroke="${color}" stroke-width="1.75" stroke-linecap="round"/>`
  } else if (status === 'unreachable') {
    animTarget = '.sig'
    animCss =
      `.sig{animation:sw-sig 2.8s ${easeInOut} ${delayOf(2800)} infinite}` +
      '@keyframes sw-sig{0%,100%{opacity:1}50%{opacity:.28}}'
    glyph =
      `<path d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.35" stroke-dasharray="2.5 2" stroke-dashoffset="-1" stroke-linecap="round"/>` +
      `<path class="sig" d="M4.3 5.5A2.2 2.2 0 0 1 7.7 5.5" fill="none" stroke="${color}" stroke-width="1.25" stroke-linecap="round"/>` +
      `<circle cx="6" cy="7.5" r="1.05" fill="${color}"/>`
  } else {
    glyph = `<path d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round"/>`
  }

  const motion = animCss ? `${animCss}@media(prefers-reduced-motion:reduce){${animTarget}{animation:none}}` : ''
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><style>${statusCss}${extraCss}${motion}</style>${glyph}</svg>`
}

/** Who has the run: the leader, the coordinator, or nobody while one takes over from the other. */
export type HolderSpot = 'leader' | 'between' | 'coordinator'

/** How long one half of a succession takes: the old coordinator leaving its cell, or the new one filling it. */
export const SUCCESSION_MS = 700

/**
 * 12x12 status mark of a coordinator being succeeded, in two halves that each play once: `leaving` shrinks the old core
 * away and rests on an empty dashed cell, `arriving` grows the new core in a whole one and rests on it.
 */
export function successionMark(half: 'leaving' | 'arriving', elapsed?: number): string {
  const color = 'var(--status-coordinating)'
  const isLeaving = half === 'leaving'
  const motion = playOnce('.core', 'sw-succeed', SUCCESSION_MS, elapsed, `transform:scale(${isLeaving ? 1 : 0});opacity:${isLeaving ? 1 : 0}`)
  // The core's resting state is the drawing's own attributes: gone after leaving, whole after arriving.
  const core = isLeaving && !motion ? '' : `<path class="core" d="M6 3.1L8.9 6L6 8.9L3.1 6Z" fill="${color}"/>`
  const rest = `.core{transform-box:fill-box;transform-origin:center${isLeaving ? ';transform:scale(0);opacity:0' : ''}}`
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><style>${statusCss}${core ? rest : ''}${motion}</style>` +
    `<path d="${DOT_HEX_OUTER}" fill="none" stroke="${color}" stroke-width="1.35" stroke-linejoin="round"${isLeaving ? ' stroke-dasharray="2.5 2" stroke-dashoffset="-1" stroke-linecap="round"' : ''}/>${core}</svg>`
  )
}

/** 16x16 pointy-top glowing honey-emerald hex cell with staggered zero-clipping hex-pulse rings. */
export function liveIndicator(elapsed: number): string {
  const hex = 'M8 4L11.46 6V10L8 12L4.54 10V6Z'
  const vars = themeVars([['honey-spark', beehivePalette.honeySpark]])
  const style =
    `${statusCss}${vars}` +
    '.core{fill:var(--status-working)}' +
    `.breath{fill:none;stroke:var(--status-working);stroke-width:1.15;stroke-linejoin:round;opacity:0;transform-box:fill-box;transform-origin:center;animation:breath 2.4s ${easeOut} ${loopDelay(elapsed, 2400)} infinite}` +
    `.breath2{animation-delay:${loopDelay(elapsed, 2400, 1200)}}` +
    '@keyframes breath{0%{transform:scale(.95);opacity:0}16%{opacity:.5}72%,100%{transform:scale(1.65);opacity:0}}' +
    '@media(prefers-reduced-motion:reduce){.breath{animation:none;opacity:0}}'
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><style>${style}</style>` +
    `<path class="breath" d="${hex}" vector-effect="non-scaling-stroke"/>` +
    `<path class="breath breath2" d="${hex}" vector-effect="non-scaling-stroke"/>` +
    `<path class="core" d="${hex}"/>` +
    '<circle cx="7.1" cy="6.8" r=".8" fill="var(--honey-spark)" opacity=".78"/>' +
    '</svg>'
  )
}

export type EmblemState = 'working' | 'coordinating' | 'paused' | 'attention' | 'idle' | 'closed'

const EMBLEM_TONE = {
  working: 'working',
  coordinating: 'coordinating',
  paused: 'paused',
  attention: 'waiting',
  idle: 'inactive',
  closed: 'inactive',
} as const satisfies Record<EmblemState, StatusToken>
const ACTIVE_EMBLEM_STATES: ReadonlySet<EmblemState> = new Set(['working', 'coordinating', 'attention'])

/** Compact geometric 3-cell honeycomb emblem on an exact shared-edge hexagonal lattice for chat buttons, banners, and the minimized widget. */
export function swarmEmblem(state: EmblemState, elapsed = 0): string {
  const tone = EMBLEM_TONE[state]
  const active = ACTIVE_EMBLEM_STATES.has(state)

  // Three interlocking pointy-top hexagons (R=3.2, w=2.8) sharing exact vertices and edges, centered at (10, 10) in 20x20.
  const hexTop = 'M10 4.4L12.8 6V9.2L10 10.8L7.2 9.2V6Z'
  const hexLeft = 'M7.2 9.2L10 10.8V14L7.2 15.6L4.4 14V10.8Z'
  const hexRight = 'M12.8 9.2L15.6 10.8V14L12.8 15.6L10 14V10.8Z'
  // Outer breathing ring (R=7.8, max scale 1.12 => peak radius 8.74 + 0.55 stroke = 9.29 < 10.0, zero edge clipping).
  const hexPulse = 'M10 2.2L16.75 6.1V13.9L10 17.8L3.25 13.9V6.1Z'

  const style =
    `${statusCss}` +
    `${themeVars([['cell-warm', beehivePalette.honeyCore]])}` +
    `svg{--cell-stroke:var(--status-${tone});--hi-op:.34;--hi-low:.2}` +
    'svg[data-mode=dark]{--hi-op:.3;--hi-low:.18}' +
    '@media(prefers-color-scheme:dark){svg:not([data-mode=light]){--hi-op:.3;--hi-low:.18}}' +
    '.c{fill:var(--cell-stroke);fill-opacity:.2;stroke:var(--cell-stroke);stroke-width:1.5;stroke-linejoin:round}' +
    '.c-hi{fill:var(--cell-warm);fill-opacity:var(--hi-op);stroke:var(--cell-stroke);stroke-width:1.5;stroke-linejoin:round}' +
    `.dot{fill:var(--status-${tone})}` +
    (active
      ? `.ring{fill:none;stroke:var(--status-${tone});stroke-width:1.1;stroke-linejoin:round;opacity:0;transform-box:fill-box;transform-origin:center;animation:emb-ring 3.4s ${easeOut} ${loopDelay(elapsed, 3400)} infinite}` +
        `.c-hi{animation:emb-glow 3.4s ${easeInOut} ${loopDelay(elapsed, 3400)} infinite}` +
        '@keyframes emb-ring{0%{transform:scale(.94);opacity:0}18%{opacity:.48}82%,100%{transform:scale(1.12);opacity:0}}' +
        '@keyframes emb-glow{0%,100%{fill-opacity:var(--hi-low)}50%{fill-opacity:var(--hi-op)}}' +
        '@media(prefers-reduced-motion:reduce){.ring,.c-hi{animation:none}.ring{opacity:0}}'
      : '')

  const ring = `<path class="ring" d="${hexPulse}" vector-effect="non-scaling-stroke"/>`
  const badgeByState: Record<EmblemState, string> = {
    attention: `${ring}<rect class="dot" x="9.4" y="5.5" width="1.2" height="2.2" rx=".55"/><circle class="dot" cx="10" cy="8.95" r=".65"/>`,
    working: `${ring}<circle class="dot" cx="10" cy="7.6" r="1.25"/>`,
    coordinating: `${ring}<circle class="dot" cx="10" cy="7.6" r="1.25"/>`,
    paused: '<rect x="8.3" y="6.2" width="1.15" height="2.8" rx=".45" class="dot"/><rect x="10.55" y="6.2" width="1.15" height="2.8" rx=".45" class="dot"/>',
    closed: '<path d="M10 6.2L11.2 6.9V8.3L10 9L8.8 8.3V6.9Z" fill="none" stroke="var(--cell-stroke)" stroke-width="1" stroke-linejoin="round"/>',
    idle: '',
  }
  const badge = badgeByState[state]

  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><style>${style}</style>` +
    `<path class="c" d="${hexLeft}"/><path class="c" d="${hexRight}"/><path class="c-hi" d="${hexTop}"/>${badge}</svg>`
  )
}

export type BarTone = 'accent' | 'success' | 'warning' | 'error'

export const progressUnits = (ratio: number): number =>
  Number.isFinite(ratio) ? Math.round(2000 * Math.max(0, Math.min(1, ratio))) / 10 : 0

const MAX_NOTCHES = 200
const MAX_BAR_WIDTH = 100_000
// One breath of a bar's used part, in and out.
const BREATH_MS = 4200
/** How long a bar takes to go from the ratio it showed to the one it shows. */
export const GROW_MS = 700
/** The ratio a bar showed before, and how long ago it changed. */
export interface BarGrowth { readonly from: number; readonly elapsed?: number }

/**
 * A move that plays once and rests on the drawing itself: FROM is only where it starts, so past MS, or with no
 * ELAPSED, there is no animation at all and the source stays the same. `loopDelay` resumes it where a redraw finds it.
 */
function playOnce(target: string, name: string, ms: number, elapsed: number | undefined, from: string): string {
  if (elapsed === undefined || !(elapsed >= 0 && elapsed < ms)) return ''
  return (
    `${target}{animation:${name} ${ms}ms ${easeInOut} ${loopDelay(elapsed, ms)} 1 both}` +
    `@keyframes ${name}{from{${from}}}` +
    `@media(prefers-reduced-motion:reduce){${target}{animation:none}}`
  )
}
/**
 * Rounded beeswax progress bar with explicit outer viewBox, comb notches, 3:1+ track border, and smooth reduced-motion
 * opt-out shimmer. BREATHE lays a slow glow over the used part alone, clipped to it, which rises and fades. GROWTH slides
 * the used part, comb and all, from the ratio it had to RATIO once, then rests: nothing in it is stretched.
 */
export function progressBar(
  ratio: number,
  tone: BarTone = 'accent',
  animate = false,
  elapsed = 0,
  width = 200,
  breathe = false,
  growth?: BarGrowth,
): string {
  // Bounded, so `clamped * w * 10` stays finite and the drawing a size a surface can hold.
  const w = Number.isFinite(width) && width > 0 ? Math.min(MAX_BAR_WIDTH, Math.max(24, Math.round(width))) : 200
  const clamped = Number.isFinite(ratio) ? Math.max(0, Math.min(1, ratio)) : 0
  const fillW = Math.round(clamped * w * 10) / 10
  const grownFrom = growth ? Math.max(0, Math.min(1, growth.from)) : clamped
  const fromW = Math.round(grownFrom * w * 10) / 10
  // A bar emptied has no used part to slide: for the length of the move the one it had is drawn, and slides out.
  const isEmptying = !fillW && fromW > 0
  const drawW = isEmptying ? fromW : fillW
  const growCss = fromW !== fillW
    ? playOnce('.grow', 'sw-grow', GROW_MS, growth?.elapsed, `transform:translateX(${Math.round((fromW - drawW) * 10) / 10}px)`)
    : ''
  // A used part that slides back is longer on the left than the track for as long as it moves.
  const lead = growCss && fromW > drawW ? Math.round((fromW - drawW) * 10) / 10 : 0
  const shownW = growCss ? drawW : fillW
  const glowing = animate && fillW > 12
  const breathing = breathe && fillW > 0
  const shineW = Math.round(Math.max(18, Math.min(54, fillW * 0.45)))
  const fillToken: Record<BarTone, PaletteToken> = {
    accent: beehivePalette.honeyDeep,
    success: statusTokens.working,
    warning: beehivePalette.honeyBurnt,
    error: statusTokens.failed,
  }

  const style =
    themeVars([
      ['track', beehivePalette.waxTrack],
      ['track-border', beehivePalette.waxBorder],
      ['fill', fillToken[tone]],
    ]) +
    (glowing
      ? `.shimmer{opacity:0;animation:sw-shim 3.1s ${easeInOut} ${loopDelay(elapsed, 3100)} infinite}` +
        `@keyframes sw-shim{0%{transform:translateX(-${shineW}px);opacity:0}18%{opacity:.62}54%{opacity:.46}70%,100%{transform:translateX(${fillW}px);opacity:0}}` +
        '@media(prefers-reduced-motion:reduce){.shimmer{animation:none;opacity:0}}'
      : '') +
    (breathing
      ? `.breath{opacity:0;animation:sw-breath ${BREATH_MS}ms ${easeInOut} ${loopDelay(elapsed, BREATH_MS)} infinite}` +
        '@keyframes sw-breath{0%,100%{opacity:0}50%{opacity:.38}}' +
        '@media(prefers-reduced-motion:reduce){.breath{animation:none;opacity:0}}'
      : '') +
    // The emptied part rests out of the track, so with no motion wanted the bar is simply empty.
    (growCss && isEmptying ? `.grow{transform:translateX(-${drawW}px)}` : '') +
    growCss

  const defs =
    `<defs><clipPath id="bt"><rect x="0" y="0" width="${w}" height="6" rx="3"/></clipPath>` +
    (shownW > 0
      ? `<clipPath id="bf"><rect x="${-lead}" y="0" width="${shownW + lead}" height="6" rx="3"/></clipPath>`
      : '') +
    (glowing
      ? '<linearGradient id="sg" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#fff" stop-opacity="0"/><stop offset="28%" stop-color="#fff" stop-opacity=".22"/><stop offset="52%" stop-color="#fff" stop-opacity=".62"/><stop offset="76%" stop-color="#fff" stop-opacity=".2"/><stop offset="100%" stop-color="#fff" stop-opacity="0"/></linearGradient>'
      : '') +
    '</defs>'

  let notches = ''
  if (shownW >= 8) {
    const segs: string[] = []
    // Every 10 units, spread wider past MAX_NOTCHES: an exported helper may be handed any width. A part that slides
    // back carries its comb on to the left by whole steps, so the comb stands where the settled drawing has it.
    const step = Math.max(10, Math.ceil(shownW / MAX_NOTCHES))
    for (let x = 8 - Math.ceil(lead / step) * step; x < shownW; x += step) segs.push(`M${x} 0L${x - 3} 6`)
    if (segs.length > 0) {
      notches = `<path d="${segs.join('')}" fill="none" stroke="#fff" stroke-width="1.15" opacity=".2"/>`
    }
  }

  const sheen = shownW > 2 ? `<rect x="${-lead}" y="1" width="${shownW + lead}" height="1" fill="#fff" opacity=".18"/>` : ''
  const shimmer = glowing
    ? `<rect class="shimmer" x="0" y="0" width="${shineW}" height="6" fill="url(#sg)"/>`
    : ''

  // Under the notches and the sheen, so the comb stays crisp while the honey beneath it glows.
  const breath = breathing ? `<rect class="breath" x="0" y="0" width="${fillW}" height="6" fill="#fff"/>` : ''
  const fillOverlay = `${breath}${sheen}${notches}${shimmer}`
  const clippedOverlay = fillOverlay ? `<g clip-path="url(#bf)">${fillOverlay}</g>` : ''
  const fill = shownW > 0 ? `<rect x="${-lead}" y="0" width="${shownW + lead}" height="6" rx="3" fill="var(--fill)"/>${clippedOverlay}` : ''
  const fillGroup = growCss ? `<g class="grow">${fill}</g>` : fill

  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} 6" width="${w}" height="6"><style>${style}</style>${defs}` +
    `<g clip-path="url(#bt)"><rect x="0" y="0" width="${w}" height="6" rx="3" fill="var(--track)"/>${fillGroup}</g>` +
    `<rect x=".5" y=".5" width="${w - 1}" height="5" rx="2.5" fill="none" stroke="var(--track-border)" stroke-width="1"/></svg>`
  )
}

// The switch's own tones: honey when it is on, and grey, never white, when it is off.
const switchTokens = {
  on: { light: '#996314', lightP3: 'color(display-p3 .5695 .3976 .1553)', dark: '#b98527', darkP3: 'color(display-p3 .6948 .5300 .2314)' },
  off: { light: '#8f8b86', lightP3: 'color(display-p3 .5580 .5456 .5276)', dark: '#4a4a4a', darkP3: 'color(display-p3 .2902 .2902 .2902)' },
  knobOff: { light: '#ffffff', lightP3: 'color(display-p3 1 1 1)', dark: '#bdbdbd', darkP3: 'color(display-p3 .7412 .7412 .7412)' },
} as const satisfies Record<string, PaletteToken>
export const SWITCH_PX = { width: 24, height: 14 } as const

/** A small switch, set or not. It is one size either way, so pressing it moves nothing beside it. */
export function toggleSwitch(isOn: boolean): string {
  const { width, height } = SWITCH_PX
  const inset = height / 2
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}"><style>${themeVars([['track', isOn ? switchTokens.on : switchTokens.off], ['knob', switchTokens.knobOff]])}</style>` +
    `<rect width="${width}" height="${height}" rx="${inset}" fill="var(--track)"/>` +
    `<circle cx="${isOn ? width - inset : inset}" cy="${inset}" r="5" fill="${isOn ? '#fff' : 'var(--knob)'}"/></svg>`
  )
}

/** Points right at what a press opens, and down once it is open. */
export function chevron(isOpen: boolean): string {
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><style>${themeVars([['ink', statusTokens.inactive]])}</style>` +
    `<path d="${isOpen ? 'M2.5 4.25L6 7.75L9.5 4.25' : 'M4.25 2.5L7.75 6L4.25 9.5'}" fill="none" stroke="var(--ink)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`
  )
}

export type SemanticIconKind = 'pass' | 'ready' | 'warn' | 'error' | 'info' | 'paused'

const ICON_HEX = 'M6 1L10.33 3.5V8.5L6 11L1.67 8.5V3.5Z'

/** Crisp 12x12 semantic icon with soft hexagonal beehive backing for post verdicts and attention cards. */
export function semanticIcon(kind: SemanticIconKind): string {
  const tokenMap: Record<SemanticIconKind, PaletteToken> = {
    pass: statusTokens.working,
    ready: statusTokens.working,
    warn: statusTokens.waiting,
    error: statusTokens.failed,
    info: beehivePalette.wingInfo,
    // The emblem draws a paused run in the waiting tone; its icon and its attention card follow.
    paused: statusTokens.paused,
  }
  const style = themeVars([['ic', tokenMap[kind]]])
  const backing = `<path d="${ICON_HEX}" fill="var(--ic)" fill-opacity=".14" stroke="var(--ic)" stroke-opacity=".55" stroke-width="1" stroke-linejoin="round"/>`
  const glyphByKind: Record<SemanticIconKind, string> = {
    pass: '<path d="M3.5 6.1L5.2 7.8L8.5 4.3" fill="none" stroke="var(--ic)" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"/>',
    ready: '<path d="M3.7 6H8.2M6.3 4.1L8.2 6L6.3 7.9" fill="none" stroke="var(--ic)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>',
    warn: '<line x1="6" y1="3.4" x2="6" y2="6.4" stroke="var(--ic)" stroke-width="1.65" stroke-linecap="round"/><circle cx="6" cy="8.45" r=".85" fill="var(--ic)"/>',
    error: '<path d="M4 4L8 8M8 4L4 8" fill="none" stroke="var(--ic)" stroke-width="1.55" stroke-linecap="round"/>',
    paused: '<rect x="4" y="3.5" width="1.5" height="5" rx=".5" fill="var(--ic)"/><rect x="6.5" y="3.5" width="1.5" height="5" rx=".5" fill="var(--ic)"/>',
    info: '<circle cx="6" cy="3.7" r=".8" fill="var(--ic)"/><line x1="6" y1="5.5" x2="6" y2="8.35" stroke="var(--ic)" stroke-width="1.5" stroke-linecap="round"/>',
  }
  const glyph = `${backing}${glyphByKind[kind]}`
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><style>${style}</style>${glyph}</svg>`
}

export function emblemStateOf(shown: Swarm): EmblemState {
  if (shown.dir === '') return 'idle'
  if (shown.isClosed) return 'closed'
  if (shown.isPaused) return 'paused'
  if (shown.attention.length > 0) return 'attention'
  if (shown.members.some(m => m.status === 'working')) return 'working'
  if (shown.members.some(m => m.status === 'coordinating')) return 'coordinating'
  // Checks queued or running, or a READY gate open: the run works though no member does (roster.ts isChecking and
  // isGating, read here off the same fields because roster.ts imports this module through graph.ts).
  if (shown.check?.state === 'queued' || shown.check?.state === 'running' || shown.gates?.length) return 'working'
  return 'idle'
}

export function verdictIconOf(label: string): 'pass' | 'ready' | 'warn' | 'error' | 'info' {
  if (label === 'VERIFIED') return 'pass'
  if (label === 'READY') return 'ready'
  if (label === 'NOT PASSED' || label === 'NOT VERIFIED') return 'error'
  if (label === 'PARTIAL PASS' || label === 'Partial pass' || label === 'REVISE' || label === 'SHUTDOWN') return 'warn'
  return 'info'
}

export function attentionIconOf(kind: string, tone: string | undefined): 'warn' | 'error' | 'paused' | 'info' {
  if (kind === 'paused' || kind === 'member_paused') return 'paused'
  if (tone === 'error') return 'error'
  if (tone === 'warning') return 'warn'
  return 'info'
}

export function detailIconOf(detail: string, status: string, isBroken: boolean): SemanticIconKind {
  if (detail.includes('NOT PASSED') || detail.includes('NOT VERIFIED') || isBroken || status === 'killed') return 'error'
  if (detail.includes('VERIFIED')) return 'pass'
  if (detail.includes('READY') || detail === 'reported ready') return 'ready'
  if (detail === 'its token budget is spent' || detail === 'its advisor calls are spent') return 'paused'
  if (detail === 'No outcome recorded') return 'info'
  return 'warn'
}

// The icon of a member's state where that state's own words are the card's line: a broken state's error, a pause's pause,
// and information for the rest — never the warn an empty detail would read as.
const STATE_ICONS = {
  coordinating: 'info', working: 'info', waiting: 'info', paused: 'paused',
  failed: 'error', stopped: 'error', unreachable: 'error', inactive: 'info',
} as const satisfies Record<StatusToken, SemanticIconKind>

export function statusIcon(status: string): SemanticIconKind {
  return STATE_ICONS[statusKey(status)]
}
