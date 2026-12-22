import { useEffect, useState } from 'react'

import { fetchAdminKeys, removeAdminKey } from '../../api/client'
import type { AdminKeyOut } from '../../api/types'
import { refreshLock } from '../../lib/adminLock'
import { fmtDate, fmtIstTime } from '../../lib/format'
import { Drawer } from '../Drawer/Drawer'
import { LockSwitch } from '../LockSwitch/LockSwitch'

const when = (ms: number | null) => (ms === null ? 'never' : `${fmtDate(ms)} ${fmtIstTime(ms)}`)

/**
 * Admin → Access (enhancement 93): the phones whose codes open Admin, and Remove. A key works
 * until it is removed here, and the lock can be switched off with the keys kept. New ones are made on the machine only, so an unlocked page cannot
 * be used to add someone's phone.
 */
export function AccessDrawer({ onClose }: { onClose: () => void }) {
  const [keys, setKeys] = useState<AdminKeyOut[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  /** the key whose Remove was pressed once */
  const [sure, setSure] = useState<number | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    fetchAdminKeys(ctrl.signal).then(setKeys, (e: unknown) => {
      if (!ctrl.signal.aborted) setError(e instanceof Error ? e.message : String(e))
    })
    return () => {
      ctrl.abort()
    }
  }, [])

  const remove = async (id: number) => {
    setError(null)
    try {
      setKeys(await removeAdminKey(id))
      void refreshLock() // it may have been the key this session was opened with
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
    setSure(null)
  }

  return (
    <Drawer name="Access" subtitle="phones whose codes open Admin" onClose={onClose}>
      <div className="flex flex-col gap-3 overflow-y-auto p-4">
        {error ? (
          <p role="alert" className="text-bear">
            {error}
          </p>
        ) : null}
        {keys && keys.length > 0 ? (
          <LockSwitch
            off="The lock is off: Admin is open to anyone who can open this page."
            onError={setError}
          />
        ) : null}
        {keys === null ? (
          error ? null : (
            <p className="text-fg-muted">Loading…</p>
          )
        ) : keys.length === 0 ? (
          <p className="text-fg-muted">No keys: Admin is open to anyone who can open this page.</p>
        ) : (
          <table className="w-full text-left">
            <thead className="text-xs text-fg-muted">
              <tr>
                <th className="py-1 font-normal">Key</th>
                <th className="py-1 font-normal">Added</th>
                <th className="py-1 font-normal">Last used</th>
                <th aria-label="Remove" />
              </tr>
            </thead>
            <tbody>
              {keys.map((k) => (
                <tr key={k.id} className="border-t border-border/60">
                  <td className="py-1.5 text-fg">{k.name}</td>
                  <td className="py-1.5 font-mono text-fg-muted">{when(k.created_at)}</td>
                  <td className="py-1.5 font-mono text-fg-muted">{when(k.last_used_at)}</td>
                  <td className="py-1.5 text-right">
                    <button
                      type="button"
                      aria-label={`${sure === k.id ? 'Confirm remove?' : 'Remove'} ${k.name}`}
                      className="rounded border border-border px-2 py-0.5 text-fg-muted hover:border-bear hover:text-bear"
                      onClick={() => {
                        if (sure === k.id) void remove(k.id)
                        else setSure(k.id)
                      }}
                    >
                      {sure === k.id ? 'Confirm remove?' : 'Remove'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="text-fg-muted">
          To add a phone, run{' '}
          <code className="text-fg">make admin-key NAME=&quot;My phone&quot;</code> on the machine
          TradeDisha runs on, and scan the code it draws. The other keys keep working until you
          remove them.
        </p>
      </div>
    </Drawer>
  )
}
