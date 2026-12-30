"""The trader's watchlists (`share_watchlists`, `share_watchlist_shares`; spec §27.8)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tradedisha.core.store.db import transaction

FIRST_LIST = "My list"  # the list a share is put on when none is named
NAME_MAX = 40


class WatchlistError(ValueError):
    """Why a watchlist cannot be made or changed."""


@dataclass(frozen=True)
class Watched:
    """A share on a list: its key as it was when added, and its symbol, which outlasts it."""

    key: str
    symbol: str


@dataclass(frozen=True)
class Watchlist:
    id: int
    name: str
    shares: tuple[Watched, ...]


def clean_name(name: str) -> str:
    """A list's name as it is kept: trimmed, with single spaces."""
    out = " ".join(name.split())
    if not out:
        raise WatchlistError("a watchlist needs a name")
    if len(out) > NAME_MAX:
        raise WatchlistError(f"a watchlist's name has at most {NAME_MAX} characters")
    return out


class WatchlistStore:
    """The lists in their order, each with its shares in theirs."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def all(self) -> list[Watchlist]:
        shares: dict[int, list[Watched]] = {}
        for r in self._conn.execute(
            "SELECT list_id, key, symbol FROM share_watchlist_shares ORDER BY position, symbol"
        ):
            shares.setdefault(r["list_id"], []).append(Watched(r["key"], r["symbol"]))
        lists = self._conn.execute("SELECT id, name FROM share_watchlists ORDER BY position, id")
        return [Watchlist(r["id"], r["name"], tuple(shares.get(r["id"], ()))) for r in lists]

    def get(self, list_id: int) -> Watchlist | None:
        return next((w for w in self.all() if w.id == list_id), None)

    def _taken(self, name: str, but: int | None = None) -> bool:
        row = self._conn.execute(
            "SELECT id FROM share_watchlists WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        return row is not None and row["id"] != but

    def create(self, name: str) -> Watchlist:
        """A new, empty list after the others."""
        name = clean_name(name)
        if self._taken(name):
            raise WatchlistError(f"there is a watchlist named {name} already")
        with transaction(self._conn):
            cur = self._conn.execute(
                "INSERT INTO share_watchlists (name, position)"
                " SELECT ?, COALESCE(MAX(position) + 1, 0) FROM share_watchlists",
                (name,),
            )
        return Watchlist(int(cur.lastrowid or 0), name, ())

    def rename(self, list_id: int, name: str) -> None:
        name = clean_name(name)
        if self._taken(name, but=list_id):
            raise WatchlistError(f"there is a watchlist named {name} already")
        with transaction(self._conn):
            self._conn.execute("UPDATE share_watchlists SET name = ? WHERE id = ?", (name, list_id))

    def move(self, list_id: int, to: int) -> None:
        """Put a list at place `to` among the lists, from 0; the others close up."""
        order = [w.id for w in self.all() if w.id != list_id]
        order.insert(max(0, min(to, len(order))), list_id)
        with transaction(self._conn):
            self._conn.executemany(
                "UPDATE share_watchlists SET position = ? WHERE id = ?",
                [(at, i) for at, i in enumerate(order)],
            )

    def delete(self, list_id: int) -> None:
        """The list and what was on it."""
        with transaction(self._conn):
            self._conn.execute("DELETE FROM share_watchlist_shares WHERE list_id = ?", (list_id,))
            self._conn.execute("DELETE FROM share_watchlists WHERE id = ?", (list_id,))

    def add(self, list_id: int, share: Watched) -> None:
        """At the end of the list; a share on it already keeps its place."""
        with transaction(self._conn):
            self._conn.execute(
                "INSERT OR IGNORE INTO share_watchlist_shares (list_id, symbol, key, position)"
                " SELECT ?, ?, ?, COALESCE(MAX(position) + 1, 0)"
                " FROM share_watchlist_shares WHERE list_id = ?",
                (list_id, share.symbol, share.key, list_id),
            )

    def remove(self, list_id: int | None, symbol: str) -> None:
        """By symbol, as a share's key changes with its ISIN; from every list for no list."""
        with transaction(self._conn):
            if list_id is None:
                self._conn.execute("DELETE FROM share_watchlist_shares WHERE symbol = ?", (symbol,))
            else:
                self._conn.execute(
                    "DELETE FROM share_watchlist_shares WHERE list_id = ? AND symbol = ?",
                    (list_id, symbol),
                )
