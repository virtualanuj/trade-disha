"""The sessions of a share's day (spec §8.16): which one a moment is in, and which day an order
placed then is for."""

from __future__ import annotations

from datetime import date, datetime, time

import pytest

from tradedisha.core.clock import IST, MarketCalendar, MarketClock, ist_to_ms
from tradedisha.core.engine.share_sessions import Phase, SessionRules, ShareDay

THURSDAY = date(2026, 12, 10)
FRIDAY = date(2026, 12, 11)
SATURDAY = date(2026, 12, 12)
MONDAY = date(2026, 12, 14)
EVENING = date(2026, 11, 8)  # a Sunday with a special session


def _ms(day: date, text: str) -> int:
    return ist_to_ms(datetime.combine(day, time.fromisoformat(text), tzinfo=IST))


def _day(*, enforced: bool = True, rules: SessionRules | None = None) -> ShareDay:
    clock = MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        calendar=MarketCalendar(
            opens={EVENING: time(18, 0)}, closes={EVENING: time(19, 0)}, holidays=frozenset()
        ),
    )
    return ShareDay(clock, lambda: rules or SessionRules(), enforced=enforced)


@pytest.mark.parametrize(
    ("at", "auctioned", "other"),
    [
        ("00:01", "overnight", "overnight"),
        ("08:59:59", "overnight", "overnight"),
        ("09:00", "opening", "opening"),
        ("09:04:59", "opening", "opening"),
        ("09:05", "opening_limits", "opening_limits"),
        ("09:07:59", "opening_limits", "opening_limits"),
        ("09:08", "opening_match", "opening_match"),
        ("09:14:59", "opening_match", "opening_match"),
        ("09:15", "open", "open"),
        ("15:29:59", "open", "open"),
        ("15:30", "closing_pause", "closed"),
        ("15:31", "closing", "closed"),
        ("15:36", "closing_limits", "closed"),
        ("15:38", "closing_match", "closed"),
        ("15:45", "closed", "closed"),
        ("15:50", "post_close", "post_close"),
        ("15:59:59", "post_close", "post_close"),
        ("16:00", "overnight", "overnight"),
        ("23:59", "overnight", "overnight"),
    ],
)
def test_the_sessions_of_a_day(at: str, auctioned: Phase, other: Phase) -> None:
    """A share outside the closing auction has nothing between the close and 15:50."""
    day, ts = _day(), _ms(THURSDAY, at)
    assert day.phase(ts, auctioned=True) == auctioned
    assert day.phase(ts, auctioned=False) == other


def test_a_day_off_is_overnight_throughout() -> None:
    day = _day()
    assert {day.phase(_ms(SATURDAY, t), auctioned=True) for t in ("09:03", "12:00", "15:55")} == {
        "overnight"
    }


@pytest.mark.parametrize(
    ("on", "at", "wanted"),
    [
        (THURSDAY, "08:00", THURSDAY),
        (THURSDAY, "09:03", THURSDAY),
        (THURSDAY, "15:55", THURSDAY),
        (THURSDAY, "16:00", FRIDAY),
        (FRIDAY, "21:00", MONDAY),
        (SATURDAY, "11:00", MONDAY),
    ],
)
def test_the_day_an_order_is_for(on: date, at: str, wanted: date) -> None:
    assert _day().order_day(_ms(on, at)) == wanted


def test_an_evening_session_has_no_opening_auction_and_a_closing_one() -> None:
    """Its sessions after the close keep their distance from it."""
    day = _day()
    assert day.phase(_ms(EVENING, "17:59"), auctioned=True) == "overnight"
    assert day.order_day(_ms(EVENING, "17:59")) == EVENING
    assert day.phase(_ms(EVENING, "18:00"), auctioned=True) == "open"
    assert day.phase(_ms(EVENING, "19:01"), auctioned=True) == "closing"
    assert day.phase(_ms(EVENING, "19:25"), auctioned=True) == "post_close"


def test_where_hours_are_not_kept_a_share_always_trades() -> None:
    day = _day(enforced=False)
    ts = _ms(SATURDAY, "03:00")
    assert day.phase(ts, auctioned=True) == "open"
    assert day.order_day(ts) == SATURDAY


def test_the_moments_a_day_turns_on() -> None:
    day = _day()
    assert day.moment(THURSDAY, "closing_matched") == _ms(THURSDAY, "15:45")
    assert day.moment(THURSDAY, "opening_market") == _ms(THURSDAY, "09:05")
    assert day.over(THURSDAY) == _ms(THURSDAY, "16:00")
    assert day.starts(THURSDAY) == _ms(THURSDAY, "09:00")
    assert day.starts(EVENING) == _ms(EVENING, "18:00")


def test_the_exchange_can_change_its_times() -> None:
    day = _day(rules=SessionRules(closing_from=5, closing_market=10, closing_entry=13))
    assert day.phase(_ms(THURSDAY, "15:34"), auctioned=True) == "closing_pause"
    assert day.phase(_ms(THURSDAY, "15:39"), auctioned=True) == "closing"
    assert day.phase(_ms(THURSDAY, "15:42"), auctioned=True) == "closing_limits"
