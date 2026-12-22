"""Admin -> Upstox (enhancement 85, spec §14.4): the daily login or the Analytics Token. The
token goes in and never comes out: the page sees it masked."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import AdminOnly, State
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.connections import EXCHANGE_FEED, LoginNeededError
from tradedisha.core.logs import masked
from tradedisha.upstox.auth import AuthError, LoginMethod
from tradedisha.upstox.connection import TOKEN_REFUSED, UpstoxConnection

log = logging.getLogger(__name__)
router = APIRouter(dependencies=[AdminOnly])  # spec §14.5


class UpstoxLoginOut(BaseModel):
    """What the Upstox drawer shows. `state` is the login's in force: not_required (a
    synthetic or replay feed, `live` false), missing, valid or expired."""

    method: LoginMethod
    state: str
    live: bool  # the app runs on the live feed, so the choice is in use
    token: str | None  # the saved Analytics Token, masked: ••••ab12
    saved_at: int | None
    expires_at: int | None  # a year after the save
    refused: bool  # Upstox refused the saved token


class UpstoxLoginIn(BaseModel):
    """A save: a field left out, or a blank token, keeps what is there."""

    method: LoginMethod | None = None
    token: str | None = None


class UpstoxTestIn(BaseModel):
    token: str | None = None  # blank: the saved one


class UpstoxCheckOut(BaseModel):
    ok: bool
    detail: str


class UpstoxTestOut(BaseModel):
    """Whether Upstox takes the token, for prices and for the live stream apart."""

    prices: UpstoxCheckOut
    stream: UpstoxCheckOut


def _upstox(app: AppState) -> UpstoxConnection:
    conn = app.connections.get(UpstoxConnection.name)
    if not isinstance(conn, UpstoxConnection):
        raise HTTPException(status_code=404, detail="This app has no Upstox connection.")
    return conn


def _status(conn: UpstoxConnection) -> UpstoxLoginOut:
    saved = conn.auth.saved_token()
    return UpstoxLoginOut(
        method=conn.auth.method,
        state=conn.auth.state(),
        live=conn.auth.required,
        token=None if saved is None else masked(saved.value),
        saved_at=None if saved is None else saved.saved_at,
        expires_at=None if saved is None else saved.expires_at,
        refused=saved is not None and saved.refused,
    )


async def _follow(app: AppState, conn: UpstoxConnection, before: str | None) -> None:
    """Put the feed on the login in force when it is not the one it was: the day's session
    is started if none runs, else its stream opens again (or waits for a login). 502 when
    the feed does not start; what was saved is kept."""
    token = conn.auth.token
    if not conn.auth.required or token == before:
        return
    session = app.session
    session.feed_log.write(
        epoch_ms_now(), "login_change", f"method={conn.auth.method}", source=conn.name
    )
    running = session.started
    if token is not None:
        try:
            await app.start_session()
        except Exception as exc:
            log.exception("the login changed but the feed did not start")
            why = str(exc)
            if isinstance(exc, LoginNeededError) and conn.auth.method == "analytics":
                await conn.auth.mark_expired()  # nothing else runs yet to have marked it
                why = TOKEN_REFUSED
            raise HTTPException(
                status_code=502, detail=f"Saved, but the feed did not start: {why}"
            ) from exc
    if running and app.session is session:
        await session.restart_role(EXCHANGE_FEED)


@router.get("/upstox", response_model=UpstoxLoginOut)
async def get_upstox(app: State) -> UpstoxLoginOut:
    return _status(_upstox(app))


@router.put("/upstox/login", response_model=UpstoxLoginOut)
async def save_upstox(app: State, body: UpstoxLoginIn) -> UpstoxLoginOut:
    """Choose the login, save a token, or both, and move the feed to it with no restart. 400
    when the token is chosen and none is saved."""
    conn = _upstox(app)
    async with conn.switching:
        before = conn.auth.token
        try:
            await conn.auth.save(method=body.method, token=body.token)
        except AuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await _follow(app, conn, before)
    return _status(conn)


@router.post("/upstox/test", response_model=UpstoxTestOut)
async def try_upstox(app: State, body: UpstoxTestIn) -> UpstoxTestOut:
    """Try the token given, or the saved one, and save nothing. A saved token Upstox had
    refused that now passes is used again."""
    conn = _upstox(app)
    saved = conn.auth.saved_token()
    token = (body.token or "").strip() or (saved.value if saved is not None else "")
    if not token:
        raise HTTPException(status_code=400, detail="There is no Analytics Token to test.")
    prices, stream = await conn.try_token(token)
    if prices.ok and stream.ok and saved is not None and saved.refused and token == saved.value:
        async with conn.switching:
            before = conn.auth.token
            await conn.auth.accept()
            await _follow(app, conn, before)
    return UpstoxTestOut(
        prices=UpstoxCheckOut(ok=prices.ok, detail=prices.detail),
        stream=UpstoxCheckOut(ok=stream.ok, detail=stream.detail),
    )


@router.delete("/upstox/token", response_model=UpstoxLoginOut)
async def forget_upstox(app: State) -> UpstoxLoginOut:
    """Forget the Analytics Token here; the feed stops if it was the login in force."""
    conn = _upstox(app)
    async with conn.switching:
        before = conn.auth.token
        await conn.auth.forget_token()
        await _follow(app, conn, before)
    return _status(conn)
