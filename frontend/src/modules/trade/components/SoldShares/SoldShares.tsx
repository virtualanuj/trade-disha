import {
  fmtCount,
  fmtDate,
  fmtMoney,
  fmtPrice,
  fmtRupees,
  pnlColour,
} from '../../../../core/lib/format'
import { REASON_NOTE, soldAs } from '../../lib/shares'
import type { ShareLotOut } from '../../types'
import { BonusMark } from '../BonusMark/BonusMark'

/** Shares sold, a line for each purchase they came from, with what each made (spec §30.1). Those
 * sold short were bought after (spec §30.3). */
export function SoldShares({ lots }: { lots: ShareLotOut[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
        <thead className="text-fg-muted">
          <tr className="h-6 font-sans">
            <th className="text-left font-normal">Share</th>
            <th className="text-right font-normal">Quantity</th>
            <th className="text-right font-normal">Bought</th>
            <th className="text-right font-normal">Sold</th>
            <th className="text-right font-normal">At</th>
            <th className="text-right font-normal">For</th>
            <th className="text-left font-normal">Charged as</th>
            <th className="text-right font-normal">Charges</th>
            <th className="text-right font-normal">Net</th>
          </tr>
        </thead>
        <tbody>
          {lots.map((x) => (
            <tr key={x.id} className="h-6 border-t border-border/60" data-testid={`sold-${x.id}`}>
              <td>
                {x.symbol}
                <BonusMark lot={x} />
              </td>
              <td className="text-right">{fmtCount(x.qty)}</td>
              <td className="text-right">{fmtDate(x.short ? x.sold_day : x.day)}</td>
              <td className="text-right">{fmtDate(x.short ? x.day : x.sold_day)}</td>
              <td className="text-right">{fmtPrice(x.short ? x.sold_price : x.price)}</td>
              <td className="text-right">{fmtPrice(x.short ? x.price : x.sold_price)}</td>
              <td
                className="font-sans"
                title={
                  x.intraday && x.product !== 'INTRADAY'
                    ? 'Bought to keep and sold the same day, so charged as intraday'
                    : undefined
                }
              >
                {soldAs(x)}
                {x.reason !== null && x.reason !== 'hand' ? (
                  <span className="text-fg-muted"> {REASON_NOTE[x.reason]}</span>
                ) : null}
              </td>
              <td
                className="text-right text-fg-muted"
                title={x.interest > 0 ? `with ${fmtRupees(x.interest)} of interest` : undefined}
              >
                {fmtMoney(-x.charges)}
              </td>
              <td
                className={`text-right ${pnlColour(x.net)}`}
                title={`before charges ${fmtMoney(x.gross)}`}
              >
                {fmtMoney(x.net)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
