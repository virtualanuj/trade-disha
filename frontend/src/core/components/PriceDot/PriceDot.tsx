import { STATE_WORD, type PriceLive, type PriceState } from '../../lib/liveness'

/** a hollow ring for a shut market, so it does not rest on colour alone */
const DOT: Record<PriceState, string> = {
  live: 'bg-bull',
  quiet: 'bg-warn',
  stale: 'bg-bear',
  closed: 'border border-fg-muted',
}

/**
 * Whether the price beside it is live (enhancement 97): green, amber when slow, red when it
 * has stopped, a grey ring while its market is shut. The hover is its parent's.
 */
export function PriceDot({ live }: { live: PriceLive }) {
  return (
    <span
      role="img"
      aria-label={STATE_WORD[live.state]}
      data-state={live.state}
      className={`inline-block h-1.5 w-1.5 shrink-0 self-center rounded-full ${DOT[live.state]}`}
    />
  )
}
