import { useState } from 'react'

import { switchAdminLock } from '../../api/client'
import { refreshLock, useAdminLock } from '../../lib/adminLock'

/** Whether Admin asks for a code, and the switch: two clicks to turn it off (E93). */
export function LockSwitch({
  off,
  onError,
}: {
  /** what the lock being off means here */
  off: string
  onError: (message: string | null) => void
}) {
  const lockOn = useAdminLock((s) => s.enabled)
  const [sure, setSure] = useState(false)

  const flip = async () => {
    if (lockOn && !sure) {
      setSure(true)
      return
    }
    setSure(false)
    onError(null)
    try {
      await switchAdminLock(!lockOn)
      await refreshLock()
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div className="flex items-center gap-3">
      <span className="text-fg">{lockOn ? 'The lock is on: Admin asks for a code.' : off}</span>
      <button
        type="button"
        className="rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg"
        onClick={() => void flip()}
      >
        {lockOn ? (sure ? 'Confirm turn off?' : 'Turn off') : 'Turn on'}
      </button>
    </div>
  )
}
