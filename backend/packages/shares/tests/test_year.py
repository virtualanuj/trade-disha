"""What a year of a share's days says of it (spec §27.6)."""

from __future__ import annotations

from datetime import date, timedelta

from tradedisha.core.market.candles import Candle
from tradedisha.shares.market.year import AVERAGE_OVER, year_of
from tradedisha.shares.store.days import day_ms, day_of

KEY = "NSE_EQ|INE002A01018"
FIRST = date(2026, 1, 1)


def day(n: int, high: float, low: float, close: float, volume: int) -> Candle:
    return Candle(KEY, day_ms(FIRST + timedelta(days=n)), low, high, low, close, volume)


def test_a_share_with_no_day_has_no_year() -> None:
    assert year_of([]) is None


def test_the_range_is_the_years_and_the_levels_are_the_last_days() -> None:
    year = year_of([day(0, 120, 90, 100, 10), day(1, 110, 95, 105, 30), day(2, 108, 101, 104, 20)])
    assert year is not None
    assert (year.high, year.low) == (120, 90)
    assert (year.prev_high, year.prev_low, year.prev_close) == (108, 101, 104)
    assert year.avg_volume == 20


def test_the_usual_volume_is_of_the_last_days_it_traded_on() -> None:
    old = [day(n, 10, 9, 9.5, 1_000_000) for n in range(5)]
    recent = [day(5 + n, 10, 9, 9.5, 100) for n in range(AVERAGE_OVER)]
    untraded = day(40, 10, 9, 9.5, 0)
    year = year_of([*old, *recent, untraded])
    assert year is not None
    assert year.avg_volume == 100


def test_a_share_that_never_traded_has_no_usual_volume() -> None:
    year = year_of([day(0, 10, 9, 9.5, 0)])
    assert year is not None
    assert year.avg_volume is None


def test_a_daily_candle_stands_at_its_days_midnight() -> None:
    assert day_of(day(3, 1, 1, 1, 1)) == date(2026, 1, 4)
