"""Fault injection on replay: a feed outage and a re-centre in one recorded session."""

from datetime import date
from functools import partial
from pathlib import Path

from tradedisha.core.feed.provider import Tick
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.app import eventually
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session, record

DAY = date(2026, 11, 12)
at = partial(ist_ms, DAY)


async def test_replayed_outage_is_logged_and_recentre_resubscribes(tmp_path: Path) -> None:
    session, _ = make_session(
        tmp_path, at(10, 0), app="nse", feed_provider="replay", replay_drop=["10:01:00-10:01:30"]
    )
    conn = session.conn
    master = build_synthetic_master(DAY)
    before = resolve_index(master, "NIFTY", DAY, 25_000.0, strike_window=2)
    spot = before.spot.instrument_key
    record(  # 10:00:00 .. 10:03:00, one spot tick a second; it jumps three strikes at 10:02
        session,
        [
            Tick(key=spot, ts=at(10, 0) + sec * 1000, ltp=25_000.0 if sec < 120 else 25_160.0)
            for sec in range(181)
        ],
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
