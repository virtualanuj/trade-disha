import { memo, useCallback, useState } from 'react'

import { fmtPrice, fmtSigned } from '../../../../core/lib/format'
import { addShare, removeShare } from '../../api'
import { openSymbol, useSharesStore } from '../../store'
import type { ShareFoundOut, ShareLiveOut, ShareOut, SharesOut } from '../../types'
import { useShareSearch } from '../../useShareSearch'
import { change, circuitAt, matching } from '../../views'

const HEADING =
  'sticky top-0 bg-bg-elev px-3 py-1 text-[10px] uppercase tracking-wide text-fg-muted'

/**
 * The list of shares, those added by hand first, and the search: it narrows the list and
 * finds any other share on NSE, to add. A click opens a share on the page.
 */
export function ShareList() {
  const shares = useSharesStore((s) => s.shares)
  const reason = useSharesStore((s) => s.reason)
  const live = useSharesStore((s) => s.live)
  const opened = useSharesStore(openSymbol)
  const open = useSharesStore((s) => s.open)
  const applyList = useSharesStore((s) => s.applyList)
  const [typed, setTyped] = useState('')
  const [refused, setRefused] = useState<string | null>(null)
  const found = useShareSearch(typed)

  /** the server's new list, or why it would not change it */
  const change = useCallback(
    (asked: Promise<SharesOut>, then?: () => void) => {
      setRefused(null)
      asked
        .then((list) => {
          applyList(list)
          then?.()
        })
        .catch((e: unknown) => {
          setRefused(e instanceof Error ? e.message : 'the list could not be changed')
        })
    },
    [applyList],
  )
  const add = (symbol: string) => {
    change(addShare(symbol), () => {
      open(symbol)
      setTyped('')
    })
  }
  const remove = useCallback(
    (symbol: string) => {
      change(removeShare(symbol))
    },
    [change],
  )

  const shown = matching(shares, typed)
  const mine = shown.filter((s) => s.added)
  const fno = shown.filter((s) => !s.added)
  const others = found.shares.filter((f) => !shares.some((s) => s.symbol === f.symbol))
  const rows = (list: ShareOut[]) =>
    list.map((s) => (
      <Row
        key={s.symbol}
        share={s}
        live={live[s.symbol] ?? s.live}
        opened={s.symbol === opened}
        onOpen={open}
        onRemove={remove}
      />
    ))

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="share-list">
      <div className="shrink-0 px-3 py-2">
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
      </div>
      <div className="min-h-0 flex-1 overflow-auto pb-2">
        {mine.length > 0 ? (
          <section aria-label="Added by you">
            <h3 className={HEADING}>Added by you</h3>
            <ul>{rows(mine)}</ul>
          </section>
        ) : null}
        {fno.length > 0 ? (
          <section aria-label="F&O stocks">
            <h3 className={HEADING}>F&amp;O stocks</h3>
            <ul>{rows(fno)}</ul>
          </section>
        ) : null}
        {others.length > 0 ? (
          <section aria-label="Other shares on NSE">
            <h3 className={HEADING}>Not on your list</h3>
            <ul>
              {others.map((f) => (
                <Other key={f.symbol} found={f} onAdd={add} />
              ))}
            </ul>
          </section>
        ) : null}
        {found.failed ? (
          <p className="px-3 py-2 text-xs text-warn">The search did not answer. Try again.</p>
        ) : null}
        {shares.length === 0 ? (
          <p className="px-3 py-2 text-xs text-fg-muted">No shares: {reason ?? 'none yet'}</p>
        ) : shown.length === 0 && others.length === 0 && found.q !== '' && !found.failed ? (
          <p className="px-3 py-2 text-xs text-fg-muted">
            No share on NSE matches “{typed.trim()}”
          </p>
        ) : null}
      </div>
    </div>
  )
}

/** One listed share: a click opens it. Drawn again only when its own price moves. */
const Row = memo(function Row({
  share,
  live,
  opened,
  onOpen,
  onRemove,
}: {
  share: ShareOut
  live: ShareLiveOut
  opened: boolean
  onOpen: (symbol: string) => void
  onRemove: (symbol: string) => void
}) {
  const move = change(live)
  const colour =
    move === null || move.points === 0
      ? 'text-fg-muted'
      : move.points > 0
        ? 'text-bull'
        : 'text-bear'
  const circuit = circuitAt(live)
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
      </button>
      <span className="w-7 shrink-0 text-center">
        {share.added ? (
          <button
            type="button"
            aria-label={`Take ${share.symbol} off the list`}
            title={`Take ${share.symbol} off the list; its recorded days stay`}
            className="rounded px-1 text-fg-muted opacity-0 group-hover:opacity-100 hover:text-bear focus:opacity-100"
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

/** A share the search found that is not on the list. */
function Other({ found, onAdd }: { found: ShareFoundOut; onAdd: (symbol: string) => void }) {
  return (
    <li className="flex items-center gap-2 px-3 py-1 text-xs hover:bg-bg-row">
      <span className="font-medium">{found.symbol}</span>
      <span className="min-w-0 flex-1 truncate text-fg-muted" title={found.name}>
        {found.name}
      </span>
      <button
        type="button"
        aria-label={`Add ${found.symbol}`}
        title={`Put ${found.symbol} on your list: its prices stream and are recorded`}
        className="shrink-0 rounded border border-border px-2 py-0.5 text-fg-muted hover:border-accent hover:text-fg"
        onClick={() => {
          onAdd(found.symbol)
        }}
      >
        Add
      </button>
    </li>
  )
}
