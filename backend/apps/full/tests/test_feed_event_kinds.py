"""Every feed event kind the code writes is declared by one package (spec §12)."""

from __future__ import annotations

import re
from pathlib import Path

from tradedisha.core.modules import event_kinds

PACKAGES = Path(__file__).resolve().parents[3] / "packages"
# a write's kind: `.write(epoch_ms_now(), "kind", ...)`, across lines
WRITTEN = re.compile(r"\.write\(\s*epoch_ms_now\(\),\s*\"([a-z_]+)\"")
# a market's outages, written by its gap watch: `GapEvents("nse", start="...", ...)`
WATCHED = re.compile(
    r"GapEvents\([^)]*?start=\"([a-z_]+)\",\s*end=\"([a-z_]+)\",\s*late=\"([a-z_]+)\"", re.S
)
# a market's own kind for a re-centre it asked for (`on_subscription_change`)
CLAIMED = re.compile(r"return \"([a-z_]+)\" if ")


def _written() -> set[str]:
    found: set[str] = set()
    for f in PACKAGES.glob("*/src/tradedisha/**/*.py"):
        text = f.read_text(encoding="utf-8")
        found |= set(WRITTEN.findall(text))
        found |= {kind for kinds in WATCHED.findall(text) for kind in kinds}
        if "def on_subscription_change" in text:
            found |= set(CLAIMED.findall(text))
    return found


def test_every_kind_written_is_declared_once() -> None:
    declared = event_kinds()  # raises on a kind declared twice
    written = _written()
    assert {"session_start", "feed_gap_start", "bullion_gap_end", "share_gap", "logout"} <= written
    assert written <= set(declared), written - set(declared)


def test_each_gap_edge_names_its_market() -> None:
    edges = [k for k in event_kinds().values() if k.edge is not None]
    assert {(k.kind, k.market, k.edge) for k in edges} == {
        ("feed_gap_start", "NSE", "start"),
        ("feed_gap_end", "NSE", "end"),
        ("bullion_gap_start", "MCX", "start"),
        ("bullion_gap_end", "MCX", "end"),
        ("share_gap_start", "Shares", "start"),
        ("share_gap_end", "Shares", "end"),
    }
