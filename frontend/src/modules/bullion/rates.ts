import type { BullionOut } from './types'
import type { QuoteOut } from '../../core/api/types'
import type { PriceLive } from '../../core/lib/liveness'
import type { Rate } from '../../core/lib/rates'
import type { Family } from '../../core/lib/tickers'
import { futureLive, mcxLive, spotLive } from './liveness'

/** A contract's metal: a mini's is its full future's. */
export function familyOf(contract: string): Family {
  return contract.startsWith('SILVER') ? 'silver' : 'gold'
}

/** A metal's spot price, or its world future's, for its card (GOLDM reads XAUUSD like GOLD). */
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

/** What the page calls a contract's world future (enhancement 98): XAUUSD-F, whichever month
 * it is; the month's contract is in the hover and on the card. */
export function futureLabel(contract: string): string {
  return `${spotSymbol(contract)}-F`
}

/** The world future read for a contract's metal (GOL-27JAN27), also the name of its quote and
 * of its chart; undefined without one. */
export function futureSymbol(
  futures: Record<string, string> | undefined,
  contract: string,
): string | undefined {
  return futures?.[familyOf(contract)]
}

/** A contract's world future (enhancement 98); null until it has a price. */
export function futureRead(
  quotes: QuoteOut[],
  futures: Record<string, string> | undefined,
  contract: string,
  nowMs: number,
): SpotRead | null {
  const symbol = futureSymbol(futures, contract)
  const q = quotes.find((x) => x.name === symbol)
  if (symbol === undefined || q?.ltp == null) return null
  return { symbol, ltp: q.ltp, changePct: q.change_pct, live: futureLive(q.updated_ts, nowMs) }
}

const METAL_ORDER = ['GOLD', 'SILVER'] as const

/**
 * Bullion's rates on the strip, by metal: GOLD, always (null while not known), opening its
 * MCX tab when `tabs` offers it (E32), then its world future (enhancement 98) and cTrader's
 * spot price (E65), each once priced and not clickable; then SILVER the same way. Each says
 * how live it is (enhancement 97).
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
    const family = familyOf(metal)
    const m = bullion?.metals.find((x) => x.metal === metal)
    rates.push({
      name: metal,
      family,
      ltp: m?.ltp ?? null,
      changePct: m?.change_pct ?? null,
      tab: tabs.includes(metal) ? metal : null,
      exchange: 'MCX',
      source: 'MCX near-month future',
      live: mcxLive(m?.updated_ts, nowMs, shut),
    })
    const world = (read: SpotRead | null, name: string, source: string) => {
      if (read === null) return // shown once priced
      const { ltp, changePct, live } = read
      rates.push({ name, family, ltp, changePct, tab: null, source, live })
    }
    const future = futureRead(quotes, bullion?.futures, metal, nowMs)
    world(future, futureLabel(metal), `${future?.symbol ?? ''} future, Coinbase`)
    world(spotRead(quotes, metal, nowMs), spotSymbol(metal), 'spot, cTrader')
  }
  return rates
}
