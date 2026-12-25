"""FastAPI dependencies: the shared AppState, and the day's disclaimer."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request

from tradedisha.core.app_state import AppState
from tradedisha.core.disclaimer import REFUSAL

READS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_state(request: Request) -> AppState:
    return cast(AppState, request.app.state.td)


State = Annotated[AppState, Depends(get_state)]


async def require_disclaimer(request: Request, state: State) -> None:
    """Refuse a change until the day's disclaimer is accepted (spec §10.5). `create_app` puts
    this on every router under `/api`, so a new route is covered without asking for it."""
    if request.method not in READS and not state.disclaimer.accepted():
        raise HTTPException(status_code=403, detail=REFUSAL)
