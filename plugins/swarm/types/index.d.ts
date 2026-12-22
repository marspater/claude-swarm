/** A verdict action's outcome: pass (VERIFIED), fail (NOT PASSED) or blocked (NOT VERIFIED). */
export type VerdictOutcome = 'pass' | 'fail' | 'blocked'
/** The board action that wrote a report post: a READY, a REVISE or an investigator's FINDING. */
export type PostKind = 'ready' | 'revise' | 'finding'
/** A verifier's ruling on a finding: closed, or kept open. */
export type Ruling = 'resolved' | 'open'
/** A worker's answer, in its READY, to one open finding of its own. */
export interface FindingAnswer { status: 'fixed' | 'disputed'; evidence: string }
/** What a failure came from, one of a closed set (tests/parity.json `causes`): a design is a render or redline off the spec, a review a defect found by reading the diff. */
export type Cause = 'compile' | 'unit' | 'integration' | 'seam' | 'hygiene' | 'spec-miss' | 'design' | 'review' | 'infra'
/** One defect a verdict raises (no id: a new one, which the board numbers) or resolves; a new one of a fail names its cause. */
export interface VerdictFinding { id?: string; revision?: string; status?: Ruling; evidence: string; cause?: Cause }
/** Where a candidate's detached checks stand (the board's `check.state`): waiting or running, then one terminal state. */
export type CheckState = 'queued' | 'running' | 'green' | 'code-failure' | 'timeout' | 'infrastructure'
/** The detached checks of the current unaccepted candidate, as `attention --json` reports them. Times are epoch seconds. */
export interface CandidateCheck {
  readonly candidate: string
  readonly token: string
  readonly state: CheckState
  readonly queued: number
  readonly started: number | null
  readonly finished: number | null
  /** What decided the state (`exit`, `timeout`, `dirty`, `killed`…), and the first failing result's class. */
  readonly reason: string | null
  readonly class: string | null
  readonly tries: number
}

export type Policy = {
  detached_checks?: 'on' | 'off'
  gate?: 'on' | 'off'
  wake_on_ready: 'on' | 'off'
  wake_on_turn_end: 'on' | 'off'
  wake_on_note: 'on' | 'off'
  auto_grant: 'on' | 'off'
  protected: string
  accept: 'user' | 'coordinator' | 'preapproved'
  close: 'user' | 'coordinator' | 'preapproved'
  handover?: 'on' | 'off'
  /** The engine hands a piece to a successor at a READY that leaves work over, or before a cold wake. */
  auto_handover?: 'on' | 'off'
  context_cap?: string
  milestone_compact?: 'on' | 'off'
  /** The context the hooks compact the coordinator's conversation at, when the window allows no lower one ('' = theirs). */
  compact_at?: string
  fresh_verifier?: 'on' | 'off'
  /** Who coordinates: the user's conversation, or an agent of its own. Set by init alone. */
  coordinator?: 'session' | 'agent'
}

export type Milestone = {
  name: string
  scope: string
  budget?: number
  accept?: 'user' | 'coordinator' | 'preapproved'
  stage: 'planned' | 'started' | 'accepted'
  base?: string
  spent_at_start?: number
  started_seq?: number
  candidate?: string
  landed?: string
  spent?: number
  record?: string
  overrun?: boolean
}

export type MilestoneBoundary = {
  accepted: string
  next: string
  record: string
  landed: string
}

export type ApprovalNotice = {
  what: 'accept' | 'commit' | 'close'
  candidate?: string
  why?: string
}

export type Post = {
  seq: number
  agent: string
  text: string
  time: string
  /** The live members the post reaches, its sender left out. */
  to: string[]
  /** The full commit id a READY reported, when it reported one. */
  revision?: string
  /** A READY's base: the project's HEAD when it was posted, a full commit id. Its diff is the net diff since, of its files. */
  base?: string
  /** Full commit ids a READY with a base also leaves out of its diff; never empty. */
  except?: string[]
  /** A VERIFIED of a partial candidate, and the workers it covered: not the run's pass. */
  partial?: true
  members?: string[]
  /** The workers a verifier's NOT PASSED rejects, and the candidate a verifier's verdict answers. */
  rejects?: string[]
  candidate?: string
  /** A verdict action's post: pass (VERIFIED), fail (NOT PASSED) or blocked (NOT VERIFIED). Older verdicts have none. */
  outcome?: VerdictOutcome
  /** The action a report post came from, and the member one the coordinator wrote is about. Plain and older posts have none. */
  kind?: PostKind | 'grant'
  subject?: string
  /** A verdict's defects, each with the id the board gave it, and its rulings on earlier ids. */
  raised?: (Pick<VerdictFinding, 'evidence' | 'revision' | 'cause'> & { id: string })[]
  /** A `raised` list holding an entry no record could be read from: kept as evidence, since the board refuses the
   * whole list once one entry is unreadable and the wake must not be suppressed on what is left. */
  raisedUnreadable?: true
  /** The ids a verdict raises or re-raises: the findings its rejected workers owe an answer to. */
  findings?: string[]
  rulings?: Record<string, Ruling>
  /** A `rulings` field that arrived in no shape the board reads as a mapping: kept as evidence, since the board reads
   * such a verdict's rulings as open and the wake rules must too. */
  rulingsUnreadable?: true
  /** A READY's answers to the open findings of its worker, and the hygiene cases it declares (`KIND: target`). */
  answers?: Record<string, FindingAnswer>
  declares?: string[]
  /** How the candidate a verdict answers lands: an isolated acceptance needs no coordinator turn, a shared one owes
   * its commit to one. */
  mode?: 'shared' | 'isolated'
  /** Whether the post asks its recipients something (`--ask`), the posts it answers (`--re`), and what a READY left out (`--uncovered`). Older posts have none. */
  ask?: boolean
  re?: number[]
  uncovered?: string[]
  /** A member's closing report, posted by the member or by the hooks for it (`post --handback`). Older and other posts have none. */
  handback?: true
  /** The members a coordinator's post briefs, comma-joined (`post --brief`). Older posts are read by their BRIEF heading. */
  brief?: string
  /** Whom a 0.4.12 brief's first line assigned when it was posted; later posts carry `brief` instead. */
  addressed?: string[]
  /** A board post about a candidate's detached checks, and where a failed one was routed (`one-owner`, `no-owner`…). */
  check?: Pick<CandidateCheck, 'candidate' | 'token' | 'state'>
  route?: string
  /** A board post about a worker's failed READY gate. */
  gate?: { member: string; seq: number; commit: string; token: string; state: string }
  /** Paths requested by an active writer beyond its paths=, and whether auto-grant granted them. */
  needs?: string[]
  granted?: true
  /** A board post asking the coordinator or user for an approval/landing step. */
  approval?: ApprovalNotice
  /** Engine notice tag (prepare-failed, dispatch-stuck, resumed). */
  notice?: string
  /** Set on the team-completing READY when no plan is recorded. */
  owes_prepare?: true
  /** Post's milestone transition info. */
  milestone?: { name: string; stage: 'accepted' | 'started'; next?: string | null; landed?: string; record?: string | null }
}

/** An open per-worker READY gate (queued or running), as `attention --json` reports it. */
export interface OpenGate {
  readonly member: string
  readonly seq: number
  readonly commit: string
  readonly state: string
  readonly token: string
  readonly queued: number | null
  readonly started: number | null
}

export type MemberStatus =
  | 'coordinating'
  | 'idle'
  | 'working'
  | 'waiting'
  | 'not in session'
  | 'not started'
  | 'failed'
  | 'stopped'
  | 'unreachable'
  | 'killed'
  | 'closed'

export type Member = {
  name: string
  role: string
  profile?: string
  /** The agent's address, once the coordinator has recorded it. */
  id?: string
  /** The model and effort it runs at: the roster's, else its type's default. */
  model: string
  effort: string
  /** The agent type behind it: `coordinator`, `worker`, `verifier`, `designer`, `explorer`, `investigator` or `architect`. */
  type: string
  /** The members whose READY it waits for, and what it owns, as the roster records them. */
  depends: string[]
  owns: string
  /** `coordinating` (in a turn) or `idle` (between turns) for the coordinator; for a member `working`, `waiting` (its agent ended), `not in session` (this session lists no agent of its), `not started`, `failed`, `stopped` (its agent was killed while it is still on the roster), `unreachable`, `killed` (retired), or in a closed run `closed` (there at the close). */
  status: MemberStatus | (string & {})
  /** What a member that is not working waits for, in words; empty when nothing is pending. A member paused on its own token budget says so even while it works. */
  detail: string
  /** Paused on its own token budget. */
  isPaused?: boolean
  /** Read-only specialist or capped member that reached the context ceiling; the board wakes it no more. */
  isHeavy?: boolean
  /** Latest written handover record number for this member. */
  handover?: number
  /** Context ceiling marker set by `account` when the member hits its stop. */
  ceiling?: string
  /** Dead ends recorded on the member for its successor. */
  dead_ends?: string[]
  /** Milestone this member belongs to. */
  milestone?: string
  /** `'1'` when the member belongs to a milestone that has not started yet. */
  milestone_held?: '1'
  /** `'1'` when a verifier waits for a candidate's detached checks: only a candidate wakes it. */
  checks_held?: '1'
  /** Retired on the roster, but its underlying agent is still running. */
  isZombie?: boolean
  /** The usage keys of the addresses it ran under before its current one: its spend is theirs and its current key's. */
  spentAs?: string[]
  /** The post count the roster had when it was retired (`retired_at`), and why it was retired. */
  retiredAt?: number
  why?: string
  /** The member registered in its place on retirement (the board's `replaced_by`): one link of a handover chain. */
  replaced_by?: string
  /** The post that last woke it (`last_nudged_seq`): the card says what it was woken for. */
  lastNudged?: number
  unread: number
  posts: number
}

/** One thing that needs someone, and the board post (0 for none) that shows it. */
export type AttentionItem = { kind: string; member: string; seq: number; text: string }

export type Swarm = {
  mood?: 'sleep' | 'forage' | 'inspect' | 'build' | 'verify' | 'relay' | 'paused' | 'attention'
  title: string
  dir: string
  /** The coordinator closed the run: nothing more is woken or called. */
  isClosed: boolean
  isPaused?: boolean
  /** Why a paused open run stays paused (roster.ts `pauseCause`); absent when it is not paused. */
  pauseCause?: 'boundary' | 'milestone-budget' | 'budget' | 'other'
  /** The last candidate landed and nothing is asked of anyone since (`attention --json`'s `resting`). */
  isResting?: true
  /** The newest posts only; `total` counts them all. */
  posts: Post[]
  /** Every post on the board. Absent in a state stored by an older version. */
  total?: number
  /** Mention counts, keyed `from>to`, of the posts no longer in `posts`. */
  earlierEdges?: Record<string, number>
  members: Member[]
  attention: AttentionItem[]
  attentionUnavailable?: boolean
  /** The run's token budget; 0 for none. */
  budget: number
  /** The total the user let the budget rise to by itself; absent when that is no more than the budget. */
  budgetEnvelope?: number
  tokens: Record<string, number>
  /** The current unaccepted candidate's detached checks; null for none. Absent in a state stored by an older version. */
  check?: CandidateCheck | null
  /** Open per-worker READY gates (queued or running); empty when none or absent. */
  gates?: OpenGate[]
  policy?: Policy
  readyToAccept?: string | null
  closedBy?: string | null
  milestones?: Milestone[]
  milestoneBoundary?: MilestoneBoundary | null
  /** In a run made with `coordinator=agent`: where its coordinator stands and the context it holds (hooks/lease.ts `standingOf`). */
  lead?: { state: CoordinatorStanding; held?: number }
}

/** Why the leader has a run again. `unknown` is for a run whose record names no reason: it is never guessed. */
export type ReturnReason = 'unreachable' | 'replaced' | 'unknown'
/**
 * Where the coordinator of a run made with `coordinator=agent` stands, from the roster's own fields. `hasNotes` says
 * whether the last coordinator's handover record was written; absent, the pane says nothing about it.
 */
export type CoordinatorStanding =
  | { readonly kind: 'unstarted' | 'starting' | 'working' | 'waiting' | 'unanswered' | 'handing-over' }
  | { readonly kind: 'changing' | 'succeeding'; readonly hasNotes?: boolean }
  | { readonly kind: 'returned'; readonly why: ReturnReason }

export type Tab = 'board' | 'attention' | 'members' | 'graph'

declare module 'claude-code' {
  interface McpToolInputs {
    mcp__swarm__board: {
      /** A member's actions, then the coordinator's. */
      action: 'read' | 'show' | 'post' | 'verdict' | 'ready' | 'revise' | 'handover' | 'status' |
        'init' | 'member' | 'limit' | 'grant' | 'milestone' | 'dispatch' | 'plan' | 'attention' | 'confirm' | 'retry' | 'replace' | 'pause' | 'resume' | 'close' | 'export' | 'checks'
      member?: string
      seq?: number
      text?: string
      /** ready: the full commit id the report covers. */
      commit?: string
      /** verdict: the outcome, the candidate it answers, the workers a fail rejects, its defects and its rulings. */
      outcome?: VerdictOutcome
      candidate?: string
      rejects?: string[]
      findings?: VerdictFinding[]
      rulings?: Record<string, Ruling>
      /** ready: an answer to each open finding, and the hygiene cases the report declares (as prepare's --allow). */
      answers?: Record<string, FindingAnswer>
      declares?: string[]
      /** post, ready, revise: whether it needs an answer from its addressee (required); post, ready, revise, verdict: the posts it answers. */
      ask?: boolean
      re?: number[]
      /** post (the coordinator's): the member this post briefs, or several comma-separated for a shared brief. */
      brief?: string
      /** ready: what the report left out, [] when it covered everything. */
      uncovered?: string[]
      title?: string
      name?: string
      newName?: string
      /** member, limit, replace: `key=value` settings. */
      options?: string[]
      out?: string
      /** grant: comma-separated paths. */
      paths?: string
      /** post with ask=true: files needed beyond paths=. */
      needs?: string[]
      /** handover: at most three dead ends (what was tried and why it failed), each at most 280 chars. */
      dead_ends?: string[]
    }
  }

  interface PluginState {
    /** `replay` is the seq the graph shows; 0 follows the newest post. */
    swarm: { swarm: Shaped<Swarm>; tab: Tab; replay: number; loadError: string; isPlaying: boolean; livePulse: number; earlier: number; latestOnly: boolean; hideInactive: boolean; hideRetired: boolean; expandAll: boolean; expanded: number; inspected: Post | null; history: { dir: string; posts: Post[] } | null; run: string; query: string; diff: { seq: number; text: string } }
  }
}
