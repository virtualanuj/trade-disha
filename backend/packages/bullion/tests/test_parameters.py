"""The metals' section of the parameters (spec §3.2, §9a): its model, seed file and editor
fields."""

from __future__ import annotations

import pytest

from tradedisha.bullion.parameters import (
    BULLION_SECTION,
    Bullion,
    BullionParams,
    bullion_weights,
)
from tradedisha.core.config import REPO_ROOT
from tradedisha.core.parameters import ParameterSet
from tradedisha.core.parameters.schema import FieldSpec, describe
from tradedisha.core.parameters.service import load_section
from tradedisha.macro.parameters import MacroParams

SEED = REPO_ROOT / "config" / "bullion" / "params.toml"


def _specs() -> dict[str, FieldSpec]:
    p = ParameterSet({"bullion": BullionParams()})
    return {s.path: s for s in describe(p, [BULLION_SECTION])}


def test_the_shipped_file_matches_the_model_defaults() -> None:
    assert load_section(BULLION_SECTION, SEED) == BullionParams()


def test_the_metals_have_their_own_trend_and_macro_fields() -> None:
    specs = _specs()
    assert specs["bullion.trend.ema_fast"].label == "Bullion · trend"
    assert specs["bullion.bullion.gold_lots"].label == "Bullion"  # the group named as its section
    assert specs["bullion.macro.window_minutes"].help
    assert "bullion.macro.crude_full_pct" not in specs  # NIFTY's alone
    assert specs["bullion.bullion.world_window_minutes"].group == "bullion.bullion"
    assert BullionParams().macro == MacroParams()


def test_a_section_from_before_macro_still_loads_with_it_on() -> None:
    stored = BullionParams().model_dump(mode="json")
    del stored["bullion"]["macro_weight"]
    assert BullionParams.model_validate(stored).bullion.macro_weight == 0.10


# -- positioning and flow (Milestone E13) ---------------------------------------------------

E13_FIELDS = (
    "oi_weight", "flow_weight", "oi_window_minutes", "oi_full_pct", "oi_price_flat_pct",
    "oi_unwind_factor", "flow_window_minutes", "flow_trades_full", "flow_book_minutes",
    "flow_book_full",
)  # fmt: skip


def test_a_section_from_before_e13_loads_with_the_new_shares() -> None:
    stored = BullionParams().model_dump(mode="json")
    for name in E13_FIELDS:
        del stored["bullion"][name]
    b = BullionParams.model_validate(stored).bullion
    assert (b.oi_weight, b.flow_weight, b.macro_weight) == (0.15, 0.15, 0.10)
    specs = _specs()
    assert all(specs[f"bullion.bullion.{name}"].help for name in E13_FIELDS)


# -- MCX options as evidence (E53) ---------------------------------------------------------

E53_FIELDS = (
    "options_weight", "option_roll_days", "option_strike_window", "option_recenter_strikes",
    "option_pcr_strikes", "option_window_minutes", "option_pcr_full_change",
    "option_wall_full_strikes", "option_skew_full_pts",
)  # fmt: skip


def test_bullion_weights_leave_trend_what_the_four_shares_leave() -> None:
    w = bullion_weights(BullionParams())
    assert w["options"] == 0.15
    assert w["trend"] == pytest.approx(0.45)
    assert sum(w.values()) == pytest.approx(1.0)


def test_options_weight_cannot_starve_trend() -> None:
    bullion = {"oi_weight": 0.3, "flow_weight": 0.3, "macro_weight": 0.2, "options_weight": 0.2}
    with pytest.raises(ValueError, match="options weights must leave trend a share"):
        BullionParams.model_validate({"bullion": bullion})


def test_pcr_strikes_must_fit_the_window_after_a_recentre() -> None:
    bullion = {"option_strike_window": 6, "option_recenter_strikes": 3, "option_pcr_strikes": 4}
    with pytest.raises(ValueError, match="option_pcr_strikes"):
        BullionParams.model_validate({"bullion": bullion})


def test_a_section_from_before_e53_loads_with_the_options_defaults() -> None:
    stored = BullionParams().model_dump(mode="json")
    for name in E53_FIELDS:
        del stored["bullion"][name]
    b = BullionParams.model_validate(stored).bullion
    assert (b.options_weight, b.option_window_minutes) == (0.15, 30)
    specs = _specs()
    assert all(specs[f"bullion.bullion.{name}"].help for name in E53_FIELDS)


# -- ATR-sized target and stop (E55) -------------------------------------------------------

E55_FIELDS = (
    "levels", "atr_period", "atr_stop_mult", "reward_risk", "atr_min_stop_pct",
    "atr_max_stop_pct",
)  # fmt: skip


def test_atr_levels_are_on_by_default_for_futures() -> None:
    b = Bullion()
    assert (b.levels, b.atr_period, b.atr_stop_mult, b.reward_risk) == ("atr", 14, 10.0, 2.0)
    assert (b.atr_min_stop_pct, b.atr_max_stop_pct) == (0.4, 1.2)  # % of the future's price


def test_the_atr_stop_floor_cannot_pass_its_cap() -> None:
    with pytest.raises(ValueError, match="atr_min_stop_pct"):
        Bullion.model_validate({"atr_min_stop_pct": 2.0, "atr_max_stop_pct": 1.0})


def test_a_section_from_before_e55_loads_with_atr_levels() -> None:
    stored = BullionParams().model_dump(mode="json")
    for name in E55_FIELDS:
        del stored["bullion"][name]
    assert BullionParams.model_validate(stored).bullion.levels == "atr"
    specs = _specs()
    assert all(specs[f"bullion.bullion.{n}"].help for n in E55_FIELDS)
