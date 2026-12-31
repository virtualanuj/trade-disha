"""NIFTY's section of the parameters (spec §3.2): its model, seed file and editor fields."""

from __future__ import annotations

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.parameters import ParameterSet, ParameterValidationError
from tradedisha.core.parameters.schema import FieldSpec, describe
from tradedisha.core.parameters.service import load_section, parse_section
from tradedisha.nse.parameters import NSE_SECTION, NiftyMacro, NseParams
from tradedisha.testsupport.params import saved_without

SEED = REPO_ROOT / "config" / "nse" / "params.toml"


def _parse(text: str) -> NseParams:
    p = parse_section(NSE_SECTION, text)
    assert isinstance(p, NseParams)
    return p


def _specs() -> dict[str, FieldSpec]:
    p = ParameterSet({"nse": NseParams()})
    return {s.path: s for s in describe(p, [NSE_SECTION])}


def test_the_shipped_file_matches_the_model_defaults() -> None:
    assert load_section(NSE_SECTION, SEED) == NseParams()


def test_a_stored_section_reads_back_the_same() -> None:
    p = NseParams()
    assert NseParams.model_validate(p.model_dump(mode="json")) == p


def test_every_field_is_described_for_the_editor() -> None:
    fields = _specs()
    f = fields["nse.bias.entry_threshold"]
    assert (f.kind, f.gt, f.le, f.label) == ("number", 0, 1, "NIFTY · bias")
    assert fields["nse.trend.ema_fast"].kind == "integer"
    assert fields["nse.signal.entry_mode"].choices == ["minute_close", "trigger"]
    assert fields["nse.signal.last_signal_time"].kind == "time"
    assert fields["nse.signal.expiry_points.NIFTY.target"].kind == "number"
    assert fields["nse.signal.expiry_points.NIFTY.stop"].group == "nse.signal"
    assert fields["nse.macro.gift_fade_minutes"].group == "nse.macro"
    assert all(f.help for f in fields.values())


def test_weights_must_sum_to_one() -> None:
    with pytest.raises(ParameterValidationError) as e:
        _parse("[weights]\ntrend = 0.5\noi = 0.5\npremium = 0.5\n")
    assert any(err["field"] == "nse.weights" for err in e.value.errors)


def test_times_parse_from_strings() -> None:
    p = _parse('[signal]\nlast_signal_time = "14:30"\n[paper]\nsquare_off_time = "15:10"\n')
    assert p.signal.last_signal_time.hour == 14
    assert p.paper.square_off_time.minute == 10


def test_setup_threshold_must_sit_between_the_neutral_band_and_the_entry_threshold() -> None:
    ok = _parse("[bias]\nneutral_band = 0.2\nsetup_threshold = 0.3\nentry_threshold = 0.5\n")
    assert ok.bias.setup_threshold == 0.3
    for bad in (0.2, 0.7):
        with pytest.raises(ParameterValidationError) as e:
            _parse(f"[bias]\nsetup_threshold = {bad}\n")
        assert e.value.errors[0]["field"] == "nse.bias"


def test_entry_mode_is_minute_close_unless_set_to_trigger() -> None:
    assert NseParams().signal.entry_mode == "minute_close"
    assert _parse('[signal]\nentry_mode = "trigger"\n').signal.entry_mode == "trigger"
    with pytest.raises(ParameterValidationError):
        _parse('[signal]\nentry_mode = "instant"\n')


def test_flow_mix_weights_must_sum_to_one() -> None:
    assert NseParams().flow.trigger_score > 0
    with pytest.raises(ParameterValidationError) as e:
        _parse("[flow]\nw_fut_book = 0.9\n")
    assert e.value.errors[0]["field"] == "nse.flow"


# -- macro ---------------------------------------------------------------


def test_macro_defaults_limits_and_help_text() -> None:
    p = NseParams()
    assert p.weights.macro == 0.10
    assert p.macro == NiftyMacro()
    assert (p.macro.window_minutes, p.macro.max_age_seconds) == (30, 180)
    specs = _specs()
    for path in ("weights.macro", "macro.window_minutes", "macro.usdinr_full_pct",
                 "macro.crude_full_pct", "macro.gift_full_pct", "macro.fii_full_pct",
                 "macro.fii_direction", "macro.dii_full_pct", "macro.dii_direction"):  # fmt: skip
        assert specs[f"nse.{path}"].help
    assert (specs["nse.weights.macro"].ge, specs["nse.weights.macro"].le) == (0, 0.5)
    assert "nse.macro.world_window_minutes" not in specs  # bullion's alone


def test_the_institution_votes_start_switched_off() -> None:
    """A version saved before them lacks the switches and takes these, so its signals stay
    as they were."""
    f = NseParams.model_validate({"factors": {"gold": "on"}}).factors
    assert (f.fii_activity, f.dii_activity) == ("off", "off")


# -- ATR-sized target and stop -------------------------------------------------------


def test_atr_levels_are_on_by_default_for_options() -> None:
    s = NseParams().signal
    assert (s.levels, s.atr_period, s.atr_stop_mult, s.reward_risk) == ("atr", 25, 3.0, 1.5)
    assert (s.atr_min_stop_pct, s.atr_max_stop_pct) == (8.0, 25.0)  # % of the premium


def test_the_atr_stop_floor_cannot_pass_its_cap() -> None:
    with pytest.raises(ValueError, match="atr_min_stop_pct"):
        NseParams.model_validate({"signal": {"atr_min_stop_pct": 2.0, "atr_max_stop_pct": 1.0}})


@pytest.mark.parametrize(
    "lacks",
    [
        pytest.param(["macro", "weights.macro"], id="macro"),
        pytest.param(["factors"], id="factor switches"),
        pytest.param(
            [
                "signal.levels",
                "signal.atr_period",
                "signal.atr_stop_mult",
                "signal.reward_risk",
                "signal.atr_min_stop_pct",
                "signal.atr_max_stop_pct",
            ],
            id="ATR levels",
        ),
    ],
)
def test_a_version_saved_before_a_field_loads_with_its_default(lacks: list[str]) -> None:
    assert NseParams.model_validate(saved_without(NseParams(), *lacks)) == NseParams()


def test_a_version_with_the_flat_cost_still_loads_without_it() -> None:
    """Charges replaced it, in the trades' section (spec §29.2)."""
    stored = NseParams().model_dump(mode="json")
    stored["paper"]["cost_per_trade"] = 60.0
    assert NseParams.model_validate(stored) == NseParams()


def test_a_version_with_bank_niftys_expiry_points_loads_without_them() -> None:
    """BANKNIFTY is no longer an index of the app: its points go at the next save."""
    stored = NseParams().model_dump(mode="json")
    stored["signal"]["expiry_points"]["BANKNIFTY"] = {"target": 100.0, "stop": 50.0}
    assert NseParams.model_validate(stored) == NseParams()


def test_the_entry_ceiling_is_off_at_one_and_never_below_the_threshold() -> None:
    assert NseParams().bias.entry_ceiling == 1.0
    ok = _parse("[bias]\nentry_threshold = 0.65\nentry_ceiling = 0.8\n")
    assert ok.bias.entry_ceiling == 0.8
    for bad in ("0.6", "1.2"):  # under the threshold; over the most a bias can be
        with pytest.raises(ParameterValidationError):
            _parse(f"[bias]\nentry_threshold = 0.65\nentry_ceiling = {bad}\n")


@pytest.mark.parametrize(("distance", "ok"), [("0.29", True), ("0.3", False), ("0.4", False)])
def test_a_re_arm_distance_leaves_a_bias_that_re_arms(distance: str, ok: bool) -> None:
    """The bias must fall below a threshold less the distance: at the threshold or more, no bias
    does, and a side that fired would wait for the other one for ever."""
    text = f"[bias]\nsetup_threshold = 0.3\nrearm_hysteresis = {distance}\n"
    if ok:
        assert _parse(text).bias.rearm_hysteresis == float(distance)
    else:
        with pytest.raises(ParameterValidationError, match="invalid parameters") as said:
            _parse(text)
        assert "rearm_hysteresis must be below setup_threshold" in str(said.value.errors)
