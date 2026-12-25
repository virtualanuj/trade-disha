"""Bullion in the running app (spec §26): its signals, trades and bias through the API, the
socket and the stores, beside NSE's."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.feed.provider import Tick
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import on_loop, publish, read_hello
from tradedisha.testsupport.bullion import (
    GOLD_KEY,
    at,
    attach_desk,
    bullion_bias,
    bullion_of,
    gold_minute,
)
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.settings import FullSettings
from tradedisha.testsupport.trade import manager_of


def test_a_bullion_signal_is_traded_and_closed_through_the_api(client: TestClient) -> None:
    td, desk = attach_desk(client)
    gold_minute(client)

    active = {s["index"]: s for s in client.get("/api/signals/active").json()}
    assert active["GOLD"]["direction"] == "BUY_FUT"
    gates = {g["index"]: g for g in client.get("/api/signals/gates").json()}
    assert gates["GOLD"]["fired"] is True

    r = client.post("/api/paper-trades", json={"signal_id": active["GOLD"]["id"]})
    assert r.status_code == 201, r.text
    trade = r.json()
    assert (trade["direction"], trade["qty"], trade["index"]) == ("BUY_FUT", 100, "GOLD")
    assert trade["id"] in manager_of(desk.book).open_trades
    index_paper = manager_of(nse_of(td.session).book)
    assert trade["id"] not in index_paper.open_trades

    closed = client.post(f"/api/paper-trades/{trade['id']}/close")
    assert closed.status_code == 200, closed.text
    assert closed.json()["exit_reason"] == "MANUAL"

    scopes = [s["scope"] for s in client.get("/api/paper-trades/summary").json()["stats"]]
    assert scopes[0] == "overall"
    assert scopes[-2:] == ["bullion", "GOLD"]
    assert all(r["index"] != "GOLD" for r in client.get("/api/signals/scorecard").json())


def test_bullion_ticks_and_candles_are_recorded_apart_from_nse(client: TestClient) -> None:
    td, _ = attach_desk(client)
    assert client.portal is not None
    day = td.clock.today()
    t0 = at(12, 0, day=day)  # noon: both minutes are in this day whenever the test runs
    for ts, ltp in ((t0, 135_000.0), (t0 + M, 135_010.0)):  # the second closes a minute
        tick = Tick(key=GOLD_KEY, ts=ts, ltp=ltp, volume=1, day_open=134_000.0)
        publish(client, tick, ts)
    client.portal.call(td.session.bullion_tick_store.flush)
    client.portal.call(td.session.tick_store.flush)

    recorded = td.session.bullion_tick_store.read_day(day, [GOLD_KEY])
    assert [(t.ltp, t.day_open) for t in recorded] == [
        (135_000.0, 134_000.0),
        (135_010.0, 134_000.0),
    ]
    assert td.session.tick_store.read_day(day, [GOLD_KEY]) == []
    stored = td.session.candle_store.read(GOLD_KEY, t0, t0 + M)
    assert [c.close for c in stored] == [135_000.0]

    before = client.get("/api/data/usage").json()["tick_rows"]
    assert before >= 2  # the Data panel counts bullion ticks too


def test_hello_carries_bullion_bias_and_signals(client: TestClient) -> None:
    _, desk = attach_desk(client)
    now = gold_minute(client)
    desk.bias.latest["GOLD"] = bullion_bias("GOLD", now - M, 0.8)

    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)["payload"]
    assert "GOLD" in {b["index"] for b in hello["bias"]}
    assert "GOLD" in {s["index"] for s in hello["signals_active"]}
    assert "GOLD" in {g["index"] for g in hello["gates"]}


def test_a_closed_minute_reaches_the_sessions_bias_listeners(client: TestClient) -> None:
    """Candle close, the desk's evaluation, then out to the page, which listens there."""
    td, desk = attach_desk(client)
    assert client.portal is not None
    heard: list[tuple[str, int]] = []
    td.session.bias_listeners.append(lambda b: heard.append((b.index, b.minute_ts)))
    t0 = at(12, 0, day=td.clock.today())
    for ts, ltp in ((t0, 135_000.0), (t0 + M, 135_010.0)):  # the second closes a minute
        publish(client, Tick(key=GOLD_KEY, ts=ts, ltp=ltp, volume=1))
    client.portal.call(desk.housekeeping, t0 + 3 * M)  # past any evaluation offset
    assert heard == [("GOLD", t0)]


def test_the_desks_timer_lapses_a_signal_whose_time_is_up(client: TestClient) -> None:
    _, desk = attach_desk(client)
    assert client.portal is not None
    gold_minute(client)
    signal = desk.signals.active["GOLD"]

    client.portal.call(desk.housekeeping, signal.expires_at - 1)
    assert "GOLD" in desk.signals.active
    client.portal.call(desk.housekeeping, signal.expires_at)
    assert "GOLD" not in desk.signals.active
    assert client.get(f"/api/signals/{signal.id}").json()["status"] == "lapsed"


def test_index_engines_ignore_bullion_bias(client: TestClient) -> None:
    td, desk = attach_desk(client)
    now = epoch_ms_now()
    publish(client, Tick(key=GOLD_KEY, ts=now, ltp=135_000.0), now)
    on_loop(
        client, desk._on_bias, bullion_bias("GOLD", now - M, 0.9)
    )  # reaches every bias listener, as live

    for engine in (nse_of(td.session).signals, nse_of(td.session).shadow_signals):
        assert engine is not None
        assert "GOLD" not in engine.gates
        assert "GOLD" not in engine.active
    gates = [g["index"] for g in client.get("/api/signals/gates").json()]
    assert gates.count("GOLD") == 1


def _events_client(settings: FullSettings, tmp_path: Path, text: str) -> TestClient:
    f = tmp_path / "us-events.txt"
    f.write_text(text)
    return TestClient(create_app(settings.model_copy(update={"us_events_file": f})))


def test_the_session_reads_the_us_events_file(settings: FullSettings, tmp_path: Path) -> None:
    now = epoch_ms_now()
    release = ms_to_ist(now).strftime("%Y-%m-%d %H:%M")
    with _events_client(settings, tmp_path, f"{release}  CPI\n") as client:
        td, desk = attach_desk(client)
        assert [e.label for e in bullion_of(td.session).us_events] == ["CPI"]
        gold_minute(client)
        assert desk.signals.gates["GOLD"].reason == "event_pause"


def test_a_bad_us_events_file_leaves_bullion_running_without_a_pause(
    settings: FullSettings, tmp_path: Path
) -> None:
    with _events_client(settings, tmp_path, "tomorrow at seven: CPI\n") as client:
        td, desk = attach_desk(client)
        assert bullion_of(td.session).us_events == ()
        gold_minute(client)
        assert desk.signals.gates["GOLD"].fired
