import type { BullionOut } from './types'
import type { QuoteOut } from '../../core/api/types'
import type { Rate } from '../../core/lib/rates'

/** cTrader's spot symbols (E65; the backend's `ctrader_symbols`), in strip order */
const SPOT_ORDER = ['XAUUSD', 'XAGUSD'] as const
/** A spot price older than this is not live: as the backend's `macro.max_age_seconds`. */
export const SPOT_LIVE_MS = 180_000

/** A metal's spot price for its card (GOLDM reads XAUUSD like GOLD). */
export interface SpotRead {
  symbol: string
  ltp: number | null
  changePct: number | null
  live: boolean
}

/** a spot quote updated within `SPOT_LIVE_MS` of `nowMs` (market clock, ms) */
function isLive(q: QuoteOut, nowMs: number): boolean {
  return q.updated_ts != null && nowMs - q.updated_ts <= SPOT_LIVE_MS
}

/** A contract's spot symbol (E65, the backend's `ctrader_symbols`): XAGUSD for SILVER and
 * SILVERM, XAUUSD for GOLD and GOLDM. Also the name of its spot chart (E67). */
export function spotSymbol(contract: string): string {
  return contract.startsWith('SILVER') ? 'XAGUSD' : 'XAUUSD'
}

/** A contract's spot price (E65, E66); null until it has one. */
export function spotRead(quotes: QuoteOut[], contract: string, nowMs: number): SpotRead | null {
  const symbol = spotSymbol(contract)
  const q = quotes.find((x) => x.name === symbol)
  if (q?.ltp == null) return null
  return { symbol, ltp: q.ltp, changePct: q.change_pct, live: isLive(q, nowMs) }
}

const METAL_ORDER = ['GOLD', 'SILVER'] as const

/**
 * Bullion's rates on the strip: GOLD and SILVER, both always (null while not known), each
 * opening its MCX tab when `tabs` offers it (E32); then cTrader's spot XAUUSD and XAGUSD
 * once priced (E65; not clickable, `live` false when stale).
 */
export function bullionRates(
  bullion: BullionOut | null,
  quotes: QuoteOut[],
  tabs: readonly string[],
  /** the market clock now, to judge whether a spot price is live */
  nowMs = 0,
): Rate[] {
  const rates: Rate[] = []
  for (const metal of METAL_ORDER) {
    const m = bullion?.metals.find((x) => x.metal === metal)
    rates.push({
      name: metal,
      ltp: m?.ltp ?? null,
      changePct: m?.change_pct ?? null,
      tab: tabs.includes(metal) ? metal : null,
      exchange: 'MCX',
    })
  }
  for (const symbol of SPOT_ORDER) {
    const q = quotes.find((x) => x.name === symbol)
    if (q?.ltp == null) continue // shown once priced: only with cTrader (E65)
    rates.push({
      name: symbol,
      ltp: q.ltp,
      changePct: q.change_pct,
      tab: null,
      live: isLive(q, nowMs),
    })
  }
  return rates
}
