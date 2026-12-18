import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import type { StatementQuery } from '../../api/client'
import type { BankStatementOut, StatementRowOut } from '../../api/types'
import { BankPage, ORDER_KEY } from './BankPage'

const T0 = Date.UTC(2026, 10, 20, 4, 0) // 20/11/2026 09:30 IST

const cashMove = {
  trade_id: null,
  index: null,
  direction: null,
  strike: null,
  trading_symbol: null,
  own: true,
} as const

const rows: StatementRowOut[] = [
  {
    ...cashMove,
    ts: T0,
    kind: 'OPEN',
    held: 0,
    cash: 2_500_000,
    balance: 2_500_000,
    blocked: 0,
    available: 2_500_000,
  },
  {
    ts: T0 + 600_000,
    kind: 'BLOCK',
    held: 7_635,
    cash: 0,
    balance: 2_500_000,
    blocked: 7_635,
    available: 2_492_365,
    trade_id: 't1',
    index: 'NIFTY',
    direction: 'BUY_CE',
    strike: 25_000,
    trading_symbol: 'NIFTY 25000 CE',
    own: true,
  },
  {
    ts: T0 + 1_800_000,
    kind: 'SETTLE',
    held: -7_635,
    cash: 1_740,
    balance: 2_501_740,
    blocked: 0,
    available: 2_501_740,
    trade_id: 't1',
    index: 'NIFTY',
    direction: 'BUY_CE',
    strike: 25_000,
    trading_symbol: 'NIFTY 25000 CE',
    own: true,
  },
  {
    ...cashMove,
    ts: T0 + 3_600_000,
    kind: 'WITHDRAW',
    held: 0,
    cash: -2_600_000,
    balance: -98_260,
    blocked: 0,
    available: -98_260,
  },
]

function setup(statement: BankStatementOut = { rows }) {
  const load = vi.fn<(q: StatementQuery, signal: AbortSignal) => Promise<BankStatementOut>>(() =>
    Promise.resolve(statement),
  )
  const page = (revision: number, cashMoves: number) => (
    <BankPage
      markets={['NIFTY', 'GOLD']}
      revision={revision}
      cashMoves={cashMoves}
      bank={<div data-testid="bank-strip" />}
      load={load}
    />
  )
  const view = render(page(0, 1))
  return {
    load,
    rerender: (revision: number, cashMoves: number) => {
      view.rerender(page(revision, cashMoves))
    },
  }
}

describe('BankPage: the paper bank statement', () => {
  it('lists every cash move with the figures after it, under the bank strip', async () => {
    localStorage.setItem(ORDER_KEY, JSON.stringify('asc'))
    setup()
    const lines = await screen.findAllByTestId('statement-row')
    expect(screen.getByTestId('bank-strip')).toBeInTheDocument()
    expect(lines).toHaveLength(4)
    const blockRow = lines[1]
    if (!blockRow) throw new Error('rows')

    expect(lines[0]).toHaveTextContent('20/11/2026 09:30')
    expect(lines[0]).toHaveTextContent('Opening deposit')
    expect(lines[0]).toHaveTextContent('₹25,00,000')

    expect(lines[1]).toHaveTextContent('Blocked')
    expect(within(blockRow).getByRole('link', { name: 'NIFTY 25000 CE' })).toHaveAttribute(
      'href',
      '#trades',
    )
    expect(lines[1]).toHaveTextContent('+₹7,635')
    expect(lines[1]).toHaveTextContent('₹24,92,365')

    expect(lines[2]).toHaveTextContent('Settled')
    expect(lines[2]).toHaveTextContent('−₹7,635')
    expect(lines[2]).toHaveTextContent('+₹1,740')
    expect(lines[2]).toHaveTextContent('₹25,01,740')

    expect(lines[3]).toHaveTextContent('Withdrawal')
    expect(lines[3]).toHaveTextContent('−₹26,00,000')
    expect(lines[3]).toHaveTextContent('−₹98,260')
  })

  it('shows the newest cash move first by default', async () => {
    setup()
    const lines = await screen.findAllByTestId('statement-row')
    expect(lines.map((l) => within(l).getAllByRole('cell')[1]?.textContent)).toEqual([
      'Withdrawal',
      'Settled',
      'Blocked',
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

  it('no longer shows the summary cards, and points to the Trades page', async () => {
    setup()
    await screen.findAllByTestId('statement-row')
    expect(screen.queryByTestId('stats-overall')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Trades page' })).toHaveAttribute('href', '#trades')
  })

  it('asks the server for the market, kind and dates chosen', async () => {
    const { load } = setup()
    await screen.findAllByTestId('statement-row')
    expect(load).toHaveBeenLastCalledWith(
      { index: '', kind: '', from: '', to: '' },
      expect.any(AbortSignal),
    )
    fireEvent.change(screen.getByLabelText('Market'), { target: { value: 'GOLD' } })
    fireEvent.change(screen.getByLabelText('Kind'), { target: { value: 'SETTLE' } })
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } })
    await waitFor(() => {
      expect(load).toHaveBeenLastCalledWith(
        { index: 'GOLD', kind: 'SETTLE', from: '2026-11-01', to: '' },
        expect.any(AbortSignal),
      )
    })
  })

  it('refetches when a trade changes or cash moves', async () => {
    const { load, rerender } = setup()
    await screen.findAllByTestId('statement-row')
    expect(load).toHaveBeenCalledTimes(1)
    rerender(1, 1)
    await waitFor(() => {
      expect(load).toHaveBeenCalledTimes(2)
    })
    rerender(1, 2)
    await waitFor(() => {
      expect(load).toHaveBeenCalledTimes(3)
    })
  })

  it("shows another app's market's trade as a plain row: its money, no link", async () => {
    const other: StatementRowOut = {
      ts: T0 + 900_000,
      kind: 'SETTLE',
      held: -42_000,
      cash: -1_250,
      balance: 2_498_750,
      blocked: 0,
      available: 2_498_750,
      trade_id: 'g1',
      index: 'GOLD',
      direction: 'SELL_FUT',
      strike: 0,
      trading_symbol: 'GOLD FUT 05 FEB 27',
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
      "Another app's market: its detail is on that app's Trades page",
    )
    // the money is shown as for any row, so the balance adds up
    expect(plain).toHaveTextContent('Settled')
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
    render(<BankPage markets={[]} revision={0} cashMoves={0} load={load} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load the statement: boom')
  })
})
