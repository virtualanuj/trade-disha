"""NIFTY's parameters for worked examples (needs `tradedisha.nse`).

The shipped defaults are the owner's choice and change with it. A test that works out a level,
a share or a cut-off by hand takes these instead, so a new default does not change its sums.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tradedisha.nse.parameters import NseParams

EXAMPLE: dict[str, dict[str, object]] = {
    "weights": {"trend": 0.40, "oi": 0.35, "premium": 0.25},
    "bias": {"entry_threshold": 0.50},
    "trend": {"supertrend_period": 10},
    "signal": {
        "atr_period": 14,
        "target_pct": 30.0,
        "last_signal_time": "15:00",
        "last_signal_time_expiry": "13:00",
    },
    "paper": {"square_off_time": "15:15"},
    "factors": {"iv_change": "on"},
}


def nse_params(over: Mapping[str, Mapping[str, Any]] | None = None) -> NseParams:
    """The example values, with `over`'s fields (by group) in place of theirs."""
    groups = over or {}
    return NseParams.model_validate(
        {g: {**EXAMPLE.get(g, {}), **groups.get(g, {})} for g in {*EXAMPLE, *groups}}
    )
