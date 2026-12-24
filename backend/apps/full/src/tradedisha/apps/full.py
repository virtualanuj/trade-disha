"""The full app: NSE index options, NSE shares and MCX bullion. The declaration only: which markets,
features and connectors the app is made of, and which connector serves each role. It holds
every app, so it has no `position` in a list of them."""

from tradedisha.core.apps import AppDeclaration

APP = AppDeclaration(
    name="full",
    # the order the session drives them in; the first is the app's clock and status
    markets=(
        "nse",
        "shares",
        "bullion",
        "macro",
    ),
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
