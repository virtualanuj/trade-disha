import type { PreOpenOut } from '../../types'
import { fmtSigned, pnlColour } from '../../../../core/lib/format'

type Of = 'spot' | 'fut'

/** what the price above is, while it is not a live one */
const WORDS: Record<Of, Record<PreOpenOut['state'], string>> = {
  spot: {
    waiting: 'waiting for the first estimate',
    estimate: 'estimate, still changing',
    settled: 'expected open',
    opened: '',
  },
  fut: {
    waiting: 'no auction price yet, last trade shown',
    estimate: '',
    settled: 'auction price',
    opened: '',
  },
}

interface Props {
  of: Of
  reading: PreOpenOut | null | undefined
  /** GIFT Nifty's overnight move, for the spot */
  gift?: number | null | undefined
}

/**
 * Under a price in the pre-open: that it is the open's estimate or auction price, and its gap
 * on the previous close; and for half an hour after the open, how the day opened. Nothing at
 * any other time.
 */
export function PreOpenNote({ of, reading: r, gift }: Props) {
  if (!r) return null
  const opened = r.state === 'opened'
  const words = WORDS[of][r.state]
  return (
    <div className="mt-1 text-xs" data-testid={`pre-open-${of}`}>
      <div className="flex flex-wrap items-baseline gap-x-1.5">
        <span className={`font-semibold ${opened ? 'text-fg-muted' : 'text-warn'}`}>
          {opened ? 'Opened' : 'Pre-open'}
        </span>
        {r.gap != null ? (
          <span className={`font-mono ${pnlColour(r.gap)}`} title="against the previous close">
            {fmtSigned(r.gap, 2)} ({fmtSigned(r.gap_pct, 2)}%)
          </span>
        ) : null}
        {words ? <span className="text-fg-muted">{words}</span> : null}
      </div>
      {gift != null ? (
        <div className="text-fg-muted">
          GIFT Nifty <span className="font-mono">{fmtSigned(gift, 2)}%</span> overnight
        </div>
      ) : null}
    </div>
  )
}
