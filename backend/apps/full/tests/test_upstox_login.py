"""The morning login through the app, against a fake Upstox: the callback trades the code for
a token and starts the live feed (NSE's instruments, prices and backfill), and the logout
closes it. No network: every REST call goes to `FakeUpstox`, and the socket is held open.
"""

from __future__ import annotations

import asyncio
import functools
import gzip
import json
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from tradedisha.core import main
from tradedisha.core.clock import IST, DrivenClock
from tradedisha.core.connections import ConnectorContext
from tradedisha.testsupport.app import app_state, wait_until
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import nse_records
from tradedisha.testsupport.nse import nse
from tradedisha.testsupport.settings import FullSettings
from tradedisha.upstox.connection import UpstoxConnection

DAY = date(2026, 11, 13)  # a Friday; `nse_records` lists expiries from 10/11/2026
SPOT = "NSE_INDEX|Nifty 50"
FUTURE = "NSE_FO|40001"


class HeldSocket:
    """A market-data socket that stays open, sending nothing, until it is closed."""

    def __init__(self) -> None:
        self.sent: list[dict[str, object]] = []
        self.shut = asyncio.Event()

    async def send(self, message: bytes) -> None:
        self.sent.append(json.loads(message))

    async def close(self) -> None:
        self.shut.set()

    async def __aiter__(self) -> AsyncIterator[str | bytes]:
        await self.shut.wait()
        nothing: list[bytes] = []
        for frame in nothing:  # keeps this an async generator
            yield frame


class FakeUpstox:
    """Upstox's REST, by path: what a login and a start at 11:00 ask for. `down` names the
    paths that answer 500; a path it does not know (the MCX file, so no bullion) is a 404."""

    def __init__(self) -> None:
        self.down: set[str] = set()
        self.calls: list[tuple[str, str]] = []
        self.tokens_seen: set[str] = set()
        self.sockets: list[HeldSocket] = []

    async def open_socket(self, url: str) -> HeldSocket:
        assert url == "wss://feed/one-time"
        self.sockets.append(HeldSocket())
        return self.sockets[-1]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.raw_path.decode()).split("?")[0]
        self.calls.append((request.method, path))
        if bearer := request.headers.get("authorization"):
            self.tokens_seen.add(bearer)
        if any(part in path for part in self.down):
            return httpx.Response(500, json={})
        if path.endswith("/NSE.json.gz"):
            return httpx.Response(200, content=gzip.compress(json.dumps(nse_records()).encode()))
        if path == "/v2/login/authorization/token":
            form = parse_qs(request.content.decode())
            assert (form["code"], form["client_secret"]) == (["the-code"], ["the-secret"])
            return httpx.Response(200, json={"access_token": "the-token"})
        if path == "/v2/logout":
            return httpx.Response(200, json={"status": "success"})
        data = self._data(path)
        return httpx.Response(404, json={}) if data is None else httpx.Response(200, json=data)

    def _data(self, path: str) -> dict[str, object] | None:
        if path.endswith("/market-quote/ltp"):
            quote = {"instrument_token": SPOT, "last_price": 25_010.0}
            return {"data": {"NSE_INDEX:Nifty 50": quote}}
        if "/intraday/" in path:  # newest first; 09:14 is before the open
            rows = [
                [f"2026-11-13T{t}:00+05:30", 25_000, 25_020, 24_990, 25_010, 100, 0]
                for t in ("11:00", "10:59", "10:58", "09:14")
            ]
            return {"data": {"candles": rows}}
        if path.endswith("/option/chain"):
            legs = [r for r in nse_records() if r.get("instrument_type") in ("CE", "PE")]
            return {
                "data": [
                    {
                        "call_options": {
                            "instrument_key": leg["instrument_key"],
                            "market_data": {"oi": 5_000, "prev_oi": 4_000},
                        }
                    }
                    for leg in legs
                ]
            }
        if "/days/1/" in path:
            return {"data": {"candles": [["2026-11-12T00:00:00+05:30", 1, 26_300, 21_700, 1, 0]]}}
        if path.endswith("/market-data-feed/authorize"):
            return {"data": {"authorized_redirect_uri": "wss://feed/one-time"}}
        return None


@pytest.fixture
def upstox() -> FakeUpstox:
    return FakeUpstox()


@pytest.fixture
def live_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, upstox: FakeUpstox
) -> Iterator[TestClient]:
    """The full app on the live feed at 11:00 on `DAY`, its connectors on the fake REST."""
    context = functools.partial(ConnectorContext, transport=httpx.MockTransport(upstox))
    monkeypatch.setattr(main, "ConnectorContext", context)
    at_eleven = DrivenClock(datetime(DAY.year, DAY.month, DAY.day, 11, 0, tzinfo=IST))
    app_clock = main.app_clock
    monkeypatch.setattr(main, "app_clock", lambda cfg, mods, _: app_clock(cfg, mods, at_eleven))
    settings = FullSettings(
        _env_file=None,
        db_path=tmp_path / "live.sqlite",
        data_dir=tmp_path,
        feed_provider="upstox",
        upstox_api_key="the-key",
        upstox_api_secret="the-secret",
        strike_window=2,
        frontend_url="http://page.test",
    )
    with TestClient(main.create_app(settings)) as c:
        connection = app_state(c).connections["upstox"]
        assert isinstance(connection, UpstoxConnection)
        connection.socket_factory = upstox.open_socket
        yield c


def _come_back_from_upstox(client: TestClient) -> httpx.Response:
    """Press Login, and return as Upstox sends the browser back: the code, and our state."""
    dialog = client.get("/api/auth/login", follow_redirects=False).headers["location"]
    state = parse_qs(urlsplit(dialog).query)["state"][0]
    r: httpx.Response = client.get(
        "/api/auth/callback", params={"code": "the-code", "state": state}, follow_redirects=False
    )
    return r


def _feed_reads(client: TestClient, state: str) -> None:
    """Wait until the health names this feed state; the socket opens and shuts in its own task."""
    wait_until(
        lambda: client.get("/api/health").json()["feed"]["state"] == state,
        what=f"the feed to read {state}",
    )


def test_a_login_starts_the_live_feed_and_sends_the_browser_home(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    r = _come_back_from_upstox(live_client)
    assert (r.status_code, r.headers["location"]) == (302, "http://page.test")

    _feed_reads(live_client, "connected")
    assert live_client.get("/api/health").json()["auth"] == "valid"
    (nifty,) = live_client.get("/api/instruments").json()
    assert (nifty["index"], nifty["atm"]) == ("NIFTY", 25_000.0)  # from the quote, 25,010
    assert (nifty["options_expiry"], nifty["future"]["instrument_key"]) == ("2026-11-17", FUTURE)
    assert upstox.tokens_seen == {"Bearer the-token"}
    (socket,) = upstox.sockets
    subscribed = {k for m in socket.sent for k in m["data"]["instrumentKeys"]}  # type: ignore[index]
    assert {SPOT, FUTURE} <= subscribed


def test_a_start_at_eleven_backfills_the_morning(live_client: TestClient) -> None:
    _come_back_from_upstox(live_client)
    part = nse(live_client)
    store = app_state(live_client).session.candle_store
    morning = [ist_ms(DAY, 10, 58), ist_ms(DAY, 10, 59)]  # closed minutes since the open only
    for key in (SPOT, FUTURE):
        assert [c.minute_ts for c in part.candles.closed(key)] == morning
        stored = store.read(key, ist_ms(DAY, 0, 0), ist_ms(DAY, 23, 59))
        assert [c.minute_ts for c in stored] == morning
    assert part.range_52w == {"NIFTY": (26_300.0, 21_700.0)}
    chain = live_client.get("/api/chain/NIFTY").json()
    assert chain["oi_baseline"] == "session_open"


def test_a_start_whose_backfill_fails_still_goes_live(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    """Each part is lost on its own: the feed starts, warming up from its own ticks."""
    upstox.down = {"/intraday/", "/option/chain", "/days/1/"}
    r = _come_back_from_upstox(live_client)
    assert r.status_code == 302
    part = nse(live_client)
    assert part.candles.closed(SPOT) == []
    assert part.range_52w == {}
    assert live_client.get("/api/chain/NIFTY").json()["oi_baseline"] == "partial"
    _feed_reads(live_client, "connected")
    events = app_state(live_client).conn.execute(
        "SELECT detail FROM feed_events WHERE kind = 'backfill'"
    )
    assert [r[0] for r in events] == ["NIFTY candles=failed/0/failed/0 baseline=failed 52w=failed"]


def test_a_login_whose_feed_cannot_start_says_so_and_is_kept(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    upstox.down = {"/NSE.json.gz"}
    r = _come_back_from_upstox(live_client)
    assert r.status_code == 502
    assert r.json()["detail"].startswith("Logged in, but the feed did not start")
    assert live_client.get("/api/health").json()["auth"] == "valid"

    upstox.down = set()  # the trader presses Login again
    assert _come_back_from_upstox(live_client).status_code == 302
    _feed_reads(live_client, "connected")


def test_a_refused_code_is_reported_and_starts_nothing(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    upstox.down = {"/authorization/token"}
    r = _come_back_from_upstox(live_client)
    assert r.status_code == 400
    assert "Upstox refused the login" in r.json()["detail"]
    assert live_client.get("/api/instruments").json() == []


def test_a_callback_without_a_code_is_refused(live_client: TestClient) -> None:
    r = live_client.get("/api/auth/callback", follow_redirects=False)
    assert (r.status_code, r.json()["detail"]) == (400, "Upstox did not send a login code.")


def test_a_logout_ends_the_login_at_upstox_and_closes_the_socket(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    _come_back_from_upstox(live_client)
    _feed_reads(live_client, "connected")
    assert live_client.post("/api/auth/logout").json() == {"auth": "missing"}
    assert ("DELETE", "/v2/logout") in upstox.calls
    assert upstox.sockets[0].shut.is_set()
    _feed_reads(live_client, "disconnected")
    assert len(upstox.sockets) == 1  # it waits for the next login
