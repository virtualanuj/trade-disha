"""The checks in front of every `/api` route and every socket. A new route is behind them without
asking for it.

`OwnSite`, always on, refuses what another website's page sends (spec §10.7). `SignedIn` keeps an
app with the sign-in on closed (spec §10.6): everything needs a signed-in user, but for the few
paths named here and those a connector declares.

Plain ASGI, so they hold for sockets too: one that is open is closed within a second of its
session ending. The page's own files are open, as they hold no data.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
from collections.abc import Collection
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tradedisha.core.api.session import session_token
from tradedisha.core.app_state import AppState
from tradedisha.core.store.users import User
from tradedisha.core.users import Users

SIGN_IN = "sign_in"  # the 401's detail: the page shows its sign-in screen
OTHER_SITE = "other_site"
SIGNED_OUT_CODE = 4401  # a socket's close code
CHECK_S = 1.0

OPEN_PATHS = frozenset({"/api/session", "/api/up"})


class OwnSite:
    """A browser says which site's page sent a request (`Origin`), and lets any page open a socket
    or send a POST with no body. Scripts, and the broker's way back from its login, say none."""

    def __init__(self, app: ASGIApp, origins: Collection[str], *, local: bool) -> None:
        """`origins`: other sites allowed. `local`: only this machine reaches the app, so its own
        page has one of the machine's names for itself. The request's `Host` proves nothing then:
        a site can point its own name at this machine."""
        self.app = app
        self.origins = frozenset(origins)
        self.local = local

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not _guarded(scope) or self._own(HTTPConnection(scope)):
            await self.app(scope, receive, send)
        else:
            await _refuse(scope, receive, send, (403, OTHER_SITE))

    def _own(self, conn: HTTPConnection) -> bool:
        origin = conn.headers.get("origin")
        if not origin or origin in self.origins:
            return True
        try:
            url = urlsplit(origin)
            host = url.hostname or ""
        except ValueError:
            return False
        if self.local:
            return is_loopback(host)
        return url.netloc.lower() == conn.headers.get("host", "").lower()


class SignedIn:
    def __init__(self, app: ASGIApp, open_paths: Collection[str]) -> None:
        self.app = app
        self.open = OPEN_PATHS | frozenset(open_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not _guarded(scope):
            await self.app(scope, receive, send)
            return
        socket = scope["type"] == "websocket"
        conn = HTTPConnection(scope)
        state: AppState = scope["app"].state.td
        users = state.users
        if users is None:  # `create_app` adds this check only with the sign-in on
            raise RuntimeError("no users to check a sign-in against")
        token = session_token(conn, state)
        user = users.current(token)
        conn.state.user = user
        is_open = not socket and scope["path"] in self.open
        if user is None and not is_open:
            await _refuse(scope, receive, send, (401, SIGN_IN))
        elif socket and user is not None:
            await self._watched(scope, receive, send, (users, token, user))
        else:
            await self.app(scope, receive, send)

    async def _watched(
        self, scope: Scope, receive: Receive, send: Send, who: tuple[Users, str | None, User]
    ) -> None:
        """Serve a socket for as long as its user is signed in."""
        users, token, user = who
        ended = False

        async def still(message: Message) -> None:
            if not ended:
                await send(message)

        task = asyncio.ensure_future(self.app(scope, receive, still))
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=CHECK_S)
                if not task.done() and users.current(token) != user:
                    ended = True
                    with contextlib.suppress(Exception):  # it may have gone already
                        await _refuse(scope, receive, send, (401, SIGN_IN))
                    return
            await task  # what it raised, if anything
        finally:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task


async def _refuse(scope: Scope, receive: Receive, send: Send, why: tuple[int, str]) -> None:
    status, detail = why
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": SIGNED_OUT_CODE, "reason": detail})
    else:
        await JSONResponse({"detail": detail}, status)(scope, receive, send)


def _guarded(scope: Scope) -> bool:
    """Every socket and every `/api` path; not the page's files, nor the app's own start."""
    if scope["type"] == "websocket":
        return True
    path: str = scope.get("path", "")
    return scope["type"] == "http" and path.startswith("/api")


def is_loopback(host: str) -> bool:
    """Whether a host is this machine's name for itself."""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() == "localhost"
