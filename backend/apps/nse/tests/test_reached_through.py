"""The app is the same however it is reached (spec §2.4): by its own address, or through a proxy or
a tunnel on the machine, under any name and port. Nothing in it is told which."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import NamedTuple, cast

import pytest
from fastapi.testclient import TestClient
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocketDisconnect
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from tradedisha.core.api.signed_in import SIGNED_OUT_CODE
from tradedisha.core.codes import MAX_WRONG
from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import read_hello
from tradedisha.testsupport.users import code_of, sign_in, with_sign_in


class Way(NamedTuple):
    page: str  # what the browser's address bar has
    proxied: bool


WAYS = {
    "its own address": Way("http://127.0.0.1:8000", proxied=False),
    "a domain": Way("https://trade.example.com", proxied=True),
    "a tunnel, on a port of its own": Way("https://mac.tail1234.ts.net:8443", proxied=True),
}


class Road:
    """What lies between the browser and the app. A proxy ends the HTTPS and calls the app over
    plain HTTP from this machine, with the browser's `Host`, address and scheme passed on."""

    def __init__(self, app: ASGIApp, way: Way) -> None:
        # uvicorn puts this in front of the app when it serves it. It names ASGI's types its own
        # way; to Starlette its middleware is one more app
        behind_proxy = cast("Callable[[ASGIApp], ASGIApp]", ProxyHeadersMiddleware)
        self.app = behind_proxy(app)
        self.way = way
        self.visitor = "203.0.113.7"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            scope = dict(scope)
            scope["client"] = (self.visitor, 50000)
            if self.way.proxied:
                scope["client"] = ("127.0.0.1", 50000)
                scope["scheme"] = "http" if scope["type"] == "http" else "ws"
                scope["headers"] = [
                    *scope["headers"],
                    (b"x-forwarded-for", self.visitor.encode()),
                    (b"x-forwarded-proto", b"https"),
                ]
        await self.app(scope, receive, send)


@contextmanager
def _browser(settings: CoreSettings, way: Way) -> Iterator[tuple[TestClient, Road]]:
    road = Road(create_app(with_sign_in(settings)), way)
    with TestClient(road, base_url=way.page, headers={"origin": way.page}) as browser:
        yield browser, road


@pytest.fixture(params=list(WAYS.values()), ids=list(WAYS))
def way(request: pytest.FixtureRequest) -> Way:
    found: Way = request.param
    return found


def test_the_page_works_the_same_every_way(settings: CoreSettings, way: Way) -> None:
    socket = way.page.replace("http", "ws", 1) + "/ws"
    with _browser(settings, way) as (browser, _):
        assert browser.get("/api/health").status_code == 401
        with pytest.raises(WebSocketDisconnect) as shut, browser.websocket_connect(socket):
            pass
        assert shut.value.code == SIGNED_OUT_CODE

        r = browser.post("/api/session", json={"name": "anuj", "code": code_of("anuj")})
        assert r.status_code == 204
        assert ("secure" in r.headers["set-cookie"].lower()) == way.page.startswith("https")
        assert browser.get("/api/health").status_code == 200
        with browser.websocket_connect(socket) as ws:
            read_hello(ws)

        evil = {"origin": "https://evil.example"}
        assert browser.get("/api/health", headers=evil).status_code == 403


def test_a_guesser_stops_only_their_own_address(settings: CoreSettings, way: Way) -> None:
    with _browser(settings, way) as (browser, road):
        wrong = [
            browser.post("/api/session", json={"name": "anuj", "code": "x"})
            for _ in range(MAX_WRONG)
        ]
        assert wrong[-1].status_code == 429
        road.visitor = "198.51.100.9"
        sign_in(browser, "anuj")
