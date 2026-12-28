import { describe, expect, it } from 'vitest'

import { biasHoverText, fmtBytes, fmtMoney, fmtSigned, isoDay } from './format'

describe('fmtSigned: a signed figure, with the minus sign the money figures use', () => {
  it.each([
    [0.3, 1, '+0.3'],
    [-0.3, 1, '−0.3'],
    [-1.234, 2, '−1.23'],
    [12, 0, '+12'],
  ])('%d to %d places is %s', (v, digits, want) => {
    expect(fmtSigned(v, digits)).toBe(want)
  })

  it('gives no sign to a figure that rounds to zero, either way', () => {
    expect(fmtSigned(0)).toBe('0.0')
    expect(fmtSigned(-0.001, 2)).toBe('0.00')
    expect(fmtSigned(0.004, 2)).toBe('0.00')
  })

  it('shows a dash for no figure', () => {
    expect(fmtSigned(null)).toBe('—')
    expect(fmtSigned(undefined)).toBe('—')
  })

  it('writes a loss the way the rupee figures do', () => {
    expect(fmtSigned(-5, 0).charAt(0)).toBe(fmtMoney(-5).charAt(0))
  })
})

describe('biasHoverText: a minute’s bias on the chart hover', () => {
  it('reads signed to two places, with the label and strength', () => {
    expect(biasHoverText({ t: 0, bias: 0.4234, label: 'Bullish', strength: 42 })).toBe(
      'Bias +0.42 Bullish · 42',
    )
    expect(biasHoverText({ t: 0, bias: -0.3, label: 'Bearish', strength: 30 })).toBe(
      'Bias −0.30 Bearish · 30',
    )
    expect(biasHoverText({ t: 0, bias: 0, label: 'Neutral', strength: 0 })).toBe(
      'Bias 0.00 Neutral · 0',
    )
  })
})

describe('isoDay: the IST day, as the API takes it', () => {
  it.each([
    ['2026-12-22T18:29:59Z', '2026-12-22'],
    ['2026-12-22T18:30:00Z', '2026-12-23'],
  ])('%s is %s', (at, day) => {
    expect(isoDay(Date.parse(at))).toBe(day)
  })
})

describe('fmtBytes: a size on disk', () => {
  it.each([
    [0, '0 B'],
    [900, '900 B'],
    [1606, '2 KB'],
    [393_392, '0.4 MB'],
    [31_457_280, '30 MB'],
    [4_426_029_937, '4.12 GB'],
    [null, '—'],
  ])('%s is %s', (v, want) => {
    expect(fmtBytes(v)).toBe(want)
  })
})
