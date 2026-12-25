"""Shares bought with borrowed money (spec §8.15): the loan, its interest, the margin worked out
every evening, the call for more, the sale when it is not met, and paying the loan off."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.core.engine.trading import Price
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.share_book import (
    FRIDAY,
    INFY,
    MONDAY,
    RELIANCE,
    THURSDAY,
    TUESDAY,
    ShareHarness,
)
from tradedisha.trade.paper_trade import PaperError
from tradedisha.trade.shares.funding import interest_for, margin_for, too_far
from tradedisha.trade.shares.positions import Position

NEXT_THURSDAY = date(2026, 12, 17)


@pytest.fixture
def h() -> ShareHarness:
    """Reliance at 999.9 to 1,000 on a Thursday at 10:00: a quarter of it is the trader's."""
    h = ShareHarness()
    h.price(999.9, 1000.0, ltp=1000.0)
    return h


def funded(h: ShareHarness) -> Position:
    [p] = h.book.positions("MTF")
    return p


def kinds(h: ShareHarness) -> list[str]:
    return [m.kind for m in h.book.store.moves()]


# -- the sums ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("borrowed", "a_day"),
    [(0.0, 0.0), (0.01, 20.0), (40_000.0, 20.0), (40_000.01, 40.0), (70_000.0, 40.0)],
)
def test_interest_is_for_each_slab_begun(borrowed: float, a_day: float) -> None:
    assert interest_for(borrowed, slab=40_000, each=20) == a_day


@pytest.mark.parametrize(
    ("value", "margin"),
    [
        (100_000.0, 25_000.0),  # as bought
        (110_000.0, 25_000.0),  # a gain frees nothing
        (90_000.0, 32_500.0),  # the loss of 10,000, and a quarter of what is left
    ],
)
def test_the_margin_covers_the_loss_and_its_share_of_the_value(value: float, margin: float) -> None:
    assert margin_for(cost=100_000, value=value, borrowed=75_000, pct=25) == margin


def test_a_higher_percentage_asks_for_more() -> None:
    assert margin_for(cost=100_000, value=100_000, borrowed=75_000, pct=40) == 40_000


def test_the_loss_a_position_may_reach() -> None:
    assert not too_far(cost=100_000, value=82_500, margin=25_000, limit_pct=70)
    assert too_far(cost=100_000, value=82_499, margin=25_000, limit_pct=70)


# -- buying ------------------------------------------------------------------------------


def test_a_part_is_the_traders_and_the_rest_is_borrowed(h: ShareHarness) -> None:
    o = h.buy(100, product="MTF")
    lines = o.charges()
    assert (lines.brokerage, lines.tax, lines.stamp, lines.pledge) == (20.0, 100.0, 15.0, 20.0)
    p = funded(h)
    assert (p.qty, p.margin, p.borrowed) == (100, 25_000.0, 75_000.0)
    assert (h.book.positions("DELIVERY"), h.book.positions("INTRADAY")) == ([], [])
    s = h.bank.summary()
    assert (s.blocked, s.borrowed, s.shares_at_cost) == (25_000.0, 75_000.0, 0.0)
    assert s.balance == round(1_000_000 - o.charged, 2)
    h.check()


def test_the_ticket_shows_the_loan_and_what_it_costs_a_day(h: ShareHarness) -> None:
    q = h.book.quote(h.request("BUY", 100, product="MTF"))
    assert (q.mtf_pct, q.no_mtf, q.borrowed, q.interest) == (25.0, None, 75_000.0, 40.0)
    assert q.charges is not None
    assert q.needed == round(25_000 + q.charges.total, 2)
    h.buy(100, product="MTF")  # 75,000 borrowed leaves 5,000 of the second slab
    q = h.book.quote(h.request("BUY", 5, product="MTF"))
    assert (q.borrowed, q.interest) == (3_750.0, 0.0)


def test_a_waiting_order_keeps_only_the_traders_part_free(h: ShareHarness) -> None:
    o = h.buy(100, 990.0, product="MTF")
    assert 24_750 < h.bank.summary().on_orders == o.reserved < 25_000


def test_the_pledge_is_once_a_day_for_a_share(h: ShareHarness) -> None:
    assert h.buy(10, product="MTF").charges().pledge == 20.0
    assert h.buy(10, product="MTF").charges().pledge == 0.0
    h.check()


def test_who_cannot_be_bought_with_borrowed_money(h: ShareHarness) -> None:
    h.price(1500.0, 1500.1, terms=INFY)
    with pytest.raises(PaperError, match="no margin funding in INFY: not on the list"):
        h.buy(10, product="MTF", symbol="INFY")
    with pytest.raises(PaperError, match="no RELIANCE is held"):
        h.sell(10, product="MTF")


def test_a_replay_borrows_nothing() -> None:
    h = ShareHarness(replay=True)
    h.price(999.9, 1000.0)
    with pytest.raises(PaperError, match="only be traded intraday"):
        h.buy(10, product="MTF")


# -- selling -----------------------------------------------------------------------------


@pytest.mark.parametrize("price", [1100.0, 950.0])
def test_a_sale_repays_the_loan_and_the_rest_arrives(h: ShareHarness, price: float) -> None:
    h.buy(100, product="MTF")
    h.at(MONDAY, 10, 0)
    before = h.bank.summary()
    h.price(price, price + 0.1)
    held = funded(h)
    sale = h.sell(100, product="MTF")
    assert h.book.positions("MTF") == []
    s = h.bank.summary()
    assert (s.blocked, s.borrowed) == (0.0, 0.0)
    assert s.arriving == round(100 * price - 75_000 - sale.charged, 2)
    assert s.balance == round(before.balance - before.blocked, 2)
    assert s.available == before.available  # it can be used once it has arrived
    assert (sale.charges().dp, sale.charges().pledge) == (20.0, 20.0)
    [lot] = h.book.store.closed_lots()
    assert held.net == lot.net  # as it was shown before the sale
    h.check()
    h.at(TUESDAY, 10, 0)
    assert h.bank.summary().arriving == 0.0
    h.check()


def test_a_loss_past_the_margin_is_paid_at_once(h: ShareHarness) -> None:
    bought = h.buy(100, product="MTF")
    h.at(FRIDAY, 10, 0)
    h.price(700.0, 700.1)  # opens far below, and is sold there
    s = h.bank.summary()
    assert (s.arriving, s.blocked) == (0.0, 0.0)
    charged = bought.charged + h.stored_sale().charged
    assert s.balance == round(1_000_000 - 30_000 - charged, 2)
    h.check()


def test_sold_the_same_day_there_was_no_loan(h: ShareHarness) -> None:
    o = h.buy(100, product="MTF")
    h.price(1010.0, 1010.1)
    sale = h.sell(100, product="MTF")
    assert (h.stored(o).charges().pledge, sale.charges().pledge) == (0.0, 0.0)
    assert (sale.charges().dp, sale.charges().tax) == (0.0, 25.25)  # as intraday
    s = h.bank.summary()
    assert (s.blocked, s.arriving) == (0.0, 1000.0)
    h.at(TUESDAY, 16, 0)
    assert "INTEREST" not in kinds(h)
    h.check()


def test_a_part_sold_repays_its_part(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.at(FRIDAY, 10, 0)
    h.price(1000.0, 1000.1)
    h.sell(40, product="MTF")
    p = funded(h)
    assert (p.qty, p.margin, p.borrowed) == (60, 15_000.0, 45_000.0)
    h.check()


def test_a_target_sells_them(h: ShareHarness) -> None:
    h.buy(100, product="MTF", target=1020.0, stop=980.0)
    h.price(1020.0, 1020.1)
    assert h.book.positions("MTF") == []
    assert h.book.store.closed_lots()[0].reason == "target"
    h.check()


# -- interest ----------------------------------------------------------------------------


def test_interest_runs_from_settlement_to_settlement(h: ShareHarness) -> None:
    h.buy(100, product="MTF")  # settles on Friday
    h.at(THURSDAY, 16, 0)
    assert "INTEREST" not in kinds(h)
    h.at(FRIDAY, 16, 0)
    assert funded(h).interest == 40.0
    h.at(MONDAY, 10, 0)  # Saturday and Sunday count
    h.price(1000.0, 1000.1)
    assert funded(h).interest == 120.0
    h.sell(100, product="MTF")  # is paid on Tuesday
    h.at(MONDAY, 16, 0)
    h.at(TUESDAY, 16, 0)
    [lot] = h.book.store.closed_lots()
    assert lot.interest == 160.0
    assert lot.net == round(lot.gross - lot.charges - lot.sale_charges - 160.0, 2)
    assert [m.cash for m in h.book.store.moves() if m.kind == "INTEREST"] == [-40.0] * 4
    h.check()


def test_the_slabs_are_of_everything_borrowed(h: ShareHarness) -> None:
    h.terms["INFY"] = replace(INFY, mtf_pct=50.0, no_mtf=None)
    h.price(999.9, 1000.0, terms=INFY)
    h.buy(20, product="MTF")  # 15,000 borrowed
    h.buy(40, product="MTF", symbol="INFY")  # 20,000: together one slab
    h.at(FRIDAY, 16, 0)
    assert {p.symbol: p.interest for p in h.book.positions("MTF")} == {
        "INFY": 11.43,
        "RELIANCE": 8.57,
    }
    h.check()


def test_days_the_app_was_off_are_charged_once(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.now += 5 * 86_400_000  # Tuesday 10:00
    h.restart()
    h.restart()
    assert funded(h).interest == 160.0  # Friday to Monday
    h.check()


# -- the evening ---------------------------------------------------------------------------


def test_each_evening_a_loss_asks_for_more_and_a_rise_frees_it(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.price(949.9, 950.0, ltp=950.0)
    h.at(THURSDAY, 15, 59)
    assert funded(h).margin == 25_000.0
    h.at(THURSDAY, 16, 0)
    assert funded(h).margin == 28_750.0  # the loss of 5,000, and a quarter of 95,000
    assert kinds(h)[-1] == "TOPUP"
    h.check()
    h.at(FRIDAY, 10, 0)
    h.price(979.9, 980.0, ltp=980.0)
    h.at(FRIDAY, 16, 0)
    assert funded(h).margin == 26_500.0
    h.at(MONDAY, 10, 0)
    h.price(1049.9, 1050.0, ltp=1050.0)
    h.at(MONDAY, 16, 0)
    assert funded(h).margin == 25_000.0  # never less than what was put in
    h.at(MONDAY, 16, 1)
    assert kinds(h).count("TOPUP") == 3
    h.check()


def test_an_evening_missed_is_done_at_its_closing_price(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.recorded[RELIANCE.key] = [Price(960.0, h.now, 959.9, 960.0)]
    h.quotes.clear()
    h.now += 86_400_000
    h.restart()
    assert funded(h).margin == 28_000.0
    h.check()


def test_without_a_closing_price_it_waits_for_one(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.quotes.clear()
    h.now += 86_400_000
    h.restart()
    assert funded(h).margin == 25_000.0
    h.price(959.9, 960.0, ltp=960.0)
    h.at(FRIDAY, 10, 1)
    assert funded(h).margin == 28_000.0
    h.check()


# -- a call that is not met ------------------------------------------------------------------


@pytest.fixture
def poor() -> ShareHarness:
    """₹26,000 in the bank, all but some hundreds of it behind 100 Reliance, which closed on
    Thursday at 950: ₹3,750 more is wanted."""
    h = ShareHarness(balance=26_000.0)
    h.price(999.9, 1000.0, ltp=1000.0)
    h.buy(100, product="MTF")
    h.price(949.9, 950.0, ltp=950.0)
    h.at(THURSDAY, 16, 0)
    return h


def test_what_the_bank_cannot_give_is_called_for(poor: ShareHarness) -> None:
    p = funded(poor)
    assert poor.bank.summary().available == 0.0  # it gave what it had
    assert p.call_due == "2026-12-17"  # five trading days
    assert p.call_short == round(28_750 - p.margin, 2) > 2_500
    poor.check()


def test_money_put_in_meets_the_call(poor: ShareHarness) -> None:
    poor.params.bank.opening_balance = 40_000.0
    poor.at(FRIDAY, 10, 0)
    p = funded(poor)
    assert (p.margin, p.call_due, p.call_short) == (28_750.0, None, 0.0)
    poor.check()


def test_a_price_that_recovers_ends_the_call(poor: ShareHarness) -> None:
    poor.at(FRIDAY, 10, 0)
    poor.price(999.9, 1000.0, ltp=1000.0)
    poor.at(FRIDAY, 10, 1)
    assert funded(poor).call_due is None
    poor.check()


def test_a_call_not_met_sells_them_on_its_last_day(poor: ShareHarness) -> None:
    for day in (FRIDAY, MONDAY, TUESDAY, date(2026, 12, 16)):
        poor.at(day, 16, 0)
        assert funded(poor).call_due == "2026-12-17"  # a later evening gives no more time
    poor.at(NEXT_THURSDAY, 15, 19)
    poor.price(949.9, 950.0, ltp=950.0)
    assert poor.book.positions("MTF")
    poor.at(NEXT_THURSDAY, 15, 20)
    assert poor.book.positions("MTF") == []
    sale = poor.stored_sale()
    assert (sale.reason, sale.charges().square_off) == ("margin_call", 50.0)
    poor.check()


def test_a_call_past_its_day_sells_at_the_first_chance(poor: ShareHarness) -> None:
    poor.quotes.clear()
    poor.now = ist_ms(date(2026, 12, 21), 10, 0)  # the app was off until then
    poor.restart()
    assert poor.book.positions("MTF")
    poor.price(949.9, 950.0, ltp=950.0)
    poor.book.tick(poor.now)
    assert poor.book.positions("MTF") == []
    poor.check()


def test_a_loss_of_most_of_the_margin_sells_at_once(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.price(824.9, 825.1, ltp=825.0)
    assert funded(h).qty == 100
    h.price(824.8, 825.0, ltp=824.9)
    assert h.book.positions("MTF") == []
    [lot] = h.book.store.closed_lots()
    assert (lot.reason, lot.sold_price) == ("margin_call", 824.8)
    h.check()


def test_with_no_buyer_the_forced_sale_waits(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.price(0.0, 820.0, ltp=820.0)
    assert funded(h).qty == 100
    assert [o.reason for o in h.book.orders.values()] == ["margin_call"]
    h.price(819.0, 820.0, ltp=820.0)
    assert h.book.positions("MTF") == []
    h.check()


def test_the_forced_sale_is_not_the_traders_to_change(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.price(0.0, 820.0, ltp=820.0)
    [o] = h.book.orders.values()
    with pytest.raises(PaperError, match="margin-call order is the app's: it cannot be changed"):
        h.book.change(o.id, qty=100, limit=1000.0)
    with pytest.raises(PaperError, match="margin-call order is the app's: it cannot be taken back"):
        h.book.withdraw(o.id)


# -- paying the loan off ---------------------------------------------------------------------


def test_the_loan_paid_off_leaves_a_holding(h: ShareHarness) -> None:
    h.buy(100, product="MTF", target=1200.0)
    h.at(FRIDAY, 16, 0)
    h.at(MONDAY, 10, 0)
    before = h.bank.summary()
    h.book.pay_off("RELIANCE")
    assert h.book.positions("MTF") == []
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.cost, held.margin, held.borrowed) == (100, 100_000.0, 0.0, 0.0)
    assert (held.settled, held.target) == (100, 1200.0)
    assert held.interest == round(120.0 + 23.6, 2)  # and the fee to free the shares
    s = h.bank.summary()
    assert (s.blocked, s.borrowed, s.shares_at_cost) == (0.0, 0.0, 100_000.0)
    assert s.available == round(before.available - 75_000 - 23.6, 2)
    h.at(TUESDAY, 16, 0)
    assert kinds(h).count("INTEREST") == 3
    h.check()


def test_when_a_loan_cannot_be_paid_off(h: ShareHarness) -> None:
    with pytest.raises(PaperError, match="no RELIANCE is held with borrowed money"):
        h.book.pay_off("RELIANCE")
    h.buy(100, product="MTF")
    waiting = h.buy(10, 990.0, product="MTF")
    with pytest.raises(PaperError, match="withdraw the orders waiting"):
        h.book.pay_off("RELIANCE")
    h.book.withdraw(waiting.id)
    h.params.bank.opening_balance = 60_000.0
    with pytest.raises(PaperError, match="not enough money"):
        h.book.pay_off("RELIANCE")
    assert funded(h).qty == 100
    h.check()


# -- company events on them --------------------------------------------------------------------


def test_a_dividend_is_paid_on_them(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.at(FRIDAY, 10, 0)
    assert h.book.to_ask() == ["RELIANCE"]
    h.book.on_events("RELIANCE", [CompanyEvent("DIVIDEND", FRIDAY, "Final", "", amount=5.0)])
    assert h.bank.summary().arriving == 500.0
    h.check()


def test_a_split_changes_neither_the_loan_nor_the_margin(h: ShareHarness) -> None:
    h.buy(100, product="MTF", target=1200.0)
    h.at(FRIDAY, 9, 0)
    h.book.on_events("RELIANCE", [CompanyEvent("SPLIT", FRIDAY, "Split", "", gives=5, per=1)])
    p = funded(h)
    assert (p.qty, p.average, p.borrowed, p.margin) == (500, 200.0, 75_000.0, 25_000.0)
    assert p.target == 240.0
    h.check()


def test_a_fall_that_may_be_a_split_sells_nothing(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    h.recorded[RELIANCE.key] = [Price(1000.0, h.now, 999.9, 1000.0)]
    h.at(FRIDAY, 9, 0)
    h.restart()
    h.quotes.clear()
    h.at(FRIDAY, 9, 15)
    h.price(199.9, 200.0, ltp=200.0)
    h.book.tick(h.now)
    assert funded(h).qty == 100
    assert funded(h).paused is not None
    h.check()


def test_a_holding_with_a_loan_is_not_corrected_by_hand(h: ShareHarness) -> None:
    h.buy(100, product="MTF")
    with pytest.raises(PaperError, match="pay off the loan"):
        h.book.correct("RELIANCE", qty=50, average=2000.0)


@pytest.mark.parametrize("qty", [100, 40, 0])
def test_a_correction_after_the_loan_keeps_what_it_cost(h: ShareHarness, qty: int) -> None:
    h.buy(100, product="MTF")
    h.at(FRIDAY, 16, 0)
    h.at(MONDAY, 10, 0)
    h.book.pay_off("RELIANCE")
    h.book.correct("RELIANCE", qty=qty, average=1000.0)
    h.check()


def test_the_pledge_fee_stays_on_a_purchase_that_is_kept(h: ShareHarness) -> None:
    first = h.buy(10, product="MTF")
    h.now += 60_000
    second = h.buy(10, product="MTF")
    h.sell(10, product="MTF")  # the first bought, the same day
    assert h.stored(first).charges().pledge == 0.0
    assert h.stored(second).charges().pledge == 20.0
    h.check()


def test_a_split_known_beforehand_waits_for_the_evening_before(h: ShareHarness) -> None:
    """The closing price is of the shares as they were: no margin is asked for by the split."""
    h.buy(100, product="MTF")
    h.book.on_events("RELIANCE", [CompanyEvent("SPLIT", FRIDAY, "Split", "", gives=5, per=1)])
    h.price(959.9, 960.0, ltp=960.0)
    h.recorded[RELIANCE.key] = [Price(960.0, h.now, 959.9, 960.0)]
    h.quotes.clear()
    h.now += 86_400_000
    h.restart()
    p = funded(h)
    assert (p.qty, p.margin, p.call_due) == (500, 28_000.0, None)
    h.check()


def test_shares_bought_after_the_close_wait_for_the_next(h: ShareHarness) -> None:
    """Only the synthetic feed trades then."""
    h.enforce_hours = False
    h.restart()
    h.at(THURSDAY, 18, 0)
    h.buy(100, product="MTF")
    h.price(949.9, 950.0, ltp=950.0)
    h.at(THURSDAY, 18, 1)
    assert funded(h).margin == 25_000.0
    h.at(FRIDAY, 10, 0)
    h.price(949.9, 950.0, ltp=950.0)
    h.at(FRIDAY, 16, 0)
    assert funded(h).margin == 28_750.0
    h.check()
