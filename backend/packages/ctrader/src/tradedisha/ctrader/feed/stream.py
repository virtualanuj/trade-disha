"""cTrader Open API market data: spot gold and silver (XAUUSD, XAGUSD) for bullion.

**Market data only.** cTrader is a broker's platform, and its Open API can place orders;
this module never does. It sends only the messages in `SENDABLE` (authentication, the
account list, the symbol list, the spot subscription, trend bars and the heartbeat), and
`_frame` refuses any other: a test checks that no order, position or other trading message
is in that set, and that every address used here is in `DATA_HOSTS`. There is no order path.

The client speaks JSON over a WebSocket to port 5036 (`demo.ctraderapi.com` or
`live.ctraderapi.com`). Each message is `{"clientMsgId", "payloadType", "payload"}`. After
the application and account are authenticated and the symbols found, it fetches the
symbols' recent 1-minute bars and daily bars once (the backfill and the previous close),
then subscribes to spot prices. Each spot event becomes a `Tick` keyed `CT|<symbol>`, its
price the mid of bid and ask; prices arrive in 1/100000 of a unit. A heartbeat goes every
10 s, or the server drops the connection. A drop reconnects with backoff; a rejected token
stops the stream (logged), since retrying cannot fix it; a new token restarts it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx
from websockets.asyncio.client import connect as _ws_connect

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.connections.sources import SPOT_PREFIX, spot_key
from tradedisha.core.feed.provider import Tick
from tradedisha.core.logs import why

log = logging.getLogger(__name__)

Host = Literal["demo", "live"]
HOSTS: dict[Host, str] = {"demo": "demo.ctraderapi.com", "live": "live.ctraderapi.com"}
JSON_PORT = 5036  # 5035 is the same API in protobuf
TOKEN_HOST = "openapi.ctrader.com"
DATA_HOSTS = frozenset({*HOSTS.values(), TOKEN_HOST})  # never anything else
TOKEN_URL = f"https://{TOKEN_HOST}/apps/token"

PRICE_SCALE = 100_000  # spot and bar prices are in 1/100000 of a unit
MINUTE_MS = 60_000
BACKOFF_START_S = 1.0
BACKOFF_CAP_S = 60.0
HEARTBEAT_S = 10.0
REPLY_TIMEOUT_S = 20.0
HISTORY_MINUTES = 1_440  # 1-minute bars fetched at the first connect: a whole spot day

# payload types (OpenApiModelMessages.proto, OpenApiCommonMessages.proto)
HEARTBEAT = 51
APP_AUTH_REQ, APP_AUTH_RES = 2100, 2101
ACCOUNT_AUTH_REQ, ACCOUNT_AUTH_RES = 2102, 2103
SYMBOLS_LIST_REQ, SYMBOLS_LIST_RES = 2114, 2115
SUBSCRIBE_SPOTS_REQ, SUBSCRIBE_SPOTS_RES = 2127, 2128
SPOT_EVENT = 2131
GET_TRENDBARS_REQ, GET_TRENDBARS_RES = 2137, 2138
ERROR_RES = 2142
TOKEN_INVALIDATED_EVENT = 2147
CLIENT_DISCONNECT_EVENT = 2148
ACCOUNTS_BY_TOKEN_REQ, ACCOUNTS_BY_TOKEN_RES = 2149, 2150

# Everything the client may send. No order, position, deal or amend message, ever.
SENDABLE = frozenset(
    {
        HEARTBEAT,
        APP_AUTH_REQ,
        ACCOUNTS_BY_TOKEN_REQ,
        ACCOUNT_AUTH_REQ,
        SYMBOLS_LIST_REQ,
        SUBSCRIBE_SPOTS_REQ,
        GET_TRENDBARS_REQ,
    }
)
M1, D1 = 1, 12  # ProtoOATrendbarPeriod

# error codes a retry cannot fix: the credentials or the account must change
AUTH_ERRORS = frozenset(
    {
        "OA_AUTH_TOKEN_EXPIRED",
        "ACCOUNT_NOT_AUTHORIZED",
        "CH_CLIENT_AUTH_FAILURE",
        "CH_ACCESS_TOKEN_INVALID",
        "CH_CTID_TRADER_ACCOUNT_NOT_FOUND",
        "CH_OA_CLIENT_NOT_FOUND",
        "RET_ACCOUNT_DISABLED",
    }
)
# those of them a new token can fix; the others are the application's or the account's
TOKEN_ERRORS = frozenset({"OA_AUTH_TOKEN_EXPIRED", "CH_ACCESS_TOKEN_INVALID"})


def stream_url(host: Host) -> str:
    return f"wss://{HOSTS[host]}:{JSON_PORT}"


class CtSocket(Protocol):
    """The slice of a websocket connection the client uses."""

    async def send(self, message: str) -> None: ...
    async def recv(self) -> str | bytes: ...
    async def close(self) -> None: ...
    def __aiter__(self) -> AsyncIterator[str | bytes]: ...


SocketFactory = Callable[[str], Awaitable[CtSocket]]


async def open_socket(url: str) -> CtSocket:
    return await _ws_connect(url)


class AuthRejectedError(Exception):
    """cTrader refused the application, the token or the account: retrying cannot help."""


class TokenRejectedError(AuthRejectedError):
    """cTrader refused the access token itself: a refreshed one may be taken."""


def _refusal(code: str, text: str) -> AuthRejectedError:
    return TokenRejectedError(text) if code in TOKEN_ERRORS else AuthRejectedError(text)


class _EndConnectionError(Exception):
    """This connection is over: cTrader refused it or disconnected the client."""


class NotSendableError(Exception):
    """A message outside `SENDABLE`: the client never sends it (there is no order path)."""


@dataclass(frozen=True)
class Credentials:
    """The application's id and secret and the account's access token. Never logged."""

    client_id: str
    client_secret: str
    access_token: str

    def __repr__(self) -> str:
        return "Credentials(***)"


def _frame(payload_type: int, payload: Mapping[str, Any], msg_id: str) -> str:
    if payload_type not in SENDABLE:
        raise NotSendableError(str(payload_type))
    return json.dumps({"clientMsgId": msg_id, "payloadType": payload_type, "payload": payload})


def _parse(raw: str | bytes) -> tuple[int | None, dict[str, Any]]:
    try:
        data = json.loads(raw)
    except ValueError:
        return None, {}
    if not isinstance(data, dict):
        return None, {}
    kind = data.get("payloadType")
    payload = data.get("payload")
    return (
        kind if isinstance(kind, int) else None,
        payload if isinstance(payload, dict) else {},
    )


def _int(v: object) -> int | None:
    """An int64 field: JSON may carry it as a number or as a string."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.lstrip("-").isdigit():
        return int(v)
    return None


def _price(v: object) -> float | None:
    n = _int(v)
    return n / PRICE_SCALE if n is not None and n > 0 else None


def decode_trendbars(rows: object) -> list[Bar]:
    """`ProtoOATrendbar` rows -> bars, oldest first. Each is a low and deltas above it."""
    out: list[Bar] = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        low, minutes = _int(r.get("low")), _int(r.get("utcTimestampInMinutes"))
        if low is None or minutes is None or low <= 0:
            continue
        d_open = _int(r.get("deltaOpen")) or 0
        d_close = _int(r.get("deltaClose")) or 0
        d_high = _int(r.get("deltaHigh")) or 0
        out.append(
            Bar(
                minutes * MINUTE_MS,
                (low + d_open) / PRICE_SCALE,
                (low + d_high) / PRICE_SCALE,
                low / PRICE_SCALE,
                (low + d_close) / PRICE_SCALE,
                _int(r.get("volume")) or 0,
            )
        )
    out.sort(key=lambda b: b.minute_ts)
    return out


class SpotMaker:
    """Spot events -> ticks. An event may carry only the side that moved, so each symbol's
    last bid and ask are kept; the price is their mid, or the one side known."""

    def __init__(self, names: Mapping[int, str]) -> None:
        self._names = dict(names)  # symbol id -> symbol name
        self._bid: dict[int, float] = {}
        self._ask: dict[int, float] = {}

    def on_spot(self, p: Mapping[str, Any], now_ms: int) -> Tick | None:
        """One spot event as a tick at the middle of bid and ask. An event may carry only the
        side that moved, so the other is remembered. None for an unknown symbol or
        before any price."""
        sid = _int(p.get("symbolId"))
        name = self._names.get(sid) if sid is not None else None
        if sid is None or name is None:
            return None
        if (bid := _price(p.get("bid"))) is not None:
            self._bid[sid] = bid
        if (ask := _price(p.get("ask"))) is not None:
            self._ask[sid] = ask
        b, a = self._bid.get(sid), self._ask.get(sid)
        if b is not None and a is not None:
            ltp = round((b + a) / 2, 5)
        elif b is not None:
            ltp = b
        elif a is not None:
            ltp = a
        else:
            return None
        ts = _int(p.get("timestamp")) or now_ms
        return Tick(
            key=spot_key(name),
            ts=ts,
            ltp=ltp,
            bid=b,
            ask=a,
            close_prev=_price(p.get("sessionClose")),
        )


@dataclass(frozen=True)
class Bar:
    """One closed 1-minute (or daily) bar; `minute_ts` is the start of its minute, epoch ms."""

    minute_ts: int
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass
class History:
    """What the first connect fetched for one symbol."""

    bars: list[Bar] = field(default_factory=list)
    prev_close: float | None = None


OnHistory = Callable[[str, History], None]
OnGap = Callable[[str, list[Bar]], None]  # a symbol's closed minutes missed while down


class CtraderStream:
    """The live spot stream for a few symbols, as ticks; reconnects until closed."""

    name = "ctrader"

    def __init__(
        self,
        creds: Credentials,
        symbols: Iterable[str],
        *,
        host: Host = "demo",
        on_history: OnHistory | None = None,
        socket_factory: SocketFactory = open_socket,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        heartbeat_s: float = HEARTBEAT_S,
        now_ms: Callable[[], int] = epoch_ms_now,
    ) -> None:
        """`on_history` gets each symbol's backfill once, at the first connect; `on_gap`,
        set after, gets at each later connect the closed minutes since the symbol's last
        tick.

        `connected`, `rejected` (and `error`, the last error's text), `reconnects`, the
        account and the token's scope are read by the cTrader drawer; `token_refused` says
        the rejection was of the access token, which a refresh can replace."""
        self._creds = creds
        self._symbols = sorted({s.upper() for s in symbols})
        self.host: Host = host
        self._url = stream_url(host)
        self._on_history = on_history
        self.on_gap: OnGap | None = None
        self._last_tick_ms: dict[str, int] = {}  # by symbol, for a reconnect's gap
        self._socket_factory = socket_factory
        self._sleep = sleep
        self._heartbeat_s = heartbeat_s
        self._now_ms = now_ms
        self._ws: CtSocket | None = None
        self._closed = False
        self._msg = 0
        self._history_done = False
        self.connected = False
        self.rejected = False
        self.token_refused = False
        self.error: str | None = None
        self.reconnects = 0
        self.account_id: int | None = None
        self.broker: str | None = None
        self.scope: str | None = None
        self.symbol_ids: dict[str, int] = {}
        self.missing: list[str] = []  # symbols the broker does not list

    @property
    def token(self) -> str:
        """The access token this stream logs in with."""
        return self._creds.access_token

    async def close(self) -> None:
        self._closed = True
        ws, self._ws = self._ws, None
        if ws is not None:
            await _close_quietly(ws)

    async def ticks(self) -> AsyncIterator[Tick]:
        """Ticks across reconnects until `close()` or a rejection ends the stream.

        The backoff doubles from 1 s to 60 s between attempts and resets on each tick."""
        delay = BACKOFF_START_S
        first = True
        while not self._closed:
            if not first:
                await self._sleep(delay)
                delay = min(delay * 2, BACKOFF_CAP_S)
                self.reconnects += 1
            first = False
            try:
                ws, maker = await self._open()
            except AuthRejectedError as exc:
                self._reject(str(exc), token=isinstance(exc, TokenRejectedError))
                return
            except Exception as exc:
                self.error = f"connect failed: {why(exc)}"
                log.warning("cTrader connect failed: %s", why(exc))
                continue
            beat = asyncio.create_task(self._heartbeat(ws), name="ctrader-heartbeat")
            try:
                async for raw in ws:
                    tick = self._event(*_parse(raw), maker)
                    if tick is not None:
                        delay = BACKOFF_START_S
                        self._last_tick_ms[tick.key.removeprefix(SPOT_PREFIX)] = tick.ts
                        yield tick
            except _EndConnectionError:
                pass
            except Exception as exc:
                if not self._closed:
                    self.error = f"dropped: {why(exc)}"
                    log.warning("cTrader stream dropped: %s", why(exc))
            finally:
                beat.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await beat
            self.connected = False
            if self._ws is ws:
                self._ws = None
            await _close_quietly(ws)
            if self.rejected:
                return

    def _event(self, kind: int | None, p: dict[str, Any], maker: SpotMaker) -> Tick | None:
        """A frame after the handshake: a spot event's tick, or None. A refusal or the
        server's disconnect raises `_EndConnectionError` (the first also rejects)."""
        if kind == SPOT_EVENT:
            return maker.on_spot(p, self._now_ms())
        if kind == ERROR_RES:
            code = str(p.get("errorCode"))
            if code in AUTH_ERRORS:
                text = f"{code}: {p.get('description') or ''}".strip(": ")
                self._reject(text, token=code in TOKEN_ERRORS)
                raise _EndConnectionError
            log.warning("cTrader error %s: %s", code, p.get("description"))
        elif kind == TOKEN_INVALIDATED_EVENT:
            self._reject(f"token invalidated: {p.get('reason') or ''}".strip(": "), token=True)
            raise _EndConnectionError
        elif kind == CLIENT_DISCONNECT_EVENT:
            log.warning("cTrader disconnected the client: %s", p.get("reason"))
            raise _EndConnectionError
        return None

    def _reject(self, text: str, *, token: bool = False) -> None:
        self.rejected = True
        self.token_refused = token
        self.connected = False
        self.error = text
        log.warning("cTrader refused the credentials (%s): spot prices are off", text)

    async def _heartbeat(self, ws: CtSocket) -> None:
        while True:
            await asyncio.sleep(self._heartbeat_s)
            await ws.send(self._next(HEARTBEAT, {}))

    def _next(self, payload_type: int, payload: Mapping[str, Any]) -> str:
        self._msg += 1
        return _frame(payload_type, payload, f"td-{self._msg}")

    async def _request(
        self, ws: CtSocket, payload_type: int, payload: Mapping[str, Any], expect: int
    ) -> dict[str, Any]:
        """Send one request and read until its reply; an error reply raises, an auth error
        as `AuthRejectedError`. Heartbeats and anything else in between are skipped."""
        await ws.send(self._next(payload_type, payload))
        async with asyncio.timeout(REPLY_TIMEOUT_S):
            while True:
                kind, p = _parse(await ws.recv())
                if kind == expect:
                    return p
                if kind == ERROR_RES:
                    code = str(p.get("errorCode"))
                    text = f"{code}: {p.get('description') or ''}".strip(": ")
                    if code in AUTH_ERRORS:
                        raise _refusal(code, text)
                    raise RuntimeError(text)
                if kind == TOKEN_INVALIDATED_EVENT:
                    raise TokenRejectedError("token invalidated")

    async def _open(self) -> tuple[CtSocket, SpotMaker]:
        """A socket past the handshake and subscribed; closed on any failure."""
        ws = await self._socket_factory(self._url)
        try:
            maker = await self._handshake(ws)
        except BaseException:
            await _close_quietly(ws)
            raise
        self._ws = ws
        self.connected = True
        self.error = None
        return ws, maker

    async def _handshake(self, ws: CtSocket) -> SpotMaker:
        """Everything between the socket opening and the first price, in the order cTrader wants it:
        the app's login, the account's, the symbols' ids, the missing bars (the day's on the first
        connection, the gap's on a later one), then the subscription."""
        c = self._creds
        await self._request(
            ws,
            APP_AUTH_REQ,
            {"clientId": c.client_id, "clientSecret": c.client_secret},
            APP_AUTH_RES,
        )
        accounts = await self._request(
            ws, ACCOUNTS_BY_TOKEN_REQ, {"accessToken": c.access_token}, ACCOUNTS_BY_TOKEN_RES
        )
        self.scope = str(accounts.get("permissionScope") or "") or None
        account = self._pick_account(accounts.get("ctidTraderAccount"))
        await self._request(
            ws,
            ACCOUNT_AUTH_REQ,
            {"ctidTraderAccountId": account, "accessToken": c.access_token},
            ACCOUNT_AUTH_RES,
        )
        listed = await self._request(
            ws, SYMBOLS_LIST_REQ, {"ctidTraderAccountId": account}, SYMBOLS_LIST_RES
        )
        ids = self._match_symbols(listed.get("symbol"))
        if not ids:
            raise AuthRejectedError(f"the account lists none of {', '.join(self._symbols)}")
        if self._on_history is not None and not self._history_done:
            await self._fetch_history(ws, account, ids)
            self._history_done = True
        elif self.on_gap is not None:
            await self._fetch_gap(ws, account, ids)
        await self._request(
            ws,
            SUBSCRIBE_SPOTS_REQ,
            {
                "ctidTraderAccountId": account,
                "symbolId": sorted(ids.values()),
                "subscribeToSpotTimestamp": True,
            },
            SUBSCRIBE_SPOTS_RES,
        )
        return SpotMaker({i: n for n, i in ids.items()})

    def _pick_account(self, rows: object) -> int:
        """The first account of this server's kind (demo or live)."""
        live = self.host == "live"
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict):
                continue
            aid = _int(r.get("ctidTraderAccountId"))
            if aid is not None and bool(r.get("isLive")) == live:
                self.account_id = aid
                self.broker = str(r.get("brokerTitleShort") or "") or None
                return aid
        raise AuthRejectedError(f"the token has no {self.host} account")

    def _match_symbols(self, rows: object) -> dict[str, int]:
        """Our symbols' ids, matched by name (case ignored; a suffix such as `XAUUSD.r` is
        not matched, so the name must be exact)."""
        by_name: dict[str, int] = {}
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict):
                continue
            name, sid = str(r.get("symbolName") or "").upper(), _int(r.get("symbolId"))
            if name in self._symbols and sid is not None and name not in by_name:
                by_name[name] = sid
        self.symbol_ids = by_name
        self.missing = [s for s in self._symbols if s not in by_name]
        if self.missing:
            log.warning("cTrader: no symbol %s on this account", ", ".join(self.missing))
        return by_name

    async def _fetch_history(self, ws: CtSocket, account: int, ids: Mapping[str, int]) -> None:
        """Each symbol's 1-minute bars before this minute and its previous daily close.
        Fails soft: a symbol without history simply starts from its first tick."""
        assert self._on_history is not None
        now = self._now_ms()
        minute = now - now % MINUTE_MS
        for name, sid in ids.items():
            h = History()
            try:
                m1 = await self._bars(ws, account, sid, M1, minute - HISTORY_MINUTES * MINUTE_MS)
                h.bars = [b for b in m1 if b.minute_ts + MINUTE_MS <= minute]
                d1 = await self._bars(ws, account, sid, D1, now - 7 * 86_400_000, count=3)
                if len(d1) >= 2:  # the last is today's, still forming
                    h.prev_close = d1[-2].close
            except AuthRejectedError:
                raise
            except Exception as exc:
                log.warning("cTrader history for %s failed: %s", name, type(exc).__name__)
            self._on_history(name, h)

    async def _fetch_gap(self, ws: CtSocket, account: int, ids: Mapping[str, int]) -> None:
        """A reconnect: each symbol's closed 1-minute bars from its last tick's minute on,
        when a whole minute was missed (at most `HISTORY_MINUTES`). A symbol that never
        ticked asks nothing. Fails soft: its carried-forward minutes simply stay."""
        assert self.on_gap is not None
        now = self._now_ms()
        minute = now - now % MINUTE_MS
        for name, sid in ids.items():
            last = self._last_tick_ms.get(name)
            if last is None:
                continue
            frm = max(last - last % MINUTE_MS, minute - HISTORY_MINUTES * MINUTE_MS)
            if frm + MINUTE_MS >= minute:
                continue  # no whole minute missed
            try:
                m1 = await self._bars(ws, account, sid, M1, frm)
            except AuthRejectedError:
                raise
            except Exception as exc:
                log.warning("cTrader gap bars for %s failed: %s", name, type(exc).__name__)
                continue
            bars = [b for b in m1 if b.minute_ts >= frm and b.minute_ts + MINUTE_MS <= minute]
            if bars:
                self.on_gap(name, bars)

    async def _bars(
        self,
        ws: CtSocket,
        account: int,
        symbol_id: int,
        period: int,
        from_ms: int,
        *,
        count: int | None = None,
    ) -> list[Bar]:
        """A symbol's bars of `period` from `from_ms` to now, at most `count`."""
        payload: dict[str, Any] = {
            "ctidTraderAccountId": account,
            "symbolId": symbol_id,
            "period": period,
            "fromTimestamp": from_ms,
            "toTimestamp": self._now_ms(),
        }
        if count is not None:
            payload["count"] = count
        res = await self._request(ws, GET_TRENDBARS_REQ, payload, GET_TRENDBARS_RES)
        return decode_trendbars(res.get("trendbar"))


async def _close_quietly(ws: CtSocket) -> None:
    try:
        await ws.close()
    except Exception as exc:
        log.debug("closing the cTrader socket: %s", type(exc).__name__)


# -- the token ----------------------------------------------------------------------


@dataclass(frozen=True)
class TokenPair:
    """A refreshed access token with its refresh token; never printed."""

    access_token: str
    refresh_token: str
    expires_in_s: int

    def __repr__(self) -> str:
        return f"TokenPair(***, expires_in_s={self.expires_in_s})"


class TokenRefreshError(Exception):
    """cTrader would not refresh the token; the message is safe to show (no secrets)."""


async def refresh_tokens(
    client: httpx.AsyncClient, client_id: str, client_secret: str, refresh_token: str
) -> TokenPair:
    """A new access token (and refresh token) for the refresh token."""
    resp = await client.post(
        TOKEN_URL,
        params={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        },
        headers={"Accept": "application/json"},
    )
    try:
        body = resp.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise TokenRefreshError(f"cTrader answered {resp.status_code}")
    if body.get("errorCode"):
        raise TokenRefreshError(f"{body.get('errorCode')}: {body.get('description') or ''}")
    access, refresh = body.get("accessToken"), body.get("refreshToken")
    expires = _int(body.get("expiresIn"))
    if not isinstance(access, str) or not access or not isinstance(refresh, str):
        raise TokenRefreshError(f"cTrader answered {resp.status_code} with no token")
    return TokenPair(access, refresh or refresh_token, expires or 0)
