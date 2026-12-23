"""FII and DII figures, one row per day, investor and segment (spec §19.6)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date

from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.core.store.db import transaction

COLS = "day, investor, segment, bought, sold, long, short"
SERIES = 3  # a whole day's rows: FII index futures, FII cash, DII cash


class InstitutionStore:
    """`institution_days`: kept so a replay of a day reads what the day itself read."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def put(self, days: Sequence[InstitutionDay], fetched_at: int) -> None:
        """Store the figures, replacing those held for the same days; `fetched_at` is epoch ms."""
        with transaction(self._conn):
            self._conn.executemany(
                f"INSERT OR REPLACE INTO institution_days ({COLS}, fetched_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (d.day.isoformat(), d.investor, d.segment, d.bought, d.sold, d.long, d.short,
                     fetched_at)
                    for d in days
                ],
            )  # fmt: skip

    def day(self, day: date) -> list[InstitutionDay]:
        rows = self._conn.execute(
            f"SELECT {COLS} FROM institution_days WHERE day = ?", (day.isoformat(),)
        ).fetchall()
        return [_read(r) for r in rows]

    def dii_cash_before(self, day: date, n: int) -> list[InstitutionDay]:
        """DII cash on the last `n` days held before `day`, the latest first."""
        rows = self._conn.execute(
            f"SELECT {COLS} FROM institution_days WHERE investor = 'DII' AND segment = 'cash'"
            " AND day < ? ORDER BY day DESC LIMIT ?",
            (day.isoformat(), n),
        ).fetchall()
        return [_read(r) for r in rows]

    def last_whole_day(self) -> date | None:
        """The latest day held with every investor's figures."""
        r = self._conn.execute(
            "SELECT day FROM institution_days GROUP BY day HAVING COUNT(*) = ?"
            " ORDER BY day DESC LIMIT 1",
            (SERIES,),
        ).fetchone()
        return date.fromisoformat(r[0]) if r else None


def _read(r: sqlite3.Row) -> InstitutionDay:
    return InstitutionDay(
        date.fromisoformat(r[0]), r[1], r[2], float(r[3]), float(r[4]), int(r[5]), int(r[6])
    )
