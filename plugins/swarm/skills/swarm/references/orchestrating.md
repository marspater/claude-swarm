# Orchestrating a swarm

You are the coordinator. The `swarm` skill is the procedure: the commands, the order of steps, verification. This reference is the judgement behind step 2 of that procedure: what shape the team should have.

Each rule has one home. Commands and the order of steps are in the `swarm` skill; which agent for which piece is in `agent-types.md`; the roster, workspaces, replacement, shutdown and recovery are in `team-management.md`; post kinds and delivery are in `messaging.md`; content too large for one context is in `rlm.md`.

## Is a swarm the right tool?

| The task | Use |
| --- | --- |
| One file, one question, or a change you can describe in a sentence | No swarm. Tell the user a single agent is cheaper, and do it only if they still want a swarm |
| A side question whose answer only you need (where is X defined, what does this library do) | A one-shot subagent. Its answer comes back to you; post a summary if members need it |
| Several pieces that can proceed without each other, across separate files, packages, suites or questions | A swarm |
| One hard problem with tightly coupled parts | Not a swarm. Pieces that must change together belong to one worker |
| Fewer than three pieces that can proceed alone (seen live: three sequential workers in `ac-tooling-followups` cost 864,732 coordinator and 224,292 verifier tokens against 857,255 for all workers) | No swarm. Tell the user a single agent is cheaper, and do it only if they still want a swarm |
| A file or data set too large to read in one context | A swarm in the RLM shape: read `rlm.md` |

Every member is its own agent with its own context. Three members cost roughly three conversations. Add a member only when it has a piece of its own.

## How big a team

Size the team from what is known to be wrong, not from how much code there is. A large codebase with no known defect is a small task.

**Assess before you split.** Measure the task in one step of cheap commands, before `init`, and write the answers down: they are the reason for the team you propose.

1. **What is known to be wrong?** Count the symptoms, failing checks or requested changes the user named. None means an audit: the first row below.
2. **Where will files change?** List the places you can already name. Places you cannot name yet are not pieces: they are one triage question.
3. **Do the places touch?** Pieces that share a file, a type or a contract are one member's, or need a seam. Count the groups that can proceed alone: that count is the most writers the task can use.
4. **How much must really be read?** Search hits and the recent diff (`git diff --stat`, `git log --since`), not the whole tree. A member reads hits and their callers, so a directory with three hits is not a member. Brief a sweep to start from a search or a saved diff, then read the ranges it needs together in one message. When the task is to read all of it (a forensic audit of a core the user named), measure it: register the read-only member with those files in `paths=` and the reply gives their size in tokens (`wc -c` divided by 2). One member reads about 60,000 tokens of source and still has room to trace and report, so the members are that size divided by 60,000, rounded up. A single file above 60,000 tokens is split by line range between two members before anyone starts. Seen live: a 84,000-token file given to one member came back half read, and a member was added mid-run.
5. **What proves it done?** One check that already exists means one verifier at most. No change means no verifier.

The writers are the smaller of what the table gives and what step 3 counted. A verifier is added to that count wherever something changes.

| What is known | Team | Size and effort |
| --- | --- | --- |
| Nothing is known to be broken, over a wide area: a sweep, a review "for bugs" | One or two read-only members that triage by search, and no verifier until something is changed | `size=s`, the profile's default effort |
| Nothing is known to be broken, and the user wants a named core read in full | Read-only members by the measure in question 4, and at most one member with a shell to reproduce the findings rated medium or higher, briefed to end its report with one tally line it recounted from its own list and to name each reproducing test's path and the command that runs it | `size=m`, the profile's default effort |
| One symptom, cause unknown | One investigator. Writers only after the cause is confirmed | `size=m`; `effort=high` only on a narrow scope |
| Known changes in separate places | One worker per place that really changes, and one verifier | `size=s` or `size=m` per piece |
| Known changes across sub-systems, with seams between them | The full shape: workers, a verifier, a specialist where one has a distinct assignment | As each piece needs |

- **Grow, do not start big.** Members are added while a run is open; tokens spent on a member that finds nothing are not returned. Start with the smallest row that fits and add a member only where a report names a place that needs one.
- **Count clean slices as cost.** Seen live: a whole-app audit split into seven workers at medium effort found two small defects. Five workers changed nothing and spent 1.2M tokens between them; the one `size=s` member at low effort found a defect in 11 steps.
- **Read-only work gets read-only members.** An audit slice goes to an explorer or an investigator, not to a worker: a worker loads the tools and the rules for editing, and most slices edit nothing. Register a worker for the slices where a finding is confirmed.
- **Propose a size, and do not wait on the answer.** Give the user your assessment in three or four lines (what is known, where changes land, how many groups proceed alone) and the team it leads to. When the team is more than three members, or the assessment could not settle between two sizes, say so in that same message: offer your recommendation first, then the next smaller team, each with its allocated tokens and what the smaller one gives up, and start the team you recommend in that turn so the user answers while the work moves. The waits you take are the ones above: a plan the user asked to see before the team starts, and a member whose model or effort is above its profile's default, which starts after the answer while the rest start now.

## Splitting

1. **Split by ownership, not by activity.** A piece is a set of paths or one question. "Write the code" and "write its tests" for the same module are one piece: the same worker owns both files.
2. **No path has two writers.** If two pieces need the same file (a shared type, a route table, a lockfile), either give that file to one worker and make the other depend on it, or have the first worker land the shared change before the others start. In shared work, register each writer's `paths=` on the roster: hooks enforce `paths=` on edits (blocking writes to another writer's paths, outside the member's own `paths=`, or inside `.swarm/`). When a writer needs an unclaimed file outside its `paths=`, it posts `--ask --needs=<file>[,<file>]`; answer with `BOARD grant NAME paths=… --re=N` (`auto_grant`, on by default, settles safe files itself).
3. **Agree the seams before the briefs.** Where pieces meet (a function signature, a JSON shape, a CLI flag, a shared convention), state the contract once, in one shared seam post that addresses every member it binds and the verifier (see A good brief). Workers that guess a seam produce pieces that pass alone and fail together.
4. **Prefer no order.** A dependency makes a member wait. Use one only when the later piece cannot be written without the earlier result.
5. **One worker for sequential work of one type.** When the later piece needs the same agent type and model as the earlier one, give both to one worker rather than chaining two (`B depends=A` with B as A's only dependent). A second worker pays a cold start of about 65,000 tokens (measured on a live run) and reads the same files again, while the first already holds them. Chain two workers of one type only when the first piece is long enough that carrying its conversation through the second would cost more than that cold start. Keep `depends=` for a change of agent type or model (an explorer's map for a worker, a designer's spec for its builders) and for fan-out and fan-in.
6. **Split independent issues first.** Give one issue per member wherever the issues share no files, with no cap on members. A member holding several issues re-reads all of them at every step.
7. **Small edits of one kind are one piece.** The same one-line fix, renamed constant or added field across many files goes to one worker with one brief that lists every file and its change, whatever the number of files. A worker per file pays a cold start each for work that needs no judgment of its own.

## Patterns

Pick one shape and say which in your first report to the user. Shapes combine: a pipeline stage can be a pool.

### Parallel pieces (the default)

Independent pieces, one worker each, one verifier over the integrated result. No dependencies. Use for "add X to these N modules", "write tests for these packages", "document these commands".

### Pool

Many similar small jobs: failing tests grouped by package, lint fixes by directory. Register the workers as a numbered group (`fix-1` to `fix-4`, each `group=fix`) and give each a fixed share in its brief. Do not let pool workers pick jobs from a common list: two will pick the same one. `@fix` reaches the whole pool.

### Triage, then fan out

An audit or sweep with no known symptom. One or two read-only members triage the whole area with searches (the risky constructs, the recent diff, the failing or missing tests) and post each suspect place as a `FINDING` with its path. You register a member only for the places that hold up: a worker for a small fix, an investigator for a suspect that needs tracing. Slices that triage reports clean get nobody. A triage member's `READY` report is kept as `<run>/context/<name>.md`: name it in the briefs that follow, so nobody maps the same ground twice.

### Pipeline

Stages that need the previous result: locate, then implement, then verify. Each stage changes agent type or model; consecutive stages for the same type and model are one worker's (Splitting, rule 5). Register the order with `BOARD member <later> depends=<earlier>` and name it in both briefs. `BOARD ready` wakes a dependent once every member it depends on is ready, so a member with two dependencies is woken once, at the second `READY`, and its read shows each dependency's latest `READY` in full. For an investigator, you review the finding and use `BOARD confirm NAME SEQ` to release dependents. In an isolated-worktree pipeline between writers, the downstream writer's commit must contain the upstream `READY <commit>`, or its `BOARD ready` is refused: brief it to run `BOARD sync <its name>` from its worktree before building and testing on the upstream work, and again after any new upstream `READY`. Keep the chain short so workers spend their turns on independent work where possible.

### Investigate, then fix

The cause is unknown. Stage one is read-only: explorers map the area, an investigator traces the failure. You read the explorers' `READY` reports and review the investigator's `FINDING`, confirm it, choose the fix, and only then register and brief the writers. Do not spawn writers before the cause is settled: they will each fix a different guess.

### Design, then build

The task has a visual or interaction decision that nobody has made yet: a new screen, an icon set, a token system. A `swarm:designer` owns the spec, tokens and assets; the workers that build from them are registered `depends=<designer>` and own the production code. The verifier renders and measures both the deliverables and the built UI against the spec. Design work that is independent of the build (an app icon, marketing art) needs no dependency and runs in parallel. Skip the designer when the UI change follows an existing design system closely enough for a worker to apply it.

### Competing explanations

A hard bug with several plausible causes. Give two or three investigators one explanation each and tell every one to look for the evidence that would disprove its own, and to challenge the others' reports on the board. The explanation that survives is the finding. This costs more than one investigator and is worth it only when a wrong diagnosis is expensive. Investigators start on Opus. Move one to Fable only after it failed on the question, by replacing it.

### Consultation

Not a team shape but a move available in any of them. When you cannot settle a decision from the board (members disagree about a contract, a finding implies a redesign, the split looks wrong), ask a `swarm:architect` one question and act on its recommendation. The procedure is in the `swarm` skill under "Consult the architect". Use a consultation for decisions that are expensive to get wrong. The architect starts on Opus unless the scope meets the rule for Fable in `agent-types.md`.

### Review fan-out

One change, several concerns: correctness, security, performance, test strength. Read-only reviewers, one concern each, all reading the same diff. This splits by concern because the content is small. For content that does not fit in one context, split the content instead (`rlm.md`).

### Large-content analysis (RLM)

A log, export or codebase too large for one context. Partition the data, give every analyst the same question over its own slice, and have one member combine the reports. Read `rlm.md` for the procedure and the slice sizes.

## Planning in milestones

Use milestones when a task is longer than one verification candidate and divides into sequential stages that each land a commit. Milestones require a Git repository with at least one commit: each boundary is a commit (`VERIFY accept` in isolated mode, or `VERIFY commit` in shared mode; a shared `accept` alone settles nothing).

- **Register in order.** Create milestones with `BOARD milestone NAME scope='<what this milestone delivers>' [budget=<tokens>] [accept=user|coordinator|preapproved]`. Order is creation order (there is no reorder or delete): the first milestone starts at once (`started`) and adopts any existing non-verifier members without a milestone; later ones start `planned`. Update an unaccepted milestone with the same command; once accepted, its record is locked.
- **Assign members, never cross-milestone `depends=`.** Every milestone needs at least one worker so it produces a candidate to land. `BOARD member NAME milestone=<M>` assigns a member (new non-verifier members default to the `started` milestone, else the first `planned` one; verifiers are excepted and may span milestones). Do not add `depends=` across milestones: later milestones already wait until the earlier milestone lands and `milestone --next` runs, and members of `planned` milestones stay held (`milestone_held`) and cannot be started until then.
- **Budgets and overruns.** Keep the sum of milestone `budget=` values within the run budget (the board warns if the sum exceeds it; `budget=0` or `budget=` clears it). Raising a started milestone's budget, or clearing it, requires `--raise` with a figure the user wrote (`BOARD milestone NAME --raise budget=<tokens>`). When a started milestone spends its budget, the run pauses with `paused_by=milestone-budget` while later milestones' budgets stay untouched: tell the user what the milestone spent, what scope remains, and ask for a figure to raise it with `BOARD milestone NAME --raise budget=<tokens>`, followed by `BOARD resume`.
- **Acceptance policy.** A milestone's `accept=` may only narrow the run's `accept` policy (`user` < `coordinator` < `preapproved`), never widen it; omitting `accept=` inherits the run policy.
- **Boundary behavior.** When a milestone's candidate lands and another `planned` milestone follows, the engine puts the accepted milestone's workers on call (it retires those past their context stop or without an agent), writes a coordinator handover record (`<run>/handovers/coordinator-<n>.json`), and pauses the run with `paused_by=milestone-boundary`.
  - With `milestone_compact=on`, the hooks compact the coordinator's conversation to that handover record once the turn ends (do not run `milestone --next` while Swarm is compacting—the hooks refuse it), run `milestone --next`, and deliver a `milestone` wake to start the next stage.
  - With `milestone_compact=off` (the default) or if compaction fails finally, the run stays paused at the boundary and sends a `milestone` wake naming the handover record: tell the user, and either run `BOARD milestone --next` to continue in this conversation or have them start a new session and run `/swarm:swarm resume`.

## A good brief

A member starts with nothing but its brief and the first two lines (`@name BRIEF` and `Owns: ...`) of other briefs, so put full neighbour details in `Must not touch:`. Check each one:

- **Owns:** exact paths, or the exact question.
- **Must not touch:** everything else, and who owns the neighbouring pieces, named without `@`: a mention delivers the whole brief to that member too, for nothing it must do. In a sweep, list which peer owns each neighbouring area, so the member mentions that peer directly.
- **Depends on:** the members whose `READY` it must wait for, or `nothing`.
- **Seams:** any contract it shares with another piece. When two or more members share one, post it once, before anyone is started and before the individual briefs: a post whose first line addresses those members and the verifier and ends in BRIEF (`@parser @currency @verifier BRIEF`), then a `Seams:` block. The individual briefs then do not repeat it, and each still writes only its own member's name with `@`. Post it with `--brief=parser,currency,verifier` (tool field `brief`, a comma list or a group name), naming every member it binds. The shared post goes first because a mention wakes a started member; `BOARD replace` copies it into a successor's brief beside its own, or names it there once that member has reported.
- **Done when:** a check the member can run and see pass. "Works correctly" is not a check.
- **Repository rules:** the user's standing instructions that apply, such as commit-message rules. State the few rules that apply in the seam post. Do not send every member to read the project's guides (`AGENTS.md`, an architecture document): each member pays for the same files again. When several members need the same background (a protocol, an interface map, where things are), have one read-only member distil it first: the board keeps an explorer's or architect's `READY` report as `<run>/context/<name>.md`, and each brief names that file in place of the sources.
- **The files under its `paths=`** the board adds itself, each with its line count (the 40 largest, git's own list): do not list them, and register the paths before the brief. It also names what the other writers own, so register them all first: a member asks the owner about its file, not you.
- **A long document it needs a part of** (an audit, a spec): never "read AUDIT.md". Give the brief `slice: ["AUDIT.md:B7,B10"]` (typed: `--slice=AUDIT.md:B7,B10`, once per document): the board cuts out every section, table row or list item that holds one of those words, or the lines `L40-95`, writes them to a file in the run folder and names it in the brief. The member's own Read of the whole document is then refused. The tool reads documents inside the project only; for one elsewhere type the post in Bash.
- **How to report:** `BOARD ready <name> --uncovered='[]'` for a writer (the list names what of its own brief it left undone), or the board tool's `ready` action (`ask: false`) for a specialist. A verifier reports with the `verdict` action: the board refuses it `ready`.
- **Only what its tools can do.** An explorer, an investigator and an architect have no shell: they read and search. Do not tell one to run a command (`git diff`, a test, a script), nor to read something "with" a `gh` or `git` command; the board refuses such a brief. For a branch's diff, name the base (`origin/main`): the member's own board action `diff` writes it to a file it can read. For anything else run the command yourself, write its output to a file outside the project, and name the file in the brief. Read-only means no writes: a brief never forbids reads, nor a member with a shell its read-only commands.

## Cost

- Honour the user's limits: record them with `BOARD limit` before registering anyone, and show `BOARD plan` in the turn that starts the team: the team does not wait for the plan to be approved. Brief, start and present it in that one turn, so an answer arrives while the work moves.
- `budget_envelope=<tokens>` is the total the user lets the budget rise to without asking them again. It takes a plain token count they wrote, once at the end of `init` (3,000,000 or more) or with `BOARD limit --raise`. The budget rises to it once, when it is spent, and nothing pauses; the 80% notice is measured against the envelope, and at the envelope the run pauses as at any budget. Lowering or clearing it (`budget_envelope=`) needs no `--raise`. A budget raised past it takes it along; a budget cut or lifted clears it. Set on a run its budget has already paused, it raises the budget and leaves the pause: run `BOARD resume --budget`.
- Choose the cheapest agent type that can do the piece (`agent-types.md`).
- A member reads in full only the posts that mention it, and the latest `READY` of each member it depends on (a verifier: of every worker). Put what a member needs in its brief, or in a post that mentions it; do not expect it to have read the rest.
- A waiting member costs nothing. A member that polls or chats does. Briefs should make chatter unnecessary.
- A build or test suite that only one checkout can run at a time (a shared build folder, a machine-wide lock) makes parallel workers queue while each one's cache goes cold. Give each worktree its own build output where the tool allows it (`-derivedDataPath`, `CARGO_TARGET_DIR`); in a shared checkout, brief workers not to commit (one commit follows `VERIFY accept`; bare `git commit` is refused), to run only narrow fast checks for their piece (if even a filtered test triggers the whole build, skip it and name it in `READY` for the verifier), and never to invent a build lock or queue (an isolated agent is also refused a command built around `trap`).
- `@all` wakes everyone. Use it for a change every member must act on, such as a shared contract that moved.
- If you need the user's decision, run `BOARD pause <reason>` so idle wakes stop calling you, and `BOARD resume` when they answer. Never take that pause for the plan's approval before the team starts, and never hold a turn open for it: you brief, start and present in one turn, and the answer reaches you while the team works.
- If the run is clearly going wrong (members undoing each other, the same defect failing verification twice), stop and tell the user rather than adding members.

## Policy and wakes

- **Policy keys (`init` tokens, each with its default):** `detached_checks` (`on`), `gate` (`off`), `gate_slots` (`auto`), `check_timeout` (unset; `1`–`99999` seconds or `off`: what each check may take, over every other figure), `checks_notice` (unset; the same range: how long an attempt's checks run before the leader is told, once), `stop_on_failure` (`on`: a failed check leaves the rest unrun), `wake_on_ready` (`off`), `wake_on_turn_end` (`off`), `wake_on_note` (`off`), `auto_grant` (`on`), `handover` (`on`), `auto_handover` (`on`; requires `handover=on`, and goes off with it), `milestone_compact` (`off`), `fresh_verifier` (`off`), `require_guarded` (`off`), `auto_spawn` (`off`), `rework_cap` (`4`; `2`–`9`: the fails a piece may get since its last pass before the run pauses, raised only on the user's word), `stall_steps` (`40`; `off`, `20`, `30`, `60`, `80`, `120` or `160`: the model steps a member may take with no post and no edit before the hooks ask it where it stands; as many again hold it for you), `each_verifier` (`off`), `verifier_tier` (`warn`), `context_cap` (unset by default: a writer then stops at 200k while `auto_handover=on`; `10000`–`9999999` replaces that figure and `off` removes it, only on the user's word, a figure requires `handover=on`), `compact_at` (unset by default; `50000`–`9999999` or `off`: the floor is what a coordinator still holds right after a compaction, so a lower one would owe another at every turn end; raising it mid-run is legitimate), `protected` (comma-separated paths/globs, `""`; `limit` replaces the list), `accept` (`user`/`coordinator`/`preapproved`, `coordinator`), `close` (`user`/`coordinator`/`preapproved`, `user`), `coordinator` (`session`/`agent`, `agent`; a roster that names none reads as `session`: who coordinates; set at `init` alone).
- **`accept` and `close` are the user's terms:** leave them at their defaults (`accept=coordinator`, `close=user` for a new run) and set another value only on the user's explicit word; they never change after `init` (`BOARD limit` refuses them). The keys of a run the user asked to leave unattended are in the `swarm` skill's step 1, Policy. The other keys adjust via `BOARD limit` without `--raise`.
- **`fresh_verifier=on`** retires a verifier the moment it gives a fail or blocked verdict and registers a successor slot with the open finding ids instead: a fresh verifier per candidate, at the price of one spawn a round. After a fail the board has you start it once a candidate prepared after the rejected one is actionable, or at once on the candidate that stands if you post it a brief of its own. After a blocked verdict nothing was rejected: it reviews the candidate that stands as soon as its checks allow.
- **`require_guarded=on`** refuses a verifier's pass of a full candidate unless its `unguarded` is `[]`: every fix's new test was confirmed to reach the changed code. A fail, a blocked verdict and a partial pass are never refused by it. Turned on over a pass already given, it holds that pass too: `limit` says so, and the verifier passes again with `unguarded: []`.
- **`each_verifier=on`** is for a run with two or more verifiers: a full candidate passes only when each one at work gave its own pass. Off, the first pass speaks for all. The checks run once; a pass that leaves another owed says so and goes to that verifier, and `accept` refuses until the last one is in. Any fail withdraws them all. A verifier retired with nobody in its place owes nothing.
- **`auto_spawn=on`** has the hooks start a runnable, briefed worker themselves, so no `spawn` wake asks you to. It covers a worker on its type's own model and effort, once a worker of the run has started in the shared checkout; every other member, and every member of a run with an isolated one, stays yours to start. Attention says which are the hooks': leave those alone. The hooks try once, stop an agent that came up on another model than the newest of its family, and wake you to start a member they could not: its item then asks you for the start like any other.
- **`verifier_tier`** is about a verifier on a lower model family than a writer it reviews: after a `replace` put a failing worker on Opus, say. Attention names the pair in a `tier` item, which asks nothing of you. `verifier_tier=match` also registers the next verifier slot, by `replace` or `fresh_verifier`, on the writer's family, unless you name its `model=` or the run's limits keep verifiers off that family. A verifier costs 0.3 to 1.3 million tokens on its default model, so set it where the review is worth more.
- **`grant` and `auto_grant`:** `BOARD grant NAME paths=… --re=N` widens a writer's `paths=` and posts a `grant` reply in one command. `auto_grant` (on in a new run; `auto_grant=off` sends every request to you) grants a request whole or not at all, up to 35 files, those still to be made included. Each stays one file: a writer that makes a folder of one may write nothing under it until you `grant` that path yourself. It never grants globs, broad paths (`..`, absolute, `.`), folders, anything reached through a link or outside the project, already-covered or other-writer paths, writers without `paths=`, `protected` entries, or the built-in protected set (`.git`, `.github`, `.swarm`, `.claude*` prefixes, `CLAUDE.md`/`AGENTS.md` at any depth, and root manifests/lockfiles: `package.json`, `package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, `yarn.lock`, `bun.lock`, `bun.lockb`, `pyproject.toml`, `poetry.lock`, `uv.lock`, `Pipfile`, `Pipfile.lock`, `Cargo.toml`, `Cargo.lock`, `Package.swift`, `Package.resolved`, `go.mod`, `go.sum`, `go.work`, and root `*.lock`). Nor does it grant a file a member on call handled: its asker is told whom to ask. A request it refuses wakes you as an ordinary `--ask` post. Your own `grant` may name a folder or a protected path, and none that leads out of the project.
- **What wakes you vs. stays state:** under the new-run defaults, routine `READY`, `REVISE`, `grant`, plain `--no-ask` notes, and clean turn ends (without hand-backs) stay on the board as state read at the next wake. You wake on:
  - posts: `@coordinator` with `ask:true` (unless `granted:true`), engine `notice`, `FINDING`, `check`/`route` and `approval` posts, verdicts (except a non-partial `pass` under `accept=preapproved`), and a `READY` from a consultant or with non-empty `uncovered` or `owes_prepare` (the team is complete with no recorded `--when-ready` plan). One that only lists `uncovered` reaches you with the other reports once no member is working, unless its sender stopped at its context ceiling. While others work, a `FINDING` nobody depends on waits up to two minutes for the rest of its batch, and any `READY` with `ask:false` waits while a candidate's checks run;
  - `spawn` (`unstarted` runnable members with a brief when `wake_on_ready=off`, once some member has been started: before that you are waiting for the user and nothing wakes you; under `auto_spawn=on` not for one the hooks started), `member` (non-completed or hand-back turn ends, or `wake_on_turn_end=on`), `pause` (budget, milestone budget, rework or dispute), `milestone` (boundary pause when `milestone_compact=off` or compaction fails, milestone start, or final milestone acceptance), `approval` (candidate accepted or refused, a commit or close owed, or the engine closed under `close=preapproved`), and `idle` (once, after two quiet polls with no member working, nothing running or owed, and nothing ready to accept). A run that landed and waits only for a follow-up, and a read-only one whose members have all reported with nothing left owed, get no `idle` wake;
  - never what the engine handled: a fail whose findings all belong to the workers it rejects, none of them `missed`, with a milestone started, goes to those workers; a detached check the board routed goes to its owner; a `READY` that leaves scope uncovered goes to the member registered in the writer's place when that one can take a turn and the `READY` addressed it. A run with `wake_on_ready=on` is woken on every `READY` all the same.
- **Landing and closing by policy:** under `accept=user`, tell the user to type `/swarm-approve accept` once a candidate passes. Under `accept=preapproved` in a shared checkout, the `approval` wake asks only for the commit message (`VERIFY commit <candidate> -m "<message>"`); in isolated mode it lands (and closes if `close=preapproved`). Under `close=user` (a new run's default), `BOARD close` is refused: report what is done and leave the run open for follow-ups; the user ends it with `/swarm-approve close`.

## Model limits

- The advisor runs on Opus by default. For a highly complex issue that needs Fable reasoning, set `BOARD limit advisor=fable` if Fable 5.2 is available and the user's limits permit it. Record `advisor=off` when the user disables it.
- For "no higher than Sonnet", record `opus=none fable=none` and select Sonnet 5.6 or Haiku for each role; for "only Sonnet 5.6", also set `haiku=none` and register every member with the exact `model=claude-sonnet-5-6`. A host-offered Sonnet 5.6 advisor serves the Haiku members of a run under the first; otherwise continue without one.
- A member goes without an advisor when its model's family is the advisor's or above, or it is registered `size=s` or `effort=low`. Any other may call it once a turn; a further call is refused and pauses nobody.
- `BOARD limit advisor_calls=<n>` caps the advisor calls of each member, when the user asks for it. Set it before the members start: a member's requests carry the cap it started with, for each of its turns. One that passes the limit over several turns is paused alone; raise or clear the limit, then `BOARD resume <name>`. An advisor on the member's own model counts over turns only when the hooks can measure its tokens apart; otherwise only the cap holds it, per request.
- Record the user's effort ceiling with `max_effort=<level>`; set an exact effort they name on every registration too.
- These rules cover investigators, architects, verifiers and replacements. An older run paused solely for an advisor conflict: resume the board and launch its members under the existing limits.

## What goes wrong

| Symptom | Cause | Fix |
| --- | --- | --- |
| Two members report conflicting edits | A path had two writers | Give the path to one; the other asks on the board |
| Pieces pass alone, the candidate fails | A seam was never agreed | State the contract on the board, mention both owners, prepare a fresh candidate after their new `READY` |
| A member waits forever | It depends on a member that never reported, or the dependency is circular | `BOARD status`; ask the upstream member what blocks it; dependencies must be acyclic |
| You are reading every post and relaying it | Members are not mentioning each other | Tell them to mention the member they need; the plugin delivers mentions |
| The board fills with long reports | Reports are pasted content | Ask for paths and line numbers; full detail stays in the files |
| You started fixing something yourself | The coordinator did technical work | Stop; brief a worker. Your context is the one the run cannot afford to lose |

## Detached checks

- Name checks by class in the plan: `--check=unit:<cmd>`, `--check=hygiene:<cmd>`; a bare `--check` is integration and `--quick-check` is compile. The class is the cause on a routed failure.
- With `detached_checks=on` (the default, also for a `members.json` that names none) the board runs the checks after `prepare`, outside any model turn. A held verifier (`after_checks=1`, or any verifier under the policy) starts on green only.
- With `gate=on` (`init ... gate=on` or `BOARD limit gate=on|off`; default `off`) and `isolated` `--when-ready --gate=[compile:|hygiene:]CMD`, each worker's READY commit is gated before the planned candidate is prepared. `gate_slots` is how many run at once, `1`–`16` or `auto` (one per four CPUs); the rest wait in order. A gate failure wakes only that worker; timeouts, infrastructure errors, and hand-run `prepare` calls without `--when-ready` are not held.
- A `check` wake: the checks are green or ended in a state needing you. Green: start the verifier. `route` wake: a red check with no single owner; assign it. Timeout or infrastructure: `BOARD checks` runs them again.
- A `route` with `owner-stopped`: the one owner hit its context cap; `replace` it and give the fix to the successor.
- A red check is classified by exit code alone: 126, 127 and a failed spawn are infrastructure (unless, in a shared run, the starting commit ran that command and the candidate deleted or renamed the file it runs, or took its executable bit: then it is a code failure); any other non-zero exit is a code failure, a missing module or other environment fault included. With `--when-ready`, every planned check also runs once on the starting commit before the team starts (a quick check in full, the others for 45 seconds between them), so one that cannot run at all is a `START CHECK FAILS` line at dispatch; when a routed log shows an environment error, settle it yourself, then run `BOARD checks` again where the failure came to you, or tell the worker the board sent back to report READY again (`checks` is refused once a worker was sent back).
- `detached_checks=off`: the verifier runs `verify.py test` as before.
