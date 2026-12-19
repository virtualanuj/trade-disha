import { act, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'

import { useMarketStore } from '../core/state/store'
import { makeHealth, makeHello, makeQuote } from '../core/test/fixtures'
import { makeMetal } from '../modules/bullion/test/fixtures'
import { APP } from './bullion'
import { resetStores } from './test/modules'

/*
 * The bullion-only app's page (E77.9b): its own list of markets and connectors, against
 * the bullion backend. It opens on GOLD; no NSE tab, rate or panel.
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

  it('offers cTrader in Tools', () => {
    render(<App app={APP} />)
    expect(toolNames()).toEqual(['Config', 'Data', 'Logs', 'cTrader'])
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
    ).toEqual(['All packages', 'core', 'bullion', 'macro', 'trade', 'upstox', 'ctrader'])
    vi.unstubAllGlobals()
  })
})
