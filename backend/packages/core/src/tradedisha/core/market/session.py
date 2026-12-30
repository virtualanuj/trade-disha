"""The session: the connections, the tick bus and the stores, driving each market's part.

Generic here: the connection hub, the tick bus and its first consumer (prices, recording,
latency), the tick and candle stores, the chart's bars, gap repair, subscription changes,
the housekeeping loop and health. Everything a market does (NSE's chains and engines,
bullion's desk, macro's tracker) is its `MarketPart` (`core:modules.py`), built with the
session and driven by it in the app's order.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import TYPE_CHECKING, cast

from tradedisha.core.clock import IST, DrivenClock, MarketClock, epoch_ms_now, ist_to_ms, ms_to_ist
from tradedisha.core.config import CoreSettings, hours_enforced
from tradedisha.core.connections.connector import (
    EXCHANGE_FEED,
    METAL_FUTURES,
    SPOT_METALS,
    Connection,
    Droppable,
    Role,
    bindings,
    installed_connectors,
)
from tradedisha.core.connections.hub import ConnectionHub
from tradedisha.core.connections.sources import ExchangeRest, InstrumentRequest, InstrumentSource
from tradedisha.core.connections.stand_in import StandIn
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.engine.trading import NoTrades, Price, Trading, held_owner
from tradedisha.core.events import CandlesRepaired, CtraderChanged, EventBus, FeedHealthChanged
from tradedisha.core.feed.bus import StampedTick, TickBus
from tradedisha.core.feed.provider import FeedHealth, MarketDataProvider, SubscriptionChange, Tick
from tradedisha.core.feed.replay import ReplayProvider
from tradedisha.core.feed.synthetic import SyntheticProvider
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.logs import timed
from tradedisha.core.market.candles import MINUTE_MS, Candle, CandleBuilder, CandleStore
from tradedisha.core.market.chart_bars import ChartBar, ChartBars, Interval
from tradedisha.core.market.days import MarketDays
from tradedisha.core.market.gap_backfill import GapQueue, repair_gap
from tradedisha.core.metrics.latency import LatencyTracker, hop
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.store.db import MEMORY, read_only
from tradedisha.core.store.feed_events import FeedEventLog
from tradedisha.core.store.owners import TickOwners
from tradedisha.core.store.ticks import SIDE_MARKET_SEGMENTS, TickStore, TickTable, table_for

if TYPE_CHECKING:
    from tradedisha.core.modules import AppModule, MarketPart

log = logging.getLogger(__name__)


@contextlib.contextmanager
def chore(name: str) -> Iterator[None]:
    """One housekeeping step: a failure is logged and stays local, so the square-off, the
    lapses and the gap tracking go on whatever else breaks."""
    try:
        yield
    except Exception:
        log.exception("housekeeping: %s failed", name)


CHART_COLS = ("volume", "bid", "ask")
"""what a chart's bar reads from a tick beside its price: the traded volume, and the quote
its trades are signed against"""

SIDE_ROLES = (SPOT_METALS, METAL_FUTURES)  # bound with the markets' hooks onto them


@dataclass
class LatestPrices:
    """Last LTP and timestamp per instrument key; what the WS hub reads. `last` is the whole
    last price with its quote, for the trades."""

    ltp: dict[str, float] = field(default_factory=dict)
    ts: dict[str, int] = field(default_factory=dict)
    close_prev: dict[str, float] = field(default_factory=dict)
    last: dict[str, Price] = field(default_factory=dict)

    def update(self, t: Tick) -> None:
        self.last[t.key] = Price.of(t)
        self.ltp[t.key] = t.ltp
        self.ts[t.key] = t.ts
        if t.close_prev is not None:
            self.close_prev[t.key] = t.close_prev


def parse_drop_ranges(specs: list[str], day: date) -> list[tuple[int, int]]:
    """`"10:05:00-10:07:30"` on the replay day -> (start_ms, end_ms). For fault injection."""
    out: list[tuple[int, int]] = []
    for spec in specs:
        lo, hi = (time.fromisoformat(part.strip()) for part in spec.split("-", 1))
        out.append(
            (
                ist_to_ms(datetime.combine(day, lo, tzinfo=IST)),
                ist_to_ms(datetime.combine(day, hi, tzinfo=IST)),
            )
        )
    return out


def _follow(settings: CoreSettings) -> sqlite3.Connection | None:
    """A reader's connection to the recording a replay follows (`replay_follow`), which can
    write nothing there; None without one."""
    if settings.feed_provider != "replay" or settings.replay_follow is None:
        return None
    if not settings.replay_follow.is_file():
        raise RuntimeError(f"replay_follow: no database at {settings.replay_follow}")
    conn = read_only(settings.replay_follow)
    conn.row_factory = sqlite3.Row
    return conn


def _default_modules(settings: CoreSettings) -> list[AppModule]:
    """The settings' app's markets (`TRADEDISHA_APP`), for a session built on its own."""
    from tradedisha.core.modules import app_modules, select_app  # noqa: PLC0415

    return app_modules(select_app(settings.app))


class Session:
    """Start -> each market loads -> connect -> subscribe -> pump ticks -> stop."""

    hub: ConnectionHub | None = None  # the feeds, once `_start` opens them
    started_day: date | None = None  # the IST day `start` ran on
    started_at: datetime | None = None  # when, on the market clock

    def __init__(  # noqa: PLR0913 -- injected collaborators
        self,
        settings: CoreSettings,
        conn: sqlite3.Connection,
        clock: MarketClock,
        *,
        bus: EventBus,
        latency: LatencyTracker,
        params: Callable[[], ParameterSet],
        driven_clock: DrivenClock | None = None,
        connections: Mapping[str, Connection] | None = None,
        modules: Sequence[AppModule] | None = None,
        market_days: MarketDays | None = None,
    ) -> None:
        # Only what needs no network: the tick bus, the stores and each market's part; the
        # markets load in `_start`. `_on_tick` is the bus's first consumer, so liveness
        # and prices are current before anything reads them.
        self.settings = settings
        # the app's connections by name (`core:connections/connector.py`); the live feed binds them
        # to roles, replay and synthetic stand in for them but read their recorded files
        self.connections: dict[str, Connection] = dict(connections or {})
        self.started = False
        self.enforce_hours = hours_enforced(settings)
        self._health_key: tuple[object, ...] | None = None
        self._start_lock = asyncio.Lock()
        self.feed_ended = asyncio.Event()  # set when the provider has no more ticks (replay)
        self.clock = clock  # the app's clock: its first market's hours
        self.market_days = market_days or MarketDays(conn)  # the exchanges' holidays (§4.1)
        self.events = bus
        self.latency = latency
        self.params = params
        # The version number of `params()`, when whoever built the session versions them.
        self.config_version: Callable[[], int | None] = lambda: None
        self.tick_bus = TickBus()
        # what a replay plays may be another app's recording, going on beside this one (§6.3)
        self._followed = _follow(settings)
        self.tick_store = TickStore(self._followed or conn)
        self.feed_log = FeedEventLog(conn, settings.app)
        self.prices = LatestPrices()
        self.candle_store = CandleStore(conn)
        self.replay_day: date | None = None
        self.bias_listeners: list[Callable[[BiasComputed], None]] = []
        self.signal_listeners: list[Callable[[Signal], None]] = []
        self.chart_bar_listeners: list[Callable[[ChartBar], None]] = []
        self._driven_clock = driven_clock
        self._conn = conn
        self._tasks: list[asyncio.Task[None]] = []
        self._chart_seeds: set[asyncio.Task[None]] = set()  # the day's bars being read in
        # (owner, change): the markets' subscription changes, queued from the tick path
        self._sub_changes: asyncio.Queue[tuple[str, SubscriptionChange]] = asyncio.Queue()
        self.tick_bus.subscribe(self._on_tick)
        self.modules: list[AppModule] = list(
            modules if modules is not None else _default_modules(settings)
        )
        # opens each market's book of trades (§28); an app without the `trade` feature has none
        self.trading: Trading = next(
            (t for m in self.modules if (t := m.trading(self)) is not None), NoTrades()
        )
        # each market's part, in the app's order (the order every hook runs in)
        self.markets: dict[str, MarketPart] = {}
        for module in self.modules:
            part = module.market(self)
            if part is not None:
                self.markets[module.name] = part

    def market(self, name: str) -> MarketPart | None:
        """A market's part by name; the market packages give typed accessors."""
        return self.markets.get(name)

    @property
    def parts(self) -> list[MarketPart]:
        return list(self.markets.values())

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        """Idempotent: the login callback calls this once a token exists. A login on a
        later day replaces the whole session instead (`AppState.start_session`)."""
        async with self._start_lock:
            if not self.started:
                # the day the instruments are resolved for: `_start` can run past midnight
                at = self.clock.now()
                wired = (len(self.tick_bus), len(self.bias_listeners))
                try:
                    await self._start()
                except BaseException:
                    await self._undo_start(*wired)
                    raise
                self.started = True
                self.started_day = at.date()
                self.started_at = at

    async def _undo_start(self, consumers: int, bias_listeners: int) -> None:
        """A failed `_start`, taken back so a retry starts clean: its tasks cancelled, its
        feeds closed, and what it put on the tick bus, the bias listeners and the chart
        taken off (each attempt would otherwise add its own, and every tick would reach
        the engines once per attempt). What was wired before it, such as the WebSocket
        hub's listeners, stays; each market goes back to unloaded."""
        await self._cancel_tasks()
        if self.hub is not None:
            with contextlib.suppress(Exception):
                await self.hub.close()
        self.hub = None
        self.tick_bus.truncate(consumers)
        del self.bias_listeners[bias_listeners:]
        self.__dict__.pop("chart", None)  # rebuilt, with no charts, on the next read
        while not self._sub_changes.empty():  # a change queued meanwhile
            self._sub_changes.get_nowait()
        for part in self.parts:
            part.undo()

    def fresh(self) -> Session:
        """A new, unstarted session built as this one was: a new day's clean start."""
        s = Session(
            self.settings,
            self._conn,
            self.clock,
            bus=self.events,
            latency=self.latency,
            params=self.params,
            driven_clock=self._driven_clock,
            connections=self.connections,
            modules=self.modules,
            market_days=self.market_days,
        )
        s.config_version = self.config_version
        return s

    async def _start(self) -> None:
        """Each market loads (instruments, backfill, its consumers onto the tick bus), in
        the app's order; then connect, subscribe and start the background tasks. The order
        of `tick_bus.subscribe` calls is the order consumers see each tick. The market the
        app cannot run without (NSE) raises from its load, before anything is wired; a
        failure after that point is taken back by `_undo_start`, so either way a failed
        start can simply be tried again."""
        today = self.clock.today()
        first = self.primary()
        for part in self.parts:
            with timed(log, f"{part.name}: load"):
                if part is first:
                    await part.load(today)
                else:
                    await self._load_soft(part, today)
        self.tick_bus.subscribe(self.chart.on_tick)  # every market's charts, whichever loaded
        if self.settings.feed_provider != "replay":  # a replay builds its day from its ticks
            with chore("chart bars"):
                self._seed_chart(today)
        self.hub = self._build_hub()
        keys = self._want_keys(self.hub)
        # no tick reaches the bus before this: the hub's pumps read the streams
        with timed(log, "connections: open"):
            await self.hub.open()
        name = self.hub.roles.get(EXCHANGE_FEED, self.settings.feed_provider)
        self.feed_log.write(epoch_ms_now(), "session_start", f"provider={name} keys={len(keys)}")
        self._tasks = [
            asyncio.create_task(self._housekeeping(), name="feed-housekeeping"),
            asyncio.create_task(self._apply_subscription_changes(), name="feed-resubscribe"),
        ]
        for part in self.parts:
            for i, coro in enumerate(part.tasks()):
                self._tasks.append(asyncio.create_task(coro, name=f"{part.name}-{i}"))

    async def _cancel_tasks(self) -> None:
        """Every background task of the session ended, the reads of the day's chart bars
        included (a thread already reading finishes by itself and its bars are dropped)."""
        tasks = [*self._tasks, *self._chart_seeds]
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        self._tasks = []

    async def _load_soft(self, part: MarketPart, today: date) -> None:
        """Load a market the app can run without. One that cannot is put back as it was
        before (what it put on the tick bus, the bias listeners and the chart taken off, as
        `_undo_start` does for them all), logged, and the others go on: an odd row in one
        market's instruments must not keep NIFTY from starting, on every retry (spec §4)."""
        consumers, listeners = len(self.tick_bus), len(self.bias_listeners)
        charts = self.chart.names
        try:
            await part.load(today)
        except Exception:
            log.exception("%s did not load; the app runs without it", part.name)
            self.tick_bus.truncate(consumers)
            del self.bias_listeners[listeners:]
            for name in self.chart.names:
                if name not in charts:
                    self.chart.drop(name)
            part.undo()

    @property
    def provider(self) -> MarketDataProvider | None:
        """The exchange feed's stream (NSE, MCX, NCD): None before `_start` opens it."""
        return self.hub.stream(EXCHANGE_FEED) if self.hub is not None else None

    def queue(self, owner: str) -> Callable[[SubscriptionChange], None]:
        """A market's subscription changes onto the queue, under its name."""
        return lambda change: self._sub_changes.put_nowait((owner, change))

    def hold(self, market: str) -> Callable[[SubscriptionChange], None]:
        """The contracts of a market's open trades, wanted under an owner of their own
        (`held_owner`): a chain that re-centres away from one does not drop its prices."""
        return self.queue(held_owner(market))

    def _held(self) -> list[tuple[str, Role, list[str]]]:
        """The contracts of trades open since before this start. The synthetic feed has no
        walk for a contract its chain does not know."""
        if self.settings.feed_provider == "synthetic":
            return []
        books = [(p.name, t.book) for p in self.parts if (t := p.trading()) is not None]
        return [(held_owner(m), EXCHANGE_FEED, b.held_keys()) for m, b in books if b is not None]

    def _starting_keys(self) -> list[tuple[str, Role, list[str]]]:
        """(owner, role, keys) for every market, in the order the feed subscribes them, then
        the open trades' contracts."""
        return [k for part in self.parts for k in part.starting_keys()] + self._held()

    def subscription_keys(self) -> list[str]:
        """Every key the exchange feed starts with, each once: a key two markets want (the
        gold and silver near futures, in bullion and macro) is subscribed once."""
        keys = [k for _, role, ks in self._starting_keys() if role == EXCHANGE_FEED for k in ks]
        return list(dict.fromkeys(keys))

    def _want_keys(self, hub: ConnectionHub) -> list[str]:
        """Each market's starting keys onto the hub. Returns the exchange feed's keys."""
        for owner, role, keys in self._starting_keys():
            if keys:
                hub.want(owner, role, keys)
        return self.subscription_keys()

    async def stop(self) -> None:
        """Cancel the tasks (an error on the way out is swallowed), close the feeds, then
        flush the buffered ticks and outcomes so nothing received is lost."""
        await self._cancel_tasks()
        if "gap_repairs" in self.__dict__:
            await self.gap_repairs.stop()
        if self.hub is not None:
            await self.hub.close()
        self.flush_ticks()
        for part in self.parts:
            part.stop()
        if self._followed is not None:
            self._followed.close()
        self.feed_log.write(
            epoch_ms_now(), "session_stop", f"ticks_written={self.tick_store.written}"
        )

    async def drop_feed(self) -> None:
        """After a logout: close the exchange socket and wait for the next login (spec §13.1).

        Everything else stays wired; with no ticks the feed reads as down (degraded mode,
        §4), and the provider reconnects by itself once a new token exists.
        """
        stream: object = self.provider
        if self.settings.feed_provider == "upstox" and isinstance(stream, Droppable):
            await stream.drop()
            self.feed_log.write(
                epoch_ms_now(),
                "logout",
                "socket closed until the next login",
                source=self.settings.exchange_feed,  # the connector whose login ended
            )

    # -- what the markets use ----------------------------------------------------

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    @property
    def _ticks_conn(self) -> sqlite3.Connection:
        """Where the recorded ticks are: the followed recording, or the app's own."""
        return self._conn if self._followed is None else self._followed

    @property
    def follows(self) -> bool:
        """A replay of today, going on as another app records it (`replay_follow`)."""
        return self._followed is not None

    def recorded_day(self) -> date:
        """The day a replay plays: today by the wall clock when it follows another app's
        recording; `replay_date` if set, else the latest recorded day in the
        app's first market's table (NSE's `ticks`; `share_ticks` in the shares app,
        `bullion_ticks` in the bullion app).
        Kept in `replay_day` once read."""
        if self.replay_day is None:
            if self.follows:
                self.replay_day = ms_to_ist(epoch_ms_now()).date()
            elif self.settings.replay_date:
                self.replay_day = date.fromisoformat(self.settings.replay_date)
            else:
                first: TickTable = next(
                    (p.table for p in self.parts if p.table is not None), "ticks"
                )
                days = self.recorded_ticks(first).recorded_days()
                if not days:
                    raise RuntimeError("replay requested but no recorded ticks exist")
                self.replay_day = days[0]
        return self.replay_day

    def exchange(self) -> ExchangeRest | None:
        """The live feed's `exchange_feed` connection, for its REST; None on another feed."""
        if self.settings.feed_provider != "upstox":
            return None
        c = self.connections.get(self.settings.exchange_feed)
        return cast("ExchangeRest", c) if c is not None else None

    def rest(self) -> ExchangeRest | None:
        """The exchange connection's REST while it has a login."""
        rest = self.exchange()
        return rest if rest is not None and rest.logged_in() else None

    @functools.cached_property
    def _instrument_files(self) -> InstrumentSource | None:
        """The exchange connector's kept instrument files: a replay reads the recorded
        day's from them, with no network. Without its connection (the replay tools build
        no app), the connector's offline source over `data_dir`."""
        name = self.settings.exchange_feed
        c = self.connections.get(name)
        if c is not None:
            return cast("InstrumentSource", c)
        decl = installed_connectors().get(name)
        if decl is None or decl.instruments is None:
            return None
        return decl.instruments(self.settings.data_dir)

    def files(self) -> InstrumentSource | None:
        return self._instrument_files

    async def recorded(
        self, day: date, requests: list[InstrumentRequest]
    ) -> list[Instrument] | None:
        """A day's instruments from the kept files; None without them."""
        files = self.files()
        if files is None:
            return None
        return await asyncio.to_thread(files.recorded, day, requests)

    def spot_connection(self) -> Connection | None:
        """The live feed's spot connection, when the settings bind one and it is set up."""
        if self.settings.feed_provider != "upstox":
            return None
        c = self.connections.get(self.settings.spot_metals)
        return c if c is not None and c.auth_state() != "not_configured" else None

    def futures_connection(self) -> Connection | None:
        """The live feed's world futures connection, when the settings bind one."""
        if self.settings.feed_provider != "upstox":
            return None
        return self.connections.get(self.settings.metal_futures)

    def price(self, key: str) -> Price | None:
        return self.prices.last.get(key)

    def is_side_market(self, key: str) -> bool:
        """MCX, currency, spot and share keys: never the index candles, index liveness or
        `ticks`.

        Judged by segment as well as by the markets' keys, so a replayed MCX or currency
        tick whose market did not load still stays out of the index pipeline.
        """
        return key.startswith(SIDE_MARKET_SEGMENTS) or any(p.side_key(key) for p in self.parts)

    def on_bias(self, b: BiasComputed) -> None:
        for fn in self.bias_listeners:
            fn(b)

    def on_signal(self, s: Signal) -> None:
        for fn in self.signal_listeners:
            fn(s)

    # -- connections ---------------------------------------------------------------

    def _build_hub(self) -> ConnectionHub:
        """The live feed: the app's connections, each role bound as the settings say.
        Replay and synthetic: one stream standing in for the exchange feed."""
        s = self.settings
        if s.feed_provider == "upstox":
            roles = bindings(s, list(self.connections))
            hub = ConnectionHub(
                self.connections,
                {r: n for r, n in roles.items() if r not in SIDE_ROLES},
                self.tick_bus,
                on_end=self._stream_ended,
            )
            for role in SIDE_ROLES:
                conn = self.connections.get(roles.get(role, ""))
                if conn is not None:
                    self._bind(hub, role, conn)
            return hub
        # A replay's spot ticks are in its own recording; the synthetic feed has none.
        stand_in = StandIn(self._stand_in_stream())
        return ConnectionHub(
            {stand_in.name: stand_in},
            {EXCHANGE_FEED: stand_in.name},
            self.tick_bus,
            on_end=self._stream_ended,
        )

    def _bind(self, hub: ConnectionHub, role: Role, conn: Connection) -> None:
        hub.bind(role, conn)
        for part in self.parts:
            part.on_bind(role, conn)

    def bind(self, role: Role, conn: Connection) -> None:
        """Bind a side role to `conn` on a started session; `restart_role` opens it. The
        live start binds the settings' connections itself; tests bind cTrader and Coinbase
        beside the synthetic feed, which walks neither."""
        if self.hub is None:
            raise RuntimeError("the session has not started")
        self._bind(self.hub, role, conn)

    async def restart_role(self, role: Role) -> None:
        """New credentials for the connection bound to `role`: open it again with them, no
        app restart. A session that has not started does nothing (its start opens it
        anyway)."""
        hub = self.hub
        name = hub.roles.get(role) if hub is not None else None
        if not self.started or hub is None or name is None:
            return
        for part in self.parts:
            part.before_restart(role)
        await hub.restart(name)
        if role == SPOT_METALS:
            await self.events.publish(CtraderChanged(hub.connections[name].auth_state()))

    async def _stream_ended(self, name: str) -> None:
        """A stream ran out of ticks (a replay's end): only the exchange feed's counts."""
        if self.hub is not None and self.hub.roles.get(EXCHANGE_FEED) == name:
            self.feed_ended.set()
            await self._publish_health()

    def uses_side_ticks(self) -> bool:
        return any(p.uses_side_ticks() for p in self.parts)

    def recorded_ticks(self, table: TickTable) -> TickStore:
        """A table's recorded ticks, wherever this session's are."""
        return {
            "ticks": self.tick_store,
            "bullion_ticks": self.bullion_tick_store,
            "share_ticks": self.share_tick_store,
        }[table]

    def flush_ticks(self) -> None:
        """Every table's buffered ticks written."""
        for store in (self.tick_store, self.bullion_tick_store, self.share_tick_store):
            store.flush()

    def _played(self) -> list[TickStore]:
        """The stores a replay plays: those the markets loaded read, each once."""
        tables: list[TickTable] = ["ticks"] if any(p.table == "ticks" for p in self.parts) else []
        if self.uses_side_ticks():
            tables.append("bullion_ticks")
        if any(p.uses_share_ticks() for p in self.parts):
            tables.append("share_ticks")
        return [self.recorded_ticks(t) for t in tables]

    def replays_side_markets(self) -> bool:
        """A replay plays the side markets (`bullion_ticks`): with `replay_bullion`, or
        always in an app with no market on `ticks` (the bullion app), as there is nothing
        else to play."""
        return self.settings.feed_provider == "replay" and (
            self.settings.replay_bullion or not any(p.table == "ticks" for p in self.parts)
        )

    def _stand_in_stream(self) -> MarketDataProvider:
        """Replay or synthetic, not yet connected. A replay plays the tables of the markets
        loaded, merged by time: `ticks` for NSE, `bullion_ticks` and `share_ticks` when a
        market reads them.
        The synthetic walks: one source per key, taken from the markets in the app's
        order."""
        s = self.settings
        if s.feed_provider == "synthetic":
            walked: set[str] = set()
            universes = [u for part in self.parts for u in part.universes(walked)]
            return SyntheticProvider(
                universes,
                ticks_per_second=s.synthetic_ticks_per_second,
                seed=s.synthetic_seed,
                clock_ms=self.clock.now_ms,
                trend_per_tick=s.synthetic_trend_per_tick,
            )
        if s.feed_provider == "replay":
            day = self.recorded_day()
            return ReplayProvider(
                self._played(),
                day,
                speed=s.replay_speed,
                from_ms=(
                    ist_to_ms(datetime.combine(day, s.replay_from, tzinfo=IST))
                    if s.replay_from is not None
                    else None
                ),
                clock=self._driven_clock,
                drop_ranges=parse_drop_ranges(s.replay_drop, day),
                follow=self.follows,
            )
        raise RuntimeError(f"no stand-in stream for the {s.feed_provider} feed")

    # -- the tick path --------------------------------------------------------------

    def _on_tick(self, st: StampedTick) -> None:
        """Prices, recording, latency and each market's first look, for every tick. A
        side market's tick goes to `bullion_ticks`, a share's to `share_ticks`. A replay
        records nothing: its ticks are the recording. Nor is a tick a market keeps for the
        page alone."""
        t = st.tick
        if self.is_side_market(t.key):  # each has its own candles (§22, §15.1, §27)
            self.prices.update(t)
            if self.settings.feed_provider != "replay":
                if table_for(t.key) == "share_ticks":
                    self.share_tick_store.add(t)  # shares' alone: no owners to note
                else:
                    self.bullion_tick_store.add(t)  # its own: never stretches an NSE replay
                    self.tick_owners.note(t.key, t.ts)
                market = next((m for p in self.parts if (m := p.latency_market(t.key))), None)
                if market is not None:  # the tickers only; currency and crude: not measured
                    self.latency.record(hop("src_to_in", market), st.t_in - t.ts, at_ms=st.t_in)
            return
        for part in self.parts:
            part.note_tick(st)
        self.prices.update(t)
        if self.settings.feed_provider != "replay":
            if not any(p.unrecorded(t.key) for p in self.parts):
                self.tick_store.add(t)
            self.latency.record("src_to_in", st.t_in - t.ts, at_ms=st.t_in)

    # -- charts --------------------------------------------------------------------

    def _chart_session(self, key: str, bar_ts: int) -> bool:
        """A side market's bars keep their own hours; another key's market decides."""
        if self.is_side_market(key):
            return True
        for part in self.parts:
            within = part.chart_session(key, bar_ts)
            if within is not None:
                return within
        return True

    def _minute_builder(self, key: str) -> CandleBuilder | None:
        for part in self.parts:
            builder = part.minute_builder(key)
            if builder is not None:
                return builder
        return None

    def _chart_minutes(self, key: str) -> list[Candle]:
        """A chart key's closed 1-minute candles, from the builder that owns them."""
        builder = self._minute_builder(key)
        return builder.closed(key) if builder is not None else []

    def _chart_current(self, key: str) -> Candle | None:
        """A chart key's 1-minute candle in progress, from the builder that owns it."""
        builder = self._minute_builder(key)
        return builder.current(key) if builder is not None else None

    def _seed_chart(self, today: date) -> None:
        """Today's stored ticks through the chart's 10 s and 30 s builders, so a restart
        keeps the day's bars; the side markets' (metals, spot) are in `bullion_ticks`."""
        self.seed_chart(today, sorted(self.chart.keys))

    def seed_chart(self, today: date, keys: Sequence[str]) -> None:
        """`_seed_chart` for some keys: a chart added after the start brings its own.

        Late in the day they are hundreds of thousands of ticks and seconds of work, so they
        are read in a thread on a connection of its own while the app goes on (spec §12.3):
        the keys' live ticks wait meanwhile and follow, `chart_seeded` waits for the bars, and
        only what is recorded by now is read (`TickStore.mark`), so no tick counts twice. A
        database in memory has no second connection, and is read here and now."""
        # `ticks` is NSE's table: an app without NSE has none
        records_ticks = any(p.table == "ticks" for p in self.parts)
        stores = [self.tick_store] if records_ticks else []
        if self.uses_side_ticks():
            stores.append(self.bullion_tick_store)
        if str(self.settings.db_path) == MEMORY:
            self.chart.seed(
                t for st in stores for k in keys for t in st.iter_key(today, k, cols=CHART_COLS)
            )
            return
        self.flush_ticks()  # all that came before now is under the marks
        marks = [(store.table, store.mark()) for store in stores]
        self.chart.hold(keys)
        task = asyncio.create_task(self._seed_apart(today, keys, marks), name="chart-seed")
        self._chart_seeds.add(task)
        task.add_done_callback(self._chart_seeds.discard)

    async def _seed_apart(
        self, today: date, keys: Sequence[str], marks: Sequence[tuple[TickTable, int]]
    ) -> None:
        seeded = None
        try:
            with timed(log, f"chart bars: the day's ticks of {len(keys)} keys, beside the app,"):
                seeded = await asyncio.to_thread(self._read_chart_day, today, keys, marks)
        except Exception:
            log.exception("housekeeping: chart bars failed")  # the charts start from here
        finally:
            self.chart.release(keys, seeded)

    def _read_chart_day(
        self, today: date, keys: Sequence[str], marks: Sequence[tuple[TickTable, int]]
    ) -> dict[Interval, CandleBuilder]:
        """In the thread: the keys' recorded ticks, a key at a time, into builders of their
        own. Its own read-only connection, as WAL lets it read beside the app's writes."""
        conn = read_only((self.follows and self.settings.replay_follow) or self.settings.db_path)
        try:
            return self.chart.seeded(
                t
                for table, upto in marks
                for key in keys
                for t in TickStore(conn, table=table).iter_key(
                    today, key, cols=CHART_COLS, upto=upto
                )
            )
        finally:
            conn.close()

    async def chart_seeded(self) -> None:
        """Wait for the day's 10 s and 30 s bars still being read in, if any are."""
        if self._chart_seeds:
            await asyncio.wait(list(self._chart_seeds))

    def _on_chart_bar(self, bar: ChartBar) -> None:
        for fn in self.chart_bar_listeners:
            fn(bar)

    @functools.cached_property
    def chart(self) -> ChartBars:
        """The chart's 10 s, 30 s and 5 m bars: display only, never the bias."""
        return ChartBars(
            self._chart_minutes,
            self._on_chart_bar,
            session=self._chart_session,
            current=self._chart_current,
            wanted=lambda: bool(self.chart_bar_listeners),
        )

    @functools.cached_property
    def bullion_tick_store(self) -> TickStore:
        return TickStore(self._ticks_conn, table="bullion_ticks")

    @functools.cached_property
    def share_tick_store(self) -> TickStore:
        return TickStore(self._ticks_conn, table="share_ticks")

    @functools.cached_property
    def tick_owners(self) -> TickOwners:
        """Which markets need each recorded side-market key, per day (spec §8.2)."""
        return TickOwners(self._conn, self.markets_wanting)

    def markets_wanting(self, key: str) -> list[str]:
        """The markets whose hub owners want `key` now."""
        if self.hub is None:
            return []
        wanted = self.hub.owners(key)
        return [p.name for p in self.parts if wanted.intersection((*p.owners, held_owner(p.name)))]

    # -- gaps --------------------------------------------------------------------------

    @functools.cached_property
    def gap_repairs(self) -> GapQueue:
        """The repairs of the minutes a feed gap carried forward."""
        return GapQueue(self._repair_gap)

    def gap_over(self, market: str, start_ms: int, end_ms: int) -> None:
        """A live gap ended (`nse` or `mcx`): queue its repair from the exchange feed's
        candles. The stand-ins have none, and a replay plays its day as it was recorded."""
        if self.exchange() is not None:
            self.gap_repairs.gap_ended(market, start_ms, end_ms)

    async def _repair_gap(self, market: str, start_ms: int, end_ms: int) -> bool:
        """Fetch and put in the gap's minutes, store them, let the markets redraw, log
        `gap_backfill` and tell the pages. Returns whether minutes are still missing."""
        rest = self.rest()
        if rest is None:
            return False
        now = self.clock.now_ms()
        this_minute = now - now % MINUTE_MS
        notes: list[str] = []
        owners: list[str] = []  # the markets whose own minutes these are
        filled = missing = False
        for part in self.parts:
            for name, builder, keys, stored in part.gap_builders(market):
                if stored and part.name not in owners:
                    owners.append(part.name)
                r = await repair_gap(rest, builder, keys, start_ms, this_minute)
                got = r.candles
                if stored and got:
                    self.candle_store.write_many(got)
                filled |= bool(got)
                missing |= bool(r.still)
                note = f"{name} minutes={len(got)}"
                if r.failed:
                    note += f" failed={len(r.failed)}"
                if r.still:
                    note += f" missing={len(r.still)}"
                notes.append(note)
        if filled:
            for part in self.parts:
                part.after_repair(market, start_ms)
        detail = f"{market}: {'; '.join(notes) or 'nothing loaded'}"
        self.feed_log.write(
            epoch_ms_now(), "gap_backfill", detail, source=owners[0] if owners else "core"
        )
        log.info("gap backfill %s", detail)
        if filled:
            await self.events.publish(CandlesRepaired(market))
        return missing

    def announce_repair(self, market: str) -> None:
        """Tell the pages a market's minutes were replaced, from outside the event loop's
        coroutines (a connection's callback)."""
        self._tasks.append(
            asyncio.create_task(self.events.publish(CandlesRepaired(market)), name="repaired")
        )

    # -- housekeeping ----------------------------------------------------------------

    async def _apply_subscription_changes(self) -> None:
        """The re-centres queued from the tick path, applied in order: subscribe, drop, then
        the market's follow-up (new strikes' opening OI). The hub counts each owner's keys:
        a key another market still wants stays subscribed. Dropped while no hub exists."""
        while True:
            owner, change = await self._sub_changes.get()
            if self.hub is None:
                continue
            try:
                await self._apply_change(self.hub, owner, change)
            except Exception:  # this one is lost; those after it are still applied
                log.exception("subscription change for %s (%s) failed", owner, change.index)

    async def _apply_change(
        self, hub: ConnectionHub, owner: str, change: SubscriptionChange
    ) -> None:
        await hub.change(owner, EXCHANGE_FEED, change.add, change.remove)
        if owner in {held_owner(p.name) for p in self.parts}:
            return  # a trade opened or closed: nothing to follow up or log
        kind, source = "recentre", "core"
        for part in self.parts:
            got = await part.on_subscription_change(owner, change)
            if got is not None:
                kind, source = got, part.name  # the market that asked for it
                break
        self.feed_log.write(
            epoch_ms_now(),
            kind,
            f"{change.index} +{len(change.add)} -{len(change.remove)}",
            source=source,
        )

    async def _housekeeping(self) -> None:
        """Every half second: flush the tick stores, close quiet minutes and bars, run the
        markets' timers, track gaps and push health. Each step is a `chore`, so one
        failing never stops the others. Every market's quiet minutes close before any
        market's engine reads them."""
        last_minute = None
        while True:
            await asyncio.sleep(0.5)
            with chore("tick stores"):
                self.flush_ticks()
            for part in self.parts:
                with chore(f"{part.name} minutes"):
                    part.close_minutes(self.clock.now_ms())
            with chore("chart bars"):
                self.chart.flush_stale(self.clock.now_ms())
            for part in self.parts:
                with chore(f"{part.name} timers"):
                    part.timers(self.clock.now_ms())
            self.track_gaps()
            with chore("connections"):
                if self.hub is not None:
                    self.hub.housekeeping(epoch_ms_now())
            with chore("health"):
                await self._publish_health()
            # latency is summarised per wall-clock minute, not market minute
            minute = epoch_ms_now() // 60_000
            if minute != last_minute:
                last_minute = minute
                with chore("latency"):
                    self.latency.persist_minute(self._conn, minute * 60_000, app=self.settings.app)

    def track_gaps(self) -> None:
        """Each market records when its feed goes quiet in its session, and for how long."""
        for part in self.parts:
            with chore(f"{part.name} gaps"):
                part.track_gaps()

    async def _publish_health(self) -> None:
        """Publish `FeedHealthChanged` only when something the status banner shows has
        changed, so the half-second housekeeping does not flood the socket."""
        if self.provider is None:
            return
        h = self.provider.health()
        # Anything the status banner depends on counts as a change worth pushing.
        key = (
            h.state,
            h.subscribed,
            h.reconnects,
            self.clock.status(),
            self.exchange_auth(),
            *(k for p in self.parts for k in p.health_key()),
        )
        if key != self._health_key:
            self._health_key = key
            await self.events.publish(
                FeedHealthChanged(h.state, h.last_tick_ts, h.reconnects, h.subscribed, h.provider)
            )

    def exchange_auth(self) -> str | None:
        hub = self.hub
        c = hub.bound(EXCHANGE_FEED) if hub is not None else None
        return c.auth_state() if c is not None else None

    def health(self) -> FeedHealth:
        if self.provider is None:
            return FeedHealth("disconnected", None, 0, 0, self.settings.feed_provider)
        return self.provider.health()

    def connected(self) -> bool:
        return self.health().state == "connected"

    def primary(self) -> MarketPart | None:
        """The app's first market: its liveness and banner are the app's (§4)."""
        return next(iter(self.markets.values()), None)

    def feed_live(self) -> bool:
        """The app's first market's feed is delivering."""
        p = self.primary()
        return p is not None and p.live()

    # -- the Live Feeds drawer ----------------------------------------------------------

    def instrument_names(self) -> dict[str, str]:
        """Trading symbol per instrument key, from every contract the markets know."""
        names: dict[str, str] = {}
        for part in self.parts:
            names.update(part.instrument_names())
        return names

    def instrument_groups(self) -> dict[str, str]:
        """The drawer's group per key; a key not here is the drawer's to place. Later
        markets' groups are laid first, so the first market wins a key two share."""
        out: dict[str, str] = {}
        for part in reversed(self.parts):
            out.update(part.instrument_groups())
        return out

    def group_names(self) -> list[str]:
        """The markets' groups, in the order the drawer lists them."""
        return [g for p in self.parts for g in p.group_names()]
