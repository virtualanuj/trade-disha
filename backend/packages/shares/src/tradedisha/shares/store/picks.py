"""The shares the trader added to the list (`share_picks`, spec §32.1)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tradedisha.core.store.db import transaction


@dataclass(frozen=True)
class Pick:
    key: str
    symbol: str


class PickStore:
    """`share_picks`: one row per share added; the F&O stocks are on the list without one."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def all(self) -> list[Pick]:
        """In the order they were added."""
        rows = self._conn.execute("SELECT key, symbol FROM share_picks ORDER BY added_ts, symbol")
        return [Pick(r["key"], r["symbol"]) for r in rows]

    def add(self, pick: Pick, now_ms: int) -> None:
        """A share already picked keeps its place."""
        with transaction(self._conn):
            self._conn.execute(
                "INSERT OR IGNORE INTO share_picks (key, symbol, added_ts) VALUES (?, ?, ?)",
                (pick.key, pick.symbol, now_ms),
            )

    def remove_symbol(self, symbol: str) -> None:
        """By symbol: a share's key changes with its ISIN."""
        with transaction(self._conn):
            self._conn.execute("DELETE FROM share_picks WHERE symbol = ?", (symbol,))
