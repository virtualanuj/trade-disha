import type { ComponentProps } from 'react'

import type { PriceChart as Real } from '../components/PriceChart/PriceChart'

/**
 * A stand-in for the price chart, which draws on a canvas jsdom does not have: an empty box,
 * with the interval buttons in its side column (E52). A test puts it in place with
 *
 *   vi.mock('../core/components/PriceChart/PriceChart', () => import('../core/test/PriceChart'))
 *
 * and, being a mock, it counts its renders and keeps its props (`PriceChart.mock`).
 */
export const PriceChart = vi.fn(({ side, biasBar }: ComponentProps<typeof Real>) => (
  <div data-testid="price-chart" data-bias-bar={String(biasBar)}>
    {side}
  </div>
))
