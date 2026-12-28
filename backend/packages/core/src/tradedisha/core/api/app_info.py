"""The App pane (spec §2.6): which app runs and at what build, what its deployment says of its
updates, and the two requests the page may leave for it: an upgrade and a rollback. The app
replaces nothing itself."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from tradedisha.core import __version__
from tradedisha.core.api.deps import SignedInUser, State
from tradedisha.core.api.schemas import (
    AppInfoOut,
    RollbackIn,
    UpdateRequestOut,
    UpdatesOut,
    UpgradeIn,
)
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.events import UpdatesChanged
from tradedisha.core.modules import select_app
from tradedisha.core.updates import Kind, Request, ask, pending, read_updates, refusal

router = APIRouter()


def app_info(state: AppState) -> AppInfoOut:
    cfg = state.settings
    app = select_app(cfg.app)
    updates = read_updates(cfg.updates_file)
    waiting = pending(cfg.requests_dir)
    now = epoch_ms_now()
    return AppInfoOut(
        app=app.name,
        markets=list(app.markets),
        features=list(app.features),
        connectors=list(app.connectors),
        version=__version__,
        build=cfg.build,
        open_markets=[
            name
            for name, clock in state.market_clocks.items()
            if clock.status() in ("live", "pre_open")
        ],
        updates=UpdatesOut.model_validate(updates.model_dump()) if updates else None,
        pending=UpdateRequestOut(kind=waiting.kind, at_ms=waiting.at_ms) if waiting else None,
        upgrade_refusal=refusal(updates, waiting, now, "upgrade"),
        rollback_refusal=refusal(updates, waiting, now, "rollback"),
    )


@router.get("/app", response_model=AppInfoOut)
async def get_app(state: State) -> AppInfoOut:
    return app_info(state)


async def _leave(state: AppState, kind: Kind, request: Request, expected: str | None) -> AppInfoOut:
    """Leave a request for the deployment, if one may be left now and it names what the pane
    showed (the update may have moved on since)."""
    cfg = state.settings
    updates = read_updates(cfg.updates_file)
    why = refusal(updates, pending(cfg.requests_dir), request.at_ms, kind)
    if why is not None:
        raise HTTPException(409, why)
    asked = request.commit if kind == "upgrade" else request.release
    if asked != expected:
        raise HTTPException(409, "what there is to install has changed: look again")
    ask(cfg.requests_dir, request)
    await state.events.publish(UpdatesChanged())
    return app_info(state)


@router.post("/app/upgrade", response_model=AppInfoOut, status_code=202)
async def upgrade(body: UpgradeIn, state: State, user: SignedInUser) -> AppInfoOut:
    """Ask for the upgrade to the commit the pane showed. The restart follows, by the
    deployment's hand: a page of the earlier build then reloads itself (spec §2.5)."""
    updates = read_updates(state.settings.updates_file)
    request = Request(
        kind="upgrade", at_ms=epoch_ms_now(), commit=body.commit, by=user.name if user else None
    )
    return await _leave(state, "upgrade", request, updates.target if updates else None)


@router.post("/app/rollback", response_model=AppInfoOut, status_code=202)
async def rollback(body: RollbackIn, state: State, user: SignedInUser) -> AppInfoOut:
    """Ask to go back to the release that ran before."""
    updates = read_updates(state.settings.updates_file)
    to = updates.rollback.release if updates and updates.rollback else None
    request = Request(
        kind="rollback", at_ms=epoch_ms_now(), release=body.release, by=user.name if user else None
    )
    return await _leave(state, "rollback", request, to)
