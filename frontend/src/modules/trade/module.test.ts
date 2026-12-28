import type { WireFrame } from '../../core/api/types'
import { makeHello } from '../../core/test/fixtures'
import { TRADE } from './module'
import { useTradeStore } from './store'
import { makeBank, makeBook, makePosition, trade } from './test/fixtures'

const frame = (type: string, payload: unknown) =>
  ({ type, ts: 0, t_src: null, t_in: null, t_out: 0, t_mkt: 0, payload }) satisfies WireFrame
const send = (f: WireFrame) => TRADE.frames[f.type]?.(f, 0)
const held = () => useTradeStore.getState()

describe('the trade module’s part of the socket', () => {
  it('takes the trades and the bank from a hello, which replaces both', () => {
    useTradeStore.setState({ trades: [{ ...trade, id: 'old' }] })
    TRADE.hello(makeHello({ paper_trades: [trade], bank: makeBank() }))
    expect(held().trades.map((t) => t.id)).toEqual(['t1'])
    expect(held().bank?.balance).toBe(2_500_000)
  })

  it('reads a hello without them (a server without trades) as none', () => {
    useTradeStore.setState({ trades: [trade], bank: makeBank() })
    TRADE.hello(makeHello())
    expect(held().trades).toEqual([])
    expect(held().bank).toBeNull()
  })

  it('merges each trade frame by id, newest first', () => {
    TRADE.hello(makeHello({ paper_trades: [trade], bank: makeBank() }))
    const later = { ...trade, id: 't2', entry_ts: trade.entry_ts + 1 }
    send(frame('paper_trade', { trades: [{ ...trade, ltp: 120 }, later] }))
    expect(held().trades.map((t) => [t.id, t.ltp])).toEqual([
      ['t2', 111],
      ['t1', 120],
    ])
  })

  it('keeps the latest bank from a bank frame', () => {
    send(frame('bank', makeBank({ available: 40, blocked: 60 })))
    expect(held().bank?.available).toBe(40)
  })

  it('takes the share book whole, from a hello and from each frame', () => {
    TRADE.hello(makeHello({ share_book: makeBook({ holdings: [makePosition()] }) }))
    expect(held().shareBook?.holdings.map((p) => p.symbol)).toEqual(['RELIANCE'])
    send(frame('share_book', makeBook()))
    expect(held().shareBook?.holdings).toEqual([])
    TRADE.hello(makeHello())
    expect(held().shareBook).toBeNull()
  })

  it('has a line for its trades in the Live Feeds drawer', () => {
    expect(TRADE.lines?.paper_trade?.(frame('paper_trade', { trades: [trade] }))).toBe('1 trades')
    const book = makeBook({ holdings: [makePosition()] })
    expect(TRADE.lines?.share_book?.(frame('share_book', book))).toBe('1 held, 0 orders today')
  })
})
