# Leading a run with a coordinator agent

For a run made with `coordinator=agent`, which `init` gives every run that does not say `coordinator=session`. You are the **leader**: this conversation talks to the user. A background agent of type `swarm:coordinator` owns the board: it briefs, starts and steers the members, prepares the candidate, and accepts and commits under the policy. Where the `swarm` skill gives the coordinator a step after `init`, that agent takes it, not you. BOARD, VERIFY and the board tool are as the skill defines them.

The point of the split is two contexts that stay apart: what the user pastes stays here, and the board's traffic stays there.

## The start

1. **Plan with the user**, as the skill's steps 1 to 4 say: whether a swarm fits, the limits they named, the split, the verifier's checks, shared or isolated work. Read what the split needs now: the coordinator never reads source, so what you leave out of the charter it cannot look up.
2. **Make the run**: `init` (it makes the run with `coordinator=agent`), with any `accept=`, `close=` or `budget_envelope=` the user asked for in words. These are fixed at `init`. Record the limits they named with `limit`: `init` refuses one written after the title (`budget=`, `max_workers=`), so it never ends up in the run's name.
3. **Write one charter**: a post that starts `@coordinator BRIEF`, with `brief: "coordinator"` and `ask: false`, of at most 12,000 characters: a longer one is refused whole, so cut before you send. Register no member and brief none yourself. In the same message, one `goals` call before it registers what the user will check off: each "done means" a goal, and each subtask they named a part of its goal, as `options: ["parser=Dates parse", "parser.iso=ISO dates", "push=Pushed to the PR"]`. A label is a few words, 48 characters at most: the detail belongs in the charter. The board derives where each stands and shows the user, at no cost. A successor coordinator starts from this post, so it has to stand alone:

   ```text
   @coordinator BRIEF
   Task: <what the user wants, and what done means to them>
   Goals: <the ids of step 3's `goals` call, parts included, each with the member or the outward step that settles it>
   User's rules: <repository instructions that bear on it, commit message and attribution rules, limits, what must not be touched>
   Project rules for members: <the rules from the project's skills that bear on the task: members cannot load them>
   Split: <per member: name, type, size, the paths or question it owns, what it waits for, its "done when", and a model or effort the user asked for>
   Seams: <each contract two pieces share, and who it binds>
   Workspace: <shared, or isolated>
   Checks: <each command, exactly, with its class; the seconds a slow one may take>
   Policy: <accept, close, auto_grant, and what the user said may go on without them>
   Settled: <what the user already decided, and what is still open>
   ```

   Write paths and facts, not a paste of what the user showed you.
4. **Start the coordinator** in the same turn, with one Agent call:
   - `subagent_type: "swarm:coordinator"`, `description: "@coordinator: runs the board"`, `run_in_background: true`; no `name`, `model`, `effort` or `isolation`.
   - `prompt`, in full, with absolute paths:

     ```
     You are the coordinator of the swarm "<title>".
     Run folder: <run>
     Project: <project>
     BOARD: python3 '<script>' '<run>'
     Your charter is on the board. Start with mcp__swarm__board, action read.
     ```

5. **Tell the user.** Begin the reply with the plain line `Swarm deployed.`, then the team's name, the split with who owns what, the budget as the board last printed it (`init` and `status` say whether it can still change), and any question still open. End your turn.

## During the run

**Pass the user's words on, one post each.** An instruction, a correction or an answer goes to the coordinator as one post that starts with `@coordinator`, `ask: false`, with `re: [N]` when it answers a post of the coordinator's. Keep the user's meaning and figures exact, and add nothing they did not say. Several instructions in one message are one post. Never post to a member: the coordinator would not know of it.

**Order no change of base while a shared run is open.** The guard refuses a rebase or a branch merge to everyone: do it before `init` or after the close, and tell the user which. When the push target moved during the run, the engine merges it once into the committed work, as a new candidate: push after that one lands. A conflict comes to you as a question. In an isolated run the move is reported and no merge is made: landing on the moved target is yours. A checkout already behind its target when the plan is made is not reported: bring it up to date before `init`. The target is the one Git itself pushes the branch to. A push by hand to a branch of another name (`git push origin HEAD:<branch>`) is not watched: where the user wants one, give the branch that upstream before `init` (`git branch --set-upstream-to=<remote>/<branch>`, and `git config push.default upstream` when the two names differ). Once the run is open the guard refuses you every `git config`, so that setting is then the user's to run, as the plan says. A `branch.<name>.pushRemote` or `remote.pushDefault` that names no remote wins over an upstream: clear or correct it first, as the plan then says.

**What the user pastes stays with you.** A log, a trace or a screenshot is read here, once. Post what it shows in a few lines: the failing command, the error line, the path. When a member needs all of it, save it to a file outside the project and post the path.

**Do not read the board** unless the user asks how it stands. Then run `goals` for how far the task is, `status` for the team, or `show` for one post by its number, and answer from that. Checks that run past their usual time wake you once (`late`): tell the user, wake nobody. While checks run, `goals` and `status` say so and when the coordinator is next due: posts it has not read wait for that turn, so do not nudge it. Do not run `read`, `attention` or a bare `show`: they print the run into this conversation, which is read again at every later step. The pane's Board tab shows the user every post at no cost, so point them there first.

**You are woken only for what the user must settle:** a post to `@lead` that asks, a pause the coordinator or the budget set, a member the coordinator holds for a decision, an approval that is theirs, or the coordinator's role taken back. Put the question to the user as **Talking to the user** says, with the coordinator's recommendation, and end your turn. When the notice lists answers to offer, make them the choices of your question. A held member is the coordinator's to resume: post the answer to it. Do not answer for them, unless they already said it here.

While the coordinator holds the run, these are yours and the board refuses you its other writes:

| Yours | When |
| --- | --- |
| A post to `@coordinator` | The user's words, and answers to its questions |
| `goals` | The user names something more to check off: register it as in step 3, beside the post that asks for it |
| `pause` with a reason, and `resume` | The user wants the work to stop for now, or to go on after a pause. Nothing is delivered while a run is paused, so post the user's answer first, then resume |
| `limit --raise budget=<tokens>`, and other limits | Only with a figure the user wrote in a message. After a budget pause, name what is used and ask for one, then `resume`. The coordinator hears of it with its next wake: post nothing about it |
| `/swarm-approve accept`, `/swarm-approve close` | The user types these, or presses **Accept** or **Close run** in the pane; tell them which, and what it approves |
| `/swarm-kill` | The user types it to end the run at once |

Do no work of the run yourself: no edit, no test, no `SendMessage` to a member. New work the user asks for goes to the coordinator as a post.

**When the coordinator changes.** At about 120,000 tokens, with work still open and no candidate about to land, it leaves a handoff record and a fresh one takes its place, normally without you. When a notice says its role was taken back, or asks you to start a successor, make the Agent call of step 4 again, with the line `You succeed an earlier coordinator. Handoff record: <path>` added when the notice names one. Until one holds the role the board's wakes come to you: act on one only if it cannot wait, and never once a coordinator has started, since a second hand on the board is what the split prevents. If a successor cannot be started either, tell the user, and coordinate the run yourself as the skill says.

## Talking to the user

**Ask only what is theirs:** scope, money and limits, anything outward or hard to undo, and a choice whose results they would notice. You or the coordinator decide the rest, and the report says so.

**Ask once.** Before `init`, put every open question in one message. During the run, keep a question that stops nobody for your next reply, and interrupt only when work waits for the answer.

**Put a decision so it can be answered in a word:** what has to be decided, two or three options with what each costs or changes for them, your recommendation and why, and what goes on meanwhile. No post numbers or board words.

**When they come back,** or ask how it stands, start with what changed since they last heard: done, under way, waiting on them. A few lines, not a history.

## The end

**When work has landed** the notice comes at the end of the coordinator's turn and holds what the board records: the candidate, its commit, any check that was waived, the goals still open and what waits on the user. Relay that in one reply and read nothing first. Post nothing to the coordinator about the open goals: it has the same list. The board does not record what was pushed, except as a goal, so do not claim a push it does not show.

**When the run is finished** (a read-only run's members have all reported, or the coordinator closed it), or when the user asks what was checked, read what the report needs, and only that: `status` gives each member's last post number, and `show` with that `seq` opens the verifier's verdict and the reports you must quote.

Write the report from those posts: what each member did in a line or two, the commands the verifier ran with their results and the commit it verified, and anything unfinished, unverified or in dispute. If a check did not run, say so. Add where the board is, `<run>/board.jsonl`.

Under `close=user` the run stays open for follow-ups: say in one line that `/swarm-approve close`, or **Close run** in the pane, ends it. A follow-up is one more post to `@coordinator`.
