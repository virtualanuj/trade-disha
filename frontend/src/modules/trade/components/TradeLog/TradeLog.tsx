import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import { closePaperTrade, fetchPaperTradeDetail, fetchPaperTrades } from '../../api'
import type { JournalQuery } from '../../api'
import type { OutcomeOut, SignalOut } from '../../../../core/api/types'
import type {
  ExitReason,
  FillQuality,
  HintChangeOut,
  LevelChangeOut,
  MarkOut,
  PaperTradeDetailOut,
  PaperTradeOut,
} from '../../types'
import {
  directionLabel,
  instrumentLabel,
  isFuture,
  instrumentName,
  isLong,
  sideTag,
} from '../../../../core/lib/direction'
import {
  fmtDate,
  fmtDuration,
  fmtIstTime,
  fmtMoney,
  fmtPrice,
  fmtRupees,
  fmtSigned,
  pnlColour,
} from '../../../../core/lib/format'
import { moneyIn } from '../../lib/money'
import { basisOf, levelPnl } from '../../lib/pnl'
import { biasFromSignal } from '../../../../core/lib/signalBias'
import { useInFlight } from '../../lib/useInFlight'
import { usePref } from '../../../../core/lib/usePref'
import {
  HINT_BADGE,
  HINT_STYLE,
  HINT_TEXT,
  QUALITY_TEXT,
  REASON_TEXT,
  timeOn,
} from '../../lib/tradeText'
import { ConfigVersionChip } from '../../../../core/components/ConfigVersionChip/ConfigVersionChip'
import { EvidenceTable } from '../../../../core/components/EvidenceTable/EvidenceTable'
import { Charges } from '../Charges/Charges'
import { LevelsEditor } from '../LevelsEditor/LevelsEditor'
import { ManualBadge } from '../OpenTrades/OpenTrades'
import { CarryBadge, ProductSwitch } from '../Product/Product'
import { TradeChartButton } from '../TradeChartButton/TradeChartButton'
import { TradeHint } from '../TradeHint/TradeHint'
import { TradeSummary } from '../TradeSummary/TradeSummary'

const TABLE_OPEN_KEY = 'tradedisha.tradeTableOpen'
/** the table starts open: only a stored `false` folds it */
const asOpenByDefault = (v: unknown): boolean => v !== false

/** an open trade's rows: tinted, with the accent down their left edge, so they stand out */
const OPEN_ROW = 'bg-accent/5'
const OPEN_EDGE = 'border-l-2 border-l-accent pl-1'
/** the same edge, unseen, on every other first cell, so the columns stay in line */
const NO_EDGE = 'border-l-2 border-l-transparent pl-1'

/** a pulsing dot: this trade is live, its price and P&L still moving */
function LiveDot() {
  return (
    <span className="relative mr-1 inline-flex h-2 w-2 shrink-0 align-middle" aria-hidden="true">
      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-accent opacity-60 motion-reduce:hidden" />
      <span className="relative inline-flex h-2 w-2 rounded-full bg-accent" />
    </span>
  )
}

/** trade, qty, in, out, entry, exit, reason, held, net, and the Close button */
const COLUMNS = 10

const RULE_TEXT: Record<SignalOut['entry_mode'], string> = {
  minute_close: 'minute close',
  trigger: 'order-flow trigger',
}

const RESULT_TEXT: Record<OutcomeOut['result'], { text: string; cls: string }> = {
  open: { text: 'still following', cls: 'text-fg-muted' },
  target: { text: 'target first', cls: 'text-bull' },
  stop: { text: 'stop first', cls: 'text-bear' },
  neither: { text: 'neither', cls: 'text-fg-muted' },
}

type Detail =
  | { kind: 'loading' }
  | { kind: 'ok'; detail: PaperTradeDetailOut }
  | { kind: 'error'; text: string }

interface Props {
  /** the indices and metals to filter by */
  markets: string[]
  /** bumps when a trade changes, so the page refetches */
  revision: number
  /**
   * the socket's copies of open and today's trades: newer than the page's fetch, so an open
   * trade's price and P&L tick, and a close shows before the refetch lands
   */
  latest?: PaperTradeOut[]
  /** for how long an open trade has been held */
  now: number
  load?: (q: JournalQuery, signal: AbortSignal) => Promise<PaperTradeOut[]>
  loadDetail?: (tradeId: string, signal?: AbortSignal) => Promise<PaperTradeDetailOut>
  /** closes an open trade at the current price; rejects with the server's reason */
  onClose?: (tradeId: string) => Promise<unknown>
  /** why a trade cannot be closed right now (its market has no live price), or null */
  closeBlock?: ((t: PaperTradeOut) => string | null) | undefined
  /** changes an open trade's target and stop; rejects with the server's reason (E23) */
  saveLevels?: (tradeId: string, target: number, stop: number) => Promise<unknown>
}

/**
 * Executed paper trades (E19): the open ones at the current price, then closed trades by
 * day; each opens to its levels and fills, the signal it was taken on, what the instrument
 * did after it, and the evidence then. The summary heads the table, worked out from the
 * rows it shows (E26).
 */
export function TradeLog({
  markets,
  revision,
  latest = [],
  now,
  load = fetchPaperTrades,
  loadDetail = fetchPaperTradeDetail,
  onClose = closePaperTrade,
  closeBlock,
  saveLevels,
}: Props) {
  const [market, setMarket] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [reason, setReason] = useState<ExitReason | ''>('')
  const [quality, setQuality] = useState<FillQuality | ''>('')
  const [trades, setTrades] = useState<PaperTradeOut[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set())
  const [details, setDetails] = useState<Partial<Record<string, Detail>>>({})
  /** the trade being closed, and why the last close was refused */
  const { busy: closing, errors: closeErrors, run } = useInFlight()
  /** aborts detail fetches still running when the page goes away */
  const detailCtl = useRef<AbortController | null>(null)

  useEffect(() => {
    const ctl = new AbortController()
    detailCtl.current = ctl
    return () => {
      ctl.abort()
    }
  }, [])

  useEffect(() => {
    const ctl = new AbortController()
    load({ index: market, from, to }, ctl.signal)
      .then((t) => {
        setTrades(t)
        setError(null)
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : 'failed to load')
      })
    return () => {
      ctl.abort()
    }
  }, [market, from, to, revision, load])

  /** `quiet`: a refresh of a detail on screen, which stays shown while it loads or fails */
  const fetchDetail = useCallback(
    (id: string, quiet = false) => {
      const signal = detailCtl.current?.signal
      if (!quiet) setDetails((d) => ({ ...d, [id]: { kind: 'loading' } }))
      loadDetail(id, signal)
        .then((detail) => {
          setDetails((d) => ({ ...d, [id]: { kind: 'ok', detail } }))
        })
        .catch((e: unknown) => {
          if (signal?.aborted || quiet) return
          const text = e instanceof Error ? e.message : 'failed to load'
          setDetails((d) => ({ ...d, [id]: { kind: 'error', text } }))
        })
    },
    [loadDetail],
  )

  /** stable between toggles, so the memoised rows skip the clock's re-renders */
  const toggle = useCallback(
    (id: string) => {
      const opening = !expanded.has(id)
      setExpanded((s) => {
        const next = new Set(s)
        if (opening) next.add(id)
        else next.delete(id)
        return next
      })
      const known = details[id]
      if (!opening) return
      if (known === undefined || known.kind === 'error') fetchDetail(id)
      // what the option did next is scored after the signal: fetch it again until final
      // and so is an open trade's list of evening settlements
      else if (
        known.kind === 'ok' &&
        (known.detail.signal?.outcome?.final === false || known.detail.trade.status === 'open')
      )
        fetchDetail(id, true)
    },
    [expanded, details, fetchDetail],
  )

  /** the server says which trades match; the socket's copy of each is the newer one */
  const current = useMemo(() => {
    const byId = new Map(latest.map((t) => [t.id, t]))
    return (trades ?? []).map((t) => byId.get(t.id) ?? t)
  }, [trades, latest])
  /** exit reason and fill are narrowed here, and only a closed trade has either */
  const exitFilter = reason !== '' || quality !== ''
  const openRows = useMemo(
    () =>
      exitFilter
        ? []
        : current.filter((t) => t.status === 'open').sort((a, b) => b.entry_ts - a.entry_ts),
    [current, exitFilter],
  )
  const days = useMemo(
    () =>
      byDay(
        current.filter(
          (t) =>
            t.status === 'closed' &&
            (reason === '' || t.exit_reason === reason) &&
            (quality === '' || t.exit_fill_quality === quality),
        ),
      ),
    [current, reason, quality],
  )

  /** the socket's paper_trade frame then moves the row; the revision refetches the list */
  const close = useCallback(
    (id: string) => {
      run(id, () => onClose(id), 'could not close')
    },
    [onClose, run],
  )
  const refused = openRows.filter((t) => closeErrors[t.id] !== undefined)

  const rowsOf = (list: PaperTradeOut[]) =>
    list.map((t) => (
      <TradeRows
        key={t.id}
        t={t}
        // only an open trade shows time passing; a closed row keeps equal props and is skipped
        now={t.status === 'open' ? now : 0}
        open={expanded.has(t.id)}
        detail={details[t.id]}
        onToggle={toggle}
        onRetry={fetchDetail}
        closing={closing.has(t.id)}
        closeBlock={t.status === 'open' ? (closeBlock?.(t) ?? null) : null}
        onClose={close}
        saveLevels={saveLevels}
      />
    ))

  /** the table can be folded away, leaving the filters and the summary; remembered here */
  const [tableOpen, setTableOpen] = usePref(TABLE_OPEN_KEY, asOpenByDefault)

  /** every row the table shows, after all the filters: what the summary is worked out from */
  const shown = useMemo(() => [...openRows, ...days.flatMap((d) => d.trades)], [openRows, days])

  const field = 'rounded border border-border bg-bg px-2 py-1 text-fg'
  return (
    <section
      className="flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-4 text-xs"
      data-testid="trade-log"
    >
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-fg-muted">
          Market
          <select
            className={field}
            value={market}
            onChange={(e) => {
              setMarket(e.target.value)
            }}
          >
            <option value="">All</option>
            {markets.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-fg-muted">
          From
          <input
            type="date"
            className={field}
            value={from}
            onChange={(e) => {
              setFrom(e.target.value)
            }}
          />
        </label>
        <label className="flex flex-col gap-1 text-fg-muted">
          To
          <input
            type="date"
            className={field}
            value={to}
            onChange={(e) => {
              setTo(e.target.value)
            }}
          />
        </label>
        <label className="flex flex-col gap-1 text-fg-muted">
          Exit
          <select
            className={field}
            value={reason}
            onChange={(e) => {
              setReason(e.target.value as ExitReason | '')
            }}
          >
            <option value="">Any</option>
            {Object.entries(REASON_TEXT).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-fg-muted">
          Fill
          <select
            className={field}
            value={quality}
            onChange={(e) => {
              setQuality(e.target.value as FillQuality | '')
            }}
          >
            <option value="">Any</option>
            <option value="live">Live</option>
            <option value="after_gap">After gap</option>
            <option value="stale">Stale price</option>
          </select>
        </label>
      </div>

      {error ? (
        <div className="text-bear" role="alert">
          Could not load the trades: {error}
        </div>
      ) : null}
      {refused.map((t) => (
        <div key={t.id} className="text-bear" role="alert">
          Not closed: {closeErrors[t.id]}{' '}
          <span className="text-fg-muted">
            ({t.index} {instrumentLabel(t)})
          </span>
        </div>
      ))}

      <div className="flex flex-col gap-3 rounded border border-border bg-bg-elev p-3">
        <TradeSummary trades={shown} />
        <div className={shown.length ? 'border-t border-border/60 pt-3' : ''}>
          <button
            type="button"
            className="flex items-center gap-1 font-sans text-fg-muted hover:text-fg"
            aria-expanded={tableOpen}
            aria-controls="trade-table"
            onClick={() => {
              setTableOpen(!tableOpen)
            }}
            data-testid="trade-table-toggle"
          >
            <span aria-hidden="true" className="w-3">
              {tableOpen ? '▾' : '▸'}
            </span>
            {tableOpen ? 'Hide' : 'Show'} the trades
            {trades ? ` (${String(shown.length)})` : ''}
          </button>
        </div>
        {!tableOpen ? null : days.length === 0 && openRows.length === 0 ? (
          <div className="text-fg-muted">{trades ? 'No paper trades match.' : 'Loading…'}</div>
        ) : (
          <div className="overflow-x-auto" id="trade-table">
            <table className="w-full font-mono whitespace-nowrap">
              <thead className="text-fg-muted">
                <tr className="h-6 font-sans">
                  <th className={`text-left font-normal ${NO_EDGE}`}>Trade</th>
                  <th className="text-right font-normal">Qty</th>
                  <th className="text-right font-normal">In</th>
                  <th className="text-right font-normal">Out</th>
                  <th className="text-right font-normal">Entry</th>
                  <th className="text-right font-normal">Exit</th>
                  <th className="pl-3 text-left font-normal">Reason</th>
                  <th className="text-right font-normal">Held</th>
                  <th className="text-right font-normal">Net</th>
                  <th />
                </tr>
              </thead>
              {openRows.length > 0 ? (
                <tbody>
                  <OpenRow trades={openRows} />
                  {rowsOf(openRows)}
                </tbody>
              ) : null}
              {days.map((d) => (
                <tbody key={d.day}>
                  <DayRow day={d.day} trades={d.trades} />
                  {rowsOf(d.trades)}
                </tbody>
              ))}
            </table>
          </div>
        )}
      </div>
    </section>
  )
}

/** Trades by their IST entry day, newest day and newest trade first. */
function byDay(trades: PaperTradeOut[]): { day: string; trades: PaperTradeOut[] }[] {
  const sorted = [...trades].sort((a, b) => b.entry_ts - a.entry_ts)
  const out: { day: string; trades: PaperTradeOut[] }[] = []
  for (const t of sorted) {
    const day = fmtDate(t.entry_ts)
    const last = out[out.length - 1]
    if (last?.day === day) last.trades.push(t)
    else out.push({ day, trades: [t] })
  }
  return out
}

/** a closed day's heading: its count, won and lost (a zero net counts as lost), and its net */
function DayRow({ day, trades }: { day: string; trades: PaperTradeOut[] }) {
  const net = trades.reduce((sum, t) => sum + (t.net ?? 0), 0)
  const won = trades.filter((t) => (t.net ?? 0) > 0).length
  const n = trades.length
  return (
    <tr className="h-8 border-t border-border bg-bg-row/40 font-sans" data-testid={`day-${day}`}>
      <td colSpan={COLUMNS - 2} className={`font-semibold ${NO_EDGE}`}>
        {day}
        <span className="ml-3 font-normal text-fg-muted">
          {n} trade{n === 1 ? '' : 's'} · {won} won · {n - won} lost
        </span>
      </td>
      <td className={`text-right font-mono font-semibold ${pnlColour(net)}`}>{fmtMoney(net)}</td>
      <td />
    </tr>
  )
}

/** The open trades' heading: how many, and their net so far at the current price. */
function OpenRow({ trades }: { trades: PaperTradeOut[] }) {
  const net = trades.reduce((sum, t) => sum + (t.live_net ?? 0), 0)
  const n = trades.length
  return (
    <tr className="h-8 border-t border-border bg-accent/15 font-sans" data-testid="open-group">
      <td colSpan={COLUMNS - 2} className={`font-semibold text-accent ${OPEN_EDGE}`}>
        <LiveDot />
        Open now
        <span className="ml-3 font-normal text-fg-muted">
          {n} trade{n === 1 ? '' : 's'} · unrealised, at the current price
        </span>
      </td>
      <td className={`text-right font-mono font-semibold ${pnlColour(net)}`}>{fmtMoney(net)}</td>
      <td />
    </tr>
  )
}

/** Net P&L: realised once closed, at the current price while open. */
function netOf(t: PaperTradeOut): number | null {
  return t.status === 'open' ? t.live_net : t.net
}

/** time held: to `now` while open, to the exit once closed; null if a closed one has no exit */
function heldMs(t: PaperTradeOut, now: number): number | null {
  if (t.status === 'open') return now - t.entry_ts
  return t.exit_ts == null ? null : t.exit_ts - t.entry_ts
}

const TradeRows = memo(function TradeRows({
  t,
  now,
  open,
  detail,
  onToggle,
  onRetry,
  closing,
  closeBlock,
  onClose,
  saveLevels,
}: {
  t: PaperTradeOut
  now: number
  open: boolean
  detail: Detail | undefined
  onToggle: (id: string) => void
  onRetry: (id: string) => void
  closing: boolean
  closeBlock: string | null
  onClose: (id: string) => void
  saveLevels: ((tradeId: string, target: number, stop: number) => Promise<unknown>) | undefined
}) {
  const live = t.status === 'open'
  const net = netOf(t)
  const badge =
    t.exit_fill_quality && t.exit_fill_quality !== 'live' ? QUALITY_TEXT[t.exit_fill_quality] : null
  const panelId = `trade-detail-${t.id}`
  const [editing, setEditing] = useState(false)
  return (
    <>
      <tr
        className={`h-7 border-t border-border/60 ${live ? OPEN_ROW : ''}`}
        data-testid={`trade-${t.id}`}
        data-open={live ? 'true' : undefined}
      >
        <td className={live ? OPEN_EDGE : NO_EDGE}>
          <button
            type="button"
            className="flex items-center gap-1 hover:underline"
            aria-expanded={open}
            aria-controls={open ? panelId : undefined}
            onClick={() => {
              onToggle(t.id)
            }}
            data-testid={`trade-toggle-${t.id}`}
            title={open ? 'Hide the details' : 'Show the details'}
          >
            <span aria-hidden="true" className="w-3 text-fg-muted">
              {open ? '▾' : '▸'}
            </span>
            {live ? <LiveDot /> : null}
            {t.index} {instrumentName(t)} <SideTag direction={t.direction} />
          </button>
        </td>
        <td className="text-right">{t.qty}</td>
        <td className="pl-1.5 text-right">{timeOn(t.entry_ts, live ? now : t.entry_ts)}</td>
        <td className="pl-1.5 text-right">
          {t.exit_ts == null ? '—' : timeOn(t.exit_ts, t.entry_ts)}
        </td>
        <td className="pl-1.5 text-right">{fmtPrice(t.entry_price)}</td>
        <td className={`pl-1.5 text-right ${live ? 'text-fg-muted' : ''}`}>
          {live ? <span title="The price now">{fmtPrice(t.ltp)}</span> : fmtPrice(t.exit_price)}
        </td>
        <td className="pl-3 font-sans">
          {live ? (
            <span className="text-accent">open</span>
          ) : (
            ((t.exit_reason && REASON_TEXT[t.exit_reason]) ?? '—')
          )}
          {t.manual ? <ManualBadge /> : null}
          <CarryBadge trade={t} />
          <TradeHint trade={t} />
          {badge ? (
            <span className="ml-2 rounded bg-warn/20 px-1 text-warn" title={badge.title}>
              {badge.label}
              {t.exit_price_age_ms != null ? ` ${fmtDuration(t.exit_price_age_ms)} old` : ''}
            </span>
          ) : null}
        </td>
        <td className="text-right text-fg-muted">{fmtDuration(heldMs(t, now))}</td>
        <td
          className={`text-right ${pnlColour(net)}`}
          title={live ? 'So far, at the current price' : undefined}
        >
          {fmtMoney(net)}
        </td>
        <td className="whitespace-nowrap pl-3 text-right font-sans">
          <TradeChartButton trade={t} />
          {live ? <ProductSwitch trade={t} /> : null}
          {live ? (
            <button
              type="button"
              className="mr-1 rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg disabled:opacity-50"
              disabled={closeBlock !== null}
              aria-expanded={editing}
              title={closeBlock ?? 'Change the target and stop'}
              onClick={() => {
                setEditing(!editing)
              }}
            >
              Levels
            </button>
          ) : null}
          {live ? (
            <button
              type="button"
              className="rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg disabled:opacity-50"
              disabled={closeBlock !== null || closing}
              title={closeBlock ?? 'Close at the current price'}
              onClick={() => {
                onClose(t.id)
              }}
            >
              {closing ? 'Closing…' : 'Close'}
            </button>
          ) : null}
        </td>
      </tr>
      {live && editing ? (
        <tr className={OPEN_ROW}>
          <td colSpan={COLUMNS} className={`font-sans ${OPEN_EDGE}`}>
            <LevelsEditor
              trade={t}
              onDone={() => {
                setEditing(false)
                if (open) onRetry(t.id) // the detail's list of levels has grown
              }}
              {...(saveLevels ? { save: saveLevels } : {})}
            />
          </td>
        </tr>
      ) : null}
      {open ? (
        <tr className={live ? OPEN_ROW : ''}>
          <td
            colSpan={COLUMNS}
            className={`pb-3 font-sans whitespace-normal ${live ? OPEN_EDGE : NO_EDGE}`}
          >
            <DetailBody
              t={t}
              now={now}
              detail={detail}
              onRetry={() => {
                onRetry(t.id)
              }}
              panelId={panelId}
            />
          </td>
        </tr>
      ) : null}
    </>
  )
})

/**
 * A trade's opened detail: loading, an error with a retry, or the trade, the signal behind
 * it and what followed, the level changes and the evidence when it fired.
 */
function DetailBody({
  t,
  now,
  detail,
  onRetry,
  panelId,
}: {
  t: PaperTradeOut
  now: number
  detail: Detail | undefined
  onRetry: () => void
  panelId: string
}) {
  if (detail === undefined || detail.kind === 'loading') {
    return <div className="px-4 py-2 text-fg-muted">Loading…</div>
  }
  if (detail.kind === 'error') {
    return (
      <div className="flex items-center gap-3 px-4 py-2 text-bear" role="alert">
        Could not load the trade: {detail.text}
        <button
          type="button"
          className="rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg"
          onClick={onRetry}
        >
          Try again
        </button>
      </div>
    )
  }
  // the row's trade, not the fetched copy: it carries the live price while the trade is open
  const signal = detail.detail.signal
  const levels = detail.detail.levels
  const hints = detail.detail.hints
  const marks = detail.detail.marks
  return (
    <div
      id={panelId}
      className="mt-1 flex flex-col gap-4 rounded border border-border bg-bg p-3"
      data-testid={panelId}
    >
      <div className="grid gap-4 md:grid-cols-3">
        <TradeFacts t={t} now={now} />
        {signal ? (
          <>
            <SignalFacts s={signal} />
            <OutcomeFacts s={signal} />
          </>
        ) : t.manual ? (
          <p className="text-fg-muted md:col-span-2">
            Opened by hand: no signal is behind this trade.
          </p>
        ) : (
          <p className="text-fg-muted md:col-span-2">The signal for this trade was not found.</p>
        )}
      </div>
      {marks.length > 0 ? <Evenings marks={marks} /> : null}
      {levels.length > 1 ? <LevelHistory levels={levels} /> : null}
      {hints.length > 0 ? <HintHistory hints={hints} /> : null}
      {signal ? (
        <div>
          <Heading>Evidence when it fired</Heading>
          <EvidenceTable bias={biasFromSignal(signal)} />
        </div>
      ) : null}
    </div>
  )
}

/** A future held overnight: what each evening paid in or took out (spec §8.10). */
function Evenings({ marks }: { marks: MarkOut[] }) {
  return (
    <div data-testid="evenings">
      <Heading>Evening settlements</Heading>
      <table className="font-mono">
        <thead className="font-sans text-fg-muted">
          <tr>
            <th className="pr-4 text-left font-normal">Day</th>
            <th className="pr-4 text-right font-normal">Closing price</th>
            <th className="pr-4 text-right font-normal">Settled</th>
            <th className="text-left font-normal">Paid</th>
          </tr>
        </thead>
        <tbody>
          {marks.map((m) => {
            const amount = m.cash + m.arriving
            return (
              <tr key={m.day}>
                <td className="pr-4">{fmtDate(m.day)}</td>
                <td className="pr-4 text-right">{fmtPrice(m.price)}</td>
                <td className={`pr-4 text-right ${pnlColour(amount)}`}>{fmtMoney(amount)}</td>
                <td className="font-sans text-fg-muted">
                  {m.arrives_on ? `into the bank on ${fmtDate(m.arrives_on)}` : 'that evening'}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Every set of levels the trade has had, when it has been changed (E23). */
function LevelHistory({ levels }: { levels: LevelChangeOut[] }) {
  return (
    <div data-testid="level-history">
      <Heading>Target and stop</Heading>
      <table className="font-mono">
        <thead className="font-sans text-fg-muted">
          <tr>
            <th className="pr-4 text-left font-normal">Set</th>
            <th className="pr-4 text-left font-normal">At</th>
            <th className="pr-4 text-right font-normal">Price then</th>
            <th className="pr-4 text-right font-normal">Target</th>
            <th className="text-right font-normal">Stop</th>
          </tr>
        </thead>
        <tbody>
          {levels.map((lv, i) => (
            <tr key={`${String(lv.ts)}-${String(i)}`}>
              <td className="pr-4 font-sans">{lv.source === 'entry' ? 'at entry' : 'changed'}</td>
              <td className="pr-4">{fmtIstTime(lv.ts)}</td>
              <td className="pr-4 text-right">{fmtPrice(lv.ltp)}</td>
              <td className="pr-4 text-right text-bull">{fmtPrice(lv.target)}</td>
              <td className="text-right text-bear">{fmtPrice(lv.stop)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Every hint the trade has had (E64), oldest first. */
function HintHistory({ hints }: { hints: HintChangeOut[] }) {
  return (
    <div data-testid="hint-history">
      <Heading>Hints</Heading>
      <table className="font-mono">
        <thead className="font-sans text-fg-muted">
          <tr>
            <th className="pr-4 text-left font-normal">At</th>
            <th className="pr-4 text-right font-normal">Price then</th>
            <th className="pr-4 text-left font-normal">Hint</th>
            <th className="text-left font-normal">Why</th>
          </tr>
        </thead>
        <tbody>
          {hints.map((h, i) => (
            <tr key={`${String(h.ts)}-${String(i)}`}>
              <td className="pr-4">{fmtIstTime(h.ts)}</td>
              <td className="pr-4 text-right">{fmtPrice(h.price)}</td>
              <td className="pr-4 font-sans">
                <span className={`${HINT_BADGE} ${HINT_STYLE[h.hint]}`}>{HINT_TEXT[h.hint]}</span>
              </td>
              <td className="font-sans">{h.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** call, put, long or short, in one neutral style: the word tells the side, not a colour */
function SideTag({ direction }: { direction: PaperTradeOut['direction'] }) {
  return (
    <span
      className="rounded border border-border px-1 font-sans text-[10px] uppercase tracking-wide text-fg-muted"
      data-testid="side-tag"
    >
      {sideTag(direction)}
    </span>
  )
}

/** a detail column's small caps caption */
function Heading({ children }: { children: ReactNode }) {
  return <div className="mb-1 text-[10px] uppercase tracking-wide text-fg-muted">{children}</div>
}

/** one term–value line of a detail list; `title` is the term's hover help */
function Fact({
  id,
  label,
  title,
  children,
}: {
  id: string
  label: string
  title?: string
  children: ReactNode
}) {
  return (
    <div className="flex h-6 items-baseline justify-between gap-3" data-testid={`fact-${id}`}>
      <dt className="text-fg-muted" title={title}>
        {label}
      </dt>
      <dd className="text-right font-mono">{children}</dd>
    </div>
  )
}

/** Price risked and gained per unit: a bought option or future gains upwards, a short downwards. */
function riskReward(t: PaperTradeOut): { risk: number; reward: number } {
  const up = directionLabel(t.direction) === 'BUY'
  const risk = up ? t.entry_price - t.stop_price : t.stop_price - t.entry_price
  const reward = up ? t.target_price - t.entry_price : t.entry_price - t.target_price
  return { risk, reward }
}

/** the trade itself: slippage, levels and what they risk, the exit or price now, net and R */
function TradeFacts({ t, now }: { t: PaperTradeOut; now: number }) {
  const { risk, reward } = riskReward(t)
  const riskMoney = risk * t.qty
  const atLevels = levelPnl(basisOf(t), t.target_price, t.stop_price)
  const live = t.status === 'open'
  const net = netOf(t)
  const gross = live ? t.live_gross : t.gross
  const badge =
    t.exit_fill_quality && t.exit_fill_quality !== 'live' ? QUALITY_TEXT[t.exit_fill_quality] : null
  return (
    <div>
      <Heading>Trade</Heading>
      <div className="mb-1 font-mono text-fg-muted">{t.trading_symbol}</div>
      <dl>
        <Fact
          id="fill"
          label={t.manual ? 'Ticket → fill' : 'Signal → fill'}
          title={
            t.manual
              ? 'Fill minus the price the ticket showed is the slippage'
              : 'Fill minus signal price is the slippage'
          }
        >
          {fmtPrice(t.signal_entry)} → {fmtPrice(t.entry_price)}
          <span className="ml-2 text-fg-muted">{fmtSigned(t.slippage, 2)}</span>
        </Fact>
        <Fact id="levels" label={t.levels_edited ? 'Target / stop (changed)' : 'Target / stop'}>
          <span className="text-bull">{fmtPrice(t.target_price)}</span>
          {' / '}
          <span className="text-bear">{fmtPrice(t.stop_price)}</span>
        </Fact>
        <Fact id="rr" label="Risk : reward" title="From the fill to the stop, and to the target">
          {risk > 0 ? `1 : ${(reward / risk).toFixed(1)}` : '—'}
        </Fact>
        <Fact
          id="level-pnl"
          label="Net at target / stop"
          title="Net P&L, after charges, had it closed at its target or at its stop"
        >
          <span className={pnlColour(atLevels.target)}>{fmtMoney(atLevels.target)}</span>
          {' / '}
          <span className={pnlColour(atLevels.stop)}>{fmtMoney(atLevels.stop)}</span>
        </Fact>
        {live ? (
          <Fact id="exit" label="Now" title="The last price; the trade is still open">
            {fmtPrice(t.ltp)}
            {t.ltp_ts != null ? <span className="ml-2">{fmtIstTime(t.ltp_ts)}</span> : null}
            <span className="ml-2 font-sans text-accent">open</span>
          </Fact>
        ) : (
          <Fact id="exit" label="Exit">
            {fmtPrice(t.exit_price)}
            {t.exit_ts != null ? <span className="ml-2">{fmtIstTime(t.exit_ts)}</span> : null}
            <span className="ml-2 font-sans">
              {(t.exit_reason && REASON_TEXT[t.exit_reason]) ?? '—'}
            </span>
          </Fact>
        )}
        {badge ? (
          <Fact id="quality" label="Exit price" title={badge.title}>
            <span className="text-warn">
              {badge.label}
              {t.exit_price_age_ms != null ? `, ${fmtDuration(t.exit_price_age_ms)} old` : ''}
            </span>
          </Fact>
        ) : null}
        {t.hint ? (
          <Fact
            id="hint"
            label={live ? 'Hint' : 'Hint at close'}
            title="Advice only: nothing is closed for you"
          >
            <span className={`${HINT_BADGE} ${HINT_STYLE[t.hint]}`}>{HINT_TEXT[t.hint]}</span>
            <span className="ml-2 font-sans text-fg-muted">{t.hint_reason}</span>
          </Fact>
        ) : null}
        {t.first_exit_hint ? (
          <Fact
            id="first-exit-hint"
            label={`First ${HINT_TEXT[t.first_exit_hint].toLowerCase()}`}
            title="The first Book profit or Cut loss hint: its time and price, and the net had the trade closed then"
          >
            {t.first_exit_hint_ts != null ? fmtIstTime(t.first_exit_hint_ts) : ''}{' '}
            {fmtPrice(t.first_exit_hint_price)}{' '}
            <span className={pnlColour(t.first_exit_hint_net)}>
              {fmtMoney(t.first_exit_hint_net)}
            </span>
          </Fact>
        ) : null}
        <Fact
          id="product"
          label="Type"
          title="Intraday: squared off the same day. Carry: held overnight, until its contract ends at the latest"
        >
          <span className="font-sans">{t.product === 'CARRY' ? 'Carry' : 'Intraday'}</span>
          {live && t.last_day ? (
            <span className="ml-2 text-fg-muted">until {fmtDate(t.last_day)}</span>
          ) : null}
        </Fact>
        <Fact id="held" label={live ? 'Held so far' : 'Held'}>
          {fmtDuration(heldMs(t, now))}
        </Fact>
        <Fact id="gross" label="Gross">
          <span className={pnlColour(gross)}>{fmtMoney(gross)}</span>
        </Fact>
        <Charges
          label={live ? 'Charges if closed now' : 'Charges paid'}
          title="Both orders: the broker's fee, the tax and the exchange's fees"
          charges={t.charges}
          total={t.cost}
          className="py-1"
        />
        <Fact id="net" label={live ? 'Net so far' : 'Net'}>
          <span className={`font-semibold ${pnlColour(net)}`}>{fmtMoney(net)}</span>
        </Fact>
        <Fact
          id="r"
          label={live ? 'Result so far in R' : 'Result in R'}
          title={`Net over the money at risk from fill to stop (${fmtRupees(riskMoney)})`}
        >
          {riskMoney > 0 && net != null ? `${fmtSigned(net / riskMoney, 1)} R` : '—'}
        </Fact>
        <Fact id="money" label={isFuture(t.direction) ? 'Margin held' : 'Premium paid'}>
          {fmtRupees(moneyIn(t))}
        </Fact>
        {t.arrives_on ? (
          <Fact
            id="arrives"
            label="Into the bank"
            title={
              isFuture(t.direction)
                ? 'The profit, the next working day; held overnight, what its evenings had not settled'
                : 'The sale money less charges, the next working day; it can buy options before then'
            }
          >
            {fmtRupees(t.arriving)} on {fmtDate(t.arrives_on)}
          </Fact>
        ) : null}
      </dl>
    </div>
  )
}

/** the signal the trade was taken on, as it stood when it fired */
function SignalFacts({ s }: { s: SignalOut }) {
  return (
    <div>
      <Heading>Signal</Heading>
      <dl>
        <Fact id="fired" label="Fired">
          {fmtIstTime(s.ts_fired)}
          <span className="ml-2 font-sans text-fg-muted">
            on the {fmtIstTime(s.minute_ts).slice(0, 5)} minute
          </span>
        </Fact>
        <Fact id="call" label="Call">
          <span className={isLong(s.direction) ? 'text-bull' : 'text-bear'}>
            {directionLabel(s.direction)} {instrumentLabel(s)}
          </span>
        </Fact>
        <Fact id="bias" label="Bias">
          {fmtSigned(s.bias, 3)} · strength {s.strength}
        </Fact>
        <Fact id="rule" label="Entry rule">
          <span className="font-sans">{RULE_TEXT[s.entry_mode]}</span>
        </Fact>
        {s.flow_score != null ? (
          <Fact id="flow" label="Order flow">
            {fmtSigned(s.flow_score, 2)}
          </Fact>
        ) : null}
        {s.spread_pct != null ? (
          <Fact id="spread" label="Spread" title="Bid-ask spread when it fired, as % of the mid">
            {s.spread_pct.toFixed(2)}%
          </Fact>
        ) : null}
        <Fact id="expiry" label="Expiry">
          {fmtDate(s.expiry)}
        </Fact>
        <Fact id="config" label="Config">
          {s.config_version == null ? '—' : <ConfigVersionChip version={s.config_version} />}
        </Fact>
      </dl>
    </div>
  )
}

/** what the signal's instrument did next, traded or not (`outcome`); null until scored */
function OutcomeFacts({ s }: { s: SignalOut }) {
  const o = s.outcome
  return (
    <div>
      <Heading>After the signal</Heading>
      {o ? (
        <dl>
          <Fact
            id="result"
            label="Reached"
            title="Whether the price touched the signal's target or stop first, traded or not"
          >
            <span className={`font-sans ${RESULT_TEXT[o.result].cls}`}>
              {RESULT_TEXT[o.result].text}
            </span>
            {o.result_ts != null && o.result !== 'neither' ? (
              <span className="ml-2">{fmtIstTime(o.result_ts)}</span>
            ) : null}
          </Fact>
          <Fact id="best" label="Best" title="Against the signal's entry price">
            {fmtPrice(o.best_price)} ({fmtSigned(o.best_pct)}%)
          </Fact>
          <Fact id="worst" label="Worst" title="Against the signal's entry price">
            {fmtPrice(o.worst_price)} ({fmtSigned(o.worst_pct)}%)
          </Fact>
          <Fact id="later" label="At 1 · 5 · 15 min">
            {fmtPrice(o.px_1m)} · {fmtPrice(o.px_5m)} · {fmtPrice(o.px_15m)}
          </Fact>
        </dl>
      ) : (
        <p className="text-fg-muted">Not scored.</p>
      )}
    </div>
  )
}
