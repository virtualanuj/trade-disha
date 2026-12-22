import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import { cancelAsk, unlockAdmin, useAdminLock } from '../../lib/adminLock'

/**
 * The code box (enhancement 93): shown while something waits for Admin to be unlocked. Takes
 * the six digits an authenticator app shows; Cancel and Escape drop what was waiting.
 */
export function AdminUnlock() {
  const asking = useAdminLock((s) => s.waiters.length > 0)
  return asking ? createPortal(<CodeBox />, document.body) : null
}

function CodeBox() {
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    input.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') cancelAsk()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  const submit = async () => {
    setBusy(true)
    const refused = await unlockAdmin(code)
    if (refused === null) return // unlocked: the box is gone
    setBusy(false)
    setError(refused)
    setCode('')
    input.current?.focus()
  }

  return (
    <div className="fixed inset-0 z-60 flex items-start justify-center bg-black/40 pt-[20vh]">
      <form
        role="dialog"
        aria-modal="true"
        aria-label="Unlock Admin"
        className="w-72 rounded border border-border bg-bg-elev p-4 text-[13px] shadow-xl"
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <h2 className="text-sm font-semibold text-fg">Unlock Admin</h2>
        <label className="mt-2 block text-fg-muted">
          The 6-digit code from your authenticator app
          <input
            ref={input}
            className="mt-2 w-full rounded border border-border bg-bg px-2 py-1.5 text-center font-mono text-lg tracking-[0.3em] text-fg focus:border-accent focus:outline-none"
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(e) => {
              setCode(e.target.value.replace(/\D/g, '').slice(0, 6))
            }}
          />
        </label>
        {error ? (
          <p role="alert" className="mt-2 text-bear">
            {error}
          </p>
        ) : null}
        <div className="mt-3 flex justify-end gap-2">
          <button
            type="button"
            className="rounded border border-border px-2.5 py-1 text-fg-muted hover:text-fg"
            onClick={cancelAsk}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy || code.length !== 6}
            className="rounded bg-accent px-2.5 py-1 font-medium text-bg hover:opacity-90 disabled:opacity-50"
          >
            Unlock
          </button>
        </div>
      </form>
    </div>
  )
}
