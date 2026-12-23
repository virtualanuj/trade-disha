import { fireEvent, render, screen } from '@testing-library/react'

import type { Rate } from '../../lib/rates'
import { RateItems, RatesStrip } from './RatesStrip'

function Strip({ rates, onOpen }: { rates: Rate[]; onOpen: (tab: string) => void }) {
  return (
    <RatesStrip>
      <RateItems rates={rates} onOpen={onOpen} />
    </RatesStrip>
  )
}

const rates: Rate[] = [
  { name: 'NIFTY', ltp: 24_512.3, changePct: 0.42, tab: 'NIFTY' },
  { name: 'SENSEX', ltp: 80_911.05, changePct: -0.38, tab: null },
  { name: 'GOLD', ltp: null, changePct: null, tab: 'GOLD' },
  { name: 'SILVER', ltp: 170_115, changePct: 0, tab: null },
]

describe('RatesStrip', () => {
  it('shows each rate with its price and day change %, coloured by side', () => {
    render(<Strip rates={rates} onOpen={vi.fn()} />)
    expect(screen.getByTestId('rate-NIFTY')).toHaveTextContent('NIFTY24,512.30+0.42%')
    expect(screen.getByText('+0.42%')).toHaveClass('text-bull')
    expect(screen.getByText('−0.38%')).toHaveClass('text-bear')
    expect(screen.getByText('0.00%')).toHaveClass('text-fg-muted')
    expect(screen.getByTestId('rate-GOLD')).toHaveTextContent('GOLD—')
    expect(screen.getAllByRole('listitem')).toHaveLength(4)
  })

  it('opens the tab: NIFTY or an MCX metal; SENSEX and a metal with no tab have nowhere to go', () => {
    const onOpen = vi.fn()
    render(<Strip rates={rates} onOpen={onOpen} />)
    fireEvent.click(screen.getByTestId('rate-NIFTY'))
    fireEvent.click(screen.getByTestId('rate-GOLD'))
    fireEvent.click(screen.getByTestId('rate-SILVER'))
    expect(onOpen.mock.calls).toEqual([['NIFTY'], ['GOLD']])
    expect(screen.getByTestId('rate-SENSEX').tagName).toBe('SPAN')
    expect(screen.getByTestId('rate-SILVER').tagName).toBe('SPAN')
  })
})

describe('how live a price is (E65, enhancement 97)', () => {
  it('puts a dot before the price, and dims one that has stopped or whose market is shut', () => {
    render(
      <Strip
        rates={[
          {
            name: 'GOLD',
            ltp: 134_914,
            changePct: 0.4,
            tab: 'GOLD',
            source: 'MCX near-month future',
            live: { state: 'stale', text: 'not updating, last price 13:59:44' },
          },
          {
            name: 'XAUUSD',
            ltp: 2600.1,
            changePct: 0.4,
            tab: null,
            source: 'spot, cTrader',
            live: { state: 'live', text: 'live' },
          },
          {
            name: 'XAGUSD',
            ltp: 29.9,
            changePct: -0.1,
            tab: null,
            source: 'spot, cTrader',
            live: { state: 'closed', text: 'closed, last price 03:27:01' },
          },
        ]}
        onOpen={vi.fn()}
      />,
    )
    expect(screen.getAllByRole('img').map((d) => d.getAttribute('aria-label'))).toEqual([
      'not updating',
      'live',
      'closed',
    ])
    const gold = screen.getByTestId('rate-GOLD')
    expect(gold).toHaveAttribute('data-stale', 'true')
    expect(gold.title).toBe(
      'GOLD (MCX near-month future): not updating, last price 13:59:44. Open GOLD',
    )
    expect(screen.getByTestId('rate-XAUUSD')).not.toHaveAttribute('data-stale')
    expect(screen.getByTestId('rate-XAUUSD').title).toBe('XAUUSD (spot, cTrader): live')
    const faded = (id: string) => screen.getByTestId(id).querySelector('.opacity-50')
    expect(faded('rate-XAGUSD')).toHaveTextContent('XAGUSD29.90')
    expect(faded('rate-GOLD')?.querySelector('[role=img]')).toBeNull() // the dot does not fade
    expect(gold.closest('.opacity-50')).toBeNull()
    expect(faded('rate-XAUUSD')).toBeNull()
  })
})
