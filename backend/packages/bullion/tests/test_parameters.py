"""The metals' section of the parameters (spec §3.2, §25): its model, seed file and editor
fields."""

from __future__ import annotations

from datetime import time

import pytest
from pydantic import ValidationError

from tradedisha.bullion.parameters import BULLION_SECTION, Bullion, BullionParams, bullion_weights
from tradedisha.core.config import REPO_ROOT
from tradedisha.core.parameters import ParameterSet
from tradedisha.core.parameters.schema import FieldSpec, describe
from tradedisha.core.parameters.service import load_section
from tradedisha.macro.parameters import MacroParams
from tradedisha.testsupport.params import saved_without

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


# -- MCX options as evidence ---------------------------------------------------------


def test_bullion_weights_leave_trend_what_the_four_shares_leave() -> None:
    b = Bullion()
    assert (b.oi_weight, b.flow_weight, b.macro_weight, b.options_weight) == (0.15, 0.15, 0.1, 0.15)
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


# -- ATR-sized target and stop -------------------------------------------------------


def test_atr_levels_are_on_by_default_for_futures() -> None:
    b = Bullion()
    assert (b.levels, b.atr_period, b.atr_stop_mult, b.reward_risk) == ("atr", 25, 10.0, 2.0)
    assert (b.atr_min_stop_pct, b.atr_max_stop_pct) == (0.4, 1.2)  # % of the future's price


def test_the_atr_stop_floor_cannot_pass_its_cap() -> None:
    with pytest.raises(ValueError, match="atr_min_stop_pct"):
        Bullion.model_validate({"atr_min_stop_pct": 2.0, "atr_max_stop_pct": 1.0})


# -- versions saved before a field (each reads the field's default) ------------------------


@pytest.mark.parametrize(
    "lacks",
    [
        pytest.param(["bullion"], id="bullion"),
        pytest.param(["bullion.macro_weight"], id="macro"),
        pytest.param(
            [
                "bullion.oi_weight",
                "bullion.flow_weight",
                "bullion.oi_window_minutes",
                "bullion.oi_full_pct",
                "bullion.oi_price_flat_pct",
                "bullion.oi_unwind_factor",
                "bullion.flow_window_minutes",
                "bullion.flow_trades_full",
                "bullion.flow_book_minutes",
                "bullion.flow_book_full",
            ],
            id="positioning and flow",
        ),
        pytest.param(["factors"], id="factor switches"),
        pytest.param(["factors.goldm", "factors.silverm"], id="the minis' switches"),
        pytest.param(["bullion.gold_margin_pct"], id="margins"),
        pytest.param(
            [
                "bullion.event_pause_before_minutes",
                "bullion.event_pause_after_minutes",
                "bullion.event_end_waiting",
                "bullion.event_block_trades",
            ],
            id="US data releases",
        ),
        pytest.param(
            [
                "bullion.options_weight",
                "bullion.option_roll_days",
                "bullion.option_strike_window",
                "bullion.option_recenter_strikes",
                "bullion.option_pcr_strikes",
                "bullion.option_window_minutes",
                "bullion.option_pcr_full_change",
                "bullion.option_wall_full_strikes",
                "bullion.option_skew_full_pts",
            ],
            id="MCX options",
        ),
        pytest.param(
            [
                "bullion.levels",
                "bullion.atr_period",
                "bullion.atr_stop_mult",
                "bullion.reward_risk",
                "bullion.atr_min_stop_pct",
                "bullion.atr_max_stop_pct",
            ],
            id="ATR levels",
        ),
    ],
)
def test_a_version_saved_before_a_field_loads_with_its_default(lacks: list[str]) -> None:
    stored = saved_without(BullionParams(), *lacks)
    assert BullionParams.model_validate(stored) == BullionParams()


def test_bullion_parameters_have_mcx_session_defaults() -> None:
    b = BullionParams().bullion
    assert b.signals == "on"
    assert (b.first_signal_time, b.last_signal_time, b.square_off_time) == (
        time(9, 0),
        time(23, 55),
        time(23, 58),
    )
    assert b.eval_offset_seconds == 10
    assert (b.target_pct, b.stop_pct) == (1.0, 1.0)  # only while the ATR warms up


@pytest.mark.parametrize(
    "change",
    [
        {"neutral_band": 0.7, "entry_threshold": 0.6},
        {"entry_threshold": 0.6, "entry_ceiling": 0.5},  # the range upside down
        {"entry_ceiling": 1.1},
        {"entry_threshold": 0.6, "rearm_hysteresis": 0.6},  # no bias would re-arm a side
        {"last_signal_time": "23:59"},  # after the square-off
        {"first_signal_time": "23:00", "last_signal_time": "22:45"},
        {"eval_offset_seconds": 55},
    ],
)
def test_bullion_parameters_reject_inconsistent_values(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Bullion.model_validate({**Bullion().model_dump(mode="json"), **change})


def test_bullion_fields_reach_the_editor() -> None:
    specs = _specs()
    assert specs["bullion.bullion.signals"].kind == "choice"
    assert specs["bullion.bullion.square_off_time"].kind == "time"
    assert specs["bullion.bullion.eval_offset_seconds"].kind == "integer"
    assert all(s.help for s in specs.values() if s.group == "bullion.bullion")


def test_bullion_weights_share_the_bias_out() -> None:
    p = BullionParams()
    assert bullion_weights(p) == pytest.approx(
        {"trend": 0.45, "oi": 0.15, "premium": 0.0, "flow": 0.15, "macro": 0.10, "options": 0.15}
    )


def test_bullion_weights_must_leave_trend_a_share() -> None:
    with pytest.raises(ValidationError, match="leave trend a share"):
        Bullion(oi_weight=0.5, flow_weight=0.4, macro_weight=0.1)


def test_event_pause_parameters_default_to_signals_only() -> None:
    b = BullionParams().bullion
    assert (b.event_pause_before_minutes, b.event_pause_after_minutes) == (15, 15)
    assert (b.event_end_waiting, b.event_block_trades) == ("off", "off")
    specs = _specs()
    assert specs["bullion.bullion.event_end_waiting"].kind == "choice"
    assert specs["bullion.bullion.event_pause_before_minutes"].kind == "integer"


def test_the_minis_have_their_own_factor_switches() -> None:
    p = BullionParams()
    off = p.factors.model_copy(
        update={"goldm": p.factors.goldm.model_copy(update={"net_volume": "off"})}
    )
    assert off.off_for("GOLDM") == frozenset({"net_volume"})
    assert off.off_for("GOLD") == frozenset()
