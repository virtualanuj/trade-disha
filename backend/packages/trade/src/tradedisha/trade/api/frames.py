"""The paper trades' part of the main socket (spec §10.2): `paper_trade` when one changes
and once a second while any is open, `share_book` the same for shares (spec §8.12), `bank`
when money moves, and their keys of `hello`."""

from __future__ import annotations

from datetime import date

from tradedisha.core.api.frames import FrameSource
from tradedisha.core.market.session import Session
from tradedisha.trade.api.share_book import share_book_out
from tradedisha.trade.api.trades import bank_out, open_trades, today_trades, trade_out
from tradedisha.trade.desk import TradeDesk
from tradedisha.trade.paper_trade import PaperTrade


class TradeFrames(FrameSource):
    """The trades' part of `/ws`: `paper_trade` at every change and `bank` when money may move."""

    _day: date | None = None  # the market day the pages' bank was worked out on
    _book_moved = False  # the share book changed since it was last sent

    def attach(self, session: Session) -> None:
        desk = TradeDesk.of(session)
        desk.listeners.append(self._on_trade)
        desk.share_listeners.append(self._on_shares)
        self._day = desk.bank.today()

    def _on_trade(self, t: PaperTrade) -> None:
        payload = {"trades": [trade_out(self.hub.state, t).model_dump()]}
        self.hub.immediate(self.hub.frame("paper_trade", payload, t_src=None, t_in=None))
        self._push_bank()

    def _on_shares(self) -> None:
        """An order, a holding or its levels changed. Sent once however many changes a tick
        makes, as the whole book: it is small."""
        if not self._book_moved:
            self._book_moved = True
            self.hub.immediate(self._share_frame)
            self.hub.immediate(self._bank_frame)

    def _share_frame(self) -> str:
        self._book_moved = False
        payload = share_book_out(self.hub.state).model_dump()
        return self.hub.frame("share_book", payload, t_src=None, t_in=None)

    def _bank_frame(self) -> str:
        payload = bank_out(self.hub.state).model_dump()
        return self.hub.frame("bank", payload, t_src=None, t_in=None)

    def _push_bank(self) -> None:
        """The paper bank moves when a trade opens or closes, when the opening balance changes,
        and when a new day brings in the money that was on its way."""
        self.hub.immediate(self._bank_frame())

    def drop_pending(self) -> None:
        self._book_moved = False  # its frames went with the queue

    def on_params(self) -> None:
        self._push_bank()  # a new opening balance is a deposit or withdrawal: record it now

    def every_second(self) -> None:
        """Live P&L of open trades, and the bank once the day changes."""
        today = TradeDesk.of(self.hub.state.session).bank.today()
        if today != self._day:
            self._day = today
            self._push_bank()
        live = open_trades(self.hub.state)
        if live:
            payload = {"trades": [t.model_dump() for t in live]}
            self.hub.broadcast(self.hub.frame("paper_trade", payload, t_src=None, t_in=None))
        book = TradeDesk.of(self.hub.state.session).shares()
        if book is not None and book.lots:
            self.hub.broadcast(self._share_frame())

    def hello(self) -> dict[str, object]:
        s = self.hub.state
        return {
            "paper_trades": [t.model_dump() for t in today_trades(s)],
            "bank": bank_out(s).model_dump(),
            "share_book": share_book_out(s).model_dump(),
        }
