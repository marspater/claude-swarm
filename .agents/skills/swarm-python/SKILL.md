---
name: swarm-python
description: Use when editing or reviewing Swarm's Python board, verifier, persisted state, dispatch, locks or engine tests.
---

# Swarm Python

Work in `plugins/swarm`. Read the relevant gotchas in root `CLAUDE.md`.

1. Trace the CLI action to the owning transition in `skills/swarm/scripts/board.py` or `verify.py`. Read the nearest regression in `tests/test_board.py` or `tests/test_verify.py`. Preserve the existing late import from board to verifier.
2. For state changes, trace the write under its lock, what a second process observes, and how a retry of the same request behaves. Check existing persisted records with omitted fields and the partial-failure path. Keep decisions based on stored fields, digests, and exit status.
3. Test ordinary actions with the existing engine test fixture. Use real subprocesses when testing concurrent commands or process lifecycle. Keep scratch Git data under the test fixture.
4. Run `python3 -B tests/check.py`. Use `--only py` while iterating and run the complete affected check set before handoff. Follow the regression verification in `CLAUDE.md`.
5. When changing a shared rule, compare the TypeScript implementation and extend `tests/parity.json` in place. Validate the JSON before running the affected checks.
