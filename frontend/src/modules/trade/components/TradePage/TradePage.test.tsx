import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { NEVER, stubFetch } from '../../../../core/test/fetch'
import { NO_FILTERS, useTradeStore } from '../../store'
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
  stubFetch(NEVER)
  useTradeStore.setState({
    trades: [trade],
    bank: makeBank(),
    chartTradeId: null,
    filters: NO_FILTERS,
  })
})

afterEach(() => {
  location.hash = ''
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

  it('opens on the analytics from #analytics, with a tab of its own', () => {
    location.hash = 'analytics'
    page()
    expect(screen.getByTestId('trade-analytics')).toBeInTheDocument()
    expect(screen.getByTestId('trade-analytics').firstElementChild).toBe(
      screen.getByTestId('trade-day'),
    )
    expect(screen.queryByTestId('trade-log')).toBeNull()
    expect(
      views()
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(['Trades', 'Analytics', 'Bank statement'])
    expect(views().getByRole('link', { name: 'Analytics' })).toHaveAttribute('aria-current', 'page')
  })

  it('keeps the filters between the trades and their analytics', () => {
    location.hash = 'trades'
    page()
    fireEvent.change(screen.getByLabelText('Market'), { target: { value: 'NIFTY' } })
    go('analytics')
    expect(screen.getByLabelText('Market')).toHaveValue('NIFTY')
    go('trades')
    expect(screen.getByLabelText('Market')).toHaveValue('NIFTY')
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
