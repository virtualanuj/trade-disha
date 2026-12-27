"""Bullion as a module of an app (core:modules.py): its market part, router, signals,
frames, the spot quotes and its contracts for research."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from fastapi import APIRouter

from tradedisha.bullion.api import signals, snapshot
from tradedisha.bullion.api.frames import BullionFrames
from tradedisha.bullion.config import BullionSettings
from tradedisha.bullion.market.part import BullionMarket
from tradedisha.bullion.market.tracker import CONTRACTS, MARKETS, contracts_from
from tradedisha.bullion.parameters import BULLION_SECTION
from tradedisha.core.api.frames import FrameSource
from tradedisha.core.api.schemas import QuoteOut
from tradedisha.core.api.signals import SignalPart
from tradedisha.core.clock import MarketClock
from tradedisha.core.config import CoreSettings, settings_as
from tradedisha.core.connections.sources import InstrumentSource, futures
from tradedisha.core.market.days import MarketDays
from tradedisha.core.metrics.latency import market_hops
from tradedisha.core.modules import AppModule, MarketPart
from tradedisha.core.store.feed_events import EventKind
from tradedisha.core.store.owners import TickStoreKind
from tradedisha.macro.market.part import mcx_clock_on

if TYPE_CHECKING:
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.app_state import AppState
    from tradedisha.core.market.session import Session

NEAR_LOOKBACK_DAYS = 10  # how far back research looks for an MCX file


class BullionModule(AppModule):
    """What bullion adds to an app: its market part, routes, frames, parameters and tick stores."""

    name = "bullion"
    requires = ("macro",)
    settings_model = BullionSettings
    # MCX's prices; and from a minute close to its evaluation (the spot hops: cTrader's)
    latency_hops = (*market_hops("mcx"), "bullion_eval_lag")
    # MCX's feed going silent during its hours: the start and end, paired into one row
    event_kinds = (
        EventKind("bullion_gap", "MCX feed silent, seen late", problem=True, market="MCX"),
        EventKind("bullion_gap_start", "MCX feed silent", market="MCX", edge="start"),
        EventKind("bullion_gap_end", "MCX feed back", market="MCX", edge="end"),
    )
    # the MCX metals' futures and options, the spot prices (cTrader's; `US|`: the US ETFs that
    # older recorded days hold) and Coinbase's futures, pruned separately
    tick_stores = (
        TickStoreKind("bullion", "MCX bullion ticks", "bullion", "bullion_ticks", ("MCX_FO|",)),
        TickStoreKind("spot", "Spot ticks", "bullion", "bullion_ticks", ("CT|", "US|")),
        TickStoreKind("futures", "World futures ticks", "bullion", "bullion_ticks", ("CB|",)),
    )
    params = BULLION_SECTION

    def routers(self) -> list[APIRouter]:
        return [snapshot.router]

    def clock(
        self, settings: CoreSettings, source: Callable[[], datetime] | None, days: MarketDays
    ) -> MarketClock | None:
        """MCX's hours and holidays."""
        return mcx_clock_on(settings_as(settings, BullionSettings), source, days)

    def market(self, session: Session) -> MarketPart | None:
        return BullionMarket(session)

    def signal_part(self) -> SignalPart | None:
        return signals.BullionSignals()

    def frames(self, hub: WsHub) -> FrameSource | None:
        return BullionFrames(hub)

    def quotes(self, state: AppState) -> list[QuoteOut]:
        return snapshot.world_quotes(state)

    def research_names(self) -> tuple[str, ...]:
        return tuple(MARKETS)

    def near_symbol(self, files: InstrumentSource, day: date, name: str) -> str:
        for back in range(NEAR_LOOKBACK_DAYS + 1):
            master = files.recorded(day - timedelta(days=back), [futures("MCX_FO", CONTRACTS)])
            if master is not None:
                near = contracts_from(master, day).get(name)
                return near.near.trading_symbol if near is not None else ""
        return ""

    def symbol_keys(self, files: InstrumentSource) -> dict[str, str]:
        out: dict[str, str] = {}
        for day in files.recorded_days("MCX_FO"):
            for i in files.recorded(day, [futures("MCX_FO", CONTRACTS)]) or []:
                out.setdefault(i.trading_symbol.upper(), i.instrument_key)
        return out


MODULE = BullionModule()
