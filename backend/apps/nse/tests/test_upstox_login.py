"""The morning login through the app, against a fake Upstox: the callback trades the code for
a token and starts the live feed (NSE's instruments, prices and backfill), and the logout
closes it. Then the Analytics Token in its place (Admin -> Upstox). No
network: every REST call goes to `FakeUpstox`, and the socket is held open.
"""

from __future__ import annotations

import asyncio
import functools
import gzip
import json
import time
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from tradedisha.core import main
from tradedisha.core.clock import IST, DrivenClock
from tradedisha.core.connections.connector import ConnectorContext
from tradedisha.core.connections.sources import OptionSnapshot
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.nse.market import part as part_module
from tradedisha.testsupport.app import (
    accept_disclaimer,
    app_state,
    on_loop,
    publish,
    stand_in,
    wait_until,
)
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.macro import macro_of
from tradedisha.testsupport.master import nse_records
from tradedisha.testsupport.nse import nse
from tradedisha.upstox.connection import UpstoxConnection

DAY = date(2026, 11, 13)  # a Friday; `nse_records` lists expiries from 10/11/2026
SPOT = "NSE_INDEX|Nifty 50"
FUTURE = "NSE_FO|40001"


class HeldSocket:
    """A market-data socket that stays open, sending nothing, until it is closed."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []  # each message as the JSON it was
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
    paths that answer 500 and `refused` those that answer another status, for a token that
    ends in `-bad` alone; a path it does not know (the MCX file, so no crude or gold) is a 404."""

    def __init__(self) -> None:
        self.down: set[str] = set()
        self.refused: dict[str, int] = {}
        self.calls: list[tuple[str, str]] = []
        self.tokens_seen: set[str] = set()
        self.sockets: list[HeldSocket] = []
        self.holidays: list[dict[str, object]] = []
        self.prev_oi = 4_000  # the previous close's open interest, by the option chain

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
        for part, status in self.refused.items():
            if part in path and bearer is not None and bearer.endswith("-bad"):
                return httpx.Response(status, json={})
        if path.endswith("/NSE.json.gz"):
            return httpx.Response(200, content=gzip.compress(json.dumps(nse_records()).encode()))
        if path == "/v2/login/authorization/token":
            form = parse_qs(request.content.decode())
            assert (form["code"], form["client_secret"]) == (["the-code"], ["the-secret"])
            return httpx.Response(200, json={"access_token": "the-token"})
        if path == "/v2/logout":
            return httpx.Response(200, json={"status": "success"})
        data = {"data": self.holidays} if path == "/v2/market/holidays" else self._data(path)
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
                            "market_data": {"oi": 5_000, "prev_oi": self.prev_oi},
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
def time_now() -> DrivenClock:
    """The app's clock: 11:00 on `DAY` until a test moves it."""
    return DrivenClock(datetime(DAY.year, DAY.month, DAY.day, 11, 0, tzinfo=IST))


@pytest.fixture
def new_day_check() -> float:
    """Seconds between the app's own looks for a new day: never within a test, unless it
    sets this, so a test that calls `renew_session` itself has no rival."""
    return 3600.0


@pytest.fixture
def live_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    upstox: FakeUpstox,
    time_now: DrivenClock,
    new_day_check: float,
) -> Iterator[TestClient]:
    """The NSE app on the live feed at 11:00 on `DAY`, its connectors on the fake REST."""
    context = functools.partial(ConnectorContext, transport=httpx.MockTransport(upstox))
    monkeypatch.setattr(main, "ConnectorContext", context)
    app_clock = main.app_clock
    monkeypatch.setattr(
        main, "app_clock", lambda cfg, mods, _, days: app_clock(cfg, mods, time_now, days)
    )
    monkeypatch.setattr(main, "NEW_DAY_CHECK_S", new_day_check, raising=False)
    settings = app_settings(
        "nse",
        tmp_path,
        data_dir=tmp_path,
        feed_provider="upstox",
        upstox_api_key="the-key",
        upstox_api_secret="the-secret",
        frontend_url="http://page.test",
    )
    with TestClient(main.create_app(settings)) as c:
        accept_disclaimer(c)
        connection = app_state(c).connections["upstox"]
        assert isinstance(connection, UpstoxConnection)
        connection.socket_factory = upstox.open_socket
        yield c


def _come_back_from_upstox(client: TestClient) -> httpx.Response:
    """Choose the daily login, press Login, and return as Upstox sends the browser back: the
    code, and our state."""
    assert client.put("/api/upstox/login", json={"method": "daily"}).status_code == 200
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
    subscribed = {k for m in socket.sent for k in m["data"]["instrumentKeys"]}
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


@pytest.fixture
def before_the_open(time_now: DrivenClock, monkeypatch: pytest.MonkeyPatch) -> DrivenClock:
    """The app's clock at 08:45, with the opening OI looked at often enough for a test."""
    monkeypatch.setattr(part_module, "OPENING_OI_CHECK_S", 0.01)
    time_now.set_ms(ist_ms(DAY, 8, 45))
    return time_now


def _oi_change(client: TestClient) -> int | None:
    change: int | None = client.get("/api/chain/NIFTY").json()["rows"][0]["ce"]["oi_chg_open"]
    return change


def _chain_calls(upstox: FakeUpstox) -> int:
    return sum(path == "/v2/option/chain" for _, path in upstox.calls)


def test_the_opening_oi_of_a_start_before_the_open_is_read_again_at_the_open(
    before_the_open: DrivenClock, live_client: TestClient, upstox: FakeUpstox
) -> None:
    """Until shortly before the open Upstox still gives the close before last (spec §5.3)."""
    upstox.prev_oi = 1_000
    _come_back_from_upstox(live_client)
    assert _oi_change(live_client) == 4_000
    upstox.prev_oi = 4_900  # it moves on to the last close
    before_the_open.set_ms(ist_ms(DAY, 9, 14, 59))
    time.sleep(0.1)  # some looks of the poll: none may ask yet
    assert _chain_calls(upstox) == 1

    upstox.down = {"/option/chain"}
    before_the_open.set_ms(ist_ms(DAY, 9, 15))
    wait_until(lambda: _chain_calls(upstox) > 2, what="a failed read to be tried again")
    assert _oi_change(live_client) == 4_000  # what it had stays
    upstox.down = set()
    wait_until(lambda: _oi_change(live_client) == 100, what="the last close's OI")
    asked = _chain_calls(upstox)
    time.sleep(0.1)
    assert _chain_calls(upstox) == asked  # once a day


def test_a_start_after_the_open_reads_the_opening_oi_once(
    before_the_open: DrivenClock, live_client: TestClient, upstox: FakeUpstox
) -> None:
    before_the_open.set_ms(ist_ms(DAY, 11, 0))
    _come_back_from_upstox(live_client)
    time.sleep(0.1)
    assert (_chain_calls(upstox), _oi_change(live_client)) == (1, 1_000)


@pytest.fixture
def small_chain(before_the_open: DrivenClock, live_client: TestClient) -> TestClient:
    """The feed live since 11:00 on three strikes a side of 25,000, its opening OI read, so that
    a move of the index brings strikes into the chain (the file has six a side)."""
    before_the_open.set_ms(ist_ms(DAY, 11, 0))
    params = live_client.get("/api/parameters").json()["params"]
    params["nse"]["chain"]["strike_window"] = 3
    body = {"tag": "three strikes", "params": params}
    assert live_client.put("/api/parameters", json=body).status_code == 200
    _come_back_from_upstox(live_client)
    chain = live_client.get("/api/chain/NIFTY").json()
    assert [chain["rows"][0]["strike"], chain["rows"][-1]["strike"]] == [24_850, 25_150]
    return live_client


def _index_moves(client: TestClient, spot: float) -> None:
    """The index goes to `spot`, and the call three strikes above it trades with an OI of 5,300."""
    now = ist_ms(DAY, 11, 0, 1)
    publish(client, Tick(key=SPOT, ts=now, ltp=spot), now)
    chain = on_loop(client, lambda: nse(client).chains)
    assert chain is not None
    row = chain.chains["NIFTY"].rows[spot + 150]
    publish(client, Tick(key=row.ce.key, ts=now, ltp=40.0, oi=5_300), now)


def _top_call(client: TestClient) -> tuple[float, int | None, str]:
    """The highest strike, its call's OI change since the open, and what that is measured from."""
    chain = client.get("/api/chain/NIFTY").json()
    top = chain["rows"][-1]
    return top["strike"], top["ce"]["oi_chg_open"], chain["oi_baseline"]


def test_a_failed_read_for_strikes_that_enter_late_is_tried_again(
    small_chain: TestClient, upstox: FakeUpstox
) -> None:
    """Spec §5.3: their OI change counted from the first tick for the rest of the day."""
    upstox.down = {"/option/chain"}
    _index_moves(small_chain, 25_150)
    wait_until(lambda: _chain_calls(upstox) > 3, what="the failed read to be tried again")
    assert _top_call(small_chain) == (25_300, 0, "partial")
    upstox.down = set()
    wait_until(
        lambda: _top_call(small_chain) == (25_300, 1_300, "session_open"),
        what="the new strikes' opening OI",
    )
    asked = _chain_calls(upstox)
    time.sleep(0.1)
    assert _chain_calls(upstox) == asked  # read once it has come, and left alone


def test_strikes_that_enter_without_a_login_get_their_opening_oi_with_the_next(
    small_chain: TestClient, upstox: FakeUpstox
) -> None:
    """The token was refused and the socket still delivers: nothing can be asked, and the chain
    does not pass the change since the first tick off as the day's."""
    connection = app_state(small_chain).connections["upstox"]
    assert isinstance(connection, UpstoxConnection)
    assert small_chain.portal is not None
    small_chain.portal.call(connection.mark_expired)
    _index_moves(small_chain, 25_150)
    wait_until(lambda: _top_call(small_chain)[2] == "partial", what="the chain to say so")
    assert _top_call(small_chain) == (25_300, 0, "partial")
    assert _chain_calls(upstox) == 1  # the start's
    _come_back_from_upstox(small_chain)
    wait_until(
        lambda: _top_call(small_chain) == (25_300, 1_300, "session_open"),
        what="the new strikes' opening OI",
    )


def test_a_read_that_fails_while_the_poll_reads_another_chain_is_not_forgotten(
    before_the_open: DrivenClock, small_chain: TestClient, upstox: FakeUpstox
) -> None:
    """The poll has done the current chain and waits for the next expiry's when a strike enters
    the current one: ending, it must not count the day as read."""
    market = nse(small_chain)
    connection = app_state(small_chain).connections["upstox"]
    assert isinstance(connection, UpstoxConnection)
    on_loop(small_chain, market.watch_next_chain, "NIFTY")
    wait_until(lambda: _chain_calls(upstox) == 2, what="the next chain's own read")
    read = connection.snapshot
    asked: list[date] = []
    failed = asyncio.Event()

    async def snapshot(key: str, expiry: date) -> dict[str, OptionSnapshot]:
        asked.append(expiry)
        if len(asked) == 2:  # the poll at the next expiry's: held until the re-centre's fails
            now = ist_ms(DAY, 11, 0, 1)
            app_state(small_chain).session.tick_bus.publish(
                StampedTick(Tick(key=SPOT, ts=now, ltp=25_150.0), now)
            )
            await failed.wait()
        elif len(asked) in (3, 4):  # the new strikes of the two chains
            if len(asked) == 4:
                failed.set()
            raise httpx.ConnectError("no answer")
        return await read(key, expiry)

    stand_in(connection, "snapshot", snapshot)
    on_loop(small_chain, stand_in, market, "_oi_day", None)  # the poll is due
    wait_until(
        lambda: _top_call(small_chain)[::2] == (25_300, "session_open"),
        what="the new strikes' opening OI",
    )
    assert asked[:2] == [date(2026, 11, 17), date(2026, 11, 23)]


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


# -- the Analytics Token ------------------------------------------------

YEARLY = "analytics-token-0123"
NEXT_DAY = date(2026, 11, 16)  # the Monday after `DAY`


def _save(client: TestClient, **body: str) -> httpx.Response:
    r: httpx.Response = client.put("/api/upstox/login", json=body)
    return r


def _on_the_token(client: TestClient) -> None:
    assert _save(client, method="analytics", token=YEARLY).status_code == 200
    _feed_reads(client, "connected")


def test_the_drawer_starts_on_the_analytics_token(live_client: TestClient) -> None:
    body = live_client.get("/api/upstox").json()
    assert body == {
        "method": "analytics",
        "state": "missing",
        "live": True,
        "token": None,
        "saved_at": None,
        "expires_at": None,
        "refused": False,
    }
    assert live_client.get("/api/health").json()["login"] == "token"


def test_choosing_the_token_starts_the_feed_with_no_browser_login(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    r = _save(live_client, method="analytics", token=YEARLY)
    assert r.status_code == 200
    body = r.json()
    assert (body["method"], body["state"], body["token"]) == ("analytics", "valid", "••••0123")
    assert YEARLY not in r.text
    _feed_reads(live_client, "connected")
    health = live_client.get("/api/health").json()
    assert (health["auth"], health["login"]) == ("valid", "token")
    assert upstox.tokens_seen == {f"Bearer {YEARLY}"}


def test_switching_while_live_reopens_the_socket_on_the_new_login(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    _come_back_from_upstox(live_client)
    _feed_reads(live_client, "connected")
    session = app_state(live_client).session

    _save(live_client, token=YEARLY)  # saved for later: the stream is left alone
    assert len(upstox.sockets) == 1
    _on_the_token(live_client)
    old, new = upstox.sockets
    assert old.shut.is_set()
    assert not new.shut.is_set()
    keys = [{k for m in s.sent for k in m["data"]["instrumentKeys"]} for s in (old, new)]
    assert keys[0] == keys[1]
    assert app_state(live_client).session is session  # the day's candles and signals stay

    _save(live_client, method="daily")  # the daily login still stands
    _feed_reads(live_client, "connected")
    assert len(upstox.sockets) == 3
    assert ("DELETE", "/v2/logout") not in upstox.calls


def test_switching_to_a_daily_login_not_yet_made_waits_for_it(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    _on_the_token(live_client)
    assert _save(live_client, method="daily").json()["state"] == "missing"
    _feed_reads(live_client, "disconnected")
    assert upstox.sockets[0].shut.is_set()
    assert live_client.get("/api/health").json()["banner"]["code"] == "login_missing"

    _come_back_from_upstox(live_client)
    _feed_reads(live_client, "connected")


def test_the_token_cannot_be_chosen_with_none_saved(live_client: TestClient) -> None:
    r = _save(live_client, method="analytics")
    assert (r.status_code, r.json()["detail"]) == (
        400,
        "Save an Analytics Token first, then switch to it.",
    )


def test_a_token_whose_feed_cannot_start_says_so_and_is_kept(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    upstox.down = {"/NSE.json.gz"}
    r = _save(live_client, method="analytics", token=YEARLY)
    assert r.status_code == 502
    assert r.json()["detail"].startswith("Saved, but the feed did not start")
    assert live_client.get("/api/upstox").json()["method"] == "analytics"


def test_saving_a_token_upstox_refuses_says_so(live_client: TestClient, upstox: FakeUpstox) -> None:
    """Not "login required", which is the daily login's remedy."""
    upstox.refused = {"/ltp": 401}  # the start's first call, before any other is refused
    r = _save(live_client, method="analytics", token=f"{YEARLY}-bad")
    assert r.status_code == 502
    assert r.json()["detail"] == (
        "Saved, but the feed did not start: Upstox refused the token:"
        " it is wrong, or was ended there"
    )
    assert live_client.get("/api/upstox").json()["refused"] is True


def test_a_refused_token_and_a_forgotten_one_each_have_their_banner(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    def banner() -> str:
        return str(live_client.get("/api/health").json()["banner"]["code"])

    _on_the_token(live_client)
    upstox.refused = {"/market-data-feed/authorize": 401}
    _save(live_client, token="a-token-upstox-ended-bad")
    wait_until(lambda: banner() == "token_expired", what="the refusal to show")
    assert live_client.get("/api/upstox").json()["refused"] is True

    assert live_client.delete("/api/upstox/token").json()["token"] is None
    assert banner() == "token_missing"


def test_login_and_logout_are_refused_on_the_token(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    _on_the_token(live_client)
    assert live_client.get("/api/auth/login", follow_redirects=False).status_code == 400
    assert live_client.post("/api/auth/logout").status_code == 400
    assert ("DELETE", "/v2/logout") not in upstox.calls
    _feed_reads(live_client, "connected")


def test_testing_a_token_asks_for_a_price_and_opens_the_stream_once(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    r = live_client.post("/api/upstox/test", json={"token": YEARLY})
    assert r.json() == {
        "prices": {"ok": True, "detail": "NIFTY 50 at 25,010.00"},
        "stream": {"ok": True, "detail": "Opened"},
    }
    assert upstox.tokens_seen == {f"Bearer {YEARLY}"}
    (socket,) = upstox.sockets
    assert socket.shut.is_set()
    assert live_client.get("/api/upstox").json()["token"] is None  # a test saves nothing


@pytest.mark.parametrize(
    ("refused", "prices", "stream"),
    [
        ({"/market-data-feed/authorize": 403}, None, "HTTP 403"),
        ({"/ltp": 401, "/authorize": 401}, "refused the token", "refused the token"),
        ({"/ltp": 429}, "HTTP 429", None),
    ],
)
def test_testing_a_token_says_which_part_upstox_refused(
    live_client: TestClient,
    upstox: FakeUpstox,
    refused: dict[str, int],
    prices: str | None,
    stream: str | None,
) -> None:
    upstox.refused = refused
    body = live_client.post("/api/upstox/test", json={"token": "some-token-bad"}).json()
    for part, want in (("prices", prices), ("stream", stream)):
        assert body[part]["ok"] is (want is None)
        assert (want or "") in body[part]["detail"]


def test_a_refused_token_that_passes_its_test_is_used_again(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    _on_the_token(live_client)
    upstox.refused = {"/market-data-feed/authorize": 401}
    _save(live_client, token="a-year-long-token-bad")
    wait_until(lambda: live_client.get("/api/upstox").json()["refused"] is True, what="the refusal")
    upstox.refused = {}
    assert live_client.post("/api/upstox/test", json={}).json()["stream"]["ok"] is True
    assert live_client.get("/api/upstox").json()["refused"] is False
    _feed_reads(live_client, "connected")


def test_a_test_with_no_token_is_refused(live_client: TestClient) -> None:
    r = live_client.post("/api/upstox/test", json={})
    assert (r.status_code, r.json()["detail"]) == (400, "There is no Analytics Token to test.")


# -- the exchanges' holidays ---------------------------------------------


def _shut(day: date, *exchanges: str) -> dict[str, object]:
    return {
        "date": day.isoformat(),
        "description": "A holiday",
        "holiday_type": "TRADING_HOLIDAY",
        "closed_exchanges": list(exchanges),
        "open_exchanges": [],
    }


def _refresh(client: TestClient, *, due: bool = True) -> None:
    td = app_state(client)
    if due:
        td._days_due = 0.0
    assert client.portal is not None
    client.portal.call(td.refresh_market_days)


def test_the_holidays_are_fetched_at_start_with_no_login(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    assert ("GET", "/v2/market/holidays") in upstox.calls
    assert live_client.get("/api/health").json()["auth"] == "missing"


def test_a_holiday_announced_today_closes_each_market_at_once(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    td = app_state(live_client)
    mcx = macro_of(td.session).mcx_clock
    assert (td.clock.status(), mcx.status()) == ("live", "live")
    upstox.holidays = [_shut(DAY, "NSE", "MCX")]
    _refresh(live_client)
    assert (td.clock.status(), mcx.status()) == ("holiday", "holiday")
    assert live_client.get("/api/health").json()["market_status"] == "holiday"


def test_a_fetch_that_fails_keeps_the_last_list(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    td = app_state(live_client)
    upstox.holidays = [_shut(DAY, "NSE")]
    _refresh(live_client)
    upstox.down = {"/market/holidays"}
    _refresh(live_client)
    assert td.clock.status() == "holiday"


def test_the_list_is_not_asked_for_again_until_due(
    live_client: TestClient, upstox: FakeUpstox
) -> None:
    asked = len(upstox.calls)
    _refresh(live_client, due=False)
    assert len(upstox.calls) == asked


# -- a new day on the token: nobody logs in, so the app starts the day itself ------------


def _renew(client: TestClient) -> bool:
    assert client.portal is not None
    renewed: bool = client.portal.call(app_state(client).renew_session)
    return renewed


def _at(time_now: DrivenClock, day: date, hour: int, minute: int) -> None:
    time_now.set_ms(ist_ms(day, hour, minute))


def test_the_token_starts_each_new_day_once_at_0845(
    live_client: TestClient, time_now: DrivenClock
) -> None:
    _on_the_token(live_client)
    td = app_state(live_client)
    old = td.session
    _at(time_now, NEXT_DAY, 8, 44)
    assert not _renew(live_client)
    _at(time_now, NEXT_DAY, 8, 45)
    assert _renew(live_client)
    assert td.session is not old
    assert td.session.started_day == NEXT_DAY
    _feed_reads(live_client, "connected")
    assert not _renew(live_client)


def test_a_new_day_that_fails_to_start_is_tried_again(
    live_client: TestClient, time_now: DrivenClock, upstox: FakeUpstox
) -> None:
    _on_the_token(live_client)
    _at(time_now, NEXT_DAY, 8, 45)
    upstox.down = {"/NSE.json.gz"}
    with pytest.raises(Exception, match="500"):
        _renew(live_client)
    upstox.down = set()
    assert _renew(live_client)
    _feed_reads(live_client, "connected")


def test_a_start_before_the_days_contracts_are_out_is_renewed_before_the_open(
    live_client: TestClient, time_now: DrivenClock
) -> None:
    """Restarted just after midnight: the session is the new day's, but too early."""
    _at(time_now, NEXT_DAY, 0, 10)
    _on_the_token(live_client)
    early = app_state(live_client).session
    _at(time_now, NEXT_DAY, 8, 45)
    assert _renew(live_client)
    assert app_state(live_client).session is not early


def test_a_session_of_today_is_never_renewed_once_the_markets_open(
    live_client: TestClient, time_now: DrivenClock
) -> None:
    """Logged in at 08:30 and switched to the token at 10:00: the day's session stays."""
    _at(time_now, NEXT_DAY, 8, 30)
    _come_back_from_upstox(live_client)
    _at(time_now, NEXT_DAY, 10, 0)
    _on_the_token(live_client)
    assert not _renew(live_client)


def test_the_daily_login_still_starts_the_day_itself(
    live_client: TestClient, time_now: DrivenClock
) -> None:
    _come_back_from_upstox(live_client)
    _at(time_now, NEXT_DAY, 8, 45)
    assert not _renew(live_client)


@pytest.mark.parametrize("new_day_check", [0.05])
def test_the_app_looks_for_a_new_day_by_itself(
    live_client: TestClient, time_now: DrivenClock
) -> None:
    _on_the_token(live_client)
    _at(time_now, NEXT_DAY, 8, 45)
    wait_until(
        lambda: app_state(live_client).session.started_day == NEXT_DAY, what="the new day's start"
    )
