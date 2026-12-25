"""The package boundaries (spec §2.1).

core <- connectors (upstox, ctrader, coinbase), core <- trade, core <- shares, and core <- macro <-
{nse, bullion}. Markets never import a connector, connectors never import a market, nse, shares
and bullion never import each other, nothing imports trade (markets reach it through
`core:engine/trading.py`), and core imports none of them. Indicators stay pure: no api,
feed or store module and no connector.

Core knows the markets only through the module seam (`core:modules.py`). `KNOWN` would
list a crossing with what will remove it; it is empty, and a crossing not on it
fails, as does an entry that no longer crosses.
"""

from __future__ import annotations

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
