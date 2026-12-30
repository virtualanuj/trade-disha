import { create } from 'zustand'

import type { CandleOut, OverlayOut } from '../../core/api/types'
import type {
  ShareDayOut,
  ShareDetailOut,
  ShareLiveOut,
  ShareOut,
  SharesOut,
  WatchlistOut,
} from './types'
import { mergeBars, mergeLines } from './views'

/** the one tab, for every share: the list opens one at a time in it */
export const SHARES_TAB = 'SHARES'

const OPEN_KEY = 'tradedisha.openShare'

/** the share left open in this browser; '' when none was, or storage cannot be read */
function rememberedShare(): string {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(OPEN_KEY) ?? '""')
    return typeof v === 'string' ? v : ''
  } catch {
    return ''
  }
}

/**
 * The shares module's live state: the list and its prices, from the main socket, and the
 * open share's price, book and minutes, from a socket of its own (`shareFeed.ts`).
 */
export interface SharesStore {
  /** those added by hand first */
  shares: ShareOut[]
  /** why there is no list */
  reason: string | null
  /** the trader's watchlists, in their order (spec §27.8) */
  lists: WatchlistOut[]
  /** today's continuous trading, epoch ms; null with no list */
  session: { start: number; end: number } | null
  /** each listed share's price; a row's object changes only when its share moves */
  live: Record<string, ShareLiveOut>
  /** the newest tick of any share */
  lastTs: number | null
  /** the share chosen; the first on the list while it is not on it (`openSymbol`) */
  chosen: string
  /** the share the socket below is for */
  watching: string | null
  detail: ShareDetailOut | null
  /** its day, a minute a candle, the one in progress last */
  minutes: CandleOut[]
  /** the chart's lines at its closed minutes (spec §27.7) */
  lines: OverlayOut[]
  /** why the server cannot show it */
  unavailable: string | null

  applyList: (p: SharesOut) => void
  applyPrices: (rows: ShareLiveOut[]) => void
  open: (symbol: string) => void
  /** a socket for `symbol` opens: what the last one sent goes */
  beginShare: (symbol: string | null) => void
  applyDetail: (d: ShareDetailOut) => void
  applyDay: (d: ShareDayOut) => void
  setUnavailable: (reason: string) => void
}

/** the later of two tick times, either of which may be missing */
const later = (a: number | null, b: number | null): number | null =>
  a == null || (b != null && b > a) ? b : a

export const useSharesStore = create<SharesStore>((set) => ({
  shares: [],
  reason: null,
  lists: [],
  session: null,
  live: {},
  lastTs: null,
  chosen: rememberedShare(),
  watching: null,
  detail: null,
  minutes: [],
  lines: [],
  unavailable: null,

  applyList: ({ shares, reason, lists, session_start: start, session_end: end }) => {
    set((s) => ({
      shares,
      reason,
      lists,
      session:
        start == null || end == null
          ? null
          : s.session?.start === start && s.session.end === end
            ? s.session
            : { start, end },
      live: Object.fromEntries(shares.map((s) => [s.symbol, s.live])),
      lastTs: shares.reduce<number | null>((ts, x) => later(ts, x.live.ts), null),
    }))
  },
  applyPrices: (rows) => {
    set((s) => ({
      live: { ...s.live, ...Object.fromEntries(rows.map((r) => [r.symbol, r])) },
      lastTs: rows.reduce((ts, r) => later(ts, r.ts), s.lastTs),
    }))
  },
  open: (chosen) => {
    try {
      localStorage.setItem(OPEN_KEY, JSON.stringify(chosen))
    } catch {
      // storage unavailable; the choice still holds for this page load
    }
    set({ chosen })
  },
  beginShare: (watching) => {
    set({ watching, detail: null, minutes: [], lines: [], unavailable: null })
  },
  applyDetail: (detail) => {
    set((s) => {
      if (detail.symbol !== s.watching) return s
      return {
        detail,
        unavailable: null,
        minutes: mergeBars(s.minutes, detail.bars),
        lines: mergeLines(s.lines, detail.lines),
        live: { ...s.live, [detail.symbol]: detail.live },
        lastTs: later(s.lastTs, detail.live.ts),
      }
    })
  },
  applyDay: ({ symbol, candles, lines }) => {
    set((s) => (symbol === s.watching ? { minutes: candles, lines } : {}))
  },
  setUnavailable: (unavailable) => {
    set({ unavailable })
  },
}))

/** the share the page shows: the one chosen, else the first on the list; null with no list */
export function openSymbol(s: Pick<SharesStore, 'shares' | 'chosen'>): string | null {
  const on = s.shares.some((x) => x.symbol === s.chosen)
  return on ? s.chosen : (s.shares[0]?.symbol ?? null)
}
