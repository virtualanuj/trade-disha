"""Factor switches in the versioned config (Milestone E16, replacing E15's separate store)."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from tradedisha.bullion.engine.bias import run_bullion_indicators
from tradedisha.bullion.indicators.futures import book_imbalance, futures_oi_buildup, net_volume
from tradedisha.bullion.indicators.metals import peer_metal, world_bullion_indicators
from tradedisha.bullion.indicators.options import bullion_option_indicators
from tradedisha.bullion.parameters import BULLION_SECTION, BullionFactors, BullionParams
from tradedisha.core.api.analysis import BiasOut
from tradedisha.core.config import REPO_ROOT
from tradedisha.core.parameters import ParameterService, ParameterValidationError
from tradedisha.core.parameters.model import CORE_SECTION, switched_off
from tradedisha.core.parameters.schema import describe
from tradedisha.core.parameters.service import validate_section
from tradedisha.core.store.db import MIGRATIONS_DIR, connect
from tradedisha.macro.indicators.votes import bullion_macro_indicators, index_macro_indicators
from tradedisha.nse.engine.bias import run_indicators
from tradedisha.nse.indicators.gift import gift_gap
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import SPEC, build_synthetic_master
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.parameters import NSE_SECTION, NiftyFactors, NseParams
from tradedisha.testsupport.app import app_state, nse_of
from tradedisha.testsupport.params import app_parameters, full_params
from tradedisha.testsupport.settings import FullSettings

SHIPPED_NSE = REPO_ROOT / "config" / "nse" / "params.toml"
SHIPPED_BULLION = REPO_ROOT / "config" / "bullion" / "params.toml"
CONTRACTS = ("GOLD", "GOLDM", "SILVER", "SILVERM")


# -- the model -----------------------------------------------------------------------


def test_every_factor_is_on_by_default_and_a_section_without_switches_loads_all_on() -> None:
    nse, bullion = NseParams(), BullionParams()
    assert switched_off(nse.factors) == frozenset()
    for contract in CONTRACTS:
        assert bullion.factors.off_for(contract) == frozenset()
    for model, p in ((NseParams, nse), (BullionParams, bullion)):
        stored = p.model_dump(mode="json")
        del stored["factors"]
        assert model.model_validate(stored) == p


def test_each_contract_reads_its_own_switches() -> None:
    nse = NseParams.model_validate({"factors": {"crude": "off", "gift_nifty": "off"}})
    assert switched_off(nse.factors) == {"crude", "gift_nifty"}
    b = BullionParams.model_validate({"factors": {"gold": {"peer_metal": "off"}}})
    assert b.factors.off_for("GOLD") == {"peer_metal"}
    assert b.factors.off_for("SILVER") == frozenset()
    assert b.factors.off_for("FINNIFTY") == frozenset()


def test_a_switch_is_on_or_off_and_names_are_checked() -> None:
    with pytest.raises(ValidationError):
        NseParams.model_validate({"factors": {"crude": "maybe"}})
    with pytest.raises(ValidationError):
        NseParams.model_validate({"factors": {"no_such_factor": "off"}})
    with pytest.raises(ValidationError):
        BullionParams.model_validate({"factors": {"finnifty": {"pcr": "off"}}})


def _converted(flat: dict[str, Any]) -> tuple[NseParams, BullionParams]:
    """A version saved before the sections, as each market's section reads it."""
    nse = validate_section(NSE_SECTION, NSE_SECTION.from_flat(flat))
    bullion = validate_section(BULLION_SECTION, BULLION_SECTION.from_flat(flat))
    assert isinstance(nse, NseParams)
    assert isinstance(bullion, BullionParams)
    return nse, bullion


def test_a_version_saved_with_bank_nifty_switches_still_loads() -> None:
    flat = {"factors": {"nifty": {"pcr": "off"}, "banknifty": {"pcr": "off"}}}  # removed in E61
    nse, bullion = _converted(flat)
    assert switched_off(nse.factors) == {"pcr"}
    assert bullion == BullionParams()


def test_a_version_saved_with_the_us_votes_still_loads() -> None:
    """E66 removed Alpaca: its four switches and five macro tunables are retired."""
    flat = {
        "factors": {"gold": {"us_metal": "off", "us_dollar": "on", "us_miners": "on"}},
        "macro": {"us_window_minutes": 20, "us_metal_full_pct": 0.5},
    }
    assert _converted(flat) == (NseParams(), BullionParams())


def _index_names(index: str) -> set[str]:
    master = build_synthetic_master(date(2026, 11, 12))
    spot = float(SPEC[index]["base"])
    r = resolve_index(master, index, date(2026, 11, 12), spot, strike_window=3)
    p = NseParams()
    names = {x.name for x in run_indicators([], [], None, ChainState.from_resolved(r), p)}
    names |= {x.name for x in index_macro_indicators({}, p.macro)}
    if index == "NIFTY":
        names.add(gift_gap(None, 1, p.macro).name)
    return names


def _bullion_names() -> set[str]:
    p = BullionParams()
    out = run_bullion_indicators([], p)
    out += [futures_oi_buildup([], p.bullion), net_volume([], p.bullion)]
    out += [book_imbalance([], p.bullion), peer_metal("SILVER", [])]
    out += bullion_macro_indicators({}, p.macro)
    out += world_bullion_indicators(None, "XAUUSD", p.bullion)  # E65
    out += bullion_option_indicators([], p.bullion)  # E53
    return {x.name for x in out}


def test_every_factor_the_engines_emit_has_a_switch_and_no_switch_is_spare() -> None:
    assert _index_names("NIFTY") == set(NiftyFactors.model_fields)
    assert _bullion_names() == set(BullionFactors.model_fields)


def test_the_shipped_files_seed_every_switch_on() -> None:
    assert "[factors]" in SHIPPED_NSE.read_text()
    text = SHIPPED_BULLION.read_text()
    assert all(f"[factors.{c.lower()}]" in text for c in CONTRACTS)


def test_the_typed_editor_has_no_factor_fields() -> None:
    sections = [CORE_SECTION, NSE_SECTION, BULLION_SECTION]
    assert not [f for f in describe(full_params(), sections) if f.group.endswith(".factors")]


# -- one flip, one version -------------------------------------------------------------


@pytest.fixture
def svc(tmp_path: Path) -> ParameterService:
    s = app_parameters(connect(tmp_path / "p.sqlite"), FullSettings(_env_file=None))
    s.load()
    return s


def test_a_flip_saves_one_version_with_a_fixed_tag(svc: ParameterService) -> None:
    off = svc.set_factor("NIFTY", "pcr", enabled=False)
    assert (off.version, off.tag) == (2, "Factor NIFTY.pcr: off")
    assert switched_off(svc.params.section(NseParams).factors) == {"pcr"}
    assert svc.params.section(BullionParams).factors.off_for("GOLD") == frozenset()
    same = svc.set_factor("NIFTY", "pcr", enabled=False)  # nothing to change: no version
    assert same.version == 2
    on = svc.set_factor("NIFTY", "pcr", enabled=True)
    assert (on.version, on.tag) == (3, "Factor NIFTY.pcr: on")
    assert svc.set_factor("GOLD", "peer_metal", enabled=False).tag == (
        "Factor GOLD.peer_metal: off"
    )
    gold = svc.params.section(BullionParams).factors
    assert (gold.off_for("GOLD"), gold.off_for("GOLDM")) == (frozenset({"peer_metal"}), frozenset())


@pytest.mark.parametrize(("scope", "name"), [("FINNIFTY", "pcr"), ("GOLD", "gift_nifty")])
def test_a_flip_of_an_unknown_factor_is_refused(
    svc: ParameterService, scope: str, name: str
) -> None:
    with pytest.raises(ParameterValidationError):
        svc.set_factor(scope, name, enabled=False)
    assert svc.current.version == 1


def test_a_typed_save_keeps_the_switches_in_force(svc: ParameterService) -> None:
    svc.set_factor("NIFTY", "crude", enabled=False)
    values = svc.params.values()
    del values["nse"]["factors"]  # the typed editor has no factor fields
    values["nse"]["bias"]["entry_threshold"] = 0.6
    saved = svc.save_values(values, "higher bar")
    assert saved.params.section(NseParams).bias.entry_threshold == 0.6
    assert switched_off(svc.params.section(NseParams).factors) == {"crude"}  # not reset


# -- over the API and into the bias ----------------------------------------------------


def test_the_api_flips_a_factor_and_announces_the_version(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        ws.receive_text()  # hello
        r = client.put("/api/parameters/factors/NIFTY/ema_cross", json={"enabled": False})
        assert r.status_code == 200
        assert (r.json()["version"], r.json()["tag"]) == (2, "Factor NIFTY.ema_cross: off")
        assert r.json()["params"]["nse"]["factors"]["ema_cross"] == "off"
        for _ in range(2000):  # frames queued before it (ticks, chains) come first
            frame = json.loads(ws.receive_text())
            if frame["type"] == "parameters":
                break
        else:
            raise AssertionError("no parameters frame")
    assert frame["payload"]["version"] == 2
    td = app_state(client)
    assert switched_off(td.session.params().section(NseParams).factors) == {"ema_cross"}


def test_the_api_refuses_an_unknown_scope_or_factor(client: TestClient) -> None:
    put = client.put
    unknown = put("/api/parameters/factors/FINNIFTY/pcr", json={"enabled": False})
    assert unknown.status_code == 422
    assert unknown.json()["detail"] == [
        {"field": "factors", "message": "FINNIFTY is not a market of this app"}
    ]
    bad = put("/api/parameters/factors/GOLD/gift_nifty", json={"enabled": False})
    assert bad.status_code == 422
    assert bad.json()["detail"] == [
        {"field": "factors", "message": "GOLD has no factor gift_nifty"}
    ]
    assert client.get("/api/parameters").json()["version"] == 1


def test_the_next_bias_leaves_out_a_factor_switched_off(client: TestClient) -> None:
    client.put("/api/parameters/factors/NIFTY/pcr", json={"enabled": False})
    td = app_state(client)
    engine = nse_of(td.session).bias
    assert engine is not None
    engine.evaluate("NIFTY", 0)
    nifty = {c.result.name: c for c in engine.latest["NIFTY"].bias.contributions}
    assert (nifty["pcr"].enabled, nifty["pcr"].weight) == (False, 0.0)
    assert nifty["ema_cross"].enabled


def test_the_old_switch_store_is_cleared(tmp_path: Path) -> None:
    db = tmp_path / "old.sqlite"
    conn = sqlite3.connect(db)
    for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql"))[:13]:  # a database at version 13
        conn.executescript(sql_file.read_text())
    conn.execute("INSERT INTO app_state VALUES ('factors_off', '{\"NIFTY\":[\"pcr\"]}')")
    conn.execute("PRAGMA user_version = 13")
    conn.commit()
    conn.close()
    migrated = connect(db)
    assert migrated.execute("SELECT COUNT(*) FROM app_state").fetchone()[0] == 0


def test_a_breakdown_stored_before_switches_existed_reads_as_on() -> None:
    old = {"name": "pcr", "group": "oi", "score": 0.1, "note": "", "quality": "ok", "value": {}}
    b = BiasOut.model_validate(
        {
            "index": "NIFTY",
            "minute_ts": 0,
            "bias": 0.0,
            "label": "Neutral",
            "strength": 0,
            "is_expiry_day": False,
            "group_scores": {},
            "group_weights": {},
            "indicators": [{**old, "weight": 0.1, "contribution": 0.01}],
        }
    )
    assert b.indicators[0].enabled is True
