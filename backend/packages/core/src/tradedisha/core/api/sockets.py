"""A socket of one page's own (spec §10.4): open while the page shows something the main
socket does not carry, such as the next expiry's chain or one share. The socket being open
is the watch; its closing, for whatever reason, ends it."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Coroutine
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

SESSION_REPLACED = 1012  # "service restart": the page reconnects
TRY_LATER = 1013  # the session is still starting: the page reconnects


async def _read_until_closed(ws: WebSocket) -> None:
    """The page sends nothing; reading is how its going away is noticed."""
    while True:
        await ws.receive_text()


async def serve_while_open(ws: WebSocket, send: Coroutine[Any, Any, None]) -> None:
    """Run `send` until it ends or the page goes, whichever is first."""
    tasks = [asyncio.create_task(send), asyncio.create_task(_read_until_closed(ws))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, Exception):
                await t
