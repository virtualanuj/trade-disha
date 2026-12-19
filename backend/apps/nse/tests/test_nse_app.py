"""The NSE-only app on the synthetic feed: NIFTY's pipeline, no bullion anywhere."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.main import create_app
from tradedisha.testsupport.app import feed_session
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.nse import wait_for_chain


@pytest.fixture
def nse_client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(app_settings("nse", tmp_path, synthetic_mcx=True))
    with TestClient(app) as c:
        yield c


def test_the_nse_app_runs_nifty_and_macro_only(nse_client: TestClient) -> None:
    s = feed_session(nse_client)
    assert [m.name for m in s.modules] == ["nse", "macro", "trade"]
    wait_for_chain(nse_client)
    assert nse_client.get("/api/chain/NIFTY").status_code == 200
    assert nse_client.get("/api/candles/NIFTY").status_code == 200
    assert nse_client.get("/api/bullion").status_code == 404
    health = nse_client.get("/api/health").json()
    assert health["app"] == "nse"
    assert health["modules"] == ["nse", "macro", "trade"]
    assert health["bullion"] is None
    assert "ctrader" not in s.connections


def test_its_hello_has_no_bullion_keys(nse_client: TestClient) -> None:
    with nse_client.websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())
    payload = hello["payload"]
    assert {"instruments", "chains", "candles", "stats", "flow"} <= payload.keys()
    assert not {"bullion", "bullion_chains", "bullion_candles"} & payload.keys()
    assert [i["index"] for i in payload["instruments"]] == ["NIFTY"]


def test_its_latency_hops_are_nses_alone(nse_client: TestClient) -> None:
    # the browser posts every market's samples; another market's are dropped
    nse_client.post(
        "/api/metrics/client",
        json={"out_to_recv_ms": [1.0], "recv_to_paint_ms": [2.0], "mcx": {"out_to_recv_ms": [3.0]}},
    )
    hops = {h["hop"]: h["n"] for h in nse_client.get("/api/metrics").json()["last_15m"]}
    assert list(hops) == ["src_to_in", "in_to_out", "out_to_recv", "recv_to_paint", "loop_lag"]
    assert hops["out_to_recv"] == 1
