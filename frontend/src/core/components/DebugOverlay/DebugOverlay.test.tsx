import { act, render, screen, within } from '@testing-library/react'

import type { MetricsResponse } from '../../api/types'

const metrics: MetricsResponse = {
  last_1m: [
    { hop: 'src_to_in', n: 120, p50: 5, p95: 9, p99: 12, max: 20 },
    { hop: 'in_to_out', n: 120, p50: 3, p95: 12.4, p99: 20, max: 31 },
    { hop: 'recv_to_paint', n: 120, p50: 6, p95: 22.5, p99: 30, max: 40 },
    { hop: 'src_to_in_mcx', n: 40, p50: 20, p95: 35, p99: 40, max: 41 },
    { hop: 'in_to_out_mcx', n: 40, p50: 30, p95: 61, p99: 70, max: 80 },
    { hop: 'src_to_in_spot', n: 0, p50: 0, p95: 0, p99: 0, max: 0 },
    { hop: 'bullion_eval_lag', n: 3, p50: 20_100, p95: 20_400, p99: 20_400, max: 20_400 },
    { hop: 'loop_lag', n: 0, p50: 0, p95: 0, p99: 0, max: 0 },
  ],
  last_15m: [],
}
vi.mock('../../api/client', () => ({
  fetchMetrics: vi.fn(() => Promise.resolve(metrics)),
}))

const { DebugOverlay } = await import('./DebugOverlay')
const { fetchMetrics } = await import('../../api/client')

async function loaded() {
  await act(async () => {
    await Promise.resolve()
  })
}

describe('DebugOverlay', () => {
  it('has a section per market, each with its four hops; spot source is cTrader', async () => {
    render(<DebugOverlay />)
    await loaded()
    const mcx = screen.getByTestId('lat-section-mcx')
    expect(mcx).toHaveTextContent('MCX')
    const row = within(mcx).getByText('app ingest → WS sent').closest('tr')
    expect(row).toHaveTextContent('4030.061.070.050')
    expect(row).toHaveClass('text-bear')
    expect(within(mcx).getByText('Upstox → app (not budgeted)')).toBeInTheDocument()
    expect(within(mcx).getAllByRole('row')).toHaveLength(6) // heading, four hops, eval lag
    const spot = screen.getByTestId('lat-section-spot')
    expect(within(spot).getByText('cTrader → app (not budgeted)')).toBeInTheDocument()
    expect(within(spot).getAllByRole('row')).toHaveLength(5) // heading and four hops
    expect(screen.getByText('backend event-loop lag')).toBeInTheDocument()
  })

  it('shows how long after a minute close bullion is worked out, with no budget', async () => {
    render(<DebugOverlay />)
    await loaded()
    const mcx = screen.getByTestId('lat-section-mcx')
    const row = within(mcx).getByText('MCX close → bullion worked out (not budgeted)').closest('tr')
    expect(row).toHaveTextContent('3201002040020400—') // n, p50, p95, p99, no budget
    expect(row).not.toHaveClass('text-bear')
  })

  it('shows only the markets the app loads', async () => {
    // the NSE app: no MCX or spot hops
    vi.mocked(fetchMetrics).mockResolvedValueOnce({
      last_1m: metrics.last_1m.filter((h) => !/_(mcx|spot)$|bullion_eval_lag/.test(h.hop)),
      last_15m: [],
    })
    render(<DebugOverlay />)
    await loaded()
    expect(screen.getByTestId('lat-section-nse')).toBeInTheDocument()
    expect(screen.queryByTestId('lat-section-mcx')).toBeNull()
    expect(screen.queryByTestId('lat-section-spot')).toBeNull()
    expect(screen.getByText(/live recv \/ paint/)).not.toHaveTextContent('MCX')
    expect(screen.getByText('backend event-loop lag')).toBeInTheDocument()
  })
})
