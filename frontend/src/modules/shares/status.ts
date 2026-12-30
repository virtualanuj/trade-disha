import type { BannerCode, HealthResponse, SharePhase } from '../../core/api/types'
import type { Banner } from '../../core/components/StatusBanner/banner'
import { fmtIstTime } from '../../core/lib/format'
import type { AgeLimits } from '../../core/lib/liveness'
import type { PillView } from '../../core/lib/modules'
import type { SharesHealth, SharesStatusOut } from './types'

/* The shares' own session on their tab, from the health body. */

/** An F&O stock ticks every second or so; a small company's share can wait minutes for a
 * trade on a healthy feed. */
export const SHARE_LIMITS: AgeLimits = { quietMs: 30_000, staleMs: 300_000 }

/** the shares' session state; null without shares */
export function sharesStatus(health: HealthResponse | null): SharesStatusOut | null {
  if (!health || !('shares' in health)) return null
  return (health as SharesHealth).shares ?? null
}

/** the market is shut: its hours are over, or a holiday. False while that is not known. */
export function sharesShut(health: HealthResponse | null): boolean {
  const status = sharesStatus(health)?.status
  return status === 'closed' || status === 'holiday'
}

/** the top bar's pill; a stale feed is still an open market */
export function sharesPill(health: HealthResponse | null): PillView {
  const s = sharesStatus(health)?.status ?? undefined
  const status = s === 'stale' ? 'live' : s
  return { status, label: 'Shares ', ticksExpected: status === 'live' }
}

/** no feed at all, on any market: these come before the shares' own state */
const NO_FEED: ReadonlySet<BannerCode> = new Set([
  'login_missing',
  'login_expired',
  'token_missing',
  'token_expired',
  'feed_not_started',
])

/** the sessions around the day's trading (spec §30.5), and what a paper order does in each */
const SESSION: Partial<Record<SharePhase, { title: string; text: string }>> = {
  opening: {
    title: 'Opening auction',
    text: 'It gathers orders, and then everyone trades at one price. Trading starts at the open.',
  },
  closing: {
    title: 'Closing auction',
    text: 'It gathers orders, and then everyone trades at one price: the closing price.',
  },
  post_close: {
    title: 'After the close',
    text: 'Shares trade at the closing price only, for delivery.',
  },
}
const SAME: Partial<Record<SharePhase, SharePhase>> = {
  opening_limits: 'opening',
  opening_match: 'opening',
  closing_pause: 'closing',
  closing_limits: 'closing',
  closing_match: 'closing',
}

function sessionBanner(phase: SharePhase | null): Banner | null {
  const session = phase === null ? undefined : SESSION[SAME[phase] ?? phase]
  return session ? { level: 'info', ...session, stale: false, login: false } : null
}

/** a replay of a live day whose instrument file is gone (spec §6.3) */
const NO_FILE: Banner = {
  level: 'error',
  title: 'No instrument file',
  text: 'None was kept for this day, so its shares are not known and none is replayed.',
  stale: false,
  login: false,
}

function own(s: SharesStatusOut): Banner | null {
  switch (s.status) {
    case 'live':
    case null:
      return null
    case 'stale': {
      const since = s.since_ms == null ? '' : ` from ${fmtIstTime(s.since_ms)}`
      return {
        level: 'error',
        text: `Share prices are not updating${since}. Showing the last known prices.`,
        stale: true,
        login: false,
      }
    }
    case 'closed':
      return (
        sessionBanner(s.session) ?? {
          level: 'info',
          title: 'NSE closed',
          text: 'Shares trade from 09:15 to 15:30 IST. Showing the last known prices.',
          stale: false,
          login: false,
        }
      )
    case 'holiday':
      return {
        level: 'info',
        title: 'NSE holiday',
        text: 'No trading today (holiday or weekend). Showing the last known prices.',
        stale: false,
        login: false,
      }
  }
}

/**
 * The shares tab's banner. Login and connection problems come first; then the shares' own
 * state, as another market's outage says nothing of their prices.
 */
export function sharesBanner(health: HealthResponse, server: Banner | null): Banner | null {
  const status = sharesStatus(health)
  if (!status || (health.banner && NO_FEED.has(health.banner.code))) return server
  if (status.status === null) return health.banner?.code === 'no_instruments' ? NO_FILE : server
  return own(status)
}
