"""Shared fixtures: an app wired to the synthetic feed and an in-memory database."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.main import create_app
from tradedisha.testsupport.settings import FullSettings


@pytest.fixture
def settings(tmp_path: Path) -> FullSettings:
    return FullSettings(
        _env_file=None,  # the developer's own .env must not change what the tests see
        db_path=tmp_path / "test.sqlite",
        log_dir=tmp_path / "logs",  # the Logs drawer reads here (E60); never the repo's
        feed_provider="synthetic",
        synthetic_ticks_per_second=200,
        synthetic_seed=7,
        synthetic_mcx=False,  # NIFTY alone; the MCX tests turn it on
        strike_window=2,
        ws_tick_hz=50,
    )


@pytest.fixture
def client(settings: FullSettings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c
