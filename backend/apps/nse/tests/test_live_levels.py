"""While a signal waits its levels follow the price, and a paper trade takes them at its fill. The
levels themselves: `packages/nse/tests/test_live_levels.py`."""

from __future__ import annotations

import pytest

from tradedisha.core.engine.trading import Price
from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.testsupport.signals import IndexSignalHarness
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTradeManager


def test_a_paper_trade_takes_the_live_levels_at_its_fill() -> None:
    h = IndexSignalHarness()
    h.minute(10, 0, 0.62)
    s = h.engine.active["NIFTY"]
    prices = {s.instrument_key: Price(160.0, 5)}
    paper = PaperTradeManager(
        clock=h.clock,
        params=lambda: h.params,
        trade_params=TradeParams,
        rules=index_rules(),
        conn=h.conn,
        signals=h.engine,
        price=prices.get,
        feed_live=lambda: True,
        enforce_hours=False,
    )
    t = paper.open(s.id)
    assert (t.entry_price, t.target_price, t.stop_price) == (160.0, 208.0, 136.0)
    assert t.signal_entry == 150.0  # the fired entry is kept for slippage
    assert t.slippage == pytest.approx(10.0)
