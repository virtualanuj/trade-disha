"""Alpaca market data: US trades and quotes from the free IEX feed (E30, spec §6.8).

**Market data only.** Alpaca is also a broker, but this module talks to its market-data
hosts alone (`DATA_HOSTS`), never the trading API: TradeDisha has no order path, and a test
checks every address used here. The free plan streams IEX, one exchange carrying a few % of
US volume, so its prices track the market and its volumes are partial: only prices are used.

The stream sends JSON arrays of messages. After `connected` the client authenticates with
the key and secret, then subscribes to trades and quotes. Each trade becomes a `Tick` keyed
`US|<symbol>`, and so does each quote, once a trade has set the last price, that moves the
bid or the ask. A quote that moves only the sizes (about three in four on IEX) is folded into
the symbol's state for its next tick but not sent on, except as a heartbeat once
`QUOTE_HEARTBEAT_MS` has passed since that symbol's last tick: no signal reads a US bid, ask
or size, but a quiet symbol must still count as live (enhancement 44). A drop reconnects
with backoff; a rejected key stops the stream (logged), since retrying cannot fix it.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from websockets.asyncio.client import connect as _ws_connect

from tradedisha.feed.provider import Tick

log = logging.getLogger(__name__)

STREAM_HOST = "stream.data.alpaca.markets"
REST_HOST = "data.alpaca.markets"
DATA_HOSTS = frozenset({STREAM_HOST, REST_HOST})  # never the trading API (no order path)
BACKOFF_START_S = 1.0
BACKOFF_CAP_S = 60.0
MINUTE_MS = 60_000
# a quote that moves only the sizes still ticks after this long without a tick, so a thin
# symbol stays fresh for the votes (`macro.max_age_seconds`, at least 30 s) and the page
QUOTE_HEARTBEAT_MS = 10_000
KEY_PREFIX = "US|"  # a US symbol's tick key: a side market (spec §6.8)


def us_key(symbol: str) -> str:
    return f"{KEY_PREFIX}{symbol}"


def stream_url(feed: str) -> str:
    return f"wss://{STREAM_HOST}/v2/{feed}"


SNAPSHOTS_URL = f"https://{REST_HOST}/v2/stocks/snapshots"
BARS_URL = f"https://{REST_HOST}/v2/stocks/bars"


class AlpacaSocket(Protocol):
    """The slice of a websocket connection the client uses."""

    async def send(self, message: str) -> None: ...
    async def recv(self) -> str | bytes: ...
    async def close(self) -> None: ...
    def __aiter__(self) -> AsyncIterator[str | bytes]: ...


SocketFactory = Callable[[str], Awaitable[AlpacaSocket]]


async def _open_socket(url: str) -> AlpacaSocket:
    return await _ws_connect(url)


class AuthRejectedError(Exception):
    """Alpaca refused the key: retrying cannot help."""


@dataclass(frozen=True)
class Credentials:
    key_id: str
    secret: str

    def headers(self) -> dict[str, str]:
        return {"APCA-API-KEY-ID": self.key_id, "APCA-API-SECRET-KEY": self.secret}


def parse_ts(text: str) -> int:
    """RFC 3339 with up to nanoseconds ("2026-12-09T15:00:00.123456789Z") -> epoch ms."""
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    head, sep, rest = text.partition(".")
    if sep:
        n = len(rest) - len(rest.lstrip("0123456789"))
        digits, zone = rest[:n], rest[n:]
        text = f"{head}.{digits[:6].ljust(6, '0')}{zone}"
    return int(datetime.fromisoformat(text).timestamp() * 1000)


def _messages(raw: str | bytes) -> list[dict[str, Any]]:
    data = json.loads(raw)
    items = data if isinstance(data, list) else [data]
    return [m for m in items if isinstance(m, dict)]


def _price(v: object) -> float | None:
    return float(v) if isinstance(v, int | float) and v > 0 else None


class TickMaker:
    """Turns stream messages into ticks, carrying each symbol's last trade and quote.

    `_last` is the symbol's newest state, including quotes held back; `_sent_at` the time of
    the last tick made from it, for the heartbeat.
    """

    def __init__(self) -> None:
        self._last: dict[str, Tick] = {}
        self._sent_at: dict[str, int] = {}

    def on_message(self, m: Mapping[str, Any]) -> Tick | None:
        """The tick a trade or quote message makes, or None: another message type, a quote
        before the symbol's first trade, or a sizes-only quote inside the heartbeat (E44).
        """
        kind, symbol = m.get("T"), m.get("S")
        if not isinstance(symbol, str) or kind not in ("t", "q"):
            return None
        try:
            ts = parse_ts(str(m["t"]))
        except (KeyError, ValueError):
            return None
        prev = self._last.get(symbol)
        if kind == "t":
            price, size = m.get("p"), m.get("s")
            if not isinstance(price, int | float) or price <= 0:
                return None
            base = prev or Tick(us_key(symbol), ts, float(price))
            tick = replace(
                base, ts=ts, ltp=float(price), ltq=int(size) if isinstance(size, int) else None
            )
            send = True
        else:
            if prev is None:
                return None  # no trade yet: a quote alone sets no last price
            bid, ask = _price(m.get("bp")), _price(m.get("ap"))
            # a quote stamped before the last trade does not move the symbol back in time
            tick = replace(
                prev,
                ts=max(ts, prev.ts),
                bid=bid,
                ask=ask,
                bid_qty=m.get("bs") if isinstance(m.get("bs"), int) else None,
                ask_qty=m.get("as") if isinstance(m.get("as"), int) else None,
                ltq=None,
            )
            moved = (bid, ask) != (prev.bid, prev.ask)
            send = moved or ts - self._sent_at.get(symbol, 0) >= QUOTE_HEARTBEAT_MS
        self._last[symbol] = tick
        if not send:
            return None  # sizes only: kept for the next tick (enhancement 44)
        self._sent_at[symbol] = tick.ts
        return tick


class AlpacaStream:
    """The live IEX stream for a few symbols, as ticks; reconnects until closed."""

    name = "alpaca"

    def __init__(
        self,
        creds: Credentials,
        symbols: Iterable[str],
        *,
        feed: str = "iex",
        socket_factory: SocketFactory = _open_socket,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """`socket_factory` and `sleep` are seams for tests; `rejected` is set once Alpaca
        refuses the key, and `reconnects` counts the retries after the first connect.
        """
        self._creds = creds
        self._symbols = sorted(set(symbols))
        self._url = stream_url(feed)
        self._socket_factory = socket_factory
        self._sleep = sleep
        self._ws: AlpacaSocket | None = None
        self._closed = False
        self.connected = False
        self.rejected = False
        self.reconnects = 0

    async def close(self) -> None:
        self._closed = True
        ws, self._ws = self._ws, None
        if ws is not None:
            await _close_quietly(ws)

    async def ticks(self) -> AsyncIterator[Tick]:
        """Ticks across reconnects until `close()` or a rejected key ends the stream.

        The backoff doubles from 1 s to 60 s between attempts and resets on each tick.
        """
        delay = BACKOFF_START_S
        first = True
        while not self._closed:
            if not first:
                await self._sleep(delay)
                delay = min(delay * 2, BACKOFF_CAP_S)
                self.reconnects += 1
            first = False
            try:
                ws = await self._open()
            except AuthRejectedError as exc:
                self.rejected = True
                log.warning("Alpaca refused the key (%s): US prices are off", exc)
                return
            except Exception as exc:
                log.warning("Alpaca connect failed: %s", type(exc).__name__)
                continue
            # fresh state per connection: quotes wait for the symbol's next trade
            maker = TickMaker()
            try:
                async for raw in ws:
                    for m in _messages(raw):
                        if m.get("T") == "error":
                            log.warning("Alpaca stream error %s: %s", m.get("code"), m.get("msg"))
                            continue
                        tick = maker.on_message(m)
                        if tick is not None:
                            delay = BACKOFF_START_S
                            yield tick
            except Exception as exc:
                if not self._closed:
                    log.warning("Alpaca stream dropped: %s", type(exc).__name__)
            self.connected = False
            if self._ws is ws:
                self._ws = None

    async def _open(self) -> AlpacaSocket:
        """A socket past Alpaca's handshake (connected, auth, subscribe); closed on any failure."""
        ws = await self._socket_factory(self._url)
        try:
            await self._expect(ws, "connected")
            await ws.send(
                json.dumps(
                    {"action": "auth", "key": self._creds.key_id, "secret": self._creds.secret}
                )
            )
            await self._expect(ws, "authenticated")
            await ws.send(
                json.dumps(
                    {"action": "subscribe", "trades": self._symbols, "quotes": self._symbols}
                )
            )
        except BaseException:
            await _close_quietly(ws)
            raise
        self._ws = ws
        self.connected = True
        return ws

    @staticmethod
    async def _expect(ws: AlpacaSocket, msg: str) -> None:
        """Read one frame and require Alpaca's `success` reply `msg` in it.

        Codes 401 to 404, Alpaca's auth failures, raise AuthRejectedError (no retry); any other
        error is a RuntimeError, which the stream retries.
        """
        for m in _messages(await ws.recv()):
            if m.get("T") == "success" and m.get("msg") == msg:
                return
            if m.get("T") == "error":
                code = m.get("code")
                text = f"{code}: {m.get('msg')}"
                if code in (401, 402, 403, 404):  # not authenticated / auth failed / ...
                    raise AuthRejectedError(text)
                raise RuntimeError(text)
        raise RuntimeError(f"Alpaca did not say {msg!r}")


async def _close_quietly(ws: AlpacaSocket) -> None:
    try:
        await ws.close()
    except Exception as exc:
        log.debug("closing the Alpaca socket: %s", type(exc).__name__)


# -- REST: the previous close and today's bars --------------------------------------


@dataclass(frozen=True)
class Snapshot:
    symbol: str
    ltp: float | None
    ts: int | None
    prev_close: float | None


async def fetch_snapshots(
    client: httpx.AsyncClient, creds: Credentials, symbols: Iterable[str], feed: str = "iex"
) -> dict[str, Snapshot]:
    """Each symbol's last trade and previous daily close."""
    resp = await client.get(
        SNAPSHOTS_URL,
        params={"symbols": ",".join(sorted(set(symbols))), "feed": feed},
        headers=creds.headers(),
    )
    resp.raise_for_status()
    body = resp.json()
    out: dict[str, Snapshot] = {}
    if not isinstance(body, dict):
        return out
    for symbol, snap in body.items():
        if not isinstance(snap, dict):
            continue
        trade = snap.get("latestTrade") or {}
        prev = snap.get("prevDailyBar") or {}
        price = trade.get("p")
        out[symbol] = Snapshot(
            symbol,
            float(price) if isinstance(price, int | float) else None,
            parse_ts(trade["t"]) if isinstance(trade.get("t"), str) else None,
            float(prev["c"]) if isinstance(prev.get("c"), int | float) else None,
        )
    return out


@dataclass(frozen=True)
class Bar:
    """One closed 1-minute bar; `minute_ts` is the start of its minute, epoch ms."""

    minute_ts: int
    open: float
    high: float
    low: float
    close: float
    volume: int


async def fetch_minute_bars(
    client: httpx.AsyncClient,
    creds: Credentials,
    symbols: Iterable[str],
    *,
    start_ms: int,
    before_ms: int,
    feed: str = "iex",
) -> dict[str, list[Bar]]:
    """Closed 1-minute bars from `start_ms` to before `before_ms`, per symbol."""
    out: dict[str, list[Bar]] = {}
    params: dict[str, str] = {
        "symbols": ",".join(sorted(set(symbols))),
        "timeframe": "1Min",
        "start": datetime.fromtimestamp(start_ms / 1000, UTC).isoformat().replace("+00:00", "Z"),
        "feed": feed,
        "limit": "10000",
    }
    for _ in range(20):  # pages; a day of three symbols is one or two
        resp = await client.get(BARS_URL, params=params, headers=creds.headers())
        resp.raise_for_status()
        body = resp.json()
        bars = body.get("bars") if isinstance(body, dict) else None
        for symbol, rows in (bars or {}).items():
            for r in rows or []:
                try:
                    minute = parse_ts(str(r["t"]))
                    c = Bar(
                        minute - minute % MINUTE_MS,
                        float(r["o"]),
                        float(r["h"]),
                        float(r["l"]),
                        float(r["c"]),
                        int(r.get("v") or 0),
                    )
                except (KeyError, TypeError, ValueError):
                    continue
                if c.minute_ts + MINUTE_MS <= before_ms:
                    out.setdefault(symbol, []).append(c)
        token = body.get("next_page_token") if isinstance(body, dict) else None
        if not token:
            break
        params["page_token"] = str(token)
    for rows in out.values():
        rows.sort(key=lambda c: c.minute_ts)
    return out
