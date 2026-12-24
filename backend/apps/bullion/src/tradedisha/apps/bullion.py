"""The bullion-only app: MCX gold and silver futures. The declaration only: which markets,
features and connectors the app is made of, and which connector serves each role."""

from tradedisha.core.apps import AppDeclaration

APP = AppDeclaration(
    name="bullion",
    # the order the session drives them in; the first is the app's clock and status
    markets=(
        "bullion",
        "macro",
    ),
    position=2,  # its place in a list of apps (`nse,bullion`)
    features=("trade",),
    connectors=(
        "upstox",
        "ctrader",
        "coinbase",
    ),
    bindings={
        "exchange_feed": "upstox",
        "spot_metals": "ctrader",
        "metal_futures": "coinbase",
    },
)
