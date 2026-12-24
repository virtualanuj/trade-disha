import { useEffect, useState } from 'react'

import { searchShares } from './api'
import type { ShareFoundOut } from './types'

/** how long typing must stop before the server is asked */
export const TYPING_MS = 200
/** one letter would match most of NSE */
const LEAST = 2

export interface Found {
  /** what was asked for; '' before the first answer */
  q: string
  shares: ShareFoundOut[]
  failed: boolean
}

const NOTHING: Found = { q: '', shares: [], failed: false }

/** Any share on NSE matching what is typed, asked for once typing stops; the answer for the
 * text as it is now, or nothing. */
export function useShareSearch(typed: string): Found {
  const q = typed.trim()
  const [found, setFound] = useState<Found>(NOTHING)
  useEffect(() => {
    if (q.length < LEAST) return
    const ctl = new AbortController()
    const timer = setTimeout(() => {
      searchShares(q, ctl.signal)
        .then((shares) => {
          setFound({ q, shares, failed: false })
        })
        .catch(() => {
          if (!ctl.signal.aborted) setFound({ q, shares: [], failed: true })
        })
    }, TYPING_MS)
    return () => {
      clearTimeout(timer)
      ctl.abort()
    }
  }, [q])
  return found.q === q && q !== '' ? found : NOTHING
}
