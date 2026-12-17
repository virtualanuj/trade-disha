"""Upstox's connection over a fake REST: the markets' loaders take it as their capability
objects (`core:connections.py`), so a test drives them through Upstox's real parsing."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

import httpx

from tradedisha.core.connections import AuthState
from tradedisha.upstox.auth import AuthService
from tradedisha.upstox.connection import UpstoxConnection

Handler = Callable[[httpx.Request], httpx.Response]


class FakeLogin:
    """The part of `AuthService` the connection reads: a token, or none."""

    required = True

    def __init__(self, token: str | None = "tok") -> None:
        self.token = token
        self.expired = 0

    def state(self) -> AuthState:
        return "valid" if self.token is not None else "missing"

    async def mark_expired(self) -> None:
        self.expired += 1
        self.token = None


def upstox_rest(
    handle: Handler | httpx.MockTransport,
    data_dir: Path = Path("unused"),
    *,
    login: FakeLogin | None = None,
) -> UpstoxConnection:
    """A logged-in connection whose REST calls and instrument downloads `handle` answers;
    the instrument files are kept under `data_dir`."""
    transport = handle if isinstance(handle, httpx.MockTransport) else httpx.MockTransport(handle)
    auth = cast("AuthService", login or FakeLogin())
    return UpstoxConnection(auth, data_dir, transport=transport)
