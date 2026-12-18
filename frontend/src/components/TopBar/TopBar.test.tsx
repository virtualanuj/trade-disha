import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ComponentProps } from 'react'

import type { BullionHealth } from '../../api/bullionTypes'
import type { HealthResponse } from '../../api/types'
import { BULLION } from '../../lib/bullion/module'
import { fmtTickAge, tickAgeColour } from '../../lib/format'
import { OPEN_DELAY_MS } from '../HoverCard/HoverCard'
import { UpstoxAccount } from '../UpstoxAccount/UpstoxAccount'
import { TopBar } from './TopBar'

const health: HealthResponse = {
  status: 'ok',
  app: 'tradedisha',
  version: '0.1.0',
  market_status: 'live',
  now_ms: 0,
  auth: 'not_required',
  ctrader: 'not_configured',
  feed: {
    state: 'connected',
    last_tick_ts: 1000,
    tick_age_ms: 100,
    reconnects: 0,
    subscribed: 44,
    provider: 'synthetic',
    limited: false,
  },
  connections: [],
  replay_day: null,
  feed_live: true,
  banner: null,
  serves_frontend: false,
  modules: ['nse', 'bullion', 'macro'],
}

const noop = () => undefined

/**
 * The bar as the page draws it: the Upstox login as its account control (E77.9), and on an
 * MCX tab bullion's market pill.
 */
function Bar({
  onLogout,
  bullionTab = false,
  ...props
}: ComponentProps<typeof TopBar> & {
  onLogout?: () => Promise<void>
  bullionTab?: boolean
}) {
  return (
    <TopBar
      {...props}
      account={<UpstoxAccount health={props.health} onLogout={onLogout} />}
      {...(bullionTab ? { pill: BULLION.market?.pill(props.health) } : {})}
    />
  )
}

describe('TopBar', () => {
  it('shows market status, feed provider and tick age', () => {
    render(
      <Bar
        health={health}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
      />,
    )
    expect(screen.getByTestId('market-pill')).toHaveTextContent('LIVE')
    const feed = screen.getByTestId('feed-pill')
    expect(feed).toHaveTextContent(/Feed\s*400ms/)
    expect(feed).not.toHaveTextContent('connected')
    expect(feed).toHaveAttribute('title', expect.stringContaining('synthetic feed, connected'))
    // no login pill (E70): the login shows only as the Login or Logout button
    expect(screen.getByRole('group', { name: 'Status' })).not.toHaveTextContent(/login/i)
    expect(screen.queryByRole('link', { name: 'Login' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Logout/ })).not.toBeInTheDocument()
  })

  it('shows the open tab’s tickers beside the status (E70)', () => {
    render(
      <Bar
        health={health}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
        tickers={<div role="group" aria-label="Tickers" />}
      />,
    )
    const status = screen.getByRole('group', { name: 'Status' })
    expect(status.nextElementSibling).toBe(screen.getByRole('group', { name: 'Tickers' }))
  })

  it('keeps the tick age a fixed width, so a changing number never moves what follows', () => {
    const bar = (now: number) => (
      <Bar
        health={health}
        ws="open"
        now={now}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
      />
    )
    const { rerender } = render(bar(1400))
    const age = () => screen.getByText(/^(\d+ms|[\d.]+s|\d+[mh])$/)
    expect(age()).toHaveTextContent('400ms')
    expect(age()).toHaveClass('w-[5ch]', 'tabular-nums')
    rerender(bar(13_400))
    expect(age()).toHaveTextContent('12.4s')
    expect(age()).toHaveClass('w-[5ch]', 'tabular-nums')
  })

  it.each([
    [null, '—'],
    [0, '0ms'],
    [999, '999ms'],
    [1_000, '1.0s'],
    [59_949, '59.9s'],
    [60_000, '1m'],
    [3_599_999, '59m'],
    [3_600_000, '1h'],
    [86_400_000, '24h'],
  ] as const)('writes a tick age of %s ms as %s, never wider than five', (ms, text) => {
    expect(fmtTickAge(ms)).toBe(text)
    expect(fmtTickAge(ms).length).toBeLessThanOrEqual(5)
  })

  it('takes the brand home to the dashboard, and puts the page tabs on the right', () => {
    const onView = vi.fn()
    render(
      <Bar
        health={health}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
        view="bank"
        onView={onView}
      />,
    )
    const home = screen.getByRole('link', { name: 'TradeDisha' })
    expect(home).toHaveAttribute('href', '/')
    fireEvent.click(home)
    expect(onView).toHaveBeenCalledWith('dashboard')

    // the tabs come after the status strip, with the tools
    const status = screen.getByRole('group', { name: 'Status' })
    const pages = screen.getByRole('navigation', { name: 'Pages' })
    const theme = screen.getByRole('button', { name: 'Switch to light theme' })
    const follows = (a: Element, b: Element) =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
    expect(follows(status, pages)).toBe(true)
    expect(follows(pages, theme)).toBe(true)
  })

  it('puts Logout last, after the tools, and offers the theme by name', () => {
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
        view="dashboard"
        onView={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    const buttons = screen.getAllByRole('button')
    expect(buttons.at(-1)).toHaveTextContent('Logout')
    expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Status' })).not.toHaveTextContent(/login/i)
  })

  it('spells out a feed state other than connected', () => {
    const down: HealthResponse = { ...health, feed: { ...health.feed, state: 'disconnected' } }
    render(
      <Bar
        health={down}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
      />,
    )
    expect(screen.getByTestId('feed-pill')).toHaveTextContent('Feed: disconnected')
    expect(screen.getByTestId('feed-pill')).toHaveClass('text-bear')
  })

  it('says when the broker refused the socket for its connection limit', () => {
    const feed = { ...health.feed, state: 'disconnected' as const, provider: 'upstox' }
    const refused: HealthResponse = { ...health, feed: { ...feed, limited: true } }
    const props = {
      ws: 'open',
      now: 1400,
      lastTickTs: 1000,
      theme: 'dark',
      onToggleTheme: noop,
    } as const
    const { rerender } = render(<Bar health={refused} {...props} />)
    expect(screen.getByTestId('feed-pill')).toHaveAttribute(
      'title',
      expect.stringContaining('upstox refused the socket: its connection limit'),
    )
    rerender(<Bar health={{ ...health, feed }} {...props} />)
    expect(screen.getByTestId('feed-pill').getAttribute('title')).not.toContain('limit')
  })

  it('reports a dropped backend socket', () => {
    render(
      <Bar
        health={health}
        ws="closed"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
      />,
    )
    expect(screen.getByTestId('feed-pill')).toHaveTextContent('disconnected, retrying')
  })

  it('offers the Upstox login when the live feed has no valid login', () => {
    render(
      <Bar
        health={{ ...health, auth: 'missing' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
      />,
    )
    const login = screen.getByRole('link', { name: 'Login' })
    expect(login).toHaveAttribute('href', '/api/auth/login')
    expect(login.parentElement?.lastElementChild).toBe(login)
  })

  it('shows a valid login as a green Logout instead of Login (E70)', () => {
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    expect(screen.queryByRole('link', { name: 'Login' })).not.toBeInTheDocument()
    const logout = screen.getByRole('button', { name: 'Logout' })
    expect(logout).toHaveClass('text-bull', 'border-bull')
    fireEvent.click(logout) // asking to confirm: amber, not green
    expect(logout).toHaveClass('text-warn')
    expect(logout).not.toHaveClass('text-bull')
  })

  it('offers Login again once the login has expired', () => {
    render(
      <Bar
        health={{ ...health, auth: 'expired' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    expect(screen.getByRole('link', { name: 'Login' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Logout' })).not.toBeInTheDocument()
  })

  it('logs out after a confirm and waits for the server', async () => {
    let finish: () => void = noop
    const onLogout = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    )
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={onLogout}
      />,
    )
    const button = screen.getByRole('button', { name: 'Logout' })
    expect(button.parentElement?.lastElementChild).toBe(button)
    fireEvent.click(button)
    expect(onLogout).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm logout?' }))
    expect(onLogout).toHaveBeenCalledOnce()
    expect(screen.getByRole('button', { name: 'Logging out…' })).toBeDisabled()
    await act(async () => {
      finish()
      await Promise.resolve()
    })
    expect(screen.getByRole('button', { name: 'Logout' })).toBeEnabled()
  })

  it('shows why a logout failed', async () => {
    const onLogout = vi.fn(() => Promise.reject(new Error('Upstox is down')))
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={onLogout}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Logout' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm logout?' }))
    expect(await screen.findByText('Upstox is down')).toBeInTheDocument()
  })

  it('offers no logout without a valid login or a handler', () => {
    const { rerender } = render(
      <Bar
        health={{ ...health, auth: 'missing' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Logout' })).not.toBeInTheDocument()
    rerender(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Logout' })).not.toBeInTheDocument()
  })

  it('colours tick age green, amber, red', () => {
    expect(tickAgeColour(500)).toBe('text-bull')
    expect(tickAgeColour(5000)).toBe('text-warn')
    expect(tickAgeColour(20_000)).toBe('text-bear')
    expect(tickAgeColour(null)).toBe('text-fg-muted')
  })

  it('notes the panels minimised on the Dashboard tab, with no Restore (E71)', () => {
    const bar = (hidden: string[], view: 'dashboard' | 'bank' = 'dashboard') => (
      <Bar
        health={health}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
        view={view}
        onView={noop}
        hiddenPanels={hidden}
      />
    )
    const { rerender } = render(bar([]))
    expect(screen.queryByTestId('hidden-panels')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Restore/ })).not.toBeInTheDocument()

    rerender(bar(['Price chart', 'Headlines']))
    const badge = screen.getByTestId('hidden-panels')
    expect(badge).toHaveTextContent('2')
    expect(badge).toHaveAttribute('title', '2 panels minimised: Price chart, Headlines')
    expect(screen.getByRole('button', { name: /Dashboard/ })).toContainElement(badge)
    rerender(bar(['Signal'], 'bank')) // seen from another page too
    expect(screen.getByTestId('hidden-panels')).toHaveAttribute(
      'title',
      '1 panel minimised: Signal',
    )
    expect(screen.queryByRole('button', { name: /Restore/ })).not.toBeInTheDocument()
  })

  it('has no Headlines button: minimised, they wait in the right-hand strip (E72)', () => {
    render(
      <Bar
        health={health}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
        view="dashboard"
        onView={noop}
        hiddenPanels={['Headlines']}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Headlines' })).not.toBeInTheDocument()
  })

  it('switches between the dashboard, the bank and the trades page', () => {
    const onView = vi.fn()
    const base = {
      health,
      ws: 'open' as const,
      now: 1400,
      lastTickTs: 1000,
      theme: 'dark' as const,
      onToggleTheme: noop,
      onView,
      openTradeCount: 2,
    }
    const { rerender } = render(<Bar {...base} view="dashboard" />)
    const pages = within(screen.getByRole('navigation', { name: 'Pages' }))
    expect(pages.getByRole('button', { name: 'Dashboard' })).toHaveAttribute('aria-pressed', 'true')
    const trades = pages.getByRole('button', { name: /Trades/ })
    expect(trades).toHaveTextContent('Trades2')
    expect(within(trades).getByTitle('2 open paper trades')).toHaveTextContent('2')
    fireEvent.click(pages.getByRole('button', { name: /Trades/ }))
    expect(onView).toHaveBeenLastCalledWith('trades')

    rerender(<Bar {...base} view="trades" />)
    expect(pages.getByRole('button', { name: 'Trades' })).toHaveAttribute('aria-pressed', 'true')
    expect(pages.getByRole('button', { name: 'Dashboard' })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
    fireEvent.click(pages.getByRole('button', { name: /Bank/ }))
    expect(onView).toHaveBeenLastCalledWith('bank')
  })

  describe('NSE and MCX keep different hours', () => {
    const closedNse: HealthResponse = { ...health, market_status: 'closed', feed_live: false }
    const pill = (h: HealthResponse & BullionHealth, bullionTab = false, lastTickTs = 1000) =>
      render(
        <Bar
          health={h}
          ws="open"
          now={60_000}
          lastTickTs={lastTickTs}
          bullionTab={bullionTab}
          theme="dark"
          onToggleTheme={noop}
        />,
      )

    it('does not turn the feed red when the index is quiet because NSE has closed', () => {
      pill(closedNse)
      expect(screen.getByTestId('feed-pill')).toHaveClass('text-fg-muted')
      expect(screen.getByTestId('feed-pill')).not.toHaveClass('text-bear')
    })

    it('still turns it red when the index goes quiet during the session', () => {
      pill({ ...health, feed_live: false })
      expect(screen.getByTestId('feed-pill')).toHaveClass('text-bear')
    })

    it('measures MCX ticks and shows MCX status on the BULLION tab', () => {
      pill({ ...closedNse, bullion: { status: 'live', since_ms: null } }, true, 59_500)
      expect(screen.getByTestId('feed-pill')).toHaveClass('text-bull')
      expect(screen.getByTestId('market-pill')).toHaveTextContent('MCX LIVE')
      expect(screen.getByTestId('market-pill')).toHaveClass('text-bull')
    })

    it('turns bullion red when MCX is open but its ticks stop', () => {
      pill({ ...closedNse, bullion: { status: 'stale', since_ms: 1000 } }, true, 1000)
      expect(screen.getByTestId('feed-pill')).toHaveClass('text-bear')
    })

    it('mutes bullion once MCX has closed', () => {
      pill({ ...closedNse, bullion: { status: 'closed', since_ms: null } }, true, 1000)
      expect(screen.getByTestId('feed-pill')).toHaveClass('text-fg-muted')
      expect(screen.getByTestId('market-pill')).toHaveTextContent('MCX CLOSED')
    })
  })
})

describe('TopBar hover cards (E27)', () => {
  const bar = (view: 'dashboard' | 'trades') =>
    render(
      <Bar
        health={health}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
        view={view}
        onView={noop}
        tradesPeek={<div data-testid="trades-peek" />}
      />,
    )
  const hover = (el: Element) => {
    fireEvent.mouseEnter(el)
    act(() => {
      vi.advanceTimersByTime(OPEN_DELAY_MS)
    })
  }

  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('previews the open trades on the Trades tab, but not on the Trades page', () => {
    const { unmount } = bar('dashboard')
    hover(screen.getByRole('button', { name: /Trades/ }))
    expect(screen.getByRole('tooltip', { name: 'Open trades' })).toContainElement(
      screen.getByTestId('trades-peek'),
    )
    unmount()
    bar('trades')
    hover(screen.getByRole('button', { name: /Trades/ }))
    expect(screen.queryByTestId('trades-peek')).not.toBeInTheDocument()
  })
})
