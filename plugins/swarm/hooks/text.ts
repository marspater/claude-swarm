// How board text is shown: cleaned of what a drawing refuses, labelled by its first line, cut to a size.
import type { AttentionItem, Cause, FindingAnswer, MemberStatus, Post, PostKind, Ruling, Swarm, VerdictOutcome } from '../types'

export const compact = (tokens: number) =>
  tokens >= 999_500 ? `${(tokens / 1e6).toFixed(1)}M` : tokens >= 1000 ? `${Math.round(tokens / 1000)}k` : String(tokens)

// Code and URLs, where an @name or a ? is no mention and no question, each replaced by a space so the words on
// either side stay apart: a fence, a run of three or more backticks closed by a later run at least as long that stands
// alone on its line (indented three spaces at most, only blanks after it, as CommonMark closes one), or the same of
// tildes opening a line; a code span, closed by the next run of exactly its
// length on its line; a URL up to its trailing punctuation. A run nothing closes is plain text. board.py's unquoted()
// mirrors it. One pass: the pattern this replaced rescanned the rest of the text per opener (S5852).
// Where the scan goes next, and whether the text it passes over is code or a URL (replaced) or plain text (kept).
interface Step { readonly to: number; readonly quoted: boolean }
// CommonMark: a fence opens on three or more marks, indented by three spaces at most.
const FENCE_MIN = 3
const FENCE_INDENT_MAX = 3
// A line break before a tilde fence: \n, \r, and the Unicode line and paragraph separators.
const LINE_BREAKS = '\n\r\u2028\u2029'
const BLANKS = ' \t'
const URL_SCHEME_END = '://'
const URL_TRAILING = '.,;:!)'
const URL_ASKED_BEFORE = '!)'
// One word character: "a", "_" and "1" match; "-" and " " do not.
// https://regex101.com/?flavor=javascript&regex=%5Cw&flags=g&testString=a_1%20-
const WORD = /\w/
// WORD per ASCII code, read by index: a regex test per character was most of the scan's time in the plugin sandbox.
const ASCII = 128
const WORD_CODES = Uint8Array.from({ length: ASCII }, (_, code) => (WORD.test(String.fromCharCode(code)) ? 1 : 0))

export function unquoted(text: string): string {
  const n = text.length
  const runs = (ch: string) => {
    const length = new Int32Array(n + 1)
    for (let j = n - 1; j >= 0; j--) length[j] = text[j] === ch ? length[j + 1]! + 1 : 0
    return length
  }
  const ticks = runs('`'), tildes = runs('~'), spaces = runs(' ')
  const lineStart = (j: number) => j === 0 || LINE_BREAKS.includes(text[j - 1]!)
  // Whether only blanks follow each place on its line.
  const bareTail = new Uint8Array(n + 1).fill(1)
  for (let j = n - 1; j >= 0; j--) bareTail[j] = LINE_BREAKS.includes(text[j]!) || (BLANKS.includes(text[j]!) && bareTail[j + 1]) ? 1 : 0
  // The run of MARKS opening the line at j, and that run when it may close a fence: `~~~ x` opens one, never closes it.
  const fenceAt = (j: number, marks: Int32Array) => lineStart(j) && spaces[j]! <= FENCE_INDENT_MAX ? marks[j + spaces[j]!]! : 0
  const closerAt = (j: number, marks: Int32Array) => {
    const length = fenceAt(j, marks)
    return length && bareTail[j + spaces[j]! + length] ? length : 0
  }
  // The longest closing run of ticks and of tildes at or after each place. And where the next run of each length starts
  // on the same line: a span closes only on a run of exactly its own length.
  const ticksLater = new Int32Array(n + 1), tildesLater = new Int32Array(n + 1), span = new Int32Array(n).fill(-1)
  let sameLength = new Map<number, number>()
  for (let j = n - 1; j >= 0; j--) {
    const run = j === 0 || text[j - 1] !== '`' ? ticks[j]! : 0
    ticksLater[j] = Math.max(closerAt(j, ticks), ticksLater[j + 1]!)
    tildesLater[j] = Math.max(closerAt(j, tildes), tildesLater[j + 1]!)
    // A span ends with its line, whatever ends the line: \r and \r\n as \n. `a\rb` was once read as one span.
    if (LINE_BREAKS.includes(text[j]!)) sameLength = new Map()
    if (run) {
      span[j] = sameLength.get(run) ?? -1
      sameLength.set(run, j)
    }
  }
  // Index scans over the run tables: a pipeline would allocate per character and lose the linear bound this exists for.
  const isWord = (j: number) => {
    const code = text.charCodeAt(j)
    return code < ASCII && WORD_CODES[code] === 1
  }
  const isWordStart = (p: number) => isWord(p) && (p === 0 || !isWord(p - 1))
  // Only these places can open a quote: every other character steps on by one, with nothing built for it.
  const mayOpen = (p: number) => text[p] === '`' || isWordStart(p) || fenceAt(p, tildes) >= FENCE_MIN
  // A run of backticks that opens a fence: it starts its line, and no backtick follows on it.
  const opensFence = (p: number, after: number) => {
    let start = p
    while (start > 0 && p - start <= FENCE_INDENT_MAX && text[start - 1] === ' ') start--
    if (p - start > FENCE_INDENT_MAX || !lineStart(start)) return false
    for (let j = after; j < n && !LINE_BREAKS.includes(text[j]!); j++) if (text[j] === '`') return false
    return true
  }
  const stepFrom = (p: number): Step => {
    if (text[p] === '`') {
      const r = ticks[p]!, after = p + r
      // A run that opens no fence is a span when one closes on its line: "x ```a``` y" leaves a later fence alone.
      // With neither, it is still closed as a fence, as before: text that may be code stays hidden.
      if (r >= FENCE_MIN && ticksLater[after]! >= r && (span[p]! < 0 || opensFence(p, after))) {
        let close = after
        while (closerAt(close, ticks) < r) close++
        return { to: close + spaces[close]! + ticks[close + spaces[close]!]!, quoted: true }
      }
      // A run nothing closes is passed over whole: a shorter run inside it opens nothing.
      return span[p]! >= 0 ? { to: span[p]! + r, quoted: true } : { to: after, quoted: false }
    }
    const opener = fenceAt(p, tildes)
    if (opener >= FENCE_MIN) {
      const after = p + spaces[p]! + opener
      if (tildesLater[after]! >= opener) {
        let close = after
        while (closerAt(close, tildes) < opener) close++
        return { to: close + spaces[close]! + tildes[close + spaces[close]!]!, quoted: true }
      }
    }
    if (isWordStart(p)) {
      let word = p
      while (word < n && isWord(word)) word++
      // A word that names no scheme is passed over whole, so its tail is never read as a word start.
      if (!text.startsWith(URL_SCHEME_END, word)) return { to: word, quoted: false }
      const start = word + URL_SCHEME_END.length
      let stop = start
      // Up to the next blank: "a.b c" stops before " "; "a.b" runs to its end.
      // https://regex101.com/?flavor=javascript&regex=%5Cs&flags=g&testString=a.b%20c
      while (stop < n && !/\s/.test(text[stop]!)) stop++
      let kept = stop
      // "https://a.b?!" asks, as "https://a.b?" does: the mark is looked for behind a closing "!" or ")". "?." does not.
      while (kept > start && URL_ASKED_BEFORE.includes(text[kept - 1]!)) kept--
      kept = kept > start && text[kept - 1] === '?' ? kept - 1 : stop
      while (kept > start && URL_TRAILING.includes(text[kept - 1]!)) kept--
      if (stop > start) return { to: Math.max(kept, start + 1), quoted: true }
    }
    return { to: p + 1, quoted: false }
  }
  let out = '', last = 0
  for (let p = 0; p < n;) {
    if (!mayOpen(p)) {
      p++
      continue
    }
    const { to, quoted } = stepFrom(p)
    if (quoted) {
      out += `${text.slice(last, p)} `
      last = to
    }
    p = to
  }
  return out + text.slice(last)
}

// The same rule as board.py: @name at a word start, never an email or a path.
const MENTION = /(?<![\w.@/])@([A-Za-z][\w-]*)/g
// A post's author named as its source ("per @lead #5", "from @novelty (post #6)") addresses nobody: board.py's CITED.
const CITE = String.raw`@[A-Za-z][A-Za-z0-9_-]*(?:['’]s)?[ \t]*\(?(?:(?:posts?|in)[ \t]+)?#[0-9]+\)?`
const CITED = new RegExp(String.raw`(?:\b(?:from|per|see|by|in|of|via|cf\.?)[ \t]+|\()${CITE}(?:[ \t]*(?:,|and|&)[ \t]*${CITE})*`, 'gi')
/** The names TEXT addresses, as board.py's mentions() reads them: outside code, and not a post's author it cites. */
export const mentions = (text: string) => new Set(
  [...unquoted(text).replace(CITED, ' ').matchAll(MENTION)].map(m => (m[1] ?? '').toLowerCase())
    // A name without its trailing dashes and underscores: "worker-_" → "worker"; "worker" is unchanged.
    // https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B-_%5D%29%5B-_%5D%2B%24&flags=gm&testString=worker-_%0Aworker
    .flatMap(name => [name, name.replace(/(?<![-_])[-_]+$/, '')]),
)
// A question mark that asks, in a run of them too ("sure??"), and none of `a ?? b`, `a?.b`,
// `name?: type` or `c ? a : b`.
const QUESTION_MARK = /(?<![ \t]\?)(?:(?<![ \t])\?|\?(?![ \t][^\n?]*[ \t]:))(?!\?|\.?\w|:)/
// An optional type named in prose ("inferred String? because") asks nothing. Only before a
// word that carries a statement on: "may I edit ListView? it is outside my paths" still asks.
const OPTIONAL = /(?<![@A-Za-z0-9_])[A-Z][A-Z0-9_]*[a-z][A-Za-z0-9_]*\?(?=[ \t]+(?:because|since|so|and|but|as|is|was|are|were|in|at|on|by|for|from|to|with|not|nil|null|none)(?![A-Za-z0-9_])|[ \t]+or[ \t]+(?:nil|null|none)(?![A-Za-z0-9_])|[ \t]*(?:[,;\]>=]|->))/g
// A clause, past its leading blanks and mentions, opened by a word that asks. In one,
// "May I edit ListView? and its tests too." is a question, so its optional type is not masked. Each name and
// separator run ends where its class does, so a failed word backtracks into nothing: `@xmay` is one mention.
// Matches "Must I edit" → "Must" and "@coordinator don't we" → "@coordinator don't"; rejects "it takes Date" and "mustard".
// https://regex101.com/?flavor=javascript&regex=%5E%5B%20%5Ct%5D%2A%28%3F%21%5B%20%5Ct%5D%29%28%3F%3A%40%5BA-Za-z0-9_-%5D%2B%28%3F%21%5BA-Za-z0-9_-%5D%29%5B%20%5Ct%2C%3A%5D%2A%28%3F%21%5B%20%5Ct%2C%3A%5D%29%29%2A%28%3F%3A%28%3F%3Amay%7Ccan%7Ccould%7Cshould%7Cshall%7Cwill%7Cwould%7Cdo%7Cdoes%7Cdid%7Cis%7Care%7Cwas%7Cwere%7Chas%7Chave%7Chad%7Cmust%7Cmight%7Cneed%7Cam%7Cought%29%28%3F%3An%5B%27%E2%80%99%5Dt%29%3F%7Cwon%5B%27%E2%80%99%5Dt%7Cshan%5B%27%E2%80%99%5Dt%7Cwhich%7Cwhat%7Cwho%7Cwhom%7Cwhose%7Cwhere%7Cwhen%7Cwhy%7Chow%29%28%3F%21%5BA-Za-z0-9_%5D%29&flags=gim&testString=Must%20I%20edit%0A%40coordinator%20don%27t%20we%0Ait%20takes%20Date%0Amustard
const INTERROGATIVE = /[ \t]*(?![ \t])(?:@[A-Za-z0-9_-]+(?![A-Za-z0-9_-])[ \t,:]*(?![ \t,:]))*(?:(?:may|can|could|should|shall|will|would|do|does|did|is|are|was|were|has|have|had|must|might|need|am|ought)(?:n['’]t)?|won['’]t|shan['’]t|which|what|who|whom|whose|where|when|why|how)(?![A-Za-z0-9_])/iy
// A quotation that opens after a blank and closes on a word's end, so two stray marks never hide the words between them.
// 'he said "why?" twice' → '"why?"'; rejects 'the 5" panel: may I widen it? the 7" one stays'.
// https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B%5E%5Cs%28%5D%29%22%28%3F%3D%5CS%29%5B%5E%22%5Cn%5D%2A%28%3F%3C%3D%5CS%29%22%28%3F%21%5B%5Cw%22%5D%29&flags=g&testString=he%20said%20%22why%3F%22%20twice%0Athe%205%22%20panel%3A%20may%20I%20widen%20it%3F%20the%207%22%20one%20stays
const QUOTATION = /(?<![^\s(])"(?=\S)[^"\n]*(?<=\S)"(?![\w"])/g
/**
 * Whether a closing report may ask something: any question mark in its own words, a type's (`String?`) and a ternary's
 * included. A question missed there waits unseen, which costs a run; a turn spent on none costs only that turn.
 */
export const holdsQuestion = (text: string): boolean => unquoted(text).replace(QUOTATION, ' ').includes('?')
export const hasQuestion = (text: string) => {
  // A question quoted whole on one line is somebody else's, told as part of a report: it asks nothing.
  // Whole spans are taken in order, so a closing quote never opens the next one.
  const plain = unquoted(text).replace(/"[^"\n]*"/g, span => span.includes('?') ? ' ' : span)
  // The clause starts after the last stop before the type. Each stretch is searched once, and a
  // type's own mark is a stop, so no clause is read twice: many types in a long text stay linear.
  let scanned = 0
  let start = 0
  const masked = plain.replace(OPTIONAL, (found: string, at: number) => {
    for (let i = at - 1; i >= scanned; i--) {
      // A clause's stop: a `?` or a newline always; `.`, `!`, `;` and `:` only before a space, a tab or a
      // newline, so not inside `src/a.ts`.
      if (plain[i] === '?' || plain[i] === '\n' || ('.!;:'.includes(plain[i]!) && ' \t\n'.includes(plain[i + 1]!))) {
        start = i + 1
        break
      }
    }
    scanned = at
    INTERROGATIVE.lastIndex = start
    return INTERROGATIVE.test(plain) ? found : ' '
  })
  return QUESTION_MARK.test(masked)
}

// A long post is cut here until it is expanded.
export const CLIP = 480
// What a post is, read off its first line, for a chip beside the sender.
export function kindOf(text: string): { label: string; color: 'suggestion' | 'success' | 'error' | 'warning' } | undefined {
  const first = text.split('\n')[0] ?? ''
  const word = /^(?:@[\w-]+[ \t,:]*)*(BRIEF|NOT PASSED|NOT VERIFIED|VERIFIED|READY|REVISE|FINDING|SHUTDOWN)\b/.exec(first)?.[1]
  if (word === 'BRIEF') return { label: word, color: 'suggestion' }
  if (word === 'NOT PASSED' || word === 'NOT VERIFIED') return { label: word, color: 'error' }
  if (word === 'VERIFIED' || word === 'READY') return { label: word, color: 'success' }
  if (word === 'REVISE' || word === 'SHUTDOWN') return { label: word, color: 'warning' }
  if (word === 'FINDING') return { label: word, color: 'suggestion' }

  return undefined
}

// A verdict action's outcome as the word its post is labelled with, a verifier's rulings on a finding and a worker's
// answers to one: board.py's OUTCOMES, RULINGS and ANSWERS, kept equal by tests/parity.json.
export const OUTCOME_WORDS = Object.freeze({ pass: 'VERIFIED', fail: 'NOT PASSED', blocked: 'NOT VERIFIED' } as const satisfies Record<VerdictOutcome, string>)
// A report post's kind as the word it is labelled with, as OUTCOME_WORDS is a verdict's.
export const KIND_WORDS = Object.freeze({ ready: 'READY', revise: 'REVISE', finding: 'FINDING' } as const satisfies Record<PostKind, string>)
export const RULINGS = Object.freeze(['resolved', 'open'] as const satisfies readonly Ruling[])
export const ANSWER_STATUSES = Object.freeze(['fixed', 'disputed'] as const satisfies readonly FindingAnswer['status'][])
// What a verdict's finding came from: board.py's CAUSES, kept equal by tests/parity.json.
const CAUSE_LIST = ['compile', 'unit', 'integration', 'seam', 'hygiene', 'spec-miss', 'design', 'review', 'infra'] as const satisfies readonly Cause[]
// Every Cause is listed: one types/index.d.ts adds and the list leaves out fails to compile here.
true satisfies [Cause] extends [(typeof CAUSE_LIST)[number]] ? true : never
export const CAUSES = Object.freeze(CAUSE_LIST)
const BRIEF = 'BRIEF'

/** The members a post briefs by its `brief` field, comma-joined, '' for none: one name is that member's own brief, several a shared one (tests/parity.json `brief`). */
export function briefOf(post: Pick<Post, 'brief'>): string {
  return (post.brief ?? '').split(',').filter(Boolean).join(',')
}

/** A post's chip as its first line labels it, save that only the board's `brief` field makes a brief. */
export function headingOf(post: Pick<Post, 'text' | 'brief'>): ReturnType<typeof kindOf> {
  if (post.brief) return kindOf(BRIEF)
  const kind = kindOf(post.text)
  return kind?.label === BRIEF ? undefined : kind
}

// What a post is, as the feed labels it: a verdict action's post by its recorded outcome, any other by kindOf, save
// that a pass of a partial candidate says so and names the workers it covered, in a tone of its own, since it is not
// the run's pass.
export function verdictOf(post: Post):
  (NonNullable<ReturnType<typeof kindOf>> & { covered?: string[] }) | undefined {
  const kind = post.outcome ? kindOf(OUTCOME_WORDS[post.outcome]) : headingOf(post)
  if (kind?.label !== 'VERIFIED' || post.partial !== true) return kind
  const covered = post.members ?? []
  return { label: 'PARTIAL PASS', color: 'warning', covered }
}

// Removes a leading kind token when the caller already renders it as a header chip.
export function stripKind(text: string): string {
  return text.replace(/^(?:@[\w-]+[ \t,:]*)*(BRIEF|NOT PASSED|NOT VERIFIED|VERIFIED|READY|REVISE|FINDING|SHUTDOWN)\b[ \t:,-]*\n*/, '')
}

// A post's body under a header that shows its kind as a chip. The word goes only when the chip really shows it:
// a kind word on line two is prose to the board and to kindOf, so it stays in the body, as does a word the post's
// heading does not show (a leading READY on a post the board recorded as a brief).
const showsOwnWord = (post: Post): boolean => {
  const own = kindOf(post.text)?.label
  return own !== undefined && headingOf(post)?.label === own
}
export const chipped = (post: Post, text = bodyOf(post)) => (showsOwnWord(post) ? stripKind(text) : text).replace(/^\n+/, '')

// A post as the feed shows it: the header already names the recipients and the kind, and a full
// commit id is noise, so the body starts at what the post says.
export function bodyOf(post: Post): string {
  const text = post.to.length > 0 ? post.text.replace(/^(?:@[\w-]+[ \t,:]*)+(?:\n)?/, '') : post.text

  return text.replace(/\b([0-9a-f]{8})(?:[0-9a-f]{32}|[0-9a-f]{56})\b/g, '$1')
}

// Text and Markdown refuse control characters other than tab and newline, and one refused character blanks
// the whole pane: board text is written by agents and may carry CRs, ANSI colour codes or other controls.
export function clean(text: string): string {
  return text
    .replace(/\r\n?/g, '\n')
    .replace(/\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)/g, '')
    .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, '')
    .replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/g, '')
}

const graphemeSegmenter = typeof Intl !== 'undefined' && 'Segmenter' in Intl
  ? new Intl.Segmenter(undefined, { granularity: 'grapheme' })
  : undefined

// A cut never ends inside a grapheme cluster or between the two halves of a surrogate pair.
export function head(text: string, length: number): string {
  if (length <= 0) return ''
  if (text.length <= length) return text
  if (graphemeSegmenter) {
    let end = 0
    for (const { segment, index } of graphemeSegmenter.segment(text)) {
      if (index + segment.length > length) break
      end = index + segment.length
    }
    // A first cluster longer than the cut leaves nothing: half of one is no character.
    return text.slice(0, end)
  }
  const last = text.charCodeAt(length - 1)
  return text.slice(0, last >= 0xd800 && last <= 0xdbff ? length - 1 : length)
}

// An opened post is drawn whole up to this size: a drawing over 100,000 characters is refused, and every
// newline costs extra once it is drawn, so runs of blank lines are folded first. One post is open at a time.
const OPEN_LIMIT = 20_000
export function openedText(post: Post): string {
  const body = bodyOf(post).replace(/\n{3,}/g, '\n\n')
  if (body.length <= OPEN_LIMIT) return body
  const cut = head(body, OPEN_LIMIT).trimEnd()
  const fence = openFence(cut)
  const footer = `(${body.length - cut.length} more characters. The board's \`show --post=${post.seq}\` prints the whole post.)`
  return fence
    ? `${cut}${fence.onOpener ? '\n' : ' '}…\n${fence.close}\n\n${footer}`
    : `${cut} …\n\n${footer}`
}

export type Fence = { ch: '`' | '~'; len: number } | null
/** The fence state after `line`, as CommonMark reads it: a backtick opener's info string holds no backtick (that is a code span), and a closer is bare and at least as long as its opener. */
export function fenceAfter(fence: Fence, line: string): Fence {
  // A fence line's marks and the rest, the lookahead making the marks atomic: "```ts" → ("```", "ts"); "``x" is no fence.
  // https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3D%28%60%7B3%2C%7D%7C~%7B3%2C%7D%29%29%5C1%28.%2A%29%24&flags=gm&testString=%60%60%60ts%0A~~~~%0A%60%60x
  const m = /^(?=(`{3,}|~{3,}))\1(.*)$/.exec(line.trimStart())
  if (!m) return fence
  const ch = m[1]![0] as '`' | '~'
  if (fence === null) return ch === '`' && m[2]!.includes('`') ? null : { ch, len: m[1]!.length }
  return fence.ch === ch && m[1]!.length >= fence.len && m[2]!.trim() === '' ? null : fence
}
/** The closing fence `text` leaves open (and whether `text` ends on the opening fence line itself), or null when none is open. */
function openFence(text: string): { close: string; onOpener: boolean } | null {
  let fence: Fence = null
  let onOpener = false
  for (const line of text.split('\n')) {
    const prev = fence
    fence = fenceAfter(fence, line)
    onOpener = prev === null && fence !== null
  }
  return fence ? { close: fence.ch.repeat(fence.len), onOpener } : null
}

// Trailing lines that hold only empty Markdown/Unicode block/list/heading/quote markers (e.g. `-`, `*`, `+`, `•`, `1.`, `- [ ]`, `##`, `>`).
// Empty list, heading, task and quote markers ending a text: "text\n- \n> >" → "text"; text ending in words is unchanged.
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5Cn%2B%20%7B0%2C3%7D%28%3F%3A%28%3F%3A%3E%5B%20%5Ct%5D%2A%29%2A%28%3F%3A%5B-%2A%2B%E2%80%A2%5D%7C%5Cd%2B%5B.%29%5D%7C%23%7B1%2C6%7D%29%28%3F%3A%5B%20%5Ct%5D%2B%5C%5B%28%3F%3A%5B%20xX%5D%5C%5D%29%3F%29%3F%7C%3E%28%3F%3A%5B%20%5Ct%5D%2A%3E%29%2A%29%5B%20%5Ct%5D%2A%29%2B%24&flags=g&testString=text%0A-%20%0A%3E%20%3E
const TRAILING_EMPTY_MARKERS = /(?:\n+ {0,3}(?:(?:>[ \t]*)*(?:[-*+\u2022]|\d+[.)]|#{1,6})(?:[ \t]+\[(?:[ xX]\])?)?|>(?:[ \t]*>)*)[ \t]*)+$/

// Cuts a long text at a word, not inside one, and closes any unclosed code fence.
export function clip(text: string, length = CLIP): string {
  if (text.length <= length) return text
  const cut = head(text, length)
  const space = cut.search(/\s\S*$/)
  const trimmed = (space > length / 2 ? cut.slice(0, space) : cut).trimEnd()
  const fence = openFence(trimmed)
  if (fence) return `${trimmed}${fence.onOpener ? '\n' : ' '}…\n${fence.close}`
  const cleaned = trimmed.replace(TRAILING_EMPTY_MARKERS, '').trimEnd()
  return `${cleaned || trimmed} …`
}

/** TEXT on one line: each line trimmed, the empty ones left out, the rest joined by a space. */
export function oneLine(text: string): string {
  return text.split('\n').map(line => line.trim()).filter(Boolean).join(' ')
}

// Cuts a long plain-text block (such as a raw git diff) at a word and grapheme/surrogate boundary without Markdown fence tracking.
export function clipPlain(text: string, length = CLIP): string {
  if (text.length <= length) return text
  const cut = head(text, length)
  const space = cut.search(/\s\S*$/)
  const trimmed = (space > length / 2 ? cut.slice(0, space) : cut).trimEnd()
  return `${trimmed || cut} …`
}

/**
 * TEXT inside a fence its own tildes cannot close. The board reads no mention inside one, so a report that quotes
 * `@name` wakes nobody. Seen live: a mirrored hand-back named two finished members, and each paid a turn to say so.
 */
export function fenced(text: string): string {
  const fence = '~'.repeat(Math.max(3, ...Array.from(text.matchAll(/~+/g), run => run[0].length + 1)))
  return `${fence}\n${text}\n${fence}`
}

/**
 * The token figures a text names, for telling the user's budget from one the coordinator chose: "3M", "2.5 mln",
 * "500k", "3,000,000", "3 000 000". Anything under ten thousand is no budget, unless its own clause asks for one: it
 * names a budget, cap, limit or ceiling and the figure is a token count ("5,000-token", "800 tokens") or stands right
 * after that noun ("cap to 8,000", "limit of 2k"), and the clause does not refuse ("don't raise the cap to 8,000").
 * A bare figure under a thousand counts only as a token count: "limit of 5 retries" names no budget.
 * A figure right after "by" is an amount to add, no total ("bump the budget by 2k tokens"): see incrementsIn.
 */
export function figuresIn(text: string): number[] {
  return scanFigures(text).filter(({ value, index, length }) => !isIncrement(text, index) &&
    (value >= BUDGET_FLOOR ? !OTHER_UNIT_AFTER.test(text.slice(index + length)) : asksSmallBudget(text, index, length, value))).map(({ value }) => value)
}

/** The amounts a text asks to add ("raise it by 500k", "bump the budget by 2k tokens"): what `budget=+N` may carry. */
export function incrementsIn(text: string): number[] {
  return scanFigures(text).filter(({ value, index, length }) => {
    if (!isIncrement(text, index)) return false
    const before = text.slice(0, index).split(CLAUSE_END).pop() ?? ''
    const after = text.slice(index + length).split(CLAUSE_END)[0] ?? ''
    if (!value || !RAISING.test(before) || LIFT_BUDGET_NEGATION.test(before + after) || OTHER_UNIT_AFTER.test(after)) return false
    // Budget intent: a budget noun, a token count, or "it" as the thing raised; "raise the timeout by 5,000" has none.
    if (!BUDGET_NOUN.test(before + after) && !TOKEN_UNIT_AFTER.test(after) && !RAISE_IT.test(before)) return false
    return value >= BUDGET_NOUN_FLOOR || TOKEN_UNIT_AFTER.test(after)
  }).map(({ value }) => value)
}

// What stands right before a figure that is an amount to add. Matches "raise it by " and "bump the budget by "; rejects "cap to ".
// https://regex101.com/?flavor=javascript&regex=%5Cbby%5Cs%2A%24&flags=gim&testString=raise%20it%20by%20%0Abump%20the%20budget%20by%20%0Acap%20to%20
const BY_BEFORE = /\bby\s*$/i
// The words that make a clause one about the budget's size. Matches "raise it" and "the cap"; rejects "split the work".
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Araise%7Cbump%7Cincrease%7Cextend%7Cboost%7Cadd%7Cup%7Cbudget%7Ccap%7Climit%7Cceiling%7Callowance%29%5Cb&flags=gim&testString=raise%20it%0Athe%20cap%0Asplit%20the%20work
const RAISING = /\b(?:raise|bump|increase|extend|boost|add|up|budget|cap|limit|ceiling|allowance)\b/i

/** Whether the figure at `index` stands right after "by": an amount to add, no total. */
function isIncrement(text: string, index: number): boolean {
  return BY_BEFORE.test(text.slice(0, index).split(CLAUSE_END).pop() ?? '')
}

function scanFigures(text: string): { value: number; index: number; length: number }[] {
  // A figure and its unit: "1,200,000 tokens, 2,5 mln, 40k" → ("1,200,000"), ("2,5", "mln"), ("40", "k"); "no figures" has none.
  // https://regex101.com/?flavor=javascript&regex=%28%5Cd%2B%28%3F%3A%28%3F%3A%5B%20%2C._%5D%5Cd%7B3%7D%29%2B%7C%28%3F%3A%5B.%2C%5D%5Cd%2B%29%3F%29%29%28%3F%3A%5Cs%2A%28k%7Cm%7Cmln%7Cmio%7Cmillion%7Cthousand%29%5Cb%29%3F&flags=gim&testString=1%2C200%2C000%20tokens%2C%202%2C5%20mln%2C%2040k%0Ano%20figures
  return Array.from(text.matchAll(/(\d+(?:(?:[ ,._]\d{3})+|(?:[.,]\d+)?))(?:\s*(k|m|mln|mio|million|thousand)\b)?/gi), found => {
    const raw = found[1]!
    const unit = (found[2] ?? '').toLowerCase()
    // With a unit, comma-grouped thousands ("2,000k", "1,200,000k") stay integers while European decimals ("2,5 mln", "0,125M") convert `,` to `.`.
    // Without one, three digits behind any separator are thousands: "1.500.000" and "12 000" match; "100.50" and "2,5" are decimals.
    // https://regex101.com/?flavor=javascript&regex=%5B%20%2C._%5D%5Cd%7B3%7D%24&flags=gm&testString=1.500.000%0A12%20000%0A100.50%0A2%2C5
    const isGrouped = (unit ? /^[1-9]\d{0,2}(?:,\d{3})+$/ : /[ ,._]\d{3}$/).test(raw)
    const value = Number(isGrouped ? raw.replace(/[ ,._]/g, '') : raw.replace(/[ _]/g, '').replace(',', '.'))
    return { value: Math.round(value * (unit === '' ? 1 : unit === 'k' || unit === 'thousand' ? 1e3 : 1e6)), index: found.index, length: found[0].length }
  })
}

// The smallest figure that is a budget wherever it stands; below it only a clause that asks for a budget names one.
const RECORD_CLIP = 8000
const BUDGET_FLOOR = 10_000
// The smallest figure a budget noun alone identifies ("cap to 8,000"); a smaller one needs the word "tokens" after it.
const BUDGET_NOUN_FLOOR = 1_000
// The words a clause names its budget by.
// Matches "raise the 5,000-token cap" and "the limit"; rejects "workers" and "capital".
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Abudget%7Ccap%7Climit%7Cceiling%7Callowance%29%5Cb&flags=gim&testString=raise%20the%205%2C000-token%20cap%0Athe%20limit%0Aworkers%0Acapital
const BUDGET_NOUN = /\b(?:budget|cap|limit|ceiling|allowance)\b/i
// What stands right after a token count: "-token", " tokens". Matches "-token cap" and " tokens"; rejects " workers".
// https://regex101.com/?flavor=javascript&regex=%5E%5Cs%2A-%3F%5Cs%2Atokens%3F%5Cb&flags=gim&testString=-token%20cap%0A%20tokens%0A%20workers
const TOKEN_UNIT_AFTER = /^\s*-?\s*tokens?\b/i
// What stands right after a figure that counts something other than tokens. Matches " ms", "%" and " rows"; rejects " tokens" and " workers".
// https://regex101.com/?flavor=javascript&regex=%5E%5Cs%2A%28%3F%3Ams%7Cmsecs%3F%7Cmilliseconds%3F%7Cs%7Csecs%3F%7Cseconds%3F%7Cmins%3F%7Cminutes%3F%7Chours%3F%7Cdays%3F%7C%25%7Cpercent%7C%5Bkmgt%5Db%7Cbytes%3F%7Crows%3F%7Clines%3F%7Cfiles%3F%7Cretries%7Cattempts%3F%29%28%3F%21%5B%5Cw%5D%29&flags=gim&testString=%20ms%0A%25%0A%20rows%0A%20tokens%0A%20workers
const OTHER_UNIT_AFTER = /^\s*(?:ms|msecs?|milliseconds?|s|secs?|seconds?|mins?|minutes?|hours?|days?|%|percent|[kmgt]b|bytes?|rows?|lines?|files?|retries|attempts?)(?!\w)/i
// What names "it" as the thing raised. Matches "raise it by" and "bump it up by"; rejects "raise the timeout by".
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Araise%7Cbump%7Cincrease%7Cextend%7Cboost%29%5Cs%2Bit%5Cb&flags=gim&testString=raise%20it%20by%0Abump%20it%20up%20by%0Araise%20the%20timeout%20by
const RAISE_IT = /\b(?:raise|bump|increase|extend|boost)\s+it\b/i
// What stands right before a figure that a budget noun gives: "cap to ", "budget: ", "limit of ", "budget by ".
// Matches "raise the cap to " and "set the budget "; rejects "use 3 workers and the cap of the " (words follow the noun).
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Abudget%7Ccap%7Climit%7Cceiling%7Callowance%29%28%3F%3A%5Cs%2B%28%3F%3Ato%7Cof%7Cat%7Cis%7Cby%29%7C%5Cs%2A%5B%3D%3A%5D%29%2A%5Cs%2A%24&flags=gim&testString=raise%20the%20cap%20to%20%0Aset%20the%20budget%20%0Ause%203%20workers%20and%20the%20cap%20of%20the
const BUDGET_NOUN_BEFORE = /\b(?:budget|cap|limit|ceiling|allowance)(?:\s+(?:to|of|at|is|by)|\s*[=:])*\s*$/i
// Where one clause ends, as asksLiftBudget cuts a message. Matches ". " in "a. b" and ";" in "a;b"; rejects the "." in "2.5".
// https://regex101.com/?flavor=javascript&regex=%5B%5Cn%21%3F%3B%5D%2B%7C%5B.%2C%5D%28%3F%3D%5Cs%7C%24%29&flags=g&testString=a.%20b%0Aa%3Bb%0A2.5%20mln
const CLAUSE_END = /[\n!?;]+|[.,](?=\s|$)/

/** Whether the figure at `index` is a small budget its own clause asks for (see figuresIn). */
function asksSmallBudget(text: string, index: number, length: number, value: number): boolean {
  const before = text.slice(0, index).split(CLAUSE_END).pop() ?? ''
  const after = text.slice(index + length).split(CLAUSE_END)[0] ?? ''
  if (!value || !BUDGET_NOUN.test(before + after) || LIFT_BUDGET_NEGATION.test(before + after)) return false
  if (TOKEN_UNIT_AFTER.test(after)) return true
  return value >= BUDGET_NOUN_FLOOR && BUDGET_NOUN_BEFORE.test(before) && !OTHER_UNIT_AFTER.test(after)
}

const LIFT_BUDGET_CLAUSE = /\b(?:no\s+(?:token\s+)?budget(?!\s+(?:(?:currently|now|still|yet|anymore|any\s+more|at\s+all)\s+)*(?:changes?|increases?|raises?|bumps?|hikes?|extensions?|expansions?|adjustments?|overrides?|left|remaining|available|headroom|room)\b)|(?:unlimited|uncapped)\s+(?:token\s+)?budget|(?:lift|remove|clear|disable|drop|zero(?:\s+out)?)\s+(?:the\s+|any\s+|this\s+|run['’]?s\s+)?(?:token\s+)?budget|(?:set\s+)?(?:the\s+)?(?:token\s+)?budget\s*(?:to|=)\s*(?:0+(?![\d.,])|unlimited|none|off|zero))\b|\bbudget\s*=[ \t]*(?=$|[,.;!?)'"])/i
const LIFT_BUDGET_NEGATION = /\b(?:don['’]?t|do\s+not|never)\b/i

/** Whether a user message explicitly asks to lift, remove, clear, disable, or zero out the token budget. */
export function asksLiftBudget(text: string): boolean {
  return text.split(/[\n!?;]+|[.,](?=\s|$)/).some(clause =>
    !LIFT_BUDGET_NEGATION.test(clause) && LIFT_BUDGET_CLAUSE.test(clause),
  )
}

export const counted = (n: number, noun: string) => `${n} ${noun}${n === 1 ? '' : 's'}`

export const postTime = (post: Post) => post.time.length >= 16 ? post.time.slice(11, 16) : ''

// Adds Markdown hard-break trailing spaces only outside fenced code blocks, on non-blank lines, and not on GFM table rows.
export function formatMarkdown(text: string): string {
  const lines = text.split('\n')
  let fence: Fence = null
  return lines.map((line, idx) => {
    const before = fence
    fence = fenceAfter(fence, line)
    // A fence's own lines and what lies between them stay as they are.
    if (before !== null || fence !== null || idx === lines.length - 1) return line
    if (line.trim() === '' || line.trimStart().startsWith('|')) return line
    return line.endsWith('  ') ? line : `${line}  `
  }).join('\n')
}

export function visualWidth(text: string): number {
  let w = 0
  for (const ch of text) {
    const cp = ch.codePointAt(0)!
    w += (cp >= 0x1100 && (
      cp <= 0x115f || cp === 0x2329 || cp === 0x232a ||
      (cp >= 0x2e80 && cp <= 0xa4cf && cp !== 0x303f) ||
      (cp >= 0xac00 && cp <= 0xd7a3) ||
      (cp >= 0xf900 && cp <= 0xfaff) ||
      (cp >= 0xfe10 && cp <= 0xfe19) ||
      (cp >= 0xfe30 && cp <= 0xfe6f) ||
      (cp >= 0xff00 && cp <= 0xff60) ||
      (cp >= 0xffe0 && cp <= 0xffe6) ||
      cp >= 0x1f300
    )) ? 2 : 1
  }
  return w
}

export const estimateRows = (text: string, columns: number) =>
  text.split('\n').reduce((sum, line) => sum + Math.max(1, Math.ceil(visualWidth(line) / columns)), 0)

/** What the pane tells the person of an attention item: a label, and a sentence built from its kind, member and post alone. */
interface AttentionView { readonly label: string; readonly say: (who: string, seq: number) => string }
// Every kind the board's `attention` writes, and the two the pane adds (`silent`, `retired-running`). The item's own text
// is written for the coordinator and still goes to it; an unknown kind, from a newer board, shows that text as it is.
const ATTENTION_VIEWS = {
  paused: { label: 'PAUSED', say: () => 'The run is paused.' },
  unread: { label: 'UNREAD BY COORDINATOR', say: (_, seq) => `The coordinator has not read the posts addressed to it, from #${seq} on.` },
  review: { label: 'FINDING TO REVIEW', say: who => `${who} reported a finding. The coordinator reviews its evidence before anyone acts on it.` },
  uncovered: { label: 'LEFT UNCOVERED', say: who => `${who}'s report left parts uncovered. The coordinator gives each to a member or records why it stays uncovered.` },
  goal: { label: 'GOAL NOT RECORDED', say: () => 'No member owns one of the goals, so nothing says where it stands. The coordinator records it as done, or as left for later.' },
  rework: { label: 'REWORK', say: who => `${who} has failed verification several times in a row.` },
  dispute: { label: 'DISPUTE', say: who => `${who} disputes a finding the verifier keeps open. The coordinator settles it.` },
  spend: { label: 'HIGH SPEND', say: who => `${who} has used a large share of the run's tokens.` },
  heavy: { label: 'CONTEXT CEILING', say: who => `${who} reached its context ceiling and is woken no more. More work on its piece goes to a successor.` },
  tier: { label: 'WEAKER REVIEWER', say: who => `${who} reviews work written on a stronger model than its own.` },
  member_paused: { label: 'MEMBER PAUSED', say: who => `${who} spent its own token budget and is paused. Press +250k & resume, or type a new budget for it in the chat.` },
  loop: { label: 'NO PROGRESS', say: who => `${who} has worked a long time without posting or reading the board.` },
  question: { label: 'UNANSWERED', say: who => `${who} has not answered a question put to it.` },
  unstarted: { label: 'NOT STARTED', say: who => `${who} has a brief but no agent yet.` },
  unreachable: { label: 'UNREACHABLE', say: who => `${who} could not be woken.` },
  ignored: { label: 'NOT READING', say: who => `${who} was woken several times and has not read its mentions.` },
  blocked: { label: 'BLOCKED', say: who => `${who} waits for a member that cannot deliver now.` },
  // Cause-neutral: a retired verifier makes a pass stale with no file changed (board.py `stale_pass`).
  stale: { label: 'STALE PASS', say: () => 'A verified pass no longer holds: the candidate needs verifying again.' },
  conflict: { label: 'CONFLICT', say: who => `${who}'s changes conflict with another member's.` },
  // Cause-neutral: checks that changed their files ended (`dirty`) and are prepared anew, not rerun (board.py `checks_item`).
  checks: { label: 'CHECKS', say: () => 'The candidate\'s checks gave no result to judge. The coordinator runs them again or prepares the candidate anew.' },
  dispatch: { label: 'NOT PREPARED', say: () => 'The planned candidate was not prepared. The coordinator can prepare it again.' },
  silent: { label: 'STOPPED SILENT', say: who => `${who} stopped without reporting.` },
  'retired-running': { label: 'RETIRED BUT RUNNING', say: who => `${who} was retired, but its agent still runs.` },
  // A run with a leader and a coordinator (`coordinator=agent`): what waits for the person, or tells them who has the run.
  'lead-accept': { label: 'READY FOR YOU', say: () => 'The work is verified and waits for your approval. Type /swarm-approve accept.' },
  'lead-close': { label: 'READY TO CLOSE', say: () => 'The work is over. Type /swarm-approve close to end the run, or ask for more in the chat.' },
  'lead-question': { label: 'QUESTION FOR YOU', say: who => `${who} asked the leader a question. Open the post to read it, then answer in the chat.` },
  'lead-unreachable': { label: 'COORDINATOR LOST', say: () => 'The coordinator could not be reached. The leader has the run again.' },
  'lead-replaced': { label: 'COORDINATOR REPLACED', say: () => 'The coordinator was replaced and no new one has started. The leader has the run again.' },
  'lead-unknown': { label: 'COORDINATOR GONE', say: () => 'The coordinator no longer has the run, and no reason was recorded. The leader has the run again.' },
} as const satisfies Record<string, AttentionView>
/** Every label the Attention tab can show, each of which has a row under "Needs attention" in the README. */
export const ATTENTION_LABELS: readonly string[] = Object.values(ATTENTION_VIEWS).map(view => view.label)
const attentionView = (kind: string): AttentionView | undefined =>
  Object.hasOwn(ATTENTION_VIEWS, kind) ? ATTENTION_VIEWS[kind as keyof typeof ATTENTION_VIEWS] : undefined

// An unknown kind's label: each run of `_` and `-` becomes a space, "new_kind" → "NEW KIND", "a--b" → "A B"; "plain" has none.
// https://regex101.com/?flavor=javascript&regex=%5B_-%5D%2B&flags=g&testString=new_kind%0Aa--b%0Aplain
const KIND_SEPARATORS = /[_-]+/g
export const formatAttentionKind = (kind: string): string =>
  attentionView(kind)?.label ?? String(kind || 'note').replace(KIND_SEPARATORS, ' ').toUpperCase()

/** The person's sentence for an attention item; a paused run's says why it stays paused (PAUSE, from `pauseLine`). */
export function attentionSentence(item: Readonly<AttentionItem>, pause?: string): string {
  const view = attentionView(item.kind)
  if (!view) return item.text
  if (item.paused_by === 'advisor') return `@${item.member} passed the run's limit on advisor calls and is paused. Name a higher limit in the chat, or ask to lift it.`
  if (item.kind === 'member_paused' && item.paused_by === 'pause') return `@${item.member} is held until a decision is made. The rest of the run goes on.`
  const said = view.say(`@${item.member}`, item.seq)
  return item.kind === 'paused' && pause ? `${said} ${pause}` : said
}

/** What a paused run's line is keyed by: its `PauseCause`, a boundary split by whether Swarm compacts and goes on by itself. */
export type PauseLineKey = Exclude<NonNullable<Swarm['pauseCause']>, 'boundary'> | 'boundary' | 'boundary-compact'
export interface PauseContext { readonly accepted?: string; readonly next?: string; readonly milestone?: string }
// Written for the person in the pane: each names what moves the run on.
const PAUSE_LINES = {
  'boundary-compact': ({ accepted, next }) => `Milestone ${accepted} landed. Swarm compacts this conversation, then starts milestone ${next} by itself.`,
  boundary: ({ accepted, next }) => `Milestone ${accepted} landed. Ask the coordinator to start milestone ${next}, or type /swarm:swarm resume in a new session.`,
  'milestone-budget': ({ milestone }) => `Milestone ${milestone} spent its token budget. Type a new budget for it in the chat; the coordinator raises it and resumes.`,
  budget: () => 'The run spent its token budget. Press +500k & resume, or type a new total in the chat.',
  other: () => 'Resume run continues it.',
} as const satisfies Record<PauseLineKey, (context: PauseContext) => string>
// The same, for a run whose coordinator is an agent: the person speaks to the leader, which raises a budget itself and
// passes the rest on. The budget and plain lines hold in both.
const AGENT_PAUSE_LINES = {
  ...PAUSE_LINES,
  'boundary-compact': ({ accepted, next }) => `Milestone ${accepted} landed. Milestone ${next} has not started yet.`,
  boundary: ({ accepted, next }) => `Milestone ${accepted} landed. Say in the chat to start milestone ${next}; the leader passes it to the coordinator.`,
  'milestone-budget': ({ milestone }) => `Milestone ${milestone} spent its token budget. Type a new budget for it in the chat; the leader raises it and resumes.`,
} as const satisfies Record<PauseLineKey, (context: PauseContext) => string>
export const pauseLine = (key: PauseLineKey, context: PauseContext, isAgentCoordinated = false): string =>
  (isAgentCoordinated ? AGENT_PAUSE_LINES : PAUSE_LINES)[key](context)

/**
 * The checks of the team's work while they wait or run, for a person: what is being done, which step of how many, and
 * for how long. The command a step runs is never in a line, where it would be cut: the header's Details show it whole.
 */
export const CHECK_LINES = Object.freeze({
  queued: (age: string): string => `waiting to check the work, ${age}`,
  running: (age: string): string => `checking the work, ${age}`,
  step: (index: number, count: number, age: string): string => `checking the work: step ${index} of ${count}, ${age}`,
  /** The step in full, for a place with room for all of it. */
  detail: (index: number, count: number, command: string): string => `step ${index} of ${count}: ${command}`,
  gate: "checking a member's commit",
} as const)

const JOINT = ' · '
/**
 * PARTS as one line of at most LIMIT characters: a part that does not fit is left out whole, the last first, and none
 * is cut. The first part always stays.
 */
export function fitParts(parts: readonly string[], limit: number): string {
  const said = parts.filter(Boolean)
  const fits = said.findLastIndex((_, index) => said.slice(0, index + 1).join(JOINT).length <= limit)
  return said.slice(0, Math.max(1, fits + 1)).join(JOINT)
}

/** The one voice every toast speaks in: what is so, as a sentence. The host puts the plugin's name on a toast and heads a notification with it. */
const told = (said: string): string => said.charAt(0).toUpperCase() + said.slice(1)
// Every toast Swarm shows, but the notice of a wait, which `status.ts` builds from the wait. A figure, a path or a reason
// comes in as the words the site already has.
export const TOASTS = Object.freeze({
  said: told,
  // Who has the run again, and why (a `ReturnReason`): shown once, and a planned handover shows none.
  returned: Object.freeze({
    unreachable: told('the coordinator could not be reached, so this conversation has the run again.'),
    replaced: told('the coordinator was replaced and no new one has started, so this conversation has the run again.'),
    unknown: told('the coordinator no longer has the run, and no reason was recorded. This conversation has it again.'),
  }),
  leaderUntold: told('could not tell you what the run waits on. See the Attention tab.'),
  coordinatorUntold: told('could not notify the coordinator. Check the board for pending work.'),
  requestUnsent: told('could not send that request to the coordinator.'),
  noConversation: (name: string, why: string): string => told(`could not show @${name}'s conversation: ${why}. Showing its posts instead.`),
  checksRunning: (lastTook: string): string => told(`the candidate's checks are running. The run goes on by itself when they end.${lastTook && ` The last run took ${lastTook}.`}`),
  pausedUntold: (what: string): string => told(`paused ${what}. The coordinator could not be told.`),
  budgetUntold: (title: string, budget: string): string => told(`paused "${title}": its token budget of ${budget} is spent, and the coordinator could not be told. Raise it with +500k & resume in the Swarm pane's Attention tab.`),
  boundaryStuck: ({ accepted, next }: Readonly<{ accepted: string; next: string }>, record: string): string =>
    told(`milestone ${accepted} is accepted, but the coordinator's conversation could not be compacted, so milestone ${next} has not started. The handover record is at ${record}.`),
  nextMilestoneFailed: (why: string): string => told(`milestone --next failed (${why}).`),
  compacting: (held: string): string => told(`compacting the coordinator's conversation (about ${held} tokens). The board holds the briefs, so every later wake reads less.`),
  compactionSkipped: (why: string): string => told(`the compaction was skipped (${why}). Run /compact between turns to shrink this conversation.`),
  compactionFailed: (why: string, isStopped: boolean): string =>
    told(`the coordinator's conversation could not be compacted (${why}). ${isStopped ? 'Swarm does not ask again in this session' : 'Swarm asks once more after a pause'}: run /compact between turns, and every later wake reads less.`),
  endCompactionFailed: told('the conversation could not be compacted after the run ended. Run /compact between turns to shrink it.'),
  stepFailed: (failed: string, why: string): string => told(`${failed}. ${why || 'Ask the coordinator why.'}`),
  stillOver: (budget: string, used: string, over: string): string => told(`the budget is now ${budget}, but the run has used ${used}: still over by ${over}, so it stays paused.`),
  nothingResumed: (whose: string, why: string): string => told(`${whose} was raised, but nothing resumed: ${why}`),
  runUnread: told('could not read this run again.'),
  runsUnread: told('could not read this project\'s runs.'),
  runUnlisted: told('could not find this run among the project\'s runs.'),
  noEarlierRun: told('no earlier run in this project.'),
  noLaterRun: told('no later run in this project.'),
  diffFailed: (revision: string, why: string): string => told(`could not show ${revision}: ${why || 'git failed'}`),
  exported: (path: string): string => told(`wrote ${path}`),
  exportFailed: (why: string): string => told(why || 'the board\'s export command failed'),
  approveUsage: told('type /swarm-approve accept or /swarm-approve close.'),
  noActiveRun: told('no active run in this conversation.'),
  noCandidate: told('no candidate is shown ready to accept in this conversation\'s run: nothing was approved.'),
  approvalUnknown: (what: string): string => told(`/swarm-approve ${what} could not be run, so whether it went through is not known. The pane shows where the run stands.`),
  taskSaved: (size: string, path: string): string => told(`the task holds ${size} characters, so the coordinator got its start and its end and reads the rest from ${path}. Held in the conversation, every step of the run would re-read it.`),
  postUnread: (seq: number): string => told(`could not load post #${seq}.`),
  olderPostsUnread: told('could not load earlier board posts.'),
  postFailed: (why: string): string => told(why || 'the board\'s post command failed'),
})

// The pane's word for a status the roster keeps in its own: a retired member, and one there when the run closed.
const STATUS_LABELS = { killed: 'retired', closed: 'run closed' } as const satisfies Partial<Record<MemberStatus, string>>
export const statusLabel = (status: string): string =>
  Object.hasOwn(STATUS_LABELS, status) ? STATUS_LABELS[status as keyof typeof STATUS_LABELS] : status

// The words a card gives a member whose own detail is empty: the row under "owns …" is never blank. The pane chooses
// one of these; none is ever stored in `member.detail`, where a retired member with a detail reads as a zombie.
export const STATUS_LINES = {
  coordinating: 'coordinating the run',
  idle: 'nothing asked of it',
  working: 'working',
  waiting: 'nothing asked of it',
  'not in session': 'its agent is not in this session',
  'not started': 'registered, not started yet',
  failed: 'its agent failed',
  stopped: 'its agent was stopped',
  unreachable: 'cannot be woken',
  killed: 'retired',
  closed: 'the run closed',
  // A member paused with the run, or on its own budget, whose own detail says nothing.
  paused: 'paused',
} as const satisfies Record<MemberStatus | 'paused', string>

// What a working member is doing, by the mood its last tool call set (`toolMood`): no mood is only "working".
export const MOOD_LINES = { inspect: 'reading code', build: 'editing', verify: 'running checks', relay: 'on the board' } as const

/** What a card says for a state with nothing else to say, in the pane's words: never empty for a known status. */
export function statusLine(
  status: string,
  extra: { mood?: string; nudged?: number; retiredAt?: number; why?: string } = {},
): string {
  if (status === 'working') {
    const doing = Object.hasOwn(MOOD_LINES, extra.mood ?? '') ? MOOD_LINES[extra.mood as keyof typeof MOOD_LINES] : 'working'
    return extra.nudged ? `${doing} · since #${extra.nudged}` : doing
  }
  if (status === 'killed') {
    if (extra.why === undefined) return 'retired'
    return extra.retiredAt ? `retired after #${extra.retiredAt} (${extra.why})` : `retired (${extra.why})`
  }
  return Object.hasOwn(STATUS_LINES, status) ? STATUS_LINES[status as keyof typeof STATUS_LINES] : ''
}

const utf8Encoder = new TextEncoder()

export const byteLength = (text: string) => utf8Encoder.encode(text).length

const TOOL_SUMMARY_LIMIT = 12
const TOOL_NAME_MAX = 80
// Any character the board's tool-name pattern does not take; each becomes "_": "Web Fetch/2" -> "Web_Fetch_2", "Read" is unchanged.
// https://regex101.com/?flavor=javascript&regex=%5B%5EA-Za-z0-9_-%5D&flags=g&testString=Web%20Fetch%2F2%0ARead
const NOT_TOOL_NAME = /[^A-Za-z0-9_-]/g

// The last line of `read coordinator --peek`: the post its page reads through, the new posts on it and those left for
// the next page. Matches "\npeeked through=12 new=2 remaining=0\n"; rejects "\npeeked through=12\n" and one with more after it.
// https://regex101.com/?flavor=javascript&regex=%5Cnpeeked%20through%3D(%3F%3Cthrough%3E%5Cd%7B1%2C9%7D)%20new%3D(%3F%3Cshown%3E%5Cd%7B1%2C9%7D)%20remaining%3D(%3F%3Cremaining%3E%5Cd%7B1%2C9%7D)%5Cn%24&testString=page%0Apeeked%20through%3D12%20new%3D2%20remaining%3D0%0A
export const PEEKED = /\npeeked through=(?<through>\d{1,9}) new=(?<shown>\d{1,9}) remaining=(?<remaining>\d{1,9})\n$/
// The `next:` line a read's attention block ends with (board.py next_action_text): the one decision the coordinator
// has this turn, written from attention's own items, so a wake that still lands needs no page read. It is the page's
// LAST line, and must be: a member's post could otherwise name a decision in its own words and be taken for the board's.
export const NEXT_ACTION = /\nnext: (?<next>[^\n]{1,400})$/

/** The name a step's tool counts carry when one of its calls changed a file (board/budget.py EDIT_MARK, which takes it out). */
export const EDIT_MARK = 'edited'
/** Format per-actor tool call counts and result bytes (`tools=Read:3:41200,Bash:1:900`), at most 12 entries, largest first. */
export function formatToolCounts(counts: ReadonlyMap<string, readonly [number, number]>): string {
  const entries = [...counts.entries()]
    .map(([name, [calls, bytes]]): [string, number, number] => [
      name.replace(NOT_TOOL_NAME, '_').slice(0, TOOL_NAME_MAX),
      Math.max(0, Math.trunc(calls)),
      Math.max(0, Math.trunc(bytes)),
    ])
    .filter(([name, calls]) => name.length > 0 && calls > 0)
    .sort((a, b) => (b[2] - a[2]) || (b[1] - a[1]) || a[0].localeCompare(b[0]))
    .slice(0, TOOL_SUMMARY_LIMIT)
  return entries.length ? `tools=${entries.map(([name, calls, bytes]) => `${name}:${calls}:${bytes}`).join(',')}` : ''
}

/** Compaction instructions for a milestone boundary, keeping the record JSON verbatim (clipped at 8k). */
export function milestoneCompact(recordJson: string, recordPath: string, nextName: string, acceptedName: string): string {
  const clipped = recordJson.length > RECORD_CLIP ? `${head(recordJson, RECORD_CLIP - 1)}…` : recordJson
  return [
    `Compact for milestone ${nextName} after milestone ${acceptedName} landed.`,
    'Keep the user\'s task, instructions, limits and preferences in their own words.',
    `Keep the handover record at ${recordPath} verbatim:`,
    clipped,
    `Leave out milestone ${acceptedName}'s work beyond the record, file contents, tool output and whatever the board holds.`,
    `on the next wake read the board, then the record at ${recordPath}`,
  ].join('\n\n')
}
