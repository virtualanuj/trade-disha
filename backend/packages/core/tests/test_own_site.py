"""Whose page a request came from (spec §10.7): `OwnSite` before a stand-in app, so every case is
tried without starting a market. That each app has it in front of its routes and sockets is
checked where an app runs."""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from tradedisha.core.api.signed_in import OTHER_SITE, OwnSite

EVIL = "https://evil.example"
ALLOWED = "https://desk.example"  # a site the settings name


async def _answer(_: Request) -> JSONResponse:
    return JSONResponse({"ok": True})


async def _page(_: Request) -> PlainTextResponse:
    return PlainTextResponse("the page")


async def _socket(ws: WebSocket) -> None:
    await ws.accept()
    await ws.send_text("hello")
    await ws.close()


def _client(*, local: bool) -> TestClient:
    routes = [
        Route("/api/health", _answer),
        Route("/api/change", _answer, methods=["POST"]),
        Route("/index.html", _page),
        WebSocketRoute("/ws", _socket),
    ]
    app = Starlette(routes=routes)
    app.add_middleware(OwnSite, origins=[ALLOWED], local=local)
    return TestClient(app)


def _origin(origin: str | None, host: str | None = None) -> dict[str, str]:
    return {k: v for k, v in (("origin", origin), ("host", host)) if v is not None}


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        (None, 200),  # a script, or the broker's way back from its login
        ("http://127.0.0.1:8000", 200),  # the app's own page
        ("http://[::1]:8000", 200),
        ("http://localhost:5174", 200),  # Vite, where 5173 was taken
        ("http://LOCALHOST:8000", 200),
        (ALLOWED, 200),
        ("null", 403),  # a page from a file, or one in a sandbox
        ("http://localhost.evil.example", 403),
        ("http://127.0.0.1.evil.example:8000", 403),
        ("http://[broken", 403),
        (EVIL, 403),
    ],
)
def test_whose_page_is_answered_on_a_machine_only_it_reaches(
    origin: str | None, status: int
) -> None:
    r = _client(local=True).get("/api/health", headers=_origin(origin))
    assert r.status_code == status
    if status == 403:
        assert r.json()["detail"] == OTHER_SITE


def test_a_name_pointed_at_this_machine_is_another_site() -> None:
    """Its `Host` is the site's own name, so the two agreeing proves nothing here."""
    headers = _origin("http://evil.example:8000", "evil.example:8000")
    assert _client(local=True).get("/api/health", headers=headers).status_code == 403


@pytest.mark.parametrize(
    ("origin", "host", "status"),
    [
        (None, "desk.example", 200),
        ("https://trade.example", "trade.example", 200),  # the page the app itself served
        ("https://Trade.Example", "trade.example", 200),
        ("http://192.168.1.5:8000", "192.168.1.5:8000", 200),
        (ALLOWED, "trade.example", 200),
        (EVIL, "trade.example", 403),
        ("https://trade.example:8443", "trade.example", 403),  # another port is another site
        ("http://127.0.0.1:8000", "trade.example", 403),  # no name of this machine counts there
        ("null", "trade.example", 403),
    ],
)
def test_whose_page_is_answered_where_others_reach_the_app(
    origin: str | None, host: str, status: int
) -> None:
    r = _client(local=False).get("/api/health", headers=_origin(origin, host))
    assert r.status_code == status


@pytest.mark.parametrize("local", [True, False])
def test_another_site_changes_nothing_and_opens_no_socket(local: bool) -> None:
    client = _client(local=local)
    r = client.post("/api/change", headers={"origin": EVIL})
    assert (r.status_code, r.json()["detail"]) == (403, OTHER_SITE)
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws", headers={"origin": EVIL}) as ws,
    ):
        ws.receive_text()
    with client.websocket_connect("/ws") as ws:  # the app's own page, or a script
        assert ws.receive_text() == "hello"


def test_the_pages_own_files_are_for_anyone() -> None:
    """Only `/api` and the sockets are guarded: a page's files hold nothing of the trader's."""
    r = _client(local=True).get("/index.html", headers={"origin": EVIL})
    assert (r.status_code, r.text) == (200, "the page")
