"""The move of earlier days out of SQLite: copied, checked, then deleted (spec §8.4)."""

import errno
import sqlite3
from datetime import date
from pathlib import Path

import duckdb
import pytest

from tradedisha.core.feed.provider import Tick
from tradedisha.core.store import day_files
from tradedisha.core.store.day_files import DayFiles
from tradedisha.core.store.db import connect, read_only
from tradedisha.core.store.move import (
    Copied,
    copy_days,
    covered,
    delete_day,
    move_days,
    pending,
    reason_of,
)
from tradedisha.core.store.owners import delete_groups, read_groups
from tradedisha.core.store.ticks import TickStore, TickTable
from tradedisha.testsupport.clock import ist_ms

D1, D2, D3 = date(2026, 11, 12), date(2026, 11, 13), date(2026, 11, 16)


def _fill(conn: sqlite3.Connection, table: TickTable, *days: date, each: int = 4) -> None:
    store = TickStore(conn, table=table)
    for day in days:
        for i in range(each):
            store.add(Tick(key=f"K{i % 2}", ts=ist_ms(day, 10, i), ltp=100.0 + i / 3))
    store.flush()
    conn.executemany(
        "INSERT OR REPLACE INTO bias_minutes VALUES (?, ?, 0.5, 'Bullish', 50, '{}')",
        [("NIFTY", ist_ms(day, 10, 0)) for day in days],
    )


def _rows(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_the_days_before_today_wait_to_be_moved_the_oldest_first(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.sqlite")
    _fill(conn, "ticks", D2, D1, D3)
    _fill(conn, "bullion_ticks", D2)

    assert pending(conn, D3) == [
        ("bias_minutes", D1),
        ("ticks", D1),
        ("bias_minutes", D2),
        ("bullion_ticks", D2),
        ("ticks", D2),
    ]
    assert pending(conn, D1) == []


def test_the_copy_only_reads_sqlite_and_a_day_is_covered_once_its_file_holds_it(
    tmp_path: Path,
) -> None:
    conn = connect(tmp_path / "t.sqlite")
    _fill(conn, "ticks", D1, D3)
    assert not covered(conn, "ticks", D1)

    done = list(copy_days(conn, D3))

    assert done == [Copied("bias_minutes", "2026-11-12", 1), Copied("ticks", "2026-11-12", 4)]
    assert _rows(conn, "ticks") == 8
    assert covered(conn, "ticks", D1)
    assert not covered(conn, "ticks", D3)  # today's is never copied

    TickStore(conn).add(Tick(key="K0", ts=ist_ms(D1, 11, 0), ltp=1.0))
    TickStore(conn).flush()
    conn.execute("DELETE FROM ticks WHERE ts = ?", (ist_ms(D1, 10, 0),))
    assert not covered(conn, "ticks", D1)  # as many rows are not the same rows:
    (again,) = [c for c in copy_days(conn, D3) if c.table == "ticks"]
    assert again.error is not None  # the copy's own check says so
    assert "differs" in again.error


def test_a_day_that_cannot_be_copied_is_reported_and_the_others_go_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = connect(tmp_path / "t.sqlite")
    _fill(conn, "ticks", D1, D2)
    write = DayFiles.write

    def fails_on_d1(self: DayFiles, src: sqlite3.Connection, day: date) -> int:
        if day == D1 and self.table == "ticks":
            raise day_files.DayFileError("the disk is full")
        return write(self, src, day)

    monkeypatch.setattr(DayFiles, "write", fails_on_d1)

    done = {(c.table, c.day): c for c in copy_days(conn, D3)}

    assert done["ticks", "2026-11-12"].error == "DayFileError: the disk is full"
    assert done["ticks", "2026-11-12"].reason == "mismatch"
    assert done["ticks", "2026-11-13"].rows == 4
    assert not DayFiles.of(conn, "ticks").has(D1)


def test_a_day_duckdb_cannot_write_is_reported_and_the_others_go_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = connect(tmp_path / "t.sqlite")
    _fill(conn, "ticks", D1, D2)
    write = DayFiles.write

    def full_on_d1(self: DayFiles, src: sqlite3.Connection, day: date) -> int:
        if day == D1:
            raise duckdb.IOException("IO Error: Could not write file: No space left on device")
        return write(self, src, day)

    monkeypatch.setattr(DayFiles, "write", full_on_d1)

    done = {(c.table, c.day): c for c in copy_days(conn, D3)}

    assert done["ticks", "2026-11-12"].reason == "disk_full"
    assert done["bias_minutes", "2026-11-12"].reason == "disk_full"
    assert done["ticks", "2026-11-13"] == Copied("ticks", "2026-11-13", 4)


@pytest.mark.parametrize(
    ("exc", "reason"),
    [
        (OSError(errno.ENOSPC, "No space left on device"), "disk_full"),
        (OSError(errno.EDQUOT, "Disc quota exceeded"), "disk_full"),
        (PermissionError(errno.EACCES, "Permission denied"), "not_writable"),
        (OSError(errno.EROFS, "Read-only file system"), "not_writable"),
        (duckdb.IOException("IO Error: No space left on device"), "disk_full"),
        (duckdb.IOException("IO Error: Cannot open file: Permission denied"), "not_writable"),
        (duckdb.OutOfMemoryException("Out of Memory Error: could not allocate"), "memory"),
        (duckdb.OutOfMemoryException("failed to offload: No space left on device"), "disk_full"),
        (MemoryError(), "memory"),
        (day_files.DayFileError("row 3 differs"), "mismatch"),
        (OSError(errno.EIO, "Input/output error"), "other"),
        (sqlite3.OperationalError("database is locked"), "other"),
        (ValueError("no"), "other"),
    ],
)
def test_the_reason_says_what_the_admin_can_do(exc: Exception, reason: str) -> None:
    assert reason_of(exc) == reason


def test_sqlites_own_full_and_read_only_errors_have_their_reasons(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    connect(db).close()
    small = sqlite3.connect(tmp_path / "small.sqlite")
    small.execute("PRAGMA max_page_count = 2")
    small.execute("CREATE TABLE t (x)")
    with pytest.raises(sqlite3.OperationalError) as full:
        small.execute("INSERT INTO t VALUES (zeroblob(100000))")
    small.close()
    assert reason_of(full.value) == "disk_full"

    src = read_only(db)
    with pytest.raises(sqlite3.OperationalError) as closed:
        src.execute("CREATE TABLE t (x)")
    src.close()
    assert reason_of(closed.value) == "not_writable"


async def test_a_day_is_deleted_in_batches_and_read_from_its_file_after(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.sqlite")
    _fill(conn, "ticks", D1, D3)
    before = TickStore(conn).read_day(D1)
    list(copy_days(conn, D3))

    assert await delete_day(conn, "ticks", D1) == 4
    assert await delete_day(conn, "bias_minutes", D1) == 1

    assert _rows(conn, "ticks") == 4
    assert _rows(conn, "bias_minutes") == 1
    assert TickStore(conn).read_day(D1) == before


async def test_the_app_moves_the_days_through_a_process_of_its_own(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    conn = connect(db)
    _fill(conn, "ticks", D1, D2, D3)
    _fill(conn, "bullion_ticks", D2)
    before = {d: TickStore(conn).read_day(d) for d in (D1, D2, D3)}
    heard: list[Copied] = []

    await move_days(conn, db, D3, memory_mb=128, report=heard.append)

    assert [(c.day, c.table, c.rows, c.error) for c in heard] == [
        ("2026-11-12", "bias_minutes", 1, None),
        ("2026-11-12", "ticks", 4, None),
        ("2026-11-13", "bias_minutes", 1, None),
        ("2026-11-13", "bullion_ticks", 4, None),
        ("2026-11-13", "ticks", 4, None),
    ]
    assert _rows(conn, "ticks") == 4  # today's alone
    assert _rows(conn, "bullion_ticks") == 0
    assert _rows(conn, "bias_minutes") == 1
    assert DayFiles.of(conn, "ticks").days() == [D1, D2]
    assert {d: TickStore(conn).read_day(d) for d in (D1, D2, D3)} == before

    heard.clear()
    await move_days(conn, db, D3, memory_mb=128, report=heard.append)  # nothing left to move
    assert heard == []


async def test_a_move_stopped_before_its_delete_is_finished_by_the_next(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    conn = connect(db)
    _fill(conn, "ticks", D1, D3)
    list(copy_days(conn, D3))  # copied, and the app stopped before deleting
    assert _rows(conn, "ticks") == 8
    heard: list[Copied] = []

    await move_days(conn, db, D3, memory_mb=128, report=heard.append)

    assert [(c.table, c.error) for c in heard] == [("bias_minutes", None), ("ticks", None)]
    assert _rows(conn, "ticks") == 4


async def test_a_copy_process_that_ends_badly_is_reported(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.sqlite")
    heard: list[Copied] = []

    await move_days(conn, tmp_path / "missing.sqlite", D3, memory_mb=128, report=heard.append)

    (ended,) = heard
    assert (ended.table, ended.reason) == ("", "stopped")


async def test_a_prune_counts_and_deletes_a_moved_days_keys(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    conn = connect(db)
    _fill(conn, "ticks", D1, D3)
    groups_before = sorted(read_groups(conn), key=lambda g: (g.day, g.key))
    await move_days(conn, db, D3, memory_mb=128, report=lambda done: None)

    groups = sorted(read_groups(conn), key=lambda g: (g.day, g.key))
    assert groups == groups_before  # counted the same from the day file
    assert [(g.day, g.key, g.rows) for g in groups] == [
        (D1, "K0", 2),
        (D1, "K1", 2),
        (D3, "K0", 2),
        (D3, "K1", 2),
    ]

    one = [g for g in groups if g.day == D1 and g.key == "K0"]
    assert await delete_groups(conn, one, every=groups) == 2
    assert DayFiles.of(conn, "ticks").key_counts(D1) == {"K1": 2}

    rest = [g for g in read_groups(conn) if g.day == D1]
    assert await delete_groups(conn, rest, every=read_groups(conn)) == 2
    assert not DayFiles.of(conn, "ticks").has(D1)
    assert TickStore(conn).recorded_days() == [D3]
