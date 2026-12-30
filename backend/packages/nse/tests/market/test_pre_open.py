"""NIFTY's pre-open on its price cards (spec §18.7)."""

from datetime import date, datetime, time

import pytest

from tradedisha.core.clock import IST, MarketCalendar, MarketClock, ist_to_ms
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.market.pre_open import PreOpen, PreOpenReading

DAY = date(2026, 12, 24)  # a Thursday
SPOT, FUT = "NSE_INDEX|Nifty 50", "NSE_FO|58875"


def at(hh: int, mm: int, ss: int = 0, day: date = DAY) -> int:
    return ist_to_ms(datetime.combine(day, time(hh, mm, ss), tzinfo=IST))


def pre_open(calendar: MarketCalendar | None = None) -> PreOpen:
    clock = MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        calendar=calendar or MarketCalendar(),
    )
    p = PreOpen(clock)
    p.follow(SPOT, spot=True)
    p.follow(FUT, spot=False)
    return p


def feed(p: PreOpen, key: str, *ticks: tuple[int, float, float | None]) -> None:
    for ts, ltp, prev in ticks:
        p.on_tick(Tick(key=key, ts=ts, ltp=ltp, close_prev=prev))


def test_the_spots_first_value_is_yesterdays_close_and_no_estimate() -> None:
    p = pre_open()
    assert p.reading(SPOT, at(9, 0)) is None  # nothing has come: nothing is said
    feed(p, SPOT, (at(9, 0), 25526.0, 25526.0))
    assert p.reading(SPOT, at(9, 0, 1)) == PreOpenReading("waiting")

    feed(p, SPOT, (at(9, 0, 2), 25979.25, None))
    assert p.reading(SPOT, at(9, 0, 2)) == PreOpenReading("estimate", 453.25, 1.78)


def test_the_spot_is_settled_once_it_has_stood_still_after_the_orders_are_in() -> None:
    p = pre_open()
    feed(p, SPOT, (at(9, 0), 25526.0, 25526.0), (at(9, 4), 25500.0, None))
    r = p.reading(SPOT, at(9, 7))
    assert r is not None
    assert r.state == "estimate"  # still for three minutes, but orders still come in

    feed(p, SPOT, (at(9, 8, 6), 25490.45, None), (at(9, 9, 0), 25490.45, None))
    assert p.reading(SPOT, at(9, 9, 5)) == PreOpenReading("estimate", -35.55, -0.14)
    assert p.reading(SPOT, at(9, 9, 6)) == PreOpenReading("settled", -35.55, -0.14)

    feed(p, SPOT, (at(9, 9, 58), 25491.0, None))  # it moves again
    r = p.reading(SPOT, at(9, 10))
    assert r is not None
    assert r.state == "estimate"


def test_an_estimate_that_passes_yesterdays_close_is_still_an_estimate() -> None:
    p = pre_open()
    feed(p, SPOT, (at(9, 0), 25526.0, 25526.0), (at(9, 4), 25500.0, None))
    feed(p, SPOT, (at(9, 5), 25526.0, None))
    assert p.reading(SPOT, at(9, 5)) == PreOpenReading("estimate", 0.0, 0.0)
    assert p.reading(SPOT, at(9, 9)) == PreOpenReading("settled", 0.0, 0.0)


def test_the_future_shows_its_last_trade_until_the_auction_gives_its_one_price() -> None:
    p = pre_open()
    # its last trade is not its previous close, which is an average
    feed(p, FUT, (at(9, 0), 25517.0, 25499.9), (at(9, 0, 1), 25517.0, 25502.2))
    assert p.reading(FUT, at(9, 5)) == PreOpenReading("waiting")
    feed(p, FUT, (at(9, 9, 14), 25475.0, None))
    assert p.reading(FUT, at(9, 9, 14)) == PreOpenReading("settled", -27.2, -0.11)


def test_a_previous_close_from_before_the_pre_open_is_the_day_befores() -> None:
    p = pre_open()
    feed(p, SPOT, (at(8, 45), 25526.0, 25465.2), (at(9, 0, 1), 25540.0, None))
    assert p.reading(SPOT, at(9, 0, 1)) is None


def test_after_the_open_it_says_how_the_day_opened_for_half_an_hour() -> None:
    p = pre_open()  # started late: it saw no pre-open
    opened = p.reading(SPOT, at(9, 20), prev_close=25526.0, day_open=25490.45)
    assert opened == PreOpenReading("opened", -35.55, -0.14)
    assert p.reading(SPOT, at(9, 44, 59), prev_close=25526.0, day_open=25490.45) is not None
    assert p.reading(SPOT, at(9, 45), prev_close=25526.0, day_open=25490.45) is None
    assert p.reading(SPOT, at(9, 20), prev_close=None, day_open=25490.45) is None
    assert p.reading(SPOT, at(9, 20), prev_close=25526.0, day_open=None) is None


@pytest.mark.parametrize(
    "calendar",
    [
        MarketCalendar(holidays=frozenset({DAY})),
        MarketCalendar(opens={DAY: time(18, 0)}, closes={DAY: time(19, 0)}),
    ],
    ids=["a holiday", "a late opening"],
)
def test_a_day_without_a_pre_open_has_none(calendar: MarketCalendar) -> None:
    p = pre_open(calendar)
    feed(p, SPOT, (at(9, 0), 25526.0, 25526.0), (at(9, 1), 25500.0, None))
    assert p.reading(SPOT, at(9, 1)) is None


def test_each_morning_starts_afresh() -> None:
    p = pre_open()
    feed(p, FUT, (at(9, 0), 25517.0, 25502.2), (at(9, 9), 25475.0, None))
    friday = date(2026, 12, 25)
    feed(p, FUT, (at(9, 0, day=friday), 25277.0, 25300.0))
    assert p.reading(FUT, at(9, 0, day=friday)) == PreOpenReading("waiting")


def test_only_a_followed_key_is_read() -> None:
    p = pre_open()
    feed(p, "NSE_FO|1", (at(9, 1), 10.0, 9.0))
    assert p.reading("NSE_FO|1", at(9, 1)) is None
