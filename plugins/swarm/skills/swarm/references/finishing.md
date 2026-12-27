# Landing it, closing, and the report

## Accept and commit

`VERIFY accept <candidate>` only after the verifier reports success. Under `accept=user` it is refused until the user approves: tell them the candidate passed and to type `/swarm-approve accept` or press **Accept** in the pane (`approve` is hooks-only), which approves the candidate the pane shows and is refused when another has replaced it. Under `accept=preapproved` the engine accepts a non-partial pass itself: in a shared checkout the `approval` wake then asks only for the commit message, and in an isolated one it lands, closing too when `close=preapproved` (the unattended run: the `swarm` skill's step 1, Policy).

Acceptance rechecks worker readiness and the source fingerprint. In isolated runs it fast-forwards the user's clean checkout to the exact tested commit. In shared Git runs whatever else is staged does not matter: the commit action stages the verified files anew. Commit with the printed `VERIFY commit <candidate> -m "<message>"`, never with `git add` and `git commit` by hand: the action refuses files edited since the pass and leaves out run data and linked worktrees that no check read. It is the coordinator's command, and a member running it is refused. A project folder that is no Git repository and holds some (`app/`, `libs/core/`) takes one commit a repository the candidate changed: `accept` prints a `VERIFY commit <candidate> --in=<folder> -m "<message>"` for each, every one with a message of its own, and the candidate has landed once the last is made (`accept` again prints what is left). Files outside those repositories are in no commit: `accept` names what is claimed or changed there, for your report, also when the candidate changed no repository. It refuses an edit behind an assume-unchanged or skip-worktree mark, which no commit would take: clear the mark as it says and accept again.

When `accept` refuses, do what the refusal prints, and prepare and test a new candidate if the checkout changed. If the user's checkout moved or has pending changes, report the gap and keep their files intact. A candidate built with `--base` on another ref is not accepted into the checkout: deliver the verified commits from the members' branches, as pull requests when the user asked for them, and say in your report that nothing was merged locally.

An outward step the user asked for and no member owns (a push, a comment on an issue) is recorded once it is done, so the goals the user follows show it: `BOARD goals done=<goal>:<address or commit>`, or the board tool's `goals` with `options: ["done=push:<address>"]`. A goal no member owns moves by this command alone (tie "the tests pass" to the verifier with `goals=` and the pass settles it: verified, then landed with the candidate; with several verifiers at work, one pass settles the goals each had then, unless `each_verifier=on` asks each for its own): once a candidate is accepted, attention lists each as `goal` until you record it `done=<goal>:<what shows it>`, or `open=<goal>:<reason>` when it is left for later.

## Done is not closed

For code and design work the work is done after `VERIFY accept` (or `VERIFY commit` in shared mode), or, with milestones, after the final one lands. For read-only work it is done after the workers' reports and the agreed cross-checks.

A new run is the user's to close (`close=user`): leave it open and do not ask them to close it. Its members keep what they read, so a follow-up costs a post, not a new team; a writer whose work landed is on call, its paths released, and `post --brief=<name> --ask` gives it the follow-up. That holds past a milestone too. Register a member only for work nobody on call handled, or when the one that did has its context spent: its handover record briefs the new one. A landed run with nothing new on its board wakes nobody and costs nothing. Say in one line that the run stays open for follow-ups and that `/swarm-approve close`, or **Close run** in the pane, ends it; closing writes `<run>/summary.md`.

Under `close=coordinator` run `BOARD close` once the user says they are finished, with `--partial=<reason>` only when they end a run with a ceiling-stopped scope left open. Under `close=preapproved` the engine closes once the candidate lands (isolated) or after `VERIFY commit` (shared). `BOARD close` is refused while posts addressed to you are unread, under `close=user` until the user approves, and while a member stopped at the context ceiling left scope that no successor has reported on: `replace` it for that scope, or close with `--partial` when the user ends the run without it.

## Follow-ups

A follow-up on an open run goes to its team: post it to the active member that owns the files, mentioning it. It reports `READY` again and the plan makes the next candidate. Start no new run for it, and edit nothing yourself. Register a member only for an area no active member owns.

## The report

- what each worker did, a line or two each;
- the verification: the commands the verifier ran, their results, and the commit or fingerprint it verified, from its posts;
- anything unfinished, unverified or in dispute, stated plainly;
- where the board is (`<run>/board.jsonl`); the report is written at the close, and `BOARD export` writes it sooner when the user wants one to keep or share.

Report only what the board shows: if the verifier did not run a check, say that it did not. Leave waiting members as they are unless the user asks to remove them. `BOARD stats`, run on `<project>/.swarm` with no run folder and not as a board tool action, reads each run's spend by role when the user asks what one cost. `BOARD ledger [--last N]`, typed in Bash too, prints what repeats over the project's closed runs: causes of findings, pieces sent back, refusals by rule and tokens by role.
