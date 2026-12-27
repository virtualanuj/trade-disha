"""cTrader's credentials: saved in the app over `.env`, refreshed, forgotten."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import httpx
import pytest

from tradedisha.core.events import CtraderChanged, EventBus
from tradedisha.core.logs import masked
from tradedisha.core.store.db import Schema, connect
from tradedisha.ctrader.auth import (
    REFRESH_WITHIN_MS,
    TOKEN_LIFETIME_MS,
    CtraderCredentials,
    CtraderError,
)
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.ctrader.store import SCHEMA
from tradedisha.testsupport.logs import log_output

T0 = 1_796_828_400_000


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> int:
        return self.now


# What stands in for cTrader's server: plain, or one that waits before it answers
Handler = (
    Callable[[httpx.Request], httpx.Response]
    | Callable[[httpx.Request], Coroutine[Any, Any, httpx.Response]]
)


def _creds(
    *,
    client_id: str = "env-id",
    secret: str = "env-secret",
    handler: Handler | None = None,
) -> tuple[CtraderCredentials, Clock, list[str]]:
    settings = CtraderSettings(
        _env_file=None, ctrader_client_id=client_id, ctrader_client_secret=secret
    )
    events = EventBus()
    seen: list[str] = []
    events.subscribe(CtraderChanged, lambda e: seen.append(e.state))
    clock = Clock()
    transport = httpx.MockTransport(handler) if handler is not None else None
    c = CtraderCredentials(settings, connect(":memory:"), events, now_ms=clock, transport=transport)
    return c, clock, seen


def _token_reply(access: str = "a2", refresh: str = "r2") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "accessToken": access,
            "tokenType": "bearer",
            "expiresIn": 2_628_000,
            "refreshToken": refresh,
            "errorCode": None,
            "description": None,
        },
    )


async def test_env_alone_is_set_up_but_has_no_token() -> None:
    c, _, _ = _creds()
    assert c.state() == "missing"
    assert c.stream_credentials() is None
    bare, _, _ = _creds(client_id="")
    assert bare.state() == "not_configured"


async def test_a_save_keeps_blank_fields_and_dates_a_new_token_thirty_days_on() -> None:
    c, clock, seen = _creds()
    await c.save(access_token=" a1 ", refresh_token="r1", client_secret="  ")
    cur = c.current()
    assert (cur.client_id, cur.client_secret) == ("env-id", "env-secret")
    assert (cur.access_token, cur.refresh_token) == ("a1", "r1")
    assert cur.expires_at == T0 + TOKEN_LIFETIME_MS
    assert c.state() == "valid"
    assert seen == ["valid"]
    creds = c.stream_credentials()
    assert creds is not None
    assert (creds.client_id, creds.access_token) == ("env-id", "a1")
    clock.now += 60_000
    await c.save(client_id="app-id")  # the token and its age stay
    cur = c.current()
    assert (cur.client_id, cur.access_token, cur.expires_at) == (
        "app-id",
        "a1",
        T0 + TOKEN_LIFETIME_MS,
    )
    clock.now = T0 + TOKEN_LIFETIME_MS
    assert c.state() == "expired"


async def test_env_values_are_not_copied_into_the_database() -> None:
    c, _, _ = _creds()
    await c.save(access_token="a1")
    row = c._conn.execute("SELECT client_id, client_secret FROM ctrader_credentials").fetchone()
    assert tuple(row) == ("", "")


async def test_a_refresh_stores_the_new_pair_and_its_expiry() -> None:
    sent: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return _token_reply()

    c, clock, seen = _creds(handler=handler)
    await c.save(access_token="a1", refresh_token="r1")
    clock.now += 1_000
    await c.refresh()
    cur = c.current()
    assert (cur.access_token, cur.refresh_token, cur.source) == ("a2", "r2", "refreshed")
    assert cur.expires_at == clock.now + 2_628_000_000
    assert "refresh_token=r1" in str(sent[0].url)
    assert seen == ["valid", "valid"]


async def test_a_refused_refresh_says_why_and_changes_nothing() -> None:
    c, _, _ = _creds(
        handler=lambda _: httpx.Response(200, json={"errorCode": "X", "description": "no"})
    )
    await c.save(access_token="a1", refresh_token="r1")
    with pytest.raises(CtraderError, match="refused"):
        await c.refresh()
    assert c.current().access_token == "a1"
    none, _, _ = _creds()
    with pytest.raises(CtraderError, match="refresh token"):
        await none.refresh()


async def test_ensure_fresh_refreshes_only_inside_the_last_three_days() -> None:
    calls: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        calls.append(1)
        return _token_reply()

    c, clock, _ = _creds(handler=handler)
    await c.save(access_token="a1", refresh_token="r1")
    assert not await c.ensure_fresh()
    clock.now = T0 + TOKEN_LIFETIME_MS - REFRESH_WITHIN_MS + 1
    assert await c.ensure_fresh()
    assert calls == [1]
    assert c.current().access_token == "a2"


async def test_forget_drops_the_tokens_and_keeps_the_app() -> None:
    c, _, seen = _creds()
    await c.save(client_id="app-id", access_token="a1", refresh_token="r1")
    await c.forget()
    cur = c.current()
    assert (cur.client_id, cur.access_token, cur.refresh_token) == ("app-id", "", "")
    assert c.state() == "missing"
    assert seen[-1] == "missing"


def _kept(c: CtraderCredentials) -> list[tuple[str, str, str, str]]:
    """Each row of the table, oldest first: how it came, and the secrets it still holds."""
    rows = c._conn.execute("SELECT * FROM ctrader_credentials ORDER BY id").fetchall()
    return [(r["source"], r["client_secret"], r["access_token"], r["refresh_token"]) for r in rows]


async def test_forget_leaves_no_token_in_the_file_and_the_history_stays() -> None:
    c, _, _ = _creds(handler=lambda _: _token_reply())
    await c.save(client_secret="own-secret", access_token="a1", refresh_token="r1")
    await c.refresh()
    await c.forget()
    assert _kept(c) == [
        ("saved", "", "", ""),
        ("refreshed", "", "", ""),
        ("forgotten", "own-secret", "", ""),  # the application's own stays in force
    ]


async def test_only_the_set_in_force_keeps_its_secrets() -> None:
    """A token saved over, or swapped by a refresh, is not left behind in an older row."""
    c, _, _ = _creds()
    await c.save(client_secret="secret-1", access_token="a1", refresh_token="r1")
    await c.save(client_secret="secret-2", access_token="a2")
    assert _kept(c) == [("saved", "", "", ""), ("saved", "secret-2", "a2", "r1")]


def test_a_file_from_before_keeps_only_its_newest_rows_secrets(tmp_path: Path) -> None:
    """A database whose older rows still hold the tokens of their day: opening it blanks them."""
    path = tmp_path / "td.sqlite"
    files = tmp_path / "ctrader"
    files.mkdir()
    baseline = SCHEMA.files / "001_baseline.sql"
    (files / baseline.name).write_text(baseline.read_text())
    old = connect(path, [Schema("ctrader", files)])
    for n in (1, 2):
        old.execute(
            "INSERT INTO ctrader_credentials (client_secret, access_token, refresh_token,"
            " saved_at, source) VALUES (?, ?, ?, ?, 'saved')",
            (f"secret-{n}", f"a{n}", f"r{n}", T0 + n),
        )
    old.close()

    conn = connect(path, [SCHEMA])
    rows = conn.execute("SELECT * FROM ctrader_credentials ORDER BY id").fetchall()
    assert [(r["client_secret"], r["access_token"], r["refresh_token"]) for r in rows] == [
        ("", "", ""),
        ("secret-2", "a2", "r2"),
    ]
    assert [r["saved_at"] for r in rows] == [T0 + 1, T0 + 2]


def test_a_secret_shows_only_its_last_four_characters() -> None:
    assert masked("") is None
    assert masked("short") == "••••"
    assert masked("abcdefghijkl") == "••••ijkl"
    c, _, _ = _creds()
    assert "env-secret" not in repr(c.current())


async def test_a_refresh_writes_no_token_or_secret_to_the_log(tmp_path: Path) -> None:
    """cTrader's refresh sends its secret and refresh token in the URL, which httpx logs:
    both are masked there, and the new pair is masked wherever it would be logged."""
    old_refresh, new_access, new_refresh = (
        "refresh-token-one-0123",
        "access-two-0123",
        "refresh-two-0123",
    )

    def handler(req: httpx.Request) -> httpx.Response:
        return _token_reply(new_access, new_refresh)

    with log_output(tmp_path) as written:
        c, _, _ = _creds(secret="env-secret-0123", handler=handler)
        await c.save(access_token="access-one-0123", refresh_token=old_refresh)
        await c.refresh()
        logging.getLogger("tradedisha.ctrader.test").debug("by mistake: %s", c.current())
        logging.getLogger("tradedisha.ctrader.test").debug("%s %s", new_access, new_refresh)
        out = written()
    assert "apps/token?grant_type=refresh_token&refresh_token=***" in out
    for value in ("env-secret-0123", old_refresh, "access-one-0123", new_access, new_refresh):
        assert value not in out


async def test_two_refreshes_at_once_go_one_after_the_other() -> None:
    """A refresh token is good once: the second refresh waits and uses the pair the first got."""
    used: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        used.append(request.url.params["refresh_token"])
        await asyncio.sleep(0)  # the other refresh gets its turn here
        return _token_reply(f"a{len(used) + 1}", f"r{len(used) + 1}")

    c, _, _ = _creds(handler=handler)
    await c.save(access_token="a1", refresh_token="r1")
    await asyncio.gather(c.refresh(), c.refresh())
    assert used == ["r1", "r2"]


async def test_two_checks_of_the_tokens_age_at_once_refresh_it_once() -> None:
    calls = 0

    async def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0)
        return _token_reply()

    c, clock, _ = _creds(handler=handler)
    await c.save(access_token="a1", refresh_token="r1")
    clock.now += TOKEN_LIFETIME_MS - REFRESH_WITHIN_MS + 1
    assert list(await asyncio.gather(c.ensure_fresh(), c.ensure_fresh())) == [True, False]
    assert calls == 1
