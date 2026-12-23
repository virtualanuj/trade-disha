"""The paper-trade desk: one per session, behind `core:engine/trading.py:Trading`.

It opens each market's book (`trade:book.py`: a manager per trader on the market's own rules),
funds a trader's trades in every market from their one paper bank, and publishes every trade's
changes to its listeners.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING, Any

from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.engine.trading import BookSpec, TradeBook
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.book import TradersBook, as_seen
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTrade, PaperTradeManager, PaperTradeStore

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session


class TradeDesk:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.listeners: list[Callable[[PaperTrade], None]] = []
        # a signal one trader took and the others are still offered: (whose, as they see it)
        self.taken_listeners: list[Callable[[int, Signal], None]] = []
        self._banks: dict[int, PaperBank] = {}

    @classmethod
    def of(cls, session: Session) -> TradeDesk:
        """The session's desk; the trade routes and frames exist only where there is one."""
        if not isinstance(session.trading, TradeDesk):
            raise RuntimeError("this app has no paper trades")
        return session.trading

    def today(self) -> date:
        """The market day, which decides what money has arrived."""
        return self.session.clock.today()

    def bank(self, user_id: int) -> PaperBank:
        """A trader's one paper bank, behind their trades in every market; it needs no feed
        (E17, §8.5)."""
        if user_id not in self._banks:
            s = self.session
            self._banks[user_id] = PaperBank(
                s.conn,
                lambda: s.params().section(TradeParams).bank,
                lambda: self.today(),  # noqa: PLW0108 -- late-bound too
                # late-bound: main.py replaces `config_version` after the session is built
                lambda: s.config_version(),  # noqa: PLW0108
                user_id=user_id,
            )
        return self._banks[user_id]

    def seen(self, user_id: int, s: Signal) -> Signal:
        return as_seen(PaperTradeStore(self.session.conn, user_id), s)

    def open_book[P](self, spec: BookSpec[P]) -> TradeBook:
        s = self.session
        return TradersBook(
            spec,
            conn=s.conn,
            trade_params=lambda: s.params().section(TradeParams),
            bank=self.bank,
            on_trade=self.on_trade,
            on_taken=self.on_taken if s.settings.accounts else None,
            # a replay's days are in the past: the database's carried trades are not its own
            carry=s.settings.feed_provider != "replay",
        )

    def on_trade(self, t: PaperTrade) -> None:
        for fn in self.listeners:
            fn(t)

    def on_taken(self, user_id: int, s: Signal) -> None:
        for fn in self.taken_listeners:
            fn(user_id, s)

    def managers(self, user_id: int) -> list[PaperTradeManager[Any]]:
        """A trader's trades in each loaded market, in the app's order. Read from the markets,
        so a failed start or a new day leaves none behind."""
        books = [t.book for p in self.session.parts if (t := p.trading()) is not None]
        return [b.of(user_id) for b in books if isinstance(b, TradersBook)]
