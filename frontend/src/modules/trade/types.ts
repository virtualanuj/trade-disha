/*
 * The trade module's types: a hand-written mirror of `trade:api/trades.py` and
 * `trade:api/trade_path.py`, and the frames it sends. Change both sides together.
 */
import type { BiasPoint, FrameBase, SignalDirection, SignalOut } from '../../core/api/types'

export type ExitReason =
  | 'TARGET'
  | 'STOP'
  | 'SQUARE_OFF'
  | 'MANUAL'
  // a trade held overnight (spec §8.10)
  | 'EXPIRY'
  | 'DELIVERY'
  | 'MARGIN_CALL'
/** squared off the same day, or held overnight (spec §8.10) */
export type Product = 'INTRADAY' | 'CARRY'
export type FillQuality = 'live' | 'after_gap' | 'stale'

/** One cash move in the paper bank: the opening deposit, then one per change of it. */
export interface BankLedgerEntryOut {
  id: number
  /** epoch ms */
  ts: number
  kind: 'OPEN' | 'DEPOSIT' | 'WITHDRAW'
  /** always positive */
  amount: number
  /** the opening balance after this entry */
  opening_balance: number
  config_version: number | null
}

/** Money trades bring in on a later day (spec §8.9). */
export interface ArrivalOut {
  /** ISO */
  day: string
  amount: number
}

/** The bank does not cover the futures held overnight (spec §8.10). */
export interface MarginCallOut {
  /** what to add, or free, to clear it */
  short: number
  /** epoch ms: from then on futures are closed until it is covered */
  due: number
}

/** The paper bank that funds paper trades (spec §8.5). Mirrors trade:api/trades.py BankOut. */
export interface BankOut {
  /** the parameter in force: cash put in, net of withdrawals */
  opening_balance: number
  /** epoch ms when the opening deposit was recorded */
  opened_ts: number
  /** cash deposited and withdrawn after the opening */
  deposited: number
  withdrawn: number
  /** net of every closed trade the bank funded */
  realised: number
  /** the cash in the account now */
  balance: number
  /** margin held by open trades */
  blocked: number
  /** balance minus blocked: what a new trade can draw on */
  available: number
  /** the same with what options were sold for, which buys options at once */
  available_options: number
  /** what closed trades bring in later, and by day, soonest first */
  arriving: number
  arrivals: ArrivalOut[]
  open_trades: number
  /** oldest first */
  ledger: BankLedgerEntryOut[]
  call: MarginCallOut | null
}

export type StatementKind =
  | 'OPEN'
  | 'DEPOSIT'
  | 'WITHDRAW'
  | 'PREMIUM'
  | 'SALE'
  | 'MARGIN'
  | 'DAILY'
  | 'RELEASE'
  | 'ARRIVE'
  // trades opened before the payments (spec §8.9)
  | 'BLOCK'
  | 'SETTLE'

/** one cash move in the paper bank and its figures after it (spec §8.5) */
export interface StatementRowOut {
  /** epoch ms: wall clock for a cash move, market time for a trade */
  ts: number
  kind: StatementKind
  /** change in the margin held */
  held: number
  /** change in the cash */
  cash: number
  /** change in what is arriving */
  due: number
  /** what the trade's order was charged, already in `cash` or `due` */
  charges: number
  balance: number
  blocked: number
  arriving: number
  available: number
  /** the trade; null for a deposit or withdrawal */
  trade_id: string | null
  index: string | null
  direction: SignalDirection | null
  strike: number | null
  trading_symbol: string | null
  /** a cash move, or a trade of this app's markets; false: another app's market's trade,
   * shown as a plain ledger row without its detail (one account per database) */
  own: boolean
}

export interface BankStatementOut {
  /** oldest first; the running figures are over the whole history, whatever the filter */
  rows: StatementRowOut[]
}

/** what one day did to the bank's cash (spec §8.11) */
export interface DayCashOut {
  start: number
  paid_in: number
  /** negative, or 0 */
  paid_out: number
  /** so far, on the day itself */
  end: number
  /** what the day's own moves bring in on a later day */
  arriving: number
}

/** one day's trades and cash, for every market (spec §8.11) */
export interface TradeDayOut {
  /** ISO, IST */
  day: string
  /** the market clock's day: its open trades carry their live P&L */
  today: boolean
  /** held at any time that day, newest first */
  trades: PaperTradeOut[]
  cash: DayCashOut
}

export interface PaperTradeOut {
  id: string
  /** "manual" for a trade opened by hand; read `manual`, not this */
  signal_id: string
  index: string
  instrument_key: string
  trading_symbol: string
  direction: SignalDirection
  strike: number
  expiry: string
  lots: number
  qty: number
  /** the signal's entry price; opened by hand, the price the ticket showed */
  signal_entry: number
  entry_price: number
  entry_ts: number
  /** fill minus `signal_entry` */
  slippage: number
  target_price: number
  stop_price: number
  /** the round trip's charges (spec §8.8): what it paid, or would if it closed now */
  cost: number
  /** line by line */
  charges: ChargeOut[]
  /** what opening it cost */
  entry_charges: number
  /** the closing order's charges: a flat part, and a % of its value */
  exit_fixed: number
  exit_pct: number
  /** the exchange's price step, which new levels are rounded to (E92); null when the trade's
   * market is not loaded */
  tick: number | null
  status: 'open' | 'closed'
  exit_price: number | null
  exit_ts: number | null
  exit_reason: ExitReason | null
  exit_fill_quality: FillQuality | null
  exit_price_age_ms: number | null
  gross: number | null
  net: number | null
  warning: 'bias_reversed' | null
  /** margin held in the paper bank while open; 0 for an option, which is paid for */
  blocked: number
  /** funded by the paper bank; false for trades from before it */
  banked: boolean
  /** what its close brings into the bank later, and the ISO day it arrives; null until it
   * closes, and for a trade from before the payments (spec §8.9) */
  arriving: number | null
  arrives_on: string | null
  product: Product
  /** the ISO day an open trade ends at the latest; null once closed */
  last_day: string | null
  /** epoch ms when a margin call closes it unless money is added; null: no call */
  call_due: number | null
  /** opened on its contract's expiry day, or the last trading day before it */
  expiry_when: 'expiry_day' | 'day_before' | null
  /** target or stop changed after it opened (E23) */
  levels_edited: boolean
  /** opened by hand, with no signal (E23) */
  manual: boolean
  /** the hint (E64): what to do now, and why; a closed trade's is the one it closed under */
  hint: HintKind | null
  hint_reason: string | null
  hint_ts: number | null
  /** the first Book profit or Cut loss, its time and price, and the net had it closed then */
  first_exit_hint: HintKind | null
  first_exit_hint_ts: number | null
  first_exit_hint_price: number | null
  first_exit_hint_net: number | null
  /** live view while open */
  ltp: number | null
  ltp_ts: number | null
  /** what closing it now gives: the bid, or the ask for a short */
  close_price: number | null
  live_gross: number | null
  live_net: number | null
}

/** An open paper trade's hint (E64). Advice only: nothing is closed for the trader. */
export type HintKind = 'BOOK_PROFIT' | 'CUT_LOSS' | 'HOLD'

/** One change of a trade's hint (E64). */
export interface HintChangeOut {
  ts: number
  hint: HintKind
  reason: string
  /** the traded instrument's price then */
  price: number
}

/** One set of levels a trade has had: at entry, then after each edit (E23). */
export interface LevelChangeOut {
  ts: number
  target: number
  stop: number
  /** the price when they were set */
  ltp: number
  source: 'entry' | 'edit'
}

/** One step of a trade's chart (E74): the last price recorded in it. */
export interface PathPointOut {
  /** epoch ms of the step's last tick */
  t: number
  p: number
}

/** The underlying on a trade's chart: the index spot (an option) or the metal's world spot
 * (a future). Mirrors trade:api/trade_path.py UnderlyingOut. */
export interface UnderlyingOut {
  /** "NIFTY spot", "XAUUSD" */
  name: string
  key: string
  /** empty when none is recorded for the window */
  points: PathPointOut[]
}

/** A trade's chart (`GET /api/paper-trades/{id}/path`, E74): its instrument's price from
 * two minutes before the entry to two after the exit (to now while open). */
export interface TradePathOut {
  trade: PaperTradeOut
  /** every hint change, oldest first; the chart drops repeats of the same hint */
  hints: HintChangeOut[]
  start_ms: number
  end_ms: number
  step_ms: number
  points: PathPointOut[]
  /** null: no underlying known for this market */
  underlying: UnderlyingOut | null
  /** the market's bias at each minute close, oldest first, from the one in force at the
   * start; `t` is the minute's start, so each holds from t + 1 minute */
  bias: BiasPoint[]
}

/** One line of a trade's charges, both orders together (spec §8.8). */
export interface ChargeOut {
  /** "Brokerage", "Transaction tax", ... */
  name: string
  amount: number
}

/** One evening's settlement of a future held overnight (spec §8.10). */
export interface MarkOut {
  /** the trading day, ISO */
  day: string
  ts: number
  /** the day's closing price */
  price: number
  /** a loss, paid that evening; never above zero */
  cash: number
  /** a gain, and the ISO day it came in */
  arriving: number
  arrives_on: string | null
}

/** One trade and the signal it was taken from (`GET /api/paper-trades/{id}`, E19). */
export interface PaperTradeDetailOut {
  trade: PaperTradeOut
  /** null when opened by hand, or if the signal row is missing */
  signal: SignalOut | null
  /** oldest first; empty for trades from before E23 */
  levels: LevelChangeOut[]
  /** every hint, oldest first (E64) */
  hints: HintChangeOut[]
  /** every evening settlement, oldest first (E82) */
  marks: MarkOut[]
}

/** What a trade opened by hand would be now (`GET /api/paper-trades/ticket`, E23). */
export interface TicketOut {
  index: string
  direction: SignalDirection
  instrument_key: string
  trading_symbol: string
  strike: number
  expiry: string
  lots: number
  qty: number
  /** the exchange's price step: the levels are rounded to it (E92) */
  tick: number
  ltp: number | null
  ltp_ts: number | null
  /** what it would open at: the ask, or the bid for a sale */
  fill: number | null
  /** the signal rule's target and stop at that price */
  target: number | null
  stop: number | null
  /** the round trip's charges, closing at the same price, and line by line */
  cost: number | null
  charges: ChargeOut[]
  /** these three: as on PaperTradeOut */
  entry_charges: number | null
  exit_fixed: number | null
  exit_pct: number | null
  /** what must be free in the paper bank to open it */
  needed: number | null
  /** the bank's money free for this kind of contract */
  available: number | null
  /** why an open would be refused now */
  refusal: string | null
  /** the last day it may be carried to, ISO, or why it cannot be held overnight */
  carry_until: string | null
  carry_refusal: string | null
}

export interface PaperTradeFrame extends FrameBase {
  type: 'paper_trade'
  payload: { trades: PaperTradeOut[] }
}

export interface JournalStatsOut {
  /** "overall", an index, "bullion", a metal, or "manual" (opened by hand) */
  scope: string
  trades: number
  hits: number
  hit_rate: number | null
  avg_win: number | null
  avg_loss: number | null
  net_total: number
  gross_total: number
  avg_duration_s: number | null
  by_reason: Partial<Record<ExitReason, number>>
  non_live_fills: number
}

export interface JournalOut {
  stats: JournalStatsOut[]
  open_trades: number
}

/** Sent when a paper trade opens, closes or changes, when the parameters change, and when a
 * new day brings money in. */
export interface BankFrame extends FrameBase {
  type: 'bank'
  payload: BankOut
}

/** The trades' keys in `hello`; an app without the trade module sends none. */
export interface TradeHello {
  /** open trades plus today's */
  paper_trades: PaperTradeOut[]
  bank: BankOut
}
