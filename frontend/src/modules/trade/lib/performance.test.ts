import { rangeStart } from './performance'

describe('the days the Performance pane asks for', () => {
  it('start so many months before today, and All has no start', () => {
    expect(rangeStart('1M', '2026-12-30')).toBe('2026-11-30')
    expect(rangeStart('3M', '2026-12-30')).toBe('2026-09-30')
    expect(rangeStart('1Y', '2026-02-10')).toBe('2025-02-10')
    expect(rangeStart('ALL', '2026-12-30')).toBeNull()
  })

  it('take a month’s last day where it has no such day', () => {
    expect(rangeStart('1M', '2026-03-31')).toBe('2026-02-28')
    expect(rangeStart('6M', '2026-08-31')).toBe('2026-02-28')
  })
})
