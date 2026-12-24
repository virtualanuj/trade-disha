"""Paper trades as a module of an app (core:modules.py): a feature, not a market. It opens
the markets' books (`trading`) and adds the trade routes, frames and parameters. An app that
leaves it out has signals and no trades."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tradedisha.core.modules import AppModule
from tradedisha.trade.api.frames import TradeFrames
from tradedisha.trade.api.share_book import router as share_book_router
from tradedisha.trade.api.trade_path import router as trade_path_router
from tradedisha.trade.api.trades import router as trades_router
from tradedisha.trade.desk import TradeDesk
from tradedisha.trade.parameters import TRADE_SECTION

if TYPE_CHECKING:
    from fastapi import APIRouter

    from tradedisha.core.api.frames import FrameSource
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.engine.trading import Trading
    from tradedisha.core.market.session import Session


class TradeModule(AppModule):
    """The paper trades as a part of an app: a feature, with no market of its own."""

    name = "trade"
    params = TRADE_SECTION

    def routers(self) -> list[APIRouter]:
        return [trades_router, trade_path_router, share_book_router]

    def trading(self, session: Session) -> Trading | None:
        return TradeDesk(session)

    def frames(self, hub: WsHub) -> FrameSource | None:
        return TradeFrames(hub)


MODULE = TradeModule()
