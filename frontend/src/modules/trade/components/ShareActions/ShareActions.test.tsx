import { act, fireEvent, render, screen } from '@testing-library/react'

import { NEVER, stubFetch } from '../../../../core/test/fetch'
import type { ShareBookOut } from '../../types'
import {
  makeAuction,
  makeBook,
  makeFunded,
  makePosition,
  makeShareOrder,
  makeShort,
} from '../../test/fixtures'
import { ShareActions } from './ShareActions'

const show = (book: Partial<ShareBookOut> = {}, withdraw?: () => Promise<unknown>) =>
  render(
    <ShareActions
      symbol="RELIANCE"
      ltp={1300}
      book={makeBook(book)}
      {...(withdraw ? { withdraw } : {})}
    />,
  )
const button = (name: string) => screen.getByRole('button', { name })

describe('ShareActions, under the open share', () => {
  beforeEach(() => {
    stubFetch(NEVER)
  })

  it('opens the ticket to buy, or to sell short with none held', () => {
    show({ holdings: [makePosition({ symbol: 'TCS' })] })
    expect(button('Sell')).toHaveAttribute('title', expect.stringContaining('short'))
    fireEvent.click(button('Sell'))
    expect(screen.getByRole('heading')).toHaveTextContent('Sell short RELIANCE')
    fireEvent.click(button('Cancel'))
    expect(screen.queryByTestId('share-held')).not.toBeInTheDocument()
    fireEvent.click(button('Buy'))
    expect(screen.getByRole('dialog', { name: 'Paper order RELIANCE' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Buy' })).toBeChecked()
    fireEvent.click(button('Cancel'))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('shows what is held of this share, in each product, and sells it', () => {
    show({
      holdings: [makePosition()],
      positions: [makePosition({ product: 'INTRADAY', qty: 5, sellable: 5, net: -20 })],
    })
    const held = screen.getAllByTestId('share-held').map((e) => e.textContent)
    expect(held).toEqual(['10 held at 1,290.00 +₹4', '5 intraday at 1,290.00 −₹20'])
    fireEvent.click(button('Sell'))
    expect(screen.getByRole('radio', { name: 'Sell' })).toBeChecked()
    expect(screen.getByRole('spinbutton', { name: 'Quantity' })).toHaveValue(10)
  })

  it('shows what was sold short, and buys it back', () => {
    show({
      positions: [makeShort()],
      auctions: [makeAuction({ qty: 5 })],
      orders: [makeShareOrder({ product: 'INTRADAY', short: true })],
    })
    expect(screen.getAllByTestId('share-held').map((e) => e.textContent)).toEqual([
      '10 sold short at 1,310.00 +₹4',
      '5 to the auction, sold at 1,310.00',
    ])
    expect(screen.getByTestId('share-waiting')).toHaveTextContent('Buying back 10 at 1,280.00')
    fireEvent.click(button('Buy'))
    expect(screen.getByRole('heading')).toHaveTextContent('Buy back RELIANCE')
  })

  it('lists this share’s waiting orders, each with a way to take it back', async () => {
    const withdraw = vi.fn().mockRejectedValue(new Error('the order is not waiting any more'))
    show(
      {
        orders: [
          makeShareOrder({ filled: 3 }),
          makeShareOrder({ id: 'o2', state: 'filled' }),
          makeShareOrder({ id: 'o3', symbol: 'TCS' }),
        ],
      },
      withdraw,
    )
    expect(screen.getAllByTestId('share-waiting').map((e) => e.textContent)).toEqual([
      'Buying 10 at 1,280.00, 3 filledWithdraw',
    ])
    await act(async () => {
      fireEvent.click(button('Withdraw'))
      await Promise.resolve()
    })
    expect(withdraw).toHaveBeenCalledWith('o1')
    expect(screen.getByRole('alert')).toHaveTextContent('the order is not waiting any more')
  })

  it('shows what was bought with borrowed money', () => {
    show({ funded: [makeFunded()] })
    expect(screen.getByTestId('share-held')).toHaveTextContent('10 on a loan at 1,290.00 −₹56')
    fireEvent.click(button('Sell'))
    expect(screen.getByRole('radio', { name: 'MTF' })).toBeChecked()
  })

  it('in a row of a list is the two buttons alone, named by the share, and the ticket', () => {
    render(
      <ShareActions
        symbol="RELIANCE"
        ltp={1300}
        compact
        book={makeBook({
          holdings: [makePosition({ symbol: 'RELIANCE' })],
          orders: [makeShareOrder({ symbol: 'RELIANCE', state: 'open' })],
        })}
      />,
    )
    expect(screen.queryByTestId('share-held')).not.toBeInTheDocument()
    expect(screen.queryByTestId('share-waiting')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'All shares' })).not.toBeInTheDocument()
    fireEvent.click(button('Sell RELIANCE'))
    expect(screen.getByRole('dialog', { name: 'Paper order RELIANCE' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Sell' })).toBeChecked()
    fireEvent.click(button('Cancel'))
    fireEvent.click(button('Buy RELIANCE'))
    expect(screen.getByRole('radio', { name: 'Buy' })).toBeChecked()
  })
})
