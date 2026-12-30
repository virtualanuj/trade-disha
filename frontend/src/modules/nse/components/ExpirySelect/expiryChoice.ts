/** which expiry the option chain shows: the current one, the next, or a past one by its date, ISO */
export type ExpiryChoice = 'current' | 'next' | `past:${string}`

/** the date of a past choice, ISO; null for the current and the next */
export const pastDate = (choice: ExpiryChoice): string | null =>
  choice.startsWith('past:') ? choice.slice('past:'.length) : null
