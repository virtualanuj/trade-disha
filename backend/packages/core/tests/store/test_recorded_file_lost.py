"""Books without their recorded file: a backup put back after a disk was lost (spec §8.3)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tradedisha.core.store.db import (
    RECORDED,
    Schema,
    connect,
    database_files,
    recorded_path,
    schema_versions,
    tables,
)


def _made(conn: sqlite3.Connection) -> set[tuple[str, str]]:
    """The recorded file's tables and indexes, with what each table's columns are."""
    rows = conn.execute(
        f"SELECT type, name FROM {RECORDED}.sqlite_master WHERE name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return {
        (str(name), str([tuple(c) for c in conn.execute(f"PRAGMA {RECORDED}.table_info({name})")]))
        for _, name in rows
    }


def _lose_recorded(db: Path) -> None:
    beside = Path(recorded_path(db))
    for f in database_files(db):
        if f.name.startswith(beside.name):
            f.unlink(missing_ok=True)


def test_the_recorded_tables_are_made_again(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db = tmp_path / "live.sqlite"
    conn = connect(db)
    conn.execute(
        "INSERT INTO config_versions (tag, created_ts, source, params_json)"
        " VALUES ('mine', 1, 'ui', '{}')"
    )
    whole, versions, names = _made(conn), schema_versions(conn), tables(conn)
    conn.close()
    _lose_recorded(db)

    again = connect(db)

    assert _made(again) == whole
    assert schema_versions(again) == versions
    assert tables(again) == names
    assert again.execute("SELECT tag FROM config_versions").fetchone()[0] == "mine"
    assert "made again, empty" in caplog.text
    again.close()

    caplog.clear()
    connect(db).close()
    assert caplog.text == ""  # said once: they are there now


def test_older_books_get_the_later_changes_to_a_recorded_table(tmp_path: Path) -> None:
    files = tmp_path / "shop"
    files.mkdir()
    (files / "001_baseline.sql").write_text("CREATE TABLE seen (id INTEGER PRIMARY KEY);")
    shop = Schema("shop", files, recorded=("seen",))
    db = tmp_path / "live.sqlite"
    connect(db, [shop]).close()
    _lose_recorded(db)
    (files / "002_more.sql").write_text("ALTER TABLE seen ADD COLUMN price REAL;")

    conn = connect(db, [shop])

    assert [r[1] for r in conn.execute(f"PRAGMA {RECORDED}.table_info(seen)")] == ["id", "price"]
    assert schema_versions(conn)["shop"] == 2
    conn.close()
