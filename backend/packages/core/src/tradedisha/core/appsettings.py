"""The app's settings: one class composed from the models of the packages it loads.

`load_settings` reads the home folder's `.env`, then `.env.<app>` over it (`.env.nse-bullion`
for the apps `nse,bullion`), then the real environment over both. A key that no loaded
package reads is reported by `unread_keys` (the log names them at start; it never refuses to
start). `env_example` writes an app's `.env.example` from the models, each field's docstring
as its comment.
"""

from __future__ import annotations

import functools
import json
import os
import re
from datetime import time
from enum import Enum
from pathlib import Path

from dotenv import dotenv_values

from tradedisha.core.apps import app_file_name, installed_apps
from tradedisha.core.config import ENV_PREFIX, CoreSettings, home_dir, own_fields
from tradedisha.core.connections.connector import installed_connectors
from tradedisha.core.modules import app_modules, select_app


def settings_models(app: str) -> list[type[CoreSettings]]:
    """The settings models of the app's packages, markets then connectors, in its order."""
    decl = select_app(app)
    connectors = installed_connectors()
    models = [m.settings_model for m in app_modules(decl)]
    models += [connectors[n].settings_model for n in decl.connectors if n in connectors]
    out: list[type[CoreSettings]] = []
    for m in models:
        if m not in out:
            out.append(m)
    return out


@functools.cache
def settings_class(app: str) -> type[CoreSettings]:
    """One class with every key of the app's packages: a package's code checks its settings
    are its own model (`isinstance`) and reads them typed."""
    models = settings_models(app)
    # a model another one builds on (macro under bullion, core under all) is in it already
    bases = tuple(m for m in models if not any(o is not m and issubclass(o, m) for o in models))
    if not bases:
        return CoreSettings
    if len(bases) == 1:
        return bases[0]
    name = "".join(part.capitalize() for part in re.split("[_,]", app)) + "AppSettings"
    return type(name, bases, {"__module__": __name__, "__doc__": f"The {app} app's settings."})


def as_app(settings: CoreSettings, app: str) -> CoreSettings:
    """The same values as `app`'s settings (a tool that runs one market alone); keys `app`
    does not read are dropped."""
    values = {k: v for k, v in settings.model_dump().items() if k != "app"}
    return settings_class(app)(_env_file=None, app=app, **values)


def env_files(home: Path, app: str) -> tuple[Path, ...]:
    """`.env`, then the app's own over it."""
    return (home / ".env", home / f".env.{app_file_name(app)}")


def load_settings(app: str | None = None) -> CoreSettings:
    """The process settings, read once at start. `app` None: the `TRADEDISHA_APP` the
    environment and `.env` give (full by default). `app` in the settings is its one name: a
    list typed in another order (`bullion,nse`) is the same app."""
    home = home_dir()
    if app is None:
        app = CoreSettings(_env_file=home / ".env").app
    app = select_app(app).name
    return settings_class(app)(_env_file=env_files(home, app), app=app)


def _given_keys(home: Path, app: str) -> set[str]:
    """Every `TRADEDISHA_` key set in the environment or the app's `.env` files."""
    keys = {k for k in os.environ if k.startswith(ENV_PREFIX)}
    for path in env_files(home, app):
        if path.is_file():
            keys |= {k for k in dotenv_values(path) if k.startswith(ENV_PREFIX)}
    return keys


def unread_keys(settings: CoreSettings) -> tuple[list[str], list[str]]:
    """(keys no installed package reads, keys only packages outside this app read): set,
    but ignored. The first are likely typos; the second belong to the other apps."""
    given = _given_keys(home_dir(), settings.app)
    loaded = {f"{ENV_PREFIX}{n}".upper() for n in type(settings).model_fields}
    installed: set[str] = set()
    for app in installed_apps():
        installed |= {f"{ENV_PREFIX}{n}".upper() for n in settings_class(app).model_fields}
    unread = given - loaded
    return sorted(unread - installed), sorted(unread & installed)


# -- .env.example --------------------------------------------------------------------------


def _value(v: object) -> str:
    """A default as `.env` writes it: JSON for lists and maps, HH:MM for a time."""
    out: str
    if v is None:
        out = ""
    elif isinstance(v, bool):
        out = str(v).lower()
    elif isinstance(v, time):
        out = v.strftime("%H:%M")
    elif isinstance(v, Enum):
        out = str(v.value)
    elif isinstance(v, list | dict):
        out = json.dumps(v, separators=(",", ":"))
    else:
        out = str(v)
    return out


def _package(model: type[CoreSettings]) -> str:
    """`tradedisha.nse.config` -> nse."""
    parts = model.__module__.split(".")
    return parts[1] if len(parts) > 2 else parts[0]


def env_example(app: str) -> str:
    """The app's `.env.example`: every key of its packages, by package, commented out at
    its default under its docstring."""
    lines = [
        f"# TradeDisha settings for the {app} app. Generated from the settings models by",
        "# `make env-example`; do not edit by hand (a test checks it is current).",
        "# Copy to .env in the home folder and set what you need; .env.<app> overrides .env",
        "# for one app, and the real environment overrides both. Relative paths are the home",
        "# folder's (TRADEDISHA_HOME, set in the real environment only; the repository by",
        "# default). Signal parameters are not here: they are edited and versioned in the app.",
    ]
    seen: list[type[CoreSettings]] = []
    models: list[type[CoreSettings]] = [CoreSettings, *settings_models(app)]
    for model in models:
        for base in reversed(model.__mro__):
            if (
                isinstance(base, type)
                and issubclass(base, CoreSettings)
                and base not in seen
                and own_fields(base)
            ):
                seen.append(base)
    for model in seen:
        lines += ["", f"# == {_package(model)} =="]
        doc = (model.__doc__ or "").strip()
        if doc and model is not CoreSettings:
            lines += [f"# {line.strip()}" for line in doc.splitlines()]
        for name in own_fields(model):
            if name == "home":  # the real environment's alone (header)
                continue
            field = model.model_fields[name]
            lines.append("")
            lines += [f"# {line.strip()}" for line in (field.description or "").splitlines()]
            lines.append(f"# {ENV_PREFIX}{name.upper()}={_value(field.default)}")
    return "\n".join(lines) + "\n"
