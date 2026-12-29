import { act, render, screen } from '@testing-library/react'

import { useMarketStore } from '../core/state/store'
import { makeHealth, makeHello, makeQuote } from '../core/test/fixtures'
import { makeIndex } from '../modules/nse/test/fixtures'
import { APP } from './nse'
import { resetStores } from './test/modules'
import { adminEntries, logPackages } from './test/page'

/*
 * The NSE-only app's page: its own list of markets and connectors, against the
 * nse backend. No MCX tab, rate or panel, and no cTrader.
 */

// the chart draws on a canvas: a stub
vi.mock('../core/components/PriceChart/PriceChart', () => import('../core/test/PriceChart'))
// no socket in a test; the hello goes through the socket's own code
vi.mock('../core/api/ws', async (actual) =>
  (await import('../core/test/socket')).withoutSocket(await actual()),
)

const { default: App } = await import('../core/App')
const { applyHello } = await import('../core/api/ws')

describe('the NSE app’s page', () => {
  beforeEach(() => {
    resetStores()
    act(() => {
      applyHello(
        makeHello({
          health: makeHealth({ app: 'nse', modules: ['nse', 'macro', 'trade'] }),
          instruments: [makeIndex()],
          // the backend's quotes carry no metal here, but a stray one must not show
          quotes: [makeQuote({ name: 'XAUUSD', ltp: 2_600 })],
        }),
        APP.modules,
      )
      useMarketStore.setState({ ws: 'open' })
    })
  })

  it('opens on NIFTY with the NSE tabs alone', () => {
    render(<App app={APP} />)
    expect(useMarketStore.getState().selectedIndex).toBe('NIFTY')
    expect(screen.getByRole('tablist', { name: 'Market' })).toHaveTextContent(/^NSENIFTY$/)
    expect(screen.queryByRole('tab', { name: /^MCX/ })).not.toBeInTheDocument()
  })

  it('lists NIFTY and SENSEX on the strip, no metal and no spot price', () => {
    render(<App app={APP} />)
    expect(screen.getByTestId('rate-NIFTY')).toBeInTheDocument()
    expect(screen.getByTestId('rate-SENSEX')).toBeInTheDocument()
    expect(screen.queryByTestId('rate-GOLD')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rate-XAUUSD')).not.toBeInTheDocument()
  })

  it('says so when the server runs another app', () => {
    act(() => {
      useMarketStore.setState({
        health: makeHealth({ app: 'full', modules: ['nse', 'bullion', 'macro'] }),
      })
    })
    render(<App app={APP} />)
    expect(screen.getByRole('alert')).toHaveTextContent(
      "This page is the nse app's, but the server runs the full app",
    )
  })

  it('offers Upstox in Admin, and no cTrader', () => {
    render(<App app={APP} />)
    // the trades are here, the shares are not: no menu of the shares' panes
    expect(screen.queryByRole('button', { name: 'Equity' })).not.toBeInTheDocument()
    expect(adminEntries()).toEqual([
      'Config',
      'Live Feeds',
      'Storage',
      'Logs',
      'Latency',
      'Ops',
      'App',
      'Upstox',
    ])
  })

  it('filters the Logs drawer by its own packages', async () => {
    render(<App app={APP} />)
    expect(await logPackages()).toEqual(['All packages', 'core', 'nse', 'macro', 'trade', 'upstox'])
  })
})
