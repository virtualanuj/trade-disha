import { act, fireEvent, render, screen, within } from '@testing-library/react'

import type { HopOut, MetricsResponse } from '../../api/types'
import { clientLatency } from '../../lib/latency'
import { LatencyDrawer } from './LatencyDrawer'

const hop = (name: string, n: number, p50: number, p95: number, p99: number): HopOut => ({
  hop: name,
  n,
  p50,
  p95,
  p99,
  max: p99 + 1,
})

const metrics: MetricsResponse = {
  last_1m: [
    hop('src_to_in', 1200, 5, 9, 12),
    hop('in_to_out', 1200, 3, 12.4, 20),
    hop('out_to_recv', 1100, 1, 2, 3),
    hop('recv_to_paint', 1100, 6, 9, 14),
    hop('src_to_in_mcx', 40, 20, 35, 40),
    hop('in_to_out_mcx', 40, 30, 61, 70),
    hop('out_to_recv_mcx', 0, 0, 0, 0),
    hop('recv_to_paint_mcx', 0, 0, 0, 0),
    hop('src_to_in_spot', 0, 0, 0, 0),
    hop('bullion_eval_lag', 3, 20_100, 20_400, 20_400),
    hop('loop_lag', 60, 0.4, 1.2, 2),
  ],
  last_15m: [hop('in_to_out', 9000, 4, 30, 44), hop('loop_lag', 900, 0.5, 2.5, 3)],
}

async function open(ask = vi.fn(() => Promise.resolve(metrics))) {
  render(<LatencyDrawer onClose={vi.fn()} ask={ask} />)
  await act(async () => {
    await Promise.resolve()
  })
  return ask
}

describe('LatencyDrawer', () => {
  it('is a drawer like the other Admin panes', async () => {
    await open()
    expect(screen.getByRole('dialog', { name: 'Latency' })).toBeInTheDocument()
  })

  it('adds the three budgeted hops up per market and says how each stands', async () => {
    await open()
    const nse = screen.getByTestId('latency-card-nse')
    expect(nse).toHaveTextContent('NSE')
    expect(nse).toHaveTextContent('23.4') // 12.4 + 2 + 9; the source's 9 is not counted
    expect(nse).toHaveTextContent('Within budget')
    const mcx = screen.getByTestId('latency-card-mcx')
    expect(mcx).toHaveTextContent('61.0')
    expect(mcx).toHaveTextContent('Over budget') // the app's hop is past its own 50 ms
    expect(mcx).toHaveTextContent('without network, browser: no samples')
    expect(screen.getByTestId('latency-card-spot')).toHaveTextContent('No samples')
    expect(screen.queryByTestId('latency-card-shares')).not.toBeInTheDocument() // not loaded
  })

  it("lists a market's hops in the order a price travels, red past the budget", async () => {
    await open()
    const mcx = screen.getByTestId('latency-mcx')
    const rows = within(mcx).getAllByRole('row').slice(1)
    expect(rows.map((r) => r.getAttribute('data-testid'))).toEqual([
      'latency-hop-src_to_in',
      'latency-hop-in_to_out',
      'latency-hop-out_to_recv',
      'latency-hop-recv_to_paint',
      'latency-hop-bullion_eval_lag',
    ])
    const app = within(mcx).getByTestId('latency-hop-in_to_out')
    expect(app).toHaveTextContent('Apptick taken in → frame sent4030.061.070.071.050')
    expect(app).toHaveClass('text-bear')
    const source = within(mcx).getByTestId('latency-hop-src_to_in')
    expect(source).toHaveTextContent('Upstox')
    expect(source).toHaveTextContent('none') // no budget
    expect(source).not.toHaveClass('text-bear')
    expect(within(screen.getByTestId('latency-spot')).getByText('cTrader')).toBeInTheDocument()
    // a lag of seconds reads with its thousands apart
    expect(within(mcx).getByTestId('latency-hop-bullion_eval_lag')).toHaveTextContent('20,100')
    // no samples: dashes, not zeros
    expect(within(mcx).getByTestId('latency-hop-out_to_recv')).toHaveTextContent('0————20')
  })

  it("shows the app's event-loop lag apart from the markets", async () => {
    await open()
    expect(
      within(screen.getByTestId('latency-app')).getByTestId('latency-hop-loop_lag'),
    ).toHaveTextContent('Appevent-loop lag600.41.22.03.020')
  })

  it('switches to the last 15 minutes', async () => {
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Last 15 minutes' }))
    expect(screen.getByRole('button', { name: 'Last 15 minutes' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    const nse = screen.getByTestId('latency-nse')
    expect(within(nse).getByTestId('latency-hop-in_to_out')).toHaveTextContent('9,000')
    // the markets shown are still the app's, though this list names fewer
    expect(screen.getByTestId('latency-mcx')).toBeInTheDocument()
  })

  it("shows this browser's newest frame", async () => {
    clientLatency.latest.nse = { out_to_recv: 2, recv_to_paint: 5 }
    await open()
    const row = within(screen.getByTestId('latency-browser')).getByText('NSE').closest('tr')
    expect(row).toHaveTextContent('NSE2.05.0')
    clientLatency.latest.nse = { out_to_recv: null, recv_to_paint: null }
  })

  it('reads again every 2 seconds, and stops when closed', async () => {
    vi.useFakeTimers()
    const ask = vi.fn(() => Promise.resolve(metrics))
    const { unmount } = render(<LatencyDrawer onClose={vi.fn()} ask={ask} />)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000)
    })
    expect(ask).toHaveBeenCalledTimes(3)
    unmount()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000)
    })
    expect(ask).toHaveBeenCalledTimes(3)
    vi.useRealTimers()
  })

  it('says why when the figures cannot be read', async () => {
    await open(vi.fn(() => Promise.reject(new Error('503 Service Unavailable'))))
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Could not read the latency figures: 503 Service Unavailable',
    )
    expect(screen.queryByTestId('latency-summary')).not.toBeInTheDocument()
  })
})
