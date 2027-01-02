# Read-only investigations

The audit shape: members read and reason, nothing is written, and you are the one who decides a finding stands.

## Setup

Start with one or two read-only members, not one per directory, and split a sweep so no member needs 200k tokens: one member per sub-system or a few files, never a whole source tree. In every sweep brief, list which peer owns each neighbouring area, so members mention that peer directly. Register a specialist with `profile=investigator writes=0` and keep its board role `worker` so its reports and dependencies count toward readiness. Give each one a narrow question and the evidence it may use, and have the members cross-check evidence and report `READY` instead of adding a verifier. An investigator's `paths=` name the files it has to read; its question stays in `owns=`. The board refuses more than three quarters of its context stop, about 150,000 tokens. Give a file too big for one to several members, each with `paths=<file> lines=<from>-<to>`. The member that writes the audit's report is a worker on Opus with `writes=0 model=opus`: it has a shell, which no investigator or architect has. Before it lists a finding as something to fix first, it runs the check that finding names, and says what came out.

Budget what each member reads. `orchestrating.md` has the raw-bytes sizing rule, and a diff or log handed over whole is the usual reason a read takes a member past its ceiling: tool output carries line numbers and costs more per byte than source. Brief a sweep to start from a search or a saved diff, then read the ranges it needs together in one message.

## Findings

A `FINDING` post needs `confirm` before its dependents run. Findings nobody waits on reach you together once the last member stops: review them in one turn, ask your open cross-questions on the board before you confirm, and send the `confirm` calls in one message.

- Read the full post and compare its evidence with the investigator's brief. When it meets the completion criteria, `BOARD confirm NAME SEQ` for that exact post.
- What the report left in `uncovered` stays open after `confirm`: attention lists it as `uncovered`, and the closeout says what became of each item. Settle each by its number, with the confirm or by the same command later: `BOARD confirm NAME SEQ assign=1,3:<member> 'accept=2:<reason>'` (tool field `options`). `assign` gives it to an active member, which you then brief with the report's number in `re` (`--re=SEQ`): a goal waits for the report after that brief; `accept` records that it stays uncovered and why.
- A writer's own `READY` that names something in `uncovered` is settled by the same command, on its `READY`'s number: attention lists it as `uncovered`, and no candidate is prepared until each part is given to a member (who then reports after your brief) or accepted. A part of a writer's that you accept is work undone: the candidate goes ahead without it and its goal stays open, so accept only what the user agreed to leave. The writer finishing it and reporting again with `uncovered: []` settles it too, and so does `replace`, which gives its successor all of it: no `confirm` then.
- If essential evidence is missing, ask for it on the board and keep the assignment pending.
- Do not re-read the repository to check a citation: what you read is read again at every wake, and the hooks refuse a third repository lookup in one turn. If a citation is not enough to judge, ask its author, or have an explorer fetch the lines.
- An Opus investigator that cannot settle the question, whose finding fails your review twice or that says the reasoning is beyond it, escalates with `BOARD replace <old> <new> model=fable effort=medium`; its start takes the model from the roster, and the effort `member` printed goes on the Agent call. The board refuses an investigator on Fable any other way.
- `confirm` with a member that has a shell hands the finding on to it: that is no claim that you verified it.

## Ceilings

A read-only member's tools stop at 200k tokens, and its report is then partial: its `uncovered` field names what it did not reach. Attention lists it as `heavy`: use its report, and `replace` it for more work on its piece.

## What not to read

The finding posts and the briefs, not the source. A member's closing words are in the post whose number you were given; a `<run>/handbacks/<member>-<seq>.md` the notice named is worth opening only when that post leaves something open.
