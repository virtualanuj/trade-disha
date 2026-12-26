"""cTrader's credentials (spec §15.1): entered in the app, stored, kept fresh.

The owner takes an access token and a refresh token from cTrader's Playground and pastes
them into Admin -> cTrader, with the application's client id and secret (which default to
`.env`). Each save, refresh or forget is a new row of `ctrader_credentials` holding the
whole set; the latest is in force, and only it keeps its secret and tokens (the older rows
are the history of when and how). An access token lasts about 30 days and the refresh
token does not expire, so `ensure_fresh` swaps the pair for a new one when under three days
remain. Secrets are never logged and never sent to the page (`core:logs.py:masked`).
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import httpx

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.events import CtraderChanged, EventBus
from tradedisha.core.logs import hide_in_log
from tradedisha.core.store.db import transaction
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.ctrader.feed.stream import Credentials, TokenRefreshError, refresh_tokens

log = logging.getLogger(__name__)

CtraderState = Literal["not_configured", "missing", "valid", "expired"]
Source = Literal["saved", "refreshed", "forgotten"]
TOKEN_LIFETIME_MS = 2_628_000 * 1000  # cTrader's access token: about 30 days
REFRESH_WITHIN_MS = 3 * 86_400_000  # refresh when less than this is left


class CtraderError(RuntimeError):
    """A refresh could not be done; the message is safe to show (it holds no secret)."""


@dataclass(frozen=True)
class CtraderSet:
    """The credentials in force; a blank field is not set."""

    client_id: str = ""
    client_secret: str = ""
    access_token: str = ""
    refresh_token: str = ""
    expires_at: int | None = None
    saved_at: int | None = None
    source: str | None = None

    def __repr__(self) -> str:
        return f"CtraderSet(expires_at={self.expires_at}, source={self.source})"


class CtraderCredentials:
    """The latest saved set, over `.env`'s client id and secret."""

    def __init__(
        self,
        settings: CtraderSettings,
        conn: sqlite3.Connection,
        events: EventBus,
        *,
        now_ms: Callable[[], int] = epoch_ms_now,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """`transport` is for tests (the refresh call)."""
        self._settings = settings
        self._conn = conn
        self._events = events
        self._now_ms = now_ms
        self.transport = transport
        # a refresh token is good once: the refreshes go one after the other
        self._refreshing = asyncio.Lock()

    def current(self) -> CtraderSet:
        """The credentials in force: the newest saved row, its blanks filled from the settings; the
        settings' alone before anything is saved. Each secret is masked in the log from here on."""
        row = self._conn.execute(
            "SELECT * FROM ctrader_credentials ORDER BY id DESC LIMIT 1"
        ).fetchone()
        s = self._settings
        if row is None:
            hide_in_log(s.ctrader_client_secret)
            return CtraderSet(s.ctrader_client_id, s.ctrader_client_secret)
        c = CtraderSet(
            str(row["client_id"]) or s.ctrader_client_id,
            str(row["client_secret"]) or s.ctrader_client_secret,
            str(row["access_token"]),
            str(row["refresh_token"]),
            None if row["expires_at"] is None else int(row["expires_at"]),
            int(row["saved_at"]),
            str(row["source"]),
        )
        hide_in_log(c.client_secret, c.access_token, c.refresh_token)
        return c

    def state(self) -> CtraderState:
        c = self.current()
        if not c.client_id or not c.client_secret:
            return "not_configured"
        if not c.access_token:
            return "missing"
        if c.expires_at is not None and self._now_ms() >= c.expires_at:
            return "expired"
        return "valid"

    def stream_credentials(self) -> Credentials | None:
        """What the spot stream logs in with, while the token is valid."""
        if self.state() != "valid":
            return None
        c = self.current()
        return Credentials(c.client_id, c.client_secret, c.access_token)

    async def save(
        self,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        access_token: str | None = None,
        refresh_token: str | None = None,
    ) -> None:
        """Store a new set: each blank or missing field keeps the value in force. A new
        access token is taken to last cTrader's 30 days from now."""
        c = self.current()

        def pick(new: str | None, old: str) -> str:
            return new.strip() if new and new.strip() else old

        access = pick(access_token, c.access_token)
        expires = c.expires_at
        if access_token and access_token.strip():
            expires = self._now_ms() + TOKEN_LIFETIME_MS
        self._insert(
            CtraderSet(
                pick(client_id, c.client_id),
                pick(client_secret, c.client_secret),
                access,
                pick(refresh_token, c.refresh_token),
                expires if access else None,
            ),
            "saved",
        )
        await self._events.publish(CtraderChanged(self.state()))

    async def refresh(self) -> None:
        """Swap the refresh token for a new pair now; `CtraderError` if it cannot be."""
        async with self._refreshing:
            await self._refresh()

    async def renew(self, refused: str) -> bool:
        """Another access token in place of the one cTrader refused: True when one is in force.
        One a save or another refresh has replaced meanwhile is left as it is; `CtraderError`
        if this one cannot be swapped."""
        async with self._refreshing:
            c = self.current()
            if c.access_token != refused:
                return bool(c.access_token)
            if not c.refresh_token:
                return False
            await self._refresh()
            return True

    async def _refresh(self) -> None:
        c = self.current()
        if not c.client_id or not c.client_secret or not c.refresh_token:
            raise CtraderError("Set the client id, the client secret and a refresh token first.")
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=15) as client:
                pair = await refresh_tokens(client, c.client_id, c.client_secret, c.refresh_token)
        except TokenRefreshError as exc:
            raise CtraderError(f"cTrader refused the refresh: {exc}") from exc
        except httpx.HTTPError as exc:
            raise CtraderError(f"Could not reach cTrader: {type(exc).__name__}") from exc
        hide_in_log(pair.access_token, pair.refresh_token)
        lifetime = pair.expires_in_s * 1000 if pair.expires_in_s > 0 else TOKEN_LIFETIME_MS
        self._insert(
            CtraderSet(
                c.client_id,
                c.client_secret,
                pair.access_token,
                pair.refresh_token,
                self._now_ms() + lifetime,
            ),
            "refreshed",
        )
        log.info("cTrader token refreshed")
        await self._events.publish(CtraderChanged(self.state()))

    def due(self) -> bool:
        """A refresh can be done and less than three days of the token are left."""
        c = self.current()
        if not c.refresh_token or not c.client_id or not c.client_secret:
            return False
        return c.expires_at is None or c.expires_at - self._now_ms() < REFRESH_WITHIN_MS

    async def ensure_fresh(self) -> bool:
        """Refresh when it is due; True if it did. A failure is logged, not raised."""
        async with self._refreshing:
            if not self.due():  # asked again here: another check may have done it meanwhile
                return False
            try:
                await self._refresh()
            except CtraderError as exc:
                log.warning("cTrader token not refreshed: %s", exc)
                return False
            return True

    async def forget(self) -> None:
        """Drop both tokens; the client id and secret stay."""
        c = self.current()
        self._insert(CtraderSet(c.client_id, c.client_secret), "forgotten")
        await self._events.publish(CtraderChanged(self.state()))

    def _insert(self, c: CtraderSet, source: Source) -> None:
        """Save `c` as the newest row. An id or secret that is the settings' own is stored blank,
        so a later change of the settings still counts. The rows before it keep when and how
        they came and lose their secret and tokens: only the set in force holds any."""
        s = self._settings
        with transaction(self._conn):
            added = self._conn.execute(
                "INSERT INTO ctrader_credentials (client_id, client_secret, access_token,"
                " refresh_token, expires_at, saved_at, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    "" if c.client_id == s.ctrader_client_id else c.client_id,
                    "" if c.client_secret == s.ctrader_client_secret else c.client_secret,
                    c.access_token,
                    c.refresh_token,
                    c.expires_at,
                    self._now_ms(),
                    source,
                ),
            )
            self._conn.execute(
                "UPDATE ctrader_credentials SET client_secret = '', access_token = '',"
                " refresh_token = '' WHERE id < ?",
                (added.lastrowid,),
            )
