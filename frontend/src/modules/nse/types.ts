/*
 * The NSE module's API types: its part of `hello`, its frames and what they carry.
 * Each mirrors `tradedisha.nse`'s schemas.
 */
import type { BiasPoint, CandleOut, FrameBase, OverlayOut } from '../../core/api/types'

export interface InstrumentOut {
  instrument_key: string
  trading_symbol: string
  instrument_type: 'INDEX' | 'FUT' | 'CE' | 'PE'
  expiry: string | null
  strike: number | null
  lot_size: number
}

export interface StrikePairOut {
  strike: number
  ce: InstrumentOut
  pe: InstrumentOut
}

export interface ResolvedIndexOut {
  index: string
  spot: InstrumentOut
  future: InstrumentOut
  options_expiry: string
  is_expiry_day: boolean
  strike_step: number
  atm: number
  lot_size: number
  strikes: StrikePairOut[]
}

export interface IndexPrices {
  index: string
  spot_ltp: number | null
  spot_ts: number | null
  fut_ltp: number | null
  fut_ts: number | null
}

/** Order-flow score for an index and its parts, each -1 (selling) to +1 (buying). */
export interface FlowOut {
  index: string
  ts: number
  /** null when no part has data */
  score: number | null
  fut_book: number | null
  fut_trades: number | null
  options: number | null
  /** true when signals fire on it; false while it is only recorded (shadow) */
  live: boolean
}

export interface FlowFrame extends FrameBase {
  type: 'flow'
  payload: FlowOut
}

export interface TickFrame extends FrameBase {
  type: 'tick'
  payload: IndexPrices
}

export type BuildUp =
  'long_buildup' | 'short_buildup' | 'short_covering' | 'long_unwinding' | 'none'

export interface LegOut {
  ltp: number | null
  chg_pct: number | null
  oi: number | null
  oi_chg_open: number | null
  oi_chg_min: number | null
  iv: number | null
  buildup: BuildUp
  /** the feed's greeks, for one unit of the option: theta in ₹ a calendar day, vega in ₹ per
   * point of IV, rho in ₹ per point of the interest rate */
  delta: number | null
  gamma: number | null
  theta: number | null
  vega: number | null
  rho: number | null
}

export interface ChainRowOut {
  strike: number
  ce: LegOut
  pe: LegOut
}

export interface ChainOut {
  index: string
  expiry: string
  /** the options expiry after this one, ISO, which the panel can show instead; null on
   * the next expiry's own chain and when there is none. Absent from older test fixtures. */
  next_expiry?: string | null
  step: number
  atm: number
  spot: number | null
  pcr: number | null
  max_pain: number | null
  total_ce_oi: number
  total_pe_oi: number
  oi_baseline: 'session_open' | 'partial'
  max_abs_oi_chg: number
  updated_ts: number | null
  rows: ChainRowOut[]
}

/** an expiry before the current one, whose closing chain can be shown (spec §17.5) */
export interface PastExpiryOut {
  expiry: string
  /** its week's chart is stored, so it can be opened */
  chart: boolean
}

export interface PastChainOut {
  /** the closing chain; null: it is not stored */
  chain: ChainOut | null
  /** with no chain, why it cannot be fetched now; null: it can */
  blocked: string | null
}

export interface ChainFrame extends FrameBase {
  type: 'chain'
  payload: ChainOut
}

export interface CandlesResponse {
  index: string
  spot_key: string
  candles: CandleOut[]
  overlays: OverlayOut[]
  /** the near-month future's candles, for net volume under the index chart */
  fut_candles: CandleOut[]
  /** today's bias per minute, for the 1-minute chart's hover */
  bias: BiasPoint[]
}

export interface CandleFrame extends FrameBase {
  type: 'candle'
  payload: { index: string; role: 'spot' | 'fut'; candle: CandleOut }
}

/**
 * A price's pre-open: `waiting` for this morning's first price, an `estimate` still changing,
 * `settled` until 09:15, and for half an hour after it how the day `opened`.
 */
export interface PreOpenOut {
  state: 'waiting' | 'estimate' | 'settled' | 'opened'
  /** points on the previous close; null while waiting */
  gap: number | null
  gap_pct: number | null
}

/** Day statistics for the index details view. A null means the feed has no source for it. */
export interface IndexStatsOut {
  index: string
  day_open: number | null
  day_high: number | null
  day_low: number | null
  /** 0 at the day's low, 1 at the day's high */
  range_pos: number | null
  prev_close: number | null
  change: number | null
  change_pct: number | null
  high_52w: number | null
  low_52w: number | null
  /** futures price minus spot */
  fut_premium: number | null
  vix: number | null
  vix_change_pct: number | null
  updated_ts: number | null
  /** sector indices shown on the panel, in config order; display only */
  sectors: SectorOut[]
  /** the top bar's tickers: the future's own day, and each price five minutes ago */
  fut_day_high: number | null
  fut_day_low: number | null
  fut_change_pct: number | null
  spot_ago_5m: number | null
  fut_ago_5m: number | null
  /** the price cards'; null but in the pre-open and the half hour after the open */
  spot_pre_open: PreOpenOut | null
  fut_pre_open: PreOpenOut | null
  /** GIFT Nifty's overnight move, beside the spot's */
  gift_pct: number | null
}

/** A sector index beside the index it helps explain. */
export interface SectorOut {
  /** Upstox NSE_INDEX name: "Nifty Fin Service" */
  name: string
  /** shown: "Fin Service" */
  label: string
  ltp: number | null
  prev_close: number | null
  /** points */
  change: number | null
  change_pct: number | null
}

export interface StatsFrame extends FrameBase {
  type: 'stats'
  payload: IndexStatsOut
}

/** The frames of `/ws/next-chain/{index}`, the next expiry's chain (spec §17.3).
 * `retry`: the session is still starting, so the page tries again; otherwise final. */
export type NextChainFrame =
  | { type: 'chain'; payload: ChainOut; t_out: number }
  | { type: 'unavailable'; reason: string; retry: boolean }

/** NSE's keys in `hello`: absent from an app without NSE, read as empty. */
export interface NseHello {
  instruments?: ResolvedIndexOut[]
  prices?: IndexPrices[]
  chains?: ChainOut[]
  candles?: CandlesResponse[]
  stats?: IndexStatsOut[]
  flow?: FlowOut[]
}

export type OptionSide = 'CE' | 'PE'

/** One strike's 1-minute candles over an expiry week, as columns. */
export interface LineOut {
  /** the last fetch did not get this one: its candles are older than the others' */
  behind: boolean
  /** each candle's minute, epoch ms */
  t: number[]
  o: number[]
  h: number[]
  l: number[]
  c: number[]
  v: number[]
}

export interface OptionLineOut extends LineOut {
  strike: number
}

/** The middle strikes of one expiry on one side, as stored on the server. */
export interface OptionChartOut {
  index: string
  /** ISO */
  expiry: string
  /** to choose from: the current, the next, then the stored past ones */
  expiries: string[]
  side: OptionSide
  /** false: nothing is stored for this expiry yet */
  fetched: boolean
  /** the end of the newest minute shown, epoch ms */
  data_to: number | null
  /** why Refresh can do nothing now; null: it can */
  refresh_block: string | null
  lines: OptionLineOut[]
  /** the index over the same days; null: not fetched for this chart */
  index_line: LineOut | null
}
