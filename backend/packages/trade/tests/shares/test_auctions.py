"""Paper orders outside continuous trading: overnight, in the opening and the closing auction,
and in the session at the closing price (spec §8.16)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.share_book import (
    FRIDAY,
    MONDAY,
    RELIANCE,
    SME,
    T2T,
    THURSDAY,
    ShareHarness,
)
from tradedisha.trade.paper_trade import PaperError
from tradedisha.trade.shares.auctions import AuctionWatch, Matched, allot
from tradedisha.trade.shares.lots import Product


@pytest.fixture
def h() -> ShareHarness:
    """Thursday evening: the market closed at 100."""
    h = ShareHarness()
    h.at(THURSDAY, 15, 0)
    h.price(99.9, 100.0, ltp=100.0)
    h.at(THURSDAY, 21, 0)
    return h


def morning(h: ShareHarness, hour: int = 9, minute: int = 1) -> None:
    h.at(FRIDAY, hour, minute)
    h.new_day()
    h.gathers(100.0, 10)


def opens(h: ShareHarness, price: float, traded: int = 100_000) -> None:
    """The opening auction matches at 09:08:30."""
    h.at(FRIDAY, 9, 8, 30)
    h.matches(price, traded)


# -- the share of an auction that is ours ----------------------------------------------------


def test_market_orders_come_first_and_then_the_better_limits(h: ShareHarness) -> None:
    at_101 = h.buy(50, 101.0)
    at_103 = h.buy(50, 103.0)
    at_market = h.buy(50)
    got = allot([at_101, at_103, at_market], Matched(100.0, 120))
    assert got == {at_market.id: 50, at_103.id: 50, at_101.id: 20}


def test_a_limit_at_just_the_auctions_price_gets_nothing(h: ShareHarness) -> None:
    """Its place in the queue is not known."""
    at, better = h.buy(50, 100.0), h.buy(50, 100.1)
    assert allot([at, better], Matched(100.0, 500)) == {better.id: 50}


def test_an_auction_is_known_on_its_own_day_alone(h: ShareHarness) -> None:
    watch = AuctionWatch()
    last = Tick(key=RELIANCE.key, ltp=100.0, ts=h.now, iep=101.0, ieq=500, ref_price=100.0)
    watch.see(THURSDAY, "opening", last)
    watch.see(THURSDAY, "closing", last)
    assert watch.opening(THURSDAY, RELIANCE.key, over=True) == Matched(101.0, 500)
    assert watch.closing(THURSDAY, RELIANCE.key) == Matched(101.0, 500)
    assert watch.reference(THURSDAY, RELIANCE.key) == 100.0
    assert watch.opening(FRIDAY, RELIANCE.key, over=True) is None
    assert watch.closing(FRIDAY, RELIANCE.key) is None
    assert watch.reference(FRIDAY, RELIANCE.key) is None
    assert not watch.saw_opening(FRIDAY, RELIANCE.key)
    assert not watch.saw_closing(FRIDAY, RELIANCE.key)


# -- overnight -------------------------------------------------------------------------------


def test_an_order_placed_at_night_is_for_the_next_trading_day(h: ShareHarness) -> None:
    o = h.buy(10)
    assert (o.state, o.day, o.filled) == ("open", FRIDAY.isoformat(), 0)
    h.at(FRIDAY, 21, 0)
    assert h.buy(10).day == MONDAY.isoformat()
    h.check()


def test_a_night_order_waits_through_a_restart_and_ticks(h: ShareHarness) -> None:
    o = h.buy(10)
    h.restart()
    h.price(99.0, 99.1)  # the snapshot of a socket that connects again
    h.at(THURSDAY, 23, 0)
    assert h.stored(o).state == "open"
    assert h.stored(o).filled == 0


def test_a_night_market_order_keeps_the_most_it_could_cost_free(h: ShareHarness) -> None:
    """The day's upper limit is 10 % over the close, and that is what the exchange reckons it
    at; a limit order is reckoned at its limit."""
    o, limit = h.buy(100), h.buy(100, 98.0)
    assert o.reserved == pytest.approx(11_000 + o.all_charges().total)
    assert limit.reserved == pytest.approx(9_800 + limit.all_charges().total)
    q = h.book.quote(h.request("BUY", 100))
    assert (q.price, q.value) == (100.0, 10_000.0)  # what it would most likely be
    assert q.needed == o.reserved
    assert (q.phase, q.day) == ("overnight", FRIDAY.isoformat())


def test_a_night_order_needs_the_money(h: ShareHarness) -> None:
    with pytest.raises(PaperError, match="not enough money"):
        h.buy(9_500)  # 9.5 lakh at the close, 10.45 at the upper limit; the bank has 10


def test_a_night_order_needs_no_feed(h: ShareHarness) -> None:
    h.feed_live = h.connected = False
    assert h.buy(1).state == "open"


@pytest.mark.parametrize("product", ["DELIVERY", "INTRADAY", "MTF"])
def test_any_product_can_be_ordered_at_night(h: ShareHarness, product: Product) -> None:
    """The last time for an intraday order is the day's own."""
    assert h.buy(1, product=product).state == "open"


def test_a_night_order_can_be_changed_and_taken_back(h: ShareHarness) -> None:
    o = h.buy(10, 98.0)
    changed = h.book.change(o.id, qty=20, limit=97.0)
    assert (changed.qty, changed.limit, changed.day) == (20, 97.0, FRIDAY.isoformat())
    assert h.book.withdraw(o.id).state == "withdrawn"
    assert h.bank.summary().on_orders == 0


def test_a_trade_to_trade_share_that_settles_tomorrow_can_be_sold_tonight(h: ShareHarness) -> None:
    h.at(THURSDAY, 11, 0)
    h.price(99.0, 100.0, terms=T2T)
    h.buy(10, symbol="SLOW")
    with pytest.raises(PaperError, match="delivery only"):
        h.sell(10, symbol="SLOW")
    h.at(THURSDAY, 21, 0)
    assert h.sell(10, symbol="SLOW").day == FRIDAY.isoformat()


def test_a_night_order_waits_for_its_own_days_auction() -> None:
    """The app has run since that morning, whose auction it saw."""
    h = ShareHarness()
    h.at(THURSDAY, 9, 1)
    h.new_day()
    h.gathers(103.0, 10)
    h.at(THURSDAY, 9, 8, 30)
    h.matches(103.0, 100_000)
    h.at(THURSDAY, 21, 0)
    o = h.buy(10)
    h.at(FRIDAY, 0, 0, 1)
    assert (h.stored(o).state, h.stored(o).filled) == ("open", 0)
    morning(h)
    assert h.stored(o).filled == 0
    opens(h, 101.0)
    assert (h.stored(o).state, h.stored(o).average) == ("filled", 101.0)
    h.check()


def test_a_replay_has_no_next_day() -> None:
    h = ShareHarness(replay=True)
    h.at(THURSDAY, 15, 0)
    h.price(99.9, 100.0)
    h.at(THURSDAY, 21, 0)
    with pytest.raises(PaperError, match="replay"):
        h.buy(1, product="INTRADAY")


# -- the opening auction ------------------------------------------------------------------------


def test_everyone_trades_at_the_opening_auctions_price(h: ShareHarness) -> None:
    market, limit = h.buy(10), h.buy(10, 103.0)
    morning(h)
    third = h.buy(10)
    opens(h, 101.5)
    for o in (market, limit, third):
        got = h.stored(o)
        assert (got.state, got.average, got.quality) == ("filled", 101.5, "live")
    assert {x.day for x in h.book.lots} == {FRIDAY.isoformat()}
    assert h.bank.summary().on_orders == 0
    h.check()


def test_nothing_trades_while_the_auction_gathers_orders(h: ShareHarness) -> None:
    """The volume it shows is only what would trade."""
    o = h.buy(10)
    morning(h)
    h.gathers(101.0, 500)
    h.at(FRIDAY, 9, 7)
    h.gathers(101.0, 800)
    h.at(FRIDAY, 9, 8, 10)
    h.gathers(101.0, 900)
    assert h.stored(o).filled == 0


def test_limits_the_auction_did_not_reach_go_on_to_the_market(h: ShareHarness) -> None:
    at, below = h.buy(10, 101.5), h.buy(10, 99.0)
    morning(h)
    opens(h, 101.5)
    assert (h.stored(at).filled, h.stored(below).filled) == (0, 0)
    h.at(FRIDAY, 9, 15)
    h.price(101.4, 101.6, traded=5)
    h.price(101.3, 101.4, traded=5)
    assert (h.stored(at).average, h.stored(below).filled) == (101.5, 0)
    h.check()


def test_what_is_left_of_a_market_order_waits_at_the_auctions_price(h: ShareHarness) -> None:
    o = h.buy(100)
    morning(h)
    opens(h, 101.5, traded=60)
    got = h.stored(o)
    assert (got.filled, got.limit, got.state) == (60, 101.5, "open")
    assert got.reserved == pytest.approx(40 * 101.5 + got.all_charges().total - got.charged)
    h.at(FRIDAY, 9, 15)
    h.price(102.0, 102.1)
    assert h.stored(o).filled == 60
    h.price(101.0, 101.1)
    assert (h.stored(o).state, h.stored(o).average) == ("filled", 101.5)
    h.check()


def test_with_no_trade_in_the_auction_a_market_order_waits_at_the_last_close(
    h: ShareHarness,
) -> None:
    o = h.buy(10)
    h.at(FRIDAY, 9, 1)
    h.new_day()
    h.gathers(None)
    h.at(FRIDAY, 9, 15)
    h.price(100.4, 100.5)
    assert (h.stored(o).limit, h.stored(o).filled) == (100.0, 0)


def test_an_auction_whose_end_the_feed_did_not_send_trades_at_its_last_price(
    h: ShareHarness,
) -> None:
    o = h.buy(10)
    morning(h)
    h.at(FRIDAY, 9, 7, 59)
    h.gathers(101.2, 700)
    h.at(FRIDAY, 9, 15)
    h.price(101.9, 102.0)
    assert h.stored(o).average == 101.2


def test_with_the_app_off_at_the_open_an_order_meets_the_first_live_price(
    h: ShareHarness,
) -> None:
    market, limit = h.buy(10), h.buy(10, 99.0)
    h.at(FRIDAY, 9, 40)
    h.restart()
    h.price(104.9, 105.0)
    got = h.stored(market)
    assert (got.average, got.quality) == (105.0, "after_gap")
    assert h.stored(limit).state == "open"


def test_an_order_whose_whole_day_was_missed_lapses(h: ShareHarness) -> None:
    o = h.buy(10)
    h.at(MONDAY, 9, 30)
    h.restart()
    assert h.stored(o).state == "lapsed"


def test_the_shares_of_two_orders_come_out_of_one_auction(h: ShareHarness) -> None:
    first, second = h.buy(50), h.buy(50)
    morning(h)
    opens(h, 101.0, traded=70)
    assert (h.stored(first).filled, h.stored(second).filled) == (50, 20)


def test_a_limit_outside_the_new_days_limits_lapses(h: ShareHarness) -> None:
    o = h.buy(10, 120.0)
    morning(h)
    opens(h, 101.0)
    got = h.stored(o)
    assert got.state == "lapsed"
    assert got.note == "₹120 is outside today's limits, ₹90 to ₹110"
    assert h.bank.summary().on_orders == 0


def test_a_sale_of_more_than_is_held_by_then_lapses(h: ShareHarness) -> None:
    """As after a consolidation on the ex-date."""
    h.at(THURSDAY, 11, 0)
    h.price(99.9, 100.0)
    h.buy(100)
    h.at(THURSDAY, 21, 0)
    o = h.sell(100)
    (lot,) = h.book.store.open_lots()
    h.book.store.put_lot(replace(lot, qty=10, price=1_000.0))
    h.restart()
    morning(h)
    opens(h, 101.0)
    assert h.stored(o).state == "lapsed"
    assert "only 10 RELIANCE are held" in (h.stored(o).note or "")


def test_of_two_sales_of_more_than_is_held_by_then_the_later_lapses(h: ShareHarness) -> None:
    h.at(THURSDAY, 11, 0)
    h.price(99.9, 100.0)
    h.buy(100)
    h.at(THURSDAY, 21, 0)
    first = h.sell(50)
    h.at(THURSDAY, 21, 1)
    second = h.sell(50)
    (lot,) = h.book.store.open_lots()
    h.book.store.put_lot(replace(lot, qty=50, price=200.0))
    h.restart()
    morning(h)
    opens(h, 101.0)
    assert (h.stored(first).state, h.stored(second).state) == ("filled", "lapsed")
    assert h.book.lots == []


def test_an_order_released_at_the_open_is_not_looked_at_again(h: ShareHarness) -> None:
    """After a restart in the day it just waits, as any other."""
    o = h.buy(10, 99.0, product="INTRADAY")
    morning(h)
    opens(h, 101.0)
    h.at(FRIDAY, 15, 16)  # past the last time for a new one
    h.restart()
    h.price(100.0, 100.1)
    assert (h.stored(o).state, h.stored(o).quality) == ("open", "live")


def test_the_pre_opens_price_is_not_taken_for_yesterdays_close(
    h: ShareHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A share held overnight whose price halves in the opening auction is in doubt, though the
    app started after the auction."""
    h.at(THURSDAY, 11, 0)
    h.price(99.9, 100.0)
    h.buy(10)
    asked: list[int] = []

    def recorded(_key: str, before_ms: int) -> None:
        asked.append(before_ms)

    monkeypatch.setattr(h, "last_recorded", recorded)
    h.now = ist_ms(FRIDAY, 9, 12)
    h.restart()
    assert ist_ms(FRIDAY, 9, 0) - 1 in asked


def test_an_intraday_order_takes_the_new_days_margin(h: ShareHarness) -> None:
    o = h.buy(100, product="INTRADAY")
    h.terms["RELIANCE"] = replace(RELIANCE, margin_pct=50.0)
    morning(h)
    opens(h, 100.0)
    (lot,) = h.book.lots
    assert (h.stored(o).state, lot.margin) == ("filled", 5_000.0)
    h.check()


def test_an_intraday_order_in_a_share_with_no_intraday_that_day_lapses(h: ShareHarness) -> None:
    o = h.buy(100, product="INTRADAY")
    h.terms["RELIANCE"] = replace(RELIANCE, margin_pct=None, no_intraday="taken off the list")
    morning(h)
    opens(h, 100.0)
    assert h.stored(o).note == "no intraday in RELIANCE: taken off the list"


def test_an_order_in_a_share_with_a_new_isin_lapses(h: ShareHarness) -> None:
    o = h.buy(100)
    h.terms["RELIANCE"] = replace(RELIANCE, key="NSE_EQ|NEW")
    morning(h)
    opens(h, 100.0)
    assert (h.stored(o).state, h.stored(o).filled) == ("lapsed", 0)


def test_a_short_sale_in_the_opening_auction_is_bought_back_at_the_square_off(
    h: ShareHarness,
) -> None:
    o = h.sell(10, product="INTRADAY")
    morning(h)
    opens(h, 102.0)
    assert (h.stored(o).average, h.book.lots[0].short) == (102.0, True)
    h.at(FRIDAY, 15, 19)
    h.price(100.9, 101.0)
    h.at(FRIDAY, 15, 20)
    assert h.book.lots == []
    h.check()


def test_a_target_set_with_a_night_order_is_watched_from_the_open(h: ShareHarness) -> None:
    h.buy(10, target=103.0, stop=95.0)
    morning(h)
    opens(h, 101.0)
    assert len(h.book.lots) == 1
    h.at(FRIDAY, 9, 15)
    h.price(103.1, 103.2)
    assert h.book.lots == []


@pytest.mark.parametrize(
    ("minute", "limit", "wanted"),
    [
        (4, None, None),
        (5, None, "only limit orders now: the auction took market orders until 09:05"),
        (5, 101.0, None),
        (8, 101.0, "the opening auction is being worked out: orders again from 09:15"),
        (14, None, "the opening auction is being worked out: orders again from 09:15"),
    ],
)
def test_what_the_opening_auction_takes(
    h: ShareHarness, minute: int, limit: float | None, wanted: str | None
) -> None:
    morning(h, minute=minute)
    assert h.book.quote(h.request("BUY", 1, limit)).refusal == wanted


def test_the_opening_auction_needs_the_feed(h: ShareHarness) -> None:
    morning(h)
    h.connected = False
    assert h.book.quote(h.request("BUY", 1)).refusal == "feed is not live"


def test_what_the_exchange_lets_nobody_change(h: ShareHarness) -> None:
    market, limit = h.buy(10), h.buy(10, 99.0)
    morning(h, minute=6)
    with pytest.raises(PaperError, match="market orders cannot be changed or taken back now"):
        h.book.withdraw(market.id)
    h.book.change(limit.id, qty=20, limit=99.5)
    h.at(FRIDAY, 9, 9)
    with pytest.raises(PaperError, match="being worked out"):
        h.book.withdraw(limit.id)
    with pytest.raises(PaperError, match="being worked out"):
        h.book.change(limit.id, qty=5, limit=99.5)
    h.at(FRIDAY, 9, 15)
    assert h.book.withdraw(limit.id).state == "withdrawn"


@pytest.mark.parametrize("limit", [None, 102.0])
def test_a_night_order_whose_stop_the_auction_opens_below_lapses(
    h: ShareHarness, limit: float | None
) -> None:
    """Bought at 98 with a stop at 99, it would be sold at once."""
    o = h.buy(10, limit, stop=99.0)
    morning(h)
    opens(h, 98.0)
    got = h.stored(o)
    assert (got.state, got.filled) == ("lapsed", 0)
    assert got.note == "the stop ₹99 must be below the price ₹98"
    assert h.bank.summary().on_orders == 0


def test_a_night_limit_the_auction_did_not_reach_keeps_its_stop(h: ShareHarness) -> None:
    o = h.buy(10, 100.0, stop=99.0)
    morning(h)
    opens(h, 105.0)
    assert (h.stored(o).state, h.stored(o).stop) == ("open", 99.0)


# -- the closing auction --------------------------------------------------------------------------


@pytest.fixture
def day() -> ShareHarness:
    """Thursday at 15:29, with the price at 100."""
    h = ShareHarness()
    h.at(THURSDAY, 15, 29)
    h.price(99.9, 100.0, ltp=100.0, traded=50_000)
    return h


def closing(h: ShareHarness, minute: int = 32, *, iep: float = 100.5, ieq: int = 9_000) -> None:
    h.at(THURSDAY, 15, minute)
    h.gathers(iep, ieq, ref=100.0)


def closes(h: ShareHarness, price: float, traded: int = 100_000) -> None:
    """It matches at 15:39:30, and its trades are confirmed by 15:45."""
    h.at(THURSDAY, 15, 39, 30)
    h.matches(price, traded)
    h.at(THURSDAY, 15, 45)


def test_a_waiting_limit_goes_into_the_closing_auction(day: ShareHarness) -> None:
    buy, too_low = day.buy(10, 99.0), day.buy(10, 95.0)
    day.at(THURSDAY, 15, 30, 10)
    assert day.stored(buy).state == "open"
    closing(day)
    assert day.stored(buy).state == "open"
    assert day.stored(too_low).state == "lapsed"
    assert day.stored(too_low).note == "₹95 is outside the closing auction's limits, ₹97 to ₹103"
    closes(day, 98.6)
    got = day.stored(buy)
    assert (got.state, got.average) == ("filled", 98.6)
    day.check()


def test_what_the_closing_auction_does_not_take_lapses_at_the_close(day: ShareHarness) -> None:
    day.price(99.9, 0.0, ltp=100.0)  # no sellers: a market order waits
    market = day.buy(10)
    day.price(99.0, 100.0, terms=SME)
    other = day.buy(1200, 98.0, symbol="SMALL")
    day.at(THURSDAY, 15, 30)
    assert (day.stored(market).state, day.stored(other).state) == ("lapsed", "lapsed")


def test_orders_placed_in_the_closing_auction_trade_at_the_closing_price(
    day: ShareHarness,
) -> None:
    closing(day)
    market, limit, equal = day.buy(10), day.buy(10, 102.0), day.buy(10, 101.0)
    assert market.reserved == pytest.approx(1_030 + market.all_charges().total)  # 3 % over
    closes(day, 101.0)
    assert [day.stored(o).average for o in (market, limit, equal)] == [101.0, 101.0, None]
    assert (day.stored(equal).state, day.stored(equal).note) == (
        "lapsed",
        "the closing auction did not reach it",
    )
    assert day.bank.summary().on_orders == 0
    day.check()


def test_a_limit_changed_to_a_market_order_in_the_closing_auction_trades_in_it(
    day: ShareHarness,
) -> None:
    o = day.buy(10, 99.0)
    closing(day)
    changed = day.book.change(o.id, qty=20, limit=None)
    assert (changed.state, changed.limit) == ("open", None)
    day.at(THURSDAY, 15, 33)
    assert day.stored(o).state == "open"
    closes(day, 101.0)
    got = day.stored(o)
    assert (got.state, got.filled, got.average) == ("filled", 20, 101.0)
    day.check()


def test_an_order_whose_stop_the_closing_auction_ends_below_lapses(day: ShareHarness) -> None:
    o = day.buy(10, 99.0, stop=98.5)
    closing(day)
    closes(day, 98.0)
    got = day.stored(o)
    assert (got.state, got.filled) == ("lapsed", 0)
    assert got.note == "the stop ₹98.5 must be below the price ₹98"


def test_nothing_is_filled_before_the_closing_trades_are_confirmed(day: ShareHarness) -> None:
    closing(day)
    o = day.buy(10)
    day.at(THURSDAY, 15, 39, 30)
    day.matches(101.0, 5_000)
    assert day.stored(o).filled == 0


def test_a_closing_auction_fills_no_more_than_it_traded(day: ShareHarness) -> None:
    closing(day)
    o = day.buy(100)
    closes(day, 101.0, traded=30)
    assert (day.stored(o).filled, day.stored(o).state) == (30, "lapsed")
    day.check()


def test_a_closing_auction_whose_result_the_feed_did_not_send(day: ShareHarness) -> None:
    closing(day)
    o = day.buy(10)
    day.at(THURSDAY, 15, 37)
    day.gathers(100.8, 4_000, ref=100.0)
    day.at(THURSDAY, 15, 45)
    assert day.stored(o).average == 100.8


def test_a_closing_auction_in_which_nothing_trades(day: ShareHarness) -> None:
    day.at(THURSDAY, 15, 32)
    day.gathers(None, ref=100.0)
    o = day.buy(10)
    day.at(THURSDAY, 15, 45)
    assert (day.stored(o).state, day.stored(o).filled) == ("lapsed", 0)


def test_holdings_are_sold_in_the_closing_auction(day: ShareHarness) -> None:
    day.buy(10)
    closing(day)
    day.sell(10)
    closes(day, 101.0)
    assert day.book.lots == []
    assert day.stored_sale().average == 101.0
    day.check()


def test_outside_trading_a_holding_is_worth_the_last_price(day: ShareHarness) -> None:
    """The buyers and sellers last seen are those from before the auction."""

    def worth() -> tuple[float | None, float | None]:
        [held] = day.book.positions("DELIVERY")
        return held.close_price, held.value

    day.buy(100)
    assert worth() == (99.9, 9_990.0)  # what a buyer pays
    closing(day)
    assert worth() == (100.0, 10_000.0)
    closes(day, 101.0)
    assert worth() == (101.0, 10_100.0)
    day.at(THURSDAY, 21, 0)
    assert worth() == (101.0, 10_100.0)


def test_with_the_app_off_in_the_closing_auction_its_orders_lapse(day: ShareHarness) -> None:
    closing(day)
    o = day.buy(10)
    day.at(THURSDAY, 15, 34)
    day.now = day.now + 20 * 60_000  # 15:54, and nobody ticked the book in between
    day.restart()
    assert day.stored(o).state == "lapsed"
    assert day.stored(o).note == "the app did not see the closing auction"


@pytest.mark.parametrize(
    ("minute", "limit", "product", "wanted"),
    [
        (30, 100.0, "DELIVERY", "the closing auction takes orders from 15:31"),
        (31, None, "DELIVERY", None),
        (36, None, "DELIVERY", "only limit orders now: the auction took market orders until 15:36"),
        (36, 100.0, "MTF", None),
        (38, 100.0, "DELIVERY", "the closing auction is being worked out: orders again from 15:50"),
        (46, None, "DELIVERY", "the market is closed: orders again from 15:50"),
        (32, 104.0, "DELIVERY", "₹104 is outside the closing auction's limits, ₹97 to ₹103"),
        (32, 100.0, "INTRADAY", "no new intraday order after 15:15"),
    ],
)
def test_what_the_closing_auction_takes(
    day: ShareHarness, minute: int, limit: float | None, product: Product, wanted: str | None
) -> None:
    closing(day, minute)
    assert day.book.quote(day.request("BUY", 1, limit, product)).refusal == wanted


def test_a_share_with_no_closing_auction_waits_for_the_next_session(day: ShareHarness) -> None:
    day.price(99.0, 100.0, terms=SME)
    day.at(THURSDAY, 15, 32)
    refusal = day.book.quote(day.request("BUY", 1200, None, symbol="SMALL")).refusal
    assert refusal == "the market is closed: orders again from 15:50"


def test_targets_and_stops_wait_for_continuous_trading(day: ShareHarness) -> None:
    """The exchange takes no stop orders in an auction."""
    day.buy(10, stop=99.0)
    closing(day)
    closes(day, 98.0)
    assert len(day.book.lots) == 1


# -- at the closing price -----------------------------------------------------------------------


def after_close(h: ShareHarness) -> None:
    closing(h)
    closes(h, 101.0)
    h.at(THURSDAY, 15, 51)


def test_after_the_close_an_order_trades_at_the_closing_price_as_others_do(
    day: ShareHarness,
) -> None:
    after_close(day)
    o = day.buy(100)
    assert o.filled == 0
    assert o.reserved == pytest.approx(10_100 + o.all_charges().total)
    day.matches(101.0, 40)
    assert (day.stored(o).filled, day.stored(o).average) == (40, 101.0)
    day.matches(101.0, 500)
    assert (day.stored(o).filled, day.stored(o).average) == (100, 101.0)
    day.check()


def test_what_nobody_took_by_four_lapses(day: ShareHarness) -> None:
    after_close(day)
    o = day.buy(100)
    day.matches(101.0, 40)
    day.at(THURSDAY, 16, 0)
    assert (day.stored(o).state, day.stored(o).filled) == ("lapsed", 40)
    day.check()


@pytest.mark.parametrize(
    ("limit", "product", "wanted"),
    [
        (None, "MTF", None),
        (101.0, "DELIVERY", "after the close shares trade at the closing price: give no limit"),
        (None, "INTRADAY", "no new intraday order after 15:15"),
    ],
)
def test_what_is_taken_after_the_close(
    day: ShareHarness, limit: float | None, product: Product, wanted: str | None
) -> None:
    after_close(day)
    assert day.book.quote(day.request("BUY", 1, limit, product)).refusal == wanted


# -- what a day's end works out ------------------------------------------------------------------


def test_the_evenings_margin_is_at_the_closing_price(day: ShareHarness) -> None:
    """Of shares bought with borrowed money, those bought in the last sessions included."""
    day.buy(100, product="MTF")
    closing(day)
    day.buy(100, product="MTF")
    closes(day, 90.0)
    day.at(THURSDAY, 15, 59)
    assert {x.marked for x in day.book.lots} == {None}
    day.at(THURSDAY, 16, 0)
    assert {x.marked for x in day.book.lots} == {THURSDAY.isoformat()}
    held = sum(x.margin for x in day.book.lots)
    cost, borrowed = 100 * 100.0 + 100 * 90.0, 7_500 + 6_750
    assert held == pytest.approx(max(cost - borrowed, cost - 18_000 + 4_500))
    day.check()


def test_with_no_hours_kept_there_are_no_auctions() -> None:
    """The synthetic feed: an order at any hour meets the book at once."""
    h = ShareHarness(enforce_hours=False)
    h.at(THURSDAY, 8, 0)
    h.price(99.9, 100.0)
    assert h.buy(10).state == "filled"


def test_a_night_sale_gets_nothing_of_an_opening_far_from_the_close() -> None:
    """Shares held overnight are left alone at a price that does not fit the last close (spec
    §8.13): their sale waits, as their stop would."""
    h = ShareHarness()
    h.at(THURSDAY, 15, 0)
    h.price(99.9, 100.0, ltp=100.0)
    h.buy(100)
    h.recorded[RELIANCE.key] = [Price(100.0, h.now, 99.9, 100.0)]
    h.at(THURSDAY, 21, 0)
    o = h.sell(100)
    h.now = ist_ms(FRIDAY, 9, 1)
    h.restart()  # a new day is a new session
    h.new_day()
    h.gathers(60.0, 10)
    h.at(FRIDAY, 9, 8, 30)
    h.matches(60.0, 100_000)  # two fifths down, and no event was listed
    assert h.stored(o).filled == 0
    h.at(FRIDAY, 9, 16)
    h.price(99.9, 100.0, ltp=100.0)  # a price that fits the close: it is sold after all
    assert h.stored(o).filled == 100
    h.check()
