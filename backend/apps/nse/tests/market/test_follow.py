"""A replay that follows another app's recording (`replay_follow`, spec §6.3): today, as that
app records it, with nothing written there or recorded here."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport.app import eventually
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.session import make_session

SPOT = "NSE_INDEX|Nifty 50"


async def test_a_session_follows_another_apps_ticks(tmp_path: Path) -> None:
    now = epoch_ms_now()
    today = ms_to_ist(now).date()
    (tmp_path / "live").mkdir()
    live = connect(tmp_path / "live" / "live.sqlite")  # the other app, going on
    ticks = TickStore(live)
    ticks.add(Tick(key=SPOT, ts=ist_ms(today, 0, 0, 1), ltp=25_000.0))
    ticks.flush()
    session, _ = make_session(
        tmp_path,
        now,
        app="nse",
        feed_provider="replay",
        replay_follow=tmp_path / "live" / "live.sqlite",
        replay_speed=1,
        replay_date=(today - timedelta(days=9)).isoformat(),  # not looked at: it is today's
    )
    seen: list[float] = []
    session.tick_bus.subscribe(lambda st: seen.append(st.tick.ltp))

    await session.start()
    try:
        await eventually(lambda: seen == [25_000.0])
        ticks.add(Tick(key=SPOT, ts=epoch_ms_now(), ltp=25_001.0))
        ticks.flush()
        await eventually(lambda: seen == [25_000.0, 25_001.0])

        assert session.recorded_day() == today
        assert session.recorded_ticks("ticks").count() == 2  # where the ticks are
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            session.tick_store._conn.execute("DELETE FROM ticks")
    finally:
        await session.stop()

    assert TickStore(session.conn).count() == 0  # none recorded here
    assert TickStore(live).count() == 2
    live.close()


def test_a_recording_that_is_not_there_is_said(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="no database at"):
        make_session(
            tmp_path,
            epoch_ms_now(),
            app="nse",
            feed_provider="replay",
            replay_follow=tmp_path / "none.sqlite",
        )
