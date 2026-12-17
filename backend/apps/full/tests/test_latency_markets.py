"""MCX and spot prices measured like NSE's (enhancement 43, spec §14a): the same four hops,
suffixed by market, from the tick bus to the browser's paint."""

import json
import sqlite3

from fastapi.testclient import TestClient

from tradedisha.bullion.market.world import WorldTracker
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.core.metrics.latency import LatencyTracker, hop, market_hops
from tradedisha.nse.market.stats import SENSEX_KEY
from tradedisha.testsupport.app import app_state, bullion_of, publish
from tradedisha.testsupport.mcx import with_bullion

GOLD = "MCX_FO|495213"  # the near GOLD future in the bullion test master


def test_hop_names_keep_nse_unsuffixed() -> None:
    assert hop("src_to_in", "nse") == "src_to_in"
    assert hop("in_to_out", "mcx") == "in_to_out_mcx"
    assert hop("recv_to_paint", "spot") == "recv_to_paint_spot"
    assert market_hops("spot") == (
        "src_to_in_spot",
        "in_to_out_spot",
        "out_to_recv_spot",
        "recv_to_paint_spot",
    )


def test_the_full_app_keeps_every_markets_hops(client: TestClient) -> None:
    """Each market and connector declares its hops; the full app has them all, its
    markets' in the app's order, the connectors', then the shared loop lag."""
    assert app_state(client).latency.hops == (
        *market_hops("nse"),
        *market_hops("mcx"),
        "bullion_eval_lag",
        *market_hops("spot"),
        "loop_lag",
    )


def test_the_bullion_evaluation_lag_is_summarised_and_persisted() -> None:
    """Recorded each bullion minute since the desk was built, but never summarised: it was
    missing from the hops, so neither `/metrics` nor `latency_samples` had it."""
    t = LatencyTracker(hops=["bullion_eval_lag", "loop_lag"])
    t.record("bullion_eval_lag", 20_400.0)
    by = {s.hop: s for s in t.summaries()}
    assert by["bullion_eval_lag"].p50 == 20_400.0

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE latency_samples (ts, hop, p50, p95, p99, n)")
    t.persist_minute(conn, 0)
    assert [r[0] for r in conn.execute("SELECT hop FROM latency_samples")] == ["bullion_eval_lag"]


def test_market_hops_are_summarised_and_persisted() -> None:
    t = LatencyTracker()
    t.record("in_to_out_mcx", 4.0)
    t.record("src_to_in_spot", 900.0)
    by = {s.hop: s for s in t.summaries()}
    assert by["in_to_out_mcx"].n == 1
    assert by["src_to_in_spot"].p50 == 900.0

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE latency_samples (ts, hop, p50, p95, p99, n)")
    t.persist_minute(conn, 0)
    hops = {r[0] for r in conn.execute("SELECT hop FROM latency_samples")}
    assert hops == {"in_to_out_mcx", "src_to_in_spot"}


# -- live wiring -------------------------------------------------------------------------


def _with_spot(client: TestClient) -> None:
    assert client.portal is not None
    client.portal.call(
        bullion_of(app_state(client).session).attach_world,
        WorldTracker({"gold": "XAUUSD"}, "cTrader (demo)"),
    )


def _n(client: TestClient, name: str) -> int:
    return app_state(client).latency.summary(name).n


def test_mcx_and_spot_ticks_record_their_own_source_delay(client: TestClient) -> None:
    with_bullion(client)
    _with_spot(client)
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD, ts=now - 30, ltp=134_914.0), t_in=now)
    publish(client, Tick(key="CT|XAUUSD", ts=now - 400, ltp=2600.0), t_in=now)
    publish(client, Tick(key="NCD_FO|1", ts=now - 5, ltp=83.2), t_in=now)  # macro: not measured

    lat = app_state(client).latency
    assert lat.summary("src_to_in_mcx").p50 == 30
    assert lat.summary("src_to_in_spot").p50 == 400
    assert lat.summary("src_to_in_mcx").n == 1  # the currency tick is in neither


def _frames(client: TestClient, tick: Tick, kind: str) -> dict[str, object]:
    with client.websocket_connect("/ws") as ws:
        json.loads(ws.receive_text())  # hello
        publish(client, tick)
        for _ in range(600):
            frame: dict[str, object] = json.loads(ws.receive_text())
            if frame["type"] == kind:
                return frame
    raise AssertionError(f"no {kind} frame")


def test_an_mcx_tick_tags_its_bullion_frame_and_times_it(client: TestClient) -> None:
    with_bullion(client)
    frame = _frames(client, Tick(key=GOLD, ts=epoch_ms_now(), ltp=134_914.0), "bullion")
    assert frame["lat"] == "mcx"
    assert _n(client, "in_to_out_mcx") == 1


def test_a_spot_tick_tags_its_quotes_frame_and_times_it(client: TestClient) -> None:
    _with_spot(client)
    frame = _frames(client, Tick(key="CT|XAUUSD", ts=epoch_ms_now(), ltp=2600.0), "quotes")
    assert frame["lat"] == "spot"
    assert _n(client, "in_to_out_spot") == 1


def test_a_sensex_only_quotes_frame_is_not_a_spot_measure(client: TestClient) -> None:
    frame = _frames(client, Tick(key=SENSEX_KEY, ts=epoch_ms_now(), ltp=80_911.05), "quotes")
    assert "lat" not in frame
    assert _n(client, "in_to_out_spot") == 0


def test_the_browser_posts_each_markets_samples(client: TestClient) -> None:
    body = {
        "out_to_recv_ms": [3],
        "recv_to_paint_ms": [8],
        "mcx": {"out_to_recv_ms": [2, 4], "recv_to_paint_ms": [9]},
        "spot": {"out_to_recv_ms": [], "recv_to_paint_ms": [12]},
    }
    assert client.post("/api/metrics/client", json=body).status_code == 204

    by = {h["hop"]: h for h in client.get("/api/metrics").json()["last_1m"]}
    assert by["out_to_recv"]["n"] == 1
    assert by["out_to_recv_mcx"]["n"] == 2
    assert by["recv_to_paint_mcx"]["p50"] == 9
    assert by["out_to_recv_spot"]["n"] == 0
    assert by["recv_to_paint_spot"]["p50"] == 12
