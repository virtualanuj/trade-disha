"""A share order from the ticket to the bank (spec §30.1): fills, settlement, square-off,
targets, restarts."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import TypedDict

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tradedisha.core.clock import MarketCalendar
from tradedisha.core.engine.trading import Price
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.faults import refused_writes
from tradedisha.testsupport.share_book import (
    FRIDAY,
    INFY,
    MONDAY,
    RELIANCE,
    SME,
    T2T,
    THURSDAY,
    TUESDAY,
    ShareHarness,
)
from tradedisha.trade.paper_trade import PaperError
from tradedisha.trade.shares.fills import Side
from tradedisha.trade.shares.lots import Product


@pytest.fixture
def h() -> ShareHarness:
    """Reliance at 999.9 to 1,000 on a Thursday at 10:00, with ₹10 lakh in the bank."""
    h = ShareHarness()
    h.price(999.9, 1000.0)
    return h


# -- orders and fills --------------------------------------------------------------------


def test_a_market_purchase_pays_the_sellers_prices(h: ShareHarness) -> None:
    h.price(999.9, 1000.0, size=60)
    o = h.buy(100)
    assert (o.state, o.filled, o.value) == ("filled", 100, 60 * 1000.0 + 40 * 1000.1)
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.average, held.settled, held.sellable) == (100, 1000.04, 0, 100)
    s = h.bank.summary()
    assert s.balance == round(1_000_000 - o.value - o.charged, 2)
    assert (s.available, s.blocked, s.on_orders) == (s.balance, 0.0, 0.0)
    h.check()


def test_a_limit_order_waits_and_keeps_its_money_free(h: ShareHarness) -> None:
    o = h.buy(100, 995.0)
    assert (o.state, o.filled) == ("open", 0)
    s = h.bank.summary()
    assert s.balance == 1_000_000
    assert s.on_orders == o.reserved > 99_500
    assert s.available == round(s.balance - s.on_orders, 2)
    h.price(994.0, 994.5, size=8)  # sellers come down to it, five levels of 8
    part = h.stored(o)
    assert (part.state, part.filled, part.average) == ("open", 40, 995.0)  # at its own price
    assert part.reserved < o.reserved
    h.check()
    h.price(994.0, 994.5, size=8)  # the same sellers still there: nothing new to take
    assert h.stored(o).filled == 40
    h.price(994.0, 994.5, size=30)
    done = h.stored(o)
    assert (done.state, done.filled, done.reserved) == ("filled", 100, 0.0)
    h.check()


def test_a_trade_below_a_waiting_purchase_fills_it(h: ShareHarness) -> None:
    o = h.buy(100, 995.0)
    h.price(994.8, 995.1, ltp=995.0, traded=500)  # at its price: its place is not known
    assert h.stored(o).filled == 0
    h.price(994.8, 995.1, ltp=994.9, traded=30)
    assert h.stored(o).filled == 30
    h.check()


def test_only_what_trades_after_an_order_is_placed_counts_for_it(h: ShareHarness) -> None:
    """Nothing follows a share that is neither held nor on order, so its volume at the last
    order is hours old."""
    h.buy(50)
    h.sell(50)
    h.price(999.9, 1000.0, traded=5_000)
    o = h.buy(500, 995.0)
    h.price(994.8, 995.1, ltp=994.9, traded=50)
    assert h.stored(o).filled == 50
    h.check()


def test_two_orders_share_what_trades_the_better_limit_first(h: ShareHarness) -> None:
    first, better, later = h.buy(100, 995.0), h.buy(100, 995.5), h.buy(100, 995.0)
    h.price(994.8, 995.6, ltp=994.9, traded=150)
    assert [h.stored(o).filled for o in (first, better, later)] == [50, 100, 0]
    h.price(994.8, 995.6, ltp=994.9, traded=80)
    assert [h.stored(o).filled for o in (first, better, later)] == [100, 100, 30]
    h.check()


def test_a_sale_and_a_purchase_filled_by_one_price_keep_their_charges(h: ShareHarness) -> None:
    """The sale takes shares the waiting purchase had bought, which makes that part of it an
    intraday trade, and then the purchase gets the rest of its own."""
    h.price(999.9, 1000.0, size=4)
    h.buy(5, 1000.1)
    bought = h.buy(10, 1000.0)
    h.price(999.9, 1000.0, size=7)
    assert h.stored(bought).filled == 3
    h.price(0.0, 1000.1)
    sold = h.sell(8)
    h.price(999.9, 1000.0)
    assert (h.stored(sold).filled, h.stored(bought).filled) == (8, 10)
    assert h.stored(bought).netted == 3_000.0
    h.check()


def test_at_the_upper_circuit_a_purchase_waits_for_a_seller(h: ShareHarness) -> None:
    h.price(1099.9, 0.0)
    o = h.buy(10)
    assert (o.state, o.filled) == ("open", 0)
    h.price(1099.0, 1099.5)
    assert h.stored(o).average == 1099.5


class OrderArgs(TypedDict, total=False):
    """An order as `ShareHarness.order` takes it; what a case leaves out is the harness's own."""

    side: Side
    qty: int
    limit: float | None
    product: Product
    symbol: str
    target: float | None
    stop: float | None


@pytest.mark.parametrize(
    ("order", "why"),
    [
        ({"qty": 0}, "at least 1"),
        ({"qty": 10, "limit": 1000.05}, "steps of ₹0.1"),
        ({"qty": 10, "limit": 1200.0}, "outside today's limits, ₹899.9 to ₹1,099.9"),
        ({"qty": 10, "limit": 0.0}, "outside today's limits"),
        ({"qty": 2000}, "not enough money in the paper bank"),
        ({"qty": 10, "target": 990.0}, "target"),
        ({"qty": 10, "stop": 1010.0}, "stop"),
        ({"side": "SELL", "qty": 10}, "no RELIANCE is held"),
        ({"symbol": "SMALL", "qty": 100}, "multiples of 1,200"),
        ({"symbol": "SLOW", "qty": 10, "product": "INTRADAY"}, "delivery only"),
        ({"symbol": "NOPE", "qty": 10}, "NOPE is not on the list of shares"),
    ],
)
def test_what_is_refused(h: ShareHarness, order: OrderArgs, why: str) -> None:
    h.price(99.0, 100.0, terms=SME)
    h.price(99.0, 100.0, terms=T2T)
    args: OrderArgs = {"side": "BUY", **order}
    with pytest.raises(PaperError, match=why):
        h.order(**args)
    assert h.book.store.orders() == []


def test_nothing_is_ordered_without_a_market_or_a_price(h: ShareHarness) -> None:
    h.feed_live = False
    with pytest.raises(PaperError, match="not live"):
        h.buy(10)
    h.feed_live = True
    with pytest.raises(PaperError, match="no price"):
        h.buy(10, symbol="INFY")
    h.at(THURSDAY, 15, 30)
    with pytest.raises(PaperError, match="the closing auction takes orders from 15:31"):
        h.buy(10)
    h.at(THURSDAY, 15, 15)
    h.price(999.9, 1000.0)
    with pytest.raises(PaperError, match="15:15"):
        h.buy(10, product="INTRADAY")
    h.buy(10)  # delivery may be bought until the close


def test_a_withdrawn_order_gives_its_money_back(h: ShareHarness) -> None:
    o = h.buy(100, 995.0)
    assert h.book.withdraw(o.id).state == "withdrawn"
    assert h.bank.summary().available == 1_000_000
    h.price(990.0, 990.1)
    assert h.stored(o).filled == 0
    with pytest.raises(PaperError, match="not waiting"):
        h.book.withdraw(o.id)


def test_a_waiting_order_changed_meets_the_market_again(h: ShareHarness) -> None:
    o = h.buy(100, 995.0)
    with pytest.raises(PaperError, match="steps"):
        h.book.change(o.id, qty=100, limit=995.05)
    changed = h.book.change(o.id, qty=50, limit=1000.5)
    assert (changed.state, changed.filled, changed.average) == ("filled", 50, 1000.0)
    h.check()


def test_a_limit_is_not_changed_past_the_orders_own_stop(h: ShareHarness) -> None:
    o = h.buy(100, 995.0, stop=990.0)
    with pytest.raises(PaperError, match="the stop ₹990 must be below the price ₹985"):
        h.book.change(o.id, qty=100, limit=985.0)
    assert h.stored(o).limit == 995.0
    assert h.book.change(o.id, qty=100, limit=994.0).stop == 990.0


def test_once_some_have_filled_the_holdings_levels_count(h: ShareHarness) -> None:
    o = h.buy(100, 995.0, stop=990.0)
    h.price(994.0, 994.5, size=8)
    h.book.set_levels("RELIANCE", "DELIVERY", target=None, stop=980.0)
    assert h.book.change(o.id, qty=100, limit=985.0).limit == 985.0


@pytest.mark.parametrize(
    ("target", "stop", "why"),
    [
        (None, 1005.0, "the stop ₹1,005 must be below the price ₹999.9"),
        (1005.0, None, "the target ₹1,005 must be above the price ₹1,010"),
    ],
)
def test_levels_are_checked_at_the_limit_and_at_the_price_it_would_get(
    h: ShareHarness, target: float | None, stop: float | None, why: str
) -> None:
    """A limit over the sellers' price buys at theirs, below that stop."""
    with pytest.raises(PaperError, match=why):
        h.buy(10, 1010.0, target=target, stop=stop)


def test_a_short_sales_levels_are_checked_the_other_way_round(h: ShareHarness) -> None:
    with pytest.raises(PaperError, match=r"the stop ₹995 must be above the price ₹999\.9"):
        h.order("SELL", 10, 990.0, "INTRADAY", stop=995.0)
    assert h.order("SELL", 10, 990.0, "INTRADAY", stop=1005.0).state == "filled"


def test_the_apps_square_off_order_is_not_the_traders_to_change(h: ShareHarness) -> None:
    h.buy(100, product="INTRADAY")
    h.price(0.0, 900.0)  # no buyers: it waits
    h.at(THURSDAY, 15, 20)
    [o] = h.book.orders.values()
    assert o.reason == "square_off"
    with pytest.raises(PaperError, match="square-off order is the app's: it cannot be changed"):
        h.book.change(o.id, qty=100, limit=1090.0)
    with pytest.raises(PaperError, match="square-off order is the app's: it cannot be taken back"):
        h.book.withdraw(o.id)
    h.price(901.0, 901.1)
    assert h.book.positions("INTRADAY") == []


def test_a_stops_order_can_be_taken_back_but_not_changed(h: ShareHarness) -> None:
    h.buy(100, stop=990.0)
    h.price(0.0, 980.0)
    [o] = h.book.orders.values()
    assert o.reason == "stop"
    with pytest.raises(PaperError, match="stop order is the app's: it cannot be changed"):
        h.book.change(o.id, qty=100, limit=1000.0)
    assert h.book.withdraw(o.id).state == "withdrawn"


def test_two_sales_cannot_sell_the_same_shares(h: ShareHarness) -> None:
    h.buy(100)
    h.sell(60, 1050.0)
    with pytest.raises(PaperError, match="60 of the 100 RELIANCE held are already on a sale"):
        h.sell(41, 1050.0)
    h.sell(40, 1050.0)


# -- holdings and money --------------------------------------------------------------------


def test_purchases_average_and_a_sale_takes_the_first_bought(h: ShareHarness) -> None:
    h.buy(100)
    h.at(FRIDAY, 10, 0)
    h.price(1099.9, 1100.0)
    h.buy(100)
    h.at(MONDAY, 10, 0)
    h.price(1050.0, 1050.1)
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.average, held.settled) == (200, 1050.0, 200)
    sale = h.sell(150)
    [first, second] = h.book.store.closed_lots()
    assert [(x.day, x.qty, x.price) for x in (first, second)] == [
        ("2026-12-10", 100, 1000.0),
        ("2026-12-11", 50, 1100.0),
    ]
    assert first.gross == 5000.0
    assert second.gross == -2500.0
    assert sale.dp
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.average) == (50, 1100.0)
    h.check()


def test_a_sale_filled_in_parts_at_one_price_is_one_lot(h: ShareHarness) -> None:
    h.buy(100)
    h.sell(100, 1005.0)
    h.price(1005.0, 1005.1, size=8)
    h.price(1005.0, 1005.1, size=20)
    [sold] = h.book.store.closed_lots()
    assert (sold.qty, sold.sold_price) == (20, 1005.0)  # 8, then the 12 who came after
    h.check()


def test_the_depository_charges_a_share_once_a_day(h: ShareHarness) -> None:
    h.buy(100)
    h.at(FRIDAY, 10, 0)
    h.price(999.9, 1000.0)
    assert [h.sell(30).dp, h.sell(30).dp] == [True, False]


def test_a_holdings_money_is_used_at_once_and_arrives_the_next_settlement_day() -> None:
    """The Monday is a bank holiday: NSE trades, and nothing settles."""
    h = ShareHarness(balance=100_500.0, calendar=MarketCalendar(banks_shut=frozenset({MONDAY})))
    h.price(999.9, 1000.0)
    h.price(499.9, 500.0, terms=INFY)
    h.buy(100)
    h.at(FRIDAY, 10, 0)
    h.price(1000.0, 1000.1)
    h.price(499.9, 500.0, terms=INFY)
    h.sell(100)
    s = h.bank.summary()
    assert s.arriving > 99_800
    assert [a.day for a in s.arrivals] == [TUESDAY.isoformat()]
    assert s.available == round(s.balance + s.arriving, 2)
    h.buy(190, symbol="INFY")  # on that money
    assert h.bank.summary().balance < 0
    h.check()
    h.at(MONDAY, 10, 0)
    assert h.bank.summary().balance < 0
    h.at(TUESDAY, 10, 0)
    s = h.bank.summary()
    assert (s.arriving, s.available) == (0.0, s.balance)
    assert s.balance > 0
    h.check()


def test_shares_sold_before_they_settle_pay_when_their_money_arrives() -> None:
    h = ShareHarness(calendar=MarketCalendar(banks_shut=frozenset({FRIDAY})))
    h.price(999.9, 1000.0)
    h.buy(100)
    h.at(FRIDAY, 10, 0)  # they settle on Monday
    h.price(1000.0, 1000.1)
    [held] = h.book.positions("DELIVERY")
    assert (held.settled, held.sellable) == (0, 100)
    h.sell(100)
    s = h.bank.summary()
    assert s.arriving > 99_800
    assert s.available == s.balance
    h.check()


def test_a_trade_to_trade_share_is_sold_only_once_settled(h: ShareHarness) -> None:
    h.price(99.95, 100.0, terms=T2T)
    h.buy(10, symbol="SLOW")
    with pytest.raises(PaperError, match="settle on 11/12/2026"):
        h.sell(10, symbol="SLOW")
    h.at(FRIDAY, 10, 0)
    h.price(99.95, 100.0, terms=T2T)
    h.buy(5, symbol="SLOW")
    assert h.sell(10, symbol="SLOW").state == "filled"
    assert [x.day for x in h.book.store.closed_lots()] == ["2026-12-10"]  # not today's five
    h.check()


def test_bought_and_sold_the_same_day_is_charged_as_intraday(h: ShareHarness) -> None:
    bought = h.buy(100)
    paid = bought.charged
    h.price(1010.0, 1010.1)
    sale = h.sell(100)
    bought = h.stored(bought)
    assert (bought.netted, sale.netted) == (bought.value, sale.value)
    assert bought.charged < paid  # the delivery tax and stamp duty are given back
    assert not sale.dp
    s = h.bank.summary()
    assert s.arriving == 1000.0  # only the profit has to settle
    assert s.balance == round(1_000_000 - bought.charged - sale.charged, 2)
    h.check()


def test_the_net_shown_is_what_selling_it_all_now_would_make(h: ShareHarness) -> None:
    h.buy(40)  # bought on another day by the time it is sold
    h.at(FRIDAY, 10, 0)
    h.price(1005.0, 1005.1)
    h.buy(100)
    h.buy(30, product="INTRADAY")
    held_now: tuple[tuple[Product, int], ...] = (("DELIVERY", 140), ("INTRADAY", 30))
    for product, qty in held_now:
        [held] = h.book.positions(product)
        paid = held.charges + (held.cost if product == "DELIVERY" else 0.0)
        before = h.bank.summary()
        h.sell(qty, product=product)
        after = h.bank.summary()
        got = after.balance + after.arriving - before.balance - before.arriving
        assert held.net == pytest.approx(got - paid, abs=0.02)
    h.check()


def test_the_net_of_a_trade_to_trade_share_counts_no_sale_on_the_day(h: ShareHarness) -> None:
    h.price(99.95, 100.0, terms=T2T)
    bought = h.buy(100, symbol="SLOW")
    [held] = h.book.positions("DELIVERY")
    assert held.net is not None
    assert held.net < -5.0 - bought.charged - 20.0 - 9.99  # brokerage and the delivery tax


# -- intraday ------------------------------------------------------------------------------


def test_intraday_holds_a_margin_and_is_squared_off_with_a_fee(h: ShareHarness) -> None:
    h.buy(100, product="INTRADAY")
    s = h.bank.summary()
    assert (s.blocked, h.book.positions("DELIVERY")) == (20_000.0, [])
    waiting = h.buy(10, 990.0, product="INTRADAY")
    h.at(THURSDAY, 15, 19, 59)
    assert h.book.positions("INTRADAY")
    h.at(THURSDAY, 15, 20)
    assert h.stored(waiting).state == "withdrawn"
    assert h.book.positions("INTRADAY") == []
    [sold] = h.book.store.closed_lots()
    assert (sold.reason, sold.sold_price) == ("square_off", 999.9)
    sale = h.stored_sale()
    assert sale.charges().square_off == 50.0
    assert h.bank.summary().blocked == 0.0
    h.check()


def test_a_waiting_intraday_order_ends_at_the_square_off(h: ShareHarness) -> None:
    """With nothing held of the share too, or it would open minutes before the close."""
    buying = h.buy(10, 990.0, product="INTRADAY")
    kept = h.buy(10, 991.0)
    h.at(THURSDAY, 15, 19, 59)
    assert h.stored(buying).state == "open"
    h.feed_live = False  # nor may it fill when the prices come back
    h.at(THURSDAY, 15, 20)
    assert (h.stored(buying).state, h.stored(kept).state) == ("withdrawn", "open")
    h.feed_live = True
    h.price(985.0, 985.1)
    assert h.book.positions("INTRADAY") == []
    assert h.stored(kept).state == "filled"
    h.check()


def test_intraday_shares_nobody_buys_are_delivered(h: ShareHarness) -> None:
    h.buy(100, product="INTRADAY")
    h.recorded[RELIANCE.key] = [Price(905.0, h.now, 904.9, 905.1)]  # from before it locked
    h.price(0.0, 900.0)  # locked at its lower circuit
    h.at(THURSDAY, 15, 20)
    assert h.book.positions("INTRADAY")[0].qty == 100
    h.at(THURSDAY, 15, 30)
    assert h.book.positions("INTRADAY") == []
    [held] = h.book.positions("DELIVERY")
    assert (held.qty, held.average) == (100, 1000.0)
    s = h.bank.summary()
    assert s.blocked == 0.0
    assert s.balance < 900_000
    h.check()


def test_a_square_off_missed_is_done_at_the_last_recorded_price(h: ShareHarness) -> None:
    h.buy(100, product="INTRADAY")
    h.recorded[RELIANCE.key] = [Price(980.0, h.now, 979.9, 980.1)]
    h.now += 86_400_000 * 4  # the app was off until Monday
    h.restart()
    [sold] = h.book.store.closed_lots()
    assert (sold.sold_price, sold.sold_day, sold.reason) == (979.9, "2026-12-10", "square_off")
    assert h.stored_sale().quality == "stale"
    h.check()
    before = h.bank.summary()
    h.restart()  # done twice, nothing happens the second time
    assert h.bank.summary() == before


def test_a_square_off_missed_with_no_price_is_a_delivery(h: ShareHarness) -> None:
    h.buy(100, product="INTRADAY")
    h.now += 86_400_000
    h.restart()
    [held] = h.book.positions("DELIVERY")
    assert held.settled == 100
    h.check()


def test_shares_bought_after_the_square_off_time_are_not_sold_at_an_older_price() -> None:
    """On a feed that runs around the clock nothing is squared off until the day ends."""
    h = ShareHarness(enforce_hours=False)
    h.at(THURSDAY, 22, 0)
    h.price(1249.9, 1250.0)
    h.recorded[RELIANCE.key] = [
        Price(1200.0, ist_ms(THURSDAY, 15, 19), 1199.9, 1200.0),
        Price(1250.0, h.now, 1249.9, 1250.0),
    ]
    h.buy(10, product="INTRADAY")
    h.at(FRIDAY, 0, 0, 1)
    [sold] = h.book.store.closed_lots()
    assert (sold.sold_price, sold.reason) == (1249.9, "square_off")
    h.check()


def test_with_the_feed_down_at_the_square_off_it_waits_for_the_close(h: ShareHarness) -> None:
    h.buy(100, product="INTRADAY")
    h.recorded[RELIANCE.key] = [Price(980.0, h.now, 979.9, 980.1)]
    h.feed_live = False
    h.at(THURSDAY, 15, 20)
    assert h.book.positions("INTRADAY")
    h.at(THURSDAY, 15, 30)
    [sold] = h.book.store.closed_lots()
    assert sold.sold_price == 979.9
    h.check()


# -- the day's end ---------------------------------------------------------------------------


def test_a_waiting_order_lapses_when_its_day_ends(h: ShareHarness) -> None:
    h.price(99.0, 100.0, terms=T2T)  # it has no closing auction
    today = h.buy(10, 98.0, symbol="SLOW")
    h.at(THURSDAY, 15, 30)
    assert h.stored(today).state == "lapsed"
    assert h.bank.summary().on_orders == 0.0


def test_an_order_waits_through_a_restart_but_not_a_night(h: ShareHarness) -> None:
    o = h.buy(10, 995.0)
    h.restart()
    h.price(990.0, 990.1)
    assert h.stored(o).average == 995.0  # it was waiting there
    night = h.buy(10, 985.0)
    h.now += 86_400_000
    h.restart()
    assert h.stored(night).state == "lapsed"


def test_the_next_mornings_first_price_fills_no_old_order(h: ShareHarness) -> None:
    o = h.buy(10, 995.0)
    h.now += 86_400_000  # before the timer has run
    h.price(990.0, 990.1)
    assert h.stored(o).filled == 0


def test_no_order_fills_outside_the_market_hours(h: ShareHarness) -> None:
    o = h.buy(10, 995.0)
    h.now = h.now + 6 * 3_600_000  # 16:00, before the timer has run
    h.price(990.0, 990.1)
    assert h.stored(o).filled == 0


# -- targets and stops --------------------------------------------------------------------------


def test_the_target_and_the_stop_sell_everything_at_the_market(h: ShareHarness) -> None:
    h.buy(100, target=1010.0, stop=990.0)
    h.price(1009.9, 1010.1, ltp=1010.1)
    assert h.book.store.closed_lots() == []  # nobody pays 1,010 yet
    waiting = h.sell(50, 1050.0)
    h.price(1010.0, 1010.1)
    [sold] = h.book.store.closed_lots()
    assert (sold.qty, sold.reason, sold.sold_price) == (100, "target", 1010.0)
    assert h.stored(waiting).state == "withdrawn"
    assert h.book.levels == {}
    h.check()


def test_a_stop_is_triggered_by_the_last_price(h: ShareHarness) -> None:
    h.buy(100, stop=990.0)
    h.price(989.0, 989.5, ltp=990.0)
    [sold] = h.book.store.closed_lots()
    assert (sold.reason, sold.sold_price) == ("stop", 989.0)


def test_levels_are_changed_on_what_is_held(h: ShareHarness) -> None:
    with pytest.raises(PaperError, match="no RELIANCE is held"):
        h.book.set_levels("RELIANCE", "DELIVERY", target=1010.0, stop=None)
    h.buy(100)
    with pytest.raises(PaperError, match="target"):
        h.book.set_levels("RELIANCE", "DELIVERY", target=990.0, stop=None)
    h.book.set_levels("RELIANCE", "DELIVERY", target=1010.04, stop=None)
    [held] = h.book.positions("DELIVERY")
    assert (held.target, held.stop) == (1010.0, None)
    h.restart()
    h.price(1011.0, 1011.1)
    assert h.book.positions("DELIVERY") == []


def test_buying_more_keeps_the_level_the_order_does_not_give(h: ShareHarness) -> None:
    h.buy(100, stop=990.0)
    h.buy(10, target=1010.0)
    [held] = h.book.positions("DELIVERY")
    assert (held.target, held.stop) == (1010.0, 990.0)
    h.buy(10, stop=985.0)
    [held] = h.book.positions("DELIVERY")
    assert (held.target, held.stop) == (1010.0, 985.0)


@pytest.mark.parametrize("moved", [992.0, None])
def test_a_stop_moved_by_hand_stays_as_the_rest_of_the_order_fills(
    h: ShareHarness, moved: float | None
) -> None:
    o = h.buy(100, 995.0, stop=990.0)
    h.price(994.0, 994.5, size=8)
    assert h.stored(o).filled == 40
    assert h.book.positions("DELIVERY")[0].stop == 990.0
    h.book.set_levels("RELIANCE", "DELIVERY", target=None, stop=moved)
    h.price(994.0, 994.5, size=30)
    assert h.stored(o).state == "filled"
    assert h.book.positions("DELIVERY")[0].stop == moved


def test_the_rest_of_an_order_has_its_stop_though_the_first_part_was_sold(
    h: ShareHarness,
) -> None:
    o = h.buy(100, 995.0, stop=990.0)
    h.price(994.0, 994.5, size=8)
    h.sell(40)
    assert h.book.positions("DELIVERY") == []
    h.price(994.0, 994.5, size=30)
    assert h.stored(o).state == "filled"
    assert h.book.positions("DELIVERY")[0].stop == 990.0


def test_the_first_price_after_an_outage_is_marked(h: ShareHarness) -> None:
    h.buy(100, stop=990.0)
    h.book.mark_gap()
    h.price(980.0, 980.1)
    assert h.stored_sale().quality == "after_gap"


# -- a replay ------------------------------------------------------------------------------------


def test_a_replay_trades_intraday_alone_and_leaves_what_is_held(h: ShareHarness) -> None:
    h.buy(100)
    waiting = h.buy(10, 995.0)
    r = ShareHarness(conn=h.conn, replay=True)
    r.now = h.now - 86_400_000  # an earlier day
    r.price(999.9, 1000.0)
    r.at(date(2026, 12, 9), 10, 0)
    assert r.book.positions("DELIVERY") == []
    assert r.stored(waiting).state == "open"
    with pytest.raises(PaperError, match="replay"):
        r.buy(10)
    assert r.buy(10, product="INTRADAY").state == "filled"
    assert r.book.held() == ["RELIANCE"]


# -- what must always hold ----------------------------------------------------------------

Step = tuple[str, Product, int, int | None, int]
SIDES: dict[str, Side] = {"buy": "BUY", "sell": "SELL"}


def steps(
    whats: list[str], products: list[Product], least: int = 0
) -> st.SearchStrategy[list[Step]]:
    return st.lists(
        st.tuples(
            st.sampled_from(whats),
            st.sampled_from(products),
            st.integers(1, 120),
            st.none() | st.integers(-30, 30),
            st.integers(1, 60),
        ),
        min_size=least,
        max_size=25,
    )


ALL = ["buy", "sell", "tick", "no_buyer", "no_seller", "day", "withdraw", "restart"]


@settings(max_examples=60, deadline=None)
@given(steps(ALL, ["DELIVERY", "INTRADAY"]))
def test_shares_and_money_always_add_up(run: list[Step]) -> None:
    _run(run)


@settings(max_examples=60, deadline=None)
@given(steps(["sell", "no_seller", "day"], ["INTRADAY"], least=12))
def test_shorts_and_auctions_always_add_up(run: list[Step]) -> None:
    _run(run)


@settings(max_examples=100, deadline=None)
@given(
    steps([*ALL, "fall", "pay_off"], ["MTF", "MTF", "DELIVERY"], least=8),
    st.sampled_from([30_000.0, 60_000.0, 1_000_000.0]),
)
def test_loans_always_add_up(run: list[Step], balance: float) -> None:
    _run(run, balance)


def _run(run: list[Step], balance: float = 1_000_000.0) -> None:
    h = ShareHarness(calendar=MarketCalendar(banks_shut=frozenset({FRIDAY})), balance=balance)
    mid, day = 1000.0, 0
    h.price(mid - 0.1, mid)
    for what, product, qty, away, size in run:
        limit = None if away is None else round(mid + away / 10, 1)
        try:
            if what in ("buy", "sell"):
                h.order(SIDES[what], qty, limit, product)
            elif what == "withdraw" and h.book.orders:
                h.book.withdraw(next(iter(h.book.orders)))
            elif what == "pay_off":
                h.book.pay_off("RELIANCE")
        except PaperError:
            pass
        if what in ("tick", "no_buyer", "no_seller"):
            mid = round(min(max(mid + (away or 0) / 10, 950.0), 1050.0), 1)
            bid = 0.0 if what == "no_buyer" else mid - 0.1
            ask = 0.0 if what == "no_seller" else mid
            h.price(round(bid, 1), ask, ltp=mid, size=size, traded=qty)
        elif what == "fall":
            mid = round(max(mid * 0.94, 800.0), 1)
            h.price(round(mid - 0.1, 1), mid, size=size)
        elif what == "day":
            day += 1
            h.at(THURSDAY, 15, 20) if day == 1 else None
            h.now += 86_400_000
            h.book.tick(h.now)
            h.price(mid - 0.1, mid)
            for due in h.book.to_buy_in():
                h.book.buy_in(due, highest=mid + size, close=mid)
        elif what == "restart":
            h.restart()
        h.check()


@settings(max_examples=150, deadline=None)
@given(steps(["buy", "sell", "tick", "tick", "withdraw"], ["DELIVERY"], least=10))
def test_orders_never_get_more_than_was_there_for_them(run: list[Step]) -> None:
    """At a tick: what the book shows on either side, and what traded since the last. As it is
    placed, an order has the book alone."""
    h = ShareHarness()
    h.price(999.9, 1000.0, size=5)

    def filled() -> int:
        return sum(o.filled for o in h.book.store.orders())

    h.buy(20)
    mid, size = 1000.0, 5
    for what, product, qty, away, traded in run:
        before = filled()
        limit = None if away is None else round(mid + away / 10, 1)
        try:
            if what in ("buy", "sell"):
                h.order(SIDES[what], qty, limit, product)
            elif what == "withdraw" and h.book.orders:
                h.book.withdraw(next(iter(h.book.orders)))
        except PaperError:
            pass
        assert filled() - before <= 5 * size
        if what == "tick":
            mid, size = round(1000.0 + (away or 0) / 10, 1), 1 + qty % 5
            h.price(round(mid - 0.1, 1), mid, ltp=mid, size=size, traded=traded)
            assert filled() - before <= 2 * 5 * size + traded
        h.check()


# -- a write that fails -------------------------------------------------------------------


def test_a_fill_that_cannot_be_written_leaves_the_book_as_it_is_stored(h: ShareHarness) -> None:
    h.buy(100)
    h.book.set_levels("RELIANCE", "DELIVERY", target=None, stop=980.0)
    # the sale's lots and money are written, then dropping the stop is refused: all is undone
    with refused_writes(h.conn, "share_levels"), pytest.raises(sqlite3.Error):
        h.sell(100)
    [held] = h.book.positions("DELIVERY")
    assert held.qty == 100  # nothing was sold
    h.check()
