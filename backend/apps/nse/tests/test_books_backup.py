"""The running app backs its books up (spec §8.3)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tradedisha.core.config import CoreSettings
from tradedisha.core.events import AlertsChanged
from tradedisha.core.main import create_app
from tradedisha.core.ops_alerts import BackupFailed
from tradedisha.testsupport.app import app_state, next_frame, read_hello, wait_until


def test_the_app_writes_the_days_backup_of_its_books_once_it_is_up(
    settings: CoreSettings, tmp_path: Path
) -> None:
    kept = settings.model_copy(update={"backup_keep_days": 3})
    with TestClient(create_app(kept)):
        wait_until(lambda: any(settings.backup_dir.glob("test-*.sqlite")), what="the backup")
        (made,) = settings.backup_dir.glob("test-*.sqlite")
        copy = sqlite3.connect(made)
        names = {str(r[0]) for r in copy.execute("SELECT name FROM sqlite_master")}
        copy.close()
    assert "config_versions" in names  # the books
    assert "ticks" not in names  # and nothing recorded


def test_the_app_takes_no_backup_when_no_days_are_kept(settings: CoreSettings) -> None:
    assert settings.backup_keep_days == 0  # the tests' own default
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/health").status_code == 200
    assert not settings.backup_dir.exists()


def test_a_backup_that_fails_is_an_alert_until_one_is_good(settings: CoreSettings) -> None:
    """A file stands where the backups' folder should be, until it is taken away."""
    in_the_way = settings.backup_dir
    in_the_way.write_text("not a folder")
    kept = settings.model_copy(update={"backup_keep_days": 3, "backup_minutes": 0.005})

    def health(client: TestClient) -> dict[str, Any]:
        found: dict[str, Any] = client.get("/api/health").json()
        return found

    with TestClient(create_app(kept)) as client:
        wait_until(lambda: health(client)["backup_failed"] is not None, what="the alert")
        failed = health(client)["backup_failed"]
        assert (failed["reason"], failed["newest_ms"]) == ("other", None)
        assert "FileExistsError" in failed["error"]
        assert failed["folder"] == str(in_the_way.resolve())
        assert failed["retry_ms"] == failed["at_ms"] + 300

        state = app_state(client)
        told: list[BackupFailed | None] = []
        state.events.subscribe(AlertsChanged, lambda _: told.append(state.backup_failed))
        state.alerts = []  # as a good move of the market data leaves them
        assert health(client)["backup_failed"] is not None

        with client.websocket_connect("/ws") as ws:
            assert read_hello(ws)["payload"]["health"]["backup_failed"] is not None
            in_the_way.unlink()
            next_frame(ws, "health", lambda h: h["backup_failed"] is None)
        # the pages are told of it by itself: the feed's own news sends that frame too
        wait_until(lambda: None in told, what="the pages told that a backup is good")
    assert any(settings.backup_dir.glob("test-*.sqlite"))
