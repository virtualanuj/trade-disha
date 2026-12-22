"""The lock on Admin (enhancement 93, spec §14.5): a one-time code from an authenticator app.

Each phone has its own key in `admin_keys`; any of them opens Admin, and each works until it
is removed. With no keys, or with the lock switched off, there is no lock. A server with
accounts uses `core:accounts.py:AccountLock` in its place.

Time here is the wall clock, never the market clock: a replay drives that one.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import MAX_WRONG, USED, Attempts, UnlockError, matching_steps
from tradedisha.core.store.admin_keys import AdminKeyError, AdminKeys

log = logging.getLogger(__name__)

IDLE_MS = 15 * 60_000


@dataclass
class _Session:
    key_id: int
    expires_at: int


@dataclass(frozen=True)
class LockStatus:
    enabled: bool
    unlocked: bool
    expires_at: int | None  # epoch ms; None while locked, or with no lock


class AdminLock:
    """Who may use Admin. Sessions are in memory only: a restart locks it again."""

    def __init__(self, conn: sqlite3.Connection, now: Callable[[], int] = epoch_ms_now) -> None:
        self.keys = AdminKeys(conn)
        self._now = now
        self._sessions: dict[str, _Session] = {}
        self._attempts = Attempts()

    def unlock(self, code: str, token: str | None = None) -> str | None:
        """Check a code against every key; a new session's token, which replaces `token`'s,
        or `UnlockError`. None: the browser keeps the token it has (`AccountLock`)."""
        now = self._now()
        self._attempts.check(now)
        used = False
        for key in self.keys.all():
            for step in matching_steps(key.secret, code, now):
                if self.keys.take_step(key.id, step, now):
                    self.lock(token)
                    return self._open(key.id, key.name, now)
                used = True
        if used:
            raise UnlockError(USED)
        log.warning("admin: a wrong code (%d of %d)", self._attempts.count + 1, MAX_WRONG)
        self._attempts.wrong(now)
        raise UnlockError("Wrong code. Check the phone's time is set automatically.")

    def _open(self, key_id: int, name: str, now: int) -> str:
        self._attempts.right()
        self._sessions = {t: s for t, s in self._sessions.items() if s.expires_at > now}
        token = secrets.token_urlsafe(32)
        self._sessions[token] = _Session(key_id, now + IDLE_MS)
        log.info('admin: unlocked with the key "%s"', name)
        return token

    def status(self, token: str | None) -> LockStatus:
        """What this browser may do; reading it does not count as use."""
        keys = {k.id for k in self.keys.all()}
        if not keys or not self.keys.lock_on():
            return LockStatus(enabled=False, unlocked=True, expires_at=None)
        s = self._sessions.get(token) if token else None
        if s is None or s.expires_at <= self._now() or s.key_id not in keys:
            return LockStatus(enabled=True, unlocked=False, expires_at=None)
        return LockStatus(enabled=True, unlocked=True, expires_at=s.expires_at)

    def allows(self, token: str | None) -> bool:
        return self.status(token).unlocked

    def touch(self, token: str | None) -> LockStatus:
        """The owner did something: the 15 minutes start again, if still unlocked."""
        if token and self.allows(token) and (s := self._sessions.get(token)):
            s.expires_at = self._now() + IDLE_MS
        return self.status(token)

    def switch(self, on: bool) -> None:
        """Turn the lock on or off, keys kept. Turning it on ends every session, so the next
        use proves a phone's code works; it needs a key."""
        if on and not self.keys.all():
            raise AdminKeyError("There is no key: add a phone first.")
        self._sessions.clear()
        self.keys.switch(on, self._now())
        log.warning("admin: the lock was switched %s", "on" if on else "off")

    def lock(self, token: str | None) -> None:
        if token:
            self._sessions.pop(token, None)
