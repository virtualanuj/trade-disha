import type { BannerOut, HealthResponse } from '../../core/api/types'
import { currentBanner } from '../../core/components/StatusBanner/banner'
import { makeHealth } from '../../core/test/fixtures'
import { mcxStatus } from './test/fixtures'
import { bullionBanner } from './banner'
import type { BullionHealth, BullionStatusOut } from './types'

const health = (
  banner: BannerOut | null,
  bullion: BullionStatusOut | null = null,
): HealthResponse & BullionHealth => ({
  ...makeHealth({ feed_live: banner === null, banner }),
  bullion,
})

describe('on an MCX tab (bullion’s banner: MCX keeps its own hours)', () => {
  const closed: BannerOut = { code: 'market_closed', level: 'info', since_ms: null }

  it('hides the NSE "market closed" banner while MCX is live', () => {
    expect(currentBanner(health(closed, mcxStatus('live')), 'open', bullionBanner)).toBe(null)
    expect(currentBanner(health(closed, mcxStatus('live')), 'open')?.title).toBe(
      'NSE market closed',
    )
  })

  it('says since when bullion prices are stale and dims them', () => {
    const b = currentBanner(
      health(closed, mcxStatus('stale', 1_794_548_100_000)),
      'open',
      bullionBanner,
    )
    expect(b?.level).toBe('error')
    expect(b?.text).toMatch(/Bullion prices are not updating from \d\d:\d\d:\d\d/)
    expect(b?.stale).toBe(true)
  })

  it('says MCX is closed or on holiday', () => {
    expect(currentBanner(health(null, mcxStatus('closed')), 'open', bullionBanner)?.title).toBe(
      'MCX closed',
    )
    expect(currentBanner(health(null, mcxStatus('holiday')), 'open', bullionBanner)?.title).toBe(
      'MCX holiday',
    )
  })

  describe('a line of the releases file that could not be read', () => {
    const LINE =
      "us-events.txt line 3: expected 'YYYY-MM-DD HH:MM label', got '2026-13-01 18:00 CPI'"
    const unread = (status: BullionStatusOut['status'], lines = [LINE]): BullionStatusOut => ({
      ...mcxStatus(status, status === 'stale' ? 1_794_548_100_000 : null),
      release_errors: lines,
    })

    it('is said while MCX trades, without dimming its prices: that release pauses nothing', () => {
      const b = currentBanner(health(null, unread('live')), 'open', bullionBanner)
      expect(b).toMatchObject({ level: 'error', stale: false, title: 'US releases file' })
      expect(b?.text).toBe(
        `1 line could not be read, so that release will not pause bullion signals: ${LINE}. ` +
          'Correct the file and restart.',
      )
    })

    it('counts the lines and shows the first', () => {
      const b = currentBanner(
        health(null, unread('closed', [LINE, 'us-events.txt line 9: …'])),
        'open',
        bullionBanner,
      )
      expect(b?.text).toMatch(/^2 lines could not be read, so those releases will not pause/)
      expect(b?.text).toContain(`${LINE} (and 1 more, in Admin → Logs)`)
    })

    it('gives way to prices that are not updating and to an index outage', () => {
      const gap: BannerOut = { code: 'feed_gap', level: 'error', since_ms: 1_794_548_100_000 }
      expect(currentBanner(health(null, unread('stale')), 'open', bullionBanner)?.text).toMatch(
        /Bullion prices are not updating/,
      )
      expect(currentBanner(health(gap, unread('live')), 'open', bullionBanner)?.text).toMatch(
        /Feed is not delivering prices/,
      )
    })
  })

  it('still warns of an index outage, without dimming live bullion', () => {
    const gap: BannerOut = { code: 'feed_gap', level: 'error', since_ms: 1_794_548_100_000 }
    const b = currentBanner(health(gap, mcxStatus('live')), 'open', bullionBanner)
    expect(b?.text).toMatch(/Feed is not delivering prices/)
    expect(b?.stale).toBe(false)
  })

  it.each(['token_missing', 'token_expired'] as const)('keeps the %s banner first', (code) => {
    const b = currentBanner(
      health({ code, level: 'error', since_ms: null }, mcxStatus('closed')),
      'open',
      bullionBanner,
    )
    expect(b?.text).toContain('Admin → Upstox')
  })

  it('keeps the login banner first', () => {
    const login: BannerOut = { code: 'login_expired', level: 'error', since_ms: null }
    const b = currentBanner(health(login, mcxStatus('live')), 'open', bullionBanner)
    expect(b?.login).toBe(true)
  })
})

describe('a replayed day whose MCX file is gone (the bullion app)', () => {
  it('says so in bullion’s own words, not NIFTY’s', () => {
    const gone: BannerOut = { code: 'no_instruments', level: 'error', since_ms: null }
    const b = currentBanner(health(gone), 'open', bullionBanner)
    expect(b?.title).toBe('No instrument file')
    expect(b?.text).toMatch(/gold and silver contracts are not known/)
    expect(b?.text).not.toMatch(/NIFTY/)
  })
})
