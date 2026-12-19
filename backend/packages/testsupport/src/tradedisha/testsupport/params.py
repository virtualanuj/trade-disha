"""An app's parameter service in tests (core only; the full app's whole set is
`testsupport.settings.full_params`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from tradedisha.core.config import CoreSettings
from tradedisha.core.modules import app_modules, parameter_service, select_app
from tradedisha.core.parameters import ParameterService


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


def saved_without(section: BaseModel, *paths: str) -> dict[str, Any]:
    """The section as a version saved before these fields stored it: each path
    ("bullion.oi_weight", or a whole group) left out."""
    stored: dict[str, Any] = section.model_dump(mode="json")
    for path in paths:
        *groups, last = path.split(".")
        node = stored
        for g in groups:
            node = node[g]
        del node[last]
    return stored
