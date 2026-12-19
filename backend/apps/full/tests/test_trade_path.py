"""A chart of each trade (E74): the traded instrument's price over the trade, and its
underlying's, from the recorded ticks."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.config import BullionSettings
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.config import settings_as
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.core.trade.api.trade_path import PATH_PAD_MS, path_step
from tradedisha.core.trade.trades import HintChange, PaperTradeStore
from tradedisha.testsupport.app import app_state, feed_session, publish
from tradedisha.testsupport.bullion import GOLD_KEY, M, attach_desk, bullion_bias
from tradedisha.testsupport.nse import nse_of, open_index_trade

# -- the step --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("span_ms", "step_ms"),
    [
        (0, 1_000),
        (60_000, 1_000),
        (1_200_000, 1_000),  # 20 minutes at 1 s is 1,200 points
        (1_200_001, 2_000),
        (3_600_000, 5_000),
        (6 * 3_600_000, 30_000),
        (14 * 3_600_000, 60_000),
        (30 * 3_600_000, 120_000),
        (400 * 3_600_000, 300_000),  # never coarser than 5 minutes
    ],
)
def test_the_step_keeps_a_window_under_twelve_hundred_points(span_ms: int, step_ms: int) -> None:
    assert path_step(span_ms) == step_ms


# -- the store -------------------------------------------------------------------------------


def test_the_path_is_the_last_price_of_each_step_of_one_key(tmp_path: Path) -> None:
    store = TickStore(connect(tmp_path / "p.sqlite"))
    for ts, ltp in [(999, 1.0), (1_000, 10.0), (1_400, 11.0), (1_900, 12.0), (3_100, 13.0)]:
        store.add(Tick(key="K", ts=ts, ltp=ltp))
    store.add(Tick(key="OTHER", ts=1_500, ltp=99.0))
    store.add(Tick(key="K", ts=5_001, ltp=14.0))  # after the window
    store.flush()
    assert store.price_path("K", 1_000, 5_000, 1_000) == [(1_900, 12.0), (3_100, 13.0)]
    assert store.price_path("NONE", 0, 9_000, 1_000) == []


def test_bullion_paths_come_from_their_own_table(tmp_path: Path) -> None:
    conn = connect(tmp_path / "b.sqlite")
    nse, mcx = TickStore(conn), TickStore(conn, table="bullion_ticks")
    mcx.add(Tick(key=GOLD_KEY, ts=1_000, ltp=135_000.0))
    mcx.flush()
    assert mcx.price_path(GOLD_KEY, 0, 2_000, 1_000) == [(1_000, 135_000.0)]
    assert nse.price_path(GOLD_KEY, 0, 2_000, 1_000) == []


# -- through the API -------------------------------------------------------------------------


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
    store.add_hint(HintChange(tid, entry + 1_000, "HOLD", "Bias backs it", 100.0))
    store.add_hint(HintChange(tid, entry + 2_000, "HOLD", "Stop 85", 101.0))
    body = client.get(f"/api/paper-trades/{tid}/path").json()
    assert [(h["hint"], h["reason"]) for h in body["hints"]] == [
        ("HOLD", "Bias backs it"),
        ("HOLD", "Stop 85"),  # repeats are the page's to drop
    ]


def test_an_unknown_trade_has_no_path(client: TestClient) -> None:
    r = client.get("/api/paper-trades/nope/path")
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown trade"


def test_a_bullion_trades_path_reads_bullion_ticks_with_the_world_spot(
    client: TestClient,
) -> None:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=135_000.0))
    publish(client, Tick(key="CT|XAUUSD", ts=now, ltp=4_300.5))
    desk.signals.on_bias(bullion_bias("GOLD", now - M, 0.8), now)
    sid = str(client.get("/api/signals/active").json()[0]["id"])
    opened = client.post("/api/paper-trades", json={"signal_id": sid})
    assert opened.status_code == 201, opened.text

    body = client.get(f"/api/paper-trades/{opened.json()['id']}/path").json()
    assert [p["p"] for p in body["points"]] == [135_000.0]
    assert body["underlying"]["name"] == "XAUUSD"
    assert body["underlying"]["key"] == "CT|XAUUSD"
    assert [p["p"] for p in body["underlying"]["points"]] == [4_300.5]
    assert settings_as(td.settings, BullionSettings).ctrader_symbols["gold"] == "XAUUSD"


def test_an_option_trade_before_the_session_resolves_has_no_underlying(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    tid, _ = open_index_trade(client)
    monkeypatch.setattr(nse_of(app_state(client).session), "resolved", {})
    body = client.get(f"/api/paper-trades/{tid}/path").json()
    assert body["underlying"] is None


def _bias_row(client: TestClient, idx: str, minute_ts: int, bias: float, label: str) -> None:
    app_state(client).conn.execute(
        "INSERT OR REPLACE INTO bias_minutes (idx, minute_ts, bias, label, strength,"
        " breakdown_json) VALUES (?,?,?,?,?,'{}')",
        (idx, minute_ts, bias, label, round(abs(bias) * 100)),
    )


def test_the_path_carries_the_markets_bias_minutes_over_the_window(client: TestClient) -> None:
    tid, _ = open_index_trade(client)
    entry = client.get(f"/api/paper-trades/{tid}").json()["trade"]["entry_ts"]
    start = entry - PATH_PAD_MS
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
