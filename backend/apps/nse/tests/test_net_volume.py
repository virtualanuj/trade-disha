"""Net volume per candle: through the API, the WebSocket and a replay."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import CandleBuilder, CandleStore
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.app import app_state, next_frame, read_hello
from tradedisha.testsupport.clock import M, ist_ms
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session, play_out, record
from tradedisha.testsupport.volume import minute_of_trades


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
        for t in minute_of_trades(fut, t0):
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
        for t in minute_of_trades(fut, t0):
            nse_of(td.session).candles.apply(t)

    assert client.portal is not None
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        client.portal.call(feed)
        frame = next_frame(ws, "candle", lambda p: p["role"] == "fut" and p["candle"]["t"] == t0)
    candle = frame["payload"]["candle"]
    assert (candle["bv"], candle["sv"]) == (40, 25)


async def test_replay_rebuilds_net_volume_from_the_recorded_ticks(tmp_path: Path) -> None:
    day = date(2026, 11, 12)
    t0 = ist_ms(day, 10)
    session, _ = make_session(tmp_path, t0, app="nse", feed_provider="replay")
    r = resolve_index(build_synthetic_master(day), "NIFTY", day, 25_000.0, strike_window=2)
    fut = r.future.instrument_key
    record(
        session,
        [Tick(key=r.spot.instrument_key, ts=t0, ltp=25_000.0), *minute_of_trades(fut, t0 + 5_000)],
    )
    await play_out(session)

    built = CandleBuilder()
    for t in minute_of_trades(fut, t0 + 5_000):
        built.apply(t)
    stored = CandleStore(session.conn).read(fut, t0, t0 + 10 * M)
    assert (
        [(c.buy_volume, c.sell_volume) for c in stored]
        == [(c.buy_volume, c.sell_volume) for c in built.closed(fut)]
        == [(40, 25)]
    )
