import type { BullionHealth, BullionStatusOut } from './types'
import type { BannerCode, HealthResponse } from '../../core/api/types'
import type { Banner } from '../../core/components/StatusBanner/banner'
import { fmtIstTime } from '../../core/lib/format'

/** MCX's session state from the health body; null without bullion */
export function bullionStatus(health: HealthResponse | null): BullionStatusOut | null {
  if (!health || !('bullion' in health)) return null
  return (health as BullionHealth).bullion ?? null
}

/** MCX's state on a bullion tab; null while live. A stale MCX feed is an open market gone quiet */
function fromBullion(b: BullionStatusOut): Banner | null {
  switch (b.status) {
    case 'live':
      return null
    case 'stale': {
      const since = b.since_ms == null ? '' : ` from ${fmtIstTime(b.since_ms)}`
      return {
        level: 'error',
        text: `Bullion prices are not updating${since}. Showing the last known MCX prices.`,
        stale: true,
        login: false,
      }
    }
    case 'closed':
      return {
        level: 'info',
        title: 'MCX closed',
        text: 'Showing the last known bullion prices.',
        stale: false,
        login: false,
      }
    case 'holiday':
      return {
        level: 'info',
        title: 'MCX holiday',
        text: 'No MCX trading today (holiday or weekend). Showing the last known bullion prices.',
        stale: false,
        login: false,
      }
  }
}

/** no feed at all, on any market: these come before MCX's own state */
const NO_FEED: ReadonlySet<BannerCode> = new Set([
  'login_missing',
  'login_expired',
  'token_missing',
  'token_expired',
  'feed_not_started',
])

/**
 * An MCX tab's banner. The tab follows MCX hours, so the NSE session banners give way to
 * the bullion one. Login and connection problems still come first, and an index outage is
 * still shown, without dimming bullion prices that are live.
 */
export function bullionBanner(health: HealthResponse, server: Banner | null): Banner | null {
  const status = bullionStatus(health)
  if (!status) return server
  if (health.banner && NO_FEED.has(health.banner.code)) return server
  const bullion = fromBullion(status)
  if (bullion?.level === 'error') return bullion
  if (server && health.banner?.code === 'feed_gap') return { ...server, stale: false }
  return bullion
}
