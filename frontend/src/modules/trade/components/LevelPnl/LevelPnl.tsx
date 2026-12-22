import { fmtMoney, pnlColour } from '../../../../core/lib/format'
import { type PnlBasis, levelPnl } from '../../lib/pnl'
import { nearestTick, parseLevel } from '../../lib/ticket'

interface Props {
  basis: PnlBasis
  /** the boxes' text, as typed */
  target: string
  stop: string
  /** says what the entry is: the fill, or the price now */
  from: string
}

/** The net P&L, after charges, if the trade closed at its target and at its stop (E58). */
export function LevelPnl({ basis, target, stop, from }: Props) {
  const pnl = levelPnl(basis, parseLevel(target), parseLevel(stop))
  return (
    <div
      className="flex flex-wrap gap-x-3 font-mono text-xs"
      data-testid="level-pnl"
      title={`Net of both orders' charges, ${from}${basis.tick === null ? '' : `, levels ${nearestTick(basis.tick)}`}`}
    >
      <span>
        <span className="font-sans text-fg-muted">At target</span>{' '}
        <span className={pnlColour(pnl.target)}>{fmtMoney(pnl.target)}</span>
      </span>
      <span>
        <span className="font-sans text-fg-muted">At stop</span>{' '}
        <span className={pnlColour(pnl.stop)}>{fmtMoney(pnl.stop)}</span>
      </span>
    </div>
  )
}
