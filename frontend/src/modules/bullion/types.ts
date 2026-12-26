/*
 * The bullion module's API types: its part of `hello` and of the health body, its
 * frames and what they carry. Each mirrors `tradedisha.bullion`'s schemas.
 */
import type { BiasPoint, CandleOut, FrameBase, OverlayOut } from '../../core/api/types'

/** Bullion trades MCX hours (to 23:30), not NSE's; mirrors `BullionStatusOut`. */
export interface BullionStatusOut {
  status: 'live' | 'stale' | 'closed' | 'holiday'
  /** when prices went stale */
  since_ms: number | null
  /** lines of the US releases' file that could not be read: no pause for them (spec §26) */
  release_errors: string[]
}

/** Every metal's MCX options for the panel, at most once a chain interval. */
export interface BullionChainFrame extends FrameBase {
  type: 'bullion_chain'
  payload: BullionChainOut[]
}

/** One side of a strike in the MCX options panel; `oi_chg` is over the window. */
export interface OptionSideOut {
  ltp: number | null
  oi: number | null
  oi_chg: number | null
  iv: number | null
}

export interface OptionRowOut {
  strike: number
  call: OptionSideOut
  put: OptionSideOut
}

/** A metal's MCX options: mirrors `bullion:api/chain.py:BullionChainOut`. */
export interface BullionChainOut {
  /** GOLD or SILVER: a mini's tab shows its metal's */
  metal: string
  expiry: string | null
  /** the future the series is written on (its key when no tab trades it) */
  underlying_symbol: string | null
  price: number | null
  atm: number | null
  step: number | null
  /** the last closed minute the summary reads */
  minute_ts: number | null
  pcr: number | null
  pcr_change: number | null
  skew: number | null
  call_wall: number | null
  put_wall: number | null
  window_minutes: number
  rows: OptionRowOut[]
  /** the last option tick */
  updated_ts: number | null
}

/**
 * One metal on the BULLION tab: its MCX near-month future (spec §23.1). Display only.
 * GOLD is quoted per 10 g, SILVER per kg. A null means Upstox has not sent it.
 */
export interface BullionMetalOut {
  /** GOLD or SILVER */
  metal: string
  /** e.g. "GOLD FUT 04 DEC 26" */
  trading_symbol: string
  /** ISO date */
  expiry: string | null
  lot_size: number
  ltp: number | null
  prev_close: number | null
  change: number | null
  change_pct: number | null
  day_open: number | null
  day_high: number | null
  day_low: number | null
  /** 0 at the day's low, 1 at the high */
  range_pos: number | null
  /** average traded price, the exchange's VWAP */
  atp: number | null
  volume: number | null
  oi: number | null
  bid: number | null
  ask: number | null
  bid_qty: number | null
  ask_qty: number | null
  /** ask minus bid */
  spread: number | null
  /** total quantity waiting to buy / to sell */
  tbq: number | null
  tsq: number | null
  buy_sell_ratio: number | null
  /** the contract's high and low over the last year, including today */
  range_high: number | null
  range_low: number | null
  lower_circuit: number | null
  upper_circuit: number | null
  next_symbol: string | null
  next_expiry: string | null
  next_ltp: number | null
  /** next month minus near month */
  calendar_spread: number | null
  calendar_spread_pct: number | null
  updated_ts: number | null
  /** rupees per point per lot */
  point_value: number
  /** the price five minutes ago, for the top bar's fast move */
  ago_5m: number | null
  /** against the world price in rupees; null without one */
  world: WorldOut | null
  /** the same against the metal's world future; null without one */
  world_future: WorldOut | null
}

/** A contract against its metal's world price in rupees, in MCX's unit with the import duty
 * added. Mirrors `api/snapshot.py:WorldOut`. */
export interface WorldOut {
  symbol: string
  /** dollars per troy ounce */
  usd: number
  usd_ts: number
  usdinr: number
  /** when that rate was traded: the currency market closes at 17:00 */
  usdinr_ts: number
  duty_pct: number
  rupees: number
  /** the contract above (+) or below (-) it, in % */
  premium_pct: number | null
}

export interface BullionOut {
  /** empty without the live Upstox feed */
  metals: BullionMetalOut[]
  /** kilograms of silver one kilogram of gold buys */
  ratio: number | null
  /** each metal's world future (gold: GOL-27JAN27), the name of its quote and its chart; empty
   * or absent without Coinbase */
  futures?: Record<string, string>
}

export interface BullionCandlesOut {
  metal: string
  candles: CandleOut[]
  /** only `vwap` is set */
  overlays: OverlayOut[]
  /** today's bias per minute, for the 1-minute chart's hover */
  bias: BiasPoint[]
}

export interface BullionFrame extends FrameBase {
  type: 'bullion'
  payload: BullionOut
}

export interface BullionCandleFrame extends FrameBase {
  type: 'bullion_candle'
  payload: { metal: string; candle: CandleOut; overlay: OverlayOut }
}

/** Bullion's keys in `hello`: absent from an app without bullion, read as empty. */
export interface BullionHello {
  bullion?: BullionOut
  bullion_candles?: BullionCandlesOut[]
  /** GOLD's and SILVER's MCX options; empty without them */
  bullion_chains?: BullionChainOut[]
}

/** Bullion's part of the health body (`BullionMarket.health_part`): MCX's session state for
 * its tabs; absent or null without bullion. Display only. */
export interface BullionHealth {
  bullion?: BullionStatusOut | null
}
