import { render, screen } from '@testing-library/react'

import type { BannerOut } from '../../api/types'
import { makeHealth } from '../../test/fixtures'
import { currentBanner } from './banner'
import { StatusBanner } from './StatusBanner'

const health = (banner: BannerOut | null) => makeHealth({ feed_live: banner === null, banner })

describe('StatusBanner', () => {
  it('shows nothing when all is well', () => {
    const { container } = render(<StatusBanner banner={currentBanner(health(null), 'open')} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('says since when the data is stale during a feed outage', () => {
    const b = currentBanner(
      health({ code: 'feed_gap', level: 'error', since_ms: 1_794_548_100_000 }),
      'open',
    )
    render(<StatusBanner banner={b} />)
    const el = screen.getByRole('alert')
    expect(el).toHaveTextContent(
      /Feed is not delivering prices.*last known data from \d\d:\d\d:\d\d/,
    )
    expect(b?.stale).toBe(true)
  })

  it('offers the login when it is missing or expired', () => {
    render(
      <StatusBanner
        banner={currentBanner(
          health({ code: 'login_expired', level: 'error', since_ms: null }),
          'open',
        )}
      />,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('expired')
    expect(screen.getByRole('link', { name: 'Login' })).toHaveAttribute('href', '/api/auth/login')
  })

  it.each([
    ['token_missing', 'No Analytics Token is saved'],
    ['token_expired', 'Upstox no longer takes the Analytics Token'],
  ] as const)('points %s to Admin, with no Login', (code, words) => {
    const b = currentBanner(health({ code, level: 'error', since_ms: null }), 'open')
    render(<StatusBanner banner={b} />)
    expect(screen.getByRole('alert')).toHaveTextContent(words)
    expect(screen.getByRole('alert')).toHaveTextContent('Admin → Upstox')
    expect(screen.queryByRole('link', { name: 'Login' })).not.toBeInTheDocument()
    expect(b?.stale).toBe(true)
  })

  it('treats a closed market as information, not an error', () => {
    const b = currentBanner(
      health({ code: 'market_closed', level: 'info', since_ms: null }),
      'open',
    )
    render(<StatusBanner banner={b} />)
    expect(screen.getByRole('status')).toHaveTextContent(/market closed/i)
    expect(b?.stale).toBe(false)
  })

  it('makes a closed market hard to miss: a titled, amber band', () => {
    const b = currentBanner(
      health({ code: 'market_closed', level: 'info', since_ms: null }),
      'open',
    )
    render(<StatusBanner banner={b} />)
    const el = screen.getByRole('status')
    expect(el).toHaveClass('bg-warn/15')
    expect(el).toHaveClass('text-sm')
    expect(screen.getByText('NSE market closed')).toHaveClass('font-semibold')
    expect(el).toHaveTextContent(/09:15 to 15:30 IST/)
  })

  it('says that the contracts of a replayed day are not known, without dimming its index', () => {
    const b = currentBanner(
      health({ code: 'no_instruments', level: 'error', since_ms: null }),
      'open',
    )
    render(<StatusBanner banner={b} />)
    expect(screen.getByRole('alert')).toHaveTextContent(
      /No instrument file.*contracts are not known.*no signals/,
    )
    expect(b?.stale).toBe(false)
  })

  it('puts a lost backend connection above everything else', () => {
    const b = currentBanner(health(null), 'closed')
    expect(b?.text).toMatch(/Lost connection to the TradeDisha backend/)
    expect(b?.stale).toBe(true)
  })

  it('keeps the lost connection showing while it tries again', () => {
    // each retry is "connecting": the data on screen is still the last known
    const b = currentBanner(health(null), 'connecting')
    expect(b?.text).toMatch(/Lost connection to the TradeDisha backend/)
    expect(b?.stale).toBe(true)
    expect(currentBanner(null, 'connecting')).toBeNull() // the first load: nothing shown yet
  })

  it("says when the server runs another app than the page's", () => {
    const login: BannerOut = { code: 'login_missing', level: 'error', since_ms: null }
    const b = currentBanner({ ...health(login), app: 'bullion' }, 'open', undefined, 'nse')
    expect(b?.level).toBe('error')
    expect(b?.text).toBe(
      "This page is the nse app's, but the server runs the bullion app: open that app's page, or run make dev APP=bullion.",
    )
    // the same app: the server's own banner as before
    expect(currentBanner(health(login), 'open', undefined, 'full')?.login).toBe(true)
    // a lost connection still comes first
    expect(
      currentBanner({ ...health(null), app: 'bullion' }, 'closed', undefined, 'nse')?.text,
    ).toMatch(/Lost connection/)
  })
})
