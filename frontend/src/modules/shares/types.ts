import type { CandleOut, FrameBase, OverlayOut, SharePhase } from '../../core/api/types'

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
  day_open: number | null
  day_high: number | null
  day_low: number | null
}

/** What a share's year to yesterday says of it (spec §27.6). */
export interface ShareYearOut {
  /** the 52-week high and low, before today */
  high: number
  low: number
  /** a day's usual volume */
  avg_volume: number | null
  /** the day before's */
  prev_high: number
  prev_low: number
  prev_close: number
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
  /** on it because the trader put it on a watchlist; one only held is neither */
  added: boolean
  tick_size: number
  lot_size: number
  live: ShareLiveOut
  /** null until its days are read; always in a replay */
  year: ShareYearOut | null
}

/** One of the trader's watchlists (spec §27.8): its shares by symbol, in its order. */
export interface WatchlistOut {
  id: number
  name: string
  symbols: string[]
}

/** The list, those added by hand first; `reason` says why there is none. */
export interface SharesOut {
  shares: ShareOut[]
  reason: string | null
  /** the trader's watchlists, in their order */
  lists: WatchlistOut[]
  /** today's continuous trading, epoch ms: how much of it has gone scales a share's volume */
  session_start: number | null
  session_end: number | null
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
   * limits are reckoned from (spec §30.5) */
  iep: number | null
  ieq: number | null
  ref_price: number | null
  /** best level first; empty before the first tick */
  depth: LevelOut[]
  bars: CandleOut[]
  /** the chart's lines at the closed minutes among `bars` (spec §27.7) */
  lines: OverlayOut[]
}

/** The open share's day so far, a minute a candle; it replaces the page's. */
export interface ShareDayOut {
  symbol: string
  candles: CandleOut[]
  /** the chart's lines, a point a candle */
  lines: OverlayOut[]
}

/** Something a company does to whoever holds its share the evening before `ex_day` (spec
 * §27.9). */
export interface CompanyEventOut {
  kind: 'DIVIDEND' | 'BONUS' | 'SPLIT' | 'OTHER'
  /** ISO */
  ex_day: string
  /** the dividend's type, or the event's name */
  label: string
  /** the broker's words */
  note: string
  /** a dividend's rupees a share, else 0 */
  amount: number
  /** `gives` shares after it for every `per` before */
  gives: number
  per: number
}

/** A year of a share's daily candles to yesterday, with the daily chart's two averages. */
export interface ShareDaysOut {
  candles: CandleOut[]
  lines: OverlayOut[]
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
