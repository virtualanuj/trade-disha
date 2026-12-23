"""The paper trades' part of the main socket (spec §10.2): `paper_trade` when one changes
and once a second while any is open, `bank` when money moves, and their keys of `hello`. Each
goes to the pages of the trader whose trades and money they are, and to nobody else's."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from tradedisha.core.api.frames import FrameSource
from tradedisha.core.api.ws import Audience
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.market.session import Session
from tradedisha.core.store.users import User
from tradedisha.trade.api.trades import (
    PaperTradeOut,
    bank_out,
    open_trades,
    today_trades,
    trade_out,
)
from tradedisha.trade.desk import TradeDesk
from tradedisha.trade.trades import PaperTrade


def _only(user_id: int) -> Audience:
    return lambda user: user.id == user_id and user.can_trade


class TradeFrames(FrameSource):
    _day: date | None = None  # the market day the pages' banks were worked out on

    def for_user(self, user: User) -> bool:
        return user.can_trade

    def attach(self, session: Session) -> None:
        desk = TradeDesk.of(session)
        desk.listeners.append(self._on_trade)
        desk.taken_listeners.append(self._on_taken)
        self._day = desk.today()

    def _traders(self) -> Iterator[int]:
        """Whose pages are open."""
        return (u for u in {u.id: u for u in self.hub.users() if u.can_trade})

    def _on_trade(self, t: PaperTrade) -> None:
        self.hub.immediate(self._trades_frame([trade_out(self.hub.state, t)]), _only(t.user_id))
        self._push_bank(t.user_id)

    def _on_taken(self, user_id: int, s: Signal) -> None:
        """Taken by one trader, and still on offer to the others: only theirs has ended."""
        self.hub.send_signal(s, _only(user_id))

    def _trades_frame(self, trades: list[PaperTradeOut]) -> str:
        payload = {"trades": [t.model_dump() for t in trades]}
        return self.hub.frame("paper_trade", payload, t_src=None, t_in=None)

    def _push_bank(self, user_id: int) -> None:
        """A paper bank moves when a trade of its trader's opens or closes, when the opening
        balance changes, and when a new day brings in the money that was on its way."""
        payload = bank_out(self.hub.state, user_id).model_dump()
        frame = self.hub.frame("bank", payload, t_src=None, t_in=None)
        self.hub.immediate(frame, _only(user_id))

    def on_params(self) -> None:
        # a new opening balance is a deposit or withdrawal. A bank nobody is looking at records
        # it when it is next read.
        for user_id in self._traders():
            self._push_bank(user_id)

    def every_second(self) -> None:
        """Live P&L of open trades, and the banks once the day changes."""
        today = TradeDesk.of(self.hub.state.session).today()
        new_day, self._day = today != self._day, today
        for user_id in self._traders():
            if new_day:
                self._push_bank(user_id)
            if live := open_trades(self.hub.state, user_id):
                self.hub.broadcast(self._trades_frame(live), _only(user_id))

    def hello(self, user: User) -> dict[str, object]:
        s = self.hub.state
        return {
            "paper_trades": [t.model_dump() for t in today_trades(s, user.id)],
            "bank": bank_out(s, user.id).model_dump(),
        }
