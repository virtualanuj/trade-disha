"""The portfolio's evenings as the share book writes them (spec §30.7)."""

from __future__ import annotations

import pytest

from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.core.engine.trading import Price
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.share_book import (
    FRIDAY,
    MONDAY,
    RELIANCE,
    THURSDAY,
    TUESDAY,
    ShareHarness,
)
from tradedisha.trade.shares.performance import PortfolioDay

KEY = RELIANCE.key


@pytest.fixture
def h() -> ShareHarness:
    """Reliance at 999.9 to 1,000 on a Thursday at 10:00."""
    h = ShareHarness()
    h.price(999.9, 1000.0, ltp=1000.0)
    return h


def evenings(h: ShareHarness) -> list[PortfolioDay]:
    return h.book.store.portfolio_days()


def test_an_evening_is_written_once_when_the_day_is_over(h: ShareHarness) -> None:
    order = h.buy(10)
    h.price(1009.9, 1010.0, ltp=1010.0)
    h.at(THURSDAY, 15, 59)
    assert evenings(h) == []
    h.at(THURSDAY, 16, 0)
    [day] = evenings(h)
    charges = round(sum(x.charges for x in h.book.store.lots_of(order.id)), 2)
    assert day == PortfolioDay(
        day="2026-12-10",
        worth=10_100.0,
        cost=10_000.0,
        borrowed=0.0,
        bought=round(10_000.0 + charges, 2),
        sold=0.0,
        dividends=0.0,
        realised=0.0,
        benchmark=None,
    )
    h.at(THURSDAY, 16, 5)
    h.at(FRIDAY, 9, 0)
    assert evenings(h) == [day]


def test_the_next_evenings_carry_the_sales_and_the_dividends(h: ShareHarness) -> None:
    h.buy(10)
    h.book.on_events("RELIANCE", [CompanyEvent("DIVIDEND", FRIDAY, "Interim", "", amount=5.0)])
    h.at(THURSDAY, 16, 0)
    h.at(FRIDAY, 10, 0)
    h.price(1019.9, 1020.0, ltp=1020.0)
    sale = h.sell(4)
    h.at(FRIDAY, 16, 0)
    [_, friday] = evenings(h)
    [sold] = h.book.store.lots_of(h.stored(sale).id) or h.book.store.closed_lots()
    assert friday.worth == 6 * 1020.0
    assert friday.cost == 6_000.0
    assert friday.dividends == 50.0  # on the ten held the evening before
    assert friday.sold == round(4 * 1019.9 - sold.sale_charges, 2)
    assert friday.realised == sold.net
    assert friday.bought == 0.0
    p = h.book.performance()
    assert [x.day for x in p.points] == ["2026-12-10", "2026-12-11"]
    assert p.points[0].pct == 0.0  # the first evening: where the line starts
    grown = (friday.worth + friday.sold + 50.0) / 10_000.0
    assert p.pct == pytest.approx(100 * (grown - 1))


def test_evenings_missed_are_written_at_the_next_start_from_the_daily_closes(
    h: ShareHarness,
) -> None:
    h.buy(10)
    h.at(THURSDAY, 16, 0)
    h.quotes.clear()
    h.closes[(KEY, FRIDAY)] = 1030.0
    h.closes[(KEY, MONDAY)] = 990.0
    h.now = ist_ms(TUESDAY, 10, 0)
    h.restart()
    assert [(d.day, d.worth) for d in evenings(h)] == [
        ("2026-12-10", 10_000.0),
        ("2026-12-11", 10_300.0),
        ("2026-12-14", 9_900.0),
    ]


def test_an_evening_without_its_closing_price_waits_and_keeps_the_later_ones_waiting(
    h: ShareHarness,
) -> None:
    h.buy(10)
    h.at(THURSDAY, 16, 0)
    h.quotes.clear()
    h.closes[(KEY, MONDAY)] = 990.0
    h.now = ist_ms(TUESDAY, 10, 0)
    h.restart()
    assert len(evenings(h)) == 1  # Friday's is not known, so Monday's waits too
    h.closes[(KEY, FRIDAY)] = 1030.0
    h.at(TUESDAY, 10, 0, 30)
    assert len(evenings(h)) == 1  # asked again only a minute on
    h.at(TUESDAY, 10, 1)
    assert [d.worth for d in evenings(h)] == [10_000.0, 10_300.0, 9_900.0]


def test_a_missed_evening_takes_the_days_last_recorded_price_first(h: ShareHarness) -> None:
    h.buy(10)
    h.at(THURSDAY, 16, 0)
    h.recorded[KEY] = [Price(1040.0, ist_ms(FRIDAY, 15, 29), 1039.9, 1040.0)]
    h.closes[(KEY, FRIDAY)] = 1.0  # not looked at
    h.quotes.clear()
    h.now = ist_ms(MONDAY, 10, 0)
    h.restart()
    assert [d.worth for d in evenings(h)] == [10_000.0, 10_400.0]


def test_the_record_begins_with_the_first_shares_kept(h: ShareHarness) -> None:
    h.at(THURSDAY, 16, 0)
    assert evenings(h) == []  # nothing held
    h.at(FRIDAY, 10, 0)
    h.price(999.9, 1000.0, ltp=1000.0)
    h.buy(10, product="INTRADAY")
    h.sell(10, product="INTRADAY")
    h.at(FRIDAY, 16, 0)
    assert evenings(h) == []  # intraday shares are no part of it
    h.at(MONDAY, 10, 0)
    h.price(999.9, 1000.0, ltp=1000.0)
    h.buy(10)
    h.at(MONDAY, 16, 0)
    assert [d.day for d in evenings(h)] == ["2026-12-14"]


def test_shares_bought_with_borrowed_money_count_in_full_and_say_what_is_owed(
    h: ShareHarness,
) -> None:
    h.buy(100, product="MTF")
    h.at(THURSDAY, 16, 0)
    [day] = evenings(h)
    assert (day.worth, day.cost, day.borrowed) == (100_000.0, 100_000.0, 75_000.0)


def test_the_index_close_is_put_in_when_it_is_known(h: ShareHarness) -> None:
    h.buy(10)
    h.at(THURSDAY, 16, 0)
    assert evenings(h)[0].benchmark is None
    h.benchmarks[THURSDAY] = 25_000.0
    h.at(THURSDAY, 16, 1)
    assert evenings(h)[0].benchmark == 25_000.0
    h.benchmarks[THURSDAY] = 1.0  # a close once written stays
    h.benchmarks[FRIDAY] = 25_250.0
    h.at(FRIDAY, 10, 0)
    h.price(999.9, 1000.0, ltp=1000.0)
    h.at(FRIDAY, 16, 0)
    assert [d.benchmark for d in evenings(h)] == [25_000.0, 25_250.0]
    assert h.book.performance().benchmark_pct == pytest.approx(1.0)


def test_a_split_the_next_morning_leaves_the_evening_as_the_shares_were(h: ShareHarness) -> None:
    h.buy(10)
    h.book.on_events("RELIANCE", [CompanyEvent("SPLIT", FRIDAY, "Split", "", gives=5, per=1)])
    h.recorded[KEY] = [Price(1000.0, h.now, 999.9, 1000.0)]
    h.closes[(KEY, THURSDAY)] = 200.0  # the broker has restated its days already
    h.quotes.clear()
    h.now = ist_ms(FRIDAY, 9, 0)
    h.restart()  # Thursday's evening was missed
    [day] = evenings(h)
    assert (day.day, day.worth) == ("2026-12-10", 10_000.0)
    assert sum(x.qty for x in h.book.lots) == 50


def test_an_evening_written_after_a_split_is_priced_in_the_new_shares(h: ShareHarness) -> None:
    h.buy(10)
    h.at(THURSDAY, 16, 0)
    h.book.on_events("RELIANCE", [CompanyEvent("SPLIT", MONDAY, "Split", "", gives=5, per=1)])
    h.recorded[KEY] = [Price(1010.0, ist_ms(FRIDAY, 15, 29), 1009.9, 1010.0)]
    h.quotes.clear()
    h.now = ist_ms(MONDAY, 9, 0)
    h.restart()  # Friday's evening was missed, and Monday's split is done at once
    assert [d.day for d in evenings(h)] == ["2026-12-10", "2026-12-11"]
    assert evenings(h)[1].worth == 10_100.0  # written before the split was done


def test_a_replay_writes_no_evening() -> None:
    h = ShareHarness(replay=True)
    h.price(999.9, 1000.0, ltp=1000.0)
    h.buy(10, product="INTRADAY")
    h.at(THURSDAY, 16, 0)
    assert evenings(h) == []


def test_a_range_is_measured_from_the_evening_before_it(h: ShareHarness) -> None:
    h.buy(10)
    h.at(THURSDAY, 16, 0)
    h.at(FRIDAY, 10, 0)
    h.price(1049.9, 1050.0, ltp=1050.0)
    h.at(FRIDAY, 16, 0)
    p = h.book.performance("2026-12-11", "2026-12-11")
    assert [x.day for x in p.points] == ["2026-12-11"]
    assert p.pct == pytest.approx(5.0)
    assert h.book.performance("2027-01-01").points == []
