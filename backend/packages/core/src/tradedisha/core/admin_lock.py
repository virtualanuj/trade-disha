"""The lock on Admin (enhancement 93, spec §14.5): a one-time code from an authenticator app.

A code is TOTP (RFC 6238): six digits worked out from a key and the time, new every 30
seconds. Each phone has its own key in `admin_keys`; any of them opens Admin, and each works
until it is removed. With no keys, or with the lock switched off, there is no lock.

Time here is the wall clock, never the market clock: a replay drives that one.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.store.admin_keys import AdminKeyError, AdminKeys

log = logging.getLogger(__name__)

STEP_MS = 30_000
DIGITS = 6
DRIFT_STEPS = 1  # a code is taken one step early or late: clocks differ, and typing takes time
IDLE_MS = 15 * 60_000
MAX_WRONG = 5
WAIT_MS = 5 * 60_000  # after MAX_WRONG wrong codes; doubled each time up to MAX_WAIT_MS
MAX_WAIT_MS = 60 * 60_000


def totp(secret: str, step: int) -> str:
    """The code of a base32 key for one 30-second step (RFC 6238 with SHA-1, as every
    authenticator app reads it)."""
    digest = hmac.new(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1).digest()
    at = digest[-1] & 0x0F
    number = int.from_bytes(digest[at : at + 4], "big") & 0x7FFF_FFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


class UnlockError(Exception):
    """The code was not taken. `wait_ms` is set while no code is taken at all."""

    def __init__(self, message: str, wait_ms: int | None = None) -> None:
        super().__init__(message)
        self.wait_ms = wait_ms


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
        self._wrong = 0
        self._waits = 0  # how many times codes were stopped since the last right one
        self._blocked_until = 0

    def unlock(self, code: str) -> str:
        """Check a code against every key; a new session's token, or `UnlockError`."""
        now = self._now()
        if now < self._blocked_until:
            raise self._stopped(now)
        code = "".join(code.split())
        used = False
        if len(code) == DIGITS and code.isascii() and code.isdigit():
            step_now = now // STEP_MS
            for key in self.keys.all():
                for step in range(step_now - DRIFT_STEPS, step_now + DRIFT_STEPS + 1):
                    if not hmac.compare_digest(totp(key.secret, step), code):
                        continue
                    if self.keys.take_step(key.id, step, now):
                        return self._open(key.id, key.name, now)
                    used = True
        if used:
            raise UnlockError("That code was already used. Wait for the next one.")
        self._wrong += 1
        log.warning("admin: a wrong code (%d of %d)", self._wrong, MAX_WRONG)
        if self._wrong >= MAX_WRONG:
            self._blocked_until = now + min(WAIT_MS * 2**self._waits, MAX_WAIT_MS)
            self._waits = min(self._waits + 1, 10)
            self._wrong = 0
            raise self._stopped(now)
        raise UnlockError("Wrong code. Check the phone's time is set automatically.")

    def _open(self, key_id: int, name: str, now: int) -> str:
        self._wrong = self._waits = 0
        self._sessions = {t: s for t, s in self._sessions.items() if s.expires_at > now}
        token = secrets.token_urlsafe(32)
        self._sessions[token] = _Session(key_id, now + IDLE_MS)
        log.info('admin: unlocked with the key "%s"', name)
        return token

    def _stopped(self, now: int) -> UnlockError:
        wait = self._blocked_until - now
        minutes = -(-wait // 60_000)
        return UnlockError(
            f"Too many wrong codes. Try again in {minutes} minute{'' if minutes == 1 else 's'}.",
            wait,
        )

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
