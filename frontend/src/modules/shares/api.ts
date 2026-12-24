import { getJson, postJson } from '../../core/api/client'
import type { CandleOut } from '../../core/api/types'
import type { ShareFoundOut, SharesOut } from './types'

const path = (symbol: string) => `/api/shares/${encodeURIComponent(symbol)}`

/** any share on NSE by its symbol or company, the closest first */
export function searchShares(q: string, signal?: AbortSignal): Promise<ShareFoundOut[]> {
  return getJson<ShareFoundOut[]>(`/api/shares/search?q=${encodeURIComponent(q)}`, signal)
}

/** put a share on the list: streamed and recorded from now on. A refusal throws `Refused`
 * with the server's reason. */
export function addShare(symbol: string): Promise<SharesOut> {
  return postJson<SharesOut>(path(symbol))
}

/** take a share the trader added off the list; its recorded days stay */
export function removeShare(symbol: string): Promise<SharesOut> {
  return postJson<SharesOut>(path(symbol), undefined, 'DELETE')
}

/** a year of daily candles, up to yesterday */
export function fetchShareDays(symbol: string, signal?: AbortSignal): Promise<CandleOut[]> {
  return getJson<CandleOut[]>(`${path(symbol)}/days`, signal)
}
