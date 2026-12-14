"""The Data drawer's raw feed (enhancement 56): every tick, all fields, on `/ws/raw`."""

import asyncio
import json
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from tradedisha.api.raw import (
    GROUP_OTHER,
    RAW_BATCH_MAX,
    RAW_QUEUE_LIMIT,
    RawFilter,
    RawTap,
    _Client,
    raw_row,
)
from tradedisha.api.schemas import RawTickOut
from tradedisha.app_state import AppState
from tradedisha.feed.bus import StampedTick
from tradedisha.feed.provider import Tick

GROUPS = ["NIFTY", "MCX", "ETF", "Macro", "US", "cTrader", "Other"]


def _td(client: TestClient) -> AppState:
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    return td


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


def _row(**kw: object) -> RawTickOut:
    base: dict[str, object] = {
        "key": "NSE_FO|1",
        "name": "NIFTY 24500 CE",
        "group": "NIFTY",
        "ts": 1,
        "t_in": 2,
        "ltp": 1.0,
    }
    fields: dict[str, object] = {f: None for f in RawTickOut.model_fields if f not in base}
    return RawTickOut.model_validate(fields | base | kw)


def test_hello_names_the_groups_then_ticks_stream_with_every_field(client: TestClient) -> None:
    td = _td(client)
    nifty = td.session.resolved["NIFTY"]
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
        for _ in range(200):  # batches already queued may come before the new hello
            frame = json.loads(ws.receive_text())
            if frame["type"] == "raw_hello":
                break
        else:
            raise AssertionError("no hello after the filter")
        assert all(t["name"].endswith("CE") for t in frame["payload"]["ticks"])
        rows = _ticks(ws, 30)
    assert {r["group"] for r in rows} == {"NIFTY"}
    assert all(r["name"].endswith("CE") for r in rows)


def test_ping_is_answered(client: TestClient) -> None:
    with client.websocket_connect("/ws/raw") as ws:
        ws.receive_text()
        ws.send_text('{"type":"ping"}')
        for _ in range(200):
            if json.loads(ws.receive_text())["type"] == "pong":
                return
    raise AssertionError("no pong")


def test_filter_parse_and_admits() -> None:
    f = RawFilter.parse({"type": "filter", "groups": ["NIFTY", 3], "text": "  24500 "})
    assert f == RawFilter(groups=frozenset({"NIFTY"}), text="24500")
    assert f.admits(_row())
    assert not f.admits(_row(group="MCX"))
    assert not f.admits(_row(name="NIFTY 24600 CE"))
    assert RawFilter.parse({"groups": "x", "text": 5}) == RawFilter()
    assert RawFilter().admits(_row(group="US"))
    assert RawFilter(text="nse_fo|1").admits(_row())  # the key is searched too


def test_an_unknown_key_is_other_and_named_by_its_key() -> None:
    st = StampedTick(Tick(key="X|1", ts=5, ltp=2.5, oi=10), t_in=7)
    row = raw_row(st, {}, {})
    assert (row.name, row.group, row.ltp, row.oi, row.t_in, row.bid) == (
        "X|1",
        GROUP_OTHER,
        2.5,
        10,
        7,
        None,
    )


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
    td = _td(client)
    td.session.started_day = td.clock.today() - timedelta(days=1)
    old = td.session
    assert client.portal is not None
    client.portal.call(td.start_session)
    assert td.session is not old

    async def settle() -> None:
        await asyncio.sleep(0.3)

    client.portal.call(settle)
    with client.websocket_connect("/ws/raw") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["payload"]["ticks"], "the new session's ticks reach the tap"
        _ticks(ws, 10)
