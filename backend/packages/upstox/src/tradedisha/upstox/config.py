"""Upstox's process settings (`core:config.py`)."""

from __future__ import annotations

from tradedisha.core.config import CoreSettings


class UpstoxSettings(CoreSettings):
    """The Upstox API application (https://account.upstox.com/developer/apps); needed for
    the live feed only."""

    upstox_api_key: str = ""
    """The Upstox app's API key."""
    upstox_api_secret: str = ""
    """The Upstox app's API secret."""
    upstox_redirect_uri: str = "http://127.0.0.1:8000/api/auth/callback"
    """The redirect URL registered for the Upstox app, exactly."""
