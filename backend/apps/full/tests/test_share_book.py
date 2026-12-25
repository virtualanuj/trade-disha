"""The share book beside the other markets: one bank for every app of a home (spec §8.12)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.core.main import create_app
from tradedisha.testsupport.app import accept_disclaimer, feed_session
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.shares import wait_for_books


def test_an_app_without_shares_still_counts_them_in_the_bank(tmp_path: Path) -> None:
    with TestClient(create_app(app_settings("shares", tmp_path, synthetic_shares=3))) as c:
        accept_disclaimer(c)
        wait_for_books(feed_session(c))
        o = c.post("/api/share-book", json={"symbol": "INFY", "side": "SELL", "qty": 1})
        assert o.json()["detail"] == "INFY is not on the list of shares"
        o = c.post("/api/share-book", json={"symbol": "RELIANCE", "side": "BUY", "qty": 10})
        balance = c.get("/api/bank").json()["balance"]
    with TestClient(create_app(app_settings("bullion", tmp_path))) as other:
        assert other.get("/api/bank").json()["balance"] == balance
        book = other.get("/api/share-book").json()
        assert (book["holdings"], book["reason"]) == ([], "shares are not loaded")
        [row] = other.get("/api/bank/statement", params={"index": "SHARES"}).json()["rows"]
        assert (row["own"], row["order_id"]) == (False, o.json()["id"])
    # and it is still held when shares run again, beside the others
    with TestClient(create_app(app_settings("full", tmp_path, synthetic_shares=3))) as again:
        [held] = again.get("/api/share-book").json()["holdings"]
        assert (held["symbol"], held["qty"]) == ("RELIANCE", 10)
