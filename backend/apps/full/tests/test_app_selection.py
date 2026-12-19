"""`TRADEDISHA_APP` picks the app; an unknown one refuses to start and names the others."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.main import create_app
from tradedisha.core.modules import UnknownAppError
from tradedisha.testsupport.app import feed_session
from tradedisha.testsupport.settings import FullSettings


def test_the_full_app_is_the_default(client: TestClient) -> None:
    assert [m.name for m in feed_session(client).modules] == ["nse", "bullion", "macro", "trade"]
    assert client.get("/api/health").json()["modules"] == ["nse", "bullion", "macro", "trade"]


def test_an_unknown_app_refuses_to_start(settings: FullSettings) -> None:
    with pytest.raises(UnknownAppError, match="installed: bullion, full, nse"):
        create_app(settings.model_copy(update={"app": "nope"}))
