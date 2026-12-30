"""The books' daily backup (spec §8.3): a copy of the books' file under the day's name, taken
beside the running app, the newest days kept."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.store.backup import BackupError, back_up, keep_backing_up
from tradedisha.core.store.db import connect, installed_schemas, migrate
from tradedisha.testsupport.app import eventually

DAY = date(2026, 12, 28)
VERSION = (
    "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
    " VALUES (?, 't', 1, 'seed', '{}')"
)


def _books(tmp_path: Path) -> tuple[Path, sqlite3.Connection]:
    db = tmp_path / "data" / "live.sqlite"
    conn = connect(db)
    conn.execute(VERSION, (1,))
    conn.execute("INSERT INTO bullion_ticks (key, ts, ltp) VALUES ('MCX_FO|1', 1, 9.5)")
    return db, conn


def _versions(path: Path) -> list[int]:
    conn = sqlite3.connect(path)
    try:
        return [int(r[0]) for r in conn.execute("SELECT version FROM config_versions")]
    finally:
        conn.close()


def test_the_days_backup_holds_the_books_and_nothing_recorded(tmp_path: Path) -> None:
    db, conn = _books(tmp_path)  # the app's connection stays open: it is taken beside it
    folder = tmp_path / "backups"

    made = back_up(db, folder, DAY, keep=14)

    assert made is not None
    assert made == folder / "live-2026-12-28.sqlite"
    assert _versions(made) == [1]
    copy = sqlite3.connect(made)
    names = {str(r[0]) for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"signals", "paper_trades", "users", "schema_versions"} <= names
    assert "bullion_ticks" not in names
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    copy.close()
    assert [f.name for f in folder.iterdir()] == ["live-2026-12-28.sqlite"]  # no other file left
    conn.close()


def test_a_later_backup_of_the_day_takes_the_place_of_the_earlier_one(tmp_path: Path) -> None:
    db, conn = _books(tmp_path)
    folder = tmp_path / "backups"
    back_up(db, folder, DAY, keep=14)
    conn.execute(VERSION, (2,))

    made = back_up(db, folder, DAY, keep=14)

    assert made is not None
    assert _versions(made) == [1, 2]
    assert [f.name for f in folder.iterdir()] == ["live-2026-12-28.sqlite"]
    conn.close()


def test_the_newest_days_are_kept_and_no_other_file_is_touched(tmp_path: Path) -> None:
    db, conn = _books(tmp_path)
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "notes.txt").write_text("mine")
    (folder / "other-2026-12-01.sqlite").write_text("another database's")
    for day in (25, 26, 27):
        back_up(db, folder, date(2026, 12, day), keep=3)

    back_up(db, folder, DAY, keep=3)

    assert sorted(f.name for f in folder.iterdir()) == [
        "live-2026-12-26.sqlite",
        "live-2026-12-27.sqlite",
        "live-2026-12-28.sqlite",
        "notes.txt",
        "other-2026-12-01.sqlite",
    ]
    conn.close()


def test_no_days_kept_is_no_backup(tmp_path: Path) -> None:
    db, conn = _books(tmp_path)
    assert back_up(db, tmp_path / "backups", DAY, keep=0) is None
    assert not (tmp_path / "backups").exists()
    conn.close()


def test_a_database_in_one_file_is_not_backed_up(tmp_path: Path) -> None:
    """From before the two files: its backup would be every tick, every hour."""
    db = tmp_path / "live.sqlite"
    raw = sqlite3.connect(db, isolation_level=None)
    migrate(raw, installed_schemas())
    raw.execute("INSERT INTO bullion_ticks (key, ts, ltp) VALUES ('MCX_FO|1', 1, 9.5)")
    raw.close()

    with pytest.raises(BackupError, match="make split"):
        back_up(db, tmp_path / "backups", DAY, keep=14)

    assert not (tmp_path / "backups").exists()


def test_a_backup_that_fails_leaves_the_one_before(tmp_path: Path) -> None:
    db, conn = _books(tmp_path)
    folder = tmp_path / "backups"
    made = back_up(db, folder, DAY, keep=14)
    assert made is not None
    conn.close()
    db.unlink()  # nothing to copy any more

    with pytest.raises(sqlite3.Error):
        back_up(db, folder, DAY, keep=14)

    assert _versions(made) == [1]
    assert [f.name for f in folder.iterdir()] == ["live-2026-12-28.sqlite"]


async def test_the_app_backs_up_at_its_start_and_again_as_time_passes(tmp_path: Path) -> None:
    db, conn = _books(tmp_path)
    folder = tmp_path / "backups"
    made = folder / "live-2026-12-28.sqlite"
    task = asyncio.create_task(
        keep_backing_up(db, folder, keep=14, every_s=0.01, today=lambda: DAY)
    )
    try:
        await eventually(made.exists, "the first backup")
        conn.execute(VERSION, (2,))
        await eventually(lambda: _versions(made) == [1, 2], "a later backup")
    finally:
        task.cancel()
    conn.close()


async def test_a_backup_that_fails_is_tried_again(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    db = tmp_path / "data" / "live.sqlite"  # not there yet
    task = asyncio.create_task(
        keep_backing_up(db, folder, keep=14, every_s=0.01, today=lambda: DAY)
    )
    try:
        await asyncio.sleep(0.03)
        _, conn = _books(tmp_path)
        await eventually((folder / "live-2026-12-28.sqlite").exists, "the backup, once it can be")
    finally:
        task.cancel()
    conn.close()
