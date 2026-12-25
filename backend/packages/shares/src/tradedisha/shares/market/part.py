"""The shares market's part (spec §32): the list of shares, their prices and candles.

The list is every F&O stock and the shares the trader added; all of it is streamed and
recorded for as long as the app runs. Alone in an app, shares give it its clock and banner;
beside other markets every step here fails soft, so those always start.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Literal

from tradedisha.core.clock import MarketClock, epoch_ms_now, ms_to_ist
from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import EXCHANGE_FEED, Role
from tradedisha.core.engine.share_book import (
    BuyIn,
    CompanyEvent,
    ShareBook,
    ShareBookSpec,
    ShareQuote,
    ShareTerms,
)
from tradedisha.core.engine.share_sessions import Phase, SessionRules, ShareDay
from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.feed.synthetic import SyntheticUniverse
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.core.market.days import NSE
from tradedisha.core.modules import Banner, MarketPart
from tradedisha.core.store.ticks import SHARE_PREFIX, TickTable
from tradedisha.shares.config import SharesSettings
from tradedisha.shares.instruments import synthetic_master
from tradedisha.shares.instruments.universe import Universe, requests
from tradedisha.shares.market.tracker import ShareTracker, merge_minutes
from tradedisha.shares.parameters import SharesParams
from tradedisha.shares.store.picks import Pick, PickStore

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session

log = logging.getLogger(__name__)

SharesState = Literal["live", "stale", "closed", "holiday"]
GROUP_SHARES = "Shares"  # the Data drawer's group
OWNER = "shares"  # the hub's name for the list's keys
LATENCY = "shares"  # the market the shares' ticks are timed under
QUOTE_EVERY_S = 60.0  # an F&O stock's circuit limits can move during the day
EVENTS_CHECK_S = 60.0  # a share in doubt, or not answered for, is asked about this often
EVENTS_EVERY_MS = 3_600_000  # and every share held this often
AUCTIONS_EVERY_MS = 900_000  # the auction day's prices, until the broker has them
FETCH_AGAIN_MS = 60_000  # a share's minutes are asked for at most this often
DAYS_SHOWN = 365  # of daily candles
# The exchange feed takes 1,500 instruments on one login, which NIFTY and the metals share.
MOST_LISTED = 1_200
# Settled trade by trade: every purchase is delivered, and sold only once it has settled.
TRADE_TO_TRADE = frozenset({"BE", "BZ", "SZ", "ST"})


class ShareListError(ValueError):
    """Why a share cannot be added to the list, or taken off it."""


@dataclass(eq=False)
class Watch:
    """One page showing one share: woken when the share moves."""

    key: str
    moved: asyncio.Event = field(default_factory=asyncio.Event)
    _stale: bool = True

    def mark_stale(self) -> None:
        """Its earlier minutes have changed or are missing: ask for them again."""
        self._stale = True
        self.moved.set()

    def take_stale(self) -> bool:
        was, self._stale = self._stale, False
        return was


class SharesMarket(MarketPart):
    """The shares in a session. `tracker` and `universe` are None until `load()`, and stay
    so, with a `reason`, where shares are not loaded."""

    name = "shares"
    owners = (OWNER,)
    table: TickTable | None = "share_ticks"

    @property
    def settings(self) -> SharesSettings:
        return settings_as(self.session.settings, SharesSettings)

    def params(self) -> SharesParams:
        return self.session.params().section(SharesParams)

    def __init__(self, session: Session) -> None:
        self.session = session
        # the app's first market gives it its clock, banner and status
        self.first = bool(session.modules) and session.modules[0].name == self.name
        self.clock = session.clock if self.first else self._own_clock()
        # its sessions, the auctions included (spec §8.16)
        self.day = ShareDay(
            self.clock,
            lambda: SessionRules(**self.params().sessions.model_dump()),
            enforced=session.enforce_hours,
        )
        self.picks = PickStore(session.conn)
        self.list_listeners: list[Callable[[], None]] = []  # a share was added or removed
        self._clear()

    def _own_clock(self) -> MarketClock:
        """The shares' hours on the session's time source, so a replay drives both."""
        s = self.settings
        return self.session.clock.with_hours(
            market_open=s.shares_open,
            market_close=s.shares_close,
            pre_open_start=s.shares_pre_open,
            calendar=self.session.market_days.source(NSE, s.shares_holidays_file),
        )

    def _clear(self) -> None:
        self.universe: Universe | None = None
        self.tracker: ShareTracker | None = None
        self.book: ShareBook | None = None  # the paper orders and holdings
        # each share's intraday margin, % of an order's value; None: not read yet
        self.margins: dict[str, float] | None = None
        # the trader's part of each share the broker lends on, the same way (spec §8.15)
        self.funded: dict[str, float] | None = None
        # the list: those added by hand, those held, then the F&O stocks
        self.keys: list[str] = []
        self.reason: str | None = "shares have not started yet"
        self.last_tick_ts: int | None = None
        self.gap_since: int | None = None
        self._was_live = False
        self._watches: dict[str, set[Watch]] = {}
        self._fetched: dict[str, list[Candle]] = {}  # the broker's minutes of today, by key
        self._fetched_at: dict[str, int] = {}
        self._days: dict[str, list[Candle]] = {}
        self._closed: list[Candle] = []  # closed minutes not yet written
        self._ask_quotes = asyncio.Event()
        self._events_at: int | None = None  # when every share held was last asked about
        self._unanswered: list[str] = []  # the symbols whose company events were not read
        self._auctions_at: int | None = None  # when an auction's prices were last asked for

    @classmethod
    def of(cls, session: Session) -> SharesMarket | None:
        part = session.market(cls.name)
        return part if isinstance(part, SharesMarket) else None

    def _in_session(self, _key: str, minute_ts: int) -> bool:
        return not self.session.enforce_hours or self.clock.in_session(minute_ts)

    # -- start ------------------------------------------------------------------------

    def plays(self) -> bool:
        """A replay plays the shares: with `replay_shares`, or where they are the app's
        first market, as their day is then the one played."""
        return self.first or self.settings.replay_shares

    async def load(self, today: date) -> None:
        try:
            instruments = await self._instruments(today)
        except Exception as exc:
            if self.first:
                raise
            log.warning("shares not loaded: %s", type(exc).__name__)
            self.reason = "the list of shares could not be read"
            return
        if instruments is None:
            return
        universe = Universe.build(instruments)
        await self._read_margins(universe, today)
        self._wire(universe, today)

    async def _instruments(self, today: date) -> list[Instrument] | None:
        """The day's shares and stock futures; None, with the reason, where this feed has no
        shares."""
        s = self.settings
        if s.feed_provider == "upstox":
            rest = self.session.rest()
            if rest is None:
                raise RuntimeError(f"{s.exchange_feed} login required before shares can start")
            return await rest.instruments(today, requests())
        if s.feed_provider == "replay":
            if not self.plays():
                self.reason = "shares are not played in this replay"
                return None
            day = self.session.recorded_day()
            recorded = await self.session.recorded(day, requests())
            if recorded:  # a recorded live session: that day's own shares
                return recorded
        elif not s.synthetic_shares:
            self.reason = "the synthetic feed has no shares"
            return None
        return synthetic_master.build_synthetic_shares(today, s.synthetic_shares)

    async def _read_margins(self, universe: Universe, today: date) -> None:
        """Which shares can be traded intraday, and which bought with borrowed money, and on what
        margin: the broker's lists of the day, or made up where no broker is asked. Without one
        its orders are refused, and it is asked for again with the quotes."""
        if self.settings.feed_provider != "upstox":
            self.margins = synthetic_master.margins(universe.shares.values())
            self.funded = synthetic_master.funded_margins(universe.shares.values())
            return
        rest = self.session.rest()
        if rest is None:
            return
        if self.margins is None:
            try:
                self.margins = await rest.intraday_margins(today)
            except Exception as exc:
                log.warning("intraday margins not read: %s", type(exc).__name__)
        if self.funded is None:
            try:
                self.funded = await rest.funded_margins(today)
            except Exception as exc:
                log.warning("the margin funding list was not read: %s", type(exc).__name__)

    def _wire(self, universe: Universe, today: date) -> None:
        self.universe, self.reason = universe, None
        self.book = self.session.trading.open_share_book(
            ShareBookSpec(
                clock=self.clock,
                share=self.terms,
                symbol_of=self._symbol_of,
                quote=self.quote,
                feed_live=self.live,
                enforce_hours=self.session.enforce_hours,
                last_entry=lambda: self.params().orders.last_intraday_entry,
                square_off=lambda: self.params().orders.square_off_time,
                default_qty=lambda: self.params().orders.default_quantity,
                last_recorded=self._last_recorded,
                day=self.day,
                connected=self.session.connected,
                known=self.known,
            )
        )
        self.keys = self._listed(universe)
        tracker = ShareTracker(self.keys, session=self._in_session)
        self.tracker = tracker
        if self.settings.feed_provider != "replay":
            self._read_back(tracker, today)
            tracker.candles.on_close(self._closed.append)
        self.session.tick_bus.subscribe(self._on_tick)
        log.info("shares: %d on the list, %d on NSE", len(self.keys), len(universe.shares))

    def _listed(self, universe: Universe) -> list[str]:
        """The shares added by hand, those held or on order, then the F&O stocks, each once.
        A share whose key changed since (a split gives a new ISIN) is found by its symbol; one
        no longer listed is left out."""
        picked = []
        for p in self.picks.all():
            found = universe.shares.get(p.key) or universe.by_symbol(p.symbol)
            if found is not None:
                picked.append(found.instrument_key)
            else:
                log.warning("%s, added to the shares, is not listed any more", p.symbol)
        for symbol in self.book.held() if self.book is not None else []:
            held = universe.by_symbol(symbol)
            if held is not None:
                picked.append(held.instrument_key)
            else:
                log.warning("%s, held on paper, is not listed any more", symbol)
        return list(dict.fromkeys([*picked, *universe.fno]))[:MOST_LISTED]

    def _read_back(self, tracker: ShareTracker, today: date) -> None:
        """Today's minutes stored before a restart."""
        start, _ = self.clock.session_bounds(today)
        now = self.clock.now_ms()
        for key in self.keys:
            stored = self.session.candle_store.read(key, start, now - now % MINUTE_MS)
            tracker.candles.seed(key, stored)

    def undo(self) -> None:
        self._clear()

    def stop(self) -> None:
        self._write_minutes()

    def tasks(self) -> list[Coroutine[Any, Any, None]]:
        if self.settings.feed_provider != "replay" and self.tracker is not None:
            return [self._quote_poll(), self._events_poll()]
        return []

    # -- keys and ticks ---------------------------------------------------------------

    def starting_keys(self) -> list[tuple[str, Role, list[str]]]:
        return [(OWNER, EXCHANGE_FEED, list(self.keys))] if self.keys else []

    def side_key(self, key: str) -> bool:
        return key.startswith(SHARE_PREFIX)

    def latency_market(self, key: str) -> str | None:
        return LATENCY if key.startswith(SHARE_PREFIX) else None

    def uses_share_ticks(self) -> bool:
        return self.tracker is not None

    def universes(self, walked: set[str]) -> list[SyntheticUniverse]:
        """A walk for every made-up share, so one added by hand has prices at once."""
        if self.universe is None:
            return []
        walked.update(self.universe.shares)
        return synthetic_master.universes(self.universe.shares.values(), self.day)

    def _on_tick(self, st: StampedTick) -> None:
        key = st.tick.key
        if self.tracker is None or key not in self.tracker.states:
            return
        self.last_tick_ts = max(st.tick.ts, self.last_tick_ts or 0)
        self.tracker.on_tick(st)
        if self.book is not None:
            self.book.on_tick(st)
        for w in self._watches.get(key, ()):
            w.moved.set()

    # -- the list ---------------------------------------------------------------------

    def share(self, key: str) -> Instrument | None:
        return self.universe.shares.get(key) if self.universe is not None else None

    def added(self, key: str) -> bool:
        """On the list because the trader put it there."""
        return self.universe is not None and key in self.keys and key not in self.universe.fno

    def _loaded(self) -> tuple[Universe, ShareTracker]:
        if self.universe is None or self.tracker is None:
            raise ShareListError(self.reason or "shares have not started yet")
        return self.universe, self.tracker

    def add(self, symbol: str) -> Instrument:
        """Put a share on the list: kept in the database, streamed and recorded at once."""
        universe, tracker = self._loaded()
        share = universe.by_symbol(symbol)
        if share is None:
            raise ShareListError(f"{symbol.strip().upper()} is not a share listed on NSE")
        key = share.instrument_key
        if key in self.keys:
            return share
        if len(self.keys) >= MOST_LISTED:
            raise ShareListError(f"the list holds at most {MOST_LISTED} shares")
        self.picks.add(Pick(key, share.trading_symbol), epoch_ms_now())
        n = sum(1 for k in self.keys if self.added(k))
        self.keys.insert(n, key)  # after the others added, before the F&O stocks
        tracker.add(key)
        self._change(SubscriptionChange(share.trading_symbol, [key], []))
        self._ask_quotes.set()
        return share

    def remove(self, symbol: str) -> None:
        """Take a share the trader added off the list; its recorded days stay."""
        universe, tracker = self._loaded()
        share = universe.by_symbol(symbol)
        key = share.instrument_key if share is not None else ""
        if share is None or key not in self.keys:
            raise ShareListError(f"{symbol.strip().upper()} is not on the list")
        if key in universe.fno:
            raise ShareListError(
                f"{share.trading_symbol} has futures and options, so it is always on the list"
            )
        if self.book is not None and share.trading_symbol in self.book.held():
            raise ShareListError(
                f"{share.trading_symbol} is held or has an order waiting, so it stays on the list"
            )
        self.picks.remove_symbol(share.trading_symbol)
        self.keys.remove(key)
        tracker.drop(key)
        self._change(SubscriptionChange(share.trading_symbol, [], [key]))
        for w in self._watches.get(key, ()):
            w.moved.set()  # its page learns that it is gone

    def _change(self, change: SubscriptionChange) -> None:
        self.session.queue(OWNER)(change)
        for fn in self.list_listeners:
            fn()

    async def on_subscription_change(self, owner: str, change: SubscriptionChange) -> str | None:
        return "share_list" if owner == OWNER else None

    # -- paper orders -------------------------------------------------------------------

    def share_book(self) -> ShareBook | None:
        return self.book

    def terms(self, symbol: str) -> ShareTerms | None:
        """What an order needs to know of a share on the list."""
        share = self.universe.by_symbol(symbol) if self.universe is not None else None
        if share is None or (self.tracker is not None and share.instrument_key not in self.keys):
            return None
        delivery_only = share.series in TRADE_TO_TRADE
        margin = None if delivery_only else (self.margins or {}).get(share.instrument_key)
        funded = None if delivery_only else (self.funded or {}).get(share.instrument_key)
        why = no_mtf = None
        if delivery_only:
            why = no_mtf = f"its series, {share.series}, is traded for delivery only"
        elif self.margins is None:
            why = "the broker's list of intraday shares has not been read yet"
        elif margin is None:
            why = "the broker takes no intraday orders in it"
        if no_mtf is None and self.funded is None:
            no_mtf = "the broker's list of shares it lends on has not been read yet"
        elif no_mtf is None and funded is None:
            no_mtf = "the broker does not lend on it"
        return ShareTerms(
            key=share.instrument_key,
            symbol=share.trading_symbol,
            name=share.name,
            tick=share.tick_size,
            lot=share.lot_size,
            delivery_only=delivery_only,
            margin_pct=margin,
            no_intraday=why,
            mtf_pct=funded,
            no_mtf=no_mtf,
            closing_auction=share.closing_auction,
        )

    def _symbol_of(self, key: str) -> str | None:
        share = self.share(key)
        return share.trading_symbol if share is not None else None

    def quote(self, key: str) -> ShareQuote | None:
        """A share's price and book as they stand; None before its first tick."""
        s = self.tracker.states.get(key) if self.tracker is not None else None
        if s is None or s.ltp is None or s.ts is None:
            return None
        return ShareQuote(
            ltp=s.ltp,
            ts=s.ts,
            depth=s.depth,
            volume=s.volume,
            prev_close=s.prev_close,
            lower_circuit=s.lower_circuit,
            upper_circuit=s.upper_circuit,
            iep=s.iep,
            ieq=s.ieq,
            ref_price=s.ref_price,
        )

    def known(self, key: str) -> ShareQuote | None:
        """The same before its first tick, from the broker's quote: its last price, or else
        its previous close."""
        s = self.tracker.states.get(key) if self.tracker is not None else None
        price = (s.ltp or s.prev_close) if s is not None else None
        if s is None or price is None:
            return None
        return ShareQuote(
            ltp=price,
            ts=s.ts or 0,
            prev_close=s.prev_close,
            lower_circuit=s.lower_circuit,
            upper_circuit=s.upper_circuit,
        )

    def _last_recorded(self, key: str, before_ms: int) -> Price | None:
        t = self.session.share_tick_store.last_tick_before(key, before_ms)
        return None if t is None else Price.of(t)

    # -- one share on a page ------------------------------------------------------------

    def watch(self, key: str) -> Watch:
        w = Watch(key)
        self._watches.setdefault(key, set()).add(w)
        return w

    def unwatch(self, w: Watch) -> None:
        held = self._watches.get(w.key, set())
        held.discard(w)
        if not held:
            self._watches.pop(w.key, None)

    def minutes(self, key: str) -> list[Candle]:
        """The day's closed minutes: the broker's where they were fetched, else ours."""
        built = self.tracker.candles.closed(key) if self.tracker is not None else []
        return merge_minutes(self._fetched.get(key, []), built)

    def forming(self, key: str) -> Candle | None:
        return self.tracker.candles.current(key) if self.tracker is not None else None

    async def fetch_minutes(self, key: str) -> bool:
        """Ask the broker for a share's minutes of today: those before the app started, and
        any an outage missed. Only a share someone looks at is asked for. True: they came."""
        rest = self.session.rest()
        now = epoch_ms_now()
        if rest is None or now - self._fetched_at.get(key, 0) < FETCH_AGAIN_MS:
            return False
        self._fetched_at[key] = now
        market = self.clock.now_ms()
        try:
            got = await rest.intraday(key, before_ms=market - market % MINUTE_MS)
        except Exception as exc:
            log.warning("minutes of %s not fetched: %s", key, type(exc).__name__)
            self._fetched_at.pop(key, None)
            return False
        self._fetched[key] = [c for c in got if self._in_session(key, c.minute_ts)]
        fetched = {c.minute_ts for c in self._fetched[key]}
        self._write_minutes()  # ours first, or they would go over these
        self.session.candle_store.write_many(
            [c for c in self.minutes(key) if c.minute_ts in fetched]
        )
        return True

    async def days(self, key: str) -> list[Candle]:
        """A year of daily candles to yesterday, asked for once a session."""
        if key in self._days:
            return self._days[key]
        today = self.clock.today()
        share = self.share(key)
        if self.settings.feed_provider == "synthetic" and share is not None:
            self._days[key] = synthetic_master.daily_candles(share, today, 250)
            return self._days[key]
        rest = self.session.rest()
        if rest is None:
            return []
        first, last = today - timedelta(days=DAYS_SHOWN), today - timedelta(days=1)
        self._days[key] = await rest.daily(key, first, last)
        return self._days[key]

    # -- circuit limits ---------------------------------------------------------------

    async def fetch_quotes(self) -> None:
        """The whole list's circuit limits, which the socket does not carry, in one call."""
        if self.tracker is None or not self.keys:
            return
        if self.settings.feed_provider == "synthetic":
            listed = [i for k in self.keys if (i := self.share(k)) is not None]
            self.tracker.on_quotes(synthetic_master.quotes(listed))
            return
        rest = self.session.rest()
        if rest is None:
            return
        self.tracker.on_quotes(await rest.quotes(list(self.keys)))
        if (self.margins is None or self.funded is None) and self.universe is not None:
            await self._read_margins(self.universe, self.clock.today())

    async def _quote_poll(self) -> None:
        """At the start, when a share is added, and every minute while the market is open."""
        while True:
            self._ask_quotes.clear()
            try:
                await self.fetch_quotes()
            except Exception as exc:
                log.warning("circuit limits not fetched: %s", type(exc).__name__)
            while True:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._ask_quotes.wait(), QUOTE_EVERY_S)
                if self._ask_quotes.is_set() or self.clock.status() in ("pre_open", "live"):
                    break

    # -- company events ---------------------------------------------------------------

    async def ask_events(self) -> None:
        """Give the book the company events of the shares held (spec §32.5): all of them at the
        start and every hour while the market is open, and between those the shares in doubt and
        the ones the broker did not answer for."""
        if self.book is None or self.universe is None:
            return
        now, is_open = self.clock.now_ms(), self.clock.status() in ("pre_open", "live")
        if self._events_at is None or (is_open and now - self._events_at >= EVENTS_EVERY_MS):
            self._events_at = now
            symbols = self.book.to_ask()
        else:
            symbols = [*(self.book.in_doubt() if is_open else []), *self._unanswered]
        missed, why = [], ""
        for symbol in dict.fromkeys(symbols):
            share = self.universe.by_symbol(symbol)
            if share is None:
                continue  # not listed any more: the trader is told by the book
            try:
                self.book.on_events(symbol, await self._events_of(share))
            except Exception as exc:
                missed.append(symbol)
                why = type(exc).__name__
        if missed and missed != self._unanswered:
            log.warning("company events not read for %s: %s", ", ".join(missed), why)
        self._unanswered = missed

    async def _events_of(self, share: Instrument) -> list[CompanyEvent]:
        if self.settings.feed_provider == "synthetic":
            return synthetic_master.company_events(share, self.clock.today())
        rest = self.session.rest()
        if rest is None:
            raise RuntimeError("login required")
        return await rest.company_events(share.instrument_key)

    async def _events_poll(self) -> None:
        while True:
            await self.ask_events()
            await self.ask_auctions()
            await asyncio.sleep(EVENTS_CHECK_S)

    # -- the auction ------------------------------------------------------------------

    async def ask_auctions(self) -> None:
        """Give the book what shares sold short and not bought back cost at the auction (spec
        §32.5), once the broker has that day's candle."""
        now, last = self.clock.now_ms(), self._auctions_at
        if self.book is None or (last is not None and now - last < AUCTIONS_EVERY_MS):
            return
        for due in self.book.to_buy_in():
            self._auctions_at = now
            try:
                days = await self._days_of(due)
                if days and ms_to_ist(days[-1].minute_ts).date() == due.on:
                    self.book.buy_in(due, highest=max(c.high for c in days), close=days[-1].close)
            except Exception as exc:
                log.warning("auction prices not read for %s: %s", due.symbol, type(exc).__name__)

    async def _days_of(self, due: BuyIn) -> list[Candle]:
        """The share's daily candles from its sale to the auction."""
        share = self.universe.by_symbol(due.symbol) if self.universe is not None else None
        if self.settings.feed_provider == "synthetic":
            if share is None:
                return []
            today = self.clock.today()
            made_up = synthetic_master.daily_candles(share, today, (today - due.sold_on).days)
            return [c for c in made_up if due.sold_on <= ms_to_ist(c.minute_ts).date() <= due.on]
        rest = self.session.rest()
        if rest is None:
            raise RuntimeError("login required")
        key = share.instrument_key if share is not None else due.key
        return await rest.daily(key, due.sold_on, due.on)

    # -- housekeeping -------------------------------------------------------------------

    def close_minutes(self, now_ms: int) -> None:
        if self.tracker is None:
            return
        for c in self.tracker.candles.flush_stale(now_ms):
            for w in self._watches.get(c.key, ()):
                w.moved.set()

    def timers(self, now_ms: int) -> None:
        self._write_minutes()
        if self.book is not None:
            self.book.tick(now_ms)

    def _write_minutes(self) -> None:
        """The minutes closed since the last pass, in one go: the whole list closes at once."""
        if self._closed:
            self.session.candle_store.write_many(self._closed)
            self._closed.clear()

    # -- liveness ---------------------------------------------------------------------

    def status(self) -> tuple[SharesState, int | None] | None:
        """The shares' state, and since when their prices are stale; None: not loaded. With
        hours not enforced (the synthetic feed) they are open whenever they tick."""
        if self.tracker is None:
            return None
        if self.session.enforce_hours:
            market = self.clock.status()
            if market != "live":
                return ("holiday" if market == "holiday" else "closed"), None
        last = self.last_tick_ts
        fresh = (
            self.session.connected()
            and last is not None
            and self.clock.now_ms() - last <= self.settings.shares_live_max_tick_age_ms
        )
        return ("live", None) if fresh else ("stale", self.gap_since or last)

    def phase(self) -> Phase | None:
        """The session of the shares with a closing auction (spec §8.16); None: not loaded."""
        if self.tracker is None:
            return None
        return self.day.phase(self.clock.now_ms(), auctioned=True)

    def live(self) -> bool:
        status = self.status()
        return status is not None and status[0] == "live"

    def track_gaps(self) -> None:
        """Log an outage's start and end; at its end, the shares on a page ask for the
        minutes it missed."""
        status = self.status()
        if status is None:
            return
        state, now = status[0], self.clock.now_ms()
        if state == "live":
            self._was_live = True
            if self.gap_since is not None:
                self._log("share_gap_end", f"gap_ms={now - self.gap_since}")
                self.gap_since = None
                self._fetched_at.clear()
                for held in self._watches.values():
                    for w in held:
                        w.mark_stale()
        elif state == "stale":
            if self.gap_since is None and self._was_live:
                self.gap_since = self.last_tick_ts or now
                if self.book is not None:
                    self.book.mark_gap()
                self._log("share_gap_start", f"last_tick_ts={self.last_tick_ts}")
        else:  # the market closed: an outage in progress ends with it
            if self.gap_since is not None:
                self._log("share_gap_end", "market_closed")
            self.gap_since, self._was_live = None, False

    def _log(self, kind: str, detail: str) -> None:
        self.session.feed_log.write(epoch_ms_now(), kind, detail, source=self.name)

    def banner(self, started: bool) -> Banner | None:
        """The market's session first, then a start that has not happened, then a gap."""
        if self.session.enforce_hours:
            market = self.clock.status()
            if market != "live":
                return Banner("market_closed" if market == "closed" else market, "info")
        if not started:
            return Banner("feed_not_started", "error")
        status = self.status()
        if status is None or status[0] != "live":
            return Banner("feed_gap", "error", status[1] if status else None)
        return None

    def health_key(self) -> tuple[object, ...]:
        return (self.status(), self.reason, self.phase())

    def health_part(self) -> dict[str, object]:
        st = self.status()
        return {
            "shares": {
                "status": st[0] if st else None,
                "since_ms": st[1] if st else None,
                "reason": self.reason,
                "session": self.phase(),
            }
        }

    # -- the Data drawer --------------------------------------------------------------

    def instrument_names(self) -> dict[str, str]:
        return {k: i.trading_symbol for k in self.keys if (i := self.share(k)) is not None}

    def instrument_groups(self) -> dict[str, str]:
        return dict.fromkeys(self.keys, GROUP_SHARES)

    def group_names(self) -> list[str]:
        return [GROUP_SHARES]
