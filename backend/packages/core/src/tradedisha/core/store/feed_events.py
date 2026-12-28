"""`feed_events`: what happened to the feed, one row per event (spec §13).

Each row says which package wrote it (`source`) and which app (`app`), and each package
declares its own kinds (`EventKind`, on its `AppModule` or `ConnectorDeclaration`): the
label the Logs drawer shows, whether the kind is a problem, and the market whose feed a
gap's start and end belong to. Core declares its own below.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class EventKind:
    """One kind of feed event as its package declares it. `market` names the market whose
    feed went silent (`NSE`, `MCX`); `edge` marks a gap's start or end, which the drawer
    pairs into one row."""

    kind: str
    label: str
    problem: bool = False
    market: str | None = None
    edge: Literal["start", "end"] | None = None


@dataclass(frozen=True)
class FeedEventRow:
    """One stored event. `app` is None on rows written before events had one."""

    ts: int
    kind: str
    detail: str
    source: str = "core"
    app: str | None = None


# The session's own: started, stopped, a gap's minutes put back, re-centred strikes (the
# market that asked writes it as the source), the Storage pane's prunes, and the move of
# earlier days to day files (spec §9.4).
CORE_EVENT_KINDS: tuple[EventKind, ...] = (
    EventKind("session_start", "Feed started"),
    EventKind("session_stop", "Feed stopped"),
    EventKind("recentre", "Strikes re-centred"),
    EventKind("gap_backfill", "Gap's minutes filled in"),
    EventKind("ticks_pruned", "Old ticks deleted"),
    EventKind("market_data_moved", "Earlier day moved to its day file"),
    EventKind("market_data_move_failed", "Earlier day not moved", problem=True),
)


class FeedEventLog:
    """Writes this app's events and reads every app's."""

    def __init__(self, conn: sqlite3.Connection, app: str | None = None) -> None:
        self._conn = conn
        self._app = app

    def write(self, ts: int, kind: str, detail: str, *, source: str = "core") -> None:
        self._conn.execute(
            "INSERT INTO feed_events (ts, kind, detail, source, app) VALUES (?, ?, ?, ?, ?)",
            (ts, kind, detail, source, self._app),
        )

    def recent(self, limit: int) -> list[FeedEventRow]:
        """The newest `limit` events, oldest first."""
        rows = self._conn.execute(
            "SELECT ts, kind, detail, source, app FROM feed_events"
            " ORDER BY ts DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            FeedEventRow(int(ts), str(kind), str(detail), str(source), app)
            for ts, kind, detail, source, app in reversed(rows)
        ]
