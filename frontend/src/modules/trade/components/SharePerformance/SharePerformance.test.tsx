import { fireEvent, render, screen, within } from '@testing-library/react'

import { stubFetch } from '../../../../core/test/fetch'
import { makePerformance } from '../../test/fixtures'
import { SharePerformance } from './SharePerformance'
import { SharePerformanceDrawer } from './SharePerformanceDrawer'

const shown = { failed: null, range: '3M', onRange: () => undefined } as const

describe('SharePerformance', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('shows the return beside the index, and what the shares are worth and made', () => {
    render(<SharePerformance data={makePerformance()} {...shown} />)
    const figures = screen.getByTestId('performance-figures')
    expect(figures).toHaveTextContent('Return−1.00%Nifty 50 +10.00%')
    expect(figures).toHaveTextContent('Largest fall−10.00%')
    expect(figures).toHaveTextContent('Worth now₹990')
    expect(figures).toHaveTextContent('Money put in₹1,010')
    expect(figures).toHaveTextContent('Unrealised−₹10')
    expect(figures).toHaveTextContent('Dividends₹25')
    expect(screen.getByText(/On record since 21\/12\/2026/)).toBeInTheDocument()
    const chart = screen.getByRole('img', { name: /Portfolio and Nifty 50/ })
    // both lines, each named at its end with its last known value
    expect(chart.querySelectorAll('path')).toHaveLength(2)
    expect(chart).toHaveTextContent('Portfolio −1.00%')
    expect(chart).toHaveTextContent('Nifty 50 +10.00%')
  })

  it('lists the days as a table, the latest first', () => {
    render(<SharePerformance data={makePerformance()} {...shown} />)
    const rows = within(screen.getByRole('table')).getAllByRole('row')
    expect(rows.map((r) => r.textContent)).toEqual([
      'DayWorthPortfolioNifty 50',
      '23/12/2026₹990−1.00%—',
      '22/12/2026₹1,100+10.00%+10.00%',
      '21/12/2026₹1,0000.00%0.00%',
    ])
  })

  it('reads out the day under the pointer', () => {
    render(<SharePerformance data={makePerformance()} {...shown} />)
    const chart = screen.getByRole('img')
    chart.getBoundingClientRect = () => new DOMRect(0, 0, 760, 280)
    fireEvent.mouseMove(chart, { clientX: 350 })
    expect(screen.getByTestId('return-at')).toHaveTextContent(
      '22/12/2026 · Portfolio +10.00% · Nifty 50 +10.00%',
    )
    fireEvent.mouseLeave(chart)
    expect(screen.getByTestId('return-at')).toHaveTextContent('Since the first day shown')
  })

  it('has one line and no index where there is none', () => {
    const points = makePerformance().points.map((p) => ({ ...p, benchmark_pct: null }))
    render(
      <SharePerformance
        data={makePerformance({ benchmark: '', benchmark_pct: null, points })}
        {...shown}
      />,
    )
    expect(screen.getByRole('img').querySelectorAll('path')).toHaveLength(1)
    expect(screen.getByTestId('performance-figures')).not.toHaveTextContent('Nifty')
  })

  it('says so before the first evening, in days without one, and when it fails', () => {
    const none = makePerformance({ points: [], first_day: null })
    const { rerender } = render(<SharePerformance data={none} {...shown} />)
    expect(screen.getByTestId('performance-none')).toHaveTextContent(/Nothing on record yet/)
    rerender(<SharePerformance data={makePerformance({ points: [] })} {...shown} />)
    expect(screen.getByTestId('performance-none')).toHaveTextContent('No evening in these days.')
    rerender(<SharePerformance data={null} {...shown} failed="shares are not loaded" />)
    expect(screen.getByRole('alert')).toHaveTextContent('shares are not loaded')
  })
})

describe('SharePerformanceDrawer', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('asks for the days chosen, again when they change, and remembers the choice', async () => {
    const asked = stubFetch(makePerformance())
    const { unmount } = render(<SharePerformanceDrawer onClose={() => undefined} />)
    expect(await screen.findByTestId('performance-figures')).toBeInTheDocument()
    expect(asked[0]?.path).toMatch(/^\/api\/share-book\/performance\?from=\d{4}-\d{2}-\d{2}$/)
    expect(screen.getByRole('radio', { name: '3 months' })).toBeChecked()
    fireEvent.click(screen.getByRole('radio', { name: 'All' }))
    await vi.waitFor(() => {
      expect(asked.at(-1)?.path).toBe('/api/share-book/performance')
    })
    unmount()
    render(<SharePerformanceDrawer onClose={() => undefined} />)
    expect(screen.getByRole('radio', { name: 'All' })).toBeChecked()
  })
})
