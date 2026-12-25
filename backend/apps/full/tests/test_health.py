"""The app's plain REST reads: health, instruments, the chain, ticks, metrics."""

import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.engine.signal_common import SignalStore
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, feed_session, on_loop, read_hello, wait_until
from tradedisha.testsupport.nse import nse_of, wait_for_chain
from tradedisha.testsupport.outcomes import make_signal


def test_health_reports_feed_and_market(client: TestClient) -> None:
    body = client.get("/api/health").json()

    assert body["status"] == "ok"
    assert body["app"] == "full"  # the app it runs: the page compares it with its own
    assert body["market_status"] in {"pre_open", "live", "closed", "holiday"}
    assert body["auth"] == "not_required"
    assert body["feed"]["provider"] == "synthetic"
    assert body["feed"]["state"] == "connected"
    assert body["feed"]["subscribed"] == 2 + 5 * 2


def test_the_tick_age_is_on_the_market_clock(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a replay the market clock is the recorded day's, so the age reads as it did live."""
    state = app_state(client)
    wait_until(lambda: state.session.health().last_tick_ts is not None, what="a tick")

    def after_the_last_tick() -> int:
        last = state.session.health().last_tick_ts
        assert last is not None
        return last + 1_234

    monkeypatch.setattr(state.clock, "now_ms", after_the_last_tick)
    # a tick may land between the clock read and the age's own read of the last tick
    assert 1_134 <= client.get("/api/health").json()["feed"]["tick_age_ms"] <= 1_234


def test_instruments_resolved_for_nifty(client: TestClient) -> None:
    body = client.get("/api/instruments").json()

    assert [r["index"] for r in body] == ["NIFTY"]
    nifty = body[0]
    assert nifty["spot"]["instrument_key"] == "NSE_INDEX|Nifty 50"
    assert nifty["strike_step"] == 50
    assert len(nifty["strikes"]) == 5
    assert nifty["strikes"][2]["strike"] == nifty["atm"]


def test_metrics_accepts_client_samples(client: TestClient) -> None:
    r = client.post(
        "/api/metrics/client", json={"out_to_recv_ms": [3, 4, 5], "recv_to_paint_ms": [8]}
    )
    assert r.status_code == 204

    body = client.get("/api/metrics").json()
    by_hop = {h["hop"]: h for h in body["last_1m"]}
    assert by_hop["out_to_recv"]["n"] == 3
    assert by_hop["recv_to_paint"]["p50"] == 8


def test_ticks_are_recorded_to_sqlite(client: TestClient) -> None:
    # housekeeping flushes every 0.5 s
    wait_until(lambda: feed_session(client).tick_store.count() > 0, what="a flush")


def test_chain_endpoint_returns_window(client: TestClient) -> None:
    wait_for_chain(client)
    body = client.get("/api/chain/nifty").json()

    assert body["index"] == "NIFTY"
    assert body["step"] == 50
    assert len(body["rows"]) == 5
    assert body["rows"][2]["strike"] == body["atm"]
    assert body["total_ce_oi"] > 0
    assert body["pcr"] is not None
    assert body["max_pain"] in [r["strike"] for r in body["rows"]]
    assert client.get("/api/chain/FOO").status_code == 404


def test_candles_and_bias_endpoints_shape(client: TestClient) -> None:
    body = client.get("/api/candles/NIFTY?minutes=10").json()
    assert body["index"] == "NIFTY"
    assert body["spot_key"] == "NSE_INDEX|Nifty 50"
    assert isinstance(body["candles"], list)
    assert client.get("/api/bias/NIFTY").json() is None  # no minute closed yet
    assert client.get("/api/bias/NIFTY/history").json() == []
    assert client.get("/api/candles/FOO").status_code == 404


def test_signals_endpoints_shape(client: TestClient) -> None:
    assert client.get("/api/signals").json() == []
    assert client.get("/api/signals/active").json() == []
    assert client.get("/api/signals/gates").json() == []
    assert client.get("/api/signals/nope").status_code == 404


def test_paper_trade_endpoints_shape(client: TestClient) -> None:
    assert client.get("/api/paper-trades").json() == []
    summary = client.get("/api/paper-trades/summary?from=2026-11-01&to=2026-11-30").json()
    assert summary["open_trades"] == 0
    assert summary["stats"][0]["scope"] == "overall"
    assert summary["stats"][0]["trades"] == 0
    assert client.post("/api/paper-trades", json={"signal_id": "nope"}).status_code == 404
    assert client.post("/api/paper-trades/nope/close").status_code == 404


def test_health_has_no_banner_once_the_synthetic_feed_is_ticking(client: TestClient) -> None:
    wait_until(feed_session(client).feed_live, what="a live feed")
    body = client.get("/api/health").json()
    assert body["feed_live"] is True
    assert body["banner"] is None
    assert body["serves_frontend"] is False


def test_data_usage_and_prune(client: TestClient) -> None:
    wait_until(lambda: feed_session(client).tick_store.count() > 0, what="a flush")
    usage = client.get("/api/data/usage?until_date=2099-01-01").json()
    assert usage["tick_rows"] > 0
    assert usage["prune_rows"] == usage["tick_rows"]
    assert usage["tick_days"] == 1

    assert client.get("/api/data/usage").json()["prune_rows"] == 0
    old = client.post("/api/data/prune-ticks", json={"until_date": "2000-01-01"}).json()
    assert old["rows_deleted"] == 0

    done = client.post("/api/data/prune-ticks", json={"until_date": "2099-01-01"}).json()
    assert done["rows_deleted"] >= usage["tick_rows"]
    state = app_state(client)
    kinds = [r["kind"] for r in state.conn.execute("SELECT kind FROM feed_events")]
    assert kinds.count("ticks_pruned") == 2
    rows = state.conn.execute("SELECT source, app FROM feed_events WHERE kind = 'ticks_pruned'")
    assert {tuple(r) for r in rows} == {("core", "full")}


def test_the_space_freed_is_one_share_of_the_file_across_both_tables(
    client: TestClient,
) -> None:
    """Index and bullion ticks share one file: deleting all of both frees at most all of it,
    not each table's estimate of the whole file added together."""
    state = app_state(client)
    bullion = state.session.bullion_tick_store
    now = int(time.time() * 1000)
    for i in range(200):
        bullion.add(Tick(key="MCX_FO|GOLD", ts=now + i, ltp=135_000.0 + i))
    on_loop(client, bullion.flush)
    wait_until(lambda: state.session.tick_store.count() > 0, what="index ticks stored")
    on_loop(client, state.session.tick_store.flush)
    usage = client.get("/api/data/usage?until_date=2099-01-01").json()
    assert usage["prune_rows"] == usage["tick_rows"]
    assert 0 < usage["prune_bytes_estimate"] <= usage["db_bytes"]
    half = client.get("/api/data/usage?until_date=2000-01-01").json()
    assert half["prune_bytes_estimate"] == 0


def test_stats_endpoint_shape_on_the_synthetic_feed(client: TestClient) -> None:
    wait_for_chain(client)
    body = client.get("/api/stats/nifty").json()
    assert body["index"] == "NIFTY"
    assert body["day_low"] <= body["day_open"] <= body["day_high"]
    assert body["fut_premium"] is not None
    # the generated market has no previous close, 52-week history or VIX
    assert (body["prev_close"], body["high_52w"], body["vix"]) == (None, None, None)
    # sectors are listed in config order; the generated market has no prices for them
    assert [x["label"] for x in body["sectors"]][:3] == ["Auto", "FMCG", "IT"]
    assert body["sectors"][0] == {
        "name": "Nifty Auto",
        "label": "Auto",
        "ltp": None,
        "prev_close": None,
        "change": None,
        "change_pct": None,
    }
    assert client.get("/api/stats/FOO").status_code == 404
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
    assert [s["index"] for s in hello["payload"]["stats"]] == ["NIFTY"]


def test_stored_signals_are_served_before_the_feed_starts(client: TestClient) -> None:
    """The signals table is there from the start; only live state waits for the feed."""
    state = app_state(client)
    now = epoch_ms_now()
    s = replace(make_signal("stored-1", fired=now), status="lapsed", status_ts=now)
    on_loop(client, SignalStore(state.conn).upsert, s)
    nse_of(state.session).signals = None  # as before a login starts the feed
    nse_of(state.session).outcomes = None
    assert "stored-1" in {x["id"] for x in client.get("/api/signals").json()}
    assert client.get("/api/signals/stored-1").json()["status"] == "lapsed"
    assert client.get("/api/signals/scorecard").status_code == 200
