import { keepSame, keptIn, sameValue } from './keep'

describe('keepSame', () => {
  it('gives back the old object when nothing in it changed', () => {
    const prev = { rows: [{ strike: 1, ce: { ltp: 5 } }], atm: 1, note: null }
    const next = { rows: [{ strike: 1, ce: { ltp: 5 } }], atm: 1, note: null }
    expect(keepSame(prev, next)).toBe(prev)
  })

  it('keeps the rows that did not move and takes the one that did', () => {
    const prev = {
      rows: [
        { strike: 1, ltp: 5 },
        { strike: 2, ltp: 7 },
      ],
      atm: 1,
    }
    const next = {
      rows: [
        { strike: 1, ltp: 5 },
        { strike: 2, ltp: 8 },
      ],
      atm: 1,
    }
    const kept = keepSame(prev, next)
    expect(kept).toEqual(next)
    expect(kept).not.toBe(prev)
    expect(kept.rows[0]).toBe(prev.rows[0])
    expect(kept.rows[1]).not.toBe(prev.rows[1])
  })

  it('sees a row added, a row gone and a key gone', () => {
    expect(keepSame([1, 2], [1, 2, 3])).toEqual([1, 2, 3])
    expect(keepSame([1, 2, 3], [1, 2])).toEqual([1, 2])
    const fewer = keepSame({ a: 1, b: 2 }, { a: 1 })
    expect(fewer).toEqual({ a: 1 })
    const other = keepSame({ a: 1, b: undefined }, { a: 1, c: undefined })
    expect(Object.keys(other)).toEqual(['a', 'c'])
  })

  it('takes the new value where the kinds differ, or there was none', () => {
    const next = { a: [1] }
    expect(keepSame(undefined, next)).toBe(next)
    expect(keepSame(null, next)).toBe(next)
    expect(keepSame({ a: { 0: 1 } }, next).a).toBe(next.a)
    expect(keepSame([1], { 0: 1 })).toEqual({ 0: 1 })
    expect(keepSame({ a: 1 }, null)).toBeNull()
  })

  it('says whether two values are the same all the way down', () => {
    expect(sameValue({ a: [1, { b: null }] }, { a: [1, { b: null }] })).toBe(true)
    expect(sameValue({ a: [1, { b: null }] }, { a: [1, { b: 0 }] })).toBe(false)
    expect(sameValue(null, null)).toBe(true)
  })
})

describe('keptIn', () => {
  it('is the same map when the value under the key did not change', () => {
    const map = { NIFTY: { ltp: 1, rows: [{ strike: 1 }] } }
    expect(keptIn(map, 'NIFTY', { ltp: 1, rows: [{ strike: 1 }] })).toBe(map)
  })

  it('is a new map with what changed, the rest kept', () => {
    const map = { NIFTY: { ltp: 1, rows: [{ strike: 1 }] } }
    const next = keptIn(map, 'NIFTY', { ltp: 2, rows: [{ strike: 1 }] })
    expect(next).toEqual({ NIFTY: { ltp: 2, rows: [{ strike: 1 }] } })
    expect(next.NIFTY?.rows).toBe(map.NIFTY.rows)
    expect(keptIn(map, 'OTHER', { ltp: 1, rows: [] })).toHaveProperty('OTHER')
  })
})
