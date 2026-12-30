import { memo, type ReactNode } from 'react'

import { fmtPrice, fmtSigned } from '../../lib/format'
import { sameValue } from '../../lib/keep'
import { isOld } from '../../lib/liveness'
import type { Rate } from '../../lib/rates'
import type { Family } from '../../lib/tickers'
import { usePref } from '../../lib/usePref'
import { PriceDot } from '../PriceDot/PriceDot'

/** Green up, red down, muted flat or unknown: by sign, since a small % still has a side. */
function changeColour(v: number | null): string {
  if (v == null || v === 0) return 'text-fg-muted'
  return v > 0 ? 'text-bull' : 'text-bear'
}

/**
 * The rates strip under the top bar (spec §10.2): each market's entries, from its
 * module (`MarketContribution.RatesPart`, which draws them with `RateItems`): the indices',
 * gold's and silver's groups, each price with its day change %.
 */
export function RatesStrip({ children }: { children: ReactNode }) {
  return (
    <div
      className="flex items-center gap-x-2 overflow-x-auto whitespace-nowrap border-b border-border bg-bg-elev px-3 py-1 text-xs"
      role="group"
      aria-label="Rates"
      data-testid="rates-strip"
    >
      {children}
    </div>
  )
}

/** A group's look: its name when hidden, how it is spoken of, and its hue (none: plain). */
const GROUPS: Record<Family, { label: string; spoken: string; text: string; ground: string }> = {
  index: { label: 'INDICES', spoken: 'index', text: 'text-fg-muted', ground: '' },
  gold: {
    label: 'GOLD',
    spoken: 'gold',
    text: 'text-gold',
    ground: 'bg-gold-tint ring-1 ring-inset ring-gold/30',
  },
  silver: {
    label: 'SILVER',
    spoken: 'silver',
    text: 'text-silver',
    ground: 'bg-silver-tint ring-1 ring-inset ring-silver/30',
  },
}

const FAMILY_ORDER = ['index', 'gold', 'silver'] as const

/**
 * One market's entries on the strip, a group per family: the indices, gold
 * and silver. An entry with a tab opens it.
 */
export function RateItems({
  rates,
  onOpen,
}: {
  rates: Rate[]
  /** stable: the tab to show */
  onOpen: (tab: string) => void
}) {
  return FAMILY_ORDER.map((family) => {
    const own = rates.filter((r) => r.family === family)
    return own.length > 0 ? (
      <RateGroup key={family} family={family} rates={own} onOpen={onOpen} />
    ) : null
  })
}

/** A family's prices on its own ground, with a switch that hides them down to its name and
 * their count ("GOLD ▸ 3") and shows them again; remembered in this browser. Display only. */
function RateGroup({
  family,
  rates,
  onOpen,
}: {
  family: Family
  rates: Rate[]
  onOpen: (tab: string) => void
}) {
  const [hidden, setHidden] = usePref(`tradedisha.ratesHidden.${family}`, (v) => v === true)
  const { label, spoken, text, ground } = GROUPS[family]
  const does = hidden ? `Show the ${spoken} prices` : `Hide the ${spoken} prices`
  return (
    <span
      role="group"
      aria-label={`${spoken.charAt(0).toUpperCase()}${spoken.slice(1)} prices`}
      className={`flex shrink-0 items-center rounded px-1.5 py-0.5 ${ground}`}
    >
      <button
        type="button"
        className={`rounded px-1 font-semibold hover:bg-accent/10 ${text} ${
          hidden ? 'text-[10px] tracking-wide' : 'mr-0.5 text-base leading-4'
        }`}
        aria-expanded={!hidden}
        aria-label={hidden ? `${does} (${String(rates.length)})` : does}
        title={does}
        onClick={() => {
          setHidden(!hidden)
        }}
      >
        {hidden ? `${label} ▸ ${String(rates.length)}` : '▾'}
      </button>
      {hidden ? null : (
        <span role="list" className="flex items-center">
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
        </span>
      )}
    </span>
  )
}

/** a rate is worked out anew at each drawing of the strip: the same if it reads the same */
const sameRate = (
  a: { r: Rate; onOpen: (tab: string) => void },
  b: { r: Rate; onOpen: (tab: string) => void },
): boolean => a.onOpen === b.onOpen && sameValue(a.r, b.r)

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
}, sameRate)
