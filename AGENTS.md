# Swarm

Agent playbook for developing the Swarm Claude Code plugin. The plugin lives in `plugins/swarm`; run checks and commands from there unless noted.

Read the relevant file in `.claude/skills/swarm-internals/references/` before editing (`testing.md`, `guards.md`, `pane.md`, `engine.md`, `verify.md`) — they own the detailed host/engine edge-case gotchas (verification lock, `owed_dispatch`, `holds_commits`, `mode_drift`, `start-checks.json`). `ARCHITECTURE.md` explains how the parts fit together and lists the known weak spots. The rules and release steps are below; `CLAUDE.md` is their short form for Claude Code, so change a rule in both.

Use `/swarm-python` for the board, verifier, locks, persisted state, and engine tests, and `/swarm-typescript` for hooks, guards, panes, and Claude Code host integration.

## Repository Map

- **Python engine (`plugins/swarm/skills/swarm/scripts/`)**
  - `board.py`: the entry point, `python3 board.py DIR ACTION …`, the name the guards know the engine by. It only starts the `board/` package, and no module of the package runs a command itself.
  - `board/`: CLI and state machine for `.swarm/<run>/` (`board.jsonl`, `members.json`, `events.jsonl`) — posts, `@mentions`, unread cursors, budgets, wakes (`wakes_coordinator`), policy (`POLICY`, `policy_of`, `accept_policy`), `milestone` / `land_milestone` / `hold_milestones` (`milestone_held` derived in `save()`, `paused_by` `"milestone-budget"` and `"milestone-boundary"`, `bind` takeover while `milestone_boundary` is set, `milestone_compact` defaulting `off`, `plan` excluded from `NO_RECOVERY` recovery), `grant`, hooks-only `approve`, `close_by_policy`, `handover` / `write_handover` (writes `<run>/handovers/<member>-<n>.json`, read back only by `close_record`, which adds an outgoing coordinator's closing words; `member.handover` is the latest `n`; `handovers/` is distinct from `<run>/handbacks/` closing-words files), `context_stop` (where `ceiling` is set: a read-only member at `CONTEXT_STOP` or a lower `context_cap`, a writer at `context_cap`, else at `CONTEXT_STOP` only with `auto_handover=on`, a verifier at its own `VERIFIER_STOP`), verdicts, attention (`attention --json` with `quiet`, `ready_to_accept`, `coordinator_wake`, `policy`, `closed_by`), export, pruning, and `stats` (`board.py <project>/.swarm stats [--runs=N] [--json]`: tokens by role and wake cause per run, archived runs included; also causes, coordinator turns (decided/relayed/noop), candidates, verifier starts, READY-to-verdict seconds, replaced members, widened claims, `grants`, `transitions`, `idle_wakes`, `policy`, `handovers`, `workers`, `milestones`, the context ledger (`context_ledger`: per member `wakes`, `cold_wakes`, `peak_held`, `avg_held`, `charged` and a derived `reread_tax`; `cold_steps` by the context they re-read; `warm_over_ttl`; `verifier_rework`; the `peak_held` percentiles; `tokens_per_accepted_milestone` and `rework_rate`), and `reconstruction` — per `replaced_by`, summing `charged` over the successor's `step` events in `events.jsonl` in file order up to where its own work begins (a writer: the first `step` whose `tools` name an edit or that carries `edited`, or its first `command` event in `{post, ready, revise, verdict}` without `--handback`; a verifier: its `verify.py test` or its verdict), beside `shed` from the predecessor's last `step` `held`; and `bare_reads`, the turns and tokens per wake cause of member turns that read the board once and did nothing else).
    Its modules, each importing only from those before it: `text`, `journal`, `slices`, `roster`, `lease`, `budget`, `posts`, `commits`, `wakes`, `goals`, `candidate`, `store`, `waiters`, `handover`, `team`, `triage`, `metrics`, `history` (the ledger across runs), `pace`, `commands` (`main`, every action). `engine.md` says what each holds.
  - `common.py`: what the package and `verify.py` both use and neither owns (`git`, `clean_env`, `atomic_write`); it imports neither.
  - `verify.py`: integrated candidate preparation (`inputs` skipping `milestone_held`), detached checks (`verify.py … checks`, run by the `board.py checks --owed` waiter holding `<run>/.checks-waiter`; the `check` record in `verification.json`, `.checks-running.json`, restart recovery after `load`, `stop_checks` from `kill`/`close`/`checks --stop`/supersede; `--final-check` as a second `tier` of that record once the verdict passed; no `policy` in `members.json` reads as `detached_checks=on`), start checks (`start-checks.json`), per-checkout verification lock (`<git dir>/.verification.lock`), tests, acceptance (`accept=user` gate on `approved.accept`; isolated `accept` and shared `commit` calling `board.land_milestone`), `commit` calling `board.close_by_policy`, and integration checkout cleanup.
- **TypeScript hooks & live pane (`plugins/swarm/hooks/`, `plugins/swarm/types/`)**
  - `hooks/hooks.json` → `hooks/register.tsx`: Claude Code hooks, `mcp__swarm__board` tool, Swarm Board pane, `/swarm-board`, `/swarm-approve`, `/swarm-kill`, and the `idle` wake.
  - Pure helpers (keep policy, parsing, and derivation here so `bun test` covers them directly):
    - `command.ts`: shell parsing, board/verify command detection, wake messages.
    - `guard.ts`: re-exports the guards of `guard/`, each module importing only from `shell.ts`: `shell.ts` (how a command is read: wrappers, quoting, folders, names it sets), `engine.ts` (what it asks of the board and of `verify.py`), `writes.ts` (what it writes and commits). Fail-closed tool guards (shared-checkout commit guard, member identity, hidden `limit` checks, hooks-only `approve` refusal, `capAllows` for capped writers, `milestone --next` compaction guard, `--raise` budget figure check, `milestone_held` spawn deny).
    - `roster.ts`: board, member, budget, attention, wake (`wakesCoordinator`, `contextStop`, `acceptPolicy`, `milestoneUsed`), and token-ledger state derivation.
    - `text.ts`: fencing/quoting, `@mentions`, post kinds, verdicts, and clipping.
    - `board-tool.ts`: the board tool's field tables (which action takes which field, including `grant` `paths`/`re`, `post` `needs`, `milestone` `name`/`options`, and `handover` `dead_ends`/`name`) and its argument builders.
    - `runs.ts`: board commands, git and run-folder reads through `$`; the event log writer.
    - `diet.ts`: what a command's output puts into a member's context (past a page the middle goes to a file in the run folder), and the Reads refused because a smaller file holds what is needed.
    - `handback.ts`: hand-back types, framing, and the closing-words file writer.
    - `view.tsx`: pane pieces drawn from props (including the `handover` record link, never reading `handovers/`, and `MilestoneLine`) and the band shortcut; holds no atom.
    - `models.ts`: agent types, `LATEST` model table, effort sizing, and advisor restrictions.
    - `advisor.ts`: outgoing Messages advisor filtering.
    - `lease.ts`: who coordinates a run with `coordinator=agent`, read off the roster's coordinator entry (`board/lease.py` writes it).
    - `status.ts`: where a run stands in the person's words, one source for the status line, the band's badge, the header and the notices.
    - `phases.ts`: the later phases of a run and the reference inlined into the wake that opens each.
    - `snapshot.ts`, `settle.ts`, `render-log.ts`: whether two pane snapshots draw the same thing, the live graph's settle, and the `render` lines of the event log.
    - `goals.tsx`, `header.tsx`, `lead.tsx`: the Goals tab, the top of the pane, and the leader's and coordinator's cards, all drawn from props.
    - `pace.ts`: how much slower than a quiet machine this one runs, for the tests that hold a reader to a time.
    - `turns.ts`: what a coordinator turn did (`decided`, `relayed`, `noop`) from the calls it ran, for the `coordinator-turn` event, and how many idle ones stand in a row.
    - `repeats.ts`: what one member repeats in a turn, the same result or the same refusal, by digest and count.
    - `touched.ts`: the `touched.jsonl` lines, which files a member read whole or edited.
    - `graph.ts`, `hive.ts`, `palette.ts`, `motion.ts`: `@mention` graph SVG, member bee sprites, theme palette, and animation timing.
  - `types/index.d.ts`: shared TypeScript domain types (`Post`, `Member`, `Swarm`, verdicts, findings, attention).
- **Agents & skills (`plugins/swarm/agents/`, `plugins/swarm/skills/`)**
  - `agents/*.md`: subagent profiles (`coordinator`, `worker`, `verifier`, `designer`, `explorer`, `investigator`, `architect`) and their `tools` / `disallowedTools` / `model`, with the member's whole method in the body. Hidden from the model until `/swarm:swarm` (`isInvoked` in `hooks/register.tsx`).
  - `skills/swarm/SKILL.md` + `skills/swarm/references/`: coordinator orchestration protocol.
  - `skills/plan/SKILL.md`: `/swarm:plan` preview command.
  - No other skills: one the model may invoke is listed in every session.
- **Tests, contracts & manifests**
  - `tests/check.py`: change-aware check selector and runner (`RULES` maps paths to checks).
  - `tests/parity.json`: cross-language contract vectors checked by both Python and TypeScript; both sides assert the exact key set and that no block is empty.
  - `tests/engine.py`: in-process `board.py` and `verify.py` harness for fast local tests (`SWARM_TEST_PROCESSES=1` runs real subprocesses like CI, save inside `engine.patched`), and `engine.patched`, which patches an engine name in every module that holds it. Importing `tests/engine.py` drops every inherited `GIT_*` but `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_NOSYSTEM`, so a test module run directly reaches no repository a hook or `rebase --exec` names. A new test module that runs Git imports it.
  - `tests/pyright-baseline.json`: the type errors the engine and its tests already had; `check.py` fails on any other.
  - `tests/test_board.py`, `tests/test_verify.py`: Python engine suites.
  - `tests/live_canary.py`: paid runs in real sessions, by hand before a release; `check` starts none. `tests/test_canary.py` tries its judges on the runs kept in `tests/fixtures/canary/`.
  - `hooks/units.test.ts`, `hooks/graph.test.tsx`, `hooks/advisor.test.ts`, `hooks/phases.test.ts`, `hooks/handback.test.ts`: pure TS/TSX tests run via Bun (`bunfig.toml` + `hooks/testing-shim.ts`); `UNITS` in `tests/check.py` is the list.
  - `hooks/register.*.test.tsx` (on `hooks/register.fixtures.tsx`), `hooks/lead.test.tsx`, `hooks/ledger.test.ts`: host integration and ledger tests run via `claude plugin test .`.
  - `plugins/swarm/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.github/workflows/swarm-checks.yml`.

## Checks & Iteration Workflow

Run from `plugins/swarm` (read the first failing check before retrying):

```sh
# Preview what your changes will run, then run it (required before every commit)
python3 -B tests/check.py --list
python3 -B tests/check.py

# Fast iteration on one side
python3 -B tests/check.py --only py
python3 -B tests/check.py --only ts

# Single Python test or pure TS tests directly
python3 -B -m unittest tests.test_board.<Class>.<test_name>
bunx -p typescript@7.1.2 tsc --noEmit
bun test hooks/units.test.ts hooks/graph.test.tsx hooks/advisor.test.ts hooks/phases.test.ts hooks/handback.test.ts

# Host integration & strict validation
claude plugin test .
claude plugin validate --strict .

# Branch-wide, strict (no flake retry), and pre-release full checks
python3 -B tests/check.py --base origin/main
python3 -B tests/check.py --strict
python3 -B tests/check.py --all
SWARM_TEST_PROCESSES=1 python3 -B tests/check.py --all --only py
```

- Editing inside a single Python test method makes `tests/check.py` run that test alone; editing helpers/imports or anything in `skills/swarm/scripts/` runs the full module(s).
- Tune parallelism with `CHECK_JOBS=<n>`; disable sequential retry of parallel failures with `--strict` or `CHECK_STRICT=1`.
- When adding a new path that requires verification, add a rule to `RULES` in `tests/check.py` (first match wins) and update `selector()`.
- If `.claude-plugin/marketplace.json` changes, also run `claude plugin validate --strict .` from the repo root.
- `tsc` checks against `.claude-plugin/types`, which may lag the installed Claude Code binary; `claude plugin validate --strict .` checks against the live host binary and must emit no `not type-checked` warning or `error TS`.

## Engineering Invariants

### Plugin surface
- **Nothing of Swarm is offered before the user types `/swarm:swarm`**: no agent, skill, tool, menu entry or shortcut. `invoke` and `dismiss` in `hooks/register.tsx` are the only switch, and it opens also for a conversation that drives a run. A skill the model may invoke is listed in every session, so a member's method goes in its file in `agents/`, never in a skill.

### Cross-Language & Policy Rules
- **Decide on structured fields, never prose**: Engine and hook logic must read roster fields, post numbers, IDs, digests, and exit codes — never infer state from freeform post wording. A post says whether it asks (`ask`), what it answers (`re`) and what it left out (`uncovered`) in fields; a post without the `ask` key asks nothing, and wakes the coordinator as `unread`.
- **Keep `tests/parity.json` in sync**: For any shared regex, parser rule, board action list, model default, effort mapping, or verdict/ruling/answer taxonomy, update both Python and TypeScript and append vectors to `tests/parity.json` as text (never rewrite with `json.dump`). Validate JSON before running checks.
- **Model updates touch multiple places**: When changing model versions or defaults, keep `hooks/models.ts` (`LATEST`), `skills/swarm/scripts/board/roster.py` (`LATEST`, `DEFAULTS`), `agents/*.md` and `skills/plan/SKILL.md` (`model:`), and `tests/parity.json` aligned.
- **Policy, wakes & `approve`/`grant`/`handover` invariants**: `policy_of(state)` fills every `POLICY` key with stored value first, else the default a new run gets (`handover=on`, `milestone_compact=off`; `context_cap` and `auto_handover` require `handover=on`); `handover_due` (`board/handover.py`, no mirror) alone decides an automatic handover, in `ready` and `claim`; `accept_policy(state)` (`board/roster.py`) and `acceptPolicy(state)` (`hooks/roster.ts`) return the stricter of `policy_of(state)["accept"]` and the active milestone's `accept` (the accepted milestone's at a boundary) and are mirrored via `tests/parity.json` (`accept_policy` block); `wakes_coordinator` (`board/wakes.py`) and `wakesCoordinator` (`hooks/roster.ts`) are mirrored via `tests/parity.json` (`policy` and `wakes` blocks), as is `context_stop`/`contextStop` (`context_stop` block); both take the resolved policy, since a writer's default stop holds only while `auto_handover` is on, and `context_cap=off` is stored as the word because unset means that default; a verifier stops only at its own `VERIFIER_STOP`; `<run>/handovers/<member>-<n>.json` is written by `write_handover` and read back only by `close_record`, which adds an outgoing coordinator's closing words (`member.handover` is the latest `n`), and `handovers/` (engine records) is not `handbacks/` (the hooks' closing words); `approve` is hooks-only (`/swarm-approve`); `close_by_policy` is called from `verify.py` `commit`; `kind: "grant"` is not a report kind (`KIND_WORDS`/parity `kinds`); `idle` replaced `stall`; and `attention --json` exposes `quiet`.
- **Milestone invariants**: `land_milestone` has three callers under `board_lock`: `verify.py`'s two landing points (shared `commit` and isolated `accept`) and the idempotent fallback after `load` in `board/commands.py` (for non-read commands); `milestone_held` is derived in `save()` (`hold_milestones`); `paused_by` gains `milestone-budget` and `milestone-boundary`; `bind` takeover is allowed only while `milestone_boundary` is set; and `plan` is excluded from `NO_RECOVERY` recovery.

### Python Engine (`board/`, `verify.py`)
- **Python 3.8–3.15 compatibility**: CI runs the engine tests on Linux, on Python 3.13 and 3.15, so nothing there catches a break on an older one; the Mac is covered by `tests/check.py` run there. Avoid 3.9+ stdlib methods (`str.removeprefix`/`removesuffix`) and 3.10+ syntax (`X | Y` unions, `match`).
- **Import direction**: `verify.py` imports the `board` package at top level; the modules of the package import `verify` only inside functions (`import verify  # late`) and each other only downwards, never through `board/__init__.py`, which re-exports what `verify.py` and the tests read. `common.py` imports neither. Every module binds what it imports in its own globals, so a test patches an engine name with `engine.patched("git", …)` and one of `verify.py`'s with `mock.patch.object(verify, "git", …)`. Keep `sys.dont_write_bytecode = True` in `board.py` and `verify.py`, and put no bytecode cache elsewhere: a member may write outside the repository, so it could replace the engine's code there.
- **The context ledger**: a member record keeps `last_step_at` (UTC epoch second of its last charged step, written by `account`) and `generation` (0 for a member started under its own name, +1 per `replace`); a roster from before 0.8.0 has neither and reads as 0/absent. A cold wake is `cold_wake(member, now)` — `now - last_step_at > CACHE_TTL_SECONDS` off the roster alone, never `events.jsonl` — decided in `account` and recorded as `cold` (1 or 0) on the step event; the parity block `cold_wakes` pins it. Only a member's own step on the address it runs under now moves that clock: an advisor's answer, an `end=1` residual report and a charge at an address it was restarted from all bill their tokens and leave the clock alone, and `member_steps` leaves the first two out of the ledger; `last_step_at` is `AGENT_STATE`, so a member put on a new agent starts without one. `stats` prices a step from that recorded flag and falls back to the report's own cache counts (then the gap) only for a step that carries none (a turn's `end` report, a charge at a former address).
- **Concurrency & persistence**: Trace every state write under its lock, what a concurrent second process sees, idempotency on retry, partial-failure paths, and backward compatibility with older persisted records missing newer fields.
- **Subprocess testing**: Use `tests/engine.py` for ordinary commands; use `subprocess` directly when testing concurrent commands, locks, or process lifecycle.

### TypeScript Hooks & Pane (`hooks/`)
- **Fail-closed guards**: A `tool.before` handler that throws lets the tool call through. Catch errors inside guards and deny (or return the denying value). Prefer over-refusing to misparsing shell syntax or letting disguised commands pass.
- **Host atom calls**: Pass `claude-code` atoms directly at `read`/`update` call sites (module-level `const`s); wrapping an atom in a helper parameter breaks hook loading across all host tests and live sessions.
- **Moving code out of `register.tsx`**: an atom is `read`/`update`d only in the file that declares it (an imported atom fails `validate`, even read-only); past an import, `$` is followed only into a `function` declaration, never an arrow `const`; a pane id or hook matcher is read only as a literal of the same file. So atoms and everything touching them stay in `register.tsx`.
- **Async pane state**: Guard any pane state that survives an `await` (diffs, pagination, exports, retries) with its request-generation counter (`diffAsked`, `boardNavigation`, `exportAsked`, `browseGen`) after every `await` and inside the `update` callback.
- **Host test patterns (`hooks/register.*.test.tsx`)**:
  - Always invoke tools via `toolCall`, never `$.tool.call(` directly (direct calls blow past the validator's 2 GB type-check limit).
  - Register each mock handler (e.g., `fs.exists`) only once per test by extending the `owning()` fixture.
  - Host tests have a 5 s limit and hide `console.log` from plugin code; log from the test file when debugging and keep dense graph fixtures in separate tests.
  - Pane snapshots populate only while mounted (`$.ui.mount`) after a poll (`clock.advance(2000)`).

### Code Quality
- Keep functions small with low cognitive complexity (avoid deep nesting and nested ternaries) and avoid catastrophic-backtracking regexes (SonarCloud runs on PRs).
- Split composite test assertions into individual assertions so failures pinpoint the exact condition that broke.

## Regression Verification & Live Testing

- **A passing host test does not prove what Claude Code does**: check a change to what the model is offered (agents, skills, tools) in a real session.
- **Prove every regression**: Verify a new regression test fails when its fix is reverted before calling it done. Test the revert in a scratch copy (`rsync` `plugins/swarm` and symlink `node_modules`) — never `git stash` in this checkout.
- **Reloading local plugin edits**: Claude Code loads the plugin directly from `plugins/swarm` (not the cache path), but changes take effect only on session restart or `/reload-plugins`. If Bash calls are unexpectedly refused right after reloading, inspect uncommitted edits in `hooks/guard/` and `hooks/command.ts` first.
- **Debugging runs**: Check `<run>/events.jsonl` (records board commands, posts, model steps/models, turn ends, advisor calls, compaction decisions, `verify.py` command events and the coordinator-turn event) and run `board.py <run> export` to inspect `summary.md`.
- **Never run a live Swarm session in this checkout**: `accept` commits uncommitted changes in the repo. Always run live Swarm sessions in a dedicated checkout.

## Parallel Work & Shipping

- **Git identity**: Never run `git config user.name` or `user.email` here, a throwaway `git worktree` included: worktrees share one config, so it renames the author of every session's commits. For a probe use `git -c user.name=Test -c user.email=test@example.com …`, or a clone.
- **Parallel plugin work**: The coordinator owns shared contracts (`types/index.d.ts`, `tests/parity.json`, cross-cutting rules). Workers edit in separate Git worktrees. Use one orchestrator per task.
- **Shipping a release**:
  1. Run `python3 -B tests/check.py --all` (and `SWARM_TEST_PROCESSES=1 python3 -B tests/check.py --all --only py` for engine/lock changes) and confirm CI parity.
  2. Use two commits on a branch: the fix commit(s), then a dedicated `Swarm plugin X.Y.Z` commit bumping `plugins/swarm/.claude-plugin/plugin.json`.
  3. Land the branch on `main` by pull request, then run `claude plugin update swarm@swarm-local`.
