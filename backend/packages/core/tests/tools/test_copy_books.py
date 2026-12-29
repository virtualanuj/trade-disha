"""The books copied for a trial run (`make try BOOKS=1`): whole, but without a login."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.store.backup import back_up
from tradedisha.core.store.db import connect, read_only, tables
from tradedisha.core.tools.copy_books import login_tables, main

SECRET = "tok-9f3-never-in-a-trial"


def _books(path: Path) -> sqlite3.Connection:
    """Books with a setting, and a login of each kind."""
    conn = connect(path)
    conn.execute(
        "INSERT INTO config_versions (tag, created_ts, source, params_json)"
        " VALUES ('mine', 1, 'ui', '{}')"
    )
    conn.execute(
        "INSERT INTO sessions (token, obtained_at, expires_at) VALUES (?, 1, 2)", (SECRET,)
    )
    conn.execute("INSERT INTO users (name, secret, created_ts) VALUES ('asha', ?, 1)", (SECRET,))
    conn.execute(
        "INSERT INTO user_sessions (token_hash, user_id, created_ts, expires_ts)"
        " VALUES (?, 1, 1, 2)",
        (SECRET,),
    )
    conn.execute(
        "INSERT INTO disclaimer_acceptances (day, accepted_ts, app, via, text, user_id)"
        " VALUES ('2026-12-28', 1, 'full', 'web', 'x', 1)"
    )
    return conn


def _tags(path: Path) -> list[str]:
    conn = read_only(path)
    try:
        return [str(r[0]) for r in conn.execute("SELECT tag FROM config_versions ORDER BY version")]
    finally:
        conn.close()


def test_the_copy_has_the_books_and_no_login(tmp_path: Path) -> None:
    src, dst = tmp_path / "live.sqlite", tmp_path / "try" / "try.sqlite"
    books = _books(src)  # left open: the live app may be running

    main([str(src), str(dst)])

    assert _tags(dst) == ["mine"]
    copy = read_only(dst)
    assert tables(copy) == tables(books)  # the recorded data's, empty, in a file of their own
    for table in login_tables():
        assert copy.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
    copy.close()
    for f in dst.parent.iterdir():
        assert SECRET.encode() not in f.read_bytes(), f.name
    assert books.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1
    books.close()


def test_every_table_that_can_hold_a_login_is_emptied() -> None:
    assert login_tables() >= {
        "users",
        "users_seeded",
        "user_sessions",
        "sessions",
        "upstox_login",
        "ctrader_credentials",
    }


def test_a_replays_books_are_the_last_backup_from_before_its_day(tmp_path: Path) -> None:
    src, kept = tmp_path / "live.sqlite", tmp_path / "backups"
    conn = _books(src)
    for day in (24, 26, 28):
        conn.execute("UPDATE config_versions SET tag = ?", (f"day {day}",))
        back_up(src, kept, date(2026, 12, day), keep=14)
    conn.close()

    main([str(src), str(tmp_path / "a.sqlite"), "--before", "2026-12-28"])
    assert _tags(tmp_path / "a.sqlite") == ["day 26"]

    with pytest.raises(SystemExit, match="from 2026-12-25 on"):  # none from before: says which
        main([str(src), str(tmp_path / "b.sqlite"), "--before", "2026-12-24"])
    assert not (tmp_path / "b.sqlite").exists()


def test_it_never_writes_over_a_database(tmp_path: Path) -> None:
    _books(tmp_path / "live.sqlite").close()
    connect(tmp_path / "try.sqlite").close()
    with pytest.raises(SystemExit, match="already"):
        main([str(tmp_path / "live.sqlite"), str(tmp_path / "try.sqlite")])
    with pytest.raises(SystemExit, match="no database"):
        main([str(tmp_path / "none.sqlite"), str(tmp_path / "c.sqlite")])
