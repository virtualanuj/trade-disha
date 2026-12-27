"""Shares as a module of an app (core:modules.py): their market part, routes, frames and
tick store."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from tradedisha.core.clock import MarketClock
from tradedisha.core.config import CoreSettings, settings_as
from tradedisha.core.market.days import NSE, MarketDays
from tradedisha.core.metrics.latency import market_hops
from tradedisha.core.modules import AppModule, MarketPart
from tradedisha.core.store.feed_events import EventKind
from tradedisha.core.store.owners import TickStoreKind
from tradedisha.shares.api import shares, watch
from tradedisha.shares.api.frames import SharesFrames
from tradedisha.shares.config import SharesSettings
from tradedisha.shares.market.part import LATENCY, SharesMarket
from tradedisha.shares.parameters import SHARES_SECTION

if TYPE_CHECKING:
    from fastapi import APIRouter

    from tradedisha.core.api.frames import FrameSource
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.market.session import Session


class SharesModule(AppModule):
    """What shares add to an app."""

    name = "shares"
    settings_model = SharesSettings
    params = SHARES_SECTION
    latency_hops = market_hops(LATENCY)
    event_kinds = (
        EventKind("share_gap", "Shares feed silent, seen late", problem=True, market="Shares"),
        EventKind("share_gap_start", "Shares feed silent", market="Shares", edge="start"),
        EventKind("share_gap_end", "Shares feed back", market="Shares", edge="end"),
        EventKind("share_list", "Share added or taken off the list"),
    )
    tick_stores = (TickStoreKind("shares", "Share ticks", "shares", "share_ticks"),)

    def routers(self) -> list[APIRouter]:
        return [shares.router]

    def ws_routers(self) -> list[APIRouter]:
        return [watch.router]

    def frames(self, hub: WsHub) -> FrameSource | None:
        return SharesFrames(hub)

    def clock(
        self, settings: CoreSettings, source: Callable[[], datetime] | None, days: MarketDays
    ) -> MarketClock | None:
        """The cash market's hours, on NSE's holidays."""
        s = settings_as(settings, SharesSettings)
        return MarketClock(
            market_open=s.shares_open,
            market_close=s.shares_close,
            pre_open_start=s.shares_pre_open,
            calendar=days.source(NSE, s.shares_holidays_file),
            source=source,
        )

    def market(self, session: Session) -> MarketPart | None:
        return SharesMarket(session)


MODULE = SharesModule()
