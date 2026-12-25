"""Replay and synthetic: one stream in place of every connection (spec §6.1)."""

from __future__ import annotations

from collections.abc import Awaitable

from tradedisha.core.connections.connector import AuthState, LoginKind
from tradedisha.core.feed.provider import MarketDataProvider


class StandIn:
    """Replay or synthetic: one prebuilt stream standing in for every connection."""

    def __init__(self, provider: MarketDataProvider) -> None:
        self.name = provider.name
        self.label = provider.name
        self._provider: MarketDataProvider | None = provider

    def auth_state(self) -> AuthState:
        return "not_required"

    def login_kind(self) -> LoginKind:
        return "daily"

    def open_stream(self) -> MarketDataProvider | None:
        p, self._provider = self._provider, None  # played once
        return p

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        return None

    async def close(self) -> None:
        return None
