import { trade } from '../test/fixtures'
import { moneyIn } from './money'

describe('moneyIn: the bank’s money in a trade', () => {
  it.each([
    ['an option’s premium', trade, 6_565], // 101 x 65
    ['a future’s margin', { ...trade, direction: 'SELL_FUT', blocked: 612_000 } as const, 612_000],
    ['what a trade from before the payments held', { ...trade, blocked: 6_625 }, 6_625],
    ['none in a trade the bank did not fund', { ...trade, banked: false }, 0],
  ])('%s', (_name, t, want) => {
    expect(moneyIn(t)).toBe(want)
  })
})
