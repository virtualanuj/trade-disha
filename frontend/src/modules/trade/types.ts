/*
 * The trade module's types: a hand-written mirror of `trade:api/trades.py`,
 * `trade:api/trade_path.py` and `trade:api/share_book.py`, and the frames it sends. Change both sides together.
 */
import type {
  BiasPoint,
  FrameBase,
  SharePhase,
  SignalDirection,
  SignalOut,
} from '../../core/api/types'

export type ExitReason =
  | 'TARGET'
  | 'STOP'
  | 'SQUARE_OFF'
  | 'MANUAL'
  // a trade held overnight (spec §28.7)
  | 'EXPIRY'
  | 'DELIVERY'
  | 'MARGIN_CALL'
/** squared off the same day, or held overnight (spec §28.7) */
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

/** Money trades bring in on a later day (spec §29.3). */
export interface ArrivalOut {
  /** ISO */
  day: string
  amount: number
}

/** The bank does not cover the futures held overnight (spec §28.7). */
export interface MarginCallOut {
  /** what to add, or free, to clear it */
  short: number
  /** epoch ms: from then on futures are closed until it is covered */
  due: number
}

/** The paper bank that funds paper trades (spec §29.1). Mirrors trade:api/trades.py BankOut. */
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
  /** kept for the share orders still waiting, already out of `available` */
  on_orders: number
  /** what the shares held were bought for, already out of `balance` */
  shares_at_cost: number
  /** the broker's part of the shares bought with borrowed money (spec §30.4) */
  borrowed: number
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
  // shares (spec §30.1)
  | 'BUY'
  | 'SELL'
  | 'SHORTAGE'
  | 'AUCTION'
  // company events on them (spec §30.2)
  | 'DIVIDEND'
  | 'FRACTION'
  | 'CORRECTION'
  // those bought with borrowed money (spec §30.4)
  | 'FUNDED'
  | 'REPAID'
  | 'INTEREST'
  | 'TOPUP'
  | 'PAYOFF'
  // trades opened before the payments (spec §29.3)
  | 'BLOCK'
  | 'SETTLE'

/** one cash move in the paper bank and its figures after it (spec §29.1) */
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
  /** the share order it belongs to, and its shares; null for any other row */
  order_id: string | null
  qty: number | null
  /** a cash move, or a trade of this app's markets; false: another app's market's trade,
   * shown as a plain ledger row without its detail (one account per database) */
  own: boolean
}

export interface BankStatementOut {
  /** oldest first; the running figures are over the whole history, whatever the filter */
  rows: StatementRowOut[]
}

/** what one day did to the bank's cash (spec §28.8) */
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

/** one day's trades and cash, for every market (spec §28.8) */
export interface TradeDayOut {
  /** ISO, IST */
  day: string
  /** the market clock's day: its open trades carry their live P&L */
  today: boolean
  /** held at any time that day, newest first */
  trades: PaperTradeOut[]
  /** the shares sold that day, newest first (spec §30.1) */
  shares: ShareLotOut[]
  /** the company events done that day, by ex-date (spec §30.2) */
  share_events: ShareEventOut[]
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
  /** the stop it opened with: its result in R is measured from the fill to here (spec §28.3) */
  first_stop: number
  /** the round trip's charges (spec §29.2): what it paid, or would if it closed now */
  cost: number
  /** line by line */
  charges: ChargeOut[]
  /** what opening it cost */
  entry_charges: number
  /** the closing order's charges: a flat part, and a % of its value */
  exit_fixed: number
  exit_pct: number
  /** the exchange's price step, which new levels are rounded to; null when the trade's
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
   * closes, and for a trade from before the payments (spec §29.3) */
  arriving: number | null
  arrives_on: string | null
  product: Product
  /** the ISO day an open trade ends at the latest; null once closed */
  last_day: string | null
  /** epoch ms when a margin call closes it unless money is added; null: no call */
  call_due: number | null
  /** opened on its contract's expiry day, or the last trading day before it */
  expiry_when: 'expiry_day' | 'day_before' | null
  /** target or stop changed after it opened */
  levels_edited: boolean
  /** opened by hand, with no signal */
  manual: boolean
  /** the hint: what to do now, and why; a closed trade's is the one it closed under */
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

/** An open paper trade's hint. Advice only: nothing is closed for the trader. */
export type HintKind = 'BOOK_PROFIT' | 'CUT_LOSS' | 'HOLD'

/** One change of a trade's hint. */
export interface HintChangeOut {
  ts: number
  hint: HintKind
  reason: string
  /** the traded instrument's price then */
  price: number
}

/** One set of levels a trade has had: at entry, then after each edit. */
export interface LevelChangeOut {
  ts: number
  target: number
  stop: number
  /** the price when they were set */
  ltp: number
  source: 'entry' | 'edit'
}

/** One step of a trade's chart: the last price recorded in it. */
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

/** A trade's chart (`GET /api/paper-trades/{id}/path`): its instrument's price from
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

/** One line of a trade's charges, both orders together (spec §29.2). */
export interface ChargeOut {
  /** "Brokerage", "Transaction tax", ... */
  name: string
  amount: number
}

/** One evening's settlement of a future held overnight (spec §28.7). */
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

/** One trade and the signal it was taken from (`GET /api/paper-trades/{id}`). */
export interface PaperTradeDetailOut {
  trade: PaperTradeOut
  /** null when opened by hand, or if the signal row is missing */
  signal: SignalOut | null
  /** oldest first; empty for the oldest trades */
  levels: LevelChangeOut[]
  /** every hint, oldest first */
  hints: HintChangeOut[]
  /** every evening settlement, oldest first */
  marks: MarkOut[]
}

/** What a trade opened by hand would be now (`GET /api/paper-trades/ticket`). */
export interface TicketOut {
  index: string
  direction: SignalDirection
  instrument_key: string
  trading_symbol: string
  strike: number
  expiry: string
  lots: number
  qty: number
  /** the exchange's price step: the levels are rounded to it */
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
  /** why it cannot be an intraday trade: the day's intraday trades are over */
  intraday_refusal: string | null
}

export interface PaperTradeFrame extends FrameBase {
  type: 'paper_trade'
  payload: { trades: PaperTradeOut[] }
}

/** Sent when a paper trade opens, closes or changes, when the parameters change, and when a
 * new day brings money in. */
export interface BankFrame extends FrameBase {
  type: 'bank'
  payload: BankOut
}

export type ShareSide = 'BUY' | 'SELL'
/** AUCTION: sold short and not bought back, so the exchange buys them in (spec §30.3) */
export type ShareProduct = TradedProduct | 'AUCTION'
/** what an order can ask for: paid in full and kept, kept with a part of the price borrowed (margin
 * funding, spec §30.4), or bought on a margin and sold the same day (spec §30.1) */
export type TradedProduct = 'DELIVERY' | 'MTF' | 'INTRADAY'
/** who sold shares: the trader, a level the trader set, the app at the square-off, the exchange
 * at its auction, or the broker for want of margin */
export type ShareReason = 'hand' | 'target' | 'stop' | 'square_off' | 'auction' | 'margin_call'
export type ShareOrderState = 'open' | 'filled' | 'lapsed' | 'withdrawn'

/** One fill of a share order. */
export interface FillOut {
  ts: number
  price: number
  qty: number
}

/** One paper order for shares. Mirrors trade:api/share_book.py. */
export interface ShareOrderOut {
  id: string
  symbol: string
  side: ShareSide
  product: ShareProduct
  qty: number
  /** null: at the market */
  limit: number | null
  reason: ShareReason
  /** ISO: it is for this day, and lapses when it ends */
  day: string
  placed_ts: number
  state: ShareOrderState
  done_ts: number | null
  quality: FillQuality
  filled: number
  /** what the filled part traded at */
  average: number | null
  value: number
  charged: number
  charges: ChargeOut[]
  /** the money kept for the part still waiting */
  reserved: number
  target: number | null
  stop: number | null
  /** it sells shares short, or buys them back (spec §30.3) */
  short: boolean
  /** why it lapsed, where that is not just the end of its day (spec §30.5) */
  note: string | null
}

/** Shares bought at one price; sold ones carry the sale and the P&L. Of a `short` one, `day`,
 * `ts`, `price` and `cost` are its sale's and the `sold_` fields its purchase's. */
export interface ShareLotOut {
  id: string
  symbol: string
  product: ShareProduct
  /** bought on, and in the account from, ISO */
  day: string
  settles_on: string
  ts: number
  qty: number
  price: number
  cost: number
  /** the purchase's part, the sale's, and the interest */
  charges: number
  /** the part of `charges` that borrowing cost (spec §30.4) */
  interest: number
  /** the broker's part of the cost */
  borrowed: number
  sold_day: string | null
  sold_ts: number | null
  sold_price: number | null
  reason: ShareReason | null
  /** charged as intraday: sold the day it was bought */
  intraday: boolean
  days_held: number | null
  /** given by a bonus: on sale only from `settles_on` */
  bonus: boolean
  /** sold first (spec §30.3) */
  short: boolean
  gross: number | null
  net: number | null
}

/** A share held in one product; the live figures are at what a buyer offers now. Of a `short`
 * one, `average` and `cost` are what it was sold for, and they are at what a seller asks. */
export interface PositionOut {
  symbol: string
  name: string
  product: ShareProduct
  qty: number
  /** in the account; the rest arrive on their lots' `settles_on` */
  settled: number
  /** what a new sale may take */
  sellable: number
  average: number
  cost: number
  charges: number
  /** held in the bank (intraday, or behind a loan) */
  margin: number
  /** the broker's part of the cost (spec §30.4) */
  borrowed: number
  /** what borrowing has cost so far; not in `charges` */
  interest: number
  /** sold on this day unless more margin is put in, ISO; null: no margin call */
  call_due: string | null
  /** what is missing at the price now; null: it has no price */
  call_short: number | null
  target: number | null
  stop: number | null
  /** as they came into the account: the order they are sold in */
  lots: ShareLotOut[]
  ltp: number | null
  ltp_ts: number | null
  /** null: nobody is there to trade with */
  close_price: number | null
  value: number | null
  gross: number | null
  net: number | null
  /** since yesterday's close, or since bought today */
  day_gross: number | null
  /** bonus shares, not on sale yet */
  locked: number
  /** why its target, stop and sales wait: a company event is suspected; null: they do not */
  paused: string | null
  /** sold first, to be bought back (spec §30.3) */
  short: boolean
}

/** OTHER: rights, a merger, or anything not understood; SUSPECT: the price or the ISIN changed as
 * an event would; HAND: the trader's correction (spec §30.2) */
export type ShareEventKind = 'DIVIDEND' | 'BONUS' | 'SPLIT' | 'OTHER' | 'SUSPECT' | 'HAND'
/** by_hand: waits for the trader */
export type ShareEventState =
  'coming' | 'applied' | 'by_hand' | 'cleared' | 'corrected' | 'dismissed'

/** A company event on a share held. Mirrors trade:api/share_book.py. */
export interface ShareEventOut {
  id: number
  symbol: string
  kind: ShareEventKind
  /** ISO: whoever held the share on the evening before is entitled */
  ex_day: string
  /** the dividend's type, or the event's name */
  label: string
  /** the broker's words, or what was seen */
  note: string
  state: ShareEventState
  /** a dividend's rupees a share */
  amount: number
  /** shares after it for every `per` before */
  gives: number
  per: number
  /** held on the evening before */
  qty: number
  /** shares it brought */
  added: number
  gross: number
  /** held back from a dividend */
  tax: number
  /** what it made: its money less the tax, and what a correction did to the cost */
  net: number
  /** the day its money arrives, ISO */
  pays_on: string | null
}

/** The shares held and today's orders (`GET /api/share-book`, and the `share_book` frame). */
export interface ShareBookOut {
  holdings: PositionOut[]
  /** intraday */
  positions: PositionOut[]
  /** bought with borrowed money (spec §30.4) */
  funded: PositionOut[]
  /** what all that is borrowed costs a day */
  interest: number
  /** sold short and not bought back: the exchange will (spec §30.3) */
  auctions: PositionOut[]
  /** today's, newest first */
  orders: ShareOrderOut[]
  /** sold today, newest first */
  closed: ShareLotOut[]
  /** waiting for the trader, coming, or done lately; the latest ex-date first */
  events: ShareEventOut[]
  default_qty: number | null
  /** why there is no book: this app has no shares, or they did not load */
  reason: string | null
}

/** What an order for shares would be now (`GET /api/share-book/ticket`). */
export interface ShareQuoteOut {
  symbol: string
  name: string
  side: ShareSide
  product: TradedProduct
  qty: number
  limit: number | null
  tick: number
  lot: number
  ltp: number | null
  bid: number | null
  ask: number | null
  lower_circuit: number | null
  upper_circuit: number | null
  /** it sells shares short, or buys them back (spec §30.3) */
  short: boolean
  /** of this product; sold short, if `short` */
  held: number
  sellable: number
  average: number | null
  /** an intraday order's margin; null: the share has no intraday, `no_intraday` says why */
  margin_pct: number | null
  no_intraday: string | null
  /** the trader's part with borrowed money; null: the broker lends nothing, `no_mtf` says why */
  mtf_pct: number | null
  no_mtf: string | null
  /** what a purchase with borrowed money borrows, and what that adds a day in interest */
  borrowed: number | null
  interest: number | null
  /** the average it would trade at */
  price: number | null
  value: number | null
  cost: number | null
  charges: ChargeOut[]
  /** what must be free in the bank */
  needed: number | null
  available: number
  /** ISO */
  settles_on: string
  /** the session it would go into (spec §30.5), and its day, ISO */
  phase: SharePhase
  day: string
  /** what the auction that is on would trade at now, and how many shares */
  iep: number | null
  ieq: number | null
  /** why it would be refused now */
  refusal: string | null
}

/** Some days' orders with their fills, and the shares sold and the company events done on them,
 * newest first. */
export interface ShareHistoryOut {
  orders: ShareOrderOut[]
  /** by order id */
  fills: Record<string, FillOut[]>
  closed: ShareLotOut[]
  events: ShareEventOut[]
}

/** Sent when an order or a holding changes, and once a second while shares are held. */
export interface ShareBookFrame extends FrameBase {
  type: 'share_book'
  payload: ShareBookOut
}

/** The trades' keys in `hello`; an app without the trade module sends none. */
export interface TradeHello {
  /** open trades plus today's */
  paper_trades: PaperTradeOut[]
  bank: BankOut
  share_book: ShareBookOut
}

/** An evening on the two lines: what was made from the first evening to this one. */
export interface PerformancePointOut {
  /** ISO */
  day: string
  worth: number
  pct: number
  /** the index's, over the same days; null: not known */
  benchmark_pct: number | null
}

/** How the shares kept from day to day have done over some evenings (spec §30.7). */
export interface SharePerformanceOut {
  /** the index's name; empty: there is none */
  benchmark: string
  /** the first evening on record, ISO; nothing is known before it */
  first_day: string | null
  points: PerformancePointOut[]
  /** at the last close */
  worth: number
  cost: number
  borrowed: number
  /** bought less sold over the days, charges included */
  put_in: number
  realised: number
  /** before the charges of selling */
  unrealised: number
  dividends: number
  pct: number
  benchmark_pct: number | null
  largest_fall_pct: number
}

export type TaxGroup = 'INTRADAY' | 'SHORT_TERM' | 'LONG_TERM'

/** One lot sold in a tax year (spec §30.8). */
export interface TaxRowOut {
  group: TaxGroup
  symbol: string
  qty: number
  /** the day the holding counts from, ISO */
  bought: string
  sold: string
  days: number
  cost: number
  proceeds: number
  /** those a return takes off: all but the transaction tax */
  charges: number
  transaction_tax: number
  /** on borrowed money; not taken off */
  interest: number
  /** the proceeds less the cost and those charges */
  gain: number
  bonus: boolean
  short: boolean
}

export interface TaxTotalOut {
  group: TaxGroup
  sales: number
  cost: number
  proceeds: number
  charges: number
  transaction_tax: number
  interest: number
  gain: number
}

export interface TaxDividendOut {
  symbol: string
  label: string
  ex_day: string
  /** the day the money arrives, else the ex-date */
  paid: string
  qty: number
  gross: number
  /** held back */
  tax: number
  net: number
}

/** Money or a change of cost with no sale behind it. */
export interface TaxOtherOut {
  symbol: string
  kind: string
  day: string
  note: string
  amount: number
}

/** What a tax year's sales of shares come to (spec §30.8); no tax is worked out. */
export interface ShareTaxOut {
  /** the year its April is in */
  year: number
  /** ISO */
  first: string
  last: string
  /** those there is anything for, the latest first */
  years: number[]
  /** by group, then by the day sold */
  rows: TaxRowOut[]
  /** intraday, short-term, long-term */
  totals: TaxTotalOut[]
  dividends: TaxDividendOut[]
  dividend_gross: number
  dividend_tax: number
  others: TaxOtherOut[]
}
