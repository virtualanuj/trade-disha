"""How a market has its shares bought and sold on paper, without knowing who does it (spec
§8.12).

A share is not a trade with an end: it is bought and sold by orders that may wait or fill in
parts, and what is held adds up over them. So shares have a book of their own beside
`core:engine/trading.py:TradeBook`. The market gives a `ShareBookSpec` and drives the
`ShareBook` it gets. Nothing here places a real order.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, time
from typing import TYPE_CHECKING, Literal, Protocol

from tradedisha.core.clock import MarketClock

if TYPE_CHECKING:
    from tradedisha.core.engine.share_sessions import ShareDay
    from tradedisha.core.engine.trading import Price
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.feed.provider import Level


# OTHER: rights, a merger, a demerger, and anything that is not understood
EventKind = Literal["DIVIDEND", "BONUS", "SPLIT", "OTHER"]


@dataclass(frozen=True)
class CompanyEvent:
    """Something a company does to whoever holds its share on the evening before `ex_day`."""

    kind: EventKind
    ex_day: date
    label: str  # the dividend's type, or the event's name
    note: str  # the broker's words
    amount: float = 0.0  # a dividend's rupees a share
    gives: int = 1  # `gives` shares after it for every `per` before: a 3:1 bonus is 4 for 1
    per: int = 1


@dataclass(frozen=True)
class BuyIn:
    """Shares sold short on `sold_on` that nobody sold back: the exchange buys them in at its
    auction on `on` (spec §8.14)."""

    symbol: str
    key: str  # the instrument's, when they were sold
    sold_on: date
    on: date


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
    # the trader's own part of shares bought with borrowed money, % of their value; None: the
    # broker lends nothing on it, for the reason in `no_mtf`
    mtf_pct: float | None = None
    no_mtf: str | None = None
    closing_auction: bool = False  # its closing price is found in one (spec §8.16)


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
    # while an auction is on (spec §8.16): the price it would trade at as its orders stand, how
    # many shares, and what its price limits are reckoned from
    iep: float | None = None
    ieq: int | None = None
    ref_price: float | None = None

    @property
    def bid(self) -> float | None:
        """The best price a buyer is offering; None: there is none."""
        return self.depth[0][0] or None if self.depth else None

    @property
    def ask(self) -> float | None:
        return self.depth[0][2] or None if self.depth else None


def no_close(key: str, day: date) -> float | None:
    """The closing prices of a market that keeps none."""
    return None


def no_benchmark(day: date) -> float | None:
    """The index of a market that measures against none."""
    return None


@dataclass(frozen=True)
class ShareBookSpec:
    """What the shares market gives for its orders."""

    clock: MarketClock
    share: Callable[[str], ShareTerms | None]  # by symbol
    symbol_of: Callable[[str], str | None]  # by key: a company may take a new symbol
    quote: Callable[[str], ShareQuote | None]  # by key; None: no price yet
    feed_live: Callable[[], bool]  # in continuous trading
    # False (the synthetic feed, by default): orders at any hour, and no square-off on time
    enforce_hours: bool
    last_entry: Callable[[], time]  # no new intraday order after it
    square_off: Callable[[], time]  # intraday shares are sold, or bought back, then
    default_qty: Callable[[], int]  # what a new ticket starts with
    # the last stored tick at or before a moment, for a square-off missed
    last_recorded: Callable[[str, int], Price | None]
    day: ShareDay  # its sessions, the auctions included (spec §8.16)
    connected: Callable[[], bool]  # the feed's socket is up, whatever the hour
    # by key: its last price, or its previous close, where `quote` has none yet; `ts` is then 0
    known: Callable[[str], ShareQuote | None]
    # by key: its closing price of a day gone by, in the shares it counts now; None: not known
    close: Callable[[str, date], float | None] = no_close
    # the close, that day, of the index the shares kept are measured against (spec §8.18)
    benchmark: Callable[[date], float | None] = no_benchmark
    benchmark_name: str = ""  # as the page names it; empty: there is none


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

    def to_ask(self) -> list[str]:
        """The symbols whose company events matter: those held, and those just sold."""

    def in_doubt(self) -> list[str]:
        """Those of them whose price or ISIN changed as an event would, with none known."""

    def on_events(self, symbol: str, events: Sequence[CompanyEvent]) -> None:
        """All the broker lists for a share, each time it is asked."""

    def to_buy_in(self) -> list[BuyIn]:
        """The auctions that are over and whose cost is not known yet."""

    def buy_in(self, due: BuyIn, *, highest: float, close: float) -> None:
        """The share's highest price from the sale to the auction's day, and that day's close."""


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

    def to_ask(self) -> list[str]:
        return []

    def in_doubt(self) -> list[str]:
        return []

    def on_events(self, symbol: str, events: Sequence[CompanyEvent]) -> None:
        return

    def to_buy_in(self) -> list[BuyIn]:
        return []

    def buy_in(self, due: BuyIn, *, highest: float, close: float) -> None:
        return
