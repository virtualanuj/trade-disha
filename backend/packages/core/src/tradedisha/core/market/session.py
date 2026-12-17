"""Owns the provider, subscriptions, candles, chains, the bias engine and tick fan-out."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from pathlib import Path
from typing import Literal, cast

from tradedisha.bullion.engine.desk import BullionDesk
from tradedisha.bullion.engine.evidence import option_info
from tradedisha.bullion.indicators.metals import world_bullion_indicators
from tradedisha.bullion.indicators.options import bullion_option_indicators
from tradedisha.bullion.instruments import synthetic_master as bullion_synthetic
from tradedisha.bullion.market import tracker as bullion_mod
from tradedisha.bullion.market.chain import CHAIN_METALS, BullionChains, MetalChain
from tradedisha.bullion.market.tracker import BullionTracker, family
from tradedisha.bullion.market.us_events import UsEvent, load_us_events
from tradedisha.bullion.market.world import WorldTracker
from tradedisha.core.clock import (
    IST,
    DrivenClock,
    MarketCalendar,
    MarketClock,
    MarketStatus,
    epoch_ms_now,
    ist_to_ms,
    load_calendar,
    load_holidays,
    ms_to_ist,
)
from tradedisha.core.config import Settings, hours_enforced
from tradedisha.core.connections import (
    EXCHANGE_FEED,
    SPOT_METALS,
    SPOT_PREFIX,
    Connection,
    ConnectionHub,
    Droppable,
    ExchangeRest,
    InstrumentRequest,
    InstrumentSource,
    Role,
    SpotHistory,
    StandIn,
    bindings,
    futures,
    installed_connectors,
    options,
)
from tradedisha.core.engine.bank import PaperBank
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.paper import PaperTrade, PaperTradeManager, Price
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.events import CandlesRepaired, CtraderChanged, EventBus, FeedHealthChanged
from tradedisha.core.feed.bus import StampedTick, TickBus
from tradedisha.core.feed.provider import FeedHealth, MarketDataProvider, SubscriptionChange, Tick
from tradedisha.core.feed.replay import ReplayProvider
from tradedisha.core.feed.synthetic import SyntheticProvider, SyntheticUniverse
from tradedisha.core.indicators import EvidenceInfo, IndicatorResult
from tradedisha.core.instruments.models import Instrument, ResolvedIndex
from tradedisha.core.market.candles import MINUTE_MS, Candle, CandleBuilder, CandleStore
from tradedisha.core.market.chart_bars import ChartBar, ChartBars
from tradedisha.core.market.gap_backfill import GapQueue, repair_gap
from tradedisha.core.market.quotes import price_ago
from tradedisha.core.metrics.latency import LatencyTracker, Market, hop
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.store.ticks import FeedEventLog, TickStore
from tradedisha.macro.indicators.votes import (
    MacroSeries,
    bullion_macro_indicators,
    index_macro_indicators,
)
from tradedisha.macro.instruments import synthetic_master as macro_synthetic
from tradedisha.macro.market import tracker as macro_mod
from tradedisha.macro.market.tracker import MacroTracker, build_info, build_view
from tradedisha.nse.engine.bias import BiasEngine
from tradedisha.nse.engine.outcomes import Outcome, OutcomeTracker
from tradedisha.nse.engine.signals import SignalEngine
from tradedisha.nse.indicators.gift import gift_gap
from tradedisha.nse.instruments.resolve import (
    INDEX_SPOT_NAMES,
    ResolutionError,
    index_requests,
    resolve_index,
)
from tradedisha.nse.instruments.synthetic_master import SPEC, build_synthetic_master
from tradedisha.nse.market import etfs as etfs_mod
from tradedisha.nse.market.chain import ChainState, apply_baseline
from tradedisha.nse.market.chain_manager import ChainManager
from tradedisha.nse.market.etfs import EtfTracker
from tradedisha.nse.market.flow import FlowReading, FlowTracker
from tradedisha.nse.market.gift import GiftNifty
from tradedisha.nse.market.next_expiry import (
    NEXT_LABEL,
    NOT_STARTED,
    NextChainUnavailableError,
    NextExpiryChains,
)
from tradedisha.nse.market.stats import (
    VIX_KEY,
    FutDay,
    IndexStats,
    compute_stats,
    market_wide_keys,
    sector_quotes,
)
from tradedisha.nse.store.gift import GiftStore

log = logging.getLogger(__name__)


@contextlib.contextmanager
def _chore(name: str) -> Iterator[None]:
    """One housekeeping step: a failure is logged and stays local, so the square-off, the
    lapses and the gap tracking go on whatever else breaks."""
    try:
        yield
    except Exception:
        log.exception("housekeeping: %s failed", name)


# MCX and NSE currency: side markets with their own trackers (spec §6.6, §6.8)
# "US|": the US ETFs once recorded from Alpaca (removed, E66): a bullion replay of such a day
# still plays them, and they must stay out of the index pipeline. "CT|": cTrader's spot (E65).
SIDE_MARKET_SEGMENTS = ("MCX_FO|", "NCD_FO|", "US|", SPOT_PREFIX)


@dataclass
class LatestPrices:
    """Last LTP and timestamp per instrument key; what the WS hub reads."""

    ltp: dict[str, float] = field(default_factory=dict)
    ts: dict[str, int] = field(default_factory=dict)
    close_prev: dict[str, float] = field(default_factory=dict)

    def update(self, t: Tick) -> None:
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


def _load_us_events(path: Path) -> tuple[UsEvent, ...]:
    """The US data releases that pause bullion (E18). Fails soft, like every bullion load
    step: a bad file is logged and bullion runs with no pause."""
    try:
        events = load_us_events(path)
    except (OSError, ValueError):
        log.exception("us events file not loaded; bullion runs without a release pause")
        return ()
    log.info("us events: %d releases from %s", len(events), path.name)
    return events


def _spot_key(master: list[Instrument], index: str) -> str:
    wanted = INDEX_SPOT_NAMES.get(index, index)
    for inst in master:
        if inst.instrument_type == "INDEX" and inst.name == wanted:
            return inst.instrument_key
    raise ResolutionError(f"spot instrument for {index} not in master")


BullionState = Literal["live", "stale", "closed", "holiday"]


class FeedSession:
    """Start -> resolve instruments -> connect provider -> subscribe -> pump ticks -> stop."""

    bullion_desk: BullionDesk | None = None  # bullion bias, signals, paper (§9a)
    macro: MacroTracker | None = None  # dollar legs and crude, live feed only (§6.8)
    gift: GiftNifty | None = None  # GIFT Nifty's overnight move: live, or stored for replay
    etfs: EtfTracker | None = None  # GOLDBEES / SILVERBEES: NSE ETFs on the rates strip (§6.6)
    world_prices: WorldTracker | None = None  # spot gold and silver, `spot_metals` (E65)
    hub: ConnectionHub | None = None  # the feeds, once `_start` opens them
    started_day: date | None = None  # the IST day `start` ran on (enhancement 45)
    bullion_chains: BullionChains | None = None  # GOLD and SILVER's MCX options (E53)
    # the synthetic feed's generated MCX futures and options, when it plays bullion
    _synthetic_mcx: tuple[list[Instrument], list[Instrument]] | None = None

    def __init__(
        self,
        settings: Settings,
        conn: sqlite3.Connection,
        clock: MarketClock,
        *,
        bus: EventBus,
        latency: LatencyTracker,
        params: Callable[[], ParameterSet],
        driven_clock: DrivenClock | None = None,
        connections: Mapping[str, Connection] | None = None,
    ) -> None:
        # Only what needs no network: the tick bus, the stores, the clocks and the NSE candle
        # builder; the chains, engines and side markets wait for `_start`. `_on_tick` is the
        # bus's first consumer, so liveness and prices are current before anything reads them.
        self.settings = settings
        # the app's connections by name (`core:connections.py`); the live feed binds them
        # to roles, replay and synthetic stand in for them but read their recorded files
        self.connections: dict[str, Connection] = dict(connections or {})
        self.started = False
        self.enforce_hours = hours_enforced(settings)
        self.range_52w: dict[str, tuple[float, float]] = {}  # index -> (high, low) to yesterday
        self.gap_since: int | None = None  # start of the feed outage in progress, if any
        self.last_gap: tuple[int, int] | None = None  # (start, end) of the last finished one
        self._was_live = False
        # Latest tick time per exchange. Liveness is judged on the index keys alone, so MCX
        # ticks (which run to 23:30) never hide an NSE outage, and the other way round.
        self.last_index_tick_ts: int | None = None
        self._health_key: tuple[object, ...] | None = None
        self._start_lock = asyncio.Lock()
        self.feed_ended = asyncio.Event()  # set when the provider has no more ticks (replay)
        self.clock = clock
        # MCX hours and holidays on the same time source, so a replay drives both clocks
        self.mcx_clock = clock.with_hours(
            market_open=settings.mcx_open,
            market_close=settings.mcx_close,
            calendar=load_calendar(settings.mcx_holidays_file),
        )
        self.events = bus
        self.latency = latency
        self.params = params
        # The version number of `params()`, when whoever built the session versions them.
        self.config_version: Callable[[], int | None] = lambda: None
        self.tick_bus = TickBus()
        self.tick_store = TickStore(conn)
        self.feed_log = FeedEventLog(conn)
        self.prices = LatestPrices()
        self.master: list[Instrument] = []
        self.resolved: dict[str, ResolvedIndex] = {}
        self.bullion: BullionTracker | None = None  # GOLD / SILVER, live feed only (§6.6)
        self.bullion_candle_listeners: list[Callable[[str, Candle], None]] = []
        # NSE candles only inside the NSE session (enhancement 45): no evening fillers
        self.candles = CandleBuilder(session=self._nse_session)
        self.candle_store = CandleStore(conn)
        self.chains: ChainManager | None = None
        self.bias: BiasEngine | None = None
        self.signals: SignalEngine | None = None
        self.shadow_signals: SignalEngine | None = None  # the entry rule that is not live
        self.flow: FlowTracker | None = None
        self.flow_listeners: list[Callable[[FlowReading], None]] = []
        self.paper: PaperTradeManager | None = None
        self.outcomes: OutcomeTracker | None = None
        self.replay_day: date | None = None
        self.candle_listeners: list[Callable[[Candle], None]] = []
        self.bias_listeners: list[Callable[[BiasComputed], None]] = []
        self.signal_listeners: list[Callable[[Signal], None]] = []
        self.trade_listeners: list[Callable[[PaperTrade], None]] = []
        self._driven_clock = driven_clock
        self._conn = conn
        self._tasks: list[asyncio.Task[None]] = []
        self._last_health: FeedHealth | None = None
        # (owner, change): the markets' subscription changes, queued from the tick path
        self._sub_changes: asyncio.Queue[tuple[str, SubscriptionChange]] = asyncio.Queue()
        self.tick_bus.subscribe(self._on_tick)
        self.candles.on_close(self._on_candle_close)

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        """Idempotent: the Upstox login callback calls this once a token exists. A login on
        a later day replaces the whole session instead (`AppState.start_session`)."""
        async with self._start_lock:
            if not self.started:
                # the day the instruments are resolved for: `_start` can run past midnight
                day = self.clock.today()
                wired = (len(self.tick_bus), len(self.bias_listeners))
                try:
                    await self._start()
                except BaseException:
                    await self._undo_start(*wired)
                    raise
                self.started = True
                self.started_day = day

    async def _undo_start(self, consumers: int, bias_listeners: int) -> None:
        """A failed `_start`, taken back so a retry starts clean: its tasks cancelled, its
        feeds closed, and what it put on the tick bus, the bias listeners and the chart
        taken off (each attempt would otherwise add its own, and every tick would reach
        the engines once per attempt). What was wired before it, such as the WebSocket
        hub's listeners, stays."""
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        self._tasks = []
        if self.hub is not None:
            with contextlib.suppress(Exception):
                await self.hub.close()
        self.hub = None
        self.tick_bus.truncate(consumers)
        del self.bias_listeners[bias_listeners:]
        self.__dict__.pop("chart", None)  # rebuilt, with no charts, on the next read
        self.__dict__.pop("next_expiry", None)  # its consumer went with the truncate
        while not self._sub_changes.empty():  # a next expiry's watch queued meanwhile (E68)
            self._sub_changes.get_nowait()
        # the engines and side markets read as "not started", as before the attempt
        self.chains = self.bias = self.signals = self.shadow_signals = None
        self.flow = self.paper = self.outcomes = self.bullion = None
        for name in (
            "bullion_desk",
            "macro",
            "gift",
            "etfs",
            "world_prices",
            "bullion_chains",
        ):
            self.__dict__.pop(name, None)  # back to the class's None

    def fresh(self) -> FeedSession:
        """A new, unstarted session built as this one was: a new day's clean start."""
        s = FeedSession(
            self.settings,
            self._conn,
            self.clock,
            bus=self.events,
            latency=self.latency,
            params=self.params,
            driven_clock=self._driven_clock,
            connections=self.connections,
        )
        s.config_version = self.config_version
        return s

    def _nse_session(self, _key: str, minute_ts: int) -> bool:
        """The NSE trading session, where market hours are enforced (enhancement 45)."""
        return not self.enforce_hours or self.clock.in_session(minute_ts)

    def _chart_session(self, key: str, bar_ts: int) -> bool:
        """NSE keys keep NSE hours on the chart too; a metal's bars keep their own."""
        return self.is_side_market(key) or self._nse_session(key, bar_ts)

    async def _start(self) -> None:
        """Resolve the day's instruments, wire the index pipeline onto the tick bus, backfill
        and load the side markets, then connect, subscribe and start the background tasks.
        The order of `tick_bus.subscribe` calls is the order consumers see each tick."""
        # The instrument file and the spot quotes, the network work most likely to fail,
        # come first, before anything is wired. A failure after that point (in the side
        # markets, the feed's connect or subscribe) is taken back by `_undo_start`, so
        # either way a failed start can simply be tried again.
        today, master, spots = await self._load_instruments()
        self.master = master
        for index in self.settings.indices:
            self.resolved[index] = resolve_index(
                self.master, index, today, spots[index], strike_window=self.settings.strike_window
            )
        self.chains = ChainManager(
            master=self.master,
            resolved=self.resolved,
            today=today,
            strike_window=self.settings.strike_window,
            recenter_strikes=self.settings.recenter_strikes,
            conn=self._conn,
            events=self.events,
            on_subscription_change=self._queue("nse"),
        )
        self.tick_bus.subscribe(self.chains.on_tick)
        self.tick_bus.subscribe(self._apply_candles)  # after the chain (see there)
        for index, r in self.resolved.items():
            self.chart.add(index, r.spot.instrument_key, r.future.instrument_key)
        self.tick_bus.subscribe(self.chart.on_tick)
        self.bias = BiasEngine(
            candles=self.candles,
            chains=self.chains.chains,
            resolved=self.resolved,
            params=self.params,
            conn=self._conn,
            on_bias=self._on_bias,
            macro=self.index_macro,
            hours=self.clock.hours_text(),
        )
        enforce = self.enforce_hours
        # the live entry rule and the other one in shadow, both fed every bias
        self.signals = self._signal_engine(shadow=False)
        self.shadow_signals = self._signal_engine(shadow=True)
        self.bias_listeners.append(self.signals.on_bias)
        self.bias_listeners.append(self.shadow_signals.on_bias)
        # After the chain, so a flow reading sees the quote that came with the same tick.
        self.flow = FlowTracker(
            params=self.params,
            resolved=self.resolved,
            chains=self.chains.chains,
            on_flow=self._on_flow,
        )
        self.tick_bus.subscribe(self.flow.on_tick)
        self.outcomes = OutcomeTracker(
            params=self.params,
            conn=self._conn,
            spot_keys={i: r.spot.instrument_key for i, r in self.resolved.items()},
            spot_before=self._spot_before,
            on_outcome=self._on_outcome,
        )
        self.tick_bus.subscribe(self.outcomes.on_tick)
        self.paper = PaperTradeManager(
            clock=self.clock,
            params=self.params,
            conn=self._conn,
            signals=self.signals,
            price=self._price,
            feed_live=self.feed_live,
            enforce_hours=enforce,
            last_recorded=self._last_recorded,
            on_trade=self._on_trade,
            bank=self.bank,
        )
        self.tick_bus.subscribe(self.paper.on_tick)
        self.bias_listeners.append(self.paper.on_bias)
        await self._backfill()
        await self._load_side_markets(today)
        if self.settings.feed_provider != "replay":  # a replay builds its day from its ticks
            with _chore("chart bars"):
                self._seed_chart(today)
        self.hub = self._build_hub()
        keys = self._want_keys(self.hub)
        # no tick reaches the bus before this: the hub's pumps read the streams
        await self.hub.open()
        name = self.hub.roles.get(EXCHANGE_FEED, self.settings.feed_provider)
        self.feed_log.write(epoch_ms_now(), "session_start", f"provider={name} keys={len(keys)}")
        self._tasks = [
            asyncio.create_task(self._housekeeping(), name="feed-housekeeping"),
            asyncio.create_task(self._apply_subscription_changes(), name="feed-resubscribe"),
        ]
        if self.settings.feed_provider == "upstox" and self.gift is not None:
            self._tasks.append(asyncio.create_task(self._gift_poll(), name="gift-nifty"))

    @property
    def provider(self) -> MarketDataProvider | None:
        """The exchange feed's stream (NSE, MCX, NCD): None before `_start` opens it."""
        return self.hub.stream(EXCHANGE_FEED) if self.hub is not None else None

    def _queue(self, owner: str) -> Callable[[SubscriptionChange], None]:
        """A market's subscription changes onto the queue, under its name."""
        return lambda change: self._sub_changes.put_nowait((owner, change))

    def _starting_keys(self) -> list[tuple[str, Role, list[str]]]:
        """(owner, role, keys) for every market, in the order the feed subscribes them. A
        replay takes every strike of each options series: its window moves on ticks alone,
        faster than subscription changes are applied."""
        nse = [k for r in self.resolved.values() for k in r.all_keys]
        nse += market_wide_keys(self.settings)  # India VIX and the sector indices
        opts = self.bullion_option_keys
        if self.settings.feed_provider == "replay" and self.bullion_chains is not None:
            opts = self.bullion_chains.series_keys  # the window moves on ticks alone
        out: list[tuple[str, Role, list[str]]] = [
            ("nse", EXCHANGE_FEED, nse),
            ("bullion", EXCHANGE_FEED, sorted(self.bullion_keys)),
            ("bullion_options", EXCHANGE_FEED, sorted(opts - self.bullion_keys)),
            ("macro", EXCHANGE_FEED, sorted(self.macro_keys)),
            ("etfs", EXCHANGE_FEED, sorted(self.etf_keys)),
        ]
        # A replay plays only the keys subscribed, and has never played the spot ones.
        if self.settings.feed_provider == "upstox":
            out.append(("world", SPOT_METALS, sorted(self.world_keys)))
        return out

    def subscription_keys(self) -> list[str]:
        """Every key the exchange feed starts with, each once: a key two markets want (the
        gold and silver near futures, in bullion and macro) is subscribed once."""
        keys = [k for _, role, ks in self._starting_keys() if role == EXCHANGE_FEED for k in ks]
        return list(dict.fromkeys(keys))

    def _want_keys(self, hub: ConnectionHub) -> list[str]:
        """Each market's starting keys onto the hub; the options chains count theirs as
        subscribed from here. Returns the exchange feed's keys."""
        for owner, role, keys in self._starting_keys():
            if keys:
                hub.want(owner, role, keys)
        if self.bullion_chains is not None:
            for chain in self.bullion_chains.chains.values():
                chain.mark_subscribed()
        return self.subscription_keys()

    async def _load_side_markets(self, today: date) -> None:
        """Bullion, macro, the ETFs and GIFT Nifty; each fails soft (§6.6, §6.8)."""
        s = self.settings
        synthetic_mcx = s.feed_provider == "synthetic" and s.synthetic_mcx
        tracker: BullionTracker | None = None
        if s.feed_provider == "upstox":
            tracker = await self._load_bullion(today)
        elif s.feed_provider == "replay" and s.replay_bullion:
            tracker = await self._load_recorded_bullion(self.replay_day or self._replay_day())
        elif synthetic_mcx:
            tracker = self._load_synthetic_bullion(today)
        if tracker is not None:
            self.attach_bullion(tracker)
            await self._add_bullion_options(today, tracker)
        macro: MacroTracker | None = None
        if s.feed_provider == "upstox":
            macro = await self._load_macro(today)
        elif s.feed_provider == "replay" and s.replay_bullion:
            macro = await self._load_recorded_macro(self.replay_day or self._replay_day())
        elif synthetic_mcx:
            macro = MacroTracker(macro_synthetic.synthetic_contracts(today))
        if macro is not None:
            self.attach_macro(macro)
        etfs = await self._load_etfs(today)
        if etfs is not None:
            self.attach_etfs(etfs)
        world = await self._load_world()
        if world is not None:
            self.attach_world(world)
        if s.feed_provider in ("upstox", "replay"):
            self.gift = GiftNifty(GiftStore(self._conn), self.clock)

    async def stop(self) -> None:
        """Cancel the tasks (an error on the way out is swallowed), close both feeds, then
        flush the buffered ticks and outcomes so nothing received is lost."""
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        if "gap_repairs" in self.__dict__:
            await self.gap_repairs.stop()
        if self.hub is not None:
            await self.hub.close()
        self.tick_store.flush()
        self.bullion_tick_store.flush()
        if self.outcomes is not None:
            self.outcomes.flush()
        self.feed_log.write(
            epoch_ms_now(), "session_stop", f"ticks_written={self.tick_store.written}"
        )

    async def drop_feed(self) -> None:
        """After a logout: close the Upstox socket and wait for the next login (spec §4).

        Everything else stays wired; with no ticks the feed reads as down (degraded mode,
        §14), and the provider reconnects by itself once a new token exists.
        """
        stream: object = self.provider
        if self.settings.feed_provider == "upstox" and isinstance(stream, Droppable):
            await stream.drop()
            self.feed_log.write(epoch_ms_now(), "logout", "socket closed until the next login")

    # -- internals ---------------------------------------------------------

    @functools.cached_property
    def bank(self) -> PaperBank:
        """One paper bank funds every market's trades; it needs no feed (E17, §10.5)."""
        # late-bound: main.py replaces `config_version` after the session is built
        return PaperBank(self._conn, self.params, lambda: self.config_version())  # noqa: PLW0108

    def _replay_day(self) -> date:
        """`replay_date` if set, else the latest day with recorded NSE ticks."""
        if self.settings.replay_date:
            return date.fromisoformat(self.settings.replay_date)
        days = self.tick_store.recorded_days()
        if not days:
            raise RuntimeError("replay requested but no recorded ticks exist")
        return days[0]

    def _exchange(self) -> ExchangeRest | None:
        """The live feed's `exchange_feed` connection, for its REST; None on another feed."""
        if self.settings.feed_provider != "upstox":
            return None
        c = self.connections.get(self.settings.exchange_feed)
        return cast("ExchangeRest", c) if c is not None else None

    def _rest(self) -> ExchangeRest | None:
        """The exchange connection's REST while it has a login."""
        rest = self._exchange()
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

    def _files(self) -> InstrumentSource | None:
        return self._instrument_files

    async def _recorded(
        self, day: date, requests: list[InstrumentRequest]
    ) -> list[Instrument] | None:
        files = self._files()
        if files is None:
            return None
        return await asyncio.to_thread(files.recorded, day, requests)

    async def _load_instruments(self) -> tuple[date, list[Instrument], dict[str, float]]:
        """The day to resolve for, the instrument master, and a spot price per index."""
        s = self.settings
        today = self.clock.today()
        if s.feed_provider == "upstox":
            rest = self._rest()
            if rest is None:
                raise RuntimeError(
                    f"{s.exchange_feed} login required before the live feed can start"
                )
            master = await rest.instruments(today, index_requests(s.indices))
            spot_keys = {i: _spot_key(master, i) for i in s.indices}
            ltp = await rest.ltp(list(spot_keys.values()))
            return today, master, {i: ltp[k] for i, k in spot_keys.items()}
        if s.feed_provider == "replay":
            self.replay_day = self._replay_day()
            recorded = await self._recorded(self.replay_day, index_requests(s.indices))
            if recorded is not None:  # a recorded live session: use that day's instruments
                master = recorded
                spots: dict[str, float] = {}
                for index in s.indices:
                    first = self.tick_store.first_tick(self.replay_day, _spot_key(master, index))
                    if first is not None:
                        spots[index] = first.ltp
                if len(spots) == len(s.indices):
                    return self.replay_day, master, spots
        return (
            today,
            build_synthetic_master(today),
            {i: float(SPEC[i]["base"]) for i in s.indices},
        )

    def _build_hub(self) -> ConnectionHub:
        """The live feed: the app's connections, each role bound as the settings say.
        Replay and synthetic: one stream standing in for every role."""
        s = self.settings
        if s.feed_provider == "upstox":
            roles = bindings(s, list(self.connections))
            hub = ConnectionHub(
                self.connections,
                {r: n for r, n in roles.items() if r != SPOT_METALS},
                self.tick_bus,
                on_end=self._stream_ended,
            )
            spot = self.connections.get(roles.get(SPOT_METALS, ""))
            if spot is not None:
                self._bind_spot(hub, spot)
            return hub
        # A replay's spot ticks are in its own recording; the synthetic feed has none.
        stand_in = StandIn(self._stand_in_stream())
        return ConnectionHub(
            {stand_in.name: stand_in},
            {EXCHANGE_FEED: stand_in.name},
            self.tick_bus,
            on_end=self._stream_ended,
        )

    def _bind_spot(self, hub: ConnectionHub, conn: Connection) -> None:
        """The spot role on `conn`, its backfill hooks onto the world tracker."""
        hub.bind(SPOT_METALS, conn)
        hooks: object = conn
        if isinstance(hooks, SpotHistory):
            hooks.on_history = self._world_history
            hooks.on_gap = self._world_gap

    def bind_spot(self, conn: Connection) -> None:
        """Bind the spot role to `conn` on a started session; `restart_world` opens it.
        The live start binds the settings' connection itself; tests bind cTrader beside
        the synthetic feed, which has no spot walk."""
        if self.hub is None:
            raise RuntimeError("the session has not started")
        self._bind_spot(self.hub, conn)

    async def _stream_ended(self, name: str) -> None:
        """A stream ran out of ticks (a replay's end): only the exchange feed's counts."""
        if self.hub is not None and self.hub.roles.get(EXCHANGE_FEED) == name:
            self.feed_ended.set()
            await self._publish_health()

    def _stand_in_stream(self) -> MarketDataProvider:
        """Replay or synthetic, not yet connected. A replay plays the day's `bullion_ticks`
        too when a side market was loaded for it."""
        s = self.settings
        if s.feed_provider == "synthetic":
            universes = [
                SyntheticUniverse.from_master(self.master, r) for r in self.resolved.values()
            ]
            universes += self._mcx_universes()
            return SyntheticProvider(
                universes,
                ticks_per_second=s.synthetic_ticks_per_second,
                seed=s.synthetic_seed,
                clock_ms=self.clock.now_ms,
                trend_per_tick=s.synthetic_trend_per_tick,
            )
        if s.feed_provider == "replay":
            day = self.replay_day or self._replay_day()
            self.replay_day = day
            return ReplayProvider(
                self.tick_store,
                day,
                speed=s.replay_speed,
                clock=self._driven_clock,
                drop_ranges=parse_drop_ranges(s.replay_drop, day),
                extra=(
                    self.bullion_tick_store
                    if self.bullion is not None
                    or self.macro is not None
                    or self.world_prices is not None
                    else None
                ),
            )
        raise RuntimeError(f"no stand-in stream for the {s.feed_provider} feed")

    def _on_tick(self, st: StampedTick) -> None:
        """Prices, recording, latency and NSE liveness for every tick. A side market's tick
        goes to `bullion_ticks` and never moves `last_index_tick_ts`. A replay records
        nothing: its ticks are the recording. Nor is a next expiry's option tick recorded
        (E68): it is for the page alone, and nothing reads it back."""
        t = st.tick
        if self.is_side_market(t.key):  # bullion and macro have their own candles (§6.6, §6.8)
            self.prices.update(t)
            if self.settings.feed_provider != "replay":
                self.bullion_tick_store.add(t)  # its own table: never stretches an NSE replay
                market = self._latency_market(t.key)
                if market is not None:  # the tickers only; currency and crude: not measured
                    self.latency.record(hop("src_to_in", market), st.t_in - t.ts, at_ms=st.t_in)
            return
        prev = self.last_index_tick_ts
        if prev is None or t.ts > prev:
            self.last_index_tick_ts = t.ts
        if (
            prev is not None
            and t.ts - prev > self.settings.feed_live_max_tick_age_ms
            and self.gap_since is None
            and self.expecting_ticks()
        ):
            # A silence the half-second timer did not catch (fast replay, a stalled loop).
            self.last_gap = (prev, t.ts)
            self.feed_log.write(epoch_ms_now(), "feed_gap", f"gap_ms={t.ts - prev}")
            self._gap_over("nse", prev, t.ts)
            if self.paper is not None:
                self.paper.mark_gap()
        self.prices.update(t)
        if self.settings.feed_provider != "replay":
            if not self._next_expiry_key(t.key):
                self.tick_store.add(t)
            self.latency.record("src_to_in", st.t_in - t.ts, at_ms=st.t_in)

    def _apply_candles(self, st: StampedTick) -> None:
        """Spot and futures candles; a spot close runs the bias and the signal engines.

        Subscribed after the chain manager, so on a tick that opens a new minute the chain
        has closed its minute before the bias reads it.
        """
        if st.tick.key in self._candle_keys():
            self.candles.apply(st.tick)

    def _candle_keys(self) -> set[str]:
        keys: set[str] = set()
        for r in self.resolved.values():
            keys.add(r.spot.instrument_key)
            keys.add(r.future.instrument_key)
        return keys

    def _on_candle_close(self, c: Candle) -> None:
        self.candle_store.write(c)
        for fn in self.candle_listeners:
            fn(c)
        self.chart.on_minute_close(c)

    def _minute_builder(self, key: str) -> CandleBuilder:
        """The builder that owns a chart key's 1-minute candles: a metal's is the bullion
        tracker's, a spot symbol's the world tracker's (E67), the rest the index one."""
        if self.bullion is not None and self.bullion.metal_of(key) is not None:
            return self.bullion.candles
        if self.world_prices is not None and key in self.world_prices.keys:
            return self.world_prices.candles
        return self.candles

    def _chart_minutes(self, key: str) -> list[Candle]:
        """A chart key's closed 1-minute candles, from the builder that owns them."""
        return self._minute_builder(key).closed(key)

    def _chart_current(self, key: str) -> Candle | None:
        """A chart key's 1-minute candle in progress (E59), from the builder that owns it."""
        return self._minute_builder(key).current(key)

    def _seed_chart(self, today: date) -> None:
        """Today's stored ticks through the chart's 10 s and 30 s builders, so a restart
        keeps the day's bars (E27); the side markets' (metals, spot) are in `bullion_ticks`."""
        keys = sorted(self.chart.keys)
        ticks = self.tick_store.read_day(today, keys)
        if self.bullion is not None or self.world_prices is not None:
            ticks += self.bullion_tick_store.read_day(today, keys)
            ticks.sort(key=lambda t: t.ts)
        self.chart.seed(ticks)

    def _on_chart_bar(self, bar: ChartBar) -> None:
        for fn in self.chart_bar_listeners:
            fn(bar)

    def _on_bias(self, b: BiasComputed) -> None:
        for fn in self.bias_listeners:
            fn(b)

    def _on_signal(self, s: Signal) -> None:
        if self.outcomes is not None:
            self.outcomes.on_signal(s)
        for fn in self.signal_listeners:
            fn(s)

    def _signal_engine(self, *, shadow: bool) -> SignalEngine:
        """An index signal engine; with `shadow`, the entry rule that is not live (its
        signals are scored, never offered)."""
        assert self.chains is not None
        return SignalEngine(
            clock=self.clock,
            params=self.params,
            resolved=self.resolved,
            chains=self.chains.chains,
            conn=self._conn,
            feed_live=self.feed_live,
            enforce_hours=self.enforce_hours,
            market_open=self.settings.market_open,
            market_close=self.settings.market_close,
            risk_free_rate=self.settings.risk_free_rate,
            on_signal=self._on_signal,
            shadow=shadow,
            config_version=self.config_version,
            spot_candles=self._spot_candles,
        )

    def _spot_candles(self, index: str) -> list[Candle]:
        """An index's closed 1-minute spot candles, for its ATR-sized levels (E55)."""
        r = self.resolved.get(index)
        return self.candles.closed(r.spot.instrument_key) if r is not None else []

    def _on_flow(self, reading: FlowReading) -> None:
        for engine in (self.signals, self.shadow_signals):
            if engine is not None:
                engine.on_flow(reading.index, reading.ts, reading.score)
        for fn in self.flow_listeners:
            fn(reading)

    def _on_outcome(self, o: Outcome) -> None:
        """A result or a closed horizon: send the signal out again so screens show it."""
        if o.result == "open" or self.signals is None:
            return  # the signal itself is announced just after its outcome starts
        s = self.signals.store.get(o.signal_id)
        if s is not None:
            for fn in self.signal_listeners:
                fn(s)

    def _spot_before(self, index: str, before_ms: int) -> float | None:
        """Spot at the close of the last whole minute that ended by `before_ms`."""
        r = self.resolved.get(index)
        if r is None:
            return None
        for c in reversed(self.candles.closed(r.spot.instrument_key)):
            if c.minute_ts + MINUTE_MS <= before_ms:
                return c.close
        return None

    def _on_trade(self, t: PaperTrade) -> None:
        for fn in self.trade_listeners:
            fn(t)

    def _price(self, key: str) -> Price | None:
        ltp = self.prices.ltp.get(key)
        return None if ltp is None else Price(ltp, self.prices.ts[key])

    def _last_recorded(self, key: str, before_ms: int) -> Price | None:
        t = self.tick_store.last_tick_before(key, before_ms)
        return None if t is None else Price(t.ltp, t.ts)

    def feed_live(self) -> bool:
        """The index feed is delivering: connected, and an NSE tick arrived recently."""
        last = self.last_index_tick_ts
        if self.health().state != "connected" or last is None:
            return False
        return self.clock.now_ms() - last <= self.settings.feed_live_max_tick_age_ms

    def bullion_status(self) -> tuple[BullionState, int | None] | None:
        """MCX session state for the MCX tabs, and since when prices are stale (spec §6.6).
        Bullion signals and paper trades need it live (`bullion_live`). With hours not
        enforced (the synthetic feed, by default) MCX is open whenever its ticks are fresh,
        as the index feed's liveness never reads the hours. None without bullion."""
        b = self.bullion
        if b is None:
            return None
        if self.enforce_hours:
            market: MarketStatus = self.mcx_clock.status()
            if market == "holiday":
                return "holiday", None
            if market != "live":
                return "closed", None
        last = b.last_tick_ts
        fresh = (
            self.health().state == "connected"
            and last is not None
            and self.clock.now_ms() - last <= self.settings.bullion_live_max_tick_age_ms
        )
        if fresh:
            return "live", None
        return "stale", b.gap_since or last

    # -- late start and outages --------------------------------------------

    async def _backfill(self) -> None:
        """The live feed only: today's candles and opening OI, so a late start is not a
        blind one.

        Every part may fail on its own; whatever is missing is logged and the app carries
        on, warming up from live data as it did before backfill existed.
        """
        rest = self._rest()
        if rest is None or self.chains is None:
            return
        now = self.clock.now_ms()
        this_minute = now - now % MINUTE_MS
        open_ms, _ = self.clock.session_bounds()
        late = now > open_ms + MINUTE_MS
        today = self.clock.today()
        notes: list[str] = []
        for index, r in self.resolved.items():
            counts: list[str] = []
            for inst in (r.spot, r.future):
                key = inst.instrument_key
                try:
                    got = await rest.intraday(key, before_ms=this_minute)
                    candles = [c for c in got if c.minute_ts >= open_ms]
                    self.candle_store.write_many(candles)
                except Exception as exc:
                    log.warning("candle backfill failed for %s: %s", key, type(exc).__name__)
                    candles = self.candle_store.read(key, open_ms, this_minute)
                    counts.append("failed")
                self.candles.seed(key, candles)
                counts.append(str(len(candles)))
            if self.bias is not None:
                self.bias.warm(index)
            chain = self.chains.chains[index]
            if late:
                chain.oi_baseline = "partial"  # until the snapshot says otherwise
            try:
                snaps = await rest.snapshot(r.spot.instrument_key, r.options_expiry)
                legs = apply_baseline(chain, snaps)
                counts.append(f"baseline={legs}/{len(chain.keys())}")
            except Exception as exc:
                log.warning("OI baseline failed for %s: %s", index, type(exc).__name__)
                counts.append("baseline=failed")
            try:
                found = await rest.year_range(r.spot.instrument_key, today)
                if found is not None:
                    self.range_52w[index] = found
                counts.append("52w=ok" if found else "52w=empty")
            except Exception as exc:
                log.warning("52-week range failed for %s: %s", index, type(exc).__name__)
                counts.append("52w=failed")
            notes.append(f"{index} candles={'/'.join(counts[:-2])} {counts[-2]} {counts[-1]}")
        self.feed_log.write(epoch_ms_now(), "backfill", "; ".join(notes))
        log.info("backfill: %s", "; ".join(notes))

    @functools.cached_property
    def gap_repairs(self) -> GapQueue:
        """The repairs of the minutes a feed gap carried forward (E69)."""
        return GapQueue(self._repair_gap)

    def _gap_over(self, market: str, start_ms: int, end_ms: int) -> None:
        """A live gap ended (`nse` or `mcx`): queue its repair from the exchange feed's
        candles. The stand-ins have none, and a replay plays its day as it was recorded."""
        if self._exchange() is not None:
            self.gap_repairs.gap_ended(market, start_ms, end_ms)

    def _gap_builders(self, market: str) -> list[tuple[str, CandleBuilder, list[str], bool]]:
        """What a market's gap repairs: (name, builder, keys, stored in `candles_1m`).
        Currency and crude share the socket with both, so either gap repairs them."""
        out: list[tuple[str, CandleBuilder, list[str], bool]] = []
        if market == "nse":
            out.append(("nse", self.candles, sorted(self._candle_keys()), True))
        elif self.bullion is not None:
            b = self.bullion
            out.append(("bullion", b.candles, [b.near_key(m) for m in b.contracts], True))
        if self.macro is not None:
            out.append(("macro", self.macro.candles, sorted(self.macro.keys), False))
        return out

    async def _repair_gap(self, market: str, start_ms: int, end_ms: int) -> bool:
        """Fetch and put in the gap's minutes, store them, redraw the index lines, log
        `gap_backfill` and tell the pages. Returns whether minutes are still missing."""
        rest = self._rest()
        if rest is None:
            return False
        now = self.clock.now_ms()
        this_minute = now - now % MINUTE_MS
        notes: list[str] = []
        filled = missing = False
        for name, builder, keys, stored in self._gap_builders(market):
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
        if market == "nse" and filled and self.bias is not None:
            for index in self.resolved:
                self.bias.redraw(index, start_ms - start_ms % MINUTE_MS)
        detail = f"{market}: {'; '.join(notes) or 'nothing loaded'}"
        self.feed_log.write(epoch_ms_now(), "gap_backfill", detail)
        log.info("gap backfill %s", detail)
        if filled:
            await self.events.publish(CandlesRepaired(market))
        return missing

    async def _baseline_new_strikes(self, change: SubscriptionChange) -> None:
        """Strikes that entered the window on a re-centre need an opening OI too; so do the
        next expiry's chain when it opens and its own re-centres (E68)."""
        rest = self._rest()
        if rest is None or self.chains is None:
            return
        if change.index.endswith(NEXT_LABEL):
            index = change.index.removesuffix(NEXT_LABEL)
            # not the property: a change queued before a failed start must not make one
            nexts: NextExpiryChains | None = self.__dict__.get("next_expiry")
            mgr = nexts.manager(change.index) if nexts is not None else None
            chain = mgr.chains.get(index) if mgr is not None else None
            r = mgr.resolved.get(index) if mgr is not None else None
        else:
            chain = self.chains.chains.get(change.index)
            r = self.resolved.get(change.index)
        if chain is None or r is None:
            return
        try:
            snaps = await rest.snapshot(r.spot.instrument_key, r.options_expiry)
            apply_baseline(chain, snaps, only=set(change.add))
        except Exception as exc:
            chain.oi_baseline = "partial"
            log.warning("OI baseline for new strikes failed: %s", type(exc).__name__)

    # -- the next expiry's chain (E68) --------------------------------------------------

    @functools.cached_property
    def next_expiry(self) -> NextExpiryChains:
        """The next expiry's chains, made on the first watch (the feed has started by
        then) and fed from the tick bus from then on."""
        chains = NextExpiryChains(
            master=self.master,
            # the day the current chain was resolved on: a session runs past midnight until
            # the next login, and the next chain is the one after the current chain's expiry
            today=self.started_day or self.clock.today(),
            strike_window=self.settings.strike_window,
            recenter_strikes=self.settings.recenter_strikes,
            queue=self._queue("nse_next"),
        )
        self.tick_bus.subscribe(chains.on_tick)
        return chains

    def _next_expiry_key(self, key: str) -> bool:
        """A next expiry's option key (not recorded); never one before the first watch."""
        nexts: NextExpiryChains | None = self.__dict__.get("next_expiry")
        return nexts is not None and nexts.owns(key)

    def _next_unavailable(self, index: str) -> str | None:
        """Why the next expiry's chain cannot be shown now; None: it can."""
        if self.settings.feed_provider == "replay":
            return "Live feed only"  # a replay plays what was recorded; it cannot subscribe
        if not self.started or self.chains is None:
            return NOT_STARTED  # the provider exists before `_start` has finished
        if index not in self.chains.chains:
            return "Unknown index"
        return None

    def watch_next_chain(self, index: str) -> ChainState:
        """A page shows the next expiry's chain (`NextExpiryChains.watch`). Raises
        `NextChainUnavailableError`. View only: nothing reads it but the page."""
        reason = self._next_unavailable(index)
        if reason is not None:
            raise NextChainUnavailableError(reason)
        assert self.chains is not None
        return self.next_expiry.watch(index, self.chains.chains[index])

    def unwatch_next_chain(self, index: str) -> None:
        """A page stopped showing it; nothing if no page ever did."""
        if "next_expiry" in self.__dict__:
            self.next_expiry.unwatch(index)

    def index_stats(self, index: str) -> IndexStats:
        """Day statistics for the details view (spec §7.4)."""
        r = self.resolved[index]
        spot_key, fut_key = r.spot.instrument_key, r.future.instrument_key
        day_start = ist_to_ms(datetime.combine(self.clock.today(), time(0, 0), tzinfo=IST))
        now = self.clock.now_ms()
        fut = FutDay(
            ltp=self.prices.ltp.get(fut_key),
            prev_close=self.prices.close_prev.get(fut_key),
            candles=tuple(self._today_candles(fut_key, day_start)),
            ago_5m=price_ago(self.candles.closed(fut_key), now),
        )
        return compute_stats(
            index,
            spot=self.prices.ltp.get(spot_key),
            fut=fut,
            spot_ago_5m=price_ago(self.candles.closed(spot_key), now),
            prev_close=self.prices.close_prev.get(spot_key),
            candles=self._today_candles(spot_key, day_start),
            range_52w=self.range_52w.get(index),
            vix=self.prices.ltp.get(VIX_KEY),
            vix_prev_close=self.prices.close_prev.get(VIX_KEY),
            updated_ts=self.prices.ts.get(spot_key),
            sectors=sector_quotes(
                self.settings.sector_indices.get(index, []),
                self.prices.ltp,
                self.prices.close_prev,
            ),
        )

    def _today_candles(self, key: str, day_start: int) -> list[Candle]:
        """A key's candles from `day_start` on, the forming one last."""
        day = [c for c in self.candles.closed(key) if c.minute_ts >= day_start]
        forming = self.candles.current(key)
        if forming is not None and forming.minute_ts >= day_start:
            day.append(forming)
        return day

    @property
    def bullion_keys(self) -> frozenset[str]:
        return self.bullion.keys if self.bullion is not None else frozenset()

    @property
    def bullion_option_keys(self) -> frozenset[str]:
        """The MCX options read (E53) and the futures they are written on."""
        return self.bullion_chains.keys if self.bullion_chains is not None else frozenset()

    @property
    def etf_keys(self) -> frozenset[str]:
        return self.etfs.keys if self.etfs is not None else frozenset()

    @property
    def world_keys(self) -> frozenset[str]:
        return self.world_prices.keys if self.world_prices is not None else frozenset()

    @property
    def macro_keys(self) -> frozenset[str]:
        return self.macro.keys if self.macro is not None else frozenset()

    def _latency_market(self, key: str) -> Market | None:
        """The market a side-market tick is timed under (enhancement 43): MCX bullion, US."""
        if key in self.bullion_keys:
            return "mcx"
        if key in self.world_keys:
            return "spot"  # cTrader's spot metals (E65)
        return None

    def is_side_market(self, key: str) -> bool:
        """MCX and currency keys: never the index candles, index liveness or `ticks`.

        Judged by segment as well as by the trackers' keys, so a replayed MCX or currency
        tick whose tracker did not load still stays out of the index pipeline.
        """
        return (
            key.startswith(SIDE_MARKET_SEGMENTS)
            or key in self.bullion_keys
            or key in self.macro_keys
        )

    # -- macro evidence (spec §6.8, §8.6) ---------------------------------------

    def macro_info(self, minute_ts: int) -> dict[str, EvidenceInfo]:
        """Where each macro series comes from and the minutes it holds, for the evidence
        (E48)."""
        return build_info(
            self.macro,
            upto_minute_ts=minute_ts,
            mcx_hours=self.mcx_clock.hours_text(),
        )

    def macro_view(self, minute_ts: int) -> dict[str, MacroSeries]:
        """The macro series to `minute_ts`; one is fresh only if its last tick is within
        `macro.max_age_seconds` of market time now."""
        return build_view(
            self.macro,
            upto_minute_ts=minute_ts,
            now_ms=self.clock.now_ms(),
            max_age_ms=self.params().macro.max_age_seconds * 1000,
        )

    def index_macro(self, index: str, minute_ts: int) -> list[IndicatorResult]:
        """The index bias's macro group: the other markets when the macro tracker is loaded,
        and for NIFTY the GIFT Nifty gap when the service is (live or replay)."""
        p = self.params().macro
        out: list[IndicatorResult] = []
        if self.macro is not None:
            out = index_macro_indicators(self.macro_view(minute_ts), p, self.macro_info(minute_ts))
        if index == "NIFTY" and self.gift is not None:
            day = ms_to_ist(minute_ts).date()
            open_ms, _ = self.clock.session_bounds(day)
            minutes = (minute_ts + MINUTE_MS - open_ms) / MINUTE_MS  # the minute has closed
            snap = self.gift.snapshot(day)
            info = EvidenceInfo(
                "GIFT Nifty (Upstox GLOBAL_INDEX|SGX NIFTY, fetched over REST): the previous"
                " NSE close against just before today's open",
                f"Read once NSE opens; weighted for the first {p.gift_fade_minutes} minutes",
                snap.ref_ts if snap else None,
                snap.preopen_ts if snap else None,
            )
            out.append(replace(gift_gap(snap, minutes, p), info=info))
        return out

    async def _gift_poll(self) -> None:
        """Live: fetch GIFT Nifty's overnight move once NSE is open, retrying until it comes."""
        while True:
            await asyncio.sleep(5)
            gift = self.gift
            rest = self._rest()
            if gift is None or rest is None or not gift.due(self.clock.now_ms()):
                continue
            try:
                await gift.fetch(rest)
            except Exception as exc:
                log.warning("GIFT Nifty fetch failed: %s", type(exc).__name__)

    def bullion_options(self, market: str, minute_ts: int) -> list[IndicatorResult]:
        """A market's MCX options votes (E53): GOLDM and SILVERM read their metal's chain.
        Nothing without the chains, or for a market with none."""
        chains = self.bullion_chains
        chain = chains.for_market(market) if chains is not None else None
        if chain is None:
            return []
        info = option_info(chain, minute_ts, self.mcx_clock.hours_text())
        votes = bullion_option_indicators(chain.history(minute_ts), self.params().bullion)
        return [replace(v, info=info) for v in votes]

    def bullion_macro(self, minute_ts: int) -> list[IndicatorResult]:
        """The bullion bias's macro group: the dollar; nothing without the currency feed."""
        if self.macro is None:
            return []
        return bullion_macro_indicators(
            self.macro_view(minute_ts), self.params().macro, self.macro_info(minute_ts)
        )

    def bullion_world(self, metal: str, minute_ts: int) -> list[IndicatorResult]:
        """The `world_metal` vote: XAUUSD for gold and its mini, XAGUSD for silver's."""
        world = self.world_prices
        name = family(metal).lower()
        if world is None or name not in world.symbols:
            return []
        p = self.params().macro
        series = world.series(
            name,
            upto_minute_ts=minute_ts,
            now_ms=self.clock.now_ms(),
            max_age_ms=p.max_age_seconds * 1000,
        )
        info = world.info(name, upto_minute_ts=minute_ts)
        return world_bullion_indicators(series, world.symbols[name], p, info=info)

    # -- spot gold and silver, the `spot_metals` connection (E65, spec §6.8) ---------

    def _spot(self) -> Connection | None:
        """The live feed's spot connection, when the settings bind one and it is set up."""
        if self.settings.feed_provider != "upstox":
            return None
        c = self.connections.get(self.settings.spot_metals)
        return c if c is not None and c.auth_state() != "not_configured" else None

    def _new_world_tracker(self) -> WorldTracker | None:
        """Named after where the prices come from: cTrader is the spot connection today."""
        source = f"cTrader ({self.settings.ctrader_host})"
        tracker = WorldTracker(self.settings.ctrader_symbols, source)
        return tracker if tracker.symbols else None

    async def _load_world(self) -> WorldTracker | None:
        """Live and set up: the tracker (the hub opens the stream, its token refreshed
        first if due). Replay with bullion: the tracker alone. Fails soft: the other feeds
        start whatever happens here."""
        s = self.settings
        if s.feed_provider == "replay":
            return self._new_world_tracker() if s.replay_bullion else None
        return self._new_world_tracker() if self._spot() is not None else None

    def attach_world(self, tracker: WorldTracker) -> None:
        """Wire the spot tracker onto the tick bus, and give each symbol a chart (E67),
        named by the symbol (XAUUSD): its 1-minute closes are sent as `1m` bars."""
        self.world_prices = tracker
        self.tick_bus.subscribe(tracker.on_tick)
        for name in tracker.symbols:
            key = tracker.key(name)
            if key is not None:
                self.chart.add(tracker.symbols[name], key, key, minute_frames=True)
        tracker.candles.on_close(self.chart.on_minute_close)

    async def restart_world(self) -> None:
        """New spot credentials: open the stream again with them, no app restart.

        The tracker and its candles stay. A session that has not started does nothing
        (its start loads the spot feed anyway); one started before the spot connection was
        set up gains the tracker now, on the live feed."""
        hub = self.hub
        name = hub.roles.get(SPOT_METALS) if hub is not None else None
        if not self.started or hub is None or name is None:
            return
        if self.world_prices is None and self._spot() is not None:
            tracker = self._new_world_tracker()
            if tracker is not None:
                self.attach_world(tracker)
        if self.world_prices is not None:
            hub.want("world", SPOT_METALS, sorted(self.world_prices.keys))
        await hub.restart(name)
        await self.events.publish(CtraderChanged(hub.connections[name].auth_state()))

    def _world_history(self, key: str, candles: list[Candle], prev_close: float | None) -> None:
        """The first connect's backfill: closed minutes (only into an empty series, so a
        reconnect never adds them twice) and the previous close."""
        tracker = self.world_prices
        name = tracker.name_of_key(key) if tracker is not None else None
        if tracker is None or name is None:
            return
        if candles and not tracker.candles.closed(key):
            tracker.seed(name, candles)
        if prev_close is not None:
            tracker.set_prev_close(name, prev_close)

    def _world_gap(self, key: str, candles: list[Candle]) -> None:
        """A reconnect's minutes (E69): put in the spot minutes missed while the spot feed
        was down, log `gap_backfill` and tell the pages."""
        tracker = self.world_prices
        name = tracker.name_of_key(key) if tracker is not None else None
        if tracker is None or name is None:
            return
        got = tracker.fill(name, candles)
        detail = f"spot: {tracker.symbols[name]} minutes={len(got)}"
        self.feed_log.write(epoch_ms_now(), "gap_backfill", detail)
        log.info("gap backfill %s", detail)
        if got:
            self._tasks.append(
                asyncio.create_task(self.events.publish(CandlesRepaired("spot")), name="repaired")
            )

    async def _load_macro(self, today: date) -> MacroTracker | None:
        """Currency, crude, gold and silver contracts and today's candles; every step fails
        soft."""
        rest = self._rest()
        if rest is None:
            return None
        contracts = await macro_mod.load_macro_contracts(rest, today)
        if not contracts:
            return None
        tracker = MacroTracker(contracts)
        try:
            await macro_mod.backfill(rest, tracker, self.clock.now_ms())
        except Exception as exc:
            log.warning("macro backfill failed: %s", type(exc).__name__)
        return tracker

    async def _load_recorded_macro(self, day: date) -> MacroTracker | None:
        files = self._files()
        if files is None:
            return None
        contracts = await macro_mod.recorded_macro_contracts(files, day)
        return MacroTracker(contracts) if contracts else None

    def attach_macro(self, tracker: MacroTracker) -> None:
        self.macro = tracker
        self.tick_bus.subscribe(tracker.on_tick)

    async def _load_etfs(self, today: date) -> EtfTracker | None:
        """The gold and silver ETFs; their start quote and 52-week range on the live feed.

        Replay has their recorded ticks but makes no network call. Fails soft.
        """
        etfs = etfs_mod.etfs_from(self.settings)
        if not etfs:
            return None
        rest = self._rest()
        if rest is not None:
            try:
                etfs = await etfs_mod.enrich_etfs(rest, etfs, today)
            except Exception as exc:
                log.warning("ETF start data failed: %s", type(exc).__name__)
        return EtfTracker(etfs)

    def attach_etfs(self, tracker: EtfTracker) -> None:
        """NSE ticks: they keep the ordinary path (`prices`, `ticks`); this is the view."""
        self.etfs = tracker
        self.tick_bus.subscribe(tracker.on_tick)

    async def _load_bullion(self, today: date) -> BullionTracker | None:
        """Gold and silver contracts, their start-of-day data and today's candles (§6.6).

        Nothing here can stop the index feed: every step fails soft.
        """
        rest = self._rest()
        if rest is None:
            return None
        contracts = await bullion_mod.load_contracts(rest, today)
        if not contracts:
            return None
        contracts = await bullion_mod.enrich(rest, contracts, today)
        tracker = BullionTracker(contracts, on_candle=self._on_bullion_candle)
        now = self.clock.now_ms()
        await bullion_mod.backfill(rest, tracker, now)
        try:
            self.restore_bullion(tracker, today, before_ms=now - now % MINUTE_MS)
        except Exception as exc:
            log.warning("bullion restore from recorded ticks failed: %s", type(exc).__name__)
        return tracker

    def restore_bullion(self, tracker: BullionTracker, day: date, *, before_ms: int) -> int:
        """After a restart: the day's recorded near-contract ticks rebuild the per-minute
        book and the buy/sell split, so the OI and order-flow votes need not warm up
        again (E49); only recording that runs up to the restart, within
        `bullion.restore_max_gap_minutes`. Live only: a replay feeds the same ticks itself."""
        keys = sorted(tracker.near_key(m) for m in tracker.contracts)
        ticks = self.bullion_tick_store.read_day(day, keys)
        max_gap_ms = self.params().bullion.restore_max_gap_minutes * MINUTE_MS
        restored = tracker.restore(ticks, before_ms=before_ms, max_gap_ms=max_gap_ms)
        log.info("bullion: %d minutes of book restored from recorded ticks", restored)
        return restored

    # -- MCX options as evidence (E53) ----------------------------------------------------

    async def _add_bullion_options(self, today: date, tracker: BullionTracker) -> None:
        """The metals' option chains, from the day's cached MCX file; live, today's recorded
        option ticks rebuild their minutes. Fails soft: bullion runs without them."""
        day = (
            today
            if self.settings.feed_provider != "replay"
            else self.replay_day or self._replay_day()
        )
        chains = await self._load_bullion_options(day, tracker)
        if chains is None:
            return
        if self.settings.feed_provider == "upstox":
            now = self.clock.now_ms()
            try:
                self.restore_bullion_options(chains, day, before_ms=now - now % MINUTE_MS)
            except Exception as exc:
                log.warning("bullion options restore failed: %s", type(exc).__name__)
        self.attach_bullion_options(chains)

    async def _load_bullion_options(
        self, day: date, tracker: BullionTracker, *, price: Mapping[str, float] | None = None
    ) -> BullionChains | None:
        """GOLD's and SILVER's chains, each started at its future's price when that is the
        tab's near future (`price`, else the last candle's close or the start quote); a
        series on another future places its window at that future's first tick."""
        options = await self._bullion_option_instruments(day)
        if options is None:
            return None
        chains: dict[str, MetalChain] = {}
        for metal in CHAIN_METALS:
            if metal not in tracker.contracts:
                continue
            chain = MetalChain(metal, options, params=self.params)
            chain.start(day, None)
            if chain.series is None:
                continue
            near = price.get(metal) if price is not None else _near_price(tracker, metal)
            if chain.series.underlying_key == tracker.near_key(metal) and near is not None:
                chain.start(day, near)
            chains[metal] = chain
        return BullionChains(chains) if chains else None

    async def _bullion_option_instruments(self, day: date) -> list[Instrument] | None:
        """The metals' options: the synthetic feed's generated ones, else the day's cached
        MCX file. None, logged, when there are none."""
        if self._synthetic_mcx is not None:
            return self._synthetic_mcx[1]
        try:
            found = await self._recorded(day, [options("MCX_FO", CHAIN_METALS)])
            if found is None:
                log.warning("no MCX instrument file for %s: no bullion options", day)
            return found
        except Exception as exc:
            log.warning("MCX options unavailable: %s", type(exc).__name__)
            return None

    def attach_bullion_options(self, chains: BullionChains) -> None:
        self.bullion_chains = chains
        self.tick_bus.subscribe(chains.on_tick)

    def restore_bullion_options(self, chains: BullionChains, day: date, *, before_ms: int) -> int:
        """After a restart, as `restore_bullion` (E49): the day's recorded option ticks,
        only a recording that runs up to the restart. Returns the minutes rebuilt."""
        keys = sorted(chains.series_keys)
        ticks = self.bullion_tick_store.read_day(day, keys) if keys else []
        max_gap_ms = self.params().bullion.restore_max_gap_minutes * MINUTE_MS
        restored = chains.restore(ticks, before_ms=before_ms, max_gap_ms=max_gap_ms)
        if restored:
            log.info("bullion options: %d minutes restored from recorded ticks", restored)
        return restored

    def close_option_minutes(self, now_ms: int) -> None:
        """Close the chains' minutes, then queue the subscription changes of a re-centre or
        a roll. A futures key the tabs trade is never added or dropped here."""
        if self.bullion_chains is None:
            return
        changes = self.bullion_chains.close_through(now_ms)
        if self.settings.feed_provider == "replay":
            return  # a replay subscribed every strike of the series at start
        futures = self.bullion_keys
        for change in changes:
            add = [k for k in change.add if k not in futures]
            remove = [k for k in change.remove if k not in futures]
            if add or remove:
                self._sub_changes.put_nowait(
                    ("bullion_options", SubscriptionChange(change.index, add, remove))
                )

    def _load_synthetic_bullion(self, today: date) -> BullionTracker | None:
        """The synthetic feed: generated contracts and options, so no start quote, year
        range, backfill or restore. Their walks are added to the provider (`_mcx_universes`)."""
        futures = bullion_synthetic.synthetic_futures_master(today)
        self._synthetic_mcx = (futures, bullion_synthetic.synthetic_options(today, futures))
        contracts = bullion_mod.contracts_from(futures, today)
        return BullionTracker(contracts, on_candle=self._on_bullion_candle) if contracts else None

    def _mcx_universes(self) -> list[SyntheticUniverse]:
        """The synthetic feed's MCX and currency walks: bullion's metals with their minis,
        later months and options, then macro's contracts. One key has one source: a future
        bullion walks gets no walk of macro's, so NIFTY's gold vote reads the GOLD tab's
        price. With hours enforced, each is quiet outside its market's hours."""
        mcx = self.mcx_clock.in_session if self.enforce_hours else None
        out: list[SyntheticUniverse] = []
        walked: set[str] = set()
        if self.bullion is not None and self._synthetic_mcx is not None:
            futures, options = self._synthetic_mcx
            out += bullion_synthetic.universes(
                self.bullion.contracts, futures, options, is_open=mcx
            )
            walked = {f.instrument_key for f in futures}
        if self.macro is not None:
            currency = self.currency_clock.in_session if self.enforce_hours else None
            out += macro_synthetic.universes(
                self.macro.contracts, skip=walked, mcx_open=mcx, currency_open=currency
            )
        return out

    @functools.cached_property
    def currency_clock(self) -> MarketClock:
        """USD/INR's hours, 09:00 to 17:00 on NSE's trading days: the synthetic currency
        walk keeps them when hours are enforced."""
        return self.clock.with_hours(
            market_open=time(9, 0),
            market_close=time(17, 0),
            calendar=MarketCalendar(load_holidays(self.settings.holidays_file), {}),
        )

    async def _load_recorded_bullion(self, day: date) -> BullionTracker | None:
        """Replay: that day's contracts from its cached MCX file; no network, no backfill."""
        found = await self._recorded(day, [futures("MCX_FO", bullion_mod.CONTRACTS)])
        if found is None:
            log.warning("no MCX instrument file for %s: bullion is not replayed", day)
            return None
        contracts = bullion_mod.contracts_from(found, day)
        if not contracts:
            return None
        return BullionTracker(contracts, on_candle=self._on_bullion_candle)

    def attach_bullion(self, tracker: BullionTracker) -> None:
        """Wire the bullion tracker and its trading desk onto the tick bus."""
        self.bullion = tracker
        self.tick_bus.subscribe(tracker.on_tick)
        # Stored keyed by the MCX key, so they survive a restart; never the shared builder.
        tracker.candles.on_close(self.candle_store.write)
        for metal in tracker.contracts:
            key = tracker.near_key(metal)
            self.chart.add(metal, key, key)
        tracker.candles.on_close(self.chart.on_minute_close)
        desk = BullionDesk(
            tracker=tracker,
            clock=self.mcx_clock,
            params=self.params,
            conn=self._conn,
            feed_live=self.bullion_live,
            enforce_hours=self.enforce_hours,
            price=self._price,
            last_recorded=self._last_recorded_bullion,
            on_bias=self._on_bias,
            on_signal=self._on_bullion_signal,
            on_trade=self._on_trade,
            config_version=self.config_version,
            macro=self.bullion_macro,
            world=self.bullion_world,
            options=self.bullion_options,
            bank=self.bank,
            events=self.us_events,
        )
        self.bullion_desk = desk
        self.tick_bus.subscribe(desk.on_tick)

    @functools.cached_property
    def us_events(self) -> tuple[UsEvent, ...]:
        """The US data releases that pause bullion (E18), read once."""
        return _load_us_events(self.settings.us_events_file)

    @functools.cached_property
    def chart(self) -> ChartBars:
        """The chart's 10 s, 30 s and 5 m bars (E27): display only, never the bias."""
        return ChartBars(
            self.params,
            self._chart_minutes,
            self._on_chart_bar,
            session=self._chart_session,
            current=self._chart_current,
        )

    @functools.cached_property
    def chart_bar_listeners(self) -> list[Callable[[ChartBar], None]]:
        return []

    @functools.cached_property
    def bullion_tick_store(self) -> TickStore:
        return TickStore(self._conn, table="bullion_ticks")

    def _last_recorded_bullion(self, key: str, before_ms: int) -> Price | None:
        t = self.bullion_tick_store.last_tick_before(key, before_ms)
        return None if t is None else Price(t.ltp, t.ts)

    def bullion_live(self) -> bool:
        status = self.bullion_status()
        return status is not None and status[0] == "live"

    def _on_bullion_signal(self, s: Signal) -> None:
        """Bullion signals skip the outcome yardstick: it scores NSE spot moves."""
        for fn in self.signal_listeners:
            fn(s)

    def _on_bullion_candle(self, metal: str, c: Candle) -> None:
        for fn in self.bullion_candle_listeners:
            fn(metal, c)

    def expecting_ticks(self) -> bool:
        """Silence outside market hours is not an outage."""
        return not self.enforce_hours or self.clock.status() == "live"

    def _track_gap(self) -> None:
        """Record when the feed goes quiet during the session, and for how long."""
        self._track_bullion_gap()
        now = self.clock.now_ms()
        live = self.feed_live()
        if live:
            self._was_live = True
            if self.gap_since is not None:
                self.last_gap = (self.gap_since, now)
                self.feed_log.write(
                    epoch_ms_now(), "feed_gap_end", f"gap_ms={now - self.gap_since}"
                )
                self._gap_over("nse", self.gap_since, now)
                log.warning("feed back after %.1f s", (now - self.gap_since) / 1000)
                self.gap_since = None
            return
        if self.gap_since is None:
            if not self._was_live or not self.expecting_ticks():
                return
            last = self.last_index_tick_ts
            self.gap_since = last if last is not None else now
            self.feed_log.write(epoch_ms_now(), "feed_gap_start", f"last_tick_ts={last}")
            log.warning("feed gap: no ticks since %s", last)
        elif not self.expecting_ticks():
            # The market closed during the outage; nothing more will come today.
            self.feed_log.write(epoch_ms_now(), "feed_gap_end", "market_closed")
            self.gap_since = None
            self._was_live = False

    def _track_bullion_gap(self) -> None:
        """Log MCX outages to `feed_events`. Nothing else reacts: bullion is display only."""
        b = self.bullion
        status = self.bullion_status()
        if b is None or status is None:
            return
        state = status[0]
        if state == "live":
            b.was_live = True
            if b.gap_since is not None:
                now = self.clock.now_ms()
                self.feed_log.write(
                    epoch_ms_now(), "bullion_gap_end", f"gap_ms={now - b.gap_since}"
                )
                self._gap_over("mcx", b.gap_since, now)
                b.gap_since = None
        elif state == "stale":
            if b.gap_since is None and b.was_live:
                last = b.last_tick_ts
                b.gap_since = last if last is not None else self.clock.now_ms()
                if self.bullion_desk is not None:
                    self.bullion_desk.paper.mark_gap()
                self.feed_log.write(epoch_ms_now(), "bullion_gap_start", f"last_tick_ts={last}")
        else:  # MCX closed: an outage in progress ends with the session
            if b.gap_since is not None:
                self.feed_log.write(epoch_ms_now(), "bullion_gap_end", "market_closed")
            b.gap_since = None
            b.was_live = False

    async def _apply_subscription_changes(self) -> None:
        """The re-centres queued from the tick path, applied in order: subscribe, drop, then
        fetch the new strikes' opening OI. The hub counts each owner's keys: a key another
        market still wants stays subscribed. Dropped while no hub exists."""
        while True:
            owner, change = await self._sub_changes.get()
            if self.hub is None:
                continue
            await self.hub.change(owner, EXCHANGE_FEED, change.add, change.remove)
            if change.add and owner in ("nse", "nse_next"):
                await self._baseline_new_strikes(change)
            self.feed_log.write(
                epoch_ms_now(),
                "next_chain" if change.index.endswith(NEXT_LABEL) else "recentre",
                f"{change.index} +{len(change.add)} -{len(change.remove)}",
            )

    def _close_quiet_minutes(self) -> None:
        """Every 1-minute builder's rule: a quiet minute closes on time (the chart's bars,
        the macro window, a spot chart's 1 m bar, E67)."""
        builders: list[tuple[str, CandleBuilder | ChartBars | None]] = [
            ("candles", self.candles),
            ("chart bars", self.chart),
            ("bullion candles", self.bullion.candles if self.bullion is not None else None),
            ("macro candles", self.macro.candles if self.macro is not None else None),
            ("spot candles", self.world_prices.candles if self.world_prices is not None else None),
        ]
        for name, builder in builders:
            if builder is not None:
                with _chore(name):
                    builder.flush_stale(self.clock.now_ms())

    async def _housekeeping(self) -> None:
        """Every half second: flush the tick stores, close quiet bars, run the timers of the
        engines and trades, track gaps and push health. Each step is a `_chore`, so one
        failing never stops the others."""
        last_minute = None
        while True:
            await asyncio.sleep(0.5)
            with _chore("tick stores"):
                self.tick_store.flush()
                self.bullion_tick_store.flush()
            self._close_quiet_minutes()
            if self.bullion_chains is not None:
                with _chore("bullion options"):
                    self.close_option_minutes(self.clock.now_ms())
            if self.bullion_desk is not None:
                with _chore("bullion desk"):
                    for lag in self.bullion_desk.housekeeping(self.clock.now_ms()):
                        self.latency.record("bullion_eval_lag", lag, at_ms=epoch_ms_now())
            for engine in (self.signals, self.shadow_signals):
                if engine is not None:
                    with _chore("signal lapses"):
                        engine.tick(self.clock.now_ms())
            if self.paper is not None:
                with _chore("paper trades"):
                    self.paper.tick(self.clock.now_ms())
            if self.outcomes is not None:
                with _chore("outcomes"):
                    self.outcomes.tick(self.clock.now_ms())
            with _chore("feed gap"):
                self._track_gap()
            with _chore("connections"):
                if self.hub is not None:
                    self.hub.housekeeping(epoch_ms_now())
            with _chore("health"):
                await self._publish_health()
            # latency is summarised per wall-clock minute, not market minute
            minute = epoch_ms_now() // 60_000
            if minute != last_minute:
                last_minute = minute
                with _chore("latency"):
                    self.latency.persist_minute(self._conn, minute * 60_000)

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
            self.feed_live(),
            self.clock.status(),
            self.gap_since,
            self.bullion_status(),
            self._exchange_auth(),
        )
        if key != self._health_key:
            self._health_key = key
            self._last_health = h
            await self.events.publish(
                FeedHealthChanged(h.state, h.last_tick_ts, h.reconnects, h.subscribed, h.provider)
            )

    def _exchange_auth(self) -> str | None:
        hub = self.hub
        c = hub.bound(EXCHANGE_FEED) if hub is not None else None
        return c.auth_state() if c is not None else None

    def health(self) -> FeedHealth:
        if self.provider is None:
            return FeedHealth("disconnected", None, 0, 0, self.settings.feed_provider)
        return self.provider.health()


def _near_price(tracker: BullionTracker, metal: str) -> float | None:
    """A metal's near future at start: its last closed candle, else its start quote."""
    candles = tracker.closed_candles(metal)
    if candles:
        return candles[-1].close
    quote = tracker.contracts[metal].quote
    return quote.ltp if quote is not None else None
