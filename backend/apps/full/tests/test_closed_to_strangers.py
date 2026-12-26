"""With the sign-in on, nothing of any market, connector or feature answers a browser that is not
signed in (spec §10.6). Every route the full app has is tried, so a new one is covered too."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tradedisha.core.api.signed_in import SIGN_IN, SIGNED_OUT_CODE
from tradedisha.core.config import CoreSettings
from tradedisha.testsupport.apps import route_paths
from tradedisha.testsupport.users import closed_app

OPEN = {
    ("GET", "/api/session"),
    ("POST", "/api/session"),
    ("DELETE", "/api/session"),
    ("GET", "/api/up"),
    ("GET", "/api/auth/callback"),  # Upstox's redirect back
}


@pytest.fixture
def stranger(settings: CoreSettings) -> Iterator[TestClient]:
    with closed_app(settings) as client:
        yield client


def test_every_route_but_the_sign_in_is_refused(stranger: TestClient) -> None:
    calls, sockets = route_paths(stranger)
    assert calls >= OPEN
    assert {path for _, path in calls} >= {"/api/health", "/api/paper-trades", "/api/upstox"}
    for method, path in sorted(calls - OPEN):
        r = stranger.request(method, path, json={})
        assert (r.status_code, r.json()["detail"]) == (401, SIGN_IN), (method, path)

    assert sockets == {"/ws", "/ws/raw", "/ws/next-chain/1", "/ws/share/1"}
    for path in sockets:
        with pytest.raises(WebSocketDisconnect) as shut, stranger.websocket_connect(path):
            pass
        assert shut.value.code == SIGNED_OUT_CODE, path


def test_the_open_routes_say_nothing_of_the_app(stranger: TestClient) -> None:
    assert stranger.get("/api/session").json() == {"sign_in": True, "name": None}
    up = stranger.get("/api/up").json()
    assert set(up) == {"status", "app", "market_status", "open_markets"}
    assert (up["status"], up["app"]) == ("ok", "full")
    # Upstox's login is refused for its own reasons, not for want of a sign-in
    assert stranger.get("/api/auth/callback").status_code == 400
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert stranger.get(path).status_code == 404
