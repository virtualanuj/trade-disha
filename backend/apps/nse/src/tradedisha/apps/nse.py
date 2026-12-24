"""The NSE-only app: NSE index options. The declaration only: which markets,
features and connectors the app is made of, and which connector serves each role."""

from tradedisha.core.apps import AppDeclaration

APP = AppDeclaration(
    name="nse",
    # the order the session drives them in; the first is the app's clock and status
    markets=(
        "nse",
        "macro",
    ),
    position=1,  # its place in a list of apps (`nse,bullion`)
    features=("trade",),
    connectors=("upstox",),
    bindings={"exchange_feed": "upstox"},
)
