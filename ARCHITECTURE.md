# Swarm architecture

How the plugin works. Written to be assessed: each claim names the symbol that proves it, and the last sections list the rules that must hold and the known weak spots.

Paths are relative to `plugins/swarm/`. `board.py`, the `board/` package it starts, `verify.py` and `common.py` are in `skills/swarm/scripts/`.

## In one paragraph

A coordinator runs a team of named agents through one shared message board. In a new run it is an agent the user's conversation starts and leads (`coordinator=agent`); with `coordinator=session` it is that conversation itself. Models do the work and make the judgements. A Python engine owns all state and decides everything that can be decided from recorded fields. TypeScript hooks sit between Claude Code and the models: they refuse unsafe tool calls, wake whoever has something to act on, and draw the pane. Nothing lands until an independent verifier has passed the exact candidate.

## Layers

```mermaid
flowchart TB
  user([User])
  subgraph models["Models"]
    coord["Coordinator<br/>an agent the conversation leads,<br/>or the conversation itself"]
    writers["worker, designer<br/>write files"]
    readers["explorer, investigator, architect<br/>read only"]
    ver["verifier<br/>judges a candidate"]
  end
  subgraph hooks["Hooks"]
    guard["Guards<br/>refuse unsafe calls"]
    wake["Poll every 2 s<br/>wake who has work"]
    pane["Swarm pane"]
  end
  subgraph engine["Engine"]
    board["board.py<br/>roster, posts, policy, handover"]
    verify["verify.py<br/>candidates, checks, landing"]
  end
  disk[(".swarm/RUN/")]
  git[("Git checkout")]

  user -->|"/swarm:swarm, answers, approvals"| coord
  coord -->|"starts agents"| writers & readers & ver
  models -->|"every tool call"| guard
  guard -->|"board commands"| board
  wake -->|"claim, then send"| board
  wake -->|"wakes"| models
  board <-->|"late import"| verify
  board --> disk
  verify --> disk
  verify --> git
  pane -->|"reads"| disk
```

| Layer | Owns | Does not |
|---|---|---|
| Coordinator | scope, briefs, starting agents, disputes, budget questions | edit project files while its run is open (`coordinatorEdit`, `coordinatorBashWrite` in `hooks/guard/writes.ts`) |
| Members | the work in their `paths=`, their reports | run in the background unseen: every report is a post |
| Hooks | tool guards, wake delivery, pane, token accounting calls, the coordinator agent's own replacement (`askRecord`, `succeed`) | decide a member's handover |
| Engine | all persisted state and every rule on it | start agents |

Agent profiles are `agents/*.md`. Nothing of the plugin is offered to a model before the user types `/swarm:swarm`; `isInvoked` in `hooks/register.tsx` is the switch.

## A piece of work, start to landing

```mermaid
stateDiagram-v2
  [*] --> Briefed: member registered, BRIEF posted
  Briefed --> Working: coordinator starts the agent
  Working --> Ready: ready, with uncovered=[]
  Working --> HandedOver: ready leaves work over
  Ready --> Candidate: last READY completes the team
  Candidate --> Checked: checks green
  Candidate --> Working: a check fails on its owner's files
  Checked --> Passed: verdict pass
  Checked --> Working: verdict fail, finding goes to its owner
  Passed --> Landed: accept, then commit when shared
  HandedOver --> Briefed: replace registers a successor
  Landed --> [*]
```

1. **Set up.** `init` creates the run and records its policy. The coordinator registers members, posts briefs, records a verification plan (`verify.py prepare … --when-ready`) and starts the agents. The plan comes first: the hooks refuse to start the first writer while `verification-plan.json` is not recorded (the `agent.spawn` handler in `hooks/register.tsx`), because the start checks need the folder as nobody has changed it.
2. **Work.** A member reads the board, works inside its claimed paths and reports with `ready`. The report's `uncovered` field says what it did not reach, and the engine refuses a writer's report without it.
3. **Candidate.** When every worker's READY counts (`readiness`), `run_plan` prepares one candidate from all of them: the shared checkout as it stands, or the exact commits merged in a separate checkout (isolated). A READY that can change no candidate prepares none: one from a member that writes nothing, that nobody waits for and that owes no finding (`observers` in `verify.py`, `only_watches`), unless the team has only such members or a writer left a part uncovered. Neither does a READY the accepted candidate still covers (`still_accepted`). A `prepare` by hand with other checks than the recorded plan is refused (`refuse_off_plan`).
4. **Checks.** With `detached_checks=on` they run outside any model turn. A code failure in one owner's files goes straight to that owner. A timeout or a machine problem rejects nobody. A pass is reused for the next candidate of the same files (`reused_results`) only for a check classed `unit:`, `hygiene:` or `compile:`, and only after the same checks in the same order; a bare or `integration:` check always runs. A `--final-check` runs only on the candidate that passed, again if it ended with no result or failed for no worker's change, and the candidate can be accepted only when that is green (`final_owed`). One that fails as it did on the commit the run began from is waived (`final_on_start`), which counts as green, but the engine then accepts nothing by itself: the coordinator or the user does. `checks --stop` ends the ones that run. New files the checks left in a shared checkout are moved to `check-output/` (`clear_output`), not deleted.
5. **Verdict.** The verifier reviews and answers `pass`, `fail` or `blocked`. It gives one `fail` per owner and stays registered through its verdicts and landings.
6. **Landing.** `accept` rechecks readiness and the source fingerprint. Isolated runs fast-forward the user's checkout to the tested commit. Shared runs then need `verify.py commit`, once in each repository a folder that is none itself holds (`commit --in=<folder>`).

A worker's third `fail` in a row with the first defect still open pauses the run (`REWORK_PAUSE` in `board/triage.py`, `skills/swarm/references/rework.md`). So does its fourth since its last pass whatever the defects (`rework_cap`).

## Handover: one path

`replace_member`, at module level in `board/commands.py`, is the only way a member changes hands. The `replace` command calls it, and so does `hand_over`, the automatic path.

```mermaid
flowchart TB
  r["ready accepted by the engine"] --> due
  c["claim: hooks ask before a wake"] --> due
  due{"handover_due"}
  due -->|"no reason"| go["READY stands, or the wake is granted"]
  due -->|"ready: work uncovered,<br/>125,000+ held"| rep
  due -->|"cold: 100,000+ held,<br/>cache expired"| rep
  cmd["replace: the coordinator decides"] --> rep
  rep["replace_member<br/>retire old, register successor, brief it"] --> un["attention: unstarted"]
  un --> start["the hooks start the successor,<br/>or the coordinator where the start is not theirs"]
```

`handover_due` returns nothing unless `auto_handover=on` (the default, off with `handover=off`). It also leaves alone:

- read-only members and consultants;
- a paused run or member, one held by name, for a milestone or for checks, one that used its budget;
- a member that has not reported since it was last given something (`at_rest`), so a long build does not read as idle; a verifier owes a plain note no report;
- a piece that already changed hands twice (`HANDOVER_GENERATIONS`);
- on a cold wake, a writer whose finished READY still counts, because a candidate may hold it.

A verifier is handed over on a cold wake, or, warm too, before another candidate once it holds 200,000 (`CONTEXT_STOP`).

**The successor gets** what its predecessor's record says is left, first, then open findings, dead ends, unread posts and every brief its predecessor had not yet reported on, quoted. Briefs already settled by a report are named by number, for the rules they set, and not quoted. A verifier's successor is told which candidate is on the table. An automatic handover passes on what was left of a member's own budget; a typed `replace` keeps the full figure and counts from zero.

**It starts from** (`predecessor_work`): the head of its predecessor's worktree. A READY commit that still counts wins when that worktree was left on an older or a side branch. It may fix forward from its predecessor's rejected commit. It is not given a commit that holds another retired member's rejected work, nor one made under `paths=` it no longer covers.

**Interrupted writes.** The roster is saved with the brief inside it (`pending_post`). Before that save the old member is intact. After it, the next command posts the brief.

## Context limits

| Held tokens | What happens | Constant |
|---|---|---|
| 100,000 | a cold wake becomes a handover, with `auto_handover=on` | `HANDOVER_COLD_HELD` |
| 125,000 | a READY that leaves work over becomes a handover, with `auto_handover=on` | `HANDOVER_READY_HELD` |
| 200,000 | a read-only member may only report | `CONTEXT_STOP` |
| 200,000 | a writer may only commit and report, with `handover=on` and `auto_handover=on` and no `context_cap` | `CONTEXT_STOP` |
| 200,000 | a verifier is given no further candidate: a successor takes it, with `auto_handover=on` and unless the piece already changed hands twice | `CONTEXT_STOP`, `HANDOVER_GENERATIONS` |
| 300,000 | a verifier may only file its verdicts | `VERIFIER_STOP` |
| user's figure | a writer may only commit and report: it replaces the 200,000, higher or lower, and `context_cap=off` leaves a writer no stop. It can only lower a read-only member's | policy `context_cap` |

A cache counts as cold 300 seconds after the member's last step (`CACHE_TTL_SECONDS`, `cold_wake`). A member at its stop is not woken again once its report is on the board (`heavy`).

## What wakes the coordinator

Its context is re-read at every turn, so a wake must need a decision. `wakes_coordinator` in `board/wakes.py` and `wakesCoordinator` in `hooks/roster.ts` hold the same rule, and `tests/parity.json` checks both. With new-run defaults:

| Wakes it | Stays on the board |
|---|---|
| a question to it, a finding (after two minutes at most, while others work and none depends on it) | a routine READY, REVISE or note |
| a READY that leaves work uncovered with no successor able to take it | the same READY when a successor carries it |
| a verdict, except those on the right | a pass that starts final checks, whose end wakes it; a fail whose defects all belong to the workers it rejects, with a milestone started; a full isolated pass under `accept=preapproved` |
| a registered member waiting to be started | a clean turn end |
| a turn that failed, a pause, a milestone boundary | |

A wake is decided where its cause is seen, not only on the two-second poll. When the host's notice of a member's turn end arrives, the hooks work out at once what is owed. A member whose own command still runs is listed `waiting` and is not read as working. One that ended with work addressed to it and no report is asked once by the hooks, a verifier included; the coordinator hears only if it stays silent. A member's background command that finishes wakes that member. A wake sent for any reason carries the unread posts.

The poll leaves a record in `events.jsonl`: `heartbeat` every five minutes (`HEARTBEAT_MS`), `held` when an owed wake is not sent (once per change of reason), and `poll-stuck` when a poll in flight for about 30 seconds is freed. A board command is logged with all its arguments, each cut at 160 characters; `plan` holds the recorded check plan uncut, and a refused shell command leaves its rule and program names, not its text.

## Who handled what

A writer whose work landed is put on call (`put_on_call` in `board/roster.py`): it rests with its agent, writes nothing, and answers questions until a brief that asks puts it back to work (`back_to_work`). `handlers` names who handled a path. Registering, granting or replacing onto a file an on-call member handled, while that member still has context, is refused by `cold_takeover` in `board/team.py`; `takeover='<why>'` lets it through and `record_takeover` logs it. A member that is retired, replaced or past its context stop does not block.

The hooks append one line to `touched.jsonl` for each file a member reads whole or edits (`hooks/touched.ts`). `BOARD who` answers from it and the roster: the team's rows (`team_rows`), a file's handlers, readers and findings (`who_handled`), or one member's notes. A brief carries the team's rows once and afterwards only the changed ones. A member that starts on a large file is told which resting teammate read all of it (`holdersToAsk`). A fourth question between two members with no READY or edit between goes to the coordinator.

## What stops a loop or a long wait

| Guard | Rule | Where |
|---|---|---|
| same result | a member's fourth identical call with the same result and no change between is refused | `Repeats` in `hooks/repeats.ts` |
| same refusal | a call refused in three steps ends the turn | `hooks/repeats.ts` |
| nothing to show | at `stall_steps` with no post and no edit a member is asked, at twice that held for the coordinator | `stalled` in `board/budget.py` |
| idle coordinator | three coordinating turns in a row that decide nothing pause the run | hooks |
| check limit | a check past its limit ends as `timeout` and is not rerun; the limit is the user's value, else twice its slowest recorded pass | `limit_of` in `board/pace.py` |
| first failure | the rest of an attempt is skipped, cheap checks run first, a check that failed and then passed unchanged is named flaky | `cheap_first`, `flaky_checks` |
| long attempt | the leader is told once | `notice_after` |

## Policy, set at `init`

| Key | New run | Meaning |
|---|---|---|
| `detached_checks` | on | checks run outside model turns |
| `gate` | off | each READY commit is checked alone first (isolated) |
| `gate_slots` | auto | how many of a run's gates run at once, the rest in order: `1` to `16`, or one per four CPUs |
| `check_timeout` | unset | the seconds one check may take: unset, twice its slowest recorded pass (5 minutes at least), else 15 minutes |
| `checks_notice` | unset | the seconds an attempt's checks may run before the leader is told, once: unset, one and a half times what they usually take (10 minutes at least) |
| `stop_on_failure` | on | a failed or timed-out check leaves the rest of the attempt unrun, save the final checks, which all run; the quicker checks go first |
| `wake_on_ready`, `wake_on_turn_end`, `wake_on_note` | off | wake the coordinator for routine reports |
| `auto_grant` | on | the engine grants a writer's request for files that are safe to give: at most 35, unclaimed, unprotected, inside the project by their real path |
| `protected` | empty | paths `auto_grant` never gives away |
| `accept` | coordinator | who accepts a passed candidate: `user`, `coordinator`, `preapproved` |
| `close` | user | who closes the run |
| `handover` | on | write a handover record on replacement |
| `auto_handover` | on | the engine replaces members by itself |
| `context_cap` | unset | a writer's context limit in place of the default, or `off` for none; it can only lower a read-only member's, and `off` leaves that one its 200k. On the user's word |
| `milestone_compact`, `compact_at` | off, unset | compacting the coordinator's conversation |
| `rework_cap` | 4 | the fails a piece may get since its last pass before the run pauses: `2` to `9` |
| `each_verifier` | off | a candidate passes only when each verifier at work gave a pass of its own |
| `fresh_verifier` | off | a verifier that fails or blocks a candidate is retired and succeeded |
| `require_guarded` | off | a pass of a full candidate needs `unguarded: []`, every new test confirmed to reach the change |
| `auto_spawn` | on | the hooks start a plain worker, a verifier with a candidate to test, or the worker a handover registered, once it can act, instead of waking the coordinator to |
| `stall_steps` | 40 | the model steps a member may take with no post and no edit before it is asked; as many again hold it for the coordinator |
| `verifier_tier` | warn | a verifier on a lower model family than a writer it reviews is named in attention; `match` also registers its next slot on that family |
| `coordinator` | agent | who runs the board: an agent the conversation leads, or the conversation itself (`session`). `init` writes `agent` (`NEW_RUN_COORDINATOR`); a roster without the key reads `session` |

`accept`, `close` and `coordinator` cannot change after `init`. A limit (`budget=`, `max_workers=`) is no policy: `init` refuses one, and `limit` sets it. A key a roster does not hold reads as its default (`POLICY`, `policy_of`).

## State on disk

Everything lives in `<project>/.swarm/<run>/`, so a run survives a restart.

| File | Holds | Written by |
|---|---|---|
| `members.json` | roster, policy, budgets, milestones, pauses | `board.py`; `verify.py` under the board lock |
| `board.jsonl` | every post, append-only | `board.py` |
| `verification.json` | the one candidate on the table and its checks | `verify.py`; `board.py` queues and ends checks |
| `push-target.json` | where the run's branch is pushed, its head at the plan, what the last comparison found and the merge the run owes (`owed`) | `verify.py`; the hooks' guard and `board.py attention` read `owed` |
| `verification-plan.json` | the recorded `--when-ready` plan | `verify.py` |
| `candidate-sources.json` | the files the candidate's fingerprint read, each with its digest | `verify.py` |
| `checks/` | what each check attempt printed, one log an attempt | `verify.py` |
| `check-output/` | the files a check attempt wrote through `$SWARM_VERIFY_OUTPUT_DIR`, and in `<attempt>-from-checkout` the new files it left in a shared checkout, a start check's in `start-<commit>-from-checkout` | `verify.py` |
| `events.jsonl` | debug log, source of `stats` | both, plus the hooks through `board.py event` |
| `handovers/` | handover records, named to a successor by path | `write_handover`; `close_record` adds a coordinator's closing words |
| `handbacks/` | members' closing words | hooks |
| `context/` | members' reports as `<name>.md`, and parts of a document a brief names as `slice-<digest>.md` | `board.py` |
| `notes/` | a member's own notes, named in its successor's brief | `board.py note` |
| `outputs/` | members' command outputs past 12,000 characters, whole | hooks |
| `touched.jsonl` | one line for each file a member read whole or edited | hooks |

Beside the run folders, `<project>/.swarm/ledger.jsonl` holds one line for each run that closed (`record_run` in `history.py`). Beside the summary it keeps what tuning needs, from the figures `stats` prints: what each successor spent catching up, the reread tax by member, each automatic handover's trigger and held tokens, the tokens of member turns that read the board once and did nothing else by wake cause, and the `paths=` whose owners a verdict rejected together. It also names the plugin's `commit`, whether its folder was `dirty`, the `host` version, the team's `estimate`, and the budget at the start and the close (`budget_start`, `budget_close`). A line from an older plugin lacks these, which reads as absent and never as zero.

Two locks matter: the board lock for the run, and `<git dir>/.verification.lock` for the checkout. Detached waiters hold a lock while they live, so a lock and not a process id says one is running. A command waits 30 seconds for the board lock, then refuses with "The board is busy:" and the process named in `.lock.holder`. That record is for the message alone.

## Rules that must hold

Check these first when assessing a change.

| Rule | Where to look |
|---|---|
| Decisions read recorded fields, never the wording of a post | `readiness`, `wakes_coordinator`, `handover_due` |
| Only `replace_member` changes who holds a piece, and every refusal comes before its first write | `replace_member`, `hand_over`; `test_replace_member_refuses_before_it_writes`, `test_replace_member_saves_nothing_before_the_brief` |
| The coordinator starts the team. The hooks start a coordinator's successor, and under `auto_spawn=on`, the default, a member the board leaves to them: a plain worker, a verifier once it has a candidate to test, or the worker the engine registered by a handover. Never a specialist, a writer with no `paths=`, or anyone while the roster is over the run's limits | the two `$.agent.spawn(` calls in `hooks/register.tsx`, in `succeed` and `launchWorker`; `hooks_start` in `board/roster.py` and `hooksStart` in `hooks/lease.ts` (parity `hooks_start`) |
| A member or a coordinator that goes round in a circle is stopped on counts and digests, never on words | `hooks/repeats.ts`, `stalled` in `board/budget.py`, `pauseIdle` |
| Guards refuse when they cannot read a command | `hooks/guard/`, `fallbackBashDenial` |
| A commit holding a retired member's rejected work reaches no candidate | `withdrawn_in`, `carried`, `foreign_unpassed` |
| A member's commit changes only files in its `paths=` | `ready` in `board/commands.py`, `path_covers` in `common.py` |
| Rules held in both languages have a shared vector | `tests/parity.json` |
| `verify.py` imports the `board` package; the reverse only inside functions | the import lines of both |
| A module of `board/` imports only from those before it in the order `board/__init__.py` gives | the import lines of each |
| Only `board.py` runs a board command: the guards know the engine by that name | `test_only_the_entry_point_runs_a_command` |

This confirms the symbols above still exist and that the hooks start no agent but those two kinds. The `rules` check of `tests/check.py` runs the block as it stands here, from the repository root, and fails on any line it prints; a rule changes here alone:

```sh
cd plugins/swarm
for s in replace_member hand_over handover_due at_rest predecessor_work foreign_unpassed withdrawn_in carried hooks_start \
         readiness wakes_coordinator policy_of heavy cold_wake run_plan write_handover; do
  grep -rq --include="*.py" "def $s(" skills/swarm/scripts/board/ || echo "missing: $s"
done
[ "$(grep -cF '$.agent.spawn(' hooks/register.tsx)" = 2 ] || echo "a hook starts an agent other than a coordinator's successor or an auto_spawn member"
grep -q "^export function hooksStart(" hooks/lease.ts && grep -qF 'hooksStart(members, name) ? launchWorker(' hooks/register.tsx || echo "a start of the hooks' own is not checked against the roster"
for s in succeed launchWorker; do
  [ "$(sed -n "/^async function $s(/,/^}/p" hooks/register.tsx | grep -cF '$.agent.spawn(')" = 1 ] || echo "not one start in: $s"
done
```

## Known weak spots

- **Not proven live.** What has run only in tests, and why:
  - *Needs a real run in which it happens:* the hooks starting a verifier, first or successor (`auto_spawn`); the merge of a push target that moved (`verify.py merge`), and its conflict; a red check starting no verifier.
  - *Needs a long real run, not worth staging:* the two limits of a verifier. At 200,000 tokens held its next candidate goes to a successor; at 300,000 it stops.
  - *No session can force it:* the 60 seconds a host has to answer a start of the hooks.
  - *Needs an ordinary session:* nothing of Swarm offered before `/swarm:swarm` or after `/swarm-kill`, seen in the real list of agents, skills and tools.
  - *Needs a look at the real pane:* the hive's entry animation, one press of Accept and of Close run, the window holding still while scrolled down, and `$.session.version()` answering for the ledger's `host`.
  - *Has a claim in `tests/live_canary.py` that no paid run has judged yet:* a long command of the coordinator's own that frees its turn and wakes it at its end; `checks --stop` and the rerun; a final check red on the candidate and on the starting commit.
- **Proven live once or a few times.** All on 2026-12-27:
  - In a run on another project (`pr80-seven-issues`, 0.12.0): automatic handover on a cold wake, of a writer and of a verifier, each with its record; the coordinator's restart at about 122,000 held; one reused pass; the plan recorded before the first brief.
  - In a run on this repository (`audit-deps-fixes`, merged as 62aab77): the `heavy` handover of a writer that held 168,707 and whose work had landed, a verifier's cold handover, the coordinator's restart at 128,541, a final check that passed, and the pane's kept tree answering scroll draws.
  - In unattended sessions (`tests/live_canary.py`: run it by hand before a release, since it spends tokens): `auto_spawn=on` starting a plain worker (6 of 6 runs), the READY that prepares no candidate (5 of the 5 that got there), and a writer's stop at `context_cap` with its successor's record (6 of 6). That successor came from the coordinator's own `replace`, not from an automatic handover. In scenario `handover` (once; 254,266 tokens, $0.81) a worker that held 140,590 was handed over by its READY, the `ready` trigger, and the hooks started its successor two seconds after the board registered it. That trigger needs 125,000 tokens held whatever `context_cap` says, so the scenario sets the cap above that.
  - The moved check output was refuted once, by a race fixed in 468540d. The unattended runs since then moved it, but the race did not come up in them, so that fix rests on its regression test.
- **Seen, not built.**
  - A post that asks nothing still wakes a member whose report stands, unless it is a verdict: three such turns cost 115,482 tokens in one run (`audit-deps-fixes`). To build if a run shows it again.
  - The landings the lead was told of (`landingsSeen`) are kept in memory: a reload of the hooks in the middle of a turn can lose one landing notice.
  - The pane does not show a long command of the coordinator's own that runs in the background, nor its age.
- **A class is a claim.** A reused pass rests on the lead's `unit:`, `hygiene:` or `compile:`, on the source digest and on the order of the checks. Nothing fingerprints the toolchain, the dependencies or a service, so a classed check that reads one can be reused stale.
- **Thin measurements.** The earlier handover figures come from one run with 15 cold steps. Two automatic handovers have been measured since, both on a cold wake in one run: a writer that held 103,537 tokens and a verifier that held 138,305. Neither has a figure for catching up alone. The writer's successor spent 276,562 tokens in 18 steps up to its READY, its whole follow-up: no step names an edit tool, and a step did not yet carry the `edited` mark that shows an edit made through Bash. The verifier's spent 137,396 in 8 up to its verdict, its whole first verification: with detached checks on a verifier runs no `test` that would mark where judging began. The verifier stop comes from four verifiers in one run, which peaked at 68k, 115k, 213k and 268k.
- **Large files.** `board/commands.py` is about 5,100 lines, some 3,800 of them `main`, and `hooks/register.tsx` about 10,900. `replace_member`, `hand_over` and `run_plan` stand outside `main` and take what they need of it as arguments, so tests call them directly; `main` reaches `run_plan` through `dispatch_plan`.
- **Two languages.** Wake, policy and context rules exist in both Python and TypeScript. Only a parity vector shows when they drift.
- **Verifier past its stop.** Under `auto_handover=off`, or once its piece has changed hands twice (`HANDOVER_GENERATIONS`): one that files a `fail` but never its closing verdict is woken once more for the next candidate, with up to about 300,000 tokens held. Otherwise a successor takes that candidate.
- **A 2-second gap.** Hooks read the roster before a member's edit or Bash command (`freshRoster`), but learn of a retirement at the next poll for any other call. A retired member can also finish a call it already began.
- **One kept pane tree.** While the pane's window scrolls the hooks return the tree as last built (`paneKept`), one for all surfaces. With the pane open on two, a whole draw on one voids the redraw the other still waits for.
- **Missing `lsof`.** Without it, a successor starts without the check for processes left in its predecessor's worktree; the coordinator gets a note.

## Reading order for an assessment

1. This file, then `AGENTS.md` for the development rules.
2. `board/`: `POLICY` (`roster.py`), `readiness` (`posts.py`), `wakes_coordinator` (`wakes.py`), `handover_due` (`handover.py`), then `replace_member` (`commands.py`).
3. `hooks/register.tsx`: `refresh`, `deliver`, the `tool.call` and `agent.spawn` handlers.
4. `verify.py`: `prepare`, `check_current`, `_accept_locked`, `commit`.
5. `tests/test_board.py`, class `PieceHandover`, for the handover cases as runnable examples.

Detail on the engine, candidates, guards and pane is in `.claude/skills/swarm-internals/references/`.
