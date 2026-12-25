// What each member read and changed, for the run's index (board/team.py) and for the line that names a teammate who
// already holds a large file. Paths come from the tools' own fields, never from words.
import type { EngineInterface } from 'claude-code'
import { logEvent } from './runs'

// A folder in or under a worktree, and the main checkout: "/app/.claude/worktrees/c" → "/app", "/app/.claude/worktrees/c/src" → "/app";
// rejects "/app/src".
// https://regex101.com/?flavor=javascript&regex=%5E%28.%2B%3F%29%5C%2F%5C.claude%5C%2Fworktrees%5C%2F%5B%5E%2F%5D%2B&flags=gm&testString=%2Fapp%2F.claude%2Fworktrees%2Fc%0A%2Fapp%2F.claude%2Fworktrees%2Fc%2Fsrc%0A%2Fapp%2Fsrc
export const UNDER_WORKTREE = /^(.+?)\/\.claude\/worktrees\/[^/]+/

/** `part` is a read that did not bring the file whole yet: the run's index has no use for it. */
type How = 'read' | 'part' | 'edit'
export type Touch = { readonly path: string; readonly how: How; readonly total: number }
type Range = readonly [from: number, to: number]
/** Lines from which a file is dear enough to ask a teammate about. */
const LARGE_LINES = 500
export const EDITS: ReadonlySet<string> = new Set(['Edit', 'Write', 'NotebookEdit'])

/** What this conversation saw touched in one run: the lines read by `member\npath`, who holds a path whole, what was logged. */
type Index = { readonly dir: string; readonly ranges: Map<string, readonly Range[]>; readonly holders: Map<string, Set<string>>; readonly logged: Set<string>; readonly hinted: Set<string> }
let index: Index | undefined

/** Whether RANGES together hold every line from 1 to TOTAL. */
export function holdsWhole(ranges: readonly Range[], total: number): boolean {
  const reached = [...ranges].sort(([a], [b]) => a - b).reduce((end, [from, to]) => from <= end + 1 ? Math.max(end, to) : end, 0)
  return total > 0 && reached >= total
}

/** RAW, a path a tool was given, as named from the project folder ROOT, a member's own worktree read as the project; undefined outside it. */
export function projectPath(raw: string, root: string): string | undefined {
  const parts = (raw.startsWith('/') ? raw : `${root}/${raw}`).split('/').reduce<readonly string[]>((kept, part) => {
    if (part === '..') return kept.slice(0, -1)
    return part && part !== '.' ? [...kept, part] : kept
  }, [])
  const path = `/${parts.join('/')}`
  const project = UNDER_WORKTREE.exec(root)?.[1] ?? root
  const own = UNDER_WORKTREE.exec(path)
  const base = own?.[1] === project ? own[0] : project
  return path.startsWith(`${base}/`) && !path.startsWith(`${base}/.swarm/`) ? path.slice(base.length + 1) : undefined
}

/** The lines a Read brought: the host types a tool's result as unknown, so each field is checked. */
function linesOf(result: unknown): { range: Range; total: number } | undefined {
  const file = (result as { file?: { startLine?: unknown; numLines?: unknown; totalLines?: unknown } } | undefined)?.file
  if (typeof file?.numLines !== 'number' || typeof file.totalLines !== 'number') return undefined
  const from = typeof file.startLine === 'number' ? file.startLine : 1
  return { range: [from, from + file.numLines - 1], total: file.totalLines }
}

async function indexOf($: EngineInterface, dir: string): Promise<Index> {
  if (index?.dir === dir) return index
  const made: Index = { dir, ranges: new Map(), holders: new Map(), logged: new Set(), hinted: new Set() }
  // What the run knew before this module loaded: a line cut short says nothing.
  const kept = await $.fs.read(`${dir}/touched.jsonl`).catch(() => '')
  kept.split('\n').forEach(line => {
    try {
      const one = JSON.parse(line) as { member?: unknown; path?: unknown; how?: unknown }
      if (one.how === 'read' && typeof one.path === 'string' && typeof one.member === 'string') hold(made, one.member, one.path)
    } catch {
      return
    }
  })
  index = index?.dir === dir ? index : made
  return index
}
const hold = (at: Index, member: string, path: string): void => {
  at.holders.set(path, new Set([...at.holders.get(path) ?? [], member]))
}

/** Keeps that MEMBER of the run at DIR touched a file with TOOL, one line on the run's index for each new thing; undefined for a call that touched none. */
export async function touch($: EngineInterface, dir: string, member: string, call: { readonly tool: string; readonly target: string; readonly root: string; readonly result: unknown }): Promise<Touch | undefined> {
  const path = call.target && projectPath(call.target, call.root)
  if (!path) return undefined
  const at = await indexOf($, dir)
  const read = call.tool === 'Read' ? linesOf(call.result) : undefined
  const key = `${member}\n${path}`
  if (read) at.ranges.set(key, [...at.ranges.get(key) ?? [], read.range])
  const isWhole = read !== undefined && holdsWhole(at.ranges.get(key) ?? [], read.total)
  const seen: How = isWhole ? 'read' : 'part'
  const how: How = EDITS.has(call.tool) ? 'edit' : seen
  if (isWhole) hold(at, member, path)
  if (how !== 'part' && !at.logged.has(`${key}\n${how}`)) {
    at.logged.add(`${key}\n${how}`)
    logEvent($, dir, 'touched', { member, path, how })
  }
  return { path, how, total: read?.total ?? 0 }
}

/** MEMBER wrote on the board: its next edit of a file is news again, as the count of two members' questions rests on it. */
export function forgetEdits(member: string): void {
  if (index) [...index.logged].filter(key => key.startsWith(`${member}\n`) && key.endsWith('\nedit')).forEach(key => index?.logged.delete(key))
}

/**
 * The teammates that hold whole the large file MEMBER has read a part of; nothing once it holds the file itself, changed
 * it, or was told (`toldOf`).
 */
export function holdersToAsk(member: string, touched: Touch): readonly string[] {
  if (!index || touched.how !== 'part' || touched.total < LARGE_LINES) return []
  const key = `${member}\n${touched.path}`
  if (index.hinted.has(key) || index.logged.has(`${key}\nedit`)) return []
  return [...index.holders.get(touched.path) ?? []].filter(name => name !== member)
}
/** MEMBER was named a teammate that holds PATH: once is enough. */
export function toldOf(member: string, path: string): void {
  index?.hinted.add(`${member}\n${path}`)
}
