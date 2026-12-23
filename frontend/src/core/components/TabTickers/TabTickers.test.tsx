import { render, screen, within } from '@testing-library/react'

import type { Ticker } from '../../lib/tickers'
import { EXTREME_HOLD_MS } from '../../lib/tickers'
import { TabTickers } from './TabTickers'

const NOW = 1_796_828_400_000

const t = (over: Partial<Ticker> = {}): Ticker => ({
  name: 'SILVER',
  source: 'MCX near-month future',
  ltp: 170_000,
  changePct: 1.2,
  dayHigh: 171_000,
  dayLow: 168_000,
  ago5m: 170_000,
  family: 'silver',
  ...over,
})

describe('TabTickers', () => {
  it('shows each ticker’s name, price and day change', () => {
    const spot = t({ name: 'XAGUSD', ltp: 31.25, changePct: -0.4, dayHigh: 31.5, dayLow: 31 })
    render(<TabTickers tickers={[t(), spot]} now={NOW} />)
    const silver = screen.getByTestId('ticker-SILVER')
    expect(within(silver).getByText('SILVER')).toBeInTheDocument()
    expect(within(silver).getByText('+1.20%')).toHaveClass('text-bull')
    const xag = screen.getByTestId('ticker-XAGUSD')
    expect(within(xag).getByText('−0.40%')).toHaveClass('text-bear')
    expect(screen.queryByText(/Day high|Day low/)).not.toBeInTheDocument()
  })

  it('draws nothing without tickers', () => {
    const { container } = render(<TabTickers tickers={[]} now={NOW} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('marks the day’s high and low, and holds the mark a while after a touch', () => {
    const { rerender } = render(<TabTickers tickers={[t({ ltp: 171_000 })]} now={NOW} />)
    const block = screen.getByTestId('ticker-SILVER')
    expect(block).toHaveAttribute('data-extreme', 'high')
    expect(within(block).getByText('Day high')).toBeInTheDocument()

    rerender(<TabTickers tickers={[t({ ltp: 170_900 })]} now={NOW + 5_000} />) // left it
    expect(block).toHaveAttribute('data-extreme', 'high')
    rerender(<TabTickers tickers={[t({ ltp: 170_900 })]} now={NOW + 5_000 + EXTREME_HOLD_MS} />)
    expect(block).not.toHaveAttribute('data-extreme')

    rerender(<TabTickers tickers={[t({ ltp: 167_500 })]} now={NOW + 60_000} />) // a new low
    expect(block).toHaveAttribute('data-extreme', 'low')
    expect(within(block).getByText('Day low')).toBeInTheDocument()
  })

  it('shows a fast move, tinted at the threshold and solid from twice it', () => {
    const { rerender } = render(<TabTickers tickers={[t({ ltp: 100.5, ago5m: 100 })]} now={NOW} />)
    const chip = screen.getByTestId('fast-move-SILVER')
    expect(chip).toHaveTextContent('▲ +0.50% · 5m')
    expect(chip).toHaveAttribute('data-strong', 'false')
    expect(chip).toHaveAttribute('title', expect.stringContaining('fast from 0.40% for silver'))

    rerender(<TabTickers tickers={[t({ ltp: 99.1, ago5m: 100 })]} now={NOW} />)
    expect(screen.getByTestId('fast-move-SILVER')).toHaveTextContent('▼▼ −0.90% · 5m')
    expect(screen.getByTestId('fast-move-SILVER')).toHaveAttribute('data-strong', 'true')

    rerender(<TabTickers tickers={[t({ ltp: 100.1, ago5m: 100 })]} now={NOW} />)
    expect(screen.queryByTestId('fast-move-SILVER')).not.toBeInTheDocument()
  })

  it('marks how live each price is, and dims one that has stopped (enhancement 97)', () => {
    const live = t({ live: { state: 'live', text: 'live' } })
    const stopped = t({
      name: 'XAGUSD',
      live: { state: 'stale', text: 'not updating, last price 13:59:44' },
    })
    render(<TabTickers tickers={[live, stopped, t({ name: 'NIFTY' })]} now={NOW} />)
    const block = (name: string) => screen.getByTestId(`ticker-${name}`)
    expect(within(block('SILVER')).getByRole('img', { name: 'live' })).toBeInTheDocument()
    expect(block('SILVER')).not.toHaveAttribute('data-stale')
    expect(within(block('XAGUSD')).getByRole('img', { name: 'not updating' })).toBeInTheDocument()
    expect(block('XAGUSD')).toHaveAttribute('data-stale', 'true')
    const faded = block('XAGUSD').querySelector('.opacity-50')
    expect(faded).toHaveTextContent('XAGUSD')
    expect(faded?.querySelector('[role=img]')).toBeNull() // the dot keeps its colour
    expect(block('XAGUSD').title).toContain('not updating, last price 13:59:44')
    expect(within(block('NIFTY')).queryByRole('img')).toBeNull()
  })
})
