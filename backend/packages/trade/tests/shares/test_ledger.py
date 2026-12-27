"""The share book's ledger (spec §8.12): what an order got is written whole, the order, its lots,
the charges and the bank's move, or not at all; and what was written is handed back for the book
to adopt. Here the ledger is called on its own, so the book in memory stays as it was."""

from __future__ import annotations

import sqlite3
from dataclasses import replace

import pytest

from tradedisha.testsupport.faults import refused_writes
from tradedisha.testsupport.share_book import ShareHarness
from tradedisha.trade.shares.fills import Fill
from tradedisha.trade.shares.orders import Order
from tradedisha.trade.shares.store import Levels

TABLES = ("paper_orders", "paper_fills", "share_lots", "bank_moves")


@pytest.fixture
def h() -> ShareHarness:
    """Reliance at 999.9 to 1,000 on a Thursday at 10:00, with ₹10 lakh in the bank."""
    h = ShareHarness()
    h.price(999.9, 1000.0)
    return h


def _waiting_purchase(h: ShareHarness, qty: int = 100) -> Order:
    """A purchase below the market: stored, and waiting."""
    order = h.buy(qty, 990.0)
    assert (order.state, order.filled) == ("open", 0)
    return order


def _stored(h: ShareHarness) -> tuple[object, ...]:
    store = h.book.store
    orders = store.orders()
    return (
        orders,
        [store.fills(o.id) for o in orders],
        store.open_lots(),
        store.closed_lots(),
        store.moves(),
        store.levels(),
    )


def test_a_part_filled_is_written_whole_and_handed_back(h: ShareHarness) -> None:
    order = _waiting_purchase(h)

    now, written = h.book.ledger.fill(order, [Fill(990.0, 40)], h.now)

    store = h.book.store
    assert (now.state, now.filled, now.value, now.left) == ("open", 40, 39_600.0, 60)
    assert now.reserved == now.needed() > 0
    assert store.order(order.id) == now
    assert store.fills(order.id) == [(h.now, Fill(990.0, 40))]
    [lot] = store.open_lots()
    assert (lot.order_id, lot.qty, lot.price, lot.product) == (order.id, 40, 990.0, "DELIVERY")
    assert lot.charges == now.charged > 0
    [move] = store.moves()
    assert (move.kind, move.order_id, move.qty) == ("BUY", order.id, 40)
    assert move.cash == round(-39_600.0 - now.charged, 2)
    assert (written.lots, written.levels, written.orders) == ([lot], {}, ())


def test_the_ledger_leaves_the_book_in_memory_to_the_book(h: ShareHarness) -> None:
    order = _waiting_purchase(h)
    h.book.ledger.fill(order, [Fill(990.0, 40)], h.now)
    assert h.book.lots == []
    assert h.book.orders == {order.id: order}


def test_the_last_part_ends_the_order(h: ShareHarness) -> None:
    order = _waiting_purchase(h)
    part, _ = h.book.ledger.fill(order, [Fill(990.0, 40)], h.now)
    done, written = h.book.ledger.fill(part, [Fill(990.0, 60)], h.now + 1_000)
    assert (done.state, done.filled, done.done_ts, done.reserved) == (
        "filled",
        100,
        h.now + 1_000,
        0.0,
    )
    [lot] = written.lots  # two parts at one price are one lot
    assert (lot.qty, lot.charges) == (100, done.charged)


@pytest.mark.parametrize("table", TABLES)
def test_a_fill_that_cannot_be_written_writes_nothing(h: ShareHarness, table: str) -> None:
    order = _waiting_purchase(h)
    before = _stored(h)
    with refused_writes(h.conn, table), pytest.raises(sqlite3.Error):
        h.book.ledger.fill(order, [Fill(990.0, 40)], h.now)
    assert _stored(h) == before
    assert not h.conn.in_transaction


def test_a_purchase_with_levels_sets_them_on_what_it_starts(h: ShareHarness) -> None:
    order = replace(_waiting_purchase(h), target=1_050.0, stop=950.0)
    _, written = h.book.ledger.fill(order, [Fill(990.0, 40)], h.now)
    levels = {("RELIANCE", "DELIVERY"): Levels(1_050.0, 950.0)}
    assert (written.levels, h.book.store.levels()) == (levels, levels)


def test_selling_everything_drops_the_levels_and_hands_back_the_purchase_made_cheaper(
    h: ShareHarness,
) -> None:
    """Sold the day they were bought, the shares are charged as intraday: the purchase is
    charged again, and comes back with the sale."""
    bought = h.buy(100, stop=950.0)
    assert bought.state == "filled"
    sale = h.sell(100, 1_010.0)  # above the market: it waits
    assert sale.state == "open"

    sold, written = h.book.ledger.fill(sale, [Fill(1_010.0, 100)], h.now)

    store = h.book.store
    assert (sold.state, sold.filled, sold.value) == ("filled", 100, 101_000.0)
    assert (written.lots, written.levels, store.levels()) == ([], {}, {})
    [purchase] = written.orders
    assert purchase == store.order(bought.id)
    assert (purchase.id, purchase.netted) == (bought.id, bought.value)
    assert purchase.charged < bought.charged
    [closed] = store.closed_lots()
    assert (closed.sale_id, closed.sold_price, closed.qty) == (sale.id, 1_010.0, 100)


@pytest.mark.parametrize("table", ["share_lots", "bank_moves", "share_levels"])
def test_a_sale_that_cannot_be_written_writes_nothing(h: ShareHarness, table: str) -> None:
    h.buy(100, stop=950.0)
    sale = h.sell(100, 1_010.0)
    before = _stored(h)
    with refused_writes(h.conn, table), pytest.raises(sqlite3.Error):
        h.book.ledger.fill(sale, [Fill(1_010.0, 100)], h.now)
    assert _stored(h) == before


def test_intraday_shares_nobody_took_are_delivered_and_paid_for(h: ShareHarness) -> None:
    bought = h.buy(10, product="INTRADAY")
    lots = h.book.store.open_lots()
    margin = sum(x.margin for x in lots)
    assert margin > 0

    written = h.book.ledger.left_open(lots, h.now + 60_000, owed=lambda lot: 0.0)

    store = h.book.store
    assert [(x.product, x.qty, x.margin) for x in written.lots] == [("DELIVERY", 10, 0.0)]
    assert written.lots == store.open_lots()
    order = store.order(bought.id)
    assert order is not None
    assert (order.netted, order.charged > bought.charged) == (0.0, True)
    move = store.moves()[-1]
    assert (move.kind, move.qty, move.held) == ("BUY", 10, -margin)
    assert move.cash == round(-bought.value - (order.charged - bought.charged), 2)
