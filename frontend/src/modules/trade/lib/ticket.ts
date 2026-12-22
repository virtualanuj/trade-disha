/** A number typed by the trader, or null when the box does not hold one. */
export function parseLevel(text: string): number | null {
  const v = Number(text.trim())
  return text.trim() === '' || !Number.isFinite(v) ? null : v
}

/** How a level is rounded, in words: "to the nearest ₹0.05" for an option, "₹1" for a future. */
export function nearestTick(tick: number): string {
  return `to the nearest ₹${String(tick)}`
}

/** Lots typed on a ticket: a whole number from 1 to 100, or null when the box holds none. */
export function parseLots(text: string): number | null {
  const v = Number(text.trim())
  return Number.isInteger(v) && v >= 1 && v <= 100 ? v : null
}

/** The lots each market (NIFTY, GOLD, GOLDM, …) last opened a paper trade with (E73), so
 * the signal card and a ticket start from them; kept until the page reloads, never stored:
 * the default in Config is the lasting one. */
const lastLots = new Map<string, number>()

export function rememberedLots(market: string): number | undefined {
  return lastLots.get(market)
}

export function rememberLots(market: string, lots: number): void {
  lastLots.set(market, lots)
}

/** forget every market's lots (tests) */
export function forgetLots(): void {
  lastLots.clear()
}
