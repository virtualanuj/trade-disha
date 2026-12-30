"""The database is two files (spec §8.1): the books, and beside it what was recorded off the
feed. One connection reads and writes both, by the tables' plain names."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tradedisha.core.store.db import (
    CORE_SCHEMA,
    connect,
    installed_schemas,
    migrate,
    read_only,
    recorded_path,
    schema_of,
    tables,
    unsplit,
)

TICK = "INSERT INTO bullion_ticks (key, ts, ltp) VALUES ('MCX_FO|1', 1, 100.0)"


def _names(path: Path | str) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        return {
            str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        conn.close()


def _as_it_was(path: Path) -> None:
    """A database from before there were two files: every table in the one, with a tick."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    migrate(conn, installed_schemas())
    conn.execute(TICK)
    conn.close()


def test_the_recorded_file_is_beside_the_books_under_its_name() -> None:
    assert recorded_path(Path("data/live.sqlite")) == Path("data/live.recorded.sqlite")
    assert recorded_path(":memory:") == ":memory:"


def test_what_is_recorded_is_in_its_own_file_and_the_books_in_theirs(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    connect(db).close()

    books, recorded = _names(db), _names(recorded_path(db))
    assert {"signals", "paper_trades", "config_versions", "users", "schema_versions"} <= books
    assert {"bullion_ticks", "candles_1m", "bias_minutes", "feed_events", "ticks"} <= recorded
    declared = {t for s in installed_schemas() for t in s.recorded}
    assert declared <= recorded
    assert not declared & books
    assert not (recorded - declared - {"sqlite_sequence"})  # and nothing else is there


def test_both_files_give_freed_space_back_and_keep_a_write_ahead_log(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.sqlite")
    for schema in ("main", "recorded"):
        assert conn.execute(f"PRAGMA {schema}.auto_vacuum").fetchone()[0] == 2  # incremental
        assert conn.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] == "wal"
    conn.close()


def test_a_table_is_read_and_written_by_its_plain_name_whichever_file_holds_it(
    tmp_path: Path,
) -> None:
    db = tmp_path / "t.sqlite"
    conn = connect(db)
    conn.execute(TICK)
    conn.execute("INSERT INTO feed_events (ts, kind, detail) VALUES (1, 'k', 'd')")
    assert conn.execute("SELECT COUNT(*) FROM bullion_ticks").fetchone()[0] == 1
    assert schema_of(conn, "bullion_ticks") == "recorded"
    assert schema_of(conn, "signals") == "main"
    assert {"bullion_ticks", "signals"} <= tables(conn)
    conn.close()

    again = connect(db)  # the indexes went with their tables, and a second opening moves nothing
    plan = again.execute(
        "EXPLAIN QUERY PLAN SELECT * FROM bullion_ticks WHERE key = 'k' AND ts > 0"
    ).fetchall()
    assert "ix_bullion_ticks_key_ts" in str([tuple(r) for r in plan])
    assert again.execute("SELECT COUNT(*) FROM bullion_ticks").fetchone()[0] == 1
    assert not unsplit(again)
    again.close()


def test_a_database_in_memory_has_both(tmp_path: Path) -> None:
    conn = connect(":memory:")
    conn.execute(TICK)
    assert schema_of(conn, "bullion_ticks") == "recorded"
    conn.close()


def test_a_file_from_before_the_two_is_opened_as_it_is(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    _as_it_was(db)

    conn = connect(db)
    assert unsplit(conn) == ["bullion_ticks"]  # the one with rows stays where it is
    assert schema_of(conn, "bullion_ticks") == "main"
    assert conn.execute("SELECT COUNT(*) FROM bullion_ticks").fetchone()[0] == 1
    assert schema_of(conn, "candles_1m") == "recorded"  # an empty one goes over
    conn.close()


def test_a_reader_sees_both_files_and_can_write_neither(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    conn = connect(db)
    conn.execute(TICK)
    conn.close()

    reader = read_only(db)
    assert reader.execute("SELECT COUNT(*) FROM bullion_ticks").fetchone()[0] == 1
    assert reader.execute("SELECT COUNT(*) FROM signals").fetchone()[0] == 0
    for write in (TICK, "INSERT INTO schema_versions (module, version) VALUES ('x', 1)"):
        with pytest.raises(sqlite3.OperationalError):
            reader.execute(write)
    reader.close()


def test_a_reader_opens_a_file_from_before_the_two(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    _as_it_was(db)
    reader = read_only(db)
    assert reader.execute("SELECT COUNT(*) FROM bullion_ticks").fetchone()[0] == 1
    reader.close()
    assert not Path(recorded_path(db)).exists()  # reading made nothing


def test_a_later_file_of_a_schema_changes_a_recorded_table_by_its_plain_name(
    tmp_path: Path,
) -> None:
    """As a shipped file would: a column added to a table that has gone to the other file."""
    db = tmp_path / "t.sqlite"
    connect(db, [CORE_SCHEMA]).close()
    conn = connect(db, [CORE_SCHEMA])
    conn.execute("ALTER TABLE bullion_ticks ADD COLUMN extra REAL")
    conn.execute("INSERT INTO bullion_ticks (key, ts, ltp, extra) VALUES ('k', 2, 1.0, 2.0)")
    conn.close()
