"""cTrader as a connection: what it does when cTrader refuses the stream."""

from __future__ import annotations

import httpx

from tradedisha.core.events import CtraderChanged, EventBus
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import connect
from tradedisha.ctrader.auth import CtraderCredentials
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.ctrader.connection import CtraderConnection
from tradedisha.testsupport.ctrader import GOLD_ID, NOW, FakeServer, spot_event

ACCOUNTS_BY_TOKEN = 2149
TOKEN_REFUSED = {ACCOUNTS_BY_TOKEN: {"errorCode": "CH_ACCESS_TOKEN_INVALID"}}
MOST = 5  # refreshes the fake cTrader allows before it refuses them: the test ends either way


class Refreshes:
    """cTrader's token endpoint: a new pair each time, counted."""

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, _: httpx.Request) -> httpx.Response:
        self.count += 1
        if self.count > MOST:
            return httpx.Response(200, json={"errorCode": "BAD", "description": "too many"})
        pair = {"accessToken": f"tok-{self.count}", "refreshToken": f"r-{self.count}"}
        return httpx.Response(200, json=pair | {"expiresIn": 2_628_000})


async def _connection(
    servers: list[FakeServer], events: EventBus | None = None
) -> tuple[CtraderConnection, Refreshes]:
    """A connection with a token saved, the fake servers behind its sockets in turn (the last
    one for every socket after it)."""
    settings = CtraderSettings(_env_file=None, ctrader_client_id="id", ctrader_client_secret="s")
    events = events or EventBus()
    refreshes = Refreshes()
    creds = CtraderCredentials(
        settings,
        connect(":memory:"),
        events,
        now_ms=lambda: NOW,
        transport=httpx.MockTransport(refreshes),
    )
    await creds.save(access_token="tok-0", refresh_token="r-0")
    conn = CtraderConnection(creds, events, host="demo", now_ms=lambda: NOW)

    async def factory(_: str) -> FakeServer:
        return servers.pop(0) if len(servers) > 1 else servers[0]

    conn.socket_factory = factory
    return conn, refreshes


async def _ticks(conn: CtraderConnection) -> list[Tick]:
    """The stream's ticks until it ends by itself, or its first one (an open stream never ends)."""
    feed = conn.open_stream()
    assert feed is not None
    await feed.subscribe(["CT|XAUUSD"])
    out: list[Tick] = []
    async for t in feed.ticks():
        out.append(t)
        await feed.close()
    return out


def _refusing_the_token() -> FakeServer:
    return FakeServer(errors=TOKEN_REFUSED)


async def test_a_refused_token_is_refreshed_and_the_stream_opens_on_the_new_one() -> None:
    good = FakeServer([spot_event(GOLD_ID, bid=260_000_000, ask=260_020_000)])
    conn, refreshes = await _connection([_refusing_the_token(), good])
    assert len(await _ticks(conn)) == 1
    assert refreshes.count == 1
    assert conn.creds.current().access_token == "tok-1"


async def test_a_token_refused_again_after_its_refresh_is_not_refreshed_again() -> None:
    """cTrader gives a new token and refuses that too: the stream stops there, with one
    refresh spent, and does not ask for token after token."""
    conn, refreshes = await _connection([_refusing_the_token()])
    assert await _ticks(conn) == []
    assert refreshes.count == 1


async def test_a_refused_account_is_not_answered_with_a_new_token() -> None:
    """The token has no account of this server's kind: another token would have none either."""
    live_only = FakeServer(accounts=[{"ctidTraderAccountId": 5, "isLive": True}])
    conn, refreshes = await _connection([live_only])
    assert await _ticks(conn) == []
    assert refreshes.count == 0
    assert conn.stream is not None
    assert conn.stream.rejected


async def test_a_token_already_replaced_is_not_refreshed_for_the_old_ones_refusal() -> None:
    """The hourly refresh put a new token in place, and cTrader then ends the stream still on
    the old one: the stream opens again on the token in force."""

    class ReplacedMeanwhile(FakeServer):
        async def send(self, message: str) -> None:
            if not self.sent:
                await conn.creds.refresh()  # as the hourly check does
            await super().send(message)

    good = FakeServer([spot_event(GOLD_ID, bid=260_000_000, ask=260_020_000)])
    refused = ReplacedMeanwhile(errors=TOKEN_REFUSED)
    conn, refreshes = await _connection([refused, good])
    assert len(await _ticks(conn)) == 1
    assert refreshes.count == 1
    assert conn.creds.current().access_token == "tok-1"


async def test_a_refusal_that_stands_is_told_to_the_pages_until_the_stream_opens_again() -> None:
    """The token's date has not passed, so the credentials alone still read as valid."""
    events = EventBus()
    conn, _ = await _connection([_refusing_the_token()], events)
    told: list[str] = []

    async def note(e: CtraderChanged) -> None:
        told.append(e.state)

    events.subscribe(CtraderChanged, note)
    assert conn.auth_state() == "valid"
    assert await _ticks(conn) == []
    assert (conn.auth_state(), told[-1]) == ("refused", "refused")
    assert conn.creds.state() == "valid"

    conn.open_stream()  # as after new credentials are saved
    assert conn.auth_state() == "valid"
    await conn.creds.forget()
    assert conn.auth_state() == "missing"


async def test_a_token_replaced_after_a_refusal_is_no_refusal() -> None:
    good = FakeServer([spot_event(GOLD_ID, bid=260_000_000, ask=260_020_000)])
    conn, _ = await _connection([_refusing_the_token(), good])
    await _ticks(conn)
    assert conn.auth_state() == "valid"
