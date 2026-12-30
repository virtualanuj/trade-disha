"""How a market has its signals paper-traded, without knowing who does it (spec §28).

A market gives its rules and prices as a `BookSpec` and gets a `TradeBook`, which it calls
at fixed points of its pipeline: every tick, every bias after the signals have seen it, the
half-second timer, and an outage. The session's `Trading` opens the books: the paper-trade
desk (`trade/desk.py`), or `NoTrades` in an app without trades. Nothing here places a real
order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Literal, Protocol

from tradedisha.core.clock import IST, MarketClock, ist_to_ms
from tradedisha.core.engine.share_book import NoShareBook, ShareBook, ShareBookSpec
from tradedisha.core.engine.signal_common import Direction, ManualContract, Signal, SignalStore

if TYPE_CHECKING:
    from tradedisha.core.engine.bias_common import BiasComputed
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.feed.provider import SubscriptionChange, Tick
    from tradedisha.core.store.ticks import TickTable


# which charges a market's orders pay: an index option's on its premium, or a commodity
# future's on its full value
ChargeSchedule = Literal["option", "future"]


@dataclass(frozen=True)
class Price:
    """An instrument's latest tick as a trade sees it: the last price, and the best bid and
    ask quoted with it."""

    ltp: float
    ts: int
    bid: float | None = None
    ask: float | None = None

    @classmethod
    def of(cls, t: Tick) -> Price:
        return cls(t.ltp, t.ts, t.bid, t.ask)

    def to_open(self, side: int) -> float:
        """What a trade opens at: a buyer (`side` +1) pays the ask, a seller (-1) gets the
        bid. Without a usable quote, the last price."""
        if self.bid is None or self.ask is None or not 0 < self.bid <= self.ask:
            return self.ltp
        return self.ask if side > 0 else self.bid

    def to_close(self, side: int) -> float:
        """What closing a trade of that side gives: the other side of the quote."""
        return self.to_open(-side)


def held_owner(market: str) -> str:
    """The connection hub's owner name for the contracts of a market's open trades."""
    return f"{market}_held"


class SignalSource(Protocol):
    """What a book needs from a market's signal engine."""

    active: dict[str, Signal]
    store: SignalStore

    def mark_traded(self, signal_id: str, now_ms: int) -> Signal | None: ...
    def levels_at(self, s: Signal, price: float) -> tuple[float, float]: ...
    def manual_contract(
        self, index: str, direction: Direction, strike: float | None, contract: str | None = None
    ) -> ManualContract | None: ...
    def trade_contract(self, s: Signal) -> ManualContract | None: ...
    def default_levels(self, c: ManualContract, price: float) -> tuple[float, float]: ...


@dataclass(frozen=True)
class TradeRules[P]:
    """One market's paper-trading rules, over its own parameters `P`."""

    owns: Callable[[str], bool]  # which `index` values this market trades
    square_off: Callable[[P], time]
    # the minutes before a contract stops trading by which an intraday trade is closed at
    # the latest, as a broker closes them
    before_close: Callable[[P], int]
    # when a contract stops trading: (its expiry, ISO, and the day) -> the time on that day
    closes: Callable[[str, date], time]
    lots: Callable[[P, ManualContract], int]  # the default for a contract
    charges: ChargeSchedule
    tick: float  # the exchange's price step: targets and stops are rounded to it
    # the margin the bank holds while a trade is open: (params, index, the order's value).
    # None: the contract is paid for in full (an option)
    margin: Callable[[P, str, float], float] | None = None
    # why no trade may be opened now, if anything: (now, params) -> reason
    entry_block: Callable[[int, P], str | None] | None = None
    # the last time a trade may be opened by hand: (params, is expiry day) -> the signal
    # cut-off. Signal trades are not held to it.
    last_entry: Callable[[P, bool], time] | None = None
    # the last day a trade may be carried to: (params, the contract's expiry, the market's
    # clock) -> that day, at whose square-off it is closed, before any delivery. None: carried
    # to the expiry, and settled there at `expiry_price`
    last_carry: Callable[[P, str, MarketClock], date] | None = None
    # what an index option is settled against: (index, its expiry day) -> the index's price, or
    # None while it is not known
    expiry_price: Callable[[str, date], float | None] | None = None

    def stops_at(self, clock: MarketClock, expiry: str, day: date) -> time:
        """When a contract of that expiry stops trading on `day`: with the market, on a day
        the market closes at another time than usual."""
        return clock.other_close(day) or self.closes(expiry, day)

    def intraday_ends(self, p: P, clock: MarketClock, expiry: str, day: date) -> int:
        """When the intraday day of a contract of that expiry ends on `day` (spec §28.1): the
        market's square-off time, but at the latest `before_close` minutes before the
        contract stops trading. Intraday trades are squared off then, none opens after, and
        the market's signals stop."""
        closes = datetime.combine(day, self.stops_at(clock, expiry, day), tzinfo=IST)
        wanted = datetime.combine(day, self.square_off(p), tzinfo=IST)
        return ist_to_ms(min(wanted, closes - timedelta(minutes=self.before_close(p))))


@dataclass(frozen=True)
class BookSpec[P]:
    """What a market gives for its trades. `price` is an instrument's latest tick;
    `last_recorded(key, ms)` its last stored tick at or before `ms`, for squaring off a
    trade left open on an earlier day. `enforce_hours` False (the synthetic feed, by
    default) drops the market-hours entry checks and the square-off on time."""

    rules: TradeRules[P]
    clock: MarketClock
    params: Callable[[], P]
    signals: SignalSource
    price: Callable[[str], Price | None]
    feed_live: Callable[[], bool]
    enforce_hours: bool
    last_recorded: Callable[[str, int], Price | None] | None = None
    # keeps the prices of an open trade's contract coming, whatever else drops its key
    # (`Session.hold`)
    hold: Callable[[SubscriptionChange], None] | None = None


class TradeBook(Protocol):
    """One market's trades, as the market drives them."""

    def on_tick(self, st: StampedTick) -> None:
        """Every tick of the market's instruments."""

    def on_bias(self, b: BiasComputed) -> None:
        """Each new bias, after the signal engine has had it."""

    def tick(self, now_ms: int) -> None:
        """The housekeeping timer, twice a second."""

    def mark_gap(self) -> None:
        """The feed was silent for a while."""

    def held_keys(self) -> list[str]:
        """The contracts of the open trades, whose prices the feed must keep sending."""

    def expired(self) -> list[tuple[str, date]]:
        """(index, expiry day) of the open trades waiting for what they settle at."""


class Trading(Protocol):
    """Opens a market's book; one per session."""

    def open_book[P](self, spec: BookSpec[P]) -> TradeBook: ...
    def open_share_book(self, spec: ShareBookSpec) -> ShareBook:
        """The shares' own (`core:engine/share_book.py`, spec §30.1)."""


class NoBook:
    """The book of an app without trades: every call does nothing."""

    def on_tick(self, st: StampedTick) -> None:
        return

    def on_bias(self, b: BiasComputed) -> None:
        return

    def tick(self, now_ms: int) -> None:
        return

    def mark_gap(self) -> None:
        return

    def held_keys(self) -> list[str]:
        return []

    def expired(self) -> list[tuple[str, date]]:
        return []


class NoTrades:
    """`Trading` in an app without trades."""

    def open_book[P](self, spec: BookSpec[P]) -> TradeBook:
        return NoBook()

    def open_share_book(self, spec: ShareBookSpec) -> ShareBook:
        return NoShareBook()


@dataclass(frozen=True)
class TradeSource:
    """Where a paper trade's chart reads its prices: the traded instrument's tick
    table, and its underlying (name, key, table), if known."""

    table: TickTable
    underlying: tuple[str, str, TickTable] | None


@dataclass(frozen=True)
class MarketTrading:
    """What a market tells the trade pages about itself (`MarketPart.trading`)."""

    owns: Callable[[str], bool]  # it trades this `index` (an index or a contract)
    source: Callable[[str], TradeSource]  # where a trade on that `index` reads its prices
    not_loaded: str  # why a trade cannot be placed before the market loads
    book: TradeBook | None  # once loaded
    clock: MarketClock  # the market's hours and holidays
