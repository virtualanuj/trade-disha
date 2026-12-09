import { act, render, screen, within } from '@testing-library/react'

import type { MetricsResponse } from '../../api/types'

const metrics: MetricsResponse = {
  last_1m: [
    { hop: 'src_to_in', n: 120, p50: 5, p95: 9, p99: 12, max: 20 },
    { hop: 'in_to_out', n: 120, p50: 3, p95: 12.4, p99: 20, max: 31 },
    { hop: 'recv_to_paint', n: 120, p50: 6, p95: 22.5, p99: 30, max: 40 },
    { hop: 'src_to_in_mcx', n: 40, p50: 20, p95: 35, p99: 40, max: 41 },
    { hop: 'in_to_out_mcx', n: 40, p50: 30, p95: 61, p99: 70, max: 80 },
    { hop: 'src_to_in_us', n: 0, p50: 0, p95: 0, p99: 0, max: 0 },
    { hop: 'bullion_eval_lag', n: 3, p50: 20_100, p95: 20_400, p99: 20_400, max: 20_400 },
    { hop: 'loop_lag', n: 0, p50: 0, p95: 0, p99: 0, max: 0 },
  ],
  last_15m: [],
}
vi.mock('../../api/client', () => ({
  fetchMetrics: vi.fn(() => Promise.resolve(metrics)),
}))

const { DebugOverlay, LatencyPeek } = await import('./DebugOverlay')

async function loaded() {
  await act(async () => {
    await Promise.resolve()
  })
}

describe('LatencyPeek (E27)', () => {
  it('shows p95 per hop against its budget, over budget in red', async () => {
    render(<LatencyPeek />)
    await loaded()
    const peek = screen.getByTestId('latency-peek')
    expect(peek).toHaveTextContent('app ingest → WS sent12.461.0—/ 50')
    expect(screen.getByTestId('lat-recv_to_paint-nse')).toHaveClass('text-bear') // 22.5 > 16
    const lag = screen.getByText('backend event-loop lag').closest('tr')
    expect(lag).toHaveTextContent('—') // no samples yet
    expect(screen.getByTestId('lat-loop_lag-nse')).not.toHaveClass('text-bear')
  })

  it('has a column each for NSE, MCX and US (enhancement 43)', async () => {
    render(<LatencyPeek />)
    await loaded()
    const head = screen.getByTestId('latency-peek').querySelector('thead')
    expect(head).toHaveTextContent('NSEMCXUSbudget')
    expect(screen.getByTestId('lat-in_to_out-mcx')).toHaveTextContent('61.0')
    expect(screen.getByTestId('lat-in_to_out-mcx')).toHaveClass('text-bear') // over 50
    expect(screen.getByTestId('lat-in_to_out-nse')).not.toHaveClass('text-bear')
    expect(screen.getByTestId('lat-src_to_in-mcx')).not.toHaveClass('text-bear') // no budget
    expect(screen.getByTestId('lat-src_to_in-us')).toHaveTextContent('—') // no US samples
    expect(screen.getByTestId('lat-loop_lag-mcx')).toHaveTextContent('') // shared: NSE column
  })
})

describe('DebugOverlay', () => {
  it('has a section per market, each with its four hops; US source is the exchange', async () => {
    render(<DebugOverlay />)
    await loaded()
    const mcx = screen.getByTestId('lat-section-mcx')
    expect(mcx).toHaveTextContent('MCX')
    const row = within(mcx).getByText('app ingest → WS sent').closest('tr')
    expect(row).toHaveTextContent('4030.061.070.050')
    expect(row).toHaveClass('text-bear')
    expect(within(mcx).getByText('Upstox → app (not budgeted)')).toBeInTheDocument()
    expect(within(mcx).getAllByRole('row')).toHaveLength(6) // heading, four hops, eval lag
    const us = screen.getByTestId('lat-section-us')
    expect(within(us).getByText('US exchange → app, IEX (not budgeted)')).toBeInTheDocument()
    expect(within(us).getAllByRole('row')).toHaveLength(5) // heading and four hops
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
})
