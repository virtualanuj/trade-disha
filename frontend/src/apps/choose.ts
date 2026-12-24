/*
 * Which apps a page is built from. Imported by `vite.config.ts` too, so it imports nothing.
 */

/** the apps that can run together, in the order of their backend declarations' `position` */
export const LISTED: readonly string[] = ['nse', 'shares', 'bullion']

/** the app that holds every other one, so it is never in a list */
const WHOLE = 'full'

/**
 * The apps a `TRADEDISHA_APP` value names, one or a list with commas (`nse,shares`), in their
 * one order whatever the order typed, as the backend reads it (`core:apps.py:find_app`).
 */
export function chosenApps(value: string): string[] {
  const names = value
    .split(',')
    .map((n) => n.trim())
    .filter((n) => n !== '')
  const known = [WHOLE, ...LISTED]
  if (names.length === 0 || names.some((n) => !known.includes(n))) {
    throw new Error(`TRADEDISHA_APP=${value}: the page is built for ${known.join(', ')}`)
  }
  if (names.every((n) => n === WHOLE)) return [WHOLE]
  if (names.includes(WHOLE)) {
    throw new Error(
      `TRADEDISHA_APP=${value}: ${WHOLE} has every app in it already: run it alone, not in a list`,
    )
  }
  return LISTED.filter((n) => names.includes(n))
}
