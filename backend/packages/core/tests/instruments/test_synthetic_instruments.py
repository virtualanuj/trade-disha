"""The building blocks of the generated instrument masters."""

from datetime import date

from tradedisha.core.instruments.synthetic import (
    day_of_month_expiries,
    exchange_future,
    exchange_option,
    last_business_day,
    last_weekday_of_month,
    monthly_expiries,
    next_weekdays,
)

TODAY = date(2026, 11, 12)  # a Thursday
NEXT_TUESDAY = date(2026, 11, 17)
LAST_TUESDAY_NOV = date(2026, 11, 24)


def test_calendar_helpers() -> None:
    assert next_weekdays(TODAY, 1, 2) == [NEXT_TUESDAY, date(2026, 11, 24)]
    assert last_weekday_of_month(2026, 11, 1) == LAST_TUESDAY_NOV
    assert monthly_expiries(TODAY, 1, 2) == [LAST_TUESDAY_NOV, date(2026, 12, 29)]
    assert last_business_day(2027, 1) == date(2027, 1, 29)  # the 31st is a Sunday
    assert last_business_day(2026, 12) == date(2026, 12, 31)


def test_day_of_month_expiries_are_after_the_day_and_in_the_listed_months() -> None:
    assert day_of_month_expiries(TODAY, 5, 2, months={2, 4, 6, 8, 10, 12}) == [
        date(2026, 12, 5),
        date(2027, 2, 5),
    ]
    assert day_of_month_expiries(date(2026, 12, 5), 5, 1) == [date(2027, 1, 5)]  # not today
    assert day_of_month_expiries(TODAY, 0, 1, months={2}) == [date(2027, 2, 26)]


def test_a_future_and_its_option_are_keyed_by_symbol() -> None:
    fut = exchange_future("MCX_FO", "GOLD", date(2027, 2, 5), lot=1, multiplier=100, tick=1)
    assert fut.instrument_key == "MCX_FO|GOLD FUT 05 FEB 27"
    assert (fut.exchange, fut.instrument_type, fut.qty_multiplier) == ("MCX", "FUT", 100)
    opt = exchange_option(fut, 127_000, "CE", date(2027, 1, 29), lot=1, multiplier=100, tick=0.5)
    assert opt.instrument_key == "MCX_FO|GOLD 127000 CE 29 JAN 27"
    assert (opt.underlying_key, opt.strike, opt.name) == (fut.instrument_key, 127_000, "GOLD")
    usd = exchange_future("NCD_FO", "USDINR", date(2026, 12, 29), lot=1, multiplier=1, tick=0.0025)
    assert (usd.exchange, usd.segment) == ("NSE", "NCD_FO")
