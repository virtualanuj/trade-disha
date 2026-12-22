import { T0 } from '../../../core/test/fixtures'
import type { BankOut, PaperTradeOut } from '../types'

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
    arriving: 0,
    arrivals: [],
    open_trades: 0,
    ledger: [],
    call: null,
    ...over,
  }
}
