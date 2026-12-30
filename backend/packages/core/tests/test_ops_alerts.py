"""The Ops pane's alerts: one for each thing to do (spec §8.3, §8.4)."""

import errno
import os
import sqlite3
from datetime import date, datetime, time
from pathlib import Path

import pytest

from tradedisha.core.clock import IST
from tradedisha.core.main import next_try
from tradedisha.core.ops_alerts import (
    BackupReason,
    Moved,
    MoveDone,
    NotMoved,
    backup_failed,
    move_alerts,
    move_done,
)
from tradedisha.core.store.backup import BackupError, DamagedError, OneFileError
from tradedisha.core.store.move import Copied


def ms(day: int, hour: int, minute: int) -> int:
    at = datetime.combine(date(2026, 12, day), time(hour, minute), tzinfo=IST)
    return int(at.timestamp() * 1000)


def test_failures_of_one_reason_are_one_alert_the_most_pressing_first(tmp_path: Path) -> None:
    alerts = move_alerts(
        [
            Copied("", "2026-12-28", error="the copy ended with 1", reason="stopped"),
            Copied("ticks", "2026-12-26", error="full", reason="disk_full"),
            Copied("bullion_ticks", "2026-12-26", error="full", reason="disk_full"),
        ],
        tmp_path / "live.sqlite",
        at_ms=1,
        retry_ms=2,
    )

    assert [a.reason for a in alerts] == ["disk_full", "stopped"]
    assert alerts[0].failed == (
        NotMoved("2026-12-26", "ticks", "full"),
        NotMoved("2026-12-26", "bullion_ticks", "full"),
    )
    assert alerts[1].failed == (NotMoved(None, None, "the copy ended with 1"),)
    assert alerts[0].folder == str(tmp_path / "live.days")
    assert alerts[0].free_bytes is not None


def test_no_failure_is_no_alert_and_a_disk_that_cannot_be_read_still_raises_one(
    tmp_path: Path,
) -> None:
    db = tmp_path / "gone" / "live.sqlite"
    assert move_alerts([], db, at_ms=1, retry_ms=2) == []
    (alert,) = move_alerts([Copied("ticks", "2026-12-26", error="?")], db, at_ms=1, retry_ms=2)
    assert (alert.reason, alert.free_bytes) == ("other", None)


def test_a_file_that_did_not_match_is_information_and_the_rest_are_alerts(tmp_path: Path) -> None:
    failures = [
        Copied("ticks", "2026-12-26", error="differs", reason="mismatch"),
        Copied("bullion_ticks", "2026-12-26", error="full", reason="disk_full"),
    ]
    alerts = move_alerts(failures, tmp_path / "live.sqlite", at_ms=1, retry_ms=2)
    assert [(a.reason, a.level) for a in alerts] == [("disk_full", "alert"), ("mismatch", "info")]


def test_a_move_that_went_well_says_what_it_moved() -> None:
    done = move_done([Copied("ticks", "2026-12-26", 50)], at_ms=1)
    assert done == MoveDone(1, (Moved("2026-12-26", "ticks", 50),))


def test_the_next_try_is_half_an_hour_on_or_the_new_days_move_time() -> None:
    assert next_try(ms(28, 8, 5), time(8, 0)) == ms(28, 8, 35)
    assert next_try(ms(28, 23, 45), time(8, 0)) == ms(29, 8, 0)


def sqlite_error(code: int) -> sqlite3.Error:
    exc = sqlite3.OperationalError("as SQLite says it")
    exc.sqlite_errorcode = code
    return exc


@pytest.mark.parametrize(
    ("exc", "want"),
    [
        (sqlite_error(sqlite3.SQLITE_FULL), "disk_full"),
        (OSError(errno.ENOSPC, "No space left on device"), "disk_full"),
        (PermissionError(errno.EACCES, "Permission denied"), "not_writable"),
        (DamagedError("the copy did not check out"), "damaged"),
        (sqlite_error(sqlite3.SQLITE_CORRUPT), "damaged"),
        (sqlite_error(sqlite3.SQLITE_CORRUPT_INDEX), "damaged"),  # one of its extended codes
        (sqlite_error(sqlite3.SQLITE_NOTADB), "damaged"),
        (OneFileError("divide it"), "one_file"),
        (sqlite_error(sqlite3.SQLITE_CANTOPEN), "other"),
        (BackupError("?"), "other"),
        (MemoryError(), "other"),
    ],
)
def test_why_a_backup_failed_is_what_the_admin_can_act_on(
    exc: Exception, want: BackupReason, tmp_path: Path
) -> None:
    got = backup_failed(exc, tmp_path / "live.sqlite", tmp_path, at_ms=1, retry_ms=2)
    assert got.reason == want
    assert got.error == f"{type(exc).__name__}: {exc}"


def test_a_backup_that_failed_says_how_old_the_newest_one_is(tmp_path: Path) -> None:
    db, folder = tmp_path / "live.sqlite", tmp_path / "backups"
    none = backup_failed(OSError("?"), db, folder, at_ms=1, retry_ms=2)
    assert (none.newest_ms, none.free_bytes, none.folder) == (None, None, str(folder))

    folder.mkdir()
    for name, at_ms in (
        ("live-2026-12-27.sqlite", ms(27, 23, 10)),
        ("live-2026-12-28.sqlite", ms(28, 14, 5)),
        ("other-2026-12-29.sqlite", ms(29, 9, 0)),  # another database's
    ):
        (folder / name).write_text("a backup")
        os.utime(folder / name, ns=(at_ms * 1_000_000, at_ms * 1_000_000))
    got = backup_failed(OSError("?"), db, folder, at_ms=1, retry_ms=2)
    assert got.newest_ms == ms(28, 14, 5)
    assert got.free_bytes is not None
