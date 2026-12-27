"""The move of earlier days' market data out of SQLite into day files (spec §9.4).

In two halves, so that nothing but the app writes its database while it runs: the **copy**
(`copy_days`) only reads SQLite and writes each day's file, checked row by row, and runs in
a process of its own (`tradedisha.core.tools.move_market_data`), where a whole day in
memory and a busy CPU hold nothing up; the **delete** (`delete_day`) is the app's, on its
own connection, in the small batches a prune uses. A day is deleted only when its file
holds it: a copy that fails leaves the day in SQLite, to be tried at the next start.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from tradedisha.core.store.day_files import (
    MOVED,
    VERSIONS,
    DayFileError,
    DayFiles,
    day_span,
    sqlite_days,
)
from tradedisha.core.store.db import read_only, transaction
from tradedisha.core.store.db import tables as db_tables
from tradedisha.core.store.owners import delete_span
from tradedisha.core.store.ticks import PRUNE_BATCH, breathe, give_back_space

log = logging.getLogger(__name__)
TOOL = "tradedisha.core.tools.move_market_data"


@dataclass(frozen=True)
class Copied:
    """One day of one table in its day file: its rows, or why it is not."""

    table: str
    day: str  # ISO
    rows: int = 0
    error: str | None = None


def pending(conn: sqlite3.Connection, before: date) -> list[tuple[str, date]]:
    """The days before `before` that the moved tables still have in SQLite, the oldest day
    first."""
    present = db_tables(conn)
    found = [(t, d) for t in MOVED if t in present for d in sqlite_days(conn, t, before)]
    return sorted(found, key=lambda at: (at[1], at[0]))


def stale(conn: sqlite3.Connection) -> list[tuple[str, date]]:
    """The day files written at another version than this build's."""
    out = []
    for table in MOVED:
        days = DayFiles.of(conn, table)
        out += [(table, d) for d in days.days() if days.info(d).version != VERSIONS[table]]
    return out


def copy_days(src: sqlite3.Connection, before: date) -> Iterator[Copied]:
    """Bring the day files up to date with SQLite: rewrite those of an older version, then
    copy each pending day into its file and check it. SQLite is only read."""
    for table, day in stale(src):
        try:
            DayFiles.of(src, table).upgrade(day)
        except DayFileError as exc:
            yield Copied(table, day.isoformat(), error=str(exc))
    for table, day in pending(src, before):
        try:
            rows = DayFiles.of(src, table).write(src, day)
        except (DayFileError, OSError, sqlite3.Error) as exc:
            yield Copied(table, day.isoformat(), error=f"{type(exc).__name__}: {exc}")
        else:
            yield Copied(table, day.isoformat(), rows)


def _held(src: sqlite3.Connection, table: str, day: date) -> int:
    time_col = MOVED[table].time
    found = src.execute(
        f"SELECT COUNT(*) FROM {table} WHERE {time_col} >= ? AND {time_col} < ?", day_span(day)
    ).fetchone()
    return int(found[0])


def covered(src: sqlite3.Connection, table: str, day: date) -> bool:
    """The day's file holds what SQLite has of the day: as many rows for ticks, no fewer for
    rows that are written again. The copy compared them row by row; this is the delete's own
    look, a moment before it."""
    days = DayFiles.of(src, table)
    if not days.has(day) or days.info(day).version != VERSIONS[table]:
        return False
    here, there = _held(src, table, day), days.rows(day)
    return here == there if MOVED[table].seq else here <= there


def delete_now(conn: sqlite3.Connection, table: str, day: date) -> int:
    """The day out of SQLite in one go: with the app stopped."""
    time_col = MOVED[table].time
    with transaction(conn):
        cur = conn.execute(
            f"DELETE FROM {table} WHERE {time_col} >= ? AND {time_col} < ?", day_span(day)
        )
    return cur.rowcount


async def delete_day(conn: sqlite3.Connection, table: str, day: date) -> int:
    """The day out of SQLite a batch at a time, the feed running between (spec §9.2)."""
    start, end = day_span(day)
    if MOVED[table].seq:
        return await delete_span(conn, table, start, end, None, PRUNE_BATCH)
    time_col = MOVED[table].time
    deleted = 0
    span = f"{time_col} >= ? AND {time_col} < ?"
    names = conn.execute(f"SELECT DISTINCT idx FROM {table} WHERE {span}", (start, end))
    for (idx,) in names.fetchall():
        began = time.perf_counter()
        cur = conn.execute(f"DELETE FROM {table} WHERE idx = ? AND {span}", (idx, start, end))
        deleted += cur.rowcount
        await breathe(began)
    return deleted


def _covered(db_path: Path, table: str, day: date) -> bool:
    src = read_only(db_path)
    try:
        return covered(src, table, day)
    finally:
        src.close()


async def move_days(
    conn: sqlite3.Connection,
    db_path: Path,
    before: date,
    *,
    memory_mb: int,
    report: Callable[[Copied], None],
) -> None:
    """Move every pending day: the copy in a child process, then each copied day's delete
    here. `report` hears each day moved or failed."""
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        *("-m", TOOL, "--copy-only"),
        *("--db", str(db_path), "--before", before.isoformat(), "--memory-mb", str(memory_mb)),
        stdout=asyncio.subprocess.PIPE,
    )
    assert child.stdout is not None
    moved = False
    try:
        async for line in child.stdout:
            done = Copied(**json.loads(line))
            day = date.fromisoformat(done.day)
            if done.error is None and done.table in MOVED:
                # counted on a connection of its own: a few million rows take a moment
                if await asyncio.to_thread(_covered, db_path, done.table, day):
                    await delete_day(conn, done.table, day)
                    moved = True
                else:
                    done = Copied(done.table, done.day, error="the day's file does not hold it")
            report(done)
    finally:
        if child.returncode is None:
            child.terminate()
        await child.wait()
    if child.returncode:
        report(Copied("", before.isoformat(), error=f"the copy ended with {child.returncode}"))
    if moved:
        await give_back_space(conn)


def as_line(done: Copied) -> str:
    return json.dumps(asdict(done)) + "\n"
