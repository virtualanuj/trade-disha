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

/** The lines of the US releases file that could not be read (spec §25): each is a release that
 * will not pause bullion signals, which the trader would otherwise find out at the release.
 * The prices are live, so nothing is dimmed. Null when every line was read. */
function fromReleases(b: BullionStatusOut): Banner | null {
  const [first, ...rest] = b.release_errors
  if (first === undefined) return null
  const which =
    rest.length === 0
      ? '1 line could not be read, so that release'
      : `${String(rest.length + 1)} lines could not be read, so those releases`
  const more = rest.length === 0 ? '' : ` (and ${String(rest.length)} more, in Admin → Logs)`
  return {
    level: 'error',
    title: 'US releases file',
    text: `${which} will not pause bullion signals: ${first}${more}. Correct the file and restart.`,
    stale: false,
    login: false,
  }
}

/** a replayed day whose contracts are not known, in the bullion app: the server's own words for
 * it are NIFTY's */
const NO_FILE: Banner = {
  level: 'error',
  title: 'No instrument file',
  text: 'None was kept for this day, so its gold and silver contracts are not known and none is replayed.',
  stale: false,
  login: false,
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
 * still shown, without dimming bullion prices that are live. A release that will not pause
 * signals is said before the session's own state (closed, a holiday), and after any outage.
 */
export function bullionBanner(health: HealthResponse, server: Banner | null): Banner | null {
  const status = bullionStatus(health)
  if (!status) return health.banner?.code === 'no_instruments' ? NO_FILE : server
  if (health.banner && NO_FEED.has(health.banner.code)) return server
  const bullion = fromBullion(status)
  if (bullion?.level === 'error') return bullion
  if (server && health.banner?.code === 'feed_gap') return { ...server, stale: false }
  return fromReleases(status) ?? bullion
}
