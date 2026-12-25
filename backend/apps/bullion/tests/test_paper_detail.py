"""One paper trade with the signal it came from: the Trade page's detail."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.testsupport.bullion import attach_desk, gold_minute


def test_a_bullion_trade_resolves_through_the_same_endpoint(client: TestClient) -> None:
    attach_desk(client)
    gold_minute(client)
    sid = str(client.get("/api/signals/active").json()[0]["id"])
    r = client.post("/api/paper-trades", json={"signal_id": sid})
    assert r.status_code == 201, r.text

    body = client.get(f"/api/paper-trades/{r.json()['id']}").json()
    assert (body["trade"]["index"], body["trade"]["direction"]) == ("GOLD", "BUY_FUT")
    assert (body["signal"]["id"], body["signal"]["index"]) == (sid, "GOLD")
