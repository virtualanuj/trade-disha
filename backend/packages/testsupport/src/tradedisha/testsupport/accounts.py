"""An app with accounts in tests (spec §14.6): its settings, and browsers signed in as the
owner and as people the owner invited."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from fastapi.testclient import TestClient
from pydantic import SecretStr

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import STEP_MS, totp
from tradedisha.core.config import CoreSettings, OwnerSeed
from tradedisha.core.store.admin_keys import new_secret

if TYPE_CHECKING:
    from tradedisha.core.store.users import Role

OWNER_PHONE = "9800000001"
OWNER_KEY = new_secret()


def with_accounts[S: CoreSettings](settings: S, folder: Path) -> S:
    """`settings` with accounts on, an owner and short terms (in `folder`)."""
    terms = folder / "terms.md"
    terms.write_text("Version: 1\nDate: 22/12/2026\n\nFor education only.\n")
    owner = OwnerSeed(name="Anu", phone=OWNER_PHONE, key=SecretStr(OWNER_KEY))
    change = {"accounts": True, "owner": owner, "terms_file": terms}
    return settings.model_copy(update=change)


def browser(app: TestClient) -> TestClient:
    """Another browser on the same running app."""
    other = TestClient(app.app)
    other.portal = app.portal
    return other


def code(secret: str, steps: int = 0) -> str:
    return totp(secret, epoch_ms_now() // STEP_MS + steps)


def owner_of(app: TestClient) -> TestClient:
    """The owner's browser, signed in: once in a test, as a code works once."""
    b = browser(app)
    r = b.post("/api/session", json={"phone": OWNER_PHONE, "code": code(OWNER_KEY)})
    assert r.status_code == 204, r.text
    return b


def registered(
    app: TestClient, owner: TestClient, role: Role, *, name: str = "Asha", phone: str = "9800000002"
) -> tuple[TestClient, int]:
    """Invite someone and register them: their browser, signed in, and their id."""
    r = owner.post("/api/users", json={"name": name, "phone": phone, "role": role})
    assert r.status_code == 201, r.text
    b, token = browser(app), r.json()["token"]
    pair = b.post("/api/register/accept", json={"token": token, "version": "1"}).json()
    done = b.post("/api/register/confirm", json={"token": token, "code": code(pair["secret"])})
    assert done.status_code == 204, done.text
    return b, int(r.json()["user_id"])
