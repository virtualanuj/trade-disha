import type { CandleOut, FrameBase, SharePhase } from '../../core/api/types'

/* The shares module's API and frame types: mirrors `shares:api/schemas.py`. */

/** What of a share moves with its ticks, for the list. */
export interface ShareLiveOut {
  symbol: string
  ltp: number | null
  /** its last tick, epoch ms; null: a quote, or nothing yet */
  ts: number | null
  prev_close: number | null
  volume: number | null
  lower_circuit: number | null
  upper_circuit: number | null
}

/** One share on the list. */
export interface ShareOut {
  symbol: string
  key: string
  name: string
  /** NSE's series: EQ, BE and BZ (trade to trade), SM and ST (small companies) */
  series: string
  /** has futures and options: always on the list */
  fno: boolean
  /** on it because the trader put it there */
  added: boolean
  tick_size: number
  lot_size: number
  live: ShareLiveOut
}

/** The list, those added by hand first; `reason` says why there is none. */
export interface SharesOut {
  shares: ShareOut[]
  reason: string | null
}

/** A share the search found; `listed`: on the trader's list already. */
export interface ShareFoundOut {
  symbol: string
  name: string
  series: string
  listed: boolean
}

/** One level of the book; null where that side has no more orders. */
export interface LevelOut {
  bid: number | null
  bid_qty: number | null
  ask: number | null
  ask_qty: number | null
}

/** The open share as it stands. `bars` are the minutes since the last frame, the one in
 * progress last. */
export interface ShareDetailOut {
  symbol: string
  live: ShareLiveOut
  day_open: number | null
  day_high: number | null
  day_low: number | null
  /** the day's average price */
  atp: number | null
  ltq: number | null
  tbq: number | null
  tsq: number | null
  /** while an auction is on: the price it would trade at now, how many shares, and what its price
   * limits are reckoned from (spec §8.16) */
  iep: number | null
  ieq: number | null
  ref_price: number | null
  /** best level first; empty before the first tick */
  depth: LevelOut[]
  bars: CandleOut[]
}

/** The open share's day so far, a minute a candle; it replaces the page's. */
export interface ShareDayOut {
  symbol: string
  candles: CandleOut[]
}

/** the shares whose prices moved, once a second */
export interface SharesFrame extends FrameBase {
  type: 'shares'
  payload: ShareLiveOut[]
}

/** the list, when a share is added or taken off */
export interface ShareListFrame extends FrameBase {
  type: 'share_list'
  payload: SharesOut
}

/** What `/ws/share/{symbol}` sends (its `unavailable` is `core/api/ownSocket.ts`'s). */
export type ShareFrame =
  | (FrameBase & { type: 'share'; payload: ShareDetailOut })
  | (FrameBase & { type: 'share_day'; payload: ShareDayOut })

/** The shares' key in `hello`: absent from an app without shares, read as empty. */
export interface SharesHello {
  shares?: SharesOut
}

/** The shares' own session, for their tab; `reason`: why they are not loaded. */
export interface SharesStatusOut {
  status: 'live' | 'stale' | 'closed' | 'holiday' | null
  since_ms: number | null
  reason: string | null
  /** the session of the shares with a closing auction; null: not loaded */
  session: SharePhase | null
}

/** The shares' part of the health body; absent or null without shares. */
export interface SharesHealth {
  shares?: SharesStatusOut | null
}
