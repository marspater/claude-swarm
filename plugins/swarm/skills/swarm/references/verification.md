# Verification and the candidate

## Prepare

`VERIFY prepare shared --check 'npm test'` (or `isolated`) with every build, test and warning check the run needs, each as a flag: a check left as prose to the verifier after `test` misses the recorded pass. Across components add one command that exercises the combined workflow. A designer-only run takes `--no-checks`.

- `--check=<class>:<command>`, class `compile`, `unit`, `integration` or `hygiene` (bare `--check` is `integration`). The class changes nothing about how it runs: it is the cause a failure is routed with. Every candidate runs each `--check`: give the narrow ones that cover this work, and leave out a check that only repeats another. Checks run in order, and a rerun of a failure no change explains runs only the ones that failed, and before them each that wrote in `$SWARM_VERIFY_OUTPUT_DIR`.
- `--final-check=<class>:<command>`: run once, on the candidate its verifier passed, before it can be accepted. The whole suite belongs here, and in no member's brief. The engine starts it with the `VERIFIED` post: no turn of yours, no new candidate, no second verdict. Green goes on as the `accept` policy says; red voids the pass and goes to its owner like any red check, unless it fails the same way on the commit the run began from (the engine runs it there once, when it first fails): the pass then stands, a `failing-before` post names it, and `accept` is yours to run, or the user's, whatever the policy. It needs `detached_checks=on` and a `--check` or `--quick-check` beside it, is not tried on the starting commit before the work, and its result is never reused.
- `--quick-check '<cmd>'`: a check that takes seconds (formatter, linter, type check), class `compile`. It runs first in every candidate, and `--when-ready` runs it once now, on the starting commit.
- `--when-ready`: nothing is prepared now, and no member that may write starts before a plan is recorded. The `READY` that completes the team prepares the candidate and posts its test command to the verifier in your name, again after each rework. Answer only what is yours when it cannot be prepared (an `--allow`, a changed plan); a refusal wakes the workers it names. An attention `dispatch` item means another action held the checkout: `BOARD dispatch`. To change the checks, run it again with the new ones: checks of the old plan still running end as `superseded`, with every process they started. A `prepare` by hand with other checks than the recorded plan's is refused.
- `--members <a,b>`: a partial candidate, tested and `VERIFIED` like any other, never the run's pass: `accept` refuses it, and it replaces a passed one.
- `--symlink <folder>`: links the project's Git-ignored `node_modules` into each checkout. `--baseline-diff` (isolated) waives a check failing the same way on the base, never one that could not run.
- `--allow rewrite:<path>` / `reformat:` / `newline:` / `deleted:` / `removed:<symbol>`: waives a refusal you checked yourself; the target is exact.

Prepare refuses a whole-file rewrite, a lost newline, mixed formatting, a removed symbol still in use, or a deleted or renamed test file: each line goes to its worker to fix or declare (`declares`: `rewrite:`, `reformat:`, `newline:`, `removed:`, `deleted:`) in a new `READY`. A test file is its owner's to declare: the line names the worker whose `paths=` hold it.

**Prepare once.** Wait until the verifier has answered every `READY` and no nit is open (no `NOT PASSED` for a `READY` it saw is an answer; a turn a pause, kill or error cut short is not: ask it), then let it finish. A hold mid-run costs the whole run. Isolated mode merges the exact commits on the checkout's `HEAD`: pass `--base <ref>` when they branched from another ref. On a conflict, have the worker coordinate the colliding commits and prepare again after the new `READY`s; an attention `conflict` item warns first.

## The checks

`detached_checks=on` (new runs) runs them outside any model turn as soon as the candidate is prepared; `after_checks=1` (or any verifier while it is on) waits for green, `0` opts out. Wakes to you: `check` and `route`. `gate=on` with `--when-ready` adds a `--gate=[compile:|hygiene:]CMD` per `READY` commit, posting `NOT PASSED` to that worker alone.

- Green: the board mentions the verifier in a CANDIDATE post. Start it if it is not running; post no command.
- To end the checks that run now: `BOARD checks --stop`. It ends every process they started, keeps the candidate and wakes nobody; `BOARD checks` runs them again. Never look for their process, wait on it or `kill` it: the board then records a crash.
- "Not run again" in a post: that check passed on the same files for an earlier candidate of this run, and its result stands. Only a check classed `unit:`, `hygiene:` or `compile:` is reused; a bare or `integration:` one always runs. The class is your claim, not proof that the check is hermetic: leave one that reads a service, the clock or ignored files bare.
- `route`: no single owner (`no-owner`, `many-owners`, `unchanged-file`, already failed on the base). Read the failing log and assign the fix yourself; `owner-stopped`: `replace` the owner that hit its cap and hand the fix over.
- Red is classified by exit code: 126, 127, a failed spawn are `infrastructure`; any other non-zero exit is a code failure routed by the files in its log.
- A check that fails or times out leaves the rest unrun (`skipped`), and the board's own rerun takes both; `stop_on_failure=off` runs all, in the plan's order. The quicker ones run first, but none passes a `compile:` check, one that fills `$SWARM_VERIFY_OUTPUT_DIR` or one with no pass on record: class a check `compile:` when a later one needs what it builds.
- A check's limit is `check_timeout`, else `SWARM_VERIFY_TIMEOUT`, else twice its slowest pass in the project's ledger (300 s at least), else 900 s. One that passes it is ended and never rerun unasked. The post gives the end of its log and your choices: raise the limit and `BOARD checks`, record the plan without it, or have the cause fixed.
- "Flaky" in a post is the ledger's word: that check failed and then passed on the same files before. It still decides; give its repair to somebody.
- `timeout` or `infrastructure` rejects nobody: fix the cause, then `BOARD checks` again. Where the board sent a worker back, `checks` is refused: tell it the cause. Never prepare one by hand.
- `START CHECK FAILS` is the repository's failure, not the run's: decide before a worker spends a cycle, give its files to a worker in the briefs, or plan without it. A candidate failing it is never waived.

## The verifier

Post the candidate, its path and the full test command, `VERIFY ... test <candidate> <verifier> [--timeout <seconds>]` (or `SWARM_VERIFY_TIMEOUT`; pass one for a suite that can hang: a check that outlives it is ended with everything it started), mentioning it. It reviews, runs it, and answers with the board's `verdict`: `outcome` `pass`, `fail` or `blocked`, numbered findings, rulings on the open ones, and two lists a pass owes when its candidate changes test files: `unread`, what it did not read, and `unguarded`, the fixes whose new test it did not confirm reaches the changed code. A pass that lists some has partial coverage: the answer to `accept`, the landing post and the closeout say so, and so does your report. It never passes skipped checks; a retired verifier's pass is stale, so its successor runs `test`.

Then `finishing.md`, judging from the `READY` posts and the report, not the repo.
