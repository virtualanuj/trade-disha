"""The paper trades of a running app (core's alone): a market's book as the manager it is."""

from __future__ import annotations

from typing import Any

from tradedisha.core.engine.trading import TradeBook
from tradedisha.core.trade.trades import PaperTradeManager


def manager_of(book: TradeBook | None) -> PaperTradeManager[Any]:
    """A loaded market's paper-trade manager (`nse_of(session).book`, `desk.book`)."""
    assert isinstance(book, PaperTradeManager), "the market has no paper trades loaded"
    return book
