"""A paper trade pays what a real one would (spec §29.2): each order's charges,
at the rates in force when it opened. Trades from before keep their flat cost."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tradedisha.testsupport.bullion import GOLD_KEY, SILVER_KEY
from tradedisha.testsupport.bullion import at as mcx_at
from tradedisha.testsupport.bullion_paper import PaperHarness

if TYPE_CHECKING:
    from pathlib import Path


def test_a_short_future_pays_the_tax_going_in_and_the_stamp_coming_out(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=mcx_at(20, 1, 20))
    trade = h.short_silver()
    lines = dict(trade.charge_lines(170_000.0))
    assert lines["Transaction tax"] == 510.0  # 0.01 % of 170,000 x 30, the sale
    assert lines["Stamp duty"] == 102.0  # 0.002 % of buying it back
    h.now += 5_000
    h.tick(SILVER_KEY, 169_320.0)
    closed = h.trades[-1]
    assert dict(closed.charge_lines())["Transaction tax"] == 510.0  # fixed when it was sold
    assert closed.cost == round(sum(amount for _, amount in closed.charge_lines()), 2)


def test_the_flat_fee_is_per_order_whatever_the_lots(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=mcx_at(20, 1, 20))
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    trade = h.paper.open(h.engine.active["GOLD"].id, lots=3)
    assert dict(trade.charge_lines())["Brokerage"] == 40.0
