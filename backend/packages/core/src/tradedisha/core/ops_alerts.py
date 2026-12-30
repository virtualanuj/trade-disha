"""The Ops pane: what the admin has to see to, a backup of the books or a move of the market data
that failed, and the last move that went well (spec §8.3, §8.4, §10.2). Held in memory alone, so a
full disk cannot stop an alert; what raised one takes it away."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from tradedisha.core.store.backup import DamagedError, OneFileError, backups
from tradedisha.core.store.day_files import days_folder
from tradedisha.core.store.move import Copied, Reason, reason_of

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
    free = _free_bytes(db_path.parent)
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


# what an admin can do something about when the books were not backed up (spec §8.3)
BackupReason = Literal["disk_full", "not_writable", "damaged", "one_file", "other"]
DAMAGED = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


@dataclass(frozen=True)
class BackupFailed:
    """The last backup of the books failed. It is always something to see to."""

    reason: BackupReason
    error: str
    folder: str  # where the backups go
    free_bytes: int | None  # on its disk after the failure; None: could not be read
    newest_ms: int | None  # when the newest backup there was made; None: none was found
    at_ms: int
    retry_ms: int


def backup_failed(
    exc: Exception, db: Path, folder: Path, *, at_ms: int, retry_ms: int
) -> BackupFailed:
    return BackupFailed(
        reason=_backup_reason(exc),
        error=f"{type(exc).__name__}: {exc}",
        folder=str(folder),
        free_bytes=_free_bytes(folder),
        newest_ms=_newest_backup(db, folder),
        at_ms=at_ms,
        retry_ms=retry_ms,
    )


def _backup_reason(exc: Exception) -> BackupReason:
    code = getattr(exc, "sqlite_errorcode", 0) & 0xFF  # an extended code is one of its kind
    if isinstance(exc, DamagedError) or code in DAMAGED:
        return "damaged"
    if isinstance(exc, OneFileError):
        return "one_file"
    reason = reason_of(exc)
    return reason if reason in ("disk_full", "not_writable") else "other"


def _newest_backup(db: Path, folder: Path) -> int | None:
    try:
        kept = list(backups(db, folder).values())
        return kept[-1].stat().st_mtime_ns // 1_000_000 if kept else None
    except OSError:
        return None


def _free_bytes(folder: Path) -> int | None:
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return None
