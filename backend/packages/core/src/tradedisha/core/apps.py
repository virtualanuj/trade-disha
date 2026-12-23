"""What an app is made of: its markets, its features (parts that are no market: `trade`, the
paper trades), its connectors and the connector bound to each role.

Each app package (`apps/full`, `apps/nse`, `apps/bullion`) holds one `AppDeclaration` and
publishes it as an entry point in the `tradedisha.apps` group. A market package asks for
a role (`exchange_feed`, `spot_metals`); the app says which connector serves it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import entry_points

APP_GROUP = "tradedisha.apps"


@dataclass(frozen=True)
class AppDeclaration:
    """One app: the markets it runs, in order (the first gives its clock and banner), the
    connectors it carries, its role bindings (`role` -> connector) and its features (`trade`)."""

    name: str
    markets: tuple[str, ...]
    connectors: tuple[str, ...]
    bindings: dict[str, str] = field(default_factory=dict)
    features: tuple[str, ...] = ()

    @property
    def modules(self) -> tuple[str, ...]:
        """Every module of the app: its markets in their order, then its features."""
        return (*self.markets, *self.features)


def installed_apps() -> dict[str, AppDeclaration]:
    """Every app declaration installed in this environment, by name."""
    out: dict[str, AppDeclaration] = {}
    for ep in entry_points(group=APP_GROUP):
        app = ep.load()
        if isinstance(app, AppDeclaration):
            out[ep.name] = app
    return out
