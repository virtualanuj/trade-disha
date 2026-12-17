"""The running app behind the `client` fixture: its state, its tick bus, and waits on it.

The synthetic feed runs on the app's own event loop in another thread, so a test waits for
a condition (`wait_until`) rather than sleeping for a guess, and calls into the loop through
`client.portal`. Core only: a market's helpers are in its own module (`testsupport.nse`,
`testsupport.bullion`, `testsupport.macro`), so an app without that market still collects.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from fastapi.testclient import TestClient

from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session


def app_state(client: TestClient) -> AppState:
    """The app's long-lived state (`app.state.td`), typed."""
    state: AppState = client.app.state.td  # type: ignore[attr-defined]
    return state


def feed_session(client: TestClient) -> Session:
    """The running feed session. It is replaced on a new day: read it again after a login."""
    return app_state(client).session


def publish(client: TestClient, tick: Tick, t_in: int | None = None) -> None:
    """Put one tick on the bus, on the app's loop, as the feed would."""
    assert client.portal is not None
    stamped = StampedTick(tick, epoch_ms_now() if t_in is None else t_in)
    client.portal.call(feed_session(client).tick_bus.publish, stamped)


def wait_until(check: Callable[[], bool], timeout: float = 3.0, what: str = "condition") -> None:
    """Poll `check` until it holds; fail after `timeout` seconds."""
    end = time.monotonic() + timeout
    while not check():
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.01)


async def eventually(check: Callable[[], bool], what: str = "condition") -> None:
    """`wait_until` for a test running on the loop itself (3 s at most)."""
    end = time.monotonic() + 3.0
    while not check():
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}")
        await asyncio.sleep(0.01)
