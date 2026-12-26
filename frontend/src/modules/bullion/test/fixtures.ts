import type { BullionChainOut, BullionMetalOut, BullionStatusOut, WorldOut } from '../types'

/* Bullion's test objects, whole and typed (with their module) */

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
    world: null,
    world_future: null,
    ...over,
  }
}

/** GOLD's world price in rupees, at the metal's own time. */
export function makeWorld(over: Partial<WorldOut> = {}): WorldOut {
  return {
    symbol: 'XAUUSD',
    usd: 3903.72,
    usd_ts: 1_794_820_957_000,
    usdinr: 93.05,
    usdinr_ts: 1_794_820_957_000,
    duty_pct: 15,
    rupees: 134_300.4,
    premium_pct: 0.46,
    ...over,
  }
}

/** GOLD's MCX options before any has traded: the series named, no strikes yet. */
export function makeBullionChain(over: Partial<BullionChainOut> = {}): BullionChainOut {
  return {
    metal: 'GOLD',
    expiry: '2026-12-31',
    underlying_symbol: 'GOLD FUT 05 FEB 27',
    price: null,
    atm: null,
    step: null,
    minute_ts: null,
    pcr: null,
    pcr_change: null,
    skew: null,
    call_wall: null,
    put_wall: null,
    window_minutes: 30,
    rows: [],
    updated_ts: null,
    ...over,
  }
}

/** MCX's session as the health says it, with every line of the releases' file read. */
export function mcxStatus(
  status: BullionStatusOut['status'],
  since_ms: number | null = null,
): BullionStatusOut {
  return { status, since_ms, release_errors: [] }
}
