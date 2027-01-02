// A member's hand-back as the host delivers it: who sent it, its frame, its turn's end, and the parts it is posted in.
import type { EngineInterface } from 'claude-code'

import type { Post } from '../types'
import type { Roster } from './roster'
import { head } from './text'

/** A notification the host delivers into the conversation: a hand-back, a task notification or a message. */
export interface Delivery { readonly text: string; readonly origin: { readonly kind: string } }

/**
 * The agent that sent a notification, read off its envelope alone: a peer message's first `<agent-message from>`
 * frame, a task notification's opening `<task-id>`, a SendMessage delivery's `Message from ID:`. The text inside may
 * name any agent; a format not known here names none.
 */
export function senderOf(e: Delivery): string | undefined {
  const envelope = e.origin.kind === 'peer' ? /<agent-message from="([^"]+)">/
    : e.origin.kind === 'task-notification' ? /^\s*<task-notification>\s*<task-id>([^<]+)<\/task-id>/
    : e.origin.kind === 'peer-send-message' ? /^Message from ([^\s:]+):/ : undefined
  return envelope?.exec(e.text)?.[1]?.trim() || undefined
}

/**
 * A member's final report that is in no board post is put there in its name, and the coordinator gets a pointer in
 * its place: on the board a replacement, a dependent and the verifier can read it, and the member need not be woken,
 * at the price of its whole context, to copy it over. Seen live: three investigators stopped by a pause held their
 * findings only in a hand-back, and were woken at 290k tokens each to post them. Only a report of some length from a
 * live member; closing words after the member's own report are kept apart (see `closingWrite`).
 */
export const HANDBACK_MIN = 400

const HANDBACK_PART = 11_000

// A hand-back's sender and body, the body untrimmed (callers trim it: a `\s*` on each side of a lazy group backtracks
// quadratically on a long blank run, S8786). The host indents every line of the report and closes the frame at column
// zero, so a closer the report quotes is never taken for it: the body ends at the first closer that starts a line, or,
// with none (an inline frame), at a closer no line-start closer follows. Matches
// '<agent-message from="w1"> [Subagent hand-back] done </agent-message>' → ("w1", " done ");
// '<agent-message from="w1">\n[Subagent hand-back]\n  quotes </agent-message> here\n</agent-message>' → ("w1", "\n  quotes </agent-message> here");
// rejects a message with no hand-back marker.
// https://regex101.com/?flavor=javascript&regex=%3Cagent-message%20from%3D%22%28%5B%5E%22%5D%2B%29%22%3E%5Cs%2A%5C%5BSubagent%20hand-back%5C%5D%28%5B%5Cs%5CS%5D%2A%3F%29%28%3F%3A%5Cn%3C%5C%2Fagent-message%3E%7C%3C%5C%2Fagent-message%3E%28%3F%21%5B%5Cs%5CS%5D%2A%5Cn%3C%5C%2Fagent-message%3E%29%29&flags=g&testString=%3Cagent-message%20from%3D%22w1%22%3E%20%5BSubagent%20hand-back%5D%20done%20%3C%2Fagent-message%3E%0A%3Cagent-message%20from%3D%22w1%22%3E%0A%5BSubagent%20hand-back%5D%0A%20%20quotes%20%3C%2Fagent-message%3E%20here%0A%3C%2Fagent-message%3E
export const HANDBACK = /<agent-message from="([^"]+)">\s*\[Subagent hand-back\]([\s\S]*?)(?:\n<\/agent-message>|<\/agent-message>(?![\s\S]*\n<\/agent-message>))/

const HANDBACK_FRAME = /^The text below is the final report of a subagent[\s\S]*?The report follows:[ \t]*\n?/

// The host frames every hand-back with a note of its own: what the member said is measured and posted without it.
// The frame is read from the first word: the host puts a line break before it in a message it delivers, and none in a
// result. Seen 2026-12-30: 15 reports of a coordinator were kept with the frame for a third of their 2,000 characters.
export const unframed = (body: string): string => body.trimStart().replace(HANDBACK_FRAME, '').trim()

export const HANDBACK_POST = '@coordinator HAND-BACK'

// Versions of one turn end's closing words kept beside one post before they are said to the coordinator instead.
const HANDBACK_COPIES = 20

/** A member's turn end, read once for both checks below: the run's roster and board as they are now. */
export interface TurnEnd {
  readonly dir: string
  readonly owner: number
  readonly from: string
  readonly name: string
  readonly member: Roster[string]
  readonly posts: readonly Post[]
  /** Whether the turn this end belongs to ran board reads alone, taken before the first await (see `mirrorHandback`). */
  readonly readsOnly: boolean
  /** The member's turn count when READS_ONLY was taken: a later turn's start makes the flag no longer this end's. */
  readonly turn: number
}

/**
 * Paths a closing-words write of this module took, each with the words once its write was answered. A path is taken
 * before the write starts and never handed to another attempt, so two writes never share a file, and a write past its
 * time limit can land only in its own. On-disk exclusive lock files under `<run>/handbacks/.locks/` extend this
 * reservation across plugin reloads when an older load's write is still in flight.
 */
const closingPaths = new Map<string, string | undefined>()

const RESERVE_SCRIPT = [
  'import errno, os, sys',
  'd, p = sys.argv[1], sys.argv[2]',
  'os.makedirs(d, exist_ok=True)',
  'try:',
  '    os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))',
  'except OSError as e:',
  '    if e.errno == errno.EEXIST:',
  '        sys.exit(1)',
  '    sys.stderr.write(str(e))',
  '    sys.exit(2)',
].join('\n')

async function reserveClosingPath($: EngineInterface, lockDir: string, lockPath: string): Promise<boolean> {
  const res = await $.process.run(['python3', '-c', RESERVE_SCRIPT, lockDir, lockPath])
  if (res.exitCode === 0) return true
  if (res.exitCode === 1) return false
  throw new Error(res.stderr.trim() || `handback lock failed with exit code ${res.exitCode}`)
}

async function tryKeepClosingCopy(
  $: EngineInterface,
  path: string,
  lockDir: string,
  lockPath: string,
  words: string,
  taken: Map<string, string | undefined>,
): Promise<boolean> {
  if (taken.has(path)) return taken.get(path) === words
  if (await $.fs.exists(path)) return (await $.fs.read(path)) === words
  // Taken in the same synchronous step as the check above: another attempt that also found the name free skips it,
  // and the exclusive lock file reserves it on disk across plugin reloads.
  if (taken.has(path)) return false
  taken.set(path, undefined)
  if (!(await reserveClosingPath($, lockDir, lockPath))) return false
  await $.fs.write(path, words)
  taken.set(path, words)
  return true
}

export async function keepClosingNow(
  $: EngineInterface,
  end: TurnEnd,
  seq: number,
  words: string,
  taken: Map<string, string | undefined> = closingPaths,
): Promise<string | undefined> {
  const handbacksDir = `${end.dir}/handbacks`
  const lockDir = `${handbacksDir}/.locks`
  for (let copy = 1; copy <= HANDBACK_COPIES; copy++) {
    const copySuffix = copy > 1 ? `-${copy}` : ''
    const path = `${handbacksDir}/${end.name}-${seq}${copySuffix}.md`
    const lockPath = `${lockDir}/${end.name}-${seq}${copySuffix}.lock`
    if (await tryKeepClosingCopy($, path, lockDir, lockPath, words, taken)) return path
  }
  return undefined
}

/**
 * A hand-back rewritten for the coordinator: QUIET when it starts no turn, KEPT the file its closing words went to,
 * REPORTED when a post of this turn's holds the member's report.
 */
export interface Mirrored { readonly text: string; readonly quiet: boolean; readonly kept?: string; readonly reported: boolean }

/**
 * The board posts the hooks put a member's report in, by run folder and post number: the one proof that a post holds
 * this module's own delivery. The board's `handback` field is no proof — a member's own `post --handback` sets it too
 * (board.py's `is_handback` names both) — and no field the board writes says who wrote the post, so the hooks record
 * the report posts they made themselves. A record lost with a plugin reload names the kept file again, which is the
 * safe way round: a pointer too many costs a read, a pointer missing costs the correction. The folder alone keys one
 * run's posts, since it is never reissued: `new_run_folder` (board.py) mkdirs `<name>-<second>` and appends `x` on a
 * collision, so a later run, a pruned one or a deleted one's folder included, is never given a path these hooks saw.
 */
const hookPosts = new Map<string, Set<number>>()

/** Records that the hooks posted a member's report as post SEQ of run DIR. */
export function noteHookPost(dir: string, seq: number): void {
  const seen = hookPosts.get(dir)
  if (seen) seen.add(seq)
  else hookPosts.set(dir, new Set([seq]))
}

/**
 * Whether the member's board post at SEQ is the report itself, so the words kept beside it can hold nothing new: only a
 * post these hooks wrote from that report. A member's own READY, FINDING or verdict post, or its own `--handback` one,
 * can be corrected by the words after it (seen 2026-12-19: a READY of 11 reproduced findings followed by "Correction:
 * 10 reproduced, 1 refuted"), and no field says whether it was its last word, so its closing words stay discoverable.
 * Never read off the post's prose.
 */
const holdsReport = (end: TurnEnd, seq: number): boolean => hookPosts.get(end.dir)?.has(seq) === true

/**
 * What the coordinator is told when a member ended its turn right after posting to the board, post SEQ its own: the
 * post first, then the file its closing words were kept in. The board comes first because the report is usually there,
 * and naming the file routinely sent a coordinator to read it for nothing (seen 2026-12-19: ~90k tokens of run-folder
 * reads in one turn); the file is still named because a correction kept beside the post is in no post at all.
 */
export function reportedPointer(end: TurnEnd, seq: number, kept: string): string {
  if (holdsReport(end, seq)) return `@${end.name} reported on the board in post #${seq}. Read it there with the board's show action.`
  return `@${end.name} reported on the board in post #${seq}. Read it there with the board's show action; its closing words are kept whole in ${kept}, so open them only if that post leaves something open.`
}

/** A member's hand-back as read off the host's message: its BODY there, the REPORT without the host's frame. */
export interface HandBack { readonly e: Delivery; readonly end: TurnEnd; readonly body: string; readonly report: string; readonly others: boolean }

/**
 * REPORT in posts of at most HANDBACK_PART characters, each cut between whole characters: a cut at a fixed offset put
 * the two halves of a surrogate pair in two posts, and the board stored each as a replacement character.
 */
export function partsOf(report: string): string[] {
  if (!report) return []
  // A first cluster longer than a post (no real text) still moves on, by one whole code point.
  const part = head(report, HANDBACK_PART) || String.fromCodePoint(report.codePointAt(0) ?? 0)
  return [part, ...partsOf(report.slice(part.length))]
}
