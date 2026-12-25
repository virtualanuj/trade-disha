"""cTrader's entry in `tradedisha.connectors` (core:connections/connector.py): how to open it and
its routes (the cTrader drawer's credentials)."""

from tradedisha.core.connections.connector import ConnectorDeclaration
from tradedisha.core.metrics.latency import market_hops
from tradedisha.ctrader.api.routes import router
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.ctrader.connection import CtraderConnection

CONNECTOR = ConnectorDeclaration(
    name="ctrader",
    open=CtraderConnection.open,
    routers=(router,),
    settings_model=CtraderSettings,
    latency_hops=market_hops("spot"),  # spot gold and silver
)
