"""Coinbase as a connection: the world's gold and silver futures, bound to the
`metal_futures` role beside the spot metals. Public prices, so there is no login.

The market asks for the contracts to read (`front_contracts`), then wants their keys; the
hub opens the stream on them. The first connect backfills a day of 1-minute candles over
REST, a reconnect the minutes it missed; both reach the market through the session's hooks.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping

from tradedisha.coinbase.feed.stream import CoinbaseStream, SocketFactory, open_socket
from tradedisha.coinbase.rest import CoinbaseRest
from tradedisha.core.connections.connector import AuthState, ConnectorContext, LoginKind
from tradedisha.core.connections.sources import FUTURES_PREFIX, FuturesContract, world_future_key
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle

log = logging.getLogger(__name__)

HISTORY_MINUTES = 1_440  # a whole day


class CoinbaseConnection:
    """The app's Coinbase: its public REST, and one stream at a time."""

    name = "coinbase"
    label = "Coinbase"

    def __init__(self, rest: CoinbaseRest, *, now_ms: Callable[[], int]) -> None:
        self.rest = rest
        self.now_ms = now_ms
        self.socket_factory: SocketFactory = open_socket  # tests fake the socket
        self.sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
        # set by the session before the stream opens (core:connections/sources.py:SpotHistory)
        self.on_history: Callable[[str, list[Candle], float | None], None] | None = None
        self.on_gap: Callable[[str, list[Candle]], None] | None = None

    @classmethod
    def open(cls, ctx: ConnectorContext) -> CoinbaseConnection:
        return cls(CoinbaseRest(transport=ctx.transport), now_ms=ctx.now_ms)

    def key_for(self, symbol: str) -> str:
        return world_future_key(symbol)

    async def front_contracts(self, codes: Mapping[str, str]) -> dict[str, FuturesContract]:
        return await self.rest.contracts(codes, self.now_ms())

    def auth_state(self) -> AuthState:
        return "not_required"

    def login_kind(self) -> LoginKind:
        return "token"  # nobody logs in

    def open_stream(self) -> CoinbaseFeed:
        return CoinbaseFeed(self)

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        return None

    async def close(self) -> None:
        await self.rest.close()


class CoinbaseFeed:
    """The hub's stream: the contracts whose keys are subscribed before it starts. A later
    change of contracts takes a restart (they are fixed for the day)."""

    name = "coinbase"

    def __init__(self, conn: CoinbaseConnection) -> None:
        self._conn = conn
        self._symbols: list[str] = []
        self._last_ms: dict[str, int] = {}  # each contract's last tick, for a reconnect
        self._stream: CoinbaseStream | None = None
        self._backfilled = False

    async def connect(self) -> None:
        return None  # the socket opens with the ticks, once the contracts are known

    async def subscribe(self, keys: list[str]) -> None:
        self._symbols = list(
            dict.fromkeys([*self._symbols, *(k.removeprefix(FUTURES_PREFIX) for k in keys)])
        )

    async def unsubscribe(self, keys: list[str]) -> None:
        gone = {k.removeprefix(FUTURES_PREFIX) for k in keys}
        self._symbols = [s for s in self._symbols if s not in gone]

    async def ticks(self) -> AsyncIterator[Tick]:
        self._stream = CoinbaseStream(
            self._symbols,
            before_subscribe=self._backfill,
            socket_factory=self._conn.socket_factory,
            sleep=self._conn.sleep,
        )
        async for tick in self._stream.ticks():
            self._last_ms[tick.key] = tick.ts
            yield tick

    async def _backfill(self) -> None:
        """The first connect's day of minutes, or the whole minutes missed since a
        contract's last tick. Fails soft: the prices go on without them."""
        first, self._backfilled = not self._backfilled, True
        now = self._conn.now_ms()
        minute = now - now % MINUTE_MS
        for symbol in self._symbols:
            key = world_future_key(symbol)
            last = self._last_ms.get(key)
            start = minute - HISTORY_MINUTES * MINUTE_MS
            if not first:
                if last is None or last >= minute:
                    continue  # nothing to join on to, or no whole minute missed
                start = max(start, last - last % MINUTE_MS)
            try:
                candles = await self._conn.rest.minutes(symbol, key, start, minute)
            except Exception as exc:
                log.warning("Coinbase candles for %s failed: %s", symbol, type(exc).__name__)
                continue
            if first and self._conn.on_history is not None:
                self._conn.on_history(key, candles, None)
            elif not first and candles and self._conn.on_gap is not None:
                self._conn.on_gap(key, candles)

    async def close(self) -> None:
        if self._stream is not None:
            await self._stream.close()

    def health(self) -> FeedHealth:
        s = self._stream
        return FeedHealth(
            "connected" if s is not None and s.connected else "disconnected",
            max(self._last_ms.values(), default=None),
            s.reconnects if s is not None else 0,
            len(self._symbols),
            self.name,
        )
