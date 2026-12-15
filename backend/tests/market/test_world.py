"""Spot gold and silver from cTrader in the running app (E65): credentials entered in the
app start the stream with no restart, its ticks are a side market, and the bullion bias
reads them."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.feed.test_ctrader import GOLD_ID, FakeServer, _spot
from tradedisha.app_state import AppState
from tradedisha.config import Settings
from tradedisha.events import CandlesRepaired
from tradedisha.feed.bus import StampedTick
from tradedisha.feed.ctrader import Bar
from tradedisha.feed.provider import Tick
from tradedisha.main import create_app
from tradedisha.market.candles import MINUTE_MS
from tradedisha.market.world import WorldTracker


class HoldServer(FakeServer):
    """Plays its events, then stays open until the stream is stopped."""

    async def _iter(self) -> AsyncIterator[str]:
        while self._events:
            yield self._events.pop(0)
        await asyncio.Event().wait()


@pytest.fixture
def app(settings: Settings) -> Iterator[TestClient]:
    settings = settings.model_copy(
        update={"ctrader_client_id": "app-id", "ctrader_client_secret": "app-secret"}
    )
    with TestClient(create_app(settings)) as c:
        yield c


def _td(client: TestClient) -> AppState:
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    return td


def _wire(client: TestClient, servers: list[FakeServer]) -> WorldTracker:
    """A tracker on the (synthetic) session, and the fake cTrader behind the stream."""
    s = _td(client).session
    tracker = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"})
    assert client.portal is not None
    client.portal.call(s.attach_world, tracker)

    async def factory(_: str) -> FakeServer:
        return servers.pop(0) if servers else HoldServer()

    s.ctrader_socket_factory = factory
    return tracker


def _wait(check: Callable[[], bool], timeout: float = 3.0) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def _tokens_sent(server: FakeServer) -> list[str]:
    return [str(m["payload"]["accessToken"]) for m in server.sent if m["payloadType"] == 2149]


def test_saving_credentials_starts_the_stream_with_no_restart(app: TestClient) -> None:
    gold = HoldServer([_spot(GOLD_ID, bid=260_000_000, ask=260_020_000)])
    tracker = _wire(app, [gold])
    assert app.get("/api/health").json()["ctrader"] == "missing"
    before = app.get("/api/ctrader").json()
    assert (before["state"], before["streaming"]) == ("missing", False)

    r = app.put("/api/ctrader/credentials", json={"access_token": "tok-1", "refresh_token": "r-1"})
    assert r.status_code == 200
    _wait(lambda: tracker.quotes()[0].ltp is not None)
    assert tracker.quotes()[0].ltp == 2600.1
    assert _tokens_sent(gold) == ["tok-1"]
    status = app.get("/api/ctrader").json()
    assert (status["state"], status["connected"], status["account_id"]) == ("valid", True, 9001)
    assert status["client_id"] == "app-id"
    assert status["access_token"] == "••••"  # short: nothing of it shown
    assert "tok-1" not in r.text
    assert "app-secret" not in r.text
    assert app.get("/api/health").json()["ctrader"] == "valid"
    names = [q["name"] for q in app.get("/api/quotes").json()]
    assert "XAUUSD" in names
    stream = _td(app).session.world_stream
    assert stream is not None
    assert stream.on_gap == _td(app).session._world_gap  # a reconnect fills its gap (E69)


def test_a_new_token_reconnects_with_it_and_forget_stops_it(app: TestClient) -> None:
    first, second = HoldServer(), HoldServer()
    _wire(app, [first, second])
    app.put("/api/ctrader/credentials", json={"access_token": "tok-1"})
    _wait(lambda: _tokens_sent(first) == ["tok-1"])
    app.put("/api/ctrader/credentials", json={"access_token": "tok-2"})
    _wait(lambda: _tokens_sent(second) == ["tok-2"])
    gone = app.delete("/api/ctrader/credentials").json()
    assert (gone["state"], gone["streaming"]) == ("missing", False)


def test_a_refused_token_is_refreshed_once_and_the_stream_starts_again(app: TestClient) -> None:
    refused = FakeServer(errors={2149: {"errorCode": "CH_ACCESS_TOKEN_INVALID"}})
    good = HoldServer()
    _wire(app, [refused, good])
    td = _td(app)
    td.ctrader.transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200, json={"accessToken": "tok-new", "refreshToken": "r-new", "expiresIn": 2_628_000}
        )
    )
    app.put("/api/ctrader/credentials", json={"access_token": "tok-old", "refresh_token": "r-1"})
    _wait(lambda: _tokens_sent(good) == ["tok-new"])
    assert td.ctrader.current().refresh_token == "r-new"


def test_refresh_now_reports_a_refusal(app: TestClient) -> None:
    _td(app).ctrader.transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"errorCode": "BAD", "description": "expired"})
    )
    app.put("/api/ctrader/credentials", json={"access_token": "t", "refresh_token": "r"})
    r = app.post("/api/ctrader/refresh")
    assert r.status_code == 400
    assert "expired" in r.json()["detail"]


def test_spot_ticks_are_a_side_market_recorded_with_bullion(client: TestClient) -> None:
    s = _td(client).session
    assert client.portal is not None
    client.portal.call(s.attach_world, WorldTracker({"gold": "XAUUSD"}))
    assert s.is_side_market("CT|XAUUSD")
    now = s.clock.now_ms()
    client.portal.call(s.tick_bus.publish, StampedTick(Tick("CT|XAUUSD", now, 2600.0), now))
    client.portal.call(s.bullion_tick_store.flush)
    n = s._conn.execute("SELECT COUNT(*) FROM bullion_ticks WHERE key = 'CT|XAUUSD'").fetchone()
    assert n[0] == 1
    assert s.candles.current("CT|XAUUSD") is None  # never the index candles


def test_each_metal_and_its_mini_read_their_own_spot_price(client: TestClient) -> None:
    s = _td(client).session
    assert client.portal is not None
    assert s.bullion_world("GOLD", 0) == []  # no cTrader on the synthetic feed
    world = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"})
    client.portal.call(s.attach_world, world)
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    for name, base in (("gold", 2600.0), ("silver", 30.0)):
        world.seed(name, [Bar(minute - (20 - i) * MINUTE_MS, 1, 1, 1, base, 0) for i in range(20)])
    # gold up 0.125 % (half of full), silver down 1 %
    client.portal.call(s.tick_bus.publish, StampedTick(Tick("CT|XAUUSD", now, 2603.25), now))
    client.portal.call(s.tick_bus.publish, StampedTick(Tick("CT|XAGUSD", now, 29.7), now))
    gold = {r.name: r for r in s.bullion_world("GOLDM", minute)}
    silver = {r.name: r for r in s.bullion_world("SILVER", minute)}
    assert gold["world_metal"].note.startswith("Spot XAUUSD +0.12%")
    assert gold["world_metal"].score == pytest.approx(0.5)
    assert silver["world_metal"].score == -1.0
    assert gold["world_metal"].info is not None
    assert gold["world_metal"].info.source == "XAUUSD spot · cTrader (demo)"


def test_without_credentials_set_up_nothing_loads(client: TestClient) -> None:
    td = _td(client)
    assert td.ctrader.state() == "not_configured"
    assert td.session.world_prices is None
    assert client.get("/api/ctrader").json()["state"] == "not_configured"


def test_the_spot_prices_have_a_chart_of_their_own(client: TestClient) -> None:
    """E67: XAUUSD is a chart at every interval, from the tracker's minutes and the CT ticks."""
    s = _td(client).session
    assert client.get("/api/chart/XAUUSD").status_code == 404  # no cTrader yet
    world = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"})
    assert client.portal is not None
    client.portal.call(s.attach_world, world)
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    bars = [Bar(minute - (3 - i) * MINUTE_MS, 1, 2, 0.5, 2600.0 + i, 0) for i in range(3)]
    world.seed("gold", bars)
    body = client.get("/api/chart/xauusd", params={"interval": "1m"}).json()
    assert body["name"] == "XAUUSD"
    assert [c["c"] for c in body["candles"]] == [2600.0, 2601.0, 2602.0]
    assert all(o["vwap"] is None for o in body["overlays"])  # no volume, no VWAP
    later = (now // 10_000 + 6) * 10_000
    for dt, ltp in [(0, 2610.0), (4_000, 2612.0), (10_000, 2611.0)]:
        tick = Tick("CT|XAUUSD", later + dt, ltp)
        client.portal.call(s.tick_bus.publish, StampedTick(tick, later + dt))
    tens = client.get("/api/chart/XAUUSD", params={"interval": "10s"}).json()["candles"]
    assert [(c["t"], c["o"], c["h"]) for c in tens if c["t"] == later] == [(later, 2610.0, 2612.0)]
    assert "XAUUSD" in s.chart.names
    # the minute in progress is the tracker's own (E59)
    assert "1m" in {f.interval for f in s.chart.forming("XAUUSD")}


def test_a_reconnect_gap_fills_the_spot_minutes_and_tells_the_pages(client: TestClient) -> None:
    """E69: the bars cTrader sends after a reconnect replace the minutes missed."""
    s = _td(client).session
    world = WorldTracker({"gold": "XAUUSD"})
    assert client.portal is not None
    client.portal.call(s.attach_world, world)
    announced: list[str] = []
    s.events.subscribe(CandlesRepaired, lambda e: announced.append(e.market))
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    first = minute - 4 * MINUTE_MS
    client.portal.call(s.tick_bus.publish, StampedTick(Tick("CT|XAUUSD", first, 2600.0), first))
    world.candles.flush_stale(first + MINUTE_MS + 3_000)
    bars = [Bar(first + i * MINUTE_MS, 1, 2, 0.5, 2600.0 + i, 3) for i in range(1, 4)]

    client.portal.call(s._world_gap, "XAUUSD", bars)
    client.portal.call(asyncio.sleep, 0.05)

    closed = world.candles.closed("CT|XAUUSD")
    assert [(c.minute_ts, c.close, c.synthetic) for c in closed] == [
        (first, 2600.0, False),
        (first + MINUTE_MS, 2601.0, False),
        (first + 2 * MINUTE_MS, 2602.0, False),
        (first + 3 * MINUTE_MS, 2603.0, False),
    ]
    detail = s._conn.execute(
        "SELECT detail FROM feed_events WHERE kind = 'gap_backfill'"
    ).fetchone()["detail"]
    assert detail == "spot: XAUUSD minutes=3"
    assert announced == ["spot"]
    client.portal.call(s._world_gap, "XAGUSD", bars)  # a symbol not loaded: nothing
    assert announced == ["spot"]
