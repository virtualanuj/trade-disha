"""Each chart's per-minute bias, for the 1-minute chart's hover."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.core.app_state import AppState
from tradedisha.core.engine.aggregator import Bias, Label
from tradedisha.core.engine.bias_common import BiasStore
from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.testsupport.app import app_state, on_loop, read_hello
from tradedisha.testsupport.bullion import attach_desk
from tradedisha.testsupport.clock import M


def _bias(value: float) -> Bias:
    label: Label = "Bullish" if value >= 0.2 else "Bearish" if value <= -0.2 else "Neutral"
    return Bias(value, label, round(abs(value) * 100), {}, {}, [], False)


def _today_start(td: AppState) -> int:
    return day_bounds_ms(td.clock.today())[0]


def test_index_candles_carry_todays_bias_per_minute(client: TestClient) -> None:
    td = app_state(client)
    start = _today_start(td)
    store = BiasStore(td.conn)
    on_loop(client, store.write, "NIFTY", start - M, _bias(0.9))  # yesterday: left out
    on_loop(client, store.write, "NIFTY", start + 10 * M, _bias(0.42))
    on_loop(client, store.write, "NIFTY", start + 11 * M, _bias(-0.3))

    body = client.get("/api/candles/NIFTY?minutes=400").json()
    assert body["bias"] == [
        {"t": start + 10 * M, "bias": 0.42, "label": "Bullish", "strength": 42},
        {"t": start + 11 * M, "bias": -0.3, "label": "Bearish", "strength": 30},
    ]
    # the last `minutes` of them only
    assert [p["t"] for p in client.get("/api/candles/NIFTY?minutes=1").json()["bias"]] == [
        start + 11 * M
    ]


def test_hello_carries_the_bias_points(client: TestClient) -> None:
    td = app_state(client)
    start = _today_start(td)
    on_loop(client, BiasStore(td.conn).write, "NIFTY", start + 5 * M, _bias(0.1))
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
    (nifty,) = [c for c in hello["payload"]["candles"] if c["index"] == "NIFTY"]
    assert nifty["bias"] == [{"t": start + 5 * M, "bias": 0.1, "label": "Neutral", "strength": 10}]


def test_bullion_candles_carry_the_metals_bias(client: TestClient) -> None:
    td, _ = attach_desk(client)
    start = _today_start(td)
    on_loop(client, BiasStore(td.conn).write, "GOLD", start + 600 * M, _bias(-0.5))
    on_loop(client, BiasStore(td.conn).write, "SILVER", start + 600 * M, _bias(0.5))
    body = client.get("/api/bullion/GOLD/candles").json()
    assert body["bias"] == [
        {"t": start + 600 * M, "bias": -0.5, "label": "Bearish", "strength": 50}
    ]
