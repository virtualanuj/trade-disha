import type { BannerOut, HealthResponse } from '../../api/types'
import { fmtIstTime } from '../../lib/format'
import type { WsState } from '../../state/store'

export interface Banner {
  level: 'info' | 'error'
  /** a short heading, shown in bold before the text (the market's session state) */
  title?: string
  text: string
  /** true when what is on screen is last-known data, not live */
  stale: boolean
  /** offer the Upstox login */
  login: boolean
}

/** the server's banner code (NSE session, login, feed) in words; `since_ms` is epoch ms */
function fromServer(b: BannerOut): Banner {
  const since = b.since_ms == null ? '' : ` from ${fmtIstTime(b.since_ms)}`
  switch (b.code) {
    case 'login_missing':
      return {
        level: 'error',
        text: 'Login required. Sign in to Upstox to start the live feed.',
        stale: true,
        login: true,
      }
    case 'login_expired':
      return {
        level: 'error',
        text: 'Upstox login has expired (it ends at 03:30 IST every day). Sign in again to resume. What you see is the last known data.',
        stale: true,
        login: true,
      }
    case 'token_missing':
      return {
        level: 'error',
        text: 'No Analytics Token is saved, so there is no live feed. Add one in Admin → Upstox, or switch to the daily login there.',
        stale: true,
        login: false,
      }
    case 'token_expired':
      return {
        level: 'error',
        text: 'Upstox no longer takes the Analytics Token. Paste a new one in Admin → Upstox, or switch to the daily login there. What you see is the last known data.',
        stale: true,
        login: false,
      }
    case 'feed_not_started':
      return {
        level: 'error',
        text: 'The feed did not start. Check the backend log, then sign in again or restart.',
        stale: true,
        login: false,
      }
    case 'feed_gap':
      return {
        level: 'error',
        text: `Feed is not delivering prices. Showing the last known data${since}. No new signals; paper trades cannot be opened or closed until it returns.`,
        stale: true,
        login: false,
      }
    case 'no_instruments':
      return {
        level: 'error',
        title: 'No instrument file',
        text: 'None was kept for this day, so NIFTY’s contracts are not known. Its index is replayed, with no option chain or future prices and no signals.',
        stale: false,
        login: false,
      }
    case 'holiday':
      return {
        level: 'info',
        title: 'NSE holiday',
        text: 'No trading today (holiday or weekend). Showing the last known data.',
        stale: false,
        login: false,
      }
    case 'pre_open':
      return {
        level: 'info',
        title: 'NSE pre-open',
        text: 'Signals start at 09:15 IST.',
        stale: false,
        login: false,
      }
    case 'market_closed':
      return {
        level: 'info',
        title: 'NSE market closed',
        text: 'Trading hours are 09:15 to 15:30 IST. Prices are the last known; no new signals until the next session.',
        stale: false,
        login: false,
      }
  }
}

/** a market's own banner for its tabs, given the server's (`MarketContribution.banner`) */
export type FocusBanner = (health: HealthResponse, server: Banner | null) => Banner | null

/**
 * The single most important reason the screen is not live, or null.
 *
 * The backend connection first; then a server running another app than the page's
 * (`page`, the page's app name; only in development, as a bundle serves its own
 * page); then the server's banner (login, the feed, the app's market session), unless the
 * tab in focus belongs to a market with its own (`focus`): bullion's tabs follow MCX hours.
 */
export function currentBanner(
  health: HealthResponse | null,
  ws: WsState,
  focus?: FocusBanner,
  page?: string,
): Banner | null {
  // once a hello has come (health is set), "connecting" is a retry: still disconnected
  if (ws === 'closed' || (ws === 'connecting' && health !== null)) {
    return {
      level: 'error',
      text: 'Lost connection to the TradeDisha backend. Retrying. What you see is the last known data.',
      stale: true,
      login: false,
    }
  }
  if (health && page !== undefined && health.app !== page) {
    return {
      level: 'error',
      text: `This page is the ${page} app's, but the server runs the ${health.app} app: open that app's page, or run make dev APP=${health.app}.`,
      stale: false,
      login: false,
    }
  }
  const server = health?.banner ? fromServer(health.banner) : null
  return health && focus ? focus(health, server) : server
}
