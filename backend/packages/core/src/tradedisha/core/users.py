"""Signing in with a name and a one-time code (spec §10.6), where `sign_in` is on.

All users are equal. The name is only a name, and the code is the one thing that proves who it
is, so guesses are limited by address and by name. Cookies are stored as hashes; the
authenticator keys have to be kept as they are, so whoever can read the database can make codes.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
import secrets
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from tradedisha.core.clock import IST, epoch_ms_now, ist_to_ms, ms_to_ist
from tradedisha.core.codes import (
    Attempts,
    CodeError,
    is_secret,
    matching_steps,
    new_secret,
    stopped,
)
from tradedisha.core.logs import hide_in_log
from tradedisha.core.store.db import transaction
from tradedisha.core.store.users import User, UserRow, UserStore

log = logging.getLogger(__name__)

NAME_WRONG = 20  # wrong codes for one name in a day, from every address together
MAX_WATCHED = 5_000  # addresses, and names, whose wrong codes are counted at a time

WRONG = "That name and code do not match. Check both, and that the phone sets its time itself."
USED = "That code was already used. Wait for the next one."
_NAME = re.compile(r"\w[\w .-]{0,39}")


class UserError(ValueError):
    """It cannot be done; the message says why, fit to show."""


def clean_name(raw: str) -> str:
    name = " ".join(raw.split())
    if not _NAME.fullmatch(name):
        raise UserError(
            "a name is 1 to 40 letters, digits, spaces, dots, dashes and underscores,"
            " and starts with a letter or a digit"
        )
    return name


def checked_secret(name: str, secret: str) -> str:
    """A key given from outside, or an error that names the user and never shows the key."""
    hide_in_log(secret)
    if not is_secret(secret):
        raise UserError(f'the key for "{name}" is not one that make user-new wrote')
    return secret


def midnight_after(now_ms: int) -> int:
    """The end of the IST day: a sign-in lasts until then, as the day's disclaimer does."""
    tomorrow = ms_to_ist(now_ms).date() + timedelta(days=1)
    return ist_to_ms(datetime.combine(tomorrow, time(), tzinfo=IST))


def network(address: str) -> str:
    """What one guesser counts as: an IPv4 address, or the /64 an IPv6 one is in."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 6:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return address


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class SignedInAs:
    """A new session: whose, its cookie's value (kept nowhere else) and when it ends."""

    user: User
    token: str
    expires_ts: int


class Users:
    """Adding and removing (the command line's), and signing in (the app's). The counts of
    wrong codes are in memory: a restart starts them again."""

    def __init__(self, conn: sqlite3.Connection, now: Callable[[], int] = epoch_ms_now) -> None:
        self.store = UserStore(conn)
        self.now = now
        self._places: dict[str, Attempts] = {}
        self._names: dict[str, int] = {}
        self._names_day: date | None = None

    # -- who there is ------------------------------------------------------------------

    def all(self) -> list[UserRow]:
        rows = self.store.all()
        hide_in_log(*(r.secret for r in rows))
        return rows

    def get(self, name: str) -> UserRow:
        row = self.store.by_name(" ".join(name.split()))
        if row is None:
            raise UserError(f'there is no user "{name}"')
        return row

    def add(self, name: str, secret: str) -> User:
        name = clean_name(name)
        if self.store.by_name(name) is not None:
            raise UserError(f'there is already a user "{name}"')
        self.store.add(name, checked_secret(name, secret), self.now())
        log.info('users: "%s" was added', name)
        return self.get(name).user

    def reset(self, name: str, secret: str) -> User:
        """Another key for a user, whose browsers are signed out."""
        row = self.get(name)
        self.store.set_secret(row.id, checked_secret(row.name, secret))
        log.info('users: "%s" has a new key', row.name)
        return row.user

    def remove(self, name: str) -> User:
        row = self.get(name)
        self.store.remove(row.id, self.now())
        log.info('users: "%s" was removed', row.name)
        return row.user

    def seed(self, given: Mapping[str, str]) -> None:
        """Take the users the settings name, each key once: one removed since stays removed,
        and a new key for a name already here replaces that user's. A bad key raises, and
        then nothing is taken."""
        wanted = [(clean_name(n), checked_secret(n, s)) for n, s in given.items()]
        with transaction(self.store.conn):
            for name, secret in wanted:
                if not self.store.seed_once(_hash(secret), self.now()):
                    continue
                if self.store.by_name(name) is None:
                    self.add(name, secret)
                else:
                    self.reset(name, secret)

    # -- signing in --------------------------------------------------------------------

    def sign_in(self, name: str, code: str, address: str) -> SignedInAs:
        """A right name and code open a session until midnight IST. An unknown name gets the
        answer, and the waits, that a wrong code does."""
        now = self.now()
        place = self._place(network(address))
        place.check(now)
        name = " ".join(name.split())
        self._check_name(name, now)
        row = self.store.by_name(name)
        steps = matching_steps(row.secret if row else new_secret(), code, now)
        if row is None or not steps:
            log.warning("users: a wrong name or code from %s", address)
            self._wrong_name(name)
            place.wrong(now)
            raise CodeError(WRONG)
        if not any(self.store.take_step(row.id, s, now) for s in steps):
            raise CodeError(USED)
        place.right()
        token, expires = secrets.token_urlsafe(32), midnight_after(now)
        self.store.open_session(_hash(token), row.id, now, expires)
        log.info('users: "%s" signed in', row.name)
        return SignedInAs(row.user, token, expires)

    def current(self, token: str | None) -> User | None:
        """Whose browser this is; None once it is signed out, or its user's key or row is gone."""
        return self.store.session_user(_hash(token), self.now()) if token else None

    def sign_out(self, token: str | None) -> None:
        if token:
            self.store.close_session(_hash(token))

    # -- guessing ----------------------------------------------------------------------

    def _place(self, key: str) -> Attempts:
        if key not in self._places and len(self._places) >= MAX_WATCHED:
            del self._places[min(self._places, key=lambda k: self._places[k].last_wrong)]
        return self._places.setdefault(key, Attempts())

    def _check_name(self, name: str, now: int) -> None:
        """`CodeError` once the name has had its day's wrong codes, right or wrong this time."""
        today = ms_to_ist(now).date()
        if today != self._names_day:
            self._names_day = today
            self._names.clear()
        if self._names.get(name.lower(), 0) >= NAME_WRONG:
            raise stopped(midnight_after(now) - now)

    def _wrong_name(self, name: str) -> None:
        key = name.lower()
        if key not in self._names and len(self._names) >= MAX_WATCHED:
            del self._names[min(self._names, key=lambda k: self._names[k])]
        self._names[key] = self._names.get(key, 0) + 1
