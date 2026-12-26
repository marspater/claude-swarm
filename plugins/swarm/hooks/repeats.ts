// What one member repeats within a turn: the same call with the same result, and the same call refused again. Pure,
// read by register.tsx at each end of a member's tool call. Everything here is decided on digests and counts.

/** The same call with the same result this many times in a row, with no change between, has its next one refused. */
export const SAME_RESULTS = 3
/** The same call refused in this many model steps ends the member's turn. */
export const SAME_REFUSALS = 3

export const EDIT_TOOLS: ReadonlySet<string> = new Set(['Edit', 'Write', 'NotebookEdit'])
const SHELL_TOOL = 'Bash'
// The host's own fields on a call, which the tool never sees and which differ from one call to the next.
const ENVELOPE: ReadonlySet<string> = new Set(['tool', 'tool_use_id', 'agentId', 'requestMeta', 'consent'])
// What a command is called and how long it may run change nothing it does.
const SHELL_LABELS: ReadonlySet<string> = new Set(['description', 'timeout'])

/** What a call asks for, as the text its digest is taken of: the tool and its own arguments. */
export function callText(call: { readonly tool: string }): string {
  const isLabel = (key: string): boolean => ENVELOPE.has(key) || (call.tool === SHELL_TOOL && SHELL_LABELS.has(key))
  return JSON.stringify([call.tool, Object.entries(call).filter(([key]) => !isLabel(key)).sort(([a], [b]) => a.localeCompare(b))])
}

/** What a finished call says about itself: `isReadOnly` is the host's word that its input changes nothing. */
export interface CallEnd {
  readonly tool: string
  readonly result: string
  readonly isError: boolean
  readonly isReadOnly: boolean
}

/** One member's turn. A new turn starts a new one: what woke the member may have changed what a call answers. */
export class Repeats {
  #step = 0
  readonly #results = new Map<string, { readonly result: string; readonly times: number }>()
  readonly #refusals = new Map<string, { readonly step: number; readonly times: number }>()

  /** The model answers again: a call refused twice in one response is one refusal the member has not read yet. */
  stepped(): void {
    this.#step++
  }

  /** Whether CALL gave the same result as often as it may. */
  isSpent(call: string): boolean {
    return (this.#results.get(call)?.times ?? 0) >= SAME_RESULTS
  }

  /**
   * CALL ran. An edit, or another call the host does not mark read-only, may have changed what every other call answers.
   * Counted are commands, calls that only read, and calls that failed: a click sent again is no repeat.
   */
  ran(call: string, end: CallEnd): void {
    const isChange = EDIT_TOOLS.has(end.tool) ? !end.isError : !end.isReadOnly
    const before = this.#results.get(call)
    if (isChange) this.#results.clear()
    if (end.tool !== SHELL_TOOL && !end.isReadOnly && !end.isError) return
    this.#results.set(call, { result: end.result, times: before?.result === end.result ? before.times + 1 : 1 })
  }

  /** CALL was refused: in how many steps so far. */
  refused(call: string): number {
    const before = this.#refusals.get(call)
    if (before?.step === this.#step) return before.times
    const times = (before?.times ?? 0) + 1
    this.#refusals.set(call, { step: this.#step, times })
    return times
  }

  /** CALL is let through again, whatever refused it before. */
  allowed(call: string): void {
    this.#refusals.delete(call)
  }
}
