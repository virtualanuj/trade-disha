import { fireEvent, render, screen } from '@testing-library/react'

import { useTradeStore } from '../../store'
import { closedTrade, trade } from '../../test/fixtures'
import { TradeChartButton } from './TradeChartButton'

afterEach(() => {
  useTradeStore.setState({ chartTradeId: null })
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
    expect(useTradeStore.getState().chartTradeId).toBe(t.id)
  })
})
