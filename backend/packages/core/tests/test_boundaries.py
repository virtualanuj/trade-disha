"""The package boundaries (enhancement 77; docs/tdv2.md "Layering").

core <- connectors (upstox, ctrader), and core <- macro <- {nse, bullion}. Markets never
import a connector, connectors never import a market, nse and bullion never import each
other, and core imports none of them. Indicators stay pure: no api, feed or store module
and no connector.

The crossings that exist today are listed in `KNOWN`, each with the milestone that
removes it. A crossing not on the list fails, and so does an entry that no longer
crosses, so the list only shrinks.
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
COMPOSITION = "E77.5: the composition leaves core (module seam, Session split)"
CONNECTIONS = "E77.4: markets reach Upstox and cTrader through core's capability protocols"

# (importing module, imported package) -> the milestone that removes the crossing
KNOWN: dict[tuple[str, str], str] = {
    ("tradedisha.core.main", "upstox"): COMPOSITION,
    ("tradedisha.core.main", "ctrader"): COMPOSITION,
    ("tradedisha.core.main", "nse"): COMPOSITION,
    ("tradedisha.core.main", "bullion"): COMPOSITION,
    ("tradedisha.core.app_state", "upstox"): COMPOSITION,
    ("tradedisha.core.app_state", "ctrader"): COMPOSITION,
    ("tradedisha.core.market.session", "upstox"): COMPOSITION,
    ("tradedisha.core.market.session", "ctrader"): COMPOSITION,
    ("tradedisha.core.market.session", "macro"): COMPOSITION,
    ("tradedisha.core.market.session", "nse"): COMPOSITION,
    ("tradedisha.core.market.session", "bullion"): COMPOSITION,
    ("tradedisha.core.api.ws", "nse"): COMPOSITION,
    ("tradedisha.core.api.ws", "bullion"): COMPOSITION,
    ("tradedisha.core.api.raw", "nse"): COMPOSITION,
    ("tradedisha.core.api.trade_path", "bullion"): COMPOSITION,
    ("tradedisha.core.api.trade_path", "ctrader"): COMPOSITION,
    ("tradedisha.nse.tools.research", "bullion"): COMPOSITION,
    ("tradedisha.nse.api.stats", "bullion"): COMPOSITION,
    ("tradedisha.core.market.news", "upstox"): CONNECTIONS,
    ("tradedisha.core.market.gap_backfill", "upstox"): CONNECTIONS,
    ("tradedisha.upstox.instruments.master", "nse"): CONNECTIONS,
    ("tradedisha.upstox.market.backfill", "nse"): CONNECTIONS,
    ("tradedisha.macro.market.tracker", "upstox"): CONNECTIONS,
    ("tradedisha.nse.market.etfs", "upstox"): CONNECTIONS,
    ("tradedisha.nse.market.gift", "upstox"): CONNECTIONS,
    ("tradedisha.nse.research.pull", "upstox"): CONNECTIONS,
    ("tradedisha.nse.tools.research", "upstox"): CONNECTIONS,
    ("tradedisha.bullion.market.tracker", "upstox"): CONNECTIONS,
    ("tradedisha.bullion.market.world", "ctrader"): CONNECTIONS,
}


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
