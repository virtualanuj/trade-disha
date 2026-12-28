import { hashFor } from '../../lib/view'
import { Drawer } from '../Drawer/Drawer'
import { LIVE_FEEDS_PAGE } from './liveFeedsEntry'
import { LiveFeedsView, type LiveFeedsViewProps } from './LiveFeedsView'

interface Props extends LiveFeedsViewProps {
  onClose: () => void
}

/** The live feeds in a drawer nearly as wide as the window, with a link to it in a browser
 * tab of its own; the drawer stays open here. */
export function LiveFeedsDrawer({ onClose, ...view }: Props) {
  return (
    <Drawer
      name="Live Feeds"
      subtitle="every price as it arrives, and what this page is sent"
      width="full"
      actions={
        <a
          href={`#${hashFor(LIVE_FEEDS_PAGE.id)}`}
          target="_blank"
          rel="noopener"
          className="shrink-0 rounded border border-border px-2.5 py-1 text-xs text-fg-muted hover:border-accent hover:text-accent"
        >
          Open in a new tab <span aria-hidden="true">↗</span>
        </a>
      }
      onClose={onClose}
    >
      <LiveFeedsView {...view} />
    </Drawer>
  )
}
