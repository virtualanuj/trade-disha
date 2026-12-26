"""NIFTY's 1-minute history for the bias research: which days, in what ranges, and
the research database that keeps what was pulled.

The candles come from a `HistorySource` (`feed/history.py`); research never calls a
broker or reads its login itself.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Sequence
from datetime import date, timedelta

from tradedisha.core.feed.history import HistCandle
from tradedisha.core.store.ticks import day_bounds_ms

log = logging.getLogger(__name__)

UPSTOX_MAX_DAYS = 28  # a 1-minute request may span at most a month


def trading_days(first: date, last: date, holidays: frozenset[date]) -> list[date]:
    """Weekdays from `first` to `last`, both included, that are not holidays."""
    out = []
    d = first
    while d <= last:
        if d.weekday() < 5 and d not in holidays:
            out.append(d)
        d += timedelta(days=1)
    return out


def chunks(first: date, last: date, max_days: int = UPSTOX_MAX_DAYS) -> list[tuple[date, date]]:
    """[first, last] cut into ranges of at most `max_days` days."""
    out = []
    start = first
    while start <= last:
        end = min(last, start + timedelta(days=max_days - 1))
        out.append((start, end))
        start = end + timedelta(days=1)
    return out


SCHEMA = """
CREATE TABLE IF NOT EXISTS hist_candles (
    key TEXT NOT NULL, minute_ts INTEGER NOT NULL,
    o REAL NOT NULL, h REAL NOT NULL, l REAL NOT NULL, c REAL NOT NULL,
    v INTEGER NOT NULL, oi INTEGER,
    PRIMARY KEY (key, minute_ts)
);
CREATE TABLE IF NOT EXISTS hist_pulled (
    key TEXT NOT NULL, frm TEXT NOT NULL, upto TEXT NOT NULL, rows INTEGER NOT NULL,
    PRIMARY KEY (key, frm, upto)
);
"""


class HistoryStore:
    """The research database's candles, and which (contract, range) pulls are done."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        conn.executescript(SCHEMA)

    def pulled(self, key: str, frm: date, to: date) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM hist_pulled WHERE key = ? AND frm = ? AND upto = ?",
                (key, frm.isoformat(), to.isoformat()),
            ).fetchone()
            is not None
        )

    def add(self, key: str, frm: date, to: date, rows: Sequence[HistCandle]) -> None:
        # the research file's own connection, not the app's autocommit one: `with` is its
        # transaction here
        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO hist_candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(c.key, c.minute_ts, c.o, c.h, c.l, c.c, c.v, c.oi) for c in rows],
            )
            self.conn.execute(
                "INSERT OR REPLACE INTO hist_pulled VALUES (?, ?, ?, ?)",
                (key, frm.isoformat(), to.isoformat(), len(rows)),
            )

    def days(self, key: str) -> list[date]:
        """The IST days `key` has candles on, oldest first."""
        rows = self.conn.execute(
            "SELECT DISTINCT date(minute_ts / 1000, 'unixepoch', '+5 hours', '+30 minutes')"
            " FROM hist_candles WHERE key = ?",
            (key,),
        ).fetchall()
        return sorted(date.fromisoformat(r[0]) for r in rows)

    def day_candles(self, key: str, day: date) -> list[HistCandle]:
        start, end = day_bounds_ms(day)
        rows = self.conn.execute(
            "SELECT key, minute_ts, o, h, l, c, v, oi FROM hist_candles"
            " WHERE key = ? AND minute_ts >= ? AND minute_ts < ? ORDER BY minute_ts",
            (key, start, end),
        ).fetchall()
        return [HistCandle(*r) for r in rows]
