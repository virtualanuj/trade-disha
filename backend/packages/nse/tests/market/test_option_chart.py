"""The charts of an expiry week's middle strikes (spec §18.4): what is fetched, once, and what
a view reads."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

import pytest

from tradedisha.core.clock import IST, MarketCalendar, MarketClock, ist_to_ms, ms_to_ist
from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.core.store.db import connect
from tradedisha.nse.market.option_chart import (
    LIVE_ONLY,
    NO_LOGIN,
    NOT_STARTED,
    WHOLE,
    FetchFailedError,
    OptionChartError,
    OptionCharts,
    nearest_strikes,
    week_start,
)

# NIFTY expires on Tuesdays: the week to 22/12/2026 runs from Wednesday 16/12
EXPIRY = date(2026, 12, 22)
NEXT = date(2026, 12, 29)
AFTER = date(2027, 1, 5)
MONDAY = date(2026, 12, 21)
INDEX_KEY = "NSE_INDEX|Nifty 50"


def _leg(expiry: date, strike: float, side: str) -> Instrument:
    return Instrument(
        instrument_key=f"NSE_FO|{expiry:%d%m}{strike:.0f}{side}",
        trading_symbol=f"NIFTY {strike:.0f} {side}",
        exchange="NSE",
        segment="NSE_FO",
        name="NIFTY",
        instrument_type="CE" if side == "CE" else "PE",
        expiry=expiry,
        strike=strike,
        lot_size=65,
        tick_size=0.05,
    )


def _master(*expiries: date) -> list[Instrument]:
    return [
        _leg(e, 24_500 + 50 * i, side) for e in expiries for i in range(41) for side in ("CE", "PE")
    ]


class Broker:
    """The history service: a candle at 09:15 and one at 15:44 of every weekday asked for."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str, str]] = []  # key, first day (or "today"), last day
        self.expired: set[date | None] = set()
        self.index_expired: set[date | None] = set()
        self.failing: set[str] = set()  # parts of keys
        self.error: Exception = RuntimeError("HTTP 500")
        self.now = datetime.combine(MONDAY, time(11, 0), tzinfo=IST)
        self.gate: asyncio.Event | None = None

    def _check(self, key: str) -> None:
        if any(part in key for part in self.failing):
            raise self.error

    @staticmethod
    def _candle(key: str, day: date, at: time) -> Candle:
        ts = ist_to_ms(datetime.combine(day, at, tzinfo=IST))
        return Candle(key, ts, 100.0, 101.0, 99.0, 100.5, 65)

    async def intraday(self, key: str, *, before_ms: int) -> list[Candle]:
        self.asked.append((key, "today", "today"))
        self._check(key)
        day = self.now.date()
        both = [self._candle(key, day, time(9, 15)), self._candle(key, day, time(15, 44))]
        return [c for c in both if c.minute_ts < before_ms]

    async def day(self, key: str, day: date) -> list[Candle]:
        raise NotImplementedError

    async def days(
        self, key: str, first: date, last: date, *, expired_on: date | None = None
    ) -> list[Candle]:
        self.asked.append((key, first.isoformat(), last.isoformat()))
        (self.index_expired if key == INDEX_KEY else self.expired).add(expired_on)
        if self.gate is not None:
            await self.gate.wait()
        self._check(key)
        out = []
        day = first
        while day <= last:
            if day.weekday() < 5:
                out += [self._candle(key, day, time(9, 15)), self._candle(key, day, time(15, 44))]
            day += timedelta(days=1)
        return out

    async def year_range(
        self, key: str, today: date, *, traded_only: bool = False
    ) -> tuple[float, float] | None:
        raise NotImplementedError

    def spans(self) -> set[tuple[str, str]]:
        return {(a, b) for _, a, b in self.asked}


class Desk:
    """The charts over a broker, with what changes from one fetch to the next."""

    def __init__(self, conn: sqlite3.Connection | None = None) -> None:
        self.broker = Broker()
        self.spot: float | None = 25_437.0
        self.index_key: str | None = INDEX_KEY
        self.master = _master(EXPIRY, NEXT, AFTER)
        self.logged_in = True
        self.conn = conn or connect(":memory:")
        self.charts = self.open()

    def open(self, *, live_feed: bool = True) -> OptionCharts:
        return OptionCharts(
            conn=self.conn,
            clock=_clock(lambda: self.broker.now),
            closes=time(15, 45),
            rest=lambda: self.broker if self.logged_in else None,
            master=lambda: self.master,
            spot=lambda _index: self.spot,
            index_key=lambda _index: self.index_key,
            live_feed=live_feed,
        )

    def at(self, day: date, hh: int, mm: int) -> None:
        self.broker.now = datetime.combine(day, time(hh, mm), tzinfo=IST)
        self.broker.asked.clear()

    def strikes(self, expiry: date = EXPIRY) -> list[float]:
        return [x.strike for x in self.charts.read("NIFTY", expiry, "CE").lines]

    def days(self, expiry: date = EXPIRY, side: str = "CE") -> list[list[str]]:
        """Each line's days, in order."""
        lines = self.charts.read("NIFTY", expiry, side).lines
        return [
            sorted({ms_to_ist(c.minute_ts).date().isoformat() for c in x.candles}) for x in lines
        ]


def _clock(source: Callable[[], datetime], holidays: frozenset[date] = frozenset()) -> MarketClock:
    return MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        calendar=MarketCalendar(holidays),
        source=source,
    )


WEEK = ["2026-12-16", "2026-12-17", "2026-12-18"]  # its days before Monday


@pytest.mark.parametrize(
    ("spot", "lowest", "highest"),
    [(25_437.0, 25_200, 25_650), (25_410.0, 25_200, 25_650), (24_480.0, 24_500, 24_950)],
)
def test_the_ten_strikes_nearest_the_index(spot: float, lowest: int, highest: int) -> None:
    got = [p.strike for p in nearest_strikes(_master(EXPIRY, NEXT), "NIFTY", EXPIRY, spot)]
    assert (len(got), got[0], got[-1]) == (10, lowest, highest)
    assert got == sorted(got)


def test_a_strike_with_one_side_is_left_out() -> None:
    master = [i for i in _master(EXPIRY) if (i.strike, i.instrument_type) != (25_400.0, "PE")]
    assert 25_400 not in [p.strike for p in nearest_strikes(master, "NIFTY", EXPIRY, 25_437.0)]


@pytest.mark.parametrize(
    ("expiry", "holidays", "start"),
    [
        (EXPIRY, set(), date(2026, 12, 16)),
        # the day after the expiry before it is a holiday
        (EXPIRY, {date(2026, 12, 16)}, date(2026, 12, 17)),
        # Tuesday is a holiday, so it expires on Monday: still the week from Wednesday
        (MONDAY, {EXPIRY}, date(2026, 12, 16)),
        # the expiry before it was moved to the Monday: Tuesday was shut anyway
        (EXPIRY, {date(2026, 12, 15)}, date(2026, 12, 16)),
    ],
)
def test_the_week_starts_after_the_expiry_before(
    expiry: date, holidays: set[date], start: date
) -> None:
    clock = _clock(lambda: datetime.combine(MONDAY, time(11, 0), tzinfo=IST), frozenset(holidays))
    assert week_start(expiry, [expiry, NEXT, AFTER], clock) == start


async def test_a_first_fetch_stores_the_week_and_a_view_fetches_nothing() -> None:
    d = Desk()
    assert d.charts.read("NIFTY", EXPIRY, "CE").stored is None
    await d.charts.refresh("NIFTY", EXPIRY)
    # ten strikes, both sides, and the index: the past days, and today
    assert len(d.broker.asked) == 42
    assert d.broker.spans() == {("2026-12-16", "2026-12-18"), ("today", "today")}
    assert d.broker.expired == {None}

    d.broker.asked.clear()
    d.charts = d.open()  # a restart
    assert d.strikes() == [25_200 + 50 * i for i in range(10)]
    assert d.days() == [[*WEEK, "2026-12-21"]] * 10
    assert d.days(side="PE") == [[*WEEK, "2026-12-21"]] * 10
    assert d.broker.asked == []


async def test_refresh_fetches_only_the_day_that_is_on() -> None:
    d = Desk()
    await d.charts.refresh("NIFTY", EXPIRY)
    d.at(MONDAY, 12, 0)
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.broker.spans() == {("today", "today")}


async def test_a_day_stored_before_it_was_over_is_fetched_again_and_a_whole_one_never() -> None:
    d = Desk()
    await d.charts.refresh("NIFTY", EXPIRY)  # Monday 11:00
    d.at(EXPIRY, 10, 0)
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.broker.spans() == {("2026-12-21", "2026-12-21"), ("today", "today")}
    line = d.charts.read("NIFTY", EXPIRY, "CE").lines[0]
    assert len(line.candles) == 3 * 2 + 2 + 1  # Monday whole, today's first minute

    d.at(EXPIRY, 15, 49)  # shut, but not settled
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.charts.blocked("NIFTY", EXPIRY) is None
    d.at(EXPIRY, 15, 50)
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.broker.spans() == {("today", "today")}
    assert d.charts.blocked("NIFTY", EXPIRY) == WHOLE
    d.broker.asked.clear()
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.broker.asked == []


async def test_refresh_follows_the_index_and_fetches_only_the_new_strikes_days() -> None:
    d = Desk()
    await d.charts.refresh("NIFTY", EXPIRY)
    d.at(MONDAY, 14, 0)
    d.spot = 25_537.0  # two strikes up
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.strikes() == [25_300 + 50 * i for i in range(10)]
    past = {k for k, a, _ in d.broker.asked if a != "today"}  # the index's are stored
    assert past == {f"NSE_FO|2212{k}{s}" for k in (25_700, 25_750) for s in ("CE", "PE")}
    assert d.days() == [[*WEEK, "2026-12-21"]] * 10


async def test_the_next_expiry_shows_the_week_that_is_on() -> None:
    d = Desk()
    await d.charts.refresh("NIFTY", NEXT)
    assert d.broker.spans() == {("2026-12-16", "2026-12-18"), ("today", "today")}


async def test_a_past_expiry_keeps_its_strikes_and_is_finished_from_the_expired_history() -> None:
    d = Desk()
    await d.charts.refresh("NIFTY", EXPIRY)  # Monday 11:00, and never again that week
    d.at(date(2026, 12, 24), 10, 0)
    d.master = _master(NEXT, AFTER)  # a day's file lists no expired contract
    d.spot = 26_000.0
    d.broker.expired.clear()
    assert d.charts.expiries("NIFTY") == [NEXT, AFTER, EXPIRY]
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.broker.spans() == {("2026-12-21", "2026-12-22")}
    assert d.broker.expired == {EXPIRY}
    assert d.broker.index_expired == {None}  # the index is always listed
    assert d.strikes() == [25_200 + 50 * i for i in range(10)]
    assert d.days() == [[*WEEK, "2026-12-21", "2026-12-22"]] * 10
    assert d.charts.blocked("NIFTY", EXPIRY) == WHOLE


async def test_a_key_given_to_a_later_contract_does_not_mix_the_candles() -> None:
    d = Desk()
    await d.charts.refresh("NIFTY", EXPIRY)
    d.at(date(2026, 12, 23), 9, 10)  # before the open: the new week has no candle yet
    reused = [i for i in _master(EXPIRY)]
    d.master = [
        Instrument(
            **{f: getattr(i, f) for f in i.__slots__ if f != "expiry"},
            expiry=NEXT,
        )
        for i in reused
    ]
    await d.charts.refresh("NIFTY", NEXT)
    assert d.days(NEXT) == [[]] * 10


async def test_some_contracts_failing_keep_the_rest_and_are_named() -> None:
    d = Desk()
    d.broker.failing = {"25300CE"}
    await d.charts.refresh("NIFTY", EXPIRY)
    lines = d.charts.read("NIFTY", EXPIRY, "CE").lines
    assert [x.strike for x in lines if x.behind] == [25_300]
    assert not any(x.behind for x in d.charts.read("NIFTY", EXPIRY, "PE").lines)

    d.at(MONDAY, 11, 5)
    d.broker.failing = set()
    await d.charts.refresh("NIFTY", EXPIRY)
    assert not any(x.behind for x in d.charts.read("NIFTY", EXPIRY, "CE").lines)
    assert d.days() == [[*WEEK, "2026-12-21"]] * 10


@pytest.mark.parametrize(
    ("error", "text"),
    [(RuntimeError("x"), "could not be fetched"), (LoginNeededError("x"), "log in again")],
)
async def test_nothing_fetched_leaves_the_stored_chart_as_it_was(
    error: Exception, text: str
) -> None:
    d = Desk()
    d.broker.failing, d.broker.error = {"NSE_FO"}, error
    with pytest.raises(FetchFailedError, match=text):
        await d.charts.refresh("NIFTY", EXPIRY)
    assert d.charts.read("NIFTY", EXPIRY, "CE").stored is None

    d.broker.failing = set()
    await d.charts.refresh("NIFTY", EXPIRY)
    before = d.charts.read("NIFTY", EXPIRY, "CE")
    d.broker.failing = {"NSE_FO"}
    d.at(MONDAY, 12, 0)
    with pytest.raises(FetchFailedError):
        await d.charts.refresh("NIFTY", EXPIRY)
    assert d.charts.read("NIFTY", EXPIRY, "CE") == before


async def test_two_views_at_once_fetch_once() -> None:
    d = Desk()
    d.broker.gate = asyncio.Event()
    both = [asyncio.create_task(d.charts.refresh("NIFTY", EXPIRY)) for _ in range(2)]
    await asyncio.sleep(0)
    d.broker.gate.set()
    await asyncio.gather(*both)
    assert len(d.broker.asked) == 42


async def test_why_it_cannot_refresh() -> None:
    d = Desk()
    d.spot = None
    assert d.charts.blocked("NIFTY", EXPIRY) == NOT_STARTED
    d.logged_in = False
    assert d.charts.blocked("NIFTY", EXPIRY) == NO_LOGIN
    with pytest.raises(OptionChartError, match=NO_LOGIN):
        await d.charts.refresh("NIFTY", EXPIRY)
    assert d.open(live_feed=False).blocked("NIFTY", EXPIRY) == LIVE_ONLY
    assert d.broker.asked == []


async def test_on_a_holiday_only_the_past_days_are_fetched() -> None:
    d = Desk()
    d.at(date(2026, 12, 19), 11, 0)  # Saturday
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.broker.spans() == {("2026-12-16", "2026-12-18")}


def _index_days(d: Desk, side: str = "CE") -> list[str] | None:
    line = d.charts.read("NIFTY", EXPIRY, side).index_line
    if line is None:
        return None
    return sorted({ms_to_ist(c.minute_ts).date().isoformat() for c in line.candles})


async def test_the_index_is_kept_with_its_strikes_for_calls_and_puts() -> None:
    d = Desk()
    assert _index_days(d) is None
    await d.charts.refresh("NIFTY", EXPIRY)
    assert _index_days(d) == _index_days(d, "PE") == [*WEEK, "2026-12-21"]
    assert 0 not in d.strikes()


async def test_a_chart_stored_whole_without_the_index_fetches_the_index_alone() -> None:
    d = Desk()
    d.index_key = None  # as before the index was charted
    d.at(EXPIRY, 16, 0)
    await d.charts.refresh("NIFTY", EXPIRY)
    assert _index_days(d) is None
    assert d.charts.blocked("NIFTY", EXPIRY) == WHOLE

    d.at(date(2026, 12, 24), 10, 0)
    d.master = _master(NEXT, AFTER)
    d.index_key = INDEX_KEY
    assert d.charts.blocked("NIFTY", EXPIRY) is None
    await d.charts.refresh("NIFTY", EXPIRY)
    assert d.broker.asked == [(INDEX_KEY, "2026-12-16", "2026-12-22")]
    assert _index_days(d) == [*WEEK, "2026-12-21", "2026-12-22"]
    assert d.charts.blocked("NIFTY", EXPIRY) == WHOLE


async def test_the_index_failing_leaves_the_strikes_and_is_marked_and_the_other_way_fails() -> None:
    d = Desk()
    d.broker.failing = {"NSE_INDEX"}
    await d.charts.refresh("NIFTY", EXPIRY)
    chart = d.charts.read("NIFTY", EXPIRY, "CE")
    assert chart.index_line is not None
    assert (chart.index_line.behind, chart.index_line.candles) == (True, [])
    assert not any(x.behind for x in chart.lines)

    d.at(MONDAY, 11, 5)
    d.broker.failing = {"NSE_FO"}  # the index alone is no chart
    with pytest.raises(FetchFailedError):
        await d.charts.refresh("NIFTY", EXPIRY)
