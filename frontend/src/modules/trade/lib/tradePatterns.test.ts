import { describe, expect, it } from 'vitest'

import { closedTrade, trade } from '../test/fixtures'
import { byEntryHour, byExpiry, byTimeHeld, byWeekday, topTrades } from './tradePatterns'

const MIN = 60_000
/** epoch ms of an IST time */
const ist = (text: string) => Date.parse(`${text}+05:30`)
const at = (id: string, net: number, text: string) => closedTrade(id, net, { entry_ts: ist(text) })

describe('byWeekday', () => {
  it('counts each day once and adds up its trades, Monday first', () => {
    const rows = byWeekday([
      at('a', -300, '2026-12-11T10:00:00'), // Friday
      at('b', 100, '2026-12-11T11:00:00'),
      at('c', 50, '2026-12-18T09:15:00'), // the next Friday
      at('d', 200, '2026-12-14T23:29:00'), // Monday, late on MCX
    ])
    expect(rows.map((r) => r.label)).toEqual(['Monday', 'Friday'])
    expect(rows[1]).toMatchObject({ days: 2, trades: 3, wins: 2, net: -150, perTrade: -50 })
    // the days behind it, so one bad day shows
    expect(rows[1]?.worstDay.net).toBe(-200)
    expect(rows[1]?.bestDay.net).toBe(50)
  })

  it('takes the day in India, not in UTC', () => {
    expect(byWeekday([at('a', 1, '2026-12-14T02:00:00')])[0]?.label).toBe('Monday')
  })

  it('shows a Sunday only for a special session', () => {
    expect(byWeekday([at('a', 1, '2026-11-08T14:30:00')])[0]?.label).toBe('Sunday')
  })

  it('leaves out open trades', () => {
    expect(byWeekday([trade])).toEqual([])
  })
})

describe('byExpiry', () => {
  it('splits on what the server says of the contract', () => {
    const rows = byExpiry([
      closedTrade('a', 10, { expiry_when: 'expiry_day' }),
      closedTrade('b', 20, { expiry_when: 'day_before' }),
      closedTrade('c', 30),
      closedTrade('d', 40),
    ])
    expect(rows.map((r) => [r.label, r.net])).toEqual([
      ['Expiry day', 10],
      ['Day before', 20],
      ['Other days', 70],
    ])
  })
})

describe('byEntryHour', () => {
  it('goes by the hour of entry, in order', () => {
    const rows = byEntryHour([
      at('a', 1, '2026-12-11T20:59:59'),
      at('b', 2, '2026-12-11T09:15:00'),
      at('c', 3, '2026-12-11T10:00:00'),
      at('d', 4, '2026-12-10T09:59:59'),
    ])
    expect(rows.map((r) => [r.label, r.trades])).toEqual([
      ['09:00–10:00', 2],
      ['10:00–11:00', 1],
      ['20:00–21:00', 1],
    ])
  })
})

describe('byTimeHeld', () => {
  it.each([
    [4.99, 'Under 5 min'],
    [5, '5–15 min'],
    [15, '15–30 min'],
    [30, '30–60 min'],
    [60, '1–3 hours'],
    [180, 'Over 3 hours'],
    [60 * 24 * 3, 'Over 3 hours'], // carried overnight
  ])('%d minutes is %s', (minutes, label) => {
    const t = closedTrade('a', 1, { exit_ts: trade.entry_ts + minutes * MIN })
    expect(byTimeHeld([t])[0]?.label).toBe(label)
  })
})

describe('topTrades', () => {
  const nets = [5, -1, 40, 0, -30, 10, 20, 30, 60]
  const all = nets.map((n) => closedTrade(`t${String(n)}`, n))

  it('gives the largest gains and losses, largest first', () => {
    const { gainers, losers } = topTrades([...all, trade])
    expect(gainers.map((t) => t.net)).toEqual([60, 40, 30, 20, 10])
    expect(losers.map((t) => t.net)).toEqual([-30, -1]) // never a gain, nor a flat trade
  })

  it('has none of either with no closed trades', () => {
    expect(topTrades([trade])).toEqual({ gainers: [], losers: [] })
  })
})
