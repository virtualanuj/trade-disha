"""Paper trades by hand through the API (spec §28.1): the ticket, the trade, its levels and its
close."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import publish
from tradedisha.testsupport.bullion import GOLD_KEY, attach_desk
from tradedisha.testsupport.trade import manager_of


def test_a_gold_future_by_hand_through_the_api(client: TestClient) -> None:
    _, desk = attach_desk(client)
    publish(client, Tick(key=GOLD_KEY, ts=epoch_ms_now(), ltp=135_000.0))

    q = client.get("/api/paper-trades/ticket?index=GOLD&direction=SELL_FUT").json()
    assert (q["ltp"], q["target"], q["stop"], q["refusal"]) == (
        135_000.0,
        133_650.0,
        136_350.0,
        None,
    )
    r = client.post("/api/paper-trades/manual", json={"index": "GOLD", "direction": "SELL_FUT"})
    assert r.status_code == 201, r.text
    assert r.json()["id"] in manager_of(desk.book).open_trades
    assert r.json()["manual"] is True


def test_a_ticket_with_no_mcx_prices_says_why(client: TestClient) -> None:
    r = client.get("/api/paper-trades/ticket?index=GOLD&direction=BUY_FUT")  # the fixture has none
    assert (r.status_code, r.json()["detail"]) == (409, "bullion is not loaded")
