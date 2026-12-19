"""The package boundaries (enhancement 77; docs/tdv2.md "Layering").

core <- connectors (upstox, ctrader), and core <- macro <- {nse, bullion}. Markets never
import a connector, connectors never import a market, nse and bullion never import each
other, and core imports none of them. Indicators stay pure: no api, feed or store module
and no connector.

Core knows the markets only through the module seam (`core:modules.py`). `KNOWN` would
list a crossing with the milestone that removes it; it is empty, and a crossing not on it
fails, as does an entry that no longer crosses.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2]
CONNECTORS = frozenset({"upstox", "ctrader"})
MAY_IMPORT: dict[str, frozenset[str]] = {
    "core": frozenset(),
    "upstox": frozenset({"core"}),
    "ctrader": frozenset({"core"}),
    "macro": frozenset({"core"}),
    "nse": frozenset({"core", "macro"}),
    "bullion": frozenset({"core", "macro"}),
}
GENERATED = "upstox/feed/proto"

# (importing module, imported package) -> the milestone that removes the crossing; empty
# since E77.5a took the composition out of core. A new crossing fails.
KNOWN: dict[tuple[str, str], str] = {}


def _modules(pkg: str) -> list[tuple[str, Path]]:
    src = PACKAGES / pkg / "src"
    out = []
    for f in sorted(src.rglob("*.py")):
        if GENERATED in f.as_posix():
            continue
        out.append(
            (".".join(f.relative_to(src).with_suffix("").parts).removesuffix(".__init__"), f)
        )
    return out


def _imports(path: Path) -> set[str]:
    """Every `tradedisha.*` module the file imports, at any depth (functions, TYPE_CHECKING)."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return {n for n in names if n.startswith("tradedisha.")}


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


# the composition points that build core's trade folder (E80); everything else in core, and
# every market, reaches paper trades only through `core:engine/trading.py`
BUILDS_TRADES = {
    "tradedisha.core.main",
    "tradedisha.core.market.session",
    "tradedisha.core.api.ws",
}


def test_only_the_composition_imports_the_trades() -> None:
    found = {
        mod
        for pkg in MAY_IMPORT
        for mod, path in _modules(pkg)
        if not mod.startswith("tradedisha.core.trade")
        and any(n.startswith("tradedisha.core.trade") for n in _imports(path))
    }
    assert found == BUILDS_TRADES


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
