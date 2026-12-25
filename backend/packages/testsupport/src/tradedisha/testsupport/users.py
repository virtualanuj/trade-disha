"""An app people sign in to (spec §10.6): its users, and a browser signed in as one of them."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi.testclient import TestClient
from pydantic import SecretStr

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import STEP_MS, new_secret, totp
from tradedisha.core.config import CoreSettings
from tradedisha.core.main import create_app

KEYS = {"anuj": new_secret(), "other": new_secret()}


def with_sign_in(settings: CoreSettings) -> CoreSettings:
    """The same app with the sign-in on and the two users of `KEYS`."""
    users = {name: SecretStr(key) for name, key in KEYS.items()}
    return settings.model_copy(update={"sign_in": True, "users": users})


@contextmanager
def closed_app(settings: CoreSettings) -> Iterator[TestClient]:
    """That app, and a browser nobody has signed in on."""
    with TestClient(create_app(with_sign_in(settings))) as client:
        yield client


def code_of(name: str) -> str:
    """What the user's phone shows now. The app takes it once."""
    return totp(KEYS[name], epoch_ms_now() // STEP_MS)


def sign_in(client: TestClient, name: str) -> str:
    """Sign this browser in; the session's token, for `browser_of` to come back to."""
    client.cookies.clear()
    r = client.post("/api/session", json={"name": name, "code": code_of(name)})
    assert r.status_code == 204, r.text
    token: str = next(iter(client.cookies.values()))
    return token


def browser_of(client: TestClient, token: str) -> None:
    """Make the client the browser that holds this session."""
    (name,) = client.cookies
    client.cookies.clear()
    client.cookies.set(name, token)
