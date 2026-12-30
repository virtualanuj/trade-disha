"""The closing chain of an expiry that has passed, to view (spec §18.5).

A past expiry shows its chain as its last day closed. The app's own recording of that day comes
first; one that stopped before the close is made good from the broker's history of expired
contracts, once, and stored. Display only: nothing here reaches the engines, and no trade is
opened from it.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date, datetime, time, timedelta
from typing import Protocol

from tradedisha.core.clock import IST, MarketClock, ist_to_ms, ms_to_ist
from tradedisha.core.connections.sources import (
    CandleSource,
    ExpiredOptionSource,
    LoginNeededError,
)
from tradedisha.core.feed.history import HistCandle
from tradedisha.core.instruments.models import Instrument
from tradedisha.nse.instruments.resolve import ResolutionError, option_expiries, strikes_around
from tradedisha.nse.market.chain import ChainState, LegState, StrikeRow, classify_buildup
from tradedisha.nse.market.option_chart import AT_ONCE, WEEK, due_day
from tradedisha.nse.store.past_chain import PastChainStore

log = logging.getLogger(__name__)

NO_LOGIN = "The app did not record this expiry's close: log in to fetch it"
LIVE_ONLY = "The app did not record this expiry's close, and it is fetched on the live feed only"


class PastChainError(Exception):
    """Why a past chain cannot be fetched; the message is the page's text."""


class PastChainFetchError(PastChainError):
    """The broker did not give the whole chain; nothing was stored."""


class PastChainRest(CandleSource, ExpiredOptionSource, Protocol):
    """What a fetch asks the broker for: the index's candles and the expired contracts'."""


class PastChains:
    """The past expiries of one session's indices and their closing chains. `rest`, `master` and
    `current` are read at each call: the login and the day's contracts as they are then."""

    def __init__(
        self,
        *,
        conn: sqlite3.Connection,
        clock: MarketClock,
        rest: Callable[[], PastChainRest | None],
        master: Callable[[], list[Instrument]],
        current: Callable[[str], date | None],
        index_key: Callable[[str], str | None],
        strike_window: Callable[[], int],
        live_feed: bool,
    ) -> None:
        """`current` gives the expiry an index's chain is on, None before the start;
        `strike_window` the strikes each side of the money a fetched chain has; `live_feed` is
        off for the synthetic feed and a replay, which show what is stored and fetch nothing."""
        self._store = PastChainStore(conn)
        self._clock = clock
        self._rest = rest
        self._master = master
        self._current = current
        self._index_key = index_key
        self._strike_window = strike_window
        self._live_feed = live_feed
        self._running: dict[tuple[str, date], asyncio.Task[None]] = {}
        self._at_once = asyncio.Semaphore(AT_ONCE)

    # -- what is stored -----------------------------------------------------------------

    def expiries(self, index: str) -> list[date]:
        """The expiries before the current one, the newest first, back to the first day the app
        recorded the chain. A recorded minute does not say its expiry, so the days are worked
        out: a week apart, or the trading day before when that one was a holiday."""
        current, first = self._current(index), self._store.first_minute(index)
        if current is None or first is None:
            return []
        since = ms_to_ist(first).date()
        due = due_day(current, option_expiries(self._master(), index, current), self._clock)
        out: list[date] = []
        while True:
            due -= WEEK
            open_day = self._clock.is_trading_day(due)
            expiry = due if open_day else self._clock.trading_day_before(due)
            if expiry < since:
                return out
            out.append(expiry)

    def read(self, index: str, expiry: date) -> ChainState | None:
        """The closing chain as stored: the recorded one if the app ran to the close, else the
        fetched one. Never fetches."""
        open_ms, close_ms = self._clock.session_bounds(expiry)
        # an app started that evening still showed the expiry's closing prices
        day = (_midnight_ms(expiry), _midnight_ms(expiry + timedelta(1)))
        chain = self._store.recorded(index, expiry, day, open_ms)
        if chain is not None and chain.updated_ts is not None and chain.updated_ts >= close_ms:
            return chain
        return self._store.fetched(index, expiry)

    def blocked(self) -> str | None:
        """Why a close that is not stored cannot be fetched now; None: it can."""
        if not self._live_feed:
            return LIVE_ONLY
        return NO_LOGIN if self._rest() is None else None

    # -- fetching -----------------------------------------------------------------------

    async def fetch(self, index: str, expiry: date) -> None:
        """Fetch and store the closing chain, unless it is stored. A second call while one runs
        waits for that one. Raises `PastChainError`."""
        key = (index, expiry)
        task = self._running.get(key)
        if task is None:
            task = asyncio.create_task(self._fetch(index, expiry))
            self._running[key] = task
            task.add_done_callback(lambda _: self._running.pop(key, None))
        await asyncio.shield(task)

    async def _fetch(self, index: str, expiry: date) -> None:
        if self.read(index, expiry) is not None:
            return
        reason, rest, index_key = self.blocked(), self._rest(), self._index_key(index)
        if reason is not None or rest is None or index_key is None:
            raise PastChainError(reason or NO_LOGIN)
        try:
            chain = await self._closing_chain(rest, index, index_key, expiry)
        except LoginNeededError as exc:
            raise PastChainFetchError("The login was refused: log in again") from exc
        except PastChainFetchError:
            raise
        except Exception as exc:
            log.warning("past chain %s %s failed: %s", index, expiry, type(exc).__name__)
            raise PastChainFetchError("The closing chain could not be fetched; try again") from exc
        self._store.save(chain, now_ms=self._clock.now_ms())

    async def _closing_chain(
        self, rest: PastChainRest, index: str, index_key: str, expiry: date
    ) -> ChainState:
        """The strikes around the index's close, each leg from its own last candles."""
        _, close_ms = self._clock.session_bounds(expiry)
        spots = [c for c in await rest.day(index_key, expiry) if c.minute_ts < close_ms]
        options = await rest.expired_options(index_key, expiry)
        if not spots or not options:
            raise PastChainFetchError("The broker has no history for this expiry")
        try:
            step, atm, pairs = strikes_around(options, spots[-1].close, self._strike_window())
        except ResolutionError as exc:
            raise PastChainFetchError("The broker has no history for this expiry") from exc
        contracts = [i for p in pairs for i in (p.ce, p.pe)]
        got = await asyncio.gather(
            *(self._leg(rest, i.instrument_key, expiry, close_ms) for i in contracts),
            return_exceptions=True,
        )
        legs: dict[str, LegState] = {}
        for leg in got:
            if isinstance(leg, BaseException):
                failed = Counter(type(x).__name__ for x in got if isinstance(x, BaseException))
                log.warning("past chain %s %s: legs failed: %s", index, expiry, dict(failed))
                raise leg
            legs[leg.key] = leg
        if all(leg.ltp is None for leg in legs.values()):
            raise PastChainFetchError("The broker has no history for this expiry")
        rows = {
            p.strike: StrikeRow(p.strike, legs[p.ce.instrument_key], legs[p.pe.instrument_key])
            for p in pairs
        }
        return ChainState(
            index=index, expiry=expiry, step=step, rows=rows, atm=atm, updated_ts=close_ms
        )

    async def _leg(self, rest: PastChainRest, key: str, expiry: date, close_ms: int) -> LegState:
        before = self._clock.trading_day_before(expiry)
        async with self._at_once:
            candles = await rest.expired_minutes(key, expiry, before, expiry)
        return closing_leg(key, candles, day_ms=_midnight_ms(expiry), close_ms=close_ms)


def closing_leg(key: str, candles: Sequence[HistCandle], *, day_ms: int, close_ms: int) -> LegState:
    """One option as its last day closed, from the minutes of that day and the trading day before,
    oldest first. The history has no IV and no greeks."""
    seen = [c for c in candles if c.minute_ts < close_ms]
    before = [c for c in seen if c.minute_ts < day_ms]
    today = [c for c in seen if c.minute_ts >= day_ms]
    leg = LegState(key=key)
    if seen:
        leg.ltp, leg.oi = seen[-1].c, seen[-1].oi
    if today:
        leg.open_ltp = today[0].o
    if before:
        leg.oi_open = before[-1].oi
    if len(today) > 1:
        last, prev = today[-1], today[-2]
        if last.oi is not None and prev.oi is not None:
            leg.buildup = classify_buildup(last.c - prev.c, last.oi - prev.oi)
    return leg


def _midnight_ms(day: date) -> int:
    return ist_to_ms(datetime.combine(day, time(0, 0), tzinfo=IST))
