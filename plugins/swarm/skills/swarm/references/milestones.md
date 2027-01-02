# Milestones and budgets

A run is one or more milestones, in creation order. Everything you can spend is bounded, and the board and the hooks hold you to it.

## Creating and starting

`BOARD milestone <name> scope='<text>' [budget=<tokens>] [accept=user|coordinator|preapproved]` creates one. `scope=` is required on create, `budget=0` or empty clears a budget, and `accept=` only narrows the run's policy. `BOARD milestone --next` starts the next one at a boundary and lifts `milestone-boundary`. Never run `milestone --next` while Swarm is compacting this conversation: the hooks refuse it.

## At a boundary

Landing an earlier milestone pauses at `milestone-boundary` rather than finishing the run. With `milestone_compact=off`, or as an agent that coordinates (no agent's conversation is compacted), run `BOARD milestone --next` yourself. With `milestone_compact=on` (off in a new run) in the conversation that coordinates, end your turn instead: the hooks compact this conversation to the handover record, run `--next` themselves, and wake you with a `milestone` wake, and they refuse a `--next` of yours until then. Run it yourself only after a `milestone` wake says the compaction or the `--next` failed. Then start the members it lists, checking `BOARD plan` or `BOARD status` for their profiles, models and effort.

A run with no milestone left finishes (`finishing.md`). A run with no milestones at all keeps its team and continues from the board.

## Resuming a run

1. Locate it: `<RUN>` if given (a run name resolves under `<project>/.swarm/`), otherwise `<project>/.swarm/current`.
2. Run `BOARD read coordinator` first: that binds this session, and a takeover is allowed only from a conversation where the user typed `/swarm:swarm resume`, and only while the run waits at a boundary or rests with its last candidate landed and nothing posted since.
3. At a boundary read the newest `<run>/handovers/coordinator-*.json` (also named in the `accepted` post) for the landed revision, the remaining scope, the open findings and the next check. A resting run has no such record: read `BOARD read coordinator`, `BOARD status` and the `accepted` post instead.
4. Start the next milestone as above. A resting run records none. A run that planned no milestones keeps its team: continue with it, and register a member only for an area no active member owns. In a run whose milestones landed, the workers of each are on call: `BOARD who <file>` names the one that handled a file, and `post --brief=<name> --ask` gives it the follow-up. Register a member, briefed from the handover record, only where that one's context is spent. A post addressed only to retired members is refused, so check `BOARD plan` before you address a follow-up.

## Budget

A new run holds 3,000,000 tokens, fixed when the first member starts: the board allocates it across each member's type, effort and `size=`, your share, and a reserve. A member is stopped alone at 1.5 times its share. A raise needs `--raise` and a figure the user wrote in a message: ask them for one, and name what is used and what the plan estimates. `BOARD status` prints what the registered team is expected to spend, and says so when that is more than the budget. A cut needs no flag, and a milestone budget raised after it started takes `--raise` and the user's figure too. At 80% of the budget every member is told to post what it has, and you are told too: decide then what the rest is worth. A member that spends its own budget is paused alone while the others keep running: ask before you raise it with `BOARD member <name> budget=+<tokens>`, then `BOARD resume <name>`.

`context_cap=<tokens|off>` stops a non-verifier at that context instead of a writer's default 200k (`off`: writers have no stop), requires `handover=on`, and is set only on the user's word. Its report is then partial and its `uncovered` field names what a successor takes.

## What not to read

The handover record and the posts since it, not the board from its first post and not the source. The record holds the landed revision, the remaining scope and the next check; that is what a compaction keeps in its place.
