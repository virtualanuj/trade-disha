"""The versioned parameters by section (spec §3.2): the set, the editor's schema and the
service, on core's own section and a small market section declared here."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from datetime import time
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.parameters import ParameterService, ParameterSet, ParameterValidationError
from tradedisha.core.parameters.guide import CORE_GUIDE, Guide, g, guide_for
from tradedisha.core.parameters.model import (
    CORE_SECTION,
    CoreParams,
    OnOff,
    ParamSection,
    Trend,
    switch,
    switched_off,
)
from tradedisha.core.parameters.schema import describe
from tradedisha.core.parameters.service import load_section, parse_section
from tradedisha.core.store.db import connect

# -- a market section, as a module declares one -----------------------------------------


class Knobs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: float = Field(0.5, gt=0, le=1, description="How high the bar sits.")
    floor: float = Field(0.2, ge=0, le=1, description="The lowest it may go.")
    mode: Literal["calm", "quick"] = Field("calm", description="How it reacts.")
    until: time = Field(time(15, 0), description="The last time it acts.")

    @model_validator(mode="after")
    def _floor_below_level(self) -> Knobs:
        if self.floor >= self.level:
            raise ValueError("floor must be below level")
        return self


class Points(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: float = Field(40.0, gt=0, description="Target points.")


class Book(BaseModel):
    model_config = ConfigDict(extra="forbid")
    points: dict[str, Points] = Field(
        default_factory=lambda: {"DEMO": Points()}, description="Points per market."
    )


class DemoFactors(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pcr: OnOff = switch("PCR")
    walls: OnOff = switch("OI walls")


class DemoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    knobs: Knobs = Field(default_factory=Knobs)
    book: Book = Field(default_factory=Book)
    trend: Trend = Field(default_factory=Trend)
    factors: DemoFactors = Field(default_factory=DemoFactors)


class OtherParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    knobs: Knobs = Field(default_factory=Knobs)


def _demo_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    out = {k: flat[k] for k in ("knobs", "trend") if k in flat}
    factors = flat.get("factors")
    if isinstance(factors, dict) and isinstance(factors.get("demo"), dict):
        out["factors"] = factors["demo"]
    return out


def _other_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    return {"knobs": flat["other"]} if "other" in flat else {}


UP, DOWN, DOC = "more", "less", "signal.md §7.2"
DEMO_GUIDE: dict[str, Guide] = {
    "knobs.level": g(UP, DOWN, DOC),
    "knobs.floor": g(UP, DOWN, DOC),
    "knobs.mode": g(None, None, DOC),
    "knobs.until": g(UP, DOWN, DOC),
    "book.points.*.target": g(UP, DOWN, DOC),
    "trend.ema_fast": g(UP, DOWN, DOC),
}
DEMO = ParamSection(
    "demo", "Demo", DemoParams, _demo_from_flat, DEMO_GUIDE, factor_scopes={"DEMO": "factors"}
)
OTHER = ParamSection("other", "Other", OtherParams, _other_from_flat)
CORE_SEED = REPO_ROOT / "config" / "core" / "params.toml"


def _seeds(tmp_path: Path, demo: str = "", other: str = "") -> dict[str, Path]:
    """Seed files for core (the shipped one), demo and other."""
    files = {"demo": tmp_path / "demo.toml", "other": tmp_path / "other.toml"}
    files["demo"].write_text(demo)
    files["other"].write_text(other)
    return {"core": CORE_SEED, **files}


def _service(
    conn: sqlite3.Connection,
    seeds: Mapping[str, Path],
    sections: tuple[ParamSection, ...] = (DEMO,),
) -> ParameterService:
    """An app with core's section and `sections`; demo and other are both installed."""
    return ParameterService(conn, [CORE_SECTION, *sections], seeds, installed=[DEMO, OTHER])


def _with_level(p: ParameterSet, level: float) -> ParameterSet:
    demo = p.section(DemoParams)
    knobs = demo.knobs.model_copy(update={"level": level})
    return p.with_section("demo", demo.model_copy(update={"knobs": knobs}))


def _stored(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute(
        "SELECT params_json FROM config_versions ORDER BY version DESC LIMIT 1"
    ).fetchone()
    stored: dict[str, Any] = json.loads(row[0])
    return stored


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return connect(tmp_path / "p.sqlite")


@pytest.fixture
def seeds(tmp_path: Path) -> dict[str, Path]:
    return _seeds(tmp_path)


# -- core's section and the set ------------------------------------------------------------


def test_the_shipped_core_file_matches_the_model_defaults() -> None:
    assert load_section(CORE_SECTION, CORE_SEED) == CoreParams()


def test_a_set_gives_each_component_its_own_section() -> None:
    p = ParameterSet({"core": CoreParams(), "demo": DemoParams()}, {"other": {"x": 1}})
    assert p.section(DemoParams) is p.sections["demo"]
    assert p.core is p.sections["core"]
    with pytest.raises(KeyError, match="OtherParams"):
        p.section(OtherParams)
    assert list(p.values()) == ["core", "demo"]  # what the editor sees
    assert p.dump()["other"] == {"x": 1}  # what is stored: the others kept


def test_every_core_field_has_a_guide_and_every_guide_a_field() -> None:
    p = ParameterSet({"core": CoreParams()})
    paths = [f.path.removeprefix("core.") for f in describe(p, [CORE_SECTION])]
    assert [x for x in paths if guide_for(CORE_GUIDE, x) is None] == []
    assert sorted(CORE_GUIDE) == sorted(paths)


def test_the_trend_refuses_a_fast_line_that_is_not_faster() -> None:
    with pytest.raises(ValidationError, match="ema_fast"):
        Trend(ema_fast=21, ema_slow=21)


# -- the editor's schema -------------------------------------------------------------------


def test_each_field_is_described_by_its_path_in_its_section() -> None:
    p = ParameterSet({"core": CoreParams(), "demo": DemoParams()})
    fields = {f.path: f for f in describe(p, [CORE_SECTION, DEMO])}
    level = fields["demo.knobs.level"]
    assert (level.group, level.key, level.label) == ("demo.knobs", "level", "Demo · knobs")
    assert (level.kind, level.gt, level.le, level.help) == (
        "number",
        0,
        1,
        "How high the bar sits.",
    )
    assert (level.higher, level.lower, level.doc) == (UP, DOWN, DOC)
    assert fields["demo.knobs.mode"].choices == ["calm", "quick"]
    assert fields["demo.knobs.until"].kind == "time"
    assert fields["demo.book.points.DEMO.target"].key == "points.DEMO.target"
    assert fields["demo.trend.ema_fast"].kind == "integer"
    assert fields["core.bank.opening_balance"].label == "Shared · bank"
    assert next(iter(fields)).startswith("core.")  # the sections in the app's order


def test_the_switches_are_not_in_the_typed_editor() -> None:
    p = ParameterSet({"demo": DemoParams()})
    assert not [f for f in describe(p, [DEMO]) if f.group == "demo.factors"]


def test_the_default_is_the_seed_value_at_the_same_path() -> None:
    p = _with_level(ParameterSet({"demo": DemoParams()}), 0.6)
    specs = {s.path: s for s in describe(p, [DEMO], {"demo": DemoParams()})}
    assert specs["demo.knobs.level"].default == 0.5
    assert specs["demo.knobs.until"].default == "15:00"
    assert all(s.default is None for s in describe(p, [DEMO]))


def test_a_key_the_seed_lacks_has_no_default() -> None:
    book = Book(points={"DEMO": Points(), "MORE": Points(target=30)})
    p = ParameterSet({"demo": DemoParams(book=book)})
    specs = {s.path: s for s in describe(p, [DEMO], {"demo": DemoParams()})}
    assert specs["demo.book.points.MORE.target"].default is None
    assert specs["demo.book.points.DEMO.target"].default == 40


# -- seed files -----------------------------------------------------------------------------


def test_a_seed_file_reports_bad_values_unknown_keys_and_bad_toml() -> None:
    with pytest.raises(ParameterValidationError) as e:
        parse_section(DEMO, "[knobs]\nlevel = 0.1\nfloor = 0.3\n")
    assert e.value.errors[0]["field"] == "demo.knobs"
    with pytest.raises(ParameterValidationError) as e2:
        parse_section(DEMO, "[knobs]\nlevle = 0.6\n")
    assert e2.value.errors[0]["field"] == "demo.knobs.levle"
    with pytest.raises(ParameterValidationError) as e3:
        parse_section(DEMO, "[knobs\n")
    assert e3.value.errors[0]["field"] == "<toml>"


def test_times_parse_from_strings() -> None:
    p = parse_section(DEMO, '[knobs]\nuntil = "14:30"\n')
    assert isinstance(p, DemoParams)
    assert p.knobs.until == time(14, 30)


# -- the service: loading -------------------------------------------------------------------


def test_an_empty_database_takes_version_one_from_the_files(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    seeds = _seeds(tmp_path, demo="[knobs]\nlevel = 0.6\n")
    svc = _service(conn, seeds)
    loaded = svc.load()
    assert (loaded.version, loaded.tag) == (1, "initial")
    assert svc.params.section(DemoParams).knobs.level == 0.6
    assert svc.params.core == CoreParams()
    assert [(v.version, v.source) for v in svc.versions()] == [(1, "seed")]
    assert list(_stored(conn)) == ["core", "demo"]

    # a file is only the starting point: later edits to it change nothing
    seeds["demo"].write_text("[knobs]\nlevel = 0.7\n")
    again = _service(conn, seeds).load()
    assert (again.version, again.params.section(DemoParams).knobs.level) == (1, 0.6)


def test_a_missing_or_invalid_seed_file_is_reported(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    with pytest.raises(ParameterValidationError):
        _service(conn, {**_seeds(tmp_path), "demo": tmp_path / "nope.toml"}).load()
    with pytest.raises(ParameterValidationError):
        _service(conn, _seeds(tmp_path, demo="[knobs]\nlevel = 7\n")).load()


def test_a_section_the_version_lacks_is_seeded_as_a_version_of_its_own(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    """An app runs on a database another app made: its section is added from its file, and
    the other app's sections are kept as stored."""
    seeds = _seeds(tmp_path, other="[knobs]\nlevel = 0.7\n")
    demo = _service(conn, seeds)
    demo.load()
    demo.save(_with_level(demo.params, 0.6), "demo edit")
    other = _service(conn, seeds, (OTHER,))
    loaded = other.load()
    assert (loaded.version, loaded.tag) == (3, "seed other")
    assert loaded.params.section(OtherParams).knobs.level == 0.7
    assert loaded.params.others["demo"]["knobs"]["level"] == 0.6
    assert other.load().version == 3  # nothing new on the next start


def test_a_save_in_one_app_keeps_the_other_apps_sections(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    demo = _service(conn, seeds, (DEMO, OTHER))
    demo.load()
    demo.save(_with_level(demo.params, 0.6), "both apps' sections")
    other = _service(conn, seeds, (OTHER,))
    other.load()
    knobs = Knobs(level=0.8)
    other.save(other.params.with_section("other", OtherParams(knobs=knobs)), "other edit")
    stored = _stored(conn)
    assert stored["demo"]["knobs"]["level"] == 0.6
    assert stored["other"]["knobs"]["level"] == 0.8
    again = _service(conn, seeds, (DEMO, OTHER)).load()
    assert again.params.section(DemoParams).knobs.level == 0.6


def test_a_flat_version_is_saved_split_with_no_value_changed(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    flat = {
        "knobs": {"level": 0.6},
        "trend": {"ema_fast": 8},
        "factors": {"demo": {"pcr": "off"}},
        "other": {"level": 0.9},
        "bank": {"opening_balance": 1_000_000},
    }
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (1, 'old', 1, 'edit', ?)",
        (json.dumps(flat),),
    )
    loaded = _service(conn, seeds).load()
    assert (loaded.version, loaded.tag) == (2, "split per market")
    demo = loaded.params.section(DemoParams)
    assert (demo.knobs.level, demo.trend.ema_fast) == (0.6, 8)
    assert switched_off(demo.factors) == {"pcr"}
    assert loaded.params.core.bank.opening_balance == 1_000_000
    assert loaded.params.others["other"]["knobs"]["level"] == 0.9  # an installed module's
    assert set(_stored(conn)) == {"core", "demo", "other"}


def test_a_section_the_model_no_longer_accepts_falls_back_to_its_file(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    svc = _service(conn, seeds)
    svc.load()
    bad = {**_stored(conn), "demo": {"knobs": {"gone": 1}}}
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (2, 'from an older build', 1, 'edit', ?)",
        (json.dumps(bad),),
    )
    loaded = _service(conn, seeds).load()
    assert loaded.version == 3
    assert loaded.params.section(DemoParams) == DemoParams()
    assert loaded.tag == "file defaults: v2 demo no longer valid"


# -- the service: saving ---------------------------------------------------------------------


def test_saving_makes_a_new_version_with_the_tag(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    svc = _service(conn, seeds)
    svc.load()
    saved = svc.save(_with_level(svc.params, 0.6), "  higher bar  ")
    assert (saved.version, saved.tag) == (2, "higher bar")
    assert svc.params.section(DemoParams).knobs.level == 0.6
    assert [(v.version, v.tag, v.source) for v in svc.versions()] == [
        (2, "higher bar", "edit"),
        (1, "initial", "seed"),
    ]
    assert _service(conn, seeds).load().version == 2  # and it is what a restart finds


def test_a_save_needs_a_tag_and_a_change(conn: sqlite3.Connection, seeds: dict[str, Path]) -> None:
    svc = _service(conn, seeds)
    svc.load()
    changed = _with_level(svc.params, 0.6)
    for tag in ("", "   ", "x" * 61):
        with pytest.raises(ParameterValidationError) as e:
            svc.save(changed, tag)
        assert e.value.errors[0]["field"] == "tag"
    with pytest.raises(ParameterValidationError) as e2:
        svc.save(svc.params, "same again")
    assert e2.value.errors[0]["field"] == "<params>"
    assert svc.current.version == 1


def test_save_values_validates_by_section_and_keeps_the_set_on_failure(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    svc = _service(conn, seeds)
    svc.load()
    values = svc.params.values()
    values["demo"]["knobs"]["level"] = 0.1  # below the floor
    with pytest.raises(ParameterValidationError) as e:
        svc.save_values(values, "too low")
    assert e.value.errors[0]["field"] == "demo.knobs"
    assert svc.current.version == 1
    with pytest.raises(ParameterValidationError):
        svc.save_values(["not", "by", "section"], "nope")

    values["demo"]["knobs"]["level"] = 0.7
    del values["core"]  # a section left out keeps its values
    saved = svc.save_values(values, "ok")
    assert saved.params.section(DemoParams).knobs.level == 0.7
    assert saved.params.core == CoreParams()


def test_a_factor_flip_is_a_version_of_its_own(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    svc = _service(conn, seeds)
    svc.load()
    off = svc.set_factor("DEMO", "pcr", enabled=False)
    assert (off.version, off.tag) == (2, "Factor DEMO.pcr: off")
    assert switched_off(svc.params.section(DemoParams).factors) == {"pcr"}
    assert svc.set_factor("DEMO", "pcr", enabled=False).version == 2  # nothing to change
    for scope, name in (("NOPE", "pcr"), ("DEMO", "nope")):
        with pytest.raises(ParameterValidationError):
            svc.set_factor(scope, name, enabled=False)


def test_revert_copies_an_old_version_into_a_new_one(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    svc = _service(conn, seeds)
    svc.load()
    svc.save(_with_level(svc.params, 0.6), "higher bar")
    back = svc.revert(1)
    assert (back.version, back.tag) == (3, "Revert to v1")
    assert svc.params.section(DemoParams).knobs.level == 0.5
    newest = svc.versions()[0]
    assert (newest.source, newest.reverted_from) == ("revert", 1)
    assert svc.revert(2, "try the higher bar again").tag == "try the higher bar again"

    with pytest.raises(ParameterValidationError) as e:
        svc.revert(99)
    assert e.value.errors[0]["field"] == "version"
    with pytest.raises(ParameterValidationError):
        svc.revert(4)  # already the values in force


def test_a_flat_version_can_be_reverted_to(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    flat = {"knobs": {"level": 0.6}, "other": {"level": 0.9}}
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (1, 'old', 1, 'edit', ?)",
        (json.dumps(flat),),
    )
    svc = _service(conn, seeds)
    svc.load()  # v2, split
    svc.save(_with_level(svc.params, 0.7), "higher")
    old = svc.get(1)
    assert old is not None
    assert svc.values_of(old)["demo"]["knobs"]["level"] == 0.6  # shown converted
    back = svc.revert(1)
    assert back.params.section(DemoParams).knobs.level == 0.6
    assert back.params.others["other"]["knobs"]["level"] == 0.9  # as it was in force


def _with_balance(p: ParameterSet, balance: float) -> ParameterSet:
    bank = p.core.bank.model_copy(update={"opening_balance": balance})
    return p.with_section("core", p.core.model_copy(update={"bank": bank}))


def test_a_revert_restores_this_apps_markets_and_shared_settings_only_when_asked(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    demo = _service(conn, seeds)
    demo.load()  # v1: core and demo from their files
    other = _service(conn, seeds, (OTHER,))
    other.load()  # v2: other seeded
    other.save(other.params.with_section("other", OtherParams(knobs=Knobs(level=0.8))), "o")
    demo.load()
    demo.save(_with_balance(_with_level(demo.params, 0.6), 1_000_000), "higher, richer")

    back = demo.revert(1)
    assert back.params.section(DemoParams).knobs.level == 0.5  # this app's market
    assert back.params.core.bank.opening_balance == 1_000_000  # shared: not asked
    assert back.params.others["other"]["knobs"]["level"] == 0.8  # another app's: kept
    with pytest.raises(ParameterValidationError) as e:
        demo.revert(1)  # only the shared settings differ, and they were not asked for
    assert e.value.errors[0]["field"] == "<params>"

    both = demo.revert(1, shared=True)
    assert both.params.core.bank.opening_balance == CoreParams().bank.opening_balance
    assert both.params.others["other"]["knobs"]["level"] == 0.8
    assert _stored(conn)["other"]["knobs"]["level"] == 0.8


def test_a_section_the_old_version_lacks_keeps_its_values(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    _service(conn, seeds, (OTHER,)).load()  # v1 holds core and other only
    demo = _service(conn, seeds)
    demo.load()  # v2: demo seeded
    demo.save(_with_balance(_with_level(demo.params, 0.6), 1_000_000), "higher, richer")
    back = demo.revert(1, shared=True)
    assert back.params.core.bank.opening_balance == CoreParams().bank.opening_balance
    assert back.params.section(DemoParams).knobs.level == 0.6


def test_each_version_says_which_sections_it_changed(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    demo = _service(conn, seeds)
    demo.load()
    demo.save(_with_level(demo.params, 0.6), "higher")
    demo.set_factor("DEMO", "pcr", enabled=False)
    demo.save(_with_balance(demo.params, 1_000_000), "richer")
    demo.revert(1, shared=True)
    _service(conn, seeds, (OTHER,)).load()  # seeds other
    assert demo.changes() == {
        1: ["core", "demo"],
        2: ["demo"],
        3: ["demo"],
        4: ["core"],
        5: ["core", "demo"],
        6: ["other"],
    }
    assert (demo.label("demo"), demo.label("core"), demo.label("gone")) == (
        "Demo",
        "Shared",
        "gone",
    )


def test_the_split_of_a_flat_version_changes_nothing(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    flat = {"knobs": {"level": 0.6}, "other": {"level": 0.9}}
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (1, 'old', 1, 'edit', ?)",
        (json.dumps(flat),),
    )
    svc = _service(conn, seeds)
    assert svc.load().tag == "split per market"
    changes = svc.changes()
    assert set(changes[1]) == {"core", "demo", "other"}
    assert changes[2] == []
