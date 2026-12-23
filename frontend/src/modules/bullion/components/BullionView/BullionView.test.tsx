import { fireEvent, render, screen, within } from '@testing-library/react'

import type { BullionMetalOut, BullionOut } from '../../types'
import { makeMetal, makeWorld } from '../../test/fixtures'
import { BullionCards } from './BullionView'

const gold = makeMetal()
const silver = makeMetal({ metal: 'SILVER', trading_symbol: 'SILVER FUT 04 DEC 26' })
const bullion: BullionOut = { metals: [gold, silver], ratio: 79.31 }
function show(b: BullionOut | null = bullion) {
  return render(<BullionCards bullion={b} />)
}

describe('BullionCards', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('keeps the details closed at first, with the price and change on show', () => {
    show()
    const g = screen.getByTestId('bullion-GOLD')
    expect(g).toHaveTextContent('1,34,914.00')
    expect(g).toHaveTextContent('−1791.00 (−1.31%)')
    expect(screen.queryByTestId('bullion-details-GOLD')).not.toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Details/ })).toHaveLength(2)
  })

  it('opens and closes only the card clicked, and remembers each (E31)', () => {
    const { unmount } = show()
    const toggle = (card: string) =>
      within(screen.getByTestId(card)).getByRole('button', { name: /Details/ })
    expect(toggle('bullion-GOLD')).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle('bullion-GOLD'))
    expect(screen.getByTestId('bullion-details-GOLD')).toHaveTextContent('ATP (VWAP)')
    expect(screen.queryByTestId('bullion-details-SILVER')).not.toBeInTheDocument()
    expect(toggle('bullion-SILVER')).toHaveAttribute('aria-expanded', 'false')
    expect(localStorage.getItem('tradedisha.bullionDetailsOpen.GOLD')).toBe('true')
    expect(localStorage.getItem('tradedisha.bullionDetailsOpen.SILVER')).toBeNull()
    expect(localStorage.getItem('tradedisha.detailsOpen')).toBeNull() // the index one is apart

    fireEvent.click(toggle('bullion-SILVER'))
    fireEvent.click(toggle('bullion-GOLD')) // closing gold leaves silver open
    expect(screen.queryByTestId('bullion-details-GOLD')).not.toBeInTheDocument()
    expect(screen.getByTestId('bullion-details-SILVER')).toBeInTheDocument()
    unmount()
    show() // remembered
    expect(screen.queryByTestId('bullion-details-GOLD')).not.toBeInTheDocument()
    expect(screen.getByTestId('bullion-details-SILVER')).toBeInTheDocument()
  })

  it('shows each metal with its day, liquidity, contract and next-month figures', () => {
    localStorage.setItem('tradedisha.bullionDetailsOpen.GOLD', 'true')
    show()
    const g = screen.getByTestId('bullion-GOLD')
    expect(g).toHaveTextContent('GOLD FUT 04 DEC 26 · exp 04/12/2026 · lot 1')
    expect(g).toHaveTextContent('LTP ₹ / 10 g')
    expect(g).toHaveTextContent('1,34,914.00')
    expect(g).toHaveTextContent('−1791.00 (−1.31%)')
    expect(g).toHaveTextContent('ATP (VWAP)1,35,142.90')
    expect(g).toHaveTextContent('Bid1,34,900.00 × 3')
    expect(g).toHaveTextContent('Buy / sell qty237 / 1531.55×')
    expect(g).toHaveTextContent('Upper circuit1,40,806.00')
    expect(g).toHaveTextContent('Exp 05/02/20271,36,939.00')
    expect(g).toHaveTextContent('Spread over near+2025.00+1.50%')
    expect(screen.getByTestId('bullion-SILVER')).toHaveTextContent('LTP ₹ / kg')
    expect(screen.getByTestId('bullion-ratio')).toHaveTextContent('79.31')
  })

  it('shows dashes for what Upstox has not sent', () => {
    const empty: BullionMetalOut = {
      ...gold,
      ltp: null,
      change: null,
      change_pct: null,
      next_ltp: null,
      calendar_spread: null,
      calendar_spread_pct: null,
      updated_ts: null,
    }
    localStorage.setItem('tradedisha.bullionDetailsOpen.GOLD', 'true')
    show({ metals: [empty], ratio: null })
    expect(screen.getByTestId('bullion-ratio')).toHaveTextContent('—')
    expect(screen.getByTestId('bullion-GOLD')).toHaveTextContent('Spread over near—')
  })

  it('explains that bullion needs the live feed', () => {
    show({ metals: [], ratio: null })
    expect(screen.getByText(/Live feed only/)).toBeInTheDocument()
  })
})

describe('BullionCards paper trades by hand', () => {
  it('buys or sells each metal future from its card', () => {
    const onTrade = vi.fn()
    render(<BullionCards bullion={bullion} onTrade={onTrade} />)
    fireEvent.click(screen.getByRole('button', { name: 'Buy', description: /GOLD/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Sell', description: /SILVER/ }))
    expect(onTrade.mock.calls).toEqual([
      [{ index: 'GOLD', direction: 'BUY_FUT', strike: null }],
      [{ index: 'SILVER', direction: 'SELL_FUT', strike: null }],
    ])
  })

  it('has no trade buttons without a handler', () => {
    show()
    expect(screen.queryByRole('button', { name: 'Buy' })).not.toBeInTheDocument()
  })
})

describe('BullionCards: each mini is its own market (E29)', () => {
  const goldm: BullionMetalOut = {
    ...gold,
    metal: 'GOLDM',
    trading_symbol: 'GOLDM FUT 04 DEC 26',
    lot_size: 100,
    point_value: 10,
    ltp: 134_950,
    change: -1750,
    change_pct: -1.28,
    next_symbol: 'GOLDM FUT 05 JAN 27',
  }
  const silverm: BullionMetalOut = { ...silver, metal: 'SILVERM', point_value: 5 }
  const four: BullionOut = {
    metals: [gold, goldm, silver, silverm],
    ratio: 79.31,
  }
  const shown = () => screen.getAllByTestId(/^(bullion|etf)-[A-Z]+$/).map((el) => el.dataset.testid)

  it('shows only the tab’s own contract, with the ratio', () => {
    render(<BullionCards bullion={four} metal="GOLDM" />)
    expect(shown()).toEqual(['bullion-GOLDM'])
    const m = screen.getByTestId('bullion-GOLDM')
    expect(m).toHaveTextContent('GOLDM FUT 04 DEC 26 · exp 04/12/2026 · lot 100 · ₹10 / point')
    expect(m).toHaveTextContent('LTP ₹ / 10 g') // quoted like its metal
    expect(m).toHaveTextContent('1,34,950.00')
    expect(screen.getByTestId('bullion-ratio')).toHaveTextContent('79.31')
  })

  it('quotes a silver mini per kg, and shows only gold on GOLD', () => {
    const { unmount } = render(<BullionCards bullion={four} metal="SILVERM" />)
    expect(screen.getByTestId('bullion-SILVERM')).toHaveTextContent('LTP ₹ / kg')
    unmount()
    render(<BullionCards bullion={four} metal="GOLD" />)
    expect(shown()).toEqual(['bullion-GOLD'])
  })

  it('opens its own details, on its own toggle', () => {
    render(<BullionCards bullion={four} metal="GOLDM" />)
    fireEvent.click(
      within(screen.getByTestId('bullion-GOLDM')).getByRole('button', { name: /Details/ }),
    )
    const d = screen.getByTestId('bullion-details-GOLDM')
    expect(d).toHaveTextContent('Open interest')
    expect(d).toHaveTextContent('Next month')
    expect(screen.queryByTestId('bullion-details-GOLD')).not.toBeInTheDocument()
  })

  it('buys or sells the mini as itself', () => {
    const onTrade = vi.fn()
    render(<BullionCards bullion={four} metal="GOLDM" onTrade={onTrade} />)
    fireEvent.click(screen.getByRole('button', { name: 'Sell', description: /GOLDM/ }))
    expect(onTrade).toHaveBeenCalledWith({ index: 'GOLDM', direction: 'SELL_FUT', strike: null })
  })

  it('gives a tab’s one card the full width, the ratio inside it and details in a row (E54)', () => {
    render(<BullionCards bullion={four} metal="SILVER" />)
    const card = screen.getByTestId('bullion-SILVER')
    expect(screen.getByTestId('bullion-cards')).not.toHaveClass('lg:grid-cols-2')
    expect(within(card).getByTestId('bullion-ratio')).toHaveTextContent('79.31')
    fireEvent.click(within(card).getByRole('button', { name: /Details/ }))
    expect(screen.getByTestId('bullion-details-SILVER')).toHaveClass('lg:grid-cols-4')
  })

  it('keeps every contract two to a row, the ratio below and details two by two', () => {
    render(<BullionCards bullion={four} />)
    expect(screen.getByTestId('bullion-cards')).toHaveClass('lg:grid-cols-2')
    const card = screen.getByTestId('bullion-GOLD')
    expect(within(card).queryByTestId('bullion-ratio')).not.toBeInTheDocument()
    expect(screen.getByTestId('bullion-ratio')).toHaveTextContent('79.31')
    fireEvent.click(within(card).getByRole('button', { name: /Details/ }))
    expect(screen.getByTestId('bullion-details-GOLD')).not.toHaveClass('lg:grid-cols-4')
  })

  it('shows every contract with no focus, or one it does not have', () => {
    const { unmount } = render(<BullionCards bullion={four} />)
    expect(shown()).toEqual(['bullion-GOLD', 'bullion-GOLDM', 'bullion-SILVER', 'bullion-SILVERM'])
    unmount()
    render(<BullionCards bullion={four} metal="COPPER" />)
    expect(shown()).toHaveLength(4)
  })
})

describe('BullionCards: the spot price (E65)', () => {
  it('shows the metal’s spot price on its tab’s card, live or closed', () => {
    const { rerender } = render(
      <BullionCards
        bullion={bullion}
        metal="GOLD"
        spot={{
          symbol: 'XAUUSD',
          ltp: 2600.1,
          changePct: 0.4,
          live: { state: 'live', text: 'live' },
        }}
      />,
    )
    expect(screen.getByTestId('spot-GOLD')).toHaveTextContent(
      'Spot: XAUUSD $2,600.10 +0.40% · live',
    )
    rerender(
      <BullionCards
        bullion={bullion}
        metal="GOLD"
        spot={{
          symbol: 'XAUUSD',
          ltp: 2600.1,
          changePct: 0.4,
          live: { state: 'closed', text: 'closed' },
        }}
      />,
    )
    expect(screen.getByTestId('spot-GOLD')).toHaveTextContent('· closed')
  })

  it('has no spot line without cTrader', () => {
    render(<BullionCards bullion={bullion} metal="GOLD" />)
    expect(screen.queryByTestId('spot-GOLD')).not.toBeInTheDocument()
  })
})

describe('BullionCards: the world price in rupees (enhancement 98)', () => {
  const now = 1_794_820_957_000
  const priced: BullionOut = { ...bullion, metals: [makeMetal({ world: makeWorld() }), silver] }

  it('is on its tab’s card, with how far the contract is from it', () => {
    render(<BullionCards bullion={priced} metal="GOLD" now={now} />)
    expect(screen.getByTestId('world-GOLD')).toHaveTextContent(
      'World in ₹ / 10 g: ₹1,34,300 (XAUUSD × ₹93.05 + 15% duty) · GOLD vs world +0.46%',
    )
  })

  it('reads — when the prices have stopped, never an old figure', () => {
    render(<BullionCards bullion={priced} metal="GOLD" now={now + 600_000} />)
    expect(screen.getByTestId('world-GOLD')).toHaveTextContent('World in ₹ / 10 g: — (')
    expect(screen.getByTestId('world-GOLD')).toHaveTextContent('GOLD vs world —')
  })

  it('compares the world future beside the spot price', () => {
    const world_future = makeWorld({ symbol: 'GOL-27JAN27', rupees: 134_900, premium_pct: 0.01 })
    const metals = [makeMetal({ world: makeWorld(), world_future }), silver]
    render(<BullionCards bullion={{ ...bullion, metals }} metal="GOLD" now={now} />)
    expect(screen.getByTestId('world-GOLD')).toHaveTextContent('XAUUSD')
    expect(screen.getByTestId('world-future-GOLD')).toHaveTextContent(
      'World future in ₹ / 10 g: ₹1,34,900 (GOL-27JAN27 × ₹93.05 + 15% duty) · GOLD vs future +0.01%',
    )
  })

  it('goes from the MCX price to the future to spot, the rupee lines the same way', () => {
    const live = { state: 'live', text: 'live' } as const
    const read = { symbol: 'XAUUSD', ltp: 2600.1, changePct: 0.4, live }
    const metals = [makeMetal({ world: makeWorld(), world_future: makeWorld() }), silver]
    render(
      <BullionCards
        bullion={{ ...bullion, metals }}
        metal="GOLD"
        now={now}
        spot={read}
        future={read}
      />,
    )
    const text = screen.getByTestId('bullion-GOLD').textContent
    const at = ['LTP', 'Future:', 'Spot:', 'World future in', 'World in'].map((t) =>
      text.indexOf(t),
    )
    expect(at).not.toContain(-1)
    expect(at).toEqual([...at].sort((a, b) => a - b))
  })

  it('shows the future’s own price beside the spot one (enhancement 98)', () => {
    const live = { state: 'live', text: 'live' } as const
    const spot = { symbol: 'XAUUSD', ltp: 2600.1, changePct: 0.4, live }
    const future = { symbol: 'GOL-27JAN27', ltp: 2611.5, changePct: -0.1, live }
    render(<BullionCards bullion={bullion} metal="GOLD" spot={spot} future={future} />)
    expect(screen.getByTestId('spot-GOLD')).toHaveTextContent('Spot: XAUUSD $2,600.10')
    expect(screen.getByTestId('future-GOLD')).toHaveTextContent(
      'Future: GOL-27JAN27 $2,611.50 −0.10% · live',
    )
  })

  it('is absent without a world price', () => {
    render(<BullionCards bullion={bullion} metal="GOLD" now={now} />)
    expect(screen.queryByTestId('world-GOLD')).not.toBeInTheDocument()
  })
})
