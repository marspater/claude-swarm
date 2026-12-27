# claude-swarm

The plugin lives in `plugins/swarm`; run everything below from there. This file holds only what every change needs. The detailed notes on the engine, guards, pane and tests load when the user types `/swarm-internals`; before a change to one of those, suggest it if it was not typed.

## Checks
- `python3 -B tests/check.py` runs the checks the uncommitted changes need. It must pass before a commit. `--list` shows the selection, `--base origin/main` covers a branch.
- `python3 -B tests/check.py --all` must pass before a version bump.
- A passing host test is not proof of what Claude Code does: check a change to what the model is offered (agents, skills, tools) in a real session.

## Rules
- **Nothing of Swarm is offered before the user types `/swarm:swarm`**: no agent, skill, tool, menu entry or shortcut. `invoke` and `dismiss` in `hooks/register.tsx` are the only switch, and it opens also for a conversation that drives a run. A skill the model may invoke is listed in every session, so a member's method goes in its file in `agents/`, never in a skill.
- The engine and the hooks decide on roster fields, post numbers, ids, digests and exit codes, never on what a post's prose seems to say.
- Guards fail closed: prefer over-refusing to misreading. A `tool.before` handler that throws lets the call through, so a guard catches its own errors and denies.
- A regex, parser rule, policy or default that Python and TypeScript share changes on both sides, with a vector in `tests/parity.json`. Append to that file as text, never with `json.dump`.
- Python runs on 3.8 to 3.15: no newer syntax or library call.
- A new regression test must fail with its fix reverted. Revert in a scratch copy, never with `git stash` in this checkout: another session may be editing it.

## Working here
- Claude Code loads the plugin from this folder. An edit reaches a session at its next start or `/reload-plugins`. When your own Bash calls are refused for no reason after one, suspect uncommitted edits in `hooks/guard/` or `command.ts` first.
- Never run a swarm in this checkout: the commit after `accept` would take every uncommitted change.
- Never run `git config user.name` or `user.email` here, a throwaway `git worktree` included: worktrees share one config, so it renames the author of every session's commits. For a probe use `git -c user.name=Test -c user.email=test@example.com …`, or a clone.

## Shipping
- Two commits on a branch that reaches `main` by pull request: the fixes, then `Swarm plugin X.Y.Z` bumping `.claude-plugin/plugin.json`; once merged, `claude plugin update swarm@swarm-local`.
