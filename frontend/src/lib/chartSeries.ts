/** The closed bars with the bar still open after them (E59); one that is not newer than
 * the last closed bar (its close has come) is left out. */
export function withForming<T extends { t: number }>(closed: T[], forming: T | undefined): T[] {
  if (!forming) return closed
  const last = closed[closed.length - 1]
  return last && forming.t <= last.t ? closed : [...closed, forming]
}

/**
 * Whether `next` is the chart's last series with its last bar replaced or one bar added,
 * so the chart may update that bar instead of redrawing them all. Judged by content, not
 * length: a capped series keeps its length as it moves on, and a reconnect's `hello` can
 * bring one of the same length with bars the page missed. `lastT` is the last drawn bar's
 * `t`; null (nothing drawn yet) always redraws.
 */
export function extendsSeries(next: readonly { t: number }[], lastT: number | null): boolean {
  if (lastT === null) return false
  const n = next.length
  return next[n - 1]?.t === lastT || next[n - 2]?.t === lastT
}
