"""Connection setup, and each package's numbered SQL migrations (spec §9.1).

Every package that has tables ships them as `store/migrations/NNN_*.sql`, tracked per
package in `schema_versions`. Core's run first, always; the others are found through the
`tradedisha.schemas` entry points, so this module imports no market or connector. An app
opens the database with its own packages' schemas alone (`core:main.py:build_state`), so a
file the bullion app made has no NSE tables until the full or nse app opens it.

A database made by the legacy chain (one list of files, 001-018, tracked by `PRAGMA
user_version`) is adopted when it stands at 18: the baselines create only what is missing,
which is nothing. One below or above 18 is refused. `user_version` itself stays at 18 from
then on, so a build from before the split sees the file as current and runs no old ALTER.

The database is two files on one connection: the books (what was decided and traded, the
parameters, the users and the logins), and beside it what was recorded off the feed, attached
as `recorded` (`<name>.recorded.sqlite`). Each package says which of its tables are recorded
(`Schema.recorded`); every statement names a table plainly, and SQLite finds the file. A
shipped file creates its tables in the books, and each recorded one is moved over while it is
empty. A file from before the two is opened as it is, its recorded tables where they were,
until `tradedisha.core.tools.split` divides it.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path

SCHEMA_GROUP = "tradedisha.schemas"
LEGACY_VERSION = 18  # the last file of the legacy chain; `user_version` is kept at it
RECORDED = "recorded"  # the attached file's name on the connection
MEMORY = ":memory:"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Schema:
    """One package's tables: its folder of `NNN_*.sql` files, applied in order. `recorded`
    names those that hold what came off the feed and what was worked out from it minute by
    minute: the bulk of the database, kept in the file beside the books."""

    name: str
    files: Path
    recorded: tuple[str, ...] = ()


CORE_SCHEMA = Schema(
    "core",
    Path(__file__).parent / "migrations",
    recorded=(
        "bullion_ticks",
        "candles_1m",
        "bias_minutes",
        "tick_owners",
        "prune_marks",
        "market_days",
        "feed_events",
        "latency_samples",
    ),
)


class SchemaError(RuntimeError):
    """The file is not a database this build can open (spec §9.1)."""


def installed_schemas(names: Sequence[str] | None = None) -> list[Schema]:
    """Core's schema, then the named packages' that have one (a package with no tables has
    none). `None`: every installed package's, by name."""
    found: dict[str, Schema] = {}
    for ep in entry_points(group=SCHEMA_GROUP):
        schema = ep.load()
        if isinstance(schema, Schema):
            found[ep.name] = schema
    wanted = sorted(found) if names is None else [n for n in names if n != CORE_SCHEMA.name]
    return [CORE_SCHEMA, *(found[n] for n in wanted if n in found)]


def recorded_path(path: Path | str) -> Path | str:
    """The file beside the books that holds what was recorded: `live.recorded.sqlite` for
    `live.sqlite`."""
    if str(path) == MEMORY:
        return MEMORY
    books = Path(path)
    return books.with_name(f"{books.stem}.{RECORDED}{books.suffix}")


def database_files(path: Path) -> list[Path]:
    """Every file a database is on disk: the books and the recorded file, each with the two
    WAL keeps beside it. For what makes a database afresh or lists a folder of them."""
    both = (path, Path(recorded_path(path)))
    return [f.with_name(f.name + end) for f in both for end in ("", "-wal", "-shm")]


def is_books(path: Path) -> bool:
    """A database's own file, by its name: not the recorded file beside one."""
    return not path.stem.endswith(f".{RECORDED}")


def recorded_tables(schemas: Sequence[Schema] | None = None) -> set[str]:
    """The tables the schemas keep in the recorded file (`None`: every installed package's)."""
    found = installed_schemas() if schemas is None else [CORE_SCHEMA, *schemas]
    return {table for schema in found for table in schema.recorded}


def tables(conn: sqlite3.Connection) -> set[str]:
    """Every table the connection has, in either file."""
    names: set[str] = set()
    for schema in ("main", RECORDED) if _attached(conn) else ("main",):
        found = conn.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type = 'table'")
        names |= {str(r[0]) for r in found}
    return names


def schema_of(conn: sqlite3.Connection, table: str) -> str:
    """The file a table is in, as SQLite names it on this connection: `main` (the books, and
    a file from before the two) or `recorded`. For the statements that name a file, such as a
    PRAGMA; a query names the table alone."""
    return "main" if _has_table(conn, table) else RECORDED


def unsplit(conn: sqlite3.Connection) -> list[str]:
    """The recorded tables still in the books' file: those of a database from before the
    two files, which `tradedisha.core.tools.split` moves. Empty for one that is divided."""
    return sorted(t for t in recorded_tables() if _has_table(conn, t))


def read_only(path: Path | str) -> sqlite3.Connection:
    """A reader's own connection to both files, which can write neither; beside the app, as
    WAL lets it. The recorded file is attached where there is one."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    beside = recorded_path(path)
    if Path(beside).exists():
        conn.execute(f"ATTACH DATABASE ? AS {RECORDED}", (f"file:{beside}?mode=ro",))
    return conn


def connect(path: Path | str, schemas: Sequence[Schema] | None = None) -> sqlite3.Connection:
    """Open both files (creating them if needed) with WAL and incremental vacuum, and apply
    the schemas' migrations: core's and `schemas` (`None`: every installed package's)."""
    if str(path) != MEMORY:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        # Before any pragma: switching to WAL rewrites the header, and a refused file must be
        # left exactly as it was.
        if not _has_table(conn, "schema_versions"):
            _check_legacy(conn, path)
        # Then auto_vacuum only takes on a file before anything is written to it, and
        # switching to WAL writes the header. An older file made the other way round has
        # auto_vacuum off until `tradedisha.core.tools.compact` rewrites it.
        conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _attach(conn, path)
        used = installed_schemas() if schemas is None else schemas
        _make_again(conn, used, path)
        migrate(conn, used, path=path)
        left = unsplit(conn)
        if left:
            log.warning(
                "%s is one file from before the books and the recorded data were two (%s"
                " are in it): it runs as it is, without the daily backup, until it is"
                " divided with `make split`, the app stopped",
                path,
                ", ".join(left),
            )
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """The block's writes as one commit, or none of them if it raises. Inside an open
    transaction it is part of that one.

    For a block that writes several rows: the connection is in autocommit mode, where
    `with conn:` opens nothing and each row of an `executemany` commits alone. Never await
    inside it: the app shares one connection, so another task's writes would join in."""
    inside = conn.in_transaction
    if inside:
        yield
        return
    conn.execute("BEGIN")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:  # SQLite has already rolled back after some errors
            conn.execute("ROLLBACK")
        raise


def schema_versions(conn: sqlite3.Connection) -> dict[str, int]:
    """Each package's applied migration number, by package."""
    rows = conn.execute("SELECT module, version FROM schema_versions ORDER BY module")
    return {str(m): int(v) for m, v in rows}


def _has_table(conn: sqlite3.Connection, name: str, schema: str = "main") -> bool:
    row = conn.execute(
        f"SELECT 1 FROM {schema}.sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _attached(conn: sqlite3.Connection) -> bool:
    return any(str(r[1]) == RECORDED for r in conn.execute("PRAGMA database_list"))


def _attach(conn: sqlite3.Connection, path: Path | str) -> None:
    """Attach the recorded file, made as the books' is: incremental vacuum before WAL."""
    conn.execute(f"ATTACH DATABASE ? AS {RECORDED}", (str(recorded_path(path)),))
    conn.execute(f"PRAGMA {RECORDED}.auto_vacuum=INCREMENTAL")
    conn.execute(f"PRAGMA {RECORDED}.journal_mode=WAL")
    conn.execute(f"PRAGMA {RECORDED}.synchronous=NORMAL")


_CREATED = re.compile(r"^CREATE\s+(TABLE|(?:UNIQUE\s+)?INDEX)\s+", re.IGNORECASE)


def _hand_over(conn: sqlite3.Connection, names: set[str]) -> None:
    """Move each recorded table a shipped file has just made in the books to the recorded
    file, with its indexes, while it is empty. One with rows is a database from before the
    two files and stays; one the recorded file already has is only dropped."""
    for table in sorted(names):
        if not _has_table(conn, table) or conn.execute(f"SELECT 1 FROM main.{table}").fetchone():
            continue
        made = conn.execute(
            "SELECT sql FROM main.sqlite_master WHERE tbl_name = ? AND sql IS NOT NULL"
            " ORDER BY type = 'table' DESC",
            (table,),
        ).fetchall()
        with transaction(conn):
            if not _has_table(conn, table, RECORDED):
                for (sql,) in made:
                    conn.execute(_CREATED.sub(lambda m: f"CREATE {m[1]} {RECORDED}.", str(sql)))
            conn.execute(f"DROP TABLE main.{table}")


def _make_again(conn: sqlite3.Connection, schemas: Sequence[Schema], path: Path | str) -> None:
    """Books that say a recorded table was made, and no such table: their recorded file is
    lost, as when a backup is put back on a new disk (spec §9.3). Its tables are made again,
    empty and as they were at the books' versions, so a later file finds them to change."""
    if not _has_table(conn, "schema_versions"):
        return  # a new database, or one from the legacy chain, which has them all
    done = schema_versions(conn)
    made = {t for s in [CORE_SCHEMA, *schemas] if s.name in done for t in s.recorded}
    lacking = made - tables(conn)
    if not lacking:
        return
    as_then = sqlite3.connect(MEMORY, isolation_level=None)
    try:
        _attach(as_then, MEMORY)
        migrate(as_then, schemas, upto=done)
        rows = as_then.execute(
            f"SELECT tbl_name, sql FROM {RECORDED}.sqlite_master WHERE sql IS NOT NULL"
            " ORDER BY type = 'table' DESC"
        ).fetchall()
    finally:
        as_then.close()
    again = sorted({str(table) for table, _ in rows} & lacking)
    with transaction(conn):
        for table, sql in rows:
            if table in lacking:
                conn.execute(_CREATED.sub(lambda m: f"CREATE {m[1]} {RECORDED}.", str(sql)))
    if again:  # none, when a file still to be applied is what makes them
        log.warning(
            "%s has no recorded data beside it: its tables are made again, empty (%s)",
            path,
            ", ".join(again),
        )


def _check_legacy(conn: sqlite3.Connection, path: Path | str) -> None:
    """A file without `schema_versions` must be new and empty, or the legacy chain's last
    version (adopted); anything else is refused, untouched."""
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()
    if version == LEGACY_VERSION or (version == 0 and int(tables[0]) == 0):
        return
    raise SchemaError(
        f"{path} is at schema {version}, which this build cannot adopt (only"
        f" {LEGACY_VERSION}): open it once with the build at git commit 4c562c5"
        " to bring it up to date, or delete it"
    )


def migrate(
    conn: sqlite3.Connection,
    schemas: Sequence[Schema],
    *,
    path: Path | str = "database",
    upto: Mapping[str, int] | None = None,
) -> None:
    """Apply each schema's files above its recorded version, core's first, each file in one
    transaction with its version, so a failing one leaves nothing behind. `upto` stops each
    package at a version (0 for one it does not name): the tables as they were then."""
    if not _has_table(conn, "schema_versions"):
        _check_legacy(conn, path)
        conn.executescript(
            "BEGIN;\n"
            "CREATE TABLE schema_versions (\n"
            "    module  TEXT PRIMARY KEY,\n"
            "    version INTEGER NOT NULL\n"
            ");\n"
            f"PRAGMA user_version={LEGACY_VERSION};\n"
            "COMMIT;"
        )
    done = schema_versions(conn)
    # core's first, always: its own folder unless the caller gave one (a test's cut copy)
    core = next((s for s in schemas if s.name == CORE_SCHEMA.name), CORE_SCHEMA)
    ordered = [core, *(s for s in schemas if s.name != CORE_SCHEMA.name)]
    for schema in ordered:
        current = done.get(schema.name, 0)
        files = sorted(schema.files.glob("*.sql"))
        newest = max((int(f.name.split("_", 1)[0]) for f in files), default=0)
        if current > newest:  # an earlier build, put back over a database it cannot know
            raise SchemaError(
                f"{path}: {schema.name}'s tables are at version {current}, made by a later"
                f" build; this one knows them to {newest}. Run that build, or a newer one."
            )
        for sql_file in files:
            version = int(sql_file.name.split("_", 1)[0])
            if version <= current or (upto is not None and version > upto.get(schema.name, 0)):
                continue
            # executescript commits any open transaction and runs the file as one batch;
            # wrap the file in BEGIN/COMMIT ourselves so a failing one leaves nothing behind.
            try:
                conn.executescript(
                    f"BEGIN;\n{sql_file.read_text()}\n;\n"
                    "INSERT INTO schema_versions (module, version)"
                    f" VALUES ('{schema.name}', {version})"
                    " ON CONFLICT (module) DO UPDATE SET version = excluded.version;\n"
                    "COMMIT;"
                )
            except sqlite3.Error:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
    if _attached(conn):
        _hand_over(conn, {t for s in ordered for t in s.recorded})
