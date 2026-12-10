import { render, screen } from '@testing-library/react'

import { ChartSide } from './ChartSide'

describe('ChartSide (E52)', () => {
  it('puts the controls above the legend, beside the chart', () => {
    render(
      <ChartSide side={<button type="button">1m</button>}>
        <span>EMA fast</span>
      </ChartSide>,
    )
    const col = screen.getByTestId('chart-side')
    expect(col.textContent).toBe('1mEMA fast')
  })

  it('shows the legend alone without controls', () => {
    render(
      <ChartSide>
        <span>VWAP</span>
      </ChartSide>,
    )
    expect(screen.getByTestId('chart-side')).toHaveTextContent('VWAP')
    expect(screen.queryByRole('button')).toBeNull()
  })
})
