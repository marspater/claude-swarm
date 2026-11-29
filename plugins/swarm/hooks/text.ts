// How board text is shown: cleaned of what a drawing refuses, labelled by its first line, cut to a size.
import type { Post } from '../types'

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
// The board's QUESTION: a question mark that asks, in a run of them too ("sure??"), and none of `a ?? b`, `a?.b`,
// `name?: type` or `c ? a : b`.
const QUESTION_MARK = /(?<![ \t]\?)(?:(?<![ \t])\?|\?(?![ \t][^\n?]*[ \t]:))(?!\?|\.?\w|:)/
// The board's OPTIONAL: an optional type named in prose ("inferred String? because") asks nothing. Only before a
// word that carries a statement on: "may I edit ListView? it is outside my paths" still asks.
const OPTIONAL = /(?<![@A-Za-z0-9_])[A-Z][A-Z0-9_]*[a-z][A-Za-z0-9_]*\?(?=[ \t]+(?:because|since|so|and|but|as|is|was|are|were|in|at|on|by|for|from|to|with|not|nil|null|none)(?![A-Za-z0-9_])|[ \t]+or[ \t]+(?:nil|null|none)(?![A-Za-z0-9_])|[ \t]*(?:[,;\]>=]|->))/g
// The board's INTERROGATIVE: a clause, past its leading blanks and mentions, opened by a word that asks. In one,
// "May I edit ListView? and its tests too." is a question, so its optional type is not masked. Each name and
// separator run ends where its class does, so a failed word backtracks into nothing: `@xmay` is one mention.
const INTERROGATIVE = /[ \t]*(?![ \t])(?:@[A-Za-z0-9_-]+(?![A-Za-z0-9_-])[ \t,:]*(?![ \t,:]))*(?:may|can|could|should|shall|will|would|do|does|did|is|are|was|were|has|have|had|which|what|who|whom|whose|where|when|why|how)(?![A-Za-z0-9_])/iy
export const hasQuestion = (text: string) => {
  // A question quoted whole on one line is somebody else's, told as part of a report: it asks nothing (board.py SPOKEN).
  // Whole spans are taken in order, so a closing quote never opens the next one.
  const plain = unquoted(text).replace(/"[^"\n]*"/g, span => span.includes('?') ? ' ' : span)
  // The clause starts after the last stop before the type. Each stretch is searched once, and a
  // type's own mark is a stop, so no clause is read twice: many types in a long text stay linear.
  let scanned = 0
  let start = 0
  const masked = plain.replace(OPTIONAL, (found: string, at: number) => {
    for (let i = at - 1; i >= scanned; i--) {
      // The board's clause stop: a `?` or a newline always; `.`, `!`, `;` and `:` only before a space, a tab or a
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

// What a post is, as the feed labels it: kindOf, save that a pass of a partial candidate says so and names the
// workers it covered, in a tone of its own, since it is not the run's pass.
export function verdictOf(post: Post):
  (NonNullable<ReturnType<typeof kindOf>> & { covered?: string[] }) | undefined {
  const kind = kindOf(post.text)
  if (kind?.label !== 'VERIFIED' || post.partial !== true) return kind
  const covered = post.members ?? []
  return { label: 'PARTIAL PASS', color: 'warning', covered }
}

// Removes a leading kind token when the caller already renders it as a header chip.
export function stripKind(text: string): string {
  return text.replace(/^(?:@[\w-]+[ \t,:]*)*(BRIEF|NOT PASSED|NOT VERIFIED|VERIFIED|READY|REVISE|FINDING|SHUTDOWN)\b[ \t:,-]*(?:\n+|$)?/, '')
}

// A post's body under a header that shows its kind as a chip. The word goes only when the chip really shows it:
// a kind word on line two is prose to the board and to kindOf, so it stays in the body.
export const chipped = (post: Post, text = bodyOf(post)) => (kindOf(post.text) ? stripKind(text) : text).replace(/^\n+/, '')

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

// The share of a sentence's words the posts must hold for that sentence to count as said already, and the fewest
// words the posts lack that make a sentence news: a heading or a sign-off ("Summary", "Done.") is none.
const REPEATS = 0.8
const NEWS_WORDS = 2
const wordsOf = (text: string) => text.toLowerCase().match(/[a-z0-9_]{4,}/g) ?? []
const statusOf = (text: string) => text.toLowerCase().match(/\b(?:not|no|never|\w+n['’]t|fail(?:s|ed|ing|ure)?|broke|broken|errors?|pass(?:es|ed|ing)?)\b/g) ?? []
/**
 * Whether REPORT says nothing the POSTS do not: each of its lines and sentences has its words, nearly all, in them.
 * Judged a sentence at a time, so a long recap that ends on one new failure is news. Seen live: a hand-back that
 * carried a new build failure after a READY was dropped as a repeat because the READY existed.
 * ponytail: words of four letters or more, so a one-word sentence ("Blocked.") is no news; only the negations and
 * status words in statusOf count however short; compare phrases if a short report that differs otherwise is dropped.
 */
/**
 * Whether REPORT is only a pointer at one of the member's OWN posts since its wake: one line that opens `posted #N`,
 * asks nothing, and uses no negation or status word that post lacks. A member's last line is such a pointer by its
 * own instructions, and its words (the post's number, who it waits on) are in no post, so repeatsPosts calls it
 * news. Seen live: 5 of a run's 17 posts were these lines, put on the board as hand-backs.
 */
export function pointsAt(own: readonly { seq: number; text: string }[], report: string): boolean {
  const line = report.trim()
  const at = /^posted #(\d+)\b/i.exec(line)
  const post = at && own.find(one => one.seq === Number(at[1]))
  // shortcut: one sentence, so "Posted #17. The migration needs a restart." is news; an instruction folded into the
  // pointer's own sentence still passes. Match a fixed pointer grammar if members start writing those.
  if (!post || line.includes('\n') || line.length > 400 || line.includes('?') || /[.!]\s+\S/.test(line.replace(/\([^()]*\)/g, ''))) return false
  const said = new Set(statusOf(post.text))
  return statusOf(line).every(word => said.has(word))
}

export function repeatsPosts(posts: string[], report: string): boolean {
  const said = new Set(posts.flatMap(wordsOf))
  const statusSaid = new Set(posts.flatMap(statusOf))
  return report.split(/\n|(?<=[.!?;])\s+/).every(sentence => {
    // A negation or a status word the posts never used flips what they said: "Build failed" after "Build passed".
    if (statusOf(sentence).some(word => !statusSaid.has(word))) return false
    const words = [...new Set(wordsOf(sentence))]
    const unsaid = words.filter(word => !said.has(word)).length
    return unsaid < NEWS_WORDS || words.length - unsaid >= words.length * REPEATS
  })
}

/**
 * The token figures a text names, for telling the user's budget from one the coordinator chose: "3M", "2.5 mln",
 * "500k", "3,000,000", "3 000 000". Anything under ten thousand is no budget.
 */
export function figuresIn(text: string): number[] {
  // A figure and its unit: "1,200,000 tokens, 2,5 mln, 40k" → ("1,200,000"), ("2,5", "mln"), ("40", "k"); "no figures" has none.
  // https://regex101.com/?flavor=javascript&regex=%28%5Cd%2B%28%3F%3A%28%3F%3A%5B%20%2C._%5D%5Cd%7B3%7D%29%2B%7C%28%3F%3A%5B.%2C%5D%5Cd%2B%29%3F%29%29%28%3F%3A%5Cs%2A%28k%7Cm%7Cmln%7Cmio%7Cmillion%7Cthousand%29%5Cb%29%3F&flags=gim&testString=1%2C200%2C000%20tokens%2C%202%2C5%20mln%2C%2040k%0Ano%20figures
  return Array.from(text.matchAll(/(\d+(?:(?:[ ,._]\d{3})+|(?:[.,]\d+)?))(?:\s*(k|m|mln|mio|million|thousand)\b)?/gi), found => {
    const raw = found[1]!
    const unit = (found[2] ?? '').toLowerCase()
    // With a unit, comma-grouped thousands ("2,000k", "1,200,000k") stay integers while European decimals ("2,5 mln", "0,125M") convert `,` to `.`.
    const value = unit === ''
      ? Number(raw.replace(/[ ,._]/g, ''))
      : /^[1-9]\d{0,2}(?:,\d{3})+$/.test(raw)
        ? Number(raw.replace(/,/g, ''))
        : Number(raw.replace(/[ _]/g, '').replace(',', '.'))
    return Math.round(value * (unit === '' ? 1 : unit === 'k' || unit === 'thousand' ? 1e3 : 1e6))
  }).filter(value => value >= 10_000)
}

const LIFT_BUDGET_CLAUSE = /\b(?:no\s+(?:token\s+)?budget(?!\s+(?:(?:currently|now|still|yet|anymore|any\s+more|at\s+all)\s+)*(?:changes?|increases?|raises?|bumps?|hikes?|extensions?|expansions?|adjustments?|overrides?|left|remaining|available|headroom|room)\b)|(?:unlimited|uncapped)\s+(?:token\s+)?budget|(?:lift|remove|clear|disable|drop|zero(?:\s+out)?)\s+(?:the\s+|any\s+|this\s+|run['’]?s\s+)?(?:token\s+)?budget|(?:set\s+)?(?:the\s+)?(?:token\s+)?budget\s*(?:to|=)\s*(?:0+(?![\d.,])|unlimited|none|off|zero))\b|\bbudget\s*=[ \t]*(?=$|[,.;!?)'"])/i
const LIFT_BUDGET_NEGATION = /\b(?:don['’]?t|do\s+not|never)\b/i

/** Whether a user message explicitly asks to lift, remove, clear, disable, or zero out the token budget. */
export function asksLiftBudget(text: string): boolean {
  return text.split(/[\n!?;]+|[.,](?=\s|$)/).some(clause =>
    !LIFT_BUDGET_NEGATION.test(clause) && LIFT_BUDGET_CLAUSE.test(clause),
  )
}
