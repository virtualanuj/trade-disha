"""The one check that keeps an app with accounts closed (spec §14.6): every `/api` route and
every socket needs a signed-in user who has accepted the terms, but for the few named here
and those a connector declares. A new route is closed until someone opens it.

Plain ASGI, before the routes, so it holds for sockets too: a signed-in one is closed within a
second of the session ending or the user's type changing. The page's own files are open.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Collection
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tradedisha.core.accounts import Accounts
from tradedisha.core.api.deps import user_token
from tradedisha.core.app_state import AppState
from tradedisha.core.store.users import User

SIGN_IN = "sign_in"  # the 401's detail: the page shows its sign-in screen
TERMS_NEEDED = "terms_needed"  # the 403's: it shows the terms
SIGNED_OUT_CODE = 4401  # a socket's close code
CHECK_S = 1.0

OPEN_PATHS = frozenset(
    {
        "/api/health",  # says only that the app is up
        "/api/session",
        "/api/session/terms",
        "/api/terms",
        "/api/register/open",
        "/api/register/accept",
        "/api/register/confirm",
    }
)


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
        accounts = state.accounts
        if accounts is None:  # the middleware is only added with accounts on
            raise RuntimeError("no accounts to check a sign-in against")
        token = user_token(conn, state)
        user = accounts.current(token)
        scope.setdefault("state", {})["user"] = user
        refusal = self._refusal(conn, accounts, user, path)
        if refusal is None:
            if socket and user is not None:
                await self._watched(scope, receive, send, (accounts, token, user))
            else:
                await self.app(scope, receive, send)
        elif socket:
            await send({"type": "websocket.close", "code": SIGNED_OUT_CODE, "reason": refusal[1]})
        else:
            await JSONResponse({"detail": refusal[1]}, refusal[0])(scope, receive, send)

    def _refusal(
        self, conn: HTTPConnection, accounts: Accounts, user: User | None, path: str
    ) -> tuple[int, str] | None:
        """(status, detail) when it may not go on."""
        origin = conn.headers.get("origin")
        if origin and origin not in self.origins and not _same_host(origin, conn):
            return 403, "other_site"
        if path in self.open and conn.scope["type"] == "http":
            return None
        if user is None:
            return 401, SIGN_IN
        if accounts.terms_needed(user):
            return 403, TERMS_NEEDED
        return None

    async def _watched(
        self, scope: Scope, receive: Receive, send: Send, who: tuple[Accounts, str | None, User]
    ) -> None:
        """Serve a socket for as long as this same user is signed in."""
        accounts, token, user = who
        ended = False

        async def still(message: Message) -> None:
            if not ended:
                await send(message)

        task = asyncio.ensure_future(self.app(scope, receive, still))
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=CHECK_S)
                if not task.done() and accounts.current(token) != user:
                    ended = True
                    with contextlib.suppress(Exception):  # it may have gone already
                        await send(
                            {"type": "websocket.close", "code": SIGNED_OUT_CODE, "reason": SIGN_IN}
                        )
                    return
            await task  # what it raised, if anything
        finally:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task


def _same_host(origin: str, conn: HTTPConnection) -> bool:
    return urlsplit(origin).netloc.lower() == conn.headers.get("host", "").lower()
