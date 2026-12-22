"""The charts of an expiry week's middle strikes (spec §18.4). Reading one never fetches; the
page asks for `refresh` the first time an expiry is opened and when its button is pressed."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.nse.market.option_chart import (
    FetchFailedError,
    Line,
    OptionChartError,
    OptionCharts,
)
from tradedisha.nse.market.part import NseMarket

router = APIRouter()

Side = Literal["CE", "PE"]


class LineOut(BaseModel):
    """A line's 1-minute candles as columns: ten strikes over a week are 19,500 rows."""

    behind: bool  # the last fetch did not get this one: its candles are older
    t: list[int]
    o: list[float]
    h: list[float]
    l: list[float]  # noqa: E741 - the candle's own letter, as in `CandleOut`
    c: list[float]
    v: list[int]


class OptionLineOut(LineOut):
    strike: float


class OptionChartOut(BaseModel):
    index: str
    expiry: date
    expiries: list[date]  # to choose from: the current, the next, then stored past ones
    side: Side
    fetched: bool  # false: nothing is stored for this expiry yet
    data_to: int | None  # epoch ms: the end of the newest minute shown
    refresh_block: str | None  # why Refresh can do nothing now
    lines: list[OptionLineOut]
    index_line: LineOut | None  # the index over the same days; None: not fetched for this one


def _line(x: Line) -> LineOut:
    return LineOut(
        behind=x.behind,
        t=[c.minute_ts for c in x.candles],
        o=[c.open for c in x.candles],
        h=[c.high for c in x.candles],
        l=[c.low for c in x.candles],
        c=[c.close for c in x.candles],
        v=[c.volume for c in x.candles],
    )


def _charts(state: AppState, index: str, expiry: date | None) -> tuple[OptionCharts, str, date]:
    """The charts, the index's name and the expiry asked for (the current one when None)."""
    nse = NseMarket.of(state.session)
    name = index.upper()
    if nse is None or name not in nse.settings.indices:
        raise HTTPException(status_code=404, detail=f"unknown index {index}")
    known = nse.option_charts.expiries(name)
    if expiry is None and known:
        return nse.option_charts, name, known[0]
    if expiry is None or expiry not in known:
        raise HTTPException(status_code=404, detail="No such expiry")
    return nse.option_charts, name, expiry


def _out(charts: OptionCharts, index: str, expiry: date, side: Side) -> OptionChartOut:
    chart = charts.read(index, expiry, side)
    last = max((x.candles[-1].minute_ts for x in chart.lines if x.candles), default=None)
    return OptionChartOut(
        index=index,
        expiry=expiry,
        expiries=charts.expiries(index),
        side=side,
        fetched=chart.stored is not None,
        data_to=None if last is None else last + MINUTE_MS,
        refresh_block=charts.blocked(index, expiry),
        lines=[OptionLineOut(strike=x.strike, **dict(_line(x))) for x in chart.lines],
        index_line=None if chart.index_line is None else _line(chart.index_line),
    )


@router.get("/option-chart/{index}", response_model=OptionChartOut)
async def option_chart(
    index: str, state: State, side: Side = "CE", expiry: date | None = None
) -> OptionChartOut:
    """What is stored for an expiry; it never asks the broker."""
    charts, name, day = _charts(state, index, expiry)
    return _out(charts, name, day, side)


@router.post("/option-chart/{index}/refresh", response_model=OptionChartOut)
async def refresh_option_chart(
    index: str, state: State, side: Side = "CE", expiry: date | None = None
) -> OptionChartOut:
    """Fetch what an expiry lacks, both sides of it, then answer as the GET does."""
    charts, name, day = _charts(state, index, expiry)
    try:
        await charts.refresh(name, day)
    except FetchFailedError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except OptionChartError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _out(charts, name, day, side)
