"""The app run for real (`create_app()` building its own settings from the home folder):
its log file, its levels and its one startup line (spec §12)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.main import create_app, startup_summary
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.logs import restored_logging


def test_the_summary_says_what_the_process_is(client: TestClient) -> None:
    line = startup_summary(app_state(client))
    assert line.startswith("starting app=full packages=core=")
    for part in ("nse=", "bullion=", "macro=", "upstox=", "ctrader="):
        assert part in line
    assert "roles=exchange_feed:synthetic feed=synthetic" in line
    assert " env=" in line
    assert " schema=core:13,ctrader:2,nse:5,shares:4,trade:10,upstox:2" in line


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home folder with the repository's config and a `.env` of its own."""
    for name in list(os.environ):
        if name.startswith("TRADEDISHA_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("TRADEDISHA_HOME", str(tmp_path))
    (tmp_path / "config").symlink_to(REPO_ROOT / "config")
    (tmp_path / ".env").write_text(
        "TRADEDISHA_APP=bullion\n"
        "TRADEDISHA_DB_PATH=data/test.sqlite\n"
        "TRADEDISHA_SYNTHETIC_MCX=true\n"
        'TRADEDISHA_LOG_LEVELS={"bullion":"DEBUG","nosuch":"DEBUG"}\n'
        "TRADEDISHA_STRKE_WINDOW=5\n",
        encoding="utf-8",
    )
    return tmp_path


def test_a_real_start_logs_to_its_apps_file_with_one_summary_line(home: Path) -> None:
    with restored_logging(), TestClient(create_app()):
        pass
    path = home / "data" / "logs" / "tradedisha-bullion.log"
    got = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    assert {g["app"] for g in got} == {"bullion"}
    assert "nse" not in {g["pkg"] for g in got}
    starts = [g["msg"] for g in got if g["msg"].startswith("starting app=")]
    assert len(starts) == 1
    assert "app=bullion packages=core=" in starts[0]
    assert f"home={home}" in starts[0]
    assert " env=.env " in starts[0]
    assert starts[0].endswith(" schema=core:13,ctrader:2,trade:10,upstox:2")  # no nse tables
    warnings = [g["msg"] for g in got if g["level"] == "WARNING"]
    assert any("nosuch" in w for w in warnings)  # a level for no package
    assert any("TRADEDISHA_STRKE_WINDOW" in w for w in warnings)  # a typo
    # bullion's own level is DEBUG; every other package stays at INFO
    assert {g["pkg"] for g in got if g["level"] == "DEBUG"} <= {"bullion"}
    assert not (home / "data" / "logs" / "tradedisha-full.log").exists()
