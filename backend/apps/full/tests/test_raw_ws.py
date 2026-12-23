"""The Data drawer's raw feed (enhancement 56): every tick, all fields, on `/ws/raw`."""

import json
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from tradedisha.core.api.raw import (
    GROUP_OTHER,
    RAW_BATCH_MAX,
    RAW_QUEUE_LIMIT,
    RawFilter,
    RawTap,
    _Client,
)
from tradedisha.core.api.schemas import RawTickOut
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, next_frame, wait_until
from tradedisha.testsupport.nse import nse_of

GROUPS = ["NIFTY", "MCX", "Macro", "cTrader", "Coinbase", "Other"]


def _tap(client: TestClient) -> RawTap:
    tap: RawTap = client.app.state.raw_tap  # type: ignore[attr-defined]
    return tap


def _ticks(ws: WebSocketTestSession, want: int = 20) -> list[dict[str, Any]]:
    """Rows of the `raw_ticks` frames until at least `want` have come."""
    rows: list[dict[str, Any]] = []
    for _ in range(200):
        frame = json.loads(ws.receive_text())
        if frame["type"] == "raw_ticks":
            rows += frame["payload"]["ticks"]
        if len(rows) >= want:
            return rows
    raise AssertionError(f"only {len(rows)} ticks")


def test_hello_names_the_groups_then_ticks_stream_with_every_field(client: TestClient) -> None:
    td = app_state(client)
    nifty = nse_of(td.session).resolved["NIFTY"]
    with client.websocket_connect("/ws/raw") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "raw_hello"
        assert hello["payload"]["groups"] == GROUPS
        assert hello["payload"]["provider"] == "synthetic"
        rows = _ticks(ws, 200)

    assert set(rows[0]) == set(RawTickOut.model_fields)
    assert all(r["t_in"] >= r["ts"] - 60_000 for r in rows)
    by_key = {r["key"]: r for r in rows}
    spot = by_key.get(nifty.spot.instrument_key)
    if spot is not None:  # the synthetic feed ticks every key, but not every 250 ms
        assert (spot["name"], spot["group"]) == (nifty.spot.trading_symbol, "NIFTY")
    options = [r for r in rows if r["key"] in {p.ce.instrument_key for p in nifty.strikes}]
    assert all(r["group"] == "NIFTY" for r in options)
    assert {r["group"] for r in rows} <= set(GROUPS)


def test_a_drawer_that_opens_later_is_sent_the_buffered_ticks(client: TestClient) -> None:
    with client.websocket_connect("/ws/raw") as ws:
        _ticks(ws, 50)
    with client.websocket_connect("/ws/raw") as ws:
        hello = json.loads(ws.receive_text())
    ticks = hello["payload"]["ticks"]
    assert len(ticks) >= 50
    assert [t["t_in"] for t in ticks] == sorted((t["t_in"] for t in ticks), reverse=True)


def test_a_filter_narrows_what_is_sent(client: TestClient) -> None:
    with client.websocket_connect("/ws/raw") as ws:
        ws.receive_text()  # hello
        # the synthetic feed ticks NIFTY only: its calls are a narrower set than all of it
        ws.send_text(json.dumps({"type": "filter", "groups": ["NIFTY"], "text": "ce"}))
        frame = next_frame(ws, "raw_hello")  # batches already queued may come first
        assert all(t["name"].endswith("CE") for t in frame["payload"]["ticks"])
        rows = _ticks(ws, 30)
    assert {r["group"] for r in rows} == {"NIFTY"}
    assert all(r["name"].endswith("CE") for r in rows)


def test_ping_is_answered(client: TestClient) -> None:
    with client.websocket_connect("/ws/raw") as ws:
        ws.receive_text()
        ws.send_text('{"type":"ping"}')
        next_frame(ws, "pong")


def test_a_batch_keeps_the_newest_and_counts_the_rest_skipped(client: TestClient) -> None:
    tap = _tap(client)
    client_ = _Client(filter=RawFilter(groups=frozenset({"Other"})))

    async def run() -> dict[str, Any]:
        tap._clients.append(client_)
        tap.push_pass(0)  # whatever the feed sent before this test
        client_.queue.get_nowait()
        for i in range(RAW_BATCH_MAX + 20):
            tap._on_tick(StampedTick(Tick(key="X|1", ts=i, ltp=float(i)), t_in=i))
        tap.push_pass(1)
        tap._clients.remove(client_)
        frame: dict[str, Any] = json.loads(client_.queue.get_nowait())
        return frame

    assert client.portal is not None
    frame = client.portal.call(run)
    payload = frame["payload"]
    assert payload["skipped"] == 20
    assert len(payload["ticks"]) == RAW_BATCH_MAX
    assert payload["ticks"][0]["ltp"] == float(RAW_BATCH_MAX + 19)  # newest first


def test_a_drawer_that_joins_gets_each_tick_once(client: TestClient) -> None:
    """Joining builds the hello and joins in one step, with nothing able to run between:
    a tick from then on is in the next batch, and one in the hello is not sent again,
    though another drawer's batch still carries it."""
    tap = _tap(client)
    other = _Client(filter=RawFilter(groups=frozenset({GROUP_OTHER})))
    new = _Client(filter=RawFilter(groups=frozenset({GROUP_OTHER})))

    def tick(ltp: float) -> None:
        tap._on_tick(StampedTick(Tick(key="X|1", ts=int(ltp), ltp=ltp), t_in=int(ltp)))

    async def run() -> tuple[list[float], list[float], list[float]]:
        tap._clients.append(other)
        tap.push_pass(0)  # whatever the feed sent before this test
        other.queue.get_nowait()
        tick(1.0)
        hello = json.loads(tap.join(new))
        tick(2.0)
        tap.push_pass(1)
        tap._drop(other)
        tap._drop(new)
        sent = [json.loads(c.queue.get_nowait())["payload"]["ticks"] for c in (other, new)]
        return (
            [r["ltp"] for r in hello["payload"]["ticks"] if r["key"] == "X|1"],
            [r["ltp"] for r in sent[0]],
            [r["ltp"] for r in sent[1]],
        )

    assert client.portal is not None
    in_hello, to_other, to_new = client.portal.call(run)
    assert in_hello[0] == 1.0  # newest first
    assert to_other == [2.0, 1.0]
    assert to_new == [2.0]


def test_a_slow_drawer_is_dropped(client: TestClient) -> None:
    tap = _tap(client)
    slow = _Client()

    async def run() -> list[str]:
        for _ in range(RAW_QUEUE_LIMIT):
            slow.queue.put_nowait("x")
        tap._clients.append(slow)
        tap.push_pass(0)
        assert slow not in tap._clients
        out = []
        while not slow.queue.empty():
            out.append(slow.queue.get_nowait())
        return out

    assert client.portal is not None
    assert client.portal.call(run)[-1] == ""  # the writer's cue to close


def test_rate_counts_ticks_a_second(client: TestClient) -> None:
    tap = _tap(client)

    async def run() -> float:
        tap._samples.clear()
        tap._sample(0)
        tap._count += 50
        tap._sample(500)
        return tap.rate()

    assert client.portal is not None
    assert client.portal.call(run) == 100.0


def test_the_tap_follows_a_new_days_session(client: TestClient) -> None:
    td = app_state(client)
    td.session.started_day = td.clock.today() - timedelta(days=1)
    old = td.session
    assert client.portal is not None
    client.portal.call(td.start_session)
    assert td.session is not old
    wait_until(lambda: td.session.health().last_tick_ts is not None, what="the new session's ticks")
    with client.websocket_connect("/ws/raw") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["payload"]["ticks"], "the new session's ticks reach the tap"
        _ticks(ws, 10)
