"""The seam between the markets and the paper trades (`core:engine/trading.py`, spec §28):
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


class _Marked(NoBook):
    def __init__(self) -> None:
        self.gaps = 0

    def mark_gap(self) -> None:
        self.gaps += 1


def test_a_tick_that_ends_a_silence_no_timer_pass_saw_marks_the_open_trades(
    client: TestClient,
) -> None:
    """A fast replay, or a loop that stalled: the book hears of the gap before the tick that
    ends it can fill anything (spec §25), and the outage is in the log."""
    td, desk = attach_desk(client)
    desk.book = book = _Marked()
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=135_000.0))
    assert book.gaps == 0

    publish(client, Tick(key=GOLD_KEY, ts=now + 60_000, ltp=135_010.0))

    assert book.gaps == 1
    rows = on_loop(
        client,
        lambda: [
            tuple(r)
            for r in td.session.conn.execute(
                "SELECT kind, detail, source FROM feed_events WHERE kind LIKE 'bullion_gap%'"
            )
        ],
    )
    assert rows == [("bullion_gap", "gap_ms=60000", "bullion")]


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
