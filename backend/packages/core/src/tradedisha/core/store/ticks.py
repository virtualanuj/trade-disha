"""Batched tick persistence and date-ranged reads for replay."""

from __future__ import annotations

import asyncio
import sqlite3
import struct
import time
from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta
from typing import Any, Literal

from tradedisha.core.clock import IST, ist_to_ms, ms_to_ist
from tradedisha.core.connections.sources import FUTURES_PREFIX, SPOT_PREFIX
from tradedisha.core.feed.provider import Level, Tick
from tradedisha.core.store.db import schema_of, transaction

FLOW_COLS = ("bid_qty", "ask_qty", "bid_qty5", "ask_qty5", "tbq", "tsq", "atp", "ltq")
GREEK_COLS = ("gamma", "theta", "vega", "rho")  # delta came first, and is on every tick
COLS = (
    *("key", "ts", "ltp", "volume", "oi", "bid", "ask", "iv", "delta", "close_prev"),
    *FLOW_COLS,
    *GREEK_COLS,
)
DAY_COLS = ("day_open", "day_high", "day_low")  # the feed's day candle, sent for MCX futures

# A share's columns: no option's fields, and the best quote and the five-level sums only in
# `depth`, which they are read back from.
SHARE_COLS = (
    *("key", "ts", "ltp", "volume", "ltq", "atp", "tbq", "tsq", "depth", "close_prev"),
    *DAY_COLS,
    *("iep", "ieq", "ref_price"),  # while an auction is on
)
# the fields the feed repeats on every tick: each is stored only when it changes for a key
REPEATED = ("close_prev", *DAY_COLS)

# NSE ticks; MCX bullion ticks, kept apart so evening trading never stretches a replay; and
# the shares', many times the index's.
TickTable = Literal["ticks", "bullion_ticks", "share_ticks"]
TABLE_COLS: dict[TickTable, tuple[str, ...]] = {
    "ticks": COLS,
    "bullion_ticks": (*COLS, *DAY_COLS),
    "share_ticks": SHARE_COLS,
}

SHARE_PREFIX = "NSE_EQ|"
# Side markets with their own trackers and tables (spec §23, §16.1, §32): MCX, NSE currency
# and shares. "US|": the US ETFs that older recorded days hold: a bullion replay of such a day
# still plays them, and they must stay out of the index pipeline. "CT|": the spot metals;
# "CB|": the world's gold and silver futures.
SIDE_MARKET_SEGMENTS = ("MCX_FO|", "NCD_FO|", "US|", SPOT_PREFIX, FUTURES_PREFIX, SHARE_PREFIX)


def table_for(key: str) -> TickTable:
    """The table a key's ticks are recorded in, by its segment."""
    if key.startswith(SHARE_PREFIX):
        return "share_ticks"
    return "bullion_ticks" if key.startswith(SIDE_MARKET_SEGMENTS) else "ticks"


BOOK_LEVELS = 5
_BOOK = struct.Struct("<" + "IIII" * BOOK_LEVELS)  # bid and ask in paise, with their quantities
_MOST = 2**32 - 1


def pack_book(book: Sequence[Level] | None) -> bytes | None:
    """The five levels as the 80 bytes `share_ticks.depth` holds; an absent level is zeros."""
    if not book:
        return None
    cells: list[int] = []
    for bid, bid_qty, ask, ask_qty in book[:BOOK_LEVELS]:
        cells += (round(bid * 100), min(bid_qty, _MOST), round(ask * 100), min(ask_qty, _MOST))
    cells += [0] * (4 * BOOK_LEVELS - len(cells))
    return _BOOK.pack(*cells)


def unpack_book(raw: bytes | None) -> tuple[Level, ...] | None:
    if raw is None:
        return None
    c = _BOOK.unpack(raw)
    return tuple((c[i] / 100, c[i + 1], c[i + 2] / 100, c[i + 3]) for i in range(0, len(c), 4))


def book_quote(book: Sequence[Level] | None) -> dict[str, Any]:
    """A tick's best quote and five-level sums, out of its book; None where a side is empty."""
    if not book:
        return {}
    bid, bid_qty, ask, ask_qty = book[0]
    return {
        "bid": bid or None,
        "bid_qty": bid_qty or None,
        "ask": ask or None,
        "ask_qty": ask_qty or None,
        "bid_qty5": sum(level[1] for level in book) or None,
        "ask_qty5": sum(level[3] for level in book) or None,
    }


type GreekValues = tuple[float | None, ...]  # in the order of GREEK_COLS
NO_GREEKS: GreekValues = (None,) * len(GREEK_COLS)


def day_bounds_ms(day: date) -> tuple[int, int]:
    """[start, end) epoch-ms of a calendar day in IST."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=IST)
    return ist_to_ms(start), ist_to_ms(start + timedelta(days=1))


# Rows deleted, and free pages given back, in one go: each is a stretch the loop cannot
# interrupt, so small enough that ticks waiting behind it are not late (spec §9.2). On a
# file of some gigabytes a batch of either takes about 10 ms.
PRUNE_BATCH = 5_000
VACUUM_PAGES = 100
BREATH_S = 0.001  # the shortest break between two batches


async def breathe(began: float) -> None:
    """The break after one batch of a long job on the loop, which began at `began` (on
    `time.perf_counter`): as long as the batch took, so that everything else has half the
    loop. A bare turn of the loop would not do: each task waiting gets one step in it, and an
    API request needs a dozen, so it would take a dozen batches to answer (spec §9.2)."""
    await asyncio.sleep(max(BREATH_S, time.perf_counter() - began))


READ_SPAN_MS = 5_000  # what `iter_day` reads at once: short enough not to hold up the loop


class TickStore:
    """Buffers ticks in memory and writes them in batches."""

    def __init__(
        self, conn: sqlite3.Connection, *, batch_size: int = 500, table: TickTable = "ticks"
    ) -> None:
        """`table` is NSE `ticks`; `bullion_ticks`, which adds the feed's day candle; or
        `share_ticks`, which adds that and the book."""
        self._conn = conn
        self._table = table
        self._cols = TABLE_COLS[table]
        self._insert = (
            f"INSERT INTO {table} ({', '.join(self._cols)})"
            f" VALUES ({', '.join('?' * len(self._cols))})"
        )
        self._batch_size = batch_size
        self._buffer: list[tuple[object, ...]] = []
        # what this table stores only on a change, and each key's last stored values
        self._repeated = REPEATED if table == "share_ticks" else ("close_prev",)
        self._stored: dict[str, dict[str, float]] = {}
        self._greeks: dict[str, GreekValues] = {}  # last greeks stored per key
        self.written = 0

    def add(self, tick: Tick) -> None:
        """Buffer a tick; the batch is written once `batch_size` are waiting."""
        row = {c: getattr(tick, c) for c in self._cols}
        # The feed repeats the previous close on every tick; store it only when it changes.
        stored = self._stored.setdefault(tick.key, {})
        for c in self._repeated:
            value = row[c]
            if value is None:
                continue
            if stored.get(c) == value:
                row[c] = None
            else:
                stored[c] = value
        if self._table == "share_ticks":
            row["depth"] = pack_book(tick.depth)
        else:
            row.update(zip(GREEK_COLS, self._new_greeks(tick), strict=True))
        self._buffer.append(tuple(row.values()))
        if len(self._buffer) >= self._batch_size:
            self.flush()

    def _new_greeks(self, t: Tick) -> GreekValues:
        """The tick's greeks when any has changed since the key's last stored ones, else
        none: the feed repeats them too. All four are stored together, so a strike that
        comes back into the window in a replay soon has every one of them."""
        sent: GreekValues = (t.gamma, t.theta, t.vega, t.rho)
        if sent == NO_GREEKS or self._greeks.get(t.key) == sent:
            return NO_GREEKS
        self._greeks[t.key] = sent
        return sent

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

    def iter_day(self, day: date, keys: Sequence[str] | None = None) -> Iterator[Tick]:
        """`read_day`'s ticks a few seconds at a time: the caller holds only those in memory,
        and no read is left open on the database it writes to."""
        start, end = day_bounds_ms(day)
        only = "" if keys is None else f" AND key IN ({','.join('?' * len(keys))})"
        picked = list(keys or [])
        sql = f"SELECT * FROM {self._table} WHERE ts >= ? AND ts < ?{only} ORDER BY ts, rowid"
        lo, last = self._conn.execute(
            f"SELECT MIN(ts), MAX(ts) FROM {self._table} WHERE ts >= ? AND ts < ?", (start, end)
        ).fetchone()
        while lo is not None and lo <= last:
            hi = min(lo + READ_SPAN_MS, end)
            rows = self._conn.execute(sql, (lo, hi, *picked)).fetchall()
            yield from [self._to_tick(r) for r in rows]
            lo = hi

    def minute_ends(self, keys: Sequence[str], start_ms: int, end_ms: int) -> list[Tick]:
        """Each key's last tick of each minute in [start_ms, end_ms), by time: all that a
        state kept per minute needs, and about a thirtieth of the ticks. Of ticks at one
        moment the last recorded is the last. Before one with no IV comes the minute's last
        with one, as the feed's None is "unchanged"."""
        rows = self._conn.execute(
            f"SELECT * FROM {self._table} WHERE rowid IN ("
            f" SELECT MAX(t.rowid) FROM {self._table} t JOIN ("
            f"  SELECT key, MAX(ts) AS ts FROM {self._table}"
            f"  WHERE key IN ({','.join('?' * len(keys))}) AND ts >= ? AND ts < ?"
            "  GROUP BY key, ts / 60000) e ON t.key = e.key AND t.ts = e.ts"
            " GROUP BY t.key, t.ts) ORDER BY ts, rowid",
            (*keys, start_ms, end_ms),
        ).fetchall()
        with_iv = (
            f"SELECT rowid, * FROM {self._table} WHERE key = ? AND ts >= ? AND ts <= ?"
            " AND iv IS NOT NULL ORDER BY ts DESC, rowid DESC LIMIT 1"
        )
        extra = []
        for r in rows:
            if r["iv"] is None:
                start = max(start_ms, r["ts"] - r["ts"] % 60_000)
                extra += self._conn.execute(with_iv, (r["key"], start, r["ts"])).fetchall()
        # stable: an extra tick at the same moment as its minute's last stays before it
        return [self._to_tick(r) for r in sorted([*extra, *rows], key=lambda r: int(r["ts"]))]

    def unbroken_since(
        self, keys: Sequence[str], start_ms: int, before_ms: int, max_gap_ms: int
    ) -> int | None:
        """When the keys' recording last began after a silence longer than `max_gap_ms`, read
        back from `before_ms` to `start_ms` at most; None when it does not run to within
        `max_gap_ms` of `before_ms`. Only the ticks' times are read."""
        times = self._conn.execute(
            f"SELECT ts FROM {self._table} WHERE ts >= ? AND ts < ?"
            f" AND +key IN ({','.join('?' * len(keys))}) ORDER BY ts DESC",  # by the ts index
            (start_ms, before_ms, *keys),
        )
        since: int | None = None
        for (ts,) in times:
            if (before_ms if since is None else since) - ts > max_gap_ms:
                break
            since = int(ts)
        times.close()
        return since

    def busiest_keys(self, day: date, prefix: str) -> list[str]:
        """The keys starting with `prefix` that ticked on an IST day, the most ticks first."""
        rows = self._conn.execute(
            f"SELECT key FROM {self._table} WHERE ts >= ? AND ts < ? AND substr(key, 1, ?) = ?"
            " GROUP BY key ORDER BY COUNT(*) DESC, key",
            (*day_bounds_ms(day), len(prefix), prefix),
        )
        return [str(r[0]) for r in rows]

    def first_tick(self, day: date, key: str, *, since_ms: int = 0) -> Tick | None:
        """The earliest recorded tick of one instrument on an IST calendar day, from
        `since_ms` on."""
        start, end = day_bounds_ms(day)
        start = max(start, since_ms)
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
        `start_ms` to `end_ms`, both included, oldest first, as (ts, ltp): a trade's chart.
        SQLite takes `ltp` from the row with the step's latest `ts`."""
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
        row = {c: r[c] for c in self._cols}
        if self._table == "share_ticks":
            row["depth"] = unpack_book(row["depth"])
            row.update(book_quote(row["depth"]))
        return Tick(**row)

    def count(self) -> int:
        return int(self._conn.execute(f"SELECT COUNT(*) FROM {self._table}").fetchone()[0])


def db_bytes(conn: sqlite3.Connection) -> int:
    """The used size of the file the ticks are in: its pages less the free ones."""
    file = _tick_file(conn)
    pages = int(conn.execute(f"PRAGMA {file}.page_count").fetchone()[0])
    size = int(conn.execute(f"PRAGMA {file}.page_size").fetchone()[0])
    return (pages - _free_pages(conn)) * size


async def give_back_space(conn: sqlite3.Connection, *, pages: int = VACUUM_PAGES) -> None:
    """After a delete: the freed pages out of the file (incremental vacuum) and the WAL
    folded in, so the disk gets the space back. `pages` at a time, with the loop free to run
    between: the whole free list at once would hold up the feed for as long as it took, and
    a prune is allowed while the feed is live (spec §9.2)."""
    free = _free_pages(conn)
    while free > 0:
        began = time.perf_counter()
        conn.execute(f"PRAGMA {_tick_file(conn)}.incremental_vacuum({int(pages)})").fetchall()
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()  # the WAL stays small
        await breathe(began)
        left = _free_pages(conn)
        if left >= free:  # a file made without incremental vacuum gives nothing back
            break
        free = left
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()


def _free_pages(conn: sqlite3.Connection) -> int:
    return int(conn.execute(f"PRAGMA {_tick_file(conn)}.freelist_count").fetchone()[0])


def _tick_file(conn: sqlite3.Connection) -> str:
    """The file the ticks are in: the recorded one, or the only one of a database from
    before the two (spec §9.1)."""
    return schema_of(conn, "bullion_ticks")
