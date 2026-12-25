"""Routes run on the event loop that owns the engines, never in FastAPI's threadpool.

A plain `def` route runs in a worker thread while the loop goes on handling ticks, so a
check-then-act in an engine (is the signal still active? then open a trade) can be passed
twice, and a dict or deque the loop is changing can be read mid-change.
"""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from tradedisha.testsupport.app import feed_session, wait_until
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse_of
from tradedisha.testsupport.trade import manager_of
from tradedisha.trade.desk import TradeDesk


def test_two_clicks_on_one_signal_open_one_trade(client: TestClient) -> None:
    hold_option_prices(client)
    sid = fire_index_signal(client)
    s = feed_session(client)
    start = threading.Barrier(2)
    codes: list[int] = []

    def click() -> None:
        start.wait()
        codes.append(client.post("/api/paper-trades", json={"signal_id": sid}).status_code)

    threads = [threading.Thread(target=click) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(codes) == [201, 409]
    paper = manager_of(nse_of(s).book)
    assert len(paper.open_trades) == 1
    assert TradeDesk.of(s).bank.summary().open_trades == 1


def test_a_failing_housekeeping_step_does_not_stop_the_others(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before, one exception (a deque changed mid-read) ended the loop for good: no more
    lapses, square-off or gap tracking."""
    s = feed_session(client)
    assert nse_of(s).book is not None
    ticks: list[int] = []

    def broken() -> None:
        raise RuntimeError("deque mutated during iteration")

    monkeypatch.setattr(s.tick_store, "flush", broken)
    monkeypatch.setattr(nse_of(s).book, "tick", ticks.append)
    # the loop runs every 0.5 s: a second pass came after the failing flush
    wait_until(lambda: len(ticks) >= 2, what="two housekeeping passes")
