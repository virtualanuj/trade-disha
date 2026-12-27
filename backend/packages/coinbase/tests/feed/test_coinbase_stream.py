"""Coinbase's public ticker socket: quotes as ticks, reconnects, and the only
messages the client may send."""

from __future__ import annotations

import asyncio
import json

import pytest

from tradedisha.coinbase.feed.stream import (
    CHANNELS,
    SOCKET_URL,
    CoinbaseStream,
    NotSendableError,
    subscribe_message,
    ticks_of,
)
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.coinbase import HEARTBEAT, FakeSocket, ticker

GOLD = "GOL-27JAN27"
SYMBOLS = frozenset({GOLD})
AT = 1_798_007_431_727  # 2026-12-23T06:30:31.727Z


def test_a_tick_is_the_middle_of_the_best_bid_and_ask() -> None:
    (tick,) = ticks_of(ticker(GOLD, "3604.9", "3605.4", last="3601"), SYMBOLS)
    assert (tick.key, tick.ts, tick.ltp) == ("CB|GOL-27JAN27", AT, 3605.15)
    assert (tick.bid, tick.ask, tick.volume) == (3604.9, 3605.4, None)


@pytest.mark.parametrize(
    ("bid", "ask"),
    [("", "3605.4"), ("0", "0"), ("3605.4", "3604.9"), ("3000", "4200")],
    ids=["one-sided", "empty", "crossed", "wide"],
)
def test_without_a_sound_quote_the_last_trade_is_the_price(bid: str, ask: str) -> None:
    (tick,) = ticks_of(ticker(GOLD, bid, ask, last="3601"), SYMBOLS)
    assert tick.ltp == 3601


@pytest.mark.parametrize(
    "raw",
    [
        HEARTBEAT,
        ticker("BIT-29JAN27", "1", "1.001"),  # not asked for
        ticker(GOLD, "", "", last=""),
        ticker(GOLD, "3604.9", "3605.4").replace("2026-12-23T", "when "),
        '{"channel": "ticker", "events": [{"tickers": null}, 7]}',
        "[]",
        "not json",
    ],
)
def test_anything_else_makes_no_tick(raw: str) -> None:
    assert list(ticks_of(raw, SYMBOLS)) == []


def test_only_a_subscription_to_the_public_prices_can_be_sent() -> None:
    """There is no order path: the two public channels, on the public host, nothing else."""
    assert {"ticker", "heartbeats"} == CHANNELS
    assert json.loads(subscribe_message("ticker", [GOLD])) == {
        "type": "subscribe",
        "channel": "ticker",
        "product_ids": ["GOL-27JAN27-CDE"],
    }
    for channel in ("user", "futures_balance_summary", "level2"):
        with pytest.raises(NotSendableError):
            subscribe_message(channel, [GOLD])


class Harness:
    """A stream over fake sockets; once they run out, it is closed."""

    def __init__(self, sockets: list[FakeSocket], **kw: float) -> None:
        self.urls: list[str] = []
        self.sleeps: list[float] = []
        self.opens = 0
        self._sockets = sockets

        async def factory(url: str) -> FakeSocket:
            self.urls.append(url)
            if not self._sockets:
                await self.stream.close()
                raise ConnectionError("nothing left")
            return self._sockets.pop(0)

        async def sleep(s: float) -> None:
            self.sleeps.append(s)

        async def before() -> None:
            self.opens += 1

        self.stream = CoinbaseStream(
            [GOLD], before_subscribe=before, socket_factory=factory, sleep=sleep, **kw
        )

    async def run(self) -> list[Tick]:
        async with asyncio.timeout(5):
            return [t async for t in self.stream.ticks()]


async def test_it_subscribes_and_plays_the_ticks() -> None:
    sock = FakeSocket([HEARTBEAT, ticker(GOLD, "10", "10.02"), ticker(GOLD, "10.02", "10.04")])
    h = Harness([sock])
    assert [t.ltp for t in await h.run()] == [10.01, 10.03]
    assert h.urls[0] == SOCKET_URL == "wss://advanced-trade-ws.coinbase.com"
    assert [m["channel"] for m in sock.sent] == ["ticker", "heartbeats"]
    assert sock.closed


async def test_a_drop_reconnects_with_a_growing_wait_that_a_tick_resets() -> None:
    good = FakeSocket([ticker(GOLD, "10", "10.02")])
    h = Harness([FakeSocket(), FakeSocket(), good, FakeSocket()])
    await h.run()
    assert h.sleeps == [1.0, 2.0, 1.0, 2.0]
    assert h.opens == 4  # the missed minutes are looked for at every connect
    assert h.stream.reconnects == 4


async def test_a_silent_socket_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """Heartbeats come every second, so a socket that says nothing has died."""
    dead = FakeSocket(hold=True)
    h = Harness([dead, FakeSocket([ticker(GOLD, "10", "10.02")])], silence_s=0.01)
    assert len(await h.run()) == 1
    assert dead.closed


async def test_an_error_message_ends_the_connection() -> None:
    said = json.dumps({"type": "error", "message": "rate limit"})
    h = Harness([FakeSocket([said, ticker(GOLD, "10", "10.02")])])
    assert await h.run() == []


async def test_connected_while_the_socket_is_open() -> None:
    h = Harness([FakeSocket([ticker(GOLD, "10", "10.02")])])
    seen = [h.stream.connected async for _ in h.stream.ticks()]
    assert (seen, h.stream.connected) == ([True], False)


async def test_the_wait_between_sockets_doubles_up_to_a_minute() -> None:
    h = Harness([FakeSocket([]) for _ in range(8)])
    assert await h.run() == []
    assert h.sleeps == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]
