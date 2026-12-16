"""Index day statistics for the details view, and the rates strip's market-wide quotes."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.bullion.market.world import spot_day
from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.nse.market.stats import market_quotes

router = APIRouter()


class SectorOut(BaseModel):
    """A sector index on the index's panel (Milestone E11). Display only."""

    name: str
    label: str
    ltp: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None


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
    # the top bar's tickers (E70)
    fut_day_high: float | None
    fut_day_low: float | None
    fut_change_pct: float | None
    spot_ago_5m: float | None
    fut_ago_5m: float | None


class QuoteOut(BaseModel):
    """A market-wide rate on the rates strip, such as SENSEX (Milestone E22)."""

    name: str
    ltp: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None
    updated_ts: int | None
    # the top bar's tickers (E70): spot only; None for SENSEX
    day_high: float | None = None
    day_low: float | None = None
    ago_5m: float | None = None


def all_quotes(state: AppState) -> list[QuoteOut]:
    """SENSEX, then spot gold and silver (XAUUSD, XAGUSD) once cTrader is loaded (E65)."""
    p = state.session.prices
    out = [QuoteOut(**asdict(q)) for q in market_quotes(p.ltp, p.close_prev, p.ts)]
    world = state.session.world_prices
    if world is None:
        return out
    now = state.session.clock.now_ms()
    day = spot_day(now)  # the spot day, 18:00 to 17:00 New York (E70)
    for q in world.quotes():  # XAUUSD, XAGUSD (E65)
        high, low = world.day_range(q.name, *day)
        change = round(q.ltp - q.prev_close, 2) if q.ltp is not None and q.prev_close else None
        pct = round(change / q.prev_close * 100, 2) if change is not None and q.prev_close else None
        out.append(
            QuoteOut(
                name=q.symbol,
                ltp=q.ltp,
                prev_close=q.prev_close,
                change=change,
                change_pct=pct,
                updated_ts=q.ts,
                day_high=high,
                day_low=low,
                ago_5m=world.price_ago(q.name, now),
            )
        )
    return out


@router.get("/quotes", response_model=list[QuoteOut])
async def quotes(state: State) -> list[QuoteOut]:
    return all_quotes(state)


def all_stats(state: AppState) -> list[IndexStatsOut]:
    session = state.session
    return [IndexStatsOut(**asdict(session.index_stats(i))) for i in session.resolved]


@router.get("/stats/{index}", response_model=IndexStatsOut)
async def stats(index: str, state: State) -> IndexStatsOut:
    key = index.upper()
    if key not in state.session.resolved:
        raise HTTPException(status_code=404, detail=f"unknown index {index}")
    return IndexStatsOut(**asdict(state.session.index_stats(key)))
