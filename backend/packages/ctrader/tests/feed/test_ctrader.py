"""cTrader Open API: spot gold and silver as ticks, history, the token refresh.

Market data only: the client can send nothing outside `SENDABLE`, which holds no trading
message, and every address the module uses is a market-data host.
"""

from __future__ import annotations

import ast
import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from tradedisha.core.feed.provider import Tick
from tradedisha.ctrader.feed import stream as ctrader
from tradedisha.ctrader.feed.stream import (
    DATA_HOSTS,
    SENDABLE,
    Bar,
    Credentials,
    CtraderStream,
    History,
    NotSendableError,
    OnGap,
    SpotMaker,
    TokenRefreshError,
    _frame,
    decode_trendbars,
    refresh_tokens,
)
from tradedisha.testsupport.ctrader import (
    GOLD_ID,
    MINUTE,
    NOW,
    SILVER_ID,
    FakeServer,
    ct_message,
    spot_event,
    trendbar,
)

CREDS = Credentials("app-id", "app-secret", "access-token")


def _stream(
    servers: list[FakeServer],
    history: dict[str, History] | None = None,
    heartbeat_s: float = 10,
    on_gap: OnGap | None = None,
) -> tuple[CtraderStream, list[str], list[float]]:
    urls: list[str] = []
    sleeps: list[float] = []

    async def factory(url: str) -> FakeServer:
        urls.append(url)
        if not servers:  # nothing left to connect to: the test is over
            await stream.close()
            raise ConnectionError("no server")
        return servers.pop(0)

    async def sleep(s: float) -> None:
        sleeps.append(s)

    def on_history(name: str, h: History) -> None:
        if history is not None:
            history[name] = h

    stream = CtraderStream(
        CREDS,
        ["XAUUSD", "XAGUSD"],
        on_history=on_history,
        socket_factory=factory,
        sleep=sleep,
        now_ms=lambda: NOW,
        heartbeat_s=heartbeat_s,
    )
    stream.on_gap = on_gap
    return stream, urls, sleeps


async def _collect(stream: CtraderStream, n: int = 100) -> list[Tick]:
    out: list[Tick] = []
    async for t in stream.ticks():
        out.append(t)
        if len(out) >= n:
            await stream.close()
    return out


async def test_the_stream_authenticates_finds_the_symbols_and_yields_mid_prices() -> None:
    server = FakeServer(
        [
            spot_event(GOLD_ID, bid=260_010_000, ask=260_030_000, timestamp=NOW - 500),
            spot_event(GOLD_ID, ask=260_050_000),  # one side moved: the bid is kept
            spot_event(SILVER_ID, bid=3_050_000, ask=3_052_000, sessionClose=3_000_000),
            spot_event(7, bid=1, ask=2),  # a symbol not asked for
        ]
    )
    stream, urls, _ = _stream([server])
    ticks = await _collect(stream, n=3)
    assert urls == ["wss://demo.ctraderapi.com:5036"]
    kinds = [m["payloadType"] for m in server.sent]
    assert kinds[:4] == [2100, 2149, 2102, 2114]
    assert kinds[-1] == 2127
    assert server.sent[0]["payload"] == {"clientId": "app-id", "clientSecret": "app-secret"}
    assert server.sent[2]["payload"]["ctidTraderAccountId"] == 9001
    sub = server.sent[-1]["payload"]
    assert sub["symbolId"] == [GOLD_ID, SILVER_ID]
    assert sub["subscribeToSpotTimestamp"] is True
    assert [t.key for t in ticks] == ["CT|XAUUSD", "CT|XAUUSD", "CT|XAGUSD"]
    assert (ticks[0].ltp, ticks[0].bid, ticks[0].ask, ticks[0].ts) == (
        2600.2,
        2600.1,
        2600.3,
        NOW - 500,
    )
    assert (ticks[1].ltp, ticks[1].bid, ticks[1].ask, ticks[1].ts) == (
        2600.3,
        2600.1,
        2600.5,
        NOW,
    )
    assert (ticks[2].ltp, ticks[2].close_prev) == (30.51, 30.0)
    assert (stream.account_id, stream.scope) == (9001, "SCOPE_VIEW")


async def test_the_first_connect_fetches_closed_minutes_and_the_previous_close() -> None:
    history: dict[str, History] = {}
    stream, _, _ = _stream([FakeServer(), FakeServer()], history)
    await _collect(stream)  # each server ends: the stream reconnects until none is left
    gold = history["XAUUSD"]
    assert [b.minute_ts for b in gold.bars] == [MINUTE - 120_000, MINUTE - 60_000]
    first = gold.bars[0]
    ohlc = (first.open, first.high, first.low, first.close)
    assert ohlc == (2600.001, 2600.003, 2600.0, 2600.002)
    assert gold.prev_close == 2599.9
    assert set(history) == {"XAUUSD", "XAGUSD"}


def test_trendbars_decode_from_a_low_and_deltas() -> None:
    (b,) = decode_trendbars([trendbar(MINUTE, 3_000_000, 1_000, 5_000, 2_500), {"low": "x"}])
    assert (b.minute_ts, b.open, b.high, b.low, b.close, b.volume) == (
        MINUTE,
        30.01,
        30.05,
        30.0,
        30.025,
        7,
    )


async def test_a_drop_reconnects_with_backoff_and_history_is_fetched_once() -> None:
    a = FakeServer([spot_event(GOLD_ID, bid=1, ask=3)], drop=True)
    b = FakeServer([spot_event(GOLD_ID, bid=1, ask=3)])
    stream, urls, sleeps = _stream([a, b], {})
    ticks = await _collect(stream, n=2)
    assert len(ticks) == 2
    assert len(urls) == 2
    assert sleeps == [1.0]
    assert stream.reconnects == 1
    assert not [m for m in b.sent if m["payloadType"] == ctrader.GET_TRENDBARS_REQ]
    assert a.closed


async def test_a_drop_is_logged_with_what_the_error_said(caplog: pytest.LogCaptureFixture) -> None:
    """Why the prices stopped is in the log and the drawer, not only the error's kind."""
    stream, _, _ = _stream([FakeServer(drop=True)])
    with caplog.at_level("WARNING", logger="tradedisha.ctrader"):
        assert await _collect(stream) == []
    assert "cTrader stream dropped: ConnectionError: dropped" in caplog.text
    assert stream.error == "connect failed: ConnectionError: no server"


async def test_a_reconnect_fetches_the_minutes_missed_since_the_last_tick() -> None:
    """Gold last ticked three minutes ago; silver never did, so it asks nothing."""
    gaps: dict[str, list[Bar]] = {}
    history: dict[str, History] = {}
    last = MINUTE - 180_000 + 5_000
    a = FakeServer([spot_event(GOLD_ID, bid=1, ask=3, timestamp=last)], drop=True)
    b = FakeServer([spot_event(GOLD_ID, bid=1, ask=3)])
    stream, _, _ = _stream([a, b], history, on_gap=gaps.__setitem__)
    await _collect(stream, n=2)

    asked = [m["payload"] for m in b.sent if m["payloadType"] == ctrader.GET_TRENDBARS_REQ]
    assert [(p["symbolId"], p["period"], p["fromTimestamp"]) for p in asked] == [
        (GOLD_ID, ctrader.M1, MINUTE - 180_000)
    ]
    assert [x.minute_ts for x in gaps["XAUUSD"]] == [MINUTE - 120_000, MINUTE - 60_000]
    assert set(gaps) == {"XAUUSD"}
    assert set(history) == {"XAUUSD", "XAGUSD"}  # the first connect: history, not a gap


async def test_a_reconnect_within_the_minute_asks_for_nothing() -> None:
    gaps: dict[str, list[Bar]] = {}
    a = FakeServer([spot_event(GOLD_ID, bid=1, ask=3, timestamp=MINUTE - 50_000)], drop=True)
    b = FakeServer([spot_event(GOLD_ID, bid=1, ask=3)])
    stream, _, _ = _stream([a, b], {}, on_gap=gaps.__setitem__)
    await _collect(stream, n=2)
    assert not [m for m in b.sent if m["payloadType"] == ctrader.GET_TRENDBARS_REQ]
    assert gaps == {}


async def test_a_failed_gap_fetch_still_subscribes() -> None:
    gaps: dict[str, list[Bar]] = {}
    last = MINUTE - 180_000
    a = FakeServer([spot_event(GOLD_ID, bid=1, ask=3, timestamp=last)], drop=True)
    b = FakeServer(
        [spot_event(GOLD_ID, bid=1, ask=3)],
        errors={ctrader.GET_TRENDBARS_REQ: {"errorCode": "INVALID_REQUEST"}},
    )
    stream, _, _ = _stream([a, b], {}, on_gap=gaps.__setitem__)
    ticks = await _collect(stream, n=2)
    assert len(ticks) == 2
    assert gaps == {}


@pytest.mark.parametrize(
    ("server", "error"),
    [
        (
            FakeServer(errors={2149: {"errorCode": "CH_ACCESS_TOKEN_INVALID"}}),
            "CH_ACCESS_TOKEN_INVALID",
        ),
        (FakeServer(accounts=[{"ctidTraderAccountId": 5, "isLive": True}]), "no demo account"),
        (
            FakeServer([ct_message(ctrader.TOKEN_INVALIDATED_EVENT, {"reason": "revoked"})]),
            "token invalidated: revoked",
        ),
        (
            FakeServer([ct_message(ctrader.ERROR_RES, {"errorCode": "OA_AUTH_TOKEN_EXPIRED"})]),
            "OA_AUTH_TOKEN_EXPIRED",
        ),
    ],
)
async def test_a_refused_token_or_account_stops_the_stream(server: FakeServer, error: str) -> None:
    stream, urls, _ = _stream([server])
    assert await _collect(stream) == []
    assert stream.rejected
    assert stream.error is not None
    assert error in stream.error
    assert len(urls) == 1  # no retry
    assert server.closed


async def test_an_account_without_the_symbols_is_refused() -> None:
    stream, _, _ = _stream([FakeServer()])
    stream._symbols = ["XPTUSD"]
    assert await _collect(stream) == []
    assert stream.rejected
    assert stream.missing == ["XPTUSD"]


async def test_a_heartbeat_goes_while_the_stream_is_open() -> None:
    class Slow(FakeServer):
        async def _iter(self) -> AsyncIterator[str]:
            await asyncio.sleep(0.05)
            yield spot_event(GOLD_ID, bid=1, ask=3)

    server = Slow()
    stream, _, _ = _stream([server], heartbeat_s=0.01)
    await _collect(stream, n=1)
    assert ctrader.HEARTBEAT in [m["payloadType"] for m in server.sent]


def test_a_spot_before_any_price_makes_no_tick() -> None:
    maker = SpotMaker({GOLD_ID: "XAUUSD"})
    assert maker.on_spot({"symbolId": GOLD_ID}, NOW) is None
    t = maker.on_spot({"symbolId": str(GOLD_ID), "bid": "260000000"}, NOW)
    assert t is not None
    assert (t.ltp, t.ask) == (2600.0, None)


# -- the guard: market data only ------------------------------------------------------


# every trading message type in OpenApiModelMessages.proto: orders, positions, deals, margin
TRADING = frozenset(
    {2106, 2108, 2109, 2110, 2111, 2124, 2133, 2139, 2143, 2162, 2169, 2175, 2179, 2181, 2183}
)


def test_nothing_sendable_trades_and_anything_else_is_refused() -> None:
    assert not SENDABLE & TRADING
    assert frozenset({51, 2100, 2102, 2114, 2127, 2137, 2149}) == SENDABLE
    for kind in TRADING:
        with pytest.raises(NotSendableError):
            _frame(kind, {}, "x")


def _hosts(module_path: Path) -> set[str]:
    tree = ast.parse(module_path.read_text())
    return {
        urlparse(n.value).hostname or ""
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and "://" in n.value
    }


def test_only_market_data_hosts_are_ever_addressed() -> None:
    path = Path(ctrader.__file__)
    assert _hosts(path) <= {""}  # every URL is built from the host constants
    assert {"demo.ctraderapi.com", "live.ctraderapi.com", "openapi.ctrader.com"} == DATA_HOSTS
    text = path.read_text()
    assert "SCOPE_TRADE" not in text
    assert "NEW_ORDER" not in text.upper().replace(" ", "_")


def test_credentials_never_print_their_secrets() -> None:
    assert "secret" not in repr(CREDS)
    assert "access-token" not in repr(CREDS)


# -- the token refresh ----------------------------------------------------------------


async def test_a_refresh_gives_the_new_pair() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(
            200,
            json={
                "accessToken": "new-a",
                "tokenType": "bearer",
                "expiresIn": 2_628_000,
                "refreshToken": "new-r",
                "errorCode": None,
                "description": None,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        pair = await refresh_tokens(client, "id", "sec", "old-r")
    assert (pair.access_token, pair.refresh_token, pair.expires_in_s) == (
        "new-a",
        "new-r",
        2_628_000,
    )
    (req,) = seen
    assert (req.method, req.url.host) == ("POST", "openapi.ctrader.com")
    assert req.url.path == "/apps/token"
    q = parse_qs(req.url.query.decode())
    assert q["grant_type"] == ["refresh_token"]
    assert q["refresh_token"] == ["old-r"]


async def test_a_refused_refresh_raises_with_the_reason_given() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"errorCode": "ACCESS_DENIED", "description": "bad refresh token"}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(TokenRefreshError, match="bad refresh token"):
            await refresh_tokens(client, "id", "sec", "old-r")
