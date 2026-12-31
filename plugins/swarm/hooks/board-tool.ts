// The board tool's fields, the actions each caller may take and the checks that need no run: pure, read by register.tsx.
import type { VerdictFinding } from '../types'

// What one board tool answer may hold: the `read` page, and the cut `show` gets.
export const PAGE = 48000
/** What the board tool takes: a member's fields, then the ones only the coordinator's actions take. */
export type BoardInput = {
  agentId?: string
  action: string
  member?: string
  seq?: number
  text?: string
  commit?: string
  base?: string
  title?: string
  name?: string
  newName?: string
  options?: string[]
  out?: string
  outcome?: string
  candidate?: string
  rejects?: unknown
  findings?: unknown
  rulings?: unknown
  answers?: unknown
  declares?: unknown
  ask?: unknown
  re?: unknown
  uncovered?: unknown
  unread?: unknown
  unguarded?: unknown
  handback?: unknown
  brief?: string
  paths?: string
  needs?: unknown
  dead_ends?: unknown
  slice?: unknown
}
export const BOARD_FIELDS = ['member', 'seq', 'text', 'commit', 'base', 'title', 'name', 'newName', 'options', 'out', 'outcome', 'candidate', 'rejects', 'findings', 'rulings', 'answers', 'declares', 'ask', 're', 'uncovered', 'unread', 'unguarded', 'handback', 'brief', 'paths', 'needs', 'dead_ends', 'slice'] as const
// A verdict's fields, a READY's and a post's, each to the one action that takes it: the board reads these, never the words of the text.
export const FIELD_ACTION = {
  outcome: 'verdict', candidate: 'verdict', rejects: 'verdict', findings: 'verdict', rulings: 'verdict', unread: 'verdict', unguarded: 'verdict', answers: 'ready', declares: 'ready', uncovered: 'ready',
  handback: 'post', needs: 'post', dead_ends: 'handover', base: 'diff', slice: 'post',
} as const satisfies Partial<Record<keyof BoardInput, 'verdict' | 'ready' | 'post' | 'handover' | 'diff'>>
// The actions that write a post, each of which says whether it asks something: the board reads `ask` and `re`, never the words.
const QUESTION_ACTIONS: ReadonlySet<string> = new Set(['post', 'ready', 'revise'])
/**
 * The `--ask`/`--no-ask` and `--re` a post, a READY or a REVISE carries (a READY may leave `ask` out), and the `--re` of a verdict, which never asks;
 * or why the call is refused before anything runs.
 */
export function questionArgs(e: BoardInput): string[] | { deny: string } {
  const isReplyOnly = e.action === 'verdict' || e.action === 'grant'
  if (!QUESTION_ACTIONS.has(e.action) && !(isReplyOnly && e.ask === undefined)) {
    return e.ask === undefined && e.re === undefined ? [] : { deny: 'ask belongs to the post, ready and revise actions, and re to those, verdict and grant.' }
  }
  // A READY that leaves `ask` out is passed on with neither flag: the board stores it as asking nothing.
  const isBareReady = e.action === 'ready' && e.ask === undefined
  if (!isReplyOnly && !isBareReady && typeof e.ask !== 'boolean') return { deny: `${e.action} needs ask: true when the post needs an answer from its addressee, false when it does not.` }
  if (!isPostList(e.re)) return { deny: 're is the list of post numbers this one answers, such as [4, 7].' }
  const replies = Array.isArray(e.re) && e.re.length ? [`--re=${e.re.join(',')}`] : []
  return isReplyOnly || isBareReady ? replies : [e.ask ? '--ask' : '--no-ask', ...replies]
}
/** Why a READY's GIVEN `uncovered` is refused before the board refuses it (board.py `ready`), or undefined. A writer owes the field: ISOWED. */
export function uncoveredFault(given: unknown, isOwed: boolean): string | undefined {
  if (given === undefined) {
    return isOwed
      ? 'Your ready needs uncovered: what of your own brief you left undone, such as ["the settings sheet"], or [] when you covered everything. A part listed there holds the candidate until the coordinator settles it, and a successor may be started for it: a note about someone else\'s piece, the commit or a check that needs the final run goes in the text. Nothing was posted.'
      : undefined
  }
  const isList = Array.isArray(given) && given.every(one => typeof one === 'string' && one.trim())
  return isList ? undefined : 'uncovered is a list of what the report left out, none of it blank, such as ["the settings sheet"], or [] when it covered everything.'
}
/** Whether `re` is left out or a list of post numbers (positive safe integers). */
function isPostList(re: unknown): boolean {
  return re === undefined || (Array.isArray(re) && re.every((seq: unknown) => typeof seq === 'number' && Number.isSafeInteger(seq) && seq >= 1))
}
/** What one entry of a verdict's `findings` may hold (board.py FINDING_FIELDS, parity `finding_fields`). */
export const FINDING_FIELDS = ['id', 'revision', 'status', 'evidence', 'cause', 'path', 'missed'] as const satisfies readonly (keyof VerdictFinding)[]
type ActionField = keyof typeof FIELD_ACTION
// Object.keys types its keys as string[]; these are FIELD_ACTION's own, so they are its key type.
export const ACTION_FIELDS = Object.keys(FIELD_ACTION) as ActionField[]
export const VERDICT_FIELDS = ACTION_FIELDS.filter(field => FIELD_ACTION[field] === 'verdict')
// The board writes that end a member's report: what its turn may close on (see `closingWrite`).
export const REPORT_ACTIONS: ReadonlySet<string> = new Set(['post', 'ready', 'revise', 'verdict'])
// A member's reports, the board actions a pause or a member's own budget pause still lets through: nothing else saves them.
export const PAUSE_REPORTS: ReadonlySet<string> = new Set(['ready', 'revise', 'post', 'verdict', 'handover'])
// What answers without changing the board: the hive shows its caller inspecting.
export const BOARD_READS = ['read', 'show', 'who', 'status', 'plan', 'attention', 'diff']
export const COMMIT_ID = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/

/** A show's arguments from its `member` filter or `seq`, taken as a member would write them; a deny for any other use of the two. */
export function showArgs(e: BoardInput): string[] | { deny: string } {
  // A name as a member would write it: with its @, in any case.
  const rawMember = typeof e.member === 'string' ? e.member.trim() : ''
  const who = rawMember ? rawMember.replace(/^@/, '').toLowerCase() : undefined
  if (who !== undefined && (e.action !== 'show' || !/^[a-z][a-z0-9_-]*$/.test(who))) {
    return { deny: e.action === 'show' ? 'The member filter is a member\'s name, such as "parser".' : 'A member filter is only valid for show.' }
  }
  if (e.seq !== undefined && (e.action !== 'show' || who !== undefined || !Number.isSafeInteger(e.seq) || e.seq < 1)) {
    return { deny: 'Use a positive post number with show, without a member filter.' }
  }
  return who ? ['show', who] : e.seq ? ['show', `--post=${e.seq}`] : ['show']
}

const LIST_OPEN = '['
/**
 * The names a `brief` holds, as written: "a,b", or the same list as JSON text, '["a","b"]', which a model writes for a
 * field its schema calls a string. Seen 2026-12-30: four briefs were refused for it, each sent again whole. Anything
 * else that opens a list is left as it is, and refused as no name.
 */
export function briefNames(brief: string): readonly string[] {
  if (brief.trim().startsWith(LIST_OPEN)) {
    try {
      const listed: unknown = JSON.parse(brief)
      if (Array.isArray(listed) && listed.length && listed.every((item): item is string => typeof item === 'string')) return listed
    } catch {
      // no JSON: read as names below, where the bracket is refused
    }
  }
  return brief.split(',')
}

// What each of the coordinator's actions needs and may take, beside its action; board.py checks the values.
export const COORDINATOR_TAKES: Record<string, [needs: string[], may: string[]]> = {
  init: [['name', 'title'], []], member: [['name'], ['options']], limit: [[], ['options']], grant: [['name', 'paths'], ['re', 'options']], milestone: [['name'], ['options']], dispatch: [[], []], plan: [[], []], attention: [[], []],
  post: [['text', 'ask'], ['re', 'brief', 'slice']], read: [[], ['options']], show: [[], ['member', 'seq']], who: [[], ['paths']], confirm: [['seq'], ['name', 'options']], retry: [['name'], []],
  replace: [['name', 'newName'], ['options']], pause: [[], ['name', 'text', 'options']], resume: [[], ['name']], handover: [['name'], ['dead_ends']], status: [[], []], close: [[], ['text']],
  export: [[], ['out']], checks: [[], ['options']], goals: [[], ['options']],
}

/**
 * The `--slice=` flags of a brief, or why they are refused. A document outside the project is refused here alone: this
 * tool reads it with nobody asked, where the same command typed in Bash goes through the person's permissions.
 */
export function sliceArgs(slice: unknown): string[] | { deny: string } {
  if (slice === undefined) return []
  if (!Array.isArray(slice) || !slice.length || !slice.every((one): one is string => typeof one === 'string' && !!one.trim())) {
    return { deny: 'slice is a list of a document and what the member needs of it, such as ["AUDIT.md:B7,B10", "docs/spec.md:L40-95"].' }
  }
  const outside = slice.find(one => one.trim().startsWith('/') || one.split(':')[0]!.split('/').includes('..'))
  return outside === undefined
    ? slice.map(one => `--slice=${one.trim()}`)
    : { deny: `${outside} is no path inside the project, which is all this tool reads. For a document elsewhere, type the post in Bash with --slice=, from its absolute path.` }
}

// The longest text the board tool takes for a post, a report or a reason.
export const TEXT_LIMIT = 12_000
