// The write-target and commit guards: the files a Bash command writes and the commits it makes, read as the shell runs
// it. Needs the engine only for the file system and git.
import type { EngineInterface } from 'claude-code'

import { boardCalls, CASE_PATTERN, closesAfter, COMMITTING, GIT_BUILTINS, hasOutputRedirect, heldBoardNames, INPUT_PATH, isOverlong, leadsWithQuotedAssignment, looseWords, makesCommit, MAN, manPagers, NAMES_COMMIT, type ParsedBoardCall, PRINTERS, printersMayRun, QUOTED_CHAR, RUNNERS, runsHeldInitStatement, scanShell, scriptsRun, shellLaunch, SHELLS, shellWords, type Statement, suCommand, TRAILING_SLASHES, UNREAD, unseenFiles, unwrap, withoutRedirects } from '../command'
import { baseName, changesDir, decodeShellWord, DESCRIPTOR, END_OF_OPTIONS, executableIndex, EXPANDING, expandingSigns, expands, flockInlineScript, INERT, isBuiltName, isLongOption, literalAssignment, literalWord, mayRebind, mayResplit, opensTmpDirUnquoted, normalizePath, opensCompound, plainCd, PREFIXES, PRINTF_VARIABLE, quotesTmpDir, resolveRealPath, scanRedirectTargets, setsInHeredoc, TEMP_DIR, TMPDIR_NAME, UNRESOLVED_PATH, withHeldLiterals, withHeldTmpPaths, withoutRtk } from './shell'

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
      for (const word of looseWords(text)) {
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
      if (shell.file === '_' || shell.file === UNREAD || /[$`]/.test(shell.file ?? '')) return !checkLimit && NAMES_COMMIT.test(command) ? HIT : end(here)
      return end(here)
    }
    if (name === 'eval') {
      // eval runs its words in this shell: a cd there moves it. Words a variable fills in may be any command.
      if (checkLimit && args.some(arg => arg === '_' || /[$`]/.test(arg))) return isChild ? end(here) : end(UNKNOWN, UNKNOWN)
      if ((/[$`]/.test(args.join(' ')) || args.includes('_')) && (mayCommit(args) || NAMES_COMMIT.test(command))) return HIT
      const ran = await run(args.join(' '), from, depth + 1)
      return ran.hit ? HIT : isChild ? end(here) : ran
    }
    if (name === MAN) {
      for (const pager of manPagers(words)) if ((await run(pager, from, depth + 1)).hit) return HIT
      return end(here)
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
    if (depth > 8) return HIT
    const statements = scanShell(script)
    // ponytail: depth and passes bound a script that nests or loops without end; past the depth the script is refused, past the passes when it names a commit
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
    const typed = shellWords(closesAfter(unwrap(stmt).text).text)
    const { words: bare, fed } = withoutRedirects(unseenFiles(typed))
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
/** Whether WORD, given as a script, is an interpreter's own input or a text made when the line runs (`<(…)`, `/dev/fd/3`). */
const isInputScript = (word: string): boolean => word === STDOUT || word === UNREAD || INPUT_PATH.test(word)
// The runners whose `run` comes before the script.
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
    if (option.test(word) || isInputScript(word)) return true
    if (word === END_OF_OPTIONS) return k + 1 < args.length ? isInputScript(args[k + 1]!) : isFed
    if (k === 0 && word === RUN_WORD && SCRIPT_RUNNERS.has(program)) continue
    if (!/^[-+]/.test(word)) return false
    if (MODULE_OPTION.test(word) && PYTHON_NAMES.some(name => program.startsWith(name))) return false
    // Its value is the next word, which is no option of its own (`-W ignore`, `-X dev`).
    if (valued.includes(word)) k++
  }
  return isFed || !args.length
}

/**
 * Whether COMMAND runs a git command that makes a commit (`git commit`, `git merge`, `git -c alias.x=… x`), read off the
 * statements of every script it runs (`bash -c 'git commit'` among them): one the reader cannot follow counts as one, as
 * a commit it cannot see is still a commit.
 */
export function runsCommit(command: string): boolean {
  return scriptsRun(command).some(script => script === UNREAD || scanShell(script).some(stmt => {
    if (stmt.unread) return true
    // The `)` that ends a subshell is no part of its last word: `(git pull)` runs `pull`.
    const rtk = withoutRtk(withoutRedirects(shellWords(closesAfter(unwrap(stmt).text).text)).words)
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
  }))
}

// A command that writes a file by name, read off the text alone: the fallback's test when no reader of its own ran.
// A path before the name is the same command (`/bin/rm`), so the name is read past it.
const MAY_WRITE_WORD = /(?:^|[\s;&|(])(?:[^\s;&|()]*\/)?(?:tee|sed|perl|rm|rmdir|unlink|mkfifo|mv|cp|install|ln|touch|mkdir|truncate|chmod|chown|dd|find|git|patch|sort|split|tar|rsync|curl|wget|ssh-keygen|crontab)(?=[\s;&|)]|$)/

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
  clean: args => {
    const { has } = readOptions(args, 'e', ['--exclude'])
    return !has('-n', '--dry-run') || args.some(w => w.startsWith('--no-'))
  },
  stash: args => args[0] !== 'list' && args[0] !== 'show',
  reset: args => args.some(w => ['--hard', '--merge', '--keep'].some(name => isLongOption(w, name))),
  // Without `--` (read by name above): every file, or a forced switch.
  checkout: args => args.includes('.') || readOptions(args, 'bB', []).has('-f') || args.some(w => isLongOption(w, '--force')),
  // `--orphan` starts from an empty tree: every tracked file is removed.
  switch: args => readOptions(args, 'cC', []).has('-f') || args.some(w => ['--force', '--discard-changes', '--orphan'].some(name => isLongOption(w, name))),
}
// `git checkout` options that make or detach a branch: no word after them is a file.
const CHECKOUT_MAKES_BRANCH = new Set(['-b', '-B', '--orphan', '--detach', '-d'])
// Leads a word its command writes as a whole tree (`rm -r dir`, `mv dir x`), where another member's claim inside it is written too.
const TREE = '\u0004'
const tree = (words: readonly string[]): string[] => words.map(w => w === OWN_SETTINGS ? w : TREE + w)
// Marks a destination that is only the folder a copy lands in when it is one: the file landing there is named beside it.
const FOLDER = '\u0005'
// Marks a target whose own name is removed, never its content: `rm link` takes the link away, not what it points to.
const NAME = '\u0006'
// Marks a target that is both: a whole folder, or the link that stands for one, taken away under its own name (`mv link x`, `rm -r link`).
const MOVED = '\u0007'
const moved = (words: readonly string[]): string[] => words.map(w => MOVED + w)
// Stands for a file of the person's own settings that its command names by no path: `git config --global`, `npm config set`.
const OWN_SETTINGS = '\u0008'
const MARKS: ReadonlySet<string> = new Set([TREE, FOLDER, NAME, MOVED, OWN_SETTINGS])
/** The mark that leads WORD ('' for none), and the word without it. */
const marked = (word: string): { mark: string; word: string } => (MARKS.has(word[0] ?? '') ? { mark: word[0]!, word: word.slice(1) } : { mark: '', word })
const optional = <T>(words: T[] | undefined, f: (w: T[]) => string[]): string[] | undefined => words && f(words)
// An option that makes a command take whole trees: "-r", "-Rf", "-a", "--recursive"; rejects "-f" and "--force".
// Over-reads a file named "-r" after `--`.
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BA-QS-Zb-qs-z%5D%2A%5BrRa%5D%5BA-Za-z%5D%2A%7C--re%3F%7C--rec%5Ba-z%5D%2A%7C--ar%5Ba-z%5D%2A%29%24&flags=gm&testString=-r%0A-Rf%0A-a%0A-fr%0A--recursive%0A--rec%0A--archive%0A-f%0A--force%0A--reference
const RECURSIVE = /^(?:-[A-QS-Zb-qs-z]*[rRa][A-Za-z]*|--re?|--rec[a-z]*|--ar[a-z]*)$/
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
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BHLPfhvc%5D%2AR%5BRHLPfhvc%5D%2A%7C--rec%5Ba-z%5D%2A%29%24&flags=gm&testString=-R%0A-fR%0A--recursive%0A--rec%0A-f%0A-r
const MODE_RECURSIVE = /^(?:-[HLPfhvc]*R[RHLPfhvc]*|--rec[a-z]*)$/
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
// The builtins that set the variables their operands name: `export $G=/x`, `declare -x "$G"`, `read $G`.
const SETS_NAMED: ReadonlySet<string> = new Set(['export', 'declare', 'typeset', 'local', 'readonly', 'read', 'mapfile', 'readarray', 'getopts', 'let'])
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
    const words = withoutRedirects(shellWords(closesAfter(unwrap(stmt, true).text).text)).words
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
    const words = withoutRedirects(shellWords(unwrap(stmt, true).text)).words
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
  if (name === MAN) return Boolean(manPagers(words).length)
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
/** Whether STMT, whose command is at AT of WORDS, is a shell given a script no word spells: `bash <(…)`, `bash /dev/fd/3`. */
function runsUnseenScript(stmt: Statement, words: readonly string[], at: number): boolean {
  const name = baseName(words[at])
  if (!SHELLS.test(name)) return false
  const typed = unseenFiles(shellWords(closesAfter(unwrap(stmt, true).text).text))
  return shellLaunch(typed.slice(typed.findIndex(word => baseName(word) === name) + 1), name).file === UNREAD
}
// The expansions that bring a number and nothing else: "$#", "$?", "$$", "$!", "${#a}" and "${#a[@]}"; rejects "$s" and "${s}".
// https://regex101.com/?flavor=javascript&regex=%5C%24%28%3F%3A%5B%23%3F%24%21%5D%7C%5C%7B%23%5BA-Za-z_%5D%5Cw%2A%28%3F%3A%5C%5B%5B%40%2A%5D%5C%5D%29%3F%5C%7D%29&flags=gm&testString=%24%23%0A%24%3F%0A%24%24%0A%24%21%0A%24%7B%23a%7D%0A%24%7B%23a%5B%40%5D%7D%0A%24s%0A%24%7Bs%7D
const NUMERIC_EXPANSION = /\$(?:[#?$!]|\{#[A-Za-z_]\w*(?:\[[@*]\])?\})/g
const A_NUMBER = '0'
/**
 * Whether STMT holds an arithmetic command over a text the line builds as it runs: `(( x+=$s ))` evaluates what `$s`
 * brings, a `$(…)` in a subscript it holds included. A count or a status (`(( $# > 1 ))`) brings a number alone.
 */
const evaluatesExpansion = (stmt: Statement): boolean =>
  Boolean(stmt.arith) && expandingSigns(stmt.text.replace(NUMERIC_EXPANSION, A_NUMBER), EXPANDING).size > 0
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
  // An arithmetic command's words are an expression, none of them a command: `(( $# > 1 ))` runs nothing.
  if (stmt.arith) return evaluatesExpansion(stmt)
  const at = executableIndex(words, stmt.text)
  // First: the words have lost their quotes, so every reader below would skip `"x=$s"` as an assignment.
  return leadsWithQuotedAssignment(unwrap(stmt, true).text) ||
    namedWhenRun(words, at) || runsUnseenScript(stmt, words, at) || (handsOnScript(words, at, fed) && expandingSigns(stmt.text, EXPANDING).size > 0) ||
    expandsHeredocScript(stmt, words, at, fed)
}
// A function's head as its first word: "f()", "f(){", "f()(", "a.b-c()"; rejects "f", "()" and "x=f()".
// https://regex101.com/?flavor=javascript&regex=%5E%5B%5E%3D%28%29%5D%2B%5C%28%5C%29&flags=gm&testString=f%28%29%0Af%28%29%7B%0Af%28%29%28%0Aa.b-c%28%29%0Af%0A%28%29%0Ax%3Df%28%29
const FUNCTION_NAME_HEAD = /^[^=()]+\(\)/
// A function's head at the start of its unwrapped text, with the space after it: "f() ", "f () ", "function f ",
// "function f() "; rejects "f a", "x=f() " and "echo f()".
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3Afunction%5Cs%2B%5B%5E%5Cs%28%29%7B%7D%3B%26%7C%3C%3E%5D%2B%28%3F%3A%5Cs%2A%5C%28%5Cs%2A%5C%29%29%3F%7C%5B%5E%5Cs%3D%28%29%7B%7D%3B%26%7C%3C%3E%5D%2B%5Cs%2A%5C%28%5Cs%2A%5C%29%29%5Cs%2A&flags=gm&testString=f%28%29%20%7B%20rm%20a%0Af%20%28%29%20%28%20rm%20a%20%29%0Afunction%20f%20%7B%20rm%20a%0Afunction%20f%28%29%20%7B%20rm%20a%0Af%20a%0Ax%3Df%28%29%20%7B%0Aecho%20f%28%29
const FUNCTION_DEFINITION = /^(?:function\s+[^\s(){};&|<>]+(?:\s*\(\s*\))?|[^\s=(){};&|<>]+\s*\(\s*\))\s*/
/**
 * Whether WORDS, whose command is at AT, define a shell function: "f()", "f(){", "function f", or a head with blanks in
 * it ("f ()", bash's "f ( )") when the statement's TEXT (unwrapped, as typed) is that head with a body after it.
 * `grep "()" a.ts` and `echo "()"` hold `()` as an operand only, quoted, and are no definition. The body is any
 * command, not a group alone: both shells take `f () case $x in a) rm b ;; esac`, and neither runs a command whose
 * name an empty `()` follows.
 */
function definesFunction(words: readonly string[], at: number, text: string): boolean {
  if (words[at] === 'function' || FUNCTION_NAME_HEAD.test(words[at] ?? '')) return true
  const head = FUNCTION_DEFINITION.exec(text)
  return head !== null && head[0].length < text.length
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
const TRAP = 'trap'
// The trap actions that run no script: reset ("-") and ignore ("").
const TRAP_NO_SCRIPT: ReadonlySet<string> = new Set(['-', ''])
/** The script a `trap` statement's WORDS (unmarked, its command at AT) sets, or undefined for one that sets none. */
function trapScript(words: readonly string[], at: number): string | undefined {
  if (words[at] !== TRAP) return undefined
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
/** Whether COMMAND may write under `$TMPDIR`, so its reader needs the value: by that name, or in a folder `mktemp` makes. */
export const usesTmpDir = (command: string): boolean => command.includes(TMPDIR_NAME) || command.includes('mktemp')
// The most folders a line's `cd`s are followed into; past it the folder is unknown (each `cd x;` doubles them).
const MAX_FOLDERS = 8

/** At most MAX_FOLDERS folders, else the one unknown folder. */
const capped = (dirs: ReadonlySet<string | undefined>): ReadonlySet<string | undefined> => dirs.size > MAX_FOLDERS ? new Set([undefined]) : dirs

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
 * Only the commands listed here are read: an interpreter or a tool that writes on its own (`python3 -c`, `git apply`)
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
 * Everything after `--` is an operand. GIVEN holds each option as often as it is given, VALUES the last of each.
 */
function splitOptions(rest: readonly string[], valued: readonly string[] = [], ownValue = ''): { operands: string[]; values: Map<string, string>; given: [name: string, value: string][]; flags: string[] } {
  const operands: string[] = []
  const flags: string[] = []
  const given: [string, string][] = []
  for (let j = 0; j < rest.length; j++) {
    const word = rest[j]!
    if (word === END_OF_OPTIONS) {
      operands.push(...rest.slice(j + 1))
      break
    }
    // A lone `-` is an operand: `rm -` removes a file of that name, and `split - x` reads its input.
    if (!word.startsWith('-') || word === STDOUT) {
      operands.push(word)
      continue
    }
    flags.push(word)
    const option = valuedOption(word, valued, ownValue)
    if (option) given.push([option.name, option.value ?? rest[++j] ?? ''])
  }
  return { operands, values: new Map(given), given, flags }
}

// The long options that take no value and begin one that does (`--backup`, `--backup-dir`): whole as typed, never cut short.
const WHOLE_FLAGS: ReadonlySet<string> = new Set(['--backup', '--checksum', '--compress', '--partial', '--pre', '--strip', '--version'])
/** The one of VALUED that the long option NAME is, whole or cut short, as GNU's tools, git and curl take it (`--outp`). */
const wholeOption = (name: string, valued: readonly string[]): string | undefined =>
  valued.includes(name) ? name : WHOLE_FLAGS.has(name) ? undefined : valued.find(one => isLongOption(name, one))

/** The option of VALUED that WORD gives, with the value WORD itself carries (`--size=0`, `-tdir`); none means the next word is it. */
function valuedOption(word: string, valued: readonly string[], ownValue: string): { name: string; value?: string } | undefined {
  if (word.startsWith('--')) {
    const equals = word.indexOf('=')
    const name = wholeOption(equals < 0 ? word : word.slice(0, equals), valued)
    if (name === undefined) return undefined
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
// https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A-%5BA-SU-Za-z%5D%2AT%5BA-Za-z%5D%2A%7C--no-t%5Ba-z-%5D%2A%29%24&flags=gm&testString=-T%0A-rT%0A--no-target-directory%0A--no-target-dir%0A-t%0A-r
const NO_TARGET_DIRECTORY = /^(?:-[A-SU-Za-z]*T[A-Za-z]*|--no-t[a-z-]*)$/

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
  if (into === undefined && cmd === 'install' && rest.some(w => INSTALL_DIRECTORIES.test(w) || isLongOption(w, '--directory'))) return operands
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
    if (isLongOption(word, '--reference')) {
      needsMode = false
      if (!word.includes('=')) j++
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
  if (!words.some(w => IN_PLACE.test(w) || isLongOption(w, IN_PLACE_LONG))) return undefined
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
  if (isLongOption(word, IN_PLACE_LONG)) return equals < 0 ? undefined : word.slice(equals + 1) || undefined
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
  return isElsewhere || args.some(w => isLongOption(w, PATHSPEC_FROM_FILE)) || (!isLiteral && files.some(f => f.startsWith(PATHSPEC_MAGIC))) ||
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
  const named = runs.flat().map(w => w === OWN_SETTINGS ? w : marked(w).word).filter(w => !w.includes(FOUND))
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
  ['git', (_cmd, rest) => gitSetup(rest) ?? optional(gitFiles(rest), tree) ?? gitOutputs(rest)],
  ['find', (_cmd, rest) => optional(findRoots(rest), tree)],
  ['curl', (_cmd, rest) => curlWrites(rest)],
  ['wget', (_cmd, rest) => wgetWrites(rest)],
  ['ssh-keygen', (_cmd, rest) => keygenWrites(rest)],
  ['tar', (_cmd, rest) => tarWrites(rest)],
  ['bsdtar', (_cmd, rest) => tarWrites(rest)],
  ['rsync', (_cmd, rest) => rsyncWrites(rest)],
  ['patch', (_cmd, rest) => patchWrites(rest)],
  ['sort', (_cmd, rest) => someOf(readOptions(rest, 'ktSTo', ['--output', ...SORT_VALUED]).valuesOf('-o', '--output'))],
  ['split', (_cmd, rest) => splitWrites(rest)],
  ['crontab', (_cmd, rest) => rest.includes('-l') ? undefined : [OWN_SETTINGS]],
  ['pip', (_cmd, rest) => pipWrites(rest)],
  ...['npm', 'pnpm'].map((cmd): [string, Writes] => [cmd, (_cmd, rest) => configWrites(rest, true)]),
  ...['yarn', 'gh'].map((cmd): [string, Writes] => [cmd, (_cmd, rest) => configWrites(rest)]),
])

// Python's options that take a value, last in a cluster, with the value when it is attached: "-m" → ("m", ""), "-Bmpip" →
// ("m", "pip"), "-Wignore" → ("W", "ignore"); rejects "-B" and "--m".
// https://regex101.com/?flavor=javascript&regex=%5E-%5BbBdEhiIOPqRsSuvVx%5D%2A%28%5BcmWX%5D%29%28.%2A%29%24&flags=gm&testString=-m%0A-Bmpip%0A-Wignore%0A-B%0A--m
const PYTHON_VALUED = /^-[bBdEhiIOPqRsSuvVx]*([cmWX])(.*)$/
const PYTHON_VALUED_WORD = '--check-hash-based-pycs'
/** The module Python runs with ARGS and that module's own words; nothing when it runs a script, inline code or its input. */
function moduleRun(args: readonly string[]): readonly string[] {
  for (let k = 0; k < args.length; k++) {
    const word = args[k]!
    if (!word.startsWith('-') || word === END_OF_OPTIONS) return []
    const [, option, value] = PYTHON_VALUED.exec(word) ?? []
    if (option === 'c') return []
    if (option === 'm') return value ? [value, ...args.slice(k + 1)] : args.slice(k + 1)
    if (option ? !value : word === PYTHON_VALUED_WORD) k++
  }
  return []
}

/** The operands CMD writes among REST, or undefined when CMD is no command read here. */
function writeOperands(cmd: string, rest: readonly string[]): string[] | undefined {
  if (PIP_COMMAND.test(cmd)) return pipWrites(rest)
  // `python3 -m pip …` is pip.
  const [module, ...args] = PYTHON_NAMES.some(name => cmd.startsWith(name)) ? moduleRun(rest) : []
  if (module === 'pip') return pipWrites(args)
  return WRITERS.get(cmd)?.(cmd, rest)
}

// pip by any version's name: "pip", "pip3", "pip3.12"; rejects "pipx" and "pipenv".
// https://regex101.com/?flavor=javascript&regex=%5Epip%5B%5Cd.%5D%2A%24&flags=gm&testString=pip%0Apip3%0Apip3.12%0Apipx%0Apipenv
const PIP_COMMAND = /^pip[\d.]*$/
// A path of another machine, as rsync names one: "host:/x", "me@host:x"; rejects "/a:b" and "./a:b".
// https://regex101.com/?flavor=javascript&regex=%5E%5B%5E%2F%5D%2A%3A&flags=gm&testString=host%3A%2Fx%0Ame%40host%3Ax%0A%2Fa%3Ab%0A.%2Fa%3Ab
const REMOTE_PATH = /^[^/]*:/
// What parts a URL's path from the rest: its query, its fragment, and the mark of a quoted sign. "http://x/a.tgz?b" → "http://x/a.tgz".
const URL_TAIL: readonly string[] = ['?', '#', QUOTED_CHAR]
// A tool's word for its output, or its input.
const STDOUT = '-'
const HERE = '.'

/** WORDS, or undefined when there are none: a command that writes nothing is no writer, behind `xargs` too. */
const someOf = (words: string[]): string[] | undefined => words.length ? words : undefined
/** PATH as the command reads it from FOLDER, where it was sent (`git -C`, `patch -d`, `curl --output-dir`). */
const under = (folder: string | undefined, path: string): string =>
  !folder || path.startsWith('/') || path.startsWith('$') ? path : `${folder.replace(TRAILING_SLASHES, '')}/${path}`

/** What a tool's words say: its operands, its options as typed, the values of those named, and whether a flag is given, alone or in a cluster. */
interface ToolOptions {
  readonly operands: readonly string[]
  readonly flags: readonly string[]
  readonly valuesOf: (...names: string[]) => string[]
  readonly has: (...flags: string[]) => boolean
}
/**
 * REST by a tool's own options: SHORT, the letters that take a value, and LONG, the long ones that do. A long option cut
 * short is read as the one of LONG it begins, as GNU's tools and curl take it (`--outp x`).
 */
function readOptions(rest: readonly string[], short: string, long: readonly string[]): ToolOptions {
  const { operands, given, flags: typed } = splitOptions(rest, [...[...short].map(letter => `-${letter}`), ...long])
  const isIn = (word: string, flag: string): boolean => {
    if (flag.startsWith('--') || !word.startsWith('-') || word.startsWith('--')) return word === flag
    const letters = word.slice(1)
    const at = letters.indexOf(flag[1]!)
    // A letter after one that takes a value is part of that value: `-ofile` holds no `-l`.
    return at >= 0 && ![...letters.slice(0, at)].some(letter => short.includes(letter))
  }
  return {
    operands,
    flags: typed,
    valuesOf: (...names) => given.filter(([name]) => names.includes(name)).map(([, value]) => value),
    // One with a value is asked for by its whole name, however it was typed: `--files-fr list` and `--files-from=list`.
    has: (...flags) => given.some(([name]) => flags.includes(name)) || typed.some(word => flags.some(flag => isIn(word, flag))),
  }
}

/** The name a download of URL gets: its last part, without its query; OTHERWISE where the URL ends in none. */
function downloadName(url: string, otherwise: string): string {
  const cut = Math.min(...URL_TAIL.map(sign => url.indexOf(sign)).filter(at => at >= 0), url.length)
  const [, path = url] = url.slice(0, cut).split('://')
  return path.includes('/') ? path.slice(path.lastIndexOf('/') + 1) || otherwise : otherwise
}

const CURL_OUTPUTS: readonly string[] = ['-o', '--output']
const CURL_SIDE_FILES: readonly string[] = ['--dump-header', '--cookie-jar', '--trace', '--trace-ascii', '--stderr', '--libcurl', '--hsts', '--alt-svc', '--etag-save']
// `--write-out` with this in it writes a file of its own.
const WRITE_OUT_FILE = '%output'
/** What `curl` writes: `-o`, `-O` under the URL's name, and the files beside them (headers, cookies, a trace). */
function curlWrites(rest: readonly string[]): string[] | undefined {
  const { operands, valuesOf, has } = readOptions(rest, 'AbcCdDeEFHKmoPQrtTuUwxXyYz', [...CURL_OUTPUTS, ...CURL_SIDE_FILES, '--output-dir', '--config', '--cookie', '--url', '--write-out',
    '--data', '--data-raw', '--data-binary', '--data-ascii', '--data-urlencode', '--json', '--form', '--form-string', '--user', '--user-agent', '--referer', '--request'])
  // Options read from a file, which may name any output.
  if (valuesOf('-K', '--config').length || valuesOf('-w', '--write-out').some(format => format.includes(WRITE_OUT_FILE))) return [UNREAD_WORD]
  const folder = valuesOf('--output-dir').at(-1)
  const urls = [...operands, ...valuesOf('--url')]
  const isNamedByUrl = has('-O', '--remote-name', '--remote-name-all')
  const named = isNamedByUrl ? urls.map(url => under(folder, downloadName(url, UNREAD_WORD))) : []
  const files = valuesOf(...CURL_OUTPUTS).filter(file => file !== STDOUT).map(file => under(folder, file))
  const beside = valuesOf('-D', '-c', ...CURL_SIDE_FILES).filter(file => file !== STDOUT)
  return someOf([...files, ...(isNamedByUrl && !urls.length ? [UNREAD_WORD] : named), ...beside])
}

const WGET_LOGS: readonly string[] = ['-o', '--output-file', '-a', '--append-output', '--save-cookies', '--warc-file', '--hsts-file']
/** What `wget` writes: `-O`, else each URL's name in `-P`'s folder or this one, a whole tree with `-r`, and its logs. */
function wgetWrites(rest: readonly string[]): string[] | undefined {
  const { operands, valuesOf, has } = readOptions(rest, 'OoaPietTwQDARIXlUB', ['--output-document', '--directory-prefix', '--input-file', '--execute', ...WGET_LOGS.filter(one => one.startsWith('--'))])
  // A setting of its start-up file, or a list of URLs, may name any output.
  if (valuesOf('-e', '--execute', '-i', '--input-file').length) return [UNREAD_WORD]
  const logs = valuesOf(...WGET_LOGS)
  if (has('--spider', '--version', '--help')) return someOf(logs)
  const outputs = valuesOf('-O', '--output-document')
  if (outputs.length) return someOf([...outputs.filter(file => file !== STDOUT), ...logs])
  const folder = valuesOf('-P', '--directory-prefix').at(-1) ?? HERE
  const isTree = has('-r', '-m', '-p', '-x', '--recursive', '--mirror', '--page-requisites', '--force-directories')
  return [...(isTree ? tree([folder]) : operands.map(url => under(folder, downloadName(url, 'index.html')))), ...logs]
}

const PUBLIC_KEY = '.pub'
/** What `ssh-keygen` writes: the key `-f` names and its `.pub`, or with no `-f` one of the person's own. */
function keygenWrites(rest: readonly string[]): string[] | undefined {
  const { operands, valuesOf, has } = readOptions(rest, 'abCDEfFImMnNOPrRstVwYz', [])
  const [signs] = valuesOf('-Y')
  if (signs !== undefined) return signs === 'sign' ? operands.map(file => `${file}.sig`) : undefined
  // They print a key, a fingerprint or a host's line, and write none.
  if (has('-l', '-y', '-B', '-e', '-i', '-L', '-Q', '-F', '-r')) return undefined
  // A certificate goes beside the key it signs: `client.pub` and `client` both get `client-cert.pub`.
  if (valuesOf('-s').length) return operands.map(file => `${file.endsWith(PUBLIC_KEY) ? file.slice(0, -PUBLIC_KEY.length) : file}-cert${PUBLIC_KEY}`)
  const files = valuesOf('-f')
  return files.length ? files.flatMap(file => [file, `${file}${PUBLIC_KEY}`]) : [OWN_SETTINGS]
}

const TAR_VALUED = 'fCTXbgIKNVFLH'
/** `tar xfC a.tar dir`, its first word an old-style cluster whose letters take the next words in turn, as options of their own. */
function tarWords(rest: readonly string[]): readonly string[] {
  const [first = '', ...after] = rest
  if (!first || first.startsWith('-')) return rest
  const values = [...after]
  return [...[...first].flatMap(letter => TAR_VALUED.includes(letter) ? [`-${letter}`, values.shift() ?? UNREAD_WORD] : [`-${letter}`]), ...values]
}
/** What `tar` writes: the folder it extracts into, whole, or the archive it makes or changes. */
function tarWrites(rest: readonly string[]): string[] | undefined {
  const { valuesOf, has } = readOptions(tarWords(rest), TAR_VALUED, ['--file', '--directory'])
  if (has('-x', '--extract', '--get')) {
    if (has('-O', '--to-stdout')) return undefined
    // Names taken from the root as the archive gives them land anywhere.
    if (has('-P', '--absolute-names')) return [UNREAD_WORD]
    return tree([valuesOf('-C', '--directory').reduce((from, to) => under(from, to), HERE)])
  }
  const isWriting = has('-c', '-r', '-u', '-A', '--create', '--append', '--update', '--catenate', '--concatenate', '--delete')
  return isWriting ? someOf(valuesOf('-f', '--file').filter(file => file !== STDOUT)) : undefined
}

const RSYNC_FILES: readonly string[] = ['--log-file', '--write-batch', '--only-write-batch', '--backup-dir', '--partial-dir', '--temp-dir']
const RSYNC_VALUED: readonly string[] = [...RSYNC_FILES, '--rsh', '--exclude', '--include', '--filter', '--files-from', '--exclude-from', '--include-from',
  '--link-dest', '--compare-dest', '--copy-dest', '--chmod', '--chown', '--usermap', '--groupmap', '--timeout', '--contimeout', '--port', '--password-file', '--bwlimit',
  '--max-size', '--min-size', '--max-delete', '--suffix', '--info', '--debug', '--out-format', '--rsync-path', '--modify-window', '--block-size', '--sockopts', '--address',
  '--remote-option', '--read-batch', '--skip-compress', '--compress-level', '--compress-choice', '--checksum-choice', '--checksum-seed', '--iconv', '--log-file-format',
  '--outbuf', '--protocol', '--stop-after', '--stop-at', '--max-alloc', '--early-input']
/** What `rsync` writes: its last operand, as `cp` would, unless it is on another machine; its sources too when it removes them. */
function rsyncWrites(rest: readonly string[]): string[] | undefined {
  const { operands, flags, valuesOf, has } = readOptions(rest, 'efTBM@', RSYNC_VALUED)
  if (has('-n', '--dry-run', '--list-only')) return undefined
  // macOS's rsync takes a long option cut short: read so where it adds a write, never where it takes one away (`--dry-run`).
  const sources = flags.some(word => isLongOption(word, '--remove-source-files')) ? moved(operands.slice(0, -1).filter(path => !REMOTE_PATH.test(path))) : []
  const isLocal = operands.length > 1 && !REMOTE_PATH.test(operands.at(-1)!)
  // Every `--del…` removes what the source lacks: `--del`, `--delete-after`.
  const isWhole = rest.some(word => RECURSIVE.test(word)) || has('--files-from') || flags.some(word => word.startsWith('--del'))
  const landed = isLocal ? destinations('cp', [...(isWhole ? ['-r'] : []), END_OF_OPTIONS, ...operands]) : []
  return someOf([...sources, ...landed, ...valuesOf('-T', ...RSYNC_FILES)])
}

/** What `patch` writes: `-o`'s file, or the file it names with its backup and rejects. With neither, the patch names them, which no word shows. */
function patchWrites(rest: readonly string[]): string[] | undefined {
  const { operands, valuesOf, has } = readOptions(rest, 'BDFgioprVYzd', ['--output', '--reject-file', '--directory', '--input', '--strip', '--prefix', '--suffix', '--fuzz', '--get', '--ifdef', '--basename-prefix', '--version-control'])
  if (has('--dry-run', '--check', '-C', '--version', '-v', '--help')) return undefined
  const folder = valuesOf('-d', '--directory').at(-1)
  const rejects = valuesOf('-r', '--reject-file').filter(file => file !== STDOUT)
  const outputs = valuesOf('-o', '--output')
  const files = outputs.length ? outputs.filter(file => file !== STDOUT) : operands.slice(0, 1).flatMap(file => [file, `${file}.orig`, `${file}.rej`])
  // A backup's name: `-B` goes before the whole path, `-Y` before its last part, `-z` after it, alone or together.
  const suffixes = valuesOf('-z', '--suffix')
  const backups = (outputs.length ? files : operands.slice(0, 1)).flatMap(file => {
    const base = baseName(file)
    const prefixed = [...valuesOf('-B', '--prefix').map(prefix => prefix + file), ...valuesOf('-Y', '--basename-prefix').map(prefix => file.slice(0, file.length - base.length) + prefix + base)]
    return [...prefixed, ...[file, ...prefixed].flatMap(name => suffixes.map(suffix => name + suffix))]
  })
  if (!outputs.length && !files.length) return [UNREAD_WORD]
  return someOf([...files, ...backups, ...rejects].map(file => under(folder, file)))
}

const SORT_VALUED: readonly string[] = ['--key', '--field-separator', '--buffer-size', '--temporary-directory', '--parallel', '--batch-size', '--files0-from', '--random-source', '--compress-program']
/** What `split` writes: files under a prefix, `x` when it names none; `--filter` hands each to a command of its own. */
function splitWrites(rest: readonly string[]): string[] {
  const { operands, valuesOf } = readOptions(rest, 'bClnapt', ['--filter', '--bytes', '--lines', '--line-bytes', '--number', '--suffix-length', '--additional-suffix', '--separator'])
  const prefix = operands[1] ?? 'x'
  return valuesOf('--filter').length ? [UNREAD_WORD] : [prefix, `${prefix}aa`]
}

// The word before a tool's own settings, and what changes them after it: `npm config set`, `pip config unset`.
const CONFIG_WORDS: readonly string[] = ['config', 'c']
const CONFIG_CHANGES: readonly string[] = ['set', 'unset', 'delete', 'rm', 'del', 'edit', 'fix']
// The options before a package manager's subcommand that take no value.
const MANAGER_FLAGS: readonly string[] = ['-s', '--silent', '-g', '--global', '-q', '--quiet', '-d', '--verbose', END_OF_OPTIONS]
/**
 * Where among WORDS a package manager's subcommand may stand: the first word that is no option, and each one before it
 * that may be the value of an option not known here (`npm --prefix a config`). The words after it are its own, a script's
 * name and arguments with them (`npm run config -- set`); yarn's `workspace <name>` and `workspaces foreach` hand theirs on.
 */
function commandPlaces(words: readonly string[]): readonly number[] {
  const places: number[] = []
  for (let k = 0; k < words.length; k++) {
    const word = words[k]!
    const before = words[k - 1] ?? ''
    if (word.startsWith('-')) continue
    if (word === 'workspace' || (word === 'workspaces' && words[k + 1] === 'foreach')) {
      k++
      continue
    }
    places.push(k)
    if (!before.startsWith('-') || before.includes('=') || MANAGER_FLAGS.includes(before)) break
  }
  return places
}
/**
 * What a package manager's or gh's `config set` and its like change: the person's own settings, or the project's `.npmrc`
 * with npm's `--location=project`. With SETALONE the tool takes a bare `set` for `config set`; yarn's (`yarn set version`)
 * changes the project.
 */
function configWrites(rest: readonly string[], setAlone = false): string[] | undefined {
  const { valuesOf } = readOptions(rest, 'L', ['--location'])
  const isChange = commandPlaces(rest).some(place => {
    const [command = '', change = ''] = readOptions(rest.slice(place), 'L', ['--location']).operands
    return (setAlone && command === 'set') || (CONFIG_WORDS.includes(command) && CONFIG_CHANGES.includes(change))
  })
  if (!isChange) return undefined
  return valuesOf('-L', '--location').at(-1) === 'project' ? ['.npmrc'] : [OWN_SETTINGS]
}

/** What `pip` writes where its words show it: its settings, and the folder `--target`, `--prefix` or `--root` names. */
function pipWrites(rest: readonly string[]): string[] | undefined {
  const { valuesOf } = readOptions(rest, 'tcreif', ['--target', '--prefix', '--root'])
  return configWrites(rest) ?? someOf(tree(valuesOf('-t', '--target', '--prefix', '--root')))
}

const GIT_FOLDER_NAME = '.git'
const GIT_CONFIG_READS: readonly string[] = ['--get', '--get-all', '--get-regexp', '--get-urlmatch', '--get-color', '--get-colorbool', '-l', '--list']
const GIT_CONFIG_WRITES: readonly string[] = ['--add', '--replace-all', '--unset', '--unset-all', '--rename-section', '--remove-section', '-e', '--edit']
const GIT_CONFIG_READ_WORDS: readonly string[] = ['get', 'list']
const GIT_CONFIG_WRITE_WORDS: readonly string[] = ['set', 'unset', 'rename-section', 'remove-section', 'edit']
/** The settings file a `git config` with ARGS changes, run in FOLDER on the repository at GITDIR; undefined when it only reads. */
function gitConfigWrites(args: readonly string[], folder: string | undefined, gitDir: string): string[] | undefined {
  const { operands, valuesOf, has } = readOptions(args, 'f', ['--file', '--blob', '--type', '--default', '--comment', '--value', '--url'])
  const [first = ''] = operands
  const isRead = has(...GIT_CONFIG_READS) || GIT_CONFIG_READ_WORDS.includes(first)
  // One key alone is read; a key with a value is set.
  const isWrite = args.some(word => GIT_CONFIG_WRITES.some(name => word === name || isLongOption(word, name))) || GIT_CONFIG_WRITE_WORDS.includes(first) || (!isRead && operands.length > 1)
  if (!isWrite) return undefined
  const files = valuesOf('-f', '--file')
  if (files.length) return files.map(file => under(folder, file))
  const isScope = (name: string): boolean => args.some(word => isLongOption(word, name))
  // The system file is the user's own on a Homebrew git, and its hooksPath reaches every repository.
  if (isScope('--global') || isScope('--system')) return [OWN_SETTINGS]
  return [`${gitDir}/${isScope('--worktree') ? 'config.worktree' : 'config'}`]
}

const GIT_INIT_VALUED: readonly string[] = ['--initial-branch', '--template', '--separate-git-dir', '--object-format', '--ref-format']
const GIT_CLONE_VALUED: readonly string[] = [...GIT_INIT_VALUED, '--branch', '--origin', '--upload-pack', '--reference', '--reference-if-able', '--depth', '--shallow-since',
  '--shallow-exclude', '--jobs', '--config', '--filter', '--server-option', '--bundle-uri', '--revision']
/** The folder `git clone URL` makes when it names none: the URL's last part, less `.git`. */
function cloneFolder(url: string, isBare: boolean): string {
  const last = url.split(':').at(-1)!.split('/').filter(part => part !== '' && part !== GIT_FOLDER_NAME).at(-1) ?? UNREAD_WORD
  const name = last.endsWith(GIT_FOLDER_NAME) ? last.slice(0, -GIT_FOLDER_NAME.length) : last
  return isBare ? `${name}${GIT_FOLDER_NAME}` : name
}
/** What the git commands that set up a repository write: `config`, `init`, `clone` and `worktree`'s `add`, `move` and `remove`; undefined for any other. */
function gitSetup(rest: readonly string[]): string[] | undefined {
  const at = gitSubcommandIndex(rest)
  const { given } = splitOptions(rest.slice(0, at), [...GIT_GLOBAL_VALUED])
  const folder = given.filter(([name]) => name === '-C').reduce<string | undefined>((from, [, to]) => under(from, to), undefined)
  const args = rest.slice(at + 1)
  const setups: Readonly<Record<string, () => string[] | undefined>> = {
    config: () => gitConfigWrites(args, folder, under(folder, given.findLast(([name]) => name === '--git-dir')?.[1] ?? GIT_FOLDER_NAME)),
    init: () => {
      const { operands: [made = HERE], valuesOf, has } = readOptions(args, 'b', GIT_INIT_VALUED)
      return tree([has('--bare') ? made : `${made}/${GIT_FOLDER_NAME}`, ...valuesOf('--separate-git-dir')].map(path => under(folder, path)))
    },
    clone: () => {
      const { operands: [url, made], valuesOf, has } = readOptions(args, 'boujc', GIT_CLONE_VALUED)
      if (url === undefined) return []
      return tree([made ?? cloneFolder(url, has('--bare', '--mirror')), ...valuesOf('--separate-git-dir')].map(path => under(folder, path)))
    },
    worktree: () => {
      const count = WORKTREE_PATHS.get(args[0] ?? '')
      if (count === undefined) return undefined
      const paths = readOptions(args.slice(1), 'bB', ['--reason']).operands.slice(0, count)
      // Git finds the worktree to move or remove by the end of its path too: `remove wt` may be `../wt`.
      const isSuffix = args[0] !== 'add' && paths[0] !== undefined && !/^[./]/.test(paths[0])
      return tree(isSuffix ? [UNREAD_WORD] : paths.map(path => under(folder, path)))
    },
  }
  const sub = rest[at] ?? ''
  return Object.hasOwn(setups, sub) ? setups[sub]!() : undefined
}

// How many paths each `git worktree` command that writes names first: the new one, the one removed, the old and the new.
const WORKTREE_PATHS: ReadonlyMap<string, number> = new Map([['add', 1], ['remove', 1], ['move', 2]])
// The git commands whose `-o` names what they write, and those that fill a folder, this one when they name none.
const GIT_OUTPUT_LETTER: ReadonlySet<string> = new Set(['archive', 'format-patch', 'bugreport', 'diagnose'])
const GIT_FILLS_FOLDER: ReadonlySet<string> = new Set(['format-patch', 'bugreport', 'diagnose'])
/** The file or folder a git command that changes no tracked file is told to print to (`diff --output=x`, `archive -o x`, `bundle create x`, `format-patch`). */
function gitOutputs(rest: readonly string[]): string[] | undefined {
  const at = gitSubcommandIndex(rest)
  const sub = rest[at] ?? ''
  const args = rest.slice(at + 1)
  const folder = splitOptions(rest.slice(0, at), [...GIT_GLOBAL_VALUED]).given.filter(([name]) => name === '-C')
    .reduce<string | undefined>((from, [, to]) => under(from, to), undefined)
  if (sub === 'bundle') {
    const [action, file = STDOUT] = readOptions(args, '', ['--version']).operands
    return action === 'create' && file !== STDOUT ? [under(folder, file)] : undefined
  }
  const { valuesOf, has } = readOptions(args, GIT_OUTPUT_LETTER.has(sub) ? 'o' : '', ['--output', '--output-directory'])
  const outputs = valuesOf('-o', '--output', '--output-directory')
  if (!GIT_FILLS_FOLDER.has(sub)) return someOf(outputs.map(file => under(folder, file)))
  if (!outputs.length && has('--stdout')) return undefined
  return tree((outputs.length ? outputs : [HERE]).map(path => under(folder, path)))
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
 * `strays`, when any: the targets of a statement that also runs where the `cd` before it failed (`cd /tmp/x && a; b > c`), read from the folder it then stays in.
 * `names`, when any: the targets whose own name is removed (`rm link`), so a link there is not followed.
 * Neither holds a target the command also writes in any other way.
 * `byGit`: a git command writes some of the targets, so a Git variable the shell inherits would move them.
 * `settings`: a command changes the person's own settings by no path (`git config --global`, `npm config set`, `crontab`).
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
  { targets: string[]; unreadable: boolean; trees?: string[]; folders?: string[]; names?: string[]; strays?: string[]; settings?: true; byGit?: true; unnamed?: UnnamedCommand; hiddenWrite?: true; heldInit?: true } {
  const scripts = scriptsRun(command)
  const nested = scripts.slice(1).filter(script => script !== UNREAD).flatMap(scanShell)
  const isUnread = scripts.includes(UNREAD) || setsInHeredoc(command)
  const top = withHeldTmpPaths(withHeldLiterals(scanShell(command), nested, isUnread, hidesCommand), nested, isUnread)
  const held = heldBoardNames(command)
  const isHeldInit = (stmt: Statement): boolean => held.length > 0 && runsHeldInitStatement(stmt, held)
  // The statement the init runs in, and a statement that is nothing else than the substitution holding it (`R=$(… init …)`).
  const holdsInit = (stmt: Statement): boolean => held.length > 0 && (stmt.inner ?? []).some(body => scanShell(body).some(isHeldInit))
  // `cd sub` goes to a folder of CDPATH before one of the shell's own: on a line that names it only a `cd` to an
  // absolute folder is followed, as anywhere past the leading ones.
  const led = leadingFolders(command.toLowerCase().includes(CD_PATH) ? [] : top, cwd, tmpDir)
  const rest = top.slice(led.lead)
  // Fail closed: from the first change of folder this does not follow, no relative target is known.
  const lost = lostFrom(rest, nested, tmpDir)
  // Each statement with what it writes, so the one held init can be told from the neighbours it is no excuse for.
  const pieces: { written: Written; init: boolean; holds: boolean }[] = led.found.map(written => ({ written, init: false, holds: false }))
  const addPiece = (stmt: Statement, written: Written): void => {
    pieces.push({ written, init: isHeldInit(stmt), holds: holdsInit(stmt) })
  }
  let shell = led.shell
  const strays = new Set<string>()
  for (const [at, stmt] of rest.entries()) {
    const isLost = at >= lost
    const to = isLost ? undefined : plainCd(stmt, tmpDir)
    const from = isLost ? NOWHERE : shell.dirs
    const written = to === undefined ? statementWrites(stmt, from, tmpDir) : redirectWrites(stmt, from, tmpDir)
    addPiece(stmt, written)
    if (!isLost && to === undefined && shell.dirs.size > 1) {
      const meant = new Set(statementWrites(stmt, new Set([shell.meant]), tmpDir).targets)
      written.targets.filter(target => !meant.has(target)).forEach(target => strays.add(target))
    }
    // In a `&&` chain or a pipeline the next statement runs where this one did.
    if (to !== undefined || (stmt.next !== '&&' && stmt.next !== '|')) shell = stepped(shell, stmt, to, rest[at - 1]?.next === '||')
  }
  const everywhere = lost < rest.length ? NOWHERE : metFolders(shell)
  nested.forEach(stmt => addPiece(stmt, statementWrites(stmt, everywhere, tmpDir)))
  const found = pieces.map(piece => piece.written)
  const targets = [...new Set(found.flatMap(f => f.targets))]
  const trees = [...new Set(found.flatMap(f => f.trees))]
  // A command that sets TMPDIR writes wherever it says; a git command's operands, wherever a Git variable named in any
  // script of the line moves them (`eval` and quotes decoded: `"GIT"_DIR`), or one a builtin sets under a name built
  // when it runs (`export $G=/x`), or by a file it reads. Anywhere in the line, not only before the git: stricter, and
  // no order to get wrong. Only git reads them: another command's targets stay known.
  const byGit = found.some(f => f.byGit)
  const movesGitPaths = byGit && scripts.some(script => GIT_ENV.test(script) || GIT_ENV.test(looseWords(script).join(' ')) || hidesEnvironment(script))
  // A file the shell reads may `cd`, redefine a command or write anywhere, and a line that only reads one names no target
  // to warn it by: `source ./cleanup.sh` is refused on its own, with no other write in it to be read beside.
  const readsFile = scripts.some(readsUnseenFile)
  // `$TMPDIR` is the hooks' own only while the line leaves it alone: `read TMPDIR <<< /project/src; x > $TMPDIR/a` writes
  // in the checkout, and an unquoted one on a line that sets IFS is other words. Asked only when a target may have come
  // from it.
  const tmpRoot = tmpDir.replace(TRAILING_SLASHES, '')
  const movesTmpDir = usesTmpDir(command) && targets.some(target => target.startsWith(tmpRoot)) &&
    ([...top, ...nested].some(stmt => mayRebind(stmt, TMPDIR_NAME)) ||
      (mayResplit([...top, ...nested]) && [...top, ...nested].some(stmt => opensTmpDirUnquoted(stmt.text))))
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
    ...(strays.size ? { strays: [...strays] } : {}), ...(found.some(f => f.settings) ? { settings: true as const } : {}), ...(byGit ? { byGit } : {}), ...(unnamed ? { unnamed } : {}), ...(hidesWrites ? { hiddenWrite: true as const } : {}),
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
  // Whether it changes the person's own settings, in a file it names by no path.
  readonly settings?: boolean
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
    settings: read.some(r => r.mark === OWN_SETTINGS),
    byGit: false,
  }
}

const NOTHING_READ: Written = { targets: [], trees: [], folders: [], names: [], firm: [], unreadable: true, byGit: false }
const UNNAMED: Readonly<Record<UnnamedCommand, Written>> = { expanded: { ...NOTHING_READ, unnamed: 'expanded' }, defined: { ...NOTHING_READ, unnamed: 'defined' } }

/** Whether STMT names the command it runs in something only the shell expands (`$T commit`, `bash -c "$X"`). */
function hidesCommand(stmt: Statement): boolean {
  const { words, fed } = withoutRedirects(shellWords(closesAfter(unwrap(stmt, true).text).text, true))
  const rtk = withoutRtk(words)
  return rtk.unknown || runsUnnamed(stmt, [...rtk.words], fed)
}

/** What one statement writes from DIRS: its redirections, then the operands of its command. */
function statementWrites(stmt: Statement, dirs: Folders, tmpDir: string, definitions = 0): Written {
  if (stmt.unread) return NOTHING_READ
  const read = withoutRedirects(shellWords(closesAfter(unwrap(stmt, true).text).text, true))
  // A write behind rtk's wrapper is that same write; an rtk form no reader here can place may write anything.
  const rtk = withoutRtk(read.words)
  if (rtk.unknown) return NOTHING_READ
  const words = [...rtk.words]
  const { fed } = read
  if (runsUnnamed(stmt, words, fed)) return UNNAMED.expanded
  if (stmt.arith) return arithWrites(stmt, dirs, tmpDir)
  if (definesCommand(stmt.text, words)) return UNNAMED.defined
  const at = executableIndex(words)
  if (runsGitAlias(words, at)) return UNNAMED.defined
  // A function's body runs where its call does, which only a later statement of this line can be: read it here.
  if (definesFunction(words, at, closesAfter(unwrap(stmt, true).text).text.trimStart())) return functionBodyWrites(stmt, dirs, tmpDir, definitions)
  const trap = trapScript(withoutRedirects(shellWords(closesAfter(unwrap(stmt, true).text).text)).words, at)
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
    settings: operands.settings,
    // git's operands are read off these same decoded words, so no git that writes one escapes a word named git (`g\it`, `find -exec git`).
    byGit: Boolean(operands.targets.length) && words.some(word => baseName(word) === GIT_COMMAND),
  }
}

// The most definitions one statement may stack (`f() g() { … }`, `f() { g() { … } }` unsplit): each reads the rest of
// the statement again, so a run of them cost the square of its length, a minute for 64 KiB of `f() `.
const STACKED_DEFINITIONS = 8
/**
 * What the body of the function STMT defines writes from DIRS, DEFINITIONS of them read around it; unreadable when its
 * head cannot be told from it, or past STACKED_DEFINITIONS.
 */
function functionBodyWrites(stmt: Statement, dirs: Folders, tmpDir: string, definitions: number): Written {
  if (definitions >= STACKED_DEFINITIONS) return UNNAMED.defined
  // The head comes off before any `)` does: the body may be a bare `case`, whose first pattern's `)` closes nothing
  // (`f() case $x in a) rm b ;; esac`), and taken for the end of a subshell it left `a rm b`, a command named `a`.
  const text = unwrap(stmt, true).text.trimStart()
  const head = FUNCTION_DEFINITION.exec(text)
  if (!head) return UNNAMED.defined
  // The body is no arm, whatever its definition stood in: a word and `)` in it is its own last command (`a) f() ($X)`).
  // It may be an arithmetic command, which only a scan of it tells (`f() (( x+=$s ))`).
  const { arm: _arm, ...defined } = stmt
  const body = text.slice(head[0].length)
  return statementWrites({ ...defined, text: body, ...(scanShell(body)[0]?.arith ? { arith: true as const } : {}) }, dirs, tmpDir, definitions + 1)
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
    settings: body.settings,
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
    unreadable: read.unreadable, byGit: Boolean(read.byGit), settings: read.settings, ...(read.unnamed ? { unnamed: read.unnamed } : {}),
  }
}

const MKDIR = 'mkdir'
/** Whether STMT may stand among the `cd`s that lead a line: a plain `mkdir`, or a name given a literal path. Neither moves the shell. */
function staysPut(stmt: Statement): boolean {
  if (literalAssignment(stmt)) return true
  return CHAINS.has(stmt.next) && !stmt.inner?.length && !stmt.unread && stmt.text.startsWith(MKDIR) &&
    withoutRedirects(shellWords(stmt.text, true)).words[0] === MKDIR
}
// What may stand after such a statement for the next one to run in this shell, once it ended.
const CHAINS: ReadonlySet<Statement['next']> = new Set(['&&', '||', ';', ''])
// The shell's search path for `cd`, as bash names it (`CDPATH`) and as zsh's array (`cdpath`), lowered.
const CD_PATH = 'cdpath'
// bash's and zsh's commands that turn a builtin off: after `enable -n cd`, `cd` is /usr/bin/cd, which moves nothing and exits 0.
const BUILTIN_SWITCHES: ReadonlySet<string> = new Set(['enable', 'disable'])
const ROOT = '/'

/**
 * Where the shell may be as a line's statements are followed: the folders it may be in (DIRS), those it is still in
 * where a `cd … &&` failed (FAILED: what runs after the chain ends runs there), the one it is in when every `cd` worked
 * (MEANT), and every folder met on the way (EVERYWHERE).
 */
interface Shell {
  readonly dirs: Folders
  readonly failed: Folders
  readonly meant: string | undefined
  readonly everywhere: Folders
}
/** SHELL after STMT: a `cd` to TO, or a statement that moves nowhere (TO undefined). IS_AFTER_OR: the statement before it ended in `||`. */
function stepped(shell: Shell, stmt: Statement, to: string | undefined, isAfterOr: boolean): Shell {
  // A `cd` after `||` is skipped when the one before it worked: the shell may still be where it was.
  const stayed = isAfterOr ? shell.dirs : []
  const moved = new Set(to === undefined ? shell.dirs : [...[...shell.dirs].map(d => cdFolder(d, to)), ...stayed])
  const meant = to === undefined ? shell.meant : cdFolder(shell.meant, to)
  const everywhere = new Set([...shell.everywhere, ...moved])
  if (stmt.next === '&&') return { dirs: capped(moved), failed: capped(new Set([...shell.failed, ...shell.dirs])), meant, everywhere }
  // The chain ends here: a `cd` it skipped after one that failed leaves the shell where that one did.
  return { dirs: capped(new Set([...shell.dirs, ...moved, ...shell.failed])), failed: new Set(), meant, everywhere }
}
/** Every folder SHELL met, with the unknown one past MAX_FOLDERS. */
const metFolders = (shell: Shell): Folders => capped(shell.everywhere) === shell.everywhere ? shell.everywhere : new Set([...shell.everywhere, undefined])
/** What a statement that runs no command of its own (a plain `cd`, an arithmetic command) writes: the targets of its redirections, from DIRS. */
function redirectWrites(stmt: Statement, dirs: Folders, tmpDir: string): Written {
  const redir = scanRedirectTargets(stmt.text)
  const redirWords = wordsWrite(redir.targets, dirs, tmpDir)
  return redir.unreadable ? { ...redirWords, unreadable: true } : redirWords
}
/** What an arithmetic command writes: its `>` and `<` compare, so only what stands outside the expression redirects (`(( i > 5 )) > log` writes `log`). */
const arithWrites = (stmt: Statement, dirs: Folders, tmpDir: string): Written =>
  redirectWrites({ ...stmt, text: stmt.plain ?? stmt.text }, dirs, tmpDir)

/**
 * The `cd <literal>` statements that lead TOP, followed, with the `mkdir`s and literal assignments among them: LEAD of
 * them, where the shell may be after them (SHELL), and what these statements write.
 */
function leadingFolders(top: readonly Statement[], cwd: string, tmpDir: string): { lead: number; shell: Shell; found: Written[] } {
  const start: Folders = new Set([cwd || undefined])
  let shell: Shell = { dirs: start, failed: new Set(), meant: cwd || undefined, everywhere: start }
  const found: Written[] = []
  let lead = 0
  for (; lead < top.length; lead++) {
    const stmt = top[lead]!
    const to = plainCd(stmt, tmpDir)
    if (to === undefined && !staysPut(stmt)) break
    found.push(to === undefined ? statementWrites(stmt, shell.dirs, tmpDir) : redirectWrites(stmt, shell.dirs, tmpDir))
    shell = stepped(shell, stmt, to, top[lead - 1]?.next === '||')
  }
  return { lead, shell, found }
}

/**
 * Whether STMT sets a trap whose script changes folder: it runs between any two commands (`trap 'cd /x' DEBUG`), so no
 * statement's folder is known. Each script is read with those it hands on (`trap 'eval "cd /x"' DEBUG`), and one that
 * is not read counts as a change. Over-reads: any word of a statement that names `trap`.
 */
function trapMoves(stmt: Statement): boolean {
  const words = looseWords(stmt.text)
  return words.includes(TRAP) && words.some(word => scriptsRun(word).some(script => script === UNREAD || scanShell(script).some(changesDir)))
}

/**
 * The index in REST, the statements after the leading ones, from which the shell's folder is unknown; their count when
 * it never is. A `cd <literal>` past the leading ones is followed while the shell runs one statement after another: up
 * to the first loop, function or group, in whose body a later `cd` is where an earlier statement runs again. Seen live
 * (2026-12-30): `cd /scratch && sed -i … x.py && cd /project && python3 /scratch/x.py` was refused for its second `cd`.
 * Only to an absolute folder: a relative one is looked for in CDPATH, or read as a variable's name (`cdable_vars`), and
 * any command may have set those by now. Not one at the end of a pipeline or after a background command: bash runs the
 * first in a subshell, and the second before what it waits for. Not on a line that turns a builtin off anywhere
 * (`enable -n cd`). A nested script that changes folder leaves every statement unknown, as before, and so does a trap's.
 */
function lostFrom(rest: readonly Statement[], nested: readonly Statement[], tmpDir: string): number {
  if (nested.some(changesDir) || [...rest, ...nested].some(trapMoves)) return 0
  const compound = rest.findIndex(opensCompound)
  const isCdOff = [...rest, ...nested].some(stmt => looseWords(stmt.text).some(word => BUILTIN_SWITCHES.has(word)))
  const straight = compound < 0 ? rest.length : compound
  const isFollowed = (stmt: Statement, at: number): boolean =>
    !isCdOff && at < straight && Boolean(plainCd(stmt, tmpDir)?.startsWith(ROOT)) && CHAINS.has(rest[at - 1]?.next ?? '')
  const turn = rest.findIndex((stmt, at) => changesDir(stmt) && !isFollowed(stmt, at))
  // A change of folder inside a loop or a function is where the statements before it in that body run the next time.
  return turn < 0 ? rest.length : Math.min(turn, straight)
}
