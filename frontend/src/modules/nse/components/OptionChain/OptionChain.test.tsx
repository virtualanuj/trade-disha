import { fireEvent, render, screen } from '@testing-library/react'

import { makeChain, makeLeg } from '../../test/fixtures'
import type { LegOut } from '../../types'
import { oiHeat } from '../../chain'
import { OptionChain } from './OptionChain'

const leg = (over: Partial<LegOut> = {}) =>
  makeLeg({
    chg_pct: 1.5,
    oi: 1_250_000,
    oi_chg_open: 50_000,
    oi_chg_min: 1_000,
    iv: 13.2,
    buildup: 'long_buildup',
    ...over,
  })

const chain = makeChain({
  expiry: '2026-11-17',
  pcr: 1.18,
  max_pain: 25050,
  total_ce_oi: 3_000_000,
  total_pe_oi: 3_540_000,
  max_abs_oi_chg: 50_000,
  rows: [
    { strike: 24950, ce: leg(), pe: leg({ oi_chg_open: -20_000, buildup: 'long_unwinding' }) },
    { strike: 25000, ce: leg(), pe: leg() },
    { strike: 25050, ce: leg({ oi: null, oi_chg_open: null }), pe: leg() },
  ],
})

beforeEach(() => {
  localStorage.clear()
})

describe('OptionChain', () => {
  it('shows PCR, max pain and highlights the ATM row', () => {
    render(<OptionChain chain={chain} />)
    expect(screen.getByTestId('chain-summary')).toHaveTextContent('1.18')
    expect(screen.getByTestId('chain-summary')).toHaveTextContent('25050')
    expect(screen.getByTestId('atm-row')).toHaveTextContent('25000')
    expect(screen.getAllByText('12.5L').length).toBeGreaterThan(0)
    expect(screen.getAllByTitle('Long unwinding')).toHaveLength(2)
  })

  it('renders a placeholder without a chain', () => {
    render(<OptionChain chain={undefined} />)
    expect(screen.getByText(/Waiting for option chain/)).toBeInTheDocument()
  })

  it('oiHeat is log-scaled and bounded', () => {
    expect(oiHeat(null, 100)).toBe(0)
    expect(oiHeat(0, 100)).toBe(0)
    expect(oiHeat(100, 100)).toBe(1)
    expect(oiHeat(10, 100)).toBeGreaterThan(0.4)
    expect(oiHeat(-500, 100)).toBe(1)
  })
})

describe('OptionChain greeks', () => {
  const greeks = { delta: 0.478, gamma: 0.0013, theta: -11.339, vega: 12.089, rho: 1.72 }
  const withGreeks = makeChain({
    rows: [{ strike: 25000, ce: leg({ ltp: 108.7, ...greeks }), pe: leg() }],
  })
  const headings = () => screen.getAllByRole('columnheader').map((h) => h.textContent)

  it('starts on open interest and switches to the greeks, mirrored round the strike', () => {
    render(<OptionChain chain={withGreeks} />)
    expect(screen.getByRole('radio', { name: 'OI' })).toBeChecked()
    expect(headings()).toContain('ΔOI')

    fireEvent.click(screen.getByRole('radio', { name: 'Greeks' }))

    expect(headings().slice(0, 13)).toEqual([
      ...['Delta', 'Gamma', 'Theta', 'Vega', 'Rho', 'LTP'],
      'Strike',
      ...['LTP', 'Rho', 'Vega', 'Theta', 'Gamma', 'Delta'],
    ])
    const cells = Array.from(screen.getByTestId('atm-row').children, (c) => c.textContent)
    expect(cells.slice(0, 7)).toEqual(['0.48', '0.0013', '-11.3', '12.1', '1.7', '108.70', '25000'])
    expect(cells.slice(8)).toEqual(['—', '—', '—', '—', '—']) // a put with none sent
  })

  it('remembers the view in this browser', () => {
    const { unmount } = render(<OptionChain chain={withGreeks} />)
    fireEvent.click(screen.getByRole('radio', { name: 'Greeks' }))
    unmount()
    render(<OptionChain chain={withGreeks} />)
    expect(screen.getByRole('radio', { name: 'Greeks' })).toBeChecked()
  })

  it('still opens a ticket from a price', () => {
    const onTrade = vi.fn()
    render(<OptionChain chain={withGreeks} onTrade={onTrade} />)
    fireEvent.click(screen.getByRole('radio', { name: 'Greeks' }))
    fireEvent.click(screen.getByRole('button', { name: 'Paper trade 25000 PE' }))
    expect(onTrade).toHaveBeenCalledWith(25000, 'pe')
  })
})

describe('OptionChain paper trades by hand', () => {
  it('opens a ticket from any call or put price', () => {
    const onTrade = vi.fn()
    render(<OptionChain chain={chain} onTrade={onTrade} />)
    fireEvent.click(screen.getByRole('button', { name: 'Paper trade 24950 CE' }))
    fireEvent.click(screen.getByRole('button', { name: 'Paper trade 25050 PE' }))
    expect(onTrade.mock.calls).toEqual([
      [24950, 'ce'],
      [25050, 'pe'],
    ])
  })

  it('has no trade buttons without a handler', () => {
    render(<OptionChain chain={chain} />)
    expect(screen.queryByRole('button', { name: /Paper trade/ })).not.toBeInTheDocument()
  })
})
