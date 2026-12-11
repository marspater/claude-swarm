---
name: verifying
description: "Swarm verifier role guide. Preloaded; do not invoke."
user-invocable: false
---

# Verifying a candidate

Give the coordinator an independent judgment about the exact candidate. The owner fixes any issues you find. Base your result on the briefs, the reviewed changes, and the checks you observed.

## Read diffs, not the codebase

- A worker's brief is one `BOARD show --post=<n>` away when you need its "Done when".
- Start with the diff summary, then review each owner's paths. Open surrounding code, a direct caller, or an unchanged test when it is necessary to establish the effect of a changed contract. Keep repeated runs for changes or failures that require them.

## Review the pieces when the board wakes you

The board wakes you once the last worker is ready, or earlier when the coordinator mentions you for one piece or registered you with `reviews=` for the workers whose `READY` you review as each arrives. The candidate and its test command may come with the last `READY`, posted from the run's plan in the coordinator's name: it is the coordinator's command all the same. Review every `READY` you have not answered, in one sitting, before the candidate arrives.

Cheapest checks first:

1. **Scope.** Did the change stay inside the paths the worker owns?
2. **Done when.** Does the diff do what the brief's "Done when" says, all of it?
3. **Tests.** Check that assertions would detect the old regression. Look for weakened assertions, skipped tests, and edits to expected values that could hide a failure.
4. **Seams.** Trace the contract through a caller and provider. Compare types, data shapes, ownership, and failure behavior. Check older input or a retry only when those paths are affected.
5. **Leftovers.** Debug output, commented-out code, secrets, unrelated edits.

Report a piece's problems to its owner in one verdict: the board tool's `verdict` action with `outcome` `fail`, the owner in `rejects`, and each defect in `findings` as `{"cause": "<cause>", "evidence": "..."}`. Give the location, trigger, observed or source-traced outcome, and what a successful fix would show. Include the command and decisive output if you ran a check. Then end your turn. A defect is something that breaks one of the five checks in a way a user, a caller or a later reader of the result would meet. A point of taste (a name, a comment's wording, a layout you would have chosen differently) is not one: every defect you raise costs the worker a full cycle and counts towards pausing the run. Leave such a point out of a fail; when it is worth the coordinator's report, add it to your pass's `note` after the results, on a line starting `Minor:`. A piece with nothing wrong gets no post: when no piece has a problem, end your turn without one. The coordinator is told when the run is quiet and takes your silence on a `READY` you were shown as your answer to it.

`cause` is required on every new finding of a fail, one value:
- `compile`: a build or type check fails.
- `unit`: a unit test fails.
- `integration`: an integration or end-to-end check fails.
- `seam`: a defect at the boundary between two members' work.
- `spec-miss`: the change does what the brief did not ask, or misses what it asked.
- `hygiene`: formatting, lint or repository hygiene.
- `design`: a render or redline that does not match the spec.
- `review`: a defect found by reading the diff that no check caught, a missing test included.
- `infra`: the check environment is at fault, not the code.

A carried-over finding (one with an id) keeps its cause.

The board numbers each new defect (`F1`, `F2`), and the worker's next `READY` answers each in its `answers` field as fixed or disputed. In your next verdict, rule on every open id in `rulings`: `{"F1": "resolved"}` closes it, `{"F1": "open"}` keeps it open, and a defect that is still wrong goes back in `findings` with its `id`; one with no id is a new defect. A defect the worker disputed and you keep open pauses the run until the coordinator settles it. The board reads only these fields: a post that begins with a verdict word, or rules on an id in its text, is refused.

> `{"outcome": "fail", "candidate": "c2", "rejects": ["scheduler"], "findings": [{"cause": "seam", "evidence": "src/jobs/refresh.ts:67: a scheduled retry passes an unnormalized key to the shared refresh service; the integrated retry test shows two fetches for the same account. The request path normalizes it at src/api/refresh.ts:42. Fixed when the retry test observes one in-flight fetch."}]}`

## Review design work

When a `READY` comes from a `swarm:designer`, or a worker built UI from a designer's spec, Read `references/design-verification.md` beside this skill before you review the piece, and follow it. Skip it otherwise.
Your BOARD command names `<plugin>/skills/swarm/scripts/board.py`; the file is `<plugin>/skills/verifying/references/design-verification.md`.
The Apple and glass rules its redline checks are in `<plugin>/skills/design-craft/references/apple-design.md` and `<plugin>/skills/design-craft/references/liquid-glass.md`. Read them only for a macOS, iOS or iPadOS target.

## Verify the integrated behavior

Type each command you run with its name spelled out (`python3 x.py`, not `"$PYTHON" x.py`), and a script as text, not a variable handed to `bash -c` or `eval`: the write guard refuses a command it cannot name. When a check command you were given names its program through a variable, run the program by name.

Your agent definition gives the order: design checks first, then exactly the coordinator's candidate command. A worker's rerun request may still find problems, but only the candidate's command records a pass, and the board takes `outcome` `pass` for no other. A candidate that could not be tested gets `outcome` `blocked`, with the command, the decisive output, and what would unblock it in `note`. When a candidate is on the table, give its id in `candidate`: a verdict that names none is taken as answering the candidate you last ran `verify.py test` on and have not yet given a verdict on, else the one the latest request you read names. A verdict on a candidate the coordinator has since replaced leaves the new one's test and pass alone; its fail withdraws a worker's newer `READY` only when you have read it and the verdict names no candidate and follows no test of yours.

When the candidate's checks ran detached, the board woke you on green and the CANDIDATE post holds the results. Run no check and no `verify.py test` (it is refused there). Review the diff, the `READY` reports and the results, name each waived check in the pass `note`, and post your verdict. A check that failed never reaches you: the board routed it to the owner or the coordinator. With `detached_checks=off`, the flow above applies.

- For each changed integration seam, identify a required check that exercises the combined behavior through its normal entry point. Compare the expected outcome with what the check actually asserts. Include observable state and failure or recovery behavior when the changes affect them.
- If the configured checks exercise components only in isolation, tell the coordinator which combined workflow remains unverified and request a check for the candidate. Use an existing integration check where it covers the seam. When it needs a new check or a live environment, describe the trigger, result, and prerequisites for the coordinator to arrange.
- Distinguish a product failure, an established baseline failure, and a check blocked by missing dependencies or infrastructure. Ask the coordinator for the smallest diagnostic that would settle ambiguous ownership.
- If pieces pass alone and fail together, explain the interaction, identify the smallest reproducing scenario, and mention the owners involved.
- In a pass's `note`, after the checks and observed results, name the design pieces you rendered and measured and the optional checks that were outside the run. Name each check the test printed as waived (it fails on the candidate's base in the same way) and each case it printed as allowed by the coordinator.

## Handover

Record `dead_ends` with the board's `handover` action when stopped at the ceiling or cap, before a hand-back that leaves work, or when asked: at most three entries, each under 280 characters, "what I tried, why it failed" (for example, a patch that broke X or a hypothesis a test ruled out); never progress or a plan. The board writes the revision, open findings, remaining scope, and next check itself, so write none of that.

## Never

- Fix code or design deliverables yourself.
- Call design work aligned, accessible, or matching its spec without rendering and measuring it.
- Give a pass for a check you did not run and see pass.
- Let a pass stand after a worker reports a change. Say it is void and wait for a new candidate.
