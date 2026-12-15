/** Where a bullion tab's chart comes from (E67): the MCX future (Upstox) or cTrader's spot
 * price of its metal. One choice for every metal tab; display only. */
export type ChartSource = 'mcx' | 'spot'

/** A stored choice back to a valid one; anything else is MCX. */
export const asChartSource = (v: unknown): ChartSource => (v === 'spot' ? 'spot' : 'mcx')
