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

/** The disclaimer in the middle of the window, two thirds of it each way, and taller in a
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
        className="flex max-h-[calc(100vh-2rem)] min-h-[67.5vh] w-[67.5vw] flex-col overflow-hidden rounded-xl border border-border bg-bg-elev shadow-2xl"
        onSubmit={(e) => {
          e.preventDefault()
          accept()
        }}
      >
        <header className="shrink-0 px-8 pt-6 pb-5">
          <div className="flex items-baseline justify-between gap-6">
            <h2 id={title} className="text-2xl font-semibold tracking-tight">
              {disclaimer.title}
            </h2>
            <span className="shrink-0 text-sm text-fg-muted">{fmtDate(disclaimer.day)}</span>
          </div>
          <p className="mt-3 rounded-md bg-accent/10 px-4 py-2.5 text-[17px] leading-normal">
            {disclaimer.intro}
          </p>
        </header>
        {/* even rows fill the panel; a short window scrolls them, the buttons staying in view */}
        <div className="flex min-h-0 flex-1 flex-col overflow-auto px-8">
          <dl className="flex flex-1 shrink-0 flex-col">
            {disclaimer.points.map((point) => (
              <div
                key={point.title}
                className="grid flex-1 grid-cols-[13rem_minmax(0,46rem)] content-center items-baseline gap-x-6 border-t border-border py-2"
              >
                <dt className="text-[17px] font-semibold">{point.title}</dt>
                <dd className="text-[17px] leading-normal">{point.text}</dd>
              </div>
            ))}
          </dl>
        </div>
        <footer className="shrink-0 border-t border-border bg-bg-row px-8 py-4">
          {error ? (
            <p role="alert" className="mb-3 text-sm text-bear">
              Not accepted: {error}
            </p>
          ) : null}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-3 text-[15px]">
            <label className="flex cursor-pointer items-center gap-2.5 py-2 font-medium">
              <input
                ref={box}
                type="checkbox"
                className="h-4 w-4 accent-accent"
                checked={read}
                onChange={(e) => {
                  setRead(e.target.checked)
                }}
              />
              I have read and accept this disclaimer
            </label>
            <button
              type="submit"
              disabled={!read || busy}
              className="rounded-md border border-accent bg-accent px-4 py-2 font-semibold text-bg hover:brightness-110 disabled:border-border disabled:bg-transparent disabled:text-fg-muted disabled:brightness-100"
            >
              Accept and continue
            </button>
            {/* apart from accepting, at the right */}
            <button
              type="button"
              className="ml-auto rounded-md border border-fg-muted/50 px-4 py-2 text-fg-muted hover:border-fg-muted hover:text-fg"
              onClick={onDecline}
            >
              I do not accept: close TradeDisha
            </button>
          </div>
        </footer>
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
