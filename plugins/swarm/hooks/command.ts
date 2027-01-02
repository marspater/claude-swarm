// The text forms this module recognises: a board command in a Bash call, a run folder, a wake message.

// python with options, checked separately by pythonRuns to make sure it runs the script,
// or the script run by its shebang, the script, the run folder (a trailing slash allowed), the subcommand. A backslash
// is only ever half of an escape, so no input can be matched two ways. An assignment's value holds no `(`:
// `R=$(board.py … init …)` is a call inside a substitution, whose output the shell keeps, not one this pattern reads.
// The action is one literal word: bare, "double-quoted" or 'single-quoted', which hand python the same argument.
// Matches `python3 /p/board.py /run/.swarm/demo-20261116-101010 "read" coordinator` (run folder in group 1, 2 or 3, action in group 4, 5 or 6: "read")
// and the bare `... /run read coordinator`; rejects `... /run "read"x coordinator`, whose quote closes inside the word.
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5BA-Za-z_%5D%5Cw%2A%3D%28%3F%3A%22%5B%5E%22%5Cn%5D%2A%22%7C%27%5B%5E%27%5Cn%5D%2A%27%7C%5B%5E%5Cs%22%27%3C%3E%3B%28%29%60%5D%2A%29%5Cs%2B%29%2A%28%3F%3A%28%3F%3A%5CS%2A%5C%2F%29%3Fpython%28%3F%3A%5Cd%2B%28%3F%3A%5C.%5Cd%2B%29%2A%29%3F%5Cs%2B%28%3F%3A-%28%3F%3A%28%3F%3A%5BXWQ%5D%7C-check-hash-based-pycs%29%5Cs%2B%5CS%2B%7C%28%3F%21%5Bcm%5D%28%3F%3A%5Cs%7C%24%29%29%5B%5E%5Cs%22%27%3C%3E%3B%7C%26%5D%2B%29%5Cs%2B%29%2A%29%3F%28%3F%3A%22%28%3F%3A%5B%5E%22%5Cn%5D%2A%5C%2F%29%3Fboard%5C.py%22%7C%27%28%3F%3A%5B%5E%27%5Cn%5D%2A%5C%2F%29%3Fboard%5C.py%27%7C%28%3F%3A%28%3F%3A%5C%5C.%7C%5B%5E%5Cs%22%27%3C%3E%3B%5C%5C%5D%29%2A%5C%2F%29%3Fboard%5C.py%29%5Cs%2B%28%3F%3A%22%28%5B%5E%22%5Cn%5D%2B%29%22%7C%27%28%5B%5E%27%5Cn%5D%2B%29%27%7C%28%28%3F%3A%5C%5C.%7C%5B%5E%5Cs%22%27%3C%3E%3B%5C%5C%5D%29%2B%29%29%5Cs%2B%28%3F%3A%22%28%5Ba-z%5D%2B%28%3F%3A-%5Ba-z%5D%2B%29%2A%29%22%7C%27%28%5Ba-z%5D%2B%28%3F%3A-%5Ba-z%5D%2B%29%2A%29%27%7C%28%5Ba-z%5D%2B%28%3F%3A-%5Ba-z%5D%2B%29%2A%29%29%28%3F%3D%24%7C%5B%5Cs%3C%3E%3B%7C%26%29%5D%29&flags=gm&testString=python3%20%2Fp%2Fboard.py%20%2Frun%2F.swarm%2Fdemo-20261116-101010%20%22read%22%20coordinator%0Apython3%20%2Fp%2Fboard.py%20%2Frun%20read%20coordinator%0Apython3%20%2Fp%2Fboard.py%20%2Frun%20%22read%22x%20coordinator
export const BOARD_CALL = /^(?:[A-Za-z_]\w*=(?:"[^"\n]*"|'[^'\n]*'|[^\s"'<>;()`]*)\s+)*(?:(?:\S*\/)?python(?:\d+(?:\.\d+)*)?\s+(?:-(?:(?:[XWQ]|-check-hash-based-pycs)\s+\S+|(?![cm](?:\s|$))[^\s"'<>;|&]+)\s+)*)?(?:"(?:[^"\n]*\/)?board\.py"|'(?:[^'\n]*\/)?board\.py'|(?:(?:\\.|[^\s"'<>;\\])*\/)?board\.py)\s+(?:"([^"\n]+)"|'([^'\n]+)'|((?:\\.|[^\s"'<>;\\])+))\s+(?:"([a-z]+(?:-[a-z]+)*)"|'([a-z]+(?:-[a-z]+)*)'|([a-z]+(?:-[a-z]+)*))(?=$|[\s<>;|&)])/
// Trailing slashes, all but a lone root one kept apart by the lookbehind: "a/b//" → "a/b", "/" → "", "a/b" is unchanged.
// The lookbehind starts a match only at the first slash of the run, so the scan stays linear (S5852).
// https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5C%2F%29%5C%2F%2B%24&flags=gm&testString=a%2Fb%2F%2F%0A%2F%0Aa%2Fb
export const TRAILING_SLASHES = /(?<!\/)\/+$/
export const RUN = /(?:^|\/)\.swarm\/[\w.-]+-\d{8}-\d{6}x*$/
// `read coordinator`, with the read's flags on either side of the name, which the board also takes as `@coordinator`.
// Only read off a BOARD_CALL whose subcommand is `read`: alone it also matches a commit message.
export const COORDINATOR_READ = /\bread\s+(?:["']?--[a-z-]+(?:=[^\s"']+)?["']?\s+)*["']?@?coordinator["']?(?=\s|$|[;|&<>)])/i
export const wakeMessage = (seq: number) => `Swarm board: call the board tool with action read for mentions through #${seq}.`
export const wakeSequence = (text: string) => {
  const n = Number(/^Swarm board: call the board tool with action read for mentions through #(\d+)\.$/.exec(text.trim())?.[1])
  return Number.isSafeInteger(n) && n >= 1 ? n : Number.NaN
}
/** The run folders a member's prompt names: its board command carries the one it belongs to. */
export const runsNamed = (prompt: string) => {
  const matches: string[] = []
  const re = /(?:^|[\s"'=`(])(?:[^\s"'=`(]*\/)?\.swarm\/([A-Za-z0-9_.-]+-\d{8}-\d{6}x*)(?![\w-]|\.\w)/g
  for (const m of prompt.matchAll(re)) {
    if (m[1]) matches.push(m[1])
  }
  return [...new Set(matches)].slice(0, 20)
}

/**
 * A statement and the operator after it: `;` also stands for a newline, `|` for `|&`, `''` for the end; `;;` ends a
 * case arm, and `;&` (or `;;&`) ends one that goes on into the next.
 * `inner` lists the commands of its `$(…)`, backtick and `<(…)` substitutions, which run too; `plain` is the text
 * without them and without arithmetic, when it has any. `unread`: a substitution in it never closes, so what it runs
 * is not in `inner`.
 */
export type Statement = {
  text: string; piped: boolean; next: '&&' | '||' | ';' | ';;' | ';&' | '|' | '&' | ''; inner?: string[]; plain?: string; unread?: true
  /** A newline ends it and the line it is on: a bash that gives up on a failed assignment goes on from there. */
  endsLine?: true
  /** The bodies of the heredocs it reads, which a shell reading its input runs as its script. */
  docs?: string[]
  /** Whether a heredoc body it reads is unquoted and holds a `$` or backquote the shell expands. */
  docExpands?: true
  /**
   * It starts where a `case` expects a pattern, so its first word is one (`a)`, `*) rm x`) or `esac`. Only the scan
   * can say so: `a)` on a line of its own is spelled as a subshell's last command is, `(true; $X)`.
   */
  arm?: true
  /**
   * Its command is an arithmetic one, `(( … ))`, which the shell evaluates as text once its expansions are in it. It
   * runs no word of its own. Not the head of a counted loop, `for (( … ))`, whose statement runs none either.
   */
  arith?: true
}

/**
 * The longest command any reader here takes, in UTF-16 code units (`String.length`, the unit the host's string is
 * indexed in). Every reader steps through its text by code unit, so the cap bounds their work exactly; a UTF-8 byte
 * count is never below the code-unit count, so a cap in bytes would refuse more and bound the work no better. Over it a
 * reader parses nothing and answers UNREAD, which every guard refuses.
 */
export const COMMAND_CAP = 128 * 1024
/** Whether COMMAND is past COMMAND_CAP, so that no reader parses it. */
export const isOverlong = (command: string): boolean => command.length > COMMAND_CAP

// How deep the closing scans below nest (`"${…"${…`): a shell line nests a handful, and each level is a stack frame:
// sixty thousand of them overflowed the stack. Past it the read is cut.
const MAX_NESTING = 64
// The characters the closing scans of one outermost read may cover between them. A command under the cap is covered a
// few times over; an opener whose closer lies past a run of unclosed ones is rescanned once per opener, which took
// seconds, and is cut here instead.
const WORK_LIMIT = 32 * COMMAND_CAP
/** The outermost read in progress: how many reads are open in it, how deep its scans nest, what they covered, whether it was cut. */
const reading = { open: 0, depth: 0, work: 0, isCut: false }

/** SCAN, the closing scan of COMMAND from FROM, one level deeper; -1, and the read cut, past MAX_NESTING or once cut. */
function nested(command: string, from: number, scan: () => number): number {
  if (reading.depth >= MAX_NESTING) reading.isCut = true
  if (reading.isCut) return -1
  reading.depth++
  try {
    const end = scan()
    reading.work += (end < 0 ? command.length : end) - from
    if (reading.work > WORK_LIMIT) reading.isCut = true
    return end
  } finally {
    reading.depth--
  }
}

/**
 * READ of TEXT as a reader's entry point. The outermost one starts the count of `nested`. An over-long TEXT, or a read
 * cut on the way, answers CUT; what a cut read remembered is dropped, so no later read takes its unclosed answers.
 */
function guardedRead<T>(text: string, read: () => T, cut: () => T): T {
  const isOuter = !reading.open
  if (isOuter) Object.assign(reading, { depth: 0, work: 0, isCut: false })
  reading.open++
  try {
    if (isOverlong(text)) reading.isCut = true
    if (reading.isCut) return cut()
    const result = read()
    return reading.isCut ? cut() : result
  } finally {
    reading.open--
    if (isOuter && reading.isCut) scanned = { command: '', ends: new Map() }
  }
}

// The scans below call each other: a `$((` that never closes is read again as `$(`, so each nested one would double
// the work. Their answers for the command at hand are kept, which holds an unclosed run to polynomial time.
let scanned = { command: '', ends: new Map<string, number>() }
const remembered = (command: string, key: string, scan: () => number): number => {
  if (scanned.command !== command) scanned = { command, ends: new Map() }
  // The same text in another string (a statement that is the whole line): kept as this one, so the next lookup compares
  // a string with itself, not 64 KiB character by character, which a run of unclosed openers did once each.
  else scanned.command = command
  let end = scanned.ends.get(key)
  if (end === undefined) scanned.ends.set(key, end = scan())
  return end
}
/**
 * Whether no CLOSER stands after AT in COMMAND, so that no scan from AT can close: a run of unclosed openers was each
 * scanned to the end, the time growing with the square of the run. The last index is remembered per command.
 */
const noCloserAfter = (command: string, at: number, closer: string): boolean =>
  remembered(command, `last${closer}`, () => command.lastIndexOf(closer)) <= at

/** Index of the `))` closing the `((` that opens at `i`, or -1: escapes, quotes and expansions inside it are stepped over. */
const arithEnd = (command: string, i: number): number =>
  noCloserAfter(command, i + 1, ')') ? -1 : remembered(command, `a${i}`, () => nested(command, i, () => arithScan(command, i)))
const arithScan = (command: string, i: number): number => {
  let depth = 0
  for (let j = i + 2; j < command.length; j++) {
    const ch = command[j]
    if (ch === '\\') j++
    else if (ch === '"') j = quoteEnd(command, j)
    else if (ch === "'") j = command[j - 1] === '$' && !escaped(command, j - 1) ? ansiQuoteEnd(command, j) : command.indexOf("'", j + 1)
    else if (ch === '$' || ch === '`') j = expansionEnd(command, j) ?? j
    else if (ch === '(') depth++
    else if (ch === ')' && --depth < 0) return command[j + 1] === ')' ? j + 1 : -1
    if (j < 0) return -1
  }
  return -1
}

/** Index of the backtick closing the one at `i`, or -1. */
const tickEnd = (command: string, i: number): number => {
  if (noCloserAfter(command, i, '`')) return -1
  for (let j = i + 1; j < command.length; j++) {
    if (command[j] === '\\') j++
    else if (command[j] === '`') return j
  }
  return -1
}

/** Index of the `'` closing `$'…'` at `i`, or -1. */
export const ansiQuoteEnd = (command: string, i: number): number => {
  for (let j = i + 1; j < command.length; j++) {
    if (command[j] === '\\') j++
    else if (command[j] === "'") return j
  }
  return -1
}

/** Index of the end of a shell expansion at `i`, -1 if unclosed, or undefined if none. */
const expansionEnd = (command: string, i: number, inDouble = false): number | undefined => {
  const ch = command[i]
  if (ch === '`') return tickEnd(command, i)
  if (!inDouble && (ch === '<' || ch === '>') && command[i + 1] === '(') return parenEnd(command, i + 2)
  if (ch !== '$') return undefined
  if (command[i + 1] === '{') return braceEnd(command, i + 2, inDouble)
  if (command[i + 1] === '(') {
    const arith = command[i + 2] === '(' ? arithEnd(command, i + 1) : -1
    return arith > 0 ? arith : parenEnd(command, i + 2)
  }
  return undefined
}

/** Index of the quote closing the double quote at `i`, or -1: escapes, `${…}`, substitutions and arithmetic inside it are stepped over. */
export const guardedQuoteEnd = (command: string, i: number): number => guardedRead(command, () => quoteEnd(command, i), () => -1)
const quoteEnd = (command: string, i: number): number =>
  noCloserAfter(command, i, '"') ? -1 : nested(command, i, () => quoteScan(command, i))
const quoteScan = (command: string, i: number): number => {
  for (let j = i + 1; j < command.length; j++) {
    const ch = command[j]
    if (ch === '\\') j++
    else if (ch === '"') return j
    else {
      const end = expansionEnd(command, j, true)
      if (end !== undefined) {
        if (end < 0) return -1
        j = end
      }
    }
  }
  return -1
}

/** Index of the `}` closing a `${` whose body starts at `from`, or -1: nested `${…}`, quotes and substitutions are stepped over. */
const braceEnd = (command: string, from: number, inDouble = false): number =>
  noCloserAfter(command, from - 1, '}') ? -1 : nested(command, from, () => braceScan(command, from, inDouble))
const braceScan = (command: string, from: number, inDouble: boolean): number => {
  let depth = 0
  for (let j = from; j < command.length; j++) {
    const ch = command[j]!
    if (ch === '\\') j++
    else if (ch === '$' && command[j + 1] === '{') {
      depth++
      j++
    } else if (ch === '"') {
      j = quoteEnd(command, j)
      if (j < 0) return -1
    } else if (ch === "'" && !inDouble) {
      j = command[j - 1] === '$' && !escaped(command, j - 1, from) ? ansiQuoteEnd(command, j) : command.indexOf("'", j + 1)
      if (j < 0) return -1
    } else if (ch === '}' && depth-- === 0) return j
    else {
      const end = expansionEnd(command, j, inDouble)
      if (end !== undefined) {
        if (end < 0) return -1
        j = end
      }
    }
  }
  return -1
}

/** Stands in a word for a character this cannot read for sure: the guards refuse a command that holds one. */
export const UNREAD = '\u0002'
const ANSI_SIMPLE: Record<string, string> = { a: '\x07', b: '\b', e: '\x1b', E: '\x1b', f: '\f', n: '\n', r: '\r', t: '\t', v: '\v', '\\': '\\', "'": "'", '"': '"', '?': '?' }
/**
 * The body of `$'…'` as bash and zsh both read it. A form they read apart is UNREAD: `\u`, `\U`, `\c`, an unknown
 * escape, and a NUL (bash ends the word there, zsh keeps it). An octal value keeps its low byte, as both do.
 */
const ansiC = (body: string) => body.replace(/\\(?:([abeEfnrtv\\'"?])|([0-7]{1,3})|x([0-9A-Fa-f]{1,2})|[\s\S]?)/g, (_, simple?: string, octal?: string, hex?: string) => {
  if (simple) return ANSI_SIMPLE[simple]!
  const code = octal ? parseInt(octal, 8) & 0xff : hex ? parseInt(hex, 16) : 0
  return code > 0 ? String.fromCharCode(code) : UNREAD
})

// `quoted`: any quoting in the delimiter word makes the body literal; a bare one leaves its substitutions live.
// `owner`: the index of the statement whose `<<` opened it, which runs what its body substitutes.
type Heredoc = { delim: string; stripTabs: boolean; quoted: boolean; owner?: number }

/** The heredoc the `<<` at `i` opens, if its delimiter is a word, and the index after that word. */
const heredocAt = (command: string, i: number): { heredoc?: Heredoc; end: number } => {
  let j = i + 2
  let stripTabs = false
  if (command[j] === '-') {
    stripTabs = true
    j++
  }
  while (j < command.length && (command[j] === ' ' || command[j] === '\t')) j++
  // The delimiter is one shell word: its quoted and bare pieces join, as in <<E'O'F and <<""EOF.
  const wordStart = j
  let delim = ''
  while (j < command.length && !/[\s;|&<>()]/.test(command[j]!)) {
    const q = command[j]!
    if (q === '$' && command[j + 1] === "'") {
      // $'…' takes escapes in both shells.
      const end = ansiQuoteEnd(command, j + 1)
      delim += ansiC(command.slice(j + 2, end < 0 ? command.length : end))
      j = end < 0 ? command.length : end + 1
    } else if (q === '$' && command[j + 1] === '"') {
      // bash reads $"EOF" as EOF, zsh as $EOF: a delimiter no line matches keeps the rest a body, read as unread.
      delim += UNREAD
      j++
    } else if (q === "'" || q === '"') {
      for (j++; j < command.length && command[j] !== q && command[j] !== '\n'; j++) {
        if (q === '"' && command[j] === '\\' && j + 1 < command.length) j++
        delim += command[j]!
      }
      if (command[j] === q) j++
    } else {
      if (q === '\\' && j + 1 < command.length) j++
      delim += command[j]!
      j++
    }
  }
  return { heredoc: j > wordStart ? { delim, stripTabs, quoted: /["'\\]/.test(command.slice(wordStart, j)) } : undefined, end: j }
}

/**
 * Index after the bodies of the heredocs in `pending`, the first starting at `pos`; `pending` is emptied. Inside a
 * substitution a delimiter line may go on with its `)`, as in `EOF)`: shells differ on it, and reading it as the
 * delimiter then the close keeps the commands after it in view. The index of that `)` is returned.
 */
const heredocsEnd = (command: string, pos: number, pending: Heredoc[], inParen = false,
  bodies: Array<{ heredoc: Heredoc; text: string; closed: boolean }> = []) => {
  while (pending.length > 0 && pos < command.length) {
    const heredoc = pending.shift()!
    const { delim, stripTabs } = heredoc
    const from = pos
    let closed = false
    while (pos < command.length) {
      const nl = command.indexOf('\n', pos)
      const lineEnd = nl === -1 ? command.length : nl
      const rawLine = command.slice(pos, lineEnd).replace(/\r$/, '')
      const candidate = stripTabs ? rawLine.replace(/^\t+/, '') : rawLine
      if (inParen && candidate.startsWith(`${delim})`)) {
        pending.length = 0
        bodies.push({ heredoc, text: command.slice(from, pos), closed: true })
        return pos + rawLine.length - candidate.length + delim.length
      }
      const lineStart = pos
      pos = nl === -1 ? command.length : nl + 1
      if (candidate === delim) {
        bodies.push({ heredoc, text: command.slice(from, lineStart), closed: closed = true })
        break
      }
    }
    if (!closed) bodies.push({ heredoc, text: command.slice(from, pos), closed })
  }
  // A heredoc left with no body line at all never closes either.
  for (const heredoc of pending) bodies.push({ heredoc, text: '', closed: false })
  pending.length = 0
  return pos
}

// A `$` or backquote an unquoted heredoc expands: one no backslash escapes. Matches "rm $F", "a `b`"; rejects "rm \\$F" and "rm a".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5C%5C%29%5B%24%60%5D&flags=gm&testString=rm%20%24F%0Aa%20%60b%60%0Arm%20%5C%24F%0Arm%20a
const HEREDOC_EXPANDS = /(?<!\\)[$`]/
/** END, or the end of BODY for a span that never closes (END below 0). */
const endOr = (body: string, end: number): number => (end < 0 ? body.length : end)
// How many `$(( … ))` deep a here-document's text is read into: each level reads its own span again, so a run of them
// would cost the square of its length.
const HEREDOC_ARITH_DEPTH = 8
/** What an unquoted heredoc's text runs, and whether it was nested too deep to read whole. */
interface HeredocRan { readonly found: string[]; readonly deep: boolean }
const NOTHING_RAN: HeredocRan = { found: [], deep: false }
/** The `$(…)` and backtick bodies in the text of an unquoted heredoc, where nothing but a backslash quotes. */
const heredocSubstitutions = (body: string, depth = 0): HeredocRan => {
  if (depth > HEREDOC_ARITH_DEPTH) return { found: [], deep: true }
  const found: string[] = []
  let deep = false
  let i = 0
  while (i < body.length) {
    if (body[i] === '\\') i += 2
    else if (body[i] === '$' && body[i + 1] === '(') {
      // One that never closes is kept to the end: better read too much than lose a command.
      const stop = endOr(body, parenEnd(body, i + 2))
      const inside = body.slice(i + 2, stop)
      found.push(inside)
      // In `$(( … ))` no quote takes anything off either: `$(( 1 + '$(x)' ))` runs `x`, which the subshell this is read as quotes.
      if (inside.startsWith(OPEN_PAREN)) {
        const nested = heredocSubstitutions(inside, depth + 1)
        found.push(...nested.found)
        deep ||= nested.deep
      }
      i = stop + 1
    } else if (body[i] === '`') {
      // An escaped backtick inside is a nested substitution, not the close.
      const stop = endOr(body, tickEnd(body, i))
      found.push(body.slice(i + 1, stop).replace(/\\([`$\\])/g, '$1'))
      i = stop + 1
    } else i++
  }
  return { found, deep }
}

/** True when the character at `k` follows an odd run of backslashes: it is escaped. */
const escaped = (command: string, k: number, from = 0) => {
  let n = 0
  while (k - 1 - n >= from && command[k - 1 - n] === '\\') n++
  return n % 2 === 1
}

/**
 * True when the character at `j` starts a word: a `#` there opens a comment. A backslash-newline joins the lines, and
 * an escaped blank is part of the word, so `a\ #b` is one word. Only ever asked outside quotes.
 */
const startsWord = (command: string, j: number, from = 0, boundary = /[\s;&|(]/) => {
  let before = j - 1
  while (before >= from && command[before] === '\n' && escaped(command, before, from)) before -= 2
  return before < from || (boundary.test(command[before]!) && !escaped(command, before, from))
}

/** Index of the `)` closing a `(` whose body starts at `from`, or -1: quotes, heredoc bodies, arithmetic, case patterns and nested parentheses are stepped over. */
const parenEnd = (command: string, from: number): number =>
  noCloserAfter(command, from - 1, ')') ? -1 : remembered(command, `p${from}`, () => nested(command, from, () => parenScan(command, from)))
const parenScan = (command: string, from: number): number => {
  let depth = 0
  const heredocs: Heredoc[] = []
  // The case statements open here, by the depth each opened at: a pattern's `)` closes nothing.
  const cases: Array<{ depth: number; state: 'word' | 'pattern' | 'body' }> = []
  for (let j = from; j < command.length; j++) {
    const ch = command[j]!
    const open = cases.at(-1)
    if (ch === '\\') j++
    else if (ch === '\n' && heredocs.length > 0) {
      j = heredocsEnd(command, j + 1, heredocs, true) - 1
    } else if (ch === '#' && startsWord(command, j, from)) {
      // A comment runs to the end of its line: a quote or a parenthesis in it is text.
      const nl = command.indexOf('\n', j)
      if (nl < 0) return -1
      j = nl - 1
    } else if (ch === '$' && command[j + 1] === '[' && command.indexOf(']', j + 2) >= 0) {
      j = command.indexOf(']', j + 2)
    } else if (ch === '<' && command[j + 1] === '<') {
      if (command[j + 2] === '<') j += 2
      else {
        const { heredoc, end } = heredocAt(command, j)
        if (heredoc) heredocs.push(heredoc)
        j = end - 1
      }
    } else if (ch === '(' && command[j + 1] === '(' && arithEnd(command, j) > 0) {
      // Its `<<` is a shift, not a heredoc.
      j = arithEnd(command, j)
    } else if (/[a-z]/.test(ch) && startsWord(command, j, from, /[\s;&|()]/)) {
      let end = j
      while (end < command.length && /\w/.test(command[end]!)) end++
      const word = /^(?:[\s;&|()<>]|$)/.test(command.slice(end, end + 1)) ? command.slice(j, end) : ''
      // `case` and `esac` are keywords only where a command starts: `echo case in a)` is no case.
      let p = j - 1
      while (p >= from && (command[p] === ' ' || command[p] === '\t')) p--
      const atCommand = p < from || /[;&|()\n{!]/.test(command[p]!) ||
        /(?:^|[\s;&|()])(?:then|do|else|elif|if|while|until|time)$/.test(command.slice(Math.max(from, p - 5), p + 1))
      if (word === 'case' && atCommand) cases.push({ depth, state: 'word' })
      else if (word === 'in' && open?.state === 'word') open.state = 'pattern'
      else if (word === 'esac' && open && open.depth === depth && (open.state === 'pattern' || atCommand)) cases.pop()
      j = end - 1
    } else if (ch === ';' && open?.state === 'body' && (command[j + 1] === ';' || command[j + 1] === '&')) {
      // `;;`, `;&` and `;;&` end a clause: a pattern comes next.
      open.state = 'pattern'
      j += command[j + 1] === ';' && command[j + 2] === '&' ? 2 : 1
    } else if (ch === "'") {
      // $'…' takes escapes; a plain single quote takes none.
      j = command[j - 1] === '$' && !escaped(command, j - 1, from) ? ansiQuoteEnd(command, j) : command.indexOf("'", j + 1)
      if (j < 0) return -1
    } else if (ch === '$' && command[j + 1] === '{') {
      j = braceEnd(command, j + 2)
      if (j < 0) return -1
    } else if (ch === '"' || ch === '`') {
      j = ch === '"' ? quoteEnd(command, j) : tickEnd(command, j)
      if (j < 0) return -1
    } else if (ch === '(') {
      // A pattern may open with `(`, as in `(a|b)`, which nests nothing.
      if (!(open?.state === 'pattern' && open.depth === depth && /\s/.test(command[j - 1]!))) depth++
    } else if (ch === ')') {
      if (open?.state === 'pattern' && open.depth === depth) open.state = 'body'
      else if (depth-- === 0) return j
    }
  }
  return -1
}

/**
 * A statement with its backslash-newlines taken out, as the shell joins the lines before it reads the words. One in
 * single quotes or `$'…'` is kept. Heredoc bodies and comments never reach a statement's text.
 */
const fold = (text: string) =>
  text.includes('\\\n')
    ? text.replace(/\$'(?:\\[\s\S]|[^\\'])*'?|'[^']*'?|"(?:\\[\s\S]|[^\\"])*"?|\\[\s\S]/g, m =>
      m[0] === "'" || m[0] === '$' ? m : m[0] === '"' ? m.replace(/\\[\s\S]/g, e => e === '\\\n' ? '' : e) : m === '\\\n' ? '' : m)
    : text

// The blanks that part two words of one statement.
const INLINE_BLANKS = ' \t'
// What opens and ends a `[[ … ]]` test: zsh takes a reserved word right after it (`if [[ -n x ]] then`), bash does not.
const TEST_OPEN = '[['
const TEST_END = ']]'
/** Where the blanks before AT begin, FLOOR at the earliest: a backslash-newline joins two lines, so it is one of them. */
function blanksStart(command: string, at: number, floor: number): number {
  let before = at
  for (;;) {
    if (before > floor && INLINE_BLANKS.includes(command[before - 1]!)) before--
    else if (before > floor + 1 && command[before - 1] === '\n' && escaped(command, before - 1, floor)) before -= 2
    else return before
  }
}
// The reserved words that end a compound, and those a shell takes right after such an end with no separator before them.
const ENDS: ReadonlySet<string> = new Set(['fi', 'done', 'esac'])
const CONTINUES: ReadonlySet<string> = new Set(['then', 'do', 'else', 'elif', ...ENDS])

// A character of a name: of the variable an array literal is assigned to. Matches "a", "Z", "_" and "7"; rejects "=",
// "-" and " ".
// https://regex101.com/?flavor=javascript&regex=%5Cw&flags=g&testString=aZ_7%3D-%20
const NAME_CHAR = /\w/
// A digit, which opens no name. Matches "7"; rejects "a" and "_".
// https://regex101.com/?flavor=javascript&regex=%5Cd&flags=g&testString=7a_
const DIGIT = /\d/
/**
 * Whether the `(` at AT opens an array literal: it is glued to `NAME=` or `NAME+=`, a word of its own up to there
 * (`a=(1 2)`, `args+=(x)`; not `--flag=(x)`, `=(cmd)` or `a=b=(x)`). Bash takes one only where an assignment may stand
 * and zsh lexes the parentheses into the word anywhere, so neither runs what follows such a word elsewhere.
 */
function assignsArray(command: string, at: number): boolean {
  if (command[at - 1] !== EQUALS) return false
  const nameEnd = command[at - 2] === '+' ? at - 2 : at - 1
  let nameStart = nameEnd
  while (nameStart > 0 && NAME_CHAR.test(command[nameStart - 1]!)) nameStart--
  return nameStart < nameEnd && !DIGIT.test(command[nameStart]!) && startsWord(command, nameStart)
}
// What both shells read alike right after the `)` of an array literal: a blank, a separator, a redirect or the `)` of
// a subshell around it. Glued to anything else they part: `a=(1 2)b c` runs `c` in bash and `b c` in zsh.
const AFTER_ARRAY = ' \t\n;&|)<>'

// A character of a function's name as the scan takes one: nothing it reads for itself. Matches "f", "-", "." and ":";
// rejects " ", "=", "(", "{", ";", "$", a quote and a backslash.
// https://regex101.com/?flavor=javascript&regex=%5B%5E%5Cs%3D%28%29%7B%7D%3B%26%7C%3C%3E%27%22%60%24%5C%5C%23%5D&flags=g&testString=f-.%3A%20%3D%28%7B%3B%24%27%5C
const FUNCTION_NAME_CHAR = /[^\s=(){};&|<>'"`$\\#]/
/** Where the name that ends at END starts, FLOOR at the earliest: END when no name stands there. */
function functionNameStart(command: string, end: number, floor: number): number {
  let start = end
  while (start > floor && FUNCTION_NAME_CHAR.test(command[start - 1]!)) start--
  return start
}
// The operators of bash's extended globs, each of which a `(` glued to it opens: with `extglob` on, `+()` is a pattern
// where it heads a function named `+` with it off.
const EXTGLOB_OPERATORS = '?*+@!'
// The name after the word `function`, with the blanks before it, read in place. Matches the " f" of "function f {" and
// the " a.b-c" of "function a.b-c()"; rejects " {" (zsh's nameless function) and "s -T" (the builtin `functions`).
// https://regex101.com/?flavor=javascript&regex=%5E%5B%20%5Ct%5D%2B%5B%5E%5Cs%3D%28%29%7B%7D%3B%26%7C%3C%3E%27%22%60%24%5C%5C%23%5D%2B&flags=gm&testString=%20f%20%7B%0A%20a.b-c%28%29%0A%20%7B%0As%20-T
const FUNCTION_NAME_AT = /[ \t]+[^\s=(){};&|<>'"`$\\#]+/y
const FUNCTION_WORD = 'function'
/** One past the name that follows the word `function` ending at FROM, or -1 when none does. */
function functionNameEnd(command: string, from: number): number {
  FUNCTION_NAME_AT.lastIndex = from
  return FUNCTION_NAME_AT.test(command) ? FUNCTION_NAME_AT.lastIndex : -1
}
/** The index of the first character at or after FROM that is no blank of the line. */
function pastBlanks(command: string, from: number): number {
  let at = from
  while (INLINE_BLANKS.includes(command[at]!)) at++
  return at
}

// What a command no reader parses (over the cap, or cut on the way) reads as: one statement that cannot be read.
const CUT_STATEMENT: Readonly<Statement> = { text: UNREAD, piped: true, next: '', unread: true }

/** Splits a shell line into statements, flagging those whose stdout goes to a pipe or a redirect. */
export function scanShell(command: string): Statement[] {
  return guardedRead(command, () => statementsOf(command), () => [{ ...CUT_STATEMENT }])
}
function statementsOf(command: string): Statement[] {
  const segments: Statement[] = []
  const pendingHeredocs: Heredoc[] = []
  let quote: "'" | '"' | undefined
  // Saved outer quote state for each open `${…}` so nested quotes inside `"${…}"` cannot flip the outer quote.
  const braceQuotes: Array<'"' | undefined> = []
  // How many of braceQuotes are '"': asked at every character, a search of the stack grew with its depth.
  let doubledBraces = 0
  let start = 0
  let textEnd = -1
  let redirected = false
  let dollar = -2
  let inner: string[] = []
  let holes: Array<[number, number]> = []
  let unread = false
  // The compound commands open here: `(…)`, `{ …; }`, `if … fi`, a loop's `… done`, `case … esac`, each with the
  // statement it started at. What a compound writes goes where its close sends it: `{ a; b; } | head` and
  // `for …; do a; done | head` pipe `a` too. `closes` is the first one this statement closes. A case is read as
  // its patterns and its arms: a pattern's `|` and `)` split and close nothing.
  // `inert`: a `(` or `{` where no command starts (`f()`, `a=(1 2)`, zsh's `rm *(.)`, `echo { a }`): what closes it
  // ends no compound. `array`: the `(` of an array literal, whose words are elements. `heads`: the `()` of a function's
  // head, after which its body starts as a command does. `body`: the subshell that is such a body. `bodyOf`: the `{`
  // that is the whole body of the `if` or the loop open around it, which its `}` ends with no `fi` or `done`.
  type Group = { at: number; kind: '(' | '{' | 'if' | 'loop' | 'case'; state?: 'word' | 'pattern' | 'body'; inert?: true; array?: true; heads?: true; body?: true; bodyOf?: 'if' | 'loop' }
  const groups: Group[] = []
  let closes: number | undefined
  // One past the last token that ends a compound standing where a command starts (`)`, `}`, `fi`, `done`, `esac`,
  // `))`): only a redirect, a separator or a reserved word may follow it, and such a word starts a statement of its own
  // (`followsCloser`). After any other `)` or `}` the word is an argument: zsh runs `rm (a) then x` and `rm } } x`.
  let closedAt = -1
  // One past the `)` of a `(` that opened no compound (`Group.inert`): a `#` glued to it is a comment after a function's
  // (`f()#c`, `f() (a)#c`) and part of the word after an array's or a glob's (`a=(1 2)#b`), which this does not tell apart.
  let inertClosedAt = -1
  // One past a `for` at a command's place: the `(( … ))` right after it is the head of a counted loop.
  let forEnd = -1
  // One past the name of `function NAME`, whose `()` may follow, and one past a function's head, where its body starts.
  let namedEnd = -1
  let bodyFrom = -1
  // Whether the statement being read starts where a case expects a pattern, and whether its command is `(( … ))` or
  // a `[[ … ]]` test.
  let armed = false
  let arith = false
  let tests = false
  let redirectedAfterClose = false
  // Where the command of this statement starts: after a case pattern's `)`.
  let commandStart = 0
  // Where the lead before a word last failed to be only blanks and opening keywords. It fails for every later word from
  // the same place too, since each such word follows a boundary that ends the lead: retested per word, the lead was
  // read again from the statement's start, the time growing with the square of its words.
  let leadFailedFrom = -1
  let ledFrom = -1
  let ledUntil = -1
  const close = (kind: Group['kind']): Group | undefined => {
    if (groups.at(-1)?.kind !== kind) return undefined
    const group = groups.pop()!
    closes = Math.min(closes ?? group.at, group.at)
    return group
  }
  // The next statement starts at AT: where a case expects a pattern, it opens with one.
  const begin = (at: number) => {
    start = at
    const open = groups.at(-1)
    armed = open?.kind === 'case' && open.state === 'pattern'
  }
  // Whether the text from FROM to TO holds only what may stand before a command: blanks, `(`, `{`, `!` and the
  // keywords that open one. Matches "then ( ", rejects "echo done | ".
  // https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5B%5Cs%28%7B%21%5D%7C%28%3F%3Athen%7Cdo%7Celse%7Celif%7Cif%7Cwhile%7Cuntil%7Ctime%29%5Cb%29%2A%24&flags=gm&testString=then%20%28%20%0Aecho%20done%20%7C%20
  const leads = (from: number, to: number): boolean =>
    /^(?:[\s({!]|(?:then|do|else|elif|if|while|until|time)\b)*$/.test(command.slice(from, to).replaceAll('\\\n', ''))
  // Whether the token at AT follows, past blanks alone, one that ends a compound in this statement. Both shells take a
  // reserved word there with no separator (`if (a; b) then c; fi`, `{ (a) }`), and zsh after `]]` too.
  const followsCloser = (at: number): boolean => {
    const before = blanksStart(command, at, start)
    if (before <= start) return false
    if (before === closedAt) return true
    // Only the `]]` of a test the statement runs ends one: `rm ]] then` names two files.
    const testEnd = before - TEST_END.length
    return tests && testEnd > start && command.startsWith(TEST_END, testEnd) && INLINE_BLANKS.includes(command[testEnd - 1]!)
  }
  // Whether AT, the start of a token, is where this statement's command starts. A lead that failed fails for every
  // later token from the same place (`leadFailedFrom`), and one that held up to a token holds up to the next when what
  // stands between does (`ledFrom`, `ledUntil`): read again from the statement's start at every token, a run of
  // `if if if …` or `( ( ( …` cost the square of its length.
  const atCommandPlace = (at: number): boolean => {
    // An element of an array literal is a word, whatever it is spelled like: `a=(case in x) rm y` opens no case.
    if (groups.at(-1)?.array) return false
    const leadFrom = Math.max(start, commandStart)
    if (leadFrom === leadFailedFrom) return false
    if (leads(leadFrom === ledFrom && ledUntil <= at ? ledUntil : leadFrom, at)) {
      ledFrom = leadFrom
      ledUntil = at
      return true
    }
    leadFailedFrom = leadFrom
    return false
  }
  // Whether the `(` at AT opens the `()` of a function's head: after a name that stands where a command starts (`f()`,
  // `f ()`), or after `function NAME`. What follows its `)` is the body, a command: without that, a `case` there opened
  // nothing, and the scan read its patterns as commands and its `esac` as the end of a case around it. Among a command's
  // words an empty pair heads nothing: bash with `extglob` on runs `ls +() case x in; true | rm y` as two commands, and
  // a case opened there took `true |` for a pattern and the `rm` with it.
  const headsFunction = (at: number): boolean => {
    if (command[pastBlanks(command, at + 1)] !== CLOSE_PAREN) return false
    const nameEnd = blanksStart(command, at, start)
    if (nameEnd === namedEnd) return true
    const nameStart = functionNameStart(command, nameEnd, Math.max(start, commandStart))
    return nameStart < nameEnd && atCommandPlace(nameStart)
  }
  // What the `(` or `{` at AT opens, besides a compound where a command starts.
  const opened = (at: number, kind: '(' | '{'): Pick<Group, 'inert' | 'array' | 'heads' | 'body'> => {
    if (kind === OPEN_PAREN && assignsArray(command, at)) return { inert: true, array: true }
    if (kind === OPEN_PAREN && headsFunction(at)) {
      // Glued to an operator of an extended glob, the shells differ by form: bash reads a pattern with `extglob` on and
      // a head with it off (`+() case x in; true | rm y`).
      if (EXTGLOB_OPERATORS.includes(command[at - 1]!)) unread = true
      return { inert: true, heads: true }
    }
    if (!atCommandPlace(at)) return { inert: true }
    return kind === OPEN_PAREN && blanksStart(command, at, start) === bodyFrom ? { body: true } : {}
  }
  // The `)` at AT ends the array literal GROUP. One opened in an earlier statement (a newline parts its elements, and
  // in zsh a `;` does) leaves only elements before AT: they end as a statement of their own, as each earlier line of
  // it did, and the command starts after it, or `1 2) rm x` read `1` as its command. A character glued to the `)`
  // that the shells read apart leaves the statement unread.
  const endArray = (at: number, group: Group): void => {
    if (group.at < segments.length) {
      push(at, false, ';')
      begin(at + 1)
    }
    if (at + 1 < command.length && !AFTER_ARRAY.includes(command[at + 1]!)) unread = true
  }
  const push = (end: number, piped: boolean, next: Statement['next']) => {
    const stop = textEnd >= 0 ? textEnd : end
    const statement: Statement = { text: fold(command.slice(start, stop)), piped: piped || redirected, next }
    if (closes !== undefined && (piped || redirectedAfterClose)) for (const s of segments.slice(closes)) s.piped = true
    if (inner.length > 0) statement.inner = inner
    if (unread) statement.unread = true
    if (armed) statement.arm = true
    if (arith) statement.arith = true
    if (holes.length > 0) {
      let plain = ''
      let at = start
      for (const [from, to] of holes) {
        if (from >= stop) break
        plain += `${command.slice(at, from)}_`
        at = Math.min(stop, to + 1)
      }
      statement.plain = fold(plain + command.slice(at, stop))
    }
    segments.push(statement)
    textEnd = -1
    redirected = false
    closes = undefined
    redirectedAfterClose = false
    inner = []
    holes = []
    unread = false
    arith = false
    tests = false
  }
  // What a substitution or an arithmetic expression spans is kept whole in its statement and never split.
  const skip = (from: number, to: number, body?: string) => {
    if (body !== undefined) inner.push(body)
    holes.push([from, to])
    return to
  }
  // An arithmetic expression runs the substitutions inside it; its `<<` is a shift, not a heredoc. A single quote takes
  // nothing off there: zsh runs the `$(…)` of `(( '$(x)' ))` and bash that of `$(( '$(x)' ))`, which a scan that reads
  // the quote skips. So a statement with one outside a substitution is left unread. Alone it is a math error in both
  // shells; in a subscript or an expansion's default it works (`a['k']`, `${b:-'0'}`), and is refused all the same,
  // since `a['$(x)']` runs `x`.
  const arithmetic = (from: number, bodyStart: number, bodyEnd: number, end: number) => {
    for (const s of scanShell(command.slice(bodyStart, bodyEnd).replace(/<</g, '  '))) {
      inner.push(...(s.inner ?? []))
      if (s.unread || (s.plain ?? s.text).includes(SINGLE_QUOTE)) unread = true
    }
    return skip(from, end)
  }
  for (let i = 0; i < command.length; i++) {
    const ch = command[i]!
    if (ch === '\\' && quote !== "'") {
      i++
      continue
    }
    if (quote === "'") {
      if (ch === "'") quote = undefined
      continue
    }
    if (ch === '$' && command[i + 1] === '[') {
      const end = command.indexOf(']', i + 2)
      if (end >= 0) {
        i = arithmetic(i, i + 2, end, end)
        continue
      }
    }
    // A substitution runs its commands inside double quotes too.
    if (ch === '$' && command[i + 1] === '(' && command[i + 2] === '(') {
      const end = arithEnd(command, i + 1)
      if (end > 0) {
        i = arithmetic(i, i + 3, end - 1, end)
        continue
      }
    }
    const inDouble = quote === '"' || doubledBraces > 0
    if ((ch === '$' || (!inDouble && (ch === '<' || ch === '>'))) && command[i + 1] === '(') {
      const end = parenEnd(command, i + 2)
      if (end > 0) {
        i = skip(i, end, command.slice(i + 2, end))
        continue
      }
      unread = true
    }
    if (ch === '`') {
      const end = tickEnd(command, i)
      if (end > 0) {
        i = skip(i, end, command.slice(i + 1, end).replace(/\\([`$\\])/g, '$1'))
        continue
      }
      unread = true
    }
    if (ch === '$' && command[i + 1] === '{') {
      braceQuotes.push(quote)
      if (quote === '"') doubledBraces++
      quote = undefined
      i++
      continue
    }
    if (quote) {
      if (ch === quote) quote = undefined
      continue
    }
    if (braceQuotes.length > 0) {
      if (ch === '}') {
        quote = braceQuotes.pop()
        if (quote === '"') doubledBraces--
      } else if (ch === '$') dollar = i
      else if (ch === '"') quote = ch
      else if (ch === "'" && !doubledBraces) {
        if (dollar === i - 1) {
          const end = ansiQuoteEnd(command, i)
          if (end < 0) {
            unread = true
            i = command.length
          } else i = end
        } else quote = ch
      }
      continue
    }
    if (ch === '$') {
      dollar = i
      continue
    }
    if (ch === "'" && dollar === i - 1) {
      // $'…' takes escapes, so \' does not end it.
      const open = i
      for (i++; i < command.length && command[i] !== "'"; i++) if (command[i] === '\\') i++
      // In `$$'a\'` bash reads `$$` and then a plain quote, which its backslash does not escape; zsh reads `$'…'`.
      const isPlainInBash = command[open - 2] === '$' && command.slice(open, i).includes('\\')
      if (i >= command.length || isPlainInBash) unread = true
      continue
    }
    if (ch === "'" || ch === '"') {
      quote = ch
      continue
    }
    if (ch === '#' && i === inertClosedAt) unread = true
    // A `#` glued to the `)` of a subshell or of an arithmetic command opens a comment as one after a blank does, in bash
    // and zsh alike: `(rm ../x)#/../y` removes `../x`, and read as one word it named another file.
    if (ch === '#' && (startsWord(command, i) || (i === closedAt && command[i - 1] === ')'))) {
      textEnd = i
      const nl = command.indexOf('\n', i)
      i = nl === -1 ? command.length : nl - 1
      continue
    }
    const kase = groups.at(-1)?.kind === 'case' ? groups.at(-1) : undefined
    if (/[a-z]/.test(ch) && startsWord(command, i, 0, /[\s;&|()]/)) {
      const word = /^[a-z]+(?=$|[\s;&|()<>])/.exec(command.slice(i, i + 8))?.[0]
      // `then`, `fi` and their like right after a compound's end open a statement: `(a; b) then c` runs `b`, then `c`.
      if (word !== undefined && CONTINUES.has(word) && followsCloser(i)) {
        push(i, false, ';')
        begin(i)
      }
      // A keyword only where a command starts: `echo done | head` closes nothing.
      const atCommand = word !== undefined && atCommandPlace(i)
      if (atCommand && word === 'for') forEnd = i + word.length
      const closesCase = word === 'esac' && kase !== undefined && (kase.state === 'pattern' || atCommand)
      if (closesCase || (atCommand && word !== undefined && ENDS.has(word))) closedAt = i + word!.length
      if (word === 'in' && kase?.state === 'word') kase.state = 'pattern'
      else if (closesCase) close('case')
      else if (atCommand && word === 'case') groups.push({ at: segments.length, kind: 'case', state: 'word' })
      else if (atCommand && (word === 'if' || word === 'while' || word === 'until' || word === 'for' || word === 'select')) {
        groups.push({ at: segments.length, kind: word === 'if' ? 'if' : 'loop' })
      } else if (atCommand && word === 'fi') close('if')
      else if (atCommand && word === 'done') close('loop')
      const named = atCommand && word === FUNCTION_WORD ? functionNameEnd(command, i + word.length) : -1
      if (named > 0) {
        // `function NAME`: the body starts after the name, or after the `()` that may follow it.
        commandStart = namedEnd = bodyFrom = named
        i = named - 1
        continue
      }
      if (word !== undefined) {
        i += word.length - 1
        continue
      }
    }
    if (kase?.state === 'pattern') {
      // `a|b)` and `(a)` are a pattern: its `)` starts the arm's command.
      if (ch === ')') {
        kase.state = 'body'
        commandStart = i + 1
        continue
      }
      if (ch === '|' || ch === '(') continue
    }
    if (ch === ';' && kase?.state === 'body' && (command[i + 1] === ';' || command[i + 1] === '&')) {
      // `;;` ends an arm, `;&` and `;;&` go on into the next: a pattern comes next.
      const fallsThrough = command[i + 1] === '&' || command[i + 2] === '&'
      if (fold(command.slice(start, textEnd >= 0 ? textEnd : i)).trim() === '' && segments.length > 0) segments.at(-1)!.next = fallsThrough ? ';&' : ';;'
      else push(i, false, fallsThrough ? ';&' : ';;')
      i += command[i + 1] === ';' && command[i + 2] === '&' ? 2 : 1
      kase.state = 'pattern'
      begin(i + 1)
      continue
    }
    // `[[` as the statement's command: what its `]]` ends is a compound (`followsCloser`).
    if (ch === '[' && command.startsWith(TEST_OPEN, i) && startsWord(command, i) && INLINE_BLANKS.includes(command[i + TEST_OPEN.length]!) && atCommandPlace(i)) tests = true
    if (ch === '(' && command[i + 1] === '(') {
      const end = arithEnd(command, i)
      if (end > 0) {
        const counts = blanksStart(command, i, start) === forEnd
        if (atCommandPlace(i)) arith = true
        i = arithmetic(i, i + 2, end - 1, end)
        if (arith || counts) closedAt = i + 1
        continue
      }
    }
    if (ch === '>') {
      const prev = command[i - 1]
      // The descriptor before it, whole: `10>out` is not stdout.
      let digits = i
      while (digits > 0 && /\d/.test(command[digits - 1]!)) digits--
      const fd = digits < i && startsWord(command, digits) ? command.slice(digits, i) : undefined
      // `>&2` and `1>&2` still reach the tool result, and `>&1` changes nothing. `>&3`, `>&file`, `>&1.log`,
      // `1>&-` (closed) and `&>file` do not; `<>file` opens stdin.
      const toResult = /^&\s*[12](?=$|[\s;|&)<>])/.test(command.slice(i + 1, i + 12))
      if (prev !== '>' && prev !== '<' && (fd === undefined || fd === '1') && !toResult) {
        redirected = true
        if (closes !== undefined) redirectedAfterClose = true
      }
      continue
    }
    // A `{` glued to a compound's end is one too: bash and zsh run the body of `for (( … )){ rm a; }`.
    const isBrace = (ch === '{' || ch === '}') && (startsWord(command, i) || (ch === '{' && i === closedAt)) && /^(?:[\s;&|<>)]|$)/.test(command.slice(i + 1, i + 2))
    // A `{` right after a compound's end opens the body of what that compound headed, a statement of its own: bash and
    // zsh run the `rm a` of `for (( … )) { rm a; }`, and zsh that of `if (true) { rm a }` and `while [[ … ]] { rm a }`.
    let bodyOf: Group['bodyOf']
    if (ch === '{' && isBrace && !groups.at(-1)?.array && followsCloser(i)) {
      push(i, false, ';')
      begin(i)
      const head = groups.at(-1)?.kind
      if (head === 'if' || head === 'loop') bodyOf = head
    }
    // A `{` among the elements of an array literal is one of them: it opens nothing its `)` would have to close.
    if (ch === '(' || (ch === '{' && isBrace && !groups.at(-1)?.array)) {
      // A compound only where a command starts, a keyword right before it included: bash takes `if(true; make) then rm a`.
      groups.push({ at: segments.length, kind: ch, ...opened(i, ch), ...(bodyOf ? { bodyOf } : {}) })
      continue
    }
    if (ch === '}' && isBrace) {
      const open = groups.at(-1)
      const ends = open?.kind === '{' && !open.inert
      if (ends && followsCloser(i)) {
        push(i, false, ';')
        begin(i)
      }
      close('{')
      // The body of a loop or an `if` ends it: left open, the `;;` after `for (( … )) { … }` in a case arm ended no arm.
      if (open?.bodyOf) close(open.bodyOf)
      if (ends) closedAt = i + 1
      continue
    }
    if (ch === ')') {
      const group = close('(')
      if (group?.heads) commandStart = bodyFrom = i + 1
      if (group?.array) endArray(i, group)
      // A `#` glued to the `)` of a function's body stays unread, as it was while that `(` opened no compound.
      if (group?.inert || group?.body) inertClosedAt = i + 1
      if (group && !group.inert) closedAt = i + 1
      continue
    }
    if (ch === '<' && command[i + 1] === '<' && command[i + 2] === '<') {
      i += 2
      continue
    }
    if (ch === '<' && command[i + 1] === '<') {
      const { heredoc, end } = heredocAt(command, i)
      if (heredoc) pendingHeredocs.push({ ...heredoc, owner: segments.length })
      i = end - 1
      continue
    }
    const isAnd = ch === '&' && command[i + 1] === '&'
    const isOr = ch === '|' && command[i + 1] === '|'
    const isPipe = ch === '|' && !isOr && command[i - 1] !== '>'
    const isBackground = ch === '&' && !isAnd && command[i + 1] !== '>' && command[i - 1] !== '>' && command[i - 1] !== '<'
    if (ch === ';' || ch === '\n' || isAnd || isOr || isPipe || isBackground) {
      push(i, isPipe, isAnd ? '&&' : isOr ? '||' : isPipe ? '|' : isBackground ? '&' : ';')
      if (ch === '\n') segments.at(-1)!.endsLine = true
      if (isAnd || isOr || (isPipe && command[i + 1] === '&')) i++
      begin(i + 1)
      if (ch === '\n' && pendingHeredocs.length > 0) {
        const bodies: Parameters<typeof heredocsEnd>[4] = []
        i = heredocsEnd(command, i + 1, pendingHeredocs, false, bodies) - 1
        for (const { heredoc, text, closed } of bodies) {
          const owner = segments[heredoc.owner ?? segments.length - 1]!
          // A body that never meets its delimiter may hold commands a shell runs after it.
          // The shell runs what an unquoted heredoc's body substitutes: it belongs to the statement that reads it.
          const ran = heredoc.quoted ? NOTHING_RAN : heredocSubstitutions(text)
          if (!closed || ran.deep) owner.unread = true
          if (ran.found.length > 0) {
            const inner = owner.inner ?? []
            inner.push(...ran.found)
            owner.inner = inner
          }
          // A shell that reads its input runs the body as its script (`bash <<'EOF'`): kept for the readers.
          ;(owner.docs ??= []).push(text)
          if (!heredoc.quoted && HEREDOC_EXPANDS.test(text)) owner.docExpands = true
        }
        start = i + 1
      }
    }
  }
  if (quote !== undefined || braceQuotes.length > 0) unread = true
  push(command.length, false, '')
  const read = segments.map(s => ({ ...s, text: s.text.trim(), ...(s.plain === undefined ? {} : { plain: s.plain.trim() }) }))
  // The newline after `a;` ends a statement with no text: the line it closes is `a`'s.
  return read.filter((s, at) => {
    const before = read[at - 1]
    if (!s.text && s.endsLine && before?.next === ';') before.endsLine = true
    return s.text
  })
}

// One word of a case pattern, and a pattern with its optional `(`, its alternatives and its `)`: what a case arm's command follows.
const PATTERN_WORD = `(?:"[^"]*"|'[^']*'|\\\\.|[^\\s()|;&"'\\\\\`])+`
const CASE_ARMS = `\\(?\\s*${PATTERN_WORD}(?:\\s*\\|\\s*${PATTERN_WORD})*\\s*\\)`
export const CASE_PATTERN = new RegExp(`^${CASE_ARMS}\\s*`)
// A pattern where the scan said one opens the statement (`Statement.arm`), read in place from the start, whatever
// follows it: a redirect may open the arm's command (`x) 2>&1 rm a` runs `rm a`), and read as a subshell's last word
// the `x` was taken for the command. Matches all of "a)", the "*) " of "*) rm x", "a|b) ", "(a) " and the "b) " of
// "b) > out"; rejects "rm x".
// https://regex101.com/?flavor=javascript&regex=%5E%5C(%3F%5Cs*(%3F%3A%22%5B%5E%22%5D*%22%7C'%5B%5E'%5D*'%7C%5C%5C.%7C%5B%5E%5Cs()%7C%3B%26%22'%5C%5C%60%5D)%2B(%3F%3A%5Cs*%5C%7C%5Cs*(%3F%3A%22%5B%5E%22%5D*%22%7C'%5B%5E'%5D*'%7C%5C%5C.%7C%5B%5E%5Cs()%7C%3B%26%22'%5C%5C%60%5D)%2B)*%5Cs*%5C)%5Cs*&flags=gm&testString=a)%0A*)%20rm%20x%0Aa%7Cb)%20rm%20x%0A(a)%20rm%20x%0Ab)%20%3E%20out%0Arm%20x
const ARM_AT = new RegExp(String.raw`${CASE_ARMS}\s*`, 'y')
// In a text nobody scanned, a word and `)` is a pattern only with its arm's command after it: at the end, or before
// another `)`, a `}`, a redirect (one to a named descriptor included), a comment or a reserved word that ends or
// continues a compound, it is a subshell's last command. Matches the "a) " of "a) rm x"; rejects "$X)",
// "make) > log", "sh) &> log", "b))", "c) }", "d) then rm x", "e) {fd}>log" and "f) # note".
// https://regex101.com/?flavor=javascript&regex=%5E%5Cw%2B%5C%29%28%3F%21%5Cs%2A%28%3F%3A%5Cd%2A%5B%3C%3E%5D%7C%5C%7B%5Cw%2B%5C%7D%5B%3C%3E%5D%7C%5B%29%7D%26%23%5D%7C%28%3F%3Athen%7Cdo%7Celse%7Celif%7Cfi%7Cdone%7Cesac%29%28%3F%3D%5Cs%7C%24%29%7C%24%29%29&flags=gm&testString=a%29%20rm%20x%0AX%29%0Amake%29%20%3E%20log%0Ash%29%20%26%3E%20log%0Ab%29%29%0Ac%29%20%7D%0Ad%29%20then%20rm%20x%0Ae%29%20%7Bfd%7D%3Elog%0Af%29%20%23%20note
const BEFORE_COMMAND = String.raw`(?!\s*(?:\d*[<>]|\{\w+\}[<>]|[)}&#]|(?:then|do|else|elif|fi|done|esac)(?=\s|$)|$))`
// `case WORD in` with the pattern that follows it on the same statement: after `in` a word and `)` is always one, a
// redirect after it included. Matches the "case $x in a)" of "case $x in a) rm x" and of "case $x in a) > out";
// rejects "casein a)" and "echo case".
// https://regex101.com/?flavor=javascript&regex=%5Ecase%5Cs%2B(%3F%3A%22%5B%5E%22%5D*%22%7C'%5B%5E'%5D*'%7C%5CS%2B)%5Cs%2Bin(%3F%3D%5Cs%7C%24)(%3F%3A%5Cs*%5C(%3F%5Cs*(%3F%3A%22%5B%5E%22%5D*%22%7C'%5B%5E'%5D*'%7C%5C%5C.%7C%5B%5E%5Cs()%7C%3B%26%22'%5C%5C%60%5D)%2B(%3F%3A%5Cs*%5C%7C%5Cs*(%3F%3A%22%5B%5E%22%5D*%22%7C'%5B%5E'%5D*'%7C%5C%5C.%7C%5B%5E%5Cs()%7C%3B%26%22'%5C%5C%60%5D)%2B)*%5Cs*%5C))%3F&flags=gm&testString=case%20%24x%20in%20a)%20rm%20x%0Acase%20%24x%20in%20a)%20%3E%20out%0Acasein%20a)%0Aecho%20case
const CASE_HEAD = String.raw`case\s+(?:"[^"]*"|'[^']*'|\S+)\s+in(?=\s|$)(?:\s*${CASE_ARMS})?`

// What may stand before the command a statement runs: `(`, `{`, `!`, a shell keyword, an env/time-style prefix with
// its flags, `case WORD in` and its first pattern, or a case pattern with its command after it, such as `*) x` or
// `a|b) x`: a clause after `;;` is a statement of its own. A word and `)` with nothing to run after it is a subshell's
// last command, `(a; b)`, unless the statement is an arm (`unwrap`).
// A prefix's options go with it, and so does the value of one that takes a value (`exec -a NAME`, `env -C DIR`),
// as guard/shell.ts's PREFIXES lists them: the word after them is the command.
const SHELL_WORD = `(?:"[^"]*"|'[^']*'|\\\\.|[^\\s"'\\\\])+`
const prefixOptions = (valued: string, long = '') =>
  `(?:\\s+(?:-[^\\s\\-${valued}]*[${valued}](?=\\s)\\s+${SHELL_WORD}|${long && `--(?:${long})(?=\\s)\\s+${SHELL_WORD}|`}-\\S+))*`
// zsh's and bash's `coproc CMD` and `coproc NAME { …; }`: the command after it runs beside the shell.
const COPROC = String.raw`coproc(?=\s|$)(?:\s+[A-Za-z_]\w*(?=\s*[({]))?`
// A keyword a command follows, right before the `(` of a subshell: bash needs no blank there. Matches the "if" of
// "if(true" and the "then" of "then(rm a)"; rejects "if (true", "iffy(x)" and "echo if(x)".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Aif%7Celif%7Cwhile%7Cuntil%7Cthen%7Cdo%7Celse%29%28%3F%3D%5C%28%29&flags=gm&testString=if%28true%0Athen%28rm%20a%29%0Aif%20%28true%0Aiffy%28x%29%0Aecho%20if%28x%29
const KEYWORD_GLUED = String.raw`(?:if|elif|while|until|then|do|else)(?=\()`
const WRAPPER = new RegExp(String.raw`^(?:[({!]|${COPROC}|${KEYWORD_GLUED}|(?:if|elif|while|until|then|do|else|command|nohup)(?=\s|$)(?:\s+-\S+)*|` +
  String.raw`exec(?=\s|$)${prefixOptions('a')}|time(?=\s|$)${prefixOptions('of')}|env(?=\s|$)${prefixOptions('uCSP', 'chdir|split-string|unset')}|${CASE_HEAD}|${CASE_ARMS}${BEFORE_COMMAND})\s*`)
const SYNTAX_WRAPPER = new RegExp(String.raw`^(?:[({!]|${COPROC}|${KEYWORD_GLUED}|(?:if|elif|while|until|then|do|else)(?=\s|$)(?:\s+-\S+)*|` +
  String.raw`${CASE_HEAD}|${CASE_ARMS}${BEFORE_COMMAND})\s*`)

// The two patterns read in place from an index (sticky), without their `^`: taking one wrapper off a copy of the text at
// a time made a run of wrappers cost the square of its length.
const WRAPPER_AT = new RegExp(WRAPPER.source.slice(1), 'y')
const SYNTAX_WRAPPER_AT = new RegExp(SYNTAX_WRAPPER.source.slice(1), 'y')

/** What `unwrap` reads of a statement: its text, and whether the scan saw it open with a case pattern. */
type Wrapped = Pick<Statement, 'text' | 'arm'>
/** How much of TEXT, an arm's statement, its pattern takes: all of "a)", the "*) " of "*) rm x". */
function armLength(text: string): number {
  ARM_AT.lastIndex = 0
  return ARM_AT.exec(text)?.[0].length ?? 0
}

/**
 * A statement without the wrappers before its command, and whether an odd number of `!` negates it. Given the statement
 * as `scanShell` read it, an arm's pattern comes off whatever follows it, and no other word and `)` does unless a
 * command follows: `a)` after `;;` is a pattern, the `$X)` of `(true; $X)` the command. A bare text carries no such
 * answer, and is read as a statement that is no arm.
 */
export function unwrap(statement: string | Wrapped, keepRunners = false): { text: string; negated: boolean } {
  const given: Wrapped = typeof statement === 'string' ? { text: statement } : statement
  const text = fold(given.text).trim()
  let negated = false
  const pattern = keepRunners ? SYNTAX_WRAPPER_AT : WRAPPER_AT
  let at = given.arm ? armLength(text) : 0
  for (let taken = -1; taken; ) {
    if (text.startsWith('!', at)) negated = !negated
    pattern.lastIndex = at
    taken = pattern.exec(text)?.[0].length ?? 0
    at += taken
  }
  return { text: text.slice(at), negated }
}

/** A statement's words with their quotes and escapes taken off: `"git" commit` and `\git commit` read as they run. */
/** A redirection operator at the start of a word, with the descriptor before it. */
const REDIRECT = /^(\d*|&)(<<<|<<-?|<>|>>|>\||&>>?|[<>]&?)/
/**
 * Leads a word that reads like a redirection and is none: its first character was quoted or escaped, as in the
 * program of `bash -c '>out cmd'`. `withoutRedirects` keeps such a word and takes the mark off; a redirection whose
 * target is quoted (`>'out file'`) begins bare and carries none.
 */
const QUOTED_START = '\u0001'
/**
 * In a word `shellWords(text, true)` gives, leads a character that stands for itself: one of QUOTED_LITERALS that was
 * quoted or escaped (`'app/[id]'`), or one of MARKED_RAW typed or decoded into the word, which no reader takes as
 * literal. Only what reads a path under guard/ asks for it, and `literalWord` takes it off.
 */
export const QUOTED_CHAR = '\u000e'
/** What the shell expands bare and leaves alone quoted or escaped: a glob, a brace, a tilde (`$` and a backquote stay expansions). */
export const QUOTED_LITERALS = '~*?[{'
// The control characters the hooks use as marks (QUOTED_START, UNREAD, TEMP_DIR to MOVED under guard/) and QUOTED_CHAR.
const MARKED_RAW = `\u0001${UNREAD}\u0003\u0004\u0005\u0006\u0007${QUOTED_CHAR}`
/** TEXT as it goes into a word: with MARK, each quoted literal and each raw mark character behind a QUOTED_CHAR. */
function marking(text: string, isQuoted: boolean, mark: boolean): string {
  if (!mark) return text
  return [...text].map(ch => (isQuoted && QUOTED_LITERALS.includes(ch)) || MARKED_RAW.includes(ch) ? QUOTED_CHAR + ch : ch).join('')
}
/** What one step of `shellWords` read: the word so far with what it took, and the index of the last character it took. */
interface WordRead {
  readonly word: string
  readonly last: number
}
/** One step of `shellWords` at AT, given the word read before it (undefined when AT opens a word). */
type WordStep = (text: string, at: number, word: string | undefined, mark: boolean) => WordRead

const BACKSLASH = '\\'
const DOUBLE_QUOTE = '"'
const SINGLE_QUOTE = "'"
const DOLLAR = '$'
const BACKQUOTE = '`'
const EQUALS = '='
const OPEN_PAREN = '('
const CLOSE_PAREN = ')'
// What opens a parameter expansion, `${ … }`.
const PARAMETER_OPEN = '${'
// What opens the old spelling of arithmetic, `$[ … ]`, and what ends it.
const OLD_ARITHMETIC = '$['
const OLD_ARITHMETIC_END = ']'
// Inside double quotes a backslash escapes only these: `"a\$b"` is a$b, `"a\b"` is a\b.
const DOUBLE_QUOTE_ESCAPES = '$`"\\\n'
// What opens a quoted word: a redirection-like word they open is an argument (`'>out'`), which `withoutRedirects` keeps.
const WORD_QUOTES = BACKSLASH + SINGLE_QUOTE + DOUBLE_QUOTE
// What ends a word outside quotes. Matches " ", "\t", "\n"; rejects "a" and "\\".
// https://regex101.com/?flavor=javascript&regex=%5Cs&flags=gm&testString=a%20b%09c%0Ad%5C
const WORD_BREAK = /\s/

/** A character that stands for itself, or a `$` that opens no `${`. */
const bareStep: WordStep = (text, at, word, mark) => ({ word: (word ?? '') + marking(text.charAt(at), false, mark), last: at })
/** A backslash and the character it escapes; at the end of the text, nothing. */
const escapeStep: WordStep = (text, at, word, mark) => ({ word: (word ?? '') + marking(text.charAt(at + 1), true, mark), last: at + 1 })
/**
 * One past the expansion typed bare at AT, or undefined when AT opens none that is read whole: `${…}` (to the end of
 * the text when unclosed), and `$(…)`, `$((…))`, `$[…]`, backquotes, `<(…)` and `>(…)` when they close. One of those
 * that never closes is read a character at a time, as it always was: the scan leaves its statement unread, and a
 * reader that finds a script's name among its words still does. `$[ … ]` ends where the scan ends it.
 */
function bareExpansionStop(text: string, at: number): number | undefined {
  if (text.startsWith(OLD_ARITHMETIC, at)) {
    // Asked before the search: each `$[` of a run that never closes was searched to the end of the text.
    const end = noCloserAfter(text, at, OLD_ARITHMETIC_END) ? -1 : text.indexOf(OLD_ARITHMETIC_END, at + OLD_ARITHMETIC.length)
    return end < 0 ? undefined : end + 1
  }
  const end = expansionEnd(text, at)
  if (end === undefined) return undefined
  if (end >= 0) return end + 1
  return text.startsWith(PARAMETER_OPEN, at) ? text.length : undefined
}
/**
 * An expansion whole. Its blanks, words and quotes are the expansion's, never the statement's: split at them,
 * `V=$(date +%s) rm x` read `+%s)` as its command, and the `rm` went unread. Any other `$`, `<` or `>` stands for itself.
 */
const expansionStep: WordStep = (text, at, word, mark) => {
  const stop = bareExpansionStop(text, at)
  if (stop === undefined) return bareStep(text, at, word, mark)
  return { word: (word ?? '') + marking(text.slice(at, stop), false, mark), last: stop - 1 }
}

/** Whether the single quote at AT opens `$'…'`: the word so far ends in a `$` typed right before it, and not escaped. */
function opensAnsiC(text: string, at: number, word: string | undefined): boolean {
  return Boolean(word?.endsWith(DOLLAR)) && text[at - 1] === DOLLAR && !escaped(text, at - 1)
}
/** `$'…'` decoded, its `$` taken off the word. Left unmarked: a glob that `$'…'` decodes stays unreadable. */
const ansiCStep: WordStep = (text, at, word, mark) => {
  const end = ansiQuoteEnd(text, at)
  const close = end < 0 ? text.length : end
  return { word: (word ?? '').slice(0, -1) + marking(ansiC(text.slice(at + 1, close)), false, mark), last: close }
}

/** One piece inside the QUOTE that is open at AT: an expansion of a double quote whole, else one character past its escape. */
function quotedPiece(text: string, at: number, quote: string, mark: boolean): WordRead {
  const end = quote === DOUBLE_QUOTE ? expansionEnd(text, at, true) : undefined
  if (end !== undefined) {
    const stop = end < 0 ? text.length : end + 1
    return { word: marking(text.slice(at, stop), false, mark), last: stop - 1 }
  }
  const isEscape = quote === DOUBLE_QUOTE && text[at] === BACKSLASH && at + 1 < text.length && DOUBLE_QUOTE_ESCAPES.includes(text.charAt(at + 1))
  const last = isEscape ? at + 1 : at
  return { word: marking(text.charAt(last), true, mark), last }
}
/** A quoted span to its closing quote, or to the end of the text when unclosed. */
const quotedStep: WordStep = (text, at, word, mark) => {
  const quote = text.charAt(at)
  let read = word ?? ''
  let i = at + 1
  // An index loop: a piece may be a whole expansion, and says where it stopped.
  while (i < text.length && text[i] !== quote) {
    const piece = quotedPiece(text, i, quote, mark)
    read += piece.word
    i = piece.last + 1
  }
  return { word: read, last: i }
}
const singleQuoteStep: WordStep = (text, at, word, mark) => (opensAnsiC(text, at, word) ? ansiCStep : quotedStep)(text, at, word, mark)

/** `${…}` whole and any other `$` for itself: the one expansion `looseWords` keeps in a word. */
const parameterStep: WordStep = (text, at, word, mark) => (text.startsWith(PARAMETER_OPEN, at) ? expansionStep : bareStep)(text, at, word, mark)

// The step each character that is no word break starts; any other is bare. LOOSE_STEPS are those of `looseWords`.
const LOOSE_STEPS: ReadonlyMap<string, WordStep> = new Map<string, WordStep>([
  [BACKSLASH, escapeStep], [DOLLAR, parameterStep], [SINGLE_QUOTE, singleQuoteStep], [DOUBLE_QUOTE, quotedStep],
])
const WORD_STEPS: ReadonlyMap<string, WordStep> = new Map<string, WordStep>([
  ...LOOSE_STEPS, [DOLLAR, expansionStep], [BACKQUOTE, expansionStep], ['<', expansionStep], ['>', expansionStep],
])

// A word that is the head of an assignment and nothing more, plain or appending: the `(` glued to it opens an array
// literal. Matches "a=" and "args+="; rejects "a=1", "=", "1a=" and "a-b=".
// https://regex101.com/?flavor=javascript&regex=%5E%5BA-Za-z_%5D%5Cw*%5C%2B%3F%3D%24&flags=gm&testString=a%3D%0Aargs%2B%3D%0Aa%3D1%0A%3D%0A1a%3D%0Aa-b%3D
const ARRAY_HEAD = /^[A-Za-z_]\w*\+?=$/
/**
 * How many parentheses of an array literal are open after the bare CH, DEPTH of them before it: `a=(1 (2) 3)`. One
 * opens where CH is glued to the head of an assignment, a WORD that is HEAD_LENGTH long and no more (`''(1 2)` is no
 * head: an empty word has no length a head has); inside it a blank parts two elements, not two words.
 */
function arrayDepth(ch: string, depth: number, word: string | undefined, headLength: number): number {
  const opens = headLength > 0 && word?.length === headLength
  if (ch === OPEN_PAREN && (depth || opens)) return depth + 1
  return ch === CLOSE_PAREN && depth ? depth - 1 : depth
}
// The head length of a word not asked yet, which is no word's length, and of one that can open no array literal.
const UNASKED_HEAD = 0
const NO_ARRAY_HEAD = -1
/**
 * How long WORD is at its first `=`, CH, when all before it is a name typed bare (BARE: nothing quoted so far);
 * NO_ARRAY_HEAD when it is not, UNASKED_HEAD while CH is no `=`.
 */
function arrayHead(ch: string, word: string, bare: number | undefined): number {
  if (ch !== EQUALS) return UNASKED_HEAD
  return bare === undefined && ARRAY_HEAD.test(word) ? word.length : NO_ARRAY_HEAD
}
/** A view of a text's words: the step each character starts, and the head length each word starts with. */
type WordView = { readonly steps: ReadonlyMap<string, WordStep>; readonly head: number }
// The words a shell makes, and those of `looseWords`, which opens no array literal: its words start as one that has no head.
const SHELL_VIEW: WordView = { steps: WORD_STEPS, head: UNASKED_HEAD }
const LOOSE_VIEW: WordView = { steps: LOOSE_STEPS, head: NO_ARRAY_HEAD }

/** WORD as `shellWords` gives it: a quoted one that reads like a redirection leads with QUOTED_START. */
function finishedWord(word: string, isBare: boolean): string {
  return !isBare && REDIRECT.test(word) ? QUOTED_START + word : word
}

/** With MARK, a quoted or escaped glob, brace or tilde keeps a QUOTED_CHAR before it; nothing but the write-target reader asks. */
export function shellWords(text: string, mark = false): string[] {
  return guardedRead(text, () => wordsOf(text, mark, SHELL_VIEW), () => [UNREAD])
}
/**
 * TEXT's words with every blank outside a quote or a `${…}` parting two, inside a substitution or an array literal
 * too: for a reader that asks whether any word names the engine or one of its actions, never which word is the
 * command. Kept whole, `eval $(echo python3 board.py /r approve accept)` and `a=(python3 board.py /r approve accept);
 * "${a[@]}"` show such a reader one word that names neither, and a shell runs the engine on both.
 */
export function looseWords(text: string, mark = false): string[] {
  return guardedRead(text, () => wordsOf(text, mark, LOOSE_VIEW), () => [UNREAD])
}
function wordsOf(text: string, mark: boolean, view: WordView): string[] {
  return typedWords(text, mark, view).map(({ word, isBare }) => finishedWord(word, isBare))
}
/** A word as read, whether its first character was typed bare, and how many of its characters were before its first quote or escape. */
interface TypedWord {
  readonly word: string
  readonly isBare: boolean
  readonly bare: number
}
/** Whether the word that starts at AT starts bare: with no quote, escape or `$'`. */
const startsBare = (folded: string, at: number): boolean =>
  !WORD_QUOTES.includes(folded.charAt(at)) && !(folded.charAt(at) === DOLLAR && folded[at + 1] === SINGLE_QUOTE)
/**
 * How many characters WORD holds before the quote or escape typed at AT; undefined where none is typed there. The `$`
 * of `$'…'` is typed before the quote and is no character of the word.
 */
function bareBefore(folded: string, at: number, word: string | undefined): number | undefined {
  const ch = folded.charAt(at)
  if (!WORD_QUOTES.includes(ch)) return undefined
  const isAnsiC = ch === SINGLE_QUOTE && opensAnsiC(folded, at, word)
  return (word ?? '').length - (isAnsiC ? 1 : 0)
}
function typedWords(text: string, mark: boolean, view = SHELL_VIEW): TypedWord[] {
  const folded = fold(text)
  const words: TypedWord[] = []
  let word: string | undefined
  let isBare = true
  let bare: number | undefined
  // An array literal, `name=( … )`, is one word, as both shells read it: split at its blanks, `a=(1 2) rm x` read `2)`
  // as its command. `headLength` is how long the word was at its first `=` when all before it was a name typed bare,
  // asked once a word so that a run of `=` costs no more; `depth` counts the literal's open parentheses.
  let headLength = view.head
  let depth = 0
  // An index loop: a step may take many characters (a quote, an expansion), and says where it stopped.
  let at = 0
  while (at < folded.length) {
    const ch = folded.charAt(at)
    let last = at
    if (WORD_BREAK.test(ch) && !depth) {
      if (word !== undefined) words.push({ word, isBare, bare: bare ?? word.length })
      word = undefined
      bare = undefined
      headLength = view.head
    } else {
      if (word === undefined) isBare = startsBare(folded, at)
      bare ??= bareBefore(folded, at, word)
      depth = arrayDepth(ch, depth, word, headLength)
      const read = (view.steps.get(ch) ?? bareStep)(folded, at, word, mark)
      word = read.word
      last = read.last
      headLength ||= arrayHead(ch, word, bare)
    }
    at = last + 1
  }
  if (word !== undefined) words.push({ word, isBare, bare: bare ?? word.length })
  return words
}

// The head of an assignment, plain or appending: "x=1" and "args+=(a)"; rejects "=1", "a-b=1" and "x".
// https://regex101.com/?flavor=javascript&regex=%5E%5BA-Za-z_%5D%5Cw*%5C%2B%3F%3D&flags=gm&testString=x%3D1%0Aargs%2B%3D(a)%0A%3D1%0Aa-b%3D1%0Ax
const ASSIGNMENT_HEAD = /^[A-Za-z_]\w*\+?=/
/**
 * Whether a word that leads TEXT reads as an assignment once its quotes are off, though it was typed with a quote or an
 * escape in its name or before its `=`: `"x=$s"`, `x\=1`, `a=1 'x+=1' b`. Bash takes such a word for the command's name
 * and runs it, and a reader of the unquoted words skips it as an assignment. The words after the command are its
 * arguments, quoted as they like (`env "X=1" make`). What cannot be read counts as one.
 */
export function leadsWithQuotedAssignment(text: string): boolean {
  return guardedRead(text, () => quotedLead(typedWords(text, false)), () => true)
}
function quotedLead(words: readonly TypedWord[]): boolean {
  // An index loop: a redirection's target may be the word after its operator, which is skipped with it.
  for (let i = 0; i < words.length; i++) {
    const { word, isBare, bare } = words[i]!
    const head = ASSIGNMENT_HEAD.exec(word)?.[0]
    const operator = head === undefined && isBare ? REDIRECT.exec(word)?.[0] : undefined
    if (head !== undefined && bare < head.length) return true
    if (head === undefined && operator === undefined) return false
    if (operator?.length === word.length) i++
  }
  return false
}

/** Splits a shell command line into individual statements on unquoted `&&`, `||`, `|`, `;`, `&`, and `\n`, skipping heredoc bodies and comments. */
export const splitShellSegments = (command: string): string[] => scanShell(command).map(s => s.text)

export type ParsedBoardCall = {
  dir: string
  action: string
  /** The member the call names, as board.py reads it (`namedIn`). */
  subarg?: string
  /** The run folder as the member typed it, quotes and all: what tells a quoted name from one the shell expands. */
  typedDir: string
  /** The remainder of the matched board.py segment starting at `<action>` after `<dir>`. */
  rest: string
  /** True when this segment's stdout goes to a pipe or is redirected (not `2>` or `2>&1`). */
  piped: boolean
}

// Per board action that takes flags before its name: the words board.py takes out before it reads who is named, one that
// ends in `=` or `--` by its start (commands.py `main`, posts.py `question_flags`). Any other action names its first word.
const QUESTION_FLAGS: readonly string[] = ['--ask', '--no-ask', '--re=']
const FLAGS_BEFORE_NAME: ReadonlyMap<string, readonly string[]> = new Map([
  ['ready', ['--']], ['read', ['--']], ['show', ['--json']], ['verdict', ['--re=']], ['revise', QUESTION_FLAGS],
  ['post', [...QUESTION_FLAGS, '--handback', '--brief=', '--needs=', '--slice=']],
])
const isPrefix = (flag: string): boolean => flag === '--' || flag.endsWith('=')
// A member's name as a word of its own, its @s taken off. Matches "parser" and "@Release-2" → "Release-2"; rejects "--ask", "$M", "a b".
// https://regex101.com/?flavor=javascript&regex=%5E%40*%28%5Cw%5B%5Cw-%5D*%29%24&flags=gm&testString=parser%0A%40Release-2%0A--ask%0A%24M%0Aa%20b
const NAME_WORD = /^@*(\w[\w-]*)$/
// What the shell may still split into several words. Matches "--re=$N", "--re=`x`"; rejects "--uncovered=[]".
// https://regex101.com/?flavor=javascript&regex=%5B%24%60%5D&flags=g&testString=--re%3D%24N%0A--re%3D%60x%60%0A--uncovered%3D%5B%5D
const MAY_SPLIT = /[$`]/
/**
 * The member board.py takes a call of ACTION with ARGS to name (tests/parity.json `board_names`), or undefined when none
 * can be read. A flag before the name that holds an expansion hides it: `--re=$X` may bring a name of its own. Quoting is
 * gone from ARGS, so a quoted `$` counts too.
 */
export function namedIn(action: string, args: readonly string[]): string | undefined {
  const flags = FLAGS_BEFORE_NAME.get(action) ?? []
  const at = args.findIndex(word => !flags.some(flag => isPrefix(flag) ? word.startsWith(flag) : word === flag))
  if (at < 0 || args.slice(0, at).some(word => MAY_SPLIT.test(word) || word.includes(UNREAD))) return undefined
  return NAME_WORD.exec(args[at]!)?.[1]?.toLowerCase()
}

/** Parses every board.py invocation in a possibly multi-command shell line. */
export function boardCalls(command: string): ParsedBoardCall[] {
  const results: ParsedBoardCall[] = []
  for (const { text, piped, arm } of scanShell(command)) {
    // `env`, `nohup`, `if` and their like stand before the call without changing what it is, nor does a subshell's `)`.
    const segment = closesAfter(unwrap({ text, arm }).text).text.trimEnd()
    const match = BOARD_CALL.exec(segment)
    if (!match) continue
    const words = looseWords(segment)
    const first = words.findIndex(word => !/^[A-Za-z_]\w*=/.test(word))
    if (first >= 0 && PYTHON.test(words[first]!.replace(/^.*\//, '')) &&
        pythonRuns(words.slice(first + 1), 'board.py', '', true) !== 'script') continue
    // The run folder and the action are read as the shell hands them to python: one decoder for every quoting. The word
    // is kept as typed beside the folder it decodes to, so a quoted `[work]` is a name and a bare one is a glob.
    const notDoubled = match[2] === undefined ? match[3] ?? '' : `'${match[2]}'`
    const typedDir = match[1] === undefined ? notDoubled : `"${match[1]}"`
    const dir = (shellWords(typedDir)[0] ?? '').replace(TRAILING_SLASHES, '')
    const action = (match[4] ?? match[5] ?? match[6])!
    // From the action's name on, without a quote that closed it.
    const rest = action + segment.slice(match[0].length)
    const subarg = namedIn(action, withoutRedirects(looseWords(rest)).words.slice(1))
    results.push({ dir, typedDir, action, subarg, rest, piped })
  }
  return results
}

// verify.py's words before its action: the script, the run folder, the project folder.
const VERIFY_LEAD = 3

// Commands that always exit 0: what follows them after `||` never runs.
const NEVER_FAILS: ReadonlySet<string> = new Set(['true', ':'])

/**
 * The statements a command line ran, each as its plain text (a substitution masked), then the statements of its
 * substitutions at any depth, read by the same rule: `$(…)` and backticks, never quoted text. A statement before `;`, `|`
 * or `&&` ran whether or not it succeeded, and a call that ran is what a turn's record counts: dropping it would log a
 * turn that changed the board as one that did nothing. One right after `||` runs when the one before failed, which
 * the line's own success cannot rule out (`false || accept` succeeds by running it): it counts, unless the one before
 * is `true` or `:`, which never fail, so the shell provably skips it. shortcut: a group or a compound
 * (`{ a; b; }`, `if …; then …; fi`) is read as flat statements; read the groups if a turn's record ever needs it.
 */
export function ranStatements(command: string): string[] {
  const statements = scanShell(command)
  return statements.flatMap((s, at) => {
    const before = statements[at - 1]
    const isSkipped = before?.next === '||' && NEVER_FAILS.has(shellWords(before.plain ?? before.text).join(' '))
    return isSkipped ? [] : [s.plain ?? s.text, ...(s.inner ?? []).flatMap(ranStatements)]
  })
}

/** The action of a statement that runs verify.py: the first word after the run and project folders that is no option. */
function verifyAction(text: string): string[] {
  const words = looseWords(unwrap(text).text)
  // The word python or the shell runs, never an assignment before it that names the script too.
  const at = scriptIndex(words, 'verify.py', text)
  const action = at < 0 ? undefined : withoutRedirects(words).words.slice(at + VERIFY_LEAD).find(word => !word.startsWith('-'))
  return action ? [action] : []
}

// What a turn records for the board's `goals` when it only lists them.
const GOALS_READ = 'goals-read'
/** CALL as a coordinator turn records it. `goals` changes something only with an `ID=LABEL`, `done=` or `open=` (tests/parity.json `goals_calls`). */
export const boardTurnCall = ({ action, rest }: Pick<ParsedBoardCall, 'action' | 'rest'>): string =>
  `board ${action === 'goals' && !rest.includes('=') ? GOALS_READ : action}`

/** The board and verify actions a successful shell line ran, named as a coordinator turn records them (`board read`, `verify accept`). Only a statement
 * that runs the script counts, by the rule of `ranStatements`; one that reads or copies it does not. */
export function turnCalls(command: string): string[] {
  return ranStatements(command).flatMap(text => [...boardCalls(text).map(boardTurnCall), ...verifyAction(text).map(action => `verify ${action}`)])
}

/** The commands inside a command's substitutions, at any depth: what `R=$(…)` runs and keeps out of the tool result. */
export function substitutions(command: string): string[] {
  return scanShell(command).flatMap(s => s.inner ?? []).flatMap(body => [body, ...substitutions(body)])
}

// The git commands that make a commit. `stash`, `reset`, `checkout` and their like make none.
export const COMMITTING = ['commit', 'commit-tree', 'merge', 'cherry-pick', 'revert', 'am', 'rebase', 'pull', 'filter-branch', 'subtree', 'fast-import', 'quiltimport']
// Per git command that may make none: its options that take a value, read with it so a value is never read as an
// option (`-X ignore-space-change` holds no -n): short ones (`-Xours`, `-X ours`), short ones whose value is only
// ever attached (`-S`, `-Skey`), and long ones (`--strategy=ours`, `--strategy ours`). `stops`: the long options that
// make it make none whatever else is given (git refuses them beside another action).
type GitOptions = { short: string; attached: string; long: string[]; stops: string[] }
const PICK: GitOptions = { short: 'mX', attached: 'S', long: ['mainline', 'strategy', 'strategy-option', 'cleanup', 'empty'], stops: ['abort', 'quit'] }
const GIT_OPTIONS: Record<string, GitOptions> = {
  merge: { short: 'sXmF', attached: 'S', long: ['strategy', 'strategy-option', 'message', 'file', 'into-name', 'cleanup'], stops: ['abort', 'quit'] },
  'cherry-pick': PICK,
  revert: PICK,
  am: { short: 'pC', attached: 'S', long: ['directory', 'exclude', 'include', 'patch-format', 'resolvemsg', 'whitespace', 'quoted-cr', 'empty'],
    stops: ['abort', 'quit', 'show-current-patch'] },
  rebase: { short: 'sXxC', attached: 'Sr', long: ['onto', 'strategy', 'strategy-option', 'exec', 'whitespace', 'empty', 'trailer'],
    stops: ['abort', 'quit', 'show-current-patch', 'edit-todo'] },
}
// What a merge names when it merges the checkout into itself: nothing to commit and no branch to move.
const SELF_REFS: readonly string[] = ['HEAD', '@']
/**
 * Whether `git <sub> <args…>` makes a commit: some options make these make none (`merge --abort`, `cherry-pick -n`).
 * Options are read in order, as git reads them: the last of `--no-commit` and `--commit` wins, and of `--ff-only`
 * and `--ff`. A long option git takes shortened (`--comm`) counts as the one it stands for when that makes a commit;
 * only the full spelling makes none. A fast-forward of another name makes no commit either but moves the shared
 * branch, which the shared-checkout guard also refuses; only `merge --ff-only HEAD` (or `@`) is neither. `pull` always
 * counts, `--ff-only` too: it fetches and moves HEAD in a shared checkout.
 */
export function makesCommit(sub: string, args: readonly string[]): boolean {
  const options = GIT_OPTIONS[sub]
  if (!options) return COMMITTING.includes(sub)
  const isPick = sub === 'cherry-pick' || sub === 'revert'
  let stops = false
  let noCommit = false
  let squash = false
  let ffOnly = false
  let noFf = false
  // The words that are no option and no option's value: what a merge merges.
  const operands: string[] = []
  for (let i = 0; i < args.length; i++) {
    const arg = args[i]!
    if (arg === '--') {
      operands.push(...args.slice(i + 1))
      break
    }
    if (arg.startsWith('--')) {
      const [, name = '', value] = /^--([^=]*)(?:=([\s\S]*))?$/.exec(arg) ?? []
      if (name && options.long.some(long => long.startsWith(name))) {
        if (value === undefined) i++
        continue
      }
      if (options.stops.includes(name)) stops = true
      let base = name
      let negated = false
      while (base.startsWith('no-')) {
        base = base.slice(3)
        negated = !negated
      }
      if (base.length > 1 && 'commit'.startsWith(base)) noCommit = arg === '--no-commit'
      // A squash merge leaves its result staged and commits nothing; the last of the two given holds.
      if (base.length > 1 && 'squash'.startsWith(base)) squash = !negated
      if (base.length > 1 && 'ff-only'.startsWith(base)) ffOnly = arg === '--ff-only'
      if (base === 'ff') noFf = negated
      if (arg === '--ff-only') noFf = false
    } else if (arg.startsWith('-')) {
      for (let j = 1; j < arg.length; j++) {
        const option = arg[j]!
        if (options.attached.includes(option)) break
        if (options.short.includes(option)) {
          if (j === arg.length - 1) i++
          break
        }
        if (option === 'n' && isPick) noCommit = true
      }
    } else operands.push(arg)
  }
  if (stops) return false
  // `merge --ff-only HEAD` finds nothing to do. Any other name could fast-forward the shared branch, which stays refused.
  if (sub === 'merge' && ffOnly && operands.length && operands.every(operand => SELF_REFS.includes(operand))) return false
  // `--no-commit` stops a merge before its commit, but one that can fast-forward still moves the branch: only `--no-ff`
  // (no fast-forward, no commit) or a merge of the checkout itself makes none.
  const moves = !noFf && !(operands.length > 0 && operands.every(operand => SELF_REFS.includes(operand)))
  return !((noCommit && (isPick || (sub === 'merge' && !moves))) || (squash && sub === 'merge'))
}
/** A command line that names git and a command that commits: refused where the guard cannot read the command. */
export const NAMES_COMMIT = new RegExp(`\\bgit\\b[\\s\\S]*\\b(?:${COMMITTING.join('|')})\\b|\\bgit-(?:${COMMITTING.join('|')})\\b`)
// The git commands that make no commit and that no alias can stand for: git never lets an alias hide one.
export const GIT_BUILTINS = new Set(['add', 'annotate', 'apply', 'archive', 'bisect', 'blame', 'branch', 'bugreport', 'bundle', 'cat-file',
  'check-attr', 'check-ignore', 'check-mailmap', 'check-ref-format', 'checkout', 'checkout-index', 'cherry', 'clean', 'clone', 'column',
  'config', 'count-objects', 'describe', 'diff', 'diff-files', 'diff-index', 'diff-tree', 'difftool', 'fetch', 'for-each-ref',
  'format-patch', 'fsck', 'gc', 'grep', 'hash-object', 'help', 'init', 'log', 'ls-files', 'ls-remote', 'ls-tree', 'maintenance',
  'merge-base', 'merge-file', 'merge-tree', 'mergetool', 'mv', 'name-rev', 'notes', 'prune', 'push', 'range-diff', 'read-tree', 'reflog',
  'remote', 'repack', 'replace', 'rerere', 'reset', 'restore', 'rev-list', 'rev-parse', 'rm', 'shortlog', 'show', 'show-branch',
  'show-ref', 'sparse-checkout', 'stash', 'status', 'submodule', 'switch', 'symbolic-ref', 'tag', 'update-index', 'update-ref',
  'var', 'verify-commit', 'verify-tag', 'version', 'whatchanged', 'worktree', 'write-tree'])

/**
 * A command's text without the `)`s that close a subshell opened before it, and how many there are: `git commit)` is
 * `git commit` and one close. Quoted and escaped parentheses, and pairs such as `a=(1 2)`, stay.
 */
export function closesAfter(text: string): { text: string; closes: number } {
  return guardedRead(text, () => closing(text), () => ({ text: UNREAD, closes: 0 }))
}
// What may open a redirect glued to a subshell's `)`: `>`, `<`, `&>`, a descriptor's digits, `{fd}>`.
const REDIRECT_OPENERS = '<>&{0123456789'
/** Whether NEXT, the character after a `)` taken off, opens a redirect that would join the word before that `)`. */
const gluesAfter = (next: string | undefined): boolean => next !== undefined && REDIRECT_OPENERS.includes(next)
function closing(text: string): { text: string; closes: number } {
  let kept = ''
  let depth = 0
  let closes = 0
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!
    if (ch === '\\') {
      kept += text.slice(i, i + 2)
      i++
    } else if (ch === '$' && text[i + 1] === '{') {
      const end = braceEnd(text, i + 2)
      const stop = end < 0 ? text.length : end + 1
      kept += text.slice(i, stop)
      i = stop - 1
    } else if (ch === "'") {
      const end = text[i - 1] === '$' && !escaped(text, i - 1) ? ansiQuoteEnd(text, i) : text.indexOf("'", i + 1)
      const stop = end < 0 ? text.length : end + 1
      kept += text.slice(i, stop)
      i = stop - 1
    } else if (ch === '"') {
      const end = quoteEnd(text, i)
      const stop = end < 0 ? text.length : end + 1
      kept += text.slice(i, stop)
      i = stop - 1
    } else if (ch === '(') {
      depth++
      kept += ch
    } else if (ch === ')') {
      if (depth > 0) {
        depth--
        kept += ch
      } else {
        closes++
        // The `)` ended a word: a redirect glued to it is a word of its own, `(rm a)>log` removes `a`, not `a>log`.
        if (gluesAfter(text[i + 1])) kept += ' '
      }
    } else kept += ch
  }
  return { text: kept, closes }
}

/** A command's words without its redirections and their targets; what a here-string (`<<< text`) feeds it is `fed`. */
export function withoutRedirects(words: readonly string[]): { words: string[]; fed?: string } {
  const kept: string[] = []
  let fed: string | undefined
  for (let i = 0; i < words.length; i++) {
    // A word marked as quoted from its start is an argument, a `-c` program that begins with a redirection among
    // them. The longer operators come first: `>>` read as `>` would leave its second character as the target.
    if (words[i]!.startsWith(QUOTED_START)) {
      kept.push(words[i]!.slice(1))
      continue
    }
    const operator = REDIRECT.exec(words[i]!)
    if (!operator) {
      kept.push(words[i]!)
      continue
    }
    const target = words[i]!.length > operator[0].length ? words[i]!.slice(operator[0].length) : words[++i]?.replace(QUOTED_START, '')
    // Only what feeds its input, descriptor 0, is a program it may read.
    if (operator[2] === '<<<' && (operator[1] === '' || Number(operator[1]) === 0)) fed = target ?? ''
  }
  return fed === undefined ? { words: kept } : { words: kept, fed }
}

// The shells that run a `-c` script, a script file or their input: sh, bash, rbash, dash, ash, ksh, mksh, pdksh, lksh,
// oksh, zsh, yash, posh, csh, tcsh, fish. Rejects "ssh", "push" and "finish".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Ar%3Fba%7Cd%3Fa%7C%28%3F%3Amk%7Cpdk%7Clk%7Cok%7Ck%29%7Cz%7Cya%7Cpo%7Ct%3Fc%7Cfi%29%3Fsh%24&flags=gm&testString=sh%0Abash%0Arbash%0Adash%0Aash%0Aksh%0Amksh%0Azsh%0Ayash%0Atcsh%0Acsh%0Afish%0Assh%0Apush%0Afinish
export const SHELLS = /^(?:r?ba|d?a|(?:mk|pdk|lk|ok|k)|z|ya|po|t?c|fi)?sh$/
/** The script `su`'s words after its name hand to a shell (`-c x`, `-lc x`, `--command=x`), or undefined. */
export function suCommand(args: readonly string[]): string | undefined {
  for (let i = 0; i < args.length; i++) {
    const word = args[i]!
    if (word === '--') return undefined
    if (word.startsWith('--command=')) return word.slice('--command='.length)
    if (word === '--command' || /^-[a-z]*c$/.test(word)) return args[i + 1] ?? ''
  }
  return undefined
}
export const MAN = 'man'
// The variables man takes its pager from, set before it: "MANPAGER=x" → ("x"), "PAGER=x" → ("x"); rejects "GIT_PAGER=x".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3AMAN%29%3FPAGER%3D%28%5B%5Cs%5CS%5D%2A%29%24&flags=gm&testString=MANPAGER%3Dx%0APAGER%3Dx%0AGIT_PAGER%3Dx
// man's pager variable named anywhere: "export MANPAGER=x" and "PAGER"; rejects "GIT_PAGER" and "PAGERS".
const PAGER_NAME = /(?<!\w)(?:MAN)?PAGER(?!\w)/
const PAGER_VARIABLE = /^(?:MAN)?PAGER=([\s\S]*)$/
// man's pager option, alone or last in a cluster, with what is attached: "-P" → (""), "-aPless" → ("less"), "--pager=x" → ("x"); rejects "-p" and "--pager-x".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BA-Za-z%5D%2A%3FP%7C--pager%28%3F%3A%3D%7C%24%29%29%28%5B%5Cs%5CS%5D%2A%29%24&flags=gm&testString=-P%0A-aPless%0A--pager%3Dx%0A-p%0A--pager-x
const PAGER_OPTION = /^(?:-[A-Za-z]*?P|--pager(?:=|$))([\s\S]*)$/
/** The commands a `man` statement's WORDS give as its pager, each of which man hands to `sh -c`: `-P x`, `--pager=x`, `MANPAGER=x`. */
export function manPagers(words: readonly string[]): string[] {
  return words.flatMap((word, k) => {
    const option = PAGER_OPTION.exec(word)
    const script = option ? option[1] || words[k + 1] : PAGER_VARIABLE.exec(word)?.[1]
    return script ? [script] : []
  })
}
// The options that carry a shell's own inline script: fish takes one on -C/--init-command as well as on -c/--command,
// and every other shell in SHELLS reads its script from -c alone. A name under no key reads its script on an option
// this cannot name, so its words are unread rather than a script file (`fish -C 'rm x'` read as a file nothing opens).
const POSIX_CODE: readonly string[] = ['-c']
const SHELL_CODE: ReadonlyMap<string, readonly string[]> = new Map<string, readonly string[]>([
  ['fish', ['-c', '-C', '--command', '--init-command']],
  ...['sh', 'bash', 'rbash', 'dash', 'ash', 'ksh', 'mksh', 'pdksh', 'lksh', 'oksh', 'zsh', 'yash', 'posh', 'csh', 'tcsh']
    .map((name): [string, readonly string[]] => [name, POSIX_CODE]),
])
// The shells whose `-o` always takes the next word (`bash -oe pipefail`); any other also reads the rest of its own (`zsh -opipefail`).
const NEXT_WORD_OPTIONS: ReadonlySet<string> = new Set(['sh', 'bash', 'rbash', 'dash', 'ash'])
const OPTION_WORD = /^[-+]./
// The long options of a shell, bash's and zsh's, whose value is the next word.
const SHELL_LONG_VALUED: ReadonlySet<string> = new Set(['--rcfile', '--init-file', '--emulate'])
// A script file that is the shell's own input: "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"; rejects "/dev/fd/3" and "x.sh".
// https://regex101.com/?flavor=javascript&regex=%5E%2Fdev%2F%28%3F%3Astdin%7Cfd%2F0%29%24%7C%5E%2Fproc%2Fself%2Ffd%2F0%24&flags=gm&testString=%2Fdev%2Fstdin%0A%2Fdev%2Ffd%2F0%0A%2Fproc%2Fself%2Ffd%2F0%0A%2Fdev%2Ffd%2F3%0Ax.sh
export const INPUT_PATH = /^\/dev\/(?:stdin|fd\/0)$|^\/proc\/self\/fd\/0$/
// Any other open descriptor, whose text no word shows: "/dev/fd/3", "/proc/self/fd/63"; rejects "/dev/fd" and "/dev/null".
// https://regex101.com/?flavor=javascript&regex=%5E%2F%28%3F%3Adev%7Cproc%2Fself%29%2Ffd%2F%5Cd%2B%24&flags=gm&testString=%2Fdev%2Ffd%2F3%0A%2Fproc%2Fself%2Ffd%2F63%0A%2Fdev%2Ffd%0A%2Fdev%2Fnull
const DESCRIPTOR_PATH = /^\/(?:dev|proc\/self)\/fd\/\d+$/
// A word that opens a process substitution read as a file: "<(echo" and zsh's "=(echo"; rejects "<" and "a=(b)".
// https://regex101.com/?flavor=javascript&regex=%5E%5B%3C%3D%5D%5C%28&flags=gm&testString=%3C%28echo%0A%3D%28echo%0A%3C%0Aa%3D%28b%29
const SUBSTITUTED_FILE = /^[<=]\(/
/**
 * WORDS with each one that names a text made when the line runs, `<(…)` or an open descriptor, read as UNREAD: the
 * script a shell or an interpreter takes from there is spelled nowhere. Asked before `withoutRedirects`, which would
 * take `<(…` for a redirection.
 */
export function unseenFiles(words: readonly string[]): string[] {
  return words.map(word => SUBSTITUTED_FILE.test(word) || (DESCRIPTOR_PATH.test(word) && !INPUT_PATH.test(word)) ? UNREAD : word)
}
/**
 * What a shell's words after its name run: the program its own script option gives (`code`, with the operands after
 * it, which the program may run as `$1`), a script file (UNREAD for one `unseenFiles` marks), or its input (`stdin`).
 * `-o`, `-O` and `--rcfile` take a value, so `bash -o pipefail` still reads its input; a c in a value is no -c. No
 * option's name starts with a dash, so an `-o` before an option word has its value in its own (`zsh -opipefail -c x`).
 * SHELL, the name `SHELLS` matched, decides which option carries the script (`SHELL_CODE`); one it does not know reads
 * it from nowhere this can see.
 */
export function shellLaunch(args: readonly string[], shell = 'sh'): { code?: string; operands: string[]; file?: string; stdin: boolean; fed?: string } {
  const { words, fed } = withoutRedirects(unseenFiles(args))
  const codeOptions = SHELL_CODE.get(shell)
  if (codeOptions === undefined) return { code: UNREAD, operands: [], stdin: false, ...(fed === undefined ? {} : { fed }) }
  let i = 0
  let isCode = false
  let attached: string | undefined
  let isStdin = false
  for (; i < words.length; i++) {
    const word = words[i]!
    if (word === '--' || word === '-') {
      i++
      break
    }
    if (!OPTION_WORD.test(word)) break
    if (word.startsWith('--')) {
      const equals = word.indexOf('=')
      const named = equals < 0 ? word : word.slice(0, equals)
      if (codeOptions.includes(named)) {
        isCode = true
        if (equals >= 0) attached = word.slice(equals + 1)
      } else if (equals < 0 && SHELL_LONG_VALUED.has(named)) i++
      continue
    }
    for (const [at, option] of [...word.slice(1)].entries()) {
      const isLast = at === word.length - 2
      const takesNext = !OPTION_WORD.test(words[i + 1] ?? '')
      if (codeOptions.includes(`-${option}`) && word.startsWith('-')) isCode = true
      else if (option === 's') isStdin = true
      else if (option === 'o' && !isLast && !(NEXT_WORD_OPTIONS.has(shell) && takesNext)) break
      // zsh's `-O` takes no value, and one before an option word none either.
      else if ((option === 'o' || (option === 'O' && NEXT_WORD_OPTIONS.has(shell))) && takesNext) i++
    }
  }
  const operands = words.slice(i)
  const extra = fed === undefined ? {} : { fed }
  // A long option that carries its script (`--command=x`) takes no operand after it.
  if (isCode) return attached === undefined
    ? { code: operands[0] ?? '', operands: operands.slice(1), stdin: false, ...extra }
    : { code: attached, operands, stdin: false, ...extra }
  return isStdin || !operands.length || INPUT_PATH.test(operands[0]!) ? { operands, stdin: true, ...extra } : { operands, file: operands[0], stdin: false, ...extra }
}

// Commands that only print their words: what follows `echo` is text, not a program, unless the script redefines it.
export const PRINTERS: readonly string[] = ['echo', 'printf']
// A script that gives echo or printf another meaning (an alias, a function), so that its words may run something;
// or that turns the builtin off or points the name elsewhere (`enable -n`, zsh's `disable`, `hash -p`, zsh's
// `functions[echo]=`, `BASH_ALIASES[echo]=`, or a STARTUP_ENV file). The name itself is not
// required after those, as the shell may build it (`enable -n "ec"ho`): an over-read only reads the printed words again.
// Matches "alias echo='sh -c'", "function echo { :; }", "echo() { sh; }", "enable -n echo" and "functions[echo]=x";
// rejects "echo hello world", "printf '%s' alias" and "git hash-object x".
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Aalias%7Cfunction%29%5Cb%5B%5E%5Cn%3B%26%7C%5D%2A%5Cb%28%3F%3Aecho%7Cprintf%29%5Cb%7C%5Cb%28%3F%3Aecho%7Cprintf%29%5Cs%2A%5C%28%5Cs%2A%5C%29%7C%28%3F%3A%5E%7C%5B%5E%5Cw-%5D%29%28%3F%3Aenable%7Cdisable%7Chash%7Cfunctions%7Caliases%7CBASH_ALIASES%7Cautoload%29%28%3F%21%5B%5Cw-%5D%29&flags=gm&testString=alias%20echo%3D%27sh%20-c%27%0Afunction%20echo%20%7B%20%3A%3B%20%7D%0Aecho%28%29%20%7B%20sh%3B%20%7D%0Aenable%20-n%20echo%0Afunctions%5Becho%5D%3Dx%0Aecho%20hello%20world%0Aprintf%20%27%25s%27%20alias%0Agit%20hash-object%20x
const REDEFINES_PRINTER = /\b(?:alias|function)\b[^\n;&|]*\b(?:echo|printf)\b|\b(?:echo|printf)\s*\(\s*\)|(?:^|[^\w-])(?:enable|disable|hash|functions|aliases|BASH_ALIASES|autoload)(?![\w-])/
// A `BASH_ENV` or `ENV` file, which a shell started after it reads before its first command: it may define or set anything.
// Matches "BASH_ENV=d bash" and "ENV=x sh"; rejects "MY_ENV=1".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%5E%5Cw%5D%29%28%3F%3ABASH_%29%3FENV%3D&flags=gm&testString=BASH_ENV%3Dd%20bash%0AENV%3Dx%20sh%0AMY_ENV%3D1
export const STARTUP_ENV = /(?:^|[^\w])(?:BASH_)?ENV=/
// A script that sources another file (`source x`, `. x`), which may define echo or printf where nothing here shows it:
// the word anywhere a word starts, so a wrapper (`builtin source`, `command .`) or a quote (`eval '. x'`) hides none.
// Matches "source defs.sh", "x; . ./defs.sh", "then . defs", "builtin source d" and "eval '. d'"; rejects "./run.sh",
// "../x", "echo a. b" and "echo sourced". Over-reads "echo a . b": its words are only read again.
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%5E%5Cw.%2F-%5D%29%28%3F%3Asource%7C%5C.%29%5Cs&flags=gm&testString=source%20defs.sh%0Ax%3B%20.%20.%2Fdefs.sh%0Athen%20.%20defs%0Abuiltin%20source%20d%0Aeval%20%27.%20d%27%0A.%2Frun.sh%0A..%2Fx%0Aecho%20a.%20b%0Aecho%20sourced
export const SOURCES_FILE = /(?:^|[^\w./-])(?:source|\.)\s/
/** Whether a script may make echo or printf run what they print: it redefines or replaces them, or sources a file. */
export function printersMayRun(script: string): boolean {
  return REDEFINES_PRINTER.test(script) || STARTUP_ENV.test(script) || SOURCES_FILE.test(script)
}
// How deep scriptsRun reads scripts inside scripts.
const SCRIPT_DEPTH = 7
// How much script text scriptsRun reads, every eval suffix counted, before it stops: 800 evals took seconds, and a
// guard the host times out lets the call through.
const SCRIPT_BUDGET = 1_000_000
/**
 * Every script a command line runs, itself first: its substitutions, and what it hands to `sh -c`, a here-string
 * shell, `eval`, `watch` or `env -S`, at any depth. Each script is listed once: every `eval` word hands on the words
 * after it, so `eval eval … eval x` names the same suffixes again and again, and listing each per path grew as the
 * words to the power of the depth (thirty evals: seconds, then a stack overflow that let the guards' call through).
 * Past SCRIPT_BUDGET characters, or with a script deeper than SCRIPT_DEPTH, the list ends in UNREAD, a script that stands for whatever was left unread: every
 * guard refuses a command whose list holds it.
 */
export function scriptsRun(command: string): string[] {
  return guardedRead(command, () => listScripts(command), () => [UNREAD])
}
function listScripts(command: string): string[] {
  const found: string[] = []
  // The shallowest depth each script was read at: one met again shallower is read again, deeper as before it is not.
  const readAt = new Map<string, number>()
  let budget = SCRIPT_BUDGET
  // Read off the whole line as well as each script: `BASH_ENV=defs bash -c 'echo …'` rebinds echo where the inner
  // script shows nothing.
  const isLineRebinding = printersMayRun(command)
  // The scripts past the depth read: one that is met nowhere shallower is left unread, and the list says so.
  const tooDeep = new Set<string>()
  // A man whose pager the line sets apart from it (`export MANPAGER=x; man ls`): the command it runs is no word of its own.
  let isPagerApart = false
  const walk = (script: string, depth: number): void => {
    budget -= script.length
    if (budget < 0) return
    if (depth > SCRIPT_DEPTH) {
      tooDeep.add(script)
      return
    }
    const seen = readAt.get(script)
    if (seen !== undefined && seen <= depth) return
    if (seen === undefined) found.push(script)
    readAt.set(script, depth)
    const printersAreOwn = !isLineRebinding && !printersMayRun(script)
    for (const statement of scanShell(script)) {
      // Spent: what is left is UNREAD, so no suffix is built only to be dropped.
      if (budget < 0) return
      for (const body of statement.inner ?? []) walk(body, depth + 1)
      // Without the `)` that ends a subshell: `(sh) <<EOF` runs `sh`, and the script of `(bash -c 'rm a')` is `rm a`.
      const words = shellWords(closesAfter(unwrap(statement).text).text)
      // A printer's own words are text: a `sh` or `eval` among them is printed, not run. Its substitutions were walked above.
      if (printersAreOwn && PRINTERS.includes(words.find(word => !/^[A-Za-z_]\w*=/.test(word)) ?? '')) continue
      words.forEach((word, k) => {
        if (budget < 0) return
        const name = word.replace(/^.*\//, '')
        const isShell = SHELLS.test(name)
        const isMan = name === MAN && isCommandAt(words, k)
        if (!isShell && !isMan && name !== 'eval' && name !== 'watch' && name !== 'flock' && name !== 'su') return
        // The words after a launcher, copied only for a launcher and charged to the budget: copied for every word,
        // thirty thousand inert words made hundreds of millions of entries the budget never saw.
        budget -= words.length - k
        if (budget < 0) return
        const after = words.slice(k + 1)
        if (isShell) {
          const shell = shellLaunch(after, name)
          // The program, and the operands after it, which it may run as `$1`.
          if (shell.code !== undefined) for (const code of [shell.code, ...shell.operands]) walk(code, depth + 1)
          else if (shell.stdin && shell.fed !== undefined) walk(shell.fed, depth + 1)
          // A heredoc it reads is its script, whatever its quoting: an unquoted one's expansions are refused apart.
          else if (shell.stdin) for (const doc of statement.docs ?? []) walk(doc, depth + 1)
        } else if (isMan) {
          const pagers = manPagers(shellWords(statement.text))
          if (!pagers.length && PAGER_NAME.test(command)) isPagerApart = true
          for (const pager of pagers) walk(pager, depth + 1)
        }
        else if (name === 'su') {
          const script = suCommand(after)
          if (script !== undefined) walk(script, depth + 1)
        } else if (name === 'eval') walk(after.join(' '), depth + 1)
        else if (name === 'watch') walk(watchCommand(after), depth + 1)
        else if (name === 'flock') {
          const script = flockCommand(after)
          if (script !== undefined) walk(script, depth + 1)
        }
      })
      // env -S splits its value into the command it runs: read off the words before the wrappers come off.
      const raw = shellWords(statement.text)
      raw.forEach((word, k) => {
        if (word.replace(/^.*\//, '') !== 'env') return
        for (let j = k + 1; j < raw.length && raw[j]!.startsWith('-'); j++) {
          // env's split option and the command in it: "-vS'git commit'" → ("'git commit'"), "--split-string=x" → ("x"); "-u" is none.
          // https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5B%5E-S%5D%2AS%7C--split-string%3D%3F%29%28%5B%5Cs%5CS%5D%2A%29%24&flags=gm&testString=-vS%27git%20commit%27%0A--split-string%3Dx%0A-u
          const split = /^(?:-[^-S]*S|--split-string=?)([\s\S]*)$/.exec(raw[j]!)
          if (split) walk(split[1] || raw[j + 1] || '', depth + 1)
          // Another option's value is no option: `env -u FOO -S '…'` still splits.
          // An option whose value is the next word: "-u", "-iC", "--unset"; "-i" and "--unset=FOO" are not.
          // https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5B%5E-uCP%5D%2A%5BuCP%5D%7C--%28%3F%3Aunset%7Cchdir%29%29%24&flags=gm&testString=-u%0A-iC%0A--unset%0A-i%0A--unset%3DFOO
          else if (/^(?:-[^-uCP]*[uCP]|--(?:unset|chdir))$/.test(raw[j]!)) j++
        }
      })
    }
  }
  walk(command, 0)
  return budget < 0 || isPagerApart || [...tooDeep].some(script => !readAt.has(script)) ? [...found, UNREAD] : found
}
function watchCommand(args: readonly string[]): string {
  let i = 0
  while (i < args.length && args[i]!.startsWith('-')) {
    const flag = args[i++]!
    if (flag === '--') break
    if (flag.startsWith('--')) {
      if ((flag === '--interval' || flag === '--equexit') && i < args.length) i++
      continue
    }
    const valueAt = flag.slice(1).search(/[nq]/)
    if (valueAt >= 0 && valueAt + 2 === flag.length && i < args.length) i++
  }
  return args.slice(i).join(' ')
}
function parseFlockCommandFlag(args: readonly string[], i: number): { script?: string; next: number } {
  const flag = args[i]!
  if (flag === '--') return { next: i + 1 }
  if (flag.startsWith('--')) {
    if (flag === '--command') return { script: args[i + 1] ?? '', next: i + 2 }
    if (flag.startsWith('--command=')) return { script: flag.slice('--command='.length), next: i + 1 }
    const longName = flag.slice(2).split('=')[0]!
    const takesValue = !flag.includes('=') && (longName === 'wait' || longName === 'timeout' || longName === 'conflict-exit-code')
    return { next: i + (takesValue ? 2 : 1) }
  }
  const letters = flag.slice(1)
  const cAt = letters.indexOf('c')
  const valAt = [...letters].findIndex(ch => ch === 'w' || ch === 'E')
  if (cAt >= 0 && (valAt < 0 || cAt < valAt)) {
    const attached = letters.slice(cAt + 1)
    return attached ? { script: attached, next: i + 1 } : { script: args[i + 1] ?? '', next: i + 2 }
  }
  const takesValue = valAt >= 0 && valAt + 1 === letters.length
  return { next: i + (takesValue ? 2 : 1) }
}
function flockCommand(args: readonly string[]): string | undefined {
  let i = 0
  while (i < args.length && args[i]!.startsWith('-') && args[i] !== '-') {
    const step = parseFlockCommandFlag(args, i)
    if (step.script !== undefined) return step.script
    i = step.next
    if (args[i - 1] === '--') break
  }
  // Skip the lockfile/fd operand, then check if `-c` / `--command` follows it.
  if (i >= args.length) return undefined
  i++
  if (i < args.length && args[i]!.startsWith('-') && args[i] !== '-') {
    return parseFlockCommandFlag(args, i).script
  }
  return undefined
}
// Commands that run the rest of their words as a command: a script named after one of these is run.
export const RUNNERS = new Set(['env', 'nohup', 'time', 'command', 'builtin', 'exec', 'sudo', 'doas', 'timeout', 'nice', 'xargs', 'watch', 'stdbuf',
  'caffeinate', 'xcrun', 'flock', 'parallel', 'ionice', 'taskset', 'setsid', 'chronic', 'unbuffer'])
// The runners that take the program as their first word when no option or operand of their own comes before it.
const DIRECT = new Set(['env', 'nohup', 'time', 'command', 'builtin', 'exec', 'sudo', 'doas', 'nice', 'stdbuf', 'caffeinate', 'xcrun', 'chronic', 'unbuffer', 'ionice'])
const PYTHON = /^(?:python|pypy)(?:\d+(?:\.\d+)*)?$/
// Modules that read a script without running it: `python3 -m py_compile board.py` runs none of it. Any other module
// given the script (runpy, pdb, cProfile, trace) may run it.
const READING_MODULES = new Set(['py_compile', 'compileall', 'tokenize', 'tabnanny', 'pyflakes', 'mypy', 'ruff', 'black', 'isort', 'flake8',
  'pylint', 'pycodestyle'])
// Modules that run the module or the script they are given.
const MODULE_RUNNERS: ReadonlySet<string> = new Set(['runpy', 'pdb', 'cProfile', 'profile', 'trace', 'coverage'])
// Interpreters that take a program inline (`perl -e`, `node -e`, `ruby -e`, awk's program) or from their input.
const SCRIPTERS = /^(?:perl|ruby|node|nodejs|bun|deno|php|lua|osascript|[gmn]?awk|Rscript|tclsh|expect)$/

/**
 * How python's words after its name run the script `file`: `'script'` when it is the script python runs, `'other'`
 * when python may run it some other way (its -c program or the program's operands name it, a module that runs
 * scripts is given it, python reads its program from an input that names it, or -i reads more after the script).
 * Options are read as python reads
 * them: -W, -X and --check-hash-based-pycs take a value (`-Wonce` holds no c), and -c and -m end the options, with
 * their value attached (`-Bc…`) or the next word. On `'script'`, FOUND.at is the script's index in ARGS.
 */
function pythonRuns(args: readonly string[], file: string, input: string, includeInteractive = false, found: { at?: number } = {}): PythonRun {
  let inspects = false
  let i = 0
  while (i < args.length) {
    const word = args[i]!
    if (word === '-') return fromInput(input, file, args.slice(i + 1))
    if (word === '--') return pythonScript(args, i + 1, file, input, inspects && !includeInteractive, found)
    if (!word.startsWith('-')) return pythonScript(args, i, file, input, inspects && !includeInteractive, found)
    if (word === '--check-hash-based-pycs') i++
    else if (!word.startsWith('--')) {
      const step = shortOptions(args, i, file)
      if (step.ends) return step.how
      i = step.next
      inspects ||= step.inspects
    }
    i++
  }
  // No script: python reads its program from its input.
  return fromInput(input, file, [])
}
type PythonRun = 'script' | 'other' | 'reader' | undefined
type OptionStep = { readonly ends: true; readonly how: PythonRun } | { readonly ends: false; readonly next: number; readonly inspects: boolean }
const ESCAPED_DOT = String.raw`\.`
// FILE as a path's own part, never the tail of another name: a test run of `tests/test_verify.py -k checks`, or an
// edit of `dashboard.py`, was refused as the engine itself (found 2026-12-10). For "board.py": matches "/p/board.py",
// "open('board.py')" and "board.py.bak"; rejects "test_board.py", "dashboard.py" and "board.pyc".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B%5Cw.-%5D%29board%5C.py%28%3F%21%5B%5Cw-%5D%29&flags=gm&testString=%2Fp%2Fboard.py%0Aopen%28%27board.py%27%29%0Aboard.py.bak%0Atest_board.py%0Adashboard.py%0Aboard.pyc
const namesPart = (text: string, file: string): boolean => namesPath(text, file) || importsModule(text, file)
const namesPath = (text: string, file: string): boolean => new RegExp(String.raw`(?<![\w.-])${file.replace('.', ESCAPED_DOT)}(?![\w-])`).test(text)
/**
 * Whether TEXT, a Python program, imports FILE's module by its name instead of its path. For "board.py": matches
 * "import board", "import os, board.commands as b", "from board import main", "from scripts import board",
 * `__import__("board")` and "run_module('scripts.board')"; rejects "import chessboard", 'd["board"]' and "import board_x".
 */
function importsModule(text: string, file: string): boolean {
  const module = file.replace(/\.py$/, '')
  // https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%5E%5Cw.%5D%29%28%3F%3Aimport%7Cfrom%29%5Cs%5B%5E%5Cn%3B%5D%2A%28%3F%3C%21%5Cw%29board%28%3F%21%5Cw%29%7C%28%3F%3A__import__%7Cimport_module%7Crun_module%29%5Cs%2A%5C%28%5Cs%2A%5B%27%22%5D%28%3F%3A%5Cw%2B%5C.%29%2Aboard%28%3F%21%5Cw%29&flags=gm&testString=import%20board%0Aimport%20os%2C%20board.commands%20as%20b%0Afrom%20scripts%20import%20board%0A__import__%28%22board%22%29%0Aimport%20chessboard%0Aimport%20board_x
  return new RegExp(String.raw`(?:^|[^\w.])(?:import|from)\s[^\n;]*(?<!\w)${module}(?!\w)|(?:__import__|import_module|run_module)\s*\(\s*['"](?:\w+\.)*${module}(?!\w)`).test(text)
}
function namesFile(words: readonly string[], file: string): boolean {
  return words.some(word => namesPart(word, file))
}
// Python reads its program from its input, or `-` reads it there and gives it the words after: either may name the script.
function fromInput(input: string, file: string, rest: readonly string[]): PythonRun {
  return namesPart(input, file) || namesFile(rest, file) ? 'other' : undefined
}
/** Whether ARGS[at], the word python takes as its script, is `file`; on `'script'`, FOUND.at is AT. */
function pythonScript(args: readonly string[], at: number, file: string, input: string, inspects: boolean, found: { at?: number }): PythonRun {
  const word = args[at]
  if (word === undefined) return undefined
  if (word.replace(/^.*\//, '') === file) {
    found.at = at
    return inspects ? 'other' : 'script'
  }
  const line = `${word}\n${input}`
  if (TMP_SCRIPT.test(word) && (line.match(TMPDIR_NAME)?.length ?? 0) === (line.match(TMPDIR_READ)?.length ?? 0)) return undefined
  // A script the shell names later (`"$(echo board.py)"`, `"${B}.py"`, a glob) may be it when the line names it.
  return /[$`*?[]/.test(word) && line.includes(file.replace(/\.py$/, '')) ? 'other' : undefined
}
// A file of a literal name below the session's temporary folder, which is no engine script whatever the folder is:
// "$TMPDIR/mv.py" and "${TMPDIR}/a/b.py"; rejects "$TMPDIR/$X.py", "$TMPDIR/b*.py", "$TMPDIRX/a.py" and "${TMPDIR:-x}/a.py".
// Seen 2026-12-30: a verifier's `python3 "$TMPDIR/mv.py"` was refused three times as a hidden board command, its
// line holding "KeyboardShortcutsView".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5C%24TMPDIR%7C%5C%24%5C%7BTMPDIR%5C%7D%29%28%3F%3A%5C%2F%5B%5Cw.%2B-%5D%2B%29%2B%24&flags=gm&testString=%24TMPDIR%2Fmv.py%0A%24%7BTMPDIR%7D%2Fa%2Fb.py%0A%24TMPDIR%2F%24X.py%0A%24TMPDIR%2Fb%2A.py%0A%24TMPDIRX%2Fa.py%0A%24%7BTMPDIR%3A-x%7D%2Fa.py
const TMP_SCRIPT = /^(?:\$TMPDIR|\$\{TMPDIR\})(?:\/[\w.+-]+)+$/
// The name wherever the line holds it, and each place it is only read: where the two counts differ the line may give
// TMPDIR a value of its own (`TMPDIR=`, `read TMPDIR`, `${TMPDIR:=x}`), and its words are not the folder's. Matches
// "TMPDIR" in "$TMPDIR/a" and in "read TMPDIR"; rejects "TMP_DIR".
// https://regex101.com/?flavor=javascript&regex=TMPDIR&flags=g&testString=%24TMPDIR%2Fa%0Aread%20TMPDIR%0ATMP_DIR
const TMPDIR_NAME = /TMPDIR/g
// "$TMPDIR" and "${TMPDIR}" whole: matches "$TMPDIR/a" and "${TMPDIR}"; rejects "$TMPDIRX", "${TMPDIR:=x}" and "TMPDIR=".
// https://regex101.com/?flavor=javascript&regex=%5C%24TMPDIR%28%3F%21%5Cw%29%7C%5C%24%5C%7BTMPDIR%5C%7D&flags=g&testString=%24TMPDIR%2Fa%0A%24%7BTMPDIR%7D%0A%24TMPDIRX%0A%24%7BTMPDIR%3A%3Dx%7D%0ATMPDIR%3D
const TMPDIR_READ = /\$TMPDIR(?!\w)|\$\{TMPDIR\}/g
/** How -c or -m, the option at ARGS[i][j], runs `file`; its value is attached (`-Bc…`) or the next word. */
function programRuns(args: readonly string[], i: number, j: number, file: string): PythonRun {
  const word = args[i]!
  const attached = word.slice(j + 1)
  const at = attached ? i : i + 1
  const value = attached || args[at] || ''
  const rest = args.slice(at + 1)
  if (word[j] === 'c') return namesFile([value, ...rest], file) ? 'other' : undefined
  if (READING_MODULES.has(value)) return 'reader'
  // `-m board` or `-m scripts.board` runs the engine script as a module: the module's last dotted part names it.
  // Strips "scripts." from "scripts.board"; leaves "board" as is.
  // https://regex101.com/?flavor=javascript&regex=%5E.*%5C.&flags=gm&testString=scripts.board%0Aboard
  const module = file.replace(/\.py$/, '')
  if (value.replace(/^.*\./, '') === module) return 'other'
  // `-m runpy board` and `-m cProfile -m board` run the module they are given.
  if (MODULE_RUNNERS.has(value) && rest.some(word => word.replace(/^.*\./, '') === module)) return 'other'
  return namesFile(rest, file) ? 'other' : undefined
}
/**
 * One word of python's short options, ARGS[i]: how python runs when -c or -m ends the options; otherwise the index of
 * the option's last word (-W, -X and -Q take the next word when nothing follows them) and whether -i is among them.
 */
function shortOptions(args: readonly string[], i: number, file: string): OptionStep {
  const word = args[i]!
  let inspects = false
  for (let j = 1; j < word.length; j++) {
    const option = word[j]!
    if (option === 'c' || option === 'm') return { ends: true, how: programRuns(args, i, j, file) }
    if (option === 'W' || option === 'X' || option === 'Q') return { ends: false, next: j === word.length - 1 ? i + 1 : i, inspects }
    if (option === 'i') inspects = true
  }
  return { ends: false, next: i, inspects }
}

/**
 * How a statement's words run the script `file` (`board.py`): `'script'` when a python launcher or the command itself
 * runs it, with the words after it as its arguments; `'other'` when it may run it in a way those words do not show:
 * python's -c or a module that runs scripts, another interpreter's inline program that names it, or a shell or an
 * interpreter reading its program from an input that names it. `input` is what may reach a command's input: the
 * whole command line, heredoc bodies included. undefined when it does not run it.
 */
export function launches(statementWords: readonly string[], file: string, input = ''): 'script' | 'other' | undefined {
  return launch(statementWords, file, input).how
}

/**
 * The index of the script `file` among a statement's words without their redirections (`withoutRedirects`), when
 * `launches` finds the statement runs it as its script; -1 otherwise. An assignment that names it (`S=/p/verify.py`)
 * is not it.
 */
export function scriptIndex(statementWords: readonly string[], file: string, input = ''): number {
  const { how, at } = launch(statementWords, file, input)
  return how === 'script' ? at : -1
}

// rtk's words that run the command after them as it stands and only shape what it prints (`rtk err --help`:
// "<COMMAND>... Command to run"), beside `bypass`.
export const RTK_FILTERS: ReadonlySet<string> = new Set(['err', 'test', 'summary'])
const RTK_BYPASS = 'bypass'
// Every word rtk keeps for a tool of its own (`rtk --help`, rtk 1.4.0): what one runs, and what that writes, is not
// read. Left out on purpose are the words checked, by their `--help`, to run the command of that name with its own
// arguments: ls, tree, git, gh, grep, rg, find, wc, curl, wget, bun, bunx, cargo. Those read as a word that is none of
// rtk's does, which rtk runs as the command it names (`rtk xcodebuild -version`). A word a later rtk adds belongs
// here until it is checked the same way: `rtk pnpm`, `rtk diff` and `rtk tsc` print rtk's own usage or run another
// tool, and `rtk npm x` runs `npm run x`.
export const RTK_OWN: ReadonlySet<string> = new Set([
  'read', 'smart', 'glab', 'aws', 'psql', 'pnpm', 'json', 'deps', 'env', 'diff', 'log', 'dotnet', 'docker', 'kubectl', 'oc', 'ast-grep', 'init',
  'gain', 'pipeline', 'methods', 'plugins', 'tasks', 'cc-economics', 'config', 'jest', 'vitest', 'ctest', 'prisma', 'tsc', 'ng', 'next', 'nix',
  'lint', 'prettier', 'format', 'playwright', 'npm', 'npx', 'discover', 'session', 'telemetry', 'llm-proxy', 'learn', 'run', 'proxy', 'recall',
  'pipe', 'trust', 'untrust', 'verify', 'ruff', 'sqlfluff', 'pytest', 'mypy', 'php', 'phpunit', 'phpstan', 'pest', 'paratest', 'ecs', 'pint',
  'phpt', 'rake', 'rubocop', 'rspec', 'pip', 'uv', 'deno', 'go', 'sbt', 'gt', 'golangci-lint', 'gradlew', 'mvn', 'mvnd', 'hook-audit', 'rewrite',
  'hook', 'help',
])

/**
 * Where a statement's own command starts behind a leading rtk: after `rtk bypass`, which runs what follows with rtk's
 * shaping off, after a filter word that names its command at once, and after `rtk` alone before a word that is none
 * of rtk's own.
 * 0 for any other form, which the readers take for a command they cannot place. Seen 2026-12-22: on a machine where
 * every command goes through rtk, `rtk grep -nE "a|b" README.md` was refused as a hidden `verify.py checks`.
 */
function bypassed(words: readonly string[]): number {
  const sub = words[1]
  if (words.length < 3 || sub === undefined || baseName(words[0]!) !== 'rtk') return 0
  if (sub === RTK_BYPASS) return 2
  if (RTK_FILTERS.has(sub)) return words[2]!.startsWith('-') ? 0 : 2
  return RTK_OWN.has(sub) || sub.startsWith('-') ? 0 : 1
}

function launch(statementWords: readonly string[], file: string, input: string): Launch {
  const { words, fed } = withoutRedirects(statementWords)
  // A command passed through rtk's bypass runs as itself, so the readers read past the two words it came behind, and
  // the index stays the one a caller counting its own statement words expects.
  const past = bypassed(words)
  const run = launchWords(past ? words.slice(past) : words, file, `${fed ?? ''}\n${input}`)
  return past && run.at >= 0 ? { how: run.how, at: run.at + past } : run
}

function launchWords(words: readonly string[], file: string, stdin: string): Launch {
  const first = firstCommand(words)
  if (first < 0) return NOT_RUN
  const command = baseName(words[first]!)
  if (onlyReads(command, words.slice(first + 1))) return NOT_RUN
  for (let k = 0; k < words.length; k++) {
    const run = interpreterLaunch(words, k, file, stdin)
    if (run) return run
  }
  const at = words.findIndex(word => baseName(word) === file)
  if (at < 0) return NOT_RUN
  // Without a known reader or invocation, the script name is an ambiguous operand.
  return first === at || RUNNERS.has(command) ? { how: 'script', at } : RUN_OTHER
}
type Launch = { readonly how: 'script' | 'other' | undefined; readonly at: number }
const NOT_RUN: Launch = { how: undefined, at: -1 }
const RUN_OTHER: Launch = { how: 'other', at: -1 }
function baseName(word: string): string {
  return word.replace(/^.*\//, '')
}
// Where a command starts: after assignments, and after a command that runs the rest of its words with its options.
export function isCommandAt(words: readonly string[], k: number): boolean {
  return words.slice(0, k).every((word, j) =>
    /^[A-Za-z_]\w*=/.test(word) || RUNNERS.has(baseName(word)) || /^[-+\d]/.test(word) || words[j - 1]?.startsWith('-'))
}
/** The index of a statement's command: past its assignments and the runners that take it as their next word; -1 when none. */
function firstCommand(words: readonly string[]): number {
  let first = words.findIndex(word => !/^[A-Za-z_]\w*=/.test(word))
  while (first >= 0 && DIRECT.has(baseName(words[first]!)) && /^[A-Za-z_./~]/.test(words[first + 1] ?? '-') &&
      !/^[A-Za-z_]\w*=/.test(words[first + 1]!)) first++
  return first
}
// Readers, and the file commands that only move, copy or describe their operands: `cp tests/*.py dir/` runs none of
// them, though its glob may name the script. Not tar, rsync, find or sed: each has a way to run a command.
const READERS: ReadonlySet<string> = new Set(['grep', 'egrep', 'fgrep', 'cat', 'head', 'tail', 'wc', 'ls', 'stat', 'file', 'diff',
  'cmp', 'md5sum', 'sha256sum', 'shasum', 'mypy', 'echo', 'printf', 'cp', 'mv', 'rm', 'mkdir', 'rmdir', 'touch', 'chmod', 'chown',
  'ln', 'du', 'realpath', 'readlink', 'basename', 'dirname', 'sort', 'uniq', 'cut', 'tee', '[', '[[', 'test', 'otool', 'ffprobe'])
function onlyReads(command: string, args: readonly string[]): boolean {
  return READERS.has(command) ||
      (command === 'rg' && !args.some(arg => arg.startsWith('--pre'))) ||
      // Subcommands that take files and run none of them: a member's `git add src/board.py` was refused as a board
      // command (found 2026-12-10). Matches "add" and "ls-files"; rejects "bisect" and "-c".
      // https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Alog%7Cshow%7Cdiff%7Cgrep%7Cblame%7Cadd%7Cstatus%7Crm%7Cmv%7Crestore%7Cls-files%29%24&flags=gm&testString=add%0Als-files%0Abisect%0A-c
      (command === 'git' && /^(?:log|show|diff|grep|blame|add|status|rm|mv|restore|ls-files)$/.test(args[0] ?? '')) ||
      (command === 'ruff' && args[0] === 'check') ||
      // `find` runs a file it finds only through these: without one it lists. Matches "-exec" and "-okdir"; rejects "-name".
      // https://regex101.com/?flavor=javascript&regex=%5E-%28%3F%3Aexec%7Cexecdir%7Cok%7Cokdir%29%24&flags=gm&testString=-exec%0A-okdir%0A-name
      (command === 'find' && !args.some(arg => /^-(?:exec|execdir|ok|okdir)$/.test(arg))) ||
      (/^(?:for|select)$/.test(command) && args[1] === 'in')
}
/** How python at WORDS[k] runs `file`; undefined when the statement's later words decide. */
function pythonLaunch(words: readonly string[], k: number, file: string, stdin: string): Launch | undefined {
  const found: { at?: number } = {}
  const how = pythonRuns(words.slice(k + 1), file, stdin, false, found)
  if (how === 'reader' && isCommandAt(words, k)) return NOT_RUN
  if (how === 'script') return isCommandAt(words, k) ? { how: 'script', at: k + 1 + found.at! } : RUN_OTHER
  if (how === 'other') return RUN_OTHER
  return undefined
}
// A process substitution anywhere in a line, read as a file: "bash <(echo x)", "zsh =(echo x)"; rejects "a=(b)" and "$(x)".
// https://regex101.com/?flavor=javascript&regex=%3C%5C%28%7C%5Cs%3D%5C%28&flags=gm&testString=bash%20%3C%28echo%20x%29%0Azsh%20%3D%28echo%20x%29%0Aa%3D%28b%29%0A%24%28x%29
const SUBSTITUTES_FILE = /<\(|\s=\(/
/** How the python, shell or interpreter at WORDS[k], if it is one, runs `file`; undefined when the statement's later words decide. */
function interpreterLaunch(words: readonly string[], k: number, file: string, stdin: string): Launch | undefined {
  const name = baseName(words[k]!)
  const after = words.slice(k + 1)
  if (PYTHON.test(name)) return pythonLaunch(words, k, file, stdin)
  if (!isCommandAt(words, k)) return undefined
  // `bash <(echo '…')` runs what the substitution prints, which only the line's own text can name.
  if (SHELLS.test(name)) return (shellLaunch(after, name).stdin || SUBSTITUTES_FILE.test(stdin)) && stdin.includes(file) ? RUN_OTHER : undefined
  if (!SCRIPTERS.test(name)) return undefined
  if (namesFile(after, file)) return RUN_OTHER
  return !after.some(word => !word.startsWith('-')) && namesPart(stdin, file) ? RUN_OTHER : undefined
}

// An assignment of the board's script to a name: `S=/p/board.py`, `S="/p/scripts/board.py"`.
const HELD_BOARD_SCRIPT = /(?:^|[\s;&|(])([A-Za-z_]\w*)=(?:"[^"\n]*board\.py[^"\n]*"|'[^'\n]*board\.py[^'\n]*'|[^\s"';&|]*board\.py)(?=[\s;&|]|$)/g

/** The names COMMAND gives the board script, which a later `$NAME … init …` of the line runs. */
export function heldBoardNames(command: string): string[] {
  return [...command.matchAll(HELD_BOARD_SCRIPT)].map(match => match[1]!)
}

/** Whether STMT runs one of HELD, the names of the line that hold the board script, with `init` after it. */
export function runsHeldInitStatement(stmt: Statement, held: readonly string[]): boolean {
  const words = looseWords(closesAfter(unwrap(stmt).text).text)
  const at = words.findIndex(word => held.some(name => word === `$${name}` || word === `\${${name}}`))
  // The variable is what runs: first, or after a launcher and its options. `echo $S init` runs echo.
  const isRun = at === 0 || (at > 0 && /^(?:\S*\/)?(?:python3?(?:\.\d+)?|uv)$/.test(words[0]!) &&
    words.slice(1, at).every(word => word === 'run' || word.startsWith('-')))
  // `board.py DIR ACTION`: the action is the second word after the script, so `status init` or a post saying init is no init.
  return isRun && words[at + 2] === 'init'
}

/** Whether a statement of COMMAND runs a variable that holds the board script, one of HELD, with `init` after it: `S=…/board.py; python3 $S <run> init …`. */
export function runsHeldInit(command: string, held: readonly string[] = heldBoardNames(command)): boolean {
  return held.length > 0 && scanShell(command).some(stmt => runsHeldInitStatement(stmt, held))
}

/**
 * Whether COMMAND names an init inside a script it runs (a substitution, whose folder is not printed, `bash -c`, `eval`,
 * a shell's heredoc): the board's script typed out there, or a variable of the line that holds it.
 */
export function hiddenInit(command: string): boolean {
  const held = heldBoardNames(command)
  return scriptsRun(command).slice(1).some(body => /\bboard\.py\b[^\n;|&]*\sinit(?![\w-])/.test(body) ||
    runsHeldInit(body, held) || runsTypedInit(body))
}

/** Whether a statement of SCRIPT runs `init` on the board script typed out, behind any wrapper. */
const runsTypedInit = (script: string): boolean => scanShell(script).some(stmt => {
  const words = withoutRedirects(looseWords(closesAfter(unwrap(stmt).text).text)).words
  const at = scriptIndex(words, 'board.py')
  return at >= 0 && words[at + 2] === 'init'
})

/** Whether COMMAND may make a run: an init typed out, held in a variable of the line, or named in a script it runs. */
export function submitsInit(command: string, calls: readonly ParsedBoardCall[] = boardCalls(command)): boolean {
  return !calls.some(call => call.action === 'init') && (runsHeldInit(command) || runsTypedInit(command) || hiddenInit(command))
}

/** True when a shell segment contains any unquoted output redirection other than pure fd duplication (e.g. `2>&1`). */
export function hasOutputRedirect(text: string): boolean {
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!
    if (ch === '\\') { i++; continue }
    if (ch === "'") {
      const end = text.indexOf("'", i + 1)
      if (end < 0) return true
      i = end
      continue
    }
    if (ch === '$' && text[i + 1] === "'") {
      for (i += 2; i < text.length; i++) {
        if (text[i] === '\\') { i++; continue }
        if (text[i] === "'") break
      }
      continue
    }
    if (ch === '"') {
      for (i++; i < text.length; i++) {
        if (text[i] === '\\') { i++; continue }
        if (text[i] === '"') break
      }
      continue
    }
    if (ch === '>') {
      // Allow pure fd duplication / close like `2>&1`, `>&2`, `2>&-`; reject all file-writing output redirects.
      const dup = /^>&(?:\d+|-)(?=[\s;&|)]|$)/.exec(text.slice(i))
      if (dup) { i += dup[0].length - 1; continue }
      // `/dev/null` writes no file, as the write-target reader reads it: a capped member's `git status 2>/dev/null` runs.
      const nulled = /^>>?\|?\s*(?:'\/dev\/null'|"\/dev\/null"|\/dev\/null)(?=[\s;&|)]|$)/.exec(text.slice(i))
      if (nulled) { i += nulled[0].length - 1; continue }
      return true
    }
  }
  return false
}

export function shellQuote(value: string): string {
  return "'" + value.replaceAll("'", "'\\''") + "'"
}
