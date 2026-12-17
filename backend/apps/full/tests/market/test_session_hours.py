"""NSE work stops at the close (enhancement 45): no index candles, chart bars or bias for
minutes outside the session, whatever reaches the socket after 15:30. Replayed, so the
market clock is the recorded day's, as it is live."""

import asyncio
import gzip
import json
from datetime import date, datetime
from pathlib import Path

from tradedisha.core.clock import IST, DrivenClock, MarketClock, ist_to_ms
from tradedisha.core.events import EventBus
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport.app import eventually
from tradedisha.testsupport.master import nse_records
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.params import app_parameters
from tradedisha.testsupport.settings import FullSettings
from tradedisha.upstox.instruments.master import master_path

DAY = date(2026, 11, 13)
SPOT = "NSE_INDEX|Nifty 50"


def _ms(h: int, m: int, s: int = 0) -> int:
    return ist_to_ms(datetime(2026, 11, 13, h, m, s, tzinfo=IST))


async def test_a_snapshot_after_the_close_makes_no_candles_bars_or_bias(tmp_path: Path) -> None:
    with gzip.open(master_path(tmp_path, DAY), "wt", encoding="utf-8") as fh:
        json.dump(nse_records(), fh)
    settings = FullSettings(
        _env_file=None,
        db_path=tmp_path / "live.sqlite",
        data_dir=tmp_path,
        feed_provider="replay",
        replay_speed=0,
        indices=["NIFTY"],
        strike_window=2,
    )
    conn = connect(settings.db_path)
    store = TickStore(conn)
    for ts, ltp in (
        (_ms(15, 27, 10), 25_100.0),
        (_ms(15, 28, 10), 25_110.0),
        (_ms(15, 29, 10), 25_120.0),
        (_ms(15, 29, 50), 25_125.0),
        (_ms(16, 40, 0), 25_125.0),  # a reconnect's snapshot, at the closing price
        (_ms(16, 41, 0), 25_125.0),
        (_ms(21, 39, 0), 25_125.0),
    ):
        store.add(Tick(key=SPOT, ts=ts, ltp=ltp))
    store.flush()

    driven = DrivenClock(datetime(2026, 11, 13, 15, 0, tzinfo=IST))
    clock = MarketClock(
        market_open=settings.market_open,
        market_close=settings.market_close,
        pre_open_start=settings.pre_open_start,
        holidays=frozenset(),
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
    try:
        await asyncio.wait_for(session.feed_ended.wait(), timeout=5)
        # a housekeeping pass (every 0.5 s): the stale flush ran on the clock
        await eventually(
            lambda: nse_of(session).candles.current(SPOT) is None, what="the stale flush"
        )
        minutes = [c.minute_ts for c in nse_of(session).candles.closed(SPOT)]
        assert minutes == [_ms(15, 27), _ms(15, 28), _ms(15, 29)]
        assert nse_of(session).candles.current(SPOT) is None
        stored = conn.execute(
            "SELECT COUNT(*) FROM candles_1m WHERE key = ? AND minute_ts >= ?", (SPOT, _ms(15, 30))
        ).fetchone()[0]
        assert stored == 0
        evening = conn.execute(
            "SELECT COUNT(*) FROM bias_minutes WHERE idx = 'NIFTY' AND minute_ts >= ?",
            (_ms(15, 30),),
        ).fetchone()[0]
        assert evening == 0
        price, _, _ = session.chart.bars("NIFTY", "10s")
        assert price
        assert max(b.minute_ts for b in price) < _ms(15, 30)
    finally:
        await session.stop()
        conn.close()
