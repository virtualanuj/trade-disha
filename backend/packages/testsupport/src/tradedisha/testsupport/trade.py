"""Paper trades in tests (needs `tradedisha.trade`): a trader's manager in a market's book, and
a closed trade for the journal."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from tradedisha.core.engine.trading import TradeBook
from tradedisha.core.store.users import OWNER_ID
from tradedisha.trade.book import TradersBook
from tradedisha.trade.trades import PaperTrade, PaperTradeManager


def manager_of(book: TradeBook | None, user_id: int = OWNER_ID) -> PaperTradeManager[Any]:
    """The owner's paper trades, or another trader's, in a loaded market
    (`nse_of(session).book`, `desk.book`)."""
    assert isinstance(book, TradersBook), "the market has no paper trades loaded"
    return book.of(user_id)


def closed_trade(net: float, *, index: str = "NIFTY", minutes: int = 1, **over: Any) -> PaperTrade:  # noqa: ANN401
    """A trade on `index` (an option, or the future of any name but an index's) that ended at
    its target after `minutes`, `net` after a cost of 60."""
    base = PaperTrade(
        id=f"{index}{net}",
        signal_id="abcdef012345",
        index=index,
        instrument_key="K",
        trading_symbol="SYM",
        direction="BUY_CE" if index.endswith("NIFTY") else "BUY_FUT",
        strike=0.0,
        expiry="2026-11-17",
        lots=1,
        qty=1,
        signal_entry=1.0,
        entry_price=1.0,
        entry_ts=0,
        slippage=0.0,
        target_price=2.0,
        stop_price=0.5,
        cost=60.0,
        status="closed",
        exit_price=2.0,
        exit_ts=minutes * 60_000,
        exit_reason="TARGET",
        exit_fill_quality="live",
        gross=net + 60.0,
        net=net,
    )
    return replace(base, **over)
