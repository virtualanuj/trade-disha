import { fireEvent, render, screen } from '@testing-library/react'

import { asChartSource } from '../../lib/chartSource'
import { spotSymbol } from '../../lib/bullion/rates'
import { ChartSource } from './ChartSource'

describe('ChartSource', () => {
  it('offers MCX and the metal’s spot symbol, and says when it is changed', () => {
    const onChange = vi.fn()
    render(<ChartSource value="mcx" spot="XAUUSD" spotReady onChange={onChange} />)
    const select = screen.getByRole('combobox', { name: 'Chart source' })
    expect(select).toHaveValue('mcx')
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'MCX · Upstox',
      'Spot XAUUSD · cTrader',
    ])
    fireEvent.change(select, { target: { value: 'spot' } })
    expect(onChange.mock.calls).toEqual([['spot']])
  })

  it('keeps the spot option off until it has a price, and shows MCX meanwhile', () => {
    render(<ChartSource value="spot" spot="XAGUSD" spotReady={false} onChange={vi.fn()} />)
    const spot = screen.getByRole('option', { name: 'Spot XAGUSD · cTrader' })
    expect(spot).toBeDisabled()
    expect(spot).toHaveAttribute('title', expect.stringContaining('no XAGUSD price yet'))
    expect(screen.getByRole('combobox', { name: 'Chart source' })).toHaveValue('mcx')
  })

  it('reads a stored choice back, MCX unless it was spot', () => {
    expect(asChartSource('spot')).toBe('spot')
    expect(asChartSource('mcx')).toBe('mcx')
    expect(asChartSource(undefined)).toBe('mcx')
    expect(asChartSource('comex')).toBe('mcx')
  })

  it('gives each contract its metal’s spot symbol', () => {
    expect(['GOLD', 'GOLDM', 'SILVER', 'SILVERM'].map(spotSymbol)).toEqual([
      'XAUUSD',
      'XAUUSD',
      'XAGUSD',
      'XAGUSD',
    ])
  })
})
