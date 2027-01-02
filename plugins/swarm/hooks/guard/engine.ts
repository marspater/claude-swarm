// The board and verify command guards: whether a Bash command acts as another member, hides an action of the board, or
// runs one that is the user's or the hooks' alone.
import { boardCalls, COMMAND_CAP, hasOutputRedirect, isOverlong, launches, looseWords, type ParsedBoardCall, scanShell, scriptIndex, shellWords, type Statement, substitutions, UNREAD, unwrap, withoutRedirects } from '../command'
import type { Roster } from '../roster'
import { DIR_COMMANDS, executableIndex, expandingSigns, FUNCTION_HEAD, hasXargs, heldStatements, isLongOption, LOOP_OR_FUNCTION, mayRebind, normalizePath, PGREP_VALUED, plainCd, possibleCommands, prefixAssignment, runsParallel, setsInHeredoc, TEMP_DIR, withoutRtk } from './shell'

function boardActionHidden(words: readonly string[], scriptAt: number, action: string, expand: (word: string) => string[]): boolean {
  const dir = words[scriptAt + 1] ?? ''
  // Matches "$(echo r approve)" and "`echo r`"; rejects "$RUN" and "/p/.swarm/r".
  // https://regex101.com/?flavor=javascript&regex=%5C%24%5C%28%7C%60&flags=gm&testString=%24%28echo%20r%20approve%29%0A%60echo%20r%60%0A%24RUN%0A%2Fp%2F.swarm%2Fr
  return runsParallel(words, expand) || hasXargs(words, expand) || dir.includes(UNREAD) || /\$\(|`/.test(dir) ||
    // Splits a run-folder word on whitespace: "r approve" gives "r", "approve".
    // https://regex101.com/?flavor=javascript&regex=%5Cs%2B&flags=g&testString=r%20approve%0Ar
    expand(dir).some(value => value.split(/\s+/).includes(action))
}

function findScriptAt(
  words: readonly string[],
  file: string,
  pattern: RegExp,
  expand: (word: string) => string[],
): { at: number; ambiguous: boolean } {
  const matches: number[] = []
  for (let i = 0; i < words.length; i++) {
    const word = words[i]!
    if (word !== '[' && word !== '[[' && !prefixAssignment(words, i) && expand(word).some(value => pattern.test(value) || globNames(value, file))) {
      matches.push(i)
    }
  }
  if (matches.length === 0) return { at: -1, ambiguous: false }
  const exact = scriptIndex(words, file)
  if (exact >= 0) return { at: exact, ambiguous: false }
  if (matches.length > 1) return { at: -1, ambiguous: true }
  return { at: matches[0]!, ambiguous: false }
}

// A quote, backslash, dollar, backtick, glob character or brace in the command: matches "echo $RUN" and "ls *.py"; rejects "echo run".
// https://regex101.com/?flavor=javascript&regex=%5B%27%22%5C%5C%24%60%2A%3F%5B%7B%5D&flags=g&testString=echo%20%24RUN%0Als%20%2A.py%0Aecho%20run
const SHELL_META = /['"\\$`*?[{]/
const LIMIT_WORD = /\blimit\b/

function statementHidesBoardAction(
  statement: { text: string; words: readonly string[]; script: string },
  actionName: string,
  actionWord: RegExp,
  expand: (word: string) => string[],
): boolean {
  const file = 'board.py'
  const { text, words, script } = statement
  const { at: scriptAt, ambiguous } = findScriptAt(words, file, BOARD_PY, expand)
  if (scriptAt >= 0) {
    const action = words[scriptAt + BOARD_ACTION_OFFSET] ?? ''
    const hidden = expand(action).includes(actionName) || SPELLED.test(action) || action.includes(UNREAD) ||
      boardActionHidden(words, scriptAt, actionName, expand)
    return hidden && Boolean(launches(words.map((word, i) => i === scriptAt ? file : word), file))
  }
  const named = words.some(word => expand(word).includes(actionName)) || actionWord.test(text)
  if ((ambiguous || (runsModule(words, 'board', expand) && (named || mayHideAction(words)))) && launches(words, file, script) !== undefined) return true
  return named && Boolean(launches(words, file, script))
}

/** Whether a word of WORDS may spell an action the reader cannot see: a `python3 -m chess.board --demo` holds none,
 *  and was refused as approve, limit and milestone in every session (found 2026-12-10). */
function mayHideAction(words: readonly string[]): boolean {
  return words.some(word => SPELLED.test(word) || word.includes(UNREAD) || ARGUMENT_FEEDERS.has(word.slice(word.lastIndexOf('/') + 1)))
}
// Commands that give the one they run its last words from their input: the action may come from there.
const ARGUMENT_FEEDERS: ReadonlySet<string> = new Set(['xargs', 'parallel'])

function hasHiddenBoardAction(command: string, actionName: string, actionWord: RegExp): boolean {
  // Before the quick test: a command no reader takes is refused whatever words it holds.
  if (isOverlong(command)) return true
  if (!SHELL_META.test(command) && !command.includes(actionName) && !command.includes('board')) return false
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return true
  return statements.some(st => {
    const parsed = boardCalls(st.text)[0]
    if (st.script === command && parsed?.action === actionName && launches(st.words, 'board.py') === 'script') return false
    return statementHidesBoardAction(st, actionName, actionWord, expand)
  })
}

/** A Bash budget change has to be a top-level board call whose arguments can be checked before it runs. */
export function hasHiddenBoardLimit(command: string): boolean {
  return hasHiddenBoardAction(command, 'limit', LIMIT_WORD)
}

// board.py as a word of its own or a path's last part. Matches "board.py", "/p/scripts/board.py"; rejects "xboard.py", "board.pyc".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5C%2F%29board%5C.py%24&flags=gm&testString=board.py%0A%2Fp%2Fskills%2Fswarm%2Fscripts%2Fboard.py%0Axboard.py%0Aboard.pyc
const BOARD_PY = /(?:^|\/)board\.py$/
// The word milestone alone. Matches "echo milestone"; rejects "milestones".
// https://regex101.com/?flavor=javascript&regex=%5Cbmilestone%5Cb&flags=g&testString=echo%20milestone%0Amilestones
const MILESTONE_WORD = /\bmilestone\b/
// The word approve alone. Matches "echo approve"; rejects "approved".
// https://regex101.com/?flavor=javascript&regex=%5Cbapprove%5Cb&flags=g&testString=echo%20approve%0Aapproved
const APPROVE_WORD = /\bapprove\b/
// board.py's action: the run folder is the word between the script and it.
const BOARD_ACTION_OFFSET = 2
export function hasHiddenBoardMilestone(command: string): boolean {
  return hasHiddenBoardAction(command, 'milestone', MILESTONE_WORD)
}

// Matches "init t budget_envelope=5000000"; rejects "init t budget=5000000".
// https://regex101.com/?flavor=javascript&regex=envelope&flags=g&testString=init%20t%20budget_envelope%3D5000000%0Ainit%20t%20budget%3D5000000
const ENVELOPE_WORD = /envelope/
// Quotes and backslashes, taken out before a word is looked for: "budget_env'elope'=5" → "budget_envelope=5"; "a=5" is unchanged.
// https://regex101.com/?flavor=javascript&regex=%5B%27%22%5C%5C%5D&flags=g&testString=budget_env%27elope%27%3D5%0Aa%3D5
const QUOTING = /['"\\]/g
// The word init alone. Matches "board.py /r init t"; rejects "initial".
// https://regex101.com/?flavor=javascript&regex=%5Cbinit%5Cb&flags=g&testString=board.py%20%2Fr%20init%20t%0Ainitial
const INIT_WORD = /\binit\b/
/** Whether a command makes a run in a way that cannot be read (`$S … init …`, a wrapper, a substitution) and names an envelope. */
export function hidesInitEnvelope(command: string): boolean {
  return ENVELOPE_WORD.test(command.replace(QUOTING, '')) && hasHiddenBoardAction(command, 'init', INIT_WORD)
}

/**
 * Whether a command could be a board `limit` or `milestone` call, hidden or typed out, or an `init` that names an
 * envelope, for a guard that could not run: read loosely. The fallback takes a throw here for a call.
 */
export function mayLimit(command: string): boolean {
  return hidesInitEnvelope(command) || (ENVELOPE_WORD.test(command.replace(QUOTING, '')) && boardCalls(command).some(call => call.action === 'init')) ||
    hasHiddenBoardLimit(command) || hasHiddenBoardMilestone(command) || boardCalls(command).some(call => call.action === 'limit' || call.action === 'milestone')
}

// The words revoke, handing or started alone. Matches "board.py /r revoke a b"; rejects "revoked" and "restarted".
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Arevoke%7Chanding%7Cstarted%29%5Cb&flags=g&testString=board.py%20%2Fr%20revoke%20a%20b%0Arevoked%0Arestarted
const ROLE_WORD = /\b(?:revoke|handing|started)\b/
/** Whether a command records who coordinates the run (`revoke`, `handing`, `started coordinator`), or may, hidden (`started $N`): the hooks' own. */
export function runsRoleChange(command: string): boolean {
  return ['revoke', 'handing', 'started'].some(action => hasHiddenBoardAction(command, action, ROLE_WORD)) ||
    boardCalls(command).some(call => call.action === 'revoke' || call.action === 'handing' || (call.action === 'started' && (call.subarg === undefined || call.subarg === 'coordinator')))
}

// The word post alone. Matches "board.py /r post lead hi"; rejects "posts" and "repost".
// https://regex101.com/?flavor=javascript&regex=%5Cbpost%5Cb&flags=g&testString=board.py%20%2Fr%20post%20lead%20hi%0Aposts%0Arepost
const POST_WORD = /\bpost\b/
/** Whether a command posts to the board under a name other than SENDER, or may, hidden. */
export function postsAsOther(command: string, sender: string): boolean {
  return hasHiddenBoardAction(command, 'post', POST_WORD) || boardCalls(command).some(call => call.action === 'post' && call.subarg !== sender)
}

/**
 * Whether a command runs the board's or the verifier's script for anything but board calls ALLOWS takes. One whose
 * script or action cannot be read counts: a refusal costs a retyped command, a miss would write as another role.
 */
export function runsEngineBeyond(command: string, allows: (call: ParsedBoardCall) => boolean): boolean {
  const parts = enginePartsOf(command, allows)
  return parts === undefined || Boolean(parts.refused.length || parts.unread.length)
}

/** The statements of a command that run the board's or the verifier's script: board calls ALLOWS takes, others, and those whose script or action cannot be read. */
export interface EngineParts { readonly allowed: readonly string[]; readonly refused: readonly string[]; readonly unread: readonly string[] }
// The longest part a refusal quotes.
const PART_CHARS = 160
/** COMMAND's engine statements by what ALLOWS says of them, each as typed; undefined for a command no reader takes. */
export function enginePartsOf(command: string, allows: (call: ParsedBoardCall) => boolean): EngineParts | undefined {
  if (isOverlong(command)) return undefined
  if (!SHELL_META.test(command) && !command.includes('board') && !command.includes('verify')) return { allowed: [], refused: [], unread: [] }
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return undefined
  const runs = (text: string, words: readonly string[], script: string, file: string, name: string, pattern: RegExp): boolean => {
    const { at, ambiguous } = findScriptAt(words, file, pattern, expand)
    if (at >= 0) return launches(words.map((word, i) => i === at ? file : word), file) !== undefined
    return (ambiguous || runsModule(words, name, expand) || pattern.test(text)) && launches(words, file, script) !== undefined
  }
  const kindOf = ({ text, words, script }: typeof statements[number]): keyof EngineParts | undefined => {
    const calls = boardCalls(text)
    if (calls.length) return calls.every(allows) ? 'allowed' : 'refused'
    if (runs(text, words, script, VERIFY_SCRIPT, 'verify', VERIFY_PY)) return words.some(word => VERIFY_PY.test(word)) ? 'refused' : 'unread'
    return runs(text, words, script, 'board.py', 'board', BOARD_PY) ? 'unread' : undefined
  }
  const read = statements.map(statement => ({ kind: kindOf(statement), said: quotedPart(statement.text) }))
  const partsOf = (kind: keyof EngineParts): string[] => [...new Set(read.filter(part => part.kind === kind).map(part => part.said))]
  return { allowed: partsOf('allowed'), refused: partsOf('refused'), unread: partsOf('unread') }
}
// Any run of blanks: "a \n b" → "a b"; "ab" is unchanged.
// https://regex101.com/?flavor=javascript&regex=%5Cs%2B&flags=g&testString=a%20%20b%0Aab
const BLANKS = /\s+/g
/** A statement on one line, as a refusal quotes it. */
function quotedPart(text: string): string {
  const line = text.trim().replace(BLANKS, ' ')
  return line.length > PART_CHARS ? `${line.slice(0, PART_CHARS)}…` : line
}

// The engine's file name part as a word of its own, read off the raw text. Matches "python3 /p/board.py /r x" and
// "python3 -m swarm.board"; rejects "python3 /p/dashboard.py" and "board-tool".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B%5Cw-%5D%29board%28%3F%21%5B%5Cw-%5D%29&flags=gm&testString=python3%20%2Fp%2Fboard.py%20%2Fr%20approve%20accept%0Apython3%20-m%20swarm.board%20%2Fr%20approve%0Apython3%20%2Fp%2Fdashboard.py%20approve%0Aboard-tool
const ENGINE_PART = /(?<![\w-])board(?![\w-])/
// The word approve on its own, read off the raw text. Matches "board.py /r approve accept"; rejects "approved" and "--approve-all".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B%5Cw-%5D%29approve%28%3F%21%5B%5Cw-%5D%29&flags=gm&testString=board.py%20%2Fr%20approve%20accept%0Aboard.py%20approved%0A--approve-all
const APPROVE_PART = /(?<![\w-])approve(?![\w-])/
/** Whether text no reader could read may run the board's approve: the engine's name part and the word, each a word of its own. Cannot throw. */
export const mayNameApprove = (command: string): boolean => ENGINE_PART.test(command) && APPROVE_PART.test(command)
// What may hide the board's approve from a reader: the words themselves, or a quote, backslash, glob character or
// substitution that may spell them (`boar''d.py`, `appro\ve`, `$A`). Matches "echo approve" and "$X"; rejects "ls -la".
// https://regex101.com/?flavor=javascript&regex=approve%7Cboard%7C%5B%27%22%5C%5C%24%60%2A%3F%5B%7B%5D&flags=g&testString=echo%20approve%0A%24X%0Als%20-la
const MAY_SPELL_APPROVE = /approve|board|['"\\$`*?[{]/

/** What the fallback reads a Bash command with; a test passes readers that throw. */
export type FallbackReaders = {
  readonly mayLimit: (command: string) => boolean
  readonly runsVerifyChecks: (command: string) => boolean
  readonly runsBoardApprove: (command: string) => boolean
}
export type FallbackDenial = 'limit' | 'checks' | 'merge' | 'approve' | 'overlong'

/** Why a Bash command past COMMAND_CAP is refused: no reader parses it, so nothing in it can be checked. */
export const OVERLONG_DENIAL = `Nothing ran: this command is longer than the ${COMMAND_CAP / 1024} KiB the guard reads, so it could not be checked. Write long content to a file with the Write tool and run a short command that uses the file, or split the command into shorter ones.`

/**
 * The refusal a Bash command gets when the guard that should have checked it failed. Where a run is or was driven, a
 * reader that throws refuses, and one past COMMAND_CAP always does. A conversation with no run has no limit to set and
 * no checks to run, so it is refused only `approve`: one read as such, or, when the reader throws, text that names the
 * engine and approve as words; past the cap, one that may spell them (`MAY_SPELL_APPROVE`), since no reader can tell.
 */
const READERS: FallbackReaders = { mayLimit, runsVerifyChecks, runsBoardApprove }
export function fallbackBashDenial(command: string, hasRun: boolean, isCoordinator: boolean, readers: FallbackReaders = READERS): FallbackDenial | undefined {
  // Read by no reader: refused where a run is, and with none whenever it may spell approve. The quick test itself,
  // never a reader: no reader is asked past the cap, and one a test passes may throw.
  if (isOverlong(command)) {
    if (hasRun) return 'overlong'
    return runsBoardApprove(command) ? 'overlong' : undefined
  }
  const reads = (read: (text: string) => boolean, onThrow: boolean): boolean => {
    try {
      return read(command)
    } catch {
      return onThrow
    }
  }
  if (hasRun && isCoordinator && reads(readers.mayLimit, true)) return 'limit'
  if (hasRun && reads(readers.runsVerifyChecks, true)) return 'checks'
  if (hasRun && reads(runsVerifyMerge, true)) return 'merge'
  return reads(readers.runsBoardApprove, hasRun || mayNameApprove(command)) ? 'approve' : undefined
}

// Why `board.py … approve` is refused to every agent: only the user's `/swarm-approve` command runs it.
export const APPROVE_DENIAL = "approve is the user's: they type /swarm-approve accept|close"
export function runsBoardApprove(command: string): boolean {
  if (!MAY_SPELL_APPROVE.test(command)) return false
  // Read by no reader: any text that may spell approve is taken for it, as no reader can say otherwise (a quote-split
  // `boar''d.py … appro''ve` names neither word as typed). Plain text past the cap is let through: spelling a word the
  // shell cannot see takes a quote, a backslash or an expansion, or the word itself. A script it names stays unseen at
  // any length, as it does under the cap (`bash x.sh`).
  if (isOverlong(command)) return true
  const file = 'board.py'
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return true
  for (const { text, words, script } of statements) {
    if (boardCalls(text).some(call => call.action === 'approve')) return true
    const { at: scriptAt, ambiguous } = findScriptAt(words, file, BOARD_PY, expand)
    const runs = scriptAt >= 0
      ? approveAtScript(words, scriptAt, file, expand)
      : approveUnnamed(text, words, script, ambiguous, file, expand)
    if (runs) return true
  }
  return false
}
// The script found at SCRIPT_AT: its action is approve, or may be, and the statement launches it.
function approveAtScript(words: readonly string[], scriptAt: number, file: string, expand: (word: string) => string[]): boolean {
  const action = words[scriptAt + BOARD_ACTION_OFFSET] ?? ''
  return (expand(action).includes('approve') || SPELLED.test(action) || action.includes(UNREAD) ||
      boardActionHidden(words, scriptAt, 'approve', expand)) &&
      Boolean(launches(words.map((word, i) => i === scriptAt ? file : word), file))
}
// No script word found: an ambiguous one, or `-m board`, with approve named or hidden, or approve named in a launch.
function approveUnnamed(text: string, words: readonly string[], script: string, ambiguous: boolean, file: string, expand: (word: string) => string[]): boolean {
  const named = words.some(word => expand(word).includes('approve')) || APPROVE_WORD.test(text)
  return ((ambiguous || (runsModule(words, 'board', expand) && (named || mayHideAction(words)))) && launches(words, file, script) !== undefined) ||
    (named && Boolean(launches(words, file, script)))
}

// Why `verify.py … checks` is refused to every agent: the board's checks waiter alone runs it, with the token it queued.
export const VERIFY_CHECKS_DENIAL = 'Nothing ran: verify.py checks is run by the board alone, for the checks it queued. To run checks again after a timeout or an infrastructure failure, the coordinator runs the board\'s checks action, and checks --stop ends the ones that run. An action this guard cannot read counts as checks: type the run, the project and the action as plain words. A script path in a variable hides what runs: use the board tool, or type the script\'s path plainly. A command that only reads or edits a file naming verify.py is not meant: use Read or Edit for it, or save the script to a file and run that file.'
const VERIFY_SCRIPT = 'verify.py'
// verify.py as a word of its own or a path's last part, never `test_verify.py`.
// verify.py as a word of its own or a path's last part. Matches "verify.py", "/p/scripts/verify.py"; rejects "test_verify.py", "verify.pyc".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5C%2F%29verify%5C.py%24&flags=gm&testString=verify.py%0A%2Fp%2Fscripts%2Fverify.py%0Atest_verify.py%0Averify.pyc
const VERIFY_PY = /(?:^|\/)verify\.py$/
// The word checks or gate alone. Matches "verify.py r p gate"; rejects "gates".
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Achecks%7Cgate%29%5Cb&flags=g&testString=verify.py%20r%20p%20gate%0Agates
const CHECKS_OR_GATE = /\b(?:checks|gate)\b/
/** The actions of verify.py one reader looks for: their words, a quick test a command without them fails, and a word of a script. */
type VerifyActions = { readonly words: readonly string[]; readonly mayName: RegExp; readonly named: RegExp }
// The command names verify, checks or gate, or holds a quote, backslash, glob character or substitution: matches "verify.py r p gate" and "$X"; rejects "ls -la".
// https://regex101.com/?flavor=javascript&regex=verify%7Cchecks%7Cgate%7C%5B%27%22%5C%5C%24%60%2A%3F%5B%7B%5D&flags=g&testString=verify.py%20r%20p%20gate%0A%24X%0Als%20-la
const CHECKS: VerifyActions = { words: ['checks', 'gate'], mayName: /verify|checks|gate|['"\\$`*?[{]/, named: CHECKS_OR_GATE }
// The same for the word merge. Matches "verify.py r p merge" and "$X"; rejects "ls -la".
// https://regex101.com/?flavor=javascript&regex=verify%7Cmerge%7C%5B%27%22%5C%5C%24%60%2A%3F%5B%7B%5D&flags=g&testString=verify.py%20r%20p%20merge%0A%24X%0Als%20-la
const MAY_NAME_MERGE = /verify|merge|['"\\$`*?[{]/
// The word merge alone. Matches "verify.py r p merge"; rejects "merged".
// https://regex101.com/?flavor=javascript&regex=%5Cbmerge%5Cb&flags=g&testString=verify.py%20r%20p%20merge%0Amerged
const MERGE_WORD = /\bmerge\b/
const MERGE: VerifyActions = { words: ['merge'], mayName: MAY_NAME_MERGE, named: MERGE_WORD }
const NAMES_VERIFY = /(?:^|[\s/'"=])verify\.py\b/
// python's -m at the start of a word, alone or at the end of a short-option cluster. Matches "-m", "-Bm", "-mverify";
// rejects "--module", "m". runsModule reads the module from the rest of that word or the next one and compares its last dotted part with name.
// https://regex101.com/?flavor=javascript&regex=%5E-%5BA-Za-z%5D%2Am&flags=gm&testString=-m%0A-Bm%0A-mverify%0A--module%0Am
const RUNS_M_FLAG = /^-[A-Za-z]*m/
const runsModule = (tokens: readonly string[], name: string, expand: (word: string) => string[] = word => [word]): boolean =>
  tokens.some((token, i) => {
    const flag = RUNS_M_FLAG.exec(token)
    if (flag === null) return false
    const mod = token.slice(flag[0].length) || tokens[i + 1] || ''
    return expand(mod).some(value => value.split('.').pop() === name)
  })
// verify.py's positional words up to its action: the run folder, the project folder, the action.
const VERIFY_ACTION_POSITIONALS = 3
// A word a variable, a substitution or a glob may spell or split. Matches "$A", "`x`", "r*", "{a,b}"; rejects "checks".
// https://regex101.com/?flavor=javascript&regex=%5B%24%60*%3F%5B%7B%5D&flags=gm&testString=%24A%0A%60x%60%0Ar*%0A%7Ba%2Cb%7D%0Achecks
const SPELLED = /[$`*?[{]/

/**
 * Whether a command may run `verify.py … checks`, typed out or hidden, read as `hasHiddenBoardLimit` reads a limit.
 * The action is verify.py's third positional word (run, project, action). It counts when it may be `checks`: one xargs
 * may append, a `--` before it (argparse reads past it), or a word up to it that a variable, a substitution or a glob may spell
 * or split, or one left unread. A line with fewer words, or a command that only names the file, runs no checks.
 * A run or project folder the same line holds in a name (`R=/run; verify.py "$R" …`) is read as `heldStatements` spells
 * it. One from an earlier line is not: where the name is read-only that assignment fails, and bash runs the next line
 * with the old value, which unquoted may split into the action too.
 */
export function runsVerifyChecks(command: string): boolean {
  return runsVerifyAction(command, CHECKS)
}
/** Whether a command may run `verify.py … merge`, typed out or hidden, read as `runsVerifyChecks` reads `checks`. */
export function runsVerifyMerge(command: string): boolean {
  return runsVerifyAction(command, MERGE)
}

function runsVerifyAction(command: string, actions: VerifyActions): boolean {
  if (isOverlong(command)) return true
  if (!actions.mayName.test(command)) return false
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return true
  const held = heldStatements(command)
  return statements.some(({ text, arm, words: given, script }, index) => {
    // An rtk form no reader here can place may run the verifier among its words: refused as one.
    const rtk = withoutRtk(given)
    if (rtk.unknown) return true
    const words = rtk.words
    const { at: scriptAt, ambiguous } = findScriptAt(words, VERIFY_SCRIPT, VERIFY_PY, expand)
    const launcher = runsParallel(words, expand) || hasXargs(words, expand)
    // Not a word of its own: `checks` or `gate` in a script that also names verify.py may reach it (`echo … | xargs python3`),
    // and `-m verify` is refused outright, as is a program that runs the verifier without its file's name (`import verify`).
    if (scriptAt < 0) {
      if ((ambiguous || runsModule(words, 'verify', expand) || (launcher && launches(words, VERIFY_SCRIPT, script) !== undefined)) &&
          launches(words, VERIFY_SCRIPT, script) !== undefined) return true
      return (actions.named.test(script) || !NAMES_VERIFY.test(script)) && launches(words, VERIFY_SCRIPT, script) !== undefined
    }
    if (launches(words.map((word, i) => i === scriptAt ? VERIFY_SCRIPT : word), VERIFY_SCRIPT) === undefined) return false
    // GNU parallel and xargs may supply or substitute the action (`parallel ... ::: checks`, `xargs -I A ... A`).
    if (launcher) return true
    const after = words.slice(scriptAt + 1)
    const positionals = after.filter(word => !word.startsWith('-')).slice(0, VERIFY_ACTION_POSITIONALS)
    // A word a variable, a substitution or a glob may spell or split may supply the action (`verify.py $A`); a plain word
    // is one argument, so only the action's own is read (a project folder named `gate` is none).
    const spelled = withoutRtk(withoutRedirects(looseWords(unwrap(held[index] ?? { text, arm }).text)).words)
    const folders = spelled.unknown ? [] : spelled.words.slice(scriptAt + 1).filter(word => !word.startsWith('-')).slice(0, VERIFY_ACTION_POSITIONALS - 1)
    const mayBeChecks = positionals.some((word, i) => word.includes(UNREAD) || SPELLED.test(folders[i] ?? word) ||
      (i === VERIFY_ACTION_POSITIONALS - 1 && actions.words.includes(word)))
    // Any short line without a variable/substitution/glob is not the engine's (`verify.py input.json`).
    if (positionals.length < VERIFY_ACTION_POSITIONALS) return mayBeChecks
    // argparse reads past a `--`, so the action may stand anywhere after it, unless the first three words are plain: they
    // are then the run, the project and the action, and a `--` after them is the action's own.
    return mayBeChecks || (after.includes('--') && after.slice(0, VERIFY_ACTION_POSITIONALS).some(word => word.startsWith('-')))
  })
}

/** The run folder and the candidate of a command that is one plain `verify.py RUN PROJECT merge CANDIDATE …` and nothing else, or undefined. */
export function plainVerifyMerge(command: string): { readonly run: string; readonly candidate: string } | undefined {
  const { statements, isCut, expand } = possibleCommands(command)
  const [only, ...others] = statements
  if (isCut || only === undefined || others.length) return undefined
  const rtk = withoutRtk(only.words)
  if (rtk.unknown) return undefined
  const { at, ambiguous } = findScriptAt(rtk.words, VERIFY_SCRIPT, VERIFY_PY, expand)
  if (ambiguous || at < 0) return undefined
  const [run, , action, candidate] = rtk.words.slice(at + 1)
  return run?.startsWith('/') && action === 'merge' && candidate !== undefined ? { run, candidate } : undefined
}

// A variable's name where it is used. Matches "$PWD" → "PWD" and "${A_1}/x" → "A_1"; rejects "$1" and "$(pwd)".
// https://regex101.com/?flavor=javascript&regex=%5C%24%5C%7B%3F%28%5BA-Za-z_%5D%5Cw%2A%29&flags=g&testString=%24PWD%0A%24%7BA_1%7D%2Fx%0A%241%0A%24%28pwd%29
const VARIABLE_USED = /\$\{?([A-Za-z_]\w*)/g
/** COMMAND with each use of the variables NAMES spelled `checks`, the word that is refused wherever it is the action. */
const spelledChecks = (command: string, names: readonly string[]): string => names.reduce((line, name) =>
  // The uses of the name, here PWD. Matches "$PWD", "${PWD}" and either in double quotes; rejects "$PWDX" and "PWD".
  // https://regex101.com/?flavor=javascript&regex=%22%3F%5C%24%28%3F%3APWD%5Cb%7C%5C%7BPWD%5C%7D%29%22%3F&flags=gm&testString=%24PWD%0A%24%7BPWD%7D%0A%22%24PWD%22%0A%24PWDX%0APWD
  line.replace(new RegExp(`"?\\$(?:${name}\\b|\\{${name}\\})"?`, 'g'), 'checks'), command)
// The most variables a refusal is worked out for: the command is read once more for each.
const UNREAD_NAMED = 4

/**
 * Why a command that `runsVerifyChecks` refuses is refused: the variable that hides its run or project folder, where that
 * alone is the reason, else that the action is, or may be, `checks`. Only the words: the command is refused either way.
 */
export function verifyChecksDenial(command: string): string {
  if (isOverlong(command)) return VERIFY_CHECKS_DENIAL
  try {
    // One the line itself sets is read by its value.
    const names = [...new Set([...command.matchAll(VARIABLE_USED)].map(([, name = '']) => name))].filter(name => !command.includes(`${name}=`))
    if (!names.length || names.length > UNREAD_NAMED || runsVerifyChecks(spelledChecks(command, names))) return VERIFY_CHECKS_DENIAL
    const hiding = names.filter(name => runsVerifyChecks(spelledChecks(command, names.filter(other => other !== name))))
    return `Nothing ran: the run or project folder of verify.py is in a variable this guard cannot read (${hiding.map(name => `$${name}`).join(', ')}): type the folder's path plainly.`
  } catch {
    return VERIFY_CHECKS_DENIAL
  }
}

/** The programs a statement of WORDS may run and where its command word stands, read past its wrappers and past the
 * head of a function's body (`f(){ pgrep`, `function f { pgrep`): the name after `function` and every head word. */
function programsOf(words: readonly string[], expand: (word: string) => readonly string[]): { readonly at: number; readonly names: readonly string[] } {
  const start = executableIndex(words)
  const body = words.slice(start).findIndex((word, i, all) => !FUNCTION_HEAD.test(word) && all[i - 1] !== 'function')
  const at = body < 0 ? words.length : start + body
  return { at, names: expand(words[at] ?? '').map(word => word.replace(/^.*\//, '')) }
}

// The options that hold pkill to processes the caller chose: its own children, or one process group.
// Matches "-P", "-P123", "-g" and "--parent=5"; rejects "-f", "-x" and "--full".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BPg%5D%7C--%28%3F%3Aparent%7Cpgroup%29%28%3F%3A%3D%7C%24%29%29&flags=gm&testString=-P%0A-P123%0A-g%0A--parent%3D5%0A-f%0A-x%0A--full
const PKILL_SCOPED = /^(?:-[Pg]|--(?:parent|pgroup)(?:=|$))/

// The options that turn pkill's match around, so that a scope names what is spared: `-v` alone or in a cluster, and
// `--inverse`, shortened too. A value glued to its option that holds a v (`-usteve`) reads as one and is refused as well.
// Matches "-v", "-fv", "-vP1", "--inverse" and "--inv"; rejects "-P1", "-TERM", "--ignore-case" and "my-v".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BA-Za-z0-9%5D%2Av%7C--in%29&flags=gm&testString=-v%0A-fv%0A-vP1%0A--inverse%0A--inv%0A-P1%0A-TERM%0A--ignore-case%0Amy-v
const PKILL_INVERTED = /^(?:-[A-Za-z0-9]*v|--in)/

/** Whether a command ends processes by name (`killall NAME`, `pkill NAME`): whoever runs them, the user's own app and a
 * teammate's build among them. One held to a parent or a process group is the caller's own, unless its match is inverted. Read off the words alone:
 * the command's text may spell the name in pieces (`p'kill' node`, `P=pk; ${P}ill node`). */
export function killsByName(command: string): boolean {
  if (isOverlong(command)) return true
  const { statements, isCut, expand } = possibleCommands(command)
  const kills = (words: readonly string[]): boolean => {
    const { at, names } = programsOf(words, expand)
    const options = words.slice(at + 1)
    const isScoped = options.some(word => PKILL_SCOPED.test(word)) && !options.flatMap(expand).some(word => PKILL_INVERTED.test(word))
    if (names.includes('killall') || (names.includes('pkill') && !isScoped)) return true
    if (!names.includes('rtk')) return false
    const run = withoutRtk(['rtk', ...options])
    // A form of rtk no reader can place may run any of its words, or one of them as a line (`rtk run -c 'pkill node'`).
    if (run.unknown) return options.some(killsByName)
    return run.words.length <= options.length && kills(run.words)
  }
  return isCut || statements.some(({ words }) => kills(words))
}

/**
 * Whether a command waits on a `pgrep -f` that is not exact (`-x`). Such a pattern matches any command line that
 * contains it, so a wait for `xcodebuild` never ends while an `xcodebuildmcp` server runs.
 * Read off the words of every script the command runs. A wait that depends on the lookup is a loop (`while`, `until`,
 * `for`, `select`) or a function, which can call itself: a `sleep` beside a lookup counts as one when the command opens
 * a loop anywhere or defines a function. A lone `sleep` and a lone lookup with neither are two commands, one look.
 * `-f` counts wherever it stands; `-x` only before the
 * pattern, so one in the pattern, in a comment or in a later command excuses nothing.
 */
export function waitsOnLooseMatch(command: string): boolean {
  if (isOverlong(command)) return true
  // A command cut short while read is refused whole, whatever words it holds: `sleep` still lets it through to that.
  if (!/\b(?:sleep|while|until|for|select)\b/.test(command)) return false
  let loops = false
  let loose = false
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return true
  // A loop opened anywhere, or a function that can call itself, turns a `sleep` beside the lookup into a wait.
  if (/\bsleep\b/.test(command) && LOOP_OR_FUNCTION.test(command)) loops = true
  for (const { text, words } of statements) {
    const { at, names } = programsOf(words, expand)
    // A statement that opens a loop is a wait that can depend on the lookup; a `sleep` beside it is no wait of its own.
    // Matches "while pgrep -f x", "until ! pgrep -f x", "for i in 1 2", "select a in b"; rejects "sleep 1" and "echo while".
    // https://regex101.com/?flavor=javascript&regex=%5E%5Cs%2A%28%3F%3Awhile%7Cuntil%7Cfor%7Cselect%29%5Cb&flags=gm&testString=while%20pgrep%20-f%20x%0Auntil%20%21%20pgrep%20-f%20x%0Afor%20i%20in%201%202%0Aselect%20a%20in%20b%0Asleep%201%0Aecho%20while
    if (/^\s*(?:while|until|for|select)\b/.test(text)) loops = true
    if (names.includes('pgrep') || names.includes('pkill')) {
      let full = false
      let exact = false
      let isPatternSeen = false
      for (let i = at + 1; i < words.length && !words[i]!.startsWith('#'); i++) {
        const word = words[i]!
        if (word === '--') break
        if (isPatternSeen || !/^-./.test(word)) {
          isPatternSeen = true
          continue
        }
        if (word.startsWith('--')) {
          if (word === '--full') full = true
          if (word === '--exact') exact = true
          if (/^--(?:delimiter|pidfile|pgroup|group|session|terminal|euid|uid)$/.test(word)) i++
          continue
        }
        // A cluster read letter by letter: an option that takes a value takes the rest of it (`-ufoo`), or the next word.
        for (let j = 1; j < word.length; j++) {
          if (PGREP_VALUED.includes(word[j]!)) {
            if (j === word.length - 1) i++
            break
          }
          if (word[j] === 'f') full = true
          if (word[j] === 'x') exact = true
        }
      }
      if (full && !exact) loose = true
    }
  }
  return loose && loops
}

// The board commands a member may type in Bash: reading, and its own posts and reports, as the board tool takes
// them. Those that name a member name itself.
const MEMBER_READS = new Set(['show', 'who', 'status', 'plan', 'attention', 'tail'])
const MEMBER_OWN = new Set(['read', 'post', 'verdict', 'ready', 'revise', 'sync', 'handover', 'note'])
// A verifier's own board writes, its posts and its verdicts, and the one of them no other member gives: readiness is
// a worker's, a verdict a verifier's alone.
const VERIFIER_ONLY = new Set(['verdict'])
const VERIFIER_OWN = new Set(['read', 'post', 'handover', 'note', ...VERIFIER_ONLY])
/** Whether WORD's last path part is a glob that FILE's name matches: `board.p?`, `boar*`, `[b]oard.py`. */
const GLOB_WILDCARDS: Readonly<Record<string, string>> = { '*': '.*', '?': '.' }
function globNames(word: string, file: string): boolean {
  // A run of stars is one star to a glob, and each `.*` it would become backtracks against the others: two hundred
  // stars took seconds. "a**b" → "a*b"; "a*b" is unchanged.
  // https://regex101.com/?flavor=javascript&regex=%5C*%2B&flags=g&testString=a**b%0Aa*b
  const stars = word.replace(/^.*\//, '').replace(/\*+/g, '*')
  // A named class inside a set, whose own bracket would end the set early: "[[:alpha:]_]" → "[a_]"; "[a:b]" is unchanged.
  // https://regex101.com/?flavor=javascript&regex=%5C%5B%5B%3A.%3D%5D%5B%5Cw-%5D%2B%5B%3A.%3D%5D%5C%5D&flags=g&testString=%5B%5B%3Aalpha%3A%5D_%5D%0A%5Ba%3Ab%5D
  const base = stars.replace(/\[[:.=][\w-]+[:.=]\]/g, 'a')
  if (!/[*?[]/.test(base)) return false
  // A glob's parts: a bracket set, read as any one character (never too few names), a wildcard, or a character a regex
  // reads as its own. A bracket nothing closes is itself, as the shell has it: `[ -f x ]` was refused as a board command.
  // "[!a-c]x.*?" → "[!a-c]", ".", "*", "?"; "[]b]oard" → "[]b]"; "[" → "["; a plain "x" is no part.
  // https://regex101.com/?flavor=javascript&regex=%5C%5B%5B%21%5E%5D%3F%5C%5D%3F%5B%5E%5C%5D%5D*%5C%5D%7C%5B.%2B%5E%24%7B%7D%28%29%7C%5C%5C%5B%5C%5D%5D%7C%5B*%3F%5D&flags=gm&testString=%5B%21a-c%5Dx.*%3F%0A%5B%5Db%5Doard%0A%5B%0Ax
  const pattern = base.replace(/\[[!^]?\]?[^\]]*\]|[.+^${}()|\\[\]]|[*?]/g, part => GLOB_WILDCARDS[part] ?? (part.length > 1 ? '.' : `\\${part}`))
  return new RegExp(`^${pattern}$`).test(file)
}

// The shell's own folder, the one path a session knows: filled in where a run folder is typed from it.
const PWD_REF = /\$\{PWD\}|\$PWD(?!\w)/g
// A `$PWD` part on its own, in either spelling: the one expansion a session can supply, so never what a refusal names.
const PWD_PART = /^(?:\$\{PWD\}|\$PWD)$/
// What no reading fills in where a run folder is typed: a variable, a substitution or backquote, a glob, or `~`'s home
// folder.
const UNREADABLE_PART = /[$`*?[\]~]/
const PWD = 'PWD'
// A line that may give a command such as `cd` another meaning: an alias or a function. Over-read on a quoted word.
// Matches "alias cd=x", "function cd {", "cd() {"; rejects "cd /p" and "echo $(ls)".
// https://regex101.com/?flavor=javascript&regex=%5Cbalias%5Cb%7C%5Cbfunction%5Cb%7C%5C%28%5Cs%2A%5C%29&flags=gm&testString=alias%20cd%3Dx%0Afunction%20cd%20%7B%0Acd%28%29%20%7B%0Acd%20%2Fp%0Aecho%20%24%28ls%29
const MAY_REDEFINE = /\balias\b|\bfunction\b|\(\s*\)/
/** The first part of DIR that cannot be read, or undefined when every part of it is literal. `$PWD` is the session's
 * own folder while TRUSTED, which the caller alone knows, and a refusal names the part that stopped it rather than the
 * whole folder typed from it. */
function unreadablePart(dir: string, trusted: boolean): string | undefined {
  return dir.split('/').find(part => !(trusted && PWD_PART.test(part)) && UNREADABLE_PART.test(part))
}
// A variable or substitution as a quoted word still expands it: its name, where it has one, else the `$` alone.
const QUOTED_EXPANSION = /^\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*\})/
/**
 * What a double-quoted run TYPED holds that the shell still expands, from its opening quote at FROM, and the index past
 * its closing quote. An escaped character and a backquote stand as written; everything else is a double quote's.
 */
function quotedSyntax(typed: string, from: number): { text: string; next: number } {
  let text = ''
  let i = from + 1
  for (; i < typed.length && typed.charAt(i) !== '"'; i++) {
    if (typed.charAt(i) === '\\') i++
    else if (typed.charAt(i) === '$') text += QUOTED_EXPANSION.exec(typed.slice(i))?.[0] ?? '$'
    else if (typed.charAt(i) === '`') text += typed.charAt(i)
  }
  return { text, next: i + 1 }
}
/**
 * TYPED with every character the shell leaves alone taken out: what a quote or an escape holds stands for itself, so it
 * stays here only where a double quote still expands it, and the rest is what the shell would fill in.
 */
function shellSyntax(typed: string): string {
  let out = ''
  let i = 0
  while (i < typed.length) {
    const ch = typed.charAt(i)
    if (ch === '\'') {
      const end = typed.indexOf('\'', i + 1)
      i = end < 0 ? typed.length : end + 1
    } else if (ch === '\\') {
      i += 2
    } else if (ch === '"') {
      const quoted = quotedSyntax(typed, i)
      out += quoted.text
      i = quoted.next
    } else {
      out += ch
      i++
    }
  }
  return out
}
/**
 * Whether any `$PWD` a word TYPED names stays literal: inside single quotes, or escaped, the shell leaves it as text,
 * and the folder is then one named `$PWD` rather than the session's own folder. Where that is so the word is refused:
 * filling it in would authorize a path the shell never opens.
 */
function literalPwd(typed: string): boolean {
  return (typed.match(PWD_REF)?.length ?? 0) > (shellSyntax(typed).match(PWD_REF)?.length ?? 0)
}
/**
 * The first thing a run folder TYPED names that the shell expands, or undefined when every part of it is literal. The
 * word is read as the shell reads it: a quoted or escaped character stands for itself (`'app/[id]'`, `"[work]"`), while a
 * variable, a substitution, an unquoted glob or a `~` stays the shell's to fill in. `$PWD` is taken out here and judged
 * by the caller, which alone knows the session's own folder.
 */
function unreadableTyped(typed: string): string | undefined {
  return UNREADABLE_PART.exec(shellSyntax(typed).replaceAll(PWD_REF, ''))?.[0]
}

/**
 * Why a member's Bash command acts as another or as the coordinator, or undefined. Read off every script the command
 * runs (its substitutions, `sh -c`, `eval`), through `cd …&&`, env prefixes and python's flags. A board or verify
 * command whose subcommand or name a variable, a substitution or a wrapper hides is refused, not guessed.
 */
export function actsAsAnother(
  command: string,
  name: string,
  member: Roster[string],
  authorizedDir?: string | string[],
  cwd?: string,
): string | undefined {
  const isVerifier = member.role === 'verifier'
  // The run folder, and any other spelling of it the caller resolved (its real path, where a symlink leads to it).
  const authorized = new Set([authorizedDir ?? []].flat().map(normalizePath))
  const canonicalAuth = [...authorized][0]
  const unread = (script: string) => `a ${script} command is checked only when its subcommand and name are typed plainly: no wrapper, variable or substitution in them. ${script === 'board' ? 'Use the board tool, or type' : 'Type'} the script's path plainly`
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return unread('board')
  const held = heldStatements(command)
  // `cd` to the folder the shell is already in moves nothing, whether it works or not: seen four times in one run,
  // `cd "<project root>"; python3 …/board.py .swarm/<run> status`. TEMP_DIR as the temporary folder keeps `$TMPDIR/x` unequal.
  const staysPut = (stmt: Statement): boolean => Boolean(cwd) && !MAY_REDEFINE.test(command) && plainCd(stmt, TEMP_DIR) === cwd
  // A `$PWD` is only the session's own folder while nothing on the line rebinds it (`read PWD`, `export "PWD=/x"`).
  const hasChdir = setsInHeredoc(command) || statements.some(({ words, ...stmt }) => {
    if (mayRebind(stmt, PWD)) return true
    if (staysPut(stmt)) return false
    const { text } = stmt
    // Every command the word may stand for, and a word whose variable or substitution cannot be filled in may be `cd`.
    const named = expand(words[executableIndex(words)] ?? '')
    if (named.some(name => /[$`]/.test(name) || DIR_COMMANDS.has(name.replace(/^.*\//, '')))) return true
    // `words` has the wrappers taken off (unwrap): a wrapper's folder option is read off the statement as typed, before
    // the script. Over-read (`env -i` counts): a relative run folder is then refused, and an absolute one never is.
    const typed = looseWords(text)
    const script = typed.findIndex(word => /(?:^|\/)(?:board|verify)\.py$/.test(word))
    const before = typed.slice(0, script < 0 ? typed.length : script)
    return before.some(word => /^(?:.*\/)?(?:env|sudo|doas)$/.test(word)) &&
      // A flag that moves the working folder or the user: "-uC/tmp", "--chdir=/tmp", "--login"; "-u" alone is neither. The
      // letters before the first C, D or i exclude those three, so each word is read one way only (S5852).
      // https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BA-BE-Za-hj-z%5D%2A%5BCDi%5D.%2A%7C--chdir%28%3F%3A%3D.%2A%29%3F%7C--login%29%24&flags=gm&testString=-uC%2Ftmp%0A--chdir%3D%2Ftmp%0A-u
      before.some(word => /^(?:-[A-BE-Za-hj-z]*[CDi].*|--chdir(?:=.*)?|--login)$/.test(word))
  })
  // `$PWD` is the shell's own folder, which the session knows. After a `cd`, a wrapper's folder flag or an assignment
  // to `PWD` itself it is no longer that folder, so the word stays as typed and is refused below.
  const fillPwd = (rawDir: string): string => (cwd && !hasChdir ? rawDir.replaceAll(PWD_REF, () => cwd) : rawDir)
  // TYPED is DIR as the member wrote it, quotes and all: what the shell would still expand is read off that, never off
  // the folder it decodes to, so a run folder named `[work]` is its own name when quoted and a glob when it is not.
  const resolveTargetDir = (rawDir: string | undefined, typedDir?: string): string | undefined => {
    if (!rawDir) return undefined
    // Every part must be literal as typed: a run folder read through a variable, a substitution, a glob or `~` is not
    // this member's run whatever it resolves to.
    if (unreadableTyped(typedDir ?? rawDir)) return undefined
    // A `$PWD` the shell does not expand names a folder called `$PWD`: filling it in would authorize another path.
    if (literalPwd(typedDir ?? rawDir)) return undefined
    const filled = fillPwd(rawDir)
    // Reject parent traversal after a non-.. segment (symlink/../target can resolve differently from lexical normalization).
    if (/(?:^|\/)(?!\.\.(?:\/|$))[^/]+\/\.\.(?:\/|$)/.test(filled)) return undefined
    if (filled.startsWith('/')) return normalizePath(filled)
    if (!cwd || hasChdir) return undefined
    return normalizePath(`${cwd}/${filled}`)
  }
  // The run-folder refusal, naming the part of it this could not read: `$PWD/.swarm/<run>` is one run folder, and
  // `$PWD/$B` is that with an unknown word in it, so the member is told which one it typed.
  const ownRunDenial = (what: string, dir: string | undefined, typedDir?: string): string => {
    const allowed = `@${name} may only access its own run, typed as its absolute path (${canonicalAuth})`
    // The `$PWD` form is offered only where it resolves: with no folder of its own known, one a `cd` may have moved, or
    // a `$PWD` the shell keeps literal.
    const pwdTrusted = Boolean(cwd) && !hasChdir && !literalPwd(typedDir ?? dir ?? '')
    const hint = pwdTrusted ? ", or as $PWD/<path> from the shell's own folder" : ''
    const part = unreadablePart(dir ?? '', pwdTrusted)
    if (part) return `${what} targets "${dir}", and "${part}" in it cannot be read: ${allowed}${hint}`
    return `${what} targets "${dir ?? '?'}", and ${allowed}`
  }
  for (const [index, { text, arm, script, unread: isUnread }] of statements.entries()) {
    // A substitution that never closes runs what this cannot list.
    if (isUnread && /\b(?:board|verify)\.py\b/.test(script)) return unread(/\bboard\.py\b/.test(script) ? 'board' : 'verify')
    const words = looseWords(unwrap({ text, arm }).text)
    // A word this cannot read for sure may name either script, or a member.
    if (words.some(word => word.includes(UNREAD))) return unread('board')
    const call = boardCalls(text)[0]
    // The statement with the folders its own line holds in a name spelled out: read for the run folder, nothing else.
    const spelled = held[index]?.text ?? text
    const atCommand = executableIndex(words)
    targets: for (const target of ['board', 'verify']) {
      const file = `${target}.py`
      if (launches(words, file, command)) continue
      // Each way the variables may fill the words in, every value a variable was given tried.
      let readings: string[][] = [[]]
      for (const [index, word] of words.entries()) {
        const values = expand(word).flatMap(value => index === atCommand && value !== word && /\s/.test(value)
          ? [looseWords(value)] : [[value]]).map(value => value.map(part => globNames(part, file) ? file : part))
        // One value extends each reading in place: copied per word, a long line cost the square of its words.
        if (values.length === 1) for (const reading of readings) reading.push(...values[0]!)
        else readings = readings.flatMap(reading => values.map(value => [...reading, ...value]))
        // ponytail: past 64 readings they are not tried one by one; refused when the command, or any value a word
        // of it may take, names the script
        if (readings.length > 64) {
          if (command.includes(target) || words.some(one => expand(one).some(value =>
            looseWords(value).some(part => part.includes(target) || globNames(part, file))))) return unread(target)
          continue targets
        }
      }
      if (readings.some(reading => launches(reading, file))) return unread(target)
    }
    // A board command typed plainly, run so that more may follow it (`python3 -i`), runs what this cannot read.
    if (call && launches(words, 'board.py', command) === 'other') return unread('board')
    if (call) {
      const { dir, typedDir } = boardCalls(spelled)[0] ?? call
      if (canonicalAuth && !authorized.has(resolveTargetDir(dir, typedDir) ?? '')) {
        return ownRunDenial(`the board's ${call.action}`, dir, typedDir)
      }
      if (MEMBER_READS.has(call.action)) continue
      const own = isVerifier ? VERIFIER_OWN.has(call.action) : MEMBER_OWN.has(call.action) && !VERIFIER_ONLY.has(call.action)
      if (!own && VERIFIER_ONLY.has(call.action)) return `the board's ${call.action} is a verifier's alone`
      if (!own) return `the board's ${call.action} is the coordinator's${isVerifier && MEMBER_OWN.has(call.action) ? ', and a verifier reports with verdict' : ''}`
      if (call.subarg === undefined) return `the board's ${call.action} names nobody this can read: type @${name}'s name right after ${call.action}, before any flag`
      if (call.subarg !== name) return `the board's ${call.action} names @${call.subarg}, and @${name} acts only as itself`
    } else if (launches(words, 'board.py', command)) return unread('board')
    const verify = launches(words, 'verify.py', command)
    if (!verify) continue
    const cleanWords = withoutRedirects(words).words
    const at = cleanWords.findIndex(word => VERIFY_PY.test(word))
    // Run some other way (python -c, a module, a program from its input), its words are not the ones it gets.
    if (verify === 'other' || at < 0) return unread('verify')
    const verifyDir = withoutRedirects(looseWords(unwrap({ text: spelled, arm }).text)).words[at + 1]
    // The word is decoded here, where a quoted or escaped `$PWD` reads as an expanding one: refused wherever the
    // statement keeps a `$PWD` literal, which is the only way a quoted one reaches this point.
    const named = verifyDir !== undefined && (verifyDir.includes('$PWD') || verifyDir.includes('${PWD}'))
    if (named && literalPwd(text)) return unread('verify')
    const action = cleanWords.slice(at + 3).find(word => !word.startsWith('-'))
    if (action === 'checks') return VERIFY_CHECKS_DENIAL
    if (action === undefined || !['prepare', 'test', 'accept', 'commit', 'merge', 'recover-index'].includes(action)) return unread('verify')
    if (canonicalAuth && !authorized.has(resolveTargetDir(verifyDir) ?? '')) {
      return ownRunDenial(`verify.py ${action}`, verifyDir)
    }
    // A verifier tests a candidate under its own name; preparing, accepting and committing candidates is the coordinator's.
    let tester: string | undefined
    if (action === 'test') {
      const positionals: string[] = []
      for (let i = cleanWords.indexOf(action, at + 3) + 1; i < cleanWords.length; i++) {
        const word = cleanWords[i]!
        if (word === '--') {
          positionals.push(...cleanWords.slice(i + 1))
          break
        }
        if (word === '--timeout') {
          i++
          continue
        }
        if (word.startsWith('-')) continue
        positionals.push(word)
      }
      tester = positionals[1]
    }
    if (!isVerifier || action !== 'test') return `verify.py ${action} is ${action === 'test' ? "a verifier's" : "the coordinator's"}`
    if (tester?.replace(/^@/, '').toLowerCase() !== name) return `verify.py test names @${tester ?? '?'}, and @${name} tests only as itself`
  }
  return undefined
}

const CAP_GIT_SUBCOMMANDS: ReadonlySet<string> = new Set(['add', 'commit', 'status', 'diff', 'log', 'show', 'rev-parse'])

// The git options that write a file or run a program, whole or cut short: "--output=x", "--outp", "--ext-diff".
const GIT_WRITES: readonly string[] = ['--output', '--ext-diff']
// The marks an expansion may turn into another option or a program run (zsh's `*(e:…:)` glob qualifier) where no quote
// holds them, and those that expand inside double quotes too.
const GIT_GLOBS = '*?[{('
const GIT_SPELLED = '$`'
const ANSI_QUOTE = "$'"
/** Whether a git statement TEXT holds an expansion the shell still makes: `"fix (parser)"` holds none, `src/*(e:x:)` and `"$X"` do. */
function gitExpands(text: string): boolean {
  // `expandingSigns` does not read `$'…'`: there every mark counts, quoted or not.
  if (text.includes(ANSI_QUOTE)) return shellWords(text).some(word => [...GIT_GLOBS + GIT_SPELLED].some(mark => word.includes(mark)))
  const quoted = expandingSigns(text, GIT_GLOBS, true)
  return expandingSigns(text, GIT_SPELLED).size > 0 || [...expandingSigns(text, GIT_GLOBS)].some(at => !quoted.has(at))
}
const capGitWordAllowed = (word: string): boolean => !GIT_WRITES.some(option => isLongOption(word, option)) && !word.includes(UNREAD)

/** One statement of a capped member's command: plain git land/inspect, or one own board call that `isSafeBoard` accepts. */
function capStatementAllowed(stmt: Statement, name: string, authorizedDir: string | undefined, isSafeBoard: (segment: string) => boolean, cwd?: string): boolean {
  // A redirect to /dev/null writes nothing, as `hasOutputRedirect` reads it (every other target was refused before this
  // was asked), so the statement is still the one it is. A pipe hands its output to another command, which is refused.
  if (stmt.unread || (stmt.inner?.length ?? 0) > 0 || stmt.next === '|') return false
  const words = shellWords(stmt.text)
  if (words.length === 0) return false
  if (words[0] === 'git') return CAP_GIT_SUBCOMMANDS.has(words[1] ?? '') && words.slice(2).every(capGitWordAllowed) && !gitExpands(stmt.text)
  return boardCalls(stmt.text).length === 1 &&
    actsAsAnother(stmt.text, name, { last_read_seq: 0 }, authorizedDir, cwd) === undefined &&
    isSafeBoard(stmt.text)
}

/**
 * Whether a non-read-only member at its context cap may run COMMAND (plain git land/inspect or one safe own board call
 * per segment). `isSafeBoard` pins the board script and its actions (`isSafeMemberBoardBash`); without it no board call passes.
 * `cwd` is the shared checkout a relative run folder is read from, as `memberCall` gives it; none for an isolated member.
 */
export function capAllows(command: string, name: string, authorizedDir?: string, isSafeBoard: (segment: string) => boolean = () => false, cwd?: string): boolean {
  try {
    if (!command.trim() || substitutions(command).length > 0 || hasOutputRedirect(command)) return false
    const statements = scanShell(command)
    return statements.length > 0 && statements.every(stmt => capStatementAllowed(stmt, name, authorizedDir, isSafeBoard, cwd))
  } catch {
    return false
  }
}
