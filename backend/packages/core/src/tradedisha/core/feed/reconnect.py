"""What every stream does between two connections (spec §6.4): wait, a little longer each time,
and close the socket it is leaving. A connector's stream keeps its own loop, as each has its own
handshake; the wait and the close are the same for all of them."""

from __future__ import annotations

import logging
from typing import Protocol

from tradedisha.core.logs import why

log = logging.getLogger(__name__)

BACKOFF_START_S = 1.0
BACKOFF_CAP_S = 60.0


class Backoff:
    """The wait before the next attempt to connect: it doubles from `start` up to `cap`, and
    starts again once prices flow (`reset`). A frame without a price is no reason to reset: a
    server that greets every socket and then drops it would be asked again every second."""

    def __init__(self, *, start: float = BACKOFF_START_S, cap: float = BACKOFF_CAP_S) -> None:
        if start <= 0 or cap < start:
            raise ValueError(f"backoff from {start} s to {cap} s can never grow")
        self._start = start
        self._cap = cap
        self._wait = start

    def next(self) -> float:
        """The seconds to wait now; the wait after it is twice as long, up to the cap."""
        wait = self._wait
        self._wait = min(wait * 2, self._cap)
        return wait

    def reset(self) -> None:
        self._wait = self._start


class Closes(Protocol):
    async def close(self) -> None: ...


async def close_quietly(ws: Closes, whose: str) -> None:
    """Close a socket that may be gone already: a close that fails changes nothing for the
    stream, which is leaving it either way, so it is only noted. `whose` names it in the log."""
    try:
        await ws.close()
    except Exception as exc:
        log.debug("closing %s socket: %s", whose, why(exc))
