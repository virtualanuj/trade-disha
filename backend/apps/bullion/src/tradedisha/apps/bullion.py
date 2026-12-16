"""The bullion-only app: MCX gold and silver futures. The declaration only: which markets and
connectors the app is made of, and which connector serves each role."""

from tradedisha.core.apps import AppDeclaration

APP = AppDeclaration(
    name="bullion",
    markets=(
        "macro",
        "bullion",
    ),
    connectors=(
        "upstox",
        "ctrader",
    ),
    bindings={"exchange_feed": "upstox", "spot_metals": "ctrader"},
)
