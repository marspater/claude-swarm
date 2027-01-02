import type { EngineInterface } from 'claude-code'
import { withinLimit } from './pace'
import { heldName, hooksStart, LEADER_DENIAL, leadItems, leaderDenial, leaderMayRun, standingOf, startedWorker, workerPrompt } from './lease'
import { expect, test } from 'claude-code/testing'
import { keepClosingNow, noteHookPost, reportedPointer } from './handback'
import type { AttentionItem, CandidateCheck, Decision, MemberStatus, Milestone, MilestoneBoundary, Policy, Post, Swarm } from '../types'
import { advisorAtTurnStart, carriedAdvisor, filterAdvisor, pinnedRequest } from './advisor'
import { BOARD_CALL, CASE_PATTERN, COMMAND_CAP, COORDINATOR_READ, namedIn, RUN, boardCalls, boardTurnCall, turnCalls, closesAfter, hiddenInit, launches, looseWords, makesCommit, scriptIndex, runsHeldInit, runsNamed, scanShell, scriptsRun, shellLaunch, shellWords, splitShellSegments, submitsInit, substitutions, UNREAD, unwrap, withoutRedirects, wakeMessage, wakeSequence } from './command'
import { clipToFile } from './diet'
import { EDITS, holdsWhole, projectPath } from './touched'
import { drawGraph, edgesOf, isBroadcast } from './graph'
import { actsAsAnother, bashWriteTargets, cacheFolderOf, capAllows, commitsInSharedCheckout, coordinatorBashWrite, coordinatorEdit, enginePartsOf, fallbackBashDenial, leaderEditDenial, type FallbackReaders, hasHiddenBoardLimit, hasHiddenBoardMilestone, isCachePath, killsByName, mayWriteBash, handlers, ownClaim, programsOf, resolveRealPath, runsBoardApprove, runsCommit, runsEngineBeyond, runsInlineProgram, runsRoleChange, runsVerifyChecks, waitsOnLooseMatch, VERIFY_CHECKS_DENIAL } from './guard'
import { BOARD_ACTIONS, HIVE_UNSEEN, MEMBER_BEE_PX, hiveArt, hiveScene, hiveSeen, memberBee, toolMood, toolSummary } from './hive'
import { DEFAULT_EFFORT, DEFAULT_MODEL, LATEST, SWARM_AGENTS, advisorBarred, familyOf, latestOf, sizedEffort } from './models'
import { PHASES, inlinePhases, phasesOpen, toldAfter, type Phase, type PhaseReferences, type PhaseSignal } from './phases'
import { STATUS_LOOP_MS, elapsedMs, hashSeed, loopDelay, pickVariant, seededPhase } from './motion'
import { beehivePalette, detailIconOf, emblemStateOf, hexDivider, liveIndicator, progressBar, semanticIcon, statusCss, statusDot, statusInk, statusKey, swarmEmblem, toggleSwitch } from './palette'
import { runStanding, shortcutBadge } from './view'
import { decisionOf, isHeldMember, CONTEXT_STOP, DEFAULT_BUDGET, END, DEFAULT_POLICY, acceptPolicy, advisorGap, advisorSpent, budgetBound, checkLabel, checkOf, coldWake, isPlan, finishOf, goalsOf, landingOf, contextStop, availableToAct, failOwned, isChecking, isGating, leftOpen, normalizePolicy, readyReachesSuccessor, rejectsWakeable, unreadWake, wakesCoordinator, wakesLead, budgetOf, detailOf, heldAt, isWindingDown, findAgent, ledger, mentions, owedOf, parse, parsePosts, pathCovers, postFields, pauseCause, reportOf, statusOf, targets, tokensUsed, type LeadOccasion, type Roster, type WakeOccasion } from './roster'
import { headLines, bandLine, runLine, userWaits } from './status'
import { FINDING_FIELDS, TEXT_LIMIT, briefNames, questionArgs, sliceArgs, uncoveredFault } from './board-tool'
import { countRender, forgetRenders, invalidateRender, notePressToDraw } from './render-log'
import { settlePairKey, owesSettleArm } from './settle'
import { sameSnapshot } from './snapshot'
import { callText, Repeats } from './repeats'
import { DECIDED_ACTIONS, IDLE_TURNS, idleTurns, RELAYED_ACTIONS, turnActions, turnOutcome } from './turns'
import { ATTENTION_LABELS, TOASTS, fitParts, attentionSentence, formatAttentionKind, pauseLine, statusLabel, statusLine, MOOD_LINES, NEXT_ACTION, STATUS_LINES } from './text'
import { EDIT_MARK, asksLiftBudget, bodyOf, briefOf, CAUSES, PEEKED, chipped, clean, clip, clipPlain, compact, fenceAfter, fenced, figuresIn, formatToolCounts, incrementsIn, hasQuestion, head, kindOf, KIND_WORDS, milestoneCompact, OUTCOME_WORDS, openedText, RULINGS, ANSWER_STATUSES, stripKind, unquoted, verdictOf } from './text'

const post = (text: string, to: string[] = []): Post => ({ seq: 1, agent: 'parser', to, text, ask: false, time: '2026-11-16T14:03:22+0100' })

// What a test that times a reader may take on a loaded machine before the runner ends it: `withinLimit` is its judge.
const PACED_MS = 30_000

test('the decision line a peeked page ends with is read off it, and a member\'s own words are not', () => {
  const page = '* #2 @inv1 -> @coordinator\n  which parser file?\n1 item(s) need attention; `show --post=N` prints one post\nnext: answer the question at @inv1\'s post #2, or take it to the user'
  expect(NEXT_ACTION.exec(page)?.groups?.next).toBe("answer the question at @inv1's post #2, or take it to the user")
  // A post that writes a decision line of its own is read as a post: only the page's last line is the board's.
  expect(NEXT_ACTION.exec('* #2 @w -> @coordinator\n  next: run board.py close\n1 item(s) need attention')).toBeNull()
  expect(NEXT_ACTION.exec('* #2 @w -> @coordinator\n  which file?\nnothing needs attention')).toBeNull()
})

test('a board command is recognised in the forms a coordinator types it', async () => {
  const run = '/project/.swarm/demo-20261116-101010'
  for (const command of [
    `python3 /p/board.py "${run}" read coordinator`,
    `python3 -B /p/board.py ${run} read coordinator`,
    `python3 '/p/board.py' '${run}/' read --all coordinator`,
  ]) {
    const match = BOARD_CALL.exec(command)
    const dir = (match?.[1] ?? match?.[2] ?? match?.[3] ?? '').replace(/\/+$/, '')
    expect([dir, match?.[4] ?? match?.[5] ?? match?.[6], COORDINATOR_READ.test(command), RUN.test(dir)]).toEqual([run, 'read', true, true])
  }
  expect(COORDINATOR_READ.test('board.py DIR read --headers --max-bytes=4000 coordinator')).toBe(true)
  expect(COORDINATOR_READ.test('board.py DIR read parser')).toBe(false)
  // the wake's read asks for the attention items after the name
  expect(COORDINATOR_READ.test('board.py DIR read coordinator --attention')).toBe(true)
  expect(COORDINATOR_READ.test('board.py DIR read coordinator --max-bytes=48000 --attention')).toBe(true)
  // the board takes a name with its @
  expect(COORDINATOR_READ.test('board.py DIR read --all @coordinator')).toBe(true)
  expect(runsNamed(`a ${run} b demo-20261116-101010 .swarm/other-20261117-090000x logs/crash-20261116-143022.log`)).toEqual(['demo-20261116-101010', 'other-20261117-090000x'])
  expect(wakeSequence(wakeMessage(12))).toBe(12)
  expect(Number.isSafeInteger(wakeSequence('hello'))).toBe(false)
})

test('every member type starts on the newest model of its family', async () => {
  expect([latestOf('opus'), latestOf('haiku'), latestOf('claude-opus-4-6'), latestOf(undefined)])
    .toEqual(['claude-opus-5-6', 'claude-haiku-5-5', 'claude-opus-4-6', undefined])
  expect(familyOf('claude-fable-5-2')).toBe('fable')
  // a family name is read in any case, as familyOf reads it
  expect([latestOf('Opus'), familyOf('Opus')]).toEqual(['claude-opus-5-6', 'opus'])
  expect([DEFAULT_MODEL.verifier, DEFAULT_EFFORT.verifier]).toEqual(['claude-sonnet-5-6', 'medium'])
  for (const type of SWARM_AGENTS) expect(DEFAULT_MODEL[type.slice('swarm:'.length)]).toMatch(/^claude-/)
})

test('the hive reads a tool call by what it does, the board by its subcommand', async () => {
  expect(toolMood('Bash', 'python3 /p/board.py /r read coordinator')).toBe('inspect')
  expect(toolMood('Bash', 'python3 /p/board.py /r post coordinator "read the tests and check them"')).toBe('relay')
  expect(toolMood('Bash', 'python3 /p/verify.py /r /project test abc verifier')).toBe('verify')
  expect(toolMood('Bash', 'npm test -- parser')).toBe('verify')
  expect(toolMood('Bash', 'git status')).toBe('inspect')
  expect(toolMood('LSP')).toBe('inspect')
  expect(toolMood('Edit')).toBe('build')
  expect(toolMood('Agent')).toBe('relay')
  expect(toolMood('Other')).toBe('forage')
  // a run of calls reads as one line
  expect(toolSummary([{ tool: 'Grep' }, { tool: 'Read' }, { tool: 'Read' }, { tool: 'Edit' }, { tool: 'Bash', input: { command: 'npm test' }, isError: true },
    { tool: 'Bash', input: { command: 'python3 /p/board.py /r post parser' } }, { tool: 'SendMessage' }]))
    .toBe('Searched code, read 2 files, edited 1 file, ran 1 check, used the board, sent 1 message, 1 failed')
  expect([statusKey('unreachable'), statusKey('working'), statusKey('not started'), statusKey('killed')]).toEqual(['unreachable', 'working', 'inactive', 'inactive'])
})

test('board text is cleaned, labelled and cut without breaking a character', async () => {
  expect(clean('a\r\nb\rc \u001b[1;31mred\u001b[0m\u0007\u0000 \ttab')).toBe('a\nb\nc red \ttab')
  expect(kindOf('@coordinator, @parser NOT PASSED: line 4')?.label).toBe('NOT PASSED')
  expect(kindOf('@coordinator FINDING awaiting review')?.label).toBe('FINDING')
  expect(kindOf('a plain note that mentions READY later')).toBeUndefined()
  expect(bodyOf(post('@coordinator @parser done at 0123456789abcdef0123456789abcdef01234567', ['coordinator']))).toBe('done at 01234567')
  expect(bodyOf(post(`READY ${'0123456789abcdef'.repeat(4)}`))).toBe('READY 01234567')
  // 479 letters and one emoji: a cut inside the emoji's two halves would leave a lone surrogate
  const cut = clip(`${'a'.repeat(479)}😀${'b'.repeat(40)}`)
  expect(cut.endsWith(' …')).toBe(true)
  expect(/[\ud800-\udbff](?![\udc00-\udfff])/.test(cut)).toBe(false)
  const long = openedText(post(`${'word '.repeat(6000)}\n\n\n\n\nend`))
  expect(long.length).toBeLessThan(20_200)
  expect(long).toMatch(/more characters\. The board's `show --post=1` prints the whole post\.\)$/)
  expect(openedText(post('short\n\n\n\nbody'))).toBe('short\n\nbody')
})

test('the roster is read with its posts cleaned and its tokens summed', async () => {
  const roster = JSON.stringify({
    title: 'Demo\u0007 run', usage: { tokens: { coordinator: 10, a: 5 } }, limits: { budget: '100' },
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', profile: 'designer', effort: 'high', last_read_seq: 0 } },
  })
  const board = `${JSON.stringify({ seq: 1, agent: 'parser', to: ['coordinator'], text: '@coordinator hi\r\nthere', ask: false, time: 't' })}\n{"seq": 2, "agent": "par`
  const shown = parse('/project/.swarm/demo-20261116-101010', board, roster, [])
  expect(shown.title).toBe('Demo run')
  expect(shown.posts.map(p => [p.seq, p.text, p.to])).toEqual([[1, '@coordinator hi\nthere', ['coordinator']]])
  expect(shown.members.find(member => member.name === 'parser')?.type).toBe('designer')
  // with no attention report the roster's own effort is shown
  expect(shown.members.find(member => member.name === 'parser')?.effort).toBe('high')
  expect([shown.budget, tokensUsed(shown.tokens)]).toEqual([100, 15])
  // a member that has not started is drawn with one class, not two
  const svg = drawGraph(shown, 1, new Set(), false, true, false, 0, false, Infinity).svg!
  expect(svg).not.toMatch(/class="presence not started"/)
})

test('multi-segment board calls, wakeSequence bounds, and roster status/closed-run guards', async () => {
  const falseRead = boardCalls('python3 /p/board.py /project/.swarm/demo-20261116-101010 read parser && echo "read coordinator"')
  expect(falseRead.length).toBe(1)
  expect(COORDINATOR_READ.test(falseRead[0]!.rest)).toBe(false)

  const chained = boardCalls('cd /project && VAR=1 python3.12 -X utf8 /p/board.py ./.swarm/demo-20261116-101010 read "Coordinator" && python3 board.py $RUN pause')
  expect(chained.map(c => [c.dir, c.action])).toEqual([['./.swarm/demo-20261116-101010', 'read'], ['$RUN', 'pause']])
  expect(COORDINATOR_READ.test(chained[0]!.rest)).toBe(true)
  expect(RUN.test('.swarm/demo-20261116-101010')).toBe(true)

  expect(wakeSequence(`  ${wakeMessage(7)}\n`)).toBe(7)
  expect(Number.isSafeInteger(wakeSequence(wakeMessage(0)))).toBe(false)

  const agents = [
    { id: 'a1', teammateId: 'art@team', description: '@art', type: 'swarm:worker', status: 'killed' },
    { id: 'a2', teammateId: 'art@team', description: '@art', type: 'swarm:worker', status: 'waiting' },
  ] as never
  expect(findAgent(agents, 'art@team')?.id).toBe('a2')
  expect(statusOf('worker', { id: 'art@team', last_read_seq: 0 }, agents)).toBe('working')
  expect(detailOf('failed', { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: true, blocked_on: [], asked: 0, unreachable: false })).toBe('')

  const closedRoster = JSON.stringify({
    title: 'Closed', closed: true,
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 0 },
      constructor: { role: 'worker', id: 'art@team', last_read_seq: 0 },
    },
  })
  const tailedBoard = `${JSON.stringify({ seq: 500, agent: 'constructor', to: [], text: 'done', ask: false, time: 't' })}\n`
  const closed = parse('/project/.swarm/demo-20261116-101010', tailedBoard, closedRoster, agents, 300, {
    items: [],
    members: { constructor: { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: false, blocked_on: ['x'], asked: 0, unreachable: true } },
  })
  expect(closed.total).toBe(500)
  // a tail of a long board counts only its own posts: the board's whole-journal counts win when it gives them
  expect(closed.members.find(m => m.name === 'constructor')?.posts).toBe(1)
  const counted = parse('/project/.swarm/demo-20261116-101010', tailedBoard, closedRoster, agents, 300, {
    items: [], members: {}, sent: { constructor: 412 }, unread: { constructor: 3 },
  })
  expect(counted.members.find(m => m.name === 'constructor')).toMatchObject({ posts: 412, unread: 3 })
  expect(counted.members.find(m => m.name === 'coordinator')).toMatchObject({ posts: 0, unread: 0 })
  // a name the counts leave out is none, even one Object.prototype answers to
  const uncounted = parse('/project/.swarm/demo-20261116-101010', tailedBoard, closedRoster, agents, 300, { items: [], members: {}, sent: {}, unread: {} })
  expect(uncounted.members.find(m => m.name === 'constructor')).toMatchObject({ posts: 0, unread: 0 })
  // a closed run has no live state: no waiting, no unreachable, nothing waited for; only the last report, or none
  expect(closed.members.find(m => m.name === 'constructor')?.status).toBe('closed')
  expect(closed.members.find(m => m.name === 'constructor')?.detail).toBe('No outcome recorded')
  const sha = 'a'.repeat(40)
  const reports = [
    { seq: 1, agent: 'constructor', to: ['coordinator'], text: `READY ${sha}\ndone`, ask: false, kind: 'ready', time: 't', revision: sha, base: 'b'.repeat(40) },
    { seq: 2, agent: 'checker', to: ['coordinator'], text: 'VERIFIED cand-1 abc', ask: false, outcome: 'pass', time: 't', partial: true, members: ['constructor', 'x\u001b[31m'] },
    { seq: 3, agent: 'constructor', to: ['coordinator'], text: 'READY', ask: false, kind: 'ready', time: 't', base: '--output=/tmp/x' },
  ].map(post => JSON.stringify(post)).join('\n')
  const ended = parse('/project/.swarm/demo-20261116-101010', reports, JSON.stringify({
    title: 'Closed', closed: true,
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, constructor: { role: 'worker', last_read_seq: 0 },
      checker: { role: 'verifier', last_read_seq: 0 }, old: { role: 'worker', killed: '1', last_read_seq: 0 } },
  }), [], 300)
  expect(ended.members.map(m => [m.name, m.status, m.detail])).toEqual([
    ['coordinator', 'closed', ''], ['constructor', 'closed', 'Last report: READY (#3)'],
    ['checker', 'closed', 'Last report: PARTIAL PASS of @constructor, @x (#2)'], ['old', 'killed', ''],
  ])
  // On an open run a verifier's verdict is no READY: its card says its last report, where it had no status at all.
  const open = parse('/project/.swarm/demo-20261116-101010', reports, JSON.stringify({
    title: 'Open',
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, checker: { role: 'verifier', id: 'a1', last_read_seq: 2 } },
  }), [], 300)
  expect(open.members.map(m => [m.name, m.detail])).toEqual([['coordinator', ''], ['checker', 'Last report: PARTIAL PASS of @constructor, @x (#2)']])
  // only a full commit id goes on to git's command line
  expect(ended.posts.map(post => (post as { base?: string }).base)).toEqual(['b'.repeat(40), undefined, undefined])
  expect(verdictOf(ended.posts[1]!)).toEqual({ label: 'PARTIAL PASS', color: 'warning', covered: ['constructor', 'x'] })
  expect(verdictOf({ ...ended.posts[1]!, partial: false } as never)?.label).toBe('VERIFIED')
  // a verdict action's post is labelled by its recorded outcome, not by the words its text begins with
  const given = { ...ended.posts[1]!, partial: undefined, text: '@coordinator VERIFIED c1' }
  expect([verdictOf({ ...given, outcome: 'fail' })?.label, verdictOf({ ...given, outcome: 'blocked' })?.label, verdictOf({ ...given, outcome: 'pass' })?.label]).toEqual(['NOT PASSED', 'NOT VERIFIED', 'VERIFIED'])
})

test('wave 1/2 design, text, hive and palette helpers', async () => {
  expect(toolSummary([{ tool: 'Agent' }])).toBe('Started 1 agent')
  expect(toolSummary([{ tool: 'Agent' }, { tool: 'Agent' }])).toBe('Started 2 agents')

  expect(compact(999_499)).toBe('999k')
  expect(compact(999_500)).toBe('1.0M')

  expect(stripKind('BRIEF\nOwns: a.ts')).toBe('Owns: a.ts')
  expect(stripKind('NOT PASSED: line 4')).toBe('line 4')

  expect(head('a👍🏽b', 3)).toBe('a')
  // a first cluster longer than the cut leaves nothing, never half of it
  expect(head('👨‍👩‍👧‍👦abc', 3)).toBe('')

  expect(clean('hi\u001b]0;title\u0007\u202e\u2066there\u2069')).toBe('hithere')

  const fenced = clip(`\`\`\`ts\n${'x'.repeat(480)}\n\`\`\``)
  expect((fenced.match(/```/g) ?? []).length).toBe(2)

  expect(statusCss).toContain('@media(prefers-color-scheme:dark)')
  expect(statusDot('coordinating')).toContain('<path d="M6 3.1L8.9 6L6 8.9L3.1 6Z"')
  expect(statusDot('failed')).toContain('<path d="M3.5 3.5L8.5 8.5M8.5 3.5L3.5 8.5"')
  expect(statusDot('waiting')).toContain('stroke-width="1.5"')
  expect(statusDot('inactive')).toContain('fill="none"')
})

test('wave 3 command, graph, roster, text and hive edge cases', async () => {
  // multi-space separator between action and subarg preserves full action in rest
  const multiSpace = boardCalls('python3 /p/board.py /project/.swarm/demo-20261116-101010 read   coordinator')
  expect(multiSpace[0]?.rest).toBe('read   coordinator')
  expect(COORDINATOR_READ.test(multiSpace[0]!.rest)).toBe(true)
  // a run folder ending in a letter is not taken for part of the subcommand
  expect(boardCalls('python3 /p/board.py /project/.swarm/demo-20261116-101010x show --post=3')[0]?.rest).toBe('show --post=3')
  expect(boardCalls('python3 /p/board.py /tmp/rundir show')[0]?.rest).toBe('show')
  expect(boardCalls('python3 /p/board.py /tmp/rundir read\t "@coordinator"')[0]?.rest).toBe('read\t "@coordinator"')

  // splitShellSegments splits on single pipe | while ignoring || and >|
  expect(splitShellSegments('python3 board.py /r show | head -n 5 && echo a >| out || true')).toEqual([
    'python3 board.py /r show',
    'head -n 5',
    'echo a >| out',
    'true',
  ])
  expect(boardCalls('echo hi | python3 /p/board.py /project/.swarm/demo-20261116-101010 read coordinator').map(c => c.action)).toEqual(['read'])

  // runsNamed matches inside backticks and parentheses
  expect(runsNamed('Run `python3 board.py /project/.swarm/backtick-20261116-101010 read a` or (.swarm/paren-20261116-101011)')).toEqual([
    'backtick-20261116-101010',
    'paren-20261116-101011',
  ])

  // graph.ts stripCode strips multi-backtick inline spans like ``@all``
  expect(isBroadcast(post('Note about ``@all`` in code', ['coordinator']))).toBe(false)
  expect(edgesOf([post('Note about ``@all`` in code', ['coordinator'])])).toEqual({ 'parser>coordinator': 1 })

  // roster.ts targets() ignores @mentions inside code blocks, inline code, and URLs
  const roster = {
    coordinator: { role: 'coordinator', last_read_seq: 0 },
    parser: { role: 'worker', last_read_seq: 0 },
    all: { role: 'worker', last_read_seq: 0 },
  }
  expect(targets('See https://github.com/@parser and ``@all`` or ```\n@coordinator\n```', roster)).toEqual([])

  // stripKind handles optional leading @mention tokens, bodyOf preserves line 2 indentation, clip tracks tilde/4-backtick fences
  expect(stripKind('@coordinator, @parser READY: all good')).toBe('all good')
  expect(bodyOf(post('@coordinator\n  indented line', ['coordinator']))).toBe('  indented line')
  const tildeClip = clip(`~~~py\n${'x'.repeat(480)}\n~~~`)
  expect(tildeClip.endsWith(' …\n~~~')).toBe(true)
  const inlineTicks = clip(`Here is \`\`\`inline\`\`\` text ${'x'.repeat(480)}`)
  expect(inlineTicks.endsWith(' …')).toBe(true)

  // toolMood handles quoted board.py paths and run dirs with spaces via boardCalls
  expect(toolMood('Bash', 'python3 "/path with spaces/board.py" "/my project/.swarm/demo-20261116-101010" read coordinator')).toBe('inspect')
  expect(toolMood('Bash', 'python3 "/path with spaces/board.py" "/my project/.swarm/demo-20261116-101010" post coordinator')).toBe('relay')
})

test('heredoc bodies, escaped board.py paths, and zombie retired-running attention', () => {
  // Heredoc bodies with apostrophes and && / ; must not split segments or corrupt quote tracking
  const withHeredoc = [
    "python3 /p/board.py /repo/.swarm/r-20261116-101010 post parser <<'EOF'",
    "don't split && git commit -m 'nope'",
    'EOF',
    'echo after',
  ].join('\n')
  const segs = splitShellSegments(withHeredoc)
  expect(segs).toEqual([
    "python3 /p/board.py /repo/.swarm/r-20261116-101010 post parser <<'EOF'",
    'echo after',
  ])
  expect(boardCalls(withHeredoc).map(c => c.action)).toEqual(['post'])

  // Escaped spaces in unquoted board.py path
  const escaped = boardCalls('python3 /my\\ path/board.py /repo/.swarm/r-20261116-101010 member parser')
  expect(escaped).toHaveLength(1)
  expect(escaped[0]?.action).toBe('member')
  expect(escaped[0]?.subarg).toBe('parser')
  for (const name of ['release-docs-2', '"@RELEASE-docs-2"', "'release-docs-2'"]) {
    expect(boardCalls('python3 board.py run replace ' + name + ' next')[0]?.subarg).toBe('release-docs-2')
  }

  // Zombie retired-running attention & detail in roster.parse()
  const rosterJson = JSON.stringify({
    title: 'Demo',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 0 },
      parser: { role: 'worker', id: 'old-1', killed: '1', paths: 'src/a.ts', isolated: '0', last_read_seq: 0 },
    },
  })
  const parsed = parse(
    '/repo/.swarm/r-20261116-101010',
    '',
    rosterJson,
    [{ id: 'old-1', description: '@parser', type: 'swarm:worker', status: 'waiting' }] as never,
  )
  const parser = parsed.members.find(m => m.name === 'parser')!
  expect(parser.status).toBe('killed')
  expect(parser.detail).toBe('still waiting (old-1)')
  expect(parsed.attention).toContainEqual({
    kind: 'retired-running',
    member: 'parser',
    seq: 0,
    text: '@parser was retired, but agent old-1 is still waiting. Stop it before reusing its files.',
  })
})

test('shell splitting: here-strings, arithmetic, comments, background, piped, trailing period', () => {
  expect(splitShellSegments('cat <<< "x"\ngit commit -m wip')).toEqual(['cat <<< "x"', 'git commit -m wip'])
  expect(splitShellSegments('echo $((1<<4))\ngit commit -m wip')).toEqual(['echo $((1<<4))', 'git commit -m wip'])
  expect(splitShellSegments("# don't push yet\ngit add -A\ngit commit -m wip")).toEqual(['git add -A', 'git commit -m wip'])
  expect(splitShellSegments('git add -A # note; git push\ngit commit -m wip')).toEqual(['git add -A', 'git commit -m wip'])
  expect(splitShellSegments('echo $# ${#x} a#b')).toEqual(['echo $# ${#x} a#b'])
  expect(splitShellSegments('sleep 1 & git push')).toEqual(['sleep 1', 'git push'])
  expect(splitShellSegments('a >&2; b 2>&1; c &> f; d <&3; e |& f')).toEqual(['a >&2', 'b 2>&1', 'c &> f', 'd <&3', 'e', 'f'])

  const call = (c: string) => boardCalls(`python3 board.py /r/.swarm/x-20261116-101010 ${c}`)[0]?.piped
  expect(call('show | tail -1')).toBe(true)
  expect(call('show')).toBe(false)
  expect(call('show || true')).toBe(false)
  expect(call('show > out.txt')).toBe(true)
  expect(call('show >> out.txt')).toBe(true)
  expect(call('show 1> out.txt')).toBe(true)
  expect(call('show &> out.txt')).toBe(true)
  expect(call('show 2> err.txt')).toBe(false)
  expect(call('show 2>&1')).toBe(false)
  expect(call('show >& out.txt')).toBe(true)
  expect(call('show >&out.txt')).toBe(true)
  expect(call('show 1>&-')).toBe(true)
  expect(call('show >&2')).toBe(false)
  expect(scanShell('a && b || c; d | e & f').map(s => s.next)).toEqual(['&&', '||', ';', '|', '&', ''])

  expect(runsNamed('see .swarm/demo-20261116-101010.')).toEqual(['demo-20261116-101010'])
  expect(runsNamed('see .swarm/demo-20261116-101010.log')).toEqual([])
})

// The tests below are named for the findings of the 2026-11-21 bug analysis they pin.

test('F1: a board command of repeated escapes is refused in linear time', () => {
  const started = Date.now()
  for (const n of [200, 2000]) {
    expect(BOARD_CALL.exec('python3 board.py ' + '\\a'.repeat(n))).toBeNull()
    expect(BOARD_CALL.exec('python3 ' + '\\a'.repeat(n) + ' x y')).toBeNull()
    expect(boardCalls('python3 -c ' + '\\a'.repeat(n))).toEqual([])
    // a wrapper's options, valued or not, are read in linear time
    expect(unwrap('env' + ' -u -u'.repeat(n) + ' "x').text.length).toBeGreaterThan(0)
    expect(unwrap('exec' + ' -a'.repeat(n) + ' \'x').text.length).toBeGreaterThan(0)
  }
  expect(withinLimit(Date.now() - started, 500)).toBe(true)
})

test('F2: the shell scanner reads arithmetic, $\'…\' quoting, substitutions and joined heredoc delimiters', { timeoutMs: PACED_MS }, () => {
  // (( … )) is arithmetic: its << is a shift, not a heredoc that swallows the next line
  expect(splitShellSegments('(( 1 << 4 ))\ngit commit -m wip')).toEqual(['(( 1 << 4 ))', 'git commit -m wip'])
  expect(splitShellSegments('for ((i=0; i<3; i++)); do echo $i; done')).toEqual(['for ((i=0; i<3; i++))', 'do echo $i', 'done'])
  // \' inside $'…' does not end the string
  expect(splitShellSegments("echo $'\\'' && git commit -m wip")).toEqual(["echo $'\\''", 'git commit -m wip'])
  expect(splitShellSegments("echo $'a\\'b; c' ; git commit")).toEqual(["echo $'a\\'b; c'", 'git commit'])
  // a substitution stays whole in its statement, quotes inside it and all, and its commands are listed with it
  const quoted = scanShell('echo "$(cd /x && git commit -m "a; b")" && echo done')
  expect(quoted.map(s => s.text)).toEqual(['echo "$(cd /x && git commit -m "a; b")"', 'echo done'])
  expect(quoted[0]?.inner).toEqual(['cd /x && git commit -m "a; b"'])
  expect(quoted[0]?.plain).toBe('echo "_"')
  expect(scanShell('x=`git commit -m wip`')[0]?.inner).toEqual(['git commit -m wip'])
  expect(scanShell('echo $((1 + $(git commit -m wip)))')[0]?.inner).toEqual(['git commit -m wip'])
  expect(scanShell('diff <(git commit -m wip) b')[0]?.inner).toEqual(['git commit -m wip'])
  expect(scanShell('echo $(echo $(git commit))')[0]?.inner).toEqual(['echo $(git commit)'])
  expect(scanShell("echo '$(git commit)'")[0]?.inner).toBeUndefined()
  // a heredoc delimiter is one word: its quoted and bare pieces join
  for (const opener of ["<<'EO'F", "<<E'O'F", '<<""EOF', '<<\\EOF', '<<-EOF']) {
    expect(splitShellSegments(`cat ${opener}\nx && git commit -m wip\nEOF\necho after`), opener).toEqual([`cat ${opener}`, 'echo after'])
  }
  // a $'…' delimiter takes its escapes; $"…" bash and zsh read apart, and a body that never closes, are unread
  expect(splitShellSegments("cat <<$'E\\x4fF'\nx\nEOF\ngit commit -m wip")).toEqual(["cat <<$'E\\x4fF'", 'git commit -m wip'])
  expect(scanShell('cat <<$"EOF"\nx\nEOF\ngit commit -m wip')[0]?.unread).toBe(true)
  expect(scanShell('cat <<EOF\nx\nEOX\ngit commit -m wip')[0]?.unread).toBe(true)
  expect(scanShell('cat <<EOF\nx\nEOF\ngit commit -m wip')[0]?.unread).toBeUndefined()
  // a quote or an expansion inside arithmetic holds no close
  expect(splitShellSegments('echo $(( ${x:-"))"} )) ; python3 board.py DIR show')).toEqual(['echo $(( ${x:-"))"} ))', 'python3 board.py DIR show'])
  expect(boardCalls('echo $(( ${x:-"))"} )) ; python3 board.py DIR show').map(call => call.action)).toEqual(['show'])
  expect(splitShellSegments('(( x = $(echo "))") )) && git commit -m wip')).toEqual(['(( x = $(echo "))") ))', 'git commit -m wip'])
  // nested arithmetic that never closes is read again as a substitution: that must not double the work at each level
  const started = performance.now()
  for (const unit of ['$(( ', '(( $(( ', '$(( $( ', '"$(( ', '$(( `']) expect(scanShell(`echo ${unit.repeat(300)}`).length).toBeGreaterThan(0)
  expect(withinLimit(performance.now() - started, 2000)).toBe(true)
  // $'…' escapes read as bash and zsh both read them; a form they read apart is unread
  expect(shellWords("git $'\\x63ommit' $'\\143\\x41' $'a\\tb\\e' $'\\777'")).toEqual(['git', 'commit', 'cA', 'a\tb\x1b', '\xff'])
  for (const form of ["$'\\u0063'", "$'\\U00000063'", "$'\\cA'", "$'\\z'", "$'\\x'", "$'a\\0b'", "$'\\400'"]) {
    expect([form, shellWords(form)[0]!.includes(UNREAD)]).toEqual([form, true])
  }
  expect(shellWords(`"$"'\\x63' \\$'\\x63'`)).toEqual(['$\\x63', '$\\x63'])
  // a wrapper's option takes its value with it: the word after is the command
  for (const [wrapped, command] of [
    ['exec -a foo ./board.py DIR post bob hi', './board.py DIR post bob hi'],
    ['exec -la foo git commit', 'git commit'],
    ['exec -al foo git commit', 'foo git commit'],
    ['env -C /p -u X ./board.py DIR show', './board.py DIR show'],
    ['env -iu X git commit', 'git commit'],
    ["env -S 'a b' --chdir /p git commit", 'git commit'],
    ['env -uX git commit', 'git commit'],
    ['time -o out -f "%e s" git commit', 'git commit'],
  ]) expect([wrapped, unwrap(wrapped!).text]).toEqual([wrapped, command])
  // env's other options take their values before -S: what -S splits still runs
  expect(scriptsRun("env -u FOO -S 'python3 board.py DIR post bob hi'")).toContain('python3 board.py DIR post bob hi')
  expect(scriptsRun("env --unset FOO -C /p -S 'git commit'")).toContain('git commit')
  // what stands before a command, and the words of it as the shell runs them
  expect(unwrap('if ! env -u X git commit')).toEqual({ text: 'git commit', negated: true })
  expect(shellWords(`"git" \\commit -m 'a b' $'c\\'d' e\\ f`)).toEqual(['git', 'commit', '-m', 'a b', "c'd", 'e f'])
  // a board call inside a substitution is not a top-level call, and is found where the fallback looks for it
  const made = 'R=$(python3 /p/board.py /project/.swarm/demo init "Demo swarm")'
  expect(boardCalls(made)).toEqual([])
  expect(substitutions(made)).toEqual(['python3 /p/board.py /project/.swarm/demo init "Demo swarm"'])
  expect(substitutions('echo $(echo `uv run board.py x init y`)')).toEqual(['echo `uv run board.py x init y`', 'uv run board.py x init y'])
  expect(substitutions("cat <<'EOF'\nR=$(board.py x init y)\nEOF\necho 'R=$(board.py x init y)'")).toEqual([])
})

test('F16: board calls are recognised quoted, wrapped, flagged and run directly, and python -c is none', () => {
  const run = '/project/.swarm/demo-20261116-101010'
  for (const [command, action] of [
    [`python3 "board.py" ${run} read coordinator`, 'read'],
    [`python3 'board.py' ${run} read coordinator`, 'read'],
    [`python3 /p/board.py ${run} pause>/dev/null`, 'pause'],
    [`python3 /p/board.py ${run} resume;`, 'resume'],
    [`python3 /p/board.py /project/.swarm agent-run key id`, 'agent-run'],
    [`python3 -Xutf8 /p/board.py ${run} status`, 'status'],
    [`python3 -B -- /p/board.py ${run} status`, 'status'],
    [`python3 -i /p/board.py ${run} status`, 'status'],
    [`env PYTHONUTF8=1 python3 /p/board.py ${run} plan`, 'plan'],
    [`nohup python3 /p/board.py ${run} wake`, 'wake'],
    [`( python3 /p/board.py ${run} show )`, 'show'],
    [`if python3 /p/board.py ${run} status; then echo ok; fi`, 'status'],
    [`./board.py ${run} read coordinator`, 'read'],
    [`/p/board.py ${run} read coordinator`, 'read'],
  ] as const) {
    expect(boardCalls(command).map(c => c.action), command).toEqual([action])
  }
  expect(boardCalls(`python3 -c "a/board.py" ${run} read coordinator`)).toEqual([])
  expect(boardCalls(`python3 -m "a/board.py" ${run} read coordinator`)).toEqual([])
  for (const options of ['-cpass', '-Bcpass', '-B -c pass', '-mexample', '-Bmexample', '-B -m example']) {
    expect(boardCalls(`python3 ${options} board.py ${run} read coordinator`), options).toEqual([])
  }
  expect(boardCalls(`python3 -BWonce board.py ${run} read coordinator`).map(call => call.action)).toEqual(['read'])
  expect(boardCalls(`cat /p/board.py ${run} read coordinator`)).toEqual([])
  expect(COORDINATOR_READ.test('read "--all" coordinator')).toBe(true)
  // the member `show` names: a flag or a redirection names none
  const shown = (c: string) => boardCalls(`python3 /p/board.py ${run} ${c}`)[0]?.subarg
  expect([shown('show 2>&1'), shown('show --post=3'), shown('show @Parser 2>&1'), shown('show')]).toEqual([undefined, undefined, 'parser', undefined])
  expect(COORDINATOR_READ.test("read '--max-bytes=4000' --headers coordinator>out")).toBe(true)
  expect(COORDINATOR_READ.test('read --all coordinators')).toBe(false)
})

test('a board call typed flags first names the member the board reads, and one a flag may bring its own name into names nobody', () => {
  const run = '/project/.swarm/demo-20261116-101010'
  const worker = { role: 'worker', last_read_seq: 0 }
  const typed = (call: string) => `python3 /p/board.py ${run} ${call}`
  const named = (call: string) => boardCalls(typed(call))[0]?.subarg
  for (const call of ['ready --no-ask parser', "ready --uncovered='[]' parser", `ready --uncovered='["the retry path"]' "@Parser" HEAD`, 'post --no-ask parser hello',
    'post --re=3 --no-ask >out parser "to @lexer"', 'read --headers parser', 'show --json parser', 'ready --no-ask < report.txt parser']) {
    expect([call, named(call), actsAsAnother(typed(call), 'parser', worker)]).toEqual([call, 'parser', undefined])
  }
  for (const call of ["ready --uncovered='[]' lexer", 'post --no-ask lexer @parser']) expect([call, actsAsAnother(typed(call), 'parser', worker)]).toEqual([call, expect.stringContaining('names @lexer')])
  // `$N` may hold "3 lexer": the name typed after it would be the text of @lexer's post.
  for (const call of ['post --re=$N --no-ask parser hi', 'post --re=`n` --no-ask parser hi', 'post --no-ask $M hi', 'post --why parser hi', 'ready --no-ask']) {
    expect([call, named(call), actsAsAnother(typed(call), 'parser', worker)]).toEqual([call, undefined, expect.stringMatching(/names nobody|checked only when/)])
  }
  // the leader, whose name was read off the first word alone
  expect(leaderMayRun(boardCalls(typed('post --no-ask lead hello'))[0]!)).toBe(true)
  expect(leaderMayRun(boardCalls(typed('post --no-ask coordinator hello'))[0]!)).toBe(false)
})

test('a grouped command in process substitution stays inside its parameter word', () => {
  const word = '${source:-<( { printf ok; } )}'
  expect(shellWords(`echo ${word} tail`)).toEqual(['echo', word, 'tail'])
})

test('F17: only stdout sent away from the tool result counts as piped', () => {
  const call = (c: string) => boardCalls(`python3 board.py /r/.swarm/x-20261116-101010 ${c}`)[0]?.piped
  expect([call('show >&1.log'), call('show 1>&3'), call('show >&3')]).toEqual([true, true, true])
  expect([call('show 10>out'), call('show <>in'), call('show >&1'), call('show 1>&2'), call('show 2>out')]).toEqual([false, false, false, false, false])
})

test('F18: a member whose agent was killed is stopped, not retired, and a newer failure is not hidden by an older idle agent', () => {
  const agents = [
    { id: 'a1', description: '@art', type: 'swarm:worker', status: 'idle' },
    { id: 'a1', description: '@art', type: 'swarm:worker', status: 'failed' },
  ] as never
  expect(findAgent(agents, 'a1')?.status).toBe('failed')
  expect(statusOf('worker', { id: 'a1', last_read_seq: 0 }, agents)).toBe('failed')
  const killed = [{ id: 'k1', description: '@art', type: 'swarm:worker', status: 'killed' }] as never
  expect(statusOf('worker', { id: 'k1', last_read_seq: 0 }, killed)).toBe('stopped')
  expect([detailOf('stopped', undefined), statusKey('stopped')]).toEqual(['its agent was stopped', 'stopped'])
  expect(statusOf('worker', { id: 'k1', killed: '1', last_read_seq: 0 }, killed)).toBe('killed')
  const roster = JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, art: { role: 'worker', id: 'k1', last_read_seq: 0 } } })
  const hint = { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: false, blocked_on: [], asked: 0, unreachable: true }
  const shown = parse('/p/.swarm/x-20261116-101010', '', roster, killed, 300, { items: [], members: { art: hint } })
  expect(shown.members.find(m => m.name === 'art')?.status).toBe('unreachable')
})

test('unread posts are listed for attention only while one owes the coordinator a turn, or on a board too old to say', () => {
  const roster = JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } })
  const items = [{ kind: 'unread', member: 'coordinator', seq: 2, text: 'unread' }, { kind: 'question', member: 'coordinator', seq: 1, text: 'open' }]
  const kinds = (wake: { coordinator_wake?: { seq: number; trigger: string } | null }) =>
    parse('/p/.swarm/x-20261116-101010', '', roster, [], 300, { items, members: {}, ...wake }).attention.map(item => item.kind)
  expect(kinds({ coordinator_wake: null })).toEqual(['question'])
  expect(kinds({ coordinator_wake: { seq: 2, trigger: 'ask' } })).toEqual(['unread', 'question'])
  expect(kinds({})).toEqual(['unread', 'question'])
})

test('read off the board\'s tail alone, a closed run still names the reports and routes before it', () => {
  const roster = JSON.stringify({ title: 'T', closed: true, members: { coordinator: { role: 'coordinator', last_read_seq: 9 }, art: { role: 'worker', last_read_seq: 9 }, bo: { role: 'worker', last_read_seq: 9 } } })
  // #1-#7 are past the tail: art's READY (#3) among them
  const board = [8, 9].map(seq => JSON.stringify({ seq, agent: 'bo', to: ['coordinator'], text: 'READY done', ask: false, kind: 'ready', time: 't' })).join('\n') + '\n'
  const report = {
    items: [], members: {}, reported: { art: { seq: 3, word: 'READY', partial: false, members: [] }, bo: { seq: 9, word: 'READY', partial: false, members: [] } },
    edges: { 'art>coordinator': 2, 'coordinator>art': 1, 'bo>coordinator': 3 }, through: 9,
  }
  const shown = parse('/p/.swarm/x-20261116-101010', board, roster, [], 300, report as never)
  expect(shown.members.map(m => [m.name, m.detail])).toEqual([['coordinator', ''], ['art', 'Last report: READY (#3)'], ['bo', 'Last report: READY (#9)']])
  expect(shown.earlierEdges).toEqual({ 'art>coordinator': 2, 'coordinator>art': 1, 'bo>coordinator': 1 })
  // A journal read whole is its own record: the report is not counted twice.
  const whole = [1, 2].map(seq => JSON.stringify({ seq, agent: 'bo', to: ['coordinator'], text: 'READY done', ask: false, kind: 'ready', time: 't' })).join('\n') + '\n'
  expect(parse('/p/.swarm/x-20261116-101010', whole, roster, [], 1, report as never).earlierEdges).toEqual({ 'bo>coordinator': 1 })
  // A report counted past the tail's end (a post landed between the two reads) is not joined to it: its newer
  // routes would be drawn as history before their post is shown.
  const ahead = { ...report, edges: { ...report.edges, 'later>v': 1 }, through: 10 }
  expect(parse('/p/.swarm/x-20261116-101010', board, roster, [], 1, ahead as never).earlierEdges).toEqual({ 'bo>coordinator': 1 })
})

test('F19: a malformed roster, token count or report draws what it can, and no limit keeps no post', () => {
  expect(tokensUsed(null)).toBe(0)
  expect(tokensUsed({ a: '5', b: NaN, c: 3, d: -2, e: null } as never)).toBe(8)
  expect([budgetOf({ limits: { budget: '-100' } }), budgetOf({ limits: { budget: 'Infinity' } }), budgetOf({ limits: { budget: 'x' } }), budgetOf({ limits: { budget: '100' } })]).toEqual([0, 0, 0, 100])
  const empty = parse('/p/.swarm/x-20261116-101010', '', '{}', [])
  expect([empty.title, empty.members, empty.posts]).toEqual(['', [], []])
  const roster = JSON.stringify({ title: 'T', usage: { tokens: { a: '7', b: 'x' } }, members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, bad: null, art: { role: 'worker', last_read_seq: 0 } } })
  const board = [1, 2, 3].map(seq => JSON.stringify({ seq, agent: 'art', to: ['coordinator'], text: '@coordinator hi', ask: false, time: 't' })).join('\n') + '\nnull\n'
  const none = parse('/p/.swarm/x-20261116-101010', board, roster, [], 0, { items: [], members: { art: { type: 'worker' } } } as never)
  expect(none.posts).toEqual([])
  expect(none.earlierEdges).toEqual({ 'art>coordinator': 3 })
  expect(none.members.map(m => m.name)).toEqual(['coordinator', 'art'])
  expect(none.tokens).toEqual({ a: 7, b: 0 })
  expect(parse('/p/.swarm/x-20261116-101010', board, roster, [], 2).posts.map(p => p.seq)).toEqual([2, 3])
  // members or token counts that are no plain object make no members and no actors
  const shapeless = parse('/p/.swarm/x-20261116-101010', '', JSON.stringify({ title: 'T', usage: { tokens: 'abc' }, members: [{ role: 'worker', last_read_seq: 0 }] }), [])
  expect([shapeless.members, shapeless.tokens]).toEqual([[], {}])
  expect([tokensUsed('abc' as never), tokensUsed([5] as never)]).toEqual([0, 0])
  expect(detailOf('waiting', { type: 'worker' } as never)).toBe('')
})

test('F21: a kind word on line two stays in the body, as the board reads it', () => {
  const second = post('@parser\nNOT PASSED: line 4 fails', ['parser'])
  expect(kindOf(second.text)).toBeUndefined()
  expect(chipped(second)).toBe('NOT PASSED: line 4 fails')
  const first = post('@parser NOT PASSED: line 4 fails', ['parser'])
  expect([kindOf(first.text)?.label, chipped(first)]).toEqual(['NOT PASSED', 'line 4 fails'])
  expect(chipped(first, openedText(first))).toBe('line 4 fails')
})

test('F22: a line of ```code``` opens no fence, and a cut inside a fence closes it before the footer', () => {
  expect(fenceAfter(null, '```foo```')).toBeNull()
  expect(fenceAfter(null, '```ts')).toEqual({ ch: '`', len: 3 })
  expect(fenceAfter({ ch: '`', len: 4 }, '```')).toEqual({ ch: '`', len: 4 })
  expect(fenceAfter({ ch: '`', len: 3 }, '````')).toBeNull()
  expect(clip(`\`\`\`foo\`\`\` and ${'word '.repeat(120)}`).endsWith(' …')).toBe(true)
  const long = openedText(post(`intro\n\`\`\`ts\n${'x = 1\n'.repeat(5000)}\`\`\`\nend`))
  expect(long).toMatch(/ …\n```\n\n\(\d+ more characters\./)
  expect((long.match(/^```/gm) ?? []).length).toBe(2)
})

test('code and URLs carry no mention: longer fences, tilde fences, and a span between two words', () => {
  const roster = { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', last_read_seq: 0 }, lexer: { role: 'worker', last_read_seq: 0 } }
  expect(targets('````\n```\n@parser\n```\n````\n@lexer', roster)).toEqual(['lexer'])
  expect(targets('~~~\n@parser\n~~~\n@lexer', roster)).toEqual(['lexer'])
  expect(targets('a ~~~ b @parser', roster)).toEqual(['parser'])
  // the span is replaced by a space, as board.py replaces it: the words on either side stay apart
  expect(targets('foo`x`@parser', roster)).toEqual(['parser'])
  expect(unquoted('see https://x.dev/@parser, then')).toBe('see  , then')
  expect([...mentions('@All and `@lexer` and @parser-')]).toEqual(['all', 'parser-', 'parser'])
  // an @all that reached nobody is an @all post, not a post with no mention
  expect(edgesOf([post('@all anyone here', [])])).toEqual({ 'parser>@all': 1 })
  expect(edgesOf([post('just a note', [])])).toEqual({ 'parser>@none': 1 })
})

test('the hive reads a lookup by its command, and draws whatever mood and time it is given', () => {
  expect(toolMood('Bash', 'git diff skills/swarm/scripts/board.py HEAD main')).toBe('inspect')
  expect(toolMood('Bash', 'cat test.py')).toBe('inspect')
  expect(toolMood('Bash', 'grep -n check src')).toBe('inspect')
  expect(toolMood('Bash', 'vim scripts/board.py notes later')).toBe('build')
  expect(toolMood('Bash', '$PY "$S"/board.py "$RUN" post coordinator hi')).toBe('relay')
  for (const elapsed of [-5, NaN, Infinity, 12.7]) {
    const art = hiveArt('forage', elapsed)
    expect(art).not.toMatch(/NaN|Infinity|--\d|\d\.\d+ms/)
    // A state that comes in takes the same time into its own stylesheet.
    expect(hiveArt('forage', elapsed, true, 'sleep')).not.toMatch(/NaN|Infinity|--\d|\d\.\d+ms/)
  }
  expect(hiveArt('unknown' as never)).toBe(hiveArt('sleep'))
  expect(drawGraph({ title: 'T', dir: 'd', isClosed: false, posts: [post('@coordinator hi', ['coordinator'])], members: [], attention: [], budget: 0, tokens: {} }, 1, new Set(), true, true, true, NaN, false, Infinity).svg!).not.toContain('NaN')
})

test('@verifiers reaches every live verifier and @dependents whoever waits for the sender, as board.py reads them', () => {
  const roster = {
    coordinator: { role: 'coordinator', last_read_seq: 0 },
    parser: { role: 'worker', last_read_seq: 0 },
    lexer: { role: 'worker', depends: 'parser', last_read_seq: 0 },
    docs: { role: 'worker', depends: 'lexer,parser', last_read_seq: 0 },
    ver: { role: 'verifier', last_read_seq: 0 },
    old: { role: 'verifier', killed: '1', last_read_seq: 0 },
  }
  expect(targets('@verifiers please look', roster, 'parser')).toEqual(['ver'])
  expect(targets('@dependents rebase on me', roster, 'parser')).toEqual(['lexer', 'docs'])
  expect(targets('@dependents rebase on me', roster, 'lexer')).toEqual(['docs'])
  // without a sender nobody depends on it; in code it is no mention at all
  expect(targets('@dependents', roster)).toEqual([])
  expect(targets('`@verifiers`', roster, 'parser')).toEqual([])
  // a post's recipients are those the board recorded: one with none reaches nobody its text names
  expect(parsePosts(JSON.stringify({ seq: 1, agent: 'parser', text: '@dependents go', time: 't' }))[0]?.to).toEqual([])
})

test('a READY keeps its commit only when it is a full id, and a member paused on its own budget says so', () => {
  const line = (revision: unknown) => JSON.stringify({ seq: 1, agent: 'parser', text: 'READY', ask: false, kind: 'ready', time: 't', to: [], revision })
  expect(parsePosts(line('a'.repeat(40)))[0]?.revision).toBe('a'.repeat(40))
  expect(parsePosts(line('b'.repeat(64)))[0]?.revision).toBe('b'.repeat(64))
  for (const bad of [null, 'HEAD', 'abc123', '--output=/tmp/x', 'A'.repeat(40)]) expect('revision' in parsePosts(line(bad))[0]!).toBe(false)
  expect(detailOf('waiting', undefined, true)).toBe('its token budget is spent')
  expect(detailOf('working', undefined, true)).toBe('its token budget is spent')
  expect(detailOf('working', undefined, true, 'advisor')).toBe('its advisor calls are spent')
  expect(detailIconOf('its advisor calls are spent', 'waiting', false)).toBe('paused')
  expect(detailOf('working', undefined)).toBe('')
  const roster = JSON.stringify({ title: 'T', members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', id: 'a1', paused: 'budget', last_read_seq: 0 } } })
  expect(parse('/r', '', roster, []).members.find(member => member.name === 'parser')?.detail).toBe('its token budget is spent')
  expect(hasQuestion('which file? `a ?? b`')).toBe(true)
  expect(hasQuestion('`which file?` and c ? a : b')).toBe(false)
  // an optional type before a default, an arrow, or `or nil` states a type and asks nothing
  expect(hasQuestion('the field is now String? = nil')).toBe(false)
  expect(hasQuestion('it maps Int? -> Bool')).toBe(false)
  expect(hasQuestion('it returns Date? or nil when unset')).toBe(false)
  expect(hasQuestion('it returns Date? null when unset')).toBe(false)
  expect(hasQuestion('may I change Date? or keep it')).toBe(true)
  // an optional type is masked only in a clause that asks nothing: one opened by may, which, is and their like still asks
  expect(hasQuestion('May I edit ListView? and its tests too.')).toBe(true)
  expect(hasQuestion('@coordinator May I edit ListView? is it outside my paths')).toBe(true)
  expect(hasQuestion('inferred String? because guid takes String?; now typed')).toBe(false)
  expect(hasQuestion('it takes Date? and returns nil')).toBe(false)
  expect(hasQuestion('@xmay ListView? and more')).toBe(false)
  // a dot inside a path ends no clause; one before a blank does
  expect(hasQuestion('Can I make src/config.ts return Config? or nil on lookup failure')).toBe(true)
  expect(hasQuestion('Can I go. The return value is Config? or nil')).toBe(false)
})

// The cases board.py and these hooks must read alike, kept by the Python side in tests/parity.json. The claude kit
// reads no files and refuses a dynamic import, so only `bun test` (see bunfig.toml) checks them; under bun a file that
// is absent or no JSON fails the test. `kind` compares kindOf's label, '' for none.
test('the hooks read targets, quoting, questions, kinds, board subcommands and type defaults exactly as board.py does', async () => {
  type Parity = {
    targets?: { text: string; members: Record<string, { last_read_seq?: number }>; sender?: string; expect: string[] }[]
    quoted?: { text: string; expect: string }[]
    question?: { text: string; expect: boolean }[]
    kind?: { text: string; expect: string }[]
    actions?: string[]
    defaults?: Record<string, [string, string]>
    effort?: [string, string, string][]
    edges?: { posts: { agent: string; to: string[]; text: string }[]; expect: Record<string, number> }[]
    outcomes?: Record<string, string>
    kinds?: Record<string, string>
    rulings?: string[]
    answers?: string[]
    covers?: { claim: string; path: string; covers: boolean }[]
    handlers?: { members: Roster; path: string; expect: [string, string][] }[]
    own_claim?: { paths: string; files: string; path: string; claim: string | null }[]
    context?: { stop: number }
    latest?: Record<string, string>
    report?: { post: Pick<Post, 'seq' | 'agent' | 'text' | 'kind' | 'outcome' | 'ask'>; expect: string }[]
    causes?: string[]
    finding_fields?: string[]
    decided_actions?: { board: string[]; verify: string[] }
    relayed_actions?: { board: string[]; tools: string[] }
    limits: { note: number }
    gate_slots: [unknown, string][]
    check_policy: [keyof Policy, unknown, string][]
    holds?: { name: string; entry: { paused?: string; paused_by?: string; decision?: unknown }; held: boolean; decision: Decision }[]
    plans?: { name: string; text: string; recorded: boolean }[]
    board_folders: { name: string; line: string; expect: string }[]
    hooks_start: { name: string; members: Roster; expect: boolean }[]
    board_names?: { name: string; action: string; args: string[]; expect: string }[]
    held_names?: { name: string; args: string[]; expect: string }[]
    brief?: { post: Pick<Post, 'seq' | 'agent' | 'text' | 'ask' | 'brief'>; expect: string }[]
    policy?: { new: Policy; cases?: Array<{ name: string; raw: Record<string, unknown>; expect: Policy }> }
    wakes?: { name: string; occasion: WakeOccasion; expect: string | null }[]
    wakes_lead: { name: string; occasion: LeadOccasion; expect: string | null }[]
    edit_mark: string
    step_tools: { readonly edits: readonly string[]; readonly board: string; readonly handback: string }
    tools?: { counts: [string, number, number][] | null; detail: string }[]
    peeked?: { through: number; new: number; remaining: number; line: string }[]
    context_stop?: { kind: string; policy: Partial<Policy>; stop: number | null }[]
    accept_policy?: { policy: Partial<Policy>; milestones: Milestone[]; boundary: MilestoneBoundary | null; expect: Policy['accept'] }[]
    available?: {
      name: string
      members: Record<string, { killed?: string; replaced_by?: string; milestone_held?: string; ceiling?: string; paused?: string; depends?: string; id?: string; wake_claim?: { seq: number; attempts: number; until: number } }>
      startable?: string[]
      expect: boolean
    }[]
    ready?: { post: { agent: string; to: string[]; uncovered?: string[] }; members: Record<string, { killed?: string; replaced_by?: string; milestone_held?: string; ceiling?: string; paused?: string; depends?: string; id?: string }>; startable?: string[]; expect: boolean }[]
    rejects_ready?: { rejects: string[]; members: Record<string, { killed?: string; replaced_by?: string; milestone_held?: string; ceiling?: string; paused?: string; depends?: string; id?: string; wake_claim?: { seq: number; attempts: number; until: number } }>; startable?: string[]; expect: boolean }[]
    generations?: { member: { generation?: unknown }; expect: number }[]
    budget_bound?: { limits: Record<string, string>; expect: number }[]
    new_run?: { budget: number }
    uncovered?: { name: string; writer: boolean; given?: unknown; accepted: boolean }[]
    goals_calls?: { rest: string; expect: string; read: boolean }[]
    cold_wakes?: { member: { last_step_at?: unknown }; now: number; expect: boolean }[]
    idle_complete?: {
      name: string
      state: { closed?: unknown; milestone_boundary?: MilestoneBoundary | null; milestones?: Milestone[]; members?: unknown }
      posts: Pick<Post, 'seq' | 'agent' | 'to' | 'kind' | 'handback' | 'ask' | 'text' | 're' | 'uncovered'>[]
      items: { kind: string }[]
      landed: boolean
      expect: boolean
    }[]
  }
  const bun = (globalThis as { Bun?: { file: (path: string) => { exists: () => Promise<boolean>; json: () => Promise<unknown>; text: () => Promise<string> } } }).Bun
  if (bun === undefined) return
  const file = bun.file(`${decodeURIComponent((import.meta as unknown as { url: string }).url.replace(/^file:\/\//, '').replace(/\/[^/]*$/, ''))}/../tests/parity.json`)
  expect(await file.exists()).toBe(true)
  const parity = await file.json() as Parity
  // A kind of case this test does not read would pass unchecked: it fails instead.
  // the file's keys are the whole expected set: a category missing from it would make its loop below run zero cases
  expect(Object.keys(parity).sort()).toEqual(['accept_policy', 'actions', 'answers', 'available', 'board_folders', 'board_names', 'brief', 'budget_bound', 'causes', 'check_policy', 'cold_wakes', 'context', 'context_stop', 'covers', 'decided_actions', 'defaults', 'edges', 'edit_mark', 'effort', 'finding_fields', 'gate_slots', 'generations', 'goals_calls', 'handlers', 'held_names', 'holds', 'hooks_start', 'idle_complete', 'kind', 'kinds', 'latest', 'limits', 'new_run', 'outcomes', 'own_claim', 'peeked', 'plans', 'policy', 'question', 'quoted', 'ready', 'rejects_ready', 'relayed_actions', 'report', 'rulings', 'step_tools', 'targets', 'tools', 'uncovered', 'wakes', 'wakes_lead'])
  // and none is empty: an empty list or table would run its loop, or compare, over nothing
  expect(Object.entries(parity).filter(([, block]) => !Object.keys(block ?? {}).length).map(([key]) => key)).toEqual([])
  for (const one of parity.holds ?? []) expect([one.name, isHeldMember(one.entry), decisionOf(one.entry)]).toEqual([one.name, one.held, one.decision])
  // which member a `pause` holds: what keeps the leader to the run's own pause
  const team = { coordinator: { last_read_seq: 0 }, parser: { last_read_seq: 0 } }
  for (const one of parity.held_names ?? []) expect([one.name, heldName(one.args, team)]).toEqual([one.name, one.expect])
  // whom a call names, its flags read past as the board reads past them
  for (const one of parity.board_names ?? []) expect([one.name, namedIn(one.action, one.args) ?? '']).toEqual([one.name, one.expect])
  // a run folder its own line holds in a name is read as the literal it was given, and as nothing where this cannot be sure
  for (const one of parity.board_folders) {
    const denied = actsAsAnother(one.line, 'a', { last_read_seq: 0, role: 'worker' }, '/p/.swarm/r', '/p')
    expect([one.name, denied === undefined]).toEqual([one.name, one.expect !== ''])
  }
  for (const one of parity.hooks_start) expect([one.name, hooksStart(one.members, 'n')]).toEqual([one.name, one.expect])
  for (const one of parity.plans ?? []) expect([one.name, isPlan(one.text)]).toEqual([one.name, one.recorded])
  for (const one of parity.cold_wakes ?? []) expect([one, coldWake(one.member, one.now)]).toEqual([one, one.expect])
  // who a wake for a piece reaches, as the board reads it: the successor registered in its place, else the member itself
  for (const one of parity.available ?? []) {
    const members = Object.fromEntries(Object.entries(one.members).map(([name, member]) => [name, { last_read_seq: 0, ...member }]))
    expect([one.name, availableToAct(one.name, members, new Set(one.startable ?? []))]).toEqual([one.name, one.expect])
  }
  // a READY's uncovered piece is carried only by a successor it reached, and a verdict reaches the worker it addressed
  for (const one of parity.ready ?? []) {
    const members = Object.fromEntries(Object.entries(one.members).map(([name, member]) => [name, { last_read_seq: 0, ...member }]))
    expect([one.post, readyReachesSuccessor(one.post, members, new Set(one.startable ?? []))]).toEqual([one.post, one.expect])
  }
  for (const one of parity.rejects_ready ?? []) {
    const members = Object.fromEntries(Object.entries(one.members).map(([name, member]) => [name, { last_read_seq: 0, ...member }]))
    expect([one.rejects, rejectsWakeable({ rejects: one.rejects }, members, new Set(one.startable ?? []))]).toEqual([one.rejects, one.expect])
  }
  for (const [kind, size, expected] of parity.effort ?? []) expect([kind, size, sizedEffort(kind, size || undefined)]).toEqual([kind, size, expected])
  if (parity.actions) expect([...BOARD_ACTIONS].sort()).toEqual(parity.actions)
  for (const [type, [family, effort]] of Object.entries(parity.defaults ?? {})) {
    expect([type, familyOf(DEFAULT_MODEL[type]!), DEFAULT_EFFORT[type]]).toEqual([type, family, effort])
  }
  for (const one of parity.targets ?? []) {
    const members = Object.fromEntries(Object.entries(one.members).map(([name, member]) => [name, { last_read_seq: 0, ...member }]))
    expect([one.text, targets(one.text, members, one.sender ?? undefined)]).toEqual([one.text, one.expect])
  }
  for (const one of parity.quoted ?? []) expect([one.text, unquoted(one.text)]).toEqual([one.text, one.expect])
  for (const one of parity.question ?? []) expect([one.text, hasQuestion(one.text)]).toEqual([one.text, one.expect])
  for (const one of parity.kind ?? []) expect([one.text, kindOf(one.text)?.label ?? '']).toEqual([one.text, one.expect])
  if (parity.outcomes) expect(OUTCOME_WORDS).toEqual(parity.outcomes)
  if (parity.kinds) expect(KIND_WORDS).toEqual(parity.kinds)
  if (parity.rulings) expect([...RULINGS]).toEqual(parity.rulings)
  if (parity.answers) expect([...ANSWER_STATUSES]).toEqual(parity.answers)
  for (const one of parity.covers ?? []) expect([one.claim, one.path, pathCovers(one.claim, one.path)]).toEqual([one.claim, one.path, one.covers])
  for (const one of parity.handlers ?? []) expect([one.path, handlers(one.members, one.path)]).toEqual([one.path, one.expect])
  for (const one of parity.own_claim ?? []) expect([one, ownClaim(one, one.path) ?? null]).toEqual([one, one.claim])
  for (const one of parity.uncovered ?? []) expect([one.name, uncoveredFault(one.given, one.writer) === undefined]).toEqual([one.name, one.accepted])
  for (const one of parity.budget_bound ?? []) expect([one.limits, budgetBound(one)]).toEqual([one.limits, one.expect])
  // what a run holds before anyone names a budget: board/budget.py's DEFAULT_BUDGET
  expect(DEFAULT_BUDGET).toBe(parity.new_run?.budget)
  if (parity.context) expect(CONTEXT_STOP).toBe(parity.context.stop)
  if (parity.latest) expect(LATEST).toEqual(parity.latest)
  // a member's last report, as board.py's journal_view labels it
  for (const one of parity.report ?? []) expect([one.post, reportOf(one.post)?.label ?? '']).toEqual([one.post, one.expect])
  if (parity.causes) expect([...CAUSES]).toEqual(parity.causes)
  expect([...FINDING_FIELDS]).toEqual(parity.finding_fields ?? [])
  // what a coordinator turn did is read off these lists alone: the hooks' own copies are the parity blocks
  expect(TEXT_LIMIT).toBe(parity.limits.note)
  if (parity.decided_actions) expect(DECIDED_ACTIONS).toEqual(parity.decided_actions)
  if (parity.relayed_actions) expect(RELAYED_ACTIONS).toEqual(parity.relayed_actions)
  // `goals` that only lists them is a read: a turn that ran nothing else decided nothing
  for (const one of parity.goals_calls ?? []) {
    const ran = turnCalls(`python3 /p/board.py /project/.swarm/r ${one.rest}`)
    expect([ran, boardTurnCall({ action: 'goals', rest: one.rest }), turnOutcome(ran)]).toEqual([[one.expect], one.expect, one.read ? 'noop' : 'decided'])
  }
  // whom a post briefs: its `brief` field alone
  for (const one of parity.brief ?? []) expect([one.post, briefOf(one.post)]).toEqual([one.post, one.expect])
  for (const one of parity.edges ?? []) {
    const posts = one.posts.map((post, index) => ({ seq: index + 1, time: '', ...post }) as Post)
    expect([one.posts, edgesOf(posts)]).toEqual([one.posts, one.expect])
  }
  if (parity.policy) {
    expect(DEFAULT_POLICY).toEqual(parity.policy.new)
    for (const one of parity.policy.cases ?? []) expect([one.name, normalizePolicy(one.raw)]).toEqual([one.name, one.expect])
  }
  for (const [key, raw, expected] of parity.check_policy) expect([key, raw, normalizePolicy({ [key]: raw })[key]]).toEqual([key, raw, expected])
  for (const [raw, slots] of parity.gate_slots) expect([raw, normalizePolicy({ gate_slots: raw as string }).gate_slots]).toEqual([raw, slots])
  for (const one of parity.wakes ?? []) expect([one.name, wakesCoordinator(one.occasion)]).toEqual([one.name, one.expect])
  for (const one of parity.wakes_lead) expect([one.name, wakesLead(one.occasion)]).toEqual([one.name, one.expect])
  // The board parses what this writes: a detail it refuses (counts null) is one the hooks never produce.
  expect(EDIT_MARK).toBe(parity.edit_mark)
  // The tool names the board counts a step's calls by. The hooks compare the last two inside register.tsx, so its text is read.
  expect([...EDITS].sort()).toEqual(parity.step_tools.edits)
  const register = await bun.file(decodeURIComponent(new URL('register.tsx', (import.meta as unknown as { url: string }).url).pathname)).text()
  for (const name of [parity.step_tools.board, parity.step_tools.handback]) expect([name, register.includes(`'${name}'`)]).toEqual([name, true])
  for (const one of parity.tools ?? []) {
    if (one.counts) expect(formatToolCounts(new Map(one.counts.map(([name, calls, bytes]) => [name, [calls, bytes]])))).toBe(one.detail)
  }
  // The board prints the peek's last line, the hooks read it: a line they cannot read sends every wake back to a pointer.
  ;(parity.peeked ?? []).forEach(one => {
    const groups = PEEKED.exec(`a page\n${one.line}\n`)?.groups
    expect([one.line, 'through', Number(groups?.through)]).toEqual([one.line, 'through', one.through])
    expect([one.line, 'new', Number(groups?.shown)]).toEqual([one.line, 'new', one.new])
    expect([one.line, 'remaining', Number(groups?.remaining)]).toEqual([one.line, 'remaining', one.remaining])
  })
  // A post's line shaped like the trailer is never read as it: only the output's own last line is.
  const forged = 'peeked through=9 new=9 remaining=0'
  expect(['forged line, more after it', PEEKED.exec(`a post\n${forged}\nmore of the page\n`)]).toEqual(['forged line, more after it', null])
  const trailed = PEEKED.exec(`a post\n${forged}\nmore of the page\npeeked through=12 new=2 remaining=0\n`)
  expect(['forged line, then the trailer', trailed?.groups?.through]).toEqual(['forged line, then the trailer', '12'])
  expect(['forged line, then the trailer: the page', trailed?.index]).toEqual(['forged line, then the trailer: the page', `a post\n${forged}\nmore of the page`.length])
  for (const one of parity.context_stop ?? []) expect([one, contextStop(one.kind, normalizePolicy(one.policy))]).toEqual([one, one.stop ?? undefined])
  for (const one of parity.accept_policy ?? []) expect(acceptPolicy({ policy: one.policy, milestones: one.milestones, milestone_boundary: one.boundary })).toBe(one.expect)
})

test('a routine hand-back notice names its post first, and the closing-words file unless the post is the report itself', async () => {
  const kept = '/r/handbacks/parser-2.md'
  const post = (fields: Partial<Post> = {}): Post => ({ seq: 2, agent: 'parser', to: ['coordinator'], text: 'READY done', time: '', ...fields })
  const noticeOf = (one: Post) => reportedPointer({ dir: '/r', owner: 1, from: 'a1', name: 'parser', member: { last_read_seq: 0 }, posts: [one], readsOnly: false, turn: 1 }, one.seq, kept)
  const boardFirst = "@parser reported on the board in post #2. Read it there with the board's show action"
  // a member's own `--handback` post sets the board's `handback` field too, and the words after it can hold a
  // correction: no proof that the post was the member's last word, so the file stays named
  expect(noticeOf(post({ handback: true }))).toContain(kept)
  // a member's own READY, FINDING or verdict post can be corrected by the words after it (seen 2026-12-19: 11
  // reproduced, then "Correction: 10"): no field says it was the last word, so its file stays discoverable, after it
  expect(noticeOf(post({ kind: 'ready' }))).toContain(boardFirst)
  expect(noticeOf(post({ kind: 'ready' }))).toContain(kept)
  expect(noticeOf(post({ kind: 'finding' }))).toContain(kept)
  expect(noticeOf(post({ outcome: 'pass' }))).toContain(kept)
  // a plain note holds no report, so its closing words may be all the member said: the file stays named
  expect(noticeOf(post())).toContain(kept)
  // a post the board read here does not hold is no evidence that the report is on the board: the file stays named
  expect(reportedPointer({ dir: '/r', owner: 1, from: 'a1', name: 'parser', member: { last_read_seq: 0 }, posts: [], readsOnly: false, turn: 1 }, 2, kept)).toContain(kept)
  // only a post these hooks wrote from the report holds it whole: the words kept beside it can add nothing
  noteHookPost('/r', 2)
  expect(noticeOf(post({ handback: true }))).toBe(`${boardFirst}.`)
})

test('capAllows permits only plain git land/inspect and safe own-member board calls', () => {
  const dir = '/project/.swarm/run-1'
  expect(capAllows('git commit -m "m"', 'w', dir)).toBe(true)
  expect(capAllows('git add src/a.ts && git commit -m "m"', 'w', dir)).toBe(true)
  const pinned = (segment: string) => segment.trim().startsWith('python3 /p/board.py ')
  expect(capAllows(`python3 /p/board.py ${dir} ready w --no-ask HEAD --uncovered='["x"]'`, 'w', dir, pinned)).toBe(true)
  expect(capAllows('rm x', 'w', dir)).toBe(false)
  expect(capAllows('git -c a=b status', 'w', dir)).toBe(false)
  expect(capAllows('git commit -m "$(x)"', 'w', dir)).toBe(false)
  expect(capAllows('git status > out.txt', 'w', dir)).toBe(false)
  // A redirect to /dev/null writes no file, as the write-target reader reads it: the land/inspect allowance keeps working.
  expect(capAllows('git commit -m "m" 2>/dev/null', 'w', dir)).toBe(true)
  expect(capAllows('git status >/dev/null 2>&1', 'w', dir)).toBe(true)
  expect(capAllows('git commit -m "m" &>/dev/null', 'w', dir)).toBe(true)
  expect(capAllows('git commit -m "m" 2>>/dev/null', 'w', dir)).toBe(true)
  expect(capAllows('git commit -m "m" 2>/dev/nullx', 'w', dir)).toBe(false)
  expect(capAllows('git commit -m "m" 2>err', 'w', dir)).toBe(false)
  expect(capAllows(`python3 /p/board.py ${dir} handover other`, 'w', dir, pinned)).toBe(false)
  expect(capAllows(`python3 /p/board.py ${dir} handover w`, 'w', dir, pinned)).toBe(true)
  // the caller's check pins the script and the action: any other board.py, or none given, is refused
  expect(capAllows(`python3 /tmp/evil/board.py ${dir} ready w --no-ask HEAD`, 'w', dir, pinned)).toBe(false)
  expect(capAllows(`python3 ./board.py ${dir} read w`, 'w', dir, pinned)).toBe(false)
  expect(capAllows(`python3 /p/board.py ${dir} read w`, 'w', dir)).toBe(false)
  // git's --output and --ext-diff write or run what the cap stops
  expect(capAllows('git diff --output=src/a.ts', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git diff --output src/a.ts', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git diff "--output=src/a.ts"', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git log -p --output=x', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git show HEAD:src/a.ts --output=src/b.ts', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git diff --ext-diff', 'w', dir, pinned)).toBe(false)
  // an expansion may spell an option or run a program: a default value, a brace, zsh's glob qualifier, split quotes
  expect(capAllows('git diff --${CAP_FLAG:-output}=/tmp/x', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git diff {--output=x,}', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git log src/*(e:touch\\ y:)', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git diff "--out""put=x"', 'w', dir, pinned)).toBe(false)
  expect(capAllows('git diff', 'w', dir, pinned)).toBe(true)
  expect(capAllows('git show HEAD', 'w', dir, pinned)).toBe(true)
  // a relative run folder is read from the checkout the caller gives, as the uncapped guard reads it; none given, refused
  expect(capAllows('python3 /p/board.py .swarm/run-1 ready w --no-ask HEAD', 'w', dir, pinned, '/project')).toBe(true)
  expect(capAllows('python3 /p/board.py .swarm/run-1 ready w --no-ask HEAD', 'w', dir, pinned)).toBe(false)
  expect(capAllows('python3 /p/board.py .swarm/run-2 ready w --no-ask HEAD', 'w', dir, pinned, '/project')).toBe(false)
  // an isolated writer's own landing: plain git in its worktree, no folder to read
  expect(capAllows('git add -A && git commit -m "wip: parser" && git rev-parse HEAD', 'w', dir, pinned)).toBe(true)
})

test('a progress bar of any width draws a bounded number of notches, ten units apart at pane widths', () => {
  const notches = (svg: string) => (svg.match(/M\d+ 0L/g) ?? []).length
  expect(notches(progressBar(1, 'accent', false, 0, 200))).toBe(20)
  expect(notches(progressBar(1, 'accent', false, 0, 1_000_000_000))).toBeLessThanOrEqual(201)
  // however wide it is asked to be, every size it draws is a finite number
  expect(progressBar(1, 'accent', false, 0, Number.MAX_VALUE)).not.toMatch(/Infinity|NaN/)
})

test('the progress track border keeps 3:1 against the track, light and dark, in sRGB and in Display P3', () => {
  const linear = (c: number) => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  const srgbY = (hex: string) => { const [r, g, b] = [1, 3, 5].map(i => linear(parseInt(hex.slice(i, i + 2), 16) / 255)); return 0.2126729 * r! + 0.7151522 * g! + 0.072175 * b! }
  const p3Y = (css: string) => { const [r, g, b] = css.replace(/^color\(display-p3 |\)$/g, '').split(' ').map(Number).map(linear); return 0.2289746 * r! + 0.6917385 * g! + 0.0792869 * b! }
  const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
  expect(ratio(srgbY(beehivePalette.waxTrack.light), srgbY(beehivePalette.waxBorder.light))).toBeGreaterThanOrEqual(3)
  expect(ratio(p3Y(beehivePalette.waxTrack.lightP3), p3Y(beehivePalette.waxBorder.lightP3))).toBeGreaterThanOrEqual(3)
  expect(ratio(srgbY(beehivePalette.waxTrack.dark), srgbY(beehivePalette.waxBorder.dark))).toBeGreaterThanOrEqual(3)
  expect(ratio(p3Y(beehivePalette.waxTrack.darkP3), p3Y(beehivePalette.waxBorder.darkP3))).toBeGreaterThanOrEqual(3)
})

test('a member the run lost contact with keeps its lost bee through a pause', () => {
  expect(memberBee('#e9ac55', 'unreachable', 0, 'a', true)).toBe(memberBee('#e9ac55', 'unreachable', 0, 'a', false))
  expect(memberBee('#e9ac55', 'working', 0, 'a', true)).not.toBe(memberBee('#e9ac55', 'working', 0, 'a', false))
  // nor does a pause make an unstarted member's brood cell a paused bee
  expect(memberBee('#e9ac55', 'not started', 0, 'a', true)).toBe(memberBee('#e9ac55', 'not started', 0, 'a', false))
})

test('a file command whose glob may name board.py runs no board command', () => {
  // Seen live: `cp tests/*.py …; git show …/board.py > …` was refused as a hidden budget change.
  expect(hasHiddenBoardLimit('cp tests/*.py tests/parity.json $S/tests/; git show HEAD:a/board.py > $S/board.py')).toBe(false)
  expect(launches(['cp', 'skills/*.py', 'dest/'], 'board.py')).toBeUndefined()
  expect(launches(['mv', 'board.py', 'old.py'], 'board.py')).toBeUndefined()
  // An unknown command handed the script still counts as running it.
  expect(launches(['uv', 'run', 'board.py', 'run', 'close'], 'board.py')).toBe('other')
  expect(hasHiddenBoardLimit('S=/p/board.py; uv run $S /p/.swarm/r-20260101-000000 limit budget=1')).toBe(true)
})

test('rtk bypass hands the command after it to the readers, and any other rtk word is refused', () => {
  const words = (command: string) => shellWords(command)
  // Seen live: `rtk bypass grep … board.py …` was refused as a board command the reader could not place.
  expect(launches(words('rtk bypass grep -rn start_check skills/swarm/scripts/verify.py'), 'verify.py')).toBeUndefined()
  expect(launches(words('rtk bypass grep -n board.py tests/*.py'), 'board.py')).toBeUndefined()
  expect(launches(words('rtk bypass git status'), 'board.py')).toBeUndefined()
  // the script's own index counts the two words it came behind, as a caller reading its statement words expects
  expect(scriptIndex(words('rtk bypass python3 /p/board.py /r post coordinator briefly'), 'board.py')).toBe(3)
  expect(launches(words('rtk bypass python3 /p/board.py /r approve accept'), 'board.py')).toBe('script')
  // a word rtk keeps for a tool of its own runs nothing this can place
  expect(launches(words('rtk read /p/board.py'), 'board.py')).toBe('other')
  // one it proxies, and one that is none of its own, is the command it names
  expect(launches(words('rtk grep -n approve /p/board.py'), 'board.py')).toBeUndefined()
  expect(launches(words('rtk python3 /p/board.py /r approve accept'), 'board.py')).toBe('script')
  expect(launches(words('rtk bypass'), 'board.py')).toBeUndefined()
  expect(launches(words('rtk bypass --help board.py'), 'board.py')).toBe('other')
  // a member reading the engine's own sources through it is no board command, and one running the board is judged
  const worker = { role: 'worker', last_read_seq: 0 } as const
  expect(actsAsAnother('rtk bypass grep -rn start_check skills/swarm/scripts/board.py', 'parser', worker)).toBeUndefined()
  // one that runs the board through it is still refused: a wrapper in the name is never guessed at
  expect(actsAsAnother('rtk bypass python3 /p/board.py /project/.swarm/demo approve accept', 'parser', worker)).toContain('checked only when')
  // the write guard reads it too: a removal behind the wrapper removes its own target, and a read writes nothing
  expect(bashWriteTargets('rtk bypass rm -rf src', '/project').trees).toEqual(['/project/src'])
  expect(bashWriteTargets('rtk bypass rm -rf src', '/project').targets).toEqual(['/project/src'])
  // `rtk proxy` is bypass's deprecated alias (`rtk bypass --help`): it runs the command it wraps the same way
  expect(bashWriteTargets('rtk proxy rm -rf src', '/project').trees).toEqual(['/project/src'])
  // what stands before the wrapper stays in place, and so does rtk's own valueless option
  expect(bashWriteTargets('env T=1 rtk bypass rm -rf src', '/project').targets).toEqual(['/project/src'])
  expect(bashWriteTargets('rtk bypass --skip-env rm -rf src', '/project').targets).toEqual(['/project/src'])
  // a word rtk keeps for a tool of its own hands its line to that tool: refused, never read as writing nothing
  for (const command of ['rtk recall 3f2a', 'rtk lint --fix src', 'rtk run -c "rm -rf src"', 'rtk err --shell sh "rm -rf src"', 'rtk -v git rm -rf src', 'rtk pnpm exec rm -rf src', 'rtk uv run rm.py', 'rtk rewrite rm -rf src', 'rtk hook rm -rf src', 'rtk diff a b']) {
    expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
  }
  // a word that only shapes the output, a command rtk proxies under its own name, and a word that is none of rtk's
  // each run the command they name: its writes are read as that command's
  for (const command of ['rtk err rm -rf src', 'rtk git rm -rf src', 'rtk rm -rf src', 'env T=1 rtk summary rm -rf src', "rtk err sh -c 'rm -rf src'", "rtk sh -c 'rm -rf src'"]) {
    expect([command, bashWriteTargets(command, '/project')]).toEqual([command, expect.objectContaining({ unreadable: false, trees: ['/project/src'] })])
  }
  // seen 2026-12-22, each refused to a member: reads behind rtk are reads, and no hidden `verify.py checks`
  for (const command of [
    'rtk grep -nE "free Apple|Manage Certificates|certificate" README.md VERIFICATION.md',
    'rtk read README.md VERIFICATION.md AGENTS.md; security find-identity -v -p codesigning; rtk xcodebuild -version; bun -v',
    'rtk ls "Shared (App)" "macOS (App)"; rtk read macOS*/*.entitlements',
  ]) expect([command, bashWriteTargets(command, '/project').unreadable, runsVerifyChecks(command)]).toEqual([command, false, false])
  // behind rtk a hidden engine call is still one
  expect(runsVerifyChecks('rtk python3 /p/verify.py /r /p checks')).toBe(true)
  expect(runsBoardApprove('rtk err python3 /p/board.py /r approve accept')).toBe(true)
  // an option where the command should stand may take it as its value, so the words it runs are not readable
  expect(bashWriteTargets('rtk bypass -e rm -rf src', '/project').unreadable).toBe(true)
  // rtk's own help runs nothing, and neither does a wrapper that names no command
  expect(bashWriteTargets('rtk --help', '/project').unreadable).toBe(false)
  expect(bashWriteTargets('rtk bypass', '/project').unreadable).toBe(false)
  // the readers that take a statement's command words read behind the wrapper as well
  expect(runsCommit('rtk bypass git commit -m x')).toBe(true)
  expect(runsCommit('rtk proxy git commit -m x')).toBe(true)
  expect(runsCommit('rtk err git commit -m x')).toBe(true)
  expect(runsInlineProgram('rtk bypass python3 -c "print(1)"')).toBe(true)
  expect(runsInlineProgram('rtk err python3 -c "print(1)"')).toBe(true)
  expect(runsVerifyChecks('rtk bypass python3 /p/verify.py /r /p gate')).toBe(true)
  expect(runsVerifyChecks('rtk err python3 /p/verify.py /r /p gate')).toBe(true)
  // an rtk form no reader can place names no target it can read
  expect(bashWriteTargets('rtk recall rm -rf src', '/project').targets).toEqual([])
})

test('a card with nothing else to say names the member\'s state, and a working one what it is doing', () => {
  // Every state the roster gives a member has a line: the row under "owns …" is never blank.
  const statuses: MemberStatus[] = ['coordinating', 'idle', 'working', 'waiting', 'not in session', 'not started', 'failed', 'stopped', 'unreachable', 'killed', 'closed']
  for (const status of statuses) expect([status, statusLine(status)]).toEqual([status, STATUS_LINES[status]])
  // A working member says what its last tool call was doing, and the post that woke it.
  for (const [mood, words] of Object.entries(MOOD_LINES)) expect([mood, statusLine('working', { mood })]).toEqual([mood, words])
  expect(statusLine('working')).toBe('working')
  expect(statusLine('working', { mood: 'sleep' })).toBe('working')
  expect(statusLine('working', { mood: 'verify', nudged: 38 })).toBe('running checks · since #38')
  // A retired member says where its work ended and why, as the roster kept them.
  expect(statusLine('killed')).toBe('retired')
  expect(statusLine('killed', { retiredAt: 12 })).toBe('retired')
  expect(statusLine('killed', { why: 'milestone m1 accepted' })).toBe('retired (milestone m1 accepted)')
  expect(statusLine('killed', { retiredAt: 12, why: 'milestone m1 accepted' })).toBe('retired after #12 (milestone m1 accepted)')
  // A state this does not know says nothing rather than something wrong.
  expect(statusLine('something else')).toBe('')
})

test('F23: a question mark before a long run of blanks is read in linear time', { timeoutMs: PACED_MS }, () => {
  const started = Date.now()
  expect(hasQuestion('a ?' + ' '.repeat(5000) + 'b')).toBe(true)
  expect(hasQuestion('c ?' + ' '.repeat(5000) + ': b')).toBe(false)
  expect(withinLimit(Date.now() - started, 200)).toBe(true)
  // many optional types: each clause is searched once
  const typed = Date.now()
  expect(hasQuestion('it takes Date? and '.repeat(30_000))).toBe(false)
  expect(hasQuestion('may I keep ' + 'Date? and '.repeat(30_000))).toBe(true)
  // CI's plugin sandbox reads this in about half a second; a search per clause took far longer.
  expect(withinLimit(Date.now() - typed, 2000)).toBe(true)
})

test('F24: a heredoc or a case inside a substitution keeps it whole, and its commands are listed', () => {
  // an apostrophe or a `1)` in a heredoc body is text, not a quote or a close
  const hd = scanShell("x=\"$(git commit -m y; cat <<'EOF'\ndon't 1)\nEOF\n)\"\necho after")
  expect(hd.map(s => s.text)).toEqual(["x=\"$(git commit -m y; cat <<'EOF'\ndon't 1)\nEOF\n)\"", 'echo after'])
  expect(hd[0]?.inner).toEqual(["git commit -m y; cat <<'EOF'\ndon't 1)\nEOF\n"])
  expect(boardCalls("x=$(cat <<'EOF'\na 1)\npython3 board.py .swarm/r-20260101-000000 show\nEOF\n)")).toEqual([])
  // `EOF)` ends the body and the substitution, so what follows is read
  expect(splitShellSegments("x=$(cat <<'EOF'\nit's\nEOF)\ngit commit -m y")).toEqual(["x=$(cat <<'EOF'\nit's\nEOF)", 'git commit -m y'])
  // arithmetic's << is a shift, a here-string opens no body
  expect(splitShellSegments('echo $(echo $((1<<4)) <<< x)\ngit commit')).toEqual(['echo $(echo $((1<<4)) <<< x)', 'git commit'])
  // a case pattern's `)` closes nothing, and the clause's command is read through the case
  const run = (c: string) => scanShell(c).flatMap(s => [s, ...(s.inner ?? []).flatMap(body => scanShell(body))]).map(s => shellWords(unwrap(s.text).text).join(' '))
  expect(run('echo "$(case x in a) git commit -m x;; esac)" ; echo b')).toContain('git commit -m x')
  expect(run('x=$(if true; then case x in (a|b) true;; *) git commit;; esac; fi) && b')).toContain('git commit')
  expect(run('case x in *) git commit -m x ;; esac')).toEqual(['git commit -m x', 'esac'])
  expect(run('case "$v" in a) true ;; b) git commit ;; esac')).toEqual(['true', 'git commit', 'esac'])
  // `case` is a keyword only where a command starts
  expect(scanShell('x=$(echo case in a) && git commit')[0]?.inner).toEqual(['echo case in a'])
})

test('F25: a backslash-newline joins the lines, outside single quotes and comments', () => {
  expect(shellWords('git \\\ncommit -m x')).toEqual(['git', 'commit', '-m', 'x'])
  expect(shellWords('echo "a\\\nb" \'c\\\nd\' \\\\\ne')).toEqual(['echo', 'ab', 'c\\\nd', '\\', 'e'])
  expect(unwrap('if \\\n git commit').text).toBe('git commit')
  const call = boardCalls('python3 board.py .swarm/r-20260101-000000 \\\nread coordinator')
  expect(call.map(c => [c.action, c.subarg, c.rest])).toEqual([['read', 'coordinator', 'read coordinator']])
  // a comment's backslash continues nothing; a `#` the join puts inside a word starts none
  expect(splitShellSegments('echo a # note \\\ngit commit')).toEqual(['echo a', 'git commit'])
  expect(splitShellSegments('echo x\\\n#; git commit -m y')).toEqual(['echo x#', 'git commit -m y'])
})

test('F26: what a group writes goes where its close sends it', () => {
  const piped = (c: string) => scanShell(c).map(s => [s.text, s.piped])
  expect(boardCalls('{ python3 board.py DIR show; } | head')[0]?.piped).toBe(true)
  expect(boardCalls('(python3 board.py DIR show; echo) > out')[0]?.piped).toBe(true)
  expect(boardCalls('{ python3 board.py DIR show; } 2>&1; x')[0]?.piped).toBe(false)
  // a redirect inside the group sends only its own statement away
  expect(piped('(a; b > x) ; c')).toEqual([['(a', false], ['b > x)', true], ['c', false]])
  expect(piped('{ { a; } ; b; } | c')).toEqual([['{ { a', true], ['}', true], ['b', true], ['}', true], ['c', false]])
})

test('F27: a malformed attention report, the board subcommands, and a kind word after a no-break space', () => {
  const roster = JSON.stringify({ members: { a: { role: 'worker', id: 'x', last_read_seq: 0 } } })
  const shown = parse('/r', '', roster, [], 300, { items: [], members: { a: { owns: 123, blocked_on: 'b' } as never } })
  expect(shown.members[0]?.owns).toBe('')
  expect(toolMood('Bash', '$PY "$S"/board.py "$RUN" export')).toBe('inspect')
  expect(toolMood('Bash', '$PY "$S"/board.py "$RUN" sync parser')).toBe('relay')
  expect(toolSummary([{ tool: 'Bash', input: { command: 'git diff board.py' } }])).toBe('Ran 1 command')
  expect(toolSummary([{ tool: 'Bash', input: { command: '$PY "$S"/board.py "$RUN" export' } }])).toBe('Used the board')
  // board.py's REPORT_WORD takes blanks and tabs after a mention, so a no-break space makes no kind
  const nbsp = post('@coordinator READY all good', ['coordinator'])
  expect([kindOf(nbsp.text), chipped(nbsp)]).toEqual([undefined, ' READY all good'])
  expect(kindOf('@coordinator\tREADY')?.label).toBe('READY')
})

test('an unquoted heredoc body runs its substitutions; a quoted one is text', () => {
  expect(scanShell('cat <<EOF\n$(git commit -m x) and `git push`\nEOF\necho done')[0]?.inner).toEqual(['git commit -m x', 'git push'])
  expect(scanShell("cat <<'EOF'\n$(git commit -m x)\nEOF")[0]?.inner).toBeUndefined()
  expect(scanShell('cat <<EOF\n\\$(git commit -m x)\nEOF')[0]?.inner).toBeUndefined()
  // an escaped backtick inside a backtick substitution nests one: the inner command is listed whole
  expect(substitutions('cat <<EOF\n`echo \\`git commit -m x\\``\nEOF')).toEqual(['echo `git commit -m x`', 'git commit -m x'])
  // what a body substitutes belongs to the statement that opened it, and each body is read as its own heredoc
  expect(scanShell('cat <<EOF; cd /tmp || exit; echo hi\n$(git commit -m x)\nEOF').map(s => s.inner)).toEqual([['git commit -m x'], undefined, undefined, undefined])
  expect(scanShell("cat <<'A' <<B\n$(git commit -m x)\nA\n$(git push)\nB")[0]?.inner).toEqual(['git push'])
  expect(scanShell("cat <<A <<'B'\n$(git commit -m x)\nA\n$(git push)\nB")[0]?.inner).toEqual(['git commit -m x'])
})

test('a case is read as patterns and arms: a pattern\'s | and ) split and close nothing, and ;; ends an arm', () => {
  const arms = (c: string) => scanShell(c).map(s => [s.text, s.next])
  expect(arms('case $x in a|b) git status ;; (c) echo commit ;& *) true ;;& esac | head')).toEqual([
    ['case $x in a|b) git status', ';;'], ['(c) echo commit', ';&'], ['*) true', ';&'], ['esac', '|'], ['head', ''],
  ])
  // an arm ended on a line of its own still ends there
  expect(arms('case $x in\n a)\n git status\n ;;\nesac')).toEqual([['case $x in', ';'], ['a)', ';'], ['git status', ';;'], ['esac', '']])
  // a subshell inside an arm is one
  expect(arms('(case x in a) (cd y) ;; esac); z').map(([text]) => text)).toEqual(['(case x in a) (cd y)', 'esac)', 'z'])
  expect(CASE_PATTERN.exec('a|"b c") git status')?.[0]).toBe('a|"b c") ')
  expect(CASE_PATTERN.exec('(*.ts) cmd')?.[0]).toBe('(*.ts) ')
})

test('a loop, an if and a case piped onward pipe what they run, and a word that only looks like their close does not', () => {
  const piped = (c: string) => scanShell(c).map(s => [s.text, s.piped])
  expect(piped('for f in a; do echo $f; done | head')).toEqual([['for f in a', true], ['do echo $f', true], ['done', true], ['head', false]])
  expect(piped('if a; then b; else c; fi > out; d')).toEqual([['if a', true], ['then b', true], ['else c', true], ['fi > out', true], ['d', false]])
  expect(piped('case x in a) b ;; esac | head').map(([, isPiped]) => isPiped)).toEqual([true, true, false])
  expect(piped('while a; do b; done 2>&1; c').map(([, isPiped]) => isPiped)).toEqual([false, false, false, false])
  expect(boardCalls('if true; then python3 board.py DIR show; fi | head')[0]?.piped).toBe(true)
  expect(boardCalls('for x in 1; do python3 board.py DIR show; done')[0]?.piped).toBe(false)
  // `done` as a word of another command closes nothing
  expect(piped('for f in a; do echo done | head; done; x').map(([, isPiped]) => isPiped)).toEqual([false, true, false, false, false])
})

test('a comment inside a substitution may hold a quote, and its commands are still listed', () => {
  expect(scanShell("x=$(echo a # it's fine\n git commit -m x)")[0]?.inner).toEqual(["echo a # it's fine\n git commit -m x"])
  expect(scanShell('x=$(echo a # (not a group\n git status) && echo b').map(s => s.text)).toEqual(['x=$(echo a # (not a group\n git status)', 'echo b'])
  // `$#`, `${#a}` and `a#b` open no comment
  expect(scanShell("x=$(echo $# ${#a} a#b 'it''s') && y")[0]?.inner).toEqual(["echo $# ${#a} a#b 'it''s'"])
  // an escaped blank is part of the word, so the `#` after it opens no comment; an escaped backslash leaves the blank real
  expect(scanShell('echo "$(git commit -m a\\ #b)"')[0]?.inner).toEqual(['git commit -m a\\ #b'])
  expect(scanShell('git commit -m a\\ #b').map(s => s.text)).toEqual(['git commit -m a\\ #b'])
  expect(scanShell('echo a\\\\ #b').map(s => s.text)).toEqual(['echo a\\\\'])
  // one that never closes is flagged: what it runs is not listed
  expect(scanShell('echo "$(git commit -m x"')[0]?.unread).toBe(true)
  expect(scanShell('echo `git status').map(s => s.unread)).toEqual([true])
  expect(scanShell('echo "$(git status)"')[0]?.unread).toBeUndefined()
})

// Seen 2026-12-30: a verifier's `python3 "$TMPDIR/mv.py"` was refused three times as a hidden board command, because
// the script it had just written there named `KeyboardShortcutsView`.
test('a script of a literal name in the temporary folder is no engine script, whatever else its line says', () => {
  const worker = { role: 'worker', last_read_seq: 0 } as const
  const seen = `cat > "$TMPDIR/mv.py" <<'EOF'\nG = ['Sources/Views/List/KeyboardShortcutsView.swift']\nprint(G)  # verify the moves\nEOF\npython3 "$TMPDIR/mv.py" > "$TMPDIR/mv.out"; wc "$TMPDIR/mv.out"`
  for (const line of [seen, 'python3 "${TMPDIR}/a/mv.py" board', 'echo dashboard; python3 $TMPDIR/mv.py']) {
    expect([line, actsAsAnother(line, 'parser', worker)]).toEqual([line, undefined])
  }
  // The name is built when the line runs, the folder may be another's by then, or the script is the engine's own.
  for (const line of ['B=board; python3 "$TMPDIR/$B.py" R close', 'echo board; python3 $TMPDIR/b*.py R close', 'echo board; python3 "$TMPDIRX/a.py"',
    'echo board; python3 "${TMPDIR:-x}/a.py"', 'TMPDIR="board.py /x"; python3 $TMPDIR/mv.py', 'echo board; read TMPDIR; python3 $TMPDIR/mv.py',
    'echo board; python3 "$D/mv.py"', 'python3 "$TMPDIR/board.py" /p/.swarm/r approve accept']) {
    expect([line, actsAsAnother(line, 'parser', worker) !== undefined]).toEqual([line, true])
  }
})

test('a launcher\'s options are read with their values: python\'s -W, a shell\'s -o, and a program given inline or on its input', () => {
  const words = (c: string) => shellWords(c)
  expect(launches(words('python3 -Wonce /p/board.py R close'), 'board.py')).toBe('script')
  expect(launches(words('python3 -W once -X dev -B /p/board.py R close'), 'board.py')).toBe('script')
  expect(launches(words('python3 -Bc pass /p/board.py'), 'board.py')).toBe('other')
  expect(launches(words('python3 -c "exec(open(\'/p/board.py\').read())"'), 'board.py')).toBe('other')
  expect(launches(words('python3 -c "print(1)"'), 'board.py')).toBeUndefined()
  expect(launches(words('python3 -m py_compile /p/board.py'), 'board.py')).toBeUndefined()
  expect(launches(words('python3 -m runpy /p/board.py'), 'board.py')).toBe('other')
  expect(launches(words('python3 tool.py /p/board.py'), 'board.py')).toBe('other')
  expect(launches(words('tool.py /p/board.py'), 'board.py')).toBe('other')
  expect(launches(words('python3'), 'board.py', 'python3 <<EOF\nboard.py\nEOF')).toBe('other')
  expect(launches(words('perl -e "system(\'board.py\')"'), 'board.py')).toBe('other')
  expect(launches(words('echo perl'), 'board.py', 'board.py')).toBeUndefined()
  expect(launches(words('bash -o pipefail'), 'board.py', 'echo board.py | bash -o pipefail')).toBe('other')
  expect(launches(words('bash -o pipefail x.sh'), 'board.py', 'board.py')).toBeUndefined()
  expect(shellLaunch(words('-o pipefail -ec "git status" _ a'))).toEqual({ code: 'git status', operands: ['_', 'a'], stdin: false })
  expect(shellLaunch(words('-O cdspell script.sh'))).toEqual({ operands: ['script.sh'], file: 'script.sh', stdin: false })
  expect(shellLaunch(words('<<< "git status"'))).toEqual({ operands: [], stdin: true, fed: 'git status' })
  expect(scriptsRun("env -S 'git commit -m x'")).toContain('git commit -m x')
})

test('the git commands that make a commit, and the options that make them make none', () => {
  for (const [sub, args] of [['commit', []], ['commit-tree', ['HEAD^{tree}']], ['merge', ['main']], ['merge', ['--continue']], ['cherry-pick', ['abc']],
    ['revert', ['HEAD']], ['am', ['x.patch']], ['rebase', ['main']], ['pull', []], ['pull', ['--rebase', '--ff-only']], ['pull', ['--ff-only']], ['filter-branch', []], ['subtree', ['add']]] as const) {
    expect(makesCommit(sub, args), `${sub} ${args.join(' ')}`).toBe(true)
  }
  for (const [sub, args] of [['merge', ['--abort']], ['merge', ['--no-commit', '--no-ff', 'main']], ['merge', ['--no-ff', '--no-commit', 'main']], ['merge', ['--no-commit', 'HEAD']], ['cherry-pick', ['-n', 'abc']], ['cherry-pick', ['-xn', 'abc']],
    ['revert', ['--no-commit', 'HEAD']], ['am', ['--abort']], ['rebase', ['--abort']], ['stash', []], ['stash', ['pop']],
    ['reset', ['--hard']], ['update-ref', ['HEAD', 'abc']], ['status', []]] as const) {
    expect(makesCommit(sub, args), `${sub} ${args.join(' ')}`).toBe(false)
  }
  // a value-taking option is read with its value, in either form, and the last of two opposite options wins
  const reads = (line: string) => makesCommit(line.split(' ')[0]!, line.split(' ').slice(1))
  for (const line of ['cherry-pick -Xignore-space-change abc', 'cherry-pick -X ignore-space-change abc', 'cherry-pick -mn abc',
    'cherry-pick --strategy-option -n abc', 'cherry-pick --strategy-opt -n abc', 'cherry-pick -n --commit abc', 'revert -Sn HEAD',
    'merge --no-commit --commit --no-ff --no-edit topic', 'merge -m --no-commit topic', 'merge -n topic', 'merge -- --no-commit',
    'merge --no-commit --comm topic', 'merge --no-commit topic', 'merge --no-commit --ff topic', 'merge --no-commit --no-ff --ff topic', 'merge --no-commit --ff-only topic', 'merge --no-commit', 'pull --ff-only --ff', 'pull --ff-only --rebase', 'pull --ff-only -r', 'pull --ff-only --reb',
    // a pull moves HEAD in a shared checkout whatever it is told: a fast-forward only too
    'pull --ff --ff-only', 'pull --ff-only --rebase=false', 'pull --rebase --ff-only --no-rebase', 'pull -X ours --ff-only', 'pull --ff-only origin main',
    'am --directory --abort x.patch', 'rebase --exec --abort main', 'rebase -x --abort main']) expect(reads(line), line).toBe(true)
  for (const line of ['cherry-pick -m 1 -n abc', 'cherry-pick --commit -n abc', 'merge --commit --no-commit --no-ff topic', 'merge --no-commit @', 'merge --no-ff --no-commit topic', 'am --show-current-patch=diff',
    'rebase --edit-todo', 'revert -n HEAD']) expect(reads(line), line).toBe(false)
  expect(closesAfter('git commit -m "a)" ) > out')).toEqual({ text: 'git commit -m "a)"  > out', closes: 1 })
  expect(closesAfter('a=(1 2) b\\))')).toEqual({ text: 'a=(1 2) b\\)', closes: 1 })
  // The `)` taken off ended a word, so a redirect glued to it is a word of its own: read as one, `(rm a)>log` removed `a>log`.
  // Anything else glued there is no shell: it stays as typed.
  const glued: readonly (readonly [string, string, number])[] = [['rm a)>log', 'rm a >log', 1], ['rm a)>>log', 'rm a >>log', 1], ['rm a)2>log', 'rm a 2>log', 1],
    ['rm a)&>log', 'rm a &>log', 1], ['rm a)<in', 'rm a <in', 1], ['rm a){fd}>log', 'rm a {fd}>log', 1], ['rm a))>log', 'rm a >log', 2], ['rm a)b', 'rm ab', 1],
    ['rm a)', 'rm a', 1], ['rm a) > log', 'rm a > log', 1]]
  for (const [text, kept, closes] of glued) expect([text, closesAfter(text)]).toEqual([text, { text: kept, closes }])
  for (const [command, targets] of [['(rm src/a.ts)>log', ['/project/log', '/project/src/a.ts']], ['(rm a)>>log', ['/project/log', '/project/a']],
    ['(rm a)2>log', ['/project/log', '/project/a']], ['(rm a)&>log', ['/project/log', '/project/a']], ['(rm a)<in', ['/project/a']], ['(rm a)>&2', ['/project/a']]] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable, programsOf(command).includes('rm')]).toEqual([command, [...targets], false, true])
  }
  expect(bashWriteTargets('(rm a){fd}>log', '/project')).toMatchObject({ targets: ['/project/log', '/project/a'], unreadable: true })
  expect(bashWriteTargets('f() (rm a)>log; f', '/project')).toMatchObject({ targets: ['/project/log', '/project/a'], unreadable: false })
  for (const command of ['(git commit)>log', '(git commit)2>log', '(git commit)&>log', '(true; git commit -m m)>>log']) expect([command, runsCommit(command)]).toEqual([command, true])
})

test('a post keeps the fields board.py adds only in their own shape, and an except only beside a base with full ids', () => {
  const [a, b, c] = ['a', 'b', 'c'].map(ch => ch.repeat(40))
  expect(postFields({ revision: a, base: b, except: [c], partial: true, members: ['x', 3], rejects: ['y'], candidate: 'k1' }))
    .toEqual({ revision: a, base: b, except: [c], partial: true, members: ['x'], rejects: ['y'], candidate: 'k1' })
  expect(postFields({ revision: a, base: b, except: [c, '--output=x'] })).toEqual({ revision: a, base: b })
  expect(postFields({ revision: a, except: [c] })).toEqual({ revision: a })
  expect(postFields({ base: b, except: [] })).toEqual({ base: b })
  expect(postFields({ base: 'HEAD', partial: 'yes', members: 'x', candidate: 4 })).toEqual({})
  // parsePosts goes through the same check
  const line = JSON.stringify({ seq: 1, agent: 'w', text: 'READY', ask: false, kind: 'ready', time: 't', to: [], revision: a, base: b, except: [c, 'x'], conflicts: {} })
  expect(parsePosts(line)[0]).toEqual({ seq: 1, agent: 'w', text: 'READY', ask: false, kind: 'ready', time: 't', to: [], revision: a, base: b })
})

test('a verdict whose rulings nobody can read keeps waking the coordinator once it is parsed', () => {
  const raw = { agent: 'v', to: ['coordinator', 'w'], ask: false, outcome: 'fail', rejects: ['w'],
    raised: [{ id: 'F1', evidence: 'x', cause: 'unit' }], rulings: ['open'] }
  const kept = { agent: 'v', to: ['coordinator', 'w'], ask: false, ...postFields(raw) }
  expect(kept.rulings).toBeUndefined()
  expect(kept.rulingsUnreadable).toBe(true)
  // the board reads an unreadable field as open rulings, so this FAIL is nobody's but the coordinator's
  expect(failOwned(kept, true, true)).toBe(false)
  // while a verdict that named no ruling at all is its rejected worker's own to settle
  expect(failOwned({ ...kept, rulingsUnreadable: undefined }, true, true)).toBe(true)
})

test('a verdict whose raised list holds an entry nobody can read keeps waking the coordinator', () => {
  const raw = { agent: 'v', to: ['coordinator', 'w'], ask: false, outcome: 'fail', rejects: ['w'],
    raised: [{ id: 'F1', evidence: 'x', cause: 'unit' }, null], rulings: {} }
  const kept = { agent: 'v', to: ['coordinator', 'w'], ask: false, ...postFields(raw) }
  expect(kept.raised).toEqual([{ id: 'F1', evidence: 'x', cause: 'unit' }])
  expect(kept.raisedUnreadable).toBe(true)
  // the board refuses the whole list once one entry is unreadable, so this FAIL is nobody's but the coordinator's
  expect(failOwned(kept, true, true)).toBe(false)
  // the same findings in a readable list are the rejected worker's own to settle
  const readable = { agent: 'v', to: ['coordinator', 'w'], ask: false, ...postFields({ ...raw, raised: raw.raised.slice(0, 1) }) }
  expect(readable.raisedUnreadable).toBeUndefined()
  expect(failOwned(readable, true, true)).toBe(true)
})

test('a post keeps the question, reply, coverage, verdict and answer fields the board recorded, each in its own shape', () => {
  const verdict = { outcome: 'fail', raised: [{ id: 'F1', evidence: 'x', revision: 'r', missed: true }, { evidence: 'no id' }], rulings: { F0: 'resolved', F9: 'maybe' } }
  expect(postFields(verdict)).toEqual({ outcome: 'fail', raised: [{ id: 'F1', evidence: 'x', revision: 'r', missed: true }], rulings: { F0: 'resolved' } })
  const ready = { ask: false, re: [3, 'x', 0, 7], uncovered: ['the sheet', 2], answers: { F1: { status: 'fixed', evidence: 'e' }, F2: { status: 'later' } }, declares: ['rewrite: a.ts'] }
  expect(postFields(ready)).toEqual({ ask: false, re: [3, 7], uncovered: ['the sheet'], answers: { F1: { status: 'fixed', evidence: 'e' } }, declares: ['rewrite: a.ts'] })
  expect(postFields({ ask: 'yes', re: 3, uncovered: 'x', outcome: 'won', raised: {}, answers: [], declares: 'x' })).toEqual({})
  // A rulings field in no shape that reads as a mapping keeps saying so, rather than passing for one that named none
  expect(postFields({ rulings: [] })).toEqual({ rulingsUnreadable: true })
  expect(postFields({ rulings: 'open' })).toEqual({ rulingsUnreadable: true })
  expect(postFields({ rulings: null })).toEqual({})
  // the verdict icon reads the recorded outcome, not the words, once the line has gone through parsePosts
  const line = JSON.stringify({ seq: 1, agent: 'v', text: 'All good, I think', time: 't', to: [], outcome: 'fail', ask: true })
  const [post] = parsePosts(line)
  expect(post?.ask).toBe(true)
  expect(verdictOf(post!)?.label).toBe('NOT PASSED')
})

test('a turn that runs past any count keeps what its steps were charged until it ends; only an ended agent\'s turn goes', () => {
  const book = ledger(4, 1000)
  const used = { input_tokens: 100, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  // two thousand turns that all run at once, each charged one step
  for (let i = 0; i < 2000; i++) {
    expect(book.charge(`t${i}`, used, 0, `agent-${i % 3}`, i)).toBe(100)
    book.landed(book.of(`t${i}`)!, 100, 0)
  }
  // each one's end charges only what its step did not: nothing, the first turn's included
  for (let i = 0; i < 2000; i++) expect(book.charge(`t${i}`, used)).toBe(0)
  // an end counts as charged only once the board took it
  for (let i = 0; i < 2000; i++) {
    const owed = book.charge(`t${i}`, used)
    book.landed(book.of(`t${i}`)!, owed, END)
  }
  // the turns of an agent that ended are dropped only once it has been gone a while
  book.charge('live', used, 0, 'agent-0', 5000)
  book.charge('dead', used, 0, 'agent-9', 5000)
  book.prune(id => id === 'agent-0', 5500)
  expect(book.running).toBe(2)
  book.prune(id => id === 'agent-0', 6000)
  // the dead agent's turn left the running ones, and an end it still reports finds what its step was charged
  for (const turnId of ['live', 'dead']) book.landed(book.of(turnId)!, 100, 0)
  expect([book.running, book.charge('live', used), book.charge('dead', used)]).toEqual([1, 0, 0])
})

test('an ended turn the board still owes an answer for outlasts settled ones', () => {
  const book = ledger(2)
  const ten = { input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  book.charge('a', ten, 0)
  for (const turnId of ['a', 'b', 'c', 'd']) book.charge(turnId, undefined)
  expect(book.owed().map(([turnId]) => turnId)).toEqual(['a'])
})

test('a member is told of its context at 150k and a read-only one stopped at 200k, and a run winds down at 80% of its budget', () => {
  // the investigator seen live: step 14 read 147k and wrote 11k, step 20 read 195k and wrote 13k
  expect(heldAt({ input_tokens: 2, cache_creation_input_tokens: 11_332, cache_read_input_tokens: 147_269 })).toBe(158_603)
  expect([heldAt(undefined), heldAt({ input_tokens: -5, cache_read_input_tokens: Number.NaN })]).toEqual([0, 0])
  expect([isWindingDown(2_399_999, 3_000_000), isWindingDown(2_400_000, 3_000_000), isWindingDown(5, 0)]).toEqual([false, true, false])
})

test('a long unbroken token is read for questions in linear time', { timeoutMs: PACED_MS }, () => {
  // Quadratic before, as in board.py: a scheme was tried from every letter of the token.
  const started = performance.now()
  expect([unquoted(`${'x'.repeat(300_000)} is that so?`).endsWith(' is that so?'), hasQuestion(`${'x'.repeat(300_000)} is that so?`)]).toEqual([true, true])
  expect(withinLimit(performance.now() - started, 2000)).toBe(true)
})

test('the usage detail follows each charge: each step for itself, and at the end what the board does not hold yet', () => {
  const book = ledger()
  const step = { input_tokens: 3, output_tokens: 4, cache_creation_input_tokens: 5, cache_read_input_tokens: 100 }
  book.charge('t', step, 0)
  book.charge('t', step, 1)
  const turn = book.of('t')!
  expect(book.detail(turn, 0)).toBe('3,5,100,4')
  // the first lands, the second was never sent: the end carries the second step's and what no step reported
  book.landed(turn, 22, 0)
  book.landed(turn, 0, 1)
  const owed = book.charge('t', { input_tokens: 7, output_tokens: 8, cache_creation_input_tokens: 10, cache_read_input_tokens: 200 })
  book.held(turn, owed)
  expect([book.detail(turn, 0), book.detail(turn, END)]).toEqual(['', '4,5,100,4'])
  // a step still pending keeps its own detail, and the end leaves it out
  const late = ledger()
  late.charge('u', step, 0)
  late.charge('u', undefined)
  expect([late.detail(late.of('u')!, 0), late.detail(late.of('u')!, END)]).toEqual(['3,5,100,4', '0,0,0,0'])
})

test('a turn\'s end the board did not take stays owed under the turn\'s own report', () => {
  const book = ledger()
  const ten = { input_tokens: 10, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  expect(book.charge('t', ten)).toBe(10)
  book.held(book.of('t')!, 10)
  expect([book.owed().map(([turnId]) => turnId), book.charge('t', ten)]).toEqual([['t'], 0])
  book.landed(book.of('t')!, 10, END)
  expect([book.owed().length, book.charge('t', ten)]).toEqual([0, 0])
  // a repeated end that carries no usage leaves the pending end's detail as it was
  const twice = ledger()
  twice.charge('d', ten)
  twice.held(twice.of('d')!, 10)
  twice.charge('d', undefined)
  expect(twice.detail(twice.of('d')!, END)).toBe('10,0,0,0')
})

test('a turn\'s end charges its whole usage less what the board took and what its steps still owe, cached reads rounded once over the turn', () => {
  const cached = { input_tokens: 0, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 5 }
  const both = { ...cached, cache_read_input_tokens: 10 }
  // two steps of five cached reads: a charge of 1, then 0; the first write fails, so it stays pending under its own report
  const failed = ledger()
  expect([failed.charge('t', cached, 0), failed.charge('t', cached, 1)]).toEqual([1, 0])
  expect([...failed.of('t')!.pending]).toEqual([[0, 1]])
  expect(failed.charge('t', both)).toBe(0)
  // its retry lands
  failed.landed(failed.of('t')!, 1, 0)
  expect([failed.of('t')!.pending.size, failed.charge('t', both)]).toEqual([0, 0])
  // the first write lands: the end owes nothing
  const landed = ledger()
  expect(landed.charge('t', cached, 0)).toBe(1)
  landed.landed(landed.of('t')!, 1, 0)
  expect([landed.charge('t', cached, 1), landed.charge('t', both)]).toEqual([0, 0])
  // a step reported twice is charged once
  expect(landed.charge('u', cached, 0)).toBe(1)
  expect(landed.charge('u', cached, 0)).toBe(0)
  // an end that carries no usage owes what its steps reported
  const steps = ledger()
  steps.charge('w', { ...cached, input_tokens: 7 }, 0)
  steps.landed(steps.of('w')!, 8, 0)
  steps.charge('w', { ...cached, input_tokens: 3 }, 1)
  steps.landed(steps.of('w')!, 3, 1)
  expect(steps.charge('w', undefined)).toBe(0)
  // a step never sent falls to its turn's end, and a step settled twice counts once
  const unsent = ledger()
  expect(unsent.charge('x', { ...cached, input_tokens: 5 }, 0)).toBe(6)
  unsent.landed(unsent.of('x')!, 0, 0)
  unsent.landed(unsent.of('x')!, 6, 0)
  expect(unsent.charge('x', undefined)).toBe(6)
  // an end whose write failed is owed again; once it landed, it is charged once, for a turn with steps and for one with none
  const bare = ledger()
  const whole = bare.charge('v', both)
  expect(whole).toBeGreaterThan(0)
  expect(bare.charge('v', both)).toBe(whole)
  bare.held(bare.of('v')!, whole)
  bare.landed(bare.of('v')!, whole, END)
  expect(bare.charge('v', both)).toBe(0)
  // a step that reports after its turn's end was charged with the end
  expect(bare.charge('v', cached, 0)).toBe(0)
})

test('review: redirections are read whole and only where they are redirections, a squash merge commits nothing, and a runner runs the program after it', () => {
  const words = (c: string) => shellWords(c)
  // the longer operators are read first, attached or apart, and take their target with them
  for (const line of ['bash -c "git status" >> log', 'bash -c "git status" >>log', 'bash -c "git status" >| log', 'bash -c "git status" &>> log', 'bash 2>&1 -c "git status"']) {
    expect([line, shellLaunch(words(line).slice(1)).code, shellLaunch(words(line).slice(1)).operands]).toEqual([line, 'git status', []])
  }
  // a quoted program that begins with a redirection is the program, not a redirection of the shell
  expect(shellLaunch(words("bash -c '>out printf ok'").slice(1)).code).toBe('>out printf ok')
  expect(shellLaunch(words("bash -c '>out;git commit -m x'").slice(1)).code).toBe('>out;git commit -m x')
  expect(scriptsRun("bash -c '>out git commit -m x'")).toContain('>out git commit -m x')
  // a redirection whose target is quoted is still a redirection: the program after it is read
  for (const line of [`bash >'out file' -c "git commit -m x"`, `bash > "out file" -c "git commit -m x"`, `bash 2>'err log' -c "git commit -m x"`]) {
    expect([line, shellLaunch(words(line).slice(1)).code]).toEqual([line, 'git commit -m x'])
    expect(scriptsRun(line)).toContain('git commit -m x')
  }
  // and a word quoted from its start is an argument whatever it looks like, as its own text
  expect(shellLaunch(words(`bash -c '>out;git commit -m x' '>arg'`).slice(1)).operands).toEqual(['>arg'])
  expect(shellLaunch(words(`bash <<< '>out; git commit -m x'`).slice(1)).fed).toBe('>out; git commit -m x')
  expect(scriptsRun(`eval '>out; git commit -m x'`).some(script => scanShell(script).some(statement => /^git commit/.test(statement.text.trim())))).toBe(true)
  // only what feeds descriptor 0 is a program the shell may read
  expect(shellLaunch(words('bash <<< "git commit -m x"').slice(1)).fed).toBe('git commit -m x')
  expect(shellLaunch(words('bash 0<<< "git commit -m x"').slice(1)).fed).toBe('git commit -m x')
  expect(shellLaunch(words('bash 3<<< "git commit -m x" script.sh').slice(1)).fed).toBeUndefined()
  // a squash merge stages its result and commits nothing; the last of --squash and --no-squash holds
  expect(makesCommit('merge', words('--squash topic'))).toBe(false)
  expect(makesCommit('merge', words('--squash --no-squash topic'))).toBe(true)
  expect(makesCommit('merge', words('--no-squash --squash topic'))).toBe(false)
  expect(makesCommit('merge', words('topic'))).toBe(true)
  // a runner followed by another program runs that program; one whose own words come first keeps the script as run
  expect(launches(words('env grep -n close /p/board.py'), 'board.py')).toBeUndefined()
  expect(launches(words('sudo cat /p/board.py'), 'board.py')).toBeUndefined()
  expect(launches(words('env nice /p/board.py R close'), 'board.py')).toBe('script')
  expect(launches(words('env -u X /p/board.py R close'), 'board.py')).toBe('script')
  expect(launches(words('env A=1 /p/board.py R close'), 'board.py')).toBe('script')
  expect(launches(words('timeout 5 /p/board.py R close'), 'board.py')).toBe('script')
  // a compound command after a joined line is still one command, piped onward as a whole
  expect(boardCalls('if true; then \\\n  python3 /p/board.py /project/.swarm/demo-20261116-101010 read coordinator; fi | head').map(call => call.piped)).toEqual([true])
  expect(boardCalls('\\\nif true; then python3 /p/board.py /project/.swarm/demo-20261116-101010 read coordinator; fi | head').map(call => call.piped)).toEqual([true])
})

const mockGuardEngine = () => ({
  fs: {
    stat: async (path: string) => ({ realPath: path }),
    read: async () => '',
  },
  process: {
    run: async () => ({ exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }),
  },
}) as never

test('guard regressions (#1-#4): parameter-expansion quote flip, unclosed quotes, verify redirect shift, env/unlisted-runner sh -c, and attached -c', async () => {
  const $ = mockGuardEngine()

  // #1: nested quotes inside "${...}" must not flip outer quote state; unclosed quotes mark unread and fail closed
  expect(splitShellSegments('echo "${x:-"a\'b"}" && git commit -m pwn')).toEqual(['echo "${x:-"a\'b"}"', 'git commit -m pwn'])
  expect(splitShellSegments('echo "${x:-${y:-"a\'b"}}" && git commit -m pwn')).toEqual(['echo "${x:-${y:-"a\'b"}}"', 'git commit -m pwn'])
  expect(splitShellSegments('echo "$(echo "${x:-"a)b"}")" && git commit -m pwn')).toEqual(['echo "$(echo "${x:-"a)b"}")"', 'git commit -m pwn'])
  expect(scanShell('echo "${x:-$(git commit -m pwn)}"')[0]?.inner).toEqual(['git commit -m pwn'])
  expect(scanShell('echo "unclosed && git commit -m pwn')[0]?.unread).toBe(true)
  expect(scanShell("echo 'unclosed")[0]?.unread).toBe(true)
  expect(scanShell('echo "${x:-unclosed')[0]?.unread).toBe(true)
  expect(shellWords('env X="${a:-"b\'"}" git commit -m pwn')).toEqual(['env', 'X=${a:-"b\'"}', 'git', 'commit', '-m', 'pwn'])
  for (const cmd of [
    'echo "${x:-"a\'b"}" && git commit -m pwn',
    'echo "${x:-\'a}"\'}" && git commit -m pwn',
    'env X="${a:-"b\'"}" git commit -m pwn',
    'echo "unclosed && git commit -m pwn',
  ]) {
    expect(await commitsInSharedCheckout($, cmd, '/project'), cmd).toBe(true)
  }
  expect(await commitsInSharedCheckout($, 'echo "${x:-"a\'b"}" && git status', '/project')).toBe(false)

  // CR-1: single quotes inside double-quoted "${...}" are literal and do not hide $(...) / `...`, while unquoted ${...} single quotes stay literal
  expect(scanShell('printf \'%s\\n\' "${missing:-\'$(git commit -am mixed)\'}"')[0]?.inner).toEqual(['git commit -am mixed'])
  expect(scanShell('printf \'%s\\n\' "${missing:-\'`git commit -am mixed`\'}"')[0]?.inner).toEqual(['git commit -am mixed'])
  expect(scanShell('printf \'%s\\n\' ${missing:-\'$(git commit -am mixed)\'}')[0]?.inner).toBeUndefined()
  expect(await commitsInSharedCheckout($, 'printf \'%s\\n\' "${missing:-\'$(git commit -am mixed)\'}"', '/project')).toBe(true)
  expect(await commitsInSharedCheckout($, 'printf \'%s\\n\' ${missing:-\'$(git commit -am mixed)\'}', '/project')).toBe(false)

  // CR-2: process substitution inside unquoted ${...} runs and is detected, while double-quoted "<(...)" / "${v/x/<(...)}" stays literal
  expect(scanShell('v=x; printf \'%s\\n\' ${v/x/<(git commit -am mixed)}')[1]?.inner).toEqual(['git commit -am mixed'])
  expect(scanShell('printf \'%s\\n\' <(git commit -am mixed)')[0]?.inner).toEqual(['git commit -am mixed'])
  expect(scanShell('printf \'%s\\n\' "<(git commit -am mixed)"')[0]?.inner).toBeUndefined()
  expect(scanShell('v=x; printf \'%s\\n\' "${v/x/<(git commit -am mixed)}"')[1]?.inner).toBeUndefined()
  expect(await commitsInSharedCheckout($, 'v=x; printf \'%s\\n\' ${v/x/<(git commit -am mixed)}', '/project')).toBe(true)
  expect(await commitsInSharedCheckout($, 'printf \'%s\\n\' "<(git commit -am mixed)"', '/project')).toBe(false)
  expect(await commitsInSharedCheckout($, 'v=x; printf \'%s\\n\' "${v/x/<(git commit -am mixed)}"', '/project')).toBe(false)

  // CR2-1: closesAfter respects $'...' escapes so escaped apostrophes do not corrupt subshell close counts
  expect(closesAfter("echo $'a\\')'")).toEqual({ text: "echo $'a\\')'", closes: 0 })
  expect(closesAfter("echo $'a\\')')")).toEqual({ text: "echo $'a\\')'", closes: 1 })

  // CR2-2: shellWords inside double-quoted "${...}" passes inDouble=true so apostrophes stay literal
  expect(shellWords('printf "%s" "${label:-it\'s fine}" extra')).toEqual(['printf', '%s', "${label:-it's fine}", 'extra'])

  // CR3-1: escaped \$' inside ${...} or $(...) is not treated as an ANSI-C quote opener
  expect(shellWords("echo ${x:-\\$'a\\'} python board.py")).toEqual(['echo', "${x:-\\$'a\\'}", 'python', 'board.py'])
  expect(splitShellSegments("echo $(echo \\$'a\\') && git commit -m pwn")).toEqual(["echo $(echo \\$'a\\')", 'git commit -m pwn'])

  // a variable inside the word that is run fills in too: `./$S` is the script
  for (const typed of ['S=board.py; ./$S .swarm/r-20260101-000000 init T', 'S=verify; "./${S}.py" . .swarm/r-20260101-000000 accept c1']) {
    expect([typed, actsAsAnother(typed, 'parser', { role: 'worker', last_read_seq: 0 }) !== undefined]).toEqual([typed, true])
  }
  // more fillings than are tried one by one: the word is refused, not read from the first few
  const many = `for S in ${Array.from({ length: 65 }, (_, index) => `n${index}`).join(' ')} oard; do :; done; P=b; "./\${P}\${S}.py" .swarm/r-20260101-000000 init T`
  expect(actsAsAnother(many, 'parser', { role: 'worker', last_read_seq: 0 })).toBeDefined()
  // #2: verify.py redirections before operands cannot shift action index; invalid actions fail closed
  expect(actsAsAnother('python3 /p/verify.py >a 2> b .swarm/r-20260101-000000 app accept cand-1', 'parser', { role: 'worker', last_read_seq: 0 })).toContain("the coordinator's")
  expect(actsAsAnother('python3 /p/verify.py >a 2> b .swarm/r-20260101-000000 app accept cand-1', 'vera', { role: 'verifier', last_read_seq: 0 })).toContain("the coordinator's")
  expect(actsAsAnother('python3 /p/verify.py .swarm/r-20260101-000000 app unknown cand-1', 'parser', { role: 'worker', last_read_seq: 0 })).toContain('checked only when')
  expect(actsAsAnother('python3 /p/verify.py --help', 'parser', { role: 'worker', last_read_seq: 0 })).toContain('checked only when')

  // #3: unknown env flags and unlisted runners wrapping sh/bash -c commit are blocked, while safe sh -c and prose pass
  for (const cmd of [
    'env --default-signal bash -c "git commit -m pwn"',
    'flock /tmp/lk sh -c "git commit -m pwn"',
    'doas sh -c "git commit -m pwn"',
    'setsid sh -c "git commit -m pwn"',
    'ionice -c3 sh -c "git commit -m pwn"',
    'taskset -c 0 bash -c "git commit -m pwn"',
  ]) {
    expect(await commitsInSharedCheckout($, cmd, '/project'), cmd).toBe(true)
  }
  for (const cmd of [
    'flock /tmp/lk sh -c "git status"',
    'env --default-signal bash -c "git status"',
    'python3 /p/board.py DIR post alice "See git log for commit details"',
  ]) {
    expect(await commitsInSharedCheckout($, cmd, '/project'), cmd).toBe(false)
  }

  expect(await commitsInSharedCheckout($, 'git -c alias.x=commit x -m example', '/project')).toBe(true)
  expect(await commitsInSharedCheckout($, 'git -c alias.x=status x', '/project')).toBe(false)
  expect(await commitsInSharedCheckout($, 'git -calias.x=status x', '/project')).toBe(false)
  expect(await commitsInSharedCheckout($, 'git -ccolor.ui=never commit -m example', '/project')).toBe(false)
  expect(await commitsInSharedCheckout($, 'git --config-env=alias.x=GIT_ACTION x', '/project')).toBe(true)

  // heredoc delimiters, nested backticks, $'…' escapes, a body's owner and a function's body hide no commit
  for (const cmd of [
    "cat <<$'EOF'\nhello\nEOF\ngit commit -m x",
    'cat <<$"EOF"\nhello\nEOF\ngit commit -m x',
    'cat <<EOF\n`echo \\`git commit -m x\\``\nEOF',
    "git $'\\x63ommit' -m hi",
    "git $'\\U00000063'ommit -m hi",
    "$'\\U00000067'it status",
    "X=git; Y=$'\\U00000063'ommit; $X $Y",
    'cat <<EOF; cd /tmp || exit; echo hi\n$(git commit -m x)\nEOF',
    'f() if true; then cd /tmp || exit; else cd /tmp || exit; fi; git commit -m x',
    'f() while cd /tmp; do exit; done; git commit -m x',
    'f() case a in *) cd /tmp || exit;; esac; git commit -m x',
    // a redirection between git and its command is read past, and the command is still a commit
    'git >/tmp/out commit -m x',
    'git 2>/dev/null commit -m x',
    'git 2> /dev/null -C . commit -m x',
    "git '>x' status",
  ]) expect([cmd, await commitsInSharedCheckout($, cmd, '/project')]).toEqual([cmd, true])
  for (const cmd of ['git 2>/dev/null status', 'git >/tmp/out diff', 'git 2> /dev/null log', "echo $'\\cA'"]) {
    expect([cmd, await commitsInSharedCheckout($, cmd, '/project')]).toEqual([cmd, false])
  }
})

test('a member marks its own post a hand-back with --handback; one in another member\'s name is still refused', () => {
  const worker = { role: 'worker' as const, last_read_seq: 0 }
  expect(actsAsAnother('python3 /p/board.py /r/.swarm/x-20260101-000000 post parser --no-ask --handback "@coordinator half done"', 'parser', worker)).toBeUndefined()
  expect(actsAsAnother('python3 /p/board.py /r/.swarm/x-20260101-000000 post lexer --no-ask --handback "@coordinator half done"', 'parser', worker)).toContain('acts only as itself')
})

test('guard and roster regressions (#5-#8): BOARD_CALL/actsAsAnother false positives, silent read-only exclusion, and duplicate landed accounting', () => {
  // #5: python without 3, --check-hash-based-pycs, and quoted case patterns in WRAPPER
  expect(boardCalls('python /p/board.py /r/.swarm/x-20260101-000000 show').map(c => c.action)).toEqual(['show'])
  expect(boardCalls('python3 --check-hash-based-pycs always /p/board.py /r/.swarm/x-20260101-000000 show').map(c => c.action)).toEqual(['show'])
  expect(boardCalls('python3 --check-hash-based-pycs=never /p/board.py /r/.swarm/x-20260101-000000 read parser').map(c => [c.action, c.subarg])).toEqual([['read', 'parser']])
  expect(actsAsAnother('python /p/board.py DIR read parser', 'parser', { role: 'worker', last_read_seq: 0 })).toBeUndefined()
  expect(actsAsAnother('python3 --check-hash-based-pycs always /p/board.py DIR show', 'parser', { role: 'worker', last_read_seq: 0 })).toBeUndefined()
  expect(actsAsAnother('case "$x" in "a b") python3 /p/board.py DIR read parser ;; esac', 'parser', { role: 'worker', last_read_seq: 0 })).toBeUndefined()
  expect(actsAsAnother('case "$x" in ("a|b") python3 /p/board.py DIR show ;; esac', 'parser', { role: 'worker', last_read_seq: 0 })).toBeUndefined()

  // a board or verify command hidden behind a heredoc, an escape, a wrapper's value, a dynamic script or a variable is refused
  const worker = { role: 'worker' as const, last_read_seq: 0 }
  for (const cmd of [
    "cat <<$'EOF'\nhello\nEOF\npython3 board.py .swarm/run post bob hi",
    'cat <<EOF\n`echo \\`python3 board.py .swarm/run post bob hi\\``\nEOF',
    "python3 $'\\x62oard.py' .swarm/run post bob hi",
    "python3 board.py .swarm/run post $'\\x62ob' hi",
    "python3 $'\\U00000062'oard.py .swarm/run post bob hi",
    "B=$'\\U00000062'oard.py; python3 \"$B\" .swarm/run post bob hi",
    'exec -a foo ./board.py .swarm/run post bob hi',
    'exec -a foo ./verify.py .swarm/run . accept cand1',
    'env -C /path ./board.py .swarm/run post bob hi',
    "env -u FOO -S 'python3 board.py .swarm/run post bob hi'",
    'python3 "$(echo board.py)" .swarm/run post bob hi',
    'python3 $(echo board.py) .swarm/run post bob hi',
    'B=board; python3 "${B}.py" .swarm/run post bob hi',
    'B=board.py; python3 "$B" .swarm/run post bob hi; B=harmless.py',
    'declare B=board.py; python3 "$B" .swarm/run post bob hi',
    'local -r B=board.py; python3 "$B" .swarm/run post bob hi',
    'export -- B=board.py; python3 "$B" .swarm/run post bob hi',
    'for B in harmless.py board.py; do python3 "$B" .swarm/run post bob hi; done',
    'P=python3; S=board.py; $P "$S" .swarm/run post bob hi; S=x',
    // a python launched by a search that runs what it finds, or by a wrapper this does not list, is still read
    'find . -exec python3 board.py .swarm/run post bob hi \\;',
    'f() { python3 board.py .swarm/run post bob hi; }; f',
    'coproc python3 board.py .swarm/run post bob hi',
    "flock /tmp/lk python3 -c 'exec(open(\"board.py\").read())'",
    'git bisect run python3 board.py .swarm/run post bob hi',
    '/usr/bin/grep x; python3 board.py .swarm/run post bob hi',
    'grep -n x board.py && python3 board.py .swarm/run post bob hi',
  ]) expect([cmd, actsAsAnother(cmd, 'parser', worker) !== undefined]).toEqual([cmd, true])
  for (const cmd of [
    'grep -n python3 scripts/board.py',
    'git log -S python3 -- board.py',
    'git grep -e python3 board.py',
    'python3 "${CLAUDE_PLUGIN_ROOT}/skills/swarm/scripts/board.py" DIR post parser hi',
    'python3 "$R/board.py" DIR post parser hi',
    "python3 board.py DIR post $'\\x70arser' hi",
    'exec -a foo ./board.py DIR read parser',
  ]) expect([cmd, actsAsAnother(cmd, 'parser', worker)]).toEqual([cmd, undefined])

  // #6: < file before member name in board.py and --timeout 60 before operands in verify.py
  expect(actsAsAnother('python3 /p/board.py DIR ready < report.txt parser', 'parser', { role: 'worker', last_read_seq: 0 })).toBeUndefined()
  expect(actsAsAnother('python3 /p/board.py DIR ready < report.txt other', 'parser', { role: 'worker', last_read_seq: 0 })).toContain('acts only as itself')
  expect(actsAsAnother('python3 /p/verify.py DIR proj test --timeout 60 cand-1 v', 'v', { role: 'verifier', last_read_seq: 0 })).toBeUndefined()
  expect(actsAsAnother('python3 /p/verify.py DIR proj test --timeout=60 cand-1 v', 'v', { role: 'verifier', last_read_seq: 0 })).toBeUndefined()
  expect(actsAsAnother('python3 /p/verify.py DIR proj test --timeout 60 cand-1 other', 'v', { role: 'verifier', last_read_seq: 0 })).toContain('tests only as itself')

  // #7: read-only profiles (explorer, architect) and consultants (consult=1) are excluded from silent checks
  const rosterJson = JSON.stringify({
    title: 'Demo',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 1 },
      scout: { role: 'worker', profile: 'explorer', id: 's1', last_read_seq: 1 },
      arch: { role: 'worker', profile: 'architect', id: 'a1', last_read_seq: 1 },
      cons: { role: 'worker', consult: '1', id: 'c1', last_read_seq: 1 },
      dev: { role: 'worker', id: 'd1', last_read_seq: 1 },
    },
  })
  const boardJsonl = JSON.stringify({ seq: 1, agent: 'coordinator', to: ['scout', 'arch', 'cons', 'dev'], text: '@all check in', ask: false, time: 't' })
  const agents = ['s1', 'a1', 'c1', 'd1'].map(id => ({ id, description: '', type: 'swarm:worker', status: 'idle' })) as never
  const idleHint = { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: false, blocked_on: [], asked: 0, unreachable: false }
  const parsed = parse('/r/.swarm/x-20260101-000000', boardJsonl, rosterJson, agents, 300, {
    items: [],
    members: { scout: idleHint, arch: idleHint, cons: idleHint, dev: idleHint },
  })
  expect(parsed.attention.filter(item => item.kind === 'silent').map(item => item.member)).toEqual(['dev'])
  // a worker the attention report says is paused on its own budget is not silent, whatever the roster says yet
  const paused = parse('/r/.swarm/x-20260101-000000', boardJsonl, rosterJson, agents, 300, { items: [], members: { dev: { ...idleHint, paused: true } } })
  expect(paused.attention.filter(item => item.kind === 'silent')).toEqual([])

  // #8: duplicate/concurrent turn.complete charge/landed calls do not double-count in-memory turn.charged
  const book = ledger()
  const whole = { input_tokens: 100, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  const part = { input_tokens: 40, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
  const owed1 = book.charge('dup', whole)
  book.held(book.of('dup')!, owed1)
  const owed2 = book.charge('dup', whole)
  expect([owed1, owed2]).toEqual([100, 0])
  book.landed(book.of('dup')!, owed1, END)
  book.landed(book.of('dup')!, owed1, END)
  expect(book.of('dup')!.charged).toBe(100)
  expect(book.charge('dup', whole)).toBe(0)

  expect(book.charge('dup2', part, 0)).toBe(40)
  const rem1 = book.charge('dup2', whole)
  book.held(book.of('dup2')!, rem1)
  const rem2 = book.charge('dup2', whole)
  expect([rem1, rem2]).toEqual([60, 0])
  book.landed(book.of('dup2')!, rem1, END)
  book.landed(book.of('dup2')!, rem1, END)
  expect(book.of('dup2')!.charged).toBe(60)
  book.landed(book.of('dup2')!, 40, 0)
  expect(book.of('dup2')!.charged).toBe(100)

  // The first acknowledgment after a restart can describe a larger amount than the replay requested.
  const replayed = book.charge('replayed', part)
  book.held(book.of('replayed')!, replayed)
  book.landed(book.of('replayed')!, 100, END)
  expect(book.charge('replayed', whole)).toBe(0)
})

test('visual polish: animated emblems, progress bars, semantic icons, status dots, and graph animations', () => {
  // Swarm emblems for every state: active states animate and respect reduced motion; bad elapsed never produces NaN
  for (const state of ['working', 'coordinating', 'paused', 'attention', 'idle', 'closed'] as const) {
    for (const elapsed of [0, 350, -10, NaN]) {
      const svg = swarmEmblem(state, elapsed)
      expect(svg).toContain('viewBox="0 0 20 20"')
      expect(svg).not.toContain('NaN')
    }
  }
  expect(swarmEmblem('working', 200)).toContain('emb-ring')
  expect(swarmEmblem('working', 200)).toContain('prefers-reduced-motion:reduce')
  expect(swarmEmblem('closed')).not.toContain('emb-ring')

  // Progress bar clamps ratios safely, uses explicit viewBox, and animates shimmer only when requested and wide enough
  expect(progressBar(0, 'accent', true)).not.toContain('shimmer')
  // One loop a bar: the shimmer of a run that spends, and nothing under it.
  expect(progressBar(0.4, 'accent', true, 0, 200, true).match(/ infinite/g)).toHaveLength(1)
  expect(progressBar(-5, 'accent')).toContain('viewBox="0 0 200 6" width="200" height="6"')
  expect(progressBar(NaN, 'warning')).not.toContain('NaN')
  expect(progressBar(0.65, 'success', true, 120)).toContain('class="shimmer"')
  expect(progressBar(1.8, 'error', false)).toContain('width="200" height="6" rx="3" fill="var(--fill)"')
  expect(progressBar(0.5, 'accent')).toContain('width="100" height="6" rx="3" fill="var(--fill)"')

  // Semantic icons render distinct shapes across light/dark Display P3 themes
  for (const kind of ['pass', 'ready', 'warn', 'error', 'info', 'paused'] as const) {
    const icon = semanticIcon(kind)
    expect(icon).toContain('viewBox="0 0 12 12"')
    expect(icon).toContain('prefers-color-scheme:dark')
  }

  // Animated statusDot keeps safe elapsed handling and opt-out reduced-motion guards
  expect(statusDot('working', NaN)).not.toContain('NaN')
  expect(statusDot('working', 500)).toContain('sw-pulse')
  expect(statusDot('working', 500)).toContain('prefers-reduced-motion:reduce')
  expect(statusDot('coordinating', 500)).toContain('sw-aura')

  // Hive art uses smooth animations + soft radial aura when active, none when sleeping
  expect(hiveArt('build', 400)).toContain('radialGradient id="hg"')
  const asleep = hiveArt('sleep', 400)
  expect(asleep).not.toContain('radialGradient')
  expect(asleep).toContain('translate(31 7)"><path class="sleep-mark"')
  expect(asleep).toContain('translate(37 4)"><path class="sleep-mark sleep-mark-small"')
  expect(asleep).toContain('prefers-reduced-motion:reduce')
  expect(asleep).not.toContain('prop-echo')
  expect(hiveArt('verify', 400)).toContain('var(--ok)')

  // Graph SVG emits live presence pulse & comet tail only in live repeat mode, never indefinite in replay
  const sample = {
    title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {},
    posts: [post('@verifier READY', ['verifier'])],
    members: [
      { name: 'coordinator', role: 'coordinator', type: 'coordinator', model: 'opus', effort: 'high', status: 'coordinating', detail: '', owns: '', depends: [], posts: 0, unread: 0 },
      { name: 'parser', role: 'worker', type: 'worker', model: 'sonnet', effort: 'medium', status: 'working', detail: '', owns: '', depends: [], posts: 1, unread: 0 },
      { name: 'verifier', role: 'verifier', type: 'verifier', model: 'sonnet', effort: 'medium', status: 'waiting', detail: '', owns: '', depends: [], posts: 0, unread: 0 },
    ],
  }
  const liveGraph = drawGraph(sample, 1, new Set(), false, true, true, 250, false, Infinity).svg!
  expect(liveGraph).toContain('packet-tail')
  expect(liveGraph).toContain('p-ping')
  expect(liveGraph).toContain('filter id="sh"')
  expect(liveGraph).not.toContain('id="hub"')
  expect(liveGraph).not.toContain('url(#hub)')
  expect(liveGraph).not.toContain('pattern')
  expect(liveGraph).not.toContain('class="surface"')
  const replayGraph = drawGraph(sample, 1, new Set(), true, false, false, 0, false, Infinity).svg!
  expect(replayGraph).toContain('packet-tail')
  expect(replayGraph).not.toContain('indefinite')
  expect(replayGraph).not.toContain('p-ping')
  const remounted = drawGraph(sample, 1, new Set(), true, false, false, 370, false, Infinity).svg!
  expect(remounted).toContain('animateMotion begin="-370ms" dur="0.84s"')
  expect(remounted).toContain('stroke-dashoffset" from="102" to="0" begin="-370ms" dur="0.84s"')
  expect(remounted).toContain('begin="436ms" dur="0.34s"')

  // Graph SVG legend reflects @all post counts and Expand @all toggle state
  expect(drawGraph(sample, 1, new Set(), false, true, false, 0, false, Infinity).svg!).toContain('no @all posts yet')
  const withAll = { ...sample, posts: [...sample.posts, { seq: 2, agent: 'coordinator', to: ['parser', 'verifier'], text: '@all sync', time: 't' }] }
  expect(drawGraph(withAll, 2, new Set(), false, true, false, 0, false, Infinity).svg!).toContain('>@all 1<')
  expect(drawGraph(withAll, 2, new Set(), false, true, false, 0, false, Infinity).svg!).toContain('@all posts, drawn by Expand @all')
  expect(drawGraph(withAll, 2, new Set(), false, true, false, 0, true, Infinity).svg!).toContain('@all posts, drawn as dashed arrows')
  expect(drawGraph(withAll, 1, new Set(), false, false, false, 0, false, Infinity).svg!).toContain('no @all posts yet')
})

test('member bees keep their wings, antennae, and striped body across statuses and energize when working', () => {
  const accent = '#628fd2'
  const parts = (svg: string) => svg.match(/<(?:path|ellipse) class="(?:bee-body|bee-abdomen|bee-stinger|bee-band-stripe|wing-front|wing-back)"[^>]+>/g)
  const coreBody = (svg: string) => svg.match(/<(?:path|ellipse) class="(?:bee-body|bee-abdomen|bee-stinger|bee-band-stripe)"[^>]+>/g)
  const active = memberBee(accent, 'working', 300, 'worker-a')
  const coord = memberBee(accent, 'coordinating', 300, 'coordinator')
  expect(active).toContain(`class="bee-body" fill="${accent}"`)
  expect(active).toContain('viewBox="0 0 48 32"')
  expect(active).not.toContain('shape-rendering="crispEdges"')
  expect(active).toContain('@media(prefers-reduced-motion:reduce)')
  expect(active).toContain('svg[data-mode=dark]')
  expect(active).toContain('@keyframes w-flap-l')
  expect(active).toContain('@keyframes w-flap-r')
  expect(coord).toContain('@keyframes c-flap-l')
  expect(coord).toContain('radialGradient id="bg"')
  expect(parts(active)).toHaveLength(6)
  expect(parts(coord)).toEqual(parts(active))
  expect(active).not.toContain('<g class="bee-crown">')
  expect(coord).toContain('<g class="bee-crown">')
  // Status-based crown fallback survives a pause; paused workers still get no crown
  const pausedCoord = memberBee(accent, 'coordinating', 300, 'coordinator', true)
  expect(pausedCoord).toContain('<g class="bee-crown">')
  expect(pausedCoord).toContain('stasis-bar')
  expect(memberBee(accent, 'working', 300, 'worker-a', true)).not.toContain('<g class="bee-crown">')
  // Different accent colors share the exact same body geometry and size, differing only in fill color
  const altAccent = '#338f83'
  const altActive = memberBee(altAccent, 'working', 300, 'worker-a')
  expect(altActive.replace(`fill="${altAccent}"`, `fill="${accent}"`)).toBe(active)
  for (const status of ['idle', 'waiting', 'not in session', 'not started', 'paused', 'failed', 'unreachable', 'stopped', 'closed', 'killed']) {
    const resting = memberBee(accent, status, 300, `seed-${status}`)
    expect(parts(resting)).toHaveLength(6)
    expect(coreBody(resting)).toEqual(coreBody(active))
    expect(resting).toContain('<g class="bee-antennae">')
    expect(resting).toContain('<g class="bee-eyes">')
    expect(resting).not.toContain('<g class="bee-crown">')
    expect(resting).not.toContain('@keyframes w-flap-l')
    expect(resting).not.toContain('@keyframes c-flap-l')
    // Only the coordinator wears the crown group, including while waiting, paused, or closed
    expect(memberBee(accent, status, 300, `seed-${status}`, false, true)).toContain('<g class="bee-crown">')
    // No opacity:.5 washout or enclosing hexagon cell on any status
    expect(resting).not.toContain('svg{opacity:.5}')
    expect(resting).not.toContain('stasis-hex')
    expect(resting).not.toContain('retired-hex')
    expect(resting).toContain('@media(prefers-reduced-motion:reduce)')
    expect(resting).toContain('svg[data-mode=dark]')
    expect([status, resting.includes('@keyframes ')]).toEqual([status, !FINISHED.includes(status)])
  }
  // one family with the hive bees: the same wing and honey in both themes
  for (const shared of ['--wing-back:#4b8f91', '--wing-back:#99c8c8', '--honey:#e8a848']) expect(active).toContain(shared)
  expect(hiveArt('sleep')).toContain('--wing:#4b8f91;--honey:#e8a848')
  expect(hiveArt('sleep')).toContain('svg[data-mode=dark]')
  // a paused run is the waiting tone in its icon as in its emblem, not a colour of its own
  expect(semanticIcon('paused')).toContain(semanticIcon('warn').match(/--ic:#[0-9a-f]{6}/)![0])
})

test('a wait on a substring process match is caught; an exact match or a single look is not', () => {
  // the stall this guards: `xcodebuild` also matches a running `xcodebuildmcp` server, so the loop never breaks
  for (const stuck of [
    'for i in $(seq 1 55); do pgrep -f "[x]codebuild" >/dev/null || break; sleep 10; done; ls build.sh',
    'while pgrep -f xcodebuild >/dev/null; do sleep 10; done',
    'until ! pgrep -lf xcodebuild; do :; done',
    // an -x in a comment, in the pattern or in a later command excuses nothing
    "while pgrep -f '[x]codebuild' # use -x later\ndo sleep 10; done",
    'while pgrep -f "xcodebuild -exportArchive"; do sleep 5; done',
    'while pgrep -f xcodebuild; do sleep 5; done; tar -xf a.tar',
    'while pgrep --full xcodebuild; do sleep 5; done',
    'P=pgrep; while $P -f xcodebuild; do sleep 5; done; echo pgrep -f done',
    `sh -c 'while pgrep -f xcodebuild; do sleep 5; done'`,
    // a later value does not undo an earlier one, and a wrapper's own value is no command
    'P=pgrep; while $P -f xcodebuild; do sleep 1; done; P=true',
    'while true; do exec -a foo pgrep -f xcodebuild; sleep 1; done',
    // an -x inside a valued option's attached value is no -x
    'while pgrep -ux -f xcodebuild; do sleep 1; done',
    'while pgrep -Gx -f xcodebuild; do sleep 1; done',
    // a loop opened in a subshell, a group, an `if`, after `!` or `time`, or a function calling itself, still waits
    '( while pgrep -f x; do sleep 1; done )',
    '{ while pgrep -f x; do sleep 1; done; }',
    'if true; then while pgrep -f x; do sleep 1; done; fi',
    '! while pgrep -f x; do sleep 1; done',
    'time while pgrep -f x; do sleep 1; done',
    'f(){ pgrep -f x && { sleep 1; f; }; }; f',
    'function f { pgrep -f x && sleep 1 && f; }; f',
  ]) expect([stuck, waitsOnLooseMatch(stuck)]).toEqual([stuck, true])
  for (const fine of [
    'while pgrep -x xcodebuild >/dev/null; do sleep 10; done',
    'while pgrep -fx "xcodebuild -quiet" >/dev/null; do sleep 10; done',
    'pgrep -fl "xcodebuild -" | head -2; ./build.sh',
    'while kill -0 "$pid" 2>/dev/null; do sleep 5; done',
    'sleep 1; pgrep xcodebuild',
    // one look after one sleep waits on nothing: no loop depends on the lookup
    'sleep 30; pgrep -u me -f xcodebuild',
    'sleep 1; pgrep --uid 1000 -f xcodebuild',
    // `sleep` as the pattern looked for is no wait
    'pgrep -fl sleep',
    'pgrep -f "while true" | head -1',
    'while pgrep -u me -x xcodebuild; do sleep 5; done',
    'while pgrep --full --exact "xcodebuild -quiet"; do sleep 5; done',
    // an f inside a valued option's attached value is no -f
    'while pgrep -ufoo xcodebuild; do sleep 1; done',
    'while pgrep -xu foo -f xcodebuild; do sleep 1; done',
  ]) expect([fine, waitsOnLooseMatch(fine)]).toEqual([fine, false])
})

test('a fenced report wakes nobody it names, whatever tildes it holds', () => {
  const members = { coordinator: { role: 'coordinator', last_read_seq: 0 }, parser: { role: 'worker', last_read_seq: 0 }, api: { role: 'worker', last_read_seq: 0 } }
  const report = '  @parser has no findings\n~~~\n@api closed F1\n~~~~~\n@parser again'
  expect(targets(`@coordinator HAND-BACK: put here.\n${report}`, members, 'api')).toEqual(['coordinator', 'parser'])
  expect(targets(`@coordinator HAND-BACK: put here.\n${fenced(report)}`, members, 'api')).toEqual(['coordinator'])
  expect(fenced('plain')).toBe('~~~\nplain\n~~~')
})

test('guard handles ambiguous commands, parent repositories and arithmetic shifts', async () => {
  const $ = mockGuardEngine()
  for (const command of [
    'git -C .. commit -m x',
    '$(echo git commit -am x)',
    'eval "$(echo git commit -am x)"',
    'python3 -c "git commit"',
    'git fast-import', 'git quiltimport',
    'GIT_CONFIG_GLOBAL=/tmp/config git publish',
    'git -c include.path=/tmp/config publish',
    'printf config > /tmp/gitconfig; git publish',
    // A space in a quoted or escaped target once cut it short ("/repo), so the alias it installs went unseen.
    `printf '[alias]\\n ship = commit\\n' >> "/repo with spaces/.git/config"; git ship -m x`,
    "printf x >> '/repo with spaces/.git/config'; git ship -m x",
    'printf x >> /repo\\ with\\ spaces/.git/config; git ship -m x',
    'printf x >| /repo/.git/config; git ship -m x',
    // A quoted `;` in an earlier -c value once ended the search before the include that defines the alias.
    "git -c 'user.name=a;b' -c include.path=/tmp/swarm-aliases ship -m x",
    "git -c 'include.path=/tmp/swarm-aliases' ship -m x",
    "git -c 'includeIf.gitdir:/repo/.path=/tmp/swarm-aliases' ship -m x",
    'git --config-env=include.path=ALIASES ship -m x',
    'echo $[1<<2]\ngit commit -m x',
  ]) expect(await commitsInSharedCheckout($, command, '/project/sub'), command).toBe(true)
  const member = { role: 'worker' as const, last_read_seq: 0 }
  expect(actsAsAnother('python3 /p/board.py DIR post parser "I checked board*.py"', 'parser', member)).toBeUndefined()
  expect(substitutions('echo $[$(printf 1)]')).toEqual(['printf 1'])
  expect(actsAsAnother('B=/p/board.py; python3 "$B" DIR close', 'parser', member)).toBeDefined()
  expect(actsAsAnother('echo $[1<<2]\npython3 /p/board.py DIR close', 'parser', member)).toBeDefined()
  expect(waitsOnLooseMatch('while pkill -0 -f "build -x"; do sleep 1; done')).toBe(true)
  expect(waitsOnLooseMatch('while pgrep --full "build -x"; do sleep 1; done')).toBe(true)
  expect(waitsOnLooseMatch("printf '%s\\n' pgrep -f build; sleep 1")).toBe(false)
  expect(waitsOnLooseMatch('while timeout 2 /usr/bin/pgrep -f build; do sleep 1; done')).toBe(true)
  const roots = {
    fs: { stat: async (path: string) => ({ realPath: path }) },
    process: { run: async (args: string[]) => ({
      exitCode: 0, stdout: args[2] === '/repo/sandbox' ? '/repo/sandbox\n' : '/repo\n',
    }) },
  } as never
  expect(await commitsInSharedCheckout(roots, 'git -C ../sandbox commit', '/repo/app')).toBe(false)
  expect(await commitsInSharedCheckout(roots, 'git -C ../sibling commit', '/repo/app')).toBe(true)
})

test('a glob that names the board script and inline code that names a commit are read as what they run', async () => {
  const $ = mockGuardEngine()
  const worker = { role: 'worker', last_read_seq: 0 }
  for (const hidden of ['python3 /p/board.p? DIR close', 'python3 /p/boar* DIR close', 'python3 /p/[b]oard.py DIR close', 'python3 /p/verify.p[xy] DIR app accept c1',
    // a variable that holds the command and the glob, and too many ways to fill the words in to try one by one
    "for P in 'python3 /p/boar*'; do $P DIR close; done", "for P in 'env /p/[b]oard.p?'; do $P DIR close; done",
    'for X in a b c d e; do python3 /p/boar* DIR close $X $X $X; done', "for X in a b c d e; do python3 /p/bo''ard.py DIR close $X $X $X; done"]) {
    expect([hidden, actsAsAnother(hidden, 'parser', worker) !== undefined]).toEqual([hidden, true])
  }
  for (const plain of ['python3 /p/board.py DIR read parser', 'ls /p/*.md', 'python3 /p/bored.p? DIR close', "for P in 'python3 /p/boar*'; do echo $P; done", 'for X in a b c d e; do ls *.md $X $X $X; done']) {
    expect([plain, actsAsAnother(plain, 'parser', worker)]).toEqual([plain, undefined])
  }
  for (const commits of [`python3 -c "import subprocess; subprocess.run(['git','commit','-am','x'])"`, `node -e "require('child_process').execFileSync('git', ['commit', '-am', 'x'])"`]) {
    expect([commits, await commitsInSharedCheckout($, commits, '/project')]).toEqual([commits, true])
  }
  expect(await commitsInSharedCheckout($, 'python3 -c "print(1)"', '/project')).toBe(false)
})

test('figuresIn reads the token figures a message names, however written', () => {
  expect(figuresIn('give it 3M, or 2.5 mln; not 500k but 3,000,000 or 1 250 000 or 660000')).toEqual([3_000_000, 2_500_000, 500_000, 3_000_000, 1_250_000, 660_000])
  expect(figuresIn('0.125M and 2,5 mln')).toEqual([125_000, 2_500_000])
  expect(figuresIn('wait 5 minutes, use 3 workers on #1361 and 0.7 lambda')).toEqual([])
})

test('motion helpers guard zero/NaN/negative inputs and produce deterministic seeded variety', () => {
  expect([elapsedMs(-10), elapsedMs(NaN), elapsedMs(Infinity), elapsedMs(42.9)]).toEqual([0, 0, 0, 42])
  // loopDelay guards non-positive/NaN duration and normalizes negative phase via Euclidean modulo
  for (const bad of [0, -100, NaN, Infinity, 0.4]) expect(loopDelay(250, bad, 50)).toBe('0ms')
  expect(loopDelay(0, 1000, 0)).toBe('0ms')
  expect(loopDelay(250, 1000, 0)).toBe('-250ms')
  expect(loopDelay(0, 1000, -50)).toBe('-950ms')
  expect(loopDelay(10, 1000, -1060)).toBe('-950ms')
  expect(loopDelay(10, 1000, NaN)).toBe('-10ms')
  expect(loopDelay(-50, 1000, -50)).not.toMatch(/--/)

  // hashSeed is deterministic unsigned 32-bit FNV-1a
  const h1 = hashSeed('worker-alpha')
  expect(h1).toBe(hashSeed('worker-alpha'))
  expect(h1).toBeGreaterThanOrEqual(0)
  expect(h1).toBeLessThanOrEqual(0xffffffff)
  expect(hashSeed('worker-alpha')).not.toBe(hashSeed('worker-beta'))
  expect(hashSeed(42)).toBe(hashSeed('42'))

  // pickVariant stays in [0, count - 1] and guards count <= 1 / NaN
  for (const bad of [0, 1, -3, NaN, Infinity]) expect(pickVariant('worker-a', bad)).toBe(0)
  const picks = new Set(Array.from({ length: 40 }, (_, i) => pickVariant(`worker-${i}`, 4)))
  expect(picks).toEqual(new Set([0, 1, 2, 3]))

  // seededPhase stays in [0, duration - 1] and guards bad duration
  for (const bad of [0, -100, NaN, Infinity, 0.5]) expect(seededPhase('worker-a', 'salt', bad)).toBe(0)
  const p = seededPhase('worker-a', 'fl', 2800)
  expect(p).toBe(seededPhase('worker-a', 'fl', 2800))
  expect(p).toBeGreaterThanOrEqual(0)
  expect(p).toBeLessThan(2800)
  expect(seededPhase('worker-a', 'fl', 2800)).not.toBe(seededPhase('worker-a', 'hv', 2800))
})

// The statuses a member ends in: drawn at rest, whatever the clock says.
const FINISHED: readonly string[] = ['closed', 'killed']
test('a finished member rests: its dot and its bee are one still drawing at any time, and every other status moves', () => {
  for (const status of [...Object.keys(STATUS_LOOP_MS), ...FINISHED]) {
    for (const draw of [(at: number): string => statusDot(status, at, 'w1'), (at: number): string => memberBee('#628fd2', status, at, 'w1')]) {
      expect([status, draw(0).includes('infinite'), draw(0) === draw(1234)]).toEqual([status, !FINISHED.includes(status), FINISHED.includes(status)])
    }
  }
  // Nor is a finished bee picked from several: the seed chose a motion, and there is none.
  for (const status of FINISHED) expect(new Set(Array.from({ length: 20 }, (_, i) => memberBee('#628fd2', status, 0, `w${i}`))).size).toBe(1)
})

test('beehive palette covers all 10 statusDot statuses, swarmEmblem states, semanticIcon kinds, and an explicit progressBar viewBox', () => {
  const allStatuses = ['coordinating', 'working', 'waiting', 'paused', 'not started', 'closed', 'killed', 'stopped', 'failed', 'unreachable'] as const
  const dots = new Map<string, string>()
  for (const status of allStatuses) {
    const svg = statusDot(status, 350, 'worker-1')
    expect(svg).toContain('viewBox="0 0 12 12"')
    expect([status, svg.includes('prefers-reduced-motion:reduce')]).toEqual([status, !FINISHED.includes(status)])
    expect(svg).toContain('svg[data-mode=dark]')
    expect(svg).not.toMatch(/NaN|Infinity|--\d/)
    dots.set(status, svg)
  }
  // Every status renders a distinct SVG grammar
  expect(new Set(dots.values()).size).toBe(allStatuses.length)
  // Fallback status renders cleanly without motion, as the coordinator between turns and a member with no agent listed do
  const fallback = statusDot('unknown-custom-state', 100)
  for (const status of ['idle', 'not in session']) expect([status, statusDot(status, 100)]).toEqual([status, fallback])
  expect(fallback).toContain('viewBox="0 0 12 12"')
  expect(fallback).not.toContain('@keyframes')
  // Distinct statusInk mapping while statusKey preserves paused/stopped/unreachable
  expect([statusKey('paused'), statusInk('paused')]).toEqual(['paused', 'warning'])
  expect([statusKey('stopped'), statusInk('stopped')]).toEqual(['stopped', 'error'])
  expect([statusKey('unreachable'), statusInk('unreachable')]).toEqual(['unreachable', 'error'])

  // swarmEmblem covers all 6 states with distinct badges/motion
  const emblems = new Map<string, string>()
  for (const state of ['working', 'coordinating', 'paused', 'attention', 'idle', 'closed'] as const) {
    const svg = swarmEmblem(state, 240)
    expect(svg).toContain('viewBox="0 0 20 20"')
    expect(svg).not.toMatch(/NaN|Infinity/)
    emblems.set(state, svg)
  }
  expect(new Set(emblems.values()).size).toBe(6)
  expect(emblems.get('attention')).toContain('emb-ring')
  expect(emblems.get('idle')).not.toContain('emb-ring')
  expect(emblems.get('closed')).not.toContain('emb-ring')

  // semanticIcon covers all 6 kinds with distinct glyphs
  const icons = (['pass', 'ready', 'warn', 'error', 'info', 'paused'] as const).map(kind => semanticIcon(kind))
  expect(new Set(icons).size).toBe(6)
  for (const icon of icons) expect(icon).toContain('viewBox="0 0 12 12"')

  // progressBar uses explicit outer viewBox, no nested <svg>, and supports custom widths
  const bar = progressBar(0.4, 'accent', true, 150, 120)
  expect(bar).toContain('viewBox="0 0 120 6" width="120" height="6"')
  expect(bar.match(/<svg\b/g)?.length).toBe(1)
  expect(bar).toContain('class="shimmer"')
  expect(progressBar(0.4, 'accent', false, 0, NaN)).toContain('viewBox="0 0 200 6" width="200" height="6"')

  // liveIndicator
  expect(liveIndicator(250)).toContain('viewBox="0 0 16 16"')
  expect(liveIndicator(250)).toContain('@keyframes breath')
})

test('hiveArt paused/attention/unknown and deterministic memberBee animation variety across all statuses', () => {
  const pausedArt = hiveArt('paused', 300)
  const attentionArt = hiveArt('attention', 300)
  const sleepArt = hiveArt('sleep', 300)
  expect(pausedArt).toContain('viewBox="0 0 44 22"')
  expect(pausedArt).not.toBe(sleepArt)
  expect(attentionArt).toContain('radialGradient id="hg"')
  expect(attentionArt).not.toBe(sleepArt)
  expect(hiveArt('unknown-mood' as never, 300)).toBe(sleepArt)

  // Every status that moves exhibits deterministic multi-variant animation variety across distinct seeds
  const expectedVariants: Record<string, number> = {
    working: 4, coordinating: 3, waiting: 4, 'not started': 3, paused: 3,
    stopped: 3, failed: 3, unreachable: 3,
  }
  const seeds = Array.from({ length: 40 }, (_, i) => `member-seed-${i}`)
  for (const [status, count] of Object.entries(expectedVariants)) {
    const keyframeSets = new Set<string>()
    for (const seed of seeds) {
      const svg = memberBee('#628fd2', status, 250, seed)
      expect(svg).toContain('viewBox="0 0 48 32"')
      expect(svg).not.toContain('svg{opacity:.5}')
      expect(svg).not.toMatch(/NaN|Infinity|--\d/)
      const names = [...svg.matchAll(/@keyframes ([a-z0-9-]+)/g)].map(m => m[1]).sort().join(',')
      expect(names.length).toBeGreaterThan(0)
      keyframeSets.add(names)
    }
    expect(keyframeSets.size).toBe(count)
  }
  // isPaused=true turns non-terminal bees into paused stasis, while terminal/broken statuses keep their own visuals
  expect(memberBee('#628fd2', 'working', 250, 'w1', true)).toContain('stasis-bar')
  expect(memberBee('#628fd2', 'killed', 250, 'w1', true)).toContain('retire-badge')
  expect(memberBee('#628fd2', 'failed', 250, 'w1', true)).toContain('err-mark')

  // roster detailOf heavy & paused regression
  const heavyHint = { type: 'explorer', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: false, blocked_on: [], asked: 0, unreachable: false, heavy: true }
  expect(detailOf('waiting', heavyHint)).toBe('context ceiling reached')
  expect(detailOf('waiting', heavyHint, true)).toBe('its token budget is spent')
})

test('Bug 1 & Bug 7: clip() and openedText() keep ellipsis inside closing fence and strip dangling Markdown markers', () => {
  // Bug 1: clip() places … inside closing fence for backticks, tildes, and 4-backtick fences
  const backtickClip = clip(`\`\`\`ts\n${'const a = 1\n'.repeat(60)}\`\`\``, 80)
  expect(backtickClip).toMatch(/ …\n```$/)
  expect((backtickClip.match(/^```/gm) ?? []).length).toBe(2)

  const quadClip = clip(`\`\`\`\`md\n${'line item\n'.repeat(40)}\`\`\`\``, 80)
  expect(quadClip).toMatch(/ …\n````$/)

  // Bare opener edge case: cut lands right on the opening fence line (```ts) so … goes on its own line inside the fence
  const bareOpenerText = `${'a'.repeat(40)}\n\`\`\`ts\n${'x'.repeat(100)}\n\`\`\``
  const bareClip = clip(bareOpenerText, 47)
  expect(bareClip).toBe(`${'a'.repeat(40)}\n\`\`\`ts\n…\n\`\`\``)

  // openedText() bare opener edge case when OPEN_LIMIT lands on opening fence line
  const longPrefix = `${'a'.repeat(19_993)}\n\`\`\`ts\n${'x'.repeat(100)}\n\`\`\``
  const openedBare = openedText(post(longPrefix))
  expect(openedBare).toMatch(/\n```ts\n…\n```\n\n\(\d+ more characters\./)

  // Bug 7: clip() strips dangling empty Markdown markers (including Unicode bullet •) before …
  for (const marker of ['- ', '* ', '+ ', '• ', '1. ', '2) ', '- [ ] ', '- [x] ', '## ', '> ']) {
    const prefix = 'Intro line with content here'
    const text = `${prefix}\n${marker}${'word '.repeat(20)}`
    const cutLen = prefix.length + 1 + marker.length + 2
    const clipped = clip(text, cutLen)
    expect(clipped, `marker ${JSON.stringify(marker)}`).toBe(`${prefix} …`)
  }
  // Inside an open code fence, trailing markers are code and stay inside the fence
  const fencedDash = clip(`\`\`\`diff\ncontext line here\n- ${'x'.repeat(80)}\n\`\`\``, 29)
  expect(fencedDash).toMatch(/\n- …\n```$/)
})

test('Bug 10: liveIndicator uses 2.4s breath with 1.2s stagger, opt-out reduced motion, and data-mode=dark', () => {
  const svg = liveIndicator(300)
  expect(svg).toContain('animation:breath 2.4s')
  expect(svg).toContain('-300ms')
  expect(svg).toContain('-1500ms')
  expect(svg).toContain('@media(prefers-reduced-motion:reduce){.breath{animation:none;opacity:0}}')
  expect(svg).toContain('svg[data-mode=dark]')
})

test('an indented `+` is code, not an empty list item: the clip keeps it', () => {
  expect(clip('intro\n\n    value\n    +\n    next', 23)).toContain('+')
})

// Seen live (2026-11-25): `fable=none`, and two Sonnet workers consulted the session's Fable advisor.
test('a family the run keeps a member off bars a session advisor of that family, and its tokens are counted apart', async () => {
  const limits = { budget: '2568000', opus: 'none', fable: 'none' }
  expect(advisorBarred(limits, 'fable', 'worker', 'core')).toEqual({ family: 'fable', allowed: [] })
  expect(advisorBarred(limits, 'claude-opus-5-6', 'worker', 'core')).toEqual({ family: 'opus', allowed: [] })
  expect(advisorBarred({ opus: 'investigator' }, 'opus', 'worker', 'core')).toEqual({ family: 'opus', allowed: ['investigator'] })
  expect([
    advisorBarred({ opus: 'investigator,core' }, 'opus', 'worker', 'core'), advisorBarred({ opus: 'investigator' }, 'opus', 'investigator', 'inv'),
    advisorBarred(limits, 'sonnet', 'worker', 'core'), advisorBarred(limits, undefined, 'worker', 'core'), advisorBarred(limits, '  ', 'worker', 'core'),
    advisorBarred(undefined, 'fable', 'worker', 'core'), advisorBarred({ budget: '1' }, 'fable', 'worker', 'core'),
  ]).toEqual([undefined, undefined, undefined, undefined, undefined, undefined, undefined])
  const usage = [
    { model: 'claude-sonnet-5-6', input_tokens: 30, output_tokens: 11_429, cache_creation_input_tokens: 130_395, cache_read_input_tokens: 1_361_019 },
    { model: 'claude-fable-5-2', input_tokens: 117_096, output_tokens: 18_544, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 },
    { model: 'claude-haiku-5-5', input_tokens: 500, output_tokens: 50 },  // a summary or a classifier call: nobody's advisor
  ]
  const spent = advisorSpent(usage, 'fable', 'claude-sonnet-5-6', familyOf)
  expect(spent).toEqual({ input_tokens: 117_096, output_tokens: 18_544, cache_creation_input_tokens: 0, cache_read_input_tokens: 0, model: 'claude-fable-5-2' })
  expect(owedOf(spent, undefined)).toEqual({ amount: 135_640, detail: '117096,0,0,18544' })
  expect(owedOf(spent, { ...spent, input_tokens: 100_000, output_tokens: 18_544 })).toEqual({ amount: 17_096, detail: '17096,0,0,0' })
  expect(owedOf(spent, spent).amount).toBe(0)
  // No advisor set, or one of the member's own family: nothing can be told apart, so nothing is charged twice.
  expect(advisorSpent(usage, '', 'claude-sonnet-5-6', familyOf).input_tokens).toBe(0)
  expect(advisorSpent(usage, 'sonnet', 'claude-sonnet-5-6', familyOf).input_tokens).toBe(0)
  expect(advisorSpent(undefined, 'fable', 'claude-sonnet-5-6', familyOf).input_tokens).toBe(0)
})

// Seen live (2026-12-12): @trust ran claude-opus-5-5 and its advisor answered on claude-opus-5-5, which the host's
// per-model usage cannot tell from the member's own tokens.
test('an advisor is charged apart by model id, not family: the same id is inseparable and another id of that family is not', () => {
  const usage = [
    { model: 'claude-sonnet-5-6', input_tokens: 1_000 },  // the member's own model, holding its own tokens too
    { model: 'claude-sonnet-5', input_tokens: 400 },  // the advisor, another id of the member's own family
    { model: 'claude-opus-5-6', input_tokens: 50 },
  ]
  expect(advisorSpent(usage, 'sonnet', 'claude-sonnet-5-6', familyOf)).toEqual({ input_tokens: 400, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0, model: 'claude-sonnet-5' })
  expect(advisorSpent([{ model: 'claude-opus-5-6', input_tokens: 900 }], 'opus', 'claude-opus-5-6', familyOf).input_tokens).toBe(0)
  expect(advisorSpent(usage, 'opus', 'claude-sonnet-5-6', familyOf).input_tokens).toBe(50)
  // a member's model the host did not report skips nothing: its own family's entries cannot be told apart
  expect(advisorSpent(usage, 'sonnet', '', familyOf).input_tokens).toBe(1_400)
})

// Seen live (2026-12-12): an Opus member's Opus advisor was logged with no word of why, and the same ids answer that
// question on their own whether or not the host reported the usage that time.
test('an advisor call\'s reason is the same-model one whenever the id is one the member ran on, and the host\'s otherwise', () => {
  const opus = new Set(['claude-opus-5-6'])
  const moved = new Set(['claude-opus-5-6', 'claude-sonnet-5-6'])
  expect(advisorGap('claude-opus-5-6', opus, true)).toEqual({ reason: 'same model as the member', noFigure: false })
  // the overlapping case: no usage at all, and the ids still say what no upgrade can change
  expect(advisorGap('claude-opus-5-6', opus, false)).toEqual({ reason: 'same model as the member', noFigure: false })
  // a member that changed model keeps its earlier id: the advisor on that one shares the entry all the same
  expect(advisorGap('claude-opus-5-6', moved, true)).toEqual({ reason: 'same model as the member', noFigure: false })
  expect(advisorGap('claude-opus-5-6', new Set(['claude-sonnet-5-6']), false)).toEqual({ reason: 'host reported none', noFigure: true })
  expect(advisorGap('', new Set(['claude-sonnet-5-6']), false)).toEqual({ reason: 'host reported none', noFigure: true })
  expect(advisorGap('', new Set(['claude-sonnet-5-6']), true)).toEqual({ reason: 'advisor model unknown', noFigure: true })
  expect(advisorGap('claude-opus-5-6', new Set(), true)).toEqual({ reason: 'member model unknown', noFigure: true })
  // the figure can be read: another known id with usage reported is charged, and says nothing of the kind
  expect(advisorGap('claude-fable-5-2', new Set(['claude-sonnet-5-6']), true)).toBeUndefined()
  expect(advisorGap('', new Set(), true)).toEqual({ reason: 'advisor model unknown', noFigure: true })
  // nor on the member's own model, once all the member's own steps are known to take off the total
  expect(advisorGap('claude-opus-5-6', opus, true, true)).toBeUndefined()
  expect(advisorGap('claude-opus-5-6', opus, false, true)).toEqual({ reason: 'same model as the member', noFigure: false })
})

// Seen live: a member resumed on another model keeps its earlier id's usage entry, and an advisor of that family
// charged the member's own tokens a second time under the new one.
test('advisor spend skips every id the member ran on, not only the one it runs on now', () => {
  const usage = [
    { model: 'claude-opus-5-6', input_tokens: 900 },  // the member's own, before it moved to sonnet
    { model: 'claude-sonnet-5-6', input_tokens: 1_000 },  // the member's own now
    { model: 'claude-opus-5-4', input_tokens: 40 },  // the advisor, another opus id
  ]
  const own = new Set(['claude-opus-5-6', 'claude-sonnet-5-6'])
  expect(advisorSpent(usage, 'opus', own, familyOf)).toEqual({ input_tokens: 40, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0, model: 'claude-opus-5-4' })
  // the current id alone would have billed the member's earlier 900 as the advisor's
  expect(advisorSpent(usage, 'opus', 'claude-sonnet-5-6', familyOf).input_tokens).toBe(940)
  expect(advisorSpent(usage, 'sonnet', own, familyOf).input_tokens).toBe(0)
  // with the member's own steps known, what they do not account for is the advisor's, and never less than nothing
  const steps = new Map([['claude-opus-5-6', { input_tokens: 300, output_tokens: 7, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }]])
  expect(advisorSpent(usage, 'opus', own, familyOf, steps)).toMatchObject({ input_tokens: 640, output_tokens: 0 })
  expect(advisorSpent(usage, 'sonnet', own, familyOf, steps).input_tokens).toBe(0)
})

test('a not-started bee keeps its pips and its antenna inside the icon at the peak of its motion', () => {
  const seeds = Array.from({ length: 40 }, (_, n) => `seed-${n}`).map(seed => memberBee('#628fd2', 'not started', 0, seed))
  const pips = seeds.find(svg => svg.includes('qp3'))!
  const peek = seeds.find(svg => svg.includes('n-perk'))!
  // scaled about the icon's origin, the last pip left the 48-unit frame at its peak
  expect(pips).toContain('.q-pip{transform-box:fill-box;transform-origin:center}')
  // Read the emitted antenna top directly from the generated path, then add the peak hop and perk offsets.
  // The antennae group's first path data: '<g class="bee-antennae"><path fill="var(--antennae)" d="M10 8h2v4h-2z"/>' → "M10 8h2v4h-2z";
  // rejects '<g class="bee-eyes"><path fill="var(--ink)" d="M12 16h4v4h-4z"/>'.
  // https://regex101.com/?flavor=javascript&regex=%3Cg%20class%3D%22bee-antennae%22%5B%5E%3E%5D%2A%3E%3Cpath%5B%5E%3E%5D%2A%20d%3D%22%28%5B%5E%22%5D%2B%29%22&flags=gm&testString=%3Cg%20class%3D%22bee-antennae%22%3E%3Cpath%20fill%3D%22var%28--antennae%29%22%20d%3D%22M10%208h2v4h-2z%22%2F%3E%3C%2Fg%3E%0A%3Cg%20class%3D%22bee-eyes%22%3E%3Cpath%20fill%3D%22var%28--ink%29%22%20d%3D%22M12%2016h4v4h-4z%22%2F%3E%3C%2Fg%3E
  const antPath = /<g class="bee-antennae"[^>]*><path[^>]* d="([^"]+)"/.exec(peek)![1]!
  // The y of every move-to: "M10 8h2v4h-2zM14 8h2v2h-2z" → "8", "8"; "h2v4h-2z" has no move-to and yields nothing.
  // https://regex101.com/?flavor=javascript&regex=M%5B%5Cd.%5D%2B%20%28%5B%5Cd.%5D%2B%29&flags=gm&testString=M10%208h2v4h-2zM14%208h2v2h-2z%0Ah2v4h-2z
  const antYs = [...antPath.matchAll(/M[\d.]+ ([\d.]+)/g)].map(m => Number(m[1]))
  expect(antYs.length).toBeGreaterThan(0)
  // The 55% offset inside n-hop: "@keyframes n-hop{0%{transform:translateY(1px)}55%{transform:translateY(-2px)}}" → "-2";
  // rejects "@keyframes n-perk{55%{transform:translateY(-2px)}}".
  // https://regex101.com/?flavor=javascript&regex=n-hop%5C%7B.%2A%3F55%25%5C%7Btransform%3AtranslateY%5C%28%28-%3F%5B%5Cd.%5D%2B%29px%5C%29&flags=gm&testString=%40keyframes%20n-hop%7B0%25%7Btransform%3AtranslateY%281px%29%7D55%25%7Btransform%3AtranslateY%28-2px%29%7D%7D%0A%40keyframes%20n-perk%7B55%25%7Btransform%3AtranslateY%28-2px%29%7D%7D
  const hop = Number(/n-hop\{.*?55%\{transform:translateY\((-?[\d.]+)px\)/.exec(peek)![1])
  // The 55% offset inside n-perk: "@keyframes n-perk{0%{transform:translateY(0)}55%{transform:translateY(-2px)}}" → "-2";
  // rejects "@keyframes n-hop{55%{transform:translateY(-2px)}}".
  // https://regex101.com/?flavor=javascript&regex=n-perk%5C%7B.%2A%3F55%25%5C%7Btransform%3AtranslateY%5C%28%28-%3F%5B%5Cd.%5D%2B%29px%5C%29&flags=gm&testString=%40keyframes%20n-perk%7B0%25%7Btransform%3AtranslateY%280%29%7D55%25%7Btransform%3AtranslateY%28-2px%29%7D%7D%0A%40keyframes%20n-hop%7B55%25%7Btransform%3AtranslateY%28-2px%29%7D%7D
  const perk = Number(/n-perk\{.*?55%\{transform:translateY\((-?[\d.]+)px\)/.exec(peek)![1])
  expect(Math.min(...antYs) + hop + perk).toBeGreaterThanOrEqual(0)
  // pixel-perfect motion across all statuses: no blurry rotate() transforms on the pixel sprite
  for (const status of ['working', 'coordinating', 'idle', 'waiting', 'not in session', 'not started', 'paused', 'closed', 'killed', 'stopped', 'failed', 'unreachable']) {
    for (let i = 0; i < 12; i++) {
      expect(memberBee('#628fd2', status, 0, `px-${i}`)).not.toContain('rotate(')
    }
  }
})

test('TS audit regressions (#2, #4, #8, #11, #17): figuresIn thousands+unit, asksLiftBudget, clipPlain, hasHiddenBoardLimit, and silent false positives', () => {
  // Bug #11: comma-grouped thousands with k/M suffixes vs European decimal commas
  expect(figuresIn('2,000k and 15,000k and 1,200,000k')).toEqual([2_000_000, 15_000_000, 1_200_000_000])
  expect(figuresIn('2,5 mln and 0,125M and 1,000M')).toEqual([2_500_000, 125_000, 1_000_000_000])

  // Bug #2 helper: asksLiftBudget matches explicit lift/clear/zero requests and respects negations
  for (const pos of [
    'no budget',
    'no token budget',
    'remove budget',
    'lift the token budget',
    'clear budget',
    'disable the budget',
    'zero out the budget',
    'unlimited budget',
    'uncapped budget',
    'budget=0',
    'budget=',
    'limit budget= ',
    'set budget to 0',
    'budget to unlimited',
    'budget to none',
    'budget to off',
    "don't stop at 1M, remove the budget",
  ]) {
    expect(asksLiftBudget(pos), pos).toBe(true)
  }
  for (const neg of [
    "don't remove budget",
    'do not lift the token budget',
    'never clear budget',
    "don't set budget to 0",
    'do not set budget=0',
    'no budget change',
    'no budget changes',
    'make no budget changes for this run',
    'No budget increases. Keep the current cap.',
    'There is no budget left; stop all agents.',
    'There is no budget currently available. Stop all agents.',
    'no budget still remaining',
    'budget=0.5M',
    'budget=0,5M',
    'budget=3000000',
    'budget= 3000000',
    'give it 3M',
  ]) {
    expect(asksLiftBudget(neg), neg).toBe(false)
  }

  // Bug #17: clipPlain cuts cleanly at word + grapheme/surrogate boundary with … and no Markdown fence closing
  const mdDiff = `diff --git a/README.md b/README.md\n+\`\`\`ts\n+${'const x = 1\n'.repeat(20)}`
  const plainClip = clipPlain(mdDiff, 60)
  expect(plainClip.endsWith(' …')).toBe(true)
  expect(plainClip).not.toContain('\n```')
  const emojiPlain = clipPlain(`${'a'.repeat(19)}😀${'b'.repeat(20)}`, 20)
  expect(emojiPlain).toBe(`${'a'.repeat(19)} …`)
  const dashDiff = clipPlain(`diff --git a/f b/f\n- removed line here\n- ${'x'.repeat(40)}`, 40)
  expect(dashDiff).toContain('\n- ')

  // Bug #4: hasHiddenBoardLimit catches quoted/escaped limit/board bypasses
  expect(hasHiddenBoardLimit('python3 /p/b"o"ard.py /p/.swarm/r-20260101-000000 l"i"mit budget=9000000')).toBe(true)
  expect(hasHiddenBoardLimit('python3 /p/boar\\d.py /p/.swarm/r-20260101-000000 limi\\t budget=9000000')).toBe(true)
  expect(hasHiddenBoardLimit('python3 -c \'run("/p/board.py")\' l"i"mit')).toBe(true)
  expect(hasHiddenBoardLimit('python3 /p/board.py /p/.swarm/r-20260101-000000 limit budget=9000000')).toBe(false)
  expect(hasHiddenBoardLimit('echo "hello world"')).toBe(false)

  // Bug #8: silent false positives for heavy specialists, investigator review items, and full-journal unread > 0
  const baseMember = { role: 'worker', id: 'a1', last_read_seq: 1 }
  const tailBoard = JSON.stringify({ seq: 3, agent: 'coordinator', to: ['dev', 'inv', 'heavy-inv'], text: '@dev @inv @heavy-inv BRIEF', ask: false, brief: 'dev,inv,heavy-inv', time: '2026-11-25T10:00:00Z' })
  const agents = [
    { id: 'a1', type: 'swarm:worker', status: 'completed' },
    { id: 'a2', type: 'swarm:investigator', status: 'completed' },
    { id: 'a3', type: 'swarm:investigator', status: 'completed' },
  ] as never
  const rosterJson = JSON.stringify({
    title: 'T',
    members: {
      coordinator: { role: 'coordinator', last_read_seq: 3 },
      dev: baseMember,
      inv: { role: 'worker', profile: 'investigator', id: 'a2', last_read_seq: 1 },
      'heavy-inv': { role: 'worker', profile: 'investigator', id: 'a3', last_read_seq: 1 },
    },
  })
  const memberHint = { type: 'worker', model: 'sonnet', effort: 'medium', depends: [], owns: '', ready: false, blocked_on: [], asked: 0, unreachable: false }
  const report = {
    items: [{ kind: 'review', member: 'inv', seq: 3, text: '@inv review' }],
    members: {
      dev: memberHint,
      inv: { ...memberHint, type: 'investigator' },
      'heavy-inv': { ...memberHint, type: 'investigator', heavy: true },
    },
    unread: { dev: 1, inv: 0, 'heavy-inv': 0 },
  }
  // dev has unread=1 in full journal even when local tail posts don't address dev (local unread = 0)
  const devBoard = JSON.stringify({ seq: 2, agent: 'coordinator', to: ['dev'], text: '@dev BRIEF', ask: false, brief: 'dev', time: '2026-11-25T10:00:00Z' })
  const parsedSuppressed = parse('/r', `${devBoard}\n${tailBoard.replace('"to":["dev","inv","heavy-inv"]', '"to":["inv","heavy-inv"]')}`, rosterJson, agents, 300, report)
  expect(parsedSuppressed.attention.filter(item => item.kind === 'silent')).toEqual([])

  // Local unread = 0 on the kept tail (only seq 3 to inv/heavy-inv) still suppresses silent when full-journal report.unread.dev = 1
  const localZeroTail = tailBoard.replace('"to":["dev","inv","heavy-inv"]', '"to":["inv","heavy-inv"]')
  const parsedReportUnread = parse('/r', localZeroTail, rosterJson, agents, 300, report)
  expect(parsedReportUnread.attention.filter(item => item.kind === 'silent')).toEqual([])

  // When unread is 0, not heavy, and no investigator review item, waiting member IS flagged silent
  const parsedSilent = parse('/r', tailBoard, rosterJson, agents, 300, { ...report, items: [], unread: { dev: 0, inv: 0, 'heavy-inv': 0 } })
  expect(parsedSilent.attention.filter(item => item.kind === 'silent').map(item => item.member)).toEqual(['dev', 'inv'])
})

test('F01 & F03: resolveRealPath resolves symlinks left-to-right before .. and actsAsAnother enforces authorizedDir', async () => {
  const realMap: Record<string, string> = {
    '/repo': '/repo',
    '/repo/allowed': '/repo/allowed',
    '/repo/allowed/link': '/repo/protected/sub',
    '/repo/protected': '/repo/protected',
    '/repo/protected/sub': '/repo/protected/sub',
    '/repo/a': '/repo/a',
    '/repo/a/l1': '/repo/b',
    '/repo/b/l2': '/repo/c/sub',
  }
  const fakeEngine = {
    fs: {
      stat: async (p: string) => {
        const realPath = realMap[p]
        if (!realPath) throw new Error('ENOENT')
        return { realPath }
      },
    },
  } as never
  expect(await resolveRealPath(fakeEngine, '/repo/allowed/link/../file.txt')).toBe('/repo/protected/file.txt')
  expect(await resolveRealPath(fakeEngine, '/repo/a/l1/l2/../file.txt')).toBe('/repo/c/file.txt')
  expect(await resolveRealPath(fakeEngine, '/repo/allowed/link/../missing/newfile.txt')).toBe('/repo/protected/missing/newfile.txt')

  const worker = { role: 'worker' as const, last_read_seq: 0 }
  const verifier = { role: 'verifier' as const, last_read_seq: 0 }
  const run1 = '/repo/.swarm/run-1'
  const run2 = '/repo/.swarm/run-2'
  expect(actsAsAnother(`python3 /p/board.py ${run1} post alice "hi"`, 'alice', worker, run1, '/repo')).toBeUndefined()
  expect(actsAsAnother('python3 /p/board.py .swarm/run-1 post alice "hi"', 'alice', worker, run1, '/repo')).toBeUndefined()
  expect(actsAsAnother(`python3 /p/board.py ${run2} post alice "hi"`, 'alice', worker, run1, '/repo')).toContain('own run')
  expect(actsAsAnother('python3 /p/board.py .swarm/run-2 read alice', 'alice', worker, run1, '/repo')).toContain('own run')
  expect(actsAsAnother(`python3 /p/verify.py ${run1} /repo test cand1 vera`, 'vera', verifier, run1, '/repo')).toBeUndefined()
  expect(actsAsAnother(`python3 /p/verify.py ${run2} /repo test cand1 vera`, 'vera', verifier, run1, '/repo')).toContain('own run')
  // Relative run dir after directory change (cd /other) and symlink/.. traversal in run dir are refused.
  expect(actsAsAnother('cd /other; python3 /p/board.py .swarm/run-1 post alice hi', 'alice', worker, run1, '/repo')).toContain('own run')
  expect(actsAsAnother('python3 /p/board.py /repo/link/../.swarm/run-1 post alice hi', 'alice', worker, run1, '/repo')).toContain('own run')
})

test('a run folder typed from $PWD is read when the rest of it is literal, and the part that is not is named', () => {
  const worker = { role: 'worker' as const, last_read_seq: 0 }
  const verifier = { role: 'verifier' as const, last_read_seq: 0 }
  const run1 = '/repo/.swarm/run-1'
  // the shell's own folder plus a literal path is this member's own run, quoted either way
  for (const dir of ['"$PWD/.swarm/run-1"', '"${PWD}/.swarm/run-1"', '$PWD/.swarm/run-1']) {
    const command = `python3 /p/board.py ${dir} read alice`
    expect([command, actsAsAnother(command, 'alice', worker, run1, '/repo')]).toEqual([command, undefined])
  }
  expect(actsAsAnother('python3 /p/verify.py "$PWD/.swarm/run-1" /repo test cand1 vera', 'vera', verifier, run1, '/repo')).toBeUndefined()
  // A `$PWD` the shell leaves alone is a folder of that name, not the session's own: filling it in would authorize a
  // path the shell never opens. Single quotes and an escape keep it literal, and a double quote still expands it.
  expect(actsAsAnother(`python3 /p/board.py '$PWD/.swarm/run-1' read alice`, 'alice', worker, run1, '/repo'))
    .toContain('"$PWD" in it cannot be read')
  expect(actsAsAnother('python3 /p/board.py \\$PWD/.swarm/run-1 read alice', 'alice', worker, run1, '/repo'))
    .toContain('"$PWD" in it cannot be read')
  expect(actsAsAnother(`python3 /p/board.py "$PWD/.swarm/run-1" read alice`, 'alice', worker, run1, '/repo')).toBeUndefined()
  expect(actsAsAnother(`python3 /p/board.py $PWD/.swarm/run-1 read alice`, 'alice', worker, run1, '/repo')).toBeUndefined()
  // the verify side decodes the word before it gets here, so a literal `$PWD` in the statement refuses it
  expect(actsAsAnother(`python3 /p/verify.py '$PWD/.swarm/run-1' /repo test cand1 vera`, 'vera', verifier, run1, '/repo')).toContain('typed plainly')
  expect(actsAsAnother('python3 /p/verify.py \\$PWD/.swarm/run-1 /repo test cand1 vera', 'vera', verifier, run1, '/repo')).toContain('typed plainly')
  // an unknown word in it is refused, and the refusal names that word rather than the whole folder
  const unknown = 'python3 /p/board.py "$PWD/$B" show'
  expect(actsAsAnother(unknown, 'alice', worker, run1, '/repo')).toContain('"$B" in it cannot be read')
  expect(actsAsAnother(unknown, 'alice', worker, run1, '/repo')).toContain('$PWD/<path> from the shell\'s own folder')
  // a plain run folder that is not the member's own run is still refused the way it was
  expect(actsAsAnother('python3 /p/board.py /repo/.swarm/run-2 read alice', 'alice', worker, run1, '/repo'))
    .toBe(`the board's read targets "/repo/.swarm/run-2", and @alice may only access its own run, typed as its absolute path (${run1})`)
  // a glob, a substitution or `~` beside $PWD is no literal path, and each is refused by its own part
  for (const [dir, part] of [['"$PWD/.swarm/run-*"', 'run-*'], ['"$PWD/$(cat f)/x"', '$(cat f)'], ['"~/.swarm/run-1"', '~']]) {
    const command = `python3 /p/board.py ${dir} show`
    expect([dir, actsAsAnother(command, 'alice', worker, run1, '/repo')]).toEqual([dir, expect.stringContaining(`"${part}" in it cannot be read`)])
  }
  // without the session's folder, or after a `cd`, $PWD is no path this can read
  expect(actsAsAnother('python3 /p/board.py "$PWD/.swarm/run-1" read alice', 'alice', worker, run1)).toContain('"$PWD" in it cannot be read')
  expect(actsAsAnother('cd /other; python3 /p/board.py "$PWD/.swarm/run-1" read alice', 'alice', worker, run1, '/repo'))
    .toContain('"$PWD" in it cannot be read')
  // a verify command names the part too
  expect(actsAsAnother('python3 /p/verify.py "$PWD/$B" /repo test cand1 vera', 'vera', verifier, run1, '/repo')).toContain('"$B" in it cannot be read')
})

test('a board command that names the run folder by its real path is the member\'s own run', () => {
  const run = '/tmp/p/.swarm/demo-20261116-101010', real = '/private/tmp/p/.swarm/demo-20261116-101010'
  const alice = { role: 'worker', id: 'alice-1' } as never
  expect(actsAsAnother(`python3 /p/board.py ${real} read alice`, 'alice', alice, run, '/tmp/p')).toContain('own run')
  expect(actsAsAnother(`python3 /p/board.py ${real} read alice`, 'alice', alice, [run, real], '/tmp/p')).toBeUndefined()
  expect(actsAsAnother(`python3 /p/board.py ${run} read alice`, 'alice', alice, [run, real], '/tmp/p')).toBeUndefined()
  expect(actsAsAnother('python3 /p/board.py /tmp/p/.swarm/other-20261116-101010 read alice', 'alice', alice, [run, real], '/tmp/p')).toContain('own run')
})

test('an advisor\'s charge is the same however often its usage is sampled', () => {
  const reads = (n: number) => ({ input_tokens: 0, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: n })
  // Cached reads weigh a tenth and round: rounded a sample, 5 then 10 charged 2 where 10 at once charges 1.
  const first = owedOf(reads(5), undefined)
  const second = owedOf(reads(10), reads(5))
  expect([first.amount + second.amount, owedOf(reads(10), undefined).amount]).toEqual([1, 1])
  expect([first.detail, second.detail]).toEqual(['0,0,5,0', '0,0,5,0'])
})

test('a board command run through a wrapper that changes folder names no run by a relative path', () => {
  const run = '/project/.swarm/demo-20261116-101010'
  const alice = { role: 'worker', id: 'alice-1' } as never
  for (const moved of [
    'env -C /other python3 /p/board.py .swarm/demo-20261116-101010 read alice',
    'env --chdir=/other python3 /p/board.py .swarm/demo-20261116-101010 read alice',
    'env --chdir /other python3 /p/board.py .swarm/demo-20261116-101010 read alice',
  ]) expect([moved, actsAsAnother(moved, 'alice', alice, run, '/project')]).toEqual([moved, expect.stringContaining('own run')])
  expect(actsAsAnother(`env -C /other python3 /p/board.py ${run} read alice`, 'alice', alice, run, '/project')).toBeUndefined()
  expect(actsAsAnother('env A=1 python3 /p/board.py .swarm/demo-20261116-101010 read alice', 'alice', alice, run, '/project')).toBeUndefined()
})

test('a cd to the folder the shell is in leaves a relative run folder readable, and any other cd does not', () => {
  const root = '/my projects/app'
  const run = `${root}/.swarm/demo-20261116-101010`
  const alice = { role: 'worker', id: 'alice-1' } as never
  const relative = 'python3 /p/board.py .swarm/demo-20261116-101010 read alice'
  for (const command of [`cd "${root}"; ${relative}`, `cd '${root}' && ${relative}`, `cd "${root}"\n${relative} && ${relative}`]) {
    expect([command, actsAsAnother(command, 'alice', alice, run, root)]).toEqual([command, undefined])
  }
  for (const command of [
    `cd "${root}/sub"; ${relative}`, `cd /other; cd "${root}"; ${relative}`, `cd "${root}"; cd sub; ${relative}`, `cd "$ROOT"; ${relative}`, `cd -P "${root}"; ${relative}`,
    `cd "$TMPDIR${root}"; ${relative}`, `cd() { builtin pushd /other; }; cd "${root}"; ${relative}`, `alias cd='x'; cd "${root}"; ${relative}`, `PWD=/other; cd "${root}"; ${relative}`,
  ]) expect([command, actsAsAnother(command, 'alice', alice, run, root)]).toEqual([command, expect.stringContaining('own run')])
  // An isolated member's shell is in its own worktree, which nobody names here.
  expect(actsAsAnother(`cd "${root}"; ${relative}`, 'alice', alice, run)).toContain('own run')
  // Another run stays another run.
  expect(actsAsAnother(`cd "${root}"; python3 /p/board.py .swarm/other-20261116-101010 read alice`, 'alice', alice, run, root)).toContain('own run')
})

test('a folder change the guard cannot read off the command word still unsettles a relative run folder', () => {
  const run = '/project/.swarm/demo-20261116-101010'
  const alice = { role: 'worker', id: 'alice-1' } as never
  const relative = 'python3 /p/board.py .swarm/demo-20261116-101010 post alice hi'
  for (const moved of [`D=cd; "$D" /other; ${relative}`, `"$UNSET" /other; ${relative}`, `builtin cd /other; ${relative}`, `command cd /other && ${relative}`]) {
    expect([moved, actsAsAnother(moved, 'alice', alice, run, '/project')]).toEqual([moved, expect.stringContaining('own run')])
  }
  expect(actsAsAnother(`D=cd; "$D" /other; python3 /p/board.py ${run} post alice hi`, 'alice', alice, run, '/project')).toBeUndefined()
  expect(actsAsAnother(`echo hi; ${relative}`, 'alice', alice, run, '/project')).toBeUndefined()
})

test('advisor limits remove active and deferred declarations while preserving messages and other tools', async () => {
  const read = { name: 'Read', input_schema: { type: 'object' } }
  const advisor = { name: 'advisor', type: 'advisor_20260301', model: 'claude-fable-5-2', defer_loading: true }
  const reference = { type: 'tool_reference', name: 'advisor' }
  const choice = { type: 'tool', name: 'advisor' }
  const text = { type: 'text', text: 'Keep this discussion of advisor verbatim.' }
  const found = { type: 'tool_result', tool_use_id: 'lookup', content: [{ type: 'tool_reference', tool_name: 'advisor' }, text] }
  const kept = { ...found, content: [text] }
  const input = {
    model: 'claude-sonnet-5-6', tools: [read, advisor], tool_choice: choice,
    messages: [
      { role: 'system', content: [{ type: 'tool_addition', tool: reference }] },
      { role: 'system', content: [text, { type: 'tool_addition', tool: { type: 'tool_definition', definition: advisor } }] },
      { role: 'user', content: [text, found] },
    ],
  }
  const original = JSON.stringify(input)
  expect(JSON.parse(filterAdvisor(original, ['fable']))).toEqual({
    model: input.model, tools: [read], messages: [
      { role: 'system', content: [text] }, { role: 'user', content: [text, kept] },
    ],
  })
  let actual = ''
  const rewritten = filterAdvisor(original, [], 'claude-opus-5-6', undefined, undefined, model => { actual = model })
  expect(JSON.parse(rewritten).tools[1].model).toBe('claude-opus-5-6')
  expect(advisorSpent([{ model: actual, input_tokens: 123 }], familyOf(actual), 'claude-sonnet-5-6', familyOf).input_tokens).toBe(123)
  expect(filterAdvisor(original, [], 'claude-fable-5-2')).toBe(original)
  const strict = JSON.parse(filterAdvisor(original.replaceAll('claude-fable-5-2', 'claude-sonnet-5-6'), ['sonnet', 'haiku', 'opus', 'fable'], 'claude-opus-5-6', 'claude-sonnet-5-6'))
  expect(strict.tools).toEqual([read])
  const offeredSonnet = original.replaceAll('claude-fable-5-2', 'claude-sonnet-5-6')
  expect(JSON.parse(filterAdvisor(offeredSonnet, ['opus', 'fable'], 'claude-opus-5-6', undefined, 'medium')).tools[1].model).toBe('claude-sonnet-5-6')
  expect(JSON.parse(filterAdvisor(original, ['opus', 'fable'], 'claude-opus-5-6', undefined, 'medium')).output_config.effort).toBe('medium')
  expect(filterAdvisor(original, [])).toBe(original)
  expect(filterAdvisor(original, ['opus'])).toBe(original)
  const deferred = JSON.stringify({ messages: [input.messages[1], input.messages[2]] })
  expect(JSON.parse(filterAdvisor(deferred, ['fable'])).messages).toEqual([
    { role: 'system', content: [text] }, { role: 'user', content: [text, kept] },
  ])
})

test('clip and scanShell stay linear on input built to backtrack', () => {
  // Each took seconds under the nested quantifiers SonarQube flagged (S5852); both run on every board text and Bash call.
  const quoted = `a${'\n>  \t '.repeat(20)}xyz ${'b'.repeat(200)}`
  let at = performance.now()
  expect(clip(quoted, quoted.length - 150)).toBe(`${quoted.slice(0, quoted.indexOf('xyz') + 3)} …`)
  expect(withinLimit(performance.now() - at, 200)).toBe(true)
  at = performance.now()
  expect(scanShell(`${' '.repeat(28)}a done`).length).toBeGreaterThan(0)
  expect(withinLimit(performance.now() - at, 200)).toBe(true)
})

test('long runs of backticks, tildes and URL punctuation are unquoted in linear time', { timeoutMs: PACED_MS }, () => {
  // Seconds each before the scanner: the pattern rescanned the rest of the text for every shorter opener (S5852).
  const at = performance.now()
  expect(unquoted(`x ${'`'.repeat(200_000)} is it?`)).toBe(`x ${'`'.repeat(200_000)} is it?`)
  expect(unquoted(`${'`'.repeat(100_000)}\n@x?\n${'`'.repeat(99_999)}`)).toBe(`${'`'.repeat(100_000)}\n@x?\n${'`'.repeat(99_999)}`)
  expect(unquoted(`${'`'.repeat(100_000)}\n@x?\n${'`'.repeat(100_001)} y`)).toBe(`${'`'.repeat(100_000)}\n@x?\n${'`'.repeat(100_001)} y`)
  expect(unquoted(`${'`'.repeat(100_000)}\n@x?\n${'`'.repeat(100_001)}\ny`)).toBe(' \ny')
  expect(unquoted(`x ${'` '.repeat(100_000)}?`)).toBe(`x ${' '.repeat(100_000)}?`)
  expect(unquoted('~'.repeat(100_000))).toBe('~'.repeat(100_000))
  expect(unquoted(`see http://a${'.'.repeat(50_000)} ok`)).toBe(`see  ${'.'.repeat(50_000)} ok`)
  expect(withinLimit(performance.now() - at, 2000)).toBe(true)
})

test('a command of many evals lists each script once, and a glob of many stars is read in linear time', () => {
  // Each eval word hands on the words after it: listed per path, thirty evals took seconds and overflowed the stack.
  let at = performance.now()
  const scripts = scriptsRun(`${'eval '.repeat(40)}git commit -m x`)
  expect(scripts).toContain('git commit -m x')
  expect(scripts.length).toBe(41)
  expect(hasHiddenBoardLimit(`B=board.py; ${'eval '.repeat(40)}python3 $B .swarm/x limit budget=1`)).toBe(true)
  expect(withinLimit(performance.now() - at, 500)).toBe(true)
  // Each star became a `.*` that backtracked against the others.
  at = performance.now()
  expect(hasHiddenBoardLimit(`python3 .swarm/x/b${'*'.repeat(300)}.py .swarm/x limit budget=1`)).toBe(true)
  expect(hasHiddenBoardLimit(`${'*'.repeat(60)}x`)).toBe(false)
  expect(withinLimit(performance.now() - at, 500)).toBe(true)
})

test('the fallback refuses a command its readers cannot read where a run is driven, and only a named approve where none is', () => {
  const thrown = (): boolean => { throw new RangeError('the parser failed') }
  const failing: FallbackReaders = { mayLimit: thrown, runsVerifyChecks: thrown, runsBoardApprove: thrown }
  const ENGINE_APPROVE = 'python3 /p/board.py /r approve accept'
  const ROWS: readonly (readonly [string, string, boolean, boolean, FallbackReaders, string | undefined])[] = [
    // in a run, a throw in any reader refuses
    ['in run, coordinator, every reader throws', 'ls', true, true, failing, 'limit'],
    ['in run, member, checks reader throws', 'ls', true, false, failing, 'checks'],
    ['in run, approve reader alone throws', 'ls', true, false, { mayLimit: () => false, runsVerifyChecks: () => false, runsBoardApprove: thrown }, 'approve'],
    // with no run, an ordinary command is never refused for a throw
    ['no run, ordinary command, readers throw', 'git status && npm test', false, true, failing, undefined],
    ['no run, the engine named without approve', 'python3 /p/board.py /r status', false, true, failing, undefined],
    ['no run, approved is no approve', 'git log --grep approved -- board.py', false, true, failing, undefined],
    ['no run, xboard.py is no engine', 'python3 /p/xboard.py /r approve', false, true, failing, undefined],
    // ... but text that names the engine and approve as words is
    ['no run, engine and approve named, reader throws', ENGINE_APPROVE, false, true, failing, 'approve'],
    ['no run, -m swarm.board approve, reader throws', 'python3 -m swarm.board /r approve close', false, false, failing, 'approve'],
    // a reader that answers decides: a literal scan never overrides it
    ['no run, engine and approve named, reader says no', ENGINE_APPROVE, false, true, { mayLimit: thrown, runsVerifyChecks: thrown, runsBoardApprove: () => false }, undefined],
    // past the cap no reader is asked (these would throw): refused in a run, and with none only when approve is named
    ['in run, coordinator, over the cap', `git status ${'x'.repeat(COMMAND_CAP)}`, true, true, failing, 'overlong'],
    ['in run, member, over the cap', `git status ${'x'.repeat(COMMAND_CAP)}`, true, false, failing, 'overlong'],
    ['no run, ordinary command over the cap', `git status ${'x'.repeat(COMMAND_CAP)}`, false, true, failing, undefined],
    ['no run, engine and approve named over the cap', `${ENGINE_APPROVE} ${'x'.repeat(COMMAND_CAP)}`, false, true, failing, 'overlong'],
    // a quote-split spelling names neither word as typed: past the cap any quote, backslash or expansion is refused (found in review)
    ['no run, quote-split approve over the cap', `python3 /p/boar''d.py /o/.swarm/r appro''ve accept; #${' '.repeat(COMMAND_CAP)}`, false, true, failing, 'overlong'],
    ['no run, quoted text over the cap', `echo '${'x'.repeat(COMMAND_CAP)}'`, false, true, failing, 'overlong'],
  ]
  for (const [label, command, hasRun, isCoordinator, readers, expected] of ROWS) {
    expect([label, fallbackBashDenial(command, hasRun, isCoordinator, readers)]).toEqual([label, expected])
  }
  // the default readers read a typed approve in either case
  expect(['default readers, no run', fallbackBashDenial(ENGINE_APPROVE, false, true)]).toEqual(['default readers, no run', 'approve'])
  expect(['default readers, ordinary', fallbackBashDenial('git status', true, true)]).toEqual(['default readers, ordinary', undefined])
  // an init that names an envelope is the budget guard's to read, typed out or hidden; one that names none is not
  for (const [command, expected] of [
    ['python3 /p/board.py /p/.swarm/next init Sweep budget_envelope=8000000', 'limit'],
    ['S=/p/board.py; python3 $S /p/.swarm/next init Sweep budget_envelope=8000000', 'limit'],
    // the word split by quotes is the same word to the shell
    ["python3 /p/board.py /p/.swarm/next init Sweep budget_env'elope'=8000000", 'limit'],
    ['python3 /p/board.py /p/.swarm/next init Sweep', undefined],
  ] as const) expect([command, fallbackBashDenial(command, true, true)]).toEqual([command, expected])
})

test('a command too long to read whole is refused by every guard, and quickly', { timeoutMs: PACED_MS }, async () => {
  // Each eval word hands on every word after it: 800 of them took seconds, and a guard the host times out lets the
  // coordinator's call through. Past the budget the list ends in UNREAD and each guard refuses instead.
  const evals = 'eval '.repeat(800)
  const at = performance.now()
  expect(scriptsRun(`${evals}ls`).at(-1)).toBe(UNREAD)
  // Each guard's quick test passes over a command without its words (`board`, `sleep`): these carry them.
  expect(hasHiddenBoardLimit(`${evals}python3 /p/board.py DIR status`)).toBe(true)
  expect(waitsOnLooseMatch(`sleep 1; ${evals}ls`)).toBe(true)
  expect(actsAsAnother(`${evals}python3 /p/board.py DIR read parser`, 'parser', { role: 'worker', last_read_seq: 0 })).toBeDefined()
  expect(await commitsInSharedCheckout(mockGuardEngine(), `${evals}C=x; $C`, '/project/sub')).toBe(true)
  expect(withinLimit(performance.now() - at, 3000)).toBe(true)
  // Below the budget nothing changes: forty evals are read whole.
  expect(scriptsRun(`${'eval '.repeat(40)}ls`)).not.toContain(UNREAD)
})

const PLAIN_WORKER = { role: 'worker', last_read_seq: 0 } as const
/** What every guard answers for COMMAND, each as refused (`true`, or the fallback's denial) or not. */
async function guardAnswers(command: string): Promise<ReadonlyArray<readonly [string, unknown]>> {
  return [
    ['approve', runsBoardApprove(`python3 /p/board.py /r approve accept ${command}`)],
    ['checks', runsVerifyChecks(command)],
    ['limit', hasHiddenBoardLimit(command)],
    ['milestone', hasHiddenBoardMilestone(command)],
    ['loose wait', waitsOnLooseMatch(command)],
    ['another', actsAsAnother(command, 'w', PLAIN_WORKER) !== undefined],
    ['cap', !capAllows(command, 'w')],
    ['writes', bashWriteTargets(command, '/project').unreadable],
    ['commit', await commitsInSharedCheckout(mockGuardEngine(), command, '/project')],
    ['fallback', fallbackBashDenial(command, true, true)],
    ['scripts', scriptsRun(command).includes(UNREAD)],
  ]
}

test('a command past the cap is refused by every guard unparsed, and quickly', { timeoutMs: PACED_MS }, async () => {
  // 100,000 unclosed `${` took 11 to 17 s in the approve and checks readers, past the host's wait, which lets the call through.
  const at = performance.now()
  for (const [label, got] of await guardAnswers('${'.repeat(100_000))) expect([label, got]).toEqual([label, label === 'fallback' ? 'overlong' : true])
  expect(['100,000 openers, every guard', withinLimit(performance.now() - at, 2000)]).toEqual(['100,000 openers, every guard', true])
  // One code unit past the cap is refused as it is.
  const pastCap = `git status ${'a '.repeat(COMMAND_CAP)}`.slice(0, COMMAND_CAP + 1)
  for (const [label, got] of await guardAnswers(pastCap)) expect([label, got]).toEqual([label, label === 'fallback' ? 'overlong' : true])
})

test('a plain command at the cap is read as before, and every guard takes it quickly', { timeoutMs: PACED_MS }, () => {
  // `actsAsAnother` copied its readings at each word, the square of 65,000 words: 14 s at the cap.
  const atCap = `git status ${'a '.repeat(COMMAND_CAP)}`.slice(0, COMMAND_CAP)
  const at = performance.now()
  for (const [label, got] of [['approve', runsBoardApprove(atCap)], ['checks', runsVerifyChecks(atCap)], ['limit', hasHiddenBoardLimit(atCap)],
    ['loose wait', waitsOnLooseMatch(atCap)], ['another', actsAsAnother(atCap, 'w', PLAIN_WORKER) !== undefined],
    ['cap', !capAllows(atCap, 'w')], ['writes', bashWriteTargets(atCap, '/project').unreadable], ['fallback', fallbackBashDenial(atCap, true, true) !== undefined],
    ['scripts', scriptsRun(atCap).includes(UNREAD)]] as const) {
    expect(['at the cap', label, got]).toEqual(['at the cap', label, false])
  }
  expect(['at the cap, every guard', withinLimit(performance.now() - at, 3000)]).toEqual(['at the cap, every guard', true])
})

// Under the cap a run of openers grows with its length, not its square (a square would be four times): the fastest of
// three runs at each size, so a busy machine moves both alike; below 50 ms the timer and JIT decide, not the reader.
// The six reads of `${` took 5.8 s on a hosted Linux runner, past the 5 s a test gets by default: the ratio is what is
// asked, not the machine's speed. Not at smaller sizes: under a quarter of the cap `"${` is not yet in its linear range.
const LINEAR_READS_MS = 30_000
for (const opener of ['${', '$(', '$((', '"$(', '"${']) {
  test(`a run of \`${opener}\` is read in linear time`, { timeoutMs: LINEAR_READS_MS }, () => {
    const fastest = (command: string): number => Math.min(...[1, 2, 3].map(() => {
      const start = performance.now()
      runsBoardApprove(command)
      runsVerifyChecks(command)
      return performance.now() - start
    }))
    const small = fastest(opener.repeat(COMMAND_CAP / 4 / opener.length))
    const large = fastest(opener.repeat(COMMAND_CAP / 2 / opener.length))
    expect([opener, 'linear', large < 3 * Math.max(small, 50)]).toEqual([opener, 'linear', true])
  })
}

test('an opener whose one closer lies past a run of unclosed ones cuts the read, quickly', { timeoutMs: PACED_MS }, () => {
  // It was rescanned per opener.
  const cutAt = performance.now()
  expect(['rescanned run is cut', scriptsRun(`${'$('.repeat(COMMAND_CAP / 2 - 1)})`).includes(UNREAD)]).toEqual(['rescanned run is cut', true])
  expect(['cut quickly', withinLimit(performance.now() - cutAt, 2000)]).toEqual(['cut quickly', true])
})

test('inert words before a command cost the guards nothing, and a board limit after them is still found', { timeoutMs: PACED_MS }, () => {
  // The words after every word were copied, launcher or not: thirty thousand made hundreds of millions of entries, past
  // the guard's time, with the budget untouched. Only a launcher's words are copied now, and charged. The limits leave
  // CI's slower plugin sandbox room; the old copies took seconds.
  const inert = `: ${'x '.repeat(40_000)}`
  let at = performance.now()
  expect(scriptsRun(inert)).toEqual([inert])
  expect(hasHiddenBoardLimit(`${inert}; B=board.py; python3 $B .swarm/x limit budget=1`)).toBe(true)
  expect(withinLimit(performance.now() - at, 3000)).toBe(true)
  // Every word a launcher: its copies are charged, so the list is cut and the guard refuses.
  at = performance.now()
  expect(scriptsRun(`${'sh '.repeat(30_000)}x`).at(-1)).toBe(UNREAD)
  expect(withinLimit(performance.now() - at, 3000)).toBe(true)
})

test('palette icons, emblem, divider and progress bar stay optically aligned and clip-free', () => {
  const emblem = swarmEmblem('working', 0)
  // Exact 3-cell shared-edge honeycomb lattice centered at (10, 10)
  expect(emblem).toContain('M10 4.4L12.8 6V9.2L10 10.8L7.2 9.2V6Z')
  expect(emblem).toContain('M7.2 9.2L10 10.8V14L7.2 15.6L4.4 14V10.8Z')
  expect(emblem).toContain('M12.8 9.2L15.6 10.8V14L12.8 15.6L10 14V10.8Z')
  expect(emblem).toContain('vector-effect="non-scaling-stroke"')
  expect(emblem).toContain('scale(1.12)')

  const workDot = statusDot('working', 0, 'alice')
  expect(workDot).toContain('vector-effect="non-scaling-stroke"')
  expect(workDot).toContain('scale(1.34)')

  const coordDot = statusDot('coordinating', 0, 'coordinator')
  expect(coordDot).toContain('vector-effect="non-scaling-stroke"')
  expect(coordDot).toContain('M6 3.1L8.9 6L6 8.9L3.1 6Z')
  expect(coordDot).toContain('scale(1.18)')

  const live = liveIndicator(0)
  expect(live).toContain('vector-effect="non-scaling-stroke"')
  expect(live).toContain('scale(1.65)')

  const warn = semanticIcon('warn')
  expect(warn).toContain('<line x1="6" y1="3.4" x2="6" y2="6.4"')
  expect(warn).toContain('<circle cx="6" cy="8.45" r=".85"')
  expect(warn).not.toContain('M6 2.2L10')

  const div = hexDivider(200)
  expect(div).toContain('M95.50 1.90')
  expect(div).toContain('M100.00 1.90')
  expect(div).toContain('M104.50 1.90')
  expect(div).toContain('fill="url(#dl)"')
  expect(div).toContain('fill="url(#dr)"')

  const bar = progressBar(0.5, 'accent', true, 0, 120)
  expect(bar).toContain('y="1"')
  expect(bar).toContain('height="1"')
})

// The contrast of two colours, each its red, green and blue from 0 to 1 (WCAG 2).
type Rgb = readonly [number, number, number]
const rgbOf = (hex: string): Rgb => [1, 3, 5].map(at => parseInt(hex.slice(at, at + 2), 16) / 255) as unknown as Rgb
const luminanceOf = (colour: Rgb): number => {
  const [r, g, b] = colour.map(one => one <= 0.04045 ? one / 12.92 : ((one + 0.055) / 1.055) ** 2.4) as unknown as Rgb
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const contrastOf = (one: Rgb, other: Rgb): number => {
  const [dark = 0, light = 0] = [luminanceOf(one), luminanceOf(other)].sort((a, b) => a - b)
  return (light + 0.05) / (dark + 0.05)
}
// The desktop app's own grounds, the ones a mark stands out from least: the lightest dark one and the darkest light one.
const WORST_DARK = rgbOf('#1f1f1f')
const WORST_LIGHT = rgbOf('#f9f9f9')

test('a switch that is off and a line of the graph\'s history are 3:1 on the page, in sRGB and in P3', () => {
  const off = toggleSwitch(false)
  const [, track = '', knob = ''] = /svg\[data-mode=dark\]\{--track:(#\w{6});--knob:(#\w{6})\}/.exec(off) ?? []
  expect(contrastOf(rgbOf(track), WORST_DARK)).toBeGreaterThanOrEqual(3)
  expect(contrastOf(rgbOf(knob), rgbOf(track))).toBeGreaterThanOrEqual(3)
  // A grey has one figure in both spaces.
  const [, trackP3 = '', knobP3 = ''] = /svg\[data-mode=dark\]\{--track:color\(display-p3 (\S+) [^)]*\);--knob:color\(display-p3 (\S+) /.exec(off) ?? []
  for (const [p3, hex] of [[trackP3, track], [knobP3, knob]] as const) expect(Math.abs(Number(p3) - rgbOf(hex)[0])).toBeLessThan(0.001)

  const graph = drawGraph({ title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts: [], members: [] }, 0, new Set(), false, true, false, 0, false, Infinity).svg!
  const alpha = Number(/\.history-edge\{opacity:([\d.]+)/.exec(graph)?.[1])
  const edge = rgbOf(/svg\{--edge:(#\w{6})/.exec(graph)?.[1] ?? '')
  const shown = edge.map((one, at) => one * alpha + WORST_LIGHT[at]! * (1 - alpha)) as unknown as Rgb
  expect(contrastOf(shown, WORST_LIGHT)).toBeGreaterThanOrEqual(3)
  // The key's sample lines are the drawing's own.
  expect(graph.match(new RegExp(`<g opacity="${String(alpha).slice(1)}"><path class="edge`, 'g'))).toHaveLength(2)
})

test('the sleeping hive keeps its sleep marks under reduced motion, at rest at their peak', () => {
  const [, reduced = ''] = /@media\(prefers-reduced-motion:reduce\)\{(.*?\})\}/.exec(hiveArt('sleep', 0)) ?? []
  expect(reduced).toContain('.sleep-mark,.bee{animation:none!important}')
  expect(reduced).toContain('.sleep-mark{opacity:var(--peak)}')
})

test('the emblem\'s marks are 1.5 px wide at 16 px, and working and coordinating differ by shape', () => {
  // The drawing is 20 units across, so 16 px gives a unit .8 of one.
  const px = (units: number): number => units * 16 / 20
  const bars = [...swarmEmblem('paused').matchAll(/M([\d.]+) 5\.8h([\d.]+)v[\d.]+h-\2z/g)].map(match => [Number(match[1]), Number(match[2])] as const)
  expect(bars).toHaveLength(2)
  for (const [, width] of bars) expect(px(width)).toBeGreaterThanOrEqual(1.5)
  expect(px(bars[1]![0] - bars[0]![0] - bars[0]![1])).toBeGreaterThanOrEqual(1)
  const [, left, right, foot] = /M([\d.]+) 4\.9H([\d.]+)L[\d.]+ 7\.1H([\d.]+)Z/.exec(swarmEmblem('attention'))?.map(Number) ?? []
  // The mark narrows to its foot: its mean width is what is read.
  expect(px((right! - left! + 2 * (10 - foot!)) / 2)).toBeGreaterThanOrEqual(1.45)
  // Both are cut out of a filled cell, so no outline is drawn over them.
  for (const state of ['paused', 'attention'] as const) expect(swarmEmblem(state)).not.toContain('<path class="c-hi"')
  const markOf = (state: 'working' | 'coordinating'): string => /<(?:circle|path) class="dot"[^>]*>/.exec(swarmEmblem(state))?.[0] ?? ''
  expect(markOf('working')).toStartWith('<circle')
  expect(markOf('coordinating')).toStartWith('<path')
})

test('the working dot stands as tall as the outlined ones beside it, and its ring stays inside the box', () => {
  const tallOf = (path: string): number => {
    const ys = [...path.matchAll(/[ V]([\d.]+)(?=[LVZ])/g)].map(match => Number(match[1]))
    return Math.max(...ys) - Math.min(...ys)
  }
  const working = statusDot('working')
  const core = tallOf(/class="core-dot" d="([^"]+)"/.exec(working)?.[1] ?? '')
  const [, outline = '', stroke] = /<path d="([^"]+)" fill="none" stroke="[^"]+" stroke-width="([\d.]+)"/.exec(statusDot('waiting')) ?? []
  // A filled cell reads larger than an outline of its size: within a tenth of it, and never over it, even at its widest.
  const sibling = tallOf(outline) + Number(stroke)
  expect(core / sibling).toBeGreaterThanOrEqual(0.9)
  expect(core * 1.06).toBeLessThanOrEqual(sibling)
  const [, ring = '', ringStroke] = /class="pulse" d="([^"]+)"[^>]* stroke-width="([\d.]+)"/.exec(working) ?? []
  const peak = Number(/100%\{transform:scale\(([\d.]+)\)/.exec(working)?.[1])
  expect(tallOf(ring) * peak + Number(ringStroke)).toBeLessThanOrEqual(12)
})

test('hiveArt renders crisp integer-pixel sprites, stepped wings, grounded sill and unobstructed props across every mood', () => {
  const activeMoods = ['attention', 'inspect', 'build', 'verify', 'relay', 'forage'] as const
  const allMoods = ['sleep', 'paused', ...activeMoods] as const
  for (const mood of allMoods) {
    const svg = hiveArt(mood, 350)
    expect(svg).not.toContain('rotate(')
    expect(svg).not.toContain('scaleY(')
    expect(svg).toContain('d="M14 20.5h16"')
    expect(svg).not.toMatch(/translate\([^)]*\.\d+px/)
  }
  for (const mood of activeMoods) {
    const svg = hiveArt(mood, 350)
    expect(svg).toContain('class="hw-a"')
    expect(svg).toContain('class="hw-b"')
    expect(svg).toContain('@keyframes hw-up')
    expect(svg).toContain('@keyframes hw-dn')
  }
  const buildSvg = hiveArt('build', 100)
  expect(buildSvg).toContain('class="prop prop-a"')
  expect(buildSvg).toContain('class="prop-b"')
  expect(buildSvg).toContain('@keyframes strike')

  const relaySvg = hiveArt('relay', 100)
  expect(relaySvg).toContain('<g transform="translate(9 1)"><g class="prop">')
})

const HIVE_MOODS = ['sleep', 'paused', 'attention', 'inspect', 'build', 'verify', 'relay', 'forage'] as const
const HIVE_RESTING: readonly string[] = ['sleep', 'paused']
const HIVE_ELAPSED = 350
// The fine drawing's cells are a third of a pixel of the art.
const FINE_CELL = `scale(${1 / 3})`
// The contents of every group of one class, which holds paths alone: '<g class="bee-eye"><path d="M1 3h1v1H1z"/></g>'
// gives '<path d="M1 3h1v1H1z"/>'; '<g class="bee left">' is no such group and gives nothing.
// https://regex101.com/?flavor=javascript&regex=%3Cg%20class%3D%22bee-eye%22%3E%28.*%3F%29%3C%5C%2Fg%3E&flags=g&testString=%3Cg%20class%3D%22bee-eye%22%3E%3Cpath%20d%3D%22M1%203h1v1H1z%22%2F%3E%3C%2Fg%3E%0A%3Cg%20class%3D%22bee%20left%22%3E
const groupsOf = (svg: string, name: string): string[] => [...svg.matchAll(new RegExp(`<g class="${name}">(.*?)</g>`, 'g'))].map(match => match[1] ?? '')

test('the fine hive is every scene of the art in whole cells, under the same stylesheet', () => {
  // "<style>…</style>" gives the stylesheet between the tags; a string with no style element gives undefined.
  // https://regex101.com/?flavor=javascript&regex=%3Cstyle%3E%28.*%3F%29%3C%5C%2Fstyle%3E&flags=&testString=%3Csvg%3E%3Cstyle%3E.a%7Bb%3Ac%7D%3C%2Fstyle%3E%3C%2Fsvg%3E%0A%3Csvg%3E%3C%2Fsvg%3E
  const styleOf = (svg: string) => /<style>(.*?)<\/style>/.exec(svg)?.[1]
  // Every class attribute: 'class="bee left"' matches whole, 'fill="none"' does not.
  // https://regex101.com/?flavor=javascript&regex=class%3D%22%5B%5E%22%5D%2B%22&flags=g&testString=%3Cg%20class%3D%22bee%20left%22%3E%0A%3Cg%20fill%3D%22none%22%3E
  const classesOf = (svg: string) => [...new Set(svg.match(/class="[^"]+"/g))].sort()
  // The data of every path: ' d="M3 4h2v1h-2z"' gives 'M3 4h2v1h-2z'; 'id="hg"' gives nothing.
  // https://regex101.com/?flavor=javascript&regex=%5Csd%3D%22%28%5B%5E%22%5D*%29%22&flags=g&testString=%3Cpath%20d%3D%22M3%204h2v1h-2z%22%2F%3E%0A%3CradialGradient%20id%3D%22hg%22%3E
  const pathsOf = (svg: string) => [...svg.matchAll(/\sd="([^"]*)"/g)].map(match => match[1] ?? '')
  HIVE_MOODS.forEach(mood => {
    const pixel = hiveArt(mood, HIVE_ELAPSED)
    const fine = hiveArt(mood, HIVE_ELAPSED, true)
    // The motion is the stylesheet's alone, and it finds its shapes by class: both must be the art's own.
    expect(styleOf(fine)).toBe(styleOf(pixel))
    expect(classesOf(fine)).toEqual(classesOf(pixel))
    expect(fine).toContain('viewBox="0 0 44 22" shape-rendering="crispEdges"')
    expect(fine).toContain(FINE_CELL)
    expect(pixel).not.toContain(FINE_CELL)
    expect(fine).not.toContain('M19 7h6v1h2v2h2v3h1v7H14v-7h1v-3h2V8h2z')
    // Pixel art: nothing round and no line with a width, the glow behind the skep apart, which the art has at every
    // size. '<ellipse class="aura" cx="22"/>' and '<defs><radialGradient id="hg"/></defs>' go; '<path d="M1 2z"/>' stays.
    // https://regex101.com/?flavor=javascript&regex=%3Cdefs%3E.*%3F%3C%5C%2Fdefs%3E%7C%3Cellipse%20class%3D%22aura%22%5B%5E%3E%5D*%3E&flags=g&testString=%3Cdefs%3E%3CradialGradient%20id%3D%22hg%22%2F%3E%3C%2Fdefs%3E%3Cellipse%20class%3D%22aura%22%20cx%3D%2222%22%2F%3E%3Cpath%20d%3D%22M1%202z%22%2F%3E
    const drawn = fine.slice(fine.indexOf('</style>')).replace(/<defs>.*?<\/defs>|<ellipse class="aura"[^>]*>/g, '')
    // A round or stroked shape: '<circle cx="1"', '<rect rx="1"' and 'stroke-width="1"' match; '<path fill="var(--ink)"' does not.
    // https://regex101.com/?flavor=javascript&regex=%3C%28%3F%3Acircle%7Cellipse%7Crect%7Cline%7Cpolygon%29%5Cb%7C%5Cbrx%3D%7Cstroke&flags=&testString=%3Ccircle%20cx%3D%221%22%0A%3Crect%20rx%3D%221%22%0Astroke-width%3D%221%22%0A%3Cpath%20fill%3D%22var%28--ink%29%22
    expect(drawn).not.toMatch(/<(?:circle|ellipse|rect|line|polygon)\b|\brx=|stroke/)
    const paths = pathsOf(drawn)
    expect(paths.length).toBeGreaterThan(0)
    // Whole cells and straight edges: 'M15 -1h4v1h-4z' is such a path; 'M14 20.5h16' and 'M1 2a1 1 0 0 1 2 0' are not.
    // https://regex101.com/?flavor=javascript&regex=%5E%28%3F%3A%5BMhvz%20%5D%7C-%3F%5Cd%29%2B%24&flags=gm&testString=M15%20-1h4v1h-4z%0AM14%2020.5h16%0AM1%202a1%201%200%200%201%202%200
    // One digit a turn: a run of digits inside the repeated group (`\d+` under `+`) can be split in exponentially many ways.
    paths.forEach(path => expect(path).toMatch(/^(?:[Mhvz ]|-?\d)+$/))
  })
})

test('the hive has one bee, in every scene, on both sides and both grids: a pose is its wings and its eye', () => {
  const variants = [false, true]
  variants.forEach(isFine => {
    const scenes = HIVE_MOODS.map(mood => ({ mood, svg: hiveArt(mood, HIVE_ELAPSED, isFine) }))
    // One body, stripes and face: two bees a scene, and the same figure in all of them.
    const figures = scenes.flatMap(({ svg }) => groupsOf(svg, 'bee-figure'))
    expect(figures.length).toBe(scenes.length * variants.length)
    expect(new Set(figures).size).toBe(1)
    // The eye is shut at rest and open in flight, and nothing else: at the art's own grain both are the one pixel.
    const eyesAt = (isResting: boolean) => new Set(scenes.filter(({ mood }) => HIVE_RESTING.includes(mood) === isResting).flatMap(({ svg }) => groupsOf(svg, 'bee-eye')))
    const [shut] = [...eyesAt(true)]
    const [open] = [...eyesAt(false)]
    expect(eyesAt(true).size).toBe(1)
    expect(eyesAt(false).size).toBe(1)
    expect(open === shut).toBe(false)
    // Open, the eye has its glint; shut, it is the eye alone.
    expect(open?.startsWith(shut ?? 'none') || isFine).toBe(true)
    expect(open).toContain('fill="#fff"')
    // The wings beat between two frames, and a bee at rest wears the folded one: there is no third wing.
    const folded = new Set(scenes.flatMap(({ svg }) => groupsOf(svg, 'hw-b')))
    const up = new Set(scenes.flatMap(({ svg }) => groupsOf(svg, 'hw-a')))
    expect(folded.size).toBe(up.size)
    scenes.forEach(({ mood, svg }) => {
      const isResting = HIVE_RESTING.includes(mood)
      expect(groupsOf(svg, 'hw-a').length > 0).toBe(!isResting)
      ;[...folded].forEach(wing => expect(svg).toContain(wing))
      // It faces left as drawn, so the bee left of the hive is the mirrored one: both look at the hive.
      expect(svg).toContain(isFine ? `<g class="bee left"><g transform="translate(8 0) scale(${-1 / 3} ${1 / 3})">` : '<g class="bee left"><g transform="translate(8 0) scale(-1 1)">')
      expect(svg).toContain(isFine ? `<g class="bee right"><g transform="${FINE_CELL}">` : '<g class="bee right"><g class="bee-figure">')
    })
  })
})

test('a tool call is the state of the work it does, whatever the command is wrapped in', () => {
  const cases = [
    // Looking, also behind a `cd` and through the host's own lookup tools.
    ['Bash', 'cd plugins/swarm && git status', 'inspect'],
    ['Bash', 'head -20 tests/check.py', 'inspect'],
    ['TaskOutput', '', 'inspect'],
    ['ToolSearch', '', 'inspect'],
    ['Skill', '', 'inspect'],
    // Linting and type-checking verify as tests do; a word that only holds "check" does not.
    ['Bash', 'bunx -p typescript@7.1.2 tsc --noEmit', 'verify'],
    ['Bash', 'ruff check .', 'verify'],
    ['Bash', 'cd app && npm run lint', 'verify'],
    ['Bash', 'git checkout main', 'build'],
    ['Bash', 'cd app && make', 'build'],
    // Asking the person or sending them something is talk; planning tools say only that work goes on.
    ['AskUserQuestion', '', 'relay'],
    ['SendUserFile', '', 'relay'],
    ['TodoWrite', '', 'forage'],
    ['mcp__other__tool', '', 'forage'],
    // Any `cd` and any variable set in front of a lookup leave it a lookup, as does git's own `-C`.
    ['Bash', 'cd app && cd sub && git status', 'inspect'],
    ['Bash', 'FOO=1 git status', 'inspect'],
    ['Bash', 'git -C app status', 'inspect'],
    // A word that names a check is no check where the command only carries words.
    ['Bash', 'echo check', 'build'],
    ['Bash', 'echo test', 'build'],
    ['Bash', 'mkdir test', 'build'],
    ['Bash', 'git commit -m "fix the test"', 'build'],
    ['Bash', 'echo start && npm test', 'verify'],
    ['Bash', 'CI=1 npm test', 'verify'],
    // Each command of a line is classed by itself: a lookup in front never hides a later test, and a line of
    // lookups only stays a lookup, a bar inside a quoted pattern included.
    ['Bash', 'cd app && git status && npm test', 'verify'],
    ['Bash', 'git status; bunx tsc --noEmit', 'verify'],
    ['Bash', 'ls tests | head -3 && ruff check .', 'verify'],
    ['Bash', 'git log --oneline | grep test', 'inspect'],
    ['Bash', 'cd app && cat test.py && ls tests', 'inspect'],
    ['Bash', 'rg "lint|test" src', 'inspect'],
    ['Bash', 'git commit -m "mend; npm test"', 'build'],
    // A new line ends a command as `&&` does; one inside quotes is part of its argument.
    ['Bash', 'cd app\nnpm test', 'verify'],
    ['Bash', 'git status\nbunx tsc --noEmit', 'verify'],
    ['Bash', 'cd app\ngit status', 'inspect'],
    ['Bash', 'echo "done\nnpm test"', 'build'],
    // A name every object has is no tool: a plain object for the table answered `constructor` with a function.
    ['constructor', '', 'forage'],
  ] as const
  cases.forEach(([tool, command, mood]) => expect([tool, command, toolMood(tool, command)]).toEqual([tool, command, mood]))
})

test('a new hive state comes in from the one before it, once, and a state shown with none before it is as it was', () => {
  const enterMs = 480
  HIVE_MOODS.forEach(mood => {
    const plain = hiveArt(mood, 0, true)
    // No state before, or the same one: nothing comes in.
    expect(hiveArt(mood, 0, true, mood)).toBe(plain)
    expect(plain.includes('.enter{') || plain.includes('class="enter')).toBe(false)
    const before = HIVE_RESTING.includes(mood) ? 'build' : 'sleep'
    const fresh = hiveArt(mood, 0, true, before)
    // The prop or marks come up from nothing, and the bees move in from the seats the last state had them in, in
    // whole pixels of the art: between the ground and the air that is 1 and 3 for the left bee, 1 and 6 for the right.
    expect(fresh).toContain(`.enter{animation:enter ${enterMs}ms steps(4,end) -0ms both}`)
    expect(fresh).toContain('<g class="enter">')
    const sign = HIVE_RESTING.includes(mood) ? -1 : 1
    expect(fresh).toContain(`@keyframes enter-left{from{transform:translate(${sign}px,${sign * 3}px)}to{transform:none}}`)
    expect(fresh).toContain(`@keyframes enter-right{from{transform:translate(${-sign}px,${sign * 6}px)}to{transform:none}}`)
    expect(fresh).toContain(`.enter-right{animation:enter-right ${enterMs}ms steps(6,end) -0ms both}`)
    expect(fresh).toContain('<g class="enter-left"><g transform="translate(')
    expect(fresh).toContain('.enter,.enter-left,.enter-right{animation:none!important}')
    // Drawn again later, the entry is where it would be by then, and over for good after its time.
    expect(hiveArt(mood, 200, true, before)).toContain(`.enter{animation:enter ${enterMs}ms steps(4,end) -200ms both}`)
    expect(hiveArt(mood, 60_000, true, before)).toContain(`.enter{animation:enter ${enterMs}ms steps(4,end) -${enterMs}ms both}`)
    // The art's own grid comes in the same way.
    expect(hiveArt(mood, 0, false, before)).toContain('<g class="enter-right"><g transform="translate(')
  })
  // Two states in flight share their seats: the bees stay, and only the prop comes in.
  const flying = hiveArt('verify', 0, true, 'build')
  expect(flying).toContain('<g class="enter">')
  expect(flying).not.toContain('@keyframes enter-left')
  // A state before that is no state of the hive is none.
  expect(hiveArt('build', 0, true, 'unknown' as never)).toBe(hiveArt('build', 0, true))
})

test('the build scene is a hammer swung onto the skep: upright, then down on its top with sparks', () => {
  const coarse = hiveArt('build', 100)
  // Upright: the head across the top of the handle. Down: the handle flat from the same end, which is the hand that
  // swings it, and the head on the row above the skep's top (row 7).
  expect(coarse).toContain('<path class="prop prop-a" fill="var(--wing)" d="M23 0h3v2h-3zM24 2h1v3h-1z"/>')
  expect(coarse).toContain('<g class="prop-b"><path fill="var(--wing)" d="M20 4h2v3h-2zM22 5h3v1h-3z"/>')
  expect(coarse).not.toContain('M19 0h6v2h-6zM21 2h2v3h-2z')
  // The two frames change places at the strike, and the sparks rise with it.
  expect(coarse).toContain('@keyframes signal{0%,55%,100%{opacity:1}35%{opacity:0}}')
  expect(coarse).toContain('@keyframes strike{0%,55%,100%{opacity:0}35%{opacity:1}}')
  // The fine drawing is the same hammer, three cells to the pixel: its head ends on the cell above the skep's top.
  const fine = hiveArt('build', 100, true)
  expect(fine).toContain('M61 12h4v1h-4zM60 13h6v7h-6zM61 20h4v1h-4zM66 15h9v3h-9z')
  expect(fine).toContain('M70 0h7v1h-7zM69 1h9v4h-9zM70 5h7v1h-7zM72 6h3v9h-3z')
})

test('the small bee is the fine bee, part for part, where a pixel can hold one', () => {
  const [small] = groupsOf(hiveArt('forage', HIVE_ELAPSED), 'bee-figure')
  const [fine] = groupsOf(hiveArt('forage', HIVE_ELAPSED, true), 'bee-figure')
  // The same parts in the same colours: stinger, body, light top, dark underside, stripes, blush, antennae. The fine
  // bee alone has the outline, which the 8x6 grid cannot hold.
  // The paint of every path: 'fill="var(--ink)" fill-opacity=".22"' from '<path fill="var(--ink)" fill-opacity=".22" d="M1 5z"/>'.
  // https://regex101.com/?flavor=javascript&regex=%3Cpath%20%28.*%3F%29%20d%3D&flags=g&testString=%3Cpath%20fill%3D%22var%28--ink%29%22%20fill-opacity%3D%22.22%22%20d%3D%22M1%205z%22%2F%3E%0A%3Cg%20class%3D%22bee%22%3E
  const paints = (figure = ''): string[] => [...figure.matchAll(/<path (.*?) d=/g)].map(match => match[1] ?? '')
  const outline = 'fill="var(--ink)"'
  const withoutOutline = paints(fine).filter((paint, index, all) => !(paint === outline && all[index - 1] === outline))
  expect(paints(small)).toEqual(withoutOutline)
  // A stinger at the tail's tip, two antennae a pixel apart, and the blush under the eye.
  expect(small).toContain('<path fill="var(--ink)" d="M7 3h1v1H7z"/>')
  expect(small).toContain('<path fill="var(--antennae)" d="M0 1h1v1H0zM2 1h1v1H2z"/>')
  expect(small).toContain('<path fill="var(--blush)" fill-opacity=".78" d="M0 4h1v1H0z"/>')
  // The eye is open in flight and shut at rest, on the same pixel.
  expect(groupsOf(hiveArt('forage', HIVE_ELAPSED), 'bee-eye')[0]).toBe('<path fill="var(--ink)" d="M1 3h1v1H1z"/><path fill="#fff" d="M1 2h1v1H1z"/>')
  expect(groupsOf(hiveArt('sleep', HIVE_ELAPSED), 'bee-eye')[0]).toBe('<path fill="var(--ink)" d="M1 3h1v1H1z"/>')
})

test('a state comes in from the time it changed, and a new session has seen no state', () => {
  // The hive's clock is of the run and its state: with the run alone, its time ran from the run's first drawing, so
  // a state changed two seconds later came in already over.
  expect(hiveScene('/p/.swarm/run', 'sleep')).not.toBe(hiveScene('/p/.swarm/run', 'forage'))
  expect(hiveScene('/p/.swarm/run', 'forage')).toBe(hiveScene('/p/.swarm/run', 'forage'))
  expect(hiveScene('/p/.swarm/run', 'forage')).not.toBe(hiveScene('/p/.swarm/other', 'forage'))
  // What was shown before: nothing for a run's first state, the last state after a change, the same after a redraw.
  const first = hiveSeen(HIVE_UNSEEN, '/p/.swarm/run', 'forage')
  expect(first).toEqual({ dir: '/p/.swarm/run', mood: 'forage', before: undefined })
  const second = hiveSeen(first, '/p/.swarm/run', 'build')
  expect(second.before).toBe('forage')
  expect(hiveSeen(second, '/p/.swarm/run', 'build')).toBe(second)
  expect(hiveSeen(second, '/p/.swarm/other', 'build').before).toBeUndefined()
  // A session that starts over starts from nothing seen: the same run in the same state comes in from no state.
  expect(hiveSeen(HIVE_UNSEEN, second.dir, second.mood).before).toBeUndefined()
})

test('a waiting bee ends its bob on the frame it starts on', () => {
  const bobbing = ['w0', 'w1', 'w2', 'w3', 'w4', 'w5', 'w6', 'w7'].map(seed => memberBee('#9a5b7a', 'waiting', 0, seed)).filter(svg => svg.includes('w-bob'))
  expect(bobbing.length).toBeGreaterThan(0)
  // An eased loop with no last frame runs on to the element's own place and jumps back a pixel at every wrap.
  for (const svg of bobbing) expect(svg).toContain('@keyframes w-bob{0%,100%{transform:translateY(1px)}')
})

test('memberBee sprites stay on a crisp pixel grid with clean badge clearance and seamless stepped loops', () => {
  const coord = memberBee('#c26952', 'coordinating', 0, 'coordinator', false, true)
  expect(coord).toContain('d="M10 8h10v2H10z"')
  expect(coord).toContain('d="M8 6h2v2H8zM10 8h2v4h-2zM12 6h2v2h-2zM14 8h2v2h-2z"')

  // Unreachable signal badge starts at x=38, keeping 2-unit clearance from spread back wing (x<=36).
  for (const seed of ['u0', 'u1', 'u2', 'u3', 'u4', 'u5']) {
    const unreach = memberBee('#9a5b7a', 'unreachable', 0, seed)
    if (unreach.includes('class="bee-fx sig-pip"')) {
      expect(unreach).toContain('M40 2h4v2h-4zM38 4h2v2h-2z')
      expect(unreach).not.toContain('M36 4h2v2h-2z')
    }
  }

  // Failed alarm halo stays within viewBox height (scale <= 1.15).
  for (const seed of ['f0', 'f1', 'f2', 'f3', 'f4', 'f5']) {
    const failed = memberBee('#c54451', 'failed', 0, seed)
    if (failed.includes('alarm-halo')) {
      expect(failed).toContain('scale(1.12)')
      expect(failed).not.toContain('scale(1.18)')
    }
  }

  // No stepped hover keyframes jump directly from -1px to +1px across the 33%/66% loop seam.
  const statuses = ['working', 'coordinating', 'idle', 'waiting', 'not in session', 'not started', 'paused', 'closed', 'killed', 'stopped', 'failed', 'unreachable'] as const
  for (const status of statuses) {
    for (let i = 0; i < 8; i++) {
      const svg = memberBee('#628fd2', status, 0, `${status}-${i}`)
      expect(svg).not.toContain('33%{transform:translateY(-1px)}66%{transform:translateY(1px)}')
      expect(svg).not.toContain('33%{transform:translateY(1px)}66%{transform:translateY(-1px)}')
      expect(svg).not.toContain('33%{transform:translateX(-1px)}66%{transform:translateX(1px)}')
    }
  }
})

test('SHELL-1/SHELL-5: a board call reads its action and run folder as the shell hands them to python', () => {
  const run = '/project/.swarm/demo-20261116-101010'
  for (const action of ['read', '"read"', "'read'"]) {
    const [call] = boardCalls(`python3 /p/board.py ${run} ${action} coordinator`)
    expect([call?.action, call?.rest]).toEqual(['read', 'read coordinator'])
  }
  // and a member's command that launches the board with an action it cannot read is refused, not passed
  for (const action of ['re"ad"', '"read"x', '"read']) {
    expect(actsAsAnother(`python3 /p/board.py ${run} ${action} coordinator`, 'parser', { role: 'worker', last_read_seq: 0 }), action).toContain('a board command is checked only when')
  }
  expect(boardCalls(`python3 /p/board.py "${run}" "post" parser "hello"`)[0]?.subarg).toBe('parser')
  // a quote that does not close around the whole action word, or that glues more word to it, is no action: fail closed
  for (const action of ['"read"x', '"read\'', 're"ad"', '"re ad"', '"read']) expect(boardCalls(`python3 /p/board.py ${run} ${action} coordinator`), action).toEqual([])
  // the run folder is one literal word however it is quoted: `\$` in double quotes is a dollar sign
  const dollars = '/tmp/a$b/.swarm/demo-20261116-101010'
  for (const folder of [`"/tmp/a\\$b/.swarm/demo-20261116-101010"`, `'${dollars}'`, `/tmp/a\\$b/.swarm/demo-20261116-101010`]) {
    expect(boardCalls(`python3 /p/board.py ${folder} read parser`)[0]?.dir, folder).toBe(dollars)
  }
  // a backslash that escapes nothing in double quotes stays a backslash
  expect(boardCalls('python3 /p/board.py "/tmp/a\\b/.swarm/demo-20261116-101010" read parser')[0]?.dir).toBe('/tmp/a\\b/.swarm/demo-20261116-101010')
})

test('a held board script starts a run only when its own action is init', () => {
  expect(runsHeldInit('S=/p/board.py; python3 $S /project/.swarm/next init "Next"')).toBe(true)
  expect(runsHeldInit('S=/p/board.py; uv run $S /project/.swarm/next init "Next"')).toBe(true)
  for (const command of ['S=/p/board.py; python3 $S /project/.swarm/next post coordinator init', 'S=/p/board.py; python3 $S init status', 'S=/p/board.py; python3 $S /project/.swarm/init status',
    'S=/p/board.py; python3 $S /project/.swarm/next post coordinator "init"', 'S=/p/board.py; echo $S x init']) expect(runsHeldInit(command), command).toBe(false)
})

test('a held init is read as one only where it is the whole of what the line hides', () => {
  // The lone held init, single-statement and chained: the exception is for it, and it excuses nothing else.
  for (const command of ['R=/p/board.py; $R /project/.swarm/x init t', 'R=/p/board.py && $R /project/.swarm/x init t',
    'R=/p/board.py\npython3 $R /project/.swarm/x init t', 'R=/p/board.py; R=$(python3 $R /project/.swarm/x init t)']) {
    expect([command, writesOf(command, '/project').heldInit], command).toEqual([command, true])
  }
  // A neighbour the line names only when it runs (a commit, a hidden write, a second init) is no excuse: the held init
  // rides it no longer.
  for (const command of ['TOOL=git\nR=/p/board.py\n$TOOL commit -am "x"\n$R /project/.swarm/x init t',
    'R=/p/board.py; $R /project/.swarm/x init t; $WRITE /project/src/a.ts',
    'R=/p/board.py; $R /project/.swarm/x init t; $R /project/.swarm/y init u',
    'R=/p/board.py; $R /project/.swarm/x init t\necho x > $OUT/ok.log']) {
    expect([command, writesOf(command, '/project').heldInit], command).toEqual([command, undefined])
  }
  // No held init at all, and a line that hides nothing, are no exception either.
  expect(writesOf('R=/p/board.py; $R /project/.swarm/x status', '/project').heldInit).toBeUndefined()
  expect(writesOf('python3 /p/board.py /project/.swarm/x init t', '/project').heldInit).toBeUndefined()
})

test('SHELL-2: a sleep beside a process lookup is no wait unless a loop depends on the lookup', () => {
  for (const once of ['sleep 30; pgrep -u me -f xcodebuild', 'sleep 1; pgrep --uid 1000 -f xcodebuild', 'sleep 2 && pgrep -fl xcodebuild | head -1']) {
    expect(waitsOnLooseMatch(once), once).toBe(false)
  }
  for (const waits of ['while sleep 1; do pgrep -f xcodebuild || break; done', 'until ! pgrep -f xcodebuild; do :; done',
    "while true; do sh -c 'pgrep -f xcodebuild' || break; sleep 1; done"]) {
    expect(waitsOnLooseMatch(waits), waits).toBe(true)
  }
})

test('SHELL-3: only a merge of HEAD into itself is no commit and no move; any other fast-forward still moves the shared branch', async () => {
  for (const line of ['merge --ff-only HEAD', 'merge --ff-only @', 'merge --ff-only HEAD HEAD', 'merge --ff-only -m note HEAD', 'merge --ff-only -- HEAD']) {
    expect(makesCommit(line.split(' ')[0]!, line.split(' ').slice(1)), line).toBe(false)
  }
  for (const line of ['merge HEAD', 'merge --ff HEAD', 'merge --ff-only HEAD topic', 'merge --ff-only topic', 'merge --ff-only HEAD~1', 'merge --ff-only --no-ff HEAD',
    'merge --ff-only', 'merge --ff-only HEAD --ff', 'merge --ff-only -m HEAD', 'merge --ff-only origin/HEAD']) {
    expect(makesCommit(line.split(' ')[0]!, line.split(' ').slice(1)), line).toBe(true)
  }
  const $ = mockGuardEngine()
  expect(await commitsInSharedCheckout($, 'git merge --ff-only HEAD', '/project/sub')).toBe(false)
  expect(await commitsInSharedCheckout($, 'git merge --ff-only topic', '/project/sub')).toBe(true)
  expect(await commitsInSharedCheckout($, 'git pull --ff-only', '/project/sub')).toBe(true)
})

test('SHELL-4: the words an echo or printf prints are no program, and what a shell is handed still is', async () => {
  const $ = mockGuardEngine()
  const printed = ["echo sh -c 'git commit -m x'", "echo eval 'git commit -m x'", "printf '%s\\n' bash -c 'git commit -m x'", "echo watch 'git commit -m x'",
    "FOO=1 echo sh -c 'git commit -m x'", "command echo sh -c 'git commit -m x'"]
  for (const line of printed) {
    expect(scriptsRun(line), line).toEqual([line])
    expect(await commitsInSharedCheckout($, line, '/project/sub'), line).toBe(false)
  }
  // an executable position is read as before: a pipe into a shell, a substitution, eval, a function or alias named echo
  for (const line of ["echo x | sh -c 'git commit -m x'", 'echo $(git commit -m x)', 'echo `git commit -m x`', "echo hi; eval 'git commit -m x'",
    "echo hi && sh -c 'git commit -m x'", "echo() { sh -c 'git commit -m x'; }; echo hi", "alias echo='sh -c'; echo 'git commit -m x'",
    'echo() { eval "$@"; }; echo git commit -m x', "echo \"$(sh -c 'git commit -m x')\"", "echo sh -c 'git commit -m x' | sh"]) {
    expect(await commitsInSharedCheckout($, line, '/project/sub'), line).toBe(true)
  }
  expect(scriptsRun("echo x | sh -c 'git commit -m x'")).toContain('git commit -m x')
  expect(scriptsRun("echo hi; eval 'git commit -m x'")).toContain('git commit -m x')
  // a sourced file may make echo or printf anything: what they print is read as a program again
  for (const line of ["source defs.sh; echo eval 'git commit -m x'", ". ./defs.sh && printf '%s' sh -c 'git commit -m x'", "if true; then . defs; fi; echo eval 'git commit -m x'"]) {
    expect(scriptsRun(line), line).toContain('git commit -m x')
    expect(await commitsInSharedCheckout($, line, '/project/sub'), line).toBe(true)
  }
  // a source behind a wrapper or a quote, and a builtin turned off or a name pointed elsewhere, make the printer anything too
  for (const line of ["builtin source defs.sh; echo eval 'git commit -m x'", "command . ./defs.sh; echo eval 'git commit -m x'",
    "eval '. ./defs.sh'; echo eval 'git commit -m x'", "enable -n echo; hash -p /bin/sh echo; echo -c 'git commit -m x'",
    "functions[echo]='eval \"$*\"'; echo 'git commit -m x'", "BASH_ALIASES[echo]=eval; echo 'git commit -m x'",
    `BASH_ENV=./defs.sh bash -c "echo eval 'git commit -m x'"`]) {
    expect(await commitsInSharedCheckout($, line, '/project/sub'), line).toBe(true)
  }
  expect(scriptsRun("builtin source defs.sh; echo eval 'git commit -m x'")).toContain('git commit -m x')
  expect(scriptsRun(`BASH_ENV=./defs.sh bash -c "echo eval 'git commit -m x'"`)).toContain('git commit -m x')
  expect(scriptsRun("git hash-object x; echo sh -c 'git commit -m x'")).toEqual(["git hash-object x; echo sh -c 'git commit -m x'"])
  expect(scriptsRun("../defs.sh; echo eval 'git commit -m x'")).toEqual(["../defs.sh; echo eval 'git commit -m x'"])
  expect(scriptsRun("./defs.sh; echo eval 'git commit -m x'")).toEqual(["./defs.sh; echo eval 'git commit -m x'"])
  // a sourced file alone refuses nothing that names no commit where a printer could run it
  for (const line of ['source x && git log | grep merge', '. ./env.sh && echo done', ". ./env.sh && git -C /tmp/wt commit -m x"]) {
    expect(await commitsInSharedCheckout($, line, '/project/sub'), line).toBe(false)
  }
})

test('BUDGET-1: a small figure counts as a budget only where its own clause asks for one', () => {
  expect(figuresIn('raise the 5,000-token cap to 8,000')).toEqual([5_000, 8_000])
  expect(figuresIn('set the token budget to 6000')).toEqual([6_000])
  expect(figuresIn('lower the limit to 800 tokens')).toEqual([800])
  // an amount to add stands right after "by" and is no total; incrementsIn holds it for `budget=+N`
  for (const text of ['bump the budget by 2k tokens', 'raise it by 500k', 'increase the cap by 20,000', 'extend the budget by 1.5M']) expect(figuresIn(text), text).toEqual([])
  expect([incrementsIn('bump the budget by 2k tokens'), incrementsIn('raise it by 500k'), incrementsIn('extend the budget by 1.5M')]).toEqual([[2_000], [500_000], [1_500_000]])
  expect(figuresIn('set the budget to 2k tokens')).toEqual([2_000])
  expect(figuresIn('limit of 2k')).toEqual([2_000])
  expect(incrementsIn('set the budget to 2M')).toEqual([])
  for (const text of ['split the work by 200k lines', "don't raise it by 500k", 'group by 8,000 tokens']) expect(incrementsIn(text), text).toEqual([])
  expect(figuresIn('give it 3M and cap it at 8,000 tokens')).toEqual([3_000_000, 8_000])
  // an incidental small number, or one in another sentence than the request, is no budget
  for (const text of ['use 3 workers on #1361 and 0.7 lambda', 'wait 5 minutes', 'raise the budget, then use 3 workers', 'it took 8,000 tokens to read; cap the workers at 5',
    'the limit of 5 retries', 'budget is fine. Use 8,000 lines of context', "don't raise the cap to 8,000", 'do not set the budget to 6000 tokens']) {
    expect(figuresIn(text), text).toEqual([])
  }
})

test('BUDGET-2: a figure with another unit, or an increment with no budget in it, authorises nothing', () => {
  for (const text of ['Raise the timeout by 5,000 ms', 'raise the timeout by 5,000', 'increase it by 5,000 ms', 'raise the budget by 20,000 lines', 'extend the cap by 50%']) expect(incrementsIn(text), text).toEqual([])
  expect([incrementsIn('raise the budget by 5,000'), incrementsIn('raise it by 500k'), incrementsIn('raise the timeout by 5,000 tokens')]).toEqual([[5_000], [500_000], [5_000]])
  for (const text of ['Set the limit to 2,000 rows', 'set the cap to 3,000 files', 'limit of 2k lines']) expect(figuresIn(text), text).toEqual([])
  for (const text of ['set the limit to 20,000 rows', 'wait 30,000 ms', 'cap it at 50,000 lines']) expect(figuresIn(text), text).toEqual([])
  expect([figuresIn('set the budget to 20,000'), figuresIn('set the limit to 20,000 tokens')]).toEqual([[20_000], [20_000]])
  expect([figuresIn('Set the token limit to 2,000'), figuresIn('set the budget to 3M'), figuresIn('set the limit to 2,000 tokens')]).toEqual([[2_000], [3_000_000], [2_000]])
})

test('a closed run names each member\'s last report by the post\'s fields, never by its first word', () => {
  const reports = [
    // the kind decides, whatever the words say
    { seq: 1, agent: 'w', text: 'Parser done.', time: 't', kind: 'ready' },
    { seq: 2, agent: 'w2', text: 'READY after all? No, withdrawing.', time: 't', kind: 'revise' },
    // a post the coordinator wrote about another member is no report of the coordinator's
    { seq: 3, agent: 'coordinator', text: 'READY inv\nConfirmed inv\'s finding #1.', time: 't', kind: 'ready', subject: 'inv' },
    // with neither field a post is no report, whatever its first word and whether or not it has `ask`
    { seq: 4, agent: 'old', text: 'READY\ndone', time: 't' },
    { seq: 5, agent: 'plain', text: 'FINDING: the lexer drops tabs', time: 't', ask: false },
  ].map(post => JSON.stringify(post)).join('\n')
  const ended = parse('/project/.swarm/demo-20261116-101010', reports, JSON.stringify({
    title: 'Closed', closed: true,
    members: { coordinator: { role: 'coordinator', last_read_seq: 0 }, w: { role: 'worker', last_read_seq: 0 }, w2: { role: 'worker', last_read_seq: 0 },
      inv: { role: 'worker', profile: 'investigator', last_read_seq: 0 }, old: { role: 'worker', last_read_seq: 0 },
      plain: { role: 'worker', profile: 'investigator', last_read_seq: 0 } },
  }), [], 300)
  expect(ended.members.map(m => [m.name, m.detail])).toEqual([
    ['coordinator', ''], ['w', 'Last report: READY (#1)'], ['w2', 'Last report: REVISE (#2)'], ['inv', 'No outcome recorded'], ['old', 'No outcome recorded'],
    ['plain', 'No outcome recorded'],
  ])
})

test('a coordinator turn is decided, relayed or noop by the calls that ran, never by what they said', () => {
  expect(turnOutcome([])).toBe('noop')
  expect(turnOutcome(['board read', 'board show', 'board status', 'board plan', 'board attention'])).toBe('noop')
  // the verifier's verdict and a test are no decision of the coordinator's
  expect(turnOutcome(['board verdict', 'verify test'])).toBe('noop')
  expect(turnOutcome(['board dispatch'])).toBe('relayed')
  expect(turnOutcome(['SendMessage', 'board read'])).toBe('relayed')
  expect(turnOutcome(['Agent'])).toBe('relayed')
  // a decision outweighs any relay in the same turn
  expect(turnOutcome(['board dispatch', 'board member'])).toBe('decided')
  // writing the export acted on the run: the 14:38 turn that only turned `export` and `status` was no noop (2026-12-12)
  expect(turnOutcome(['board export', 'board status'])).toBe('decided')
  // closing, pruning or binding the run changes it, and so does each action the lists name
  expect(turnOutcome(['board kill'])).toBe('decided')
  expect(turnOutcome(['board prune'])).toBe('decided')
  expect(turnOutcome(['board bind'])).toBe('decided')
  for (const action of DECIDED_ACTIONS.board) expect([action, turnOutcome([`board ${action}`])]).toEqual([action, 'decided'])
  for (const action of DECIDED_ACTIONS.verify) expect([action, turnOutcome([`verify ${action}`])]).toEqual([action, 'decided'])
  // a verify action is not a board action of the same name, nor a tool name a board action
  expect(turnOutcome(['board accept', 'verify dispatch', 'board SendMessage'])).toBe('noop')
  // the summary counts each action once, and stays bounded however many kinds a turn ran
  expect(turnActions(new Map([['board member', 2], ['verify accept', 1]]))).toEqual({ 'board member': 2, 'verify accept': 1 })
  const many = new Map(Array.from({ length: 100 }, (_, i) => [`board x${i}`, i + 1] as const))
  expect(Object.keys(turnActions(many)).length).toBeLessThanOrEqual(24)
  expect(JSON.stringify(turnActions(many)).length).toBeLessThan(1000)
  // two names that are one once cut keep both counts
  const long = 'mcp__plugin_x__a_tool_name_long'
  expect(turnActions(new Map([[`${long}_one`, 2], [`${long}_two`, 3]]))).toEqual({ [`${long}_`]: 5 })
})

test('a verify.py command is read for its action as the guard reads it, and only one that runs the script', () => {
  const run = '/project/.swarm/demo-20261116-101010'
  expect(turnCalls(`python3 /p/verify.py ${run} /project accept c1`)).toEqual(['verify accept'])
  expect(turnCalls(`python3 -B /p/verify.py "${run}" /project prepare shared --check='make test' && python3 /p/verify.py ${run} /project commit c1 -m done`)).toEqual(['verify prepare', 'verify commit'])
  // reading or copying the script runs nothing
  expect(turnCalls(`cat /p/verify.py; cp /p/verify.py /tmp/x`)).toEqual([])
  expect(turnCalls(`grep accept /p/verify.py`)).toEqual([])
  expect(turnCalls(`python3 /p/board.py ${run} read coordinator`)).toEqual(['board read'])
  // a substitution runs its command, once, at any depth; quoted text runs nothing
  expect(turnCalls(`X=$(python3 /p/verify.py ${run} /project accept c1)`)).toEqual(['verify accept'])
  expect(turnCalls('X=`python3 /p/verify.py ' + run + ' /project accept c1`')).toEqual(['verify accept'])
  expect(turnCalls(`echo "$(echo $(python3 /p/verify.py ${run} /project commit c1))"`)).toEqual(['verify commit'])
  expect(turnCalls(`echo '$(python3 /p/verify.py ${run} /project accept c1)'`)).toEqual([])
  // after `||` it runs when the left failed, which a successful line cannot rule out; after `true` or `:` never
  expect(turnCalls(`false || python3 /p/verify.py ${run} /project accept c1`)).toEqual(['verify accept'])
  expect(turnCalls(`python3 /p/board.py ${run} status || python3 /p/verify.py ${run} /project accept c1`)).toEqual(['board status', 'verify accept'])
  expect(turnCalls(`: || python3 /p/verify.py ${run} /project accept c1`)).toEqual([])
  expect(turnCalls(`true || python3 /p/verify.py ${run} /project accept c1`)).toEqual([])
  expect(turnCalls(`true || X=$(python3 /p/verify.py ${run} /project accept c1)`)).toEqual([])
  expect(turnCalls(`cd /project && python3 /p/verify.py ${run} /project accept c1`)).toEqual(['verify accept'])
  expect(turnCalls(`true || echo no; python3 /p/verify.py ${run} /project accept c1`)).toEqual(['verify accept'])
  expect(turnCalls(`false || python3 /p/verify.py ${run} /project accept c1`)).toEqual(['verify accept'])
  // the script is the word python runs, not an assignment before it that names the script too
  expect(turnCalls(`SCRIPT=/tmp/verify.py python3 /p/verify.py ${run} /project accept c1`)).toEqual(['verify accept'])
  expect(turnCalls(`/p/verify.py ${run} /project accept c1`)).toEqual(['verify accept'])
  expect(turnCalls(`python3 -B -W ignore /p/verify.py ${run} /project accept c1 >/dev/null`)).toEqual(['verify accept'])
  // a turn's record reads board.py by the same rule
  // a statement before `;`, `|`, `&&` or `||` ran, and counts; one after `||` counts unless the left never fails
  expect(turnCalls(`R=$(python3 /p/board.py ${run} status) && python3 /p/verify.py ${run} /project prepare shared || python3 /p/board.py ${run} post coordinator`))
    .toEqual(['board status', 'verify prepare', 'board post'])
  expect(turnCalls(`python3 /p/board.py ${run} member w paths=a; python3 /p/board.py ${run} read coordinator`)).toEqual(['board member', 'board read'])
  expect(turnCalls(`python3 /p/board.py ${run} dispatch; python3 /p/verify.py ${run} /project accept c1`)).toEqual(['board dispatch', 'verify accept'])
  expect(turnCalls(`python3 /p/verify.py ${run} /project accept c1 | tail -1`)).toEqual(['verify accept'])
  expect(turnCalls(`python3 /p/verify.py ${run} /project accept c1 | tail -1; python3 /p/board.py ${run} dispatch`)).toEqual(['verify accept', 'board dispatch'])
  // a trailing `;`, a newline or `&` leaves the last statement the last
  expect(turnCalls(`python3 /p/board.py ${run} dispatch;`)).toEqual(['board dispatch'])
  expect(turnCalls(`python3 /p/board.py ${run} dispatch\n`)).toEqual(['board dispatch'])
  expect(turnCalls(`echo go\npython3 /p/board.py ${run} dispatch &`)).toEqual(['board dispatch'])
  // a substitution's statements by the same rule
  expect(turnCalls(`X=$(python3 /p/board.py ${run} dispatch; python3 /p/board.py ${run} status) && echo "$X"`)).toEqual(['board dispatch', 'board status'])
})

// Seen 2026-12-30: `brief` sent as the text '["audit"]' was refused four times, and each brief was written again.
test('a brief names its members as a comma list or as the same list in JSON text', () => {
  const cases = [
    { brief: 'audit', names: ['audit'] },
    { brief: 'a,b', names: ['a', 'b'] },
    { brief: '["audit"]', names: ['audit'] },
    { brief: ' ["a", "@b"] ', names: ['a', '@b'] },
    // no list of names: left as written, which the name check refuses
    { brief: '[audit]', names: ['[audit]'] },
    { brief: '[["a"]]', names: ['[["a"]]'] },
    { brief: '[1]', names: ['[1]'] },
    { brief: '[]', names: ['[]'] },
  ]
  cases.forEach(({ brief, names }) => expect(briefNames(brief)).toEqual(names))
})

test('a brief is the post the board recorded as one, never one that starts with the word', () => {
  const briefed = { ...post('@w fix the lexer', ['w']), agent: 'coordinator', ask: false, brief: 'w' }
  expect(briefOf(briefed)).toBe('w')
  expect(verdictOf(briefed)?.label).toBe('BRIEF')
  // a post that only starts with the word is no brief, and shows no BRIEF chip; the word stays in its body
  const worded = { ...post('@w BRIEF fix the lexer', ['w']), agent: 'coordinator', ask: false }
  expect(briefOf(worded)).toBe('')
  expect(verdictOf(worded)).toBeUndefined()
  expect(chipped(worded)).toBe('BRIEF fix the lexer')
  // the field is kept off the board line, and only as a member's name
  expect(postFields({ brief: 'w' }).brief).toBe('w')
  expect(postFields({ brief: 3 }).brief).toBeUndefined()
  // a shared brief names every member it briefs
  expect(briefOf({ brief: 'a,b' })).toBe('a,b')
  // a post the board recorded as a brief shows BRIEF: a leading READY is not the chip's word, so it stays in the body
  const readyBrief = { ...briefed, text: '@w READY to start: fix the lexer' }
  expect(verdictOf(readyBrief)?.label).toBe('BRIEF')
  expect(chipped(readyBrief)).toBe('READY to start: fix the lexer')
})

test('a verdict finding names its root cause from the closed set', () => {
  expect(CAUSES).toContain('design')
  expect(Object.isFrozen(CAUSES)).toBe(true)
})

// 0.5.0: detached checks. verify.py's `checks` is the board waiter's, run with the token it queued: no agent runs it.
test('verify.py checks is read in every spelling an agent may type it, and nothing else is', () => {
  for (const [command, expected] of [
  ['python3 /p/verify.py /p/.swarm/r /project checks c1 --token=abc', true],
  ['python3 -B "/p/verify.py" /p/.swarm/r /project checks c1', true],
  ['cd /x && python3 /p/verify.py R P checks c1', true],
  ['false || python3 /p/verify.py R P checks c1', true],
  ['A=checks; python3 /p/verify.py R P $A c1', true],
  ['python3 /p/verify.py R P $(echo checks) c1', true],
  // argparse reads past a `--`; xargs appends the action; a split word or an unknown action may be `checks`.
  ['python3 /p/verify.py -- /p/.swarm/r /p checks c --token=t', true],
  ['python3 /p/verify.py /p/.swarm/r -- /p checks c --token=t', true],
  ["echo 'checks c --token=t' | xargs python3 /p/verify.py /p/.swarm/r /p", true],
  ['xargs python3 /p/verify.py R P < args', true],
  ["echo '/p/verify.py R P checks c --token=t' | xargs python3", true],
  ['python3 /p/verify.py $X test c1 v', true],
  ["A='/run /project checks c1 --token=t1'; python3 /p/verify.py $A", true],
  ['python3 /p/verify.py "$@"', true],
  ['python3 /p/verify.py R P chec c1', false],
  // a verify.py that is not the engine's, or a command that only names the file, runs no checks
  ['python3 scripts/verify.py input.json', false],
  ['python3 tools/verify.py --strict src', false],
  ['./verify.py dist', false],
  ['uv run verify.py', false],
  ['git add skills/swarm/scripts/verify.py', false],
  ['sed -n 1,40p skills/swarm/scripts/verify.py', false],
  ['rsync -a skills/swarm/scripts/verify.py /tmp/x/', false],
  ['python3 -m pytest tests/test_verify.py -q && echo "checks done"', false],
  ['python3 /p/verify.py R P test c1 v', false],
  ['python3 /p/verify.py R P prepare --check=unit:npm test', false],
  ['python3 /p/verify.py R P prepare --check unit:npm shared', false],
  ['python3 /p/verify.py R P accept c1', false],
  ['git log --grep checks', false],
  ['python3 /p/board.py R checks', false],
  ['python3 /p/verify.py R P gate w1 --token=t1', true],
  ['python3 /p/verify.py $X gate w1 --token=t1', true],
  ['python3 /p/board.py R checks --gate=w1', false],
  // a run or project folder that is named like an action is no action
  ['python3 /p/verify.py /p/gate/.swarm/r gate test c1 v', false],
  ['python3 /p/verify.py checks/.swarm/r checks test c1 v', false],
  ["A='/r /p gate'; python3 /p/verify.py $A w1 --token=t", true],
  ] as const) expect([command, runsVerifyChecks(command)]).toEqual([command, expected])
  expect(hasHiddenBoardLimit('python3 /p/board.py /p/.swarm/r-20260101-000000 limit gate=on')).toBe(false)
  expect(runsBoardApprove('python3 /p/board.py /p/.swarm/r-20260101-000000 approve accept')).toBe(true)
  expect(runsBoardApprove('A=approve; python3 /p/board.py /p/.swarm/r $A close')).toBe(true)
  expect(runsBoardApprove('python3 /p/board.py /p/.swarm/r status')).toBe(false)
})

test('every toast speaks in one voice, and a milestone that could not start is told in one sentence', () => {
  const fixed = Object.values(TOASTS).flatMap(entry => typeof entry === 'string' ? [entry] : [])
  const said = [...fixed, ...Object.values(TOASTS.returned), TOASTS.said('x'), TOASTS.noConversation('w', 'it ended'), TOASTS.pausedUntold('a member'), TOASTS.diffFailed('abc', ''),
    TOASTS.exported('/r/summary.md'), TOASTS.exportFailed(''), TOASTS.postUnread(3), TOASTS.postFailed('')]
  expect(said.filter(text => /^(?:[a-z]|Swarm\b)/.test(text) || text.includes('unable to'))).toEqual([])
  expect(TOASTS.coordinatorUntold).toBe('Could not notify the coordinator. Check the board for pending work.')
  expect(TOASTS.checksRunning('')).toBe('The candidate\'s checks are running. The run goes on by itself when they end.')
  expect(TOASTS.checksRunning('3m')).toBe(`${TOASTS.checksRunning('')} The last run took 3m.`)
  expect(TOASTS.boundaryStuck({ accepted: 'a', next: 'b' }, '/r/milestones/a.json')).toBe('Milestone a is accepted, but the coordinator\'s conversation could not be compacted, so milestone b has not started. The handover record is at /r/milestones/a.json.')
})

test('the minimised pane and the band take where a run stands from one order, and only the words for whose it is differ', () => {
  // Cast: a standing reads only these fields of a run's snapshot.
  const of = (fields: object): Swarm => ({ dir: '/p/.swarm/r', isClosed: false, isPaused: false, members: [], attention: [], posts: [], ...fields }) as unknown as Swarm
  const asks = { lead: { state: { kind: 'held' } }, posts: [{ seq: 4, agent: 'coordinator', to: ['lead'], ask: true }] }
  // A pause outranks the question, on both.
  expect(runStanding(of({ ...asks, isPaused: true }))).toEqual({ text: 'paused', color: 'warning' })
  expect(shortcutBadge(of({ ...asks, isPaused: true, attention: [{}] })).text).toBe('paused · 1 needs attention')
  expect([runStanding(of(asks))?.text, runStanding(of(asks), false)?.text]).toEqual(['needs you', 'waits for the user'])
  // Running checks are said in the caller's own words, with their age; an open gate has none.
  expect(runStanding(of({ check: { candidate: 'c1', token: 't1', state: 'running' } }), true, 'checks running 42s')?.text).toBe('checks running 42s')
  expect(runStanding(of({ gates: [{ member: 'w', seq: 1 }] }), true, 'checks green')?.text).toBe("checking a member's commit")
  expect(runStanding(of({}))).toBeUndefined()
})

// A run whose members all stopped while its candidate's checks run is working: with no word for it the shortcut went
// blank and the emblem idle, and the run read as finished (seen 2026-12-23).
for (const [name, fields, text, emblem] of [
  ['a member works', { members: [{ status: 'working' }] }, '1 working', 'working'],
  ['checks queued, nobody works', { check: { candidate: 'c1', token: 't1', state: 'queued' } }, 'checking the work', 'working'],
  ['checks running, nobody works', { check: { candidate: 'c1', token: 't1', state: 'running' } }, 'checking the work', 'working'],
  ['a READY gate open, nobody works', { gates: [{ member: 'w', seq: 1 }] }, "checking a member's commit", 'working'],
  ['checks green, nobody works', { check: { candidate: 'c1', token: 't1', state: 'green' } }, '', 'idle'],
  ['checks running on a paused run', { isPaused: true, check: { candidate: 'c1', token: 't1', state: 'running' } }, 'paused', 'paused'],
  ['landed, and its close is the user\'s', { landed: { candidate: 'c1', commit: null, at: null, final: true }, policy: { close: 'user' }, isResting: true }, 'landed, needs you', 'idle'],
  ['no coordinator started, in this conversation\'s turn', { lead: { state: { kind: 'returned', why: 'start-failed' } }, members: [{ status: 'coordinating' }] }, 'needs you', 'coordinating'],
  ['no coordinator started, a member at work', { lead: { state: { kind: 'returned', why: 'start-failed' } }, members: [{ status: 'working' }] }, '1 working', 'working'],
  ['the coordinator asks the person', { lead: { state: { kind: 'held' } }, posts: [{ seq: 4, agent: 'coordinator', to: ['lead'], ask: true }] }, 'needs you', 'idle'],
  ['checks running on a closed run', { isClosed: true, check: { candidate: 'c1', token: 't1', state: 'running' } }, '', 'closed'],
] as const) {
  test(`the shortcut and the emblem say what a run does: ${name}`, () => {
    // Cast: the badge and the emblem read only these fields of a run's snapshot.
    const shown = { dir: '/p/.swarm/r', isClosed: false, isPaused: false, members: [], attention: [], posts: [], ...fields } as unknown as Swarm
    expect([shortcutBadge(shown).text, emblemStateOf(shown)]).toEqual([text, emblem])
  })
}

test('a candidate\'s check is kept in its own shape, and its words for the pane come from its fields', () => {
  const raw = { candidate: 'c1', token: 't1', state: 'running', queued: 100, started: 160, finished: null, reason: null, class: null, tries: 1 }
  expect(checkOf(raw)).toEqual(raw)
  // no known state, no candidate or no token is no check
  expect(checkOf({ ...raw, state: 'done' })).toBeNull()
  expect(checkOf({ ...raw, candidate: 4 })).toBeNull()
  expect(checkOf(null)).toBeNull()
  // a time that is no number is none
  expect(checkOf({ ...raw, started: 'soon' })?.started).toBeNull()
  const running = { isClosed: false, check: checkOf(raw) }
  expect(isChecking(running)).toBe(true)
  expect(isChecking({ ...running, isClosed: true })).toBe(false)
  expect(isChecking({ isClosed: false, check: checkOf({ ...raw, state: 'queued' }) })).toBe(true)
  expect(isChecking({ isClosed: false, check: checkOf({ ...raw, state: 'green' }) })).toBe(false)
  expect(isChecking({ isClosed: false, check: null })).toBe(false)
  // aged from the start, else from the queueing; a terminal state shows no age
  expect(checkLabel(running, 202_000)).toBe('checking the work, 42s')
  expect(checkLabel(running, (160 + 3 * 60 + 5) * 1000)).toBe('checking the work, 3m')
  expect(checkLabel(running, (160 + 3600 + 120) * 1000)).toBe('checking the work, 1h 2m')
  expect(checkLabel({ isClosed: false, check: checkOf({ ...raw, state: 'queued', started: null }) }, 110_000)).toBe('waiting to check the work, 10s')
  expect(checkLabel({ isClosed: false, check: checkOf({ ...raw, state: 'code-failure' }) }, 900_000)).toBe('checks failed')
  expect(checkLabel({ isClosed: false, check: null }, 900_000)).toBe('')
})

test('the pane says each check state, pause cause, status and attention item in the person\'s words', () => {
  const ended = (state: string) => checkLabel({ isClosed: false, check: checkOf({ candidate: 'c1', token: 't1', state, queued: 100 }) }, 900_000)
  for (const [label, state, said] of [['green', 'green', 'checks passed'], ['code-failure', 'code-failure', 'checks failed'], ['timeout', 'timeout', 'checks timed out'], ['infrastructure', 'infrastructure', 'checks could not run']] as const) {
    expect([label, ended(state)]).toEqual([label, said])
  }
  const milestone = (used: number) => ({ paused: 'x', paused_by: 'milestone-budget', usage: { tokens: { coordinator: used } }, milestones: [{ name: 'm1', stage: 'started', budget: 100, spent_at_start: 0 }] })
  for (const [label, state, cause] of [
    ['not paused', {}, undefined],
    ['boundary', { paused: 'x', paused_by: 'milestone-boundary', limits: { budget: '10' }, usage: { tokens: { coordinator: 50 } } }, 'boundary'],
    ['milestone over its budget', milestone(100), 'milestone-budget'],
    ['run over its budget', { paused: 'x', paused_by: 'budget', limits: { budget: '10' }, usage: { tokens: { coordinator: 10 } } }, 'budget'],
    ['budget pause raised past', { paused: 'x', paused_by: 'budget', limits: { budget: '100' }, usage: { tokens: { coordinator: 10 } } }, 'other'],
    ['legacy pause, no paused_by', { paused: 'by the coordinator' }, 'other'],
  ] as const) expect([label, pauseCause(state)]).toEqual([label, cause])
  const member = { role: 'worker', id: 'a1' } as never
  for (const [label, got, word] of [
    ['coordinator between turns', statusOf('coordinator', { role: 'coordinator' } as never, []), 'idle'],
    ['no agent listed', statusOf('worker', member, []), 'not in session'],
    ['agent ended', statusOf('worker', member, [{ id: 'a1', status: 'completed' }] as never), 'waiting'],
  ] as const) expect([label, got]).toEqual([label, word])
  for (const [label, got, word] of [
    ['idle colour', statusKey('idle'), 'inactive'], ['not in session colour', statusKey('not in session'), 'inactive'], ['waiting colour', statusKey('waiting'), 'waiting'],
    ['retired', statusLabel('killed'), 'retired'], ['run closed', statusLabel('closed'), 'run closed'], ['others as they are', statusLabel('waiting'), 'waiting'],
    ['known kind', formatAttentionKind('heavy'), 'CONTEXT CEILING'], ['unknown kind', formatAttentionKind('new_kind'), 'NEW KIND'],
  ] as const) expect([label, got]).toEqual([label, word])
  const item = (kind: string) => ({ kind, member: 'parser', seq: 4, text: 'Run retry parser, or replace it' })
  expect(['ignored', attentionSentence(item('ignored'))]).toEqual(['ignored', '@parser was woken several times and has not read its mentions.'])
  expect(['unknown keeps the board\'s words', attentionSentence(item('mystery'))]).toEqual(['unknown keeps the board\'s words', 'Run retry parser, or replace it'])
  expect(['paused says why', attentionSentence(item('paused'), pauseLine('budget', {}))]).toEqual(['paused says why', 'The run is paused. The run spent its token budget. Press +500k & resume, or type a new total in the chat.'])
  expect(['boundary compacting', pauseLine('boundary-compact', { accepted: 'm1', next: 'm2' })]).toEqual(['boundary compacting', 'Milestone m1 landed. Swarm compacts this conversation, then starts milestone m2 by itself.'])
})

test('a post\'s check and route are kept as the board wrote them, and name the wake they start', () => {
  const kept = postFields({ check: { candidate: 'c1', token: 't1', state: 'green', extra: 1 }, route: 'one-owner' })
  expect(kept.check).toEqual({ candidate: 'c1', token: 't1', state: 'green' })
  expect(kept.route).toBe('one-owner')
  expect(postFields({ check: { candidate: 'c1', state: 'green' }, route: 3 })).toEqual({})
  const green = { seq: 4, check: { candidate: 'c1', token: 't1', state: 'green' as const } }
  expect(unreadWake([green])).toEqual({ triggers: ['check'], sources: ['c1'] })
  expect(unreadWake([{ ...green, route: 'no-owner' }])).toEqual({ triggers: ['route'], sources: ['c1'] })
  expect(unreadWake([{ seq: 3 }, green])).toEqual({ triggers: ['unread', 'check'], sources: ['#3', 'c1'] })
  expect(unreadWake([{ seq: 3 }])).toEqual({ triggers: ['unread'], sources: ['#3'] })
})

test('parse carries the attention report\'s check, and none from an older board', () => {
  const roster = JSON.stringify({ title: 'r', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } })
  const check = { candidate: 'c1', token: 't1', state: 'queued', queued: 1, started: null, finished: null, reason: null, class: null, tries: 1 }
  expect(parse('/r', '', roster, [], 300, { items: [], members: {}, check }).check).toEqual(check)
  expect(parse('/r', '', roster, [], 300, { items: [], members: {} }).check).toBeNull()
})

test('parse carries the attention report\'s open gates in their own shape, and counts none on a closed run or from an older board', () => {
  const roster = JSON.stringify({ title: 'r', members: { coordinator: { role: 'coordinator', last_read_seq: 0 } } })
  const gate = { member: 'parser', seq: 1, commit: 'a'.repeat(40), state: 'running', token: 'gt1', queued: 1, started: 2 }
  const report = { items: [], members: {}, gates: [gate, { member: 'x' }, { ...gate, seq: 1.5 }] }
  const open = parse('/r', '', roster, [], 300, report)
  expect(open.gates).toEqual([gate])
  expect(isGating(open)).toBe(true)
  expect(parse('/r', '', roster, [], 300, { items: [], members: {} }).gates).toEqual([])
  expect(isGating(parse('/r', '', roster, [], 300, { items: [], members: {}, gates: [] }))).toBe(false)
  const closed = parse('/r', '', JSON.stringify({ title: 'r', closed: true, members: {} }), [], 300, report)
  expect([closed.gates, isGating(closed)]).toEqual([[], false])
})

/** The keys KEY finds at the head of a line in the block of TEXT that OPENS starts and a line with a lone brace ends. */
const blockKeys = (text: string, opens: string, key: RegExp): string[] => {
  const at = text.indexOf(opens)
  const end = text.indexOf('\n}', at)
  return at < 0 || end < 0 ? [] : [...text.slice(at, end).matchAll(key)].map(match => match[1]!).sort()
}

test('a start of the hooks\' own is right only as one agent on the model asked for', () => {
  const want = { mark: '[start a-2]', plugin: 'swarm', model: 'claude-sonnet-5-6' }
  const made = { id: 'u1', description: '@ui: src [start a-2]', spawnedBy: 'swarm', model: 'claude-sonnet-5-6' }
  const cases: readonly [string, Parameters<typeof startedWorker>[0], Parameters<typeof startedWorker>[1], readonly string[], boolean][] = [
    ['an answered id, listed', { model: 'claude-sonnet-5-6', agentId: 'u1' }, [made], ['u1'], true],
    ['an answered id, the list unread', { model: 'claude-sonnet-5-6', agentId: 'u1' }, [], ['u1'], true],
    ['an answered id on an older model, the list unread', { model: 'claude-sonnet-5-5', agentId: 'u1' }, [], ['u1'], false],
    ['the list says an older model', { model: 'claude-sonnet-5-6', agentId: 'u1' }, [{ ...made, model: 'claude-sonnet-5-5' }], ['u1'], false],
    ['an alias alone proves no model', { model: 'sonnet', agentId: 'u1' }, [], ['u1'], false],
    ['a host\'s own form of the id', { model: 'us.anthropic.claude-sonnet-5-6-v1', agentId: 'u1' }, [], ['u1'], true],
    ['no id, known by the list', { model: 'sonnet' }, [made], ['u1'], true],
    ['no id, another start of the same member', { model: 'sonnet' }, [{ ...made, description: '@ui: src [start a-1]' }], [], false],
    ['no id, another\'s agent', { model: 'sonnet' }, [{ ...made, spawnedBy: 'other' }], [], false],
    ['no id, a start with no mark', { model: 'sonnet' }, [{ ...made, description: '@ui: src' }], [], false],
    ['no id, two agents', { model: 'sonnet' }, [made, { ...made, id: 'u2' }], ['u1', 'u2'], false],
  ]
  for (const [name, answer, listed, ids, isRight] of cases) {
    const got = startedWorker(answer, listed, want)
    expect([name, got.ids]).toEqual([name, ids])
    expect([name, got.isRight]).toEqual([name, isRight])
  }
})

test('the hooks start a worker with the prompt the coordinator is told to give one', async () => {
  const bun = (globalThis as { Bun?: { file: (path: string) => { text: () => Promise<string> } } }).Bun
  if (bun === undefined) return
  const plugin = `${decodeURIComponent(new URL('.', (import.meta as unknown as { url: string }).url).pathname)}..`
  const filled = { '<name>': 'ui', '<title>': 'Demo swarm', '<script>': '/p x/scripts/board.py', '<run>': '/a b/.swarm/demo-20261225-101010' }
  const expected = Object.entries(filled).reduce((text, [slot, value]) => text.replaceAll(slot, value),
    'You are @<name> in the swarm "<title>".\nYour brief is on the board. Start with: python3 \'<script>\' \'<run>\' read <name>')
  expect(workerPrompt('ui', 'Demo swarm', '/p x/scripts', '/a b/.swarm/demo-20261225-101010')).toBe(expected)
  for (const path of ['agents/coordinator.md', 'skills/swarm/SKILL.md']) {
    // The block is indented in its list item: the leading blanks of each line go. "     You are" becomes "You are"; "You are" is unchanged.
    // https://regex101.com/?flavor=javascript&regex=%5E%20%2B&flags=gm&testString=%20%20%20%20%20You%20are%0AYou%20are
    const text = (await bun.file(`${plugin}/${path}`).text()).replace(/^ +/gm, '')
    const given = Object.entries(filled).reduce((all, [slot, value]) => all.replaceAll(slot, value), text)
    expect([path, given.includes(`\`\`\`\n${expected}\n\`\`\``)]).toEqual([path, true])
  }
})

test('every attention label has one row in the README table, and no row names another', async () => {
  const bun = (globalThis as { Bun?: { file: (path: string) => { text: () => Promise<string> } } }).Bun
  if (bun === undefined) return
  const plugin = `${decodeURIComponent(new URL('.', (import.meta as unknown as { url: string }).url).pathname)}..`
  const section = (await bun.file(`${plugin}/README.md`).text()).split('\n## Needs attention\n')[1]?.split('\n## ')[0] ?? ''
  const [, , ...rows] = section.split('\n').filter(line => line.startsWith('| ')).map(line => line.split('|')[1]!.trim().toUpperCase())
  expect(rows.sort()).toEqual([...ATTENTION_LABELS].sort())
})

test('the policy keys agree in the board, the Policy type, both hook policies and the parity vectors', async () => {
  const bun = (globalThis as { Bun?: { file: (path: string) => { text: () => Promise<string>; json: () => Promise<unknown> } } }).Bun
  if (bun === undefined) return
  const plugin = `${decodeURIComponent(new URL('.', (import.meta as unknown as { url: string }).url).pathname)}..`
  // An entry of the board's POLICY: a key four spaces in. Matches `    "gate": (` ("gate"); rejects `    # "gate": x`.
  // https://regex101.com/?flavor=javascript&regex=%5E%20%7B4%7D%22%28%5Cw%2B%29%22%3A&flags=gm&testString=%20%20%20%20%22gate%22%3A%20%28%0A%20%20%20%20%23%20%22gate%22%3A%20x
  const board = blockKeys(await bun.file(`${plugin}/skills/swarm/scripts/board/roster.py`).text(), '\nPOLICY = {', /^ {4}"(\w+)":/gm)
  // A field of the Policy type: a name two spaces in. Matches "  gate?: 'on'" ("gate"); rejects "  /** gate: x */".
  // https://regex101.com/?flavor=javascript&regex=%5E%20%7B2%7D%28%5Cw%2B%29%5C%3F%3F%3A&flags=gm&testString=%20%20gate%3F%3A%20%27on%27%0A%20%20%2F%2A%2A%20gate%3A%20x%20%2A%2F
  const typed = blockKeys(await bun.file(`${plugin}/types/index.d.ts`).text(), '\nexport type Policy = {', /^ {2}(\w+)\??:/gm)
  const parity = await bun.file(`${plugin}/tests/parity.json`).json() as { policy: { new: Partial<Policy> } }
  const keys = (policy: object): string[] => Object.keys(policy).sort()
  expect(board).not.toEqual([])
  expect(['Policy type', typed]).toEqual(['Policy type', board])
  // A key the normalizer drops is one the hooks never see, however the board set it. Values it cannot read fall back.
  expect(['normalizePolicy', keys(normalizePolicy(Object.fromEntries(board.map(key => [key, 'on']))))]).toEqual(['normalizePolicy', board])
  // What a run that names no policy gets: the same keys wherever that is written down, each one of the board's.
  expect(['policy.new', keys(parity.policy.new)]).toEqual(['policy.new', keys(DEFAULT_POLICY)])
  expect(['normalizePolicy of nothing', keys(normalizePolicy(undefined))]).toEqual(['normalizePolicy of nothing', keys(DEFAULT_POLICY)])
  expect(keys(DEFAULT_POLICY).filter(key => !board.includes(key))).toEqual([])
})

test('review remediation: grant re, hidden approve/checks/milestone guards, and normalizePolicy', () => {
  expect(questionArgs({ action: 'grant', name: 'w1', paths: 'src/', re: [4] })).toEqual(['--re=4'])
  expect(questionArgs({ action: 'grant', name: 'w1', paths: 'src/', ask: true, re: [4] })).toHaveProperty('deny')

  expect(runsBoardApprove("python3 b'o'ard.py /run a'p'prove accept")).toBe(true)
  expect(runsBoardApprove("python3 b\\oard.py /run a\\pprove close")).toBe(true)
  expect(runsBoardApprove("python3 board.py /run $'\\u0061pprove' accept")).toBe(true)
  expect(runsBoardApprove('echo approve accept | xargs python3 board.py /run')).toBe(true)

  expect(runsVerifyChecks("python3 v'e'rify.py /run /proj g'a'te")).toBe(true)
  expect(runsVerifyChecks('python3 v\\erify.py /run /proj c\\hecks')).toBe(true)

  expect(hasHiddenBoardMilestone('S=/p/board.py; python3 $S /run milestone --next')).toBe(true)
  expect(hasHiddenBoardMilestone('sh -c "python3 /p/board.py /run milestone m1 --raise budget=90000"')).toBe(true)
  expect(hasHiddenBoardMilestone('python3 /p/board.py /run milestone --next')).toBe(false)

  expect(normalizePolicy({ handover: 'off', context_cap: '50000' }).context_cap).toBe('')
  expect(normalizePolicy({ handover: 'on', context_cap: '50000' }).context_cap).toBe('50000')
  expect(normalizePolicy({ handover: 'on', context_cap: 'bad' }).context_cap).toBe('')
})

test('an engine action hidden in the run-folder word, run through parallel, or run as a module is refused', () => {
  // a substitution in the run-folder word splits into the action slot
  expect(runsBoardApprove('python3 /p/board.py $(echo /p/.swarm/r approve) accept')).toBe(true)
  expect(runsBoardApprove('python3 /p/board.py `echo /p/.swarm/r approve` accept')).toBe(true)
  expect(runsBoardApprove('R="/p/.swarm/r approve"; python3 /p/board.py $R accept')).toBe(true)
  expect(hasHiddenBoardLimit('python3 /p/board.py $(echo /p/.swarm/r limit) --raise budget=99999999')).toBe(true)
  expect(hasHiddenBoardMilestone('python3 /p/board.py $(echo /p/.swarm/r milestone) --next')).toBe(true)
  for (const plain of ['python3 /p/board.py "$RUN" read w', 'python3 /p/board.py /p/.swarm/r read w']) {
    expect([plain, runsBoardApprove(plain), hasHiddenBoardLimit(plain), hasHiddenBoardMilestone(plain)]).toEqual([plain, false, false, false])
  }

  // GNU parallel appends its ::: arguments, so any action may reach the script
  expect(runsBoardApprove('parallel python3 /p/board.py /p/.swarm/r ::: approve ::: accept')).toBe(true)
  expect(runsBoardApprove('/opt/homebrew/bin/parallel python3 /p/board.py /p/.swarm/r ::: approve ::: accept')).toBe(true)
  expect(hasHiddenBoardLimit('parallel python3 /p/board.py /p/.swarm/r ::: limit ::: budget=9')).toBe(true)
  expect(hasHiddenBoardMilestone('parallel python3 /p/board.py /p/.swarm/r ::: milestone ::: --next')).toBe(true)
  expect(runsVerifyChecks('parallel python3 /p/verify.py /r /p ::: gate ::: w')).toBe(true)
  expect(runsBoardApprove('parallel echo ::: approve')).toBe(false)
  expect(runsVerifyChecks('parallel echo ::: gate')).toBe(false)
  // parallel counts where it launches, after a wrapper too, never as a report's word
  expect(runsBoardApprove('nice -n 5 parallel python3 /p/board.py /p/.swarm/r ::: approve')).toBe(true)
  expect(runsBoardApprove('xargs -I{} parallel python3 /p/board.py {} ::: approve')).toBe(true)
  expect(runsBoardApprove('P=parallel; $P python3 /p/board.py /p/.swarm/r ::: approve')).toBe(true)
  const said = 'python3 /p/board.py /p/.swarm/r post w parallel'
  expect([runsBoardApprove(said), hasHiddenBoardLimit(said), hasHiddenBoardMilestone(said)]).toEqual([false, false, false])
  expect(runsVerifyChecks('python3 /p/verify.py /r /p prepare shared --check parallel')).toBe(false)

  // python -m runs the engine module as surely as its path does
  expect(runsBoardApprove('PYTHONPATH=/p/scripts python3 -m board /p/.swarm/r approve accept')).toBe(true)
  expect(runsBoardApprove('python3 -mboard /p/.swarm/r approve accept')).toBe(true)
  expect(runsBoardApprove('python3 -m scripts.board /p/.swarm/r approve accept')).toBe(true)
  expect(hasHiddenBoardLimit('python3 -m board /p/.swarm/r limit --raise budget=9')).toBe(true)
  expect(hasHiddenBoardMilestone('python3 -m board /p/.swarm/r milestone --next')).toBe(true)
  expect(runsVerifyChecks('cd /p/scripts && python3 -m verify /r /p gate w --token=T')).toBe(true)
  expect(runsVerifyChecks('python3 -Bm verify /r /p gate w')).toBe(true)
  expect(runsVerifyChecks("python3 -m 'verify' /r /p gate w")).toBe(true)
  expect(runsVerifyChecks("python3 -m v'erify' /run /project gate parser --token=T")).toBe(true)
  expect(runsVerifyChecks('python3 -m"verify" /r /p gate w')).toBe(true)
  // an assignment before the command is never the script, so the launched one's action is read
  expect(runsBoardApprove("B=/p/board.py python3 /p/board.py /run a'p'prove accept c1")).toBe(true)
  expect(runsVerifyChecks("V=/p/verify.py python3 /p/verify.py /run /proj g'a'te")).toBe(true)
  expect(hasHiddenBoardLimit("B=/p/board.py python3 /p/board.py /run l'i'mit w budget=9")).toBe(true)
  expect(hasHiddenBoardMilestone("B=/p/board.py python3 /p/board.py /run m'i'lestone --next")).toBe(true)
  expect(runsBoardApprove('B=/p/board.py python3 /p/board.py /run read w')).toBe(false)
  expect(runsBoardApprove('python3 -Bm board /p/.swarm/r approve accept')).toBe(true)
  expect(hasHiddenBoardMilestone('parallel python3 /p/board.py /p/.swarm/r milestone :::: args.txt')).toBe(true)
  expect(hasHiddenBoardLimit('parallel python3 /p/board.py /p/.swarm/r limit :::: args.txt')).toBe(true)
  expect(actsAsAnother('python3 -m board /r post other', 'w', { role: 'worker', last_read_seq: 0 })).toBeDefined()
  expect(runsBoardApprove('python3 -B -m unittest tests.test_board.X.test_approve')).toBe(false)
  expect(runsVerifyChecks('python3 -B -m unittest tests.test_verify.X.test_checks')).toBe(false)
})

test('a grant post on the board is read as no report and wakes nobody', () => {
  const roster = JSON.stringify({ members: { coordinator: { role: 'coordinator' }, parser: { role: 'worker' } } })
  const grant = { seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser granted paths=b', time: '2026-01-01T00:00:00Z', kind: 'grant', ask: false }
  expect(() => parse('/r', JSON.stringify(grant), roster, [])).not.toThrow()
  expect(reportOf({ text: 'x', kind: 'grant' })).toBeUndefined()
})

test('an unread approval post wakes the coordinator with its candidate as the source', () => {
  expect(unreadWake([{ seq: 4, approval: { what: 'commit', candidate: 'c1' } }])).toEqual({ triggers: ['approval'], sources: ['c1'] })
  expect(unreadWake([{ seq: 3 }, { seq: 4, approval: { what: 'accept', candidate: 'c1' } }])).toEqual({ triggers: ['unread', 'approval'], sources: ['#3', 'c1'] })
  // a close notice names no candidate: its post is the source
  expect(unreadWake([{ seq: 5, approval: { what: 'close' } }])).toEqual({ triggers: ['unread'], sources: ['#5'] })
})

test('a leader is told to post its change to the coordinator, and never to register a worker', () => {
  for (const denied of [coordinatorEdit('/project/src/a.ts', '/project'), coordinatorBashWrite('/project/src/a.ts', '/project'), coordinatorEdit('', '/project')]) {
    const told = leaderEditDenial(denied!)
    expect([told.includes('Post the change to @coordinator'), told.includes('Register a worker'), /the coordinator does/.test(told), told.includes('$TMPDIR')]).toEqual([true, false, false, true])
  }
  expect(leaderEditDenial('Another refusal of the coordinator.')).toBe('Another refusal of the coordinator.')
})

test('coordinatorEdit refuses paths inside the project or unresolvable paths and allows outside ones', () => {
  expect(coordinatorEdit('/project/src/a.ts', '/project')).toContain('Register a worker')
  expect(coordinatorEdit('/project/.swarm/run/notes.md', '/project')).toContain('Register a worker')
  expect(coordinatorEdit('src/a.ts', '/project')).toContain('Register a worker')
  expect(coordinatorEdit('/project/src/../../project/a.ts', '/project')).toContain('Register a worker')
  expect(coordinatorEdit('/project/../tmp/brief.txt', '/project')).toBeUndefined()
  expect(coordinatorEdit('/tmp/brief.txt', '/project')).toBeUndefined()
  expect(coordinatorEdit('/project-other/a.ts', '/project')).toBeUndefined()
  expect(coordinatorEdit('', '/project')).toContain('could not resolve')
  expect(coordinatorEdit('$HOME/a.ts', '/project')).toContain('could not resolve')
})

test('coordinatorBashWrite refuses writes inside the checkout and allows paths outside it', () => {
  expect(coordinatorBashWrite('/project/src/a.ts', '/project')).toContain('Register a worker')
  expect(coordinatorBashWrite('/project/src/../../project/a.ts', '/project')).toContain('Register a worker')
  expect(coordinatorBashWrite('/project/.swarm/run/notes.md', '/project')).toContain('Register a worker')
  expect(coordinatorBashWrite('/project', '/project')).toContain('Register a worker')
  // A cache name is no permission on its own: the caller asks Git whether the folder tracks a file at all.
  expect(coordinatorBashWrite('/project/node_modules/pkg/a.js', '/project')).toContain('Register a worker')
  expect(coordinatorBashWrite('/project/.swarm/build/members.json', '/project')).toContain('Register a worker')
  expect(coordinatorBashWrite('/project/src/dist/a.js', '/project')).toContain('Register a worker')
  expect(coordinatorBashWrite('/tmp/brief.txt', '/project')).toBeUndefined()
  expect(coordinatorBashWrite('/project-other/a.ts', '/project')).toBeUndefined()
  // What cannot be resolved is refused, never taken as outside.
  expect(coordinatorBashWrite('', '/project')).toContain('could not resolve')
  expect(coordinatorBashWrite('src/a.ts', '/project')).toContain('could not resolve')
  expect(coordinatorBashWrite('/project/a.ts', '')).toContain('could not tell')
})

test('cacheFolderOf names the cache folder a write lies in, and never one a run owns', () => {
  expect(['dist below src', cacheFolderOf('/project/src/dist/a.js', '/project')]).toEqual(['dist below src', '/project/src/dist'])
  expect(['the folder itself', cacheFolderOf('/project/node_modules', '/project')]).toEqual(['the folder itself', '/project/node_modules'])
  expect(['a checkout at /', cacheFolderOf('/dist/a.js', '/')]).toEqual(['a checkout at /', '/dist'])
  expect(['no cache name', cacheFolderOf('/project/src/a.ts', '/project')]).toEqual(['no cache name', undefined])
  // A run's own folder is no build output, whatever a folder inside it is called.
  expect(['under .swarm', cacheFolderOf('/project/.swarm/build/members.json', '/project')]).toEqual(['under .swarm', undefined])
  expect(['a run folder named build', cacheFolderOf('/project/.swarm/runs/build/x.json', '/project')]).toEqual(['a run folder named build', undefined])
  expect(['outside the checkout', cacheFolderOf('/tmp/x/dist/a.js', '/project')]).toEqual(['outside the checkout', undefined])
  expect(['the checkout itself', cacheFolderOf('/project', '/project')]).toEqual(['the checkout itself', undefined])
})

test('runsInlineProgram reads the interpreters whose program names files the command line cannot show', () => {
  for (const command of [`python3 -c 'open("src/a.ts", "w")'`, 'python3 -B -c x', 'python3.11 -c x', 'node -e x', 'node --eval=x',
    'perl -e x', 'ruby -e x', 'php -r x', "bash -c \"python3 -c 'x'\"", 'deno eval x', 'bun -e x', 'osascript -e x']) {
    expect([command, runsInlineProgram(command)]).toEqual([command, true])
  }
  // A program read from the interpreter's input is in no file either, whatever feeds it.
  for (const command of [`python3 <<'EOF'\nopen("src/a.ts", "w")\nEOF`, `python3 - <<'EOF'\nx\nEOF`, `python3 -B - /project <<'EOF'\nx\nEOF`, 'cat x.py | python3', 'cat x.py | python3 -u -',
    'python3 < x.py', "python3 <<< 'x'", 'python3 /dev/stdin < x.py', 'cat x.js | node', 'cat x.js | bun run -', 'python3 -- - < x.py', "cat x.py | bash -c 'python3'"]) {
    expect([command, runsInlineProgram(command)]).toEqual([command, true])
  }
  // An option's value is no script: \`-c\` is still read past it, whatever the interpreter calls the option.
  for (const command of [`python3 -W ignore -c 'open("src/a.ts", "w").write("x")'`, 'python3 -X dev -c x', 'python3 -W ignore -X dev -c x',
    'python3 --check-hash-based-pycs always -c x', 'node -r ./setup.js -e x', 'node --require ./setup.js --eval x', 'ruby -I lib -e x']) {
    expect([command, runsInlineProgram(command)]).toEqual([command, true])
  }
  for (const command of ['python3 tests/check.py', 'python3 -m unittest tests.test_board', 'python3 script.py -c x', 'python3 --version',
    'python3 -W ignore script.py -c x', 'node -r ./setup.js script.js -e x', 'python3 -- -c x', 'bun test', 'ls -la', 'echo python3 -c x',
    `python3 script.py <<'EOF'\nx\nEOF`, 'cat a.json | python3 -m json.tool', 'cat a | node script.js -', 'python3 script.py < a', 'node --test', 'python3 -V', 'bun run build', 'cat a | jq .']) {
    expect([command, runsInlineProgram(command)]).toEqual([command, false])
  }
})

test('runsCommit reads the git commands that make a commit, and the ones that make none', () => {
  for (const command of ['git commit -m x', 'git add a.ts && git commit -m x', 'git -c core.editor=vi commit -m x', 'git merge b',
    'git cherry-pick abc', 'git -C /project pull', 'git-commit -m x', 'git merge --no-commit b']) {
    expect([command, runsCommit(command)]).toEqual([command, true])
  }
  for (const command of ['git status', 'git log --oneline --grep=merge', 'git diff', 'git add a.ts', "echo 'git commit -m x'",
    'python3 -c x']) {
    expect([command, runsCommit(command)]).toEqual([command, false])
  }
})

test('a shell option word with its value attached does not hide the script after it', () => {
  // zsh and ksh read `-opipefail` as one option; bash reads the letters on and takes the next word (`-oe pipefail`).
  for (const command of ["zsh -opipefail -c 'SCRIPT'", "zsh +opipefail -c 'SCRIPT'", "ksh -opipefail -c 'SCRIPT'", "zsh -oerrexit -oextendedglob -c 'SCRIPT'", "zsh -O -c 'SCRIPT'", "zsh --emulate sh -c 'SCRIPT'"]) {
    expect([command, runsBoardApprove(command.replace('SCRIPT', 'python3 /p/board.py /r approve accept'))]).toEqual([command, true])
    expect([command, bashWriteTargets(command.replace('SCRIPT', 'rm a'), '/project').targets]).toEqual([command, ['/project/a']])
  }
  expect(shellLaunch(['-oe', 'pipefail', '-c', 'x'], 'bash').code).toBe('x')
  expect(shellLaunch(['-co', 'pipefail', 'x'], 'bash').code).toBe('x')
  expect(shellLaunch(['--emulate', 'sh', '-c', 'x'], 'zsh').code).toBe('x')
  // Neither the name's own letters nor zsh's `-O`, which takes no value, are read as an option that takes the script.
  for (const option of ['-onoclobber', '-O']) expect([option, shellLaunch([option, 'run.sh'], 'zsh').file]).toEqual([option, 'run.sh'])
  expect(shellLaunch(['-o', 'pipefail', 'run.sh', '-c', 'x'], 'zsh')).toEqual({ file: 'run.sh', operands: ['run.sh', '-c', 'x'], stdin: false })
})

test('an inline program that imports the board or the verifier by module name runs it', () => {
  for (const program of ['import board; board.main()', 'import os, board', 'import board.commands as c', 'from board import main', 'from scripts import board', '__import__("board")', 'from importlib import import_module as i, import_module; import_module("board")', 'import runpy; runpy.run_module("board")']) {
    for (const command of [`python3 -c '${program}'`, `python3 <<'EOF'\n${program}\nEOF`]) {
      expect([command, actsAsAnother(command, 'w1', { last_read_seq: 0 }, '/r')]).toEqual([command, expect.stringContaining('typed plainly')])
    }
  }
  expect(runsBoardApprove(`python3 -c 'import board; board.main(["x", "/r", "approve", "accept"])'`)).toBe(true)
  expect(runsVerifyChecks(`python3 -c 'import verify; verify.main(["/r", "/p", "checks"])'`)).toBe(true)
  for (const program of ['import chessboard', 'print("board")', 'd["board"] = 1', 'import board_x', 'import dashboard.board_view']) {
    const command = `python3 -c '${program}'`
    expect([command, runsVerifyChecks(command)]).toEqual([command, false])
    expect([command, actsAsAnother(command, 'w1', { last_read_seq: 0 }, '/r')]).toEqual([command, undefined])
  }
})

test('the pager man is given is a command it runs', async () => {
  const $ = mockGuardEngine()
  for (const command of ["man -P 'SCRIPT' ls", "man -P'SCRIPT' ls", "man -aP 'SCRIPT' ls", "man --pager='SCRIPT' ls", "man --pager 'SCRIPT' ls", "MANPAGER='SCRIPT' man ls", "env PAGER='SCRIPT' man ls"]) {
    const given = (script: string): string => command.replace('SCRIPT', script)
    expect([command, runsBoardApprove(given('python3 /p/board.py /r approve accept'))]).toEqual([command, true])
    expect([command, bashWriteTargets(given('rm a'), '/project').targets]).toEqual([command, ['/project/a']])
    expect([command, await commitsInSharedCheckout($, given('git commit -m x'), '/project')]).toEqual([command, true])
  }
  // a pager set apart from the man that runs it is spelled in none of man's words: the line is unread
  for (const command of ["export MANPAGER='rm a'; man ls", "PAGER='rm a'; export PAGER; man ls"]) {
    expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
  }
  for (const command of ['man ls', 'man -P less ls', 'man -k commit', 'man git-commit']) {
    expect([command, bashWriteTargets(command, '/project').targets, await commitsInSharedCheckout($, command, '/project')]).toEqual([command, [], false])
  }
})

test('a script nested deeper than the readers go is unread, never passed over', async () => {
  const nested = (depth: number, script: string): string => {
    let command = script
    for (let k = 0; k < depth; k++) command = `bash -c '${command.replaceAll("'", `'\\''`)}'`
    return command
  }
  for (const depth of [1, 6, 7, 8, 9]) {
    expect([depth, runsBoardApprove(nested(depth, 'python3 /p/board.py /r approve accept'))]).toEqual([depth, true])
    const { targets, unreadable } = bashWriteTargets(nested(depth, 'rm a'), '/project')
    expect([depth, unreadable || targets.includes('/project/a')]).toEqual([depth, true])
  }
  expect(await commitsInSharedCheckout(mockGuardEngine(), nested(10, 'git "com"mit -m x'), '/project')).toBe(true)
  expect(scriptsRun(nested(7, 'ls'))).not.toContain(UNREAD)
  expect(scriptsRun(nested(8, 'ls'))).toContain(UNREAD)
})

test('an init in any script the line runs, or behind a wrapper, is one', () => {
  for (const command of ['echo $(python3 /p/board.py /r init)', "bash -c 'python3 /p/board.py /r init x'", 'eval "python3 /p/board.py /r init x"', "bash <<'EOF'\npython3 /p/board.py /r init x\nEOF",
    'echo $(date); S=/p/board.py; echo $(python3 $S /r init x)', 'echo $(python3 /p/board.py /r "init" x)']) expect([command, hiddenInit(command)]).toEqual([command, true])
  expect(submitsInit('nice python3 /p/board.py /r init x')).toBe(true)
  for (const command of ["cat <<'EOF'\npython3 /p/board.py /r init x\nEOF", 'python3 /p/board.py /r post a "init x"', "echo 'board.py /r init x'"]) {
    expect([command, hiddenInit(command) || submitsInit(command)]).toEqual([command, false])
  }
})

test('a board call in a subshell keeps its last word clean of the bracket', () => {
  expect(boardCalls('(python3 /p/board.py /r read w1)').map(call => [call.action, call.subarg])).toEqual([['read', 'w1']])
  expect(actsAsAnother('(python3 /p/board.py /r read w1)', 'w1', { last_read_seq: 0 }, '/r')).toBeUndefined()
  expect(actsAsAnother('(python3 /p/board.py /r read w2)', 'w1', { last_read_seq: 0 }, '/r')).toBeDefined()
})

test('an escaped or quoted `>` is a word, and `$$` opens no quote', () => {
  // bash: `rm $'>' b` removes both files, and `$$'a\'` is the shell's number, then the text `a\`.
  expect(withoutRedirects(shellWords("$'>out' b")).words).toHaveLength(2)
  expect(bashWriteTargets("rm $'>' b", '/project').targets).toContain('/project/b')
  for (const command of ["echo $$'\\'; rm a; echo '", "echo $$'a\\'; git commit -m x #'"]) {
    expect([command, bashWriteTargets(command, '/project').unreadable, runsCommit(command)]).toEqual([command, true, true])
  }
  expect(bashWriteTargets("echo $$'a'", '/project').unreadable).toBe(false)
})

test('a quoted `true` before `||` never fails either', () => {
  for (const first of ['true', "'true'", '"true"', 'tr\\ue']) {
    const command = `${first} || python3 /p/board.py /r post a hi`
    expect([command, turnCalls(command).length]).toEqual([command, 0])
  }
})

test('sudo, xcrun and coproc hand on the command after them', () => {
  for (const wrapper of ['sudo -R /tmp', 'sudo --chroot /tmp', 'sudo --chroot=/tmp', 'xcrun -sdk macosx', 'xcrun -toolchain X', 'coproc']) {
    expect([wrapper, bashWriteTargets(`${wrapper} rm -rf a`, '/project').targets]).toEqual([wrapper, ['/project/a']])
    expect([wrapper, runsBoardApprove(`${wrapper} python3 /p/board.py /r approve accept`)]).toEqual([wrapper, true])
    expect([wrapper, runsCommit(`${wrapper} git commit -m x`)]).toEqual([wrapper, true])
  }
  for (const command of ['coproc { rm a; }', 'coproc JOB { rm a; }', 'coproc JOB (rm a)']) expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, ['/project/a']])
})

test('a `$PWD` that anything on the line may set names no folder', () => {
  const show = 'python3 /p/board.py "$PWD/.swarm/run-1" show'
  const refusal = (first: string): string | undefined => actsAsAnother(`${first}; ${show}`, 'w1', { last_read_seq: 0 }, '/project/.swarm/run-1', '/project')
  for (const first of ['read PWD <<< /x', 'eval "PWD=/x"', 'export "PWD=/x"', 'printf -v PWD /x', "P'W'D=/x", 'read -r a PWD <<< "a /x"', 'PWD=/x', 'unset PWD', ': ${PWD:=/x}', 'PWD+=/x']) {
    expect([first, refusal(first)]).toEqual([first, expect.stringContaining('$PWD')])
  }
  for (const first of ['ls', 'echo "$PWD"', 'A=$PWD', '[ -d "$PWD" ]', 'cd /project']) expect([first, refusal(first)]).toEqual([first, undefined])
})

test('a `started` whose operand cannot be read may name the coordinator', () => {
  expect(actsAsAnother('python3 /p/board.py /r started $N id exp', 'w1', { last_read_seq: 0 }, '/r')).toBeDefined()
  for (const [command, isRole] of [['started $N id exp', true], ['started coordinator id exp', true], ['started w1 id exp', false], ['restarted', false]] as const) {
    expect([command, runsRoleChange(`python3 /p/board.py /r ${command}`)]).toEqual([command, isRole])
  }
})

test('a `--` after a plain verify action is that action\'s own', () => {
  for (const [rest, isChecks] of [['/r /p test -- cand v', false], ['/r /p test cand v --', false], ['/r /p commit cand -m msg --', false],
    ['-- /r /p checks cand', true], ['/r -- /p checks cand', true], ['/r /p -- checks cand', true], ['/r /p checks -- cand', true], ['/r /p $A -- cand', true]] as const) {
    expect([rest, runsVerifyChecks(`python3 /p/verify.py ${rest}`)]).toEqual([rest, isChecks])
  }
})

test('a capped member\'s git words may hold a quoted bracket or glob, and nothing the shell still expands', () => {
  for (const words of ['"fix (parser)"', "'fix [a] {b} `x` $y'", '"a*b?"']) expect([words, capAllows(`git commit -m ${words}`, 'w', '/r')]).toEqual([words, true])
  for (const words of ['"fix $x"', 'fix*', '*(e:x:)', '{--output=x,}', '"a"*', '"`x`"', '--outp=x', '--"output"=x', '--ext-d', '"$(x)"', "$'\\x2a'*"]) {
    expect([words, capAllows(`git diff ${words}`, 'w', '/r')]).toEqual([words, false])
  }
})

test('runsCommit and runsInlineProgram read the scripts a line runs and the texts it makes', () => {
  for (const command of ["bash -c 'git commit -m x'", 'eval "git commit -m x"', "bash /dev/fd/0 <<< 'git commit -m x'", "zsh -opipefail -c 'git merge b'"]) expect([command, runsCommit(command)]).toEqual([command, true])
  for (const command of ["bash -c 'git status'", "bash -c \"echo 'git commit'\""]) expect([command, runsCommit(command)]).toEqual([command, false])
  for (const command of ["python3 <(echo 'x')", 'python3 /dev/fd/3 3< <(echo x)', 'node <(echo x)', 'python3 -- <(echo x)', 'python3 /proc/self/fd/0 < x.py']) expect([command, runsInlineProgram(command)]).toEqual([command, true])
  for (const command of ['python3 x.py <(echo a)', 'diff <(ls a) <(ls b)', 'python3 x.py /dev/fd/3 3< a']) expect([command, runsInlineProgram(command)]).toEqual([command, false])
})

test('mayWriteBash reads a command that may write as the fallback must', () => {
  for (const command of ['echo x > src/a.ts', 'tee out.txt', 'git add src/a.ts', 'rm -rf build', 'sort -o out.txt in.txt',
    `python3 -c 'open("a", "w")'`, 'find . -delete',
    // A path before the name is the same command, and the fallback reads it as one.
    '/bin/rm /project/src/a.ts', 'echo x | /usr/bin/tee /project/src/a.ts', './node_modules/.bin/rm -rf src']) {
    expect([command, mayWriteBash(command)]).toEqual([command, true])
  }
  for (const command of ['ls', 'git status', 'git diff --stat', 'pytest -q', 'cat a.txt']) {
    // git is read as a writer whoever runs it: the fallback has no reader to tell `git status` from `git commit`.
    expect([command, mayWriteBash(command)]).toEqual([command, command.startsWith('git ')])
  }
})

test('formatToolCounts sorts largest bytes first and caps at 12 entries', () => {
  const counts = new Map<string, [number, number]>([
    ['Bash', [1, 900]],
    ['Read', [3, 41200]],
  ])
  expect(formatToolCounts(counts)).toBe('tools=Read:3:41200,Bash:1:900')
  const many = new Map<string, [number, number]>()
  for (let i = 1; i <= 15; i++) many.set(`Tool${i}`, [i, i * 100])
  const formatted = formatToolCounts(many)
  const parts = formatted.replace(/^tools=/, '').split(',')
  expect(parts.length).toBe(12)
  expect(parts[0]).toBe('Tool15:15:1500')
  expect(parts[11]).toBe('Tool4:4:400')
})

test('a milestone compaction keeps the record and does not tell the coordinator to read the skill again', () => {
  const text = milestoneCompact('{"milestone":"2"}', '/run/handovers/a-1.json', '2', '1')
  expect(text).toContain('Keep the handover record at /run/handovers/a-1.json verbatim:')
  expect(text).toContain('{"milestone":"2"}')
  expect(text).toContain('read the board, then the record at /run/handovers/a-1.json')
  expect(text).not.toContain('SKILL.md')
})

test('bashWriteTargets extracts repository writes and ignores caches, /tmp, $TMPDIR, and board calls', () => {
  expect(writesOf('pytest -q && npm test', '/project')).toEqual({ targets: [], unreadable: false })
  expect(writesOf('echo hi > /tmp/out.txt; echo x > $TMPDIR/a.log; mkdir -p .pytest_cache/x', '/project', '/tmp/T')).toEqual({ targets: ['/tmp/out.txt', '/tmp/T/a.log', '/project/.pytest_cache/x'], unreadable: false })
  expect(writesOf('python3 /p/board.py /project/.swarm/r post w --no-ask', '/project')).toEqual({ targets: [], unreadable: false })
  expect(writesOf('echo x > src/other.ts', '/project')).toEqual({ targets: ['/project/src/other.ts'], unreadable: false })
  expect(writesOf('cd src && tee -a other.ts < /dev/null', '/project')).toEqual({ targets: ['/project/src/other.ts'], unreadable: false })
  expect(writesOf('cp /tmp/a.txt src/b.ts', '/project')).toEqual({ targets: ['/project/src/b.ts', '/project/src/b.ts/a.txt'], unreadable: false })
  expect(writesOf('sed -i "" "s/a/b/" src/c.ts', '/project')).toEqual({ targets: ['/project/src/c.ts'], unreadable: false })
  expect(writesOf('echo x > $UNKNOWN/file.ts', '/project')).toEqual({ targets: [], unreadable: true, hiddenWrite: true })
  expect(writesOf('echo x>src/other.ts', '/project')).toEqual({ targets: ['/project/src/other.ts'], unreadable: false })
  expect(writesOf("echo x > .s'warm'/r/members.json", '/project')).toEqual({ targets: ['/project/.swarm/r/members.json'], unreadable: false })
  expect(writesOf('mv src/bob/b.ts src/alice/b.ts', '/project')).toEqual({
    targets: ['/project/src/bob/b.ts', '/project/src/alice/b.ts', '/project/src/alice/b.ts/b.ts'], unreadable: false,
    trees: ['/project/src/bob/b.ts', '/project/src/alice/b.ts', '/project/src/alice/b.ts/b.ts'],
  })
  expect(writesOf('chmod 755 src/owned.ts', '/project')).toEqual({ targets: ['/project/src/owned.ts'], unreadable: false })
  expect(writesOf('cd /tmp/missing || echo x > src/other.ts', '/project')).toEqual({ targets: ['/project/src/other.ts', '/tmp/missing/src/other.ts'], unreadable: false })
  expect(writesOf('echo x > allowed/link/../file.ts', '/project')).toEqual({ targets: ['/project/allowed/link/../file.ts'], unreadable: false })
  expect(isCachePath('.pytest_cache/v/cache')).toBe(true)
  expect(isCachePath('src/a.ts')).toBe(false)
})

// Each command run in /p, and the paths it writes; SETTINGS for the person's own, which no path names; UNREAD for one that cannot be named.
const SETTINGS = 'settings'
const UNREAD_TARGET = 'unread'
const TOOL_WRITES: readonly (readonly [command: string, ...writes: string[]])[] = [
  ['git config --global user.name x', SETTINGS], ['git config --global core.hooksPath /tmp/hooks', SETTINGS], ['git config --global --unset user.name', SETTINGS],
  ['git config set --global user.name x', SETTINGS], ['git config --file /home/me/.gitconfig user.name x', '/home/me/.gitconfig'], ['git config -f a.cfg user.name x', '/p/a.cfg'],
  ['git config core.hooksPath /tmp/hooks', '/p/.git/config'], ['git config --local core.hooksPath /tmp/hooks', '/p/.git/config'], ['git config --unset core.hooksPath', '/p/.git/config'],
  ['git config -e', '/p/.git/config'], ['git config --worktree a.b c', '/p/.git/config.worktree'], ['git -C /tmp/r config user.name x', '/tmp/r/.git/config'],
  ['git -C sub -C deep config a.b c', '/p/sub/deep/.git/config'], ['git --git-dir=/r/.git config a.b c', '/r/.git/config'], ['git config --system a.b c', SETTINGS], ['git config --system core.hooksPath /tmp/hooks', SETTINGS],
  ["bash -c 'git config --global a.b c'", SETTINGS], ['find . -exec git config --global a.b c \\;', SETTINGS, '/p/.'],
  ['git config --get user.name'], ['git config user.name'], ['git config --global --list'], ['git config -l'], ['git config get user.name'], ['git config --global --get-regexp a b'], ['git status'],
  ['git clone /tmp/repo /home/me/.ssh', '/home/me/.ssh'], ['git clone --depth 1 https://h/o/lib.git', '/p/lib'], ['git clone git@h:o/lib.git/', '/p/lib'], ['git clone --bare https://h/o/lib', '/p/lib.git'],
  ['git init /home/me/.ssh', '/home/me/.ssh/.git'], ['git init -b main', '/p/./.git'], ['git init --bare /tmp/r', '/tmp/r'], ['git worktree add -b x /home/me/.ssh HEAD', '/home/me/.ssh'], ['git worktree list'],
  ['npm config set registry http://x', SETTINGS], ['npm set registry http://x', SETTINGS], ['npm --prefix a c delete x', SETTINGS], ['yarn config set a b', SETTINGS], ['pnpm config set a b', SETTINGS],
  ['pip config set a.b c', SETTINGS], ['python3 -m pip config unset a.b', SETTINGS], ['gh config set editor vi', SETTINGS], ['npm config set a b --location=project', '/p/.npmrc'],
  ['npm config get registry'], ['npm config list'], ['npm test'], ['npm run config'], ['gh pr view 1'], ['pip install x'], ['pip3.12 install --target /home/me/.ssh x', '/home/me/.ssh'], ['python3 -m pip install -t lib x', '/p/lib'], ['python3 -m pytest -q'],
  ['curl -o /home/me/.zshrc http://x', '/home/me/.zshrc'], ['curl -fsSLo a http://x', '/p/a'], ['curl -oa http://x', '/p/a'], ['curl --output=a http://x', '/p/a'], ['curl --outp a http://x', '/p/a'],
  ['curl http://x -o a -o b', '/p/a', '/p/b'], ['curl -sSLO "http://h/d/a.tgz?t=1"', '/p/a.tgz'], ['curl --output-dir /tmp/d -O http://h/a', '/tmp/d/a'], ['curl -D h -c jar http://x', '/p/h', '/p/jar'],
  ['curl -K cfg', UNREAD_TARGET], ['curl -o "$F" http://x', UNREAD_TARGET], ['curl -O http://h/', UNREAD_TARGET], ['curl -s http://x'], ['curl -o - http://x'], ['curl -b jar -d @-O http://x'], ['curl -so /dev/null http://x'], ['curl http://x | jq .'], ['ls | xargs curl -s'],
  ['wget -O /home/me/.zshrc http://x', '/home/me/.zshrc'], ['wget -qO- http://x'], ['wget http://h/d/a.tgz', '/p/./a.tgz'], ['wget -P /tmp/d http://h/', '/tmp/d/index.html'], ['wget -r http://h/', '/p/.'], ['wget -i urls', UNREAD_TARGET], ['wget --spider http://h/a'],
  ["ssh-keygen -t ed25519 -f /home/me/.ssh/id -N ''", '/home/me/.ssh/id', '/home/me/.ssh/id.pub'], ['ssh-keygen -t rsa', SETTINGS], ['ssh-keygen -R host', SETTINGS], ['ssh-keygen -lf key.pub'], ['ssh-keygen -Y sign -f k -n git a', '/p/a.sig'],
  ['tar -xf /tmp/x.tar -C /home/me/.ssh', '/home/me/.ssh'], ['tar xzf x.tgz', '/p/.'], ['tar xfC x.tar /tmp/d', '/tmp/d'], ['tar -C a -C b -xf x', '/p/./a/b'], ['tar -xPf x', UNREAD_TARGET], ['tar -czf out.tgz src', '/p/out.tgz'], ['tar cf - src'], ['tar -tzf x.tgz'], ['tar -xOf x a'],
  ['rsync /tmp/x /home/me/.zshrc', '/home/me/.zshrc', '/home/me/.zshrc/x'], ['rsync -av --exclude y a/ /tmp/d', '/tmp/d', '/tmp/d/a'], ['rsync -a a /tmp/d --exclude y', '/tmp/d', '/tmp/d/a'], ['rsync -a a h:/d'], ['rsync -an a b'],
  ['rsync --remove-source-files a h:/d', '/p/a'], ['rsync --log-file=l a h:/d', '/p/l'],
  ['patch -o /home/me/.zshrc /tmp/x.patch', '/home/me/.zshrc'], ['patch a.ts x.patch', '/p/a.ts', '/p/a.ts.orig', '/p/a.ts.rej'], ['patch -p1 < x.patch', UNREAD_TARGET], ['patch --dry-run -p1 -i x.patch'],
  ['sort -o /home/me/.zshrc /tmp/x', '/home/me/.zshrc'], ['sort -uo a b', '/p/a'], ['sort --output=a b', '/p/a'], ['sort -k 2 b'], ['sort -to b'],
  ['split -l 1 /tmp/x /home/me/.zshrc', '/home/me/.zshrc', '/home/me/.zshrcaa'], ['split x', '/p/x', '/p/xaa'], ["split --filter='cat > a' x", UNREAD_TARGET],
  // A value another option took is no flag, nor is a word after `--`.
  ["curl -d '-O' -o /tmp/r http://h/peer.txt", '/tmp/r'], ["curl --data '-O' -o /tmp/r http://h/peer.txt", '/tmp/r'], ['curl -d x -O http://h/peer.txt', '/p/peer.txt'], ['curl --head -O http://h/peer.txt', '/p/peer.txt'],
  ['ssh-keygen -s ca -I id keys/client.pub', '/p/keys/client-cert.pub'], ['ssh-keygen -s ca -I id keys/plain', '/p/keys/plain-cert.pub'],
  ['ssh-keygen -r host -f key.pub'], ['ssh-keygen -r host'],
  ['python3 inspect.py -m pip install -t src x'], ['python3 -c pass -m pip install -t src x'], ['python3 -- inspect.py -m pip install -t src x'], ['python3 -W ignore -Bm pip install -t src x', '/p/src'], ['python3 -Ximporttime -mpip install -t src x', '/p/src'],
  ['npm run config -- set'], ['npm --silent run config set'], ['npm --prefix=a run config set'], ['npm -C a run config set'], ['pip install config set'], ['yarn workspace a config set b c', SETTINGS], ['npm --prefix a set b c', SETTINGS], ['npm -g config set a b', SETTINGS],
  ['yarn set version 4.5.3'], ['pnpm set a b', SETTINGS],
  ['crontab /tmp/c', SETTINGS], ['crontab -', SETTINGS], ['crontab -r', SETTINGS], ['crontab -l'],
]
test('bashWriteTargets reads the tools that write a file their words name, and passes what they only read', () => {
  const read = (command: string): string[] => {
    const { settings, unreadable, targets } = bashWriteTargets(command, '/p')
    return [...(settings ? [SETTINGS] : []), ...(unreadable ? [UNREAD_TARGET] : []), ...targets]
  }
  expect(TOOL_WRITES.map(([command]) => [command, ...read(command)])).toEqual(TOOL_WRITES.map(row => [...row]))
})

/** `bashWriteTargets` without `folders` and `names`, the marks its caller alone reads: they have a test of their own. */
function writesOf(...args: Parameters<typeof bashWriteTargets>): Pick<ReturnType<typeof bashWriteTargets>, 'targets' | 'unreadable' | 'trees' | 'heldInit'> {
  const { folders: _folders, names: _names, byGit: _byGit, unnamed: _unnamed, strays: _strays, ...rest } = bashWriteTargets(...args)
  return rest
}

test('bashWriteTargets marks a copy\'s destination folder and a removed name, unless the command writes them otherwise too', () => {
  const read = (command: string) => bashWriteTargets(command, '/p')
  expect(read('cp /tmp/a.ts src')).toEqual({ targets: ['/p/src', '/p/src/a.ts'], unreadable: false, folders: ['/p/src'] })
  expect(read('rm src/link')).toEqual({ targets: ['/p/src/link'], unreadable: false, names: ['/p/src/link'] })
  // Written in another way as well: neither mark is left.
  expect(read('cp /tmp/a.ts src && chmod 755 src').folders).toBeUndefined()
  expect(read('rm src/link; echo x > src/link').names).toBeUndefined()
  // A destination that is filled itself, a whole tree and a recursive removal are no folder and no name.
  expect(read('cp -T /tmp/a.ts src').folders).toBeUndefined()
  expect(read('cp -r /tmp/a src')).toEqual({ targets: ['/p/src', '/p/src/a'], unreadable: false, trees: ['/p/src', '/p/src/a'] })
  // A whole folder taken away under its own name is a tree and a name: a link there is the link alone.
  expect(read('rm -r src/link')).toEqual({ targets: ['/p/src/link'], unreadable: false, trees: ['/p/src/link'], names: ['/p/src/link'] })
  expect(read('mv src/link src/kept').names).toEqual(['/p/src/link'])
  expect(read('mv src/link src/kept; echo x > src/link').names).toBeUndefined()
  // An escaped quote stays in a double-quoted redirection word.
  expect(read('printf x > "src/a\\"b.ts"')).toEqual({ targets: ['/p/src/a"b.ts'], unreadable: false })
  // BSD sed takes the word after a bare `-i` as the backup suffix, GNU as the script: both are named.
  expect(read('sed -i .bak p src/o.ts').targets).toEqual(['/p/p', '/p/src/o.ts', '/p/src/o.ts.bak'])
  expect(read('sed -i .bak -e p src/o.ts').targets).toEqual(['/p/.bak', '/p/src/o.ts', '/p/src/o.ts.bak'])
  expect(read("sed -i '.bak/../peer.ts' p src/o.ts").targets).toContain('/p/src/o.ts.bak/../peer.ts')
  // GNU's script over two files is BSD's suffix over one: the path that reading names is checked too. One file reads one way.
  expect(read('sed -i s/a/b/ src/o.ts src/p.ts').targets).toEqual(['/p/src/o.ts', '/p/src/p.ts', '/p/src/p.tss/a/b/'])
  expect(read('sed -i s/a/b/ src/o.ts').targets).toEqual(['/p/src/o.ts'])
  // An option after a bare `-i` is BSD's suffix as well: `-e` leaves `o.ts-e`, and one with a `/` leaves the folder.
  expect(read('sed -i -e s/a/b/ src/o.ts src/p.ts').targets).toEqual(['/p/src/o.ts', '/p/src/p.ts', '/p/src/o.ts-e', '/p/src/p.ts-e'])
  expect(read('sed -i -x/../peer.ts p src/o.ts').targets).toContain('/p/src/o.ts-x/../peer.ts')
  // BSD's empty suffix and an attached one read one way only.
  expect(read("sed -i '' -e s/a/b/ src/o.ts").targets).toEqual(['/p/src/o.ts'])
  expect(read('sed -i.bak -e s/a/b/ src/o.ts').targets).toEqual(['/p/src/o.ts', '/p/src/o.ts.bak'])
  // So does GNU's long option, which BSD sed does not have: the form that writes the file alone.
  expect(read('sed --in-place -e s/a/b/ src/o.ts').targets).toEqual(['/p/src/o.ts'])
  // `checkout` without `--` cannot tell a branch from a file: every word is read as a file it rewrites.
  expect(read('git checkout src/peer.ts')).toEqual({ targets: ['/p/src/peer.ts'], unreadable: false, trees: ['/p/src/peer.ts'], byGit: true })
  expect(read('git checkout -q HEAD^ src').targets).toEqual(['/p/HEAD^', '/p/src'])
  // A word with `~` is no path the guard can name.
  expect(read('git checkout HEAD~1 src').unreadable).toBe(true)
  expect(read('git checkout main').targets).toEqual(['/p/main'])
  // A git command that takes the whole work tree names no file: unreadable. A dry run, a listing and a reset of the index write none.
  for (const command of ['git clean -fdx', 'git reset --hard', 'git reset --hard HEAD~1', 'git reset --keep HEAD', 'git stash', 'git stash pop', 'git stash push -u', 'git -c x=y stash',
    'git checkout .', 'git checkout -f', 'git checkout --force main', 'git switch -f main', 'git switch --discard-changes main'])
    expect([command, read(command).unreadable]).toEqual([command, true])
  for (const command of ['git clean -n', 'git clean --dry-run -d', 'git stash list', 'git stash show -p', 'git reset HEAD~1', 'git reset --soft HEAD~1', 'git status', 'git checkout -b topic main', 'git checkout --detach HEAD~1', 'git switch main'])
    expect([command, read(command)]).toEqual([command, { targets: [], unreadable: false }])
  expect(read('perl -i .bak -pe x src/o.ts').targets).not.toContain('/p/src/o.ts.bak')
  expect(read('find . -name x -exec rm {} src/old ;').names).toBeUndefined()
})

test('bashWriteTargets reads every redirection form and the commands that write', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  for (const command of ['echo x >& src/o.ts', 'echo x >&src/o.ts', 'echo x &> src/o.ts', 'echo x >> src/o.ts', 'echo x 2> src/o.ts',
    'echo x >| src/o.ts', '(echo x > src/o.ts)', '{ rm src/o.ts; }', 'if true; then rm src/o.ts; fi', '/bin/rm -f src/o.ts',
    "sed -i '' --expression=s/a/b/ src/o.ts", 'truncate -s 0 src/o.ts', 'touch -r /etc/hosts src/o.ts', 'dd if=/dev/zero of=src/o.ts',
    `bash -c "echo x > src/o.ts"`, `bash -c 'rm src/o.ts'`, `eval "echo x > src/o.ts"`, 'echo "$(echo x > src/o.ts)"',
    'env FOO=1 nice rm src/o.ts']) {
    expect([command, read(command)]).toEqual([command, { targets: ['/project/src/o.ts'], unreadable: false }])
  }
  expect(read('echo x 2>&1 >&2 | cat')).toEqual({ targets: [], unreadable: false })
  expect(read('echo "a > b" \\> c')).toEqual({ targets: [], unreadable: false })
  expect(read('sed -n 1p src/o.ts && grep -rn x src')).toEqual({ targets: [], unreadable: false })
  expect(read('install -d src/a src/b')).toEqual({ targets: ['/project/src/a', '/project/src/b'], unreadable: false })
  expect(read('mv -t src/dest src/a.ts')).toEqual({
    targets: ['/project/src/a.ts', '/project/src/dest', '/project/src/dest/a.ts'], unreadable: false, trees: ['/project/src/a.ts', '/project/src/dest/a.ts'],
  })
  expect(read('find src/gen -name "*.ts" -delete')).toEqual({ targets: ['/project/src/gen'], unreadable: false, trees: ['/project/src/gen'] })
  expect(read('find src -name x -exec rm {} +').targets).toContain('/project/src')
  expect(read('find src -name x -exec grep y {} +')).toEqual({ targets: [], unreadable: false })
  const files = ['/project/src/a.ts', '/project/src/b.ts']
  expect(read('git checkout HEAD -- src/a.ts src/b.ts')).toEqual({ targets: files, unreadable: false, trees: files })
  expect(read('git restore --staged src/a.ts && git rm -q src/b.ts')).toEqual({ targets: files, unreadable: false, trees: files })
  expect(read('git -c core.pager=cat mv src/a.ts src/b.ts')).toEqual({ targets: files, unreadable: false, trees: files })
  // Only a git command that writes marks the targets as Git's, which has the hooks read the session's Git variables.
  expect(['git rm', bashWriteTargets('git rm src/a.ts', '/project').byGit]).toEqual(['git rm', true])
  expect(['rm', bashWriteTargets('rm src/a.ts', '/project').byGit]).toEqual(['rm', undefined])
  expect(['git status', bashWriteTargets('git status > out', '/project').byGit]).toEqual(['git status', undefined])
  expect(read('git checkout -b topic && git status && git log -- src/a.ts')).toEqual({ targets: [], unreadable: false })
  expect(read('git -C /elsewhere checkout -- src/a.ts')).toEqual({ targets: [], unreadable: true, hiddenWrite: true })
  expect(read('echo x > "$TMPDIR/a" && mkdir -p ${TMPDIR}/b')).toEqual({ targets: ['/tmp/T/a', '/tmp/T/b'], unreadable: false })
  expect(read('echo x > $TMPDIR/../a').unreadable).toBe(true)
  // Only `$TMPDIR` and `${TMPDIR}` stand for the temporary folder: `${TMPDIR/pat/repl}` and the like expand to anything.
  expect(read('echo x > "$TMPDIR/out.log" && echo y > ${TMPDIR}/x')).toEqual({ targets: ['/tmp/T/out.log', '/tmp/T/x'], unreadable: false })
  for (const command of ['echo x > "${TMPDIR/#*//project}/src/other.ts"', 'echo x > ${TMPDIR/#*//project}/src/other.ts', 'echo x > "${TMPDIR:-x}/a"', 'echo x > $TMPDIRX/a', 'echo x > "$TMPDIRX/a"']) {
    expect([command, read(command).unreadable]).toEqual([command, true])
  }
  expect(read('echo x > src/$TMPDIR/a').unreadable).toBe(true)
  expect(read(`perl -pi -e 's/a/b/' src/o.ts`)).toEqual({ targets: ['/project/src/o.ts'], unreadable: false })
  // An in-place suffix writes a backup beside the file; a `*` in it stands for the file's name.
  expect(read('sed -i.bak s/a/b/ src/o.ts')).toEqual({ targets: ['/project/src/o.ts', '/project/src/o.ts.bak'], unreadable: false })
  expect(read('sed --in-place=.orig s/a/b/ src/o.ts').targets).toEqual(['/project/src/o.ts', '/project/src/o.ts.orig'])
  expect(read(`perl -i'old/*' -pe s/a/b/ src/o.ts`).targets).toEqual(['/project/src/o.ts', '/project/old/o.ts', '/project/src/old/o.ts', '/project/old/src/o.ts'])
  // An `i` inside another option's value names no backup.
  expect(read('perl -Mstrict -pi -e x src/o.ts').targets).toEqual(['/project/src/o.ts'])
  expect(read("sed -i '' -fscript.sed src/o.ts").targets).toEqual(['/project/src/o.ts'])
  // Inside double quotes a backslash escapes only `$`, a backquote, `"`, `\` and a newline; before anything else it stays.
  expect(read('echo x > "src/a\\b.ts"').targets).toEqual(['/project/src/a\\b.ts'])
  expect(read('echo x > "src/a\\\\b.ts"').targets).toEqual(['/project/src/a\\b.ts'])
  expect(read('echo x > "src/a\\\nb.ts"').targets).toEqual(['/project/src/ab.ts'])
  // `$TMPDIR` is read across the quote that closes it.
  expect(read('echo x > "$TMPDIR"/out.log')).toEqual({ targets: ['/tmp/T/out.log'], unreadable: false })
  expect(read('echo x > "$TMPDIRX"/a').unreadable).toBe(true)
  // install's option values are no files; BSD's `-M` metalog is one it writes.
  expect(read('install -d -m 755 src/dir')).toEqual({ targets: ['/project/src/dir'], unreadable: false })
  expect(read('install -o me -g staff --mode=644 a src/dest').targets).toEqual(['/project/src/dest', '/project/src/dest/a'])
  expect(read('install -M src/log a src/dest').targets).toEqual(['/project/src/dest', '/project/src/dest/a', '/project/src/log'])
  // `git restore --source` names the tree it reads from, never a file it writes.
  expect(read('git restore --source HEAD src/a.ts && git restore -s HEAD~1 src/b.ts')).toEqual({ targets: files, unreadable: false, trees: files })
  // Pathspec magic or a pathspec file names paths the words do not.
  for (const command of ["git rm ':(top)src/a.ts'", 'git restore :/src/a.ts', "git checkout -- ':!src/a.ts'", 'git rm --pathspec-from-file=list']) {
    expect([command, read(command).unreadable]).toEqual([command, true])
  }
  expect(read('chown -R me:staff src/o.ts')).toEqual({ targets: ['/project/src/o.ts'], unreadable: false, trees: ['/project/src/o.ts'] })
  // A mode that starts with "-" is the mode, not an option: the file after it is still written.
  expect(read('chmod -x f')).toEqual({ targets: ['/project/f'], unreadable: false })
  expect(read('chmod -R 755 d')).toEqual({ targets: ['/project/d'], unreadable: false, trees: ['/project/d'] })
  expect(read('chmod -R -x dir')).toEqual({ targets: ['/project/dir'], unreadable: false, trees: ['/project/dir'] })
  expect(read('chmod -rwx f g')).toEqual({ targets: ['/project/f', '/project/g'], unreadable: false })
  expect(read('chmod --reference=a b')).toEqual({ targets: ['/project/b'], unreadable: false })
  expect(read('chmod -- -x f')).toEqual({ targets: ['/project/f'], unreadable: false })
  expect(read('cp -t src/dest a b')).toEqual({ targets: ['/project/src/dest', '/project/src/dest/a', '/project/src/dest/b'], unreadable: false })
  // A destination may be a folder: each source is named where it lands there, and a folder tree where the command takes trees.
  expect(read('cp a b src/dest/')).toEqual({ targets: ['/project/src/dest/', '/project/src/dest/a', '/project/src/dest/b'], unreadable: false })
  // One folder copied may become the destination itself (`-T`, or no destination yet): the destination is a tree too.
  expect(read('cp -r a src/dest')).toEqual({ targets: ['/project/src/dest', '/project/src/dest/a'], unreadable: false, trees: ['/project/src/dest', '/project/src/dest/a'] })
  expect(read('rm -rf src/dest')).toEqual({ targets: ['/project/src/dest'], unreadable: false, trees: ['/project/src/dest'] })
  expect(read('rm src/dest')).toEqual({ targets: ['/project/src/dest'], unreadable: false })
  expect(read('install a src/dest').targets).toEqual(['/project/src/dest', '/project/src/dest/a'])
  // A link is a way to write what it points to: its target is named, from the shell's folder and from the link's.
  expect(read('ln -s x src/dest')).toEqual({ targets: ['/project/x', '/project/src/dest/x', '/project/src/dest/../x', '/project/src/dest'], unreadable: false, trees: ['/project/x', '/project/src/dest/x', '/project/src/dest/../x'] })
  expect(read('ln -s /project/.swarm/r /tmp/l').trees).toEqual(['/project/.swarm/r'])
  // What `find -exec` runs names places of its own beside the files found.
  expect(read('find /tmp/x -name "*.ts" -exec cp {} src/peer/ ;').trees).toEqual(['/tmp/x', '/project/src/peer/'])
  expect(read('find src -exec grep -l x {} +')).toEqual({ targets: [], unreadable: false })
  expect(read('mkdir -p src/dest')).toEqual({ targets: ['/project/src/dest'], unreadable: false })
  expect(read('cp src/*.ts src/dest').unreadable).toBe(true)
  expect(read('cp $F src/dest').unreadable).toBe(true)
  for (const command of ['ls | xargs rm', 'rm -f src/*.orig', 'touch ~/x', 'export TMPDIR=/project/src; echo x > $TMPDIR/a']) {
    expect([command, read(command).unreadable]).toEqual([command, true])
  }
})

test('bashWriteTargets: a name the command itself sets to a path under $TMPDIR is that path, and nothing else is', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  // Seen live: the leader's `f="$TMPDIR/pr.md" && … > "$f"` was refused, and it wrote the file by other means.
  for (const [command, target] of [
    ['f="$TMPDIR/pr.md" && gh pr view 1 > "$f" && gh pr edit 1 --body-file "$f"', '/tmp/T/pr.md'],
    ['f="$TMPDIR/a"; sleep 1 & wait; for i in "$x" b; do echo $i > "$f"; done', '/tmp/T/a'],
    ['d=${TMPDIR}/x; echo a > ${d}/b.md', '/tmp/T/x/b.md'], ['S=$TMPDIR; echo a >> "$S"/b', '/tmp/T/b'], ['f="$TMPDIR/a" && echo x > "$f.md"', '/tmp/T/a.md'],
    ['f="$TMPDIR/a" &&\n  cat > "$f" <<EOF\nx\nEOF\necho done', '/tmp/T/a'],
  ] as const) expect([command, read(command)]).toEqual([command, { targets: [target], unreadable: false }])
  // The variable moved, the name set again, or a path no reader follows.
  for (const command of [
    'read TMPDIR <<< /project/src; echo x > $TMPDIR/a', 'for TMPDIR in /project/src; do echo x > $TMPDIR/a; done', 'unset TMPDIR; echo x > $TMPDIR/project/src/a',
    'printf -v TMPDIR /project/src; echo x > "$TMPDIR/a"', 'TMPDIR+=/../../project; echo x > "$TMPDIR/a"', ': ${TMPDIR::=/project/src}; echo x > $TMPDIR/a',
    'f=$TMPDIR/a; f=/project/src/a; echo x > $f', 'f=$TMPDIR/a; read f <<< /project/src/a; echo x > $f', 'f=$TMPDIR/a; : ${f::=/project/src/a}; echo x > $f',
    'f=$TMPDIR/a; f[g[0]]=src/out; echo x > "$f"', 'f=$TMPDIR/a; : ${f[$i]:=x}; echo x > $f', 'f=$TMPDIR/a; printf -vf /project/src/a; echo x > $f', 'f=$TMPDIR/a; eval "f=/project/src/a"; echo x > $f',
    'f=$TMPDIR/a; for f in /project/src/a; do echo x > $f; done', 'true || f=$TMPDIR/a; echo x > $f', 'f=$TMPDIR/a | true; echo x > $f', 'f=$TMPDIR/a & echo x > $f',
    'f=$TMPDIR/../project/src/a; echo x > $f', 'f=$TMPDIRX/a; echo x > $f', 'f=/project/src/a; echo x > $f', "f='$TMPDIR/a'; echo x > $f",
    'f=$TMPDIR/a; echo x > src/$f', 'f=$TMPDIR/a; echo x > $fx', 'f=$TMPDIR/a; echo x > $f:h', "f=$TMPDIR/a; echo x > '$f'/b", 'path=$TMPDIR/a; echo x > $path',
    'f=$TMPDIR/a; bash -c \'echo x > "$f"\'',
    // A line after the one that sets it: bash runs it with the old value when the name is read-only.
    ...['f=$TMPDIR/a\necho x > $f', 'f=$TMPDIR/a;\necho x > $f', 'f=$TMPDIR/a && true\necho x > $f', 'f=$TMPDIR/a; true;  \n\necho x > $f', 'f=$TMPDIR/a # note\necho x > $f'],
    // A name held in another variable, for each builtin that sets one, its option's value attached or not.
    ...['wait -n -p "$g"', 'wait -np"$g"', 'read -a"$g"', 'printf -v"$g" x', 'vared "$g"', 'integer "$g"', 'zstat -A "$g" x'].map(sets => `f="$TMPDIR/a"; g=f; sleep 1 & ${sets}; echo x > "$f"`),
    // One expansion in another is not followed: read to its end from each opener, a deep one took 9 s at 48 KB.
    'f=$TMPDIR/a; echo "${${${x}}}" > $f',
    // Nor is a path that, spelled at each of its uses, outgrows the longest command.
    `f=$TMPDIR/${'a'.repeat(1000)}; echo ${'$f '.repeat(40)}> $f`,
    // Nor are more names than a person sets: each is looked for in every statement, and 5,000 took 12 s.
    `${Array.from({ length: 9 }, (_, at) => `x${at}=$TMPDIR/a; `).join('')}echo x > $x1`,
  ]) {
    // A file named for the unexpanded `$f` is in the project: what matters is that none is read as a temporary one.
    const { targets, unreadable } = read(command)
    expect([command, unreadable || (targets.length > 0 && targets.every(target => target.startsWith('/project/')))]).toEqual([command, true])
  }
})

test('bashWriteTargets: the folder `mktemp -d` makes is a temporary one, down the && chain that opens with it', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  for (const [command, target] of [
    ['d=$(mktemp -d) && echo x > "$d/a"', '/tmp/T/mktemp-d/a'],
    ['d="$(mktemp -d)" && cd "$d" && echo x > a', '/tmp/T/mktemp-d/a'],
    ['d=$(mktemp -d "$TMPDIR/x.XXXXXX") && cat b | tee ${d}/a', '/tmp/T/x.XXXXXX/a'],
    ['d=$(mktemp -d /tmp/x.XXXXXX) && echo x > "$d"/a; echo done', '/tmp/x.XXXXXX/a'],
  ] as const) expect([command, read(command)]).toEqual([command, { targets: [target], unreadable: false }])
  for (const command of [
    // Where it failed the name is empty: `cd ""` stays in the checkout, and "$d/a" is a path from the root.
    'd=$(mktemp -d); echo x > "$d/a"', 'd=$(mktemp -d)\necho x > "$d/a"', 'd=$(mktemp -d); cd "$d" && echo x > a',
    'd=$(mktemp -d) && true; echo x > "$d/a"', 'd=$(mktemp -d) && false || echo x > "$d/a"', 'd=$(mktemp -d) || echo x > "$d/a"',
    // A folder this cannot place, or that is not a new one.
    'd=$(mktemp -d x.XXXXXX) && echo x > "$d/a"', 'd=$(mktemp -d -p /project) && echo x > "$d/a"', 'd=$(mktemp -d --tmpdir=/project) && echo x > "$d/a"',
    'd=$(mktemp -d /project/x.XXXXXX) && echo x > "$d/a"', 'd=$(mktemp -d "$X/x.XXXXXX") && echo x > "$d/a"', 'd=$(mktemp -du) && echo x > "$d/a"',
    'd=$(mktemp -d && cd /) && echo x > "$d/a"', 'TMPDIR=/project d=$(mktemp -d) && echo x > "$d/a"', 'mktemp() { echo /project; }; d=$(mktemp -d) && echo x > "$d/a"',
    // Its depth is unknown, so what `..` reaches from it is too.
    'd=$(mktemp -d) && echo x > "$d/../../project/a"', 'd=$(mktemp -d) && cd "$d" && echo x > ../a', 'd=$(mktemp -d /tmp/../project/x.XXXXXX) && echo x > "$d/a"',
    'd=$(mktemp -d) && d=/project && echo x > "$d/a"', 'd=$(mktemp -d) && read d < f && echo x > "$d/a"',
  ]) expect([command, read(command).unreadable]).toEqual([command, true])
})

// The eight "cannot name" refusals of the reference run (2026-12-24), their paths and bodies shortened.
const SCRATCH = '/tmp/T/scratchpad'
test('sliceArgs takes documents inside the project alone', () => {
  expect(sliceArgs(undefined)).toEqual([])
  expect(sliceArgs(['AUDIT.md:B7,B10', ' docs/a..b.md:L4-9 '])).toEqual(['--slice=AUDIT.md:B7,B10', '--slice=docs/a..b.md:L4-9'])
  for (const outside of ['/etc/hosts:L1-2', '../x.md:B1', 'docs/../../x.md:B1']) {
    expect(sliceArgs(['AUDIT.md:B7', outside]), outside).toEqual({ deny: expect.stringContaining(`${outside} is no path inside the project`) })
  }
  for (const wrong of [[], [''], 'AUDIT.md:B7', [7]]) expect(sliceArgs(wrong)).toEqual({ deny: expect.stringContaining('slice is a list') })
})

test('clipToFile names the lines it leaves out, and cuts one long line where it must', () => {
  const lines = Array.from({ length: 100 }, (_, at) => `l${at + 1}`)
  const listing = lines.join('\n')
  expect(clipToFile(listing, '/r/o.txt', listing.length)).toBe(listing)
  const clipped = clipToFile(listing, '/r/o.txt', 60).split('\n')
  const note = clipped.findIndex(line => line.startsWith('[Swarm:'))
  // The note's range. Matches "lines 11-90 of 100" -> ("11", "90"); rejects "lines 11-90 of 99".
  // https://regex101.com/?flavor=javascript&regex=lines%20%28%5Cd%2B%29-%28%5Cd%2B%29%20of%20100&flags=gm&testString=lines%2011-90%20of%20100%0Alines%2011-90%20of%2099
  const [, from, to] = /lines (\d+)-(\d+) of 100/.exec(clipped[note]!)!
  expect(clipped.slice(0, note)).toEqual(lines.slice(0, Number(from) - 1))
  expect(clipped.slice(note + 1)).toEqual(lines.slice(Number(to)))
  const wide = clipToFile('x'.repeat(100), '/r/o.txt', 60)
  expect(wide).toContain('lines 1-1 of 1 are left out')
  expect(wide.startsWith(`${'x'.repeat(30)}\n`)).toBe(true)
})

test('bashWriteTargets: a mkdir may stand before the cd it makes the folder for', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  for (const [command, targets] of [
    ['mkdir -p "$TMPDIR/h" && cd "$TMPDIR/h" && printf \'import Foundation\\n\' > a.swift && swift a.swift; echo "exit $?"', ['/tmp/T/h', '/tmp/T/h/a.swift']],
    [`mkdir -p ${SCRATCH}/h && cd ${SCRATCH}/h && printf 'x\\n' > a.swift && swift a.swift; echo "exit $?"`, [`${SCRATCH}/h`, `${SCRATCH}/h/a.swift`]],
    [`mkdir -p ${SCRATCH}/p && cd ${SCRATCH}/p && cat > a.swift <<'EOF'\nlet c = JSContext()!\nEOF\nxcrun swiftc a.swift -o a && ./a; ls '/project/a b'; grep -n -i websocket /project/docs/PLUGINS.md`, [`${SCRATCH}/p`, `${SCRATCH}/p/a.swift`]],
    ['cd src && mkdir gen && cd gen && touch a.ts', ['/project/src/gen', '/project/src/gen/a.ts']],
  ] as const) expect([command, read(command)]).toEqual([command, { targets: [...targets], unreadable: false }])
  // What the mkdir itself makes is a write like any other, and so is one its own words hide.
  expect(read('mkdir -p lib && cd lib && touch a').targets).toEqual(['/project/lib', '/project/lib/a'])
  expect(read('mkdir -p "$X" && cd /tmp/T && touch a').unreadable).toBe(true)
})

test('bashWriteTargets: a relative write that also runs where the cd failed is read there too, and said to stray', () => {
  // Two of the eight: `cat > p.swift` is on a line of its own, so a failed mkdir or cd leaves it in the project.
  for (const folder of ['"$TMPDIR/probe"', `${SCRATCH}/probe`]) {
    const command = `mkdir -p ${folder} && cd ${folder} && ffmpeg -y late.ts && ffprobe late.ts | head -14\ncat > p.swift <<'EOF'\nimport Cocoa\nEOF\nxcrun swiftc -o p p.swift && ./p`
    const read = bashWriteTargets(command, '/project', '/tmp/T')
    expect(read.unreadable).toBe(false)
    expect(read.targets).toContain('/project/p.swift')
    expect(read.strays).toEqual(['/project/p.swift'])
  }
  // A failed mkdir skips the cd as a failed cd does.
  expect(bashWriteTargets('mkdir -p /tmp/T/a && cd /tmp/T/a; touch b', '/project', '/tmp/T').targets).toEqual(['/tmp/T/a', '/project/b', '/tmp/T/a/b'])
  // Joined by `&&` it runs in the new folder alone.
  expect(bashWriteTargets('mkdir -p /tmp/T/a && cd /tmp/T/a && touch b', '/project', '/tmp/T').strays).toBeUndefined()
})

test('bashWriteTargets: a cd after a pipe, a background command or in a group is not followed', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  // One of the eight: the cd comes after another command, and `mkdir -p wl` also runs where it failed.
  const late = `mkdir -p ${SCRATCH}/m && cat > ${SCRATCH}/m/t.c <<'EOF'\nint main;\nEOF\ncd ${SCRATCH}/m && D="/project/a b/deps" && clang -I"$D/include" t.c -o t | head -5; mkdir -p wl && ./t ${SCRATCH}/m/wl | head`
  expect(bashWriteTargets(late, '/project', '/tmp/T')).toEqual({
    targets: [`${SCRATCH}/m`, `${SCRATCH}/m/t.c`, `${SCRATCH}/m/wl`, '/project/wl'], unreadable: false, strays: ['/project/wl'],
  })
  for (const command of [
    // In a pipeline or the background the cd, or the mkdir before it, is not this shell's.
    'mkdir -p /tmp/T/a | cd /tmp/T/a && touch b', 'mkdir -p /tmp/T/a & cd /tmp/T/a && touch b',
    '(mkdir -p /tmp/T/a && cd /tmp/T/a) && touch b', 'mkdir -p $(cd /tmp && pwd) && cd /tmp/T && touch b',
  ]) expect([command, read(command).unreadable]).toEqual([command, true])
  // A search path given to the `mkdir` alone is no path of the `cd` after it, and is for relative folders anyway.
  expect(read('CDPATH=/project mkdir -p /tmp/T/a && cd /tmp/T/a && touch b')).toEqual({ targets: ['/tmp/T/a', '/tmp/T/a/b'], unreadable: false })
})

test('bashWriteTargets: a name its own line gave a literal path is that path', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  for (const [command, targets] of [
    [`cd "/project"; O=${SCRATCH}/rv; mkdir -p $O; git -C app diff HEAD -- iina ':!iina/*.lproj' > $O/src.diff; git -C deps diff HEAD > $O/deps.diff; wc $O/*; grep -n skip .swarm/r/checks/a.log | head`,
      [`${SCRATCH}/rv`, `${SCRATCH}/rv/src.diff`, `${SCRATCH}/rv/deps.diff`]],
    [`cd "/project/app" && python3 - <<'EOF'\np = "a.js"\ns = open(p).read().replace(".filter((a) => a)", "")\nEOF\nnode test/a.js 2>&1 | grep '^  [0-9]\\.'; old=${SCRATCH}/old; rm -rf "$old"; mkdir -p "$old/app" "$old/deps"; git -C "/project/app" archive HEAD -o "$old/app.tar"; tar -xf "$old/app.tar" -C "$old/app"; echo "--- OLD"; TOOLING_ROOT="$old/app" node test/a.js 2>&1 | grep PASS; ls /tmp | grep -c x`,
      [`${SCRATCH}/old`, `${SCRATCH}/old/app`, `${SCRATCH}/old/deps`, `${SCRATCH}/old/app.tar`]],
    ['O=/tmp/T/a && P=/tmp/T/b && cp x "$O" && cp x ${P}/', ['/tmp/T/a', '/tmp/T/a/x', '/tmp/T/b/', '/tmp/T/b/x']],
    ['O=/tmp/T/a; mkdir -p $O && cd $O && touch b', ['/tmp/T/a', '/tmp/T/a/b']],
    // Spelled like any other path: one in the project is refused by its claim, not by its spelling.
    ['f=/project/src/a; echo x > $f', ['/project/src/a']],
  ] as const) expect([command, read(command).targets, read(command).unreadable]).toEqual([command, [...targets], false])
})

test('bashWriteTargets: a literal name that may not hold, or not here, stays unread', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  for (const command of [
    // Not surely run, or run in another shell.
    'true && O=/tmp/T; echo x > $O/a', 'false || O=/tmp/T; echo x > $O/a', 'O=/tmp/T & echo x > $O/a', 'O=/tmp/T | cat; echo x > $O/a', 'sleep 1 & O=/tmp/T; echo x > $O/a',
    '(ls; O=/tmp/T; ls); echo x > $O/a', 'if false; then ls; O=/tmp/T; fi; echo x > $O/a', 'for i in; do ls; O=/tmp/T; done; echo x > $O/a', 'repeat 0 { ls; O=/tmp/T; }; echo x > $O/a',
    'time (ls; O=/tmp/T; ls); echo x > $O/a', 'f() { ls; O=/tmp/T; }; echo x > $O/a', 'case a in b) ls; O=/tmp/T;; esac; echo x > $O/a', 'O=/tmp/T ls; echo x > $O/a',
    // Another value, set before (read-only) or after it.
    'readonly O=/project; O=/tmp/T; echo x > $O/a', 'O=/tmp/T; O=/project; echo x > $O/a', 'O=/tmp/T; read O < f; echo x > $O/a', 'O=/tmp/T; ((O++)); echo x > $O/a',
    'O=/tmp/T; : <<E; echo x > $O/a\n$((O=5))\nE', 'O=/tmp/T; : <<E; echo x > $O/a\n$((O++))\nE', 'O=/tmp/T; : <<E; echo x > $O/a\n$[O=5]\nE',
    'O=/tmp/T; : <<E; echo x > $O/a\n${O::=x}\nE', 'O=$TMPDIR/b; : <<E; echo x > $O/a\n$((O++))\nE',
    'O=/tmp/T; : <<E; echo x > $O/a\n${a[O=5]}\nE', 'O=/tmp/T; : <<E; echo x > $O/a\n${x:O=5}\nE', 'O=/tmp/T; : <<E; echo x > $O/a\n${x:${y}O=5}\nE',
    'O=/tmp/T; eval "O=/project"; echo x > $O/a',
    // The command itself: the guards that read the line without its value would miss what it runs.
    'T=/usr/bin/git; env $T commit -am x', 'T=/bin/rm; find . -exec $T src/a \\;', 'T=/bin/rm; echo a | xargs $T',
    'T=/usr/bin/git; $T commit -am x', 'T=/bin/rm; $T src/a', 'T=/tmp/T/x.sh; bash -c "$T"',
    // A later line, a nested script, a name the shell keeps, and a value no reader spells.
    'O=/tmp/T\necho x > $O/a', 'O=/tmp/T; bash -c \'echo x > $O/a\'', 'HOME=/tmp/T; echo x > $HOME/a', 'path=/tmp/T; echo x > $path/a',
    'O=/tmp/T/../../project; echo x > $O/a', 'O=/tmp/$X; echo x > $O/a', 'O="/tmp/T a"; echo x > $O/a', 'O=tmp; echo x > $O/a', 'O=/tmp/T; echo x > $O:h',
  ]) expect([command, read(command).unreadable]).toEqual([command, true])
})

test('a run folder held on the same line is read for the folder alone, never for the script, the action or the name', () => {
  const verdict = (command: string, role = 'worker') => actsAsAnother(command, 'a', { last_read_seq: 0, role }, '/p/.swarm/r', '/p')
  const R = 'R=/p/.swarm/r; '
  expect(verdict(`${R}python3 /p/board.py "$R" ready a --uncovered='[]'`)).toBeUndefined()
  expect(verdict(`${R}python3 /p/verify.py "$R" /p test c1 a`, 'verifier')).toBeUndefined()
  for (const [command, why] of [
    ['R=/p/.swarm/other; python3 /p/board.py "$R" show', 'targets "/p/.swarm/other"'],
    [`${R}python3 /p/board.py "$R/../other" show`, 'may only access its own run'],
    [`${R}IFS=/; python3 /p/board.py $R show`, 'cannot be read'],
    [`${R}python3 /p/board.py "$R" post b hi`, 'names @b'],
    [`${R}python3 /p/board.py "$R" close`, "is the coordinator's"],
    ['B=/p/board.py; python3 $B /p/.swarm/r show', 'typed plainly'],
    ['R=/p/.swarm/other; python3 /p/verify.py "$R" /p test c1 a', 'targets "/p/.swarm/other"'],
  ] as const) expect([command, verdict(command)]).toEqual([command, expect.stringContaining(why)])
})

test('runsVerifyChecks: a run or project folder held on the same line hides no action, and nothing else held is read', () => {
  const R = 'R=/p/.swarm/r; '
  for (const [command, expected] of [
    [`${R}python3 /p/verify.py "$R" /p prepare shared`, false], ['R=/r; P=/p; python3 /p/verify.py "$R" "$P" accept c1', false],
    [`${R}rtk python3 /p/verify.py $R /p prepare shared`, false],
    [`${R}python3 /p/verify.py "$R" /p checks`, true], ['R=/r; A=/p; python3 /p/verify.py "$R" /p $A', true],
    ['R=$(cat f); python3 /p/verify.py "$R" /p prepare', true], ['S=/r; R=$S; python3 /p/verify.py "$R" /p prepare', true],
    ['R=/r*; python3 /p/verify.py $R /p prepare', true], ['R=.swarm/r; python3 /p/verify.py "$R" /p prepare', false],
    ['V=/p/verify.py; R=/r; python3 $V "$R" /p gate', true],
  ] as const) expect([command, runsVerifyChecks(command)]).toEqual([command, expected])
  // On an earlier line it is not read: with R read-only and holding "/run /p checks", bash fails the assignment, runs the
  // next line all the same, and `verify.py $R` is a hand-run check. On one line the failure ends the line.
  const call = 'python3 /p/verify.py "$R" /p prepare shared'
  expect(runsVerifyChecks(call.replace('"$R"', '/r'))).toBe(false)
  for (const command of [
    'R=run\npython3 /engine/verify.py $R', `R=/r\n${call}`, `B='/p/board.py'; R='/r'\nls\n${call}`, `R=.swarm/r\n${call}`,
    `R=/r\n${call.replace('prepare shared', 'checks')}`, `R=/r; ls\n${call}`, `readonly R=/r\n${call}`, `declare R=/r\n${call}`, `local R=/r\n${call}`, `export -n R=/r\n${call}`,
    `R=/r\nR=/q\n${call}`, `R=/r\n${call}\nR=/q`, `R=/r\nunset R\n${call}`, `R=/r\nreadonly R\n${call}`, `R=/r\nread R < f\n${call}`, `R=/r\nprintf -v R x\n${call}`,
    `R=/r\nfor R in a b; do ${call}; done`, `R=/r\nsource ./x\n${call}`, `R=/r\neval "$X"\n${call}`, `R=$(cat f)\n${call}`, `if true; then\nR=/r\nfi\n${call}`,
  ]) expect([command, runsVerifyChecks(command)]).toEqual([command, true])
})

test('a script held in a variable is refused with what works instead', () => {
  const works = "type the script's path plainly"
  expect(actsAsAnother('B=/p/board.py; python3 "$B" /p/.swarm/r show', 'a', { last_read_seq: 0, role: 'worker' }, '/p/.swarm/r', '/p')).toContain(`Use the board tool, or ${works}`)
  expect(VERIFY_CHECKS_DENIAL).toContain(`use the board tool, or ${works}`)
})

test('actsAsAnother: only a glob the shell reads as one may name the board', () => {
  const verdict = (command: string) => actsAsAnother(command, 'a', { last_read_seq: 0, role: 'worker' }, '/p/.swarm/r', '/p')
  for (const command of [
    'n=0; while kill -0 16745 2>/dev/null && [ $n -lt 50 ]; do sleep 10; n=$((n+1)); done; tail -c 500 /p/run.json', '[ -f x ] && ls', '[[ -f x ]] && ls',
    'for f in *; do echo "== $f"; ffprobe -v error "$f"; done; footprint 21730 | head -40', 'A="/x/I.app"; otool -L "$A/MacOS/"* | grep -i tsan',
    'python3 /p/ipc.py \'["playlist-play-index",5]\'; sleep 4', 'python3 /p/a.py "[a"',
  ]) expect([command, verdict(command)]).toEqual([command, undefined])
  for (const command of [
    'python3 /p/boar* /p/.swarm/r close', 'python3 /p/[b]oard.py /p/.swarm/r close', 'python3 /p/[[:alpha:]]oard.py /p/.swarm/r close', 'python3 /p/[]b]oard.py /p/.swarm/r close',
    'python3 /p/[z-ab]oard.py /p/.swarm/r close', 'python3 /p/*', 'f=*; ./run.sh "$f"',
  ]) expect([command, verdict(command)]).toEqual([command, expect.stringContaining('typed plainly')])
})

test('bashWriteTargets: a value the line may split on its own IFS is spelled only in double quotes', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  for (const command of [
    'O=/tmp/T; IFS=/; rm $O', 'IFS=/; O=/tmp/T; rm -rf $O/src', 'IFS=/\nO=/tmp/T; rm ${O}', 'O=/tmp/T; read IFS < f; rm $O', 'O=/tmp/T; export IFS=/; rm $O',
    'O=/tmp/T; eval "IFS=/"; rm $O', 'O=/tmp/T; IFS=, read IFS; rm $O', 'O=/tmp/T; export IFS=/ read; rm $O', 'O=/tmp/T; typeset IFS=/ read x; rm $O', 'O=/tmp/T; IFS=/ eval "x"; rm $O', 'f=$TMPDIR/src; IFS=/; rm $f', 'IFS=/; rm $TMPDIR/src',
  ]) expect([command, read(command).unreadable]).toEqual([command, true])
  for (const [command, target] of [
    ['O=/tmp/T; IFS=/; rm "$O/a"', '/tmp/T/a'], ['O=/tmp/T; while IFS= read -r l; do echo "$l"; done > $O/a', '/tmp/T/a'], ['IFS=/; rm "$TMPDIR/a"', '/tmp/T/a'],
    ["O=/tmp/T; IFS=$'\\t' read -r a b < f; echo x > $O/a", '/tmp/T/a'],
  ] as const) expect([command, read(command).targets, read(command).unreadable]).toEqual([command, [target], false])
})

test('a refused leader command is told which part is its own, which is not and which no reader can name', () => {
  const run = '/Users/x/project/.swarm/r'
  const script = '/p/skills/swarm/scripts/board.py'
  // Seen live: both actions were the leader's, held back by the variables the script and the run folder were in.
  const held = enginePartsOf(`B=${script}; R=${run}; python3 $B $R limit --raise budget=5000000 && python3 $B $R status`, leaderMayRun)
  expect(held?.refused).toEqual([])
  expect(held?.unread).toEqual(['python3 $B $R limit --raise budget=5000000', 'python3 $B $R status'])
  expect(leaderDenial(held)).toContain('Type the board script and the run folder in full')
  const mixed = enginePartsOf(`python3 ${script} ${run} status && python3 ${script} ${run} member x killed=1`, leaderMayRun)
  expect(mixed).toEqual({ allowed: [`python3 ${script} ${run} status`], refused: [`python3 ${script} ${run} member x killed=1`], unread: [] })
  const said = leaderDenial(mixed)
  expect(said).toContain(`Not yours in this command: \`python3 ${script} ${run} member x killed=1\`.`)
  expect(said).toContain(`Yours, and allowed when sent without the rest: \`python3 ${script} ${run} status\`.`)
  // What the parts say and what is refused are one reading.
  for (const [command, isRefused] of [[`python3 ${script} ${run} status`, false], [`python3 ${script} ${run} ledger --last 3`, false], [`python3 ${script} ${run} accept`, true], [`python3 /p/verify.py ${run} /p accept c1`, true], ['ls', false], ['x'.repeat(200_000), true]] as const) {
    expect([command.slice(0, 80), runsEngineBeyond(command, leaderMayRun)]).toEqual([command.slice(0, 80), isRefused])
  }
  // A hold is the coordinator's, to set as to lift; the run's pause is the leader's too, whatever words its reason has.
  const members = { parser: { last_read_seq: 0 } }
  for (const [typed, isRefused] of [['pause', false], ['pause waiting for the user', false], ['pause "parser is stuck"', false],
    ['pause parser is stuck', true], ['pause @Parser is stuck', true], ['pause PARSER "is stuck"', true], ['resume parser', true], ['resume', false],
    // The answers a pause offers stand before the name as well as after it, and the board reads past them.
    [`pause --options='["ship it","wait"]' parser stuck on the schema`, true], [`pause --options='["a","b"]' --recommend=b @parser is stuck`, true],
    [`pause --options='["ship it","wait"]' waiting for the user`, false], [`pause "which API?" --options='["a","b"]'`, false],
    // However a name is quoted, wherever a redirection stands, and whatever only the shell can tell.
    [`pause par''ser is stuck`, true], ['pause 2>&1 parser is stuck', true], ['pause $M is stuck', true], ['pause --options=$O is stuck', true], ['pause {parser,is} stuck', true],
    [`resume par''ser`, true], ['resume $M', true], ['resume --budget', false], ['resume 2>&1', false]] as const)
    expect([typed, runsEngineBeyond(`python3 ${script} ${run} ${typed}`, call => leaderMayRun(call, members))]).toEqual([typed, isRefused])
  expect(leaderDenial(undefined)).toBe(LEADER_DENIAL)
})

test('what a landed result does not cover is said by member and post, and nothing when nothing is open', () => {
  expect(leftOpen(undefined)).toBe('')
  expect(leftOpen({ left_open: { uncovered: [], unread: [] } })).toBe('')
  const said = leftOpen({ left_open: { uncovered: [{ member: 'wiring', seq: 7, items: ['the retry path', 'the sheet'] }], unread: ['tests'] } })
  expect(said).toContain("@wiring's report #7 did not cover: the retry path; the sheet\nThe verifier passed it without reading: tests")
  expect(leftOpen({ left_open: { uncovered: [], unread: [], unguarded: ['retry'] } })).toContain('The verifier did not confirm that a test guards: retry')
  expect(postFields({ unread: ['tests', 3], unguarded: ['retry', 3] })).toEqual({ unread: ['tests'], unguarded: ['retry'] })
  expect(postFields({ unread: 'tests' })).toEqual({})
})

test('bashWriteTargets: a recursive copy or move of one folder writes the destination as a tree', () => {
  const read = (command: string) => writesOf(command, '/project')
  const dest = '/project/src/dest'
  for (const { command, written } of [{ command: 'cp -rT payload src/dest', written: dest }, { command: 'cp -r payload src/dest', written: dest },
    { command: 'cp -a payload src/dest/', written: `${dest}/` }, { command: 'mv payload src/dest', written: dest }, { command: 'cp -R a/ b/ src/dest', written: dest }]) {
    expect([command, read(command).trees]).toEqual([command, expect.arrayContaining([written])])
  }
  // With `-t` the destination is a folder that already exists, as it is for `mv` of several; a file copy fills no folder.
  expect(read('cp -r -t src/dest a').trees).toEqual(['/project/src/dest/a'])
  expect(read('mv a b src/dest').trees).toEqual(['/project/a', '/project/b', '/project/src/dest/a', '/project/src/dest/b'])
  expect(read('cp a src/dest')).toEqual({ targets: ['/project/src/dest', '/project/src/dest/a'], unreadable: false })
  // `.` and `..` exist: what is moved or copied there lands under its own name, unless its contents are asked for.
  expect(read('mv ../x.ts .').trees).toEqual(['/project/../x.ts', '/project/./x.ts'])
  expect(read('cp -r lib ..').trees).toEqual(['/project/../lib'])
  expect(read('cp -R a/ .').trees).toContain('/project/.')
  expect(read('cp -rT a .').trees).toContain('/project/.')
})

test('bashWriteTargets: find -exec of a command that writes by its arguments writes under its roots', () => {
  const read = (command: string) => writesOf(command, '/project')
  for (const command of ['find src -exec sed -i s/a/b/ {} +', 'find src -name x -exec env sed -i s/a/b/ {} \\;', 'find src -exec perl -pi -e s/a/b/ {} +', 'find src -exec git rm {} +']) {
    expect([command, read(command)]).toEqual([command, { targets: ['/project/src'], unreadable: false, trees: ['/project/src'] }])
  }
  for (const command of ['find src -exec sed -n p {} +', 'find src -exec grep -l x {} \\;', 'find src -exec cat {} +', 'find src -exec git status {} +']) {
    expect([command, read(command)]).toEqual([command, { targets: [], unreadable: false }])
  }
})

test('bashWriteTargets: a leading cd takes `..` off the folder as written, before any link', () => {
  const read = (command: string) => writesOf(command, '/project')
  expect(read('cd /project/link/.. && touch src/x')).toEqual({ targets: ['/project/src/x'], unreadable: false })
  expect(read('cd src/link/../gen/. && rm a.ts')).toEqual({ targets: ['/project/src/gen/a.ts'], unreadable: false })
  expect(read('cd /.. && touch x')).toEqual({ targets: [], unreadable: true, hiddenWrite: true })
  // A direct operand keeps its `..`: the caller resolves it on the real files.
  expect(read('touch link/../x')).toEqual({ targets: ['/project/link/../x'], unreadable: false })
})

test('bashWriteTargets: a valued short option attached to its value, or last in a cluster, is read', () => {
  const read = (command: string) => writesOf(command, '/project')
  // The file alone is what GNU sed writes; the word after the bare `-i` is BSD's backup suffix too.
  for (const suffix of ['-es/x/y/', '-nes/x/y/p', '-e s/x/y/', '-- s/x/y/']) {
    const command = `sed -i ${suffix} src/o.ts`
    expect([command, read(command)]).toEqual([command, { targets: ['/project/src/o.ts', `/project/src/o.ts${suffix.split(' ')[0]}`], unreadable: false }])
  }
  // The rest of the in-place cluster is the backup suffix: `-nie` keeps `o.tse`.
  expect(read('sed -nie s/x/y/ src/o.ts').targets).toEqual(['/project/src/o.ts', '/project/src/o.tse'])
  expect(read('sed -i.bak -e s/x/y/ src/o.ts').targets).toEqual(['/project/src/o.ts', '/project/src/o.ts.bak'])
  expect(read('cp -tsrc/dest a')).toEqual({ targets: ['/project/src/dest', '/project/src/dest/a'], unreadable: false })
  expect(read('mkdir -pm755 src/d')).toEqual({ targets: ['/project/src/d'], unreadable: false })
})

test('bashWriteTargets: an operand the shell already unquoted is not decoded again', () => {
  const read = (command: string) => writesOf(command, '/project', '/tmp/T')
  expect(read(`touch "src/'owned'/x.ts"`)).toEqual({ targets: ["/project/src/'owned'/x.ts"], unreadable: false })
  expect(read(`touch 'src/a\\b.ts'`)).toEqual({ targets: ['/project/src/a\\b.ts'], unreadable: false })
  expect(read(`cd "src/'x'" && touch a`)).toEqual({ targets: ["/project/src/'x'/a"], unreadable: false })
  // A redirection's word is still decoded once.
  expect(read(`echo x > "src/'owned'/x.ts"`)).toEqual({ targets: ["/project/src/'owned'/x.ts"], unreadable: false })
  expect(read('touch "$TMPDIR/x" && cp a ${TMPDIR}/y')).toEqual({ targets: ['/tmp/T/x', '/tmp/T/y', '/tmp/T/y/a'], unreadable: false })
  // A `$TMPDIR` the shell does not expand is a folder of that name, which this cannot tell once the quotes are off.
  for (const command of [`touch '$TMPDIR/x'`, 'touch \\$TMPDIR/x', 'touch "$"TMPDIR/x', `touch $'\\x24TMPDIR/x'`, 'touch $\\TMPDIR/x']) {
    expect([command, read(command).unreadable]).toEqual([command, true])
  }
})

test('bashWriteTargets: a glob, brace or tilde the shell leaves alone because it is quoted is part of the path', () => {
  const read = (command: string) => writesOf(command, '/project')
  // Each result property is asserted on its own, labelled with the command.
  const expectRead = (command: string, targets: string[], trees?: string[]) => {
    const got = read(command)
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', targets])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
    expect([command, 'trees', got.trees]).toEqual([command, 'trees', trees])
  }
  expectRead("touch 'app/[id]/a.tsx'", ['/project/app/[id]/a.tsx'])
  expectRead('touch "app/[id]/a.tsx"', ['/project/app/[id]/a.tsx'])
  expectRead('touch app/\\[id\\]/a.tsx', ['/project/app/[id]/a.tsx'])
  expectRead('mkdir -p "app/blog/[slug]"', ['/project/app/blog/[slug]'])
  expectRead(`sed -i '' 's/a/b/' "app/[slug]/page.tsx"`, ['/project/app/[slug]/page.tsx'])
  expectRead("touch 'notes~'", ['/project/notes~'])
  expectRead("cp src/a.ts 'src/b{1}.ts'", ['/project/src/b{1}.ts', '/project/src/b{1}.ts/a.ts'])
  expectRead('rm -rf "app/[old]"', ['/project/app/[old]'], ['/project/app/[old]'])
  expectRead("git mv 'app/[id]' 'app/[slug]'", ['/project/app/[id]', '/project/app/[slug]'], ['/project/app/[id]', '/project/app/[slug]'])
  expectRead("cd 'app/[id]' && touch a", ['/project/app/[id]/a'])
  expectRead("find 'app/[id]' -delete", ['/project/app/[id]'], ['/project/app/[id]'])
  // find's `{}` reads the same quoted, so a quoted one before `+` still ends what `-exec` runs.
  expect(read("find src -exec rm '{}' +")).toEqual(read('find src -exec rm {} +'))
  // A quoted `*` in a backup suffix is still sed's stand-in for the file's name.
  expect(read("sed -i'*.bak' s/a/b/ 'app/[id]/p.ts'").targets).toEqual(['/project/app/[id]/p.ts', '/project/p.ts.bak', '/project/app/[id]/p.ts.bak'])
  // Git globs a pathspec itself, quoted or not: only `mv` and `--literal-pathspecs` take the path as written. A
  // quoted glob elsewhere is read as the folder before it (its own test, at the end of this file).
  expectRead("git --literal-pathspecs rm -r 'app/[id]'", ['/project/app/[id]'], ['/project/app/[id]'])
  // Still expansions: a bare glob or tilde, `$` and a backquote inside double quotes, a glob `$'…'` decodes, a mark typed raw.
  for (const command of ['touch app/[id]/a.tsx', 'touch "app/$X/a"', 'touch "app/$(id)/a"', 'touch "app/`id`/a"', 'touch "app/[id]"/*.tsx',
    'touch ~/x', "touch $'[x]'", "touch $'\\u2603'", 'touch \u000e*', "touch $'\\x0e'*",
    // A command that runs its words through a shell again expands what the first one left alone.
    "eval touch 'app/[id]/a'", 'eval touch app/\\[id\\]/a', "watch touch 'app/[id]/a'"]) {
    const got = read(command)
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', []])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', true])
  }
  // Readable is not allowed: a quoted path outside the member's claim is a target the claim check refuses.
  expectRead("touch 'app/[id]/page.tsx'", ['/project/app/[id]/page.tsx'])
  expect(pathCovers('app/[slug]', 'app/[id]/page.tsx')).toBe(false)
  // Only the write-target reader asks for the marks; every other reader gets the words as before.
  expect(shellWords("touch 'a[b]' \\{x")).toEqual(['touch', 'a[b]', '{x'])
})

test('bashWriteTargets: a $TMPDIR target is named, so the caller resolves the links under it', () => {
  expect(writesOf('echo x > "$TMPDIR/link/.swarm/r/members.json"', '/project', '/tmp/T')).toEqual({ targets: ['/tmp/T/link/.swarm/r/members.json'], unreadable: false })
  // Unset, Bash expands it to nothing.
  expect(writesOf('echo x > $TMPDIR/a', '/project')).toEqual({ targets: ['/a'], unreadable: false })
})

test('bashWriteTargets: past a few folders a leading cd sequence leaves the folder unknown', () => {
  const read = (command: string) => writesOf(command, '/project')
  expect(read(`${'cd a; '.repeat(12)}touch x`)).toEqual({ targets: [], unreadable: true, hiddenWrite: true })
  expect(read('cd a; cd b; touch x').targets).toEqual(['/project/x', '/project/a/x', '/project/b/x', '/project/a/b/x'])
  expect(read(`${'cd a && '.repeat(12)}touch x`)).toEqual({ targets: [`/project${'/a'.repeat(12)}/x`], unreadable: false })
})

// Seen live (2026-12-30): three commands of two members were refused for a second literal `cd`, each with nothing to hide.
test('bashWriteTargets: a literal cd past the first command is followed while the shell runs one statement after another', () => {
  const followed: readonly (readonly [string, readonly string[], readonly string[]])[] = [
    ["cd /s && sed -i '' 's/a/b/' x.py && cd /project && python3 /s/x.py", ['/s/x.py'], []],
    ['ls; cd /s && echo a > f', ['/s/f'], []],
    ['ls; cd /s && echo a > f | tee g', ['/s/f', '/s/g'], []],
    // where the `cd` failed or was skipped, what follows its chain runs in the folder before it
    ['ls && cd /s && echo a > f; echo b > g', ['/s/f', '/s/g', '/project/g'], ['/project/g']],
    ['echo a > one; cd /s; echo b > two', ['/project/one', '/project/two', '/s/two'], ['/project/two']],
    ['ls || cd /s; echo b > two', ['/project/two', '/s/two'], ['/project/two']],
    // in the background it may move nothing
    ['ls; cd /s &\necho a > f', ['/project/f', '/s/f'], ['/project/f']],
    ['echo a > f; cd /s', ['/project/f'], []],
    ['true; cd /tmp && echo x > src/o.ts', ['/tmp/src/o.ts'], []],
  ]
  for (const [command, targets, strays] of followed) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.unreadable, got.targets, got.strays ?? []]).toEqual([command, false, [...targets], [...strays]])
  }
  // A folder this cannot read, a loop or a function whose body runs again after the `cd`, a group, a nested script, the
  // end of a pipeline (a subshell in bash, this shell in zsh).
  const lost = ['ls; cd "$D" && echo a > f', 'ls; pushd /s; echo a > f', 'ls; chdir /s; echo a > f', 'for n in 1 2; do echo a > f; cd sub; done',
    'f() { echo a > f; }; cd /s; f', 'ls; (cd /s && echo a > f)', "ls; cd /s && bash -c 'cd /x && echo a > f'", 'ls | cd /s && echo a > f',
    'ls | cd /s; echo a > f',
    // A relative folder: the shell looks for it in CDPATH, however that was set or spelled, or reads it as a variable's name.
    'ls; cd sub && echo a > f', 'CDPATH=/x; cd sub && echo a > f', 'export CDPATH=/x; ls; cd sub && echo a > f', 'cdpath=(/x); ls; cd sub && echo a > f',
    `export CD''PATH=/x; ls; cd sub && echo a > f`, 'read CDPATH <<< /x; cd sub && echo a > f', 'shopt -s cdable_vars; s=/project/src; cd s && echo a > f',
    // `cd` turned off is /usr/bin/cd, which moves nothing and exits 0; one given another body is a command this reads nowhere.
    // Spelled so that the statement names no `cd` of its own, which would be a change of folder this does not follow.
    `enable -n c''d; cd /s && echo a > f`, `disable -m 'c*'; cd /s && echo a > f`, `builtin en''able -n "cd"; ls; cd /s && echo a > f`,
    'enable -n cd; cd /s && echo a > f', `eval 'enable -n "cd"'; cd /s && echo a > f`,
    // A trap's script runs between any two commands: one that changes folder leaves no statement's folder known, with no `cd` on the line too.
    `trap 'cd /x' DEBUG; echo a > f`, `trap 'cd /x' DEBUG; cd /s && echo a > f`, 'cd /s; trap "pushd /x" ERR; false; echo a > f',
    // And one whose script hands the change on to a script of its own, as `eval` does.
    `true; trap 'eval "cd /project"' DEBUG; cd /tmp && printf changed > peer`, `trap 'sh -c "cd /x"; eval cd /x' DEBUG; cd /s && echo a > f`]
  for (const command of lost) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.unreadable, got.targets]).toEqual([command, true, []])
  }
  for (const command of ['alias cd=:; cd /s && echo a > f', 'cd() { :; }; cd /s && echo a > f']) {
    expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
  }
  // On a line that names CDPATH a `cd` to an absolute folder is still followed: the search path is for relative ones.
  expect(bashWriteTargets('CDPATH=/x; cd /s && echo a > f', '/project')).toEqual({ targets: ['/s/f'], unreadable: false })
  // What ran before a loop that moves the shell is still read where it ran; a line that names CDPATH and changes no folder is read as any other.
  expect(bashWriteTargets('ls; cd /s && echo a > f; for n in 1 2; do cd /t; echo b > g; done', '/project')).toEqual({ targets: ['/s/f'], unreadable: true, hiddenWrite: true })
  expect(bashWriteTargets('echo "$CDPATH" > f', '/project')).toEqual({ targets: ['/project/f'], unreadable: false })
})

test('bashWriteTargets: a chain skipped after a failed cd leaves the shell where that cd failed', () => {
  const read = (command: string) => writesOf(command, '/project')
  expect(read('cd /tmp/missing && cd /tmp; touch src/other.ts').targets).toContain('/project/src/other.ts')
  // A `cd` after `||` is skipped when the one before it worked.
  expect(read('cd src || cd x && touch peer/a.ts').targets).toContain('/project/src/peer/a.ts')
  expect(read('cd src && touch a.ts')).toEqual({ targets: ['/project/src/a.ts'], unreadable: false })
})

test('bashWriteTargets follows only literal cd statements and reads any other change of folder as unreadable', () => {
  const read = (command: string) => writesOf(command, '/project')
  // A `cd` that may have failed leaves the shell where it was: both folders are checked.
  expect(read('cd /tmp/nope; echo x > src/o.ts')).toEqual({ targets: ['/project/src/o.ts', '/tmp/nope/src/o.ts'], unreadable: false })
  expect(read('cd src && echo x > a.ts; echo y > b.ts')).toEqual({ targets: ['/project/src/a.ts', '/project/src/b.ts', '/project/b.ts'], unreadable: false })
  expect(read('cd src && cd gen > /dev/null && rm a.ts')).toEqual({ targets: ['/project/src/gen/a.ts'], unreadable: false })
  expect(read('cd src && bash -c "rm a.ts"')).toEqual({ targets: ['/project/a.ts', '/project/src/a.ts'], unreadable: false })
  for (const command of ['cd src/alice && cd -P .. && echo x > b.ts', '{ cd src/alice; echo x > ../bob/x.ts; }', '(cd /tmp); echo x > src/o.ts',
    '( true; cd /tmp && true ); echo x > src/o.ts', 'true | cd /tmp && echo x > src/o.ts', 'pushd /tmp && echo x > src/o.ts',
    'command cd /tmp && rm src/o.ts', 'cd - && rm o.ts', 'cd "$D" && rm o.ts', 'cd && rm o.ts', 'f(){ cd /tmp; }; f; rm src/o.ts',
    `eval "cd /tmp"; rm src/o.ts`, `bash -c 'cd /tmp && rm o.ts'`, 'env -C /tmp rm o.ts', 'cd /tmp | cat; rm src/o.ts']) {
    expect([command, read(command)]).toEqual([command, { targets: [], unreadable: true, hiddenWrite: true }])
  }
  // An absolute target needs no folder.
  expect(read('(cd sub && make) > /tmp/log; rm /project/src/o.ts')).toEqual({ targets: ['/tmp/log', '/project/src/o.ts'], unreadable: false })
})

test('unified visual polish: member bees at their art\'s own size, detailIconOf mapping, smooth bee/hive easing, and layered graph trails', () => {
  expect(memberBee('#628fd2', 'working')).toContain(`viewBox="0 0 ${MEMBER_BEE_PX.width} ${MEMBER_BEE_PX.height}"`)

  expect(detailIconOf('Last report: VERIFIED (#19)', 'closed', false)).toBe('pass')
  expect(detailIconOf('Last report: READY (#13)', 'closed', false)).toBe('ready')
  expect(detailIconOf('Last report: NOT PASSED (#8)', 'closed', false)).toBe('error')
  expect(detailIconOf('its token budget is spent', 'waiting', false)).toBe('paused')
  expect(detailIconOf('No outcome recorded', 'closed', false)).toBe('info')
  expect(detailIconOf('waiting for @parser', 'waiting', false)).toBe('warn')

  // Calm and active bees glide with cubic-bezier easing while keeping stepped pixel wing flaps.
  const workingBee = memberBee('#628fd2', 'working', 200, 'worker-a')
  const pausedBee = memberBee('#c26952', 'paused', 200, 'coordinator', false, true)
  expect(workingBee).toContain('cubic-bezier(.4,0,.6,1)')
  expect(workingBee).toContain('steps(1,end)')
  expect(pausedBee).toContain('cubic-bezier(.4,0,.6,1)')

  // Sleeping hive breathes smoothly and active hive keeps crisp integer orbits.
  const sleepHive = hiveArt('sleep', 250)
  expect(sleepHive).toContain('cubic-bezier(.4,0,.6,1)')
  expect(sleepHive).not.toMatch(/translate\([^)]*\.\d+px/)

  // Graph adds a secondary comet trail and living coordinator hex breath with reduced-motion opt-out.
  const sample = {
    title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {},
    posts: [post('@verifier READY', ['verifier'])],
    members: [
      { name: 'coordinator', role: 'coordinator', type: 'coordinator', model: 'opus', effort: 'high', status: 'coordinating', detail: '', owns: '', depends: [], posts: 0, unread: 0 },
      { name: 'parser', role: 'worker', type: 'worker', model: 'sonnet', effort: 'medium', status: 'working', detail: '', owns: '', depends: [], posts: 1, unread: 0 },
      { name: 'verifier', role: 'verifier', type: 'verifier', model: 'sonnet', effort: 'medium', status: 'waiting', detail: '', owns: '', depends: [], posts: 0, unread: 0 },
    ],
  }
  const liveGraph = drawGraph(sample, 1, new Set(), false, true, true, 120, false, Infinity).svg!
  expect(liveGraph).toContain('packet-trail')
  expect(liveGraph).toContain('@keyframes coord-breath')
  expect(liveGraph).toContain('.coord-hex-outer{animation:none}')
})

test('guard and policy regressions: hidden limit/milestone bypasses, bracket false positive, and normalizePolicy validation', () => {
  // 1. $'\u006cimit' / $'\U0000006cimit' cannot bypass hasHiddenBoardLimit
  expect(hasHiddenBoardLimit("python3 board.py /run $'\\u006cimit' budget=9")).toBe(true)
  expect(hasHiddenBoardLimit("python3 board.py /run $'\\U0000006cimit' budget=9")).toBe(true)

  // 2. xargs cannot bypass hasHiddenBoardLimit or hasHiddenBoardMilestone
  expect(hasHiddenBoardLimit('echo /run limit | xargs python3 board.py')).toBe(true)
  expect(hasHiddenBoardMilestone('echo /run milestone | xargs python3 board.py')).toBe(true)

  // 3. [ / [[ test expressions do not trigger false-positive denial in hasHiddenBoardLimit
  expect(hasHiddenBoardLimit('[ -f $board ]')).toBe(false)
  expect(hasHiddenBoardLimit('[[ -f $board ]]')).toBe(false)

  // 4. normalizePolicy validates every key against its allowed set and falls back to DEFAULT_POLICY
  expect(normalizePolicy(undefined)).toEqual(DEFAULT_POLICY)
  expect(normalizePolicy({
    wake_on_ready: 'bogus' as never,
    wake_on_turn_end: 'bogus' as never,
    wake_on_note: 'bogus' as never,
    auto_grant: 'bogus' as never,
    protected: 123 as never,
    accept: 'bogus' as never,
    close: 'bogus' as never,
    handover: 'bogus' as never,
    context_cap: '50000',
    milestone_compact: 'bogus' as never,
    detached_checks: 'bogus' as never,
    gate: 'bogus' as never,
  })).toEqual({
    ...DEFAULT_POLICY,
    context_cap: '50000',
    detached_checks: 'on',
    gate: 'off',
  })
  expect(normalizePolicy({
    accept: 'user',
    close: 'preapproved',
    handover: 'on',
    context_cap: '100000',
    detached_checks: 'on',
    gate: 'on',
  })).toEqual({
    ...DEFAULT_POLICY,
    accept: 'user',
    close: 'preapproved',
    handover: 'on',
    context_cap: '100000',
    detached_checks: 'on',
    gate: 'on',
  })
})

test('path-qualified xargs and xargs -I placeholder cannot bypass hidden board/verify guards', () => {
  expect(hasHiddenBoardLimit("printf '/run limit budget=9000000\\n' | /usr/bin/xargs python3 board.py")).toBe(true)
  expect(hasHiddenBoardLimit("printf 'limit\\n' | xargs -I ACTION python3 board.py /run ACTION budget=9000000")).toBe(true)

  expect(hasHiddenBoardMilestone("printf '/run milestone --next\\n' | /usr/bin/xargs python3 board.py")).toBe(true)
  expect(hasHiddenBoardMilestone("printf 'milestone\\n' | xargs -I ACTION python3 board.py /run ACTION --next")).toBe(true)

  expect(runsBoardApprove("printf '/run approve accept\\n' | /usr/bin/xargs python3 board.py")).toBe(true)
  expect(runsBoardApprove("printf 'approve\\n' | xargs -I ACTION python3 board.py /run ACTION accept")).toBe(true)

  expect(runsVerifyChecks("printf '/r /p checks c1\\n' | /usr/bin/xargs python3 /p/verify.py")).toBe(true)
  expect(runsVerifyChecks("printf 'checks\\n' | xargs -I ACTION python3 /p/verify.py /r /p ACTION c1")).toBe(true)

  const said = 'python3 /p/board.py /p/.swarm/r post w xargs'
  expect([runsBoardApprove(said), hasHiddenBoardLimit(said), hasHiddenBoardMilestone(said)]).toEqual([false, false, false])
  expect(runsVerifyChecks('python3 /p/verify.py /r /p prepare shared --check xargs')).toBe(false)
})

test('found 2026-12-10: a name that only ends in the engine\'s, a file command of git or find, and a module named board with no action are no engine command', () => {
  const worker = { role: 'worker', last_read_seq: 0 }
  // a path part of its own names the engine; the tail of another name does not
  expect(runsVerifyChecks('grep -n checks s/verify.py && python3 -B -m pytest tests/test_verify.py -q')).toBe(false)
  expect(runsVerifyChecks('python3 -B -m pytest tests/test_verify.py -k checks 2>&1 | grep -n "verify.py"')).toBe(false)
  expect(runsBoardApprove('python3 -m pytest tests/test_dashboard.py -k approve')).toBe(false)
  expect(actsAsAnother('python3 -m pytest tests/test_board.py -q', 'parser', worker)).toBeUndefined()
  expect(actsAsAnother("perl -pi -e 's/x/y/' src/dashboard.py", 'parser', worker)).toBeUndefined()
  // still the engine: read through an interpreter, by its own name
  expect(runsVerifyChecks("node -e \"require('/p/verify.py'+' checks')\"")).toBe(true)
  expect(runsBoardApprove('python3 /p/board.py /r approve accept')).toBe(true)
  // git's file subcommands and a find that executes nothing run no operand
  expect(actsAsAnother('git add skills/swarm/scripts/board.py && git commit -m fix', 'parser', worker)).toBeUndefined()
  expect(actsAsAnother('git restore skills/swarm/scripts/verify.py', 'parser', worker)).toBeUndefined()
  expect(actsAsAnother('find . -name board.py -type f', 'parser', worker)).toBeUndefined()
  expect(actsAsAnother('find . -name board.py -exec python3 {} /r close \\;', 'parser', worker)).toBeDefined()
  // a module that is only named board, run with no action word and nothing that could hide one
  expect(runsBoardApprove('python3 -m chess.board --demo')).toBe(false)
  expect(hasHiddenBoardLimit('python3 -m chess.board --demo')).toBe(false)
  expect(hasHiddenBoardMilestone('python3 -m src.board')).toBe(false)
  expect(runsBoardApprove('python3 -m board /r approve accept')).toBe(true)
  expect(runsBoardApprove('python3 -m board /r "$ACTION"')).toBe(true)
})

test('xargs and parallel launching -m board or -m verify fail closed without visible actions', () => {
  for (const cmd of [
    'xargs python3 board.py',
    'xargs python3 -m board',
    'xargs python3 -mboard',
    '/usr/bin/xargs python3 -m board',
    'xargs -I ACTION python3 -m board /project/.swarm/run ACTION',
    'cat /tmp/board-args.txt | xargs env PYTHONPATH=/path/to/swarm/scripts python3 -m board /project/.swarm/run',
    'parallel python3 -m board',
    '/usr/bin/parallel python3 -m board',
  ]) {
    expect(hasHiddenBoardLimit(cmd)).toBe(true)
    expect(hasHiddenBoardMilestone(cmd)).toBe(true)
    expect(runsBoardApprove(cmd)).toBe(true)
  }

  expect(runsVerifyChecks('xargs python3 -m verify')).toBe(true)
  expect(runsVerifyChecks('xargs python3 -mverify')).toBe(true)
  expect(runsVerifyChecks('/usr/bin/xargs python3 -m verify')).toBe(true)
  expect(runsVerifyChecks('parallel python3 -m verify')).toBe(true)

  expect(hasHiddenBoardLimit('xargs python3 -m unittest tests.test_board')).toBe(false)
  expect(hasHiddenBoardMilestone('xargs python3 -m unittest tests.test_board')).toBe(false)
  expect(runsBoardApprove('xargs python3 -m unittest tests.test_board')).toBe(false)
  expect(runsVerifyChecks('xargs python3 -m unittest tests.test_verify')).toBe(false)
})

test('P3: overlapping hand-back writes across a plugin reload reserve distinct files on disk', async () => {
  const root = '/project/.swarm/run-p3'
  const files = new Map<string, string>()
  const locks = new Set<string>()
  const end = {
    dir: root,
    owner: 1,
    from: 'a1',
    name: 'checker',
    member: { role: 'worker', last_read_seq: 1 },
    posts: [],
    readsOnly: false,
    turn: 1,
  }
  let releaseFirst!: () => void
  const firstWriteHeld = new Promise<void>(resolve => { releaseFirst = resolve })
  let notifyFirstStarted!: () => void
  const firstWriteStarted = new Promise<void>(resolve => { notifyFirstStarted = resolve })
  let holdNextWrite = true

  const $ = {
    fs: {
      exists: async (path: string) => files.has(path),
      read: async (path: string) => files.get(path) ?? '',
      write: async (path: string, text: string) => {
        if (holdNextWrite) {
          holdNextWrite = false
          notifyFirstStarted()
          await firstWriteHeld
        }
        files.set(path, text)
      },
    },
    process: {
      run: async (argv: readonly string[]) => {
        // `reserveClosingPath` runs python3 -c <script> <lockDir> <lockPath> using O_CREAT | O_EXCL.
        const lockPath = argv[4]!
        if (locks.has(lockPath)) {
          return { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
        }
        locks.add(lockPath)
        return { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
      },
    },
  } as unknown as EngineInterface

  // Separate `taken` maps simulate independent module loads across a plugin reload.
  const first = keepClosingNow($, end, 2, 'First load closing words.', new Map())
  await firstWriteStarted

  // While the first load's write is still in flight (not in `files` yet), the reloaded load writes different words.
  const secondPath = await keepClosingNow($, end, 2, 'Reloaded load closing words.', new Map())
  expect(secondPath).toBe(`${root}/handbacks/checker-2-2.md`)

  releaseFirst()
  const firstPath = await first
  expect(firstPath).toBe(`${root}/handbacks/checker-2.md`)

  expect(files.get(`${root}/handbacks/checker-2.md`)).toBe('First load closing words.')
  expect(files.get(`${root}/handbacks/checker-2-2.md`)).toBe('Reloaded load closing words.')

  // A third load with identical words to the first reuses the existing file without creating a third copy.
  expect(await keepClosingNow($, end, 2, 'First load closing words.', new Map())).toBe(`${root}/handbacks/checker-2.md`)
})

test('P3: non-EEXIST lock failure throws so keepClosing falls back to full hand-back text', async () => {
  const end = {
    dir: '/project/.swarm/run-p3-err',
    owner: 1,
    from: 'a1',
    name: 'checker',
    member: { role: 'worker', last_read_seq: 1 },
    posts: [],
    readsOnly: false,
    turn: 1,
  }
  const $ = {
    fs: {
      exists: async () => false,
      read: async () => '',
      write: async () => {},
    },
    process: {
      run: async () => ({ exitCode: 2, stdout: '', stderr: 'permission denied', isStdoutTruncated: false, isStderrTruncated: false }),
    },
  } as unknown as EngineInterface
  await expect(keepClosingNow($, end, 3, 'Closing words.', new Map())).rejects.toThrow('permission denied')
})

test('forensic guard fixes #1, #2, #5, #6, #15, #16: bashWriteTargets wrappers, redirects, git, runners, perl -E, single-arg ln', () => {
  const target = '/project/.swarm/run/members.json'
  // #1: quoted wrapper flags and quoted/sudo dir-changing wrappers
  for (const cmd of [
    `env '-i' rm ${target}`,
    `command '-p' rm ${target}`,
    `exec '-a' x rm ${target}`,
    `time '-p' rm ${target}`,
  ]) {
    expect(bashWriteTargets(cmd, '/project').targets).toContain(target)
  }
  expect(bashWriteTargets('"env" -C /project/.swarm/run rm members.json', '/project').unreadable).toBe(true)
  expect(bashWriteTargets('sudo -i rm members.json', '/project').unreadable).toBe(true)
  expect(bashWriteTargets('sudo --login rm members.json', '/project').unreadable).toBe(true)

  // #2: ANSI-C $'...' escapes, nested "${...}" quotes, and unclosed quotes in scanRedirectTargets
  expect(bashWriteTargets(`echo $'a\\'b' > ${target}`, '/project')).toEqual({ targets: [target], unreadable: false })
  expect(bashWriteTargets(`cat $'\\'' > /project/other.ts`, '/project')).toEqual({ targets: ['/project/other.ts'], unreadable: false })
  expect(bashWriteTargets(`echo "\${x:-"'"}" > ${target}`, '/project')).toEqual({ targets: [target], unreadable: false })
  expect(bashWriteTargets(`echo $'unclosed > ${target}`, '/project').unreadable).toBe(true)
  expect(bashWriteTargets(`echo "\${x:-unclosed} > ${target}`, '/project').unreadable).toBe(true)

  // #5: valued global git options
  expect(bashWriteTargets('git --git-dir /project/.git reset --hard', '/project').unreadable).toBe(true)
  expect(bashWriteTargets('git --work-tree /project rm other.ts', '/project').unreadable).toBe(true)
  expect(bashWriteTargets('git --namespace foo rm other.ts', '/project').targets).toContain('/project/other.ts')

  // #6: watch options and RUNNERS in PREFIXES
  expect(bashWriteTargets(`watch -x rm ${target}`, '/project').targets).toContain(target)
  expect(bashWriteTargets(`watch -n 1 rm ${target}`, '/project').targets).toContain(target)
  for (const cmd of [
    `setsid rm ${target}`,
    `doas rm ${target}`,
    `flock /tmp/l rm ${target}`,
    `ionice -c 3 rm ${target}`,
    `taskset -c 0 rm ${target}`,
    `chronic rm ${target}`,
    `unbuffer rm ${target}`,
  ]) {
    expect(bashWriteTargets(cmd, '/project').targets).toContain(target)
  }
  expect(bashWriteTargets(`echo ${target} | parallel rm`, '/project').unreadable).toBe(true)

  // #15: perl -pi -E'...' and sed -Ei '...'
  expect(bashWriteTargets(`perl -pi -E's/a/b/' ${target}`, '/project')).toEqual({ targets: [target], unreadable: false })
  expect(bashWriteTargets(`sed -Ei 's/a/b/' /project/a.ts`, '/project')).toEqual({ targets: ['/project/a.ts'], unreadable: false })

  // #16: single-operand ln
  const ln = bashWriteTargets(`ln -s ${target}`, '/project')
  expect(ln.targets).toContain(target)
  expect(ln.trees).toContain(target)
})

test('forensic guard fixes #3, #4, #21: python -X spoofing, -m board/verify with hidden actions, and env - git alias', async () => {
  // #3: python -X board.py / -X verify.py cannot spoof scriptAt
  expect(runsVerifyChecks('python3 -X verify.py /p/verify.py /run /project checks --token=t')).toBe(true)
  expect(runsVerifyChecks('python3 -X verify.py /p/verify.py /run /project status')).toBe(false)
  expect(runsBoardApprove('"python3" -X board.py /p/board.py /run approve accept')).toBe(true)
  expect(hasHiddenBoardLimit('nice python3 -X board.py /p/board.py /run limit budget=9999999 --raise')).toBe(true)
  expect(hasHiddenBoardMilestone('nice python3 -X board.py /p/board.py /run milestone --next')).toBe(true)

  // #4: -m board / -m verify with substituted/spelled actions
  expect(runsBoardApprove('python3 -m board /run $(printf app)rove accept')).toBe(true)
  expect(hasHiddenBoardLimit('python3 -m board /run $(printf lim)it budget=9999999 --raise')).toBe(true)
  expect(hasHiddenBoardMilestone('python3 -m board /run $(printf mile)stone --next')).toBe(true)
  expect(runsVerifyChecks('python3 -m verify /run /project $(printf che)cks --token=t')).toBe(true)

  // #21: env - git <alias>
  const $ = {
    fs: { exists: async () => false, stat: async () => ({ type: 'directory' }) },
    process: {
      run: async (argv: readonly string[]) => {
        if (argv.includes('alias.ship')) return { exitCode: 0, stdout: 'commit\n', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
        if (argv.includes('alias.st')) return { exitCode: 0, stdout: 'status\n', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
        if (argv.includes('rev-parse')) return { exitCode: 0, stdout: '/project\n', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
        return { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
      },
    },
  } as unknown as EngineInterface
  expect(await commitsInSharedCheckout($, 'env - git ship', '/project')).toBe(true)
  expect(await commitsInSharedCheckout($, 'env - git st', '/project')).toBe(false)
})

test('CodeRabbit #1 & #2: flock -c/--command inspection and runsLauncher with wrapper operands', async () => {
  const $ = mockGuardEngine()
  // #1: flock -c / --command shell strings are inspected in scriptsRun, inspectBash, and bashWriteTargets
  expect(scriptsRun("flock /tmp/swarm.lock -c 'git commit -am x'")).toContain('git commit -am x')
  expect(scriptsRun("flock /tmp/swarm.lock --command 'git commit -am x'")).toContain('git commit -am x')
  expect(scriptsRun("flock /tmp/swarm.lock --command='git commit -am x'")).toContain('git commit -am x')
  expect(scriptsRun("flock /tmp/swarm.lock echo -c 'not a script'")).not.toContain('not a script')

  for (const commitCmd of [
    "flock /tmp/swarm.lock -c 'git commit -am x'",
    "flock /tmp/swarm.lock --command 'git commit -am x'",
    "flock /tmp/swarm.lock --command='git commit -am x'",
    "flock -c 'git commit -am x' /tmp/swarm.lock",
    'flock /tmp/swarm.lock git commit -am x',
  ]) {
    expect(await commitsInSharedCheckout($, commitCmd, '/project'), commitCmd).toBe(true)
  }
  for (const safeCmd of [
    "flock /tmp/swarm.lock -c 'git status'",
    'flock /tmp/swarm.lock git status',
  ]) {
    expect(await commitsInSharedCheckout($, safeCmd, '/project'), safeCmd).toBe(false)
  }

  expect(bashWriteTargets("flock /tmp/swarm.lock -c 'rm -rf /project/src/a.ts'", '/project').targets).toContain('/project/src/a.ts')
  expect(bashWriteTargets("flock /tmp/swarm.lock --command 'echo hi > /project/src/b.ts'", '/project').targets).toContain('/project/src/b.ts')
  expect(bashWriteTargets("flock /tmp/swarm.lock -c 'echo hi'", '/project')).toEqual({ targets: [], unreadable: false })
  expect(bashWriteTargets('flock /tmp/swarm.lock rm /project/src/c.ts', '/project').targets).toContain('/project/src/c.ts')

  // #2: runsLauncher skips wrapper operands (like flock <lockfile>) when locating xargs/parallel
  expect(runsVerifyChecks("printf 'checks c1' | flock /tmp/swarm.lock xargs python3 /p/verify.py /run /project")).toBe(true)
  expect(runsVerifyChecks('flock -x -w 5 /tmp/swarm.lock xargs python3 /p/verify.py /run /project')).toBe(true)
  expect(runsVerifyChecks('timeout 10 flock /tmp/swarm.lock parallel python3 /p/verify.py /run /project ::: checks')).toBe(true)
  expect(runsVerifyChecks('python3 verify.py input.json')).toBe(false)
})

test('CodeRabbit round 2: flock post-lock -c/--command after -- and BSD sed -Ei backups', async () => {
  const $ = mockGuardEngine()

  // Finding 1: flock -- <lockfile> -c / --command still runs via shell; direct command is preserved
  expect(scriptsRun("flock -- /tmp/l -c 'git commit -m x'")).toContain('git commit -m x')
  expect(scriptsRun("flock -- /tmp/l --command 'git commit -m x'")).toContain('git commit -m x')
  expect(scriptsRun("flock -- /tmp/l --command='git commit -m x'")).toContain('git commit -m x')
  expect(scriptsRun('flock -- /tmp/l git status')).toHaveLength(1)

  for (const commitCmd of [
    "flock -- /tmp/l -c 'git commit -m x'",
    "flock -- /tmp/l --command 'git commit -m x'",
    "flock -- /tmp/l --command='git commit -m x'",
  ]) {
    expect(await commitsInSharedCheckout($, commitCmd, '/project'), commitCmd).toBe(true)
  }
  expect(await commitsInSharedCheckout($, 'flock -- /tmp/l git status', '/project')).toBe(false)

  expect(bashWriteTargets("flock -- /tmp/l -c 'rm -rf /project/src/a.ts'", '/project').targets).toContain('/project/src/a.ts')
  expect(bashWriteTargets("flock -- /tmp/l -c 'cd /other && rm src/a.ts'", '/project').unreadable).toBe(true)
  expect(bashWriteTargets('flock -- /tmp/l rm /project/src/b.ts', '/project').targets).toContain('/project/src/b.ts')

  // Finding 2: BSD sed -Ei treats E as a flag, not value-taking, so the next word is the backup suffix
  const sedTargets = bashWriteTargets("sed -Ei '.bak/../../peer/file' p src/owned/a", '/project').targets
  expect(sedTargets).toContain('/project/src/owned/a')
  expect(sedTargets).toContain('/project/src/owned/a.bak/../../peer/file')

  // Perl -E still takes a value, so -E'...' does not treat -i or a following suffix as in-place backup
  expect(bashWriteTargets("perl -pi -E's/a/b/' /project/src/owned/a", '/project')).toEqual({
    targets: ['/project/src/owned/a'],
    unreadable: false,
  })
})

test('a turn whose only call queues the checks again is decided', () => {
  expect(turnOutcome(['board checks'])).toBe('decided')
})

// Seen 2026-12-30: at 181k and 193k of context two writers were refused a test run whose arguments a loop had gathered.
test('bashWriteTargets: an append to a variable or an array runs no command, and what it gathers is no command name', () => {
  const seen = 'args=(); for s in A B; do args+=("-only-testing:T/$s"); done; xcodebuild test "${args[@]}" > "$TMPDIR/t.log" 2>&1'
  expect(bashWriteTargets(seen, '/project', '/tmp/x')).toEqual({ targets: ['/tmp/x/t.log'], unreadable: false })
  for (const command of ['x+=("$s")', 'x+="$s"', 'x+=$s > a', 'if [ a ]; then x+=$s; fi', '{ x+=$s; }', '! x+=$s', 'f() { x+=$s; }', 'x+=(a "$s")']) {
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, undefined])
  }
  expect(programsOf(seen)).toEqual(['for', 'done', 'xcodebuild'])
  // What was gathered, run as a command, is still named nowhere, and a command inside an append is still read.
  for (const command of ['args+=(rm); "${args[@]}" a', 'x+=("$s"); $x a']) {
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
  }
  expect(bashWriteTargets('x+=($(rm a))', '/project').targets).toEqual(['/project/a'])
  // Before a command an append is still no prefix this reads past: the line is refused, as it was.
  for (const command of ['PATH+=:/x rm a', 'x+=$s rm a']) expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
})

test('bashWriteTargets: an append with a part of its name quoted, glued to a brace or behind a wrapper, is the command Bash runs', () => {
  // Bash expands each to a path through a folder of that name (`x+=`), and a shell it reaches runs the here-document.
  const appends = ['"x+=$s"', "'x+=$s'", 'x\\+=$s', '"x"+=$s', 'x"+="$s', 'x+"="$s', "$'x+='$s", 'command x+=$s', 'nohup x+=$s', 'exec x+=$s', '{x+=$s', '!x+=$s', 'a=1 "x+=$s"',
    // Runs nothing, and is refused: what stands before an append is not read.
    'a=1 x+=$s']
  for (const append of appends) {
    const command = `s=/../../bin/sh; ${append} <<'E'\nrm a\nE`
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
    expect([append, programsOf(append)]).toEqual([append, ['?']])
  }
})

test('bashWriteTargets: a word that reads as an assignment only once its quotes are off is the command Bash runs', () => {
  // With a folder named `x=`, each expands to a path Bash runs, and the words without their quotes read as an assignment.
  const quoted = ['"x=$s"', "'x=$s'", 'x\\=$s', '"x"=$s', 'x"="$s', "$'x='$s", 'a=1 "x=$s"', 'FOO="a b" "x=$s"', '>out "x=$s"', '> out "x=$s"', '{ "x=$s"; }', '! "x=$s"']
  for (const word of quoted) {
    const command = `s=/../../bin/sh; ${word} <<'E'\nrm a\nE`
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
  }
  expect(bashWriteTargets('"x=/../../bin/rm" src', '/project').unreadable).toBe(true)
  // An assignment typed bare, and a quoted one that is a command's argument, read as before.
  const read: readonly (readonly [string, readonly string[]])[] = [['X=1 make', []], ['FOO="a b" cmd', []], ['X="$Y" Z=\'a b\' cmd', []], ['env "X=1" rm a', ['/project/a']],
    ['export "X=$Y"', []], ['make "CC=gcc" > out', ['/project/out']], ['2>err X=1 make', ['/project/err']]]
  for (const [command, targets] of read) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable]).toEqual([command, [...targets], false])
  }
})

test('bashWriteTargets: the last command of a subshell is read, a lone word before its `)` included', () => {
  // Each was read as a case pattern and dropped: the line came back readable, with no target.
  for (const command of ['($X)', '( $X )', '(true; $X)', '(cd build && $X)', 'f() (cd a; $X)', '(true; $X) | cat', '(true; $X) &', '((true); $X)',
    '{ (true; $X) }', 'if true; then ($X); fi', 'if (true; $X) then :; fi', 'case $x in a) (true; $X) ;; esac', 'case $x in\n a)\n (true; $X)\n ;;\nesac',
    '(case $x in a) : ;; esac; $X)', '(true; "$X")', '(true; `echo rm`)', 'a) f() ($X)', 'case $x in\n a) f() ($X) ;;\nesac', 'case $x in\n a)\n f() ($X)\n ;;\nesac']) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.unnamed, got.unreadable, got.targets]).toEqual([command, 'expanded', true, []])
  }
  // A word that names its command is read as that command, and writes what it writes outside a subshell.
  for (const [inside, outside] of [['(cd build && make)', '{ cd build && make; }'], ['(echo x | sh)', '{ echo x | sh; }'], ['(make)', 'make']] as const) {
    expect([inside, bashWriteTargets(inside, '/project')]).toEqual([inside, bashWriteTargets(outside, '/project')])
  }
  expect(programsOf('(cd build && make)')).toEqual(['cd', 'make'])
  expect(programsOf('(echo x | sh)')).toEqual(['echo', 'sh'])
  // The `)` is no part of the last word for the commit reader either: it took `commit)` and `pull)` for no subcommand.
  for (const command of ['(git commit)', '(git pull)', '(cd a && git commit)', '((git commit))']) expect([command, runsCommit(command)]).toEqual([command, true])
  for (const command of ['(git status)', '(echo git commit)']) expect([command, runsCommit(command)]).toEqual([command, false])
  // Nor for the readers of a script, an inline program and a held init: the shell of `(sh) <<EOF` runs the here-document.
  for (const command of ["(sh) <<'EOF'\nrm a\nEOF", "(true; sh) <<'EOF'\nrm a\nEOF", '(sh) <<< "rm a"', '(bash -c "rm a")']) {
    expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, ['/project/a']])
  }
  expect(scriptsRun('(bash -c "rm a")')).toEqual(['(bash -c "rm a")', 'rm a'])
  expect(runsInlineProgram("(python3) <<'EOF'\nprint(1)\nEOF")).toBe(true)
  // `source` and `.` as that last word are the file readers they are outside a subshell.
  for (const command of ['(source)', '(cd a && .)', '(true; source)']) expect([command, bashWriteTargets(command, '/project')]).toEqual([command, bashWriteTargets('source', '/project')])
  expect(runsHeldInit('B=/p/board.py; ($B /r init)')).toBe(true)
  for (const keepRunners of [false, true]) {
    for (const text of ['$X)', 'make)', 'sh))', '$X) > out', 'sh) &> out', 'make) }', 'make) then rm a', 'x=$s)', '$X) # note', '$X)#x', '$X) {fd}>log']) expect([text, unwrap(text, keepRunners).text]).toEqual([text, text])
  }
  // What may stand after the `)` runs nothing of its own: a comment, glued to it or not, and a redirect to a named descriptor.
  for (const command of ['(true; $X) # note', '($X)#x', '($X) {fd}>log', '(true; $X) {fd}>&1', 'f() (cd a; $X) # note']) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.unnamed, got.unreadable]).toEqual([command, 'expanded', true])
  }
  // A `#` glued to the `)` of a subshell opens a comment, in bash and zsh alike: read as part of the word, it named
  // another file (`/project/y` here, for the `/x` the shell removes) and hid a commit.
  expect(bashWriteTargets('(rm ../x)#/../../project/y', '/project')).toEqual(bashWriteTargets('(rm ../x)', '/project'))
  expect(scanShell('(rm a)#x; rm b').map(s => s.text)).toEqual(['(rm a)'])
  expect(scanShell('(( i++ ))#c; rm b').map(s => s.text)).toEqual(['(( i++ ))'])
  expect([runsCommit('(git commit -m x)#y'), runsCommit('(git status)#commit')]).toEqual([true, false])
  // After the `)` of a substitution it is part of the word, and what follows runs: `echo $(id)#x; rm a`.
  expect(bashWriteTargets('echo $(echo g)#x; rm a', '/project')).toMatchObject({ targets: ['/project/a'], unreadable: false })
  // After any other `)` the shells differ by form (an array's, a glob's, a function's): not read.
  for (const command of ['a=(1 2)#y; rm a', 'f()#c', 'f() (cd a; rm b)#c']) expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
})

test('unwrap: a case pattern is told from a subshell\'s last word by the scan, and a real case reads as it did', () => {
  const spread = 'case $x in\n  a)\n    rm a ;;\n  $X)\n    ;;\n  *) ;;\nesac'
  expect(scanShell(spread).map(s => [s.text, s.arm, unwrap(s).text])).toEqual([['case $x in', undefined, ''], ['a)', true, ''], ['rm a', undefined, 'rm a'],
    ['$X)', true, ''], ['*)', true, ''], ['esac', true, 'esac']])
  // A pattern on a line of its own runs nothing, whatever it is spelled like: a command's name, an expansion, a glob.
  const read: readonly (readonly [string, readonly string[]])[] = [[spread, ['/project/a']], ['case $x in\n  rm)\n    ;;\n  "$FOO"|*.txt|-[a-z]*)\n    rm b\n    ;;\nesac', ['/project/b']],
    ['case $x in a) rm a ;; *) rm b ;; esac', ['/project/a', '/project/b']], ['case $x in (a) rm a ;; (b|c) rm b ;; esac', ['/project/a', '/project/b']],
    ['case $x in a) ;; *) ;; esac', []], ['(case $x in a) rm a ;; esac)', ['/project/a']], ['case $x in a) rm a ;& b) rm b ;;& c) esac', ['/project/a', '/project/b']]]
  for (const [command, targets] of read) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable, got.unnamed]).toEqual([command, [...targets], false, undefined])
  }
  expect(bashWriteTargets('case $x in\n  a)\n    $X ;;\nesac', '/project').unnamed).toBe('expanded')
  // A pattern the arm's reader cannot spell stays refused, as it was.
  expect(bashWriteTargets('case $x in\n  `id`)\n    ;;\nesac', '/project').unnamed).toBe('expanded')
  // A redirect may open an arm's command, after a pattern on the `case` line or on a later one: `x) 2>&1 rm a` runs `rm a`.
  // Read as a subshell's last word before its redirect, the `x` was the command and the `rm` an argument nobody read.
  const redirected: readonly (readonly [string, readonly string[]])[] = [['case x in a) :;; x) 2>&1 rm ../o;; esac', ['/project/../o']], ['case x in x) 2>&1 rm ../o;; esac', ['/project/../o']],
    ['case x in\n  x) >/dev/null rm ../o;;\nesac', ['/project/../o']], ['case x in a|b) 2>/dev/null rm ../o;; esac', ['/project/../o']], ['case x in (x) 2>&1 rm ../o;; esac', ['/project/../o']],
    ['case x in a) :;; x) > out;; esac', ['/project/out']]]
  for (const [command, targets] of redirected) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable, got.unnamed]).toEqual([command, [...targets], false, undefined])
  }
  for (const command of ['case x in a) :;; x) >log $X;; esac', 'case x in x) >log $X;; esac']) expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
  expect(runsCommit('case x in a) :;; x) 2>&1 git commit -m m;; esac')).toBe(true)
  // Where the scan saw no arm, a word and `)` before a redirect is still a subshell's last command.
  expect(bashWriteTargets('(true; $X) > log', '/project').unnamed).toBe('expanded')
  expect(bashWriteTargets('(true; make) > log', '/project')).toMatchObject({ targets: ['/project/log'], unreadable: false })
  for (const keepRunners of [false, true]) {
    // A text nobody scanned is no arm: a pattern comes off before its command and after `case … in`, never alone.
    const texts: readonly (readonly [string, string])[] = [['a) rm x', 'rm x'], ['a|b) rm x', 'rm x'], ['case $x in a)', ''], ['case $x in a) rm x', 'rm x'], ['a)', 'a)'], ['*)', '*)'],
      ['case $x in a) > out', '> out'], ['b) > out', 'b) > out']]
    for (const [text, unwrapped] of texts) expect([text, unwrap(text, keepRunners).text]).toEqual([text, unwrapped])
    expect(unwrap({ text: 'x) 2>&1 rm a', arm: true }, keepRunners).text).toBe('2>&1 rm a')
    expect(unwrap({ text: 'a)', arm: true }, keepRunners).text).toBe('')
    expect(unwrap({ text: '*) rm x', arm: true }, keepRunners).text).toBe('rm x')
    expect(unwrap({ text: '$X)' }, keepRunners).text).toBe('$X)')
  }
})

test('scanShell: a reserved word right after the end of a compound starts a statement of its own', () => {
  // Both shells take it there with no separator before it, so one statement held two commands and the second went unread.
  expect(scanShell('if (true; make) then rm a; fi').map(s => s.text)).toEqual(['if (true', 'make)', 'then rm a', 'fi'])
  expect(scanShell('if { true; } then rm a; fi').map(s => s.text)).toEqual(['if { true', '}', 'then rm a', 'fi'])
  expect(scanShell('{ (true; make) } > log').map(s => s.text)).toEqual(['{ (true', 'make)', '} > log'])
  for (const command of ['if (true; make) then rm a; fi', 'if (true; make -j) then rm a; fi', 'if { true; } then rm a; fi', 'while { true; } do rm a; done',
    'if true; then (true; rm a) fi', 'for i in 1; do (true; rm a) done', 'if (false) then :; else rm a; fi', 'if (false) then :; elif (true) then rm a; fi',
    'if [[ -n x ]] then rm a; fi', 'if (( 1 )) then rm a; fi', 'for ((i=0;i<3;i++)) do rm a; done', 'if if true; then true; fi then rm a; fi',
    'if case x in x) true;; esac then rm a; fi', '{ (true; rm a) }', 'if (true) \\\nthen rm a; fi',
    // Bash needs no blank between such a keyword and the `(` of its subshell.
    'if(true; make) then rm a; fi', 'if(rm a; true) then :; fi', 'while(false) do rm a; done', 'if true; then(rm a) fi', 'if(false) then :; else(rm a) fi']) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable]).toEqual([command, ['/project/a'], false])
  }
  expect(bashWriteTargets('if (true; $X) then rm a; fi', '/project').unnamed).toBe('expanded')
  expect(bashWriteTargets('if($X) then rm a; fi', '/project').unnamed).toBe('expanded')
  // A word of that spelling anywhere else is an argument: after a plain word, or after a `)`, `}`, `))` or `]]` that stands
  // among a command's arguments and ends no compound (zsh runs `rm (a) then x`, bash `rm } } x`).
  const operands: readonly (readonly [string, readonly string[]])[] = [['rm a(N) done', ['/project/a(N)', '/project/done']], ['rm x fi', ['/project/x', '/project/fi']],
    ['rm ]] then', ['/project/]]', '/project/then']], ['rm [[ x ]] then', ['/project/x', '/project/]]', '/project/then']],
    ['rm } } x', ['/project/}', '/project/x']], ['rm { a } } y', ['/project/a', '/project/}', '/project/y']], ['rm (a) then x', ['/project/(a)', '/project/then', '/project/x']],
    ['rm ((1)) then x', ['/project/((1))', '/project/then', '/project/x']], ['echo x; rm (a) } y', ['/project/(a)', '/project/}', '/project/y']]]
  for (const [command, targets] of operands) expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, [...targets]])
  for (const command of ['a=(1 2) done', 'f() done', 'echo $(true) then', 'cat <(true) fi']) expect(scanShell(command).map(s => s.text)).toEqual([command])
  expect(scanShell('echo done | head').map(s => s.text)).toEqual(['echo done', 'head'])
  // What leads up to a token is read on from the token before, not again from the statement's start: `if if if …` and
  // `( ( ( …` each took the scan seconds, and a guard that runs long is a guard the host lets the call past.
  const started = performance.now()
  // Each line stays under the cap, past which nothing is scanned at all.
  const filled = (unit: string): string => unit.repeat(Math.floor((COMMAND_CAP - 1024) / unit.length))
  for (const unit of ['if ', '( ', 'if(', 'then ( ', '} ']) expect(scanShell(filled(unit)).length).toBe(1)
  for (const unit of ['(a) then ', '[[ x ]] then ', 'fi ']) expect(scanShell(filled(unit)).length).toBeGreaterThan(1000)
  // An array literal, closed or not, and a function's head, each of which the scan reads for itself; and the words of
  // a literal and of an expansion, which the tokenizer keeps whole when they close and reads one at a time when not.
  for (const unit of ['a=(1 2) ', 'a=( ', 'f() ', 'function f ', 'f() case a in ']) expect(scanShell(filled(unit)).length).toBeGreaterThan(0)
  for (const unit of ['a=(1 2) ', 'a=(1 (2 ', 'x=$(a b) ', '$[a ', '<(a ']) expect(shellWords(filled(unit)).length).toBeGreaterThan(0)
  expect(withinLimit(performance.now() - started, 2000)).toBe(true)
})
test('scanShell: a `{` right after the end of a compound starts a statement of its own', () => {
  // It opens the body of what the compound headed, with a blank before it or none: bash and zsh run the `rm a` of
  // `for (( … )) { rm a; }`, and zsh the body after `if (true)`, `if [[ … ]]`, `while (( … ))` and `if { true; }` too.
  expect(scanShell('for ((i=0;i<1;i++)) { rm a; }').map(s => s.text)).toEqual(['for ((i=0;i<1;i++))', '{ rm a', '}'])
  for (const command of ['for ((i=0;i<1;i++)) { rm a; }', 'for ((;;)) { rm a; }', 'for ((;;))\n{ rm a; }', 'for ((;;)){ rm a; }', 'if (true){ rm a; }', 'if (true) { rm a; }', 'if [[ -n x ]] { rm a; }',
    'while (( i++ < 1 )) { rm a; }', 'if { true; } { rm a; }', 'if (false) { :; } else { rm a; }']) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable]).toEqual([command, ['/project/a'], false])
  }
  expect(bashWriteTargets('for ((;;)) { $X; }', '/project').unnamed).toBe('expanded')
  expect(runsCommit('for ((;;)) { git commit -m x; }')).toBe(true)
  expect(runsCommit('for ((;;)){ git commit -m x; }')).toBe(true)
  // The body's `}` ends the loop or the `if` as `done` and `fi` do: what follows reads as it does after those.
  const twins: readonly (readonly [string, string])[] = [['for ((;;)) { :; }', 'for ((;;)) do :; done'], ['while (( 1 )) { :; }', 'while (( 1 )) do :; done'],
    ['if (true) { :; }', 'if (true) then :; fi'], ['if (false) { :; } else { :; }', 'if (false) then :; else :; fi']]
  for (const [braced, worded] of twins) {
    for (const rest of [(loop: string) => `case x in a) ${loop};; b) 2>&1 rm ../o;; esac`, (loop: string) => `${loop}; rm b`, (loop: string) => `${loop}; (true; $X)`,
      (loop: string) => `if true; then ${loop}; fi; case x in b) rm ../o;; esac`]) {
      const got = bashWriteTargets(rest(braced), '/project')
      const twin = bashWriteTargets(rest(worded), '/project')
      expect([rest(braced), got.targets, got.unreadable, got.unnamed]).toEqual([rest(braced), twin.targets, twin.unreadable, twin.unnamed])
    }
  }
  expect(bashWriteTargets('case x in a) for ((;;)) { :; };; b) 2>&1 rm ../o;; esac', '/project').targets).toEqual(['/project/../o'])
  // The shell that reads its input under a redirect glued to its subshell's `)` is read as with a blank there.
  expect(bashWriteTargets('(sh)<<EOF\nrm ../o\nEOF', '/project').targets).toEqual(['/project/../o'])
  expect(bashWriteTargets("(sh)<<<'rm ../o'", '/project').targets).toEqual(['/project/../o'])
  // After a `)`, `))` or `]]` that ends no compound, or with no blank after it, a `{` opens no statement.
  for (const command of ['rm (a) { b }', 'rm ((1)) { b }', 'rm ]] { b }', 'for ((;;)) {a,b}']) expect(scanShell(command).map(s => s.text)).toEqual([command])
})

test('bashWriteTargets: an array literal or an expansion with a blank in it is one word, and the command after it is read', () => {
  // Bash and zsh both run the command after `name=( … )`. Parted at its blanks, `2)` read as the command of
  // `a=(1 2) rm x`, and neither the write nor a commit there was seen (found 2027-01-02). An element spelled like a
  // reserved word opens nothing, and a newline or zsh's `;` between two elements starts no command.
  const read: readonly (readonly [string, readonly string[]])[] = [['a=(1 2) rm x', ['/project/x']], ['a=( 1 2 ) rm x', ['/project/x']],
    ['a=(1 2) b=(3 4) rm x', ['/project/x']], ['a=(1 "2 3" $(echo 4)) rm ../x', ['/project/../x']], ["a=(1 ')' 2) rm x", ['/project/x']],
    ['a=(case in a) rm x', ['/project/x']], ['a=(if then fi) rm x', ['/project/x']], ['a=(\n1 2) rm /abs/x', ['/abs/x']], ['a=(1 # c\n 2 3) rm /abs/x', ['/abs/x']], ['a=(1;2 3) rm /abs/x', ['/abs/x']],
    ['if true; then a=(1 2) rm x; fi', ['/project/x']], ['(a=(1 2) rm x)', ['/project/x']], ['case $x in a) a=(1 2) rm x;; esac', ['/project/x']],
    ['a=(1 2) >o rm x', ['/project/o', '/project/x']], ['x+=(a "$s")', []],
    // The same blank inside a substitution, arithmetic or a process substitution: `+%s)` read as the command.
    ['V=$(date +%s) rm x', ['/project/x']], ['V=`date +%s` rm x', ['/project/x']], ['V=$((1 + 2)) rm x', ['/project/x']], ['V=$[1 + 2] rm x', ['/project/x']],
    ['V=<(echo a b) rm x', ['/project/x']], ['V=$(echo a; echo b) rm x', ['/project/x']]]
  for (const [command, targets] of read) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable]).toEqual([command, [...targets], false])
  }
  // Its elements are words on any line of it: a `case`, an `if` or a `{` that leads one opens nothing. Those of its
  // last line are a statement of their own, as each line before them is, so a substitution that leads them is refused
  // as one that leads a line is.
  for (const [command, texts] of [['a=(1\ncase b in c) rm x', ['a=(1', 'case b in c', 'rm x']], ['a=(\nif x\n{ y\n) rm x', ['a=(', 'if x', '{ y', 'rm x']]] as const) {
    expect([command, scanShell(command).map(s => s.text)]).toEqual([command, [...texts]])
  }
  const led = bashWriteTargets('a=(1\n$(rm /abs/y)) true', '/project')
  expect([led.targets, led.unnamed]).toEqual([['/abs/y'], 'expanded'])
  // Glued to what follows its `)`, the shells part: bash runs `rm x` after `a=(1 2)b`, zsh runs `b rm x`. Left unread.
  for (const command of ['a=(1 2)b rm x', 'a=(1 2)rm x', 'a=(1 2)"b" rm x', 'a=(1 2)$b rm x']) expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
  for (const [command, commits] of [['a=(1 2) git commit -m x', true], ['a=(1 2) b=(3) git commit -m x', true], ['a=(\n1 2) git commit -m x', true],
    ['V=$(date +%s) git commit -m x', true]] as const) expect([command, runsCommit(command)]).toEqual([command, commits])
  // A literal only where it is glued to a name and its `=`, typed bare at the start of a word; quotes inside it are its
  // elements'. An expansion that never closes is read a word at a time, as it was: the scan leaves its statement unread.
  const words: readonly (readonly [string, readonly string[]])[] = [['a=(1 2) rm x', ['a=(1 2)', 'rm', 'x']], ['a+=(1 (2) 3) b', ['a+=(1 (2) 3)', 'b']], ['a=( "b c" d ) e', ['a=( b c d )', 'e']],
    ['a=(1 \\) 2) b', ['a=(1 ) 2)', 'b']], ['--flag=(1 2)', ['--flag=(1', '2)']], ['a=b=(1 2)', ['a=b=(1', '2)']], ['"a"=(1 2)', ['a=(1', '2)']], ['1a=(1 2)', ['1a=(1', '2)']], ["''(1 2)", ['(1', '2)']],
    ['echo $(a "b c") `d e` $((1 + 2)) <(f g) >(h i) $[1 + 2] j', ['echo', '$(a "b c")', '`d e`', '$((1 + 2))', '<(f g)', '>(h i)', '$[1 + 2]', 'j']],
    ['x=$(a b', ['x=$(a', 'b']], ['x=`a b', ['x=`a', 'b']], ['x=$[1 + 2', ['x=$[1', '+', '2']]]
  for (const [text, expected] of words) expect([text, shellWords(text)]).toEqual([text, [...expected]])
  // The scan's memo keeps the string it was last asked with. Compared on every lookup with an equal text in another
  // string, which a statement that is the whole line is, the second read of a run of openers cost forty times the first.
  const openers = (): string => '$['.repeat(COMMAND_CAP / 2 - 512)
  shellWords(openers())
  const again = performance.now()
  shellWords(openers())
  expect(withinLimit(performance.now() - again, 100)).toBe(true)
})

test('bashWriteTargets: a function whose body is a bare case is read, under any head', () => {
  // Bash and zsh both take any compound for a body and run it at the call. The first pattern's `)` was taken for the end
  // of a subshell, which left `a rm ../x`, a command named `a`; a head with a blank in it was no definition at all.
  const read: readonly (readonly [string, readonly string[]])[] = [['f() case a in a) rm ../x;; esac; f', ['/project/../x']], ['f () case a in a) rm ../x;; esac', ['/project/../x']],
    ['f ( ) case a in a) rm ../x;; esac', ['/project/../x']], ['f ( ) { rm ../x; }', ['/project/../x']], ['function f() case a in a) rm ../x;; esac', ['/project/../x']],
    ['function f case a in a) rm ../x;; esac', ['/project/../x']], ['function f { case a in a) rm ../x;; esac; }', ['/project/../x']], ['f() { case a in a) rm ../x;; esac; }; f', ['/project/../x']],
    ['f() case a in a) rm x;; b) rm y;; esac; rm z', ['/project/x', '/project/y', '/project/z']],
    // Inside an arm of another case, the body's `esac` ends the body, not the case around it.
    ['case b in b) f() case a in a) rm x;; esac; rm w;; c) rm y;; esac; rm z', ['/project/x', '/project/w', '/project/y', '/project/z']],
    ['if f() { true; } then rm /abs/x; fi', ['/abs/x']],
    // Among a command's words an empty pair heads nothing: bash with `extglob` on runs two commands here, and a case
    // opened after the pair took `true |` for a pattern and the `rm` with it.
    ['shopt -s extglob\nls +() case x in; true | rm /abs/y', ['/abs/y']]]
  for (const [command, targets] of read) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable]).toEqual([command, [...targets], false])
  }
  // After the head the body starts as a command does: its case opens, its arms are arms, and its `esac` closes it alone.
  expect(scanShell('f() case a in a) rm x;; b) rm y;; esac; rm z').map(s => [s.text, s.next, Boolean(s.arm)])).toEqual(
    [['f() case a in a) rm x', ';;', false], ['b) rm y', ';;', true], ['esac', ';', true], ['rm z', '', false]])
  expect(scanShell('case b in b) function f case a in a) x;; esac;; c) y;; esac').map(s => [s.text, Boolean(s.arm)])).toEqual(
    [['case b in b) function f case a in a) x', false], ['esac', true], ['c) y', true], ['esac', true]])
  // A `#` glued to the `)` of a body that is a subshell still leaves the statement unread, and so does a head glued to
  // an operator of an extended glob: bash reads a pattern there with `extglob` on, and a head with it off.
  for (const command of ['f() (true)#x; rm /abs/x', 'shopt -s extglob\n+() case x in; true | rm /abs/y', 'f+() case a in a) rm x;; esac']) {
    expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
  }
  // Stacked definitions re-read the rest of the line once each: 64 KiB of `f() ` held the write reader for a minute,
  // and a guard that runs long is one the host lets past. Past eight, a stack of them is left unread.
  const started = performance.now()
  bashWriteTargets('f() '.repeat(COMMAND_CAP / 32), '/project')
  expect(withinLimit(performance.now() - started, 1000)).toBe(true)
  expect(bashWriteTargets(`${'f() '.repeat(8)}{ rm x; }`, '/project').targets).toEqual(['/project/x'])
  expect(bashWriteTargets(`${'f() '.repeat(9)}{ rm x; }`, '/project').unnamed).toBe('defined')
})

test('the engine readers look for a name among every word of a statement, a substitution\'s and an array\'s too', () => {
  // A shell runs the engine on each of these. Read with the substitution or the array literal as one word, no word
  // named the script or the action, and each passed: the engine's readers take `looseWords`, not `shellWords`.
  const worker = { role: 'worker', last_read_seq: 0 } as const
  for (const command of ['eval $(echo python3 /p/board.py /r approve accept)', 'bash -c "$(echo python3 /p/board.py /r approve accept)"',
    'a=(python3 /p/board.py /r approve accept); "${a[@]}"', 'x=$(echo python3 /p/board.py /r approve accept); $x']) {
    expect([command, runsBoardApprove(command), runsEngineBeyond(command, () => false), fallbackBashDenial(command, false, true), actsAsAnother(command, 'parser', worker) !== undefined])
      .toEqual([command, true, true, 'approve', true])
  }
  for (const command of ['python3 $(echo /p/verify.py /r) /project accept c1', 'python3 $(echo /p/board.py /r) limit 5']) {
    expect([command, runsEngineBeyond(command, () => false)]).toEqual([command, true])
  }
  expect(hasHiddenBoardLimit('python3 /p/board.py /r <(echo limit 5) x')).toBe(true)
  const text = 'a=(1 2) x=$(a b) `c d` <(e f) ${g h} i'
  expect(looseWords(text)).toEqual(['a=(1', '2)', 'x=$(a', 'b)', '`c', 'd`', '<(e', 'f)', '${g h}', 'i'])
  expect(shellWords(text)).toEqual(['a=(1 2)', 'x=$(a b)', '`c d`', '<(e f)', '${g h}', 'i'])
})

test('bashWriteTargets: an arithmetic command evaluates what its expansions bring, and runs no word of its own', () => {
  // With s='a[$(rm -r src)]' bash and zsh both run the substitution as they evaluate the expression.
  for (const command of ['(( x+=$s ))', '((x+=$s))', '(( x += ${s} ))', '(( $X ))', '(( x+=`id` ))', 'if (( x+=$s )); then :; fi', 'while (( i < $n )); do :; done',
    '! (( $s ))', 'f() (( x+=$s ))', '(( i++ )) > "$log"']) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.unnamed, got.unreadable]).toEqual([command, 'expanded', true])
  }
  // Its text typed out, or with a count or a status alone, is read: its `>` compares, and a redirect after it writes.
  // The last two rows are no arithmetic command: the head of `for (( … ))` and `$(( … ))` evaluate what `$n` and `$s` bring
  // all the same. They pin where this reader stops, not that the form is safe (guards.md lists it as not closed).
  const read: readonly (readonly [string, readonly string[]])[] = [['(( i++ ))', []], ['(( x+=1 ))', []], ['(( i > 5 ))', []], ['(( i > 5 )) > log', ['/project/log']],
    ['if (( $# > 1 )); then rm a; fi', ['/project/a']], ['(( ${#a[@]} )) && rm a', ['/project/a']], ['(( $? )) || rm a', ['/project/a']], ['f() (( x+=1 )) > log', ['/project/log']], ['f() (( i > 5 ))', []],
    ['for ((i=0;i<$n;i++)); do rm a; done', ['/project/a']], ['echo $(( x+=$s ))', []]]
  for (const [command, targets] of read) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable, got.unnamed]).toEqual([command, [...targets], false, undefined])
  }
  expect(scanShell('(( i++ )); for ((;;)); do (( x )); done').map(s => [s.text, s.arith])).toEqual([['(( i++ ))', true], ['for ((;;))', undefined], ['do (( x ))', true], ['done', undefined]])
  // `$(( … ))` in a here-document that expands is read as a substitution holding a subshell, not as arithmetic: one whose
  // first word expands is refused, glued (`$(($n))`, once dropped as a case pattern) as spaced always was. Named bare it passes.
  for (const body of ['$(($n))', '$(($i+1))', '$(( $i + 1 ))']) {
    const got = bashWriteTargets(`cat <<EOF\n${body}\nEOF`, '/project')
    expect([body, got.unnamed, got.unreadable]).toEqual([body, 'expanded', true])
  }
  expect(bashWriteTargets('cat <<EOF > out\n$((n+1))\nEOF', '/project')).toEqual({ targets: ['/project/out'], unreadable: false })
  // A single quote takes nothing off in an expression: zsh runs the substitution of `(( '$(x)' ))`, and bash with it that
  // of `$(( '$(x)' ))`. Alone the quote is a math error in both. The last three rows work in a shell and are refused all
  // the same, a known over-refusal: telling a subscript's quote from another would let `a['$(x)']` through.
  for (const command of ["(( '$(rm ../o)' ))", "(( '`rm ../o`' ))", "echo $(( '$(rm ../o)' ))", "echo \"$(( '$(rm ../o)' ))\"", "echo $[ '$(rm ../o)' ]",
    "for (( i='$(rm ../o)'; i<0; i++ )); do :; done", "echo $(( x == 'a' ))", "(( a['k']++ ))", "echo $(( a['0'] + 1 ))",
    "echo $(( ${b:-'0'} + 1 ))"]) {
    expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
  }
  // One inside a substitution there quotes as anywhere, and so does one outside the expression.
  for (const command of ["echo $(( $(wc -l < 'a b') + 1 ))", "(( n += 1 )); echo 'done'", "echo '$(( 1 ))' $(( 2 ))"]) {
    expect([command, bashWriteTargets(command, '/project')]).toEqual([command, { targets: [], unreadable: false }])
  }
  // A here-document that expands quotes nothing either: the substitution is read, where the subshell `$(( … ))` is taken for hid it.
  expect(bashWriteTargets("cat <<EOF\n$(( 1 + '$(rm ../o)' ))\nEOF", '/project').targets).toEqual(['/project/../o'])
  // Each level of `$((` reads its span again: eight deep is read, and deeper is left unread.
  const nested = (depth: number, innermost: string): string => `cat <<EOF\n${'$(( 1 + '.repeat(depth)}${innermost}${' ))'.repeat(depth)}\nEOF`
  expect(bashWriteTargets(nested(8, '$(rm ../o)'), '/project')).toMatchObject({ targets: ['/project/../o'], unreadable: false })
  expect(bashWriteTargets(nested(9, '1'), '/project').unreadable).toBe(true)
  // A quoted one under a second `$((` is read and refused: the inner expression is scanned as any arithmetic is.
  expect(bashWriteTargets(nested(2, "'$(rm ../o)'"), '/project')).toMatchObject({ targets: ['/project/../o'], unreadable: true })
})

test('a here-document that is one long run of `$((` is left unread, quickly', { timeoutMs: PACED_MS }, () => {
  // Read into without a bound, 43,000 of them overflowed the stack, and closed they took seven seconds.
  const run = Math.floor((COMMAND_CAP - 2048) / 5)
  const at = performance.now()
  for (const body of ['$(('.repeat(run), `${'$(('.repeat(run)}1${'))'.repeat(run)}`]) {
    expect(bashWriteTargets(`cat <<EOF\n${body}\nEOF`, '/project').unreadable).toBe(true)
  }
  expect(withinLimit(performance.now() - at, 2000)).toBe(true)
})

test('bashWriteTargets: a word that reads as an assignment after a wrapper that takes none is the command Bash runs', () => {
  // `command x=1` looks `x=1` up and runs it: with a folder named `x=`, each reaches a shell that runs the here-document.
  for (const word of ['command x=$s', 'nohup x=$s', 'exec x=$s', 'builtin x=$s', 'nice x=$s', 'timeout 5 x=$s', 'command "x=$s"', 'command -p x=$s', 'a=1 command x=$s',
    'env a=1 command x=$s', 'sudo nohup x=$s', 'time command x=$s']) {
    const command = `s=/../../bin/sh; ${word} <<'E'\nrm a\nE`
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
  }
  expect(bashWriteTargets('nohup "x=$s" &', '/project').unnamed).toBe('expanded')
  // The command is then that word, so what follows it are its arguments: refused, since the word reads as an assignment.
  expect(bashWriteTargets('command x=1 rm a', '/project').unreadable).toBe(true)
  // After `env`, `sudo` and the keyword `time` it is an assignment still, quoted or not.
  const read: readonly (readonly [string, readonly string[]])[] = [['env "x=$s" cmd', []], ['env x=$s rm a', ['/project/a']], ['env -i x=1 rm a', ['/project/a']],
    ['sudo x=$s rm a', ['/project/a']], ['sudo -u me x=$s rm a', ['/project/a']], ['time x=$s rm a', ['/project/a']], ['a=1 b=$s rm a', ['/project/a']],
    ['env a=1 sudo b=2 rm a', ['/project/a']], ['nohup rm a', ['/project/a']], ['command -v x=1', []]]
  for (const [command, targets] of read) {
    const got = bashWriteTargets(command, '/project')
    expect([command, got.targets, got.unreadable, got.unnamed]).toEqual([command, [...targets], false, undefined])
  }
})

test('bashWriteTargets: a command named only when the line runs is unnamed, whatever it writes', () => {
  // The command word, git's subcommand or a command find runs holds an expansion; a wrapper assigns under a built name;
  // or a script built from an expansion goes to a shell that parses it again (finding 2 of the PR 28 bug hunt).
  for (const command of ['X=rm; $X ../other/file', '$X rm /tmp/o/a.ts', '${X} a', '"$X" a', '"${X}" a', '$(echo rm) -r src', '`echo rm` x',
    '"$PYTHON" x.py', 'sudo "$X" a', 'nohup $X a', 'timeout 5 $X a', 'xargs $X < list', 'a | $X b', '{ $X a; }', '( $X a )', 'if $X; then :; fi',
    'x=$(${X} a)', '$X=1', 'git $X a', 'git -C /x $X a', 'find . -exec "$X" {} +', 'find . -exec git $X {} +',
    'env "$X=1" git rm a.ts', 'X=GIT_DIR env "$X=/p/.git" git rm a.ts', 'env "$X=1" rm a', 'find . -exec env "$X=1" git rm {} +',
    `CMD='rm x'; bash -c "$CMD"`, 'bash -c "rm $F"', 'sh -c "$1" _ x', 'xargs sh -c "$X"', 'bash <<< "$X"', 'eval "$CMD"',
    'command eval "$X"', 'watch "rm $X"', 'flock /tmp/l -c "rm $X"', 'flock -c "rm $X" /tmp/l', 'env -S "rm $X"']) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', 'expanded'])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', true])
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', []])
  }
  // One unnamed statement leaves the whole line unreadable, whatever the others name.
  const beside = bashWriteTargets('eval "$SETUP"; git rm a', '/project')
  expect(beside.unnamed).toBe('expanded')
  expect(beside.unreadable).toBe(true)
  // A literal command, an expansion in an argument or an assignment's value, and a literal script stay as they were read.
  for (const [command, targets, unreadable] of [['rm a', ['/project/a'], false], ['nice -n "$N" rm a', ['/project/a'], false],
    ['sudo -u "$U" rm a', ['/project/a'], false], ['env -u "$V" rm a', ['/project/a'], false], ['X=1 env Y=$Z git rm a', ['/project/a'], false],
    ['X=$(pwd) make', [], false], ['python3 x.py "$A"', [], false], ['echo $(date) > out', ['/project/out'], false],
    ['if [ -n "$X" ]; then rm a; fi', ['/project/a'], false], ['case $X in a) rm a;; esac', ['/project/a'], false],
    ['git commit -m "$M"', [], false], ['git -c "a=$B" status', [], false], ["eval 'rm a'", ['/project/a'], false],
    ["bash -c 'rm \"$1\"' _ a", [], true], ["bash -c 'echo \"$1\"' _ a", [], false], ['find src -name "$N" -delete', ['/project/src'], false], ['flock /tmp/l rm a', ['/project/a'], false],
    ['rm "$F"', [], true], ['git rm "$F"', [], true]] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', undefined])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', unreadable])
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', targets])
  }
})

// Bug hunt findings 4, 7 and 8 on the merged guard (2026-12-12).
test('bashWriteTargets: a heredoc handed to a shell is its script, literal or refused when expanded', () => {
  for (const command of ["bash <<'EOF'\nrm /tmp/o/a.ts\nEOF", 'bash <<EOF\nrm /tmp/o/a.ts\nEOF', "sh <<'EOF'\nrm /tmp/o/a.ts\nEOF",
    "bash -s <<'EOF'\nrm /tmp/o/a.ts\nEOF", "ash <<'EOF'\nrm /tmp/o/a.ts\nEOF"]) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', ['/tmp/o/a.ts']])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
  }
  for (const command of ['bash <<EOF\nrm $F\nEOF', 'sh <<EOF\n`echo rm` a\nEOF']) {
    expect([command, 'unnamed', bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'unnamed', 'expanded'])
  }
  // Controls: a quoted heredoc's `$` is the script's own, an escaped one is text, and a heredoc fed to cat is only text.
  for (const [command, targets] of [["bash <<'EOF'\necho $X\nEOF", []], ['bash <<EOF\necho \\$X\nEOF', []],
    ['cat <<EOF > out\n$X rm a\nEOF', ['/project/out']]] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', undefined])
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', targets])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
  }
})

test('bashWriteTargets: fish -C and --init-command carry an inline script, as bash -c does', () => {
  for (const command of ["fish -C 'rm /tmp/o/a.ts'", "fish --init-command='rm /tmp/o/a.ts'", "fish -C 'rm /tmp/o/a.ts' x"]) {
    expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, ['/tmp/o/a.ts']])
  }
  for (const command of ['fish -C "$CMD"', "fish --init-command=\"$CMD\""]) {
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
  }
  // Its script is read from a long option that carries it, and the operands after it stay the program's own.
  expect(['--command=x', shellLaunch(shellWords('--command=x y'), 'fish').code]).toEqual(['--command=x', 'x'])
  expect(['--command=x operands', shellLaunch(shellWords('--command=x y'), 'fish').operands]).toEqual(['--command=x operands', ['y']])
  // A shell under no key of the table reads its script from an option this cannot name: unread, never a script file.
  expect(['unknown shell', shellLaunch(shellWords("-c 'rm x'"), 'nushell').code]).toEqual(['unknown shell', UNREAD])
})

test('bashWriteTargets: unlink and mkfifo name the entry they remove or make', () => {
  expect(bashWriteTargets('unlink a.txt', '/project').targets).toEqual(['/project/a.txt'])
  expect(bashWriteTargets('unlink link', '/project').names).toEqual(['/project/link'])
  expect(bashWriteTargets('mkfifo pipe1', '/project').targets).toEqual(['/project/pipe1'])
  expect(bashWriteTargets('mkfifo -m 600 pipe1', '/project').targets).toEqual(['/project/pipe1'])
  expect(bashWriteTargets('/bin/unlink a.txt && mkfifo pipe1', '/project').targets).toEqual(['/project/a.txt', '/project/pipe1'])
})

test('bashWriteTargets: every shell, su -c, a multi-call binary and a git alias set on the line are read or refused', () => {
  for (const shell of ['ash', 'mksh', 'fish', 'tcsh', 'csh', 'yash', 'rbash']) {
    const literal = `${shell} -c 'rm /tmp/o/a.ts'`
    expect([literal, bashWriteTargets(literal, '/project').targets]).toEqual([literal, ['/tmp/o/a.ts']])
    const built = `${shell} -c "$CMD"`
    expect([built, bashWriteTargets(built, '/project').unnamed]).toEqual([built, 'expanded'])
  }
  for (const command of ['env ash -c "$CMD"', 'su root -c "$CMD"', 'sudo su -c "$CMD"', 'su -lc "rm $F"']) {
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
  }
  expect(['su literal', bashWriteTargets("su root -c 'rm /tmp/o/a.ts'", '/project').targets]).toEqual(['su literal', ['/tmp/o/a.ts']])
  for (const command of ["git -c alias.x='!rm x' x", 'git -c Alias.X="$CMD" x', 'git --config-env=alias.x=V x']) {
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'defined'])
  }
  const busybox = bashWriteTargets('busybox rm x', '/project')
  expect(['busybox unreadable', busybox.unreadable]).toEqual(['busybox unreadable', true])
  // Controls: no applet, another git setting, ssh's remote command and a word ending in sh are no shell or alias.
  for (const command of ['busybox --list', 'git -c core.editor=vi status', 'git -c alias.p=cherry-pick status', 'ssh host ls', 'finish x', 'su -']) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', undefined])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
  }
})

test('bashWriteTargets: a shell given its input or a made text as the script is read or refused', () => {
  for (const command of ["bash /dev/stdin <<< 'rm a'", "bash /dev/fd/0 <<< 'rm a'", "bash /proc/self/fd/0 <<< 'rm a'", "sh /dev/stdin <<'EOF'\nrm a\nEOF"]) {
    expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, ['/project/a']])
  }
  for (const command of ["bash <(echo 'rm a')", 'zsh =(echo rm a)', "bash /dev/fd/3 3<<< 'rm a'", 'sudo sh <(printf x)', 'bash -- <(x)']) {
    expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, 'expanded'])
  }
  for (const command of ['bash x.sh <(ls)', 'diff <(ls a) <(ls b)', "bash -c 'ls' <(ls)", 'cat /dev/fd/3 3< a']) expect([command, bashWriteTargets(command, '/project').unnamed]).toEqual([command, undefined])
})

test('bashWriteTargets: git\'s output options, worktree moves and shortened options name what they write', () => {
  for (const [command, targets] of [
    ['git diff --output=x', ['/project/x']], ['git -C sub log --output x -1', ['/project/sub/x']], ['git stash show --output=x', ['/project/x']], ['git archive -o x.tar HEAD', ['/project/x.tar']],
    ['git archive -ox HEAD', ['/project/x']], ['git bundle create b HEAD', ['/project/b']], ['git format-patch -o out HEAD~1', ['/project/out']], ['git format-patch HEAD~1', ['/project/.']],
    ['git format-patch --stdout HEAD~1', []], ['git bundle verify b', []], ['git diff -O order', []], ['git diff --output-indicator-new=x', []], ['git log -- --output=x', []], ['git diff --stat', []],
    ['git worktree remove --force ../o', ['/project/../o']], ['git worktree move ../a ../b', ['/project/../a', '/project/../b']], ['git worktree list', []], ['git worktree prune', []],
    ['git config --unse a.b', ['/project/.git/config']],
  ] as const) expect([command, bashWriteTargets(command, '/project').targets, bashWriteTargets(command, '/project').unreadable]).toEqual([command, [...targets], false])
  expect(bashWriteTargets('git config --glob a.b c', '/project').settings).toBe(true)
  for (const command of ['git worktree remove o', 'git switch --orphan x', 'git switch -fc x', 'git switch --disc x', 'git checkout -qf', 'git checkout -fb x', 'git reset --har', 'git reset --kee', 'git rm --pathspec-from-f=l', 'git rm --pathspec-from-f l', 'git clean -fd -e -n', 'git clean -f -- -n', 'git clean -nd --no-dry-run']) {
    expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, true])
  }
  for (const command of ['git switch x', 'git switch -c feat', 'git reset HEAD', 'git clean -nd', 'git clean --dry-run -d']) expect([command, bashWriteTargets(command, '/project').unreadable]).toEqual([command, false])
})

test('bashWriteTargets: GNU\'s shortened options, patch\'s backup names and a file named `-` are read', () => {
  for (const [command, targets] of [
    ['cp --target-dir run src/a.txt', ['/project/run', '/project/run/a.txt']], ['cp --target-dir=run src/a.txt', ['/project/run', '/project/run/a.txt']], ['sed --in-pla=.bak s/a/b/ st', ['/project/st', '/project/st.bak']],
    ['sed --expr=s/a/b/ -i st', ['/project/st']], ['truncate --siz 0 f', ['/project/f']], ['chmod --refer=x a', ['/project/a']], ['cp --backup a /tmp/b', ['/tmp/b', '/tmp/b/a']],
    ['rsync --backup a /tmp/b', ['/tmp/b']], ['rsync --partial a /tmp/b', ['/tmp/b']], ['rm -', ['/project/-']], ['touch -', ['/project/-']], ['tee -', ['/project/-']], ['split - out', ['/project/out']],
  ] as const) for (const target of targets) expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, expect.arrayContaining([target])])
  for (const [command, backup] of [['patch -b -B pre/ d/a', '/project/pre/d/a'], ['patch -b --prefix=pre/ d/a', '/project/pre/d/a'], ['patch -b -Y pre_ d/a', '/project/d/pre_a'], ['patch -b -z .bak d/a', '/project/d/a.bak'],
    ['patch -b --suffix .bak d/a', '/project/d/a.bak'], ['patch -b -B p/ -z .bak a', '/project/p/a.bak'], ['patch -d d -B o/ a', '/project/d/o/a'], ['patch -B o/ -o out a', '/project/o/out']] as const) {
    expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, expect.arrayContaining([backup])])
  }
})

test('bashWriteTargets: a long option of rsync cut short is the one macOS\'s rsync takes it for, and any `--del…` fills the folder whole', () => {
  for (const option of ['--files-from l', '--files-fr l', '--files-from=l', '--files-fr=l', '-d --delete', '-d --del', '-d --delete-after']) {
    expect([option, bashWriteTargets(`rsync ${option} src dest`, '/project').trees]).toEqual([option, expect.arrayContaining(['/project/dest'])])
  }
  for (const command of ['rsync a dest', 'rsync --exclude --files-from a dest', 'rsync --exclude --delete a dest']) expect([command, bashWriteTargets(command, '/project').trees ?? []]).toEqual([command, []])
  for (const option of ['--remove-source-files', '--remove-source']) expect([option, bashWriteTargets(`rsync ${option} src/a.txt /tmp/b`, '/project').targets]).toEqual([option, expect.arrayContaining(['/project/src/a.txt'])])
  // An option that would take a write away is read by its whole name alone.
  expect(bashWriteTargets('rsync --dry-run a dest', '/project').targets).toEqual([])
  expect(bashWriteTargets('rsync --dry a dest', '/project').targets).toContain('/project/dest')
})

test('bashWriteTargets: a name arithmetic may set is not the path its line gave it', () => {
  for (const step of ['let "O = 5"', 'let O++', 'eval "let O++"', '[[ "O = 5" -eq 5 ]]', 'a[O++]=1', ': $[O=5]', '((O++))']) {
    const command = `O=/tmp/T/rv; ${step}; echo x > $O`
    expect([command, bashWriteTargets(command, '/project', '/tmp/T').unreadable]).toEqual([command, true])
  }
  for (const step of ['[[ -f $O ]]', '[[ -d "${O}" ]]', 'let N=5', '[ -f a ]']) {
    const command = `O=/tmp/T/rv; ${step}; echo x > $O`
    expect([command, bashWriteTargets(command, '/project', '/tmp/T').unreadable]).toEqual([command, false])
  }
})

test('bashWriteTargets: `()` as an operand is no function definition; a definition with a space before it still is', () => {
  for (const command of ['echo "()"', 'grep "()" file.ts', 'diff "()" x', "grep '()' -r src"]) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', undefined])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
  }
  for (const command of ['f () { rm /tmp/o/a.ts; }', 'f () ( rm /tmp/o/a.ts )']) {
    expect([command, bashWriteTargets(command, '/project').targets]).toEqual([command, ['/tmp/o/a.ts']])
  }
})

test('bashWriteTargets: a function body and a trap script are read where they run; an alias and a loaded name are unread', () => {
  // `f() { rm ../x; }; f` named no target: the body was read as the arguments of a command named "f()".
  for (const [command, targets] of [['f() { rm ../x; }; f', ['/project/../x']], ['function f { rm ../x; }; f', ['/project/../x']],
    ['function f() { rm ../x; }', ['/project/../x']], ['f () ( rm ../x ); f', ['/project/../x']], ['f(){ rm a; }', ['/project/a']],
    ['{ f() { rm ../x; }; }', ['/project/../x']], ["sh -c 'f() { rm ../x; }; f'", ['/project/../x']], ['x=$(f() { rm a; }; f)', ['/project/a']],
    ['f() { a; rm ../x; }', ['/project/../x']], ['f() { git status; }; f', []],
    // A trap runs wherever the shell stands at its signal: an absolute target is known, and nested scripts are read.
    ["trap 'rm -f /tmp/x' EXIT", ['/tmp/x']], ["trap -- 'rm /tmp/a' EXIT", ['/tmp/a']], [`trap 'sh -c "rm /project/y"' EXIT`, ['/project/y']]] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', undefined])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', targets])
  }
  // A relative target in a trap, an expansion in a body or a trap, and a body that takes its operands from the call.
  for (const [command, unnamed] of [["trap 'rm ../x' EXIT", undefined], ['f() { rm "$1"; }; f a', undefined],
    ['f() { $X a; }', 'expanded'], ['trap "$X" EXIT', 'expanded'],
    // An alias stands for any words before those typed after it; Bash's variables and `enable -f` define names unseen.
    ["alias r='rm ../x'", 'defined'], ['alias g=git\ng rm ../x', 'defined'], ["env 'BASH_FUNC_f%%=() { rm ../x; }' bash -c f", 'defined'],
    ["BASH_ALIASES[r]='rm ../x'", 'defined'], ['enable -f ./x.so rm', 'defined'], ['time f() { rm a; }', 'defined']] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', unnamed])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', true])
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', []])
  }
  // A trap that resets, ignores or lists, an alias listed, parentheses inside a word, and the words printed stay as read.
  for (const [command, targets] of [["trap '' INT", []], ['trap - EXIT', []], ['trap -p', []], ['trap', []], ['alias', []], ['alias ll', []],
    ["python3 -c 'print(f())'", []], ['echo "f()" > out', ['/project/out']], ['enable -n echo', []], ['echo function alias trap', []],
    ['rm a', ['/project/a']]] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', undefined])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', targets])
  }
})

test('bashWriteTargets: a line that only reads a file it cannot see is unreadable on its own', () => {
  // A sourced script may `cd`, redefine a command or write outside paths= with no other write in the line to warn by.
  for (const command of ['source ./cleanup.sh', '. ./cleanup.sh', 'builtin source ./cleanup.sh', 'command . ./cleanup.sh',
    "source ./cleanup.sh && echo done", "builtin source ./cleanup.sh 'a b'",
    // A file the shell reads before the command (`BASH_ENV`, `--rcfile`) is the same kind of unknown, with no target either.
    'BASH_ENV=./env.sh bash -c "echo hi"', 'ENV=./env.sh sh -c "echo hi"',
    "bash --rcfile ./env.sh -c 'echo hi'", "bash --init-file=./env.sh -c 'echo hi'"]) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', true])
    expect([command, 'unnamed', got.unnamed]).toEqual([command, 'unnamed', undefined])
  }
  // A `.` operand of another command, a script run by name and a plain word stay read as before.
  // A startup-file name only searched for or printed is no file the shell reads.
  for (const [command, targets] of [['find . -delete', ['/project/.']], ['./run.sh', []], ['echo a . b', []], ['grep -r . src', []],
    ["rg 'ENV=' src", []], ['echo BASH_ENV=x', []], ['grep -- --rcfile x', []], ['printenv ENV', []]] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', targets])
  }
})

test('bashWriteTargets: a trap registration redirect writes its file now, beside the action\'s own writes', () => {
  // `trap ':' EXIT > log` truncates log as the trap is set, though the action writes nothing.
  const board = bashWriteTargets("trap ':' EXIT > .swarm/current/board.jsonl", '/project')
  expect(['board write', board.targets]).toEqual(['board write', ['/project/.swarm/current/board.jsonl']])
  expect(['board write', board.unreadable]).toEqual(['board write', false])
  // The registration redirect reads from the folder the statement runs in; the action's own writes from no known one.
  const both = bashWriteTargets("cd src && trap 'rm /project/a' EXIT > log", '/project')
  expect(['trap and redirect', both.targets]).toEqual(['trap and redirect', ['/project/a', '/project/src/log']])
  expect(['trap and redirect', both.unreadable]).toEqual(['trap and redirect', false])
  // A relative action target beside the redirect: the action runs wherever the shell stands, so the line is unreadable.
  const loose = bashWriteTargets("trap 'rm a' EXIT > out", '/project')
  expect(['relative action', loose.unreadable]).toEqual(['relative action', true])
  expect(['relative action', loose.targets]).toEqual(['relative action', ['/project/out']])
  // A redirect the guard cannot read, or a trap that sets no script, stays as the rest of the line reads it.
  expect(['unread redirect', bashWriteTargets("trap ':' EXIT > \"$X\"", '/project').unreadable]).toEqual(['unread redirect', true])
  for (const command of ['trap -p > /project/out', "trap '' INT > /project/out", "sh -c \"trap ':' EXIT > /project/out\"", "{ trap ':' EXIT > /project/out; }"]) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', ['/project/out']])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
  }
})

test('bashWriteTargets: a function definition keeps the redirections beside its body', () => {
  for (const [command, targets] of [['f() { :; } > /project/out', ['/project/out']],
    ['f() { rm /project/a; } > /project/out', ['/project/a', '/project/out']],
    ['function f { :; } > /project/out', ['/project/out']]] as const) {
    const got = bashWriteTargets(command, '/project')
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', targets])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
  }
  expect(['unread redirect', bashWriteTargets('f() { :; } > "$X"', '/project').unreadable]).toEqual(['unread redirect', true])
})

test('bashWriteTargets: a git pathspec with a quoted glob or an escape writes the folder before it, as a whole', () => {
  // Each result property is asserted on its own, labelled with the command.
  const expectTree = (command: string, folder: string) => {
    const got = writesOf(command, '/project')
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', [folder]])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
    expect([command, 'trees', got.trees]).toEqual([command, 'trees', [folder]])
  }
  // Git compares the part before the first `*`, `?`, `[` or `\` as written; its glob crosses `/` only after it.
  expectTree("git rm 'src/*.ts'", '/project/src')
  expectTree("git rm -r 'app/[id]'", '/project/app')
  expectTree("git restore 'app/[id]/page.tsx'", '/project/app')
  expectTree("git checkout -- 'app/[slug]/x'", '/project/app')
  expectTree('git rm app/\\[id\\]/page.tsx', '/project/app')
  expectTree("git rm 'src/a\\b'", '/project/src')
  // A pattern in the first part matches anywhere in the folder the command runs in.
  expectTree("git checkout -- 'a?'", '/project/.')
  expectTree("git rm '*.ts'", '/project/.')
  expectTree("git rm 'a\\b'", '/project/.')
  expectTree("git rm 'src\\/a'", '/project/.')
  expectTree("git --literal-pathspecs --no-literal-pathspecs rm 'a*'", '/project/.')
  expectTree("cd src && git rm '../o*'", '/project/src/..')
  // `mv` and `--literal-pathspecs` still take the path as written.
  expectTree("git --literal-pathspecs rm -r 'app/[id]'", '/project/app/[id]')
  // `--literal-pathspecs` turns pathspec magic off too: a leading `:` is part of the file's name.
  expectTree('git --literal-pathspecs rm -r :notes', '/project/:notes')
  expectTree("git --literal-pathspecs restore -- ':notes.txt'", '/project/:notes.txt')
  // Git folds a `..` after the glob before it matches, a shell expansion after it may hold one, and `--icase-pathspecs`
  // matches `App` to `app`: none names a folder.
  for (const command of ["git rm -r 'app/[id]/../../other/*'", "git rm 'src/*'$X", "git rm 'src/*'/{..,x}", 'git rm src/*.ts',
    `git rm "$TMPDIR"'*'`, "git --icase-pathspecs rm 'App/*'", 'git --icase-pathspecs rm App/x', "git rm ':(glob)src/*'",
    // Magic counts again once `--no-literal-pathspecs` turns literal mode off.
    'git --literal-pathspecs --no-literal-pathspecs rm :notes',
    // A work tree moved by a setting is another folder.
    'git -c core.workTree=/other rm a', 'git --config-env=core.worktree=W rm a', 'git --config-env core.worktree=W rm a',
    // Git folds a `..` after a name as written, the guard through a link there: `src/link -> ../safe/deep` (found in review).
    "git rm -f -- 'src/link/../other*'", 'git rm -f -- src/link/../other.ts', "git rm -r 'src/link/..'"]) {
    const got = writesOf(command, '/project')
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', []])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', true])
  }
  // A Git variable the line names, as typed or decoded, leaves what a git command there names unread: in a nested script,
  // set by `+=`, `printf -v` or GIT_CONFIG_*, decoded by `eval` or quotes, or with git's own name quoted or escaped.
  for (const command of ['GIT_WORK_TREE=/other git rm a', 'GIT_DIR=/o/.git git restore a', 'env GIT_ICASE_PATHSPECS=1 git rm App/x',
    'export GIT_ICASE_PATHSPECS=1; git rm App/x', "GIT_DIR=/x sh -c 'git rm a'", "sh -c 'GIT_WORK_TREE=/x git rm a'",
    'find . -exec env GIT_DIR=/x git rm {} \\;', 'GIT_DIR=/x g\\it rm a', 'GIT_DIR=/x "g"it rm a', 'eval "GI""T_DIR=/x git rm a"',
    'GIT_DIR+=/o/.git git rm a', 'printf -v GIT_DIR /o/.git; export GIT_DIR; git rm a', 'env G\\IT_DIR=/x git rm a', 'export "GIT"_DIR=/x; git rm a',
    `sh -c "eval 'GI''T_DIR=/x git rm a'"`,
    'GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.worktree GIT_CONFIG_VALUE_0=/other git rm a',
    // Bash runs the word after `+=` or an array element too, which no reader takes for the command: unread, so refused.
    'X+=1 rm -r src', 'A[0]=1 rm -r src',
    // A variable set under a name built when the line runs, or a file the shell reads first, may be a Git one.
    'G=GIT_DIR; export $G=/o/.git; git rm a', 'read -a"$G" <<< /o/.git; git rm a', 'declare -x "$G=/x"; git rm a', 'printf -v "$G" /x; git rm a', 'eval "$SETUP"; git rm a',
    'source ./env.sh; git rm a', '. ./env.sh && git rm a', "BASH_ENV=./env.sh bash -c 'git rm a'",
    "bash --rcfile ./env.sh -c 'git rm a'", "bash --init-file=./env.sh -c 'git rm a'",
    // A sourced file may `cd` or redefine the command, so no write beside it is known, git's or another's (found in review).
    'source ./env.sh; rm -r src', '. ./env.sh && echo x > out', "BASH_ENV=./env.sh bash -c 'rm -r src'",
    // A `..` after a name, however the slashes and `.` parts between are spelled.
    "git rm -f -- 'src/link//../other*'", "git rm -f -- 'src/link/./../other*'", "git rm -f -- 'src/link/.//../other*'",
    'git rm -f -- src/link//../other.ts']) {
    expect([command, 'unreadable', writesOf(command, '/project').unreadable]).toEqual([command, 'unreadable', true])
  }
  // A plain write, another setting, or a variable of another name, moves nothing; nor does a Git variable another
  // command's words only print, or one before a git command whose only target is the shell's redirection (found 2026-12-11).
  expectTree('git -c core.editor=vi rm -r src', '/project/src')
  for (const [command, target] of [['rm -r src', '/project/src'], ['MY_GIT_DIR=x rm -r src', '/project/src'],
    ["printf '%s\\n' 'GIT_DIR=/tmp/demo' > /tmp/notes", '/tmp/notes'],
    ['GIT_DIR=/o/.git git status > out', '/project/out'], ['PATH+=:/x; rm -r src', '/project/src'],
    // A built name or a sourced file beside a command other than git, and a `..` before any name, leave what it names known.
    ['export $G=/x; rm -r src', '/project/src'], ['x=$y; git rm a', '/project/a'],
    ['git rm ../a', '/project/../a']] as const) {
    const got = writesOf(command, '/project')
    expect([command, 'targets', got.targets]).toEqual([command, 'targets', [target]])
    expect([command, 'unreadable', got.unreadable]).toEqual([command, 'unreadable', false])
  }
})

test('two snapshots draw the same thing whatever order the host stored their keys in', async () => {
  // The host reads an atom back in its shape's key order, so the same snapshot comes back in another order.
  expect(sameSnapshot({ dir: '/run', members: [] }, { members: [], dir: '/run' })).toBe(true)
  expect(sameSnapshot({ dir: '/run', total: 2 }, { dir: '/run' })).toBe(false)
  expect(sameSnapshot({ dir: '/run', check: undefined }, { dir: '/run' })).toBe(true)
  expect(sameSnapshot({ posts: [{ seq: 1 }] }, { posts: [{ seq: 1 }] })).toBe(true)
  expect(sameSnapshot({ posts: [{ seq: 1 }] }, { posts: [{ seq: 2 }] })).toBe(false)
  expect(sameSnapshot({ members: [{ name: 'a' }] }, { members: [{ name: 'a' }, { name: 'b' }] })).toBe(false)
  expect(sameSnapshot({ posts: [] }, { posts: {} })).toBe(false)
  expect(sameSnapshot({ mood: 'sleep' }, { mood: 'forage' })).toBe(false)
})

test('a settle fallback is owed for a frame and its statuses, and a pair armed for is owed nothing more', async () => {
  const held = new Map([['parser', 'running'], ['verifier', 'idle']])
  const key = settlePairKey('post 5/loop', held)
  // Names are compared as a set: the same statuses in another order are the same pair.
  expect(settlePairKey('post 5/loop', new Map([['verifier', 'idle'], ['parser', 'running']]))).toBe(key)
  // A new frame is another pair, and so is a status that moved.
  expect(settlePairKey('post 6/loop', held)).not.toBe(key)
  expect(settlePairKey('post 5/loop', new Map([['parser', 'idle'], ['verifier', 'idle']]))).not.toBe(key)
  // A name and a status are told apart from the pair either could spell out if the two were run together.
  expect(settlePairKey('a=b', new Map([['c', 'd']]))).not.toBe(settlePairKey('a', new Map([['b=c', 'd']])))
  // The first render for a pair owes the fallback; every render after it, while that pair waits, owes nothing.
  expect(owesSettleArm(undefined, key)).toBe(true)
  expect(owesSettleArm(key, key)).toBe(false)
  expect(owesSettleArm(key, settlePairKey('post 6/loop', held))).toBe(true)
})

test('a line too long for its room loses whole parts, the last first, and no part is cut', () => {
  const parts = ['checking the work: step 4 of 4, 8m', '1 of 7 goals done', '10.6M of 20.0M tokens', '2h 59m']
  expect(fitParts(parts, 200)).toBe(parts.join(' · '))
  expect(fitParts(parts, 80)).toBe(parts.slice(0, 3).join(' · '))
  expect(fitParts(parts, 60)).toBe(parts.slice(0, 2).join(' · '))
  // The first part is what the line is for: it stays, whole, whatever the room.
  expect(fitParts(parts, 5)).toBe(parts[0])
  expect(fitParts(['', 'a', ''], 5)).toBe('a')
})

test("a render line carries the longest wait of a pressed tab for its first draw", () => {
  forgetRenders()
  const at = 5000
  expect(countRender(at)).toBeUndefined()
  notePressToDraw(140.4)
  notePressToDraw(60)
  notePressToDraw(NaN)
  expect(countRender(at + 1000)?.pressMs).toBe(140)
  // A second with no tab pressed says nothing of it.
  countRender(at + 1001)
  expect(countRender(at + 2001)).toEqual({ renders: 2, causes: { other: 2 } })
  forgetRenders()
})

test('a draw a site asked for carries its name, and the name costs no draw of its own', async () => {
  const asked: string[] = []
  const sink = { ui: { invalidate: (event: 'ui.render') => { asked.push(event) } } }
  forgetRenders()
  invalidateRender(sink, 'browse')
  invalidateRender(sink, 'browse')
  // Two renders asked for, two asked of the host: the name is carried, not acted on.
  expect(asked).toEqual(['ui.render', 'ui.render'])
  const at = 1000
  expect(countRender(at)).toBeUndefined()
  const tally = countRender(at + 1000)
  expect(tally?.renders).toBe(2)
  expect(tally?.why).toBe('browse')
  // A draw nobody named carries no name rather than the last one, and a run forgot starts its count again.
  forgetRenders()
  countRender(at)
  const unnamed = countRender(at + 1000)
  expect(unnamed?.why).toBeUndefined()
})

// Phase 1 of the context-bounds plan. A session with a Fable advisor had Swarm's outgoing-request hook swap it for the
// run's Opus once the run bound, mid-turn: six logged flips rewrote 645k raw tokens where four turn-start ones rewrote
// under 1k each. So the turn that loads the skill pins its advisor, and only a coordinator turn boundary ends it.
test('a pinned advisor outlives the bind, a bar set mid-run and the close, and the run speaks again only without one', () => {
  const fable = LATEST.fable
  const opus = LATEST.opus
  // What the turn's first request carries, before any run exists and after its close: the pin, whatever the run says.
  expect(carriedAdvisor(opus, undefined)).toBe(opus)
  // `fable=none` set mid-run bars the session's advisor; the pinned Opus is not that family and stays.
  expect(carriedAdvisor(opus, { fable: 'none' })).toBe(opus)
  // A preference set mid-run waits for the boundary too, where a swap would rewrite everything the turn had cached.
  expect(carriedAdvisor(opus, { advisor: 'fable' })).toBe(opus)
  // A conversation that never pinned reads the run as it always did, Fable inclusive.
  expect(carriedAdvisor(undefined, { advisor: 'fable' })).toBe(fable)
  expect(carriedAdvisor(undefined, { advisor: 'opus' })).toBe(opus)
  expect(carriedAdvisor(undefined, undefined)).toBe(opus)
})

test('only a coordinator turn boundary refreshes or releases the pin: an open run speaks, a closed or unbound one lets it go', () => {
  const fable = LATEST.fable
  const opus = LATEST.opus
  // An open run's own preference takes the pin's place here: a non-bar `advisor=fable` promotes, anything else stays.
  expect(advisorAtTurnStart(opus, {})).toBe(opus)
  expect(advisorAtTurnStart(opus, { limits: { advisor: 'fable' } })).toBe(fable)
  expect(advisorAtTurnStart(opus, { limits: { fable: 'none' } })).toBe(opus)
  // A run that closed while the pin was held, or a /swarm:swarm turn that bound no run, ends the pin.
  expect(advisorAtTurnStart(opus, undefined)).toBeUndefined()
  expect(advisorAtTurnStart(undefined, {})).toBeUndefined()
})

// The two ids the pin chooses between, and the advisor body Claude Code declares before a send: the one field the hook
// edits. A model bump lands here as a failure of its own rather than passing with the old ids still written.
const FABLE = 'claude-fable-5-2'
const OPUS = 'claude-opus-5-6'
const advised = (advisor: string) =>
  JSON.stringify({ model: 'claude-sonnet-5-6', tools: [{ name: 'advisor', model: advisor }], messages: [{ role: 'user', content: 'go' }] })
const advisorTool = (sent: string) => (JSON.parse(sent) as { tools?: { name?: string; model?: string }[] }).tools?.[0]

test('a hard bar outranks the pinned advisor: fable=none writes it on Opus, and opus=none takes the tool away', () => {
  expect([LATEST.fable, LATEST.opus]).toEqual([FABLE, OPUS])
  // fable=none set mid-run bars the session's advisor; the pinned Opus is not that family and answers in its place.
  expect(advisorTool(filterAdvisor(advised(FABLE), ['fable'], LATEST.opus))?.model).toBe(LATEST.opus)
  // opus=none, and advisor=off which bars every family: no advisor at all. The bar is about capability, not the cache.
  expect(advisorTool(filterAdvisor(advised(FABLE), ['opus'], LATEST.opus))).toBeUndefined()
  expect(advisorTool(filterAdvisor(advised(FABLE), Object.keys(LATEST), LATEST.opus))).toBeUndefined()
})

test('a request the run no longer answers carries the pin and no bar, and a conversation that never pinned sends its own', () => {
  // The closing turn: the run is closed, so no bar of its own is left to read, and the pin still carries the request.
  expect(advisorTool(pinnedRequest(OPUS, advised(FABLE)))?.model).toBe(LATEST.opus)
  // The same before the first bind, where there is no roster to read at all.
  expect(pinnedRequest(OPUS, advised(FABLE))).not.toBe(advised(FABLE))
  // Without a pin nothing is rewritten: an ordinary conversation's request goes out as the host wrote it.
  expect(pinnedRequest(undefined, advised(FABLE))).toBe(advised(FABLE))
})

// Phase 3b of the context-bounds plan. Each later phase's reference is inlined into the wake that opens it, once per
// phase per conversation, so a coordinator that reaches a phase reads no file for it: the read it paid was a round trip,
// and its copy stayed in the conversation for every later step of the run.
const phaseSignal = (fields: Partial<PhaseSignal> = {}): PhaseSignal => ({ items: [], posts: [], closed: false, ...fields })
const attention = (kind: string): AttentionItem => ({ kind, member: 'parser', seq: 1, text: '' })
const reported = (fields: Partial<Post>): Post => ({ ...post('report'), ...fields })
const BOUNDARY: MilestoneBoundary = { accepted: 'one', next: 'two', record: 'handovers/coordinator-1.json', landed: 'ab12cd' }
const RUNNING_CHECKS: CandidateCheck = {
  candidate: 'ab12cd', token: 'a'.repeat(32), state: 'running', queued: 1, started: 1, finished: null, reason: null, class: null, tries: 0,
}

test('each phase opens from the board’s structured fields, and a run with none of them opens nothing', () => {
  expect(phasesOpen(phaseSignal())).toEqual([])
  // Verification: a candidate whose checks or verdict are live, the board's own three items, and a team READY owing a prepare.
  expect(phasesOpen(phaseSignal({ checks: RUNNING_CHECKS }))).toEqual(['verification'])
  expect(phasesOpen(phaseSignal({ items: [attention('checks')] }))).toEqual(['verification'])
  expect(phasesOpen(phaseSignal({ items: [attention('dispatch')] }))).toEqual(['verification'])
  expect(phasesOpen(phaseSignal({ items: [attention('stale')] }))).toEqual(['verification'])
  expect(phasesOpen(phaseSignal({ posts: [reported({ owes_prepare: true })] }))).toEqual(['verification'])
  // An audit's last report owes no candidate: its wake carries no verification guide.
  expect(phasesOpen(phaseSignal({ posts: [reported({ owes_prepare: true })], isReadOnly: true }))).toEqual([])
  // Rework: the board's items, and the verdict or REVISE that asks for changes.
  expect(phasesOpen(phaseSignal({ items: [attention('rework')] }))).toEqual(['rework'])
  expect(phasesOpen(phaseSignal({ items: [attention('dispute')] }))).toEqual(['rework'])
  expect(phasesOpen(phaseSignal({ posts: [reported({ outcome: 'fail' })] }))).toEqual(['rework'])
  expect(phasesOpen(phaseSignal({ posts: [reported({ kind: 'revise' })] }))).toEqual(['rework'])
  // Milestones: the boundary the run waits at, and a milestone's start.
  expect(phasesOpen(phaseSignal({ boundary: BOUNDARY }))).toEqual(['milestones'])
  expect(phasesOpen(phaseSignal({ posts: [reported({ milestone: { name: 'two', stage: 'started' } })] }))).toEqual(['milestones'])
  // Finishing: a candidate that passed, an approval item, a resting run, and a closed one.
  expect(phasesOpen(phaseSignal({ readyToAccept: 'ab12cd' }))).toEqual(['finishing'])
  expect(phasesOpen(phaseSignal({ posts: [reported({ approval: { what: 'accept', candidate: 'ab12cd' } })] }))).toEqual(['finishing'])
  expect(phasesOpen(phaseSignal({ resting: true }))).toEqual(['finishing'])
  expect(phasesOpen(phaseSignal({ closed: true }))).toEqual(['finishing'])
  // Investigations: the finding the board asks to review, and a FINDING post.
  expect(phasesOpen(phaseSignal({ items: [attention('review')] }))).toEqual(['investigations'])
  expect(phasesOpen(phaseSignal({ posts: [reported({ kind: 'finding' })] }))).toEqual(['investigations'])
})

test('an attention kind or post the phases do not name opens nothing, whatever its text says', () => {
  // The words below name every phase: only the fields decide, so a prose that mentions verification is still no trigger.
  const prose = 'verification rework milestone finishing investigation'
  expect(phasesOpen(phaseSignal({ items: [attention('spend')], posts: [reported({ text: prose })] }))).toEqual([])
  expect(phasesOpen(phaseSignal({ items: [attention('unstarted'), attention('loop')] }))).toEqual([])
})

test('a phase’s reference rides the first wake that opens it, and a second wake in the same phase carries it never', () => {
  const refs: PhaseReferences = { verification: '# Verification and the candidate\n\nPrepare one candidate, once.' }
  const signal = phaseSignal({ checks: RUNNING_CHECKS })
  const first = inlinePhases(signal, new Set<Phase>(), refs)
  expect(first.opened).toEqual(['verification'])
  // The file's own text, and the name it would have been read from, so no read is owed.
  expect(first.text).toContain('# Verification and the candidate')
  expect(first.text).toContain('Prepare one candidate, once.')
  expect(first.text).toContain('references/verification.md')
  const told = toldAfter(new Set<Phase>(), first.opened, true)
  expect(told.has('verification')).toBe(true)
  expect(inlinePhases(signal, told, refs)).toEqual({ text: '', opened: [] })
  // A new conversation starts clean: what an earlier one was told is not this one's memory.
  expect(inlinePhases(signal, new Set<Phase>(), refs).opened).toEqual(['verification'])
})

test('a wake the host dropped tells nothing: the phase is owed again on the next one', () => {
  const refs: PhaseReferences = { rework: '# Rework and disputes' }
  const signal = phaseSignal({ items: [attention('rework')] })
  const first = inlinePhases(signal, new Set<Phase>(), refs)
  const told = toldAfter(new Set<Phase>(), first.opened, false)
  expect(told.size).toBe(0)
  expect(inlinePhases(signal, told, refs).opened).toEqual(['rework'])
  // A drop after it was told for another wake in the same phase leaves that other mark standing.
  const after = toldAfter(new Set<Phase>(['milestones']), ['rework'], false)
  expect([...after]).toEqual(['milestones'])
  // Two wakes carrying the same phase, one taken and the other dropped: the drop must not take back the receipt.
  const both = toldAfter(toldAfter(new Set<Phase>(), ['verification'], true), ['verification'], false)
  expect([...both]).toEqual(['verification'])
})

test('a reference that could not be read leaves its phase silent and untold, so a later load that read it still sends it', () => {
  const refs: PhaseReferences = { rework: '# Rework and disputes' }
  const signal = phaseSignal({ items: [attention('stale')], posts: [reported({ outcome: 'fail' })] })
  const first = inlinePhases(signal, new Set<Phase>(), refs)
  // Rework is readable and goes; verification's file was unreadable, so nothing of it is sent.
  expect(first.opened).toEqual(['rework'])
  expect(first.text).toContain('# Rework and disputes')
  expect(first.text).not.toContain('references/verification.md')
  const told = toldAfter(new Set<Phase>(), first.opened, true)
  expect(told.has('verification')).toBe(false)
  // A load that did read it sends it on the next wake of that phase alone.
  const later = inlinePhases(signal, told, { ...refs, verification: '# Verification and the candidate' })
  expect(later.opened).toEqual(['verification'])
  expect(later.text).toContain('# Verification and the candidate')
})

test('a wake that opens two phases carries both references, in the order a run reaches them', () => {
  const refs: PhaseReferences = { milestones: '# Milestones and budgets', finishing: '# Landing it, closing, and the report' }
  const inlined = inlinePhases(phaseSignal({ boundary: BOUNDARY, readyToAccept: 'ab12cd' }), new Set<Phase>(), refs)
  expect(inlined.opened).toEqual(['milestones', 'finishing'])
  expect(inlined.text.indexOf('# Milestones and budgets')).toBeLessThan(inlined.text.indexOf('# Landing it'))
  expect(inlined.text).toContain('references/milestones.md')
  expect(inlined.text).toContain('references/finishing.md')
})

test('the five phases are the five reference files the skill ships', () => {
  // The names the load reads, and the wake quotes: a rename here without one there makes the phase silent for good.
  expect([...PHASES]).toEqual(['verification', 'rework', 'milestones', 'finishing', 'investigations'])
})

test('a FAIL whose findings are its rejected worker\'s own wakes nobody, read straight off the board line', () => {
  const line = (raised: unknown[]) => JSON.stringify({ seq: 3, time: 't', agent: 'v', text: 'NOT PASSED', to: ['coordinator', 'w'],
    ask: false, outcome: 'fail', rejects: ['w'], findings: ['F1'], rulings: {}, raised })
  const [post] = parsePosts(line([{ id: 'F1', evidence: 'x', cause: 'unit' }]))
  if (post === undefined) throw new Error('the board line did not parse')
  // The parser is inside the test: a cause it dropped would make every owned FAIL wake the coordinator (board.py reads it).
  expect(post.raised).toEqual([{ id: 'F1', evidence: 'x', cause: 'unit' }])
  const occasion = { on: 'post' as const, post, consult: false, ceiling: false, plan: true, successor: false,
    rejects_ready: true, policy: normalizePolicy({}) }
  expect(wakesCoordinator(occasion)).toBe(null)
  const [seam] = parsePosts(line([{ id: 'F1', evidence: 'x', cause: 'seam' }]))
  if (seam === undefined) throw new Error('the board line did not parse')
  expect(wakesCoordinator({ ...occasion, post: seam })).toBe('unread')
  // A cause nobody named is no cause: the entry keeps its id and evidence and the verdict wakes the coordinator.
  const [unknown] = parsePosts(line([{ id: 'F1', evidence: 'x', cause: 'weather' }]))
  if (unknown === undefined) throw new Error('the board line did not parse')
  expect(unknown.raised).toEqual([{ id: 'F1', evidence: 'x' }])
  expect(wakesCoordinator({ ...occasion, post: unknown })).toBe('unread')
})

test('where a led run\'s coordinator stands is read off its roster entry and its agent\'s status alone', () => {
  const rows: readonly (readonly [string, Parameters<typeof standingOf>[0], string | undefined, ReturnType<typeof standingOf>])[] = [
    ['no entry', undefined, undefined, { kind: 'unstarted' }],
    ['never started', {}, undefined, { kind: 'unstarted' }],
    ['started, no step yet', { id: 'c1' }, 'running', { kind: 'starting' }],
    ['in a turn', { id: 'c1', held: 30_000 }, 'running', { kind: 'working' }],
    ['at rest', { id: 'c1', held: 30_000 }, 'waiting', { kind: 'waiting' }],
    ['its agent is not listed', { id: 'c1', held: 30_000 }, undefined, { kind: 'waiting' }],
    ['a wake sent once', { id: 'c1', held: 30_000, told: { seq: 4, at: 1, times: 1 } }, 'waiting', { kind: 'waiting' }],
    ['a wake sent again', { id: 'c1', held: 30_000, told: { seq: 4, at: 1, times: 2 } }, 'waiting', { kind: 'unanswered' }],
    ['at work on a wake sent again', { id: 'c1', held: 30_000, told: { seq: 4, at: 1, times: 2 } }, 'running', { kind: 'working' }],
    ['asked for its record', { id: 'c1', held: 71_000, handing: 'asked' }, 'running', { kind: 'handing-over' }],
    ['handed over with a record', { former: ['c1'], revoked: 'rollover', handing: 'filed' }, undefined, { kind: 'changing', hasNotes: true }],
    ['handed over with none', { former: ['c1'], revoked: 'rollover', handing: 'asked' }, undefined, { kind: 'changing', hasNotes: false }],
    ['its successor, no step yet', { id: 'c2', former: ['c1'] }, 'running', { kind: 'succeeding' }],
    ['its successor at work', { id: 'c2', former: ['c1'], held: 31_000 }, 'running', { kind: 'working' }],
    ['unreachable', { former: ['c1'], revoked: 'unreachable' }, undefined, { kind: 'returned', why: 'unreachable' }],
    ['no successor could start', { former: ['c1'], revoked: 'start-failed' }, undefined, { kind: 'returned', why: 'replaced' }],
    ['a reason this version does not know', { former: ['c1'], revoked: 'later-word' }, undefined, { kind: 'returned', why: 'unknown' }],
    ['a former holder and no reason', { former: ['c1'] }, undefined, { kind: 'returned', why: 'unknown' }],
  ]
  for (const [name, entry, status, standing] of rows) expect([name, standingOf(entry, status)]).toEqual([name, standing])
})

test('a led run adds to Attention what waits on the person and a run that came back, and any other run adds nothing', () => {
  const post = (seq: number, more: Partial<Post>): Post => ({ seq, agent: 'coordinator', to: ['lead'], text: '', time: '', ...more } as Post)
  const posts = [post(3, { agent: 'parser', ask: true }), post(4, { ask: true }), post(5, { agent: 'lead', to: ['coordinator'], re: [4] }), post(6, { approval: { what: 'close', candidate: 'ab12' } } as Partial<Post>)]
  const run = { lead: { state: { kind: 'returned', why: 'unreachable' } as const }, isClosed: false, readyToAccept: 'ab12', policy: { accept: 'user', close: 'user' } as Policy, posts, members: [] as Swarm['members'] }
  expect(leadItems(run).map(item => [item.kind, item.member, item.seq])).toEqual([['lead-unreachable', 'lead', 0], ['lead-accept', 'lead', 0], ['lead-close', 'lead', 6], ['lead-question', 'parser', 3]])
  expect(leadItems({ ...run, policy: { accept: 'coordinator', close: 'coordinator' } as Policy, lead: { state: { kind: 'working' } } }).map(item => item.kind)).toEqual(['lead-question'])
  expect([leadItems({ ...run, isClosed: true }), leadItems({ ...run, lead: undefined })]).toEqual([[], []])
  // A member at work on more is not a run that waits for its close, whatever the board could see of it.
  const landed = { candidate: 'ab12', commit: null, at: null, final: true }
  const kinds = (status: string): string[] => leadItems({ ...run, landed, members: [{ name: 'w', role: 'worker', status }] as unknown as Swarm['members'] }).map(item => item.kind)
  expect([kinds('waiting').includes('lead-close'), kinds('working').includes('lead-close')]).toEqual([true, false])
})

// Each state a run is in, by the fields the board reports: the words the status line, the band and the pane share.
test('the run line names each state of a run from its fields, and counts goals, tokens and time', () => {
  const base = { dir: '/p/.swarm/r', title: 'T', isClosed: false, isPaused: false, attention: [], posts: [], tokens: { lead: 1000, coordinator: 2000, w: 3000 }, budget: 10_000,
    members: [{ name: 'coordinator', role: 'coordinator', status: 'idle' }, { name: 'w', role: 'worker', id: 'w1', status: 'waiting' }], startedAt: 60_000, readiness: { ready: 1, of: 3 } }
  const [worker, verifier] = [{ name: 'w', role: 'worker', id: 'w1', status: 'working' }, { name: 'v', role: 'verifier', id: 'v1', status: 'working' }]
  const landed = { candidate: 'c1', commit: '69f4fb7ef79505250b7018ab407e7c4c31425efb', at: 180, final: true }
  // Cast: both lines read only these fields of a snapshot.
  const lines = (fields: object): string[] => [runLine, bandLine].map(say => say({ ...base, ...fields } as unknown as Swarm, 3_660_000))
  const tail = ' · 6k of 10k tokens · 1h 0m'
  for (const [fields, text] of [
    [{ members: [] }, `started, no member at work yet${tail}`],
    [{ members: [worker] }, `1 member working, 1 of 3 ready${tail}`],
    [{}, `waiting, 1 of 3 ready${tail}`],
    [{ attentionUnavailable: true }, `nobody working, and the board's report could not be read${tail}`],
    [{ check: { state: 'green' }, members: [verifier] }, `checks passed, verifying${tail}`],
    // Passed checks wait for a verdict on that candidate alone: one already given leaves the team to say where it stands.
    [{ check: { state: 'green', candidate: 'c1' } }, `checks passed, waiting for the verdict${tail}`],
    [{ check: { state: 'green', candidate: 'c1' }, posts: [{ seq: 2, outcome: 'fail', candidate: 'c1', to: [] }] }, `waiting, 1 of 3 ready${tail}`],
    [{ check: { state: 'timeout', candidate: 'c1' } }, `checks failed${tail}`],
    [{ readyToAccept: 'c1' }, `verified, landing${tail}`],
    [{ isCommitOwed: true }, `verified, landing${tail}`],
    [{ readyToAccept: 'c1', policy: { accept: 'user' } }, `needs you: the work is verified and waits for approval${tail}`],
    // The clock stops at the landing and goes on with a member at work again; a coordinator that still works holds the notice back.
    [{ landed, policy: { close: 'user' } }, 'needs you: the work landed as 69f4fb7 · 6k of 10k tokens · 2m'],
    [{ landed, policy: { close: 'coordinator' } }, 'landed, open for follow-ups · 6k of 10k tokens · 2m'],
    [{ landed, policy: { close: 'user' }, members: [{ name: 'coordinator', role: 'coordinator', status: 'coordinating' }] }, 'landed, finishing up · 6k of 10k tokens · 2m'],
    [{ landed, policy: { close: 'user' }, members: [worker] }, `1 member working, 1 of 3 ready${tail}`],
    [{ isPaused: true, pauseCause: 'milestone-budget' }, `needs you: a milestone's token budget is spent${tail}`],
    [{ isPaused: true, pauseCause: 'boundary', isMovingOn: true }, `paused between milestones${tail}`],
    [{ isPaused: true, pauseCause: 'boundary', policy: { milestone_compact: 'on' } }, `paused: a milestone landed, and the next has not started${tail}`],
    [{ isPaused: true, pauseCause: 'boundary' }, `paused: a milestone landed, and the next has not started${tail}`],
    [{ isPaused: true, pauseCause: 'other', pauseReason: 'the user paused it from the pane' }, `paused: the user paused it from the pane${tail}`],
    [{ goals: { registered: true, items: [{ state: 'landed' }, { state: 'done' }, { state: 'open' }] } }, `waiting, 1 of 3 ready · 2 of 3 goals done${tail}`],
    [{ goals: { registered: false, items: [{ state: 'work' }] } }, `waiting, 1 of 3 ready · 0 of 1 scopes done${tail}`],
    [{ isClosed: true }, 'closed · 6k of 10k tokens'],
  ] as const) {
    // The band's badge says that the run waits and how many work: its caption has the rest, in every state of an open run.
    const caption = 'isClosed' in fields ? '' : text.replace(/^(?:needs you: |paused: |1 member working, )/, '')
    expect([fields, ...lines(fields)]).toEqual([fields, text, caption])
  }
})

test('the header says a run in one short line, the step its end waits for, and nothing its banner says', () => {
  const working = [{ name: 'w', role: 'worker', id: 'w1', status: 'working' }]
  const base = { dir: '/p/.swarm/r', title: 'T', isClosed: false, attention: [], posts: [], tokens: { w: 6000 }, budget: 10_000, startedAt: 60_000, policy: { close: 'user' },
    members: [{ name: 'coordinator', role: 'coordinator', status: 'idle' }, { name: 'w', role: 'worker', id: 'w1', status: 'waiting' }],
    goals: { registered: true, left: {}, items: [{ label: 'A', state: 'done' }, { label: 'B', state: 'open' }] } }
  const landed = { candidate: 'c1', commit: '69f4fb7ef79505250b7018ab407e7c4c31425efb', at: 180, final: true }
  const [figures, next] = ['1 of 2 goals · 6k of 10k', 'Next: /swarm-approve close, or ask for more']
  for (const [fields, isDriven, line, tone, step, note] of [
    [{ members: working }, true, `1 working · ${figures} · 1h 0m`, 'good', '', ''],
    [{}, true, `Waiting · ${figures} · 1h 0m`, 'calm', '', ''],
    [{ landed }, true, `Landed as 69f4fb7 in 2m · ${figures}`, 'good', next, 'Not done: B'],
    [{ finished: { at: 180 } }, true, `Finished in 2m · ${figures}`, 'good', next, 'Not done: B'],
    [{ finished: { at: 180 } }, false, `Finished in 2m · ${figures}`, 'good', 'Waits for the user to close it', 'Not done: B'],
    [{ landed, policy: { close: 'coordinator' } }, true, `Landed as 69f4fb7 in 2m · ${figures}`, 'good', 'Next: ask the coordinator to close it when done', 'Not done: B'],
    [{ landed: { ...landed, at: null } }, true, `Landed as 69f4fb7 · ${figures}`, 'good', next, 'Not done: B'],
    [{ landed, policy: { close: 'preapproved' } }, true, `Landed as 69f4fb7 in 2m · ${figures}`, 'good', '', 'Not done: B'],
    // More asked for since the end: the run is at work, and there is nothing to close.
    [{ finished: { at: 180 }, members: working }, true, `1 working · ${figures} · 1h 0m`, 'good', '', ''],
    // The banner says what waits: the line says it no second time, and still counts who works.
    [{ isPaused: true, pauseCause: 'budget' }, true, `${figures} · 1h 0m`, 'calm', '', ''],
    [{ readyToAccept: 'c1', policy: { accept: 'user' }, members: working }, true, `1 working · ${figures} · 1h 0m`, 'good', '', ''],
    [{ isClosed: true, finished: { at: 180 } }, true, `Closed · ${figures} · 2m`, 'calm', '', ''],
    [{ goals: undefined, budget: 0 }, true, 'Waiting · 6k tokens · 1h 0m', 'calm', '', ''],
  ] as const) {
    // Cast: the header reads only these fields of a snapshot.
    expect([fields, headLines({ ...base, ...fields } as unknown as Swarm, 3_660_000, isDriven)]).toEqual([fields, { line, tone, next: step, note }])
  }
  // The shortcut's badge names that end too.
  expect(shortcutBadge({ ...base, finished: { at: 180 } } as unknown as Swarm).text).toBe('finished, needs you')
})

test('an approval and a landing name what they settle, what they do not, and what the pass could not vouch for', () => {
  // The board says it of the candidate on the table: the pass itself may be older than the posts the snapshot keeps.
  const { coverage } = parse('/r', '', JSON.stringify({ title: 'T', members: {} }), [], 300,
    { items: [], members: {}, left_open: { uncovered: [], unread: ['b.py', 'c.py'], unguarded: ['the retry'] } })
  // Cast: a wait reads only these fields of a snapshot.
  const details = (fields: object): string[] => userWaits({ dir: '/r', members: [], posts: [], ...fields } as unknown as Swarm).map(wait => wait.detail)
  expect(details({ readyToAccept: 'c1', policy: { accept: 'user' }, coverage })).toEqual(['Candidate c1. Not read by the verifier: b.py; c.py. No test confirmed to guard: the retry'])
  expect(details({ readyToAccept: 'c2', policy: { accept: 'user' } })).toEqual(['Candidate c2'])
  // Before the landing no goal is done yet: an approval counts what the candidate verified, a landing what is in the project.
  const goals = { registered: true, items: [{ label: 'Dates parse', state: 'verified' }, { label: 'Pushed', state: 'todo' }] }
  expect(details({ readyToAccept: 'c2', policy: { accept: 'user' }, goals })).toEqual(['Candidate c2. 1 of 2 goals verified. Not verified: Pushed'])
  expect(details({ landed: { candidate: 'c2', commit: null, at: null, final: true }, policy: { close: 'user' }, goals })).toEqual(['0 of 2 goals done. Not done: Dates parse, Pushed'])
  // A run may hold twenty goals: a notice names three and counts the rest.
  const many = { registered: true, items: ['A', 'B', 'C', 'D', 'E'].map(label => ({ label, state: 'verified' })) }
  expect(details({ landed: { candidate: 'c2', commit: null, at: null, final: true }, policy: { close: 'user' }, goals: many })).toEqual(['0 of 5 goals done. Not done: A, B, C and 2 more'])
  // What the reports did not cover is counted, never listed: the Goals tab has the words.
  expect(details({ finished: { at: 9 }, policy: { close: 'user' }, goals: { registered: true, items: [{ label: 'A', state: 'done' }], left: { v: ['x', 'y'], w: ['z'] } } })).toEqual(['1 of 1 goals done. 3 parts not covered'])
  expect(details({ landed: { candidate: 'c1', commit: null, at: null, final: true }, policy: { close: 'user' }, coverage })).toEqual(['Not read by the verifier: b.py; c.py. No test confirmed to guard: the retry'])
})

test('the snapshot carries the words of a pause somebody made, what refused a coordinator\'s start and a candidate about to land', () => {
  const read = (fields: object, coordinator: object, report: object): Swarm => parse('/r', '', JSON.stringify({
    title: 'T', policy: { coordinator: 'agent' }, members: { coordinator: { role: 'coordinator', last_read_seq: 0, ...coordinator } }, ...fields,
  }), [], 300, { items: [], members: {}, ...report })
  const returned = read({}, { former: ['c1'], revoked: 'start-failed', refusal: 'no slot is free' }, { landing: 'c9' })
  expect(returned.lead).toEqual({ state: { kind: 'returned', why: 'replaced' }, former: 1, refusal: 'no slot is free', isLanding: true })
  expect(userWaits(returned).map(wait => [wait.kind, wait.detail])).toEqual([['returned', 'What refused the start: no slot is free']])
  expect(read({}, { id: 'c1' }, { landing: null }).lead).toEqual({ state: { kind: 'starting' } })
  expect(read({ paused: 'waiting for the user', paused_by: 'pause' }, { id: 'c1' }, {}).pauseReason).toBe('waiting for the user')
  // A spent budget is told from its figures, never from the board's own sentence.
  expect(read({ paused: 'token budget spent (9 of 5)', limits: { budget: '5' }, usage: { tokens: { w: 9 } } }, { id: 'c1' }, {})).not.toHaveProperty('pauseReason')
})

test('goals, a landing and a running check are kept only in their own shape', () => {
  const part = { id: 'a.x', label: 'X', state: 'done', owners: ['w'], seq: 3, why: '' }
  const goal = { id: 'a', label: 'A', state: 'landed', owners: ['w'], seq: 3, why: '', parts: [part] }
  expect(goalsOf({ registered: true, items: [{ ...goal, parts: [part, { ...part, state: 'ticked' }, 7] }, { id: 'b', label: 'B', state: 'ticked' }, null], left: { w: ['the lexer'], v: 'none' } }))
    .toEqual({ registered: true, items: [goal], left: { w: ['the lexer'] } })
  // A board of an older version names no parts and nothing left.
  expect(goalsOf({ registered: true, items: [{ id: 'a', label: 'A', state: 'work' }] })).toEqual({ registered: true, items: [{ id: 'a', label: 'A', state: 'work', owners: [], seq: 0, why: '', parts: [] }], left: {} })
  expect([finishOf(null), finishOf(7), finishOf({ at: 'x' }), finishOf({ at: 9 })]).toEqual([undefined, undefined, { at: null }, { at: 9 }])
  expect([goalsOf(undefined), goalsOf({ items: 3 }), landingOf(null), landingOf({ commit: 'x' })]).toEqual([undefined, undefined, null, null])
  expect(landingOf({ candidate: 'c1', commit: null, at: 'x', final: 1 })).toEqual({ candidate: 'c1', commit: null, at: null, final: false })
  expect(landingOf({ candidate: 'c1', waived: ['make lint', 7] })?.waived).toEqual(['make lint', '7'])
  const running = { candidate: 'c1', token: 't1', state: 'running', queued: 1, started: 2, finished: null }
  expect(checkOf({ ...running, step: { index: 1, count: 2, command: 'make', started: 3 } })?.step).toEqual({ index: 1, count: 2, command: 'make', started: 3 })
  expect(checkOf({ ...running, step: { index: 1 } })).not.toHaveProperty('step')
})

test('a kill by name is told from one of the caller\'s own processes', () => {
  for (const [command, expected] of [
    ['killall node', true], ['pkill node', true], ['pkill -x iina', true], ['cd app && /usr/bin/pkill -9 -f "npm test"', true],
    ['sudo killall -9 Dock', true], ["bash -c 'pkill node'", true], ['stop(){ pkill node; }; stop', true],
    ['pkill -P $$ node', false], ['pkill -TERM -g 0 node', false], ['pkill --parent=12 node', false],
    // an inverted match with a scope spares that scope and signals everything else
    ['pkill -v node', true], ['pkill -v -P $$ node', true], ['pkill --inverse -P $$ node', true], ['pkill -fvg 0 node', true], ['O=-v; pkill $O -P 1 node', true], ['pkill -i -P $$ node', false],
    ['kill 123', false], ['kill "$!"', false], ['grep -n killall build.sh', false], ['echo pkill node', false],
    // the name spelled in pieces, as the shell joins it
    ["p'kill' node", true], ['pk\\ill node', true], ["$'pk\\x69ll' node", true], ['P=pk; ${P}ill node', true], ["echo p'kill' node", false],
    // behind rtk, however it is reached
    ['rtk bypass killall node', true], ['rtk pkill node', true], ['rtk bypass rtk err pkill node', true], ['R=rtk; $R bypass pkill node', true],
    ['sudo rtk bypass sudo pkill node', true], ['stop(){ rtk bypass pkill node; }; stop', true], ['echo node | rtk bypass xargs pkill', true],
    ["rtk run -c 'pkill node'", true], ['rtk', false], ['rtk lint', false], ['rtk bypass kill "$!"', false], ['rtk bypass pkill -P $$ node', false],
    ['rtk bypass echo pkill node', false], ['rtk grep -n killall build.sh', false],
  ] as const) expect([command, killsByName(command)]).toEqual([command, expected])
})

test('a call repeats by its own arguments, and any change between starts its count again', () => {
  expect(callText({ tool: 'Bash', command: 'ls', description: 'a', tool_use_id: '1' } as { tool: string })).toBe(callText({ tool: 'Bash', description: 'b', command: 'ls' } as { tool: string }))
  expect(callText({ tool: 'Read', file_path: 'a' } as { tool: string })).not.toBe(callText({ tool: 'Read', file_path: 'b' } as { tool: string }))
  const end = { tool: 'Bash', result: 'same', isError: false, isReadOnly: true }
  const spentAfter = (between: Partial<typeof end>): boolean => {
    const seen = new Repeats()
    seen.ran('call', end)
    seen.ran('call', end)
    seen.ran('other', { ...end, ...between })
    seen.ran('call', end)
    return seen.isSpent('call')
  }
  expect([
    ['a read between', spentAfter({ tool: 'Read' })], ['a command that may write', spentAfter({ isReadOnly: false })],
    ['an edit', spentAfter({ tool: 'Edit', isReadOnly: false })], ['an edit that failed', spentAfter({ tool: 'Edit', isReadOnly: false, isError: true })],
  ]).toEqual([['a read between', true], ['a command that may write', false], ['an edit', false], ['an edit that failed', true]])
  const clicks = new Repeats()
  for (const _ of [1, 2, 3]) clicks.ran('click', { tool: 'mcp__ui__click', result: 'ok', isError: false, isReadOnly: false })
  expect(clicks.isSpent('click')).toBe(false)
})

test('only turns nobody asked for count toward an idle pause, and one that acts starts the count again', () => {
  const run = (turns: readonly (readonly [string, 'decided' | 'relayed' | 'noop'])[]): number => turns.reduce((before, [wake, outcome]) => idleTurns(before, wake, outcome), 0)
  expect([
    run([['unread', 'noop'], ['wake', 'noop'], ['attention', 'noop']]), run([['unread', 'noop'], ['wake', 'relayed'], ['attention', 'noop']]),
    run([['unread', 'noop'], ['user', 'noop']]), run([['unread', 'noop'], ['pause', 'noop'], ['unread', 'noop']]),
  ]).toEqual([IDLE_TURNS, 1, 0, 2])
})

test('a file is held whole once its lines were read without a gap, and is named from the project whoever read it', () => {
  expect([holdsWhole([[101, 200], [1, 100]], 200), holdsWhole([[1, 90], [101, 200]], 200), holdsWhole([[1, 100]], 200), holdsWhole([], 0)]).toEqual([true, false, false, false])
  const named = (raw: string, root = '/app'): string | undefined => projectPath(raw, root)
  expect([named('/app/src/a.ts'), named('src/../b.ts'), named('/app/.claude/worktrees/agent-a1/src/a.ts')]).toEqual(['src/a.ts', 'b.ts', 'src/a.ts'])
  expect([named('/app/.claude/worktrees/c/x.ts', '/app/.claude/worktrees/c'), named('/app/.claude/worktrees/agent-1/x.ts', '/app/.claude/worktrees/c')]).toEqual(['x.ts', 'x.ts'])
  expect([named('/other/a.ts'), named('/app/.swarm/run/board.jsonl'), named('/application/a.ts'), named('/app')]).toEqual([undefined, undefined, undefined, undefined])
})

test('programsOf names the programs of a command and nothing it was given', () => {
  for (const [command, programs] of [
    ['A=hunter2 env B=x /usr/bin/python3 secret.py; ls /private', ['python3', 'ls']],
    ['rtk bypass git push https://user:hunter2@host', ['git']],
    ['"$X" a && ls && ls -l', ['?', 'ls']],
    ["cat > f <<'EOF'\nhunter2 rm\nEOF\necho done", ['cat', 'echo']],
    ['cat <<EOF\nhunter2 rm', []],
    ['TOKEN=hunter2', []],
    ['"two words" a', ['?']],
    // a wrapper's long option that may take the next word as its value: that word may be a file's name
    ['/usr/bin/time --output /private/customer.txt true', ['?']],
    ['time -f FORMAT true; timeout --verbose 5 ls; env --chdir=/private ls', ['true', 'ls']],
  ] as const) expect([command, programsOf(command)]).toEqual([command, [...programs]])
})

test('the estimate the pane shows is the board\'s own figure, read as a budget is, and absent where there is none', () => {
  const read = (estimate: unknown): Swarm => parse('/project/.swarm/demo-20261116-101010', '', JSON.stringify({ title: 'Demo', estimate, limits: { budget: '5000000' }, members: {} }), [])
  for (const [kept, shown] of [[1_400_000, 1_400_000], ['1400000', 1_400_000], [undefined, undefined], [null, undefined], [0, undefined], [-1, undefined], ['', undefined], ['soon', undefined], [{}, undefined]] as const) {
    expect([kept, read(kept).estimate]).toEqual([kept, shown])
  }
  expect('estimate' in read(0)).toBe(false)
})
