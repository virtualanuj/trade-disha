"""What every market's signal engine shares: the signal, its gate, its levels and the
`signals` table. Spec §7.3.

The index's engine is `signals.py`; bullion's is `bullion_signals.py` (spec §25).
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import astuple, dataclass, fields
from typing import Literal, NamedTuple

from tradedisha.core.indicators.greeks import premium_move

# Index options are bought; a bullion future (spec §25) is bought or sold.
Direction = Literal["BUY_CE", "BUY_PE", "BUY_FUT", "SELL_FUT"]
Status = Literal["active", "traded", "lapsed", "reversed"]
EntryMode = Literal["minute_close", "trigger"]
NoFireReason = Literal[
    "below_threshold",
    "above_ceiling",
    "active_exists",
    "outside_hours",
    "expired",
    "feed_down",
    "no_price",
    "rearm",
    "no_setup",
    "flow_not_confirmed",
    "spread_wide",
    "decay_fast",
    "disabled",
    "event_pause",
]


@dataclass(frozen=True)
class Signal:
    """One signal, active or ended: a `signals` row with its evidence. Prices are the
    traded instrument's (option premium, or future for bullion); times are epoch ms."""

    id: str
    index: str
    minute_ts: int
    ts_fired: int
    direction: Direction
    instrument_key: str
    trading_symbol: str
    strike: float
    expiry: str
    lot_size: int
    entry_price: float
    target_price: float
    stop_price: float
    target_basis: Basis
    target_points: float | None
    stop_points: float | None
    delta_used: float | None
    bias: float
    strength: int
    breakdown_json: str
    expires_at: int
    status: Status
    status_ts: int
    # the side a fill would have met when it fired: the ask for a buy, the bid for a short
    # future (bullion `SELL_FUT`)
    entry_ask: float | None = None
    spread_pct: float | None = None  # bid-ask spread then, as % of the mid price
    entry_mode: EntryMode = "minute_close"  # the rule that fired it
    shadow: bool = False  # fired by the rule that is not live: scored, never offered
    flow_score: float | None = None  # order-flow score when a trigger signal fired
    config_version: int | None = None  # the parameters in force when it fired
    # what target and stop counted beside delta (spec §20.5): gamma, and ₹ of time decay; None
    # when they came from delta alone, a percentage or a future's ATR
    gamma_used: float | None = None
    decay_used: float | None = None
    # fired with |bias| above the entry ceiling (spec §7.4), by the engine that keeps those:
    # `shadow` is set on it too, so it is scored and never offered
    above_ceiling: bool = False

    @property
    def is_active(self) -> bool:
        return self.status == "active"


@dataclass(frozen=True)
class Gate:
    """Why the last evaluation did or did not fire; shown on the signal card."""

    index: str
    minute_ts: int
    fired: bool
    reason: NoFireReason | None


# pct: % of the entry; points: index points through delta (expiry day); atr: the stop sized
# from the 1-minute ATR, kept as points (index points with delta, or a future's rupees)
Basis = Literal["pct", "points", "atr"]


class Levels(NamedTuple):
    """A target and stop, and how they were reached: the points behind them and, for an
    option, the delta (and gamma and decay, spec §20.5) that made those points premium."""

    basis: Basis
    target: float
    stop: float
    target_points: float | None = None
    stop_points: float | None = None
    delta: float | None = None
    gamma: float | None = None
    decay: float | None = None


OPTION_DIRECTIONS: frozenset[str] = frozenset({"BUY_CE", "BUY_PE"})
FUTURE_DIRECTIONS: frozenset[str] = frozenset({"BUY_FUT", "SELL_FUT"})


@dataclass(frozen=True)
class ManualContract:
    """What a paper trade opened by hand is in: an option in the chain window, or a
    metal's near-month future (strike 0, `lot_size` the rupees per point per lot)."""

    index: str
    direction: Direction
    instrument_key: str
    trading_symbol: str
    strike: float
    expiry: str
    lot_size: int
    is_expiry_day: bool
    product: str = ""  # what it is a contract of: the index, or GOLD / GOLDM / SILVER / SILVERM


@dataclass(frozen=True)
class LiveLevels:
    """Where an active signal's entry, target and stop are now (spec §7.3)."""

    ltp: float
    target: float
    stop: float
    # an option's delta, and what a calendar day costs one unit of it in ₹ (spec §18.2); None on
    # a future and until the feed sends them
    delta: float | None = None
    theta: float | None = None


def caught_up(due_ms: int, now_ms: int, max_late_ms: int) -> bool:
    """Whether a minute is being evaluated long after it was due (`due_ms`: its close, or the
    close plus a market's offset): one the feed was silent through, closed with the others
    missed at the first tick after the outage (spec §5.3). Its bias is stored, and nothing
    fires on it: the feed is live again by then, but the minute's prices are minutes old.
    `max_late_ms` is the market's own age of a live feed."""
    return now_ms - due_ms > max_late_ms


STOP_FLOOR = 0.05  # an option's stop never goes below the smallest premium


# a price is a whole number of ticks to within this much of one: 100.35 / 0.05 is not quite
# 2007 in floating point
_TICK_SLACK = 1e-6


def _at_tick(n: int, tick: float) -> float:
    return round(n * tick, 2)


def round_to_tick(value: float, tick: float) -> float:
    """The nearest price the exchange takes, half a tick up."""
    return _at_tick(math.floor(value / tick + 0.5 + _TICK_SLACK), tick)


def _tick_above(value: float, tick: float) -> float:
    return _at_tick(math.floor(value / tick + _TICK_SLACK) + 1, tick)


def _tick_below(value: float, tick: float) -> float:
    return _at_tick(math.ceil(value / tick - _TICK_SLACK) - 1, tick)


def round_levels(
    direction: Direction, entry: float, target: float, stop: float, tick: float
) -> tuple[float, float]:
    """Target and stop on the contract's `tick`. A level the rounding puts on or past
    `entry` moves out to the next tick beyond it, so nothing opens on its own target or
    stop; a long stop never goes below `STOP_FLOOR`. Mirrored for a short future."""
    t, st = round_to_tick(target, tick), round_to_tick(stop, tick)
    if direction == "SELL_FUT":
        if t >= entry:
            t = _tick_below(entry, tick)
        if st <= entry:
            st = _tick_above(entry, tick)
        return t, st
    if t <= entry:
        t = _tick_above(entry, tick)
    if st >= entry:
        st = _tick_below(entry, tick)
    return t, max(STOP_FLOOR, st)


def rescale_levels(
    s: Signal, price: float, delta: float | None, tick: float
) -> tuple[float, float]:
    """(target, stop) for `s` entered at `price`, by the rule it fired under, on `tick`.

    A percentage signal keeps its target/entry and stop/entry ratios, so a config change
    after it fired does not move it. An expiry-day or ATR signal re-applies its points: an
    option's through `delta` (its current one; the delta it fired with if none is known), a
    future's as rupees on its side. One whose levels counted gamma and decay (spec §20.5)
    keeps both as it fired; its ATR levels keep their distances from the entry, the stop's
    floor and cap being in them.
    """
    points = s.target_basis in ("points", "atr")
    if s.target_basis == "atr" and s.decay_used is not None:
        target = price + (s.target_price - s.entry_price)
        stop = price + (s.stop_price - s.entry_price)
    elif points and s.target_points is not None and s.stop_points is not None:
        if s.direction in FUTURE_DIRECTIONS:
            side, d = (-1 if s.direction == "SELL_FUT" else 1), 1.0
        else:
            side, d = 1, abs(delta if delta is not None else (s.delta_used or 0.0))
        gamma, decay = s.gamma_used or 0.0, s.decay_used or 0.0
        target = price + side * (premium_move(d, gamma, s.target_points) - decay)
        stop = price + side * (premium_move(d, gamma, -s.stop_points) - decay)
    elif s.entry_price > 0:
        target = price * s.target_price / s.entry_price
        stop = price * s.stop_price / s.entry_price
    else:
        return s.target_price, s.stop_price
    return round_levels(s.direction, price, target, stop, tick)


_COLS = [f.name for f in fields(Signal)]
_DB_COLS = ", ".join("idx" if c == "index" else c for c in _COLS)


class SignalStore:
    """The `signals` table, shared by the index, shadow and bullion engines."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert(self, s: Signal) -> None:
        """Write the signal's whole row; a status change replaces the fired row."""
        self._conn.execute(
            f"INSERT OR REPLACE INTO signals ({_DB_COLS}) VALUES ({','.join('?' * len(_COLS))})",
            astuple(s),
        )

    def lapse_left_waiting(self, now_ms: int) -> int:
        """End every signal still active as an app starts, and return how many there were: the
        engines hold what waits in memory, so an earlier run left them and nothing else will
        end them (spec §20.1). Each lapsed when its time ran out, or now if it had not."""
        return self._conn.execute(
            "UPDATE signals SET status = 'lapsed',"
            " status_ts = MAX(ts_fired, MIN(expires_at, ?)) WHERE status = 'active'",
            (now_ms,),
        ).rowcount

    def read(self, start_ms: int, end_ms: int, index: str | None = None) -> list[Signal]:
        """Signals fired in [start_ms, end_ms), newest first, shadow ones included."""
        sql = f"SELECT {_DB_COLS} FROM signals WHERE ts_fired >= ? AND ts_fired < ?"
        args: list[object] = [start_ms, end_ms]
        if index:
            sql += " AND idx = ?"
            args.append(index)
        sql += " ORDER BY ts_fired DESC"
        return [self._row(r) for r in self._conn.execute(sql, args)]

    def get(self, signal_id: str) -> Signal | None:
        r = self._conn.execute(
            f"SELECT {_DB_COLS} FROM signals WHERE id = ?", (signal_id,)
        ).fetchone()
        return self._row(r) if r else None

    @staticmethod
    def _row(r: sqlite3.Row) -> Signal:
        values = {c: r["idx" if c == "index" else c] for c in _COLS}
        flags = {c: bool(values[c]) for c in ("shadow", "above_ceiling")}
        return Signal(**{**values, **flags})
