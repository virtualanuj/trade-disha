import type {
  BankStatementOut,
  ChartInterval,
  ClientLatencyIn,
  ChartOut,
  ConfigVersionDetail,
  ConfigVersionOut,
  FeedEventOut,
  HealthResponse,
  LogLevel,
  LogsOut,
  MetricsResponse,
  PaperTradeDetailOut,
  TradePathOut,
  PaperTradeOut,
  ParameterField,
  ParametersOut,
  ParamValues,
  PruneOut,
  StatementKind,
  TicketOut,
  TicketTarget,
  UsageOut,
  CtraderCredentialsIn,
  CtraderStatusOut,
} from './types'

/** a GET's JSON body; a non-2xx answer throws an Error naming the path and status */
async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, signal ? { signal } : undefined)
  if (!res.ok) {
    throw new Error(`${path} ${String(res.status)}`)
  }
  return (await res.json()) as T
}

/** feed, login and market status: what the `hello` frame's `health` carries */
export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return getJson<HealthResponse>('/api/health', signal)
}

/** the backend's latency per hop (p50, p95, p99) over the last minute and the last 15 */
export function fetchMetrics(signal?: AbortSignal): Promise<MetricsResponse> {
  return getJson<MetricsResponse>('/api/metrics', signal)
}

/** the page's minute of latency samples (`lib/latency.ts`); `keepalive` lets it outlive the
 * page, and the answer is not checked */
export async function postClientLatency(body: ClientLatencyIn): Promise<void> {
  await fetch('/api/metrics/client', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
    keepalive: true,
  })
}

export interface ConfigError {
  /** a field path, a group ("weights"), "tag", or a marker such as "<params>" */
  field: string
  message: string
}

/** The server refused a config change; nothing was saved. */
export class ConfigRejected extends Error {
  constructor(public readonly errors: ConfigError[]) {
    super('config invalid')
  }
}

/**
 * A config change: the version now in force, or `ConfigRejected` on a 422 with each field's
 * reason (the app's `{field, message}` or FastAPI's own `{loc, msg}`).
 */
async function sendConfig(path: string, method: string, body: unknown): Promise<ParametersOut> {
  const res = await fetch(path, {
    method,
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (res.status === 422) {
    const detail = ((await res.json()) as { detail: unknown }).detail
    throw new ConfigRejected(
      Array.isArray(detail)
        ? detail.map((d: { field?: unknown; message?: unknown; loc?: unknown; msg?: unknown }) => ({
            field: typeof d.field === 'string' ? d.field : '<request>',
            message:
              typeof d.message === 'string' ? d.message : typeof d.msg === 'string' ? d.msg : '',
          }))
        : [{ field: '<request>', message: String(detail) }],
    )
  }
  if (!res.ok) {
    throw new Error(`${path} ${String(res.status)}`)
  }
  return (await res.json()) as ParametersOut
}

/** every editable parameter with its kind, bounds and help text: what the Config editor draws */
export function fetchParameterSchema(): Promise<ParameterField[]> {
  return getJson<ParameterField[]>('/api/parameters/schema')
}

/** Save edited values as a new config version; rejects with ConfigRejected if invalid. */
export function saveParameters(tag: string, params: ParamValues): Promise<ParametersOut> {
  return sendConfig('/api/parameters', 'PUT', { tag, params })
}

/** every saved config version, without its values (`getConfigVersion` has those) */
export function listConfigVersions(): Promise<ConfigVersionOut[]> {
  return getJson<ConfigVersionOut[]>('/api/parameters/versions')
}

const versionCache = new Map<number, Promise<ConfigVersionDetail>>()

/** One version with its values. A version never changes, so each is fetched once. */
export function getConfigVersion(version: number): Promise<ConfigVersionDetail> {
  let hit = versionCache.get(version)
  if (!hit) {
    hit = getJson<ConfigVersionDetail>(`/api/parameters/versions/${String(version)}`)
    versionCache.set(version, hit)
    hit.catch(() => versionCache.delete(version))
  }
  return hit
}

/**
 * Put an old version's values back in force, as a new version: this app's markets, and the
 * shared settings (hints, bank, news) only when `shared`.
 */
export function revertConfigVersion(
  version: number,
  tag?: string,
  shared = false,
): Promise<ParametersOut> {
  return sendConfig(`/api/parameters/versions/${String(version)}/revert`, 'POST', {
    ...(tag ? { tag } : {}),
    shared,
  })
}

/** The server refused; `message` is its reason, fit to show the trader. */
export class Refused extends Error {}

/** a mutation's JSON answer; a non-2xx throws `Refused`, with the server's `detail` if text */
async function postJson<T>(path: string, body?: unknown, method = 'POST'): Promise<T> {
  const res = await fetch(path, {
    method,
    ...(body === undefined
      ? {}
      : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
  })
  if (!res.ok) {
    let reason = `request failed (${String(res.status)})`
    try {
      const data = (await res.json()) as { detail?: unknown }
      if (typeof data.detail === 'string') reason = data.detail
    } catch {
      // keep the generic reason
    }
    throw new Refused(reason)
  }
  return (await res.json()) as T
}

/** End the Upstox login; the server revokes the token and the feed waits for a new login. */
export async function logout(): Promise<void> {
  await postJson<{ auth: string }>('/api/auth/logout')
}

/** a paper trade on a signal, filled at the server's price now, at `lots` when given (E73),
 * else the contract's default; a refusal (degraded mode, among others) throws `Refused` */
export function openPaperTrade(signalId: string, lots?: number): Promise<PaperTradeOut> {
  const body = lots === undefined ? { signal_id: signalId } : { signal_id: signalId, lots }
  return postJson<PaperTradeOut>('/api/paper-trades', body)
}

/** close an open trade by hand at the server's price now; refused in degraded mode */
export function closePaperTrade(tradeId: string): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>(`/api/paper-trades/${encodeURIComponent(tradeId)}/close`)
}

/** the ticket's query string; strike, contract and lots only when given */
function ticketQuery(t: TicketTarget): string {
  const q = new URLSearchParams({ index: t.index, direction: t.direction })
  if (t.strike !== null) q.set('strike', String(t.strike))
  if (t.contract) q.set('contract', t.contract)
  if (t.lots !== undefined) q.set('lots', String(t.lots))
  return q.toString()
}

/** The ticket for a trade opened by hand (E23); a refusal comes back in `refusal`. */
export async function fetchTicket(t: TicketTarget, signal?: AbortSignal): Promise<TicketOut> {
  const res = await fetch(`/api/paper-trades/ticket?${ticketQuery(t)}`, signal ? { signal } : {})
  if (!res.ok) {
    let reason = `request failed (${String(res.status)})`
    try {
      const data = (await res.json()) as { detail?: unknown }
      if (typeof data.detail === 'string') reason = data.detail
    } catch {
      // keep the generic reason
    }
    throw new Refused(reason)
  }
  return (await res.json()) as TicketOut
}

/** Open a trade by hand. A level left out is the signal rule's at the fill. */
export function openManualTrade(
  t: TicketTarget,
  levels: { quoted: number | null; target: number | null; stop: number | null },
): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>('/api/paper-trades/manual', {
    index: t.index,
    direction: t.direction,
    strike: t.strike,
    quoted: levels.quoted,
    target: levels.target,
    stop: levels.stop,
    contract: t.contract ?? null,
    lots: t.lots ?? null,
  })
}

/** Change an open trade's target and stop (E23). */
export function setTradeLevels(
  tradeId: string,
  target: number,
  stop: number,
): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>(
    `/api/paper-trades/${encodeURIComponent(tradeId)}/levels`,
    { target, stop },
    'PATCH',
  )
}

export interface JournalQuery {
  index?: string
  from?: string
  to?: string
  /** 'open' or 'closed'; both when left out */
  status?: 'open' | 'closed'
}

/** `?k=v` of the filters set; an empty or missing one is left out */
function query(q: JournalQuery | StatementQuery): string {
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(q)) {
    if (typeof v === 'string' && v) params.set(k, v)
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** a chart's bars at one interval (E27): price, volume and overlays; 404 for an unknown name */
export function fetchChart(
  name: string,
  interval: ChartInterval,
  signal?: AbortSignal,
): Promise<ChartOut> {
  const q = `?interval=${encodeURIComponent(interval)}`
  return getJson<ChartOut>(`/api/chart/${encodeURIComponent(name)}${q}`, signal)
}

/** the Trades page's rows, by index, ISO date range and status */
export function fetchPaperTrades(q: JournalQuery, signal?: AbortSignal): Promise<PaperTradeOut[]> {
  return getJson<PaperTradeOut[]>(`/api/paper-trades${query(q)}`, signal)
}

/** one trade with its signal (null when opened by hand) and every set of levels it has had */
export function fetchPaperTradeDetail(
  tradeId: string,
  signal?: AbortSignal,
): Promise<PaperTradeDetailOut> {
  return getJson<PaperTradeDetailOut>(`/api/paper-trades/${encodeURIComponent(tradeId)}`, signal)
}

/** a trade's chart (E74): its instrument's recorded price over the trade, and its underlying */
export function fetchTradePath(tradeId: string, signal?: AbortSignal): Promise<TradePathOut> {
  return getJson<TradePathOut>(`/api/paper-trades/${encodeURIComponent(tradeId)}/path`, signal)
}

export interface StatementQuery {
  index?: string
  from?: string
  to?: string
  kind?: StatementKind | ''
}

/** the Bank page's statement, by index, ISO date range and kind */
export function fetchBankStatement(
  q: StatementQuery,
  signal?: AbortSignal,
): Promise<BankStatementOut> {
  return getJson<BankStatementOut>(`/api/bank/statement${query(q)}`, signal)
}

/** each of the app's tick stores, and with `untilDate` (ISO) what pruning the chosen
 * `stores` (all of them by default) up to it would remove */
export function fetchUsage(
  untilDate?: string,
  signal?: AbortSignal,
  stores?: readonly string[],
): Promise<UsageOut> {
  const q = new URLSearchParams()
  if (untilDate) q.set('until_date', untilDate)
  for (const s of stores ?? []) q.append('stores', s)
  const qs = q.toString()
  return getJson<UsageOut>(`/api/data/usage${qs ? `?${qs}` : ''}`, signal)
}

/** deletes the chosen stores' raw ticks up to and including `untilDate` (ISO); a row
 * another market still needs stays; candles, signals and trades stay */
export function pruneTicks(untilDate: string, stores: readonly string[]): Promise<PruneOut> {
  return postJson<PruneOut>('/api/data/prune-ticks', { until_date: untilDate, stores })
}

export interface LogQuery {
  /** the lowest level shown */
  level: LogLevel
  /** text in the message, module or traceback; any case */
  q: string
  limit?: number
}

/** the app's log file, newest first (E60) */
export function fetchLogs(query: LogQuery, signal?: AbortSignal): Promise<LogsOut> {
  const p = new URLSearchParams({ level: query.level, limit: String(query.limit ?? 200) })
  if (query.q.trim()) p.set('q', query.q.trim())
  return getJson<LogsOut>(`/api/logs?${p.toString()}`, signal)
}

/** the feed's events, newest first, gaps paired; `problems` keeps gaps and logouts only */
export function fetchFeedEvents(problems: boolean, signal?: AbortSignal): Promise<FeedEventOut[]> {
  return getJson<FeedEventOut[]>(`/api/logs/feed-events?problems=${String(problems)}`, signal)
}

/** Switch one factor of an index's or metal's bias on or off: a new config version tagged
 * `Factor NIFTY.pcr: off`, from the next minute close (E16). */
export function setFactor(scope: string, name: string, enabled: boolean): Promise<ParametersOut> {
  return sendConfig(
    `/api/parameters/factors/${encodeURIComponent(scope)}/${encodeURIComponent(name)}`,
    'PUT',
    { enabled },
  )
}

/** Tools -> cTrader (E65): the credentials in force, masked, and the stream's state */
export function fetchCtrader(signal?: AbortSignal): Promise<CtraderStatusOut> {
  return getJson<CtraderStatusOut>('/api/ctrader', signal)
}

/** the server's reason for a refused cTrader change, or the path and status */
async function ctraderSend(
  path: string,
  method: string,
  body?: unknown,
): Promise<CtraderStatusOut> {
  const res = await fetch(path, {
    method,
    ...(body === undefined
      ? {}
      : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
  })
  if (!res.ok) {
    let detail = `${path} ${String(res.status)}`
    try {
      const d = ((await res.json()) as { detail?: unknown }).detail
      if (typeof d === 'string') detail = d
    } catch {
      // no JSON body: keep the status
    }
    throw new Error(detail)
  }
  return (await res.json()) as CtraderStatusOut
}

/** save cTrader's credentials (blank fields keep theirs) and reconnect on them */
export function saveCtrader(body: CtraderCredentialsIn): Promise<CtraderStatusOut> {
  return ctraderSend('/api/ctrader/credentials', 'PUT', body)
}

/** swap the refresh token for a new access token now, and reconnect */
export function refreshCtrader(): Promise<CtraderStatusOut> {
  return ctraderSend('/api/ctrader/refresh', 'POST')
}

/** drop both cTrader tokens and stop the stream; the client id and secret stay */
export function forgetCtrader(): Promise<CtraderStatusOut> {
  return ctraderSend('/api/ctrader/credentials', 'DELETE')
}
