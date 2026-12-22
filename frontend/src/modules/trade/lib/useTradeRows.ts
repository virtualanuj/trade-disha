import { useEffect, useMemo, useState } from 'react'

import type { JournalQuery } from '../api'
import { useTradeStore } from '../store'
import type { PaperTradeOut } from '../types'

export type LoadTrades = (q: JournalQuery, signal: AbortSignal) => Promise<PaperTradeOut[]>

export interface TradeRows {
  /** false until the first answer */
  loaded: boolean
  error: string | null
  /** newest first; none under an exit or fill filter, which only a closed trade can match */
  open: PaperTradeOut[]
  closed: PaperTradeOut[]
}

/**
 * The trades that pass the page's filters: market and dates on the server, exit and fill here.
 * `revision` bumps when a trade changes, and refetches. `latest` is the socket's copies, newer
 * than the fetch, so an open trade's price ticks and a close shows before the refetch lands.
 */
export function useTradeRows(
  load: LoadTrades,
  revision: number | string,
  latest: PaperTradeOut[],
): TradeRows {
  const { market, from, to, reason, quality } = useTradeStore((s) => s.filters)
  const [trades, setTrades] = useState<PaperTradeOut[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctl = new AbortController()
    load({ index: market, from, to }, ctl.signal)
      .then((t) => {
        setTrades(t)
        setError(null)
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : 'failed to load')
      })
    return () => {
      ctl.abort()
    }
  }, [market, from, to, revision, load])

  /** the server says which trades match; the socket's copy of each is the newer one */
  const current = useMemo(() => {
    const byId = new Map(latest.map((t) => [t.id, t]))
    return (trades ?? []).map((t) => byId.get(t.id) ?? t)
  }, [trades, latest])
  const open = useMemo(
    () =>
      reason !== '' || quality !== ''
        ? []
        : current.filter((t) => t.status === 'open').sort((a, b) => b.entry_ts - a.entry_ts),
    [current, reason, quality],
  )
  const closed = useMemo(
    () =>
      current.filter(
        (t) =>
          t.status === 'closed' &&
          (reason === '' || t.exit_reason === reason) &&
          (quality === '' || t.exit_fill_quality === quality),
      ),
    [current, reason, quality],
  )
  return { loaded: trades !== null, error, open, closed }
}
