import { useEffect, useState } from 'react'

import type { LinkOut, PairOut } from '../../api/types'
import { confirmPhone, openLink, page, pairPhone } from '../../lib/session'
import { CodeField, EntryPage, PRIMARY, Problem } from '../EntryPage/EntryPage'
import { AcceptTerms } from '../Terms/Terms'

/**
 * An invitation's page (E94): the disclaimer and terms, then the QR code for the phone's
 * authenticator app and a code to prove it. The server gives no QR code before the terms are
 * accepted.
 */
export function Register({ token }: { token: string }) {
  const [link, setLink] = useState<LinkOut | null>(null)
  const [pair, setPair] = useState<PairOut | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    const gone = () => ctrl.signal.aborted
    const open = async () => {
      const { ok, error: refused } = await openLink(token)
      if (gone()) return
      if (!ok) {
        setError(refused)
        return
      }
      setLink(ok)
      if (ok.terms_needed) return
      const got = await pairPhone(token, null) // another phone: the terms are accepted already
      if (gone()) return
      setPair(got.ok ?? null)
      setError(got.error ?? null)
    }
    void open()
    return () => {
      ctrl.abort()
    }
  }, [token])

  if (!link || (!pair && !link.terms_needed)) {
    return (
      <EntryPage title="Your invitation">
        {error ? <Problem text={error} /> : <p className="mt-3 text-fg-muted">Loading…</p>}
      </EntryPage>
    )
  }
  if (!pair) {
    return (
      <EntryPage title={`Welcome, ${link.name}`} wide>
        <p className="mt-2 text-fg-muted">Read the disclaimer and terms before you register.</p>
        <AcceptTerms
          onAccept={async (version) => {
            const got = await pairPhone(token, version)
            if (got.ok) setPair(got.ok)
            return got.error ?? null
          }}
        />
      </EntryPage>
    )
  }
  return <PairPhone token={token} pair={pair} />
}

function PairPhone({ token, pair }: { token: string; pair: PairOut }) {
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    setBusy(true)
    const { error: refused } = await confirmPhone(token, code)
    if (refused === undefined) {
      page.restart()
      return
    }
    setBusy(false)
    setError(refused)
    setCode('')
  }

  return (
    <EntryPage title="Set up your phone">
      <ol className="mt-3 list-decimal space-y-3 pl-4">
        <li>Install an authenticator app, such as Google Authenticator, if your phone has none.</li>
        <li>
          Scan this with it.
          <img
            src={pair.qr}
            alt="QR code for your authenticator app"
            className="mt-2 w-44 rounded"
          />
          <details className="mt-2 text-fg-muted">
            <summary className="cursor-pointer">On the same phone, or cannot scan?</summary>
            <p className="mt-1">
              <a href={pair.uri} className="text-accent underline">
                Open it in your authenticator app
              </a>
              , or type this key:
            </p>
            <code className="mt-1 block font-mono break-all text-fg select-all">
              {pair.secret.replace(/(.{4})(?=.)/g, '$1 ')}
            </code>
          </details>
        </li>
        <li>Enter the code it shows. You will need a new one each time you sign in.</li>
      </ol>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <CodeField value={code} onChange={setCode} />
        <Problem text={error} />
        <button type="submit" className={`${PRIMARY} mt-4`} disabled={busy || code.length !== 6}>
          Finish
        </button>
      </form>
    </EntryPage>
  )
}
