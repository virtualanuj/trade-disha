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
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path

SCHEMA_GROUP = "tradedisha.schemas"
LEGACY_VERSION = 18  # the last file of the legacy chain; `user_version` is kept at it


@dataclass(frozen=True)
class Schema:
    """One package's tables: its folder of `NNN_*.sql` files, applied in order."""

    name: str
    files: Path


CORE_SCHEMA = Schema("core", Path(__file__).parent / "migrations")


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


def connect(path: Path | str, schemas: Sequence[Schema] | None = None) -> sqlite3.Connection:
    """Open (creating if needed) with WAL and incremental vacuum, and apply the schemas'
    migrations: core's and `schemas` (`None`: every installed package's)."""
    if path != ":memory:":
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
        migrate(conn, installed_schemas() if schemas is None else schemas, path=path)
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


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _check_legacy(conn: sqlite3.Connection, path: Path | str) -> None:
    """A file without `schema_versions` must be new and empty, or the legacy chain's last
    version (adopted); anything else is refused, untouched."""
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()
    if version == LEGACY_VERSION or (version == 0 and int(tables[0]) == 0):
        return
    raise SchemaError(
        f"{path} is at schema {version}, from before E77.7 (this build adopts only"
        f" {LEGACY_VERSION}): open it once with a build before E77.7 (git checkout 4c562c5)"
        " to bring it up to date, or delete it"
    )


def migrate(
    conn: sqlite3.Connection, schemas: Sequence[Schema], *, path: Path | str = "database"
) -> None:
    """Apply each schema's files above its recorded version, core's first, each file in one
    transaction with its version, so a failing one leaves nothing behind."""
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
        for sql_file in sorted(schema.files.glob("*.sql")):
            version = int(sql_file.name.split("_", 1)[0])
            if version <= current:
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
