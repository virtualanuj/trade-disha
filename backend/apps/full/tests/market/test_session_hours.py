"""NSE work stops at the close (enhancement 45): no index candles, chart bars or bias for
minutes outside the session, whatever reaches the socket after 15:30. Replayed, so the
market clock is the recorded day's, as it is live."""

import asyncio
from datetime import date
from functools import partial
from pathlib import Path

from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import eventually
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import write_nse_master
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session, record

DAY = date(2026, 11, 13)
SPOT = "NSE_INDEX|Nifty 50"
at = partial(ist_ms, DAY)


async def test_a_snapshot_after_the_close_makes_no_candles_bars_or_bias(tmp_path: Path) -> None:
    write_nse_master(tmp_path, DAY)
    session, _ = make_session(tmp_path, at(15, 0), feed_provider="replay")
    conn = session.conn
    closing = (
        (at(15, 27, 10), 25_100.0),
        (at(15, 28, 10), 25_110.0),
        (at(15, 29, 10), 25_120.0),
        (at(15, 29, 50), 25_125.0),
        (at(16, 40, 0), 25_125.0),  # a reconnect's snapshot, at the closing price
        (at(16, 41, 0), 25_125.0),
        (at(21, 39, 0), 25_125.0),
    )
    record(session, [Tick(key=SPOT, ts=ts, ltp=ltp) for ts, ltp in closing])

    await session.start()
    try:
        await asyncio.wait_for(session.feed_ended.wait(), timeout=5)
        # a housekeeping pass (every 0.5 s): the stale flush ran on the clock
        await eventually(
            lambda: nse_of(session).candles.current(SPOT) is None, what="the stale flush"
        )
        minutes = [c.minute_ts for c in nse_of(session).candles.closed(SPOT)]
        assert minutes == [at(15, 27), at(15, 28), at(15, 29)]
        assert nse_of(session).candles.current(SPOT) is None
        stored = conn.execute(
            "SELECT COUNT(*) FROM candles_1m WHERE key = ? AND minute_ts >= ?", (SPOT, at(15, 30))
        ).fetchone()[0]
        assert stored == 0
        evening = conn.execute(
            "SELECT COUNT(*) FROM bias_minutes WHERE idx = 'NIFTY' AND minute_ts >= ?",
            (at(15, 30),),
        ).fetchone()[0]
        assert evening == 0
        price, _, _ = session.chart.bars("NIFTY", "10s")
        assert price
        assert max(b.minute_ts for b in price) < at(15, 30)
    finally:
        await session.stop()
        conn.close()
