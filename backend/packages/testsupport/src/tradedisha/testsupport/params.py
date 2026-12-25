"""Parameter sections in tests (core only; the full app's whole set is
`testsupport.settings.full_params`, an app's service `testsupport.apps.app_parameters`)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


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
