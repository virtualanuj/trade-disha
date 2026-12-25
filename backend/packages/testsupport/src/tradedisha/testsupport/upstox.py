"""Upstox's connection over a fake REST: the markets' loaders take it as their capability
objects (`core:connections/sources.py`), so a test drives them through Upstox's real parsing."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

import httpx

from tradedisha.core.connections.connector import AuthState
from tradedisha.upstox.auth import AuthService
from tradedisha.upstox.connection import UpstoxConnection

_Handler = Callable[[httpx.Request], httpx.Response]


class _FakeLogin:
    """The part of `AuthService` the connection reads: a token, until it is refused."""

    required = True

    def __init__(self) -> None:
        self.token: str | None = "tok"

    def state(self) -> AuthState:
        return "valid" if self.token is not None else "missing"

    async def mark_expired(self) -> None:
        self.token = None


def upstox_rest(
    handle: _Handler | httpx.MockTransport,
    data_dir: Path = Path("unused"),
) -> UpstoxConnection:
    """A logged-in connection whose REST calls and instrument downloads `handle` answers;
    the instrument files are kept under `data_dir`."""
    transport = handle if isinstance(handle, httpx.MockTransport) else httpx.MockTransport(handle)
    auth = cast("AuthService", _FakeLogin())
    return UpstoxConnection(auth, data_dir, transport=transport)
