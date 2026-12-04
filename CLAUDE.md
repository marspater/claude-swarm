# claude-swarm

The plugin lives in `plugins/swarm`; run everything below from there.

## Checks
- `python3 -B tests/check.py` - runs the checks the uncommitted changes need, and only those. It must pass before a commit. `--base origin/main` covers a whole branch; `--list` prints the selection and runs nothing.
- `python3 -B tests/check.py --all` - everything. It must pass before a version bump; CI runs the same checks on every push.
- What it selects from: the engine tests (`tests/test_board.py`, `tests/test_verify.py`, one test per process, several at once), `bunx tsc --noEmit`, `bun test hooks/units.test.ts hooks/graph.test.tsx`, `claude plugin test .` (host tests for `hooks/*.test.ts(x)`; 5 s limit per test) and `claude plugin validate .` (must print no "not type-checked" warning).
- An edit inside one test of `tests/test_*.py` runs that test alone. A change to `board.py` or `verify.py` runs both engine modules. Text-only changes (skills, agents, README) run the validation alone.
- A new path that needs a check gets a line in `RULES` in `tests/check.py`.
- `validate` is the type check of the host that runs the plugin: it reads the declarations the binary carries, and `check.py` fails it on an `error TS` the command itself only warns about. `tsc` reads `.claude-plugin/types`, which is stamped with the version that wrote it (`// Written by Claude Code X.`); when that is not the host's, the `types` line says so and `validate` runs with it. No command refreshes those files for a plugin loaded from a marketplace folder.
- The engine tests call `board.py` inside the test process (`tests/engine.py`), not as a process per command. `SWARM_TEST_PROCESSES=1` makes every call a real process, as CI does; a test about two commands at once, or about a process itself, uses `subprocess` directly. `CHECK_JOBS=<n>` sets how many tests run at once.

## Layout
- `skills/swarm/scripts/board.py`, `verify.py` - the engine; `common.py` holds what both use and neither owns (`git`, `clean_env`, `atomic_write`); tests in `tests/`
- `hooks/register.tsx` - hooks and pane; pure helpers in `command.ts`, `guard.ts`, `roster.ts`, `text.ts`, `graph.ts`, `hive.ts`, `palette.ts`; the board tool's field tables in `board-tool.ts`; pane pieces and the band shortcut in `view.tsx`; board commands, git and run-folder reads through `$` in `runs.ts`; hand-back types and framing in `handback.ts`
- `tests/parity.json` - vectors both Python and TypeScript must agree on; add one for any mirrored regex or rule
- `<run>/events.jsonl` - the run's debug log: every board command, post, model step (with its model), turn end, advisor call, and the kinds `refused`, `wake`, `rate-limit`, `api-failure` and `handback-file` (a closing-words file that could not be written). `board.py event` adds the hooks' lines; `export` prints it as the summary's Timeline, Models, Advisor, Compaction and Refusals sections

## Gotchas
- Host tests call tools through the `toolCall` helper, never `$.tool.call(` directly: direct calls push the validator's type check past its 2 GB limit.
- The host test runner prints no assertion detail and hides `console.log` from plugin code; log from the test file and run with unfiltered output.
- A handler such as `fs.exists` can be registered once per test; extend the `owning()` fixture instead of re-registering.
- A dense graph costs about a second per redraw under load: keep heavy fixtures in separate tests.
- Guards fail closed. Prefer over-refusing to reading real code as a comment, argument or redirection.
- A new regression must fail with its fix reverted; check that before calling it done. Revert in a scratch copy (`rsync` the plugin folder, symlink `node_modules`), never with `git stash` in this checkout: another session may be editing it.
- The plugin is read from this folder (`claude plugin update swarm@swarm-local` says so; the cache entry in `installed_plugins.json` is not what loads). An edit reaches a session at its next start or `/reload-plugins`, not while it runs: retest in the app only after one. A half-finished guard then refuses your own Bash calls: when one is refused for no reason, suspect the uncommitted `guard.ts`/`command.ts` first.
- A `tool.before` handler that throws lets the call through. A guard catches its own errors and denies, or returns the value that denies (`standingBudget` returns 0 on an unreadable roster).
- `verify.py` imports `board.py` at its top; `board.py` imports `verify` only inside functions (`import verify  # late`). Keep it that way, or one of them fails to load. `common.py` imports neither.
- `git` is bound in each engine module's own globals (`from common import git`): a test that intercepts a git call made in `board.py` patches `board.git` or `subprocess.run`, one made in `verify.py` patches `verify.git`. Some `board.py` sites still call `verify.git` through their late import.
- An atom cannot be shared between files: `read` or `update` of an imported atom fails `validate` and stops the hooks module loading, even when only the declaring file updates it (all three forms tried in 0.4.12). An atom can live in a sibling only if every `read`/`update` naming it is in that file, behind helper functions. So the pane and everything that reads or writes an atom stay in `register.tsx`, and only code that touches no atom moves out.
- `validate` reads a `ui.open`/`ui.close` id or a hook matcher only as a literal of the same file: an imported `PANE` printed `id=?`. `register.tsx` keeps its own `PANE`, typed `typeof` the one in `view.tsx` so the two cannot differ.
- Past an import, `$` is followed only into a function declaration: a moved helper that takes `$` is `function f($)`, never an arrow `const`, or `validate` fails and the module does not load.
- The verification lock (`<git dir>/.verification.lock`) is one per Git checkout, shared by every project in it and taken by `prune` too. Releasing it runs nothing itself: it lets a live waiter go on, and it does not serve an entry whose waiter is gone or that is marked `failed`, which only `dispatch` serves. A refused planned dispatch lives in `owed_dispatch` in the run's `members.json`, served by a detached `board.py dispatch --owed` waiter that holds `<run>/.dispatch-waiter` while it runs. That lock, not a PID, says a waiter is alive. Each entry has a fresh `token`; a dispatch clears only the token it started with. A test with a live waiter waits for the entry to clear (`_served`) before its temp folder goes; one whose waiter is gone or failed runs `dispatch` instead.
- `verify.py test` waits for the verification lock (up to `DEFAULT_ATTEMPT_TIMEOUT`); every other action is refused at once. A second verifier's `test` of a candidate that already passed runs nothing and exits 0. A test that needs a refusal uses `prepare`; one that needs a second real test run voids the pass first.
- Integration checkouts are removed only while their HEAD holds nothing but the candidate's own commit or commits a branch, tag or remote has (`verify.holds_commits`). A test that expects `prune` to remove one must not commit in it.
- `init` runs git (`mode_drift`, with `core.filemode=false`): a test that wants a file's bit to differ before the run sets it before `init`. `"unknown"` there means the listing failed, and the commit then holds every differing bit.
- `read`/`update` from `claude-code` must name the atom at the call (a `const` of the file): a helper that takes the atom as a parameter stops the hooks module loading, every host test fails, and so does every session started or reloaded meanwhile.
- `board.py limit` refuses a budget raise, or `budget=` lifting one, without `--raise`; the hooks pass `--raise` only with the user's figure. A test that raises a budget as the user would passes `--raise`.
- In a test that patches `subprocess.run` on `board`, the patch reaches `verify`'s git calls too (one module object): match on the argv you mean (`"prepare" in argv`).
- `tests/engine.py` gives every post, `ready` and `revise` `--no-ask` by default; a test about questions passes `--ask`/`--re`. A post without the `ask` key is a pre-0.4.12 post, and the only thing `asks()` still reads.
- `board.py stats` is dispatched before the action table and is not a board-tool action.
- `tests/parity.json` also holds vectors for `covers`, `context`, `latest`, `kinds` and `report` (a member's last-report label: `journal_view` / `reportOf`).
- A hand-back post carries `handback: true` (`post --handback`; the hooks set it on the closing words they post for a member, a paused member sets it on its own report; refused on `ready` and `revise`). `own_report`, `open_gaps` and the routine-wake rule read that field, and the `HAND-BACK` heading only on a post without `ask`.
- `tests/parity.json` is formatted by hand. Append to it as text and check it still parses; `json.dump` over it rewrites the whole file, and an exception between `open(…, "w")` and the write leaves it empty.
- Pane state that outlives an `await` (a diff, an older page, an export, a retry) is tied to its request's number (`diffAsked`, `boardNavigation`, `exportAsked`, `browseGen`): check it after every `await` and inside the `update` callback. A tab change and `resetView` bump `diffAsked` and `boardNavigation`, so a request left behind never opens later.
- In host tests the pane snapshot fills only while the pane is mounted (`$.ui.mount`) and a poll runs (`clock.advance(2000)`). `gate()` holds one answer once; make a new one to hold a second.
- A command that copies or lists `board.py` is no board command: `launches()` treats file commands (`cp`, `mv`, `ls`, `cat`…) as non-launchers. A new one must be a command that cannot run its operands (not `tar`, `rsync`, `find`, `sed`).

- The engine and the hooks decide on roster fields, post numbers, ids, digests and exit codes, never on what a post's prose seems to say. A new rule that reads wording is a defect; one that has to (a brief's shell order, a hand-back's repeat) says so in its comment and fails closed.
- A candidate records the workers that can change it: `verify.observers` leaves out a read-only member that nothing recorded waits for and that owes no finding. That is decided at `prepare` alone; afterwards the names are the candidate's own, so one an older version prepared keeps every worker.
- `prepare --quick-check` commands run first in a candidate, and with `--when-ready` once on the starting commit, in the project folder itself (`<run>/start-checks.json`, one run per commit and command; nothing is measured when the folder is already edited, has no commit, or holds another commit than the plan's `--base`). A failure recorded there is named apart in `test` and never waived by it.
- `<run>/events.jsonl` holds a `compaction` line for every decision on the coordinator's conversation, once per change of its reason (`not-owed` with `why`, `owed`, `done`, `skipped`, `failed`); each carries `route`, and `failed` means stopped for the session.

## Shipping
- Two commits on `main`: the fixes, then `Swarm plugin X.Y.Z` bumping `.claude-plugin/plugin.json`; push, then `claude plugin update swarm@swarm-local`.
- Never run a swarm in this checkout: the commit after `accept` would take every uncommitted change.
