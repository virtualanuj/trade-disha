/** The session a share is in (spec §30.5): mirrors `core:engine/share_sessions.py:Phase`. */
export type SharePhase =
  | 'overnight'
  | 'opening'
  | 'opening_limits'
  | 'opening_match'
  | 'open'
  | 'closing_pause'
  | 'closing'
  | 'closing_limits'
  | 'closing_match'
  | 'closed'
  | 'post_close'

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

/** A connection a role is bound to (`core:connections/hub.py`); `state` is `idle` while none
 * is open. */
export interface ConnectionHealth {
  name: string
  roles: string[]
  state: 'connecting' | 'connected' | 'disconnected' | 'idle'
  auth: AuthState | SpotLogin
  subscribed: number
  reconnects: number
  limited: boolean
}

export type MarketStatus = 'pre_open' | 'live' | 'closed' | 'holiday'
/** how the feed's login is kept: each day in the browser, or a token that lasts */
export type LoginKind = 'daily' | 'token'

export type AuthState = 'missing' | 'valid' | 'expired' | 'not_required'

export type BannerCode =
  | 'login_missing'
  | 'login_expired'
  | 'token_missing'
  | 'token_expired'
  | 'feed_not_started'
  | 'feed_gap'
  | 'no_instruments'
  | 'market_closed'
  | 'holiday'
  | 'pre_open'

export interface BannerOut {
  code: BannerCode
  level: 'info' | 'error'
  since_ms: number | null
}

export type CtraderState = 'not_configured' | 'missing' | 'valid' | 'expired'
/** the health's: also refused, by cTrader, while its token still has time left */
export type SpotLogin = CtraderState | 'refused'

/** why earlier days' market data was not moved (`core:store/move.py:Reason`) */
export type MoveReason = 'disk_full' | 'not_writable' | 'memory' | 'mismatch' | 'stopped' | 'other'

/** one day of one table still in the database; both null when the whole move failed */
export interface NotMovedOut {
  /** ISO */
  day: string | null
  table: string | null
  error: string
}

/** one thing for the admin to do, or (`info`) only to know (`OpsAlertOut`): the Ops pane */
export interface OpsAlertOut {
  level: 'alert' | 'info'
  reason: MoveReason
  failed: NotMovedOut[]
  /** where the day files go */
  folder: string
  /** on the folder's disk when the move ended */
  free_bytes: number | null
  at_ms: number
  /** tried again within a few minutes of this */
  retry_ms: number
}

/** why the books were not backed up (`core:ops_alerts.py:BackupReason`) */
export type BackupReason = 'disk_full' | 'not_writable' | 'damaged' | 'one_file' | 'other'

/** the books' last backup failed (`BackupFailedOut`): for the admin to see to, in the Ops pane */
export interface BackupFailedOut {
  reason: BackupReason
  error: string
  /** where the backups go */
  folder: string
  /** on the folder's disk after the failure; null: it could not be read */
  free_bytes: number | null
  /** when the newest backup in the folder was made; null: there is none */
  newest_ms: number | null
  at_ms: number
  retry_ms: number
}

/** one day of one table now in its day file */
export interface MovedOut {
  /** ISO */
  day: string
  table: string
  rows: number
}

/** the last move of earlier days that went well, and what it moved */
export interface MoveDoneOut {
  at_ms: number
  moved: MovedOut[]
}

export interface HealthResponse {
  status: string
  /** the app the server runs (`full`, `nse`, `nse,shares`): a page for another says so */
  app: string
  version: string
  market_status: MarketStatus
  now_ms: number
  auth: AuthState
  /** on `token` there is no Login or Logout: the token is kept in Admin */
  login: LoginKind
  /** cTrader's credentials for spot gold and silver */
  ctrader: SpotLogin
  feed: FeedHealth
  /** the session's bound connections; empty before it starts */
  connections: ConnectionHealth[]
  replay_day: string | null
  /** connected and a tick arrived within the last few seconds */
  feed_live: boolean
  /** why the screen is not live; null when all is well */
  banner: BannerOut | null
  serves_frontend: boolean
  /** the bundle's build; empty when run from source. A page of another build reloads itself */
  build: string
  /** the app's markets in its order (`nse`, `shares`, `bullion`, `macro`); the first sets the status */
  modules: string[]
  /** what the admin has to see to; empty when all is well */
  alerts: OpsAlertOut[]
  /** null: the last backup of the books was good, or none is due */
  backup_failed: BackupFailedOut | null
  /** null: nothing moved since the app started */
  move_done: MoveDoneOut | null
  /** the app's updates (spec §2.6): `none` where no deployment tells of them */
  update: UpdateState
}

export type UpdateState = 'none' | 'available' | 'upgrading' | 'failed'

/** one commit of an update that is waiting */
export interface CommitOut {
  commit: string
  title: string
  author: string
  at_ms: number
}

/** the release that runs; `version` is the last release's name and the commits past it */
export interface RunningOut {
  release: string
  commit: string
  at_ms: number
  version: string
}

/** an update that went live, and the titles of the commits it brought */
export interface UpdateOut {
  release: string
  commit: string
  at_ms: number
  titles: string[]
}

/** a section of the changelog: Unreleased, or a release with its date (ISO) */
export interface ChangelogSectionOut {
  name: string
  date: string | null
  text: string
}

/** the last upgrade or rollback asked for from the page: `running`, or `failed` and why */
export interface UpdateActionOut {
  kind: string
  state: string
  at_ms: number
  message: string
}

export interface RollbackToOut {
  release: string
  commit: string
}

/** a request left and not yet taken up */
export interface UpdateRequestOut {
  kind: string
  at_ms: number
}

/** what the app's deployment says of its updates */
export interface UpdatesOut {
  checked_ms: number
  error: string | null
  running: RunningOut | null
  available: CommitOut[]
  /** the commit an upgrade installs; null when none may be */
  target: string | null
  /** commits that run and the source lacks: no upgrade is offered */
  ahead: number
  /** the update changes the database and cannot be rolled back */
  migrates: boolean
  history: UpdateOut[]
  changelog: ChangelogSectionOut[]
  action: UpdateActionOut | null
  rollback: RollbackToOut | null
}

/** Admin → App: which app this is, its build and its updates (null where nothing tells of them) */
export interface AppInfoOut {
  app: string
  markets: string[]
  features: string[]
  connectors: string[]
  version: string
  build: string
  /** the markets a restart would leave a gap in */
  open_markets: string[]
  updates: UpdatesOut | null
  pending: UpdateRequestOut | null
  /** why the button cannot be pressed now; null when it can */
  upgrade_refusal: string | null
  rollback_refusal: string | null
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
  shares: MarketLatencyIn
  mcx: MarketLatencyIn
  spot: MarketLatencyIn
}

export interface MetricsResponse {
  last_1m: HopOut[]
  last_15m: HopOut[]
}

export interface FrameBase {
  ts: number
  t_src: number | null
  t_in: number | null
  t_out: number
  /** the market clock when sent (in replay, the recorded day's); `ts` is the wall clock */
  t_mkt: number
  /** on a `share`, `bullion` or `quotes` frame a share's, MCX's or cTrader spot's tick set
   * off: time it for that market; absent elsewhere */
  lat?: 'shares' | 'mcx' | 'spot'
}

/**
 * The `hello` snapshot: core's keys. Each market adds its own, read by its module
 * (`HelloPayload & NseHello`, `& BullionHello`); an app without that market sends none.
 */
export interface HelloPayload {
  health: HealthResponse
  disclaimer: DisclaimerOut
  bias: BiasOut[]
  parameters: ParametersOut
  signals_active: SignalOut[]
  /** without evidence: only the signal card reads it, from `signals_active` */
  signals_today: SignalBriefOut[]
  gates: GateOut[]
  news: NewsOut
  quotes: QuoteOut[]
}

/** One point of the disclaimer: its title, and what it means. */
export interface DisclaimerPointOut {
  title: string
  text: string
}

/** The day's disclaimer (spec §9.5); until it is accepted the server changes nothing. */
export interface DisclaimerOut {
  /** ISO, the IST date */
  day: string
  title: string
  /** said first, above the points */
  intro: string
  points: DisclaimerPointOut[]
  accepted: boolean
}

/** Whether people sign in here (spec §9.6), and whose browser this is. */
export interface SessionOut {
  sign_in: boolean
  name: string | null
}

export interface DisclaimerFrame extends FrameBase {
  type: 'disclaimer'
  payload: DisclaimerOut
}

export interface HelloFrame extends FrameBase {
  type: 'hello'
  payload: HelloPayload
}

/** A market-wide rate on the rates strip that no other view carries: SENSEX. */
export interface QuoteOut {
  name: string
  ltp: number | null
  prev_close: number | null
  change: number | null
  change_pct: number | null
  updated_ts: number | null
  /** spot only: the spot day's range (18:00 to 17:00 New York), the price 5 min ago */
  day_high: number | null
  day_low: number | null
  ago_5m: number | null
}

export interface QuotesFrame extends FrameBase {
  type: 'quotes'
  payload: QuoteOut[]
}

export interface HealthFrame extends FrameBase {
  type: 'health'
  payload: HealthResponse
}

export interface PongFrame extends FrameBase {
  type: 'pong'
  payload: null
}

/** Core's frames. A market's are its module's (`nseTypes.ts`, `bullionTypes.ts`). */
export type Frame =
  | HelloFrame
  | DisclaimerFrame
  | QuotesFrame
  | HealthFrame
  | PongFrame
  | BiasFrame
  | ParametersFrame
  | SignalFrame
  | SignalLiveFrame
  | ChartBarFrame
  | ChartFormingFrame
  | NewsFrame

/** Any frame as it comes off the socket, before its owner (core or a module) reads it. */
export interface WireFrame extends FrameBase {
  type: string
  payload: unknown
}

export interface CandleOut {
  t: number
  o: number
  h: number
  l: number
  c: number
  v: number
  synthetic: boolean
  /** buyer- and seller-initiated volume; null with no side information (an index, a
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

/** The chart's intervals; the bias and signals stay on 1-minute closes. */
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

/** a bar still open: drawn as the chart's last bar until its close arrives */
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

/** A market's bias at one minute close, without the evidence. Mirrors api BiasPoint. */
export interface BiasPoint {
  /** the minute's start, epoch ms */
  t: number
  bias: number
  label: 'Bullish' | 'Neutral' | 'Bearish'
  strength: number
}

/** Where an evidence row's data comes from; absent from biases stored before it. */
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
  /** 'macro': the other markets (USD/INR, crude, gold, the world price; spec §15.2), and
   * NIFTY's GIFT Nifty gap; 'flow', bullion only: net traded volume and the order book's
   * lean (spec §24) */
  group: 'trend' | 'oi' | 'premium' | 'flow' | 'macro' | 'options'
  score: number
  note: string
  /** 'info': shown with the evidence, never weighted (silver) */
  quality: 'ok' | 'warming' | 'partial' | 'info'
  value: Record<string, number>
  weight: number
  contribution: number
  /** false: switched off in Config (`factors`), so weight 0; true in older rows */
  enabled: boolean
  /** where its data comes from; missing or null in older rows */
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

/** A parameter section: its stored name ("nse") and its name on the screens ("NIFTY").
 * `shared`: no market's (core's, the trades'), so a revert restores it only when asked. */
export interface ParamSectionRef {
  name: string
  label: string
  shared: boolean
}

/** The config in force: a numbered, tagged version of the tunable parameters. */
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
  /** where it is explained: "signal.md §7.2" */
  doc: string
  /** may be left empty (sent as null): then `when_empty` applies */
  optional: boolean
  /** what applies while it is empty, as shown ("08:00", the .env's); null if not said */
  when_empty: string | null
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
  /** the option's, from the feed; null on a future and until sent */
  delta: number | null
  /** what a calendar day costs one unit of the option, in ₹: negative */
  theta: number | null
}

export type SignalStatus = 'active' | 'traded' | 'lapsed' | 'reversed'
/** index options are bought; a bullion future is bought or sold (spec §25) */
export type SignalDirection = 'BUY_CE' | 'BUY_PE' | 'BUY_FUT' | 'SELL_FUT'

/** A signal without its evidence: today's list in `hello`. */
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
   * from the 1-minute ATR, kept as points: index points with delta, a future's rupees */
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
  /** what target and stop counted beside delta: gamma, and ₹ of time decay a unit; null when
   * they came from delta alone, a percentage or a future's ATR */
  gamma_used: number | null
  decay_used: number | null
  /** fired with the bias above the entry ceiling: a shadow signal too, scored, never tradable */
  above_ceiling: boolean
  /** null for signals fired before outcomes were scored */
  outcome: OutcomeOut | null
  /** while active: the entry, target and stop at the current price; a paper trade takes these */
  live: LiveLevelsOut | null
  /** an active bullion signal: the contract and lots its trade opens */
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
  | 'above_ceiling'
  | 'active_exists'
  | 'outside_hours'
  | 'expired'
  | 'feed_down'
  | 'no_price'
  | 'rearm'
  | 'no_setup'
  | 'flow_not_confirmed'
  | 'spread_wide'
  | 'decay_fast'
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

/** What a bullion signal's paper trade opens now: the full future or its mini. */
export interface SignalTradeOut {
  contract: string
  trading_symbol: string
  lots: number
  qty: number
}

/** Which contract a ticket is for: an index option (with strike) or a metal's future. A
 * market asks for one; the app's trading module shows it (`lib/useTicket.ts`). */
export interface TicketTarget {
  index: string
  direction: SignalDirection
  strike: number | null
  /** the contract to trade; each contract is its own market, so this is the index or left
   * out */
  contract?: string
  /** lots typed on the ticket; left out, the contract's default */
  lots?: number
}

/** every second while signals wait: their live levels */
export interface SignalLiveFrame extends FrameBase {
  type: 'signal_live'
  payload: { signals: SignalOut[] }
}

/** Rows up to the chosen date that another market still needs. */
export interface KeptOut {
  market: string
  rows: number
}

/** One of the app's tick stores: a market's share of a tick table (spec §8.2). */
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

/** one kind of the owner's data on disk (`core:store/disk_use.py`) */
export interface DataDiskOut {
  /** `database`: `books` and `recorded` in one file, not divided yet */
  id: 'database' | 'books' | 'recorded' | 'day_files' | 'backups'
  bytes: number
}

/** one kind of the app's own files: `program` is what it runs from */
export interface AppDiskOut {
  id: 'program' | 'broker_files' | 'logs'
  bytes: number
}

/** a file or folder in the data folder that is not the app's */
export interface OtherDiskOut {
  /** null: the smallest ones together, `items` of them */
  name: string | null
  bytes: number
  items: number
}

/** what is on disk: the owner's data, the app's files and the others add up to the total */
export interface DiskOut {
  folder: string
  total_bytes: number
  data_bytes: number
  app_bytes: number
  other_bytes: number
  /** on the folder's disk */
  free_bytes: number | null
  data: DataDiskOut[]
  app: AppDiskOut[]
  /** the largest first */
  other: OtherDiskOut[]
}

export interface UsageOut {
  /** what the recorded tables take in the database */
  db_bytes: number
  /** the earlier days' ticks and bias minutes, moved out of it into day files */
  day_files_bytes: number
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

/** A level of the app's log, lowest first. */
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

/** One story from Upstox's news API (spec §11), merged across the stocks it names. */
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

export interface NewsFrame extends FrameBase {
  type: 'news'
  payload: NewsOut
}

/**
 * One broker tick as its provider decoded it, for the Live Feeds drawer's Broker
 * ticks tab. Mirrors `api/schemas.py:RawTickOut`; a null means the feed did not send it.
 */
export interface RawTickOut {
  key: string
  /** trading symbol, or the key when there is none */
  name: string
  /** the index (spot, future and its options), Shares, MCX, Macro, cTrader or Other */
  group: string
  /** the connection it came on: a connector's name, or synthetic or replay */
  source: string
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
  gamma: number | null
  theta: number | null
  vega: number | null
  rho: number | null
  close_prev: number | null
  day_open: number | null
  day_high: number | null
  day_low: number | null
  /** a share's book, best level first: bid, its quantity, ask, its quantity */
  depth: [number, number, number, number][] | null
  /** a share's auction while one is on: the price it would trade at, and how many */
  iep: number | null
  ieq: number | null
  /** what its price limits are reckoned from */
  ref_price: number | null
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

/** The frames of `/ws/raw`, the Live Feeds drawer's own socket (spec §9.3). */
export type RawFrame =
  | {
      type: 'raw_hello'
      t_out: number
      t_mkt: number
      payload: RawTicksPayload & { groups: string[] }
    }
  | { type: 'raw_ticks'; t_out: number; t_mkt: number; payload: RawTicksPayload }
  | { type: 'pong'; t_out: number; t_mkt: number; payload: null }
