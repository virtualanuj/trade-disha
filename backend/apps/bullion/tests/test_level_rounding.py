"""Target and stop in whole rupees, an MCX future's tick, for a trade by hand. The rounding itself:
`core/tests/test_signal_common.py`."""

from __future__ import annotations

from pathlib import Path

from tradedisha.testsupport.bullion import GOLD_KEY
from tradedisha.testsupport.bullion import at as mcx_at
from tradedisha.testsupport.bullion_paper import PaperHarness


def test_a_gold_trade_by_hand_is_whole_rupees(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=mcx_at(20, 1, 20))
    h.quote(GOLD_KEY, 135_000.4)
    t = h.paper.open_manual("GOLD", "BUY_FUT", None)
    assert (t.target_price, t.stop_price) == (135_540.0, 134_730.0)
    typed = h.paper.set_levels(t.id, target=135_600.45, stop=134_800.5)
    assert (typed.target_price, typed.stop_price) == (135_600.0, 134_801.0)
