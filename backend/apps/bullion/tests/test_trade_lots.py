"""Lots typed on a signal's paper trade: the signal card's Lots box."""

from pathlib import Path

from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.testsupport.bullion import GOLDM_KEY, at, bullion_contracts
from tradedisha.testsupport.bullion_paper import PaperHarness

# -- bullion ---------------------------------------------------------------------------------


def test_a_mini_signal_takes_the_lots_typed_over_its_default(tmp_path: Path) -> None:
    h = PaperHarness(
        tmp_path, now=at(20, 1, 20), tracker=BullionTracker(bullion_contracts(minis=True))
    )
    h.bullion(goldm_lots=3)
    h.quote(GOLDM_KEY, 135_010.0)
    h.evaluate("GOLDM", 0.7)
    s = h.engine.active["GOLDM"]
    t = h.paper.open(s.id, lots=7)
    assert (t.instrument_key, t.lots, t.qty) == (GOLDM_KEY, 7, 70)
    assert dict(t.charge_lines())["Transaction tax"] == 945.07  # 0.01 % of 135,010 x 70
