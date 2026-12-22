"""FastAPI dependencies: the shared AppState, and the lock on Admin's routes."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from starlette.requests import HTTPConnection

from tradedisha.core.app_state import AppState

ADMIN_LOCKED = "admin_locked"  # the 401's detail: the page asks for a code


def get_state(request: Request) -> AppState:
    return cast(AppState, request.app.state.td)


State = Annotated[AppState, Depends(get_state)]


def admin_cookie(state: AppState) -> str:
    """The cookie's name, with the port: browsers share a host's cookies between ports, and
    two apps on one machine must not end each other's sessions."""
    return f"tradedisha_admin_{state.settings.bind_port}"


def admin_token(conn: HTTPConnection, state: AppState) -> str | None:
    return conn.cookies.get(admin_cookie(state))


async def admin_only(request: Request, state: State) -> None:
    """Refuse with 401 while Admin is locked for this browser (spec §14.5). A change counts as
    use and extends the session; a GET does not, as the drawers poll."""
    token = admin_token(request, state)
    if not state.admin.allows(token):
        raise HTTPException(status_code=401, detail=ADMIN_LOCKED)
    if request.method != "GET":
        state.admin.touch(token)


AdminOnly = Depends(admin_only)
"""For `dependencies=[AdminOnly]` on a router or a route."""
