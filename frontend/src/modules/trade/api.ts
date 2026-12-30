import { getJson, postJson, refusalOf, send } from '../../core/api/client'
import type { TicketTarget } from '../../core/api/types'
import type {
  BankStatementOut,
  PaperTradeDetailOut,
  PaperTradeOut,
  Product,
  ShareBookOut,
  ShareHistoryOut,
  ShareOrderOut,
  SharePerformanceOut,
  TradedProduct,
  ShareQuoteOut,
  ShareSide,
  ShareTaxOut,
  StatementKind,
  TicketOut,
  TradeDayOut,
  TradePathOut,
} from './types'

/** a paper trade on a signal, filled at the server's price now, at `lots` when given,
 * else the contract's default; a refusal (degraded mode, among others) throws `Refused` */
export function openPaperTrade(
  signalId: string,
  lots?: number,
  product: Product = 'INTRADAY',
): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>('/api/paper-trades', {
    signal_id: signalId,
    product,
    ...(lots === undefined ? {} : { lots }),
  })
}

/** close an open trade by hand at the server's price now; refused in degraded mode */
export function closePaperTrade(tradeId: string): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>(`/api/paper-trades/${encodeURIComponent(tradeId)}/close`)
}

/** the ticket's query string; strike, contract and lots only when given */
function ticketQuery(t: TicketTarget): string {
  const q = new URLSearchParams({ index: t.index, direction: t.direction })
  if (t.strike !== null) q.set('strike', String(t.strike))
  if (t.contract) q.set('contract', t.contract)
  if (t.lots !== undefined) q.set('lots', String(t.lots))
  return q.toString()
}

/** a GET whose refusal is worth showing: the server's reason, thrown as `Refused` */
async function getOrRefused<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await send(path, signal ? { signal } : {})
  if (!res.ok) throw await refusalOf(res)
  return (await res.json()) as T
}

/** The ticket for a trade opened by hand; a refusal comes back in `refusal`. */
export function fetchTicket(t: TicketTarget, signal?: AbortSignal): Promise<TicketOut> {
  return getOrRefused<TicketOut>(`/api/paper-trades/ticket?${ticketQuery(t)}`, signal)
}

/** Open a trade by hand. A level left out is the signal rule's at the fill. */
export function openManualTrade(
  t: TicketTarget,
  levels: { quoted: number | null; target: number | null; stop: number | null },
  product: Product = 'INTRADAY',
): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>('/api/paper-trades/manual', {
    index: t.index,
    direction: t.direction,
    strike: t.strike,
    quoted: levels.quoted,
    target: levels.target,
    stop: levels.stop,
    contract: t.contract ?? null,
    lots: t.lots ?? null,
    product,
  })
}

/** Change an open trade's target and stop. */
export function setTradeLevels(
  tradeId: string,
  target: number,
  stop: number,
): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>(
    `/api/paper-trades/${encodeURIComponent(tradeId)}/levels`,
    { target, stop },
    'PATCH',
  )
}

/** Switch an open trade between intraday and held overnight. */
export function setTradeProduct(tradeId: string, product: Product): Promise<PaperTradeOut> {
  return postJson<PaperTradeOut>(
    `/api/paper-trades/${encodeURIComponent(tradeId)}/product`,
    { product },
    'PATCH',
  )
}

export interface TradeQuery {
  index?: string
  from?: string
  to?: string
  /** 'open' or 'closed'; both when left out */
  status?: 'open' | 'closed'
}

/** `?k=v` of the filters set; an empty or missing one is left out */
function query(q: TradeQuery | StatementQuery | ShareDays): string {
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(q)) {
    if (typeof v === 'string' && v) params.set(k, v)
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** the Trade page's rows, by index, ISO date range and status */
export function fetchPaperTrades(q: TradeQuery, signal?: AbortSignal): Promise<PaperTradeOut[]> {
  return getJson<PaperTradeOut[]>(`/api/paper-trades${query(q)}`, signal)
}

/** one IST day's trades and cash; today's, by the server's market clock, with no day */
export function fetchTradeDay(day: string, signal?: AbortSignal): Promise<TradeDayOut> {
  const q = day ? `?day=${encodeURIComponent(day)}` : ''
  return getJson<TradeDayOut>(`/api/paper-trades/day${q}`, signal)
}

/** one trade with its signal (null when opened by hand) and every set of levels it has had */
export function fetchPaperTradeDetail(
  tradeId: string,
  signal?: AbortSignal,
): Promise<PaperTradeDetailOut> {
  return getJson<PaperTradeDetailOut>(`/api/paper-trades/${encodeURIComponent(tradeId)}`, signal)
}

/** a trade's chart: its instrument's recorded price over the trade, and its underlying */
export function fetchTradePath(tradeId: string, signal?: AbortSignal): Promise<TradePathOut> {
  return getJson<TradePathOut>(`/api/paper-trades/${encodeURIComponent(tradeId)}/path`, signal)
}

export interface StatementQuery {
  index?: string
  from?: string
  to?: string
  kind?: StatementKind | ''
}

/** the bank's statement, by index, ISO date range and kind */
export function fetchBankStatement(
  q: StatementQuery,
  signal?: AbortSignal,
): Promise<BankStatementOut> {
  return getJson<BankStatementOut>(`/api/bank/statement${query(q)}`, signal)
}

/** An order for shares as the trader asks for it (spec §30.1). */
export interface ShareOrderAsk {
  symbol: string
  side: ShareSide
  product: TradedProduct
  qty: number
  /** null: at the market */
  limit: number | null
  /** set on the shares bought */
  target: number | null
  stop: number | null
}

/** What an order would be now; a refusal comes back in `refusal`. */
export function fetchShareQuote(ask: ShareOrderAsk, signal?: AbortSignal): Promise<ShareQuoteOut> {
  const q = new URLSearchParams()
  for (const k of ['symbol', 'side', 'product', 'qty', 'limit', 'target', 'stop'] as const) {
    if (ask[k] !== null) q.set(k, String(ask[k]))
  }
  return getOrRefused<ShareQuoteOut>(`/api/share-book/ticket?${q.toString()}`, signal)
}

/** place a paper order: it fills against the book at once, and what is left waits */
export function submitShareOrder(ask: ShareOrderAsk): Promise<ShareOrderOut> {
  return postJson<ShareOrderOut>('/api/share-book', ask)
}

const orderPath = (id: string) => `/api/share-book/${encodeURIComponent(id)}`

/** change a waiting order: `qty` is all of it, what has filled included */
export function changeShareOrder(
  id: string,
  qty: number,
  limit: number | null,
): Promise<ShareOrderOut> {
  return postJson<ShareOrderOut>(orderPath(id), { qty, limit }, 'PATCH')
}

/** take a waiting order back; what has filled stays */
export function withdrawShareOrder(id: string): Promise<ShareOrderOut> {
  return postJson<ShareOrderOut>(orderPath(id), undefined, 'DELETE')
}

export interface ShareLevels {
  target: number | null
  stop: number | null
}

/** the target and the stop on shares held; null takes one off */
export function setShareLevels(
  symbol: string,
  product: TradedProduct,
  levels: ShareLevels,
): Promise<ShareLevels> {
  const path = `/api/share-book/levels/${product}/${encodeURIComponent(symbol)}`
  return postJson<ShareLevels>(path, levels, 'PUT')
}

/** a delivery holding as the trader gives it; `cash` came with it, or below zero was paid */
export interface HoldingAsGiven {
  qty: number
  average: number
  cash: number
}

/** set what is held of a share by hand, after an event the app cannot work out (spec §30.2) */
export function correctHolding(symbol: string, held: HoldingAsGiven): Promise<ShareBookOut> {
  const path = `/api/share-book/holdings/${encodeURIComponent(symbol)}`
  return postJson<ShareBookOut>(path, held, 'PUT')
}

/** repay the loan on a share from the bank: it is then held in full (spec §30.4) */
export function payOffLoan(symbol: string): Promise<ShareBookOut> {
  return postJson<ShareBookOut>(`/api/share-book/payoff/${encodeURIComponent(symbol)}`)
}

/** an event that waited has been seen to, or is nothing */
export function dismissEvent(id: number): Promise<ShareBookOut> {
  return postJson<ShareBookOut>(`/api/share-book/events/${String(id)}`, undefined, 'DELETE')
}

export interface ShareDays {
  /** ISO days; '' for no bound */
  from: string
  to: string
}

/** how the shares kept have done over the evenings from `from` on (ISO; all without), beside
 * the index (spec §30.7) */
export function fetchSharePerformance(
  from: string | null,
  signal?: AbortSignal,
): Promise<SharePerformanceOut> {
  const q = from === null ? '' : `?from=${from}`
  return getJson<SharePerformanceOut>(`/api/share-book/performance${q}`, signal)
}

/** a tax year's sales of shares, dividends and totals (spec §30.8); this year's without `year`,
 * which is the year its April is in */
export function fetchShareTax(year: number | null, signal?: AbortSignal): Promise<ShareTaxOut> {
  const q = year === null ? '' : `?year=${String(year)}`
  return getJson<ShareTaxOut>(`/api/share-book/tax${q}`, signal)
}

/** the orders placed, and the shares sold, on some days */
export function fetchShareHistory(days: ShareDays, signal?: AbortSignal): Promise<ShareHistoryOut> {
  return getJson<ShareHistoryOut>(`/api/share-book/history${query(days)}`, signal)
}
