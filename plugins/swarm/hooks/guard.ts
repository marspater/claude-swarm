// The shared-checkout commit guard and the member's board-command identity check: what a Bash command runs, read
// as the shell runs it. Needs the engine only for the file system and git.
import type { EngineInterface } from 'claude-code'

import { RTK_FILTERS, RTK_OWN, ansiQuoteEnd, boardCalls, CASE_PATTERN, closesAfter, COMMAND_CAP, COMMITTING, heldBoardNames, isOverlong, PRINTERS, printersMayRun, GIT_BUILTINS, hasOutputRedirect, launches, makesCommit, NAMES_COMMIT, type ParsedBoardCall, QUOTED_CHAR, QUOTED_LITERALS, guardedQuoteEnd, RUNNERS, runsHeldInitStatement, scanShell, scriptIndex, scriptsRun, shellLaunch, SHELLS, shellWords, suCommand, type Statement, substitutions, TRAILING_SLASHES, UNREAD, unwrap, withoutRedirects } from './command'
import { pathCovers, type Roster } from './roster'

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
// into a script for `sh -c`, unless the option in `exec` is given (watch).
type Wrapper = {
  valued: string; flags?: string; long?: Record<string, boolean>; operands?: number; inShell?: true
  chdir?: string; away?: string; split?: string; fromStdin?: true; joins?: true; exec?: string
}
const PREFIXES = new Map<string, Wrapper>([
  ['time', { valued: 'of', inShell: true }], ['command', { valued: '', inShell: true }], ['builtin', { valued: '', inShell: true }], ['exec', { valued: 'a' }],
  ['nohup', { valued: '' }],
  ['env', { valued: 'uCSP', long: { chdir: true, 'split-string': true, unset: true, ignore_environment: false, 'ignore-environment': false, null: false, debug: false }, chdir: 'C', split: 'S' }],
  ['nice', { valued: 'n', flags: '0123456789', long: { adjustment: true } }],
  ['timeout', { valued: 'sk', flags: 'v', long: { signal: true, 'kill-after': true, foreground: false, 'preserve-status': false, verbose: false }, operands: 1 }],
  ['xcrun', { valued: '', flags: 'rlnkv', long: { sdk: true, toolchain: true, run: false, log: false, 'no-cache': false, 'kill-cache': false, verbose: false } }],
  ['stdbuf', { valued: 'ioe', flags: '', long: { input: true, output: true, error: true } }],
  ['caffeinate', { valued: 'tw', flags: 'dimsu' }],
  ['sudo', { valued: 'ugCDhprtTU', flags: 'AbBEeHiKklnPSsVv', chdir: 'D', away: 'i', long: {
    user: true, group: true, 'close-from': true, chdir: true, host: true, prompt: true, role: true, type: true, 'command-timeout': true,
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
// Commands that print or read their words, or set the shell's own state, and run none of them.
const INERT = new Set(['echo', 'printf', 'cat', 'grep', 'egrep', 'fgrep', 'rg', 'ls', 'test', '[', '[[', 'true', 'false', ':', 'type', 'which',
  'man', 'head', 'tail', 'wc', 'export', 'declare', 'typeset', 'local', 'readonly', 'set', 'unset', 'read', 'shift', 'let', 'shopt', 'wait'])
/**
 * True when a shared writer's command may make a commit in the shared checkout: `git commit` and the other commands
 * that make one (see makesCommit), however the command quotes, wraps, nests or routes them. A part it cannot read
 * for sure is a commit when it names one.
 */
export async function commitsInSharedCheckout($: EngineInterface, command: string, checkout: string): Promise<boolean> {
  // Compared as the file system names them: the run folder and a `cd` may spell one checkout two ways.
  return inspectBash($, command, await resolveRealPath($, checkout))
}

type CheckLimit = (call: ParsedBoardCall, target: string | undefined) => Promise<boolean>

/** Check relative board limits from every directory in which Bash might reach them. */
export async function blocksRelativeBoardLimit($: EngineInterface, command: string, check: CheckLimit): Promise<boolean> {
  const cwd = await $.session.cwd().catch(() => '')
  return cwd ? inspectBash($, command, cwd, check) : true
}

async function inspectBash($: EngineInterface, command: string, cwd: string, checkLimit?: CheckLimit): Promise<boolean> {
  if (isOverlong(command)) return true
  const directoryAfter = (current: string | undefined, path?: string) => {
    // A path the shell expands (`$PWD`, `~`, a glob) leads where this cannot tell: it may be the checkout.
    if (path === undefined || path === '_' || UNRESOLVED_PATH.test(path)) return undefined
    if (!path || path === '.' || path === './') return current
    if (path.startsWith('/')) return normalizePath(path)
    return current && normalizePath(`${current}/${path}`)
  }
  const roots = new Map<string, Promise<string | undefined>>()
  const checkoutRoot = (dir: string) => {
    const found = roots.get(dir) ?? $.process.run(['git', '-C', dir, 'rev-parse', '--show-toplevel'], { timeoutMs: 5000 })
      .then(result => {
        const root = result.stdout.replace(/\r?\n$/, '')
        return result.exitCode === 0 && root.startsWith('/') ? resolveRealPath($, root) : undefined
      }, () => undefined)
    roots.set(dir, found)
    return found
  }
  const insideCheckout = async (given: string | undefined) => {
    if (given === undefined) return true
    const dir = await resolveRealPath($, given)
    if (dir === cwd) return true
    const [root, target] = await Promise.all([checkoutRoot(cwd), checkoutRoot(dir)])
    if (root && target) return root === target
    if (root) return dir === root || dir.startsWith(`${root}/`)
    if (!dir.startsWith(`${cwd}/`)) return cwd.startsWith(`${dir}/`)
    // If Git cannot answer, preserve the linked-worktree fallback inside the project.
    const name = /^\/\.claude\/worktrees\/([^/]+)/.exec(dir.slice(cwd.length))?.[1]
    if (name === undefined) return true
    const link = await $.fs.read(`${cwd}/.claude/worktrees/${name}/.git`).catch(() => '')
    return !/^gitdir:\s*\S/.test(link.trim())
  }
  // Where the shell may be: `undefined` stands for a folder this cannot tell, which may be the checkout.
  type Dirs = Set<string | undefined>
  const union = (...sets: Dirs[]): Dirs => new Set(sets.flatMap(set => [...set]))
  const UNKNOWN: Dirs = new Set([undefined])
  // A repository named by GIT_DIR or GIT_WORK_TREE anywhere in the command (an export, a declare, a prefix) cannot
  // be told from the folder: every commit in it is refused. Config given in the environment may define aliases.
  const isNamedElsewhere = /\bGIT_(?:DIR|WORK_TREE)=/.test(command)
  // A `-c` or `--config-env` setting of include.* or includeIf.*, which loads config from a file, anywhere in the
  // command: read off the setting itself, not off what precedes it, so a quoted `;` in an earlier value hides nothing.
  // Matches "git -c 'user.name=a;b' -c include.path=/tmp/x ship", "-c 'includeIf.gitdir:/r/.path=…'" and
  // "--config-env=include.path=V"; rejects "git -c user.name=a status". Over-reads another tool's `-c include.x`: refused.
  // https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%5Cs%27%22%5D%29%28%3F%3A-c%5Cs%2A%7C--config-env%5B%3D%5Cs%5D%2B%29%5B%27%22%5D%3Finclude%28%3F%3Aif%29%3F%5C.&flags=gim&testString=git%20-c%20%27user.name%3Da%3Bb%27%20-c%20include.path%3D%2Ftmp%2Fx%20ship%0Agit%20-c%20%27includeIf.gitdir%3A%2Fr%2F.path%3D%2Ftmp%2Fx%27%20ship%0Agit%20--config-env%3Dinclude.path%3DV%20ship%0Agit%20-c%20user.name%3Da%20status
  // Each redirection's target as one shell word, quotes and escapes included, so a space in a path hides nothing:
  // 'echo x >> "/repo with spaces/.git/config"; ls >| out' → "", '"/repo with spaces/.git/config"', "out", and
  // "> /r\ s/.gitconfig" → "/r\ s/.gitconfig". A target is config when it holds `config` ending a word: ".git/config"
  // yes, "configs" no.
  // https://regex101.com/?flavor=javascript&regex=%3E%5C%7C%3F%5Cs%2A%28%28%3F%3A%22%5B%5E%22%5D%2A%22%7C%27%5B%5E%27%5D%2A%27%7C%5C%5C.%7C%5B%5E%5Cs%3B%7C%26%3E%22%27%5C%5C%5D%29%2A%29&flags=gm&testString=echo%20x%20%3E%3E%20%22%2Frepo%20with%20spaces%2F.git%2Fconfig%22%3B%20ls%20%3E%7C%20out%0Aecho%20x%20%3E%20%2Fr%5C%20s%2F.gitconfig
  // https://regex101.com/?flavor=javascript&regex=config%5Cb&flags=gim&testString=.git%2Fconfig%0Aconfigs
  const isConfiguredElsewhere = /\b(?:GIT_CONFIG_(?:COUNT|PARAMETERS|KEY_\d+|VALUE_\d+|GLOBAL|SYSTEM)|HOME|XDG_CONFIG_HOME)=/.test(command) || (/\bgit\b/.test(command) && /(?:^|[\s'"])(?:-c\s*|--config-env[=\s]+)['"]?include(?:if)?\./i.test(command)) || /\bgit\s+config\b/.test(command) || Array.from(command.matchAll(/>\|?\s*((?:"[^"]*"|'[^']*'|\\.|[^\s;|&>"'\\])*)/g), m => m[1]!).some(target => /config\b/i.test(target))
  // What the command's own assignments give its variables (`C='git commit -m x'`), read off its statements, not off
  // heredoc bodies or comments: a variable one of them names may stand for a commit.
  const values = new Map<string, string[]>()
  const scripts = scriptsRun(command)
  // Scripts left unread may give any variable a commit.
  const isCut = scripts.includes(UNREAD)
  for (const script of scripts) {
    for (const { text } of scanShell(script)) {
      for (const word of shellWords(text)) {
        const [, key, value] = /^([A-Za-z_]\w*)=([\s\S]*)$/.exec(word) ?? []
        if (key) values.set(key, [...values.get(key) ?? [], value!])
      }
    }
  }
  const viaVariable = (text: string) => isCut ? /\$\{?[A-Za-z_]/.test(text) : [...text.matchAll(/\$\{?([A-Za-z_]\w*)/g)].some(([, key]) => (values.get(key!) ?? []).some(value => NAMES_COMMIT.test(`git ${value}`) || value.includes(UNREAD)))
  // Words this cannot read (a variable, a substitution, a placeholder) that may stand for a commit: one of the words
  // beside them names one, or a variable among them was given one.
  const mayCommit = (words: readonly string[]) => words.some(word => COMMITTING.includes(word)) || viaVariable(words.join(' '))
  const namesDirectCommit = new RegExp(`\\bgit\\s+(?:${COMMITTING.join('|')})\\b`)
  // Aliases the command itself sets with `git config alias.<name> <value>`, and the functions it defines.
  const aliases = new Map<string, string>()
  const functions = new Set<string>()
  // Shell aliases the command defines (`alias g=git`): a later command named by one runs its text.
  const shellAliases = new Map<string, string>()
  // What `git <sub>` stands for in `dir`: the alias's text, '' for none, undefined when it cannot be told.
  const configured = new Map<string, Promise<string | undefined>>()
  const aliasOf = (sub: string, dir: string | undefined): Promise<string | undefined> => {
    if (aliases.has(sub)) return Promise.resolve(aliases.get(sub))
    if (isConfiguredElsewhere) return Promise.resolve(undefined)
    const key = `${dir ?? cwd}\0${sub}`
    const asked = configured.get(key) ?? $.process.run(['git', '-C', dir ?? cwd, 'config', '--get', `alias.${sub}`], { timeoutMs: 5000 })
      // git answers 1 for a name with no alias.
      .then(answer => answer.exitCode === 0 ? answer.stdout.trim() : answer.exitCode === 1 ? '' : undefined, () => undefined)
    configured.set(key, asked)
    return asked
  }
  type End = { hit: boolean; ok: Dirs; failed: Dirs }
  const HIT: End = { hit: true, ok: UNKNOWN, failed: UNKNOWN }
  // `git <args>` run from each of `from`, with what came before it on its line (`env`, `xargs`).
  const git = async (args: readonly string[], from: Dirs, isElsewhereAlready: boolean, fromStdin: boolean, depth: number, hops = 0): Promise<boolean> => {
    for (const dir of from) {
      let gitDir = dir
      let isMoved = isElsewhereAlready
      // Aliases this command line gives with -c (undefined for one taken from the environment by --config-env).
      const given = new Map<string, string | undefined>()
      let i = 0
      for (; i < args.length; i++) {
        const tok = args[i]!
        if (tok.startsWith('-C')) gitDir = directoryAfter(gitDir, tok === '-C' ? args[++i] : tok.slice(2))
        else if (/^--(?:git-dir|work-tree)(?:=|$)/.test(tok)) {
          isMoved = true
          if (!tok.includes('=')) i++
        } else if (tok === '-c' || tok === '--config-env' || tok.startsWith('--config-env=')) {
          const value = tok.includes('=') ? tok.slice('--config-env='.length) : args[++i] ?? ''
          const alias = /^alias\.([^=]+)=([\s\S]*)$/i.exec(value)
          if (alias) given.set(alias[1]!.toLowerCase(), tok === '-c' ? alias[2] : undefined)
        } else if (tok.startsWith('-c')) {
          return false // Git rejects an attached -c argument before dispatching a subcommand.
        } else if (['--namespace', '--super-prefix', '--attr-source', '--exec-path', '--list-cmds'].includes(tok)) i++
        else if (!tok.startsWith('-')) break
      }
      const sub = args[i]
      const rest = args.slice(i + 1)
      const inside = async () => isMoved || await insideCheckout(gitDir)
      if (sub === undefined) {
        // `xargs git` takes its command from its input.
        if (fromStdin && await inside()) return true
        continue
      }
      if (sub === 'config') {
        // `git config [options] [set] alias.<name> <value>`: what a later `git <name>` in this command runs. The key
        // is found by its name, not its place: an option's value (`--file .git/config`) stands before it.
        const words = rest.filter(word => !word.startsWith('-'))
        const at = words.findIndex(word => /^alias\./i.test(word))
        const value = at < 0 ? undefined : words[at + 1]
        if (at >= 0 && value !== undefined) aliases.set(words[at]!.slice(6).toLowerCase(), value)
        continue
      }
      if (makesCommit(sub, rest)) {
        if (await inside()) return true
        continue
      }
      // Git lets no alias stand for one of its own commands.
      if (GIT_BUILTINS.has(sub) || ['merge', 'cherry-pick', 'revert', 'am', 'rebase', 'pull'].includes(sub)) continue
      // A command word that is no plain name (`{}` under xargs or find, a glob) is filled in later: it may be any.
      if (fromStdin || !/^[a-z][a-z0-9-]*$/.test(sub) || hops > 4) {
        if (await inside()) return true
        continue
      }
      const alias = given.has(sub) ? given.get(sub) : await aliasOf(sub, gitDir)
      if (alias === undefined) {
        if (await inside()) return true
      } else if (alias.startsWith('!')) {
        // A shell alias runs at the top of the repository, which may be the checkout.
        if ((await run(alias.slice(1), new Set([isMoved ? undefined : gitDir]), depth + 1)).hit) return true
      } else if (alias !== '') {
        if (await git([...shellWords(alias), ...rest], new Set([gitDir]), isMoved, false, depth, hops + 1)) return true
      }
    }
    return false
  }
  // One simple command, its words read as the shell runs them (`"git" commit`, `\git commit` and `git "commit"` are
  // all a commit), run from `here`. `isChildAlready`: it runs as a process of its own, so a cd there moves nothing.
  const simple = async (input: readonly string[], here: Dirs, depth: number, isChildAlready = false, text = ''): Promise<End> => {
    const rtk = withoutRtk(input)
    // An rtk form no reader here can place may run any of its words, a commit among them: refused as one.
    if (rtk.unknown) return HIT
    const words = [...rtk.words]
    // A repository named by --git-dir, --work-tree or their variables cannot be told from the folder: refused.
    let isElsewhere = isNamedElsewhere
    let isChild = isChildAlready
    let fromStdin = false
    // Folders a wrapper moves the command to, in order, `undefined` for one this cannot tell.
    const chdirs: Array<string | undefined> = []
    let unreadWrapper = false
    let at = 0
    // What stands before the command, read off the words: env's options change the folder and split a command line.
    prefixes: for (let word = words[at]; word !== undefined; word = words[at]) {
      if (/^\d*(?:[<>]|&>)/.test(word)) {
        // A redirection before the command: its target goes with it.
        at += /^\d*(?:[<>]+|&>+)&?$/.test(word) ? 2 : 1
      } else if (/^[A-Za-z_]\w*=/.test(word)) {
        if (/^GIT_(?:DIR|WORK_TREE)=/.test(word)) isElsewhere = true
        at++
      } else if (PREFIXES.has(word.replace(/^.*\//, ''))) {
        const prefix = word.replace(/^.*\//, '')
        const wrapper = PREFIXES.get(prefix)!
        const { valued, flags, long: longs, operands = 0 } = wrapper
        if (!wrapper.inShell) isChild = true
        if (wrapper.fromStdin) fromStdin = true
        const start = at
        let exec = false
        let flockScript: string | undefined
        for (at++; words[at]?.startsWith('-') && (words[at] !== '-' || prefix === 'env');) {
          const flag = words[at++]!
          if (flag === '--') break
          const [, longName = '', attached] = /^--([^=]+)(?:=([\s\S]*))?$/.exec(flag) ?? []
          const index = flag.startsWith('--') ? -1 : [...flag.slice(1)].findIndex(ch => valued.includes(ch))
          // A strict wrapper's option it does not list: the command is left unread, and judged as an unknown one.
          const isUnread = flag.startsWith('--')
            ? longs !== undefined && !(longName in longs)
            : flags !== undefined && [...flag.slice(1, index < 0 ? undefined : index + 1)].some(ch => !flags.includes(ch))
          if (isUnread) {
            unreadWrapper = true
            at = start
            break prefixes
          }
          const cluster = flag.startsWith('--') ? '' : flag.slice(1, index < 0 ? undefined : index)
          if ((wrapper.away && [...cluster].some(ch => wrapper.away!.includes(ch))) || (prefix === 'sudo' && longName === 'login')) chdirs.push(undefined)
          if ((wrapper.exec && [...cluster].some(ch => wrapper.exec!.includes(ch))) || (wrapper.joins && longName === 'exec')) exec = true
          if (flag.startsWith('--')) {
            if (longs?.[longName]) {
              const value = attached ?? words[at++]
              if (value === undefined) break
              if (longName === 'chdir') chdirs.push(value)
              if (longName === 'split-string') words.splice(at, 0, ...shellWords(value))
              if (prefix === 'flock' && longName === 'command') flockScript = value
            }
            continue
          }
          if (index < 0) continue
          const option = flag[index + 1]!
          const value = flag.slice(index + 2) || words[at++]
          if (value === undefined) break
          if (wrapper.chdir?.includes(option)) chdirs.push(value)
          if (wrapper.split?.includes(option)) words.splice(at, 0, ...shellWords(value))
          if (prefix === 'flock' && option === 'c') flockScript = value
        }
        at += operands
        if (prefix === 'flock') {
          if (flockScript === undefined) flockScript = flockInlineScript(words, at)?.script
          if (flockScript !== undefined) {
            const from = chdirs.length === 0 ? here : UNKNOWN
            return (await run(flockScript, from, depth + 1)).hit ? HIT : { hit: false, ok: here, failed: here }
          }
        }
        if (wrapper.joins && !exec) {
          // watch runs its words joined, as a script for `sh -c`.
          const from = chdirs.length === 0 ? here : UNKNOWN
          return (await run(words.slice(at).join(' '), from, depth + 1)).hit ? HIT : { hit: false, ok: here, failed: here }
        }
      } else break
    }
    // A command named by an alias this command defined runs the alias's text, the rest of its words after it.
    const aliased = words[at] === undefined ? undefined : shellAliases.get(words[at]!)
    if (aliased !== undefined && depth < 8 && words.slice(0, at).every(word => /^[A-Za-z_]\w*=/.test(word))) {
      return simple([...words.slice(0, at), ...shellWords(aliased), ...words.slice(at + 1)], here, depth + 1, isChildAlready)
    }
    const name = words[at]?.replace(/^.*\//, '')
    const args = words.slice(at + 1)
    // Where the command itself runs: here, or where its wrappers took it.
    const from: Dirs = chdirs.length === 0 ? here
      : new Set([...here].map(dir => chdirs.reduce<string | undefined>((current, path) => directoryAfter(current, path), dir)))
    const end = (ok: Dirs, failed: Dirs = here): End => ({ hit: false, ok, failed })
    if (checkLimit) {
      const call = boardCalls(text)[0]
      if (call?.action === 'limit' && !call.dir.startsWith('/')) {
        for (const dir of from) {
          // Bash can keep a logical cwd, but the board process resolves relative paths from the physical directory.
          const current = dir === undefined ? undefined : await resolveRealPath($, dir)
          if (await checkLimit(call, directoryAfter(current, call.dir))) return HIT
        }
        return end(here)
      }
    }
    if (name === undefined) return end(here, here)
    // A word this cannot read for sure (`$'\U…'`) may be git or a commit, unless the command only prints or reads.
    if (words.slice(at).some(word => word.includes(UNREAD)) && !INERT.has(name)) return HIT
    // A command named by a variable, a substitution or a placeholder (`$GIT commit`, `{}` under xargs) is any command.
    if (/[$`{}*?]/.test(words[at]!) || words[at] === '_') {
      if (checkLimit) return isChild ? end(here) : end(union(here, UNKNOWN), union(here, UNKNOWN))
      return mayCommit(words.slice(at)) || (fromStdin && NAMES_COMMIT.test(command)) ||
        (words[at] === '_' && namesDirectCommit.test(command)) ? HIT : end(here)
    }
    if (!isChild && (name === 'cd' || name === 'pushd' || name === 'popd')) {
      // `cd -`, `cd` alone and `popd` go somewhere this cannot follow.
      const to = name === 'popd' ? undefined : args.find(arg => arg !== '--' && !/^-[LPe@]+$/.test(arg))
      return end(new Set([...here].map(dir => to === undefined || to === '-' ? undefined : directoryAfter(dir, to))))
    }
    if (!isChild && (name === 'exit' || name === 'return')) return end(new Set(), new Set())
    if (name === 'git' || /^git-./.test(name)) {
      if (checkLimit) return end(here)
      // A redirection between git and its command (`git 2>/dev/null status`) is no word git gets.
      const gitArgs = withoutRedirects(name === 'git' ? args : [name.slice(4), ...args]).words
      return await git(gitArgs, from, isElsewhere, fromStdin, depth) ? HIT : end(here)
    }
    if (SHELLS.test(name)) {
      // `sh -c '…'` runs its program as a script of its own, with the c anywhere in a cluster (`-ec`, `-ce`), and may
      // run the operands after it as `$1`. Options that take a value (`-o pipefail`) are read with it.
      const shell = shellLaunch(args, name)
      if (shell.code !== undefined) {
        for (const script of [shell.code, ...shell.operands]) if ((await run(script, from, depth + 1)).hit) return HIT
        return end(here)
      }
      // A here-string is the script: `sh <<< 'git status'`.
      if (shell.stdin && shell.fed !== undefined) return (await run(shell.fed, from, depth + 1)).hit ? HIT : end(here)
      // A shell reading its script from a pipe, a heredoc or its input, or from a file, runs text this does not follow.
      if (fromStdin || shell.stdin || args.some(arg => arg.startsWith('<'))) return !checkLimit && NAMES_COMMIT.test(command) ? HIT : end(here)
      // A script that a substitution or a variable names (`bash <(…)`, `sh "$F"`) is text this does not have.
      if (shell.file === '_' || /[$`]/.test(shell.file ?? '')) return !checkLimit && NAMES_COMMIT.test(command) ? HIT : end(here)
      return end(here)
    }
    if (name === 'eval') {
      // eval runs its words in this shell: a cd there moves it. Words a variable fills in may be any command.
      if (checkLimit && args.some(arg => arg === '_' || /[$`]/.test(arg))) return isChild ? end(here) : end(UNKNOWN, UNKNOWN)
      if ((/[$`]/.test(args.join(' ')) || args.includes('_')) && (mayCommit(args) || NAMES_COMMIT.test(command))) return HIT
      const ran = await run(args.join(' '), from, depth + 1)
      return ran.hit ? HIT : isChild ? end(here) : ran
    }
    if (name === 'find') {
      // What -exec and -ok run, and what -execdir and -okdir run in each found file's folder.
      for (let i = 0; i < args.length; i++) {
        const action = /^-(exec|execdir|ok|okdir)$/.exec(args[i]!)?.[1]
        if (!action) continue
        const stop = args.findIndex((arg, j) => j > i && (arg === ';' || arg === '+'))
        const ran = await simple(args.slice(i + 1, stop < 0 ? undefined : stop), action.endsWith('dir') ? UNKNOWN : from, depth + 1, true)
        if (ran.hit) return HIT
        i = stop < 0 ? args.length : stop
      }
      return end(here)
    }
    if (name === 'source' || name === '.') {
      // A script read into this shell may go anywhere, and what it runs is not on this line. One a substitution
      // makes (`. <(…)`) runs what the line itself wrote: refused when it names a commit.
      if (!checkLimit && args.some(arg => arg === '_' || /[$`]/.test(arg)) && NAMES_COMMIT.test(command)) return HIT
      return end(union(here, UNKNOWN), union(here, UNKNOWN))
    }
    if (name === 'trap') {
      // A trap's script runs later, from wherever the shell is then.
      const script = args.find(arg => !arg.startsWith('-'))
      if (script !== undefined && (await run(script, UNKNOWN, depth + 1)).hit) return HIT
      return end(here)
    }
    if (functions.has(name)) return end(union(here, UNKNOWN), union(here, UNKNOWN))
    if (name === 'alias') {
      for (const arg of args) {
        const [, alias, value] = /^([^=\s]+)=([\s\S]*)$/.exec(arg) ?? []
        if (alias !== undefined) shellAliases.set(alias, value!)
      }
      return !checkLimit && NAMES_COMMIT.test(`git ${args.join(' ')}`) ? HIT : end(here)
    }
    // A file the line sources, or a rebinding of the name (`enable -n`, `hash -p`, zsh's `functions[echo]=`), may make
    // `echo` or `printf` run what they print: one that names a commit is refused.
    if (!checkLimit && PRINTERS.includes(name) && printersMayRun(command) && NAMES_COMMIT.test(args.join(' '))) return HIT
    // A command this does not know (or a strict wrapper whose flag could not be read) that runs git or a shell after
    // it is a commit when it names one, when its shell script commits, or when its further words come from its input.
    if (!checkLimit && !INERT.has(name)) {
      if (/^(?:python\d*|perl|node|ruby|osascript|su|tmux)$/.test(name) &&
          (name === 'tmux' || args.some(arg => /^-[A-Za-z]*[ce]/.test(arg))) &&
          // Inline code names git and the subcommand any way it likes: `git commit`, or `['git', 'commit']`.
          args.some(arg => NAMES_COMMIT.test(arg))) return HIT
      if ((unreadWrapper || RUNNERS.has(name)) && NAMES_COMMIT.test(words.slice(at).join(' '))) return HIT
      const runsGit = words.slice(at + 1).some(word => /^git(?:-.+)?$/.test(word.replace(/^.*\//, '')))
      if (runsGit && (fromStdin || NAMES_COMMIT.test(words.slice(at).join(' ')))) return HIT
      for (let j = at + 1; j < words.length; j++) {
        if (!SHELLS.test(words[j]!.replace(/^.*\//, ''))) continue
        const shell = shellLaunch(words.slice(j + 1), baseName(words[j]!))
        if (shell.code !== undefined) {
          for (const script of [shell.code, ...shell.operands]) if ((await run(script, UNKNOWN, depth + 1)).hit) return HIT
        } else if (shell.stdin && shell.fed !== undefined) {
          if ((await run(shell.fed, UNKNOWN, depth + 1)).hit) return HIT
        } else if ((fromStdin || shell.stdin || shell.file === '_' || /[$`]/.test(shell.file ?? '')) && NAMES_COMMIT.test(command)) {
          return HIT
        }
      }
    }
    return end(here)
  }
  // The compound commands open at a point of the script: what each restores or joins when it closes.
  type Frame = {
    kind: '(' | '{' | 'if' | 'loop' | 'case'
    entry: Dirs
    // Run as a process of its own (a pipeline stage, `&`, a function body): nothing inside moves the shell.
    isApart: boolean
    isFunction?: boolean
    pipeStart: Dirs
    listStart: Dirs
    // What a `&&` or `||` before it skips to: joined after the whole compound, not after its first command.
    carryOk: Dirs
    carryFailed: Dirs
    // if: where the condition failed, and where each branch ended. case: where each arm ended.
    condFailed?: Dirs
    ends: Dirs[]
    hasElse?: boolean
    state?: 'pattern' | 'body'
    fall?: Dirs
    // loop: the point the loop started, to read it again from where its body left the shell.
    restart?: Restart
  }
  type State = { op: Statement['next']; ok: Dirs; failed: Dirs; listStart: Dirs; pipeStart: Dirs; carryOk: Dirs; carryFailed: Dirs }
  type Restart = { index: number; rest: string; here: Dirs; state: State; frames: Frame[]; key: string }
  const copyFrames = (frames: Frame[]) => frames.map(frame => ({ ...frame, ends: [...frame.ends] }))
  // Reads a script from `from`: whether it commits, and where it may leave the shell when it ends well or badly.
  const run = async (script: string, from: Dirs, depth = 0): Promise<End> => {
    if (depth > 8) return checkLimit || NAMES_COMMIT.test(script) ? HIT : { hit: false, ok: union(from, UNKNOWN), failed: union(from, UNKNOWN) }
    const statements = scanShell(script)
    // ponytail: depth and passes bound a script that nests or loops without end; past them the script is refused when it names a commit
    let s: State = { op: ';', ok: from, failed: new Set(), listStart: from, pipeStart: from, carryOk: new Set(), carryFailed: new Set() }
    let frames: Frame[] = []
    // Each loop's passes so far: a loop is read again while its body leaves the shell somewhere new.
    const passes = new Map<string, number>()
    let resume: { rest: string; here: Dirs } | undefined
    let isFunctionNext = false
    statements: for (let index = 0; index < statements.length; index++) {
      const { text, plain = text, inner = [], next, unread } = statements[index]!
      // A substitution that never closes runs what this cannot list: refused when the script names a commit.
      if (unread && (checkLimit || NAMES_COMMIT.test(script))) return HIT
      let here: Dirs
      let rest: string
      if (resume) {
        ({ rest, here } = resume)
        resume = undefined
      } else {
        const { op } = s
        here = op === '&&' ? s.ok : op === '||' ? s.failed : op === '|' ? s.pipeStart : union(s.ok, s.failed)
        if (op !== '|' && op !== '&&' && op !== '||') s.listStart = here
        if (op !== '|') {
          s.pipeStart = here
          s.carryOk = op === '||' ? s.ok : new Set()
          s.carryFailed = op === '&&' ? s.failed : new Set()
        }
        rest = plain.trim()
      }
      const isPiped = s.op === '|' || next === '|'
      let negated = false
      // Where this statement leaves the shell, set by a close or by its command.
      let okNext = here
      let failedNext = here
      // Whether this statement opened or closed a compound: then its command is not the pipeline stage itself.
      let framed = false
      const open = (kind: Frame['kind'], extra: Partial<Frame> = {}) => {
        framed = true
        // Any compound after a function's header is its body: `f() if …; fi` runs nothing until f is called.
        const isFunction = isFunctionNext
        frames.push({ kind, entry: here, isApart: s.op === '|' || isFunction, isFunction, pipeStart: s.pipeStart, listStart: s.listStart,
          carryOk: s.carryOk, carryFailed: s.carryFailed, ends: [], ...extra })
        s.carryOk = s.carryFailed = new Set()
        isFunctionNext = false
        // A function's body runs when it is called, from wherever that is.
        if (isFunction) here = UNKNOWN
        okNext = failedNext = here
      }
      // Closes the innermost frame of `kind`; where the shell is after it.
      const shut = (frame: Frame, after: Dirs) => {
        framed = true
        frames.splice(frames.lastIndexOf(frame), 1)
        const isApart = frame.isApart || frame.kind === '(' || next === '|' || next === '&'
        here = okNext = failedNext = isApart ? frame.entry : after
        s.pipeStart = frame.pipeStart
        s.listStart = frame.listStart
        s.carryOk = frame.carryOk
        s.carryFailed = frame.carryFailed
      }
      const top = () => frames.at(-1)
      let keyword: RegExpExecArray | null
      lead: for (;;) {
        const frame = top()
        if (frame?.kind === 'case' && frame.state === 'pattern') {
          if (/^esac(?=[\s;&|)<>]|$)/.test(rest)) {
            rest = rest.slice(4).trimStart()
            shut(frame, union(...frame.ends, frame.fall ?? new Set(), frame.entry))
            continue
          }
          if (rest === '') break
          const pattern = CASE_PATTERN.exec(rest)
          // A case this cannot read: refused when the script names a commit anywhere, as a failed check is.
          if (!pattern) return checkLimit || NAMES_COMMIT.test(script) ? HIT : { hit: false, ok: UNKNOWN, failed: UNKNOWN }
          rest = rest.slice(pattern[0].length)
          frame.state = 'body'
          here = okNext = failedNext = union(frame.entry, frame.fall ?? new Set())
          frame.fall = undefined
          continue
        }
        if (/^!(?=\s|$)/.test(rest)) {
          negated = !negated
          rest = rest.slice(1).trimStart()
        } else if ((keyword = /^(?:time(?:\s+-p)?|coproc(?:\s+[A-Za-z_]\w*(?=\s*[({]))?)(?=\s+(?:[({]|(?:if|while|until|for|select|case)\b))\s*/.exec(rest))) {
          // `time` and `coproc` before a compound command; a coproc runs apart.
          rest = rest.slice(keyword[0].length)
          if (keyword[0].startsWith('coproc')) s.op = '|'
        } else if ((keyword = /^(?:function\s+([A-Za-z_][\w.:-]*)(?:\s*\(\s*\))?|([A-Za-z_][\w.:-]*)\s*\(\s*\))\s*/.exec(rest))) {
          // A function's body is read as it is defined, from a folder this cannot tell; a call may move the shell.
          functions.add(keyword[1] ?? keyword[2]!)
          isFunctionNext = true
          rest = rest.slice(keyword[0].length)
        } else if (rest.startsWith('(')) {
          rest = rest.slice(1).trimStart()
          open('(')
        } else if (/^\{(?=\s|$)/.test(rest)) {
          rest = rest.slice(1).trimStart()
          open('{')
        } else if ((keyword = /^(if|while|until|for|select)(?=[\s;(]|$)\s*/.exec(rest))) {
          const kind = keyword[1] === 'if' ? 'if' : 'loop'
          const key = `${index}:${rest.length}`
          const restart: Restart | undefined = kind === 'loop' ? { index, rest, here, state: { ...s }, frames: copyFrames(frames), key } : undefined
          rest = rest.slice(keyword[0].length)
          open(kind, restart ? { restart } : {})
          // `for x in a b` names no command; what its words substitute is read with the statement.
          if (keyword[1] === 'for' || keyword[1] === 'select') rest = ''
        } else if ((keyword = /^case\s+(?:"[^"]*"|'[^']*'|\S+)\s+in(?=\s|$)\s*/.exec(rest))) {
          rest = rest.slice(keyword[0].length)
          open('case', { state: 'pattern' })
        } else if ((keyword = /^(then|elif|else|do)(?=[\s;({!]|$)\s*/.exec(rest))) {
          const word = keyword[1]!
          if (word === 'do' ? frame?.kind !== 'loop' : frame?.kind !== 'if') break
          rest = rest.slice(keyword[0].length)
          if (word === 'then') {
            frame!.condFailed = s.failed
            here = s.ok
          } else if (word === 'do') {
            here = union(s.ok, s.failed)
          } else {
            frame!.ends.push(union(s.ok, s.failed))
            here = frame!.condFailed ?? frame!.entry
            if (word === 'else') frame!.hasElse = true
          }
          okNext = failedNext = here
        } else if ((keyword = /^(fi|done|esac|\})(?=[\s;&|)<>]|$)\s*/.exec(rest))) {
          const word = keyword[1]!
          const kind = word === 'fi' ? 'if' : word === 'done' ? 'loop' : word === 'esac' ? 'case' : '{'
          if (frame?.kind !== kind) break
          rest = rest.slice(keyword[0].length)
          const reached = union(s.ok, s.failed)
          if (frame.isFunction) shut(frame, frame.entry)
          else if (kind === 'if') {
            shut(frame, union(...frame.ends, reached, frame.hasElse ? new Set() : frame.condFailed ?? frame.entry))
          } else if (kind === 'case') {
            shut(frame, union(...frame.ends, frame.state === 'body' ? reached : new Set(), frame.fall ?? new Set(), frame.entry))
          } else if (kind === '{') {
            shut(frame, reached)
            if (!(frame.isApart || next === '|' || next === '&')) [okNext, failedNext] = [s.ok, s.failed]
          } else {
            const restart = frame.restart!
            const seen = union(restart.here, reached)
            const pass = passes.get(restart.key) ?? 0
            if (seen.size > restart.here.size && pass < 6) {
              // The body left the shell somewhere new: the loop is read again from there. Past a few passes
              // (a relative cd in the loop goes deeper each time) it is read from a folder this cannot tell.
              passes.set(restart.key, pass + 1)
              s = { ...restart.state }
              frames = copyFrames(restart.frames)
              resume = { rest: restart.rest, here: pass < 4 ? seen : UNKNOWN }
              index = restart.index - 1
              continue statements
            }
            shut(frame, seen)
          }
        } else break lead
      }
      // What a substitution runs, it runs from here, and keeps its own cd to itself.
      for (const body of inner) if ((await run(body, here, depth + 1)).hit) return HIT
      const { text: commandText, closes } = closesAfter(rest)
      if (commandText.trim() !== '') {
        const ran = await simple(shellWords(commandText), here, depth, (isPiped && !framed) || next === '&', commandText)
        if (ran.hit) return HIT
        okNext = ran.ok
        failedNext = ran.failed
      }
      if (negated) [okNext, failedNext] = [failedNext, okNext]
      // A subshell's close: the shell is where it was before it opened.
      for (let n = 0; n < closes; n++) {
        const frame = frames.findLast(one => one.kind === '(')
        if (!frame) break
        while (top() !== frame) frames.pop()
        shut(frame, frame.entry)
      }
      if (isPiped && !framed) okNext = failedNext = here
      if (next !== '|') {
        okNext = union(okNext, s.carryOk)
        failedNext = union(failedNext, s.carryFailed)
      }
      if (next === '&') {
        okNext = s.listStart
        failedNext = new Set()
      }
      const frame = top()
      if ((next === ';;' || next === ';&') && frame?.kind === 'case' && frame.state === 'body') {
        frame.ends.push(union(okNext, failedNext))
        if (next === ';&') frame.fall = union(okNext, failedNext)
        frame.state = 'pattern'
      }
      s.ok = okNext
      s.failed = failedNext
      s.op = next === '&' || next === ';;' || next === ';&' ? ';' : next
    }
    return { hit: false, ok: s.ok, failed: s.failed }
  }
  return (await run(command, new Set([cwd]))).hit
}

// pgrep's options that take a value of their own: the word after one is no pattern and no flag.
const PGREP_VALUED = 'dFgGPstuU'
// A loop keyword in command position anywhere (in a subshell, a group, an `if`, after `!` or `time`), or a function
// definition; fails closed, as the statement reading misses those forms.
// Matches "( while", "{ until", "then for", "! while", "time while", "f(){", "function f"; rejects "sleep 1; pgrep -f x".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%28%7B%21%3B%26%7C%5Cn%5D%7C%5Cb%28%3F%3Atime%7Cthen%7Cdo%7Celse%29%5Cs%29%5Cs%2A%28%3F%3Awhile%7Cuntil%7Cfor%7Cselect%29%5Cb%7C%5B%5Cw.-%5D%5Cs%2A%5C%28%5Cs%2A%5C%29%7C%5Cbfunction%5Cs&flags=gm&testString=%28%20while%20pgrep%0A%7B%20until%20x%0Aif%20a%3B%20then%20for%20i%0A%21%20while%20x%0Atime%20while%20x%0Af%28%29%7B%20x%3B%20%7D%0Afunction%20f%0Asleep%201%3B%20pgrep%20-f%20x
const LOOP_OR_FUNCTION = /(?:^|[({!;&|\n]|\b(?:time|then|do|else)\s)\s*(?:while|until|for|select)\b|[\w.-]\s*\(\s*\)|\bfunction\s/
// A word of a function's head, before its body's first command.
// Matches "function", "f()", "f(){", "()", "f()(", "{" and "("; rejects "pgrep" and "(x)".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Afunction%7C%5B%5Cw.%3A-%5D%2A%5C%28%5C%29%5B%7B%28%5D%3F%7C%5B%7B%28%5D%29%24&flags=gm&testString=function%0Af%28%29%0Af%28%29%7B%0A%28%29%0Af%28%29%28%0A%7B%0A%28%0Apgrep%0A%28x%29
const FUNCTION_HEAD = /^(?:function|[\w.:-]*\(\)[{(]?|[{(])$/
const assignment = /^([A-Za-z_]\w*)=([\s\S]*)$/
const variableWord = /^\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})$/

function possibleCommands(command: string) {
  const scripts = scriptsRun(command)
  const isCut = scripts.includes(UNREAD)
  // A cut list is refused whole, so none of it is read.
  const statements = (isCut ? [] : scripts).flatMap(script => scanShell(script).map(statement => ({
    ...statement, script, words: withoutRedirects(shellWords(unwrap(statement.text).text)).words,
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

function flockInlineScript(words: readonly string[], at: number): { script: string; next: number } | undefined {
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
    const flag = words[at++]!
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
  while (at < words.length) {
    const word = words[at]!
    if (assignment.test(word)) { at++; continue }
    const name = word.replace(/^.*\//, '')
    const wrapper = PREFIXES.get(name)
    if (!wrapper || wrapper.joins) break
    const next = skipWrapperFlags(words, at, name, wrapper)
    at = next.at
    if (next.changesDir) changesDir = true
  }
  return { at, changesDir }
}

function executableIndex(words: readonly string[]): number {
  return scanPrefixes(words).at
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
function withoutRtk(words: readonly string[]): RtkWords {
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

/** Whether word I is an assignment before the command (`B=/p/board.py python3 …`): it names the script but never runs it. */
const prefixAssignment = (words: readonly string[], i: number): boolean => assignment.test(words[i]!) && i < executableIndex(words)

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

function runsParallel(words: readonly string[], expand: (word: string) => string[]): boolean {
  return runsLauncher(words, expand, 'parallel')
}

function hasXargs(words: readonly string[], expand: (word: string) => string[]): boolean {
  return runsLauncher(words, expand, 'xargs')
}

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
/** Whether a command records who coordinates the run (`revoke`, `handing`, `started coordinator`), or may, hidden: the hooks' own. */
export function runsRoleChange(command: string): boolean {
  return ['revoke', 'handing', 'started'].some(action => hasHiddenBoardAction(command, action, ROLE_WORD)) ||
    boardCalls(command).some(call => call.action === 'revoke' || call.action === 'handing' || (call.action === 'started' && call.subarg === 'coordinator'))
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
export type FallbackDenial = 'limit' | 'checks' | 'approve' | 'overlong'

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
export const VERIFY_CHECKS_DENIAL = 'Nothing ran: verify.py checks is run by the board alone, for the checks it queued. To run checks again after a timeout or an infrastructure failure, the coordinator runs the board\'s checks action. An action this guard cannot read counts as checks: type the run, the project and the action as plain words. A command that only reads or edits a file naming verify.py is not meant: use Read or Edit for it, or save the script to a file and run that file.'
const VERIFY_SCRIPT = 'verify.py'
// verify.py as a word of its own or a path's last part, never `test_verify.py`.
// verify.py as a word of its own or a path's last part. Matches "verify.py", "/p/scripts/verify.py"; rejects "test_verify.py", "verify.pyc".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5C%2F%29verify%5C.py%24&flags=gm&testString=verify.py%0A%2Fp%2Fscripts%2Fverify.py%0Atest_verify.py%0Averify.pyc
const VERIFY_PY = /(?:^|\/)verify\.py$/
// The word checks or gate alone. Matches "verify.py r p gate"; rejects "gates".
// https://regex101.com/?flavor=javascript&regex=%5Cb%28%3F%3Achecks%7Cgate%29%5Cb&flags=g&testString=verify.py%20r%20p%20gate%0Agates
const CHECKS_OR_GATE = /\b(?:checks|gate)\b/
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
 * may append, a `--` (argparse reads past it), or a word up to it that a variable, a substitution or a glob may spell
 * or split, or one left unread. A line with fewer words, or a command that only names the file, runs no checks.
 */
export function runsVerifyChecks(command: string): boolean {
  if (isOverlong(command)) return true
  // The command names verify, checks or gate, or holds a quote, backslash, glob character or substitution: matches "verify.py r p gate" and "$X"; rejects "ls -la".
  // https://regex101.com/?flavor=javascript&regex=verify%7Cchecks%7Cgate%7C%5B%27%22%5C%5C%24%60%2A%3F%5B%7B%5D&flags=g&testString=verify.py%20r%20p%20gate%0A%24X%0Als%20-la
  if (!/verify|checks|gate|['"\\$`*?[{]/.test(command)) return false
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return true
  return statements.some(({ words: given, script }) => {
    // An rtk form no reader here can place may run the verifier among its words: refused as one.
    const rtk = withoutRtk(given)
    if (rtk.unknown) return true
    const words = rtk.words
    const { at: scriptAt, ambiguous } = findScriptAt(words, VERIFY_SCRIPT, VERIFY_PY, expand)
    const launcher = runsParallel(words, expand) || hasXargs(words, expand)
    // Not a word of its own: `checks` or `gate` in a script that also names verify.py may reach it (`echo … | xargs python3`),
    // and `-m verify` is refused outright.
    if (scriptAt < 0) {
      if ((ambiguous || runsModule(words, 'verify', expand) || (launcher && launches(words, VERIFY_SCRIPT, script) !== undefined)) &&
          launches(words, VERIFY_SCRIPT, script) !== undefined) return true
      return NAMES_VERIFY.test(script) && CHECKS_OR_GATE.test(script) && launches(words, VERIFY_SCRIPT, script) !== undefined
    }
    if (launches(words.map((word, i) => i === scriptAt ? VERIFY_SCRIPT : word), VERIFY_SCRIPT) === undefined) return false
    // GNU parallel and xargs may supply or substitute the action (`parallel ... ::: checks`, `xargs -I A ... A`).
    if (launcher) return true
    const after = words.slice(scriptAt + 1)
    const positionals = after.filter(word => !word.startsWith('-')).slice(0, VERIFY_ACTION_POSITIONALS)
    // A word a variable, a substitution or a glob may spell or split may supply the action (`verify.py $A`); a plain word
    // is one argument, so only the action's own is read (a project folder named `gate` is none).
    const mayBeChecks = positionals.some((word, i) => word.includes(UNREAD) || SPELLED.test(word) ||
      (i === VERIFY_ACTION_POSITIONALS - 1 && (word === 'checks' || word === 'gate')))
    // Any short line without a variable/substitution/glob is not the engine's (`verify.py input.json`).
    if (positionals.length < VERIFY_ACTION_POSITIONALS) return mayBeChecks
    // argparse reads past a `--`, so the action may stand anywhere after it; a literal unknown action is refused by it.
    return mayBeChecks || after.includes('--')
  })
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
    const start = executableIndex(words)
    // The lookup that opens a function's body (`f(){ pgrep`, `function f { pgrep`) is read past the head: the name
    // after `function` and every head word.
    const body = words.slice(start).findIndex((word, i, all) => !FUNCTION_HEAD.test(word) && all[i - 1] !== 'function')
    const at = body < 0 ? words.length : start + body
    const names = expand(words[at] ?? '').map(word => word.replace(/^.*\//, ''))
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
const MEMBER_READS = new Set(['show', 'status', 'plan', 'attention', 'tail'])
const MEMBER_OWN = new Set(['read', 'post', 'verdict', 'ready', 'revise', 'sync', 'handover'])
// A verifier's own board writes, its posts and its verdicts, and the one of them no other member gives: readiness is
// a worker's, a verdict a verifier's alone.
const VERIFIER_ONLY = new Set(['verdict'])
const VERIFIER_OWN = new Set(['read', 'post', 'handover', ...VERIFIER_ONLY])
/** Whether WORD's last path part is a glob that FILE's name matches: `board.p?`, `boar*`, `[b]oard.py`. */
const GLOB_WILDCARDS: Readonly<Record<string, string>> = { '*': '.*', '?': '.' }
function globNames(word: string, file: string): boolean {
  // A run of stars is one star to a glob, and each `.*` it would become backtracks against the others: two hundred
  // stars took seconds. "a**b" → "a*b"; "a*b" is unchanged.
  // https://regex101.com/?flavor=javascript&regex=%5C*%2B&flags=g&testString=a**b%0Aa*b
  const base = word.replace(/^.*\//, '').replace(/\*+/g, '*')
  if (!/[*?[]/.test(base)) return false
  // A glob's parts: a bracket set (its body captured, `!` negating), a regex metacharacter, or a wildcard.
  // "[!a-c]x.*?" → "[!a-c]" ("!a-c"), ".", "*", "?"; a plain "x" is no part.
  // https://regex101.com/?flavor=javascript&regex=%5C%5B%28%5B%5E%5C%5D%5D%2A%29%5C%5D%7C%5B.%2B%5E%24%7B%7D%28%29%7C%5C%5C%5D%7C%5B%2A%3F%5D&flags=gm&testString=%5B%21a-c%5Dx.%2A%3F
  const pattern = base.replace(/\[([^\]]*)\]|[.+^${}()|\\]|[*?]/g, (part, set: string | undefined) => {
    // An empty set ("[]") is still a set: only an unmatched group is undefined.
    if (set === undefined) return GLOB_WILDCARDS[part] ?? `\\${part}`
    const negated = set.startsWith('!')
    return `[${negated ? '^' : ''}${(negated ? set.slice(1) : set).replace(/\\/g, '\\\\')}]`
  })
  try {
    return new RegExp(`^${pattern}$`).test(file)
  } catch {
    return true // a pattern this cannot read may name the file
  }
}

// The shell's own folder, the one path a session knows: filled in where a run folder is typed from it.
const PWD_REF = /\$\{PWD\}|\$PWD(?!\w)/g
// A `$PWD` part on its own, in either spelling: the one expansion a session can supply, so never what a refusal names.
const PWD_PART = /^(?:\$\{PWD\}|\$PWD)$/
// What no reading fills in where a run folder is typed: a variable, a substitution or backquote, a glob, or `~`'s home
// folder.
const UNREADABLE_PART = /[$`*?[\]~]/
// A command that rebinds the shell's own folder before `$PWD` is read: an assignment to it anywhere, or a builtin that
// sets or unsets it. Over-read on a quoted or inert word, which is the safe way to be wrong.
const PWD_REBINDS = /(?:^|[\s;&|(])PWD=|(?:^|[\s;&|(])(?:export|unset|readonly|declare|typeset|local)\s+(?:-\S+\s+)*PWD\b/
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
 */export function actsAsAnother(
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
  const unread = (script: string) => `a ${script} command is checked only when its subcommand and name are typed plainly: no wrapper, variable or substitution in them`
  const { statements, isCut, expand } = possibleCommands(command)
  if (isCut) return unread('board')
  // `cd` to the folder the shell is already in moves nothing, whether it works or not: seen four times in one run,
  // `cd "<project root>"; python3 …/board.py .swarm/<run> status`. TEMP_DIR as the temporary folder keeps `$TMPDIR/x` unequal.
  const staysPut = (stmt: Statement): boolean => Boolean(cwd) && !MAY_REDEFINE.test(command) && plainCd(stmt, TEMP_DIR) === cwd
  // A `$PWD` is only the session's own folder while nothing on the line rebinds it.
  const hasChdir = PWD_REBINDS.test(command) || statements.some(({ words, ...stmt }) => {
    if (staysPut(stmt)) return false
    const { text } = stmt
    // Every command the word may stand for, and a word whose variable or substitution cannot be filled in may be `cd`.
    const named = expand(words[executableIndex(words)] ?? '')
    if (named.some(name => /[$`]/.test(name) || ['cd', 'pushd', 'popd'].includes(name.replace(/^.*\//, '')))) return true
    // `words` has the wrappers taken off (unwrap): a wrapper's folder option is read off the statement as typed, before
    // the script. Over-read (`env -i` counts): a relative run folder is then refused, and an absolute one never is.
    const typed = shellWords(text)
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
  for (const { text, script, unread: isUnread } of statements) {
    // A substitution that never closes runs what this cannot list.
    if (isUnread && /\b(?:board|verify)\.py\b/.test(script)) return unread(/\bboard\.py\b/.test(script) ? 'board' : 'verify')
    const words = shellWords(unwrap(text).text)
    // A word this cannot read for sure may name either script, or a member.
    if (words.some(word => word.includes(UNREAD))) return unread('board')
    const call = boardCalls(text)[0]
    const atCommand = executableIndex(words)
    targets: for (const target of ['board', 'verify']) {
      const file = `${target}.py`
      if (launches(words, file, command)) continue
      // Each way the variables may fill the words in, every value a variable was given tried.
      let readings: string[][] = [[]]
      for (const [index, word] of words.entries()) {
        const values = expand(word).flatMap(value => index === atCommand && value !== word && /\s/.test(value)
          ? [shellWords(value)] : [[value]]).map(value => value.map(part => globNames(part, file) ? file : part))
        // One value extends each reading in place: copied per word, a long line cost the square of its words.
        if (values.length === 1) for (const reading of readings) reading.push(...values[0]!)
        else readings = readings.flatMap(reading => values.map(value => [...reading, ...value]))
        // ponytail: past 64 readings they are not tried one by one; refused when the command, or any value a word
        // of it may take, names the script
        if (readings.length > 64) {
          if (command.includes(target) || words.some(one => expand(one).some(value =>
            shellWords(value).some(part => part.includes(target) || globNames(part, file))))) return unread(target)
          continue targets
        }
      }
      if (readings.some(reading => launches(reading, file))) return unread(target)
    }
    // A board command typed plainly, run so that more may follow it (`python3 -i`), runs what this cannot read.
    if (call && launches(words, 'board.py', command) === 'other') return unread('board')
    if (call) {
      if (canonicalAuth && !authorized.has(resolveTargetDir(call.dir, call.typedDir) ?? '')) {
        return ownRunDenial(`the board's ${call.action}`, call.dir, call.typedDir)
      }
      if (MEMBER_READS.has(call.action)) continue
      const own = isVerifier ? VERIFIER_OWN.has(call.action) : MEMBER_OWN.has(call.action) && !VERIFIER_ONLY.has(call.action)
      const named = withoutRedirects(shellWords(call.rest)).words.slice(1).find(word => !word.startsWith('-'))?.replace(/^@/, '').toLowerCase()
      if (!own && VERIFIER_ONLY.has(call.action)) return `the board's ${call.action} is a verifier's alone`
      if (!own) return `the board's ${call.action} is the coordinator's${isVerifier && MEMBER_OWN.has(call.action) ? ', and a verifier reports with verdict' : ''}`
      if (named !== name) return `the board's ${call.action} names @${named ?? '?'}, and @${name} acts only as itself`
    } else if (launches(words, 'board.py', command)) return unread('board')
    const verify = launches(words, 'verify.py', command)
    if (!verify) continue
    const cleanWords = withoutRedirects(words).words
    const at = cleanWords.findIndex(word => VERIFY_PY.test(word))
    // Run some other way (python -c, a module, a program from its input), its words are not the ones it gets.
    if (verify === 'other' || at < 0) return unread('verify')
    const verifyDir = cleanWords[at + 1]
    // The word is decoded here, where a quoted or escaped `$PWD` reads as an expanding one: refused wherever the
    // statement keeps a `$PWD` literal, which is the only way a quoted one reaches this point.
    const named = verifyDir !== undefined && (verifyDir.includes('$PWD') || verifyDir.includes('${PWD}'))
    if (named && literalPwd(text)) return unread('verify')
    const action = cleanWords.slice(at + 3).find(word => !word.startsWith('-'))
    if (action === 'checks') return VERIFY_CHECKS_DENIAL
    if (action === undefined || !['prepare', 'test', 'accept', 'commit', 'recover-index'].includes(action)) return unread('verify')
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

export function parsePaths(raw?: string): string[] {
  return (raw ?? '')
    .split(',')
    .map(p => p.trim().replace(TRAILING_SLASHES, ''))
    .filter(Boolean)
}

export function pathsOverlap(a: string[], b: string[]): boolean {
  return a.some(pa => b.some(pb => pathCovers(pa, pb) || pathCovers(pb, pa)))
}

const CAP_GIT_SUBCOMMANDS: ReadonlySet<string> = new Set(['add', 'commit', 'status', 'diff', 'log', 'show', 'rev-parse'])

// A git option that writes a file or runs a program. Matches "--output=x", "--output", "--ext-diff"; rejects "--stat", "--outputs".
// https://regex101.com/?flavor=javascript&regex=%5E--%28%3F%3Aoutput%7Cext-diff%29%28%3F%3A%3D%7C%24%29&flags=gm&testString=--output%3Dx%0A--output%0A--ext-diff%0A--stat%0A--outputs
const GIT_WRITES = /^--(?:output|ext-diff)(?:=|$)/
// A word an expansion may turn into another option or a program run (zsh's `*(e:…:)` glob qualifier): SPELLED or a parenthesis.
// Matches "--${F:-output}=x", "{--output=x,}", "src/*(e:x:)"; rejects "--stat", "src/a.ts".
// https://regex101.com/?flavor=javascript&regex=%5B%24%60*%3F%5B%7B%28%5D&flags=gm&testString=--%24%7BF%3A-output%7D%3Dx%0A%7B--output%3Dx%2C%7D%0Asrc%2F*%28e%3Ax%3A%29%0A--stat%0Asrc%2Fa.ts
const GIT_EXPANDS = /[$`*?[{(]/
const capGitWordAllowed = (word: string): boolean => !GIT_WRITES.test(word) && !GIT_EXPANDS.test(word) && !word.includes(UNREAD)

/** One statement of a capped member's command: plain git land/inspect, or one own board call that `isSafeBoard` accepts. */
function capStatementAllowed(stmt: Statement, name: string, authorizedDir: string | undefined, isSafeBoard: (segment: string) => boolean, cwd?: string): boolean {
  // A redirect to /dev/null writes nothing, as `hasOutputRedirect` reads it (every other target was refused before this
  // was asked), so the statement is still the one it is. A pipe hands its output to another command, which is refused.
  if (stmt.unread || (stmt.inner?.length ?? 0) > 0 || stmt.next === '|') return false
  const words = shellWords(stmt.text)
  if (words.length === 0) return false
  if (words[0] === 'git') return CAP_GIT_SUBCOMMANDS.has(words[1] ?? '') && words.slice(2).every(capGitWordAllowed)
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

// A path the shell or the host would still expand, so where it lands cannot be read from its text.
// Matches "~/notes.md", "src/*.ts", "$HOME/a"; rejects "/project/src/a.ts".
// https://regex101.com/?flavor=javascript&regex=%5B%24%60~%2A%3F%5B%7B%5D&flags=gm&testString=~%2Fnotes.md%0Asrc%2F%2A.ts%0A%24HOME%2Fa%0A%2Fproject%2Fsrc%2Fa.ts
export const UNRESOLVED_PATH = /[$`~*?[{]/

/**
 * Refusal when the coordinator tries to edit a path inside CHECKOUT while its run is open, or when it cannot be told
 * where the edit lands (no TARGET, no absolute CHECKOUT, or a TARGET still to be expanded); undefined when TARGET is
 * outside CHECKOUT.
 */
/** What the coordinator does with a change of its own while a run is open: the run is the user's to end. */
const OWN_FILE_INSTEAD = 'Write a file of your own outside the project, under $TMPDIR, its path spelled in the command (`cat > "$TMPDIR/notes.md"`). Your own edits are refused until the run is closed.'
export const COORDINATOR_EDIT_INSTEAD = `Register a worker for the change, or post it to the member that owns the file. ${OWN_FILE_INSTEAD}`
/** The same for the conversation that leads a run an agent coordinates: it registers nobody and posts to no member. */
export const LEADER_EDIT_INSTEAD = `Post the change to @coordinator, which gives it to a member. ${OWN_FILE_INSTEAD}`
/** DENIED, a refusal of a coordinator's own change, as the leader of an agent-led run is told it. */
export function leaderEditDenial(denied: string): string {
  const at = denied.indexOf(COORDINATOR_EDIT_INSTEAD)
  return at < 0 ? denied : `${denied.slice(0, at).replaceAll('the coordinator', 'the leader')}${LEADER_EDIT_INSTEAD}`
}

export function coordinatorEdit(target: string, checkout: string): string | undefined {
  const rawTarget = target.trim()
  const rawCheckout = checkout.trim()
  if (!rawTarget || !rawCheckout || !rawCheckout.startsWith('/') || UNRESOLVED_PATH.test(rawTarget)) {
    return `Swarm: could not resolve the file path while a run is open. ${COORDINATOR_EDIT_INSTEAD}`
  }
  const normCheckout = normalizePath(rawCheckout)
  const normTarget = rawTarget.startsWith('/') ? normalizePath(rawTarget) : normalizePath(`${normCheckout}/${rawTarget}`)
  const inside = normCheckout === '/'
    ? normTarget.startsWith('/')
    : normTarget === normCheckout || normTarget.startsWith(`${normCheckout}/`)
  if (inside) {
    return `Swarm: the coordinator does not edit project files while a run is open (${normTarget}). ${COORDINATOR_EDIT_INSTEAD}`
  }
  return undefined
}

/** The folder a project's runs and their files lie in, which is never a cache: no `.swarm/` path is written by a build. */
const SWARM_FOLDER = '.swarm'

/** TARGET's segments below CHECKOUT ('' for the checkout itself), or undefined when it lies outside it. */
function checkoutRel(target: string, checkout: string): string | undefined {
  const normCheckout = normalizePath(checkout)
  const normTarget = normalizePath(target)
  if (normCheckout === '/') return normTarget.startsWith('/') ? normTarget.slice(1) : undefined
  if (normTarget === normCheckout) return ''
  return normTarget.startsWith(`${normCheckout}/`) ? normTarget.slice(normCheckout.length + 1) : undefined
}

/**
 * Refusal when the coordinator's Bash command writes TARGET, one real path `bashWriteTargets` read off it, while its run
 * is open: a write that lands outside CHECKOUT passes. One inside a build or cache folder is `cacheFolderOf`'s to allow,
 * and only once Git is asked whether the folder tracks a file at all. TARGET is inspected after its links are followed
 * ('' when a link could not be followed, which is refused), so no link out of a cache folder carries a write into the
 * checkout.
 */
export function coordinatorBashWrite(target: string, checkout: string): string | undefined {
  const rawCheckout = checkout.trim()
  if (!rawCheckout.startsWith('/')) {
    return `Swarm: could not tell where this command writes while a run is open, as the project folder is unknown (${rawCheckout || 'none'}). ${COORDINATOR_EDIT_INSTEAD}`
  }
  const rawTarget = target.trim()
  if (!rawTarget || !rawTarget.startsWith('/') || UNRESOLVED_PATH.test(rawTarget)) {
    return `Swarm: could not resolve where this command writes while a run is open (${rawTarget || 'no path'}). ${COORDINATOR_EDIT_INSTEAD}`
  }
  if (checkoutRel(rawTarget, rawCheckout) === undefined) return undefined
  return `Swarm: the coordinator does not write project files with Bash while a run is open (${normalizePath(rawTarget)}). ${COORDINATOR_EDIT_INSTEAD}`
}

/**
 * The outermost cache or build-output folder TARGET lies below inside CHECKOUT, or undefined when the write it names is
 * no build output whatever its name: nothing of that kind is in its path, or a `.swarm/` folder above it, where a run's
 * own files and its members' worktrees lie. A folder whose name is one is still only a candidate: the caller asks Git
 * whether it tracks a file there, and a `src/dist/index.ts` a repository tracks is source.
 */
export function cacheFolderOf(target: string, checkout: string): string | undefined {
  const rel = checkoutRel(target, checkout)
  if (!rel) return undefined
  const segments = rel.split('/')
  const at = segments.findIndex(seg => WRITE_CACHE_DIRS.has(seg))
  if (at < 0) return undefined
  if (segments.slice(0, at).includes(SWARM_FOLDER)) return undefined
  const normCheckout = normalizePath(checkout)
  return [normCheckout === '/' ? '' : normCheckout, ...segments.slice(0, at + 1)].join('/')
}

/**
 * The option an interpreter takes an inline program on, by the name its word ends in (`python3.11` reads as python). A
 * program named on the command line is read by `bashWriteTargets`; one typed into an interpreter names its files where no
 * word of the command line shows them, so a guard that must see every write refuses the call instead.
 */
const INLINE_PROGRAMS: ReadonlyArray<readonly [RegExp, RegExp]> = [
  [/^python[\d.]*$/, /^-[A-Za-z]*c/], [/^pypy[\d.]*$/, /^-[A-Za-z]*c/], [/^perl$/, /^-[A-Za-z]*[eE]/],
  [/^node$/, /^(?:-[A-Za-z]*[ep]|--(?:eval|print))/], [/^bun$/, /^(?:-[A-Za-z]*e|--eval)/],
  [/^ruby$/, /^-[A-Za-z]*e/], [/^php$/, /^-[A-Za-z]*r/], [/^osascript$/, /^-[A-Za-z]*e/],
  [/^lua[\d.]*$/, /^-[A-Za-z]*e/], [/^deno$/, /^eval$/],
]

/**
 * The options that take the next word as their value, by the name an interpreter's word ends in: `python3 -W ignore -c …`
 * passes `-c` only past the value `ignore` holds. An option left out reads its value as a script and hides a program.
 */
const INTERPRETER_VALUES: ReadonlyArray<readonly [RegExp, readonly string[]]> = [
  [/^python[\d.]*$/, ['-W', '-X', '--check-hash-based-pycs']],
  [/^pypy[\d.]*$/, ['-W', '-X']],
  [/^node$/, ['-r', '--require', '--loader', '--experimental-loader', '--import', '-C', '--conditions']],
  [/^bun$/, ['-r', '--preload', '-C', '--conditions']],
  [/^ruby$/, ['-I', '-r', '-C', '-E', '-F']],
  [/^perl$/, ['-I', '-M', '-m', '-C']],
]

/**
 * Whether COMMAND runs an interpreter's inline program (`python3 -c 'open("a","w")'`, `node -e`, `deno eval`), which may
 * write any file its program names, or one it reads from its input (`python3 <<'EOF'`, `… | node -`), which names them no
 * more plainly. Asked for the coordinator's own Bash alone: a member's writes are checked target by
 * target, and refusing its inspection commands would cost more than a program it typed that also writes.
 */
export function runsInlineProgram(command: string): boolean {
  // Every script the line runs, `bash -c 'python3 -c …'` among them: a program typed into an interpreter is found there.
  return scriptsRun(command).some(script => script !== UNREAD && scanShell(script).some((stmt, k, all) => {
    if (stmt.unread) return false
    const typed = shellWords(unwrap(stmt.text).text)
    const { words: bare, fed } = withoutRedirects(typed)
    const rtk = withoutRtk(bare)
    // An rtk form no reader here can place may run an interpreter's inline program among its words: refused as one.
    if (rtk.unknown) return true
    const words = rtk.words
    const at = executableIndex(words)
    const program = words[at] !== undefined ? baseName(words[at]!) : ''
    const found = INLINE_PROGRAMS.find(([name]) => name.test(program))
    if (found === undefined) return false
    const isFed = Boolean(stmt.docs?.length) || fed !== undefined || all[k - 1]?.next === '|' || typed.some(word => INPUT_FILE.test(word))
    return readsProgram(found[1], program, words.slice(at + 1), isFed)
  }))
}

// A file opened as the input at the start of a word: "<x.py" and "0<x.py"; rejects "<<EOF", "<(ls)", "<&3" and "2<x".
// https://regex101.com/?flavor=javascript&regex=%5E0%3F%3C%28%3F%21%5B%3C%28%26%3E%5D%29&flags=gm&testString=%3Cx.py%0A0%3Cx.py%0A%3C%3CEOF%0A%3C%28ls%29%0A%3C%263%0A2%3Cx
const INPUT_FILE = /^0?<(?![<(&>])/
// The scripts that are an interpreter's own input, and the runners whose `run` comes before the script.
const INPUT_SCRIPTS: ReadonlySet<string> = new Set(['-', '/dev/stdin', '/dev/fd/0'])
const SCRIPT_RUNNERS: ReadonlySet<string> = new Set(['bun', 'deno'])
const RUN_WORD = 'run'
// Python's option that names a module to run, alone or last in a cluster: "-m", "-Bm"; rejects "-c", "--m" and "m".
// https://regex101.com/?flavor=javascript&regex=%5E-%5BA-Za-z%5D%2Am&flags=gm&testString=-m%0A-Bm%0A-c%0A--m%0Am
const MODULE_OPTION = /^-[A-Za-z]*m/
const PYTHON_NAMES: readonly string[] = ['python', 'pypy']

/**
 * Whether interpreter PROGRAM, given ARGS, runs a program no script file holds: one on its inline OPTION, read past the
 * values its other options take (`python3 -W ignore -c …`), or its input, by name (`-`) or, with no script named, when
 * something is fed to it (IS_FED) or nothing else is on the line. The first word that is no option is the program's
 * script: a `-c` after it is the script's own argument (`python3 script.py -c x`), and so is one after `--`.
 */
function readsProgram(option: RegExp, program: string, args: readonly string[], isFed: boolean): boolean {
  const valued = INTERPRETER_VALUES.find(([name]) => name.test(program))?.[1] ?? []
  for (let k = 0; k < args.length; k++) {
    const word = args[k]!
    if (option.test(word) || INPUT_SCRIPTS.has(word)) return true
    if (word === END_OF_OPTIONS) return k + 1 < args.length ? INPUT_SCRIPTS.has(args[k + 1]!) : isFed
    if (k === 0 && word === RUN_WORD && SCRIPT_RUNNERS.has(program)) continue
    if (!/^[-+]/.test(word)) return false
    if (MODULE_OPTION.test(word) && PYTHON_NAMES.some(name => program.startsWith(name))) return false
    // Its value is the next word, which is no option of its own (`-W ignore`, `-X dev`).
    if (valued.includes(word)) k++
  }
  return isFed || !args.length
}

/**
 * Whether COMMAND runs a git command that makes a commit (`git commit`, `git merge`, `git -c alias.x=… x`), read off its
 * statements: a statement the reader cannot follow counts as one, as a commit it cannot see is still a commit.
 */
export function runsCommit(command: string): boolean {
  return scanShell(command).some(stmt => {
    if (stmt.unread) return true
    const rtk = withoutRtk(withoutRedirects(shellWords(unwrap(stmt.text).text)).words)
    // An rtk form no reader here can place may run a commit among its words: refused as one.
    if (rtk.unknown) return true
    const words = rtk.words
    const at = executableIndex(words)
    const name = words[at] === undefined ? '' : baseName(words[at]!)
    // `git-commit` names its subcommand in the word itself, and takes no global option before it.
    if (name !== GIT_COMMAND) return name.startsWith('git-') && makesCommit(name.slice('git-'.length), words.slice(at + 1))
    let i = at + 1
    for (; i < words.length && words[i]!.startsWith('-'); i++) if (GIT_GLOBAL_VALUED.has(words[i]!)) i++
    return makesCommit(words[i] ?? '', words.slice(i + 1))
  })
}

// A command that writes a file by name, read off the text alone: the fallback's test when no reader of its own ran.
// A path before the name is the same command (`/bin/rm`), so the name is read past it.
const MAY_WRITE_WORD = /(?:^|[\s;&|(])(?:[^\s;&|()]*\/)?(?:tee|sed|perl|rm|rmdir|unlink|mkfifo|mv|cp|install|ln|touch|mkdir|truncate|chmod|chown|dd|find|git|patch|sort|split|tar|rsync)(?=[\s;&|)]|$)/

/** Whether COMMAND may write a file, read loosely from its text: what a guard that could not run refuses as it does. */
export function mayWriteBash(command: string): boolean {
  return hasOutputRedirect(command) || runsCommit(command) || runsInlineProgram(command) || MAY_WRITE_WORD.test(command)
}

const WRITE_CACHE_DIRS = new Set([
  '.pytest_cache', '__pycache__', '.mypy_cache', '.ruff_cache', '.cache',
  'node_modules', '.build', 'DerivedData', 'dist', 'build', 'target',
  '.next', '.turbo', 'coverage', '.venv', 'venv',
])
const SINGLE_TARGET_CMDS = new Set(['touch', 'mkdir', 'rm', 'rmdir', 'truncate', 'tee', 'unlink', 'mkfifo'])
// The commands of those whose target is the entry itself, never what it points to: `unlink link` removes the link.
const NAMED_TARGET_CMDS = new Set(['rm', 'unlink'])
const MODE_TARGET_CMDS = new Set(['chmod', 'chown'])
const DEST_TARGET_CMDS = new Set(['cp', 'install', 'ln'])
// Options of the commands above whose value is the next word, and no file to write.
const VALUED_OPTIONS: Record<string, readonly string[]> = {
  truncate: ['-s', '--size'], mkdir: ['-m', '--mode'], touch: ['-t', '-d', '-r', '--date', '--reference'], mkfifo: ['-m', '--mode'],
  // Valued in both GNU and BSD install, or in one alone; GNU's `-S`, `-D`, `-T` are BSD flags or the reverse, so they stay operands.
  // BSD's `-M metalog` is a file it writes: `destinations` names it.
  install: ['-g', '-m', '-o', '-B', '-f', '-h', '-l', '-M', '-N', '--group', '--mode', '--owner', '--suffix', '--strip-program'],
}
// What `install -M` writes beside its files: the metalog.
const INSTALL_METALOG = '-M'
// Options of the git subcommands that name files whose value is the next word, and no file: `restore --source HEAD`.
const GIT_VALUED: Readonly<Record<string, readonly string[]>> = { restore: ['-s', '--source'] }
// Git pathspec magic (":(top)a", ":/a", ":!a"): the path it means is not the word.
const PATHSPEC_MAGIC = ':'
// Git reads its paths from this file instead of its words.
const PATHSPEC_FROM_FILE = '--pathspec-from-file'
// Git's global option that reads every pathspec as the path it spells, with no glob and no magic, and the one that undoes it (the later wins).
const LITERAL_PATHSPECS = '--literal-pathspecs'
const NO_LITERAL_PATHSPECS = '--no-literal-pathspecs'
// What Git matches as a glob in a pathspec even when the shell left it alone (`git rm 'a*'`), and its escape (`'a\\b'` is `ab`).
const PATHSPEC_GLOBS: readonly string[] = ['*', '?', '[']
const PATHSPEC_ESCAPE = '\\'
// Git's global option that matches every pathspec in any letter case: `App/x` names `app/x`, so no word is the path it spells.
const ICASE_PATHSPECS = '--icase-pathspecs'
// Stands for a word no one can read: refused like an unquoted expansion.
const UNREAD_WORD = '$'
// GNU sed's long in-place option, with its backup suffix after "=".
const IN_PLACE_LONG = '--in-place'
// Stands for the edited file's name in an in-place backup suffix ("-i'bak/*'").
const BACKUP_NAME = '*'
// sed's and perl's letters that take the rest of their cluster as a value: an `i` after one is part of it (`-fscript.sed`, `-Mstrict`, `-E'...'`).
const SED_VALUE_LETTERS = 'efIMm'
const PERL_VALUE_LETTERS = 'eEfIMm'
const DIR_COMMANDS = new Set(['cd', 'pushd', 'popd'])
// Ends a command's options: every word after it is an operand.
const END_OF_OPTIONS = '--'
const DEV_NULL = '/dev/null'
// `dd`'s output file: "of=disk.img".
const DD_OUTPUT = 'of='
// find's stand-in for the file it found.
const FOUND = '{}'
// The same, quoted or escaped (`'{}'`, `\{}`), as `shellWords(…, true)` gives it.
const QUOTED_FOUND = QUOTED_CHAR + FOUND
// The git subcommands whose operands are the files they rewrite or remove.
const GIT_NAMES_FILES = new Set(['rm', 'mv', 'restore'])
// The git subcommands that rewrite the whole work tree, each with the arguments under which it does: any file in the
// checkout, another member's among them, may be discarded, removed or stashed away. A dry run or a listing writes none.
const GIT_WHOLE_TREE: Readonly<Record<string, (args: readonly string[]) => boolean>> = {
  clean: args => !args.some(w => w === '-n' || w === '--dry-run'),
  stash: args => args[0] !== 'list' && args[0] !== 'show',
  reset: args => args.some(w => w === '--hard' || w === '--merge' || w === '--keep'),
  // Without `--` (read by name above): every file, or a forced switch.
  checkout: args => args.some(w => w === '.' || w === '-f' || w === '--force'),
  switch: args => args.some(w => w === '-f' || w === '--force' || w === '--discard-changes'),
}
// `git checkout` options that make or detach a branch: no word after them is a file.
const CHECKOUT_MAKES_BRANCH = new Set(['-b', '-B', '--orphan', '--detach', '-d'])
// Stands for `$TMPDIR` at the start of a decoded word until the hooks' TMPDIR replaces it; a link under it may lead into a checkout.
const TEMP_DIR = '\u0003'
// Leads a word its command writes as a whole tree (`rm -r dir`, `mv dir x`), where another member's claim inside it is written too.
const TREE = '\u0004'
const tree = (words: readonly string[]): string[] => words.map(w => TREE + w)
// Marks a destination that is only the folder a copy lands in when it is one: the file landing there is named beside it.
const FOLDER = '\u0005'
// Marks a target whose own name is removed, never its content: `rm link` takes the link away, not what it points to.
const NAME = '\u0006'
// Marks a target that is both: a whole folder, or the link that stands for one, taken away under its own name (`mv link x`, `rm -r link`).
const MOVED = '\u0007'
const moved = (words: readonly string[]): string[] => words.map(w => MOVED + w)
const MARKS: ReadonlySet<string> = new Set([TREE, FOLDER, NAME, MOVED])
/** The mark that leads WORD ('' for none), and the word without it. */
const marked = (word: string): { mark: string; word: string } => (MARKS.has(word[0] ?? '') ? { mark: word[0]!, word: word.slice(1) } : { mark: '', word })
const optional = <T>(words: T[] | undefined, f: (w: T[]) => string[]): string[] | undefined => words && f(words)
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
const DESCRIPTOR = /^&\d+$/
// An option that makes a command take whole trees: "-r", "-Rf", "-a", "--recursive"; rejects "-f" and "--force".
// Over-reads a file named "-r" after `--`.
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BA-QS-Zb-qs-z%5D%2A%5BrRa%5D%5BA-Za-z%5D%2A%7C--recursive%7C--archive%29%24&flags=gm&testString=-r%0A-Rf%0A-a%0A-fr%0A--recursive%0A-f%0A--force
const RECURSIVE = /^(?:-[A-QS-Zb-qs-z]*[rRa][A-Za-z]*|--recursive|--archive)$/
// `install -d`, alone or in a cluster. Matches "-d", "-vd"; rejects "-m" and "--mode".
// https://regex101.com/?flavor=javascript&regex=%5E-%5BA-Za-z%5D%2Ad&flags=gm&testString=-d%0A-vd%0A-m%0A--mode
const INSTALL_DIRECTORIES = /^-[A-Za-z]*d/
// A cluster of chmod/chown flags. Matches "-R", "-Rf", "-h"; rejects "-x" and "-rwx", which are the mode.
// https://regex101.com/?flavor=javascript&regex=%5E-%5BRHLPfhvc%5D%2B%24&flags=gm&testString=-R%0A-Rf%0A-h%0A-x%0A-rwx
const MODE_FLAGS = /^-[RHLPfhvc]+$/
// A long option, with or without a value. Matches "--verbose", "--from=a:b"; rejects "-R" and "file".
// https://regex101.com/?flavor=javascript&regex=%5E--%5Ba-z-%5D%2B%28%3F%3A%3D.%2A%29%3F%24&flags=gm&testString=--verbose%0A--from%3Da%3Ab%0A-R%0Afile
const LONG_OPTION = /^--[a-z-]+(?:=.*)?$/
// chmod/chown told to take a whole tree. Matches "-R", "-fR", "--recursive"; rejects "-f" and "-r", which is a mode.
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BHLPfhvc%5D%2AR%5BRHLPfhvc%5D%2A%7C--recursive%29%24&flags=gm&testString=-R%0A-fR%0A--recursive%0A-f%0A-r
const MODE_RECURSIVE = /^(?:-[HLPfhvc]*R[RHLPfhvc]*|--recursive)$/
// sed's or perl's in-place option, alone, clustered or with a suffix. Matches "-i", "-ni", "-i.bak"; rejects "-e" and "--quiet".
// Over-reads `perl -Mstrict`: its files are then checked, never let through.
// https://regex101.com/?flavor=javascript&regex=%5E-%5BA-Za-z%5D%2Ai&flags=gm&testString=-i%0A-ni%0A-i.bak%0A-e%0A--quiet
const IN_PLACE = /^-[A-Za-z]*i/
// The in-place letter of sed and perl: the rest of its cluster is its backup suffix (`-i.bak`, `-ie`), never more options.
const IN_PLACE_LETTER = 'i'
// A git option that names another repository or work tree. Matches "-C", "--git-dir=/x", "--work-tree"; rejects "-c" and "--no-pager".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-C%7C--git-dir%7C--work-tree%29&flags=gm&testString=-C%0A--git-dir%3D%2Fx%0A--work-tree%0A-c%0A--no-pager
const GIT_ELSEWHERE = /^(?:-C|--git-dir|--work-tree)/
// A find action that runs a command. Matches "-exec", "-okdir"; rejects "-executable" and "-print".
// https://regex101.com/?flavor=javascript&regex=%5E-%28%3F%3Aexec%7Cexecdir%7Cok%7Cokdir%29%24&flags=gm&testString=-exec%0A-okdir%0A-executable%0A-print
const FIND_RUNS = /^-(?:exec|execdir|ok|okdir)$/
// Where find's expression starts, after its folders. Matches "-name", "(", "!"; rejects "src" and "./a".
// https://regex101.com/?flavor=javascript&regex=%5E%5B-%28%21%5D&flags=gm&testString=-name%0A%28%0A%21%0Asrc%0A.%2Fa
const FIND_EXPRESSION = /^[-(!]/
// A command that sets TMPDIR, so `$TMPDIR` is wherever it says. Matches "TMPDIR=/x rm a", "export TMPDIR=."; rejects "$TMPDIR/a".
// https://regex101.com/?flavor=javascript&regex=%5CbTMPDIR%3D&flags=gm&testString=TMPDIR%3D%2Fx%20rm%20a%0Aexport%20TMPDIR%3D.%0A%24TMPDIR%2Fa
const SETS_TMPDIR = /\bTMPDIR=/
// Any Git variable a script names, as typed or as its words decode (a prefix, `env`, `export`, `GIT_DIR+=`, `printf -v`,
// `read`): GIT_DIR, GIT_WORK_TREE and GIT_ICASE_PATHSPECS move or fold the paths, and GIT_CONFIG_* sets `core.worktree`
// as `-c` does, so a git command's words are then not the paths it writes. Matches "GIT_WORK_TREE=/x git rm a",
// "read GIT_DIR", "GIT_CONFIG_KEY_0=core.worktree"; rejects "MY_GIT_DIR=x" and "git rm a".
// https://regex101.com/?flavor=javascript&regex=%5CbGIT_%5BA-Z0-9_%5D%2B&flags=gm&testString=GIT_WORK_TREE%3D%2Fx%20git%20rm%20a%0Aread%20GIT_DIR%0AGIT_CONFIG_KEY_0%3Dcore.worktree%0AMY_GIT_DIR%3Dx%0Agit%20rm%20a
const GIT_ENV = /\bGIT_[A-Z0-9_]+/
// The command whose operands a Git variable moves.
const GIT_COMMAND = 'git'
// A start-up file named to a shell, which it reads before the command: `bash --rcfile x`, `--init-file=x`; not `--rcfiles`.
// https://regex101.com/?flavor=javascript&regex=--%28%3F%3Arcfile%7Cinit-file%29%28%3F%21%5B%5Cw-%5D%29&flags=gm&testString=bash%20--rcfile%20x%0Abash%20--init-file%3Dx%0Abash%20--rcfiles
const STARTUP_FILE = /--(?:rcfile|init-file)(?![\w-])/
// A startup-file variable set by a word: "BASH_ENV=x", "ENV=x", "BASH_ENV" (as `export` names it); rejects "MY_ENV=1"
// and "ENVIRONMENT=x".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3ABASH_%29%3FENV%28%3F%3A%3D%7C%24%29&flags=gm&testString=BASH_ENV%3Dx%0AENV%3Dx%0ABASH_ENV%0AMY_ENV%3D1%0AENVIRONMENT%3Dx
const STARTUP_VARIABLE = /^(?:BASH_)?ENV(?:=|$)/
// The commands that read a file into the shell that runs them: `source x` and `. x`, which may `cd` or redefine anything.
const SOURCE_COMMANDS: ReadonlySet<string> = new Set(['source', '.'])
// A shell expansion in a word: matches "$cmd" and "`x`"; rejects "git rm a".
const EXPANSION = /[$`]/
/** Whether WORD holds an expansion or a part left unread (UNREAD). */
const expands = (word: string): boolean => EXPANSION.test(word) || word.includes(UNREAD)
/**
 * Whether the part of WORD before its first `=` (all of it, when it has none) expands, so the variable it names is built
 * when the line runs: "$G=/x", "${G}", "`n`=1", "-a$G"; not "GIT_DIR=/x", "x=$y" or "-v".
 */
const isBuiltName = (word: string): boolean => expands(word.split('=', 1)[0] ?? '')
// The builtins that set the variables their operands name: `export $G=/x`, `declare -x "$G"`, `read $G`.
const SETS_NAMED: ReadonlySet<string> = new Set(['export', 'declare', 'typeset', 'local', 'readonly', 'read', 'mapfile', 'readarray', 'getopts', 'let'])
// printf's option whose value names the variable it sets.
const PRINTF_VARIABLE = '-v'
/**
 * A form of statement, by its words and the index of its command, that sets a variable whose name this cannot read.
 * A command or a wrapper's assignment named when the line runs (`$G=/x`, `env "$G=/x" git …`) is refused before this
 * is asked (`namedWhenRun`).
 */
type BuiltVariable = (words: readonly string[], at: number) => boolean
const BUILT_VARIABLES: readonly BuiltVariable[] = [
  (words, at) => SETS_NAMED.has(words[at] ?? '') && words.slice(at + 1).some(isBuiltName),
  // `printf -v "$G" …` and `printf -v$G …`.
  (words, at) => words[at] === 'printf' && words.some((word, k) => k > at &&
    (word === PRINTF_VARIABLE ? isBuiltName(words[k + 1] ?? '') : word.startsWith(PRINTF_VARIABLE) && isBuiltName(word.slice(PRINTF_VARIABLE.length)))),
]
/**
 * Whether SCRIPT has the shell read a file this cannot see, which may set any variable, a Git one included, `cd`, or
 * redefine a command: `source x` and `. x` at a command's place, as typed or as its words decode (`"sou"rce x`), a
 * BASH_ENV or ENV file, or a start-up file named to a shell. A `.` operand of another command (`find . -delete`) is none.
 */
function readsUnseenFile(script: string): boolean {
  return scanShell(script).some(stmt => {
    const words = withoutRedirects(shellWords(unwrap(stmt.text, true).text)).words
    const at = executableIndex(words)
    const name = baseName(words[at] ?? '')
    if (SOURCE_COMMANDS.has(name)) return true
    // A BASH_ENV or ENV the line sets: before the command (`BASH_ENV=x bash`, `env ENV=x sh`) or by a builtin (`export`).
    if (words.some((word, k) => (k < at || SETS_NAMED.has(name)) && STARTUP_VARIABLE.test(word))) return true
    return SHELLS.test(name) && words.slice(at + 1).some(word => STARTUP_FILE.test(word))
  })
}
/**
 * Whether SCRIPT may change the environment in a way no word of it names: a variable set under a built name, or a file
 * read that may set any. Read off the text as typed and as its words decode (`"sou"rce x`).
 */
function hidesEnvironment(script: string): boolean {
  if (readsUnseenFile(script)) return true
  return scanShell(script).some(stmt => {
    const words = withoutRedirects(shellWords(unwrap(stmt.text, true).text)).words
    const at = executableIndex(words)
    return BUILT_VARIABLES.some(form => form(words, at))
  })
}
/**
 * Whether the command WORDS run at AT, or a variable a wrapper before it sets, is named only when the line runs: the
 * command word holds an expansion or an unread part (`$X a`, `"${X}" a`, `$(echo rm) a`, a backquote), or a word before
 * it assigns under a built name (`env "$X=1" git rm a`, which `env` takes as an assignment once expanded). Its value may
 * be anything (`X=$(pwd) make` and `rm "$F"` are not meant).
 */
function namedWhenRun(words: readonly string[], at: number): boolean {
  if (words.slice(0, at + 1).some((word, k) => (k === at ? expands(word) : word.includes('=') && isBuiltName(word)))) return true
  const rest = words.slice(at + 1)
  const name = baseName(words[at])
  // git's subcommand and each command find runs are command words too: `git $X a`, `find . -exec "$X" {} +`.
  if (name === GIT_COMMAND) return expands(rest[gitSubcommandIndex(rest)] ?? '')
  return name === FIND_COMMAND && findCommands(rest).some(run => namedWhenRun(run, executableIndex(run)))
}
// The command whose `-exec` and its like run a command of their own.
const FIND_COMMAND = 'find'
/** The index in git's words REST (its name taken off) of its subcommand: the first word past its global options. */
function gitSubcommandIndex(rest: readonly string[]): number {
  let at = 0
  for (; at < rest.length && rest[at]!.startsWith('-'); at++) if (GIT_GLOBAL_VALUED.has(rest[at]!)) at++
  return at
}
// The commands that read their operands as a script of their own, parsed again when they run: `eval`, and `watch`,
// which hands them to `sh -c`.
const RESCANS: ReadonlySet<string> = new Set(['eval', 'watch'])
// flock's option whose value is a script it hands to `sh -c`: "-c", "-nc", "--command", "--command=x"; not "-n" or "--close".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5B%5E-%5D%2Ac%7C--command%28%3F%3A%3D%7C%24%29%29&flags=gm&testString=-c%0A-nc%0A--command%0A--command%3Dx%0A-n%0A--close
const FLOCK_COMMAND = /^(?:-[^-]*c|--command(?:=|$))/
// env's option whose value it splits into the command it runs: "-S", "-iS", "--split-string", "--split-string=x"; not "-i".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5B%5E-%5D%2AS%7C--split-string%28%3F%3A%3D%7C%24%29%29&flags=gm&testString=-S%0A-iS%0A--split-string%0A--split-string%3Dx%0A-i
const ENV_SPLIT = /^(?:-[^-]*S|--split-string(?:=|$))/
/**
 * Whether the statement WORDS (its redirections taken off, its here-string FED) hands a script to a shell that parses it
 * again: `eval`, `watch`, a shell's `-c` or here-string, `flock -c`, `env -S`. An expansion typed in such a statement
 * becomes script text, so it may name any command.
 */
function handsOnScript(words: readonly string[], at: number, fed: string | undefined): boolean {
  const name = baseName(words[at])
  const rest = words.slice(at + 1)
  if (RESCANS.has(name)) return true
  // A wrapper's own script option, read on every word after it: the wrapper may stand before AT or be the command.
  const wrapperScript = (wrapper: string, option: RegExp): boolean =>
    words.some((word, k) => k <= at && baseName(word) === wrapper && words.slice(k + 1).some(after => option.test(after)))
  if (wrapperScript('flock', FLOCK_COMMAND) || wrapperScript('env', ENV_SPLIT)) return true
  if (name === SU_COMMAND) return suCommand(rest) !== undefined
  if (!SHELLS.test(name)) return false
  const launch = shellLaunch(rest, name)
  return launch.code !== undefined || (launch.stdin && fed !== undefined)
}
// The command that hands its `-c` script to the target user's shell.
const SU_COMMAND = 'su'
/**
 * Whether the statement WORDS, whose command is at AT, is a shell reading its input from a heredoc (STMT's `docs`)
 * whose body the shell expands: `bash <<EOF` with `rm $F` in it. A quoted heredoc (`<<'EOF'`) is literal, read as a script.
 */
function expandsHeredocScript(stmt: Statement, words: readonly string[], at: number, fed: string | undefined): boolean {
  if (!stmt.docExpands || fed !== undefined || !SHELLS.test(baseName(words[at]))) return false
  return shellLaunch(words.slice(at + 1), baseName(words[at]!)).stdin
}
// Multi-call binaries, whose first operand names the command they run: `busybox rm x`.
const MULTICALL: ReadonlySet<string> = new Set(['busybox', 'toybox'])
/** Whether WORDS, whose command is at AT, run a multi-call binary's command, which no reader here takes apart. */
const runsMulticall = (words: readonly string[], at: number): boolean =>
  MULTICALL.has(baseName(words[at])) && words.slice(at + 1).some(word => !word.startsWith('-'))
// A git setting that defines an alias, which may run any command (`!rm x`), and its name: "alias.x=…" → "x",
// "Alias.X=…" → "X"; rejects "core.editor=vi".
// https://regex101.com/?flavor=javascript&regex=%5Ealias%5C.%28%5B%5E%3D%5D%2B%29&flags=gim&testString=alias.x%3D!rm%20x%0AAlias.X%3Dy%0Acore.editor%3Dvi
const GIT_ALIAS = /^alias\.([^=]+)/i
/**
 * Whether git's words WORDS (its command at AT) run an alias the line itself defines with `-c` or `--config-env`
 * before the subcommand (`git -c alias.x='!rm a' x`). One defined and not run (`git -c alias.p=… status`) is no call.
 */
function runsGitAlias(words: readonly string[], at: number): boolean {
  if (baseName(words[at]) !== GIT_COMMAND) return false
  const rest = words.slice(at + 1)
  const end = gitSubcommandIndex(rest)
  const settings = rest.slice(0, end).flatMap((word, k) => {
    if (word === '-c' || word === CONFIG_ENV) return [rest[k + 1] ?? '']
    return word.startsWith(`${CONFIG_ENV}=`) ? [word.slice(CONFIG_ENV.length + 1)] : []
  })
  const subcommand = (rest[end] ?? '').toLowerCase()
  return settings.some(setting => GIT_ALIAS.exec(setting)?.[1]?.toLowerCase() === subcommand)
}
/**
 * Why a statement's command is read nowhere: `expanded`, its name is built when the line runs (`runsUnnamed`);
 * `defined`, it gives a later command a body (`definesCommand`).
 */
export type UnnamedCommand = 'expanded' | 'defined'
/**
 * Whether one statement runs a command this cannot name before the line runs (`namedWhenRun`), or hands a script
 * built from an expansion to a shell (`handsOnScript`: `bash -c "$CMD"`, `eval "rm $F"`, not `bash -c 'rm "$1"'`).
 * Decided before its write targets are read: such a command may be any command, writing anything.
 */
function runsUnnamed(stmt: Statement, words: readonly string[], fed: string | undefined): boolean {
  const at = executableIndex(words)
  return namedWhenRun(words, at) || (handsOnScript(words, at, fed) && expandingSigns(stmt.text, EXPANDING).size > 0) ||
    expandsHeredocScript(stmt, words, at, fed)
}
// A function's head as its first word: "f()", "f(){", "f()(", "a.b-c()"; rejects "f", "()" and "x=f()".
// https://regex101.com/?flavor=javascript&regex=%5E%5B%5E%3D%28%29%5D%2B%5C%28%5C%29&flags=gm&testString=f%28%29%0Af%28%29%7B%0Af%28%29%28%0Aa.b-c%28%29%0Af%0A%28%29%0Ax%3Df%28%29
const FUNCTION_NAME_HEAD = /^[^=()]+\(\)/
// The pair of words that follows a function's name when a space parts them: "()", "(){".
const FUNCTION_PARENS = '()'
// A function's head at the start of its unwrapped text, with the space after it: "f() ", "f () ", "function f ",
// "function f() "; rejects "f a", "x=f() " and "echo f()".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Afunction%5Cs%2B%5B%5E%5Cs%28%29%7B%7D%3B%26%7C%3C%3E%5D%2B%28%3F%3A%5Cs%2A%5C%28%5Cs%2A%5C%29%29%3F%7C%5B%5E%5Cs%3D%28%29%7B%7D%3B%26%7C%3C%3E%5D%2B%5Cs%2A%5C%28%5Cs%2A%5C%29%29%5Cs%2A&flags=gm&testString=f%28%29%20%7B%20rm%20a%0Af%20%28%29%20%28%20rm%20a%20%29%0Afunction%20f%20%7B%20rm%20a%0Afunction%20f%28%29%20%7B%20rm%20a%0Af%20a%0Ax%3Df%28%29%20%7B%0Aecho%20f%28%29
const FUNCTION_DEFINITION = /^(?:function\s+[^\s(){};&|<>]+(?:\s*\(\s*\))?|[^\s=(){};&|<>]+\s*\(\s*\))\s*/
// What opens a function's body after its head: a brace group or a subshell.
const FUNCTION_BODY = /^[{(]/
/**
 * Whether WORDS, whose command is at AT, define a shell function: "f()", "f(){", "function f", or "f ()" when the
 * statement's TEXT (unwrapped, as typed) is a definition head with a body after it. `grep "()" a.ts` and `echo "()"`
 * hold `()` as an operand only, quoted, and are no definition.
 */
function definesFunction(words: readonly string[], at: number, text: string): boolean {
  if (words[at] === 'function' || FUNCTION_NAME_HEAD.test(words[at] ?? '')) return true
  if (!words[at + 1]?.startsWith(FUNCTION_PARENS)) return false
  const head = FUNCTION_DEFINITION.exec(text)
  return head !== null && FUNCTION_BODY.test(text.slice(head[0].length))
}
// The variables through which Bash takes a function or an alias from its environment or a plain assignment:
// "BASH_FUNC_f%%=() { … }", "BASH_ALIASES[r]=rm"; rejects "MY_BASH_ALIASES" and "BASH_ENV".
// https://regex101.com/?flavor=javascript&regex=%5CbBASH_%28%3F%3AFUNC_%7CALIASES%5Cb%29&flags=gm&testString=BASH_FUNC_f%25%25%3D%28%29%20%7B%20rm%20a%3B%20%7D%0ABASH_ALIASES%5Br%5D%3Drm%0AMY_BASH_ALIASES%0ABASH_ENV
const DEFINES_BY_VARIABLE = /\bBASH_(?:FUNC_|ALIASES\b)/
// enable's option that loads a builtin from a shared object, which may take any command's name: "-f", "-nf"; not "-n".
// https://regex101.com/?flavor=javascript&regex=%5E-%5Ba-zA-Z%5D%2Af&flags=gm&testString=-f%0A-nf%0A-n
const LOADS_BUILTIN = /^-[a-zA-Z]*f/
/**
 * Whether one statement's WORDS (TEXT as typed) give a later command a meaning this reads nowhere: an alias, which
 * stands for any words before the ones typed after it (`alias r=rm` then `r ../x`), a function or an alias set through
 * Bash's variables (`BASH_FUNC_f%%=…`, `BASH_ALIASES[r]=…`), or a builtin loaded from a file (`enable -f`).
 */
function definesCommand(text: string, words: readonly string[]): boolean {
  if (DEFINES_BY_VARIABLE.test(text) || DEFINES_BY_VARIABLE.test(words.join(' '))) return true
  const at = executableIndex(words)
  const rest = words.slice(at + 1)
  if (words[at] === 'alias') return rest.some(word => word.includes('='))
  return words[at] === 'enable' && rest.some(word => LOADS_BUILTIN.test(word))
}
// The trap actions that run no script: reset ("-") and ignore ("").
const TRAP_NO_SCRIPT: ReadonlySet<string> = new Set(['-', ''])
/** The script a `trap` statement's WORDS (unmarked, its command at AT) sets, or undefined for one that sets none. */
function trapScript(words: readonly string[], at: number): string | undefined {
  if (words[at] !== 'trap') return undefined
  const rest = words.slice(at + 1)
  const first = rest.findIndex(word => !word.startsWith('-') || word === '-' || word === END_OF_OPTIONS)
  const action = rest[first] === END_OF_OPTIONS ? rest[first + 1] : rest[first]
  return action === undefined || TRAP_NO_SCRIPT.has(action) ? undefined : action
}
// The setting that moves Git's work tree, as `-c` or `--config-env` gives it (a key in any case). Matches "core.worktree=/x",
// "core.workTree=/x"; rejects "core.editor=vi".
// https://regex101.com/?flavor=javascript&regex=%5Ecore%5C.worktree%3D&flags=gm&testString=core.worktree%3D%2Fx%0Acore.workTree%3D%2Fx%0Acore.editor%3Dvi
const GIT_WORKTREE_SETTING = /^core\.worktree=/i
// git's option that gives a setting by the name of the variable holding its value: `--config-env=core.worktree=VAR`.
const CONFIG_ENV = '--config-env'
// The length of the `$TMPDIR` or `${TMPDIR}` that opens WORD at AT; 0 for any other `$` form.
const tmpDirLength = (word: string, at: number): number => TMPDIR_HEAD.exec(word.slice(at))?.[0].length ?? 0
const TMPDIR_NAME = 'TMPDIR'
/** Whether COMMAND may write under `$TMPDIR`, so its reader needs the value: by that name, or in a folder `mktemp` makes. */
export const usesTmpDir = (command: string): boolean => command.includes(TMPDIR_NAME) || command.includes('mktemp')
// The most folders a leading `cd` sequence is followed into; past it the folder is unknown (each `cd x;` doubles them).
const MAX_FOLDERS = 8

/**
 * Whether TEXT spells TMPDIR anywhere but right after a `$` the shell expands (`'$TMPDIR'`, `\$TMPDIR`, `"$"TMPDIR`,
 * `$'…'`). `shellWords` drops the quotes that tell those apart, so such a statement's `$TMPDIR` words are not read.
 */
function quotesTmpDir(text: string): boolean {
  if (text.includes("$'")) return true
  const expanding = expandingSigns(text)
  for (let at = text.indexOf(TMPDIR_NAME); at >= 0; at = text.indexOf(TMPDIR_NAME, at + 1)) {
    if (!expanding.has(at - 1) && !(text[at - 1] === '{' && expanding.has(at - 2))) return true
  }
  return false
}

// The characters that open an expansion: a `$` and a backquote.
const EXPANDING = '$`'
/** Where TEXT holds one of SIGNS (a `$` by default) the shell expands: one outside single quotes and not escaped. */
function expandingSigns(text: string, signs = '$'): Set<number> {
  const expanding = new Set<number>()
  let quote = ''
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!
    if (quote === "'") {
      if (ch === "'") quote = ''
    } else if (ch === '\\') i++
    else if (signs.includes(ch)) expanding.add(i)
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
function literalWord(word: string, quotedTmpDir: boolean): { value: string; unreadable: boolean } {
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

/** At most MAX_FOLDERS folders, else the one unknown folder. */
const capped = (dirs: ReadonlySet<string | undefined>): ReadonlySet<string | undefined> => dirs.size > MAX_FOLDERS ? new Set([undefined]) : dirs
// A word that changes the shell's folder, wherever a command may start: "cd x", "{ cd x", "f(){ cd x", "a && pushd b";
// not "abcd", "src/cd/x" or "cd.ts". Over-reads "echo cd": the command is then refused, never let through.
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5B%5Cs%3B%26%7C%28%7B%21%5D%29%28%3F%3Acd%7Cpushd%7Cpopd%29%28%3F%3D%5B%5Cs%3B%26%7C%29%5D%7C%24%29&flags=gm&testString=cd%20x%0A%7B%20cd%20x%0Af%28%29%7B%20cd%20x%0Aa%20%26%26%20pushd%20b%0Aabcd%0Asrc%2Fcd%2Fx%0Acd.ts
const DIR_CHANGE = /(?:^|[\s;&|({!])(?:cd|pushd|popd)(?=[\s;&|)]|$)/
const baseName = (word = ''): string => word.replace(LEADING_FOLDERS, '')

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
function decodeShellWord(word: string): { value: string; unreadable: boolean } {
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
function scanRedirectTargets(text: string): { targets: string[]; unreadable: boolean } {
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

/**
 * Whether REL, a path inside the checkout, lies in a cache or build-output folder, which a member's Bash may write
 * outside its own paths=. Never a pass on its own: `.swarm/` and another member's claim are checked first.
 */
export function isCachePath(rel: string): boolean {
  return rel.split('/').some(seg => WRITE_CACHE_DIRS.has(seg))
}

/** How many segments of REL lie below its outermost cache or build-output folder: 2 for `src/dist/a/x.js`, 0 for `build`. */
export function belowCacheFolder(rel: string): number {
  const segments = rel.split('/')
  return segments.length - 1 - segments.findIndex(seg => WRITE_CACHE_DIRS.has(seg))
}

/**
 * A target word as Bash writes it: DECODED is one `shellWords` gave (quotes already off), else a raw redirection target,
 * decoded here once. `$TMPDIR` at its head becomes TMP_DIR, so the caller still resolves it: a link under it may lead anywhere.
 */
function resolveBashTarget(word: string, dirs: ReadonlySet<string | undefined>, tmpDir: string, decoded?: { quotedTmpDir: boolean }):
  { paths: string[]; unreadable: boolean } {
  const read = decoded ? literalWord(word, decoded.quotedTmpDir) : decodeShellWord(word.trim())
  if (read.unreadable) return { paths: [], unreadable: true }
  let cleaned = read.value
  if (!cleaned || cleaned === DEV_NULL || DESCRIPTOR.test(cleaned)) return { paths: [], unreadable: false }
  // $TMPDIR is read at the head of a word only, and not climbed out of with `..`.
  if (cleaned.includes(TEMP_DIR)) {
    if (!cleaned.startsWith(TEMP_DIR) || cleaned.includes('..') || cleaned.includes(TEMP_DIR, 1)) return { paths: [], unreadable: true }
    cleaned = tmpDir + cleaned.slice(TEMP_DIR.length)
  }
  if (cleaned.startsWith('/')) return { paths: [cleaned], unreadable: false }
  const folders = [...dirs]
  if (folders.includes(undefined)) return { paths: [], unreadable: true }
  return { paths: folders.map(dir => `${dir}/${cleaned}`), unreadable: false }
}

// An assignment Bash takes before a command where `assignment` reads none: `+=` or an array element. Matches "X+=1",
// "A[0]=1" (and "X=1", which `scanPrefixes` skips first); rejects "rm" and "=x".
// https://regex101.com/?flavor=javascript&regex=%5E%5BA-Za-z_%5D%5Cw%2A%28%3F%3A%5C%5B%5B%5E%5C%5D%5D%2A%5C%5D%29%3F%5C%2B%3F%3D&flags=gm&testString=X%2B%3D1%0AA%5B0%5D%3D1%0AX%3D1%0Arm%0A%3Dx
const LATER_ASSIGNMENT = /^[A-Za-z_]\w*(?:\[[^\]]*\])?\+?=/

/**
 * The files a command's words write, or `unreadable` when a write command takes them from its input (`xargs rm`).
 * Only the commands listed here are read: an interpreter or a tool that writes on its own (`python3 -c`, `git checkout`)
 * names no file this can see.
 */
function commandWriteOperands(words: readonly string[]): { operands: string[]; unreadable: boolean } {
  const at = executableIndex(words)
  // `X+=1 rm -r src` removes src: Bash runs the word after such an assignment, which `scanPrefixes` reads as the command.
  if (words.length > at + 1 && LATER_ASSIGNMENT.test(words[at] ?? '')) return { operands: [], unreadable: true }
  const cmd = words[at] === undefined ? undefined : baseName(words[at])
  if (cmd !== undefined && RUNNERS.has(cmd) && !PREFIXES.has(cmd)) return { operands: [], unreadable: true }
  const found = cmd === undefined ? undefined : writeOperands(cmd, words.slice(at + 1))
  const fromStdin = words.slice(0, at).some(w => PREFIXES.get(baseName(w))?.fromStdin)
  return { operands: found ?? [], unreadable: fromStdin && found !== undefined }
}

/**
 * REST without its options: the words that are none, and the value of each option named in VALUED, given as the next
 * word (`-t dir`), attached to a short one, alone or last in a cluster (`-tdir`, `-ne s/a/b/`), or after `=` (`--size=0`).
 * A letter in OWN_VALUE takes the rest of its cluster as its own (sed's `-i.bak`), so no letter after it is read.
 * Everything after `--` is an operand.
 */
function splitOptions(rest: readonly string[], valued: readonly string[] = [], ownValue = ''): { operands: string[]; values: Map<string, string> } {
  const operands: string[] = []
  const values = new Map<string, string>()
  for (let j = 0; j < rest.length; j++) {
    const word = rest[j]!
    if (word === END_OF_OPTIONS) {
      operands.push(...rest.slice(j + 1))
      break
    }
    const option = word.startsWith('-') ? valuedOption(word, valued, ownValue) : undefined
    if (option) values.set(option.name, option.value ?? rest[++j] ?? '')
    else if (!word.startsWith('-')) operands.push(word)
  }
  return { operands, values }
}

/** The option of VALUED that WORD gives, with the value WORD itself carries (`--size=0`, `-tdir`); none means the next word is it. */
function valuedOption(word: string, valued: readonly string[], ownValue: string): { name: string; value?: string } | undefined {
  if (word.startsWith('--')) {
    const equals = word.indexOf('=')
    const name = equals < 0 ? word : word.slice(0, equals)
    if (!valued.includes(name)) return undefined
    return equals < 0 ? { name } : { name, value: word.slice(equals + 1) }
  }
  const letters = word.slice(1)
  const at = [...letters].findIndex((ch, k) => valued.includes(`-${ch}`) && !letters.slice(0, k).split('').some(c => ownValue.includes(c)))
  if (at < 0) return undefined
  const name = `-${letters[at]}`
  const attached = letters.slice(at + 1)
  return attached ? { name, value: attached } : { name }
}

// A destination that is the folder itself or its parent, which always exist. Matches ".", "..", "src/..", "./"; rejects "src", "a.b" and "...".
// https://regex101.com/?flavor=javascript&regex=%28%3F%3A%5E%7C%5C%2F%29%5C.%7B1%2C2%7D%5C%2F%2A%24&flags=gm&testString=.%0A..%0Asrc%2F..%0A.%2F%0Asrc%0Aa.b%0A...
const HERE_OR_ABOVE = /(?:^|\/)\.{1,2}\/*$/
// `cp -T`/`mv -T`: the destination is filled itself, never entered. Matches "-T", "-rT", "--no-target-directory"; rejects "-t" and "-r".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BA-SU-Za-z%5D%2AT%5BA-Za-z%5D%2A%7C--no-target-directory%29%24&flags=gm&testString=-T%0A-rT%0A--no-target-directory%0A-t%0A-r
const NO_TARGET_DIRECTORY = /^(?:-[A-SU-Za-z]*T[A-Za-z]*|--no-target-directory)$/

function linkedTargets(cmd: string, sources: readonly string[], dest: string): string[] {
  if (cmd !== 'ln') return []
  return sources.flatMap(src => (src.startsWith('/') ? [src] : [src, `${dest}/${src}`, `${dest}/../${src}`]))
}

function destEntry(dest: string, isWhole: boolean, fillsDest: boolean): string {
  const prefix = isWhole ? TREE : fillsDest ? '' : FOLDER
  return prefix + dest
}

/**
 * What `mv`, `cp`, `ln` and `install` write: the destination, and the file each source lands on there (the guard cannot
 * tell a folder from a file, so both are named); for `mv` its sources too, which it removes.
 */
function destinations(cmd: string, rest: readonly string[]): string[] {
  const { operands, values } = splitOptions(rest, ['-t', '--target-directory', ...(VALUED_OPTIONS[cmd] ?? [])])
  const into = values.get('-t') ?? values.get('--target-directory')
  // `install -d` makes every folder it names.
  if (into === undefined && cmd === 'install' && rest.some(w => INSTALL_DIRECTORIES.test(w) || w === '--directory')) return operands
  const singleLn = cmd === 'ln' && into === undefined && operands.length === 1
  const sources = singleLn || into !== undefined ? operands : operands.slice(0, -1)
  const dest = singleLn ? '.' : (into ?? operands.at(-1))
  if (dest === undefined || (!singleLn && into === undefined && operands.length < 2)) return []
  // A glob or variable in a source's name stays in the word, so the target is read as unreadable.
  const landed = sources.map(src => `${dest.replace(TRAILING_SLASHES, '')}/${baseName(src.replace(TRAILING_SLASHES, ''))}`)
  const trees = cmd === 'mv' || (cmd === 'cp' && rest.some(w => RECURSIVE.test(w)))
  // Without `-t`, a recursive copy may fill DEST itself (`-T`, no DEST yet, BSD's `cp -R a/ dest`), and so may one folder moved.
  // `.` and `..` are folders that exist, so what goes there lands under its own name (`mv x .`), unless its contents
  // are asked for: `-T`, or BSD's `cp -R a/ .`.
  const fillsDest = rest.some(w => NO_TARGET_DIRECTORY.test(w)) || (cmd === 'cp' && sources.some(src => src.endsWith('/')))
  const isWhole = trees && into === undefined && (cmd === 'cp' || sources.length === 1) && (fillsDest || !HERE_OR_ABOVE.test(dest))
  // A link is a way to write what it points to, from a folder no claim covers (`ln -s .swarm/r "$TMPDIR/l"`): what it
  // points to is checked as written, whole. A symbolic link's relative target is read from the link's folder, or the
  // destination's when that is a folder: both are named, and from the shell's folder as `ln` without `-s` reads it.
  const linked = linkedTargets(cmd, sources, dest)
  return [...(cmd === 'mv' ? moved(sources) : []), ...tree(linked), destEntry(dest, isWhole, fillsDest), ...(trees ? tree(landed) : landed)]
}

/** What `install` writes: its destinations, and BSD's `-M` metalog beside them. */
function installWrites(cmd: string, rest: readonly string[]): string[] {
  const metalog = splitOptions(rest, VALUED_OPTIONS[cmd]).values.get(INSTALL_METALOG)
  return metalog === undefined ? destinations(cmd, rest) : [...destinations(cmd, rest), metalog]
}

/** The files `chmod` or `chown` changes: its words without the flags and the mode or owner (which `--reference` replaces). */
function modeOperands(rest: readonly string[]): string[] {
  const files: string[] = []
  let needsMode = true
  for (let j = 0; j < rest.length; j++) {
    const word = rest[j]!
    if (word === END_OF_OPTIONS) {
      files.push(...rest.slice(j + (needsMode ? 2 : 1)))
      break
    }
    if (word === '--reference' || word.startsWith('--reference=')) {
      needsMode = false
      if (word === '--reference') j++
    // Only the known flags are skipped: "-x" or "-rwx" is the mode.
    } else if (MODE_FLAGS.test(word) || LONG_OPTION.test(word)) continue
    else if (needsMode) needsMode = false
    else files.push(word)
  }
  return rest.some(w => MODE_RECURSIVE.test(w)) ? tree(files) : files
}

/** The files `sed -i` or `perl -i` rewrites, or undefined when it edits none in place. */
function editedInPlace(rest: readonly string[], isSed = false): string[] | undefined {
  // BSD sed's `-i ''`: the empty word is the backup suffix, not the script.
  const words = rest.filter((w, j) => !(w === '' && rest[j - 1] === '-i'))
  if (!words.some(w => IN_PLACE.test(w) || w.startsWith('--in-place'))) return undefined
  const { operands, values } = splitOptions(words, isSed ? ['-e', '-f', '--expression', '--file'] : ['-e', '-E', '-f', '--expression', '--file'], IN_PLACE_LETTER)
  // Without an option that gives the script, the first operand is the script.
  const files = values.size ? operands : operands.slice(1)
  const suffixes = words.map(w => inPlaceSuffix(w, isSed)).filter(s => s !== undefined)
  const attached = suffixes.flatMap(suffix => files.flatMap(file => backupsOf(file, suffix)))
  return [...files, ...attached, ...(isSed ? bsdBackups(rest, operands, values.size > 0) : [])]
}

/**
 * The backups BSD sed writes where GNU's reads none: after a bare `-i` BSD takes the next word as the suffix
 * (`sed -i .bak p f` writes `f.bak`, `sed -i .bak/../x p f` writes `x`, `sed -i -e p f` writes `f-e`), GNU as the script
 * or an option. Both readings are named, since the guard cannot tell which sed runs: GNU's `sed -i s/a/b/ f1 f2` then
 * names a path that is none beside `f2`, and is refused where a claim does not cover it. Only a suffix attached
 * (`-i.bak`) or BSD's empty one (`-i ''`) reads one way.
 */
function bsdBackups(words: readonly string[], operands: readonly string[], hasScriptOption: boolean): string[] {
  const at = words.findIndex(w => IN_PLACE.test(w) && w.endsWith(IN_PLACE_LETTER) && inPlaceSuffix(`${w}x`, true) !== undefined)
  const suffix = at < 0 ? undefined : words[at + 1]
  if (!suffix) return []
  const others = operands.filter((_, j) => j !== operands.indexOf(suffix))
  // Without an option that gives the script, BSD's next operand is the script.
  const files = hasScriptOption ? others : others.slice(1)
  return files.flatMap(file => backupsOf(file, suffix))
}

/** The backup suffix an in-place option word gives (`-i.bak`, `--in-place=.orig`), or undefined when it gives none. */
function inPlaceSuffix(word: string, isSed = false): string | undefined {
  const equals = word.indexOf('=')
  if (word.startsWith(IN_PLACE_LONG)) return equals < 0 ? undefined : word.slice(equals + 1) || undefined
  if (!IN_PLACE.test(word)) return undefined
  const at = word.indexOf(IN_PLACE_LETTER)
  const valueLetters = isSed ? SED_VALUE_LETTERS : PERL_VALUE_LETTERS
  if (word.slice(1, at).split('').some(letter => valueLetters.includes(letter))) return undefined
  return word.slice(at + 1) || undefined
}

/**
 * Where the backup of FILE goes for SUFFIX: the name with SUFFIX after it, or, when SUFFIX holds `*`, SUFFIX with each
 * `*` replaced by the file's name. sed puts its base name there, perl the name as given; both read in either folder.
 */
function backupsOf(file: string, given: string): string[] {
  // A quoted `*` is still sed's and perl's own.
  const suffix = given.split(QUOTED_CHAR + BACKUP_NAME).join(BACKUP_NAME)
  if (!suffix.includes(BACKUP_NAME)) return [file + suffix]
  const base = baseName(file)
  const named = suffix.split(BACKUP_NAME).join(base)
  return [named, file.slice(0, file.length - base.length) + named, suffix.split(BACKUP_NAME).join(file)]
}

/**
 * Whether PATH has a `..` after a name: Git folds it off the name as written, while the guard resolves the name first, so
 * through a link (`src/link -> ../safe/deep`) `src/link/../other` is `src/other` to Git and `safe/other` to the guard.
 * Read part by part, so `src/link//../x` and `src/link/./../x` are caught too. Leading `..` parts climb from the shell's
 * own folder, already resolved, and read the same both ways: "../x" is no climb after a name, "a..b/c" none at all.
 */
function climbsAfterName(path: string): boolean {
  const parts = path.split('/').filter(part => part !== '' && part !== '.')
  const firstName = parts.findIndex(part => part !== '..')
  return firstName >= 0 && parts.indexOf('..', firstName) > firstName
}

/**
 * Whether FILES are not the paths git writes: another repository or work tree, a pathspec file, pathspec magic, which
 * `--literal-pathspecs` (ISLITERAL) turns off (`:notes` then names the file `:notes`), or a `..` after a name, which
 * Git folds as written and the guard after following links.
 */
function gitPathsUnread(isElsewhere: boolean, isLiteral: boolean, args: readonly string[], files: readonly string[]): boolean {
  return isElsewhere || args.some(w => w.startsWith(PATHSPEC_FROM_FILE)) || (!isLiteral && files.some(f => f.startsWith(PATHSPEC_MAGIC))) ||
    files.some(climbsAfterName)
}

const GIT_GLOBAL_VALUED = new Set([
  '-C', '-c', '--git-dir', '--work-tree', '--namespace', '--config-env', '--exec-path', '--super-prefix', '--attr-source', '--list-cmds',
])

/**
 * The files a git command rewrites or removes by name: `checkout <paths>` with or without `--`, `restore`, `rm`, `mv`. One that takes
 * the whole work tree (`reset --hard`, `stash`, `clean`, `checkout .`) writes files no word names: unreadable, so refused.
 */
function gitFiles(rest: readonly string[]): string[] | undefined {
  let at = 0
  let isElsewhere = false
  let isLiteral = false
  for (; at < rest.length && rest[at]!.startsWith('-'); at++) {
    const tok = rest[at]!
    const setting = tok.startsWith(`${CONFIG_ENV}=`) ? tok.slice(CONFIG_ENV.length + 1) : rest[at + 1] ?? ''
    const movesTree = (tok === '-c' || tok.startsWith(CONFIG_ENV)) && GIT_WORKTREE_SETTING.test(setting)
    if (GIT_ELSEWHERE.test(tok) || tok === ICASE_PATHSPECS || movesTree) isElsewhere = true
    if (GIT_GLOBAL_VALUED.has(tok)) at++
    if (tok === LITERAL_PATHSPECS || tok === NO_LITERAL_PATHSPECS) isLiteral = tok === LITERAL_PATHSPECS
  }
  const sub = rest[at]
  const args = rest.slice(at + 1)
  const dashes = args.indexOf(END_OF_OPTIONS)
  let files: string[] | undefined
  if (sub !== undefined && GIT_NAMES_FILES.has(sub)) files = dashes >= 0 ? args.slice(dashes + 1) : splitOptions(args, GIT_VALUED[sub]).operands
  else if (sub === 'checkout' && dashes >= 0) files = args.slice(dashes + 1)
  else if (sub !== undefined && GIT_WHOLE_TREE[sub]?.(args)) files = [UNREAD_WORD]
  // Without `--` a word may be a branch or a file, and Git decides by what exists: each is read as a file it rewrites.
  // A branch is switched to with `git switch`, or made with an option that takes no file.
  else if (sub === 'checkout' && !args.some(w => CHECKOUT_MAKES_BRANCH.has(w))) files = args.filter(w => !w.startsWith('-'))
  // In another repository or work tree, matched in any case, or named by a pathspec file or magic, the paths are not
  // these words. A quoted glob is still Git's own, save in `mv`, which takes its paths as written: it names the folder it may match in.
  if (!files || gitPathsUnread(isElsewhere, isLiteral, args, files)) return files && [UNREAD_WORD]
  return isLiteral || sub === 'mv' ? files : files.map(pathspecFolder)
}

/**
 * What a pathspec WORD (marked by `shellWords(…, true)`) may touch: the word itself when it holds no glob or escape;
 * else the folder before its first `*`, `?`, `[` or `\`, which holds every path Git can match with it, since Git
 * compares that part as written and its glob crosses `/` only after it (`app/[id]/page.tsx` and `app/[id]` → `app`,
 * `src/*.ts` → `src`, `a\b` → `.`, the folder the command runs in). UNREAD_WORD when what follows that part may leave
 * the folder: a `..`, which Git folds before it matches (`app/[id]/../../x/*` reaches `x`), or a shell expansion.
 */
function pathspecFolder(word: string): string {
  const starts = [PATHSPEC_ESCAPE, ...PATHSPEC_GLOBS.map(glob => QUOTED_CHAR + glob)].map(mark => word.indexOf(mark)).filter(at => at >= 0)
  if (!starts.length) return word
  const cut = word.lastIndexOf('/', Math.min(...starts))
  const after = literalWord(word.slice(cut + 1), false)
  const isBounded = !after.unreadable && !after.value.includes(TEMP_DIR) && !after.value.split('/').includes('..')
  if (!isBounded) return UNREAD_WORD
  return cut < 0 ? '.' : word.slice(0, cut) || '/'
}

/** The commands find's words REST run: each `-exec` (and its like) to its `;`, or to `+` after `{}`. */
function findCommands(rest: readonly string[]): string[][] {
  return rest.flatMap((w, j) => {
    if (!FIND_RUNS.test(w)) return []
    const end = rest.findIndex((x, k) => k > j && (x === ';' || (x === '+' && (rest[k - 1] === FOUND || rest[k - 1] === QUOTED_FOUND))))
    return [rest.slice(j + 1, end < 0 ? rest.length : end)]
  })
}
/** The folders `find` starts from when `-delete`, or `-exec` of a command that writes, changes what lies under them. */
function findRoots(rest: readonly string[]): string[] | undefined {
  // The operands a command find runs writes, or undefined when it writes none. A command left unnamed may write.
  const written = (words: readonly string[]): string[] | undefined => {
    const at = executableIndex(words)
    return words[at] === undefined ? [] : writeOperands(baseName(words[at]), words.slice(at + 1))
  }
  const runs = findCommands(rest).map(written).filter(ops => ops !== undefined)
  if (!runs.length && !rest.includes('-delete')) return undefined
  const first = rest.findIndex(w => FIND_EXPRESSION.test(w))
  const roots = rest.slice(0, first < 0 ? rest.length : first)
  // A found file (`{}`) lies under a root; any other operand is a place of its own: `-exec cp {} src/peer/ ;`.
  const named = runs.flat().map(w => marked(w).word).filter(w => !w.includes(FOUND))
  return [...(roots.length ? roots : ['.']), ...named]
}

type Writes = (cmd: string, rest: readonly string[]) => string[] | undefined
const singleTargets: Writes = (cmd, rest) => {
  const { operands } = splitOptions(rest, VALUED_OPTIONS[cmd])
  if (NAMED_TARGET_CMDS.has(cmd)) return rest.some(w => RECURSIVE.test(w)) ? moved(operands) : operands.map(w => NAME + w)
  return operands
}
// Every command whose written files are read off its words; a function declaration is hoisted, so `findRoots` may ask it back.
const WRITERS: ReadonlyMap<string, Writes> = new Map<string, Writes>([
  ...[...SINGLE_TARGET_CMDS].map((cmd): [string, Writes] => [cmd, singleTargets]),
  ...[...MODE_TARGET_CMDS].map((cmd): [string, Writes] => [cmd, (_cmd, rest) => modeOperands(rest)]),
  ...['mv', ...DEST_TARGET_CMDS].map((cmd): [string, Writes] => [cmd, destinations]),
  ['install', installWrites],
  ['dd', (_cmd, rest) => rest.filter(w => w.startsWith(DD_OUTPUT)).map(w => w.slice(DD_OUTPUT.length))],
  ['sed', (_cmd, rest) => editedInPlace(rest, true)],
  ['perl', (_cmd, rest) => editedInPlace(rest)],
  ['git', (_cmd, rest) => optional(gitFiles(rest), tree)],
  ['find', (_cmd, rest) => optional(findRoots(rest), tree)],
])

/** The operands CMD writes among REST, or undefined when CMD is no command read here. */
function writeOperands(cmd: string, rest: readonly string[]): string[] | undefined {
  return WRITERS.get(cmd)?.(cmd, rest)
}

/** The folder a statement that is nothing but `cd <literal folder>` moves the shell to, with `$TMPDIR` read as TMP_DIR. */
function plainCd(stmt: Statement, tmpDir: string): string | undefined {
  // In a pipeline `cd` runs in a subshell and moves nothing.
  if (stmt.next === '|' || stmt.inner?.length || stmt.unread) return undefined
  const words = withoutRedirects(shellWords(stmt.text, true)).words
  if (words.length !== 2 || words[0] !== 'cd' || !stmt.text.startsWith('cd') || words[1]!.startsWith('-')) return undefined
  // `shellWords` took the quotes off already: the word is not decoded a second time.
  const read = literalWord(words[1]!, quotesTmpDir(stmt.text))
  if (read.unreadable || !read.value) return undefined
  return read.value.startsWith(TEMP_DIR) ? tmpDir + read.value.slice(TEMP_DIR.length) : read.value
}

/**
 * Where `cd TO` from FROM lands: Bash takes `..` off the folder as written, before it follows any link. Undefined when
 * that climbs above `/` or FROM is unknown.
 */
function cdFolder(from: string | undefined, to: string): string | undefined {
  if (!to.startsWith('/') && from === undefined) return undefined
  const path = to.startsWith('/') ? to : `${from}/${to}`
  if (!path.startsWith('/')) return undefined
  const parts: string[] = []
  for (const part of path.split('/')) {
    if (part === '..') {
      if (!parts.length) return undefined
      parts.pop()
    } else if (part && part !== '.') parts.push(part)
  }
  return `/${parts.join('/')}`
}

/** Whether a statement may change the folder its shell is in: `cd`, `pushd`, `popd` anywhere in it, `env -C`, `sudo -D`/`-i`/`--login`. */
function changesDir(stmt: Statement): boolean {
  if (DIR_CHANGE.test(stmt.text)) return true
  const words = withoutRedirects(shellWords(closesAfter(unwrap(stmt.text, true).text).text)).words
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
const ARITHMETIC = '(('

/** Whether STMT may give the variable NAME another value. Over-reads: the command is then refused, never let through. */
function mayRebind(stmt: Statement, name: string): boolean {
  if (stmt.unread || ASSIGNING_EXPANSION.test(stmt.text)) return true
  const words = shellWords(stmt.text)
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
  // NAME with no `$` before it, inside arithmetic, which may set it (`((f++))`). Matches "f"; rejects "$f" and "of".
  // https://regex101.com/?flavor=javascript&regex=%28%3F%3C%21%5B%5Cw%24%5D%29f%28%3F%21%5Cw%29&flags=gm&testString=f%0A%24f%0Aof
  return stmt.text.includes(ARITHMETIC) && new RegExp(String.raw`(?<![\w$])${name}(?!\w)`).test(stmt.text)
}

/**
 * TOP without the assignments that lead it, each `$f` and `${f}` they name replaced by the `$TMPDIR` path it holds
 * (`f="$TMPDIR/a" && x > "$f"`), so that path is read as if it were spelled. Only a name this can follow: one no
 * statement of the line (REST and NESTED) may set again. Any other `$f` stays a variable, which no reader names.
 * A script the line hands on (`$(…)`, `bash -c`) keeps its own text, so a `$f` in it is still refused.
 * Only on the line that sets it: where the name is read-only the assignment fails, and bash, which gives up the rest
 * of that line, runs the next one with the old value.
 * The folder `mktemp -d` makes is read the same way (`d=$(mktemp -d) && x > "$d/a"`), but only down the `&&` chain it
 * opens: where it failed the name is empty, and `cd "$d"` or `rm -rf "$d"/a` would mean another folder.
 */
function withHeldTmpPaths(top: readonly Statement[], nested: readonly Statement[], isUnread: boolean): readonly Statement[] {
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
  if (isMade && [...top, ...nested].some(stmt => shellWords(stmt.text).join(' ').includes(PARENT))) return top
  for (const name of held.keys()) if (others.some(stmt => mayRebind(stmt, name))) return top
  const last = rest.findIndex(stmt => stmt.endsLine || (isMade && !ONLY_AFTER.has(stmt.next)))
  const spelled = rest.map((stmt, at) => last < 0 || at <= last ? { ...stmt, text: spellHeld(stmt.text, held) } : stmt)
  return spelled.reduce((size, stmt) => size + stmt.text.length, 0) > HELD_CHARS ? top : spelled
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
/** TEXT with each variable of HELD the shell expands replaced by its value. */
function spellHeld(text: string, held: ReadonlyMap<string, string>): string {
  // One pass: rebuilt at each sign, 11,000 of them cost seconds.
  const { said, from } = [...expandingSigns(text)].reduce<{ readonly said: string; readonly from: number }>((done, at) => {
    VARIABLE_AT.lastIndex = at
    const [whole = '', bare, braced, modifier = ''] = VARIABLE_AT.exec(text) ?? []
    const value = held.get(bare ?? braced ?? '')
    return value === undefined || modifier ? done : { said: done.said + text.slice(done.from, at) + value, from: at + whole.length }
  }, { said: '', from: 0 })
  return said + text.slice(from)
}

/**
 * The files a member's Bash command writes, as far as its text names them: redirections and the operands of the
 * commands `writeOperands` lists, in the command itself and in every script it runs (`sh -c`, `eval`, a substitution).
 * `..` and symlink segments are kept, so the caller resolves real paths before it checks `.swarm/` and `paths=`.
 * `unreadable`: a target is no literal path, or is relative to a folder this cannot follow. Only `cd <literal>`
 * statements that lead the command are followed, each to the folder it names and, where it may have failed, to the
 * one before it; any other change of folder leaves every relative target unreadable, as does a statement of the line
 * that has the shell read a file this cannot see (`source x`, `BASH_ENV=x`), which may `cd`, redefine the command or
 * write anywhere. `$TMPDIR` at the head of a word is TMP_DIR (the hooks' own TMPDIR, which every Bash child inherits;
 * '' when unset, as Bash expands it).
 * `trees`, when any: the targets written as a whole folder (`rm -r`, `mv`, `chmod -R`, `find -delete`, `git rm`), whose claimed files inside are written too.
 * `folders`, when any: the targets that are only where a copy lands (`cp a dest`): one that is a folder is not written, the file in it is.
 * `names`, when any: the targets whose own name is removed (`rm link`), so a link there is not followed.
 * Neither holds a target the command also writes in any other way.
 * `byGit`: a git command writes some of the targets, so a Git variable the shell inherits would move them.
 * `unnamed`: a statement runs a command named only when the line runs (`expanded`: `$X a`, `env "$X=1" git rm a`,
 * `bash -c "$CMD"`) or gives a later command a body this reads nowhere (`defined`: a function, an alias, a trap), so the
 * line is `unreadable` before any target is read; the first such statement's kind, which the caller's refusal names.
 * `hiddenWrite`: the line is `unreadable` for a reason no unnamed command explains (a file the shell reads, a target read
 * from a variable, a Git variable or a `TMPDIR` set on the line, a script it cannot read at all), so an init held in a
 * variable of the line is no excuse for it.
 * `heldInit`: the line is `unreadable` for nothing but the one board `init` it holds in a variable of the line, which
 * writes a run rather than a project file: exactly one such statement and the substitution it runs in, every other
 * statement of the line named and readable. The exception excuses that invocation alone, never a neighbour.
 */
export function bashWriteTargets(command: string, cwd: string, tmpDir = ''):
  { targets: string[]; unreadable: boolean; trees?: string[]; folders?: string[]; names?: string[]; byGit?: true; unnamed?: UnnamedCommand; hiddenWrite?: true; heldInit?: true } {
  const scripts = scriptsRun(command)
  const nested = scripts.slice(1).filter(script => script !== UNREAD).flatMap(scanShell)
  const top = withHeldTmpPaths(scanShell(command), nested, scripts.includes(UNREAD))
  const held = heldBoardNames(command)
  const isHeldInit = (stmt: Statement): boolean => held.length > 0 && runsHeldInitStatement(stmt, held)
  // The statement the init runs in, and a statement that is nothing else than the substitution holding it (`R=$(… init …)`).
  const holdsInit = (stmt: Statement): boolean => held.length > 0 && (stmt.inner ?? []).some(body => scanShell(body).some(isHeldInit))
  const led = leadingFolders(top, cwd, tmpDir)
  const rest = top.slice(led.lead)
  // Fail closed: one change of folder this does not follow, and no relative target is known.
  const isLost = [...rest, ...nested].some(changesDir)
  // Each statement with what it writes, so the one held init can be told from the neighbours it is no excuse for.
  const pieces: { written: Written; init: boolean; holds: boolean }[] = led.found.map(written => ({ written, init: false, holds: false }))
  const addPiece = (stmt: Statement, written: Written): void => {
    pieces.push({ written, init: isHeldInit(stmt), holds: holdsInit(stmt) })
  }
  let dirs = led.dirs
  for (const stmt of rest) {
    addPiece(stmt, statementWrites(stmt, isLost ? NOWHERE : dirs, tmpDir))
    if (stmt.next !== '&&' && stmt.next !== '|') dirs = capped(new Set([...dirs, ...led.failed]))
  }
  nested.forEach(stmt => addPiece(stmt, statementWrites(stmt, isLost ? NOWHERE : led.everywhere, tmpDir)))
  const found = pieces.map(piece => piece.written)
  const targets = [...new Set(found.flatMap(f => f.targets))]
  const trees = [...new Set(found.flatMap(f => f.trees))]
  // A command that sets TMPDIR writes wherever it says; a git command's operands, wherever a Git variable named in any
  // script of the line moves them (`eval` and quotes decoded: `"GIT"_DIR`), or one a builtin sets under a name built
  // when it runs (`export $G=/x`), or by a file it reads. Anywhere in the line, not only before the git: stricter, and
  // no order to get wrong. Only git reads them: another command's targets stay known.
  const byGit = found.some(f => f.byGit)
  const movesGitPaths = byGit && scripts.some(script => GIT_ENV.test(script) || GIT_ENV.test(shellWords(script).join(' ')) || hidesEnvironment(script))
  // A file the shell reads may `cd`, redefine a command or write anywhere, and a line that only reads one names no target
  // to warn it by: `source ./cleanup.sh` is refused on its own, with no other write in it to be read beside.
  const readsFile = scripts.some(readsUnseenFile)
  // `$TMPDIR` is the hooks' own only while the line leaves it alone: `read TMPDIR <<< /project/src; x > $TMPDIR/a` writes
  // in the checkout. Asked only when a target may have come from it.
  const tmpRoot = tmpDir.replace(TRAILING_SLASHES, '')
  const movesTmpDir = usesTmpDir(command) && targets.some(target => target.startsWith(tmpRoot)) &&
    [...top, ...nested].some(stmt => mayRebind(stmt, TMPDIR_NAME))
  // What an unnamed command does not explain: a write this cannot name for any other reason, which no init excuses.
  const hidesWrites = scripts.includes(UNREAD) || SETS_TMPDIR.test(command) || movesTmpDir || found.some(f => f.unreadable && !f.unnamed) ||
    movesGitPaths || readsFile
  const unreadable = hidesWrites || found.some(f => f.unreadable)
  const firm = new Set(found.flatMap(f => f.firm))
  const only = (paths: readonly string[]): string[] => [...new Set(paths)].filter(path => !firm.has(path))
  const folders = only(found.flatMap(f => f.folders))
  const names = only(found.flatMap(f => f.names))
  const unnamed = found.find(f => f.unnamed)?.unnamed
  // One held init excuses what it hides only where it is all the line hides: a second such statement, or any neighbour
  // unnamed or unreadable besides the substitution it runs in, is a write this cannot place beside it.
  const heldInit = pieces.filter(piece => piece.init).length === 1 && !hidesWrites &&
    !pieces.some(piece => !piece.init && !piece.holds && (piece.written.unreadable || piece.written.unnamed))
  return {
    targets, unreadable, ...(trees.length ? { trees } : {}), ...(folders.length ? { folders } : {}), ...(names.length ? { names } : {}),
    ...(byGit ? { byGit } : {}), ...(unnamed ? { unnamed } : {}), ...(hidesWrites ? { hiddenWrite: true as const } : {}),
    ...(heldInit ? { heldInit: true as const } : {}),
  }
}

type Folders = ReadonlySet<string | undefined>
/**
 * What one piece of a command writes: its targets, those of them written as whole folders, those that are only a
 * copy's destination folder or a removed name, those written in any other way (FIRM), whether one could not be read,
 * and whether a command that names git wrote some of its operands (BYGIT: a Git variable moves them).
 */
interface Written {
  readonly targets: readonly string[]
  readonly trees: readonly string[]
  readonly folders: readonly string[]
  readonly names: readonly string[]
  readonly firm: readonly string[]
  readonly unreadable: boolean
  readonly byGit: boolean
  // A command this cannot name before the line runs, or a body it reads nowhere: unreadable, whatever it writes.
  readonly unnamed?: UnnamedCommand
}
// The one unknown folder: every relative target read from it is unreadable.
const NOWHERE: Folders = new Set([undefined])

/** The targets WORDS name from DIRS, each as `resolveBashTarget` reads it. */
function wordsWrite(words: readonly string[], dirs: Folders, tmpDir: string, decoded?: { quotedTmpDir: boolean }): Written {
  const read = words.map(given => {
    const { mark, word } = marked(given)
    return { mark, ...resolveBashTarget(word, dirs, tmpDir, decoded) }
  })
  const pathsOf = (isWanted: (mark: string) => boolean): string[] => read.filter(r => isWanted(r.mark)).flatMap(r => r.paths)
  return {
    targets: pathsOf(() => true),
    trees: pathsOf(mark => mark === TREE || mark === MOVED),
    folders: pathsOf(mark => mark === FOLDER),
    names: pathsOf(mark => mark === NAME || mark === MOVED),
    firm: pathsOf(mark => mark === '' || mark === TREE),
    unreadable: read.some(r => r.unreadable),
    byGit: false,
  }
}

const NOTHING_READ: Written = { targets: [], trees: [], folders: [], names: [], firm: [], unreadable: true, byGit: false }
const UNNAMED: Readonly<Record<UnnamedCommand, Written>> = { expanded: { ...NOTHING_READ, unnamed: 'expanded' }, defined: { ...NOTHING_READ, unnamed: 'defined' } }

/** What one statement writes from DIRS: its redirections, then the operands of its command. */
function statementWrites(stmt: Statement, dirs: Folders, tmpDir: string): Written {
  if (stmt.unread) return NOTHING_READ
  const read = withoutRedirects(shellWords(closesAfter(unwrap(stmt.text, true).text).text, true))
  // A write behind rtk's wrapper is that same write; an rtk form no reader here can place may write anything.
  const rtk = withoutRtk(read.words)
  if (rtk.unknown) return NOTHING_READ
  const words = [...rtk.words]
  const { fed } = read
  if (runsUnnamed(stmt, words, fed)) return UNNAMED.expanded
  if (definesCommand(stmt.text, words)) return UNNAMED.defined
  const at = executableIndex(words)
  if (runsGitAlias(words, at)) return UNNAMED.defined
  // A function's body runs where its call does, which only a later statement of this line can be: read it here.
  if (definesFunction(words, at, closesAfter(unwrap(stmt.text, true).text).text.trimStart())) return functionBodyWrites(stmt, dirs, tmpDir)
  const trap = trapScript(withoutRedirects(shellWords(closesAfter(unwrap(stmt.text, true).text).text)).words, at)
  // A redirect beside the registration (`trap ':' EXIT > log`) truncates its file as the trap is set, before the action runs.
  if (trap !== undefined) return withStatementRedirects(trapWrites(trap, tmpDir), stmt, dirs, tmpDir)
  if (runsMulticall(words, at)) return NOTHING_READ
  const redir = scanRedirectTargets(stmt.text)
  if (redir.unreadable) return NOTHING_READ
  const redirected = wordsWrite(redir.targets, dirs, tmpDir)
  if (boardCalls(stmt.text).length && !hasOutputRedirect(stmt.text)) return redirected
  const found = commandWriteOperands(words)
  const operands = wordsWrite(found.operands, dirs, tmpDir, { quotedTmpDir: quotesTmpDir(stmt.text) })
  return {
    targets: [...redirected.targets, ...operands.targets],
    trees: [...redirected.trees, ...operands.trees],
    folders: [...redirected.folders, ...operands.folders],
    names: [...redirected.names, ...operands.names],
    firm: [...redirected.firm, ...operands.firm],
    unreadable: redirected.unreadable || operands.unreadable || found.unreadable,
    // git's operands are read off these same decoded words, so no git that writes one escapes a word named git (`g\it`, `find -exec git`).
    byGit: Boolean(operands.targets.length) && words.some(word => baseName(word) === GIT_COMMAND),
  }
}

/** What the body of the function STMT defines writes from DIRS; unreadable when its head cannot be told from it. */
function functionBodyWrites(stmt: Statement, dirs: Folders, tmpDir: string): Written {
  const text = closesAfter(unwrap(stmt.text, true).text).text.trimStart()
  const head = FUNCTION_DEFINITION.exec(text)
  return head ? statementWrites({ ...stmt, text: text.slice(head[0].length) }, dirs, tmpDir) : UNNAMED.defined
}

/**
 * BODY's writes for STMT beside its own redirections, read from DIRS: a trap's registration redirect writes its file
 * where the statement runs, the action's own targets later. A body this cannot name writes anywhere already.
 */
function withStatementRedirects(body: Written, stmt: Statement, dirs: Folders, tmpDir: string): Written {
  const redir = scanRedirectTargets(stmt.text)
  const redirected = wordsWrite(redir.targets, dirs, tmpDir)
  return {
    targets: [...body.targets, ...redirected.targets],
    trees: [...body.trees, ...redirected.trees],
    folders: [...body.folders, ...redirected.folders],
    names: [...body.names, ...redirected.names],
    firm: [...body.firm, ...redirected.firm],
    unreadable: body.unreadable || redir.unreadable || redirected.unreadable,
    byGit: body.byGit || redirected.byGit,
    ...(body.unnamed ? { unnamed: body.unnamed } : {}),
  }
}

/**
 * What a trap's SCRIPT writes when it runs: at the shell's exit or a signal, wherever the shell then stands, so a
 * relative target is read from no known folder.
 */
function trapWrites(script: string, tmpDir: string): Written {
  const read = bashWriteTargets(script, '', tmpDir)
  const loose = new Set([...read.folders ?? [], ...read.names ?? []])
  return {
    targets: read.targets, trees: read.trees ?? [], folders: read.folders ?? [], names: read.names ?? [],
    firm: read.targets.filter(target => !loose.has(target)),
    unreadable: read.unreadable, byGit: Boolean(read.byGit), ...(read.unnamed ? { unnamed: read.unnamed } : {}),
  }
}

/**
 * The `cd <literal>` statements that lead TOP, followed: LEAD of them, the folders the shell may be in after them
 * (DIRS), those it is still in where a `cd … &&` failed (FAILED: what runs after the chain ends runs there), every
 * folder met on the way (EVERYWHERE, with the unknown one past MAX_FOLDERS), and what their redirections write.
 */
function leadingFolders(top: readonly Statement[], cwd: string, tmpDir: string):
  { lead: number; dirs: Folders; failed: Folders; everywhere: Folders; found: Written[] } {
  let dirs: Folders = new Set([cwd || undefined])
  let failed: Folders = new Set()
  const everywhere = new Set(dirs)
  const found: Written[] = []
  let lead = 0
  for (; lead < top.length; lead++) {
    const stmt = top[lead]!
    const to = plainCd(stmt, tmpDir)
    if (to === undefined) break
    const redir = scanRedirectTargets(stmt.text)
    const redirWords = wordsWrite(redir.targets, dirs, tmpDir)
    found.push(redir.unreadable ? { ...redirWords, unreadable: true } : redirWords)
    // A `cd` after `||` is skipped when the one before it worked: the shell may still be where it was.
    const moved = new Set([...[...dirs].map(d => cdFolder(d, to)), ...(top[lead - 1]?.next === '||' ? dirs : [])])
    if (stmt.next === '&&') {
      failed = capped(new Set([...failed, ...dirs]))
      dirs = capped(moved)
    } else {
      // The chain ends here: a `cd` it skipped after one that failed leaves the shell where that one did.
      dirs = capped(new Set([...dirs, ...moved, ...failed]))
      failed = new Set()
    }
    moved.forEach(d => everywhere.add(d))
  }
  if (capped(everywhere) !== everywhere) everywhere.add(undefined)
  return { lead, dirs, failed, everywhere, found }
}
