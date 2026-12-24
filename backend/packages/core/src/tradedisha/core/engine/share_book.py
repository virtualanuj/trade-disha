"""How a market has its shares bought and sold on paper, without knowing who does it (spec
§8.12).

A share is not a trade with an end: it is bought and sold by orders that may wait or fill in
parts, and what is held adds up over them. So shares have a book of their own beside
`core:engine/trading.py:TradeBook`. The market gives a `ShareBookSpec` and drives the
`ShareBook` it gets. Nothing here places a real order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
from typing import TYPE_CHECKING, Protocol

from tradedisha.core.clock import MarketClock

if TYPE_CHECKING:
    from tradedisha.core.engine.trading import Price
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.feed.provider import Level


@dataclass(frozen=True)
class ShareTerms:
    """A share as an order needs it."""

    key: str
    symbol: str
    name: str  # the company
    tick: float  # the price step
    lot: int  # orders are in multiples of it; 1 for most
    # trade-to-trade: every purchase is delivered, and nothing is sold before it has settled
    delivery_only: bool
    margin_pct: float | None  # what an intraday order holds, % of its value
    no_intraday: str | None = None  # why it has none, where `margin_pct` is None


@dataclass(frozen=True)
class ShareQuote:
    """A share as it stands: its last price, the five best levels, and the day's limits."""

    ltp: float
    ts: int
    depth: tuple[Level, ...] | None = None  # best first; None: the feed has sent none
    volume: int | None = None  # the day's so far
    prev_close: float | None = None
    lower_circuit: float | None = None
    upper_circuit: float | None = None

    @property
    def bid(self) -> float | None:
        """The best price a buyer is offering; None: there is none."""
        return self.depth[0][0] or None if self.depth else None

    @property
    def ask(self) -> float | None:
        return self.depth[0][2] or None if self.depth else None


@dataclass(frozen=True)
class ShareBookSpec:
    """What the shares market gives for its orders."""

    clock: MarketClock
    share: Callable[[str], ShareTerms | None]  # by symbol
    quote: Callable[[str], ShareQuote | None]  # by key; None: no price yet
    feed_live: Callable[[], bool]
    # False (the synthetic feed, by default): orders at any hour, and no square-off on time
    enforce_hours: bool
    last_entry: Callable[[], time]  # no intraday purchase after it
    square_off: Callable[[], time]  # intraday shares are sold then
    default_qty: Callable[[], int]  # what a new ticket starts with
    # the last stored tick at or before a moment, for a square-off missed
    last_recorded: Callable[[str, int], Price | None]


class ShareBook(Protocol):
    """The shares' orders and holdings, as the market drives them."""

    def on_tick(self, st: StampedTick) -> None:
        """Every tick of a share, once `quote` has it."""

    def tick(self, now_ms: int) -> None:
        """The housekeeping timer, twice a second."""

    def mark_gap(self) -> None:
        """The feed was silent for a while."""

    def held(self) -> list[str]:
        """The symbols held or with an order waiting: their prices must keep coming."""


class NoShareBook:
    """The share book of an app without trades: it holds nothing."""

    def on_tick(self, st: StampedTick) -> None:
        return

    def tick(self, now_ms: int) -> None:
        return

    def mark_gap(self) -> None:
        return

    def held(self) -> list[str]:
        return []
