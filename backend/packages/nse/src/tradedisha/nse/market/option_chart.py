"""An expiry week's middle strikes as charts, with the index (spec §17.4).

The 1-minute candles of the ten strikes nearest the index, calls and puts, and of the index itself
come from the broker's history the first time an expiry is opened, and are stored. Every later
view reads the database alone; `refresh` is the one thing that fetches, and it leaves out the
days already stored whole. Display only: nothing here reaches the engines.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from tradedisha.core.clock import IST, MarketClock, ist_to_ms, ms_to_ist
from tradedisha.core.connections.sources import CandleSource, LoginNeededError
from tradedisha.core.instruments.models import Instrument, StrikePair
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.nse.instruments.resolve import option_expiries
from tradedisha.nse.store.option_chart import INDEX_SIDE, Contract, OptionChartStore, StoredChart

log = logging.getLogger(__name__)

STRIKES = 10
WEEK = timedelta(days=7)
LISTED = 2  # the current expiry and the next, as on the option chain
AT_ONCE = 5  # requests to the broker at a time
SETTLE = timedelta(minutes=5)  # after the close, before a day's candles count as whole

NO_LOGIN = "Log in to fetch the candles"
LIVE_ONLY = "The candles are fetched on the live feed only"
NOT_STARTED = "The feed has not started"
WHOLE = "This expiry's week is stored whole"


class OptionChartError(Exception):
    """Why a chart cannot be fetched or shown; the message is the page's text."""


class FetchFailedError(OptionChartError):
    """The broker gave none of the candles; what was stored stays as it was."""


@dataclass(frozen=True)
class Line:
    """One strike's candles on one side, or the index's (strike 0)."""

    strike: float
    candles: list[Candle]
    behind: bool  # the last fetch did not get this one


@dataclass(frozen=True)
class OptionChart:
    """The expiry week's chart: each strike's candles for calls or puts, and the index's."""

    index: str
    expiry: date
    stored: StoredChart | None  # None: never fetched
    lines: list[Line]
    index_line: Line | None = None  # None: the index has not been fetched for this chart


def nearest_strikes(
    master: Iterable[Instrument], index: str, expiry: date, spot: float, count: int = STRIKES
) -> list[StrikePair]:
    """The `count` strikes nearest `spot` with both a call and a put, ascending."""
    legs: dict[float, dict[str, Instrument]] = {}
    for i in master:
        if i.name == index and i.expiry == expiry and i.strike is not None:
            legs.setdefault(i.strike, {})[i.instrument_type] = i
    pairs = [StrikePair(k, v["CE"], v["PE"]) for k, v in legs.items() if "CE" in v and "PE" in v]
    pairs.sort(key=lambda p: (abs(p.strike - spot), p.strike))
    return sorted(pairs[:count], key=lambda p: p.strike)


def due_day(expiry: date, listed: Sequence[date], clock: MarketClock) -> date:
    """The day `expiry` would have been on without a holiday: the usual weekday of those
    `listed`. An expiry falls on it, or on the trading day before when it is a holiday."""
    usual = Counter(e.weekday() for e in listed or [expiry]).most_common(1)[0][0]
    due = expiry
    while due.weekday() != usual:
        due += timedelta(days=1)
        if clock.is_trading_day(due):  # not moved for a holiday: an expiry of its own
            return expiry
    return due


def week_start(expiry: date, listed: Sequence[date], clock: MarketClock) -> date:
    """The first trading day after the expiry before `expiry`."""
    return clock.next_trading_day(due_day(expiry, listed, clock) - WEEK)


class OptionCharts:
    """The charts of one session's indices. `rest`, `master` and `spot` are read at each fetch:
    the login, the day's contracts and the index's price as they are then."""

    def __init__(
        self,
        *,
        conn: sqlite3.Connection,
        clock: MarketClock,
        closes: time,
        rest: Callable[[], CandleSource | None],
        master: Callable[[], list[Instrument]],
        spot: Callable[[str], float | None],
        index_key: Callable[[str], str | None],
        live_feed: bool,
    ) -> None:
        """`closes` is when the options usually stop trading; `index_key` gives an index's
        instrument key, None while it is not known; `live_feed` is off for the
        synthetic feed and a replay, which show what is stored and fetch nothing."""
        self._store = OptionChartStore(conn)
        self._clock = clock
        self._closes = closes
        self._rest = rest
        self._master = master
        self._spot = spot
        self._index_key = index_key
        self._live_feed = live_feed
        self._running: dict[tuple[str, date], asyncio.Task[None]] = {}
        self._at_once = asyncio.Semaphore(AT_ONCE)

    # -- what is stored -----------------------------------------------------------------

    def expiries(self, index: str) -> list[date]:
        """What can be charted: the current expiry, the next, then the stored past ones, the
        newest first."""
        listed = self._listed(index)[:LISTED]
        today = self._clock.today()
        past = [e for e in self._store.expiries(index) if e < today and e not in listed]
        return listed + past[::-1]

    def read(self, index: str, expiry: date, side: str) -> OptionChart:
        """An expiry's stored chart, one side of it. Never fetches."""
        stored = self._store.chart(index, expiry)
        if stored is None:
            return OptionChart(index, expiry, None, [])
        kept = self._store.contracts(index, expiry, stored.strikes)
        own = self._store.index(index, expiry)
        return OptionChart(
            index,
            expiry,
            stored,
            [self._line(c, stored) for c in kept if c.side == side],
            None if own is None else self._line(own, stored),
        )

    def _line(self, c: Contract, chart: StoredChart) -> Line:
        return Line(
            c.strike,
            self._store.candles(c, _midnight_ms(chart.start)),
            behind=c.fetched_at is None or c.fetched_at < chart.fetched_at,
        )

    def blocked(self, index: str, expiry: date) -> str | None:
        """Why Refresh can do nothing now; None: it can."""
        stored = self._store.chart(index, expiry)
        if stored is not None and self._whole(index, stored):
            return WHOLE
        if not self._live_feed:
            return LIVE_ONLY
        if self._rest() is None:
            return NO_LOGIN
        if expiry >= self._clock.today() and self._spot(index) is None:
            return NOT_STARTED
        return None

    def _whole(self, index: str, chart: StoredChart) -> bool:
        kept = self._store.contracts(index, chart.expiry, chart.strikes)
        own = self._store.index(index, chart.expiry)
        if own is not None:
            kept.append(own)
        elif self._index_key(index) is not None:
            return False
        return all(c.done_to is not None and c.done_to >= chart.expiry for c in kept)

    def _listed(self, index: str) -> list[date]:
        return option_expiries(self._master(), index, self._clock.today())

    # -- fetching -----------------------------------------------------------------------

    async def refresh(self, index: str, expiry: date) -> None:
        """Bring an expiry's chart up to date: the ten strikes nearest the index now, and the
        days of each, and of the index, not stored whole. A second call while one runs waits
        for that one. Raises `OptionChartError`."""
        key = (index, expiry)
        task = self._running.get(key)
        if task is None:
            task = asyncio.create_task(self._fetch(index, expiry))
            self._running[key] = task
            task.add_done_callback(lambda _: self._running.pop(key, None))
        await asyncio.shield(task)

    async def _fetch(self, index: str, expiry: date) -> None:
        """Bring every contract of the chart up to now, the index with them, and save what came.
        Some may fail and are left for the next Refresh; it is an
        error only when every option failed."""
        reason = self.blocked(index, expiry)
        if reason == WHOLE:
            return
        rest = self._rest()
        if reason is not None or rest is None:
            raise OptionChartError(reason or NO_LOGIN)
        now = self._clock.now_ms()
        start, strikes = self._choose(index, expiry)
        contracts = self._store.contracts(index, expiry, strikes)
        options = len(contracts)
        key = self._index_key(index)
        if key is not None:
            self._store.add_index(index, expiry, key)
        own = self._store.index(index, expiry)
        if own is not None:
            contracts.append(own)
        results = await asyncio.gather(
            *(self._bring_up(rest, c, expiry, start, now) for c in contracts),
            return_exceptions=True,
        )
        errors = [r for r in results if isinstance(r, BaseException)]
        for e in errors:
            if not isinstance(e, Exception):
                raise e
        if errors:
            kinds = Counter(type(e).__name__ for e in errors)
            log.warning(
                "option chart %s %s: %d of %d contracts failed (%s)",
                index,
                expiry,
                len(errors),
                len(contracts),
                ", ".join(kinds),
            )
        if all(isinstance(r, BaseException) for r in results[:options]):
            if any(isinstance(e, LoginNeededError) for e in errors):
                raise FetchFailedError("The login was refused: log in again")
            raise FetchFailedError("The candles could not be fetched; try again")
        self._store.save_chart(index, StoredChart(expiry, start, tuple(strikes), now))

    def _choose(self, index: str, expiry: date) -> tuple[date, Sequence[float]]:
        """The chart's first day and strikes. A past expiry keeps its own."""
        listed = self._listed(index)
        if expiry in listed[:LISTED]:
            spot = self._spot(index)
            assert spot is not None  # `blocked` has checked
            pairs = nearest_strikes(self._master(), index, expiry, spot)
            self._store.add(index, expiry, pairs)
            # the next expiry's own week has yet to begin: it shows the week that is on
            return week_start(listed[0], listed, self._clock), [p.strike for p in pairs]
        stored = self._store.chart(index, expiry)
        if stored is None:
            raise OptionChartError("No such expiry")
        return week_start(expiry, listed or [expiry], self._clock), stored.strikes

    async def _bring_up(
        self, rest: CandleSource, c: Contract, expiry: date, start: date, now: int
    ) -> None:
        """Fetch what one contract lacks, from `start` to now or its expiry, and store it."""
        today = self._clock.today()
        done = c.done_to
        got: list[Candle] = []
        first = start if done is None else max(start, self._clock.next_trading_day(done))
        last = min(self._clock.trading_day_before(today), expiry)
        # the index is always listed
        expired = expiry if expiry < today and c.side != INDEX_SIDE else None
        if first <= last:
            async with self._at_once:
                got = await rest.days(c.key, first, last, expired_on=expired)
            if got:
                done = ms_to_ist(max(x.minute_ts for x in got)).date()
        if start <= today <= expiry and self._clock.is_trading_day(today) and done != today:
            open_ms, _ = self._clock.session_bounds(today)
            async with self._at_once:
                rows = await rest.intraday(c.key, before_ms=now - now % MINUTE_MS)
            rows = [x for x in rows if x.minute_ts >= open_ms]
            got = got + rows
            missed = first <= last and (done is None or done < last)
            if rows and not missed and now >= self._day_over_ms(today):
                done = today
        self._store.save_candles(c, got, done_to=done, now_ms=now)

    def _day_over_ms(self, day: date) -> int:
        close = self._clock.other_close(day) or self._closes
        return ist_to_ms(datetime.combine(day, close, tzinfo=IST) + SETTLE)


def _midnight_ms(day: date) -> int:
    return ist_to_ms(datetime.combine(day, time(0, 0), tzinfo=IST))
