"""`TRADEDISHA_APP` picks the app; an unknown one refuses to start and names the others."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.apps import UnknownAppError
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import feed_session
from tradedisha.testsupport.settings import FullSettings


def test_the_full_app_is_the_default(client: TestClient) -> None:
    names = ["nse", "shares", "bullion", "macro", "trade"]
    assert [m.name for m in feed_session(client).modules] == names
    assert client.get("/api/health").json()["modules"] == names


def test_an_unknown_app_refuses_to_start(settings: FullSettings) -> None:
    with pytest.raises(UnknownAppError, match="installed: bullion, full, nse, shares"):
        create_app(settings.model_copy(update={"app": "nope"}))
