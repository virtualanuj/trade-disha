"""Coinbase's public market-data socket: the best bid and ask of a few futures.

**Market data only.** The client sends one kind of message, a subscription to one of the
two public `CHANNELS`, with no key or signature; `subscribe_message` refuses any other
channel, and the private socket is never named (tests check both). There is no order path.

The price is the middle of the best bid and ask, as for the spot metals: these contracts'
last trade can be a minute old while the quotes move several times a second. `heartbeats`
come every second, so a socket silent for `SILENCE_S` is dead. A drop reconnects with
backoff until the stream is closed.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Iterator, Sequence
from typing import Protocol

from websockets.asyncio.client import connect as _ws_connect

from tradedisha.coinbase.rest import VENUE_SUFFIX, number, product_id, utc_ms
from tradedisha.core.connections.sources import world_future_key
from tradedisha.core.feed.provider import Tick

log = logging.getLogger(__name__)

SOCKET_URL = "wss://advanced-trade-ws.coinbase.com"  # the public one
CHANNELS = frozenset({"ticker", "heartbeats"})  # all the client may subscribe to
BACKOFF_START_S = 1.0
BACKOFF_CAP_S = 60.0
SILENCE_S = 15.0
MAX_SPREAD = 0.005  # a wider quote (0.5 %) says little: the last trade is taken instead


class Socket(Protocol):
    """The slice of a websocket connection the client uses."""

    async def send(self, message: str) -> None: ...
    async def recv(self) -> str | bytes: ...
    async def close(self) -> None: ...


SocketFactory = Callable[[str], Awaitable[Socket]]


async def open_socket(url: str) -> Socket:
    return await _ws_connect(url)


class NotSendableError(Exception):
    """A channel outside `CHANNELS`: the client never asks for it."""


class _RefusedError(Exception):
    """Coinbase answered with an error message."""


def subscribe_message(channel: str, symbols: Sequence[str]) -> str:
    if channel not in CHANNELS:
        raise NotSendableError(channel)
    ids = [product_id(s) for s in symbols]
    return json.dumps({"type": "subscribe", "channel": channel, "product_ids": ids})


def _price(bid: float | None, ask: float | None, last: float | None) -> float | None:
    """The middle of a sound quote, else the last trade."""
    if bid is not None and ask is not None and 0 <= ask - bid <= bid * MAX_SPREAD:
        return round((bid + ask) / 2, 5)
    return last


def _dicts(v: object) -> list[dict[str, object]]:
    return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []


def ticks_of(raw: str | bytes, symbols: Collection[str]) -> Iterator[Tick]:
    """The ticks of one message for the contracts asked for. An error raises."""
    try:
        msg = json.loads(raw)
    except ValueError:
        return
    if not isinstance(msg, dict):
        return
    if msg.get("type") == "error":
        raise _RefusedError(str(msg.get("message") or "no reason given"))
    ts = utc_ms(msg.get("timestamp"))
    if msg.get("channel") != "ticker" or ts is None:
        return
    for event in _dicts(msg.get("events")):
        for row in _dicts(event.get("tickers")):
            symbol = str(row.get("product_id") or "").removesuffix(VENUE_SUFFIX)
            bid, ask = number(row.get("best_bid")), number(row.get("best_ask"))
            ltp = _price(bid, ask, number(row.get("price")))
            if symbol in symbols and ltp is not None:
                yield Tick(world_future_key(symbol), ts, ltp, bid=bid, ask=ask)


class CoinbaseStream:
    """The live quotes of a few contracts, as ticks; reconnects until closed."""

    def __init__(
        self,
        symbols: Sequence[str],
        *,
        before_subscribe: Callable[[], Awaitable[None]],
        socket_factory: SocketFactory = open_socket,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        silence_s: float = SILENCE_S,
    ) -> None:
        """`before_subscribe` is awaited on each new socket: the backfill."""
        self._symbols = list(symbols)
        self._before_subscribe = before_subscribe
        self._socket_factory = socket_factory
        self._sleep = sleep
        self._silence_s = silence_s
        self._ws: Socket | None = None
        self._closed = False
        self.connected = False
        self.reconnects = 0

    async def close(self) -> None:
        self._closed = True
        if self._ws is not None:
            await _close_quietly(self._ws)

    async def ticks(self) -> AsyncIterator[Tick]:
        """Ticks across reconnects until `close()`. The wait doubles from 1 s to 60 s
        between attempts and starts again after a tick."""
        delay = BACKOFF_START_S
        while True:
            try:
                async for tick in self._connection():
                    delay = BACKOFF_START_S
                    yield tick
            except Exception as exc:
                if not self._closed:
                    detail = f": {exc}" if isinstance(exc, _RefusedError) else ""
                    log.warning("Coinbase stream dropped: %s%s", type(exc).__name__, detail)
            if self._closed:
                return
            await self._sleep(delay)
            delay = min(delay * 2, BACKOFF_CAP_S)
            self.reconnects += 1

    async def _connection(self) -> AsyncIterator[Tick]:
        """One socket's ticks, until it drops, errs or falls silent (each raises)."""
        ws = self._ws = await self._socket_factory(SOCKET_URL)
        try:
            await self._before_subscribe()
            for channel in ("ticker", "heartbeats"):
                await ws.send(subscribe_message(channel, self._symbols))
            self.connected = True
            while not self._closed:
                async with asyncio.timeout(self._silence_s):
                    raw = await ws.recv()
                for tick in ticks_of(raw, self._symbols):
                    yield tick
        finally:
            self.connected = False
            self._ws = None
            await _close_quietly(ws)


async def _close_quietly(ws: Socket) -> None:
    try:
        await ws.close()
    except Exception as exc:
        log.debug("closing the Coinbase socket: %s", type(exc).__name__)
