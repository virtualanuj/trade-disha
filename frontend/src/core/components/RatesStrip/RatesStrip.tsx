import { memo, type ReactNode } from 'react'

import { fmtPrice, fmtSigned } from '../../lib/format'
import { isOld } from '../../lib/liveness'
import type { Rate } from '../../lib/rates'
import { PriceDot } from '../PriceDot/PriceDot'

/** Green up, red down, muted flat or unknown: by sign, since a small % still has a side. */
function changeColour(v: number | null): string {
  if (v == null || v === 0) return 'text-fg-muted'
  return v > 0 ? 'text-bull' : 'text-bear'
}

/**
 * The rates strip under the top bar (E26, spec §11.2): each market's entries, from its
 * module (`MarketContribution.RatesPart`, which draws them with `RateItems`): NIFTY,
 * SENSEX, the metals and the spot prices, each with its price and day change %.
 */
export function RatesStrip({ children }: { children: ReactNode }) {
  return (
    <div
      className="flex items-center gap-x-1 overflow-x-auto whitespace-nowrap border-b border-border bg-bg-elev px-3 py-1 text-xs"
      role="list"
      aria-label="Rates"
      data-testid="rates-strip"
    >
      {children}
    </div>
  )
}

/**
 * One market's entries on the strip. An entry with a tab opens it. A rule goes before every
 * entry but the strip's first, whichever market's that is.
 */
export function RateItems({
  rates,
  onOpen,
}: {
  rates: Rate[]
  /** stable: the tab to show */
  onOpen: (tab: string) => void
}) {
  return rates.map((r) => (
    <span key={r.name} role="listitem" className="group/rate flex items-center">
      <span aria-hidden="true" className="hidden px-2 text-border group-not-first/rate:inline">
        │
      </span>
      <RateEntry r={r} onOpen={onOpen} />
    </span>
  ))
}

const RateEntry = memo(function RateEntry({
  r,
  onOpen,
}: {
  r: Rate
  onOpen: (tab: string) => void
}) {
  const old = isOld(r.live)
  /** where the price comes from and how live it is; nothing for a rate that does not say */
  const about = r.live ? `${r.name}${r.source ? ` (${r.source})` : ''}: ${r.live.text}` : undefined
  const body = (
    <>
      {r.live ? <PriceDot live={r.live} /> : null}
      {/* the dot keeps its full colour: red has to stand out beside an old price */}
      <span className={`flex items-baseline gap-1.5 ${old ? 'opacity-50' : ''}`}>
        <span className="font-medium text-fg-muted">{r.name}</span>
        <span className="font-mono tabular-nums text-fg">{fmtPrice(r.ltp)}</span>
        <span className={`font-mono tabular-nums ${changeColour(r.changePct)}`}>
          {r.changePct == null ? '' : `${fmtSigned(r.changePct, 2)}%`}
        </span>
      </span>
    </>
  )
  const { tab } = r
  if (tab == null) {
    return (
      <span
        className="flex items-baseline gap-1.5"
        data-testid={`rate-${r.name}`}
        data-stale={old ? 'true' : undefined}
        title={about}
      >
        {body}
      </span>
    )
  }
  return (
    <button
      type="button"
      className="flex items-baseline gap-1.5 rounded px-1 hover:bg-accent/10"
      data-testid={`rate-${r.name}`}
      data-stale={old ? 'true' : undefined}
      title={about ? `${about}. Open ${tab}` : `Open ${tab}`}
      onClick={() => {
        onOpen(tab)
      }}
    >
      {body}
    </button>
  )
})
