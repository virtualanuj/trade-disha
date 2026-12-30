"""The running app backs its books up (spec §8.3)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import wait_until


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
