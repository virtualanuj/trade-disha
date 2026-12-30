"""The books' daily backup (spec §8.3).

A copy of the books' file, taken with SQLite's own backup on a reader's connection, so the
app keeps writing beside it and the copy is the books as they stood at one moment. It is
written under a name of its own and takes the day's name only when it is whole and checks
out, so a backup that fails leaves the one before. The recorded file is not copied: it is
most of the database, and a day of it can be pruned or fetched again.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path

from tradedisha.core.store.db import MEMORY, recorded_tables

log = logging.getLogger(__name__)


class BackupError(RuntimeError):
    """No backup can be taken of the database as it stands."""


class OneFileError(BackupError):
    """The database is one file from before the books and the recorded data were two."""


class DamagedError(BackupError):
    """The copy did not check out, so the books themselves may be damaged."""


def backup_name(db: Path, day: date) -> str:
    return f"{db.stem}-{day.isoformat()}{db.suffix}"


def back_up(db: Path, folder: Path, day: date, *, keep: int) -> Path | None:
    """Write the day's backup of the books into `folder`, in place of an earlier one of the
    same day, and keep the newest `keep` days of this database's. None with `keep` 0 or a
    database in memory."""
    if keep <= 0 or str(db) == MEMORY:
        return None
    source = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        _refuse_one_file(source, db)
        folder.mkdir(parents=True, exist_ok=True)
        final = folder / backup_name(db, day)
        part = final.with_name(f".{final.name}.part")
        part.unlink(missing_ok=True)
        try:
            part.touch()  # why a file cannot be made here, which SQLite does not say
            copy = sqlite3.connect(part)
            try:
                source.backup(copy)
                # one file, whole: no log beside it to be left behind or lost
                copy.execute("PRAGMA journal_mode=DELETE").fetchall()
                checked = copy.execute("PRAGMA quick_check").fetchone()[0]
            finally:
                copy.close()
            if checked != "ok":
                raise DamagedError(f"the copy of {db} did not check out: {checked}")
            part.replace(final)
        finally:
            part.unlink(missing_ok=True)
    finally:
        source.close()
    _let_go(db, folder, keep)
    return final


def _refuse_one_file(source: sqlite3.Connection, db: Path) -> None:
    """A database from before the two files holds every tick: not what a backup is for."""
    held = {str(r[0]) for r in source.execute("SELECT name FROM sqlite_master")}
    if held & recorded_tables():
        raise OneFileError(
            f"{db} is one file from before the books and the recorded data were two: no"
            " backup is taken until it is divided with `make split`, the app stopped"
        )


def backups(db: Path, folder: Path) -> dict[date, Path]:
    """This database's backups in the folder by their day, the oldest first; no other file."""
    ours = re.compile(rf"^{re.escape(db.stem)}-(\d{{4}}-\d{{2}}-\d{{2}}){re.escape(db.suffix)}$")
    if not folder.is_dir():
        return {}
    named = sorted((m[1], f) for f in folder.iterdir() if (m := ours.match(f.name)))
    return {date.fromisoformat(day): f for day, f in named}


def _let_go(db: Path, folder: Path, keep: int) -> None:
    """Remove this database's backups but the newest `keep` days'."""
    for old in list(backups(db, folder).values())[:-keep]:
        old.unlink(missing_ok=True)


async def keep_backing_up(
    db: Path,
    folder: Path,
    *,
    keep: int,
    every_s: float,
    today: Callable[[], date],
    ended: Callable[[Exception | None], Awaitable[None]] | None = None,
) -> None:
    """Back the books up now and every `every_s` seconds, off the event loop, for as long as
    the app runs. One that fails is logged and tried again at the next turn. `ended` is told how
    each ended: what stopped it, or None."""
    if keep <= 0 or str(db) == MEMORY:
        return
    warned = False
    while True:
        failed: Exception | None = None
        try:
            made = await asyncio.to_thread(back_up, db, folder, today(), keep=keep)
            log.debug("the books are backed up to %s", made)
        except OneFileError as exc:
            failed = exc
            if not warned:  # the same answer every hour: logged once
                log.warning("%s", exc)
                warned = True
        except Exception as exc:
            failed = exc
            log.exception("the books' backup failed; it is tried again in %.0f s", every_s)
        if ended is not None:
            await ended(failed)
        await asyncio.sleep(every_s)
