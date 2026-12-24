"""The one interface every market-data source satisfies."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

FeedState = Literal["connecting", "connected", "disconnected"]

# One level of the order book: (bid, quantity bid, ask, quantity asked); 0 where a side is empty.
type Level = tuple[float, int, float, int]


@dataclass(frozen=True, slots=True)
class Tick:
    """One market-data update for one instrument. `None` means "unchanged"."""

    key: str
    ts: int  # exchange timestamp, epoch ms
    ltp: float
    volume: int | None = None  # cumulative day volume
    oi: int | None = None
    bid: float | None = None
    ask: float | None = None
    iv: float | None = None
    delta: float | None = None
    close_prev: float | None = None
    bid_qty: int | None = None  # quantity at the best bid
    ask_qty: int | None = None
    bid_qty5: int | None = None  # quantity over the five book levels
    ask_qty5: int | None = None
    tbq: int | None = None  # total buy quantity pending on the exchange
    tsq: int | None = None
    atp: float | None = None  # exchange average traded price (its VWAP)
    ltq: int | None = None  # last traded quantity
    day_open: float | None = None  # the feed's day candle; sent for MCX futures (spec §23.1)
    day_high: float | None = None
    day_low: float | None = None
    # An option's other greeks, each for one unit of the option: delta's change per point of the
    # underlying, ₹ a calendar day, ₹ per point of IV and ₹ per point of the interest rate
    # (spec §19.2). The feed sends the four together.
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None
    rho: float | None = None
    depth: tuple[Level, ...] | None = None  # the book's five levels, best first; shares only
    # A share's opening or closing auction (spec §8.16). The feed sends them while one is on, so
    # here None means there is none, not "unchanged".
    iep: float | None = None  # the price it would trade at now, as the orders stand
    ieq: int | None = None  # and how many shares
    ref_price: float | None = None  # what its price limits are reckoned from


@dataclass(frozen=True)
class SubscriptionChange:
    """Instrument keys to subscribe and drop after a window moved or a contract rolled;
    `index` is a label (an index, or a metal's options)."""

    index: str
    add: list[str]
    remove: list[str]


@dataclass(frozen=True, slots=True)
class FeedHealth:
    """One stream's health, as the provider reports it."""

    state: FeedState
    last_tick_ts: int | None
    reconnects: int
    subscribed: int
    provider: str
    limited: bool = False  # the broker refused the socket: past its connection limit


class MarketDataProvider(Protocol):
    """Live (Upstox), synthetic, and replay providers are interchangeable behind this."""

    name: str

    async def connect(self) -> None: ...
    async def subscribe(self, keys: list[str]) -> None: ...
    async def unsubscribe(self, keys: list[str]) -> None: ...
    def ticks(self) -> AsyncIterator[Tick]: ...
    async def close(self) -> None: ...
    def health(self) -> FeedHealth: ...
