import type { BullionOut } from './types'
import type { QuoteOut } from '../../core/api/types'
import type { Ticker } from '../../core/lib/tickers'
import { mcxLive } from './liveness'
import { familyOf, futureLabel, futureRead, spotRead, type SpotRead } from './rates'

/**
 * An MCX tab's tickers (E70): the contract, then its metal's world future (enhancement 98)
 * and its spot price from cTrader, each once there is one (a mini reads its metal's: GOLDM
 * with XAUUSD).
 */
export function metalTickers(
  focus: string,
  bullion: BullionOut | null,
  quotes: QuoteOut[],
  /** the market clock now, to judge how live each price is */
  nowMs: number,
  /** MCX is shut (`mcxShut`) */
  shut = false,
): Ticker[] {
  const family = familyOf(focus)
  const m = bullion?.metals.find((x) => x.metal === focus)
  const out: Ticker[] = [
    {
      name: focus,
      source: 'MCX near-month future',
      ltp: m?.ltp ?? null,
      changePct: m?.change_pct ?? null,
      dayHigh: m?.day_high ?? null,
      dayLow: m?.day_low ?? null,
      ago5m: m?.ago_5m ?? null,
      family,
      live: mcxLive(m?.updated_ts, nowMs, shut),
    },
  ]
  const world = (read: SpotRead | null, name: string, source: string) => {
    const q = read ? quotes.find((x) => x.name === read.symbol) : undefined
    if (!read || !q) return
    out.push({
      name,
      source: `${source}; day 18:00 to 17:00 New York`,
      ltp: read.ltp,
      changePct: read.changePct,
      dayHigh: q.day_high,
      dayLow: q.day_low,
      ago5m: q.ago_5m,
      family,
      live: read.live,
    })
  }
  const future = futureRead(quotes, bullion?.futures, focus, nowMs)
  world(future, futureLabel(focus), `${future?.symbol ?? ''} future, Coinbase`)
  const spot = spotRead(quotes, focus, nowMs)
  world(spot, spot?.symbol ?? '', 'spot, cTrader')
  return out
}
