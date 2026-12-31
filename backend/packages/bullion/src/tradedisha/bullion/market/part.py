"""Bullion's market part (spec §22, §25): GOLD, GOLDM, SILVER and SILVERM in the session.

The tracker and its own candle builder, the MCX options chains, the trading desk (bias,
signals, paper trades on `mcx_clock`), the US data releases and the spot metals
(`WorldTracker`, fed by whatever `spot_metals` is bound to), with the world's futures
beside them (`metal_futures`). Every load step fails soft, so
the other markets always start.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import Callable, Coroutine, Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from tradedisha.bullion.config import BullionSettings
from tradedisha.bullion.engine.desk import BullionDesk
from tradedisha.bullion.engine.evidence import option_info
from tradedisha.bullion.indicators.metals import world_bullion_indicators
from tradedisha.bullion.indicators.options import bullion_option_indicators
from tradedisha.bullion.instruments import synthetic_master as bullion_synthetic
from tradedisha.bullion.market import tracker as bullion_mod
from tradedisha.bullion.market.chain import CHAIN_METALS, BullionChains, MetalChain
from tradedisha.bullion.market.tracker import CONTRACTS, RESTORE_COLS, BullionTracker, family
from tradedisha.bullion.market.us_events import UsEvent, read_us_events
from tradedisha.bullion.market.world import WorldTracker, busiest_contracts
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.clock import MarketStatus, epoch_ms_now
from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import (
    EXCHANGE_FEED,
    METAL_FUTURES,
    SPOT_METALS,
    Connection,
    Role,
)
from tradedisha.core.connections.sources import (
    FUTURES_PREFIX,
    FuturesContract,
    FuturesSource,
    SpotHistory,
    futures,
    options,
    spot_key,
)
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.engine.trading import MarketTrading, Price, TradeSource
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.feed.synthetic import SyntheticUniverse
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.logs import timed
from tradedisha.core.market.candles import MINUTE_MS, Candle, CandleBuilder
from tradedisha.core.market.gap_watch import GapEvents, GapWatch
from tradedisha.core.modules import Banner, GapBuilder, MarketPart
from tradedisha.core.parameters.model import Trend
from tradedisha.core.store.ticks import TickTable, day_bounds_ms
from tradedisha.macro.indicators.votes import bullion_macro_indicators
from tradedisha.macro.market.part import MacroMarket, mcx_clock

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session

log = logging.getLogger(__name__)

BullionState = Literal["live", "stale", "closed", "holiday"]
GROUP_MCX = "MCX"  # the Live Feeds drawer's group
FUTURES_RETRY_S = 60.0  # between two askings for the world futures' contracts
_pause = asyncio.sleep


def _load_us_events(path: Path) -> tuple[tuple[UsEvent, ...], tuple[str, ...]]:
    """The US data releases that pause bullion, and what could not be read of the file.
    Fails soft, like every bullion load step: a line that cannot be read is left out, said
    in the log and in bullion's health, and the others still pause; a file that cannot be
    read at all leaves bullion with no pause."""
    try:
        events, bad = read_us_events(path)
    except OSError as exc:
        log.exception("us events file not read; bullion runs without a release pause")
        return (), (f"{path.name}: not read ({type(exc).__name__})",)
    for line in bad:
        log.error("us events: %s; that release does not pause bullion", line)
    log.info("us events: %d releases from %s", len(events), path.name)
    return events, bad


def _near_price(tracker: BullionTracker, metal: str) -> float | None:
    """A metal's near future at start: its last closed candle, else its start quote."""
    candles = tracker.closed_candles(metal)
    if candles:
        return candles[-1].close
    quote = tracker.contracts[metal].quote
    return quote.ltp if quote is not None else None


class BullionMarket(MarketPart):
    """MCX gold and silver in a session: their prices, options, world prices, bias, signals and
    the hours they keep. The pieces are None until `load()` has wired them."""

    name = "bullion"
    owners = ("bullion", "bullion_options", "world", "world_futures")
    table: TickTable | None = "bullion_ticks"

    @property
    def settings(self) -> BullionSettings:
        return settings_as(self.session.settings, BullionSettings)

    def params(self) -> BullionParams:
        """Bullion's parameters in force now: its section of the set."""
        return self.session.params().section(BullionParams)

    def _trend(self) -> Trend:
        return self.params().trend

    def __init__(self, session: Session) -> None:
        self.session = session
        # MCX hours and holidays on the session's time source, so a replay drives both
        self.mcx_clock = mcx_clock(self.settings, session.clock, session.market_days)
        self.candle_listeners: list[Callable[[str, Candle], None]] = []
        self._clear()

    def _clear(self) -> None:
        self.tracker: BullionTracker | None = None  # GOLD, GOLDM, SILVER, SILVERM (§22)
        # a replayed day whose MCX file was not kept: nothing says which contracts ticked
        self.contracts_unknown = False
        self.gaps = self._new_watch()
        self.desk: BullionDesk | None = None  # bullion bias, signals, paper (§25)
        self.chains: BullionChains | None = None  # GOLD and SILVER's MCX options
        self.world: WorldTracker | None = None  # spot gold and silver, `spot_metals`
        self.futures: WorldTracker | None = None  # their world futures, `metal_futures`
        # the synthetic feed's generated MCX futures and options, when it plays bullion
        self._synthetic: tuple[list[Instrument], list[Instrument]] | None = None

    @classmethod
    def of(cls, session: Session) -> BullionMarket | None:
        part = session.market(cls.name)
        return part if isinstance(part, BullionMarket) else None

    @functools.cached_property
    def _releases(self) -> tuple[tuple[UsEvent, ...], tuple[str, ...]]:
        return _load_us_events(self.settings.us_events_file)

    @property
    def us_events(self) -> tuple[UsEvent, ...]:
        """The US data releases that pause bullion, read once."""
        return self._releases[0]

    @property
    def release_errors(self) -> tuple[str, ...]:
        """The lines of the releases' file that could not be read: no pause for those."""
        return self._releases[1]

    # -- start ------------------------------------------------------------------------

    async def load(self, today: date) -> None:
        """The contracts and their desk, the options and the spot tracker; each fails soft."""
        s = self.settings
        tracker: BullionTracker | None = None
        if s.feed_provider == "upstox":
            tracker = await self._load_live(today)
        elif self.session.replays_side_markets():
            tracker = await self._load_recorded(self.session.recorded_day())
        elif s.feed_provider == "synthetic" and s.synthetic_mcx:
            tracker = self._load_synthetic(today)
        if tracker is not None:
            self.attach(tracker)
            await self._add_options(today, tracker)
        world = self._load_world()
        if world is not None:
            self.attach_world(world)
        self._load_recorded_futures()
        if self.chains is not None:  # the feed subscribes their windows next
            for chain in self.chains.chains.values():
                chain.mark_subscribed()

    def undo(self) -> None:
        self._clear()

    async def _load_live(self, today: date) -> BullionTracker | None:
        """Gold and silver contracts, their start-of-day data and today's candles (§22.1)."""
        rest = self.session.rest()
        if rest is None:
            return None
        with timed(log, "bullion: contracts"):
            contracts = await bullion_mod.load_contracts(rest, today)
        if not contracts:
            return None
        with timed(log, "bullion: quotes and year ranges"):
            contracts = await bullion_mod.enrich(rest, contracts, today)
        tracker = BullionTracker(contracts, on_candle=self.on_candle)
        now = self.session.clock.now_ms()
        with timed(log, "bullion: the day's candles"):
            await bullion_mod.backfill(rest, tracker, now)
        try:
            with timed(log, "bullion: the book from recorded ticks"):
                self.restore(tracker, today, before_ms=now - now % MINUTE_MS)
        except Exception as exc:
            log.warning("bullion restore from recorded ticks failed: %s", type(exc).__name__)
        return tracker

    async def _load_recorded(self, day: date) -> BullionTracker | None:
        """Replay: that day's contracts from its cached MCX file; no network, no backfill."""
        found = await self.session.recorded(day, [futures("MCX_FO", bullion_mod.CONTRACTS)])
        if found is None:
            log.warning("no MCX instrument file for %s: bullion is not replayed", day)
            self.contracts_unknown = True
            return None
        contracts = bullion_mod.contracts_from(found, day)
        if not contracts:
            return None
        return BullionTracker(contracts, on_candle=self.on_candle)

    def _load_synthetic(self, today: date) -> BullionTracker | None:
        """The synthetic feed: generated contracts and options, so no start quote, year
        range, backfill or restore. Their walks go to the provider (`universes`)."""
        futs = bullion_synthetic.synthetic_futures_master(today)
        self._synthetic = (futs, bullion_synthetic.synthetic_options(today, futs))
        contracts = bullion_mod.contracts_from(futs, today)
        return BullionTracker(contracts, on_candle=self.on_candle) if contracts else None

    def restore(self, tracker: BullionTracker, day: date, *, before_ms: int) -> int:
        """After a restart: the day's recorded near-contract ticks rebuild the per-minute
        book and the buy/sell split, so the OI and order-flow votes need not warm up
        again; only recording that runs up to the restart, within
        `bullion.restore_max_gap_minutes`. Live only: a replay feeds the same ticks itself."""
        keys = sorted(tracker.near_key(m) for m in tracker.contracts)
        store = self.session.bullion_tick_store
        # each contract through its own index, and only what the book and the split read:
        # late in the day they are hundreds of thousands of ticks (spec §12.3)
        ticks = [t for key in keys for t in store.iter_key(day, key, cols=RESTORE_COLS)]
        max_gap_ms = self.params().bullion.restore_max_gap_minutes * MINUTE_MS
        restored = tracker.restore(ticks, before_ms=before_ms, max_gap_ms=max_gap_ms)
        log.info("bullion: %d minutes of book restored from recorded ticks", restored)
        return restored

    def listen(self, tracker: BullionTracker) -> None:
        """Take a tracker and put it on the tick bus, behind bullion's liveness: a tick that
        ends a silence marks the open trades before anything fills on it."""
        self.tracker = tracker
        self.gaps = self._new_watch()  # a new tracker has seen no tick, nor an outage
        self.session.tick_bus.subscribe(self._note_tick)
        self.session.tick_bus.subscribe(tracker.on_tick)

    def attach(self, tracker: BullionTracker) -> None:
        """Wire the bullion tracker and its trading desk onto the tick bus."""
        s = self.session
        self.listen(tracker)
        # Stored keyed by the MCX key, so they survive a restart; never the shared builder.
        tracker.candles.on_close(s.candle_store.write)
        for metal in tracker.contracts:
            key = tracker.near_key(metal)
            s.chart.add(metal, key, key, trend=self._trend)
        tracker.candles.on_close(s.chart.on_minute_close)
        desk = BullionDesk(
            tracker=tracker,
            clock=self.mcx_clock,
            params=self.params,
            trading=s.trading,
            conn=s.conn,
            feed_live=self.live,
            max_late_ms=self.settings.bullion_live_max_tick_age_ms,
            enforce_hours=s.enforce_hours,
            price=s.price,
            last_recorded=self._last_recorded,
            hold=s.hold(self.name),
            on_bias=s.on_bias,
            on_signal=self._on_signal,
            config_version=s.config_version,
            macro=self.macro_votes,
            world=self.world_votes,
            options=self.option_votes,
            events=self.us_events,
        )
        self.desk = desk
        s.tick_bus.subscribe(desk.on_tick)

    def _on_signal(self, sig: Signal) -> None:
        """Bullion signals skip the outcome yardstick: it scores NSE spot moves."""
        self.session.on_signal(sig)

    def on_candle(self, metal: str, c: Candle) -> None:
        for fn in self.candle_listeners:
            fn(metal, c)

    def _last_recorded(self, key: str, before_ms: int) -> Price | None:
        t = self.session.bullion_tick_store.last_tick_before(key, before_ms)
        return None if t is None else Price.of(t)

    # -- MCX options as evidence ------------------------------------------------

    async def _add_options(self, today: date, tracker: BullionTracker) -> None:
        """The metals' option chains, from the day's cached MCX file; live, today's recorded
        option ticks rebuild their minutes. Fails soft: bullion runs without them."""
        replay = self.settings.feed_provider == "replay"
        day = self.session.recorded_day() if replay else today
        chains = await self.load_options(day, tracker)
        if chains is None:
            return
        if self.settings.feed_provider == "upstox":
            now = self.session.clock.now_ms()
            try:
                with timed(log, "bullion: the options from recorded ticks"):
                    self.restore_options(chains, day, before_ms=now - now % MINUTE_MS)
            except Exception as exc:
                log.warning("bullion options restore failed: %s", type(exc).__name__)
        self.attach_options(chains)

    async def load_options(
        self, day: date, tracker: BullionTracker, *, price: Mapping[str, float] | None = None
    ) -> BullionChains | None:
        """GOLD's and SILVER's chains, each started at its future's price when that is the
        tab's near future (`price`, else the last candle's close or the start quote); a
        series on another future places its window at that future's first tick."""
        opts = await self._option_instruments(day)
        if opts is None:
            return None
        chains: dict[str, MetalChain] = {}
        for metal in CHAIN_METALS:
            if metal not in tracker.contracts:
                continue
            chain = MetalChain(metal, opts, params=self.params)
            chain.start(day, None)
            if chain.series is None:
                continue
            near = price.get(metal) if price is not None else _near_price(tracker, metal)
            if chain.series.underlying_key == tracker.near_key(metal) and near is not None:
                chain.start(day, near)
            chains[metal] = chain
        return BullionChains(chains) if chains else None

    async def _option_instruments(self, day: date) -> list[Instrument] | None:
        """The metals' options: the synthetic feed's generated ones, else the day's cached
        MCX file. None, logged, when there are none."""
        if self._synthetic is not None:
            return self._synthetic[1]
        try:
            found = await self.session.recorded(day, [options("MCX_FO", CHAIN_METALS)])
            if found is None:
                log.warning("no MCX instrument file for %s: no bullion options", day)
            return found
        except Exception as exc:
            log.warning("MCX options unavailable: %s", type(exc).__name__)
            return None

    def attach_options(self, chains: BullionChains) -> None:
        self.chains = chains
        self.session.tick_bus.subscribe(chains.on_tick)

    def restore_options(self, chains: BullionChains, day: date, *, before_ms: int) -> int:
        """After a restart, as `restore`: the day's recorded option ticks, only a
        recording that runs up to the restart. A chain keeps each strike's last reading of a
        minute, so only those ticks are read, but the silences are judged on all of
        them. Returns the minutes rebuilt."""
        store = self.session.bullion_tick_store
        max_gap_ms = self.params().bullion.restore_max_gap_minutes * MINUTE_MS
        restored = 0
        for chain in chains.chains.values():
            keys = sorted(chain.series_keys)
            since = store.unbroken_since(keys, day_bounds_ms(day)[0], before_ms, max_gap_ms)
            if chain.series is None or since is None:
                continue
            # the future's first price too: a window not yet placed is placed by it
            first = store.first_tick(day, chain.series.underlying_key, since_ms=since)
            ticks = store.minute_ends(keys, since, before_ms)
            restored += chain.restore([first, *ticks] if first else ticks, before_ms=before_ms)
        if restored:
            log.info("bullion options: %d minutes restored from recorded ticks", restored)
        return restored

    def close_option_minutes(self, now_ms: int) -> None:
        """Close the chains' minutes, then queue the subscription changes of a re-centre or
        a roll. A futures key the tabs trade is never added or dropped here."""
        if self.chains is None:
            return
        changes = self.chains.close_through(now_ms)
        if self.settings.feed_provider == "replay":
            return  # a replay subscribed every strike of the series at start
        futs = self.keys
        queue = self.session.queue("bullion_options")
        for change in changes:
            add = [k for k in change.add if k not in futs]
            remove = [k for k in change.remove if k not in futs]
            if add or remove:
                queue(SubscriptionChange(change.index, add, remove))

    # -- spot gold and silver, the `spot_metals` connection (spec §14.2) ---------

    def _new_world(self) -> WorldTracker | None:
        """Named after where the prices come from: the spot connection, or in a replay
        its recording."""
        conn = self.session.spot_connection()
        source = conn.label if conn is not None else "recorded spot prices"
        tracker = WorldTracker(self.settings.ctrader_symbols, source)
        return tracker if tracker.symbols else None

    def _load_world(self) -> WorldTracker | None:
        """Live and set up: the tracker (the hub opens the stream, its token refreshed
        first if due). Replay with bullion: the tracker alone."""
        s = self.settings
        if s.feed_provider == "replay":
            return self._new_world() if self.session.replays_side_markets() else None
        return self._new_world() if self.session.spot_connection() is not None else None

    def attach_world(self, tracker: WorldTracker) -> None:
        """Wire the spot tracker onto the tick bus, and give each symbol a chart,
        named by the symbol (XAUUSD): its 1-minute closes are sent as `1m` bars."""
        self.world = tracker
        self._wire_world(tracker)

    def _wire_world(self, tracker: WorldTracker) -> None:
        s = self.session
        s.tick_bus.subscribe(tracker.on_tick)
        for name in tracker.symbols:
            key = tracker.key(name)
            if key is not None:
                s.chart.add(tracker.symbols[name], key, key, trend=self._trend, minute_frames=True)
        tracker.candles.on_close(s.chart.on_minute_close)

    # -- the world's gold and silver futures, `metal_futures` (spec §23.4) --------

    def tasks(self) -> list[Coroutine[Any, Any, None]]:
        """Live: the futures' contracts are looked for once the feed runs, so a connection
        that does not answer never holds up the start."""
        conn = self.session.futures_connection()
        source: object = conn
        if conn is None or not isinstance(source, FuturesSource):
            return []
        return [self.find_futures(conn)]

    async def find_futures(self, conn: Connection) -> None:
        """Ask which contract each metal trades most, again every `FUTURES_RETRY_S` until
        there is one, then stream them. A new day's session asks anew, which is the roll."""
        source: object = conn
        assert isinstance(source, FuturesSource)
        while self.futures is None:
            try:
                contracts = await source.front_contracts(self.settings.coinbase_codes)
            except Exception as exc:
                log.warning("%s futures not found: %s", conn.name, type(exc).__name__)
                contracts = {}
            if contracts:
                self.attach_futures(contracts, conn.label)
            else:
                await _pause(FUTURES_RETRY_S)
        await self.session.restart_role(METAL_FUTURES)

    def _load_recorded_futures(self) -> None:
        """A replay's: the contracts recorded that day; no network."""
        s = self.session
        if not s.replays_side_markets():
            return
        keys = s.bullion_tick_store.busiest_keys(s.recorded_day(), FUTURES_PREFIX)
        symbols = busiest_contracts(keys, self.settings.coinbase_codes)
        if symbols:
            self._wire_futures(WorldTracker.futures(symbols, "recorded futures prices"))

    def attach_futures(self, contracts: Mapping[str, FuturesContract], source: str) -> None:
        """The live contracts' tracker, after the start: their charts take the day's
        recorded ticks now, as the others did at the start."""
        tracker = WorldTracker.futures({n: c.symbol for n, c in contracts.items()}, source)
        for name, c in contracts.items():
            if c.prev_close is not None:
                tracker.set_prev_close(name, c.prev_close)
        self._wire_futures(tracker)
        s = self.session
        s.seed_chart(s.clock.today(), sorted(tracker.keys))
        log.info("world futures from %s: %s", source, ", ".join(tracker.symbols.values()))

    def _wire_futures(self, tracker: WorldTracker) -> None:
        self.futures = tracker
        self._wire_world(tracker)

    def _tracker_of(self, key: str) -> WorldTracker | None:
        """The spot or the futures tracker, whichever reads `key`."""
        return next(
            (t for t in (self.world, self.futures) if t is not None and key in t.keys), None
        )

    def on_bind(self, role: Role, conn: Connection) -> None:
        """The spot and futures connections' backfill hooks onto their trackers."""
        hooks: object = conn
        if role in (SPOT_METALS, METAL_FUTURES) and isinstance(hooks, SpotHistory):
            hooks.on_history = self._world_history
            hooks.on_gap = self._world_gap

    def before_restart(self, role: Role) -> None:
        """New spot credentials: a session started before the spot connection was set up
        gains the tracker now, on the live feed; the tracker's keys are wanted again."""
        hub = self.session.hub
        if role == METAL_FUTURES and self.futures is not None and hub is not None:
            hub.want("world_futures", METAL_FUTURES, sorted(self.futures.keys))
        if role != SPOT_METALS:
            return
        if self.world is None and self.session.spot_connection() is not None:
            tracker = self._new_world()
            if tracker is not None:
                self.attach_world(tracker)
        if self.world is not None and hub is not None:
            hub.want("world", SPOT_METALS, sorted(self.world.keys))

    def _world_history(self, key: str, candles: list[Candle], prev_close: float | None) -> None:
        """The first connect's backfill: closed minutes (only into an empty series, so a
        reconnect never adds them twice) and the previous close."""
        tracker = self._tracker_of(key)
        name = tracker.name_of_key(key) if tracker is not None else None
        if tracker is None or name is None:
            return
        if candles and not tracker.candles.closed(key):
            tracker.seed(name, candles)
        if prev_close is not None:
            tracker.set_prev_close(name, prev_close)

    def _world_gap(self, key: str, candles: list[Candle]) -> None:
        """A reconnect's minutes: put in the spot (or futures) minutes missed while
        that feed was down, log `gap_backfill` and tell the pages."""
        tracker = self._tracker_of(key)
        name = tracker.name_of_key(key) if tracker is not None else None
        if tracker is None or name is None:
            return
        got = tracker.fill(name, candles)
        detail = f"{tracker.kind}: {tracker.symbols[name]} minutes={len(got)}"
        self.session.feed_log.write(epoch_ms_now(), "gap_backfill", detail, source="bullion")
        log.info("gap backfill %s", detail)
        if got:
            self.session.announce_repair(tracker.kind)

    # -- the bias's evidence ----------------------------------------------------------

    def option_votes(self, market: str, minute_ts: int) -> list[IndicatorResult]:
        """A market's MCX options votes: GOLDM and SILVERM read their metal's chain.
        Nothing without the chains, or for a market with none."""
        chains = self.chains
        chain = chains.for_market(market) if chains is not None else None
        if chain is None:
            return []
        info = option_info(chain, minute_ts, self.mcx_clock.hours_text())
        votes = bullion_option_indicators(chain.history(minute_ts), self.params().bullion)
        return [replace(v, info=info) for v in votes]

    def macro_votes(self, minute_ts: int) -> list[IndicatorResult]:
        """The bullion bias's macro group: the dollar; nothing without the macro market."""
        macro = MacroMarket.of(self.session)
        if macro is None or macro.tracker is None:
            return []
        p = self.params().macro
        view = macro.view(minute_ts, p.max_age_seconds)
        return bullion_macro_indicators(view, p, macro.info(minute_ts))

    def world_votes(self, metal: str, minute_ts: int) -> list[IndicatorResult]:
        """The `world_metal` vote: XAUUSD for gold and its mini, XAGUSD for silver's; or
        their world futures when `bullion.world_price` says so. With futures chosen and none
        there the vote warms up, and never reads spot in their place."""
        name = family(metal).lower()
        p = self.params()
        future = p.bullion.world_price == "future"
        world = self.futures if future else self.world
        if world is None or name not in world.symbols:
            if not future:
                return []
            return world_bullion_indicators(None, f"{name} future", p.bullion, kind="World")
        series = world.series(
            name,
            upto_minute_ts=minute_ts,
            now_ms=self.session.clock.now_ms(),
            max_age_ms=p.macro.max_age_seconds * 1000,
        )
        info = world.info(name, upto_minute_ts=minute_ts)
        return world_bullion_indicators(
            series, world.symbols[name], p.bullion, info=info, kind=world.kind.capitalize()
        )

    # -- keys and ticks ---------------------------------------------------------------

    @property
    def keys(self) -> frozenset[str]:
        return self.tracker.keys if self.tracker is not None else frozenset()

    @property
    def option_keys(self) -> frozenset[str]:
        """The MCX options read and the futures they are written on."""
        return self.chains.keys if self.chains is not None else frozenset()

    @property
    def world_keys(self) -> frozenset[str]:
        return self.world.keys if self.world is not None else frozenset()

    @property
    def futures_keys(self) -> frozenset[str]:
        return self.futures.keys if self.futures is not None else frozenset()

    def starting_keys(self) -> list[tuple[str, Role, list[str]]]:
        """A replay takes every strike of each options series: its window moves on ticks
        alone, faster than subscription changes are applied."""
        opts = self.option_keys
        if self.settings.feed_provider == "replay" and self.chains is not None:
            opts = self.chains.series_keys
        out: list[tuple[str, Role, list[str]]] = [
            ("bullion", EXCHANGE_FEED, sorted(self.keys)),
            ("bullion_options", EXCHANGE_FEED, sorted(opts - self.keys)),
        ]
        # Live, the spot prices are the spot connection's (and the futures' are wanted once
        # found). A replay plays the `CT|` and `CB|` ticks recorded in `bullion_ticks` on its
        # one stream, so the world vote reads as it did.
        if self.settings.feed_provider == "upstox":
            out.append(("world", SPOT_METALS, sorted(self.world_keys)))
        elif self.settings.feed_provider == "replay":
            out.append(("world", EXCHANGE_FEED, sorted(self.world_keys)))
            out.append(("world_futures", EXCHANGE_FEED, sorted(self.futures_keys)))
        return out

    def side_key(self, key: str) -> bool:
        return key in self.keys

    def latency_market(self, key: str) -> str | None:
        """MCX bullion is timed as `mcx`, the spot metals as `spot`;
        the world's futures are not timed."""
        if key in self.keys:
            return "mcx"
        if key in self.world_keys:
            return "spot"
        return None

    def uses_side_ticks(self) -> bool:
        return any(t is not None for t in (self.tracker, self.world, self.futures))

    def universes(self, walked: set[str]) -> list[SyntheticUniverse]:
        """The metals with their minis, later months and options; their futures are this
        market's walk from here on (macro walks none of them)."""
        if self.tracker is None or self._synthetic is None:
            return []
        futs, opts = self._synthetic
        is_open = self.mcx_clock.in_session if self.session.enforce_hours else None
        out = bullion_synthetic.universes(self.tracker.contracts, futs, opts, is_open=is_open)
        walked.update(f.instrument_key for f in futs)
        return out

    def minute_builder(self, key: str) -> CandleBuilder | None:
        """A metal's 1-minute candles are the tracker's, a spot symbol's or a world
        future's its world tracker's."""
        if self.tracker is not None and self.tracker.metal_of(key) is not None:
            return self.tracker.candles
        world = self._tracker_of(key)
        return world.candles if world is not None else None

    # -- housekeeping -----------------------------------------------------------------

    def close_minutes(self, now_ms: int) -> None:
        if self.tracker is not None:
            self.tracker.candles.flush_stale(now_ms)
        for world in (self.world, self.futures):
            if world is not None:
                world.candles.flush_stale(now_ms)

    def timers(self, now_ms: int) -> None:
        """The options' minutes, then the desk's delayed evaluations (`bullion_eval_lag`)."""
        if self.chains is not None:
            self.close_option_minutes(now_ms)
        if self.desk is not None:
            for lag in self.desk.housekeeping(now_ms):
                self.session.latency.record("bullion_eval_lag", lag, at_ms=epoch_ms_now())

    def gap_builders(self, gap_market: str) -> list[GapBuilder]:
        b = self.tracker
        if gap_market != "mcx" or b is None:
            return []
        return [("bullion", b.candles, [b.near_key(m) for m in b.contracts], True)]

    async def on_subscription_change(self, owner: str, change: SubscriptionChange) -> str | None:
        return "recentre" if owner == "bullion_options" else None

    # -- liveness ---------------------------------------------------------------------

    def status(self) -> tuple[BullionState, int | None] | None:
        """MCX session state for the MCX tabs, and since when prices are stale (spec §22.2).
        Bullion signals and paper trades need it live (`live`). With hours not enforced
        (the synthetic feed, by default) MCX is open whenever its ticks are fresh, as the
        index feed's liveness never reads the hours. None without bullion."""
        b = self.tracker
        if b is None:
            return None
        if self.session.enforce_hours:
            market: MarketStatus = self.mcx_clock.status()
            if market == "holiday":
                return "holiday", None
            if market != "live":
                return "closed", None
        if self.gaps.fresh():
            return "live", None
        return "stale", self.gaps.since or self.gaps.last_tick_ts

    def live(self) -> bool:
        status = self.status()
        return status is not None and status[0] == "live"

    def track_gaps(self) -> None:
        """Log MCX outages to `feed_events`, and mark the desk's open trades."""
        if self.tracker is not None:
            self.gaps.track()

    def _new_watch(self) -> GapWatch:
        """MCX's outages, judged on the four contracts' ticks against MCX's hours."""
        return GapWatch(
            GapEvents(
                "bullion", start="bullion_gap_start", end="bullion_gap_end", late="bullion_gap"
            ),
            self.session.feed_log,
            now_ms=self.session.clock.now_ms,
            max_age_ms=lambda: self.settings.bullion_live_max_tick_age_ms,
            connected=self.session.connected,
            expecting=self._expecting_ticks,
            on_start=self._mark_gap,
            on_end=lambda start, end: self.session.gap_over("mcx", start, end),
        )

    def _expecting_ticks(self) -> bool:
        """Silence outside MCX's hours is no outage."""
        return not self.session.enforce_hours or self.mcx_clock.status() == "live"

    def _mark_gap(self) -> None:
        """The next fill of each open trade is `after_gap`."""
        if self.desk is not None:
            self.desk.book.mark_gap()

    def _note_tick(self, st: StampedTick) -> None:
        """Bullion's liveness: a tick of one of the four contracts, either month."""
        if self.tracker is not None and st.tick.key in self.tracker.keys:
            self.gaps.note_tick(st.tick.ts)

    def banner(self, started: bool) -> Banner | None:
        """Where bullion is the app's first market: MCX's session first, then a start that
        has not happened, then stale prices; before them all, a replay with no contracts."""
        if self.contracts_unknown:
            return Banner("no_instruments", "error")
        if self.session.enforce_hours:
            market = self.mcx_clock.status()
            if market != "live":
                return Banner("market_closed" if market == "closed" else market, "info")
        if not started:
            return Banner("feed_not_started", "error")
        status = self.status()
        if status is None or status[0] != "live":
            return Banner("feed_gap", "error", status[1] if status else None)
        return None

    def health_key(self) -> tuple[object, ...]:
        return (self.status(),)

    def health_part(self) -> dict[str, object]:
        st = self.status()
        if st is None:
            return {"bullion": None}
        said = {"status": st[0], "since_ms": st[1], "release_errors": list(self.release_errors)}
        return {"bullion": said}

    # -- paper trades -----------------------------------------------------------------

    def trading(self) -> MarketTrading:
        return MarketTrading(
            owns=CONTRACTS.__contains__,
            source=self._trade_source,
            not_loaded="bullion is not loaded",
            book=self.desk.book if self.desk is not None else None,
            clock=self.mcx_clock,
        )

    def _trade_source(self, contract: str) -> TradeSource:
        """A future's chart: `bullion_ticks`, under the metal's world spot."""
        symbol = self.settings.ctrader_symbols.get(family(contract).lower())
        if not symbol:
            return TradeSource("bullion_ticks", None)
        return TradeSource(
            "bullion_ticks", (symbol.upper(), spot_key(symbol.upper()), "bullion_ticks")
        )

    # -- the Live Feeds drawer --------------------------------------------------------------

    def instrument_names(self) -> dict[str, str]:
        insts: list[Instrument] = []
        if self.tracker is not None:
            for c in self.tracker.contracts.values():
                insts += [c.near] if c.next is None else [c.near, c.next]
        for chain in self.chains.chains.values() if self.chains else ():
            for p in chain.series.pairs if chain.series is not None else ():
                insts += [p.ce, p.pe]
        names = {i.instrument_key: i.trading_symbol for i in insts}
        world = self.world_keys | self.futures_keys  # CT|XAUUSD, CB|GOL-27JAN27
        names.update((key, key.partition("|")[2] or key) for key in world)
        return names

    def instrument_groups(self) -> dict[str, str]:
        return dict.fromkeys(self.keys | self.option_keys, GROUP_MCX)

    def group_names(self) -> list[str]:
        return [GROUP_MCX]
