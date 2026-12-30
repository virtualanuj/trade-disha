"""Company events on the shares held (spec §30.2): dividends, splits, bonuses, what is not
understood, and news that comes late."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date

import pytest

from tradedisha.core.clock import MarketCalendar
from tradedisha.core.engine.share_book import CompanyEvent, ShareTerms
from tradedisha.core.engine.trading import Price
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.faults import refused_writes
from tradedisha.testsupport.share_book import RELIANCE, ShareHarness
from tradedisha.trade.paper_trade import PaperError

TUESDAY = date(2026, 12, 22)
WEDNESDAY = date(2026, 12, 23)  # the ex-date
THURSDAY = date(2026, 12, 24)
CHRISTMAS = date(2026, 12, 25)
MONDAY = date(2026, 12, 28)

BOSCH = ShareTerms("NSE_EQ|INE323A01026", "BOSCHLTD", "Bosch", 1.0, 1, False, 20.0)
AFTER = replace(BOSCH, key="NSE_EQ|INE323A01034")
SPLIT = CompanyEvent("SPLIT", WEDNESDAY, "Split", "Rs. 10/- to Rs. 2/-", gives=5, per=1)
BONUS = CompanyEvent("BONUS", WEDNESDAY, "Bonus", "in the ratio of 3:1", gives=4, per=1)


def dividend(amount: float, day: date = WEDNESDAY, label: str = "Final") -> CompanyEvent:
    return CompanyEvent("DIVIDEND", day, label, "", amount=amount)


@pytest.fixture
def h() -> ShareHarness:
    """Ten Bosch bought at 50,000 on Tuesday, the evening before the ex-date."""
    h = ShareHarness(calendar=MarketCalendar(holidays=frozenset({CHRISTMAS})))
    h.terms["BOSCHLTD"] = BOSCH
    h.now = ist_ms(TUESDAY, 10, 0)
    h.price(49_999.0, 50_000.0, terms=BOSCH)
    h.buy(10, symbol="BOSCHLTD")
    return h


def next_day(h: ShareHarness, day: date = WEDNESDAY, *, hour: int = 9, minute: int = 0) -> None:
    """A new session, with yesterday's last price recorded and none yet today."""
    was = h.clock.today()
    for key, q in h.quotes.items():
        h.recorded[key] = [Price(q.ltp, ist_ms(was, 15, 29), q.bid, q.ask)]
    h.quotes.clear()
    h.now = ist_ms(day, hour, minute)
    h.restart()


def split_open(h: ShareHarness, price: float = 2_500.0) -> None:
    """The first price of the ex-date, on the new ISIN."""
    h.at(h.clock.today(), 9, 15)
    h.price(price - 1, price, terms=AFTER)


def test_a_split_and_a_bonus_on_one_day_make_one_share_twenty(h: ShareHarness) -> None:
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=60_000.0, stop=40_000.0)
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    before = h.bank.summary()
    h.book.on_events("BOSCHLTD", [BONUS, SPLIT])
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.cost, held.average) == (200, 500_000.0, 2_500.0)
    assert (held.target, held.stop) == (3_000.0, 2_000.0)
    assert {x.key for x in held.lots} == {AFTER.key}
    assert h.bank.summary() == before
    split_open(h)
    [held] = h.book.positions("DELIVERY")
    assert held.gross == -200.0  # one rupee a share, not 95 %
    assert held.paused is None
    h.book.on_events("BOSCHLTD", [BONUS, SPLIT])  # read again: nothing twice
    assert h.book.positions("DELIVERY")[0].qty == 200
    h.check()


def test_bonus_shares_are_sold_only_once_they_are_listed(h: ShareHarness) -> None:
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    split_open(h)
    [held] = h.book.positions("DELIVERY")
    assert (held.sellable, held.locked) == (50, 150)
    with pytest.raises(PaperError, match="150 are bonus shares, on sale from 28/12/2026"):
        h.sell(60, symbol="BOSCHLTD")
    h.sell(50, symbol="BOSCHLTD")
    assert [(p.qty, p.locked) for p in h.book.positions("DELIVERY")] == [(150, 150)]
    next_day(h, MONDAY)
    h.at(MONDAY, 9, 15)
    h.price(2_499.0, 2_500.0, terms=AFTER)
    assert h.sell(150, symbol="BOSCHLTD").state == "filled"
    assert h.book.positions("DELIVERY") == []
    h.check()


def test_one_sale_keeps_bonus_shares_apart_from_those_they_came_from(h: ShareHarness) -> None:
    """They cost another sum in a tax return, and are held from another day (spec §30.8)."""
    next_day(h)
    h.book.on_events("BOSCHLTD", [BONUS])
    next_day(h, MONDAY)
    h.at(MONDAY, 9, 15)
    h.price(12_499.0, 12_500.0, terms=BOSCH)
    sale = h.sell(40, symbol="BOSCHLTD")
    [bonus] = [e.id for e in h.book.events()]
    lots = h.book.store.closed_lots()
    assert [(x.sale_id, x.qty, x.event_id) for x in lots] == [
        (sale.id, 10, None),
        (sale.id, 30, bonus),
    ]
    assert [x.cost for x in lots] == [125_000.0, 375_000.0]  # the holding's cost, spread
    assert [x.tax_cost for x in lots] == [500_000.0, 0.0]
    h.check()


def test_shares_bought_before_the_bonus_was_listed_are_sold_before_it(h: ShareHarness) -> None:
    """They were in the account first (spec §30.1), so a tax return counts them as sold."""
    next_day(h)
    h.book.on_events("BOSCHLTD", [BONUS])
    h.at(WEDNESDAY, 9, 15)
    h.price(12_499.0, 12_500.0, terms=BOSCH)
    h.buy(5, symbol="BOSCHLTD")
    next_day(h, MONDAY)
    h.at(MONDAY, 9, 15)
    h.price(12_499.0, 12_500.0, terms=BOSCH)
    [held] = h.book.positions("DELIVERY")
    assert [x.qty for x in held.lots] == [10, 5, 30]  # listed in the order they are sold
    h.sell(15, symbol="BOSCHLTD")
    gone = h.book.store.closed_lots()
    assert [(x.qty, x.day, x.event_id, x.tax_cost) for x in gone] == [
        (10, TUESDAY.isoformat(), None, 500_000.0),
        (5, WEDNESDAY.isoformat(), None, 62_500.0),
    ]
    [left] = h.book.store.open_lots()
    assert (left.qty, left.event_id is not None) == (30, True)
    h.check()


def test_a_stop_waits_while_a_fall_may_be_a_split_nobody_has_told_of(h: ShareHarness) -> None:
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=None, stop=45_000.0)
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    split_open(h)
    [held] = h.book.positions("DELIVERY")
    assert held.qty == 10  # not sold at a twentieth of its price
    assert held.paused is not None
    assert [e.kind for e in h.book.events()] == ["SUSPECT"]
    with pytest.raises(PaperError, match="a split or bonus"):
        h.sell(10, symbol="BOSCHLTD")
    h.at(WEDNESDAY, 9, 40)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    h.price(2_498.0, 2_499.0, terms=AFTER)
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.stop, held.paused) == (200, 2_250.0, None)
    assert "SUSPECT" not in [e.kind for e in h.book.events()]
    h.at(WEDNESDAY, 9, 50)
    h.price(2_250.0, 2_251.0, terms=AFTER)
    assert h.stored_sale().reason == "stop"
    h.check()


def test_a_price_outside_the_days_limits_is_not_acted_on(h: ShareHarness) -> None:
    """At the open the limits may still be yesterday's."""
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=None, stop=45_000.0)
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(49_000.0, 49_001.0, terms=BOSCH)
    h.price(2_499.0, 2_500.0, terms=BOSCH)  # the limits stay 10 % either side of 49,000
    assert h.book.positions("DELIVERY")[0].qty == 10
    assert h.book.events() == []


def test_the_trader_can_say_that_a_fall_was_only_a_fall(h: ShareHarness) -> None:
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=None, stop=45_000.0)
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(43_999.0, 44_000.0, terms=BOSCH)
    [doubt] = h.book.events()
    h.book.dismiss(doubt.id)
    assert h.book.positions("DELIVERY")[0].paused is None
    h.price(43_998.0, 43_999.0, terms=BOSCH)
    assert h.book.positions("DELIVERY") == []  # the stop was real
    h.check()


def test_a_usual_open_raises_no_doubt(h: ShareHarness) -> None:
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(47_999.0, 48_000.0, terms=BOSCH)  # 4 % down
    assert h.book.events() == []
    assert h.book.positions("DELIVERY")[0].paused is None


def test_a_dividend_is_paid_on_what_was_held_the_evening_before(h: ShareHarness) -> None:
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(49_999.0, 50_000.0, terms=BOSCH)
    h.buy(1, symbol="BOSCHLTD")  # too late for it
    h.sell(5, symbol="BOSCHLTD")  # sold on the day: the dividend is still ours
    before = h.bank.summary()
    h.book.on_events("BOSCHLTD", [dividend(270.0)])
    s = h.bank.summary()
    assert round(s.realised - before.realised, 2) == 2_700.0
    assert round(s.arriving - before.arriving, 2) == 2_700.0
    assert s.available == before.available  # it cannot be spent before it comes
    [e] = h.book.events()
    assert (e.kind, e.state, e.qty, e.gross, e.tax) == ("DIVIDEND", "applied", 10, 2_700.0, 0.0)
    assert e.pays_on == "2027-01-22"
    assert "DIVIDEND" in [r.kind for r in h.bank.statement()]
    h.check()
    next_day(h, date(2027, 1, 22))
    assert h.bank.summary().arriving == 0.0
    h.check()


def test_two_dividends_on_one_day_are_two_and_the_second_is_taxed(h: ShareHarness) -> None:
    next_day(h)
    h.book.on_events("BOSCHLTD", [dividend(600.0), dividend(500.0, label="Special")])
    got = h.book.events()
    assert sorted((e.gross, e.tax) for e in got) == [(5_000.0, 1_100.0), (6_000.0, 0.0)]
    h.check()


def test_an_event_known_beforehand_is_done_on_its_day_even_with_no_answer(h: ShareHarness) -> None:
    h.book.on_events("BOSCHLTD", [SPLIT])
    [e] = h.book.events()
    assert (e.state, h.book.positions("DELIVERY")[0].qty) == ("coming", 10)
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    assert h.book.positions("DELIVERY")[0].qty == 50
    assert h.book.events()[0].state == "applied"
    h.check()


def test_a_coming_event_that_is_called_off_goes(h: ShareHarness) -> None:
    h.book.on_events("BOSCHLTD", [SPLIT])
    h.book.on_events("BOSCHLTD", [replace(SPLIT, ex_day=THURSDAY)])  # put off
    assert [e.ex_day for e in h.book.events()] == ["2026-12-24"]
    h.book.on_events("BOSCHLTD", [])
    assert h.book.events() == []


def test_an_event_from_before_the_purchase_is_not_ours(h: ShareHarness) -> None:
    h.book.on_events(
        "BOSCHLTD", [dividend(270.0, date(2026, 8, 4)), replace(SPLIT, ex_day=TUESDAY)]
    )
    assert h.book.events() == []
    assert h.book.positions("DELIVERY")[0].qty == 10


def test_a_day_missed_is_caught_up(h: ShareHarness) -> None:
    h.terms["BOSCHLTD"] = AFTER
    next_day(h, MONDAY)
    [held] = h.book.positions("DELIVERY")
    assert held.paused is not None  # a new ISIN, and no word of why
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    split_open(h)
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.locked, held.paused) == (200, 0, None)
    h.check()


def test_a_fraction_of_a_share_is_paid_in_cash(h: ShareHarness) -> None:
    h.price(999.9, 1000.0)
    h.buy(5)
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    one_for_two = CompanyEvent("BONUS", WEDNESDAY, "Bonus", "1:2", gives=3, per=2)
    h.book.on_events("RELIANCE", [one_for_two])
    held = next(p for p in h.book.positions("DELIVERY") if p.symbol == "RELIANCE")
    assert held.qty == 7
    [e] = [e for e in h.book.events() if e.symbol == "RELIANCE"]
    assert (e.added, e.gross) == (2, 333.3)  # half a share at 999.9 / 1.5
    h.check()


@pytest.mark.parametrize("bought", [TUESDAY, WEDNESDAY])
def test_with_the_app_on_over_midnight_the_fraction_is_paid_at_the_last_close(
    bought: date,
) -> None:
    """The session began on Wednesday, when the last close was Tuesday's."""
    h = ShareHarness()
    h.recorded[RELIANCE.key] = [
        Price(1000.0, ist_ms(TUESDAY, 15, 29)),
        Price(1100.0, ist_ms(WEDNESDAY, 15, 29)),
    ]
    for day in (TUESDAY, WEDNESDAY):
        h.now = ist_ms(day, 8, 45)
        h.restart()
        h.at(day, 11, 0)
        h.price(999.9, 1000.0, ltp=1000.0)
        if day == bought:
            h.buy(5)
    split = CompanyEvent("SPLIT", THURSDAY, "Split", "3 for 2", gives=3, per=2)
    h.book.on_events("RELIANCE", [split])
    h.at(THURSDAY, 0, 0, 1)
    [e] = h.book.events()
    assert (e.state, e.added, e.gross) == ("applied", 2, 366.67)  # half a share at 1,100 / 1.5
    h.check()


def test_the_fraction_of_a_split_is_paid_at_the_close_its_old_isin_had(h: ShareHarness) -> None:
    h.buy(1, symbol="BOSCHLTD")
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    h.book.on_events("BOSCHLTD", [replace(SPLIT, per=2)])
    [e] = [e for e in h.book.events() if e.kind == "SPLIT"]
    assert (e.added, e.gross) == (16, 9_999.8)  # half a share at 49,999 / 2.5
    h.check()


def five_reliance() -> ShareHarness:
    """Bought at 900 on Tuesday. On Wednesday, the ex-date of a bonus of one for two, it closes
    at 600, and nothing is listed: the app was off, or knew no close to compare that with."""
    h = ShareHarness()
    h.now = ist_ms(TUESDAY, 10, 0)
    h.price(899.9, 900.0, ltp=900.0)
    h.buy(5)
    h.recorded[RELIANCE.key] = [
        Price(900.0, ist_ms(TUESDAY, 15, 29)),
        Price(600.0, ist_ms(WEDNESDAY, 15, 29)),
    ]
    h.quotes.clear()
    h.now = ist_ms(THURSDAY, 9, 0)
    h.restart()
    return h


ONE_FOR_TWO = CompanyEvent("BONUS", WEDNESDAY, "Bonus", "1:2", gives=3, per=2)


def test_the_fraction_of_a_bonus_listed_late_is_paid_at_the_close_before_it() -> None:
    h = five_reliance()
    h.book.on_events("RELIANCE", [ONE_FOR_TWO])
    [e] = h.book.events()
    assert (e.state, e.added, e.gross) == ("applied", 2, 300.0)  # half a share at 900 / 1.5
    h.check()


def test_the_fraction_is_of_the_shares_as_events_since_have_left_them() -> None:
    """A split of Thursday is done, and Wednesday's bonus is listed on Monday: 25 shares become
    37 and a half, each a fifth of what one was."""
    h = five_reliance()
    split = CompanyEvent("SPLIT", THURSDAY, "Split", "", gives=5, per=1)
    h.book.on_events("RELIANCE", [split])
    h.now = ist_ms(MONDAY, 9, 0)
    h.restart()
    h.book.on_events("RELIANCE", [split, ONE_FOR_TWO])
    bonus = next(e for e in h.book.events() if e.kind == "BONUS")
    assert (bonus.added, bonus.gross) == (12, 60.0)  # half a share at 900 / 5 / 1.5
    h.check()


def test_the_fraction_is_paid_at_the_cost_when_the_close_before_it_was_not_recorded() -> None:
    h = five_reliance()
    h.recorded[RELIANCE.key] = [
        Price(880.0, ist_ms(date(2026, 12, 21), 15, 29)),  # an older day's is no answer
        Price(600.0, ist_ms(WEDNESDAY, 15, 29)),
    ]
    h.restart()
    h.book.on_events("RELIANCE", [ONE_FOR_TWO])
    [e] = h.book.events()
    assert (e.added, e.gross) == (2, round(0.5 * 4_500.0 / 7, 2))
    h.check()


def test_shares_sold_since_have_their_fraction_at_the_close_before_the_event() -> None:
    """Sold on the ex-date, with no session having held them overnight since."""
    h = ShareHarness()
    h.now = ist_ms(TUESDAY, 10, 0)
    h.price(899.9, 900.0, ltp=900.0)
    h.buy(5)
    h.recorded[RELIANCE.key] = [Price(960.0, ist_ms(TUESDAY, 15, 29))]
    h.at(WEDNESDAY, 9, 15)
    h.price(639.9, 640.0, ltp=640.0)
    h.sell(5)
    h.now = ist_ms(WEDNESDAY, 11, 0)
    h.restart()
    h.book.on_events("RELIANCE", [ONE_FOR_TWO])
    [e] = h.book.events()
    assert (e.added, e.gross) == (2, 320.0)  # half a share at 960 / 1.5
    h.check()


@pytest.mark.parametrize(
    "event",
    [
        CompanyEvent("OTHER", WEDNESDAY, "Rights", "1:5 at Rs. 1,257"),
        CompanyEvent("SPLIT", WEDNESDAY, "Split", "Rs. 1/- to Rs. 10/-", gives=1, per=10),
    ],
)
def test_what_is_not_understood_waits_for_the_trader(h: ShareHarness, event: CompanyEvent) -> None:
    next_day(h)
    h.book.on_events("BOSCHLTD", [event])
    [e] = h.book.events()
    assert (e.state, h.book.positions("DELIVERY")[0].qty) == ("by_hand", 10)
    h.book.dismiss(e.id)
    assert h.book.events() == []
    h.book.on_events("BOSCHLTD", [event])
    assert h.book.events() == []


def test_a_demerger_is_put_right_by_hand(h: ShareHarness) -> None:
    next_day(h)
    before = h.bank.summary()
    h.book.on_events("BOSCHLTD", [CompanyEvent("OTHER", WEDNESDAY, "Demerger", "")])
    h.book.correct("BOSCHLTD", qty=10, average=40_000.0)
    h.book.correct("INFY", qty=10, average=10_000.0)
    assert [(p.symbol, p.qty, p.cost) for p in h.book.positions("DELIVERY")] == [
        ("BOSCHLTD", 10, 400_000.0),
        ("INFY", 10, 100_000.0),
    ]
    s = h.bank.summary()
    assert (s.realised, s.balance) == (before.realised, before.balance)
    assert "by_hand" not in [e.state for e in h.book.events()]
    h.check()


def test_a_rights_issue_taken_up_is_paid_from_the_bank(h: ShareHarness) -> None:
    next_day(h)
    before = h.bank.summary()
    h.book.correct("BOSCHLTD", qty=12, average=46_666.6667, cash=-60_000.0)
    s = h.bank.summary()
    assert round(before.balance - s.balance, 2) == 60_000.0
    assert abs(s.realised - before.realised) < 0.02
    with pytest.raises(PaperError, match="not enough money"):
        h.book.correct("BOSCHLTD", qty=120, average=46_666.0, cash=-6_000_000.0)
    h.check()


def test_a_company_that_is_gone_is_taken_off_with_its_loss(h: ShareHarness) -> None:
    paid = h.book.positions("DELIVERY")[0]
    del h.terms["BOSCHLTD"]
    next_day(h)
    assert h.book.events()[0].state == "by_hand"
    h.book.correct("BOSCHLTD", qty=0, average=0.0, cash=1_000.0)
    assert h.book.positions("DELIVERY") == []
    assert h.bank.summary().realised == round(1_000.0 - paid.cost - paid.charges, 2)
    h.check()


def test_a_new_symbol_is_followed_by_its_key(h: ShareHarness) -> None:
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=60_000.0, stop=None)
    del h.terms["BOSCHLTD"]
    h.terms["BOSCH"] = replace(BOSCH, symbol="BOSCH")
    next_day(h)
    [held] = h.book.positions("DELIVERY")
    assert (held.symbol, held.target) == ("BOSCH", 60_000.0)
    assert h.book.held() == ["BOSCH"]


def test_a_given_share_with_a_price_is_shown_and_sold_out_of_the_account(h: ShareHarness) -> None:
    """It was not bought today, so its sale is no intraday one."""
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(999.0, 1_000.0)
    h.book.correct("RELIANCE", qty=10, average=900.0)
    held = next(p for p in h.book.positions("DELIVERY") if p.symbol == "RELIANCE")
    assert (held.lots[0].day, held.sellable, held.gross) == ("2026-12-22", 10, 990.0)
    sale = h.sell(10)
    assert (sale.filled, sale.dp) == (10, True)
    [sold] = [x for x in h.book.store.closed_lots() if x.symbol == "RELIANCE"]
    assert not sold.intraday
    h.check()


def test_shares_bought_today_can_be_corrected_and_sold(h: ShareHarness) -> None:
    [held] = h.book.positions("DELIVERY")
    h.book.correct("BOSCHLTD", qty=5, average=60_000.0)
    [after] = h.book.positions("DELIVERY")
    assert (after.qty, after.cost, after.charges) == (5, 300_000.0, held.charges)
    sale = h.sell(5, symbol="BOSCHLTD")
    assert (sale.left, sale.netted, sale.dp) == (0, 0.0, True)
    h.check()


def test_a_split_listed_after_a_correction_is_not_done_twice(h: ShareHarness) -> None:
    """The trader may have put it right already: they are asked."""
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    split_open(h)
    h.book.correct("BOSCHLTD", qty=200, average=2_500.0)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS, dividend(1.0)])
    assert h.book.positions("DELIVERY")[0].qty == 200
    waits = [e for e in h.book.events() if e.state == "by_hand"]
    assert {e.kind for e in waits} == {"SPLIT", "BONUS"}
    assert all(e.note.startswith("you corrected this holding since") for e in waits)
    assert [e.state for e in h.book.events() if e.kind == "DIVIDEND"] == ["applied"]
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    for e in waits:
        h.book.dismiss(e.id)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    assert h.book.positions("DELIVERY")[0].qty == 200
    assert "by_hand" not in {e.state for e in h.book.events()}


def test_a_correction_waits_for_the_orders(h: ShareHarness) -> None:
    h.price(49_999.0, 50_000.0, terms=BOSCH)
    h.sell(5, 54_000.0, symbol="BOSCHLTD")
    with pytest.raises(PaperError, match="withdraw"):
        h.book.correct("BOSCHLTD", qty=10, average=40_000.0)


def test_shares_to_ask_about(h: ShareHarness) -> None:
    assert h.book.to_ask() == ["BOSCHLTD"]
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(49_999.0, 50_000.0, terms=BOSCH)
    h.sell(10, symbol="BOSCHLTD")
    assert h.book.to_ask() == ["BOSCHLTD"]  # today's event may still come
    replayed = ShareHarness(conn=h.conn, replay=True)
    assert replayed.book.to_ask() == []


def test_an_intraday_share_bought_the_day_before_is_not_entitled(h: ShareHarness) -> None:
    h.price(999.9, 1000.0, terms=RELIANCE)
    h.buy(10, product="INTRADAY")
    h.at(TUESDAY, 15, 20)
    next_day(h)
    h.book.on_events("RELIANCE", [dividend(5.0)])
    assert h.book.events() == []


def test_a_dividend_on_the_day_of_a_split_is_on_the_shares_as_they_were(h: ShareHarness) -> None:
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    h.book.on_events("BOSCHLTD", [SPLIT, dividend(100.0)])
    paid = next(e for e in h.book.events() if e.kind == "DIVIDEND")
    assert (paid.qty, paid.gross) == (10, 1_000.0)


def test_a_doubt_nobody_settled_stays_the_next_day(h: ShareHarness) -> None:
    """By then the prices agree with each other, but not with what is held."""
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=None, stop=45_000.0)
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(2_499.0, 2_500.0, terms=BOSCH)
    assert h.book.in_doubt() == ["BOSCHLTD"]
    next_day(h, THURSDAY)
    h.at(THURSDAY, 9, 15)
    h.price(2_498.0, 2_499.0, terms=BOSCH)
    assert h.book.in_doubt() == ["BOSCHLTD"]
    assert h.book.positions("DELIVERY")[0].qty == 10


def test_the_days_change_is_counted_from_the_close_as_it_would_have_been(h: ShareHarness) -> None:
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    split_open(h)
    for close in (49_980.0, 2_499.0):  # as the feed may give it: before the split, or after
        h.quotes[AFTER.key] = replace(h.quotes[AFTER.key], prev_close=close, ltp=2_510.0)
        [held] = h.book.positions("DELIVERY")
        assert held.day_gross == 0.0  # a buyer pays 2,499


# -- news that comes after the ex-date ---------------------------------------------------------


def levels(h: ShareHarness) -> tuple[float | None, float | None]:
    [held] = h.book.positions("DELIVERY")
    return held.target, held.stop


def test_levels_set_since_the_ex_date_are_not_divided_again(h: ShareHarness) -> None:
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    split_open(h)
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=2_700.0, stop=2_300.0)
    h.at(WEDNESDAY, 9, 40)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    assert levels(h) == (2_700.0, 2_300.0)
    h.price(2_498.0, 2_499.0, terms=AFTER)
    assert h.book.positions("DELIVERY")[0].qty == 200  # not sold at a "target" of 135
    h.check()


def test_a_stop_moved_on_the_ex_date_leaves_the_target_to_be_divided(h: ShareHarness) -> None:
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=60_000.0, stop=40_000.0)
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    split_open(h)
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=60_000.0, stop=2_300.0)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    assert levels(h) == (3_000.0, 2_300.0)


def test_shares_bought_again_on_the_ex_date_keep_their_levels(h: ShareHarness) -> None:
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    split_open(h)
    [doubt] = h.book.events()
    h.book.dismiss(doubt.id)
    h.sell(10, symbol="BOSCHLTD")
    h.buy(50, symbol="BOSCHLTD", target=2_700.0, stop=2_300.0)
    h.at(WEDNESDAY, 9, 40)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])  # the ten sold were entitled
    assert levels(h) == (2_700.0, 2_300.0)
    h.price(2_498.0, 2_499.0, terms=AFTER)
    assert [o.reason for o in h.book.store.orders() if o.side == "SELL"] == ["hand"]


def test_levels_from_before_their_day_was_kept_are_divided(h: ShareHarness) -> None:
    h.book.set_levels("BOSCHLTD", "DELIVERY", target=60_000.0, stop=40_000.0)
    h.conn.execute("UPDATE share_levels SET target_day = NULL, stop_day = NULL")
    h.terms["BOSCHLTD"] = AFTER
    next_day(h)
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    assert levels(h) == (3_000.0, 2_000.0)


def test_paying_a_loan_off_keeps_the_day_each_level_was_set() -> None:
    h = ShareHarness()
    h.terms["BOSCHLTD"] = replace(BOSCH, mtf_pct=25.0)
    h.now = ist_ms(TUESDAY, 10, 0)
    h.price(49_999.0, 50_000.0, terms=BOSCH)
    h.buy(10, symbol="BOSCHLTD", product="MTF", target=60_000.0, stop=45_000.0)
    h.terms["BOSCHLTD"] = replace(AFTER, mtf_pct=25.0)
    next_day(h)
    split_open(h)
    h.book.set_levels("BOSCHLTD", "MTF", target=60_000.0, stop=2_300.0)
    h.book.pay_off("BOSCHLTD")
    h.book.on_events("BOSCHLTD", [SPLIT, BONUS])
    assert levels(h) == (3_000.0, 2_300.0)


@pytest.mark.parametrize(
    "since",
    [
        [SPLIT, BONUS],  # on the dividend's own day, which is paid before them
        [replace(SPLIT, ex_day=THURSDAY), replace(BONUS, ex_day=THURSDAY)],
        [replace(BONUS, ex_day=THURSDAY, gives=3, per=2)],  # 11 shares became 16
    ],
)
def test_a_dividend_listed_after_a_split_is_on_the_shares_as_they_were(
    h: ShareHarness, since: list[CompanyEvent]
) -> None:
    h.buy(1, symbol="BOSCHLTD")
    next_day(h, THURSDAY)
    h.book.on_events("BOSCHLTD", since)
    h.book.on_events("BOSCHLTD", [*since, dividend(100.0)])
    [paid] = [e for e in h.book.events() if e.kind == "DIVIDEND"]
    assert (paid.qty, paid.gross) == (11, 1_100.0)
    h.check()


def test_a_dividend_after_a_split_is_on_the_shares_it_made(h: ShareHarness) -> None:
    next_day(h, THURSDAY)
    h.book.on_events("BOSCHLTD", [SPLIT])
    h.book.on_events("BOSCHLTD", [SPLIT, dividend(10.0, THURSDAY)])
    [paid] = [e for e in h.book.events() if e.kind == "DIVIDEND"]
    assert (paid.qty, paid.gross) == (50, 500.0)


def test_shares_sold_before_the_split_were_never_split(h: ShareHarness) -> None:
    next_day(h)
    h.at(WEDNESDAY, 9, 30)
    h.price(50_000.0, 50_001.0, terms=BOSCH)
    h.sell(4, symbol="BOSCHLTD")
    next_day(h, THURSDAY)
    split = replace(SPLIT, ex_day=THURSDAY)
    h.book.on_events("BOSCHLTD", [split])
    h.book.on_events("BOSCHLTD", [split, dividend(100.0)])
    [paid] = [e for e in h.book.events() if e.kind == "DIVIDEND"]
    assert (paid.qty, paid.gross) == (10, 1_000.0)
    h.check()


def test_an_event_that_cannot_be_written_leaves_those_before_it_done_once(
    h: ShareHarness,
) -> None:
    h.book.on_events("BOSCHLTD", [SPLIT, dividend(270.0)])
    h.terms["BOSCHLTD"] = AFTER
    before = h.bank.summary().realised
    # the dividend is paid and kept; the split's lots are refused
    with refused_writes(h.conn, "share_lots"), pytest.raises(sqlite3.Error):
        h.at(WEDNESDAY, 9, 0)
    h.at(WEDNESDAY, 9, 1)  # the split is tried again, the dividend is not
    assert h.book.positions("DELIVERY")[0].qty == 50
    assert round(h.bank.summary().realised - before, 2) == 2_700.0
    h.check()


def test_a_sale_by_hand_waits_while_the_price_is_outside_the_days_limits(h: ShareHarness) -> None:
    next_day(h)
    h.at(WEDNESDAY, 9, 15)
    h.price(49_999.0, 50_000.0, terms=BOSCH)
    h.price(39_999.0, 40_000.0, terms=BOSCH)  # a fifth down: the limits are still yesterday's
    o = h.sell(10, symbol="BOSCHLTD")
    assert (o.state, o.filled) == ("open", 0)  # left alone, as its stop would be
    h.price(49_999.0, 50_000.0, terms=BOSCH)
    assert (h.stored(o).state, h.stored(o).filled) == ("filled", 10)
    h.check()
