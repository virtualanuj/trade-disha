import { getJson, postJson } from '../../core/api/client'
import type { OptionChartOut, OptionSide } from './types'

const query = (expiry: string, side: OptionSide) => new URLSearchParams({ expiry, side }).toString()

/** an expiry's stored chart (E89); the server never asks the broker for it */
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
