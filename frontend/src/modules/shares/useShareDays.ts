import { useEffect, useState } from 'react'

import type { CandleOut } from '../../core/api/types'
import { fetchShareDays } from './api'

export interface ShareDays {
  /** up to yesterday; null until they have come */
  days: CandleOut[] | null
  failed: boolean
}

const WAITING: ShareDays = { days: null, failed: false }

/** A year of daily candles of `symbol`, asked for while `on` (the day chart is shown). */
export function useShareDays(symbol: string | null, on: boolean): ShareDays {
  const [held, setHeld] = useState<ShareDays & { symbol: string | null }>({
    ...WAITING,
    symbol: null,
  })
  useEffect(() => {
    if (!on || symbol === null) return
    const ctl = new AbortController()
    fetchShareDays(symbol, ctl.signal)
      .then((days) => {
        setHeld({ symbol, days, failed: false })
      })
      .catch(() => {
        if (!ctl.signal.aborted) setHeld({ symbol, days: null, failed: true })
      })
    return () => {
      ctl.abort()
    }
  }, [symbol, on])
  return held.symbol === symbol ? held : WAITING
}
