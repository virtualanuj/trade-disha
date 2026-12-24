import { Fragment, useState } from 'react'

import { correctHolding, dismissEvent } from '../../api'
import type { HoldingAsGiven } from '../../api'
import { fmtDate } from '../../../../core/lib/format'
import { eventResult, eventText, parseHeld } from '../../lib/shares'
import { NOT_A_NUMBER, mistyped, parseLevel } from '../../lib/ticket'
import { useInFlight } from '../../lib/useInFlight'
import type { PositionOut, ShareEventOut, ShareEventState } from '../../types'
import { LevelInput } from '../LevelsEditor/LevelsEditor'
import { FormButtons } from '../ShareOrders/ShareOrders'

export type CorrectHolding = (symbol: string, held: HoldingAsGiven) => Promise<unknown>

const BUTTON =
  'ml-1 rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg disabled:opacity-50'
const COLUMNS = 6

const STATE_TEXT: Partial<Record<ShareEventState, { label: string; title: string; cls: string }>> =
  {
    coming: {
      label: 'Coming',
      title: 'Done by itself on its ex-date, on what you hold the evening before',
      cls: 'text-accent',
    },
    applied: { label: 'Done', title: '', cls: '' },
    by_hand: {
      label: 'Waits for you',
      title: 'The app cannot work it out: correct what you hold, or dismiss it',
      cls: 'text-warn',
    },
  }

/**
 * The company events on the shares held (spec §8.13): dividends, bonuses and splits, done by
 * themselves on their ex-date, and the ones the trader has to see to, which come first.
 */
export function ShareEvents({
  events,
  holdings,
  correct = correctHolding,
  dismiss = dismissEvent,
}: {
  /** the latest ex-date first */
  events: ShareEventOut[]
  holdings: PositionOut[]
  correct?: CorrectHolding | undefined
  dismiss?: ((id: number) => Promise<unknown>) | undefined
}) {
  const [editing, setEditing] = useState<number | null>(null)
  const { busy, errors, run } = useInFlight()
  const waits = (e: ShareEventOut) => e.state === 'by_hand'
  const rows = [...events.filter(waits), ...events.filter((e) => !waits(e))]
  return (
    <div className="overflow-x-auto">
      <table className="w-full font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
        <thead className="text-fg-muted">
          <tr className="h-6 font-sans">
            <th className="text-left font-normal">Share</th>
            <th className="text-left font-normal">Event</th>
            <th
              className="text-right font-normal"
              title="From this day the share trades without it: whoever held it the evening before has it"
            >
              Ex-date
            </th>
            <th className="text-left font-normal">State</th>
            <th className="text-left font-normal">For your shares</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((e) => {
            const state = STATE_TEXT[e.state]
            const error = errors[String(e.id)]
            return (
              <Fragment key={e.id}>
                <tr className="h-7 border-t border-border/60" data-testid={`event-${String(e.id)}`}>
                  <td>{e.symbol}</td>
                  <td className="font-sans" title={e.note}>
                    {eventText(e)}
                  </td>
                  <td className="text-right">{fmtDate(e.ex_day)}</td>
                  <td className={`font-sans ${state?.cls ?? ''}`} title={state?.title}>
                    {state?.label}
                  </td>
                  <td className="font-sans whitespace-normal">{eventResult(e)}</td>
                  <td className="text-right font-sans">
                    {waits(e) ? (
                      <>
                        <button
                          type="button"
                          className={BUTTON}
                          aria-label={`Correct ${e.symbol}`}
                          aria-expanded={editing === e.id}
                          title="Set what you hold of it now"
                          onClick={() => {
                            setEditing(editing === e.id ? null : e.id)
                          }}
                        >
                          Correct
                        </button>
                        <button
                          type="button"
                          className={BUTTON}
                          aria-label={`Dismiss ${eventText(e)} of ${e.symbol}`}
                          title={
                            e.kind === 'SUSPECT'
                              ? 'It is neither: its target and stop act again, at the price now'
                              : 'Nothing to change: go on with the shares as they are'
                          }
                          disabled={busy.has(String(e.id))}
                          onClick={() => {
                            run(String(e.id), () => dismiss(e.id), 'could not dismiss it')
                          }}
                        >
                          Dismiss
                        </button>
                      </>
                    ) : null}
                  </td>
                </tr>
                {waits(e) && error !== undefined ? (
                  <tr>
                    <td colSpan={COLUMNS} className="font-sans text-bear">
                      <span role="alert">Not dismissed: {error}</span>
                    </td>
                  </tr>
                ) : null}
                {waits(e) && editing === e.id ? (
                  <tr>
                    <td colSpan={COLUMNS}>
                      <CorrectForm
                        symbol={e.symbol}
                        held={holdings.find((p) => p.symbol === e.symbol)}
                        save={correct}
                        onDone={() => {
                          setEditing(null)
                        }}
                      />
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Set what is held of a share by hand. The share can be another one: a company split in two
 * gives shares of the new one. */
export function CorrectForm({
  symbol,
  held,
  save = correctHolding,
  onDone,
}: {
  symbol: string
  /** as the app has it; undefined: none is held */
  held: PositionOut | undefined
  save?: CorrectHolding | undefined
  onDone: () => void
}) {
  const [share, setShare] = useState(symbol)
  const [qty, setQty] = useState(String(held?.qty ?? 0))
  const [average, setAverage] = useState(held ? String(held.average) : '')
  const [cash, setCash] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submit = () => {
    const n = parseHeld(qty)
    if (n === null) {
      setError('enter a whole number of shares')
      return
    }
    setBusy(true)
    setError(null)
    const given = { qty: n, average: parseLevel(average) ?? 0, cash: parseLevel(cash) ?? 0 }
    save(share.trim().toUpperCase(), given)
      .then(onDone)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'could not correct it')
      })
      .finally(() => {
        setBusy(false)
      })
  }
  return (
    <form
      noValidate
      className="flex flex-wrap items-center gap-2 py-1 font-sans"
      aria-label={`Correct ${symbol}`}
      onSubmit={(e) => {
        e.preventDefault()
        if (mistyped(e.currentTarget)) setError(NOT_A_NUMBER)
        else submit()
      }}
    >
      <label
        className="flex items-center gap-1 text-fg-muted"
        title="Another share for one that came of it, such as a company split off"
      >
        Share
        <input
          type="text"
          value={share}
          onChange={(e) => {
            setShare(e.target.value)
          }}
          className="w-28 rounded border border-border bg-bg px-1 py-0.5 font-mono text-fg uppercase"
        />
      </label>
      <LevelInput
        label="Shares held"
        hint="All you hold of it now for delivery; 0 for none"
        value={qty}
        tick={1}
        onChange={setQty}
        cls="text-fg-muted"
      />
      <LevelInput
        label="Cost of each"
        hint="What each share held cost you, on average"
        value={average}
        tick={null}
        onChange={setAverage}
        cls="text-fg-muted"
      />
      <LevelInput
        label="Cash that came"
        hint="Paid to you with it; with a minus, what you paid; empty for none"
        value={cash}
        tick={null}
        onChange={setCash}
        cls="text-fg-muted"
      />
      <FormButtons busy={busy} onCancel={onDone} />
      <span className="text-fg-muted">Its target and stop are taken off.</span>
      {error ? (
        <span className="text-bear" role="alert">
          Not changed: {error}
        </span>
      ) : null}
    </form>
  )
}
