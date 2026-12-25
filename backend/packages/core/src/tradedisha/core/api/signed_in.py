"""The one check that keeps an app with the sign-in on closed (spec §10.6): every `/api` route
and every socket needs a signed-in user, but for the few named here and those a connector
declares. A new route is closed without asking for it.

Plain ASGI, in front of the routes, so it holds for sockets too: one that is open is closed
within a second of its session ending. The page's own files are open, as they hold no data.
"""

from __future__ import annotations

import asyncio
import contextlib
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


class SignedIn:
    def __init__(self, app: ASGIApp, open_paths: Collection[str], origins: Collection[str]) -> None:
        self.app = app
        self.open = OPEN_PATHS | frozenset(open_paths)
        self.origins = frozenset(origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        socket = scope["type"] == "websocket"
        path: str = scope.get("path", "")
        if not socket and not (scope["type"] == "http" and path.startswith("/api")):
            await self.app(scope, receive, send)
            return
        conn = HTTPConnection(scope)
        state: AppState = scope["app"].state.td
        users = state.users
        if users is None:  # `create_app` adds this check only with the sign-in on
            raise RuntimeError("no users to check a sign-in against")
        token = session_token(conn, state)
        user = users.current(token)
        conn.state.user = user
        refusal = self._refusal(conn, user, is_open=not socket and path in self.open)
        if refusal is not None:
            await _refuse(scope, receive, send, refusal)
        elif socket and user is not None:
            await self._watched(scope, receive, send, (users, token, user))
        else:
            await self.app(scope, receive, send)

    def _refusal(
        self, conn: HTTPConnection, user: User | None, *, is_open: bool
    ) -> tuple[int, str] | None:
        """(status, detail) when it may not go on."""
        origin = conn.headers.get("origin")
        if origin and origin not in self.origins and not _same_host(origin, conn):
            return 403, OTHER_SITE
        return None if is_open or user is not None else (401, SIGN_IN)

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


def _same_host(origin: str, conn: HTTPConnection) -> bool:
    return urlsplit(origin).netloc.lower() == conn.headers.get("host", "").lower()
