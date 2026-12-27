import type { ParameterField, ParamValues } from '../api/types'

/** Config values as text, keyed by path ("bias.entry_threshold"): what the editor edits. */
export type Draft = Record<string, string>

const TIME = /^(\d{2}:\d{2}):00$/

/** a config value as the editor shows it: "09:20:00" as "09:20", a list (or null) as JSON */
function text(v: unknown): string {
  if (typeof v === 'string') return TIME.exec(v)?.[1] ?? v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  return JSON.stringify(v)
}

/** Every value in a config as text by its path; times lose their ":00" seconds. */
export function flatten(params: ParamValues): Draft {
  const out: Draft = {}
  const walk = (node: unknown, prefix: string) => {
    if (typeof node === 'object' && node !== null && !Array.isArray(node)) {
      for (const [k, v] of Object.entries(node)) walk(v, prefix ? `${prefix}.${k}` : k)
    } else {
      out[prefix] = text(node)
    }
  }
  walk(params, '')
  return out
}

/**
 * Two values as the editor holds them are the same: equal text, or equal numbers. A value a
 * config does not hold (one that may be left empty, never set) is the same as an empty box.
 */
export function same(a: string | undefined, b: string | undefined): boolean {
  if (a === undefined && b === undefined) return false
  const [x, y] = [(a ?? '').trim(), (b ?? '').trim()]
  if (x === y) return true
  return x !== '' && y !== '' && Number(x) === Number(y)
}

/** The paths at which two configs differ, in the order of `a` and then what only `b` has. */
export function changedPaths(a: Draft, b: Draft): string[] {
  const paths = [...Object.keys(a), ...Object.keys(b).filter((p) => !(p in a))]
  return paths.filter((p) => !same(a[p], b[p]))
}

/**
 * The draft put back into the nested shape the API takes, on a copy of `base`. Numbers
 * become numbers; text that is not one is sent as typed so the server names the field; a
 * value that may be left empty is sent as null when it is.
 */
export function toValues(base: ParamValues, fields: ParameterField[], draft: Draft): ParamValues {
  const out = JSON.parse(JSON.stringify(base)) as ParamValues
  for (const f of fields) {
    const raw = draft[f.path]
    if (raw === undefined) continue
    const typed = raw.trim()
    const numeric = f.kind === 'number' || f.kind === 'integer'
    const number = numeric && typed !== '' && Number.isFinite(Number(typed)) ? Number(typed) : typed
    const value = f.optional && typed === '' ? null : number
    const keys = f.path.split('.')
    const last = keys.pop()
    let node: Record<string, unknown> = out
    for (const k of keys) {
      // a group the config does not hold yet (nothing in it was ever set) is made
      if (typeof node[k] !== 'object' || node[k] === null) node[k] = {}
      node = node[k] as Record<string, unknown>
    }
    if (last !== undefined) node[last] = value
  }
  return out
}

/** a bound with a true minus sign and Indian grouping, up to six places */
const num = (n: number): string =>
  (n < 0 ? '−' : '') + Math.abs(n).toLocaleString('en-IN', { maximumFractionDigits: 6 })

/**
 * The short hint shown under a field's input: "0 – 1", "> 0", "≥ 1, < 1", "HH:MM IST"; for a
 * time that may be left empty, also what applies then ("HH:MM IST; empty: 08:00").
 * Integers add "whole number"; a choice has none.
 */
export function rangeHint(f: ParameterField): string | null {
  if (f.kind === 'choice') return null
  if (f.kind === 'time') {
    if (!f.optional) return 'HH:MM IST'
    return f.when_empty == null ? 'HH:MM IST, or empty' : `HH:MM IST; empty: ${f.when_empty}`
  }
  let range: string | null
  if (f.ge != null && f.le != null) range = `${num(f.ge)} – ${num(f.le)}`
  else {
    const lo = f.ge != null ? `≥ ${num(f.ge)}` : f.gt != null ? `> ${num(f.gt)}` : null
    const hi = f.le != null ? `≤ ${num(f.le)}` : f.lt != null ? `< ${num(f.lt)}` : null
    range = [lo, hi].filter(Boolean).join(', ') || null
  }
  if (f.kind === 'integer') return range ? `${range}, whole number` : 'whole number'
  return range ?? 'any number'
}
