import type { BullionOut, IndexPrices, IndexStatsOut, QuoteOut } from '../api/types'
import type { Exchange } from './tabs'

/** One entry on the rates strip (E26). `tab` is where a click goes; null: not clickable. */
export interface Rate {
  name: string
  ltp: number | null
  changePct: number | null
  tab: string | null
  /** the exchange whose tabs it belongs with: hidden with them (enhancement 42); spot: none */
  exchange?: Exchange
  /** a spot price (E65): false when its last tick is old (spot shut or quiet) */
  live?: boolean
}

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

/** the change from `prev` in percent, to two places; null without a price or a previous close */
function pct(ltp: number | null, prev: number | null | undefined): number | null {
  return ltp == null || !prev ? null : Math.round(((ltp - prev) / prev) * 10000) / 100
}

/**
 * NIFTY, SENSEX, GOLDBEES, SILVERBEES, GOLD, SILVER, in that order, always all six, then
 * cTrader's spot XAUUSD and XAGUSD once priced (E65; not clickable, `live` false when
 * stale); a rate
 * not known yet is null. NIFTY is the live spot against the stats' previous close, so it
 * moves with the Index tile. A click opens the tab (E32): NIFTY its tab, a metal its MCX tab;
 * the ETFs have no tab (E62), and a tab not in `tabs` (no data for it) is not offered.
 */
export function stripRates(
  nifty: IndexPrices | undefined,
  niftyStats: IndexStatsOut | undefined,
  quotes: QuoteOut[],
  bullion: BullionOut | null,
  tabs: readonly string[],
  /** the market clock now, to judge whether a spot price is live */
  nowMs = 0,
): Rate[] {
  const offered = (tab: string): string | null => (tabs.includes(tab) ? tab : null)
  const ltp = nifty?.spot_ltp ?? null
  const sensex = quotes.find((q) => q.name === 'SENSEX')
  const rates: Rate[] = [
    {
      name: 'NIFTY',
      ltp,
      changePct: pct(ltp, niftyStats?.prev_close),
      tab: offered('NIFTY'),
      exchange: 'NSE',
    },
    {
      name: 'SENSEX',
      ltp: sensex?.ltp ?? null,
      changePct: sensex?.change_pct ?? null,
      tab: null,
      exchange: 'NSE',
    },
  ]
  // the NSE ETFs beside NIFTY and SENSEX, then MCX: each exchange together on the strip
  for (const metal of METAL_ORDER) {
    const e = bullion?.etfs.find((x) => x.metal === metal)
    rates.push({
      name: e?.symbol ?? `${metal}BEES`,
      ltp: e?.ltp ?? null,
      changePct: e?.change_pct ?? null,
      tab: null, // no tab of their own (E62)
      exchange: 'NSE',
    })
  }
  for (const metal of METAL_ORDER) {
    const m = bullion?.metals.find((x) => x.metal === metal)
    rates.push({
      name: metal,
      ltp: m?.ltp ?? null,
      changePct: m?.change_pct ?? null,
      tab: offered(metal),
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

/** The strip without the rates of a hidden exchange (enhancement 42); spot prices always stay. */
export function visibleRates(rates: Rate[], hidden: readonly Exchange[]): Rate[] {
  if (hidden.length === 0) return rates
  return rates.filter((r) => r.exchange === undefined || !hidden.includes(r.exchange))
}
