/**
 * Whether `next` is the chart's last series with its last bar replaced or one bar added,
 * so the chart may update that bar instead of redrawing them all. Judged by content, not
 * length: a capped series keeps its length as it moves on, and a reconnect's `hello` can
 * bring one of the same length with bars the page missed.
 */
export function extendsSeries(next: readonly { t: number }[], lastT: number | null): boolean {
  if (lastT === null) return false
  const n = next.length
  return next[n - 1]?.t === lastT || next[n - 2]?.t === lastT
}
