import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { NEVER, stubFetch } from '../../../../core/test/fetch'
import type { ShareBookOut, ShareReason } from '../../types'
import {
  makeAuction,
  makeBook,
  makeFunded,
  makeLot,
  makePosition,
  makeShareEvent,
  makeShareOrder,
  makeShort,
  soldLot,
} from '../../test/fixtures'
import { mistype } from '../../test/mistype'
import { ShareBook } from './ShareBook'

const TODAY = '2026-11-12'
const show = (book: Partial<ShareBookOut> = {}, calls: object = {}) =>
  render(<ShareBook book={makeBook(book)} today={TODAY} {...calls} />)
const section = (name: string) => within(screen.getByRole('region', { name }))
const settle = (act_: () => void) =>
  act(async () => {
    act_()
    await Promise.resolve()
  })

describe('the Trade page’s Shares view', () => {
  beforeEach(() => {
    stubFetch(NEVER)
  })

  it('says so when nothing is held and nothing was ordered', () => {
    show()
    expect(section('Holdings').getByText('No shares held.')).toBeInTheDocument()
    expect(section('Orders').getByText('No orders today.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Intraday' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Sold today' })).not.toBeInTheDocument()
  })

  it('says why there is no book', () => {
    render(<ShareBook book={makeBook({ reason: 'shares are not loaded' })} today={TODAY} />)
    expect(screen.getByTestId('share-book')).toHaveTextContent('shares are not loaded')
  })

  it('shows each holding at the price now, and what they come to', () => {
    show({
      holdings: [
        makePosition(),
        makePosition({
          symbol: 'TCS',
          cost: 30_000,
          value: 29_000,
          net: -1100,
          day_gross: -50,
          settled: 4,
        }),
      ],
    })
    const rows = section('Holdings')
    const reliance = rows.getByTestId('held-RELIANCE')
    expect(reliance).toHaveTextContent('RELIANCE101,290.001,300.00₹12,900₹12,999+₹129+₹4')
    expect(rows.getByTestId('held-TCS')).toHaveTextContent('6 on the way')
    expect(rows.getByTestId('held-total')).toHaveTextContent('₹42,900₹41,999+₹79−₹1,096')
  })

  it('opens a holding into its purchases, with when each settles and its tax term', () => {
    const position = makePosition({
      lots: [
        makeLot({ day: '2025-10-01', settles_on: '2025-10-03' }),
        makeLot({ id: 'l2', qty: 3, price: 1310, settles_on: '2026-11-13' }),
      ],
    })
    show({ holdings: [position] })
    expect(screen.queryByTestId('lot-l1')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Purchases of RELIANCE' }))
    expect(screen.getByTestId('lot-l1')).toHaveTextContent('01/10/2025101,290.00₹12,900long term')
    expect(screen.getByTestId('lot-l2')).toHaveTextContent('in the account on 13/11/2026')
  })

  it('says which bonus shares are not on sale yet', () => {
    const lots = [makeLot(), makeLot({ id: 'b', qty: 30, bonus: true, settles_on: '2026-11-16' })]
    show({ holdings: [makePosition({ qty: 40, settled: 10, locked: 30, lots })] })
    const held = screen.getByTestId('held-RELIANCE')
    expect(held).toHaveTextContent('30 on sale from 16/11/2026')
    expect(held).not.toHaveTextContent('on the way')
    fireEvent.click(screen.getByRole('button', { name: 'Purchases of RELIANCE' }))
    expect(screen.getByTestId('lot-b')).toHaveTextContent('bonus, on sale from 16/11/2026')
  })

  it('counts a bonus share’s tax term from when it was listed, not from the purchase', () => {
    const lots = [
      makeLot({ day: '2025-10-01', settles_on: '2025-10-03' }),
      makeLot({ id: 'b', day: '2025-10-01', settles_on: '2026-03-02', bonus: true }),
    ]
    show({ holdings: [makePosition({ lots })] })
    fireEvent.click(screen.getByRole('button', { name: 'Purchases of RELIANCE' }))
    expect(screen.getByTestId('lot-l1')).toHaveTextContent('long term')
    expect(screen.getByTestId('lot-b')).toHaveTextContent('short term')
    // its date is the purchase's it came from: marked, or it reads as short term after a year
    const mark = within(screen.getByTestId('lot-b')).getByText('bonus')
    expect(mark).toHaveAttribute('title', expect.stringContaining('listed on 02/03/2026'))
    expect(within(screen.getByTestId('lot-l1')).queryByText('bonus')).not.toBeInTheDocument()
  })

  it('sells nothing of a share that waits for news of a split, and says why', () => {
    show({ holdings: [makePosition({ paused: 'a split may have changed it' })] })
    expect(screen.getByText('paused')).toHaveAttribute('title', 'a split may have changed it')
    const sell = screen.getByRole('button', { name: 'Sell RELIANCE' })
    expect(sell).toBeDisabled()
    expect(sell).toHaveAttribute('title', 'a split may have changed it')
  })

  it('has a box for the company events, with none it is left out', () => {
    const { unmount } = show()
    expect(screen.queryByRole('region', { name: 'Company events' })).not.toBeInTheDocument()
    unmount()
    show({ events: [makeShareEvent()] })
    expect(section('Company events').getByTestId('event-1')).toBeInTheDocument()
  })

  it('corrects a holding whose event the broker never listed', async () => {
    const correct = vi.fn().mockResolvedValue({})
    show({ holdings: [makePosition()] }, { correct })
    fireEvent.click(screen.getByRole('button', { name: 'Purchases of RELIANCE' }))
    fireEvent.click(screen.getByRole('button', { name: 'Correct by hand' }))
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Shares held' }), {
      target: { value: '20' },
    })
    await settle(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    })
    expect(correct).toHaveBeenCalledWith('RELIANCE', { qty: 20, average: 1290, cash: 0 })
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
  })

  it('sells a holding from its row', () => {
    show({ holdings: [makePosition()] })
    fireEvent.click(section('Holdings').getByRole('button', { name: 'Sell RELIANCE' }))
    expect(screen.getByRole('radio', { name: 'Sell' })).toBeChecked()
    expect(screen.getByRole('spinbutton', { name: 'Quantity' })).toHaveValue(10)
  })

  it('sets a target and takes a stop off', async () => {
    const saveLevels = vi.fn().mockResolvedValue({ target: 1400, stop: null })
    show({ holdings: [makePosition({ stop: 1200 })] }, { saveLevels })
    fireEvent.click(screen.getByRole('button', { name: 'Levels of RELIANCE' }))
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Target' }), {
      target: { value: '1400' },
    })
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Stop' }), { target: { value: '' } })
    await settle(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    })
    expect(saveLevels).toHaveBeenCalledWith('RELIANCE', 'DELIVERY', { target: 1400, stop: null })
    expect(screen.queryByRole('spinbutton', { name: 'Target' })).not.toBeInTheDocument()
  })

  it('saves nothing while a box holds no number, so a typo is never "none"', async () => {
    const saveLevels = vi.fn()
    const change = vi.fn()
    show(
      { holdings: [makePosition({ stop: 1200 })], orders: [makeShareOrder()] },
      { saveLevels, change },
    )
    for (const [open, name] of [
      ['Levels of RELIANCE', 'Stop'],
      ['Change RELIANCE order', 'Limit price'],
    ] as const) {
      fireEvent.click(screen.getByRole('button', { name: open }))
      mistype(screen.getByRole('spinbutton', { name }))
      await settle(() => {
        fireEvent.click(screen.getByRole('button', { name: 'Save' }))
      })
      expect(screen.getByRole('alert')).toHaveTextContent('Not changed: one box is not a number')
      fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    }
    expect(saveLevels).not.toHaveBeenCalled()
    expect(change).not.toHaveBeenCalled()
  })

  it('keeps intraday shares apart, with the margin they hold', () => {
    show({
      positions: [makePosition({ product: 'INTRADAY', margin: 2580 })],
    })
    expect(section('Intraday').getByTestId('held-RELIANCE')).toHaveTextContent('margin ₹2,580')
  })

  it('shows a short beside the rest, to be bought back', () => {
    show({ positions: [makeShort({ sellable: 0 }), makePosition({ symbol: 'TCS' })] })
    const row = section('Intraday').getByTestId('held-RELIANCE')
    expect(row).toHaveTextContent('sold short, margin ₹2,620')
    expect(within(row).getByRole('button', { name: 'Buy back RELIANCE' })).toBeDisabled()
    expect(within(row).getByRole('button', { name: 'Sell RELIANCE' })).toBeEnabled()
    // what one was sold for and what the other cost are not one sum
    expect(screen.getByTestId('held-total')).toHaveTextContent('Together——+₹257+₹8')
    fireEvent.click(screen.getByRole('button', { name: 'Sales of RELIANCE' }))
    expect(screen.getByRole('columnheader', { name: 'Sold on' })).toBeInTheDocument()
  })

  it('has a box for the shares that wait for the auction', () => {
    show({ auctions: [makeAuction()] })
    const row = section('Waiting for the auction').getByTestId('auction-RELIANCE')
    expect(row).toHaveTextContent('RELIANCE101,310.001,300.0012/11/202613/11/2026₹4,600')
  })

  it('names the orders of a short sale, and what the auction did', () => {
    const over = { state: 'filled', filled: 10, limit: null, short: true } as const
    const sold = { product: 'AUCTION', reason: 'auction', short: true } as const
    show({
      orders: [
        makeShareOrder({ ...over, side: 'SELL', product: 'INTRADAY' }),
        makeShareOrder({ ...over, id: 'o2', product: 'INTRADAY' }),
        makeShareOrder({ ...over, id: 'o3', product: 'AUCTION', reason: 'auction' }),
      ],
      closed: [soldLot({ ...sold, price: 1310, sold_price: 1572 })],
    })
    expect(screen.getByTestId('order-o1')).toHaveTextContent('Sell short')
    expect(screen.getByTestId('order-o2')).toHaveTextContent('Buy back')
    expect(screen.getByTestId('order-o3')).toHaveTextContent(/Auction$/)
    const row = screen.getByTestId('sold-l1')
    // bought on, sold on, bought at, sold for
    expect(row).toHaveTextContent('15/11/202612/11/20261,572.001,310.00')
    expect(row).toHaveTextContent('Short sale at the auction')
  })

  it('lists today’s orders: what filled, what waits, what lapsed', () => {
    show({
      orders: [
        makeShareOrder({ filled: 3, average: 1279.5 }),
        makeShareOrder({
          id: 'o2',
          side: 'SELL',
          limit: null,
          state: 'filled',
          filled: 10,
          average: 1299.9,
          charged: 55.2,
          reason: 'stop',
        }),
        makeShareOrder({ id: 'o3', state: 'lapsed' }),
      ],
    })
    expect(screen.getByTestId('order-o1')).toHaveTextContent('Buy3 of 101,280.001,279.50')
    expect(screen.getByTestId('order-o1')).toHaveTextContent('Waiting')
    expect(screen.getByTestId('order-o2')).toHaveTextContent('Sell10Market1,299.90₹55Filled')
    expect(screen.getByTestId('order-o2')).toHaveTextContent('at the stop')
    expect(screen.getByTestId('order-o3')).toHaveTextContent('Lapsed')
    expect(screen.getAllByRole('button', { name: /^Withdraw/ })).toHaveLength(1)
  })

  it('leaves the orders the app placed to the app', () => {
    const waiting = (reason: ShareReason, symbol: string) =>
      makeShareOrder({ id: symbol, symbol, reason, state: 'open', filled: 0, side: 'SELL' })
    show({
      orders: [
        waiting('hand', 'TCS'),
        waiting('stop', 'INFY'),
        waiting('square_off', 'SBIN'),
        waiting('margin_call', 'ITC'),
      ],
    })
    const names = (what: string) =>
      screen.queryAllByRole('button', { name: new RegExp(`^${what} `) }).map((b) => b.ariaLabel)
    expect(names('Change')).toEqual(['Change TCS order'])
    expect(names('Withdraw')).toEqual(['Withdraw TCS order', 'Withdraw INFY order'])
  })

  it('changes a waiting order, and keeps the form with the reason when refused', async () => {
    const change = vi
      .fn()
      .mockRejectedValueOnce(new Error('outside today’s limits'))
      .mockResolvedValue(makeShareOrder())
    show({ orders: [makeShareOrder()] }, { change })
    fireEvent.click(screen.getByRole('button', { name: 'Change RELIANCE order' }))
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Quantity' }), {
      target: { value: '12' },
    })
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Limit price' }), {
      target: { value: '' },
    })
    const save = () =>
      settle(() => {
        fireEvent.click(screen.getByRole('button', { name: 'Save' }))
      })
    await save()
    expect(change).toHaveBeenCalledWith('o1', 12, null) // no limit: at the market
    expect(screen.getByRole('alert')).toHaveTextContent('Not changed: outside today’s limits')
    await save()
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
  })

  it('lists the shares sold today with what each made', () => {
    show({ closed: [soldLot()] })
    const row = section('Sold today').getByTestId('sold-l1')
    expect(row).toHaveTextContent('RELIANCE10')
    expect(row).toHaveTextContent('1,290.001,300.00')
    expect(row).toHaveTextContent('+₹5')
    expect(row).not.toHaveTextContent('bonus')
  })

  it('marks the bonus shares among those sold today', () => {
    show({ closed: [soldLot({ bonus: true, settles_on: '2026-11-13' })] })
    const mark = within(section('Sold today').getByTestId('sold-l1')).getByText('bonus')
    expect(mark).toHaveAttribute('title', expect.stringContaining('listed on 13/11/2026'))
  })

  it('brings back earlier days’ orders, with their fills, once a day is picked', async () => {
    const loadDays = vi.fn().mockResolvedValue({
      orders: [makeShareOrder({ id: 'old', state: 'filled', filled: 10, average: 1279.8 })],
      fills: {
        old: [
          { ts: 1, price: 1279.5, qty: 4 },
          { ts: 2, price: 1280, qty: 6 },
        ],
      },
      closed: [soldLot()],
      events: [makeShareEvent()],
    })
    show({}, { loadDays })
    expect(loadDays).not.toHaveBeenCalled()
    await settle(() => {
      fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } })
    })
    expect(loadDays).toHaveBeenCalledWith({ from: '2026-11-01', to: '' }, expect.any(AbortSignal))
    const earlier = section('Earlier days')
    expect(earlier.getByTestId('order-old')).toHaveTextContent('12/11/2026')
    expect(earlier.getByText('1,279.80')).toHaveAttribute('title', '4 at 1,279.50, 6 at 1,280.00')
    expect(earlier.getByTestId('sold-l1')).toBeInTheDocument()
    expect(earlier.getByTestId('event-1')).toBeInTheDocument()
  })

  it('shows the shares bought with borrowed money apart, with the loan and its interest', () => {
    show({ funded: [makeFunded()], interest: 20 })
    const box = screen.getByRole('region', { name: 'Bought with borrowed money' })
    expect(box).toHaveTextContent('interest is ₹20 a day')
    expect(within(box).getByTestId('held-RELIANCE')).toHaveTextContent(
      'yours ₹3,017, borrowed ₹9,883, interest so far ₹40',
    )
    expect(within(box).queryByText(/Margin call/)).not.toBeInTheDocument()
    fireEvent.click(within(box).getByRole('button', { name: 'Purchases of RELIANCE' }))
    expect(within(box).queryByRole('button', { name: 'Correct by hand' })).not.toBeInTheDocument()
  })

  it('says what a margin call wants, and by when', () => {
    show({ funded: [makeFunded({ call_due: '2026-11-19', call_short: 1250 })] })
    expect(section('Bought with borrowed money').getByRole('status')).toHaveTextContent(
      'Margin call on RELIANCE: ₹1,250 short. Sold on 19/11/2026 at the square-off',
    )
  })

  it('pays a loan off once that is confirmed, and says why it cannot', async () => {
    const payOff = vi
      .fn()
      .mockRejectedValueOnce(new Error('not enough money'))
      .mockResolvedValue({})
    show({ funded: [makeFunded()] }, { payOff })
    const click = (name: string) =>
      settle(() => {
        fireEvent.click(screen.getByRole('button', { name }))
      })
    await click('Pay off the loan on RELIANCE')
    expect(payOff).not.toHaveBeenCalled()
    expect(screen.getByTestId('pay-off')).toHaveTextContent('₹9,883')
    await click('Pay it off')
    expect(payOff).toHaveBeenCalledWith('RELIANCE')
    expect(screen.getByRole('alert')).toHaveTextContent('Not paid off: not enough money')
    await click('Pay it off')
    expect(screen.queryByTestId('pay-off')).not.toBeInTheDocument()
  })

  it('sets the levels on them, and trades more of them', async () => {
    const saveLevels = vi.fn().mockResolvedValue({})
    show({ funded: [makeFunded()] }, { saveLevels })
    fireEvent.click(screen.getByRole('button', { name: 'Levels of RELIANCE' }))
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Target' }), {
      target: { value: '1400' },
    })
    await settle(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    })
    expect(saveLevels).toHaveBeenCalledWith('RELIANCE', 'MTF', { target: 1400, stop: null })
    fireEvent.click(screen.getByRole('button', { name: 'Sell RELIANCE' }))
    expect(screen.getByRole('radio', { name: 'MTF' })).toBeChecked()
  })
})

describe('orders for another day', () => {
  it('shows the day an order placed at night is for', () => {
    show({ orders: [makeShareOrder({ day: '2026-11-13' })] })
    expect(screen.getByTestId('order-o1')).toHaveTextContent('Waiting for 13/11/2026')
  })

  it('says why an order lapsed', () => {
    const note = 'the closing auction did not reach it'
    show({ orders: [makeShareOrder({ state: 'lapsed', note })] })
    expect(screen.getByText(`Lapsed: ${note}`)).toBeInTheDocument()
  })
})
