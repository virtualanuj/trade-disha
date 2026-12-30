import { getJson, postJson } from '../../core/api/client'
import type { OptionChartOut, OptionSide, PastChainOut, PastExpiryOut } from './types'

const query = (expiry: string, side: OptionSide) => new URLSearchParams({ expiry, side }).toString()

/** an expiry's stored chart; the server never asks the broker for it */
export function fetchOptionChart(
  index: string,
  expiry: string,
  side: OptionSide,
  signal?: AbortSignal,
): Promise<OptionChartOut> {
  const path = `/api/option-chart/${encodeURIComponent(index)}?${query(expiry, side)}`
  return getJson<OptionChartOut>(path, signal)
}

/** fetch what the expiry lacks from the broker, both sides, and store it; then as the read.
 * A refusal throws `Refused` with the server's reason. */
export function refreshOptionChart(
  index: string,
  expiry: string,
  side: OptionSide,
): Promise<OptionChartOut> {
  const path = `/api/option-chart/${encodeURIComponent(index)}/refresh?${query(expiry, side)}`
  return postJson<OptionChartOut>(path)
}

const pastPath = (index: string) => `/api/past-chains/${encodeURIComponent(index)}`

/** the expiries before the current one, the newest first */
export function fetchPastExpiries(index: string, signal?: AbortSignal): Promise<PastExpiryOut[]> {
  return getJson<PastExpiryOut[]>(pastPath(index), signal)
}

/** a past expiry's closing chain as stored; the server never asks the broker for it */
export function fetchPastChain(
  index: string,
  expiry: string,
  signal?: AbortSignal,
): Promise<PastChainOut> {
  return getJson<PastChainOut>(`${pastPath(index)}/${expiry}`, signal)
}

/** have the server fetch a closing chain it lacks from the broker and store it; then as the
 * read. A refusal throws `Refused` with the server's reason. */
export function loadPastChain(index: string, expiry: string): Promise<PastChainOut> {
  return postJson<PastChainOut>(`${pastPath(index)}/${expiry}/fetch`)
}
