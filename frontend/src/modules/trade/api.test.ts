import { Refused } from '../../core/api/client'
import type { TicketTarget } from '../../core/api/types'
import { stubFetch } from '../../core/test/fetch'
import {
  changeShareOrder,
  correctHolding,
  dismissEvent,
  closePaperTrade,
  fetchBankStatement,
  fetchShareHistory,
  fetchShareQuote,
  payOffLoan,
  fetchTradeDay,
  fetchPaperTradeDetail,
  fetchPaperTrades,
  fetchTicket,
  fetchTradePath,
  openManualTrade,
  openPaperTrade,
  setShareLevels,
  setTradeLevels,
  setTradeProduct,
  submitShareOrder,
  withdrawShareOrder,
} from './api'
import { makeShareOrder, trade } from './test/fixtures'

const CALL: TicketTarget = { index: 'NIFTY', direction: 'BUY_CE', strike: 25_000 }
const GOLD: TicketTarget = {
  index: 'GOLDM',
  direction: 'SELL_FUT',
  strike: null,
  contract: 'GOLDM',
  lots: 2,
}

describe("a signal's trade", () => {
  it("opens at the lots given, else leaves them to the contract's default", async () => {
    const asked = stubFetch(trade, 201)
    expect(await openPaperTrade('s1')).toEqual(trade)
    await openPaperTrade('s1', 3, 'CARRY')
    expect(asked).toEqual([
      { method: 'POST', path: '/api/paper-trades', body: { signal_id: 's1', product: 'INTRADAY' } },
      {
        method: 'POST',
        path: '/api/paper-trades',
        body: { signal_id: 's1', lots: 3, product: 'CARRY' },
      },
    ])
  })

  it('closes, and takes new levels, by its id', async () => {
    const asked = stubFetch(trade)
    await closePaperTrade('t1')
    await setTradeLevels('t1', 130, 85)
    await setTradeProduct('t1', 'CARRY')
    expect(asked).toEqual([
      { method: 'POST', path: '/api/paper-trades/t1/close' },
      { method: 'PATCH', path: '/api/paper-trades/t1/levels', body: { target: 130, stop: 85 } },
      { method: 'PATCH', path: '/api/paper-trades/t1/product', body: { product: 'CARRY' } },
    ])
  })

  it.each([
    ['open', () => openPaperTrade('s1')],
    ['close', () => closePaperTrade('t1')],
    ['levels', () => setTradeLevels('t1', 130, 85)],
  ])("says the server's reason when it refuses: %s", async (_, send) => {
    stubFetch({ detail: 'the feed is not live' }, 409)
    const refused = send()
    await expect(refused).rejects.toBeInstanceOf(Refused)
    await expect(refused).rejects.toThrow('the feed is not live')
  })
})

describe('the ticket', () => {
  it('asks by strike for an option, by contract and lots for a future', async () => {
    const asked = stubFetch({ ltp: 101 })
    expect(await fetchTicket(CALL)).toEqual({ ltp: 101 })
    await fetchTicket(GOLD)
    expect(asked).toEqual([
      {
        method: 'GET',
        path: '/api/paper-trades/ticket?index=NIFTY&direction=BUY_CE&strike=25000',
      },
      {
        method: 'GET',
        path: '/api/paper-trades/ticket?index=GOLDM&direction=SELL_FUT&contract=GOLDM&lots=2',
      },
    ])
  })

  it("says the server's reason for a contract it does not have, else the status", async () => {
    stubFetch({ detail: 'no such contract to trade here' }, 404)
    const unknown = fetchTicket(CALL)
    await expect(unknown).rejects.toBeInstanceOf(Refused)
    await expect(unknown).rejects.toThrow('no such contract to trade here')
    stubFetch('<html>', 502)
    await expect(fetchTicket(CALL)).rejects.toThrow('request failed (502)')
  })

  it('stops when the ticket has moved on', async () => {
    stubFetch()
    await expect(fetchTicket(CALL, AbortSignal.abort())).rejects.toThrow('aborted')
  })

  it('opens the trade with the price shown and the levels typed, a blank one as null', async () => {
    const asked = stubFetch(trade, 201)
    await openManualTrade(CALL, { quoted: 101, target: 130, stop: null })
    await openManualTrade(GOLD, { quoted: null, target: null, stop: null })
    expect(asked).toEqual([
      {
        method: 'POST',
        path: '/api/paper-trades/manual',
        body: {
          index: 'NIFTY',
          direction: 'BUY_CE',
          strike: 25_000,
          quoted: 101,
          target: 130,
          stop: null,
          contract: null,
          lots: null,
          product: 'INTRADAY',
        },
      },
      {
        method: 'POST',
        path: '/api/paper-trades/manual',
        body: {
          index: 'GOLDM',
          direction: 'SELL_FUT',
          strike: null,
          quoted: null,
          target: null,
          stop: null,
          contract: 'GOLDM',
          lots: 2,
          product: 'INTRADAY',
        },
      },
    ])
  })
})

describe('the Trade page', () => {
  it('lists trades by the filters set, and all of them with none', async () => {
    const asked = stubFetch([])
    await fetchPaperTrades({ index: '' })
    await fetchPaperTrades({
      index: 'GOLD',
      from: '2026-11-01',
      to: '2026-11-13',
      status: 'closed',
    })
    expect(asked.map((a) => a.path)).toEqual([
      '/api/paper-trades',
      '/api/paper-trades?index=GOLD&from=2026-11-01&to=2026-11-13&status=closed',
    ])
  })

  it('lists the bank statement by the filters set', async () => {
    const asked = stubFetch({ rows: [] })
    await fetchBankStatement({ kind: '' })
    await fetchBankStatement({ index: 'NIFTY', kind: 'SETTLE' })
    expect(asked.map((a) => a.path)).toEqual([
      '/api/bank/statement',
      '/api/bank/statement?index=NIFTY&kind=SETTLE',
    ])
  })

  it('reads today, or the day given', async () => {
    const asked = stubFetch()
    await fetchTradeDay('')
    await fetchTradeDay('2026-12-22')
    expect(asked.map((a) => a.path)).toEqual([
      '/api/paper-trades/day',
      '/api/paper-trades/day?day=2026-12-22',
    ])
  })

  it("reads a trade's detail and its price path", async () => {
    const asked = stubFetch()
    await fetchPaperTradeDetail('t1')
    await fetchTradePath('t1')
    expect(asked.map((a) => a.path)).toEqual(['/api/paper-trades/t1', '/api/paper-trades/t1/path'])
  })
})

describe('share orders', () => {
  const ORDER = {
    symbol: 'M&M',
    side: 'BUY',
    product: 'DELIVERY',
    qty: 10,
    limit: null,
    target: null,
    stop: 1200,
  } as const

  it('asks what an order would be, leaving out what is not set', async () => {
    const asked = stubFetch()
    await fetchShareQuote(ORDER)
    await fetchShareQuote({ ...ORDER, side: 'SELL', product: 'INTRADAY', limit: 0, stop: null })
    expect(asked.map((a) => a.path)).toEqual([
      '/api/share-book/ticket?symbol=M%26M&side=BUY&product=DELIVERY&qty=10&stop=1200',
      '/api/share-book/ticket?symbol=M%26M&side=SELL&product=INTRADAY&qty=10&limit=0',
    ])
  })

  it('places, changes and takes back an order, and sets the levels', async () => {
    const asked = stubFetch(makeShareOrder())
    expect(await submitShareOrder(ORDER)).toEqual(makeShareOrder())
    await changeShareOrder('o1', 12, null)
    await withdrawShareOrder('o1')
    await setShareLevels('M&M', 'DELIVERY', { target: 1400, stop: null })
    await correctHolding('M&M', { qty: 25, average: 1300, cash: -500 })
    await dismissEvent(7)
    await payOffLoan('M&M')
    expect(asked).toEqual([
      { method: 'POST', path: '/api/share-book', body: ORDER },
      { method: 'PATCH', path: '/api/share-book/o1', body: { qty: 12, limit: null } },
      { method: 'DELETE', path: '/api/share-book/o1' },
      {
        method: 'PUT',
        path: '/api/share-book/levels/DELIVERY/M%26M',
        body: { target: 1400, stop: null },
      },
      {
        method: 'PUT',
        path: '/api/share-book/holdings/M%26M',
        body: { qty: 25, average: 1300, cash: -500 },
      },
      { method: 'DELETE', path: '/api/share-book/events/7' },
      { method: 'POST', path: '/api/share-book/payoff/M%26M' },
    ])
  })

  it("says the server's reason when it refuses", async () => {
    stubFetch({ detail: 'no M&M is held' }, 409)
    await expect(submitShareOrder(ORDER)).rejects.toThrow('no M&M is held')
    await expect(fetchShareQuote(ORDER)).rejects.toBeInstanceOf(Refused)
  })

  it('reads the past orders of the days given', async () => {
    const asked = stubFetch()
    await fetchShareHistory({ from: '2026-12-01', to: '' })
    expect(asked.map((a) => a.path)).toEqual(['/api/share-book/history?from=2026-12-01'])
  })
})
