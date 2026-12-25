"""The people who may sign in and their browsers' sessions (`users`, `user_sessions`; spec §10.6).

Read afresh at every call: the command line changes both while the app runs.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tradedisha.core.store.db import transaction


@dataclass(frozen=True)
class User:
    id: int
    name: str


@dataclass(frozen=True)
class UserRow:
    id: int
    name: str
    secret: str
    created_ts: int
    last_used_ts: int | None

    @property
    def user(self) -> User:
        return User(self.id, self.name)


_COLUMNS = "id, name, secret, created_ts, last_used_ts"


class UserStore:
    """Users who were removed keep their row, without its key, and are never returned."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def all(self) -> list[UserRow]:
        sql = f"SELECT {_COLUMNS} FROM users WHERE removed_ts IS NULL ORDER BY id"
        return [UserRow(*r) for r in self.conn.execute(sql)]

    def by_name(self, name: str) -> UserRow | None:
        """Case does not count."""
        sql = f"SELECT {_COLUMNS} FROM users WHERE name = ? COLLATE NOCASE AND removed_ts IS NULL"
        row = self.conn.execute(sql, (name,)).fetchone()
        return UserRow(*row) if row else None

    def add(self, name: str, secret: str, now: int) -> None:
        self.conn.execute(
            "INSERT INTO users (name, secret, created_ts) VALUES (?, ?, ?)", (name, secret, now)
        )

    def set_secret(self, user_id: int, secret: str) -> None:
        """Another key: the last one's codes, and what they signed in, end."""
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE users SET secret = ?, last_step = 0 WHERE id = ?", (secret, user_id)
            )
            self._sign_out(user_id)

    def remove(self, user_id: int, now: int) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE users SET secret = '', removed_ts = ? WHERE id = ?", (now, user_id)
            )
            self._sign_out(user_id)

    def _sign_out(self, user_id: int) -> None:
        self.conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))

    def seed_once(self, fingerprint: str, now: int) -> bool:
        """Record a key from the settings; False when it was taken before."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO users_seeded VALUES (?, ?)", (fingerprint, now)
        )
        return cur.rowcount == 1

    def take_step(self, user_id: int, step: int, now: int) -> bool:
        """Record that this step's code was used; False when it, or a later one, already was."""
        cur = self.conn.execute(
            "UPDATE users SET last_step = ?, last_used_ts = ? WHERE id = ? AND last_step < ?",
            (step, now, user_id, step),
        )
        return cur.rowcount == 1

    def open_session(self, token_hash: str, user_id: int, now: int, expires: int) -> None:
        """A browser signed in; those whose time is over are cleared away."""
        with transaction(self.conn):
            self.conn.execute("DELETE FROM user_sessions WHERE expires_ts <= ?", (now,))
            self.conn.execute(
                "INSERT INTO user_sessions VALUES (?, ?, ?, ?)", (token_hash, user_id, now, expires)
            )

    def close_session(self, token_hash: str) -> None:
        self.conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (token_hash,))

    def session_user(self, token_hash: str, now: int) -> User | None:
        row = self.conn.execute(
            "SELECT u.id, u.name FROM user_sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_ts > ? AND u.removed_ts IS NULL",
            (token_hash, now),
        ).fetchone()
        return User(*row) if row else None
