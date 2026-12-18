import type { HealthResponse } from '../api/types'
import type { PillView } from './modules'

/**
 * The top bar's market pill for the app's own clock (the first market's: NSE's in the full
 * app): its session, and silence is a fault while it is open or the feed is ticking. A
 * market whose tabs keep other hours gives its own (`MarketContribution.pill`).
 */
export function appPill(health: HealthResponse | null): PillView {
  return {
    status: health?.market_status,
    label: '',
    ticksExpected: health?.market_status === 'live' || health?.feed_live === true,
  }
}
