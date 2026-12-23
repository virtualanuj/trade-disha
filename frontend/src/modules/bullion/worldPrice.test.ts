import type { WorldOut } from './types'
import { makeMetal, makeWorld } from './test/fixtures'
import { worldRead } from './worldPrice'

const NOW = 1_794_820_957_000 // 16/11/2026, 14:52:37 IST
const MIN = 60_000

const read = (over: Partial<WorldOut> = {}, updated_ts: number | null = NOW, now = NOW) =>
  worldRead(makeMetal({ updated_ts, world: makeWorld(over) }), now)

describe('worldRead (enhancement 98)', () => {
  it('says the world price in rupees, how it is made up and how far MCX is from it', () => {
    expect(read()).toEqual({
      rupees: '₹1,34,300',
      premium: '+0.46%',
      basis: 'XAUUSD × ₹93.05 + 15% duty',
    })
    expect(read({ premium_pct: -0.2 })?.premium).toBe('−0.20%')
  })

  it('has nothing to say without a world price', () => {
    expect(worldRead(makeMetal(), NOW)).toBeNull()
  })

  it('reads the world future the same way when given it', () => {
    const m = makeMetal({
      updated_ts: NOW,
      world: makeWorld(),
      world_future: makeWorld({ symbol: 'GOL-27JAN27', rupees: 134_900, premium_pct: 0.01 }),
    })
    expect(worldRead(m, NOW, m.world_future)).toEqual({
      rupees: '₹1,34,900',
      premium: '+0.01%',
      basis: 'GOL-27JAN27 × ₹93.05 + 15% duty',
    })
    expect(worldRead(m, NOW)?.basis).toContain('XAUUSD')
  })

  it('says when an old rupee rate is from', () => {
    expect(read({ usdinr_ts: NOW - 6 * MIN })?.basis).toBe('XAUUSD × ₹93.05 (at 14:46) + 15% duty')
  })

  it.each([
    ['the world price is old', NOW - 4 * MIN, NOW],
    ['the MCX price is old', NOW, NOW - 4 * MIN],
    ['MCX has no price', NOW, null],
  ])('gives no figure when %s', (_, usd_ts, updated_ts) => {
    expect(read({ usd_ts }, updated_ts)).toMatchObject({ rupees: null, premium: null })
  })
})
