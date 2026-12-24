// The live graph's settle: a status change is held while a packet is in flight, and a fallback redraw finishes the
// settle the packet-end redraw would have. The fallback is owed once per pair — the frame drawn and the statuses held,
// compared structurally here, names as a set — because a render for any other reason asks again with the same pair,
// and re-arming then ran the 50 ms floor on for as long as a packet stayed in flight.

/** The pair a settle fallback is owed for: the frame, then the statuses, sorted so an order change is not a new pair. */
export function settlePairKey(frame: string, statuses: ReadonlyMap<string, string>): string {
  return JSON.stringify([frame, [...statuses].sort(([a], [b]) => Number(a > b) - Number(a < b))])
}

/** Whether a render owes the settle fallback: a pair already armed for is one whose wait is already running. */
export function owesSettleArm(armedFor: string | undefined, key: string): boolean {
  return armedFor !== key
}
