"""Shared fixtures: an app wired to the synthetic feed and an in-memory database.

Loaded in every environment through the `pytest11` entry point, so it imports core alone:
`FullSettings` (every package) is imported when a test asks for the `settings` fixture.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.main import create_app
from tradedisha.testsupport.apps import settings_defaults

if TYPE_CHECKING:
    from tradedisha.testsupport.settings import FullSettings


@pytest.fixture
def settings(tmp_path: Path) -> FullSettings:
    from tradedisha.testsupport.settings import FullSettings  # noqa: PLC0415

    return FullSettings(**settings_defaults(tmp_path))


@pytest.fixture
def client(settings: FullSettings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture
def mcx_client(settings: FullSettings) -> Iterator[TestClient]:
    """The same app with the MCX markets on the synthetic feed too."""
    with TestClient(create_app(settings.model_copy(update={"synthetic_mcx": True}))) as c:
        yield c
