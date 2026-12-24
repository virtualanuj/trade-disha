import { fmtCount, fmtPrice } from '../../../../core/lib/format'
import type { ShareDetailOut } from '../../types'

/**
 * The five best buyers and sellers of the open share, best first: what an order would meet.
 * A side with nobody left (a share at its circuit limit) says so.
 */
export function ShareDepth({ detail }: { detail: ShareDetailOut | null }) {
  const levels = detail?.depth ?? []
  if (detail === null || levels.length === 0) {
    return <div className="px-3 py-2 text-xs text-fg-muted">No buyers or sellers received yet</div>
  }
  const buyers = levels.some((l) => l.bid != null)
  const sellers = levels.some((l) => l.ask != null)
  return (
    <div className="px-3 py-2 text-xs" data-testid="share-depth">
      <table className="w-full table-fixed font-mono">
        <caption className="sr-only">Buyers and sellers of {detail.symbol}</caption>
        <thead className="font-sans text-[10px] uppercase tracking-wide text-fg-muted">
          <tr>
            <th className="text-left font-normal">Quantity</th>
            <th className="pr-2 text-right font-normal">Buyers</th>
            <th className="pl-2 text-left font-normal">Sellers</th>
            <th className="text-right font-normal">Quantity</th>
          </tr>
        </thead>
        <tbody>
          {levels.map((l, i) => (
            <tr key={i} className="h-5">
              <td className="text-left">{l.bid == null ? '' : fmtCount(l.bid_qty)}</td>
              <td className="pr-2 text-right text-bull">{l.bid == null ? '' : fmtPrice(l.bid)}</td>
              <td className="pl-2 text-left text-bear">{l.ask == null ? '' : fmtPrice(l.ask)}</td>
              <td className="text-right">{l.ask == null ? '' : fmtCount(l.ask_qty)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot className="border-t border-border text-fg-muted">
          <tr>
            <td className="pt-1 text-left">{fmtCount(detail.tbq)}</td>
            <td colSpan={2} className="pt-1 text-center font-sans text-[10px]">
              all orders
            </td>
            <td className="pt-1 text-right">{fmtCount(detail.tsq)}</td>
          </tr>
        </tfoot>
      </table>
      {buyers ? null : <p className="pt-1 text-warn">No buyers: a sale would wait</p>}
      {sellers ? null : <p className="pt-1 text-warn">No sellers: a purchase would wait</p>}
    </div>
  )
}
