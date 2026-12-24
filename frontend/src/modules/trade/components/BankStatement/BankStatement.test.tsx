import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import type { StatementQuery } from '../../api'
import type { BankStatementOut, StatementRowOut } from '../../types'
import { BankStatement, ORDER_KEY } from './BankStatement'

const T0 = Date.UTC(2026, 10, 20, 4, 0) // 20/11/2026 09:30 IST

const cashMove = {
  trade_id: null,
  index: null,
  direction: null,
  strike: null,
  trading_symbol: null,
  order_id: null,
  qty: null,
  own: true,
} as const

const NIFTY_TRADE = {
  trade_id: 't1',
  index: 'NIFTY',
  direction: 'BUY_CE',
  strike: 25_000,
  trading_symbol: 'NIFTY 25000 CE',
  order_id: null,
  qty: null,
  own: true,
} as const

/** a row that moves nothing, at ₹25,00,000 */
const still = {
  held: 0,
  cash: 0,
  due: 0,
  charges: 0,
  balance: 2_500_000,
  blocked: 0,
  arriving: 0,
  available: 2_500_000,
} as const

/** an option bought and sold on 20/11/2026, a Friday: its money arrives on Monday */
const rows: StatementRowOut[] = [
  { ...cashMove, ...still, ts: T0, kind: 'OPEN', cash: 2_500_000 },
  {
    ...NIFTY_TRADE,
    ...still,
    ts: T0 + 600_000,
    kind: 'PREMIUM',
    cash: -7_602,
    charges: 27,
    balance: 2_492_398,
    available: 2_492_398,
  },
  {
    ...NIFTY_TRADE,
    ...still,
    ts: T0 + 1_800_000,
    kind: 'SALE',
    due: 9_342,
    charges: 41,
    balance: 2_492_398,
    arriving: 9_342,
    available: 2_492_398,
  },
  {
    ...NIFTY_TRADE,
    ...still,
    ts: Date.UTC(2026, 10, 22, 18, 30), // 23/11/2026 00:00 IST
    kind: 'ARRIVE',
    cash: 9_342,
    due: -9_342,
    balance: 2_501_740,
    available: 2_501_740,
  },
  {
    ...cashMove,
    ...still,
    ts: Date.UTC(2026, 10, 23, 5, 0),
    kind: 'WITHDRAW',
    cash: -2_600_000,
    balance: -98_260,
    available: -98_260,
  },
]

function setup(statement: BankStatementOut = { rows }) {
  const load = vi.fn<(q: StatementQuery, signal: AbortSignal) => Promise<BankStatementOut>>(() =>
    Promise.resolve(statement),
  )
  const page = (revision: number, cashMoves: string) => (
    <BankStatement
      markets={['NIFTY', 'GOLD']}
      revision={revision}
      cashMoves={cashMoves}
      load={load}
    />
  )
  const view = render(page(0, '1'))
  return {
    load,
    rerender: (revision: number, cashMoves: string) => {
      view.rerender(page(revision, cashMoves))
    },
  }
}

describe('BankStatement: the paper bank’s cash moves', () => {
  it('lists every cash move with the figures after it', async () => {
    localStorage.setItem(ORDER_KEY, JSON.stringify('asc'))
    setup()
    const lines = await screen.findAllByTestId('statement-row')
    expect(lines).toHaveLength(5)
    const row = (i: number) => {
      const line = lines[i]
      if (!line) throw new Error(`row ${String(i)}`)
      return within(line)
    }
    const cells = (i: number) =>
      row(i)
        .getAllByRole('cell')
        .map((c) => c.textContent)
    expect(screen.getByRole('columnheader', { name: 'Balance' })).toHaveAttribute(
      'title',
      'Cash less the margin held',
    )
    // date, kind, trade; change in cash, margin, arriving; charges; cash, margin, arriving, balance
    const full = '₹25,00,000'
    expect(cells(0)).toEqual([
      '20/11/2026 09:30:00',
      'Opening deposit',
      '',
      ...[full, '', '', ''],
      ...[full, '₹0', '₹0', full],
    ])
    expect(cells(1)).toEqual([
      '20/11/2026 09:40:00',
      'Premium paid',
      'NIFTY 25000 CE',
      ...['−₹7,602', '', '', '₹27'],
      ...['₹24,92,398', '₹0', '₹0', '₹24,92,398'],
    ])
    expect(cells(2)).toEqual([
      '20/11/2026 10:00:00',
      'Option sold',
      'NIFTY 25000 CE',
      ...['', '', '+₹9,342', '₹41'],
      ...['₹24,92,398', '₹0', '₹9,342', '₹24,92,398'],
    ])
    // money arrives on a day, not at a time
    expect(cells(3)).toEqual([
      '23/11/2026',
      'Money arrived',
      'NIFTY 25000 CE',
      ...['+₹9,342', '', '−₹9,342', ''],
      ...['₹25,01,740', '₹0', '₹0', '₹25,01,740'],
    ])
    expect(cells(4)).toEqual([
      '23/11/2026 10:30:00',
      'Withdrawal',
      '',
      ...['−₹26,00,000', '', '', ''],
      ...['−₹98,260', '₹0', '₹0', '−₹98,260'],
    ])
    expect(row(1).getByRole('link', { name: 'NIFTY 25000 CE' })).toHaveAttribute('href', '#trades')
  })

  it('keeps the rows of a trade from before the payments: blocked, then settled', async () => {
    const old = { ...NIFTY_TRADE, ...still, trade_id: 'old' }
    setup({
      rows: [
        { ...old, ts: T0, kind: 'BLOCK', held: 7_635, blocked: 7_635, available: 2_492_365 },
        { ...old, ts: T0 + 60_000, kind: 'SETTLE', held: -7_635, cash: 1_740 },
      ],
    })
    const [settled, blocked] = await screen.findAllByTestId('statement-row')
    expect(blocked).toHaveTextContent('Blocked')
    expect(blocked).toHaveTextContent('+₹7,635')
    expect(settled).toHaveTextContent('Settled')
    expect(settled).toHaveTextContent('+₹1,740')
  })

  it('shows the newest cash move first by default', async () => {
    setup()
    const lines = await screen.findAllByTestId('statement-row')
    expect(lines.map((l) => within(l).getAllByRole('cell')[1]?.textContent)).toEqual([
      'Withdrawal',
      'Money arrived',
      'Option sold',
      'Premium paid',
      'Opening deposit',
    ])
    expect(screen.getByRole('columnheader', { name: /Date/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    )
  })

  it('flips the date order from its button or the Date header, and remembers it', async () => {
    const { load } = setup()
    await screen.findAllByTestId('statement-row')
    const order = screen.getByRole('button', { name: 'Newest first' })
    fireEvent.click(order)
    let lines = screen.getAllByTestId('statement-row')
    expect(lines[0]).toHaveTextContent('Opening deposit')
    expect(screen.getByRole('button', { name: 'Oldest first' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /Date/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    )
    expect(JSON.parse(localStorage.getItem(ORDER_KEY) ?? 'null')).toBe('asc')
    expect(load).toHaveBeenCalledTimes(1) // the order is the page's: nothing is refetched

    fireEvent.click(screen.getByRole('button', { name: /Date/ }))
    lines = screen.getAllByTestId('statement-row')
    expect(lines[0]).toHaveTextContent('Withdrawal')
    expect(JSON.parse(localStorage.getItem(ORDER_KEY) ?? 'null')).toBe('desc')
  })

  it('opens in the order chosen last time', async () => {
    localStorage.setItem(ORDER_KEY, JSON.stringify('asc'))
    setup()
    const lines = await screen.findAllByTestId('statement-row')
    expect(lines[0]).toHaveTextContent('Opening deposit')
  })

  it('asks the server for the market, kind and dates chosen', async () => {
    const { load } = setup()
    await screen.findAllByTestId('statement-row')
    expect(load).toHaveBeenLastCalledWith(
      { index: '', kind: '', from: '', to: '' },
      expect.any(AbortSignal),
    )
    fireEvent.change(screen.getByLabelText('Market'), { target: { value: 'GOLD' } })
    fireEvent.change(screen.getByLabelText('Kind'), { target: { value: 'ARRIVE' } })
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } })
    await waitFor(() => {
      expect(load).toHaveBeenLastCalledWith(
        { index: 'GOLD', kind: 'ARRIVE', from: '2026-11-01', to: '' },
        expect.any(AbortSignal),
      )
    })
  })

  it('refetches when a trade changes or cash moves', async () => {
    const { load, rerender } = setup()
    await screen.findAllByTestId('statement-row')
    expect(load).toHaveBeenCalledTimes(1)
    rerender(1, '1')
    await waitFor(() => {
      expect(load).toHaveBeenCalledTimes(2)
    })
    rerender(1, '2')
    await waitFor(() => {
      expect(load).toHaveBeenCalledTimes(3)
    })
  })

  it("shows another app's market's trade as a plain row: its money, no link", async () => {
    const other: StatementRowOut = {
      ...still,
      ts: T0 + 900_000,
      kind: 'RELEASE',
      held: -42_000,
      cash: -1_250,
      charges: 250,
      balance: 2_498_750,
      available: 2_498_750,
      trade_id: 'g1',
      index: 'GOLD',
      direction: 'SELL_FUT',
      strike: 0,
      trading_symbol: 'GOLD FUT 05 FEB 27',
      order_id: null,
      qty: null,
      own: false,
    }
    setup({ rows: [...rows.slice(0, 1), other, ...rows.slice(1, 2)] })
    const lines = await screen.findAllByTestId('statement-row')
    const plain = lines.find((l) => l.textContent.includes('GOLD'))
    if (!plain) throw new Error('the GOLD row')
    expect(plain).toHaveTextContent('GOLD FUT short')
    expect(within(plain).queryByRole('link')).not.toBeInTheDocument()
    expect(within(plain).getByText('GOLD FUT short')).toHaveAttribute(
      'title',
      "Another app's market: its detail is on that app's Trade page",
    )
    // the money is shown as for any row, so the balance adds up
    expect(plain).toHaveTextContent('Margin freed')
    expect(plain).toHaveTextContent('−₹42,000')
    expect(plain).toHaveTextContent('−₹1,250')
    expect(plain).toHaveTextContent('₹24,98,750')
    // this app's own trade keeps its link
    const own = lines.find((l) => l.textContent.includes('NIFTY'))
    if (!own) throw new Error('the NIFTY row')
    expect(within(own).getByRole('link', { name: 'NIFTY 25000 CE' })).toBeInTheDocument()
  })

  it('says when nothing matches', async () => {
    setup({ rows: [] })
    expect(await screen.findByText('No cash moves match.')).toBeInTheDocument()
  })

  it('shows the error from the server', async () => {
    const load = vi.fn().mockRejectedValue(new Error('boom'))
    render(<BankStatement markets={[]} revision={0} cashMoves="" load={load} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load the statement: boom')
  })

  it('names a share and how many, and links to the shares held', async () => {
    const bought: StatementRowOut = {
      ...cashMove,
      ...still,
      ts: T0 + 900_000,
      kind: 'BUY',
      cash: -12_939,
      charges: 39,
      index: 'SHARES',
      trading_symbol: 'RELIANCE',
      order_id: 'o1',
      qty: 10,
    }
    setup({ rows: [bought, { ...bought, order_id: 'o2', kind: 'SELL', own: false }] })
    const [sold, line] = await screen.findAllByTestId('statement-row')
    if (!line || !sold) throw new Error('two rows')
    expect(line).toHaveTextContent('Shares bought')
    expect(within(line).getByRole('link', { name: 'RELIANCE ×10' })).toHaveAttribute(
      'href',
      '#shares',
    )
    expect(sold).toHaveTextContent('Shares sold')
    expect(within(sold).queryByRole('link')).toBeNull()
  })

  it('filters by shares only where the app has them', async () => {
    const load = vi.fn().mockResolvedValue({ rows })
    const page = (shares: boolean) => (
      <BankStatement markets={['NIFTY']} shares={shares} revision={0} cashMoves="" load={load} />
    )
    const { rerender } = render(page(false))
    await screen.findAllByTestId('statement-row')
    expect(screen.queryByRole('option', { name: 'Shares' })).toBeNull()
    rerender(page(true))
    fireEvent.change(screen.getByLabelText('Market'), { target: { value: 'SHARES' } })
    await waitFor(() => {
      expect(load).toHaveBeenLastCalledWith(
        { index: 'SHARES', kind: '', from: '', to: '' },
        expect.any(AbortSignal),
      )
    })
  })
})
