"""Another website's page gets nothing from the app, with the sign-in off too (spec §10.7)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tradedisha.core.api.signed_in import OTHER_SITE
from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import read_hello

EVIL = "https://evil.example"


@pytest.mark.parametrize("path", ["/ws", "/ws/raw", "/ws/next-chain/NIFTY"])
def test_another_site_opens_no_socket(client: TestClient, path: str) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(path, headers={"origin": EVIL}) as ws,
    ):
        ws.receive_text()


def test_another_site_changes_nothing(client: TestClient) -> None:
    """A POST with no body needs no preflight, so a browser would send it."""
    r = client.post("/api/paper-trades/any/close", headers={"origin": EVIL})
    assert (r.status_code, r.json()["detail"]) == (403, OTHER_SITE)


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        (None, 200),  # a script, or the broker's way back from its login
        ("http://127.0.0.1:8000", 200),  # the app's own page
        ("http://[::1]:8000", 200),
        ("http://localhost:5174", 200),  # Vite, where 5173 was taken
        ("null", 403),
        ("http://localhost.evil.example", 403),
        ("http://[broken", 403),
    ],
)
def test_whose_page_is_answered(client: TestClient, origin: str | None, status: int) -> None:
    r = client.get("/api/health", headers={"origin": origin} if origin else {})
    assert r.status_code == status


def test_a_name_pointed_at_this_machine_is_another_site(client: TestClient) -> None:
    """Its `Host` is the site's own name, so the two agreeing proves nothing here."""
    headers = {"origin": "http://evil.example:8000", "host": "evil.example:8000"}
    assert client.get("/api/health", headers=headers).status_code == 403


def test_an_app_on_the_network_with_no_sign_in_does_not_start(settings: CoreSettings) -> None:
    """There a site that points its own name at this machine passes for the app's own page:
    its `Host` and its `Origin` agree. So the app is not started that way by an oversight."""
    on_the_network = settings.model_copy(update={"bind_host": "0.0.0.0"})
    with pytest.raises(ValueError, match="TRADEDISHA_SIGN_IN"):
        create_app(on_the_network)


def test_an_app_on_the_network_that_asks_everyone_to_sign_in_starts(
    settings: CoreSettings,
) -> None:
    signed_in = settings.model_copy(update={"bind_host": "0.0.0.0", "sign_in": True})
    assert create_app(signed_in) is not None


def test_an_app_opened_to_the_network_on_purpose_answers_its_own_page(
    settings: CoreSettings,
) -> None:
    """A container whose port only this machine reaches (the benchmark's)."""
    open_to_all = settings.model_copy(update={"bind_host": "0.0.0.0", "open_bind": True})
    own = {"origin": "http://192.168.1.5:8000", "host": "192.168.1.5:8000"}
    with TestClient(create_app(open_to_all)) as c:
        assert c.get("/api/health", headers=own).status_code == 200
        with c.websocket_connect("/ws", headers=own) as ws:
            read_hello(ws)
        assert c.get("/api/health", headers={**own, "origin": EVIL}).status_code == 403
