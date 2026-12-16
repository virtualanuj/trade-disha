"""The app packages' declaration test (enhancement 77): what an app's `tradedisha.apps`
entry point declares must be what its package depends on."""

from __future__ import annotations

from importlib.metadata import entry_points, requires

from packaging.requirements import Requirement

from tradedisha.core.apps import APP_GROUP, AppDeclaration

PREFIX = "tradedisha-"


def declaration(name: str) -> AppDeclaration:
    (ep,) = entry_points(group=APP_GROUP, name=name)
    app = ep.load()
    assert isinstance(app, AppDeclaration)
    return app


def depends_on(name: str) -> set[str]:
    """The suite packages the app package depends on, by short name (`nse`, `upstox`)."""
    names = {Requirement(r).name for r in requires(f"tradedisha-app-{name}") or []}
    return {n.removeprefix(PREFIX) for n in names if n.startswith(PREFIX)}


def check_declaration(name: str) -> None:
    app = declaration(name)
    assert app.name == name
    assert {*app.markets, *app.connectors} == depends_on(name) - {"core"}
    assert "core" in depends_on(name)
    assert set(app.bindings.values()) <= set(app.connectors)  # a role is bound to one of its own
    assert "exchange_feed" in app.bindings  # every market needs the exchange feed
