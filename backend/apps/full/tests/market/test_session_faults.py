"""Fault injection on replay: a feed outage and a re-centre in one recorded session."""

from datetime import date, datetime
from pathlib import Path

from tradedisha.core.clock import IST, DrivenClock, MarketClock
from tradedisha.core.events import EventBus
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session, parse_drop_ranges
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.app import eventually
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.params import app_parameters
from tradedisha.testsupport.settings import FullSettings

DAY = date(2026, 11, 12)


def at(h: int, m: int, s: int = 0) -> int:
    return ist_ms(DAY, h, m, s)


def test_drop_ranges_are_read_as_ist_times_on_the_replay_day() -> None:
    assert parse_drop_ranges(["10:01:00-10:01:30", "11:00-11:05"], DAY) == [
        (at(10, 1), at(10, 1, 30)),
        (at(11, 0), at(11, 5)),
    ]


async def test_replayed_outage_is_logged_and_recentre_resubscribes(tmp_path: Path) -> None:
    settings = FullSettings(
        _env_file=None,
        db_path=tmp_path / "t.sqlite",
        data_dir=tmp_path,
        feed_provider="replay",
        replay_speed=0,
        replay_drop=["10:01:00-10:01:30"],
        indices=["NIFTY"],
        strike_window=2,
    )
    conn = connect(settings.db_path)
    master = build_synthetic_master(DAY)
    before = resolve_index(master, "NIFTY", DAY, 25_000.0, strike_window=2)
    spot = before.spot.instrument_key
    store = TickStore(conn)
    for sec in range(181):  # 10:00:00 .. 10:03:00, one spot tick a second
        price = 25_000.0 if sec < 120 else 25_160.0  # jumps three strikes at 10:02
        store.add(Tick(key=spot, ts=at(10, 0) + sec * 1000, ltp=price))
    store.flush()

    driven = DrivenClock(datetime(DAY.year, DAY.month, DAY.day, 10, 0, tzinfo=IST))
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
    try:
        await session.feed_ended.wait()  # set when the recording ends
        after = nse_of(session).resolved["NIFTY"]
        assert session.provider is not None
        subscribed = session.provider._subscribed  # type: ignore[attr-defined]
        # the queued re-subscribe is applied in a task of its own
        await eventually(lambda: set(after.option_keys) <= subscribed, what="the re-subscribe")

        # the outage: ticks from 10:01:00 to 10:01:29 never arrived
        assert nse_of(session).last_gap == (at(10, 0, 59), at(10, 1, 30))
        events = {r["kind"]: r["detail"] for r in conn.execute("SELECT * FROM feed_events")}
        assert events["feed_gap"] == "gap_ms=31000"
        sources = {r["kind"]: r["source"] for r in conn.execute("SELECT * FROM feed_events")}
        # each event names the package that wrote it: the session's own are core's
        assert sources["feed_gap"] == "nse"
        assert sources["recentre"] == "nse"  # NIFTY asked for it
        assert sources["session_start"] == "core"

        # the re-centre: window moved with the spot and the provider follows it
        assert (before.atm, after.atm) == (25_000, 25_150)
        assert events["recentre"].startswith("NIFTY +")
        assert not (set(before.option_keys) - set(after.option_keys)) & subscribed
    finally:
        await session.stop()
        conn.close()
