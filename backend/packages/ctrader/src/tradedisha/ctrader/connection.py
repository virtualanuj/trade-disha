"""cTrader as a connection: the spot gold and silver stream and its
credentials behind core's protocols, bound to the `spot_metals` role.

The hub opens it when bullion wants spot keys and credentials exist. A refused token is
refreshed once and the stream opened again; the hourly upkeep refreshes a token with under
three days left. Prices only: the stream can send only `SENDABLE` messages, none of them
a trading one.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import AuthState, ConnectorContext, LoginKind
from tradedisha.core.connections.sources import SPOT_PREFIX, spot_key
from tradedisha.core.events import CtraderChanged, EventBus
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.market.candles import Candle
from tradedisha.ctrader.auth import CtraderCredentials
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.ctrader.feed.stream import (
    Bar,
    CtraderStream,
    History,
    Host,
    SocketFactory,
    open_socket,
)

log = logging.getLogger(__name__)

TOKEN_CHECK_MS = 3_600_000  # how often the token's age is checked


def spot_candles(symbol: str, bars: list[Bar]) -> list[Candle]:
    """cTrader's bars as core's 1-minute candles, keyed by the spot key."""
    key = spot_key(symbol)
    return [Candle(key, b.minute_ts, b.open, b.high, b.low, b.close, b.volume) for b in bars]


class CtraderConnection:
    """The app's cTrader: its credentials, and one spot stream at a time."""

    name = "ctrader"

    def __init__(
        self,
        creds: CtraderCredentials,
        events: EventBus,
        *,
        host: Host,
        now_ms: Callable[[], int],
    ) -> None:
        self.creds = creds
        self.host = host
        self._events = events
        self._now_ms = now_ms
        self.socket_factory: SocketFactory = open_socket  # tests fake the socket
        # set by the session before the stream opens (core:connections/sources.py:SpotHistory)
        self.on_history: Callable[[str, list[Candle], float | None], None] | None = None
        self.on_gap: Callable[[str, list[Candle]], None] | None = None
        self._checked_ms = 0
        self.feed: CtraderFeed | None = None  # the stream open now, if any
        self._refused = False  # cTrader refused the last stream, and nothing took its place

    @classmethod
    def open(cls, ctx: ConnectorContext) -> CtraderConnection:
        settings = settings_as(ctx.settings, CtraderSettings)
        creds = CtraderCredentials(
            settings, ctx.conn, ctx.events, now_ms=ctx.now_ms, transport=ctx.transport
        )
        return cls(creds, ctx.events, host=settings.ctrader_host, now_ms=ctx.now_ms)

    @property
    def label(self) -> str:
        return f"cTrader ({self.host})"

    def key_for(self, symbol: str) -> str:
        return spot_key(symbol)

    @property
    def stream(self) -> CtraderStream | None:
        """The socket in use now, for the cTrader drawer."""
        return self.feed.current if self.feed is not None else None

    # -- the connection --------------------------------------------------------------

    def auth_state(self) -> AuthState:
        """The credentials' state; `refused` while cTrader does not take ones still in date."""
        state = self.creds.state()
        return "refused" if state == "valid" and self._refused else state

    def login_kind(self) -> LoginKind:
        return "token"

    def open_stream(self) -> CtraderFeed | None:
        """None without a usable token: the hub opens nothing."""
        self._refused = False
        if self.creds.stream_credentials() is None:
            self.feed = None
            return None
        self.feed = CtraderFeed(self)
        return self.feed

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        """Hourly: refresh the token when under three days are left; the hub then opens the
        stream again on the new one."""
        if now_ms - self._checked_ms < TOKEN_CHECK_MS:
            return None
        self._checked_ms = now_ms
        if not self.creds.due():
            return None
        return self.creds.ensure_fresh()

    async def close(self) -> None:
        return None

    # -- the stream's backfill, onto the session's hooks ---------------------------------

    def history_hook(self, symbol: str, h: History) -> None:
        if self.on_history is not None:
            self.on_history(spot_key(symbol), spot_candles(symbol, h.bars), h.prev_close)

    def gap_hook(self, symbol: str, bars: list[Bar]) -> None:
        if self.on_gap is not None:
            self.on_gap(spot_key(symbol), spot_candles(symbol, bars))

    async def refused(self, token: str | None) -> bool:
        """cTrader refused the stream. When it was the access token (`token`; None for the
        application, the account or the symbols, which a new token leaves as they are) try one
        refresh: True when another token is in place. Else the refusal stands, and the pages
        are told."""
        if token is not None and await self._renewed(token):
            return True
        self._refused = True
        await self._events.publish(CtraderChanged(self.auth_state()))
        return False

    async def _renewed(self, token: str) -> bool:
        try:
            return await self.creds.renew(token)
        except Exception as exc:
            log.warning("cTrader token not refreshed after a refusal: %s", exc)
            return False


class CtraderFeed:
    """The hub's stream for cTrader: the symbols of the keys subscribed before it starts,
    and a new socket after a refused token is refreshed. A later change of keys takes a
    restart (it never happens: the spot symbols are fixed for the day)."""

    name = "ctrader"

    def __init__(self, conn: CtraderConnection) -> None:
        self._conn = conn
        self._symbols: list[str] = []
        self._closed = False
        self._renewed = False  # a refused token is replaced once; the next refusal stands
        self.current: CtraderStream | None = None

    async def connect(self) -> None:
        return None  # the socket opens with the ticks, once the symbols are known

    async def subscribe(self, keys: list[str]) -> None:
        for k in keys:
            symbol = k.removeprefix(SPOT_PREFIX)
            if symbol not in self._symbols:
                self._symbols.append(symbol)

    async def unsubscribe(self, keys: list[str]) -> None:
        gone = {k.removeprefix(SPOT_PREFIX) for k in keys}
        self._symbols = [s for s in self._symbols if s not in gone]

    def _new_stream(self) -> CtraderStream | None:
        """A stream on the saved credentials, not yet connected; None without any."""
        c = self._conn
        creds = c.creds.stream_credentials()
        if creds is None:
            return None
        stream = CtraderStream(
            creds,
            self._symbols,
            host=c.host,
            on_history=c.history_hook,
            socket_factory=c.socket_factory,
        )
        stream.on_gap = c.gap_hook
        return stream

    async def ticks(self) -> AsyncIterator[Tick]:
        while not self._closed:
            stream = self._new_stream()
            if stream is None:
                return
            self.current = stream
            async for tick in stream.ticks():
                yield tick
            if self._closed or not stream.rejected:
                return
            renew = stream.token_refused and not self._renewed
            self._renewed = self._renewed or renew
            if not await self._conn.refused(stream.token if renew else None):
                return

    async def close(self) -> None:
        self._closed = True
        if self._conn.feed is self:
            self._conn.feed = None  # the drawer shows no stream from now
        if self.current is not None:
            await self.current.close()

    def health(self) -> FeedHealth:
        s = self.current
        return FeedHealth(
            "connected" if s is not None and s.connected else "disconnected",
            None,
            s.reconnects if s is not None else 0,
            len(self._symbols),
            self.name,
        )
