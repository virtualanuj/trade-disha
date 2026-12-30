import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { fmtPrice, fmtSigned } from '../../../../core/lib/format'
import { marketNow } from '../../../../core/lib/marketClock'
import { usePref } from '../../../../core/lib/usePref'
import { addShare, removeShare, unwatchShare, watchShare } from '../../api'
import { openSymbol, useSharesStore } from '../../store'
import type { ShareFoundOut, ShareOut, SharesOut, WatchlistOut } from '../../types'
import { useShareSearch } from '../../useShareSearch'
import {
  asShown,
  asSort,
  change,
  circuitAt,
  matching,
  rankOf,
  rankText,
  sessionGone,
  shownShares,
  SORTS,
  sortShares,
  type ShareSort,
} from '../../views'
import { Watchlists } from '../Watchlists/Watchlists'

/** a ranked list is put in order again this often: rows that jumped with every tick could not
 * be read, or clicked */
export const REORDER_MS = 5_000

/** the market's time, taken again every `ms` while `on`: what is worked out from it is worked
 * out again then, and not between */
function usePass(ms: number, on: boolean): number {
  const [at, setAt] = useState(() => marketNow())
  useEffect(() => {
    if (!on) return
    const timer = setInterval(() => {
      setAt(marketNow())
    }, ms)
    return () => {
      clearInterval(timer)
    }
  }, [ms, on])
  return at
}

const asFlipped = (v: unknown): boolean => v === true
const NO_LISTS: WatchlistOut[] = []

const HEADING =
  'sticky top-0 bg-bg-elev px-3 py-1 text-[10px] uppercase tracking-wide text-fg-muted'
const CHOICE =
  'min-w-0 rounded border border-border bg-bg px-1 py-0.5 text-fg focus:border-accent focus:outline-none'

/**
 * The list of shares and the search: it narrows the list and finds any other share on NSE, to
 * add. What is shown is the trader's choice (spec §27.8): every share, the F&O stocks, or one
 * watchlist. A click opens a share on the page. The prices are read by each row for itself, so
 * the list is worked out again only when it changes, not once a second with the prices. Ranked
 * (spec §27.6), its order is taken from the prices as they stand every few seconds, not at
 * every tick.
 */
export const ShareList = memo(function ShareList() {
  const shares = useSharesStore((s) => s.shares)
  const lists = useSharesStore((s) => s.lists)
  const reason = useSharesStore((s) => s.reason)
  const opened = useSharesStore(openSymbol)
  const open = useSharesStore((s) => s.open)
  const applyList = useSharesStore((s) => s.applyList)
  const session = useSharesStore((s) => s.session)
  const [by, setBy] = usePref('tradedisha.shareSort', asSort)
  const [flipped, setFlipped] = usePref('tradedisha.shareSortFlipped', asFlipped)
  const [shown, setShown] = usePref('tradedisha.shareShown', asShown)
  const [managing, setManaging] = useState(false)
  const pass = usePass(REORDER_MS, by !== 'list')
  const [typed, setTyped] = useState('')
  const [refused, setRefused] = useState<string | null>(null)
  const found = useShareSearch(typed)
  /** the shares whose change the server has not answered yet: their buttons wait, and a
   * second click meanwhile asks nothing (the ref is read at once, the state disables) */
  const asked = useRef(new Set<string>())
  const [busy, setBusy] = useState<ReadonlySet<string>>(() => new Set())

  /** the server's new list, or why it would not change it */
  const change = useCallback(
    (symbol: string, ask: () => Promise<SharesOut>, then?: () => void) => {
      if (asked.current.has(symbol)) return
      asked.current.add(symbol)
      setBusy(new Set(asked.current))
      setRefused(null)
      ask()
        .then((list) => {
          applyList(list)
          then?.()
        })
        .catch((e: unknown) => {
          setRefused(e instanceof Error ? e.message : 'the list could not be changed')
        })
        .finally(() => {
          asked.current.delete(symbol)
          setBusy(new Set(asked.current))
        })
    },
    [applyList],
  )

  const view = useMemo(() => shownShares(shares, lists, shown), [shares, lists, shown])
  const list = view.list
  const listId = list?.id
  /** onto the watchlist shown, or with none shown the trader's first, made if there is none */
  const add = (symbol: string) => {
    change(
      symbol,
      () => (listId === undefined ? addShare(symbol) : watchShare(listId, symbol)),
      () => {
        open(symbol)
        setTyped('')
      },
    )
  }
  /** off the watchlist shown, or with none shown off every one */
  const remove = useCallback(
    (symbol: string) => {
      change(symbol, () =>
        listId === undefined ? removeShare(symbol) : unwatchShare(listId, symbol),
      )
    },
    [change, listId],
  )
  const addTo = useCallback(
    (symbol: string, id: number) => {
      change(symbol, () => watchShare(id, symbol))
    },
    [change],
  )

  const { ordered, gone } = useMemo(() => {
    const part = sessionGone(pass, session) // the order is taken again at each pass
    return {
      ordered: sortShares(view.shares, useSharesStore.getState().live, by, part, flipped),
      gone: part,
    }
  }, [view, session, by, flipped, pass])
  // a row is drawn again with the part of the session gone only where its figure depends on it
  const rowGone = by === 'volume' ? gone : by === 'gap' && gone !== null ? 1 : null
  const rows = matching(ordered, typed)
  // what the search found that is not shown: on a watchlist, any share not on it yet
  const others = found.shares.filter((f) =>
    list ? !list.symbols.includes(f.symbol) : !shares.some((s) => s.symbol === f.symbol),
  )
  const heading = list ? list.name : shown === 'fno' ? 'F&O stocks' : 'All shares'

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="share-list">
      {/* a column that gives way only in its watchlists box, which then scrolls */}
      <div className="flex min-h-0 flex-col px-3 py-2">
        <input
          type="search"
          aria-label="Search shares"
          placeholder="Find a share on NSE by symbol or company"
          className="w-full rounded border border-border bg-bg px-2 py-1 text-xs text-fg focus:border-accent focus:outline-none"
          value={typed}
          onChange={(e) => {
            setTyped(e.target.value)
            setRefused(null)
          }}
        />
        {refused ? (
          <p role="alert" className="pt-1 text-xs text-bear">
            {refused}
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-1 pt-2 text-xs text-fg-muted">
          <label htmlFor="share-shown">Show</label>
          <select
            id="share-shown"
            className={`${CHOICE} max-w-40`}
            value={list ? String(list.id) : shown === 'fno' ? 'fno' : 'all'}
            onChange={(e) => {
              const v = e.target.value
              setShown(v === 'all' || v === 'fno' ? v : Number(v))
            }}
          >
            <option value="all">All shares</option>
            <option value="fno">F&amp;O stocks</option>
            {lists.length > 0 ? (
              <optgroup label="Watchlists">
                {lists.map((w) => (
                  <option key={w.id} value={String(w.id)}>
                    {w.name}
                  </option>
                ))}
              </optgroup>
            ) : null}
          </select>
          <button
            type="button"
            aria-pressed={managing}
            title="Make, rename, order and delete watchlists"
            className="rounded border border-border px-1.5 py-0.5 hover:border-accent hover:text-fg"
            onClick={() => {
              setManaging(!managing)
            }}
          >
            Lists
          </button>
          <label htmlFor="share-sort" className="pl-2">
            Sort by
          </label>
          <select
            id="share-sort"
            className={CHOICE}
            title={SORTS.find((s) => s.id === by)?.title}
            value={by}
            onChange={(e) => {
              setBy(asSort(e.target.value))
            }}
          >
            {SORTS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            aria-pressed={flipped}
            aria-label="Turn the order round"
            title="Turn the order round"
            className="rounded border border-border px-1.5 py-0.5 hover:border-accent hover:text-fg"
            onClick={() => {
              setFlipped(!flipped)
            }}
          >
            {flipped ? '↑' : '↓'}
          </button>
        </div>
        {managing ? (
          // scrolls by itself: many watchlists, or one open with what the search found, would
          // run past the end of a short panel
          <div className="mt-2 max-h-72 min-h-0 overflow-auto rounded border border-border p-2">
            <Watchlists />
          </div>
        ) : null}
      </div>
      <div className="min-h-0 flex-1 overflow-auto pb-2">
        {rows.length > 0 ? (
          <section aria-label={heading}>
            <h3 className={HEADING}>{heading}</h3>
            <ul>
              {rows.map((s) => (
                <Row
                  key={s.symbol}
                  share={s}
                  opened={s.symbol === opened}
                  busy={busy.has(s.symbol)}
                  by={by}
                  gone={rowGone}
                  removable={list !== null || s.added}
                  from={list?.name ?? null}
                  lists={s.symbol === opened ? lists : NO_LISTS}
                  onOpen={open}
                  onRemove={remove}
                  onAddTo={addTo}
                />
              ))}
            </ul>
          </section>
        ) : null}
        {others.length > 0 ? (
          <section aria-label="Other shares on NSE">
            <h3 className={HEADING}>{list ? `Not on ${list.name}` : 'Not on your list'}</h3>
            <ul>
              {others.map((f) => (
                <Other
                  key={f.symbol}
                  found={f}
                  busy={busy.has(f.symbol)}
                  onto={list?.name ?? null}
                  onAdd={add}
                />
              ))}
            </ul>
          </section>
        ) : null}
        {found.failed ? (
          <p className="px-3 py-2 text-xs text-warn">The search did not answer. Try again.</p>
        ) : null}
        {shares.length === 0 ? (
          <p className="px-3 py-2 text-xs text-fg-muted">No shares: {reason ?? 'none yet'}</p>
        ) : list?.symbols.length === 0 && others.length === 0 ? (
          <p className="px-3 py-2 text-xs text-fg-muted">
            Nothing on {list.name} yet. Find a share above to add it.
          </p>
        ) : rows.length === 0 && others.length === 0 && found.q !== '' && !found.failed ? (
          <p className="px-3 py-2 text-xs text-fg-muted">
            No share on NSE matches “{typed.trim()}”
          </p>
        ) : null}
      </div>
    </div>
  )
})

/** One listed share: a click opens it. It reads its own price, so it is drawn again only when
 * that moves. `busy`: a change to it is on its way. */
const Row = memo(function Row({
  share,
  opened,
  busy,
  by,
  gone,
  removable,
  from,
  lists,
  onOpen,
  onRemove,
  onAddTo,
}: {
  share: ShareOut
  opened: boolean
  busy: boolean
  /** what the list is ranked by: its figure is shown where the row does not show it already */
  by: ShareSort
  /** the part of the session gone, for the figures that depend on it */
  gone: number | null
  /** it has a cross: it is on the watchlist shown, or the trader added it */
  removable: boolean
  /** the watchlist shown, which the cross takes it off; null: off every one */
  from: string | null
  /** the watchlists it can be put on from here: the open share's row alone is given them */
  lists: WatchlistOut[]
  onOpen: (symbol: string) => void
  onRemove: (symbol: string) => void
  onAddTo: (symbol: string, list: number) => void
}) {
  const live = useSharesStore((s) => s.live[share.symbol]) ?? share.live
  const move = change(live)
  const colour =
    move === null || move.points === 0
      ? 'text-fg-muted'
      : move.points > 0
        ? 'text-bull'
        : 'text-bear'
  const circuit = circuitAt(live)
  const others = lists.filter((w) => !w.symbols.includes(share.symbol))
  const off = from ?? 'the list'
  return (
    <li
      className={`group flex items-center text-xs ${opened ? 'bg-accent/10' : 'hover:bg-bg-row'}`}
    >
      <button
        type="button"
        aria-current={opened ? 'true' : undefined}
        className="flex min-w-0 flex-1 items-baseline gap-2 py-1 pl-3 text-left"
        title={share.name}
        onClick={() => {
          onOpen(share.symbol)
        }}
      >
        <span className="min-w-0 flex-1 truncate font-medium">{share.symbol}</span>
        {circuit ? (
          <span
            className={`text-[10px] ${circuit === 'upper' ? 'text-bull' : 'text-bear'}`}
            title={`At its ${circuit} circuit limit`}
          >
            {circuit === 'upper' ? 'UC' : 'LC'}
          </span>
        ) : null}
        <span className="w-20 text-right font-mono tabular-nums">{fmtPrice(live.ltp)}</span>
        <span className={`w-16 text-right font-mono tabular-nums ${colour}`}>
          {move === null ? '—' : `${fmtSigned(move.pct, 2)}%`}
        </span>
        {by === 'list' || by === 'change' ? null : (
          <span
            className="w-14 text-right font-mono tabular-nums text-fg-muted"
            title={SORTS.find((s) => s.id === by)?.title}
          >
            {rankText(by, rankOf(by, share, live, gone))}
          </span>
        )}
      </button>
      {others.length > 0 ? (
        <select
          aria-label={`Put ${share.symbol} on a watchlist`}
          title={`Put ${share.symbol} on a watchlist`}
          className="w-9 shrink-0 rounded border border-border bg-bg text-fg-muted hover:border-accent hover:text-fg disabled:opacity-40"
          disabled={busy}
          value=""
          onChange={(e) => {
            if (e.target.value !== '') onAddTo(share.symbol, Number(e.target.value))
          }}
        >
          <option value="">+</option>
          {others.map((w) => (
            <option key={w.id} value={String(w.id)}>
              {w.name}
            </option>
          ))}
        </select>
      ) : null}
      <span className="w-7 shrink-0 text-center">
        {removable ? (
          <button
            type="button"
            aria-label={`Take ${share.symbol} off ${off}`}
            title={
              from === null
                ? `Take ${share.symbol} off every watchlist; its recorded days stay`
                : `Take ${share.symbol} off ${from}`
            }
            className="rounded px-1 text-fg-muted opacity-0 group-hover:opacity-100 hover:text-bear focus:opacity-100 disabled:opacity-40"
            disabled={busy}
            onClick={() => {
              onRemove(share.symbol)
            }}
          >
            ×
          </button>
        ) : null}
      </span>
    </li>
  )
})

/** A share the search found that is not shown: not on the list, or not on the watchlist. */
function Other({
  found,
  busy,
  onto,
  onAdd,
}: {
  found: ShareFoundOut
  /** it is being added */
  busy: boolean
  /** the watchlist it would go on; null: the trader's first */
  onto: string | null
  onAdd: (symbol: string) => void
}) {
  return (
    <li className="flex items-center gap-2 px-3 py-1 text-xs hover:bg-bg-row">
      <span className="font-medium">{found.symbol}</span>
      <span className="min-w-0 flex-1 truncate text-fg-muted" title={found.name}>
        {found.name}
      </span>
      <button
        type="button"
        aria-label={`Add ${found.symbol}`}
        title={
          onto === null
            ? `Put ${found.symbol} on your first watchlist: its prices stream and are recorded`
            : `Put ${found.symbol} on ${onto}`
        }
        className="shrink-0 rounded border border-border px-2 py-0.5 text-fg-muted hover:border-accent hover:text-fg disabled:opacity-40"
        disabled={busy}
        onClick={() => {
          onAdd(found.symbol)
        }}
      >
        Add
      </button>
    </li>
  )
}
