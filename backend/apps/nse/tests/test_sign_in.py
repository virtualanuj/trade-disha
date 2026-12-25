"""An app people sign in to: the sign-in, its end, and each user's own disclaimer (spec §10.6)."""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from tradedisha.core.api.signed_in import OTHER_SITE, SIGNED_OUT_CODE
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import MAX_WRONG, new_secret
from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app
from tradedisha.core.store.db import connect
from tradedisha.core.users import USED, UserError, Users
from tradedisha.testsupport.app import (
    accept_disclaimer,
    app_state,
    next_frame,
    on_loop,
    read_hello,
)
from tradedisha.testsupport.users import browser_of, closed_app, code_of, sign_in, with_sign_in


@pytest.fixture
def closed(settings: CoreSettings) -> Iterator[TestClient]:
    with closed_app(settings) as client:
        yield client


def _users(client: TestClient) -> Users:
    users = app_state(client).users
    assert users is not None
    return users


def test_a_name_and_a_code_open_the_app_for_the_day(closed: TestClient) -> None:
    given = code_of("anuj")
    r = closed.post("/api/session", json={"name": "Anuj", "code": given})
    assert r.status_code == 204
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "secure" not in cookie  # plain http here; over https it is
    age = re.search(r"max-age=(\d+)", cookie)
    assert age is not None
    assert 0 < int(age[1]) <= 86_400

    assert closed.get("/api/session").json() == {"sign_in": True, "name": "anuj"}
    assert closed.get("/api/health").status_code == 200
    with closed.websocket_connect("/ws") as ws:
        read_hello(ws)

    assert closed.delete("/api/session").status_code == 204
    assert closed.get("/api/health").status_code == 401
    again = closed.post("/api/session", json={"name": "anuj", "code": given})
    assert (again.status_code, again.json()["detail"]) == (401, USED)


def test_the_cookie_is_secure_over_https(settings: CoreSettings) -> None:
    app = create_app(with_sign_in(settings))
    with TestClient(app, base_url="https://testserver") as client:
        r = client.post("/api/session", json={"name": "anuj", "code": code_of("anuj")})
        assert "secure" in r.headers["set-cookie"].lower()


def test_guessing_is_stopped_with_the_wait(closed: TestClient) -> None:
    said = [
        closed.post("/api/session", json={"name": "anuj", "code": "x"}) for _ in range(MAX_WRONG)
    ]
    assert [r.status_code for r in said] == [401] * (MAX_WRONG - 1) + [429]
    assert int(said[-1].headers["retry-after"]) == 300
    r = closed.post("/api/session", json={"name": "anuj", "code": code_of("anuj")})
    assert r.status_code == 429


def test_another_site_is_refused_even_signed_in(closed: TestClient) -> None:
    sign_in(closed, "anuj")
    for origin, status in (
        ("https://evil.example", 403),
        ("null", 403),
        ("http://testserver", 200),
        ("http://localhost:5173", 200),  # the Vite dev server
    ):
        r = closed.get("/api/health", headers={"origin": origin})
        assert r.status_code == status, origin
        if status == 403:
            assert r.json()["detail"] == OTHER_SITE
    with (
        pytest.raises(WebSocketDisconnect),
        closed.websocket_connect("/ws", headers={"origin": "https://evil.example"}),
    ):
        pass


def _close_code(ws: WebSocketTestSession) -> int:
    """What the server closes the socket with, after the frames still on their way."""
    for _ in range(5000):
        try:
            ws.receive_text()
        except WebSocketDisconnect as shut:
            return shut.code
    raise AssertionError("the socket stayed open")


def test_an_open_socket_ends_with_its_session(
    closed: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whether the user is removed, on the command line say, or midnight comes."""
    sign_in(closed, "other")
    with closed.websocket_connect("/ws") as ws, closed.websocket_connect("/ws/raw") as raw:
        on_loop(closed, _users(closed).remove, "other")
        assert _close_code(ws) == _close_code(raw) == SIGNED_OUT_CODE
    sign_in(closed, "anuj")
    with closed.websocket_connect("/ws") as ws:
        monkeypatch.setattr(_users(closed), "now", lambda: epoch_ms_now() + 86_400_000)
        assert _close_code(ws) == SIGNED_OUT_CODE


def test_each_user_accepts_the_disclaimer_for_themselves(closed: TestClient) -> None:
    anuj, other = sign_in(closed, "anuj"), sign_in(closed, "other")
    with closed.websocket_connect("/ws") as others_page:
        assert read_hello(others_page)["payload"]["disclaimer"]["accepted"] is False
        browser_of(closed, anuj)
        with closed.websocket_connect("/ws") as anujs_page:
            assert read_hello(anujs_page)["payload"]["disclaimer"]["accepted"] is False
            accept_disclaimer(closed)
            assert next_frame(anujs_page, "disclaimer")["payload"]["accepted"] is True
            assert closed.post("/api/paper-trades", json={}).status_code == 422  # past the gate

            browser_of(closed, other)
            assert closed.post("/api/paper-trades", json={}).status_code == 403
            # the other's page is told only once they accept too
            on_loop(closed, app_state(closed).disclaimer.accept, "cli", 2)
            assert next_frame(others_page, "disclaimer")["payload"]["accepted"] is True
    assert closed.post("/api/paper-trades", json={}).status_code == 422

    rows = app_state(closed).conn.execute(
        "SELECT u.name, d.via FROM disclaimer_acceptances d JOIN users u ON u.id = d.user_id"
        " ORDER BY d.id"
    )
    assert [tuple(r) for r in rows] == [("anuj", "web"), ("other", "cli")]


def test_with_nobody_to_sign_in_the_app_does_not_start(settings: CoreSettings) -> None:
    alone = settings.model_copy(update={"sign_in": True})
    with pytest.raises(UserError, match="make user-add"), TestClient(create_app(alone)):
        pass
    # what it left is a database `user-add` can write to
    conn = connect(settings.db_path, [])
    Users(conn).add("anuj", new_secret())
    conn.close()
    with TestClient(create_app(alone)) as client:
        assert client.get("/api/health").status_code == 401


def test_with_the_sign_in_off_nobody_is_asked(client: TestClient) -> None:
    assert client.get("/api/session").json() == {"sign_in": False, "name": None}
    assert client.post("/api/session", json={"name": "a", "code": "1"}).status_code == 404
    assert client.delete("/api/session").status_code == 404
    assert client.get("/api/up").json()["app"] == "nse"
