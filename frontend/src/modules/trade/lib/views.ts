/** the hash that opens the Trade page on its bank statement */
export const BANK_HASH = 'bank'
/** the hash that opens it on the trades' analytics */
export const ANALYTICS_HASH = 'analytics'

export const ANALYTICS_LABEL = 'Analytics'
export const BANK_LABEL = 'Bank statement'
/** each view's name in the browser's tab, by hash; the trades themselves are just "Trade" */
export const VIEW_TITLES: Readonly<Record<string, string>> = {
  [ANALYTICS_HASH]: ANALYTICS_LABEL,
  [BANK_HASH]: BANK_LABEL,
}
