"""A recorded day replayed flat out through a whole session, for the replay tests."""

from __future__ import annotations

import gzip
import json
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

from tradedisha.core.clock import IST, DrivenClock
from tradedisha.core.events import EventBus
from tradedisha.core.feed.provider import Tick
from tradedisha.core.main import app_clock
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.modules import app_modules, select_app
from tradedisha.core.parameters import ParameterService
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport.mcx import mcx_records
from tradedisha.testsupport.settings import FullSettings
from tradedisha.upstox.instruments.master import mcx_master_path


async def replay_recorded(
    tmp_path: Path,
    day: date,
    *,
    nse: Sequence[Tick] = (),
    side: Sequence[Tick] = (),
    app: str = "full",
    replay_bullion: bool = False,
    replay_date: date | None = None,
) -> Session:
    """Record `nse` in `ticks` and `side` in `bullion_ticks` (the MCX instrument file for
    `day` beside them), then replay as `app` would and return the stopped session.
    `replay_date` None leaves the day to the session."""
    with gzip.open(mcx_master_path(tmp_path, day), "wt", encoding="utf-8") as fh:
        json.dump(mcx_records(), fh)
    settings = FullSettings(
        _env_file=None,
        app=app,
        db_path=tmp_path / "live.sqlite",
        data_dir=tmp_path,
        feed_provider="replay",
        replay_speed=0,
        replay_date=replay_date.isoformat() if replay_date is not None else None,
        replay_bullion=replay_bullion,
        indices=["NIFTY"],
        strike_window=2,
    )
    conn = connect(settings.db_path)
    for store, ticks in (
        (TickStore(conn), nse),
        (TickStore(conn, table="bullion_ticks"), side),
    ):
        for t in ticks:
            store.add(t)
        store.flush()
    driven = DrivenClock(datetime(2026, 12, 1, 9, 0, tzinfo=IST))
    modules = app_modules(select_app(app))
    params = ParameterService(conn, settings.params_path)
    params.load()
    session = Session(
        settings,
        conn,
        app_clock(settings, modules, driven),
        bus=EventBus(),
        latency=LatencyTracker(),
        params=lambda: params.params,
        driven_clock=driven,
        modules=modules,
    )
    await session.start()
    await session.feed_ended.wait()  # set when the recording ends
    await session.stop()
    return session
