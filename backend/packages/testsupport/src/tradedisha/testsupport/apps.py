"""The app packages in tests (core only): what an app's `tradedisha.apps` entry point
declares must be what its package depends on, an app's own settings for a test, and the
lean apps' smoke test (decision 14)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from importlib.metadata import entry_points, requires
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter
from fastapi.routing import APIRoute, APIWebSocketRoute
from packaging.requirements import Requirement
from starlette.routing import BaseRoute

from tradedisha.core.apps import APP_GROUP, AppDeclaration, app_names
from tradedisha.core.appsettings import settings_class
from tradedisha.core.config import REPO_ROOT, CoreSettings
from tradedisha.core.modules import app_modules, parameter_service, select_app
from tradedisha.core.parameters import ParameterService
from tradedisha.testsupport.app import fastapi_app, next_frame, read_hello

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

_PREFIX = "tradedisha-"
PACKAGES = REPO_ROOT / "backend" / "packages"


def declaration(name: str) -> AppDeclaration:
    (ep,) = entry_points(group=APP_GROUP, name=name)
    app = ep.load()
    assert isinstance(app, AppDeclaration)
    return app


def depends_on(name: str) -> set[str]:
    """The suite packages the app's package, or each of a list's (`nse,bullion`), depends on,
    by short name (`nse`, `upstox`)."""
    needs = [r for app in app_names(name) for r in requires(f"tradedisha-app-{app}") or []]
    names = {Requirement(r).name for r in needs}
    return {n.removeprefix(_PREFIX) for n in names if n.startswith(_PREFIX)}


def check_declaration(name: str) -> None:
    app = declaration(name)
    assert app.name == name
    assert {*app.modules, *app.connectors} == depends_on(name) - {"core"}
    assert "core" in depends_on(name)
    assert set(app.bindings.values()) <= set(app.connectors)  # a role is bound to one of its own
    assert "exchange_feed" in app.bindings  # every market needs the exchange feed


def app_of_test(path: Path) -> str:
    """The app whose tests are in the folder `path` is in (`apps/<app>/tests`, spec §32.2)."""
    parts = path.parts
    folders = [i for i, part in enumerate(parts) if part == "apps" and parts[i + 2] == "tests"]
    assert folders, f"{path} is not in an app's tests: only those start an app"
    return parts[folders[-1] + 1]


def settings_defaults(tmp_path: Path) -> dict[str, Any]:
    """The settings every app test starts from: the synthetic feed, a database and logs in
    `tmp_path`, and none of the developer's `.env` (a key the app does not read is ignored)."""
    return {
        "_env_file": None,  # the developer's own .env must not change what the tests see
        "db_path": tmp_path / "test.sqlite",
        "data_dir": tmp_path / "data",  # downloads; never the repo's
        "updates_file": tmp_path / "updates.json",  # nor a deployment's word of updates
        "requests_dir": tmp_path / "requests",
        "log_dir": tmp_path / "logs",  # the Logs drawer reads here; never the repo's
        "backup_dir": tmp_path / "backups",
        "backup_keep_days": 0,  # no backups, but for the tests of them
        "move_market_data": False,  # nor days moved to day files
        "feed_provider": "synthetic",
        "synthetic_ticks_per_second": 200,
        "synthetic_seed": 7,
        "synthetic_mcx": False,  # NIFTY alone; the MCX tests turn it on
        "synthetic_shares": 0,  # and the shares tests theirs
        "ws_tick_hz": 50,
    }


def app_settings(app: str, tmp_path: Path, **overrides: Any) -> CoreSettings:  # noqa: ANN401
    """`app`'s own settings class (`core:appsettings.settings_class`) with the test defaults."""
    values = settings_defaults(tmp_path) | {"app": app} | overrides
    return settings_class(app)(**values)


def app_parameters(
    conn: sqlite3.Connection,
    settings: CoreSettings,
    app: str = "full",
    *,
    seeds: Mapping[str, Path] | None = None,
) -> ParameterService:
    """An app's parameter service on `conn`, seeded from the home folder's files (not
    loaded yet)."""
    return parameter_service(conn, settings, app_modules(select_app(app)), seeds=seeds)


def left_out(name: str) -> set[str]:
    """The workspace's markets, features and connectors the app leaves out (`testsupport` is for
    development only, so it is not one of them)."""
    every = {p.name for p in PACKAGES.iterdir() if (p / "pyproject.toml").is_file()}
    return every - depends_on(name) - {"testsupport"}


def installed(package: str) -> bool:
    """Whether `tradedisha.<package>` can be imported here."""
    return find_spec(f"tradedisha.{package}") is not None


def other_apps(name: str) -> set[str]:
    """The app packages installed here beside the app's own, or a list's."""
    return {ep.name for ep in entry_points(group=APP_GROUP)} - set(app_names(name))


def _endpoints(
    routes: Iterable[BaseRoute], prefix: str = ""
) -> Iterator[tuple[str, APIRoute | APIWebSocketRoute]]:
    """The routes with a function of the suite's, each with its whole path: FastAPI keeps each
    included router as one entry of the app's list, its own routes inside it."""
    for r in routes:
        if isinstance(r, APIRoute | APIWebSocketRoute):
            yield prefix + r.path, r
        elif isinstance(inner := getattr(r, "original_router", None), APIRouter):
            included = getattr(r, "include_context", None)  # FastAPI's own, of an included router
            yield from _endpoints(inner.routes, prefix + (included.prefix if included else ""))


def route_paths(client: TestClient) -> tuple[set[tuple[str, str]], set[str]]:
    """Each (method, path) the app answers, and each socket's path, its parameters as `1`."""
    calls, sockets = set(), set()
    for path, r in _endpoints(fastapi_app(client).routes):
        whole = re.sub(r"{[^}]+}", "1", path)
        if isinstance(r, APIRoute):
            calls |= {(method, whole) for method in r.methods or ()}
        else:
            sockets.add(whole)
    return calls, sockets


def route_packages(client: TestClient) -> set[str]:
    """The packages whose code serves the app's routes (`core`, `nse`, ...)."""
    routes = _endpoints(fastapi_app(client).routes)
    modules = [r.endpoint.__module__.split(".") for _, r in routes]
    out = {parts[1] for parts in modules if parts[0] == "tradedisha"}
    assert "core" in out, "no routes found: does FastAPI list them another way now?"
    return out


def first_frame(client: TestClient, kind: str) -> dict[str, Any]:
    """The first `kind` frame on `/ws` after the `hello`."""
    with client.websocket_connect("/ws") as ws:
        read_hello(ws)
        return next_frame(ws, kind)
