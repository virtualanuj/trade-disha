"""A whole session with no app around it: the full app's markets on a database in `tmp_path`,
its clock moved by the test, and ticks recorded for it to replay."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from tradedisha.core.clock import DrivenClock, ms_to_ist
from tradedisha.core.events import EventBus
from tradedisha.core.feed.provider import Tick
from tradedisha.core.main import app_clock
from tradedisha.core.market.days import MarketDays
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.modules import app_modules, parameter_service, select_app
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore, TickTable
from tradedisha.testsupport.settings import FullSettings


def make_session(
    tmp_path: Path,
    start_ms: int,
    **settings: Any,  # noqa: ANN401 -- FullSettings' own fields, checked by it
) -> tuple[Session, DrivenClock]:
    """A session not yet started, at `start_ms` by its clock, and that clock. `settings` go
    over a NIFTY-only synthetic feed that replays flat out; `app` picks the markets."""
    defaults = {
        "_env_file": None,
        "db_path": tmp_path / "t.sqlite",
        "data_dir": tmp_path,
        "feed_provider": "synthetic",
        "replay_speed": 0,
        "indices": ["NIFTY"],
        "synthetic_shares": 0,
        "strike_window": 2,
    }
    cfg = FullSettings(**defaults | settings)
    conn = connect(cfg.db_path)
    driven = DrivenClock(ms_to_ist(start_ms))
    modules = app_modules(select_app(cfg.app))
    params = parameter_service(conn, cfg, modules)
    params.load()
    days = MarketDays(conn)
    session = Session(
        cfg,
        conn,
        app_clock(cfg, modules, driven, days),
        bus=EventBus(),
        latency=LatencyTracker(),
        params=lambda: params.params,
        driven_clock=driven,
        modules=modules,
        market_days=days,
    )
    return session, driven


def record(session: Session, ticks: Iterable[Tick], *, table: TickTable = "ticks") -> None:
    """Write ticks to the session's database, as a live day would have, for a replay."""
    store = TickStore(session.conn, table=table)
    for t in ticks:
        store.add(t)
    store.flush()


async def play_out(session: Session) -> None:
    """Start a replay, wait for its recording to end, and stop it."""
    await session.start()
    await session.feed_ended.wait()
    await session.stop()
