"""Buying and selling shares on paper through the API, on the synthetic feed (spec §30.1)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.main import create_app
from tradedisha.core.store.db import connect
from tradedisha.testsupport.app import (
    accept_disclaimer,
    app_state,
    feed_session,
    next_frame,
    on_loop,
    read_hello,
    wait_until,
    ws_hub,
)
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.shares import shares_of, wait_for_books
from tradedisha.trade.shares.lots import Lot
from tradedisha.trade.shares.performance import PortfolioDay
from tradedisha.trade.shares.store import ShareStore


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(app_settings("shares", tmp_path, synthetic_shares=3))) as c:
        accept_disclaimer(c)
        wait_for_books(feed_session(c))
        yield c


def _order(client: TestClient, **kw: Any) -> dict[str, Any]:  # noqa: ANN401
    body = {"symbol": "RELIANCE", "side": "BUY", "qty": 10, **kw}
    r = client.post("/api/share-book", json=body)
    assert r.status_code == 201, r.text
    out: dict[str, Any] = r.json()
    return out


def _held(client: TestClient) -> dict[str, Any]:
    book = client.get("/api/share-book").json()
    return {p["symbol"]: p["qty"] for p in book["holdings"] + book["positions"]}


def test_the_ticket_says_what_an_order_would_cost(client: TestClient) -> None:
    q = {"symbol": "reliance", "side": "BUY", "qty": 10}
    t = client.get("/api/share-book/ticket", params=q).json()
    assert (t["symbol"], t["name"], t["tick"], t["lot"]) == (
        "RELIANCE",
        "Reliance Industries",
        0.1,
        1,
    )
    assert t["refusal"] is None
    assert t["value"] == pytest.approx(t["price"] * 10, abs=0.2)
    assert t["needed"] == pytest.approx(t["value"] + t["cost"], abs=0.02)
    assert t["cost"] == pytest.approx(sum(c["amount"] for c in t["charges"]))
    assert t["margin_pct"] == 20.0
    intraday = client.get("/api/share-book/ticket", params={**q, "product": "INTRADAY"}).json()
    assert intraday["needed"] < t["needed"] / 4
    sale = client.get("/api/share-book/ticket", params={**q, "side": "SELL"}).json()
    assert sale["refusal"] == "no RELIANCE is held"
    assert client.get("/api/share-book/ticket", params={**q, "symbol": "NOPE"}).status_code == 404


def test_a_purchase_and_its_sale_reach_every_page_and_the_bank(client: TestClient) -> None:
    before = client.get("/api/bank").json()["balance"]
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)["payload"]
        assert hello["share_book"]["holdings"] == []
        o = _order(client)
        assert (o["state"], o["filled"], o["average"]) == ("filled", 10, o["value"] / 10)
        frame = next_frame(ws, "share_book", lambda p: bool(p["holdings"]))["payload"]
        [held] = frame["holdings"]
        assert (held["qty"], held["sellable"], held["cost"]) == (10, 10, o["value"])
        assert held["net"] < held["gross"]
        bank = next_frame(ws, "bank")["payload"]
        assert bank["balance"] == pytest.approx(before - o["value"] - o["charged"])
        assert bank["shares_at_cost"] == o["value"]
    sale = _order(client, side="SELL")
    assert _held(client) == {}
    book = client.get("/api/share-book").json()
    assert [(x["qty"], x["intraday"], x["days_held"]) for x in book["closed"]] == [(10, True, 0)]
    history = client.get("/api/share-book/history").json()
    assert [x["id"] for x in history["orders"]] == [sale["id"], o["id"]]
    assert sum(f["qty"] for f in history["fills"][o["id"]]) == 10
    assert history["closed"] == book["closed"]
    day = client.get("/api/paper-trades/day").json()
    assert day["shares"] == book["closed"]
    rows = client.get("/api/bank/statement", params={"index": "SHARES"}).json()["rows"]
    assert [(r["kind"], r["trading_symbol"], r["qty"], r["own"]) for r in rows] == [
        ("BUY", "RELIANCE", 10, True),
        ("SELL", "RELIANCE", 10, True),
    ]
    assert day["cash"]["end"] == rows[-1]["balance"]


def test_a_limit_order_waits_is_changed_and_withdrawn(client: TestClient) -> None:
    low = client.get(
        "/api/share-book/ticket", params={"symbol": "RELIANCE", "side": "BUY", "qty": 1}
    ).json()["lower_circuit"]
    o = _order(client, limit=low)
    assert (o["state"], o["filled"]) == ("open", 0)
    bank = client.get("/api/bank").json()
    assert bank["on_orders"] == o["reserved"] > 0
    changed = client.patch(f"/api/share-book/{o['id']}", json={"qty": 5, "limit": low}).json()
    assert (changed["qty"], changed["limit"]) == (5, low)
    assert client.delete(f"/api/share-book/{o['id']}").json()["state"] == "withdrawn"
    again = client.delete(f"/api/share-book/{o['id']}")
    assert (again.status_code, again.json()["detail"]) == (409, "the order is not waiting any more")
    assert client.delete("/api/share-book/nope").status_code == 404


def test_an_order_placed_with_no_page_open_does_not_silence_the_next(client: TestClient) -> None:
    low = client.get(
        "/api/share-book/ticket", params={"symbol": "RELIANCE", "side": "BUY", "qty": 1}
    ).json()["lower_circuit"]
    hub = ws_hub(client)
    first = _order(client, limit=low)
    wait_until(lambda: not hub._immediate, what="its frames to be dropped")
    with client.websocket_connect("/ws") as ws:
        book = read_hello(ws)["payload"]["share_book"]
        assert [o["id"] for o in book["orders"]] == [first["id"]]
        second = _order(client, limit=low)
        frames = (json.loads(ws.receive_text()) for _ in range(10))
        book = next((f["payload"] for f in frames if f["type"] == "share_book"), None)
        assert book is not None, "the page was not told of its order"
        assert {o["id"] for o in book["orders"]} == {first["id"], second["id"]}


@pytest.mark.parametrize(
    ("symbol", "why", "no_mtf"),
    [
        ("RELINFRA", *["its series, BE, is traded for delivery only"] * 2),
        (
            "STEELCITY",
            "the broker takes no intraday orders in it",
            "the broker does not lend on it",
        ),
    ],
)
def test_a_share_without_intraday_or_funding_says_why(
    client: TestClient, symbol: str, why: str, no_mtf: str
) -> None:
    client.post(f"/api/shares/{symbol}")
    q = {"symbol": symbol, "side": "BUY", "qty": 1}
    t = client.get("/api/share-book/ticket", params=q).json()
    assert (t["margin_pct"], t["no_intraday"]) == (None, why)
    assert (t["mtf_pct"], t["no_mtf"]) == (None, no_mtf)


def test_a_refused_order_says_why(client: TestClient) -> None:
    r = client.post("/api/share-book", json={"symbol": "RELIANCE", "side": "SELL", "qty": 1})
    assert (r.status_code, r.json()["detail"]) == (409, "no RELIANCE is held")


def test_levels_are_set_on_a_holding(client: TestClient) -> None:
    o = _order(client)
    far = round(o["average"] * 1.05, 1)
    put = "/api/share-book/levels/DELIVERY/RELIANCE"
    r = client.put(put, json={"target": far, "stop": None})
    assert r.json() == {"target": far, "stop": None}
    [held] = client.get("/api/share-book").json()["holdings"]
    assert (held["target"], held["stop"]) == (far, None)
    assert client.put(put, json={"target": 1.0}).status_code == 409


def test_a_held_share_stays_on_the_list(client: TestClient) -> None:
    client.post("/api/shares/TATAINVEST")
    part = shares_of(feed_session(client))
    wait_until(lambda: part.quote("NSE_EQ|TATAINVEST") is not None)
    wait_for_books(feed_session(client))
    _order(client, symbol="TATAINVEST", qty=1, product="INTRADAY")
    r = client.delete("/api/shares/TATAINVEST")
    assert r.status_code == 409
    assert "is held" in r.json()["detail"]


def test_what_is_held_survives_a_restart(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/shares/IDEAFORGE")
    wait_for_books(feed_session(client))
    _order(client, symbol="IDEAFORGE", qty=3)
    client.__exit__()
    with TestClient(create_app(app_settings("shares", tmp_path, synthetic_shares=3))) as again:
        assert _held(again) == {"IDEAFORGE": 3}


def test_a_short_sale_and_its_purchase_reach_the_page(client: TestClient) -> None:
    q = {"symbol": "RELIANCE", "side": "SELL", "qty": 10, "product": "INTRADAY"}
    t = client.get("/api/share-book/ticket", params=q).json()
    assert (t["short"], t["held"], t["refusal"]) == (True, 0, None)
    assert t["needed"] == pytest.approx(t["value"] * 0.2 + t["cost"], abs=0.02)
    o = _order(client, side="SELL", product="INTRADAY")
    assert (o["short"], o["state"]) == (True, "filled")
    [pos] = client.get("/api/share-book").json()["positions"]
    assert (pos["short"], pos["qty"], pos["cost"]) == (True, 10, o["value"])
    t = client.get("/api/share-book/ticket", params={**q, "side": "BUY"}).json()
    assert (t["short"], t["held"], t["sellable"], t["needed"]) == (True, 10, 10, 0)
    _order(client, product="INTRADAY")
    book = client.get("/api/share-book").json()
    assert (book["positions"], book["auctions"]) == ([], [])
    [done] = book["closed"]
    assert (done["short"], done["intraday"], done["price"]) == (True, True, o["average"])
    kinds = [r["kind"] for r in client.get("/api/bank/statement").json()["rows"]]
    assert kinds.count("MARGIN") == kinds.count("RELEASE") == 1


def test_nobody_asks_for_an_auction(client: TestClient) -> None:
    body = {"symbol": "RELIANCE", "side": "BUY", "qty": 1, "product": "AUCTION"}
    assert client.post("/api/share-book", json=body).status_code == 422
    assert client.put("/api/share-book/levels/AUCTION/RELIANCE", json={}).status_code == 422


def test_a_short_that_waits_for_the_auction_is_shown(tmp_path: Path) -> None:
    """Sold today, for an auction the prices of which are not out."""
    settings = app_settings("shares", tmp_path, synthetic_shares=3)
    today = ms_to_ist(epoch_ms_now()).date()
    conn = connect(settings.db_path)
    ShareStore(conn).put_lot(
        Lot(
            id="s",
            symbol="RELIANCE",
            key="NSE_EQ|RELIANCE",
            product="AUCTION",
            order_id="o",
            day=today.isoformat(),
            settles_on=(today + timedelta(days=4)).isoformat(),
            ts=ist_ms(today, 10),
            qty=10,
            price=2_900.0,
            charges=40.0,
            margin=6_000.0,
            short=True,
        )
    )
    conn.close()
    with TestClient(create_app(settings)) as client:
        accept_disclaimer(client)
        wait_for_books(feed_session(client))
        [pos] = client.get("/api/share-book").json()["auctions"]
        assert (pos["product"], pos["short"], pos["margin"]) == ("AUCTION", True, 6_000.0)
        assert (pos["sellable"], pos["gross"]) == (0, None)
        assert pos["ltp"] is not None


def test_shares_bought_with_borrowed_money_and_the_loan_paid_off(client: TestClient) -> None:
    q = {"symbol": "RELIANCE", "side": "BUY", "qty": 10, "product": "MTF"}
    t = client.get("/api/share-book/ticket", params=q).json()
    assert (t["mtf_pct"], t["no_mtf"], t["interest"]) == (23.39, None, 20.0)
    assert t["borrowed"] == pytest.approx(t["value"] * 0.7661, abs=0.02)
    o = _order(client, product="MTF")
    assert "Pledge fee" in [c["name"] for c in o["charges"]]
    book = client.get("/api/share-book").json()
    [p] = book["funded"]
    assert (p["qty"], p["call_due"], p["call_short"], book["interest"]) == (10, None, 0.0, 20.0)
    assert p["margin"] + p["borrowed"] == pytest.approx(o["value"])
    assert p["lots"][0]["borrowed"] == p["borrowed"]
    bank = client.get("/api/bank").json()
    assert (bank["borrowed"], bank["blocked"]) == (p["borrowed"], p["margin"])
    paid = client.post("/api/share-book/payoff/RELIANCE")
    assert paid.status_code == 200, paid.text
    assert (paid.json()["funded"], paid.json()["interest"]) == ([], 0.0)
    assert [(x["symbol"], x["borrowed"]) for x in paid.json()["holdings"]] == [("RELIANCE", 0.0)]
    again = client.post("/api/share-book/payoff/RELIANCE")
    assert (again.status_code, again.json()["detail"]) == (
        409,
        "no RELIANCE is held with borrowed money",
    )
    rows = client.get("/api/bank/statement", params={"index": "SHARES"}).json()["rows"]
    assert [r["kind"] for r in rows] == ["FUNDED", "PAYOFF"]


def test_the_portfolios_performance_is_read_from_its_evenings(client: TestClient) -> None:
    """Spec §30.7: the return over the evenings asked for, beside the index's."""
    empty = client.get("/api/share-book/performance").json()
    assert (empty["points"], empty["first_day"], empty["benchmark"]) == ([], None, "Nifty 50")

    store = ShareStore(app_state(client).conn)
    days = [
        PortfolioDay("2026-12-21", 1_000.0, 1_000.0, 0.0, 1_010.0, 0.0, 0.0, 0.0, 100.0),
        PortfolioDay("2026-12-22", 1_100.0, 1_000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 110.0),
        PortfolioDay("2026-12-23", 990.0, 1_000.0, 0.0, 0.0, 0.0, 0.0, 0.0, None),
    ]
    for d in days:
        on_loop(client, store.add_portfolio_day, d)

    body = client.get("/api/share-book/performance").json()
    assert body["first_day"] == "2026-12-21"
    assert [x["day"] for x in body["points"]] == ["2026-12-21", "2026-12-22", "2026-12-23"]
    assert [round(x["pct"], 6) for x in body["points"]] == [0.0, 10.0, -1.0]
    assert [x["benchmark_pct"] for x in body["points"]] == pytest.approx([0.0, 10.0, 10.0])
    assert (body["worth"], body["unrealised"], body["put_in"]) == (990.0, -10.0, 1_010.0)
    assert body["largest_fall_pct"] == pytest.approx(10.0)

    last = client.get("/api/share-book/performance?from=2026-12-23&to=2026-12-23").json()
    assert [x["day"] for x in last["points"]] == ["2026-12-23"]
    assert last["pct"] == pytest.approx(-10.0)  # from the evening before the range
    assert last["first_day"] == "2026-12-21"


def test_the_tax_report_has_a_years_sales_with_the_transaction_tax_apart(
    client: TestClient,
) -> None:
    """Spec §30.8: a share bought and sold the same day is intraday, at its orders' rates."""
    bought = _order(client)
    sale = _order(client, side="SELL")
    body = client.get("/api/share-book/tax").json()
    today = ms_to_ist(epoch_ms_now()).date()
    year = today.year if today.month > 3 else today.year - 1
    assert (body["year"], body["first"], body["last"]) == (
        year,
        f"{year}-04-01",
        f"{year + 1}-03-31",
    )
    assert body["years"] == [year]
    [row] = body["rows"]
    assert (row["group"], row["symbol"], row["qty"], row["days"]) == ("INTRADAY", "RELIANCE", 10, 0)
    assert (row["cost"], row["proceeds"]) == (bought["value"], sale["value"])
    # 0.025 % of an intraday sale, and nothing on the purchase
    assert row["transaction_tax"] == pytest.approx(sale["value"] * 0.00025, abs=0.01)
    # all the lot was charged, the purchase as intraday once it was sold the same day
    [sold] = client.get("/api/share-book").json()["closed"]
    assert row["charges"] + row["transaction_tax"] == pytest.approx(sold["charges"], abs=0.01)
    assert row["gain"] == pytest.approx(sale["value"] - bought["value"] - row["charges"], abs=0.01)
    totals = {t["group"]: t for t in body["totals"]}
    assert list(totals) == ["INTRADAY", "SHORT_TERM", "LONG_TERM"]
    assert (totals["INTRADAY"]["sales"], totals["INTRADAY"]["gain"]) == (1, row["gain"])
    assert totals["SHORT_TERM"]["sales"] == 0

    earlier = client.get("/api/share-book/tax", params={"year": year - 1}).json()
    assert (earlier["rows"], earlier["first"]) == ([], f"{year - 1}-04-01")
    assert client.get("/api/share-book/tax", params={"year": 1}).status_code == 422
