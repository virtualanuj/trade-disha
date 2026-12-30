"""Two markets' books of paper trades beside each other (spec §28): each restores only its own."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.bullion import at
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTradeManager


def test_each_manager_restores_only_its_own_trades(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=at(14, 0))
    gold = h.short_silver()  # a bullion trade, open, from 14:00
    nse_like = replace(gold, id="nse1", index="NIFTY", direction="BUY_CE", signal_id="x")
    h.paper.store.upsert(nse_like)

    assert set(h._manager().open_trades) == {gold.id}  # a restart of the bullion manager
    nse = PaperTradeManager(
        clock=h.mcx,
        params=NseParams,
        trade_params=TradeParams,
        rules=index_rules(),
        conn=h.conn,
        signals=h.engine,
        price=h.prices.get,
        feed_live=lambda: True,
        enforce_hours=True,
    )
    assert set(nse.open_trades) == {"nse1"}
