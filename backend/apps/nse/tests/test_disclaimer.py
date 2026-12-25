"""Until the day's disclaimer is accepted the server changes nothing (spec §10.5)."""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tradedisha.core import disclaimer as module
from tradedisha.core.api.deps import READS
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import (
    accept_disclaimer,
    app_state,
    next_frame,
    on_loop,
    read_hello,
)

DAY_MS = 86_400_000
ALWAYS_OPEN = {"/api/disclaimer/accept", "/api/metrics/client", "/api/session"}


@pytest.fixture
def fresh(settings: CoreSettings) -> Iterator[TestClient]:
    """The app as a new day finds it: nothing accepted."""
    with TestClient(create_app(settings)) as c:
        yield c


def _changes(client: TestClient) -> list[tuple[str, str]]:
    """Every (method, path) under /api that is no read, its parameters filled in."""
    paths: dict[str, dict[str, object]] = client.get("/openapi.json").json()["paths"]
    return [
        (method.upper(), re.sub(r"{[^}]+}", "1", path))
        for path, methods in paths.items()
        for method in methods
        if path.startswith("/api") and method.upper() not in READS
    ]


def test_every_change_is_refused_until_it_is_accepted(fresh: TestClient) -> None:
    changes = [c for c in _changes(fresh) if c[1] not in ALWAYS_OPEN]
    assert ("POST", "/api/paper-trades") in changes
    assert ("PUT", "/api/parameters") in changes
    assert ("POST", "/api/data/prune-ticks") in changes
    for method, path in changes:
        r = fresh.request(method, path, json={})
        assert (r.status_code, r.json()["detail"]) == (403, module.REFUSAL), (method, path)


def test_reading_and_the_pages_timings_need_no_acceptance(fresh: TestClient) -> None:
    assert fresh.get("/api/health").status_code == 200
    assert fresh.get("/api/parameters").status_code == 200
    body: dict[str, list[float]] = {"out_to_recv_ms": [], "recv_to_paint_ms": []}
    assert fresh.post("/api/metrics/client", json=body).status_code == 204


def test_accepting_opens_the_day_and_tells_every_page(fresh: TestClient) -> None:
    with fresh.websocket_connect("/ws") as ws:
        shown = read_hello(ws)["payload"]["disclaimer"]
        assert shown["accepted"] is False
        assert shown["intro"] == module.INTRO
        assert [(p["title"], p["text"]) for p in shown["points"]] == list(module.POINTS)

        for not_agreed in ({}, {"accepted": False}):
            r = fresh.post("/api/disclaimer/accept", json=not_agreed)
            assert r.status_code == 422
        got = fresh.post("/api/disclaimer/accept", json={"accepted": True})
        assert got.json() == {**shown, "accepted": True}
        assert next_frame(ws, "disclaimer")["payload"] == got.json()

    # past the gate: refused for its own reasons now
    assert fresh.post("/api/paper-trades", json={}).status_code == 422
    with fresh.websocket_connect("/ws") as ws:
        assert read_hello(ws)["payload"]["disclaimer"]["accepted"] is True


def test_the_next_day_covers_a_page_left_open(
    fresh: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    accept_disclaimer(fresh)
    with fresh.websocket_connect("/ws") as ws:
        today = read_hello(ws)["payload"]["disclaimer"]["day"]
        monkeypatch.setattr(module, "epoch_ms_now", lambda: epoch_ms_now() + DAY_MS)
        frame = next_frame(ws, "disclaimer", lambda p: not p["accepted"])
        assert frame["payload"]["day"] > today
    assert fresh.post("/api/paper-trades", json={}).status_code == 403


def test_the_command_uncovers_an_open_page(fresh: TestClient) -> None:
    """The command writes the row itself: the app finds it, with no call to its API."""
    with fresh.websocket_connect("/ws") as ws:
        read_hello(ws)
        on_loop(fresh, app_state(fresh).disclaimer.accept, "cli")
        assert next_frame(ws, "disclaimer")["payload"]["accepted"] is True
