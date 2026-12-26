"""Live market data from Upstox: the V3 websocket feed, decoded into Ticks (spec §14.2).

Flow: ask REST for a one-time websocket address, connect, send a binary JSON subscribe
request in `full` mode, then decode protobuf `FeedResponse` messages. On any drop the
provider reconnects with exponential backoff and re-subscribes everything.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from dataclasses import replace
from typing import Any, Protocol

import httpx
from websockets.asyncio.client import connect as _ws_connect

from tradedisha.core.connections.sources import LoginNeededError, Quote
from tradedisha.core.feed.provider import FeedHealth, FeedState, Level, Tick
from tradedisha.core.logs import why
from tradedisha.core.market.news import Headline
from tradedisha.upstox.feed.proto import MarketDataFeed_pb2 as pb

log = logging.getLogger(__name__)

AUTHORIZE_URL = "https://api.upstox.com/v3/feed/market-data-feed/authorize"
FULL_QUOTE_URL = "https://api.upstox.com/v2/market-quote/quotes"
NEWS_URL = "https://api.upstox.com/v2/news"
NEWS_MAX_PAGES = 100  # Upstox's own limit on page_number
LTP_URLS = (
    "https://api.upstox.com/v3/market-quote/ltp",
    "https://api.upstox.com/v2/market-quote/ltp",
)
MODE = "full"
QUOTE_KEYS = 500  # the most keys one full-quote request takes
SHARES = "NSE_EQ|"  # the segment whose book is kept level by level
MAX_MESSAGE_BYTES = 16 * 1024 * 1024
BACKOFF_START_S = 1.0
BACKOFF_CAP_S = 30.0


class FeedSocket(Protocol):
    """The slice of a websocket connection the provider uses."""

    async def send(self, message: bytes) -> None: ...
    async def close(self) -> None: ...
    def __aiter__(self) -> AsyncIterator[str | bytes]: ...


SocketFactory = Callable[[str], Awaitable[FeedSocket]]


async def open_socket(url: str) -> FeedSocket:
    return await _ws_connect(url, max_size=MAX_MESSAGE_BYTES)


# -- decoding ---------------------------------------------------------------------


def _pos(value: float) -> float | None:
    """proto3 sends 0 for "not present"; a Tick says None for "unchanged"."""
    return value if value > 0 else None


def _nonzero(value: float) -> float | None:
    return value if value != 0 else None


def _qty(value: float) -> int | None:
    return int(value) if value > 0 else None


def _levels(book: Iterable[pb.Quote]) -> tuple[Level, ...] | None:
    return tuple((q.bidP, int(q.bidQ), q.askP, int(q.askQ)) for q in book) or None


def _tick(key: str, ts: int, feed: pb.Feed) -> Tick | None:
    """One instrument's feed entry as a Tick; None for another feed kind or no last price.

    An index sends only its LTPC; a full market feed adds the day's OHLC and the book's
    five-level and total buy/sell quantities.
    """
    kind = feed.WhichOneof("FeedUnion")
    if kind == "ltpc":
        return _from_ltpc(key, ts, feed.ltpc)
    if kind == "firstLevelWithGreeks":
        g = feed.firstLevelWithGreeks
        return _from_market(key, ts, g.ltpc, g.firstDepth, g.optionGreeks, g.vtt, g.oi, g.iv)
    if kind != "fullFeed":
        return None
    full = feed.fullFeed
    if full.WhichOneof("FullFeedUnion") == "indexFF":
        return _from_ltpc(key, ts, full.indexFF.ltpc)
    m = full.marketFF
    book = m.marketLevel.bidAskQuote  # five levels, best first
    tick = _from_market(
        key, ts, m.ltpc, book[0] if book else None, m.optionGreeks, m.vtt, m.oi, m.iv
    )
    if tick is None:
        return None
    day = next((o for o in m.marketOHLC.ohlc if o.interval == "1d"), None)
    return replace(
        tick,
        day_open=_pos(day.open) if day is not None else None,
        day_high=_pos(day.high) if day is not None else None,
        day_low=_pos(day.low) if day is not None else None,
        bid_qty5=_qty(sum(q.bidQ for q in book)),
        ask_qty5=_qty(sum(q.askQ for q in book)),
        tbq=_qty(m.tbq),
        tsq=_qty(m.tsq),
        atp=_pos(m.atp),
        **(_of_a_share(m) if key.startswith(SHARES) else {}),
    )


def _of_a_share(m: pb.MarketFullFeed) -> dict[str, Any]:
    """The five levels of its book, and its opening or closing auction while one is on."""
    iep = _pos(m.iep) or _pos(m.ltpc.iep.value)
    return {
        "depth": _levels(m.marketLevel.bidAskQuote),
        "iep": iep,
        "ieq": _qty(m.ieq) if iep else None,
        "ref_price": _pos(m.rp) if iep else None,
    }


def _from_market(
    key: str,
    ts: int,
    ltpc: pb.LTPC,
    best: pb.Quote | None,
    greeks: pb.OptionGreeks,
    vtt: int,
    oi: float,
    iv: float,
) -> Tick | None:
    """A traded instrument's tick from its best quote, greeks, volume and OI; None until it has
    a last price. Fields sent as 0 become None, and `ts` 0 falls back to the last trade time.
    Greeks are rounded to four decimals, so a 0 among them is a value when any is sent.
    """
    if ltpc.ltp <= 0:
        return None
    greeks_sent = any((greeks.delta, greeks.gamma, greeks.theta, greeks.vega, greeks.rho))
    return Tick(
        key=key,
        ts=ts or ltpc.ltt,
        ltp=ltpc.ltp,
        volume=int(vtt) if vtt > 0 else None,
        oi=int(oi) if oi > 0 else None,
        bid=_pos(best.bidP) if best is not None else None,
        ask=_pos(best.askP) if best is not None else None,
        iv=_pos(iv),
        delta=_nonzero(greeks.delta),
        close_prev=_pos(ltpc.cp),
        bid_qty=_qty(best.bidQ) if best is not None else None,
        ask_qty=_qty(best.askQ) if best is not None else None,
        ltq=_qty(ltpc.ltq),
        gamma=greeks.gamma if greeks_sent else None,
        theta=greeks.theta if greeks_sent else None,
        vega=greeks.vega if greeks_sent else None,
        rho=greeks.rho if greeks_sent else None,
    )


def _from_ltpc(key: str, ts: int, ltpc: pb.LTPC) -> Tick | None:
    if ltpc.ltp <= 0:
        return None
    return Tick(key=key, ts=ts or ltpc.ltt, ltp=ltpc.ltp, close_prev=_pos(ltpc.cp))


def decode(msg: pb.FeedResponse) -> list[Tick]:
    """One Tick per instrument in the message. Market-status messages carry none.

    The tick time is the feed's own send time (`currentTs`), not the last trade time: an
    option whose OI or quotes change without a trade keeps an old trade time, which would
    make live data look stale.
    """
    if msg.type == pb.market_info:
        return []
    ticks: list[Tick] = []
    for key, feed in msg.feeds.items():
        tick = _tick(key, int(msg.currentTs), feed)
        if tick is not None:
            ticks.append(tick)
    return ticks


# -- REST helpers -----------------------------------------------------------------


def _refused(exc: Exception) -> bool:
    """A 403 on the authorise call or the socket handshake: Upstox allows a few market-data
    sockets per user (2 on the standard plan) and refuses the next one."""
    response = getattr(exc, "response", None)
    return getattr(response, "status_code", None) == 403


async def _close_quietly(ws: FeedSocket) -> None:
    try:
        await ws.close()
    except Exception:
        log.debug("closing the Upstox socket failed", exc_info=True)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


async def fetch_ltp(client: httpx.AsyncClient, token: str, keys: list[str]) -> dict[str, float]:
    """Last traded price per instrument key, from the quote API."""
    last_status = 0
    for url in LTP_URLS:
        resp = await client.get(
            url, params={"instrument_key": ",".join(keys)}, headers=_bearer(token)
        )
        last_status = resp.status_code
        if resp.status_code == 401:
            raise LoginNeededError("quote request rejected")
        if resp.status_code != 200:
            continue
        out: dict[str, float] = {}
        for label, row in (resp.json().get("data") or {}).items():
            key = str(row.get("instrument_token") or str(label).replace(":", "|", 1))
            price = row.get("last_price")
            if isinstance(price, int | float) and price > 0:
                out[key] = float(price)
        if all(k in out for k in keys):
            return out
    raise RuntimeError(f"Upstox quote API gave no price for {keys} (HTTP {last_status})")


def _num(v: object) -> float | None:
    return float(v) if isinstance(v, int | float) and v > 0 else None


def parse_full_quote(row: dict[str, Any]) -> Quote:
    """One `data` row of the full quote; absent or non-positive prices are None."""
    ohlc = row.get("ohlc") or {}
    ltp = _num(row.get("last_price"))
    change = row.get("net_change")
    prev = ltp - float(change) if ltp is not None and isinstance(change, int | float) else None
    return Quote(
        ltp=ltp,
        prev_close=prev if prev is not None and prev > 0 else None,
        day_open=_num(ohlc.get("open")),
        day_high=_num(ohlc.get("high")),
        day_low=_num(ohlc.get("low")),
        lower_circuit=_num(row.get("lower_circuit_limit")),
        upper_circuit=_num(row.get("upper_circuit_limit")),
    )


async def fetch_quotes(client: httpx.AsyncClient, token: str, keys: list[str]) -> dict[str, Quote]:
    """Full market quote per instrument key, asked for `QUOTE_KEYS` at a time. Keys the API
    leaves out are missing."""
    out: dict[str, Quote] = {}
    for i in range(0, len(keys), QUOTE_KEYS):
        out |= await _fetch_quotes(client, token, keys[i : i + QUOTE_KEYS])
    return out


async def _fetch_quotes(client: httpx.AsyncClient, token: str, keys: list[str]) -> dict[str, Quote]:
    resp = await client.get(
        FULL_QUOTE_URL, params={"instrument_key": ",".join(keys)}, headers=_bearer(token)
    )
    if resp.status_code == 401:
        raise LoginNeededError("quote request rejected")
    resp.raise_for_status()
    out: dict[str, Quote] = {}
    for label, row in (resp.json().get("data") or {}).items():
        key = str(row.get("instrument_token") or str(label).replace(":", "|", 1))
        out[key] = parse_full_quote(row)
    return out


async def fetch_news(
    client: httpx.AsyncClient, token: str, keys: list[str]
) -> dict[str, list[dict[str, Any]]]:
    """Every page of Upstox news for these instrument keys, merged per key (spec §12)."""
    out: dict[str, list[dict[str, Any]]] = {}
    page = 1
    while True:
        params: dict[str, str | int] = {
            "category": "instrument_keys",
            "instrument_keys": ",".join(keys),
            "page_number": page,
            "page_size": 100,
        }
        resp = await client.get(NEWS_URL, params=params, headers=_bearer(token))
        if resp.status_code == 401:
            raise LoginNeededError("news request rejected")
        resp.raise_for_status()
        body = resp.json()
        data = body.get("data")
        if isinstance(data, dict):
            for key, items in data.items():
                if isinstance(items, list):
                    out.setdefault(str(key), []).extend(i for i in items if isinstance(i, dict))
        meta = body.get("metadata")
        info = meta.get("page") if isinstance(meta, dict) else None
        total = info.get("total_pages") if isinstance(info, dict) else None
        if not isinstance(total, int) or page >= min(total, NEWS_MAX_PAGES):
            return out
        page += 1


def _text(v: object) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def parse_news(data: Mapping[str, Any], symbol_of: Mapping[str, str]) -> list[Headline]:
    """One headline per story, newest first.

    Upstox lists news per instrument key and attaches one story to several stocks, so items
    with the same article link (or, without one, the same heading) become one headline
    carrying every stock's symbol. Items without a heading or a numeric time are skipped.
    """
    merged: dict[str, Headline] = {}
    for key, items in data.items():
        if not isinstance(items, list):
            continue
        symbol = symbol_of.get(key, key)
        for item in items:
            if not isinstance(item, dict):
                continue
            heading = _text(item.get("heading"))
            ts = item.get("published_time")
            if heading is None or isinstance(ts, bool) or not isinstance(ts, int | float):
                continue
            link = _text(item.get("article_link"))
            ident = link or heading
            seen = merged.get(ident)
            if seen is None:
                merged[ident] = Headline(
                    heading, _text(item.get("summary")), link, int(ts), (symbol,)
                )
                continue
            symbols = seen.symbols if symbol in seen.symbols else (*seen.symbols, symbol)
            merged[ident] = Headline(
                seen.heading, seen.summary, seen.link, max(seen.published_ts, int(ts)), symbols
            )
    return sorted(merged.values(), key=lambda h: h.published_ts, reverse=True)


# -- provider ---------------------------------------------------------------------


class UpstoxProvider:
    """`token` is read afresh on every (re)connect, so a new login is picked up by itself."""

    name = "upstox"

    def __init__(
        self,
        *,
        token: Callable[[], str | None],
        on_unauthorized: Callable[[], Awaitable[None]] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        socket_factory: SocketFactory = open_socket,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """`token` gives None while logged out; `on_unauthorized` is awaited when Upstox rejects
        it (the app marks the login expired). The other arguments are seams for tests.
        """
        self._token = token
        self._on_unauthorized = on_unauthorized
        self._transport = transport
        self._socket_factory = socket_factory
        self._sleep = sleep
        self._subscribed: set[str] = set()
        self._ws: FeedSocket | None = None
        self._state: FeedState = "disconnected"
        self._last_ts: int | None = None
        self._reconnects = 0
        self._closed = False
        self._ever_connected = False
        self._drops = 0  # counts `drop()`, so an open in flight can tell it was overtaken
        self._limited = False  # the last open was refused: too many sockets on the account

    # -- provider protocol -------------------------------------------------

    async def connect(self) -> None:
        """One attempt now; if it fails, `ticks()` keeps retrying with backoff."""
        await self._try_open()

    async def subscribe(self, keys: list[str]) -> None:
        new = [k for k in keys if k not in self._subscribed]
        self._subscribed.update(new)
        await self._request("sub", new)

    async def unsubscribe(self, keys: list[str]) -> None:
        gone = [k for k in keys if k in self._subscribed]
        self._subscribed.difference_update(gone)
        await self._request("unsub", gone)

    async def close(self) -> None:
        self._closed = True
        await self.drop()

    async def drop(self) -> None:
        """Close the socket but keep the provider alive (logout, spec §14.1).

        `ticks()` goes on retrying; with no token it waits, and a new login reconnects and
        re-subscribes everything.
        """
        self._drops += 1
        self._state = "disconnected"
        ws, self._ws = self._ws, None
        if ws is not None:
            await _close_quietly(ws)

    def health(self) -> FeedHealth:
        return FeedHealth(
            self._state,
            self._last_ts,
            self._reconnects,
            len(self._subscribed),
            self.name,
            limited=self._limited,
        )

    async def ticks(self) -> AsyncIterator[Tick]:
        """Decoded ticks across drops and logins until `close()`; never raises on a drop.

        Reconnects back off from 1 s to 30 s, reset as soon as data flows again.
        """
        delay = BACKOFF_START_S
        while not self._closed:
            ws = self._ws
            if ws is None:
                await self._sleep(delay)
                # Waiting for a login is not a failure: poll at the start rate so a new
                # login reconnects within a second instead of after a long backoff.
                waiting = self._token() is None
                delay = BACKOFF_START_S if waiting else min(delay * 2, BACKOFF_CAP_S)
                if self._closed or not await self._try_open():
                    continue
                ws = self._ws
                if ws is None:
                    continue
            try:
                async for raw in ws:
                    if isinstance(raw, str):
                        continue  # the feed is protobuf; a text frame carries no ticks
                    for tick in decode(pb.FeedResponse.FromString(raw)):
                        # prices are flowing: the next drop retries quickly. Not on a frame
                        # with none, as the market's status, which greets every socket
                        delay = BACKOFF_START_S
                        self._last_ts = tick.ts
                        yield tick
            except Exception as exc:
                if not self._closed:
                    log.warning("Upstox feed dropped: %s", why(exc))
            if self._ws is ws:
                self._ws = None
            # it may still be open (a frame that could not be read): Upstox counts it
            # against the account's two sockets until it is closed
            await _close_quietly(ws)
            if not self._closed:
                self._state = "disconnected"

    # -- internals ---------------------------------------------------------

    async def _authorized_url(self, token: str) -> str:
        """The one-time websocket address Upstox hands out per connect; LoginNeededError on 401."""
        async with httpx.AsyncClient(transport=self._transport, timeout=15) as client:
            resp = await client.get(AUTHORIZE_URL, headers=_bearer(token))
        if resp.status_code == 401:
            raise LoginNeededError("feed authorisation rejected")
        resp.raise_for_status()
        url = (resp.json().get("data") or {}).get("authorized_redirect_uri")
        if not isinstance(url, str) or not url:
            raise RuntimeError("Upstox gave no websocket address")
        return url

    async def _try_open(self) -> bool:
        """One connect with the current token, re-subscribing every key; False if it failed.

        A rejected token calls `on_unauthorized`; any failure leaves `ticks()` to retry.
        """
        drops = self._drops
        token = self._token()
        if token is None:
            self._state = "disconnected"  # waiting for the trader to log in again
            return False
        self._state = "connecting"
        try:
            ws = await self._socket_factory(await self._authorized_url(token))
        except LoginNeededError:
            log.warning("Upstox rejected the access token; login needed")
            self._state = "disconnected"
            # a login changed meanwhile was not the one refused
            if self._on_unauthorized is not None and self._token() == token:
                await self._on_unauthorized()
            return False
        except Exception as exc:
            self._limited = _refused(exc)
            if self._limited:
                log.warning(
                    "Upstox refused the socket (HTTP 403): its connection limit, or an"
                    " Analytics Token it does not take for live prices"
                )
            else:
                log.warning("Upstox feed connect failed: %s", why(exc))
            self._state = "disconnected"
            return False
        if self._drops != drops or self._closed:
            # Logged out (or shut down) during the handshake: this socket was opened with
            # the old token, so it must not carry ticks.
            await _close_quietly(ws)
            self._state = "disconnected"
            return False
        self._ws = ws
        self._state = "connected"
        self._limited = False
        if self._ever_connected:
            self._reconnects += 1
        self._ever_connected = True
        await self._request("sub", sorted(self._subscribed))
        return True

    async def _request(self, method: str, keys: list[str]) -> None:
        """Send a subscribe/unsubscribe request. Lost requests are replayed on reconnect."""
        ws = self._ws
        if ws is None or not keys:
            return
        body = {
            "guid": uuid.uuid4().hex,
            "method": method,
            "data": {"mode": MODE, "instrumentKeys": keys},
        }
        try:
            await ws.send(json.dumps(body).encode())
        except Exception as exc:
            log.warning("Upstox %s request failed: %s", method, type(exc).__name__)
