import type { BiasOut, ParamValues, SignalOut } from '../api/types'
import { paramGroup } from './params'
import { METAL_TABS } from '../state/store'
import { isLong } from './direction'

/** the `neutral_band` default, used until the parameters have come */
const DEFAULT_NEUTRAL_BAND = 0.2

/**
 * The |bias| under which the view reads Neutral, as set for the focus: a metal's from the
 * bullion parameters, an index's from the bias ones (each is edited on its own).
 */
export function neutralBand(params: ParamValues | undefined, focus: string): number {
  const group = METAL_TABS.includes(focus)
    ? paramGroup(params, 'bullion', 'bullion')
    : paramGroup(params, 'nse', 'bias')
  const band = group?.neutral_band
  return typeof band === 'number' ? band : DEFAULT_NEUTRAL_BAND
}

type Fired = Pick<
  SignalOut,
  'index' | 'minute_ts' | 'direction' | 'bias' | 'strength' | 'breakdown'
>

/**
 * The market view a signal fired on, rebuilt from the breakdown stored with it
 * (`engine/bias_engine.py:breakdown_json`), so `EvidenceTable` can show it again.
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
