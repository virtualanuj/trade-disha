"""The shares' routes: the list, the search, adding and removing one, and a year of days
(spec §27.3). Prices only: nothing here trades."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from tradedisha.core.api.analysis import candle_out, overlay_out
from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import HeadlineOut
from tradedisha.core.app_state import AppState
from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.indicators.chart import ChartPoint
from tradedisha.core.instruments.models import Instrument
from tradedisha.shares.api.schemas import (
    CompanyEventOut,
    LevelOut,
    ShareDaysOut,
    ShareDetailOut,
    ShareFoundOut,
    ShareLiveOut,
    ShareOut,
    SharesOut,
    ShareYearOut,
    WatchlistIn,
    WatchlistMoveIn,
    WatchlistOut,
)
from tradedisha.shares.indicators.lines import day_lines
from tradedisha.shares.market.part import NoWatchlistError, ShareListError, SharesMarket
from tradedisha.shares.market.tracker import ShareState
from tradedisha.shares.market.year import ShareYear
from tradedisha.shares.store.watchlists import WatchlistError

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
        day_open=s.day_open,
        day_high=s.day_high,
        day_low=s.day_low,
    )


def share_out(
    part: SharesMarket, share: Instrument, state: ShareState, watched: Collection[str]
) -> ShareOut:
    """`watched`: the symbols on a watchlist. A share can also be here only because it is held."""
    fno = part.fno(share.instrument_key)
    return ShareOut(
        symbol=share.trading_symbol,
        key=share.instrument_key,
        name=share.name,
        series=share.series or "",
        fno=fno,
        added=not fno and share.trading_symbol in watched,
        tick_size=share.tick_size,
        lot_size=share.lot_size,
        live=live_out(share.trading_symbol, state),
        year=year_out(part.years.get(share.instrument_key)),
    )


def year_out(year: ShareYear | None) -> ShareYearOut | None:
    return None if year is None else ShareYearOut(**asdict(year))


def shares_out(part: SharesMarket | None) -> SharesOut:
    if part is None or part.tracker is None:
        return SharesOut(
            shares=[],
            reason=part.reason if part else "this app has no shares",
            lists=[],
            session_start=None,
            session_end=None,
        )
    rows = [(part.share(k), part.tracker.states[k]) for k in part.keys]
    lists = watchlists_out(part)
    watched = {symbol for held in lists for symbol in held.symbols}
    start, end = part.clock.session_bounds()
    return SharesOut(
        shares=[share_out(part, i, s, watched) for i, s in rows if i is not None],
        reason=part.reason,
        lists=lists,
        session_start=start,
        session_end=end,
    )


def watchlists_out(part: SharesMarket) -> list[WatchlistOut]:
    """The watchlists with their shares by today's symbol: a share whose key changed is found by
    the symbol it was added under."""
    universe = part.universe
    out: list[WatchlistOut] = []
    if universe is None:
        return out
    for held in part.watchlists():
        symbols = []
        for w in held.shares:
            share = universe.shares.get(w.key) or universe.by_symbol(w.symbol)
            if share is not None and share.instrument_key in part.keys:
                symbols.append(share.trading_symbol)
        out.append(WatchlistOut(id=held.id, name=held.name, symbols=list(dict.fromkeys(symbols))))
    return out


def detail_out(
    part: SharesMarket,
    share: Instrument,
    s: ShareState,
    since: int,
    lines: Sequence[ChartPoint] = (),
) -> ShareDetailOut:
    """The share now, with its minutes from `since` on and the chart's `lines` at them."""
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
        lines=[overlay_out(p) for p in lines if p.minute_ts >= since],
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


@router.get("/shares/{symbol}/days", response_model=ShareDaysOut)
async def days(symbol: str, state: State) -> ShareDaysOut:
    """A year of daily candles to yesterday, and the daily chart's two averages. Empty in a
    replay, which has only its day."""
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
    chart = part.params().chart
    return ShareDaysOut(
        candles=[candle_out(c) for c in got],
        lines=[overlay_out(p) for p in day_lines(got, chart.day_fast, chart.day_slow)],
    )


def _listed_share(part: SharesMarket, symbol: str) -> Instrument:
    share = part.universe.by_symbol(symbol) if part.universe is not None else None
    if share is None:
        raise HTTPException(404, f"{symbol.upper()} is not a share listed on NSE")
    return share


@router.get("/shares/{symbol}/news", response_model=list[HeadlineOut])
async def news(symbol: str, state: State) -> list[HeadlineOut]:
    """The share's headlines of the last days, newest first (spec §27.9). None in a replay."""
    part = _part(state)
    share = _listed_share(part, symbol)
    try:
        got = await part.headlines(share)
    except LoginNeededError as exc:
        raise HTTPException(409, "log in to fetch the headlines") from exc
    except Exception as exc:
        raise HTTPException(502, "the headlines could not be fetched") from exc
    return [
        HeadlineOut(
            heading=h.heading,
            summary=h.summary,
            link=h.link,
            published_ts=h.published_ts,
            symbols=list(h.symbols),
        )
        for h in got
    ]


@router.get("/shares/{symbol}/events", response_model=list[CompanyEventOut])
async def events(symbol: str, state: State) -> list[CompanyEventOut]:
    """The share's company events, past and to come, the latest first (spec §27.9). None in a
    replay."""
    part = _part(state)
    share = _listed_share(part, symbol)
    try:
        got = await part.events(share)
    except LoginNeededError as exc:
        raise HTTPException(409, "log in to fetch the company events") from exc
    except Exception as exc:
        raise HTTPException(502, "the company events could not be fetched") from exc
    return [
        CompanyEventOut(
            kind=e.kind,
            ex_day=e.ex_day.isoformat(),
            label=e.label,
            note=e.note,
            amount=e.amount,
            gives=e.gives,
            per=e.per,
        )
        for e in got
    ]


# -- watchlists (spec §27.8). Under a path of their own: `/shares/{symbol}` would take them. --


def _changed(part: SharesMarket, change: Callable[[], object]) -> SharesOut:
    """Make a change to the watchlists and answer with the list as it then is; 404 for a list
    there is not, 409 with the reason for a change that is refused."""
    try:
        change()
    except NoWatchlistError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ShareListError, WatchlistError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return shares_out(part)


@router.post("/share-lists", response_model=SharesOut)
async def new_watchlist(body: WatchlistIn, state: State) -> SharesOut:
    """A new, empty watchlist."""
    part = _part(state)
    return _changed(part, lambda: part.new_watchlist(body.name))


@router.put("/share-lists/{list_id}", response_model=SharesOut)
async def rename_watchlist(list_id: int, body: WatchlistIn, state: State) -> SharesOut:
    part = _part(state)
    return _changed(part, lambda: part.rename_watchlist(list_id, body.name))


@router.post("/share-lists/{list_id}/move", response_model=SharesOut)
async def move_watchlist(list_id: int, body: WatchlistMoveIn, state: State) -> SharesOut:
    part = _part(state)
    return _changed(part, lambda: part.move_watchlist(list_id, body.to))


@router.delete("/share-lists/{list_id}", response_model=SharesOut)
async def delete_watchlist(list_id: int, state: State) -> SharesOut:
    """The watchlist goes; a share on no other leaves the list, unless something keeps it."""
    part = _part(state)
    return _changed(part, lambda: part.delete_watchlist(list_id))


@router.post("/share-lists/{list_id}/shares/{symbol}", response_model=SharesOut)
async def watch(list_id: int, symbol: str, state: State) -> SharesOut:
    """Put any share on NSE on a watchlist."""
    part = _part(state)
    return _changed(part, lambda: part.watch_on(list_id, symbol))


@router.delete("/share-lists/{list_id}/shares/{symbol}", response_model=SharesOut)
async def unwatch(list_id: int, symbol: str, state: State) -> SharesOut:
    part = _part(state)
    return _changed(part, lambda: part.unwatch_on(list_id, symbol))
