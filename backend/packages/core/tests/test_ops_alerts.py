"""The Ops pane's alerts: one for each thing to do (spec §9.4)."""

from datetime import date, datetime, time
from pathlib import Path

from tradedisha.core.clock import IST
from tradedisha.core.main import next_try
from tradedisha.core.ops_alerts import Moved, MoveDone, NotMoved, move_alerts, move_done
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
