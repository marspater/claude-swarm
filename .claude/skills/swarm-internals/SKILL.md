---
name: swarm-internals
description: Use when developing the Swarm plugin and you need the detailed notes for one area.
argument-hint: "[testing|guards|pane|engine|verify]"
disable-model-invocation: true
---

# Swarm internals

Edge cases and contracts of the Swarm plugin, each learned from a failure. Area asked for: $ARGUMENTS

Read only the file or files for the code you are about to change, from `${CLAUDE_SKILL_DIR}/references/`. With no area given, choose by the task. Search a file by function or field name before you read it whole.

| File | Read it before you change |
| --- | --- |
| `testing.md` | `tests/`, `hooks/*.test.ts(x)`, the fixtures, `check.py`, CI |
| `guards.md` | `guard.ts` and its modules in `hooks/guard/`, `command.ts`: what a tool call or a shell line may do |
| `pane.md` | `register.tsx`, `view.tsx`, `text.ts`: atoms, the pane, notices, wakes, binding a run |
| `engine.md` | `board.py`: roster fields, policy, milestones, budgets, handovers, closing (with the file map) |
| `verify.md` | `verify.py`: candidates, locks, detached checks, gates, start measurements, symlinks |

Add a new note to the file of its area, never to `CLAUDE.md`, which every session in this repository loads.
