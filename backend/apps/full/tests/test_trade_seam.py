"""The seam between the markets and the paper trades (`core:engine/trading.py`, spec §8):
each market drives its book at fixed points, and runs the same without trades."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.engine.trading import NoBook, NoTrades
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, on_loop, publish
from tradedisha.testsupport.bullion import GOLD_KEY, at, attach_desk, bullion_bias, bullion_of
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

    from tradedisha.core.engine.bias_common import BiasComputed


class _Recorder(NoBook):
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def on_bias(self, b: BiasComputed) -> None:
        self.calls.append("book")


def test_without_trades_a_book_takes_every_call_and_does_nothing() -> None:
    none = NoBook()
    none.on_tick(StampedTick(Tick(key="k", ts=1, ltp=1.0), 1))
    none.on_bias(bullion_bias("GOLD", 0, 0.7))
    none.tick(1)
    none.mark_gap()


def test_the_bullion_book_hears_a_bias_after_the_signals(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, desk = attach_desk(client)
    calls: list[str] = []
    desk.book = _Recorder(calls)
    monkeypatch.setattr(desk.signals, "on_bias", lambda *_: calls.append("signals"))
    desk._on_bias(bullion_bias("GOLD", at(20, 0), 0.7))
    assert calls == ["signals", "book"]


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


def test_a_bullion_market_runs_without_trades(client: TestClient) -> None:
    """Signals fire and the part says who owns a contract, with no book behind it."""
    app_state(client).session.trading = NoTrades()
    _, desk = attach_desk(client)
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=135_000.0))
    on_loop(client, desk._on_bias, bullion_bias("GOLD", now - M, 0.8))
    assert desk.signals.active["GOLD"].direction == "BUY_FUT"
    trading = bullion_of(app_state(client).session).trading()
    assert isinstance(trading.book, NoBook)
    assert [trading.owns(x) for x in ("GOLD", "SILVERM", "NIFTY")] == [True, True, False]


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
