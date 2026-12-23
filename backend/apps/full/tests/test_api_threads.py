"""Routes run on the event loop that owns the engines, never in FastAPI's threadpool.

A plain `def` route runs in a worker thread while the loop goes on handling ticks, so a
check-then-act in an engine (is the signal still active? then open a trade) can be passed
twice, and a dict or deque the loop is changing can be read mid-change.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import threading

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from tradedisha.core.store.users import OWNER_ID
from tradedisha.testsupport.app import feed_session, wait_until
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse_of
from tradedisha.testsupport.trade import manager_of
from tradedisha.trade.desk import TradeDesk

# Routes that touch nothing the loop changes and may block, so they stay in the threadpool.
# (`/data/usage` counts millions of ticks on a read-only connection of its own, in a worker
# thread, from a route on the loop: core:api/data.py.)
THREADED = {
    "login",  # builds a redirect URL
}


# Every package that serves routes (the app wraps included routers, so walk the modules).
API_PACKAGES = ("core", "upstox", "ctrader", "nse", "bullion")


def _routes() -> list[APIRoute]:
    """Every route of every router in each package's `api` folder."""
    out: list[APIRoute] = []
    for pkg in API_PACKAGES:
        api = importlib.import_module(f"tradedisha.{pkg}.api")
        for mod in pkgutil.iter_modules(api.__path__):
            module = importlib.import_module(f"tradedisha.{pkg}.api.{mod.name}")
            router = getattr(module, "router", None)
            if isinstance(router, APIRouter):
                out += [r for r in router.routes if isinstance(r, APIRoute)]
    return out


def test_every_route_but_the_listed_ones_runs_on_the_loop() -> None:
    routes = _routes()
    assert len(routes) > 30  # the walk found the routers
    sync = sorted(
        r.endpoint.__name__ for r in routes if not inspect.iscoroutinefunction(r.endpoint)
    )
    assert sync == sorted(THREADED)


def test_two_clicks_on_one_signal_open_one_trade(client: TestClient) -> None:
    hold_option_prices(client)
    sid = fire_index_signal(client)
    s = feed_session(client)
    start = threading.Barrier(2)
    codes: list[int] = []

    def click() -> None:
        start.wait()
        codes.append(client.post("/api/paper-trades", json={"signal_id": sid}).status_code)

    threads = [threading.Thread(target=click) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(codes) == [201, 409]
    paper = manager_of(nse_of(s).book)
    assert len(paper.open_trades) == 1
    assert TradeDesk.of(s).bank(OWNER_ID).summary().open_trades == 1


def test_a_failing_housekeeping_step_does_not_stop_the_others(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before, one exception (a deque changed mid-read) ended the loop for good: no more
    lapses, square-off or gap tracking."""
    s = feed_session(client)
    assert nse_of(s).book is not None
    ticks: list[int] = []

    def broken() -> None:
        raise RuntimeError("deque mutated during iteration")

    monkeypatch.setattr(s.tick_store, "flush", broken)
    monkeypatch.setattr(nse_of(s).book, "tick", ticks.append)
    # the loop runs every 0.5 s: a second pass came after the failing flush
    wait_until(lambda: len(ticks) >= 2, what="two housekeeping passes")
