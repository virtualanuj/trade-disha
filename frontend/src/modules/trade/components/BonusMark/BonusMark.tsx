import { fmtDate } from '../../../../core/lib/format'
import type { ShareLotOut } from '../../types'

/** Beside the purchase date of shares a bonus gave, once they are listed: they carry the date of
 * the shares they came from, and are held for tax from their listing (spec §30.8). */
export function BonusMark({ lot }: { lot: ShareLotOut }) {
  if (!lot.bonus) return null
  return (
    <span
      className="ml-2 rounded border border-border px-1 font-sans text-[10px] text-fg-muted"
      title={`Shares a bonus gave, listed on ${fmtDate(lot.settles_on)}. The date is of the purchase they came from; their tax term counts from the listing.`}
    >
      bonus
    </span>
  )
}
