"""The day's disclaimer: what the page shows, and accepting it (spec §10.5)."""

from __future__ import annotations

import logging

from fastapi import APIRouter

from tradedisha.core import disclaimer
from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import DisclaimerIn, DisclaimerOut, DisclaimerPointOut
from tradedisha.core.app_state import AppState

log = logging.getLogger(__name__)
router = APIRouter()


def disclaimer_out(state: AppState) -> DisclaimerOut:
    return DisclaimerOut(
        day=state.disclaimer.today().isoformat(),
        title=disclaimer.TITLE,
        intro=disclaimer.INTRO,
        points=[DisclaimerPointOut(title=t, text=x) for t, x in disclaimer.POINTS],
        accepted=state.disclaimer.accepted(),
    )


@router.post("/disclaimer/accept", response_model=DisclaimerOut)
async def accept(_: DisclaimerIn, state: State) -> DisclaimerOut:
    """Record that today's disclaimer is accepted; the open pages hear of it within a second."""
    state.disclaimer.accept("web")
    log.info("the day's disclaimer was accepted")
    return disclaimer_out(state)
