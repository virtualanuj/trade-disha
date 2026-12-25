"""After a live gap ends, the session repairs the carried-forward minutes, stores
them, logs `gap_backfill` and tells the pages (`CandlesRepaired`)."""

from pathlib import Path

import pytest

from tradedisha.core.events import CandlesRepaired
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.market.candles import CandleStore
from tradedisha.core.market.session import Session
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.testsupport.gaps import DAY, at, session_with_minutes
from tradedisha.testsupport.nse import nse_of


class _Connected:
    def health(self) -> FeedHealth:
        return FeedHealth("connected", None, 0, 0, "upstox")


async def test_an_nse_gap_is_repaired_stored_and_announced(tmp_path: Path) -> None:
    session, driven, asked = session_with_minutes(tmp_path, "nse")
    master = build_synthetic_master(DAY)
    r = resolve_index(master, "NIFTY", DAY, 25_000.0, strike_window=2)
    nse_of(session).resolved = {"NIFTY": r}
    session.health = _Connected().health  # type: ignore[method-assign]
    spot = r.spot.instrument_key
    announced: list[str] = []
    session.events.subscribe(CandlesRepaired, lambda e: announced.append(e.market))

    def tick(ts: int) -> None:
        driven.set_ms(ts)
        st = StampedTick(Tick(key=spot, ts=ts, ltp=25_000.0), ts)
        session.tick_bus.publish(st)
        nse_of(session)._apply_candles(st)

    tick(at(10, 0, 5))
    nse_of(session).track_gaps()  # live
    driven.set_ms(at(10, 0, 30))
    nse_of(session).track_gaps()  # the gap starts (last tick 10:00:05)
    assert nse_of(session).gap_since == at(10, 0, 5)
    tick(at(10, 4, 10))  # back: 10:01 to 10:03 carried forward
    nse_of(session).track_gaps()  # the gap ends
    await session.gap_repairs.idle()

    assert any(spot in a for a in asked)
    closed = nse_of(session).candles.closed(spot)
    assert [(c.minute_ts, c.synthetic) for c in closed] == [
        (at(10, 0), False),
        (at(10, 1), False),
        (at(10, 2), False),
        (at(10, 3), False),
    ]
    stored = CandleStore(session._conn).read(spot, at(10, 1), at(10, 4))
    assert [(c.synthetic, c.close) for c in stored] == [(False, 102), (False, 103), (False, 104)]
    row = session._conn.execute(
        "SELECT detail, source FROM feed_events WHERE kind = 'gap_backfill'"
    ).fetchone()
    assert row["detail"].startswith("nse:")
    assert row["source"] == "nse"  # NIFTY's minutes, though the session put them in
    assert announced == ["nse"]


async def test_no_repair_off_the_live_feed(tmp_path: Path) -> None:
    session, _, asked = session_with_minutes(tmp_path, "nse")
    session.settings = session.settings.model_copy(update={"feed_provider": "replay"})
    session.gap_over("nse", at(10, 0), at(10, 5))
    await session.gap_repairs.idle()
    assert asked == []


async def test_a_logout_is_the_exchange_connectors_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The session drops the socket after a logout; the event is the connector's (upstox),
    written by this app."""
    session, _, _ = session_with_minutes(tmp_path, "nse")
    dropped: list[bool] = []

    class Stream:
        async def drop(self) -> None:
            dropped.append(True)

    monkeypatch.setattr(Session, "provider", property(lambda _self: Stream()))
    await session.drop_feed()
    assert dropped == [True]
    row = session._conn.execute("SELECT source, app FROM feed_events WHERE kind = 'logout'")
    assert tuple(row.fetchone()) == ("upstox", "nse")
