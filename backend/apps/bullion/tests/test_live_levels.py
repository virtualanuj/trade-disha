"""While a signal waits its levels follow the price, on the page once a second, and a paper trade
takes them at its fill. The levels themselves: `packages/bullion/tests/test_signals.py`."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import next_frame, on_loop, publish
from tradedisha.testsupport.bullion import GOLD_KEY, at, attach_desk, bullion_bias, gold_minute
from tradedisha.testsupport.bullion_paper import PaperHarness


def test_a_bullion_paper_trade_takes_the_live_levels_at_its_fill(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(20, 1, 20))
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    h.quote(GOLD_KEY, 136_000.0)
    t = h.paper.open(h.engine.active["GOLD"].id)
    assert (t.entry_price, t.target_price, t.stop_price) == (136_000.0, 136_544.0, 135_728.0)


# -- to the browser ----------------------------------------------------------------------------


def test_active_signals_carry_live_levels_and_are_pushed_each_second(client: TestClient) -> None:
    attach_desk(client)
    now = gold_minute(client)  # fires at 135,000
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=136_000.0), now)  # the price moves on

    (gold,) = [s for s in client.get("/api/signals/active").json() if s["index"] == "GOLD"]
    assert (gold["entry_price"], gold["target_price"]) == (135_000.0, 136_350.0)  # as fired
    levels = {"ltp": 136_000.0, "target": 137_360.0, "stop": 134_640.0}
    assert gold["live"] == {**levels, "delta": None, "theta": None}  # a future has neither

    with client.websocket_connect("/ws") as ws:
        frame = next_frame(ws, "signal_live")
    (pushed,) = [s for s in frame["payload"]["signals"] if s["index"] == "GOLD"]
    assert pushed["live"]["target"] == 137_360.0


def test_an_ended_signal_has_no_live_levels(client: TestClient) -> None:
    _, desk = attach_desk(client)
    now = gold_minute(client)
    on_loop(client, desk.signals.on_bias, bullion_bias("GOLD", now, 0.0), now + 1)  # reversed
    rows = [s for s in client.get("/api/signals").json() if s["index"] == "GOLD"]
    assert rows
    assert all(s["live"] is None for s in rows)
