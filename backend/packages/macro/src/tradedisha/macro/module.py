"""Macro as a module of an app (core:modules.py): its market part, in every app."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tradedisha.core.modules import AppModule, MarketPart
from tradedisha.macro.config import MacroSettings
from tradedisha.macro.market.part import MacroMarket

if TYPE_CHECKING:
    from tradedisha.core.market.session import Session


class MacroModule(AppModule):
    name = "macro"
    settings_model = MacroSettings

    def market(self, session: Session) -> MarketPart | None:
        return MacroMarket(session)


MODULE = MacroModule()
