"""A recorded bullion evening replays through the bullion desk with live-like timing (E6);
each app replays the tables of its own markets, the recorded spot prices included."""

from datetime import date
from pathlib import Path

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.replay import replay_recorded

DAY = date(2026, 11, 12)  # a Thursday
GOLD = "MCX_FO|495213"  # the near GOLD future on that day


def at(h: int, m: int, s: int = 0) -> int:
    return ist_ms(DAY, h, m, s)


XAU = "CT|XAUUSD"  # cTrader's spot gold, recorded beside the MCX ticks


def _gold_climb() -> list[Tick]:
    """19:00 to 19:45, a tick every 10 s, climbing steadily."""
    return [
        Tick(key=GOLD, ts=at(19, 0) + i * 10_000, ltp=135_000.0 + i * 5, volume=i + 1)
        for i in range(45 * 6)
    ]


def _spot() -> list[Tick]:
    return [Tick(key=XAU, ts=at(19, 0, 5) + i * 10_000, ltp=3_600.0 + i) for i in range(45 * 6)]


NIFTY = [Tick(key="NSE_INDEX|Nifty 50", ts=at(15, 29), ltp=25_000.0)]


async def _replay(tmp_path: Path, *, bullion: bool) -> Session:
    return await replay_recorded(
        tmp_path, DAY, nse=NIFTY, side=_gold_climb(), replay_bullion=bullion, replay_date=DAY
    )


async def test_a_recorded_bullion_evening_fires_signals_at_the_offset(tmp_path: Path) -> None:
    session = await _replay(tmp_path, bullion=True)
    rows = session._conn.execute(
        "SELECT idx, direction, minute_ts, ts_fired FROM signals ORDER BY ts_fired"
    ).fetchall()
    assert rows, "a steady climb should fire a long GOLD signal"
    first = rows[0]
    assert (first["idx"], first["direction"]) == ("GOLD", "BUY_FUT")
    assert first["ts_fired"] - (first["minute_ts"] + 60_000) == 20_000  # the offset, as live
    assert TickStore(session._conn, table="bullion_ticks").count() == 45 * 6  # not re-recorded


async def test_without_replay_bullion_nse_replay_is_unchanged(tmp_path: Path) -> None:
    session = await _replay(tmp_path, bullion=False)
    assert bullion_of(session).tracker is None
    assert session._conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0] == 0
    assert session.replay_day == DAY


async def test_the_recorded_spot_prices_are_replayed_with_bullion(tmp_path: Path) -> None:
    """The `CT|` ticks recorded in `bullion_ticks` reach the world tracker, so the world
    vote reads in a replay as it did live."""
    session = await replay_recorded(
        tmp_path,
        DAY,
        nse=NIFTY,
        side=_gold_climb() + _spot(),
        replay_bullion=True,
        replay_date=DAY,
    )
    world = bullion_of(session).world
    assert world is not None
    assert world.last_tick_ts("gold") == _spot()[-1].ts


async def test_the_bullion_app_replays_bullion_ticks_alone(tmp_path: Path) -> None:
    """No `replay_bullion` needed, no NSE tick played, and the day is the latest in
    `bullion_ticks` (the NSE recording here is a later day's)."""
    later = Tick(key="NSE_INDEX|Nifty 50", ts=ist_ms(date(2026, 11, 13), 10, 0), ltp=25_000.0)
    session = await replay_recorded(
        tmp_path, DAY, nse=[later], side=_gold_climb() + _spot(), app="bullion"
    )
    assert session.replay_day == DAY
    assert [m.name for m in session.modules] == ["bullion", "macro", "trade"]
    assert session.price(later.key) is None
    rows = session._conn.execute("SELECT idx, direction FROM signals").fetchall()
    assert ("GOLD", "BUY_FUT") in [(r["idx"], r["direction"]) for r in rows]


async def test_the_nse_app_replays_ticks_alone(tmp_path: Path) -> None:
    session = await replay_recorded(tmp_path, DAY, nse=NIFTY, side=_gold_climb(), app="nse")
    assert session.replay_day == DAY
    assert session.price(NIFTY[0].key) is not None
    assert session.price(GOLD) is None
