import { act, render, screen, within } from '@testing-library/react'

import { useTradeStore } from '../../store'
import { makeBank, trade } from '../../test/fixtures'
import { TradePage } from './TradePage'

const page = () => render(<TradePage markets={['NIFTY']} closeBlock={() => null} />)
const views = () => within(screen.getByRole('navigation', { name: 'Trades and bank' }))
const go = (hash: string) => {
  act(() => {
    location.hash = hash
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise(() => undefined)),
  )
  useTradeStore.setState({ trades: [trade], bank: makeBank(), chartTradeId: null })
})

afterEach(() => {
  location.hash = ''
  vi.unstubAllGlobals()
})

describe('the Trade page: the trades and the bank together (E81)', () => {
  it('opens on the trades, under the paper bank', () => {
    location.hash = 'trades'
    page()
    expect(screen.getByTestId('bank-balance')).toHaveTextContent('₹25,00,000')
    expect(screen.getByTestId('trade-log')).toBeInTheDocument()
    expect(screen.queryByTestId('statement')).toBeNull()
    expect(views().getByRole('link', { name: 'Trades' })).toHaveAttribute('aria-current', 'page')
  })

  it.each(['bank', 'journal'])('opens on the statement from #%s, the bank still on top', (hash) => {
    location.hash = hash
    page()
    expect(screen.getByTestId('statement')).toBeInTheDocument()
    expect(screen.queryByTestId('trade-log')).toBeNull()
    expect(screen.getAllByTestId('bank')).toHaveLength(1)
    expect(views().getByRole('link', { name: 'Bank statement' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  it('follows the hash, so the back button moves between the two', () => {
    location.hash = 'trades'
    page()
    go('bank')
    expect(screen.getByTestId('statement')).toBeInTheDocument()
    go('trades')
    expect(screen.getByTestId('trade-log')).toBeInTheDocument()
  })

  it('links each view by its own hash', () => {
    page()
    expect(views().getByRole('link', { name: 'Trades' })).toHaveAttribute('href', '#trades')
    expect(views().getByRole('link', { name: 'Bank statement' })).toHaveAttribute('href', '#bank')
  })
})
