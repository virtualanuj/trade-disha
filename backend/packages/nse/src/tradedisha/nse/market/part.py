"""NSE's market part: the index options pipeline in the session (spec §16 to §21).

The day's instruments and strikes, the option chains and their re-centring, the index
candles, the bias, the live and shadow signal engines, order flow, outcomes, the index
paper trades, backfill, GIFT Nifty, the next expiry's chain and index liveness. The app
cannot run without it where it is loaded: its load raises, and the start is taken back.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections import Counter
from collections.abc import Callable, Coroutine
from dataclasses import replace
from datetime import date, datetime, time
from typing import TYPE_CHECKING, Any

from tradedisha.core.clock import IST, MarketClock, epoch_ms_now, ist_to_ms, ms_to_ist
from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import EXCHANGE_FEED, Role
from tradedisha.core.connections.sources import LoginNeededError, OptionChainSource
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.engine.trading import (
    BookSpec,
    MarketTrading,
    Price,
    TradeBook,
    TradeRules,
    TradeSource,
)
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.feed.synthetic import SyntheticUniverse
from tradedisha.core.indicators import EvidenceInfo, IndicatorResult
from tradedisha.core.instruments.models import Instrument, ResolvedIndex
from tradedisha.core.market.candles import MINUTE_MS, Candle, CandleBuilder
from tradedisha.core.market.gap_watch import GapEvents, GapWatch
from tradedisha.core.market.quotes import price_ago
from tradedisha.core.modules import Banner, GapBuilder, MarketPart
from tradedisha.core.parameters.model import Trend
from tradedisha.core.store.ticks import TickTable
from tradedisha.macro.indicators.votes import index_macro_indicators
from tradedisha.macro.market.part import MacroMarket
from tradedisha.nse.config import NseSettings
from tradedisha.nse.engine.bias import BiasEngine
from tradedisha.nse.engine.outcomes import Outcome, OutcomeTracker
from tradedisha.nse.engine.signals import SignalEngine
from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.nse.indicators.gift import gift_gap
from tradedisha.nse.indicators.institutions import dii_activity, fii_activity
from tradedisha.nse.instruments.resolve import (
    INDEX_NAMES,
    INDEX_SPOT_NAMES,
    ResolutionError,
    index_requests,
    resolve_index,
)
from tradedisha.nse.instruments.synthetic_master import SPEC, build_synthetic_master
from tradedisha.nse.market.chain import ChainState, apply_baseline
from tradedisha.nse.market.chain_manager import ChainManager
from tradedisha.nse.market.flow import FlowReading, FlowTracker
from tradedisha.nse.market.gift import GiftNifty
from tradedisha.nse.market.institutions import USUAL_DAYS, Institutions
from tradedisha.nse.market.next_expiry import (
    NEXT_LABEL,
    NOT_STARTED,
    NextChainUnavailableError,
    NextExpiryChains,
)
from tradedisha.nse.market.option_chart import OptionCharts
from tradedisha.nse.market.past_chain import PastChains
from tradedisha.nse.market.pre_open import PreOpen, PreOpenReading
from tradedisha.nse.market.stats import (
    STRIP_QUOTES,
    VIX_KEY,
    FutDay,
    IndexStats,
    compute_stats,
    market_wide_keys,
    sector_quotes,
)
from tradedisha.nse.parameters import NiftyMacro, NseParams
from tradedisha.nse.store.gift import GiftStore
from tradedisha.nse.store.institutions import InstitutionStore

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session

log = logging.getLogger(__name__)

OPENING_OI_CHECK_S = 5.0  # between looks at whether the opening OI is to be read again
EXPIRY_MINUTES = 30  # options settle against the index's average over this long before its close
EXPIRY_FETCH_TRIES = 30  # at one every 20 s: ten minutes, inside the book's own wait


def _or_raise[T](got: T | BaseException) -> T:
    """One answer of several asked for together: itself, or the error it ended in."""
    if isinstance(got, BaseException):
        raise got
    return got


def _spot_key(master: list[Instrument], index: str) -> str:
    wanted = INDEX_SPOT_NAMES.get(index, index)
    for inst in master:
        if inst.instrument_type == "INDEX" and inst.name == wanted:
            return inst.instrument_key
    raise ResolutionError(f"spot instrument for {index} not in master")


class NseMarket(MarketPart):
    """NIFTY in a session: its prices, option chain, bias, signals, order flow, scorecard and
    paper trades. The pieces are None until `load()` has wired them."""

    name = "nse"
    owners = ("nse", "nse_next")
    table: TickTable | None = "ticks"

    @property
    def settings(self) -> NseSettings:
        return settings_as(self.session.settings, NseSettings)

    @property
    def clock(self) -> MarketClock:
        """NSE's hours: nse is the first market of every app it is in."""
        return self.session.clock

    def __init__(self, session: Session) -> None:
        self.session = session
        self.range_52w: dict[str, tuple[float, float]] = {}  # index -> (high, low) to yesterday
        # Liveness is judged on the index-side ticks alone, so MCX ticks (which run to
        # 23:30) never hide an NSE outage, and the other way round.
        self.gaps = GapWatch(
            GapEvents("nse", start="feed_gap_start", end="feed_gap_end", late="feed_gap"),
            session.feed_log,
            now_ms=self.clock.now_ms,
            max_age_ms=lambda: self.settings.feed_live_max_tick_age_ms,
            connected=session.connected,
            expecting=self.expecting_ticks,
            on_start=self._mark_gap,
            on_end=lambda start, end: session.gap_over("nse", start, end),
        )
        self.master: list[Instrument] = []
        self.resolved: dict[str, ResolvedIndex] = {}
        # a replay of a live day whose instrument file is gone: its contracts are made up (§6.3)
        self.contracts_unknown = False
        self.candle_listeners: list[Callable[[Candle], None]] = []
        self.flow_listeners: list[Callable[[FlowReading], None]] = []
        self._clear()

    def _clear(self) -> None:
        # NSE candles only inside the NSE session: no evening fillers. A new builder for each
        # start: one that failed has put its bias engine on the old one and seeded its day.
        self.candles = CandleBuilder(session=self._in_session)
        self.candles.on_close(self._on_candle_close)
        self.chains: ChainManager | None = None
        self.bias: BiasEngine | None = None
        self.signals: SignalEngine | None = None
        self.shadow_signals: SignalEngine | None = None  # the entry rule that is not live
        # the live rule on the readings above the entry ceiling alone (spec §7.4)
        self.ceiling_signals: SignalEngine | None = None
        self.flow: FlowTracker | None = None
        self.book: TradeBook | None = None  # the paper trades on the indices
        self.outcomes: OutcomeTracker | None = None
        self._expiry_tries: Counter[tuple[str, date]] = Counter()  # fetches of an expiry's minutes
        self.gift: GiftNifty | None = None  # GIFT Nifty's overnight move: live, or stored
        self.institutions: Institutions | None = None  # FII and DII figures: the same
        self.pre_open = PreOpen(self.clock)  # for the price cards alone
        self._oi_day: date | None = None  # the day whose opening OI was read since its open

    @classmethod
    def of(cls, session: Session) -> NseMarket | None:
        part = session.market(cls.name)
        return part if isinstance(part, NseMarket) else None

    def _in_session(self, _key: str, minute_ts: int) -> bool:
        """The NSE trading session, where market hours are enforced."""
        return not self.session.enforce_hours or self.clock.in_session(minute_ts)

    # -- start ------------------------------------------------------------------------

    async def load(self, today: date) -> None:
        """Resolve the day's instruments and wire the index pipeline onto the tick bus,
        then backfill. The instrument file and the spot quotes, the network work most
        likely to fail, come first, before anything is wired."""
        s = self.session
        day, master, spots = await self._load_instruments(today)
        self.master = master
        for index in self.settings.indices:
            self.resolved[index] = resolve_index(
                self.master,
                index,
                day,
                spots[index],
                strike_window=self.params().chain.strike_window,
            )
        self.chains = ChainManager(
            master=self.master,
            resolved=self.resolved,
            today=day,
            params=lambda: self.params().chain,
            conn=s.conn,
            events=s.events,
            on_subscription_change=s.queue("nse"),
        )
        s.tick_bus.subscribe(self.chains.on_tick)
        s.tick_bus.subscribe(self._apply_candles)  # after the chain (see there)
        for index, r in self.resolved.items():
            s.chart.add(index, r.spot.instrument_key, r.future.instrument_key, trend=self._trend)
        self.bias = BiasEngine(
            candles=self.candles,
            chains=self.chains.chains,
            resolved=self.resolved,
            params=self.params,
            conn=s.conn,
            on_bias=s.on_bias,
            macro=self.macro_votes,
            hours=self.clock.hours_text(),
        )
        # the live entry rule, the other one in shadow, and the live one above the entry
        # ceiling, all fed every bias
        self.signals = self._signal_engine(shadow=False)
        self.shadow_signals = self._signal_engine(shadow=True)
        self.ceiling_signals = self._signal_engine(shadow=True, above_ceiling=True)
        for engine in self._engines():
            s.bias_listeners.append(engine.on_bias)
        # After the chain, so a flow reading sees the quote that came with the same tick.
        self.flow = FlowTracker(
            params=self.params,
            resolved=self.resolved,
            chains=self.chains.chains,
            on_flow=self._on_flow,
        )
        s.tick_bus.subscribe(self.flow.on_tick)
        self._follow_pre_open()
        self.outcomes = OutcomeTracker(
            params=self.params,
            conn=s.conn,
            spot_keys={i: r.spot.instrument_key for i, r in self.resolved.items()},
            spot_before=self._spot_before,
            leg=self.signals.leg_of,
            on_outcome=self._on_outcome,
            intraday_ends=self._intraday_ends,
        )
        s.tick_bus.subscribe(self.outcomes.on_tick)
        self.book = s.trading.open_book(
            BookSpec(
                rules=self._trade_rules(),
                clock=self.clock,
                params=self.params,
                signals=self.signals,
                price=s.price,
                feed_live=self.live,
                enforce_hours=s.enforce_hours,
                last_recorded=self._last_recorded,
                hold=s.hold(self.name),
            )
        )
        s.tick_bus.subscribe(self.book.on_tick)
        s.bias_listeners.append(self.book.on_bias)
        await self._backfill()
        if self.settings.feed_provider in ("upstox", "replay"):
            self.gift = GiftNifty(GiftStore(s.conn), self.clock)
            self.institutions = Institutions(InstitutionStore(s.conn), self.clock)

    def _follow_pre_open(self) -> None:
        """The spot's and the future's pre-open, from its start when the app starts in it (the
        ticks recorded so far); a replay plays them itself."""
        for r in self.resolved.values():
            self.pre_open.follow(r.spot.instrument_key, spot=True)
            self.pre_open.follow(r.future.instrument_key, spot=False)
        now = self.clock.now_ms()
        times = self.pre_open.times(self.clock.today())
        if self.settings.feed_provider != "replay" and times and times[0] <= now < times[1]:
            for t in self.session.tick_store.read_day(self.clock.today(), self.pre_open.keys):
                self.pre_open.on_tick(t)
        self.session.tick_bus.subscribe(lambda st: self.pre_open.on_tick(st.tick))

    def undo(self) -> None:
        self._clear()
        self.__dict__.pop("next_expiry", None)  # its consumer went with the bus's truncate

    def stop(self) -> None:
        if self.outcomes is not None:
            self.outcomes.flush()

    def tasks(self) -> list[Coroutine[Any, Any, None]]:
        if self.settings.feed_provider == "upstox" and self.gift is not None:
            return [
                self._gift_poll(),
                self._institution_poll(),
                self._expiry_poll(),
                self._opening_oi_poll(),
            ]
        return []

    async def _load_instruments(
        self, today: date
    ) -> tuple[date, list[Instrument], dict[str, float]]:
        """The day to resolve for, the instrument master, and a spot price per index."""
        s = self.settings
        if s.feed_provider == "upstox":
            rest = self.session.rest()
            if rest is None:
                raise RuntimeError(
                    f"{s.exchange_feed} login required before the live feed can start"
                )
            master = await rest.instruments(today, index_requests(s.indices))
            spot_keys = {i: _spot_key(master, i) for i in s.indices}
            ltp = await rest.ltp(list(spot_keys.values()))
            return today, master, {i: ltp[k] for i, k in spot_keys.items()}
        if s.feed_provider == "replay":
            today = self.session.recorded_day()
            recorded = await self.session.recorded(today, index_requests(s.indices))
            if recorded is not None:  # a recorded live session: use that day's instruments
                return (
                    today,
                    recorded,
                    {i: self._recorded_spot(recorded, i, today) for i in s.indices},
                )
        master = build_synthetic_master(today)
        if s.feed_provider == "replay" and not self._recorded_made_up(master, today):
            self.contracts_unknown = True
            log.warning(
                "no instrument file for %s: its contracts are not known, so NIFTY has no option or"
                " future prices and no signals",
                today,
            )
        return today, master, {i: float(SPEC[i]["base"]) for i in s.indices}

    def _recorded_spot(self, master: list[Instrument], index: str, day: date) -> float:
        """The price a replay picks its first strikes by: the day's first, else (one that follows
        a day before its first tick, or a day without one) the last before it."""
        key, ticks = _spot_key(master, index), self.session.tick_store
        found = ticks.first_tick(day, key) or ticks.last_before(day, key)
        return found.ltp if found is not None else float(SPEC[index]["base"])

    def _recorded_made_up(self, master: list[Instrument], day: date) -> bool:
        """The day was recorded from the synthetic feed: contracts of its master ticked."""
        made_up = {i.instrument_key for i in master if i.segment == "NSE_FO"}
        return not made_up.isdisjoint(self.session.tick_store.busiest_keys(day, "NSE_FO|"))

    async def _backfill(self) -> None:
        """The live feed only: today's candles and opening OI, so a late start is not a
        blind one.

        Every part may fail on its own; whatever is missing is logged and the app carries
        on, warming up from live data as it did before backfill existed.
        """
        rest = self.session.rest()
        if rest is None or self.chains is None:
            return
        store = self.session.candle_store
        now = self.clock.now_ms()
        this_minute = now - now % MINUTE_MS
        open_ms, _ = self.clock.session_bounds()
        late = now > open_ms + MINUTE_MS
        today = self.clock.today()
        self._oi_day = today if self._opening_oi_due() else None
        notes: list[str] = []

        async def candles_of(key: str) -> tuple[list[Candle], bool]:
            """A key's candles of the session, and whether the fetch failed (then the stored)."""
            try:
                got = await rest.intraday(key, before_ms=this_minute)
                candles = [c for c in got if c.minute_ts >= open_ms]
                store.write_many(candles)
            except Exception as exc:
                log.warning("candle backfill failed for %s: %s", key, type(exc).__name__)
                return store.read(key, open_ms, this_minute), True
            return candles, False

        for index, r in self.resolved.items():
            counts: list[str] = []
            keys = (r.spot.instrument_key, r.future.instrument_key)
            # the four are asked for together and taken in the order they were before
            of_spot, of_future, snaps, year = await asyncio.gather(
                candles_of(keys[0]),
                candles_of(keys[1]),
                rest.snapshot(r.spot.instrument_key, r.options_expiry),
                rest.year_range(r.spot.instrument_key, today),
                return_exceptions=True,
            )
            for key, got in zip(keys, (of_spot, of_future), strict=True):
                candles, failed = _or_raise(got)
                if failed:
                    counts.append("failed")
                self.candles.seed(key, candles)
                counts.append(str(len(candles)))
            if self.bias is not None:
                self.bias.warm(index)
            chain = self.chains.chains[index]
            if late:
                chain.oi_baseline = "partial"  # until the snapshot says otherwise
            try:
                legs = apply_baseline(chain, _or_raise(snaps))
                counts.append(f"baseline={legs}/{len(chain.keys())}")
            except Exception as exc:
                log.warning("OI baseline failed for %s: %s", index, type(exc).__name__)
                counts.append("baseline=failed")
                self._oi_day = None  # the poll asks again
            try:
                found = _or_raise(year)
                if found is not None:
                    self.range_52w[index] = found
                counts.append("52w=ok" if found else "52w=empty")
            except Exception as exc:
                log.warning("52-week range failed for %s: %s", index, type(exc).__name__)
                counts.append("52w=failed")
            notes.append(f"{index} candles={'/'.join(counts[:-2])} {counts[-2]} {counts[-1]}")
        self.session.feed_log.write(epoch_ms_now(), "backfill", "; ".join(notes), source="nse")
        log.info("backfill: %s", "; ".join(notes))

    # -- the opening OI (spec §5.3) ----------------------------------------------------

    def _opening_oi_due(self) -> bool:
        """The market has opened today, and the opening OI has not been read since."""
        today = self.clock.today()
        if self._oi_day == today or not self.clock.is_trading_day(today):
            return False
        return self.clock.now_ms() >= self.clock.session_bounds(today)[0]

    async def _opening_oi_poll(self) -> None:
        """Live: read the opening OI again once the market opens, retrying until it comes. Until
        shortly before the open the broker's "previous" OI is still the close before last, so
        what a start that morning read is a session old."""
        while True:
            await asyncio.sleep(OPENING_OI_CHECK_S)
            rest = self.session.rest()
            if rest is None or not self._opening_oi_due():
                continue
            # before the reads: strikes that enter meanwhile and miss theirs make it due again
            self._oi_day = self.clock.today()
            try:
                await self._renew_opening_oi(rest)
            except Exception as exc:
                self._oi_day = None
                log.warning("opening OI failed: %s", type(exc).__name__)

    async def _renew_opening_oi(self, rest: OptionChainSource) -> None:
        """Every chain's opening OI afresh, a next expiry's being watched with them."""
        nexts: NextExpiryChains | None = self.__dict__.get("next_expiry")
        managers = [self.chains, *(nexts.chains.values() if nexts is not None else ())]
        for mgr in managers:
            for index, chain in (mgr.chains if mgr is not None else {}).items():
                spot = self.resolved[index].spot.instrument_key
                legs = apply_baseline(chain, await rest.snapshot(spot, chain.expiry))
                log.info("opening OI of %s %s: %d legs", index, chain.expiry, legs)

    # -- the tick path ----------------------------------------------------------------

    def note_tick(self, st: StampedTick) -> None:
        """Index liveness on every index-side tick, and a silence the half-second timer
        did not catch (fast replay, a stalled loop)."""
        self.gaps.note_tick(st.tick.ts)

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
        self.session.candle_store.write(c)
        for fn in self.candle_listeners:
            fn(c)
        self.session.chart.on_minute_close(c)

    def unrecorded(self, key: str) -> bool:
        """A next expiry's option key: for the page alone; never one before the
        first watch."""
        nexts: NextExpiryChains | None = self.__dict__.get("next_expiry")
        return nexts is not None and nexts.owns(key)

    def starting_keys(self) -> list[tuple[str, Role, list[str]]]:
        keys = [k for r in self.resolved.values() for k in r.all_keys]
        keys += market_wide_keys(self.settings)  # India VIX and the sector indices
        return [("nse", EXCHANGE_FEED, keys)]

    def universes(self, walked: set[str]) -> list[SyntheticUniverse]:
        out = [SyntheticUniverse.from_master(self.master, r) for r in self.resolved.values()]
        for u in out:
            walked.add(u.fut_key)
        return out

    def chart_session(self, key: str, ts: int) -> bool | None:
        """NSE keys keep NSE hours on the chart too."""
        return self._in_session(key, ts)

    def minute_builder(self, key: str) -> CandleBuilder | None:
        return self.candles if key in self._candle_keys() else None

    # -- engines ----------------------------------------------------------------------

    def params(self) -> NseParams:
        """NIFTY's parameters in force now: its section of the set."""
        return self.session.params().section(NseParams)

    def _trend(self) -> Trend:
        return self.params().trend

    def _engines(self) -> list[SignalEngine]:
        """The signal engines there are: the live rule's, the shadow rule's and the one that
        keeps what the entry ceiling holds back."""
        engines = (self.signals, self.shadow_signals, self.ceiling_signals)
        return [e for e in engines if e is not None]

    def _trade_rules(self) -> TradeRules[NseParams]:
        """The paper trades' rules, which also end the signals' day (spec §28.1)."""
        return index_rules(
            closes=self.settings.derivatives_close,
            expiry_closes=self.settings.market_close,
            expiry_price=self.expiry_price,
        )

    def _intraday_ends(self, s: Signal) -> int:
        """When the intraday day of a signal's option ended, or ends, on the day it fired."""
        day = ms_to_ist(s.ts_fired).date()
        return self._trade_rules().intraday_ends(self.params(), self.clock, s.expiry, day)

    def _signal_engine(self, *, shadow: bool, above_ceiling: bool = False) -> SignalEngine:
        """An index signal engine; with `shadow`, the entry rule that is not live, or with
        `above_ceiling` the live one above the entry ceiling (their signals are scored, never
        offered)."""
        assert self.chains is not None
        s = self.session
        return SignalEngine(
            rules=self._trade_rules(),
            clock=self.clock,
            params=self.params,
            resolved=self.resolved,
            chains=self.chains.chains,
            conn=s.conn,
            feed_live=self.live,
            max_late_ms=self.settings.feed_live_max_tick_age_ms,
            enforce_hours=s.enforce_hours,
            market_open=self.settings.market_open,
            market_close=self.settings.market_close,
            risk_free_rate=self.settings.risk_free_rate,
            on_signal=self.on_signal,
            shadow=shadow,
            above_ceiling=above_ceiling,
            config_version=s.config_version,
            spot_candles=self.spot_candles,
        )

    def on_signal(self, sig: Signal) -> None:
        if self.outcomes is not None:
            self.outcomes.on_signal(sig)
        self.session.on_signal(sig)

    def spot_candles(self, index: str) -> list[Candle]:
        """An index's closed 1-minute spot candles, for its ATR-sized levels."""
        r = self.resolved.get(index)
        return self.candles.closed(r.spot.instrument_key) if r is not None else []

    def _on_flow(self, reading: FlowReading) -> None:
        for engine in self._engines():
            engine.on_flow(reading.index, reading.ts, reading.score)
        for fn in self.flow_listeners:
            fn(reading)

    def _on_outcome(self, o: Outcome) -> None:
        """A result or a closed horizon: send the signal out again so screens show it."""
        if o.result == "open" or self.signals is None:
            return  # the signal itself is announced just after its outcome starts
        sig = self.signals.store.get(o.signal_id)
        if sig is not None:
            self.session.on_signal(sig)

    def _spot_before(self, index: str, before_ms: int) -> float | None:
        """Spot at the close of the last whole minute that ended by `before_ms`."""
        r = self.resolved.get(index)
        if r is None:
            return None
        for c in reversed(self.candles.closed(r.spot.instrument_key)):
            if c.minute_ts + MINUTE_MS <= before_ms:
                return c.close
        return None

    def _last_recorded(self, key: str, before_ms: int) -> Price | None:
        t = self.session.tick_store.last_tick_before(key, before_ms)
        return None if t is None else Price.of(t)

    # -- what expiring options settle at (spec §28.7) ---------------------------------

    def _expiry_minutes(self, index: str, day: date) -> list[Candle]:
        """The index's recorded minutes in the half hour before its close on `day`."""
        r = self.resolved.get(index)
        if r is None:
            return []
        _, close = self.clock.session_bounds(day)
        return self.session.candle_store.read(
            r.spot.instrument_key, close - EXPIRY_MINUTES * MINUTE_MS, close
        )

    def expiry_price(self, index: str, day: date) -> float | None:
        """What options expiring on `day` settle against: the mean of the index's 1-minute closes
        in its last half hour. None while minutes are missing that may still be fetched, or when
        there are none."""
        minutes = self._expiry_minutes(index, day)
        more_may_come = (
            self.session.rest() is not None
            and self._expiry_tries[(index, day)] < EXPIRY_FETCH_TRIES
        )
        seen = sum(not c.synthetic for c in minutes)  # not carried forward over an outage
        if not minutes or (seen < EXPIRY_MINUTES and more_may_come):
            return None
        return round(sum(c.close for c in minutes) / len(minutes), 2)

    async def fetch_expiry(self, index: str, day: date) -> None:
        """Fill in the index's minutes of a past or finished expiry day from the broker's
        history; what it has then is all there will be."""
        rest = self.session.rest()
        r = self.resolved.get(index)
        if rest is None or r is None or self._expiry_tries[(index, day)] >= EXPIRY_FETCH_TRIES:
            return
        self._expiry_tries[(index, day)] += 1
        key = r.spot.instrument_key
        open_ms, close = self.clock.session_bounds(day)
        if day == self.clock.today():
            got = await rest.intraday(key, before_ms=close)
        else:
            got = await rest.day(key, day)
        self.session.candle_store.write_many([c for c in got if open_ms <= c.minute_ts < close])
        if got:
            self._expiry_tries[(index, day)] = EXPIRY_FETCH_TRIES

    async def _expiry_poll(self) -> None:
        """Live: fetch the missing minutes a held option waits for to be settled."""
        while True:
            await asyncio.sleep(20)
            for index, day in self.book.expired() if self.book is not None else []:
                try:
                    await self.fetch_expiry(index, day)
                except Exception as exc:
                    log.warning("expiry minutes failed for %s: %s", index, type(exc).__name__)

    # -- the macro group (spec §15.1, §15.2) --------------------------------------------

    def macro_votes(self, index: str, minute_ts: int) -> list[IndicatorResult]:
        """The index bias's macro group: the other markets when the macro market is loaded,
        and for NIFTY the GIFT Nifty gap and what FIIs and DIIs did the day before, when
        their services are (live or replay)."""
        p = self.params().macro
        out: list[IndicatorResult] = []
        macro = MacroMarket.of(self.session)
        if macro is not None and macro.tracker is not None:
            view = macro.view(minute_ts, p.max_age_seconds)
            out = index_macro_indicators(view, p, macro.info(minute_ts))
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
        if index == "NIFTY" and self.institutions is not None:
            out += self._institution_votes(self.institutions, ms_to_ist(minute_ts).date(), p)
        return out

    def _institution_votes(
        self, institutions: Institutions, day: date, p: NiftyMacro
    ) -> list[IndicatorResult]:
        """The FII and the DII vote of a day, each with where its figures come from."""
        snap = institutions.snapshot(day)
        open_ms, close_ms = self.clock.session_bounds(snap.day)

        def info(source: str, *, there: bool) -> EvidenceInfo:
            return EvidenceInfo(
                source,
                "Published each evening, read on the next trading day",
                open_ms if there else None,
                close_ms - MINUTE_MS if there else None,
            )

        fii = info(
            "NSE's FII figures (from Upstox): all index futures, not NIFTY's alone, are scored;"
            " shares are shown only",
            there=snap.fii_futures is not None,
        )
        dii = info(
            "NSE's DII figures (from Upstox): shares, against their average over the"
            f" {USUAL_DAYS} trading days before",
            there=snap.dii_cash is not None,
        )
        return [replace(fii_activity(snap, p), info=fii), replace(dii_activity(snap, p), info=dii)]

    async def _institution_poll(self) -> None:
        """Live: fetch the day before's FII and DII figures, retrying until they come."""
        while True:
            await asyncio.sleep(5)
            institutions = self.institutions
            rest = self.session.rest()
            if institutions is None or rest is None or not institutions.due(self.clock.now_ms()):
                continue
            try:
                await institutions.fetch(rest)
            except Exception as exc:
                log.warning("FII and DII fetch failed: %s", type(exc).__name__)

    async def _gift_poll(self) -> None:
        """Live: fetch GIFT Nifty's overnight move once NSE is open, retrying until it comes;
        and in the pre-open its move so far, for the price cards."""
        while True:
            await asyncio.sleep(5)
            gift = self.gift
            rest = self.session.rest()
            now = self.clock.now_ms()
            if gift is None or rest is None or not (gift.due(now) or gift.peek_due(now)):
                continue
            try:
                await (gift.fetch(rest) if gift.due(now) else gift.peek(rest))
            except Exception as exc:
                log.warning("GIFT Nifty fetch failed: %s", type(exc).__name__)

    # -- housekeeping -----------------------------------------------------------------

    def close_minutes(self, now_ms: int) -> None:
        self.candles.flush_stale(now_ms)

    def timers(self, now_ms: int) -> None:
        for engine in self._engines():
            engine.tick(now_ms)
        if self.book is not None:
            self.book.tick(now_ms)
        if self.outcomes is not None:
            self.outcomes.tick(now_ms)

    def gap_builders(self, gap_market: str) -> list[GapBuilder]:
        if gap_market != "nse":
            return []
        return [("nse", self.candles, sorted(self._candle_keys()), True)]

    def after_repair(self, gap_market: str, start_ms: int) -> None:
        """The repaired minutes redraw the index lines."""
        if gap_market == "nse" and self.bias is not None:
            for index in self.resolved:
                self.bias.redraw(index, start_ms - start_ms % MINUTE_MS)

    async def on_subscription_change(self, owner: str, change: SubscriptionChange) -> str | None:
        """A re-centre's new strikes, or the next expiry's chain, need an opening OI."""
        if owner not in ("nse", "nse_next"):
            return None
        if change.add:
            await self._baseline_new_strikes(change)
        return "next_chain" if change.index.endswith(NEXT_LABEL) else "recentre"

    async def _baseline_new_strikes(self, change: SubscriptionChange) -> None:
        """Strikes that entered the window on a re-centre need an opening OI too; so do the
        next expiry's chain when it opens and its own re-centres. One that cannot be read now,
        the login gone included, is the poll's to read (`_opening_oi_poll`)."""
        if self.session.exchange() is None or self.chains is None:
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
            rest = self.session.rest()
            if rest is None:
                raise LoginNeededError
            snaps = await rest.snapshot(r.spot.instrument_key, r.options_expiry)
            apply_baseline(chain, snaps, only=set(change.add))
        except Exception as exc:
            chain.oi_baseline = "partial"
            self._oi_day = None
            log.warning("OI baseline for new strikes failed: %s", type(exc).__name__)

    # -- liveness ---------------------------------------------------------------------

    @property
    def last_index_tick_ts(self) -> int | None:
        """The latest index-side tick's time."""
        return self.gaps.last_tick_ts

    @property
    def gap_since(self) -> int | None:
        """The start of the feed outage in progress, if any."""
        return self.gaps.since

    @property
    def last_gap(self) -> tuple[int, int] | None:
        """(start, end) of the last outage that ended."""
        return self.gaps.last_gap

    def live(self) -> bool:
        """The index feed is delivering: connected, and an NSE tick arrived recently."""
        return self.gaps.fresh()

    def expecting_ticks(self) -> bool:
        """Silence outside market hours is not an outage."""
        return not self.session.enforce_hours or self.clock.status() == "live"

    def track_gaps(self) -> None:
        """Record when the feed goes quiet during the session, and for how long."""
        self.gaps.track()

    def _mark_gap(self) -> None:
        """The next fill of each open trade is `after_gap`."""
        if self.book is not None:
            self.book.mark_gap()

    def banner(self, started: bool) -> Banner | None:
        """The session's state; a replay whose contracts are not known says so before the
        market's hours, and after what stops the prices themselves."""
        state = self._session_banner(started)
        if self.contracts_unknown and (state is None or state.level == "info"):
            return Banner("no_instruments", "error")
        return state

    def _session_banner(self, started: bool) -> Banner | None:
        """The NSE session's state first, then a start that has not happened, then a gap."""
        if self.session.enforce_hours:
            market = self.clock.status()
            if market != "live":
                return Banner("market_closed" if market == "closed" else market, "info")
        if not started:
            return Banner("feed_not_started", "error")
        if not self.live():
            return Banner("feed_gap", "error", self.gap_since or self.last_index_tick_ts)
        return None

    def health_key(self) -> tuple[object, ...]:
        return (self.live(), self.gap_since)

    # -- paper trades -----------------------------------------------------------------

    def trading(self) -> MarketTrading:
        return MarketTrading(
            owns=INDEX_NAMES.__contains__,
            source=self._trade_source,
            not_loaded="the feed has not started yet",
            book=self.book,
            clock=self.clock,
        )

    def _trade_source(self, index: str) -> TradeSource:
        """An option's chart: `ticks`, under its index spot."""
        r = self.resolved.get(index)
        if r is None:
            return TradeSource("ticks", None)
        return TradeSource("ticks", (f"{index} spot", r.spot.instrument_key, "ticks"))

    # -- the next expiry's chain --------------------------------------------------

    @functools.cached_property
    def next_expiry(self) -> NextExpiryChains:
        """The next expiry's chains, made on the first watch (the feed has started by
        then) and fed from the tick bus from then on."""
        chains = NextExpiryChains(
            master=self.master,
            # the day the current chain was resolved on: a session runs past midnight until
            # the next login, and the next chain is the one after the current chain's expiry
            today=self.session.started_day or self.clock.today(),
            params=lambda: self.params().chain,
            queue=self.session.queue("nse_next"),
        )
        self.session.tick_bus.subscribe(chains.on_tick)
        return chains

    def _next_unavailable(self, index: str) -> str | None:
        """Why the next expiry's chain cannot be shown now; None: it can."""
        if self.settings.feed_provider == "replay":
            return "Live feed only"  # a replay plays what was recorded; it cannot subscribe
        if not self.session.started or self.chains is None:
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

    # -- the expiry week's charts (spec §17.4) --------------------------------------------

    @functools.cached_property
    def option_charts(self) -> OptionCharts:
        """The middle strikes' charts over an expiry week. What is stored shows before the feed
        starts too."""
        return OptionCharts(
            conn=self.session.conn,
            clock=self.clock,
            closes=self.settings.derivatives_close,
            rest=self.session.rest,
            master=lambda: self.master,
            spot=self._chain_spot,
            index_key=self._index_key,
            live_feed=self.settings.feed_provider == "upstox",
        )

    # -- the past expiries' closing chains (spec §17.5) -------------------------------------

    @functools.cached_property
    def past_chains(self) -> PastChains:
        """The closing chains of the expiries before the current one."""
        return PastChains(
            conn=self.session.conn,
            clock=self.clock,
            rest=self.session.rest,
            master=lambda: self.master,
            current=self._current_expiry,
            index_key=self._index_key,
            strike_window=lambda: self.params().chain.strike_window,
            live_feed=self.settings.feed_provider == "upstox",
        )

    def _current_expiry(self, index: str) -> date | None:
        r = self.resolved.get(index)
        return None if r is None else r.options_expiry

    def _index_key(self, index: str) -> str | None:
        try:
            return _spot_key(self.master, index)
        except ResolutionError:  # before the start there are no instruments yet
            return None

    def _chain_spot(self, index: str) -> float | None:
        """The index's price as its chain has it: the last tick's, or at first the start's."""
        chain = self.chains.chains.get(index) if self.chains is not None else None
        if chain is None:
            return None
        return chain.spot if chain.spot is not None else chain.atm

    # -- the index's day (spec §18.3) ---------------------------------------------------

    def index_stats(self, index: str) -> IndexStats:
        """Day statistics for the details view."""
        r = self.resolved[index]
        p = self.session.prices
        spot_key, fut_key = r.spot.instrument_key, r.future.instrument_key
        day_start = ist_to_ms(datetime.combine(self.clock.today(), time(0, 0), tzinfo=IST))
        now = self.clock.now_ms()
        fut = FutDay(
            ltp=p.ltp.get(fut_key),
            prev_close=p.close_prev.get(fut_key),
            candles=tuple(self._today_candles(fut_key, day_start)),
            ago_5m=price_ago(self.candles.closed(fut_key), now),
        )
        stats = compute_stats(
            index,
            spot=p.ltp.get(spot_key),
            fut=fut,
            spot_ago_5m=price_ago(self.candles.closed(spot_key), now),
            prev_close=p.close_prev.get(spot_key),
            candles=self._today_candles(spot_key, day_start),
            range_52w=self.range_52w.get(index),
            vix=p.ltp.get(VIX_KEY),
            vix_prev_close=p.close_prev.get(VIX_KEY),
            updated_ts=p.ts.get(spot_key),
            sectors=sector_quotes(self.settings.sector_indices.get(index, []), p.ltp, p.close_prev),
        )
        spot_pre, fut_pre = (self._pre_open(k, now, day_start) for k in (spot_key, fut_key))
        gift = self.gift.move_pct(now) if spot_pre is not None and self.gift is not None else None
        return replace(
            stats,
            spot_pre_open=spot_pre,
            fut_pre_open=fut_pre,
            gift_pct=round(gift, 2) if gift is not None else None,
        )

    def _pre_open(self, key: str, now: int, day_start: int) -> PreOpenReading | None:
        """What a price card says of the pre-open (spec §18.7); nothing while the feed is
        silent. The day's open is the opening minute's, not a later one's after a gap."""
        if not self.live():
            return None
        open_ms, _ = self.clock.session_bounds()
        candles = self._today_candles(key, day_start) if now >= open_ms else []
        return self.pre_open.reading(
            key,
            now,
            prev_close=self.session.prices.close_prev.get(key),
            day_open=next((c.open for c in candles if c.minute_ts == open_ms), None),
        )

    def _today_candles(self, key: str, day_start: int) -> list[Candle]:
        """A key's candles from `day_start` on, the forming one last."""
        day = [c for c in self.candles.closed(key) if c.minute_ts >= day_start]
        forming = self.candles.current(key)
        if forming is not None and forming.minute_ts >= day_start:
            day.append(forming)
        return day

    # -- the Live Feeds drawer --------------------------------------------------------------

    def instrument_names(self) -> dict[str, str]:
        names = {i.instrument_key: i.trading_symbol for i in self.master}
        for r in self.resolved.values():
            insts = [r.spot, r.future, *(i for p in r.strikes for i in (p.ce, p.pe))]
            names.update((i.instrument_key, i.trading_symbol) for i in insts)
        names.update((key, label) for label, key in STRIP_QUOTES)
        return names

    def instrument_groups(self) -> dict[str, str]:
        """Each index's spot, future and current option-chain keys under the index."""
        out: dict[str, str] = {}
        chains = self.chains.chains if self.chains is not None else {}
        for index, r in self.resolved.items():
            out[r.spot.instrument_key] = index
            out[r.future.instrument_key] = index
            chain = chains.get(index)
            for key in chain.key_set if chain is not None else ():
                out[key] = index
        return out

    def group_names(self) -> list[str]:
        return list(self.resolved)
