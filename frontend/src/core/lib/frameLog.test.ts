import type { WireFrame } from '../api/types'
import { FrameLog, summarize, utf8Bytes } from './frameLog'
import { APP } from '../../apps/full'

/** what the drawer shows for a frame: its module's line when its module has one */
const line = (frame: WireFrame) =>
  summarize({ frame, line: APP.modules.find((m) => m.lines?.[frame.type])?.lines?.[frame.type] })

const base = { ts: 0, t_src: null, t_in: null, t_out: 0, t_mkt: 0 }

describe('FrameLog', () => {
  it('keeps the newest frames, newest first, and tells its readers', () => {
    const log = new FrameLog(3)
    const heard = vi.fn()
    const off = log.subscribe(heard)
    for (let i = 0; i < 5; i++) log.record({ ...base, type: 'pong', payload: null }, i, i)
    expect(log.list().map((f) => f.seq)).toEqual([5, 4, 3])
    expect(heard).toHaveBeenCalledTimes(5)
    off()
    log.record({ ...base, type: 'pong', payload: null }, 1)
    expect(heard).toHaveBeenCalledTimes(5)
  })
})

describe('summarize', () => {
  it('says what a known frame carries (core’s, or its module’s), and lists the keys of any other', () => {
    const chain = {
      ...base,
      type: 'chain',
      payload: { index: 'FINNIFTY', atm: 52000, rows: [{}, {}] },
    } as unknown as WireFrame
    expect(line(chain)).toBe('FINNIFTY 2 strikes · ATM 52000')
    const bank = {
      ...base,
      type: 'bank',
      payload: { a: 1, b: 2, c: 3, d: 4, e: 5, f: 6 },
    } as unknown as WireFrame
    expect(line(bank)).toBe('a, b, c, d, e, …')
    const bar = {
      ...base,
      type: 'chart_bar',
      payload: { name: 'NIFTY', interval: '30s', role: 'price', candle: { c: 25010.5 } },
    } as unknown as WireFrame
    expect(line(bar)).toBe('NIFTY 30s price close 25010.5')
    const flow = {
      ...base,
      type: 'flow',
      payload: { index: 'NIFTY', score: 0.0679 },
    } as unknown as WireFrame
    expect(line(flow)).toBe('NIFTY score 0.07')
    const bullionChain = {
      ...base,
      type: 'bullion_chain',
      payload: [{}, {}],
    } as unknown as WireFrame
    expect(line(bullionChain)).toBe('2 items')
  })
})

describe('utf8Bytes: a frame’s size on the wire, not its length in characters', () => {
  it.each([
    ['', 0],
    ['{"a":1}', 7],
    ['₹', 3], // the rupee sign
    ['−', 3], // the minus sign
    ['é', 2],
    ['😀', 4], // a surrogate pair is one 4-byte character
  ])('%s is %d bytes', (text, want) => {
    expect(utf8Bytes(text)).toBe(want)
    expect(utf8Bytes(text)).toBe(new TextEncoder().encode(text).length)
  })
})
