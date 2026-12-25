"""One-time codes from an authenticator app, and the waits after wrong ones (spec §10.6).

A code is TOTP (RFC 6238): six digits worked out from a key and the time, new every 30
seconds. Time here is the wall clock, never the market clock: a replay drives that one.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from urllib.parse import quote, urlencode

STEP_MS = 30_000
DIGITS = 6
DRIFT_STEPS = 1  # a code is taken one step early or late: clocks differ, and typing takes time
SECRET_BYTES = 20  # 160 bits, the length RFC 4226 recommends
ISSUER = "TradeDisha"

MAX_WRONG = 5
WAIT_MS = 5 * 60_000  # after MAX_WRONG wrong codes; doubled each time up to MAX_WAIT_MS
MAX_WAIT_MS = 24 * 60 * 60_000


class CodeError(Exception):
    """The code was not taken. `wait_ms` is set while no code is taken at all."""

    def __init__(self, message: str, wait_ms: int | None = None) -> None:
        super().__init__(message)
        self.wait_ms = wait_ms


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode()


def is_secret(text: str) -> bool:
    """Whether `text` is a key as `new_secret` makes them."""
    try:
        return len(base64.b32decode(text)) >= SECRET_BYTES
    except (binascii.Error, ValueError):
        return False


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


def stopped(wait_ms: int) -> CodeError:
    """The refusal while no code is taken."""
    minutes = -(-wait_ms // 60_000)
    span = f"{minutes} minute{'' if minutes == 1 else 's'}"
    if minutes >= 120:
        span = f"{-(-minutes // 60)} hours"
    return CodeError(f"Too many wrong codes. Try again in {span}.", wait_ms)


@dataclass
class Attempts:
    """The wrong codes from one address. `MAX_WRONG` of them stop every code from it for
    `WAIT_MS`, doubling each further time. A right one starts the count again, and so does the
    longest wait gone by without a wrong one."""

    count: int = 0
    last_wrong: int = 0
    _waits: int = 0
    _blocked_until: int = 0

    def check(self, now: int) -> None:
        """`CodeError` while codes are stopped."""
        if now < self._blocked_until:
            raise stopped(self._blocked_until - now)
        if now - max(self.last_wrong, self._blocked_until) > MAX_WAIT_MS:
            self.right()

    def wrong(self, now: int) -> None:
        """Count one; `CodeError` when it is the one that stops them."""
        self.count += 1
        self.last_wrong = now
        if self.count >= MAX_WRONG:
            wait = min(WAIT_MS * 2**self._waits, MAX_WAIT_MS)
            self._waits = min(self._waits + 1, 20)
            self._blocked_until = now + wait
            self.count = 0
            raise stopped(wait)

    def right(self) -> None:
        self.count = self._waits = 0
