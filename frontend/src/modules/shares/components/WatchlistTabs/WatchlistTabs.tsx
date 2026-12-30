import { memo, useState } from 'react'

import { DrawerTabs } from '../../../../core/components/Drawer/Drawer'
import { fmtCount, fmtPrice, fmtSigned } from '../../../../core/lib/format'
import { useTrading } from '../../../../core/lib/modules'
import { usePref } from '../../../../core/lib/usePref'
import { unwatchShare, watchShare } from '../../api'
import { useSharesStore } from '../../store'
import type { ShareOut, SharesOut, WatchlistOut } from '../../types'
import { change, circuitAt } from '../../views'
import { SharePicker } from '../SharePicker/SharePicker'
import { Watchlists } from '../Watchlists/Watchlists'

/** the tab on which the watchlists themselves are made, renamed, ordered and deleted */
const MANAGE = 'manage'
const TAB_KEY = 'tradedisha.watchlistTab'
const asTab = (v: unknown): string => (typeof v === 'string' ? v : '')

const NUM = 'px-2 text-right font-mono tabular-nums'

/**
 * The watchlists pane (spec §27.8): a tab for each watchlist, and one to manage them. A
 * watchlist's tab shows its shares in its order, each with its price and the day's figures as
 * they move, Buy and Sell where the app trades shares (each opens the ticket), and a cross that
 * takes it off; a field over them finds a share to add. A share's name opens it on its own tab.
 */
export function WatchlistTabs({ onOpen }: { onOpen: (symbol: string) => void }) {
  const lists = useSharesStore((s) => s.lists)
  const shares = useSharesStore((s) => s.shares)
  const applyList = useSharesStore((s) => s.applyList)
  const [chosen, setChosen] = usePref(TAB_KEY, asTab)
  const [busy, setBusy] = useState(false)
  const [refused, setRefused] = useState<string | null>(null)

  // the tab remembered, while its watchlist is there; else the first; with none, managing
  const list = lists.find((w) => String(w.id) === chosen) ?? (chosen === MANAGE ? null : lists[0])
  const active = list ? String(list.id) : MANAGE

  /** a change on its way: the buttons wait for it */
  const send = (ask: () => Promise<SharesOut>) => {
    if (busy) return
    setBusy(true)
    setRefused(null)
    ask()
      .then(applyList)
      .catch((e: unknown) => {
        setRefused(e instanceof Error ? e.message : 'the watchlist could not be changed')
      })
      .finally(() => {
        setBusy(false)
      })
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="watchlist-tabs">
      <DrawerTabs
        tabs={[...lists.map((w) => ({ id: String(w.id), label: w.name })), MANAGE_TAB]}
        active={active}
        onSelect={(id) => {
          setRefused(null)
          setChosen(id)
        }}
      />
      <div className="min-h-0 flex-1 overflow-auto p-4 text-xs" role="tabpanel">
        {list ? (
          <One
            key={list.id}
            list={list}
            shares={shares}
            busy={busy}
            refused={refused}
            onOpen={onOpen}
            onWatch={(symbol) => {
              send(() => watchShare(list.id, symbol))
            }}
            onUnwatch={(symbol) => {
              send(() => unwatchShare(list.id, symbol))
            }}
          />
        ) : (
          <div className="max-w-xl">
            <Watchlists
              onMade={(id) => {
                setChosen(String(id))
              }}
            />
          </div>
        )}
      </div>
    </div>
  )
}

const MANAGE_TAB = { id: MANAGE, label: 'Manage lists' }

/** One watchlist's tab: the field that adds a share, and its shares as a table. */
function One({
  list,
  shares,
  busy,
  refused,
  onOpen,
  onWatch,
  onUnwatch,
}: {
  list: WatchlistOut
  shares: ShareOut[]
  busy: boolean
  refused: string | null
  onOpen: (symbol: string) => void
  onWatch: (symbol: string) => void
  onUnwatch: (symbol: string) => void
}) {
  const bySymbol = new Map(shares.map((s) => [s.symbol, s]))
  return (
    <div className="flex flex-col gap-3">
      <div className="max-w-md">
        <SharePicker
          label={`Add a share to ${list.name}`}
          has={list.symbols}
          busy={busy}
          onPick={onWatch}
        />
      </div>
      {refused ? (
        <p role="alert" className="text-bear">
          {refused}
        </p>
      ) : null}
      {list.symbols.length === 0 ? (
        <p className="text-fg-muted">
          Nothing on {list.name} yet. Type a symbol or a company above to add a share.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full whitespace-nowrap" aria-label={`Shares on ${list.name}`}>
            <thead className="text-fg-muted">
              <tr className="h-6">
                <th className="text-left font-normal">Share</th>
                <th className={`${NUM} font-sans font-normal`}>Price</th>
                <th className={`${NUM} font-sans font-normal`}>Change</th>
                <th className={`${NUM} font-sans font-normal`}>Open</th>
                <th className={`${NUM} font-sans font-normal`}>High</th>
                <th className={`${NUM} font-sans font-normal`}>Low</th>
                <th className={`${NUM} font-sans font-normal`}>Prev close</th>
                <th className={`${NUM} font-sans font-normal`}>Volume</th>
                <th className={`${NUM} font-sans font-normal`} title="Before today">
                  52-week low – high
                </th>
                <th aria-label="Trade" />
                <th aria-label="Take off" />
              </tr>
            </thead>
            <tbody>
              {list.symbols.map((symbol) => (
                <Row
                  key={symbol}
                  symbol={symbol}
                  share={bySymbol.get(symbol) ?? null}
                  from={list.name}
                  busy={busy}
                  onOpen={onOpen}
                  onUnwatch={onUnwatch}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/** One share of a watchlist. It reads its own price, so a tick draws this row alone. A share
 * the list no longer has (off NSE, or past what the list holds) shows by its symbol only. */
const Row = memo(function Row({
  symbol,
  share,
  from,
  busy,
  onOpen,
  onUnwatch,
}: {
  symbol: string
  share: ShareOut | null
  from: string
  busy: boolean
  onOpen: (symbol: string) => void
  onUnwatch: (symbol: string) => void
}) {
  const trading = useTrading()
  const moved = useSharesStore((s) => s.live[symbol])
  const live = moved ?? share?.live ?? null
  const move = live ? change(live) : null
  const colour =
    move === null || move.points === 0
      ? 'text-fg-muted'
      : move.points > 0
        ? 'text-bull'
        : 'text-bear'
  const circuit = live ? circuitAt(live) : null
  return (
    <tr className="h-8 border-t border-border/60 hover:bg-bg-row">
      <td className="max-w-64 pr-2">
        {share ? (
          <button
            type="button"
            className="flex max-w-full items-baseline gap-2 text-left hover:text-accent"
            title={`Open ${symbol} on the Equity tab`}
            onClick={() => {
              onOpen(symbol)
            }}
          >
            <span className="font-medium">{symbol}</span>
            <span className="min-w-0 truncate text-fg-muted">{share.name}</span>
            {circuit ? (
              <span
                className={`text-[10px] ${circuit === 'upper' ? 'text-bull' : 'text-bear'}`}
                title={`At its ${circuit} circuit limit`}
              >
                {circuit === 'upper' ? 'UC' : 'LC'}
              </span>
            ) : null}
          </button>
        ) : (
          <span title="Not on the list now: no price is streamed for it">
            <span className="font-medium">{symbol}</span>{' '}
            <span className="text-fg-muted">no price</span>
          </span>
        )}
      </td>
      <td className={NUM}>{fmtPrice(live?.ltp)}</td>
      <td className={`${NUM} ${colour}`}>
        {move === null ? '—' : `${fmtSigned(move.points, 2)} (${fmtSigned(move.pct, 2)}%)`}
      </td>
      <td className={NUM}>{fmtPrice(live?.day_open)}</td>
      <td className={NUM}>{fmtPrice(live?.day_high)}</td>
      <td className={NUM}>{fmtPrice(live?.day_low)}</td>
      <td className={NUM}>{fmtPrice(live?.prev_close)}</td>
      <td className={NUM}>{live?.volume == null ? '—' : fmtCount(live.volume)}</td>
      <td className={`${NUM} text-fg-muted`}>
        {share?.year ? `${fmtPrice(share.year.low)} – ${fmtPrice(share.year.high)}` : '—'}
      </td>
      <td className="px-2 text-right">
        {trading && share ? (
          <trading.ShareActions symbol={symbol} ltp={live?.ltp ?? null} compact />
        ) : null}
      </td>
      <td className="w-7 text-center">
        <button
          type="button"
          aria-label={`Take ${symbol} off ${from}`}
          title={`Take ${symbol} off ${from}`}
          className="rounded px-1 text-fg-muted hover:text-bear disabled:opacity-40"
          disabled={busy}
          onClick={() => {
            onUnwatch(symbol)
          }}
        >
          ✕
        </button>
      </td>
    </tr>
  )
})
