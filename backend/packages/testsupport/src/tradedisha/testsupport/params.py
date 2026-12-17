"""Parameters in tests: a whole set by section, and an app's parameter service."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from pathlib import Path

from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.config import CoreSettings
from tradedisha.core.modules import app_modules, parameter_service, select_app
from tradedisha.core.parameters import ParameterService, ParameterSet
from tradedisha.core.parameters.model import CoreParams
from tradedisha.nse.parameters import NseParams


def full_params(
    *,
    core: CoreParams | None = None,
    nse: NseParams | None = None,
    bullion: BullionParams | None = None,
) -> ParameterSet:
    """The full app's set: each section given, or its model's defaults."""
    return ParameterSet(
        {
            "core": core or CoreParams(),
            "nse": nse or NseParams(),
            "bullion": bullion or BullionParams(),
        },
        {},
    )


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
