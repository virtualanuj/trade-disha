"""The shares' routes: the list, the search, adding and removing one, and a year of days
(spec §32.3). Prices only: nothing here trades."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from tradedisha.core.api.analysis import CandleOut, candle_out
from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.instruments.models import Instrument
from tradedisha.shares.api.schemas import (
    LevelOut,
    ShareDetailOut,
    ShareFoundOut,
    ShareLiveOut,
    ShareOut,
    SharesOut,
)
from tradedisha.shares.market.part import ShareListError, SharesMarket
from tradedisha.shares.market.tracker import ShareState

router = APIRouter()


def live_out(symbol: str, s: ShareState) -> ShareLiveOut:
    return ShareLiveOut(
        symbol=symbol,
        ltp=s.ltp,
        ts=s.ts,
        prev_close=s.prev_close,
        volume=s.volume,
        lower_circuit=s.lower_circuit,
        upper_circuit=s.upper_circuit,
    )


def share_out(part: SharesMarket, share: Instrument, state: ShareState) -> ShareOut:
    added = part.added(share.instrument_key)
    return ShareOut(
        symbol=share.trading_symbol,
        key=share.instrument_key,
        name=share.name,
        series=share.series or "",
        fno=not added,
        added=added,
        tick_size=share.tick_size,
        lot_size=share.lot_size,
        live=live_out(share.trading_symbol, state),
    )


def shares_out(part: SharesMarket | None) -> SharesOut:
    if part is None or part.tracker is None:
        return SharesOut(shares=[], reason=part.reason if part else "this app has no shares")
    rows = [(part.share(k), part.tracker.states[k]) for k in part.keys]
    return SharesOut(
        shares=[share_out(part, i, s) for i, s in rows if i is not None], reason=part.reason
    )


def detail_out(part: SharesMarket, share: Instrument, s: ShareState, since: int) -> ShareDetailOut:
    """The share now, with its minutes from `since` on."""
    bars = [c for c in part.minutes(share.instrument_key) if c.minute_ts >= since]
    forming = part.forming(share.instrument_key)
    if forming is not None:
        bars.append(forming)
    return ShareDetailOut(
        symbol=share.trading_symbol,
        live=live_out(share.trading_symbol, s),
        day_open=s.day_open,
        day_high=s.day_high,
        day_low=s.day_low,
        atp=s.atp,
        ltq=s.ltq,
        tbq=s.tbq,
        tsq=s.tsq,
        iep=s.iep,
        ieq=s.ieq,
        ref_price=s.ref_price,
        depth=[
            LevelOut(bid=b or None, bid_qty=bq or None, ask=a or None, ask_qty=aq or None)
            for b, bq, a, aq in s.depth or ()
        ],
        bars=[candle_out(c) for c in bars],
    )


def _part(state: AppState) -> SharesMarket:
    part = SharesMarket.of(state.session)
    if part is None:
        raise HTTPException(404, "this app has no shares")
    return part


@router.get("/shares", response_model=SharesOut)
async def shares(state: State) -> SharesOut:
    """The list with each share's price as it stands."""
    return shares_out(_part(state))


@router.get("/shares/search", response_model=list[ShareFoundOut])
async def search(state: State, q: Annotated[str, Query(max_length=60)]) -> list[ShareFoundOut]:
    """Any share on NSE by its symbol or company, the closest first."""
    part = _part(state)
    if part.universe is None:
        return []
    return [
        ShareFoundOut(
            symbol=i.trading_symbol,
            name=i.name,
            series=i.series or "",
            listed=i.instrument_key in part.keys,
        )
        for i in part.universe.search(q)
    ]


@router.post("/shares/{symbol}", response_model=SharesOut)
async def add(symbol: str, state: State) -> SharesOut:
    """Put a share on the list; 409 says why not."""
    part = _part(state)
    try:
        part.add(symbol)
    except ShareListError as exc:
        raise HTTPException(409, str(exc)) from exc
    return shares_out(part)


@router.delete("/shares/{symbol}", response_model=SharesOut)
async def remove(symbol: str, state: State) -> SharesOut:
    """Take a share off the list; 409 says why not."""
    part = _part(state)
    try:
        part.remove(symbol)
    except ShareListError as exc:
        raise HTTPException(409, str(exc)) from exc
    return shares_out(part)


@router.get("/shares/{symbol}/days", response_model=list[CandleOut])
async def days(symbol: str, state: State) -> list[CandleOut]:
    """A year of daily candles to yesterday. Empty in a replay, which has only its day."""
    part = _part(state)
    share = part.universe.by_symbol(symbol) if part.universe is not None else None
    if share is None:
        raise HTTPException(404, f"{symbol.upper()} is not a share listed on NSE")
    try:
        got = await part.days(share.instrument_key)
    except LoginNeededError as exc:
        raise HTTPException(409, "log in to fetch the daily candles") from exc
    except Exception as exc:
        raise HTTPException(502, "the daily candles could not be fetched") from exc
    return [candle_out(c) for c in got]
