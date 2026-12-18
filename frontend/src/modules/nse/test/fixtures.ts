import type { IndexStatsOut, InstrumentOut, ResolvedIndexOut } from '../types'
import { T0 } from '../../../core/test/fixtures'

/* NSE's test objects, whole and typed (E77.9b: with their module) */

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
