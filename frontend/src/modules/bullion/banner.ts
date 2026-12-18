import type { BullionHealth, BullionStatusOut } from './types'
import type { HealthResponse } from '../../core/api/types'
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

/**
 * An MCX tab's banner. The tab follows MCX hours, so the NSE session banners give way to
 * the bullion one. Login and connection problems still come first, and an index outage is
 * still shown, without dimming bullion prices that are live.
 */
export function bullionBanner(health: HealthResponse, server: Banner | null): Banner | null {
  const status = bullionStatus(health)
  if (!status) return server
  if (server?.login || health.banner?.code === 'feed_not_started') return server
  const bullion = fromBullion(status)
  if (bullion?.level === 'error') return bullion
  if (server && health.banner?.code === 'feed_gap') return { ...server, stale: false }
  return bullion
}
