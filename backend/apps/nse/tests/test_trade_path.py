"""A chart of each trade: the traded instrument's price over the trade, and its
underlying's, from the recorded ticks."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, feed_session, on_loop, publish
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.nse import nse_of, open_index_trade
from tradedisha.testsupport.trade import manager_of
from tradedisha.trade.api.trade_path import PATH_PAD_MS
from tradedisha.trade.paper_trade import HintChange
from tradedisha.trade.trade_store import PaperTradeStore


def test_an_open_trades_path_runs_to_now_with_the_index_spot(client: TestClient) -> None:
    tid, _ = open_index_trade(client)
    trade = client.get(f"/api/paper-trades/{tid}").json()["trade"]
    now = epoch_ms_now()
    # the price it opened at, so it reaches neither the target nor the stop
    publish(client, Tick(key=trade["instrument_key"], ts=now, ltp=trade["entry_price"]))

    r = client.get(f"/api/paper-trades/{tid}/path")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["trade"]["id"] == tid
    assert body["start_ms"] == trade["entry_ts"] - PATH_PAD_MS
    assert body["end_ms"] >= now  # open: to the market clock's now
    assert body["step_ms"] == 1_000
    assert body["points"][-1]["p"] == trade["entry_price"]  # written though still buffered
    assert all(body["start_ms"] <= p["t"] <= body["end_ms"] for p in body["points"])
    assert "levels" not in body  # the levels are on the trade
    assert body["hints"] == client.get(f"/api/paper-trades/{tid}").json()["hints"]
    under = body["underlying"]
    assert under["name"] == "NIFTY spot"
    assert under["key"] == nse_of(feed_session(client)).resolved["NIFTY"].spot.instrument_key
    assert under["points"]  # the index keeps ticking


def test_a_closed_trades_path_ends_after_its_exit(client: TestClient) -> None:
    tid, _ = open_index_trade(client)
    closed = client.post(f"/api/paper-trades/{tid}/close")
    assert closed.status_code == 200, closed.text
    exit_ts = closed.json()["exit_ts"]

    body = client.get(f"/api/paper-trades/{tid}/path").json()
    assert body["trade"]["status"] == "closed"
    assert exit_ts <= body["end_ms"] <= exit_ts + PATH_PAD_MS  # never past now


def test_the_path_carries_every_hint_change_as_recorded(client: TestClient) -> None:
    tid, _ = open_index_trade(client)
    store = PaperTradeStore(app_state(client).conn)
    entry = client.get(f"/api/paper-trades/{tid}").json()["trade"]["entry_ts"]
    for hint in (
        HintChange(tid, entry + 1_000, "HOLD", "Bias backs it", 100.0),
        HintChange(tid, entry + 2_000, "HOLD", "Stop 85", 101.0),
    ):
        on_loop(client, store.add_hint, hint)
    body = client.get(f"/api/paper-trades/{tid}/path").json()
    assert [(h["hint"], h["reason"]) for h in body["hints"]] == [
        ("HOLD", "Bias backs it"),
        ("HOLD", "Stop 85"),  # repeats are the page's to drop
    ]


def test_an_unknown_trade_has_no_path(client: TestClient) -> None:
    r = client.get("/api/paper-trades/nope/path")
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown trade"


def test_an_option_trade_before_the_session_resolves_has_no_underlying(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tid, _ = open_index_trade(client)
    monkeypatch.setattr(nse_of(app_state(client).session), "resolved", {})
    body = client.get(f"/api/paper-trades/{tid}/path").json()
    assert body["underlying"] is None


def _bias_row(client: TestClient, idx: str, minute_ts: int, bias: float, label: str) -> None:
    on_loop(
        client,
        app_state(client).conn.execute,
        "INSERT OR REPLACE INTO bias_minutes (idx, minute_ts, bias, label, strength,"
        " breakdown_json) VALUES (?,?,?,?,?,'{}')",
        (idx, minute_ts, bias, label, round(abs(bias) * 100)),
    )


def test_the_path_carries_the_markets_bias_minutes_over_the_window(client: TestClient) -> None:
    tid, _ = open_index_trade(client)
    book = manager_of(nse_of(feed_session(client)).book)
    # opened a while ago: the running engine writes the bias of the minutes just ended
    trade = replace(book.open_trades[tid], entry_ts=book.open_trades[tid].entry_ts - 10 * M)
    book.open_trades[tid] = trade
    start = trade.entry_ts - PATH_PAD_MS
    minute = start - start % M
    _bias_row(client, "NIFTY", minute - 2 * M, 0.9, "Bullish")  # closed before the window
    _bias_row(client, "NIFTY", minute - M, 0.5, "Bullish")  # its close is in force at the start
    _bias_row(client, "NIFTY", minute, -0.1, "Neutral")
    _bias_row(client, "NIFTY", minute + M, -0.4, "Bearish")
    _bias_row(client, "GOLD", minute, 0.7, "Bullish")  # another market

    body = client.get(f"/api/paper-trades/{tid}/path").json()
    got = [(b["t"], b["bias"], b["label"]) for b in body["bias"]]
    assert got[:3] == [
        (minute - M, 0.5, "Bullish"),
        (minute, -0.1, "Neutral"),
        (minute + M, -0.4, "Bearish"),
    ]
    assert body["bias"][0]["strength"] == 50
