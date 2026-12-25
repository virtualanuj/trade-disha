"""The app gates' setup (spec §29): what each lean app leaves out, and the mypy settings its
gate writes, which must never put a left-out package's source in reach."""

from __future__ import annotations

import configparser
from collections.abc import Sequence

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.testsupport import gate
from tradedisha.testsupport.apps import depends_on, left_out, other_apps
from tradedisha.testsupport.gate import mypy_config, starts

SUPPORT = "packages/testsupport/src/tradedisha/testsupport"


def test_each_lean_app_leaves_out_the_other_markets_packages() -> None:
    assert left_out("bullion") == {"nse", "shares"}
    assert left_out("nse") == {"shares", "bullion", "ctrader", "coinbase"}
    assert left_out("shares") == {"nse", "macro", "bullion", "ctrader", "coinbase"}
    assert left_out("full") == set()


def test_a_gate_sees_the_other_apps_installed() -> None:
    assert other_apps("nse,shares") == {"full", "bullion"}  # this environment has every app


@pytest.mark.parametrize("app", ["nse", "shares", "bullion"])
def test_a_gates_mypy_sees_only_the_apps_own_sources(app: str) -> None:
    ini = configparser.ConfigParser()
    ini.read_string(mypy_config(app, sorted(depends_on(app))))
    mypy = ini["mypy"]
    assert mypy["strict"] == "true"
    assert mypy["plugins"] == "pydantic.mypy"
    path = set(mypy["mypy_path"].split(","))
    files = set(mypy["files"].split(","))
    for p in left_out(app):
        assert not any(f"packages/{p}/" in entry for entry in path | files)
    for p in depends_on(app):
        assert f"packages/{p}/src" in path
        assert f"packages/{p}/src" in files
    assert f"apps/{app}" in files
    assert mypy["cache_dir"] == f".mypy_cache-{app}"
    assert ini["mypy-tradedisha.upstox.feed.proto.*"]["ignore_errors"] == "true"


def test_a_gate_checks_the_helpers_its_tests_reach_and_no_others() -> None:
    def support(app: str) -> set[str]:
        ini = configparser.ConfigParser()
        ini.read_string(mypy_config(app, sorted(depends_on(app))))
        files = ini["mypy"]["files"].split(",")
        return {f.removeprefix(f"{SUPPORT}/") for f in files if f.startswith(SUPPORT)}

    assert {"app.py", "bullion.py", "macro.py"} <= support("bullion")
    assert not {"nse.py", "paper.py", "signals.py", "settings.py"} & support("bullion")
    assert {"app.py", "nse.py"} <= support("nse")
    assert not {"bullion.py", "ctrader.py", "coinbase.py", "settings.py"} & support("nse")
    assert {"app.py", "shares.py"} <= support("shares")
    assert not {"nse.py", "macro.py", "bullion.py", "settings.py"} & support("shares")


def test_the_gate_of_a_list_covers_every_app_in_it() -> None:
    ini = configparser.ConfigParser()
    ini.read_string(mypy_config("nse,bullion", sorted(depends_on("nse,bullion"))))
    mypy = ini["mypy"]
    assert {"apps/nse", "apps/bullion"} <= set(mypy["files"].split(","))
    assert {"apps/nse/src", "apps/bullion/src"} <= set(mypy["mypy_path"].split(","))
    assert mypy["cache_dir"] == ".mypy_cache-nse-bullion"


@pytest.mark.parametrize(
    ("app", "steps"),
    [
        ("nse", ["mypy", "collect", "apps/nse/tests/test_nse_smoke.py"]),
        ("nse,shares", ["mypy", "collect", "start nse,shares"]),
    ],
)
def test_a_gate_runs_only_what_its_own_environment_can_show(
    monkeypatch: pytest.MonkeyPatch, app: str, steps: list[str]
) -> None:
    """The full run has every test already: a gate adds what a left-out package would break."""
    ran = []

    def run(step: str, args: Sequence[str], *, brief: bool = False) -> bool:
        ran.append(args[-1] if step == "smoke test" else step)
        return True

    def start(name: str) -> bool:
        ran.append(f"start {name}")
        return True

    monkeypatch.setattr(gate, "run", run)
    monkeypatch.setattr(gate, "starts", start)
    monkeypatch.setattr(gate, "installed", lambda _: False)
    monkeypatch.setattr(gate, "other_apps", lambda _: set())
    assert gate.gate(app)
    assert ran == steps


def test_a_list_starts_with_its_apps_packages() -> None:
    assert starts("nse,bullion")


def test_make_check_runs_each_apps_gate_and_the_lists() -> None:
    check = (REPO_ROOT / "scripts" / "check.sh").read_text(encoding="utf-8")
    assert "for app in nse shares bullion nse,shares;" in check
    assert "scripts/app-gate.sh" in check
