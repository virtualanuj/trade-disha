import type { BiasOut, ParamValues, SignalOut } from '../api/types'
import { paramGroup } from './params'
import { isLong } from './direction'

/** the `neutral_band` default, used until the parameters have come */
const DEFAULT_NEUTRAL_BAND = 0.2

/**
 * The |bias| under which the view reads Neutral, as set for the focus's market: where its
 * module keeps it (`biasBand`: NSE's `nse.bias`, bullion's `bullion.bullion`), each edited
 * on its own. The default without one, or until the parameters have come.
 */
export function neutralBand(
  params: ParamValues | undefined,
  where: readonly [string, string] | undefined,
): number {
  const group = where ? paramGroup(params, where[0], where[1]) : undefined
  const band = group?.neutral_band
  return typeof band === 'number' ? band : DEFAULT_NEUTRAL_BAND
}

type Fired = Pick<
  SignalOut,
  'index' | 'minute_ts' | 'direction' | 'bias' | 'strength' | 'breakdown'
>

/**
 * The market view a signal fired on, rebuilt from the breakdown stored with it
 * (`core:engine/bias_common.py:breakdown_json`), so `EvidenceTable` can show it again.
 * A signal only fires on its own side, so the label follows the direction.
 */
export function biasFromSignal(s: Fired): BiasOut {
  const b = s.breakdown
  return {
    index: s.index,
    minute_ts: s.minute_ts,
    bias: s.bias,
    label: isLong(s.direction) ? 'Bullish' : 'Bearish',
    strength: s.strength,
    is_expiry_day: b.is_expiry_day ?? false,
    group_scores: b.group_scores ?? {},
    group_weights: b.group_weights ?? {},
    indicators: b.indicators ?? [],
  }
}
