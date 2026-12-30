"""The portfolio's evenings as the share book writes them (spec §30.7)."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date

import pytest

from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.core.engine.trading import Price
from tradedisha.core.store.db import installed_schemas, migrate
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.faults import refused_writes
from tradedisha.testsupport.share_book import (
    FRIDAY,
    INFY,
    MONDAY,
    RELIANCE,
    THURSDAY,
    TUESDAY,
    ShareHarness,
)
from tradedisha.trade.shares.performance import PortfolioDay
from tradedisha.trade.shares.store import ShareStore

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


def held_overnight(h: ShareHarness, qty: int = 100) -> None:
    """Bought on Thursday, whose evening is written; it is Friday at 10:00, the price the same."""
    h.buy(qty)
    h.at(THURSDAY, 16, 0)
    morning(h, FRIDAY)


def morning(h: ShareHarness, day: date) -> None:
    h.at(day, 10, 0)
    h.price(999.9, 1000.0, ltp=1000.0)


def dividend(amount: float, day: date) -> CompanyEvent:
    return CompanyEvent("DIVIDEND", day, "Interim", "", amount=amount)


@pytest.mark.parametrize(("left", "cash"), [(20, 80_000.0), (0, 100_000.0)])
def test_the_cash_a_correction_brought_is_no_loss(h: ShareHarness, left: int, cash: float) -> None:
    held_overnight(h)
    h.book.correct("RELIANCE", qty=left, average=1000.0, cash=cash)
    h.at(FRIDAY, 16, 0)
    friday = evenings(h)[-1]
    [done] = h.book.store.events(("applied",))
    assert (friday.worth, friday.sold, friday.dividends) == (left * 1000.0, cash, 0.0)
    assert friday.realised == done.net  # as the bank counts it
    assert h.book.performance().pct == pytest.approx(0.0)


def test_the_cash_a_correction_cost_is_no_gain(h: ShareHarness) -> None:
    """Fifty more shares of a rights issue, paid from the bank."""
    held_overnight(h)
    h.book.correct("RELIANCE", qty=150, average=1000.0, cash=-50_000.0)
    h.at(FRIDAY, 16, 0)
    assert (evenings(h)[-1].worth, evenings(h)[-1].bought) == (150_000.0, 50_000.0)
    assert h.book.performance().pct == pytest.approx(0.0)


def test_shares_bought_and_corrected_the_same_day_were_still_paid_for(h: ShareHarness) -> None:
    """They count as held since the day before, whose evening is written."""
    held_overnight(h, 10)
    order = h.buy(100)
    charges = round(sum(x.charges for x in h.book.store.lots_of(order.id)), 2)
    h.book.correct("RELIANCE", qty=220, average=500.0)  # nothing of a split's was known
    h.quotes[KEY] = replace(h.quotes[KEY], ltp=500.0)
    h.at(FRIDAY, 16, 0)
    friday = evenings(h)[-1]
    assert (friday.worth, friday.bought) == (110_000.0, round(100_000.0 + charges, 2))
    assert h.book.performance().pct == pytest.approx(-100 * charges / (110_000.0 + charges))


def test_a_dividend_listed_late_is_in_the_evening_after(h: ShareHarness) -> None:
    held_overnight(h)
    h.at(FRIDAY, 16, 0)
    morning(h, MONDAY)
    h.book.on_events("RELIANCE", [dividend(50.0, FRIDAY)])
    h.at(MONDAY, 16, 0)
    morning(h, TUESDAY)
    h.at(TUESDAY, 16, 0)
    assert [d.dividends for d in evenings(h)] == [0.0, 0.0, 5_000.0, 0.0]  # once
    assert [round(x.pct, 6) for x in h.book.performance().points] == [0.0, 0.0, 5.0, 5.0]


def test_an_evening_written_late_leaves_a_later_days_dividend_to_that_day(h: ShareHarness) -> None:
    held_overnight(h)
    h.book.on_events("RELIANCE", [dividend(5.0, MONDAY)])
    h.quotes.clear()
    h.now = ist_ms(MONDAY, 9, 0)
    h.restart()  # Friday's close is not known yet, and Monday's dividend is done
    assert len(evenings(h)) == 1
    h.closes[(KEY, FRIDAY)] = 1000.0
    morning(h, MONDAY)
    h.at(MONDAY, 16, 0)
    assert [(d.day, d.dividends) for d in evenings(h)[1:]] == [
        ("2026-12-11", 0.0),
        ("2026-12-14", 500.0),
    ]


def test_an_evening_is_written_with_its_events_or_not_at_all(h: ShareHarness) -> None:
    h.buy(100)
    h.book.on_events("RELIANCE", [dividend(5.0, FRIDAY)])
    h.at(THURSDAY, 16, 0)
    morning(h, FRIDAY)
    with refused_writes(h.conn, "share_events"), pytest.raises(sqlite3.Error):
        h.at(FRIDAY, 16, 0)
    assert len(evenings(h)) == 1
    h.at(FRIDAY, 16, 1)
    morning(h, MONDAY)
    h.at(MONDAY, 16, 0)
    assert [d.dividends for d in evenings(h)] == [0.0, 500.0, 0.0]


def test_what_is_done_after_an_evening_is_in_the_next(h: ShareHarness) -> None:
    held_overnight(h)
    h.at(FRIDAY, 16, 0)
    h.at(FRIDAY, 20, 0)
    h.book.correct("RELIANCE", qty=20, average=1000.0, cash=80_000.0)
    morning(h, MONDAY)
    h.at(MONDAY, 16, 0)
    assert [d.sold for d in evenings(h)] == [0.0, 0.0, 80_000.0]
    assert h.book.performance().pct == pytest.approx(0.0)


def test_evenings_that_waited_for_a_correction_have_its_money_with_its_shares(
    h: ShareHarness,
) -> None:
    """The holding fell by half with no word of why, so Friday's evening waits. On Monday the
    trader buys ten more, and says that half came in cash."""
    h.buy(100)
    h.at(THURSDAY, 16, 0)
    h.recorded[KEY] = [Price(1000.0, ist_ms(THURSDAY, 15, 29), 999.9, 1000.0)]
    h.quotes.clear()
    h.now = ist_ms(FRIDAY, 9, 0)
    h.restart()
    h.at(FRIDAY, 9, 15)
    h.price(499.9, 500.0, ltp=500.0)
    h.at(FRIDAY, 16, 0)
    assert h.book.positions("DELIVERY")[0].paused is not None
    assert len(evenings(h)) == 1
    h.recorded[KEY] = [Price(500.0, ist_ms(FRIDAY, 15, 29), 499.9, 500.0)]
    h.at(MONDAY, 10, 0)
    h.price(499.9, 500.0, ltp=500.0)
    order = h.buy(10)
    paid = round(5_000.0 + sum(x.charges for x in h.book.store.lots_of(order.id)), 2)
    h.book.correct("RELIANCE", qty=110, average=500.0, cash=50_000.0)
    h.at(MONDAY, 10, 1)
    h.at(MONDAY, 16, 0)
    assert [(d.day, d.worth, d.bought, d.sold) for d in evenings(h)[1:]] == [
        ("2026-12-11", 55_000.0, paid, 50_000.0),
        ("2026-12-14", 55_000.0, 0.0, 0.0),
    ]
    assert h.book.performance().pct == pytest.approx(0.0, abs=0.1)  # the purchase's charges


def test_the_figures_add_up_over_corrections_and_events(h: ShareHarness) -> None:
    """What the shares are worth, and what came out of them less what went in, is the profit."""
    held_overnight(h)
    h.buy(20)
    h.book.correct("RELIANCE", qty=130, average=950.0, cash=-7_000.0)
    h.book.correct("INFY", qty=10, average=300.0)  # split off, given for nothing
    h.price(299.9, 300.0, ltp=300.0, terms=INFY)
    h.at(FRIDAY, 16, 0)
    morning(h, MONDAY)
    h.sell(30)
    h.book.on_events("RELIANCE", [dividend(5.0, FRIDAY)])
    h.book.correct("RELIANCE", qty=60, average=990.0, cash=39_000.0)
    h.price(299.9, 300.0, ltp=300.0, terms=INFY)
    h.at(MONDAY, 16, 0)
    p = h.book.performance()
    assert len(p.points) == 3
    charges = sum(x.charges for x in h.book.lots)  # of what is held, in no profit yet
    assert p.worth - p.put_in == pytest.approx(p.realised + p.unrealised - charges, abs=0.05)
    assert p.realised + p.dividends == pytest.approx(h.bank.summary().realised, abs=0.05)
    h.check()


def test_events_from_before_evenings_were_kept_with_them_are_not_counted_again() -> None:
    """The book as the build before left it: Friday's evening is written, with its dividend and
    without its correction's cash. Monday's dividend is done, and its evening is to come."""
    conn = sqlite3.connect(":memory:", isolation_level=None)
    migrate(conn, installed_schemas(), upto={"core": 999, "trade": 9})
    conn.execute(
        "INSERT INTO share_portfolio_days (day, worth, cost, borrowed, bought, sold, dividends,"
        " realised) VALUES ('2026-12-11', 1000, 1000, 0, 0, 0, 50, 0)"
    )
    conn.executemany(
        "INSERT INTO share_events (symbol, kind, ex_day, label, note, state, seen_ts, amount,"
        " gives, per, qty, added, gross, tax, cost)"
        " VALUES ('RELIANCE', ?, ?, '', '', ?, 0, 0, 1, 1, 10, 0, 50, 0, 0)",
        [
            ("DIVIDEND", "2026-12-11", "applied"),
            ("HAND", "2026-12-11", "applied"),
            ("DIVIDEND", "2026-12-14", "applied"),
            ("DIVIDEND", "2026-12-10", "coming"),
        ],
    )
    migrate(conn, installed_schemas())
    assert {(e.kind, e.ex_day, e.evening, e.bought) for e in ShareStore(conn).events()} == {
        ("DIVIDEND", "2026-12-11", "2026-12-11", 0.0),
        ("HAND", "2026-12-11", "2026-12-11", 0.0),
        ("DIVIDEND", "2026-12-14", None, 0.0),
        ("DIVIDEND", "2026-12-10", None, 0.0),
    }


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
