"""Company events through the API, on the synthetic feed (spec §30.2): HDFC Bank and TCS pay a
dividend every month, and the rest is stored before the app starts."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.core.engine.trading import Price
from tradedisha.core.main import create_app
from tradedisha.core.store.db import connect
from tradedisha.testsupport.app import (
    accept_disclaimer,
    feed_session,
    next_frame,
    read_hello,
    wait_until,
)
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.share_book import FRIDAY, RELIANCE, THURSDAY, TUESDAY, ShareHarness
from tradedisha.testsupport.shares import wait_for_books
from tradedisha.trade.shares.lots import Lot
from tradedisha.trade.shares.store import ShareEvent, ShareStore

TODAY = ms_to_ist(epoch_ms_now()).date()
BOUGHT = TODAY - timedelta(days=40)


def _hold(store: ShareStore, symbol: str, qty: int, price: float) -> None:
    store.put_lot(
        Lot(
            id=symbol,
            symbol=symbol,
            key=f"NSE_EQ|{symbol}",
            product="DELIVERY",
            order_id=f"o-{symbol}",
            day=BOUGHT.isoformat(),
            settles_on=BOUGHT.isoformat(),
            ts=ist_ms(BOUGHT, 10),
            qty=qty,
            price=price,
            charges=0.0,
        )
    )


def _event(symbol: str, kind: Any, ex_day: date, **kw: Any) -> ShareEvent:  # noqa: ANN401
    values = {"label": kind.title(), "note": "as announced", "state": "coming", "seen_ts": 1} | kw
    return ShareEvent(symbol=symbol, kind=kind, ex_day=ex_day.isoformat(), **values)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """Ten Reliance gone ex-bonus today, with rights the trader must see to, and HDFC Bank."""
    settings = app_settings("shares", tmp_path, synthetic_shares=3)
    conn = connect(settings.db_path)
    store = ShareStore(conn)
    _hold(store, "RELIANCE", 10, 2_900.0)
    _hold(store, "HDFCBANK", 20, 1_700.0)
    store.add_event(_event("RELIANCE", "BONUS", TODAY, gives=2, per=1))
    store.add_event(_event("RELIANCE", "OTHER", TODAY, label="Rights", state="by_hand"))
    conn.close()
    with TestClient(create_app(settings)) as c:
        accept_disclaimer(c)
        wait_for_books(feed_session(c))
        yield c


def _book(client: TestClient) -> dict[str, Any]:
    out: dict[str, Any] = client.get("/api/share-book").json()
    return out


def _held(client: TestClient, symbol: str) -> dict[str, Any]:
    [held] = [p for p in _book(client)["holdings"] if p["symbol"] == symbol]
    return dict(held)


def test_the_book_carries_what_was_done_and_what_waits(client: TestClient) -> None:
    held = _held(client, "RELIANCE")
    assert (held["qty"], held["locked"], held["sellable"]) == (20, 10, 10)
    assert held["cost"] == 29_000.0
    assert [(x["qty"], x["bonus"]) for x in held["lots"]] == [(10, False), (10, True)]
    done = {(e["symbol"], e["label"]): e for e in _book(client)["events"]}
    bonus, rights = done["RELIANCE", "Bonus"], done["RELIANCE", "Rights"]
    assert (bonus["state"], bonus["qty"], bonus["added"]) == ("applied", 10, 10)
    assert (rights["state"], rights["note"]) == ("by_hand", "as announced")


def test_a_dividend_listed_by_the_broker_comes_and_is_paid(client: TestClient) -> None:
    """The month's own went ex since the purchase, and the next is still to come."""

    def listed() -> list[dict[str, Any]]:
        return [e for e in _book(client)["events"] if e["symbol"] == "HDFCBANK"]

    wait_until(lambda: any(e["state"] == "coming" for e in listed()))
    coming = next(e for e in listed() if e["state"] == "coming")
    assert (coming["kind"], coming["amount"]) == ("DIVIDEND", 19.5)
    assert coming["ex_day"] > TODAY.isoformat()


def test_the_days_dividends_are_in_the_day_and_the_history(tmp_path: Path) -> None:
    settings = app_settings("shares", tmp_path, synthetic_shares=3)
    conn = connect(settings.db_path)
    _hold(ShareStore(conn), "RELIANCE", 1_000, 2_900.0)
    ShareStore(conn).add_event(_event("RELIANCE", "DIVIDEND", TODAY, amount=12.0))
    conn.close()
    with TestClient(create_app(settings)) as c:
        accept_disclaimer(c)
        [paid] = c.get("/api/paper-trades/day").json()["share_events"]
        assert (paid["gross"], paid["tax"], paid["net"]) == (12_000.0, 1_200.0, 10_800.0)
        assert paid["pays_on"] > TODAY.isoformat()
        before = TODAY - timedelta(days=1)
        assert (
            c.get("/api/paper-trades/day", params={"day": before.isoformat()}).json()[
                "share_events"
            ]
            == []
        )
        history = c.get("/api/share-book/history", params={"from": TODAY.isoformat()}).json()
        assert history["events"] == [paid]
        gone = c.get("/api/share-book/history", params={"to": before.isoformat()}).json()
        assert gone["events"] == []
        rows = c.get("/api/bank/statement", params={"kind": "DIVIDEND"}).json()["rows"]
        assert [(r["trading_symbol"], r["qty"]) for r in rows] == [("RELIANCE", 1_000)]


def test_an_event_that_waits_is_dismissed(client: TestClient) -> None:
    [rights] = [e for e in _book(client)["events"] if e["state"] == "by_hand"]
    url = f"/api/share-book/events/{rights['id']}"
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        left = client.delete(url).json()["events"]
        assert "by_hand" not in {e["state"] for e in left}
        next_frame(ws, "share_book", lambda p: all(e["state"] != "by_hand" for e in p["events"]))
    again = client.delete(url)
    assert (again.status_code, again.json()["detail"]) == (404, "no such event waits for you")


def test_a_holding_is_corrected_by_hand(client: TestClient) -> None:
    before = client.get("/api/bank").json()["balance"]
    url = "/api/share-book/holdings/RELIANCE"
    r = client.put(url, json={"qty": 25, "average": 1_300.0, "cash": -500.0})
    assert r.status_code == 200, r.text
    held = _held(client, "RELIANCE")
    assert (held["qty"], held["average"], held["cost"]) == (25, 1_300.0, 32_500.0)
    assert client.get("/api/bank").json()["balance"] == pytest.approx(before - 500.0)
    assert not [e for e in _book(client)["events"] if e["state"] == "by_hand"]
    none = client.put(url, json={"qty": 5, "average": 0.0})
    assert (none.status_code, none.json()["detail"]) == (409, "give what the shares cost each")
    assert client.put(url, json={"qty": -1, "average": 5.0}).status_code == 422
    away = client.put("/api/share-book/holdings/NOPE", json={"qty": 1, "average": 5.0})
    assert away.status_code == 404


def test_the_tax_report_puts_the_purchase_on_the_shares_bought(tmp_path: Path) -> None:
    """Spec §30.8: ten bought, thirty given, all forty sold by one order. The transaction tax of
    the purchase is that of all of it, and none of it is on the shares given."""
    settings = app_settings("shares", tmp_path, synthetic_shares=3)
    conn = connect(settings.db_path)
    h = ShareHarness(conn=conn)
    h.price(999.0, 1_000.0)
    h.buy(10)
    h.recorded[RELIANCE.key] = [Price(1_000.0, ist_ms(THURSDAY, 15, 29), 999.0, 1_000.0)]
    h.quotes.clear()
    h.now = ist_ms(FRIDAY, 9)
    h.restart()
    h.book.on_events("RELIANCE", [CompanyEvent("BONUS", FRIDAY, "Bonus", "3:1", gives=4, per=1)])
    h.now = ist_ms(TUESDAY, 9)
    h.restart()
    h.at(TUESDAY, 9, 15)
    h.price(300.0, 300.1)
    assert h.sell(40).state == "filled"
    conn.close()

    with TestClient(create_app(settings)) as c:
        accept_disclaimer(c)
        rows = c.get("/api/share-book/tax", params={"year": 2026}).json()["rows"]
    own, given = sorted(rows, key=lambda r: r["bonus"])
    assert [(r["qty"], r["cost"], r["proceeds"]) for r in (own, given)] == [
        (10, 10_000.0, 3_000.0),
        (30, 0.0, 9_000.0),
    ]
    assert (own["bought"], given["bought"]) == (THURSDAY.isoformat(), TUESDAY.isoformat())
    # 0.1 % of the purchase and of the sale; of the shares given, of their sale alone
    assert (own["transaction_tax"], given["transaction_tax"]) == (13.0, 9.0)
