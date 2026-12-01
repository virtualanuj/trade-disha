import type { ParameterField, ParamValues } from '../api/types'
import { flatten } from './config'
import { FACTOR_LABEL, FACTOR_SCOPES } from './factors'

export interface GroupInfo {
  title: string
  description: string
  notice?: string
}

const GROUP_INFO: Record<string, GroupInfo> = {
  weights: {
    title: 'Bias Weights',
    description:
      'Share of each evidence group in the index bias score, plus the expiry-day OI adjustment.',
  },
  bias: {
    title: 'Bias Thresholds',
    description: 'Score thresholds for bullish/bearish labels, signal firing, setups, and re-arm.',
  },
  trend: {
    title: 'Price Trend',
    description: 'EMA crossover, futures vs VWAP, and Supertrend settings on 1-minute bars.',
  },
  oi: {
    title: 'Open Interest',
    description: 'Put-call ratio, ATM OI build-up, and max-pain drift calculation windows.',
  },
  premium: {
    title: 'Option Premium',
    description: 'CE vs PE momentum, implied volatility change, and spot-premium confirmation.',
  },
  flow: {
    title: 'Order Flow',
    description: 'Order-book lean and aggressor-trade weights for the trigger entry rule.',
  },
  signal: {
    title: 'Signals & Levels',
    description:
      'Entry mode, targets, stops, expiry-day points, TTL, spread gate, and signal cut-offs.',
  },
  chain: {
    title: 'Option Chain',
    description: 'Strike window and re-centring thresholds around ATM.',
    notice:
      'Note: chain.strike_window and chain.recenter_strikes are currently unread in code; TRADEDISHA_STRIKE_WINDOW and TRADEDISHA_RECENTER_STRIKES in .env govern the live chain.',
  },
  paper: {
    title: 'Index Paper Trading',
    description: 'Default index option lots, square-off time, and round-trip trading cost.',
  },
  bank: {
    title: 'Paper Bank',
    description:
      'Opening cash balance for the shared paper bank. Raising it deposits the difference; lowering withdraws it.',
  },
  bullion: {
    title: 'MCX Bullion',
    description:
      'Thresholds, hours, targets/stops, contract lots, margins, US-release pauses, and bullion bias inputs.',
  },
  news: {
    title: 'Headlines',
    description:
      'Polling frequency for stock headlines (display only; applies immediately on save).',
  },
  macro: {
    title: 'Macro Evidence',
    description:
      'Lookback window, staleness limit, full-strength moves, and GIFT Nifty opening-gap settings.',
  },
}

const ACRONYMS: Record<string, string> = {
  ema: 'EMA',
  vwap: 'VWAP',
  pcr: 'PCR',
  oi: 'OI',
  iv: 'IV',
  roc: 'ROC',
  ttl: 'TTL',
  pct: '%',
  usdinr: 'USD/INR',
  gift: 'GIFT Nifty',
  maxpain: 'Max Pain',
  nifty: 'NIFTY',
  banknifty: 'BANK NIFTY',
  goldm: 'GOLDM',
  silverm: 'SILVERM',
}

function titleToken(token: string): string {
  const lower = token.toLowerCase()
  const mapped = ACRONYMS[lower]
  if (mapped) return mapped
  return lower.charAt(0).toUpperCase() + lower.slice(1)
}

/** Human-friendly title for a parameter group key. */
export function groupInfo(group: string): GroupInfo {
  return (
    GROUP_INFO[group] ?? {
      title: titleToken(group),
      description: `Parameters in the ${group} group.`,
    }
  )
}

/** Human-friendly label derived from `ParameterField.key` (preserving acronyms). */
export function fieldLabel(f: ParameterField): string {
  return f.key
    .split('.')
    .map((part) => part.split('_').map(titleToken).join(' '))
    .join(' · ')
}

export interface VersionDiffItem {
  path: string
  label: string
  groupTitle: string
  selectedValue: string
  currentValue: string
}

const FACTOR_SCOPE_BY_KEY = new Map<string, string>(FACTOR_SCOPES.map((s) => [s.key, s.label]))

/** All parameter and factor differences between a selected version and the active version. */
export function versionDiffs(
  selectedParams: ParamValues,
  currentParams: ParamValues,
  fields: ParameterField[],
): VersionDiffItem[] {
  const selected = flatten(selectedParams)
  const current = flatten(currentParams)
  const fieldByPath = new Map(fields.map((f) => [f.path, f]))
  const allPaths = [...new Set([...Object.keys(selected), ...Object.keys(current)])]

  const diffs: VersionDiffItem[] = []
  for (const path of allPaths) {
    const sel = selected[path]
    const cur = current[path]
    if (sel === cur) continue
    if (sel !== undefined && cur !== undefined) {
      const nSel = Number(sel)
      const nCur = Number(cur)
      if (
        sel.trim() !== '' &&
        cur.trim() !== '' &&
        Number.isFinite(nSel) &&
        Number.isFinite(nCur)
      ) {
        if (nSel === nCur) continue
      }
    }
    const f = fieldByPath.get(path)
    if (f) {
      diffs.push({
        path,
        label: fieldLabel(f),
        groupTitle: groupInfo(f.group).title,
        selectedValue: sel ?? '—',
        currentValue: cur ?? '—',
      })
      continue
    }
    if (path.startsWith('factors.')) {
      const [, scopeKey = '', factorKey = ''] = path.split('.')
      const scopeLabel = FACTOR_SCOPE_BY_KEY.get(scopeKey) ?? scopeKey.toUpperCase()
      const factorName = FACTOR_LABEL[factorKey] ?? factorKey
      diffs.push({
        path,
        label: `${scopeLabel}: ${factorName}`,
        groupTitle: 'Factors',
        selectedValue: sel ?? '—',
        currentValue: cur ?? '—',
      })
      continue
    }
    diffs.push({
      path,
      label: path,
      groupTitle: 'Other',
      selectedValue: sel ?? '—',
      currentValue: cur ?? '—',
    })
  }
  return diffs
}
