# Swarm

Agent playbook for developing the Swarm Claude Code plugin. The plugin lives in `plugins/swarm`; run checks and commands from there unless noted.

Read the relevant file in `.claude/skills/swarm-internals/references/` before editing (`testing.md`, `guards.md`, `pane.md`, `engine.md`, `verify.md`) — they own the detailed host/engine edge-case gotchas (verification lock, `owed_dispatch`, `holds_commits`, `mode_drift`, `start-checks.json`). `CLAUDE.md` holds the short rules and the release steps.

Use `/swarm-python` for the board, verifier, locks, persisted state, and engine tests, and `/swarm-typescript` for hooks, guards, panes, and Claude Code host integration.

## Repository Map

- **Python engine (`plugins/swarm/skills/swarm/scripts/`)**
  - `board.py`: CLI and state machine for `.swarm/<run>/` (`board.jsonl`, `members.json`, `events.jsonl`) — posts, `@mentions`, unread cursors, budgets, wakes (`wakes_coordinator`), policy (`POLICY`, `policy_of`, `accept_policy`), `milestone` / `land_milestone` / `hold_milestones` (`milestone_held` derived in `save()`, `paused_by` `"milestone-budget"` and `"milestone-boundary"`, `bind` takeover while `milestone_boundary` is set, `milestone_compact` defaulting `off`, `plan` excluded from `NO_RECOVERY` recovery), `grant`, hooks-only `approve`, `close_by_policy`, `handover` / `write_handover` (writes `<run>/handovers/<member>-<n>.json`, never read back; `member.handover` is the latest `n`; `handovers/` is distinct from `<run>/handbacks/` closing-words files), `context_stop` (`ceiling` can be set on any member by `context_cap`; a verifier stops at the same CONTEXT_STOP of 200,000 and exits blocked, never ready), the verifier lifecycle (`retire_member`, `successor_name`, `capped_successions`, `waits_for_next_candidate`, `retire_pass_verifier`), verdicts, attention (`attention --json` with `quiet`, `ready_to_accept`, `coordinator_wake`, `policy`, `closed_by`), export, pruning, and `stats` (`board.py <project>/.swarm stats [--runs=N] [--json]`: tokens by role and wake cause per run, archived runs included; also causes, coordinator turns (decided/relayed/noop), candidates, verifier starts, READY-to-verdict seconds, replaced members, widened claims, `grants`, `transitions`, `idle_wakes`, `policy`, `handovers`, `workers`, `milestones`, the context ledger (`context_ledger`: per member `wakes`, `cold_wakes`, `peak_held`, `avg_held`, `charged` and a derived `reread_tax`; `cold_steps` by the context they re-read; `warm_over_ttl`; `verifier_rework`; the `peak_held` percentiles; `tokens_per_accepted_milestone` and `rework_rate`), and `reconstruction` — per `replaced_by`, summing `charged` over the successor's `step` events in `events.jsonl` in file order before the first `command` event in `{post, ready, revise, verdict}` whose first non-`--` arg is the successor without `--handback`, beside `shed` from the predecessor's last `step` `held`).
  - `common.py`: what both engine modules use and neither owns (`git`, `clean_env`, `atomic_write`); it imports neither.
  - `verify.py`: integrated candidate preparation (`inputs` skipping `milestone_held`), detached checks (`verify.py … checks`, run by the `board.py checks --owed` waiter holding `<run>/.checks-waiter`; the `check` record in `verification.json`, `.checks-running.json`, restart recovery after `load`, `stop_checks` from `kill`/`close`/supersede; no `policy` in `members.json` reads as `detached_checks=off`), start checks (`start-checks.json`), per-checkout verification lock (`<git dir>/.verification.lock`), tests, acceptance (`accept=user` gate on `approved.accept`; isolated `accept` and shared `commit` calling `board.land_milestone`), `commit` calling `board.close_by_policy`, and integration checkout cleanup.
- **TypeScript hooks & live pane (`plugins/swarm/hooks/`, `plugins/swarm/types/`)**
  - `hooks/hooks.json` → `hooks/register.tsx`: Claude Code hooks, `mcp__swarm__board` tool, Swarm Board pane, `/swarm-board`, `/swarm-approve`, `/swarm-kill`, and `idle` wake (replacing `stall`).
  - Pure helpers (keep policy, parsing, and derivation here so `bun test` covers them directly):
    - `command.ts`: shell parsing, board/verify command detection, wake messages.
    - `guard.ts`: fail-closed tool guards (shared-checkout commit guard, member identity, hidden `limit` checks, hooks-only `approve` refusal, `capAllows` for capped writers, `milestone --next` compaction guard, `--raise` budget figure check, `milestone_held` spawn deny).
    - `roster.ts`: board, member, budget, attention, wake (`wakesCoordinator`, `contextStop`, `acceptPolicy`, `milestoneUsed`, `LEGACY_POLICY`), and token-ledger state derivation.
    - `text.ts`: fencing/quoting, `@mentions`, post kinds, verdicts, and clipping.
    - `board-tool.ts`: the board tool's field tables (which action takes which field, including `grant` `paths`/`re`, `post` `needs`, `milestone` `name`/`options`, and `handover` `dead_ends`/`name`) and its argument builders.
    - `runs.ts`: board commands, git and run-folder reads through `$`; the event log writer.
    - `handback.ts`: hand-back types, framing, and the closing-words file writer.
    - `view.tsx`: pane pieces drawn from props (including the `handover` record link, never reading `handovers/`, and `MilestoneLine`) and the band shortcut; holds no atom.
    - `models.ts`: agent types, `LATEST` model table, effort sizing, and advisor restrictions.
    - `advisor.ts`: outgoing Messages advisor filtering.
    - `turns.ts`: what a coordinator turn did (`decided`, `relayed`, `noop`) from the calls it ran, for the `coordinator-turn` event.
    - `graph.ts`, `hive.ts`, `palette.ts`, `motion.ts`: `@mention` graph SVG, member bee sprites, theme palette, and animation timing.
  - `types/index.d.ts`: shared TypeScript domain types (`Post`, `Member`, `Swarm`, verdicts, findings, attention).
- **Agents & skills (`plugins/swarm/agents/`, `plugins/swarm/skills/`)**
  - `agents/*.md`: subagent profiles (`worker`, `verifier`, `designer`, `explorer`, `investigator`, `architect`) and their `tools` / `disallowedTools` / `model`, with the member's whole method in the body. Hidden from the model until `/swarm:swarm` (`isInvoked` in `hooks/register.tsx`).
  - `skills/swarm/SKILL.md` + `skills/swarm/references/`: coordinator orchestration protocol.
  - `skills/plan/SKILL.md`: `/swarm:plan` preview command.
  - No other skills: one the model may invoke is listed in every session.
- **Tests, contracts & manifests**
  - `tests/check.py`: change-aware check selector and runner (`RULES` maps paths to checks).
  - `tests/parity.json`: cross-language contract vectors checked by both Python and TypeScript (`targets`, `quoted`, `question`, `kind`, `actions`, `effort`, `defaults`, `edges`, `outcomes`, `rulings`, `answers`, `covers`, `context`, `latest`, `kinds`, `report`, `causes`, `decided_actions`, `relayed_actions`, `brief`, `policy`, `accept_policy`, `wakes`, `context_stop`); both sides assert the exact key set and that no block is empty.
  - `tests/engine.py`: in-process `board.py` harness for fast local tests (`SWARM_TEST_PROCESSES=1` runs real subprocesses like CI).
  - `tests/test_board.py`, `tests/test_verify.py`: Python engine suites.
  - `hooks/units.test.ts`, `hooks/graph.test.tsx`: pure TS/TSX tests run via Bun (`bunfig.toml` + `hooks/testing-shim.ts`).
  - `hooks/register.test.tsx`, `hooks/ledger.test.ts`: host integration and ledger tests run via `claude plugin test .`.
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
bunx tsc --noEmit
bun test hooks/units.test.ts hooks/graph.test.tsx

# Host integration & strict validation
claude plugin test .
claude plugin validate --strict .

# Branch-wide, strict (no flake retry), and pre-release full checks
python3 -B tests/check.py --base origin/main
python3 -B tests/check.py --strict
python3 -B tests/check.py --all
SWARM_TEST_PROCESSES=1 python3 -B tests/check.py --all --only py
```

- Editing inside a single Python test method makes `tests/check.py` run that test alone; editing helpers/imports or `board.py`/`verify.py` runs the full module(s).
- Tune parallelism with `CHECK_JOBS=<n>`; disable sequential retry of parallel failures with `--strict` or `CHECK_STRICT=1`.
- When adding a new path that requires verification, add a rule to `RULES` in `tests/check.py` (first match wins) and update `selector()`.
- If `.claude-plugin/marketplace.json` changes, also run `claude plugin validate --strict .` from the repo root.
- `tsc` checks against `.claude-plugin/types`, which may lag the installed Claude Code binary; `claude plugin validate --strict .` checks against the live host binary and must emit no `not type-checked` warning or `error TS`.

## Engineering Invariants

### Cross-Language & Policy Rules
- **Decide on structured fields, never prose**: Engine and hook logic must read roster fields, post numbers, IDs, digests, and exit codes — never infer state from freeform post wording. A post says whether it asks (`ask`), what it answers (`re`) and what it left out (`uncovered`) in fields; a post without the `ask` key is a pre-0.4.12 post and the only thing still read by wording.
- **Keep `tests/parity.json` in sync**: For any shared regex, parser rule, board action list, model default, effort mapping, or verdict/ruling/answer taxonomy, update both Python and TypeScript and append vectors to `tests/parity.json` as text (never rewrite with `json.dump`). Validate JSON before running checks.
- **Model updates touch multiple places**: When changing model versions or defaults, keep `hooks/models.ts` (`LATEST`), `skills/swarm/scripts/board.py`, `agents/*.md` (`model:`), and `tests/parity.json` aligned.
- **Policy, wakes & `approve`/`grant`/`handover` invariants**: `policy_of(state)` fills every `POLICY` key with stored value first, else legacy defaults (an absent key reads as legacy, so an absent `handover` key reads as `off`; `milestone_compact` defaults to `off` in both new `init` and legacy `policy_of`; new `init` sets `handover=on`, and `context_cap` and `auto_handover` require `handover=on`); `handover_due` (`board.py`, no mirror) alone decides an automatic handover, in `ready` and `claim`; `accept_policy(state)` (`board.py`) and `acceptPolicy(state)` (`hooks/roster.ts`) return the stricter of `policy_of(state)["accept"]` and the active milestone's `accept` (the accepted milestone's at a boundary) and are mirrored via `tests/parity.json` (`accept_policy` block); `wakes_coordinator` (`board.py`) and `wakesCoordinator` (`hooks/roster.ts`) are mirrored via `tests/parity.json` (`policy` and `wakes` blocks), as is `context_stop`/`contextStop` (`context_stop` block); `ceiling` can be set on any member by `context_cap`, and a verifier's default stop equals CONTEXT_STOP; `<run>/handovers/<member>-<n>.json` is written only by `write_handover` and never read by code (`member.handover` is the latest `n`), and `handovers/` (engine records) is not `handbacks/` (the hooks' closing words); `approve` is hooks-only (`/swarm-approve`); `close_by_policy` is called from `verify.py` `commit`; `kind: "grant"` is not a report kind (`KIND_WORDS`/parity `kinds`); `idle` replaced `stall`; and `attention --json` exposes `quiet`.
- **Milestone invariants**: `land_milestone` has three callers under `board_lock`: `verify.py`'s two landing points (shared `commit` and isolated `accept`) and `board.py`'s idempotent fallback after `load` (for non-read commands); `milestone_held` is derived in `save()` (`hold_milestones`); `paused_by` gains `milestone-budget` and `milestone-boundary`; `bind` takeover is allowed only while `milestone_boundary` is set; and `plan` is excluded from `NO_RECOVERY` recovery.

### The verifier lifecycle (0.8.0 Phase 1B)

- A verifier is fresh for one candidate. A `NOT PASSED` or `NOT VERIFIED` verdict retires its verifier and registers a
  successor slot (`successor_slot`, `INHERITED` fields, `generation` + 1, `checks_held`), posted as a BRIEF that names the
  open finding ids. It is never spawned by the engine: the spawn stays the coordinator's, so the slot waits `checks_held`
  until its candidate is `actionable_candidate` and then appears as one `unstarted` item (Mode B). A fail's successor holds
  `after_candidate` until a candidate other than the one the verdict rejected is on the table; a coordinator post after
  that brief releases it on the candidate that stands (`start_now`); a blocked verdict's successor takes the candidate
  already on the table.
- A verifier that stopped at its ceiling (`reason: "ceiling"` on its blocked post) spends one succession per candidate:
  the first cap registers the successor (`succession: true`, and `outcome_wake` wakes nobody), a second cap on the same
  candidate records `succession: false`, registers none and wakes the coordinator. `state["capped_successions"]` holds the
  candidate ids, and both fields are engine-written, never read from a note.
- A passing verifier stays alive until its candidate lands. `retire_pass_verifier` kills it with no `replaced_by` (a
  `replace` would inherit the accepted milestone and never start) from `land_milestone` and from `verify.py`'s landings; a
  candidate that merely supersedes a passed one leaves it alive, because #47's late-verdict path needs it. #47's pass
  validity is untouched: a pass is valid when the verifier was active at its verdict, so retiring it afterwards voids
  nothing.
- `retired_by` (`verdict`, `landed`) says the engine ended the member; the hooks' poll stops a retired agent it finds at
  rest (`stopRetired`), and the guard refuses a retired member's tools as before.

### Python Engine (`board.py`, `verify.py`)
- **Python 3.8–3.15 compatibility**: CI runs Linux tests on Python 3.8 and 3.15 and macOS on 3.13. Avoid 3.9+ stdlib methods (`str.removeprefix`/`removesuffix`) and 3.10+ syntax (`X | Y` unions, `match`).
- **Import direction**: `verify.py` imports `board.py` at top level; `board.py` imports `verify` only inside functions (`import verify  # late`); `common.py` imports neither. `git` is bound in each module's own globals, so a test patches `board.git` or `verify.git` for the module whose call it intercepts. Keep `sys.dont_write_bytecode = True`.
- **The context ledger**: a member record keeps `last_step_at` (UTC epoch second of its last charged step, written by `account`) and `generation` (0 for a member started under its own name, +1 per `replace`); a roster from before 0.8.0 has neither and reads as 0/absent. A cold wake is `cold_wake(member, now)` — `now - last_step_at > CACHE_TTL_SECONDS` off the roster alone, never `events.jsonl` — decided in `account`, recorded as `cold` (1 or 0) on the step event, and mirrored as `coldWake` in `hooks/roster.ts` via the parity block `cold_wakes`. Only a member's own step on the address it runs under now moves that clock: an advisor's answer, an `end=1` residual report and a charge at an address it was restarted from all bill their tokens and leave the clock alone, and `member_steps` leaves the first two out of the ledger; `last_step_at` is `AGENT_STATE`, so a member put on a new agent starts without one. `stats` prices a step from that recorded flag and falls back to the report's own cache counts (then the gap) only for steps written before it.
- **Concurrency & persistence**: Trace every state write under its lock, what a concurrent second process sees, idempotency on retry, partial-failure paths, and backward compatibility with older persisted records missing newer fields.
- **Subprocess testing**: Use `tests/engine.py` for ordinary commands; use `subprocess` directly when testing concurrent commands, locks, or process lifecycle.

### TypeScript Hooks & Pane (`hooks/`)
- **Fail-closed guards**: A `tool.before` handler that throws lets the tool call through. Catch errors inside guards and deny (or return the denying value). Prefer over-refusing to misparsing shell syntax or letting disguised commands pass.
- **Host atom calls**: Pass `claude-code` atoms directly at `read`/`update` call sites (module-level `const`s); wrapping an atom in a helper parameter breaks hook loading across all host tests and live sessions.
- **Moving code out of `register.tsx`**: an atom is `read`/`update`d only in the file that declares it (an imported atom fails `validate`, even read-only); past an import, `$` is followed only into a `function` declaration, never an arrow `const`; a pane id or hook matcher is read only as a literal of the same file. So atoms and everything touching them stay in `register.tsx`.
- **Async pane state**: Guard any pane state that survives an `await` (diffs, pagination, exports, retries) with its request-generation counter (`diffAsked`, `boardNavigation`, `exportAsked`, `browseGen`) after every `await` and inside the `update` callback.
- **Host test patterns (`hooks/register.test.tsx`)**:
  - Always invoke tools via `toolCall`, never `$.tool.call(` directly (direct calls blow past the validator's 2 GB type-check limit).
  - Register each mock handler (e.g., `fs.exists`) only once per test by extending the `owning()` fixture.
  - Host tests have a 5 s limit and hide `console.log` from plugin code; log from the test file when debugging and keep dense graph fixtures in separate tests.
  - Pane snapshots populate only while mounted (`$.ui.mount`) after a poll (`clock.advance(2000)`).

### Code Quality
- Keep functions small with low cognitive complexity (avoid deep nesting and nested ternaries) and avoid catastrophic-backtracking regexes (SonarCloud runs on PRs).
- Split composite test assertions into individual assertions so failures pinpoint the exact condition that broke.

## Regression Verification & Live Testing

- **Prove every regression**: Verify a new regression test fails when its fix is reverted before calling it done. Test the revert in a scratch copy (`rsync` `plugins/swarm` and symlink `node_modules`) — never `git stash` in this checkout.
- **Reloading local plugin edits**: Claude Code loads the plugin directly from `plugins/swarm` (not the cache path), but changes take effect only on session restart or `/reload-plugins`. If Bash calls are unexpectedly refused right after reloading, inspect uncommitted edits in `hooks/guard.ts` and `hooks/command.ts` first.
- **Debugging runs**: Check `<run>/events.jsonl` (records board commands, posts, model steps/models, turn ends, advisor calls, compaction decisions, `verify.py` command events and the coordinator-turn event) and run `board.py <run> export` to inspect `summary.md`.
- **Never run a live Swarm session in this checkout**: `accept` commits uncommitted changes in the repo. Always run live Swarm sessions in a dedicated checkout.

## Parallel Work & Shipping

- **Parallel plugin work**: The coordinator owns shared contracts (`types/index.d.ts`, `tests/parity.json`, cross-cutting rules). Workers edit in separate Git worktrees. Use one orchestrator per task.
- **Shipping a release**:
  1. Run `python3 -B tests/check.py --all` (and `SWARM_TEST_PROCESSES=1 python3 -B tests/check.py --all --only py` for engine/lock changes) and confirm CI parity.
  2. Use two commits on `main`: the fix commit(s), then a dedicated `Swarm plugin X.Y.Z` commit bumping `plugins/swarm/.claude-plugin/plugin.json`.
  3. Push to `origin/main`, then run `claude plugin update swarm@swarm-local`.
