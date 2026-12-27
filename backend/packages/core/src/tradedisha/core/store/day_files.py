"""Earlier days' market data in day files, read through DuckDB (spec §9.4).

SQLite holds the day being recorded. A finished day of a moved table is **moved** into a
**day file**: one Parquet file per table and IST day, in a folder beside the database
(`live.days/ticks/2026-12-24.parquet` for `live.sqlite`), a tenth of its size in SQLite. The
day is then read from its file, by the same readers (`TickStore`, `BiasStore`), and is no
longer in SQLite. Nothing is stored in a DuckDB database: DuckDB is the engine that writes
and reads the files.

A file is written whole under another name and renamed, so a file that exists is complete,
and it carries the version it was written at. Day files stay as they were written: a
migration that changes rows already stored reaches only the days still in SQLite, so it
must bring a step here that rewrites the files the same way (`STEPS`, `ROW_CHANGES`; a test
reads every migration file). A file below its table's version is rewritten before it is
read, and never read as it is.
"""

from __future__ import annotations

import csv
import sqlite3
import tempfile
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.store.db import MEMORY, schema_of

FOLDER = "days"  # `live.days` beside `live.sqlite`
SUFFIX = ".parquet"
VERSION_KEY = "tradedisha_version"
SEQ = "seq"  # a tick's rowid in SQLite: of ticks at one moment, the order they came in
COMPARE_ROWS = 50_000  # rows held at once while a file is checked against SQLite
DEFAULT_MEMORY_MB = 256


@dataclass(frozen=True)
class Moved:
    """A table whose finished days are moved: its time column, the order of a file's rows
    and whether a row's SQLite rowid is kept (`seq`). Rows of a table without it have a key
    of their own (`order`), and a day's row written again replaces the file's."""

    table: str
    time: str
    order: tuple[str, ...]
    seq: bool = True


MOVED: dict[str, Moved] = {
    m.table: m
    for m in (
        Moved("ticks", "ts", ("key", "ts", SEQ)),
        Moved("bullion_ticks", "ts", ("key", "ts", SEQ)),
        Moved("share_ticks", "ts", ("key", "ts", SEQ)),
        Moved("bias_minutes", "minute_ts", ("idx", "minute_ts"), seq=False),
    )
}

# The version each table's files are written at. A migration that changes stored rows of a
# moved table raises its table's version and gives the step to it: DuckDB SQL over `{t}`,
# the file as it is, that returns every column of the file as it must be.
VERSIONS: dict[str, int] = dict.fromkeys(MOVED, 1)
STEPS: dict[str, dict[int, str]] = {}
# Every shipped migration that does more to a moved table than create it, index it or add a
# column, as `<package>/<file name>`, with what it means for the day files: "step <table>
# <version>" or the reason they need none.
ROW_CHANGES: dict[str, str] = {
    "core/004_tick_owners.sql": (
        "only reads bullion_ticks, to give the ticks of that time their owners; it ran on"
        " every database before any day was moved"
    ),
}

_SQLITE_TYPES = {"INTEGER": "BIGINT", "REAL": "DOUBLE", "TEXT": "VARCHAR", "BLOB": "BLOB"}


class DayFileError(RuntimeError):
    """A day could not be moved, or its file cannot be read as it is."""


class StaleDayFileError(DayFileError):
    """The file was written at another version than this build's: rewritten first
    (`upgrade`), never read as it is."""


def day_span(day: date) -> tuple[int, int]:
    """[start, end) epoch-ms of an IST calendar day."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=IST)
    return ist_to_ms(start), ist_to_ms(start + timedelta(days=1))


def days_folder(db_path: Path | str) -> Path | None:
    """Where a database's day files are: `live.days` beside `live.sqlite`; none for one in
    memory."""
    if str(db_path) in (MEMORY, ""):
        return None
    books = Path(db_path)
    return books.with_name(f"{books.stem}.{FOLDER}")


def folder_of(conn: sqlite3.Connection) -> Path | None:
    """`days_folder` of the database a connection has open."""
    for _, name, file in conn.execute("PRAGMA database_list"):
        if name == "main":
            return days_folder(file or MEMORY)
    return None


# -- DuckDB ---------------------------------------------------------------------------

_lock = threading.Lock()
_memory_mb = DEFAULT_MEMORY_MB
_shared: duckdb.DuckDBPyConnection | None = None


def configure(memory_mb: int) -> None:
    """The most memory DuckDB may take in this process; before its first use."""
    global _memory_mb, _shared  # noqa: PLW0603
    with _lock:
        _memory_mb = memory_mb
        _shared = None


def duck() -> duckdb.DuckDBPyConnection:
    """A cursor of this process's one DuckDB, which holds nothing: it reads and writes
    files. One thread and a set memory, so a whole day sorted never crowds the app."""
    global _shared  # noqa: PLW0603
    with _lock:
        if _shared is None:
            spill = Path(tempfile.gettempdir()) / "tradedisha-duckdb"  # a sort too big for it
            _shared = duckdb.connect(
                ":memory:",
                config={
                    "memory_limit": f"{_memory_mb}MB",
                    "threads": 1,
                    "temp_directory": str(spill),
                },
            )
            _shared.execute("SET preserve_insertion_order = false")
        return _shared.cursor()


def _lit(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


@dataclass(frozen=True)
class FileInfo:
    columns: tuple[str, ...]
    version: int
    rows: int


@lru_cache(maxsize=4096)
def _info(path: str, _mtime_ns: int, _size: int) -> FileInfo:
    cur = duck()
    columns = tuple(
        str(r[0])
        for r in cur.execute(f"DESCRIBE SELECT * FROM read_parquet({_lit(Path(path))})").fetchall()
    )
    meta = dict(
        cur.execute(
            "SELECT decode(key), decode(value) FROM parquet_kv_metadata(?)", [path]
        ).fetchall()
    )
    rows = cur.execute("SELECT count(*) FROM read_parquet(?)", [path]).fetchone()
    return FileInfo(columns, int(meta.get(VERSION_KEY, 0)), int(rows[0]) if rows else 0)


@lru_cache(maxsize=4096)
def _key_counts(path: str, _mtime_ns: int, _size: int) -> tuple[tuple[str, int], ...]:
    rows = duck().execute(
        "SELECT key, count(*) FROM read_parquet(?) GROUP BY key ORDER BY key", [path]
    )
    return tuple((str(k), int(n)) for k, n in rows.fetchall())


class DayFiles:
    """One moved table's day files. Without a folder (a database in memory) it has none."""

    def __init__(self, folder: Path | None, table: str) -> None:
        self.table = table
        self.moved = MOVED[table]
        self.folder = folder / table if folder is not None else None

    @classmethod
    def of(cls, conn: sqlite3.Connection, table: str) -> DayFiles:
        """The day files of the database `conn` has open."""
        return cls(folder_of(conn), table)

    def file(self, day: date) -> Path:
        if self.folder is None:
            raise DayFileError("a database in memory has no day files")
        return self.folder / f"{day.isoformat()}{SUFFIX}"

    def has(self, day: date) -> bool:
        return self.folder is not None and self.file(day).exists()

    def days(self) -> list[date]:
        """The moved days, oldest first."""
        if self.folder is None or not self.folder.is_dir():
            return []
        out = []
        for f in self.folder.glob(f"*{SUFFIX}"):
            try:
                out.append(date.fromisoformat(f.name.removesuffix(SUFFIX)))
            except ValueError:
                continue
        return sorted(out)

    def info(self, day: date, file: Path | None = None) -> FileInfo:
        f = file or self.file(day)
        stat = f.stat()
        return _info(str(f), stat.st_mtime_ns, stat.st_size)

    def rows(self, day: date) -> int:
        return self.info(day).rows

    def key_counts(self, day: date) -> dict[str, int]:
        """How many rows each key has on a moved day."""
        f = self.file(day)
        stat = f.stat()
        return dict(_key_counts(str(f), stat.st_mtime_ns, stat.st_size))

    def bytes(self) -> int:
        """What the table's day files take on disk."""
        return sum(self.file(d).stat().st_size for d in self.days())

    def source(self, day: date, cols: Sequence[str], file: Path | None = None) -> str:
        """The day's file as a table expression with exactly `cols`: one the file was written
        before is empty in every row, as it is in SQLite's rows of that time. `file`: the
        day's file under another name, before it takes its place."""
        f = file or self.file(day)
        info = self.info(day, f)
        if info.version != VERSIONS[self.table]:
            raise StaleDayFileError(
                f"{f} is at version {info.version}, this build reads"
                f" {VERSIONS[self.table]}: run the move of market data"
            )
        picked = ", ".join(c if c in info.columns else f"NULL AS {c}" for c in cols)
        return f"(SELECT {picked} FROM read_parquet({_lit(f)}))"

    def select(
        self,
        day: date,
        cols: Sequence[str],
        sql: str,
        params: Sequence[object] = (),
        *,
        file: Path | None = None,
    ) -> duckdb.DuckDBPyConnection:
        """Run `sql` (DuckDB's) with `{t}` as the day's file holding `cols`; the open result."""
        return duck().execute(sql.format(t=self.source(day, cols, file)), list(params))

    def remove(self, day: date) -> None:
        self.file(day).unlink(missing_ok=True)

    # -- writing -------------------------------------------------------------------

    def _copy(self, query: str, day: date, version: int) -> Path:
        """Write a query's rows, in the file's order, beside the day's file; the new file."""
        target = self.file(day)
        target.parent.mkdir(parents=True, exist_ok=True)
        fresh = target.with_name(target.name + ".tmp")
        fresh.unlink(missing_ok=True)
        duck().execute(
            f"COPY (SELECT * FROM ({query}) ORDER BY {', '.join(self.moved.order)})"
            f" TO {_lit(fresh)} (FORMAT parquet, COMPRESSION zstd,"
            f" KV_METADATA {{{VERSION_KEY}: '{version}'}})"
        )
        return fresh

    def write(self, src: sqlite3.Connection, day: date) -> int:
        """Copy a day of the table out of SQLite into its day file and check it, row by row;
        returns the file's rows. SQLite is only read. A day already in a file: for ticks the
        rows still in SQLite must be the file's (a move stopped before its delete); for a
        table whose rows are written again, SQLite's replace the file's."""
        if self.has(day) and self.info(day).version != VERSIONS[self.table]:
            self.upgrade(day)
        if self.has(day) and self.moved.seq:
            self.check(src, day)
            return self.rows(day)
        cols = _columns(src, self.table)
        names = [c for c, _ in cols]
        folder = self.file(day).parent
        folder.mkdir(parents=True, exist_ok=True)
        sheet = folder / f"{day.isoformat()}.csv.tmp"
        try:
            _to_csv(src, self.moved, cols, day, sheet)
            spec = ", ".join(f"'{c}': '{'VARCHAR' if t == 'BLOB' else t}'" for c, t in cols)
            read = ", ".join(f"unhex({c}) AS {c}" if t == "BLOB" else c for c, t in cols)
            query = (
                f"SELECT {read} FROM read_csv({_lit(sheet)}, header = false,"
                f" columns = {{{spec}}}, nullstr = '', quote = '\"', escape = '\"')"
            )
            if self.has(day):  # rows written again: SQLite's replace the file's
                keys = ", ".join(self.moved.order)
                old = self.source(day, names)
                query = (
                    f"SELECT * FROM ({query}) UNION ALL SELECT * FROM {old} o"
                    f" WHERE NOT EXISTS (SELECT 1 FROM ({query}) n WHERE ({keys})"
                    f" = ({', '.join(f'o.{k}' for k in self.moved.order)}))"
                )
            fresh = self._copy(query, day, VERSIONS[self.table])
        finally:
            sheet.unlink(missing_ok=True)
        try:
            self.check(src, day, fresh)  # before it takes the day's place
            fresh.replace(self.file(day))
        except BaseException:
            fresh.unlink(missing_ok=True)
            raise
        return self.rows(day)

    def check(self, src: sqlite3.Connection, day: date, file: Path | None = None) -> None:
        """Every row of the day in SQLite is in the day's file, equal in every column; for
        ticks the file holds no other. Raises `DayFileError` otherwise."""
        f = file or self.file(day)
        cols = _columns(src, self.table)
        names = [c for c, _ in cols]
        want = _sqlite_rows(src, self.moved, names, day)
        if self.moved.seq:
            in_order = f"SELECT * FROM {{t}} ORDER BY {self.moved.time}, {SEQ}"
            have = self.select(day, names, in_order, file=f)
            n = 0
            while True:
                a, b = have.fetchmany(COMPARE_ROWS), want.fetchmany(COMPARE_ROWS)
                if a != b:
                    raise DayFileError(f"{f} differs from {self.table} near row {n}")
                if not a:
                    return
                n += len(a)
        at = [names.index(k) for k in self.moved.order]
        held = {
            tuple(r[i] for i in at): r
            for r in self.select(day, names, "SELECT * FROM {t}", file=f).fetchall()
        }
        for row in want:
            if held.get(tuple(row[i] for i in at)) != tuple(row):
                raise DayFileError(f"{f} differs from {self.table}")

    def upgrade(self, day: date) -> None:
        """Rewrite a file below its table's version through the steps to it, each keeping
        every row."""
        info = self.info(day)
        want = VERSIONS[self.table]
        if info.version > want:
            raise StaleDayFileError(f"{self.file(day)} was written by a later build")
        for version in range(info.version + 1, want + 1):
            step = STEPS.get(self.table, {}).get(version)
            if step is None:
                raise StaleDayFileError(f"no step takes {self.table}'s day files to {version}")
            before = self.rows(day)
            fresh = self._copy(step.format(t=f"read_parquet({_lit(self.file(day))})"), day, version)
            fresh.replace(self.file(day))
            if self.rows(day) != before:
                raise DayFileError(f"{self.file(day)}: the step to {version} lost rows")

    def drop_keys(self, day: date, keys: Sequence[str]) -> int:
        """Take some keys' rows out of a moved day (a prune); the file goes when nothing is
        left. Returns the rows taken out."""
        counts = self.key_counts(day)
        gone = sum(counts.get(k, 0) for k in set(keys))
        if not set(counts) - set(keys):
            self.remove(day)
            return gone
        marks = ", ".join("?" * len(keys))
        target = self.file(day)
        fresh = target.with_name(target.name + ".tmp")
        duck().execute(
            f"COPY (SELECT * FROM read_parquet({_lit(target)}) WHERE key NOT IN ({marks})"
            f" ORDER BY {', '.join(self.moved.order)}) TO {_lit(fresh)}"
            f" (FORMAT parquet, COMPRESSION zstd,"
            f" KV_METADATA {{{VERSION_KEY}: '{self.info(day).version}'}})",
            list(keys),
        )
        fresh.replace(target)
        return gone


def _columns(src: sqlite3.Connection, table: str) -> list[tuple[str, str]]:
    """The table's columns in SQLite with DuckDB's type of each, the rowid first as `seq`."""
    found = src.execute(f"PRAGMA {schema_of(src, table)}.table_info({table})").fetchall()
    if not found:
        raise DayFileError(f"the database has no table {table}")
    cols = [(str(r[1]), _SQLITE_TYPES[str(r[2]).upper()]) for r in found]
    return [(SEQ, "BIGINT"), *cols] if MOVED[table].seq else cols


def _sqlite_rows(
    src: sqlite3.Connection, moved: Moved, names: Sequence[str], day: date, *, text: bool = False
) -> sqlite3.Cursor:
    """A day's rows as SQLite has them, in time order; `text`: bytes as hex, for a CSV."""
    types = dict(_columns(src, moved.table))
    picked = ", ".join(
        "rowid" if c == SEQ else f"hex({c})" if text and types[c] == "BLOB" else c for c in names
    )
    order = f"{moved.time}, rowid" if moved.seq else ", ".join(moved.order)
    cur = src.cursor()
    cur.row_factory = None
    return cur.execute(
        f"SELECT {picked} FROM {moved.table} WHERE {moved.time} >= ? AND {moved.time} < ?"
        f" ORDER BY {order}",
        day_span(day),
    )


def _to_csv(
    src: sqlite3.Connection, moved: Moved, cols: Sequence[tuple[str, str]], day: date, to: Path
) -> None:
    """The day's rows as a CSV, which DuckDB reads: Python writes a float so that it reads
    back as the same float."""
    rows = _sqlite_rows(src, moved, [c for c, _ in cols], day, text=True)
    with to.open("w", newline="") as out:
        writer = csv.writer(out)
        while batch := rows.fetchmany(COMPARE_ROWS):
            writer.writerows(batch)


def sqlite_days(conn: sqlite3.Connection, table: str, before: date) -> list[date]:
    """The IST days before `before` that the table still has rows of in SQLite, oldest
    first."""
    moved = MOVED[table]
    # two subqueries: each is answered from the time index
    found = conn.execute(
        f"SELECT (SELECT MIN({moved.time}) FROM {table}), (SELECT MAX({moved.time}) FROM {table})"
    ).fetchone()
    if found is None or found[0] is None:
        return []
    out = []
    day = datetime.fromtimestamp(int(found[0]) / 1000, tz=IST).date()
    last = datetime.fromtimestamp(int(found[1]) / 1000, tz=IST).date()
    while day < before and day <= last:
        hit = conn.execute(
            f"SELECT 1 FROM {table} WHERE {moved.time} >= ? AND {moved.time} < ? LIMIT 1",
            day_span(day),
        ).fetchone()
        if hit:
            out.append(day)
        day += timedelta(days=1)
    return out


def each_day(start_ms: int, end_ms: int) -> Iterator[tuple[date, int, int]]:
    """The IST days a span [start_ms, end_ms) touches, each with its part of the span."""
    if end_ms <= start_ms:
        return
    day = datetime.fromtimestamp(start_ms / 1000, tz=IST).date()
    while True:
        lo, hi = day_span(day)
        if lo >= end_ms:
            return
        yield day, max(lo, start_ms), min(hi, end_ms)
        day += timedelta(days=1)


def folder_bytes(conn: sqlite3.Connection) -> int:
    """What every moved table's day files of this database take on disk."""
    return sum(DayFiles.of(conn, table).bytes() for table in MOVED)


def as_rows(names: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    return [dict(zip(names, r, strict=True)) for r in rows]
