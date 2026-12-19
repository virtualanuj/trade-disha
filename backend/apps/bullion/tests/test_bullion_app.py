"""The bullion-only app on the synthetic MCX feed: the metals' pipeline, no index, and the
status follows MCX."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.main import create_app
from tradedisha.testsupport.app import feed_session, wait_until
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.bullion import bullion_of


@pytest.fixture
def bullion_client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(app_settings("bullion", tmp_path, synthetic_mcx=True))
    with TestClient(app) as c:
        yield c


def test_the_bullion_app_runs_the_metals_only(bullion_client: TestClient) -> None:
    s = feed_session(bullion_client)
    assert [m.name for m in s.modules] == ["bullion", "macro", "trade"]
    tracker = bullion_of(s).tracker
    assert tracker is not None
    assert set(tracker.contracts) == {"GOLD", "GOLDM", "SILVER", "SILVERM"}
    assert not any(k.startswith("NSE_") for k in s.subscription_keys())
    assert bullion_client.get("/api/instruments").status_code == 404
    assert bullion_client.get("/api/chain/NIFTY").status_code == 404
    assert len(bullion_client.get("/api/bullion").json()["metals"]) == 4


def test_its_status_follows_mcx(bullion_client: TestClient) -> None:
    s = feed_session(bullion_client)
    wait_until(lambda: bullion_of(s).live(), what="MCX ticks")
    health = bullion_client.get("/api/health").json()
    assert health["app"] == "bullion"
    assert health["modules"] == ["bullion", "macro", "trade"]
    assert health["feed_live"] is True  # MCX ticks: no index feed to wait for
    assert health["bullion"]["status"] == "live"
    assert health["banner"] is None


def test_its_hello_has_no_index_keys(bullion_client: TestClient) -> None:
    with bullion_client.websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())
    payload = hello["payload"]
    assert {"bullion", "bullion_chains", "bullion_candles", "quotes"} <= payload.keys()
    assert not {"instruments", "chains", "candles", "stats", "flow"} & payload.keys()


def test_its_latency_hops_are_the_metals_and_spot(bullion_client: TestClient) -> None:
    hops = [h["hop"] for h in bullion_client.get("/api/metrics").json()["last_15m"]]
    assert hops == [
        "src_to_in_mcx",
        "in_to_out_mcx",
        "out_to_recv_mcx",
        "recv_to_paint_mcx",
        "bullion_eval_lag",
        "src_to_in_spot",
        "in_to_out_spot",
        "out_to_recv_spot",
        "recv_to_paint_spot",
        "loop_lag",
    ]
