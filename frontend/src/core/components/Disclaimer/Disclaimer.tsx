import { type ReactNode, useEffect, useId, useRef, useState } from 'react'

import { acceptDisclaimer, Refused } from '../../api/client'
import type { DisclaimerOut } from '../../api/types'
import { fmtDate } from '../../lib/format'
import { useMarketStore } from '../../state/store'

/**
 * The page, covered until the day's disclaimer is accepted (spec §10.5). The server says when:
 * its hello, and a frame at midnight or once it is accepted anywhere else. Behind the cover the
 * page stays loaded and `inert`: neither the mouse nor the keyboard reaches it.
 */
export function Disclaimer({ children }: { children: ReactNode }) {
  const disclaimer = useMarketStore((s) => s.disclaimer)
  const covered = disclaimer !== null && !disclaimer.accepted
  return (
    <>
      <div className="h-full" inert={covered}>
        {children}
      </div>
      {/* a new day starts afresh, its box unticked */}
      {covered ? <Cover key={disclaimer.day} disclaimer={disclaimer} /> : null}
    </>
  )
}

/** The disclaimer over the whole window: opaque, so no price or signal shows behind it. */
function Cover({ disclaimer }: { disclaimer: DisclaimerOut }) {
  const applyDisclaimer = useMarketStore((s) => s.applyDisclaimer)
  const [read, setRead] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const title = useId()
  const box = useRef<HTMLInputElement>(null)

  useEffect(() => {
    box.current?.focus()
  }, [])

  const accept = () => {
    setBusy(true)
    setError(null)
    acceptDisclaimer()
      .then(applyDisclaimer)
      .catch((e: unknown) => {
        setError(e instanceof Refused ? e.message : 'the server did not answer; try again')
        setBusy(false)
      })
  }

  return (
    <div className="fixed inset-0 z-[60] flex overflow-auto bg-bg p-4">
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby={title}
        className="m-auto flex w-full max-w-xl flex-col gap-4 rounded border border-border bg-bg-elev p-6 text-sm shadow-xl"
        onSubmit={(e) => {
          e.preventDefault()
          accept()
        }}
      >
        <div className="flex items-baseline justify-between gap-4">
          <h2 id={title} className="text-base font-semibold">
            {disclaimer.title}
          </h2>
          <span className="shrink-0 text-xs text-fg-muted">{fmtDate(disclaimer.day)}</span>
        </div>
        <ul className="flex list-disc flex-col gap-2 pl-5">
          {disclaimer.points.map((point) => (
            <li key={point}>{point}</li>
          ))}
        </ul>
        <label className="flex items-center gap-2 font-medium">
          <input
            ref={box}
            type="checkbox"
            checked={read}
            onChange={(e) => {
              setRead(e.target.checked)
            }}
          />
          I have read this and I accept it.
        </label>
        {error ? (
          <p role="alert" className="text-bear">
            Not accepted: {error}
          </p>
        ) : null}
        <div className="flex items-center justify-between gap-4">
          <span className="text-xs text-fg-muted">
            Asked once a day. If you do not accept, close this page.
          </span>
          <button
            type="submit"
            disabled={!read || busy}
            className="shrink-0 rounded border border-accent px-3 py-1.5 font-medium text-accent hover:bg-accent/10 disabled:opacity-50"
          >
            Accept and continue
          </button>
        </div>
      </form>
    </div>
  )
}
