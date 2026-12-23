"""The next expiry's option chain for the page (spec §18.3), on a socket of its own.

A page opens `/ws/next-chain/{index}` only while its Option chain panel shows the next
expiry. The socket being open is the watch: its first frame is the chain as it stands,
then a `chain` frame whenever the chain moved, at most `ws_chain_hz` a second. Closing it,
for whatever reason, ends the watch, and the last watch's end drops the strikes from the
feed. A new day's session closes it (1012), so the page reconnects to the new one. The
main socket (`api/ws.py`) is untouched. Display only: nothing here is stored or reaches the
engines.
"""

from __future__ import annotations

import asyncio
import contextlib
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.market.session import Session
from tradedisha.nse.api.chain import chain_out
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.market.next_expiry import NOT_STARTED, NextChainUnavailableError
from tradedisha.nse.market.part import NseMarket

router = APIRouter()

SESSION_REPLACED = 1012  # "service restart": the page reconnects
TRY_LATER = 1013  # the session is still starting: the page reconnects


def _frame(chain: ChainState) -> str:
    payload = chain_out(chain).model_dump()
    return json.dumps({"type": "chain", "payload": payload, "t_out": epoch_ms_now()})


def _moved(chain: ChainState) -> tuple[object, ...]:
    """What a new frame is sent for: an option tick, a re-centre or a new baseline."""
    return (chain.updated_ts, chain.atm, chain.oi_baseline)


async def _send_while_open(
    ws: WebSocket, state: AppState, session: Session, chain: ChainState
) -> None:
    """The chain at once, then as it moves; closes when the session is replaced."""
    every = 1.0 / max(state.settings.ws_chain_hz, 0.1)
    await ws.send_text(_frame(chain))
    sent = _moved(chain)
    while True:
        await asyncio.sleep(every)
        if state.session is not session:
            await ws.close(code=SESSION_REPLACED, reason="new session")
            return
        if _moved(chain) != sent:
            sent = _moved(chain)
            await ws.send_text(_frame(chain))


async def _read_until_closed(ws: WebSocket) -> None:
    """The page sends nothing; reading is how its going away is noticed."""
    while True:
        await ws.receive_text()


@router.websocket("/ws/next-chain/{index}")
async def next_chain_endpoint(ws: WebSocket, index: str) -> None:
    """The next expiry's chain, on a socket of its own: followed only while a page shows it
    (spec §18.3)."""
    state: AppState = ws.app.state.td
    session = state.session  # the watch belongs to this session, even after a new day's
    nse = NseMarket.of(session)
    name = index.upper()
    await ws.accept()
    try:
        if nse is None:
            raise NextChainUnavailableError("Unknown index")
        chain = nse.watch_next_chain(name)
    except NextChainUnavailableError as exc:
        # a session still starting (a new day's, or before the login) is worth another try;
        # the other reasons are final
        retry = str(exc) == NOT_STARTED
        frame = {"type": "unavailable", "reason": str(exc), "retry": retry}
        await ws.send_text(json.dumps(frame))
        await ws.close(code=TRY_LATER if retry else 1000)
        return
    tasks = [
        asyncio.create_task(_send_while_open(ws, state, session, chain)),
        asyncio.create_task(_read_until_closed(ws)),
    ]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, Exception):
                await t
        nse.unwatch_next_chain(name)
