"""What a market may ask a connection for (spec §6.1): the capabilities, as protocols, and what they
return. Every type is core's: no broker's JSON, URL or token."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

if TYPE_CHECKING:
    from tradedisha.core.engine.share_book import CompanyEvent
    from tradedisha.core.feed.history import HistCandle
    from tradedisha.core.instruments.models import Instrument
    from tradedisha.core.market.candles import Candle
    from tradedisha.core.market.days import MarketDay
    from tradedisha.core.market.institutions import InstitutionDay
    from tradedisha.core.market.news import Headline

Segment = Literal["NSE_INDEX", "NSE_FO", "NCD_FO", "MCX_FO", "NSE_EQ"]

# A world spot symbol's key (XAUUSD -> CT|XAUUSD): the stored ticks use it, so every spot
# connector maps its symbols onto it (cTrader was the first). A side market (spec §14.2).
SPOT_PREFIX = "CT|"


def spot_key(symbol: str) -> str:
    return f"{SPOT_PREFIX}{symbol}"


# A world futures contract's key (GOL-27JAN27 -> CB|GOL-27JAN27), Coinbase's being the first:
# the contract itself, so a recorded day says which one it was. A side market too.
FUTURES_PREFIX = "CB|"


def world_future_key(symbol: str) -> str:
    return f"{FUTURES_PREFIX}{symbol}"


class LoginNeededError(RuntimeError):
    """The broker refused the login, or there is none: log in in the app, then retry."""


# -- what the capabilities return -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Quote:
    """A full market quote; absent or non-positive prices are None."""

    ltp: float | None
    prev_close: float | None
    day_open: float | None
    day_high: float | None
    day_low: float | None
    lower_circuit: float | None
    upper_circuit: float | None


@dataclass(frozen=True)
class OptionSnapshot:
    key: str
    oi: int | None
    # open interest at the previous close, as the exchange settled it: today's baseline. Until
    # shortly before the open a broker may still give the close before that one (spec §5.3)
    prev_oi: int | None


@dataclass(frozen=True, slots=True)
class FuturesContract:
    """The world futures contract read for one metal."""

    symbol: str  # GOL-27JAN27
    expiry: date
    prev_close: float | None  # its last settlement price


_ALL_KINDS = frozenset({"FUT", "CE", "PE"})


@dataclass(frozen=True)
class InstrumentRequest:
    """Which instruments of one segment: `names` are the underlying symbols (NIFTY, GOLD,
    USDINR), or for `NSE_INDEX` the index rows' own names (Nifty 50), or for `NSE_EQ` the
    shares' symbols (RELIANCE); empty means every one. `kinds` filters the instrument types
    (an index row is always INDEX, a share EQ)."""

    segment: Segment
    names: frozenset[str]
    kinds: frozenset[str] = _ALL_KINDS


def futures(segment: Segment, names: Iterable[str]) -> InstrumentRequest:
    return InstrumentRequest(segment, frozenset(names), frozenset({"FUT"}))


def options(segment: Segment, names: Iterable[str]) -> InstrumentRequest:
    return InstrumentRequest(segment, frozenset(names), frozenset({"CE", "PE"}))


def all_shares() -> InstrumentRequest:
    """Every share listed on NSE."""
    return InstrumentRequest("NSE_EQ", frozenset(), frozenset({"EQ"}))


# -- the capabilities -----------------------------------------------------------------


class LoginState(Protocol):
    def logged_in(self) -> bool: ...
    async def mark_expired(self) -> None:
        """The broker refused the login before its expiry: it reads as expired from now."""


class InstrumentSource(Protocol):
    """The tradable instruments of a day. `instruments` may fetch the day's files once;
    the others never touch the network (replay, research)."""

    async def instruments(
        self, day: date, requests: Sequence[InstrumentRequest]
    ) -> list[Instrument]: ...
    def recorded(self, day: date, requests: Sequence[InstrumentRequest]) -> list[Instrument] | None:
        """From the files kept for `day`; None when they were not kept."""

    def recorded_days(self, segment: Segment) -> list[date]:
        """Every day whose file for `segment` was kept, oldest first."""

    def copy_day(self, source_day: date, day: date, to_dir: Path) -> bool:
        """Keep `source_day`'s files in `to_dir` under `day`'s name, so a replay pointed at
        `to_dir` reads them for `day`. False when there were none."""

    def forget(self, day: date, holding: Collection[Segment]) -> list[str]:
        """Delete `day`'s kept files that list none of the `holding` segments (those with
        ticks still recorded that day); the names of the files deleted."""


class CandleSource(Protocol):
    """1-minute candles and daily ranges from a broker's history."""

    async def intraday(self, key: str, *, before_ms: int) -> list[Candle]:
        """Today's closed 1-minute candles before `before_ms`, oldest first."""

    async def day(self, key: str, day: date) -> list[Candle]:
        """A past day's 1-minute candles, oldest first."""

    async def days(
        self, key: str, first: date, last: date, *, expired_on: date | None = None
    ) -> list[Candle]:
        """The 1-minute candles of the past days from `first` to `last`, oldest first. A
        contract no longer listed needs its expiry, `expired_on`."""

    async def year_range(
        self, key: str, today: date, *, traded_only: bool = False
    ) -> tuple[float, float] | None:
        """(high, low) over the year to yesterday; `traded_only` skips days with no volume."""


class DailyCandleSource(Protocol):
    async def daily(self, key: str, first: date, last: date) -> list[Candle]:
        """One candle per trading day from `first` to `last`, both past, oldest first; each
        starts at its day's midnight (IST)."""


class QuoteSource(Protocol):
    async def ltp(self, keys: list[str]) -> dict[str, float]:
        """Last price per key; raises unless every key has one."""

    async def quotes(self, keys: list[str]) -> dict[str, Quote]:
        """Full quote per key; keys the broker leaves out are missing."""


class OptionChainSource(Protocol):
    async def snapshot(self, underlying_key: str, expiry: date) -> dict[str, OptionSnapshot]:
        """Every leg of one expiry's chain, by instrument key."""


class ExpiredOptionSource(Protocol):
    async def expired_options(self, underlying_key: str, expiry: date) -> list[Instrument]:
        """Every option of an expiry that has passed, in any order, under the keys they had
        while listed; empty when the broker has none."""

    async def expired_minutes(
        self, key: str, expiry: date, first: date, last: date
    ) -> list[HistCandle]:
        """One of those contracts' 1-minute candles from `first` to `last`, with its open
        interest, oldest first."""


class NewsSource(Protocol):
    async def headlines(self, stocks: Mapping[str, str]) -> list[Headline]:
        """Headlines for these stocks (instrument key -> symbol), newest first."""


class InstitutionSource(Protocol):
    async def institution_days(self, first: date, last: date) -> list[InstitutionDay]:
        """What FIIs and DIIs bought and sold on the days from `first` to `last`, in any
        order. A day not published yet is missing."""


class ShareMargins(Protocol):
    async def intraday_margins(self, day: date) -> dict[str, float]:
        """What an intraday order in each share holds, % of its value, by instrument key. A
        share left out has no intraday. Needs no login."""

    async def funded_margins(self, day: date) -> dict[str, float]:
        """The trader's own part of a purchase with money borrowed from the broker, % of its
        value, by instrument key. On a share left out it lends nothing. Needs no login."""


class CompanyEventSource(Protocol):
    async def company_events(self, key: str) -> list[CompanyEvent]:
        """The dividends, bonuses, splits and other events the broker lists for a share, past
        and to come, in any order. Raises when it cannot be asked: none is an empty list."""


@runtime_checkable
class MarketDaySource(Protocol):
    async def market_days(self) -> list[MarketDay]:
        """The days of this year that NSE and MCX are shut or keep other hours, and those only
        the banks are shut. Needs no login."""


class QuotesAndCandles(QuoteSource, CandleSource, Protocol):
    """A start quote and a year range: what the side markets read at start."""


class ExchangeRest(
    LoginState,
    InstrumentSource,
    CandleSource,
    DailyCandleSource,
    QuoteSource,
    OptionChainSource,
    ExpiredOptionSource,
    NewsSource,
    InstitutionSource,
    ShareMargins,
    CompanyEventSource,
    Protocol,
):
    """Everything the `exchange_feed` connection serves over REST."""


@runtime_checkable
class FuturesSource(Protocol):
    async def front_contracts(self, codes: Mapping[str, str]) -> dict[str, FuturesContract]:
        """Each metal's most traded dated contract now, for metal -> the contracts' root
        code (gold -> GOL); a metal with none is missing. Raises when it cannot be asked."""


@runtime_checkable
class SpotHistory(Protocol):
    """A spot (or world futures) connection's own backfill: what the first connect fetched
    (closed minutes and the previous close) and the minutes a reconnect found missing. The
    session sets the hooks before the stream opens."""

    on_history: Callable[[str, list[Candle], float | None], None] | None
    on_gap: Callable[[str, list[Candle]], None] | None

    def key_for(self, symbol: str) -> str: ...
