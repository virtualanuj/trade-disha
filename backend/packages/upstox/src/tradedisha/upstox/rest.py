"""What an answer from Upstox's REST API means (spec §14.4), in one place for every call that
sends the token: a 401 is a login that ended, which the caller turns into "log in again"; any
other failure is an error of its own."""

from __future__ import annotations

from typing import Any

import httpx

from tradedisha.core.connections.sources import LoginNeededError


def bearer(token: str) -> dict[str, str]:
    """The headers of a call made with the access token."""
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def check(resp: httpx.Response, what: str) -> None:
    """Raise `LoginNeededError` on a 401 (`what` names the call) and httpx's error on any
    other failure."""
    if resp.status_code == httpx.codes.UNAUTHORIZED:
        raise LoginNeededError(f"{what} rejected")
    resp.raise_for_status()


def data_of(resp: httpx.Response, what: str) -> Any:  # noqa: ANN401 - decoded JSON
    """The `data` of an answer that is fine, None when it has none."""
    check(resp, what)
    return resp.json().get("data")
