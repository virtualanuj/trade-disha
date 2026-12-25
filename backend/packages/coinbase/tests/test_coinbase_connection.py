"""Coinbase as a connection: no login, a stream on the wanted contracts, its first
backfill and a reconnect's missed minutes."""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

import tradedisha.coinbase
from tradedisha.coinbase.connection import CoinbaseConnection
from tradedisha.coinbase.connector import CONNECTOR
from tradedisha.core.config import CoreSettings
from tradedisha.core.connections.connector import Connection, ConnectorContext, installed_connectors
from tradedisha.core.connections.sources import FuturesSource, SpotHistory
from tradedisha.core.events import EventBus
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.testsupport.coinbase import MINUTE, NOW, FakeSocket, Rest, candle, ticker

GOLD = "CB|GOL-27JAN27"


def _open(server: Rest, now: list[int] | None = None) -> CoinbaseConnection:
    clock = now or [NOW]
    ctx = ConnectorContext(
        settings=CoreSettings(_env_file=None),
        conn=sqlite3.connect(":memory:"),
        events=EventBus(),
        now_ms=lambda: clock[0],
        transport=server.transport,
    )
    conn = CONNECTOR.open(ctx)
    assert isinstance(conn, CoinbaseConnection)
    return conn


def test_it_is_installed_and_needs_no_login() -> None:
    conn = _open(Rest())
    assert installed_connectors()["coinbase"] is CONNECTOR
    typed: Connection = conn
    assert (typed.name, typed.label, typed.auth_state()) == ("coinbase", "Coinbase", "not_required")
    assert typed.housekeeping(NOW) is None
    assert isinstance(conn, SpotHistory)
    assert isinstance(conn, FuturesSource)
    assert conn.key_for("GOL-27JAN27") == GOLD


async def test_it_finds_the_contracts() -> None:
    conn = _open(Rest())
    got = await conn.front_contracts({"gold": "GOL", "silver": "SLR"})
    assert got["silver"].symbol == "SLR-24FEB27"
    await conn.close()


async def test_the_first_connect_backfills_and_a_reconnect_fills_what_it_missed() -> None:
    server = Rest(candles=[candle(MINUTE - i * MINUTE_MS, 3600 + i) for i in range(1, 6)])
    now = [NOW]
    conn = _open(server, now)
    history: list[tuple[str, list[Candle], float | None]] = []
    gaps: list[tuple[str, list[Candle]]] = []
    conn.on_history = lambda k, c, p: history.append((k, c, p))
    conn.on_gap = lambda k, c: gaps.append((k, c))
    sockets = [FakeSocket([ticker("GOL-27JAN27", "3604", "3605")]), FakeSocket()]
    waits: list[float] = []

    async def factory(_: str) -> FakeSocket:
        if not sockets:
            await feed.close()
            raise ConnectionError
        return sockets.pop(0)

    async def sleep(s: float) -> None:
        """While it is down four minutes go by, with a trade in the third."""
        if not waits:
            now[0] += 4 * MINUTE_MS
            server.candles.append(candle(MINUTE + 2 * MINUTE_MS, 3610))
        waits.append(s)

    conn.socket_factory, conn.sleep = factory, sleep
    feed = conn.open_stream()
    await feed.connect()
    await feed.subscribe([GOLD])
    assert feed.health().subscribed == 1
    assert [t.ltp async for t in feed.ticks()] == [3604.5]

    ((key, bars, prev),) = history
    assert (key, prev) == (GOLD, None)
    assert [c.close for c in bars] == [3605, 3604, 3603, 3602, 3601]
    ((key, missed),) = gaps
    assert key == GOLD
    # from the minute of the last tick up to, not with, the one in progress
    assert [(c.minute_ts, c.close) for c in missed] == [
        (MINUTE, 3601),
        (MINUTE + MINUTE_MS, 3601),
        (MINUTE + 2 * MINUTE_MS, 3610),
        (MINUTE + 3 * MINUTE_MS, 3610),
    ]
    await conn.close()


async def test_failed_backfill_does_not_stop_the_prices() -> None:
    server = Rest()
    server.failing = True
    conn = _open(server)
    conn.on_history = lambda *_: None

    async def factory(_: str) -> FakeSocket:
        if factory_calls:
            await feed.close()
        factory_calls.append(1)
        return FakeSocket([ticker("GOL-27JAN27", "3604", "3605")])

    async def sleep(_: float) -> None:
        return None

    factory_calls: list[int] = []
    conn.socket_factory, conn.sleep = factory, sleep
    feed = conn.open_stream()
    await feed.subscribe([GOLD])
    assert 3604.5 in [t.ltp async for t in feed.ticks()]
    await conn.close()


def test_every_address_is_public_market_data() -> None:
    """The private socket (`-user`) and the account paths are never named."""
    assert tradedisha.coinbase.__file__ is not None
    texts = [
        n.value
        for f in Path(tradedisha.coinbase.__file__).parent.rglob("*.py")
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]
    urls = {t for t in texts if t.startswith(("http://", "https://", "ws://", "wss://"))}
    assert urls == {"https://api.coinbase.com", "wss://advanced-trade-ws.coinbase.com"}
    # "/" and "/candles" join the product list's own path
    paths = {t for t in texts if t.startswith("/")}
    assert paths == {"/api/v3/brokerage/market/products", "/", "/candles"}
