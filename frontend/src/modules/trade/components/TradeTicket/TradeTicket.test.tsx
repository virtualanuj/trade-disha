import { act, fireEvent, render, screen } from '@testing-library/react'

import type { TicketTarget } from '../../../../core/api/types'
import type { TicketOut } from '../../types'
import { forgetLots, rememberLots, rememberedLots } from '../../lib/ticket'
import { trade } from '../../test/fixtures'
import { TradeTicket } from './TradeTicket'

afterEach(forgetLots)

const target: TicketTarget = { index: 'NIFTY', direction: 'BUY_CE', strike: 25050 }
const ticket: TicketOut = {
  index: 'NIFTY',
  direction: 'BUY_CE',
  instrument_key: 'NSE_FO|Y',
  trading_symbol: 'NIFTY 25050 CE 17 NOV 26',
  strike: 25050,
  expiry: '2026-11-17',
  lots: 1,
  qty: 65,
  tick: 0.05,
  ltp: 80,
  ltp_ts: 1,
  fill: 80,
  target: 104,
  stop: 68,
  cost: 60,
  charges: [
    { name: 'Brokerage', amount: 40 },
    { name: 'Transaction tax', amount: 20 },
  ],
  entry_charges: 60,
  exit_fixed: 0,
  exit_pct: 0,
  needed: 5260,
  available: 2_500_000,
  refusal: null,
  carry_until: '2026-11-17',
  carry_refusal: null,
  intraday_refusal: null,
}

async function show(over: Partial<TicketOut> = {}, ltp: number | null = 81) {
  const load = vi.fn().mockResolvedValue({ ...ticket, ...over })
  const open = vi.fn().mockResolvedValue({ ...trade, manual: true })
  const onClose = vi.fn()
  const onOpened = vi.fn()
  render(
    <TradeTicket
      target={target}
      ltp={ltp}
      onClose={onClose}
      onOpened={onOpened}
      load={load}
      open={open}
    />,
  )
  await screen.findByText('NIFTY 25050 CE 17 NOV 26 · exp 17/11/2026')
  return { load, open, onClose, onOpened }
}

const box = (name: string) => screen.getByRole('spinbutton', { name })

describe('TradeTicket', () => {
  it('shows the contract, the live price, the money and the signal rule levels', async () => {
    const { load } = await show()
    expect(load).toHaveBeenCalledWith(target, expect.any(AbortSignal))
    expect(screen.getByRole('dialog', { name: 'Paper trade NIFTY 25050 CE' })).toBeInTheDocument()
    expect(screen.getByTestId('ticket-ltp')).toHaveTextContent('81.00') // the socket's, not 80
    expect(screen.getByTestId('trade-ticket')).toHaveTextContent('Needed to open₹5,260')
    expect(screen.getByTestId('trade-ticket')).toHaveTextContent('Free for options₹25,00,000')
    expect(box('Target')).toHaveValue(104)
    expect(box('Stop')).toHaveValue(68)
    expect(screen.getByTestId('ticket-levels-note')).toHaveTextContent(
      'worked out again at the fill',
    )
  })

  it('shows the net P&L at the target and the stop, from the price now', async () => {
    await show() // 81 now, 65 units, ₹60 cost; target 104, stop 68
    const pnl = screen.getByTestId('level-pnl')
    expect(pnl).toHaveTextContent('At target +₹1,435')
    expect(pnl).toHaveTextContent('At stop −₹905')
    fireEvent.change(box('Target'), { target: { value: '110' } })
    expect(pnl).toHaveTextContent('At target +₹1,825')
    fireEvent.change(box('Stop'), { target: { value: '' } })
    expect(pnl).toHaveTextContent('At stop —')
  })

  it('opens intraday unless Carry is picked', async () => {
    const { open } = await show()
    expect(screen.getByRole('radio', { name: 'Intraday' })).toBeChecked()
    fireEvent.click(screen.getByRole('radio', { name: 'Carry' }))
    expect(screen.getByTestId('carry-note')).toHaveTextContent('until 17/11/2026 at the latest')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledWith(target, { quoted: 81, target: null, stop: null }, 'CARRY')
  })

  it('says why a contract cannot be carried', async () => {
    await show({ carry_until: null, carry_refusal: 'too near the contract’s delivery period' })
    expect(screen.getByRole('radio', { name: 'Carry' })).toBeDisabled()
    expect(screen.getByTestId('carry-note')).toHaveTextContent('delivery period')
  })

  it('offers only a trade to carry once the intraday day is over', async () => {
    await show({ intraday_refusal: 'past the square-off time for intraday trades' })
    expect(screen.getByRole('radio', { name: 'Intraday' })).toBeDisabled()
    expect(screen.getByTestId('intraday-note')).toHaveTextContent('past the square-off time')
    const button = screen.getByRole('button', { name: 'Open paper trade' })
    expect(button).toBeDisabled() // Intraday is still the choice: the trader picks Carry
    fireEvent.click(screen.getByRole('radio', { name: 'Carry' }))
    expect(button).toBeEnabled()
  })

  it('lists what both orders are charged', async () => {
    await show()
    expect(screen.getByTestId('charges')).toHaveTextContent('₹60')
    fireEvent.click(screen.getByRole('button', { name: /Charges/ }))
    expect(screen.getByTestId('charge-lines')).toHaveTextContent('Transaction tax₹20.00')
  })

  it('opens at the ask, as far above the price now as it was on the ticket', async () => {
    const { open } = await show({ ltp: 80, fill: 80.5 }) // 81 now, so 81.5
    expect(screen.getByTestId('ticket-ltp')).toHaveTextContent('81.00')
    expect(screen.getByText('You buy at')).toBeInTheDocument()
    expect(screen.getByTestId('ticket-fill')).toHaveTextContent('81.50')
    // 104 - 81.5 over 65 units, less ₹60
    expect(screen.getByTestId('level-pnl')).toHaveTextContent('At target +₹1,403')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledWith(
      target,
      { quoted: 81.5, target: null, stop: null },
      'INTRADAY',
    )
  })

  it('works a short future’s P&L the other way round', async () => {
    const load = vi.fn().mockResolvedValue({
      ...ticket,
      index: 'GOLD',
      direction: 'SELL_FUT',
      qty: 30,
      tick: 1,
      target: 134_000,
      stop: 135_500,
    })
    render(
      <TradeTicket
        target={{ index: 'GOLD', direction: 'SELL_FUT', strike: null }}
        ltp={135_000}
        onClose={vi.fn()}
        onOpened={vi.fn()}
        load={load}
      />,
    )
    const pnl = await screen.findByTestId('level-pnl')
    expect(pnl).toHaveTextContent('At target +₹29,940')
    expect(pnl).toHaveTextContent('At stop −₹15,060')
  })

  it('opens with the signal rule left to the server when nothing was typed', async () => {
    const { open, onOpened, onClose } = await show()
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledWith(target, { quoted: 81, target: null, stop: null }, 'INTRADAY')
    expect(onOpened).toHaveBeenCalledWith(expect.objectContaining({ manual: true }))
    expect(onClose).toHaveBeenCalled()
  })

  it('says when the price is no longer live, and records no quote', async () => {
    const load = vi.fn().mockResolvedValue(ticket)
    const open = vi.fn().mockResolvedValue({ ...trade, manual: true })
    render(
      <TradeTicket
        target={target}
        ltp={null}
        ltpGone // the strike left the chain's window
        onClose={vi.fn()}
        onOpened={vi.fn()}
        load={load}
        open={open}
      />,
    )
    expect(await screen.findByTestId('ticket-ltp')).toHaveTextContent('80.00')
    expect(screen.getByTestId('ticket-ltp-gone')).toHaveTextContent('not live')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledWith(
      target,
      { quoted: null, target: null, stop: null },
      'INTRADAY',
    )
  })

  it('sends typed levels as typed', async () => {
    const { open } = await show()
    fireEvent.change(box('Target'), { target: { value: '120.45' } })
    expect(screen.getByTestId('ticket-levels-note')).toHaveTextContent(
      'Your level to the nearest ₹0.05; the other set at the fill.',
    )
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledWith(
      target,
      { quoted: 81, target: 120.45, stop: null },
      'INTRADAY',
    )
  })

  it.each([
    ['an option', 0.05, '₹0.05'],
    ['an MCX future', 1, '₹1'],
  ])('steps the boxes by the tick and names it: %s', async (_, tick, named) => {
    await show({ tick })
    expect(box('Target')).toHaveAttribute('step', String(tick))
    expect(box('Stop')).toHaveAttribute('step', String(tick))
    fireEvent.change(box('Target'), { target: { value: '120' } })
    fireEvent.change(box('Stop'), { target: { value: '70' } })
    expect(screen.getByTestId('ticket-levels-note')).toHaveTextContent(
      `Your levels, to the nearest ${named}.`,
    )
  })

  it('shows a refusal and will not open', async () => {
    await show({ refusal: 'no new trades after 15:00' })
    expect(screen.getByTestId('ticket-refusal')).toHaveTextContent(
      'Cannot open now: no new trades after 15:00',
    )
    expect(screen.getByRole('button', { name: 'Open paper trade' })).toBeDisabled()
  })

  it('asks again while it shows a refusal, and can open once the server allows it', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const { load } = await show({ refusal: 'the feed is down' })
      expect(load).toHaveBeenCalledTimes(1)
      load.mockResolvedValue(ticket)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5_000)
      })
      expect(load).toHaveBeenCalledTimes(2)
      expect(screen.queryByTestId('ticket-refusal')).not.toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Open paper trade' })).toBeEnabled()
      // nothing refused: the ticket is not asked for again
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15_000)
      })
      expect(load).toHaveBeenCalledTimes(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('reports the server refusing the open and stays open', async () => {
    const { open, onClose } = await show()
    open.mockRejectedValueOnce(new Error('the target 70 must be above the price 81'))
    fireEvent.change(box('Target'), { target: { value: '70' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Not opened: the target 70 must be above the price 81',
    )
    expect(onClose).not.toHaveBeenCalled()
  })

  it('refuses a box that is not a number without asking the server', async () => {
    const { open } = await show()
    fireEvent.change(box('Stop'), { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
    expect(screen.getByRole('alert')).toHaveTextContent('enter a number')
    expect(open).not.toHaveBeenCalled()
  })

  it('closes on Escape, Cancel and the backdrop', async () => {
    const { onClose } = await show()
    fireEvent.keyDown(window, { key: 'Escape' })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    fireEvent.click(screen.getByTestId('ticket-backdrop'))
    expect(onClose).toHaveBeenCalledTimes(3)
  })

  it('says why a ticket could not be loaded', async () => {
    const load = vi.fn().mockRejectedValue(new Error('no such contract to trade here'))
    render(
      <TradeTicket target={target} ltp={null} onClose={vi.fn()} onOpened={vi.fn()} load={load} />,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('no such contract to trade here')
  })

  it('names a future by its side', async () => {
    const load = vi.fn().mockResolvedValue({ ...ticket, index: 'GOLD', direction: 'SELL_FUT' })
    render(
      <TradeTicket
        target={{ index: 'GOLD', direction: 'SELL_FUT', strike: null }}
        ltp={135_000}
        onClose={vi.fn()}
        onOpened={vi.fn()}
        load={load}
      />,
    )
    expect(
      await screen.findByRole('dialog', { name: 'Paper trade GOLD FUT short' }),
    ).toHaveTextContent('SELL')
    expect(screen.getByRole('spinbutton', { name: 'Target' }).closest('label')).toHaveAttribute(
      'title',
      'below the price',
    )
  })
})

describe('TradeTicket lots for a future', () => {
  const mini: TicketTarget = {
    index: 'GOLD',
    direction: 'BUY_FUT',
    strike: null,
    contract: 'GOLDM',
  }
  const futureTicket: TicketOut = {
    ...ticket,
    index: 'GOLD',
    direction: 'BUY_FUT',
    trading_symbol: 'GOLDM FUT 04 DEC 26',
    expiry: '2026-12-04',
    strike: 0,
    lots: 3,
    qty: 30,
    tick: 1,
  }

  async function showFuture() {
    const load = vi.fn((t: TicketTarget) =>
      Promise.resolve({ ...futureTicket, lots: t.lots ?? 3, qty: (t.lots ?? 3) * 10 }),
    )
    const open = vi.fn().mockResolvedValue({ ...trade, manual: true })
    render(
      <TradeTicket
        target={mini}
        ltp={135_000}
        onClose={vi.fn()}
        onOpened={vi.fn()}
        load={load}
        open={open}
      />,
    )
    await screen.findByText('GOLDM FUT 04 DEC 26 · exp 04/12/2026')
    return { load, open }
  }

  it('names the mini and starts from the contract default lots', async () => {
    const { load } = await showFuture()
    expect(screen.getByRole('dialog', { name: 'Paper trade GOLDM FUT long' })).toBeInTheDocument()
    expect(box('Lots')).toHaveValue(3)
    expect(screen.getByText('3 lots · 30')).toBeInTheDocument()
    expect(load).toHaveBeenCalledWith(mini, expect.any(AbortSignal))
  })

  it('asks the server again for typed lots and opens with them', async () => {
    const { load, open } = await showFuture()
    fireEvent.change(box('Lots'), { target: { value: '5' } })
    expect(await screen.findByText('5 lots · 50')).toBeInTheDocument()
    expect(load).toHaveBeenLastCalledWith({ ...mini, lots: 5 }, expect.any(AbortSignal))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledWith({ ...mini, lots: 5 }, expect.anything(), 'INTRADAY')
  })

  it('keeps the form when a re-quote for typed lots fails, so the lots can be fixed', async () => {
    const { load } = await showFuture()
    load.mockRejectedValueOnce(new Error('ticket refused'))
    fireEvent.change(box('Lots'), { target: { value: '5' } })
    expect(await screen.findByRole('alert')).toHaveTextContent('ticket refused')
    expect(box('Lots')).toHaveValue(5) // still there to change
    fireEvent.change(box('Lots'), { target: { value: '4' } })
    expect(await screen.findByText('4 lots · 40')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('will not open with lots that are not a whole number from 1 to 100', async () => {
    const { load, open } = await showFuture()
    const calls = load.mock.calls.length
    fireEvent.change(box('Lots'), { target: { value: '0' } })
    fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
    expect(screen.getByRole('alert')).toHaveTextContent('lots must be a whole number from 1 to 100')
    expect(open).not.toHaveBeenCalled()
    expect(load.mock.calls.length).toBe(calls) // not asked again for a bad number
  })

  it('remembers the lots a contract opened with for its next ticket', async () => {
    const { open } = await showFuture()
    fireEvent.change(box('Lots'), { target: { value: '5' } })
    await screen.findByText('5 lots · 50')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalled()
    expect(rememberedLots('GOLDM')).toBe(5)
    expect(rememberedLots('GOLD')).toBeUndefined()
  })
})

describe('TradeTicket lots for an option', () => {
  async function showOption() {
    const load = vi.fn((t: TicketTarget) =>
      Promise.resolve({ ...ticket, lots: t.lots ?? 1, qty: (t.lots ?? 1) * 65 }),
    )
    const open = vi.fn().mockResolvedValue({ ...trade, manual: true })
    render(
      <TradeTicket
        target={target}
        ltp={81}
        onClose={vi.fn()}
        onOpened={vi.fn()}
        load={load}
        open={open}
      />,
    )
    await screen.findByText('NIFTY 25050 CE 17 NOV 26 · exp 17/11/2026')
    return { load, open }
  }

  it('has a lots box starting at the default, and opens with typed lots', async () => {
    const { load, open } = await showOption()
    expect(box('Lots')).toHaveValue(1)
    expect(screen.getByText('default for the contract')).toBeInTheDocument()
    fireEvent.change(box('Lots'), { target: { value: '2' } })
    expect(await screen.findByText('2 lots · 130')).toBeInTheDocument()
    expect(load).toHaveBeenLastCalledWith({ ...target, lots: 2 }, expect.any(AbortSignal))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Open paper trade' }))
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledWith({ ...target, lots: 2 }, expect.anything(), 'INTRADAY')
    expect(rememberedLots('NIFTY')).toBe(2)
  })

  it('starts from the lots the index last opened with', async () => {
    rememberLots('NIFTY', 4)
    const { load } = await showOption()
    expect(box('Lots')).toHaveValue(4)
    expect(load).toHaveBeenCalledWith({ ...target, lots: 4 }, expect.any(AbortSignal))
    expect(screen.getByText('4 lots · 260')).toBeInTheDocument()
  })
})
