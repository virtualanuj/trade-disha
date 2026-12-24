import { act, render, screen } from '@testing-library/react'

import { NO_FILTERS, useTradeStore } from '../../store'
import { soldLot } from '../../test/fixtures'
import { ShareAnalytics } from './ShareAnalytics'

const LOTS = [
  soldLot({ net: 500 }),
  soldLot({ id: 'l2', net: -120, intraday: true, days_held: 0 }),
  soldLot({ id: 'l3', symbol: 'TCS', net: 300 }),
]

function setup(closed = LOTS) {
  const load = vi.fn().mockResolvedValue({ orders: [], fills: {}, closed })
  const { container } = render(<ShareAnalytics revision={0} load={load} />)
  return { load, container }
}

beforeEach(() => {
  useTradeStore.setState({ filters: NO_FILTERS })
})

describe('the shares sold, a group of their own on the Analytics tab', () => {
  it('has their net, hit rate and charges, by how they were charged and by share', async () => {
    setup()
    expect(await screen.findByTestId('summary-shares-net')).toHaveTextContent('+₹680')
    expect(screen.getByTestId('summary-shares-hit')).toHaveTextContent('67%2 won · 1 lost')
    expect(screen.getByTestId('summary-shares-charges')).toHaveTextContent('−₹285')
    expect(screen.getByTestId('sold-by-Delivery')).toHaveTextContent('2100%+₹800')
    expect(screen.getByTestId('sold-by-Intraday')).toHaveTextContent('10%−₹120')
    expect(screen.getAllByTestId(/^sold-in-/).map((r) => r.dataset.testid)).toEqual([
      'sold-in-RELIANCE',
      'sold-in-TCS',
    ])
  })

  it('takes the dates of the page’s filters, by the day sold', async () => {
    const { load } = setup()
    await screen.findByTestId('summary-shares-net')
    act(() => {
      useTradeStore.getState().setFilters({ from: '2026-12-01' })
    })
    expect(load).toHaveBeenLastCalledWith({ from: '2026-12-01', to: '' }, expect.any(AbortSignal))
  })

  it('is left out while a market, an exit or a fill is picked: shares have none of them', async () => {
    const { container } = setup()
    await screen.findByTestId('summary-shares-net')
    act(() => {
      useTradeStore.getState().setFilters({ market: 'NIFTY' })
    })
    expect(container).toBeEmptyDOMElement()
  })

  it('shows nothing with none sold', async () => {
    const { container, load } = setup([])
    await act(async () => {
      await Promise.resolve()
    })
    expect(load).toHaveBeenCalled()
    expect(container).toBeEmptyDOMElement()
  })
})
