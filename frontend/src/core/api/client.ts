import { recheckSession } from '../lib/session'
import type {
  AppInfoOut,
  ChartInterval,
  ClientLatencyIn,
  ChartOut,
  ConfigVersionDetail,
  ConfigVersionOut,
  DisclaimerOut,
  DiskOut,
  FeedEventOut,
  LogLevel,
  LogsOut,
  MetricsResponse,
  ParameterField,
  ParametersOut,
  ParamValues,
  PruneOut,
  UsageOut,
} from './types'

/** every call to the API: a 401 says that the day's sign-in is over (spec §10.6), and the page
 * then finds out and shows the sign-in */
export async function send(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(path, init)
  if (res.status === 401) recheckSession()
  return res
}

/** The server refused; `message` is its reason, fit to show the trader. */
export class Refused extends Error {}

/**
 * A failed answer as an error, for every call: the server's own reason (`detail`) when it gave
 * one in words, else `fallback` (a list of field errors, a page or no body has none).
 */
export async function refusalOf(
  res: Response,
  fallback = `request failed (${String(res.status)})`,
): Promise<Refused> {
  try {
    const data = (await res.json()) as { detail?: unknown }
    if (typeof data.detail === 'string') return new Refused(data.detail)
  } catch {
    // no JSON body: the fallback
  }
  return new Refused(fallback)
}

/** a GET's JSON body; a non-2xx answer throws the server's reason, else the path and status */
export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await send(path, signal ? { signal } : undefined)
  if (!res.ok) throw await refusalOf(res, `${path} ${String(res.status)}`)
  return (await res.json()) as T
}

/** the backend's latency per hop (p50, p95, p99) over the last minute and the last 15 */
export function fetchMetrics(signal?: AbortSignal): Promise<MetricsResponse> {
  return getJson<MetricsResponse>('/api/metrics', signal)
}

/** the page's minute of latency samples (`lib/latency.ts`); `keepalive` lets it outlive the
 * page, and the answer is not checked */
export async function postClientLatency(body: ClientLatencyIn): Promise<void> {
  await send('/api/metrics/client', {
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
  const res = await send(path, {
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
  if (!res.ok) throw await refusalOf(res, `${path} ${String(res.status)}`)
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

/** a mutation's JSON answer; a non-2xx throws `Refused`, with the server's `detail` if text */
export async function postJson<T>(path: string, body?: unknown, method = 'POST'): Promise<T> {
  const res = await send(path, {
    method,
    ...(body === undefined
      ? {}
      : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
  })
  if (!res.ok) throw await refusalOf(res)
  return (await res.json()) as T
}

/** today's disclaimer accepted: from then the server takes changes (spec §10.5) */
export function acceptDisclaimer(): Promise<DisclaimerOut> {
  return postJson<DisclaimerOut>('/api/disclaimer/accept', { accepted: true })
}

/** a chart's bars at one interval: price, volume and overlays; 404 for an unknown name */
export function fetchChart(
  name: string,
  interval: ChartInterval,
  signal?: AbortSignal,
): Promise<ChartOut> {
  const q = `?interval=${encodeURIComponent(interval)}`
  return getJson<ChartOut>(`/api/chart/${encodeURIComponent(name)}${q}`, signal)
}

/** Admin → App: which app runs, its build and what its deployment says of its updates */
export function fetchApp(signal?: AbortSignal): Promise<AppInfoOut> {
  return getJson<AppInfoOut>('/api/app', signal)
}

/** ask for the upgrade to the commit the pane showed; the restart follows by itself */
export function upgradeApp(commit: string): Promise<AppInfoOut> {
  return postJson<AppInfoOut>('/api/app/upgrade', { commit })
}

/** ask to go back to the release that ran before */
export function rollbackApp(release: string): Promise<AppInfoOut> {
  return postJson<AppInfoOut>('/api/app/rollback', { release })
}

/** the size of the owner's data, the app's files, and what else is in the data folder */
export function fetchDisk(signal?: AbortSignal): Promise<DiskOut> {
  return getJson<DiskOut>('/api/data/disk', signal)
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
  /** the package that wrote it (`core`, `nse`, `upstox`, `httpx`); empty: every package */
  pkg?: string
  /** every app's log in this home, merged by time; else this app's file */
  allApps?: boolean
  limit?: number
}

/** the app's log file, newest first; with `allApps`, every app's */
export function fetchLogs(query: LogQuery, signal?: AbortSignal): Promise<LogsOut> {
  const p = new URLSearchParams({ level: query.level, limit: String(query.limit ?? 200) })
  if (query.q.trim()) p.set('q', query.q.trim())
  if (query.pkg?.trim()) p.set('pkg', query.pkg.trim())
  if (query.allApps) p.set('all_apps', 'true')
  return getJson<LogsOut>(`/api/logs?${p.toString()}`, signal)
}

/**
 * The feed's events, newest first, gaps paired; `problems` keeps gaps and logouts only.
 * This app's packages' events; with `allApps`, every app's in the database.
 */
export function fetchFeedEvents(
  problems: boolean,
  allApps: boolean,
  signal?: AbortSignal,
): Promise<FeedEventOut[]> {
  const p = new URLSearchParams({ problems: String(problems) })
  if (allApps) p.set('all_apps', 'true')
  return getJson<FeedEventOut[]>(`/api/logs/feed-events?${p.toString()}`, signal)
}

/** Switch one factor of an index's or metal's bias on or off: a new config version tagged
 * `Factor NIFTY.pcr: off`, from the next minute close. */
export function setFactor(scope: string, name: string, enabled: boolean): Promise<ParametersOut> {
  return sendConfig(
    `/api/parameters/factors/${encodeURIComponent(scope)}/${encodeURIComponent(name)}`,
    'PUT',
    { enabled },
  )
}
