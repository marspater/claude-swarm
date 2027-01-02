// How a guard reads a shell command: the wrappers taken off, the words and paths as the shell expands them, the folder a
// `cd` leads to and the names the line itself sets. The other two modules import from here, and this one from neither.
import type { EngineInterface } from 'claude-code'

import { ansiQuoteEnd, closesAfter, guardedQuoteEnd, looseWords, QUOTED_CHAR, QUOTED_LITERALS, RTK_FILTERS, RTK_OWN, RUNNERS, scanShell, scriptsRun, shellWords, type Statement, TRAILING_SLASHES, UNREAD, unwrap, withoutRedirects } from '../command'
import { pathCovers, type Roster } from '../roster'

export function normalizePath(p: string): string {
  const isAbs = p.startsWith('/')
  const parts: string[] = []
  for (const part of p.split('/')) {
    if (!part || part === '.') continue
    if (part === '..') {
      if (parts.length > 0 && parts.at(-1) !== '..') parts.pop()
      else if (!isAbs) parts.push('..')
    } else {
      parts.push(part)
    }
  }
  return (isAbs ? '/' : '') + parts.join('/')
}

/**
 * ABSPATH with every link in it followed. A part that cannot be read is taken as written: it may be a file yet to be
 * made. With IS_STRICT, a part that exists but cannot be read, or one the host gives no landing place for (a link that
 * leads nowhere yet, or one a hook withheld), gives '': such a link may lead anywhere, and a guard reads '' as no answer.
 */
export async function resolveRealPath($: EngineInterface, absPath: string, isStrict = false): Promise<string> {
  if (!absPath.startsWith('/')) return absPath
  let current = '/'
  for (const seg of absPath.split('/')) {
    if (!seg || seg === '.') continue
    if (seg === '..') {
      if (current !== '/') {
        const slash = current.lastIndexOf('/')
        current = slash <= 0 ? '/' : current.slice(0, slash)
      }
      continue
    }
    const next = current === '/' ? `/${seg}` : `${current}/${seg}`
    const st = await $.fs.stat(next, { resolve: true }).catch(() => undefined)
    if (isStrict && (st ? !st.realPath : await $.fs.exists(next).catch(() => true))) return ''
    current = st?.realPath ? normalizePath(st.realPath) : next
  }
  return current
}

// What may stand before a command and leaves it the same command, with its own options: the short ones that take a
// value (`valued`), and for a wrapper read strictly, the short ones that take none (`flags`) and its long ones (`long`,
// true for those that take a value). An option a strict wrapper does not list leaves the command unread. `operands`
// are the words after the options that are the wrapper's own (timeout's duration). `inShell`: the command runs in the
// shell itself, so a `cd` or an `exit` behind it acts there; behind any other wrapper it is a child's, and moves nothing.
// `chdir`: the options whose value is the folder the command runs in; `away`: the ones that take it to a folder this
// cannot tell (a login shell's home). `split`: the option whose value is a command line of its own (env -S).
// `fromStdin`: what it runs takes further words from its input (xargs). `joins`: what it runs is its words joined
// into a script for `sh -c`, unless the option in `exec` is given (watch). `assigns`: a `NAME=value` after it is still
// an assignment (`env x=1 make`, `sudo x=1 make`, the keyword `time`); after any other it is the command's own name,
// which both shells look up and run (`command x=1`, `nohup x=1`, `exec x=1`).
type Wrapper = {
  valued: string; flags?: string; long?: Record<string, boolean>; operands?: number; inShell?: true
  chdir?: string; away?: string; split?: string; fromStdin?: true; joins?: true; exec?: string; assigns?: true
}
export const PREFIXES = new Map<string, Wrapper>([
  ['time', { valued: 'of', inShell: true, assigns: true }], ['command', { valued: '', inShell: true }], ['builtin', { valued: '', inShell: true }], ['exec', { valued: 'a' }],
  ['nohup', { valued: '' }],
  ['env', { valued: 'uCSP', assigns: true, long: { chdir: true, 'split-string': true, unset: true, ignore_environment: false, 'ignore-environment': false, null: false, debug: false }, chdir: 'C', split: 'S' }],
  ['nice', { valued: 'n', flags: '0123456789', long: { adjustment: true } }],
  ['timeout', { valued: 'sk', flags: 'v', long: { signal: true, 'kill-after': true, foreground: false, 'preserve-status': false, verbose: false }, operands: 1 }],
  ['xcrun', { valued: '', flags: 'rlnkv', long: { sdk: true, toolchain: true, run: false, log: false, 'no-cache': false, 'kill-cache': false, verbose: false } }],
  ['stdbuf', { valued: 'ioe', flags: '', long: { input: true, output: true, error: true } }],
  ['caffeinate', { valued: 'tw', flags: 'dimsu' }],
  ['sudo', { valued: 'ugCDhprRtTU', flags: 'AbBEeHiKklnPSsVv', chdir: 'D', away: 'i', assigns: true, long: {
    user: true, group: true, 'close-from': true, chdir: true, chroot: true, host: true, prompt: true, role: true, type: true, 'command-timeout': true,
    'other-user': true, askpass: false, background: false, bell: false, edit: false, 'preserve-env': false, 'set-home': false, login: false,
    'remove-timestamp': false, 'reset-timestamp': false, list: false, 'non-interactive': false, 'preserve-groups': false, stdin: false,
    shell: false, version: false, validate: false } }],
  ['xargs', { valued: 'IdEaLnPs', flags: '0prtxo', fromStdin: true, long: {
    null: false, 'arg-file': true, delimiter: true, 'max-args': true, 'max-procs': true, 'max-lines': true, 'max-chars': true,
    'process-slot-var': true, verbose: false, interactive: false, 'no-run-if-empty': false, 'open-tty': false, exit: false, 'show-limits': false } }],
  ['watch', { valued: 'nq', flags: 'dtbegcxpwr', joins: true, exec: 'x', long: {
    interval: true, equexit: true, differences: false, 'no-title': false, beep: false, errexit: false, chgexit: false, color: false,
    'no-color': false, exec: false, precise: false, 'no-wrap': false, 'no-rerun': false } }],
  ['doas', { valued: 'aCu', flags: 'Lns' }],
  ['flock', { valued: 'wEc', flags: 'sxunoeFVh', long: {
    shared: false, exclusive: false, unlock: false, nb: false, nonblock: false, wait: true, timeout: true, 'conflict-exit-code': true,
    command: true, close: false, 'no-fork': false, version: false, help: false }, operands: 1 }],
  ['ionice', { valued: 'cnpPu', flags: 'thV', long: {
    class: true, classdata: true, pid: true, pgid: true, uid: true, ignore: false, help: false, version: false } }],
  ['taskset', { valued: '', flags: 'apchV', long: {
    'all-tasks': false, pid: false, 'cpu-list': false, help: false, version: false }, operands: 1 }],
  ['setsid', { valued: '', flags: 'cfwVh', long: { ctty: false, fork: false, wait: false, version: false, help: false } }],
  ['chronic', { valued: '', flags: 'ev', long: { stderr: false, verbose: false } }],
  ['unbuffer', { valued: '', flags: 'p' }],
])
// Commands that print or read their words, or set the shell's own state, and run none of them. Not `man`: its pager is a command.
export const INERT = new Set(['echo', 'printf', 'cat', 'grep', 'egrep', 'fgrep', 'rg', 'ls', 'test', '[', '[[', 'true', 'false', ':', 'type', 'which',
  'head', 'tail', 'wc', 'export', 'declare', 'typeset', 'local', 'readonly', 'set', 'unset', 'read', 'shift', 'let', 'shopt', 'wait'])

// pgrep's options that take a value of their own: the word after one is no pattern and no flag.
export const PGREP_VALUED = 'dFgGPstuU'
// A loop keyword in command position anywhere (in a subshell, a group, an `if`, after `!` or `time`), or a function
// definition; fails closed, as the statement reading misses those forms.
// Matches "( while", "{ until", "then for", "! while", "time while", "f(){", "function f"; rejects "sleep 1; pgrep -f x".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%28%7B%21%3B%26%7C%5Cn%5D%7C%5Cb%28%3F%3Atime%7Cthen%7Cdo%7Celse%29%5Cs%29%5Cs%2A%28%3F%3Awhile%7Cuntil%7Cfor%7Cselect%29%5Cb%7C%5B%5Cw.-%5D%5Cs%2A%5C%28%5Cs%2A%5C%29%7C%5Cbfunction%5Cs&flags=gm&testString=%28%20while%20pgrep%0A%7B%20until%20x%0Aif%20a%3B%20then%20for%20i%0A%21%20while%20x%0Atime%20while%20x%0Af%28%29%7B%20x%3B%20%7D%0Afunction%20f%0Asleep%201%3B%20pgrep%20-f%20x
export const LOOP_OR_FUNCTION = /(?:^|[({!;&|\n]|\b(?:time|then|do|else)\s)\s*(?:while|until|for|select)\b|[\w.-]\s*\(\s*\)|\bfunction\s/
// A word of a function's head, before its body's first command.
// Matches "function", "f()", "f(){", "()", "f()(", "{" and "("; rejects "pgrep" and "(x)".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Afunction%7C%5B%5Cw.%3A-%5D%2A%5C%28%5C%29%5B%7B%28%5D%3F%7C%5B%7B%28%5D%29%24&flags=gm&testString=function%0Af%28%29%0Af%28%29%7B%0A%28%29%0Af%28%29%28%0A%7B%0A%28%0Apgrep%0A%28x%29
export const FUNCTION_HEAD = /^(?:function|[\w.:-]*\(\)[{(]?|[{(])$/
const assignment = /^([A-Za-z_]\w*)=([\s\S]*)$/
// An append to a variable or an array, as typed: "x+=1" and `args+=("-o:$s")`; rejects "x=1", "+=1", "a b+=1" and, which Bash runs as
// commands, `"x+=$s"` and `x\+=$s`. Seen 2026-12-30: two writers near their context stop were refused a test run whose arguments a
// loop gathered this way, the appended word read as a command named by an expansion.
// https://regex101.com/?flavor=javascript&regex=%5E%5BA-Za-z_%5D%5Cw%2A%5C%2B%3D&flags=gm&testString=x%2B%3D1%0Aargs%2B%3D%28%22-o%3A%24s%22%29%0Ax%3D1%0A%2B%3D1%0Aa%20b%2B%3D1%0A%22x%2B%3D%24s%22%0Ax%5C%2B%3D%24s
const APPEND = /^[A-Za-z_]\w*\+=/
const variableWord = /^\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})$/

export function possibleCommands(command: string) {
  const scripts = scriptsRun(command)
  const isCut = scripts.includes(UNREAD)
  // A cut list is refused whole, so none of it is read.
  const statements = (isCut ? [] : scripts).flatMap(script => scanShell(script).map(statement => ({
    // Loose words: the readers of these ask whether any word names the engine, a substitution's and an array's too.
    ...statement, script, words: withoutRedirects(looseWords(unwrap(statement).text)).words,
  })))
  // Every value the command gives each variable, wherever it gives it: a later one does not undo an earlier use.
  const variables = new Map<string, string[]>()
  const give = (key: string, ...values: string[]) => variables.set(key, [...variables.get(key) ?? [], ...values])
  for (const { words } of statements) {
    if ((words[0] === 'for' || words[0] === 'select') && words[2] === 'in') give(words[1]!, ...words.slice(3))
    const declares = /^(?:export|declare|typeset|local|readonly)$/.test(words[0] ?? '')
    for (const word of declares ? words.slice(1) : words) {
      const match = assignment.exec(word)
      if (match) give(match[1]!, match[2]!)
      else if (!declares) break
    }
  }
  // Scripts left unread may hold anything a guard looks for: each guard refuses the command.
  return { statements, isCut, expand: (word: string): string[] => {
    const match = variableWord.exec(word)
    if (match) return variables.get(match[1] ?? match[2]!) ?? [word]
    // A variable inside a word (`./$S`, `"${S}.py"`) fills in too, every value it was given.
    let filled = [word]
    for (const [name, values] of variables) {
      const use = new RegExp(`\\$(?:${name}(?![A-Za-z0-9_])|\\{${name}\\})`, 'g')
      if (!use.test(word)) continue
      filled = filled.flatMap(one => values.map(value => one.replace(use, () => value)))
      // ponytail: past 64 fillings they are not built; the word is read as either script, which refuses it wherever
      // a script would run. Cut short instead, the one filling that spells the script could be the one dropped.
      if (filled.length > 64) return ['board.py', 'verify.py']
    }
    return filled
  } }
}

function scanLongPrefixFlag(flag: string, name: string, wrapper: Wrapper): { skipValue: boolean; changesDir: boolean } {
  const longName = flag.slice(2).split('=')[0]!
  const changesDir = (longName === 'chdir' && Boolean(wrapper.chdir)) || (name === 'sudo' && longName === 'login')
  const skipValue = !flag.includes('=') && wrapper.long?.[longName] === true
  return { skipValue, changesDir }
}

function scanShortPrefixFlag(flag: string, wrapper: Wrapper): { skipValue: boolean; changesDir: boolean } {
  const valueAt = [...flag.slice(1)].findIndex(ch => wrapper.valued.includes(ch))
  const cluster = valueAt < 0 ? flag.slice(1) : flag.slice(1, valueAt + 2)
  const changesDir =
    (Boolean(wrapper.chdir) && [...cluster].some(ch => wrapper.chdir!.includes(ch))) ||
    (Boolean(wrapper.away) && [...cluster].some(ch => wrapper.away!.includes(ch)))
  const skipValue = valueAt >= 0 && valueAt + 2 === flag.length
  return { skipValue, changesDir }
}

export function flockInlineScript(words: readonly string[], at: number): { script: string; next: number } | undefined {
  const flag = words[at]
  if (!flag?.startsWith('-') || flag === '-' || flag === '--') return undefined
  if (flag.startsWith('--')) {
    if (flag === '--command') return { script: words[at + 1] ?? '', next: at + 2 }
    if (flag.startsWith('--command=')) return { script: flag.slice('--command='.length), next: at + 1 }
    return undefined
  }
  const letters = flag.slice(1)
  const cAt = letters.indexOf('c')
  if (cAt < 0) return undefined
  const valAt = [...letters].findIndex(ch => ch === 'w' || ch === 'E')
  if (valAt >= 0 && valAt < cAt) return undefined
  const attached = letters.slice(cAt + 1)
  return attached ? { script: attached, next: at + 1 } : { script: words[at + 1] ?? '', next: at + 2 }
}

function skipWrapperFlags(
  words: readonly string[],
  start: number,
  name: string,
  wrapper: Wrapper,
): { at: number; changesDir: boolean } {
  let at = start + 1
  let changesDir = false
  let sawFlockCommand = false
  while (words[at]?.startsWith('-')) {
    const typed = words[at++]!
    // xcrun takes its long options behind one dash too (`-sdk macosx`).
    const flag = name === 'xcrun' && typed.length > 2 && !typed.startsWith('--') ? `-${typed}` : typed
    if (flag === '--') break
    if (name === 'flock' && flockInlineScript([flag], 0)) sawFlockCommand = true
    const parsed = flag.startsWith('--')
      ? scanLongPrefixFlag(flag, name, wrapper)
      : scanShortPrefixFlag(flag, wrapper)
    if (parsed.changesDir) changesDir = true
    if (parsed.skipValue) at++
  }
  at += wrapper.operands ?? 0
  if (name === 'flock') {
    if (sawFlockCommand || flockInlineScript(words, at)) at = words.length
  }
  return { at, changesDir }
}

function scanPrefixes(words: readonly string[]): { at: number; changesDir: boolean } {
  let at = 0
  let changesDir = false
  // Whether a `NAME=value` here is an assignment: before the first wrapper, and after one that takes them (`assigns`).
  let assigns = true
  while (at < words.length) {
    const word = words[at]!
    if (assigns && assignment.test(word)) { at++; continue }
    const name = word.replace(/^.*\//, '')
    const wrapper = PREFIXES.get(name)
    if (!wrapper || wrapper.joins) break
    const next = skipWrapperFlags(words, at, name, wrapper)
    at = next.at
    assigns = Boolean(wrapper.assigns)
    if (next.changesDir) changesDir = true
  }
  return { at, changesDir }
}

// Words of the shell only when a blank follows: glued to the next one (`{x+=1`, `!x+=1`) they are part of a command's name.
const NEEDS_BLANK = '{!'
/**
 * Whether WORDS are an append and nothing else, which runs no command. The words have lost their quotes, so TYPED, the
 * statement as it stands in the line, decides: Bash runs `"x+=$s"`, `x\+=$s`, `{x+=$s` and `command x+=$s` as commands.
 */
function isLoneAppend(words: readonly string[], typed: string): boolean {
  const [word = '', ...others] = words
  if (others.length || !APPEND.test(word)) return false
  const text = unwrap(typed, true).text
  return APPEND.test(text) && typed.endsWith(text) && !NEEDS_BLANK.includes(typed.at(-text.length - 1) ?? ' ')
}

/**
 * Where the command of WORDS stands, past its assignments and wrappers; their length when they run none. An append reads
 * as the command unless TYPED is given and shows it alone (`isLoneAppend`), so a guard that asks what runs refuses it.
 */
export function executableIndex(words: readonly string[], typed = ''): number {
  return isLoneAppend(words, typed) ? words.length : scanPrefixes(words).at
}

/** A statement's words once a leading rtk is read: `words` are what runs, or `unknown` when rtk hands them to a tool of its own. */
type RtkWords = { readonly unknown: false; readonly words: readonly string[] } | { readonly unknown: true }
// rtk's own word before a command it runs as itself: `bypass`, `proxy` (the deprecated alias `rtk bypass --help`
// names), and the words that only shape what that command prints.
const RTK_WRAPPERS = new Set(['bypass', 'proxy', ...RTK_FILTERS])
// `rtk read <files>` prints files as cat does and has no option that writes one: read as cat, which every reader knows.
const RTK_READ = 'read'
const CAT = 'cat'
// rtk's own options that take no value, which stand between that word and the command.
const RTK_VALUELESS = new Set(['--skip-env'])
const RTK_OWN_HELP = new Set(['-h', '--help'])

/**
 * WORDS once a leading rtk is read, with what stands before it kept in place (`env FOO=1 rtk …`, `time rtk …`).
 * `rtk bypass <command>` runs the command after it as itself — the wrapper rtk's hook puts on a call it rewrote — and
 * so does `rtk proxy`, its deprecated alias: a write behind either is that same write, and rtk's own help runs nothing.
 * A word that only shapes the command's output (`rtk err <command>`) is read the same way, a word that is none of rtk's
 * own (`rtk git status`, `rtk grep …`, `rtk xcodebuild …`) is read as the command it names, and `rtk read` as `cat`.
 * Every other form is `unknown`: rtk hands the rest of its line to a tool of its own (`rtk lint`, `rtk recall <id>`,
 * `rtk run -c …`), so what runs, and what that writes, cannot be read here, and a reader refuses it rather than read it
 * as writing nothing.
 */
export function withoutRtk(words: readonly string[]): RtkWords {
  const at = executableIndex(words)
  if (baseName(words[at] ?? '') !== 'rtk') return { unknown: false, words: [...words] }
  const sub = words[at + 1]
  // Bare `rtk`, and rtk's own help: no command of its runs, and no reader here knows the name `rtk`.
  if (sub === undefined || RTK_OWN_HELP.has(sub)) return { unknown: false, words: [...words] }
  // A word that is none of rtk's own runs as the command it names: `rtk git rm x` writes what `git rm x` writes.
  if (!RTK_WRAPPERS.has(sub) && !RTK_OWN.has(sub) && !sub.startsWith('-')) return { unknown: false, words: [...words.slice(0, at), ...words.slice(at + 1)] }
  if (sub === RTK_READ) return { unknown: false, words: [...words.slice(0, at), CAT, ...words.slice(at + 2)] }
  if (!RTK_WRAPPERS.has(sub)) return { unknown: true }
  let run = at + 2
  while (words[run] === END_OF_OPTIONS || RTK_VALUELESS.has(words[run] ?? '')) run++
  const command = words[run]
  if (command === undefined || RTK_OWN_HELP.has(command)) return { unknown: false, words: [...words] }
  // An option before the command may take it as its value (`rtk bypass -e rm`): the words it runs are not readable.
  return command.startsWith('-') ? { unknown: true } : { unknown: false, words: [...words.slice(0, at), ...words.slice(run)] }
}

const PROGRAMS_LOGGED = 8
const UNSPELLED = '?'
// A program's name as a log may hold it: matches "flutter", "g++", "python3.12" and "["; rejects "a b", "$X" and "TOKEN=x".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5C%5B%7B1%2C2%7D%7C%5B%5Cw.%2B-%5D%7B1%2C40%7D%29%24&flags=gm&testString=flutter%0Ag%2B%2B%0Apython3.12%0A%5B%0Aa%20b%0A%24X%0ATOKEN%3Dx
const PROGRAM_NAME = /^(?:\[{1,2}|[\w.+-]{1,40})$/
const LONG_OPTION = '--'
/** Whether WORD is the long option NAME, whole or cut short, as GNU's tools and git take it: "--glob" and "--global=x" for "--global". */
export function isLongOption(word: string, name: string): boolean {
  const typed = word.split('=', 1)[0]!
  return typed.length > LONG_OPTION.length && typed.startsWith(LONG_OPTION) && name.startsWith(typed)
}
/**
 * Whether BEFORE, the word before the one read as the program, is a wrapper's long option that may take that word as
 * its value (`time --output FILE cmd`): one given without `=` that no wrapper lists as taking none. The word after it
 * may then be a file's name, which no log holds.
 */
function mayTakeValue(before: string | undefined): boolean {
  if (!before?.startsWith(LONG_OPTION) || before === END_OF_OPTIONS || before.includes('=')) return false
  const option = before.slice(LONG_OPTION.length)
  return ![...PREFIXES.values()].some(wrapper => wrapper.long?.[option] === false)
}

/**
 * The names of the programs COMMAND's own statements run, each once and in order: never a folder, an argument or the
 * value of an assignment before one. A name the line does not spell reads `?`, and what stands in a statement cut short
 * is not read at all, as it may be the text of a heredoc.
 */
export function programsOf(command: string): string[] {
  const names = scanShell(command).filter(stmt => !stmt.unread).flatMap(stmt => {
    const read = withoutRtk(withoutRedirects(shellWords(closesAfter(unwrap(stmt).text).text)).words)
    if (read.unknown) return ['rtk']
    const at = executableIndex(read.words, stmt.text)
    const word = read.words[at]
    if (word === undefined || assignment.test(word)) return []
    const name = baseName(word)
    return [PROGRAM_NAME.test(name) && !mayTakeValue(read.words[at - 1]) ? name : UNSPELLED]
  })
  return [...new Set(names)].slice(0, PROGRAMS_LOGGED)
}

/** Whether word I is an assignment before the command (`B=/p/board.py python3 …`): it names the script but never runs it. */
export const prefixAssignment = (words: readonly string[], i: number): boolean => assignment.test(words[i]!) && i < executableIndex(words)

/**
 * Whether the words around board.py, at SCRIPT_AT, may hand it ACTION unseen: GNU parallel appends its `:::` arguments,
 * and a run-folder word holding a substitution, a word left unread or a value with the action splits into the action slot.
 */
/** Whether a launcher (e.g. `parallel`, `xargs`) runs the statement: in its command word or behind a wrapper, never as an argument. */
function runsLauncher(words: readonly string[], expand: (word: string) => string[], name: string): boolean {
  let k = 0
  while (k < words.length) {
    const word = words[k]!
    if (expand(word).some(value => value.replace(/^.*\//, '') === name)) return true
    if (assignment.test(word)) { k++; continue }
    const cmd = word.replace(/^.*\//, '')
    const wrapper = PREFIXES.get(cmd)
    if (wrapper && !wrapper.joins) {
      k = skipWrapperFlags(words, k, cmd, wrapper).at
      continue
    }
    if (!RUNNERS.has(cmd) && !/^[-+\d]/.test(word) && !words[k - 1]?.startsWith('-')) break
    k++
  }
  return false
}

export function runsParallel(words: readonly string[], expand: (word: string) => string[]): boolean {
  return runsLauncher(words, expand, 'parallel')
}

export function hasXargs(words: readonly string[], expand: (word: string) => string[]): boolean {
  return runsLauncher(words, expand, 'xargs')
}

export function parsePaths(raw?: string): string[] {
  return (raw ?? '')
    .split(',')
    .map(p => p.trim().replace(TRAILING_SLASHES, ''))
    .filter(Boolean)
}

/**
 * The claim of a member's that covers REL: one the engine granted as a single file (`files`) covers itself alone, for
 * its holder and against the others. The twin of board.py's `own_claim` (tests/parity.json `own_claim`).
 */
export function ownClaim(member: { readonly paths?: string; readonly files?: string }, rel: string): string | undefined {
  const single = parsePaths(member.files)
  return parsePaths(member.paths).find(p => pathCovers(p, rel) && (!single.includes(p) || pathCovers(rel, p)))
}

export function pathsOverlap(a: string[], b: string[]): boolean {
  return a.some(pa => b.some(pb => pathCovers(pa, pb) || pathCovers(pb, pa)))
}

// A path the shell or the host would still expand, so where it lands cannot be read from its text.
// Matches "~/notes.md", "src/*.ts", "$HOME/a"; rejects "/project/src/a.ts".
// https://regex101.com/?flavor=javascript&regex=%5B%24%60~%2A%3F%5B%7B%5D&flags=gm&testString=~%2Fnotes.md%0Asrc%2F%2A.ts%0A%24HOME%2Fa%0A%2Fproject%2Fsrc%2Fa.ts
export const UNRESOLVED_PATH = /[$`~*?[{]/
// The shell's own commands that change its folder. zsh's `chdir` is its `cd`.
export const DIR_COMMANDS: ReadonlySet<string> = new Set(['cd', 'chdir', 'pushd', 'popd'])
// Ends a command's options: every word after it is an operand.
export const END_OF_OPTIONS = '--'
// Stands for `$TMPDIR` at the start of a decoded word until the hooks' TMPDIR replaces it; a link under it may lead into a checkout.
export const TEMP_DIR = '\u0003'
// `$TMPDIR` or `${TMPDIR}` whole, up to "/", a quote or the end. Matches "$TMPDIR/a", "${TMPDIR}", `$TMPDIR"/a`;
// rejects "${TMPDIR/#*//p}", "${TMPDIR:-x}", "$TMPDIRX".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5C%24TMPDIR%7C%5C%24%5C%7BTMPDIR%5C%7D%29%28%3F%3D%5B%2F%22%27%5D%7C%24%29&flags=gm&testString=%24TMPDIR%2Fa%0A%24%7BTMPDIR%7D%0A%24TMPDIR%22%2Fa%0A%24%7BTMPDIR%2F%23%2A%2F%2Fp%7D%0A%24%7BTMPDIR%3A-x%7D%0A%24TMPDIRX
const TMPDIR_HEAD = /^(?:\$TMPDIR|\$\{TMPDIR\})(?=[/"']|$)/
// Everything up to the last "/": "/usr/bin/rm" → "rm", "a/b/" → ""; "rm" is unchanged.
// https://regex101.com/?flavor=javascript&regex=%5E.%2A%5C%2F&flags=gm&testString=%2Fusr%2Fbin%2Frm%0Aa%2Fb%2F%0Arm
const LEADING_FOLDERS = /^.*\//
// The operator of a redirection that writes, with the blanks after it: ">", "2>>", "&>", ">&", ">|"; rejects "<" and "a>".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%26%3E%3E%3F%7C%5Cd%2A%3E%26%7C%5Cd%2A%3E%3E%3F%5C%7C%3F%29%5Cs%2A&flags=gm&testString=%3E%20out.txt%0A2%3E%3Elog%0A%26%3Eall%0A%3E%26file%0A%3E%7Cx%0A%3Cin%0Aa%3Eb
const REDIRECT_OPERATOR = /^(?:&>>?|\d*>&|\d*>>?\|?)\s*/
// What follows `>&` when it copies a descriptor and writes no file: "2", "-", "1 "; rejects "file" and "2x".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5Cd%2B%7C-%29%28%3F%3A%5B%5Cs%3B%7C%26%3C%3E%28%29%5D%7C%24%29&flags=gm&testString=2%0A-%0A1%20%0Afile%0A2x
const DESCRIPTOR_COPY = /^(?:\d+|-)(?:[\s;|&<>()]|$)/
// The word a redirection writes, quotes and escapes kept: "out.txt;" → "out.txt", "'a b' c" → "'a b'", `"a\"b" c` → `"a\"b"`;
// rejects "&2" and "(x".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%22%28%3F%3A%5B%5E%22%5C%5C%5D%7C%5C%5C.%29%2A%22%7C%27%5B%5E%27%5D%2A%27%7C%5C%5C.%7C%5B%5E%5Cs%3B%7C%26%3E%22%27%5C%5C%28%29%5D%29%2B&flags=gm&testString=out.txt%3B%0A%27a%20b%27%20c%0A%22a%20b%22%0A%22a%5C%22b%22%20c%0Aa%5C%5C%20b%0A%262%0A%28x
const REDIRECT_WORD = /^(?:"(?:[^"\\]|\\.)*"|'[^']*'|\\.|[^\s;|&>"'\\()])+/
// What ends a redirection that copies a descriptor.
const COPIES_DESCRIPTOR = '>&'
// One digit. Matches "2"; rejects "x".
// https://regex101.com/?flavor=javascript&regex=%5Cd&flags=gm&testString=2%0Ax
const DIGIT = /\d/
// A digit first: the redirection names its own descriptor. Matches "2>log"; rejects ">log".
// https://regex101.com/?flavor=javascript&regex=%5E%5Cd&flags=gm&testString=2%3Elog%0A%3Elog
const LEADING_DIGIT = /^\d/
// A descriptor, not a file. Matches "&2"; rejects "&x" and "out&2".
// https://regex101.com/?flavor=javascript&regex=%5E%26%5Cd%2B%24&flags=gm&testString=%262%0A%26x%0Aout%262
export const DESCRIPTOR = /^&\d+$/
// A shell expansion in a word: matches "$cmd" and "`x`"; rejects "git rm a".
const EXPANSION = /[$`]/
/** Whether WORD holds an expansion or a part left unread (UNREAD). */
export const expands = (word: string): boolean => EXPANSION.test(word) || word.includes(UNREAD)
/**
 * Whether the part of WORD before its first `=` (all of it, when it has none) expands, so the variable it names is built
 * when the line runs: "$G=/x", "${G}", "`n`=1", "-a$G"; not "GIT_DIR=/x", "x=$y" or "-v".
 */
export const isBuiltName = (word: string): boolean => expands(word.split('=', 1)[0] ?? '')
// printf's option whose value names the variable it sets.
export const PRINTF_VARIABLE = '-v'
// The length of the `$TMPDIR` or `${TMPDIR}` that opens WORD at AT; 0 for any other `$` form.
const tmpDirLength = (word: string, at: number): number => TMPDIR_HEAD.exec(word.slice(at))?.[0].length ?? 0
export const TMPDIR_NAME = 'TMPDIR'

/**
 * Whether TEXT spells TMPDIR anywhere but right after a `$` the shell expands (`'$TMPDIR'`, `\$TMPDIR`, `"$"TMPDIR`,
 * `$'…'`). `shellWords` drops the quotes that tell those apart, so such a statement's `$TMPDIR` words are not read.
 */
export function quotesTmpDir(text: string): boolean {
  if (text.includes("$'")) return true
  const expanding = expandingSigns(text)
  for (let at = text.indexOf(TMPDIR_NAME); at >= 0; at = text.indexOf(TMPDIR_NAME, at + 1)) {
    if (!expanding.has(at - 1) && !(text[at - 1] === '{' && expanding.has(at - 2))) return true
  }
  return false
}

/** Whether TEXT expands `$TMPDIR` outside double quotes, where the shell splits its value. */
export function opensTmpDirUnquoted(text: string): boolean {
  const quoted = expandingSigns(text, '$', true)
  return [...expandingSigns(text)].some(at => !quoted.has(at) && tmpDirLength(text, at) > 0)
}

// The characters that open an expansion: a `$` and a backquote.
export const EXPANDING = '$`'
/** Where TEXT holds one of SIGNS (a `$` by default) the shell expands: one outside single quotes and not escaped. With
 * ONLY_QUOTED, those in double quotes alone, whose value the shell does not split. */
export function expandingSigns(text: string, signs = '$', onlyQuoted = false): Set<number> {
  const expanding = new Set<number>()
  let quote = ''
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!
    if (quote === "'") {
      if (ch === "'") quote = ''
    } else if (ch === '\\') i++
    else if (signs.includes(ch)) {
      if (quote || !onlyQuoted) expanding.add(i)
    }
    else if (ch === '"') quote = quote ? '' : '"'
    else if (ch === "'" && !quote) quote = "'"
  }
  return expanding
}

/**
 * A word `shellWords(…, true)` already unquoted, as a path: `$TMPDIR` at its head stands for the temporary folder, a
 * glob, brace or tilde behind a QUOTED_CHAR was quoted and is itself, and any other expansion, or a QUOTED_CHAR before
 * anything else, is unread. The marks come off here and nowhere else.
 */
export function literalWord(word: string, quotedTmpDir: boolean): { value: string; unreadable: boolean } {
  const head = tmpDirLength(word, 0)
  let value = head ? TEMP_DIR : ''
  for (let i = head; i < word.length; i++) {
    const ch = word[i]!
    const quoted = ch === QUOTED_CHAR ? word[++i] : undefined
    if (quoted !== undefined && QUOTED_LITERALS.includes(quoted)) value += quoted
    else if (ch === QUOTED_CHAR || UNRESOLVED_PATH.test(ch)) return { value, unreadable: true }
    else value += ch
  }
  return { value, unreadable: head > 0 && quotedTmpDir }
}
// A word that changes the shell's folder, wherever a command may start: "cd x", "{ cd x", "f(){ cd x", "a && pushd b",
// "chdir /x"; not "abcd", "src/cd/x" or "cd.ts". Over-reads "echo cd": the command is then refused, never let through.
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%5Cs%3B%26%7C%28%7B%21%5D%29%28%3F%3Acd%7Cchdir%7Cpushd%7Cpopd%29%28%3F%3D%5B%5Cs%3B%26%7C%29%5D%7C%24%29&flags=gm&testString=cd%20x%0A%7B%20cd%20x%0Af%28%29%7B%20cd%20x%0Aa%20%26%26%20pushd%20b%0Achdir%20%2Fx%0Aabcd%0Asrc%2Fcd%2Fx%0Acd.ts
const DIR_CHANGE = /(?:^|[\s;&|({!])(?:cd|chdir|pushd|popd)(?=[\s;&|)]|$)/
export const baseName = (word = ''): string => word.replace(LEADING_FOLDERS, '')

/** One fragment of a shell word, unquoted: its text, where the next one starts, and whether it holds an expansion this cannot read. */
interface Fragment { readonly text: string; readonly next: number; readonly unreadable?: boolean }
/** The fragment of WORD that starts at I, or undefined when the word ends inside it. */
type ReadFragment = (word: string, i: number) => Fragment | undefined

const singleQuoted: ReadFragment = (word, i) => {
  const end = word.indexOf("'", i + 1)
  return end < 0 ? undefined : { text: word.slice(i + 1, end), next: end + 1 }
}

/** A `$` or a backquote inside double quotes: `$TMPDIR` is read, any other expansion is not. */
function expansionAt(word: string, i: number): Fragment {
  const n = tmpDirLength(word, i)
  return n ? { text: TEMP_DIR, next: i + n } : { text: '', next: i + 1, unreadable: true }
}

// What a backslash escapes inside double quotes; before any other character Bash keeps the backslash ("a\b" is `a\b`).
const DOUBLE_QUOTE_ESCAPES = '$`"\\'

/** One character inside double quotes, or the two of an escape, or an expansion. */
function insideDoubleQuotes(word: string, i: number): Fragment {
  const c = word[i]!
  const after = word[i + 1]
  if (c === '\\' && after === '\n') return { text: '', next: i + 2 }
  if (c === '\\' && after !== undefined && DOUBLE_QUOTE_ESCAPES.includes(after)) return { text: after, next: i + 2 }
  return c === '$' || c === '`' ? expansionAt(word, i) : { text: c, next: i + 1 }
}

function doubleQuoted(word: string, start: number): Fragment | undefined {
  let text = ''
  let unreadable = false
  let i = start + 1
  while (i < word.length && word[i] !== '"') {
    const part = insideDoubleQuotes(word, i)
    text += part.text
    unreadable ||= Boolean(part.unreadable)
    i = part.next
  }
  return i < word.length ? { text, next: i + 1, unreadable } : undefined
}

const escaped: ReadFragment = (word, i) => (i + 1 < word.length ? { text: word[i + 1]!, next: i + 2 } : undefined)

/** A character outside quotes: `$TMPDIR` is read, and any other character the shell expands is not. */
function bare(word: string, i: number): Fragment {
  const n = tmpDirLength(word, i)
  if (n) return { text: TEMP_DIR, next: i + n }
  const ch = word[i]!
  return UNRESOLVED_PATH.test(ch) ? { text: '', next: i + 1, unreadable: true } : { text: ch, next: i + 1 }
}

const QUOTED_FRAGMENTS: ReadonlyMap<string, ReadFragment> = new Map([["'", singleQuoted], ['"', doubleQuoted], ['\\', escaped]])

/** Unquote a complete shell word by joining adjacent single-quoted, double-quoted, and backslash-escaped fragments. */
export function decodeShellWord(word: string): { value: string; unreadable: boolean } {
  let value = ''
  let unreadable = false
  let i = 0
  while (i < word.length) {
    const fragment = (QUOTED_FRAGMENTS.get(word[i]!) ?? bare)(word, i)
    if (!fragment) return { value: '', unreadable: true }
    value += fragment.text
    unreadable ||= Boolean(fragment.unreadable)
    i = fragment.next
  }
  return { value, unreadable }
}

function endPlusOne(end: number): number {
  return end < 0 ? -1 : end + 1
}

/** Where the quoted or escaped text that starts at I ends, -1 when unclosed, or I itself when nothing there is quoted. */
function afterQuoted(text: string, i: number): number {
  const ch = text[i]!
  if (ch === '#' && (i === 0 || /[\s;&|()]/.test(text[i - 1]!))) {
    const nl = text.indexOf('\n', i + 1)
    return nl < 0 ? text.length : nl + 1
  }
  if (ch === '\\') return i + 1 < text.length ? i + 2 : -1
  if (ch === '"') return endPlusOne(guardedQuoteEnd(text, i))
  // `$$` is the shell's own number: a quote after it is a plain one in bash (a `$$'…'` read two ways is unread already).
  if (ch === '$' && text[i + 1] === '$') return i + 2
  if (ch === '$' && text[i + 1] === "'") return endPlusOne(ansiQuoteEnd(text, i + 1))
  if (ch === "'") return endPlusOne(text.indexOf("'", i + 1))
  return i
}

/** The redirection that writes a file at the head of REST: all of it, and the word it writes. `>&2` and `>&-` write none. */
function redirectionAt(rest: string): { text: string; word: string } | undefined {
  const operator = REDIRECT_OPERATOR.exec(rest)?.[0]
  if (operator === undefined) return undefined
  const after = rest.slice(operator.length)
  if (operator.trimEnd().endsWith(COPIES_DESCRIPTOR) && DESCRIPTOR_COPY.test(after)) return undefined
  const word = REDIRECT_WORD.exec(after)?.[0]
  return word === undefined ? undefined : { text: operator + word, word }
}

/** Extract redirection targets outside quotes, handling both spaced and adjacent redirections (e.g. `x>file`), failing closed on unclosed quotes. */
export function scanRedirectTargets(text: string): { targets: string[]; unreadable: boolean } {
  const targets: string[] = []
  let i = 0
  while (i < text.length) {
    const next = afterQuoted(text, i)
    if (next < 0) return { targets, unreadable: true }
    const found = next > i ? undefined : redirectionAt(text.slice(i))
    // A digit before `>` belongs to the redirection ("2>log") unless the match took it itself: "x2>log" writes "log" from "2>".
    if (found && (i === 0 || !DIGIT.test(text[i - 1]!) || LEADING_DIGIT.test(found.text))) {
      targets.push(found.word)
      i += found.text.length
    } else i = Math.max(next, i + 1)
  }
  return { targets, unreadable: false }
}

/** The folder a statement that is nothing but `cd <literal folder>` moves the shell to, with `$TMPDIR` read as TMP_DIR. */
export function plainCd(stmt: Statement, tmpDir: string): string | undefined {
  // In a pipeline `cd` runs in a subshell and moves nothing.
  if (stmt.next === '|' || stmt.inner?.length || stmt.unread) return undefined
  const words = withoutRedirects(shellWords(stmt.text, true)).words
  if (words.length !== 2 || words[0] !== 'cd' || !stmt.text.startsWith('cd') || words[1]!.startsWith('-')) return undefined
  // `shellWords` took the quotes off already: the word is not decoded a second time.
  const read = literalWord(words[1]!, quotesTmpDir(stmt.text))
  if (read.unreadable || !read.value) return undefined
  return read.value.startsWith(TEMP_DIR) ? tmpDir + read.value.slice(TEMP_DIR.length) : read.value
}

/** Whether a statement may change the folder its shell is in: `cd`, `pushd`, `popd` anywhere in it, `env -C`, `sudo -D`/`-i`/`--login`. */
export function changesDir(stmt: Statement): boolean {
  if (DIR_CHANGE.test(stmt.text)) return true
  const words = withoutRedirects(shellWords(closesAfter(unwrap(stmt, true).text).text)).words
  const { at, changesDir: wrapperChdir } = scanPrefixes(words)
  return wrapperChdir || DIR_COMMANDS.has(baseName(words[at]))
}

// A name given a path under `$TMPDIR`, as a whole statement: `f="$TMPDIR/pr.md"` → f, "/pr.md"; `d=${TMPDIR}` → d, "".
// Rejects `f=/p/x`, `f="$TMPDIR/$X"` and `f="$TMPDIR/a b"`.
// https://regex101.com/?flavor=javascript&regex=%5E%28%5BA-Za-z_%5D%5Cw%2A%29%3D%28%22%3F%29%28%3F%3A%5C%24TMPDIR%7C%5C%24%5C%7BTMPDIR%5C%7D%29%28%28%3F%3A%5C%2F%5B%5Cw.-%5D%2B%29%2A%5C%2F%3F%29%5C2%24&flags=gm&testString=f%3D%22%24TMPDIR%2Fpr.md%22%0Ad%3D%24%7BTMPDIR%7D%0Af%3D%2Fp%2Fx%0Af%3D%22%24TMPDIR%2F%24X%22%0Af%3D%22%24TMPDIR%2Fa%20b%22
const TMP_ASSIGNMENT = /^([A-Za-z_]\w*)=("?)(?:\$TMPDIR|\$\{TMPDIR\})((?:\/[\w.-]+)*\/?)\2$/
// A name given the new folder `mktemp -d` makes, as a whole statement, with the template when it is one under `$TMPDIR` or
// `/tmp`: `d=$(mktemp -d)` → d; `d="$(mktemp -d "$TMPDIR/x.XXXXXX")"` → d, "$TMPDIR/x.XXXXXX". Rejects `d=$(mktemp)`,
// `d=$(mktemp -d x.XXXXXX)`, which lands in the working folder, and `d=$(mktemp -d -p /p)`.
// https://regex101.com/?flavor=javascript&regex=%5E%28%5BA-Za-z_%5D%5Cw%2A%29%3D%28%22%3F%29%5C%24%5C%28mktemp%20-d%28%3F%3A%20%28%22%3F%29%28%28%3F%3A%5C%24TMPDIR%7C%5C%24%5C%7BTMPDIR%5C%7D%7C%5C%2Ftmp%29%28%3F%3A%5C%2F%5B%5Cw.-%5D%2B%29%2B%29%5C3%29%3F%5C%29%5C2%24&flags=gm&testString=d%3D%24%28mktemp%20-d%29%0Ad%3D%22%24%28mktemp%20-d%20%22%24TMPDIR%2Fx.XXXXXX%22%29%22%0Ad%3D%24%28mktemp%29%0Ad%3D%24%28mktemp%20-d%20x.XXXXXX%29%0Ad%3D%24%28mktemp%20-d%20-p%20%2Fp%29
const MKTEMP_ASSIGNMENT = /^([A-Za-z_]\w*)=("?)\$\(mktemp -d(?: ("?)((?:\$TMPDIR|\$\{TMPDIR\}|\/tmp)(?:\/[\w.-]+)+)\3)?\)\2$/
// Stands for the folder a bare `mktemp -d` makes, whose name nobody knows before it runs. GNU makes it under `$TMPDIR`; macOS
// under the user's own temporary folder, so `..` from it leads somewhere this cannot say.
const MKTEMP_FOLDER = '${TMPDIR}/mktemp-d'
const PARENT = '..'
// A name given a literal absolute path, as a whole statement: `O=/tmp/rv` → O, "/tmp/rv"; `old="/tmp/a.b/c"` → old,
// "/tmp/a.b/c". A segment of dots alone (`..`) is refused, as is a space, which would split `$O`. Rejects `O=tmp/rv`,
// `O=/a/../b`, `O=/a/$X` and `O="/a b"`.
// https://regex101.com/?flavor=javascript&regex=%5E%28%5BA-Za-z_%5D%5Cw%2A%29%3D%28%5B%22%27%5D%3F%29%28%28%3F%3A%5C%2F%28%3F%21%5C.%2B%28%3F%3A%5B%5C%2F%22%27%5D%7C%24%29%29%5B%5Cw.-%5D%2B%29%2B%29%5C2%24&flags=gm&testString=O%3D%2Ftmp%2Frv%0Aold%3D%22%2Ftmp%2Fa.b%2Fc%22%0AO%3Dtmp%2Frv%0AO%3D%2Fa%2F..%2Fb%0AO%3D%2Fa%2F%24X%0AO%3D%22%2Fa%20b%22
const LITERAL_ASSIGNMENT = /^([A-Za-z_]\w*)=(["']?)((?:\/(?!\.+(?:[\/"']|$))[\w.-]+)+)\2$/
// The same for a relative path, which only the board and verify readers take: `R=.swarm/r` → R, ".swarm/r". Matches
// `R="app/x"`; rejects `R=/abs`, `R=../r`, `R=a/../b`, `R=-x`, `R=$X` and `R=a*`.
// https://regex101.com/?flavor=javascript&regex=%5E%28%5BA-Za-z_%5D%5Cw%2A%29%3D%28%5B%22%27%5D%3F%29%28%28%3F%21%5C.%2B%28%3F%3A%5B%5C%2F%22%27%5D%7C%24%29%29%5B%5Cw.%5D%5B%5Cw.-%5D%2A%28%3F%3A%5C%2F%28%3F%21%5C.%2B%28%3F%3A%5B%5C%2F%22%27%5D%7C%24%29%29%5B%5Cw.-%5D%2B%29%2A%29%5C2%24&flags=gm&testString=R%3D.swarm%2Fr%0AR%3D%22app%2Fx%22%0AR%3D%2Fabs%0AR%3D..%2Fr%0AR%3Da%2F..%2Fb%0AR%3D-x%0AR%3D%24X%0AR%3Da%2A
const RELATIVE_ASSIGNMENT = /^([A-Za-z_]\w*)=(["']?)((?!\.+(?:[\/"']|$))[\w.][\w.-]*(?:\/(?!\.+(?:[\/"']|$))[\w.-]+)*)\2$/
// What may give a name a value from inside a here-document's body, which no statement's text holds: arithmetic (a
// subscript's and an offset's included) and an assigning expansion run in this shell (`: <<E` over "$((f=5))"). Any `=`
// after a brace counts, since the brace may hold another. Matches "$((f=5))", "$[f=5]", "${f:=x}" and "${a[f=5]}";
// rejects "${f:-x}" and "a.filter((b) => b)".
// https://regex101.com/?flavor=javascript&regex=%5C%24%5C%28%5C%28%7C%5C%24%5C%5B%7C%5C%24%5C%7B%5B%5E%5D%2A%3D&flags=g&testString=%24%28%28f%3D5%29%29%0A%24%5Bf%3D5%5D%0A%24%7Bf%3A%3Dx%7D%0A%24%7Ba%5Bf%3D5%5D%7D%0A%24%7Bx%3Af%3D5%7D%0A%24%7Bf%3A-x%7D%0Aa.filter%28%28b%29%20%3D%3E%20b%29
const ASSIGNS_IN_BODY = /\$\(\(|\$\[|\$\{[^]*=/
const HEREDOC_SIGN = '<<'
/** Whether a here-document of COMMAND may set a variable where no reader of its statements sees it. */
export const setsInHeredoc = (command: string): boolean => command.includes(HEREDOC_SIGN) && ASSIGNS_IN_BODY.test(command)
// What stands between two statements when the second runs only where the first worked, or beside it.
const ONLY_AFTER: ReadonlySet<Statement['next']> = new Set(['&&', '|'])
// A name no shell keeps for itself: lowercase, or one capital. Matches "f", "body_2", "S"; rejects "SECONDS", "_" and "PWD".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5Ba-z%5D%5Ba-z0-9_%5D%2A%7C%5BA-Z%5D%29%24&flags=gm&testString=f%0Abody_2%0AS%0ASECONDS%0A_%0APWD
const PLAIN_NAME = /^(?:[a-z][a-z0-9_]*|[A-Z])$/
// The lowercase names zsh sets by itself, or reads as something else than a plain value.
const ZSH_NAMES: ReadonlySet<string> = new Set(['argv', 'status', 'pipestatus', 'dirstack', 'match', 'mbegin', 'mend', 'path', 'cdpath', 'fpath', 'signals', 'options', 'aliases', 'functions', 'commands', 'parameters'])
// What sets a variable it names in an operand. `printf` and `print` do only with `-v`.
const VARIABLE_SETTERS: ReadonlySet<string> = new Set(['read', 'mapfile', 'readarray', 'getopts', 'unset', 'export', 'declare', 'typeset', 'local', 'readonly', 'let', 'wait',
  'for', 'foreach', 'select', 'coproc', 'vared', 'zparseopts', 'integer', 'float', 'private', 'zmodload', 'sysread', 'strftime', 'zstat', 'zformat'])
// Those whose variable no shell takes from an expansion: bash and zsh both refuse `for $x in a`.
const LOOPS: ReadonlySet<string> = new Set(['for', 'foreach', 'select'])
const VARIABLE_PRINTERS: ReadonlySet<string> = new Set(['printf', 'print'])
// An expansion that may assign, by itself or through zsh's flags. Matches "${f:=x}", "${(P)g::=x}", and one that holds
// another, which it does not follow: "${f[$i]:=x}"; rejects "${f}" and "${f:-x}". A "$" ends each try, so a run of "${" costs linear time.
// https://regex101.com/?flavor=javascript&regex=%5C%24%5C%7B%5B%5E%7D%24%5D%2A%5B%3D%28%24%5D&flags=gm&testString=%24%7Bf%3A%3Dx%7D%0A%24%7B%28P%29g%3A%3A%3Dx%7D%0A%24%7Bf%5B%24i%5D%3A%3Dx%7D%0A%24%7Bf%7D%0A%24%7Bf%3A-x%7D
const ASSIGNING_EXPANSION = /\$\{[^}$]*[=($]/
// What the shell reads as arithmetic, where a bare name may be set: "((f++))", "[[ 'f = 5' -eq 5 ]]", "$[f=5]" and a
// subscript, "a[f++]=1"; rejects "[ -f x ]" and "(f)".
// https://regex101.com/?flavor=javascript&regex=%5C%28%5C%28%7C%5C%5B%5C%5B%7C%5B%24%5Cw%5D%5C%5B&flags=gm&testString=%28%28f%2B%2B%29%29%0A%5B%5B%20f%20-eq%205%20%5D%5D%0A%24%5Bf%3D5%5D%0Aa%5Bf%2B%2B%5D%3D1%0A%5B%20-f%20x%20%5D%0A%28f%29
const ARITHMETIC = /\(\(|\[\[|[$\w]\[/
const LET = 'let'

/** Whether STMT may give the variable NAME another value. Over-reads: the command is then refused, never let through. */
export function mayRebind(stmt: Statement, name: string): boolean {
  if (stmt.unread || ASSIGNING_EXPANSION.test(stmt.text)) return true
  const words = looseWords(stmt.text)
  // NAME as an assignment or a descriptor's variable. A subscript counts by its opening bracket: it may hold others.
  // For f: matches "f=x", "f+=x", "f[0]=x", "f[g[0]]=x", "{f}>x"; rejects "$f", "--f=x", "gf=x".
  // https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B%5Cw%24-%5D%29f%28%3F%3A%5C%5B%7C%5C%2B%3F%3D%29%7C%28%3F%3C%21%5C%24%29%5C%7Bf%5C%7D%5B%3C%3E%5D&flags=gm&testString=f%3Dx%0Af%2B%3Dx%0Af%5B0%5D%3Dx%0Af%5Bg%5B0%5D%5D%3Dx%0A%7Bf%7D%3Ex%0A%24f%0A--f%3Dx%0Agf%3Dx
  const assigns = new RegExp(String.raw`(?<![\w$-])${name}(?:\[|\+?=)|(?<!\$)\{${name}\}[<>]`)
  if (assigns.test(stmt.text) || assigns.test(words.join(' '))) return true
  // NAME ending a word, with no `$` before it. For f: matches "f", "-vf", "g=f"; rejects "$f", "${f}" and "f.md".
  // https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5C%24%7C%5C%24%5C%7B%29f%24&flags=gm&testString=f%0A-vf%0Ag%3Df%0A%24f%0A%24%7Bf%7D%0Af.md
  const named = new RegExp(String.raw`(?<!\$|\$\{)${name}$`)
  const sets = words.some(word => VARIABLE_SETTERS.has(word)) ||
    (words.some(word => VARIABLE_PRINTERS.has(word)) && words.some(word => word.startsWith(PRINTF_VARIABLE)))
  if (sets && words.some(word => named.test(word))) return true
  // The same under a name built when the line runs (`read $G`, `unset "$G"`, `wait -np"$G"`), which may be this one.
  if (words.some((word, at) => (VARIABLE_SETTERS.has(word) && !LOOPS.has(word)) || (sets && VARIABLE_PRINTERS.has(word))
    ? words.slice(at + 1).some(isBuiltName) : false)) return true
  // NAME with no `$` before it, inside arithmetic, which may set it (`((f++))`, `let "f = 5"`). Matches "f"; rejects "$f", "${f}" and "of".
  // https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B%5Cw%24%5D%7C%5C%24%5C%7B%29f%28%3F%21%5Cw%29&flags=gm&testString=f%0A%24f%0A%24%7Bf%7D%0Aof
  return (ARITHMETIC.test(stmt.text) || words.includes(LET)) && new RegExp(String.raw`(?<![\w$]|\$\{)${name}(?!\w)`).test(stmt.text)
}

// An `IFS=` that lasts one `read` alone, as in `while IFS= read -r line`: it splits nothing else on the line. Only where
// the command starts: `export IFS=/ read` sets it for good. Matches "IFS= read", "while IFS=, read" and "IFS=$'\t' read";
// rejects "IFS=/ rm", "export IFS=/ read" and "X=1 IFS= read".
// https://regex101.com/?flavor=javascript&regex=%5E%28%28%3F%3A%28%3F%3Awhile%7Cuntil%7Cif%7C%21%7Cdo%7Cthen%29%5B%20%5Ct%5D%2B%29%2A%29IFS%3D%28%3F%3A%5C%24%3F%27%5B%5E%27%5D%2A%27%7C%22%5B%5E%22%24%60%5C%5C%5D%2A%22%7C%5B%5Cw%2C%3A%5C%2F.%5D%2A%29%5B%20%5Ct%5D%2B%28%3F%3Dread%5Cb%29&flags=gm&testString=IFS%3D%20read%0Awhile%20IFS%3D%2C%20read%0AIFS%3D%24%27%5Ct%27%20read%0AIFS%3D%2F%20rm%0Aexport%20IFS%3D%2F%20read%0AX%3D1%20IFS%3D%20read
const READS_OWN_IFS = /^((?:(?:while|until|if|!|do|then)[ \t]+)*)IFS=(?:\$?'[^']*'|"[^"$`\\]*"|[\w,:\/.]*)[ \t]+(?=read\b)/
/** Whether a statement of a line may change what the shell splits an unquoted value on: its pieces are then words, and
 * paths, that no reader here spells (`O=/tmp/x; IFS=/; rm $O` removes `tmp` and `x`). */
export const mayResplit = (statements: readonly Statement[]): boolean =>
  statements.some(stmt => mayRebind({ ...stmt, text: stmt.text.trimStart().replace(READS_OWN_IFS, '$1') }, 'IFS'))

/**
 * TOP without the assignments that lead it, each `$f` and `${f}` they name replaced by the `$TMPDIR` path it holds
 * (`f="$TMPDIR/a" && x > "$f"`), so that path is read as if it were spelled. Only a name this can follow: one no
 * statement of the line (REST and NESTED) may set again. Any other `$f` stays a variable, which no reader names.
 * A script the line hands on (`$(…)`, `bash -c`) keeps its own text, so a `$f` in it is still refused.
 * Only on the line that sets it: where the name is read-only the assignment fails, and bash, which gives up the rest
 * of that line, runs the next one with the old value.
 * The folder `mktemp -d` makes is read the same way (`d=$(mktemp -d) && x > "$d/a"`), but only down the `&&` chain it
 * opens: where it failed the name is empty, and `cd "$d"` or `rm -rf "$d"/a` would mean another folder.
 * On a line that may set IFS only a quoted `"$f"` is spelled (`mayResplit`).
 */
export function withHeldTmpPaths(top: readonly Statement[], nested: readonly Statement[], isUnread: boolean): readonly Statement[] {
  const held = new Map<string, string>()
  let isMade = false
  let lead = 0
  for (; lead < top.length; lead++) {
    const stmt = top[lead]!
    const made = MKTEMP_ASSIGNMENT.exec(stmt.text.trim())
    const found = made ?? TMP_ASSIGNMENT.exec(stmt.text.trim())
    // In a pipeline or the background the assignment happens in a subshell; after `||` nothing is sure to run.
    if (!found || (!made && stmt.inner?.length) || stmt.unread || !FOLLOWS_ON.has(stmt.next)) break
    isMade ||= Boolean(made)
    if (isMade && stmt.next !== '&&') return top
    const [, name = '', , path = '', template = MKTEMP_FOLDER] = found
    if (!PLAIN_NAME.test(name) || ZSH_NAMES.has(name)) break
    if (held.size >= HELD_NAMES) return top
    held.set(name, made ? template : `\${TMPDIR}${path}`)
    if (stmt.endsLine) return top
  }
  const rest = top.slice(lead)
  if (!held.size || isUnread) return top
  const others = [...rest, ...nested]
  if (isMade && [...top, ...nested].some(stmt => looseWords(stmt.text).join(' ').includes(PARENT))) return top
  for (const name of held.keys()) if (others.some(stmt => mayRebind(stmt, name))) return top
  const last = rest.findIndex(stmt => stmt.endsLine || (isMade && !ONLY_AFTER.has(stmt.next)))
  const isResplit = mayResplit([...top, ...nested])
  const spelled = rest.map((stmt, at) => last < 0 || at <= last ? { ...stmt, text: spellHeld(stmt.text, held, isResplit) } : stmt)
  return spelled.reduce((size, stmt) => size + stmt.text.length, 0) > HELD_CHARS ? top : spelled
}
/** The name a statement gives a literal absolute path (with MAY_BE_RELATIVE, a relative one too), and that path; undefined for one this cannot follow. */
export function literalAssignment(stmt: Statement, mayBeRelative = false): { name: string; path: string } | undefined {
  const text = stmt.text.trim()
  const [, name = '', , path = ''] = LITERAL_ASSIGNMENT.exec(text) ?? (mayBeRelative ? RELATIVE_ASSIGNMENT.exec(text) : null) ?? []
  return PLAIN_NAME.test(name) && !ZSH_NAMES.has(name) && !stmt.unread && FOLLOWS_ON.has(stmt.next) ? { name, path } : undefined
}

// The words that open a compound wherever they stand, zsh's `repeat 0 { x; O=/p }` among them. Over-reads: a quoted "(a" counts.
const COMPOUND_WORDS: ReadonlySet<string> = new Set(['{', 'repeat', 'foreach', 'coproc', 'case', 'if', 'while', 'until', 'select', 'function'])
const SUBSHELL = '('
/** Whether STMT opens a compound command (`(`, `{`, `if`, `for`, a function): what follows it may not run, or not in this shell. */
export const opensCompound = (stmt: Statement): boolean =>
  Boolean(stmt.unread) || unwrap(stmt, true).text !== stmt.text.trim() || LOOP_OR_FUNCTION.test(stmt.text) ||
  looseWords(stmt.text).some(word => COMPOUND_WORDS.has(word) || word.startsWith(SUBSHELL))

/**
 * TOP with each `$O` and `${O}` replaced by the literal absolute path its own line gave it (`O=/tmp/rv; x > $O/a`), so
 * the path is read as if it were spelled. Only an assignment that surely ran in this shell: it opens the command, or
 * comes after a `;` or a newline with nothing before it that opens a compound. Only a name no other statement of the
 * command may set, before or after, and only down to the end of its line, for the reason `withHeldTmpPaths` gives.
 * A statement HIDES_COMMAND says runs a command it names in a variable (`T=/usr/bin/git; $T commit`) stays as typed: the
 * other guards read the line without the value, so only its being unnamed refuses it.
 * On a line that may set IFS only a quoted `"$O"` is spelled (`mayResplit`).
 * MAY_BE_RELATIVE widens it to relative paths, for a caller that writes nothing.
 */
export function withHeldLiterals(top: readonly Statement[], nested: readonly Statement[], isUnread: boolean, hidesCommand: (stmt: Statement) => boolean,
  mayBeRelative = false): readonly Statement[] {
  if (isUnread) return top
  const compound = top.findIndex(opensCompound)
  const reached = compound < 0 ? top.length : compound
  const isResplit = mayResplit([...top, ...nested])
  const heldAt = new Set<number>()
  let spelled: readonly Statement[] = top
  for (let at = 0; at < reached; at++) {
    const found = literalAssignment(top[at]!, mayBeRelative)
    const before = top[at - 1]
    if (!found || (before && before.next !== ';' && !heldAt.has(at - 1))) continue
    if (heldAt.size >= HELD_NAMES) return top
    if ([...top.filter((_, other) => other !== at), ...nested].some(stmt => mayRebind(stmt, found.name))) continue
    heldAt.add(at)
    const lineEnd = top.findIndex((stmt, other) => other >= at && stmt.endsLine)
    const held = new Map([[found.name, found.path]])
    spelled = spelled.map((stmt, other) => other > at && (lineEnd < 0 || other <= lineEnd) && !hidesCommand(stmt) ? { ...stmt, text: spellHeld(stmt.text, held, isResplit) } : stmt)
    if (spelled.reduce((size, stmt) => size + stmt.text.length, 0) > HELD_CHARS) return top
  }
  return spelled
}
/**
 * COMMAND's own statements, in the order `possibleCommands` lists them first, each as `withHeldLiterals` spells it. For
 * the run and project folders alone: a script, an action or a member's name is read off the statement as typed.
 */
export function heldStatements(command: string): readonly Statement[] {
  const scripts = scriptsRun(command)
  const isCut = scripts.includes(UNREAD) || setsInHeredoc(command)
  const top = scanShell(command)
  const nested = isCut ? [] : scripts.slice(1).flatMap(scanShell)
  const isUnread = isCut || [...top, ...nested].some(runsUnseen)
  return withHeldLiterals(top, nested, isUnread, () => false, true)
}
// What runs, in this shell, text no reader of the statement sees: it may give any name another value.
const RUN_UNSEEN: ReadonlySet<string> = new Set(['source', '.', 'eval'])
const runsUnseen = (stmt: Statement): boolean => {
  const words = shellWords(unwrap(stmt).text)
  return RUN_UNSEEN.has(words[executableIndex(words)] ?? '')
}
// The most names one command may hold: each is looked for in every statement, and 5,000 took the guard 12 s.
const HELD_NAMES = 8
// The longest a command may be with its names spelled out: a long path named often grows past any cap, and thousands of
// short ones cost the readers seconds. Past it the names stay as typed, and are refused.
const HELD_CHARS = 32_768
// What may stand between an assignment and the statement after it for both to run in this shell, in order.
const FOLLOWS_ON: ReadonlySet<Statement['next']> = new Set(['', '&&', ';'])
// A variable at the head of the text, with what follows it when zsh would read that as a modifier or a subscript:
// "$f.md" → "$f", "${f}/a" → "${f}", "$f:h" → "$f:". Rejects "$1" and "${f:-x}".
// https://regex101.com/?flavor=javascript&regex=%5C%24%28%3F%3A%28%5BA-Za-z_%5D%5Cw%2A%29%7C%5C%7B%28%5BA-Za-z_%5D%5Cw%2A%29%5C%7D%29%28%5B%3A%5B%5D%3F%29&flags=gm&testString=%24f.md%0A%24%7Bf%7D%2Fa%0A%24f%3Ah%0A%241%0A%24%7Bf%3A-x%7D
const VARIABLE_AT = /\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})([:[]?)/y
/** TEXT with each variable of HELD the shell expands replaced by its value; with ONLY_QUOTED, those in double quotes. */
function spellHeld(text: string, held: ReadonlyMap<string, string>, onlyQuoted: boolean): string {
  // One pass: rebuilt at each sign, 11,000 of them cost seconds.
  const { said, from } = [...expandingSigns(text, '$', onlyQuoted)].reduce<{ readonly said: string; readonly from: number }>((done, at) => {
    VARIABLE_AT.lastIndex = at
    const [whole = '', bare, braced, modifier = ''] = VARIABLE_AT.exec(text) ?? []
    const value = held.get(bare ?? braced ?? '')
    return value === undefined || modifier ? done : { said: done.said + text.slice(done.from, at) + value, from: at + whole.length }
  }, { said: '', from: 0 })
  return said + text.slice(from)
}

type HandlerState = 'retired' | 'context spent' | 'on call' | 'active'
/** What the roster alone says of a member that handled a file (board.py `handler_state`). */
function handlerState(member: Roster[string]): HandlerState {
  if (member.killed) return 'retired'
  if (member.ceiling) return 'context spent'
  return member.on_call === '1' ? 'on call' : 'active'
}

/**
 * Each worker whose agent handled PATH, a file or a folder, with its state: by its paths=, what it was granted and what
 * landed as its own, never by a post's words (board.py `handlers`, kept equal by tests/parity.json `handlers`).
 */
export function handlers(members: Roster, path: string): [name: string, state: HandlerState][] {
  const did = (member: Roster[string]): boolean => {
    const landed = member.handled ?? []
    return ownClaim(member, path) !== undefined || landed.some(one => pathCovers(one, path)) || [...parsePaths(member.paths), ...landed].some(one => pathCovers(path, one))
  }
  return Object.entries(members)
    .filter(([name, member]) => name !== 'coordinator' && member.role === 'worker' && member.consult !== '1' && Boolean(member.id) && did(member))
    .map(([name, member]) => [name, handlerState(member)])
}
