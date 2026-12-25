"""Routes run on the event loop that owns the engines, never in FastAPI's threadpool.

A plain `def` route runs in a worker thread while the loop goes on handling ticks, so a
check-then-act in an engine (is the signal still active? then open a trade) can be passed
twice, and a dict or deque the loop is changing can be read mid-change.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil

from fastapi import APIRouter
from fastapi.routing import APIRoute

from tradedisha.testsupport.apps import PACKAGES

# Routes that touch nothing the loop changes and may block, so they stay in the threadpool.
# (`/data/usage` counts millions of ticks on a read-only connection of its own, in a worker
# thread, from a route on the loop: core:api/data.py.)
THREADED = {
    "login",  # builds a redirect URL
}


# Every package that serves routes (the app wraps included routers, so walk the modules).
API_PACKAGES = sorted(p.parent.name for p in PACKAGES.glob("*/src/tradedisha/*/api"))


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
    assert {"core", "nse", "shares", "bullion", "trade"} <= set(API_PACKAGES)
    assert len(routes) > 30  # the walk found the routers
    sync = sorted(
        r.endpoint.__name__ for r in routes if not inspect.iscoroutinefunction(r.endpoint)
    )
    assert sync == sorted(THREADED)
