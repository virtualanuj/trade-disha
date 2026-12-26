"""WebSocket contract: hello snapshot, then tick frames with latency stamps."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.api.frames import Throttle
from tradedisha.core.api.ws import SLOW_CLIENT_LIMIT
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.events import CandlesRepaired
from tradedisha.core.market.news import Headline
from tradedisha.nse.market.flow import FlowReading
from tradedisha.testsupport.app import app_state, feed_session, next_frame, read_hello, ws_hub
from tradedisha.testsupport.nse import nse_frames, wait_for_chain


def test_hello_then_ticks(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
        assert hello["payload"]["health"]["feed"]["provider"] == "synthetic"
        assert [i["index"] for i in hello["payload"]["instruments"]] == ["NIFTY"]
        assert len(hello["payload"]["prices"]) == 1
        assert isinstance(hello["payload"]["flow"], list)

        nifty = next_frame(ws, "tick")
        assert nifty["payload"]["index"] == "NIFTY"
        assert nifty["t_in"] is not None
        assert nifty["t_out"] >= nifty["t_in"]
        prices = (nifty["payload"]["spot_ltp"], nifty["payload"]["fut_ltp"])
        assert any(p is not None for p in prices)  # whichever leg ticked first

        ws.send_text('{"type":"ping"}')
        next_frame(ws, "pong")


def test_a_ping_is_answered_however_it_is_spaced_and_junk_is_ignored(client: TestClient) -> None:
    """The pong goes through the page's queue, the one writer of its socket."""
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        ws.send_text("not json")
        ws.send_text('["a list"]')
        ws.send_text('{ "type": "ping" }')
        next_frame(ws, "pong")


def test_hello_carries_news_needing_login_on_synthetic(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
    news = hello["payload"]["news"]
    assert (news["status"], news["error"], news["fetched_at"], news["items"]) == (
        "needs_login",
        None,
        None,
        [],
    )
    # the shipped stock list, so the page can colour each chip by its index
    assert news["stock_indices"]["SBIN"] == ["NIFTY"]
    assert news["stock_indices"]["ITC"] == ["NIFTY"]


def test_news_change_is_pushed(client: TestClient) -> None:
    td = app_state(client)
    item = Headline("Market wrap", "Nifty up", "https://x/1", 1_700_000_000_000, ("SBIN", "ITC"))
    assert client.portal is not None
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        client.portal.call(td.news._update, "ok", [item], None)
        frame = next_frame(ws, "news")
    assert frame["payload"]["status"] == "ok"
    assert frame["payload"]["items"] == [
        {
            "heading": "Market wrap",
            "summary": "Nifty up",
            "link": "https://x/1",
            "published_ts": 1_700_000_000_000,
            "symbols": ["SBIN", "ITC"],
        }
    ]


def test_a_bias_frame_carries_the_gate_of_its_own_minute(client: TestClient) -> None:
    """The hub listens to the bias before the signal engines do; the frame's gates must still
    be the ones this minute's evaluation set, not the previous minute's."""
    wait_for_chain(client)
    s = feed_session(client)
    bias = Bias(0.8, "Bullish", 80, {}, {}, [], False)

    def close_a_minute() -> int:
        minute_ts = s.clock.now_ms() - 60_000  # it closes now: nothing fires on one closed late
        overlay = OverlayPoint(minute_ts, None, None, None, None, 0)
        s.on_bias(BiasComputed("NIFTY", minute_ts, bias, overlay))  # every bias listener
        return minute_ts

    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        assert client.portal is not None
        minute_ts = client.portal.call(close_a_minute)  # on the loop
        frame = next_frame(ws, "bias", lambda p: p["bias"]["strength"] == 80)
    gate = next(g for g in frame["payload"]["gates"] if g["index"] == "NIFTY")
    assert (gate["minute_ts"], gate["fired"]) == (minute_ts, True)


def test_every_frame_carries_the_market_clock(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In replay the market clock is the recorded day's; the page shows times from it."""
    replayed = 1_795_000_000_000  # some minute of an earlier day
    td = app_state(client)
    monkeypatch.setattr(td.clock, "now_ms", lambda: replayed)
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
        tick = next_frame(ws, "tick")
    assert hello["t_mkt"] == replayed
    assert tick["t_mkt"] == replayed
    assert tick["ts"] != replayed  # `ts` stays the wall-clock send time


# -- review fixes (10/12/2026) -----------------------------------------------------------


def test_the_pusher_survives_an_index_the_session_no_longer_has(client: TestClient) -> None:
    """A price or chain queued by a session since replaced must not end
    the pusher: it had no guard, so no page got another frame until a restart."""
    hub = ws_hub(client)
    assert client.portal is not None

    def queue_ghosts() -> None:
        nse_frames(hub)._dirty["GONE"] = epoch_ms_now()
        nse_frames(hub)._chain_dirty["GONE"] = epoch_ms_now()

    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        client.portal.call(queue_ghosts)
        client.portal.call(asyncio.sleep, 0.1)  # several pusher passes
        assert hub._task is not None
        assert not hub._task.done()
        next_frame(ws, "tick")


def test_flow_queued_while_no_page_is_open_is_not_sent_later(client: TestClient) -> None:
    """With nobody connected, the next hello carries the flow: a reading queued meanwhile
    (yesterday's, across a new-day login) must not follow that hello."""
    hub = ws_hub(client)
    assert client.portal is not None
    # an index no tracker of this session writes, so only the drop can clear it
    stale = FlowReading(
        index="FINNIFTY", ts=1, score=0.9, fut_book=None, fut_trades=None, options=None
    )
    client.portal.call(nse_frames(hub)._flow_pending.__setitem__, "FINNIFTY", stale)
    client.portal.call(asyncio.sleep, 0.1)  # pusher passes with no page open
    assert "FINNIFTY" not in nse_frames(hub)._flow_pending


def test_repaired_candles_send_every_page_a_fresh_hello(client: TestClient) -> None:
    """A feed gap's minutes were put in; the page reloads its candles from a hello."""
    td = app_state(client)
    assert client.portal is not None
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        client.portal.call(td.events.publish, CandlesRepaired("nse"))
        frame = next_frame(ws, "hello")
    assert "candles" in frame["payload"]


@pytest.mark.parametrize(
    ("queued", "sent"),
    [(SLOW_CLIENT_LIMIT, "news"), (SLOW_CLIENT_LIMIT + 1, "hello")],
)
def test_more_frames_at_once_than_a_page_may_have_waiting_go_as_one_hello(
    client: TestClient, queued: int, sent: str
) -> None:
    """The bars carried over hours of silence (a Mac asleep) come all at once. Sent one by one
    they would close every page's socket as too slow, to come back for the same `hello`."""
    hub = ws_hub(client)
    out: list[str] = []

    def burst() -> None:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(hub, "_queue", lambda _, frame: out.append(json.loads(frame)["type"]))
            frame = hub.frame("news", {}, t_src=None, t_in=None)
            hub._immediate[:] = [frame] * queued
            th = Throttle(tick_ms=250.0, chain_ms=1000.0)
            hub._push_pass(th, epoch_ms_now())

    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        assert client.portal is not None
        client.portal.call(burst)
    assert out.count("hello") == (sent == "hello")
    assert out.count("news") == (queued if sent == "news" else 0)
    assert not hub._immediate
