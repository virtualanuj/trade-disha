"""The shares-only app: NSE shares. The declaration only: which markets, features and
connectors the app is made of, and which connector serves each role."""

from tradedisha.core.apps import AppDeclaration

APP = AppDeclaration(
    name="shares",
    markets=("shares",),
    position=2,  # its place in a list of apps (`nse,shares`)
    features=("trade",),
    connectors=("upstox",),
    bindings={"exchange_feed": "upstox"},
)
