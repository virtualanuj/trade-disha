import { fireEvent, render, screen, within } from '@testing-library/react'

import { makeBook, makeFunded, makePosition } from '../../test/fixtures'
import { SharePortfolio } from './SharePortfolio'

const A = makePosition({ symbol: 'AAA', cost: 1000, value: 1500, net: 480, day_gross: 15 })
const B = makeFunded({ symbol: 'BBB', cost: 2000, value: 2500, net: -520, day_gross: -30 })

const symbols = () =>
  screen.getAllByTestId(/^portfolio-(?!totals|all)/).map((r) => r.dataset.testid?.slice(10))

describe('SharePortfolio', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('lists what is held, the largest first, with what it all comes to', () => {
    render(<SharePortfolio book={makeBook({ holdings: [A], funded: [B] })} />)
    expect(symbols()).toEqual(['BBB', 'AAA'])
    const funded = screen.getByTestId('portfolio-BBB')
    expect(within(funded).getByText('MTF')).toBeInTheDocument()
    expect(funded).toHaveTextContent('−₹520')
    expect(funded).toHaveTextContent('−26.00%')
    expect(funded).toHaveTextContent('62.5%')
    expect(screen.getByTestId('portfolio-all')).toHaveTextContent('2 shares')
    expect(screen.getByTestId('portfolio-all')).toHaveTextContent('₹4,000')
    expect(screen.getByTestId('portfolio-totals')).toHaveTextContent('Net P&L−₹40−1.33%')
  })

  it('sorts by the column clicked, the other way at a second click, and remembers it', () => {
    const book = makeBook({ holdings: [A], funded: [B] })
    const { unmount } = render(<SharePortfolio book={book} />)
    fireEvent.click(screen.getByRole('button', { name: /^Net P&L/ }))
    expect(symbols()).toEqual(['AAA', 'BBB'])
    expect(screen.getByRole('columnheader', { name: /^Net P&L/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    )
    fireEvent.click(screen.getByRole('button', { name: /^Net P&L/ }))
    expect(symbols()).toEqual(['BBB', 'AAA'])
    fireEvent.click(screen.getByRole('button', { name: /^Share/ }))
    expect(symbols()).toEqual(['AAA', 'BBB'])
    unmount()
    render(<SharePortfolio book={book} />)
    expect(screen.getByRole('columnheader', { name: /^Share/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    )
  })

  it('opens a share at a click on its symbol', () => {
    const onOpen = vi.fn()
    render(<SharePortfolio book={makeBook({ holdings: [A] })} onOpen={onOpen} />)
    fireEvent.click(screen.getByRole('button', { name: 'AAA' }))
    expect(onOpen).toHaveBeenCalledWith('AAA')
  })

  it('says so with nothing held, with no book, and leaves the intraday ones out', () => {
    const { rerender } = render(<SharePortfolio book={makeBook()} />)
    expect(screen.getByText('No shares held.')).toBeInTheDocument()
    rerender(<SharePortfolio book={makeBook({ reason: 'this app has no shares' })} />)
    expect(screen.getByText('No shares here: this app has no shares.')).toBeInTheDocument()
    const day = makePosition({ symbol: 'DAY', product: 'INTRADAY' })
    rerender(<SharePortfolio book={makeBook({ holdings: [A], positions: [day] })} />)
    expect(symbols()).toEqual(['AAA'])
    expect(screen.getByText(/1 intraday position is not counted here/)).toBeInTheDocument()
  })
})
