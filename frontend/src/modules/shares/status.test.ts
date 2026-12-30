import type { HealthResponse } from '../../core/api/types'
import type { Banner } from '../../core/components/StatusBanner/banner'
import { makeHealth } from '../../core/test/fixtures'
import { sharesBanner, sharesPill, sharesShut } from './status'
import type { SharesHealth, SharesStatusOut } from './types'

/* The Shares tab's own session, beside another market's or alone. */

const health = (
  status: SharesStatusOut['status'],
  over: Partial<HealthResponse> = {},
  session: SharesStatusOut['session'] = null,
): HealthResponse & SharesHealth => ({
  ...makeHealth(over),
  shares: { status, since_ms: null, reason: null, session },
})
const SERVER: Banner = { level: 'error', text: 'the server’s', stale: true, login: false }

describe('sharesPill', () => {
  it.each([
    ['live', 'live', true],
    ['stale', 'live', true], // an open market gone quiet: the feed's age turns red
    ['closed', 'closed', false],
    ['holiday', 'holiday', false],
  ] as const)('reads %s as %s', (status, shown, expected) => {
    expect(sharesPill(health(status))).toMatchObject({ status: shown, ticksExpected: expected })
  })

  it('knows nothing without shares', () => {
    expect(sharesPill(makeHealth()).status).toBeUndefined()
    expect(sharesShut(makeHealth())).toBe(false)
  })
})

describe('sharesBanner', () => {
  it('is none while live, whatever another market’s feed does', () => {
    const gap = { banner: { code: 'feed_gap', level: 'error', since_ms: 1 } } as const
    expect(sharesBanner(health('live', gap), SERVER)).toBeNull()
  })

  it.each(['login_missing', 'token_expired', 'feed_not_started'] as const)(
    'puts %s first: there is no feed at all',
    (code) => {
      const h = health('stale', { banner: { code, level: 'error', since_ms: null } })
      expect(sharesBanner(h, SERVER)).toBe(SERVER)
    },
  )

  it('dims the prices of an open market gone quiet, not of a closed one', () => {
    expect(sharesBanner(health('stale'), null)).toMatchObject({ level: 'error', stale: true })
    expect(sharesBanner(health('closed'), null)).toMatchObject({ level: 'info', stale: false })
  })

  it('leaves the server’s words while the shares are not loaded', () => {
    const h = health(null, { banner: { code: 'feed_gap', level: 'error', since_ms: null } })
    expect(sharesBanner(h, SERVER)).toBe(SERVER)
  })

  it('says why a replayed day has no shares', () => {
    const h = health(null, { banner: { code: 'no_instruments', level: 'error', since_ms: null } })
    expect(sharesBanner(h, SERVER)).toMatchObject({
      title: 'No instrument file',
      text: expect.stringContaining('its shares are not known') as string,
      stale: false,
    })
  })

  it.each([
    ['opening_limits', 'Opening auction'],
    ['closing', 'Closing auction'],
    ['closing_match', 'Closing auction'],
    ['post_close', 'After the close'],
    ['overnight', 'NSE closed'],
  ] as const)('names the session around the day’s trading: %s', (session, title) => {
    expect(sharesBanner(health('closed', {}, session), null)).toMatchObject({ title })
  })
})
