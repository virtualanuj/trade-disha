import { fireEvent, render, screen } from '@testing-library/react'

import type { Rate } from '../../lib/rates'
import { RatesStrip } from './RatesStrip'

const rates: Rate[] = [
  { name: 'NIFTY', ltp: 24_512.3, changePct: 0.42, tab: 'NIFTY' },
  { name: 'SENSEX', ltp: 80_911.05, changePct: -0.38, tab: null },
  { name: 'GOLD', ltp: null, changePct: null, tab: 'GOLD' },
  { name: 'GOLDBEES', ltp: 108.42, changePct: 0, tab: null },
]

describe('RatesStrip', () => {
  it('shows each rate with its price and day change %, coloured by side', () => {
    render(<RatesStrip rates={rates} onOpen={vi.fn()} />)
    expect(screen.getByTestId('rate-NIFTY')).toHaveTextContent('NIFTY24,512.30+0.42%')
    expect(screen.getByText('+0.42%')).toHaveClass('text-bull')
    expect(screen.getByText('−0.38%')).toHaveClass('text-bear')
    expect(screen.getByText('0.00%')).toHaveClass('text-fg-muted')
    expect(screen.getByTestId('rate-GOLD')).toHaveTextContent('GOLD—')
    expect(screen.getAllByRole('listitem')).toHaveLength(4)
  })

  it('opens the tab: NIFTY or an MCX metal; SENSEX and the ETFs have nowhere to go', () => {
    const onOpen = vi.fn()
    render(<RatesStrip rates={rates} onOpen={onOpen} />)
    fireEvent.click(screen.getByTestId('rate-NIFTY'))
    fireEvent.click(screen.getByTestId('rate-GOLD'))
    fireEvent.click(screen.getByTestId('rate-GOLDBEES'))
    expect(onOpen.mock.calls).toEqual([['NIFTY'], ['GOLD']])
    expect(screen.getByTestId('rate-SENSEX').tagName).toBe('SPAN')
    expect(screen.getByTestId('rate-GOLDBEES').tagName).toBe('SPAN')
  })
})

describe('RatesStrip US prices (E30)', () => {
  it('dims a US price with no recent trade and says why', () => {
    render(
      <RatesStrip
        rates={[
          { name: 'GLD', ltp: 251.2, changePct: 0.4, tab: null, live: true },
          { name: 'SLV', ltp: 29.9, changePct: -0.1, tab: null, live: false },
        ]}
        onOpen={vi.fn()}
      />,
    )
    expect(screen.getByTestId('rate-GLD')).not.toHaveAttribute('data-stale')
    expect(screen.getByTestId('rate-GLD')).toHaveAttribute('title', 'GLD (US, IEX): live')
    expect(screen.getByTestId('rate-SLV')).toHaveAttribute('data-stale', 'true')
    expect(screen.getByTestId('rate-SLV')).toHaveClass('opacity-50')
  })
})
