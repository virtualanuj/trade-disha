"""A chart of each trade (E74): the traded instrument's recorded price from just before the
entry to just after the exit (to now while open), its hints, its underlying and its market's
bias at each minute close.
Display only: nothing is stored and nothing here is read by the bias."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.bullion.market.tracker import family
from tradedisha.core.api.analysis import BiasPoint, bias_points
from tradedisha.core.api.deps import State
from tradedisha.core.api.paper import HintChangeOut, PaperTradeOut, find_trade, trade_out
from tradedisha.core.app_state import AppState
from tradedisha.core.connections import spot_key
from tradedisha.core.engine.bias_common import BiasStore
from tradedisha.core.engine.paper import METALS, PaperTrade, PaperTradeStore
from tradedisha.core.store.ticks import TickStore, TickTable

router = APIRouter()

PATH_PAD_MS = 120_000  # shown before the entry and after the exit
PATH_MAX_POINTS = 1_200
MINUTE_MS = 60_000
PATH_STEPS_MS = (1_000, 2_000, 5_000, 10_000, 15_000, 30_000, 60_000, 120_000, 300_000)


def path_step(span_ms: int) -> int:
    """The finest step that keeps `span_ms` under `PATH_MAX_POINTS`, at most 5 minutes."""
    for step in PATH_STEPS_MS:
        if span_ms <= step * PATH_MAX_POINTS:
            return step
    return PATH_STEPS_MS[-1]


class PathPointOut(BaseModel):
    t: int  # epoch ms of the step's last tick
    p: float  # its price


class UnderlyingOut(BaseModel):
    """The index spot (an option) or the metal's world spot (a future), on its own scale."""

    name: str  # "NIFTY spot", "XAUUSD"
    key: str
    points: list[PathPointOut]  # empty when none is recorded for the window


class TradePathOut(BaseModel):
    trade: PaperTradeOut
    hints: list[HintChangeOut]  # every hint change, oldest first; the page drops repeats
    start_ms: int
    end_ms: int
    step_ms: int
    points: list[PathPointOut]
    underlying: UnderlyingOut | None  # None: no underlying known for this market
    # the market's bias at each minute close, oldest first, from the minute whose close is
    # in force at the start (`t` is the minute's start; it holds from t + 1 minute)
    bias: list[BiasPoint]


def _underlying(state: AppState, t: PaperTrade) -> tuple[str, str, TickTable] | None:
    """The underlying's name, tick key and table; None when it is not known."""
    if t.index in METALS:
        symbol = state.settings.ctrader_symbols.get(family(t.index).lower())
        return (symbol.upper(), spot_key(symbol.upper()), "bullion_ticks") if symbol else None
    resolved = state.session.resolved.get(t.index)
    if resolved is None:
        return None
    return f"{t.index} spot", resolved.spot.instrument_key, "ticks"


def _points(rows: list[tuple[int, float]]) -> list[PathPointOut]:
    return [PathPointOut(t=ts, p=ltp) for ts, ltp in rows]


@router.get("/paper-trades/{trade_id}/path", response_model=TradePathOut)
async def trade_path(trade_id: str, state: State) -> TradePathOut:
    """The trade's chart: its instrument's last price per step over the window, from `ticks`
    (an option) or `bullion_ticks` (a future); ticks still buffered are written first."""
    t = find_trade(state, trade_id)
    if t is None:
        raise HTTPException(status_code=404, detail="unknown trade")
    s = state.session
    s.tick_store.flush()
    s.bullion_tick_store.flush()
    now = state.clock.now_ms()
    start = t.entry_ts - PATH_PAD_MS
    end = now if t.exit_ts is None else min(t.exit_ts + PATH_PAD_MS, max(now, t.exit_ts))
    step = path_step(end - start)
    table: TickTable = "bullion_ticks" if t.index in METALS else "ticks"
    points = TickStore(state.conn, table=table).price_path(t.instrument_key, start, end, step)
    under = _underlying(state, t)
    underlying = None
    if under is not None:
        name, key, utable = under
        rows = TickStore(state.conn, table=utable).price_path(key, start, end, step)
        underlying = UnderlyingOut(name=name, key=key, points=_points(rows))
    return TradePathOut(
        trade=trade_out(state, t),
        hints=[
            HintChangeOut(ts=c.ts, hint=c.hint, reason=c.reason, price=c.price)
            for c in PaperTradeStore(state.conn).hints(t.id)
        ],
        start_ms=start,
        end_ms=end,
        step_ms=step,
        points=_points(points),
        underlying=underlying,
        bias=bias_points(BiasStore(state.conn).read_day(t.index, start - 2 * MINUTE_MS + 1, end)),
    )
