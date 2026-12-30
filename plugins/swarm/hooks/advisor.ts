// Claude Code declares its server-side advisor before each Messages send. A deferred tool can also
// be introduced or referenced later in the transcript. Only edit structured tool controls.
import { COORDINATOR, COORDINATOR_TYPE } from './lease'
import { advisorPreference, familyOf, LATEST, ranksAtLeast, sizedEffort } from './models'
import type { Roster } from './roster'

type Tool = { name?: string; type?: string; model?: string; max_uses?: number; definition?: Tool }
type Block = { type: string; name?: string; tool?: Tool; tool_name?: string; content?: string | Block | Block[] }
type Message = { role: string; content: string | Block[] }

const isAdvisor = (tool?: Tool) => tool?.name === 'advisor' || tool?.type?.startsWith('advisor_') === true

/** What a member's requests carry of the advisor beyond the run's limits. The coordinator has none of it. */
export interface MemberRules {
  /** A small or low-effort piece as its first request found it: it carries none. */
  readonly isSpared: boolean
  /**
   * An earlier request of this conversation carried the advisor: no rule here takes it away again, only a bar of the
   * run's limits does. Another list of tools rewrites the whole cache and voids the thinking, and neither the roster nor
   * a request that carries its newest message alone (`thread: continue`) can show that both are gone already (seen
   * 2026-12-28: a large member that read as cold lost it on a wake, for 125,918 tokens written again).
   */
  readonly isSent: boolean
  readonly maxUses: number
}
/** Why a member's request goes without the advisor the host offered it, as the run's log names it. */
export type AdvisorDrop = 'a small or low-effort piece' | 'no stronger than the member\'s own model' | 'barred by the run\'s limits'
/** The advisor calls a member may make in one turn where the run names no limit: past it the API answers with an error block and the turn goes on. */
const MEMBER_CALLS = 1
export const ADVISOR_SPARED = 'advisor-spared'
/** What is kept of a member's advisor: whether it goes without one, or that a request of its carried one (`isSent`). */
export type AdvisorKept = boolean | 'sent'
export const ADVISOR_SENT = 'sent'
/** What SAVED, the record in the store, holds for KEY. */
export function keptAdvisor(saved: unknown, key: string): AdvisorKept | undefined {
  if (typeof saved !== 'object' || saved === null) return undefined
  const kept: unknown = Object.entries(saved).find(([name]) => name === key)?.[1]
  return typeof kept === 'boolean' || kept === ADVISOR_SENT ? kept : undefined
}
const SPARED_KEPT = 200
let sparing: Promise<void> = Promise.resolve()
/**
 * Keeps in STORE what the agent KEY names has of the advisor, past a reload of the hooks: a conversation under way must
 * not get another set of tools because its member's size or the advisor's model was changed meanwhile. One write at a
 * time: each puts the whole record back, so two that read the same one would lose an entry.
 */
export function keepSpared(store: { get(key: string): Promise<unknown>; set(key: string, value: unknown): Promise<unknown> }, key: string, state: AdvisorKept): Promise<void> {
  const earlier = sparing
  sparing = (async () => {
    await earlier
    try {
      const kept = await store.get(ADVISOR_SPARED)
      const entries = Object.entries({ ...(kept && typeof kept === 'object' ? kept : {}), [key]: state })
      await store.set(ADVISOR_SPARED, Object.fromEntries(entries.slice(-SPARED_KEPT)))
    } catch {
      // The map in memory still holds it: only a reload would ask again.
    }
  })()
  return sparing
}

/**
 * The rules for the request of the agent known as NAME on the roster (its entry MEMBER) and as TYPE to the host.
 * Undefined for the coordinator, whoever holds the role, and for an agent neither names: it may be a coordinator being
 * started. ISSPARED is what its earlier requests had, and ISSENT whether one carried the advisor: a size changed since
 * says nothing, for an edit to the tools of a conversation under way rewrites its cache and voids its thinking.
 */
export function memberRules(caller: {
  readonly name: string; readonly type?: string; readonly member?: Roster[string]; readonly limits?: Readonly<Record<string, string>>
  readonly isSpared?: boolean; readonly isSent: boolean
}): MemberRules | undefined {
  const { name, type, member, limits, isSpared, isSent } = caller
  if (name === COORDINATOR || type === COORDINATOR_TYPE || !(member ?? type)) return undefined
  const effort = member && (member.effort || sizedEffort(member.profile || member.role || 'worker', member.size))
  return {
    isSpared: !isSent && (isSpared ?? (member?.size === 's' || effort === 'low')),
    isSent,
    maxUses: advisorCap(member, limits) ?? MEMBER_CALLS,
  }
}

const DECLARATIONS: ReadonlySet<string> = new Set(['tool_addition', 'tool_removal'])
/** Whether a block anywhere in CONTENT, nested ones included, answers to IS; a declaration of a tool is no use of it. */
function someBlock(content: Block['content'], is: (block: Block) => boolean): boolean {
  if (typeof content !== 'object' || content === null) return false
  return (Array.isArray(content) ? content : [content]).some(block => !DECLARATIONS.has(block.type) && (is(block) || someBlock(block.content, is)))
}
/** A call of the advisor or its answer: without the tool, a call still open has the API refuse the request. */
const isAdvice = (block: Block): boolean => isAdvisor(block) || block.type === 'advisor'

export function filterAdvisor(body: string, barred: readonly string[], preferred?: string, memberModel?: string, maxEffort?: string, onAdvisor?: (model: string) => void, maxUses?: number, rules?: MemberRules, onDropped?: (why: AdvisorDrop) => void): string {
  if (!barred.length && !preferred && !memberModel && !maxEffort && !maxUses && !rules) return body
  const request = JSON.parse(body) as { model?: string; output_config?: { effort?: string | number }; tools?: Tool[]; messages?: Message[]; tool_choice?: Tool }
  if (!Array.isArray(request.messages)) return body
  const forbidden = (tool: Tool) => {
    const family = familyOf(tool.model ?? '')
    return !Object.hasOwn(LATEST, family) || barred.includes(family) || (preferred && family === 'opus' && familyOf(request.model ?? '') === 'fable')
  }
  let changed = false
  if (memberModel && request.model !== memberModel) {
    request.model = memberModel
    changed = true
  }
  const levels = ['low', 'medium', 'high', 'xhigh', 'max']
  if (maxEffort && levels.includes(maxEffort)) {
    const current = request.output_config?.effort
    if (typeof current !== 'string' || !levels.includes(current) || levels.indexOf(current) > levels.indexOf(maxEffort)) {
      request.output_config = { ...request.output_config, effort: maxEffort }
      changed = true
    }
  }
  const select = (tool: Tool) => {
    // Its own name for the pin: a parameter's narrowing does not survive into a callback, and every branch below reads it.
    const pin = preferred
    if (!pin) return
    if (barred.includes('opus') && tool.model === LATEST.sonnet && !barred.includes('sonnet') &&
        (pin !== LATEST.fable || barred.includes('fable'))) return
    // Fable escalation requires the host to have offered that exact advisor; anything else it did not offer reads as the
    // newest Opus. A family the run barred after the pin was set (`fable=none` on a pinned Fable) moves there too,
    // instead of taking the tool away for the rest of the turn: the turn keeps a specialist to consult, and the bar
    // holds — an Opus the run also bars is still removed below.
    const opus = LATEST.opus ?? pin
    const wanted = pin === LATEST.fable && tool.model !== LATEST.fable ? opus : pin
    const model = barred.includes(familyOf(wanted)) ? opus : wanted
    if (model !== tool.model) {
      tool.model = model
      changed = true
    }
  }
  const limitUses = (tool: Tool): void => {
    if (!maxUses || (tool.max_uses !== undefined && tool.max_uses <= maxUses)) return
    tool.max_uses = maxUses
    changed = true
  }
  const holds = (is: (block: Block) => boolean): boolean => request.messages!.some(message => someBlock(message.content, is))
  const isFree = rules !== undefined && !rules.isSent && !holds(isAdvice)
  // Once set it stays: no later declaration brings back an advisor this request goes without.
  let without: AdvisorDrop | undefined = isFree && rules.isSpared ? 'a small or low-effort piece' : undefined
  const isRefused = (tool: Tool): boolean => {
    if (isFree && ranksAtLeast(request.model ?? '', tool.model ?? '')) without ??= 'no stronger than the member\'s own model'
    const why = without ?? (forbidden(tool) ? 'barred by the run\'s limits' : undefined)
    if (why) onDropped?.(why)
    return why !== undefined
  }
  const declaration = request.tools?.find(isAdvisor)
  if (declaration) {
    select(declaration)
    limitUses(declaration)
  }
  let blocked = declaration === undefined || isRefused(declaration)
  if (declaration?.model && !blocked) onAdvisor?.(declaration.model)
  if (declaration && blocked) {
    request.tools = request.tools!.filter(tool => !isAdvisor(tool))
    changed = true
  }

  request.messages = request.messages.flatMap(message => {
    if (!Array.isArray(message.content)) return [message]
    if (message.role === 'user' && blocked) {
      // ToolSearch may have returned a reference in an earlier, unrestricted turn.
      const content = message.content.map(block => {
        if (block.type !== 'tool_result' || !Array.isArray(block.content)) return block
        const kept = block.content.filter(item => item.type !== 'tool_reference' || item.tool_name !== 'advisor')
        if (kept.length === block.content.length) return block
        changed = true
        return { ...block, content: kept }
      })
      return [{ ...message, content }]
    }
    if (message.role !== 'system') return [message]
    const content = message.content.filter(block => {
      if (block.type !== 'tool_addition' && block.type !== 'tool_removal') return true
      const tool = block.tool?.definition ?? block.tool
      if (!tool || !isAdvisor(tool)) return true
      if (block.type === 'tool_addition') {
        if (block.tool?.type === 'tool_definition') {
          select(tool)
          limitUses(tool)
        }
        const declared = block.tool?.type === 'tool_definition' ? tool : declaration
        blocked = !declared || isRefused(declared)
      }
      if (!blocked && block.type === 'tool_addition' && tool.model) onAdvisor?.(tool.model)
      return !blocked
    })
    if (content.length === message.content.length) return [message]
    changed = true
    return content.length ? [{ ...message, content }] : []
  })
  if (blocked && (isAdvisor(request.tool_choice) || (changed && !request.tools?.length && request.tool_choice))) {
    delete request.tool_choice
    changed = true
  }
  return changed ? JSON.stringify(request) : body
}

/**
 * The advisor calls a member's request allows in one turn: the API refuses the ones past it (`max_uses`), the only
 * place an advisor call can be refused, since no tool hook runs for it. It is what the board fixed when the member
 * started, and the run's limit until the board has its address: another figure later would edit the tools of a
 * conversation under way, which rewrites its whole cache and voids its thinking. The API counts a turn at a time, so the
 * board also pauses a member whose turns together pass the limit (board.py `member_stop`).
 */
export function advisorCap(member: { readonly id?: string; readonly advisor_calls?: number } | undefined, limits: Readonly<Record<string, string>> | undefined): number | undefined {
  const calls = member?.id ? member.advisor_calls : Number(limits?.advisor_calls)
  return calls !== undefined && Number.isSafeInteger(calls) && calls > 0 ? calls : undefined
}

/**
 * The advisor a coordinator request carries: the pin its turn started with, and the run's own preference without one.
 * A limit set mid-run changes nothing here until the next turn starts, where a swapped model would rewrite the cache of
 * everything the turn has said (six logged mid-turn flips rewrote 645k raw tokens; four turn-start ones under 1k each).
 */
export function carriedAdvisor(pin: string | undefined, limits: Record<string, string> | undefined): string | undefined {
  return pin ?? advisorPreference(limits)
}

/**
 * A coordinator request the run no longer answers — before its first bind, after its close — keeps the pin its turn
 * started with, and no bar: a bar speaks only for a run that is open and read. A conversation that never pinned sends
 * its body as the host wrote it.
 */
export function pinnedRequest(pin: string | undefined, body: string): string {
  return pin === undefined ? body : filterAdvisor(body, [], pin)
}

/**
 * The advisor a coordinator request carries of the pin alone: a member's limits are the roster's to speak for, and a
 * member request reads them live, so only the coordinator's own conversation carries the pin its turn started with.
 */
export function requestAdvisor(agentId: string | undefined, pin: string | undefined): string | undefined {
  return agentId === undefined ? pin : undefined
}

/**
 * The advisor a coordinator turn starts with, a turn boundary's decision and no other's: an open run's own preference
 * takes the pin's place here — a non-bar one such as `advisor=fable` promotes — and a pin whose run is over (`release`)
 * leaves none, released by a turn that ended with no run bound or by the run being let go.
 *
 * A pin that is only unread now is kept: a typed `/swarm:swarm` raises `command.run` before its turn and `turn.start`
 * before the first model call, so no run is open at that boundary although the turn may bind one yet, and a roster that
 * could not be read is no proof the run ended. `release` defaults to the unconditional release the helper had before
 * the flag existed, for a caller that has no turn history to consult.
 */
export function advisorAtTurnStart(
  pin: string | undefined,
  run: { limits?: Record<string, string> } | undefined,
  release = true,
): string | undefined {
  if (pin === undefined) return undefined
  if (run !== undefined) return advisorPreference(run.limits)
  return release ? undefined : pin
}

/**
 * Whether the pin generation a decision captured is still the conversation's own. `/swarm:swarm` counts one up for each
 * pin it sets, and a kill or a /clear moves past the pins of the conversation it left; a decision taken before an await
 * carries the number it saw, so what awaits it acts on that pin and no newer one.
 */
export function samePin(captured: number, current: number): boolean {
  return captured === current
}

/**
 * Whether a coordinator turn that ended leaves the pin for the next turn start to drop: with no run bound, and for the
 * pin generation it captured. A `/swarm:swarm` typed while the completion read its roster has pinned again, and the
 * turn that follows is that invocation's — its pin stays until that turn itself ends with no run bound.
 */
export function releasesPin(dir: string, captured: number, current: number): boolean {
  return dir === '' && samePin(captured, current)
}
