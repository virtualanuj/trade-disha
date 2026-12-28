"""The Ops pane: what the admin has to see to, and the last move that went well (spec §9.4,
§11.2). Held in memory alone, so a full disk cannot stop an alert; what raised one takes it
away."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from tradedisha.core.store.day_files import days_folder
from tradedisha.core.store.move import Copied, Reason

Level = Literal["alert", "info"]  # something to do, which the Admin button counts; or to know

INFO: frozenset[Reason] = frozenset({"mismatch"})  # the next try most likely puts it right


@dataclass(frozen=True)
class NotMoved:
    """One day of one table still in the database; both None when the whole move failed."""

    day: str | None  # ISO
    table: str | None
    error: str


@dataclass(frozen=True)
class OpsAlert:
    """One thing to do, or to know, about earlier days' market data that was not moved,
    whatever number of days it held up."""

    level: Level
    reason: Reason
    failed: tuple[NotMoved, ...]
    folder: str  # where the day files go
    free_bytes: int | None  # on its disk when the move ended; None: could not be read
    at_ms: int
    retry_ms: int  # tried again at the first look from here on


@dataclass(frozen=True)
class Moved:
    """One day of one table now in its day file."""

    day: str  # ISO
    table: str
    rows: int


@dataclass(frozen=True)
class MoveDone:
    """The last move that ended with nothing left to do, and what it moved, the days of its
    earlier tries among them."""

    at_ms: int
    moved: tuple[Moved, ...]


def move_done(copied: Sequence[Copied], *, at_ms: int) -> MoveDone:
    return MoveDone(at_ms, tuple(Moved(c.day, c.table, c.rows) for c in copied))


def move_alerts(
    failures: Sequence[Copied], db_path: Path, *, at_ms: int, retry_ms: int
) -> list[OpsAlert]:
    """One alert for each reason among a move's failures, in `Reason`'s order."""
    try:
        free = shutil.disk_usage(db_path.parent).free
    except OSError:
        free = None
    folder = str(days_folder(db_path) or db_path.parent)
    out = []
    for reason in get_args(Reason):
        failed = tuple(
            NotMoved(f.day if f.table else None, f.table or None, f.error or "")
            for f in failures
            if (f.reason or "other") == reason
        )
        if failed:
            level: Level = "info" if reason in INFO else "alert"
            out.append(OpsAlert(level, reason, failed, folder, free, at_ms, retry_ms))
    return out
