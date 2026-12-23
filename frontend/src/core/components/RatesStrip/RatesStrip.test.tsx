import { fireEvent, render, screen, within } from '@testing-library/react'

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
  { name: 'NIFTY', ltp: 24_512.3, changePct: 0.42, tab: 'NIFTY', family: 'index' },
  { name: 'SENSEX', ltp: 80_911.05, changePct: -0.38, tab: null, family: 'index' },
  { name: 'GOLD', ltp: null, changePct: null, tab: 'GOLD', family: 'gold' },
  { name: 'SILVER', ltp: 170_115, changePct: 0, tab: null, family: 'silver' },
]

beforeEach(() => {
  localStorage.clear()
})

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
            family: 'gold',
            ltp: 134_914,
            changePct: 0.4,
            tab: 'GOLD',
            source: 'MCX near-month future',
            live: { state: 'stale', text: 'not updating, last price 13:59:44' },
          },
          {
            name: 'XAUUSD',
            family: 'gold',
            ltp: 2600.1,
            changePct: 0.4,
            tab: null,
            source: 'spot, cTrader',
            live: { state: 'live', text: 'live' },
          },
          {
            name: 'XAGUSD',
            family: 'silver',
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

describe('the groups (enhancement 99)', () => {
  const futures: Rate[] = [
    ...rates.slice(0, 3),
    { name: 'XAUUSD', ltp: 2600.1, changePct: 0.4, tab: null, family: 'gold' },
    ...rates.slice(3),
  ]
  const group = (name: string) => screen.getByRole('group', { name })

  it('puts each family’s rates in its own group, gold and silver tinted, the indices plain', () => {
    render(<Strip rates={futures} onOpen={vi.fn()} />)
    const names = (g: string) =>
      within(group(g))
        .getAllByTestId(/^rate-/)
        .map((el) => el.dataset.testid)
    expect(names('Index prices')).toEqual(['rate-NIFTY', 'rate-SENSEX'])
    expect(names('Gold prices')).toEqual(['rate-GOLD', 'rate-XAUUSD'])
    expect(names('Silver prices')).toEqual(['rate-SILVER'])
    expect(group('Gold prices')).toHaveClass('bg-gold-tint')
    expect(group('Silver prices')).toHaveClass('bg-silver-tint')
    expect(group('Index prices').className).not.toMatch(/-tint/)
  })

  it('hides a group down to its name and count, remembers it, and shows it again', () => {
    const { unmount } = render(<Strip rates={futures} onOpen={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Hide the gold prices' }))
    expect(screen.queryByTestId('rate-GOLD')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rate-XAUUSD')).not.toBeInTheDocument()
    expect(screen.getByTestId('rate-NIFTY')).toBeInTheDocument()
    expect(screen.getByTestId('rate-SILVER')).toBeInTheDocument()
    unmount()

    render(<Strip rates={futures} onOpen={vi.fn()} />)
    const show = screen.getByRole('button', { name: 'Show the gold prices (2)' })
    expect(show).toHaveTextContent('GOLD ▸ 2')
    expect(show).toHaveAttribute('aria-expanded', 'false')
    expect(group('Gold prices')).toHaveClass('bg-gold-tint') // the name keeps its hue
    fireEvent.click(show)
    expect(screen.getByTestId('rate-GOLD')).toBeInTheDocument()
  })

  it('can hide every group, each still there to open', () => {
    render(<Strip rates={futures} onOpen={vi.fn()} />)
    for (const name of ['index', 'gold', 'silver']) {
      fireEvent.click(screen.getByRole('button', { name: `Hide the ${name} prices` }))
    }
    expect(screen.queryAllByTestId(/^rate-/)).toHaveLength(0)
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual([
      'INDICES ▸ 2',
      'GOLD ▸ 2',
      'SILVER ▸ 1',
    ])
  })
})
