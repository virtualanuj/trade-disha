"""The registered users, their phones, invitations, signed-in browsers, the terms they
accepted and the owner's consents (spec §9.1, §14.6). SQL only; `core:accounts.py` decides."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Literal

from tradedisha.core.logs import hide_in_log
from tradedisha.core.store.db import transaction
from tradedisha.core.terms import Terms

Role = Literal["viewer", "trader", "admin"]
OWNER_ID = 1


@dataclass(frozen=True)
class User:
    """Who a request is from."""

    id: int
    name: str
    role: Role

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def can_trade(self) -> bool:
        """Has paper trades and a bank: everyone but a viewer."""
        return self.role != "viewer"


OWNER = User(OWNER_ID, "Owner", "admin")
"""Everyone, where accounts are off."""


@dataclass(frozen=True)
class UserRow:
    id: int
    name: str
    phone: str | None
    role: Role
    created_at: int
    registered_at: int | None
    last_signed_in: int | None

    @property
    def user(self) -> User:
        return User(self.id, self.name, self.role)


@dataclass(frozen=True)
class UserKey:
    id: int
    user_id: int
    secret: str
    created_at: int
    last_used_at: int | None


@dataclass(frozen=True)
class Invite:
    user_id: int
    expires_at: int
    secret: str | None


@dataclass(frozen=True)
class Consent:
    """What the owner recorded: who gave it, when, and a reference to find it by."""

    given_by: str
    given_on: date
    reference: str


@dataclass(frozen=True)
class SharingConsent:
    market_data: Consent
    sebi: Consent
    recorded_at: int


_USER = "id, name, phone, role, created_at, registered_at, last_signed_in"


class UserStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # -- people ------------------------------------------------------------------------

    def all(self) -> list[UserRow]:
        rows = self.conn.execute(f"SELECT {_USER} FROM users WHERE removed_at IS NULL ORDER BY id")
        return [self._row(r) for r in rows]

    def get(self, user_id: int) -> UserRow | None:
        r = self.conn.execute(
            f"SELECT {_USER} FROM users WHERE id = ? AND removed_at IS NULL", (user_id,)
        ).fetchone()
        return self._row(r) if r else None

    def by_phone(self, phone: str) -> UserRow | None:
        r = self.conn.execute(
            f"SELECT {_USER} FROM users WHERE phone = ? AND removed_at IS NULL", (phone,)
        ).fetchone()
        return self._row(r) if r else None

    @staticmethod
    def _row(r: sqlite3.Row) -> UserRow:
        row = UserRow(*r)
        if row.phone:
            hide_in_log(row.phone)
        return row

    def add(self, name: str, phone: str, role: Role, now_ms: int) -> int:
        cur = self.conn.execute(
            "INSERT INTO users (name, phone, role, created_at) VALUES (?, ?, ?, ?)",
            (name, phone, role, now_ms),
        )
        return int(cur.lastrowid or 0)

    def set_role(self, user_id: int, role: Role) -> None:
        self.conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))

    def set_owner(self, name: str, phone: str) -> None:
        self.conn.execute(
            "UPDATE users SET name = ?, phone = ? WHERE id = ?", (name, phone, OWNER_ID)
        )

    def remove(self, user_id: int, now_ms: int) -> None:
        """End a person's phones, link and sessions; the row and what they accepted stay."""
        with transaction(self.conn):
            for table in ("user_sessions", "invites", "user_keys"):
                self.conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
            self.conn.execute("UPDATE users SET removed_at = ? WHERE id = ?", (now_ms, user_id))

    # -- phones ------------------------------------------------------------------------

    def keys(self, user_id: int) -> list[UserKey]:
        rows = self.conn.execute(
            "SELECT id, user_id, secret, created_at, last_used_at FROM user_keys"
            " WHERE user_id = ? ORDER BY id",
            (user_id,),
        )
        keys = [UserKey(*r) for r in rows]
        hide_in_log(*(k.secret for k in keys))
        return keys

    def add_key(self, user_id: int, secret: str, now_ms: int, step: int = 0) -> int:
        """`step`: the code that proved the phone, so it cannot be used again."""
        used = now_ms if step else None
        cur = self.conn.execute(
            "INSERT INTO user_keys (user_id, secret, created_at, last_used_at, last_step)"
            " VALUES (?, ?, ?, ?, ?)",
            (user_id, secret, now_ms, used, step),
        )
        return int(cur.lastrowid or 0)

    def take_step(self, key_id: int, step: int, now_ms: int) -> bool:
        """Record that this step's code was used; False when it, or a later one, already was."""
        cur = self.conn.execute(
            "UPDATE user_keys SET last_step = ?, last_used_at = ? WHERE id = ? AND last_step < ?",
            (step, now_ms, key_id, step),
        )
        return cur.rowcount == 1

    def remove_key(self, user_id: int, key_id: int) -> bool:
        """End one phone and the sessions it opened."""
        with transaction(self.conn):
            cur = self.conn.execute(
                "DELETE FROM user_keys WHERE id = ? AND user_id = ?", (key_id, user_id)
            )
            self.conn.execute("DELETE FROM user_sessions WHERE key_id = ?", (key_id,))
        return cur.rowcount == 1

    def seed_once(self, fingerprint: str, now_ms: int) -> bool:
        """True the first time a key given in the settings is seen."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO admin_keys_seeded VALUES (?, ?)", (fingerprint, now_ms)
        )
        return cur.rowcount == 1

    # -- invitations -------------------------------------------------------------------

    def set_invite(self, user_id: int, token_hash: str, now_ms: int, expires_at: int) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO invites (user_id, token_hash, created_at, expires_at)"
            " VALUES (?, ?, ?, ?)",
            (user_id, token_hash, now_ms, expires_at),
        )

    def invite(self, token_hash: str) -> Invite | None:
        r = self.conn.execute(
            "SELECT user_id, expires_at, secret FROM invites WHERE token_hash = ?", (token_hash,)
        ).fetchone()
        return Invite(*r) if r else None

    def invite_ends(self, user_id: int) -> int | None:
        r = self.conn.execute(
            "SELECT expires_at FROM invites WHERE user_id = ?", (user_id,)
        ).fetchone()
        return int(r[0]) if r else None

    def pair(self, user_id: int, secret: str) -> None:
        """Keep the key a phone is being paired with, until a code proves it."""
        hide_in_log(secret)
        self.conn.execute("UPDATE invites SET secret = ? WHERE user_id = ?", (secret, user_id))

    def register(self, user_id: int, secret: str, step: int, now_ms: int) -> int:
        """The phone is proved: its key works, the link does not any more. The key's id."""
        with transaction(self.conn):
            self.conn.execute("DELETE FROM invites WHERE user_id = ?", (user_id,))
            self.conn.execute(
                "UPDATE users SET registered_at = COALESCE(registered_at, ?) WHERE id = ?",
                (now_ms, user_id),
            )
            return self.add_key(user_id, secret, now_ms, step)

    # -- signed-in browsers ------------------------------------------------------------

    def open_session(
        self, token_hash: str, user_id: int, key_id: int, now_ms: int, expires_at: int
    ) -> None:
        with transaction(self.conn):
            self.conn.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (now_ms,))
            self.conn.execute(
                "INSERT INTO user_sessions VALUES (?, ?, ?, ?, ?)",
                (token_hash, user_id, key_id, now_ms, expires_at),
            )
            self.conn.execute("UPDATE users SET last_signed_in = ? WHERE id = ?", (now_ms, user_id))

    def session_user(self, token_hash: str, now_ms: int) -> User | None:
        """Read afresh at every request, so a removal counts at once."""
        r = self.conn.execute(
            "SELECT u.id, u.name, u.role FROM user_sessions s"
            " JOIN users u ON u.id = s.user_id AND u.removed_at IS NULL"
            " JOIN user_keys k ON k.id = s.key_id"
            " WHERE s.token_hash = ? AND s.expires_at > ?",
            (token_hash, now_ms),
        ).fetchone()
        return User(*r) if r else None

    def close_session(self, token_hash: str) -> None:
        self.conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (token_hash,))

    def sign_out_others(self) -> None:
        """Every browser but the owner's."""
        self.conn.execute("DELETE FROM user_sessions WHERE user_id <> ?", (OWNER_ID,))

    # -- the terms ---------------------------------------------------------------------

    def keep_terms(self, terms: Terms, now_ms: int) -> bool:
        """Store this version's text. False when people accepted another text under the same
        version; one nobody accepted is replaced."""
        with transaction(self.conn):
            r = self.conn.execute(
                "SELECT text, dated, EXISTS (SELECT 1 FROM terms_accepted a"
                " WHERE a.version = v.version) FROM terms_versions v WHERE version = ?",
                (terms.version,),
            ).fetchone()
            if r is not None and (r[0], r[1]) == (terms.text, terms.date):
                return True
            if r is not None and r[2]:
                return False
            self.conn.execute(
                "INSERT INTO terms_versions VALUES (?, ?, ?, ?) ON CONFLICT (version) DO UPDATE"
                " SET dated = excluded.dated, text = excluded.text, seen_at = excluded.seen_at",
                (terms.version, terms.date, terms.text, now_ms),
            )
            return True

    def accept_terms(self, user_id: int, version: str, now_ms: int) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO terms_accepted VALUES (?, ?, ?)", (user_id, version, now_ms)
        )

    def accepted(self, user_id: int, version: str) -> bool:
        r = self.conn.execute(
            "SELECT 1 FROM terms_accepted WHERE user_id = ? AND version = ?", (user_id, version)
        ).fetchone()
        return r is not None

    def last_accepted(self, user_id: int) -> tuple[str, int] | None:
        """The version a person accepted last, and when."""
        r = self.conn.execute(
            "SELECT version, accepted_at FROM terms_accepted WHERE user_id = ?"
            " ORDER BY accepted_at DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        return (str(r[0]), int(r[1])) if r else None

    # -- the consents ------------------------------------------------------------------

    def consent(self) -> SharingConsent | None:
        r = self.conn.execute(
            "SELECT market_by, market_on, market_ref, sebi_by, sebi_on, sebi_ref, recorded_at"
            " FROM sharing_consent WHERE withdrawn_at IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if r is None:
            return None
        return SharingConsent(
            Consent(r[0], date.fromisoformat(r[1]), r[2]),
            Consent(r[3], date.fromisoformat(r[4]), r[5]),
            r[6],
        )

    def record_consent(self, market: Consent, sebi: Consent, now_ms: int) -> None:
        """A new record in the place of the last, which stays as withdrawn."""
        with transaction(self.conn):
            self.withdraw_consent(now_ms)
            self.conn.execute(
                "INSERT INTO sharing_consent (market_by, market_on, market_ref, sebi_by, sebi_on,"
                " sebi_ref, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    market.given_by,
                    market.given_on.isoformat(),
                    market.reference,
                    sebi.given_by,
                    sebi.given_on.isoformat(),
                    sebi.reference,
                    now_ms,
                ),
            )

    def withdraw_consent(self, now_ms: int) -> None:
        self.conn.execute(
            "UPDATE sharing_consent SET withdrawn_at = ? WHERE withdrawn_at IS NULL", (now_ms,)
        )
