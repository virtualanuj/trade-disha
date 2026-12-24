import { Fact, Group, Price, RangeBar } from '../../../../core/components/Facts/Facts'
import { fmtCount, fmtOi, fmtPrice, fmtSigned } from '../../../../core/lib/format'
import type { ShareDetailOut, ShareLiveOut, ShareOut } from '../../types'
import { change, circuitAt, seriesNote } from '../../views'

const CIRCUIT_TEXT = {
  upper: { text: 'At its upper circuit', cls: 'border-bull text-bull' },
  lower: { text: 'At its lower circuit', cls: 'border-bear text-bear' },
} as const

/** how far `limit` is from the price: "+8.9%"; nothing while either is unknown */
function away(ltp: number | null, limit: number | null): string {
  return ltp && limit != null ? `${fmtSigned(((limit - ltp) / ltp) * 100, 1)}%` : ''
}

/** where the price is in the day's range, 0 to 1; null before there is a range */
function rangePos(d: ShareDetailOut | null, ltp: number | null): number | null {
  if (d?.day_high == null || d.day_low == null || ltp == null) return null
  return d.day_high > d.day_low ? (ltp - d.day_low) / (d.day_high - d.day_low) : null
}

/**
 * The open share: its price and day, its volume, and the circuit limits it may not trade
 * past today. `detail` is null until its own socket has sent it; the price is the list's.
 */
export function ShareView({
  share,
  live,
  detail,
  unavailable,
}: {
  share: ShareOut
  live: ShareLiveOut
  detail: ShareDetailOut | null
  /** why the server cannot show more than the list's price */
  unavailable: string | null
}) {
  const move = change(live)
  const colour = move === null || move.points === 0 ? 'text-fg-muted' : pointsColour(move.points)
  const circuit = circuitAt(live)
  const note = seriesNote(share.series)
  const best = detail?.depth[0]
  const spread = best?.bid != null && best.ask != null ? best.ask - best.bid : null
  return (
    <div className="flex flex-col gap-3" data-testid={`share-${share.symbol}`}>
      <div className="flex flex-wrap items-end gap-x-5 gap-y-2">
        <Price label={share.symbol} value={live.ltp} ts={live.ts} />
        <span className={`pb-5 font-mono ${colour}`} data-testid="share-change">
          {move === null ? '—' : `${fmtSigned(move.points, 2)} (${fmtSigned(move.pct, 2)}%)`}
        </span>
        {circuit ? (
          <span
            className={`mb-5 rounded border px-1.5 text-xs leading-5 font-medium ${CIRCUIT_TEXT[circuit].cls}`}
          >
            {CIRCUIT_TEXT[circuit].text}
          </span>
        ) : null}
        <span className="min-w-0 pb-5 text-xs text-fg-muted">
          <span className="text-fg">{share.name}</span> · {share.series}
          {share.lot_size > 1 ? ` · lot of ${fmtCount(share.lot_size)}` : ''}
          {note ? <span className="ml-2 text-warn">{note}</span> : null}
        </span>
      </div>
      {unavailable ? (
        <p role="alert" className="text-xs text-warn">
          {unavailable}
        </p>
      ) : null}
      {detail?.iep != null ? (
        <p className="text-xs" data-testid="share-auction">
          <span className="text-fg-muted">The auction would trade</span>{' '}
          <span className="font-mono">{fmtCount(detail.ieq)}</span> at{' '}
          <span className="font-mono">{fmtPrice(detail.iep)}</span>
          <span className="text-fg-muted">
            {live.ltp ? ` (${away(live.ltp, detail.iep)})` : ''} as its orders stand now
          </span>
        </p>
      ) : null}
      <div className="grid gap-x-6 gap-y-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
        <Group title="Today">
          <Fact label="Open" value={fmtPrice(detail?.day_open)} />
          <Fact label="High" value={fmtPrice(detail?.day_high)} />
          <Fact label="Low" value={fmtPrice(detail?.day_low)} />
          <RangeBar pos={rangePos(detail, live.ltp)} label="Position in the day's range" />
          <Fact label="Prev close" value={fmtPrice(live.prev_close)} />
        </Group>
        <Group title="Traded">
          <Fact label="Shares" value={fmtCount(live.volume)} />
          <Fact
            label="Value"
            value={
              live.volume == null || detail?.atp == null
                ? '—'
                : `₹${fmtOi(live.volume * detail.atp)}`
            }
          />
          <Fact label="Average price" value={fmtPrice(detail?.atp)} />
          <Fact label="Last quantity" value={fmtCount(detail?.ltq)} />
        </Group>
        <Group title="Circuit limits">
          <Fact
            label="Upper"
            value={fmtPrice(live.upper_circuit)}
            sub={away(live.ltp, live.upper_circuit)}
          />
          <Fact
            label="Lower"
            value={fmtPrice(live.lower_circuit)}
            sub={away(live.ltp, live.lower_circuit)}
          />
        </Group>
        <Group title="Book">
          <Fact label="Best buyer" value={fmtPrice(best?.bid)} />
          <Fact label="Best seller" value={fmtPrice(best?.ask)} />
          <Fact label="Spread" value={spread === null ? '—' : spread.toFixed(2)} />
          <Fact label="Price step" value={fmtPrice(share.tick_size)} />
        </Group>
      </div>
    </div>
  )
}

const pointsColour = (points: number): string => (points > 0 ? 'text-bull' : 'text-bear')
