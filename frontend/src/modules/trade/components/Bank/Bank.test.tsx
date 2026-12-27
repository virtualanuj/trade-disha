import { render, screen } from '@testing-library/react'

import type { BankOut } from '../../types'
import { makeBank, makePosition, trade } from '../../test/fixtures'
import { Bank } from './Bank'

const opened = Date.UTC(2026, 10, 20, 4, 0) // 20/11/2026 09:30 IST
const bank: BankOut = makeBank({
  opening_balance: 2_500_000,
  opened_ts: opened,
  deposited: 500_000,
  withdrawn: 0,
  realised: 12_500,
  balance: 2_512_500,
  blocked: 1_353_300,
  available: 1_159_200,
  available_options: 1_159_200,
  open_trades: 1,
  ledger: [
    {
      id: 1,
      ts: opened,
      kind: 'OPEN',
      amount: 2_000_000,
      opening_balance: 2_000_000,
      config_version: 1,
    },
    {
      id: 2,
      ts: opened + 3_600_000,
      kind: 'DEPOSIT',
      amount: 500_000,
      opening_balance: 2_500_000,
      config_version: 4,
    },
  ],
})

describe('Bank', () => {
  it('says what a margin call is short of, and when futures are closed for it', () => {
    const due = Date.UTC(2026, 10, 23, 4, 30) // 10:00 IST
    const { rerender } = render(<Bank bank={{ ...bank, call: { short: 18_658, due } }} />)
    const notice = screen.getByRole('status')
    expect(notice).toHaveTextContent('Margin call: ₹18,658 short. From 23/11/2026 10:00')
    rerender(<Bank bank={bank} />)
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('shows the money in shares and on waiting orders, only when there is some', () => {
    const { rerender } = render(<Bank bank={bank} />)
    expect(screen.getByTestId('bank')).not.toHaveTextContent(/In shares|Borrowed|Kept for orders/)
    rerender(
      <Bank
        bank={{ ...bank, shares_at_cost: 12_900, borrowed: 9_882, on_orders: 5_120 }}
        openTrades={[trade]}
        shares={[makePosition({ net: 400 })]}
      />,
    )
    expect(screen.getByTestId('bank')).toHaveTextContent('In shares ₹12,900')
    expect(screen.getByTestId('bank')).toHaveTextContent('Borrowed ₹9,882')
    expect(screen.getByTestId('bank')).toHaveTextContent('Kept for orders ₹5,120')
    expect(screen.getByTestId('bank-unrealised')).toHaveTextContent('+₹990')
  })

  it('shows a dash for what is not yet taken until every open trade has a price', () => {
    render(<Bank bank={bank} openTrades={[trade, { ...trade, id: 't9', live_net: null }]} />)
    expect(screen.getByTestId('bank-unrealised')).toHaveTextContent('—')
    expect(screen.getByTestId('bank-unrealised')).not.toHaveTextContent('₹')
  })

  it('shows the cash, the margin held, what is free and the P&L since the bank opened', () => {
    render(<Bank bank={bank} openTrades={[trade, { ...trade, id: 't9', live_net: -90 }]} />)
    expect(screen.getByTestId('bank-balance')).toHaveTextContent('₹25,12,500')
    expect(screen.getByTestId('bank-blocked')).toHaveTextContent('₹13,53,300')
    expect(screen.getByTestId('bank-available')).toHaveTextContent('₹11,59,200')
    expect(screen.getByTestId('bank-unrealised')).toHaveTextContent('+₹500')
    expect(screen.getByTestId('bank-realised')).toHaveTextContent('+₹12,500')
    expect(screen.getByTestId('bank')).toHaveTextContent('since 20/11/2026')
    expect(screen.getByTestId('bank-available')).not.toHaveClass('text-bear')
    const strip = screen.getByTestId('bank')
    expect(strip).toHaveTextContent('Cash ₹25,12,500')
    expect(strip).toHaveTextContent('Margin held ₹13,53,300')
    expect(strip).toHaveTextContent('Free ₹11,59,200')
    // nothing is on its way: no line for it, and options can draw on the same money
    expect(strip).not.toHaveTextContent('Arriving')
    expect(strip).not.toHaveTextContent('Free for options')
  })

  it('shows the money on its way by day, and what options can be bought with', () => {
    render(
      <Bank
        bank={{
          ...bank,
          arriving: 12_761,
          arrivals: [
            { day: '2026-11-23', amount: 7_761 },
            { day: '2026-11-24', amount: 5_000 },
          ],
          available_options: 1_166_961,
        }}
      />,
    )
    const strip = screen.getByTestId('bank')
    expect(strip).toHaveTextContent('Arriving 23/11/2026 ₹7,761')
    expect(strip).toHaveTextContent('Arriving 24/11/2026 ₹5,000')
    expect(strip).toHaveTextContent('Free for options ₹11,66,961')
  })

  it('says options can still be bought when only their sale money is left', () => {
    render(
      <Bank
        bank={{ ...bank, balance: -500, blocked: 0, available: -500, available_options: 7_000 }}
      />,
    )
    expect(screen.getByTestId('bank-available')).toHaveAttribute(
      'title',
      'Only options can be bought, with what options were sold for.',
    )
    expect(screen.getByTestId('bank-available-options')).not.toHaveClass('text-bear')
  })

  it('marks the available money red when nothing is left to trade with', () => {
    render(
      <Bank
        bank={{
          ...bank,
          balance: -40_000,
          available: -40_000,
          available_options: -40_000,
          blocked: 0,
        }}
      />,
    )
    expect(screen.getByTestId('bank-available')).toHaveTextContent('−₹40,000')
    expect(screen.getByTestId('bank-available')).toHaveClass('text-bear')
    expect(screen.queryByTestId('bank-unrealised')).toBeNull()
  })

  it('says so before the first hello', () => {
    render(<Bank bank={null} />)
    expect(screen.getByTestId('bank')).toHaveTextContent('Paper bank: waiting for the server')
  })
})
