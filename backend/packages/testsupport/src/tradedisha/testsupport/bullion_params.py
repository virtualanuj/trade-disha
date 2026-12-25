"""The metals' parameters for worked examples (needs `tradedisha.bullion`): `nse_params.py`'s
counterpart, and for its reason."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.parameters import ParameterSet
from tradedisha.core.parameters.model import CoreParams

EXAMPLE: dict[str, dict[str, object]] = {
    "bullion": {
        "atr_period": 14,
        "target_pct": 0.40,
        "stop_pct": 0.20,
        "signal_ttl_seconds": 300,
        "eval_offset_seconds": 20,
        "first_signal_time": "09:15",
        "last_signal_time": "22:45",
        "square_off_time": "23:00",
    },
    "trend": {"supertrend_period": 10},
}


def bullion_params(over: Mapping[str, Mapping[str, Any]] | None = None) -> BullionParams:
    """The example values, with `over`'s fields (by group) in place of theirs."""
    groups = over or {}
    return BullionParams.model_validate(
        {g: {**EXAMPLE.get(g, {}), **groups.get(g, {})} for g in {*EXAMPLE, *groups}}
    )


def bullion_set(bullion: BullionParams) -> ParameterSet:
    """A bullion session's set in force, with this section."""
    return ParameterSet({"core": CoreParams(), "bullion": bullion}, {})
