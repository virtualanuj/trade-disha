"""Shared fixtures: an app wired to the synthetic feed and a database of its own, the day's
disclaimer accepted.

Loaded in every environment through the `pytest11` entry point, so it imports core alone. The
app is the one whose folder the test is in (spec §29.2): `apps/nse/tests` starts the NSE app.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import accept_disclaimer
from tradedisha.testsupport.apps import app_of_test, app_settings


@pytest.fixture
def app_name(request: pytest.FixtureRequest) -> str:
    """The app the test belongs to."""
    return app_of_test(request.path)


@pytest.fixture
def settings(app_name: str, tmp_path: Path) -> CoreSettings:
    """That app's settings; its MCX markets have no prices (`mcx_client` gives them some)."""
    return app_settings(app_name, tmp_path)


@pytest.fixture
def client(settings: CoreSettings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        accept_disclaimer(c)
        yield c


@pytest.fixture
def mcx_client(settings: CoreSettings) -> Iterator[TestClient]:
    """The same app with the MCX markets on the synthetic feed too."""
    with TestClient(create_app(settings.model_copy(update={"synthetic_mcx": True}))) as c:
        accept_disclaimer(c)
        yield c
