"""Tick pruning: preview, delete up to and including a date, leave everything else."""

import asyncio
import sqlite3
from datetime import date
from pathlib import Path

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
from tradedisha.core.store.ticks import PRUNE_BATCH, TickStore, db_bytes, give_back_space
from tradedisha.testsupport.clock import ist_ms

NSE = TickStoreKind("nse", "NSE ticks", "nse", "ticks")
MCX = TickStoreKind("bullion", "MCX bullion ticks", "bullion", "bullion_ticks", ("MCX_FO|",))


def _ms(day: int, h: int = 10) -> int:
    return ist_ms(date(2026, 11, day), h)


def _store() -> TickStore:
    store = TickStore(connect(":memory:"))
    for day, n in ((10, 3), (11, 4), (12, 5)):
        for i in range(n):
            store.add(Tick(key="A", ts=_ms(day) + i, ltp=1.0))
    store.flush()
    return store


async def _prune(conn: sqlite3.Connection, until: date, *, batch: int = PRUNE_BATCH) -> int:
    plan = plan_prune(read_groups(conn), [NSE, MCX], [NSE, MCX], until, read_marks(conn))
    deleted = await delete_groups(conn, plan.delete, every=plan.groups, batch=batch)
    write_marks(conn, plan.marks)
    await give_back_space(conn)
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
    pages_before = conn.execute("PRAGMA recorded.page_count").fetchone()[0]
    used_before = db_bytes(conn)

    deleted = await _prune(conn, date(2026, 11, 11))

    assert deleted == 20_000
    assert conn.execute("PRAGMA recorded.freelist_count").fetchone()[0] == 0
    assert conn.execute("PRAGMA recorded.page_count").fetchone()[0] < pages_before / 4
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


def _recorded(tmp_path: Path, rows: int = 20_000) -> sqlite3.Connection:
    """A file with that many ticks of one day (the 10th) in it."""
    conn = connect(tmp_path / "t.sqlite")
    store = TickStore(conn)
    for i in range(rows):
        store.add(Tick(key=f"KEY-{i % 50}", ts=_ms(10) + i, ltp=float(i)))
    store.flush()
    return conn


class _Request:
    """Something else on the loop that needs many turns of it, as an API request does: it
    notes how many of the prune's statements had run by the time it was through."""

    TURNS = 30

    def __init__(self, conn: sqlite3.Connection, statement: str) -> None:
        self.batches = 0
        self.done_after: int | None = None
        self._statement = statement
        conn.set_trace_callback(self._seen)
        self.task = asyncio.create_task(self._run())

    def _seen(self, sql: str) -> None:
        self.batches += self._statement in sql

    async def _run(self) -> None:
        for _ in range(self.TURNS):
            await asyncio.sleep(0)
        self.done_after = self.batches


async def test_a_request_gets_its_turns_between_two_passes_of_giving_space_back(
    tmp_path: Path,
) -> None:
    """One turn of the loop a pass would stretch a request over as many passes as it needs
    turns: seconds, on a large file. It gets them all in the break after a pass (spec §8.2)."""
    conn = _recorded(tmp_path)
    conn.execute("DELETE FROM ticks")
    assert int(conn.execute("PRAGMA recorded.freelist_count").fetchone()[0]) > 2 * _Request.TURNS
    request = _Request(conn, "incremental_vacuum")
    await give_back_space(conn, pages=1)
    await request.task
    assert request.done_after is not None
    assert request.done_after <= 2


async def test_a_request_gets_its_turns_between_two_batches_of_a_delete(tmp_path: Path) -> None:
    conn = _recorded(tmp_path, rows=2_000)
    request = _Request(conn, "DELETE FROM ticks")
    assert await _prune(conn, date(2026, 11, 10), batch=20) == 2_000
    await request.task
    assert request.batches > 2 * _Request.TURNS
    assert request.done_after is not None
    assert request.done_after <= 2


async def test_giving_the_space_back_lets_the_loop_turn(tmp_path: Path) -> None:
    """The feed keeps flowing through a prune (spec §8.2): the freed pages leave the file
    a few at a time, with the loop free to run between."""
    conn = _recorded(tmp_path)
    conn.execute("DELETE FROM ticks")
    free = int(conn.execute("PRAGMA recorded.freelist_count").fetchone()[0])
    assert free > 50
    turns = 0

    async def others() -> None:
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    task = asyncio.create_task(others())
    await give_back_space(conn, pages=5)
    task.cancel()
    assert turns >= free // 5
    assert int(conn.execute("PRAGMA recorded.freelist_count").fetchone()[0]) == 0
