import { T0 } from '../../../core/test/fixtures'
import type {
  BankOut,
  PaperTradeOut,
  PositionOut,
  ShareBookOut,
  ShareEventOut,
  ShareLotOut,
  ShareOrderOut,
  SharePerformanceOut,
  ShareQuoteOut,
  ShareTaxOut,
  TaxRowOut,
} from '../types'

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
  first_stop: 85,
  cost: 60,
  charges: [
    { name: 'Brokerage', amount: 40 },
    { name: 'Transaction tax', amount: 20 },
  ],
  entry_charges: 60,
  exit_fixed: 0,
  exit_pct: 0,
  tick: 0.05,
  status: 'open',
  exit_price: null,
  exit_ts: null,
  exit_reason: null,
  exit_fill_quality: null,
  exit_price_age_ms: null,
  gross: null,
  net: null,
  warning: null,
  blocked: 0,
  banked: true,
  arriving: null,
  arrives_on: null,
  product: 'INTRADAY',
  last_day: '2026-11-12',
  call_due: null,
  expiry_when: null,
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
  close_price: 111,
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
    first_stop: over.stop_price ?? 90,
    qty: 10,
    cost: 20,
    entry_charges: 20,
    gross: net + 20,
    net,
    exit_price: 100,
    exit_ts: entry_ts + 10 * MIN,
    exit_reason: net > 0 ? 'TARGET' : 'STOP',
    exit_fill_quality: 'live',
    last_day: null,
    ltp: null,
    close_price: null,
    live_gross: null,
    live_net: null,
    ...over,
  }
}

/** the paper bank as it opens: ₹25,00,000 and no trades */
export function makeBank(over: Partial<BankOut> = {}): BankOut {
  return {
    opening_balance: 2_500_000,
    opened_ts: T0,
    deposited: 0,
    withdrawn: 0,
    realised: 0,
    balance: 2_500_000,
    blocked: 0,
    available: 2_500_000,
    available_options: 2_500_000,
    on_orders: 0,
    shares_at_cost: 0,
    borrowed: 0,
    arriving: 0,
    arrivals: [],
    open_trades: 0,
    ledger: [],
    call: null,
    ...over,
  }
}

/** ten RELIANCE bought for delivery at 1,290, still held */
export function makeLot(over: Partial<ShareLotOut> = {}): ShareLotOut {
  return {
    id: 'l1',
    symbol: 'RELIANCE',
    product: 'DELIVERY',
    day: '2026-11-12',
    settles_on: '2026-11-13',
    ts: T0,
    qty: 10,
    price: 1290,
    cost: 12_900,
    charges: 38.92,
    interest: 0,
    borrowed: 0,
    sold_day: null,
    sold_ts: null,
    sold_price: null,
    reason: null,
    intraday: false,
    days_held: null,
    bonus: false,
    short: false,
    gross: null,
    net: null,
    ...over,
  }
}

/** the same ten sold by hand at 1,300, three days later */
export function soldLot(over: Partial<ShareLotOut> = {}): ShareLotOut {
  return makeLot({
    charges: 95,
    sold_day: '2026-11-15',
    sold_ts: T0 + 3 * 1440 * MIN,
    sold_price: 1300,
    reason: 'hand',
    days_held: 3,
    gross: 100,
    net: 5,
    ...over,
  })
}

/** ten RELIANCE held for delivery, bought at 1,290 and at 1,300 now */
export function makePosition(over: Partial<PositionOut> = {}): PositionOut {
  return {
    symbol: 'RELIANCE',
    name: 'RELIANCE INDUSTRIES LTD',
    product: 'DELIVERY',
    qty: 10,
    settled: 10,
    sellable: 10,
    average: 1290,
    cost: 12_900,
    charges: 38.92,
    margin: 0,
    borrowed: 0,
    interest: 0,
    call_due: null,
    call_short: 0,
    target: null,
    stop: null,
    lots: [makeLot()],
    ltp: 1300,
    ltp_ts: T0,
    close_price: 1299.9,
    value: 12_999,
    gross: 99,
    net: 4,
    day_gross: 128.7,
    locked: 0,
    paused: null,
    short: false,
    ...over,
  }
}

/** the same ten with 9,882.69 of their cost borrowed, two days' interest on it so far */
export function makeFunded(over: Partial<PositionOut> = {}): PositionOut {
  const loan = { margin: 3017.31, borrowed: 9882.69, interest: 40 }
  return makePosition({
    product: 'MTF',
    ...loan,
    lots: [makeLot({ product: 'MTF', borrowed: loan.borrowed, interest: 40 })],
    net: -56,
    ...over,
  })
}

/** ten RELIANCE sold short at 1,310 today, and at 1,300 now */
export function makeShort(over: Partial<PositionOut> = {}): PositionOut {
  const lot = { product: 'INTRADAY', price: 1310, cost: 13_100, short: true } as const
  return makePosition({
    product: 'INTRADAY',
    short: true,
    settled: 0,
    average: 1310,
    cost: 13_100,
    margin: 2620,
    lots: [makeLot(lot)],
    close_price: 1300.1,
    value: 13_001,
    ...over,
  })
}

/** the same ten, that nobody sold back before the close */
export function makeAuction(over: Partial<PositionOut> = {}): PositionOut {
  const lot = { product: 'AUCTION', price: 1310, cost: 13_100, short: true } as const
  return makeShort({
    product: 'AUCTION',
    sellable: 0,
    margin: 4600,
    lots: [makeLot(lot)],
    close_price: null,
    value: null,
    gross: null,
    net: null,
    day_gross: null,
    ...over,
  })
}

/** an order to buy ten RELIANCE at 1,280, waiting for a seller */
export function makeShareOrder(over: Partial<ShareOrderOut> = {}): ShareOrderOut {
  return {
    id: 'o1',
    symbol: 'RELIANCE',
    side: 'BUY',
    product: 'DELIVERY',
    qty: 10,
    limit: 1280,
    reason: 'hand',
    day: '2026-11-12',
    placed_ts: Date.parse('2026-11-12T10:00:00+05:30'),
    state: 'open',
    done_ts: null,
    quality: 'live',
    filled: 0,
    average: null,
    value: 0,
    charged: 0,
    charges: [],
    reserved: 12_838.76,
    target: null,
    stop: null,
    short: false,
    note: null,
    ...over,
  }
}

/** ten RELIANCE paid ₹27 each, on its way */
export function makeShareEvent(over: Partial<ShareEventOut> = {}): ShareEventOut {
  return {
    id: 1,
    symbol: 'RELIANCE',
    kind: 'DIVIDEND',
    ex_day: '2026-11-12',
    label: 'Final',
    note: 'Rs.27 per share Final Dividend',
    state: 'applied',
    amount: 27,
    gives: 1,
    per: 1,
    qty: 10,
    added: 0,
    gross: 270,
    tax: 0,
    net: 270,
    pays_on: '2026-12-14',
    ...over,
  }
}

/** a share book with nothing in it */
export function makeBook(over: Partial<ShareBookOut> = {}): ShareBookOut {
  return {
    holdings: [],
    positions: [],
    funded: [],
    interest: 0,
    auctions: [],
    orders: [],
    closed: [],
    events: [],
    default_qty: 1,
    reason: null,
    ...over,
  }
}

/** buying one RELIANCE for delivery at the market */
export function makeShareQuote(over: Partial<ShareQuoteOut> = {}): ShareQuoteOut {
  return {
    symbol: 'RELIANCE',
    name: 'RELIANCE INDUSTRIES LTD',
    side: 'BUY',
    product: 'DELIVERY',
    qty: 1,
    limit: null,
    tick: 0.1,
    lot: 1,
    ltp: 1300,
    bid: 1299.9,
    ask: 1300.1,
    lower_circuit: 1158.4,
    upper_circuit: 1415.8,
    short: false,
    held: 0,
    sellable: 0,
    average: null,
    margin_pct: 20,
    no_intraday: null,
    mtf_pct: 23.39,
    no_mtf: null,
    borrowed: null,
    interest: null,
    price: 1300.1,
    value: 1300.1,
    cost: 25.13,
    charges: [
      { name: 'Brokerage', amount: 20 },
      { name: 'Transaction tax', amount: 1.3 },
    ],
    needed: 1325.23,
    available: 2_500_000,
    settles_on: '2026-11-13',
    phase: 'open',
    day: '2026-11-12',
    iep: null,
    ieq: null,
    refusal: null,
    ...over,
  }
}

/** three evenings: up a tenth, then back to one per cent down; the index up a tenth */
export function makePerformance(over: Partial<SharePerformanceOut> = {}): SharePerformanceOut {
  return {
    benchmark: 'Nifty 50',
    first_day: '2026-12-21',
    points: [
      { day: '2026-12-21', worth: 1000, pct: 0, benchmark_pct: 0 },
      { day: '2026-12-22', worth: 1100, pct: 10, benchmark_pct: 10 },
      { day: '2026-12-23', worth: 990, pct: -1, benchmark_pct: null },
    ],
    worth: 990,
    cost: 1000,
    borrowed: 0,
    put_in: 1010,
    realised: 0,
    unrealised: -10,
    dividends: 25,
    pct: -1,
    benchmark_pct: 10,
    largest_fall_pct: 10,
    ...over,
  }
}

/** one sale of ten in a group, 200 made before 12.50 of charges */
export function makeTaxRow(over: Partial<TaxRowOut> = {}): TaxRowOut {
  return {
    group: 'SHORT_TERM',
    symbol: 'RELIANCE',
    qty: 10,
    bought: '2026-05-10',
    sold: '2026-12-10',
    days: 214,
    cost: 1000,
    proceeds: 1200,
    charges: 12.5,
    transaction_tax: 2.5,
    interest: 0,
    gain: 187.5,
    bonus: false,
    short: false,
    ...over,
  }
}

/** the year 2026-27 with one short-term sale and one dividend */
export function makeTax(over: Partial<ShareTaxOut> = {}): ShareTaxOut {
  const none = {
    sales: 0,
    cost: 0,
    proceeds: 0,
    charges: 0,
    transaction_tax: 0,
    interest: 0,
    gain: 0,
  }
  return {
    year: 2026,
    first: '2026-04-01',
    last: '2027-03-31',
    years: [2026, 2025],
    rows: [makeTaxRow()],
    totals: [
      { group: 'INTRADAY', ...none },
      {
        ...none,
        group: 'SHORT_TERM',
        sales: 1,
        cost: 1000,
        proceeds: 1200,
        charges: 12.5,
        transaction_tax: 2.5,
        gain: 187.5,
      },
      { group: 'LONG_TERM', ...none },
    ],
    dividends: [
      {
        symbol: 'RELIANCE',
        label: 'Final',
        ex_day: '2026-08-14',
        paid: '2026-08-20',
        qty: 100,
        gross: 500,
        tax: 50,
        net: 450,
      },
    ],
    dividend_gross: 500,
    dividend_tax: 50,
    others: [],
    ...over,
  }
}
