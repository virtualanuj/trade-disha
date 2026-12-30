"""The index's part of the signals API: what each signal's option did next, the scorecard
of the two entry rules, and the order-flow readings. Spec §28.4, §20.3."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.engine.signal_common import Gate, LiveLevels, Signal, SignalStore
from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.nse.engine.outcomes import Outcome, OutcomeStore, OutcomeTracker, scorecard
from tradedisha.nse.engine.signals import SignalEngine
from tradedisha.nse.instruments.resolve import INDEX_NAMES
from tradedisha.nse.market.flow import FlowReading
from tradedisha.nse.market.part import NseMarket
from tradedisha.nse.parameters import NseParams

router = APIRouter()


class OutcomeOut(BaseModel):
    """What the option did after the signal fired (spec §20.3)."""

    result: str  # open | target | stop | neither
    result_ts: int | None
    end_ts: int
    best_price: float
    best_ts: int
    best_pct: float  # over the signal's entry price
    worst_price: float
    worst_ts: int
    worst_pct: float
    px_1m: float | None
    px_5m: float | None
    px_15m: float | None
    spot_pre_move: float | None
    spot_best_move: float | None
    late_share: float | None
    final: bool


class ScoreRowOut(BaseModel):
    """How one entry rule's signals turned out, over every index or one: the rates and
    averages are over the `scored` ones; `shadow` rows are the rule that was not live."""

    rule: str
    shadow: bool
    scope: str
    signals: int
    scored: int
    target_pct: float | None
    stop_pct: float | None
    neither_pct: float | None
    avg_best_pct: float | None
    avg_worst_pct: float | None
    avg_late_share: float | None


class FlowOut(BaseModel):
    """Order-flow score for an index and its three parts, each -1 (selling) to +1 (buying)."""

    index: str
    ts: int
    score: float | None
    fut_book: float | None
    fut_trades: float | None
    options: float | None
    live: bool  # whether signals are firing on it, or it is only being recorded (shadow)


def outcome_out(s: Signal, o: Outcome) -> OutcomeOut:
    """An outcome with its best and worst prices also as % over the signal's entry."""

    def pct(price: float) -> float:
        return round((price / s.entry_price - 1) * 100, 2)

    return OutcomeOut(
        result=o.result,
        result_ts=o.result_ts,
        end_ts=o.end_ts,
        best_price=o.best_price,
        best_ts=o.best_ts,
        best_pct=pct(o.best_price),
        worst_price=o.worst_price,
        worst_ts=o.worst_ts,
        worst_pct=pct(o.worst_price),
        px_1m=o.px_1m,
        px_5m=o.px_5m,
        px_15m=o.px_15m,
        spot_pre_move=o.spot_pre_move,
        spot_best_move=o.spot_best_move,
        late_share=None if o.late_share is None else round(o.late_share, 2),
        final=o.final,
    )


def _engine(state: AppState) -> SignalEngine | None:
    nse = NseMarket.of(state.session)
    return nse.signals if nse is not None else None


def _outcomes(state: AppState) -> OutcomeTracker | None:
    nse = NseMarket.of(state.session)
    return nse.outcomes if nse is not None else None


class NseSignals:
    """The index signals (`SignalPart`): the live engine's, and their outcomes."""

    def owns(self, index: str) -> bool:
        return index in INDEX_NAMES

    def active(self, state: AppState) -> list[Signal]:
        eng = _engine(state)
        return list(eng.active.values()) if eng else []

    def gates(self, state: AppState) -> list[Gate]:
        eng = _engine(state)
        return list(eng.gates.values()) if eng else []

    def live(self, state: AppState, s: Signal) -> LiveLevels | None:
        eng = _engine(state)
        return eng.live(s) if eng else None

    def extras(self, state: AppState, s: Signal) -> dict[str, dict[str, object] | None]:
        """The outcome; before the feed starts there is no tracker, but past outcomes are
        stored."""
        tracker = _outcomes(state)
        o = tracker.get(s.id) if tracker is not None else OutcomeStore(state.conn).get(s.id)
        return {"outcome": outcome_out(s, o).model_dump() if o is not None else None}


def flow_out(state: AppState, r: FlowReading) -> FlowOut:
    return FlowOut(
        **asdict(r), live=state.params.params.section(NseParams).signal.entry_mode == "trigger"
    )


def flow_readings(state: AppState) -> list[FlowOut]:
    nse = NseMarket.of(state.session)
    tracker = nse.flow if nse is not None else None
    return [flow_out(state, r) for r in tracker.latest.values()] if tracker else []


@router.get("/signals/scorecard", response_model=list[ScoreRowOut])
async def get_scorecard(
    state: State,
    index: str | None = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> list[ScoreRowOut]:
    """How the signals of a date range turned out; today when no range is given."""
    tracker = _outcomes(state)
    today = state.clock.today()
    first, last = start or end or today, end or start or today
    if last < first:
        raise HTTPException(status_code=422, detail="'to' is before 'from'")
    if tracker is not None:
        tracker.flush()  # outcomes still being followed are written first
    signals = [  # the yardstick scores NSE spot moves: bullion is not scored
        s
        for s in SignalStore(state.conn).read(
            day_bounds_ms(first)[0], day_bounds_ms(last)[1], index.upper() if index else None
        )
        if s.index in INDEX_NAMES
    ]
    return [
        ScoreRowOut(**asdict(r))
        for r in scorecard(signals, OutcomeStore(state.conn).for_signals(signals))
    ]


@router.get("/flow", response_model=list[FlowOut])
async def list_flow(state: State) -> list[FlowOut]:
    return flow_readings(state)
