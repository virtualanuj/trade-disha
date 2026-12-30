import type { BankOut, PaperTradeOut, PositionOut } from '../../types'
import { fmtDate, fmtIstTime, fmtMoney, fmtRupees, pnlColour } from '../../../../core/lib/format'
import { liveTotal } from '../../lib/summary'

interface Props {
  bank: BankOut | null
  /** every open trade, any market: their live P&L is the unrealised figure */
  openTrades?: PaperTradeOut[]
  /** every share held: what they would make now is in the unrealised figure too */
  shares?: PositionOut[]
}

/**
 * The paper bank that funds paper trades (spec §29.1): one account for every market. Its
 * statement, every cash move, is on the Trade page.
 */
export function Bank({ bank, openTrades = [], shares = [] }: Props) {
  if (bank === null) {
    return (
      <div className="text-xs text-fg-muted" data-testid="bank">
        Paper bank: waiting for the server
      </div>
    )
  }
  const live = [...openTrades.map((t) => t.live_net), ...shares.map((p) => p.net)]
  const unrealised = liveTotal(live) // a dash until every one of them has a price
  const empty = bank.available <= 0
  const emptyForOptions = bank.available_options <= 0
  return (
    <div
      className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs"
      data-testid="bank"
      title={`Cash in: ${fmtRupees(bank.opening_balance)} (change it in Config: more is a deposit, less a withdrawal). An option is paid for when it is bought; a future holds its margin; shares are paid for in full, or in part with a loan, or on a margin within the day. Losses and charges leave at once, and what a trade brings in arrives the next working day.`}
    >
      <span className="text-[10px] uppercase tracking-wide text-fg-muted">Paper bank</span>
      <span>
        <span className="text-fg-muted">Cash </span>
        <span
          className="font-mono"
          data-testid="bank-balance"
          title={
            bank.balance < 0 && bank.arriving > 0
              ? 'Below zero: options or shares were bought with money that is still on its way.'
              : undefined
          }
        >
          {fmtRupees(bank.balance)}
        </span>
      </span>
      <span>
        <span className="text-fg-muted">Margin held </span>
        <span className="font-mono" data-testid="bank-blocked">
          {fmtRupees(bank.blocked)}
        </span>
      </span>
      {bank.shares_at_cost > 0 ? (
        <span title="What the shares held were bought for, already out of the cash">
          <span className="text-fg-muted">In shares </span>
          <span className="font-mono">{fmtRupees(bank.shares_at_cost)}</span>
        </span>
      ) : null}
      {bank.borrowed > 0 ? (
        <span title="From the broker, for shares bought with margin funding: never in the cash. Their sale repays it.">
          <span className="text-fg-muted">Borrowed </span>
          <span className="font-mono">{fmtRupees(bank.borrowed)}</span>
        </span>
      ) : null}
      {bank.on_orders > 0 ? (
        <span title="For the share orders still waiting; it is free again if they lapse">
          <span className="text-fg-muted">Kept for orders </span>
          <span className="font-mono">{fmtRupees(bank.on_orders)}</span>
        </span>
      ) : null}
      {bank.arrivals.map((a) => (
        <span key={a.day}>
          <span className="text-fg-muted">Arriving {fmtDate(a.day)} </span>
          <span className="font-mono">{fmtRupees(a.amount)}</span>
        </span>
      ))}
      <span>
        <span className="text-fg-muted">Free </span>
        <span
          className={`font-mono ${empty ? 'text-bear' : ''}`}
          data-testid="bank-available"
          title={
            !empty
              ? undefined
              : emptyForOptions
                ? 'Nothing left to trade with: no paper trade can open.'
                : 'Only options can be bought, with what options were sold for.'
          }
        >
          {fmtRupees(bank.available)}
        </span>
      </span>
      {bank.available_options !== bank.available ? (
        <span title="With what options were sold for: it buys other options before it arrives">
          <span className="text-fg-muted">Free for options </span>
          <span
            className={`font-mono ${emptyForOptions ? 'text-bear' : ''}`}
            data-testid="bank-available-options"
          >
            {fmtRupees(bank.available_options)}
          </span>
        </span>
      ) : null}
      {live.length > 0 ? (
        <span>
          <span className="text-fg-muted">Unrealised </span>
          <span className={`font-mono ${pnlColour(unrealised)}`} data-testid="bank-unrealised">
            {fmtMoney(unrealised)}
          </span>
        </span>
      ) : null}
      <span>
        <span className="text-fg-muted">P&amp;L since {fmtDate(bank.opened_ts)} </span>
        <span className={`font-mono ${pnlColour(bank.realised)}`} data-testid="bank-realised">
          {fmtMoney(bank.realised)}
        </span>
      </span>
      {bank.call ? (
        <div className="w-full rounded bg-warn/15 px-2 py-1 text-warn" role="status">
          Margin call: {fmtRupees(bank.call.short)} short. From {fmtDate(bank.call.due)}{' '}
          {fmtIstTime(bank.call.due).slice(0, 5)} futures held overnight are closed, the largest
          margin first, until it is covered. Add money (Config, opening balance) or close a trade.
        </div>
      ) : null}
    </div>
  )
}
