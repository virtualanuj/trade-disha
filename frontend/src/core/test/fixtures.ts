/**
 * Typed API objects for tests. Each builder returns a whole object, every field set, so a
 * component reading a field the test does not care about gets the API's `null`, never
 * `undefined` from a partial cast. A test overrides only what it is about.
 */
import type {
  AppInfoOut,
  BackupFailedOut,
  BiasOut,
  CandleOut,
  DisclaimerOut,
  HeadlineOut,
  HealthResponse,
  HelloPayload,
  LiveLevelsOut,
  NewsOut,
  OpsAlertOut,
  OutcomeOut,
  OverlayOut,
  QuoteOut,
  SignalOut,
  UpdatesOut,
} from '../api/types'

/** 14/11/2023 22:13:20 UTC: the moment the fixtures are set around. */
export const T0 = 1_700_000_000_000
const MIN = 60_000

/** An active NIFTY 25000 call signal at 150, fired a minute after `T0`. */
export function makeSignal(over: Partial<SignalOut> = {}): SignalOut {
  return {
    id: 's1',
    index: 'NIFTY',
    minute_ts: T0,
    ts_fired: T0 + MIN,
    direction: 'BUY_CE',
    instrument_key: 'NSE_FO|X',
    trading_symbol: 'NIFTY17NOV2625000CE',
    strike: 25000,
    expiry: '2026-11-17',
    lot_size: 75,
    entry_price: 150,
    target_price: 195,
    stop_price: 127.5,
    target_basis: 'pct',
    target_points: null,
    stop_points: null,
    delta_used: null,
    bias: 0.62,
    strength: 62,
    breakdown: {},
    expires_at: T0 + 6 * MIN,
    status: 'active',
    status_ts: T0 + MIN,
    entry_ask: null,
    spread_pct: null,
    entry_mode: 'minute_close',
    shadow: false,
    flow_score: null,
    config_version: null,
    gamma_used: null,
    decay_used: null,
    above_ceiling: false,
    outcome: null,
    live: null,
    trade: null,
    ...over,
  }
}

/** A waiting option signal's levels at a price of 160, before the feed has sent its greeks. */
export function makeLiveLevels(over: Partial<LiveLevelsOut> = {}): LiveLevelsOut {
  return { ltp: 160, target: 208, stop: 136, delta: null, theta: null, ...over }
}

/** A signal's outcome still being watched: no move yet from `entry` at `fired`. */
export function makeOutcome(
  fired: number,
  entry: number,
  over: Partial<OutcomeOut> = {},
): OutcomeOut {
  return {
    result: 'open',
    result_ts: null,
    end_ts: fired + 30 * MIN,
    best_price: entry,
    best_ts: fired,
    best_pct: 0,
    worst_price: entry,
    worst_ts: fired,
    worst_pct: 0,
    px_1m: null,
    px_5m: null,
    px_15m: null,
    spot_pre_move: null,
    spot_best_move: null,
    late_share: null,
    final: false,
    ...over,
  }
}

/** A rates-strip price with no day range or 5-minute history (as SENSEX has). */
export function makeQuote(over: Partial<QuoteOut> = {}): QuoteOut {
  return {
    name: 'SENSEX',
    ltp: 80911.05,
    prev_close: 80605.95,
    change: 305.1,
    change_pct: 0.38,
    updated_ts: T0,
    day_high: null,
    day_low: null,
    ago_5m: null,
    ...over,
  }
}

/** A traded 1-minute candle at `t`, flat at 1 unless overridden, with no side volume. */
export function makeCandle(over: Partial<CandleOut> = {}): CandleOut {
  return { t: T0, o: 1, h: 1, l: 1, c: 1, v: 0, synthetic: false, bv: null, sv: null, ...over }
}

/** The chart's lines at the candle `t`, all still warming up. */
export function makeOverlay(over: Partial<OverlayOut> = {}): OverlayOut {
  return {
    t: T0,
    ema_fast: null,
    ema_slow: null,
    vwap: null,
    supertrend: null,
    supertrend_dir: 0,
    ...over,
  }
}

/** NIFTY's bias at `T0`: bullish at 62, its three groups scored, no indicator listed. */
export function makeBias(over: Partial<BiasOut> = {}): BiasOut {
  return {
    index: 'NIFTY',
    minute_ts: T0,
    bias: 0.62,
    label: 'Bullish',
    strength: 62,
    is_expiry_day: false,
    group_scores: { trend: 1, oi: 0.2, premium: 0.5 },
    group_weights: { trend: 0.4, oi: 0.35, premium: 0.25 },
    indicators: [],
    ...over,
  }
}

/** A headline about SBIN, published at `T0`. */
export function makeHeadline(over: Partial<HeadlineOut> = {}): HeadlineOut {
  return {
    heading: 'H',
    summary: null,
    link: 'https://upstox.com/news/1',
    published_ts: T0,
    symbols: ['SBIN'],
    ...over,
  }
}

/** The headlines as fetched at `T0`, all well; SBIN is a NIFTY stock. */
export function makeNews(items: HeadlineOut[] = [], over: Partial<NewsOut> = {}): NewsOut {
  return {
    status: 'ok',
    error: null,
    fetched_at: T0,
    items,
    stock_indices: { SBIN: ['NIFTY'] },
    ...over,
  }
}

/** A full disk that kept one day's ticks in the database: failed at 08:05, 28/12/2026. */
export function makeAlert(over: Partial<OpsAlertOut> = {}): OpsAlertOut {
  const at = Date.UTC(2026, 11, 28, 2, 35)
  return {
    level: 'alert',
    reason: 'disk_full',
    failed: [{ day: '2026-12-26', table: 'ticks', error: 'OSError: No space left on device' }],
    folder: '/home/data/live.days',
    free_bytes: 1_048_576,
    at_ms: at,
    retry_ms: at + 30 * MIN,
    ...over,
  }
}

/** An hourly backup of the books that failed on a full disk, an hour after a good one. */
export function makeBackupFailed(over: Partial<BackupFailedOut> = {}): BackupFailedOut {
  const at = Date.UTC(2026, 11, 28, 2, 35)
  return {
    reason: 'disk_full',
    error: 'OperationalError: database or disk is full',
    folder: '/home/data/backups',
    free_bytes: 1_048_576,
    newest_ms: at - 60 * MIN,
    at_ms: at,
    retry_ms: at + 60 * MIN,
    ...over,
  }
}

/** The backend's health on the synthetic feed, all well, running the full app's markets. */
export function makeHealth(over: Partial<HealthResponse> = {}): HealthResponse {
  return {
    status: 'ok',
    app: 'full',
    version: '0.1.0',
    market_status: 'live',
    now_ms: T0,
    auth: 'not_required',
    login: 'daily',
    ctrader: 'not_configured',
    feed: {
      state: 'connected',
      last_tick_ts: T0,
      tick_age_ms: 100,
      reconnects: 0,
      subscribed: 44,
      provider: 'synthetic',
      limited: false,
    },
    connections: [],
    replay_day: null,
    feed_live: true,
    banner: null,
    alerts: [],
    backup_failed: null,
    move_done: null,
    serves_frontend: false,
    build: '',
    modules: ['nse', 'shares', 'bullion', 'macro', 'trade'],
    update: 'none',
    ...over,
  }
}

/** What a deployment says of the app's updates: one waits, one release ran before. */
export function makeUpdates(over: Partial<UpdatesOut> = {}): UpdatesOut {
  return {
    checked_ms: T0,
    error: null,
    running: {
      release: '20261228-112700-4c48c1e',
      commit: '4c48c1e',
      at_ms: T0,
      version: '2.1.1 + 5 commits',
    },
    available: [{ commit: 'abc1234', title: 'A new thing', author: 'Dev', at_ms: T0 }],
    target: 'abc1234def',
    ahead: 0,
    migrates: false,
    history: [
      {
        release: '20261228-112700-4c48c1e',
        commit: '4c48c1e',
        at_ms: T0,
        titles: ['Quick releases'],
      },
    ],
    changelog: [{ name: 'Unreleased', date: null, text: '### Added\n\n- An App pane.' }],
    action: null,
    rollback: { release: '20261228-103208-42807a8', commit: '42807a8' },
    ...over,
  }
}

/** Admin → App's answer: the full app, with an update waiting. */
export function makeAppInfo(over: Partial<AppInfoOut> = {}): AppInfoOut {
  return {
    app: 'full',
    markets: ['nse', 'shares', 'bullion', 'macro'],
    features: ['trade'],
    connectors: ['upstox', 'ctrader', 'coinbase'],
    version: '0.1.0',
    build: '4c48c1e-2026-12-28T05:57:48Z',
    open_markets: [],
    updates: makeUpdates(),
    pending: null,
    upgrade_refusal: null,
    rollback_refusal: null,
    ...over,
  }
}

/** The day's disclaimer, accepted: the page is open. */
export function makeDisclaimer(over: Partial<DisclaimerOut> = {}): DisclaimerOut {
  return {
    day: '2026-12-25',
    title: 'Disclaimer',
    intro: 'The author is not a registered adviser.',
    points: [
      { title: 'Not investment advice', text: 'It recommends nothing.' },
      { title: 'No liability', text: 'The author is not liable for any loss.' },
    ],
    accepted: true,
    ...over,
  }
}

/**
 * A `hello` with nothing in it but core's keys; a test adds the markets' keys it is about
 * (NSE's `instruments`, bullion's `bullion`, …), as a backend with those markets sends them.
 */
export function makeHello(
  over: Partial<HelloPayload> & Record<string, unknown> = {},
): HelloPayload {
  return {
    health: makeHealth(),
    disclaimer: makeDisclaimer(),
    bias: [],
    parameters: { version: 1, tag: 'seed', created_ts: T0, params: {}, sections: [] },
    signals_active: [],
    signals_today: [],
    gates: [],
    news: makeNews([], { fetched_at: null, stock_indices: {} }),
    quotes: [],
    ...over,
  }
}
