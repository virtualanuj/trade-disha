"""Shares sold before they are bought (spec §8.14): the margin, buying back, the square-off, and
the auction when nobody sells them back."""

from __future__ import annotations

from datetime import date

import pytest

from tradedisha.core.clock import MarketCalendar
from tradedisha.core.engine.trading import Price
from tradedisha.testsupport.share_book import (
    FRIDAY,
    MONDAY,
    RELIANCE,
    T2T,
    THURSDAY,
    TUESDAY,
    ShareHarness,
)
from tradedisha.trade.paper_trade import PaperError
from tradedisha.trade.shares.lots import Lot, close
from tradedisha.trade.shares.money import Move, sold

DAY = "2026-12-10"


@pytest.fixture
def h() -> ShareHarness:
    """Reliance at 999.9 to 1,000 on a Thursday at 10:00, with ₹10 lakh in the bank."""
    h = ShareHarness()
    h.price(999.9, 1000.0)
    return h


# -- the sums ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bought_at", "gross", "want"),
    [
        (90.0, 100.0, Move(cash=-5.0, held=-200.0, due=100.0)),
        (110.0, -100.0, Move(cash=-105.0, held=-200.0)),
    ],
)
def test_a_short_earns_when_the_price_falls(bought_at: float, gross: float, want: Move) -> None:
    lot = Lot(
        id="s",
        symbol="RELIANCE",
        key="k",
        product="INTRADAY",
        order_id="o",
        day=DAY,
        settles_on="2026-12-11",
        ts=0,
        qty=10,
        price=100.0,
        charges=3.0,
        margin=200.0,
        short=True,
    )
    done = close(lot, sale_id="b", day=DAY, ts=1, price=bought_at, reason="hand")
    assert (done.gross, done.net, done.intraday) == (gross, gross - 3.0, True)
    assert sold([done], DAY, 5.0) == want


# -- sold, then bought back -------------------------------------------------------------------


def test_a_short_sale_holds_a_margin_and_is_bought_back(h: ShareHarness) -> None:
    sale = h.sell(100, product="INTRADAY")
    assert (sale.state, sale.short, sale.average) == ("filled", True, 999.9)
    assert sale.charges().tax == 25.0  # 0.025 % of the sale
    [pos] = h.book.positions("INTRADAY")
    assert (pos.short, pos.qty, pos.average, pos.margin) == (True, 100, 999.9, 19_998.0)
    s = h.bank.summary()
    assert (s.balance, s.blocked) == (round(1_000_000 - sale.charged, 2), 19_998.0)
    h.check()
    h.price(989.9, 990.0)
    [pos] = h.book.positions("INTRADAY")
    assert (pos.close_price, pos.gross, pos.day_gross) == (990.0, 990.0, 990.0)
    assert pos.net is not None
    back = h.buy(100, product="INTRADAY")
    assert (back.short, back.charges().tax, back.charges().stamp) == (True, 0.0, 2.97)
    [done] = h.book.store.closed_lots()
    assert (done.short, done.price, done.sold_price, done.gross) == (True, 999.9, 990.0, 990.0)
    assert done.net == pos.net  # what was shown is what it made
    s = h.bank.summary()
    assert (s.blocked, s.arriving) == (0.0, 990.0)
    h.check()


def test_a_waiting_short_sale_keeps_its_margin_free(h: ShareHarness) -> None:
    o = h.sell(100, 1005.0, product="INTRADAY")
    assert (o.state, o.short) == ("open", True)
    assert h.bank.summary().on_orders == o.reserved > 20_100
    h.price(1005.0, 1005.1, size=8)
    assert h.stored(o).filled == 8
    h.check()


def test_a_short_too_big_for_the_bank_is_refused(h: ShareHarness) -> None:
    with pytest.raises(PaperError, match="not enough money"):
        h.sell(6_000, product="INTRADAY")


def test_shorts_average_and_part_is_bought_back(h: ShareHarness) -> None:
    h.sell(100, product="INTRADAY")
    h.at(THURSDAY, 10, 5)
    h.price(1009.9, 1010.0)
    h.sell(100, product="INTRADAY")
    [pos] = h.book.positions("INTRADAY")
    assert (pos.qty, pos.average) == (200, 1004.9)
    h.buy(150, product="INTRADAY")
    assert [(x.qty, x.price) for x in h.book.store.closed_lots()] == [(100, 999.9), (50, 1009.9)]
    [pos] = h.book.positions("INTRADAY")
    assert (pos.qty, pos.sellable) == (50, 50)
    h.buy(30, 990.0, product="INTRADAY")
    with pytest.raises(PaperError, match="30 of the 50 RELIANCE sold are already on a purchase"):
        h.buy(21, product="INTRADAY")
    h.check()


# -- one way at a time -------------------------------------------------------------------------


def test_intraday_a_share_is_held_one_way_at_a_time(h: ShareHarness) -> None:
    h.buy(100, product="INTRADAY")
    with pytest.raises(PaperError, match="only 100 RELIANCE are held"):
        h.sell(150, product="INTRADAY")
    assert not h.sell(100, product="INTRADAY").short
    h.sell(100, product="INTRADAY")
    with pytest.raises(PaperError, match="only 100 RELIANCE were sold"):
        h.buy(101, product="INTRADAY")


def test_a_purchase_waiting_must_go_before_a_short_sale(h: ShareHarness) -> None:
    waiting = h.buy(10, 990.0, product="INTRADAY")
    with pytest.raises(PaperError, match="withdraw the purchase of RELIANCE waiting first"):
        h.sell(10, product="INTRADAY")
    h.book.withdraw(waiting.id)
    waiting = h.sell(10, 1010.0, product="INTRADAY")
    with pytest.raises(PaperError, match="withdraw the short sale of RELIANCE waiting first"):
        h.buy(10, product="INTRADAY")
    assert h.book.change(waiting.id, qty=20, limit=1012.0).short


def test_a_holding_is_not_touched_by_a_short(h: ShareHarness) -> None:
    h.buy(100)
    assert h.sell(50, product="INTRADAY").short
    assert h.book.positions("DELIVERY")[0].qty == 100
    assert h.book.positions("INTRADAY")[0].qty == 50
    h.check()


def test_who_cannot_be_sold_short(h: ShareHarness) -> None:
    h.price(99.0, 100.0, terms=T2T)
    with pytest.raises(PaperError, match="no intraday in SLOW"):
        h.sell(10, product="INTRADAY", symbol="SLOW")
    with pytest.raises(PaperError, match="no RELIANCE is held"):
        h.sell(10)  # for delivery
    h.sell(10, product="INTRADAY")
    h.at(THURSDAY, 15, 15)
    with pytest.raises(PaperError, match="15:15"):
        h.sell(10, product="INTRADAY")
    h.buy(10, product="INTRADAY")  # it can still be bought back


# -- targets and stops ---------------------------------------------------------------------------


def test_a_shorts_target_is_below_and_its_stop_above(h: ShareHarness) -> None:
    for wrong in ({"target": 1010.0}, {"stop": 990.0}):
        with pytest.raises(PaperError, match="must be"):
            h.order("SELL", 100, None, "INTRADAY", **wrong)  # type: ignore[arg-type]
    h.order("SELL", 100, None, "INTRADAY", target=990.0, stop=1010.0)
    h.price(989.8, 990.1, ltp=989.9)
    assert h.book.store.closed_lots() == []  # nobody sells at 990 yet
    waiting = h.buy(50, 950.0, product="INTRADAY")
    h.price(989.8, 990.0)
    [done] = h.book.store.closed_lots()
    assert (done.reason, done.sold_price, done.qty) == ("target", 990.0, 100)
    assert h.stored(waiting).state == "withdrawn"
    h.check()


def test_a_shorts_stop_is_triggered_by_the_last_price(h: ShareHarness) -> None:
    h.sell(100, product="INTRADAY")
    with pytest.raises(PaperError, match="must be above"):
        h.book.set_levels("RELIANCE", "INTRADAY", target=None, stop=990.0)
    h.book.set_levels("RELIANCE", "INTRADAY", target=None, stop=1010.0)
    h.price(1010.0, 1010.5, ltp=1010.0)
    [done] = h.book.store.closed_lots()
    assert (done.reason, done.sold_price) == ("stop", 1010.5)


# -- the square-off ------------------------------------------------------------------------------


def test_a_short_is_bought_back_at_the_square_off(h: ShareHarness) -> None:
    h.sell(100, product="INTRADAY")
    waiting = h.sell(10, 1050.0, product="INTRADAY")
    h.at(THURSDAY, 15, 20)
    assert h.stored(waiting).state == "withdrawn"
    [done] = h.book.store.closed_lots()
    assert (done.reason, done.sold_price) == ("square_off", 1000.0)
    back = next(o for o in h.book.store.orders() if o.side == "BUY")
    assert back.charges().square_off == 50.0
    assert h.bank.summary().blocked == 0.0
    h.check()


def test_a_short_sale_waiting_at_the_square_off_is_withdrawn(h: ShareHarness) -> None:
    waiting = h.sell(10, 1010.0, product="INTRADAY")
    h.at(THURSDAY, 15, 20)
    assert h.stored(waiting).state == "withdrawn"
    h.price(1011.0, 1011.1)
    assert h.book.positions("INTRADAY") == []
    h.check()


def test_a_square_off_missed_buys_back_at_the_last_recorded_price(h: ShareHarness) -> None:
    h.sell(100, product="INTRADAY")
    h.recorded[RELIANCE.key] = [Price(1020.0, h.now, 1019.9, 1020.1)]
    h.now += 86_400_000 * 4  # the app was off until Monday
    h.restart()
    [done] = h.book.store.closed_lots()
    assert (done.sold_price, done.sold_day, done.reason) == (1020.1, DAY, "square_off")
    h.check()


# -- the auction -----------------------------------------------------------------------------------


def stuck(h: ShareHarness) -> None:
    """Sold 100 short at 999.9; the share locks at its upper circuit until the close."""
    h.sell(100, product="INTRADAY")
    h.price(1099.9, 0.0)
    h.at(THURSDAY, 15, 20)
    assert h.book.positions("INTRADAY")[0].qty == 100  # nobody sells: it waits
    h.recorded[RELIANCE.key] = [Price(1099.9, h.now, 1099.9, None)]
    h.at(THURSDAY, 15, 30)


def test_a_short_nobody_sells_back_goes_to_the_auction(h: ShareHarness) -> None:
    stuck(h)
    assert h.book.positions("INTRADAY") == []
    assert h.book.positions("DELIVERY") == []
    [pos] = h.book.positions("AUCTION")
    assert (pos.short, pos.qty, pos.average) == (True, 100, 999.9)
    assert pos.lots[0].settles_on == "2026-12-11"
    # what it may cost, 20 % over the last price, less what the sale brought
    assert h.bank.summary().blocked == pos.margin == 31_998.0
    sale = h.stored_sale()
    assert (sale.charges().brokerage, sale.charges().tax) == (20.0, 99.99)  # it was a delivery
    assert h.book.held() == ["RELIANCE"]
    h.check()


def test_the_auction_waits_for_the_days_prices(h: ShareHarness) -> None:
    stuck(h)
    h.at(THURSDAY, 18, 0)
    assert h.book.to_buy_in() == []
    h.at(FRIDAY, 15, 45)
    assert h.book.to_buy_in() == []
    h.at(FRIDAY, 16, 0)
    [due] = h.book.to_buy_in()
    assert (due.symbol, due.key, due.sold_on, due.on) == (
        "RELIANCE",
        RELIANCE.key,
        THURSDAY,
        FRIDAY,
    )


@pytest.mark.parametrize(
    ("highest", "last", "pays"),
    [(1150.0, 1000.0, 1200.0), (1209.9, 1000.0, 1209.9)],
)
def test_the_auction_costs_the_higher_of_the_two(
    h: ShareHarness, highest: float, last: float, pays: float
) -> None:
    """The highest price since the sale, or 20 % above the auction day's close."""
    stuck(h)
    h.at(MONDAY, 10, 0)
    [due] = h.book.to_buy_in()
    h.book.buy_in(due, highest=highest, close=last)
    [done] = h.book.store.closed_lots()
    assert (done.reason, done.sold_price, done.sold_day) == ("auction", pays, "2026-12-11")
    assert done.gross == round((999.9 - pays) * 100, 2)
    order = next(o for o in h.book.store.orders() if o.side == "BUY" and o.reason == "auction")
    c = order.charges()
    assert (c.penalty, c.brokerage, c.stamp) == (round(pays * 100 * 0.0005, 2), 0.0, 0.0)
    assert c.gst == round(c.penalty * 0.18, 2)
    assert h.bank.summary().blocked == 0.0
    assert h.book.to_buy_in() == []
    h.check()
    before = h.bank.summary()
    h.book.buy_in(due, highest=highest, close=last)  # answered twice
    h.restart()
    assert h.bank.summary() == before


def test_the_auction_is_on_the_next_settlement_day() -> None:
    h = ShareHarness(calendar=MarketCalendar(banks_shut=frozenset({FRIDAY})))
    h.price(999.9, 1000.0)
    stuck(h)
    assert h.book.positions("AUCTION")[0].lots[0].settles_on == "2026-12-14"
    h.at(MONDAY, 10, 0)
    assert h.book.to_buy_in() == []
    h.at(TUESDAY, 9, 0)
    assert [d.on for d in h.book.to_buy_in()] == [MONDAY]


def test_only_the_part_not_bought_back_goes_to_the_auction(h: ShareHarness) -> None:
    h.sell(100, product="INTRADAY")
    h.price(1099.8, 1099.9, size=8)
    h.at(THURSDAY, 15, 20)
    h.price(1099.9, 0.0)
    h.at(THURSDAY, 15, 30)
    assert h.book.positions("AUCTION")[0].qty == 60
    h.check()


def test_the_app_off_while_a_share_was_locked(h: ShareHarness) -> None:
    h.sell(100, product="INTRADAY")
    h.recorded[RELIANCE.key] = [Price(1099.9, h.now, 1099.9, None)]
    h.now += 86_400_000 * 4
    h.restart()
    assert h.book.positions("AUCTION")[0].qty == 100
    assert [d.on for d in h.book.to_buy_in()] == [FRIDAY]
    h.check()


def test_a_share_waiting_for_the_auction_can_be_traded_meanwhile(h: ShareHarness) -> None:
    stuck(h)
    h.at(FRIDAY, 10, 0)
    h.price(1099.0, 1099.5)
    h.buy(10)
    assert h.sell(5, product="INTRADAY").short
    assert h.book.positions("AUCTION")[0].qty == 100
    h.check()


def test_a_replay_sells_short_too(h: ShareHarness) -> None:
    r = ShareHarness(replay=True)
    r.now = h.now
    r.price(999.9, 1000.0)
    assert r.sell(10, product="INTRADAY").short
    r.at(date(2026, 12, 10), 15, 20)
    assert r.book.positions("INTRADAY") == []
    assert r.book.to_buy_in() == []
