import { useCallback, useState } from 'react'

import { fetchDisk, fetchUsage, pruneTicks } from '../../api/client'
import type { DiskOut, PruneOut, UsageOut } from '../../api/types'
import { Drawer } from '../Drawer/Drawer'
import { DeleteTicks } from './DeleteTicks'
import { DiskUse } from './DiskUse'
import { StoredTicks } from './StoredTicks'
import { useLoad } from './useLoad'

export interface StorageApi {
  disk: (signal?: AbortSignal) => Promise<DiskOut>
  usage: (untilDate?: string, signal?: AbortSignal, stores?: readonly string[]) => Promise<UsageOut>
  prune: (untilDate: string, stores: readonly string[]) => Promise<PruneOut>
}

const API: StorageApi = { disk: fetchDisk, usage: fetchUsage, prune: pruneTicks }

/**
 * What the app keeps on disk, what else is in its data folder, the ticks recorded, and
 * deleting old ones. Read as it opens, on ↻ and after a delete, with no timer: counting
 * the ticks is not cheap. The sizes come at once, the count when it is done.
 */
export function StorageDrawer({ onClose, api = API }: { onClose: () => void; api?: StorageApi }) {
  const [revision, setRevision] = useState(0)
  const again = useCallback(() => {
    setRevision((r) => r + 1)
  }, [])
  const askDisk = useCallback((signal: AbortSignal) => api.disk(signal), [api])
  const askUsage = useCallback((signal: AbortSignal) => api.usage(undefined, signal), [api])
  const disk = useLoad(askDisk, revision)
  const usage = useLoad(askUsage, revision)
  return (
    <Drawer
      name="Storage"
      subtitle="what is on disk"
      actions={
        <button
          type="button"
          className="shrink-0 rounded border border-border px-2.5 py-1 text-xs text-fg-muted hover:border-accent hover:text-accent"
          title="Read the figures again"
          aria-label="Refresh the stored figures"
          onClick={again}
        >
          ↻
        </button>
      }
      onClose={onClose}
    >
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4" data-testid="storage">
        <DiskUse load={disk} />
        <StoredTicks load={usage} />
        <DeleteTicks api={api} held={usage.data} onDeleted={again} />
      </div>
    </Drawer>
  )
}
