import { Drawer } from '../../../../core/components/Drawer/Drawer'
import { useShowInMarket } from '../../../../core/lib/showInMarket'
import { WatchlistTabs } from '../WatchlistTabs/WatchlistTabs'

/** The Equity menu's Watchlists pane: a tab for each watchlist with its shares as they move,
 * and one for the lists themselves. A share opened from it shows on its tab of the dashboard. */
export function WatchlistsDrawer({ onClose }: { onClose: () => void }) {
  const show = useShowInMarket()
  return (
    <Drawer name="Watchlists" subtitle="your lists of shares" width="wide" onClose={onClose}>
      <WatchlistTabs
        onOpen={(symbol) => {
          if (show(symbol)) onClose()
        }}
      />
    </Drawer>
  )
}
