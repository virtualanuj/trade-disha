"""Market status rules and holiday parsing."""

from datetime import date, datetime, time
from pathlib import Path

from tradedisha.core.clock import (
    IST,
    DrivenClock,
    MarketCalendar,
    MarketClock,
    load_calendar,
    ms_to_ist,
)


def _clock(at: datetime, holidays: frozenset[date] = frozenset()) -> MarketClock:
    return MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        calendar=MarketCalendar(holidays),
        source=lambda: at,
    )


def test_status_through_the_day() -> None:
    thu = date(2026, 11, 12)
    assert _clock(datetime.combine(thu, time(8, 59), tzinfo=IST)).status() == "closed"
    assert _clock(datetime.combine(thu, time(9, 0), tzinfo=IST)).status() == "pre_open"
    assert _clock(datetime.combine(thu, time(9, 15), tzinfo=IST)).status() == "live"
    assert _clock(datetime.combine(thu, time(15, 29, 59), tzinfo=IST)).status() == "live"
    assert _clock(datetime.combine(thu, time(15, 30), tzinfo=IST)).status() == "closed"


def test_weekend_and_holiday() -> None:
    sat = datetime(2026, 11, 14, 11, 0, tzinfo=IST)
    assert _clock(sat).status() == "holiday"
    rep = datetime(2026, 1, 26, 11, 0, tzinfo=IST)
    assert _clock(rep, frozenset({date(2026, 1, 26)})).status() == "holiday"
    assert _clock(rep).status() == "live"


def test_driven_clock_follows_set_ms() -> None:
    c = DrivenClock(datetime(2026, 11, 12, 9, 0, tzinfo=IST))
    clock = _clock(datetime.now(tz=IST))
    clock_driven = MarketClock(
        market_open=time(9, 15), market_close=time(15, 30), pre_open_start=time(9, 0), source=c
    )
    assert clock_driven.status() == "pre_open"
    c.set_ms(int(datetime(2026, 11, 12, 10, 0, tzinfo=IST).timestamp() * 1000))
    assert clock_driven.status() == "live"
    assert clock.now().tzinfo is not None


def _mcx(at: datetime, cal: MarketCalendar | None = None) -> MarketClock:
    cal = cal or MarketCalendar()
    return MarketClock(
        market_open=time(9, 0),
        market_close=time(23, 30),
        pre_open_start=time(9, 0),  # MCX has no pre-open window here
        calendar=cal,
        source=lambda: at,
    )


def test_mcx_hours_through_the_day() -> None:
    mon = date(2026, 11, 16)
    assert _mcx(datetime.combine(mon, time(8, 59), tzinfo=IST)).status() == "closed"
    assert _mcx(datetime.combine(mon, time(9, 0), tzinfo=IST)).status() == "live"
    assert _mcx(datetime.combine(mon, time(15, 31), tzinfo=IST)).status() == "live"
    assert _mcx(datetime.combine(mon, time(23, 29, 59), tzinfo=IST)).status() == "live"
    assert _mcx(datetime.combine(mon, time(23, 30), tzinfo=IST)).status() == "closed"


def test_mcx_evening_session_on_an_nse_holiday() -> None:
    cal = MarketCalendar(frozenset(), {date(2026, 12, 25): time(17, 0)})
    xmas = date(2026, 12, 25)
    assert _mcx(datetime.combine(xmas, time(11, 0), tzinfo=IST), cal).status() == "closed"
    assert _mcx(datetime.combine(xmas, time(17, 0), tzinfo=IST), cal).status() == "live"
    start, end = _mcx(datetime.combine(xmas, time(11, 0), tzinfo=IST), cal).session_bounds()
    assert ms_to_ist(start).time() == time(17, 0)
    assert ms_to_ist(end).time() == time(23, 30)


def test_mcx_full_holiday() -> None:
    cal = MarketCalendar(frozenset({date(2026, 10, 2)}))
    assert _mcx(datetime(2026, 10, 2, 12, 0, tzinfo=IST), cal).status() == "holiday"


def test_load_calendar_reads_closed_days_and_other_hours(tmp_path: Path) -> None:
    f = tmp_path / "mcx.txt"
    f.write_text(
        "# header\n2026-10-02  # closed\n\n2026-11-24 17:00  # evening only\n"
        "2027-01-01 09:00-17:00  # no evening session\n"
    )
    cal = load_calendar(f)
    assert cal.holidays == frozenset({date(2026, 10, 2)})
    assert cal.opens == {date(2026, 11, 24): time(17, 0), date(2027, 1, 1): time(9, 0)}
    assert cal.closes == {date(2027, 1, 1): time(17, 0)}
    assert load_calendar(tmp_path / "missing.txt") == MarketCalendar()


def test_in_session_is_the_trading_session_alone() -> None:
    """The NSE candles are built only inside the session."""
    thu = date(2026, 11, 12)
    c = _clock(datetime.combine(thu, time(12, 0), tzinfo=IST), frozenset({date(2026, 11, 13)}))

    def at(day: date, t: time) -> int:
        return int(datetime.combine(day, t, tzinfo=IST).timestamp() * 1000)

    assert not c.in_session(at(thu, time(9, 0)))  # pre-open
    assert not c.in_session(at(thu, time(9, 14, 59)))
    assert c.in_session(at(thu, time(9, 15)))
    assert c.in_session(at(thu, time(15, 29, 59)))
    assert not c.in_session(at(thu, time(15, 30)))
    assert not c.in_session(at(thu, time(21, 39)))
    assert not c.in_session(at(date(2026, 11, 13), time(11, 0)))  # a holiday
    assert not c.in_session(at(date(2026, 11, 14), time(11, 0)))  # a Saturday


def test_the_clock_states_its_hours() -> None:
    clock = MarketClock(
        market_open=time(9, 15), market_close=time(15, 30), pre_open_start=time(9, 0)
    )
    assert clock.hours_text(date(2026, 11, 12)) == "09:15 to 15:30 IST"


def test_the_next_trading_day_skips_weekends_and_holidays() -> None:
    thu = date(2026, 11, 12)
    c = _clock(datetime.combine(thu, time(10, 0), tzinfo=IST))
    assert c.next_trading_day(thu) == date(2026, 11, 13)
    assert c.next_trading_day(date(2026, 11, 13)) == date(2026, 11, 16)
    assert c.next_trading_day(date(2026, 11, 14)) == date(2026, 11, 16)
    closed = _clock(
        datetime.combine(thu, time(10, 0), tzinfo=IST),
        frozenset({date(2026, 11, 13), date(2026, 11, 16)}),
    )
    assert closed.next_trading_day(thu) == date(2026, 11, 17)


def test_shares_and_money_change_hands_only_when_the_banks_are_open() -> None:
    cal = MarketCalendar(
        holidays=frozenset({date(2026, 12, 25)}),
        opens={date(2026, 11, 8): time(14, 20), date(2026, 11, 9): time(18, 0)},
        closes={date(2026, 11, 8): time(15, 30), date(2026, 11, 9): time(19, 0)},
        banks_shut=frozenset({date(2026, 8, 26)}),
    )
    c = _mcx(datetime(2026, 8, 25, 10, 0, tzinfo=IST), cal)
    assert c.settlement_day(date(2026, 8, 24)) == date(2026, 8, 25)
    assert c.settlement_day(date(2026, 8, 25)) == date(2026, 8, 27)  # it trades on the 26th
    assert c.settlement_day(date(2026, 8, 26)) == date(2026, 8, 27)
    assert c.settlement_day(date(2026, 12, 24)) == date(2026, 12, 28)  # Christmas, a weekend
    # Diwali's sessions, on a Sunday and on a weekday evening, settle nothing
    assert c.settlement_day(date(2026, 11, 6)) == date(2026, 11, 10)


def test_a_late_open_is_a_trading_day() -> None:
    late = MarketCalendar(frozenset(), {date(2026, 11, 13): time(17, 0)})
    c = _mcx(datetime(2026, 11, 12, 23, 0, tzinfo=IST), late)
    assert c.next_trading_day(date(2026, 11, 12)) == date(2026, 11, 13)


NEW_YEAR = date(2027, 1, 1)


def test_a_day_that_closes_early() -> None:
    """MCX on 1 January: the morning session alone."""
    cal = MarketCalendar(closes={NEW_YEAR: time(17, 0)})
    c = _mcx(datetime.combine(NEW_YEAR, time(17, 0), tzinfo=IST), cal)
    assert c.status() == "closed"
    assert _mcx(datetime.combine(NEW_YEAR, time(16, 59), tzinfo=IST), cal).status() == "live"
    assert c.hours_text() == "09:00 to 17:00 IST"
    assert ms_to_ist(c.session_bounds()[1]).time() == time(17, 0)
    assert c.other_close(NEW_YEAR) == time(17, 0)
    assert c.other_close(date(2027, 1, 4)) is None
    assert c.close_time == time(23, 30)  # the usual one


def test_a_listed_close_at_the_usual_time_is_no_other_close() -> None:
    cal = MarketCalendar(opens={NEW_YEAR: time(9, 0)}, closes={NEW_YEAR: time(23, 30)})
    c = _mcx(datetime.combine(NEW_YEAR, time(10, 0), tzinfo=IST), cal)
    assert c.other_close(NEW_YEAR) is None


def test_a_special_session_opens_the_market_on_a_sunday() -> None:
    """Diwali's Muhurat session."""
    diwali = date(2026, 11, 8)
    cal = MarketCalendar(opens={diwali: time(14, 20)}, closes={diwali: time(15, 30)})
    assert _mcx(datetime.combine(diwali, time(14, 30), tzinfo=IST), cal).status() == "live"
    c = _mcx(datetime.combine(diwali, time(16, 0), tzinfo=IST), cal)
    assert c.status() == "closed"
    assert c.next_trading_day(date(2026, 11, 6)) == diwali


def test_the_clock_reads_its_calendar_afresh() -> None:
    """A list fetched while the app runs counts from then on."""
    cal = [MarketCalendar()]
    c = MarketClock(
        market_open=time(9, 0),
        market_close=time(23, 30),
        pre_open_start=time(9, 0),
        calendar=lambda: cal[0],
        source=lambda: datetime.combine(NEW_YEAR, time(18, 0), tzinfo=IST),
    )
    assert c.status() == "live"
    cal[0] = MarketCalendar(closes={NEW_YEAR: time(17, 0)})
    assert c.status() == "closed"


def test_one_clock_follows_the_day_and_the_calendar_as_they_change() -> None:
    """A clock keeps the hours of the day it was last asked about (every tick asks): another
    day's moment, and a calendar saved meanwhile, are read afresh."""
    thu, sat = date(2026, 11, 12), date(2026, 11, 14)
    at = [datetime.combine(thu, time(10, 0), tzinfo=IST)]
    calendar = [MarketCalendar()]
    clock = MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        calendar=lambda: calendar[0],
        source=lambda: at[0],
    )
    ten_thu = int(at[0].timestamp() * 1000)
    ten_sat = int(datetime.combine(sat, time(10, 0), tzinfo=IST).timestamp() * 1000)
    assert clock.status() == "live"
    assert clock.in_session(ten_thu)
    assert not clock.in_session(ten_sat)  # another day's moment, asked of the same clock
    assert clock.in_session(ten_thu)
    at[0] = datetime.combine(thu, time(9, 5), tzinfo=IST)
    assert clock.status() == "pre_open"
    at[0] = datetime.combine(sat, time(10, 0), tzinfo=IST)
    assert clock.status() == "holiday"

    at[0] = datetime.combine(thu, time(10, 0), tzinfo=IST)
    calendar[0] = MarketCalendar(frozenset({thu}))  # the day is declared a holiday
    assert clock.status() == "holiday"
    assert not clock.in_session(ten_thu)
    calendar[0] = MarketCalendar(opens={thu: time(11, 0)})  # then a late open: no pre-open
    assert clock.status() == "closed"
    assert not clock.in_session(ten_thu)
    calendar[0] = MarketCalendar(opens={sat: time(9, 15)})  # a special Saturday session
    assert clock.in_session(ten_sat)
