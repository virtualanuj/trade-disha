import { memo, useEffect, useRef, useState } from 'react'

import { RawFeedSocket, type RawFeedState, type SocketFactory } from '../../api/rawFeed'
import type { RawTickOut } from '../../api/types'
import { fmtCount, fmtIstMillis, fmtPrice } from '../../lib/format'

/** The most rows the tab keeps; the server sends the same number on opening. */
export const MAX_ROWS = 1000
/** how long the search box waits for typing to stop before asking the server */
export const TEXT_DEBOUNCE_MS = 300

interface Row extends RawTickOut {
  /** increasing as rows arrive: a stable key */
  seq: number
}

interface Meta {
  provider: string
  rate: number
  /** ticks the server left out of its batches since the list last started */
  skipped: number
}

const CHIP = 'rounded px-2 py-0.5'
const BUTTON = 'rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg'

/**
 * Every broker tick as its provider decoded it, newest first, from the
 * Data view's own socket (`/ws/raw`). The server filters by group and text; Pause stops
 * the list moving while the socket stays open and counts what arrives.
 */
export function BrokerTicks({ socketFactory }: { socketFactory?: SocketFactory | undefined }) {
  const live = useRef<Row[]>([])
  const seq = useRef(0)
  const paused = useRef(false)
  const socket = useRef<RawFeedSocket | null>(null)
  const [shown, setShown] = useState<Row[]>([])
  const [held, setHeld] = useState(0)
  const [isPaused, setIsPaused] = useState(false)
  const [meta, setMeta] = useState<Meta>({ provider: '', rate: 0, skipped: 0 })
  const [groups, setGroups] = useState<string[]>([])
  const [picked, setPicked] = useState<string[]>([])
  const [text, setText] = useState('')
  const [conn, setConn] = useState<RawFeedState>('connecting')
  const [open, setOpen] = useState<number | null>(null)

  useEffect(() => {
    const tag = (ticks: RawTickOut[]): Row[] =>
      ticks.map((t) => {
        seq.current += 1
        return { ...t, seq: seq.current }
      })
    const show = (added: number) => {
      if (paused.current) setHeld((h) => h + added)
      else setShown(live.current)
    }
    const s = new RawFeedSocket(
      {
        onHello: (p) => {
          live.current = tag(p.ticks.slice(0, MAX_ROWS))
          setGroups(p.groups)
          setMeta({ provider: p.provider, rate: p.rate, skipped: 0 })
          show(p.ticks.length)
        },
        onTicks: (p) => {
          if (p.ticks.length > 0) {
            live.current = [...tag(p.ticks), ...live.current].slice(0, MAX_ROWS)
          }
          setMeta((m) => ({ provider: p.provider, rate: p.rate, skipped: m.skipped + p.skipped }))
          if (p.ticks.length > 0) show(p.ticks.length)
        },
        onState: setConn,
      },
      socketFactory,
    )
    socket.current = s
    s.start()
    return () => {
      s.stop()
      socket.current = null
    }
  }, [socketFactory])

  // groups apply at once; the text once typing stops
  useEffect(() => {
    const timer = setTimeout(
      () => {
        socket.current?.setFilter({ groups: picked, text: text.trim() })
      },
      text === '' ? 0 : TEXT_DEBOUNCE_MS,
    )
    return () => {
      clearTimeout(timer)
    }
  }, [picked, text])

  const pause = (on: boolean) => {
    paused.current = on
    setIsPaused(on)
    if (!on) {
      setShown(live.current)
      setHeld(0)
    }
  }
  const clear = () => {
    live.current = []
    setShown([])
    setHeld(0)
    setMeta((m) => ({ ...m, skipped: 0 }))
  }
  const toggle = (g: string) => {
    setPicked((p) => (p.includes(g) ? p.filter((x) => x !== g) : [...p, g]))
  }
  const replay = meta.provider === 'replay' // its exchange times are the recorded day's

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="broker-ticks">
      <div className="flex shrink-0 flex-wrap items-center gap-1.5 px-4 py-2 text-xs">
        <button
          type="button"
          className={`${CHIP} ${picked.length === 0 ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'}`}
          aria-pressed={picked.length === 0}
          onClick={() => {
            setPicked([])
          }}
        >
          All
        </button>
        {groups.map((g) => (
          <button
            key={g}
            type="button"
            className={`${CHIP} ${picked.includes(g) ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'}`}
            aria-pressed={picked.includes(g)}
            onClick={() => {
              toggle(g)
            }}
          >
            {g}
          </button>
        ))}
        <input
          type="search"
          aria-label="Search name or key"
          placeholder="name or key"
          className="ml-2 w-44 rounded border border-border bg-bg px-2 py-0.5 text-fg focus:border-accent focus:outline-none"
          value={text}
          onChange={(e) => {
            setText(e.target.value)
          }}
        />
        <span className="ml-auto flex items-center gap-2">
          <button
            type="button"
            className={BUTTON}
            onClick={() => {
              pause(!isPaused)
            }}
          >
            {isPaused ? 'Resume' : 'Pause'}
          </button>
          <button type="button" className={BUTTON} onClick={clear}>
            Clear
          </button>
        </span>
      </div>
      <div
        className="flex shrink-0 flex-wrap gap-x-3 px-4 pb-2 text-xs text-fg-muted"
        role="status"
        data-testid="broker-ticks-status"
      >
        {conn === 'open' ? null : (
          <span className="text-warn">
            {conn === 'connecting' ? 'connecting…' : 'disconnected'}
          </span>
        )}
        {meta.provider ? <span>{meta.provider}</span> : null}
        <span>{meta.rate.toFixed(0)} ticks/s</span>
        <span>showing {fmtCount(shown.length)}</span>
        {meta.skipped > 0 ? <span>{fmtCount(meta.skipped)} skipped</span> : null}
        {isPaused ? <span className="text-accent">paused · {fmtCount(held)} new</span> : null}
      </div>
      <div className="min-h-0 flex-1 overflow-auto px-4 pb-3">
        <table className="w-full font-mono text-xs">
          <thead className="sticky top-0 bg-bg-elev text-left font-sans text-fg-muted">
            <tr>
              <th className="pr-2 font-normal">arrived</th>
              <th className="pr-2 font-normal">exch time</th>
              {replay ? null : <th className="pr-2 text-right font-normal">lag ms</th>}
              <th className="pr-2 font-normal">instrument</th>
              <th className="pr-2 font-normal">source</th>
              <th className="pr-2 text-right font-normal">ltp</th>
              <th className="pr-2 text-right font-normal">ltq</th>
              <th className="pr-2 text-right font-normal">volume</th>
              <th className="pr-2 text-right font-normal">oi</th>
              <th className="pr-2 text-right font-normal">bid × qty</th>
              <th className="pr-2 text-right font-normal">ask × qty</th>
              <th className="pr-2 text-right font-normal">iv</th>
              <th className="pr-2 text-right font-normal">delta</th>
              <th className="pr-2 text-right font-normal">gamma</th>
              <th className="pr-2 text-right font-normal">theta</th>
              <th className="pr-2 text-right font-normal">vega</th>
              <th className="pr-2 text-right font-normal">rho</th>
              <th className="text-right font-normal">atp</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <TickRow key={r.seq} row={r} lag={!replay} open={open === r.seq} onToggle={setOpen} />
            ))}
          </tbody>
        </table>
        {shown.length === 0 ? (
          <div className="py-6 text-center text-fg-muted">No ticks yet.</div>
        ) : null}
      </div>
    </div>
  )
}

/** a tick field: a count with separators, or to `digits` places; blank when the broker sent none */
function n(v: number | null, digits?: number): string {
  if (v == null) return ''
  return digits === undefined ? fmtCount(v) : v.toFixed(digits)
}

/** a best bid or ask as price × quantity; blank with no price */
function side(px: number | null, qty: number | null): string {
  if (px == null) return ''
  return qty == null ? fmtPrice(px) : `${fmtPrice(px)} × ${fmtCount(qty)}`
}

/** any field of an opened tick; a share's book a level at a time, `bid × qty | ask × qty` */
function fieldText(v: Row[keyof Row]): string {
  if (v == null) return '—'
  if (!Array.isArray(v)) return String(v)
  return v
    .map(([bid, bidQty, ask, askQty]) => `${side(bid, bidQty)} | ${side(ask, askQty)}`)
    .join('; ')
}

const COLS_WITH_LAG = 18

const TickRow = memo(function TickRow({
  row,
  lag,
  open,
  onToggle,
}: {
  row: Row
  lag: boolean
  open: boolean
  onToggle: (seq: number | null) => void
}) {
  return (
    <>
      <tr
        className="h-5 cursor-pointer whitespace-nowrap hover:bg-bg-row"
        aria-expanded={open}
        onClick={() => {
          onToggle(open ? null : row.seq)
        }}
      >
        <td className="pr-2">{fmtIstMillis(row.t_in)}</td>
        <td className="pr-2 text-fg-muted">{fmtIstMillis(row.ts)}</td>
        {lag ? <td className="pr-2 text-right">{fmtCount(row.t_in - row.ts)}</td> : null}
        <td className="max-w-[16rem] truncate pr-2 font-sans" title={`${row.key} · ${row.group}`}>
          {row.name}
        </td>
        <td className="pr-2 font-sans text-fg-muted">{row.source}</td>
        <td className="pr-2 text-right text-fg">{fmtPrice(row.ltp)}</td>
        <td className="pr-2 text-right">{n(row.ltq)}</td>
        <td className="pr-2 text-right">{n(row.volume)}</td>
        <td className="pr-2 text-right">{n(row.oi)}</td>
        <td className="pr-2 text-right">{side(row.bid, row.bid_qty)}</td>
        <td className="pr-2 text-right">{side(row.ask, row.ask_qty)}</td>
        <td className="pr-2 text-right">{n(row.iv, 2)}</td>
        <td className="pr-2 text-right">{n(row.delta, 3)}</td>
        <td className="pr-2 text-right">{n(row.gamma, 4)}</td>
        <td className="pr-2 text-right">{n(row.theta, 2)}</td>
        <td className="pr-2 text-right">{n(row.vega, 2)}</td>
        <td className="pr-2 text-right">{n(row.rho, 2)}</td>
        <td className="text-right">{row.atp == null ? '' : fmtPrice(row.atp)}</td>
      </tr>
      {open ? (
        <tr data-testid="tick-detail">
          <td colSpan={lag ? COLS_WITH_LAG : COLS_WITH_LAG - 1} className="pb-2">
            <dl className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-x-4 rounded bg-bg-row px-2 py-1">
              {(Object.keys(row) as (keyof Row)[])
                .filter((k) => k !== 'seq')
                .map((k) => (
                  <div key={k} className="flex justify-between gap-2">
                    <dt className="font-sans text-fg-muted">{k}</dt>
                    <dd className="text-fg">{fieldText(row[k])}</dd>
                  </div>
                ))}
            </dl>
          </td>
        </tr>
      ) : null}
    </>
  )
})
