"""Bullion in the running app (spec §26): its signals, trades and bias through the API, the socket
and the stores."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.config import CoreSettings
from tradedisha.core.feed.provider import Tick
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import publish, read_hello
from tradedisha.testsupport.bullion import (
    GOLD_KEY,
    at,
    attach_desk,
    bullion_bias,
    bullion_of,
    gold_minute,
)
from tradedisha.testsupport.clock import M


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


def _events_client(settings: CoreSettings, tmp_path: Path, text: str) -> TestClient:
    f = tmp_path / "us-events.txt"
    f.write_text(text)
    return TestClient(create_app(settings.model_copy(update={"us_events_file": f})))


def test_the_session_reads_the_us_events_file(settings: CoreSettings, tmp_path: Path) -> None:
    now = epoch_ms_now()
    release = ms_to_ist(now).strftime("%Y-%m-%d %H:%M")
    with _events_client(settings, tmp_path, f"{release}  CPI\n") as client:
        td, desk = attach_desk(client)
        assert [e.label for e in bullion_of(td.session).us_events] == ["CPI"]
        gold_minute(client)
        assert desk.signals.gates["GOLD"].reason == "event_pause"


def test_a_bad_us_events_file_leaves_bullion_running_without_a_pause(
    settings: CoreSettings, tmp_path: Path
) -> None:
    with _events_client(settings, tmp_path, "tomorrow at seven: CPI\n") as client:
        td, desk = attach_desk(client)
        assert bullion_of(td.session).us_events == ()
        gold_minute(client)
        assert desk.signals.gates["GOLD"].fired
