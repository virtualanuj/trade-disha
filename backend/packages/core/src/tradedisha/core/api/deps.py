"""FastAPI dependencies: the shared AppState, who is asking, and the day's disclaimer."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from starlette.requests import HTTPConnection

from tradedisha.core.app_state import AppState
from tradedisha.core.disclaimer import REFUSAL
from tradedisha.core.store.users import User

READS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_state(request: Request) -> AppState:
    return cast(AppState, request.app.state.td)


State = Annotated[AppState, Depends(get_state)]


def user_of(conn: HTTPConnection) -> User | None:
    """Who sent this, as `api/signed_in.py` found; None where nobody signs in (spec §10.6)."""
    return getattr(conn.state, "user", None)


SignedInUser = Annotated[User | None, Depends(user_of)]


async def require_disclaimer(request: Request, state: State, user: SignedInUser) -> None:
    """Refuse a change until its user has accepted the day's disclaimer (spec §10.5).
    `create_app` puts this on every router under `/api`, so a new route is covered without asking
    for it."""
    if request.method in READS:
        return
    if not state.disclaimer.accepted(user.id if user else None):
        raise HTTPException(status_code=403, detail=REFUSAL)
