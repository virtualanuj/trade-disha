"""The past expiries' closing chains (spec §18.5). Reading one never asks the broker; the page asks
for the `fetch` of one the app did not record to the end."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import ChainOut
from tradedisha.core.app_state import AppState
from tradedisha.nse.api.chain import chain_out
from tradedisha.nse.market.part import NseMarket
from tradedisha.nse.market.past_chain import PastChainError, PastChainFetchError

router = APIRouter()


class PastExpiryOut(BaseModel):
    expiry: date
    chart: bool  # its week's chart is stored, so it can be opened (spec §18.4)


class PastChainOut(BaseModel):
    chain: ChainOut | None  # None: its close is not stored
    blocked: str | None  # with no chain, why it cannot be fetched now; None: it can


def _nse(state: AppState, index: str) -> tuple[NseMarket, str]:
    nse = NseMarket.of(state.session)
    name = index.upper()
    if nse is None or name not in nse.settings.indices:
        raise HTTPException(status_code=404, detail=f"unknown index {index}")
    return nse, name


def _past(state: AppState, index: str, expiry: date) -> tuple[NseMarket, str]:
    nse, name = _nse(state, index)
    if expiry not in nse.past_chains.expiries(name):
        raise HTTPException(status_code=404, detail="No such expiry")
    return nse, name


def _out(nse: NseMarket, index: str, expiry: date) -> PastChainOut:
    chain = nse.past_chains.read(index, expiry)
    if chain is None:
        return PastChainOut(chain=None, blocked=nse.past_chains.blocked())
    return PastChainOut(chain=chain_out(chain), blocked=None)


@router.get("/past-chains/{index}", response_model=list[PastExpiryOut])
async def past_expiries(index: str, state: State) -> list[PastExpiryOut]:
    """The expiries before the current one, the newest first."""
    nse, name = _nse(state, index)
    charts = set(nse.option_charts.expiries(name))
    return [PastExpiryOut(expiry=e, chart=e in charts) for e in nse.past_chains.expiries(name)]


@router.get("/past-chains/{index}/{expiry}", response_model=PastChainOut)
async def past_chain(index: str, expiry: date, state: State) -> PastChainOut:
    """A past expiry's closing chain as stored; it never asks the broker."""
    nse, name = _past(state, index, expiry)
    return _out(nse, name, expiry)


@router.post("/past-chains/{index}/{expiry}/fetch", response_model=PastChainOut)
async def fetch_past_chain(index: str, expiry: date, state: State) -> PastChainOut:
    """Fetch and store a closing chain that is not stored, then answer as the GET does."""
    nse, name = _past(state, index, expiry)
    try:
        await nse.past_chains.fetch(name, expiry)
    except PastChainFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except PastChainError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _out(nse, name, expiry)
