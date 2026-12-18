"""An index's 1-minute candles with the bias engine's lines, and its bias (spec §20)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.analysis import (
    BiasOut,
    BiasPoint,
    CandleOut,
    OverlayOut,
    bias_out,
    bias_points,
    candle_out,
    overlay_out,
)
from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.nse.market.part import NseMarket

router = APIRouter()


class CandlesResponse(BaseModel):
    index: str
    spot_key: str
    candles: list[CandleOut]
    overlays: list[OverlayOut]
    fut_candles: list[CandleOut] = []  # the near-month future's, for net volume
    bias: list[BiasPoint] = []  # today's stored bias per minute, for the chart's hover (E63)


def candles_response(state: AppState, nse: NseMarket, index: str, minutes: int) -> CandlesResponse:
    """The last `minutes` closed 1-minute candles of an index's spot and future, and the
    bias engine's lines (none before the feed starts). `index` must be resolved."""
    r = nse.resolved[index]
    candles = nse.candles.closed(r.spot.instrument_key)[-minutes:]
    fut = nse.candles.closed(r.future.instrument_key)[-minutes:]
    engine = nse.bias
    overlays = engine.overlays.get(index, [])[-minutes:] if engine else []
    today = day_bounds_ms(state.clock.today())
    points = bias_points(engine.history(index, *today))[-minutes:] if engine else []
    return CandlesResponse(
        index=index,
        spot_key=r.spot.instrument_key,
        candles=[candle_out(c) for c in candles],
        overlays=[overlay_out(o) for o in overlays],
        fut_candles=[candle_out(c) for c in fut],
        bias=points,
    )


def _index(state: AppState, index: str) -> tuple[NseMarket, str]:
    """The NSE market and a resolved index's name; 404 for one it does not have."""
    nse = NseMarket.of(state.session)
    key = index.upper()
    if nse is None or key not in nse.resolved:
        raise HTTPException(status_code=404, detail=f"unknown index {index}")
    return nse, key


@router.get("/candles/{index}", response_model=CandlesResponse)
async def candles(index: str, state: State, minutes: int = 375) -> CandlesResponse:
    nse, key = _index(state, index)
    return candles_response(state, nse, key, max(1, min(minutes, 400)))


@router.get("/bias/{index}", response_model=BiasOut | None)
async def bias(index: str, state: State) -> BiasOut | None:
    nse, key = _index(state, index)
    latest = nse.bias.latest.get(key) if nse.bias else None
    return bias_out(latest) if latest else None


@router.get("/bias/{index}/history", response_model=list[BiasPoint])
async def bias_history(index: str, state: State, day: date | None = None) -> list[BiasPoint]:
    """An index's stored bias per minute over an IST day (today by the market clock);
    empty before the feed starts."""
    nse, key = _index(state, index)
    if nse.bias is None:
        return []
    start, end = day_bounds_ms(day or state.clock.today())
    return bias_points(nse.bias.history(key, start, end))
