import { expect, test } from 'claude-code/testing'

import { noteHookPost, reportedPointer, type TurnEnd } from './handback'
import type { Post } from '../types'

// The pointer a member's closing words get when it posted to the board first. The short form (no file named) sent a
// coordinator to read nothing and named no correction: seen 2026-12-19, a READY of 11 reproduced findings followed by
// "Correction: 10 reproduced, 1 refuted." A post only holds the report whole when these hooks wrote it, and the board's
// `handback` field is on a member's own `post --handback` too, so the hooks keep their own record of what they wrote.
const kept = (dir: string) => `${dir}/handbacks/parser-2.md`
const end = (dir: string, posts: Post[]): TurnEnd =>
  ({ dir, owner: 1, from: 'a1', name: 'parser', member: { last_read_seq: 0 }, posts, readsOnly: false, turn: 1 })
const post = (fields: Partial<Post> = {}): Post =>
  ({ seq: 2, agent: 'parser', to: ['coordinator'], text: 'READY done', time: '', ...fields })

test('a member’s own hand-back post is no proof the report is on the board: its closing words stay named', () => {
  const one = post({ handback: true })
  const notice = reportedPointer(end('/member-handback', [one]), 2, kept('/member-handback'))
  expect(notice).toContain("Read it there with the board's show action")
  expect(notice).toContain(kept('/member-handback'))
})

test('a post these hooks wrote holds the report whole, so the file is not named', () => {
  noteHookPost('/hook-post', 2)
  const notice = reportedPointer(end('/hook-post', [post({ handback: true })]), 2, kept('/hook-post'))
  expect(notice).toBe("@parser reported on the board in post #2. Read it there with the board's show action.")
})

test('a seq the hooks never posted keeps the pointer, and one run’s record says nothing of another’s', () => {
  noteHookPost('/run-a', 2)
  const other = reportedPointer(end('/run-b', [post({ handback: true })]), 2, kept('/run-b'))
  expect(other).toContain(kept('/run-b'))
  // The hooks' own record is the proof, so a tail page that does not hold the post it wrote still names no file.
  expect(reportedPointer(end('/run-a', []), 2, kept('/run-a')))
    .toBe("@parser reported on the board in post #2. Read it there with the board's show action.")
})
