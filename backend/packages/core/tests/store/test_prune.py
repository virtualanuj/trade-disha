"""Tick pruning: preview, delete up to and including a date, leave everything else."""

import sqlite3
from datetime import date, datetime
from pathlib import Path

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import Candle, CandleStore
from tradedisha.core.store.db import connect
from tradedisha.core.store.owners import (
    TickStoreKind,
    delete_groups,
    plan_prune,
    read_groups,
    read_marks,
    write_marks,
)
from tradedisha.core.store.ticks import TickStore, db_bytes, give_back_space

NSE = TickStoreKind("nse", "NSE ticks", "nse", "ticks")
MCX = TickStoreKind("bullion", "MCX bullion ticks", "bullion", "bullion_ticks", ("MCX_FO|",))


def _ms(day: int, h: int = 10) -> int:
    return ist_to_ms(datetime(2026, 11, day, h, 0, tzinfo=IST))


def _store() -> TickStore:
    store = TickStore(connect(":memory:"))
    for day, n in ((10, 3), (11, 4), (12, 5)):
        for i in range(n):
            store.add(Tick(key="A", ts=_ms(day) + i, ltp=1.0))
    store.flush()
    return store


async def _prune(conn: sqlite3.Connection, until: date, *, batch: int = 50_000) -> int:
    plan = plan_prune(read_groups(conn), [NSE, MCX], [NSE, MCX], until, read_marks(conn))
    deleted = await delete_groups(conn, plan.delete, every=plan.groups, batch=batch)
    write_marks(conn, plan.marks)
    give_back_space(conn)
    return deleted


def test_usage_previews_what_a_prune_would_remove() -> None:
    store = _store()
    plan = plan_prune(read_groups(store._conn), [NSE], [NSE], date(2026, 11, 11), {})
    u = plan.stores["nse"]

    assert (u.rows, u.days) == (12, 3)
    assert (u.oldest, u.newest) == (date(2026, 11, 10), date(2026, 11, 12))
    assert (u.prune_rows, u.prune_days) == (7, 2)  # the chosen date is included


def test_usage_without_a_date_previews_nothing() -> None:
    store = _store()
    plan = plan_prune(read_groups(store._conn), [NSE], [NSE], None, {})
    assert (plan.stores["nse"].prune_rows, plan.stores["nse"].prune_days) == (0, 0)
    assert plan.delete == []


async def test_prune_deletes_in_batches_and_touches_only_ticks() -> None:
    store = _store()
    candles = CandleStore(store._conn)
    candles.write(Candle("A", _ms(10), 1, 1, 1, 1))

    deleted = await _prune(store._conn, date(2026, 11, 11), batch=2)

    assert deleted == 7
    assert store.count() == 5
    assert store.recorded_days() == [date(2026, 11, 12)]
    assert candles.count() == 1
    assert read_marks(store._conn) == {"nse": date(2026, 11, 11), "bullion": date(2026, 11, 11)}


async def test_prune_gives_the_space_back_to_the_disk(tmp_path: Path) -> None:
    """With incremental vacuum the freed pages leave the file, not only the tables."""
    conn = connect(tmp_path / "ticks.sqlite")
    store = TickStore(conn)
    for i in range(20_000):
        store.add(Tick(key=f"K{i % 50}", ts=_ms(10) + i, ltp=100.0 + i, volume=i, oi=i))
    store.add(Tick(key="A", ts=_ms(12), ltp=1.0))
    store.flush()
    pages_before = conn.execute("PRAGMA page_count").fetchone()[0]
    used_before = db_bytes(conn)

    deleted = await _prune(conn, date(2026, 11, 11))

    assert deleted == 20_000
    assert conn.execute("PRAGMA freelist_count").fetchone()[0] == 0
    assert conn.execute("PRAGMA page_count").fetchone()[0] < pages_before / 4
    assert db_bytes(conn) < used_before


async def test_prune_of_an_empty_range_is_a_no_op() -> None:
    store = _store()
    assert await _prune(store._conn, date(2026, 11, 1)) == 0
    assert store.count() == 12


async def test_bullion_ticks_prune_on_their_own_table() -> None:
    conn = connect(":memory:")
    nse, mcx = TickStore(conn), TickStore(conn, table="bullion_ticks")
    for store, key in ((nse, "NSE_FO|1"), (mcx, "MCX_FO|1")):
        store.add(Tick(key=key, ts=_ms(12, 20), ltp=1.0))
        store.flush()
    plan = plan_prune(read_groups(conn), [NSE, MCX], [MCX], date(2026, 11, 12), {})
    assert await delete_groups(conn, plan.delete, every=plan.groups) == 1
    assert (nse.count(), mcx.count()) == (1, 0)


async def test_a_day_with_kept_keys_loses_only_the_going_ones_in_batches() -> None:
    """The kept rows interleave with the going ones; the cursor passes them, batch by
    batch, and several rows at one moment do not stall it."""
    conn = connect(":memory:")
    mcx = TickStore(conn, table="bullion_ticks")
    for i in range(30):
        for key in ("MCX_FO|GOLD", "MCX_FO|OPT", "MCX_FO|OPT2"):
            mcx.add(Tick(key=key, ts=_ms(12) + i // 3, ltp=1.0))  # three ticks a moment
    mcx.flush()
    conn.executemany(
        "INSERT INTO tick_owners (day, key, market) VALUES ('2026-11-12', ?, ?)",
        [
            ("MCX_FO|GOLD", "bullion"),
            ("MCX_FO|GOLD", "macro"),
            ("MCX_FO|OPT", "bullion"),
            ("MCX_FO|OPT2", "bullion"),
        ],
    )
    plan = plan_prune(read_groups(conn), [NSE, MCX], [MCX], date(2026, 11, 12), {})
    assert sorted(g.key for g in plan.delete) == ["MCX_FO|OPT", "MCX_FO|OPT2"]

    assert await delete_groups(conn, plan.delete, every=plan.groups, batch=4) == 60
    left = conn.execute("SELECT key, COUNT(*) FROM bullion_ticks GROUP BY key").fetchall()
    assert [tuple(r) for r in left] == [("MCX_FO|GOLD", 30)]
    owners = conn.execute("SELECT DISTINCT key FROM tick_owners").fetchall()
    assert [r[0] for r in owners] == ["MCX_FO|GOLD"]
