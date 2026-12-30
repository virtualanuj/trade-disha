"""Every installed module's parameter section (spec §3.2), and a version saved before the
sections: each of its values lands in the section that reads it, unchanged."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import BaseModel

from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.config import REPO_ROOT
from tradedisha.core.modules import installed_modules, param_sections, seed_file
from tradedisha.core.parameters import ParameterSet
from tradedisha.core.parameters.guide import guide_for
from tradedisha.core.parameters.model import OnOff, ParamSection
from tradedisha.core.parameters.schema import describe
from tradedisha.core.parameters.service import load_section, validate_section
from tradedisha.core.store.db import connect
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.apps import app_parameters
from tradedisha.testsupport.settings import FullSettings

SECTIONS = param_sections(installed_modules().values())
# A whole version as the build before the sections stored it, every field present and some
# changed from the defaults (dumped from that build's model).
FLAT_FILE = Path(__file__).parent / "fixtures" / "flat_params.json"
FLAT: dict[str, Any] = json.loads(FLAT_FILE.read_text())


def _fields(s: ParamSection) -> list[str]:
    """The section's editable paths, relative to the section."""
    p = ParameterSet({s.name: s.model()})
    return [f.path.removeprefix(f"{s.name}.") for f in describe(p, [s])]


def test_core_each_market_and_trade_have_a_section() -> None:
    assert sorted(s.name for s in SECTIONS) == ["bullion", "core", "nse", "shares", "trade"]


@pytest.mark.parametrize("section", SECTIONS, ids=lambda s: s.name)
def test_every_field_has_a_guide_and_every_guide_a_field(section: ParamSection) -> None:
    paths = _fields(section)
    assert [p for p in paths if guide_for(section.guide, p) is None] == []
    unused = [k for k, g in section.guide.items() if not any(guide_for(section.guide, p) is g
                                                               for p in paths)]  # fmt: skip
    assert unused == []


@pytest.mark.parametrize("section", SECTIONS, ids=lambda s: s.name)
def test_raise_and_lower_are_given_for_all_but_choices(section: ParamSection) -> None:
    p = ParameterSet({section.name: section.model()})
    for f in describe(p, [section]):
        assert (f.higher is None) == (f.kind == "choice"), f.path
        assert (f.lower is None) == (f.kind == "choice"), f.path
        assert f.doc
        assert f.help


def _doc_sections(doc: str) -> set[str]:
    text = (REPO_ROOT / "docs" / doc).read_text()
    return set(re.findall(r"^#{2,3} (\d+[a-z]?(?:\.\d+)?)\.? ", text, re.MULTILINE))


def test_each_guide_points_at_a_section_that_exists() -> None:
    docs = {doc: _doc_sections(doc) for doc in ("signal.md", "spec.md")}
    bad = []
    for s in SECTIONS:
        for key, g in s.guide.items():
            doc, _, number = g.doc.partition(" §")
            if number not in docs.get(doc, set()):
                bad.append((s.name, key, g.doc))
    assert bad == []


@pytest.mark.parametrize("section", SECTIONS, ids=lambda s: s.name)
def test_each_shipped_seed_file_matches_its_model_defaults(section: ParamSection) -> None:
    assert load_section(section, seed_file(REPO_ROOT, section.name)) == section.model()


@pytest.mark.parametrize("section", SECTIONS, ids=lambda s: s.name)
def test_each_factor_scope_names_a_set_of_switches(section: ParamSection) -> None:
    for scope, path in section.factor_scopes.items():
        node: Any = section.model()
        for attr in path.split("."):
            node = getattr(node, attr)
        assert isinstance(node, BaseModel), scope
        for name, info in type(node).model_fields.items():
            assert get_args(info.annotation) == get_args(OnOff), (scope, name)


# -- a version saved before the sections --------------------------------------------------


def _converted() -> dict[str, BaseModel]:
    return {s.name: validate_section(s, s.from_flat(FLAT)) for s in SECTIONS}


def _leaves(data: object, prefix: str = "") -> dict[str, Any]:
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")
    if not isinstance(data, dict):
        return {prefix: data}
    out: dict[str, Any] = {}
    for k, v in data.items():
        out |= _leaves(v, f"{prefix}.{k}" if prefix else k)
    return out


# Where each old group went; a group not named here kept its name in NIFTY's section. The
# old `trend` and `macro` were read by both markets, so each takes its copy.
MOVED = {
    "hints": ["trade.hints"],
    "bank": ["trade.bank"],
    "news": ["core.news"],
    "bullion": ["bullion.bullion"],
    "trend": ["nse.trend", "bullion.trend"],
    "factors.nifty": ["nse.factors"],
    "macro.world_window_minutes": ["bullion.bullion.world_window_minutes"],
    "macro.world_metal_full_pct": ["bullion.bullion.world_metal_full_pct"],
    **{f"factors.{c}": [f"bullion.factors.{c}"] for c in ("gold", "goldm", "silver", "silverm")},
}
BOTH_MACROS = ("window_minutes", "max_age_seconds", "usdinr_full_pct")


# added since the sections, so no flat version has them: they start at their defaults
NEW = (
    *("trade.settlement.", "trade.charges.", "bullion.bullion.delivery_days"),
    *("trade.share_charges.", "trade.share_auction.", "trade.share_events."),
    *("trade.share_funding.", "shares."),
    *("bullion.bullion.import_duty_pct", "bullion.bullion.world_price"),
    *("nse.macro.fii_", "nse.macro.dii_", "nse.factors.fii_", "nse.factors.dii_"),
    *("nse.signal.level_greeks", "nse.signal.max_decay_pct", "nse.signal.decay_minutes"),
    *("nse.bias.entry_ceiling", "bullion.bullion.entry_ceiling"),
    "nse.premium.confirmation_full_rise",
    *("nse.paper.square_off_before_close", "bullion.bullion.square_off_before_close"),
)


def _targets(old: str) -> list[str]:
    for prefix, to in MOVED.items():
        if old == prefix or old.startswith(prefix + "."):
            return [t + old.removeprefix(prefix) for t in to]
    group, _, name = old.partition(".")
    if group == "macro" and name in BOTH_MACROS:
        return [f"nse.{old}", f"bullion.{old}"]
    return [f"nse.{old}"]


# a flat cost per trade, which the trades' charges replaced (spec §29.2)
GONE = ("paper.cost_per_trade", "bullion.cost_fixed_per_lot", "bullion.cost_pct_of_value")


def test_every_value_of_a_flat_version_lands_where_it_is_read() -> None:
    new = {f"{name}.{k}": v for name, s in _converted().items() for k, v in _leaves(s).items()}
    for old, value in _leaves(FLAT).items():
        if old in GONE:
            continue
        for target in _targets(old):
            assert new.get(target, "<missing>") == value, (old, target)


def test_nothing_is_made_up_in_the_conversion() -> None:
    """Every value of the converted sections came from the flat version."""
    landed = {t for old in _leaves(FLAT) for t in _targets(old)}
    for name, s in _converted().items():
        made = {f"{name}.{k}" for k in _leaves(s)} - landed
        assert [k for k in made if not k.startswith(NEW)] == [], name


def test_the_changed_values_survive_the_conversion() -> None:
    c = _converted()
    nse, bullion = c["nse"], c["bullion"]
    assert isinstance(nse, NseParams)
    assert isinstance(bullion, BullionParams)
    assert (nse.weights.macro, nse.trend.ema_fast, nse.macro.crude_full_pct) == (0.15, 8, 0.9)
    assert (bullion.trend.ema_fast, bullion.macro.window_minutes) == (8, 25)
    assert (bullion.bullion.world_window_minutes, bullion.bullion.goldm_lots) == (7, 3)
    assert bullion.factors.off_for("SILVERM") == {"peer_metal"}


def _flat_db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "p.sqlite")
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (1, 'before the split', 1, 'edit', ?)",
        (json.dumps(FLAT),),
    )
    return conn


@pytest.mark.parametrize("app", ["full", "nse", "bullion"])
def test_each_app_saves_a_flat_version_split_and_keeps_every_section(
    tmp_path: Path, app: str
) -> None:
    conn = _flat_db(tmp_path)
    svc = app_parameters(conn, FullSettings(_env_file=None), app)
    loaded = svc.load()
    assert (loaded.version, loaded.tag) == (2, "split per market")
    stored = json.loads(conn.execute("SELECT params_json FROM config_versions").fetchall()[1][0])
    want = {name: s.model_dump(mode="json") for name, s in _converted().items()}
    assert stored == want  # the other apps' sections too, so no value is lost
    assert app_parameters(conn, FullSettings(_env_file=None)).load().version == 2


def test_a_bullion_save_keeps_nifty_and_a_nifty_save_keeps_bullion(tmp_path: Path) -> None:
    conn = connect(tmp_path / "p.sqlite")
    settings = FullSettings(_env_file=None)
    full = app_parameters(conn, settings)
    full.load()
    b = full.params.section(BullionParams)
    nse = full.params.section(NseParams)

    bullion_app = app_parameters(conn, settings, "bullion")
    bullion_app.load()
    more = b.model_copy(update={"bullion": b.bullion.model_copy(update={"goldm_lots": 4})})
    bullion_app.save(bullion_app.params.with_section("bullion", more), "bullion edit")

    nse_app = app_parameters(conn, settings, "nse")
    nse_app.load()
    higher = nse.model_copy(update={"bias": nse.bias.model_copy(update={"entry_threshold": 0.6})})
    nse_app.save(nse_app.params.with_section("nse", higher), "nifty edit")

    again = app_parameters(conn, settings).load()
    assert again.params.section(BullionParams).bullion.goldm_lots == 4
    assert again.params.section(NseParams).bias.entry_threshold == 0.6
    assert again.version == 3


def test_a_revert_in_one_app_restores_its_own_markets_only(tmp_path: Path) -> None:
    conn = connect(tmp_path / "p.sqlite")
    settings = FullSettings(_env_file=None)
    full = app_parameters(conn, settings)
    full.load()  # v1
    b = full.params.section(BullionParams)
    nse = full.params.section(NseParams)
    more = b.model_copy(update={"bullion": b.bullion.model_copy(update={"goldm_lots": 4})})
    higher = nse.model_copy(update={"bias": nse.bias.model_copy(update={"entry_threshold": 0.6})})
    full.save(full.params.with_section("bullion", more).with_section("nse", higher), "both")

    bullion_app = app_parameters(conn, settings, "bullion")
    bullion_app.load()
    back = bullion_app.revert(1)
    lots = BullionParams().bullion.goldm_lots
    assert back.params.section(BullionParams).bullion.goldm_lots == lots
    again = app_parameters(conn, settings).load()
    assert again.params.section(NseParams).bias.entry_threshold == 0.6  # NIFTY's kept
    assert full.changes()[3] == ["bullion"]

    full.load()
    both = full.revert(2)  # the full app restores both markets
    assert both.params.section(BullionParams).bullion.goldm_lots == 4
    assert both.params.section(NseParams).bias.entry_threshold == 0.6
