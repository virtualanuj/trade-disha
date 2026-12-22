"""Upstox login: send the browser to Upstox, take the code it comes back with (spec §14.1)."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import RedirectResponse

from tradedisha.core.api.deps import AdminOnly, State
from tradedisha.core.api.health import serves_frontend
from tradedisha.core.app_state import AppState
from tradedisha.upstox.auth import AuthError, AuthService
from tradedisha.upstox.connection import UpstoxConnection

log = logging.getLogger(__name__)
router = APIRouter()


def _auth(app: AppState) -> AuthService:
    """Upstox's login; 400 when this app has no Upstox connection or its feed needs none."""
    conn = app.connections.get(UpstoxConnection.name)
    if not isinstance(conn, UpstoxConnection) or not conn.auth.required:
        raise HTTPException(status_code=400, detail="This feed needs no login.")
    return conn.auth


@router.get("/auth/login", dependencies=[AdminOnly])
def login(app: State) -> RedirectResponse:
    """Redirect to Upstox's login page with a one-time `state`; 400 for a feed that needs
    no login, on the Analytics Token, or when the API key or secret is not set in `.env`."""
    auth = _auth(app)
    try:
        return RedirectResponse(auth.begin_login(), status_code=302)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/auth/callback")
async def callback(
    app: State,
    code: Annotated[str | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
) -> RedirectResponse:
    """Upstox's redirect back: trade the code for a token, start the feed, then send the
    browser home. `state` must be one this app issued (`begin_login`), else 400; a feed
    that fails to start after a good login is a 502, and the token is kept."""
    if not code or not state:
        raise HTTPException(status_code=400, detail="Upstox did not send a login code.")
    try:
        await _auth(app).complete_login(code, state)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        await app.start_session()  # a new day's login starts a fresh session (enh. 45)
    except Exception as exc:
        log.exception("login succeeded but the feed did not start")
        raise HTTPException(
            status_code=502, detail=f"Logged in, but the feed did not start: {exc}"
        ) from exc
    home = "/" if serves_frontend(app.settings) else app.settings.frontend_url
    return RedirectResponse(home, status_code=302)


@router.post("/auth/logout", dependencies=[AdminOnly])
async def logout(app: State) -> dict[str, str]:
    """End the Upstox login now rather than at 03:30; the feed waits for the next login. 400
    on the Analytics Token, which is forgotten in Admin instead."""
    auth = _auth(app)
    try:
        await auth.logout()
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await app.session.drop_feed()
    return {"auth": auth.state()}
