"""Net volume per candle (Milestone E8): through the API, the WebSocket and a replay."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.core.clock import IST, DrivenClock, MarketClock, epoch_ms_now, ist_to_ms
from tradedisha.core.events import EventBus
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import CandleBuilder, CandleStore
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.bullion import GOLD_KEY, attach_desk, bullion_of
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.params import app_parameters
from tradedisha.testsupport.settings import FullSettings

M = 60_000


def _trades(key: str, t0: int) -> list[Tick]:
    """One minute of a future: 40 bought at the ask, 25 sold at the bid; then the next minute."""
    return [
        Tick(key=key, ts=t0, ltp=100.0, volume=1_000, bid=99.5, ask=100.0),
        Tick(key=key, ts=t0 + 1_000, ltp=100.0, volume=1_040, bid=99.5, ask=100.0),
        Tick(key=key, ts=t0 + 2_000, ltp=99.5, volume=1_065, bid=99.5, ask=100.0),
        Tick(key=key, ts=t0 + M, ltp=99.5, volume=1_065, bid=99.5, ask=100.0),
    ]


def test_volume_across_a_feed_gap_is_counted_but_not_signed() -> None:
    """After a silence the first tick's volume is every trade missed, not one trade: it
    cannot be given a side (seen in the recorded MCX gaps of 18/11/2026)."""
    b = CandleBuilder()
    t0 = 1_794_800_000_000 - 1_794_800_000_000 % M
    for t in (
        Tick(key="K", ts=t0, ltp=100.0, volume=1_000, bid=99.5, ask=100.0),
        Tick(key="K", ts=t0 + 1_000, ltp=100.0, volume=1_010, bid=99.5, ask=100.0),  # buy 10
        Tick(key="K", ts=t0 + 45_000, ltp=99.0, volume=2_910, bid=98.5, ask=99.5),  # 44 s gap
        Tick(key="K", ts=t0 + 46_000, ltp=98.5, volume=2_915, bid=98.5, ask=99.0),  # sell 5
        Tick(key="K", ts=t0 + M, ltp=98.5, volume=2_915),
    ):
        b.apply(t)
    [c] = b.closed("K")
    assert (c.volume, c.buy_volume, c.sell_volume) == (1_915, 10, 5)


def test_index_candles_carry_the_futures_net_volume(client: TestClient) -> None:
    td = app_state(client)
    fut = nse_of(td.session).resolved["NIFTY"].future.instrument_key
    # Well ahead of the synthetic feed, so its own ticks for this key arrive late and are
    # ignored; one closed minute of ours.
    t0 = (epoch_ms_now() // M + 600) * M

    def feed() -> None:
        # One call, so no synthetic tick lands between ours, and a first tick of ours just
        # before the minute: a synthetic tick before it would otherwise set the volume
        # baseline, and its volume would count in our first tick (seen as v=881).
        nse_of(td.session).candles.apply(Tick(key=fut, ts=t0 - 1, ltp=100.0, volume=1_000))
        for t in _trades(fut, t0):
            nse_of(td.session).candles.apply(t)

    assert client.portal is not None
    client.portal.call(feed)

    body = client.get("/api/candles/NIFTY?minutes=400").json()
    mine = [c for c in body["fut_candles"] if c["t"] == t0]
    assert mine == [
        {
            "t": t0,
            "o": 100.0,
            "h": 100.0,
            "l": 99.5,
            "c": 99.5,
            "v": 65,
            "synthetic": False,
            "bv": 40,
            "sv": 25,
        }
    ]
    assert all(c["bv"] is None for c in body["candles"])  # the spot index has no volume


def test_the_futures_candle_frame_carries_net_volume(client: TestClient) -> None:
    td = app_state(client)
    fut = nse_of(td.session).resolved["NIFTY"].future.instrument_key
    # Two minutes ahead: past the synthetic feed's own ticks for this key (late, so ignored)
    # yet close enough that the gap filled before it is a candle or two. Far ahead within
    # the same IST day (gaps are filled within a day) the fill sent hundreds of candle
    # frames at once and the hub dropped the test's socket as a slow client (seen before
    # 12:20 IST with 700 minutes).
    t0 = (epoch_ms_now() // M + 2) * M

    def feed() -> None:
        # one call, after a tick of ours that sets the volume baseline (see the test above)
        nse_of(td.session).candles.apply(Tick(key=fut, ts=t0 - 1, ltp=100.0, volume=1_000))
        for t in _trades(fut, t0):
            nse_of(td.session).candles.apply(t)

    assert client.portal is not None
    with client.websocket_connect("/ws") as ws:
        ws.receive_text()  # hello
        client.portal.call(feed)
        for _ in range(500):
            frame = json.loads(ws.receive_text())
            p = frame["payload"]
            if frame["type"] == "candle" and p["role"] == "fut" and p["candle"]["t"] == t0:
                break
        else:
            raise AssertionError("no fut candle frame")
    assert (p["candle"]["bv"], p["candle"]["sv"]) == (40, 25)


def test_bullion_candles_carry_net_volume(client: TestClient) -> None:
    td, _ = attach_desk(client)
    assert bullion_of(td.session).tracker is not None
    t0 = (epoch_ms_now() // M - 3) * M
    assert client.portal is not None
    for t in _trades(GOLD_KEY, t0):
        client.portal.call(td.session.tick_bus.publish, StampedTick(t, t.ts))
    (c,) = client.get("/api/bullion/GOLD/candles").json()["candles"]
    assert (c["v"], c["bv"], c["sv"]) == (65, 40, 25)


async def test_replay_rebuilds_net_volume_from_the_recorded_ticks(tmp_path: Path) -> None:
    day = date(2026, 11, 12)
    settings = FullSettings(
        _env_file=None,
        db_path=tmp_path / "t.sqlite",
        data_dir=tmp_path,
        feed_provider="replay",
        replay_speed=0,
        indices=["NIFTY"],
        strike_window=2,
    )
    conn = connect(settings.db_path)
    r = resolve_index(build_synthetic_master(day), "NIFTY", day, 25_000.0, strike_window=2)
    fut = r.future.instrument_key
    t0 = ist_to_ms(datetime(2026, 11, 12, 10, 0, tzinfo=IST))
    ticks = [Tick(key=r.spot.instrument_key, ts=t0, ltp=25_000.0), *_trades(fut, t0 + 5_000)]
    store = TickStore(conn)
    for t in ticks:
        store.add(t)
    store.flush()

    driven = DrivenClock(datetime(2026, 11, 12, 10, 0, tzinfo=IST))
    clock = MarketClock(
        market_open=settings.market_open,
        market_close=settings.market_close,
        pre_open_start=settings.pre_open_start,
        source=driven,
    )
    params = app_parameters(conn, settings)
    params.load()
    session = Session(
        settings,
        conn,
        clock,
        bus=EventBus(),
        latency=LatencyTracker(),
        params=lambda: params.params,
        driven_clock=driven,
    )
    await session.start()
    await session.feed_ended.wait()  # set when the recording ends
    await asyncio.sleep(0)
    await session.stop()

    built = CandleBuilder()
    for t in _trades(fut, t0 + 5_000):
        built.apply(t)
    stored = CandleStore(conn).read(fut, t0, t0 + 10 * M)
    assert (
        [(c.buy_volume, c.sell_volume) for c in stored]
        == [(c.buy_volume, c.sell_volume) for c in built.closed(fut)]
        == [(40, 25)]
    )
