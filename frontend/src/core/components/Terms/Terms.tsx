import { useEffect, useState } from 'react'

import type { TermsOut } from '../../api/types'
import { acceptTerms, fetchTerms, refreshSession, signOut } from '../../lib/session'
import { Drawer } from '../Drawer/Drawer'
import { EntryPage, PRIMARY, Problem } from '../EntryPage/EntryPage'

function useTerms(): { terms: TermsOut | null; error: string | null } {
  const [got, setGot] = useState<{ terms: TermsOut | null; error: string | null }>({
    terms: null,
    error: null,
  })
  useEffect(() => {
    let here = true
    void fetchTerms().then((a) => {
      if (here) setGot({ terms: a.ok ?? null, error: a.error ?? null })
    })
    return () => {
      here = false
    }
  }, [])
  return got
}

function TermsText({ terms }: { terms: TermsOut }) {
  return (
    <>
      <p className="text-fg-muted">
        Version {terms.version}, {terms.date}
      </p>
      <div className="mt-2 leading-relaxed whitespace-pre-wrap text-fg">{terms.text}</div>
    </>
  )
}

/** The disclaimer and terms in full, and the box to tick before going on. */
export function AcceptTerms({
  onAccept,
}: {
  onAccept: (version: string) => Promise<string | null>
}) {
  const { terms, error } = useTerms()
  const [ticked, setTicked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [refused, setRefused] = useState<string | null>(null)

  if (!terms)
    return error ? <Problem text={error} /> : <p className="mt-3 text-fg-muted">Loading…</p>
  const accept = async () => {
    setBusy(true)
    setRefused(await onAccept(terms.version))
    setBusy(false)
  }
  return (
    <>
      <div className="mt-3 rounded border border-border bg-bg p-3">
        <TermsText terms={terms} />
      </div>
      <label className="mt-3 flex items-start gap-2 text-fg">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={ticked}
          onChange={(e) => {
            setTicked(e.target.checked)
          }}
        />
        I have read and accept the disclaimer and terms
      </label>
      <Problem text={refused} />
      <button
        type="button"
        className={`${PRIMARY} mt-3`}
        disabled={!ticked || busy}
        onClick={() => void accept()}
      >
        Continue
      </button>
    </>
  )
}

/** New terms, for someone who registered under older ones (E94). */
export function NewTerms() {
  return (
    <EntryPage title="The disclaimer and terms have changed" wide>
      <AcceptTerms
        onAccept={async (version) => {
          const { error } = await acceptTerms(version)
          if (error === undefined) await refreshSession()
          return error ?? null
        }}
      />
      <button
        type="button"
        className="mt-3 ml-3 text-fg-muted underline hover:text-fg"
        onClick={() => void signOut()}
      >
        Sign out
      </button>
    </EntryPage>
  )
}

/** The terms in force, to read again. */
export function TermsDrawer({ onClose }: { onClose: () => void }) {
  const { terms, error } = useTerms()
  return (
    <Drawer name="Terms" subtitle="disclaimer and terms" onClose={onClose}>
      <div className="max-w-3xl overflow-y-auto p-4">
        <Problem text={error} />
        {terms ? <TermsText terms={terms} /> : null}
      </div>
    </Drawer>
  )
}
