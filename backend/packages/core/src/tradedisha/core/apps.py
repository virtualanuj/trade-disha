"""What an app is made of: its markets, its features (parts that are no market: `trade`, the
paper trades), its connectors and the connector bound to each role.

Each app package (`apps/full`, `apps/nse`, `apps/bullion`) holds one `AppDeclaration` and
publishes it as an entry point in the `tradedisha.apps` group. A market package asks for
a role (`exchange_feed`, `spot_metals`); the app says which connector serves it.

`TRADEDISHA_APP` may name several, with commas (`nse,bullion`, spec §2.2): `find_app` joins
their declarations into one app, which runs as one process with one page.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from importlib.metadata import entry_points

APP_GROUP = "tradedisha.apps"


class UnknownAppError(RuntimeError):
    """No such app, or a list of apps that cannot run together."""


@dataclass(frozen=True)
class AppDeclaration:
    """One app: the markets it runs, in order (the first gives its clock and banner), the
    connectors it carries, its role bindings (`role` -> connector) and its features (`trade`).

    `position` is the app's place in a list of apps, whatever the order typed; None for one
    that is not joined to others because it holds them all (`full`)."""

    name: str
    markets: tuple[str, ...]
    connectors: tuple[str, ...]
    bindings: dict[str, str] = field(default_factory=dict)
    features: tuple[str, ...] = ()
    position: int | None = None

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


def app_names(app: str) -> list[str]:
    """The names in a `TRADEDISHA_APP` value, as typed: one, or several with commas."""
    return [n for part in app.split(",") if (n := part.strip())]


def app_file_name(app: str) -> str:
    """The app's name in a file or folder name, where a list's commas are dashes:
    `.env.nse-bullion`, `dist/nse-bullion/`, `tradedisha-nse-bullion.log`."""
    return app.replace(",", "-")


def _once(names: Iterable[str]) -> tuple[str, ...]:
    """Each name once, where it first comes."""
    return tuple(dict.fromkeys(names))


def _joined_bindings(apps: Sequence[AppDeclaration]) -> dict[str, str]:
    """Every app's role bindings; refuses two apps that want a role from different connectors."""
    out: dict[str, str] = {}
    first: dict[str, str] = {}  # role -> the app that bound it
    for app in apps:
        for role, connector in app.bindings.items():
            if out.setdefault(role, connector) != connector:
                raise UnknownAppError(
                    f"these apps cannot run together: {role}: {out[role]} in {first[role]},"
                    f" {connector} in {app.name}"
                )
            first.setdefault(role, app.name)
    return out


def find_app(name: str, apps: Mapping[str, AppDeclaration]) -> AppDeclaration:
    """The app `name` names among `apps`: one declaration, or several joined into one
    (`nse,bullion`) in the order of their `position`, so the order typed does not matter.

    The markets are each app's own (its first), then those they read (macro); features,
    connectors and bindings are each app's, once."""
    names = _once(app_names(name))
    unknown = [n for n in names if n not in apps]
    if unknown or not names:
        missing = ", ".join(repr(n) for n in unknown) or repr(name)
        raise UnknownAppError(f"no app {missing}; installed: {', '.join(sorted(apps)) or 'none'}")
    if len(names) == 1:
        return apps[names[0]]
    for n in names:
        if apps[n].position is None:
            raise UnknownAppError(f"{n!r} has every app in it already: run it alone, not in a list")
    chosen = sorted((apps[n] for n in names), key=lambda a: (a.position or 0, a.name))
    own = [m for a in chosen for m in a.markets[:1]]
    read = [m for a in chosen for m in a.markets[1:]]
    return AppDeclaration(
        name=",".join(a.name for a in chosen),
        markets=_once([*own, *read]),
        connectors=_once(c for a in chosen for c in a.connectors),
        bindings=_joined_bindings(chosen),
        features=_once(f for a in chosen for f in a.features),
    )
