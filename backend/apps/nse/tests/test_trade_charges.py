"""A paper trade pays what a real one would (spec §29.2): each order's charges,
at the rates in force when it opened. Trades from before keep their flat cost."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse
from tradedisha.testsupport.paper import IndexPaperHarness, at
from tradedisha.trade.charges import order_charges
from tradedisha.trade.trade_store import PaperTradeStore

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _cheaper(h: IndexPaperHarness) -> None:
    h.trade = h.trade.model_copy(
        update={"charges": h.trade.charges.model_copy(update={"brokerage_per_order": 0.0})}
    )


def test_an_option_trade_pays_for_its_purchase_and_its_sale() -> None:
    h = IndexPaperHarness()
    trade = h.open(fill=101.0)
    assert trade.rates is not None
    bought = order_charges(trade.rates, 101.0 * trade.qty, sale=False).total
    # open: the round trip, as if it closed where it opened
    sold_flat = order_charges(trade.rates, 101.0 * trade.qty, sale=True).total
    assert trade.cost == round(bought + sold_flat, 2)

    h.now += 5_000
    h.tick(h.ce, 131.3)
    closed = h.updates[-1]
    sold = order_charges(trade.rates, 131.3 * trade.qty, sale=True).total
    assert closed.exit_reason == "TARGET"
    assert closed.cost == round(bought + sold, 2)
    assert closed.gross is not None
    assert closed.net == round(closed.gross - closed.cost, 2)


def test_a_trade_keeps_the_rates_it_opened_with() -> None:
    h = IndexPaperHarness()
    trade = h.open(fill=101.0)
    _cheaper(h)
    h.paper = h.new_manager()  # a restart between
    h.now += 5_000
    h.tick(h.ce, 101.0)
    closed = h.paper.close_manual(trade.id)
    assert dict(closed.charge_lines())["Brokerage"] == 40.0
    assert closed.cost == trade.cost


def test_the_square_off_costs_the_brokers_fee_and_closing_by_hand_does_not() -> None:
    by_hand, squared = IndexPaperHarness(), IndexPaperHarness()
    for h in (by_hand, squared):
        h.open(fill=101.0)
        h.now = at(15, 15)
        h.tick(h.ce, 101.0)
    hand = by_hand.paper.close_manual(next(iter(by_hand.paper.open_trades)))
    squared.paper.tick(squared.now)
    auto = squared.updates[-1]
    assert auto.exit_reason == "SQUARE_OFF"
    assert round(auto.cost - hand.cost, 2) == 59.0  # ₹50 and 18 % GST
    assert dict(auto.charge_lines())["Square-off fee"] == 50.0
    assert "Square-off fee" not in dict(hand.charge_lines())


def test_a_trade_from_before_the_charges_keeps_its_flat_cost() -> None:
    h = IndexPaperHarness()
    old = replace(h.open(fill=101.0), rates=None, cost=60.0)
    h.paper.store.upsert(old)
    h.paper = h.new_manager()
    assert h.paper.open_trades[old.id] == replace(old, best_price=old.best_price)
    h.now += 5_000
    h.tick(h.ce, 131.3)
    closed = h.updates[-1]
    assert (closed.cost, closed.net) == (60.0, round(30.3 * closed.qty - 60.0, 2))
    assert closed.charge_lines() == [("Flat cost", 60.0)]


def test_the_rates_are_stored_with_the_trade() -> None:
    h = IndexPaperHarness()
    trade = h.open(fill=101.0)
    assert PaperTradeStore(h.conn).get(trade.id) == trade


# -- through the API --------------------------------------------------------------------


def test_the_ticket_and_the_trade_list_their_charges(client: TestClient) -> None:
    state = app_state(client)
    hold_option_prices(client)
    chains = nse(client).chains
    assert chains is not None
    strike = chains.resolved["NIFTY"].atm
    q = client.get(
        "/api/paper-trades/ticket",
        params={"index": "NIFTY", "direction": "BUY_CE", "strike": strike},
    ).json()
    names = [line["name"] for line in q["charges"]]
    assert names == [
        "Brokerage",
        "Transaction tax",
        "Exchange fee",
        "SEBI fee",
        "Stamp duty",
        "GST",
    ]
    assert round(sum(line["amount"] for line in q["charges"]), 2) == q["cost"]
    out = q["exit_fixed"] + q["exit_pct"] / 100 * q["fill"] * q["qty"]
    assert q["entry_charges"] + out == pytest.approx(q["cost"], abs=0.04)

    signal_id = fire_index_signal(client)
    trade = client.post("/api/paper-trades", json={"signal_id": signal_id}).json()
    assert trade["live_net"] == round(trade["live_gross"] - trade["cost"], 2)
    assert round(sum(x["amount"] for x in trade["charges"]), 2) == trade["cost"]

    closed = client.post(f"/api/paper-trades/{trade['id']}/close").json()
    assert closed["net"] == round(closed["gross"] - closed["cost"], 2)
    assert state.conn.execute("SELECT rates FROM paper_trades").fetchone()[0] is not None
