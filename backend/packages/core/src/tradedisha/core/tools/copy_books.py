"""Copy the books for a trial run (`make try BOOKS=1`): the trades, the bank, the signals and the
parameters, without a login of any kind.

    uv run python -m tradedisha.core.tools.copy_books LIVE.sqlite TRIAL.sqlite
    uv run python -m tradedisha.core.tools.copy_books LIVE.sqlite TRIAL.sqlite --before 2026-12-28

`--before` is for a replay of that day: its books are the newest daily backup (spec §9.3) from
before it, as today's would hold trades the replayed day has not come to. The database copied is
only read, and may be in use.
"""

from __future__ import annotations

import sqlite3
import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

from tradedisha.core.connections.connector import installed_connectors
from tradedisha.core.store.backup import backups
from tradedisha.core.store.db import MEMORY, connect, installed_schemas, tables, transaction

# who may sign in, and where they are signed in (spec §10.6)
USER_TABLES = frozenset({"users", "users_seeded", "user_sessions"})


def _made_by(package: str | None) -> set[str]:
    """The tables a database has with core's migrations and, if named, the package's."""
    conn = connect(MEMORY, installed_schemas([package] if package else []))
    try:
        return tables(conn)
    finally:
        conn.close()


def login_tables() -> set[str]:
    """Every table that can hold a login: the users', and all a connector keeps."""
    core = _made_by(None)
    return set(USER_TABLES).union(*(_made_by(name) - core for name in installed_connectors()))


def _source(db: Path, folder: Path, before: date | None) -> Path:
    """The books as they are, or the newest backup from before a day."""
    if not db.is_file():
        raise SystemExit(f"no database at {db}")
    if before is None:
        return db
    kept = backups(db, folder)
    earlier = [day for day in kept if day < before]
    if not earlier:
        first = f"from {min(kept) + timedelta(days=1)} on" if kept else "once there is one"
        raise SystemExit(
            f"no backup of the books from before {before} in {folder}:"
            f" a replay can have them {first}"
        )
    return kept[max(earlier)]


def copy_books(src: Path, dst: Path) -> None:
    """The books at `src` into a new file, brought up to this build's tables, every login
    taken out and its bytes with it."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    copy = sqlite3.connect(dst)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    conn = connect(dst)
    try:
        with transaction(conn):
            conn.execute("UPDATE disclaimer_acceptances SET user_id = NULL")
            conn.execute("DELETE FROM user_sessions")  # it names its user
            for table in sorted(login_tables() & tables(conn)):
                conn.execute(f"DELETE FROM {table}")
        conn.execute("VACUUM main")  # a deleted row's bytes stay in the file until then
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    finally:
        conn.close()


def main(argv: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("src", type=Path, help="the database whose books are copied")
    parser.add_argument("dst", type=Path, help="the new database")
    parser.add_argument("--before", type=date.fromisoformat, help="a replay's day (YYYY-MM-DD)")
    parser.add_argument("--backups", type=Path, help="backups folder (beside SRC by default)")
    args = parser.parse_args(argv)
    dst: Path = args.dst
    if dst.exists():
        raise SystemExit(f"{dst} is there already")
    src = _source(args.src, args.backups or args.src.parent / "backups", args.before)
    try:
        copy_books(src, dst)
    except BaseException:
        dst.unlink(missing_ok=True)  # never one with a login left in it
        raise
    sys.stdout.write(f"the books are those of {src}\n")


if __name__ == "__main__":
    main()
