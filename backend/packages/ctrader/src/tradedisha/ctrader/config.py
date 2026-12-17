"""cTrader's process settings (`core:config.py`)."""

from __future__ import annotations

from typing import Literal

from tradedisha.core.config import CoreSettings


class CtraderSettings(CoreSettings):
    """The cTrader Open API application (spot gold and silver, prices only). The client id
    and secret here are defaults: what is saved in Tools -> cTrader wins, and the tokens
    are entered there only."""

    ctrader_client_id: str = ""
    """The cTrader app's client id."""
    ctrader_client_secret: str = ""
    """The cTrader app's client secret."""
    ctrader_host: Literal["demo", "live"] = "demo"
    """cTrader's demo or live server."""
