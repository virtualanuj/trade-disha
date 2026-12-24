"""Connections: how core and the markets reach a broker (spec §6.1).

A connection is infrastructure, shared by whichever markets need it; a market owns the
keys it asks for, never the connection. A connector package (`upstox`, `ctrader`, `coinbase`)
implements `Connection` and the capabilities it can serve, and declares itself in the
`tradedisha.connectors` entry-point group. A market asks for a role (`exchange_feed`,
`spot_metals`, `metal_futures`), and the settings bind each role to a connector. Every type
that crosses here is core's: no broker's JSON, URL or token.

`ConnectionHub` opens the bound connections a session needs, counts the keys each market
wants on each, and puts every connection's ticks on the one tick bus. Replay and synthetic
stand in for every connection at once (`StandIn`).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from importlib.metadata import entry_points
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.config import CoreSettings
from tradedisha.core.feed.bus import StampedTick, TickBus
from tradedisha.core.feed.provider import FeedHealth, MarketDataProvider
from tradedisha.core.store.feed_events import EventKind

if TYPE_CHECKING:
    import sqlite3

    import httpx
    from fastapi import APIRouter

    from tradedisha.core.engine.share_book import CompanyEvent
    from tradedisha.core.events import EventBus
    from tradedisha.core.feed.history import HistorySource
    from tradedisha.core.instruments.models import Instrument
    from tradedisha.core.market.candles import Candle
    from tradedisha.core.market.days import MarketDay
    from tradedisha.core.market.institutions import InstitutionDay
    from tradedisha.core.market.news import Headline

log = logging.getLogger(__name__)

CONNECTOR_GROUP = "tradedisha.connectors"

Role = Literal["exchange_feed", "spot_metals", "metal_futures"]
EXCHANGE_FEED: Role = "exchange_feed"  # NSE, MCX and NCD keys; required
SPOT_METALS: Role = "spot_metals"  # XAUUSD and XAGUSD; optional (only the world vote drops)
METAL_FUTURES: Role = "metal_futures"  # the world's gold and silver futures; optional
ROLES: tuple[Role, ...] = (EXCHANGE_FEED, SPOT_METALS, METAL_FUTURES)

# a connection's login: "not_required" on a feed that needs none (synthetic, replay)
AuthState = Literal["missing", "valid", "expired", "not_required", "not_configured"]
# "daily": made by the trader in the browser, each trading day; "token": a lasting one saved
# in Admin, so nothing but the app itself starts a new day (`AppState.renew_session`)
LoginKind = Literal["daily", "token"]
Segment = Literal["NSE_INDEX", "NSE_FO", "NCD_FO", "MCX_FO", "NSE_EQ"]

# A world spot symbol's key (XAUUSD -> CT|XAUUSD): the stored ticks use it, so every spot
# connector maps its symbols onto it (cTrader was the first). A side market (spec §15.2).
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
    prev_oi: int | None  # open interest at the previous close: today's baseline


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


# -- the connection -------------------------------------------------------------------


@runtime_checkable
class Connection(Protocol):
    """One broker connection: a login and a tick stream."""

    name: str

    @property
    def label(self) -> str:
        """How evidence and the page name the prices' source, e.g. cTrader (demo)."""
        ...

    def auth_state(self) -> AuthState: ...
    def login_kind(self) -> LoginKind: ...
    def open_stream(self) -> MarketDataProvider | None:
        """A new stream, not yet connected; None when it cannot open now (no credentials)."""

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        """Periodic upkeep (a token refresh), called every half second: None when there is
        nothing to do, else the work, which says whether the stream must open again."""

    async def close(self) -> None:
        """Release what the connection holds beyond a stream (its REST client)."""


@runtime_checkable
class Droppable(Protocol):
    async def drop(self) -> None:
        """Close the socket but keep the stream, to reconnect after the next login."""


@dataclass(frozen=True)
class ConnectionHealth:
    """One connection's state, as the health frame and the top bar read it."""

    state: str  # the stream's: connecting, connected, disconnected; "idle" without one
    last_tick_ts: int | None
    reconnects: int
    subscribed: int
    auth: AuthState
    limited: bool  # the broker refused the socket: too many open (its connection limit)


@dataclass
class ConnectorContext:
    """What a connector is opened with. `transport` lets tests fake the broker's REST."""

    settings: CoreSettings
    conn: sqlite3.Connection
    events: EventBus
    now_ms: Callable[[], int] = epoch_ms_now
    transport: httpx.AsyncBaseTransport | None = None


@dataclass(frozen=True)
class ConnectorDeclaration:
    """A connector package's entry in `tradedisha.connectors`."""

    name: str
    open: Callable[[ConnectorContext], Connection]
    # the connector's process settings (`core:config.py`): its keys, on core's
    settings_model: type[CoreSettings] = CoreSettings
    routers: tuple[APIRouter, ...] = ()
    # the latency hops of the prices it brings (`core:metrics/latency.py`, spec §13)
    latency_hops: tuple[str, ...] = ()
    # the kinds of feed event it writes (`core:store/feed_events.py`, spec §13)
    event_kinds: tuple[EventKind, ...] = ()
    # Offline sources for the command-line tools (research): built from the settings and
    # the database, with no app running.
    history: Callable[[Path, float], HistorySource] | None = None
    instruments: Callable[[Path], InstrumentSource] | None = None


def installed_connectors() -> dict[str, ConnectorDeclaration]:
    """Every connector installed in this environment, by name."""
    out: dict[str, ConnectorDeclaration] = {}
    for ep in entry_points(group=CONNECTOR_GROUP):
        decl = ep.load()
        if isinstance(decl, ConnectorDeclaration):
            out[ep.name] = decl
    return out


def bindings(settings: CoreSettings, names: Sequence[str]) -> dict[Role, str]:
    """Role -> connector for the live feed, from the settings; an empty or unknown name
    leaves the role unbound."""
    wanted: dict[Role, str] = {
        EXCHANGE_FEED: settings.exchange_feed,
        SPOT_METALS: settings.spot_metals,
        METAL_FUTURES: settings.metal_futures,
    }
    return {role: name for role, name in wanted.items() if name and name in names}


class StandIn:
    """Replay or synthetic: one prebuilt stream standing in for every connection."""

    def __init__(self, provider: MarketDataProvider) -> None:
        self.name = provider.name
        self.label = provider.name
        self._provider: MarketDataProvider | None = provider

    def auth_state(self) -> AuthState:
        return "not_required"

    def login_kind(self) -> LoginKind:
        return "daily"

    def open_stream(self) -> MarketDataProvider | None:
        p, self._provider = self._provider, None  # played once
        return p

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        return None

    async def close(self) -> None:
        return None


# -- the hub --------------------------------------------------------------------------


@dataclass
class _Open:
    stream: MarketDataProvider
    task: asyncio.Task[None]


@dataclass
class _Wants:
    """A connection's wanted keys, in the order first asked for, and who wants each."""

    owners: dict[str, set[str]] = field(default_factory=dict)

    def add(self, owner: str, keys: Sequence[str]) -> list[str]:
        """The keys nobody wanted before."""
        new = []
        for k in keys:
            who = self.owners.setdefault(k, set())
            if not who:
                new.append(k)
            who.add(owner)
        return new

    def remove(self, owner: str, keys: Sequence[str]) -> list[str]:
        """The keys nobody wants any more."""
        gone = []
        for k in keys:
            who = self.owners.get(k)
            if who is None:
                continue
            who.discard(owner)
            if not who:
                del self.owners[k]
                gone.append(k)
        return gone


class ConnectionHub:
    """The session's connections: each role bound to one, keys counted per connection.

    A key two markets want (the gold near future, in macro and in bullion) is subscribed
    once and dropped only when neither wants it. `on_end` is awaited when a stream runs
    out of ticks (a replay's end).
    """

    def __init__(
        self,
        connections: Mapping[str, Connection],
        roles: Mapping[Role, str],
        bus: TickBus,
        *,
        on_end: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.connections = dict(connections)
        self.roles = dict(roles)
        self._bus = bus
        self._on_end = on_end
        self._wants: dict[str, _Wants] = {}
        self._open: dict[str, _Open] = {}
        self._restarting: set[asyncio.Task[None]] = set()

    def bind(self, role: Role, connection: Connection) -> None:
        """Bind `role` to `connection`, adding it to the hub; opened by `open` or `restart`."""
        self.connections[connection.name] = connection
        self.roles[role] = connection.name

    def bound(self, role: Role) -> Connection | None:
        name = self.roles.get(role)
        return self.connections.get(name) if name is not None else None

    def stream(self, role: Role) -> MarketDataProvider | None:
        name = self.roles.get(role)
        opened = self._open.get(name) if name is not None else None
        return opened.stream if opened is not None else None

    def wanted(self, name: str) -> list[str]:
        w = self._wants.get(name)
        return list(w.owners) if w is not None else []

    def owners(self, key: str) -> set[str]:
        """Who wants `key`, on any connection."""
        return {o for w in self._wants.values() for o in w.owners.get(key, ())}

    def want(self, owner: str, role: Role, keys: Sequence[str]) -> None:
        """Before `open`: what `owner` starts with on `role` (no network)."""
        name = self.roles.get(role)
        if name is not None:
            self._wants.setdefault(name, _Wants()).add(owner, keys)

    async def change(
        self, owner: str, role: Role, add: Sequence[str], remove: Sequence[str]
    ) -> None:
        """After `open`: subscribe the keys nobody had, drop those nobody wants now."""
        name = self.roles.get(role)
        if name is None:
            return
        wants = self._wants.setdefault(name, _Wants())
        new, gone = wants.add(owner, add), wants.remove(owner, remove)
        opened = self._open.get(name)
        if opened is None:
            return
        if new:
            await opened.stream.subscribe(new)
        if gone:
            await opened.stream.unsubscribe(gone)

    async def open(self) -> None:
        """Every bound connection something is wanted on: its stream opened, connected and
        subscribed (the exchange feed first), and pumped onto the bus."""
        for name in dict.fromkeys(self.roles.values()):
            if name in self._wants:
                await self._start(name)

    async def _start(self, name: str) -> None:
        """Its upkeep first (a token due for refresh is refreshed before the socket opens),
        then the stream."""
        conn = self.connections[name]
        work = conn.housekeeping(epoch_ms_now())
        if work is not None:
            try:
                await work
            except Exception as exc:
                log.warning("%s upkeep failed: %s", name, type(exc).__name__)
        stream = conn.open_stream()
        if stream is None:
            return
        try:
            await stream.connect()
            await stream.subscribe(self.wanted(name))
        except BaseException:
            with contextlib.suppress(Exception):
                await stream.close()  # never left open half-started
            raise
        task = asyncio.create_task(self._pump(name, stream), name=f"feed-{name}")
        self._open[name] = _Open(stream, task)

    async def _pump(self, name: str, stream: MarketDataProvider) -> None:
        try:
            async for tick in stream.ticks():
                self._bus.publish(StampedTick(tick, epoch_ms_now()))
        except Exception:
            log.exception("%s stream failed", name)
            return
        if self._on_end is not None:
            await self._on_end(name)

    async def restart(self, name: str) -> None:
        """Close `name`'s stream and open a new one on the same keys (new credentials)."""
        await self._stop(name)
        if name in self.connections and name in self.roles.values() and name in self._wants:
            await self._start(name)

    async def _stop(self, name: str) -> None:
        opened = self._open.pop(name, None)
        if opened is None:
            return
        with contextlib.suppress(Exception):
            await opened.stream.close()
        opened.task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await opened.task

    async def close(self) -> None:
        for t in list(self._restarting):
            t.cancel()
        for name in list(self._open):
            await self._stop(name)

    def housekeeping(self, now_ms: int) -> None:
        """Each bound connection's upkeep, in the background (a refreshed token opens its
        stream again); one at a time."""
        if self._restarting:
            return
        for name in dict.fromkeys(self.roles.values()):
            work = self.connections[name].housekeeping(now_ms)
            if work is None:
                continue
            task = asyncio.create_task(self._upkeep(name, work), name=f"upkeep-{name}")
            self._restarting.add(task)
            task.add_done_callback(self._restarting.discard)

    async def _upkeep(self, name: str, work: Awaitable[bool]) -> None:
        try:
            if await work:
                await self.restart(name)
        except Exception as exc:
            log.warning("%s upkeep failed: %s", name, exc)

    def health(self) -> dict[str, ConnectionHealth]:
        """Each bound connection: its stream's state and its login."""
        out: dict[str, ConnectionHealth] = {}
        for name in dict.fromkeys(self.roles.values()):
            c = self.connections[name]
            opened = self._open.get(name)
            h: FeedHealth | None = opened.stream.health() if opened is not None else None
            out[name] = ConnectionHealth(
                state=h.state if h is not None else "idle",
                last_tick_ts=h.last_tick_ts if h is not None else None,
                reconnects=h.reconnects if h is not None else 0,
                subscribed=h.subscribed if h is not None else 0,
                auth=c.auth_state(),
                limited=h.limited if h is not None else False,
            )
        return out
