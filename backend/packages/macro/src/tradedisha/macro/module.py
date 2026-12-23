"""Macro as a module of an app (core:modules.py): its market part, in every app."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tradedisha.core.modules import AppModule, MarketPart
from tradedisha.core.store.owners import TickStoreKind
from tradedisha.macro.config import MacroSettings
from tradedisha.macro.market.part import MacroMarket

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session


class MacroModule(AppModule):
    """What macro adds to an app: its market part, settings and tick store."""

    name = "macro"
    settings_model = MacroSettings
    # the currency futures, MCX crude and the gold and silver near futures (shared with
    # bullion: a row goes once both have let go of it)
    tick_stores = (
        TickStoreKind("macro", "Macro ticks", "macro", "bullion_ticks", ("NCD_FO|", "MCX_FO|")),
    )

    def market(self, session: Session) -> MarketPart | None:
        return MacroMarket(session)


MODULE = MacroModule()
