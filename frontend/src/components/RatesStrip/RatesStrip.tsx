import { memo } from 'react'

import { fmtPrice, fmtSigned } from '../../lib/format'
import type { Rate } from '../../lib/rates'
import { ETF_TAB } from '../../state/store'

/** How a click's tab reads: "NSE BULLION" for the ETF tab, else its name. */
function tabTitle(tab: string): string {
  return tab === ETF_TAB ? 'NSE BULLION' : tab
}

/** Green up, red down, muted flat or unknown: by sign, since a small % still has a side. */
function changeColour(v: number | null): string {
  if (v == null || v === 0) return 'text-fg-muted'
  return v > 0 ? 'text-bull' : 'text-bear'
}

/**
 * The rates strip under the top bar (E26, spec §13.2): NIFTY, SENSEX, the metals and
 * their ETFs, each with its price and day change %. An entry with a tab opens it.
 */
export function RatesStrip({
  rates,
  onOpen,
}: {
  rates: Rate[]
  /** stable: the tab to show */
  onOpen: (tab: string) => void
}) {
  return (
    <div
      className="flex items-center gap-x-1 overflow-x-auto whitespace-nowrap border-b border-border bg-bg-elev px-3 py-1 text-xs"
      role="list"
      aria-label="Rates"
      data-testid="rates-strip"
    >
      {rates.map((r, i) => (
        <span key={r.name} role="listitem" className="flex items-center">
          {i > 0 ? (
            <span aria-hidden="true" className="px-2 text-border">
              │
            </span>
          ) : null}
          <RateEntry r={r} onOpen={onOpen} />
        </span>
      ))}
    </div>
  )
}

const RateEntry = memo(function RateEntry({
  r,
  onOpen,
}: {
  r: Rate
  onOpen: (tab: string) => void
}) {
  const body = (
    <>
      <span className="font-medium text-fg-muted">{r.name}</span>
      <span className="font-mono tabular-nums text-fg">{fmtPrice(r.ltp)}</span>
      <span className={`font-mono tabular-nums ${changeColour(r.changePct)}`}>
        {r.changePct == null ? '' : `${fmtSigned(r.changePct, 2)}%`}
      </span>
    </>
  )
  const { tab } = r
  if (tab == null) {
    const stale = r.live === false
    return (
      <span
        className={`flex items-baseline gap-1.5 ${stale ? 'opacity-50' : ''}`}
        data-testid={`rate-${r.name}`}
        data-stale={stale ? 'true' : undefined}
        title={
          r.live === undefined
            ? undefined
            : stale
              ? `${r.name} (US): no recent trade; the US market is shut or quiet`
              : `${r.name} (US, IEX): live`
        }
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
      title={`Open ${tabTitle(tab)}`}
      onClick={() => {
        onOpen(tab)
      }}
    >
      {body}
    </button>
  )
})
