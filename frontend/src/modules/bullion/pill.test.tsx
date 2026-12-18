import { render, screen } from '@testing-library/react'
import type { ComponentProps } from 'react'

import type { HealthResponse } from '../../core/api/types'
import { TopBar } from '../../core/components/TopBar/TopBar'
import { BULLION } from './module'
import type { BullionHealth } from './types'

/* Bullion's market pill in the top bar: MCX keeps its own hours (E77.9b: the module's) */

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

/** the bar as the page draws it; on an MCX tab with bullion's market pill */
function Bar({
  bullionTab = false,
  ...props
}: ComponentProps<typeof TopBar> & { bullionTab?: boolean }) {
  return <TopBar {...props} {...(bullionTab ? { pill: BULLION.market?.pill(props.health) } : {})} />
}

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
