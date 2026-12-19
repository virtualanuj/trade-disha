"""Versions saved while the hints and the bank were in core's section (spec §3.2): they are
read as the `trade` section, saved so once, and lose no value, whether or not the app has
trades or the trade package is installed. The trade section here is a stand-in: core knows
only its name and its groups (`model.py:MOVED_FROM_CORE`)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field

from tradedisha.core.parameters import ParameterService, ParameterSet, ParameterValidationError
from tradedisha.core.parameters.model import CORE_SECTION, CoreParams, ParamSection
from tradedisha.core.store.db import connect


class Hints(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stop_share: float = Field(0.6, gt=0, le=1)


class Bank(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opening_balance: float = Field(2_500_000.0, gt=0)


class TradeLike(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hints: Hints = Field(default_factory=Hints)
    bank: Bank = Field(default_factory=Bank)


class MarketLike(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: float = Field(0.5, gt=0)


def _groups(*names: str) -> Any:  # noqa: ANN401 -- a section's `from_flat`
    return lambda flat: {k: flat[k] for k in names if k in flat}


TRADE = ParamSection("trade", "Trades", TradeLike, _groups("hints", "bank"), shared=True)
MARKET = ParamSection("market", "Market", MarketLike, _groups("level"))

OLD: dict[str, Any] = {
    "core": {
        "hints": {"stop_share": 0.7},
        "bank": {"opening_balance": 1_000_000.0},
        "news": {"poll_seconds": 900},
    },
    "market": {"level": 0.6},
}
MOVED = {"hints": {"stop_share": 0.7}, "bank": {"opening_balance": 1_000_000.0}}


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return connect(tmp_path / "p.sqlite")


@pytest.fixture
def seeds(tmp_path: Path) -> dict[str, Path]:
    files = {n: tmp_path / f"{n}.toml" for n in ("core", "trade", "market")}
    files["core"].write_text("[news]\npoll_seconds = 180\n")
    files["trade"].write_text("[bank]\nopening_balance = 2500000.0\n")
    files["market"].write_text("level = 0.5\n")
    return files


def _store(conn: sqlite3.Connection, *versions: Mapping[str, Any]) -> None:
    for n, values in enumerate(versions, start=1):
        conn.execute(
            "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
            " VALUES (?, 'old', 1, 'edit', ?)",
            (n, json.dumps(values)),
        )


def _stored(conn: sqlite3.Connection, version: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT params_json FROM config_versions WHERE version = ?", (version,)
    ).fetchone()
    out: dict[str, Any] = json.loads(row[0])
    return out


def _with_trades(conn: sqlite3.Connection, seeds: Mapping[str, Path]) -> ParameterService:
    return ParameterService(conn, [CORE_SECTION, MARKET, TRADE], seeds, installed=[MARKET, TRADE])


def _without(
    conn: sqlite3.Connection, seeds: Mapping[str, Path], *, installed: bool = False
) -> ParameterService:
    """An app without trades; `installed`: the trade package is there for another app."""
    more = [TRADE] if installed else []
    return ParameterService(conn, [CORE_SECTION, MARKET], seeds, installed=[MARKET, *more])


def test_the_groups_move_out_of_core_as_one_new_version(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    _store(conn, OLD)
    loaded = _with_trades(conn, seeds).load()
    assert (loaded.version, loaded.tag) == (2, "trade split out")
    assert loaded.params.section(TradeLike).model_dump() == MOVED
    assert loaded.params.core.news.poll_seconds == 900
    assert _stored(conn, 2) == {
        "core": {"news": {"poll_seconds": 900}},
        "market": {"level": 0.6},
        "trade": MOVED,
    }
    assert _stored(conn, 1) == OLD  # an old version is never rewritten
    assert _with_trades(conn, seeds).load().version == 2  # once


@pytest.mark.parametrize("installed", [False, True])
def test_an_app_without_trades_keeps_the_values_for_the_others(
    conn: sqlite3.Connection, seeds: dict[str, Path], installed: bool
) -> None:
    _store(conn, OLD)
    svc = _without(conn, seeds, installed=installed)
    loaded = svc.load()
    assert (loaded.version, loaded.tag) == (2, "trade split out")
    assert list(loaded.params.values()) == ["core", "market"]  # not this app's to edit
    assert loaded.params.others["trade"] == MOVED
    svc.save(loaded.params.with_section("market", MarketLike(level=0.8)), "edit")
    with_trades = _with_trades(conn, seeds).load()
    assert with_trades.version == 3  # nothing to add or convert
    assert with_trades.params.section(TradeLike).model_dump() == MOVED


@pytest.mark.parametrize("installed", [False, True])
def test_a_flat_version_gives_trade_its_groups(
    conn: sqlite3.Connection, seeds: dict[str, Path], installed: bool
) -> None:
    flat = {"level": 0.6, "bank": {"opening_balance": 1_000_000.0}, "news": {"poll_seconds": 900}}
    _store(conn, flat)
    loaded = _without(conn, seeds, installed=installed).load()
    assert (loaded.version, loaded.tag) == (2, "split per market")
    again = _with_trades(conn, seeds).load()
    assert again.version == 2
    assert again.params.section(TradeLike).bank.opening_balance == 1_000_000
    assert again.params.core.news.poll_seconds == 900


def test_a_version_with_both_keeps_trades_own(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    """An older build that ran on a split database wrote its defaults back into core and kept
    the trade section as stored: the trade section is the one that was edited."""
    both = {**OLD, "trade": {"hints": {"stop_share": 0.8}, "bank": {"opening_balance": 5.0}}}
    _store(conn, both)
    svc = _with_trades(conn, seeds)
    trade = svc.load().params.section(TradeLike)
    assert (trade.hints.stop_share, trade.bank.opening_balance) == (0.8, 5.0)
    assert svc.load().version == 2


def test_the_move_itself_changes_nothing(conn: sqlite3.Connection, seeds: dict[str, Path]) -> None:
    richer = {**OLD, "core": {**OLD["core"], "bank": {"opening_balance": 3_000_000.0}}}
    _store(conn, OLD, richer)
    svc = _with_trades(conn, seeds)
    svc.load()
    changes = svc.changes()
    assert set(changes[1]) == {"core", "market", "trade"}
    assert changes[2] == ["trade"]  # an old edit of the bank is shown as the trades'
    assert changes[3] == []


def test_a_revert_to_before_the_move_leaves_the_bank_alone_unless_asked(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    _store(conn, OLD)
    svc = _with_trades(conn, seeds)
    svc.load()
    new = svc.params.with_section("market", MarketLike(level=0.9))
    svc.save(new.with_section("trade", TradeLike()), "edit")

    back = svc.revert(1)
    assert back.params.section(MarketLike).level == 0.6
    assert back.params.section(TradeLike) == TradeLike()  # shared: not asked
    both = svc.revert(1, shared=True)
    assert both.params.section(TradeLike).model_dump() == MOVED
    assert both.params.core.news.poll_seconds == 900


def test_a_home_made_before_the_move_seeds_trade_from_cores_file(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    seeds["trade"].unlink()
    seeds["core"].write_text("[bank]\nopening_balance = 7.0\n[news]\npoll_seconds = 60\n")
    loaded = _with_trades(conn, seeds).load()
    assert loaded.tag == "initial"
    assert loaded.params.section(TradeLike).bank.opening_balance == 7.0
    assert loaded.params.core.news.poll_seconds == 60


def test_trades_own_file_wins_over_cores_old_groups(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    seeds["core"].write_text("[bank]\nopening_balance = 7.0\n")
    assert _with_trades(conn, seeds).load().params.section(TradeLike) == TradeLike()


def test_no_file_for_trade_at_all_is_reported(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    seeds["trade"].unlink()
    with pytest.raises(ParameterValidationError) as e:
        _with_trades(conn, seeds).load()
    assert "trade.toml does not exist" in e.value.errors[0]["message"]


def test_a_typo_in_cores_file_is_still_an_error(
    conn: sqlite3.Connection, seeds: dict[str, Path]
) -> None:
    seeds["core"].write_text("[bnak]\nopening_balance = 7.0\n")
    with pytest.raises(ParameterValidationError) as e:
        _with_trades(conn, seeds).load()
    assert e.value.errors[0]["field"] == "core.bnak"


def test_core_alone_holds_the_headlines() -> None:
    assert list(ParameterSet({"core": CoreParams()}).values()["core"]) == ["news"]
