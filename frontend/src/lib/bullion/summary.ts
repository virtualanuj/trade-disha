import type { BullionOut } from '../../api/bullionTypes'
import { fmtPrice } from '../format'

/** A bullion tiles panel minimised: its metal's (or every metal's) prices and the ratio. */
export function bullionSummary(bullion: BullionOut | null, metal?: string): string {
  const all = bullion?.metals ?? []
  const metals = metal === undefined ? all : all.filter((m) => m.metal === metal)
  if (metals.length === 0) return '—'
  const parts = metals.map((m) => `${m.metal} ${fmtPrice(m.ltp)}`)
  if (bullion?.ratio != null) parts.push(`ratio ${bullion.ratio.toFixed(2)}`)
  return parts.join(' · ')
}
