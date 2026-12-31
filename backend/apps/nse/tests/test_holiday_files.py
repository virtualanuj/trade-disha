"""The holiday files kept by hand, in the running app (spec §4.1)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core import main
from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import app_state, wait_until


def test_a_day_added_to_the_file_shuts_the_market_without_a_restart(
    settings: CoreSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "NEW_DAY_CHECK_S", 0.02)
    file = tmp_path / "holidays.txt"
    file.write_text("")
    with TestClient(create_app(settings.model_copy(update={"holidays_file": file}))) as client:
        clock = app_state(client).clock
        day = clock.next_trading_day(clock.today())
        file.write_text(f"{day}  # added during the day\n")
        wait_until(lambda: clock.next_trading_day(day - timedelta(days=1)) > day)
