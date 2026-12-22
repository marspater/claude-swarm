// @ts-nocheck: bun's own module types are not installed here; tsc checks the hooks, not this test-only file.
// `bun test hooks/units.test.ts hooks/graph.test.tsx` runs the pure tests without the claude CLI: bunfig.toml
// preloads this, and 'claude-code/testing' is served from bun:test. Under the claude binary, which brings the real
// kit and its `$`, nothing is replaced.
import { plugin } from 'bun'

if (/(?:^|[\\/])bun(?:\.exe)?$/.test(process.execPath)) {
  const { expect, test: bunTest } = await import('bun:test')
  // The kit's `test(name, { timeoutMs }, body)` gives one test its own time limit; bun takes that as a third argument.
  const test = (name, ...rest) => rest.length === 2 ? bunTest(name, rest[1], rest[0].timeoutMs) : bunTest(name, rest[0])
  plugin({
    name: 'claude-code/testing from bun:test',
    setup(build) {
      build.module('claude-code/testing', () => ({ exports: { expect, test }, loader: 'object' }))
    },
  })
}
