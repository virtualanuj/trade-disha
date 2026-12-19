"""How a market has its signals paper-traded, without knowing who does it (spec §8).

A market gives its rules and prices as a `BookSpec` and gets a `TradeBook`, which it calls
at fixed points of its pipeline: every tick, every bias after the signals have seen it, the
half-second timer, and an outage. The session's `Trading` opens the books: the paper-trade
desk (`trade/desk.py`), or `NoTrades` in an app without trades. Nothing here places a real
order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
from typing import TYPE_CHECKING, Protocol

from tradedisha.core.clock import MarketClock
from tradedisha.core.engine.signal_common import Direction, ManualContract, Signal, SignalStore

if TYPE_CHECKING:
    from tradedisha.core.engine.bias_common import BiasComputed
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.store.ticks import TickTable


@dataclass(frozen=True)
class Price:
    ltp: float
    ts: int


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
    lots: Callable[[P, ManualContract], int]  # the default for a contract
    # round-trip cost for the whole trade, fixed at entry: (params, entry price, qty, lots)
    cost: Callable[[P, float, int, int], float]
    # money the paper bank blocks while the trade is open: (params, index, entry, qty, cost)
    block: Callable[[P, str, float, int, float], float]
    # why no trade may be opened now, if anything: (now, params) -> reason (E18)
    entry_block: Callable[[int, P], str | None] | None = None
    # the last time a trade may be opened by hand: (params, is expiry day) -> the signal
    # cut-off (E23). Signal trades are not held to it.
    last_entry: Callable[[P, bool], time] | None = None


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


class Trading(Protocol):
    """Opens a market's book; one per session."""

    def open_book[P](self, spec: BookSpec[P]) -> TradeBook: ...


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


class NoTrades:
    """`Trading` in an app without trades."""

    def open_book[P](self, spec: BookSpec[P]) -> TradeBook:
        return NoBook()


@dataclass(frozen=True)
class TradeSource:
    """Where a paper trade's chart reads its prices (E74): the traded instrument's tick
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
