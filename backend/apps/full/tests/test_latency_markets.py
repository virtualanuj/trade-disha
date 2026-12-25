"""Every market's latency hops side by side (spec §13): in the full app's figures, and in what the
browser posts."""

from fastapi.testclient import TestClient

from tradedisha.core.metrics.latency import market_hops
from tradedisha.testsupport.app import app_state


def test_the_full_app_keeps_every_markets_hops(client: TestClient) -> None:
    """Each market and connector declares its hops; the full app has them all, its
    markets' in the app's order, the connectors', then the shared loop lag."""
    assert app_state(client).latency.hops == (
        *market_hops("nse"),
        *market_hops("shares"),
        *market_hops("mcx"),
        "bullion_eval_lag",
        *market_hops("spot"),
        "loop_lag",
    )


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
