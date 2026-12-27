"""The package boundaries (spec §2.1).

core <- connectors (upstox, ctrader, coinbase), core <- trade, core <- shares, and core <- macro <-
{nse, bullion}. Markets never import a connector, connectors never import a market, nse, shares
and bullion never import each other, nothing imports trade (markets reach it through
`core:engine/trading.py`), and core imports none of them. Indicators stay pure: no api,
feed or store module and no connector.

Core knows the markets only through the module seam (`core:modules.py`). `KNOWN` would
list a crossing with what will remove it; it is empty, and a crossing not on it
fails, as does an entry that no longer crosses.

The app does not know where it runs either (spec §2.4): its code names no cloud, proxy or tunnel.
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

from tradedisha.testsupport.imports import imported, module_name

PACKAGES = Path(__file__).resolve().parents[2]
CONNECTORS = frozenset({"upstox", "ctrader", "coinbase"})
MAY_IMPORT: dict[str, frozenset[str]] = {
    "core": frozenset(),
    "upstox": frozenset({"core"}),
    "ctrader": frozenset({"core"}),
    "coinbase": frozenset({"core"}),
    "trade": frozenset({"core"}),
    "macro": frozenset({"core"}),
    "nse": frozenset({"core", "macro"}),
    "bullion": frozenset({"core", "macro"}),
    "shares": frozenset({"core"}),
}
GENERATED = "upstox/feed/proto"
REPO = PACKAGES.parents[1]
# What an app can be put on or behind: named in docs/deploy.md and a deployment's own files alone
DEPLOYMENT = re.compile(
    r"\b(tailscale|ts\.net|cloudflared?|ngrok|caddy|caddyfile|nginx|traefik|systemd|systemctl"
    r"|terraform|kubernetes|oci|oracle|aws|lightsail|azure|gcp|contabo|hetzner|hostinger"
    r"|digitalocean|linode|vultr|ovh)\b",
    re.IGNORECASE,
)

# An import's name where the distribution that brings it is called something else
DISTRIBUTION = {
    "dotenv": "python-dotenv",
    "pydantic_settings": "pydantic-settings",
    "google": "protobuf",
}
# (importing module, imported package) -> what will remove the crossing. Empty: a new
# crossing fails.
KNOWN: dict[tuple[str, str], str] = {}


def _modules(pkg: str) -> list[tuple[str, Path]]:
    files = sorted((PACKAGES / pkg / "src").rglob("*.py"))
    return [
        (name, f)
        for f in files
        if (name := module_name(f.as_posix())) and GENERATED not in f.as_posix()
    ]


def _imports(path: Path) -> set[str]:
    """Every `tradedisha.*` name the file imports, at any depth (functions, TYPE_CHECKING)."""
    return {n for n in imported(path) if n.startswith("tradedisha.")}


def _crossings() -> set[tuple[str, str]]:
    found = set()
    for pkg, allowed in MAY_IMPORT.items():
        for mod, path in _modules(pkg):
            for name in _imports(path):
                target = name.split(".")[1]
                if target not in (pkg, *allowed):
                    found.add((mod, target))
    return found


def test_every_package_is_checked() -> None:
    on_disk = {p.name for p in PACKAGES.iterdir() if (p / "src" / "tradedisha").is_dir()}
    assert on_disk == {*MAY_IMPORT, "testsupport"}  # testsupport is development only


def _declared(pkg: str) -> set[str]:
    """The distributions a package's pyproject.toml asks for, the suite's own left out."""
    project = tomllib.loads((PACKAGES / pkg / "pyproject.toml").read_text(encoding="utf-8"))
    names = {re.split(r"[\[<>=!~ ]", d, maxsplit=1)[0] for d in project["project"]["dependencies"]}
    return {n for n in names if not n.startswith("tradedisha-")}


def _used(pkg: str) -> set[str]:
    """The distributions a package's code imports, its generated code too: not Python's own, not
    the suite's."""
    files = (PACKAGES / pkg / "src").rglob("*.py")
    tops = {n.split(".")[0] for path in files for n in imported(path)}
    outside = tops - sys.stdlib_module_names - {"tradedisha", "__future__"}
    return {DISTRIBUTION.get(n, n) for n in outside}


def test_every_package_declares_what_it_imports_and_no_more() -> None:
    """A package installed alone (an app's bundle, an app gate) has what its code needs, and asks
    for nothing its code does not use."""
    wrong = {
        pkg: (sorted(_used(pkg) - _declared(pkg)), sorted(_declared(pkg) - _used(pkg)))
        for pkg in (*MAY_IMPORT, "testsupport")
        if _used(pkg) != _declared(pkg)
    }
    assert wrong == {}  # package: (imported and not declared, declared and not imported)


def test_no_crossing_outside_the_known_list() -> None:
    assert sorted(_crossings() - KNOWN.keys()) == []


def test_the_known_list_only_shrinks() -> None:
    """An entry whose crossing is gone must leave the list."""
    assert sorted(KNOWN.keys() - _crossings()) == []


def test_indicators_are_pure() -> None:
    bad = []
    for pkg in MAY_IMPORT:
        for mod, path in _modules(pkg):
            if ".indicators" not in mod:
                continue
            for name in _imports(path):
                parts = name.split(".")
                if parts[1] in CONNECTORS or (
                    len(parts) > 2 and parts[2] in ("api", "feed", "store")
                ):
                    bad.append((mod, name))
    assert bad == []


def _app_files() -> list[Path]:
    """The app as a bundle holds it: the packages' and apps' code, the page's, and what builds the
    bundle and its `run.sh`. Tests may name what they stand in for."""
    backend = [*PACKAGES.glob("*/src"), *(REPO / "backend/apps").glob("*/src")]
    python = [f for src in backend for f in src.rglob("*.py")]
    page = [f for f in (REPO / "frontend/src").rglob("*.ts*") if ".test." not in f.name]
    return [*python, *page, REPO / "scripts/build.sh"]


def test_the_app_names_nothing_it_is_deployed_on() -> None:
    files = _app_files()
    assert {f.suffix for f in files} == {".py", ".ts", ".tsx", ".sh"}
    named = {
        f"{f.relative_to(REPO)}: {m[0]}" for f in files if (m := DEPLOYMENT.search(f.read_text()))
    }
    assert sorted(named) == []


def test_the_scan_catches_a_deployment_by_name() -> None:
    for text in ('if host.endswith(".ts.net"):', "# behind Caddy", "OCI = True"):
        assert DEPLOYMENT.search(text), text
    for text in ("f.events.net", "social", "laws"):
        assert not DEPLOYMENT.search(text), text
