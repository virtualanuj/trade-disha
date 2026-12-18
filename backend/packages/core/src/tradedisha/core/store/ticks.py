"""Batched tick persistence and date-ranged reads for replay."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Literal

from tradedisha.core.clock import IST, ist_to_ms, ms_to_ist
from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.db import transaction

FLOW_COLS = ("bid_qty", "ask_qty", "bid_qty5", "ask_qty5", "tbq", "tsq", "atp", "ltq")
COLS = ("key", "ts", "ltp", "volume", "oi", "bid", "ask", "iv", "delta", "close_prev", *FLOW_COLS)
DAY_COLS = ("day_open", "day_high", "day_low")  # the feed's day candle, sent for MCX futures

# NSE ticks, and MCX bullion ticks kept apart so evening trading never stretches a replay.
TickTable = Literal["ticks", "bullion_ticks"]
TABLE_COLS: dict[TickTable, tuple[str, ...]] = {
    "ticks": COLS,
    "bullion_ticks": (*COLS, *DAY_COLS),
}


def _row(t: Tick, close_prev: float | None, cols: tuple[str, ...]) -> tuple[object, ...]:
    return tuple(close_prev if c == "close_prev" else getattr(t, c) for c in cols)


def day_bounds_ms(day: date) -> tuple[int, int]:
    """[start, end) epoch-ms of a calendar day in IST."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=IST)
    return ist_to_ms(start), ist_to_ms(start + timedelta(days=1))


PRUNE_BATCH = 50_000
READ_SPAN_MS = 5_000  # what `iter_day` reads at once: short enough not to hold up the loop


class TickStore:
    """Buffers ticks in memory and writes them in batches."""

    def __init__(
        self, conn: sqlite3.Connection, *, batch_size: int = 500, table: TickTable = "ticks"
    ) -> None:
        """`table` is NSE `ticks` or `bullion_ticks`, which adds the feed's day candle."""
        self._conn = conn
        self._table = table
        self._cols = TABLE_COLS[table]
        self._insert = (
            f"INSERT INTO {table} ({', '.join(self._cols)})"
            f" VALUES ({', '.join('?' * len(self._cols))})"
        )
        self._batch_size = batch_size
        self._buffer: list[tuple[object, ...]] = []
        self._close_prev: dict[str, float] = {}  # last previous-close stored per key
        self.written = 0

    def add(self, tick: Tick) -> None:
        """Buffer a tick; the batch is written once `batch_size` are waiting."""
        # The feed repeats the previous close on every tick; store it only when it changes.
        close_prev = tick.close_prev
        if close_prev is not None:
            if self._close_prev.get(tick.key) == close_prev:
                close_prev = None
            else:
                self._close_prev[tick.key] = close_prev
        self._buffer.append(_row(tick, close_prev, self._cols))
        if len(self._buffer) >= self._batch_size:
            self.flush()

    def flush(self) -> int:
        """Write every buffered tick in one transaction; returns how many."""
        if not self._buffer:
            return 0
        rows, self._buffer = self._buffer, []
        with transaction(self._conn):
            self._conn.executemany(self._insert, rows)
        self.written += len(rows)
        return len(rows)

    @property
    def pending(self) -> int:
        return len(self._buffer)

    def read_day(self, day: date, keys: list[str] | None = None) -> list[Tick]:
        """All ticks on an IST calendar day, ordered by timestamp."""
        start, end = day_bounds_ms(day)
        sql = f"SELECT * FROM {self._table} WHERE ts >= ? AND ts < ?"
        params: list[object] = [start, end]
        if keys:
            sql += f" AND key IN ({','.join('?' * len(keys))})"
            params.extend(keys)
        sql += " ORDER BY ts, rowid"
        return [self._to_tick(r) for r in self._conn.execute(sql, params)]

    def iter_day(self, day: date) -> Iterator[Tick]:
        """`read_day`'s ticks a few seconds at a time: a replay holds only those in memory,
        and no read is left open on the database it writes to."""
        start, end = day_bounds_ms(day)
        sql = f"SELECT * FROM {self._table} WHERE ts >= ? AND ts < ? ORDER BY ts, rowid"
        lo, last = self._conn.execute(
            f"SELECT MIN(ts), MAX(ts) FROM {self._table} WHERE ts >= ? AND ts < ?", (start, end)
        ).fetchone()
        while lo is not None and lo <= last:
            hi = min(lo + READ_SPAN_MS, end)
            yield from [self._to_tick(r) for r in self._conn.execute(sql, (lo, hi)).fetchall()]
            lo = hi

    def first_tick(self, day: date, key: str) -> Tick | None:
        """The earliest recorded tick of one instrument on an IST calendar day."""
        start, end = day_bounds_ms(day)
        row = self._conn.execute(
            f"SELECT * FROM {self._table} WHERE key = ? AND ts >= ? AND ts < ?"
            " ORDER BY ts, rowid LIMIT 1",
            (key, start, end),
        ).fetchone()
        return self._to_tick(row) if row is not None else None

    def price_path(
        self, key: str, start_ms: int, end_ms: int, step_ms: int
    ) -> list[tuple[int, float]]:
        """One instrument's last price in each `step_ms` step (aligned to the epoch) from
        `start_ms` to `end_ms`, both included, oldest first, as (ts, ltp): a trade's chart
        (E74). SQLite takes `ltp` from the row with the step's latest `ts`."""
        rows = self._conn.execute(
            f"SELECT MAX(ts), ltp FROM {self._table} WHERE key = ? AND ts >= ? AND ts <= ?"
            " GROUP BY ts / ? ORDER BY 1",
            (key, start_ms, end_ms, step_ms),
        ).fetchall()
        return [(int(r[0]), float(r[1])) for r in rows]

    def last_tick_before(self, key: str, before_ms: int) -> Tick | None:
        """The latest recorded tick of one instrument at or before a moment."""
        row = self._conn.execute(
            f"SELECT * FROM {self._table} WHERE key = ? AND ts <= ?"
            " ORDER BY ts DESC, rowid DESC LIMIT 1",
            (key, before_ms),
        ).fetchone()
        return self._to_tick(row) if row is not None else None

    def recorded_days(self) -> list[date]:
        """Distinct IST dates that have ticks, newest first."""
        # Two subqueries: MIN and MAX in one SELECT cannot use the ts index and read every row
        rows = self._conn.execute(
            f"SELECT (SELECT MIN(ts) FROM {self._table}) AS lo,"
            f" (SELECT MAX(ts) FROM {self._table}) AS hi"
        ).fetchone()
        if rows["lo"] is None:
            return []
        day = ms_to_ist(rows["lo"]).date()
        last = ms_to_ist(rows["hi"]).date()
        out: list[date] = []
        while day <= last:
            s, e = day_bounds_ms(day)
            hit = self._conn.execute(
                f"SELECT 1 FROM {self._table} WHERE ts >= ? AND ts < ? LIMIT 1", (s, e)
            ).fetchone()
            if hit:
                out.append(day)
            day += timedelta(days=1)
        return list(reversed(out))

    def _to_tick(self, r: sqlite3.Row) -> Tick:
        return Tick(**{c: r[c] for c in self._cols})

    def count(self) -> int:
        return int(self._conn.execute(f"SELECT COUNT(*) FROM {self._table}").fetchone()[0])


def db_bytes(conn: sqlite3.Connection) -> int:
    """The file's used size: its pages less the free ones."""
    pages = int(conn.execute("PRAGMA page_count").fetchone()[0])
    free = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
    size = int(conn.execute("PRAGMA page_size").fetchone()[0])
    return (pages - free) * size


def give_back_space(conn: sqlite3.Connection) -> None:
    """After a delete: the freed pages out of the file (incremental vacuum) and the WAL
    folded in, so the disk gets the space back."""
    conn.execute("PRAGMA incremental_vacuum").fetchall()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
