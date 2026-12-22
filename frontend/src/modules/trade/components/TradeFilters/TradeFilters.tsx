import type { ExitReason, FillQuality } from '../../types'
import { REASON_TEXT } from '../../lib/tradeText'
import { useTradeStore } from '../../store'

/**
 * The filters over the Trades and Analytics tabs: one set, so what is chosen on one holds on
 * the other (enhancement 87).
 */
export function TradeFilters({ markets }: { markets: string[] }) {
  const { market, from, to, reason, quality } = useTradeStore((s) => s.filters)
  const set = useTradeStore((s) => s.setFilters)
  const field = 'rounded border border-border bg-bg px-2 py-1 text-fg'
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="flex flex-col gap-1 text-fg-muted">
        Market
        <select
          className={field}
          value={market}
          onChange={(e) => {
            set({ market: e.target.value })
          }}
        >
          <option value="">All</option>
          {markets.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-fg-muted">
        From
        <input
          type="date"
          className={field}
          value={from}
          onChange={(e) => {
            set({ from: e.target.value })
          }}
        />
      </label>
      <label className="flex flex-col gap-1 text-fg-muted">
        To
        <input
          type="date"
          className={field}
          value={to}
          onChange={(e) => {
            set({ to: e.target.value })
          }}
        />
      </label>
      <label className="flex flex-col gap-1 text-fg-muted">
        Exit
        <select
          className={field}
          value={reason}
          onChange={(e) => {
            set({ reason: e.target.value as ExitReason | '' })
          }}
        >
          <option value="">Any</option>
          {Object.entries(REASON_TEXT).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-fg-muted">
        Fill
        <select
          className={field}
          value={quality}
          onChange={(e) => {
            set({ quality: e.target.value as FillQuality | '' })
          }}
        >
          <option value="">Any</option>
          <option value="live">Live</option>
          <option value="after_gap">After gap</option>
          <option value="stale">Stale price</option>
        </select>
      </label>
    </div>
  )
}
