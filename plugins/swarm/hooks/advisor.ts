// Claude Code declares its server-side advisor before each Messages send. A deferred tool can also
// be introduced or referenced later in the transcript. Only edit structured tool controls.
import { advisorPreference, familyOf, LATEST } from './models'

type Tool = { name?: string; type?: string; model?: string; definition?: Tool }
type Block = { type: string; tool?: Tool; tool_name?: string; content?: string | Block[] }
type Message = { role: string; content: string | Block[] }

const isAdvisor = (tool?: Tool) => tool?.name === 'advisor' || tool?.type?.startsWith('advisor_') === true

export function filterAdvisor(body: string, barred: readonly string[], preferred?: string, memberModel?: string, maxEffort?: string, onAdvisor?: (model: string) => void): string {
  if (!barred.length && !preferred && !memberModel && !maxEffort) return body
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
    if (!preferred) return
    if (barred.includes('opus') && tool.model === LATEST.sonnet && !barred.includes('sonnet') &&
        (preferred !== LATEST.fable || barred.includes('fable'))) return
    // Fable escalation requires the host to have offered that exact advisor.
    const model = preferred === LATEST.fable && tool.model !== LATEST.fable ? LATEST.opus : preferred
    if (model !== tool.model) {
      tool.model = model
      changed = true
    }
  }
  const declaration = request.tools?.find(isAdvisor)
  if (declaration) select(declaration)
  let blocked = declaration === undefined || forbidden(declaration)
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
        if (block.tool?.type === 'tool_definition') select(tool)
        blocked = block.tool?.type === 'tool_definition' ? forbidden(tool) : !declaration || forbidden(declaration)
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
 * The advisor a coordinator turn starts with, a turn boundary's decision and no other's: the pin its previous turn set
 * holds while the run it serves is open, and lets the run's own preference take its place — a non-bar one such as
 * `advisor=fable` promotes here, and a run that closed or never bound leaves no pin at all.
 */
export function advisorAtTurnStart(pin: string | undefined, run: { limits?: Record<string, string> } | undefined): string | undefined {
  return pin === undefined || run === undefined ? undefined : advisorPreference(run.limits)
}
