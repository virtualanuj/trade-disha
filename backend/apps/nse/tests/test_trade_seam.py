"""The seam between the markets and the paper trades (`core:engine/trading.py`, spec §28):
each market drives its book at fixed points, and runs the same without trades."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def test_the_nse_book_hears_a_tick_and_a_bias_last(client: TestClient) -> None:
    """Subscribed after the chain, the candles (a minute's close reads the chain), the flow
    and the outcomes, and after the signal engines: a trade is judged on what they have
    already seen."""
    s = app_state(client).session
    part = nse(client)
    assert part.chains is not None
    assert part.flow is not None
    assert part.outcomes is not None
    assert part.book is not None
    in_order = (
        part.chains.on_tick,
        part._apply_candles,
        part.flow.on_tick,
        part.outcomes.on_tick,
        part.book.on_tick,
    )
    on_tick = [s.tick_bus._consumers.index(fn) for fn in in_order]
    assert on_tick == sorted(on_tick)
    biases = [getattr(fn, "__self__", None) for fn in s.bias_listeners]
    on_bias = [biases.index(x) for x in (part.signals, part.shadow_signals, part.book)]
    assert on_bias == sorted(on_bias)


@pytest.mark.parametrize(
    ("index", "mine"), [("NIFTY", True), ("FINNIFTY", True), ("GOLD", False), ("SILVERM", False)]
)
def test_the_nse_market_owns_the_indices_alone(client: TestClient, index: str, mine: bool) -> None:
    assert nse(client).trading().owns(index) is mine


def test_an_index_signal_fires_and_is_taken_through_the_seam(client: TestClient) -> None:
    hold_option_prices(client)
    sid = fire_index_signal(client)
    r = client.post("/api/paper-trades", json={"signal_id": sid})
    assert r.status_code == 201, r.text
    assert client.get(f"/api/signals/{sid}").json()["status"] == "traded"
