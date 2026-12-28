"""Connection setup and the schema per package (spec §9.1)."""

from __future__ import annotations

import sqlite3
import tomllib
from pathlib import Path

import pytest

from tradedisha.core.store.db import (
    CORE_SCHEMA,
    LEGACY_VERSION,
    Schema,
    SchemaError,
    connect,
    installed_schemas,
    schema_versions,
    tables,
    transaction,
)

PACKAGES = Path(__file__).resolve().parents[3]


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = [(name,) for name in tables(conn)]
    return {str(r[0]) for r in rows}


def _schema(tmp_path: Path, name: str, files: dict[str, str]) -> Schema:
    folder = tmp_path / name
    folder.mkdir()
    for file, sql in files.items():
        (folder / file).write_text(sql)
    return Schema(name, folder)


def test_a_new_database_file_uses_incremental_vacuum(tmp_path: Path) -> None:
    # auto_vacuum only takes on a file before its first table; WAL must not come first
    conn = connect(tmp_path / "new.sqlite")
    assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2  # INCREMENTAL
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_reopening_keeps_the_mode(tmp_path: Path) -> None:
    connect(tmp_path / "db.sqlite").close()
    conn = connect(tmp_path / "db.sqlite")
    assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2


def test_a_fresh_file_gets_cores_tables_and_versions(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite", [])
    assert {"signals", "paper_trades", "bullion_ticks", "schema_versions"} <= _tables(conn)
    assert "ticks" not in _tables(conn)  # nse's
    assert schema_versions(conn) == {"core": 13}
    # kept at the legacy chain's last number, so an older build sees the file as current
    assert conn.execute("PRAGMA user_version").fetchone()[0] == LEGACY_VERSION


def test_a_package_is_applied_only_when_named(tmp_path: Path) -> None:
    extra = _schema(tmp_path, "extra", {"001_baseline.sql": "CREATE TABLE extra_t (a INT);"})
    db = tmp_path / "db.sqlite"
    connect(db, []).close()
    conn = connect(db, [extra])
    assert "extra_t" in _tables(conn)
    assert schema_versions(conn) == {"core": 13, "extra": 1}


def test_reopening_applies_nothing_and_a_later_file_once(tmp_path: Path) -> None:
    extra = _schema(tmp_path, "extra", {"001_baseline.sql": "CREATE TABLE extra_t (a INT);"})
    db = tmp_path / "db.sqlite"
    connect(db, [extra]).close()
    (extra.files / "002_more.sql").write_text("ALTER TABLE extra_t ADD COLUMN b INT;")
    connect(db, [extra]).close()
    conn = connect(db, [extra])  # a third open: 002 must not run again
    assert schema_versions(conn)["extra"] == 2
    cols = [r[1] for r in conn.execute("PRAGMA table_info(extra_t)")]
    assert cols == ["a", "b"]


def test_a_database_a_later_build_upgraded_is_refused(tmp_path: Path) -> None:
    """An earlier build after a rollback: it knows nothing of the tables as they are now."""
    db = tmp_path / "t.sqlite"
    connect(db).close()
    raw = sqlite3.connect(db)
    raw.execute("UPDATE schema_versions SET version = version + 1 WHERE module = 'core'")
    raw.commit()
    raw.close()
    with pytest.raises(SchemaError, match="a later build"):
        connect(db)


def test_a_failing_file_leaves_nothing_behind(tmp_path: Path) -> None:
    bad = _schema(
        tmp_path,
        "bad",
        {
            "001_baseline.sql": "CREATE TABLE ok_t (a INT);",
            "002_broken.sql": "CREATE TABLE half_t (a INT); NOT SQL;",
        },
    )
    db = tmp_path / "db.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        connect(db, [bad])
    conn = sqlite3.connect(db)
    assert "half_t" not in _tables(conn)
    assert dict(conn.execute("SELECT module, version FROM schema_versions").fetchall()) == {
        "core": 13,
        "bad": 1,
    }


@pytest.mark.parametrize("version", [4, 17, 19])
def test_a_legacy_file_off_the_last_version_is_refused(tmp_path: Path, version: int) -> None:
    db = tmp_path / "old.sqlite"
    raw = sqlite3.connect(db)
    raw.execute("CREATE TABLE ticks (key TEXT)")
    raw.execute(f"PRAGMA user_version = {version}")
    raw.commit()
    raw.close()
    bytes_before = db.read_bytes()
    with pytest.raises(SchemaError, match=rf"schema {version}.*git commit 4c562c5"):
        connect(db, [])
    # untouched to the byte: not even switched to WAL
    assert db.read_bytes() == bytes_before
    assert not db.with_name("old.sqlite-wal").exists()


def test_an_unversioned_file_with_tables_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "other.sqlite"
    raw = sqlite3.connect(db)
    raw.execute("CREATE TABLE something (a INT)")
    raw.commit()
    raw.close()
    with pytest.raises(SchemaError, match="schema 0"):
        connect(db, [])


def test_a_file_at_the_last_legacy_version_is_adopted(tmp_path: Path) -> None:
    db = tmp_path / "legacy.sqlite"
    raw = sqlite3.connect(db)
    raw.executescript(
        "CREATE TABLE app_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
        "CREATE TABLE feed_events (ts INTEGER NOT NULL, kind TEXT NOT NULL,"
        " detail TEXT NOT NULL);"
        "INSERT INTO feed_events VALUES (1, 'session_start', 'kept');"
        f"PRAGMA user_version = {LEGACY_VERSION};"
    )
    raw.close()
    conn = connect(db, [])
    assert schema_versions(conn) == {"core": 13}
    assert "app_state" not in _tables(conn)
    assert conn.execute("SELECT detail FROM feed_events").fetchall()[0][0] == "kept"


def test_installed_schemas_puts_core_first_and_skips_the_tableless() -> None:
    names = [s.name for s in installed_schemas(["core", "upstox", "macro", "nse"])]
    assert names[0] == "core"
    assert "macro" not in names  # no tables of its own
    assert installed_schemas([])[0] == CORE_SCHEMA


def test_every_package_with_migrations_registers_them() -> None:
    """A schema folder without its entry point would be skipped without a word."""
    for folder in sorted(PACKAGES.glob("*/src/tradedisha/*/store/migrations")):
        pkg = folder.parents[1].name
        if pkg == "core":
            continue
        project = tomllib.loads((PACKAGES / pkg / "pyproject.toml").read_text())
        group = project["project"]["entry-points"].get("tradedisha.schemas", {})
        assert group.get(pkg) == f"tradedisha.{pkg}.store:SCHEMA", pkg
        assert pkg in {s.name for s in installed_schemas()}, pkg


def _count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM prune_marks").fetchone()[0])


def _mark(conn: sqlite3.Connection, *stores: str) -> None:
    """One statement a store, in one transaction."""
    with transaction(conn):
        for store in stores:
            conn.execute(
                "INSERT INTO prune_marks (store, until_day) VALUES (?, '2026-12-18')", (store,)
            )


def test_a_transaction_commits_its_rows_together_or_leaves_none(tmp_path: Path) -> None:
    conn, other = connect(tmp_path / "a.sqlite"), connect(tmp_path / "a.sqlite")
    with transaction(conn):
        _mark(conn, "nse")
        _mark(conn, "bullion")
        assert _count(other) == 0  # not seen until both are in
    assert _count(other) == 2
    with pytest.raises(sqlite3.IntegrityError):
        _mark(conn, "macro", "nse")  # nse is there already
    assert _count(conn) == 2
    assert not conn.in_transaction


def test_a_transaction_inside_another_is_part_of_it() -> None:
    conn = connect(":memory:")

    def fail_late() -> None:
        with transaction(conn):
            _mark(conn, "nse")
            assert conn.in_transaction  # the inner one did not commit
            raise RuntimeError("late")

    with pytest.raises(RuntimeError, match="late"):
        fail_late()
    assert _count(conn) == 0
