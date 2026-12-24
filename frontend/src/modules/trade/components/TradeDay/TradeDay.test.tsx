import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useTradeStore } from '../../store'
import { closedTrade, makeShareEvent, soldLot, trade } from '../../test/fixtures'
import type { PaperTradeOut, TradeDayOut } from '../../types'
import type { LoadDay } from './TradeDay'
import { TradeDay } from './TradeDay'

const ist = (text: string) => Date.parse(`${text}+05:30`)
const TODAY = '2026-12-23'

const won = closedTrade('w', 3000, { entry_ts: ist('2026-12-23T10:00:00') })
const lost = closedTrade('l', -800, { entry_ts: ist('2026-12-23T11:00:00') })
/** opened yesterday, closed today */
const carried = closedTrade('c', 950, {
  entry_ts: ist('2026-12-22T14:00:00'),
  exit_ts: ist('2026-12-23T09:30:00'),
})
const open: PaperTradeOut = { ...trade, id: 'o', entry_ts: ist('2026-12-23T12:00:00') }

const makeDay = (over: Partial<TradeDayOut> = {}): TradeDayOut => ({
  day: TODAY,
  today: true,
  trades: [open, lost, won, carried],
  shares: [],
  share_events: [],
  cash: {
    start: 2_492_398,
    paid_in: 18_400,
    paid_out: -15_250,
    end: 2_495_548,
    arriving: 9_100,
  },
  ...over,
})

function setup(day: TradeDayOut, latest: PaperTradeOut[] = []) {
  const load = vi.fn<LoadDay>(() => Promise.resolve(day))
  const ui = (marketDay: string, revision: string) => (
    <TradeDay marketDay={marketDay} revision={revision} latest={latest} load={load} />
  )
  const { rerender } = render(ui(TODAY, 'a'))
  return {
    load,
    update: async (marketDay: string, revision: string) => {
      await act(async () => {
        rerender(ui(marketDay, revision))
        await Promise.resolve()
      })
    },
  }
}

const figure = (id: string) => screen.getByTestId(`summary-day-${id}`)

beforeEach(() => {
  useTradeStore.setState({ chartTradeId: null })
})

describe('Today, at the head of the Analytics tab', () => {
  it('adds the open trades to what the closed ones made', async () => {
    setup(makeDay())
    expect(await screen.findByRole('heading')).toHaveTextContent('Today 23/12/2026')
    expect(await screen.findByTestId('summary-day-net')).toHaveTextContent('+₹3,740')
    expect(figure('closed')).toHaveTextContent('+₹3,1503 trades')
    expect(figure('open')).toHaveTextContent('+₹5901 trade')
    expect(figure('hit')).toHaveTextContent('67%2 won · 1 lost')
    expect(figure('charges')).toHaveTextContent('−₹60')
  })

  it('has the cash from the start of the day to now, and what comes later', async () => {
    setup(makeDay())
    expect(await screen.findByTestId('summary-day-cash-start')).toHaveTextContent('₹24,92,398')
    expect(figure('cash-in')).toHaveTextContent('+₹18,400')
    expect(figure('cash-out')).toHaveTextContent('−₹15,250')
    expect(figure('cash-end')).toHaveTextContent('Cash now₹24,95,548')
    expect(figure('cash-later')).toHaveTextContent('+₹9,100')
  })

  it('lists each trade, open ones first, a carried one with the day it was opened', async () => {
    setup(makeDay())
    await screen.findByTestId('day-trade-o')
    expect(screen.getAllByTestId(/^day-trade-/).map((r) => r.dataset.testid)).toEqual([
      'day-trade-o',
      'day-trade-l',
      'day-trade-w',
      'day-trade-c',
    ])
    expect(screen.getByTestId('day-trade-o')).toHaveTextContent('Open+₹590')
    expect(screen.getByTestId('day-trade-l')).toHaveTextContent('Stop−₹800')
    expect(screen.getByTestId('day-trade-c')).toHaveTextContent('22/12 14:00')
    fireEvent.click(screen.getByTestId('day-trade-w').querySelector('button') ?? document.body)
    expect(useTradeStore.getState().chartTradeId).toBe('w')
  })

  it('adds the shares sold that day, apart from the trades', async () => {
    setup(makeDay({ shares: [soldLot({ net: 260 }), soldLot({ id: 'l2', net: -100 })] }))
    expect(await screen.findByTestId('summary-day-net')).toHaveTextContent('+₹3,900')
    expect(figure('shares')).toHaveTextContent('+₹1602 purchases sold · charges ₹190')
    expect(figure('closed')).toHaveTextContent('+₹3,1503 trades')
    expect(screen.getByTestId('sold-l2')).toHaveTextContent('−₹100')
  })

  it('adds what company events made on the shares held', async () => {
    const taxed = makeShareEvent({ id: 2, gross: 12_000, tax: 1_200, net: 10_800 })
    setup(makeDay({ trades: [], share_events: [makeShareEvent(), taxed] }))
    expect(await screen.findByTestId('summary-day-net')).toHaveTextContent('+₹11,070')
    expect(figure('events')).toHaveTextContent('+₹11,070after ₹1,200 tax')
    expect(screen.getByTestId('event-2')).toHaveTextContent('₹10,800 on 14/12/2026')
    expect(screen.queryByText('No trades today.')).toBeNull()
  })

  it('says nothing of trades on a day that only sold shares', async () => {
    setup(makeDay({ trades: [], shares: [soldLot()] }))
    expect(await screen.findByTestId('sold-l1')).toBeInTheDocument()
    expect(screen.queryByText('No trades today.')).toBeNull()
  })

  it("follows the socket's copy of an open trade", async () => {
    setup(makeDay({ trades: [open] }), [{ ...open, live_net: -1_200 }])
    expect(await screen.findByTestId('summary-day-net')).toHaveTextContent('−₹1,200')
  })

  it('has no net while an open trade has no price', async () => {
    setup(makeDay({ trades: [won, { ...open, live_net: null }] }))
    expect(await screen.findByTestId('summary-day-net')).toHaveTextContent('—')
    expect(figure('closed')).toHaveTextContent('+₹3,000')
  })

  it('shows the cash on a day with no trades', async () => {
    setup(makeDay({ trades: [] }))
    expect(await screen.findByText('No trades today.')).toBeInTheDocument()
    expect(figure('cash-end')).toHaveTextContent('₹24,95,548')
    expect(screen.queryByTestId('summary-day-shares')).toBeNull()
  })

  it('refetches when a trade or the cash changes, and when the day turns', async () => {
    const { load, update } = setup(makeDay())
    await screen.findByTestId('day-trade-o')
    expect(load).toHaveBeenCalledTimes(1)
    await update(TODAY, 'b')
    expect(load).toHaveBeenCalledTimes(2)
    await update('2026-12-24', 'b')
    expect(load).toHaveBeenCalledTimes(3)
    expect(load.mock.lastCall?.[0]).toBe('')
  })

  it('shows an earlier day, a trade closed after it held overnight, and comes back', async () => {
    const { load } = setup(makeDay({ day: '2026-12-22', today: false, trades: [carried] }))
    await screen.findByTestId('day-trade-c')
    fireEvent.change(screen.getByLabelText('Day'), { target: { value: '2026-12-22' } })
    expect(load.mock.lastCall?.[0]).toBe('2026-12-22')
    expect(await screen.findByRole('heading')).toHaveTextContent(/^22\/12\/2026$/)
    expect(screen.getByTestId('day-trade-c')).toHaveTextContent('Held overnight—')
    expect(figure('net')).toHaveTextContent('₹0')
    expect(figure('cash-end')).toHaveTextContent('Cash at end')
    fireEvent.click(screen.getByRole('button', { name: 'Back to today' }))
    expect(load.mock.lastCall?.[0]).toBe('')
    expect(screen.queryByRole('button', { name: 'Back to today' })).toBeNull()
  })

  it('says why the day could not be loaded', async () => {
    const load = vi.fn<LoadDay>(() => Promise.reject(new Error('no network')))
    render(<TradeDay marketDay={TODAY} revision="" load={load} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('no network')
  })
})
