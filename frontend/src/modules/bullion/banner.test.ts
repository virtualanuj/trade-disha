import type { BannerOut, HealthResponse } from '../../core/api/types'
import { currentBanner } from '../../core/components/StatusBanner/banner'
import { bullionBanner } from './banner'
import type { BullionHealth, BullionStatusOut } from './types'

function health(
  banner: BannerOut | null,
  bullion: BullionStatusOut | null = null,
): HealthResponse & BullionHealth {
  return {
    status: 'ok',
    app: 'tradedisha',
    version: '0.1.0',
    market_status: 'live',
    now_ms: 0,
    auth: 'valid',
    ctrader: 'not_configured',
    feed: {
      state: 'connected',
      last_tick_ts: null,
      tick_age_ms: null,
      reconnects: 0,
      subscribed: 0,
      provider: 'upstox',
      limited: false,
    },
    connections: [],
    replay_day: null,
    feed_live: banner === null,
    banner,
    bullion,
    serves_frontend: false,
    modules: ['nse', 'bullion', 'macro'],
  }
}

describe('on an MCX tab (bullion’s banner: MCX keeps its own hours)', () => {
  const closed: BannerOut = { code: 'market_closed', level: 'info', since_ms: null }

  it('hides the NSE "market closed" banner while MCX is live', () => {
    expect(
      currentBanner(health(closed, { status: 'live', since_ms: null }), 'open', bullionBanner),
    ).toBe(null)
    expect(currentBanner(health(closed, { status: 'live', since_ms: null }), 'open')?.title).toBe(
      'NSE market closed',
    )
  })

  it('says since when bullion prices are stale and dims them', () => {
    const b = currentBanner(
      health(closed, { status: 'stale', since_ms: 1_794_548_100_000 }),
      'open',
      bullionBanner,
    )
    expect(b?.level).toBe('error')
    expect(b?.text).toMatch(/Bullion prices are not updating from \d\d:\d\d:\d\d/)
    expect(b?.stale).toBe(true)
  })

  it('says MCX is closed or on holiday', () => {
    expect(
      currentBanner(health(null, { status: 'closed', since_ms: null }), 'open', bullionBanner)
        ?.title,
    ).toBe('MCX closed')
    expect(
      currentBanner(health(null, { status: 'holiday', since_ms: null }), 'open', bullionBanner)
        ?.title,
    ).toBe('MCX holiday')
  })

  it('still warns of an index outage, without dimming live bullion', () => {
    const gap: BannerOut = { code: 'feed_gap', level: 'error', since_ms: 1_794_548_100_000 }
    const b = currentBanner(health(gap, { status: 'live', since_ms: null }), 'open', bullionBanner)
    expect(b?.text).toMatch(/Feed is not delivering prices/)
    expect(b?.stale).toBe(false)
  })

  it('keeps the login banner first', () => {
    const login: BannerOut = { code: 'login_expired', level: 'error', since_ms: null }
    const b = currentBanner(
      health(login, { status: 'live', since_ms: null }),
      'open',
      bullionBanner,
    )
    expect(b?.login).toBe(true)
  })
})
