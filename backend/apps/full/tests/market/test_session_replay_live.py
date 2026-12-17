"""A recorded live day replays against the real instruments of that day."""

import gzip
import json
from datetime import date, datetime
from pathlib import Path

from tradedisha.core.clock import IST, DrivenClock, MarketClock, ist_to_ms
from tradedisha.core.events import EventBus
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.parameters import ParameterService
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport.app import nse_of
from tradedisha.testsupport.master import nse_records
from tradedisha.testsupport.settings import FullSettings
from tradedisha.upstox.instruments.master import master_path

DAY = date(2026, 11, 13)


async def test_replay_uses_the_recorded_days_master_and_first_spot(tmp_path: Path) -> None:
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
    t0 = ist_to_ms(datetime(2026, 11, 13, 11, 30, tzinfo=IST))
    store.add(Tick(key="NSE_INDEX|Nifty 50", ts=t0, ltp=25_110.0))
    store.add(Tick(key="NSE_INDEX|Nifty 50", ts=t0 + 1000, ltp=25_400.0))
    store.flush()

    driven = DrivenClock(datetime(2026, 12, 1, 20, 0, tzinfo=IST))
    clock = MarketClock(
        market_open=settings.market_open,
        market_close=settings.market_close,
        pre_open_start=settings.pre_open_start,
        holidays=frozenset(),
        source=driven,
    )
    params = ParameterService(conn, settings.params_path)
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
        r = nse_of(session).resolved["NIFTY"]
        assert session.replay_day == DAY
        assert r.atm == 25_100
        assert r.options_expiry == date(2026, 11, 17)
        assert r.future.instrument_key.startswith("NSE_FO|4")
    finally:
        await session.stop()
        conn.close()
