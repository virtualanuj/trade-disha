"""The paper-trade desk: one per session, behind `core:engine/trading.py:Trading`.

It opens each market's book (a `PaperTradeManager` on the market's own rules), funds them
all from one paper bank, and publishes every trade's changes to its listeners.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from tradedisha.core.engine.share_book import ShareBook, ShareBookSpec
from tradedisha.core.engine.trading import BookSpec, TradeBook
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.paper_trade import PaperTrade
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.shares.book import ShareOrders
from tradedisha.trade.trades import PaperTradeManager

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session


class TradeDesk:
    """The session's paper trading (`core:engine/trading.py:Trading`): the one bank, and a book per
    market that asks for one."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.listeners: list[Callable[[PaperTrade], None]] = []
        self.share_listeners: list[Callable[[], None]] = []

    @classmethod
    def of(cls, session: Session) -> TradeDesk:
        """The session's desk; the trade routes and frames exist only where there is one."""
        if not isinstance(session.trading, TradeDesk):
            raise RuntimeError("this app has no paper trades")
        return session.trading

    @functools.cached_property
    def bank(self) -> PaperBank:
        """One paper bank funds every market's trades; it needs no feed (§29.1)."""
        s = self.session
        # late-bound: main.py replaces `config_version` after the session is built
        return PaperBank(
            s.conn,
            lambda: s.params().section(TradeParams).bank,
            s.clock.today,
            lambda: s.config_version(),  # noqa: PLW0108
        )

    def open_book[P](self, spec: BookSpec[P]) -> TradeBook:
        """A market's own trades, on its rules, prices and hours, all paid from the one bank."""
        s = self.session
        return PaperTradeManager(
            rules=spec.rules,
            clock=spec.clock,
            params=spec.params,
            signals=spec.signals,
            price=spec.price,
            feed_live=spec.feed_live,
            enforce_hours=spec.enforce_hours,
            last_recorded=spec.last_recorded,
            hold=spec.hold,
            conn=s.conn,
            trade_params=lambda: s.params().section(TradeParams),
            on_trade=self.on_trade,
            bank=self.bank,
            # a replay's days are in the past: the database's carried trades are not its own
            carry=s.settings.feed_provider != "replay",
        )

    def open_share_book(self, spec: ShareBookSpec) -> ShareBook:
        """The shares' orders and holdings, paid from the same bank (spec §30.1)."""
        s = self.session
        return ShareOrders(
            spec,
            conn=s.conn,
            params=lambda: s.params().section(TradeParams),
            bank=self.bank,
            on_change=self.on_shares,
            replay=s.settings.feed_provider == "replay",
        )

    def on_shares(self) -> None:
        for fn in self.share_listeners:
            fn()

    def shares(self) -> ShareOrders | None:
        """The share book; None in an app without shares, and before they have loaded."""
        books = (p.share_book() for p in self.session.parts)
        return next((b for b in books if isinstance(b, ShareOrders)), None)

    def on_trade(self, t: PaperTrade) -> None:
        for fn in self.listeners:
            fn(t)

    def managers(self) -> list[PaperTradeManager[Any]]:
        """Each loaded market's book, in the app's order. Read from the markets, so a failed
        start or a new day leaves none behind."""
        books = [t.book for p in self.session.parts if (t := p.trading()) is not None]
        return [b for b in books if isinstance(b, PaperTradeManager)]
