import type { BullionOut } from './types'
import type { QuoteOut } from '../../core/api/types'
import type { PriceLive } from '../../core/lib/liveness'
import type { Rate } from '../../core/lib/rates'
import { mcxLive, spotLive } from './liveness'

/** cTrader's spot symbols (E65; the backend's `ctrader_symbols`), in strip order */
const SPOT_ORDER = ['XAUUSD', 'XAGUSD'] as const

/** A metal's spot price for its card (GOLDM reads XAUUSD like GOLD). */
export interface SpotRead {
  symbol: string
  ltp: number | null
  changePct: number | null
  live: PriceLive | null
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
  return {
    symbol,
    ltp: q.ltp,
    changePct: q.change_pct,
    live: spotLive(symbol, q.updated_ts, nowMs),
  }
}

const METAL_ORDER = ['GOLD', 'SILVER'] as const

/**
 * Bullion's rates on the strip: GOLD and SILVER, both always (null while not known), each
 * opening its MCX tab when `tabs` offers it (E32); then cTrader's spot XAUUSD and XAGUSD
 * once priced (E65; not clickable). Each says how live it is (enhancement 97).
 */
export function bullionRates(
  bullion: BullionOut | null,
  quotes: QuoteOut[],
  tabs: readonly string[],
  /** the market clock now, to judge how live each price is */
  nowMs = 0,
  /** MCX is shut (`mcxShut`) */
  shut = false,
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
      source: 'MCX near-month future',
      live: mcxLive(m?.updated_ts, nowMs, shut),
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
      source: 'spot, cTrader',
      live: spotLive(symbol, q.updated_ts, nowMs),
    })
  }
  return rates
}
