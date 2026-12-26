import { describe, expect, it } from 'vitest'

import { makeHealth } from '../../core/test/fixtures'
import { mcxStatus } from './test/fixtures'
import { futureLive, mcxLive, mcxShut, spotLive, spotShut } from './liveness'
import type { HealthResponse } from '../../core/api/types'
import type { BullionHealth, BullionStatusOut } from './types'

/** New York is five hours behind UTC in December, four in July */
const utc = (text: string) => Date.parse(`${text}:00Z`)
const NOW = utc('2026-12-23T09:00')

describe('the spot market’s hours', () => {
  it.each([
    ['a weekday morning', '2026-12-23T15:00', false],
    ['before the daily close', '2026-12-23T21:54', false],
    ['the daily break', '2026-12-23T22:30', true],
    ['just after it opens', '2026-12-23T23:03', true],
    ['the evening', '2026-12-23T23:06', false],
    ['Friday before the close', '2026-12-18T21:50', false],
    ['Friday night', '2026-12-19T00:00', true],
    ['Saturday', '2026-12-19T16:00', true],
    ['Sunday afternoon', '2026-12-20T20:00', true],
    ['Sunday night', '2026-12-20T23:10', false],
    ['the break in summer', '2026-07-15T21:30', true],
    ['the evening in summer', '2026-07-15T22:30', false],
  ])('%s', (_, at, shut) => {
    expect(spotShut(utc(at))).toBe(shut)
  })
})

describe('how live a metal’s price is', () => {
  it('holds MCX and spot gold to seconds, and spot silver, which ticks less, to longer', () => {
    const state = (age: number) => [
      mcxLive(NOW - age, NOW, false)?.state,
      spotLive('XAUUSD', NOW - age, NOW)?.state,
      spotLive('XAGUSD', NOW - age, NOW)?.state,
    ]
    expect(state(3_000)).toEqual(['live', 'live', 'live'])
    expect(state(3_001)).toEqual(['quiet', 'quiet', 'live'])
    expect(state(9_001)).toEqual(['stale', 'stale', 'live'])
    expect(state(30_001)).toEqual(['stale', 'stale', 'quiet'])
    expect(state(90_001)).toEqual(['stale', 'stale', 'stale'])
  })

  it('judges a world future on its last tick alone: it trades around the clock', () => {
    const night = utc('2026-12-23T22:30')
    const state = (age: number) => futureLive(night - age, night)?.state
    expect([10_000, 10_001, 30_001].map(state)).toEqual(['live', 'quiet', 'stale'])
    expect(futureLive(null, night)).toBeNull()
  })

  it('reads an old spot price as closed in the break, and one still ticking as live', () => {
    const night = utc('2026-12-23T22:30')
    expect(spotLive('XAUUSD', night - 1_800_000, night)?.state).toBe('closed')
    expect(spotLive('XAUUSD', night - 1_000, night)?.state).toBe('live')
  })

  it('takes MCX’s hours from the server', () => {
    const health = (status: BullionStatusOut['status']): HealthResponse & BullionHealth => ({
      ...makeHealth(),
      bullion: mcxStatus(status),
    })
    expect(['live', 'stale', 'closed', 'holiday'].map((s) => mcxShut(health(s as 'live')))).toEqual(
      [false, false, true, true],
    )
    expect(mcxShut(null)).toBe(false)
  })
})
