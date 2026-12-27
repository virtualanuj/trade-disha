"""Each app's settings are its packages' keys: layered `.env`, unread keys, `.env.example`."""

from __future__ import annotations

from pathlib import Path

import pytest

from tradedisha.bullion.config import BullionSettings
from tradedisha.core.appsettings import (
    as_app,
    env_example,
    load_settings,
    settings_class,
    unread_keys,
)
from tradedisha.core.config import REPO_ROOT, settings_as
from tradedisha.macro.config import MacroSettings
from tradedisha.nse.config import NseSettings
from tradedisha.testsupport.settings import FullSettings
from tradedisha.upstox.config import UpstoxSettings


def test_each_app_has_its_packages_keys_and_no_others() -> None:
    full = settings_class("full")
    assert full.model_fields.keys() == FullSettings.model_fields.keys()
    bullion = settings_class("bullion")
    # mro, not issubclass: mypy cannot see one class built from both models
    assert BullionSettings in bullion.__mro__
    assert UpstoxSettings in bullion.__mro__
    assert NseSettings not in bullion.__mro__
    assert {"indices", "derivatives_close", "market_open"}.isdisjoint(bullion.model_fields)
    nse = settings_class("nse")
    assert NseSettings in nse.__mro__
    assert MacroSettings in nse.__mro__
    assert "us_events_file" not in nse.model_fields
    assert "ctrader_host" not in nse.model_fields  # the NSE app opens no cTrader


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("TRADEDISHA_HOME", str(tmp_path))
    return tmp_path


def test_env_files_layer_and_the_environment_wins(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (home / ".env").write_text("TRADEDISHA_APP=bullion\nTRADEDISHA_BIND_PORT=8100\n")
    (home / ".env.bullion").write_text("TRADEDISHA_BIND_PORT=8200\n")
    s = load_settings()
    assert isinstance(s, BullionSettings)
    assert (s.app, s.bind_port) == ("bullion", 8200)  # the app's file over the shared one
    assert s.db_path == home / "data" / "tradedisha.sqlite"
    monkeypatch.setenv("TRADEDISHA_BIND_PORT", "8300")
    assert load_settings().bind_port == 8300


def test_unread_keys_tell_typos_from_other_apps_keys(home: Path) -> None:
    (home / ".env").write_text(
        'TRADEDISHA_APP=bullion\nTRADEDISHA_STRKE_WINDOW=4\nTRADEDISHA_INDICES=["NIFTY"]\n'
        "TRADEDISHA_MCX_CLOSE=23:55\n"
    )
    typos, others = unread_keys(load_settings())
    assert "TRADEDISHA_STRKE_WINDOW" in typos
    assert "TRADEDISHA_INDICES" in others
    assert "TRADEDISHA_MCX_CLOSE" not in typos + others


def test_a_tool_runs_as_another_app_with_the_same_values(tmp_path: Path) -> None:
    full = FullSettings(
        _env_file=None, home=tmp_path, feed_live_max_tick_age_ms=3, us_events_file=Path("x")
    )
    nse = as_app(full, "nse")
    assert NseSettings in type(nse).__mro__
    assert BullionSettings not in type(nse).__mro__
    own = settings_as(nse, NseSettings)
    assert (own.app, own.feed_live_max_tick_age_ms, own.db_path) == ("nse", 3, full.db_path)


def test_the_env_example_is_current() -> None:
    """`make env-example` writes it."""
    assert (REPO_ROOT / ".env.example").read_text() == env_example("full")
