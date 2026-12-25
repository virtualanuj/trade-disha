"""The day's disclaimer: what the page shows, and accepting it (spec §10.5)."""

from __future__ import annotations

import logging

from fastapi import APIRouter

from tradedisha.core import disclaimer
from tradedisha.core.api.deps import SignedInUser, State
from tradedisha.core.api.schemas import DisclaimerIn, DisclaimerOut, DisclaimerPointOut
from tradedisha.core.app_state import AppState
from tradedisha.core.store.users import User

log = logging.getLogger(__name__)
router = APIRouter()


def disclaimer_out(state: AppState, user: User | None) -> DisclaimerOut:
    """The day's disclaimer as this user finds it; None where nobody signs in."""
    return DisclaimerOut(
        day=state.disclaimer.today().isoformat(),
        title=disclaimer.TITLE,
        intro=disclaimer.INTRO,
        points=[DisclaimerPointOut(title=t, text=x) for t, x in disclaimer.POINTS],
        accepted=state.disclaimer.accepted(user.id if user else None),
    )


@router.post("/disclaimer/accept", response_model=DisclaimerOut)
async def accept(_: DisclaimerIn, state: State, user: SignedInUser) -> DisclaimerOut:
    """Record that today's disclaimer is accepted; the user's open pages hear of it
    within a second."""
    state.disclaimer.accept("web", user.id if user else None)
    log.info("the day's disclaimer was accepted%s", f" by {user.name}" if user else "")
    return disclaimer_out(state, user)
