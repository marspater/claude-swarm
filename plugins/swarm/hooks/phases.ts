/**
 * The later phases of a run, and the reference the hooks inline into the wake that opens each one.
 *
 * The coordinator's later phases left SKILL.md for one plain-Markdown reference each. A reference the coordinator reads
 * costs it a round trip, and its copy is re-read at every later step of the run, so the hooks read the five files once
 * at the skill's load and carry the one that applies inside the wake that opens its phase: once per phase, per
 * conversation. Every decision here reads structured board fields — attention items, post kinds and fields, milestone
 * stages, run state — never a post's wording.
 */
import type { AttentionItem, CandidateCheck, Milestone, MilestoneBoundary, OpenGate, Post } from '../types'

/** The phases whose reference is inlined, in the order a run usually reaches them. */
export const PHASES = ['verification', 'rework', 'milestones', 'finishing', 'investigations'] as const
/** One of them: the name its reference file, `references/<phase>.md`, carries. */
export type Phase = (typeof PHASES)[number]

/** What the skill's load read of each reference. A phase absent here had no readable file, and it stays silent. */
export type PhaseReferences = Readonly<Partial<Record<Phase, string>>>

/**
 * A wake's state as the board's own fields report it: what the coordinator is woken for, and what each phase's opening
 * is decided from. `posts` are the posts this wake delivers.
 */
export type PhaseSignal = {
  /** `attention --json`'s open items, by kind. */
  readonly items: readonly AttentionItem[]
  /** The current unaccepted candidate's detached checks: any record means verification is live. */
  readonly checks?: CandidateCheck | null
  /** Open per-worker READY gates: a verdict is due on each commit. */
  readonly gates?: readonly OpenGate[]
  /** The milestone the run waits to start, and every milestone's stage. */
  readonly boundary?: MilestoneBoundary | null
  readonly milestones?: readonly Milestone[]
  /** The posts this wake delivers. */
  readonly posts: readonly Post[]
  /** The candidate the board says passed and waits on an accept. */
  readonly readyToAccept?: string | null
  /** The run waits, its last candidate landed and nothing posted since. */
  readonly resting?: boolean
  readonly closed: boolean
  /** The run never had a member that writes, so a report owes no candidate, though it still wakes the coordinator. */
  readonly isReadOnly?: boolean
}

const VERIFICATION_ITEMS: ReadonlySet<string> = new Set(['checks', 'dispatch', 'stale'])
const REWORK_ITEMS: ReadonlySet<string> = new Set(['rework', 'dispute'])
const INVESTIGATION_ITEMS: ReadonlySet<string> = new Set(['review', 'uncovered'])

const kindsIn = (signal: PhaseSignal, kinds: ReadonlySet<string>): boolean =>
  signal.items.some(item => kinds.has(item.kind))
const anyPost = (signal: PhaseSignal, holds: (post: Post) => boolean): boolean => signal.posts.some(holds)

/** A verdict that asks for changes, and a REVISE, which asks the coordinator for one. */
const asksForRework = (post: Post): boolean => post.outcome === 'fail' || post.kind === 'revise'
const startsMilestone = (post: Post): boolean => post.milestone?.stage === 'started'
const asksApproval = (post: Post): boolean => post.approval !== undefined
const isFinding = (post: Post): boolean => post.kind === 'finding'
const owesPrepare = (post: Post): boolean => post.owes_prepare === true

/**
 * What opens each phase, from the board's structured fields: checks owed or a verdict due, a verdict or REVISE that
 * asks for changes, a milestone's start or a boundary, the run closing or ready to accept, and a finding to review —
 * the audit shape `investigations.md` covers, which the `review` item and a FINDING post both record.
 */
const OPENS: Record<Phase, (signal: PhaseSignal) => boolean> = {
  verification: signal => Boolean(signal.checks) || (signal.gates?.length ?? 0) > 0 ||
    kindsIn(signal, VERIFICATION_ITEMS) || (signal.isReadOnly !== true && anyPost(signal, owesPrepare)),
  rework: signal => kindsIn(signal, REWORK_ITEMS) || anyPost(signal, asksForRework),
  milestones: signal => Boolean(signal.boundary) || anyPost(signal, startsMilestone),
  finishing: signal => Boolean(signal.readyToAccept) || signal.resting === true || signal.closed ||
    anyPost(signal, asksApproval),
  investigations: signal => kindsIn(signal, INVESTIGATION_ITEMS) || anyPost(signal, isFinding),
}

/** The phases this wake's state has open, in PHASES order. */
export function phasesOpen(signal: PhaseSignal): readonly Phase[] {
  return PHASES.filter(phase => OPENS[phase](signal))
}

/** How a wake introduces each reference: which file it replaces a read of, and that it is sent once. */
const INTRO: Record<Phase, string> = {
  verification: 'Verification is open on this run, so its reference follows, sent once: read references/verification.md no more.',
  rework: 'Rework is open on this run, so its reference follows, sent once: read references/rework.md no more.',
  milestones: 'The run is at a milestone step, so its reference follows, sent once: read references/milestones.md no more.',
  finishing: 'The run is at its landing and closing step, so its reference follows, sent once: read references/finishing.md no more.',
  investigations: 'Findings are open on this run, so the reference for them follows, sent once: read references/investigations.md no more.',
}

/** The text a wake gains, and the phases it inlined: `text` is '' when this wake opens nothing new. */
export type PhaseInlining = { readonly text: string; readonly opened: readonly Phase[] }

const bodyOf = (refs: PhaseReferences, phase: Phase): string => (refs[phase] ?? '').trim()

/**
 * The reference of each phase this wake opens that no earlier wake of this conversation carried. A phase whose file
 * could not be read is left out, and left untold, so a later load that read it can still send it.
 */
export function inlinePhases(signal: PhaseSignal, told: ReadonlySet<Phase>, refs: PhaseReferences): PhaseInlining {
  const opened = phasesOpen(signal).filter(phase => !told.has(phase) && bodyOf(refs, phase) !== '')
  return { text: opened.map(phase => `${INTRO[phase]}\n\n${bodyOf(refs, phase)}`).join('\n\n'), opened }
}

/**
 * The phases told after a wake came back: what it carried once the host took it. A wake the host dropped records no
 * receipt and takes none back: two wakes carrying the same phase, one taken and the other dropped, leave it told, and a
 * phase neither wake was taken with stays owed.
 */
export function toldAfter(told: ReadonlySet<Phase>, carried: readonly Phase[], isTaken: boolean): ReadonlySet<Phase> {
  if (!isTaken) return told
  const next = new Set(told)
  for (const phase of carried) next.add(phase)
  return next
}

/** A wake's reference and the marks it leaves: what it may carry, and the phases told once it has been handed over. */
export type PhaseTake = { readonly inlining: PhaseInlining; readonly told: ReadonlySet<Phase> }

/**
 * What one wake takes from the phases owed, and the marks that go with it. A phase is marked told as its wake is handed
 * to the host, not when the wake's receipt comes back: up to three wakes leave a single poll, and a poll that begins
 * before a receipt returns read the phase as still owed and carried the same reference a second time. Taken per wake,
 * so the second wake of a poll carries what the first did not.
 */
export function takePhases(signal: PhaseSignal, told: ReadonlySet<Phase>, refs: PhaseReferences): PhaseTake {
  const inlining = inlinePhases(signal, told, refs)
  return { inlining, told: toldAfter(told, inlining.opened, true) }
}

/**
 * The marks after a wake the host dropped: the phases it carried are owed again, since their text reached no
 * conversation. A drop takes back only what that wake carried.
 */
export function untoldAfter(told: ReadonlySet<Phase>, carried: readonly Phase[]): ReadonlySet<Phase> {
  if (!carried.some(phase => told.has(phase))) return told
  const next = new Set(told)
  for (const phase of carried) next.delete(phase)
  return next
}
