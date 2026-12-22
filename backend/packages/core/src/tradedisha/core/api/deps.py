"""FastAPI dependencies: the shared AppState, who is asking, and what they may use."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from starlette.requests import HTTPConnection

from tradedisha.core.app_state import AppState
from tradedisha.core.store.users import OWNER, User

ADMIN_LOCKED = "admin_locked"  # the 401's detail: the page asks for a code


def get_state(request: Request) -> AppState:
    return cast(AppState, request.app.state.td)


State = Annotated[AppState, Depends(get_state)]


def user_cookie(state: AppState) -> str:
    """The signed-in user's cookie, with the port, as `admin_cookie`."""
    return f"tradedisha_user_{state.settings.bind_port}"


def user_token(conn: HTTPConnection, state: AppState) -> str | None:
    return conn.cookies.get(user_cookie(state))


def user_of(conn: HTTPConnection, state: AppState) -> User | None:
    """Who is asking: the owner where accounts are off, else whom `api/signed_in.py` found,
    None on an open route nobody is signed in on."""
    if state.accounts is None:
        return OWNER
    return cast("User | None", getattr(conn.state, "user", None))


def current_user(request: Request, state: State) -> User:
    user = user_of(request, state)
    if user is None:
        raise HTTPException(status_code=401, detail="sign_in")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def admin_cookie(state: AppState) -> str:
    """The cookie's name, with the port: browsers share a host's cookies between ports, and
    two apps on one machine must not end each other's sessions."""
    return f"tradedisha_admin_{state.settings.bind_port}"


def admin_token(conn: HTTPConnection, state: AppState) -> str | None:
    """What the lock on Admin knows this browser by: with accounts, its sign-in."""
    if state.accounts is not None:
        return user_token(conn, state)
    return conn.cookies.get(admin_cookie(state))


async def owner_only(user: CurrentUser) -> None:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Only the owner can use this.")


async def traders_only(user: CurrentUser) -> None:
    if not user.can_trade:
        raise HTTPException(status_code=403, detail="This account has no paper trades.")


async def admin_only(request: Request, state: State, user: CurrentUser) -> None:
    """Refuse a user who is not the owner with 403, and with 401 while Admin is locked for this
    browser (spec §14.5). A change counts as use and extends the session; a GET does not, as
    the drawers poll."""
    await owner_only(user)
    token = admin_token(request, state)
    if not state.admin.allows(token):
        raise HTTPException(status_code=401, detail=ADMIN_LOCKED)
    if request.method != "GET":
        state.admin.touch(token)


AdminOnly = Depends(admin_only)
"""For `dependencies=[AdminOnly]` on a router or a route."""
OwnerOnly = Depends(owner_only)
"""The owner, whether or not Admin is locked: the lock's own routes."""
TraderOnly = Depends(traders_only)
"""Everyone but a viewer: the paper trades and the bank."""
