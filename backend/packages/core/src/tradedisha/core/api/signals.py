"""Signals of every market: the day's list, those on offer, why the last minute did or did
not fire, and one signal. Spec §7.3.

What only one market adds (the index's outcome, a bullion signal's contract) comes from
that market's `SignalPart` (`api/nse_signals.py`, `api/bullion_signals.py`), listed in
`AppState.signal_parts` in the order their signals are shown.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from typing import Any, Protocol

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import CurrentUser, State
from tradedisha.core.app_state import AppState
from tradedisha.core.engine.signal_common import Gate, LiveLevels, Signal, SignalStore
from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.core.store.users import User

router = APIRouter()


class SignalPart(Protocol):
    """One market's signals, as the generic routes and the WebSocket read them."""

    def owns(self, index: str) -> bool:
        """Whether a signal on `index` is this market's."""
        ...

    def active(self, state: AppState) -> list[Signal]:
        """The signals that can still be paper-traded."""
        ...

    def gates(self, state: AppState) -> list[Gate]:
        """Why each of its markets' last evaluation did or did not fire."""
        ...

    def live(self, state: AppState, s: Signal) -> LiveLevels | None:
        """An active signal's entry, target and stop at the current price."""
        ...

    def extras(self, state: AppState, s: Signal) -> dict[str, dict[str, object] | None]:
        """The market's own fields of a signal (`outcome`, `trade`)."""
        ...


class LiveLevelsOut(BaseModel):
    """An active signal's entry, target and stop at the current price (spec §7.3)."""

    ltp: float
    target: float
    stop: float


class SignalBriefOut(BaseModel):
    """A signal without its evidence: today's list in `hello`, which the page shows only as
    the "Signals today" rows and the chart markers (enhancement 46).

    `outcome` (an index signal's, spec §21.3) and `trade` (an active bullion signal's
    contract and lots, E28) are filled by the market that owns the signal, and are None
    for the others: every signal carries both keys."""

    id: str
    index: str
    minute_ts: int
    ts_fired: int
    direction: str
    instrument_key: str
    trading_symbol: str
    strike: float
    expiry: str
    lot_size: int
    entry_price: float
    target_price: float
    stop_price: float
    target_basis: str
    target_points: float | None
    stop_points: float | None
    delta_used: float | None
    bias: float
    strength: int
    expires_at: int
    status: str
    status_ts: int
    entry_ask: float | None
    spread_pct: float | None
    entry_mode: str
    shadow: bool
    flow_score: float | None
    config_version: int | None
    outcome: dict[str, object] | None
    live: LiveLevelsOut | None = None  # while active; a paper trade takes these at its fill
    trade: dict[str, object] | None = None


class SignalOut(SignalBriefOut):
    """A signal with the evidence breakdown it fired on (spec §7.3)."""

    breakdown: dict[str, object]


class GateOut(BaseModel):
    index: str
    minute_ts: int
    fired: bool
    reason: str | None


def part_for(state: AppState, index: str) -> SignalPart | None:
    return next((p for p in state.signal_parts if p.owns(index)), None)


def _signal_fields(state: AppState, s: Signal) -> dict[str, Any]:
    """Every output field but the evidence, which only `signal_out` decodes."""
    fields: dict[str, Any] = {k: v for k, v in asdict(s).items() if k != "breakdown_json"}
    part = part_for(state, s.index)
    extras = part.extras(state, s) if part is not None else {}
    return {
        **fields,
        "outcome": extras.get("outcome"),
        "live": live_out(state, s, part),
        "trade": extras.get("trade"),
    }


def signal_out(state: AppState, s: Signal) -> SignalOut:
    return SignalOut(**_signal_fields(state, s), breakdown=json.loads(s.breakdown_json))


def signal_brief(state: AppState, s: Signal) -> SignalBriefOut:
    """The signal without its evidence; its stored breakdown is not even decoded."""
    return SignalBriefOut(**_signal_fields(state, s))


def live_out(state: AppState, s: Signal, part: SignalPart | None) -> LiveLevelsOut | None:
    """Live levels for a signal still waiting for the trader; None once it has ended."""
    if not s.is_active or part is None:
        return None
    live = part.live(state, s)
    return LiveLevelsOut(**asdict(live)) if live else None


def gate_out(g: Gate) -> GateOut:
    return GateOut(index=g.index, minute_ts=g.minute_ts, fired=g.fired, reason=g.reason)


def seen_by(state: AppState, user: User, s: Signal) -> Signal:
    """One the user has taken is `traded` to them (spec §8.11)."""
    return state.session.trading.seen(user.id, s)


def active_signals(state: AppState, user: User | None = None) -> list[SignalOut]:
    """Every market's signals that can still be paper-traded: by `user`, or by anyone."""
    active = [s for p in state.signal_parts for s in p.active(state)]
    if user is not None:
        active = [s for s in active if seen_by(state, user, s).is_active]
    return [signal_out(state, s) for s in active]


def gates(state: AppState) -> list[GateOut]:
    return [gate_out(g) for p in state.signal_parts for g in p.gates(state)]


def today_signals(state: AppState, user: User, index: str | None = None) -> list[SignalBriefOut]:
    """Today's signals for `hello`, without their evidence (enhancement 46): the page reads
    evidence only from the signals on offer (`active_signals`)."""
    start, end = day_bounds_ms(state.clock.today())
    stored = SignalStore(state.conn).read(start, end, index)
    return [signal_brief(state, seen_by(state, user, s)) for s in stored]


@router.get("/signals", response_model=list[SignalOut])
async def list_signals(
    state: State,
    user: CurrentUser,
    index: str | None = None,
    status: str | None = None,
    day: date | None = None,
) -> list[SignalOut]:
    """An IST day's signals (today by default), newest first, with their evidence: every
    market's alike, shadow ones included. Read from the table, so a day's signals are
    there before the feed starts too."""
    start, end = day_bounds_ms(day or state.clock.today())
    stored = SignalStore(state.conn).read(start, end, index.upper() if index else None)
    out = [signal_out(state, seen_by(state, user, s)) for s in stored]
    return [s for s in out if status is None or s.status == status]


@router.get("/signals/active", response_model=list[SignalOut])
async def list_active(state: State, user: CurrentUser) -> list[SignalOut]:
    return active_signals(state, user)


@router.get("/signals/gates", response_model=list[GateOut])
async def list_gates(state: State) -> list[GateOut]:
    return gates(state)


@router.get("/signals/{signal_id}", response_model=SignalOut)
async def get_signal(signal_id: str, state: State, user: CurrentUser) -> SignalOut:
    """One signal. Registered after every market's own `/signals/...` routes, so a fixed
    path such as `/signals/scorecard` is never read as an id."""
    s = SignalStore(state.conn).get(signal_id)
    if s is None:
        raise HTTPException(status_code=404, detail="unknown signal")
    return signal_out(state, seen_by(state, user, s))
