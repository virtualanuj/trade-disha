/** the hashes that open the Trade page on its bank statement; '#journal' is an old name */
export const BANK_HASHES: readonly string[] = ['bank', 'journal']
/** the hash that opens it on the trades' analytics (enhancement 87) */
export const ANALYTICS_HASH = 'analytics'

export const ANALYTICS_LABEL = 'Analytics'
export const BANK_LABEL = 'Bank statement'
/** each view's name in the browser's tab, by hash; the trades themselves are just "Trade" */
export const VIEW_TITLES: Readonly<Record<string, string>> = {
  [ANALYTICS_HASH]: ANALYTICS_LABEL,
  ...Object.fromEntries(BANK_HASHES.map((h) => [h, BANK_LABEL])),
}
