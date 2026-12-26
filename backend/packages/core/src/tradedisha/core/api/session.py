"""Signing in and out (spec §10.6), and whether the app is up: the only core routes that answer a
browser not signed in. With the sign-in off, `GET /session` says so and the rest are 404."""

from __future__ import annotations

import math

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.requests import HTTPConnection

from tradedisha.core.api.deps import SignedInUser, State
from tradedisha.core.api.schemas import SessionOut, SignInIn, UpOut
from tradedisha.core.app_state import AppState
from tradedisha.core.codes import CodeError
from tradedisha.core.config import CoreSettings
from tradedisha.core.users import Users

router = APIRouter()


def cookie_name(settings: CoreSettings) -> str:
    """With the port, as a browser sends one host's cookies to every port of it: two apps on
    one machine must not sign each other out."""
    return f"tradedisha_session_{settings.bind_port}"


def session_token(conn: HTTPConnection, state: AppState) -> str | None:
    return conn.cookies.get(cookie_name(state.settings))


def _users(state: AppState) -> Users:
    if state.users is None:
        raise HTTPException(status_code=404, detail="Nobody signs in to this app.")
    return state.users


@router.get("/session", response_model=SessionOut)
async def session(state: State, user: SignedInUser) -> SessionOut:
    return SessionOut(sign_in=state.users is not None, name=user.name if user else None)


@router.post("/session", status_code=204)
async def sign_in(body: SignInIn, request: Request, response: Response, state: State) -> None:
    """Name and code: a cookie until midnight IST. 401 for a wrong one; 429 with `Retry-After`
    while no code is taken."""
    users = _users(state)
    address = request.client.host if request.client else "?"
    try:
        done = users.sign_in(body.name, body.code, address)
    except CodeError as exc:
        if exc.wait_ms is None:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        retry = {"Retry-After": str(math.ceil(exc.wait_ms / 1000))}
        raise HTTPException(status_code=429, detail=str(exc), headers=retry) from exc
    users.sign_out(session_token(request, state))  # the session it replaces
    response.set_cookie(
        cookie_name(state.settings),
        done.token,
        max_age=math.ceil((done.expires_ts - users.now()) / 1000),
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@router.delete("/session", status_code=204)
async def sign_out(request: Request, response: Response, state: State) -> None:
    _users(state).sign_out(session_token(request, state))
    response.delete_cookie(cookie_name(state.settings), httponly=True, samesite="strict")


@router.get("/up", response_model=UpOut)
async def up(state: State) -> UpOut:
    """That the app runs, which app, and which markets are open: what to ask before stopping it,
    as a restart leaves a gap in an open market's ticks (spec §2.4)."""
    clocks = state.market_clocks.items()
    return UpOut(
        status="ok",
        app=state.settings.app,
        market_status=state.clock.status(),
        open_markets=[name for name, c in clocks if c.status() in ("live", "pre_open")],
    )
