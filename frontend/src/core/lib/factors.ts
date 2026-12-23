import type { ParamValues } from '../api/types'

/** Each factor's name on screen, by the name the backend gives it. */
export const FACTOR_LABEL: Record<string, string> = {
  ema_cross: 'EMA crossover',
  vwap_position: 'Futures vs VWAP',
  supertrend: 'Supertrend',
  pcr: 'Put-call ratio',
  oi_change_atm: 'ATM OI build-up',
  max_pain_drift: 'Max-pain drift',
  premium_momentum: 'CE vs PE momentum',
  iv_change: 'IV change',
  premium_confirmation: 'Premium confirmation',
  dollar_index: 'Dollar index (proxy, retired)', // E50: only in biases stored before
  usd_inr: 'USD/INR',
  crude: 'Crude oil',
  gold: 'Gold',
  silver: 'Silver',
  gift_nifty: 'GIFT Nifty gap',
  fii_activity: 'FII activity',
  dii_activity: 'DII activity',
  futures_oi: 'Futures OI build-up',
  net_volume: 'Net traded volume',
  book_imbalance: 'Order-book lean',
  peer_metal: 'Other metal’s trend',
  world_metal: 'Spot gold / silver (XAUUSD / XAGUSD)',
  // E66: the US ETF votes went with Alpaca; only in biases stored before
  us_metal: 'US ETF (GLD / SLV, retired)',
  us_dollar: 'US dollar (UUP, retired)',
  us_real_yield: 'US real yields (TIP, retired)',
  us_miners: 'US miners (GDX / SIL, retired)',
  option_pcr: 'Put/call ratio change',
  option_walls: 'OI walls',
  option_skew: 'Call/put IV skew',
}

/** A scope with factor switches, as its engine names it, and where its switches sit in the
 * parameters (section, then group, then the contract for a metal). Each market module
 * declares its own (`MarketContribution.factorScopes`). */
export interface FactorScope {
  scope: string
  path: readonly string[]
  label: string
}

/** factor name -> 'on' | 'off' */
export type Switches = Record<string, string>

/** One index's or metal's switches in the config in force (E16); undefined without a scope
 * or when the parameters do not hold its market. */
export function factorSwitches(
  params: ParamValues | undefined,
  scope: FactorScope | undefined,
): Switches | undefined {
  const path = scope?.path
  if (!path) return undefined
  let value: unknown = params
  for (const key of path) {
    value = value && typeof value === 'object' ? (value as Record<string, unknown>)[key] : undefined
  }
  return value && typeof value === 'object' ? (value as Switches) : undefined
}

/** the names set to 'off' in `switches`; none for a scope that has no switches */
export function offNames(switches: Switches | undefined): string[] {
  return Object.entries(switches ?? {})
    .filter(([, v]) => v === 'off')
    .map(([k]) => k)
}

/** One or two plain sentences on what each factor reads and which way it votes (docs/signal.md §4). */
export const FACTOR_HELP: Record<string, string> = {
  ema_cross:
    'Gap between the fast (9) and slow (21) EMA of spot closes. Fast above slow is bullish.',
  vwap_position:
    'Where the future trades against today’s VWAP. Above VWAP is bullish; 0.3 % away is full strength.',
  supertrend:
    'Which side of the Supertrend line spot is on. A fresh flip counts a third at first and grows over three bars.',
  pcr: 'Put-call ratio over ATM ± 5 strikes. Above 1 (more puts written) is read as bullish.',
  oi_change_atm:
    'Open-interest build-up in the calls and puts near ATM over the last minute, signed by whether premiums rose or fell.',
  max_pain_drift: 'How far the max-pain strike has moved in 15 minutes. Moving up is bullish.',
  premium_momentum:
    '5-minute change of the ATM call minus that of the ATM put. Calls outpacing puts is bullish.',
  iv_change:
    'Rising implied volatility, in the direction spot is moving. Falling IV does not vote.',
  premium_confirmation:
    'Whether option premiums back the 5-minute spot move. A divergence pulls against the move.',
  usd_inr: 'The USD/INR future. A weaker rupee is bearish.',
  crude: 'MCX crude oil. Rising crude is bearish: a bigger import bill and inflation.',
  gold: 'MCX gold. Money moving into gold is read as risk-off, so bearish.',
  silver: 'MCX silver. Shown for information only; it carries no weight.',
  gift_nifty:
    'GIFT Nifty’s overnight move (NIFTY only). Votes with or against the gap at the open and fades out over the first 30 minutes.',
  fii_activity:
    'What foreign institutions did in index futures on the trading day before (NIFTY only). Net buying is bullish. Their dealing in shares is shown, not scored.',
  dii_activity:
    'What domestic institutions did in shares on the trading day before (NIFTY only). Buying more than their 20-day usual is bullish.',
  futures_oi:
    'Open-interest build-up in the metal’s future, signed by the price move: long build-up is bullish, short build-up bearish.',
  net_volume: 'Volume traded at the ask minus volume at the bid. Buyers lifting offers is bullish.',
  book_imbalance: 'Which way the order book leans: more bids than offers is bullish.',
  peer_metal: 'The trend of the other metal (silver for gold, gold for silver), read as support.',
  world_metal:
    'The metal’s world spot price (XAUUSD for gold, XAGUSD for silver, from cTrader) over 15 minutes, about 23 hours a day; or its world future from Coinbase when world_price in Config says so. Rising is bullish.',
  option_pcr:
    'The metal’s MCX options: put OI over call OI near the money, its change over 30 minutes. Puts written under the price (PCR rising) is bullish. GOLDM and SILVERM read their metal’s options.',
  option_walls:
    'The strike below the price with the most put OI (support) and the one above with the most call OI (resistance). Walls moving up is bullish; a close through a wall is a full vote that way.',
  option_skew:
    'At-the-money call IV minus put IV, its change over 30 minutes. Calls bid up against puts is bullish.',
}
