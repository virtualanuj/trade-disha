"""The shares' API bodies; `frontend/src/modules/shares/types.ts` mirrors them."""

from __future__ import annotations

from pydantic import BaseModel

from tradedisha.core.api.analysis import CandleOut, OverlayOut
from tradedisha.core.engine.share_book import EventKind


class ShareLiveOut(BaseModel):
    """What of a share moves with its ticks, for the list: sent once a second, moved shares
    only."""

    symbol: str
    ltp: float | None
    ts: int | None  # its last tick; None: a quote, or nothing yet
    prev_close: float | None
    volume: int | None
    lower_circuit: float | None
    upper_circuit: float | None
    day_open: float | None
    day_high: float | None
    day_low: float | None


class ShareYearOut(BaseModel):
    """What a share's year to yesterday says of it (spec §27.6), for the list's rankings and
    the chart's levels."""

    high: float  # the 52-week high and low, before today
    low: float
    avg_volume: float | None  # a day's usual volume
    prev_high: float  # the day before's
    prev_low: float
    prev_close: float


class ShareOut(BaseModel):
    """One share on the list."""

    symbol: str
    key: str
    name: str
    series: str
    fno: bool  # has futures and options: always on the list
    added: bool  # on it because the trader put it on a watchlist
    tick_size: float
    lot_size: int
    live: ShareLiveOut
    year: ShareYearOut | None  # None until its days are read; always in a replay


class WatchlistOut(BaseModel):
    """One of the trader's watchlists (spec §27.8): its shares by symbol, in its order. One no
    longer listed on NSE is left out."""

    id: int
    name: str
    symbols: list[str]


class WatchlistIn(BaseModel):
    """A watchlist to make, or its new name."""

    name: str


class WatchlistMoveIn(BaseModel):
    """A watchlist's new place among the lists, from 0."""

    to: int


class SharesOut(BaseModel):
    """The list, those added by hand first; `reason` says why there is none."""

    shares: list[ShareOut]
    reason: str | None
    lists: list[WatchlistOut]  # the trader's watchlists, in their order
    # today's continuous trading, epoch ms: how much of it has gone scales a share's volume
    session_start: int | None
    session_end: int | None


class ShareFoundOut(BaseModel):
    """A share the search found; `listed`: on the trader's list already."""

    symbol: str
    name: str
    series: str
    listed: bool


class LevelOut(BaseModel):
    """One level of the book; None where that side has no more orders."""

    bid: float | None
    bid_qty: int | None
    ask: float | None
    ask_qty: int | None


class ShareDetailOut(BaseModel):
    """The open share as it stands, on its own socket at every move. `bars` are the minutes
    since the last frame, the one in progress last."""

    symbol: str
    live: ShareLiveOut
    day_open: float | None
    day_high: float | None
    day_low: float | None
    atp: float | None
    ltq: int | None
    tbq: int | None
    tsq: int | None
    # while an auction is on (spec §30.5): the price it would trade at now, how many shares, and
    # what its price limits are reckoned from
    iep: float | None
    ieq: int | None
    ref_price: float | None
    depth: list[LevelOut]
    bars: list[CandleOut]
    # the chart's lines at the closed minutes among `bars` (spec §27.7); the minute in progress
    # has none yet
    lines: list[OverlayOut]


class ShareDayOut(BaseModel):
    """The open share's day so far, a minute a candle; it replaces the page's."""

    symbol: str
    candles: list[CandleOut]
    lines: list[OverlayOut]  # the chart's lines, a point a candle


class CompanyEventOut(BaseModel):
    """Something a company does to whoever holds its share the evening before `ex_day` (spec
    §27.9)."""

    kind: EventKind
    ex_day: str  # ISO
    label: str  # the dividend's type, or the event's name
    note: str  # the broker's words
    amount: float  # a dividend's rupees a share, else 0
    gives: int  # `gives` shares after it for every `per` before
    per: int


class ShareDaysOut(BaseModel):
    """A year of a share's daily candles to yesterday, with the daily chart's two averages."""

    candles: list[CandleOut]
    lines: list[OverlayOut]
