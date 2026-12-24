/** the hash that opens the Trade page on its bank statement */
export const BANK_HASH = 'bank'
/** the hash that opens it on the trades' analytics */
export const ANALYTICS_HASH = 'analytics'
/** the hash that opens it on the shares held (spec §8.12) */
export const SHARES_HASH = 'shares'

export const ANALYTICS_LABEL = 'Analytics'
export const BANK_LABEL = 'Bank statement'
export const SHARES_LABEL = 'Shares'
/** each view's name in the browser's tab, by hash; the trades themselves are just "Trade" */
export const VIEW_TITLES: Readonly<Record<string, string>> = {
  [ANALYTICS_HASH]: ANALYTICS_LABEL,
  [BANK_HASH]: BANK_LABEL,
  [SHARES_HASH]: SHARES_LABEL,
}
