import type { SessionMessage } from 'claude-code'

import type { Swarm } from '../types'
import { boardCalls } from './command'
import { easeInOut, hashSeed, loopDelay, pickVariant, seededPhase } from './motion'
import { clean, clip, head } from './text'

export type Mood = NonNullable<Swarm['mood']>
// The board's subcommands, as tests/parity.json lists them: a word after `board.py <folder>` that is none of these
// names a file, not a board call.
export const BOARD_ACTIONS = new Set(['init', 'event', 'member', 'limit', 'grant', 'approve', 'handover', 'milestone', 'dispatch', 'plan', 'attention', 'retry', 'replace', 'post', 'read', 'show', 'ready', 'confirm',
  'revise', 'wake', 'claim', 'unclaim', 'woke', 'rearm', 'pause', 'resume', 'bind', 'restore', 'adopt', 'locate', 'agent-run', 'started', 'close', 'kill',
  'account', 'status', 'prune', 'tail', 'sync', 'export', 'verdict', 'checks'])
/** The board subcommand a Bash command runs, if it runs one. */
const boardAction = (command: string) => {
  const loose = /\bboard\.py\S*\s+\S+\s+([a-z-]+)/.exec(command)?.[1]
  return boardCalls(command)[0]?.action ?? (loose && BOARD_ACTIONS.has(loose) ? loose : undefined)
}
export function toolMood(tool: string, command = ''): Mood {
  // The board first, by its subcommand: a post that mentions tests or reading is still a post.
  const board = tool === 'Bash' ? boardAction(command) : undefined
  if (board) return ['read', 'show', 'status', 'plan', 'attention', 'wake', 'tail', 'export'].includes(board) ? 'inspect' : 'relay'
  // A command that only looks is a lookup whatever its arguments are called: `cat test.py` runs no test.
  if (tool === 'Bash' && /^(?:git (?:diff|log|show|status)|cat|rg|ls|find|grep)\b/.test(command.trim())) return 'inspect'
  if (tool === 'Bash' && /\bverify\.py\b|\b(test|pytest|vitest|jest|unittest|check|verify)\b/.test(command)) return 'verify'
  if (['Read','Grep','Glob','LSP','WebSearch','WebFetch'].includes(tool)) return 'inspect'
  if (['Write','Edit','MultiEdit','NotebookEdit','Bash'].includes(tool)) return 'build'
  if (['Agent','SendMessage','mcp__swarm__board'].includes(tool)) return 'relay'
  return 'forage'
}
// A run of tool calls as one line, by what they did, as the desktop app folds them: "Searched code, read 13 files, 1 failed".
export function toolSummary(uses: readonly { tool: string; input?: Record<string, unknown>; isError?: true }[]): string {
  const counts = new Map<string, number>()
  for (const { tool, input } of uses) {
    const command = tool === 'Bash' ? String(input?.command ?? '') : ''
    const mood = toolMood(tool, command)
    // First match wins: a board command is "used the board" before the shell or its mood names it.
    const ladder = [
      [tool === 'Read', 'read|file'],
      [tool === 'Grep' || tool === 'Glob', 'searched code|'],
      [tool === 'mcp__swarm__board' || Boolean(command && boardAction(command)), 'used the board|'],
      [mood === 'verify', 'ran|check'],
      [tool === 'Bash', 'ran|command'],
      [mood === 'build', 'edited|file'],
      [tool === 'Agent', 'started|agent'],
      [mood === 'relay', 'sent|message'],
      [mood === 'inspect', 'made|lookup'],
    ] as const satisfies readonly (readonly [boolean, string])[]
    const what = ladder.find(([matches]) => matches)?.[1] ?? 'made|other call'
    counts.set(what, (counts.get(what) ?? 0) + 1)
  }
  const parts = [...counts].map(([what, n]) => {
    const [verb, noun] = what.split('|')
    return noun ? `${verb} ${n} ${noun}${n === 1 ? '' : 's'}` : `${verb}`
  })
  const failed = uses.filter(use => use.isError).length
  if (failed > 0) parts.push(`${failed} failed`)
  const line = parts.join(', ')
  return line.charAt(0).toUpperCase() + line.slice(1)
}
type SceneMood = 'sleep' | 'forage' | 'inspect' | 'build' | 'verify' | 'relay' | 'paused' | 'attention'

const scenes: Record<SceneMood, readonly [readonly [number, number][], readonly [number, number][]]> = {
  sleep: [[[0, 0]], [[0, 0]]],
  paused: [[[0, 0]], [[0, 0]]],
  attention: [[[0, 0], [1, -1], [2, -1], [1, 0], [0, 0], [1, 0]], [[0, 0], [-1, 1], [-2, 1], [-1, 0], [0, 0], [-1, 0]]],
  inspect: [[[0, 0], [1, -1], [2, -1], [3, -2], [2, -1], [1, 0], [0, 1], [0, 0]], [[0, 0], [-1, 0], [-2, 1], [-1, 1], [0, 1], [0, 0], [-1, -1], [0, -1]]],
  build: [[[0, 0], [1, -1], [2, -2], [2, -3], [1, -2], [1, -1], [0, -1], [0, 0]], [[0, 0], [-1, -1], [-2, -1], [-3, 0], [-2, 1], [-1, 1], [0, 1], [0, 0]]],
  verify: [[[0, 0], [1, 0], [2, -1], [2, 0], [1, 1], [0, 1]], [[0, 0], [0, -1], [0, -2], [0, -3], [0, -2], [0, -1]]],
  relay: [[[0, 0], [1, -1], [2, -1], [3, -2], [2, -2], [1, -1], [0, 0], [0, 1]], [[0, 0], [-1, 1], [-2, 1], [-3, 2], [-2, 2], [-1, 1], [0, 0], [0, -1]]],
  forage: [[[0, 0], [1, -1], [2, -2], [3, -2], [2, -1], [1, 0], [0, 1], [0, 0]], [[0, 0], [-1, 1], [-2, 2], [-2, 1], [-1, 0], [0, -1], [0, 0], [-1, 0]]],
}

const HIVE_TOKENS =
  'svg{--wing:#4b8f91;--honey:#e8a848;--ink:#362218;--wax:#b46b46;--ok:#2d8a56;--spark:#f5cc66;--warn:#966919}' +
  '@media(prefers-color-scheme:dark){svg:not([data-mode=light]){--wing:#99c8c8;--honey:#f2bd6a;--ink:#2e1d14;--wax:#c9835b;--ok:#4cc480;--spark:#fde08d;--warn:#e0ae4f}}' +
  'svg[data-mode=dark]{--wing:#99c8c8;--honey:#f2bd6a;--ink:#2e1d14;--wax:#c9835b;--ok:#4cc480;--spark:#fde08d;--warn:#e0ae4f}' +
  '@supports(color:color(display-p3 1 0 0)){' +
  'svg{--wing:color(display-p3 .3602 .5544 .5647);--honey:color(display-p3 .8721 .6692 .3511);--ink:color(display-p3 .2003 .1367 .1005);--wax:color(display-p3 .6663 .4331 .3019);--ok:color(display-p3 .2864 .5337 .3551);--spark:color(display-p3 .9349 .8060 .4617);--warn:color(display-p3 .5620 .4192 .1691)}' +
  '@media(prefers-color-scheme:dark){svg:not([data-mode=light]){--wing:color(display-p3 .6379 .7791 .7816);--honey:color(display-p3 .9166 .7493 .4652);--ink:color(display-p3 .1705 .1165 .0841);--wax:color(display-p3 .7489 .5259 .3836);--ok:color(display-p3 .4333 .7586 .5248);--spark:color(display-p3 .9733 .8825 .5954);--warn:color(display-p3 .8479 .6901 .3727)}}' +
  'svg[data-mode=dark]{--wing:color(display-p3 .6379 .7791 .7816);--honey:color(display-p3 .9166 .7493 .4652);--ink:color(display-p3 .1705 .1165 .0841);--wax:color(display-p3 .7489 .5259 .3836);--ok:color(display-p3 .4333 .7586 .5248);--spark:color(display-p3 .9733 .8825 .5954);--warn:color(display-p3 .8479 .6901 .3727)}}'

type ThemeGroup = readonly [light: string, dark: string, lightP3: string, darkP3: string]

// Split by usage so each member bee emits only the CSS variables it references, keeping multi-member pane payloads compact.
const BEE_BASE_TOKENS: ThemeGroup = [
  '--wing-front:#7bc2c6;--wing-back:#4b8f91;--wing-edge:#31676a;--glint:#f2fcfc;--honey:#e8a848;--spark:#f7d26f;--stripe:#362218;--antennae:#4a3022;--ink:#2e1d14;--blush:#f29b91',
  '--wing-front:#bee4e6;--wing-back:#99c8c8;--wing-edge:#53888b;--glint:#f7ffff;--honey:#f2bd6a;--spark:#fde08d;--stripe:#2a1911;--antennae:#7a675a;--ink:#21140d;--blush:#f5a49a',
  '--wing-front:color(display-p3 .5456 .7536 .7715);--wing-back:color(display-p3 .3602 .5544 .5647);--wing-edge:color(display-p3 .2461 .3990 .4122);--glint:color(display-p3 .9561 .9870 .9876);--honey:color(display-p3 .8720 .6692 .3511);--spark:color(display-p3 .9450 .8289 .4926);--stripe:color(display-p3 .2002 .1367 .1005);--antennae:color(display-p3 .2752 .1926 .1423);--ink:color(display-p3 .1705 .1165 .0841);--blush:color(display-p3 .9005 .6233 .5809)',
  '--wing-front:color(display-p3 .7743 .8897 .8990);--wing-back:color(display-p3 .6379 .7791 .7816);--wing-edge:color(display-p3 .3732 .5280 .5414);--glint:color(display-p3 .9743 .9990 .9995);--honey:color(display-p3 .9166 .7493 .4652);--spark:color(display-p3 .9732 .8825 .5955);--stripe:color(display-p3 .1550 .1009 .0719);--antennae:color(display-p3 .4663 .4067 .3595);--ink:color(display-p3 .1218 .0806 .0553);--blush:color(display-p3 .9147 .6570 .6153)',
]
const BEE_CROWN_TOKENS: ThemeGroup = [
  '--crown-tip:#e6a422;--crown-base:#b87414;--crown-gem:#d94f5c',
  '--crown-tip:#fde08d;--crown-base:#d99a32;--crown-gem:#f06d7a',
  '--crown-tip:color(display-p3 .8633 .6539 .2600);--crown-base:color(display-p3 .6838 .4670 .1800);--crown-gem:color(display-p3 .7885 .3469 .3734)',
  '--crown-tip:color(display-p3 .9732 .8825 .5955);--crown-base:color(display-p3 .8141 .6143 .2812);--crown-gem:color(display-p3 .8776 .4575 .4881)',
]
const BEE_STATUS_TOKENS: Partial<Record<BeeStatus, ThemeGroup>> = {
  'not started': [
    '--warn:#966919;--brood-body:#b3a590;--brood-honey:#dfb96e;--brood-stripe:#553f2e;--brood-wing-f:#7da1a2;--brood-wing-b:#638a8c;--brood-wing-e:#446567',
    '--warn:#e0ae4f;--brood-body:#b8ab98;--brood-honey:#e5c882;--brood-stripe:#402d1f;--brood-wing-f:#a7c6c6;--brood-wing-b:#8db1b2;--brood-wing-e:#5e8082',
    '--warn:color(display-p3 .5619 .4192 .1691);--brood-body:color(display-p3 .6926 .6490 .5739);--brood-honey:color(display-p3 .8505 .7311 .4728);--brood-stripe:color(display-p3 .3200 .2505 .1898);--brood-wing-f:color(display-p3 .5189 .6273 .6329);--brood-wing-b:color(display-p3 .4206 .5370 .5462);--brood-wing-e:color(display-p3 .2947 .3926 .4015)',
    '--warn:color(display-p3 .8479 .6901 .3728);--brood-body:color(display-p3 .7129 .6724 .6043);--brood-honey:color(display-p3 .8792 .7884 .5454);--brood-stripe:color(display-p3 .2396 .1795 .1296);--brood-wing-f:color(display-p3 .6786 .7728 .7746);--brood-wing-b:color(display-p3 .5813 .6900 .6956);--brood-wing-e:color(display-p3 .3964 .4982 .5072)',
  ],
  paused: [
    '--warn:#966919',
    '--warn:#e0ae4f',
    '--warn:color(display-p3 .5619 .4192 .1691)',
    '--warn:color(display-p3 .8479 .6901 .3728)',
  ],
  killed: [
    '--retired-body:#969089;--retired-honey:#c9c2b6;--retired-stripe:#433e38;--retired-wing-f:#c2cfd1;--retired-wing-b:#9eb0b3;--retired-wing-e:#5b696c;--retired-ant:#5c5852;--retired-ink:#272420',
    '--retired-body:#8d8881;--retired-honey:#cfc9be;--retired-stripe:#38332e;--retired-wing-f:#cad6d8;--retired-wing-b:#a1b2b5;--retired-wing-e:#606f72;--retired-ant:#77726a;--retired-ink:#221e1a',
    '--retired-body:color(display-p3 .5841 .5655 .5402);--retired-honey:color(display-p3 .7835 .7617 .7186);--retired-stripe:color(display-p3 .2594 .2438 .2222);--retired-wing-f:color(display-p3 .7702 .8101 .8181);--retired-wing-b:color(display-p3 .6329 .6880 .6998);--retired-wing-e:color(display-p3 .3673 .4101 .4217);--retired-ant:color(display-p3 .3581 .3456 .3241);--retired-ink:color(display-p3 .1509 .1416 .1272)',
    '--retired-body:color(display-p3 .5495 .5340 .5088);--retired-honey:color(display-p3 .8077 .7890 .7495);--retired-stripe:color(display-p3 .2163 .2007 .1826);--retired-wing-f:color(display-p3 .8008 .8377 .8456);--retired-wing-b:color(display-p3 .6439 .6960 .7077);--retired-wing-e:color(display-p3 .3877 .4335 .4451);--retired-ant:color(display-p3 .4633 .4477 .4190);--retired-ink:color(display-p3 .1307 .1182 .1038)',
  ],
  stopped: [
    '--stop:#b85334',
    '--stop:#ea8662',
    '--stop:color(display-p3 .6723 .3484 .2367)',
    '--stop:color(display-p3 .8645 .5447 .4135)',
  ],
  failed: [
    '--err:#c54451',
    '--err:#eb6f7a',
    '--err:color(display-p3 .7149 .3024 .3294)',
    '--err:color(display-p3 .8605 .4629 .4878)',
  ],
  unreachable: [
    '--unreach:#9a5b7a',
    '--unreach:#d68fb2',
    '--unreach:color(display-p3 .5697 .3685 .4735)',
    '--unreach:color(display-p3 .7988 .5729 .6920)',
  ],
}

function beeTokens(effective: BeeStatus, hasCrown: boolean): string {
  const groups: ThemeGroup[] = [BEE_BASE_TOKENS]
  if (hasCrown) groups.push(BEE_CROWN_TOKENS)
  const extra = BEE_STATUS_TOKENS[effective]
  if (extra) groups.push(extra)
  const light = groups.map(g => g[0]).join(';')
  const dark = groups.map(g => g[1]).join(';')
  const lightP3 = groups.map(g => g[2]).join(';')
  const darkP3 = groups.map(g => g[3]).join(';')
  return (
    `svg{${light}}` +
    `@media(prefers-color-scheme:dark){svg:not([data-mode=light]){${dark}}}` +
    `svg[data-mode=dark]{${dark}}` +
    `@supports(color:color(display-p3 1 0 0)){` +
    `svg{${lightP3}}` +
    `@media(prefers-color-scheme:dark){svg:not([data-mode=light]){${darkP3}}}` +
    `svg[data-mode=dark]{${darkP3}}}`
  )
}

const hiveWingFrames =
  '@keyframes hw-up{0%{opacity:1}50%,100%{opacity:0}}' +
  '@keyframes hw-dn{0%{opacity:0}50%,100%{opacity:1}}'

function beeBody(resting: boolean): string {
  const wings = resting
    ? '<path fill="var(--wing)" fill-opacity=".9" d="M2 1h2v1H2zM5 1h2v1H5z"/>'
    : '<g class="hw-a"><path fill="var(--wing)" fill-opacity=".92" d="M2 0h2v2H2zM5 0h2v2H5z"/><path fill="#fff" fill-opacity=".45" d="M2 0h1v1H2zM5 0h1v1H5z"/></g>' +
      '<g class="hw-b"><path fill="var(--wing)" fill-opacity=".86" d="M1 1h2v1H1zM4 1h3v1H4z"/></g>'
  return wings +
    '<path fill="var(--honey)" d="M1 2h6v1h1v2H7v1H2V5H0V3h1z"/>' +
    '<path fill="var(--spark)" fill-opacity=".42" d="M2 2h4v1H2z"/>' +
    `<path fill="var(--ink)" d="M1 3h1v2H1zM3 2h1v4H3z${resting ? 'M5 4h2v1H5z' : 'M6 3h1v1H6z'}"/>`
}

// Integer-pixel stepped flight path: every frame lands on whole art pixels with zero sub-pixel blur or loop seam jump.
function stepOrbit(points: readonly (readonly [number, number])[]): string {
  const n = points.length
  return points
    .map(([x, y], i) => `${Math.round((i * 1000) / n) / 10}%{transform:translate(${x}px,${y}px)}`)
    .join('')
}

function sleepMarks(elapsed: number, moodPhase: number): { style: string; art: string } {
  const duration = 3600
  return {
    style:
      '.sleep-mark{fill:var(--wing);opacity:0;--peak:.92}.sleep-mark-small{--peak:.62}' +
      `.sleep-mark{animation:doze ${duration}ms ${STEP} ${loopDelay(elapsed, duration, 460 + moodPhase)} infinite}` +
      `.sleep-mark-small{animation-delay:${loopDelay(elapsed, duration, 1760 + moodPhase)}}` +
      `.sleep-mark-left{animation-delay:${loopDelay(elapsed, duration, 2540 + moodPhase)}}` +
      `.bee{animation:rest 3600ms ${STEP} ${loopDelay(elapsed, 3600, moodPhase)} infinite}` +
      `.right{animation-delay:${loopDelay(elapsed, 3600, 1200 + moodPhase)}}` +
      '@keyframes doze{0%,88%,100%{opacity:0;transform:translate(0,1px)}16%{opacity:var(--peak);transform:translate(0,0)}44%{opacity:var(--peak);transform:translate(1px,-1px)}70%{opacity:.45;transform:translate(1px,-2px)}}' +
      '@keyframes rest{0%,100%{transform:translateY(0)}50%{transform:translateY(1px)}}' +
      '@media(prefers-reduced-motion:reduce){.sleep-mark,.bee{animation:none!important}.sleep-mark{opacity:0}}',
    // Symmetric Zzz above the sleeping bees, clear of the skep (14..30) even at peak drift.
    art:
      '<g transform="translate(6 8)"><path class="sleep-mark sleep-mark-small sleep-mark-left" d="M0 0h3v1H0zM2 1h1v1H2zM1 2h1v1H1zM0 3h3v1H0z"/></g>' +
      '<g transform="translate(31 7)"><path class="sleep-mark" d="M0 0h5v1H0zM3 1h1v1H3zM2 2h1v1H2zM1 3h1v1H1zM0 4h5v1H0z"/></g>' +
      '<g transform="translate(37 4)"><path class="sleep-mark sleep-mark-small" d="M0 0h4v1H0zM2 1h1v1H2zM1 2h1v1H1zM0 3h4v1H0z"/></g>',
  }
}

export const MEMBER_BEE_SIZE = { width: 24, height: 16 } as const

type BeeStatus = keyof typeof BEE_VARIANTS
type WingPose = 'spread' | 'folded' | 'drooped'
type EyePose = 'open' | 'sleep' | 'calm' | 'flat' | 'wince' | 'search' | 'retired'

const isBeeStatus = (status: string): status is BeeStatus => Object.hasOwn(BEE_VARIANTS, status)

// Kept through a pause, as the status dot and the graph keep them: a member the run lost contact with is still lost,
// and one never started has no work for the pause to stop.
const KEPT_THROUGH_PAUSE: ReadonlySet<BeeStatus> = new Set(['killed', 'closed', 'failed', 'stopped', 'unreachable', 'not started'])
/** Whether a run's pause leaves this status as it is: the bee, the member card and its status dot all ask this one rule. */
export const keptThroughPause = (status: string): boolean => isBeeStatus(status) && KEPT_THROUGH_PAUSE.has(status)

const WING_POSES = {
  working: 'spread',
  coordinating: 'spread',
  failed: 'spread',
  unreachable: 'spread',
  stopped: 'drooped',
  killed: 'drooped',
  waiting: 'folded',
  'not started': 'folded',
  paused: 'folded',
  closed: 'folded',
} as const satisfies Record<BeeStatus, WingPose>

const EYE_POSES = {
  working: 'open',
  coordinating: 'open',
  waiting: 'sleep',
  closed: 'sleep',
  'not started': 'calm',
  paused: 'calm',
  stopped: 'flat',
  failed: 'wince',
  unreachable: 'search',
  killed: 'retired',
} as const satisfies Record<BeeStatus, EyePose>

// Crisp 24x16 pixel-art geometry on a uniform 2-unit grid inside viewBox="0 0 48 32" (same 2 CSS px/art-pixel scale as hiveArt).
// Seamless merged polygons + integer-pixel stepped animations guarantee razor-sharp pixel edges on every frame.
const BEE_OUTLINE = 'M12 10H30V12H32V14H34V16H36V18H38V20H36V22H34V24H32V26H30V28H12V26H10V24H8V14H10V12H12Z'
const BEE_BODY_FILL = 'M12 12H30V14H32V16H34V18H36V20H34V22H32V24H30V26H12V24H10V14H12Z'
const BEE_SHADE_TOP = 'M12 12H30V14H14V16H10V14H12Z'
const BEE_SHADE_BOTTOM = 'M10 22H32V24H30V26H12V24H10Z'
const BEE_BLUSH = 'M10 20h4v2h-4z'
const BEE_STINGER = 'M38 18h2v2h-2z'
const BEE_STRIPE_MAIN = 'M20 14h4v12h-4zM28 14h4v10h-2v2h-2z'
const BEE_STRIPE_TOP = 'M20 12h4v2h-4zM28 12h2v2h-2z'
const BEE_ANTENNAE = 'M8 6h2v2H8zM10 8h2v4h-2zM12 6h2v2h-2zM14 8h2v2h-2z'
const BEE_CROWN =
  '<g class="bee-crown">' +
  '<path class="bee-crown-base" fill="var(--crown-base)" d="M10 8h10v2H10z"/>' +
  '<path class="bee-crown-tip" fill="var(--crown-tip)" d="M14 4h2v4h-2zM10 6h2v2h-2zM18 6h2v2h-2z"/>' +
  '<path class="bee-crown-gem" fill="var(--crown-gem)" d="M14 8h2v2h-2z"/>' +
  '</g>'

// Hand-drawn pixel wing frames (no rotated/squished CSS distortion): primary poses plus mid/down flap frames.
const WING_FRONT: Record<WingPose, string> = {
  spread:
    '<path class="wing-edge" fill="var(--wing-edge)" d="M22 2H28V4H30V10H28V12H24V10H22V8H20V4H22Z"/>' +
    '<path class="wing-front" fill="var(--wing-front)" d="M22 4H28V10H24V8H22Z"/>' +
    '<path class="wing-glint" fill="var(--glint)" d="M22 4h2v2h-2z"/>',
  folded:
    '<path class="wing-edge" fill="var(--wing-edge)" d="M24 6H32V8H34V10H32V12H24V10H22V8H24Z"/>' +
    '<path class="wing-front" fill="var(--wing-front)" d="M24 8h8v2h-8z"/>' +
    '<path class="wing-glint" fill="var(--glint)" d="M24 8h2v2h-2z"/>',
  drooped:
    '<path class="wing-edge" fill="var(--wing-edge)" d="M24 8H30V10H34V12H36V14H34V16H26V14H24V12H22V10H24Z"/>' +
    '<path class="wing-front" fill="var(--wing-front)" d="M24 10H30V12H34V14H26V12H24Z"/>' +
    '<path class="wing-glint" fill="var(--glint)" fill-opacity=".55" d="M24 10h4v2h-4z"/>',
}

const WING_BACK: Record<WingPose, string> = {
  spread:
    '<path class="wing-edge" fill="var(--wing-edge)" d="M28 2H34V4H36V8H34V10H32V12H28V10H26V4H28Z"/>' +
    '<path class="wing-back" fill="var(--wing-back)" d="M28 4H34V8H32V10H28Z"/>' +
    '<path class="wing-glint wing-glint-back" fill="var(--glint)" d="M28 4h2v2h-2z"/>',
  folded:
    '<path class="wing-edge" fill="var(--wing-edge)" d="M28 4H34V6H36V8H34V10H28V8H26V6H28Z"/>' +
    '<path class="wing-back" fill="var(--wing-back)" d="M28 6h6v2h-6z"/>' +
    '<path class="wing-glint wing-glint-back" fill="var(--glint)" d="M28 6h2v2h-2z"/>',
  drooped:
    '<path class="wing-edge" fill="var(--wing-edge)" d="M28 6H34V8H36V10H38V12H36V14H30V12H28Z"/>' +
    '<path class="wing-back" fill="var(--wing-back)" d="M28 8H34V10H36V12H30V10H28Z"/>',
}

const WING_FRONT_MID =
  '<path class="wing-edge" fill="var(--wing-edge)" d="M22 4H30V6H32V10H30V12H24V10H22V8H20V6H22Z"/>' +
  '<path class="wf-alt wing-front" fill="var(--wing-front)" d="M22 6H30V10H24V8H22Z"/>' +
  '<path class="wing-glint" fill="var(--glint)" d="M24 6h4v2h-4z"/>'

const WING_BACK_MID =
  '<path class="wing-edge" fill="var(--wing-edge)" d="M28 4H36V6H38V10H34V12H28V10H26V6H28Z"/>' +
  '<path class="wb-alt wing-back" fill="var(--wing-back)" d="M28 6H36V8H34V10H28Z"/>' +
  '<path class="wing-glint wing-glint-back" fill="var(--glint)" d="M30 6h4v2h-4z"/>'

const WING_FRONT_DOWN =
  '<path class="wing-glint" fill="var(--glint)" fill-opacity=".42" d="M22 4h6v2h-6z"/>' +
  '<path class="wing-edge" fill="var(--wing-edge)" d="M24 8H32V10H34V12H32V14H24V12H22V10H24Z"/>' +
  '<path class="wf-alt wing-front" fill="var(--wing-front)" d="M24 10h8v2h-8z"/>' +
  '<path class="wing-glint" fill="var(--glint)" d="M26 10h4v2h-4z"/>'

const WING_BACK_DOWN =
  '<path class="wing-glint wing-glint-back" fill="var(--glint)" fill-opacity=".34" d="M28 4h6v2h-6z"/>' +
  '<path class="wing-edge" fill="var(--wing-edge)" d="M28 6H36V8H38V10H36V12H28V10H26V8H28Z"/>' +
  '<path class="wb-alt wing-back" fill="var(--wing-back)" d="M28 8h8v2h-8z"/>'

const EYES: Record<EyePose, string> = {
  open: '<path fill="var(--ink)" d="M12 16h4v4h-4z"/><path fill="#fff" d="M12 16h2v2h-2z"/>',
  sleep: '<path fill="var(--ink)" d="M12 18h4v2h-4z"/>',
  calm: '<path fill="var(--ink)" d="M12 16h4v2h-4z"/>',
  flat: '<path fill="var(--ink)" d="M12 16h6v2h-6z"/>',
  wince: '<path fill="var(--ink)" d="M12 14h2v2h-2zM14 16h2v2h-2zM12 18h2v2h-2z"/>',
  search: '<path fill="var(--ink)" d="M12 16h4v4h-4z"/><path fill="#fff" d="M14 16h2v2h-2z"/>',
  retired: '<path fill="var(--retired-ink)" d="M12 14h2v2h-2zM16 14h2v2h-2zM14 16h2v2h-2zM12 18h2v2h-2zM16 18h2v2h-2z"/>',
}

// Uniform 2-unit pixel-art status badges inside upper-right slot (x=36..46, y=2..10) and base cradles (y=28..30).
const BADGE_RETIRED =
  '<path class="bee-fx retire-badge" fill="var(--retired-body)" d="M40 2h4v2h-4zM38 4h2v4h-2zM44 4h2v4h-2zM40 8h4v2h-4z"/>' +
  '<path class="bee-fx retire-badge" fill="var(--retired-stripe)" d="M42 4h2v2h-2zM40 6h2v2h-2z"/>'
const BADGE_COMB_SEAL =
  '<path class="bee-fx comb-seal" fill="var(--honey)" fill-opacity=".28" d="M40 4h4v4h-4z"/>' +
  '<path class="bee-fx comb-seal" fill="var(--honey)" d="M40 2h4v2h-4zM38 4h2v4h-2zM44 4h2v4h-2zM40 8h4v2h-4z"/>'
const BADGE_SIGNAL =
  '<path class="bee-fx sig-pip" fill="var(--unreach)" d="M40 2h4v2h-4zM38 4h2v2h-2zM44 4h2v2h-2zM41 6h2v2h-2z"/>'
const CRADLE_BROOD =
  '<path class="bee-fx brood-cradle" fill="var(--warn)" fill-opacity=".85" d="M12 28h4v2h-4zM20 28h4v2h-4zM28 28h4v2h-4z"/>'
const CRADLE_CLOSED =
  '<path class="bee-fx arch-cradle" fill="var(--honey)" fill-opacity=".75" d="M12 28h20v2H12z"/>'

interface BeeContext {
  readonly hasCrown: boolean
  /** A base loop length nudged per member, so a pane of bees never moves in lockstep. */
  readonly jitter: (base: number) => number
  /** The animation-delay that puts this member's loop at its seeded phase for the current time. */
  readonly delay: (duration: number, salt: string | number, extraOffset?: number) => string
}

/**
 * What one status variant changes on the shared sprite. `extraStyle`, `extraDefs` and `extraInner` append to the
 * status tokens, the body clip path and the crown; every other field replaces an empty default or the status pose.
 */
interface BeeParts {
  readonly extraStyle?: string
  readonly extraDefs?: string
  readonly extraInner?: string
  readonly motionStyle?: string
  readonly backFx?: string
  readonly frontFx?: string
  readonly sheenFx?: string
  readonly reduceOverrides?: string
  readonly wingFront?: string
  readonly wingBack?: string
  readonly eyeAlt?: string
}

type BeeVariant = (ctx: BeeContext) => BeeParts
// Non-empty, so a status always has a first variant to fall back on.
type BeeVariants = readonly [BeeVariant, ...BeeVariant[]]

interface Flight {
  readonly css: string
  readonly flapDur: number
}

const STEP = 'steps(1,end)'
// A member's loop runs at 93–107% of its base length, never under 80 ms.
const MIN_LOOP_MS = 80
const JITTER_FLOOR = 0.93
const JITTER_STEPS = 15
const PERCENT = 100
const FLAPPING_FRONT = `<g class="wf-a">${WING_FRONT.spread}</g><g class="wf-b">${WING_FRONT_MID}</g><g class="wf-c">${WING_FRONT_DOWN}</g>`
const FLAPPING_BACK = `<g class="wb-a">${WING_BACK.spread}</g><g class="wb-b">${WING_BACK_MID}</g><g class="wb-c">${WING_BACK_DOWN}</g>`
const BLINKING_EYES = `<g class="bee-fx eye-alt">${EYES.sleep}</g>`
const WAITING_BOB = '@keyframes w-bob{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}'

/**
 * The three-frame wing flap and the blink a flying bee shares, named `<prefix>-flap-*` and `<prefix>-blink-*`.
 * `rules` go after the flap and blink rules, `keyframes` after their keyframes, in the order the sprite always emitted.
 */
function flight(prefix: string, ctx: BeeContext, flapBase: number, blinkBase: number, rules = '', keyframes = ''): Flight {
  const flapDur = ctx.jitter(flapBase)
  const blinkDur = ctx.jitter(blinkBase)
  const left = ctx.delay(flapDur, 'fl')
  const right = ctx.delay(flapDur, 'fl', Math.round(flapDur / 4))
  const blink = ctx.delay(blinkDur, 'bl')
  return {
    flapDur,
    css:
      `.wf-a{animation:${prefix}-flap-l ${flapDur}ms ${STEP} ${left} infinite}` +
      `.wf-b{animation:${prefix}-flap-lm ${flapDur}ms ${STEP} ${left} infinite}` +
      `.wf-c{animation:${prefix}-flap-ld ${flapDur}ms ${STEP} ${left} infinite}` +
      `.wb-a{animation:${prefix}-flap-r ${flapDur}ms ${STEP} ${right} infinite}` +
      `.wb-b{animation:${prefix}-flap-rm ${flapDur}ms ${STEP} ${right} infinite}` +
      `.wb-c{animation:${prefix}-flap-rd ${flapDur}ms ${STEP} ${right} infinite}` +
      `.bee-eyes{animation:${prefix}-blink-a ${blinkDur}ms ${STEP} ${blink} infinite}` +
      `.eye-alt{animation:${prefix}-blink-b ${blinkDur}ms ${STEP} ${blink} infinite}` +
      rules +
      `@keyframes ${prefix}-flap-l{0%{opacity:1}25%,100%{opacity:0}}` +
      `@keyframes ${prefix}-flap-lm{0%,50%,100%{opacity:0}25%,75%{opacity:1}}` +
      `@keyframes ${prefix}-flap-ld{0%,75%,100%{opacity:0}50%{opacity:1}}` +
      `@keyframes ${prefix}-flap-r{0%{opacity:1}25%,100%{opacity:0}}` +
      `@keyframes ${prefix}-flap-rm{0%,50%,100%{opacity:0}25%,75%{opacity:1}}` +
      `@keyframes ${prefix}-flap-rd{0%,75%,100%{opacity:0}50%{opacity:1}}` +
      `@keyframes ${prefix}-blink-a{0%,96%,100%{opacity:1}92%{opacity:0}}` +
      `@keyframes ${prefix}-blink-b{0%,96%,100%{opacity:0}92%{opacity:1}}` +
      keyframes,
  }
}

/** A working variant: wings mid-flap and blinking eyes, plus what `build` adds over the shared flight. */
function working(build: (ctx: BeeContext, flutter: Flight) => BeeParts): BeeVariant {
  return ctx => ({
    wingFront: FLAPPING_FRONT,
    wingBack: FLAPPING_BACK,
    eyeAlt: BLINKING_EYES,
    extraStyle: '.wf-b,.wf-c,.wb-b,.wb-c,.eye-alt{opacity:0}',
    ...build(ctx, flight('w', ctx, 260, 3400)),
  })
}

const COORDINATOR_GLOW =
  '<radialGradient id="bg"><stop offset="0%" stop-color="var(--spark)" stop-opacity=".44"/>' +
  '<stop offset="68%" stop-color="var(--honey)" stop-opacity=".14"/><stop offset="100%" stop-color="var(--honey)" stop-opacity="0"/></radialGradient>'
const COORDINATOR_AURA = '<ellipse class="bee-fx aura" cx="22" cy="18" rx="18" ry="12" fill="url(#bg)"/>'

/** A coordinating variant: the working flight slowed down under a pulsing aura, plus what `build` adds. */
function coordinating(build: (ctx: BeeContext, wings: string, auraDur: number) => BeeParts): BeeVariant {
  return ctx => {
    const auraDur = ctx.jitter(1800)
    const { css } = flight(
      'c', ctx, 340, 3800,
      `.aura{transform-origin:22px 18px;animation:c-aura ${auraDur}ms ${easeInOut} ${ctx.delay(auraDur, 'au')} infinite}`,
      '@keyframes c-aura{0%,100%{opacity:.32;transform:scale(.88)}50%{opacity:.88;transform:scale(1.12)}}',
    )
    return {
      wingFront: FLAPPING_FRONT,
      wingBack: FLAPPING_BACK,
      eyeAlt: BLINKING_EYES,
      extraStyle: '.wf-b,.wf-c,.wb-b,.wb-c,.eye-alt,.crown-glint{opacity:0}',
      extraDefs: COORDINATOR_GLOW,
      backFx: COORDINATOR_AURA,
      ...build(ctx, css, auraDur),
    }
  }
}

/** Variants of one status that share a loop length and fixed parts; a variant's own fields replace the shared ones. */
function sharing(base: number, shared: (ctx: BeeContext) => BeeParts): (build: (ctx: BeeContext, dur: number) => BeeParts) => BeeVariant {
  return build => ctx => ({ ...shared(ctx), ...build(ctx, ctx.jitter(base)) })
}

// Desaturated warm wax brood-honey palette (>= 3:1 contrast) — no opacity:.5 washout and no enclosing hexagon.
const broodStyle = (hasCrown: boolean): string =>
  '.bee-body{fill:var(--brood-body)}.bee-band-stripe{fill:var(--brood-stripe)}' +
  '.wing-front{fill:var(--brood-wing-f)}.wing-back{fill:var(--brood-wing-b)}.wing-edge{fill:var(--brood-wing-e)}.bee-blush{opacity:.4}' +
  (hasCrown ? '.bee-crown-tip{fill:var(--brood-honey)}.bee-crown-base{fill:var(--brood-body)}.bee-crown-gem{fill:var(--brood-stripe)}' : '')

// Desaturated stone-ash body with distinct cool misty-silver drooped wings (>= 3:1 contrast, no opacity:.5 washout).
const retiredStyle = (hasCrown: boolean): string =>
  '.bee-body{fill:var(--retired-body)}.bee-band-stripe{fill:var(--retired-stripe)}' +
  '.wing-front{fill:var(--retired-wing-f)}.wing-back{fill:var(--retired-wing-b)}.wing-edge{fill:var(--retired-wing-e)}' +
  '.bee-antennae path{fill:var(--retired-ant)}.bee-blush{opacity:0}' +
  (hasCrown ? '.bee-crown-tip{fill:var(--retired-honey)}.bee-crown-base{fill:var(--retired-body)}.bee-crown-gem{fill:var(--retired-stripe)}' : '')

const notStarted = sharing(2000, ctx => ({ extraStyle: broodStyle(ctx.hasCrown), backFx: CRADLE_BROOD }))
const paused = sharing(2200, () => ({
  extraStyle: '.stasis-bar{fill:var(--warn)}',
  frontFx:
    '<rect class="bee-fx stasis-bar b1" x="39" y="4" width="2" height="6"/>' +
    '<rect class="bee-fx stasis-bar b2" x="43" y="4" width="2" height="6"/>',
}))
const closed = sharing(2400, () => ({ backFx: CRADLE_CLOSED, frontFx: BADGE_COMB_SEAL }))
const killed = sharing(2400, ctx => ({ extraStyle: retiredStyle(ctx.hasCrown), frontFx: BADGE_RETIRED }))
const stopped = sharing(1800, () => ({ frontFx: '<rect class="bee-fx stop-badge" x="39" y="4" width="6" height="6" fill="var(--stop)"/>' }))
const ERR_MARK = '<path class="bee-fx err-mark" fill="var(--err)" d="M41 3h2v4h-2zM41 9h2v2h-2z"/>'
const failed = sharing(1500, () => ({ frontFx: ERR_MARK }))
const unreachable = sharing(1700, () => ({}))
const waiting = (base: number): ((build: (ctx: BeeContext, dur: number) => BeeParts) => BeeVariant) => sharing(base, () => ({}))

// The one list of statuses a member bee draws, each with its pixel-stepped motion variants: BeeStatus, its guard
// and the variant a member gets all derive from these keys and lists.
const BEE_VARIANTS = {
  working: [
    working((ctx, { css }) => {
      const hoverDur = ctx.jitter(1500)
      const fxDur = ctx.jitter(1400)
      return {
        motionStyle:
          `.bee-hover{animation:w-dart ${hoverDur}ms ${STEP} ${ctx.delay(hoverDur, 'hv')} infinite}` +
          css +
          `.spark{animation:w-spark ${fxDur}ms ${STEP} ${ctx.delay(fxDur, 'fx')} infinite}` +
          `.s2{animation-delay:${ctx.delay(fxDur, 'fx', 460)}}.s3{animation-delay:${ctx.delay(fxDur, 'fx', 920)}}` +
          '@keyframes w-dart{0%{transform:translate(0,-2px)}12.5%{transform:translate(1px,-1px)}25%{transform:translate(2px,0)}37.5%{transform:translate(1px,1px)}50%{transform:translate(0,2px)}62.5%{transform:translate(-1px,1px)}75%{transform:translate(-2px,0)}87.5%{transform:translate(-1px,-1px)}}' +
          '@keyframes w-spark{0%{opacity:0;transform:translateY(2px)}16%{opacity:1;transform:translateY(0)}42%{opacity:1;transform:translateY(-2px)}68%{opacity:.65;transform:translateY(-4px)}86%,100%{opacity:0;transform:translateY(-5px)}}',
        frontFx:
          '<rect class="bee-fx spark s1" x="3" y="9" width="2" height="2" fill="var(--spark)"/>' +
          '<rect class="bee-fx spark s2" x="42" y="8" width="2" height="2" fill="var(--spark)"/>' +
          '<rect class="bee-fx spark s3" x="40" y="22" width="2" height="2" fill="var(--honey)"/>',
      }
    }),
    working((ctx, { css }) => {
      const hoverDur = ctx.jitter(1500)
      const fxDur = ctx.jitter(1400)
      return {
        motionStyle:
          `.bee-hover{animation:w-forage ${hoverDur}ms ${STEP} ${ctx.delay(hoverDur, 'hv')} infinite}` +
          css +
          `.pollen{animation:w-pollen ${fxDur}ms ${STEP} ${ctx.delay(fxDur, 'fx')} infinite}` +
          `.p2{animation-delay:${ctx.delay(fxDur, 'fx', 450)}}.p3{animation-delay:${ctx.delay(fxDur, 'fx', 900)}}` +
          '@keyframes w-forage{0%{transform:translate(-2px,-2px)}12.5%{transform:translate(-1px,-1px)}25%{transform:translate(0,0)}37.5%{transform:translate(1px,1px)}50%{transform:translate(2px,2px)}62.5%{transform:translate(1px,1px)}75%{transform:translate(0,0)}87.5%{transform:translate(-1px,-1px)}}' +
          '@keyframes w-pollen{0%{opacity:.3;transform:translate(-1px,1px)}25%{opacity:.85;transform:translate(0,0)}50%{opacity:1;transform:translate(1px,-2px)}75%{opacity:.65;transform:translate(0,-1px)}}',
        frontFx:
          '<rect class="bee-fx pollen p1" x="3" y="21" width="2" height="2" fill="var(--honey)"/>' +
          '<rect class="bee-fx pollen p2" x="42" y="20" width="2" height="2" fill="var(--spark)"/>' +
          '<rect class="bee-fx pollen p3" x="22" y="28" width="2" height="2" fill="var(--spark)"/>',
      }
    }),
    working((ctx, { css }) => {
      const hoverDur = ctx.jitter(1500)
      const fxDur = ctx.jitter(1400)
      return {
        motionStyle:
          `.bee-hover{animation:w-tap ${hoverDur}ms ${STEP} ${ctx.delay(hoverDur, 'hv')} infinite}` +
          css +
          `.spark{animation:w-burst ${fxDur}ms ${STEP} ${ctx.delay(fxDur, 'fx')} infinite}` +
          `.s2{animation-delay:${ctx.delay(fxDur, 'fx', 550)}}` +
          '@keyframes w-tap{0%{transform:translateY(-2px)}12.5%{transform:translateY(-1px)}25%{transform:translateY(0)}37.5%{transform:translateY(1px)}50%{transform:translateY(2px)}62.5%{transform:translateY(1px)}75%{transform:translateY(0)}87.5%{transform:translateY(-1px)}}' +
          '@keyframes w-burst{0%{opacity:0;transform:translateY(1px)}20%{opacity:1;transform:translateY(-1px)}50%{opacity:1;transform:translateY(-3px)}75%{opacity:.5;transform:translateY(-4px)}90%,100%{opacity:0;transform:translateY(-5px)}}',
        frontFx:
          '<path class="bee-fx spark s1" fill="var(--spark)" d="M4 20h2v6H4zM2 22h6v2H2z"/>' +
          '<path class="bee-fx spark s2" fill="var(--spark)" d="M42 20h2v6h-2zM40 22h6v2h-6z"/>',
      }
    }),
    working((ctx, { css, flapDur }) => {
      const hoverDur = ctx.jitter(1500)
      const antDur = ctx.jitter(1200)
      return {
        motionStyle:
          `.bee-hover{animation:w-poise ${hoverDur}ms ${STEP} ${ctx.delay(hoverDur, 'hv')} infinite}` +
          css +
          `.bee-antennae{animation:w-ant ${antDur}ms ${STEP} ${ctx.delay(antDur, 'an')} infinite}` +
          `.buzz{animation:w-buzz ${flapDur}ms ${STEP} ${ctx.delay(flapDur, 'bz')} infinite}` +
          '@keyframes w-poise{0%{transform:translateY(-2px)}12.5%{transform:translateY(-1px)}25%{transform:translateY(0)}37.5%{transform:translateY(1px)}50%{transform:translateY(2px)}62.5%{transform:translateY(1px)}75%{transform:translateY(0)}87.5%{transform:translateY(-1px)}}' +
          '@keyframes w-ant{0%,60%{transform:translate(0,0)}25%{transform:translate(-1px,-1px)}75%{transform:translate(0,-1px)}}' +
          '@keyframes w-buzz{0%{opacity:.22}50%{opacity:.9}}',
        frontFx:
          '<path class="bee-fx buzz" fill="var(--wing-front)" d="M2 14h2v4H2zM44 14h2v4h-2z"/>',
      }
    }),
  ],
  coordinating: [
    coordinating((ctx, wings, auraDur) => {
      const hoverDur = ctx.jitter(1700)
      return {
        extraInner: '<rect class="bee-fx crown-glint" x="14" y="4" width="2" height="2" fill="#fff"/>',
        motionStyle:
          `.bee-hover{animation:c-royal ${hoverDur}ms ${STEP} ${ctx.delay(hoverDur, 'hv')} infinite}` +
          `.crown-glint{animation:c-crown ${auraDur}ms ${STEP} ${ctx.delay(auraDur, 'cr')} infinite}` +
          wings +
          '@keyframes c-royal{0%{transform:translateY(-2px)}12.5%{transform:translateY(-1px)}25%{transform:translateY(0)}37.5%{transform:translateY(1px)}50%{transform:translateY(2px)}62.5%{transform:translateY(1px)}75%{transform:translateY(0)}87.5%{transform:translateY(-1px)}}' +
          '@keyframes c-crown{0%,58%,100%{opacity:0}42%{opacity:.95}}',
      }
    }),
    coordinating((ctx, wings) => {
      const hoverDur = ctx.jitter(1700)
      return {
        motionStyle:
          `.bee-hover{animation:c-waggle ${hoverDur}ms ${STEP} ${ctx.delay(hoverDur, 'hv')} infinite}` +
          wings +
          '@keyframes c-waggle{0%{transform:translate(-2px,-1px)}12.5%{transform:translate(-1px,0)}25%{transform:translate(0,1px)}37.5%{transform:translate(1px,0)}50%{transform:translate(2px,-1px)}62.5%{transform:translate(1px,-2px)}75%{transform:translate(0,-1px)}87.5%{transform:translate(-1px,-2px)}}',
      }
    }),
    coordinating((ctx, wings, auraDur) => {
      const hoverDur = ctx.jitter(1700)
      return {
        motionStyle:
          `.bee-hover{animation:c-poise ${hoverDur}ms ${STEP} ${ctx.delay(hoverDur, 'hv')} infinite}` +
          wings +
          `.beacon{animation:c-beacon ${auraDur}ms ${STEP} ${ctx.delay(auraDur, 'bc')} infinite}` +
          '@keyframes c-poise{0%{transform:translateY(-2px)}16%{transform:translateY(-1px)}33%{transform:translateY(0)}50%{transform:translateY(1px)}66%{transform:translateY(0)}83%{transform:translateY(-1px)}}' +
          '@keyframes c-beacon{0%,86%,100%{opacity:0;transform:translateY(0)}18%{opacity:.85;transform:translateY(-1px)}42%{opacity:.9;transform:translateY(-2px)}66%{opacity:.45;transform:translateY(-3px)}}',
        backFx: COORDINATOR_AURA + '<path class="bee-fx beacon" fill="var(--spark)" d="M4 10h2v2H4zM40 10h2v2h-2zM6 26h2v2H6zM38 26h2v2h-2z"/>',
      }
    }),
  ],
  waiting: [
    waiting(2000)((ctx, dur) => ({
      motionStyle:
        `.bee-hover{animation:w-bob ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.z1{animation:i-doze ${dur}ms ${STEP} ${ctx.delay(dur, 'zz')} infinite}` +
        `.z2{animation:i-doze ${dur}ms ${STEP} ${ctx.delay(dur, 'zz', 800)} infinite}` +
        WAITING_BOB +
        '@keyframes i-doze{0%{opacity:0;transform:translate(0,1px)}20%{opacity:.95;transform:translate(0,0)}45%{opacity:.95;transform:translate(1px,-1px)}70%{opacity:.55;transform:translate(2px,-2px)}88%,100%{opacity:0;transform:translate(2px,-2px)}}',
      frontFx:
        '<g transform="translate(36 8)"><path class="bee-fx doze-z z1" fill="var(--wing-back)" d="M0 0h5v1H0zM3 1h1v1H3zM2 2h1v1H2zM1 3h1v1H1zM0 4h5v1H0z"/></g>' +
        '<g transform="translate(41 3)"><path class="bee-fx doze-z z2" fill="var(--wing-front)" d="M0 0h4v1H0zM2 1h1v1H2zM1 2h1v1H1zM0 3h4v1H0z"/></g>',
      reduceOverrides: '.doze-z{opacity:.85}',
    })),
    waiting(2000)((ctx, dur) => {
      const preenDelay = ctx.delay(dur, 'pr')
      return {
        wingFront: `<g class="wf-a">${WING_FRONT.folded}</g><g class="wf-b">${WING_FRONT_MID}</g>`,
        wingBack: `<g class="wb-a">${WING_BACK.folded}</g><g class="wb-b">${WING_BACK_MID}</g>`,
        extraStyle: '.wf-b,.wb-b{opacity:0}',
        motionStyle:
          `.bee-hover{animation:w-bob ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
          `.wb-a{animation:i-preen ${dur}ms ${STEP} ${preenDelay} infinite}` +
          `.wb-b{animation:i-preen-b ${dur}ms ${STEP} ${preenDelay} infinite}` +
          `.wf-a{animation:i-preen-l ${dur}ms ${STEP} ${preenDelay} infinite}` +
          `.wf-b{animation:i-preen-lb ${dur}ms ${STEP} ${preenDelay} infinite}` +
          WAITING_BOB +
          '@keyframes i-preen{0%,62%,100%{opacity:1}35%{opacity:0}}' +
          '@keyframes i-preen-b{0%,62%,100%{opacity:0}35%{opacity:1}}' +
          '@keyframes i-preen-l{0%,58%,100%{opacity:1}42%{opacity:0}}' +
          '@keyframes i-preen-lb{0%,58%,100%{opacity:0}42%{opacity:1}}',
      }
    }),
    waiting(1600)((ctx, dur) => ({
      motionStyle:
        `.bee-hover{animation:i-tilt ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.bee-antennae{animation:i-twitch ${dur}ms ${STEP} ${ctx.delay(dur, 'tw')} infinite}` +
        '@keyframes i-tilt{0%{transform:translate(-1px,1px)}25%{transform:translate(0,0)}50%{transform:translate(1px,-1px)}75%{transform:translate(0,0)}}' +
        '@keyframes i-twitch{0%,28%,76%,100%{transform:translate(0,0)}38%{transform:translate(-1px,-1px)}54%{transform:translate(0,-2px)}66%{transform:translate(-1px,-1px)}}',
    })),
    waiting(2200)((ctx, dur) => ({
      extraDefs: '<radialGradient id="sg"><stop offset="0%" stop-color="var(--spark)" stop-opacity=".55"/><stop offset="100%" stop-color="var(--honey)" stop-opacity="0"/></radialGradient>',
      backFx: '<ellipse class="bee-fx sun-glow" cx="22" cy="18" rx="17" ry="11" fill="url(#sg)"/>',
      frontFx:
        '<rect class="bee-fx sun-mote m1" x="4" y="12" width="2" height="2" fill="var(--spark)"/>' +
        '<rect class="bee-fx sun-mote m2" x="41" y="19" width="2" height="2" fill="var(--honey)"/>',
      motionStyle:
        `.bee-hover{animation:i-float ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.sun-glow{transform-origin:22px 18px;animation:i-sunglow ${dur}ms ${easeInOut} ${ctx.delay(dur, 'sg')} infinite}` +
        `.m1{animation:i-mote ${dur}ms ${STEP} ${ctx.delay(dur, 'mt')} infinite}` +
        `.m2{animation:i-mote ${dur}ms ${STEP} ${ctx.delay(dur, 'mt', 900)} infinite}` +
        '@keyframes i-float{0%{transform:translateY(1px)}16.7%{transform:translateY(0)}33.3%{transform:translateY(-1px)}50%{transform:translateY(-2px)}66.7%{transform:translateY(-1px)}83.3%{transform:translateY(0)}}' +
        '@keyframes i-sunglow{0%,100%{opacity:.22;transform:scale(.86)}50%{opacity:.82;transform:scale(1.12)}}' +
        '@keyframes i-mote{0%{opacity:.25;transform:translateY(2px)}25%{opacity:.75;transform:translateY(0)}50%{opacity:1;transform:translateY(-2px)}75%{opacity:.6;transform:translateY(-1px)}}',
    })),
  ],
  'not started': [
    notStarted((ctx, dur) => ({
      extraDefs: '<radialGradient id="ng"><stop offset="0%" stop-color="var(--honey)" stop-opacity=".48"/><stop offset="100%" stop-color="var(--honey)" stop-opacity="0"/></radialGradient>',
      backFx: '<ellipse class="bee-fx brood-glow" cx="22" cy="18" rx="16" ry="10.5" fill="url(#ng)"/>' + CRADLE_BROOD,
      frontFx:
        '<rect class="bee-fx q-pip qp1" x="37" y="4" width="2" height="2" fill="var(--warn)"/>' +
        '<rect class="bee-fx q-pip qp2" x="41" y="4" width="2" height="2" fill="var(--warn)"/>' +
        '<rect class="bee-fx q-pip qp3" x="45" y="4" width="2" height="2" fill="var(--warn)"/>',
      motionStyle:
        `.bee-hover{animation:n-bob ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.brood-glow{transform-origin:22px 18px;animation:n-glow ${dur}ms ${easeInOut} ${ctx.delay(dur, 'gl')} infinite}` +
        // Crisp integer hop keeps every pip inside the 48-unit frame at its peak.
        '.q-pip{transform-box:fill-box;transform-origin:center}' +
        `.qp1{animation:n-pip ${dur}ms ${STEP} ${ctx.delay(dur, 'qp')} infinite}` +
        `.qp2{animation:n-pip ${dur}ms ${STEP} ${ctx.delay(dur, 'qp', 350)} infinite}` +
        `.qp3{animation:n-pip ${dur}ms ${STEP} ${ctx.delay(dur, 'qp', 700)} infinite}` +
        '@keyframes n-bob{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
        '@keyframes n-glow{0%,100%{opacity:.22;transform:scale(.85)}50%{opacity:.85;transform:scale(1.12)}}' +
        '@keyframes n-pip{0%,70%,100%{opacity:.3;transform:translateY(0)}30%{opacity:1;transform:translateY(-2px)}52%{opacity:.7;transform:translateY(-1px)}}',
    })),
    notStarted((ctx, dur) => {
      const peekDelay = ctx.delay(dur, 'pk')
      return {
        extraStyle: broodStyle(ctx.hasCrown) + '.peek-eyes{opacity:0}',
        extraInner: `<g class="bee-fx peek-eyes">${EYES.open}</g>`,
        frontFx: '<rect class="bee-fx q-pip" x="41" y="4" width="2" height="2" fill="var(--warn)"/>',
        motionStyle:
          `.bee-hover{animation:n-hop ${dur}ms ${STEP} ${peekDelay} infinite}` +
          `.bee-antennae{animation:n-perk ${dur}ms ${STEP} ${peekDelay} infinite}` +
          `.bee-eyes{animation:n-hide ${dur}ms ${STEP} ${peekDelay} infinite}` +
          `.peek-eyes{animation:n-peek ${dur}ms ${STEP} ${peekDelay} infinite}` +
          // Hop and perk peak together on crisp integer pixels, keeping the antennae well inside the frame's top edge.
          '@keyframes n-hop{0%,22%,88%,100%{transform:translateY(1px)}38%{transform:translateY(0)}55%{transform:translateY(-2px)}74%{transform:translateY(0)}}' +
          '@keyframes n-perk{0%,22%,88%,100%{transform:translateY(0)}55%{transform:translateY(-2px)}}' +
          '@keyframes n-hide{0%,22%,82%,100%{opacity:1}35%{opacity:0}}' +
          '@keyframes n-peek{0%,22%,82%,100%{opacity:0}35%{opacity:1}}',
        reduceOverrides: '.peek-eyes{opacity:0}',
      }
    }),
    notStarted((ctx, dur) => ({
      frontFx:
        '<rect class="bee-fx cue-dot cd1" x="4" y="15" width="2" height="2" fill="var(--honey)"/>' +
        '<rect class="bee-fx cue-dot cd2" x="41" y="15" width="2" height="2" fill="var(--spark)"/>',
      motionStyle:
        `.bee-hover{animation:n-sway ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.cd1{animation:n-orb1 ${dur}ms ${STEP} ${ctx.delay(dur, 'o1')} infinite}` +
        `.cd2{animation:n-orb2 ${dur}ms ${STEP} ${ctx.delay(dur, 'o2')} infinite}` +
        '@keyframes n-sway{0%{transform:translateX(-2px)}12.5%{transform:translateX(-1px)}25%{transform:translateX(0)}37.5%{transform:translateX(1px)}50%{transform:translateX(2px)}62.5%{transform:translateX(1px)}75%{transform:translateX(0)}87.5%{transform:translateX(-1px)}}' +
        '@keyframes n-orb1{0%{opacity:.35;transform:translate(0,2px)}25%{opacity:.8;transform:translate(1px,0)}50%{opacity:1;transform:translate(2px,-2px)}75%{opacity:.7;transform:translate(1px,0)}}' +
        '@keyframes n-orb2{0%{opacity:.35;transform:translate(0,-2px)}25%{opacity:.8;transform:translate(-1px,0)}50%{opacity:1;transform:translate(-2px,2px)}75%{opacity:.7;transform:translate(-1px,0)}}',
    })),
  ],
  paused: [
    paused((ctx, dur) => ({
      extraDefs: '<radialGradient id="pg"><stop offset="0%" stop-color="var(--warn)" stop-opacity=".4"/><stop offset="100%" stop-color="var(--warn)" stop-opacity="0"/></radialGradient>',
      backFx: '<ellipse class="bee-fx p-halo" cx="22" cy="18" rx="17" ry="11" fill="url(#pg)"/>',
      motionStyle:
        `.bee-hover{animation:p-float ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.p-halo{transform-origin:22px 18px;animation:p-amber ${dur}ms ${easeInOut} ${ctx.delay(dur, 'am')} infinite}` +
        `.stasis-bar{animation:p-bars ${dur}ms ${STEP} ${ctx.delay(dur, 'br')} infinite}` +
        '@keyframes p-float{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
        '@keyframes p-amber{0%,100%{opacity:.22;transform:scale(.88)}50%{opacity:.85;transform:scale(1.12)}}' +
        '@keyframes p-bars{0%{opacity:.45}50%{opacity:1}}',
    })),
    paused((ctx, dur) => {
      const wingDelay = ctx.delay(dur, 'wg')
      return {
        motionStyle:
          `.bee-hover{animation:p-breath ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
          `.wing-l{animation:p-wl ${dur}ms ${STEP} ${wingDelay} infinite}` +
          `.wing-r{animation:p-wr ${dur}ms ${STEP} ${wingDelay} infinite}` +
          '@keyframes p-breath{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
          '@keyframes p-wl{0%{transform:translateY(0)}50%{transform:translateY(-1px)}}' +
          '@keyframes p-wr{0%{transform:translateY(0)}50%{transform:translateY(-1px)}}',
      }
    }),
    paused((ctx, dur) => ({
      sheenFx: '<path class="bee-fx seal-glint" fill="var(--spark)" fill-opacity=".55" d="M10 12h4v4h-4zM8 16h4v4H8zM6 20h4v6H6z"/>',
      motionStyle:
        `.bee-hover{animation:p-sway ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.bee-antennae{animation:p-tuck ${dur}ms ${STEP} ${ctx.delay(dur, 'tk')} infinite}` +
        `.seal-glint{animation:p-sheen ${dur}ms ${STEP} ${ctx.delay(dur, 'sh')} infinite}` +
        '@keyframes p-sway{0%{transform:translateX(-1px)}25%{transform:translateX(0)}50%{transform:translateX(1px)}75%{transform:translateX(0)}}' +
        '@keyframes p-tuck{0%{transform:translateY(0)}50%{transform:translateY(1px)}}' +
        '@keyframes p-sheen{0%,72%,100%{opacity:0;transform:translateX(0)}12%{opacity:.82;transform:translateX(4px)}24%{opacity:.92;transform:translateX(8px)}36%{opacity:.92;transform:translateX(12px)}48%{opacity:.9;transform:translateX(16px)}60%{opacity:.78;transform:translateX(20px)}}',
    })),
  ],
  closed: [
    closed((ctx, dur) => ({
      sheenFx: '<path class="bee-fx comb-luster" fill="var(--spark)" fill-opacity=".58" d="M10 12h4v4h-4zM8 16h4v4H8zM6 20h4v6H6z"/>',
      motionStyle:
        `.bee-hover{animation:cl-bob ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.comb-luster{animation:cl-sweep ${dur}ms ${STEP} ${ctx.delay(dur, 'sw')} infinite}` +
        '@keyframes cl-bob{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
        '@keyframes cl-sweep{0%,72%,100%{opacity:0;transform:translateX(0)}12%{opacity:.85;transform:translateX(4px)}24%{opacity:.95;transform:translateX(8px)}36%{opacity:.95;transform:translateX(12px)}48%{opacity:.92;transform:translateX(16px)}60%{opacity:.78;transform:translateX(20px)}}',
    })),
    closed((ctx, dur) => {
      const wingDelay = ctx.delay(dur, 'wg')
      return {
        motionStyle:
          `.bee-hover{animation:cl-rest ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
          `.wing-l{animation:cl-wl ${dur}ms ${STEP} ${wingDelay} infinite}` +
          `.wing-r{animation:cl-wr ${dur}ms ${STEP} ${wingDelay} infinite}` +
          '@keyframes cl-rest{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
          '@keyframes cl-wl{0%{transform:translateY(0)}50%{transform:translateY(-1px)}}' +
          '@keyframes cl-wr{0%{transform:translateY(0)}50%{transform:translateY(-1px)}}',
      }
    }),
    closed((ctx, dur) => ({
      frontFx: BADGE_COMB_SEAL + '<rect class="bee-fx nectar-gem" x="40" y="4" width="4" height="4" fill="var(--spark)"/>',
      motionStyle:
        `.bee-hover{animation:cl-bob2 ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.nectar-gem{animation:cl-gem ${dur}ms ${STEP} ${ctx.delay(dur, 'gm')} infinite}` +
        '@keyframes cl-bob2{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
        '@keyframes cl-gem{0%{opacity:.35}50%{opacity:1}}',
    })),
  ],
  killed: [
    killed((ctx, dur) => ({
      motionStyle:
        `.bee-hover{animation:k-drift ${dur}ms ${STEP} ${ctx.delay(dur, 'dr')} infinite}` +
        '@keyframes k-drift{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}',
    })),
    killed((ctx, dur) => ({
      frontFx:
        BADGE_RETIRED +
        '<rect class="bee-fx ash-mote am1" x="40" y="19" width="2" height="2" fill="var(--retired-honey)"/>' +
        '<rect class="bee-fx ash-mote am2" x="4" y="17" width="2" height="2" fill="var(--retired-body)"/>',
      motionStyle:
        `.bee-hover{animation:k-bob ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.am1{animation:k-ash ${dur}ms ${STEP} ${ctx.delay(dur, 'am')} infinite}` +
        `.am2{animation:k-ash ${dur}ms ${STEP} ${ctx.delay(dur, 'am', 900)} infinite}` +
        '@keyframes k-bob{0%{transform:translateY(1px)}50%{transform:translateY(0)}}' +
        '@keyframes k-ash{0%{opacity:0;transform:translate(0,2px)}22%{opacity:.9;transform:translate(0,0)}48%{opacity:.75;transform:translate(1px,-2px)}72%{opacity:.45;transform:translate(2px,-4px)}88%,100%{opacity:0;transform:translate(2px,-5px)}}',
    })),
    killed((ctx, dur) => {
      const wingDelay = ctx.delay(dur, 'wg')
      return {
        motionStyle:
          `.bee-hover{animation:k-bob2 ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
          `.wing-l{animation:k-wl ${dur}ms ${STEP} ${wingDelay} infinite}` +
          `.wing-r{animation:k-wr ${dur}ms ${STEP} ${wingDelay} infinite}` +
          '@keyframes k-bob2{0%{transform:translateY(1px)}50%{transform:translateY(0)}}' +
          '@keyframes k-wl{0%{transform:translateY(0)}50%{transform:translateY(1px)}}' +
          '@keyframes k-wr{0%{transform:translateY(0)}50%{transform:translateY(1px)}}',
      }
    }),
  ],
  stopped: [
    stopped((ctx, dur) => {
      const wingDelay = ctx.delay(dur, 'wg')
      return {
        motionStyle:
          `.bee-hover{animation:st-jit ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
          `.wing-l{animation:st-shl ${dur}ms ${STEP} ${wingDelay} infinite}` +
          `.wing-r{animation:st-shr ${dur}ms ${STEP} ${wingDelay} infinite}` +
          '@keyframes st-jit{0%,56%,88%,100%{transform:translateX(0)}64%{transform:translateX(-2px)}76%{transform:translateX(2px)}}' +
          '@keyframes st-shl{0%,56%,88%,100%{transform:translateY(0)}66%{transform:translateY(-2px)}78%{transform:translateY(1px)}}' +
          '@keyframes st-shr{0%,56%,88%,100%{transform:translateY(0)}66%{transform:translateY(-1px)}78%{transform:translateY(1px)}}',
      }
    }),
    stopped((ctx, dur) => ({
      motionStyle:
        `.bee-hover{animation:st-tilt ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.wing-l{animation:st-askew ${dur}ms ${STEP} ${ctx.delay(dur, 'ak')} infinite}` +
        `.stop-badge{animation:st-blink ${dur}ms ${STEP} ${ctx.delay(dur, 'bk')} infinite}` +
        '@keyframes st-tilt{0%,100%{transform:translateY(0)}50%{transform:translateY(1px)}}' +
        '@keyframes st-askew{0%,60%,100%{transform:translateY(0)}32%{transform:translateY(-2px)}}' +
        '@keyframes st-blink{0%,40%,100%{opacity:1}60%{opacity:.3}}',
    })),
    stopped((ctx, dur) => ({
      motionStyle:
        `.bee-hover{animation:st-thud ${dur}ms ${STEP} ${ctx.delay(dur, 'th')} infinite}` +
        `.bee-antennae{animation:st-droop ${dur}ms ${STEP} ${ctx.delay(dur, 'dp')} infinite}` +
        '@keyframes st-thud{0%,100%{transform:translateY(-1px)}25%{transform:translateY(0)}45%{transform:translateY(1px)}60%{transform:translateY(2px)}75%{transform:translateY(1px)}88%{transform:translateY(0)}}' +
        '@keyframes st-droop{0%,100%{transform:translateY(0)}45%{transform:translateY(1px)}60%{transform:translateY(2px)}78%{transform:translateY(1px)}}',
    })),
  ],
  failed: [
    failed((ctx, dur) => ({
      frontFx:
        ERR_MARK +
        '<rect class="bee-fx err-spark es1" x="4" y="9" width="2" height="2" fill="var(--err)"/>' +
        '<rect class="bee-fx err-spark es2" x="37" y="10" width="2" height="2" fill="var(--err)"/>',
      motionStyle:
        `.bee-hover{animation:f-rock ${dur}ms ${STEP} ${ctx.delay(dur, 'rk')} infinite}` +
        `.bee-antennae{animation:f-dizzy ${dur}ms ${STEP} ${ctx.delay(dur, 'dz')} infinite}` +
        `.es1{animation:f-es ${dur}ms ${STEP} ${ctx.delay(dur, 'es')} infinite}` +
        `.es2{animation:f-es ${dur}ms ${STEP} ${ctx.delay(dur, 'es', 600)} infinite}` +
        '@keyframes f-rock{0%,100%{transform:translateX(0)}20%{transform:translateX(-1px)}35%{transform:translateX(-2px)}50%{transform:translateX(0)}65%{transform:translateX(2px)}82%{transform:translateX(1px)}}' +
        '@keyframes f-dizzy{0%,100%{transform:translate(0,0)}25%{transform:translate(-1px,-1px)}50%{transform:translate(1px,0)}75%{transform:translate(0,-1px)}}' +
        '@keyframes f-es{0%,86%,100%{opacity:0;transform:translateY(2px)}20%{opacity:1;transform:translateY(0)}45%{opacity:1;transform:translateY(-2px)}68%{opacity:.5;transform:translateY(-4px)}}',
    })),
    failed((ctx, dur) => ({
      extraDefs: '<radialGradient id="fg"><stop offset="0%" stop-color="var(--err)" stop-opacity=".52"/><stop offset="100%" stop-color="var(--err)" stop-opacity="0"/></radialGradient>',
      backFx: '<ellipse class="bee-fx alarm-halo" cx="22" cy="18" rx="18" ry="12" fill="url(#fg)"/>',
      motionStyle:
        `.bee-hover{animation:f-quiv ${dur}ms ${STEP} ${ctx.delay(dur, 'qv')} infinite}` +
        `.alarm-halo{transform-origin:22px 18px;animation:f-halo ${dur}ms ${easeInOut} ${ctx.delay(dur, 'hl')} infinite}` +
        '@keyframes f-quiv{0%,56%,100%{transform:translateX(0)}12%{transform:translateX(-1px)}24%{transform:translateX(1px)}36%{transform:translateX(-2px)}46%{transform:translateX(1px)}}' +
        '@keyframes f-halo{0%,100%{opacity:.18;transform:scale(.86)}50%{opacity:.88;transform:scale(1.12)}}',
    })),
    failed((ctx, dur) => ({
      frontFx:
        ERR_MARK +
        '<rect class="bee-fx sputter sp1" x="4" y="21" width="2" height="2" fill="var(--err)"/>' +
        '<rect class="bee-fx sputter sp2" x="40" y="22" width="2" height="2" fill="var(--honey)"/>',
      motionStyle:
        `.bee-hover{animation:f-tilt ${dur}ms ${STEP} ${ctx.delay(dur, 'tl')} infinite}` +
        `.sp1{animation:f-drop ${dur}ms ${STEP} ${ctx.delay(dur, 'sp')} infinite}` +
        `.sp2{animation:f-drop ${dur}ms ${STEP} ${ctx.delay(dur, 'sp', 600)} infinite}` +
        '@keyframes f-tilt{0%{transform:translateY(-1px)}16.7%{transform:translateY(0)}33.3%{transform:translateY(1px)}50%{transform:translateY(2px)}66.7%{transform:translateY(1px)}83.3%{transform:translateY(0)}}' +
        '@keyframes f-drop{0%,86%,100%{opacity:0;transform:translateY(-2px)}20%{opacity:1;transform:translateY(0)}48%{opacity:1;transform:translateY(2px)}72%{opacity:.5;transform:translateY(4px)}}',
    })),
  ],
  // Lost contact: a signal ping, an antenna search, a weak link.
  unreachable: [
    unreachable((ctx, dur) => ({
      frontFx:
        '<path class="bee-fx sig-pip sp1" fill="var(--unreach)" d="M2 4h6v2H2zM4 8h2v2H4z"/>' +
        '<path class="bee-fx sig-pip sp2" fill="var(--unreach)" d="M38 4h6v2h-6zM40 8h2v2h-2z"/>',
      motionStyle:
        `.bee-hover{animation:u-hov ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
        `.sp1{animation:u-ping ${dur}ms ${STEP} ${ctx.delay(dur, 'sg')} infinite}` +
        `.sp2{animation:u-ping ${dur}ms ${STEP} ${ctx.delay(dur, 'sg', 450)} infinite}` +
        '@keyframes u-hov{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
        '@keyframes u-ping{0%,82%,100%{opacity:.2;transform:translateY(1px)}25%{opacity:1;transform:translateY(-1px)}55%{opacity:.85;transform:translateY(-2px)}}',
    })),
    unreachable((ctx, dur) => {
      const lookDelay = ctx.delay(dur, 'lk')
      return {
        eyeAlt: `<g class="bee-fx eye-alt">${EYES.open}</g>`,
        extraStyle: '.eye-alt{opacity:0}',
        frontFx: BADGE_SIGNAL,
        motionStyle:
          `.bee-hover{animation:u-look ${dur}ms ${STEP} ${lookDelay} infinite}` +
          `.bee-antennae{animation:u-search ${dur}ms ${STEP} ${ctx.delay(dur, 'sr')} infinite}` +
          `.bee-eyes{animation:u-eye-a ${dur}ms ${STEP} ${lookDelay} infinite}` +
          `.eye-alt{animation:u-eye-b ${dur}ms ${STEP} ${lookDelay} infinite}` +
          `.sig-pip{animation:u-blink ${dur}ms ${STEP} ${ctx.delay(dur, 'bk')} infinite}` +
          '@keyframes u-look{0%{transform:translateX(-2px)}12.5%{transform:translateX(-1px)}25%{transform:translateX(0)}37.5%{transform:translateX(1px)}50%{transform:translateX(2px)}62.5%{transform:translateX(1px)}75%{transform:translateX(0)}87.5%{transform:translateX(-1px)}}' +
          '@keyframes u-search{0%,100%{transform:translate(0,0)}25%{transform:translate(-1px,-1px)}50%{transform:translate(0,-1px)}75%{transform:translate(1px,-1px)}}' +
          '@keyframes u-eye-a{0%{opacity:0}50%,100%{opacity:1}}' +
          '@keyframes u-eye-b{0%{opacity:1}50%,100%{opacity:0}}' +
          '@keyframes u-blink{0%,35%,100%{opacity:.25}50%{opacity:1}}',
      }
    }),
    unreachable((ctx, dur) => {
      const wingDelay = ctx.delay(dur, 'wl')
      return {
        wingFront: `<g class="wf-a">${WING_FRONT.spread}</g><g class="wf-b">${WING_FRONT_MID}</g>`,
        extraStyle: '.wf-b{opacity:0}',
        frontFx: '<path class="bee-fx weak-arc" fill="var(--unreach)" d="M38 2h2v2h-2zM42 2h2v2h-2zM44 4h2v2h-2zM40 6h2v2h-2z"/>',
        motionStyle:
          `.bee-hover{animation:u-drift ${dur}ms ${STEP} ${ctx.delay(dur, 'hv')} infinite}` +
          `.wf-a{animation:u-wl ${dur}ms ${STEP} ${wingDelay} infinite}` +
          `.wf-b{animation:u-wlb ${dur}ms ${STEP} ${wingDelay} infinite}` +
          `.weak-arc{animation:u-flicker ${dur}ms ${STEP} ${ctx.delay(dur, 'wf')} infinite}` +
          '@keyframes u-drift{0%{transform:translateY(1px)}25%{transform:translateY(0)}50%{transform:translateY(-1px)}75%{transform:translateY(0)}}' +
          '@keyframes u-wl{0%,62%,100%{opacity:1}42%{opacity:0}}' +
          '@keyframes u-wlb{0%,62%,100%{opacity:0}42%{opacity:1}}' +
          '@keyframes u-flicker{0%,42%,74%,100%{opacity:1}28%,62%{opacity:.2}}',
      }
    }),
  ],
} as const satisfies Record<string, BeeVariants>

const REDUCED_MOTION =
  '@media(prefers-reduced-motion:reduce){.bee-hover,.wing-l,.wing-r,.wf-a,.wf-b,.wf-c,.wb-a,.wb-b,.wb-c,.bee-antennae,.bee-eyes,.eye-alt,.bee-fx,.wing-glint{animation:none!important}.wf-a,.wb-a,.bee-eyes{opacity:1!important}.wf-b,.wf-c,.wb-b,.wb-c,.eye-alt,.crown-glint{opacity:0!important}'

/**
 * Side-profile 48x32 pixel-art member bee across all 10 lifecycle states, uniform in size and colored by `accent`.
 * Only the coordinator wears the royal crown (`isCoordinator` or `status === 'coordinating'`).
 * Deterministically picks one of 3–4 pixel-stepped motion variants per status from `seed` and honors reduced motion.
 */
export function memberBee(accent: `#${string}`, status: string, elapsed = 0, seed = '', isPaused = false, isCoordinator = false): string {
  const known: BeeStatus = isBeeStatus(status) ? status : 'waiting'
  const effective: BeeStatus = isPaused && !keptThroughPause(known) ? 'paused' : known
  const who = seed || accent
  const variants: BeeVariants = BEE_VARIANTS[effective]
  const build = variants[pickVariant(who, variants.length)] ?? variants[0]
  // Keep the status-based crown fallback through a pause: a paused coordinator still wears its crown.
  const hasCrown = isCoordinator || status === 'coordinating'
  const parts = build({
    hasCrown,
    jitter: base => Math.max(MIN_LOOP_MS, Math.round(base * (JITTER_FLOOR + (hashSeed(`${who}:${base}`) % JITTER_STEPS) / PERCENT))),
    delay: (duration, salt, extraOffset = 0) => loopDelay(elapsed, duration, seededPhase(who, salt, duration) + extraOffset),
  })
  const style = beeTokens(effective, hasCrown) + (parts.extraStyle ?? '') + (parts.motionStyle ?? '') + REDUCED_MOTION + (parts.reduceOverrides ?? '') + '}'

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 32"><style>${style}</style>` +
    `<defs><clipPath id="ab"><path d="${BEE_BODY_FILL}"/></clipPath>${parts.extraDefs ?? ''}</defs>${parts.backFx ?? ''}` +
    '<g class="bee-hover">' +
    `<g class="wing-r">${parts.wingBack ?? WING_BACK[WING_POSES[effective]]}</g>` +
    `<path class="bee-stinger" fill="var(--ink)" d="${BEE_STINGER}"/>` +
    `<path fill="var(--ink)" d="${BEE_OUTLINE}"/>` +
    `<path class="bee-body" fill="${accent}" d="${BEE_BODY_FILL}"/>` +
    `<path fill="#fff" fill-opacity=".32" d="${BEE_SHADE_TOP}"/>` +
    `<path fill="var(--ink)" fill-opacity=".22" d="${BEE_SHADE_BOTTOM}"/>` +
    `<path class="bee-band-stripe" fill="var(--stripe)" d="${BEE_STRIPE_MAIN}"/>` +
    `<path class="bee-band-stripe" fill="var(--stripe)" fill-opacity=".75" d="${BEE_STRIPE_TOP}"/>` +
    `<path class="bee-blush" fill="var(--blush)" fill-opacity=".78" d="${BEE_BLUSH}"/>` +
    (parts.sheenFx ? `<g clip-path="url(#ab)">${parts.sheenFx}</g>` : '') +
    `<g class="bee-antennae"${hasCrown ? ' opacity="0"' : ''}><path fill="var(--antennae)" d="${BEE_ANTENNAE}"/></g>` +
    `<g class="bee-eyes">${EYES[EYE_POSES[effective]]}</g>${parts.eyeAlt ?? ''}${hasCrown ? BEE_CROWN : ''}${parts.extraInner ?? ''}` +
    `<g class="wing-l">${parts.wingFront ?? WING_FRONT[WING_POSES[effective]]}</g>` +
    `</g>${parts.frontFx ?? ''}</svg>`
}

type ActiveHiveMood = Exclude<SceneMood, 'sleep' | 'paused'>

const HIVE_PROPS: Record<ActiveHiveMood, { duration: number; css: string; art: string }> = {
  attention: {
    duration: 2000,
    css:
      '@keyframes signal{0%,100%{opacity:.78;transform:translateY(0)}40%,60%{opacity:1;transform:translateY(-1px)}}' +
      '@keyframes spark{0%,30%,85%,100%{opacity:0;transform:translateY(0)}45%,65%{opacity:1;transform:translateY(-1px)}}',
    art:
      '<path class="prop" fill="var(--warn)" d="M21 1h2v3h-2zM21 5h2v1h-2z"/>' +
      '<path class="spark" fill="var(--spark)" d="M17 2h1v1h-1zM26 2h1v1h-1zM18 5h1v1h-1zM25 5h1v1h-1z"/>',
  },
  inspect: {
    duration: 2800,
    css:
      '@keyframes signal{0%{transform:translateX(-2px)}12.5%{transform:translateX(-1px)}25%{transform:translateX(0)}37.5%{transform:translateX(1px)}50%{transform:translateX(2px)}62.5%{transform:translateX(1px)}75%{transform:translateX(0)}87.5%{transform:translateX(-1px)}}' +
      '@keyframes spark{0%,100%{opacity:.4}50%{opacity:1}}',
    art:
      '<g class="prop">' +
      '<path fill="var(--wing)" d="M20 0h3v1h-3zM19 1h1v3h-1zM23 1h1v3h-1zM20 4h3v1h-3zM23 4h1v1h-1zM24 5h1v1h-1z"/>' +
      '<path class="spark" fill="#fff" fill-opacity=".85" d="M20 1h1v1h-1z"/>' +
      '</g>',
  },
  build: {
    duration: 1600,
    css:
      '.prop-b{opacity:0}' +
      '@keyframes signal{0%,55%,100%{opacity:1}35%{opacity:0}}' +
      '@keyframes strike{0%,55%,100%{opacity:0}35%{opacity:1}}' +
      '@keyframes spark{0%,30%,75%,100%{opacity:0;transform:translateY(0)}38%{opacity:1;transform:translateY(0)}55%{opacity:.85;transform:translateY(-1px)}}',
    art:
      '<path class="prop prop-a" fill="var(--wing)" d="M19 0h6v2h-6zM21 2h2v3h-2z"/>' +
      '<g class="prop-b"><path fill="var(--wing)" d="M19 1h6v2h-6zM21 3h2v3h-2z"/><path fill="#fff" fill-opacity=".4" d="M20 1h4v1h-4z"/></g>' +
      '<path class="spark" fill="var(--spark)" d="M16 3h1v1h-1zM27 3h1v1h-1zM17 5h1v1h-1zM26 5h1v1h-1z"/>',
  },
  verify: {
    duration: 2400,
    css:
      '@keyframes signal{0%,100%{opacity:.82;transform:translateY(0)}45%,65%{opacity:1;transform:translateY(-1px)}}' +
      '@keyframes spark{0%,28%,82%,100%{opacity:0;transform:translateY(0)}48%{opacity:1;transform:translateY(-1px)}}',
    art:
      '<path class="prop" fill="var(--ok)" d="M18 3h2v1h-2zM19 4h2v2h-2zM21 3h2v2h-2zM23 2h2v2h-2zM24 1h2v1h-2z"/>' +
      '<path class="spark" fill="var(--spark)" d="M15 2h1v1h-1zM28 2h1v1h-1z"/>',
  },
  relay: {
    duration: 2800,
    css:
      '@keyframes signal{0%,92%,100%{opacity:0;transform:translateX(0)}10%{opacity:1;transform:translateX(2px)}22%{opacity:1;transform:translateX(5px)}34%{opacity:1;transform:translateX(8px)}46%{opacity:1;transform:translateX(11px)}58%{opacity:1;transform:translateX(14px)}70%{opacity:1;transform:translateX(17px)}82%{opacity:.6;transform:translateX(19px)}}',
    art:
      '<g transform="translate(9 1)"><g class="prop">' +
      '<path fill="var(--wing)" d="M0 0h7v5H0z"/>' +
      '<path fill="var(--ink)" d="M0 0h1v1H0zM6 0h1v1H6zM1 1h1v1H1zM5 1h1v1H5zM2 2h3v1H2z"/>' +
      '</g></g>',
  },
  forage: {
    duration: 2400,
    css:
      '@keyframes signal{0%{opacity:.45;transform:translateY(1px)}25%{opacity:.95;transform:translateY(0)}50%{opacity:1;transform:translateY(-1px)}75%{opacity:.7;transform:translateY(0)}}' +
      '@keyframes spark{0%,85%,100%{opacity:0;transform:translateY(1px)}25%{opacity:.95;transform:translateY(0)}55%{opacity:1;transform:translateY(-1px)}}',
    art:
      '<path class="prop" fill="var(--wing)" d="M19 3h2v2h-2zM23 2h2v2h-2z"/>' +
      '<path class="spark" fill="var(--spark)" d="M17 4h1v1h-1zM22 1h1v1h-1zM26 4h1v1h-1z"/>',
  },
}

/**
 * Pixel-perfect centerpiece beehive skep centered at x=22 inside viewBox="0 0 44 22", with layered honey coils,
 * warm doorway hearth glow, grounded apiary sill, and stepped integer-pixel bee choreography across all 8 moods.
 */
export function hiveArt(shown: Mood | 'paused' | 'attention', elapsed = 0): string {
  // The mood comes from stored state and the time from a clock: unknown moods fall back cleanly to sleep.
  const mood: SceneMood = Object.hasOwn(scenes, shown) ? (shown as SceneMood) : 'sleep'
  const [leftPath, rightPath] = scenes[mood]
  const sleeping = mood === 'sleep'
  const paused = mood === 'paused'
  const resting = sleeping || paused
  const moodPhase = hashSeed(mood) % 400
  const body = beeBody(resting)
  const bee = (x: number, y: number, side: 'left' | 'right') =>
    `<g transform="translate(${x} ${y})"><g class="bee ${side}">${
      side === 'right' ? `<g transform="translate(8 0) scale(-1 1)">${body}</g>` : body
    }</g></g>`
  const isWarningMood = mood === 'attention' || paused
  const auraColor = isWarningMood ? 'var(--warn)' : 'var(--honey)'
  const auraInner = paused ? '.28' : '.42'
  const auraMid = paused ? '.1' : '.14'
  const doorFill = isWarningMood ? 'var(--warn)' : 'var(--spark)'
  const aura = sleeping
    ? ''
    : `<defs><radialGradient id="hg"><stop offset="0%" stop-color="${auraColor}" stop-opacity="${auraInner}"/><stop offset="70%" stop-color="var(--honey)" stop-opacity="${auraMid}"/><stop offset="100%" stop-color="var(--honey)" stop-opacity="0"/></radialGradient></defs>` +
      '<ellipse class="aura" cx="22" cy="14" rx="13" ry="7" fill="url(#hg)" shape-rendering="auto"/>'
  const doorwayGlow = sleeping
    ? ''
    : `<path class="door-glow" d="M21 16h2v1h1v3h-4v-3h1z" fill="${doorFill}"/>`

  let scene: { style: string; art: string }
  if (sleeping) {
    scene = sleepMarks(elapsed, moodPhase)
  } else if (paused) {
    scene = {
      style:
        '.aura{opacity:.48}.door-glow{opacity:.18}.prop{opacity:.9}' +
        `.bee{animation:rest 4000ms ${STEP} ${loopDelay(elapsed, 4000, moodPhase)} infinite}` +
        `.right{animation-delay:${loopDelay(elapsed, 4000, 1400 + moodPhase)}}` +
        `.prop{animation:pause-glow 3600ms ${easeInOut} ${loopDelay(elapsed, 3600, moodPhase)} infinite}` +
        `.aura{transform-box:fill-box;transform-origin:center;animation:glow 4800ms ${easeInOut} ${loopDelay(elapsed, 4800, moodPhase)} infinite}` +
        '@keyframes rest{0%,100%{transform:translateY(0)}50%{transform:translateY(1px)}}' +
        '@keyframes pause-glow{0%,100%{opacity:.55}50%{opacity:1}}' +
        '@keyframes glow{0%,100%{opacity:.36;transform:scale(.97)}50%{opacity:.66;transform:scale(1.03)}}' +
        '@media(prefers-reduced-motion:reduce){.bee,.prop,.aura{animation:none!important}}',
      art: '<path class="prop" fill="var(--warn)" d="M19 1h2v5h-2zM23 1h2v5h-2z"/>',
    }
  } else {
    const spec = HIVE_PROPS[mood]
    const pDelay = loopDelay(elapsed, spec.duration, moodPhase)
    const lWing = loopDelay(elapsed, 280, moodPhase)
    const rWing = loopDelay(elapsed, 320, 120 + moodPhase)
    const strikeRule = mood === 'build' ? `.prop-b{animation:strike ${spec.duration}ms ${STEP} ${pDelay} infinite}` : ''
    scene = {
      style:
        '.aura{opacity:.62}.door-glow{opacity:.2}.spark,.hw-b{opacity:0}' +
        `.left{animation:l 3200ms ${STEP} ${loopDelay(elapsed, 3200, moodPhase)} infinite}` +
        `.right{animation:r 3800ms ${STEP} ${loopDelay(elapsed, 3800, 560 + moodPhase)} infinite}` +
        `.left .hw-a{animation:hw-up 280ms ${STEP} ${lWing} infinite}` +
        `.left .hw-b{animation:hw-dn 280ms ${STEP} ${lWing} infinite}` +
        `.right .hw-a{animation:hw-up 320ms ${STEP} ${rWing} infinite}` +
        `.right .hw-b{animation:hw-dn 320ms ${STEP} ${rWing} infinite}` +
        `.prop{animation:signal ${spec.duration}ms ${STEP} ${pDelay} infinite}` +
        strikeRule +
        `.spark{animation:spark ${spec.duration}ms ${STEP} ${pDelay} infinite}` +
        `.aura{transform-box:fill-box;transform-origin:center;animation:glow 4000ms ${easeInOut} ${loopDelay(elapsed, 4000, moodPhase)} infinite}` +
        `.door-glow{animation:door-glow 3200ms ${easeInOut} ${loopDelay(elapsed, 3200, moodPhase)} infinite}` +
        `@keyframes l{${stepOrbit(leftPath)}}` +
        `@keyframes r{${stepOrbit(rightPath)}}` +
        hiveWingFrames +
        spec.css +
        '@keyframes glow{0%,100%{opacity:.45;transform:scale(.96)}50%{opacity:.85;transform:scale(1.06)}}' +
        '@keyframes door-glow{0%,100%{opacity:.14}50%{opacity:.4}}' +
        '@media(prefers-reduced-motion:reduce){.bee,.hw-a,.hw-b,.prop,.prop-b,.spark,.aura,.door-glow{animation:none!important}.hw-a,.prop{opacity:1!important}.hw-b,.prop-b{opacity:0!important}}',
      art: spec.art,
    }
  }

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 44 22" shape-rendering="crispEdges"><style>${HIVE_TOKENS}${scene.style}</style>` +
    `${aura}<path fill="var(--wax)" d="M19 7h6v1h2v2h2v3h1v7H14v-7h1v-3h2V8h2z"/>` +
    '<path fill="var(--honey)" d="M17 9h10v1H17zM15 12h14v2H15zM14 15h16v2H14zM14 19h16v1H14z"/>' +
    '<path fill="var(--spark)" fill-opacity=".3" d="M20 8h4v1h-4zM16 11h3v1h-3zM26 11h2v1h-2zM15 14h3v1h-3zM27 14h2v1h-2zM15 18h2v1h-2zM27 18h2v1h-2z"/>' +
    '<path stroke="var(--honey)" stroke-opacity=".55" stroke-width="1" d="M14 20.5h16"/>' +
    `<path fill="var(--ink)" d="M21 15h2v1h1v4h-4v-4h1z"/>${doorwayGlow}` +
    `${bee(resting ? 3 : 2, resting ? 14 : 11, 'left')}${bee(resting ? 33 : 34, resting ? 14 : 8, 'right')}` +
    `${scene.art}</svg>`
}

export function terminalStatusGlyph(status: string, isPaused = false): string {
  if (isPaused && !keptThroughPause(status)) return '‖'
  if (status === 'coordinating') return '◆'
  if (status === 'working') return '●'
  if (status === 'failed') return '✕'
  if (status === 'unreachable') return '!'
  if (status === 'stopped') return '■'
  return '○'
}

export type TalkRow = { kind: 'prompt' | 'said' | 'tools'; text: string }

export type Talk = { dir: string; name: string; agentId: string; rows: TalkRow[]; skipped: number; key: string; more: number; isOver?: boolean }

// ponytail: the first row (the prompt) and the newest ones only, each cut short; the agent's own panel holds the rest.
const TALK_ROWS = 40

const TALK_CLIP = 1200

export function talkRows(messages: readonly SessionMessage[]): Pick<Talk, 'rows' | 'skipped' | 'key'> {
  const rows: TalkRow[] = []
  let tools: SessionMessage['toolUses'] = []
  const fold = () => {
    if (tools.length > 0) rows.push({ kind: 'tools', text: toolSummary(tools) })
    tools = []
  }
  for (const message of messages) {
    // Cut before cleaning: a transcript is read again on every poll. A user message of tool results alone has no text.
    const text = clean(head(message.text, TALK_CLIP * 2)).trim()
    if (text !== '') {
      fold()
      rows.push({ kind: message.role === 'user' ? 'prompt' : 'said', text: clip(text, TALK_CLIP) })
    }
    tools = [...tools, ...message.toolUses]
  }
  fold()
  const skipped = Math.max(0, rows.length - TALK_ROWS)
  const kept = skipped > 0 ? [rows[0]!, ...rows.slice(1 - TALK_ROWS)] : rows
  return { rows: kept, skipped, key: JSON.stringify([skipped, kept]) }
}
