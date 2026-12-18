import type { BullionOut } from '../../api/bullionTypes'

/** on an MCX tab the feed age measures MCX ticks, which run to 23:30 */
export function newestBullionTs(bullion: BullionOut | null): number | null {
  const stamps = (bullion?.metals ?? []).map((m) => m.updated_ts).filter((t) => t != null)
  return stamps.length ? Math.max(...stamps) : null
}
