import { getJson, postJson } from '../../core/api/client'
import type { HeadlineOut } from '../../core/api/types'
import type { ShareDaysOut, CompanyEventOut, ShareFoundOut, SharesOut } from './types'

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

const lists = (id?: number) => `/api/share-lists${id === undefined ? '' : `/${String(id)}`}`

/* The watchlists (spec §32.8): each change answers with the list as it then is. A refusal
 * throws `Refused` with the server's reason. */

export function newWatchlist(name: string): Promise<SharesOut> {
  return postJson<SharesOut>(lists(), { name })
}

export function renameWatchlist(id: number, name: string): Promise<SharesOut> {
  return postJson<SharesOut>(lists(id), { name }, 'PUT')
}

/** put a watchlist at place `to` among the lists, from 0 */
export function moveWatchlist(id: number, to: number): Promise<SharesOut> {
  return postJson<SharesOut>(`${lists(id)}/move`, { to })
}

/** the watchlist goes; a share on no other leaves the list, unless something keeps it */
export function deleteWatchlist(id: number): Promise<SharesOut> {
  return postJson<SharesOut>(lists(id), undefined, 'DELETE')
}

/** put any share on NSE on a watchlist: streamed and recorded from now on */
export function watchShare(id: number, symbol: string): Promise<SharesOut> {
  return postJson<SharesOut>(`${lists(id)}/shares/${encodeURIComponent(symbol)}`)
}

export function unwatchShare(id: number, symbol: string): Promise<SharesOut> {
  return postJson<SharesOut>(
    `${lists(id)}/shares/${encodeURIComponent(symbol)}`,
    undefined,
    'DELETE',
  )
}

/** a year of daily candles, up to yesterday, with the daily chart's two averages */
export function fetchShareDays(symbol: string, signal?: AbortSignal): Promise<ShareDaysOut> {
  return getJson<ShareDaysOut>(`${path(symbol)}/days`, signal)
}

/** the share's headlines of the last days, newest first (spec §32.9); a refusal throws
 * `Refused` with the server's reason */
export function fetchShareNews(symbol: string, signal?: AbortSignal): Promise<HeadlineOut[]> {
  return getJson<HeadlineOut[]>(`${path(symbol)}/news`, signal)
}

/** the share's company events, past and to come, the latest first */
export function fetchShareEvents(symbol: string, signal?: AbortSignal): Promise<CompanyEventOut[]> {
  return getJson<CompanyEventOut[]>(`${path(symbol)}/events`, signal)
}
