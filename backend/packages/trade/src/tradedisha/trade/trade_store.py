"""The paper trades' tables (spec §28): `paper_trades`, their levels, their hints and their evening
settlements."""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, astuple, fields

from tradedisha.core.store.db import transaction
from tradedisha.trade.charges import Rates
from tradedisha.trade.paper_trade import HintChange, LevelChange, PaperTrade
from tradedisha.trade.settlement import Mark

_COLS = [f.name for f in fields(PaperTrade)]
_DB_COLS = ["idx" if c == "index" else c for c in _COLS]


class PaperTradeStore:
    """`paper_trades`, `paper_trade_levels`, `paper_trade_hints` and `paper_trade_marks`, shared
    by every market's manager."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert(self, t: PaperTrade) -> None:
        """Write the trade's whole row, replacing any earlier state of it."""
        self._put(t)

    def with_levels(self, t: PaperTrade, change: LevelChange) -> None:
        """Write the trade with the levels it now has, both or neither: a new trade and its
        entry levels, or an open one and the levels it was given."""
        with transaction(self._conn):
            self._levels(change)
            self._put(t)

    def settle_evening(self, mark: Mark, t: PaperTrade) -> None:
        """Record an evening's settlement with the trade as it left it, both or neither."""
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO paper_trade_marks"
                " (trade_id, day, ts, price, gross, cash, arriving, arrives_on, held)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                astuple(mark),
            )
            self._put(t)

    def marks(self, trade_id: str | None = None) -> list[Mark]:
        """The evening settlements of a trade, or of every trade, oldest first."""
        where, args = ("", ()) if trade_id is None else (" WHERE trade_id = ?", (trade_id,))
        rows = self._conn.execute(
            "SELECT trade_id, day, ts, price, gross, cash, arriving, arrives_on, held"
            f" FROM paper_trade_marks{where} ORDER BY day, trade_id",
            args,
        )
        return [Mark(*r) for r in rows]

    def _put(self, t: PaperTrade) -> None:
        row = {**asdict(t), "rates": t.rates.to_json() if t.rates else None}
        self._conn.execute(
            f"INSERT OR REPLACE INTO paper_trades ({', '.join(_DB_COLS)})"
            f" VALUES ({','.join('?' * len(_COLS))})",
            [row[c] for c in _COLS],
        )

    def get(self, trade_id: str) -> PaperTrade | None:
        r = self._conn.execute("SELECT * FROM paper_trades WHERE id = ?", (trade_id,)).fetchone()
        return self._row(r) if r else None

    def read(
        self,
        *,
        start_ms: int | None = None,
        end_ms: int | None = None,
        index: str | None = None,
        status: str | None = None,
    ) -> list[PaperTrade]:
        """Trades by entry time, newest first."""
        where: list[str] = []
        args: list[object] = []
        for clause, value in (
            ("entry_ts >= ?", start_ms),
            ("entry_ts < ?", end_ms),
            ("idx = ?", index),
            ("status = ?", status),
        ):
            if value is not None:
                where.append(clause)
                args.append(value)
        sql = "SELECT * FROM paper_trades"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY entry_ts DESC"
        return [self._row(r) for r in self._conn.execute(sql, args)]

    def held_between(self, start_ms: int, end_ms: int) -> list[PaperTrade]:
        """Trades held at any time from `start_ms` until `end_ms` (left out), newest first: one
        opened before and closed in between is there, which `read` by entry time leaves out."""
        rows = self._conn.execute(
            "SELECT * FROM paper_trades WHERE entry_ts < ? AND (exit_ts IS NULL OR exit_ts >= ?)"
            " ORDER BY entry_ts DESC",
            (end_ms, start_ms),
        )
        return [self._row(r) for r in rows]

    def _levels(self, change: LevelChange) -> None:
        """Append a set of levels to the trade's history; rows are never changed."""
        self._conn.execute(
            "INSERT INTO paper_trade_levels (trade_id, ts, target, stop, ltp, source)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            astuple(change),
        )

    def levels(self, trade_id: str) -> list[LevelChange]:
        """Every set of levels the trade has had, oldest first."""
        rows = self._conn.execute(
            "SELECT trade_id, ts, target, stop, ltp, source FROM paper_trade_levels"
            " WHERE trade_id = ? ORDER BY id",
            (trade_id,),
        )
        return [LevelChange(*r) for r in rows]

    def first_stop(self, trade_id: str) -> float | None:
        """The stop the trade opened with; None for a trade with no such row."""
        row = self._conn.execute(
            "SELECT stop FROM paper_trade_levels WHERE trade_id = ? AND source = 'entry'"
            " ORDER BY id LIMIT 1",
            (trade_id,),
        ).fetchone()
        return None if row is None else float(row[0])

    def add_hint(self, change: HintChange) -> None:
        """Append a hint change to the trade's history; rows are never changed."""
        self._conn.execute(
            "INSERT INTO paper_trade_hints (trade_id, ts, hint, reason, price)"
            " VALUES (?, ?, ?, ?, ?)",
            astuple(change),
        )

    def hints(self, trade_id: str) -> list[HintChange]:
        """Every hint the trade has had, oldest first."""
        rows = self._conn.execute(
            "SELECT trade_id, ts, hint, reason, price FROM paper_trade_hints"
            " WHERE trade_id = ? ORDER BY id",
            (trade_id,),
        )
        return [HintChange(*r) for r in rows]

    @staticmethod
    def _row(r: sqlite3.Row) -> PaperTrade:
        row = {c: r[d] for c, d in zip(_COLS, _DB_COLS, strict=True)}
        row["banked"] = bool(row["banked"])
        row["levels_edited"] = bool(row["levels_edited"])
        row["rates"] = Rates.from_json(row["rates"]) if row["rates"] else None
        return PaperTrade(**row)
