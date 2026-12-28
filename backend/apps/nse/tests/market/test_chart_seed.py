"""After a restart the day's 10 s and 30 s bars are read back from the recorded ticks while
the app goes on: the start does not wait for them, and nothing is counted twice (spec §13.3)."""

from datetime import date
from functools import partial
from pathlib import Path

from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.session import make_session, record

DAY = date(2026, 11, 13)
SPOT = "NSE_INDEX|Nifty 50"
at = partial(ist_ms, DAY)


async def test_the_days_bars_are_read_in_beside_the_app_and_live_ticks_follow(
    tmp_path: Path,
) -> None:
    session, _ = make_session(tmp_path, at(10, 5), app="nse")
    morning = [Tick(key=SPOT, ts=at(10, 0, s), ltp=25_000.0 + s, volume=s) for s in range(0, 60, 5)]
    record(session, morning)

    await session.start()
    try:
        assert session.chart.bars("NIFTY", "10s")[0] == []  # the start did not wait for them
        # a tick meanwhile waits its turn, and is not one of the recorded ones
        session.chart.on_tick(StampedTick(Tick(key=SPOT, ts=at(10, 1, 1), ltp=25_100.0), 0))
        record(session, [Tick(key=SPOT, ts=at(10, 0, 58), ltp=1.0)])  # recorded after the start

        await session.chart_seeded()

        price, _, _ = session.chart.bars("NIFTY", "10s")
        first = [c for c in price if c.minute_ts < at(10, 1)]
        assert [c.minute_ts for c in first] == [at(10, 0, s) for s in range(0, 60, 10)]
        assert [c.close for c in first] == [25_005.0 + s for s in range(0, 60, 10)]
        assert all(c.low > 1.0 for c in first)  # what was recorded later was not read
        thirty, _, _ = session.chart.bars("NIFTY", "30s")
        assert [c.minute_ts for c in thirty][:2] == [at(10, 0), at(10, 0, 30)]
    finally:
        await session.stop()
        session.conn.close()


async def test_stopping_while_the_bars_are_read_leaves_nothing_running(tmp_path: Path) -> None:
    session, _ = make_session(tmp_path, at(10, 5), app="nse")
    record(session, [Tick(key=SPOT, ts=at(10, 0, s), ltp=25_000.0) for s in range(60)])
    await session.start()
    await session.stop()
    await session.chart_seeded()  # none left to wait for
    session.conn.close()
