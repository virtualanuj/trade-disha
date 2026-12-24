import { T0 } from '../../../core/test/fixtures'
import type { ShareDetailOut, ShareLiveOut, ShareOut, SharesOut } from '../types'

/* The shares' test objects, whole and typed. */

/** RELIANCE at 1,300, up 1 % on the day, inside its circuit limits. */
export function makeShareLive(over: Partial<ShareLiveOut> = {}): ShareLiveOut {
  return {
    symbol: 'RELIANCE',
    ltp: 1300,
    ts: T0,
    prev_close: 1287.13,
    volume: 4_500_000,
    lower_circuit: 1158.4,
    upper_circuit: 1415.8,
    ...over,
  }
}

/** RELIANCE as the list has it: an F&O stock. */
export function makeShare(over: Partial<ShareOut> = {}): ShareOut {
  const symbol = over.symbol ?? 'RELIANCE'
  return {
    symbol,
    key: `NSE_EQ|${symbol}`,
    name: 'RELIANCE INDUSTRIES LTD',
    series: 'EQ',
    fno: true,
    added: false,
    tick_size: 0.1,
    lot_size: 1,
    live: makeShareLive({ symbol }),
    ...over,
  }
}

/** A share the trader added, which has no futures or options. */
export function makeOwnShare(over: Partial<ShareOut> = {}): ShareOut {
  return makeShare({ symbol: 'CDSL', name: 'CDSL LTD', fno: false, added: true, ...over })
}

export function makeShares(shares: ShareOut[] = [makeShare()]): SharesOut {
  return { shares, reason: null }
}

/** RELIANCE open on the page, two levels in its book and no minute yet. */
export function makeDetail(over: Partial<ShareDetailOut> = {}): ShareDetailOut {
  return {
    symbol: 'RELIANCE',
    live: makeShareLive(),
    day_open: 1290,
    day_high: 1305,
    day_low: 1284.5,
    atp: 1296.4,
    ltq: 25,
    tbq: 320_000,
    tsq: 410_000,
    iep: null,
    ieq: null,
    ref_price: null,
    depth: [
      { bid: 1299.9, bid_qty: 120, ask: 1300, ask_qty: 80 },
      { bid: 1299.8, bid_qty: 300, ask: 1300.1, ask_qty: 240 },
    ],
    bars: [],
    ...over,
  }
}
