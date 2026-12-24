"""The full app in tests: every package's settings in one class, and its whole parameter
set. Needs every market and connector, so only the full app's tests use it; a lean app's
tests build theirs with `testsupport.apps.app_settings`."""

from __future__ import annotations

from tradedisha.bullion.config import BullionSettings
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.parameters import ParameterSet
from tradedisha.core.parameters.model import CoreParams
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.nse.config import NseSettings
from tradedisha.nse.parameters import NseParams
from tradedisha.shares.config import SharesSettings
from tradedisha.trade.parameters import TradeParams
from tradedisha.upstox.config import UpstoxSettings


class FullSettings(NseSettings, SharesSettings, BullionSettings, UpstoxSettings, CtraderSettings):
    """The keys `core:appsettings.py:settings_class("full")` composes (a test checks)."""


def full_params(
    *,
    core: CoreParams | None = None,
    nse: NseParams | None = None,
    bullion: BullionParams | None = None,
    trade: TradeParams | None = None,
) -> ParameterSet:
    """The full app's set: each section given, or its model's defaults."""
    return ParameterSet(
        {
            "core": core or CoreParams(),
            "nse": nse or NseParams(),
            "bullion": bullion or BullionParams(),
            "trade": trade or TradeParams(),
        },
        {},
    )
