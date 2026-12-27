"""Fault injection on replay: a feed outage and a re-centre in one recorded session."""

from datetime import date
from functools import partial
from pathlib import Path

import pytest

from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.feed.provider import Tick
from tradedisha.core.feed.replay import ReplayProvider
from tradedisha.nse.engine import bias as bias_engine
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
        assert isinstance(session.provider, ReplayProvider)
        subscribed = session.provider._subscribed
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


async def test_no_signal_fires_on_the_minutes_an_outage_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first tick after an outage closes every minute missed, and each gets its bias. The
    feed is live again by then, so nothing but the minute's own lateness stops a signal with
    a moment inside the outage on it (spec §5.3)."""
    strong = Bias(0.9, "Bullish", 90, {}, {}, [], False)
    monkeypatch.setattr(bias_engine, "aggregate", lambda *_, **__: strong)
    session, _ = make_session(
        tmp_path, at(10, 0), app="nse", feed_provider="replay", replay_drop=["10:01:00-10:05:30"]
    )
    conn = session.conn
    r = resolve_index(build_synthetic_master(DAY), "NIFTY", DAY, 25_000.0, strike_window=2)
    atm = next(pair for pair in r.strikes if pair.strike == r.atm)
    ticks = [Tick(key=atm.ce.instrument_key, ts=at(10, 0), ltp=150.0, oi=1000, iv=0.14)]
    ticks += [
        Tick(key=r.spot.instrument_key, ts=at(10, 0) + sec * 1000, ltp=25_000.0)
        for sec in range(8 * 60 + 1)  # 10:00:00 .. 10:08:00, a tick a second
    ]
    record(session, ticks)

    await session.start()
    try:
        await session.feed_ended.wait()
        fired = [int(row["ts_fired"]) for row in conn.execute("SELECT ts_fired FROM signals")]
        biases = conn.execute("SELECT COUNT(*) FROM bias_minutes").fetchone()[0]
    finally:
        await session.stop()
        conn.close()
    assert biases >= 7  # the missed minutes' biases are kept all the same
    assert fired  # one fires once the prices are back
    assert not [t for t in fired if at(10, 1) <= t < at(10, 5, 30)]
    assert min(fired) == at(10, 6)  # at the first minute to close on time
