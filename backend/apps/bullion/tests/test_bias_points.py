"""Each chart's per-minute bias, for the 1-minute chart's hover."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.core.app_state import AppState
from tradedisha.core.engine.bias_common import BiasStore
from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.testsupport.app import on_loop
from tradedisha.testsupport.bias import bias_of
from tradedisha.testsupport.bullion import attach_desk
from tradedisha.testsupport.clock import M


def _today_start(td: AppState) -> int:
    return day_bounds_ms(td.clock.today())[0]


def test_bullion_candles_carry_the_metals_bias(client: TestClient) -> None:
    td, _ = attach_desk(client)
    start = _today_start(td)
    on_loop(client, BiasStore(td.conn).write, "GOLD", start + 600 * M, bias_of(-0.5))
    on_loop(client, BiasStore(td.conn).write, "SILVER", start + 600 * M, bias_of(0.5))
    body = client.get("/api/bullion/GOLD/candles").json()
    assert body["bias"] == [
        {"t": start + 600 * M, "bias": -0.5, "label": "Bearish", "strength": 50}
    ]
