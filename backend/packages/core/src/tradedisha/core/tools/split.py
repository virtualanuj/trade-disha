"""Divide a database from before the two files (spec §8.1). Run it once, with the app stopped.

    uv run python -m tradedisha.core.tools.split             # the database in .env
    uv run python -m tradedisha.core.tools.split --db PATH

The books (trades, the bank, signals, parameters, users, logins) are copied into a new file
that takes the database's name, and the file that was there becomes the recorded one beside
it (`<name>.recorded.sqlite`), with the books taken out. The ticks are never rewritten, so it
takes seconds and needs disk space only for the books. Run again after it was interrupted, it
carries on from where it stopped; on a database already divided it does nothing.
"""

from __future__ import annotations

import sqlite3
import sys
from argparse import ArgumentParser
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from tradedisha.core.appsettings import load_settings
from tradedisha.core.store.db import (
    LEGACY_VERSION,
    installed_schemas,
    recorded_path,
    recorded_tables,
)
from tradedisha.core.tools.compact import app_running

TAKEN_OUT = "books taken out of the recorded file"


class SplitError(RuntimeError):
    """The database cannot be divided as it stands; nothing was changed."""


@dataclass
class SplitResult:
    books_tables: int = 0
    recorded_tables: int = 0
    done: list[str] = field(default_factory=list)  # each step taken, in order


def _nothing() -> None:
    return None


def split(db: Path, *, after_renaming: Callable[[], None] = _nothing) -> SplitResult:
    """Divide `db` in steps, each safe to find already done. `after_renaming` is called once
    both files have their names (a test stops there)."""
    recorded, new = Path(recorded_path(db)), db.with_name(db.name + ".new")
    names = recorded_tables()
    result = SplitResult()
    if not db.exists() and new.exists() and recorded.exists():
        new.rename(db)  # stopped between the two renames
        result.done.append("the books' file named")
    elif _has_any(db, names):
        _refuse_other_installs(db)
        _fold_back(db, recorded, result)
        _copy_books(db, new, names)
        db.rename(recorded)
        new.rename(db)
        result.done.append("the books copied to their own file")
        after_renaming()
    if recorded.exists() and _take_books_out(recorded, names):
        result.done.append(TAKEN_OUT)
    result.books_tables = len(_tables(db))
    result.recorded_tables = len(_tables(recorded)) if recorded.exists() else 0
    return result


def _open(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path, isolation_level=None)


def _tables(path: Path) -> list[str]:
    conn = _open(path)
    try:
        return _names(conn, "main")
    finally:
        conn.close()


def _names(conn: sqlite3.Connection, schema: str) -> list[str]:
    rows = conn.execute(
        f"SELECT name FROM {schema}.sqlite_master"
        " WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    return [str(r[0]) for r in rows]


def _has_any(db: Path, names: set[str]) -> bool:
    return db.exists() and bool(set(_tables(db)) & names)


def _refuse_other_installs(db: Path) -> None:
    """Every package that made tables here must be installed: a table of one that is not
    would be taken for the books' and copied, its ticks with it."""
    conn = _open(db)
    try:
        made = {str(r[0]) for r in conn.execute("SELECT module FROM schema_versions")}
    finally:
        conn.close()
    missing = sorted(made - {s.name for s in installed_schemas()})
    if missing:
        raise SplitError(
            f"{db} holds the tables of packages this install lacks ({', '.join(missing)}):"
            " divide it from an install that has them (the repository: make split)"
        )


def _created(conn: sqlite3.Connection, schema: str, table: str) -> list[str]:
    """What made a table and its indexes, the table first."""
    rows = conn.execute(
        f"SELECT sql FROM {schema}.sqlite_master WHERE tbl_name = ? AND sql IS NOT NULL"
        " ORDER BY type = 'table' DESC",
        (table,),
    )
    return [str(r[0]) for r in rows]


def _fold_back(db: Path, recorded: Path, result: SplitResult) -> None:
    """The app, run on the one file, moves each recorded table that is empty into a recorded
    file of its own making. Those come back first, with any rows they have since, so the one
    file is whole again and can take the recorded file's name."""
    if not recorded.exists():
        return
    conn = _open(db)
    try:
        conn.execute("ATTACH DATABASE ? AS beside", (str(recorded),))
        here = set(_names(conn, "main"))
        for table in _names(conn, "beside"):
            if table in here:
                raise SplitError(f"{table} is in both {db} and {recorded}: nothing was changed")
        conn.execute("BEGIN")
        for table in _names(conn, "beside"):
            for sql in _created(conn, "beside", table):
                conn.execute(sql)
            conn.execute(f"INSERT INTO main.{table} SELECT * FROM beside.{table}")
        conn.execute("COMMIT")
        conn.execute("DETACH DATABASE beside")
    finally:
        conn.close()
    for file in (recorded, *(recorded.with_name(recorded.name + s) for s in ("-wal", "-shm"))):
        file.unlink(missing_ok=True)
    result.done.append("tables the app had moved brought back")


def _copy_books(db: Path, new: Path, names: set[str]) -> None:
    """Every table that is not a recorded one, with its rows and its indexes, into a new
    file made as the app makes one. (No table numbers its rows with AUTOINCREMENT, so there
    is no count of numbers given out to carry.)"""
    new.unlink(missing_ok=True)
    conn = _open(new)
    try:
        conn.execute("PRAGMA auto_vacuum=INCREMENTAL")  # before anything is written
        conn.execute("ATTACH DATABASE ? AS old", (str(db),))
        books = [t for t in _names(conn, "old") if t not in names]
        conn.execute("BEGIN")
        for table in books:
            made = _created(conn, "old", table)
            conn.execute(made[0])
            conn.execute(f"INSERT INTO main.{table} SELECT * FROM old.{table}")
            for index in made[1:]:
                conn.execute(index)
        conn.execute("COMMIT")
        for table in books:
            was, now = (
                int(conn.execute(f"SELECT COUNT(*) FROM {s}.{table}").fetchone()[0])
                for s in ("old", "main")
            )
            if was != now:
                raise SplitError(f"{table}: {was} rows became {now}; nothing was changed")
        conn.execute(f"PRAGMA user_version={LEGACY_VERSION}")
        conn.execute("DETACH DATABASE old")
        conn.execute("PRAGMA journal_mode=WAL")
    except BaseException:
        conn.close()
        new.unlink(missing_ok=True)
        raise
    conn.close()
    old = _open(db)  # its log folded in, so the file alone is the whole of it
    try:
        old.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    finally:
        old.close()


def _take_books_out(recorded: Path, names: set[str]) -> bool:
    """Drop from the recorded file every table that is not a recorded one, their pages
    overwritten: the logins and keys among them are in the books' file now, and nowhere
    else. False when there was none."""
    conn = _open(recorded)
    try:
        books = [t for t in _names(conn, "main") if t not in names]
        if not books:
            return False
        conn.execute("PRAGMA secure_delete=ON")
        conn.execute("BEGIN")
        for table in books:
            conn.execute(f"DROP TABLE {table}")
        conn.execute("COMMIT")
        conn.execute("PRAGMA incremental_vacuum").fetchall()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        return True
    finally:
        conn.close()


def main(argv: Sequence[str] | None = None) -> None:
    """Divide the database in `.env` or `--db`; exits early if it is missing or the app is up."""
    base = load_settings()
    parser = ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--db", type=Path, default=base.db_path, help="database file")
    args = parser.parse_args(argv)
    db: Path = args.db
    if not db.exists() and not db.with_name(db.name + ".new").exists():
        raise SystemExit(f"no database at {db}")
    if app_running(base.bind_host, base.bind_port):
        raise SystemExit(
            f"TradeDisha is running on {base.bind_host}:{base.bind_port}; stop it first, "
            "then run this again"
        )
    try:
        result = split(db)
    except SplitError as exc:
        raise SystemExit(str(exc)) from exc
    mb = 1024 * 1024
    recorded = Path(recorded_path(db))
    if not result.done:
        sys.stdout.write(f"{db} is already divided; nothing to do\n")
        return
    sys.stdout.write(
        f"{db}: {result.books_tables} tables, {db.stat().st_size / mb:,.1f} MB (the books)\n"
        f"{recorded}: {result.recorded_tables} tables,"
        f" {recorded.stat().st_size / mb:,.0f} MB (recorded)\n"
    )


if __name__ == "__main__":
    main()
