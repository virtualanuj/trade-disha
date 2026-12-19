import { act, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'

import { useMarketStore } from '../core/state/store'
import { makeHealth, makeHello, makeQuote } from '../core/test/fixtures'
import { makeIndex } from '../modules/nse/test/fixtures'
import { APP } from './nse'
import { resetStores } from './test/modules'

/*
 * The NSE-only app's page (E77.9b): its own list of markets and connectors, against the
 * nse backend. No MCX tab, rate or panel, and no cTrader.
 */

// the chart draws on a canvas: a stub
vi.mock('../core/components/PriceChart/PriceChart', () => ({
  PriceChart: ({ side }: { side?: ReactNode }) => <div data-testid="price-chart">{side}</div>,
}))
// no socket in a test; the hello goes through the socket's own code
vi.mock('../core/api/ws', async (actual) => ({
  ...(await actual<typeof import('../core/api/ws')>()),
  MarketSocket: class {
    start = vi.fn()
    stop = vi.fn()
  },
}))

const { default: App } = await import('../core/App')
const { applyHello } = await import('../core/api/ws')

/** the Tools menu's entries, opened */
function toolNames(): string[] {
  fireEvent.click(screen.getByRole('button', { name: 'Tools' }))
  return screen.getAllByRole('menuitem').map((i) => i.textContent)
}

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

  it('says so when the server runs another app (E77.10)', () => {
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

  it('offers no cTrader in Tools', () => {
    render(<App app={APP} />)
    expect(toolNames()).toEqual(['Config', 'Data', 'Logs'])
  })
  it('filters the Logs drawer by its own packages (E77.9c)', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(new Response(JSON.stringify({ path: '', entries: [], more: false }))),
      ),
    )
    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('button', { name: 'Tools' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Logs' }))
    const select = await screen.findByRole('combobox', { name: 'Package' })
    expect(
      within(select)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['All packages', 'core', 'nse', 'macro', 'trade', 'upstox'])
    vi.unstubAllGlobals()
  })
})
