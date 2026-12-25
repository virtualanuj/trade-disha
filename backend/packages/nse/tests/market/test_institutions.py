"""FII and DII figures (spec §19.6): which day is read, when they are fetched, and how they
are stored."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

import pytest

from tradedisha.core.clock import IST, MarketCalendar, MarketClock, ist_to_ms
from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.core.store.db import connect
from tradedisha.nse.market.institutions import HISTORY_FROM, RETRY_MS, USUAL_DAYS, Institutions
from tradedisha.nse.store.institutions import InstitutionStore

FRIDAY = date(2026, 12, 18)
MONDAY = date(2026, 12, 21)


def _clock(now: datetime, holidays: frozenset[date] = frozenset()) -> MarketClock:
    return MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        calendar=MarketCalendar(holidays),
        source=lambda: now,
    )


def _at(d: date, hh: int, mm: int) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=IST)


def _fii(d: date, bought: float = 12_000) -> list[InstitutionDay]:
    return [
        InstitutionDay(d, "FII", "index_futures", bought, 10_000, 40_000, 60_000),
        InstitutionDay(d, "FII", "cash", 900.0, 1_000.0),
    ]


def _dii(d: date, bought: float = 600.0) -> list[InstitutionDay]:
    return [InstitutionDay(d, "DII", "cash", bought, 400.0)]


def _weekdays_to(last: date, n: int) -> list[date]:
    out: list[date] = []
    while len(out) < n:
        if last.weekday() < 5:
            out.append(last)
        last -= timedelta(days=1)
    return out[::-1]


class _Broker:
    """Answers with `rows`, and records the ranges asked for."""

    def __init__(self, rows: Sequence[InstitutionDay] = (), error: Exception | None = None) -> None:
        self.rows = list(rows)
        self.error = error
        self.asked: list[tuple[date, date]] = []

    async def institution_days(self, first: date, last: date) -> list[InstitutionDay]:
        self.asked.append((first, last))
        if self.error is not None:
            raise self.error
        return [r for r in self.rows if first <= r.day <= last]


def _service(now: datetime, holidays: frozenset[date] = frozenset()) -> Institutions:
    return Institutions(InstitutionStore(connect(":memory:")), _clock(now, holidays))


def test_the_store_replaces_a_days_figures() -> None:
    store = InstitutionStore(connect(":memory:"))
    store.put(_fii(FRIDAY, 1.0), 1)
    store.put([*_fii(FRIDAY), *_dii(FRIDAY)], 2)
    assert sorted(store.day(FRIDAY), key=lambda r: (r.investor, r.segment)) == [
        *_dii(FRIDAY),
        *reversed(_fii(FRIDAY)),
    ]


@pytest.mark.parametrize(
    ("holidays", "read"),
    [
        (frozenset[date](), FRIDAY),  # over the weekend
        (frozenset({FRIDAY}), date(2026, 12, 17)),
    ],
)
async def test_a_day_reads_the_trading_day_before_it(holidays: frozenset[date], read: date) -> None:
    s = _service(_at(MONDAY, 8, 50), holidays)
    days = _weekdays_to(FRIDAY, 30)
    await s.fetch(_Broker([r for d in days for r in _fii(d) + _dii(d)]))
    snap = s.snapshot(MONDAY)
    assert snap.day == read
    assert snap.fii_futures is not None
    assert snap.fii_futures.day == read
    assert snap.whole


async def test_an_older_days_figures_are_never_read_as_yesterdays() -> None:
    s = _service(_at(MONDAY, 8, 50))
    thursday = date(2026, 12, 17)
    await s.fetch(_Broker([*_fii(thursday), *_dii(thursday)]))
    snap = s.snapshot(MONDAY)
    assert (snap.day, snap.fii_futures, snap.dii_cash) == (FRIDAY, None, None)


async def test_the_dii_usual_is_the_average_of_the_days_before() -> None:
    s = _service(_at(MONDAY, 8, 50))
    days = _weekdays_to(FRIDAY, USUAL_DAYS + 5)
    rows = [r for d in days[:-1] for r in _dii(d, 600.0)]  # +20 % each
    rows += _dii(FRIDAY, 1_200.0)  # +50 %, not in its own average
    await s.fetch(_Broker(rows))
    assert s.snapshot(MONDAY).dii_usual_pct == pytest.approx(20.0)


async def test_no_usual_with_too_few_days() -> None:
    s = _service(_at(MONDAY, 8, 50))
    await s.fetch(_Broker([r for d in _weekdays_to(FRIDAY, USUAL_DAYS) for r in _dii(d)]))
    assert s.snapshot(MONDAY).dii_usual_pct is None  # one short: the day itself is left out


@pytest.mark.parametrize("late", ["FII", "DII"])
async def test_one_investors_late_figures_are_asked_for_again(late: str) -> None:
    now = _at(MONDAY, 8, 50)
    s = _service(now)
    there = _dii(FRIDAY) if late == "FII" else _fii(FRIDAY)
    broker = _Broker(there)
    ms = ist_to_ms(now)
    assert s.due(ms)
    await s.fetch(broker)
    assert not s.due(ms + RETRY_MS - 1)
    assert s.due(ms + RETRY_MS)
    broker.rows = [*_fii(FRIDAY), *_dii(FRIDAY)]
    await s.fetch(broker)
    assert s.snapshot(MONDAY).whole
    assert not s.due(ms + 10 * RETRY_MS)


@pytest.mark.parametrize(
    ("now", "due"),
    [
        (_at(MONDAY, 8, 50), True),
        (_at(MONDAY, 15, 29), True),
        (_at(MONDAY, 15, 30), False),  # too late to matter today
        (_at(date(2026, 12, 20), 10, 0), False),  # Sunday
    ],
)
def test_due_only_on_a_trading_day_before_the_close(now: datetime, due: bool) -> None:
    assert _service(now).due(ist_to_ms(now)) is due


async def test_the_first_fetch_takes_all_history_and_a_later_one_fills_the_gap() -> None:
    s = _service(_at(MONDAY, 8, 50))
    wednesday, thursday = date(2026, 12, 16), date(2026, 12, 17)
    broker = _Broker([*_fii(wednesday), *_dii(wednesday), *_fii(thursday)])
    await s.fetch(broker)
    await s.fetch(broker)
    # Thursday lacks DII, so Wednesday is the last whole day
    assert broker.asked == [(HISTORY_FROM, FRIDAY), (wednesday, FRIDAY)]


async def test_a_failed_fetch_waits_before_the_next() -> None:
    now = _at(MONDAY, 8, 50)
    s = _service(now)
    with pytest.raises(LoginNeededError):
        await s.fetch(_Broker(error=LoginNeededError("refused")))
    assert not s.due(ist_to_ms(now) + 1)
    assert not s.snapshot(MONDAY).whole
