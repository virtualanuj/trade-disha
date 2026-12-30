"""Scores every signal by what its option did next. Spec §20.3.

A signal is followed from the moment it fires, whether or not anyone traded it and
whatever became of it (lapsed, reversed, traded), until the horizon or the square-off
time. The first of target or stop to be touched is the result; the best and worst prices
keep being followed to the end, so a stop that was hit just before a run to the target
shows up as exactly that.

Time comes from tick timestamps and the caller's `tick(now)`, never the wall clock, so a
day replayed at any speed scores the same as it did live.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import astuple, dataclass, fields, replace
from datetime import datetime
from typing import Any, Literal

from tradedisha.core.clock import IST, ist_to_ms, ms_to_ist
from tradedisha.core.engine.signal_common import Signal, SignalStore
from tradedisha.core.feed.bus import StampedTick
from tradedisha.nse.market.chain import LegState
from tradedisha.nse.parameters import NseParams

Result = Literal["open", "target", "stop", "neither"]

MINUTE_MS = 60_000
PRE_MOVE_MINUTES = 10
CHECKPOINTS = (("px_1m", 1), ("px_5m", 5), ("px_15m", 15))


@dataclass(frozen=True)
class Outcome:
    """What a signal's option did between firing and `end_ts`: the first of target or stop,
    the best and worst prices, and checkpoint prices. The `spot_*` moves are index points in
    the signal's favour; `final` once `end_ts` has passed."""

    signal_id: str
    end_ts: int
    result: Result
    result_ts: int | None
    best_price: float
    best_ts: int
    worst_price: float
    worst_ts: int
    px_1m: float | None = None
    px_5m: float | None = None
    px_15m: float | None = None
    spot_at_fire: float | None = None
    spot_pre_move: float | None = None
    spot_best_move: float | None = None
    final: bool = False
    # the option as the signal fired, as the feed sends it: IV a fraction, and the greeks
    # (spec §18.2); None where it sent none
    iv: float | None = None
    delta: float | None = None
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None
    rho: float | None = None

    @property
    def late_share(self) -> float | None:
        """Share of the whole favourable spot move that had already happened at firing."""
        if self.spot_pre_move is None or self.spot_best_move is None:
            return None
        before, after = max(self.spot_pre_move, 0.0), max(self.spot_best_move, 0.0)
        return before / (before + after) if before + after > 0 else None


_COLS = [f.name for f in fields(Outcome)]


class OutcomeStore:
    """The `signal_outcomes` table: one row per signal, rewritten as it is followed."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert(self, o: Outcome) -> None:
        """Write the outcome's whole row, replacing the signal's earlier one."""
        self._conn.execute(
            f"INSERT OR REPLACE INTO signal_outcomes ({', '.join(_COLS)})"
            f" VALUES ({', '.join('?' * len(_COLS))})",
            astuple(o),
        )

    def get(self, signal_id: str) -> Outcome | None:
        r = self._conn.execute(
            f"SELECT {', '.join(_COLS)} FROM signal_outcomes WHERE signal_id = ?", (signal_id,)
        ).fetchone()
        return self._row(r) if r else None

    def unfinished(self) -> list[Outcome]:
        sql = f"SELECT {', '.join(_COLS)} FROM signal_outcomes WHERE final = 0"
        return [self._row(r) for r in self._conn.execute(sql)]

    def for_signals(self, signals: Iterable[Signal]) -> dict[str, Outcome]:
        """Stored outcomes by signal id; a signal with none yet is left out."""
        out: dict[str, Outcome] = {}
        for s in signals:
            o = self.get(s.id)
            if o is not None:
                out[s.id] = o
        return out

    @staticmethod
    def _row(r: sqlite3.Row) -> Outcome:
        return Outcome(**{**{c: r[c] for c in _COLS}, "final": bool(r["final"])})


@dataclass
class _Tracked:
    signal: Signal
    outcome: Outcome
    last_ltp: float | None
    dirty: bool = False


class OutcomeTracker:
    """Follows each index signal's option and spot tick by tick until its end, keeping the
    outcome in memory and writing it when it starts, on a result, at the end and on
    `flush`. Index options only: bullion signals are never passed in."""

    def __init__(
        self,
        *,
        params: Callable[[], NseParams],
        conn: sqlite3.Connection,
        spot_keys: dict[str, str],
        spot_before: Callable[[str, int], float | None],
        leg: Callable[[Signal], LegState | None],
        on_outcome: Callable[[Outcome], None] | None = None,
        intraday_ends: Callable[[Signal], int] | None = None,
    ) -> None:
        """`intraday_ends` is when the intraday day of a signal's option ends on the day it
        fired (spec §28.1): without it, the square-off time as the parameter has it.
        `spot_keys` maps each index to its spot instrument key; `spot_before(index, ms)`
        is the spot at the last minute close by `ms`; `leg` is a signal's option in the chain
        now. Outcomes left unfinished by a restart
        are picked up again."""
        self._params = params
        self._intraday_ends = intraday_ends
        self.store = OutcomeStore(conn)
        self._spot_keys = spot_keys
        self._index_of_spot = {key: index for index, key in spot_keys.items()}
        self._spot_before = spot_before
        self._leg = leg
        self._on_outcome = on_outcome
        self._spot: dict[str, float] = {}  # index -> last spot seen
        self._open: dict[str, _Tracked] = {}
        signals = SignalStore(conn)
        for o in self.store.unfinished():
            s = signals.get(o.signal_id)
            if s is not None:
                # The price while we were down is unknown; marks wait for the next tick.
                self._open[s.id] = _Tracked(s, o, None)

    # -- inputs ----------------------------------------------------------------

    def on_signal(self, s: Signal) -> None:
        """Start following a newly fired signal. Later status changes do not matter here.
        Only a bought option is followed: the yardstick (`_sign`, `_price`) is that of an
        option against its index's spot, so a future (bullion) is never scored."""
        if s.direction not in ("BUY_CE", "BUY_PE"):
            return
        if s.status != "active" or s.id in self._open or self.store.get(s.id) is not None:
            return
        spot = self._spot.get(s.index)
        before = self._spot_before(s.index, s.ts_fired - PRE_MOVE_MINUTES * MINUTE_MS)
        sign = _sign(s)
        leg = self._leg(s)
        o = Outcome(
            signal_id=s.id,
            end_ts=self._end_ts(s),
            result="open",
            result_ts=None,
            best_price=s.entry_price,
            best_ts=s.ts_fired,
            worst_price=s.entry_price,
            worst_ts=s.ts_fired,
            spot_at_fire=spot,
            spot_pre_move=(
                round(sign * (spot - before), 2)
                if spot is not None and before is not None
                else None
            ),
            spot_best_move=0.0 if spot is not None else None,
            iv=leg.iv if leg else None,
            delta=leg.delta if leg else None,
            gamma=leg.gamma if leg else None,
            theta=leg.theta if leg else None,
            vega=leg.vega if leg else None,
            rho=leg.rho if leg else None,
        )
        self._open[s.id] = _Tracked(s, o, s.entry_price)
        self._publish(self._open[s.id])

    def on_tick(self, st: StampedTick) -> None:
        """A spot tick moves the spot figures and an option tick the prices of the signals
        on it. Checkpoints and ends due before the tick's time are settled first."""
        t = st.tick
        index = self._index_of_spot.get(t.key)
        if index is not None:
            self._spot[index] = t.ltp
        if not self._open:
            return
        self._advance(t.ts)
        for tr in self._open.values():
            if t.ts < tr.signal.ts_fired:  # stamped before the signal fired: not its future
                continue
            if t.key == tr.signal.instrument_key:
                self._price(tr, t.ltp, t.ts)
            elif index == tr.signal.index:
                self._spot_move(tr, t.ltp)

    def tick(self, now_ms: int) -> None:
        """Time passing without ticks: marks, horizon ends, and saving what has moved."""
        self._advance(now_ms)
        self.flush()

    def flush(self) -> None:
        for tr in self._open.values():
            if tr.dirty:
                self.store.upsert(tr.outcome)
                tr.dirty = False

    def get(self, signal_id: str) -> Outcome | None:
        tr = self._open.get(signal_id)
        return tr.outcome if tr is not None else self.store.get(signal_id)

    # -- rules -----------------------------------------------------------------

    def _end_ts(self, s: Signal) -> int:
        """The horizon's end, or the day's square-off of intraday trades if that is first."""
        p = self._params()
        if self._intraday_ends is not None:
            square_off = self._intraday_ends(s)
        else:
            day = ms_to_ist(s.ts_fired).date()
            square_off = ist_to_ms(datetime.combine(day, p.paper.square_off_time, tzinfo=IST))
        horizon = s.ts_fired + p.signal.outcome_horizon_minutes * MINUTE_MS
        return min(horizon, square_off) if square_off > s.ts_fired else horizon

    def _advance(self, now: int) -> None:
        """Record each checkpoint `now` has passed at the last price seen, and finish the
        outcomes whose end has come (`neither` if no target or stop was touched)."""
        for tr in list(self._open.values()):
            o = tr.outcome
            marks: dict[str, Any] = {}
            for name, minutes in CHECKPOINTS:
                due = tr.signal.ts_fired + minutes * MINUTE_MS
                # a checkpoint past the end is never marked; after a restart, none until a tick
                if (
                    tr.last_ltp is not None
                    and getattr(o, name) is None
                    and due <= min(now, o.end_ts)
                ):
                    marks[name] = tr.last_ltp
            if marks:
                tr.outcome = o = replace(o, **marks)
                tr.dirty = True
            if now >= o.end_ts:
                if o.result == "open":
                    o = replace(o, result="neither", result_ts=o.end_ts)
                tr.outcome = replace(o, final=True)
                del self._open[tr.signal.id]
                self._publish(tr)

    def _price(self, tr: _Tracked, ltp: float, ts: int) -> None:
        """An option price at `ts`: moves best and worst (a bought option, so higher is
        better) and settles the result on the first touch of target or stop. Published only
        then; otherwise saved at the next flush."""
        o = tr.outcome
        tr.last_ltp = ltp
        if ltp > o.best_price:
            o = replace(o, best_price=ltp, best_ts=ts)
        if ltp < o.worst_price:
            o = replace(o, worst_price=ltp, worst_ts=ts)
        resolved = False
        if o.result == "open":
            if ltp >= tr.signal.target_price:
                o, resolved = replace(o, result="target", result_ts=ts), True
            elif ltp <= tr.signal.stop_price:
                o, resolved = replace(o, result="stop", result_ts=ts), True
        if o is not tr.outcome:
            tr.outcome = o
            tr.dirty = True
        if resolved:
            self._publish(tr)

    def _spot_move(self, tr: _Tracked, spot: float) -> None:
        """Keep the largest spot move in the signal's favour since it fired."""
        o = tr.outcome
        if o.spot_at_fire is None or o.spot_best_move is None:
            return
        move = round(_sign(tr.signal) * (spot - o.spot_at_fire), 2)
        if move > o.spot_best_move:
            tr.outcome = replace(o, spot_best_move=move)
            tr.dirty = True

    def _publish(self, tr: _Tracked) -> None:
        self.store.upsert(tr.outcome)
        tr.dirty = False
        if self._on_outcome:
            self._on_outcome(tr.outcome)


def _sign(s: Signal) -> float:
    return 1.0 if s.direction == "BUY_CE" else -1.0


# -- scorecard -----------------------------------------------------------------


@dataclass(frozen=True)
class ScoreRow:
    """One scorecard line: how one entry rule's signals in one scope turned out."""

    # the entry rule that fired these signals: minute_close | trigger; `above_ceiling` for
    # those fired above the entry ceiling, whichever rule it was (spec §7.4)
    rule: str
    shadow: bool  # fired by the rule that was not live at the time
    scope: str  # "all" or an index
    signals: int
    scored: int  # those with a result; the rates and averages are over these
    target_pct: float | None
    stop_pct: float | None
    neither_pct: float | None
    avg_best_pct: float | None  # best option price reached, as % over the entry price
    avg_worst_pct: float | None
    avg_late_share: float | None  # 0 = fired at the start of the move, 1 = at its end


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _score(
    rule: str, shadow: bool, scope: str, signals: list[Signal], outcomes: dict[str, Outcome]
) -> ScoreRow:
    """Score `signals` over those with a result (still-open and unscored ones only count in
    `signals`). Rates are percentages, None with nothing scored."""
    done = [(s, o) for s in signals if (o := outcomes.get(s.id)) and o.result != "open"]

    def rate(result: Result) -> float | None:
        if not done:
            return None
        return round(100 * sum(1 for _, o in done if o.result == result) / len(done), 1)

    return ScoreRow(
        rule=rule,
        shadow=shadow,
        scope=scope,
        signals=len(signals),
        scored=len(done),
        target_pct=rate("target"),
        stop_pct=rate("stop"),
        neither_pct=rate("neither"),
        avg_best_pct=_mean([(o.best_price / s.entry_price - 1) * 100 for s, o in done]),
        avg_worst_pct=_mean([(o.worst_price / s.entry_price - 1) * 100 for s, o in done]),
        avg_late_share=_mean([o.late_share for _, o in done if o.late_share is not None]),
    )


def scorecard(signals: list[Signal], outcomes: dict[str, Outcome]) -> list[ScoreRow]:
    """Per entry rule, live rules first: one row for everything, then one per index."""
    rows: list[ScoreRow] = []

    def rule_of(s: Signal) -> str:
        return "above_ceiling" if s.above_ceiling else s.entry_mode

    for shadow, rule in sorted({(s.shadow, rule_of(s)) for s in signals}):
        group = [s for s in signals if s.shadow == shadow and rule_of(s) == rule]
        rows.append(_score(rule, shadow, "all", group, outcomes))
        for index in sorted({s.index for s in group}, reverse=True):
            rows.append(
                _score(rule, shadow, index, [s for s in group if s.index == index], outcomes)
            )
    return rows
