"""A chart of each trade: the traded instrument's price over the trade, and its
underlying's, from the recorded ticks."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.bullion.config import BullionSettings
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.config import settings_as
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import on_loop, publish
from tradedisha.testsupport.bullion import GOLD_KEY, attach_desk, bullion_bias
from tradedisha.testsupport.clock import M


def test_a_bullion_trades_path_reads_bullion_ticks_with_the_world_spot(
    client: TestClient,
) -> None:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=135_000.0))
    publish(client, Tick(key="CT|XAUUSD", ts=now, ltp=4_300.5))
    on_loop(client, desk.signals.on_bias, bullion_bias("GOLD", now - M, 0.8), now)
    sid = str(client.get("/api/signals/active").json()[0]["id"])
    opened = client.post("/api/paper-trades", json={"signal_id": sid})
    assert opened.status_code == 201, opened.text

    body = client.get(f"/api/paper-trades/{opened.json()['id']}/path").json()
    assert [p["p"] for p in body["points"]] == [135_000.0]
    assert body["underlying"]["name"] == "XAUUSD"
    assert body["underlying"]["key"] == "CT|XAUUSD"
    assert [p["p"] for p in body["underlying"]["points"]] == [4_300.5]
    assert settings_as(td.settings, BullionSettings).ctrader_symbols["gold"] == "XAUUSD"
