import { useEffect, useRef, useState } from 'react'

import { page, signIn } from '../../lib/session'
import { usePref } from '../../lib/usePref'
import { useTheme } from '../../theme/useTheme'

const FIELD =
  'mt-1.5 w-full rounded-md border border-border bg-bg px-3 py-2 text-fg focus:border-accent focus:outline-none'
const asName = (v: unknown) => (typeof v === 'string' ? v : '')

/** A name and the code an authenticator app shows for it, once a day (spec §10.6). The name last
 * signed in with here is filled in, and the code is then the only thing to type. */
export function SignIn() {
  useTheme() // the page's colours, as last chosen here
  const [known, remember] = usePref('tradedisha.userName', asName)
  const [name, setName] = useState(known)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const nameBox = useRef<HTMLInputElement>(null)
  const codeBox = useRef<HTMLInputElement>(null)

  useEffect(() => {
    document.title = 'TradeDisha · Sign in'
    ;(nameBox.current?.value ? codeBox : nameBox).current?.focus()
  }, [])

  const submit = async () => {
    setBusy(true)
    setError(null)
    const refused = await signIn(name, code)
    if (refused === null) {
      remember(name.trim())
      page.restart()
      return
    }
    setBusy(false)
    setError(refused)
    setCode('')
    codeBox.current?.focus()
  }

  return (
    <main className="flex h-full items-center justify-center overflow-auto p-4 text-[15px]">
      <form
        aria-labelledby="sign-in"
        className="w-full max-w-sm rounded-xl border border-border bg-bg-elev p-8 shadow-2xl"
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <p className="font-semibold tracking-wide text-fg-muted">TradeDisha</p>
        <h1 id="sign-in" className="mt-1 text-2xl font-semibold tracking-tight">
          Sign in
        </h1>
        <label className="mt-6 block font-medium">
          Name
          <input
            ref={nameBox}
            className={FIELD}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            value={name}
            onChange={(e) => {
              setName(e.target.value)
            }}
          />
        </label>
        <label className="mt-4 block font-medium">
          Code from your authenticator app
          <input
            ref={codeBox}
            className={`${FIELD} text-center font-mono text-xl tracking-[0.3em]`}
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(e) => {
              setCode(e.target.value.replace(/\D/g, '').slice(0, 6))
            }}
          />
        </label>
        {error ? (
          <p role="alert" className="mt-4 text-bear">
            {error}
          </p>
        ) : null}
        <button
          type="submit"
          disabled={busy || name.trim() === '' || code.length !== 6}
          className="mt-6 w-full rounded-md border border-accent bg-accent px-4 py-2 font-semibold text-bg hover:brightness-110 disabled:border-border disabled:bg-transparent disabled:text-fg-muted disabled:brightness-100"
        >
          Sign in
        </button>
        <p className="mt-4 text-sm text-fg-muted">It lasts until midnight IST.</p>
      </form>
    </main>
  )
}
