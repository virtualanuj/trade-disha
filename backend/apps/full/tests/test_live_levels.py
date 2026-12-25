"""Live signal levels in a trade and on the page: while a signal waits its levels follow the
price, and a paper trade takes them at its fill. The levels themselves are tested with each
market's signals (`nse/tests/test_live_levels.py`, `bullion/tests/test_signals.py`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.testsupport.app import next_frame, on_loop, publish
from tradedisha.testsupport.bullion import GOLD_KEY, at, attach_desk, bullion_bias, gold_minute
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.testsupport.signals import IndexSignalHarness
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTradeManager


def test_a_paper_trade_takes_the_live_levels_at_its_fill() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    prices = {s.instrument_key: Price(160.0, 5)}
    paper = PaperTradeManager(
        clock=h.clock,
        params=lambda: h.params,
        trade_params=TradeParams,
        rules=index_rules(),
        conn=h.conn,
        signals=h.engine,
        price=prices.get,
        feed_live=lambda: True,
        enforce_hours=False,
    )
    t = paper.open(s.id)
    assert (t.entry_price, t.target_price, t.stop_price) == (160.0, 208.0, 136.0)
    assert t.signal_entry == 150.0  # the fired entry is kept for slippage
    assert t.slippage == pytest.approx(10.0)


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
