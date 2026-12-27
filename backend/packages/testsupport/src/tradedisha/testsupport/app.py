"""The running app behind the `client` fixture: its state, its tick bus, its sockets, and
waits on it.

The synthetic feed runs on the app's own event loop in another thread, so a test waits for
a condition (`wait_until`) rather than sleeping for a guess, and calls into the loop through
`client.portal`. Core only: a market's helpers are in its own module (`testsupport.nse`,
`testsupport.bullion`, `testsupport.macro`), so an app without that market still collects.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from functools import partial
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from tradedisha.core.api.ws import WsHub
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.market.session import Session


def fastapi_app(client: TestClient) -> FastAPI:
    """The app behind a test client, as the FastAPI app it is."""
    app = client.app
    assert isinstance(app, FastAPI)
    return app


def app_state(client: TestClient) -> AppState:
    """The app's long-lived state (`app.state.td`), typed."""
    state: AppState = fastapi_app(client).state.td
    return state


def stand_in(obj: object, name: str, value: object) -> None:
    """Put `value` in place of `obj`'s `name` for as long as `obj` lives. For a session or a
    part made for one test: nothing else reads it, so nothing is put back (a test that shares
    the object uses `monkeypatch`)."""
    assert hasattr(obj, name), f"{type(obj).__name__} has no {name}"
    setattr(obj, name, value)


def connected(session: Session) -> None:
    """The session's feed reads as connected, which the liveness checks ask before they look
    at the ticks; a test's session has no broker behind it."""
    health = FeedHealth("connected", None, 0, 0, "upstox")
    stand_in(session, "health", lambda: health)


def feed_session(client: TestClient) -> Session:
    """The running feed session. It is replaced on a new day: read it again after a login."""
    return app_state(client).session


def accept_disclaimer(client: TestClient) -> None:
    """Accept the day's disclaimer, as the page does: until then the app refuses every change
    (spec §10.5). The `client` fixtures have done it; a test that starts its own app calls this."""
    r = client.post("/api/disclaimer/accept", json={"accepted": True})
    assert r.status_code == 200, r.text


def ws_hub(client: TestClient) -> WsHub:
    """The hub behind `/ws`."""
    hub: WsHub = fastapi_app(client).state.ws_hub
    return hub


def on_loop[T](client: TestClient, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:  # noqa: ANN401
    """Call `fn` on the app's loop, where the app itself uses its one database connection. A write
    from the test's own thread could land inside the feed's transaction, and either would fail."""
    assert client.portal is not None
    return client.portal.call(partial(fn, *args, **kwargs))


def publish(client: TestClient, tick: Tick, t_in: int | None = None) -> None:
    """Put one tick on the bus, on the app's loop, as the feed would."""
    stamped = StampedTick(tick, epoch_ms_now() if t_in is None else t_in)
    on_loop(client, feed_session(client).tick_bus.publish, stamped)


def read_hello(ws: WebSocketTestSession) -> dict[str, Any]:
    """The `hello` a page is sent first on `/ws`, whole (its `payload` is the live state)."""
    frame: dict[str, Any] = json.loads(ws.receive_text())
    assert frame["type"] == "hello"
    return frame


def next_frame(
    ws: WebSocketTestSession,
    kind: str,
    where: Callable[[Any], bool] = lambda payload: True,
) -> dict[str, Any]:
    """The next `kind` frame whose payload passes `where`, skipping what the feed sends in
    between; fails after 2,000 frames."""
    for _ in range(2000):
        frame: dict[str, Any] = json.loads(ws.receive_text())
        if frame["type"] == kind and where(frame.get("payload")):
            return frame
    raise AssertionError(f"no such {kind} frame")


def frame_after(client: TestClient, tick: Tick, kind: str) -> dict[str, Any]:
    """The first `kind` frame a page is sent once `tick` has arrived."""
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        publish(client, tick)
        return next_frame(ws, kind)


def raw_ticks(ws: WebSocketTestSession, want: int = 20) -> list[dict[str, Any]]:
    """Rows of the `raw_ticks` frames on `/ws/raw` until at least `want` have come."""
    rows: list[dict[str, Any]] = []
    for _ in range(200):
        frame = json.loads(ws.receive_text())
        if frame["type"] == "raw_ticks":
            rows += frame["payload"]["ticks"]
        if len(rows) >= want:
            return rows
    raise AssertionError(f"only {len(rows)} ticks")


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
