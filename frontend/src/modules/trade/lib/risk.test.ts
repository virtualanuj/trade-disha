import { closedTrade, trade } from '../test/fixtures'
import { inR, riskReward, riskTaken } from './risk'

describe('what a trade risked', () => {
  it('is the money from the fill to the stop it opened with', () => {
    expect(riskTaken(closedTrade('a', 0))).toBe(100) // in at 100, stop 90, 10 units
  })

  it('does not change when the stop is moved', () => {
    const trailed = closedTrade('a', 250, { stop_price: 104, first_stop: 90, levels_edited: true })
    expect(riskTaken(trailed)).toBe(100)
    expect(inR(trailed, trailed.net)).toBeCloseTo(2.5)
  })

  it('is above the fill for a future sold', () => {
    const short = closedTrade('a', -50, { direction: 'SELL_FUT', stop_price: 108, first_stop: 108 })
    expect(riskTaken(short)).toBeCloseTo(80)
    expect(inR(short, short.net)).toBeCloseTo(-0.625)
  })

  it.each([
    ['a fill past its stop', closedTrade('a', 40, { first_stop: 101 }), 40],
    ['a stop at the fill', closedTrade('a', 40, { first_stop: 100 }), 40],
    ['no net yet', { ...trade, live_net: null }, null],
  ])('has no R for %s', (_name, t, net) => {
    expect(inR(t, net)).toBeNull()
  })
})

describe('risk and reward per unit', () => {
  it('are from the fill to the stop and to the target as they stand', () => {
    expect(riskReward(trade)).toEqual({ risk: 16, reward: 29 }) // 101: stop 85, target 130
    expect(riskReward({ ...trade, stop_price: 95, first_stop: 85 }).risk).toBe(6)
  })

  it('are the other way round for a future sold', () => {
    const short = { ...trade, direction: 'SELL_FUT' as const, target_price: 90, stop_price: 105 }
    expect(riskReward(short)).toEqual({ risk: 4, reward: 11 })
  })
})
