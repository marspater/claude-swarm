# Managing the team

You are the coordinator. The roster in `<run>/members.json` is the team: who exists, what each one is, how to reach it. Change it only through `BOARD member`. BOARD and VERIFY are as the `swarm` skill defines them.

## The roster

| Key | Meaning | Set by |
| --- | --- | --- |
| `role` | `worker` (default), `verifier`, `coordinator` | `role=verifier` when registering a verifier |
| `reviews` | On a verifier: the workers whose `READY` it reviews as each arrives, while that worker's context is still warm, instead of once the last worker is ready. Each early review is one verifier wake, so it pays from about three writers. Attention lists the verifier as unstarted from the first such `READY`: start it then | `reviews=<a,b>` or `reviews=all` when registering the verifier; `reviews=` clears it |
| `profile` | The agent type behind a specialist (`explorer`, `investigator`, `architect`) or a `designer` | `profile=<type>` with `writes=0` for a specialist; `profile=designer` for a designer, which writes files |
| `paths` | The files and folders a writer may edit, relative to the project folder, separated by commas. The board refuses a path that another active writer claims, or a folder that holds one, and files that leave the writer no room in its context: half of their size may be three quarters of its context stop, about 150,000 tokens. `whole=1` counts them in full: set it on a writer that moves, splits or rewrites its files, which it reads and writes whole. A single file is never too large, and a successor is never refused what it inherits. In a shared checkout, hooks enforce `paths=` on edits (blocking writes to another writer's paths, outside the member's own `paths=`, or inside `.swarm/`), and `ready` refuses a commit that changes a file outside them or inside another writer's claim. A writer's request for more files (`--needs`) is settled by the engine where it is safe (`auto_grant`, on by default) and by your `grant` where it is not. A successor made with `replace` inherits them | `paths=Sources/Feed,Tests/FeedTests.swift` at registration, before the brief |
| `consult` | Marks an architect that advises you on one question. Verification ignores it, so it never blocks or voids a candidate | `consult=1` at registration. It stays to be asked again and counts in the team; `killed=1` frees its place |
| `writes` | `0` for a member that changes no files | You, for read-only members |
| `group` | A numbered pool's name, reached with `@<group>` | `group=fix` |
| `depends` | Members whose `READY` this one waits for. For workers only: a verifier waits for no member | `depends=a,b`; must stay acyclic |
| `after` | Members this one only comes after: it waits for each to report or to be retired, and is told when one was retired with no report. For a fan-in that can go on with the reports there are. The names join `depends` | `after=a,b` |
| `owns` | The paths or the question it owns, for the plan and the pane | `owns='src/utils/date.*'` |
| `effort` | The effort, when it is not the type's default: `low`, `medium`, `high`, `xhigh` or `max` | You, at registration and before the spawn. Pass the `effort` that `member` or attention prints for it on the Agent call, and none where they print none: the hooks do not fill it in, and a start on another effort than the roster's is refused |
| `model` | The model, when it is not the type's default: a family (`haiku`, `sonnet`, `opus`, `fable`, which starts the newest model of it), an exact model id, or `inherit` for this conversation's model (`Agent.model` only accepts family names, so for `inherit` or exact IDs register `model=` here and omit `model` or pass the matching family on `Agent` (for `inherit`, this conversation's own family) so the hook applies the exact target) | You, at registration and before the spawn: a start on another model than the roster's is refused |
| `id` | The agent's address. Mentions are delivered to it | The hooks, when the agent starts. You, only when they are not loaded or missed it |
| `killed` | `1`: retired for good. Not for a member whose work landed: see **On call** | You |

A member's life: register, brief, start (by you or by the hooks, which record its id), work, `READY` (and `revise` then `READY` again after a change), then either wait until the run closes or be shut down.

Register every name before you post any brief, so a brief can name its neighbours and dependencies.

**On call.** A writer whose `READY` landed goes on call by itself. It keeps its agent and what it read, its `paths=` claim nothing, and its edits, `ready` and `grant` are refused; at rest it costs nothing. Any member asks it by name with `post --ask`: that wakes it, and its answer goes to the asker, not to you. `BOARD who` (tool `action: "who"`) prints the team: each member's piece, state, paths, the files it changed or read in full, the findings on them, and whether it kept notes. `who <file>[,<file>]` (tool `paths`) says who handled a file, who read it in full and what was found in it; `who @<name>` prints that member's notes, never a verifier's. A read-only member that has reported and holds three quarters of its context stop is listed as context spent: read its report, and ask it nothing. A brief carries the team's rows once, a later one only those that changed. The board refuses to give another member a file that one on call handled and still has context for: give that member the work, or add `takeover='<why>'` to `member`, `replace` or `grant` (tool `options`), which the run's log keeps. Retiring or replacing such a member takes the same. One with its context spent, or that would hand the work to a successor at its next wake, holds nothing back; the answer names its record, or has the new owner ask it. `post --brief=<name> --ask`, or `member <name> paths=<p>`, puts it back to work, unless another writer holds its paths now. A verifier is never on call: nobody asks it to approve work ahead of its verdict.

Changing a member's assignment scope withdraws its previous report and asks it to report again; the notice tells the member your instruction follows, so post that instruction right after the change. A retired member's recorded agent address stays reserved and its assignment no longer changes: `replace` it instead.

## Spawning

Spawn all members of a stage in one message so they start together, in the background, exactly as step 6 of the `swarm` skill gives it: that step is the one place the Agent call's fields and the launch prompt are written down.

- **Default mode:** omit `name`. Record the returned agent id.

The hooks record each address when its agent starts. Check `BOARD status` after the spawn: for a member with no id (the hooks are not loaded, or missed it), record it at once with `BOARD member <name> id=<id>`. A member without an id cannot be woken, and `BOARD wake` keeps listing it.

## Limits

`starting.md` says how limits are recorded and what the board refuses. Here, only what follows from them for the roster: `BOARD member` and `BOARD replace` refuse a change that breaks a limit, and say which. Passing an empty value (`budget=`, `member_budget=`, `max_workers=`, `max_members=`, `fable=`) clears that limit, as does `budget=0` or `member_budget=0`; a member's own `budget=0` or `budget=-` clears its cap. `BOARD limit budget=` at or below what the run has already used is refused, since it would only stop every member mid-work: use `BOARD pause` to stop a run. When the budget is spent the plugin pauses the run and calls you: report what is done and what is left, and ask the user before you raise the budget and resume. Never raise a limit on your own.

A member's own budget (`BOARD member <name> budget=<tokens>`, else the run's `member_budget=`) pauses only that member when its tokens reach it: nobody wakes it, it is never listed as unreachable or ignored, and attention shows `member_paused`. The others keep running; members that depend on it are listed as blocked. With the user's agreement, raise it (`BOARD member <name> budget=+<tokens>` adds to it) and run `BOARD resume <name>`, which tells it to go on; `resume <name>` is refused while the member is still at or over its budget. A replacement keeps a budget set on the member itself, counted from zero, and retiring a member drops its pause. A member added after the first start gets a share, and the run's total stays: `BOARD member` prints what the team now needs when that is more, so ask the user then.

A member's tools stop at a held context of 200k tokens, a verifier's at 300k; a writer has that default stop only while `handover=on` and `auto_handover=on`, since the engine then gives the rest to a successor. `context_cap=<tokens>` (10,000–9,999,999, unset by default; set **only on the user's word**; requires `handover=on`) replaces that figure for a writer, higher or lower, whatever `auto_handover` is, and can only lower a read-only member's; `context_cap=off`, also the user's word, leaves writers no stop. At the stop the engine sets `ceiling`, writes `<run>/handovers/<name>-<n>.json`, and stops the member's tools (writers keep plain `git add`/`commit`/`status`/`diff`/`log`/`show`/`rev-parse` and safe own-member board calls to commit consistent work and report `ready`), then `heavy` asks you to `replace` it, unless its READY already brought in a successor. `init … handover=off` turns handover records off (`BOARD limit handover=off` also turns them off when no `context_cap` is set).

`auto_handover=on` (a new run's default, `off` in an older one; requires `handover=on`) makes the board itself run `replace` for a member about to be given more work: when its READY leaves work `uncovered` and it holds 125,000 tokens or more, when it has reported everything it was given, holds 100,000 or more and is written to after its prompt cache went cold (five minutes; verifiers too), or when a writer whose work was accepted holds 125,000 or more and you ask it for more, cache warm or not: each step of the new task would read all of that again. A writer whose finished READY still counts is only woken, since a candidate may hold it. With `auto_handover=off`, `BOARD post --ask` to such a member prints the figures and the `replace` command: take it for anything longer than a few steps. The successor `<name>-2`, `-3`, … gets the brief and what was left of the predecessor's budget, and the hooks start it (`auto_spawn`, on by default); a wake asks you to where the start is yours or theirs failed. A piece changes hands this way twice at most, and a replacement the run's limits refuse leaves the member as it was. The figures are provisional: they come from one run with 15 cold steps.

## Workspaces

| | Shared (default) | Isolated |
| --- | --- | --- |
| How | Shared checkout; hooks enforce `paths=` on edits and refuse `git commit`, `merge`, `rebase`, `cherry-pick`, `revert`, `am` and `pull` (even `--ff-only`) for shared writers; `merge --ff-only HEAD` stays allowed | `isolation: "worktree"` on every writer's Agent call, a designer's included, in a git repository |
| Use when | Pieces touch different files and do not build into the same output | Writers would break each other: one build directory, generated files, a lockfile |
| A writer reports with | `BOARD ready <name> --uncovered='[]'` (does not commit; runs only narrow fast checks, skipping any filtered test that triggers the whole build and naming it in `READY` for the verifier; never invents a build lock or queue; one commit follows `VERIFY accept`) | `BOARD ready <name> --uncovered='[]' HEAD` from its worktree (or `<full commit id>`), after committing on its branch; a downstream isolated writer runs `BOARD sync <name>` from its worktree to merge the upstream `READY <commit>`s before building and testing, since `ready` refuses a commit that lacks them |
| Read-only members | No difference | Mark them `writes=0` so readiness does not expect a commit |
| Verification | `VERIFY prepare shared` | `VERIFY prepare isolated` merges the exact commits into an integration worktree |
| Testing some pieces early | Not available: the folder holds every worker's edits | `--members <a,b>` merges only those members' commits |

`BOARD sync` is refused while the checkout has uncommitted changes; a merge that fails is aborted and names the dependency; `--check-only` lists what is missing and exits non-zero if anything is.

Do not mix: if one writer is isolated, all writers are. Never push, and never land anything except through `VERIFY accept`.

## Permissions

Members run under this session's permission settings. A background member cannot answer a permission prompt the way you can, so a member that stops on one looks stuck.

- If a member stalls at its first board command, the board command is not pre-approved. Tell the user which rule is missing, for example `Bash(python3 */skills/swarm/scripts/board.py *)`, and `Bash(python3 */skills/swarm/scripts/verify.py *)` for a verifier. Do not edit the user's settings yourself.
- A designer reads its rules from the plugin folder, outside the project: its Apple rules for a macOS, iOS or iPadOS target. A verifier of design work reads there too. If one stalls on a read, the missing rule is a `Read` of the plugin's `skills/swarm/references/` folder, for the designer and the verifier alike.
- Never ask a member to do something this session was refused, and never do for a member what it was refused.

## Changing the team

**Add a member** at any time: register, brief, and spawn it unless attention says the hooks start it; they record its id. Tell the members whose ownership it affects.

**Remove a member** when the user asks, or when its piece is cancelled. This is a handshake, not a kill:

1. Post `@<name> SHUTDOWN` with the reason.
2. The member finishes its current step, commits or tidies what it has, posts the state it left, and ends its turn.
3. Read that post. Keep or deliberately discard unlanded work: for an isolated writer, decide about its branch now.
4. `BOARD member <name> killed=1`. This is permanent.

If it does not answer after it has been woken, stop its agent, then mark it.

**Replace a member** that cannot be woken, keeps failing, or needs another model:

1. If it is only unreachable, try `BOARD retry <name>` once and wait for the next delivery.
2. Check it has no live session, so two agents never hold one piece. If a retired member's agent is still alive (`running`, `pending`, or `waiting`), the Swarm pane's Attention tab (and a hook context notice after `replace` / `killed=1`) flags `retired-running`, and the spawn hook refuses spawning the replacement while any predecessor (or a killed member with overlapping `paths=`) is still active.
3. `BOARD replace parser parser-2`, with `model=<m>` and `effort=<e>` when they should change. Escalating an investigator to Fable needs both: `model=fable effort=medium`. Name the files an investigator has to read in `paths=`; without them it is not registered. A worker that keeps failing verification goes one model up only when its `rework` item in `BOARD attention` offers it, with the command to run; the successor carries the piece's failure count. `BOARD replace` refuses an already-replaced member. A writer's brief also names the commit parser-2 builds on (the head of parser's own worktree unless a READY that still counts is not in it, else its last reported commit, rejected or not; none when that commit holds another retired member's rejected work or `paths=` no longer covers parser's), any files left uncommitted there, and, after an isolated parser, `sync` as the first step, so start parser-2 isolated too. The spawn hook refuses parser-2 while something still runs in parser's worktree or that could not be checked. `BOARD replace` marks parser `killed=1`, registers parser-2 with the same type, ownership, group and dependencies, moves every member that waited for parser onto parser-2, and posts parser-2 a brief: any shared brief that addressed parser and others (above the rest, whatever order they were posted in) and parser's brief, or, once parser has reported, only what came after that report and the numbers of the briefs before it; a verifier's also names the candidate on the table; plus the numbers of parser's posts and the instruction to read them first. When `handover=on` (the default for new runs), `replace` writes `<run>/handovers/parser-<n>.json` and builds parser-2's inherited block from that record (revision, remaining scope, open findings, next check, dead ends, and closing words); `init … handover=off` turns records off and keeps the legacy brief. To snapshot a member's state on request before replacing or ending work, run `BOARD handover <name>` (tool `action: "handover"` with `name`, or a member with `dead_ends`), which writes `<run>/handovers/<name>-<n>.json`.
4. Spawn parser-2 as the type the command prints, unless it says the hooks start it; record its id only if `BOARD status` shows none.

A living member's model cannot be changed. Replacement is the only way.

## Pausing and stalls

- Waiting for the user: `BOARD pause <reason>`, say what you need, `BOARD resume` when they answer. Never wait for the approval of the plan before any member starts: you brief, start and present the team in one turn, and the answer reaches you while it works. When one member alone waits for it, hold that one (`rework.md`, Pausing for a decision). While paused nothing is delivered and the monitor stays quiet. Resume tells the members the pause stopped mid-work to go on, a verifier asked to test a candidate it has not answered included.
- The monitor calls you once when an open run is quiet and no member can advance. Run the coordinator loop; do not just acknowledge it. A run that is done is quiet with no call: one that landed, and a read-only one whose members have all reported with nothing left owed.
- `BOARD attention` is the list of what is stuck: a paused run, a member held by name, held by Swarm because it had nothing to show (`stall_steps`; continue, narrow its brief or replace it, then `resume <name>`), or paused by its own budget (`member_paused`), a member stopped at the context ceiling or `context_cap` whose report is on the board and that is therefore not woken again (`heavy`: names `<run>/handovers/<name>-<n>.json` when recorded; use the report or `replace` it for more work; until a successor reports with `uncovered` (`[]` when the scope is done), `close` is refused unless the user ends the run with `close --partial=<reason>`), posts you have not read, findings to review, what a confirmed finding left uncovered and nobody settled (`uncovered`, `investigations.md`), unanswered questions, unstarted, unreachable or ignored members, a worker that failed verification twice in a row (rework), one member holding most of the spend (over half of the run's with three or more members using tokens, over three quarters of the pair's with two), a worker going round in circles (`loop`: 150 model steps or 750,000 tokens since it last posted or read; ask it where it stands), two current `READY` commits that would conflict when merged (`conflict`), members waiting on a member that is missing, removed, paused, unreachable, ignoring its mentions or never started, and stale verification. A partial candidate's `VERIFIED` is not the run's verification. The pane's Attention tab shows the same list to the user, plus `retired-running` when a retired member's agent is still alive and `silent` when a member's turn ended without a report. Swarm asks a silent worker or verifier itself, once; you hear of it only when that brought no post. An investigator it does not ask: that one is yours.
- A member that is "waiting" with unread mentions should have been woken. If attention lists it as unreachable, retry once, then replace it.

## Recovery

After this conversation is compacted or Claude Code restarts, the board is the memory.

1. `BOARD status` for the roster, ids and unread counts. `BOARD show` for the history; `BOARD show <name>` for one member.
2. Run `BOARD read coordinator` in its own Bash call so the plugin binds this conversation to the run again.
3. Background agents may not have survived a restart. For each member with unfinished work, try one wake. If it cannot be reached, replace it.

## Closing a run

1. Code changes: `VERIFY accept` has succeeded. Read-only work: the reports are in and cross-checked.
2. Isolated runs: the integration worktree is removed by acceptance or by you; worker worktrees with unlanded work are either landed or reported to the user, never silently dropped.
3. A new run is the user's to close (`close=user`): it stays open for follow-ups until they type `/swarm-approve close` or press **Close run**, and you do not ask for that. The button is in the pane only once the work is over, and not while the run is paused, a member works or a check runs; the command works at any time. Their close ends the run even with scope left at a context ceiling, recorded as a partial end. Where the run's policy is `close=coordinator`, and the user has said they are finished: `BOARD read coordinator`, then `BOARD close`. The board refuses to close while posts addressed to you are unread. Delivery and monitoring stop. Close notes a pass that was never accepted, or that a later change voided; `BOARD export` shows such a pass as stale.
4. Leave the run folder in place. It is the record, and `.swarm` ignores itself in git.

Waiting members cost nothing, so there is no need to remove them before closing unless the user asks.
