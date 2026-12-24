"""The shares' API bodies; `frontend/src/modules/shares/types.ts` mirrors them."""

from __future__ import annotations

from pydantic import BaseModel

from tradedisha.core.api.analysis import CandleOut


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


class ShareOut(BaseModel):
    """One share on the list."""

    symbol: str
    key: str
    name: str
    series: str
    fno: bool  # has futures and options: always on the list
    added: bool  # on it because the trader put it there
    tick_size: float
    lot_size: int
    live: ShareLiveOut


class SharesOut(BaseModel):
    """The list, those added by hand first; `reason` says why there is none."""

    shares: list[ShareOut]
    reason: str | None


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
    # while an auction is on (spec §8.16): the price it would trade at now, how many shares, and
    # what its price limits are reckoned from
    iep: float | None
    ieq: int | None
    ref_price: float | None
    depth: list[LevelOut]
    bars: list[CandleOut]


class ShareDayOut(BaseModel):
    """The open share's day so far, a minute a candle; it replaces the page's."""

    symbol: str
    candles: list[CandleOut]
