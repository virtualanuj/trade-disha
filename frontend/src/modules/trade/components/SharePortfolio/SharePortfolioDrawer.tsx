import { Drawer } from '../../../../core/components/Drawer/Drawer'
import { useShowInMarket } from '../../../../core/lib/showInMarket'
import { useTradeStore } from '../../store'
import { SharePortfolio } from './SharePortfolio'

/** The Equity menu's Portfolio pane: the shares held now, from the share book as it moves. */
export function SharePortfolioDrawer({ onClose }: { onClose: () => void }) {
  const book = useTradeStore((s) => s.shareBook)
  const show = useShowInMarket()
  return (
    <Drawer name="Portfolio" subtitle="the shares you hold now" width="wide" onClose={onClose}>
      <SharePortfolio
        book={book}
        onOpen={(symbol) => {
          if (show(symbol)) onClose()
        }}
      />
    </Drawer>
  )
}
