"""Macro's parameter models (spec §16.2): each instrument's move over a window of 1-minute
closes. Macro has no section of its own: each market's section holds a `macro` group built
on these (nse `NiftyMacro`, bullion `MacroParams`), so a market's macro votes are tuned on
their own.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from tradedisha.core.parameters.guide import FULL_DOWN, FULL_UP, SIG, WIN_DOWN, WIN_UP, Guide, g
from tradedisha.core.parameters.model import RETIRED_MACRO


class MacroParams(BaseModel):
    """What every market's macro group reads: its window, when a price is too old, and the
    rupee."""

    model_config = ConfigDict(extra="forbid")

    window_minutes: int = Field(
        30, ge=1, le=240, description="Minutes over which each macro instrument's move is measured."
    )
    max_age_seconds: int = Field(
        180,
        ge=30,
        le=1800,
        description=(
            "A macro price older than this is not live (its market is shut or silent) and "
            "carries no weight."
        ),
    )
    usdinr_full_pct: float = Field(
        0.10,
        gt=0,
        le=10,
        description="USD/INR move (%) over the window that counts as full strength.",
    )


class IndexMacro(MacroParams):
    """An index's macro group: crude oil and gold too (`index_macro_indicators`)."""

    crude_full_pct: float = Field(
        0.80,
        gt=0,
        le=20,
        description="Crude oil move (%) over the window that counts as full strength.",
    )
    gold_full_pct: float = Field(
        0.40, gt=0, le=10, description="Gold move (%) over the window that counts as full strength."
    )


def macro_from_flat(flat: Mapping[str, Any], model: type[MacroParams]) -> dict[str, Any]:
    """`model`'s fields of a flat version's `macro` group (retired fields left out)."""
    group = flat.get("macro")
    if not isinstance(group, dict):
        return {}
    return {k: v for k, v in group.items() if k in model.model_fields and k not in RETIRED_MACRO}


# the macro group's guide entries, by their path in a market's section
MACRO_GUIDE: dict[str, Guide] = {
    "macro.window_minutes": g(WIN_UP, WIN_DOWN, f"{SIG}3.4"),
    "macro.max_age_seconds": g(
        "an older macro price still counts; a shut market's last move lingers in the bias",
        "a macro price drops out sooner when its market goes quiet",
        f"{SIG}3.4",
    ),
    "macro.usdinr_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}3.4"),
}
INDEX_MACRO_GUIDE: dict[str, Guide] = {
    **MACRO_GUIDE,
    "macro.crude_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}3.4"),
    "macro.gold_full_pct": g(FULL_UP, FULL_DOWN, f"{SIG}3.4"),
}
