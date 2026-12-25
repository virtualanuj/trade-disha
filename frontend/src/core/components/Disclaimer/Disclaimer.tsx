import { type ReactNode, useEffect, useId, useRef, useState } from 'react'

import { acceptDisclaimer, Refused } from '../../api/client'
import type { DisclaimerOut } from '../../api/types'
import { fmtDate } from '../../lib/format'
import { useMarketStore } from '../../state/store'

/**
 * The page, out of use until the day's disclaimer is accepted (spec §10.5). The server says when:
 * its hello, and a frame at midnight or once it is accepted anywhere else. The page stays in
 * sight, dimmed, and is `inert`: neither the mouse nor the keyboard reaches it.
 */
export function Disclaimer({
  children,
  onDecline,
}: {
  children: ReactNode
  /** the user does not accept: the app closes */
  onDecline: () => void
}) {
  const disclaimer = useMarketStore((s) => s.disclaimer)
  const waiting = disclaimer !== null && !disclaimer.accepted
  return (
    <>
      <div className="h-full" inert={waiting}>
        {children}
      </div>
      {/* a new day starts afresh, its box unticked */}
      {waiting ? (
        <Panel key={disclaimer.day} disclaimer={disclaimer} onDecline={onDecline} />
      ) : null}
    </>
  )
}

/** The disclaimer in the middle of the window, three quarters of it each way, and taller in a
 * short window, so the last point is not out of sight. The backdrop takes every click. */
function Panel({ disclaimer, onDecline }: { disclaimer: DisclaimerOut; onDecline: () => void }) {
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
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50">
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby={title}
        className="flex h-[max(75vh,min(34rem,100vh-2rem))] w-[75vw] flex-col rounded-lg border border-border bg-bg-elev text-base shadow-2xl"
        onSubmit={(e) => {
          e.preventDefault()
          accept()
        }}
      >
        <div className="flex shrink-0 items-baseline justify-between gap-4 border-b border-border px-8 py-5">
          <h2 id={title} className="text-xl font-semibold">
            {disclaimer.title}
          </h2>
          <span className="shrink-0 text-sm text-fg-muted">{fmtDate(disclaimer.day)}</span>
        </div>
        {/* a short window scrolls the wording; the box and the buttons stay in view */}
        <div className="flex min-h-0 flex-1 overflow-auto px-8 py-5">
          <ul className="m-auto flex max-w-4xl list-disc flex-col gap-4 pl-5 leading-relaxed">
            {disclaimer.points.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </div>
        <div className="flex shrink-0 flex-col gap-4 border-t border-border px-8 py-5">
          <label className="flex items-center gap-3 font-medium">
            <input
              ref={box}
              type="checkbox"
              className="h-4 w-4"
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
          <div className="flex flex-wrap items-center justify-end gap-3">
            <span className="mr-auto text-sm text-fg-muted">Asked once a day.</span>
            <button
              type="button"
              className="rounded border border-border px-4 py-2 font-medium text-fg-muted hover:border-fg-muted hover:text-fg"
              onClick={onDecline}
            >
              I do not accept: close TradeDisha
            </button>
            <button
              type="submit"
              disabled={!read || busy}
              className="rounded border border-accent px-4 py-2 font-medium text-accent hover:bg-accent/10 disabled:opacity-50"
            >
              Accept and continue
            </button>
          </div>
        </div>
      </form>
    </div>
  )
}

/**
 * What is left when the disclaimer is not accepted. A browser lets a page close its own tab only
 * at times (one opened for it, with nowhere to go back to); where it does not, this stays, with
 * nothing of the app behind it. The server runs on: it is not this page's to stop.
 */
export function Closed() {
  useEffect(() => {
    document.title = 'TradeDisha · Closed'
    window.close()
  }, [])
  return (
    <main className="flex h-full flex-col items-center justify-center gap-4 p-8 text-center">
      <h1 className="text-xl font-semibold">TradeDisha is closed</h1>
      <p className="max-w-xl text-fg-muted">
        You did not accept today&apos;s disclaimer. You can close this tab. The server is still
        running: it goes on recording prices and looking after open paper trades.
      </p>
      <button
        type="button"
        className="rounded border border-border px-4 py-2 font-medium hover:border-accent hover:text-accent"
        onClick={() => {
          location.reload()
        }}
      >
        Open TradeDisha again
      </button>
    </main>
  )
}
