import type { PaperTradeOut } from '../../types'
import { fmtIstTime } from '../../../../core/lib/format'
import { HINT_BADGE, HINT_STYLE, HINT_TEXT } from '../../lib/tradeText'

/**
 * A paper trade's hint (E64): Book profit, Cut loss or Hold, with its reason on hover (or
 * beside it, `withReason`). Advice only. A closed trade's is the one it closed under.
 * Nothing before the first hint is worked out.
 */
export function TradeHint({
  trade,
  withReason = false,
}: {
  trade: PaperTradeOut
  withReason?: boolean
}) {
  if (trade.hint == null) return null
  const reason = trade.hint_reason ?? ''
  const since = trade.hint_ts != null ? ` (since ${fmtIstTime(trade.hint_ts)})` : ''
  const title =
    trade.status === 'open'
      ? `${reason}${since}. A hint only: nothing is closed for you.`
      : `When it closed: ${reason}. A hint only: nothing is closed for you.`
  return (
    <span className="ml-2 font-sans">
      <span
        className={`whitespace-nowrap ${HINT_BADGE} ${HINT_STYLE[trade.hint]}`}
        title={title}
        data-testid={`trade-hint-${trade.id}`}
      >
        {HINT_TEXT[trade.hint]}
      </span>
      {withReason ? <span className="text-[12px] text-fg"> {reason}</span> : null}
    </span>
  )
}
