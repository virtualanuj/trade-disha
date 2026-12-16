import { fireEvent, render, screen } from '@testing-library/react'

import type { BiasPoint } from '../../api/types'
import { BiasBar, type Bar } from './BiasBar'

const M = 60_000
const point = (t: number, bias: number, label: BiasPoint['label']): BiasPoint => ({
  t,
  bias,
  label,
  strength: Math.round(Math.abs(bias) * 100),
})
const bar = (x0: number, x1: number, p: BiasPoint, stamp = true): Bar => ({
  key: String(p.t),
  x0,
  x1,
  point: p,
  stamp,
})

describe('BiasBar', () => {
  it('draws each stretch by its label, fainter near zero, inside the clip', () => {
    render(
      <BiasBar
        bars={[bar(40, 60, point(0, 0.9, 'Bullish')), bar(60, 80, point(M, -0.1, 'Neutral'))]}
        clipLeft={30}
        clipRight={50}
      />,
    )
    expect(screen.getByTestId('bias-bar-plot')).toHaveStyle({ left: '30px', right: '50px' })
    const [bull, neutral] = screen.getAllByTestId('bias-seg')
    expect(bull).toHaveStyle({ left: '10px', width: '20px' }) // x from the chart, less the clip
    expect(bull?.className).toMatch(/bg-bull/)
    expect(neutral?.className).toMatch(/bg-neutral/)
    expect(Number(bull?.style.opacity)).toBeGreaterThan(Number(neutral?.style.opacity))
  })

  it('stamps only the marked stretches with room beside the last stamp', () => {
    render(
      <BiasBar
        bars={[
          bar(0, 10, point(0, 0.5, 'Bullish')),
          bar(10, 20, point(M, 0.1, 'Neutral')), // marked, but 10 px on
          bar(20, 60, point(2 * M, 0.2, 'Neutral'), false),
          bar(60, 90, point(3 * M, -0.4, 'Bearish')),
        ]}
      />,
    )
    expect(screen.getAllByTestId('bias-stamp').map((x) => x.textContent)).toEqual([
      '+0.50',
      '−0.40',
    ])
  })

  it('tells the close time and the exact bias on hover', () => {
    render(<BiasBar bars={[bar(0, 30, point(0, 0.42, 'Bullish'))]} />)
    const seg = screen.getByTestId('bias-seg')
    fireEvent.mouseEnter(seg)
    expect(screen.getByTestId('bias-bar-tip')).toHaveTextContent('Bias +0.42 Bullish · 42')
    fireEvent.mouseLeave(seg)
    expect(screen.queryByTestId('bias-bar-tip')).toBeNull()
  })
})
