import type {
  ChainOut,
  FlowOut,
  IndexStatsOut,
  InstrumentOut,
  LegOut,
  LineOut,
  OptionChartOut,
  PastChainOut,
  OptionLineOut,
  ResolvedIndexOut,
} from '../types'
import { T0 } from '../../../core/test/fixtures'

/* NSE's test objects, whole and typed (with their module) */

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
    spot_pre_open: null,
    fut_pre_open: null,
    gift_pct: null,
    ...over,
  }
}

/** One option of a strike: traded at 100 with 1,000 open, nothing changed. */
export function makeLeg(over: Partial<LegOut> = {}): LegOut {
  return {
    ltp: 100,
    chg_pct: null,
    oi: 1_000,
    oi_chg_open: null,
    oi_chg_min: null,
    iv: null,
    buildup: 'none',
    delta: null,
    gamma: null,
    theta: null,
    vega: null,
    rho: null,
    ...over,
  }
}

/** NIFTY's current chain with its ATM row alone, the next expiry a week on. */
export function makeChain(over: Partial<ChainOut> = {}): ChainOut {
  return {
    index: 'NIFTY',
    expiry: '2026-12-15',
    next_expiry: '2026-12-22',
    step: 50,
    atm: 25_000,
    spot: 25_010,
    pcr: 1.1,
    max_pain: 25_000,
    total_ce_oi: 1_000,
    total_pe_oi: 1_100,
    oi_baseline: 'session_open',
    max_abs_oi_chg: 0,
    updated_ts: T0,
    rows: [{ strike: 25_000, ce: makeLeg(), pe: makeLeg({ ltp: 101 }) }],
    ...over,
  }
}

/** a past expiry's answer: its closing chain, stored */
export function makePastChain(over: Partial<PastChainOut> = {}): PastChainOut {
  return { chain: makeChain({ next_expiry: null }), blocked: null, ...over }
}

/** NIFTY's order flow leaning to buying, recorded but not firing signals. */
export function makeFlow(over: Partial<FlowOut> = {}): FlowOut {
  return {
    index: 'NIFTY',
    ts: T0,
    score: 0.4,
    fut_book: 0.4,
    fut_trades: 0.4,
    options: 0.4,
    live: false,
    ...over,
  }
}

/** A strike's candles a minute apart from `T0`: the first opens at 100, each closes as given. */
export function makeOptionLine(
  strike: number,
  closes: number[],
  over: Partial<OptionLineOut> = {},
): OptionLineOut {
  const opens = closes.map((_, i) => closes[i - 1] ?? 100)
  return {
    strike,
    behind: false,
    t: closes.map((_, i) => T0 + i * 60_000),
    o: opens,
    h: closes.map((c, i) => Math.max(c, opens[i] ?? c)),
    l: closes.map((c, i) => Math.min(c, opens[i] ?? c)),
    c: closes,
    v: closes.map(() => 65),
    ...over,
  }
}

/** NIFTY itself over the same minutes, opening at 25,000. */
export function makeIndexLine(closes: number[], over: Partial<LineOut> = {}): LineOut {
  const { behind, t, h, l, c, v } = makeOptionLine(0, closes)
  return { behind, t, h, l, c, v, o: closes.map((_c, i) => closes[i - 1] ?? 25_000), ...over }
}

/** Two of NIFTY's strikes for the week to 22/12/2026, stored and able to refresh. */
export function makeOptionChart(over: Partial<OptionChartOut> = {}): OptionChartOut {
  return {
    index: 'NIFTY',
    expiry: '2026-12-22',
    expiries: ['2026-12-22', '2026-12-29'],
    side: 'CE',
    fetched: true,
    data_to: T0 + 120_000,
    refresh_block: null,
    lines: [makeOptionLine(25_000, [110, 120]), makeOptionLine(25_050, [90, 80])],
    index_line: makeIndexLine([25_020, 25_040]),
    ...over,
  }
}
