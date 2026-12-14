import type { GateOut, PaperTradeOut, SignalOut } from '../../api/types'
import {
  countdown,
  fmtCount,
  fmtDate,
  fmtDuration,
  fmtIstTime,
  fmtMoney,
  fmtPrice,
  fmtSigned,
  pnlColour,
} from '../../lib/format'
import { directionLabel, instrumentLabel, isFuture, isLong } from '../../lib/direction'
import { useInFlight } from '../../lib/useInFlight'
import { ConfigVersionChip } from '../ConfigVersionChip/ConfigVersionChip'
import { TradeHint } from '../TradeHint/TradeHint'

const REASON_TEXT: Record<NonNullable<GateOut['reason']>, string> = {
  below_threshold: 'bias below the entry threshold',
  active_exists: 'a signal is already active',
  outside_hours: 'outside signal hours',
  feed_down: 'feed not live',
  no_price: 'no price to trade at yet',
  rearm: 'waiting for bias to re-arm',
  no_setup: 'bias too weak for a setup',
  flow_not_confirmed: 'setup in place, waiting for order flow to agree',
  spread_wide: 'setup and order flow agree, but bid-ask spread too wide',
  disabled: 'bullion signals are switched off in the config',
  event_pause: 'paused around a US data release',
}

/** notes of the `n` largest `ok` indicators pushing the signal's way (warming, partial, info out) */
function topReasons(s: SignalOut, n = 3): string[] {
  const inds = s.breakdown.indicators ?? []
  const sign = isLong(s.direction) ? 1 : -1
  return inds
    .filter((i) => i.quality === 'ok' && i.contribution * sign > 0)
    .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))
    .slice(0, n)
    .map((i) => i.note)
}

interface Props {
  signal: SignalOut | undefined
  gate: GateOut | undefined
  now: number
  /** open paper trades on this index, shown whether or not they agree with the signal */
  openTrades?: PaperTradeOut[]
  /** why a paper trade cannot be opened right now, if it cannot */
  blocked?: string | undefined
  /** opens a paper trade; rejects with the server's reason */
  onPaperTrade?: (signal: SignalOut) => Promise<unknown>
}

/**
 * The active signal of the market on screen: levels fired and live, expiry countdown, top
 * reasons, open trades it would add to, and the Paper trade button. With none, why the last
 * minute gave none. `now` is market time, for the countdown and the trades' held time.
 */
export function SignalCard({ signal, gate, now, openTrades = [], blocked, onPaperTrade }: Props) {
  const { busy: opening, errors, run } = useInFlight()
  if (!signal) {
    return (
      <div className="text-xs text-fg-muted" data-testid="signal-card">
        <div>
          No active signal
          {gate?.reason ? (
            <span>
              {' '}
              · last minute ({fmtIstTime(gate.minute_ts + 60_000)}): {REASON_TEXT[gate.reason]}
            </span>
          ) : null}
        </div>
      </div>
    )
  }
  const long = isLong(signal.direction)
  const busy = opening.has(signal.id) // tied to this signal: the card is reused across tabs
  const error = errors[signal.id]
  const remaining = countdown(signal.expires_at, now)
  const urgent = signal.expires_at - now < 60_000
  return (
    <div className="text-xs" data-testid="signal-card">
      <div className="flex items-baseline justify-between">
        <span className={`text-base font-semibold ${long ? 'text-bull' : 'text-bear'}`}>
          {directionLabel(signal.direction)} {signal.index}{' '}
          {isFuture(signal.direction) ? 'FUT' : instrumentLabel(signal)}
        </span>
        <span className="font-mono text-fg-muted">
          fired {fmtIstTime(signal.ts_fired)} · bias {signal.strength}
          {signal.config_version != null ? (
            <span className="ml-2">
              <ConfigVersionChip version={signal.config_version} />
            </span>
          ) : null}
          {signal.target_basis === 'points' ? (
            <span className="ml-2 text-warn">expiry day</span>
          ) : signal.target_basis === 'atr' ? (
            <span
              className="ml-2"
              title="Stop sized from the 1-minute ATR; target a multiple of it"
            >
              ATR levels
            </span>
          ) : null}
        </span>
      </div>
      <div className="mt-1 text-fg-muted">
        {signal.trading_symbol} · exp {fmtDate(signal.expiry)} ·{' '}
        {isFuture(signal.direction)
          ? `₹${String(signal.lot_size)} per point per lot`
          : `lot ${String(signal.lot_size)}`}
      </div>
      <div className="mt-3 flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <Levels signal={signal} />
        <Stat label="Expires in" value={remaining} cls={urgent ? 'text-warn' : ''} />
      </div>
      <div className="mt-1 text-[10px] text-fg-muted">
        {signal.entry_mode === 'trigger'
          ? `Fired at the ask · spread ${signal.spread_pct != null ? signal.spread_pct.toFixed(2) : '—'}%. `
          : ''}
        {levelsNote(signal)}
        {signal.live
          ? 'A paper trade opens at the live price with the live target and stop.'
          : 'Live levels appear with the next price.'}
      </div>
      {signal.delta_used != null ? (
        <div className="mt-1 text-[10px] text-fg-muted">
          delta {signal.delta_used.toFixed(2)} used for point conversion
        </div>
      ) : null}
      <ul className="mt-3 list-disc pl-4 text-fg-muted">
        {topReasons(signal).map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      {openTrades.length > 0 ? (
        <div
          className="mt-3 rounded border border-warn/60 bg-warn/10 p-2"
          data-testid="signal-open-trades"
        >
          <div className="font-medium text-warn">
            {openTrades.length} paper trade{openTrades.length === 1 ? '' : 's'} already open on{' '}
            {signal.index}
          </div>
          <ul className="mt-1 font-mono">
            {openTrades.map((t) => (
              <li key={t.id}>
                {instrumentLabel(t)} @ {fmtPrice(t.entry_price)} →{' '}
                <span className={pnlColour(t.live_net)}>{fmtMoney(t.live_net)}</span>{' '}
                <span className="text-fg-muted">({fmtDuration(now - t.entry_ts)})</span>
                {t.direction !== signal.direction ? (
                  <span className="ml-2 font-sans text-warn">opposite side</span>
                ) : null}
                <TradeHint trade={t} withReason />
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="mt-3 flex items-center gap-3">
        <button
          type="button"
          className="rounded border border-accent px-3 py-1 font-medium text-accent hover:bg-accent/10 disabled:opacity-50"
          disabled={!onPaperTrade || busy || blocked !== undefined}
          title={blocked ?? 'Open a paper trade at the current price. No real order is placed.'}
          onClick={() => {
            if (!onPaperTrade) return
            run(signal.id, () => onPaperTrade(signal), 'could not open')
          }}
        >
          {busy ? 'Opening…' : 'Paper trade'}
        </button>
        {signal.trade ? (
          <span
            className="font-mono text-fg-muted"
            data-testid="signal-trade"
            title={`${signal.trade.trading_symbol}: the contract and lots set in Config, Bullion`}
          >
            trades {signal.trade.contract} ×{signal.trade.lots}
          </span>
        ) : null}
        {blocked ? <span className="text-fg-muted">{blocked}</span> : null}
        {error !== undefined ? (
          <span className="text-bear" role="alert">
            Not opened: {error}
          </span>
        ) : null}
      </div>
    </div>
  )
}

/**
 * The levels the signal fired with, and the same rule applied to the price now (spec §9.2).
 * A paper trade takes the live row at its fill.
 */
function Levels({ signal }: { signal: SignalOut }) {
  const live = signal.live
  const moved = live ? live.ltp - signal.entry_price : 0
  return (
    <table className="text-xs">
      <thead>
        <tr className="text-[10px] uppercase tracking-wide text-fg-muted">
          <th className="pr-4 text-left font-normal" />
          <th className="pr-4 text-right font-normal">Entry</th>
          <th className="pr-4 text-right font-normal">Target</th>
          <th className="text-right font-normal">Stop</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {live ? (
          <tr data-testid="levels-live" className="text-sm">
            <td className="pr-4 font-sans text-[10px] uppercase tracking-wide text-fg-muted">
              Live
            </td>
            <td className="pr-4 text-right">
              {fmtPrice(live.ltp)}
              {moved !== 0 ? (
                <span className={`ml-1 text-[10px] ${pnlColour(moved)}`}>
                  {fmtSigned(moved, 2)}
                </span>
              ) : null}
            </td>
            <td className="pr-4 text-right text-bull">{fmtPrice(live.target)}</td>
            <td className="text-right text-bear">{fmtPrice(live.stop)}</td>
          </tr>
        ) : null}
        <tr data-testid="levels-fired" className={live ? 'text-fg-muted' : 'text-sm'}>
          <td className="pr-4 font-sans text-[10px] uppercase tracking-wide text-fg-muted">
            Fired
          </td>
          <td className="pr-4 text-right">{fmtPrice(signal.entry_price)}</td>
          <td className={`pr-4 text-right ${live ? '' : 'text-bull'}`}>
            {fmtPrice(signal.target_price)}
          </td>
          <td className={`text-right ${live ? '' : 'text-bear'}`}>{fmtPrice(signal.stop_price)}</td>
        </tr>
      </tbody>
    </table>
  )
}

/** a small captioned figure */
function Stat({
  label,
  value,
  sub,
  cls = '',
}: {
  label: string
  value: string
  sub?: string | undefined
  cls?: string
}) {
  return (
    <div>
      <div className="text-[10px] whitespace-nowrap uppercase tracking-wide text-fg-muted">
        {label}
      </div>
      <div className={`font-mono text-sm ${cls}`}>{value}</div>
      {sub ? <div className="text-[10px] text-fg-muted">{sub}</div> : null}
    </div>
  )
}

/** How the target and stop were set, when not a plain percentage of the entry. */
function levelsNote(s: SignalOut): string {
  const { target_points: tp, stop_points: sp } = s
  if (tp == null || sp == null) return ''
  if (s.target_basis === 'atr') {
    return isFuture(s.direction)
      ? `Stop ₹${fmtCount(Math.round(sp))}, target ₹${fmtCount(Math.round(tp))} from the entry, sized by the future's ATR. `
      : `Stop ${sp.toFixed(1)} pts, target ${tp.toFixed(1)} pts on the index, sized by its ATR. `
  }
  return `Target +${String(tp)} pts, stop -${String(sp)} pts on the index. `
}
