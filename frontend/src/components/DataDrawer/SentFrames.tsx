import { memo, useEffect, useMemo, useState } from 'react'

import { fmtCount, fmtIstMillis } from '../../lib/format'
import { frameLog, summarize, type FrameLog, type LoggedFrame } from '../../lib/frameLog'

/** The tab redraws at most this often however fast frames come. */
export const REDRAW_MS = 250

const BUTTON = 'rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg'

/** a frame's size in UTF-8 bytes, as B or kB */
function size(bytes: number): string {
  return bytes < 1024 ? `${String(bytes)} B` : `${(bytes / 1024).toFixed(1)} kB`
}

/**
 * The frames the page's main socket received (enhancement 56), newest first: what the
 * browser was sent, against the Broker ticks tab's what the broker sent. Read from the
 * frame log, which records from page load, so the tab opens with history.
 */
export function SentFrames({ log = frameLog }: { log?: FrameLog | undefined }) {
  const [latest, setLatest] = useState<LoggedFrame[]>(() => log.list())
  const [frozen, setFrozen] = useState<LoggedFrame[] | null>(null) // paused: what is shown
  const [clearedAt, setClearedAt] = useState(0) // rows up to this seq are cleared
  const [type, setType] = useState('')
  const [open, setOpen] = useState<number | null>(null)

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null
    const unsubscribe = log.subscribe(() => {
      timer ??= setTimeout(() => {
        timer = null
        setLatest(log.list())
      }, REDRAW_MS)
    })
    return () => {
      unsubscribe()
      if (timer) clearTimeout(timer)
    }
  }, [log])

  const types = useMemo(() => [...new Set(latest.map((f) => f.type))].sort(), [latest])
  const base = frozen ?? latest
  const shown = base.filter((f) => f.seq > clearedAt && (type === '' || f.type === type))
  const newest = latest[0]?.seq ?? 0
  const held = frozen ? newest - (frozen[0]?.seq ?? 0) : 0

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="sent-frames">
      <div className="flex shrink-0 flex-wrap items-center gap-2 px-4 py-2 text-xs">
        <label className="flex items-center gap-1.5 text-fg-muted">
          Type
          <select
            className="rounded border border-border bg-bg px-1.5 py-0.5 text-fg"
            value={type}
            onChange={(e) => {
              setType(e.target.value)
            }}
          >
            <option value="">all</option>
            {types.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <span className="ml-auto flex items-center gap-2">
          <button
            type="button"
            className={BUTTON}
            onClick={() => {
              setFrozen(frozen ? null : latest)
            }}
          >
            {frozen ? 'Resume' : 'Pause'}
          </button>
          <button
            type="button"
            className={BUTTON}
            onClick={() => {
              setClearedAt(newest)
            }}
          >
            Clear
          </button>
        </span>
      </div>
      <div className="flex shrink-0 gap-x-3 px-4 pb-2 text-xs text-fg-muted" role="status">
        <span>showing {fmtCount(shown.length)}</span>
        <span>the page keeps the last {fmtCount(log.max)}</span>
        {frozen ? <span className="text-accent">paused · {fmtCount(held)} new</span> : null}
      </div>
      <div className="min-h-0 flex-1 overflow-auto px-4 pb-3">
        <table className="w-full font-mono text-xs">
          <thead className="sticky top-0 whitespace-nowrap bg-bg-elev text-left font-sans text-fg-muted">
            <tr>
              {/* the first four as narrow as their content: what a frame carries gets the rest */}
              <th className="w-px pr-3 font-normal">received</th>
              <th className="w-px pr-3 font-normal">type</th>
              <th className="w-px pr-3 text-right font-normal">size</th>
              <th className="w-px pr-3 text-right font-normal" title="server: ingest to send">
                in→out ms
              </th>
              <th className="font-normal">carries</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((f) => (
              <FrameRow key={f.seq} f={f} open={open === f.seq} onToggle={setOpen} />
            ))}
          </tbody>
        </table>
        {shown.length === 0 ? (
          <div className="py-6 text-center text-fg-muted">No frames yet.</div>
        ) : null}
      </div>
    </div>
  )
}

const FrameRow = memo(function FrameRow({
  f,
  open,
  onToggle,
}: {
  f: LoggedFrame
  open: boolean
  onToggle: (seq: number | null) => void
}) {
  const { t_in: tIn, t_out: tOut } = f.frame
  return (
    <>
      <tr
        className="h-5 cursor-pointer whitespace-nowrap hover:bg-bg-row"
        aria-expanded={open}
        onClick={() => {
          onToggle(open ? null : f.seq)
        }}
      >
        <td className="pr-2">{fmtIstMillis(f.recvAt)}</td>
        <td className="pr-2 text-fg">
          {f.type}
          {/* the module that reads it (E77.9); core's frames are left untagged */}
          {f.owner === 'core' ? null : <span className="text-fg-muted"> · {f.owner}</span>}
        </td>
        <td className="pr-2 text-right">{size(f.bytes)}</td>
        <td className="pr-2 text-right">{tIn == null ? '' : fmtCount(tOut - tIn)}</td>
        <td className="max-w-0 truncate font-sans" title={summarize(f)}>
          {summarize(f)}
        </td>
      </tr>
      {open ? (
        <tr data-testid="frame-detail">
          <td colSpan={5} className="pb-2">
            {/* built only when opened: a hello is large */}
            <pre className="max-h-96 overflow-auto rounded bg-bg-row p-2 text-[11px] text-fg">
              {JSON.stringify(f.frame, null, 2)}
            </pre>
          </td>
        </tr>
      ) : null}
    </>
  )
})
