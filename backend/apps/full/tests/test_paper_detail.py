"""One paper trade with the signal it came from (Milestone E19): the Trades page's detail."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.trade.api.trades import trade_out
from tradedisha.testsupport.app import app_state, feed_session
from tradedisha.testsupport.bullion import GOLD_KEY, M, attach_desk, bullion_bias
from tradedisha.testsupport.nse import nse_of, open_index_trade
from tradedisha.testsupport.trade import manager_of


def test_an_open_trade_comes_with_its_signal_and_live_pnl(client: TestClient) -> None:
    tid, sid = open_index_trade(client)

    body = client.get(f"/api/paper-trades/{tid}").json()
    trade, signal = body["trade"], body["signal"]
    assert (trade["id"], trade["status"], trade["signal_id"]) == (tid, "open", sid)
    assert trade["ltp"] is not None
    assert trade["live_net"] is not None
    assert signal["id"] == sid
    assert signal["status"] == "traded"
    assert signal["config_version"] == 1
    assert set(signal["breakdown"]) >= {"group_scores", "group_weights", "indicators"}
    assert signal["outcome"]["result"] == "open"


def test_a_closed_trade_is_read_from_the_store(client: TestClient) -> None:
    tid, sid = open_index_trade(client)
    closed = client.post(f"/api/paper-trades/{tid}/close")
    assert closed.status_code == 200, closed.text

    body = client.get(f"/api/paper-trades/{tid}").json()
    trade = body["trade"]
    assert (trade["status"], trade["exit_reason"]) == ("closed", "MANUAL")
    assert trade["net"] == closed.json()["net"]
    assert trade["ltp"] is None  # no live view once closed
    assert body["signal"]["id"] == sid


def test_an_unknown_trade_is_404(client: TestClient) -> None:
    r = client.get("/api/paper-trades/nope")
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown trade"


def test_the_outcome_is_read_from_the_store_without_the_tracker(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before the feed starts there is no tracker; a past trade still shows its outcome."""
    tid, sid = open_index_trade(client)
    monkeypatch.setattr(nse_of(feed_session(client)), "outcomes", None)

    signal = client.get(f"/api/paper-trades/{tid}").json()["signal"]
    assert signal["outcome"]["result"] == "open"
    assert client.get(f"/api/signals/{sid}").json()["outcome"]["result"] == "open"


def test_a_bullion_trade_resolves_through_the_same_endpoint(client: TestClient) -> None:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    assert client.portal is not None
    tick = Tick(key=GOLD_KEY, ts=now, ltp=135_000.0)
    client.portal.call(td.session.tick_bus.publish, StampedTick(tick, now))
    desk.signals.on_bias(bullion_bias("GOLD", now - M, 0.8), now)
    sid = str(client.get("/api/signals/active").json()[0]["id"])
    r = client.post("/api/paper-trades", json={"signal_id": sid})
    assert r.status_code == 201, r.text

    body = client.get(f"/api/paper-trades/{r.json()['id']}").json()
    assert (body["trade"]["index"], body["trade"]["direction"]) == ("GOLD", "BUY_FUT")
    assert (body["signal"]["id"], body["signal"]["index"]) == (sid, "GOLD")


def test_a_trade_carries_its_hint_and_the_detail_its_hint_history(client: TestClient) -> None:
    """Enhancement 64: the hint in force, every change, and what the first Book profit or Cut
    loss would have netted."""
    tid, _ = open_index_trade(client)
    paper = manager_of(nse_of(feed_session(client)).book)
    assert client.portal is not None
    client.portal.call(paper.tick, epoch_ms_now())

    body = client.get(f"/api/paper-trades/{tid}").json()
    assert body["trade"]["hint"] in ("BOOK_PROFIT", "CUT_LOSS", "HOLD")
    assert body["trade"]["hint_reason"]
    (first, *_) = body["hints"]
    assert (first["hint"], first["reason"]) == (body["trade"]["hint"], body["trade"]["hint_reason"])
    assert set(first) == {"ts", "hint", "reason", "price"}

    trade = paper.open_trades[tid]
    hinted = replace(
        trade, first_exit_hint="BOOK_PROFIT", first_exit_hint_price=trade.entry_price + 10
    )
    out = trade_out(app_state(client), hinted)
    assert out.first_exit_hint_net == hinted.pnl_at(trade.entry_price + 10)[1]
    assert trade_out(app_state(client), trade).first_exit_hint_net is None
