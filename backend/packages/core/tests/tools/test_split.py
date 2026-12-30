"""The split command (spec §8.1): a database from before the two files is divided once, the
app stopped. The file that was there becomes the recorded one and the books are copied out of
it, so the ticks are never rewritten."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tradedisha.core.store.db import (
    connect,
    installed_schemas,
    migrate,
    recorded_path,
    recorded_tables,
    unsplit,
)
from tradedisha.core.store.db import tables as db_tables
from tradedisha.core.tools import split as tool
from tradedisha.core.tools.split import SplitError, split

SECRET = "tok-9f3-never-in-the-recorded-file"
BOOKS = {
    "config_versions": 2,
    "paper_trade_levels": 2,
    "ctrader_credentials": 1,
    "users": 1,
}
RECORDED = {"bullion_ticks": 3, "ticks": 2, "feed_events": 1}


def _one_file(path: Path) -> None:
    """A database from before the two files, with books and recorded rows in the one."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
    conn.execute("PRAGMA journal_mode=WAL")
    migrate(conn, installed_schemas())
    for version in (1, 2):
        conn.execute(
            "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
            " VALUES (?, 't', 1, 'seed', '{}')",
            (version,),
        )
    for _ in range(2):
        conn.execute(
            "INSERT INTO paper_trade_levels (trade_id, ts, target, stop, ltp, source)"
            " VALUES ('t1', 1, 2.0, 1.0, 1.5, 'entry')"
        )
    conn.execute(
        "INSERT INTO ctrader_credentials (client_secret, saved_at, source) VALUES (?, 1, 'saved')",
        (SECRET,),
    )
    conn.execute("INSERT INTO users (name, secret, created_ts) VALUES ('asha', ?, 1)", (SECRET,))
    for ts in (1, 2, 3):
        conn.execute("INSERT INTO bullion_ticks (key, ts, ltp) VALUES ('MCX_FO|1', ?, 9.5)", (ts,))
    for ts in (1, 2):
        conn.execute("INSERT INTO ticks (key, ts, ltp) VALUES ('NSE_INDEX|N', ?, 9.5)", (ts,))
    conn.execute("INSERT INTO feed_events (ts, kind, detail) VALUES (1, 'session_start', 'd')")
    conn.close()


def _counts(path: Path | str) -> dict[str, int]:
    conn = sqlite3.connect(path)
    try:
        names = [
            str(r[0])
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            if not str(r[0]).startswith("sqlite_")
        ]
        return {n: int(conn.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0]) for n in names}
    finally:
        conn.close()


def _bytes(path: Path | str) -> bytes:
    file = Path(path)
    return b"".join(
        f.read_bytes() for f in (file, file.with_name(file.name + "-wal")) if f.exists()
    )


def test_the_books_go_to_their_own_file_and_what_was_recorded_stays(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    _one_file(db)
    inode = db.stat().st_ino

    result = split(db)

    books, recorded = _counts(db), _counts(recorded_path(db))
    assert not set(books) & recorded_tables()
    assert set(recorded) == recorded_tables()
    assert {t: books[t] for t in BOOKS} == BOOKS
    assert {t: recorded[t] for t in RECORDED} == RECORDED
    assert Path(recorded_path(db)).stat().st_ino == inode  # the file that was there, not a copy
    assert (result.books_tables, result.recorded_tables) == (len(books), len(recorded))
    assert not db.with_name(db.name + ".new").exists()


def test_the_app_opens_the_two_as_one_with_nothing_lost(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    _one_file(db)
    split(db)

    conn = connect(db)
    assert unsplit(conn) == []
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
    for table, rows in (BOOKS | RECORDED).items():
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == rows
    for schema in ("main", "recorded"):
        assert conn.execute(f"PRAGMA {schema}.auto_vacuum").fetchone()[0] == 2
        assert conn.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] == "wal"
    plan = conn.execute(
        "EXPLAIN QUERY PLAN SELECT * FROM paper_trade_levels WHERE trade_id = 't1'"
    ).fetchall()
    assert "USING INDEX" in str([tuple(r) for r in plan]).upper()  # its indexes came too
    conn.close()


def test_no_secret_is_left_in_the_recorded_file(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    _one_file(db)
    assert SECRET.encode() in _bytes(db)

    split(db)

    assert SECRET.encode() in _bytes(db)
    assert SECRET.encode() not in _bytes(recorded_path(db))


def test_a_database_already_divided_is_left_alone(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    _one_file(db)
    split(db)
    before = (_bytes(db), _counts(recorded_path(db)))

    again = split(db)

    assert again.done == []
    assert (_bytes(db), _counts(recorded_path(db))) == before


def test_tables_the_app_already_moved_while_empty_come_back_with_their_rows(
    tmp_path: Path,
) -> None:
    """The app ran on the one file: it moved the recorded tables that were empty, and one of
    them has rows since."""
    db = tmp_path / "live.sqlite"
    _one_file(db)
    conn = connect(db)
    assert "candles_1m" not in unsplit(conn)
    conn.execute(
        "INSERT INTO candles_1m (key, minute_ts, o, h, l, c, v, synthetic)"
        " VALUES ('k', 60000, 1, 1, 1, 1, 0, 0)"
    )
    conn.close()

    split(db)

    recorded = _counts(recorded_path(db))
    assert recorded["candles_1m"] == 1
    assert {t: recorded[t] for t in RECORDED} == RECORDED
    assert set(recorded) == recorded_tables()


def test_a_split_that_stopped_after_the_files_were_named_is_finished(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    _one_file(db)
    with pytest.raises(RuntimeError, match="stopped"):
        split(db, after_renaming=_stop)
    assert set(BOOKS) <= set(_counts(recorded_path(db)))  # the books are still in it too

    result = split(db)

    assert "books taken out of the recorded file" in result.done
    assert not set(_counts(recorded_path(db))) & set(BOOKS)
    assert {t: _counts(db)[t] for t in BOOKS} == BOOKS


def _stop() -> None:
    raise RuntimeError("stopped")


def test_a_database_of_packages_this_install_lacks_is_refused_untouched(tmp_path: Path) -> None:
    db = tmp_path / "live.sqlite"
    _one_file(db)
    raw = sqlite3.connect(db, isolation_level=None)
    raw.execute("INSERT INTO schema_versions (module, version) VALUES ('elsewhere', 1)")
    raw.close()
    before = _counts(db)

    with pytest.raises(SplitError, match="elsewhere"):
        split(db)

    assert _counts(db) == before
    assert not Path(recorded_path(db)).exists()


def test_the_command_refuses_while_the_app_is_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "live.sqlite"
    _one_file(db)
    monkeypatch.setattr(tool, "app_running", lambda host, port: True)
    with pytest.raises(SystemExit, match="stop it first"):
        tool.main(["--db", str(db)])
    assert "bullion_ticks" in db_tables(sqlite3.connect(db))
