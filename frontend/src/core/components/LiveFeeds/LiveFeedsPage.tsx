import { LiveFeedsView } from './LiveFeedsView'

/** The live feeds over the whole main area, for a browser tab of its own (`#feeds`). */
export function LiveFeedsPage() {
  return (
    <section
      aria-label="Live Feeds"
      className="flex min-w-0 flex-1 flex-col bg-bg-elev text-[13px]"
      data-testid="live-feeds-page"
    >
      <LiveFeedsView />
    </section>
  )
}
