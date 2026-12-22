"""The paper trades' part of the main socket (spec §10.2): `paper_trade` when one changes
and once a second while any is open, `bank` when money moves, and their keys of `hello`."""

from __future__ import annotations

from datetime import date

from tradedisha.core.api.frames import FrameSource
from tradedisha.core.market.session import Session
from tradedisha.core.store.users import User
from tradedisha.trade.api.trades import bank_out, open_trades, today_trades, trade_out
from tradedisha.trade.desk import TradeDesk
from tradedisha.trade.trades import PaperTrade


class TradeFrames(FrameSource):
    _day: date | None = None  # the market day the pages' bank was worked out on

    def for_user(self, user: User) -> bool:
        return user.can_trade

    def attach(self, session: Session) -> None:
        desk = TradeDesk.of(session)
        desk.listeners.append(self._on_trade)
        self._day = desk.bank.today()

    def _on_trade(self, t: PaperTrade) -> None:
        payload = {"trades": [trade_out(self.hub.state, t).model_dump()]}
        frame = self.hub.frame("paper_trade", payload, t_src=None, t_in=None)
        self.hub.immediate(frame, self.for_user)
        self._push_bank()

    def _push_bank(self) -> None:
        """The paper bank moves when a trade opens or closes, when the opening balance changes,
        and when a new day brings in the money that was on its way."""
        payload = bank_out(self.hub.state).model_dump()
        frame = self.hub.frame("bank", payload, t_src=None, t_in=None)
        self.hub.immediate(frame, self.for_user)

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
            frame = self.hub.frame("paper_trade", payload, t_src=None, t_in=None)
            self.hub.broadcast(frame, self.for_user)

    def hello(self) -> dict[str, object]:
        s = self.hub.state
        return {
            "paper_trades": [t.model_dump() for t in today_trades(s)],
            "bank": bank_out(s).model_dump(),
        }
