import { useMemo } from 'react'

import { ChartSide } from '../../../../core/components/ChartSide/ChartSide'
import { PanelFrame } from '../../../../core/components/PanelFrame/PanelFrame'
import { PriceChart } from '../../../../core/components/PriceChart/PriceChart'
import { TabTickers } from '../../../../core/components/TabTickers/TabTickers'
import { fmtPrice, fmtSigned } from '../../../../core/lib/format'
import { priceLive } from '../../../../core/lib/liveness'
import { useMarketNow } from '../../../../core/lib/marketClock'
import { useTrading } from '../../../../core/lib/modules'
import type { ChartPanelProps, FocusProps } from '../../../../core/lib/modules'
import { usePref } from '../../../../core/lib/usePref'
import { useMarketStore } from '../../../../core/state/store'
import { useShareFeed } from '../../shareFeed'
import { SHARE_LIMITS, sharesShut } from '../../status'
import { openSymbol, useSharesStore } from '../../store'
import type { ShareLiveOut, ShareOut } from '../../types'
import { useShareDays } from '../../useShareDays'
import { change, withToday } from '../../views'
import { ShareDepth } from '../ShareDepth/ShareDepth'
import { ShareList } from '../ShareList/ShareList'
import { ShareView } from '../ShareView/ShareView'

/*
 * The shares module's live pieces (`modules/shares/module.ts`): what the Shares tab shows,
 * each reading the shares' store itself so a frame re-renders only the piece that shows it.
 */

const EMPTY: never[] = []
const DAY_MS = 86_400_000
const BARS_KEY = 'tradedisha.shareBars'

type Bars = '1m' | '1d'
const asBars = (v: unknown): Bars => (v === '1d' ? '1d' : '1m')
const BARS_TEXT: Record<Bars, { label: string; title: string }> = {
  '1m': { label: '1 min', title: 'Today, a minute a bar' },
  '1d': { label: 'Day', title: 'A year, a day a bar' },
}

/** the open share with its price as it stands; null with no list */
function useOpenShare(): { share: ShareOut; live: ShareLiveOut } | null {
  const symbol = useSharesStore(openSymbol)
  const share = useSharesStore((s) => s.shares.find((x) => x.symbol === symbol))
  const live = useSharesStore((s) => (symbol === null ? undefined : s.live[symbol]))
  return share ? { share, live: live ?? share.live } : null
}

/** "RELIANCE 1,300.00 +1.00%", for a minimised panel */
function summary(live: ShareLiveOut | undefined): string {
  if (!live) return 'no shares'
  const move = change(live)
  const pct = move === null ? '' : ` ${fmtSigned(move.pct, 2)}%`
  return `${live.symbol} ${fmtPrice(live.ltp)}${pct}`
}

/** The open share's price, day and circuit limits, and in an app with trades the buttons that
 * buy and sell it. */
export function SharesTilesPanel({ frame }: FocusProps) {
  const open = useOpenShare()
  const detail = useSharesStore((s) => s.detail)
  const unavailable = useSharesStore((s) => s.unavailable)
  const trading = useTrading()
  return (
    <PanelFrame {...frame} title="Share" summary={summary(open?.live)}>
      {open ? (
        <div className="flex flex-col gap-3">
          <ShareView {...open} detail={detail} unavailable={unavailable} />
          {trading ? <trading.ShareActions symbol={open.share.symbol} ltp={open.live.ltp} /> : null}
        </div>
      ) : (
        <p className="text-fg-muted">No shares yet</p>
      )}
    </PanelFrame>
  )
}

/**
 * The open share's chart: today a minute a bar with its net volume, or a year of days with
 * today as the last. The choice is the shares' own, remembered in this browser; there are
 * no indicator lines and no bias, as shares have no signals.
 */
export function SharesChartPanel({ frame, theme, height }: ChartPanelProps) {
  const symbol = useSharesStore(openSymbol)
  const minutes = useSharesStore((s) => s.minutes)
  const detail = useSharesStore((s) => s.detail)
  const [bars, setBars] = usePref(BARS_KEY, asBars)
  const daily = bars === '1d'
  const { days, failed } = useShareDays(symbol, daily)
  const candles = useMemo(
    () => (daily ? withToday(days ?? EMPTY, days === null ? null : detail) : minutes),
    [daily, days, detail, minutes],
  )
  const side = <BarsChoice value={bars} onChange={setBars} />
  const name = symbol ?? 'no share'
  return (
    <PanelFrame
      {...frame}
      title="Price chart"
      summary={`${name} · ${BARS_TEXT[bars].label}`}
      keepMounted
      bodyClassName=""
    >
      {daily && days === null ? (
        <div className="flex w-full" style={{ height }}>
          <ChartSide side={side} />
          <div
            className="flex flex-1 items-center justify-center text-fg-muted"
            role={failed ? 'alert' : undefined}
          >
            {failed ? `Could not load the days of ${name}` : 'Loading…'}
          </div>
        </div>
      ) : (
        <PriceChart
          key={bars}
          candles={candles}
          overlays={EMPTY}
          {...(daily ? {} : { netVolume: minutes })}
          dataKey={`share-${name}-${bars}`}
          theme={theme}
          height={height}
          barMs={daily ? DAY_MS : 60_000}
          barText={daily ? 'daily' : '1-minute'}
          legend={false}
          side={side}
        />
      )}
    </PanelFrame>
  )
}

function BarsChoice({ value, onChange }: { value: Bars; onChange: (next: Bars) => void }) {
  return (
    <div
      role="radiogroup"
      aria-label="Chart bars"
      className="grid grid-cols-2 overflow-hidden rounded border border-border text-[11px]"
    >
      {(['1m', '1d'] as const).map((b) => (
        <button
          key={b}
          type="button"
          role="radio"
          aria-checked={b === value}
          title={BARS_TEXT[b].title}
          className={`px-1 py-0.5 ${b === value ? 'bg-accent/20 text-fg' : 'text-fg-muted hover:text-fg'}`}
          onClick={() => {
            onChange(b)
          }}
        >
          {BARS_TEXT[b].label}
        </button>
      ))}
    </div>
  )
}

/** The right column: the open share's buyers and sellers, then the list and the search. */
export function SharesListPanel({ frame }: FocusProps) {
  const open = useOpenShare()
  return (
    <PanelFrame {...frame} title="Shares" summary={summary(open?.live)} fill bodyClassName="">
      <div className="flex h-full min-h-0 flex-col">
        <div className="shrink-0 border-b border-border/60">
          <LiveDepth />
        </div>
        <ShareList />
      </div>
    </PanelFrame>
  )
}

/** The open share's buyers and sellers, read here so that their every move draws this alone. */
function LiveDepth() {
  const detail = useSharesStore((s) => s.detail)
  return <ShareDepth detail={detail} />
}

/**
 * The open share's ticker in the top bar. It is on the page for as long as the Shares tab
 * is open, minimised panels or not, so the open share's socket is its.
 */
export function SharesTickers() {
  const symbol = useSharesStore(openSymbol)
  useShareFeed(symbol)
  const open = useOpenShare()
  const detail = useSharesStore((s) => s.detail)
  const shut = useMarketStore((s) => sharesShut(s.health))
  const now = useMarketNow(1_000)
  if (!open) return null
  const { share, live } = open
  return (
    <TabTickers
      now={now}
      tickers={[
        {
          name: share.symbol,
          source: `${share.name}, NSE`,
          ltp: live.ltp,
          changePct: change(live)?.pct ?? null,
          dayHigh: detail?.day_high ?? null,
          dayLow: detail?.day_low ?? null,
          ago5m: null, // no fast-move chip for a share, so its family is never read
          family: 'index',
          live: priceLive(live.ts, now, SHARE_LIMITS, shut),
        },
      ]}
    />
  )
}
