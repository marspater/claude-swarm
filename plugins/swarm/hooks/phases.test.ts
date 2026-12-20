import { expect, test } from 'claude-code/testing'

import { PHASES, takePhases, untoldAfter, type Phase, type PhaseReferences, type PhaseSignal } from './phases'

// Phase 3b of the context-bounds plan: the reference of each later phase rides the wake that opens it, once. A phase was
// marked told only when the host's receipt came back, so a poll that began in that window carried the same reference
// again (up to three wakes leave one poll), and nothing told it after a compaction had summarized the text away.
const signal = (fields: Partial<PhaseSignal> = {}): PhaseSignal => ({ items: [], posts: [], closed: false, ...fields })
const refs: PhaseReferences = {
  verification: '# Verification and the candidate\n\nPrepare one candidate, once.',
  rework: '# Rework and disputes',
}
const CHECKS = {
  candidate: 'ab12cd', token: 'a'.repeat(32), state: 'running' as const, queued: 1, started: 1, finished: null, reason: null, class: null, tries: 0,
}

test('a wake marks its phase told as it is handed over, so the next wake of the poll carries nothing', () => {
  const opening = signal({ checks: CHECKS })
  const first = takePhases(opening, new Set<Phase>(), refs)
  expect(first.inlining.opened).toEqual(['verification'])
  expect(first.inlining.text).toContain('# Verification and the candidate')
  expect([...first.told]).toEqual(['verification'])
  // The second wake of the same poll reads the marks the first left: one phase, one copy of its text.
  const second = takePhases(opening, first.told, refs).inlining
  expect(second.text).toBe('')
  expect(second.opened).toEqual([])
})

test('a poll that begins before a receipt returns carries no phase an earlier poll already sent', () => {
  // What the bug took: the marks moved only on the receipt, so this second poll read the phase as still owed.
  const opening = signal({ checks: CHECKS })
  const first = takePhases(opening, new Set<Phase>(), refs)
  const secondPoll = takePhases(opening, first.told, refs)
  expect(secondPoll.inlining.text).toBe('')
  expect([...secondPoll.told]).toEqual(['verification'])
})

test('a wake the host dropped gives back only the phases it carried', () => {
  const opening = signal({ checks: CHECKS })
  const take = takePhases(opening, new Set<Phase>(['milestones']), refs)
  const dropped = untoldAfter(take.told, take.inlining.opened)
  expect([...dropped]).toEqual(['milestones'])
  // Owed again, and only it: the next wake of that phase carries it while the phase another wake delivered stays told.
  expect(takePhases(opening, dropped, refs).inlining.opened).toEqual(['verification'])
  // A drop that carried nothing changes no set, so a poll shares the one it read.
  const same = new Set<Phase>(['verification'])
  expect(untoldAfter(same, [])).toBe(same)
})

test('a phase whose reference could not be read is taken as owed, so a later load that read it still sends it', () => {
  const take = takePhases(signal({ items: [{ kind: 'rework', member: 'parser', seq: 1, text: '' }] }), new Set<Phase>(), {})
  expect(take.inlining.text).toBe('')
  expect(take.inlining.opened).toEqual([])
  expect(take.told.size).toBe(0)
})

test('the five phases a run reaches are the five reference files the manual names', () => {
  expect([...PHASES]).toEqual(['verification', 'rework', 'milestones', 'finishing', 'investigations'])
})
