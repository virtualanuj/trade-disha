"""ParameterSet validation and the versioned parameter service."""

import re
import sqlite3
from pathlib import Path

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.engine.aggregator import bullion_weights
from tradedisha.core.parameters import ParameterService, ParameterSet, ParameterValidationError
from tradedisha.core.parameters.guide import GUIDE, guide_for
from tradedisha.core.parameters.model import ExpiryPoints, Macro
from tradedisha.core.parameters.schema import describe
from tradedisha.core.parameters.service import load_file, parse_params
from tradedisha.core.store.db import connect

SHIPPED = REPO_ROOT / "config" / "params.toml"


def _with(params: ParameterSet, **bias: float) -> ParameterSet:
    return params.model_copy(update={"bias": params.bias.model_copy(update=bias)})


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return connect(tmp_path / "p.sqlite")


def test_shipped_file_matches_model_defaults() -> None:
    assert load_file(SHIPPED) == ParameterSet()


def test_a_stored_set_reads_back_the_same() -> None:
    p = ParameterSet()
    assert ParameterSet.model_validate(p.model_dump(mode="json")) == p


def test_every_field_is_described_for_the_editor() -> None:
    fields = {f.path: f for f in describe(ParameterSet())}
    assert fields["bias.entry_threshold"].kind == "number"
    assert fields["bias.entry_threshold"].help
    assert (fields["bias.entry_threshold"].gt, fields["bias.entry_threshold"].le) == (0, 1)
    assert fields["trend.ema_fast"].kind == "integer"
    assert fields["signal.entry_mode"].choices == ["minute_close", "trigger"]
    assert fields["signal.last_signal_time"].kind == "time"
    assert fields["signal.expiry_points.NIFTY.target"].kind == "number"
    assert fields["signal.expiry_points.NIFTY.stop"].group == "signal"
    assert all(f.help for f in fields.values())


def test_every_field_has_a_guide_and_every_guide_a_field() -> None:
    paths = [f.path for f in describe(ParameterSet())]
    assert [p for p in paths if guide_for(p) is None] == []
    unused = [k for k in GUIDE if not any(guide_for(p) is GUIDE[k] for p in paths)]
    assert unused == []


def _sections(doc: str) -> set[str]:
    text = (REPO_ROOT / "docs" / doc).read_text()
    return set(re.findall(r"^#{2,3} (\d+[a-z]?(?:\.\d+)?)\.? ", text, re.MULTILINE))


def test_each_guide_points_at_a_section_that_exists() -> None:
    sections = {doc: _sections(doc) for doc in ("signal.md", "spec.md")}
    bad = []
    for key, g in GUIDE.items():
        doc, _, section = g.doc.partition(" §")
        if section not in sections.get(doc, set()):
            bad.append((key, g.doc))
    assert bad == []


def test_raise_and_lower_are_given_for_all_but_choices() -> None:
    for f in describe(ParameterSet()):
        assert (f.higher is None) == (f.kind == "choice"), f.path
        assert (f.lower is None) == (f.kind == "choice"), f.path
        assert f.doc


def test_the_default_is_the_seed_value_at_the_same_path() -> None:
    seed = ParameterSet()
    current = _with(seed, entry_threshold=0.6)
    specs = {s.path: s for s in describe(current, seed)}
    assert specs["bias.entry_threshold"].default == 0.5
    assert specs["trend.ema_fast"].default == 9
    assert specs["signal.entry_mode"].default == "minute_close"
    assert specs["signal.last_signal_time"].default == "15:00"
    assert specs["signal.expiry_points.NIFTY.target"].default == 40
    assert all(s.default is None for s in describe(current))


def test_a_key_the_seed_lacks_has_no_default() -> None:
    seed = ParameterSet()
    points = dict(seed.signal.expiry_points)
    points["FINNIFTY"] = ExpiryPoints(target=30, stop=15)
    current = seed.model_copy(
        update={"signal": seed.signal.model_copy(update={"expiry_points": points})}
    )
    specs = {s.path: s for s in describe(current, seed)}
    assert specs["signal.expiry_points.FINNIFTY.stop"].default is None
    assert specs["signal.expiry_points.NIFTY.stop"].default == 20


def test_weights_must_sum_to_one() -> None:
    with pytest.raises(ParameterValidationError) as e:
        parse_params("[weights]\ntrend = 0.5\noi = 0.5\npremium = 0.5\n")
    assert any(err["field"] == "weights" for err in e.value.errors)


def test_unknown_key_and_bad_toml_are_reported() -> None:
    with pytest.raises(ParameterValidationError) as e:
        parse_params("[trend]\nema_fats = 9\n")
    assert e.value.errors[0]["field"] == "trend.ema_fats"
    with pytest.raises(ParameterValidationError) as e2:
        parse_params("[trend\n")
    assert e2.value.errors[0]["field"] == "<toml>"


def test_times_parse_from_strings() -> None:
    p = parse_params('[signal]\nlast_signal_time = "14:30"\n[paper]\nsquare_off_time = "15:10"\n')
    assert p.signal.last_signal_time.hour == 14
    assert p.paper.square_off_time.minute == 10


def test_an_empty_database_takes_version_one_from_the_file(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    f = tmp_path / "p.toml"
    f.write_text("[bias]\nentry_threshold = 0.6\n")
    svc = ParameterService(conn, f)
    loaded = svc.load()
    assert (loaded.version, loaded.tag) == (1, "initial")
    assert svc.params.bias.entry_threshold == 0.6
    assert [(v.version, v.source) for v in svc.versions()] == [(1, "seed")]

    # the file is only the starting point: later edits to it change nothing
    f.write_text("[bias]\nentry_threshold = 0.7\n")
    again = ParameterService(conn, f).load()
    assert (again.version, again.params.bias.entry_threshold) == (1, 0.6)


def test_a_missing_or_invalid_seed_file_is_reported(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    with pytest.raises(ParameterValidationError):
        ParameterService(conn, tmp_path / "nope.toml").load()


def test_saving_makes_a_new_version_with_the_tag(conn: sqlite3.Connection) -> None:
    svc = ParameterService(conn, SHIPPED)
    svc.load()
    saved = svc.save(_with(svc.params, entry_threshold=0.6), "  higher bar  ")
    assert (saved.version, saved.tag) == (2, "higher bar")
    assert svc.current.version == 2
    assert svc.params.bias.entry_threshold == 0.6
    assert [(v.version, v.tag, v.source) for v in svc.versions()] == [
        (2, "higher bar", "edit"),
        (1, "initial", "seed"),
    ]
    # and it is what a restart finds
    assert ParameterService(conn, SHIPPED).load().version == 2


def test_a_save_needs_a_tag_and_a_change(conn: sqlite3.Connection) -> None:
    svc = ParameterService(conn, SHIPPED)
    svc.load()
    changed = _with(svc.params, entry_threshold=0.6)
    for tag in ("", "   ", "x" * 61):
        with pytest.raises(ParameterValidationError) as e:
            svc.save(changed, tag)
        assert e.value.errors[0]["field"] == "tag"
    with pytest.raises(ParameterValidationError) as e2:
        svc.save(svc.params, "same again")
    assert e2.value.errors[0]["field"] == "<params>"
    assert svc.current.version == 1


def test_save_values_validates_and_keeps_the_previous_set_on_failure(
    conn: sqlite3.Connection,
) -> None:
    svc = ParameterService(conn, SHIPPED)
    svc.load()
    values = svc.params.model_dump(mode="json")
    values["bias"]["entry_threshold"] = 0.1  # below the neutral band
    with pytest.raises(ParameterValidationError) as e:
        svc.save_values(values, "too low")
    assert e.value.errors[0]["field"] == "bias"
    assert svc.current.version == 1

    values["bias"]["entry_threshold"] = 0.7
    assert svc.save_values(values, "ok").params.bias.entry_threshold == 0.7


def test_revert_copies_an_old_version_into_a_new_one(conn: sqlite3.Connection) -> None:
    svc = ParameterService(conn, SHIPPED)
    svc.load()
    svc.save(_with(svc.params, entry_threshold=0.6), "higher bar")
    back = svc.revert(1)
    assert (back.version, back.tag) == (3, "Revert to v1")
    assert svc.params.bias.entry_threshold == 0.5
    newest = svc.versions()[0]
    assert (newest.source, newest.reverted_from) == ("revert", 1)
    assert svc.revert(2, "try the higher bar again").tag == "try the higher bar again"

    with pytest.raises(ParameterValidationError) as e:
        svc.revert(99)
    assert e.value.errors[0]["field"] == "version"
    with pytest.raises(ParameterValidationError):
        svc.revert(4)  # already the values in force


def test_a_stored_version_the_model_no_longer_accepts_falls_back_to_the_file(
    conn: sqlite3.Connection,
) -> None:
    svc = ParameterService(conn, SHIPPED)
    svc.load()
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (2, 'from an older build', 1, 'edit', '{\"bias\":{\"gone\":1}}')"
    )
    loaded = ParameterService(conn, SHIPPED).load()
    assert loaded.version == 3
    assert loaded.params == ParameterSet()
    assert "v2" in loaded.tag


def test_setup_threshold_must_sit_between_the_neutral_band_and_the_entry_threshold() -> None:
    ok = parse_params("[bias]\nneutral_band = 0.2\nsetup_threshold = 0.3\nentry_threshold = 0.5\n")
    assert ok.bias.setup_threshold == 0.3
    for bad in (0.2, 0.55):
        with pytest.raises(ParameterValidationError) as e:
            parse_params(f"[bias]\nsetup_threshold = {bad}\n")
        assert e.value.errors[0]["field"] == "bias"


def test_entry_mode_is_minute_close_unless_set_to_trigger() -> None:
    assert ParameterSet().signal.entry_mode == "minute_close"
    assert parse_params('[signal]\nentry_mode = "trigger"\n').signal.entry_mode == "trigger"
    with pytest.raises(ParameterValidationError):
        parse_params('[signal]\nentry_mode = "instant"\n')


def test_flow_mix_weights_must_sum_to_one() -> None:
    assert ParameterSet().flow.trigger_score > 0
    with pytest.raises(ParameterValidationError) as e:
        parse_params("[flow]\nw_fut_book = 0.9\n")
    assert e.value.errors[0]["field"] == "flow"


# -- macro (Milestone E12) -----------------------------------------------------------


def test_macro_defaults_limits_and_help_text() -> None:
    p = ParameterSet()
    assert (p.weights.macro, p.bullion.macro_weight) == (0.10, 0.10)
    assert p.macro == Macro()
    assert (p.macro.window_minutes, p.macro.max_age_seconds) == (30, 180)
    specs = {s.path: s for s in describe(p)}
    for path in ("weights.macro", "bullion.macro_weight", "macro.window_minutes",
                 "macro.usdinr_full_pct", "macro.crude_full_pct"):  # fmt: skip
        assert specs[path].help
    assert (specs["weights.macro"].ge, specs["weights.macro"].le) == (0, 0.5)


def test_a_stored_version_with_the_retired_dollar_index_still_loads() -> None:
    """The dollar-index proxy was taken out (E50): a version saved with it keeps the rest."""
    stored = ParameterSet().model_dump(mode="json")
    stored["macro"]["dollar_full_pct"] = 0.15
    stored["macro"]["usdinr_full_pct"] = 0.25
    for scope in ("nifty", "gold", "goldm", "silver", "silverm"):
        stored["factors"][scope]["dollar_index"] = "off"
    p = ParameterSet.model_validate(stored)
    assert p.macro.usdinr_full_pct == 0.25
    assert "dollar_full_pct" not in p.macro.model_dump()
    assert "dollar_index" not in p.factors.nifty.model_dump()
    assert "dollar_index" not in p.factors.silver.model_dump()


def test_a_stored_version_from_before_macro_still_loads_with_it_on() -> None:
    stored = ParameterSet().model_dump(mode="json")
    del stored["macro"]
    del stored["weights"]["macro"]
    del stored["bullion"]["macro_weight"]
    p = ParameterSet.model_validate(stored)
    assert (p.weights.macro, p.bullion.macro_weight) == (0.10, 0.10)


def test_the_seed_file_carries_the_macro_settings() -> None:
    p = load_file(REPO_ROOT / "config" / "params.toml")
    assert (p.weights.macro, p.bullion.macro_weight, p.macro.window_minutes) == (0.10, 0.10, 30)


# -- bullion positioning and flow (Milestone E13) ------------------------------------------

E13_FIELDS = (
    "oi_weight", "flow_weight", "oi_window_minutes", "oi_full_pct", "oi_price_flat_pct",
    "oi_unwind_factor", "flow_window_minutes", "flow_trades_full", "flow_book_minutes",
    "flow_book_full",
)  # fmt: skip


def test_a_stored_version_from_before_e13_loads_with_the_new_shares() -> None:
    stored = ParameterSet().model_dump(mode="json")
    for name in E13_FIELDS:
        del stored["bullion"][name]
    b = ParameterSet.model_validate(stored).bullion
    assert (b.oi_weight, b.flow_weight, b.macro_weight) == (0.15, 0.15, 0.10)


def test_the_seed_file_carries_the_e13_settings_with_help() -> None:
    seed = load_file(REPO_ROOT / "config" / "params.toml").bullion
    assert seed == ParameterSet().bullion
    specs = {s.path: s for s in describe(ParameterSet())}
    assert all(specs[f"bullion.{name}"].help for name in E13_FIELDS)


# -- MCX options as evidence (E53) ---------------------------------------------------------

E53_FIELDS = (
    "options_weight", "option_roll_days", "option_strike_window", "option_recenter_strikes",
    "option_pcr_strikes", "option_window_minutes", "option_pcr_full_change",
    "option_wall_full_strikes", "option_skew_full_pts",
)  # fmt: skip


def test_bullion_weights_leave_trend_what_the_four_shares_leave() -> None:
    w = bullion_weights(ParameterSet())
    assert w["options"] == 0.15
    assert w["trend"] == pytest.approx(0.45)
    assert sum(w.values()) == pytest.approx(1.0)


def test_options_weight_cannot_starve_trend() -> None:
    bullion = {"oi_weight": 0.3, "flow_weight": 0.3, "macro_weight": 0.2, "options_weight": 0.2}
    with pytest.raises(ValueError, match="options weights must leave trend a share"):
        ParameterSet.model_validate({"bullion": bullion})


def test_pcr_strikes_must_fit_the_window_after_a_recentre() -> None:
    bullion = {"option_strike_window": 6, "option_recenter_strikes": 3, "option_pcr_strikes": 4}
    with pytest.raises(ValueError, match="option_pcr_strikes"):
        ParameterSet.model_validate({"bullion": bullion})


def test_a_stored_version_from_before_e53_loads_with_the_options_defaults() -> None:
    stored = ParameterSet().model_dump(mode="json")
    for name in E53_FIELDS:
        del stored["bullion"][name]
    b = ParameterSet.model_validate(stored).bullion
    assert (b.options_weight, b.option_window_minutes) == (0.15, 30)
    seed = load_file(REPO_ROOT / "config" / "params.toml").bullion
    assert seed == ParameterSet().bullion
    specs = {s.path: s for s in describe(ParameterSet())}
    assert all(specs[f"bullion.{name}"].help for name in E53_FIELDS)


# -- ATR-sized target and stop (E55) -------------------------------------------------------

E55_FIELDS = (
    "levels", "atr_period", "atr_stop_mult", "reward_risk", "atr_min_stop_pct",
    "atr_max_stop_pct",
)  # fmt: skip


def test_atr_levels_are_on_by_default_for_options_and_futures() -> None:
    p = ParameterSet()
    s, b = p.signal, p.bullion
    assert (s.levels, s.atr_period, s.atr_stop_mult, s.reward_risk) == ("atr", 14, 3.0, 1.5)
    assert (s.atr_min_stop_pct, s.atr_max_stop_pct) == (8.0, 25.0)  # % of the premium
    assert (b.levels, b.atr_period, b.atr_stop_mult, b.reward_risk) == ("atr", 14, 10.0, 2.0)
    assert (b.atr_min_stop_pct, b.atr_max_stop_pct) == (0.4, 1.2)  # % of the future's price


@pytest.mark.parametrize("section", ["signal", "bullion"])
def test_the_atr_stop_floor_cannot_pass_its_cap(section: str) -> None:
    with pytest.raises(ValueError, match="atr_min_stop_pct"):
        ParameterSet.model_validate({section: {"atr_min_stop_pct": 2.0, "atr_max_stop_pct": 1.0}})


def test_a_stored_version_from_before_e55_loads_with_atr_levels() -> None:
    stored = ParameterSet().model_dump(mode="json")
    for section in ("signal", "bullion"):
        for name in E55_FIELDS:
            del stored[section][name]
    p = ParameterSet.model_validate(stored)
    assert (p.signal.levels, p.bullion.levels) == ("atr", "atr")
    seed = load_file(REPO_ROOT / "config" / "params.toml")
    assert (seed.signal, seed.bullion) == (ParameterSet().signal, ParameterSet().bullion)
    specs = {s.path: s for s in describe(ParameterSet())}
    assert all(specs[f"{sec}.{n}"].help for sec in ("signal", "bullion") for n in E55_FIELDS)
