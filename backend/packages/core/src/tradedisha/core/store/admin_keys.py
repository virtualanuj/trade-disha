"""The authenticator keys that open Admin (`admin_keys`, spec §14.5)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from tradedisha.core.logs import hide_in_log
from tradedisha.core.store.db import transaction

SECRET_BYTES = 20  # 160 bits, the length RFC 4226 recommends
MAX_NAME = 40


class AdminKeyError(ValueError):
    """The key cannot be added or removed; the message says why."""


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME or not name.isprintable():
        raise AdminKeyError(f"a key needs a name of 1 to {MAX_NAME} characters")
    return name


def new_secret() -> str:
    secret = base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode()
    hide_in_log(secret)
    return secret


def _checked(name: str, secret: str) -> str:
    """A key given from outside, or an error that names the phone and never shows the key."""
    hide_in_log(secret)
    try:
        ok = len(base64.b32decode(secret)) >= SECRET_BYTES
    except (binascii.Error, ValueError):
        ok = False
    if not ok:
        raise AdminKeyError(f'the admin key for "{name}" is not one make admin-keys-new made')
    return secret


@dataclass(frozen=True)
class AdminKey:
    id: int
    name: str
    secret: str
    created_at: int
    last_used_at: int | None
    last_step: int


class AdminKeys:
    """Read afresh at every call: the command adds and removes keys while the app runs."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def all(self) -> list[AdminKey]:
        rows = self._conn.execute(
            "SELECT id, name, secret, created_at, last_used_at, last_step"
            " FROM admin_keys ORDER BY id"
        ).fetchall()
        keys = [AdminKey(*r) for r in rows]
        hide_in_log(*(k.secret for k in keys))
        return keys

    def add(self, name: str, now_ms: int) -> AdminKey:
        """A new random key. Every earlier key keeps working."""
        return self._insert(clean_name(name), new_secret(), now_ms)

    def seed(self, given: Mapping[str, str], now_ms: int) -> list[str]:
        """Add the keys the settings give that were never added before; their names. One the
        admin has removed since stays removed. A bad key raises: nothing is added."""
        keys = [(clean_name(n), _checked(n, s)) for n, s in given.items()]
        added = []
        with transaction(self._conn):
            for name, secret in keys:
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO admin_keys_seeded VALUES (?, ?)",
                    (hashlib.sha256(secret.encode()).hexdigest(), now_ms),
                )
                if cur.rowcount == 1:
                    self._insert(name, secret, now_ms)
                    added.append(name)
        return added

    def lock_on(self) -> bool:
        """The admin's switch; on until switched off."""
        row = self._conn.execute("SELECT lock_on FROM admin_switch WHERE id = 1").fetchone()
        return row is None or bool(row[0])

    def switch(self, on: bool, now_ms: int) -> None:
        self._conn.execute(
            "INSERT INTO admin_switch VALUES (1, ?, ?) ON CONFLICT (id) DO UPDATE"
            " SET lock_on = excluded.lock_on, changed_at = excluded.changed_at",
            (int(on), now_ms),
        )

    def _insert(self, name: str, secret: str, now_ms: int) -> AdminKey:
        try:
            cur = self._conn.execute(
                "INSERT INTO admin_keys (name, secret, created_at) VALUES (?, ?, ?)",
                (name, secret, now_ms),
            )
        except sqlite3.IntegrityError as exc:
            raise AdminKeyError(f'there is already a key named "{name}"') from exc
        return AdminKey(int(cur.lastrowid or 0), name, secret, now_ms, None, 0)

    def take_step(self, key_id: int, step: int, now_ms: int) -> bool:
        """Record that this step's code was used; False when it, or a later one, already was."""
        cur = self._conn.execute(
            "UPDATE admin_keys SET last_step = ?, last_used_at = ? WHERE id = ? AND last_step < ?",
            (step, now_ms, key_id, step),
        )
        return cur.rowcount == 1

    def remove(self, key_id: int, *, allow_last: bool = False) -> bool:
        """Delete a key; False when there is none. The last one only with `allow_last`, as
        that unlocks Admin for everyone. One statement, so two removals cannot both pass."""
        cur = self._conn.execute(
            "DELETE FROM admin_keys WHERE id = ? AND (? OR (SELECT COUNT(*) FROM admin_keys) > 1)",
            (key_id, allow_last),
        )
        if cur.rowcount == 1:
            return True
        if any(k.id == key_id for k in self.all()):
            raise AdminKeyError(
                "This is the last key: removing it would open Admin to everyone. Add another"
                " first, or switch the lock off."
            )
        return False
