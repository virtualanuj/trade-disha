export interface FeedHealth {
  state: 'connecting' | 'connected' | 'disconnected'
  last_tick_ts: number | null
  tick_age_ms: number | null
  reconnects: number
  subscribed: number
  provider: string
  /** the broker refused the socket: too many open (its connection limit) */
  limited: boolean
}

/** A connection a role is bound to (`core:connections.py`); `state` is `idle` while none
 * is open. */
export interface ConnectionHealth {
  name: string
  roles: string[]
  state: 'connecting' | 'connected' | 'disconnected' | 'idle'
  auth: AuthState | CtraderState
  subscribed: number
  reconnects: number
  limited: boolean
}

export type MarketStatus = 'pre_open' | 'live' | 'closed' | 'holiday'
export type AuthState = 'missing' | 'valid' | 'expired' | 'not_required'

export type BannerCode =
  | 'login_missing'
  | 'login_expired'
  | 'feed_not_started'
  | 'feed_gap'
  | 'market_closed'
  | 'holiday'
  | 'pre_open'

export interface BannerOut {
  code: BannerCode
  level: 'info' | 'error'
  since_ms: number | null
}

/** Bullion trades MCX hours (to 23:30), not NSE's; mirrors `BullionStatusOut`. */
export interface BullionStatusOut {
  status: 'live' | 'stale' | 'closed' | 'holiday'
  /** when prices went stale */
  since_ms: number | null
}

export type CtraderState = 'not_configured' | 'missing' | 'valid' | 'expired'

/** one cTrader spot symbol in the drawer: its last price and when; null before the first */
export interface CtraderSymbolOut {
  name: string
  symbol: string
  ltp: number | null
  updated_ts: number | null
}

/** Tools -> cTrader (E65): the credentials, each secret masked, and how the stream is doing */
export interface CtraderStatusOut {
  state: CtraderState
  host: 'demo' | 'live'
  client_id: string | null
  client_secret: string | null
  access_token: string | null
  refresh_token: string | null
  expires_at: number | null
  saved_at: number | null
  source: 'saved' | 'refreshed' | 'forgotten' | null
  streaming: boolean
  connected: boolean
  rejected: boolean
  error: string | null
  reconnects: number
  account_id: number | null
  broker: string | null
  scope: string | null
  missing: string[]
  symbols: CtraderSymbolOut[]
}

/** a save: a blank or missing field keeps what is in force */
export interface CtraderCredentialsIn {
  client_id?: string
  client_secret?: string
  access_token?: string
  refresh_token?: string
}

export interface HealthResponse {
  status: string
  app: string
  version: string
  market_status: MarketStatus
  now_ms: number
  auth: AuthState
  /** cTrader's credentials for spot gold and silver (E65) */
  ctrader: CtraderState
  feed: FeedHealth
  /** the session's bound connections; empty before it starts */
  connections: ConnectionHealth[]
  replay_day: string | null
  /** connected and a tick arrived within the last few seconds */
  feed_live: boolean
  /** why the screen is not live; null when all is well */
  banner: BannerOut | null
  /** MCX session state for the BULLION tab; null without bullion. Display only. */
  bullion: BullionStatusOut | null
  serves_frontend: boolean
  /** the app's markets in its order (`nse`, `bullion`, `macro`); the first sets the status */
  modules: string[]
}

export interface InstrumentOut {
  instrument_key: string
  trading_symbol: string
  instrument_type: 'INDEX' | 'FUT' | 'CE' | 'PE'
  expiry: string | null
  strike: number | null
  lot_size: number
}

export interface StrikePairOut {
  strike: number
  ce: InstrumentOut
  pe: InstrumentOut
}

export interface ResolvedIndexOut {
  index: string
  spot: InstrumentOut
  future: InstrumentOut
  options_expiry: string
  is_expiry_day: boolean
  strike_step: number
  atm: number
  lot_size: number
  strikes: StrikePairOut[]
}

export interface IndexPrices {
  index: string
  spot_ltp: number | null
  spot_ts: number | null
  fut_ltp: number | null
  fut_ts: number | null
}

export interface HopOut {
  hop: string
  n: number
  p50: number
  p95: number
  p99: number
  max: number
}

/** The browser's samples for one market's frames (`MarketLatencyIn`). */
export interface MarketLatencyIn {
  out_to_recv_ms: number[]
  recv_to_paint_ms: number[]
}

/** The browser's per-minute post (`ClientLatencyIn`): NSE's at the top level. */
export interface ClientLatencyIn extends MarketLatencyIn {
  mcx: MarketLatencyIn
  spot: MarketLatencyIn
}

export interface MetricsResponse {
  last_1m: HopOut[]
  last_15m: HopOut[]
}

interface FrameBase {
  ts: number
  t_src: number | null
  t_in: number | null
  t_out: number
  /** the market clock when sent (in replay, the recorded day's); `ts` is the wall clock */
  t_mkt: number
  /** on a `bullion` or `quotes` frame an MCX or cTrader spot tick set off: time it for that
   * market (enhancement 43); absent elsewhere */
  lat?: 'mcx' | 'spot'
}

/**
 * The `hello` snapshot. Each market adds its own keys (E77.5a): an app without NSE sends no
 * `instruments`, `prices`, `chains`, `candles`, `stats` or `flow`, one without bullion no
 * `bullion`, `bullion_candles` or `bullion_chains`; an absent key reads as empty.
 */
export interface HelloFrame extends FrameBase {
  type: 'hello'
  payload: {
    health: HealthResponse
    instruments?: ResolvedIndexOut[]
    prices?: IndexPrices[]
    chains?: ChainOut[]
    candles?: CandlesResponse[]
    bias: BiasOut[]
    parameters: ParametersOut
    signals_active: SignalOut[]
    /** without evidence: only the signal card reads it, from `signals_active` */
    signals_today: SignalBriefOut[]
    gates: GateOut[]
    flow?: FlowOut[]
    paper_trades: PaperTradeOut[]
    bank: BankOut
    stats?: IndexStatsOut[]
    bullion?: BullionOut
    bullion_candles?: BullionCandlesOut[]
    /** GOLD's and SILVER's MCX options (E53); empty without them */
    bullion_chains?: BullionChainOut[]
    news: NewsOut
    quotes: QuoteOut[]
  }
}

/** A market-wide rate on the rates strip that no other view carries: SENSEX (E26). */
export interface QuoteOut {
  name: string
  ltp: number | null
  prev_close: number | null
  change: number | null
  change_pct: number | null
  updated_ts: number | null
  /** spot only (E70): the spot day's range (18:00 to 17:00 New York), the price 5 min ago */
  day_high: number | null
  day_low: number | null
  ago_5m: number | null
}

/** Every metal's MCX options for the panel (E53), at most once a chain interval. */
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

/** A metal's MCX options (E53): mirrors `api/bullion_chain.py:BullionChainOut`. */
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

export interface QuotesFrame extends FrameBase {
  type: 'quotes'
  payload: QuoteOut[]
}

/** Order-flow score for an index and its parts, each -1 (selling) to +1 (buying). */
export interface FlowOut {
  index: string
  ts: number
  /** null when no part has data */
  score: number | null
  fut_book: number | null
  fut_trades: number | null
  options: number | null
  /** true when signals fire on it; false while it is only recorded (shadow) */
  live: boolean
}

export interface FlowFrame extends FrameBase {
  type: 'flow'
  payload: FlowOut
}

export interface TickFrame extends FrameBase {
  type: 'tick'
  payload: IndexPrices
}

export interface HealthFrame extends FrameBase {
  type: 'health'
  payload: HealthResponse
}

export interface PongFrame extends FrameBase {
  type: 'pong'
  payload: null
}

export type Frame =
  | HelloFrame
  | QuotesFrame
  | BullionChainFrame
  | TickFrame
  | HealthFrame
  | PongFrame
  | ChainFrame
  | CandleFrame
  | BiasFrame
  | ParametersFrame
  | SignalFrame
  | PaperTradeFrame
  | SignalLiveFrame
  | StatsFrame
  | FlowFrame
  | BullionFrame
  | BullionCandleFrame
  | ChartBarFrame
  | ChartFormingFrame
  | NewsFrame
  | BankFrame

export type BuildUp =
  'long_buildup' | 'short_buildup' | 'short_covering' | 'long_unwinding' | 'none'

export interface LegOut {
  ltp: number | null
  chg_pct: number | null
  oi: number | null
  oi_chg_open: number | null
  oi_chg_min: number | null
  iv: number | null
  buildup: BuildUp
}

export interface ChainRowOut {
  strike: number
  ce: LegOut
  pe: LegOut
}

export interface ChainOut {
  index: string
  expiry: string
  /** the options expiry after this one, ISO, which the panel can show instead (E68); null on
   * the next expiry's own chain and when there is none. Absent from older test fixtures. */
  next_expiry?: string | null
  step: number
  atm: number
  spot: number | null
  pcr: number | null
  max_pain: number | null
  total_ce_oi: number
  total_pe_oi: number
  oi_baseline: 'session_open' | 'partial'
  max_abs_oi_chg: number
  updated_ts: number | null
  rows: ChainRowOut[]
}

export interface ChainFrame extends FrameBase {
  type: 'chain'
  payload: ChainOut
}

export interface CandleOut {
  t: number
  o: number
  h: number
  l: number
  c: number
  v: number
  synthetic: boolean
  /** buyer- and seller-initiated volume (E8); null with no side information (an index, a
   * backfilled minute) */
  bv: number | null
  sv: number | null
}

export interface OverlayOut {
  t: number
  ema_fast: number | null
  ema_slow: number | null
  vwap: number | null
  supertrend: number | null
  supertrend_dir: number
}

/** The chart's intervals (E27); the bias and signals stay on 1-minute closes. */
export type ChartInterval = '10s' | '30s' | '1m' | '5m'

/** A chart at one interval: closed bars, the lines at each, and the volume bars (an
 * index's future, or the metal itself) for VWAP and net volume. Mirrors api ChartOut. */
export interface ChartOut {
  /** an index or a metal */
  name: string
  interval: ChartInterval
  candles: CandleOut[]
  overlays: OverlayOut[]
  vol_candles: CandleOut[]
}

export interface ChartBarFrame extends FrameBase {
  type: 'chart_bar'
  payload: {
    name: string
    interval: ChartInterval
    /** price: the chart's own candles; vol: the volume bars under them */
    role: 'price' | 'vol'
    candle: CandleOut
    /** the lines at this bar, on price bars only */
    overlay: OverlayOut | null
  }
}

/** a bar still open (E59): drawn as the chart's last bar until its close arrives */
export interface FormingBarOut {
  name: string
  interval: ChartInterval
  role: 'price' | 'vol'
  candle: CandleOut
}

/** every chart's open bars, every few seconds while any moves */
export interface ChartFormingFrame extends FrameBase {
  type: 'chart_forming'
  payload: { bars: FormingBarOut[] }
}

export interface CandlesResponse {
  index: string
  spot_key: string
  candles: CandleOut[]
  overlays: OverlayOut[]
  /** the near-month future's candles, for net volume under the index chart */
  fut_candles: CandleOut[]
  /** today's bias per minute, for the 1-minute chart's hover (E63) */
  bias: BiasPoint[]
}

/** A market's bias at one minute close, without the evidence. Mirrors api BiasPoint. */
export interface BiasPoint {
  /** the minute's start, epoch ms */
  t: number
  bias: number
  label: 'Bullish' | 'Neutral' | 'Bearish'
  strength: number
}

/** Where an evidence row's data comes from (E48); absent from biases stored before it. */
export interface EvidenceInfo {
  /** the feed and the instrument, e.g. "USDINR FUT 29 DEC 26 · Upstox market feed" */
  source: string
  /** when that market trades, e.g. "09:00 to 17:00 IST" */
  hours: string
  /** the first and last minute of data the reading had (epoch ms); null: none */
  data_from: number | null
  data_to: number | null
  /** the latest price seen; null when unknown */
  last_tick_ts: number | null
}

export interface IndicatorOut {
  name: string
  /** 'macro' since E12: the dollar, USD/INR, crude and gold (spec §8.6), plus NIFTY's
   * GIFT Nifty gap since E14; 'flow' since E13, bullion only: net traded volume and the
   * order book's lean (spec §9a) */
  group: 'trend' | 'oi' | 'premium' | 'flow' | 'macro' | 'options'
  score: number
  note: string
  /** 'info': shown with the evidence, never weighted (silver) */
  quality: 'ok' | 'warming' | 'partial' | 'info'
  value: Record<string, number>
  weight: number
  contribution: number
  /** false: switched off in Config (`factors`), so weight 0 (E15/E16); true in older rows */
  enabled: boolean
  /** E48: missing or null in older rows */
  info?: EvidenceInfo | null
}

export interface BiasOut {
  index: string
  minute_ts: number
  bias: number
  label: 'Bullish' | 'Neutral' | 'Bearish'
  strength: number
  is_expiry_day: boolean
  group_scores: Record<string, number>
  group_weights: Record<string, number>
  indicators: IndicatorOut[]
}

/** The parameters by section ("core", then each loaded market's: "nse", "bullion"), each
 * section by group: `params.nse.bias.entry_threshold`. */
export type ParamValues = Record<string, Record<string, unknown>>

/** The config in force: a numbered, tagged version of the tunable parameters. */
/** A parameter section: its stored name ("nse") and its name on the screens ("NIFTY"). */
export interface ParamSectionRef {
  name: string
  label: string
}

export interface ParametersOut {
  version: number
  tag: string
  created_ts: number
  params: ParamValues
  /** the sections this app loads, in `params`' order ("core" first) */
  sections: ParamSectionRef[]
}

/** One editable value, as `GET /api/parameters/schema` describes it. */
export interface ParameterField {
  /** "nse.bias.entry_threshold", "nse.signal.expiry_points.NIFTY.target" */
  path: string
  /** the section and group, "nse.bias" */
  group: string
  /** the path without its group */
  key: string
  /** the group's heading, "NIFTY · bias" */
  label: string
  kind: 'number' | 'integer' | 'choice' | 'time'
  help: string
  ge: number | null
  gt: number | null
  le: number | null
  lt: number | null
  choices: string[] | null
  /** the value its section's seed file (config/<section>/params.toml) gives (times as
   * HH:MM); null if it has none */
  default: number | string | null
  /** what raising it does (later, for a time); null for a choice */
  higher: string | null
  lower: string | null
  /** where it is explained: "signal.md §6.2" */
  doc: string
}

export interface ConfigVersionOut {
  version: number
  tag: string
  created_ts: number
  source: 'seed' | 'edit' | 'revert'
  reverted_from: number | null
  active: boolean
  /** the sections whose values differ from the version before (the first: all it holds) */
  changed: ParamSectionRef[]
}

export interface ConfigVersionDetail extends ConfigVersionOut {
  /** by section, not re-validated: an old version may not have today's fields (one saved
   * before the sections is shown converted) */
  params: ParamValues
}

export interface CandleFrame extends FrameBase {
  type: 'candle'
  payload: { index: string; role: 'spot' | 'fut'; candle: CandleOut }
}

export interface BiasFrame extends FrameBase {
  type: 'bias'
  payload: { bias: BiasOut; overlay: OverlayOut; gates: GateOut[] }
}

export interface ParametersFrame extends FrameBase {
  type: 'parameters'
  payload: ParametersOut & { effective_from_minute_ts: number }
}

/** an active signal's levels at the current price; mirrors `LiveLevelsOut` */
export interface LiveLevelsOut {
  ltp: number
  target: number
  stop: number
}

export type SignalStatus = 'active' | 'traded' | 'lapsed' | 'reversed'
/** index options are bought; a bullion future is bought or sold (spec §9a) */
export type SignalDirection = 'BUY_CE' | 'BUY_PE' | 'BUY_FUT' | 'SELL_FUT'

/** A signal without its evidence: today's list in `hello` (enhancement 46). */
export interface SignalBriefOut {
  id: string
  index: string
  minute_ts: number
  ts_fired: number
  direction: SignalDirection
  instrument_key: string
  trading_symbol: string
  strike: number
  expiry: string
  lot_size: number
  entry_price: number
  target_price: number
  stop_price: number
  /** pct of the entry; points: index points through delta (expiry day); atr: the stop sized
   * from the 1-minute ATR (E55), kept as points: index points with delta, a future's rupees */
  target_basis: 'pct' | 'points' | 'atr'
  target_points: number | null
  stop_points: number | null
  delta_used: number | null
  bias: number
  strength: number
  expires_at: number
  status: SignalStatus
  status_ts: number
  /** best ask when it fired, and the bid-ask spread then as % of the mid price */
  entry_ask: number | null
  spread_pct: number | null
  /** the rule that fired it */
  entry_mode: 'minute_close' | 'trigger'
  /** fired by the rule that is not live: scored for comparison, never tradable */
  shadow: boolean
  flow_score: number | null
  /** the config version in force when it fired; null for signals from before versions */
  config_version: number | null
  /** null for signals fired before outcomes were scored */
  outcome: OutcomeOut | null
  /** while active: the entry, target and stop at the current price; a paper trade takes these */
  live: LiveLevelsOut | null
  /** an active bullion signal: the contract and lots its trade opens (E28) */
  trade: SignalTradeOut | null
}

/** A signal with the evidence it fired on: the ones on offer, frames, REST. */
export interface SignalOut extends SignalBriefOut {
  /** the market view at the minute it fired, as the bias engine stored it */
  breakdown: {
    indicators?: IndicatorOut[]
    group_scores?: Record<string, number>
    group_weights?: Record<string, number>
    is_expiry_day?: boolean
  }
}

export type OutcomeResult = 'open' | 'target' | 'stop' | 'neither'

/** What the option did after the signal fired, traded or not. */
export interface OutcomeOut {
  result: OutcomeResult
  result_ts: number | null
  end_ts: number
  best_price: number
  best_ts: number
  /** over the signal's entry price */
  best_pct: number
  worst_price: number
  worst_ts: number
  worst_pct: number
  px_1m: number | null
  px_5m: number | null
  px_15m: number | null
  spot_pre_move: number | null
  spot_best_move: number | null
  /** share of the favourable spot move already over at firing: 0 early, 1 late */
  late_share: number | null
  final: boolean
}

export type GateReason =
  | 'below_threshold'
  | 'active_exists'
  | 'outside_hours'
  | 'feed_down'
  | 'no_price'
  | 'rearm'
  | 'no_setup'
  | 'flow_not_confirmed'
  | 'spread_wide'
  | 'disabled'
  | 'event_pause'

export interface GateOut {
  index: string
  minute_ts: number
  fired: boolean
  reason: GateReason | null
}

export interface SignalFrame extends FrameBase {
  type: 'signal'
  payload: { signal: SignalOut; gates: GateOut[] }
}

export type ExitReason = 'TARGET' | 'STOP' | 'SQUARE_OFF' | 'MANUAL'
export type FillQuality = 'live' | 'after_gap' | 'stale'

/** The paper bank that funds paper trades (spec §10.5). Mirrors api/paper.py BankOut. */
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
  /** opening balance plus realised */
  balance: number
  /** held by open trades */
  blocked: number
  /** balance minus blocked: what a new trade can draw on */
  available: number
  open_trades: number
  /** oldest first */
  ledger: BankLedgerEntryOut[]
}

export type StatementKind = 'OPEN' | 'DEPOSIT' | 'WITHDRAW' | 'BLOCK' | 'SETTLE'

/** one cash move in the paper bank and its figures after it (spec §10.5) */
export interface StatementRowOut {
  /** epoch ms: wall clock for a cash move, market time for a trade */
  ts: number
  kind: StatementKind
  /** change in what is blocked: + when a trade opens, − when it settles */
  held: number
  /** change in the balance: deposit +, withdrawal −, a settled trade's net ± */
  cash: number
  balance: number
  blocked: number
  available: number
  /** the trade, for BLOCK and SETTLE rows */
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
  /** round-trip cost for the whole trade */
  cost: number
  status: 'open' | 'closed'
  exit_price: number | null
  exit_ts: number | null
  exit_reason: ExitReason | null
  exit_fill_quality: FillQuality | null
  exit_price_age_ms: number | null
  gross: number | null
  net: number | null
  warning: 'bias_reversed' | null
  /** money held in the paper bank while open (E17) */
  blocked: number
  /** funded by the paper bank; false for trades from before it */
  banked: boolean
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
 * (a future). Mirrors api/trade_path.py UnderlyingOut. */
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

/** One trade and the signal it was taken from (`GET /api/paper-trades/{id}`, E19). */
export interface PaperTradeDetailOut {
  trade: PaperTradeOut
  /** null when opened by hand, or if the signal row is missing */
  signal: SignalOut | null
  /** oldest first; empty for trades from before E23 */
  levels: LevelChangeOut[]
  /** every hint, oldest first (E64) */
  hints: HintChangeOut[]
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
  ltp: number | null
  ltp_ts: number | null
  /** the signal rule's target and stop at the current price */
  target: number | null
  stop: number | null
  cost: number | null
  /** what the paper bank would hold */
  blocked: number | null
  /** free money in the paper bank */
  available: number | null
  /** why an open would be refused now */
  refusal: string | null
}

/** Which contract a ticket is for: an index option (with strike) or a metal's future. */
/** What a bullion signal's paper trade opens now: the full future or its mini (E28). */
export interface SignalTradeOut {
  contract: string
  trading_symbol: string
  lots: number
  qty: number
}

export interface TicketTarget {
  index: string
  direction: SignalDirection
  strike: number | null
  /** the contract to trade; since E29 each contract is its own market, so this is the index
   * or left out */
  contract?: string
  /** lots typed on the ticket; left out, the contract's default (E28) */
  lots?: number
}

/** every second while signals wait: their live levels */
export interface SignalLiveFrame extends FrameBase {
  type: 'signal_live'
  payload: { signals: SignalOut[] }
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

/** Rows up to the chosen date that another market still needs. */
export interface KeptOut {
  market: string
  rows: number
}

/** One of the app's tick stores: a market's share of a tick table (spec §10.4). */
export interface StoreUsageOut {
  id: string
  label: string
  market: string
  rows: number
  days: number
  oldest: string | null
  newest: string | null
  /** what pruning this store up to the date deletes; 0 when it is not ticked */
  prune_rows: number
  prune_days: number
  prune_bytes_estimate: number
  /** rows it would keep, and for whom: a shared row goes when its last owner lets go */
  kept: KeptOut[]
}

export interface UsageOut {
  /** the whole database file, which every table shares */
  db_bytes: number
  /** the app's stores together, a row two stores share counted once */
  tick_rows: number
  tick_days: number
  oldest: string | null
  newest: string | null
  prune_rows: number
  prune_days: number
  prune_bytes_estimate: number
  stores: StoreUsageOut[]
}

export interface PruneOut {
  until_date: string
  stores: string[]
  rows_deleted: number
  bytes_freed: number
  /** the instrument files no tick needed any more */
  files_removed: string[]
}

/** A level of the app's log, lowest first (E60). */
export type LogLevel = 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL'

/** One line of the app's log file. */
export interface LogEntryOut {
  /** epoch ms, wall clock */
  t: number
  level: LogLevel
  /** the module that logged it, as `tradedisha.market.session` */
  logger: string
  msg: string
  /** the traceback, when it logged one */
  exc: string | null
  /** the app that wrote it (full, nse, bullion) */
  app: string
  /** the package that wrote it (`tradedisha.<pkg>`), else the library (`httpx`, `uvicorn`) */
  pkg: string
}

/** `GET /api/logs`: the newest entries that match, newest first. */
export interface LogsOut {
  /** this app's current log file on the server, `tradedisha-<app>.log` */
  path: string
  entries: LogEntryOut[]
  /** older entries also match: narrow the search to see them */
  more: boolean
}

/** How a feed gap ended: the ticks came back, the market closed, or the app stopped. */
export type GapEnd = 'feed_back' | 'market_closed' | 'app_stopped'

/** `GET /api/logs/feed-events`: a `feed_events` row as the Logs drawer shows it. A gap's
 * start and end are one row of kind `gap`. */
export interface FeedEventOut {
  t: number
  /** `gap`, or the stored kind: `feed_gap`, `logout`, `session_start`, `recentre` … */
  kind: string
  /** what the kind's package calls it ("NSE feed silent" on a gap); an undeclared kind as is */
  label: string
  detail: string
  /** the package that wrote it: `core`, `nse`, `bullion`, `upstox` … */
  source: string
  /** the app that wrote it; null on events from before the split */
  app: string | null
  /** the market whose feed went silent (`NSE`, `MCX`), on a gap and a late-seen silence */
  market: string | null
  /** a gap's last tick */
  from_ms: number | null
  duration_ms: number | null
  /** null on a gap still going on */
  ended: GapEnd | null
  /** the gap was noted long after its last tick: the app was not running (asleep) */
  asleep: boolean
  problem: boolean
}

/** Day statistics for the index details view. A null means the feed has no source for it. */
export interface IndexStatsOut {
  index: string
  day_open: number | null
  day_high: number | null
  day_low: number | null
  /** 0 at the day's low, 1 at the day's high */
  range_pos: number | null
  prev_close: number | null
  change: number | null
  change_pct: number | null
  high_52w: number | null
  low_52w: number | null
  /** futures price minus spot */
  fut_premium: number | null
  vix: number | null
  vix_change_pct: number | null
  updated_ts: number | null
  /** sector indices shown on the panel, in config order (E11); display only */
  sectors: SectorOut[]
  /** the top bar's tickers (E70): the future's own day, and each price five minutes ago */
  fut_day_high: number | null
  fut_day_low: number | null
  fut_change_pct: number | null
  spot_ago_5m: number | null
  fut_ago_5m: number | null
}

/** A sector index beside the index it helps explain (E11). */
export interface SectorOut {
  /** Upstox NSE_INDEX name: "Nifty Fin Service" */
  name: string
  /** shown: "Fin Service" */
  label: string
  ltp: number | null
  prev_close: number | null
  /** points */
  change: number | null
  change_pct: number | null
}

export interface StatsFrame extends FrameBase {
  type: 'stats'
  payload: IndexStatsOut
}

/**
 * One metal on the BULLION tab: its MCX near-month future (spec §6.6). Display only.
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
  /** the price five minutes ago, for the top bar's fast move (E70) */
  ago_5m: number | null
}

export interface BullionOut {
  /** empty without the live Upstox feed */
  metals: BullionMetalOut[]
  /** kilograms of silver one kilogram of gold buys */
  ratio: number | null
}

export interface BullionCandlesOut {
  metal: string
  candles: CandleOut[]
  /** only `vwap` is set */
  overlays: OverlayOut[]
  /** today's bias per minute, for the 1-minute chart's hover (E63) */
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

/** One story from Upstox's news API (spec §6.7), merged across the stocks it names. */
export interface HeadlineOut {
  heading: string
  summary: string | null
  link: string | null
  /** epoch ms */
  published_ts: number
  /** every listed stock the story was attached to */
  symbols: string[]
}

export type NewsStatus = 'needs_login' | 'loading' | 'ok' | 'error'

/** The Headlines panel: in `hello` and the `news` frame. Items are newest first. */
export interface NewsOut {
  status: NewsStatus
  error: string | null
  /** epoch ms of the last successful fetch */
  fetched_at: number | null
  items: HeadlineOut[]
  /** each listed stock's indices ('NIFTY'), for the colour of its chip */
  stock_indices: Record<string, string[]>
}

/** Sent when a paper trade opens, closes or changes, and when the parameters change. */
export interface BankFrame extends FrameBase {
  type: 'bank'
  payload: BankOut
}

export interface NewsFrame extends FrameBase {
  type: 'news'
  payload: NewsOut
}

/**
 * One broker tick as its provider decoded it (enhancement 56), for the Data drawer's Broker
 * ticks tab. Mirrors `api/schemas.py:RawTickOut`; a null means the feed did not send it.
 */
export interface RawTickOut {
  key: string
  /** trading symbol, or the key when there is none */
  name: string
  /** the index (spot, future and its options), MCX, Macro, cTrader or Other */
  group: string
  /** exchange time */
  ts: number
  /** when the backend received it (wall clock) */
  t_in: number
  ltp: number
  ltq: number | null
  volume: number | null
  oi: number | null
  bid: number | null
  ask: number | null
  bid_qty: number | null
  ask_qty: number | null
  bid_qty5: number | null
  ask_qty5: number | null
  tbq: number | null
  tsq: number | null
  atp: number | null
  iv: number | null
  delta: number | null
  close_prev: number | null
  day_open: number | null
  day_high: number | null
  day_low: number | null
}

export interface RawTicksPayload {
  provider: string
  /** ticks a second over every instrument, filtered or not */
  rate: number
  /** matched ticks left out of this batch (more than the server sends at once) */
  skipped: number
  /** newest first */
  ticks: RawTickOut[]
}

/** The frames of `/ws/next-chain/{index}`, the next expiry's chain (E68, spec §12.4).
 * `retry`: the session is still starting, so the page tries again; otherwise final. */
export type NextChainFrame =
  | { type: 'chain'; payload: ChainOut; t_out: number }
  | { type: 'unavailable'; reason: string; retry: boolean }

/** The frames of `/ws/raw`, the Data drawer's own socket (spec §12.3). */
export type RawFrame =
  | {
      type: 'raw_hello'
      t_out: number
      t_mkt: number
      payload: RawTicksPayload & { groups: string[] }
    }
  | { type: 'raw_ticks'; t_out: number; t_mkt: number; payload: RawTicksPayload }
  | { type: 'pong'; t_out: number; t_mkt: number; payload: null }
