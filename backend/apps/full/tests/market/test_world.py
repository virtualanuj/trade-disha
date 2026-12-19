"""Spot gold and silver from cTrader in the running app (E65): credentials entered in the
app start the stream with no restart, its ticks are a side market, and the bullion bias
reads them."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.api import snapshot as snapshot_api
from tradedisha.bullion.market.world import WorldTracker
from tradedisha.core.connections import Connection
from tradedisha.core.events import CandlesRepaired
from tradedisha.core.feed.provider import Tick
from tradedisha.core.main import create_app
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.ctrader.connection import CtraderConnection, spot_candles
from tradedisha.ctrader.feed.stream import Bar
from tradedisha.testsupport.app import app_state, publish, wait_until
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.ctrader import GOLD_ID, FakeServer, spot_event
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.settings import FullSettings

SOURCE = "cTrader (demo)"


def _ctrader(client: TestClient) -> CtraderConnection:
    conn: Connection = app_state(client).connections["ctrader"]
    assert isinstance(conn, CtraderConnection)
    return conn


class HoldServer(FakeServer):
    """Plays its events, then stays open until the stream is stopped."""

    async def _iter(self) -> AsyncIterator[str]:
        while self._events:
            yield self._events.pop(0)
        await asyncio.Event().wait()


@pytest.fixture
def app(settings: FullSettings) -> Iterator[TestClient]:
    settings = settings.model_copy(
        update={"ctrader_client_id": "app-id", "ctrader_client_secret": "app-secret"}
    )
    with TestClient(create_app(settings)) as c:
        yield c


def _wire(client: TestClient, servers: list[FakeServer]) -> WorldTracker:
    """A tracker on the (synthetic) session, the app's cTrader bound beside the synthetic
    feed, and the fake cTrader server behind its stream."""
    s = app_state(client).session
    conn = _ctrader(client)
    tracker = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"}, SOURCE)
    assert client.portal is not None
    client.portal.call(bullion_of(s).attach_world, tracker)

    async def factory(_: str) -> FakeServer:
        return servers.pop(0) if servers else HoldServer()

    conn.socket_factory = factory
    s.bind_spot(conn)
    return tracker


def _tokens_sent(server: FakeServer) -> list[str]:
    return [str(m["payload"]["accessToken"]) for m in server.sent if m["payloadType"] == 2149]


def test_saving_credentials_starts_the_stream_with_no_restart(app: TestClient) -> None:
    gold = HoldServer([spot_event(GOLD_ID, bid=260_000_000, ask=260_020_000)])
    tracker = _wire(app, [gold])
    assert app.get("/api/health").json()["ctrader"] == "missing"
    before = app.get("/api/ctrader").json()
    assert (before["state"], before["streaming"]) == ("missing", False)

    r = app.put("/api/ctrader/credentials", json={"access_token": "tok-1", "refresh_token": "r-1"})
    assert r.status_code == 200
    wait_until(lambda: tracker.quotes()[0].ltp is not None)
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
    conn = _ctrader(app)
    assert conn.stream is not None
    assert conn.stream.on_gap == conn.gap_hook
    assert (
        conn.on_gap == bullion_of(app_state(app).session)._world_gap
    )  # a reconnect fills its gap (E69)


def test_a_new_token_reconnects_with_it_and_forget_stops_it(app: TestClient) -> None:
    first, second = HoldServer(), HoldServer()
    _wire(app, [first, second])
    app.put("/api/ctrader/credentials", json={"access_token": "tok-1"})
    wait_until(lambda: _tokens_sent(first) == ["tok-1"])
    app.put("/api/ctrader/credentials", json={"access_token": "tok-2"})
    wait_until(lambda: _tokens_sent(second) == ["tok-2"])
    gone = app.delete("/api/ctrader/credentials").json()
    assert (gone["state"], gone["streaming"]) == ("missing", False)


def test_a_refused_token_is_refreshed_once_and_the_stream_starts_again(app: TestClient) -> None:
    refused = FakeServer(errors={2149: {"errorCode": "CH_ACCESS_TOKEN_INVALID"}})
    good = HoldServer()
    _wire(app, [refused, good])
    creds = _ctrader(app).creds
    creds.transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200, json={"accessToken": "tok-new", "refreshToken": "r-new", "expiresIn": 2_628_000}
        )
    )
    app.put("/api/ctrader/credentials", json={"access_token": "tok-old", "refresh_token": "r-1"})
    wait_until(lambda: _tokens_sent(good) == ["tok-new"])
    assert creds.current().refresh_token == "r-new"


def test_refresh_now_reports_a_refusal(app: TestClient) -> None:
    _ctrader(app).creds.transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"errorCode": "BAD", "description": "expired"})
    )
    app.put("/api/ctrader/credentials", json={"access_token": "t", "refresh_token": "r"})
    r = app.post("/api/ctrader/refresh")
    assert r.status_code == 400
    assert "expired" in r.json()["detail"]


def test_spot_ticks_are_a_side_market_recorded_with_bullion(client: TestClient) -> None:
    s = app_state(client).session
    assert client.portal is not None
    client.portal.call(bullion_of(s).attach_world, WorldTracker({"gold": "XAUUSD"}, SOURCE))
    assert s.is_side_market("CT|XAUUSD")
    now = s.clock.now_ms()
    publish(client, Tick("CT|XAUUSD", now, 2600.0), now)
    client.portal.call(s.bullion_tick_store.flush)
    n = s._conn.execute("SELECT COUNT(*) FROM bullion_ticks WHERE key = 'CT|XAUUSD'").fetchone()
    assert n[0] == 1
    assert nse_of(s).candles.current("CT|XAUUSD") is None  # never the index candles


def test_each_metal_and_its_mini_read_their_own_spot_price(client: TestClient) -> None:
    s = app_state(client).session
    assert client.portal is not None
    assert bullion_of(s).world_votes("GOLD", 0) == []  # no cTrader on the synthetic feed
    world = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"}, SOURCE)
    client.portal.call(bullion_of(s).attach_world, world)
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    for name, base in (("gold", 2600.0), ("silver", 30.0)):
        bars = [Bar(minute - (20 - i) * MINUTE_MS, 1, 1, 1, base, 0) for i in range(20)]
        world.seed(name, spot_candles(world.symbols[name], bars))
    # gold up 0.125 % (half of full), silver down 1 %
    publish(client, Tick("CT|XAUUSD", now, 2603.25), now)
    publish(client, Tick("CT|XAGUSD", now, 29.7), now)
    gold = {r.name: r for r in bullion_of(s).world_votes("GOLDM", minute)}
    silver = {r.name: r for r in bullion_of(s).world_votes("SILVER", minute)}
    assert gold["world_metal"].note.startswith("Spot XAUUSD +0.12%")
    assert gold["world_metal"].score == pytest.approx(0.5)
    assert silver["world_metal"].score == -1.0
    assert gold["world_metal"].info is not None
    assert gold["world_metal"].info.source == "XAUUSD spot · cTrader (demo)"


def test_without_credentials_set_up_nothing_loads(client: TestClient) -> None:
    assert _ctrader(client).auth_state() == "not_configured"
    assert bullion_of(app_state(client).session).world is None
    assert client.get("/api/ctrader").json()["state"] == "not_configured"


def test_the_spot_prices_have_a_chart_of_their_own(client: TestClient) -> None:
    """E67: XAUUSD is a chart at every interval, from the tracker's minutes and the CT ticks."""
    s = app_state(client).session
    assert client.get("/api/chart/XAUUSD").status_code == 404  # no cTrader yet
    world = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"}, SOURCE)
    assert client.portal is not None
    client.portal.call(bullion_of(s).attach_world, world)
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    bars = [Bar(minute - (3 - i) * MINUTE_MS, 1, 2, 0.5, 2600.0 + i, 0) for i in range(3)]
    world.seed("gold", spot_candles("XAUUSD", bars))
    body = client.get("/api/chart/xauusd", params={"interval": "1m"}).json()
    assert body["name"] == "XAUUSD"
    assert [c["c"] for c in body["candles"]] == [2600.0, 2601.0, 2602.0]
    assert all(o["vwap"] is None for o in body["overlays"])  # no volume, no VWAP
    later = (now // 10_000 + 6) * 10_000
    for dt, ltp in [(0, 2610.0), (4_000, 2612.0), (10_000, 2611.0)]:
        tick = Tick("CT|XAUUSD", later + dt, ltp)
        publish(client, tick, later + dt)
    tens = client.get("/api/chart/XAUUSD", params={"interval": "10s"}).json()["candles"]
    assert [(c["t"], c["o"], c["h"]) for c in tens if c["t"] == later] == [(later, 2610.0, 2612.0)]
    assert "XAUUSD" in s.chart.names
    # the minute in progress is the tracker's own (E59)
    assert "1m" in {f.interval for f in s.chart.forming("XAUUSD")}


def test_a_reconnect_gap_fills_the_spot_minutes_and_tells_the_pages(client: TestClient) -> None:
    """E69: the bars cTrader sends after a reconnect replace the minutes missed."""
    s = app_state(client).session
    world = WorldTracker({"gold": "XAUUSD"}, SOURCE)
    assert client.portal is not None
    client.portal.call(bullion_of(s).attach_world, world)
    announced: list[str] = []
    s.events.subscribe(CandlesRepaired, lambda e: announced.append(e.market))
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    first = minute - 4 * MINUTE_MS
    publish(client, Tick("CT|XAUUSD", first, 2600.0), first)
    world.candles.flush_stale(first + MINUTE_MS + 3_000)
    bars = [Bar(first + i * MINUTE_MS, 1, 2, 0.5, 2600.0 + i, 3) for i in range(1, 4)]

    client.portal.call(bullion_of(s)._world_gap, "CT|XAUUSD", spot_candles("XAUUSD", bars))
    wait_until(lambda: announced == ["spot"], what="the pages told")  # a task of its own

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
    silver = spot_candles("XAGUSD", bars)
    client.portal.call(
        bullion_of(s)._world_gap, "CT|XAGUSD", silver
    )  # a symbol not loaded: nothing
    assert announced == ["spot"]


# -- the day's range and the price five minutes ago (E70) --------------------------------


def _ten_minutes(minute: int) -> list[Bar]:
    """Closes 2600 to 2609, the last ending at `minute`."""
    closes = [(minute - (10 - i) * MINUTE_MS, 2600.0 + i) for i in range(10)]
    return [Bar(t, c, c, c, c, 0) for t, c in closes]


def test_the_quotes_carry_the_spot_days_range_and_the_price_five_minutes_ago(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = app_state(client).session
    world = WorldTracker({"gold": "XAUUSD"}, SOURCE)
    assert client.portal is not None
    client.portal.call(bullion_of(s).attach_world, world)
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    world.seed("gold", spot_candles("XAUUSD", _ten_minutes(minute)))  # closes 2600 to 2609
    publish(client, Tick("CT|XAUUSD", now, 2611.0), now)
    # the spot day began three minutes before `minute`: the last three bars and the tick
    day = (minute - 3 * MINUTE_MS, minute + 3_600_000)
    monkeypatch.setattr(snapshot_api, "spot_day", lambda _now: day)
    gold = {q["name"]: q for q in client.get("/api/quotes").json()}["XAUUSD"]
    assert (gold["day_high"], gold["day_low"]) == (2611.0, 2607.0)
    assert gold["ago_5m"] in (2604.0, 2605.0)  # 2605 if the clock crossed a minute since
