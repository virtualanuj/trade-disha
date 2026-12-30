import { useState } from 'react'

import {
  deleteWatchlist,
  moveWatchlist,
  newWatchlist,
  renameWatchlist,
  unwatchShare,
  watchShare,
} from '../../api'
import { useSharesStore } from '../../store'
import type { SharesOut, WatchlistOut } from '../../types'
import { SharePicker } from '../SharePicker/SharePicker'

const FIELD =
  'min-w-0 flex-1 rounded border border-border bg-bg px-2 py-1 text-xs text-fg focus:border-accent focus:outline-none'
const SMALL =
  'rounded border border-border px-1.5 py-0.5 text-fg-muted hover:border-accent hover:text-fg disabled:opacity-40 disabled:hover:border-border disabled:hover:text-fg-muted'

/**
 * The trader's watchlists (spec §27.8): made, renamed, put in order and deleted, and the shares
 * on each, put on by typing a symbol or a company and picking from what matches. A new
 * watchlist opens at once for its shares. Each change waits for the server, whose answer is the
 * list as it then is; a refusal is shown in its words.
 */
export function Watchlists({ onMade }: { onMade?: (id: number) => void }) {
  const lists = useSharesStore((s) => s.lists)
  const applyList = useSharesStore((s) => s.applyList)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  /** the watchlist whose shares show */
  const [open, setOpen] = useState<number | null>(null)
  const [refused, setRefused] = useState<string | null>(null)

  /** a change on its way: the buttons wait for it */
  const change = (ask: () => Promise<SharesOut>, then?: (list: SharesOut) => void) => {
    if (busy) return
    setBusy(true)
    setRefused(null)
    ask()
      .then((list) => {
        applyList(list)
        then?.(list)
      })
      .catch((e: unknown) => {
        setRefused(e instanceof Error ? e.message : 'the watchlists could not be changed')
      })
      .finally(() => {
        setBusy(false)
      })
  }

  return (
    <div className="flex flex-col gap-2 text-xs" data-testid="watchlists">
      <form
        className="flex gap-1"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim() === '') return
          change(
            () => newWatchlist(name),
            (now) => {
              setName('')
              // the one that was not there before: its shares are asked for next
              const made = now.lists.find((w) => !lists.some((was) => was.id === w.id))
              if (made) {
                setOpen(made.id)
                onMade?.(made.id)
              }
            },
          )
        }}
      >
        <input
          aria-label="New watchlist"
          placeholder="A new watchlist’s name"
          maxLength={40}
          className={FIELD}
          value={name}
          onChange={(e) => {
            setName(e.target.value)
          }}
        />
        <button type="submit" className={SMALL} disabled={busy || name.trim() === ''}>
          Add
        </button>
      </form>
      {refused ? (
        <p role="alert" className="text-bear">
          {refused}
        </p>
      ) : null}
      {lists.length === 0 ? (
        <p className="text-fg-muted">
          No watchlists yet. A share on a watchlist is streamed and recorded.
        </p>
      ) : (
        <ul className="flex flex-col gap-1">
          {lists.map((w, at) => (
            <One
              key={w.id}
              list={w}
              first={at === 0}
              last={at === lists.length - 1}
              busy={busy}
              open={open === w.id}
              onOpen={() => {
                setOpen(open === w.id ? null : w.id)
              }}
              onWatch={(symbol) => {
                change(() => watchShare(w.id, symbol))
              }}
              onUnwatch={(symbol) => {
                change(() => unwatchShare(w.id, symbol))
              }}
              onRename={(to) => {
                change(() => renameWatchlist(w.id, to))
              }}
              onMove={(by) => {
                change(() => moveWatchlist(w.id, at + by))
              }}
              onDelete={() => {
                change(() => deleteWatchlist(w.id))
              }}
            />
          ))}
        </ul>
      )}
    </div>
  )
}

/** One watchlist: its name, which can be typed over, how many shares, and its buttons. Deleting
 * asks once more, as the list's shares may stop being recorded. Open, it shows its shares, each
 * with a cross, and the field that finds one to add. */
function One({
  list,
  first,
  last,
  busy,
  open,
  onOpen,
  onWatch,
  onUnwatch,
  onRename,
  onMove,
  onDelete,
}: {
  list: WatchlistOut
  first: boolean
  last: boolean
  busy: boolean
  open: boolean
  onOpen: () => void
  onWatch: (symbol: string) => void
  onUnwatch: (symbol: string) => void
  onRename: (name: string) => void
  onMove: (by: -1 | 1) => void
  onDelete: () => void
}) {
  const [name, setName] = useState(list.name)
  const [sure, setSure] = useState(false)
  const n = list.symbols.length
  return (
    <li className="flex flex-col gap-1" aria-label={list.name}>
      <div className="flex items-center gap-1">
        <form
          className="flex min-w-0 flex-1 gap-1"
          onSubmit={(e) => {
            e.preventDefault()
            if (name.trim() !== '' && name.trim() !== list.name) onRename(name)
          }}
        >
          <input
            aria-label={`Name of ${list.name}`}
            maxLength={40}
            className={FIELD}
            value={name}
            onChange={(e) => {
              setName(e.target.value)
            }}
          />
          {name.trim() !== '' && name.trim() !== list.name ? (
            <button type="submit" className={SMALL} disabled={busy}>
              Rename
            </button>
          ) : null}
        </form>
        <button
          type="button"
          className={`${SMALL} w-20 shrink-0`}
          aria-expanded={open}
          aria-label={`Shares of ${list.name}`}
          title={open ? 'Hide its shares' : 'Show its shares, and add to them'}
          onClick={onOpen}
        >
          {n} share{n === 1 ? '' : 's'} {open ? '▴' : '▾'}
        </button>
        <button
          type="button"
          className={SMALL}
          aria-label={`Move ${list.name} up`}
          title="Move up"
          disabled={busy || first}
          onClick={() => {
            onMove(-1)
          }}
        >
          ↑
        </button>
        <button
          type="button"
          className={SMALL}
          aria-label={`Move ${list.name} down`}
          title="Move down"
          disabled={busy || last}
          onClick={() => {
            onMove(1)
          }}
        >
          ↓
        </button>
        {sure ? (
          <button
            type="button"
            className={`${SMALL} border-bear/60 text-bear`}
            title="Its shares that are on no other watchlist stop being streamed and recorded; their recorded days stay"
            disabled={busy}
            onClick={onDelete}
            onBlur={() => {
              setSure(false)
            }}
          >
            Delete {list.name}?
          </button>
        ) : (
          <button
            type="button"
            className={SMALL}
            aria-label={`Delete ${list.name}`}
            disabled={busy}
            onClick={() => {
              setSure(true)
            }}
          >
            Delete
          </button>
        )}
      </div>
      {open ? (
        <div className="mb-1 flex flex-col gap-1.5 rounded border border-border p-2">
          <SharePicker
            label={`Add a share to ${list.name}`}
            has={list.symbols}
            busy={busy}
            onPick={onWatch}
          />
          {n === 0 ? (
            <p className="text-fg-muted">No shares yet. Type a symbol or a company to add one.</p>
          ) : (
            <ul className="flex flex-wrap gap-1" aria-label={`Shares on ${list.name}`}>
              {list.symbols.map((symbol) => (
                <li
                  key={symbol}
                  className="flex items-center gap-1 rounded border border-border py-0.5 pr-0.5 pl-1.5 font-medium"
                >
                  {symbol}
                  <button
                    type="button"
                    aria-label={`Take ${symbol} off ${list.name}`}
                    title={`Take ${symbol} off ${list.name}`}
                    className="rounded px-1 font-normal text-fg-muted hover:text-bear disabled:opacity-40"
                    disabled={busy}
                    onClick={() => {
                      onUnwatch(symbol)
                    }}
                  >
                    ✕
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </li>
  )
}
