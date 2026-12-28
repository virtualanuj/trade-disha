import { act, render, screen } from '@testing-library/react'

import { useMarketStore } from '../core/state/store'
import { makeHealth, makeHello, makeQuote } from '../core/test/fixtures'
import { makeMetal } from '../modules/bullion/test/fixtures'
import { APP } from './bullion'
import { resetStores } from './test/modules'
import { adminEntries, logPackages } from './test/page'

/*
 * The bullion-only app's page: its own list of markets and connectors, against
 * the bullion backend. It opens on GOLD; no NSE tab, rate or panel.
 */

// the chart draws on a canvas: a stub
vi.mock('../core/components/PriceChart/PriceChart', () => import('../core/test/PriceChart'))
// no socket in a test; the hello goes through the socket's own code
vi.mock('../core/api/ws', async (actual) =>
  (await import('../core/test/socket')).withoutSocket(await actual()),
)

const { default: App } = await import('../core/App')
const { applyHello } = await import('../core/api/ws')

describe('the bullion app’s page', () => {
  beforeEach(() => {
    resetStores()
    act(() => {
      applyHello(
        makeHello({
          health: makeHealth({ app: 'bullion', modules: ['bullion', 'macro', 'trade'] }),
          bullion: { metals: [makeMetal(), makeMetal({ metal: 'SILVER' })], ratio: null },
          quotes: [makeQuote()], // SENSEX: the backend has none here, but a stray one must not show
        }),
        APP.modules,
      )
      useMarketStore.setState({ ws: 'open' })
    })
  })

  it('opens on GOLD with the MCX tabs alone', () => {
    render(<App app={APP} />)
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
    expect(screen.getByRole('tablist', { name: 'Market' })).toHaveTextContent(/^MCXGOLDSILVER$/)
    expect(screen.queryByRole('tab', { name: /^NSE/ })).not.toBeInTheDocument()
    expect(screen.getByTestId('bullion-GOLD')).toBeInTheDocument()
    expect(screen.getByText('No option data for GOLD')).toBeInTheDocument() // MCX options
  })

  it('lists the metals on the strip, no index', () => {
    render(<App app={APP} />)
    expect(screen.getByTestId('rate-GOLD')).toBeInTheDocument()
    expect(screen.getByTestId('rate-SILVER')).toBeInTheDocument()
    expect(screen.queryByTestId('rate-NIFTY')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rate-SENSEX')).not.toBeInTheDocument()
  })

  it('offers Upstox and cTrader in Admin', () => {
    render(<App app={APP} />)
    expect(adminEntries()).toEqual([
      'Config',
      'Live Feeds',
      'Storage',
      'Logs',
      'Latency',
      'Ops',
      'App',
      'Upstox',
      'cTrader',
    ])
  })

  it('filters the Logs drawer by its own packages', async () => {
    render(<App app={APP} />)
    expect(await logPackages()).toEqual([
      'All packages',
      'core',
      'bullion',
      'macro',
      'trade',
      'upstox',
      'ctrader',
      'coinbase',
    ])
  })
})
