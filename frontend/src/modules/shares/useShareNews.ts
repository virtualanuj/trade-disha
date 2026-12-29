import { useEffect, useState } from 'react'

import type { HeadlineOut } from '../../core/api/types'
import { fetchShareEvents, fetchShareNews } from './api'
import type { CompanyEventOut } from './types'

/** one of the two answers: null while it has not come, `error` the server's reason */
export interface Asked<T> {
  items: T[] | null
  error: string | null
}

export interface ShareNews {
  news: Asked<HeadlineOut>
  events: Asked<CompanyEventOut>
}

const WAITING: ShareNews = {
  news: { items: null, error: null },
  events: { items: null, error: null },
}

const reason = (e: unknown): string => (e instanceof Error ? e.message : 'could not be fetched')

/** The open share's headlines and company events (spec §32.9), asked for when the share
 * changes; each answers, or fails, by itself. */
export function useShareNews(symbol: string | null): ShareNews {
  const [held, setHeld] = useState<ShareNews & { symbol: string | null }>({
    ...WAITING,
    symbol: null,
  })
  useEffect(() => {
    if (symbol === null) return
    const ctl = new AbortController()
    const keep = (part: Partial<ShareNews>) => {
      if (ctl.signal.aborted) return
      setHeld((h) => ({ ...(h.symbol === symbol ? h : WAITING), ...part, symbol }))
    }
    fetchShareNews(symbol, ctl.signal)
      .then((items) => {
        keep({ news: { items, error: null } })
      })
      .catch((e: unknown) => {
        keep({ news: { items: null, error: reason(e) } })
      })
    fetchShareEvents(symbol, ctl.signal)
      .then((items) => {
        keep({ events: { items, error: null } })
      })
      .catch((e: unknown) => {
        keep({ events: { items: null, error: reason(e) } })
      })
    return () => {
      ctl.abort()
    }
  }, [symbol])
  return held.symbol === symbol ? held : WAITING
}
