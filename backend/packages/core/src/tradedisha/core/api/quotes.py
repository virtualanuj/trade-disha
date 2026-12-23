"""The rates strip's market-wide quotes: each loaded market's, in the app's
order (SENSEX from NSE, then XAUUSD and XAGUSD from bullion)."""

from __future__ import annotations

from fastapi import APIRouter

from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import QuoteOut
from tradedisha.core.app_state import AppState

router = APIRouter()


def all_quotes(state: AppState) -> list[QuoteOut]:
    return [q for m in state.session.modules for q in m.quotes(state)]


@router.get("/quotes", response_model=list[QuoteOut])
async def quotes(state: State) -> list[QuoteOut]:
    return all_quotes(state)
