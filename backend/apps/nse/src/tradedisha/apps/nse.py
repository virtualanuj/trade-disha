"""The NSE-only app: NSE index options. The declaration only: which markets and
connectors the app is made of, and which connector serves each role."""

from tradedisha.core.apps import AppDeclaration

APP = AppDeclaration(
    name="nse",
    markets=(
        "macro",
        "nse",
    ),
    connectors=("upstox",),
    bindings={"exchange_feed": "upstox"},
)
