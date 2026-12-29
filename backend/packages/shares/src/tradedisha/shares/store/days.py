"""Each listed share's daily candles as the broker gave them (`share_days`, spec §32.6)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date, datetime

from tradedisha.core.clock import IST, ist_to_ms, ms_to_ist
from tradedisha.core.market.candles import Candle
from tradedisha.core.store.db import transaction


def day_of(c: Candle) -> date:
    """The day a daily candle is of: it stands at its day's midnight, IST."""
    return ms_to_ist(c.minute_ts).date()


def day_ms(day: date) -> int:
    return ist_to_ms(datetime(day.year, day.month, day.day, tzinfo=IST))


class DayStore:
    """`share_days`: one row a share and day."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def read(self, key: str, first: date) -> list[Candle]:
        """A share's days from `first` on, oldest first."""
        rows = self._conn.execute(
            "SELECT day, o, h, l, c, v FROM share_days WHERE key = ? AND day >= ? ORDER BY day",
            (key, first.isoformat()),
        )
        return [
            Candle(
                key, day_ms(date.fromisoformat(r["day"])), r["o"], r["h"], r["l"], r["c"], r["v"]
            )
            for r in rows
        ]

    def write(self, key: str, days: Sequence[Candle], *, first: date, afresh: bool) -> None:
        """Add a share's days and drop those before `first`; `afresh`: in place of all it had."""
        with transaction(self._conn):
            if afresh:
                self._conn.execute("DELETE FROM share_days WHERE key = ?", (key,))
            else:
                self._conn.execute(
                    "DELETE FROM share_days WHERE key = ? AND day < ?", (key, first.isoformat())
                )
            self._conn.executemany(
                "INSERT OR REPLACE INTO share_days (key, day, o, h, l, c, v)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (key, day_of(c).isoformat(), c.open, c.high, c.low, c.close, c.volume)
                    for c in days
                ],
            )
