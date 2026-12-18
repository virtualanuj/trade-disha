import { render, screen, within } from '@testing-library/react'

import type { BullionChainOut, OptionSideOut } from '../../api/bullionTypes'
import { BullionOptions } from './BullionOptions'

const side = (oi: number | null, chg: number | null, ltp: number | null, iv: number | null) =>
  ({ oi, oi_chg: chg, ltp, iv }) satisfies OptionSideOut

const chain: BullionChainOut = {
  metal: 'SILVER',
  expiry: '2026-12-28',
  underlying_symbol: 'SILVER FUT 05 MAR 27',
  price: 240_150,
  atm: 240_000,
  step: 1000,
  minute_ts: Date.UTC(2026, 11, 20, 5, 0),
  pcr: 0.84,
  pcr_change: 0.06,
  skew: 0.8,
  call_wall: 243_000,
  put_wall: 238_000,
  window_minutes: 30,
  rows: [238_000, 239_000, 240_000, 241_000, 242_000, 243_000].map((strike) => ({
    strike,
    call: strike === 243_000 ? side(980, 40, 3000, 23.1) : side(100, 5, 4000, 22),
    put: strike === 238_000 ? side(1240, -15, 3900, 22.4) : side(null, null, null, null),
  })),
  updated_ts: Date.UTC(2026, 11, 20, 5, 0, 42),
}

describe('BullionOptions (E53)', () => {
  it('names the series, its expiry and the future it is on', () => {
    render(<BullionOptions chain={chain} />)
    expect(screen.getByTestId('bullion-options')).toHaveTextContent(
      'SILVER options · expiring 28/12/2026 · on SILVER FUT 05 MAR 27',
    )
  })

  it('marks the ATM row and both walls', () => {
    render(<BullionOptions chain={chain} />)
    expect(screen.getByTestId('atm-row')).toHaveTextContent('2,40,000')
    expect(screen.getByTestId('call-wall')).toHaveTextContent('2,43,000')
    expect(screen.getByTestId('call-wall')).toHaveTextContent('resistance')
    expect(screen.getByTestId('put-wall')).toHaveTextContent('2,38,000')
    expect(screen.getByTestId('put-wall')).toHaveTextContent('support')
  })

  it('shows OI change and IV per side, and a dash where there is none', () => {
    render(<BullionOptions chain={chain} />)
    const wall = screen.getByTestId('put-wall')
    expect(within(wall).getByTitle('put OI change over 30 min')).toHaveTextContent('-15')
    expect(within(wall).getByTitle('put IV')).toHaveTextContent('22.4')
    const atm = screen.getByTestId('atm-row')
    expect(within(atm).getByTitle('put IV')).toHaveTextContent('—')
  })

  it('sums up PCR, its change and the skew', () => {
    render(<BullionOptions chain={chain} />)
    expect(screen.getByTestId('bullion-options-summary')).toHaveTextContent(
      'PCR 0.84 (+0.06) · skew +0.8 pts · ΔOI over 30 min',
    )
  })

  it('says there is no option data', () => {
    render(<BullionOptions chain={undefined} metal="GOLD" />)
    expect(screen.getByText('No option data for GOLD')).toBeInTheDocument()
  })
})
