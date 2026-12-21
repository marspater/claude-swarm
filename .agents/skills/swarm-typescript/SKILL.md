---
name: swarm-typescript
description: Use when editing or reviewing Swarm TypeScript hooks, TSX panes, command guards or the Claude Code host integration.
---

# Swarm TypeScript

Work in `plugins/swarm`. Read the relevant gotchas in root `CLAUDE.md`.

1. Locate the entry point in `hooks/register.tsx` and the owning helper under `hooks/`. Keep policy and parsing in pure helpers. For guards, verify denial on a malformed or failed input and preserve the host's denial response.
2. Keep host atom IDs at their actual `read` and `update` call sites. For async pane work, follow the existing request-generation check after each await and within the state update.
3. Use the existing pure test files for helper or graph behavior and `hooks/register.test.tsx` for host behavior. In host tests use the `toolCall` helper and reuse the fixture that owns each registered handler.
4. Run `python3 -B tests/check.py` from the plugin directory. Use `--only ts` while iterating and run the complete affected check set before handoff. If local declarations differ from the installed host, use `claude plugin validate .` as the host compatibility check and inspect its TypeScript diagnostics.
5. When changing a rule mirrored in Python, update both implementations and append a vector to `tests/parity.json` using the existing format. Verify both sides.
