import { memo, useCallback } from 'react'
import type { ReactNode } from 'react'

import type { BullionMetalOut, BullionOut } from '../../types'
import type { TicketTarget } from '../../../../core/api/types'
import {
  fmtCount,
  fmtDate,
  fmtOi,
  fmtPrice,
  fmtSigned,
  pnlColour,
} from '../../../../core/lib/format'
import { isOld, STATE_WORD } from '../../../../core/lib/liveness'
import type { SpotRead } from '../../rates'
import { worldRead, type WorldRead } from '../../worldPrice'
import { usePref } from '../../../../core/lib/usePref'
import { Fact, Group, Price, RangeBar } from '../../../../core/components/Facts/Facts'

/** MCX quotes gold per 10 g and silver per kg. */
const UNIT: Record<string, string> = { GOLD: '₹ / 10 g', SILVER: '₹ / kg' }
const EMPTY: never[] = []
/** each card's Details open or closed, remembered apart (E31): `<key>.GOLD`, `<key>.SILVER` */
const DETAILS_KEY = 'tradedisha.bullionDetailsOpen'
/** Details start closed: only a stored `true` opens them */
const asOpen = (v: unknown): boolean => v === true

/**
 * An MCX tab's tiles (E32): its contract's future, then the gold/silver ratio (spec §23.1,
 * §27.2). GOLDM and SILVERM are tabs of their own (E29). With `metal`, only that contract;
 * left out, every contract. With `onTrade` (stable), each card has Buy and Sell for a
 * paper trade by hand (E23).
 */
export function BullionCards({
  bullion,
  metal,
  onTrade,
  spot = null,
  future = null,
  now,
}: {
  bullion: BullionOut | null
  /** the metal tab; left out, every metal side by side */
  metal?: string
  onTrade?: (t: TicketTarget) => void
  /** the focused metal's spot price (cTrader, E65), on its card; null without it */
  spot?: SpotRead | null
  /** and its world future's (Coinbase, enhancement 98) */
  future?: SpotRead | null
  /** the market clock now: with it, the tab's card compares MCX with the world price */
  now?: number
}) {
  const all = bullion?.metals ?? EMPTY
  const focused = metal === undefined ? undefined : all.find((m) => m.metal === metal)
  const metals = focused ? [focused] : all
  if (metals.length === 0) {
    return (
      <p className="text-xs text-fg-muted">
        Live feed only: gold and silver come from MCX through Upstox.
      </p>
    )
  }
  const ratio = bullion?.ratio ?? null
  // A tab's one contract takes the panel's width, with the ratio in its price row (E54);
  // every contract at once sits two to a row, the ratio below.
  return (
    <div className="flex flex-col gap-3" data-testid="bullion-view">
      <div
        className={focused ? 'grid gap-3' : 'grid gap-3 lg:grid-cols-2'}
        data-testid="bullion-cards"
      >
        {metals.map((m) => (
          <Box key={m.metal}>
            <MetalCard
              m={m}
              onTrade={onTrade}
              spot={focused ? spot : null}
              future={focused ? future : null}
              ratio={focused ? ratio : undefined}
              now={focused ? now : undefined}
            />
          </Box>
        ))}
      </div>
      {focused ? null : <Ratio ratio={ratio} />}
    </div>
  )
}

/** The gold/silver ratio of the two near-month futures. */
function Ratio({ ratio }: { ratio: number | null }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-xs">
      <span
        className="text-fg-muted"
        title="Kilograms of silver one kilogram of gold buys, from the two near-month futures"
      >
        Gold / silver ratio
      </span>
      <span className="font-mono text-base" data-testid="bullion-ratio">
        {ratio == null ? '—' : ratio.toFixed(2)}
      </span>
    </div>
  )
}

/** a card's bordered frame */
function Box({ children }: { children: ReactNode }) {
  return <section className="rounded border border-border bg-bg-elev p-3">{children}</section>
}

/** a best bid or ask as price × quantity, or the price alone when no quantity came */
function withQty(price: number | null, qty: number | null): string {
  return qty == null ? fmtPrice(price) : `${fmtPrice(price)} × ${fmtCount(qty)}`
}

/** Where `ltp` sits between `low` and `high`, 0 to 1; null when unknown or flat. */
function rangePos(ltp: number | null, high: number | null, low: number | null): number | null {
  return ltp != null && high != null && low != null && high > low
    ? (ltp - low) / (high - low)
    : null
}

/** `ref` as a signed percentage away from `price`. */
function awayPct(price: number | null, ref: number | null): string {
  if (price == null || !ref) return ''
  return `${fmtSigned(((ref - price) / price) * 100, 1)}%`
}

/**
 * One contract's future: GOLD, GOLDM, SILVER or SILVERM, each a market of its own (E29).
 * A mini is quoted like its metal (per 10 g, per kg) and trades as itself.
 */
const MetalCard = memo(function MetalCard({
  m,
  onTrade,
  spot,
  future,
  ratio,
  now,
}: {
  m: BullionMetalOut
  onTrade: ((t: TicketTarget) => void) | undefined
  spot: SpotRead | null
  future: SpotRead | null
  /** the gold/silver ratio, in the price row, on a tab's one card (E54) */
  ratio?: number | null | undefined
  now: number | undefined
}) {
  const world = now === undefined ? null : worldRead(m, now)
  const worldFuture = now === undefined ? null : worldRead(m, now, m.world_future)
  const [open, onToggle] = useDetails(m.metal)
  const wide = ratio !== undefined
  const yearPos = rangePos(m.ltp, m.range_high, m.range_low)
  const metal = m.metal.startsWith('SILVER') ? 'SILVER' : 'GOLD'
  return (
    <div className="flex flex-col gap-3" data-testid={`bullion-${m.metal}`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-base font-semibold">{m.metal}</span>
        <span className="truncate text-xs text-fg-muted">
          {m.trading_symbol} · exp {fmtDate(m.expiry)} · lot {m.lot_size}
          {m.point_value ? ` · ₹${String(m.point_value)} / point` : ''}
        </span>
      </div>
      <div className="flex items-end gap-4">
        <Price label={`LTP ${UNIT[metal] ?? '₹'}`} value={m.ltp} ts={m.updated_ts} />
        <span className={`pb-5 font-mono text-sm ${pnlColour(m.change)}`}>
          {m.change == null ? '—' : fmtSigned(m.change, 2)}
          {m.change_pct == null ? '' : ` (${fmtSigned(m.change_pct, 2)}%)`}
        </span>
        {wide ? (
          <span className="ml-auto flex items-end gap-6">
            <span className="pb-4">
              <Ratio ratio={ratio ?? null} />
            </span>
            {onTrade ? <TradeButtons contract={m.metal} onTrade={onTrade} /> : null}
          </span>
        ) : onTrade ? (
          <TradeButtons contract={m.metal} onTrade={onTrade} />
        ) : null}
      </div>
      {future ? (
        <WorldPrice
          testId={`future-${m.metal}`}
          title="The metal's most traded world future (Coinbase). The bias reads it instead of spot only when Config's world_price says future"
          label="Future"
          read={future}
        />
      ) : null}
      {spot ? (
        <WorldPrice
          testId={`spot-${m.metal}`}
          title="The metal's world spot price (cTrader): a vote in this metal's bias"
          label="Spot"
          read={spot}
        />
      ) : null}
      {worldFuture ? (
        <WorldLine
          testId={`world-future-${m.metal}`}
          contract={m.metal}
          unit={UNIT[metal] ?? '₹'}
          name="future"
          world={worldFuture}
        />
      ) : null}
      {world ? (
        <WorldLine
          testId={`world-${m.metal}`}
          contract={m.metal}
          unit={UNIT[metal] ?? '₹'}
          name="world"
          world={world}
        />
      ) : null}
      <DetailsToggle open={open} onToggle={onToggle} />
      {open ? <MetalDetails m={m} yearPos={yearPos} wide={wide} /> : null}
    </div>
  )
})

/** A world price of the metal in dollars, spot's or its future's, and how live it is. */
function WorldPrice({
  testId,
  title,
  label,
  read,
}: {
  testId: string
  title: string
  label: string
  read: SpotRead
}) {
  return (
    <div
      className={`text-xs ${isOld(read.live) ? 'text-fg-muted/60' : 'text-fg-muted'}`}
      data-testid={testId}
      title={title}
    >
      {label}: <span className="font-medium">{read.symbol}</span>{' '}
      <span className="font-mono text-fg">${fmtPrice(read.ltp)}</span>{' '}
      <span className={`font-mono ${pnlColour(read.changePct)}`}>
        {read.changePct == null ? '' : `${fmtSigned(read.changePct, 2)}%`}
      </span>{' '}
      {read.live ? `· ${STATE_WORD[read.live.state]}` : null}
    </div>
  )
}

/** The world price in rupees and how far MCX is from it (enhancement 98); "—" while either
 * price is old. */
function WorldLine({
  testId,
  contract,
  unit,
  name,
  world,
}: {
  testId: string
  contract: string
  unit: string
  /** what MCX is compared with: the spot price, or the future */
  name: 'world' | 'future'
  world: WorldRead
}) {
  return (
    <div
      className="text-xs text-fg-muted"
      data-testid={testId}
      title="The world price in MCX's unit, with the rupee and import duty (Config: import_duty_pct). No signal reads it."
    >
      {name === 'world' ? 'World' : 'World future'} in {unit}:{' '}
      <span className="font-mono text-fg">{world.rupees ?? '—'}</span> ({world.basis}) · {contract}{' '}
      vs {name} <span className="font-mono text-fg">{world.premium ?? '—'}</span>
    </div>
  )
}

/** Buy and Sell for a paper trade by hand in one contract, which is its own market. */
function TradeButtons({
  contract,
  onTrade,
}: {
  contract: string
  onTrade: (t: TicketTarget) => void
}) {
  return (
    <span className="ml-auto flex gap-1 pb-5 text-xs" role="group" aria-label="Paper trade">
      <button
        type="button"
        className="rounded border border-bull/60 px-2 py-0.5 font-medium text-bull hover:bg-bull/10"
        title={`Paper trade: buy the ${contract} future`}
        onClick={() => {
          onTrade({ index: contract, direction: 'BUY_FUT', strike: null })
        }}
      >
        Buy
      </button>
      <button
        type="button"
        className="rounded border border-bear/60 px-2 py-0.5 font-medium text-bear hover:bg-bear/10"
        title={`Paper trade: sell the ${contract} future`}
        onClick={() => {
          onTrade({ index: contract, direction: 'SELL_FUT', strike: null })
        }}
      >
        Sell
      </button>
    </span>
  )
}

/** One card's Details, open or closed: only the card clicked changes (E31). */
function useDetails(card: string): [boolean, () => void] {
  const [open, setOpen] = usePref(`${DETAILS_KEY}.${card}`, asOpen)
  const toggle = useCallback(() => {
    setOpen(!open)
  }, [open, setOpen])
  return [open, toggle]
}

/** the ▸ Details / ▾ Details button that folds a card's extra facts */
function DetailsToggle({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      className="flex items-center gap-1 self-start text-xs text-fg-muted hover:text-fg"
      aria-expanded={open}
      onClick={onToggle}
    >
      <span aria-hidden="true" className="inline-block w-3">
        {open ? '▾' : '▸'}
      </span>
      Details
    </button>
  )
}

/** The day, liquidity, contract-range and next-month figures, shown when opened. */
function MetalDetails({
  m,
  yearPos,
  wide,
}: {
  m: BullionMetalOut
  yearPos: number | null
  /** a tab's one card: the four groups in one row on a wide screen (E54) */
  wide: boolean
}) {
  return (
    <div
      className={`grid gap-x-6 gap-y-3 border-t border-border pt-3 text-xs sm:grid-cols-2 ${wide ? 'lg:grid-cols-4' : ''}`}
      data-testid={`bullion-details-${m.metal}`}
    >
      <Group title="Today">
        <Fact label="Open" value={fmtPrice(m.day_open)} />
        <Fact label="High" value={fmtPrice(m.day_high)} />
        <Fact label="Low" value={fmtPrice(m.day_low)} />
        <RangeBar pos={m.range_pos} label="Position in the day's range" />
        <Fact label="Prev close" value={fmtPrice(m.prev_close)} />
        <Fact label="ATP (VWAP)" value={fmtPrice(m.atp)} />
      </Group>
      <Group title="Liquidity">
        <Fact label="Volume" value={fmtCount(m.volume)} />
        <Fact label="Open interest" value={fmtOi(m.oi)} />
        <Fact label="Bid" value={withQty(m.bid, m.bid_qty)} />
        <Fact label="Ask" value={withQty(m.ask, m.ask_qty)} />
        <Fact label="Spread" value={m.spread == null ? '—' : m.spread.toFixed(2)} />
        <Fact
          label="Buy / sell qty"
          value={`${fmtCount(m.tbq)} / ${fmtCount(m.tsq)}`}
          sub={m.buy_sell_ratio == null ? '' : `${m.buy_sell_ratio.toFixed(2)}×`}
          cls={m.buy_sell_ratio == null ? '' : pnlColour(m.buy_sell_ratio - 1)}
        />
      </Group>
      <Group title="Contract, 1 year">
        <Fact label="High" value={fmtPrice(m.range_high)} sub={awayPct(m.ltp, m.range_high)} />
        <Fact label="Low" value={fmtPrice(m.range_low)} sub={awayPct(m.ltp, m.range_low)} />
        <RangeBar pos={yearPos} label="Position in the year's range" />
        <Fact label="Upper circuit" value={fmtPrice(m.upper_circuit)} />
        <Fact label="Lower circuit" value={fmtPrice(m.lower_circuit)} />
      </Group>
      <Group title="Next month">
        <Fact
          label={m.next_expiry ? `Exp ${fmtDate(m.next_expiry)}` : 'Contract'}
          value={fmtPrice(m.next_ltp)}
        />
        <Fact
          label="Spread over near"
          value={m.calendar_spread == null ? '—' : fmtSigned(m.calendar_spread, 2)}
          sub={m.calendar_spread_pct == null ? '' : `${fmtSigned(m.calendar_spread_pct, 2)}%`}
        />
      </Group>
    </div>
  )
}
