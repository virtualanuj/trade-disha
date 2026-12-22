import { useState } from 'react'

import { signOut, useSession } from '../../lib/session'
import { EDUCATION } from '../EntryPage/EntryPage'
import { TermsDrawer } from '../Terms/Terms'
import { Rule } from '../TopBar/TopBar'

/** Who is signed in, and Sign out; nothing without accounts (E94). */
export function UserMenu() {
  const user = useSession((s) => (s.accounts ? s.user : null))
  if (!user) return null
  return (
    <>
      <Rule />
      <span className="max-w-40 truncate px-1 text-fg-muted" title={user.name}>
        {user.name}
      </span>
      <button
        type="button"
        className="rounded-md border border-border px-2 py-1 whitespace-nowrap text-fg-muted hover:text-fg"
        onClick={() => void signOut()}
      >
        Sign out
      </button>
    </>
  )
}

/** The band every page of a server with accounts carries: what the app is for, and the terms. */
export function EducationNotice() {
  const accounts = useSession((s) => s.accounts)
  const [open, setOpen] = useState(false)
  if (!accounts) return null
  return (
    <div
      role="note"
      className="flex flex-wrap justify-center gap-x-3 border-b border-border bg-bg-row px-4 py-1 text-xs text-fg-muted"
    >
      <span>{EDUCATION}</span>
      <button
        type="button"
        className="underline hover:text-fg"
        onClick={() => {
          setOpen(true)
        }}
      >
        Disclaimer and terms
      </button>
      {open ? (
        <TermsDrawer
          onClose={() => {
            setOpen(false)
          }}
        />
      ) : null}
    </div>
  )
}
