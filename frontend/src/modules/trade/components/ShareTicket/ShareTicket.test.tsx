import { act, fireEvent, render, screen } from '@testing-library/react'

import type { Mock } from 'vitest'

import type { submitShareOrder } from '../../api'
import type { PositionOut, ShareQuoteOut } from '../../types'
import {
  makeFunded,
  makePosition,
  makeShareOrder,
  makeShareQuote,
  makeShort,
} from '../../test/fixtures'
import { mistype } from '../../test/mistype'
import { ShareTicket } from './ShareTicket'

async function show({
  quote = {},
  side = 'BUY' as const,
  held = [],
  submit = vi.fn<typeof submitShareOrder>().mockResolvedValue(makeShareOrder()),
}: {
  quote?: Partial<ShareQuoteOut>
  side?: 'BUY' | 'SELL'
  held?: PositionOut[]
  submit?: Mock<typeof submitShareOrder>
} = {}) {
  const load = vi.fn().mockResolvedValue(makeShareQuote(quote))
  const onClose = vi.fn()
  const ui = (ltp: number | null) => (
    <ShareTicket
      symbol="RELIANCE"
      side={side}
      ltp={ltp}
      held={held}
      defaultQty={1}
      onClose={onClose}
      load={load}
      submit={submit}
    />
  )
  const { rerender } = render(ui(1300))
  await screen.findByText('RELIANCE INDUSTRIES LTD')
  return {
    load,
    submit,
    onClose,
    price: (ltp: number) => {
      rerender(ui(ltp))
    },
  }
}

const BUY = {
  symbol: 'RELIANCE',
  side: 'BUY',
  product: 'DELIVERY',
  qty: 1,
  limit: null,
  target: null,
  stop: null,
}
const box = (name: string) => screen.getByRole('spinbutton', { name })
const choose = async (name: string) => {
  await act(async () => {
    fireEvent.click(screen.getByRole('radio', { name }))
    await Promise.resolve()
  })
}
const type = async (name: string, value: string) => {
  await act(async () => {
    fireEvent.change(box(name), { target: { value } })
    await Promise.resolve()
  })
}
const place = async () => {
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Place paper order' }))
    await Promise.resolve()
  })
}
const ticket = () => screen.getByTestId('share-ticket')

describe('ShareTicket', () => {
  it('starts as a delivery purchase at the market, with what it costs', async () => {
    const { load } = await show()
    expect(load).toHaveBeenCalledWith(BUY, expect.any(AbortSignal))
    expect(screen.getByRole('dialog', { name: 'Paper order RELIANCE' })).toBeInTheDocument()
    expect(ticket()).toHaveTextContent('Price now1,300.00')
    expect(ticket()).toHaveTextContent('You buy at1,300.10')
    expect(ticket()).toHaveTextContent('Charges ▸₹25')
    expect(ticket()).toHaveTextContent('Needed₹1,325')
    expect(ticket()).toHaveTextContent('Free in the bank₹25,00,000')
    expect(ticket()).toHaveTextContent('in your account on 13/11/2026')
  })

  it('places nothing while a box holds no number, so a mistyped stop is not left out', async () => {
    const { submit } = await show()
    mistype(box('Stop'))
    await place()
    expect(submit).not.toHaveBeenCalled()
    expect(screen.getByRole('alert')).toHaveTextContent('Not placed: one box is not a number')
  })

  it('places what was chosen, and closes', async () => {
    const { submit, onClose, load } = await show()
    await choose('Intraday')
    await type('Quantity', '25')
    await choose('Limit')
    expect(box('Limit price')).toHaveValue(1300) // from the price now
    await type('Limit price', '1290.5')
    await type('Target', '1350')
    const asked = {
      ...BUY,
      product: 'INTRADAY',
      qty: 25,
      limit: 1290.5,
      target: 1350,
    }
    expect(load).toHaveBeenLastCalledWith(asked, expect.any(AbortSignal))
    await place()
    expect(submit).toHaveBeenCalledWith(asked)
    expect(onClose).toHaveBeenCalled()
  })

  it('sells everything that can be sold unless told less, and asks for no levels', async () => {
    const { submit } = await show({
      side: 'SELL',
      held: [makePosition({ qty: 40, sellable: 40 })],
      quote: { side: 'SELL', qty: 40, value: 51_996, cost: 90, needed: 0 },
    })
    expect(box('Quantity')).toHaveValue(40)
    expect(screen.queryByRole('spinbutton', { name: 'Target' })).not.toBeInTheDocument()
    expect(ticket()).toHaveTextContent('You sell at')
    expect(ticket()).toHaveTextContent('You get₹51,906')
    await place()
    expect(submit).toHaveBeenCalledWith({ ...BUY, side: 'SELL', qty: 40 })
  })

  it('starts a sale on the product that has shares', async () => {
    const held = [makePosition({ product: 'INTRADAY', qty: 5, sellable: 5 })]
    const { load } = await show({ side: 'SELL', held })
    expect(screen.getByRole('radio', { name: 'Intraday' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Delivery' })).toBeDisabled()
    expect(load).toHaveBeenCalledWith(
      { ...BUY, side: 'SELL', product: 'INTRADAY', qty: 5 },
      expect.any(AbortSignal),
    )
  })

  it('sells short with nothing held, with its levels the other way round', async () => {
    const { submit } = await show({ quote: { needed: 285 } })
    await choose('Sell')
    expect(screen.getByRole('heading')).toHaveTextContent('Sell short RELIANCE')
    expect(screen.getByRole('radio', { name: 'Intraday' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Delivery' })).toBeDisabled()
    expect(box('Quantity')).toHaveValue(1)
    expect(ticket()).toHaveTextContent('bought back at the square-off if you have not')
    expect(ticket()).toHaveTextContent('Needed₹285')
    expect(
      screen.getByTitle('Buys it all back at this price or below; empty for none'),
    ).toHaveTextContent('Target')
    await type('Target', '1250')
    await place()
    expect(submit).toHaveBeenCalledWith({
      ...BUY,
      side: 'SELL',
      product: 'INTRADAY',
      target: 1250,
    })
  })

  it('buys back what was sold short, all of it unless told less', async () => {
    const { submit } = await show({
      held: [makeShort()],
      quote: { side: 'BUY', product: 'INTRADAY', short: true, held: 10, average: 1310 },
    })
    await choose('Intraday')
    expect(screen.getByRole('heading')).toHaveTextContent('Buy back RELIANCE')
    expect(box('Quantity')).toHaveValue(10)
    expect(screen.queryByRole('spinbutton', { name: 'Target' })).not.toBeInTheDocument()
    expect(ticket()).toHaveTextContent('You pay₹1,325')
    expect(ticket()).toHaveTextContent('You sold10 at 1,310.00')
    await place()
    expect(submit).toHaveBeenCalledWith({ ...BUY, product: 'INTRADAY', qty: 10 })
  })

  it('sells a holding, not short, when the ticket turns to a sale', async () => {
    await show({ held: [makePosition()] })
    await choose('Intraday')
    await choose('Sell')
    expect(screen.getByRole('radio', { name: 'Delivery' })).toBeChecked()
    expect(screen.getByRole('heading')).toHaveTextContent('Sell RELIANCE')
    await choose('Intraday') // the holding stays, and as many are sold short
    expect(screen.getByRole('heading')).toHaveTextContent('Sell short RELIANCE')
  })

  it('offers no intraday in a share that has none, and says why', async () => {
    await show({ quote: { margin_pct: null, no_intraday: 'trade-to-trade' } })
    expect(screen.getByRole('radio', { name: 'Intraday' })).toBeDisabled()
    expect(ticket()).toHaveTextContent('No intraday: trade-to-trade')
  })

  it('says why the server would refuse it, and does not send it', async () => {
    const { submit } = await show({ quote: { refusal: 'the market is closed' } })
    expect(screen.getByRole('status')).toHaveTextContent(
      'Cannot place it now: the market is closed',
    )
    expect(screen.getByRole('button', { name: 'Place paper order' })).toBeDisabled()
    expect(submit).not.toHaveBeenCalled()
  })

  it.each([
    ['Quantity', '0', 'a whole number of shares'],
    ['Quantity', '', 'a whole number of shares'],
    ['Limit price', '', 'a limit price'],
  ])('sends nothing with %s %j', async (name, value, reason) => {
    const { submit, load } = await show()
    await choose('Limit')
    load.mockClear()
    await type(name, value)
    expect(load).not.toHaveBeenCalled()
    await place()
    expect(submit).not.toHaveBeenCalled()
    expect(screen.getByRole('alert')).toHaveTextContent(reason)
  })

  it('stays open with the reason when the server refuses', async () => {
    const submit = vi.fn<typeof submitShareOrder>().mockRejectedValue(new Error('feed is not live'))
    const { onClose } = await show({ submit })
    await place()
    expect(screen.getByRole('alert')).toHaveTextContent('Not placed: feed is not live')
    expect(onClose).not.toHaveBeenCalled()
  })

  it('works the order out again every second, however often the price moves', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const { load, price } = await show()
      load.mockClear()
      price(1301)
      price(1302)
      expect(ticket()).toHaveTextContent('Price now1,302.00')
      expect(load).not.toHaveBeenCalled()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1_000)
      })
      expect(load).toHaveBeenCalledTimes(1)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(3_000)
      })
      expect(load).toHaveBeenCalledTimes(4) // the sellers or the bank may have changed
    } finally {
      vi.useRealTimers()
    }
  })

  it('rounds a purchase up to the share’s lot', async () => {
    const { load } = await show({ quote: { lot: 25 } })
    expect(box('Quantity')).toHaveValue(25)
    expect(load).toHaveBeenLastCalledWith({ ...BUY, qty: 25 }, expect.any(AbortSignal))
  })

  it('closes on Escape', async () => {
    const { onClose } = await show()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalled()
  })

  it('buys with borrowed money: the part that is yours, the loan and what it costs a day', async () => {
    const quote = {
      product: 'MTF' as const,
      qty: 100,
      borrowed: 99_600.66,
      interest: 60,
      needed: 30_600,
    }
    const { submit } = await show({ quote })
    await choose('MTF')
    const ticket = screen.getByTestId('share-ticket')
    expect(ticket).toHaveTextContent('Borrowed₹99,601')
    expect(ticket).toHaveTextContent('Interest a day₹60')
    expect(screen.getByText('Needed')).toHaveAttribute('title', expect.stringContaining('23.39%'))
    await place()
    expect(submit).toHaveBeenCalledWith({ ...BUY, product: 'MTF' })
  })

  it('says why the broker lends nothing on a share', async () => {
    await show({ quote: { mtf_pct: null, no_mtf: 'the broker does not lend on it' } })
    expect(screen.getByRole('radio', { name: 'MTF' })).toBeDisabled()
    expect(screen.getByTestId('share-ticket')).toHaveTextContent(
      'No margin funding: the broker does not lend on it',
    )
  })

  it('sells what was bought with borrowed money when that is all there is', async () => {
    await show({ side: 'SELL', held: [makeFunded({ sellable: 8 })] })
    expect(screen.getByRole('radio', { name: 'MTF' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Delivery' })).toBeDisabled()
    expect(box('Quantity')).toHaveValue(8)
    expect(screen.getByRole('heading')).toHaveTextContent('Sell RELIANCE')
  })
})

describe('outside continuous trading', () => {
  it('says that an order at night waits for the next day’s opening auction', async () => {
    await show({ quote: { phase: 'overnight', day: '2026-11-13', needed: 1430 } })
    expect(screen.getByTestId('ticket-session')).toHaveTextContent(
      /waits for the opening auction on 13\/11\/2026/,
    )
    expect(screen.getByText('You buy at about')).toBeInTheDocument()
    expect(screen.getByText('Needed')).toHaveAttribute('title', expect.stringMatching(/the most/))
  })

  it('follows the session when trading stops, though the price then stands still', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const { load } = await show()
      expect(screen.queryByTestId('ticket-session')).not.toBeInTheDocument()
      load.mockResolvedValue(
        makeShareQuote({
          phase: 'closing_pause',
          refusal: 'the closing auction takes orders from 15:31',
        }),
      )
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1_000)
      })
      expect(ticket()).toHaveTextContent('the closing auction takes orders from 15:31')
    } finally {
      vi.useRealTimers()
    }
  })

  it('shows what the auction would trade at now', async () => {
    await show({ quote: { phase: 'closing', iep: 1305.5, ieq: 12_000 } })
    expect(screen.getByText('1,305.50, 12,000 shares')).toBeInTheDocument()
  })

  it('takes a limit only in an auction’s last minutes, and none after the close', async () => {
    await show({ quote: { phase: 'closing_limits' } })
    fireEvent.click(screen.getByLabelText('Limit'))
    expect(screen.getByLabelText('Market')).toBeDisabled()
  })

  it('takes no limit after the close', async () => {
    await show({ quote: { phase: 'post_close' } })
    expect(screen.getByLabelText('Limit')).toBeDisabled()
  })

  it('says nothing of it while the market is open', async () => {
    await show()
    expect(screen.queryByTestId('ticket-session')).toBeNull()
  })
})
