"""Batched tick persistence and date-ranged reads for replay."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from tradedisha.core.clock import IST, ist_to_ms, ms_to_ist
from tradedisha.core.feed.provider import Tick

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


@dataclass(frozen=True)
class TickUsage:
    """One tick table's holding and what a prune up to `until` would take (spec §10.4).

    `db_bytes` is the whole file's used size; `oldest` and `newest` are IST days.
    """

    db_bytes: int
    tick_rows: int
    tick_days: int
    oldest: date | None
    newest: date | None
    prune_rows: int
    prune_days: int
    prune_bytes_estimate: int


@dataclass(frozen=True)
class PruneResult:
    rows_deleted: int
    bytes_freed: int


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
        with self._conn:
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

    # -- pruning (spec §10.4) --------------------------------------------------

    def db_bytes(self) -> int:
        pages = int(self._conn.execute("PRAGMA page_count").fetchone()[0])
        free = int(self._conn.execute("PRAGMA freelist_count").fetchone()[0])
        size = int(self._conn.execute("PRAGMA page_size").fetchone()[0])
        return (pages - free) * size

    def usage(self, until: date | None = None) -> TickUsage:
        """What is held, and what deleting ticks up to and including `until` would remove."""
        total = self.count()
        days = self.recorded_days()
        used = self.db_bytes()
        rows = 0
        prune_days = 0
        if until is not None:
            end = day_bounds_ms(until)[1]
            rows = int(
                self._conn.execute(
                    f"SELECT COUNT(*) FROM {self._table} WHERE ts < ?", (end,)
                ).fetchone()[0]
            )
            prune_days = sum(1 for d in days if d <= until)
        return TickUsage(
            db_bytes=used,
            tick_rows=total,
            tick_days=len(days),
            oldest=days[-1] if days else None,
            newest=days[0] if days else None,
            prune_rows=rows,
            prune_days=prune_days,
            # Ticks dominate the file, so their share of rows is a fair estimate of bytes.
            prune_bytes_estimate=int(used * rows / total) if total else 0,
        )

    async def prune(self, until: date, *, batch: int = PRUNE_BATCH) -> PruneResult:
        """Delete ticks up to and including `until`, in batches so live ticks keep flowing.

        Only this store's table is touched; candles, chain history, bias, signals and trades
        stay.
        """
        end = day_bounds_ms(until)[1]
        before = self.db_bytes()
        deleted = 0
        while True:
            with self._conn:
                cur = self._conn.execute(
                    f"DELETE FROM {self._table} WHERE rowid IN"
                    f" (SELECT rowid FROM {self._table} WHERE ts < ? LIMIT ?)",
                    (end, batch),
                )
            deleted += cur.rowcount
            if cur.rowcount < batch:
                break
            await asyncio.sleep(0)  # let the feed pump and the websocket run
        self._conn.execute("PRAGMA incremental_vacuum").fetchall()
        self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        return PruneResult(rows_deleted=deleted, bytes_freed=max(0, before - self.db_bytes()))


class FeedEventLog:
    """`feed_events`: feed gaps, backfills, logouts and prunes, each a kind and free text."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def write(self, ts: int, kind: str, detail: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO feed_events (ts, kind, detail) VALUES (?, ?, ?)", (ts, kind, detail)
            )

    def recent(self, limit: int) -> list[tuple[int, str, str]]:
        """The newest `limit` events as (ts, kind, detail), oldest first."""
        rows = self._conn.execute(
            "SELECT ts, kind, detail FROM feed_events ORDER BY ts DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [(int(ts), str(kind), str(detail)) for ts, kind, detail in reversed(rows)]
