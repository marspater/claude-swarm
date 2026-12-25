// What a command's output puts into a member's context: past one page the middle goes to a file in the run folder.
import type { EngineInterface, ToolCallResult } from 'claude-code'

/** The most characters of one Bash output a member's context takes: each is read again at every later step. */
export const OUTPUT_PAGE = 12_000
/** The most lines of a kept output one Read takes: more would bring back what the page left out. */
export const OUTPUT_LINES = 300

const outputsOf = (dir: string): string => `${dir}/outputs`

// What a tool use's id and a member's name are made of, so the two make one file name. Matches "toolu_01AbC-9"; rejects
// "../x" and "".
// https://regex101.com/?flavor=javascript&regex=%5E%5B%5Cw-%5D%2B%24&flags=gm&testString=toolu_01AbC-9%0A..%2Fx%0A
const FILE_WORD = /^[\w-]+$/

const linesIn = (text: string): number => text.split('\n').length

/** OUTPUT with its middle left out, cut between lines where it can be, naming the lines that PATH holds instead. */
export function clipToFile(output: string, path: string, limit: number = OUTPUT_PAGE): string {
  if (output.length <= limit) return output
  const half = Math.floor(limit / 2)
  const lastBreak = output.lastIndexOf('\n', half)
  const nextBreak = output.indexOf('\n', output.length - half)
  const head = output.slice(0, lastBreak > 0 ? lastBreak : half)
  const tail = output.slice(nextBreak < 0 ? output.length - half : nextBreak + 1)
  const all = linesIn(output)
  // A cut inside a line leaves part of that line out, so the line counts as left out.
  const from = linesIn(head) + (lastBreak > 0 ? 1 : 0)
  const to = all - linesIn(tail) + (nextBreak < 0 ? 1 : 0)
  return `${head}\n[Swarm: lines ${from}-${to} of ${all} are left out here to keep your context small. ${path} holds the whole output: Read only the lines you need of it, with offset and limit, instead of running the command again.]\n${tail}`
}

/**
 * RAN, a Bash result of MEMBER's in the run at DIR, with its middle kept in a file. The file is written first: where it
 * cannot be, the output stays whole. An output the host itself saved (`persistedOutputPath`) reaches the model as a short
 * preview already, and an error's is no record a hook may change.
 */
export async function clippedForMember($: EngineInterface, ran: ToolCallResult, dir: string, member: string, id: unknown): Promise<ToolCallResult> {
  if (ran.deny !== undefined || ran.isError || typeof ran.result !== 'object' || !ran.result) return ran
  // The host types a tool's result as unknown here: read as optional, and as text.
  const output = ran.result as { readonly [field in 'stdout' | 'stderr' | 'isImage' | 'persistedOutputPath' | 'structuredContent' | 'rawOutputPath']?: unknown }
  if (output.isImage || output.persistedOutputPath || output.structuredContent || output.rawOutputPath) return ran
  const printed = [output.stdout, output.stderr].filter(text => typeof text === 'string' && text).join('\n')
  if (printed.length <= OUTPUT_PAGE || typeof id !== 'string' || !FILE_WORD.test(id) || !FILE_WORD.test(member)) return ran
  const path = `${outputsOf(dir)}/${member}-${id}.txt`
  try {
    await $.fs.write(path, printed)
  } catch {
    return ran
  }
  return { ...ran, result: { ...output, stdout: clipToFile(printed, path), stderr: '' } }
}

/** Why a member's Read of a kept output is refused, or undefined: one with no range, or a wide one, brings it all back. */
export function wholeOutputRead(e: { readonly file_path?: unknown; readonly limit?: unknown }, dir: string): string | undefined {
  if (!String(e.file_path).startsWith(`${outputsOf(dir)}/`)) return undefined
  const limit = Number(e.limit)
  if (limit > 0 && limit <= OUTPUT_LINES) return undefined
  return `Nothing was read: this file is an output kept out of your context. Read the lines you need with offset and limit, at most ${OUTPUT_LINES} at a time.`
}

/** Why a member's Read of a whole document is refused, or undefined: its brief gave it its part of each of SLICED. */
export async function slicedRead($: EngineInterface, e: { readonly file_path?: unknown; readonly limit?: unknown; readonly offset?: unknown }, sliced: readonly string[] | undefined): Promise<string | undefined> {
  if (!Array.isArray(sliced) || !sliced.length || e.limit !== undefined || e.offset !== undefined) return undefined
  const path = String(e.file_path)
  let real = path
  try {
    real = (await $.fs.stat(path, { resolve: true })).realPath ?? path
  } catch {
    // Compared as typed: the refusal saves tokens, it guards nothing.
  }
  return sliced.includes(real)
    ? 'Nothing was read: your brief names the file that holds your part of this document. Read that file. For a line it lacks, Grep the document, then Read a range of it with offset and limit.'
    : undefined
}
