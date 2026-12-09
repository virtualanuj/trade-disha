"""Alpaca market data (E30): the IEX stream as ticks, the REST snapshot and bars.

Market data only: every address the module can reach is a market-data host.
"""

from __future__ import annotations

import ast
import json
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlparse

import httpx

from tradedisha.feed import alpaca
from tradedisha.feed.alpaca import (
    DATA_HOSTS,
    AlpacaStream,
    Credentials,
    TickMaker,
    fetch_minute_bars,
    fetch_snapshots,
    parse_ts,
)
from tradedisha.feed.provider import Tick

CREDS = Credentials("key", "secret")
T0 = "2026-12-09T15:00:00.123456789Z"  # 20:30:00.123 IST
T0_MS = 1_796_828_400_123


class FakeSocket:
    """Plays a list of server frames; records what the client sent."""

    def __init__(self, frames: list[object], *, fail_after: bool = False) -> None:
        self._frames = [json.dumps(f) for f in frames]
        self.sent: list[dict[str, object]] = []
        self.closed = False
        self._fail_after = fail_after

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    async def recv(self) -> str:
        return self._frames.pop(0)

    async def close(self) -> None:
        self.closed = True

    def __aiter__(self) -> AsyncIterator[str]:
        return self._iter()

    async def _iter(self) -> AsyncIterator[str]:
        while self._frames:
            yield self._frames.pop(0)
        if self._fail_after:
            raise ConnectionError("dropped")


HELLO = [{"T": "success", "msg": "connected"}]
AUTHED = [{"T": "success", "msg": "authenticated"}]


def _trade(symbol: str, price: float, t: str = T0) -> dict[str, object]:
    return {"T": "t", "S": symbol, "p": price, "s": 100, "t": t}


def _quote(
    symbol: str, bid: float, ask: float, t: str = T0, *, sizes: tuple[int, int] = (3, 4)
) -> dict[str, object]:
    return {"T": "q", "S": symbol, "bp": bid, "bs": sizes[0], "ap": ask, "as": sizes[1], "t": t}


def _at(seconds: int) -> str:
    """A stream time `seconds` after 15:00:00 UTC (under a minute)."""
    return f"2026-12-09T15:00:{seconds:02d}.000Z"


S0_MS = T0_MS - 123  # 15:00:00.000 UTC


def test_parse_ts_keeps_milliseconds_from_nanoseconds() -> None:
    assert parse_ts(T0) == T0_MS
    assert parse_ts("2026-12-09T15:00:00Z") == T0_MS - 123


def test_a_trade_sets_the_price_and_a_quote_then_adds_the_book() -> None:
    m = TickMaker()
    assert m.on_message(_quote("GLD", 1, 2)) is None  # no trade yet
    t = m.on_message(_trade("GLD", 250.5))
    assert t is not None
    assert (t.key, t.ts, t.ltp, t.ltq) == ("US|GLD", T0_MS, 250.5, 100)
    q = m.on_message(_quote("GLD", 250.4, 250.6))
    assert q is not None
    assert (q.ltp, q.bid, q.ask, q.bid_qty, q.ask_qty, q.ltq) == (250.5, 250.4, 250.6, 3, 4, None)
    assert m.on_message({"T": "b", "S": "GLD"}) is None
    assert m.on_message(_trade("GLD", 0)) is None


# -- which quotes become ticks (enhancement 44) ------------------------------------------
# No signal reads a US bid, ask or size: a quote that moves only the sizes is held back,
# except as the freshness heartbeat, so a quiet symbol still counts as live.


def _book(m: TickMaker, symbol: str = "GLD") -> None:
    """A trade at 0 s and the first book at 1 s: both tick."""
    assert m.on_message(_trade(symbol, 250.5, _at(0))) is not None
    assert m.on_message(_quote(symbol, 250.4, 250.6, _at(1))) is not None


def test_a_quote_that_moves_the_bid_or_the_ask_ticks() -> None:
    m = TickMaker()
    _book(m)
    bid = m.on_message(_quote("GLD", 250.45, 250.6, _at(2)))
    ask = m.on_message(_quote("GLD", 250.45, 250.65, _at(3)))
    assert bid is not None
    assert ask is not None
    assert (ask.bid, ask.ask, ask.ts) == (250.45, 250.65, S0_MS + 3_000)


def test_a_size_only_quote_is_held_back_but_its_sizes_reach_the_next_tick() -> None:
    m = TickMaker()
    _book(m)
    assert m.on_message(_quote("GLD", 250.4, 250.6, _at(2), sizes=(7, 9))) is None
    assert m.on_message(_quote("GLD", 250.4, 250.6, _at(3), sizes=(7, 9))) is None  # a repeat
    t = m.on_message(_trade("GLD", 250.55, _at(4)))
    assert t is not None
    assert (t.ltp, t.bid, t.ask, t.bid_qty, t.ask_qty) == (250.55, 250.4, 250.6, 7, 9)


def test_a_size_only_quote_ticks_as_the_heartbeat_after_ten_seconds() -> None:
    m = TickMaker()
    _book(m)  # last tick at 1 s
    assert m.on_message(_quote("GLD", 250.4, 250.6, _at(10), sizes=(5, 5))) is None  # 9 s
    beat = m.on_message(_quote("GLD", 250.4, 250.6, _at(11), sizes=(6, 6)))  # 10 s
    assert beat is not None
    assert (beat.ts, beat.ltp, beat.bid_qty, beat.ltq) == (S0_MS + 11_000, 250.5, 6, None)
    assert m.on_message(_quote("GLD", 250.4, 250.6, _at(12), sizes=(7, 7))) is None


def test_a_trade_or_a_moved_book_resets_the_heartbeat() -> None:
    m = TickMaker()
    _book(m)
    assert m.on_message(_trade("GLD", 250.5, _at(9))) is not None
    assert m.on_message(_quote("GLD", 250.4, 250.6, _at(12), sizes=(1, 1))) is None  # 3 s
    assert m.on_message(_quote("GLD", 250.3, 250.6, _at(15))) is not None  # moved: ticks
    assert m.on_message(_quote("GLD", 250.3, 250.6, _at(24), sizes=(2, 2))) is None  # 9 s
    assert m.on_message(_quote("GLD", 250.3, 250.6, _at(25), sizes=(3, 3))) is not None


def test_each_symbol_has_its_own_heartbeat() -> None:
    m = TickMaker()
    _book(m, "GLD")
    assert m.on_message(_trade("UUP", 28.0, _at(8))) is not None
    assert m.on_message(_quote("UUP", 27.99, 28.01, _at(9))) is not None
    assert m.on_message(_quote("GLD", 250.4, 250.6, _at(11), sizes=(1, 1))) is not None
    assert m.on_message(_quote("UUP", 27.99, 28.01, _at(11), sizes=(1, 1))) is None  # 2 s


async def _collect(stream: AlpacaStream, n: int) -> list[Tick]:
    out: list[Tick] = []
    async for t in stream.ticks():
        out.append(t)
        if len(out) == n:
            await stream.close()
    return out


async def test_the_stream_authenticates_subscribes_and_yields_ticks() -> None:
    sock = FakeSocket([HELLO, AUTHED, [_trade("GLD", 250.0), _trade("UUP", 28.1)]])

    async def factory(url: str) -> FakeSocket:
        assert url == "wss://stream.data.alpaca.markets/v2/iex"
        return sock

    stream = AlpacaStream(CREDS, ["UUP", "GLD", "SLV"], socket_factory=factory)
    ticks = await _collect(stream, 2)
    assert [t.key for t in ticks] == ["US|GLD", "US|UUP"]
    assert sock.sent[0] == {"action": "auth", "key": "key", "secret": "secret"}
    assert sock.sent[1] == {
        "action": "subscribe",
        "trades": ["GLD", "SLV", "UUP"],
        "quotes": ["GLD", "SLV", "UUP"],
    }


async def test_a_drop_reconnects_with_backoff() -> None:
    socks = [
        FakeSocket([HELLO, AUTHED, [_trade("GLD", 1.0)]], fail_after=True),
        FakeSocket([HELLO, AUTHED, [_trade("GLD", 2.0)]]),
    ]
    slept: list[float] = []

    async def factory(url: str) -> FakeSocket:
        return socks.pop(0)

    async def sleep(s: float) -> None:
        slept.append(s)

    stream = AlpacaStream(CREDS, ["GLD"], socket_factory=factory, sleep=sleep)
    ticks = await _collect(stream, 2)
    assert [t.ltp for t in ticks] == [1.0, 2.0]
    assert stream.reconnects == 1
    assert slept == [1.0]


async def test_a_rejected_key_stops_the_stream() -> None:
    sock = FakeSocket([HELLO, [{"T": "error", "code": 402, "msg": "auth failed"}]])

    async def factory(url: str) -> FakeSocket:
        return sock

    stream = AlpacaStream(CREDS, ["GLD"], socket_factory=factory)
    assert [t async for t in stream.ticks()] == []
    assert stream.rejected
    assert sock.closed


async def test_snapshots_give_the_previous_close() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "data.alpaca.markets"
        assert req.headers["APCA-API-KEY-ID"] == "key"
        assert req.url.params["feed"] == "iex"
        return httpx.Response(
            200,
            json={
                "GLD": {"latestTrade": {"p": 251.0, "t": T0}, "prevDailyBar": {"c": 249.0}},
                "SLV": {},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        got = await fetch_snapshots(c, CREDS, ["GLD", "SLV"])
    assert (got["GLD"].ltp, got["GLD"].ts, got["GLD"].prev_close) == (251.0, T0_MS, 249.0)
    assert got["SLV"].prev_close is None


async def test_bars_follow_pages_and_drop_the_forming_minute() -> None:
    pages = [
        {
            "bars": {
                "GLD": [{"t": "2026-12-09T14:58:00Z", "o": 1, "h": 2, "l": 1, "c": 2, "v": 5}]
            },
            "next_page_token": "p2",
        },
        {
            "bars": {
                "GLD": [
                    {"t": "2026-12-09T14:59:00Z", "o": 2, "h": 3, "l": 2, "c": 3, "v": 6},
                    {"t": "2026-12-09T15:00:00Z", "o": 3, "h": 3, "l": 3, "c": 3, "v": 1},
                ]
            },
            "next_page_token": None,
        },
    ]

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.params["timeframe"] == "1Min"
        return httpx.Response(200, json=pages.pop(0))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        got = await fetch_minute_bars(
            c,
            CREDS,
            ["GLD"],
            start_ms=0,
            before_ms=T0_MS - 123,  # 15:00:00, forming
        )
    assert [b.close for b in got["GLD"]] == [2.0, 3.0]


def _urls_in(module_path: Path) -> list[str]:
    tree = ast.parse(module_path.read_text())
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and "://" in n.value
    ]


def test_only_market_data_hosts_are_ever_addressed() -> None:
    """Alpaca is also a broker: no trading host may appear (there is no order path)."""
    urls = [alpaca.stream_url("iex"), alpaca.SNAPSHOTS_URL, alpaca.BARS_URL]
    urls += _urls_in(Path(alpaca.__file__))
    hosts = {urlparse(u.replace("{", "").replace("}", "")).hostname for u in urls}
    hosts.discard(None)
    assert hosts <= DATA_HOSTS
    assert {"stream.data.alpaca.markets", "data.alpaca.markets"} == DATA_HOSTS
    src = Path(alpaca.__file__).read_text()
    for banned in ("api.alpaca.markets", "paper-api", "/v2/orders", "/v2/positions"):
        assert banned not in src


def test_odd_messages_are_skipped() -> None:
    m = TickMaker()
    assert m.on_message({"T": "t"}) is None  # no symbol
    assert m.on_message({"T": "t", "S": "GLD", "p": 1.0, "t": "not a time"}) is None
