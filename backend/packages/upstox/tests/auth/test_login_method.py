"""How the app logs in to Upstox (enhancement 85): the daily login, or the year-long
Analytics Token saved in Admin -> Upstox. Each is kept while the other is in use."""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from tradedisha.core.clock import ist_to_ms, ms_to_ist
from tradedisha.core.events import AuthChanged, EventBus
from tradedisha.core.store.db import connect
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.logs import log_output
from tradedisha.upstox.auth import AuthError, AuthService, valid_token
from tradedisha.upstox.config import UpstoxSettings

YEARLY = "analytics-token-0123456789"


class Login:
    """A login service on an in-memory database, its clock, its calls and what it announced."""

    def __init__(self) -> None:
        self.now = ist_ms(date(2026, 11, 13), 11)
        self.calls: list[httpx.Request] = []
        self.changes: list[str] = []
        self.conn = connect(":memory:")
        events = EventBus()
        events.subscribe(AuthChanged, lambda e: self.changes.append(e.state))

        def handle(request: httpx.Request) -> httpx.Response:
            self.calls.append(request)
            return httpx.Response(200, json={"access_token": "daily-token"})

        self.auth = AuthService(
            required=True,
            settings=UpstoxSettings(
                _env_file=None,
                db_path=Path(":memory:"),
                feed_provider="upstox",
                upstox_api_key="the-key",
                upstox_api_secret="the-secret",
            ),
            conn=self.conn,
            events=events,
            now_ms=lambda: self.now,
            transport=httpx.MockTransport(handle),
        )

    async def log_in(self) -> None:
        """Choose the daily login and make it."""
        await self.auth.save(method="daily")
        state = parse_qs(urlparse(self.auth.begin_login()).query)["state"][0]
        await self.auth.complete_login("the-code", state)

    def days_later(self, days: int) -> None:
        self.now = ist_to_ms(ms_to_ist(self.now) + timedelta(days=days))


@pytest.fixture
def login() -> Login:
    return Login()


def test_the_analytics_token_is_the_default(login: Login) -> None:
    assert login.auth.method == "analytics"
    assert login.auth.saved_token() is None
    assert login.auth.state() == "missing"


async def test_the_first_token_saved_is_used_without_choosing_it(login: Login) -> None:
    await login.auth.save(token=YEARLY)
    assert login.auth.token == YEARLY


async def test_a_daily_login_chosen_is_not_undone_by_the_default(login: Login) -> None:
    await login.auth.save(method="daily")
    await login.auth.save(token=YEARLY)
    assert login.auth.method == "daily"


async def test_a_saved_token_is_not_used_until_it_is_chosen(login: Login) -> None:
    await login.log_in()
    await login.auth.save(token=YEARLY)
    assert login.auth.method == "daily"
    assert login.auth.token == "daily-token"


async def test_the_chosen_token_outlives_0330_and_lasts_a_year(login: Login) -> None:
    await login.auth.save(method="analytics", token=f"  {YEARLY}\n")
    assert login.auth.method == "analytics"
    assert (login.auth.state(), login.auth.token) == ("valid", YEARLY)
    login.days_later(364)
    assert (login.auth.state(), login.auth.token) == ("valid", YEARLY)
    login.days_later(1)
    assert (login.auth.state(), login.auth.token) == ("expired", None)


async def test_switching_keeps_both_and_calls_nobody(login: Login) -> None:
    await login.log_in()
    login.calls.clear()
    await login.auth.save(method="analytics", token=YEARLY)
    await login.auth.save(method="daily")
    assert login.auth.token == "daily-token"
    await login.auth.save(method="analytics")  # blank keeps the saved token
    assert login.auth.token == YEARLY
    assert login.calls == []  # neither was revoked


async def test_the_token_cannot_be_chosen_before_one_is_saved(login: Login) -> None:
    await login.auth.save(method="daily")
    with pytest.raises(AuthError, match="Analytics Token"):
        await login.auth.save(method="analytics", token="  ")
    assert login.auth.method == "daily"


async def test_a_refused_token_reads_as_expired_until_another_is_saved(login: Login) -> None:
    await login.log_in()
    await login.auth.save(method="analytics", token=YEARLY)
    await login.auth.mark_expired()
    saved = login.auth.saved_token()
    assert saved is not None
    assert saved.refused
    assert (login.auth.state(), login.auth.token) == ("expired", None)

    await login.auth.save(method="daily")  # the daily login was not the one refused
    assert login.auth.token == "daily-token"

    await login.auth.save(method="analytics", token="another-token-987654")
    assert login.auth.state() == "valid"


async def test_a_refused_token_that_passes_a_test_is_used_again(login: Login) -> None:
    await login.auth.save(method="analytics", token=YEARLY)
    await login.auth.mark_expired()
    await login.auth.accept()
    assert login.auth.token == YEARLY


async def test_a_refused_daily_login_leaves_the_saved_token_alone(login: Login) -> None:
    await login.log_in()
    await login.auth.save(token=YEARLY)
    await login.auth.mark_expired()
    assert login.auth.state() == "expired"
    saved = login.auth.saved_token()
    assert saved is not None
    assert not saved.refused


async def test_forgetting_the_token_leaves_none_of_it_in_the_database(login: Login) -> None:
    await login.auth.save(method="analytics", token=YEARLY)
    await login.auth.forget_token()
    assert login.auth.method == "analytics"
    assert login.auth.state() == "missing"
    assert YEARLY not in "\n".join(login.conn.iterdump())


async def test_the_browser_login_and_logout_are_refused_on_the_token(login: Login) -> None:
    """Upstox's logout would end the token for good; nothing may send it there."""
    await login.auth.save(method="analytics", token=YEARLY)
    with pytest.raises(AuthError, match="Admin"):
        login.auth.begin_login()
    with pytest.raises(AuthError, match="Admin"):
        await login.auth.logout()
    assert login.calls == []
    assert login.auth.token == YEARLY


async def test_each_change_of_the_login_in_force_is_announced(login: Login) -> None:
    await login.auth.save(method="daily")  # neither is logged in, but the page must say which
    assert login.changes == ["missing"]
    login.changes.clear()
    await login.auth.save(token=YEARLY)  # kept for later: nothing in force changed
    assert login.changes == []
    await login.auth.save(method="analytics")
    await login.auth.mark_expired()
    await login.auth.save(method="daily")
    assert login.changes == ["valid", "expired", "missing"]


async def test_the_history_tool_reads_the_login_in_force(login: Login) -> None:
    await login.log_in()
    await login.auth.save(method="analytics", token=YEARLY)
    assert valid_token(login.conn, login.now) == YEARLY
    await login.auth.save(method="daily")
    assert valid_token(login.conn, login.now) == "daily-token"


def test_the_history_tool_reads_a_database_from_before_the_choice() -> None:
    old = sqlite3.connect(":memory:")
    old.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, token, obtained_at, expires_at)")
    old.execute("INSERT INTO sessions (token, obtained_at, expires_at) VALUES ('old', 1, 100)")
    assert valid_token(old, 50) == "old"


def test_a_database_that_cannot_be_read_is_not_taken_for_the_daily_login() -> None:
    broken = sqlite3.connect(":memory:")
    broken.execute("CREATE TABLE upstox_login (id INTEGER PRIMARY KEY)")  # no such column
    with pytest.raises(sqlite3.OperationalError, match="no such column"):
        valid_token(broken, 50)


async def test_the_token_is_masked_in_the_log(login: Login, tmp_path: Path) -> None:
    with log_output(tmp_path) as written:
        await login.auth.save(method="analytics", token=YEARLY)
        logging.getLogger("tradedisha.upstox.test").warning("by mistake: %s", YEARLY)
        out = written()
    assert "by mistake" in out
    assert YEARLY not in out
