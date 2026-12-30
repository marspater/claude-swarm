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
/**
 * One defect a verdict raises (no id: a new one, which the board numbers) or resolves; a new one of a fail names its cause.
 * From the second verdict on a piece a new one names its file in `path`; `missed` says that file did not change since the
 * last verdict, so that review missed the defect.
 */
export interface VerdictFinding { id?: string; revision?: string; status?: Ruling; evidence: string; cause?: Cause; path?: string; missed?: boolean }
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
  /** The check that runs now, while one does: its place, how many there are, its command and its start. */
  readonly step?: CheckStep
}
export interface CheckStep { readonly index: number; readonly count: number; readonly command: string; readonly started: number }

/** How far a goal is, as the board derives it: `open` is left open, with the reason in `why`; `done` needed no landing. */
export type GoalState = 'todo' | 'work' | 'reported' | 'verified' | 'landed' | 'done' | 'open'
/** One piece of a goal: a subtask registered for it, or a member tied to it. SEQ is the post that shows how far it is, 0 for none. */
export interface GoalPart {
  readonly id: string
  readonly label: string
  readonly state: GoalState
  readonly owners: readonly string[]
  readonly seq: number
  readonly why: string
}
/** One goal of the task (or, with none registered, one worker's scope), as far as the least of its `parts`. */
export interface Goal extends GoalPart { readonly parts: readonly GoalPart[] }
/** `left` is what the owners' reports did not cover, by member: a note, and no reason by itself that a goal is open. */
export interface Goals { readonly registered: boolean; readonly items: readonly Goal[]; readonly left: Readonly<Record<string, readonly string[]>> }
/** The end of a run with nothing to land, once its goals are settled: when the last member reported, in epoch seconds. */
export interface Finish { readonly at: number | null }
/** The last accepted candidate, once its work is in the project; `final` while nothing asked for since is still ahead. `at` is epoch seconds, `waived` the checks that fail without its work too and so held nothing back. */
export interface Landing { readonly candidate: string; readonly commit: string | null; readonly at: number | null; readonly final: boolean; readonly waived?: readonly string[] }

export type Policy = {
  detached_checks?: 'on' | 'off'
  gate?: 'on' | 'off'
  /** How many of the run's gates run at once: a count, or `auto` from the machine's CPUs. */
  gate_slots?: string
  /** The seconds one check may take, over every other figure ('' = twice the command's slowest recorded pass). */
  check_timeout?: string
  /** The seconds an attempt's checks may take before the leader is told ('' = from what they usually take). */
  checks_notice?: string
  /** A check that fails leaves the ones still to run unrun. */
  stop_on_failure?: 'on' | 'off'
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
  /** A pass that does not say every fix's new test was confirmed to reach its code is refused. */
  require_guarded?: 'on' | 'off'
  /** The hooks start a plain worker or a verifier that can act (board.py `hooks_start`) instead of waking the coordinator to. */
  auto_spawn?: 'on' | 'off'
  /** The fails a piece may get since its last pass, whatever they name, before the run pauses. */
  rework_cap?: '2' | '3' | '4' | '5' | '6' | '7' | '8' | '9'
  /** The model steps a member may take with no post and no edit before it is asked where it stands, and held at twice that. */
  stall_steps?: 'off' | '20' | '30' | '40' | '60' | '80' | '120' | '160'
  /** A candidate passes only when each verifier at work gave a pass of its own. */
  each_verifier?: 'on' | 'off'
  /** A verifier on a lower model family than a writer it reviews: said in attention, or its next slot is moved up too. */
  verifier_tier?: 'warn' | 'match'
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
  /** A verdict action's post: pass (VERIFIED), fail (NOT PASSED) or blocked (NOT VERIFIED). */
  outcome?: VerdictOutcome
  /** The action a report post came from, and the member one the coordinator wrote is about. Plain posts have none. */
  kind?: PostKind | 'grant'
  subject?: string
  /** A verdict's defects, each with the id the board gave it, and its rulings on earlier ids. */
  raised?: (Pick<VerdictFinding, 'evidence' | 'revision' | 'cause' | 'missed'> & { id: string })[]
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
  /** Whether the post asks its recipients something (`--ask`), the posts it answers (`--re`), and what a READY left out (`--uncovered`). */
  ask?: boolean
  re?: number[]
  uncovered?: string[]
  /** What a verifier did not read of the candidate its verdict names: a pass that lists some has partial coverage. */
  unread?: string[]
  /** The fixes whose new test it did not confirm reaches the changed code. */
  unguarded?: string[]
  /** A member's closing report, posted by the member or by the hooks for it (`post --handback`). Other posts have none. */
  handback?: true
  /** The members a coordinator's post briefs, comma-joined (`post --brief`). */
  brief?: string
  /** A board post about a candidate's detached checks, and where it was routed (`one-owner`, `no-owner`, `hooks-start`…). */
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
  /** A pass whose candidate's final checks start with it: their end wakes the coordinator, not this post. */
  final_due?: true
  /** The candidate whose verdict the post asks its verifier for. */
  requests?: string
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
  /** Latest written handover record number for this member. */
  handover?: number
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
/** `paused_by` is `advisor` on a `member_paused` whose cause is the run's limit on advisor calls, which no raised budget lifts, and `pause` on one held by name. */
/** `start` on an `unstarted` item: the hooks start this member themselves, under `auto_spawn`. */
/** `options` and `recommend` on a `paused` or `member_paused` item: the answers a `pause` offers the user. */
export type AttentionItem = { kind: string; member: string; seq: number; text: string; paused_by?: string; start?: 'hooks' | 'failed' } & Decision

/** The answers a `pause` offers the user, and the one it recommends, in the coordinator's words. */
export type Decision = { readonly options?: readonly string[]; readonly recommend?: string }

export type Swarm = {
  mood?: 'sleep' | 'forage' | 'inspect' | 'build' | 'verify' | 'relay' | 'paused' | 'attention'
  title: string
  dir: string
  /** The coordinator closed the run: nothing more is woken or called. */
  isClosed: boolean
  /** The run is paused with work ahead: one paused at its end is `finished`. */
  isPaused?: boolean
  /** Why a paused open run stays paused (roster.ts `pauseCause`); absent when it is not paused. */
  pauseCause?: 'boundary' | 'milestone-budget' | 'budget' | 'other'
  /** The words a pause of cause `other` was made with: shown, never decided on. */
  pauseReason?: string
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
  /** What the board estimates the registered team will spend; absent with no budget. */
  estimate?: number
  tokens: Record<string, number>
  /** The current unaccepted candidate's detached checks; null for none. Absent in a state stored by an older version. */
  check?: CandidateCheck | null
  /** Where the task stands: its goals, or each worker's scope. Absent when the board gave no report. */
  goals?: Goals
  landed?: Landing | null
  finished?: Finish
  /** A shared candidate was accepted and its commit is still to be made. */
  isCommitOwed?: true
  /** What the verifier could not vouch for in the candidate on the table, which is the one to accept or that landed. */
  coverage?: Pick<Post, 'unread' | 'unguarded'>
  /** The run waits at a milestone's boundary and starts the next one with nobody asked. */
  isMovingOn?: true
  /** When the run started, in epoch ms. */
  startedAt?: number
  /** Of the workers whose work a candidate waits for, how many stand reported ready. */
  readiness?: { readonly ready: number; readonly of: number }
  /** Open per-worker READY gates (queued or running); empty when none or absent. */
  gates?: OpenGate[]
  policy?: Policy
  readyToAccept?: string | null
  closedBy?: string | null
  milestones?: Milestone[]
  milestoneBoundary?: MilestoneBoundary | null
  /**
   * In a run made with `coordinator=agent`: where its coordinator stands (hooks/lease.ts `standingOf`), the context it holds, how many held
   * the role before, what refused the last one's successor, and whether a candidate is about to land, before which none is replaced.
   */
  lead?: { state: CoordinatorStanding; held?: number; former?: number; refusal?: string; isLanding?: true }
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

export type Tab = 'board' | 'attention' | 'members' | 'graph' | 'goals'

declare module 'claude-code' {
  interface McpToolInputs {
    mcp__swarm__board: {
      /** A member's actions, then the coordinator's. */
      action: 'read' | 'show' | 'who' | 'post' | 'verdict' | 'ready' | 'revise' | 'handover' | 'status' | 'diff' | 'note' |
        'init' | 'member' | 'limit' | 'grant' | 'milestone' | 'dispatch' | 'plan' | 'attention' | 'confirm' | 'retry' | 'replace' | 'pause' | 'resume' | 'close' | 'export' | 'checks' | 'goals'
      member?: string
      seq?: number
      text?: string
      /** ready: the full commit id the report covers. */
      commit?: string
      /** diff: the ref whose changes up to HEAD are written to a file. */
      base?: string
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
      /** post with brief: the parts of a long document the member needs, `DOC:KEY[,KEY]` each, a key a word in it or `L40-95`. */
      slice?: string[]
      /** ready: what the report left out, [] when it covered everything. */
      uncovered?: string[]
      /** verdict: what the verifier did not read, [] when it read everything. */
      unread?: string[]
      /** verdict: each fix whose new test was not confirmed to reach the changed code, [] when every one was. */
      unguarded?: string[]
      title?: string
      name?: string
      newName?: string
      /** member, limit, replace: `key=value` settings; goals: `id=label`, `done=id:evidence`, `open=id:reason`. */
      options?: string[]
      out?: string
      /** grant, who: comma-separated paths. */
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
