"""The paper trades' part of the main socket (spec §10.2): `paper_trade` when one changes
and once a second while any is open, `bank` when money moves, and their keys of `hello`."""

from __future__ import annotations

from tradedisha.core.api.frames import FrameSource
from tradedisha.core.market.session import Session
from tradedisha.core.trade.api.trades import bank_out, open_trades, today_trades, trade_out
from tradedisha.core.trade.desk import TradeDesk
from tradedisha.core.trade.trades import PaperTrade


class TradeFrames(FrameSource):
    def attach(self, session: Session) -> None:
        TradeDesk.of(session).listeners.append(self._on_trade)

    def _on_trade(self, t: PaperTrade) -> None:
        payload = {"trades": [trade_out(self.hub.state, t).model_dump()]}
        self.hub.immediate(self.hub.frame("paper_trade", payload, t_src=None, t_in=None))
        self._push_bank()

    def _push_bank(self) -> None:
        """The paper bank moves when a trade opens or closes, or the opening balance changes."""
        payload = bank_out(self.hub.state).model_dump()
        self.hub.immediate(self.hub.frame("bank", payload, t_src=None, t_in=None))

    def on_params(self) -> None:
        self._push_bank()  # a new opening balance is a deposit or withdrawal: record it now

    def every_second(self) -> None:
        """Live P&L of open trades."""
        live = open_trades(self.hub.state)
        if live:
            payload = {"trades": [t.model_dump() for t in live]}
            self.hub.broadcast(self.hub.frame("paper_trade", payload, t_src=None, t_in=None))

    def hello(self) -> dict[str, object]:
        s = self.hub.state
        return {
            "paper_trades": [t.model_dump() for t in today_trades(s)],
            "bank": bank_out(s).model_dump(),
        }
