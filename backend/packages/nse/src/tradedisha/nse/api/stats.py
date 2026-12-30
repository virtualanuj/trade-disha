"""Index day statistics for the details view, and NSE's quotes on the rates strip."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import QuoteOut
from tradedisha.core.app_state import AppState
from tradedisha.nse.market.part import NseMarket
from tradedisha.nse.market.stats import market_quotes

router = APIRouter()


class SectorOut(BaseModel):
    """A sector index on the index's panel. Display only."""

    name: str
    label: str
    ltp: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None


class PreOpenOut(BaseModel):
    """An index's or its future's pre-open (spec §18.7): waiting, estimate, settled or, for
    half an hour after the open, opened; its gap on the previous close."""

    state: str
    gap: float | None
    gap_pct: float | None


class IndexStatsOut(BaseModel):
    """An index's day for the details view: the day's range, change on the previous close,
    52-week range, future premium over spot, India VIX and the sector indices."""

    index: str
    day_open: float | None
    day_high: float | None
    day_low: float | None
    range_pos: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None
    high_52w: float | None
    low_52w: float | None
    fut_premium: float | None
    vix: float | None
    vix_change_pct: float | None
    updated_ts: int | None
    sectors: list[SectorOut]
    # the top bar's tickers
    fut_day_high: float | None
    fut_day_low: float | None
    fut_change_pct: float | None
    spot_ago_5m: float | None
    fut_ago_5m: float | None
    # the price cards; None but in the pre-open and the half hour after the open
    spot_pre_open: PreOpenOut | None = None
    fut_pre_open: PreOpenOut | None = None
    gift_pct: float | None = None


def nse_quotes(state: AppState) -> list[QuoteOut]:
    """NSE's part of the rates strip: SENSEX."""
    p = state.session.prices
    return [QuoteOut(**asdict(q)) for q in market_quotes(p.ltp, p.close_prev, p.ts)]


def all_stats(state: AppState) -> list[IndexStatsOut]:
    nse = NseMarket.of(state.session)
    return [IndexStatsOut(**asdict(nse.index_stats(i))) for i in nse.resolved] if nse else []


@router.get("/stats/{index}", response_model=IndexStatsOut)
async def stats(index: str, state: State) -> IndexStatsOut:
    nse = NseMarket.of(state.session)
    key = index.upper()
    if nse is None or key not in nse.resolved:
        raise HTTPException(status_code=404, detail=f"unknown index {index}")
    return IndexStatsOut(**asdict(nse.index_stats(key)))
