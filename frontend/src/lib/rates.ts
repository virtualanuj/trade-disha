import type { BullionOut, IndexPrices, IndexStatsOut, QuoteOut } from '../api/types'
import type { Exchange } from './tabs'

/** One entry on the rates strip (E26). `tab` is where a click goes; null: not clickable. */
export interface Rate {
  name: string
  ltp: number | null
  changePct: number | null
  tab: string | null
  /** the exchange whose tabs it belongs with: hidden with them (enhancement 42); US: none */
  exchange?: Exchange
  /** a US price (E30): false when its last trade is old (US market shut or quiet) */
  live?: boolean
}

/** The US ETFs the backend streams (E30; its `us_symbols` setting): each metal's, the dollar. */
const US_METAL: Record<string, string> = { GOLD: 'GLD', SILVER: 'SLV' }
/** E31: the metal's miners, and real yields (TIP) for both, shown beside the ETF on the card */
const US_MINERS: Record<string, string> = { GOLD: 'GDX', SILVER: 'SIL' }
const US_REAL_YIELD = 'TIP'
const US_ORDER = ['GLD', 'SLV', 'UUP'] as const
/** E65: spot gold and silver from cTrader, after the US ETFs (the backend's `ctrader_symbols`) */
const SPOT_ORDER = ['XAUUSD', 'XAGUSD'] as const
/** A US price older than this is not live: as the backend's `macro.max_age_seconds`. */
export const US_LIVE_MS = 180_000

/** A metal's US read for its card (GOLDM reads GLD like GOLD). */
export interface UsRead {
  symbol: string
  ltp: number | null
  changePct: number | null
  live: boolean
  /** TIP and the metal's miners (E31), each with its day change, once priced */
  others: { symbol: string; changePct: number | null }[]
}

/** a US quote updated within `US_LIVE_MS` of `nowMs` (market clock, ms) */
function isLive(q: QuoteOut, nowMs: number): boolean {
  return q.updated_ts != null && nowMs - q.updated_ts <= US_LIVE_MS
}

/** A contract's US read (E30, E31): its metal's ETF with TIP and the miners; null until the ETF
 * has a price. */
export function usRead(quotes: QuoteOut[], contract: string, nowMs: number): UsRead | null {
  const family = contract.startsWith('SILVER') ? 'SILVER' : 'GOLD'
  const symbol = US_METAL[family]
  const q = quotes.find((x) => x.name === symbol)
  if (q?.ltp == null || symbol === undefined) return null
  const others = [US_REAL_YIELD, US_MINERS[family]].flatMap((s) => {
    const o = quotes.find((x) => x.name === s)
    return o?.ltp == null ? [] : [{ symbol: o.name, changePct: o.change_pct }]
  })
  return { symbol, ltp: q.ltp, changePct: q.change_pct, live: isLive(q, nowMs), others }
}

const METAL_ORDER = ['GOLD', 'SILVER'] as const

/** the change from `prev` in percent, to two places; null without a price or a previous close */
function pct(ltp: number | null, prev: number | null | undefined): number | null {
  return ltp == null || !prev ? null : Math.round(((ltp - prev) / prev) * 10000) / 100
}

/**
 * NIFTY, SENSEX, GOLDBEES, SILVERBEES, GOLD, SILVER, in that order, always all six, then
 * the US ETFs GLD, SLV, UUP and cTrader's spot XAUUSD, XAGUSD once priced (E30, E65; not
 * clickable, `live` false when stale); a rate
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
  /** the market clock now, to judge whether a US price is live */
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
  for (const symbol of [...US_ORDER, ...SPOT_ORDER]) {
    const q = quotes.find((x) => x.name === symbol)
    if (q?.ltp == null) continue // shown once priced: only with the US feed (E30) or cTrader (E65)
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

/** The strip without the rates of a hidden exchange (enhancement 42); US prices always stay. */
export function visibleRates(rates: Rate[], hidden: readonly Exchange[]): Rate[] {
  if (hidden.length === 0) return rates
  return rates.filter((r) => r.exchange === undefined || !hidden.includes(r.exchange))
}
