/** Where a bullion tab's chart comes from (E67): the MCX future (Upstox), cTrader's spot price
 * of its metal, or its world future on Coinbase (enhancement 98). One choice for every metal tab; display only. */
export type ChartSource = 'mcx' | 'spot' | 'future'

/** A stored choice back to a valid one; anything else is MCX. */
export const asChartSource = (v: unknown): ChartSource =>
  v === 'spot' || v === 'future' ? v : 'mcx'
