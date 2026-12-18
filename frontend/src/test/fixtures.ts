/**
 * Typed API objects for tests. Each builder returns a whole object, every field set, so a
 * component reading a field the test does not care about gets the API's `null`, never
 * `undefined` from a partial cast. A test overrides only what it is about.
 */
import type { BullionHello, BullionMetalOut } from '../api/bullionTypes'
import type { IndexStatsOut, InstrumentOut, NseHello, ResolvedIndexOut } from '../api/nseTypes'
import type {
  CandleOut,
  HealthResponse,
  HelloPayload,
  OutcomeOut,
  PaperTradeOut,
  QuoteOut,
  SignalOut,
} from '../api/types'

/** 14/11/2023 22:13:20 UTC: the moment the fixtures are set around. */
export const T0 = 1_700_000_000_000
const MIN = 60_000

/** An open NIFTY call paper trade: filled 101 against a signal at 100. */
export const trade: PaperTradeOut = {
  id: 't1',
  signal_id: 's1',
  index: 'NIFTY',
  instrument_key: 'NSE_FO|X',
  trading_symbol: 'NIFTY 25000 CE 17 NOV 26',
  direction: 'BUY_CE',
  strike: 25000,
  expiry: '2026-11-17',
  lots: 1,
  qty: 65,
  signal_entry: 100,
  entry_price: 101,
  entry_ts: T0,
  slippage: 1,
  target_price: 130,
  stop_price: 85,
  cost: 60,
  status: 'open',
  exit_price: null,
  exit_ts: null,
  exit_reason: null,
  exit_fill_quality: null,
  exit_price_age_ms: null,
  gross: null,
  net: null,
  warning: null,
  blocked: 6625,
  banked: true,
  levels_edited: false,
  manual: false,
  hint: null,
  hint_reason: null,
  hint_ts: null,
  first_exit_hint: null,
  first_exit_hint_ts: null,
  first_exit_hint_price: null,
  first_exit_hint_net: null,
  ltp: 111,
  ltp_ts: T0 + 5 * MIN,
  live_gross: 650,
  live_net: 590,
}

/** A closed NIFTY call: in at 100, stop 90 (risk 10 x qty), out 10 minutes later. */
export function closedTrade(
  id: string,
  net: number,
  over: Partial<PaperTradeOut> = {},
): PaperTradeOut {
  const entry_ts = over.entry_ts ?? trade.entry_ts
  return {
    ...trade,
    id,
    status: 'closed',
    entry_price: 100,
    stop_price: 90,
    qty: 10,
    cost: 20,
    gross: net + 20,
    net,
    exit_price: 100,
    exit_ts: entry_ts + 10 * MIN,
    exit_reason: net > 0 ? 'TARGET' : 'STOP',
    exit_fill_quality: 'live',
    ltp: null,
    live_gross: null,
    live_net: null,
    ...over,
  }
}

/** An active NIFTY 25000 call signal at 150, fired a minute after `T0`. */
export function makeSignal(over: Partial<SignalOut> = {}): SignalOut {
  return {
    id: 's1',
    index: 'NIFTY',
    minute_ts: T0,
    ts_fired: T0 + MIN,
    direction: 'BUY_CE',
    instrument_key: 'NSE_FO|X',
    trading_symbol: 'NIFTY17NOV2625000CE',
    strike: 25000,
    expiry: '2026-11-17',
    lot_size: 75,
    entry_price: 150,
    target_price: 195,
    stop_price: 127.5,
    target_basis: 'pct',
    target_points: null,
    stop_points: null,
    delta_used: null,
    bias: 0.62,
    strength: 62,
    breakdown: {},
    expires_at: T0 + 6 * MIN,
    status: 'active',
    status_ts: T0 + MIN,
    entry_ask: null,
    spread_pct: null,
    entry_mode: 'minute_close',
    shadow: false,
    flow_score: null,
    config_version: null,
    outcome: null,
    live: null,
    trade: null,
    ...over,
  }
}

/** A signal's outcome still being watched: no move yet from `entry` at `fired`. */
export function makeOutcome(
  fired: number,
  entry: number,
  over: Partial<OutcomeOut> = {},
): OutcomeOut {
  return {
    result: 'open',
    result_ts: null,
    end_ts: fired + 30 * MIN,
    best_price: entry,
    best_ts: fired,
    best_pct: 0,
    worst_price: entry,
    worst_ts: fired,
    worst_pct: 0,
    px_1m: null,
    px_5m: null,
    px_15m: null,
    spot_pre_move: null,
    spot_best_move: null,
    late_share: null,
    final: false,
    ...over,
  }
}

/** MCX GOLD's near future, as the bullion snapshot sends it. */
export function makeMetal(over: Partial<BullionMetalOut> = {}): BullionMetalOut {
  return {
    metal: 'GOLD',
    trading_symbol: 'GOLD FUT 04 DEC 26',
    expiry: '2026-12-04',
    lot_size: 1,
    ltp: 134914,
    prev_close: 136705,
    change: -1791,
    change_pct: -1.31,
    day_open: 135853,
    day_high: 136055,
    day_low: 134385,
    range_pos: 0.32,
    atp: 135142.9,
    volume: 5040,
    oi: 15627,
    bid: 134900,
    ask: 134920,
    bid_qty: 3,
    ask_qty: 5,
    spread: 20,
    tbq: 237,
    tsq: 153,
    buy_sell_ratio: 1.55,
    range_high: 140000,
    range_low: 90000,
    lower_circuit: 132604,
    upper_circuit: 140806,
    next_symbol: 'GOLD FUT 05 FEB 27',
    next_expiry: '2027-02-05',
    next_ltp: 136939,
    calendar_spread: 2025,
    calendar_spread_pct: 1.5,
    updated_ts: 1_794_820_957_000,
    point_value: 100,
    ago_5m: null,
    ...over,
  }
}

/** An NSE instrument; anything but the index has the 24/11/2026 expiry. */
export function makeInstrument(key: string, type: InstrumentOut['instrument_type']): InstrumentOut {
  return {
    instrument_key: key,
    trading_symbol: key,
    instrument_type: type,
    expiry: type === 'INDEX' ? null : '2026-11-24',
    strike: null,
    lot_size: 75,
  }
}

/** NIFTY as resolved at start: spot, the near future, ATM 25000, no strikes listed. */
export function makeIndex(over: Partial<ResolvedIndexOut> = {}): ResolvedIndexOut {
  return {
    index: 'NIFTY',
    spot: makeInstrument('NSE_INDEX|Nifty 50', 'INDEX'),
    future: makeInstrument('NSE_FO|NIFTYFUT', 'FUT'),
    options_expiry: '2026-11-17',
    is_expiry_day: false,
    strike_step: 50,
    atm: 25000,
    lot_size: 75,
    strikes: [],
    ...over,
  }
}

/** NIFTY's day: up 0.64% on 24,900, two thirds of the way up its range. */
export function makeStats(over: Partial<IndexStatsOut> = {}): IndexStatsOut {
  return {
    index: 'NIFTY',
    day_open: 25000,
    day_high: 25100,
    day_low: 24980,
    range_pos: 0.6667,
    prev_close: 24900,
    change: 160,
    change_pct: 0.64,
    high_52w: 26300,
    low_52w: 21700,
    fut_premium: 35.5,
    vix: 13.2,
    vix_change_pct: 10,
    updated_ts: T0,
    sectors: [],
    fut_day_high: null,
    fut_day_low: null,
    fut_change_pct: null,
    spot_ago_5m: null,
    fut_ago_5m: null,
    ...over,
  }
}

/** A rates-strip price with no day range or 5-minute history (as SENSEX has). */
export function makeQuote(over: Partial<QuoteOut> = {}): QuoteOut {
  return {
    name: 'SENSEX',
    ltp: 80911.05,
    prev_close: 80605.95,
    change: 305.1,
    change_pct: 0.38,
    updated_ts: T0,
    day_high: null,
    day_low: null,
    ago_5m: null,
    ...over,
  }
}

/** A traded 1-minute candle at `t`, flat at 1 unless overridden, with no side volume. */
export function makeCandle(over: Partial<CandleOut> = {}): CandleOut {
  return { t: T0, o: 1, h: 1, l: 1, c: 1, v: 0, synthetic: false, bv: null, sv: null, ...over }
}

/** The backend's health on the synthetic feed, all well, running the full app's markets. */
export function makeHealth(over: Partial<HealthResponse> = {}): HealthResponse {
  return {
    status: 'ok',
    app: 'tradedisha',
    version: '0.1.0',
    market_status: 'live',
    now_ms: T0,
    auth: 'not_required',
    ctrader: 'not_configured',
    feed: {
      state: 'connected',
      last_tick_ts: T0,
      tick_age_ms: 100,
      reconnects: 0,
      subscribed: 44,
      provider: 'synthetic',
      limited: false,
    },
    connections: [],
    replay_day: null,
    feed_live: true,
    banner: null,
    serves_frontend: false,
    modules: ['nse', 'bullion', 'macro'],
    ...over,
  }
}

/**
 * A `hello` with nothing in it but core's keys; a test adds the markets' keys it is about
 * (NSE's `instruments`, bullion's `bullion`, …), as a backend with those markets sends them.
 */
export function makeHello(
  over: Partial<HelloPayload> & NseHello & BullionHello = {},
): HelloPayload & NseHello & BullionHello {
  return {
    health: makeHealth(),
    bias: [],
    parameters: { version: 1, tag: 'seed', created_ts: T0, params: {}, sections: [] },
    signals_active: [],
    signals_today: [],
    gates: [],
    paper_trades: [],
    bank: {
      opening_balance: 2_500_000,
      opened_ts: T0,
      deposited: 0,
      withdrawn: 0,
      realised: 0,
      balance: 2_500_000,
      blocked: 0,
      available: 2_500_000,
      open_trades: 0,
      ledger: [],
    },
    news: { status: 'ok', error: null, fetched_at: null, items: [], stock_indices: {} },
    quotes: [],
    ...over,
  }
}
