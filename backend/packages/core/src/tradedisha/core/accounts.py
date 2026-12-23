"""Registered users (spec §14.6): invitations, the terms, sign-in with a phone number and a
one-time code, and who a request is from. Only where `TRADEDISHA_ACCOUNTS` is on.

The phone number is a sign-in name: nothing is sent to it. Links and cookies are stored as
hashes, so reading the database lets nobody in with them. The keys themselves must be kept, as
every authenticator scheme does.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from tradedisha.core.admin_lock import IDLE_MS, AdminLock, LockStatus
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import USED, Attempts, UnlockError, matching_steps
from tradedisha.core.config import CoreSettings
from tradedisha.core.logs import hide_in_log
from tradedisha.core.store.admin_keys import checked_secret, clean_name, new_secret
from tradedisha.core.store.db import transaction
from tradedisha.core.store.users import OWNER_ID, Consent, Role, User, UserRow, UserStore
from tradedisha.core.terms import Terms, load_terms

log = logging.getLogger(__name__)

SESSION_MS = 7 * 24 * 60 * 60_000
INVITE_MS = 48 * 60 * 60_000
MAX_USERS = 10  # besides the owner
INVITABLE: tuple[Role, ...] = ("viewer", "trader")
# one address may be several people's (a home, a phone network), so it gets more tries
ADDRESS_WRONG = 20
ADDRESS_FORGET_MS = 60 * 60_000
MAX_WATCHED = 5_000  # numbers and addresses whose wrong codes are counted at a time

WRONG = "That number and code do not match. Check both, and that the phone's time is automatic."
LINK_ENDED = "This link has ended or was already used. Ask for a new one."


class AccountError(ValueError):
    """It cannot be done; the message says why, fit to show."""


class LinkError(AccountError):
    """The invitation's link is no use any more."""


def clean_phone(raw: str) -> str:
    """A phone number as +919812345678; a bare ten-digit one is an Indian mobile."""
    digits = re.sub(r"[\s().-]", "", raw)
    if re.fullmatch(r"(0|91)?[6-9]\d{9}", digits):
        return "+91" + digits[-10:]
    if re.fullmatch(r"\+[1-9]\d{7,14}", digits):
        return digits
    raise AccountError("That is not a phone number. Use ten digits, or + and the country code.")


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
class Invitation:
    """A new link's secret, shown once, and when it ends."""

    user: UserRow
    token: str
    expires_at: int


@dataclass(frozen=True)
class SignIn:
    user: User
    token: str


class Accounts:
    """Construct it before anything is served: it refuses a start that would leave nobody
    able to sign in, or no terms to accept."""

    def __init__(
        self,
        settings: CoreSettings,
        conn: sqlite3.Connection,
        now: Callable[[], int] = epoch_ms_now,
    ) -> None:
        self.store = UserStore(conn)
        self.now = now
        self.terms: Terms = load_terms(settings.terms_file)
        if not self.store.keep_terms(self.terms, now()):
            raise AccountError(
                f"{settings.terms_file}: people accepted a different text as version"
                f" {self.terms.version}. Give the new text a new version."
            )
        # a replay plays recorded prices: the exchange's data as much as the live feed's
        self.real_data = settings.feed_provider != "synthetic"
        self._seed_owner(settings)
        if not self.store.keys(OWNER_ID):
            raise AccountError(
                "TRADEDISHA_ACCOUNTS is on and the owner has no phone: run make owner-new"
            )
        self._attempts: dict[str, Attempts] = {}
        self.lock = AccountLock(self)

    def _seed_owner(self, settings: CoreSettings) -> None:
        """Take the owner's number and key from the settings, each key once: one removed in
        the app stays removed, and a new one is how a lost phone is replaced."""
        given = settings.owner
        if given is None:
            return
        secret = checked_secret(given.name, given.key.get_secret_value())
        name, phone = clean_name(given.name), clean_phone(given.phone)
        with transaction(self.store.conn):
            if not self.store.seed_once(hashlib.sha256(secret.encode()).hexdigest(), self.now()):
                return
            held = self.store.by_phone(phone)
            if held is not None and held.id != OWNER_ID:
                raise AccountError("the owner's phone number is already another user's")
            self.store.set_owner(name, phone)
            self.store.register(OWNER_ID, secret, 0, self.now())
        log.info("users: the owner's phone was added from the settings")

    # -- who may use it ----------------------------------------------------------------

    def closed_because(self) -> str | None:
        """Why nobody but the owner may use the app now, if so (spec §14.6)."""
        if not self.real_data:
            return None
        if self.terms.blanks:
            return f"The terms still have blanks to fill in: {', '.join(self.terms.blanks)}"
        if self.store.consent() is None:
            return "No consent to show exchange data to others is recorded."
        return None

    def current(self, token: str | None) -> User | None:
        """Whose browser this is; None: not signed in, or no longer allowed."""
        user = self.store.session_user(_hash(token), self.now()) if token else None
        if user is None or user.is_admin or self.closed_because() is None:
            return user
        return None

    def terms_needed(self, user: User) -> bool:
        """The terms in force are not accepted yet. The owner is not asked."""
        return not user.is_admin and not self.store.accepted(user.id, self.terms.version)

    def accept(self, user: User, version: str) -> None:
        if version != self.terms.version:
            raise AccountError("The terms have changed. Read the new ones first.")
        self.store.accept_terms(user.id, version, self.now())

    # -- signing in --------------------------------------------------------------------

    def _watch(self, key: str, fresh: Callable[[], Attempts]) -> Attempts:
        if key not in self._attempts and len(self._attempts) >= MAX_WATCHED:
            oldest = min(self._attempts, key=lambda k: self._attempts[k].last_wrong)
            del self._attempts[oldest]
        return self._attempts.setdefault(key, fresh())

    def sign_in(self, phone: str, code: str, address: str) -> SignIn:
        """A right number and code open a session. An unknown number gets the answer, and the
        waits, a wrong code does."""
        now = self.now()
        place = self._watch(
            f"at {network(address)}", lambda: Attempts(ADDRESS_WRONG, ADDRESS_FORGET_MS)
        )
        place.check(now)
        number = clean_phone(phone)
        tries = self._watch(f"for {number}", Attempts)
        tries.check(now)
        row = self.store.by_phone(number)
        key_id = self.verify(row.user, code) if row else None
        if row is None or key_id is None:
            log.warning("users: a wrong number or code")
            place.wrong(now)
            tries.wrong(now)
            raise UnlockError(WRONG)
        tries.right()
        if not row.user.is_admin and (why := self.closed_because()):
            log.warning('users: "%s" was not signed in: %s', row.name, why)
            raise AccountError("The app is open to its owner only at the moment.")
        return self._open(row.user, key_id, now)

    def verify(self, user: User, code: str) -> int | None:
        """Which of the person's phones gave this code, now used; None: none of them.
        `UnlockError` when it was used already."""
        now, used = self.now(), False
        for key in self.store.keys(user.id):
            for step in matching_steps(key.secret, code, now):
                if self.store.take_step(key.id, step, now):
                    return key.id
                used = True
        if used:
            raise UnlockError(USED)
        return None

    def _open(self, user: User, key_id: int, now: int) -> SignIn:
        token = secrets.token_urlsafe(32)
        self.store.open_session(_hash(token), user.id, key_id, now, now + SESSION_MS)
        if user.is_admin:
            self.lock.opened(token)  # the code was given just now
        log.info('users: "%s" signed in', user.name)
        return SignIn(user, token)

    def sign_out(self, token: str | None) -> None:
        if token:
            self.lock.lock(token)
            self.store.close_session(_hash(token))

    # -- inviting ----------------------------------------------------------------------

    def invite(self, name: str, phone: str, role: Role) -> Invitation:
        """A new person and their link."""
        self._may_share()
        name, phone = clean_name(name), clean_phone(phone)
        self._check_role(role)
        if self.store.by_phone(phone) is not None:
            raise AccountError("Someone is already registered or invited with that number.")
        if len(self.store.all()) > MAX_USERS:
            raise AccountError(f"There are already {MAX_USERS} users. Remove one first.")
        user_id = self.store.add(name, phone, role, self.now())
        log.info('users: "%s" was invited as a %s', name, role)
        return self._link(user_id)

    def new_link(self, user_id: int) -> Invitation:
        """Another link: to register, or to add a phone. The last one stops working."""
        if user_id != OWNER_ID:
            self._may_share()
        return self._link(user_id)

    def _link(self, user_id: int) -> Invitation:
        row = self.person(user_id)
        token, now = secrets.token_urlsafe(32), self.now()
        hide_in_log(token)
        self.store.set_invite(user_id, _hash(token), now, now + INVITE_MS)
        return Invitation(row, token, now + INVITE_MS)

    def _may_share(self) -> None:
        if why := self.closed_because():
            raise AccountError(why)

    @staticmethod
    def _check_role(role: Role) -> None:
        if role not in INVITABLE:
            raise AccountError(f"A {role} cannot be added.")

    # -- registering -------------------------------------------------------------------

    def invited(self, token: str) -> UserRow:
        """Whose link this is; `LinkError` once it has ended."""
        return self._invited(token)[0]

    def _invited(self, token: str) -> tuple[UserRow, str | None]:
        found = self.store.invite(_hash(token))
        row = self.store.get(found.user_id) if found else None
        if found is None or row is None or found.expires_at <= self.now():
            raise LinkError(LINK_ENDED)
        if row.id != OWNER_ID and self.closed_because():
            raise LinkError("The app is open to its owner only at the moment.")
        return row, found.secret

    def begin(self, token: str, version: str | None) -> tuple[UserRow, str]:
        """The terms are accepted: the key to pair a phone with. The same one again if the
        page is reloaded."""
        row, secret = self._invited(token)
        if self.terms_needed(row.user):
            if version is None:
                raise AccountError("Accept the disclaimer and terms first.")
            self.accept(row.user, version)
        if secret is None:
            secret = new_secret()
            self.store.pair(row.id, secret)
        return row, secret

    def finish(self, token: str, code: str) -> SignIn:
        """A code proves the phone: the account works and the browser is signed in."""
        row, secret = self._invited(token)
        if secret is None or self.terms_needed(row.user):
            raise AccountError("Accept the disclaimer and terms first.")
        now = self.now()
        steps = matching_steps(secret, code, now)
        if not steps:
            raise UnlockError("Wrong code. Check the phone's time is set automatically.")
        key_id = self.store.register(row.id, secret, steps[-1], now)
        log.info('users: "%s" paired a phone', row.name)
        return self._open(row.user, key_id, now)

    # -- managing ----------------------------------------------------------------------

    def person(self, user_id: int) -> UserRow:
        row = self.store.get(user_id)
        if row is None:
            raise LookupError("There is no such user.")
        return row

    def set_role(self, user_id: int, role: Role) -> None:
        row = self.person(user_id)
        self._not_owner(row, "The owner is always the admin.")
        self._check_role(role)
        self.store.set_role(user_id, role)
        log.info('users: "%s" is now a %s', row.name, role)

    def remove(self, user_id: int) -> None:
        row = self.person(user_id)
        self._not_owner(row, "The owner cannot be removed.")
        self.store.remove(user_id, self.now())
        log.info('users: "%s" was removed', row.name)

    def remove_phone(self, user_id: int, key_id: int) -> None:
        row = self.person(user_id)
        if row.id == OWNER_ID and len(self.store.keys(user_id)) == 1:
            raise AccountError("This is the owner's only phone. Add another first.")
        if not self.store.remove_key(user_id, key_id):
            raise LookupError("There is no such phone.")
        log.info('users: a phone of "%s" was removed', row.name)

    @staticmethod
    def _not_owner(row: UserRow, why: str) -> None:
        if row.id == OWNER_ID:
            raise AccountError(why)

    def record_consent(self, market: Consent, sebi: Consent) -> None:
        self.store.record_consent(market, sebi, self.now())
        log.warning("users: the owner recorded the consents to share exchange data")

    def withdraw_consent(self) -> None:
        """Everyone but the owner is signed out, unless the feed is synthetic."""
        with transaction(self.store.conn):
            self.store.withdraw_consent(self.now())
            if self.real_data:
                self.store.sign_out_others()
        log.warning("users: the consents to share exchange data were withdrawn")


class AccountLock(AdminLock):
    """Admin's lock where people sign in: the browser's session must be the owner's, and they
    gave a code in the last 15 minutes. `admin_keys` is not used; the switch is."""

    def __init__(self, accounts: Accounts) -> None:
        super().__init__(accounts.store.conn, accounts.now)
        self._accounts = accounts
        self._until: dict[str, int] = {}  # in memory: a restart locks Admin, as without accounts

    def opened(self, token: str) -> None:
        now = self._now()
        self._until = {t: u for t, u in self._until.items() if u > now}
        self._until[token] = now + IDLE_MS

    def status(self, token: str | None) -> LockStatus:
        user = self._accounts.current(token)
        if user is None or not user.is_admin:
            return LockStatus(enabled=True, unlocked=False, expires_at=None)
        if not self.keys.lock_on():
            return LockStatus(enabled=False, unlocked=True, expires_at=None)
        until = self._until.get(token or "", 0)
        if until <= self._now():
            return LockStatus(enabled=True, unlocked=False, expires_at=None)
        return LockStatus(enabled=True, unlocked=True, expires_at=until)

    def unlock(self, code: str, token: str | None = None) -> str | None:
        user = self._accounts.current(token)
        if token is None or user is None or not user.is_admin:
            raise UnlockError("Sign in as the owner first.")
        now = self._now()
        self._attempts.check(now)
        if self._accounts.verify(user, code) is None:
            log.warning("admin: a wrong code")
            self._attempts.wrong(now)
            raise UnlockError("Wrong code. Check the phone's time is set automatically.")
        self._attempts.right()
        self.opened(token)
        log.info("admin: unlocked by the owner")
        return None

    def touch(self, token: str | None) -> LockStatus:
        if token in self._until and self.allows(token):
            self._until[token] = self._now() + IDLE_MS
        return self.status(token)

    def switch(self, on: bool) -> None:
        self._until.clear()
        self.keys.switch(on, self._now())
        log.warning("admin: the lock was switched %s", "on" if on else "off")

    def lock(self, token: str | None) -> None:
        self._until.pop(token or "", None)
