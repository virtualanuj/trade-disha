"""NSE as a module of an app (core:modules.py): its market part, routers, signals, frames
and quotes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from fastapi import APIRouter

from tradedisha.core.api.frames import FrameSource
from tradedisha.core.api.schemas import QuoteOut
from tradedisha.core.api.signals import SignalPart
from tradedisha.core.clock import MarketClock
from tradedisha.core.config import CoreSettings, settings_as
from tradedisha.core.market.days import NSE, MarketDays
from tradedisha.core.metrics.latency import market_hops
from tradedisha.core.modules import AppModule, MarketPart
from tradedisha.core.store.feed_events import EventKind
from tradedisha.core.store.owners import TickStoreKind
from tradedisha.nse.api import (
    candles,
    chain,
    instruments,
    next_chain,
    option_chart,
    past_chain,
    signals,
    stats,
)
from tradedisha.nse.api.frames import NseFrames
from tradedisha.nse.config import NseSettings
from tradedisha.nse.market.part import NseMarket
from tradedisha.nse.parameters import NSE_SECTION

if TYPE_CHECKING:
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.app_state import AppState
    from tradedisha.core.market.session import Session


class NseModule(AppModule):
    """What NSE adds to an app: its market part, routes, frames, parameters and tick store."""

    name = "nse"
    requires = ("macro",)
    settings_model = NseSettings
    latency_hops = market_hops("nse")
    # NSE's feed going silent (its start and end, and one seen only from the next tick's
    # timestamp), the opening backfill and the next expiry's chain
    event_kinds = (
        EventKind("feed_gap", "NSE feed silent, seen late", problem=True, market="NSE"),
        EventKind("feed_gap_start", "NSE feed silent", market="NSE", edge="start"),
        EventKind("feed_gap_end", "NSE feed back", market="NSE", edge="end"),
        EventKind("backfill", "Candles filled in"),
        EventKind("next_chain", "Next expiry's strikes added"),
    )
    # `ticks` is NSE's alone: the indices, their futures and options
    tick_stores = (TickStoreKind("nse", "NSE ticks", "nse", "ticks"),)
    params = NSE_SECTION

    def routers(self) -> list[APIRouter]:
        # signals before core's: its /signals/scorecard is no id
        return [
            instruments.router,
            chain.router,
            candles.router,
            option_chart.router,
            past_chain.router,
            signals.router,
            stats.router,
        ]

    def ws_routers(self) -> list[APIRouter]:
        return [next_chain.router]

    def clock(
        self, settings: CoreSettings, source: Callable[[], datetime] | None, days: MarketDays
    ) -> MarketClock | None:
        """NSE's hours and holidays."""
        settings = settings_as(settings, NseSettings)
        return MarketClock(
            market_open=settings.market_open,
            market_close=settings.market_close,
            pre_open_start=settings.pre_open_start,
            calendar=days.source(NSE, settings.holidays_file),
            source=source,
        )

    def market(self, session: Session) -> MarketPart | None:
        return NseMarket(session)

    def signal_part(self) -> SignalPart | None:
        return signals.NseSignals()

    def frames(self, hub: WsHub) -> FrameSource | None:
        return NseFrames(hub)

    def quotes(self, state: AppState) -> list[QuoteOut]:
        return stats.nse_quotes(state)


MODULE = NseModule()
