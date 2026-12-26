import { expect, test } from 'claude-code/testing'
import type { Post, Swarm } from '../types'
import { MIN_LABEL_PX, SVG_LIMIT, drawGraph, edgesOf, graphHeight, graphWidth, isBroadcast, labelPx, labelWidth, orderOuterMembers, visibleMembers } from './graph'
import { hexDivider, memberHex, sectionHex, semanticIcon, statusDot, swarmEmblem } from './palette'
import { hiveArt } from './hive'
import { STATUS_LOOP_MS, easeOut, hashSeed, loopDelay } from './motion'
import { statusLabel } from './text'

test('the graph counts posts the pane no longer keeps', async () => {
  const posts: Post[] = Array.from({ length: 10 }, (_, index) => ({
    seq: index + 1,
    agent: index % 2 ? 'parser' : 'coordinator',
    to: [index % 2 ? 'coordinator' : 'parser'],
    text: 'note',
    time: '2026-11-16T14:03:22+0100',
  }))
  const earlierEdges = edgesOf(posts.slice(0, -4))
  expect(earlierEdges).toEqual({ 'coordinator>parser': 3, 'parser>coordinator': 3 })
  const member = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 5 }
  const swarm: Swarm = {
    title: 'Long', dir: '/project/.swarm/long-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    posts: posts.slice(-4), total: 10, earlierEdges,
    members: [
      { ...member, name: 'coordinator', role: 'coordinator', type: 'coordinator', status: 'waiting' },
      { ...member, name: 'parser', role: 'worker', type: 'worker', status: 'waiting' },
    ],
  }
  // five posts each way in all, although only two each way are kept
  expect(drawGraph(swarm, 10, new Set(), false, false, false, 0, false, Infinity).svg!).toMatch(/class="count"[^>]*>5</)
  // a state stored by an older version has no totals: the kept posts are counted alone
  expect(drawGraph({ ...swarm, earlierEdges: undefined }, 10, new Set(), false, false, false, 0, false, Infinity).svg!).toMatch(/class="count"[^>]*>2</)
})

test('the coordinator sits at the center with members around it', async () => {
  const member = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1, status: 'waiting' }
  const swarm: Swarm = {
    title: 'Team', dir: '/project/.swarm/team-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    total: 3, earlierEdges: {},
    posts: [
      { seq: 1, agent: 'coordinator', to: ['parser'], text: '', time: '' },
      { seq: 2, agent: 'parser', to: ['verifier'], text: '', time: '' },
      { seq: 3, agent: 'verifier', to: ['coordinator'], text: '', time: '' },
    ],
    members: [
      { ...member, name: 'parser', role: 'worker', type: 'worker' },
      { ...member, name: 'coordinator', role: 'coordinator', type: 'coordinator' },
      { ...member, name: 'verifier', role: 'worker', type: 'worker' },
    ],
  }
  const graph = drawGraph(swarm, 3, new Set(), false, true, true, 0, false, Infinity).svg!
  expect(graph).toContain('<g class="node waiting" transform="translate(280.0 165.0)"><title>coordinator')
  expect(graph).toContain('<g class="node waiting" transform="translate(280.0 36.0)"><title>parser')
  expect(graph).toContain('<g class="node waiting" transform="translate(280.0 294.0)"><title>verifier')
  expect(graph).toContain('parser to verifier')
  expect(graph).toContain('repeatCount="indefinite"')
  expect(graph).toContain('prefers-reduced-motion')
  const first = drawGraph(swarm, 1, new Set(), false, false, false, 0, false, Infinity).svg!
  expect(first).toContain('<g class="node" transform="translate(280.0 36.0)"><title>parser')
  expect(first).not.toContain('<title>verifier')
  const filtered = drawGraph(swarm, 3, new Set(['verifier']), false, true, false, 0, false, Infinity).svg!
  expect(filtered).toContain('<g class="node waiting" transform="translate(280.0 36.0)"><title>parser')
  expect(filtered).not.toContain('parser to verifier')
  expect(drawGraph({ ...swarm, earlierEdges: { 'parser>parser': 2 } }, 3, new Set(), false, true, false, 0, false, Infinity).svg!).not.toMatch(/NaN|Infinity/)
  const peerRoute = graph.match(/d="M([\d.]+) ([\d.]+) Q([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)"[^>]*><title>parser to verifier/)
  expect(peerRoute).toBeDefined()
  const [x1, y1, cx, cy, x2, y2] = peerRoute!.slice(1).map(Number) as [number, number, number, number, number, number]
  for (let step = 1; step < 20; step++) {
    const t = step / 20
    const x = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t ** 2 * x2
    const y = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t ** 2 * y2
    expect(Math.abs(x - 280) >= 22 + 'coordinator'.length * 4.7 + 8 || Math.abs(y - 165) >= 27).toBe(true)
  }

  const single = drawGraph({ ...swarm, members: [swarm.members[0]!] }, 3, new Set(), false, true, false, 0, false, Infinity).svg!
  expect(single).toContain('<g class="node waiting" transform="translate(280.0 165.0)"><title>parser')
  expect(single).not.toContain('NaN')
})

test('replay keeps a member whose only posts are older than the ones kept', async () => {
  const member = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1, status: 'waiting' }
  const swarm: Swarm = {
    title: 'Long', dir: '/project/.swarm/long-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    total: 4, earlierEdges: { 'scout>coordinator': 2 },
    posts: [
      { seq: 3, agent: 'coordinator', to: ['parser'], text: '', time: '' },
      { seq: 4, agent: 'parser', to: ['coordinator'], text: '', time: '' },
    ],
    members: [
      { ...member, name: 'coordinator', role: 'coordinator', type: 'coordinator' },
      { ...member, name: 'parser', role: 'worker', type: 'worker' },
      { ...member, name: 'scout', role: 'worker', type: 'explorer' },
    ],
  }
  for (const live of [true, false]) {
    const graph = drawGraph(swarm, 3, new Set(), false, live, false, 0, false, Infinity).svg!
    expect(graph).toContain('<title>scout')
    expect(graph).toContain('scout to coordinator')
  }
})

test('an @all post is counted on its sender, drawn dashed only when expanded, and the key says which', async () => {
  const member = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1, status: 'waiting' }
  const posts: Post[] = [
    { seq: 1, agent: 'coordinator', to: [], text: 'RUN RULES for everyone', time: '' },
    { seq: 2, agent: 'coordinator', to: ['parser'], text: '@parser BRIEF', time: '' },
    { seq: 3, agent: 'coordinator', to: ['parser', 'lexer'], text: '@all stop, and @parser report', time: '' },
  ]
  // the member named beside @all is addressed by name; the other is reached through @all alone
  expect(edgesOf(posts)).toEqual({
    'coordinator>@none': 1, 'coordinator>parser': 2, 'coordinator>@all': 1, 'coordinator>lexer>all': 1,
  })
  const swarm: Swarm = {
    title: 'Team', dir: '/project/.swarm/team-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    total: 3, earlierEdges: {}, posts,
    members: [
      { ...member, name: 'coordinator', role: 'coordinator', type: 'coordinator' },
      { ...member, name: 'parser', role: 'worker', type: 'worker' },
      { ...member, name: 'lexer', role: 'worker', type: 'worker' },
    ],
  }
  const collapsed = drawGraph(swarm, 3, new Set(), true, true, false, 0, false, Infinity).svg!
  expect(collapsed).not.toContain('coordinator to lexer')
  expect(collapsed).toContain('coordinator to parser · 2 mentions')
  expect(collapsed).toMatch(/class="chip on"[^>]*><rect[^>]*\/><text[^>]*>@all 1</)
  expect(collapsed).toContain('class="motion ripple"')
  expect(collapsed).toContain('class="legend"')
  expect(collapsed).toContain('@all posts, drawn by Expand @all')
  expect(drawGraph(swarm, 3, new Set(), true, true).key).toContain('(1 in all), drawn by Expand @all')
  // a post that names nobody leaves a dashed outline on its sender, as the key says
  expect(collapsed).toMatch(/<title>coordinator · waiting · 1 post with no mention · 1 to @all<\/title>.*?class="pill sender quiet"/)
  expect(collapsed).toContain('class="pill quiet" x="350"')
  expect(drawGraph(swarm, 3, new Set(), true, true).key).toContain('Dashed outline: posted with no mention')

  const expanded = drawGraph(swarm, 3, new Set(), true, true, false, 0, true, Infinity).svg!
  expect(expanded).toMatch(/class="route via-all[^"]*"[^>]*><title>coordinator to lexer · 1 via @all/)
  expect(expanded).not.toContain('class="motion ripple"')
  expect(expanded).toContain('@all posts, drawn as dashed arrows')
  expect(drawGraph(swarm, 3, new Set(), true, true, false, 0, true).key).toContain('drawn as dashed arrows')
  // a member named before and reached through @all later gets both lines, side by side
  const later = { ...swarm, posts: [...posts, { seq: 4, agent: 'coordinator', to: ['parser', 'lexer'], text: '@all wrap up', time: '' },
    { seq: 5, agent: 'coordinator', to: ['all-hands'], text: '@all-hands report', time: '' }] }
  const both = drawGraph(later, 4, new Set(), false, true, false, 0, true, Infinity).svg!
  expect(both).toMatch(/class="edge"[^>]*><title>coordinator to parser · 2 mentions/)
  expect(both).toMatch(/class="route via-all"[^>]*><title>coordinator to parser · 1 via @all/)
  expect(both).toMatch(/class="route via-all"[^>]*><title>coordinator to lexer · 2 via @all/)
  expect(drawGraph(later, 4, new Set(), false, true, false, 0, false, Infinity).svg!).not.toContain(' via @all</title>')
  expect(edgesOf(later.posts)['coordinator>@all']).toBe(2)
  // before the @all post the key counts none, and replay does not show what has not happened yet
  const before = drawGraph(swarm, 2, new Set(), false, false, false, 0, true, Infinity).svg!
  expect(before).toContain('no @all posts yet')
  expect(drawGraph(swarm, 2, new Set(), false, false, false, 0, true).key).toContain('No @all posts yet')
  expect(before.split('via-all" d=').length - 1).toBe(1)
  expect(before).not.toContain('coordinator to lexer')
  // posts the pane no longer keeps still count
  const kept = drawGraph({ ...swarm, posts: [], earlierEdges: edgesOf(posts) }, 0, new Set(), false, true, false, 0, true, Infinity).svg!
  expect(kept).toContain('coordinator to lexer · 1 via @all')
  expect(kept).toContain('>@all 1<')
  for (const svg of [collapsed, expanded, before, kept]) expect(svg).not.toMatch(/NaN|Infinity|undefined/)
})

test('a member level with the coordinator leaves room for its arrow, and every head sits on its pill', async () => {
  const member = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1, status: 'waiting' }
  const names = ['build-forensics', 'code-forensics', 'build-fix', 'code-fix', 'verifier']
  const swarm: Swarm = {
    title: 'Team', dir: '/project/.swarm/team-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    total: 5, earlierEdges: {},
    posts: names.map((name, index) => ({ seq: index + 1, agent: 'coordinator', to: [name], text: `@${name} BRIEF`, time: '' })),
    members: [{ ...member, name: 'coordinator', role: 'coordinator', type: 'coordinator' },
      ...names.map(name => ({ ...member, name, role: 'worker', type: 'worker' }))],
  }
  const graph = drawGraph(swarm, 5, new Set(), false, true, false, 0, false, Infinity).svg!
  const at = (name: string) => graph.match(new RegExp(`translate\\(([\\d.]+) ([\\d.]+)\\)"><title>${name}`))!.slice(1).map(Number) as [number, number]
  const half = (name: string) => 22 + Math.min(15, name.length) * 4.7
  const [cx] = at('coordinator')
  for (const name of names) {
    const [x, y] = at(name)
    // no pill overlaps the coordinator's, and one beside it keeps a gap an arrow fits in
    if (Math.abs(y - 165) < 38) expect(Math.abs(x - cx) - half(name) - half('coordinator')).toBeGreaterThan(36)
    // the arrow's tip lands on the border of the pill it points at, give or take the gap
    const tip = graph.match(new RegExp(`coordinator to ${name}[^<]*</title></path><path class="tip[^"]*" d="M([\\d.]+) ([\\d.]+)`))!.slice(1).map(Number) as [number, number]
    const outside = Math.max(Math.abs(tip[0] - x) - half(name), Math.abs(tip[1] - y) - 19)
    expect(outside).toBeGreaterThan(0)
    expect(outside).toBeLessThan(9)
  }
})

test('arrowheads point into destination pills without overlap or clipping across N=4..12', async () => {
  const baseMember = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1, status: 'working' }
  const halfOf = (name: string) => Math.max(38, 22 + Math.min(15, name.length) * 4.7)
  for (const withCoord of [true, false]) {
    for (const n of [4, 5, 6, 8, 9, 10, 12]) {
      const names = Array.from({ length: withCoord ? n - 1 : n }, (_, i) => `worker-node-${String(i).padStart(2, '0')}x`)
      const members = [
        ...(withCoord ? [{ ...baseMember, name: 'coordinator', role: 'coordinator', type: 'coordinator' }] : []),
        ...names.map(name => ({ ...baseMember, name, role: 'worker', type: 'worker' })),
      ]
      const posts: Post[] = []
      let seq = 1
      for (let i = 0; i < members.length; i++) {
        const from = members[i]!.name
        const to = members[(i + 1) % members.length]!.name
        posts.push({ seq: seq++, agent: from, to: [to], text: `@${to} ping`, time: '' })
        if (withCoord && i > 0) {
          posts.push({ seq: seq++, agent: 'coordinator', to: [from], text: `@${from} task`, time: '' })
        }
      }
      const swarm: Swarm = {
        title: 'Scale', dir: '/project/.swarm/scale-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
        total: posts.length, earlierEdges: {}, posts, members,
      }
      const svg = drawGraph(swarm, posts[posts.length - 1]!.seq, new Set(), false, true, false, 0, false, Infinity).svg!
      const vb = svg.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/)!
      const vw = Number(vb[1]), vh = Number(vb[2])
      const boxes = members.map(m => {
        const [x, y] = svg.match(new RegExp(`translate\\(([\\d.]+) ([\\d.]+)\\)"><title>${m.name}`))!.slice(1).map(Number) as [number, number]
        const half = halfOf(m.name)
        // Zero viewBox clipping (including 2px outer half of 4px .arrival stroke)
        expect(x - half - 2).toBeGreaterThanOrEqual(0)
        expect(x + half + 2).toBeLessThanOrEqual(vw)
        expect(y - 19 - 2).toBeGreaterThanOrEqual(0)
        expect(y + 19 + 2).toBeLessThanOrEqual(vh)
        return { name: m.name, x, y, half }
      })
      // Zero pill-to-pill overlaps
      for (let i = 0; i < boxes.length; i++) {
        for (let j = i + 1; j < boxes.length; j++) {
          const a = boxes[i]!, b = boxes[j]!
          const overlapX = Math.abs(a.x - b.x) < a.half + b.half
          const overlapY = Math.abs(a.y - b.y) < 38
          expect(overlapX && overlapY).toBe(false)
        }
      }
      // Every arrowhead points toward its destination center (dot > 0)
      const posMap = new Map(boxes.map(b => [b.name, b]))
      const tipRegex = /<title>([^<]+) to ([^<]+) · [^<]+<\/title><\/path><path class="tip[^"]*" d="M([\d.]+) ([\d.]+)L([\d.]+) ([\d.]+)L([\d.]+) ([\d.]+)z"[^>]*\/>/g
      let match: RegExpExecArray | null
      let checked = 0
      while ((match = tipRegex.exec(svg)) !== null) {
        const toName = match[2]!
        const dest = posMap.get(toName)!
        const x2 = Number(match[3]), y2 = Number(match[4])
        const bx = (Number(match[5]) + Number(match[7])) / 2
        const by = (Number(match[6]) + Number(match[8])) / 2
        const dot = (x2 - bx) * (dest.x - x2) + (y2 - by) * (dest.y - y2)
        expect(dot).toBeGreaterThan(0)
        checked++
      }
      expect(checked).toBeGreaterThan(0)
    }
  }
})

test('peer detours separate solid and @all edges, badges expand for 3 digits and render after nodes, backticks are ignored, and statuses have distinct shapes', async () => {
  const member = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1 }
  const members = [
    { ...member, name: 'coordinator', role: 'coordinator', type: 'coordinator', status: 'coordinating' },
    { ...member, name: 'parser', role: 'worker', type: 'worker', status: 'working' },
    { ...member, name: 'verifier', role: 'worker', type: 'worker', status: 'waiting' },
    { ...member, name: 'checker', role: 'worker', type: 'worker', status: 'failed' },
    { ...member, name: 'idler', role: 'worker', type: 'worker', status: 'not started' },
  ]
  const posts: Post[] = [
    { seq: 1, agent: 'parser', to: ['verifier'], text: '`@all` and `@checker` in backticks\n```\n@all\n```\nreal @verifier_', time: '' },
    { seq: 2, agent: 'parser', to: ['verifier', 'checker'], text: '@all @verifier check', time: '' },
  ]
  expect(isBroadcast(posts[0]!)).toBe(false)
  expect(isBroadcast(posts[1]!)).toBe(true)
  expect(edgesOf(posts)).toEqual({
    'parser>verifier': 2,
    'parser>@all': 1,
    'parser>checker>all': 1,
  })
  // Test 3-digit badge width & z-order + peer detour separation
  const swarm: Swarm = {
    title: 'Shapes', dir: '/project/.swarm/shapes-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    total: 120,
    earlierEdges: { 'parser>verifier': 118, 'parser>verifier>all': 5 },
    posts,
    members,
  }
  const svg = drawGraph(swarm, 2, new Set(), false, true, false, 0, true, Infinity).svg!
  const solidPath = svg.match(/d="([^"]+)"[^>]*><title>parser to verifier · 120 mentions/)?.[1]
  const dashedPath = svg.match(/d="([^"]+)"[^>]*><title>parser to verifier · 5 via @all/)?.[1]
  expect(solidPath).toBeDefined()
  expect(dashedPath).toBeDefined()
  expect(solidPath).not.toBe(dashedPath)
  // 3-digit badge uses rect wider than 20 and renders after nodes
  const badgeMatch = svg.match(/<rect class="badge" x="([^"]+)" y="-10" width="([^"]+)" height="20" rx="10"\/><text class="count"[^>]*>120</)
  expect(badgeMatch).not.toBeNull()
  expect(Number(badgeMatch![2])).toBeGreaterThan(20)
  expect(svg.indexOf('class="badge"')).toBeGreaterThan(svg.indexOf('<title>idler'))
  // Colorblind distinct shapes in graphSvg & statusDot
  expect(svg).toContain('class="presence working"')
  expect(svg).toContain('class="presence-ring waiting"')
  expect(svg).toContain('class="presence coordinating"')
  expect(svg).toContain('class="presence-x failed"')
  expect(svg).toContain('class="presence not-started"')
  expect(statusDot('coordinating')).toContain('<path')
  expect(statusDot('waiting')).toContain('r="1.5"')
  expect(statusDot('failed')).toContain('stroke-linecap="round"')
  expect(statusDot('not started')).toContain('stroke-width="1.5"')
})

test('the graph frame takes the shape of the drawing, so no band of empty space is left around it', () => {
  const team = (names: string[]) => [
    { name: 'coordinator', role: 'coordinator', status: 'coordinating', posts: 0 },
    ...names.map(name => ({ name, role: 'worker', status: 'working', posts: 0 })),
  ] as never
  const many = team(['marker-key', 'lane-focus', 'feed-export', 'verifier', 'images', 'license', 'ci-audit', 'issue-dump', 'architect', 'tracker'])
  for (const members of [team(['a', 'b']), team(['a', 'b', 'c', 'd', 'e', 'f']), many]) {
    const [, width = 0, height = 0] = /viewBox="0 0 (\d+) (\d+)"/.exec(drawGraph({ members, posts: [], dir: '/r' } as never, 0, new Set(), false, true, false, 0, false, Infinity).svg!)?.map(Number) ?? []
    // 8.77 px a column: the frame the pane asks for has the drawing's own proportions
    expect(Math.abs(graphHeight(60, members) - 60 * 8.77 * height / width)).toBeLessThan(1)
  }
  // a wide drawing of many long names is no taller than a small one
  expect(graphHeight(75, many)).toBeLessThan(graphHeight(75, team(['a', 'b', 'c', 'd', 'e', 'f'])))
})

test('a large team is drawn in two arcs: names keep their size and no two overlap', () => {
  const names = Array.from({ length: 20 }, (_, index) => `worker-number-${index}`)
  const members = [
    { name: 'coordinator', role: 'coordinator', status: 'coordinating', posts: 0 },
    ...names.map(name => ({ name, role: 'worker', status: 'working', posts: 0 })),
  ] as never
  const svg = drawGraph({ members, posts: [], dir: '/r' } as never, 0, new Set(), false, true, false, 0, false, Infinity).svg!
  const [, width = 0, height = 0] = /viewBox="0 0 (\d+) (\d+)"/.exec(svg)?.map(Number) ?? []
  // a ring of twenty such names is over 1300 wide and is scaled to less than half its size in the pane
  expect(width).toBeLessThan(760)
  expect(graphHeight(75, members)).toBeGreaterThan(450)
  const spots = [...svg.matchAll(/<g class="node[^"]*" transform="translate\(([\d.-]+) ([\d.-]+)\)"><title>/g)].map(match => [Number(match[1]), Number(match[2])] as const)
  expect(spots.length).toBe(21)
  for (const [i, a] of spots.entries()) {
    expect(a[0]).toBeGreaterThan(80)
    expect(a[0]).toBeLessThan(width - 80)
    expect(a[1]).toBeGreaterThan(18)
    expect(a[1]).toBeLessThan(height - 18)
    for (const b of spots.slice(i + 1)) expect(Math.abs(a[0] - b[0]) >= 170 || Math.abs(a[1] - b[1]) >= 46).toBe(true)
  }
})

type PillBox = { name: string; x: number; y: number; half: number }

function pillSignedDistance(x: number, y: number, pill: PillBox): number {
  const qx = Math.abs(x - pill.x) - (pill.half - 13)
  const qy = Math.abs(y - pill.y) - (19 - 13)
  return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - 13
}

function assertCleanGraphLayout(svg: string, expectedNames: string[], maxControlDeviation = 260) {
  expect(svg).not.toMatch(/NaN|Infinity|undefined/)
  const vb = svg.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/)
  expect(vb).not.toBeNull()
  const vw = Number(vb![1])
  const vh = Number(vb![2])
  const halfOf = (name: string) => Math.max(38, 22 + Math.min(15, name.length) * 4.7)

  const boxes: PillBox[] = expectedNames.map(name => {
    const match = svg.match(new RegExp(`translate\\(([\\d.]+) ([\\d.]+)\\)"><title>${name}(?:\\s·|</title>)`))
    expect(match).not.toBeNull()
    const x = Number(match![1])
    const y = Number(match![2])
    const half = halfOf(name)
    expect(x - half - 2).toBeGreaterThanOrEqual(0)
    expect(x + half + 2).toBeLessThanOrEqual(vw)
    expect(y - 19 - 2).toBeGreaterThanOrEqual(0)
    expect(y + 19 + 2).toBeLessThanOrEqual(vh)
    return { name, x, y, half }
  })

  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i]!, b = boxes[j]!
      const overlapX = Math.abs(a.x - b.x) < a.half + b.half
      const overlapY = Math.abs(a.y - b.y) < 38
      expect(overlapX && overlapY).toBe(false)
    }
  }

  const posMap = new Map(boxes.map(box => [box.name, box]))
  const edgeRegex = /<path class="(?:edge|route)[^"]*" d="M([\d.]+) ([\d.]+) Q([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)"[^>]*><title>([^<]+) to ([^<]+) · [^<]+<\/title><\/path>/g
  let edgeCount = 0
  for (const match of svg.matchAll(edgeRegex)) {
    edgeCount++
    const x1 = Number(match[1]), y1 = Number(match[2])
    const cx = Number(match[3]), cy = Number(match[4])
    const x2 = Number(match[5]), y2 = Number(match[6])
    const from = match[7]!, to = match[8]!
    expect(cx).toBeGreaterThanOrEqual(0)
    expect(cx).toBeLessThanOrEqual(vw)
    expect(cy).toBeGreaterThanOrEqual(0)
    expect(cy).toBeLessThanOrEqual(vh)
    const chordMidX = (x1 + x2) / 2
    const chordMidY = (y1 + y2) / 2
    const chordLen = Math.hypot(x2 - x1, y2 - y1)
    expect(Math.hypot(cx - chordMidX, cy - chordMidY)).toBeLessThanOrEqual(Math.max(maxControlDeviation, chordLen * 1.1))

    const obstacles = boxes.filter(box => box.name !== from && box.name !== to)
    for (let step = 1; step < 24; step++) {
      const t = step / 24
      const x = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t ** 2 * x2
      const y = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t ** 2 * y2
      for (const obs of obstacles) {
        expect(pillSignedDistance(x, y, obs)).toBeGreaterThanOrEqual(0)
        const inInteriorBox = Math.abs(x - obs.x) < obs.half && Math.abs(y - obs.y) < 19
        expect(inInteriorBox).toBe(false)
      }
    }
  }
  expect(edgeCount).toBeGreaterThan(0)

  const tipRegex = /<title>([^<]+) to ([^<]+) · [^<]+<\/title><\/path><path class="tip[^"]*" d="M([\d.]+) ([\d.]+)L([\d.]+) ([\d.]+)L([\d.]+) ([\d.]+)z"[^>]*\/>/g
  let tipCount = 0
  for (const match of svg.matchAll(tipRegex)) {
    const dest = posMap.get(match[2]!)!
    const x2 = Number(match[3]), y2 = Number(match[4])
    const bx = (Number(match[5]) + Number(match[7])) / 2
    const by = (Number(match[6]) + Number(match[8])) / 2
    const dot = (x2 - bx) * (dest.x - x2) + (y2 - by) * (dest.y - y2)
    expect(dot).toBeGreaterThan(0)
    tipCount++
  }
  expect(tipCount).toBe(edgeCount)

  return { vw, vh, boxes, posMap, edgeCount }
}

test('hiding inactive workers dynamically re-layouts visible members symmetrically around coordinator', async () => {
  const baseMember = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1 }
  const wave1 = Array.from({ length: 21 }, (_, i) => `wave1-worker-${i + 1}`)
  const wave2 = ['ac-tooling-2', 'release-docs-2', 'widgets-2', 'design-2', 'update-check-2', 'tests-fix-2', 'banner-photo-2']
  const hidden = new Set(wave1)
  const posts: Post[] = []
  let seq = 1
  for (const worker of wave2) {
    posts.push({ seq: seq++, agent: 'coordinator', to: [worker], text: `@${worker} brief`, time: '' })
    if (worker !== 'banner-photo-2') {
      posts.push({ seq: seq++, agent: worker, to: ['coordinator'], text: '@coordinator [done]', time: '' })
    }
  }
  const lastSeq = posts[posts.length - 1]!.seq
  const swarm: Swarm = {
    title: 'Wave 2', dir: '/project/.swarm/wave2-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    total: posts.length, earlierEdges: {}, posts,
    members: [
      { ...baseMember, name: 'coordinator', role: 'coordinator', type: 'coordinator', status: 'coordinating' },
      ...wave1.map(name => ({ ...baseMember, name, role: 'worker', type: 'worker', status: 'killed' })),
      ...wave2.map(name => ({ ...baseMember, name, role: 'worker', type: 'worker', status: 'working' })),
    ],
  }

  const visible = visibleMembers(swarm, lastSeq, hidden, true)
  expect(visible.map(m => m.name)).toEqual(['coordinator', ...wave2])
  expect(visible).toHaveLength(8)

  const svg = drawGraph(swarm, lastSeq, hidden, false, true, false, 0, false, Infinity).svg!
  for (const inactive of wave1) expect(svg).not.toContain(`<title>${inactive}`)

  const { vw, vh, posMap } = assertCleanGraphLayout(svg, visible.map(m => m.name), 60)
  expect(vh).toBeLessThan(500)
  expect(graphHeight(75, visible)).toBeLessThan(500)
  expect(graphHeight(75, visible)).toBeLessThan(graphHeight(75, swarm.members))

  const leftWorkers = wave2.filter(name => posMap.get(name)!.x < vw / 2)
  const rightWorkers = wave2.filter(name => posMap.get(name)!.x > vw / 2)
  expect(leftWorkers.length).toBeGreaterThanOrEqual(2)
  expect(rightWorkers.length).toBeGreaterThanOrEqual(2)
})

// Two dense layouts: about two seconds alone, past the runner's five beside the other test files on a busy machine.
const DENSE_LAYOUTS_MS = 30_000
test('large active swarms (N=15 and N=24) with dense hub, mutual, and peer edges route cleanly without overlap or clipping', { timeoutMs: DENSE_LAYOUTS_MS }, async () => {
  const baseMember = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1 }
  for (const n of [15, 24]) {
    const workers = Array.from({ length: n - 1 }, (_, i) => `worker-${String(i + 1).padStart(2, '0')}`)
    const members = [
      { ...baseMember, name: 'coordinator', role: 'coordinator', type: 'coordinator', status: 'coordinating' },
      ...workers.map(name => ({ ...baseMember, name, role: 'worker', type: 'worker', status: 'working' })),
    ]
    const posts: Post[] = []
    let seq = 1
    for (let i = 0; i < workers.length; i++) {
      const w = workers[i]!
      posts.push({ seq: seq++, agent: 'coordinator', to: [w], text: `@${w} go`, time: '' })
      if (i % 2 === 0) posts.push({ seq: seq++, agent: w, to: ['coordinator'], text: '@coordinator ack', time: '' })
      const next = workers[(i + 1) % workers.length]!
      posts.push({ seq: seq++, agent: w, to: [next], text: `@${next} handoff`, time: '' })
      if (i % 4 === 0) posts.push({ seq: seq++, agent: next, to: [w], text: `@${w} reply`, time: '' })
      if (i < Math.floor(workers.length / 2) && i % 3 === 0) {
        const across = workers[workers.length - 1 - i]!
        posts.push({ seq: seq++, agent: w, to: [across], text: `@${across} sync`, time: '' })
      }
      if (i + 2 < Math.floor(workers.length / 2) && i % 4 === 1) {
        const skip = workers[i + 2]!
        posts.push({ seq: seq++, agent: w, to: [skip], text: `@${skip} skip`, time: '' })
      }
    }
    const swarm: Swarm = {
      title: `Dense-${n}`, dir: `/project/.swarm/dense-${n}-20261116-101010`, isClosed: false, attention: [], budget: 0, tokens: {},
      total: posts.length, earlierEdges: {}, posts, members,
    }
    const svg = drawGraph(swarm, posts[posts.length - 1]!.seq, new Set(), false, true, false, 0, false, Infinity).svg!
    const { edgeCount } = assertCleanGraphLayout(svg, members.map(m => m.name), 260)
    expect(edgeCount).toBeGreaterThanOrEqual(n * 2)
  }
})

test('topology-aware peer ordering clusters communicating outer peers adjacent to each other', async () => {
  const baseMember = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1, status: 'waiting' }
  const members = [
    { ...baseMember, name: 'coordinator', role: 'coordinator', type: 'coordinator', status: 'coordinating' },
    { ...baseMember, name: 'worker-a', role: 'worker', type: 'worker' },
    { ...baseMember, name: 'worker-b', role: 'worker', type: 'worker' },
    { ...baseMember, name: 'worker-c', role: 'worker', type: 'worker' },
    { ...baseMember, name: 'worker-d', role: 'worker', type: 'worker' },
    { ...baseMember, name: 'worker-e', role: 'worker', type: 'worker' },
    { ...baseMember, name: 'verifier-z', role: 'worker', type: 'verifier' },
  ]
  const posts: Post[] = [
    { seq: 1, agent: 'coordinator', to: ['worker-a'], text: '@worker-a start', time: '' },
    { seq: 2, agent: 'coordinator', to: ['worker-b'], text: '@worker-b start', time: '' },
    { seq: 3, agent: 'coordinator', to: ['worker-c'], text: '@worker-c start', time: '' },
    { seq: 4, agent: 'coordinator', to: ['worker-d'], text: '@worker-d start', time: '' },
    { seq: 5, agent: 'coordinator', to: ['worker-e'], text: '@worker-e start', time: '' },
    { seq: 6, agent: 'worker-a', to: ['verifier-z'], text: '@verifier-z check', time: '' },
    { seq: 7, agent: 'verifier-z', to: ['worker-a'], text: '@worker-a fix', time: '' },
    { seq: 8, agent: 'worker-a', to: ['verifier-z'], text: '@verifier-z recheck', time: '' },
    { seq: 9, agent: 'worker-b', to: ['coordinator'], text: '@coordinator done', time: '' },
    { seq: 10, agent: 'worker-c', to: ['coordinator'], text: '@coordinator done', time: '' },
    { seq: 11, agent: 'worker-d', to: ['coordinator'], text: '@coordinator done', time: '' },
    { seq: 12, agent: 'worker-e', to: ['coordinator'], text: '@coordinator done', time: '' },
  ]
  const swarm: Swarm = {
    title: 'Topology', dir: '/project/.swarm/topo-20261116-101010', isClosed: false, attention: [], budget: 0, tokens: {},
    total: posts.length, earlierEdges: {}, posts, members,
  }

  // Without peer edges or depends, roster order is preserved exactly
  const outer = members.slice(1)
  expect(orderOuterMembers(outer, new Map([['coordinator>worker-a', 3]])).map(m => m.name))
    .toEqual(['worker-a', 'worker-b', 'worker-c', 'worker-d', 'worker-e', 'verifier-z'])

  // With peer mentions, verifier-z is placed directly after worker-a
  expect(orderOuterMembers(outer, new Map([['worker-a>verifier-z', 2], ['verifier-z>worker-a', 1]])).map(m => m.name))
    .toEqual(['worker-a', 'verifier-z', 'worker-b', 'worker-c', 'worker-d', 'worker-e'])

  const svg = drawGraph(swarm, posts[posts.length - 1]!.seq, new Set(), false, true, false, 0, false, Infinity).svg!
  const { posMap } = assertCleanGraphLayout(svg, members.map(m => m.name), 120)
  const posA = posMap.get('worker-a')!
  const posZ = posMap.get('verifier-z')!
  const posC = posMap.get('worker-c')!
  // verifier-z sits directly adjacent to worker-a (next ring slot), closer than across-graph worker-c
  const distAZ = Math.hypot(posZ.x - posA.x, posZ.y - posA.y)
  const distAC = Math.hypot(posC.x - posA.x, posC.y - posA.y)
  expect(distAZ).toBeLessThan(distAC)
  expect(posZ.y).toBeLessThan(posMap.get('coordinator')!.y)

  // Also verify clustering in facing-arcs regime (N=14)
  const largeWorkers = [
    { ...baseMember, name: 'worker-a', role: 'worker', type: 'worker' },
    ...Array.from({ length: 11 }, (_, i) => ({ ...baseMember, name: `mid-worker-${i + 1}`, role: 'worker', type: 'worker' })),
    { ...baseMember, name: 'verifier-z', role: 'worker', type: 'verifier' },
  ]
  const largeMembers = [members[0]!, ...largeWorkers]
  const largePosts: Post[] = [
    ...largeWorkers.map((w, i) => ({ seq: i + 1, agent: 'coordinator', to: [w.name], text: `@${w.name} go`, time: '' })),
    { seq: 14, agent: 'worker-a', to: ['verifier-z'], text: '@verifier-z verify', time: '' },
    { seq: 15, agent: 'verifier-z', to: ['worker-a'], text: '@worker-a ok', time: '' },
  ]
  const largeSvg = drawGraph({
    ...swarm, members: largeMembers, posts: largePosts, total: largePosts.length,
  }, 15, new Set(), false, true, false, 0, false, Infinity).svg!
  const largeLayout = assertCleanGraphLayout(largeSvg, largeMembers.map(m => m.name), 180)
  const largeA = largeLayout.posMap.get('worker-a')!
  const largeZ = largeLayout.posMap.get('verifier-z')!
  expect(Math.sign(largeA.x - largeLayout.vw / 2)).toBe(Math.sign(largeZ.x - largeLayout.vw / 2))
  expect(Math.abs(largeZ.y - largeA.y)).toBeLessThanOrEqual(55)
})

test('URLs containing @all do not trigger isBroadcast', () => {
  expect(isBroadcast({ seq: 1, agent: 'parser', to: ['coordinator'], text: 'See https://example.com/?@all for details', time: '' })).toBe(false)
  expect(isBroadcast({ seq: 2, agent: 'parser', to: ['coordinator'], text: '@all please check https://example.com/?@all', time: '' })).toBe(true)
})

// The tests below pin the fixes of the 0.3.47 audit.

const teamOf = (names: string[], status = 'working') => names.map((name, index) => ({
  id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1,
  name, role: index === 0 ? 'coordinator' : 'worker', type: index === 0 ? 'coordinator' : 'worker', status,
}))

test('long names that share a start stay told apart, and a narrow pane is too small for a large graph', () => {
  const members = teamOf(['coordinator', 'input-normalization', 'input-normalizer', 'article-search'])
  const svg = drawGraph({ title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts: [], members }, 0, new Set(), false, true, false, 0, false, Infinity).svg!
  const labels = [...svg.matchAll(/<text class="name"[^>]*>([^<]+)</g)].map(match => match[1])
  expect(labels).toContain('input-n…ization')
  expect(labels).toContain('input-n…malizer')
  expect(new Set(labels).size).toBe(labels.length)
  // a name cut inside a character outside the basic plane keeps no half of it
  const bee = drawGraph({ title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts: [], members: teamOf(['coordinator', 'aaaaaaaa🐝bbbbbb']) }, 0, new Set(), false, true, false, 0, false, Infinity).svg!
  expect(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(bee)).toBe(false)
  // eleven members in a 316 px pane draw names near 5 px; at 737 px they are readable
  const eleven = teamOf(['coordinator', ...Array.from({ length: 10 }, (_, i) => `metadata-index-${i}`)])
  expect(labelPx(36, eleven)).toBeLessThan(9)
  expect(labelPx(84, eleven)).toBeGreaterThan(9)
})

test('a dense graph stays within the host limit, keeps the latest route, and says what it left out', () => {
  // the audit's fixture: its collapsed graph drew 146,806 characters and its expanded one 279,215
  const names = ['coordinator', 'input-normalization', 'input-normalizer', 'article-search', 'metadata-indexing', 'delivery-queue',
    'background-sync', 'auth-refresh', 'visual-review', 'accessibility-review', 'release-packaging', 'acceptance-verifier',
    ...Array.from({ length: 12 }, (_, i) => `worker-${i + 12}`)]
  const posts: Post[] = Array.from({ length: 48 }, (_, i) => {
    const agent = names[i % names.length]!
    const to = names.filter(name => name !== agent)
    return { seq: i + 1, agent, to, text: i < 24 ? '@all' : to.map(name => `@${name}`).join(' '), time: '' }
  })
  const swarm: Swarm = { title: 'Dense', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts, members: teamOf(names) }
  let collapsed = 0
  for (const expandAll of [false, true]) {
    const graph = drawGraph(swarm, 48, new Set(), false, true, true, 0, expandAll)
    if (!expandAll) collapsed = graph.hidden
    expect(graph.svg!.length).toBeLessThanOrEqual(SVG_LIMIT)
    expect(graph.hidden).toBeGreaterThan(0)
    // every route of the newest post is drawn, each with one description
    for (const to of posts[47]!.to) expect(graph.svg!.split(`<title>${posts[47]!.agent} to ${to} · `).length - 1).toBe(1)
  }
  // under a tighter limit more history goes, and the newest post's routes stay
  const tight = drawGraph(swarm, 48, new Set(), false, true, false, 0, false, 40_000)
  expect(tight.svg!.length).toBeLessThanOrEqual(40_000)
  expect(tight.hidden).toBeGreaterThan(collapsed)
  expect(tight.svg).toContain(`<title>${posts[47]!.agent} to ${posts[47]!.to[0]} · `)
  // nothing fits under a limit smaller than the members and the newest post alone
  expect(drawGraph(swarm, 48, new Set(), false, true, false, 0, false, 2000).svg).toBeUndefined()
})

test('a closed run shows no live state on its graph, only who was closed or retired', () => {
  const members = teamOf(['coordinator', 'parser', 'old'], 'closed')
  members[2]!.status = 'killed'
  const posts: Post[] = [{ seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser go', time: '' }]
  const svg = drawGraph({ title: 'T', dir: '/r', isClosed: true, attention: [], budget: 0, tokens: {}, posts, members }, 1, new Set(), false, true, true, 0, false, Infinity).svg!
  expect(svg).toContain('<title>parser · run closed</title>')
  expect(svg).toContain('class="presence closed"')
  expect(svg).not.toMatch(/<title>[^<]*(?:waiting|working)|class="presence[^"]*(?:waiting|working)"/)
  expect(svg).not.toContain('p-ping')
  expect(svg).toContain('repeatCount="indefinite"')
  expect(svg).toContain('dur="2.6s"')
  expect(svg).toContain('class="node killed"')
  expect(svg).toContain('class="presence killed"')
  // the current route has one description, on the line always drawn
  expect(svg.split('<title>coordinator to parser').length - 1).toBe(1)
})

// The review of the 0.3.47 audit fixes.

const swarmOf = (names: string[], posts: Post[]): Swarm =>
  ({ title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts, members: teamOf(names) })

test('long names alike at both ends still read apart, and other names keep their cut', () => {
  // five cuts serve five such names; the sixth used to read as the first
  const alike = ['one', 'two', 'three', 'four', 'five', 'six'].map(word => `abcdefghijkl-${word}-uvwxyzabcdef`)
  const svg = drawGraph(swarmOf(['coordinator', ...alike, 'input-normalization'], []), 0, new Set(), false, true, false, 0, false, Infinity).svg!
  const labels = [...svg.matchAll(/<text class="name"[^>]*>([^<]+)</g)].map(match => match[1]!)
  expect(new Set(labels).size).toBe(8)
  expect(labels.every(label => label.length <= 15)).toBe(true)
  expect(labels).toContain('coordinator')
  expect(labels).toContain('input-n…ization')
})

test('the size limit alone decides how much history is drawn', () => {
  // twenty short names that all name each other: 380 routes, and all of them fit
  const names = ['c', ...Array.from({ length: 19 }, (_, i) => `m${i}`)]
  const posts: Post[] = names.map((agent, i) => {
    const to = names.filter(name => name !== agent)
    return { seq: i + 1, agent, to, text: to.map(name => `@${name}`).join(' '), time: '' }
  })
  const graph = drawGraph(swarmOf(names, posts), names.length, new Set(), false, true)
  expect(graph.svg!.length).toBeLessThanOrEqual(SVG_LIMIT)
  expect(graph.hidden).toBe(0)
  expect(graph.svg!.split('class="history-edge"').length - 1).toBe(380 - (names.length - 1))
})

test('a route left out for size takes every quieter one with it', () => {
  // a named route between long names outranks a shorter @all one, so it is never the one dropped while the other stays
  const names = ['coordinator', 'ab', 'cd', 'long-name-number-one', 'long-name-number-two']
  const posts: Post[] = [
    { seq: 1, agent: 'long-name-number-one', to: ['long-name-number-two'], text: '@long-name-number-two', time: '' },
    { seq: 2, agent: 'ab', to: ['cd'], text: '@all hi', time: '' },
    { seq: 3, agent: 'coordinator', to: ['ab'], text: '@ab go', time: '' },
  ]
  const swarm = swarmOf(names, posts)
  const named = 'long-name-number-one to long-name-number-two'
  const full = drawGraph(swarm, 3, new Set(), false, true, false, 0, true, Infinity).svg!
  expect(full).toContain(named)
  expect(full).toContain('class="edge via-all"')
  let namedLeftOut = 0
  for (let limit = full.length; ; limit--) {
    const graph = drawGraph(swarm, 3, new Set(), false, true, false, 0, true, limit)
    if (graph.svg === undefined) break
    expect(graph.svg.length).toBeLessThanOrEqual(limit)
    if (!graph.svg.includes(named)) namedLeftOut++
    expect({ limit, quieterKept: graph.svg.includes('class="history-edge"><path class="edge via-all"') && !graph.svg.includes(named) })
      .toEqual({ limit, quieterKept: false })
  }
  expect(namedLeftOut).toBeGreaterThan(0)
})

test('a redraw of an unchanged layout reuses its routes, and another layout in between changes nothing drawn', { timeoutMs: DENSE_LAYOUTS_MS }, () => {
  const names = ['coordinator', ...Array.from({ length: 17 }, (_, i) => `member-${i}`)]
  const posts: Post[] = names.flatMap((agent, i) => [
    { seq: i * 2 + 1, agent, to: [names[(i + 1) % 18]!, names[(i + 5) % 18]!], text: `@${names[(i + 1) % 18]} @${names[(i + 5) % 18]}`, time: '' },
    { seq: i * 2 + 2, agent, to: names.filter(name => name !== agent), text: '@all hi', time: '' },
  ])
  const swarm = swarmOf(names, posts)
  const first = drawGraph(swarm, 36, new Set(), false, true, true, 100, true)
  // another layout (a member hidden) and another post drawn in between
  const other = drawGraph(swarm, 36, new Set(['member-3']), false, true, true, 100, true)
  expect(other.svg).not.toBe(first.svg)
  drawGraph(swarm, 20, new Set(), true, false, false, 0, false)
  expect(drawGraph(swarm, 36, new Set(), false, true, true, 100, true)).toEqual(first)
  expect(drawGraph(swarm, 36, new Set(['member-3']), false, true, true, 100, true)).toEqual(other)
  // a status change redraws its member, and the routes stay as they were: both drawn whole, since the bytes a status takes move the cut
  const whole = drawGraph(swarm, 36, new Set(), false, true, true, 100, true, Infinity)
  const moved = drawGraph({ ...swarm, members: swarm.members.map(m => m.name === 'member-4' ? { ...m, status: 'failed' } : m) }, 36, new Set(), false, true, true, 100, true, Infinity)
  expect(moved.svg).not.toBe(first.svg)
  const routesOf = (svg = '') => svg.match(/class="(?:edge|route)[^"]*" d="[^"]*"/g)
  expect(routesOf(moved.svg)).toEqual(routesOf(whole.svg))
})

test('graph regression: scoped .node hover, UTF-8 byte SVG_LIMIT, clamped badges, scaled @all ripples, and all status node treatments', () => {
  const baseMember = { id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1 }
  const statusMembers = [
    { ...baseMember, name: 'coordinator', role: 'coordinator', type: 'coordinator', status: 'coordinating' },
    { ...baseMember, name: 'w-work', role: 'worker', type: 'worker', status: 'working' },
    { ...baseMember, name: 'w-wait', role: 'worker', type: 'worker', status: 'waiting' },
    { ...baseMember, name: 'w-pause', role: 'worker', type: 'worker', status: 'paused' },
    { ...baseMember, name: 'w-queue', role: 'worker', type: 'worker', status: 'not started' },
    { ...baseMember, name: 'w-stop', role: 'worker', type: 'worker', status: 'stopped' },
    { ...baseMember, name: 'w-fail', role: 'worker', type: 'worker', status: 'failed' },
    { ...baseMember, name: 'w-unreach', role: 'worker', type: 'worker', status: 'unreachable' },
    { ...baseMember, name: 'w-killed', role: 'worker', type: 'worker', status: 'killed' },
  ]
  const posts: Post[] = [
    { seq: 1, agent: 'coordinator', to: ['w-work', 'w-wait'], text: '@all sync now', time: '' },
    { seq: 2, agent: 'w-work', to: ['coordinator', 'w-wait'], text: '@all update from outer', time: '' },
  ]
  const swarm: Swarm = {
    title: 'AllStatuses', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {},
    total: 2, earlierEdges: { 'coordinator>w-work': 12 }, posts, members: statusMembers,
  }

  // Scoped .node:hover>.pill so legend sample pills never light up on hover
  const liveCenter = drawGraph(swarm, 1, new Set(), true, true, true, 120, false)
  expect(liveCenter.svg).toContain('.node:hover>.pill{stroke:var(--accent)}')
  expect(liveCenter.svg).not.toMatch(/(?<!>)\.pill:hover/)
  // Center @all ripple scales to 154; outer @all ripple scales to 100; expandAll uses origin-pulse 24;54
  expect(liveCenter.svg).toContain('values="24;154;154"')
  const liveOuter = drawGraph(swarm, 2, new Set(), true, true, true, 120, false)
  expect(liveOuter.svg).toContain('values="24;100;100"')
  const expanded = drawGraph(swarm, 2, new Set(), true, true, true, 120, true)
  expect(expanded.svg).toContain('class="motion origin-pulse"')
  expect(expanded.svg).toContain('values="24;54;54"')
  expect(expanded.svg).not.toContain('class="motion ripple"')

  // Distinct status treatments on nodes + coordinating hex ping + status legend row
  expect(liveCenter.svg).toContain('class="motion p-ping coordinating"')
  expect(liveCenter.svg).toContain('class="node paused"')
  expect(liveCenter.svg).toContain('class="node not-started"')
  expect(liveCenter.svg).toContain('class="node stopped"')
  expect(liveCenter.svg).toContain('class="node failed"')
  expect(liveCenter.svg).toContain('class="node unreachable"')
  expect(liveCenter.svg).toContain('class="node killed"')
  expect(liveCenter.key).toContain('Statuses: coordinating, working, waiting, paused, not started, stopped, failed, unreachable, retired')

  // Each status beats alike on its dot and its node, the node's resume point with it, and a queued one starts bright on both.
  const NODE_LOOPS = {
    working: 'gp-ring', coordinating: 'gp-hex', waiting: 'gp-wait', paused: 'gp-pause', 'not started': 'gp-queue', stopped: 'gp-stop', failed: 'gp-alert', unreachable: 'gp-sig',
  } as const satisfies Record<keyof typeof STATUS_LOOP_MS, string>
  for (const [status, loop] of Object.entries(NODE_LOOPS)) {
    const ms = STATUS_LOOP_MS[status as keyof typeof NODE_LOOPS]
    const member = swarm.members.find(one => one.status === status)
    const names = [status, liveCenter.svg!.includes(`animation:${loop} ${ms}ms `), statusDot(status).includes(` ${ms}ms `)]
    expect([...names, liveCenter.svg!.includes(`animation-delay:${loopDelay(120, ms, hashSeed(member?.name ?? '') % ms)}`)]).toEqual([status, true, true, true])
  }
  for (const drawn of [liveCenter.svg!, statusDot('not started')]) expect(drawn).toContain('{0%,100%{opacity:.85}50%{opacity:')
  // Loops and hovers take the shared curves: no keyword easing is left, live, paused or replayed.
  for (const isPaused of [false, true]) {
    expect(drawGraph({ ...swarm, isPaused }, 1, new Set(), false, true, true, 120, false).svg).not.toContain(' ease')
  }
  expect(liveCenter.svg).toContain(`.edge{stroke:var(--edge);transition:stroke .18s ${easeOut}}`)

  // Paused run gates p-ping while keeping the 2.6s latest-post breathing loop and paused treatment on live workers
  const pausedRun = drawGraph({ ...swarm, isPaused: true }, 1, new Set(), false, true, true, 120, false)
  expect(pausedRun.svg).toContain('repeatCount="indefinite"')
  expect(pausedRun.svg).toContain('dur="2.6s"')
  expect(pausedRun.svg).not.toContain('p-ping')
  expect(pausedRun.svg).toContain('class="presence-ring paused p-pause"')
  // Terminal/broken statuses remain distinct even when the run is paused
  expect(pausedRun.svg).toContain('class="node failed"')
  expect(pausedRun.svg).toContain('class="node killed"')

  // Count badges are clamped inside the stage bounds
  const badgeSvg = drawGraph(
    { ...swarm, posts: [{ seq: 1, agent: 'coordinator', to: ['w-work'], text: '@w-work hi', time: '' }], earlierEdges: { 'coordinator>w-work': 999 } },
    1, new Set(), false, true, false, 0, false, Infinity
).svg!
  const vb = badgeSvg.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/)!
  const vw = Number(vb[1]), vh = Number(vb[2])
  const badgePos = badgeSvg.match(/<g transform="translate\(([\d.]+) ([\d.]+)\)"><rect class="badge" x="[^"]+" y="-10" width="([\d.]+)"/)
  expect(badgePos).not.toBeNull()
  const bx = Number(badgePos![1]), by = Number(badgePos![2]), bw = Number(badgePos![3])
  expect(bx).toBeGreaterThanOrEqual(bw / 2 + 4)
  expect(bx).toBeLessThanOrEqual(vw - bw / 2 - 4)
  expect(by).toBeGreaterThanOrEqual(12)
  expect(by).toBeLessThanOrEqual(vh - 12)

  // SVG_LIMIT is enforced in UTF-8 bytes, not JS UTF-16 code units
  const utf8 = new TextEncoder()
  const mbNames = ['coordinator', '🐝-αβγδ-1', '🐝-αβγδ-2', '🐝-αβγδ-3', '🐝-αβγδ-4']
  const mbPosts: Post[] = [
    { seq: 1, agent: mbNames[1]!, to: [mbNames[2]!], text: `@${mbNames[2]} hi`, time: '' },
    { seq: 2, agent: mbNames[2]!, to: [mbNames[3]!], text: `@${mbNames[3]} hi`, time: '' },
    { seq: 3, agent: mbNames[3]!, to: [mbNames[4]!], text: `@${mbNames[4]} hi`, time: '' },
    { seq: 4, agent: 'coordinator', to: [mbNames[1]!], text: `@${mbNames[1]} go`, time: '' },
  ]
  const mbSwarm = swarmOf(mbNames, mbPosts)
  const fullMb = drawGraph(mbSwarm, 4, new Set(), false, true, false, 0, false, Infinity).svg!
  const fullBytes = utf8.encode(fullMb).length
  expect(fullBytes).toBeGreaterThan(fullMb.length)
  // A limit between JS length and UTF-8 byte length must trim history so actual UTF-8 bytes <= limit
  const midLimit = Math.floor((fullMb.length + fullBytes) / 2)
  const bounded = drawGraph(mbSwarm, 4, new Set(), false, true, false, 0, false, midLimit)
  expect(bounded.svg).toBeDefined()
  expect(utf8.encode(bounded.svg!).length).toBeLessThanOrEqual(midLimit)
  expect(bounded.hidden).toBeGreaterThan(0)
})

test('Bug 9 & Bug 10: closed renders inline on Row 2 right-aligned, legendHeight syncs with graphHeight, and 2.6s loop stays active across live/paused/closed runs', () => {
  const closedOnlyMembers = teamOf(['coordinator', 'parser', 'verifier'], 'closed')
  const posts: Post[] = [{ seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser go', time: '' }]
  const closedOnly: Swarm = {
    title: 'ClosedOnly', dir: '/r', isClosed: true, attention: [], budget: 0, tokens: {},
    posts, members: closedOnlyMembers,
  }
  const gClosed = drawGraph(closedOnly, 1, new Set(), false, true, true, 0, false)
  expect(gClosed.legendHeight).toBe(50)
  expect(gClosed.key).toContain('Statuses: run closed')
  const [, vw = 0, vh = 0] = /viewBox="0 0 (\d+) (\d+)"/.exec(gClosed.svg!)?.map(Number) ?? []
  const stageH = vh - gClosed.legendHeight
  const row2Y = stageH + 14 + 21
  // 'run closed' is right-aligned on Row 2 (y = row + 21) and excluded from Row 3 (y = row + 42)
  expect(gClosed.svg).toMatch(new RegExp(`<text x="[\\d.]+" y="${row2Y}" dy=".35em">run closed</text>`))
  expect(gClosed.svg).toContain(`<g transform="translate(0 ${row2Y})">`)
  expect(gClosed.svg).not.toContain(`y="${stageH + 14 + 42}" dy=".35em">run closed</text>`)
  // graphHeight(columns, members, legendHeight) matches actual viewBox aspect ratio
  expect(Math.abs(graphHeight(60, closedOnlyMembers, gClosed.legendHeight) - 60 * 8.77 * vh / vw)).toBeLessThan(1)
  expect(graphHeight(60, closedOnlyMembers, 50)).toBeLessThan(graphHeight(60, closedOnlyMembers, 68))

  // When a Row 3 status (killed) is also present, closed stays on Row 2 while killed renders on Row 3 (legendHeight = 68)
  const mixedMembers = teamOf(['coordinator', 'parser', 'old'], 'closed')
  mixedMembers[2]!.status = 'killed'
  const gMixed = drawGraph({ ...closedOnly, members: mixedMembers }, 1, new Set(), false, true, true, 0, false)
  expect(gMixed.legendHeight).toBe(68)
  expect(gMixed.key).toContain('Statuses: run closed, retired')
  const [, mVw = 0, mVh = 0] = /viewBox="0 0 (\d+) (\d+)"/.exec(gMixed.svg!)?.map(Number) ?? []
  const mStageH = mVh - gMixed.legendHeight
  expect(gMixed.svg).toMatch(new RegExp(`<text x="[\\d.]+" y="${mStageH + 35}" dy=".35em">run closed</text>`))
  expect(gMixed.svg).toContain(`y="${mStageH + 56}" dy=".35em">retired</text>`)
  expect(Math.abs(graphHeight(60, mixedMembers, gMixed.legendHeight) - 60 * 8.77 * mVh / mVw)).toBeLessThan(1)

  // Bug 10: 2.6s loop is active on latest post across live, paused, and closed runs, and dark-mode CSS is emitted
  const liveSwarm: Swarm = { ...closedOnly, isClosed: false, members: teamOf(['coordinator', 'parser', 'verifier'], 'working') }
  for (const variant of [liveSwarm, { ...liveSwarm, isPaused: true }, closedOnly]) {
    const svg = drawGraph(variant, 1, new Set(), false, true, true, 0, false, Infinity).svg!
    expect(svg).toContain('repeatCount="indefinite"')
    expect(svg).toContain('dur="2.6s"')
    expect(svg).toContain('svg[data-mode=dark]')
  }
})

// Bug hunt 2026-12-12: the key's own entry for a closed run said "closed", the roster's word, while every other place
// the pane names that status says "run closed", and its glyph stood where that longer word now starts.
test('the key\'s closed entry says what statusLabel says, and its glyph stands clear of the word', () => {
  const members = teamOf(['coordinator', 'parser', 'verifier'], 'closed')
  const swarm: Swarm = { title: 'ClosedOnly', dir: '/r', isClosed: true, attention: [], budget: 0, tokens: {}, posts: [], members }
  const drawn = drawGraph(swarm, 1, new Set(), false, true, true, 0, false)
  const [, vw = 0, vh = 0] = /viewBox="0 0 (\d+) (\d+)"/.exec(drawn.svg!)?.map(Number) ?? []
  const rowY = vh - drawn.legendHeight + 14 + 21
  const label = statusLabel('closed')
  expect(['the pane\'s word for a closed run', label]).toEqual(['the pane\'s word for a closed run', 'run closed'])
  const wordX = Number(new RegExp(`<text x="([\\d.]+)" y="${rowY}" dy=".35em">${label}</text>`).exec(drawn.svg!)?.[1])
  // The word ends inside the drawing at the largest size it is drawn at, and the glyph's hexagon reaches 3.4 either side of its centre.
  expect(wordX + labelWidth(label) * 14 / 12).toBeLessThanOrEqual(vw - 12)
  const glyph = /<g transform="translate\(0 [\d.]+\)"><path class="presence closed" d="M([\d.]+) -3\.4/.exec(drawn.svg ?? '')
  expect(['the closed glyph drawn', glyph?.[1] !== undefined]).toEqual(['the closed glyph drawn', true])
  const gap = wordX - (Number(glyph?.[1]) + 3.4)
  expect(['px between the closed glyph and its word', gap > 4]).toEqual(['px between the closed glyph and its word', true])
})

test('the counts and the key are never drawn smaller than a name may be, and nothing in the key runs into the next', () => {
  const statuses = ['coordinating', 'working', 'waiting', 'paused', 'failed', 'stopped', 'unreachable', 'not started', 'closed']
  const members = teamOf(statuses.map(status => `m-${status.replace(' ', '-')}`)).map((member, index) => ({ ...member, status: statuses[index]! }))
  const posts: Post[] = Array.from({ length: 12 }, (_, index) => ({ seq: index + 1, agent: members[1]!.name, to: [members[0]!.name], text: '@all go', time: '2026-11-16T14:03:22+0100' }))
  const drawn = drawGraph({ title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts, members }, 12, new Set(), false, true, false, 0, false, Infinity)
  const svg = drawn.svg!
  const [, below, small] = /@media\(max-width:(\d+)px\)\{\.count,\.chip text,\.legend>text\{font-size:(\d+)px\}\}/.exec(svg)?.map(Number) ?? []
  const fontOf = (name: string): number => Number(new RegExp(`${name}\\{[^}]*font-size:([\\d.]+)px`).exec(svg)?.[1])
  for (let columns = 30; columns <= 160; columns++) {
    const names = labelPx(columns, members, drawn.legendHeight)
    if (names < MIN_LABEL_PX) continue
    const scale = names / fontOf('\\.name')
    for (const one of ['}\\.count', '\\.chip text', '\\.legend>text']) {
      const units = graphWidth(columns, members, drawn.legendHeight) <= below! ? small! : fontOf(one)
      expect([columns, one, units * scale >= MIN_LABEL_PX - 0.05]).toEqual([columns, one, true])
    }
  }
  // Where each word of the key ends at the larger size, against the drawing's own edge and the next thing on its row.
  const legend = svg.slice(svg.indexOf('<g class="legend">'))
  const words = [...legend.matchAll(/<text x="([\d.]+)" y="([\d.]+)" dy="\.35em">([^<]+)</g)].map(match => ({ x: Number(match[1]), y: Number(match[2]), end: Number(match[1]) + labelWidth(match[3]!) * 14 / 12 }))
  expect(words.length).toBeGreaterThan(statuses.length)
  const [, vw = 0] = /viewBox="0 0 (\d+)/.exec(svg)?.map(Number) ?? []
  for (const word of words) {
    const next = words.find(one => one.y === word.y && one.x > word.x)
    // The next entry's glyph reaches 13 left of its word, and stands clear of this one.
    expect(word.end).toBeLessThanOrEqual(next ? next.x - 13 - 7 : vw - 12)
  }
  // A chip holds its words: `@all 12` is 47.3 units wide at the larger size (measured in system-ui, 2026-12-25).
  expect(Number(/<g class="chip[^>]*><rect[^>]* width="([\d.]+)"[^>]*\/><text[^>]*>@all 12</.exec(legend)?.[1])).toBeGreaterThanOrEqual(47.3 + 8)
})

test('wide-panel graphBox scales up to MAX_GRAPH_SCALE (1.2) via graphWidth, graphHeight, and labelPx', () => {
  const members = teamOf(['coordinator', 'parser', 'verifier'], 'working')
  const svg = drawGraph({ title: 'Wide', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts: [], members }, 0, new Set(), false, true, false, 0, false, Infinity).svg!
  const [, vw = 0, vh = 0] = /viewBox="0 0 (\d+) (\d+)"/.exec(svg)?.map(Number) ?? []
  // On wide panels (e.g. 160 columns = ~1403px), width & height cap at 1.2x viewBox instead of stretching indefinitely
  expect(graphWidth(160, members)).toBe(Math.round(vw * 1.2))
  expect(graphHeight(160, members)).toBe(Math.round(vh * 1.2))
  expect(Math.abs(labelPx(160, members) - 14 * 1.2)).toBeLessThan(1e-4)
  // On narrow panels, graphWidth tracks slotW and maintains aspect ratio
  expect(graphWidth(60, members)).toBe(Math.round(60 * 8.77))
  expect(graphWidth(160, members)).toBe(graphWidth(240, members))
})

test('hexagonal beehive design: z-order, honeycomb grid, sockets, hex packets, palette helpers, and hiveArt highlights', () => {
  const members = teamOf(['coordinator', 'parser', 'verifier'], 'working')
  const posts: Post[] = [{ seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser go', time: '' }]
  const svg = drawGraph({ title: 'Hex', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts, members }, 1, new Set(), true, true, true, 0, false, Infinity).svg!

  // Forbidden contracts
  expect(svg).not.toContain('id="hub"')
  expect(svg).not.toContain('url(#hub)')
  expect(svg).not.toContain('<pattern')
  expect(svg).not.toContain('class="surface"')

  // Coordinator hex frame behind pill, coord-crown AFTER pill
  const coordNode = svg.slice(svg.indexOf('<title>coordinator'), svg.indexOf('<title>parser'))
  expect(coordNode).toContain('class="coord-hex-outer"')
  expect(coordNode).toContain('class="coord-hex"')
  expect(coordNode.indexOf('class="coord-hex"')).toBeLessThan(coordNode.indexOf('<rect class="pill'))
  expect(coordNode.indexOf('class="coord-crown"')).toBeGreaterThan(coordNode.indexOf('<rect class="pill'))

  // Honeycomb rosette + corner accents, outer node hex sockets, and hexagonal crystal packets
  expect(svg).toContain('class="hive-grid"')
  expect(svg).toContain('class="node-hex-socket"')
  expect(svg).toContain('<path class="motion packet-halo"')
  expect(svg).toContain('<path class="motion packet"')
  expect(svg).toContain('<path class="motion packet-tail"')
  expect(svg).not.toContain('<circle class="motion packet')

  // Palette hexagonal helpers
  const regularHex = memberHex('#628fd2', false)
  const coordHex = memberHex('#c26952', true)
  expect(regularHex).toContain('viewBox="0 0 12 12"')
  expect(coordHex).toContain('viewBox="0 0 12 12"')
  expect(coordHex.split('<path ').length).toBeGreaterThan(regularHex.split('<path ').length)

  const div = hexDivider(640)
  expect(div).toContain('viewBox="0 0 640 9" width="640" height="9"')
  expect(div).toContain('class="cell-c"')
  expect(hexDivider(NaN)).toContain('viewBox="0 0 200 9" width="200" height="9"')

  for (const tone of ['coordinating', 'working', 'waiting', 'failed', 'inactive'] as const) {
    const sh = sectionHex(tone)
    expect(sh).toContain('viewBox="0 0 12 12"')
    expect(sh).toContain(`var(--status-${tone})`)
  }

  expect(semanticIcon('warn')).toContain('stroke-opacity=".55"')
  expect(semanticIcon('pass')).toContain('stroke-opacity=".55"')
  expect(statusDot('coordinating')).toContain('stroke-opacity=".55"')
  expect(swarmEmblem('working')).toContain('stroke-width:1.5')
  expect(hiveArt('forage', 100)).toContain('stroke="var(--honey)"')
})

test('graph polish: unreachable glyph stays inside hex, symmetric hex dashes, tight coordinator frame, mirrored corners and living route glow', () => {
  const members = [
    ...teamOf(['coordinator', 'parser'], 'working'),
    { name: 'lost', role: 'worker' as const, type: 'worker', status: 'unreachable', model: 'sonnet', effort: 'medium', owns: '', depends: [], detail: '', posts: 0, unread: 0 },
    { name: 'idle', role: 'worker' as const, type: 'worker', status: 'not started', model: 'sonnet', effort: 'medium', owns: '', depends: [], detail: '', posts: 0, unread: 0 },
  ]
  const posts: Post[] = [{ seq: 1, agent: 'coordinator', to: ['parser'], text: '@parser go', time: '' }]
  const swarm: Swarm = { title: 'Polish', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts, members }

  const live = drawGraph(swarm, 1, new Set(), true, true, true, 0, false, Infinity).svg!
  // Unreachable signal glyph sits centered inside its hex (cy="1.3"), never jutting above y=-4.6.
  expect(live).toContain('cy="1.3" r=".9"')
  expect(live).not.toContain('M-2.2 -4.6')
  // Symmetric 6-fold dash offsets on both dashed status hexes.
  expect(live).toContain('stroke-dasharray:2.2 1.4;stroke-dashoffset:1.1')
  expect(live).toContain('stroke-dasharray:2.3 1.5;stroke-dashoffset:1.15')
  // Non-scaling pulse ring capped to avoid overflow.
  expect(live).toContain('vector-effect:non-scaling-stroke')
  expect(live).toContain('scale(1.85)')
  // Concentrically tightened coordinator double-hex frame (±21.5 / ±23.8).
  expect(live).toContain(' -21.5H')
  expect(live).toContain(' -23.8H')
  // Living route-base breathing glow in loop mode, with reduced-motion opt-out.
  expect(live).toContain('@keyframes gr')
  expect(live).toContain('.route-base{animation:none;opacity:.15}')

  // Replay mode (loopRoutes=false) omits the continuous route-base loop.
  const replay = drawGraph(swarm, 1, new Set(), true, true, false, 0, true, Infinity).svg!
  expect(replay).not.toContain('@keyframes gr')
})

// A handover chain as the roster records one: the retired member, the successor registered in its place, and so on
// down `replaced_by`. The last name stands, live.
const chainOf = (root: string, depth: number) => Array.from({ length: depth }, (_, index) => ({
  id: undefined, profile: undefined, model: '', effort: '', depends: [], owns: '', detail: '', unread: 0, posts: 1,
  name: index === 0 ? root : `${root}-${index + 1}`,
  role: 'worker', type: 'worker',
  status: index + 1 < depth ? 'killed' : 'working',
  ...(index + 1 < depth ? { replaced_by: `${root}-${index + 2}`, retiredAt: index + 1 } : {}),
}))
const handoverSwarm = (posts: Post[], members: Swarm['members']): Swarm =>
  ({ title: 'T', dir: '/r', isClosed: false, attention: [], budget: 0, tokens: {}, posts, members })

test('a chain of three retired members draws as its successor alone, badged with the name it grew out of', () => {
  const roster = [
    { ...teamOf(['coordinator'])[0]!, status: 'working' },
    ...chainOf('w', 4),
    ...teamOf(['v']),
  ]
  const posts: Post[] = [
    { seq: 1, agent: 'coordinator', to: ['w'], text: '@w', time: '' },
    { seq: 2, agent: 'w-3', to: ['v'], text: '@v', time: '' },
  ]
  const swarm = handoverSwarm(posts, roster)
  // The live member is the node, and it is the roster's own: @mentions of any generation land on it.
  expect(visibleMembers(swarm, 2).map(member => member.name)).toEqual(['coordinator', 'w-4', 'v'])
  expect(visibleMembers(swarm, 2).find(member => member.name === 'w-4')).toBe(roster[4])
  const graph = drawGraph(swarm, 2, new Set(), false, true, false, 0, false, Infinity).svg!
  expect([...graph.matchAll(/<g class="node/g)]).toHaveLength(3)
  expect(graph).not.toContain('<title>w-2')
  expect(graph).toContain('w · gen 3')
  expect(graph).toContain('coordinator to w-4')
  expect(graph).toContain('w-4 to v')
})

test('twenty-five members and five folded chains draw every mention inside SVG_LIMIT, where the chains alone do not', () => {
  const plain = Array.from({ length: 19 }, (_, index) => `p${index}`)
  const chains = Array.from({ length: 5 }, (_, index) => chainOf(`w${index}`, 4))
  const roster: Swarm['members'] = [
    { ...teamOf(['coordinator'])[0]!, status: 'working' },
    ...plain.map(name => teamOf([name])[0]!),
    ...chains.flat(),
  ]
  // 25 active members, five of them the live end of a three-deep handover chain: 40 on the roster.
  expect(roster.filter(member => member.replaced_by === undefined)).toHaveLength(25)
  expect(roster).toHaveLength(40)
  const names = roster.map(member => member.name)
  const posts: Post[] = []
  for (const [index, agent] of names.entries()) {
    for (let step = 1; step <= 12; step++) {
      const to = names[(index + step * 3) % names.length]!
      if (to !== agent) posts.push({ seq: posts.length + 1, agent, to: [to], text: `@${to}`, time: '' })
    }
  }
  const swarm = handoverSwarm(posts, roster)
  const graph = drawGraph(swarm, posts.length, new Set(), false, true)
  expect(graph.svg).toBeDefined()
  const svg = graph.svg ?? ''
  expect(new TextEncoder().encode(svg).length).toBeLessThanOrEqual(SVG_LIMIT)
  // Every mention is drawn: a redraw sheds no route, where the same board without folding sheds fourteen.
  expect(graph.hidden).toBe(0)
  // Forty members on the roster, twenty-five pills: the chains cost the drawing nothing.
  expect([...svg.matchAll(/<g class="node/g)]).toHaveLength(25)
  for (const [index] of chains.entries()) {
    expect(svg).not.toContain(`<title>w${index}-3 `)
    expect(svg).toContain(`w${index} · gen 3`)
  }
})

test('a chain too short to fold, or whose successor is hidden, stays whole', () => {
  // With w-4 hidden the three left are each someone's predecessor, so none of them may stand for the others.
  for (const [length, hidden] of [[3, []], [4, ['w-4']]] as const) {
    const roster: Swarm['members'] = [{ ...teamOf(['coordinator'])[0]!, status: 'working' }, ...chainOf('w', length)]
    const swarm = handoverSwarm([{ seq: 1, agent: 'coordinator', to: ['w'], text: '@w', time: '' }], roster)
    expect(visibleMembers(swarm, 1, new Set(hidden)).map(member => member.name)).toEqual(['coordinator', 'w', 'w-2', 'w-3'])
    const graph = drawGraph(swarm, 1, new Set(hidden), false, true, false, 0, false, Infinity).svg!
    expect([...graph.matchAll(/<g class="node/g)]).toHaveLength(4)
    expect(graph).not.toContain('gen ')
    expect(graph).toContain('coordinator to w')
  }
})

test('a replay that has not reached the live end of a chain draws the members it has', () => {
  const roster: Swarm['members'] = [
    { ...teamOf(['coordinator'])[0]!, status: 'working' },
    ...chainOf('w', 4),
  ]
  const posts: Post[] = [1, 2, 3, 4].map(seq => ({
    seq, agent: seq === 1 ? 'w' : `w-${seq}`, to: ['coordinator'], text: '@coordinator', time: '',
  }))
  const swarm = handoverSwarm(posts, roster)
  // A cursor before w-4's own post: the three retired members took part, their successor has not yet.
  expect(visibleMembers(swarm, 3, new Set(), false).map(member => member.name)).toEqual(['coordinator', 'w', 'w-2', 'w-3'])
  const graph = drawGraph(swarm, 3, new Set(), false, false, false, 0, false, Infinity).svg!
  expect([...graph.matchAll(/<g class="node/g)]).toHaveLength(4)
  expect(graph).not.toContain('gen ')
  expect(graph).toContain('w-3 to coordinator')
})
