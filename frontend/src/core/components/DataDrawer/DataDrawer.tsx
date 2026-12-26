import { hashFor } from '../../lib/view'
import { Drawer } from '../Drawer/Drawer'
import { DATA_PAGE } from './dataEntry'
import { DataView, type DataViewProps } from './DataView'

interface Props extends DataViewProps {
  onClose: () => void
}

/** The Data view in a drawer nearly as wide as the window, with a link to it in a browser
 * tab of its own; the drawer stays open here. */
export function DataDrawer({ onClose, ...view }: Props) {
  return (
    <Drawer
      name="Data"
      subtitle="what is stored, and the feeds as they arrive"
      width="full"
      actions={
        <a
          href={`#${hashFor(DATA_PAGE.id)}`}
          target="_blank"
          rel="noopener"
          className="shrink-0 rounded border border-border px-2.5 py-1 text-xs text-fg-muted hover:border-accent hover:text-accent"
        >
          Open in a new tab <span aria-hidden="true">↗</span>
        </a>
      }
      onClose={onClose}
    >
      <DataView {...view} />
    </Drawer>
  )
}
