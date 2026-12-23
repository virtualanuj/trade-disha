import { describe, expect, it } from 'vitest'

import { isOld, priceLive } from './liveness'

const NOW = Date.parse('2026-12-23T14:00:00+05:30')
const LIMITS = { quietMs: 5_000, staleMs: 15_000 }

describe('priceLive: how live a price is (enhancement 97)', () => {
  it.each([
    [0, 'live', 'live'],
    [-400, 'live', 'live'], // a tick newer than the page's clock
    [5_000, 'live', 'live'],
    [5_001, 'quiet', 'slow, last price 13:59:54'],
    [15_000, 'quiet', 'slow, last price 13:59:45'],
    [15_001, 'stale', 'not updating, last price 13:59:44'],
  ])('a price %d ms old is %s', (age, state, text) => {
    expect(priceLive(NOW - age, NOW, LIMITS, false)).toEqual({ state, text })
  })

  it('is closed while its market is shut, however old, with the day when it is not today', () => {
    expect(priceLive(NOW, NOW, LIMITS, true)?.state).toBe('closed')
    expect(priceLive(NOW - 86_400_000, NOW, LIMITS, true)?.text).toBe(
      'closed, last price 22/12/2026 14:00:00',
    )
  })

  it('is nothing before the first price', () => {
    expect(priceLive(null, NOW, LIMITS, false)).toBeNull()
  })

  it('dims what is not the market now: stopped or shut, not merely slow', () => {
    const old = (age: number, shut = false) => isOld(priceLive(NOW - age, NOW, LIMITS, shut))
    expect([old(0), old(10_000), old(20_000), old(0, true)]).toEqual([false, false, true, true])
    expect(isOld(null)).toBe(false)
  })
})
