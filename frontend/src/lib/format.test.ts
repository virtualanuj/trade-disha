import { describe, expect, it } from 'vitest'

import { fmtMoney, fmtSigned } from './format'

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
