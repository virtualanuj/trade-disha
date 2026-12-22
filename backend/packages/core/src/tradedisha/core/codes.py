"""One-time codes from an authenticator app, and the wait after wrong ones: what the lock on
Admin (spec §14.5) and the users' sign-in (spec §14.6) share.

A code is TOTP (RFC 6238): six digits worked out from a key and the time, new every 30
seconds. Time here is the wall clock, never the market clock: a replay drives that one.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from dataclasses import dataclass
from urllib.parse import quote, urlencode

STEP_MS = 30_000
DIGITS = 6
DRIFT_STEPS = 1  # a code is taken one step early or late: clocks differ, and typing takes time
MAX_WRONG = 5
WAIT_MS = 5 * 60_000  # after MAX_WRONG wrong codes; doubled each time up to MAX_WAIT_MS
MAX_WAIT_MS = 60 * 60_000
ISSUER = "TradeDisha"

USED = "That code was already used. Wait for the next one."


class UnlockError(Exception):
    """The code was not taken. `wait_ms` is set while no code is taken at all."""

    def __init__(self, message: str, wait_ms: int | None = None) -> None:
        super().__init__(message)
        self.wait_ms = wait_ms


def totp(secret: str, step: int) -> str:
    """The code of a base32 key for one 30-second step (RFC 6238 with SHA-1, as every
    authenticator app reads it)."""
    digest = hmac.new(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1).digest()
    at = digest[-1] & 0x0F
    number = int.from_bytes(digest[at : at + 4], "big") & 0x7FFF_FFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def matching_steps(secret: str, code: str, now_ms: int) -> list[int]:
    """The steps around now whose code this is, oldest first; none for a wrong one."""
    code = "".join(code.split())
    if len(code) != DIGITS or not code.isascii() or not code.isdigit():
        return []
    now = now_ms // STEP_MS
    steps = range(now - DRIFT_STEPS, now + DRIFT_STEPS + 1)
    return [s for s in steps if hmac.compare_digest(totp(secret, s), code)]


def otpauth_uri(name: str, secret: str) -> str:
    """The address an authenticator app reads from the QR code."""
    query = urlencode(
        {
            "secret": secret,
            "issuer": ISSUER,
            "algorithm": "SHA1",
            "digits": DIGITS,
            "period": STEP_MS // 1000,
        }
    )
    return f"otpauth://totp/{ISSUER}:{quote(name, safe='')}?{query}"


@dataclass
class Attempts:
    """The wrong codes of one thing guessed at. `max_wrong` of them stop every code for
    `WAIT_MS`, doubling each further time; a right one starts the count again, and so does
    `forget_ms` without a wrong one, when set."""

    max_wrong: int = MAX_WRONG
    forget_ms: int | None = None
    count: int = 0
    last_wrong: int = 0
    _waits: int = 0
    _blocked_until: int = 0

    def check(self, now: int) -> None:
        """`UnlockError` while codes are stopped."""
        if now < self._blocked_until:
            raise self._stopped(now)
        if self.forget_ms is not None and now - self.last_wrong > self.forget_ms:
            self.right()

    def wrong(self, now: int) -> None:
        """Count one; `UnlockError` when it is the one that stops them."""
        self.count += 1
        self.last_wrong = now
        if self.count >= self.max_wrong:
            self._blocked_until = now + min(WAIT_MS * 2**self._waits, MAX_WAIT_MS)
            self._waits = min(self._waits + 1, 10)
            self.count = 0
            raise self._stopped(now)

    def right(self) -> None:
        self.count = self._waits = 0

    def _stopped(self, now: int) -> UnlockError:
        wait = self._blocked_until - now
        minutes = -(-wait // 60_000)
        return UnlockError(
            f"Too many wrong codes. Try again in {minutes} minute{'' if minutes == 1 else 's'}.",
            wait,
        )
