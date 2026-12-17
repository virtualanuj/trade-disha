"""Every package's settings in one class, for the tests (the full app's keys)."""

from __future__ import annotations

from tradedisha.bullion.config import BullionSettings
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.nse.config import NseSettings
from tradedisha.upstox.config import UpstoxSettings


class FullSettings(NseSettings, BullionSettings, UpstoxSettings, CtraderSettings):
    """The keys `core:appsettings.py:settings_class("full")` composes (a test checks)."""
