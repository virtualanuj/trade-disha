"""The full app: NSE index options and MCX bullion. The declaration only: which markets and
connectors the app is made of, and which connector serves each role."""

from tradedisha.core.apps import AppDeclaration

APP = AppDeclaration(
    name="full",
    markets=(
        "macro",
        "nse",
        "bullion",
    ),
    connectors=(
        "upstox",
        "ctrader",
    ),
    bindings={"exchange_feed": "upstox", "spot_metals": "ctrader"},
)
