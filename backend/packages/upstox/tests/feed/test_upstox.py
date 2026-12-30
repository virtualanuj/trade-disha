"""The Upstox adapter: protobuf decoding, subscribe requests, reconnection."""

import asyncio
import json
from collections.abc import AsyncIterator

import httpx
import pytest

from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.feed.provider import Tick
from tradedisha.upstox.feed.client import (
    UpstoxProvider,
    decode,
    fetch_ltp,
    fetch_news,
)
from tradedisha.upstox.feed.proto import MarketDataFeed_pb2 as pb

NOW = 1_794_548_100_000


def _message() -> pb.FeedResponse:
    msg = pb.FeedResponse(type=pb.live_feed, currentTs=NOW)
    msg.feeds["NSE_INDEX|Nifty 50"].fullFeed.indexFF.ltpc.CopyFrom(
        pb.LTPC(ltp=25_010.5, ltt=NOW - 400, cp=24_950.0)
    )
    opt = msg.feeds["NSE_FO|41001"].fullFeed.marketFF
    opt.ltpc.CopyFrom(pb.LTPC(ltp=120.5, ltt=NOW - 90_000, ltq=75, cp=131.0))
    opt.marketLevel.bidAskQuote.add(bidQ=65, bidP=120.4, askQ=130, askP=120.6)
    opt.marketLevel.bidAskQuote.add(bidQ=65, bidP=120.3, askQ=130, askP=120.7)
    opt.optionGreeks.CopyFrom(
        pb.OptionGreeks(delta=-0.42, gamma=0.0013, theta=-11.34, vega=12.09, rho=-1.91)
    )
    opt.vtt = 9_000
    opt.oi = 1_234_500.0
    opt.iv = 0.1375
    opt.atp = 118.25
    opt.tbq = 40_000.0
    opt.tsq = 55_000.0
    return msg


def test_a_share_keeps_the_books_levels() -> None:
    msg = pb.FeedResponse(type=pb.live_feed, currentTs=NOW)
    share = msg.feeds["NSE_EQ|INE002A01018"].fullFeed.marketFF
    share.ltpc.CopyFrom(pb.LTPC(ltp=2_950.0, ltt=NOW, ltq=5, cp=2_940.0))
    share.marketLevel.bidAskQuote.add(bidQ=120, bidP=2_949.9, askQ=80, askP=2_950.1)
    share.marketLevel.bidAskQuote.add(bidQ=45, bidP=2_949.8)  # nobody offers a second level

    (tick,) = decode(msg)

    assert tick.depth == ((2_949.9, 120, 2_950.1, 80), (2_949.8, 45, 0.0, 0))
    assert (tick.bid, tick.ask, tick.bid_qty5, tick.ask_qty5) == (2_949.9, 2_950.1, 165, 80)


def test_a_share_in_an_auction_has_the_price_it_would_trade_at() -> None:
    """The feed gives the indicative price in either of two places, and none once it is over."""
    msg = pb.FeedResponse(type=pb.live_feed, currentTs=NOW)
    first, second, over = (msg.feeds[f"NSE_EQ|INE{n}"].fullFeed.marketFF for n in "123")
    first.CopyFrom(pb.MarketFullFeed(iep=2_452.0, ieq=125_000, rp=2_440.0))
    second.CopyFrom(pb.MarketFullFeed(ieq=0))
    second.ltpc.iep.value = 101.5
    for m in (first, second, over):
        m.ltpc.ltp = 2_450.5
    got = {t.key[-1]: (t.ltp, t.iep, t.ieq, t.ref_price) for t in decode(msg)}
    assert got == {
        "1": (2_450.5, 2_452.0, 125_000, 2_440.0),
        "2": (2_450.5, 101.5, None, None),
        "3": (2_450.5, None, None, None),
    }


def test_decode_index_and_option() -> None:
    by_key = {t.key: t for t in decode(_message())}

    assert by_key["NSE_INDEX|Nifty 50"] == Tick(
        key="NSE_INDEX|Nifty 50", ts=NOW, ltp=25_010.5, close_prev=24_950.0
    )
    assert by_key["NSE_FO|41001"] == Tick(
        key="NSE_FO|41001",
        ts=NOW,  # feed time, not the 90-second-old last trade
        ltp=120.5,
        volume=9_000,
        oi=1_234_500,
        bid=120.4,
        ask=120.6,
        iv=0.1375,
        delta=-0.42,
        gamma=0.0013,
        theta=-11.34,
        vega=12.09,
        rho=-1.91,
        close_prev=131.0,
        bid_qty=65,
        ask_qty=130,
        bid_qty5=130,  # both levels of the book added up
        ask_qty5=260,
        tbq=40_000,
        tsq=55_000,
        atp=118.25,
        ltq=75,
    )


def test_decode_first_level_feed_has_only_the_best_level_quantities() -> None:
    msg = pb.FeedResponse(type=pb.live_feed, currentTs=NOW)
    g = msg.feeds["NSE_FO|7"].firstLevelWithGreeks
    g.ltpc.CopyFrom(pb.LTPC(ltp=50.0, ltq=25))
    g.firstDepth.CopyFrom(pb.Quote(bidQ=100, bidP=49.9, askQ=200, askP=50.1))

    (tick,) = decode(msg)

    assert tick == Tick(
        key="NSE_FO|7", ts=NOW, ltp=50.0, bid=49.9, ask=50.1, bid_qty=100, ask_qty=200, ltq=25
    )


def test_decode_reads_the_day_candle_and_not_the_minute_one() -> None:
    msg = pb.FeedResponse(type=pb.live_feed, currentTs=NOW)
    m = msg.feeds["MCX_FO|495213"].fullFeed.marketFF
    m.ltpc.ltp = 134914.0
    m.marketOHLC.ohlc.add(interval="I1", open=1.0, high=2.0, low=0.5, close=1.5)
    m.marketOHLC.ohlc.add(interval="1d", open=135853.0, high=136055.0, low=134385.0)

    (tick,) = decode(msg)

    assert (tick.day_open, tick.day_high, tick.day_low) == (135853.0, 136055.0, 134385.0)


def test_decode_treats_proto_zeros_as_unchanged_and_skips_priceless_feeds() -> None:
    msg = pb.FeedResponse(type=pb.live_feed, currentTs=NOW)
    msg.feeds["NSE_FO|1"].fullFeed.marketFF.ltpc.ltp = 10.0
    msg.feeds["NSE_FO|2"].fullFeed.marketFF.oi = 5.0  # no price at all

    ticks = decode(msg)

    assert ticks == [Tick(key="NSE_FO|1", ts=NOW, ltp=10.0)]


def test_a_greek_rounded_to_zero_is_a_value_when_the_others_are_sent() -> None:
    """Upstox rounds to four decimals, so a silver option's gamma can be 0.0: not "unchanged"."""
    msg = pb.FeedResponse(type=pb.live_feed, currentTs=NOW)
    m = msg.feeds["MCX_FO|590695"].fullFeed.marketFF
    m.ltpc.ltp = 213.5
    m.optionGreeks.CopyFrom(pb.OptionGreeks(delta=0.0945, theta=-90.0788, vega=28.1363, rho=1.74))

    (tick,) = decode(msg)

    assert (tick.gamma, tick.theta, tick.vega, tick.rho) == (0.0, -90.0788, 28.1363, 1.74)


def test_decode_ignores_market_status_messages() -> None:
    assert decode(pb.FeedResponse(type=pb.market_info, currentTs=NOW)) == []


class FakeSocket:
    """Yields queued frames, then drops the connection."""

    def __init__(self, frames: list[bytes]) -> None:
        self.frames = frames
        self.sent: list[dict[str, object]] = []
        self.closed = False

    async def send(self, message: bytes) -> None:
        self.sent.append(json.loads(message))

    async def close(self) -> None:
        self.closed = True

    async def __aiter__(self) -> AsyncIterator[str | bytes]:
        for f in self.frames:
            yield f
        raise ConnectionError("dropped")


class HeldSocket(FakeSocket):
    """Stays open, sending nothing, until closed: a quiet live feed."""

    def __init__(self) -> None:
        super().__init__([])
        self._shut = asyncio.Event()

    async def close(self) -> None:
        await super().close()
        self._shut.set()

    async def __aiter__(self) -> AsyncIterator[str | bytes]:
        await self._shut.wait()
        for f in self.frames:  # none; keeps this an async generator
            yield f
        raise ConnectionError("closed")


def _authorize(status: int = 200) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer tok"
        if status != 200:
            return httpx.Response(status, json={})
        return httpx.Response(200, json={"data": {"authorized_redirect_uri": "wss://feed/x"}})

    return httpx.MockTransport(handle)


async def _no_sleep(_: float) -> None:
    await asyncio.sleep(0)


async def test_subscribes_in_full_mode_and_resubscribes_after_a_drop() -> None:
    frame = _message().SerializeToString()
    sockets = [FakeSocket([frame]), FakeSocket([frame])]
    opened: list[str] = []

    async def factory(url: str) -> FakeSocket:
        opened.append(url)
        return sockets[len(opened) - 1]

    p = UpstoxProvider(
        token=lambda: "tok", transport=_authorize(), socket_factory=factory, sleep=_no_sleep
    )
    await p.connect()
    assert p.health().state == "connected"
    await p.subscribe(["NSE_INDEX|Nifty 50", "NSE_FO|41001"])

    seen: list[Tick] = []
    async for t in p.ticks():
        seen.append(t)
        if len(seen) == 4:
            break
    await p.close()

    assert opened == ["wss://feed/x", "wss://feed/x"]
    first = sockets[0].sent[0]
    assert first["method"] == "sub"
    assert first["data"] == {
        "mode": "full",
        "instrumentKeys": ["NSE_INDEX|Nifty 50", "NSE_FO|41001"],
    }
    assert sockets[1].sent[0]["data"] == {
        "mode": "full",
        "instrumentKeys": ["NSE_FO|41001", "NSE_INDEX|Nifty 50"],
    }
    h = p.health()
    assert (h.reconnects, h.subscribed, h.last_tick_ts, h.state) == (1, 2, NOW, "disconnected")
    assert sockets[1].closed


async def test_a_socket_dropped_for_a_frame_that_cannot_be_read_is_closed() -> None:
    """Upstox allows two sockets an account: one left open behind a new one would use up both."""
    frame = _message().SerializeToString()
    sockets = [FakeSocket([b"\xff\xff\xff not a feed message"]), FakeSocket([frame])]

    async def factory(_: str) -> FakeSocket:
        return sockets[1] if sockets[0].sent else sockets[0]

    p = UpstoxProvider(
        token=lambda: "tok", transport=_authorize(), socket_factory=factory, sleep=_no_sleep
    )
    await p.connect()
    await p.subscribe(["NSE_INDEX|Nifty 50"])
    async for _ in p.ticks():
        break
    assert sockets[0].closed
    await p.close()


async def test_a_feed_that_opens_and_drops_with_no_price_is_retried_more_and_more_slowly() -> None:
    """Upstox greets each socket with the market's status: that alone is not prices flowing,
    so the wait before the next try keeps growing."""
    status = pb.FeedResponse(type=pb.market_info, currentTs=NOW).SerializeToString()
    opened = 0
    sleeps: list[float] = []

    async def factory(_: str) -> FakeSocket:
        nonlocal opened
        opened += 1
        if opened > 4:  # enough seen: the test is over
            await p.close()
        return FakeSocket([status])

    async def sleep(s: float) -> None:
        sleeps.append(s)

    p = UpstoxProvider(
        token=lambda: "tok", transport=_authorize(), socket_factory=factory, sleep=sleep
    )
    await p.connect()
    assert [t async for t in p.ticks()] == []
    assert sleeps[:3] == [1.0, 2.0, 4.0]


async def test_a_drop_is_logged_with_what_the_error_said(caplog: pytest.LogCaptureFixture) -> None:
    frame = _message().SerializeToString()
    sockets = [FakeSocket([frame])]

    async def factory(_: str) -> FakeSocket:
        if not sockets:
            await p.close()
            raise ConnectionError("no route to the feed")
        return sockets.pop()

    p = UpstoxProvider(
        token=lambda: "tok", transport=_authorize(), socket_factory=factory, sleep=_no_sleep
    )
    await p.connect()
    with caplog.at_level("WARNING", logger="tradedisha.upstox"):
        assert len([t async for t in p.ticks()]) == 2
    assert "Upstox feed dropped: ConnectionError: dropped" in caplog.text
    assert "Upstox feed connect failed: ConnectionError: no route to the feed" in caplog.text


async def test_unsubscribe_sends_only_known_keys() -> None:
    sock = FakeSocket([])

    async def factory(_: str) -> FakeSocket:
        return sock

    p = UpstoxProvider(token=lambda: "tok", transport=_authorize(), socket_factory=factory)
    await p.connect()
    await p.subscribe(["A", "B"])
    await p.unsubscribe(["B", "C"])

    assert sock.sent[1]["method"] == "unsub"
    assert sock.sent[1]["data"] == {"mode": "full", "instrumentKeys": ["B"]}
    assert p.health().subscribed == 1


async def test_rejected_token_reports_unauthorized_and_stays_disconnected() -> None:
    told: list[bool] = []

    async def on_unauthorized() -> None:
        told.append(True)

    async def factory(_: str) -> FakeSocket:
        raise AssertionError("must not connect without authorisation")

    p = UpstoxProvider(
        token=lambda: "tok",
        on_unauthorized=on_unauthorized,
        transport=_authorize(401),
        socket_factory=factory,
    )
    await p.connect()

    assert told == [True]
    assert p.health().state == "disconnected"


async def test_a_refusal_of_a_token_no_longer_in_force_is_not_reported() -> None:
    """The trader switched logins while the old token's answer was on its way: the login now
    in force was not the one refused."""
    token = ["old"]
    told: list[bool] = []

    async def on_unauthorized() -> None:
        told.append(True)

    def refuse(_: httpx.Request) -> httpx.Response:
        token[0] = "new"
        return httpx.Response(401, json={})

    p = UpstoxProvider(
        token=lambda: token[0],
        on_unauthorized=on_unauthorized,
        transport=httpx.MockTransport(refuse),
    )
    await p.connect()

    assert told == []
    assert p.health().state == "disconnected"


async def test_no_token_means_no_connection_attempt() -> None:
    async def factory(_: str) -> FakeSocket:
        raise AssertionError("must not connect without a token")

    p = UpstoxProvider(token=lambda: None, socket_factory=factory)
    await p.connect()
    assert p.health().state == "disconnected"


async def test_fetch_ltp_maps_prices_back_to_instrument_keys() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.params["instrument_key"] == "NSE_INDEX|Nifty 50,NSE_INDEX|India VIX"
        return httpx.Response(
            200,
            json={
                "data": {
                    "NSE_INDEX:Nifty 50": {
                        "last_price": 25_010.5,
                        "instrument_token": "NSE_INDEX|Nifty 50",
                    },
                    "NSE_INDEX:India VIX": {"last_price": 14_100},
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        out = await fetch_ltp(client, "tok", ["NSE_INDEX|Nifty 50", "NSE_INDEX|India VIX"])

    assert out == {"NSE_INDEX|Nifty 50": 25_010.5, "NSE_INDEX|India VIX": 14_100.0}


async def test_fetch_ltp_raises_unauthorized_on_401() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(401, json={}))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(LoginNeededError):
            await fetch_ltp(client, "tok", ["NSE_INDEX|Nifty 50"])


# -- news (spec §11) ---------------------------------------------------------------


def _news_page(page: int, total_pages: int | None, items: dict[str, list[object]]) -> object:
    meta = (
        None if total_pages is None else {"page": {"page_number": page, "total_pages": total_pages}}
    )
    return {"status": "success", "data": items, "metadata": meta}


async def test_fetch_news_asks_for_the_keys_and_merges_every_page() -> None:
    pages: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        p = request.url.params
        assert request.headers["authorization"] == "Bearer tok"
        assert p["category"] == "instrument_keys"
        assert p["instrument_keys"] == "NSE_EQ|A,NSE_EQ|B"
        assert p["page_size"] == "100"
        pages.append(p["page_number"])
        page = int(p["page_number"])
        return httpx.Response(200, json=_news_page(page, 2, {"NSE_EQ|A": [{"heading": str(page)}]}))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        out = await fetch_news(client, "tok", ["NSE_EQ|A", "NSE_EQ|B"])

    assert pages == ["1", "2"]
    assert out == {"NSE_EQ|A": [{"heading": "1"}, {"heading": "2"}]}


async def test_fetch_news_stops_at_100_pages() -> None:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_news_page(calls, 500, {}))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        await fetch_news(client, "tok", ["NSE_EQ|A"])
    assert calls == 100


async def test_fetch_news_with_no_data_or_metadata_is_empty_after_one_request() -> None:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"status": "success", "data": None})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        assert await fetch_news(client, "tok", ["NSE_EQ|A"]) == {}
    assert calls == 1


async def test_fetch_news_401_is_unauthorized_and_500_raises() -> None:
    for status, exc in ((401, LoginNeededError), (500, httpx.HTTPStatusError)):
        transport = httpx.MockTransport(lambda _, s=status: httpx.Response(s, json={}))
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(exc):
                await fetch_news(client, "tok", ["NSE_EQ|A"])


async def test_drop_waits_for_a_new_login_then_reconnects_and_resubscribes() -> None:
    token: list[str | None] = ["tok"]
    sockets: list[HeldSocket] = []
    sleeps: list[float] = []
    reopened = asyncio.Event()

    async def factory(_: str) -> HeldSocket:
        sockets.append(HeldSocket())
        if len(sockets) == 2:
            reopened.set()
        return sockets[-1]

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 5:  # the trader logs in again while the provider waits
            token[0] = "tok"
        await asyncio.sleep(0)

    p = UpstoxProvider(
        token=lambda: token[0], transport=_authorize(), socket_factory=factory, sleep=sleep
    )
    await p.connect()
    await p.subscribe(["A"])
    pump = asyncio.create_task(anext(p.ticks(), None))
    await asyncio.sleep(0)

    token[0] = None
    await p.drop()
    assert sockets[0].closed
    await asyncio.wait_for(reopened.wait(), timeout=1)
    assert p.health().state == "connected"

    await p.close()
    await pump
    assert set(sleeps[:5]) == {1.0}  # waiting for a login does not back off
    assert sockets[1].sent[0]["data"] == {"mode": "full", "instrumentKeys": ["A"]}


async def test_a_logout_during_the_handshake_discards_the_new_socket() -> None:
    """Logout while a reconnect waits on the handshake: the socket it then gets, opened with
    the old token, is closed, not installed (ticks would otherwise flow, logged out)."""
    token: list[str | None] = ["tok"]
    sock = HeldSocket()
    handshake, released = asyncio.Event(), asyncio.Event()

    async def factory(_: str) -> HeldSocket:
        handshake.set()
        await released.wait()
        return sock

    p = UpstoxProvider(token=lambda: token[0], transport=_authorize(), socket_factory=factory)
    p._subscribed = {"A"}
    opening = asyncio.create_task(p.connect())
    await asyncio.wait_for(handshake.wait(), timeout=1)

    token[0] = None  # the trader logs out
    await p.drop()
    released.set()
    await opening

    assert p._ws is None
    assert p.health().state == "disconnected"
    assert sock.closed
    assert sock.sent == []  # no subscribe on a socket that was thrown away
