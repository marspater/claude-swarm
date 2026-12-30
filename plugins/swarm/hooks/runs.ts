// What the hooks ask board.py, git and a run's folder, through the engine: nothing here keeps state of its own.
import type { AgentInfo, EngineInterface } from 'claude-code'

import { RUN, TRAILING_SLASHES, runsNamed } from './command'
import { normalizePath, resolveRealPath } from './guard'
import { budgetOf, envelopeOf, tokensUsed, type Report } from './roster'
import { TOASTS, clean, clipPlain, compact, head } from './text'
import { BOARD_READS, COMMIT_ID, PAGE, type BoardInput } from './board-tool'

// How long a board command may run before the host ends it and the call rejects; every other one has the host's own 30 s.
const LOOKUP_MS = 5000
/** For a command that may prepare a candidate or start a waiter, and for each call of the board tool. */
export const BOARD_WORK_MS = 60_000
/**
 * The limit of each board action that does not keep the host's. `attention` and `read` keep it: with a standing pass
 * they read every source file (`recent_stale_pass`, 5.4 s in the largest project seen), and one ended early keeps no
 * answer for the next. So do the writes, which wait for the board's lock while a `ready` holds it, and `restore`: asked
 * once a session, its failure leaves the run without its conversation.
 */
const ACTION_MS: ReadonlyMap<string, number> = new Map([
  ...['tail', 'wake', 'show', 'locate', 'agent-run'].map(action => [action, LOOKUP_MS] as const),
  ...['ready', 'verdict', 'dispatch', 'checks', 'prune'].map(action => [action, BOARD_WORK_MS] as const),
])

export function boardCommand($: EngineInterface, directory: string, args: string[], stdin?: string, timeoutMs = ACTION_MS.get(args[0] ?? '')) {
  return $.process.run(
    ['python3', `${$.plugin.root}/skills/swarm/scripts/board.py`, directory, ...args],
    { ...(stdin !== undefined && { stdin }), ...(timeoutMs !== undefined && { timeoutMs }) },
  )
}

/** The newest mention the board still owes each member a wake for: read off `wake` when only the board's tail was read. */
export async function owedBeforeTail($: EngineInterface, dir: string): Promise<Map<string, number>> {
  const listed = await boardCommand($, dir, ['wake']).catch(() => undefined)
  const owedTo = new Map<string, number>()
  if (listed?.exitCode !== 0) return owedTo
  for (const [, name, seq] of listed.stdout.matchAll(/^@(\S+) \S+ through #(\d+)/gm)) owedTo.set(name!, Number(seq))
  return owedTo
}

export async function reportOf($: EngineInterface, dir: string): Promise<Report | undefined> {
  try {
    const answer = await boardCommand($, dir, ['attention', '--json'])
    const report = JSON.parse(answer.stdout) as Report
    if (answer.exitCode !== 0 || !Array.isArray(report.items) || !report.members) return undefined

    return { ...report, items: report.items.map(item => ({ ...item, kind: clean(String(item.kind ?? '')), member: clean(String(item.member ?? '')), text: clean(String(item.text ?? '')) })) }
  } catch {
    return undefined // no python, or a board that failed: the pane still draws what it can
  }
}

export async function digest(value: string): Promise<string> {
  const key = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value))
  return [...new Uint8Array(key)].map(byte => byte.toString(16).padStart(2, '0')).join('')
}

export async function lookupKey($: EngineInterface): Promise<string> {
  return digest(await $.session.id())
}

export async function resolveRunDir($: EngineInterface, dir: string): Promise<string> {
  const cleanDir = dir.replace(TRAILING_SLASHES, '')
  if (cleanDir.startsWith('/')) return normalizePath(cleanDir)
  const cwd = await $.session.cwd()
  return normalizePath(`${cwd}/${cleanDir}`)
}

/**
 * The project's `.swarm` folder. Under the session's root, never its cwd: a coordinator's `cd` moves the cwd, and the
 * pane then found no run where the shell stood (seen 2026-12-07: a closed run's pane went empty before its export).
 */
export async function swarmRoot($: EngineInterface): Promise<string> {
  return `${await $.session.root()}/.swarm`
}

const SWARM_FOLDER = '/.swarm/'

/**
 * Whether DIR is a run of this session's project: a roster in the folder under the project's `.swarm` that DIR names
 * (an archived run's `archive/<name>` too), DIR being that same folder once every link in either is followed, since the
 * folder is printed as the command spelled it. A run of the same name under another `.swarm` is not it: reading only
 * the name bound `/tmp/.swarm/demo` whenever the project held a `demo`. A part neither path can resolve is compared as
 * spelled, so it never makes two folders one. A run made elsewhere, such as one a plugin developer makes in a
 * temporary folder to reproduce a bug, is not this conversation's to drive.
 */
export async function isProjectRun($: EngineInterface, dir: string): Promise<boolean> {
  const at = dir.lastIndexOf(SWARM_FOLDER)
  if (at < 0) return false
  try {
    const expected = `${await swarmRoot($)}/${dir.slice(at + SWARM_FOLDER.length)}`
    const [real, realExpected] = await Promise.all([resolveRealPath($, dir), resolveRealPath($, expected)])
    if (real !== realExpected) return false
    await $.fs.read(`${expected}/members.json`)
    return true
  } catch {
    return false
  }
}

/** Whether the roster of run DIR says it is closed. One that cannot be read is not known to be. */
export async function isClosedRun($: EngineInterface, dir: string): Promise<boolean> {
  try {
    const roster: unknown = JSON.parse(await $.fs.read(`${dir}/members.json`))
    return typeof roster === 'object' && roster !== null && 'closed' in roster && roster.closed === true
  } catch {
    return false
  }
}

// True when the project's newest run exists and is not closed.
export async function openRunHere($: EngineInterface): Promise<boolean> {
  try {
    const root = await swarmRoot($)
    const name = (await $.fs.read(`${root}/current`)).trim()
    if (!/^[\w.-]+$/.test(name) || name === '.' || name === '..') return false
    return (JSON.parse(await $.fs.read(`${root}/${name}/members.json`)) as { closed?: boolean }).closed !== true
  } catch {
    return false
  }
}

/**
 * Every process's working folder, as `leftRunning` reads it; undefined where this machine has no lsof. Rejects when the
 * scan itself failed. Exit 1 is no failure: nothing found, or some process could not be read and the rest is listed.
 */
export async function workingFolders($: EngineInterface): Promise<string | undefined> {
  try {
    const listed = await $.process.run(['lsof', '-b', '-w', '-a', '-d', 'cwd', '-Fpn'], { timeoutMs: 5000 })
    if (!listed.stdout.trim() && (listed.exitCode > 1 || listed.stderr.trim())) throw new Error(listed.stderr.trim() || `exit ${listed.exitCode}`)
    return listed.stdout
  } catch (error) {
    // A command that cannot start and one that ran out of time reject alike: only the first fails this too.
    if (!await $.process.run(['lsof', '-v'], { timeoutMs: 5000 }).then(() => true, () => false)) return undefined
    throw error
  }
}

/**
 * What still runs inside a retired member's own worktree, whose folder carries the agent's id. A process started in
 * the shared folder is not found: nothing ties it to the member that started it.
 */
export async function leftRunning($: EngineInterface, id: string, listing: string): Promise<{ pid: string; command: string }[]> {
  if (!/^[\w-]+$/.test(id)) return []
  const pids: string[] = []
  let pid = ''
  for (const line of listing.split('\n')) {
    if (line.startsWith('p')) pid = line.slice(1)
    // The folder itself or anything under it, and not another agent's whose id only starts alike.
    else if (line.startsWith('n') && /^\d+$/.test(pid) && (`${line}/`).includes(`/worktrees/agent-${id}/`)) pids.push(pid)
  }
  if (pids.length === 0) return []
  const found = [...new Set(pids)]
  const named = await $.process.run(['ps', '-o', 'pid=,comm=', '-p', found.join(',')]).catch(() => undefined)
  // `ps` only names them: when it fails, lsof has still found them. Exit 1 with nothing said is every one gone.
  if (!named || (named.exitCode !== 0 && named.stderr.trim())) return found.slice(0, 12).map(one => ({ pid: one, command: 'name unknown' }))
  return named.stdout.split('\n').flatMap(line => {
    // A `ps` line's pid and command: " 4242 /usr/bin/python3" → ("4242", "/usr/bin/python3"); " 4242 " has no command.
    // https://regex101.com/?flavor=javascript&regex=%5E%5Cs%2A%28%5Cd%2B%29%5Cs%2B%28%5CS.%2A%29%24&flags=gm&testString=%204242%20%2Fusr%2Fbin%2Fpython3%0A%204242%20
    const match = /^\s*(\d+)\s+(\S.*)$/.exec(line)
    return match ? [{ pid: match[1]!, command: clean(match[2]!.split('/').pop() ?? '').slice(0, 40) }] : []
  }).slice(0, 12)
}

// A coordinator may type its board commands in any form (shell variables, a wrapper script), so
// ownership cannot rest on reading them. Starting a registered member is the act that shows it.
// The board never guesses between two unowned runs that both have the member: it answers AMBIGUOUS,
// unless the member's prompt names one of their folders.
export const AMBIGUOUS = '?'

// An open run this conversation could drive exists, and the name is not on its roster.
export const UNREGISTERED = '!'

export const WRONG_RUN = '-'

export async function adopt($: EngineInterface, name: string | undefined, prompt = ''): Promise<string> {
  if (!name) return ''
  try {
    const result = await boardCommand($, await swarmRoot($), ['locate', await lookupKey($), name, ...runsNamed(prompt)])
    if (result.exitCode === 3) return AMBIGUOUS
    if (result.exitCode === 4) return UNREGISTERED
    if (result.exitCode !== 0) return WRONG_RUN
    const dir = result.stdout.trim()
    if (!RUN.test(dir)) return ''
    return dir
  } catch {
    return WRONG_RUN
  }
}

/** One line of the run's debug log (`events.jsonl`), which `export` prints as the summary's timeline. Never awaited. */
export function logEvent($: EngineInterface, dir: string | undefined, kind: string, fields: Readonly<Record<string, unknown>>): void {
  if (dir) void boardCommand($, dir, ['event', kind, eventDetail(fields)]).catch(() => undefined)
}

// The board takes an event's detail as one JSON object of at most 4,000 characters and refuses a longer one whole.
// Cutting the JSON text made it no JSON, and the line was lost: each field is cut instead, to the first length here
// at which the whole fits.
const EVENT_CHARS = 3900

const EVENT_FIELD_CHARS = [Number.POSITIVE_INFINITY, 1000, 300, 80] as const

function eventDetail(fields: Readonly<Record<string, unknown>>): string {
  const within = (limit: number): string => JSON.stringify(Object.fromEntries(Object.entries(fields).map(([key, value]) => [key, fieldWithin(value, limit)])))
  return EVENT_FIELD_CHARS.map(within).find(text => text.length <= EVENT_CHARS) ??
    JSON.stringify({ clipped: clipPlain(Object.keys(fields).join(', '), EVENT_FIELD_CHARS.at(-1)) })
}

/** VALUE as logged with no more than LIMIT characters: a string cut at a word, anything longer as its cut JSON. */
function fieldWithin(value: unknown, limit: number): unknown {
  if (typeof value === 'string') return clipPlain(value, limit)
  const text = JSON.stringify(value) ?? ''
  return text.length <= limit ? value : clipPlain(text, limit)
}

/** A JSON object, none of its values checked: budgetOf and tokensUsed take no value of the roster on trust. */
const isObject = (value: unknown): value is Readonly<Record<string, unknown>> => typeof value === 'object' && value !== null && !Array.isArray(value)

/** Why a raise that went through resumed nothing, from the roster as it is now: the run still over its budget, by how much, or SAID, the reason in the person's words. */
export async function stillPaused($: EngineInterface, dir: string, raise: readonly string[], said: string): Promise<string> {
  let state: Readonly<Record<string, unknown>> | undefined
  try {
    const parsed: unknown = JSON.parse(await $.fs.read(`${dir}/members.json`))
    state = isObject(parsed) ? parsed : undefined
  } catch {
    state = undefined  // unreadable now: the board's own words are told instead
  }
  const limits = isObject(state?.limits) ? state.limits : undefined
  const usage = isObject(state?.usage) ? state.usage : undefined
  const budget = limits ? budgetOf({ limits }) : 0
  const used = tokensUsed(isObject(usage?.tokens) ? usage.tokens : undefined)
  if (raise[0] === 'limit' && budget && used >= budget) {
    return TOASTS.stillOver(compact(budget), compact(used), compact(used - budget))
  }
  return TOASTS.nothingResumed(raise[0] === 'member' ? `@${raise[1]}'s budget` : 'the budget', said)
}

/**
 * A run's folder name, by which it is found among the project's runs: the board names a run by its real path, which a
 * symlinked project folder (macOS's /tmp, say) spells otherwise than the session's folder.
 */
export const runName = (dir: string) => dir.slice(dir.lastIndexOf('/') + 1)

/** The project's run folders, newest first as the board orders them: `archive` and stray folders carry no run's name. */
export async function runNames($: EngineInterface, root: string): Promise<string[]> {
  // A run name's stamp without its collision suffix: "20261129-101500xx" → "20261129-101500"; a name without one is unchanged.
  // https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21x%29x%2A%24&flags=gm&testString=20261129-101500xx%0A20261129-101500
  const stamp = (name: string) => name.replace(/(?<!x)x*$/, '').slice(-15)
  return (await $.fs.list(root))
    .filter(entry => entry.kind === 'dir' && RUN.test(`/.swarm/${entry.name}`)).map(entry => entry.name)
    .sort((a, b) => stamp(b).localeCompare(stamp(a)) || b.localeCompare(a))
}

/**
 * The first run in `names` from `index` on, stepping by `by`. The live run is one; a folder without a roster, or with
 * one that cannot be read, is not, and is stepped over: one broken folder does not end the walk to the others.
 */
export async function runFromAt($: EngineInterface, root: string, names: string[], liveDir: string, index: number, by: 1 | -1) {
  for (; index >= 0 && index < names.length; index += by) {
    if (names[index] === runName(liveDir)) return { index, dir: liveDir }
    const dir = `${root}/${names[index]}`
    const roster = await $.fs.read(`${dir}/members.json`).catch(() => undefined)
    if (roster === undefined) continue
    try {
      // What board.py asks of a roster before it reads one: a folder holding less is no run to show.
      const state = JSON.parse(roster) as { closed?: boolean; title?: unknown; members?: { coordinator?: unknown } } | null
      if (typeof state?.title !== 'string' || typeof state.members?.coordinator !== 'object' || state.members.coordinator === null) continue
      return { index, dir, roster, isClosed: state.closed === true }
    } catch {
      continue
    }
  }
  return undefined
}

/** Runs one board command for the tool and answers in the tool's words: a failure is a deny, a long answer is cut to a page. */
export async function boardAnswer($: EngineInterface, dir: string, args: string[], stdin: string | undefined, e: BoardInput, onRefresh: () => void, page = PAGE): Promise<{ deny: string } | { result: string }> {
  const { action } = e
  const result = await boardCommand($, dir, args, stdin, BOARD_WORK_MS)
  if (result.exitCode !== 0) {
    const err = result.stderr.trim()
      .replace(/show --post=(\d+)/g, 'action "show" with seq $1')
      .replace(/board\.py \S+ (ready|revise)\b[^\n]*/g, 'action "$1" with text')
      // The board's own flags, as the tool's fields: `--uncovered='["x"]'` is uncovered ["x"], `--re=4,7` is re [4,7].
      // https://regex101.com/?flavor=javascript&regex=--uncovered%3D%27%28%5B%5E%27%5Cn%5D%2A%29%27&flags=g&testString=--uncovered%3D%27%5B%22x%22%5D%27%0A--uncovered%3D%5B%5D
      .replace(/--uncovered='([^'\n]*)'/g, 'uncovered $1')
      // "--re=4,7" becomes "re [4,7]"; "--reset" is left alone.
      // https://regex101.com/?flavor=javascript&regex=--re%3D%28%5B0-9%2C%5D%2B%29&flags=g&testString=--re%3D4%2C7%0A--reset
      .replace(/--re=([0-9,]+)/g, 're [$1]')
      .replaceAll('--re takes', 're takes')
    return { deny: err || 'The board action failed.' }
  }
  if (result.isStdoutTruncated) return { deny: 'The board response exceeded the tool limit. Use show with a post number, or ask the coordinator for help if it is a single long post.' }
  if (action === 'read' || !BOARD_READS.includes(action)) $.clock.after(0, onRefresh)
  if (action === 'show' && result.stdout.length > page) {
    if (e.seq) return { result: `${head(result.stdout, page)}\n(Cut here: the post is longer than one page.)` }
    // `show` has no page of its own: the newest posts are kept, from the start of a line.
    const kept = result.stdout.slice(-page)
    const nl = kept.indexOf('\n')
    const whole = kept.slice(nl + 1)
    // One line longer than the page has no start in it: its end is shown rather than nothing.
    let body = whole.trim() ? whole : kept
    if (body.length > 0 && body.charCodeAt(0) >= 0xdc00 && body.charCodeAt(0) <= 0xdfff) body = body.slice(1)
    return { result: `Earlier posts are left out: the history is longer than one page. Narrow it with a member filter, or open one post with seq.\n${body}` }
  }
  // The board cuts a post longer than the page and says how to see it whole, in shell words: the caller has the tool.
  return { result: result.stdout
    .replace(/\[cut to fit the page\. The whole post: show --post=(\d+)\]/g, '[cut to fit the page. The whole post: action "show" with seq $1]')
    .replace(/^(UNREAD: .*) Read them now: read \S+$/gm, '$1 Read them now: action "read"') }
}

/** The checkout's HEAD commit, or '' when git cannot say: a read that fails changes nothing. */
export function headOf($: EngineInterface, checkout: string) {
  return $.process.run(['git', '-C', checkout, 'rev-parse', 'HEAD'], { timeoutMs: 5000 })
    .then(answer => answer.exitCode === 0 && COMMIT_ID.test(answer.stdout.trim()) ? answer.stdout.trim() : '', () => '')
}

/** The two run figures only the user may raise, as they stand; 0 where none is set. */
export interface StandingBudget { readonly budget: number; readonly envelope: number }
export const NO_BUDGET = Object.freeze({ budget: 0, envelope: 0 } as const satisfies StandingBudget)
/**
 * What a run's roster says of it as a conversation takes it. `made`: nothing was spent in it and nobody was started,
 * which is how a run just made reads, with its two figures and whether its budget is still the board's to set (`limit
 * budget=` ends that, for good). `under-way`: an older run. `unread`: its roster could not be read.
 */
export type TakenRun =
  | ({ readonly state: 'made'; readonly isAllocated: boolean } & StandingBudget)
  | { readonly state: 'under-way' }
  | { readonly state: 'unread' }
const UNREAD_RUN = Object.freeze({ state: 'unread' } as const satisfies TakenRun)
const RUN_UNDER_WAY = Object.freeze({ state: 'under-way' } as const satisfies TakenRun)
const LIST_WAIT_MS = 5000
/** The host's agents. A list that does not answer in LIST_WAIT_MS fails as one that cannot be read does: no caller waits on it for good. */
export async function listAgents($: EngineInterface): Promise<AgentInfo[]> {
  let timer: { cancel: () => void } | undefined
  const late = new Promise<never>((_, reject) => {
    timer = $.clock.after(LIST_WAIT_MS, () => reject(new Error(`the agent list gave no answer in ${LIST_WAIT_MS} ms`)))
  })
  try {
    return await Promise.race([$.agent.list(), late])
  } finally {
    timer?.cancel()
  }
}
/**
 * Apart from `standingBudget`, where an unread roster stands for no budget: here the caller holds the run to the user's
 * word, and must not take an unread one for a run that names no figure. IS_OWED: its hold is still owed from when it
 * was made, so it is read as made whatever it has spent or started since.
 */
export async function takenRun($: EngineInterface, dir: string, isOwed = false): Promise<TakenRun> {
  try {
    const parsed: unknown = JSON.parse(await $.fs.read(`${dir}/members.json`))
    if (!isObject(parsed)) return UNREAD_RUN
    if (!isOwed && tokensUsed(isObject(parsed.usage) && isObject(parsed.usage.tokens) ? parsed.usage.tokens : {})) return RUN_UNDER_WAY
    // A member that was started has an agent: the run is under way, whatever was charged to it yet. Its id alone is a
    // word `member id=` takes from anyone, so only one the host started an agent under counts, by its id or its teammate address (the roster keeps the address where there is one); a host that cannot be
    // asked vouches for none, and the run is held to the user's word.
    const ids = Object.values(isObject(parsed.members) ? parsed.members : {}).flatMap(member => isObject(member) && typeof member.id === 'string' && member.id ? [member.id] : [])
    if (!isOwed && ids.length && (await listAgents($).catch(() => [])).some(agent => ids.includes(agent.id) || (agent.teammateId !== undefined && ids.includes(agent.teammateId)))) return RUN_UNDER_WAY
    const limits = isObject(parsed.limits) ? parsed.limits : {}
    return { state: 'made', budget: budgetOf({ limits }), envelope: envelopeOf({ limits }), isAllocated: Boolean(parsed.auto_budget) }
  } catch {
    return UNREAD_RUN
  }
}
/** What stands in the run TARGET names, as its caller chose it; NO_BUDGET when it cannot be read. */
export async function standingBudget($: EngineInterface, target: Promise<string>): Promise<StandingBudget> {
  const dir = await target.catch(() => '')
  if (!dir) return NO_BUDGET
  // The board's own word, never the pane's snapshot: that is as old as the last poll, and a raise judged against it
  // could pass a figure the saved budget does not allow. A roster this cannot read stands for no budget, so only a
  // figure the user wrote passes. Seen in a test: a budget raised to 3M while the snapshot still held 1M refused a cut
  // to 2M.
  try {
    const parsed: unknown = JSON.parse(await $.fs.read(`${dir}/members.json`))
    const limits = isObject(parsed) && isObject(parsed.limits) ? parsed.limits : {}
    return { budget: budgetOf({ limits }), envelope: envelopeOf({ limits }) }
  } catch {
    return NO_BUDGET
  }
}
