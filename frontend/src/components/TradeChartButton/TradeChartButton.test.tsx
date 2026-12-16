import { fireEvent, render, screen } from '@testing-library/react'

import { useMarketStore } from '../../state/store'
import { closedTrade, trade } from '../../test/fixtures'
import { TradeChartButton } from './TradeChartButton'

afterEach(() => {
  useMarketStore.setState({ chartTradeId: null })
})

describe('TradeChartButton (E74)', () => {
  it.each([
    ['an open trade', trade],
    ['a closed trade', closedTrade('c1', 120)],
  ])('opens the chart of %s', (_name, t) => {
    render(<TradeChartButton trade={t} />)
    const button = screen.getByRole('button', { name: 'Chart of NIFTY 25000 CE' })
    expect(button).toHaveAttribute('title', 'Chart of this trade')
    fireEvent.click(button)
    expect(useMarketStore.getState().chartTradeId).toBe(t.id)
  })
})
