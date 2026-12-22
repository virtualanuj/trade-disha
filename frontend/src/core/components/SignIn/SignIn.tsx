import { useState } from 'react'

import { page, signIn } from '../../lib/session'
import { CodeField, EntryPage, FIELD, PRIMARY, Problem } from '../EntryPage/EntryPage'

/** The sign-in of a server with accounts (E94): a phone number, which is only a name here, and
 * a code from the phone's authenticator app. */
export function SignIn() {
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    setBusy(true)
    const { error: refused } = await signIn(phone, code)
    if (refused === undefined) {
      page.restart()
      return
    }
    setBusy(false)
    setError(refused)
    setCode('')
  }

  return (
    <EntryPage title="Sign in">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <label className="mt-3 block text-fg-muted">
          Phone number
          <input
            className={FIELD}
            type="tel"
            autoComplete="username"
            value={phone}
            onChange={(e) => {
              setPhone(e.target.value)
            }}
          />
        </label>
        <CodeField value={code} onChange={setCode} />
        <Problem text={error} />
        <button
          type="submit"
          className={`${PRIMARY} mt-4`}
          disabled={busy || phone.trim() === '' || code.length !== 6}
        >
          Sign in
        </button>
      </form>
      <p className="mt-4 text-fg-muted">
        No message is sent to your phone. To register, or if you have lost your phone, ask the owner
        for a link.
      </p>
    </EntryPage>
  )
}
