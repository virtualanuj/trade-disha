import { useEffect, useState } from 'react'

import { fetchMetrics } from '../../api/client'
import type { MetricsResponse } from '../../api/types'

export type AskMetrics = (signal: AbortSignal) => Promise<MetricsResponse>

export interface Metrics {
  /** the backend's figures; null before the first answer */
  data: MetricsResponse | null
  /** why the last read failed; null when it went well */
  error: string | null
}

/** The backend's latency figures, read now and every 2 s while mounted. Each read re-renders,
 * so the browser's own newest figures (`clientLatency.latest`) are fresh too. A failed read
 * keeps the figures it had. */
export function useMetrics(ask: AskMetrics = fetchMetrics): Metrics {
  const [m, setM] = useState<Metrics>({ data: null, error: null })

  useEffect(() => {
    const ctrl = new AbortController()
    const load = () => {
      ask(ctrl.signal)
        .then((data) => {
          setM({ data, error: null })
        })
        .catch((e: unknown) => {
          if (ctrl.signal.aborted) return
          const error = e instanceof Error ? e.message : String(e)
          setM((was) => ({ data: was.data, error }))
        })
    }
    load()
    const id = setInterval(load, 2000)
    return () => {
      clearInterval(id)
      ctrl.abort()
    }
  }, [ask])
  return m
}
